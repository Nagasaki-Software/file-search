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
