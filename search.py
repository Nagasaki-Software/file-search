"""メモリ上の一覧から探す。並び順ごとの番号列を最初に作っておき、検索のたびに並べ替えない。"""
import unicodedata
from collections import Counter
from datetime import datetime, timedelta

from filetypes import file_type, normalize_ext

LIMIT = 500
MAX_QUERY = 500  # 検索欄・拡張子欄の文字数の上限（ファイル名の上限 255 文字より長くしておく）
MAX_TERMS = 20  # 1回の検索で探す言葉の数の上限。多すぎる言葉で、ほかの人の検索を待たせないため
_PRESET_DAYS = {"7d": 7, "30d": 30, "1y": 365}


def norm(s):
    return unicodedata.normalize("NFKC", s).casefold()


def split_terms(q):
    """検索欄の文を (探す言葉, 多すぎて切り捨てたか) にする。"""
    terms = list(dict.fromkeys(norm(q[:MAX_QUERY]).split()))
    return terms[:MAX_TERMS], len(q) > MAX_QUERY or len(terms) > MAX_TERMS


def date_range(kind, date_from="", date_to="", now=None):
    """更新日の条件を (下限, 上限, 日付が正しいか) にする。下限は以上・上限は未満で比べる。None は条件なし。"""
    now = now or datetime.now()
    if kind == "today":
        return datetime(now.year, now.month, now.day).timestamp(), None, True
    if kind in _PRESET_DAYS:
        return (now - timedelta(days=_PRESET_DAYS[kind])).timestamp(), None, True
    if kind == "older":
        return None, (now - timedelta(days=365)).timestamp(), True
    if kind == "range":
        try:
            lo = datetime.strptime(date_from, "%Y-%m-%d").timestamp() if date_from else None
            hi = (datetime.strptime(date_to, "%Y-%m-%d") + timedelta(days=1)).timestamp() if date_to else None
        except (ValueError, OSError, OverflowError):  # OSError: Windows で1970年より前／OverflowError: 9999-12-31 の翌日
            return None, None, False
        return lo, hi, True
    return None, None, True


class SearchIndex:
    def __init__(self, entries):
        self.entries = entries
        self._names = [norm(e.name) for e in entries]
        self._types = [file_type(e.ext, e.is_dir) for e in entries]
        self._shares = [e.share for e in entries]
        self._exts = ["" if e.is_dir else e.ext for e in entries]  # フォルダは拡張子で絞ると除外される
        dirs = [norm(e.rel_dir) for e in entries]
        self._dirs = dirs
        self._mtimes = [e.mtime for e in entries]
        counts = Counter(nm for nm, e in zip(self._names, entries) if not e.is_dir)
        self.same_counts = [0 if e.is_dir else counts[nm] for nm, e in zip(self._names, entries)]
        self._folders = {
            (e.share, norm(f"{e.rel_dir}\\{e.name}" if e.rel_dir else e.name)) for e in entries if e.is_dir
        }
        n = range(len(entries))
        self._orders = {
            "name": sorted(n, key=lambda i: self._names[i]),
            "path": sorted(n, key=lambda i: (entries[i].share, dirs[i], self._names[i])),
            "mtime": sorted(n, key=lambda i: entries[i].mtime),
            "size": sorted(n, key=lambda i: entries[i].size),
        }

    def search(self, q="", exts="", ftype="", share="", sort="name", desc=False, limit=LIMIT,
               date_min=None, date_max=None, folder=None, sub=False, same="", dup=False):
        terms, _ = split_terms(q)
        ext_set = {normalize_ext(x) for x in norm(exts[:MAX_QUERY]).split()} - {""}
        order = self._orders.get(sort, self._orders["name"])
        names = self._names
        cand = order[::-1] if desc else order
        # 条件ごとに候補を絞り込む（内包表記は1件ずつ if を回すより速い）
        if share:
            shares = self._shares
            cand = [i for i in cand if shares[i] == share]
        if folder:
            shares, dirs = self._shares, self._dirs
            fshare, fdir = folder[0], norm(folder[1])
            if not sub:
                cand = [i for i in cand if shares[i] == fshare and dirs[i] == fdir]
            elif fdir:
                pre = fdir + "\\"
                cand = [i for i in cand if shares[i] == fshare and (dirs[i] == fdir or dirs[i].startswith(pre))]
            else:
                cand = [i for i in cand if shares[i] == fshare]
        if ftype:
            types = self._types
            cand = [i for i in cand if types[i] == ftype]
        if ext_set:
            exts_ = self._exts
            cand = [i for i in cand if exts_[i] in ext_set]
        if date_min is not None:
            mtimes = self._mtimes
            cand = [i for i in cand if mtimes[i] >= date_min]
        if date_max is not None:
            mtimes = self._mtimes
            cand = [i for i in cand if mtimes[i] < date_max]
        if same:
            s, counts = norm(same), self.same_counts
            cand = [i for i in cand if counts[i] and names[i] == s]  # counts が0ならフォルダ
        if dup:
            counts = self.same_counts
            cand = [i for i in cand if counts[i] >= 2]
        for t in terms:
            cand = [i for i in cand if t in names[i]]
        return len(cand), cand[:limit]

    def has_folder(self, share, rel_dir):
        return rel_dir == "" or (share, norm(rel_dir)) in self._folders
