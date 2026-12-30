import csv
import io
import os
import re
from datetime import datetime

import pytest

from app import create_app
import app as app_module
from config import Config, Share

PANEL = {"X-File-Search": "1"}  # 自分の画面が作り直しのときに付ける印


@pytest.fixture
def env(tmp_path):
    root = tmp_path / "share"
    (root / "営業").mkdir(parents=True)
    (root / "営業" / "見積書.pdf").write_bytes(b"%PDF-1.4 test")
    (root / "メモ.txt").write_bytes("社内メモ".encode("cp932"))
    (root / "大きい.txt").write_bytes(b"a" * (200 * 1024 + 10))
    (root / "図.svg").write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    (root / "動画.mp4").write_bytes(bytes(range(256)) * 4)
    (root / "図面.dwg").write_bytes(b"dwg")
    (root / "危険.html").write_bytes(b"<script>alert(1)</script>")
    base = tmp_path / "app"
    base.mkdir()
    (base / "title.txt").write_text("<b>技術&総務</b>", encoding="utf-8")
    config = Config((Share("技術", str(root)),), 8090, "02:00")
    app = create_app(base, config, start_background=False)
    ext = app.extensions["file_search"]
    ext["reindexer"].start()
    ext["reindexer"].join(10)
    return app.test_client(), root, base, config


def find(client, name):
    data = client.get("/api/search", query_string={"q": name}).get_json()
    item = next(i for i in data["items"] if i["name"] == name)
    return data["gen"], item


def reindex(client):
    client.post("/api/reindex", headers=PANEL)
    client.application.extensions["file_search"]["reindexer"].join(10)


def search(client, **qs):
    return client.get("/api/search", query_string=qs).get_json()


def test_index_page_title_escaped(env):
    client, *_ = env
    html = client.get("/").get_data(as_text=True)
    assert html.count("&lt;b&gt;技術&amp;総務&lt;/b&gt;") == 2
    assert "<b>" not in html


def test_health(env):
    assert env[0].get("/api/health").get_json() == {"app": "file-search"}


def test_search_item_shape(env):
    client, root, *_ = env
    gen, item = find(client, "見積書.pdf")
    assert item["path"] == str(root) + "\\営業\\見積書.pdf"
    assert item["folder"] == str(root) + "\\営業"
    assert item["share"] == "技術"
    assert item["icon"] == "pdf" and item["preview"] == "pdf"
    assert item["is_dir"] is False and item["size"] == 13
    _, folder = find(client, "営業")
    assert folder["is_dir"] is True and folder["size"] is None and folder["folder"] == str(root)


def test_search_params(env):
    client, *_ = env
    d = client.get("/api/search", query_string={"ext": "txt", "sort": "size", "order": "desc"}).get_json()
    assert [i["name"] for i in d["items"]] == ["大きい.txt", "メモ.txt"]
    assert client.get("/api/search", query_string={"type": "folder"}).get_json()["total"] == 1


def test_file_pdf(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    r = client.get(f"/api/file/{gen}/{item['id']}")
    assert r.status_code == 200
    assert r.mimetype == "application/pdf"
    assert r.data == b"%PDF-1.4 test"
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_file_range_for_video(env):
    client, *_ = env
    gen, item = find(client, "動画.mp4")
    r = client.get(f"/api/file/{gen}/{item['id']}", headers={"Range": "bytes=0-9"})
    assert r.status_code == 206 and len(r.data) == 10


def test_svg_has_csp(env):
    client, *_ = env
    gen, item = find(client, "図.svg")
    r = client.get(f"/api/file/{gen}/{item['id']}")
    assert "script-src 'none'" in r.headers["Content-Security-Policy"]


def test_file_not_previewable_is_415(env):
    client, *_ = env
    for name in ("図面.dwg", "危険.html", "営業"):
        gen, item = find(client, name)
        r = client.get(f"/api/file/{gen}/{item['id']}")
        assert r.status_code == 415
        assert "プレビューできません" in r.get_json()["error"]


def test_stale_generation_is_409(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    r = client.get(f"/api/file/{gen + 1}/{item['id']}")
    assert r.status_code == 409
    assert "もう一度検索" in r.get_json()["error"]


def test_out_of_range_is_404(env):
    client, *_ = env
    gen, _ = find(client, "見積書.pdf")
    assert client.get(f"/api/file/{gen}/99999").status_code == 404


def test_deleted_file_is_404(env):
    client, root, *_ = env
    gen, item = find(client, "見積書.pdf")
    os.remove(root / "営業" / "見積書.pdf")
    r = client.get(f"/api/file/{gen}/{item['id']}")
    assert r.status_code == 404
    assert "移動・削除" in r.get_json()["error"]
    r = client.get(f"/api/text/{gen}/{item['id']}")
    assert r.status_code == 415  # pdf はテキストのプレビュー対象外


def test_text_cp932(env):
    client, *_ = env
    gen, item = find(client, "メモ.txt")
    d = client.get(f"/api/text/{gen}/{item['id']}").get_json()
    assert d == {"text": "社内メモ", "truncated": False}


def test_text_truncated(env):
    client, *_ = env
    gen, item = find(client, "大きい.txt")
    d = client.get(f"/api/text/{gen}/{item['id']}").get_json()
    assert d["truncated"] is True and len(d["text"]) == 200 * 1024


def test_status_and_reindex(env):
    client, *_ = env
    s = client.get("/api/status").get_json()
    assert s["count"] == 8
    assert s["shares"] == ["技術"]
    assert s["types"][0] == {"key": "folder", "label": "フォルダ"}
    assert s["running"] is False and s["failed_shares"] == [] and s["built_at"]
    assert client.post("/api/reindex", headers=PANEL).get_json() == {"started": True}


def test_generation_increases_after_reindex(env):
    client, *_ = env
    gen1, _ = find(client, "見積書.pdf")
    client.post("/api/reindex", headers=PANEL)
    client.application.extensions["file_search"]["reindexer"].join(10)
    gen2, _ = find(client, "見積書.pdf")
    assert gen2 == gen1 + 1


def test_removed_share_is_hidden(env, tmp_path):
    _, root, base, _ = env
    other = Config((Share("総務", str(tmp_path / "other")),), 8090, "02:00")
    client = create_app(base, other, start_background=False).test_client()
    assert client.get("/api/search").get_json()["total"] == 0


def test_generation_differs_after_restart(env):
    import time

    _, _, base, config = env
    app_a = create_app(base, config, start_background=False)
    client_a = app_a.test_client()
    gen_old, item = find(client_a, "見積書.pdf")  # 古い画面が持っている世代
    app_a.extensions["file_search"]["reindexer"].start()
    app_a.extensions["file_search"]["reindexer"].join(10)
    time.sleep(0.01)
    client_b = create_app(base, config, start_background=False).test_client()  # 再起動
    gen_new = client_b.get("/api/search").get_json()["gen"]
    assert gen_old != gen_new
    assert client_b.get(f"/api/file/{gen_old}/{item['id']}").status_code == 409


def test_text_plain_cp932(env):
    client, *_ = env
    gen, item = find(client, "メモ.txt")
    r = client.get(f"/api/text/{gen}/{item['id']}", query_string={"plain": "1"})
    assert r.status_code == 200
    assert r.mimetype == "text/plain" and r.mimetype_params["charset"] == "utf-8"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.get_data().decode("utf-8") == "社内メモ"
    assert client.get(f"/api/text/{gen + 1}/{item['id']}", query_string={"plain": "1"}).status_code == 409


def test_broken_index_starts_with_backup(env):
    client, root, base, config = env
    client.post("/api/reindex", headers=PANEL)
    client.application.extensions["file_search"]["reindexer"].join(10)
    (base / "data" / "index.db").write_bytes(b"broken")
    app2 = create_app(base, config, start_background=False)
    c2 = app2.test_client()
    s = c2.get("/api/status").get_json()
    assert s["count"] == 8
    assert "予備" in s["notice"]
    logs = list((base / "logs").glob("index_*.log"))
    assert any("予備" in p.read_text(encoding="utf-8") for p in logs)
    app2.extensions["file_search"]["reindexer"].start()
    app2.extensions["file_search"]["reindexer"].join(10)
    assert c2.get("/api/status").get_json()["notice"] is None


def test_search_item_has_rel_dir_and_same_count(env):
    client, *_ = env
    _, item = find(client, "見積書.pdf")
    assert item["rel_dir"] == "営業" and item["same_count"] == 1
    _, folder = find(client, "営業")
    assert folder["rel_dir"] == "" and folder["same_count"] == 0


def test_search_folder_and_warning(env):
    client, *_ = env
    d = search(client, fshare="技術", fdir="営業")
    assert [i["name"] for i in d["items"]] == ["見積書.pdf"] and d["warning"] is None
    assert search(client, fshare="技術", fdir="\\営業\\")["total"] == 1  # 前後の \ は無視
    d = search(client, fshare="技術", fdir="無い")
    assert d["total"] == 0 and "一覧にありません" in d["warning"]
    assert search(client, fshare="技術")["total"] == 7  # 共有の直下
    assert search(client, fshare="技術", sub="1")["total"] == 8


def test_search_dates_and_bad_date(env):
    client, root, *_ = env
    old = datetime(2020, 1, 1, 12, 0).timestamp()
    os.utime(root / "メモ.txt", (old, old))
    reindex(client)
    assert [i["name"] for i in search(client, date="older")["items"]] == ["メモ.txt"]
    assert search(client, date="range", **{"from": "2019-12-31", "to": "2020-01-01"})["total"] == 1
    d = search(client, date="range", **{"from": "2026-12-31", "to": "2026-01-01"})
    assert d["total"] == 0 and d["warning"] is None  # 始まりが終わりより後なら0件
    d = search(client, date="range", **{"from": "2026-13-40"})
    assert d["total"] == 8 and "日付の指定が正しくない" in d["warning"]


def test_search_unknown_share_means_all(env):
    client, *_ = env
    assert search(client, share="存在しない")["total"] == 8
    assert search(client, fshare="存在しない", fdir="x")["total"] == 8


def test_search_same_and_dup(env):
    client, root, *_ = env
    (root / "営業" / "メモ.txt").write_bytes(b"x")
    reindex(client)
    assert search(client, same="ﾒﾓ.TXT")["total"] == 2
    d = search(client, dup="1")
    assert [i["name"] for i in d["items"]] == ["メモ.txt", "メモ.txt"]
    assert all(i["same_count"] == 2 for i in d["items"])


def export_rows(client, **qs):
    r = client.get("/api/export.csv", query_string=qs)
    assert r.status_code == 200
    return r, list(csv.reader(io.StringIO(r.data.decode("utf-8-sig"))))


def test_export_csv(env):
    client, root, *_ = env
    r, rows = export_rows(client, ext="txt", sort="size", order="desc")
    assert r.data.startswith(b"\xef\xbb\xbf")
    assert r.headers["Content-Type"].startswith("text/csv")
    assert "filename*=UTF-8''" in r.headers["Content-Disposition"]
    assert rows[0] == ["名前", "フォルダのパス", "フルパス", "共有", "種類", "更新日時", "サイズ（バイト）"]
    assert [x[0] for x in rows[1:]] == ["大きい.txt", "メモ.txt"]
    assert rows[1][1] == str(root) and rows[1][2] == str(root) + "\\大きい.txt"
    assert rows[1][3] == "技術" and rows[1][4] == "テキスト"
    assert re.fullmatch(r"\d{4}/\d\d/\d\d \d\d:\d\d", rows[1][5])
    assert rows[1][6] == str(200 * 1024 + 10)


def test_export_folder_row_and_limit(env, monkeypatch):
    client, *_ = env
    _, rows = export_rows(client, type="folder")
    assert rows[1][0] == "営業" and rows[1][4] == "フォルダ" and rows[1][6] == ""
    monkeypatch.setattr(app_module, "EXPORT_LIMIT", 3)
    _, rows = export_rows(client)
    assert len(rows) == 1 + 3


def test_export_formula_and_comma_names(env):
    client, root, *_ = env
    for name in ("=SUM(1).txt", "+1.txt", "-draft.txt", "@x.txt", "a,b.txt"):
        (root / name).write_bytes(b"x")
    reindex(client)
    _, rows = export_rows(client)
    names = {x[0] for x in rows[1:]}
    assert {"'=SUM(1).txt", "'+1.txt", "'-draft.txt", "'@x.txt", "a,b.txt"} <= names
    assert all(len(x) == 7 for x in rows)


def test_export_time_out_of_range_is_blank():
    assert app_module._fmt_time(-86400) == ""  # Windows では1970年より前を扱えない
    assert app_module._fmt_time(1e20) == ""
    assert re.fullmatch(r"\d{4}/\d\d/\d\d \d\d:\d\d", app_module._fmt_time(1.7e9))


def test_cell_guards_tab_and_cr():
    assert app_module._cell("\t=1") == "'\t=1"
    assert app_module._cell("\r=1") == "'\r=1"
    assert app_module._cell("普通.txt") == "普通.txt"
    assert app_module._cell(12) == 12


def test_should_build_now(tmp_path):
    db = tmp_path / "index.db"
    assert app_module._should_build_now(db) is True          # 初めて
    (tmp_path / "index.db.bak").write_bytes(b"")
    assert app_module._should_build_now(db) is False         # 予備で表示できる → 夜まで待つ
    (tmp_path / "index.db.bak").unlink()
    db.write_bytes(b"")
    assert app_module._should_build_now(db) is False         # 一覧がある


LAN = {"REMOTE_ADDR": "192.168.1.20"}


def test_reindex_rejected_from_lan(env):
    client, *_ = env
    r = client.post("/api/reindex", headers=PANEL, environ_base=LAN)
    assert r.status_code == 403
    assert "localhost" in r.get_json()["error"]
    assert client.application.extensions["file_search"]["reindexer"].running is False


def test_reindex_allowed_from_ipv6_loopback(env):
    client, *_ = env
    r = client.post("/api/reindex", headers=PANEL, environ_base={"REMOTE_ADDR": "::1"})
    assert r.get_json() == {"started": True}
    client.application.extensions["file_search"]["reindexer"].join(10)


def test_status_can_reindex(env):
    client, *_ = env
    assert client.get("/api/status").get_json()["can_reindex"] is True   # テストの相手は 127.0.0.1
    s = client.get("/api/status", environ_base=LAN).get_json()
    assert s["can_reindex"] is False
    assert s["reindex_time"] == "02:00"


def test_server_threads():
    assert app_module.SERVER_THREADS == 16


def test_check_returns_size(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    r = client.get(f"/api/check/{gen}/{item['id']}")
    assert r.status_code == 200 and r.get_json() == {"size": len(b"%PDF-1.4 test")}


def test_check_stale_generation_is_409(env):
    client, *_ = env
    gen, item = find(client, "見積書.pdf")
    assert client.get(f"/api/check/{gen + 1}/{item['id']}").status_code == 409


def test_check_deleted_file_is_404(env):
    client, root, *_ = env
    gen, item = find(client, "見積書.pdf")
    (root / "営業" / "見積書.pdf").unlink()
    r = client.get(f"/api/check/{gen}/{item['id']}")
    assert r.status_code == 404 and "見つかりません" in r.get_json()["error"]


def test_check_not_previewable_is_415(env):
    client, *_ = env
    gen, item = find(client, "図面.dwg")
    assert client.get(f"/api/check/{gen}/{item['id']}").status_code == 415
