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


def test_reparse_point_dir_is_listed_but_not_descended(tmp_path, monkeypatch):
    import stat as stat_mod

    root = make_tree(tmp_path / "share")
    real = os.scandir

    class FakeStat:
        def __init__(self, st):
            self._st = st
            self.st_file_attributes = stat_mod.FILE_ATTRIBUTE_REPARSE_POINT | 0x10

        def __getattr__(self, k):
            return getattr(self._st, k)

    class FakeEntry:
        def __init__(self, de):
            self._de = de
            self.name = de.name

        def is_dir(self, **kw):
            return self._de.is_dir(**kw)

        def is_junction(self):
            return False

        def stat(self, **kw):
            return FakeStat(self._de.stat(**kw))

    def fake(p):
        it = real(p)
        items = [FakeEntry(d) if d.name == "図面" else d for d in it]
        it.close()

        class Ctx(list):
            def __enter__(self):
                return iter(self)

            def __exit__(self, *a):
                return False

        return Ctx(items)

    monkeypatch.setattr(os, "scandir", fake)
    entries, _ = scan_share(Share("技術", str(root)))
    names = {e.name for e in entries}
    assert "図面" in names and "a.dwg" not in names
    assert "営業" in names and "report.TXT" in names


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

    calls = {"root": 0}

    def fake(p):
        if str(p) == str(root):
            calls["root"] += 1
            if calls["root"] > 1:  # 走り始めたあとで、ファイルサーバそのものが切れた
                raise net_error(64)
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

    calls = {"root": 0}

    def fake(p):
        if str(p) == str(root):
            calls["root"] += 1
            if calls["root"] > 1:
                raise net_error(64)
        if str(p)[-1] in "ABCDE":
            raise net_error(64)
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    old = [Entry("技術", "", "前回.pdf", "pdf", False, 1, 1.0)]
    entries, meta, log = build_index([Share("技術", str(root))], tmp_path / "i.db", old)
    assert [e.name for e in entries] == ["前回.pdf"]
    assert meta["failed_shares"] == ["技術"]
    assert any("接続が切れた" in line for line in log)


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


def test_dead_sibling_links_with_live_root_do_not_abort(tmp_path, monkeypatch):
    root = make_five(tmp_path / "share")
    real = os.scandir

    def fake(p):
        if str(p)[-1] in "ABC":  # 使われなくなったリンク先が3つ並んでいる。入口は読める
            raise net_error(53)
        return real(p)

    monkeypatch.setattr(os, "scandir", fake)
    entries, skipped = scan_share(Share("技術", str(root)))
    assert len(skipped) == 3
    assert {"D.txt", "E.txt"} <= {e.name for e in entries}
