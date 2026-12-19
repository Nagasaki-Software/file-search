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
    assert file_type("rpcd", False) == "cad"  # RootPro CAD の図面
    assert file_type("rpct", False) == "cad"  # RootPro CAD のテンプレート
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
