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
    "cad": ("CAD", {"dwg", "dxf", "jww", "jwc", "step", "stp", "iges", "igs", "3dm", "rpcd", "rpct"}),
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
