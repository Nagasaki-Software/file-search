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
