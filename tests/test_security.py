"""ほかのサイトや、おかしな名前・リンク・長い検索から守れているかのテスト。"""
import json
import os
import shutil
import subprocess

import pytest

import app as app_module
from app import create_app
from config import Config, ConfigError, Share, load_config
from indexer import build_index, scan_share
from search import SearchIndex
from store import Entry, load_index

PANEL = {"X-File-Search": "1"}  # 自分の画面が作り直しのときに付ける印
BAD_NAME = "壊れ" + chr(0xD800) + ".txt"


def make(tmp_path, hosts=()):
    root = tmp_path / "share"
    (root / "営業").mkdir(parents=True, exist_ok=True)
    (root / "営業" / "メモ.txt").write_text("共有の中", encoding="utf-8")
    (root / "図.svg").write_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>")
    (root / "図.png").write_bytes(b"png")
    base = tmp_path / "app"
    base.mkdir(exist_ok=True)
    app = create_app(base, Config((Share("技術", str(root)),), 8090, "02:00", hosts=hosts), start_background=False)
    r = app.extensions["file_search"]["reindexer"]
    r.start()
    r.join(10)
    return app.test_client(), root


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module.socket, "gethostname", lambda: "Server-PC")
    monkeypatch.setattr(app_module.socket, "getfqdn", lambda: "server-pc.corp.example")
    return make(tmp_path)


def find(client, name):
    d = client.get("/api/search", query_string={"q": name}).get_json()
    return d["gen"], next(i for i in d["items"] if i["name"] == name)


# ---- 2. 宛先名の確認 ----
@pytest.mark.parametrize("host", ["evil.example", "evil.example:8090", "server-pc.evil.example", "localhost.evil.example",
                                  "127.0.0.1.evil.example", ""])
def test_unknown_host_is_rejected_everywhere(env, host):
    client, _ = env
    for path in ("/", "/api/search", "/api/status", "/api/export.csv", "/static/app.js"):
        r = client.get(path, headers={"Host": host})
        assert r.status_code == 403, path
        assert "メモ" not in r.get_data(as_text=True)
    assert client.post("/api/reindex", headers={"Host": host, **PANEL}).status_code == 403


@pytest.mark.parametrize("host", ["localhost:8090", "127.0.0.1:8090", "[::1]:8090", "192.168.1.5:8090", "server-pc:8090",
                                  "SERVER-PC", "server-pc.:8090", "server-pc.local", "server-pc.corp.example:8090"])
def test_own_names_and_ip_addresses_are_accepted(env, host):
    client, _ = env
    assert client.get("/api/search", headers={"Host": host}).status_code == 200


def test_extra_host_from_config(env, tmp_path):
    client, _ = make(tmp_path, hosts=("files.example",))
    assert client.get("/", headers={"Host": "FILES.example:8090"}).status_code == 200
    assert client.get("/", headers={"Host": "other.example"}).status_code == 403


def test_japanese_pc_name(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module.socket, "gethostname", lambda: "営業PC")
    monkeypatch.setattr(app_module.socket, "getfqdn", lambda: "営業PC")
    client, _ = make(tmp_path)
    host = "営業pc".encode("idna").decode("ascii")  # ブラウザは日本語の名前をこの形で送る
    assert client.get("/", headers={"Host": host}).status_code == 200


def config_file(tmp_path, **extra):
    p = tmp_path / "config.json"
    p.write_text(json.dumps({"shares": [{"name": "技術", "path": "C:\\x"}], **extra}, ensure_ascii=False), encoding="utf-8")
    return p


def test_config_hosts(tmp_path):
    assert load_config(config_file(tmp_path)).hosts == ()
    assert load_config(config_file(tmp_path, hosts=[" files.example "])).hosts == ("files.example",)


@pytest.mark.parametrize("bad", ["files", [""], [1], ["http://files"], ["files:8090"], ["a b"]])
def test_config_hosts_bad(tmp_path, bad):
    with pytest.raises(ConfigError, match="hosts"):
        load_config(config_file(tmp_path, hosts=bad))


# ---- 3. 壊れた名前 ----
def test_broken_name_does_not_stop_rebuild(tmp_path):
    root = tmp_path / "share"
    root.mkdir()
    (root / "正常.txt").write_text("a", encoding="utf-8")
    open(os.path.join(root, BAD_NAME), "w").close()
    os.mkdir(os.path.join(root, "壊れ" + chr(0xDC00)))
    entries, skipped = scan_share(Share("技術", str(root)))
    assert [e.name for e in entries] == ["正常.txt"] and len(skipped) == 2
    db = tmp_path / "index.db"
    _, meta, log = build_index([Share("技術", str(root))], db, [])
    assert meta["skipped_count"] == 2 and len(load_index(db)[0]) == 1
    "\n".join(log).encode("utf-8")  # 記録にも書ける


# ---- 4. 長い検索 ----
def test_long_query_is_limited():
    idx = SearchIndex([Entry("技術", "", "abc.txt", "txt", False, 1, 1.0)])
    seen = []

    class Name(str):
        def __contains__(self, t):
            seen.append(t)
            return True

    idx._names = [Name("abc.txt")]
    idx.search(q="a " * 5000)
    assert len(seen) == 1  # 同じ言葉は1回だけ
    seen.clear()
    idx.search(q=" ".join(f"w{i}" for i in range(5000)))
    assert len(seen) == 20


def test_long_query_shows_warning(env):
    client, _ = env
    w = lambda **q: client.get("/api/search", query_string=q).get_json()["warning"]
    assert "20" in w(q=" ".join(f"w{i}" for i in range(21)))
    assert w(q="x" * 2000) is not None
    assert w(ext="txt " * 2000) is not None
    assert w(q=" ".join(f"w{i}" for i in range(20))) is None
    assert w(q="メ" * 255) is None  # ファイル名の長さの上限までは、そのまま探せる


# ---- 5. 別のサイトからの作り直し ----
def test_reindex_needs_own_screen(env):
    client, _ = env
    before = client.get("/api/search").get_json()["gen"]
    for headers in ({}, {"Origin": "http://evil.example"}):
        assert client.post("/api/reindex", headers=headers).status_code == 403
    client.application.extensions["file_search"]["reindexer"].join(10)
    assert client.get("/api/search").get_json()["gen"] == before
    assert client.post("/api/reindex", headers=PANEL).get_json() == {"started": True}
    client.application.extensions["file_search"]["reindexer"].join(10)


# ---- 6. リンクへの差し替え ----
def junction(link, target):
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)


def test_folder_swapped_with_link_is_not_read(env, tmp_path):
    client, root = env
    gen, item = find(client, "メモ.txt")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "メモ.txt").write_text("共有の外", encoding="utf-8")
    shutil.move(root / "営業", tmp_path / "moved")
    junction(root / "営業", outside)
    for kind in ("text", "file", "check"):
        r = client.get(f"/api/{kind}/{gen}/{item['id']}")
        assert r.status_code == 403, kind
        assert "共有の外" not in r.get_data(as_text=True)


def test_share_root_may_be_a_link(tmp_path, monkeypatch):
    real = tmp_path / "real"
    real.mkdir()
    junction(tmp_path / "share", real)  # 共有の入口そのものがリンクでも使える
    client, _ = make(tmp_path)
    gen, item = find(client, "メモ.txt")
    assert client.get(f"/api/text/{gen}/{item['id']}").get_json()["text"] == "共有の中"


def test_file_link_inside_ok_outside_rejected(env, tmp_path):
    client, root = env
    (tmp_path / "secret.txt").write_text("共有の外", encoding="utf-8")
    try:
        os.symlink(tmp_path / "secret.txt", root / "外.txt")
        os.symlink(root / "営業" / "メモ.txt", root / "中.txt")
    except OSError:
        pytest.skip("シンボリックリンクを作る権限が無い")
    client.post("/api/reindex", headers=PANEL)
    client.application.extensions["file_search"]["reindexer"].join(10)
    gen, item = find(client, "外.txt")
    assert client.get(f"/api/text/{gen}/{item['id']}").status_code == 403
    gen, item = find(client, "中.txt")
    assert client.get(f"/api/text/{gen}/{item['id']}").get_json()["text"] == "共有の中"


# ---- 7. エラー文 ----
def test_status_hides_error_detail(env):
    client, _ = env
    client.application.extensions["file_search"]["reindexer"].last_error = r"PermissionError: 'C:\秘密\index.db'"
    r = client.get("/api/status")
    assert r.get_json()["last_error"] is True and "PermissionError" not in r.get_data(as_text=True)


# ---- 8. 埋め込みと SVG ----
def test_frame_and_svg_headers(env):
    client, _ = env
    for path in ("/", "/api/search", "/static/app.js"):
        h = client.get(path).headers
        assert h["X-Frame-Options"] == "SAMEORIGIN" and "frame-ancestors 'self'" in h["Content-Security-Policy"]
        assert h["X-Content-Type-Options"] == "nosniff"
    gen, item = find(client, "図.svg")
    csp = client.get(f"/api/file/{gen}/{item['id']}").headers["Content-Security-Policy"]
    for part in ("default-src 'none'", "script-src 'none'", "sandbox", "frame-ancestors 'self'"):
        assert part in csp
    gen, item = find(client, "図.png")
    assert "sandbox" not in client.get(f"/api/file/{gen}/{item['id']}").headers["Content-Security-Policy"]
