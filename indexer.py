"""共有フォルダを走査して一覧を作る。"""
import os
import stat
from datetime import datetime

from filetypes import normalize_ext
from store import Entry, save_index

_SEP = "\\"


class ShareUnreachable(Exception):
    pass


def long_path(p):
    """260文字を超えても読めるよう、長いパスには \\\\?\\ を付ける。"""
    if len(p) < 240 or p.startswith("\\\\?\\"):
        return p
    if p.startswith("\\\\"):
        return "\\\\?\\UNC\\" + p[2:]
    return "\\\\?\\" + p


def unc_join(root, rel_dir, name=""):
    return _SEP.join([root] + [x for x in (rel_dir, name) if x])


def scan_share(share, on_progress=None):
    entries = []
    skipped = []
    stack = [""]
    while stack:
        rel = stack.pop()
        full = unc_join(share.path, rel)
        try:
            with os.scandir(long_path(full)) as it:
                items = list(it)
        except OSError as e:
            if rel == "":
                raise ShareUnreachable(f"{share.name}（{share.path}）を読めませんでした: {e}") from e
            skipped.append((full, f"{type(e).__name__}: {e}"))
            continue
        for de in items:
            try:
                is_dir = de.is_dir(follow_symlinks=False)
                st = de.stat(follow_symlinks=False)
            except OSError as e:
                skipped.append((unc_join(share.path, rel, de.name), f"{type(e).__name__}: {e}"))
                continue
            name = de.name
            ext = "" if is_dir else normalize_ext(os.path.splitext(name)[1])
            entries.append(Entry(share.name, rel, name, ext, is_dir, 0 if is_dir else st.st_size, st.st_mtime))
            # ジャンクション（フォルダの別名）は中に入らない。同じ場所を何度も回るのを防ぐ
            # is_junction は Python 3.12 以降だけなので、3.10〜でも効くよう属性で見る
            is_reparse = bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            if is_dir and not is_reparse:
                stack.append(rel + _SEP + name if rel else name)
            if on_progress and len(entries) % 1000 == 0:
                on_progress(len(entries))
    return entries, skipped


def build_index(shares, db_path, previous, on_progress=None, now=None):
    all_entries = []
    failed = []
    skipped_total = 0
    log = []
    for share in shares:
        offset = len(all_entries)
        progress = (lambda n, o=offset: on_progress(o + n)) if on_progress else None
        try:
            ents, skipped = scan_share(share, progress)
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
