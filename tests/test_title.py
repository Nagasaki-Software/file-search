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
