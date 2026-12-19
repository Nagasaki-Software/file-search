"""一覧の作り直しを1つずつ実行し、毎日決まった時刻にも実行する。"""
import threading
import time
from datetime import datetime
from pathlib import Path

from indexer import build_index


class Reindexer:
    def __init__(self, shares, reindex_time, db_path, log_dir, on_done, get_previous):
        self.shares = shares
        self.reindex_time = reindex_time
        self.db_path = Path(db_path)
        self.log_dir = Path(log_dir)
        self.on_done = on_done
        self.get_previous = get_previous
        self.running = False
        self.progress = 0
        self.last_error = None
        self._lock = threading.Lock()
        self._thread = None
        self._last_auto_date = None

    def start(self):
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.progress = 0
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return True

    def join(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    def _set_progress(self, n):
        self.progress = n

    def _run(self):
        try:
            entries, meta, log = build_index(
                self.shares, self.db_path, self.get_previous(), on_progress=self._set_progress
            )
            self.on_done(entries, meta)
            self.last_error = None
            self._write_log([f"一覧を作り直しました: {len(entries)}件"] + log)
        except Exception as e:  # 失敗しても前の一覧で使い続ける
            self.last_error = f"{type(e).__name__}: {e}"
            self._write_log([f"[失敗] 一覧の作り直しに失敗しました: {self.last_error}"])
        finally:
            self.running = False

    def _write_log(self, lines):
        try:  # 記録は努力目標。書けなくても作り直し自体は止めない
            self.log_dir.mkdir(parents=True, exist_ok=True)
            now = datetime.now()
            path = self.log_dir / f"index_{now:%Y%m%d}.log"
            with open(path, "a", encoding="utf-8") as f:
                for line in lines:
                    f.write(f"{now:%Y-%m-%d %H:%M:%S} {line}\n")
        except OSError:
            pass

    def tick(self, now):
        if now.strftime("%H:%M") == self.reindex_time and self._last_auto_date != now.date():
            self._last_auto_date = now.date()
            self.start()

    def start_scheduler(self):
        def loop():
            while True:
                self.tick(datetime.now())
                time.sleep(20)

        threading.Thread(target=loop, daemon=True).start()
