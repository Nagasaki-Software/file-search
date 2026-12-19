import threading
from datetime import datetime

import reindex
from config import Share
from reindex import Reindexer


def make(tmp_path, done):
    root = tmp_path / "share"
    root.mkdir(exist_ok=True)
    (root / "a.pdf").write_bytes(b"x")
    return Reindexer(
        [Share("技術", str(root)), Share("総務", str(tmp_path / "down"))],
        "02:00",
        tmp_path / "index.db",
        tmp_path / "logs",
        lambda entries, meta: done.append((entries, meta)),
        lambda: [],
    )


def test_run_and_log(tmp_path):
    done = []
    r = make(tmp_path, done)
    assert r.start() is True
    r.join(10)
    assert r.running is False
    assert [e.name for e in done[0][0]] == ["a.pdf"]
    assert done[0][1]["failed_shares"] == ["総務"]
    logs = list((tmp_path / "logs").glob("index_*.log"))
    assert len(logs) == 1 and "総務" in logs[0].read_text(encoding="utf-8")


def test_no_double_run(tmp_path, monkeypatch):
    gate = threading.Event()

    def slow(*a, **k):
        gate.wait(5)
        return [], {"built_at": "x", "failed_shares": [], "skipped_count": 0}, []

    monkeypatch.setattr(reindex, "build_index", slow)
    r = make(tmp_path, [])
    assert r.start() is True
    assert r.running is True
    assert r.start() is False
    gate.set()
    r.join(5)
    assert r.start() is True
    r.join(5)


def test_failure_keeps_running_false_and_records_error(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("ディスクがいっぱい")

    monkeypatch.setattr(reindex, "build_index", boom)
    done = []
    r = make(tmp_path, done)
    r.start()
    r.join(5)
    assert done == []
    assert r.running is False
    assert "ディスクがいっぱい" in r.last_error


def test_tick_once_per_day(tmp_path, monkeypatch):
    calls = []
    r = make(tmp_path, [])
    monkeypatch.setattr(r, "start", lambda: calls.append(1) or True)
    r.tick(datetime(2026, 12, 18, 1, 59))
    r.tick(datetime(2026, 12, 18, 2, 0, 5))
    r.tick(datetime(2026, 12, 18, 2, 0, 40))
    r.tick(datetime(2026, 12, 19, 2, 0, 1))
    assert len(calls) == 2


def test_unwritable_log_does_not_lose_index(tmp_path):
    done = []
    r = make(tmp_path, done)
    blocker = tmp_path / "notadir"
    blocker.write_text("x", encoding="utf-8")
    r.log_dir = blocker / "logs"
    r.start()
    r.join(10)
    assert len(done) == 1
    assert [e.name for e in done[0][0]] == ["a.pdf"]
    assert r.running is False
    assert r.last_error is None
