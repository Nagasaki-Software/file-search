"""一覧を SQLite に保存・読み込みする。書き込みは別名に書いてから入れ替え、ひとつ前の一覧を予備に残す。"""
import json
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import NamedTuple


class Entry(NamedTuple):
    share: str
    rel_dir: str
    name: str
    ext: str
    is_dir: bool
    size: int
    mtime: float


_SCHEMA = """
CREATE TABLE entries (share TEXT, rel_dir TEXT, name TEXT, ext TEXT, is_dir INTEGER, size INTEGER, mtime REAL);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
"""


def save_index(db_path, entries, meta):
    db_path = Path(db_path)
    tmp = db_path.with_name(db_path.name + ".tmp")
    if tmp.exists():
        tmp.unlink()  # 前回失敗したときの作りかけ
    con = sqlite3.connect(tmp)
    try:
        con.executescript(_SCHEMA)
        con.executemany("INSERT INTO entries VALUES (?,?,?,?,?,?,?)", entries)
        con.executemany(
            "INSERT INTO meta VALUES (?,?)",
            [(k, json.dumps(v, ensure_ascii=False)) for k, v in meta.items()],
        )
        con.commit()
    finally:
        con.close()
    if db_path.exists():
        os.replace(db_path, _backup_path(db_path))
    os.replace(tmp, db_path)


def _backup_path(db_path):
    return db_path.with_name(db_path.name + ".bak")


def load_index(db_path):
    db_path = Path(db_path)
    if not db_path.exists():
        return [], {}
    con = sqlite3.connect(db_path)
    try:
        rows = con.execute("SELECT share, rel_dir, name, ext, is_dir, size, mtime FROM entries ORDER BY rowid").fetchall()
        meta = {k: json.loads(v) for k, v in con.execute("SELECT key, value FROM meta")}
    finally:
        con.close()
    return [Entry(s, r, n, e, bool(d), z, m) for s, r, n, e, d, z, m in rows], meta


def _set_aside(path):
    """壊れたファイルは消さずに名前を変えてよける。"""
    dest = path.with_name(f"{path.name.removesuffix('.bak')}.broken-{datetime.now():%Y%m%d-%H%M%S%f}")
    os.replace(path, dest)


def open_index(db_path):
    """起動時の読み込み。本体が壊れていたら予備を使う。戻り値は (entries, meta, 知らせ or None)。"""
    db_path = Path(db_path)
    bak = _backup_path(db_path)
    broken = False
    if db_path.exists():
        try:
            return (*load_index(db_path), None)
        except (sqlite3.DatabaseError, ValueError):
            _set_aside(db_path)  # 本体が無くなるので、起動後すぐ作り直しが始まる
            broken = True
    if bak.exists():
        try:
            entries, meta = load_index(bak)
        except (sqlite3.DatabaseError, ValueError):
            _set_aside(bak)
        else:
            notice = "一覧のファイルが壊れていたため、予備（ひとつ前の一覧）で表示しています。今夜の自動の作り直しで最新になります。"
            return entries, meta, notice if broken else None
    if broken:
        return [], {}, "一覧のファイルが壊れていたため、作り直しています。終わるまで検索結果は出ません。"
    return [], {}, None
