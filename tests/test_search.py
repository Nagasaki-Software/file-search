from datetime import datetime

from search import LIMIT, SearchIndex, date_range, norm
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
    assert date_range("range", "1900-01-01", "") == (None, None, False)  # Windows では1970年より前を扱えない
    assert date_range("range", "", "9999-12-31") == (None, None, False)  # 1日足すと日付の範囲を超える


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
