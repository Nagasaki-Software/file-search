from textpreview import TEXT_LIMIT, decode_text


def test_limit_value():
    assert TEXT_LIMIT == 204800


def test_decode_utf8():
    assert decode_text("日本語".encode("utf-8")) == "日本語"


def test_decode_utf8_bom():
    assert decode_text("﻿見出し".encode("utf-8")) == "見出し"


def test_decode_cp932():
    assert decode_text("仕様書".encode("cp932")) == "仕様書"


def test_decode_utf8_cut_in_middle():
    data = b"a" * (TEXT_LIMIT - 2) + "あ".encode("utf-8")[:-1]  # 上限で最後の文字が途中で切れている
    assert decode_text(data) == "a" * (TEXT_LIMIT - 2)


def test_short_cp932_not_cut():
    assert decode_text(b"\x82\xa0") == "あ"
    assert decode_text(b"abc\x93\xfa") == "abc日"
