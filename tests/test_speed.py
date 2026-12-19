import random
import time

from search import SearchIndex
from store import Entry

WORDS = ["見積", "図面", "報告書", "議事録", "仕様", "2024", "2025", "2026", "A棟", "B棟", "検査", "写真"]
EXTS = ["pdf", "xlsx", "docx", "dwg", "jpg", "txt", "", "png"]


def build(n=300_000):
    rnd = random.Random(1)
    out = []
    for i in range(n):
        ext = rnd.choice(EXTS)
        name = "_".join(rnd.sample(WORDS, 3)) + f"_{i}" + (f".{ext}" if ext else "")
        out.append(Entry(rnd.choice(["技術", "総務", "営業"]), f"d{i % 500}\\s{i % 37}", name, ext, ext == "", 0 if ext == "" else rnd.randint(1, 10**8), rnd.random() * 1e9))
    return out


def test_search_speed():
    idx = SearchIndex(build())
    cases = [
        dict(q="見積"),
        dict(q="図面 2026"),
        dict(exts="dwg"),
        dict(q="", sort="size", desc=True),
        dict(q="存在しない語"),
        dict(date_min=500_000_000.0),
        dict(q="", date_max=500_000_000.0, sort="mtime", desc=True),
        dict(folder=("技術", "d1"), sub=True),
        dict(dup=True),
        dict(same="見積_図面_報告書_1.pdf"),
    ]
    for c in cases:
        t = time.perf_counter()
        idx.search(**c)
        elapsed = time.perf_counter() - t
        assert elapsed < 0.3, f"{c}: {elapsed:.3f}秒"
