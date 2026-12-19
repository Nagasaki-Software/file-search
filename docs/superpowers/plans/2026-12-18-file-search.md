# file-search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 社内ファイルサーバの複数の共有フォルダを夜間に一覧化し、ブラウザから名前で即検索・プレビュー・UNC パスのコピーができる読み取り専用の社内 Web アプリを作る。

**Architecture:** Flask + waitress の1プロセス。一覧づくり（`indexer.py`）が `os.scandir` で UNC パスを走査して SQLite（`data/index.db`）に保存し、起動時と作り直し後にメモリへ読み込む。検索（`search.py`）は並び順ごとの番号列をあらかじめ作っておき、1回の検索は全件を1周して条件に合うものを数え、上から500件を返す。画面は素の HTML / CSS / JavaScript（`static/`）。

**Tech Stack:** Python 3.10 以上（開発PCは 3.14）、Flask 3.1.3、waitress 3.0.2、pytest 9.2.0、SQLite（Python 標準）、素の JavaScript。

**Spec:** `docs/superpowers/specs/2026-12-18-file-search-design.md`

## Global Constraints

- 画面・メッセージ・設定の説明はすべて日本語。コード中の名前は英語
- ファイルの削除・移動・名前変更・書き込みを行うコードを書かない（`data/`・`logs/`・`server_port.txt` への書き込みだけは可）
- ファイルを返す窓口は、一覧の番号（世代番号＋位置）でだけファイルを指定する。利用者からパスを受け取らない
- 検索結果は上から 500 件まで返し、合計件数も返す
- テキストのプレビューは先頭 200 KB（204,800 バイト）まで
- 30万件の一覧で、1回の検索が 0.3 秒以内
- `title.txt` が無い・1行目が空なら「ファイル検索」
- 依存部品は requirements.txt の3つだけ（Flask==3.1.3、waitress==3.0.2、pytest==9.2.0）。追加しない
- パッケージのインストール前に、利用者へ「何を・なぜ・どこに」入れるかを説明して承認を得て、package-security-scan スキルで検査する
- コミットは利用者が明示的に頼んだときだけ行う（各タスクの「コミット」手順は、許可が出ていなければ飛ばしてよい）。コミットメッセージは英語・動詞始まり
- バックスラッシュを含むコード・Windows パスは heredoc や sed で書かない。Write / Edit ツールで書き、書いた後に grep で確かめる
- `.bat` は Shift_JIS（cp932）＋ CRLF で保存する（既存アプリ digital-bulletin-board と同じ）
- テスト・画面確認では本物の共有フォルダに触れない。一時フォルダの見本を使う
- テストの実行コマンドは `.venv/Scripts/python -m pytest`（プロジェクトのフォルダで）

## Review Focus

1. **全角で入力された検索語・拡張子**（`ＰＤＦ`、全角スペース区切り、IME 変換中）— 半角と同じ結果になり、変換中の途中文字で検索が走らないこと → Task 4（`norm`）と Task 7（`isComposing`）にテストと実装あり
2. **共有フォルダ上の HTML / SVG / 実行ファイルをプレビューで開かれる** — スクリプトが動いたり、プレビュー対象外の種類が中身ごと配信されたりしないこと → Task 6 の `test_file_not_previewable_is_415` と `test_svg_has_csp`
3. **一覧の作り直し後に、古い検索結果の行をクリックする** — 別のファイルを開くのではなく「もう一度検索してください」と出ること → Task 6 の `test_stale_generation_is_409`
4. **config.json から共有フォルダを外した** — 外した共有の古い一覧が検索に出続けないこと → Task 6 の `test_removed_share_is_hidden`
5. **200 KB の境目で日本語（UTF-8）の文字が途中で切れる** — Shift_JIS と誤判定して全体が文字化けしないこと → Task 2 の `test_decode_utf8_cut_in_middle`

---

## ファイル構成

| ファイル | 責任 |
|---|---|
| `config.py` | config.json の読み込みと書き間違いの検出 |
| `title.py` | title.txt の読み込み |
| `textpreview.py` | テキストの文字コード判定 |
| `filetypes.py` | 拡張子 → 種類・アイコン・プレビュー方法・MIME の対応表 |
| `store.py` | 一覧の SQLite への保存・読み込み |
| `indexer.py` | 共有フォルダの走査、長いパス、UNC パスの組み立て、一覧づくり全体 |
| `search.py` | メモリ上の一覧と検索 |
| `reindex.py` | 一覧の作り直しの実行管理（二重実行防止・毎日の自動実行・記録） |
| `app.py` | Flask の窓口と起動処理 |
| `static/index.html` / `static/app.js` / `static/style.css` | 画面 |
| `config.sample.json` | 設定の見本 |
| `起動.bat` / `初回セットアップ.bat` | 起動と初回準備 |
| `README.md` | 使い方 |
| `tests/` | 自動テスト |

---

### Task 1: 土台づくりと設定ファイルの読み込み

**Files:**
- Create: `.gitignore`, `requirements.txt`, `pytest.ini`, `config.py`, `config.sample.json`
- Test: `tests/test_config.py`

**Interfaces:**
- Produces:
  - `class ConfigError(Exception)`
  - `@dataclass(frozen=True) class Share: name: str; path: str`
  - `@dataclass(frozen=True) class Config: shares: tuple[Share, ...]; port: int; reindex_time: str`
  - `def load_config(path: str | Path) -> Config`

- [ ] **Step 1: 土台のファイルを作る**

`.gitignore`:
```
.venv/
__pycache__/
.pytest_cache/
config.json
title.txt
data/
logs/
server_port.txt
```

`requirements.txt`:
```
Flask==3.1.3
waitress==3.0.2
pytest==9.2.0
```

`pytest.ini`:
```
[pytest]
pythonpath = .
testpaths = tests
```

`config.sample.json`（Write ツールで書く。バックスラッシュは JSON なので2つずつ）:
```json
{
  "shares": [
    { "name": "技術", "path": "\\\\fileserver\\技術" },
    { "name": "総務", "path": "\\\\fileserver\\総務" }
  ],
  "port": 8090,
  "reindex_time": "02:00"
}
```

- [ ] **Step 2: 実行環境を作り、部品を入れる（利用者の承認が必要）**

利用者に次を説明して承認を得る: 「Flask（Web アプリの土台）・waitress（社内の他のPCから使えるようにする部品）・pytest（自動テスト）を、このアプリのフォルダの中の `.venv` にだけ入れます。PC 全体には入りません」。承認後、package-security-scan スキルで `requirements.txt` を検査してから:

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
```

Expected: `Successfully installed ... Flask-3.1.3 ... waitress-3.0.2 ... pytest-9.2.0`

- [ ] **Step 3: 失敗するテストを書く**

`tests/test_config.py`:
```python
import json

import pytest

from config import ConfigError, load_config


def write(tmp_path, data):
    p = tmp_path / "config.json"
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    p.write_text(text, encoding="utf-8")
    return p


def valid():
    return {
        "shares": [{"name": "技術", "path": "\\\\fs\\技術\\"}],
        "port": 8090,
        "reindex_time": "02:00",
    }


def test_load_valid(tmp_path):
    c = load_config(write(tmp_path, valid()))
    assert c.shares[0].name == "技術"
    assert c.shares[0].path == "\\\\fs\\技術"  # 末尾の区切りは取る
    assert c.port == 8090
    assert c.reindex_time == "02:00"


def test_load_with_bom(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps(valid(), ensure_ascii=False), encoding="utf-8-sig")
    assert load_config(p).shares[0].name == "技術"


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="見つかりません"):
        load_config(tmp_path / "config.json")


def test_broken_json(tmp_path):
    with pytest.raises(ConfigError, match="書き方"):
        load_config(write(tmp_path, '{"shares": ['))


def test_empty_shares(tmp_path):
    d = valid()
    d["shares"] = []
    with pytest.raises(ConfigError, match="1つ以上"):
        load_config(write(tmp_path, d))


def test_share_without_path(tmp_path):
    d = valid()
    d["shares"] = [{"name": "技術"}]
    with pytest.raises(ConfigError, match="1 番目"):
        load_config(write(tmp_path, d))


def test_duplicate_name(tmp_path):
    d = valid()
    d["shares"].append({"name": "技術", "path": "\\\\fs\\別"})
    with pytest.raises(ConfigError, match="重複"):
        load_config(write(tmp_path, d))


def test_bad_port(tmp_path):
    d = valid()
    d["port"] = "8090"
    with pytest.raises(ConfigError, match="port"):
        load_config(write(tmp_path, d))


@pytest.mark.parametrize("t", ["2:00", "24:00", "02:60", 200])
def test_bad_time(tmp_path, t):
    d = valid()
    d["reindex_time"] = t
    with pytest.raises(ConfigError, match="reindex_time"):
        load_config(write(tmp_path, d))
```

- [ ] **Step 4: 失敗を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_config.py -v`
Expected: FAIL（`ModuleNotFoundError: No module named 'config'`）

- [ ] **Step 5: 実装する**

`config.py`:
```python
"""config.json の読み込み。書き間違いは日本語の ConfigError にする。"""
import json
import re
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Share:
    name: str
    path: str


@dataclass(frozen=True)
class Config:
    shares: tuple
    port: int
    reindex_time: str


_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def load_config(path):
    path = Path(path)
    if not path.exists():
        raise ConfigError(
            f"{path.name} が見つかりません。config.sample.json をコピーして {path.name} を作ってください。"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ConfigError(
            f"{path.name} の {e.lineno} 行目 {e.colno} 文字目あたりの書き方が正しくありません（{e.msg}）。"
        ) from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} の書き方が正しくありません。config.sample.json と同じ形にしてください。")

    raw = data.get("shares")
    if not isinstance(raw, list) or not raw:
        raise ConfigError("shares に共有フォルダを1つ以上書いてください。")
    shares = []
    seen = set()
    for i, s in enumerate(raw, 1):
        name = str(s.get("name", "")).strip() if isinstance(s, dict) else ""
        share_path = str(s.get("path", "")).strip() if isinstance(s, dict) else ""
        if not name or not share_path:
            raise ConfigError(f"shares の {i} 番目に name と path を書いてください。")
        if name in seen:
            raise ConfigError(f"shares の name「{name}」が重複しています。別の名前にしてください。")
        seen.add(name)
        shares.append(Share(name, share_path.rstrip("\\/")))

    port = data.get("port", 8090)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError("port は 1〜65535 の数字で書いてください（例: 8090）。")

    t = data.get("reindex_time", "02:00")
    if not isinstance(t, str) or not _TIME_RE.match(t):
        raise ConfigError('reindex_time は "02:00" のように 24時間表記の 時:分 で書いてください。')

    return Config(tuple(shares), port, t)
```

- [ ] **Step 6: 合格を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_config.py -v`
Expected: 全件 PASS

- [ ] **Step 7: コミット（許可がある場合のみ）**

```
git add .gitignore requirements.txt pytest.ini config.py config.sample.json tests/test_config.py
git commit -m "Add config loading with Japanese error messages"
```

---

### Task 2: タイトル・文字コード判定・種類の対応表

**Files:**
- Create: `title.py`, `textpreview.py`, `filetypes.py`
- Test: `tests/test_title.py`, `tests/test_textpreview.py`, `tests/test_filetypes.py`

**Interfaces:**
- Produces:
  - `title.DEFAULT_TITLE = "ファイル検索"`、`def read_title(path) -> str`
  - `textpreview.TEXT_LIMIT = 204800`、`def decode_text(data: bytes) -> str`
  - `filetypes.TYPE_ORDER: list[str]`（`["folder","pdf","image","video","audio","text","office","archive","cad"]`）
  - `filetypes.TYPE_LABELS: dict[str, str]`
  - `def normalize_ext(s: str) -> str`（NFKC・小文字化・先頭の点を取る）
  - `def file_type(ext: str, is_dir: bool) -> str`（上の key か `"other"`）
  - `def icon_of(ext: str, is_dir: bool) -> str`（`folder,pdf,image,video,audio,text,word,excel,powerpoint,archive,cad,other`）
  - `def preview_kind(ext: str, is_dir: bool) -> str | None`（`image,pdf,text,video,audio` か None）
  - `def mime_of(ext: str) -> str`

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_title.py`:
```python
from title import DEFAULT_TITLE, read_title


def test_missing(tmp_path):
    assert read_title(tmp_path / "title.txt") == DEFAULT_TITLE == "ファイル検索"


def test_first_line_utf8(tmp_path):
    p = tmp_path / "title.txt"
    p.write_text("技術部 ファイル検索\n2行目は無視\n", encoding="utf-8")
    assert read_title(p) == "技術部 ファイル検索"


def test_bom(tmp_path):
    p = tmp_path / "title.txt"
    p.write_text("総務の検索", encoding="utf-8-sig")
    assert read_title(p) == "総務の検索"


def test_cp932(tmp_path):
    p = tmp_path / "title.txt"
    p.write_bytes("メモ帳で保存".encode("cp932"))
    assert read_title(p) == "メモ帳で保存"


def test_empty_or_blank(tmp_path):
    p = tmp_path / "title.txt"
    p.write_text("", encoding="utf-8")
    assert read_title(p) == DEFAULT_TITLE
    p.write_text("   \n本文", encoding="utf-8")
    assert read_title(p) == DEFAULT_TITLE
```

`tests/test_textpreview.py`:
```python
from textpreview import TEXT_LIMIT, decode_text


def test_limit_value():
    assert TEXT_LIMIT == 204800


def test_decode_utf8():
    assert decode_text("日本語".encode("utf-8")) == "日本語"


def test_decode_utf8_bom():
    assert decode_text("\ufeff見出し".encode("utf-8")) == "見出し"


def test_decode_cp932():
    assert decode_text("仕様書".encode("cp932")) == "仕様書"


def test_decode_utf8_cut_in_middle():
    data = ("あ" * 10).encode("utf-8")[:-1]  # 最後の文字が途中で切れている
    assert decode_text(data) == "あ" * 9
```

`tests/test_filetypes.py`:
```python
from filetypes import (
    TYPE_LABELS, TYPE_ORDER, TYPES, file_type, icon_of, mime_of, normalize_ext, preview_kind,
)


def test_normalize_ext():
    assert normalize_ext(".DWG") == "dwg"
    assert normalize_ext("ｄｗｇ") == "dwg"
    assert normalize_ext(" pdf ") == "pdf"


def test_all_exts_are_normalized():
    for _, exts in TYPES.values():
        for e in exts:
            assert e == normalize_ext(e)


def test_labels_cover_order():
    assert TYPE_ORDER[0] == "folder"
    assert all(k in TYPE_LABELS for k in TYPE_ORDER)
    assert TYPE_LABELS["cad"] == "CAD"


def test_file_type():
    assert file_type("pdf", False) == "pdf"
    assert file_type("dwg", False) == "cad"
    assert file_type("", True) == "folder"
    assert file_type("xyz", False) == "other"


def test_icon_of():
    assert icon_of("xlsx", False) == "excel"
    assert icon_of("docx", False) == "word"
    assert icon_of("pptx", False) == "powerpoint"
    assert icon_of("", True) == "folder"
    assert icon_of("xyz", False) == "other"


def test_preview_kind():
    assert preview_kind("pdf", False) == "pdf"
    assert preview_kind("png", False) == "image"
    assert preview_kind("csv", False) == "text"
    assert preview_kind("mp4", False) == "video"
    assert preview_kind("mp3", False) == "audio"
    assert preview_kind("tif", False) is None   # ブラウザが表示できない
    assert preview_kind("mov", False) is None
    assert preview_kind("html", False) is None
    assert preview_kind("pdf", True) is None


def test_mime_of():
    assert mime_of("pdf") == "application/pdf"
    assert mime_of("svg") == "image/svg+xml"
    assert mime_of("mp4") == "video/mp4"
```

- [ ] **Step 2: 失敗を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_title.py tests/test_textpreview.py tests/test_filetypes.py -v`
Expected: FAIL（モジュールが無い）

- [ ] **Step 3: 実装する**

`title.py`:
```python
"""title.txt の1行目を画面のタイトルにする。"""
from pathlib import Path

DEFAULT_TITLE = "ファイル検索"


def read_title(path):
    try:
        data = Path(path).read_bytes()
    except OSError:
        return DEFAULT_TITLE
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp932", errors="replace")  # メモ帳の ANSI 保存
    lines = text.splitlines()
    first = lines[0].strip() if lines else ""
    return first or DEFAULT_TITLE
```

`textpreview.py`:
```python
"""テキストのプレビュー用の文字コード判定。"""

TEXT_LIMIT = 200 * 1024


def decode_text(data):
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        # 先頭 200KB で切ったため最後の1文字が途中で切れただけなら UTF-8 として読む
        if e.start >= len(data) - 3:
            try:
                return data[: e.start].decode("utf-8")
            except UnicodeDecodeError:
                pass
    return data.decode("cp932", errors="replace")
```

`filetypes.py`:
```python
"""拡張子と、種類・アイコン・プレビュー方法の対応表。追加・変更はこのファイルだけで行う。"""
import unicodedata

# key: (画面の表示名, 拡張子)
TYPES = {
    "pdf": ("PDF", {"pdf"}),
    "image": ("画像", {"jpg", "jpeg", "png", "gif", "bmp", "webp", "tif", "tiff", "svg", "heic"}),
    "video": ("動画", {"mp4", "webm", "mov", "avi", "wmv", "mkv", "m4v"}),
    "audio": ("音声", {"mp3", "wav", "m4a", "aac", "ogg", "wma", "flac"}),
    "text": ("テキスト", {"txt", "csv", "log", "md", "json", "xml", "ini", "tsv"}),
    "office": ("Office", {"doc", "docx", "xls", "xlsx", "xlsm", "ppt", "pptx"}),
    "archive": ("圧縮", {"zip", "7z", "rar", "lzh", "tar", "gz"}),
    "cad": ("CAD", {"dwg", "dxf", "jww", "jwc", "step", "stp", "iges", "igs", "3dm"}),
}
TYPE_ORDER = ["folder"] + list(TYPES)
TYPE_LABELS = {"folder": "フォルダ", **{k: v[0] for k, v in TYPES.items()}}

_OFFICE_ICONS = {
    "doc": "word", "docx": "word",
    "xls": "excel", "xlsx": "excel", "xlsm": "excel",
    "ppt": "powerpoint", "pptx": "powerpoint",
}

_PREVIEW = {
    "image": {"jpg", "jpeg", "png", "gif", "bmp", "webp", "svg"},
    "pdf": {"pdf"},
    "text": TYPES["text"][1],
    "video": {"mp4", "webm"},
    "audio": {"mp3", "wav", "m4a", "ogg"},
}

_MIME = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif",
    "bmp": "image/bmp", "webp": "image/webp", "svg": "image/svg+xml",
    "pdf": "application/pdf",
    "mp4": "video/mp4", "webm": "video/webm",
    "mp3": "audio/mpeg", "wav": "audio/wav", "m4a": "audio/mp4", "ogg": "audio/ogg",
}


def normalize_ext(s):
    return unicodedata.normalize("NFKC", s).strip().casefold().lstrip(".")


def file_type(ext, is_dir):
    if is_dir:
        return "folder"
    for key, (_, exts) in TYPES.items():
        if ext in exts:
            return key
    return "other"


def icon_of(ext, is_dir):
    t = file_type(ext, is_dir)
    if t == "office":
        return _OFFICE_ICONS[ext]
    return t


def preview_kind(ext, is_dir):
    if is_dir:
        return None
    for kind, exts in _PREVIEW.items():
        if ext in exts:
            return kind
    return None


def mime_of(ext):
    return _MIME.get(ext, "text/plain; charset=utf-8")
```

- [ ] **Step 4: 合格を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_title.py tests/test_textpreview.py tests/test_filetypes.py -v`
Expected: 全件 PASS

- [ ] **Step 5: コミット（許可がある場合のみ）**

```
git add title.py textpreview.py filetypes.py tests/test_title.py tests/test_textpreview.py tests/test_filetypes.py
git commit -m "Add title reader, text decoding and file type table"
```

---

### Task 3: 一覧の保存と共有フォルダの走査

**Files:**
- Create: `store.py`, `indexer.py`
- Test: `tests/test_store.py`, `tests/test_indexer.py`

**Interfaces:**
- Consumes: `config.Share`、`filetypes.normalize_ext`
- Produces:
  - `store.Entry`（NamedTuple: `share: str, rel_dir: str, name: str, ext: str, is_dir: bool, size: int, mtime: float`）
  - `store.save_index(db_path, entries: list[Entry], meta: dict) -> None`（別名で書いて入れ替える）
  - `store.load_index(db_path) -> tuple[list[Entry], dict]`（無ければ `([], {})`）
  - `indexer.ShareUnreachable(Exception)`
  - `indexer.long_path(p: str) -> str`
  - `indexer.unc_join(root: str, rel_dir: str, name: str = "") -> str`
  - `indexer.scan_share(share, on_progress=None) -> tuple[list[Entry], list[tuple[str, str]]]`（一覧, 飛ばした (場所, 理由)）
  - `indexer.build_index(shares, db_path, previous: list[Entry], on_progress=None, now=None) -> tuple[list[Entry], dict, list[str]]`（一覧, meta, 記録用の行）。meta は `{"built_at": "YYYY-MM-DDTHH:MM:SS", "failed_shares": [名前], "skipped_count": int}`

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_store.py`:
```python
from store import Entry, load_index, save_index


def sample():
    return [
        Entry("技術", "", "営業", "", True, 0, 1700000000.0),
        Entry("技術", "営業", "見積書.pdf", "pdf", False, 1234, 1700000100.5),
    ]


def test_roundtrip(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {"built_at": "2026-12-18T02:00:00", "failed_shares": ["総務"], "skipped_count": 2})
    entries, meta = load_index(db)
    assert entries == sample()
    assert entries[0].is_dir is True
    assert meta == {"built_at": "2026-12-18T02:00:00", "failed_shares": ["総務"], "skipped_count": 2}
    assert not (tmp_path / "index.db.tmp").exists()


def test_replace_existing(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {})
    save_index(db, sample()[:1], {"skipped_count": 0})
    entries, _ = load_index(db)
    assert len(entries) == 1


def test_leftover_tmp_is_overwritten(tmp_path):
    db = tmp_path / "index.db"
    (tmp_path / "index.db.tmp").write_bytes(b"broken")
    save_index(db, sample(), {})
    assert len(load_index(db)[0]) == 2


def test_missing(tmp_path):
    assert load_index(tmp_path / "none.db") == ([], {})
```

`tests/test_indexer.py`:
```python
import os
import sys

import pytest

from config import Share
from indexer import ShareUnreachable, build_index, long_path, scan_share, unc_join
from store import Entry, load_index


def make_tree(root):
    (root / "営業" / "2026").mkdir(parents=True)
    (root / "図面").mkdir()
    (root / "見積書_2026.pdf").write_bytes(b"%PDF-1.4")
    (root / "営業" / "2026" / "report.TXT").write_text("abc", encoding="utf-8")
    (root / "図面" / "a.dwg").write_bytes(b"x" * 10)
    return root


def test_unc_join():
    assert unc_join("\\\\fs\\技術", "", "a.pdf") == "\\\\fs\\技術\\a.pdf"
    assert unc_join("\\\\fs\\技術", "営業\\2026", "a.pdf") == "\\\\fs\\技術\\営業\\2026\\a.pdf"
    assert unc_join("\\\\fs\\技術", "営業") == "\\\\fs\\技術\\営業"
    assert unc_join("\\\\fs\\技術", "") == "\\\\fs\\技術"


def test_long_path():
    short = "\\\\fs\\s\\a.txt"
    assert long_path(short) == short
    unc = "\\\\fs\\s\\" + "a" * 300
    assert long_path(unc) == "\\\\?\\UNC\\fs\\s\\" + "a" * 300
    local = "C:\\" + "b" * 300
    assert long_path(local) == "\\\\?\\C:\\" + "b" * 300
    assert long_path(long_path(local)) == long_path(local)


def test_scan_share(tmp_path):
    root = make_tree(tmp_path / "share")
    entries, skipped = scan_share(Share("技術", str(root)))
    assert skipped == []
    by_name = {e.name: e for e in entries}
    assert set(by_name) == {"営業", "2026", "図面", "見積書_2026.pdf", "report.TXT", "a.dwg"}
    rep = by_name["report.TXT"]
    assert rep.share == "技術"
    assert rep.rel_dir == "営業\\2026"
    assert rep.ext == "txt"
    assert rep.is_dir is False and rep.size == 3
    assert by_name["営業"].is_dir is True and by_name["営業"].size == 0 and by_name["営業"].ext == ""
    assert by_name["見積書_2026.pdf"].rel_dir == ""


def test_scan_progress(tmp_path):
    root = tmp_path / "share"
    root.mkdir()
    for i in range(2500):
        (root / f"f{i}.txt").write_bytes(b"")
    seen = []
    scan_share(Share("技術", str(root)), on_progress=seen.append)
    assert seen == [1000, 2000]


def test_unreadable_subfolder_is_skipped(tmp_path, monkeypatch):
    root = make_tree(tmp_path / "share")
    real = os.scandir

    def fake(p):
        if str(p).endswith("図面"):
            raise PermissionError(13, "アクセスが拒否されました")
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    entries, skipped = scan_share(Share("技術", str(root)))
    names = {e.name for e in entries}
    assert "a.dwg" not in names
    assert "図面" in names and "report.TXT" in names
    assert len(skipped) == 1 and skipped[0][0].endswith("図面")


def test_unreachable_share(tmp_path):
    with pytest.raises(ShareUnreachable):
        scan_share(Share("技術", str(tmp_path / "nothing")))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows のパス長制限の確認")
def test_long_path_is_scanned(tmp_path):
    root = tmp_path / "share"
    deep = str(root)
    for _ in range(6):
        deep += "\\" + "d" * 50
    os.makedirs(long_path(deep))
    with open(long_path(deep + "\\deep.txt"), "wb") as f:
        f.write(b"x")
    entries, skipped = scan_share(Share("技術", str(root)))
    assert skipped == []
    assert "deep.txt" in {e.name for e in entries}


def test_build_index_keeps_previous_for_unreachable_share(tmp_path):
    root = make_tree(tmp_path / "share")
    old = [Entry("総務", "", "古い.pdf", "pdf", False, 1, 1.0), Entry("技術", "", "消えた.pdf", "pdf", False, 1, 1.0)]
    shares = [Share("技術", str(root)), Share("総務", str(tmp_path / "down"))]
    db = tmp_path / "index.db"
    entries, meta, log = build_index(shares, db, old)
    names = {e.name for e in entries}
    assert "古い.pdf" in names          # 読めなかった共有は前回分を残す
    assert "消えた.pdf" not in names    # 読めた共有は新しい内容だけ
    assert "a.dwg" in names
    assert meta["failed_shares"] == ["総務"]
    assert meta["skipped_count"] == 0
    assert any("総務" in line for line in log)
    assert load_index(db)[0] == entries


def test_build_index_progress_accumulates(tmp_path):
    a = tmp_path / "a"
    b = tmp_path / "b"
    a.mkdir()
    b.mkdir()
    for i in range(1000):
        (a / f"{i}.txt").write_bytes(b"")
        (b / f"{i}.txt").write_bytes(b"")
    seen = []
    build_index([Share("A", str(a)), Share("B", str(b))], tmp_path / "i.db", [], on_progress=seen.append)
    assert seen == [1000, 2000]
```

- [ ] **Step 2: 失敗を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_store.py tests/test_indexer.py -v`
Expected: FAIL（モジュールが無い）

- [ ] **Step 3: 実装する**

`store.py`:
```python
"""一覧を SQLite に保存・読み込みする。書き込みは別名に書いてから入れ替える。"""
import json
import os
import sqlite3
from pathlib import Path
from typing import NamedTuple


class Entry(NamedTuple):
    share: str
    rel_dir: str
    name: str
    ext: str
    is_dir: bool
    size: int
    mtime: float


_SCHEMA = """
CREATE TABLE entries (share TEXT, rel_dir TEXT, name TEXT, ext TEXT, is_dir INTEGER, size INTEGER, mtime REAL);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
"""


def save_index(db_path, entries, meta):
    db_path = Path(db_path)
    tmp = db_path.with_name(db_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()  # 前回失敗したときの作りかけ
    con = sqlite3.connect(tmp)
    try:
        con.executescript(_SCHEMA)
        con.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?)", entries)
        con.executemany(
            "INSERT INTO meta VALUES (?,?)",
            [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()],
        )
        con.commit()
    finally:
        con.close()
    os.replace(tmp, db_path)


def load_index(db_path):
    db_path = Path(db_path)
    if not db_path.exists():
        return [], {}
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT share, rel_dir, name, ext, is_dir, size, mtime FROM entries ORDER BY rowid").fetchall()
        meta = {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM meta")}
    finally:
        con.close()
    return [Entry(s, r, n, e, bool(d), z, m) for s, r, n, e, d, z, m in rows], meta
```

`indexer.py`（Write ツールで書く。バックスラッシュに注意）:
```python
"""共有フォルダを走査して一覧を作る。"""
import os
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
            is_junction = getattr(de, "is_junction", lambda: False)()
            if is_dir and not is_junction:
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
```

- [ ] **Step 4: 合格を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_store.py tests/test_indexer.py -v`
Expected: 全件 PASS。`grep -n '\\\\' indexer.py` でバックスラッシュが崩れていないか目視する

- [ ] **Step 5: コミット（許可がある場合のみ）**

```
git add store.py indexer.py tests/test_store.py tests/test_indexer.py
git commit -m "Add share scanning and index storage"
```

---

### Task 4: 検索

**Files:**
- Create: `search.py`
- Test: `tests/test_search.py`, `tests/test_speed.py`

**Interfaces:**
- Consumes: `store.Entry`、`filetypes.file_type`、`filetypes.normalize_ext`
- Produces:
  - `search.norm(s: str) -> str`（NFKC + casefold）
  - `search.LIMIT = 500`
  - `class SearchIndex: __init__(entries: list[Entry])`、属性 `entries`、`search(q="", exts="", ftype="", share="", sort="name", desc=False, limit=LIMIT) -> tuple[int, list[int]]`（合計件数, entries の位置の並び）
  - `sort` は `name` / `path` / `mtime` / `size`。それ以外は `name`

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_search.py`:
```python
from search import LIMIT, SearchIndex, norm
from store import Entry


def E(name, share="技術", rel="", is_dir=False, size=0, mtime=0.0):
    ext = "" if is_dir else (name.rsplit(".", 1)[1].lower() if "." in name else "")
    return Entry(share, rel, name, ext, is_dir, size, mtime)


ENTRIES = [
    E("見積書_2026.pdf", size=300, mtime=3.0),
    E("見積書_2025.pdf", size=100, mtime=1.0),
    E("2026年度 計画.xlsx", rel="計画", size=200, mtime=2.0),
    E("図面", is_dir=True, mtime=5.0),
    E("A棟.DWG", rel="図面", size=50, mtime=4.0),
    E("写真.jpg", share="総務", size=400, mtime=6.0),
    E("readme", share="総務", size=10, mtime=7.0),
]


def names(idx, hits):
    return [idx.entries[i].name for i in hits]


def test_norm():
    assert norm("ＰＤＦ　ﾃｽﾄ") == "pdf テスト"


def test_all_terms_must_match():
    idx = SearchIndex(ENTRIES)
    total, hits = idx.search("見積 2026")
    assert total == 1 and names(idx, hits) == ["見積書_2026.pdf"]


def test_fullwidth_space_and_case():
    idx = SearchIndex(ENTRIES)
    assert idx.search("見積　２０２５")[0] == 1
    assert idx.search("a棟")[0] == 1


def test_name_only_not_folder_path():
    idx = SearchIndex(ENTRIES)
    total, hits = idx.search("図面")
    assert names(idx, hits) == ["図面"]  # 「図面」フォルダの中の A棟.DWG は出ない


def test_folders_are_included():
    idx = SearchIndex(ENTRIES)
    assert "図面" in names(idx, idx.search("")[1])


def test_ext_filter_any_of():
    idx = SearchIndex(ENTRIES)
    assert sorted(names(idx, idx.search(exts="dwg .JPG")[1])) == ["A棟.DWG", "写真.jpg"]
    assert idx.search(exts="ｐｄｆ")[0] == 2


def test_type_filter():
    idx = SearchIndex(ENTRIES)
    assert names(idx, idx.search(ftype="folder")[1]) == ["図面"]
    assert names(idx, idx.search(ftype="cad")[1]) == ["A棟.DWG"]
    assert idx.search(ftype="pdf", exts="dwg")[0] == 0  # 両方の条件に合うものだけ


def test_share_filter():
    idx = SearchIndex(ENTRIES)
    assert idx.search(share="総務")[0] == 2


def test_sort():
    idx = SearchIndex(ENTRIES)
    assert names(idx, idx.search(sort="size", desc=True)[1])[0] == "写真.jpg"
    assert names(idx, idx.search(sort="mtime")[1])[0] == "見積書_2025.pdf"
    assert names(idx, idx.search(sort="mtime", desc=True)[1])[0] == "readme"
    path_order = names(idx, idx.search(sort="path")[1])
    assert path_order.index("A棟.DWG") > path_order.index("図面")
    assert names(idx, idx.search(sort="bogus")[1]) == names(idx, idx.search(sort="name")[1])


def test_limit_and_total():
    many = [E(f"f{i:04}.txt") for i in range(1200)]
    idx = SearchIndex(many)
    total, hits = idx.search("f")
    assert total == 1200 and len(hits) == LIMIT == 500
    assert names(idx, hits)[0] == "f0000.txt"


def test_empty_index():
    assert SearchIndex([]).search("x") == (0, [])
```

`tests/test_speed.py`:
```python
import random
import time

from search import SearchIndex
from store import Entry

WORDS = ["見積", "図面", "報告書", "議事録", "仕様", "2024", "2025", "2026", "A棟", "B棟", "検査", "写真"]
EXTS = ["pdf", "xlsx", "docx", "dwg", "jpg", "txt", "", "png"]


def build(n=300_000):
    rnd = random.Random(1)
    out = []
    for i in range(n):
        ext = rnd.choice(EXTS)
        name = "_".join(rnd.sample(WORDS, 3)) + f"_{i}" + (f".{ext}" if ext else "")
        out.append(Entry(rnd.choice(["技術", "総務", "営業"]), f"d{i % 500}\\s{i % 37}", name, ext, ext == "", 0 if ext == "" else rnd.randint(1, 10**8), rnd.random() * 1e9))
    return out


def test_search_speed():
    idx = SearchIndex(build())
    cases = [
        dict(q="見積"),
        dict(q="図面 2026"),
        dict(exts="dwg"),
        dict(q="", sort="size", desc=True),
        dict(q="存在しない語"),
    ]
    for c in cases:
        t = time.perf_counter()
        idx.search(**c)
        elapsed = time.perf_counter() - t
        assert elapsed < 0.3, f"{c}: {elapsed:.3f}秒"
```

- [ ] **Step 2: 失敗を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_search.py tests/test_speed.py -v`
Expected: FAIL（モジュールが無い）

- [ ] **Step 3: 実装する**

`search.py`:
```python
"""メモリ上の一覧から探す。並び順ごとの番号列を最初に作っておき、検索のたびに並べ替えない。"""
import unicodedata

from filetypes import file_type, normalize_ext

LIMIT = 500


def norm(s):
    return unicodedata.normalize("NFKC", s).casefold()


class SearchIndex:
    def __init__(self, entries):
        self.entries = entries
        self._names = [norm(e.name) for e in entries]
        self._types = [file_type(e.ext, e.is_dir) for e in entries]
        dirs = [norm(e.rel_dir) for e in entries]
        n = range(len(entries))
        self._orders = {
            "name": sorted(n, key=lambda i: self._names[i]),
            "path": sorted(n, key=lambda i: (entries[i].share, dirs[i], self._names[i])),
            "mtime": sorted(n, key=lambda i: entries[i].mtime),
            "size": sorted(n, key=lambda i: entries[i].size),
        }

    def search(self, q="", exts="", ftype="", share="", sort="name", desc=False, limit=LIMIT):
        terms = norm(q).split()
        ext_set = {normalize_ext(x) for x in norm(exts).split()} - {""}
        order = self._orders.get(sort, self._orders["name"])
        entries, names, types = self.entries, self._names, self._types
        total = 0
        hits = []
        for i in reversed(order) if desc else order:
            e = entries[i]
            if share and e.share != share:
                continue
            if ftype and types[i] != ftype:
                continue
            if ext_set and (e.is_dir or e.ext not in ext_set):
                continue
            if terms:
                nm = names[i]
                if not all(t in nm for t in terms):
                    continue
            total += 1
            if len(hits) < limit:
                hits.append(i)
        return total, hits
```

- [ ] **Step 4: 合格を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_search.py tests/test_speed.py -v`
Expected: 全件 PASS。速さのテストが落ちたら、落ちたケースと秒数を利用者に報告し、対策（例: 検索語を含む名前を先に `str.find` でまとめて探す）を相談する。0.3 秒の基準は緩めない

- [ ] **Step 5: コミット（許可がある場合のみ）**

```
git add search.py tests/test_search.py tests/test_speed.py
git commit -m "Add in-memory search with presorted orders"
```

---

### Task 5: 一覧の作り直しの管理

**Files:**
- Create: `reindex.py`
- Test: `tests/test_reindex.py`

**Interfaces:**
- Consumes: `indexer.build_index`、`config.Config`
- Produces:
  - `class Reindexer: __init__(shares, reindex_time: str, db_path, log_dir, on_done: Callable[[list[Entry], dict], None], get_previous: Callable[[], list[Entry]])`
  - 属性 `running: bool`、`progress: int`、`last_error: str | None`
  - `start() -> bool`（始めたら True、実行中なら False）
  - `join(timeout=None) -> None`（テスト用。走っているスレッドを待つ）
  - `tick(now: datetime) -> None`（時刻が `reindex_time` で、その日まだなら start）
  - `start_scheduler() -> None`（20秒ごとに tick する見張りスレッドを起動）
  - 記録: `log_dir/index_YYYYMMDD.log` に追記（UTF-8）

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_reindex.py`:
```python
import threading
from datetime import datetime

import reindex
from config import Share
from reindex import Reindexer


def make(tmp_path, done):
    root = tmp_path / "share"
    root.mkdir(exist_ok=True)
    (root / "a.pdf").write_bytes(b"x")
    return Reindexer(
        [Share("技術", str(root)), Share("総務", str(tmp_path / "down"))],
        "02:00",
        tmp_path / "index.db",
        tmp_path / "logs",
        lambda entries, meta: done.append((entries, meta)),
        lambda: [],
    )


def test_run_and_log(tmp_path):
    done = []
    r = make(tmp_path, done)
    assert r.start() is True
    r.join(10)
    assert r.running is False
    assert [e.name for e in done[0][0]] == ["a.pdf"]
    assert done[0][1]["failed_shares"] == ["総務"]
    logs = list((tmp_path / "logs").glob("index_*.log"))
    assert len(logs) == 1 and "総務" in logs[0].read_text(encoding="utf-8")


def test_no_double_run(tmp_path, monkeypatch):
    gate = threading.Event()

    def slow(*a, **k):
        gate.wait(5)
        return [], {"built_at": "x", "failed_shares": [], "skipped_count": 0}, []

    monkeypatch.setattr(reindex, "build_index", slow)
    r = make(tmp_path, [])
    assert r.start() is True
    assert r.running is True
    assert r.start() is False
    gate.set()
    r.join(5)
    assert r.start() is True
    r.join(5)


def test_failure_keeps_running_false_and_records_error(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("ディスクがいっぱい")

    monkeypatch.setattr(reindex, "build_index", boom)
    done = []
    r = make(tmp_path, done)
    r.start()
    r.join(5)
    assert done == []
    assert r.running is False
    assert "ディスクがいっぱい" in r.last_error


def test_tick_once_per_day(tmp_path, monkeypatch):
    calls = []
    r = make(tmp_path, [])
    monkeypatch.setattr(r, "start", lambda: calls.append(1) or True)
    r.tick(datetime(2026, 12, 18, 1, 59))
    r.tick(datetime(2026, 12, 18, 2, 0, 5))
    r.tick(datetime(2026, 12, 18, 2, 0, 40))
    r.tick(datetime(2026, 12, 19, 2, 0, 1))
    assert len(calls) == 2
```

- [ ] **Step 2: 失敗を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_reindex.py -v`
Expected: FAIL（モジュールが無い）

- [ ] **Step 3: 実装する**

`reindex.py`:
```python
"""一覧の作り直しを1つずつ実行し、毎日決まった時刻にも実行する。"""
import threading
import time
from datetime import datetime
from pathlib import Path

from indexer import build_index


class Reindexer:
    def __init__(self, shares, reindex_time, db_path, log_dir, on_done, get_previous):
        self.shares = shares
        self.reindex_time = reindex_time
        self.db_path = Path(db_path)
        self.log_dir = Path(log_dir)
        self.on_done = on_done
        self.get_previous = get_previous
        self.running = False
        self.progress = 0
        self.last_error = None
        self._lock = threading.Lock()
        self._thread = None
        self._last_auto_date = None

    def start(self):
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.progress = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def join(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    def _set_progress(self, n):
        self.progress = n

    def _run(self):
        try:
            entries, meta, log = build_index(
                self.shares, self.db_path, self.get_previous(), on_progress=self._set_progress
            )
            self._write_log([f"一覧を作り直しました: {len(entries)}件"] + log)
            self.on_done(entries, meta)
            self.last_error = None
        except Exception as e:  # 失敗しても前の一覧で使い続ける
            self.last_error = f"{type(e).__name__}: {e}"
            self._write_log([f"[失敗] 一覧の作り直しに失敗しました: {self.last_error}"])
        finally:
            self.running = False

    def _write_log(self, lines):
        self.log_dir.mkdir(parents=True, exist_ok=True)
        now = datetime.now()
        path = self.log_dir / f"index_{now:%Y%m%d}.log"
        with open(path, "a", encoding="utf-8") as f:
            for line in lines:
                f.write(f"{now:%Y-%m-%d %H:%M:%S} {line}\n")

    def tick(self, now):
        if now.strftime("%H:%M") == self.reindex_time and self._last_auto_date != now.date():
            self._last_auto_date = now.date()
            self.start()

    def start_scheduler(self):
        def loop():
            while True:
                self.tick(datetime.now())
                time.sleep(20)

        threading.Thread(target=loop, daemon=True).start()
```

- [ ] **Step 4: 合格を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_reindex.py -v`
Expected: 全件 PASS

- [ ] **Step 5: コミット（許可がある場合のみ）**

```
git add reindex.py tests/test_reindex.py
git commit -m "Add reindex runner with daily schedule"
```

---

### Task 6: サーバの窓口（API）と起動処理

**Files:**
- Create: `app.py`、`static/index.html`（この段階では `{{TITLE}}` を2か所含む最小のもの。Task 7 で完成させる）
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: Task 1〜5 のすべて
- Produces:
  - `app.create_app(base_dir, config=None, start_background=True) -> Flask`
  - `app.extensions["file_search"]` = `{"reindexer": Reindexer, "state": dict}`（`state["snap"]` = `(gen: int, SearchIndex)`、`state["meta"]` = dict）
  - 窓口（JSON の形は Task 7 の画面がそのまま使う）:
    - `GET /` → HTML（`{{TITLE}}` を title.txt の1行目で置換、HTML エスケープ）
    - `GET /api/health` → `{"app": "file-search"}`
    - `GET /api/search?q=&ext=&type=&share=&sort=name|path|mtime|size&order=asc|desc` → `{"gen": int, "total": int, "items": [{"id": int, "name": str, "folder": str, "path": str, "share": str, "is_dir": bool, "size": int|null, "mtime": float, "icon": str, "preview": str|null}]}`
    - `GET /api/file/<gen>/<id>` → ファイルの中身（プレビュー対象外は 415、世代違いは 409、範囲外・見つからないは 404、開けないは 403。エラーは `{"error": 日本語}`）
    - `GET /api/text/<gen>/<id>` → `{"text": str, "truncated": bool}`
    - `GET /api/status` → `{"built_at": str|null, "count": int, "failed_shares": [str], "skipped_count": int, "running": bool, "progress": int, "last_error": str|null, "shares": [str], "types": [{"key": str, "label": str}]}`
    - `POST /api/reindex` → `{"started": bool}`
  - `app.main()`（設定を読んで waitress で起動）

- [ ] **Step 1: 最小の画面ファイルを作る**

`static/index.html`:
```html
<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8"><title>{{TITLE}}</title></head>
<body><h1>{{TITLE}}</h1></body></html>
```

- [ ] **Step 2: 失敗するテストを書く**

`tests/test_app.py`:
```python
import os

import pytest

from app import create_app
from config import Config, Share


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "share"
    (root / "営業").mkdir(parents=True)
    (root / "営業" / "見積書.pdf").write_bytes(b"%PDF-1.4 test")
    (root / "メモ.txt").write_bytes("社内メモ".encode("cp932"))
    (root / "大きい.txt").write_bytes(b"a" * (200 * 1024 + 10))
    (root / "図.svg").write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    (root / "動画.mp4").write_bytes(bytes(range(256)) * 4)
    (root / "図面.dwg").write_bytes(b"dwg")
    (root / "危険.html").write_bytes(b"<script>alert(1)</script>")
    base = tmp_path / "app"
    base.mkdir()
    (base / "title.txt").write_text("<b>技術&総務</b>", encoding="utf-8")
    config = Config((Share("技術", str(root)),), 8090, "02:00")
    app = create_app(base, config, start_background=False)
    ext = app.extensions["file_search"]
    ext["reindexer"].start()
    ext["reindexer"].join(10)
    return app.test_client(), root, base, config


def find(client, name):
    data = client.get("/api/search", query_string={"q": name}).get_json()
    item = next(i for i in data["items"] if i["name"] == name)
    return data["gen"], item


def test_index_page_title_escaped(env):
    client, *_ = env
    html = client.get("/").get_data(as_text=True)
    assert html.count("&lt;b&gt;技術&amp;総務&lt;/b&gt;") == 2
    assert "<b>" not in html


def test_health(env):
    assert env[0].get("/api/health").get_json() == {"app": "file-search"}


def test_search_item_shape(env):
    client, root, *_ = env
    gen, item = find(client, "見積書.pdf")
    assert item["path"] == str(root) + "\\営業\\見積書.pdf"
    assert item["folder"] == str(root) + "\\営業"
    assert item["share"] == "技術"
    assert item["icon"] == "pdf" and item["preview"] == "pdf"
    assert item["is_dir"] is False and item["size"] == 13
    _, folder = find(client, "営業")
    assert folder["is_dir"] is True and folder["size"] is None and folder["folder"] == str(root)


def test_search_params(env):
    client, *_ = env
    d = client.get("/api/search", query_string={"ext": "txt", "sort": "size", "order": "desc"}).get_json()
    assert [i["name"] for i in d["items"]] == ["大きい.txt", "メモ.txt"]
    assert client.get("/api/search", query_string={"type": "folder"}).get_json()["total"] == 1


def test_file_pdf(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    r = client.get(f"/api/file/{gen}/{item['id']}")
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data == b"%PDF-1.4 test"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_file_range_for_video(env):
    client, *_ = env
    gen, item = find(client, "動画.mp4")
    r = client.get(f"/api/file/{gen}/{item['id']}", headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.data) == 10


def test_svg_has_csp(env):
    client, *_ = env
    gen, item = find(client, "図.svg")
    r = client.get(f"/api/file/{gen}/{item['id']}")
    assert "script-src 'none'" in r.headers["Content-Security-Policy"]


def test_file_not_previewable_is_415(env):
    client, *_ = env
    for name in ("図面.dwg", "危険.html", "営業"):
        gen, item = find(client, name)
        r = client.get(f"/api/file/{gen}/{item['id']}")
        assert r.status_code == 415
        assert "プレビューできません" in r.get_json()["error"]


def test_stale_generation_is_409(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    r = client.get(f"/api/file/{gen + 1}/{item['id']}")
    assert r.status_code == 409
    assert "もう一度検索" in r.get_json()["error"]


def test_out_of_range_is_404(env):
    client, *_ = env
    gen, _ = find(client, "見積書.pdf")
    assert client.get(f"/api/file/{gen}/99999").status_code == 404


def test_deleted_file_is_404(env):
    client, root, *_ = env
    gen, item = find(client, "見積書.pdf")
    os.remove(root / "営業" / "見積書.pdf")
    r = client.get(f"/api/file/{gen}/{item['id']}")
    assert r.status_code == 404
    assert "移動・削除" in r.get_json()["error"]
    r = client.get(f"/api/text/{gen}/{item['id']}")
    assert r.status_code == 415  # pdf はテキストのプレビュー対象外


def test_text_cp932(env):
    client, *_ = env
    gen, item = find(client, "メモ.txt")
    d = client.get(f"/api/text/{gen}/{item['id']}").get_json()
    assert d == {"text": "社内メモ", "truncated": False}


def test_text_truncated(env):
    client, *_ = env
    gen, item = find(client, "大きい.txt")
    d = client.get(f"/api/text/{gen}/{item['id']}").get_json()
    assert d["truncated"] is True and len(d["text"]) == 200 * 1024


def test_status_and_reindex(env):
    client, *_ = env
    s = client.get("/api/status").get_json()
    assert s["count"] == 8
    assert s["shares"] == ["技術"]
    assert s["types"][0] == {"key": "folder", "label": "フォルダ"}
    assert s["running"] is False and s["failed_shares"] == [] and s["built_at"]
    assert client.post("/api/reindex").get_json() == {"started": True}


def test_generation_increases_after_reindex(env):
    client, *_ = env
    gen1, _ = find(client, "見積書.pdf")
    client.post("/api/reindex")
    client.application.extensions["file_search"]["reindexer"].join(10)
    gen2, _ = find(client, "見積書.pdf")
    assert gen2 == gen1 + 1


def test_removed_share_is_hidden(env, tmp_path):
    _, root, base, _ = env
    other = Config((Share("総務", str(tmp_path / "other")),), 8090, "02:00")
    client = create_app(base, other, start_background=False).test_client()
    assert client.get("/api/search").get_json()["total"] == 0
```

- [ ] **Step 3: 失敗を確かめる**

Run: `.venv/Scripts/python -m pytest tests/test_app.py -v`
Expected: FAIL（`No module named 'app'`）

- [ ] **Step 4: 実装する**

`app.py`:
```python
"""file-search の Web サーバ。"""
import socket
import sys
import threading
from pathlib import Path

from flask import Flask, jsonify, request, send_file
from markupsafe import escape

from config import ConfigError, load_config
from filetypes import TYPE_LABELS, TYPE_ORDER, icon_of, mime_of, preview_kind
from indexer import long_path, unc_join
from reindex import Reindexer
from search import SearchIndex
from store import load_index
from textpreview import TEXT_LIMIT, decode_text
from title import read_title

APP_DIR = Path(__file__).resolve().parent

MSG_STALE = "一覧が更新されました。もう一度検索してください。"
MSG_NOT_FOUND = "ファイルが見つかりません（一覧の作成後に移動・削除された可能性があります）。"
MSG_CANNOT_OPEN = "ファイルを開けませんでした。"
MSG_NO_PREVIEW = "この種類はプレビューできません。"


def _error(message, status):
    return jsonify({"error": message}), status


def create_app(base_dir, config=None, start_background=True):
    base_dir = Path(base_dir)
    config = config or load_config(base_dir / "config.json")
    share_paths = {s.name: s.path for s in config.shares}
    db_path = base_dir / "data" / "index.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    entries, meta = load_index(db_path)
    entries = [e for e in entries if e.share in share_paths]  # config から外した共有は出さない
    state = {"snap": (1, SearchIndex(entries)), "meta": meta}
    swap_lock = threading.Lock()

    def on_done(new_entries, new_meta):
        new_index = SearchIndex(new_entries)
        with swap_lock:
            state["snap"] = (state["snap"][0] + 1, new_index)
            state["meta"] = new_meta

    reindexer = Reindexer(
        list(config.shares), config.reindex_time, db_path, base_dir / "logs",
        on_done, lambda: state["snap"][1].entries,
    )

    app = Flask(__name__, root_path=str(APP_DIR))
    app.extensions["file_search"] = {"reindexer": reindexer, "state": state}

    def item_json(i, e):
        root = share_paths[e.share]
        return {
            "id": i,
            "name": e.name,
            "folder": unc_join(root, e.rel_dir),
            "path": unc_join(root, e.rel_dir, e.name),
            "share": e.share,
            "is_dir": e.is_dir,
            "size": None if e.is_dir else e.size,
            "mtime": e.mtime,
            "icon": icon_of(e.ext, e.is_dir),
            "preview": preview_kind(e.ext, e.is_dir),
        }

    def lookup(gen, i):
        """(entry, パス) か、エラーの応答を返す。"""
        cur_gen, index = state["snap"]
        if gen != cur_gen:
            return None, _error(MSG_STALE, 409)
        if not 0 <= i < len(index.entries):
            return None, _error(MSG_NOT_FOUND, 404)
        e = index.entries[i]
        return (e, unc_join(share_paths[e.share], e.rel_dir, e.name)), None

    @app.get("/")
    def page():
        html = (APP_DIR / "static" / "index.html").read_text(encoding="utf-8")
        title = str(escape(read_title(base_dir / "title.txt")))
        return html.replace("{{TITLE}}", title), 200, {
            "Content-Type": "text/html; charset=utf-8",
            "Cache-Control": "no-store",
        }

    @app.get("/api/health")
    def health():
        return {"app": "file-search"}

    @app.get("/api/search")
    def api_search():
        a = request.args
        gen, index = state["snap"]
        total, hits = index.search(
            q=a.get("q", ""), exts=a.get("ext", ""), ftype=a.get("type", ""),
            share=a.get("share", ""), sort=a.get("sort", "name"), desc=a.get("order") == "desc",
        )
        return {"gen": gen, "total": total, "items": [item_json(i, index.entries[i]) for i in hits]}

    @app.get("/api/file/<int:gen>/<int:i>")
    def api_file(gen, i):
        found, err = lookup(gen, i)
        if err:
            return err
        e, path = found
        if preview_kind(e.ext, e.is_dir) is None:
            return _error(MSG_NO_PREVIEW, 415)
        try:
            resp = send_file(long_path(path), mimetype=mime_of(e.ext), conditional=True)
        except FileNotFoundError:
            return _error(MSG_NOT_FOUND, 404)
        except OSError:
            return _error(MSG_CANNOT_OPEN, 403)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        if e.ext == "svg":  # SVG の中のスクリプトを動かさない
            resp.headers["Content-Security-Policy"] = "script-src 'none'"
        return resp

    @app.get("/api/text/<int:gen>/<int:i>")
    def api_text(gen, i):
        found, err = lookup(gen, i)
        if err:
            return err
        e, path = found
        if preview_kind(e.ext, e.is_dir) != "text":
            return _error(MSG_NO_PREVIEW, 415)
        try:
            with open(long_path(path), "rb") as f:
                data = f.read(TEXT_LIMIT + 1)
        except FileNotFoundError:
            return _error(MSG_NOT_FOUND, 404)
        except OSError:
            return _error(MSG_CANNOT_OPEN, 403)
        return {"text": decode_text(data[:TEXT_LIMIT]), "truncated": len(data) > TEXT_LIMIT}

    @app.get("/api/status")
    def api_status():
        _, index = state["snap"]
        m = state["meta"]
        return {
            "built_at": m.get("built_at"),
            "count": len(index.entries),
            "failed_shares": m.get("failed_shares", []),
            "skipped_count": m.get("skipped_count", 0),
            "running": reindexer.running,
            "progress": reindexer.progress,
            "last_error": reindexer.last_error,
            "shares": [s.name for s in config.shares],
            "types": [{"key": k, "label": TYPE_LABELS[k]} for k in TYPE_ORDER],
        }

    @app.post("/api/reindex")
    def api_reindex():
        return {"started": reindexer.start()}

    if start_background:
        reindexer.start_scheduler()
        if not db_path.exists():
            reindexer.start()  # 初回は一覧が無いのですぐ作る

    return app


def main():
    try:
        config = load_config(APP_DIR / "config.json")
    except ConfigError as e:
        print(f"[設定のエラー] {e}")
        sys.exit(1)
    from waitress import serve

    app = create_app(APP_DIR, config)
    (APP_DIR / "server_port.txt").write_text(str(config.port), encoding="ascii")
    print(f"ファイル検索を起動しました。ほかのPCからは http://{socket.gethostname()}:{config.port} を開いてください。")
    serve(app, host="0.0.0.0", port=config.port, threads=8)


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: 合格を確かめる**

Run: `.venv/Scripts/python -m pytest -v`
Expected: 全テスト PASS（Task 1〜6 の分すべて）

- [ ] **Step 6: コミット（許可がある場合のみ）**

```
git add app.py static/index.html tests/test_app.py
git commit -m "Add web API for search, preview and reindex"
```

---

### Task 7: 画面

**Files:**
- Modify: `static/index.html`（全体を置き換え）
- Create: `static/app.js`, `static/style.css`

**Interfaces:**
- Consumes: Task 6 の窓口と JSON の形（そのまま使う）

見た目は利用者の指定により、**Claude Design で作った Mac 風の画面デザイン**に合わせる（CLAUDE.md の ui-ux-pro-max / frontend-design より利用者の今回の指定を優先する）。下の index.html・app.js・style.css は「動く初期値」で、Step 0 で承認されたデザインに合わせて style.css（必要なら index.html の並び）を置き換える。id・class 名と app.js の動きは変えない（変えるなら app.js も同時に直し、Task 6 のテストを通す）。

- [ ] **Step 0: Mac 風の画面デザインを Claude Design で作り、承認を得る**

`mcp__claude-artifacts__guide` を intent `design` で呼び、その指示に従って画面デザインを作る。内容は設計書 7 章の配置（タイトル・検索欄と拡張子欄・種類と共有のボタン・結果の表・右のプレビュー・下の帯）と、種類ごとのアイコン12種。Mac 風の目安: 明るい灰色の窓枠、左上の3色の丸、角の丸いパネル、すりガラス風の上部バー、Finder のような表の行（選択行は青）、丸みのある押しボタン、システムフォント風の文字（Windows で表示するので `-apple-system, "Segoe UI Variable", "Yu Gothic UI"` の順で指定する）。利用者に見てもらい、承認後にそのデザインの色・余白・角丸・影を style.css に写す。

- [ ] **Step 1: index.html を書く**

`static/index.html`:
```html
<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{TITLE}}</title>
<link rel="stylesheet" href="/static/style.css">
</head>
<body>
<header><h1>{{TITLE}}</h1></header>
<section id="controls">
  <div class="row">
    <input id="q" type="search" autocomplete="off" autofocus
           placeholder="ファイル名・フォルダ名（スペースで区切ると、全部を含むものに絞り込み）">
    <input id="ext" type="search" autocomplete="off" placeholder="拡張子（例: dwg pdf）">
  </div>
  <div class="row"><span class="lbl">種類</span><div id="types" class="chips"></div></div>
  <div class="row"><span class="lbl">共有</span><div id="shares" class="chips"></div></div>
</section>
<main>
  <section id="results">
    <div id="count">&nbsp;</div>
    <div class="table-wrap">
      <table>
        <thead><tr>
          <th class="c-icon"></th>
          <th data-sort="name">名前</th>
          <th data-sort="path">場所</th>
          <th class="c-share">共有</th>
          <th data-sort="mtime" class="c-date">更新日時</th>
          <th data-sort="size" class="c-size">サイズ</th>
        </tr></thead>
        <tbody id="rows"></tbody>
      </table>
    </div>
  </section>
  <aside id="preview">
    <div id="pv-body" class="pv-msg">ファイルをクリックすると、ここに中身を表示します</div>
    <dl id="pv-info"></dl>
    <div id="pv-actions" hidden>
      <button id="copy-path" type="button">パスをコピー</button>
      <button id="copy-folder" type="button">フォルダのパスをコピー</button>
      <a id="open-tab" target="_blank" rel="noopener">新しいタブで大きく表示</a>
    </div>
  </aside>
</main>
<footer><span id="status"></span><button id="reindex" type="button">一覧を作り直す</button></footer>
<div id="toast" hidden></div>
<script src="/static/app.js"></script>
</body>
</html>
```

- [ ] **Step 2: app.js を書く**

`static/app.js`:
```javascript
"use strict";
const $ = (id) => document.getElementById(id);
const state = { q: "", ext: "", type: "", share: "", sort: "name", desc: false, items: [], gen: 0, sel: -1, seq: 0 };
const ICON_TEXT = { folder: "", pdf: "PDF", image: "IMG", video: "MOV", audio: "SND", text: "TXT",
  word: "W", excel: "X", powerpoint: "P", archive: "ZIP", cad: "CAD", other: "…" };
let searchTimer = null;
let statusTimer = null;
let lastBuilt;
let pvToken = 0;

const fmtNum = (n) => n.toLocaleString("ja-JP");
function fmtDate(sec) {
  const d = new Date(sec * 1000);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}/${p(d.getMonth() + 1)}/${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
}
function fmtSize(b) {
  if (b < 1024) return `${b} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = b / 1024, i = 0;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return `${v < 10 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}
function statusMessage(code) {
  if (code === 404) return "ファイルが見つかりません（一覧の作成後に移動・削除された可能性があります）。";
  if (code === 409) return "一覧が更新されました。もう一度検索してください。";
  if (code === 415) return "この種類はプレビューできません。";
  return "ファイルを開けませんでした。";
}

// ---- 検索 ----
function scheduleSearch() { clearTimeout(searchTimer); searchTimer = setTimeout(search, 200); }

async function search() {
  const seq = ++state.seq;
  const params = new URLSearchParams({ q: state.q, ext: state.ext, type: state.type, share: state.share,
    sort: state.sort, order: state.desc ? "desc" : "asc" });
  let data;
  try {
    const r = await fetch("/api/search?" + params);
    data = await r.json();
  } catch (e) {
    $("count").textContent = "サーバーに接続できません。";
    return;
  }
  if (seq !== state.seq) return; // 後から出した検索の結果が先に来ていたら、古いほうは捨てる
  state.items = data.items;
  state.gen = data.gen;
  state.sel = -1;
  $("count").textContent = data.total > data.items.length
    ? `${fmtNum(data.total)}件中 ${fmtNum(data.items.length)}件を表示`
    : `${fmtNum(data.total)}件`;
  renderRows();
  clearPreview();
}

function cell(content, cls) {
  const td = document.createElement("td");
  if (cls) td.className = cls;
  if (typeof content === "string") td.textContent = content; else td.append(content);
  return td;
}
function iconEl(icon) {
  const s = document.createElement("span");
  s.className = `ic ic-${icon}`;
  s.textContent = ICON_TEXT[icon] ?? "";
  return s;
}
function renderRows() {
  const frag = document.createDocumentFragment();
  state.items.forEach((it, idx) => {
    const tr = document.createElement("tr");
    tr.dataset.idx = idx;
    tr.title = it.path;
    tr.append(
      cell(iconEl(it.icon), "c-icon"), cell(it.name, "c-name"), cell(it.folder, "c-folder"),
      cell(it.share, "c-share"), cell(fmtDate(it.mtime), "c-date"),
      cell(it.is_dir ? "—" : fmtSize(it.size), "c-size"));
    frag.append(tr);
  });
  $("rows").replaceChildren(frag);
  $("results").querySelector(".table-wrap").scrollTop = 0;
}

function select(idx) {
  if (idx < 0 || idx >= state.items.length) return;
  const rows = $("rows").children;
  if (state.sel >= 0 && rows[state.sel]) rows[state.sel].classList.remove("sel");
  state.sel = idx;
  rows[idx].classList.add("sel");
  rows[idx].scrollIntoView({ block: "nearest" });
  showPreview(state.items[idx]);
}

// ---- プレビュー ----
function clearPreview() {
  pvToken++;
  const body = $("pv-body");
  body.className = "pv-msg";
  body.textContent = "ファイルをクリックすると、ここに中身を表示します";
  $("pv-info").replaceChildren();
  $("pv-actions").hidden = true;
}
function showMessage(text) {
  const body = $("pv-body");
  body.className = "pv-msg";
  body.textContent = text;
}
function showInfo(it) {
  const rows = [["名前", it.name], ["場所", it.folder], ["更新日時", fmtDate(it.mtime)],
    ["サイズ", it.is_dir ? "—" : fmtSize(it.size)]];
  const frag = document.createDocumentFragment();
  for (const [k, v] of rows) {
    const dt = document.createElement("dt"); dt.textContent = k;
    const dd = document.createElement("dd"); dd.textContent = v;
    frag.append(dt, dd);
  }
  $("pv-info").replaceChildren(frag);
}

async function showPreview(it) {
  const token = ++pvToken;
  const body = $("pv-body");
  body.className = "";
  body.replaceChildren();
  showInfo(it);
  $("pv-actions").hidden = false;
  const url = `/api/file/${state.gen}/${it.id}`;
  const tab = $("open-tab");
  tab.hidden = !it.preview;
  tab.href = it.preview ? url : "#";

  if (!it.preview) {
    showMessage(it.is_dir ? "フォルダはプレビューできません。" : "この種類はプレビューできません。");
    return;
  }
  if (it.preview === "text") {
    let r;
    try { r = await fetch(`/api/text/${state.gen}/${it.id}`); } catch (e) { r = { ok: false, status: 0 }; }
    if (token !== pvToken) return;
    if (!r.ok) { showMessage(statusMessage(r.status)); return; }
    const d = await r.json();
    if (token !== pvToken) return;
    const pre = document.createElement("pre");
    pre.textContent = d.text + (d.truncated ? "\n\n（ここから先は省略しました）" : "");
    body.append(pre);
    return;
  }
  // 画像・PDF・動画・音声は、先に開けるかどうかだけ確かめてから表示する
  let head;
  try { head = await fetch(url, { method: "HEAD" }); } catch (e) { head = { ok: false, status: 0 }; }
  if (token !== pvToken) return;
  if (!head.ok) { showMessage(statusMessage(head.status)); return; }
  let el;
  if (it.preview === "image") { el = document.createElement("img"); el.alt = it.name; }
  else if (it.preview === "pdf") { el = document.createElement("iframe"); el.title = it.name; }
  else { el = document.createElement(it.preview); el.controls = true; el.preload = "metadata"; }
  el.src = url;
  body.append(el);
}

// ---- コピー ----
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, 1800);
}
async function copyText(text) {
  let ok = false;
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); ok = true; } catch (e) { /* 下の方法で試す */ }
  }
  if (!ok) { // http:// では上の方法が使えないので、昔からある方法でコピーする
    const ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.append(ta);
    ta.select();
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    ta.remove();
  }
  toast(ok ? "コピーしました" : "コピーできませんでした。パスを選んで Ctrl+C でコピーしてください");
}

// ---- 絞り込みボタン・並べ替え ----
function makeChips(el, list, key) {
  el.replaceChildren();
  for (const o of list) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = o.label;
    b.classList.toggle("on", state[key] === o.value);
    b.addEventListener("click", () => {
      state[key] = o.value;
      for (const c of el.children) c.classList.toggle("on", c === b);
      search();
    });
    el.append(b);
  }
}
function markSort() {
  document.querySelectorAll("th[data-sort]").forEach((th) => {
    th.classList.toggle("asc", th.dataset.sort === state.sort && !state.desc);
    th.classList.toggle("desc", th.dataset.sort === state.sort && state.desc);
  });
}

// ---- 画面下の帯 ----
function scheduleStatus(ms) { clearTimeout(statusTimer); statusTimer = setTimeout(loadStatus, ms); }
async function loadStatus(first) {
  let s;
  try { s = await (await fetch("/api/status")).json(); }
  catch (e) { $("status").textContent = "サーバーに接続できません。"; scheduleStatus(10000); return; }
  if (first === true) {
    makeChips($("types"), [{ value: "", label: "すべて" }, ...s.types.map((t) => ({ value: t.key, label: t.label }))], "type");
    makeChips($("shares"), [{ value: "", label: "すべて" }, ...s.shares.map((n) => ({ value: n, label: n }))], "share");
  }
  const parts = [];
  parts.push(s.built_at ? `最終更新：${fmtDate(Date.parse(s.built_at) / 1000)}（${fmtNum(s.count)}件）` : "一覧はまだありません");
  if (s.running) parts.push(`作り直し中…（${fmtNum(s.progress)}件読み込み済み）`);
  for (const n of s.failed_shares) parts.push(`${n}：読めませんでした（前回分を表示中）`);
  if (s.skipped_count) parts.push(`読めなかったフォルダ・ファイル ${fmtNum(s.skipped_count)}件`);
  if (s.last_error) parts.push("前回の作り直しに失敗しました（記録は logs フォルダ）");
  $("status").textContent = parts.join("　／　");
  $("reindex").disabled = s.running;
  if (lastBuilt !== undefined && s.built_at !== lastBuilt) search(); // 一覧が新しくなったら検索し直す
  lastBuilt = s.built_at;
  scheduleStatus(s.running ? 3000 : 60000);
}

// ---- 操作のつなぎ込み ----
for (const [id, key] of [["q", "q"], ["ext", "ext"]]) {
  $(id).addEventListener("input", (e) => {
    if (e.isComposing) return; // 日本語の変換中は検索しない
    state[key] = $(id).value;
    scheduleSearch();
  });
  $(id).addEventListener("compositionend", () => { state[key] = $(id).value; scheduleSearch(); });
}
$("rows").addEventListener("click", (e) => {
  const tr = e.target.closest("tr");
  if (tr) select(Number(tr.dataset.idx));
});
document.addEventListener("keydown", (e) => {
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
  if (!state.items.length) return;
  e.preventDefault();
  const next = state.sel < 0 ? 0 : state.sel + (e.key === "ArrowDown" ? 1 : -1);
  select(Math.min(state.items.length - 1, Math.max(0, next)));
});
document.querySelectorAll("th[data-sort]").forEach((th) => th.addEventListener("click", () => {
  if (state.sort === th.dataset.sort) state.desc = !state.desc;
  else { state.sort = th.dataset.sort; state.desc = false; }
  markSort();
  search();
}));
$("copy-path").addEventListener("click", () => { if (state.sel >= 0) copyText(state.items[state.sel].path); });
$("copy-folder").addEventListener("click", () => { if (state.sel >= 0) copyText(state.items[state.sel].folder); });
$("reindex").addEventListener("click", async () => {
  $("reindex").disabled = true;
  try {
    const d = await (await fetch("/api/reindex", { method: "POST" })).json();
    toast(d.started ? "一覧の作り直しを始めました" : "すでに作り直し中です");
  } catch (e) { toast("サーバーに接続できません"); }
  loadStatus();
});

markSort();
loadStatus(true);
search();
```

- [ ] **Step 3: style.css を書く**

`static/style.css`:
```css
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body {
  display: flex; flex-direction: column;
  font-family: "Yu Gothic UI", "Meiryo UI", "Segoe UI", sans-serif; font-size: 14px;
  color: #1f2933; background: #f5f7fa;
}
header { background: #1e3a5f; color: #fff; padding: 10px 16px; }
header h1 { margin: 0; font-size: 20px; font-weight: 600; }
#controls { padding: 10px 16px 6px; background: #fff; border-bottom: 1px solid #d9e2ec; }
.row { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
#q { flex: 1; font-size: 16px; padding: 8px 10px; border: 1px solid #9fb3c8; border-radius: 6px; }
#ext { width: 220px; font-size: 16px; padding: 8px 10px; border: 1px solid #9fb3c8; border-radius: 6px; }
#q:focus, #ext:focus { outline: 2px solid #2680c2; outline-offset: 0; }
.lbl { width: 3em; color: #52606d; flex: none; }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chips button {
  border: 1px solid #bcccdc; background: #fff; border-radius: 999px;
  padding: 3px 12px; font: inherit; cursor: pointer;
}
.chips button:hover { background: #f0f4f8; }
.chips button.on { background: #2680c2; border-color: #2680c2; color: #fff; }
main { flex: 1; display: flex; min-height: 0; }
#results { flex: 1; display: flex; flex-direction: column; min-width: 0; }
#count { padding: 6px 16px; color: #52606d; }
.table-wrap { flex: 1; overflow: auto; background: #fff; border-top: 1px solid #d9e2ec; }
table { width: 100%; border-collapse: collapse; table-layout: fixed; }
thead th {
  position: sticky; top: 0; background: #f0f4f8; text-align: left; font-weight: 600;
  padding: 6px 8px; border-bottom: 1px solid #d9e2ec; white-space: nowrap;
}
th[data-sort] { cursor: pointer; user-select: none; }
th.asc::after { content: " ▲"; font-size: 10px; }
th.desc::after { content: " ▼"; font-size: 10px; }
td { padding: 4px 8px; border-bottom: 1px solid #eef2f6; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
tbody tr { cursor: pointer; }
tbody tr:hover { background: #f0f7ff; }
tbody tr.sel { background: #d6ebff; }
.c-icon { width: 44px; }
.c-share { width: 90px; }
.c-date { width: 140px; }
.c-size { width: 90px; text-align: right; }
th.c-size { text-align: right; }
.c-folder { color: #52606d; }
.ic {
  display: inline-block; width: 32px; height: 20px; line-height: 20px; border-radius: 3px;
  font-size: 10px; font-weight: 700; text-align: center; color: #fff; background: #829ab1;
}
.ic-folder { background: #f0b429; border-radius: 2px 6px 3px 3px; }
.ic-pdf { background: #d64545; }
.ic-image { background: #3ebd93; }
.ic-video { background: #8e44ad; }
.ic-audio { background: #b05cc2; }
.ic-text { background: #627d98; }
.ic-word { background: #2b579a; }
.ic-excel { background: #217346; }
.ic-powerpoint { background: #d24726; }
.ic-archive { background: #a27b5c; }
.ic-cad { background: #0f766e; }
#preview {
  width: 40%; min-width: 320px; max-width: 720px; display: flex; flex-direction: column;
  border-left: 1px solid #d9e2ec; background: #fff; padding: 12px; gap: 10px;
}
#pv-body { flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; overflow: auto; }
#pv-body.pv-msg { color: #7b8794; text-align: center; padding: 16px; }
#pv-body img, #pv-body video { max-width: 100%; max-height: 100%; object-fit: contain; }
#pv-body iframe { width: 100%; height: 100%; border: 0; }
#pv-body audio { width: 100%; }
#pv-body pre {
  align-self: stretch; width: 100%; margin: 0; padding: 8px; white-space: pre-wrap; word-break: break-all;
  font-family: "BIZ UDGothic", "MS Gothic", monospace; font-size: 13px; background: #f8fafc;
}
#pv-info { display: grid; grid-template-columns: 5em 1fr; gap: 2px 8px; margin: 0; }
#pv-info dt { color: #7b8794; }
#pv-info dd { margin: 0; word-break: break-all; }
#pv-actions { display: flex; flex-wrap: wrap; gap: 8px; }
#pv-actions button, #pv-actions a, footer button {
  font: inherit; padding: 6px 12px; border-radius: 6px; border: 1px solid #2680c2;
  background: #fff; color: #2680c2; cursor: pointer; text-decoration: none;
}
#pv-actions button:hover, #pv-actions a:hover, footer button:hover { background: #e6f2fb; }
#pv-actions a[hidden] { display: none; }
footer {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 6px 16px; background: #fff; border-top: 1px solid #d9e2ec; color: #52606d;
}
footer button:disabled { opacity: 0.5; cursor: default; }
#toast {
  position: fixed; bottom: 56px; left: 50%; transform: translateX(-50%);
  background: #1f2933; color: #fff; padding: 8px 16px; border-radius: 6px;
}
```

- [ ] **Step 4: 自動テストが壊れていないことを確かめる**

Run: `.venv/Scripts/python -m pytest -v`
Expected: 全件 PASS（`test_index_page_title_escaped` は新しい index.html でも `{{TITLE}}` が2か所なので通る）

- [ ] **Step 5: コミット（許可がある場合のみ）**

```
git add static/index.html static/app.js static/style.css
git commit -m "Add search screen with preview and path copy"
```

---

### Task 8: 起動用の bat と使い方の説明

**Files:**
- Create: `起動.bat`, `初回セットアップ.bat`, `README.md`

**Interfaces:**
- Consumes: `app.main()`、`/api/health` が `file-search` を返すこと、`server_port.txt`

- [ ] **Step 1: bat の中身を UTF-8 で scratchpad に書き、cp932 + CRLF に変換して保存する**

scratchpad に下の2つを UTF-8 で Write し、scratchpad に置いた変換スクリプト（`open(src, encoding="utf-8").read()` を `open(dst, "w", encoding="cp932", newline="\r\n")` で書く）でプロジェクトへ書き出す。

`起動.bat`:
```bat
@echo off
cd /d "%~dp0"

if "%~1"=="openbrowser" goto :openbrowser

if not exist ".venv\Scripts\python.exe" (
    echo [エラー] .venv が見つかりません。
    echo 先に「初回セットアップ.bat」をダブルクリックしてください。
    pause
    exit /b 1
)
echo ファイル検索を起動します。この黒い窓は閉じないでください。
echo 終了するときは、この窓で Ctrl + C を押してください。
echo.
start /min "" "%~f0" openbrowser
".venv\Scripts\python.exe" app.py
pause
exit /b 0

:openbrowser
rem サーバーが応答するまで最大60秒待つ。開く先のポートは server_port.txt から読む（無ければ8090）
set /a TRIES=0
:waitloop
set "PORT=8090"
if exist "server_port.txt" set /p PORT=<"server_port.txt"
echo %PORT%|findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 set "PORT=8090"
curl.exe -s --max-time 2 http://localhost:%PORT%/api/health | findstr /c:"file-search" >nul
if not errorlevel 1 goto :ready
set /a TRIES+=1
if %TRIES% geq 60 goto :ready
timeout /t 1 /nobreak >nul
goto :waitloop

:ready
start "" http://localhost:%PORT%
exit /b 0
```

`初回セットアップ.bat`:
```bat
@echo off
cd /d "%~dp0"
echo ============================================
echo  ファイル検索 初回セットアップ
echo ============================================
echo.

set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
    where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
    echo [エラー] Python が見つかりません。
    echo https://www.python.org/ から Python 3.10 以降をインストールしてください。
    echo インストール時は「Add Python to PATH」に必ずチェックを入れてください。
    pause
    exit /b 1
)

echo Python を確認しました。実行環境を作成します...
%PYCMD% -m venv .venv
if errorlevel 1 (
    echo [エラー] 実行環境の作成に失敗しました。
    pause
    exit /b 1
)

echo 必要な部品をインストールします。インターネット接続が必要です...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [エラー] 部品のインストールに失敗しました。
    echo インターネット接続を確認して、もう一度実行してください。
    pause
    exit /b 1
)

if not exist "config.json" (
    copy "config.sample.json" "config.json" >nul
    echo config.json を作りました。共有フォルダの場所を書き換えてください。
)
if not exist "title.txt" (
    echo ファイル検索> "title.txt"
    echo title.txt を作りました。1行目を書き換えると画面のタイトルが変わります。
)

echo.
echo ============================================
echo  セットアップが完了しました。
echo  1. config.json の shares に共有フォルダを書いてください。
echo  2. 次回からは「起動.bat」をダブルクリックしてください。
echo ============================================
pause
```

- [ ] **Step 2: 保存した bat を確かめる**

Run: `python -c "import sys;[print(f, b'\r\n' in open(f,'rb').read(), open(f,'rb').read().decode('cp932')[:20]) for f in sys.argv[1:]]" 起動.bat 初回セットアップ.bat`
Expected: 両方 `True`、日本語が読める

- [ ] **Step 3: README.md を書く**

`README.md`:
````markdown
# ファイル検索（file-search）

社内ファイルサーバの共有フォルダを、ブラウザから名前で素早く探すためのアプリです。
ファイルの削除・移動はできません（読むだけです）。

## 準備（サーバPCで1回だけ）

1. Python 3.10 以降を入れる（「Add Python to PATH」にチェック）
2. `初回セットアップ.bat` をダブルクリック
3. できた `config.json` を開き、`shares` に共有フォルダを書く

```json
{
  "shares": [
    { "name": "技術", "path": "\\\\fileserver\\技術" }
  ],
  "port": 8090,
  "reindex_time": "02:00"
}
```

- `name`: 画面に出す名前（ほかと重ならない名前）
- `path`: 共有フォルダの場所。`\` は `\\` と2つ重ねて書きます
- `port`: ほかのPCから開くときの番号
- `reindex_time`: 毎日一覧を作り直す時刻

4. `title.txt` の1行目を、画面に出したいタイトルに書き換える（保存してブラウザを再読み込みすると反映されます）

## 起動

`起動.bat` をダブルクリックします。黒い窓は閉じないでください。
初めての起動では一覧づくりが始まり、終わるまで検索結果は出ません（画面下に進み具合が出ます）。

ほかのPCからは `http://サーバPCの名前:8090` を開きます。

## 使い方

- 検索欄に名前の一部を入れると、すぐに結果が出ます。スペースで区切ると、全部を含むものに絞り込みます
- 拡張子欄に `dwg pdf` のように入れると、その拡張子のどれかに絞り込みます
- 種類・共有のボタンで絞り込めます。見出しをクリックすると並べ替えます
- 行をクリックすると右にプレビューが出ます（画像・PDF・テキスト・mp4 などの動画・音声）。↑↓キーでも移れます
- 「パスをコピー」「フォルダのパスをコピー」でコピーし、エクスプローラーのアドレス欄に貼り付けると開けます

## 困ったとき

- 画面下に「読めませんでした（前回分を表示中）」: ファイルサーバが止まっていたか、サーバPCから共有フォルダを開けない状態です。前回の一覧で検索できます
- 読めなかったフォルダの一覧は `logs` フォルダの `index_日付.log` にあります
````

- [ ] **Step 4: 起動を確かめる**

scratchpad に見本の共有フォルダと、それを指す `config.json` を持つ確認用フォルダを作り、`create_app(確認用フォルダ)` で起動する小さなスクリプトを `run_in_background` で動かす（本物の config.json・共有フォルダは使わない）。ブラウザ（内蔵ブラウザ）で開き、タイトル・検索結果が出ることを見る。

- [ ] **Step 5: コミット（許可がある場合のみ）**

```
git add 起動.bat 初回セットアップ.bat README.md
git commit -m "Add launch scripts and README"
```

---

### Task 9: 画面の通し確認

**Files:** なし（確認だけ。不具合が見つかれば該当タスクのファイルを直し、テストを先に足す）

- [ ] **Step 1: 見本フォルダを用意する**

scratchpad に、共有フォルダ2つ分の見本を作る: PDF（実際に表示できる1ページのもの）、png 画像、cp932 と UTF-8 のテキスト、mp4（短い実物があれば）、dwg（中身は適当でよい）、日本語名のフォルダ、全角英数字を含む名前、2万件程度のダミーファイル（数の多いときの見え方確認用）。2つ目の共有は、確認の途中で名前を変えて「読めない」状態を作る。

- [ ] **Step 2: 操作して確かめる（各項目を実際に操作し、結果を記録する）**

1. タイトルが title.txt の内容で出る。title.txt を書き換えて再読み込みすると変わる
2. 「見積 2026」で両方を含むものだけ出る。全角で入れても同じ。日本語を変換中は検索が走らない
3. 拡張子欄 `dwg pdf`、種類ボタン、共有ボタン、見出しクリックの並べ替え（▲▼の表示）がそれぞれ効き、組み合わせても効く
4. 「〇件中 500件を表示」が出る
5. 行のクリックと ↑↓キーでプレビューが切り替わる（画像・PDF・テキスト2種・動画・dwg の「プレビューできません」・フォルダ）
6. 「パスをコピー」「フォルダのパスをコピー」を押した後、メモ帳に貼り付けて `\\` で始まる正しいパスか確かめる（`http://localhost` ではなく、`http://PC名:ポート` で開いた画面でも試す。localhost は安全な接続扱いになり、もう一方の方法の確認にならないため）
7. 「一覧を作り直す」で進み具合が出て、終わると最終更新と件数が変わり、結果が新しくなる
8. 見本の共有を1つ読めなくして作り直すと「読めませんでした（前回分を表示中）」が出て、その共有のファイルも検索に出続ける
9. プレビュー表示中にそのファイルを消すと、次にクリックしたとき「ファイルが見つかりません」が出る

- [ ] **Step 3: 結果を利用者に報告する**

確かめた項目と結果、見つけた不具合と直した内容、確かめられなかった項目（実際のファイルサーバでの一覧づくりの時間など）を一覧にして伝える。社内の他のPCから使えるようにする作業（ファイアウォール・自動起動）は lan-webapp-serve スキルで別に行う。
