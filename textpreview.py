"""テキストのプレビュー用の文字コード判定。"""

TEXT_LIMIT = 200 * 1024


def decode_text(data):
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        # 先頭 200KB で切ったため最後の1文字が途中で切れただけなら UTF-8 として読む
        if len(data) >= TEXT_LIMIT and e.start >= len(data) - 3:
            try:
                return data[: e.start].decode("utf-8")
            except UnicodeDecodeError:
                pass
    return data.decode("cp932", errors="replace")
