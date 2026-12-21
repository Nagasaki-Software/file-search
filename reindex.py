"""一覧の作り直しを1つずつ実行し、毎日決まった時刻にも実行する。"""
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from indexer import DEFAULT_EXCLUDES, build_index


CATCH_UP = timedelta(hours=4)  # 時刻を逃しても、この間なら追いかけて実行する（既定 02:00 なら 06:00 まで）


class Reindexer:
    def __init__(self, shares, reindex_time, db_path, log_dir, on_done, get_previous, excludes=DEFAULT_EXCLUDES,
                 get_built_at=lambda: None):
        self.shares = shares
        self.reindex_time = reindex_time
        self.db_path = Path(db_path)
        self.log_dir = Path(log_dir)
        self.on_done = on_done
        self.get_previous = get_previous
        self.excludes = excludes
        self.get_built_at = get_built_at
        self.running = False
        self.progress = 0
        self.last_error = None
        self._lock = threading.Lock()
        self._thread = None
        self._last_slot = None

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
                self.shares, self.db_path, self.get_previous(), on_progress=self._set_progress, excludes=self.excludes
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
        h, m = map(int, self.reindex_time.split(":"))
        slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
        if slot > now:
            slot -= timedelta(days=1)
        if now - slot >= CATCH_UP or self._last_slot == slot:
            return
        self._last_slot = slot
        built = self.get_built_at()
        if built and datetime.fromisoformat(built) >= slot:
            return  # その回の一覧はもうある（作り直しのあとで再起動した）。同じ晩に2度読まない
        self.start()

    def _safe_tick(self, now):
        try:
            self.tick(now)
        except Exception as e:  # 確かめる処理が止まると、夜の作り直しが黙って止まり続けるため
            self._write_log([f"[失敗] 自動の作り直しの時刻の確認でエラー: {type(e).__name__}: {e}"])

    def start_scheduler(self):
        def loop():
            while True:
                self._safe_tick(datetime.now())
                time.sleep(20)

        threading.Thread(target=loop, daemon=True).start()
