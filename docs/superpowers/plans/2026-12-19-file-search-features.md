# file-search 機能追加 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 更新日の絞り込み・URL共有・検索履歴・同じ名前のファイル・フォルダの中身・CSV書き出しの6機能を file-search に足す。

**Architecture:** 条件の処理はすべてサーバ側（`search.py` の `SearchIndex`）で行い、同名件数・フォルダ一覧は `SearchIndex` を作るときに前計算する。`app.py` は URL の引数を条件に変える共通の関数を持ち、`/api/search` と新しい `/api/export.csv` の両方で使う。画面（素の JavaScript）は条件を状態として持ち、URL に書き出し・読み込みする。

**Tech Stack:** Python 3（標準ライブラリ）、Flask 3.1.3、waitress 3.0.2、pytest 9.2.0、SQLite、素の JavaScript／CSS。追加の部品は入れない。

**Spec:** `docs/superpowers/specs/2026-12-19-file-search-features-design.md`

## Global Constraints

- 追加の部品（ライブラリ）は入れない。標準ライブラリと既存の Flask・waitress だけ。
- ファイルの削除・移動はできないまま。フォルダごとの閲覧制限は付けない。
- 速さ: `tests/test_speed.py`（30万件）で、新しい条件を使ったときも各検索が0.3秒未満（仕様の「2万件で0.3秒以内」より厳しい既存テストに合わせる）。
- 履歴（localStorage の `history`）と明るさはブラウザに保存し、サーバには保存しない。
- CSV は `utf-8-sig`、上限 `EXPORT_LIMIT = 100000` 件。
- 画面の文言は仕様書のとおり（例:「この検索のURLをコピー」「CSVで書き出す」「同じ名前があるものだけ」「下の階層も含める」）。
- `open()` には `encoding=` を必ず書く。
- 1ファイル1000行未満（`static/app.js` は約550行の見込み）。
- コミットはユーザーの承認を得てから行う（CLAUDE.md）。各タスクの「コミット」ステップは、承認済みのときだけ実行する。
- テストの実行: 作業フォルダで `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest`（作業用コピーに .venv が無いため本体の .venv を使う）。

## Review Focus

- ファイル名が `=` `+` `-` `@` で始まると、Excel で CSV を開いたときに数式として動く → 名前などの文字の列は先頭に `'` を付けて書く（Task 3 のテスト `test_export_formula_and_comma_names`）。
- ファイル名に `,` が入っていても CSV の列がずれない（同じテスト）。
- 期間の指定で始まりが終わりより後 → エラーにせず0件、`warning` なし（Task 2 のテスト `test_search_dates_and_bad_date`）。
- URL の `fdir` の前後に `\` が付いていても同じフォルダとして扱う（Task 2 のテスト `test_search_folder_and_warning`）。
- URL の共有名が設定に無いとき、0件ではなく「すべて」として扱う（Task 2 のテスト `test_search_unknown_share_means_all`。今までは0件だった）。

---

### Task 1: 検索の条件を足す（`search.py`）

**Files:**
- Modify: `search.py`
- Test: `tests/test_search.py`, `tests/test_speed.py`

**Interfaces:**
- Consumes: `store.Entry(share, rel_dir, name, ext, is_dir, size, mtime)`、既存の `norm()`
- Produces:
  - `date_range(kind, date_from="", date_to="", now=None) -> (date_min: float|None, date_max: float|None, ok: bool)`。`date_min` は以上、`date_max` は未満で比べる。
  - `SearchIndex.search(q="", exts="", ftype="", share="", sort="name", desc=False, limit=LIMIT, date_min=None, date_max=None, folder=None, sub=False, same="", dup=False) -> (total, hits)`。`folder` は `(share, rel_dir)` のタプル。
  - `SearchIndex.same_counts: list[int]`（各項目の同名ファイル数。自分を含む。フォルダは0）
  - `SearchIndex.has_folder(share, rel_dir) -> bool`

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_search.py` の1行目を次に変える:

```python
from datetime import datetime

from search import LIMIT, SearchIndex, date_range, norm
```

ファイルの末尾に足す:

```python
NOW = datetime(2026, 12, 19, 15, 30)


def ts(*a):
    return datetime(*a).timestamp()


def test_date_range_presets():
    assert date_range("today", now=NOW) == (ts(2026, 12, 19), None, True)
    assert date_range("7d", now=NOW) == (ts(2026, 12, 12, 15, 30), None, True)
    assert date_range("30d", now=NOW) == (ts(2026, 11, 19, 15, 30), None, True)
    assert date_range("1y", now=NOW) == (ts(2025, 12, 19, 15, 30), None, True)
    assert date_range("older", now=NOW) == (None, ts(2025, 12, 19, 15, 30), True)
    assert date_range("", now=NOW) == (None, None, True)
    assert date_range("unknown", now=NOW) == (None, None, True)


def test_date_range_custom():
    assert date_range("range", "2026-04-01", "2026-09-30") == (ts(2026, 4, 1), ts(2026, 10, 1), True)
    assert date_range("range", "", "2026-09-30") == (None, ts(2026, 10, 1), True)
    assert date_range("range", "2026-04-01", "") == (ts(2026, 4, 1), None, True)
    assert date_range("range", "2026-13-40", "") == (None, None, False)


def test_date_filter():
    idx = SearchIndex(ENTRIES)
    assert sorted(names(idx, idx.search(date_min=5.0)[1])) == sorted(["図面", "写真.jpg", "readme"])
    assert names(idx, idx.search(date_max=2.0)[1]) == ["見積書_2025.pdf"]
    assert idx.search(date_min=3.0, date_max=4.0)[0] == 1


TREE = [
    E("設計", is_dir=True),
    E("2026", rel="設計", is_dir=True),
    E("図.pdf", rel="設計"),
    E("A.dwg", rel="設計\\2026"),
    E("設計メモ.txt"),
    E("設計", share="総務", is_dir=True),
    E("B.pdf", share="総務", rel="設計"),
]


def test_folder_direct_and_sub():
    idx = SearchIndex(TREE)
    assert sorted(names(idx, idx.search(folder=("技術", "設計"))[1])) == ["2026", "図.pdf"]
    assert sorted(names(idx, idx.search(folder=("技術", "設計"), sub=True)[1])) == ["2026", "A.dwg", "図.pdf"]
    assert sorted(names(idx, idx.search(folder=("技術", ""))[1])) == ["設計", "設計メモ.txt"]
    assert idx.search(folder=("技術", ""), sub=True)[0] == 5
    assert idx.search("図", folder=("技術", "設計"), sub=True)[0] == 1


def test_folder_case_and_has_folder():
    idx = SearchIndex([E("Docs", is_dir=True), E("x.txt", rel="Docs"), E("y.txt", rel="Docs\\Old")])
    assert names(idx, idx.search(folder=("技術", "docs"))[1]) == ["x.txt"]
    assert idx.has_folder("技術", "")
    assert idx.has_folder("技術", "ＤＯＣＳ")
    assert not idx.has_folder("技術", "Docs\\Old")  # フォルダとしては一覧に無い
    assert not idx.has_folder("総務", "Docs")


SAME = [
    E("見積書.pdf", rel="A"),
    E("見積書.PDF", rel="B"),
    E("見積書.pdf", is_dir=True),  # 同じ名前のフォルダは数えない
    E("一覧.xlsx"),
]


def test_same_counts_and_filters():
    idx = SearchIndex(SAME)
    assert idx.same_counts == [2, 2, 0, 1]
    hits = idx.search(same="見積書．ｐｄｆ")[1]
    assert sorted(idx.entries[i].rel_dir for i in hits) == ["A", "B"]
    assert names(idx, idx.search(dup=True)[1]) == ["見積書.pdf", "見積書.PDF"]
    assert idx.search(same="無い.pdf")[0] == 0
```

`tests/test_speed.py` の `cases` を次に変える:

```python
    cases = [
        dict(q="見積"),
        dict(q="図面 2026"),
        dict(exts="dwg"),
        dict(q="", sort="size", desc=True),
        dict(q="存在しない語"),
        dict(date_min=500_000_000.0),
        dict(q="", date_max=500_000_000.0, sort="mtime", desc=True),
        dict(folder=("技術", "d1"), sub=True),
        dict(dup=True),
        dict(same="見積_図面_報告書_1.pdf"),
    ]
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_search.py tests/test_speed.py -q`
Expected: FAIL（`ImportError: cannot import name 'date_range'`）

- [ ] **Step 3: 実装する**

`search.py` の先頭（docstring の下）の import を次に変える:

```python
import unicodedata
from collections import Counter
from datetime import datetime, timedelta

from filetypes import file_type, normalize_ext

LIMIT = 500
_PRESET_DAYS = {"7d": 7, "30d": 30, "1y": 365}
```

`norm()` の下に足す:

```python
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
        except ValueError:
            return None, None, False
        return lo, hi, True
    return None, None, True
```

`SearchIndex.__init__` の `dirs = [norm(e.rel_dir) for e in entries]` の行の下に足す:

```python
        self._dirs = dirs
        self._mtimes = [e.mtime for e in entries]
        counts = Counter(nm for nm, e in zip(self._names, entries) if not e.is_dir)
        self.same_counts = [0 if e.is_dir else counts[nm] for nm, e in zip(self._names, entries)]
        self._folders = {
            (e.share, norm(f"{e.rel_dir}\\{e.name}" if e.rel_dir else e.name)) for e in entries if e.is_dir
        }
```

`search` メソッドを次に置き換え、その下に `has_folder` を足す:

```python
    def search(self, q="", exts="", ftype="", share="", sort="name", desc=False, limit=LIMIT,
               date_min=None, date_max=None, folder=None, sub=False, same="", dup=False):
        terms = norm(q).split()
        ext_set = {normalize_ext(x) for x in norm(exts).split()} - {""}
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
```

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_search.py tests/test_speed.py -q`
Expected: PASS

- [ ] **Step 5: コミット（ユーザーの承認後）**

```bash
git add search.py tests/test_search.py tests/test_speed.py
git commit -m "Add date, folder and same-name conditions to search"
```

---

### Task 2: 検索の窓口に条件と知らせを足す（`app.py` の `/api/search`）

**Files:**
- Modify: `app.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 1 の `date_range`、`SearchIndex.search(...)`、`SearchIndex.same_counts`、`SearchIndex.has_folder`
- Produces:
  - `create_app` 内の `parse_search(args, index) -> (kwargs: dict, warning: str|None)`（Task 3 も使う）
  - `/api/search` の応答: `{"gen", "total", "items", "warning"}`。各 item に `"rel_dir": str` と `"same_count": int` を足す
  - URL の引数名: `q, ext, type, share, sort, order, date, from, to, fshare, fdir, sub, same, dup`（`sub`・`dup` は `"1"` で有効）

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_app.py` の import を次に変える:

```python
import os
from datetime import datetime

import pytest

from app import create_app
from config import Config, Share
```

`find` 関数の下に足す:

```python
def reindex(client):
    client.post("/api/reindex")
    client.application.extensions["file_search"]["reindexer"].join(10)


def search(client, **qs):
    return client.get("/api/search", query_string=qs).get_json()
```

ファイルの末尾に足す:

```python
def test_search_item_has_rel_dir_and_same_count(env):
    client, *_ = env
    _, item = find(client, "見積書.pdf")
    assert item["rel_dir"] == "営業" and item["same_count"] == 1
    _, folder = find(client, "営業")
    assert folder["rel_dir"] == "" and folder["same_count"] == 0


def test_search_folder_and_warning(env):
    client, *_ = env
    d = search(client, fshare="技術", fdir="営業")
    assert [i["name"] for i in d["items"]] == ["見積書.pdf"] and d["warning"] is None
    assert search(client, fshare="技術", fdir="\\営業\\")["total"] == 1  # 前後の \ は無視
    d = search(client, fshare="技術", fdir="無い")
    assert d["total"] == 0 and "一覧にありません" in d["warning"]
    assert search(client, fshare="技術")["total"] == 7  # 共有の直下
    assert search(client, fshare="技術", sub="1")["total"] == 8


def test_search_dates_and_bad_date(env):
    client, root, *_ = env
    old = datetime(2020, 1, 1, 12, 0).timestamp()
    os.utime(root / "メモ.txt", (old, old))
    reindex(client)
    assert [i["name"] for i in search(client, date="older")["items"]] == ["メモ.txt"]
    assert search(client, date="range", **{"from": "2019-12-31", "to": "2020-01-01"})["total"] == 1
    d = search(client, date="range", **{"from": "2026-12-31", "to": "2026-01-01"})
    assert d["total"] == 0 and d["warning"] is None  # 始まりが終わりより後なら0件
    d = search(client, date="range", **{"from": "2026-13-40"})
    assert d["total"] == 8 and "日付の指定が正しくない" in d["warning"]


def test_search_unknown_share_means_all(env):
    client, *_ = env
    assert search(client, share="存在しない")["total"] == 8
    assert search(client, fshare="存在しない", fdir="x")["total"] == 8


def test_search_same_and_dup(env):
    client, root, *_ = env
    (root / "営業" / "メモ.txt").write_bytes(b"x")
    reindex(client)
    assert search(client, same="ﾒﾓ.TXT")["total"] == 2
    d = search(client, dup="1")
    assert [i["name"] for i in d["items"]] == ["メモ.txt", "メモ.txt"]
    assert all(i["same_count"] == 2 for i in d["items"])
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_app.py -q`
Expected: FAIL（`KeyError: 'rel_dir'` など）

- [ ] **Step 3: 実装する**

`app.py` の import の `from search import SearchIndex` を次に変える:

```python
from search import SearchIndex, date_range
```

メッセージの定数（`MSG_NO_PREVIEW` の下）に足す:

```python
MSG_BAD_DATE = "日付の指定が正しくないため、更新日の絞り込みを外しました"
MSG_NO_FOLDER = "このフォルダは一覧にありません（移動・削除された可能性があります）"
```

`item_json` を次に置き換える:

```python
    def item_json(index, i):
        e = index.entries[i]
        root = share_paths[e.share]
        return {
            "id": i,
            "name": e.name,
            "folder": unc_join(root, e.rel_dir),
            "path": unc_join(root, e.rel_dir, e.name),
            "rel_dir": e.rel_dir,
            "share": e.share,
            "is_dir": e.is_dir,
            "size": None if e.is_dir else e.size,
            "mtime": e.mtime,
            "icon": icon_of(e.ext, e.is_dir),
            "preview": preview_kind(e.ext, e.is_dir),
            "same_count": index.same_counts[i],
        }

    def parse_search(a, index):
        """URL の引数を SearchIndex.search の引数にする。正しくない条件は外して知らせの文を返す。"""
        warning = None
        share = a.get("share", "")
        if share not in share_paths:
            share = ""  # 設定に無い共有名は「すべて」
        date_min, date_max, ok = date_range(a.get("date", ""), a.get("from", ""), a.get("to", ""))
        if not ok:
            warning = MSG_BAD_DATE
        folder = None
        fshare = a.get("fshare", "")
        if fshare in share_paths:
            fdir = a.get("fdir", "").strip("\\")
            folder = (fshare, fdir)
            if not index.has_folder(fshare, fdir):
                warning = MSG_NO_FOLDER
        kwargs = dict(
            q=a.get("q", ""), exts=a.get("ext", ""), ftype=a.get("type", ""), share=share,
            sort=a.get("sort", "name"), desc=a.get("order") == "desc",
            date_min=date_min, date_max=date_max, folder=folder, sub=a.get("sub") == "1",
            same=a.get("same", ""), dup=a.get("dup") == "1",
        )
        return kwargs, warning
```

`api_search` を次に置き換える:

```python
    @app.get("/api/search")
    def api_search():
        gen, index = state["snap"]
        kwargs, warning = parse_search(request.args, index)
        total, hits = index.search(**kwargs)
        return {"gen": gen, "total": total, "items": [item_json(index, i) for i in hits], "warning": warning}
```

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

- [ ] **Step 5: コミット（ユーザーの承認後）**

```bash
git add app.py tests/test_app.py
git commit -m "Accept new search conditions and warnings in search API"
```

---

### Task 3: CSV の書き出し（`app.py` の `/api/export.csv`）

**Files:**
- Modify: `app.py`
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 2 の `parse_search(args, index)`、`unc_join`、`filetypes.file_type`・`TYPE_LABELS`
- Produces: `GET /api/export.csv?<検索と同じ引数>` → `text/csv`（`utf-8-sig`）。モジュール変数 `EXPORT_LIMIT = 100000`（テストで差し替える）

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_app.py` の import に足す（`import os` の上）:

```python
import csv
import io
import re
```

`from app import create_app` の下に足す:

```python
import app as app_module
```

ファイルの末尾に足す:

```python
def export_rows(client, **qs):
    r = client.get("/api/export.csv", query_string=qs)
    assert r.status_code == 200
    return r, list(csv.reader(io.StringIO(r.data.decode("utf-8-sig"))))


def test_export_csv(env):
    client, root, *_ = env
    r, rows = export_rows(client, ext="txt", sort="size", order="desc")
    assert r.data.startswith(b"\xef\xbb\xbf")
    assert r.headers["Content-Type"].startswith("text/csv")
    assert "filename*=UTF-8''" in r.headers["Content-Disposition"]
    assert rows[0] == ["名前", "フォルダのパス", "フルパス", "共有", "種類", "更新日時", "サイズ（バイト）"]
    assert [x[0] for x in rows[1:]] == ["大きい.txt", "メモ.txt"]
    assert rows[1][1] == str(root) and rows[1][2] == str(root) + "\\大きい.txt"
    assert rows[1][3] == "技術" and rows[1][4] == "テキスト"
    assert re.fullmatch(r"\d{4}/\d\d/\d\d \d\d:\d\d", rows[1][5])
    assert rows[1][6] == str(200 * 1024 + 10)


def test_export_folder_row_and_limit(env, monkeypatch):
    client, *_ = env
    _, rows = export_rows(client, type="folder")
    assert rows[1][0] == "営業" and rows[1][4] == "フォルダ" and rows[1][6] == ""
    monkeypatch.setattr(app_module, "EXPORT_LIMIT", 3)
    _, rows = export_rows(client)
    assert len(rows) == 1 + 3


def test_export_formula_and_comma_names(env):
    client, root, *_ = env
    for name in ("=SUM(1).txt", "+1.txt", "-draft.txt", "@x.txt", "a,b.txt"):
        (root / name).write_bytes(b"x")
    reindex(client)
    _, rows = export_rows(client)
    names = {x[0] for x in rows[1:]}
    assert {"'=SUM(1).txt", "'+1.txt", "'-draft.txt", "'@x.txt", "a,b.txt"} <= names
    assert all(len(x) == 7 for x in rows)
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_app.py -q`
Expected: FAIL（`/api/export.csv` が 404）

- [ ] **Step 3: 実装する**

`app.py` の import を次のように足す・変える:

```python
import csv
import io
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
```

```python
from filetypes import TYPE_LABELS, TYPE_ORDER, file_type, icon_of, mime_of, preview_kind
```

`APP_DIR = ...` の下に足す:

```python
EXPORT_LIMIT = 100000  # CSV に書き出す最大件数


def _cell(value):
    """Excel が数式として動かさないよう、= + - @ で始まる文字には ' を付ける。"""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value
```

`api_search` の下に足す:

```python
    @app.get("/api/export.csv")
    def api_export():
        _, index = state["snap"]  # 書き出しを始めた時点の一覧で最後まで書く
        kwargs, _ = parse_search(request.args, index)
        _, hits = index.search(**kwargs, limit=EXPORT_LIMIT)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["名前", "フォルダのパス", "フルパス", "共有", "種類", "更新日時", "サイズ（バイト）"])
        for i in hits:
            e = index.entries[i]
            root = share_paths[e.share]
            w.writerow([_cell(v) for v in (
                e.name, unc_join(root, e.rel_dir), unc_join(root, e.rel_dir, e.name), e.share,
                TYPE_LABELS.get(file_type(e.ext, e.is_dir), "その他"),
                datetime.fromtimestamp(e.mtime).strftime("%Y/%m/%d %H:%M"),
                "" if e.is_dir else e.size,
            )])
        name = f"検索結果_{datetime.now():%Y%m%d_%H%M}.csv"
        return buf.getvalue().encode("utf-8-sig"), 200, {
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f"attachment; filename=\"search.csv\"; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "no-store",
        }
```

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

- [ ] **Step 5: コミット（ユーザーの承認後）**

```bash
git add app.py tests/test_app.py
git commit -m "Add CSV export of search results"
```

---

### Task 4: 画面の土台（更新日・同じ名前があるものだけ・URL・書き出し・場所の帯）

**Files:**
- Modify: `static/index.html`, `static/style.css`, `static/app.js`
- 確認用（プロジェクトの外）: `<scratchpad>/srv/`

**Interfaces:**
- Consumes: Task 2 の `/api/search`（引数名・`warning`・`rel_dir`・`same_count`）、Task 3 の `/api/export.csv`
- Produces（Task 5・6 が使う）:
  - `state` のキー: `q, ext, type, share, date, from, to, dup, fshare, fdir, sub, same, sort, desc, items, gen, sel, seq, total`
  - `queryParams() -> URLSearchParams`、`syncInputs()`、`renderMode()`、`openFolder(share, dir)`、`joinDir(a, b)`
  - HTML の要素: `#history`（`ul`、Task 6）、`#open-folder`・`#same-name`（プレビュー欄のボタン、Task 5。最初は `hidden`）

- [ ] **Step 1: `static/index.html` を書き換える**

`<section id="controls">…</section>` を次に置き換える:

```html
<section id="controls">
  <div class="row">
    <div class="q-wrap">
      <label class="field field-q">
        <svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4-4"></path></svg>
        <input id="q" type="search" autocomplete="off" autofocus aria-label="ファイル名で検索" aria-controls="history"
               placeholder="ファイル名・フォルダ名（スペースで区切ると、全部を含むものに絞り込み）">
      </label>
      <ul id="history" class="history" role="listbox" aria-label="最近の検索" hidden></ul>
    </div>
    <label class="field field-ext">
      <span class="field-lbl">拡張子</span>
      <input id="ext" type="search" autocomplete="off" placeholder="例: dwg pdf">
    </label>
  </div>
  <div class="row"><span class="lbl">種類</span><div id="types" class="chips" role="group" aria-label="種類"></div></div>
  <div class="row"><span class="lbl">共有</span><div id="shares" class="chips" role="group" aria-label="共有フォルダ"></div></div>
  <div class="row">
    <span class="lbl">更新日</span><div id="dates" class="chips" role="group" aria-label="更新日"></div>
    <span id="range" class="range" hidden>
      <input id="from" type="date" aria-label="始まりの日"><span>〜</span><input id="to" type="date" aria-label="終わりの日">
    </span>
    <button id="dup" class="toggle" type="button" aria-pressed="false">同じ名前があるものだけ</button>
  </div>
</section>
```

`<div id="count">&nbsp;</div>` を次に置き換える:

```html
    <div class="bar">
      <span><span id="count">&nbsp;</span><span id="warn"></span></span>
      <span class="bar-actions">
        <button id="copy-url" type="button">この検索のURLをコピー</button>
        <button id="export" type="button">CSVで書き出す</button>
      </span>
    </div>
    <div id="mode" hidden></div>
```

`<button id="copy-folder" type="button">フォルダのパスをコピー</button>` の下に足す:

```html
      <button id="open-folder" type="button" hidden></button>
      <button id="same-name" type="button" hidden></button>
```

- [ ] **Step 2: `static/style.css` に足す**

`:root {` の `--focus: #3b82f6;` を `--focus: #3b82f6; --warn: #92400e;` に変える。
`:root[data-theme="dark"] {` の `--focus: #60a5fa;` を `--focus: #60a5fa; --warn: #fbbf24;` に変える。
`.lbl { width: 36px;` を `.lbl { width: 44px;` に変える。
`#count { padding: 10px 24px; color: var(--muted); font-size: 12px; }` を次に置き換える:

```css
.bar { display: flex; align-items: center; justify-content: space-between; gap: 8px 12px; flex-wrap: wrap; padding: 8px 24px; }
#count { color: var(--muted); font-size: 12px; }
#warn { margin-left: 12px; color: var(--warn); font-size: 12px; font-weight: 700; }
.bar-actions { display: flex; gap: 8px; flex-wrap: wrap; }
.bar-actions button {
  height: 32px; padding: 0 14px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface); color: var(--text); font-size: 12px;
}
.bar-actions button:hover { background: var(--hover); }
#mode {
  display: flex; align-items: center; gap: 8px 16px; flex-wrap: wrap; padding: 6px 24px;
  background: var(--soft); color: var(--soft-text); border-top: 1px solid var(--border); font-size: 13px;
}
#mode[hidden] { display: none; }
.crumbs { display: flex; align-items: center; flex-wrap: wrap; gap: 2px; }
.crumbs button {
  border: 0; border-radius: 6px; padding: 4px 6px; background: transparent; color: var(--soft-text);
  font-size: 13px; text-decoration: underline;
}
.crumbs button:hover { background: var(--hover); }
.crumbs button[aria-current] { font-weight: 700; text-decoration: none; }
.sub { display: inline-flex; align-items: center; gap: 6px; cursor: pointer; }
.x {
  margin-left: auto; width: 32px; height: 32px; border: 0; border-radius: 8px;
  background: transparent; color: var(--soft-text); font-size: 18px; line-height: 1;
}
.x:hover { background: var(--hover); }
```

`.chips button.on { … }` の行の下に足す:

```css
.q-wrap { flex: 1 1 420px; position: relative; display: flex; }
.q-wrap .field-q { flex: 1; }
.range { display: inline-flex; align-items: center; gap: 6px; color: var(--muted); }
.range[hidden] { display: none; }
.range input {
  height: 30px; padding: 0 8px; border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface); color: var(--text); font: inherit; font-size: 12px;
}
.toggle {
  margin-left: auto; height: 30px; padding: 0 14px; border-radius: 15px; font-size: 12px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text);
}
.toggle:hover { background: var(--hover); }
.toggle[aria-pressed="true"] { border-color: var(--primary); background: var(--primary); color: var(--primary-text); font-weight: 700; }
```

- [ ] **Step 3: `static/app.js` を変える**

3行目の `const state = …;` を次に置き換える:

```js
const DEFAULTS = { q: "", ext: "", type: "", share: "", date: "", from: "", to: "", dup: false,
  fshare: "", fdir: "", sub: false, same: "", sort: "name", desc: false };
const state = { ...DEFAULTS, items: [], gen: 0, sel: -1, seq: 0, total: 0 };
const DATE_CHOICES = [
  { value: "", label: "すべて" }, { value: "today", label: "今日" }, { value: "7d", label: "1週間以内" },
  { value: "30d", label: "1か月以内" }, { value: "1y", label: "1年以内" }, { value: "older", label: "1年より前" },
  { value: "range", label: "期間を指定" },
];
const EXPORT_LIMIT = 100000;
```

`// ---- 検索 ----` から `search()` 関数の終わりまでを次に置き換える:

```js
// ---- 検索の条件と URL ----
function queryParams() {
  const p = new URLSearchParams();
  for (const k of Object.keys(DEFAULTS)) {
    const v = state[k];
    if (v === DEFAULTS[k]) continue;
    if (k === "desc") p.set("order", "desc");
    else if (typeof v === "boolean") p.set(k, "1");
    else p.set(k, v);
  }
  if (state.date !== "range") { p.delete("from"); p.delete("to"); }
  return p;
}
function readUrl() {
  const p = new URLSearchParams(location.search);
  for (const k of Object.keys(DEFAULTS)) {
    if (k === "desc") state.desc = p.get("order") === "desc";
    else if (typeof DEFAULTS[k] === "boolean") state[k] = p.get(k) === "1";
    else if (p.has(k)) state[k] = p.get(k);
  }
}
function syncInputs() {
  $("q").value = state.q;
  $("ext").value = state.ext;
  $("from").value = state.from;
  $("to").value = state.to;
  for (const [id, key] of [["types", "type"], ["shares", "share"], ["dates", "date"]])
    for (const b of $(id).children) b.classList.toggle("on", b.dataset.value === state[key]);
}
const joinDir = (a, b) => (a ? `${a}\\${b}` : b);
function closeButton(label, onClick) {
  const b = document.createElement("button");
  b.type = "button";
  b.className = "x";
  b.textContent = "×";
  b.setAttribute("aria-label", label);
  b.addEventListener("click", onClick);
  return b;
}
function openFolder(share, dir) {
  Object.assign(state, { fshare: share, fdir: dir, same: "", q: "" });
  $("q").value = "";
  search();
}
// 更新日の入力欄・切り替えボタン・表の上の帯（フォルダの場所／同じ名前）を今の条件に合わせる
function renderMode() {
  $("range").hidden = state.date !== "range";
  $("dup").setAttribute("aria-pressed", String(state.dup));
  const m = $("mode");
  m.replaceChildren();
  if (state.same) {
    const label = document.createElement("span");
    label.textContent = `「${state.same}」と同じ名前のファイル`;
    m.append(label, closeButton("同じ名前の表示をやめる", () => { state.same = ""; search(); }));
  } else if (state.fshare) {
    const crumbs = document.createElement("nav");
    crumbs.className = "crumbs";
    crumbs.setAttribute("aria-label", "今いる場所");
    const parts = state.fdir ? state.fdir.split("\\") : [];
    const levels = [[state.fshare, ""], ...parts.map((p, i) => [p, parts.slice(0, i + 1).join("\\")])];
    levels.forEach(([label, dir], i) => {
      if (i) crumbs.append(" › ");
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = label;
      if (i === levels.length - 1) b.setAttribute("aria-current", "location");
      b.addEventListener("click", () => openFolder(state.fshare, dir));
      crumbs.append(b);
    });
    const sub = document.createElement("label");
    sub.className = "sub";
    const cb = document.createElement("input");
    cb.type = "checkbox";
    cb.checked = state.sub;
    cb.addEventListener("change", () => { state.sub = cb.checked; search(); });
    sub.append(cb, "下の階層も含める");
    m.append(crumbs, sub, closeButton("フォルダの表示をやめる", () => {
      Object.assign(state, { fshare: "", fdir: "", sub: false });
      search();
    }));
  }
  m.hidden = !m.childElementCount;
}

// ---- 検索 ----
function scheduleSearch() { clearTimeout(searchTimer); searchTimer = setTimeout(search, 200); }

async function search() {
  const seq = ++state.seq;
  const qs = queryParams().toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname); // 「戻る」の記録は増やさない
  renderMode();
  let data;
  try {
    const r = await fetch("/api/search?" + qs);
    data = await r.json();
  } catch (e) {
    $("count").textContent = "サーバーに接続できません。";
    return;
  }
  if (seq !== state.seq) return; // 後から出した検索の結果が先に来ていたら、古いほうは捨てる
  state.items = data.items;
  state.gen = data.gen;
  state.total = data.total;
  state.sel = -1;
  $("count").textContent = data.total > data.items.length
    ? `${fmtNum(data.total)}件中 ${fmtNum(data.items.length)}件を表示`
    : `${fmtNum(data.total)}件`;
  $("warn").textContent = data.warning || "";
  renderRows();
  clearPreview();
}
```

`makeChips` の中の `b.textContent = o.label;` の下に足す:

```js
    b.dataset.value = o.value;
```

`$("reindex").addEventListener(…)` のまとまりの下に足す:

```js
$("dup").addEventListener("click", () => { state.dup = !state.dup; search(); });
for (const id of ["from", "to"]) $(id).addEventListener("change", () => { state[id] = $(id).value; search(); });
$("copy-url").addEventListener("click", () => copyText(location.href));
$("export").addEventListener("click", () => {
  if (state.total > EXPORT_LIMIT) toast("上位10万件だけを書き出します");
  location.href = "/api/export.csv?" + queryParams();
});
```

ファイル末尾の

```js
markSort();
loadStatus(true);
search();
```

を次に置き換える（明るさの切り替えのまとまりはその上にそのまま残す）:

```js
readUrl(); // 共有された URL の条件から始める（loadStatus で作る絞り込みボタンにも反映される）
makeChips($("dates"), DATE_CHOICES, "date");
syncInputs();
markSort();
loadStatus(true);
search();
```

- [ ] **Step 4: 自動テストがすべて通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

- [ ] **Step 5: 確認用の見本フォルダを作り、画面で確かめる**

見本フォルダを作るスクリプト `<scratchpad>/srv/make_sample.py` を書く:

```python
"""確認用の見本フォルダ。同じ名前・古い日付・入れ子のフォルダを含む。"""
import os
from datetime import datetime
from pathlib import Path

root = Path(__file__).parent / "sample"
files = {
    "設計/2026/配管図.pdf": datetime(2026, 12, 18),
    "設計/2026/配管図.dwg": datetime(2026, 12, 18),
    "設計/2025/配管図.pdf": datetime(2025, 6, 1),
    "総務/台帳/配管図.pdf": datetime(2020, 1, 1),
    "総務/台帳/=SUM(1).txt": datetime(2026, 12, 1),
    "総務/台帳/a,b.txt": datetime(2026, 12, 1),
    "メモ.txt": datetime(2026, 12, 19),
}
for rel, when in files.items():
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("見本", encoding="utf-8")
    os.utime(p, (when.timestamp(), when.timestamp()))
print(root)
```

`srv/config.json` の `shares` の `path` を、上のスクリプトが表示した `sample` フォルダ（`\` は `\\`）に書き換えてから、`srv/data` を空にして（`index.db` と `.bak` の名前を変えて退避）`serve.py` を起動し、内蔵ブラウザで `http://127.0.0.1:8091` を開く。確かめること:

1. 「更新日」の行に7つのボタンと、右端に「同じ名前があるものだけ」が出る。
2. 「1年より前」を押すと `総務\台帳\配管図.pdf` と古いフォルダだけになり、アドレス欄に `?date=older` が付く。
3. 「期間を指定」を押すと日付の欄が出て、2025-01-01〜2025-12-31 を入れると `設計\2025\配管図.pdf` だけになる。
4. 「同じ名前があるものだけ」を押すと、`配管図.pdf` の3件だけになる。
5. アドレス欄の URL を開き直すと、同じ条件・同じボタンの状態で始まる。
6. 「この検索のURLをコピー」で「コピーしました」と出る。
7. 「CSVで書き出す」でファイルがダウンロードされる（中身は Task 7 で Excel で確かめる）。
8. 右上でダークに切り替えても、新しいボタンと帯の文字が読める。

- [ ] **Step 6: コミット（ユーザーの承認後）**

```bash
git add static/index.html static/style.css static/app.js
git commit -m "Add date filter, duplicate toggle, shareable URL and CSV button to UI"
```

---

### Task 5: フォルダの中身・同じ名前のファイルの入口（画面）

**Files:**
- Modify: `static/app.js`, `static/style.css`

**Interfaces:**
- Consumes: Task 4 の `state`・`openFolder(share, dir)`・`joinDir(a, b)`・`syncInputs()`・`search()`、HTML の `#open-folder`・`#same-name`、item の `rel_dir`・`same_count`
- Produces: なし（ここで機能が完成する）

- [ ] **Step 1: 名前の列に「同名N」を出す**

`renderRows` の中の `cell(it.name, "c-name")` を `cell(nameCell(it), "c-name")` に変え、`renderRows` の上に足す:

```js
function nameCell(it) {
  const s = document.createElement("span");
  s.textContent = it.name;
  if (!it.is_dir && it.same_count >= 2) {
    const b = document.createElement("span");
    b.className = "dup-badge";
    b.textContent = `同名${it.same_count}`;
    s.append(b);
  }
  return s;
}
```

`static/style.css` の `tbody tr.sel td { color: var(--primary-text); }` の下に足す:

```css
.dup-badge {
  margin-left: 8px; padding: 1px 6px; border-radius: 9px; font-size: 10px; font-weight: 700;
  background: var(--soft); color: var(--soft-text);
}
tbody tr.sel .dup-badge { background: rgba(255,255,255,0.25); color: #fff; }
```

- [ ] **Step 2: プレビュー欄のボタンを出す**

`showPreview` の `$("pv-actions").hidden = false;` の下に足す:

```js
  const of = $("open-folder");
  of.hidden = false;
  of.textContent = it.is_dir ? "このフォルダを開く" : "入っているフォルダを開く";
  const sn = $("same-name");
  sn.hidden = !(it.same_count >= 2);
  sn.textContent = `同じ名前のファイルを探す（${it.same_count}件）`;
```

- [ ] **Step 3: ボタンとダブルクリックの動きを足す**

`$("copy-folder").addEventListener(…)` の行の下に足す:

```js
$("open-folder").addEventListener("click", () => {
  const it = state.items[state.sel];
  if (it) openFolder(it.share, it.is_dir ? joinDir(it.rel_dir, it.name) : it.rel_dir);
});
$("same-name").addEventListener("click", () => {
  const it = state.items[state.sel];
  if (!it) return;
  Object.assign(state, { same: it.name, q: "", ext: "", type: "", share: "", date: "", from: "", to: "",
    dup: false, fshare: "", fdir: "", sub: false });
  syncInputs();
  search();
});
$("rows").addEventListener("dblclick", (e) => {
  const tr = e.target.closest("tr");
  const it = tr && state.items[Number(tr.dataset.idx)];
  if (it && it.is_dir) openFolder(it.share, joinDir(it.rel_dir, it.name));
});
```

- [ ] **Step 4: 自動テストと画面で確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

見本フォルダのサーバ（Task 4 Step 5）で確かめること:

1. `配管図.pdf` の行に「同名3」が出る。`配管図.dwg` には出ない。
2. `配管図.pdf` を選ぶと「同じ名前のファイルを探す（3件）」が出て、押すと3件だけになり、表の上に「『配管図.pdf』と同じ名前のファイル ×」が出る。「×」で元に戻る。
3. `設計` フォルダをダブルクリックすると、表の上に「見本 › 設計」が出て、直下の `2025`・`2026` だけになる。検索欄は空になる。
4. 「下の階層も含める」を入れると、`設計` の中のファイルがすべて出る。
5. `2026` をダブルクリック → 「見本 › 設計 › 2026」。「設計」を押すと1つ上に戻る。
6. ファイルを選んで「入っているフォルダを開く」で、そのフォルダが開く。
7. フォルダを開いた状態の URL を開き直すと、同じフォルダが開いた状態で始まる。
8. 「×」でフォルダ表示をやめると、元の検索に戻る。
9. ライト／ダークの両方で、帯と「同名N」の文字が読める。

- [ ] **Step 5: コミット（ユーザーの承認後）**

```bash
git add static/app.js static/style.css
git commit -m "Add folder view and same-name search entry points"
```

---

### Task 6: 最近の検索の履歴（画面）

**Files:**
- Modify: `static/app.js`, `static/style.css`

**Interfaces:**
- Consumes: Task 4 の `state`・`search()`、HTML の `#history`、既存の `select(idx)`
- Produces: `remember(q)`（行を選んだときと Enter で呼ぶ）

- [ ] **Step 1: 履歴の処理を足す**

`// ---- 絞り込みボタン・並べ替え ----` の上に足す:

```js
// ---- 最近の検索（このブラウザに最新10件を覚える） ----
const HISTORY_KEY = "history";
let hlIndex = -1;
function loadHistory() {
  try { return JSON.parse(localStorage.getItem(HISTORY_KEY)) || []; } catch (e) { return []; }
}
function saveHistory(list) {
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify(list)); } catch (e) { /* 覚えられなくても検索はできる */ }
}
function remember(q) {
  q = q.trim();
  if (q) saveHistory([q, ...loadHistory().filter((x) => x !== q)].slice(0, 10));
}
function hideHistory() {
  $("history").hidden = true;
  hlIndex = -1;
  $("q").removeAttribute("aria-activedescendant");
}
function showHistory() {
  const list = loadHistory();
  const ul = $("history");
  ul.replaceChildren();
  if ($("q").value || !list.length) { hideHistory(); return; }
  list.forEach((q, i) => {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.id = `history-${i}`;
    const pick = document.createElement("button");
    pick.type = "button";
    pick.className = "h-pick";
    pick.tabIndex = -1;
    pick.textContent = q;
    pick.addEventListener("mousedown", (e) => { e.preventDefault(); useHistory(q); }); // 検索欄からフォーカスを外さない
    const del = document.createElement("button");
    del.type = "button";
    del.className = "h-del";
    del.tabIndex = -1;
    del.textContent = "×";
    del.setAttribute("aria-label", `「${q}」を履歴から消す`);
    del.addEventListener("mousedown", (e) => {
      e.preventDefault();
      saveHistory(loadHistory().filter((x) => x !== q));
      showHistory();
    });
    li.append(pick, del);
    ul.append(li);
  });
  hlIndex = -1;
  ul.hidden = false;
}
function useHistory(q) {
  $("q").value = q;
  state.q = q;
  hideHistory();
  remember(q);
  search();
}
function moveHistory(step) {
  const items = $("history").children;
  if (!items.length) return;
  if (hlIndex >= 0) items[hlIndex].classList.remove("hl");
  hlIndex = (hlIndex + step + items.length) % items.length;
  items[hlIndex].classList.add("hl");
  $("q").setAttribute("aria-activedescendant", items[hlIndex].id);
}
```

- [ ] **Step 2: 検索欄と行の選択につなぐ**

`select(idx)` の中の `showPreview(state.items[idx]);` の上に足す:

```js
  remember(state.q);
```

`$("rows").addEventListener("click", …)` の上に足す:

```js
$("q").addEventListener("focus", showHistory);
$("q").addEventListener("click", showHistory);
$("q").addEventListener("blur", hideHistory);
$("q").addEventListener("input", () => { if ($("q").value) hideHistory(); else showHistory(); });
$("q").addEventListener("keydown", (e) => {
  if (e.isComposing) return; // 日本語の変換中は何もしない
  const open = !$("history").hidden;
  if (open && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
    e.preventDefault();
    e.stopPropagation(); // ふだんの↑↓（結果の行を移る）を働かせない
    moveHistory(e.key === "ArrowDown" ? 1 : -1);
    return;
  }
  if (open && e.key === "Escape") { hideHistory(); return; }
  if (e.key === "Enter") {
    if (open && hlIndex >= 0) { e.preventDefault(); useHistory(loadHistory()[hlIndex]); return; }
    remember($("q").value);
  }
});
```

- [ ] **Step 3: 見た目を足す**

`static/style.css` の `.q-wrap .field-q { flex: 1; }` の下に足す:

```css
.history {
  position: absolute; top: calc(100% + 4px); left: 0; right: 0; z-index: 20; margin: 0; padding: 4px;
  list-style: none; background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
  box-shadow: 0 8px 24px rgba(15,23,42,0.18);
}
.history[hidden] { display: none; }
.history li { display: flex; align-items: center; border-radius: 6px; }
.history li.hl, .history li:hover { background: var(--hover); }
.h-pick {
  flex: 1; min-width: 0; padding: 8px 10px; border: 0; background: transparent; color: var(--text);
  font-size: 14px; text-align: left; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.h-del { width: 32px; height: 32px; border: 0; border-radius: 6px; background: transparent; color: var(--muted); font-size: 16px; }
.h-del:hover { background: var(--surface2); color: var(--text); }
```

- [ ] **Step 4: 自動テストと画面で確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

見本フォルダのサーバで確かめること:

1. 「配管」と打って Enter → 検索欄を空にすると、下に「配管」が出る。
2. 「メモ」と打って結果の行を押す → 検索欄を空にして押すと「メモ」「配管」の順に出る。
3. 「図」と打っただけ（Enter も行の選択もしない）では履歴に残らない。
4. 履歴が出ている間、↓↑キーで行が移り、Enter でその言葉の検索になる。Esc で閉じる。結果の行は動かない。
5. 「×」でその履歴が消える。
6. 11件目を記録すると、いちばん古いものが消える（10件まで）。
7. ライト／ダークの両方で、一覧の文字が読める。

- [ ] **Step 5: コミット（ユーザーの承認後）**

```bash
git add static/app.js static/style.css
git commit -m "Add recent search history dropdown"
```

---

### Task 7: 仕上げの確認

**Files:**
- 変更なし（不具合が見つかったら該当タスクのファイルを直す）

**Interfaces:**
- Consumes: Task 1〜6 のすべて

- [ ] **Step 1: 自動テストと速さ**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件。`test_speed.py` の各検索が0.3秒未満）

- [ ] **Step 2: CSV を Excel で開く**

見本フォルダのサーバで「CSVで書き出す」を押し、保存された `検索結果_YYYYMMDD_HHMM.csv` を Excel で開く。確かめること:

1. 日本語が文字化けしない。
2. 列が「名前・フォルダのパス・フルパス・共有・種類・更新日時・サイズ（バイト）」の順。
3. `a,b.txt` が1つのセルに入る。`=SUM(1).txt` が数式にならず `'=SUM(1).txt` と文字で出る。
4. 「同じ名前があるものだけ」を押した状態で書き出すと、その3件だけが入る。

- [ ] **Step 3: 狭い画面と両方の明るさ**

内蔵ブラウザの表示幅を 760px にして、更新日の行・表の上の帯・場所の帯が折り返して読めることを、ライトとダークの両方で確かめる。確かめ終わったら表示幅を元に戻す。

- [ ] **Step 4: 後片付けの報告**

確認用のサーバを止める。確認用のファイルは scratchpad の中だけにあり、プロジェクトに残っていないことを `git status` で確かめて報告する。
