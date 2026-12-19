from store import Entry, load_index, open_index, save_index


def sample():
    return [
        Entry("技術", "", "営業", "", True, 0, 1700000000.0),
        Entry("技術", "営業", "見積書.pdf", "pdf", False, 1234, 1700000100.5),
    ]


def test_roundtrip(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {"built_at": "2026-12-18T02:00:00", "failed_shares": ["総務"], "skipped_count": 2})
    entries, meta = load_index(db)
    assert entries == sample()
    assert entries[0].is_dir is True
    assert meta == {"built_at": "2026-12-18T02:00:00", "failed_shares": ["総務"], "skipped_count": 2}
    assert not (tmp_path / "index.db.tmp").exists()


def test_replace_existing(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {})
    save_index(db, sample()[:1], {"skipped_count": 0})
    entries, _ = load_index(db)
    assert len(entries) == 1


def test_leftover_tmp_is_overwritten(tmp_path):
    db = tmp_path / "index.db"
    (tmp_path / "index.db.tmp").write_bytes(b"broken")
    save_index(db, sample(), {})
    assert len(load_index(db)[0]) == 2


def test_missing(tmp_path):
    assert load_index(tmp_path / "none.db") == ([], {})


def test_previous_index_kept_as_backup(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {"built_at": "1"})
    save_index(db, sample()[:1], {"built_at": "2"})
    assert load_index(db)[1] == {"built_at": "2"}
    assert load_index(tmp_path / "index.db.bak")[1] == {"built_at": "1"}


def test_open_normal(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {"built_at": "1"})
    assert open_index(db) == (sample(), {"built_at": "1"}, None)


def test_open_broken_uses_backup(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {"built_at": "1"})
    save_index(db, sample()[:1], {"built_at": "2"})
    db.write_bytes(b"this is not a database")
    entries, meta, notice = open_index(db)
    assert meta == {"built_at": "1"} and len(entries) == 2
    assert "予備" in notice
    assert not db.exists()  # 壊れたものは脇によけて、すぐ作り直させる
    assert len(list(tmp_path.glob("index.db.broken-*"))) == 1
    assert (tmp_path / "index.db.bak").exists()  # 予備はそのまま残す


def test_open_truncated_and_no_backup(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample() * 500, {})
    db.write_bytes(db.read_bytes()[:2000])
    entries, meta, notice = open_index(db)
    assert (entries, meta) == ([], {})
    assert "作り直" in notice
    assert not db.exists()


def test_open_both_broken(tmp_path):
    db = tmp_path / "index.db"
    db.write_bytes(b"broken")
    (tmp_path / "index.db.bak").write_bytes(b"broken too")
    entries, meta, notice = open_index(db)
    assert (entries, meta) == ([], {})
    assert notice
    assert len(list(tmp_path.glob("index.db.broken-*"))) == 2


def test_open_missing_main_uses_backup(tmp_path):
    db = tmp_path / "index.db"
    save_index(db, sample(), {"built_at": "1"})
    db.rename(tmp_path / "index.db.bak")  # 入れ替えの途中で止まった状態
    entries, meta, notice = open_index(db)
    assert meta == {"built_at": "1"} and notice is None


def test_open_nothing(tmp_path):
    assert open_index(tmp_path / "index.db") == ([], {}, None)
