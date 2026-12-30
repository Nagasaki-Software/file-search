"""共有フォルダを走査して一覧を作る。"""
import os
import stat
from datetime import datetime

from filetypes import normalize_ext
from store import Entry, save_index

_SEP = "\\"


class ShareUnreachable(Exception):
    pass


NET_ERROR_LIMIT = 3  # 通信が切れた系のエラーがこの回数続いたら、その共有の走査をやめて前回分を使う
_NET_WINERRORS = {51, 53, 59, 64, 67, 121, 1231, 1232, 1236}


def is_network_error(e):
    """ファイルサーバとの通信が切れたことを示すエラーか（アクセス権が無い・フォルダが消えた、は含めない）。"""
    return isinstance(e, (TimeoutError, ConnectionError)) or getattr(e, "winerror", None) in _NET_WINERRORS


MAX_DEPTH = 64  # これより深いフォルダには入らない（NAS のリンクの循環などで止まらなくなるのを防ぐ）
DEFAULT_EXCLUDES = frozenset({
    "#recycle", "@recycle", "$recycle.bin", "recycler", ".recycle",  # ごみ箱
    "#snapshot", ".snapshot", "~snapshot",  # NAS の過去の世代
    "@eadir", "system volume information",  # システム用
})


def make_excludes(extra=()):
    return DEFAULT_EXCLUDES | {x.strip().casefold() for x in extra if x.strip()}


def long_path(p):
    """260文字を超えても読めるよう、長いパスには \\\\?\\ を付ける。"""
    if len(p) < 240 or p.startswith("\\\\?\\"):
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def unc_join(root, rel_dir, name=""):
    return _SEP.join([root] + [x for x in (rel_dir, name) if x])


def leaves_share(root, rel_dir, name):
    """一覧を作ったあとにリンクへ差し替わり、共有の外を指しているか。"""
    path = root
    for part in rel_dir.split(_SEP) if rel_dir else []:
        path = unc_join(path, part)
        if _is_link(path):
            return True  # リンクのフォルダには入らずに一覧を作るので、途中にあれば差し替わっている
    path = unc_join(path, name)
    if not _is_link(path):
        return False
    try:
        target = _plain(os.path.realpath(long_path(path), strict=True))
        top = _plain(os.path.realpath(long_path(root), strict=True)).rstrip(_SEP) + _SEP
    except OSError:
        return True
    return not target.startswith(top)


def _is_link(path):
    # OneDrive などの印（ほかの種類の再解析ポイント）はリンクではないので、種類まで見る
    try:
        tag = os.lstat(long_path(path)).st_reparse_tag
    except OSError:
        return False  # 無くなった・読めないときは、開くときのエラーに任せる
    return tag in (stat.IO_REPARSE_TAG_SYMLINK, stat.IO_REPARSE_TAG_MOUNT_POINT)


def _plain(path):
    """long_path が付けた印を外して、場所を比べられる形にする。"""
    if path.startswith("\\\\?\\UNC\\"):
        path = "\\\\" + path[8:]
    return os.path.normcase(path.removeprefix("\\\\?\\"))


def _has_broken_char(name):
    """文字として正しくない名前か。一覧にも記録にも書けず、作り直し全体が止まるため。"""
    try:
        name.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def _root_alive(share):
    try:
        with os.scandir(long_path(share.path)) as it:
            next(it, None)
        return True
    except OSError:
        return False


def scan_share(share, on_progress=None, excludes=DEFAULT_EXCLUDES):
    entries = []
    skipped = []
    stack = [""]
    net_errors = 0
    while stack:
        rel = stack.pop()
        full = unc_join(share.path, rel)
        try:
            with os.scandir(long_path(full)) as it:
                items = list(it)
        except OSError as e:
            if rel == "":
                raise ShareUnreachable(f"{share.name}（{share.path}）を読めませんでした: {e}") from e
            if is_network_error(e):
                net_errors += 1
                # 入口がまだ読めるなら、切れたのではなく、使われなくなったリンク先が並んでいただけ
                if net_errors >= NET_ERROR_LIMIT and _root_alive(share):
                    net_errors = 0
                elif net_errors >= NET_ERROR_LIMIT:
                    raise ShareUnreachable(
                        f"{share.name}（{share.path}）の読み込み中に接続が切れたため、途中でやめました"
                        f"（最後の場所: {full}、{type(e).__name__}: {e}、winerror={getattr(e, 'winerror', None)}）"
                    ) from e
            skipped.append((full, f"{type(e).__name__}: {e}"))
            continue
        net_errors = 0
        depth = rel.count(_SEP) + 1 if rel else 0
        for de in items:
            if _has_broken_char(de.name):
                shown = de.name.encode("utf-8", "backslashreplace").decode("utf-8")
                skipped.append((unc_join(share.path, rel, shown), "名前に壊れた文字があるため一覧に入れませんでした"))
                continue
            try:
                is_dir = de.is_dir(follow_symlinks=False)
                st = de.stat(follow_symlinks=False)
            except OSError as e:
                skipped.append((unc_join(share.path, rel, de.name), f"{type(e).__name__}: {e}"))
                continue
            name = de.name
            if is_dir and name.casefold() in excludes:
                continue
            ext = "" if is_dir else normalize_ext(os.path.splitext(name)[1])
            entries.append(Entry(share.name, rel, name, ext, is_dir, 0 if is_dir else st.st_size, st.st_mtime))
            # ジャンクション（フォルダの別名）は中に入らない。同じ場所を何度も回るのを防ぐ
            # is_junction は Python 3.12 以降だけなので、3.10〜でも効くよう属性で見る
            is_reparse = bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if is_dir and not is_reparse:
                if depth + 1 > MAX_DEPTH:
                    skipped.append((unc_join(share.path, rel, name), f"深さの上限（{MAX_DEPTH}階層）を超えたため中に入りませんでした"))
                else:
                    stack.append(rel + _SEP + name if rel else name)
            if on_progress and len(entries) % 1000 == 0:
                on_progress(len(entries))
    return entries, skipped


def build_index(shares, db_path, previous, on_progress=None, now=None, excludes=DEFAULT_EXCLUDES):
    all_entries = []
    failed = []
    skipped_total = 0
    log = []
    for share in shares:
        offset = len(all_entries)
        progress = (lambda n, o=offset: on_progress(o + n)) if on_progress else None
        try:
            ents, skipped = scan_share(share, progress, excludes)
        except ShareUnreachable as e:
            failed.append(share.name)
            log.append(f"[共有を読めず前回分を使用] {e}")
            ents = [x for x in previous if x.share == share.name]
            skipped = []
        all_entries.extend(ents)
        skipped_total += len(skipped)
        log.extend(f"[飛ばした] {p}  {reason}" for p, reason in skipped)
    meta = {
        "built_at": (now or datetime.now()).isoformat(timespec="seconds"),
        "failed_shares": failed,
        "skipped_count": skipped_total,
    }
    save_index(db_path, all_entries, meta)
    return all_entries, meta, log
