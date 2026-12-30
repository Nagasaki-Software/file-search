"""一時フォルダの写しで app.py を起動し、主な操作と守りを確かめる。成功は 0、失敗は 1。

使い方（アプリのフォルダで）: python .claude/skills/verify/smoke.py [確かめるアプリのフォルダ]
"""
import http.client
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote

APP = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[3]).resolve()
REAL = ["config.json", "title.txt", "server_port.txt", "data", "logs"]  # 本番のもの。写さない・変えない
failures = []


def check(label, ok, detail=""):
    print(("OK  " if ok else "NG  ") + label + ("" if ok else f"  → {detail}"))
    if not ok:
        failures.append(label)


def snapshot():
    out = {}
    for name in REAL:
        p = APP / name
        for f in ([p] if p.is_file() else sorted(p.rglob("*")) if p.is_dir() else []):
            st = f.stat()
            out[str(f)] = (st.st_size, st.st_mtime_ns)
    return out


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def request(port, method, path, host=None, headers=None, to="127.0.0.1"):
    c = http.client.HTTPConnection(to, port, timeout=15)
    try:
        c.request(method, path, headers={"Host": host or f"localhost:{port}", **(headers or {})})
        r = c.getresponse()
        return r.status, r.read(), r.headers
    finally:
        c.close()


def wait_for(fn, seconds=30):
    end = time.time() + seconds
    while time.time() < end:
        try:
            if fn():
                return True
        except OSError:
            pass
        time.sleep(0.2)
    return False


def run(tmp):
    app, root, outside = tmp / "app", tmp / "share", tmp / "outside"
    app.mkdir()
    for f in APP.glob("*.py"):
        shutil.copy2(f, app)
    shutil.copytree(APP / "static", app / "static")
    (root / "sub").mkdir(parents=True)
    outside.mkdir()
    (root / "sub" / "memo.txt").write_text("inside", encoding="utf-8")
    (root / "=1.txt").write_text("x", encoding="utf-8")
    (outside / "memo.txt").write_text("OUTSIDE", encoding="utf-8")
    open(os.path.join(root, "bad" + chr(0xD800) + ".txt"), "w").close()
    port = free_port()
    (app / "config.json").write_text(
        json.dumps({"shares": [{"name": "見本", "path": str(root)}], "port": port}, ensure_ascii=False), encoding="utf-8")

    log = open(tmp / "server.txt", "wb")
    proc = subprocess.Popen([sys.executable, "app.py"], cwd=app, stdout=log, stderr=subprocess.STDOUT)
    try:
        get = lambda path, **k: request(port, "GET", path, **k)
        js = lambda path, **k: json.loads(get(path, **k)[1])
        if not wait_for(lambda: js("/api/status")["count"] and not js("/api/status")["running"]):
            log.flush()
            check("起動して一覧ができる", False, (tmp / "server.txt").read_bytes().decode("utf-8", "replace")[-500:])
            return
        check("起動して一覧ができる（壊れた名前があっても）", js("/api/status")["count"] == 3, js("/api/status"))
        d = js("/api/search?q=memo")
        check("名前で探せる", d["total"] == 1, d)
        ids = f"{d['gen']}/{d['items'][0]['id']}"
        check("本文が読める", js(f"/api/text/{ids}")["text"] == "inside")
        check("CSV の数式よけ", b"'=1.txt" in get("/api/export.csv")[1])
        check("画面が出る", get("/")[0] == 200 and get("/static/app.js")[0] == 200)

        pc = socket.gethostname()
        check("PCの名前で開ける", get("/", host=f"{pc}:{port}")[0] == 200)
        check("知らない宛先名は断る", get("/api/search", host="evil.example")[0] == 403)
        lan = next((a[4][0] for a in socket.getaddrinfo(pc, None, socket.AF_INET) if not a[4][0].startswith("127.")), None)
        mark = {"X-File-Search": "1"}
        if lan:
            check("IPアドレスで開ける", get("/api/search", host=f"{lan}:{port}", to=lan)[0] == 200)
            check("IPアドレスからの作り直しは断る", request(port, "POST", "/api/reindex", f"{lan}:{port}", mark, lan)[0] == 403)
        else:
            print("--  IPアドレスでの確認は飛ばした（LAN につながっていない）")

        check("印の無い作り直しは断る", request(port, "POST", "/api/reindex")[0] == 403)
        check("長すぎる検索は知らせを出す", js("/api/search?q=" + "+".join(f"w{i}" for i in range(500)))["warning"])
        check("おかしな引数で落ちない", get("/api/search?date=range&from=x&sort=zz&share=" + quote("無い"))[0] == 200)
        check("範囲の外の番号は 404", get(f"/api/file/{d['gen']}/99999")[0] == 404)

        os.rename(root / "sub", root / "sub_old")
        subprocess.run(["cmd", "/c", "mklink", "/J", str(root / "sub"), str(outside)], check=True, capture_output=True)
        s, body, _ = get(f"/api/text/{ids}")
        check("リンクへの差し替えで共有の外を読ませない", s == 403 and b"OUTSIDE" not in body, (s, body))
        os.rmdir(root / "sub")  # リンクだけを外す（中身は消えない）
        os.rename(root / "sub_old", root / "sub")

        s, body, _ = request(port, "POST", "/api/reindex", headers=mark)
        check("自分の画面からの作り直し", s == 200 and json.loads(body)["started"], body)
        check("作り直しが終わる", wait_for(lambda: js("/api/search?q=memo")["gen"] > d["gen"]))
    finally:
        proc.terminate()
        proc.wait(10)
        log.close()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    before = snapshot()
    with tempfile.TemporaryDirectory(prefix="file-search-verify-") as t:
        run(Path(t))
    check("本番の設定・一覧が変わっていない", snapshot() == before)
    print(f"\n{'不合格: ' + str(len(failures)) + '件' if failures else 'すべて合格'}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
