# file-search v0.2.0（ファイルサーバに迷惑をかけない）Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 一覧づくり・作り直しボタン・プレビューを、ファイルサーバとほかの利用者に負担や迷惑をかけない動きに直し、v0.2.0 にする。

**Architecture:** 一覧づくり（`indexer.py`）に「通信切断が3回続いたら打ち切り」「深さ64まで」「ごみ箱などを読まない」を足す。自動の作り直し（`reindex.py`）は時刻を過ぎても4時間以内なら追いかけ、繰り返し処理を例外から守る。サーバ（`app.py`）は作り直しを localhost だけに限り、ファイルを開かずに大きさを返す `/api/check` を足し、同時処理数を16にする。画面（`static/`）はキー移動のプレビューを0.25秒待ち、20MB超は手動表示、動画は再生まで読まず、行を移るときに読み込みを止める。

**Tech Stack:** Python 3.10+（開発は 3.14）、Flask 3.1.3、waitress 3.0.2、SQLite、素の JavaScript/CSS、pytest 9.2.0

**Spec:** `docs/superpowers/specs/2026-12-21-file-search-v0.2.0-safety-design.md`

## Global Constraints

- 新しい部品（ライブラリ）は足さない。標準ライブラリと今の依存だけで書く。
- Windows 11 で動かす。ファイルを開くときは `encoding=` を明示する。
- 画面とエラーの文は、です・ます体の日本語。フォントはメイリオ優先（既存の CSS のまま）。
- 版番号の出どころは `app.py` の `APP_VERSION` の1か所。README・取扱説明書の表記を合わせる。今回は `0.2.0`。
- 作業は worktree（`<本体のフォルダ>/.claude/worktrees/eloquent-jones-0f7266`）で行う。本体のフォルダは直接書き換えない。
- テストは worktree で `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q` を使う（`.venv` は本体のフォルダにだけある）。
- **コミットはユーザーの許可を得てから。** 各タスクの最後ではコミットせず `git diff --stat` で差分を確かめるだけにし、全タスクのあとにまとめて許可を取る。GitHub への送信・Release も毎回許可を取る。
- 確認用の一時ファイル・見本フォルダ・Edge の作業フォルダは scratchpad に作る（プロジェクトの中に作らない）。
- 計画・記録の中に、ユーザー名入りのパス（`C:\Users\<名前>\…`）を書かない（公開リポジトリに入るため）。
- 数値：連続の通信エラーの上限 `3`、深さの上限 `64`、追いかけの幅 `4時間`、自動プレビューの上限 `20 * 1024 * 1024` バイト、キー移動の待ち `250` ミリ秒、waitress の `threads=16`。
- 通信が切れた系のエラー：`winerror` が `51, 53, 59, 64, 67, 121, 1231, 1232, 1236`、または `TimeoutError`・`ConnectionError`。
- 既定の除外フォルダ（小文字で比べる）：`#recycle`、`@recycle`、`$recycle.bin`、`recycler`、`.recycle`、`#snapshot`、`.snapshot`、`~snapshot`、`@eadir`、`system volume information`。
- 作り直しを受け付ける相手：`127.0.0.1`、`::1`、`::ffff:127.0.0.1`。

## Review Focus

1. 毎晩1か所だけ通信エラーになるフォルダ（死んだ DFS リンクなど）があっても、共有全体を「失敗」にしない（連続の数はフォルダを1つ読めたら0に戻る）。→ Task 1 の `test_isolated_network_errors_do_not_abort`。
2. 除外はフォルダ名だけ。同じ名前のファイル（例 `.snapshot` という名前のファイル）は一覧に残る。→ Task 2 の `test_excluded_name_as_file_is_kept`。
3. サーバPCの IPv6 の localhost（`::1`）からの作り直しは受け付ける。→ Task 4 の `test_reindex_allowed_from_ipv6_loopback`。
4. `reindex_time` が日付をまたぐ（例 `23:30`）とき、翌日 0:30 の確認でも追いかけて実行し、同じ回は2度実行しない。→ Task 3 の `test_tick_crosses_midnight`。
5. `/api/check` は一覧が古い（世代違い）なら 409、一覧づくりのあとに消えたファイルなら 404 を返し、画面は既存と同じ文を出す。→ Task 5 の `test_check_stale_generation_is_409`・`test_check_deleted_file_is_404`。

---

### Task 1: 途中で通信が切れたら打ち切る（指摘 4(c)）

**Files:**
- Modify: `indexer.py`（`scan_share` と定数・`is_network_error` を足す）
- Test: `tests/test_indexer.py`

**Interfaces:**
- Produces: `indexer.NET_ERROR_LIMIT = 3`、`indexer.is_network_error(e: BaseException) -> bool`。`scan_share` は通信エラーが3回続くと `ShareUnreachable` を出す（`build_index` の既存の受け止めで前回分が残る）。

- [ ] **Step 1: 失敗するテストを書く**（`tests/test_indexer.py` の末尾に足す）

```python
def net_error(code):
    e = OSError(f"winerror {code}")
    e.winerror = code
    return e


def make_five(root):
    for n in "ABCDE":
        (root / n).mkdir(parents=True)
        (root / n / f"{n}.txt").write_bytes(b"x")
    return root


def test_is_network_error():
    from indexer import is_network_error
    assert is_network_error(net_error(64))
    assert is_network_error(TimeoutError())
    assert not is_network_error(PermissionError(13, "拒否"))
    assert not is_network_error(FileNotFoundError(2, "無い"))


def test_consecutive_network_errors_abort_share(tmp_path, monkeypatch):
    root = make_five(tmp_path / "share")
    real = os.scandir

    def fake(p):
        if str(p)[-1] in "ABC":  # 走査は E→D→C→B→A の順。C・B・A で3回続く
            raise net_error(64)
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    with pytest.raises(ShareUnreachable) as ei:
        scan_share(Share("技術", str(root)))
    assert "接続が切れた" in str(ei.value)


def test_isolated_network_errors_do_not_abort(tmp_path, monkeypatch):
    root = make_five(tmp_path / "share")
    real = os.scandir

    def fake(p):
        if str(p)[-1] in "ACE":  # E・C・A は間に D・B の成功をはさむ
            raise net_error(53)
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    entries, skipped = scan_share(Share("技術", str(root)))
    assert len(skipped) == 3
    assert {"B.txt", "D.txt"} <= {e.name for e in entries}


def test_permission_errors_never_abort(tmp_path, monkeypatch):
    root = make_five(tmp_path / "share")
    real = os.scandir

    def fake(p):
        if str(p)[-1] in "ABCDE":
            raise PermissionError(13, "アクセスが拒否されました")
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    entries, skipped = scan_share(Share("技術", str(root)))
    assert len(skipped) == 5


def test_build_index_keeps_previous_when_connection_drops(tmp_path, monkeypatch):
    root = make_five(tmp_path / "share")
    real = os.scandir

    def fake(p):
        if str(p)[-1] in "ABCDE":
            raise net_error(64)
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    old = [Entry("技術", "", "前回.pdf", "pdf", False, 1, 1.0)]
    entries, meta, log = build_index([Share("技術", str(root))], tmp_path / "i.db", old)
    assert [e.name for e in entries] == ["前回.pdf"]
    assert meta["failed_shares"] == ["技術"]
    assert any("接続が切れた" in line for line in log)
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_indexer.py -q`
Expected: FAIL（`is_network_error` が無い ImportError、打ち切りのテストは `ShareUnreachable` が出ない）

- [ ] **Step 3: 実装する**（`indexer.py`）

`ShareUnreachable` の定義の下に足す：

```python
NET_ERROR_LIMIT = 3  # 通信が切れた系のエラーがこの回数続いたら、その共有の走査をやめて前回分を使う
_NET_WINERRORS = {51, 53, 59, 64, 67, 121, 1231, 1232, 1236}


def is_network_error(e):
    """ファイルサーバとの通信が切れたことを示すエラーか（アクセス権が無い・フォルダが消えた、は含めない）。"""
    return isinstance(e, (TimeoutError, ConnectionError)) or getattr(e, "winerror", None) in _NET_WINERRORS
```

`scan_share` の `stack = [""]` の次の行に `net_errors = 0` を足し、`except OSError as e:` の中身を次に置き換える：

```python
        except OSError as e:
            if rel == "":
                raise ShareUnreachable(f"{share.name}（{share.path}）を読めませんでした: {e}") from e
            if is_network_error(e):
                net_errors += 1
                if net_errors >= NET_ERROR_LIMIT:
                    raise ShareUnreachable(
                        f"{share.name}（{share.path}）の読み込み中に接続が切れたため、途中でやめました"
                        f"（最後の場所: {full}、{type(e).__name__}: {e}、winerror={getattr(e, 'winerror', None)}）"
                    ) from e
            skipped.append((full, f"{type(e).__name__}: {e}"))
            continue
        net_errors = 0
```

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_indexer.py -q`
Expected: PASS（既存のテストを含めてすべて）

- [ ] **Step 5: 差分を確かめる**（コミットはしない）

Run: `git diff --stat`
Expected: `indexer.py` と `tests/test_indexer.py` だけ

---

### Task 2: 深さの上限と、ごみ箱・スナップショットの除外（指摘 4(a)・4(b)）

**Files:**
- Modify: `indexer.py`（`MAX_DEPTH`・`DEFAULT_EXCLUDES`・`make_excludes`、`scan_share` と `build_index` に `excludes`）
- Modify: `config.py`（`Config.exclude`、`load_config` で `exclude` を読む）
- Modify: `reindex.py`（`Reindexer` に `excludes` を渡す）
- Modify: `app.py`（`Reindexer` を作るときに `make_excludes(config.exclude)` を渡す）
- Test: `tests/test_indexer.py`、`tests/test_config.py`

**Interfaces:**
- Consumes: Task 1 の `scan_share` の形
- Produces:
  - `indexer.MAX_DEPTH = 64`
  - `indexer.DEFAULT_EXCLUDES: frozenset[str]`（小文字）
  - `indexer.make_excludes(extra: Iterable[str]) -> frozenset[str]`（既定＋追加を小文字で）
  - `scan_share(share, on_progress=None, excludes=DEFAULT_EXCLUDES)`
  - `build_index(shares, db_path, previous, on_progress=None, now=None, excludes=DEFAULT_EXCLUDES)`
  - `Config(shares, port, reindex_time, exclude: tuple = ())`
  - `Reindexer(shares, reindex_time, db_path, log_dir, on_done, get_previous, excludes=DEFAULT_EXCLUDES)`

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_indexer.py` の末尾に足す：

```python
def test_default_excludes_are_not_listed_or_entered(tmp_path):
    root = tmp_path / "share"
    for d in ["#recycle", "$RECYCLE.BIN", ".snapshot", "@eaDir", "設計"]:
        (root / d).mkdir(parents=True)
        (root / d / "中.txt").write_bytes(b"x")
    entries, skipped = scan_share(Share("技術", str(root)))
    names = {e.name for e in entries}
    assert names == {"設計", "中.txt"}
    assert all(e.rel_dir == "設計" for e in entries if e.name == "中.txt")


def test_excluded_name_as_file_is_kept(tmp_path):
    root = tmp_path / "share"
    root.mkdir()
    (root / ".snapshot").write_bytes(b"x")  # ファイルは除外しない
    entries, _ = scan_share(Share("技術", str(root)))
    assert [e.name for e in entries] == [".snapshot"]


def test_extra_excludes(tmp_path):
    from indexer import make_excludes
    root = tmp_path / "share"
    (root / "古い資料").mkdir(parents=True)
    (root / "古い資料" / "a.txt").write_bytes(b"x")
    entries, _ = scan_share(Share("技術", str(root)), excludes=make_excludes(["古い資料"]))
    assert entries == []
    assert "#recycle" in make_excludes(["古い資料"])


def test_depth_limit(tmp_path, monkeypatch):
    import indexer
    monkeypatch.setattr(indexer, "MAX_DEPTH", 2)
    root = tmp_path / "share"
    (root / "a" / "b" / "c").mkdir(parents=True)
    (root / "a" / "b" / "c" / "d.txt").write_bytes(b"x")
    entries, skipped = scan_share(Share("技術", str(root)))
    names = {e.name for e in entries}
    assert names == {"a", "b", "c"}  # c は載るが中には入らない
    assert len(skipped) == 1 and "深さの上限" in skipped[0][1]


def test_build_index_passes_excludes(tmp_path):
    from indexer import make_excludes
    root = tmp_path / "share"
    (root / "除外").mkdir(parents=True)
    (root / "残す.txt").write_bytes(b"x")
    entries, _, _ = build_index([Share("技術", str(root))], tmp_path / "i.db", [], excludes=make_excludes(["除外"]))
    assert [e.name for e in entries] == ["残す.txt"]
```

`tests/test_config.py` の末尾に足す：

```python
def test_exclude_default_empty(tmp_path):
    assert load_config(write(tmp_path, valid())).exclude == ()


def test_exclude_list(tmp_path):
    d = valid()
    d["exclude"] = ["古い資料", " 退避 "]
    assert load_config(write(tmp_path, d)).exclude == ("古い資料", "退避")


@pytest.mark.parametrize("bad", ["古い資料", [""], [1], {"a": 1}])
def test_exclude_bad(tmp_path, bad):
    d = valid()
    d["exclude"] = bad
    with pytest.raises(ConfigError, match="exclude"):
        load_config(write(tmp_path, d))
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_indexer.py tests/test_config.py -q`
Expected: FAIL（`make_excludes` が無い・除外されない・`Config` に `exclude` が無い）

- [ ] **Step 3: 実装する**

`indexer.py`（Task 1 で足した `is_network_error` の下）：

```python
MAX_DEPTH = 64  # これより深いフォルダには入らない（NAS のリンクの循環などで止まらなくなるのを防ぐ）
DEFAULT_EXCLUDES = frozenset({
    "#recycle", "@recycle", "$recycle.bin", "recycler", ".recycle",  # ごみ箱
    "#snapshot", ".snapshot", "~snapshot",  # NAS の過去の世代
    "@eadir", "system volume information",  # システム用
})


def make_excludes(extra=()):
    return DEFAULT_EXCLUDES | {x.strip().casefold() for x in extra if x.strip()}
```

`scan_share` の定義を `def scan_share(share, on_progress=None, excludes=DEFAULT_EXCLUDES):` にし、`net_errors = 0`（Task 1）の後のループ本体で、`for de in items:` の直前に `depth = rel.count(_SEP) + 1 if rel else 0` を足す。`name = de.name` の次の行に除外を、フォルダを積む部分に深さの上限を入れる：

```python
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
```

（`MAX_DEPTH` は関数の中で毎回モジュールから読む形なので、テストの `monkeypatch.setattr(indexer, "MAX_DEPTH", 2)` が効く。）

`build_index` の定義を `def build_index(shares, db_path, previous, on_progress=None, now=None, excludes=DEFAULT_EXCLUDES):` にし、`scan_share(share, progress)` を `scan_share(share, progress, excludes)` にする。

`config.py`：`Config` に `exclude: tuple = ()` を足し、`load_config` の `reindex_time` の確認の後・`return` の前に足す：

```python
    ex = data.get("exclude", [])
    if not isinstance(ex, list) or not all(isinstance(x, str) and x.strip() for x in ex):
        raise ConfigError('exclude は ["古い資料", "退避"] のように、除外するフォルダ名の一覧で書いてください。')

    return Config(tuple(shares), port, t, tuple(x.strip() for x in ex))
```

（既存の `return Config(tuple(shares), port, t)` は消す。）

`reindex.py`：`from indexer import DEFAULT_EXCLUDES, build_index` にし、`__init__` の引数の最後に `excludes=DEFAULT_EXCLUDES` を足して `self.excludes = excludes` を保存、`_run` の `build_index(...)` に `excludes=self.excludes` を足す。

`app.py`：`from indexer import long_path, make_excludes, unc_join` にし、`Reindexer(` の引数の最後に `make_excludes(config.exclude),` を足す。

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

- [ ] **Step 5: 差分を確かめる**（コミットはしない）

Run: `git diff --stat`

---

### Task 3: 自動の作り直しの追いかけ・例外の守り・起動時の判断（指摘 6・3 の後半）

**Files:**
- Modify: `reindex.py`（`tick` を追いかけ型に、`_safe_tick` を足して繰り返し処理で使う）
- Modify: `app.py`（`_should_build_now` を足して起動時に使う）
- Modify: `store.py:87`（お知らせの文）
- Test: `tests/test_reindex.py`、`tests/test_app.py`

**Interfaces:**
- Produces: `reindex.CATCH_UP = timedelta(hours=4)`、`Reindexer.tick(now: datetime) -> None`、`Reindexer._safe_tick(now) -> None`、`app._should_build_now(db_path: Path) -> bool`

- [ ] **Step 1: 失敗するテストを書く**

`tests/test_reindex.py` の末尾に足す（既存の `test_tick_once_per_day` は残す）：

```python
def test_tick_catches_up_within_window(tmp_path, monkeypatch):
    calls = []
    r = make(tmp_path, [])
    monkeypatch.setattr(r, "start", lambda: calls.append(1) or True)
    r.tick(datetime(2026, 12, 18, 2, 5))    # 2:00 を逃しても追いかける
    r.tick(datetime(2026, 12, 18, 3, 0))    # 同じ回は2度やらない
    assert len(calls) == 1


def test_tick_not_after_window(tmp_path, monkeypatch):
    calls = []
    r = make(tmp_path, [])
    monkeypatch.setattr(r, "start", lambda: calls.append(1) or True)
    r.tick(datetime(2026, 12, 18, 6, 0))    # 4時間を過ぎたら昼間に走らせない
    r.tick(datetime(2026, 12, 18, 12, 0))
    assert calls == []
    r.tick(datetime(2026, 12, 19, 5, 59))
    assert len(calls) == 1


def test_tick_crosses_midnight(tmp_path, monkeypatch):
    calls = []
    r = make(tmp_path, [])
    r.reindex_time = "23:30"
    monkeypatch.setattr(r, "start", lambda: calls.append(1) or True)
    r.tick(datetime(2026, 12, 19, 0, 30))   # 前の日の 23:30 の回を追いかける
    r.tick(datetime(2026, 12, 19, 0, 40))
    r.tick(datetime(2026, 12, 19, 23, 30))  # その日の回
    assert len(calls) == 2


def test_safe_tick_survives_error(tmp_path, monkeypatch):
    r = make(tmp_path, [])

    def boom(now):
        raise ValueError("こわれた")

    monkeypatch.setattr(r, "tick", boom)
    r._safe_tick(datetime(2026, 12, 18, 2, 0))  # 例外を外に出さない
    text = next((tmp_path / "logs").glob("index_*.log")).read_text(encoding="utf-8")
    assert "こわれた" in text
```

`tests/test_app.py` の末尾に足す：

```python
def test_should_build_now(tmp_path):
    db = tmp_path / "index.db"
    assert app_module._should_build_now(db) is True          # 初めて
    (tmp_path / "index.db.bak").write_bytes(b"")
    assert app_module._should_build_now(db) is False         # 予備で表示できる → 夜まで待つ
    (tmp_path / "index.db.bak").unlink()
    db.write_bytes(b"")
    assert app_module._should_build_now(db) is False         # 一覧がある
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_reindex.py tests/test_app.py -q`
Expected: FAIL（2:05 で走らない・日付またぎで走らない・`_safe_tick`／`_should_build_now` が無い）

- [ ] **Step 3: 実装する**

`reindex.py`：`from datetime import datetime, timedelta` にし、`class Reindexer` の前に `CATCH_UP = timedelta(hours=4)  # 時刻を逃しても、この間なら追いかけて実行する（既定 02:00 なら 06:00 まで）` を足す。`__init__` の `self._last_auto_date = None` を `self._last_slot = None` に置き換え、`tick` と `start_scheduler` を次に置き換える：

```python
    def tick(self, now):
        h, m = map(int, self.reindex_time.split(":"))
        slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if slot > now:
            slot -= timedelta(days=1)
        if now - slot < CATCH_UP and self._last_slot != slot:
            self._last_slot = slot
            self.start()

    def _safe_tick(self, now):
        try:
            self.tick(now)
        except Exception as e:  # 確かめる処理が止まると、夜の作り直しが黙って止まり続けるため
            self._write_log([f"[失敗] 自動の作り直しの時刻の確認でエラー: {type(e).__name__}: {e}"])

    def start_scheduler(self):
        def loop():
            while True:
                self._safe_tick(datetime.now())
                time.sleep(20)

        threading.Thread(target=loop, daemon=True).start()
```

`app.py`：`def create_app` の前に足す：

```python
def _should_build_now(db_path):
    """一覧も予備も無いときだけ、起動してすぐ作る。予備で表示できるなら、夜の自動の作り直しを待つ。"""
    return not db_path.exists() and not db_path.with_name(db_path.name + ".bak").exists()
```

`create_app` の末尾の `if not db_path.exists():` を `if _should_build_now(db_path):` に置き換え、その行のコメントを `# 初回（一覧も予備も無い）だけすぐ作る` にする。

`store.py:87` の文を次にする：
`"一覧のファイルが壊れていたため、予備（ひとつ前の一覧）で表示しています。今夜の自動の作り直しで最新になります。"`

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件。お知らせの文を確かめているテストがあれば、新しい文に合わせて直す：`grep -rn "作り直しが終わると最新" tests` が0件であること）

- [ ] **Step 5: 差分を確かめる**（コミットはしない）

Run: `git diff --stat`

---

### Task 4: 作り直しは localhost だけ・状態に2項目・同時処理16（指摘 3・2(c)）

**Files:**
- Modify: `app.py`（定数、`_is_local`、`api_reindex`、`api_status`、`main` の `serve`）
- Test: `tests/test_app.py`

**Interfaces:**
- Produces: `POST /api/reindex` は localhost 以外に 403 `{"error": MSG_REINDEX_LOCAL_ONLY}`。`GET /api/status` に `"can_reindex": bool`、`"reindex_time": "HH:MM"`。`app.SERVER_THREADS = 16`。

- [ ] **Step 1: 失敗するテストを書く**（`tests/test_app.py` の末尾）

```python
LAN = {"REMOTE_ADDR": "192.168.1.20"}


def test_reindex_rejected_from_lan(env):
    client, *_ = env
    r = client.post("/api/reindex", environ_base=LAN)
    assert r.status_code == 403
    assert "localhost" in r.get_json()["error"]
    assert client.application.extensions["file_search"]["reindexer"].running is False


def test_reindex_allowed_from_ipv6_loopback(env):
    client, *_ = env
    r = client.post("/api/reindex", environ_base={"REMOTE_ADDR": "::1"})
    assert r.get_json() == {"started": True}
    client.application.extensions["file_search"]["reindexer"].join(10)


def test_status_can_reindex(env):
    client, *_ = env
    assert client.get("/api/status").get_json()["can_reindex"] is True   # テストの相手は 127.0.0.1
    s = client.get("/api/status", environ_base=LAN).get_json()
    assert s["can_reindex"] is False
    assert s["reindex_time"] == "02:00"


def test_server_threads():
    assert app_module.SERVER_THREADS == 16
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_app.py -q`
Expected: FAIL（LAN からでも `{"started": True}`、`can_reindex` が無い、`SERVER_THREADS` が無い）

- [ ] **Step 3: 実装する**（`app.py`）

`MSG_NO_FOLDER` の下に足す：

```python
MSG_REINDEX_LOCAL_ONLY = (
    "一覧の作り直しは、サーバPCで開いた画面（アドレスが localhost のもの）からだけ行えます。"
    "一覧は毎晩決まった時刻に自動で作り直します。"
)
LOCAL_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
SERVER_THREADS = 16  # 動画を見ている人がいても検索が待たされにくいよう、少し多めにする
```

`_error` の下に足す：

```python
def _is_local():
    return request.remote_addr in LOCAL_ADDRS
```

`api_status` の返す辞書の `"types": ...` の次に `"can_reindex": _is_local(),` と `"reindex_time": config.reindex_time,` を足す。`api_reindex` を次にする：

```python
    @app.post("/api/reindex")
    def api_reindex():
        if not _is_local():  # 昼間にほかのPCから押されて、ファイルサーバ全体を読みに行かないように
            return _error(MSG_REINDEX_LOCAL_ONLY, 403)
        return {"started": reindexer.start()}
```

`main` の `serve(app, host="0.0.0.0", port=config.port, threads=8)` を `serve(app, host="0.0.0.0", port=config.port, threads=SERVER_THREADS)` にする。

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件。既存の `test_status_and_reindex` などは相手が 127.0.0.1 なので通る）

- [ ] **Step 5: 差分を確かめる**（コミットはしない）

Run: `git diff --stat`

---

### Task 5: ファイルを開かずに大きさを返す `/api/check`（指摘 1・2(a) のサーバ側）

**Files:**
- Modify: `app.py`（`import os`、`api_check`）
- Test: `tests/test_app.py`

**Interfaces:**
- Consumes: `lookup(gen, i)`（既存）、`preview_kind`（既存）
- Produces: `GET /api/check/<int:gen>/<int:i>` → 200 `{"size": int}`／404／403／409／415（文は既存の `MSG_*`）

- [ ] **Step 1: 失敗するテストを書く**（`tests/test_app.py` の末尾）

```python
def test_check_returns_size(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    r = client.get(f"/api/check/{gen}/{item['id']}")
    assert r.status_code == 200 and r.get_json() == {"size": len(b"%PDF-1.4 test")}


def test_check_stale_generation_is_409(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    assert client.get(f"/api/check/{gen + 1}/{item['id']}").status_code == 409


def test_check_deleted_file_is_404(env):
    client, root, *_ = env
    gen, item = find(client, "見積書.pdf")
    (root / "営業" / "見積書.pdf").unlink()
    r = client.get(f"/api/check/{gen}/{item['id']}")
    assert r.status_code == 404 and "見つかりません" in r.get_json()["error"]


def test_check_not_previewable_is_415(env):
    client, *_ = env
    gen, item = find(client, "図面.dwg")
    assert client.get(f"/api/check/{gen}/{item['id']}").status_code == 415
```

- [ ] **Step 2: テストが失敗することを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest tests/test_app.py -q -k check`
Expected: FAIL（404 Not Found：`/api/check` が無い）

- [ ] **Step 3: 実装する**（`app.py`）

先頭の import に `import os` を足す（`import io` の次）。`api_file` の前に足す：

```python
    @app.get("/api/check/<int:gen>/<int:i>")
    def api_check(gen, i):
        """プレビューの前の確かめ。ファイルを開かず（ほかの人の削除・改名を邪魔しない）、大きさだけ返す。"""
        found, err = lookup(gen, i)
        if err:
            return err
        e, path = found
        if preview_kind(e.ext, e.is_dir) is None:
            return _error(MSG_NO_PREVIEW, 415)
        try:
            st = os.stat(long_path(path))
        except FileNotFoundError:
            return _error(MSG_NOT_FOUND, 404)
        except OSError:
            return _error(MSG_CANNOT_OPEN, 403)
        return {"size": st.st_size}
```

- [ ] **Step 4: テストが通ることを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

- [ ] **Step 5: 差分を確かめる**（コミットはしない）

Run: `git diff --stat`

---

### Task 6: 画面（プレビューの待ち・20MB の手動表示・動画を止める・作り直しボタン）（指摘 1・2(a)(b)・3）

**Files:**
- Modify: `static/app.js`
- Modify: `static/index.html:92`（下の帯）
- Modify: `static/style.css`（`.pv-load`、`#auto-note`）

**Interfaces:**
- Consumes: Task 4 の `can_reindex`・`reindex_time`、Task 5 の `/api/check`
- Produces: なし（画面だけ）

JavaScript には自動テストの仕組みが無いので、Step 4 でブラウザを使って確かめる。

- [ ] **Step 1: `static/app.js` を直す**

(1) 先頭の `let pvToken = 0;` の次に足す：

```js
const PREVIEW_AUTO_LIMIT = 20 * 1024 * 1024; // これより大きい画像・PDF は、ボタンを押したときだけ読む
const PREVIEW_DELAY = 250; // ↑↓キーで移ったとき、止まってから読むまでの待ち（押しっぱなしで読みに行かない）
let pvTimer = 0;
```

(2) `function select(idx) {` を `function select(idx, delay = 0) {` にし、最後の `showPreview(state.items[idx]);` を `schedulePreview(state.items[idx], delay);` にする。

(3) `// ---- プレビュー ----` の直後に足す：

```js
function stopMedia() {
  // 表示中の動画・音声・画像・PDF の読み込みを打ち切る（ファイルを開いたままにしない）
  for (const el of $("pv-body").querySelectorAll("video, audio, img, iframe")) {
    if (el.pause) el.pause();
    el.removeAttribute("src");
    if (el.load) el.load();
  }
}
function schedulePreview(it, delay) {
  clearTimeout(pvTimer);
  pvToken++; // 前の読み込みの結果は捨てる
  stopMedia();
  if (!delay) { showPreview(it); return; }
  showHeader(it);
  showMessage("…");
  pvTimer = setTimeout(() => showPreview(it), delay);
}
```

(4) `clearPreview` の先頭（`pvToken++;` の前）に `clearTimeout(pvTimer);` と `stopMedia();` を足す。

(5) `showPreview` を、見出し部分を `showHeader` に分けて次に置き換える：

```js
function showHeader(it) {
  showInfo(it);
  $("pv-actions").hidden = false;
  const of = $("open-folder");
  of.hidden = false;
  of.textContent = it.is_dir ? "このフォルダを開く" : "入っているフォルダを開く";
  const sn = $("same-name");
  sn.hidden = !(it.same_count >= 2);
  sn.textContent = `同じ名前のファイルを探す（${it.same_count}件）`;
  const url = `/api/file/${state.gen}/${it.id}`;
  const tab = $("open-tab");
  tab.hidden = !it.preview;
  tab.href = it.preview ? (it.preview === "text" ? `/api/text/${state.gen}/${it.id}?plain=1` : url) : "#";
}
function mediaEl(it, url) {
  let el;
  if (it.preview === "image") {
    el = document.createElement("img");
    el.alt = it.name;
    el.addEventListener("error", () => { if (el.isConnected && el.getAttribute("src")) showMessage("ファイルを開けませんでした。"); });
  } else if (it.preview === "pdf") {
    el = document.createElement("iframe");
    el.title = it.name;
  } else {
    el = document.createElement(it.preview);
    el.controls = true;
    el.preload = "none"; // 再生ボタンを押すまでファイルを読まない
  }
  el.src = url;
  return el;
}

async function showPreview(it) {
  const token = ++pvToken;
  stopMedia();
  const body = $("pv-body");
  body.className = "";
  body.replaceChildren();
  showHeader(it);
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
  // 画像・PDF・動画・音声は、ファイルを開かずに大きさと有無だけ確かめてから表示する
  let r;
  try { r = await fetch(`/api/check/${state.gen}/${it.id}`); } catch (e) { r = { ok: false, status: 0 }; }
  if (token !== pvToken) return;
  if (!r.ok) { showMessage(statusMessage(r.status)); return; }
  const { size } = await r.json();
  if (token !== pvToken) return;
  const url = `/api/file/${state.gen}/${it.id}`;
  if ((it.preview === "image" || it.preview === "pdf") && size > PREVIEW_AUTO_LIMIT) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "pv-load";
    b.textContent = `大きいファイルです（${fmtSize(size)}）。表示する`;
    b.addEventListener("click", () => {
      if (token !== pvToken) return;
      body.className = "";
      body.replaceChildren(mediaEl(it, url));
    });
    body.className = "pv-msg";
    body.replaceChildren(b);
    return;
  }
  body.append(mediaEl(it, url));
}
```

（元の `showPreview` の中の `showInfo`〜`tab.href` と、`HEAD` で確かめる部分はすべて消す。）

(6) ↑↓キーの処理の最後の行 `select(Math.min(state.items.length - 1, Math.max(0, next)));` を `select(Math.min(state.items.length - 1, Math.max(0, next)), PREVIEW_DELAY);` にする（クリックはそのまま＝すぐ読む）。

(7) `loadStatus` の `$("reindex").disabled = s.running;` の次に足す：

```js
  $("reindex").hidden = !s.can_reindex;
  $("auto-note").hidden = !!s.can_reindex;
  $("auto-note").textContent = `一覧は毎晩 ${s.reindex_time} に自動で作り直します`;
```

(8) 作り直しボタンの処理を次に置き換える：

```js
$("reindex").addEventListener("click", async () => {
  if (!confirm("一覧の作り直しを始めますか？\n共有フォルダ全体を読むので、終わるまでファイルサーバに負担がかかります。急ぎでなければ、夜中の自動の作り直しを待ってください。")) return;
  $("reindex").disabled = true;
  try {
    const r = await fetch("/api/reindex", { method: "POST" });
    if (r.status === 403) toast("一覧の作り直しは、サーバPCの画面（localhost）からだけ行えます");
    else toast((await r.json()).started ? "一覧の作り直しを始めました" : "すでに作り直し中です");
  } catch (e) { toast("サーバーに接続できません"); }
  loadStatus();
});
```

- [ ] **Step 2: `static/index.html` と `static/style.css` を直す**

`index.html:92` を次にする：

```html
<footer><span id="status"></span><span id="auto-note" hidden></span><button id="reindex" type="button" hidden>一覧を作り直す</button></footer>
```

`style.css` の `footer button:disabled { … }` の次に足す：

```css
#auto-note { color: var(--muted); }
.pv-load {
  height: 44px; padding: 0 20px; border-radius: 8px; font-size: 13px;
  border: 1px solid var(--border); background: var(--surface); color: var(--text);
}
.pv-load:hover { background: var(--hover); }
```

- [ ] **Step 3: 自動テストで壊れていないことを確かめる**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件）

- [ ] **Step 4: ブラウザで確かめる**（見本は scratchpad に作る）

1. scratchpad に見本フォルダ `demo\技術` を作り、次を置く：`a.txt`〜`j.txt`（10個、各数バイト）、`大きい.pdf`（25MB、`%PDF-1.4` で始まる中身を `b"0" * (25*1024*1024)` で埋める）、`小さい.pdf`（`%PDF-1.4 test`）、`動画.mp4`（数KB）。
2. scratchpad に `config.json`（共有 `技術` → 上の見本、`port` は 8095）と `title.txt` を置き、worktree の `create_app(<scratchpad の設定フォルダ>)` を waitress で起動する小さな起動用スクリプトを書いて、ターミナルのタブで動かす（`mcp__terminal__run_in_terminal`）。
3. ブラウザ（内蔵のブラウザ）で `http://localhost:8095/` を開き、次を確かめる：
   - 下の帯に「一覧を作り直す」ボタンが出る。押すと確認が出て、「キャンセル」なら始まらない。
   - `a.txt` をクリックしてから ArrowDown を10回続けて送る（`computer` の `key` に `repeat: 10`）。そのあとの `read_network_requests` で、`/api/text/` への要求が2回以下であること（押しっぱなしで毎回読みに行かない）。
   - `大きい.pdf` を選ぶと「大きいファイルです（25 MB）。表示する」が出て、`/api/file/` への要求が出ていない。押すと表示される。
   - `小さい.pdf` を選ぶと、`/api/check/` が1回・`/api/file/` が1回で、`HEAD` の要求が無い。
   - `動画.mp4` を選んでも `/api/file/` への要求が出ない（再生ボタンを押すまで読まない）。
4. 同じページを、サーバPCの名前のアドレス（`http://<PCの名前>:8095/`。名前は `hostname` コマンドで調べる）で開き、ボタンの代わりに「一覧は毎晩 02:00 に自動で作り直します」が出ること。
   - 未確認：自分のPCの名前で開いたとき、つないできた相手が `::1` になるPCがあるかもしれない。ボタンが出てしまったら、`/api/status` の `can_reindex` と、サーバの記録に出る相手の住所を控えてユーザーに報告する（勝手に localhost の判定を広げたり狭めたりしない）。
   - 確かめ用のサーバは `0.0.0.0` で待ち受けるので、見本フォルダだけを共有にする（本物のフォルダを設定に書かない）。
5. ダークの表示でも、`大きいファイルです` のボタンと帯の文が読めること（スクリーンショットで確かめる）。
6. 確かめ終わったら、ターミナルのタブを閉じる（`stop_terminal_tab` の `close: true`）。

- [ ] **Step 5: 差分を確かめる**（コミットはしない）

Run: `git diff --stat`
Expected: `static/app.js`・`static/index.html`・`static/style.css`

---

### Task 7: 説明書・README・版を 0.2.0 に

**Files:**
- Modify: `app.py:24`（`APP_VERSION = "0.2.0"`）
- Modify: `README.md`
- Modify: `docs/manual/取扱説明書.md`
- Modify: `docs/manual/取扱説明書.pdf`（作り直す）

**Interfaces:**
- Consumes: Task 1〜6 の動き

- [ ] **Step 1: 版を上げる**

`app.py` の `APP_VERSION` を `"0.2.0"` に、README と取扱説明書の「バージョン 0.1.1」を「バージョン 0.2.0」に、取扱説明書の `file-search-v0.1.1.zip` を `file-search-v0.2.0.zip` にする。

- [ ] **Step 2: README を直す**

「使う前の注意」の「一覧の作り直し」の項目を次にする：

```markdown
- **一覧の作り直し**：一覧づくりでは、共有フォルダの中のファイル名・大きさ・更新日時を順番に読みます（ファイルの中身は読みません）。ふだんは夜中（`reindex_time`）に自動で動き、その時刻にサーバPCが止まっていても、4時間以内なら追いかけて作ります。画面の「一覧を作り直す」ボタンは、サーバPCで `起動.bat` が開いた画面（アドレスが `localhost` のもの）にだけ出て、押すと確認が出ます。ほかのPCの画面には、自動で作り直す時刻が出ます。
- **読まないフォルダ**：ごみ箱（`#recycle`・`$RECYCLE.BIN` など）・NAS のスナップショット（`.snapshot` など）・システム用のフォルダは読みません。ほかにも読ませたくないフォルダがあれば、`config.json` の `exclude` にフォルダ名を書きます（例：`"exclude": ["退避", "古い資料"]`）。
- **途中で接続が切れたとき**：一覧づくりの途中でファイルサーバとの接続が続けて切れたら、そこでやめて前回の一覧を使い続けます（ほぼ空の一覧で上書きしません）。
```

同じ節の最後の項目（「このアプリは、共有フォルダのファイルを消したり…」）を次にする：

```markdown
- このアプリは、共有フォルダのファイルを消したり書き換えたりしません。プレビューは、↑↓キーで行を移ったときは止まってから読みます。20MB を超える画像・PDF はボタンを押したときだけ、動画・音声は再生ボタンを押したときだけ読みます。別の行に移ると、読み込みを止めます。
```

「準備」の `config.json` の項目の説明に `- `exclude`: 読ませたくないフォルダ名の一覧（書かなくてもよい）` を足す。

- [ ] **Step 3: 取扱説明書を直す**

- 3-1 の表に行を足す：`| `exclude` | 読ませたくないフォルダ名の一覧。書かなくてもかまいません（例：`["退避", "古い資料"]`）。ごみ箱・スナップショット・システム用のフォルダは、書かなくても読みません |`
- 6章の最後の項目を、README の Step 2 の最後の項目と同じ内容に置き換え、次の項目を足す：`- 20MB を超える画像・PDF は「大きいファイルです（〇MB）。表示する」と出ます。押すと表示します。`
- 12章を次の内容にする（写真 `images/status.png` はそのまま使う）：
  - 一覧は毎日 `reindex_time` の時刻（はじめは午前2時）に自動で作り直す。その時刻にサーバPCが止まっていても、4時間以内なら追いかけて作る。その間も前の一覧で検索できる。
  - すぐに作り直したいときは、**サーバPCで `起動.bat` が開いた画面（アドレスが `localhost` のもの）** の右下の「一覧を作り直す」を押す。確認が出るので「OK」を押す。
  - ほかのPCの画面にはボタンが出ず、「一覧は毎晩 02:00 に自動で作り直します」と出る。サーバPCでも、PCの名前のアドレスで開いた画面にはボタンが出ない。
  - 既存の「作り直し中…」「新しく置いたファイルは次の作り直しまで出ない」の項目は残す。「このボタンは、社内のどのPCからも押せます」の項目は消す。
- 13章（困ったとき）に行を足す：
  - `| 「一覧を作り直す」ボタンが無い | サーバPCで `起動.bat` が開いた画面（アドレスが localhost のもの）にだけ出ます。ほかのPCからは押せません |`
  - 「〇〇：読めませんでした（前回分を表示中）」の行の対処に、`一覧づくりの途中で接続が続けて切れたときも、こう出ます。` を足す。
- 「大事な注意：見える範囲」の枠はそのまま。

- [ ] **Step 4: PDF を作り直して確かめる**

Run（`docs/manual` で）: `PYTHONIOENCODING=utf-8 <本体のフォルダ>/.venv/Scripts/python.exe make_pdf.py`
- ページ数を数え（18 前後）、ユーザー名や `file:///` が PDF に入っていないことを確かめる（前回と同じ方法：PDF の中身を展開して Windows のユーザー名・`users`・`file:///` を探す。0件であること）。
- 書き換えた章のページを、`manual-screenshots` スキルの `cdp.py` で `file:///…pdf#page=N&zoom=page-fit` を開いて撮り、目で確かめる（番号付きの手順が途中で 1. に戻っていないか、表が崩れていないか）。
- `<本体のフォルダ>/.venv/Scripts/python.exe -I ~/.claude/skills/manual-screenshots/scripts/check_manual_sync.py .` で「要確認: 0 件」。

- [ ] **Step 5: 全体の確認**

Run: `<本体のフォルダ>/.venv/Scripts/python.exe -m pytest -q`
Expected: PASS（全件。今までの 103 件＋今回足した分）

Run: `git diff --stat`
Expected: `app.py`・`config.py`・`indexer.py`・`reindex.py`・`store.py`・`static/*`・`tests/*`・`README.md`・`docs/manual/*` と、この計画・設計メモ

ここで作業を止め、ユーザーにコミットの許可を求める（GitHub への送信と v0.2.0 の Release は、そのあと別に許可を取る。手順は github-publish スキルの「7. 公開後に直すとき」と「4. Releases」）。
