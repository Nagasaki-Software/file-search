"""file-search の Web サーバ。"""
import csv
import io
import ipaddress
import os
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote, urlsplit

from flask import Flask, Response, jsonify, request, send_file
from markupsafe import escape

from config import ConfigError, load_config
from filetypes import TYPE_LABELS, TYPE_ORDER, file_type, icon_of, mime_of, preview_kind
from indexer import leaves_share, long_path, make_excludes, unc_join
from reindex import Reindexer
from search import MAX_QUERY, MAX_TERMS, SearchIndex, date_range, split_terms
from store import open_index
from textpreview import TEXT_LIMIT, decode_text
from title import read_title

APP_VERSION = "0.2.1"
APP_DIR = Path(__file__).resolve().parent
EXPORT_LIMIT = 100000  # CSV に書き出す最大件数

MSG_STALE = "一覧が更新されました。もう一度検索してください。"
MSG_NOT_FOUND = "ファイルが見つかりません（一覧の作成後に移動・削除された可能性があります）。"
MSG_CANNOT_OPEN = "ファイルを開けませんでした。"
MSG_NO_PREVIEW = "この種類はプレビューできません。"
MSG_BAD_DATE = "日付の指定が正しくないため、更新日の絞り込みを外しました"
MSG_NO_FOLDER = "このフォルダは一覧にありません（移動・削除された可能性があります）"
MSG_REINDEX_LOCAL_ONLY = (
    "一覧の作り直しは、サーバPCで開いた画面（アドレスが localhost のもの）からだけ行えます。"
    "一覧は毎晩決まった時刻に自動で作り直します。"
)
MSG_LONG_QUERY = f"検索の言葉が多すぎるため、一部だけで探しました（{MAX_TERMS}語・{MAX_QUERY}文字まで）"
MSG_NOT_OWN_SCREEN = "この画面からは始められません。画面を再読み込みしてから、もう一度押してください。"
MSG_BAD_HOST = (
    "このアドレスでは開けません。http://サーバPCの名前:ポート番号 か、IPアドレスで開いてください。\n"
    "ほかの名前で開きたいときは、サーバPCの config.json の hosts にその名前を書いて、アプリを起動し直してください。"
)
SVG_CSP = "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; sandbox; "
FRAME_CSP = "frame-ancestors 'self'"  # ほかのサイトの画面に埋め込ませない
LOCAL_ADDRS = {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
SERVER_THREADS = 16  # 動画を見ている人がいても検索が待たされにくいよう、少し多めにする


def _error(message, status):
    return jsonify({"error": message}), status


def _is_local():
    return request.remote_addr in LOCAL_ADDRS


def _host_key(name):
    """名前を比べる形にする。日本語の名前は、ブラウザが送る形（xn--…）にそろえる。"""
    name = name.strip().rstrip(".").lower()
    try:
        return name.encode("idna").decode("ascii")
    except UnicodeError:
        return name


def _own_hosts(extra):
    pc = socket.gethostname()
    names = {"localhost", pc, pc + ".local", socket.getfqdn(), os.environ.get("COMPUTERNAME", ""), *extra}
    return {_host_key(n) for n in names} - {""}


def _host_allowed(header, own_hosts):
    """悪意のあるサイトが、自分の名前の行き先をこのPCに変えて中身を読むのを防ぐ。IPアドレスではこの手口は使えない。"""
    try:
        host = urlsplit("//" + header).hostname or ""
    except ValueError:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return _host_key(host) in own_hosts


def _cell(value):
    """Excel が数式として動かさないよう、= + - @ タブ 改行 で始まる文字には ' を付ける。"""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _fmt_time(mtime):
    """更新日時を CSV 用の文字にする。Windows で扱えない日時（1970年より前など）は空欄。"""
    try:
        return datetime.fromtimestamp(mtime).strftime("%Y/%m/%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return ""


def _should_build_now(db_path):
    """一覧も予備も無いときだけ、起動してすぐ作る。予備で表示できるなら、夜の自動の作り直しを待つ。"""
    return not db_path.exists() and not db_path.with_name(db_path.name + ".bak").exists()


def create_app(base_dir, config=None, start_background=True):
    base_dir = Path(base_dir)
    config = config or load_config(base_dir / "config.json")
    share_paths = {s.name: s.path for s in config.shares}
    db_path = base_dir / "data" / "index.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    entries, meta, notice = open_index(db_path)
    entries = [e for e in entries if e.share in share_paths]  # config から外した共有は出さない
    # 世代は起動ごとに違う値から始める（再起動後に古い画面の行を取り違えないため）
    state = {"snap": (int(time.time() * 1000), SearchIndex(entries)), "meta": meta, "notice": notice}
    swap_lock = threading.Lock()

    def on_done(new_entries, new_meta):
        new_index = SearchIndex(new_entries)
        with swap_lock:
            state["snap"] = (state["snap"][0] + 1, new_index)
            state["meta"] = new_meta
            state["notice"] = None

    reindexer = Reindexer(
        list(config.shares), config.reindex_time, db_path, base_dir / "logs",
        on_done, lambda: state["snap"][1].entries,
        make_excludes(config.exclude),
        lambda: state["meta"].get("built_at"),
    )

    if notice:
        reindexer._write_log([f"[一覧の破損] {notice}"])

    app = Flask(__name__, root_path=str(APP_DIR))
    app.extensions["file_search"] = {"reindexer": reindexer, "state": state}
    own_hosts = _own_hosts(config.hosts)

    @app.before_request
    def check_host():
        if not _host_allowed(request.environ.get("HTTP_HOST", ""), own_hosts):
            return Response(MSG_BAD_HOST, 403, content_type="text/plain; charset=utf-8")

    @app.after_request
    def add_headers(resp):
        resp.headers.setdefault("Content-Security-Policy", FRAME_CSP)
        resp.headers["X-Frame-Options"] = "SAMEORIGIN"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        return resp

    def item_json(index, i):
        e = index.entries[i]
        root = share_paths[e.share]
        return {
            "id": i,
            "name": e.name,
            "folder": unc_join(root, e.rel_dir),
            "path": unc_join(root, e.rel_dir, e.name),
            "rel_dir": e.rel_dir,
            "share": e.share,
            "is_dir": e.is_dir,
            "size": None if e.is_dir else e.size,
            "mtime": e.mtime,
            "icon": icon_of(e.ext, e.is_dir),
            "preview": preview_kind(e.ext, e.is_dir),
            "same_count": index.same_counts[i],
        }

    def parse_search(a, index):
        """URL の引数を SearchIndex.search の引数にする。正しくない条件は外して知らせの文を返す。"""
        warning = None
        q, exts = a.get("q", ""), a.get("ext", "")
        if split_terms(q)[1] or len(exts) > MAX_QUERY:
            warning = MSG_LONG_QUERY
        share = a.get("share", "")
        if share not in share_paths:
            share = ""  # 設定に無い共有名は「すべて」
        date_min, date_max, ok = date_range(a.get("date", ""), a.get("from", ""), a.get("to", ""))
        if not ok:
            warning = MSG_BAD_DATE
        folder = None
        fshare = a.get("fshare", "")
        if fshare in share_paths:
            fdir = a.get("fdir", "").strip("\\")
            folder = (fshare, fdir)
            if not index.has_folder(fshare, fdir):
                warning = MSG_NO_FOLDER
        kwargs = dict(
            q=q, exts=exts, ftype=a.get("type", ""), share=share,
            sort=a.get("sort", "name"), desc=a.get("order") == "desc",
            date_min=date_min, date_max=date_max, folder=folder, sub=a.get("sub") == "1",
            same=a.get("same", ""), dup=a.get("dup") == "1",
        )
        return kwargs, warning

    def lookup(gen, i):
        """(entry, パス) か、エラーの応答を返す。"""
        cur_gen, index = state["snap"]
        if gen != cur_gen:
            return None, _error(MSG_STALE, 409)
        if not 0 <= i < len(index.entries):
            return None, _error(MSG_NOT_FOUND, 404)
        e = index.entries[i]
        root = share_paths[e.share]
        if leaves_share(root, e.rel_dir, e.name):
            return None, _error(MSG_CANNOT_OPEN, 403)
        return (e, unc_join(root, e.rel_dir, e.name)), None

    @app.get("/")
    def page():
        html = (APP_DIR / "static" / "index.html").read_text(encoding="utf-8")
        title = str(escape(read_title(base_dir / "title.txt")))
        return html.replace("{{TITLE}}", title), 200, {
            "Content-Type": "text/html; charset=utf-8",
            "Cache-Control": "no-store",
        }

    @app.get("/api/health")
    def health():
        return {"app": "file-search"}

    @app.get("/api/search")
    def api_search():
        gen, index = state["snap"]
        kwargs, warning = parse_search(request.args, index)
        total, hits = index.search(**kwargs)
        return {"gen": gen, "total": total, "items": [item_json(index, i) for i in hits], "warning": warning}

    @app.get("/api/export.csv")
    def api_export():
        _, index = state["snap"]  # 書き出しを始めた時点の一覧で最後まで書く
        kwargs, _ = parse_search(request.args, index)
        _, hits = index.search(**kwargs, limit=EXPORT_LIMIT)

        def rows():
            # 全件を一度にメモリへ作らず、1行ずつ送る
            buf = io.StringIO()
            w = csv.writer(buf)

            def line(values):
                buf.seek(0)
                buf.truncate()
                w.writerow(values)
                return buf.getvalue().encode("utf-8")

            yield b"\xef\xbb\xbf" + line(["名前", "フォルダのパス", "フルパス", "共有", "種類", "更新日時", "サイズ（バイト）"])
            for i in hits:
                e = index.entries[i]
                root = share_paths[e.share]
                yield line([_cell(v) for v in (
                    e.name, unc_join(root, e.rel_dir), unc_join(root, e.rel_dir, e.name), e.share,
                    TYPE_LABELS.get(file_type(e.ext, e.is_dir), "その他"),
                    _fmt_time(e.mtime), "" if e.is_dir else e.size,
                )])

        name = f"検索結果_{datetime.now():%Y%m%d_%H%M}.csv"
        return Response(rows(), headers={
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": f"attachment; filename=\"search.csv\"; filename*=UTF-8''{quote(name)}",
            "Cache-Control": "no-store",
        })

    @app.get("/api/check/<int:gen>/<int:i>")
    def api_check(gen, i):
        """プレビューの前の確かめ。ファイルを開かず（ほかの人の削除・改名を邪魔しない）、大きさだけ返す。"""
        found, err = lookup(gen, i)
        if err:
            return err
        e, path = found
        if preview_kind(e.ext, e.is_dir) is None:
            return _error(MSG_NO_PREVIEW, 415)
        try:
            st = os.stat(long_path(path))
        except FileNotFoundError:
            return _error(MSG_NOT_FOUND, 404)
        except OSError:
            return _error(MSG_CANNOT_OPEN, 403)
        return {"size": st.st_size}

    @app.get("/api/file/<int:gen>/<int:i>")
    def api_file(gen, i):
        found, err = lookup(gen, i)
        if err:
            return err
        e, path = found
        if preview_kind(e.ext, e.is_dir) is None:
            return _error(MSG_NO_PREVIEW, 415)
        try:
            resp = send_file(long_path(path), mimetype=mime_of(e.ext), conditional=True)
        except FileNotFoundError:
            return _error(MSG_NOT_FOUND, 404)
        except OSError:
            return _error(MSG_CANNOT_OPEN, 403)
        if e.ext == "svg":  # SVG の中のスクリプトを動かさず、外部とも通信させない
            resp.headers["Content-Security-Policy"] = SVG_CSP + FRAME_CSP
        return resp

    @app.get("/api/text/<int:gen>/<int:i>")
    def api_text(gen, i):
        found, err = lookup(gen, i)
        if err:
            return err
        e, path = found
        if preview_kind(e.ext, e.is_dir) != "text":
            return _error(MSG_NO_PREVIEW, 415)
        try:
            with open(long_path(path), "rb") as f:
                data = f.read(TEXT_LIMIT + 1)
        except FileNotFoundError:
            return _error(MSG_NOT_FOUND, 404)
        except OSError:
            return _error(MSG_CANNOT_OPEN, 403)
        text = decode_text(data[:TEXT_LIMIT])
        if request.args.get("plain"):  # 新しいタブ用：文字コードを直した本文をそのまま返す
            return text, 200, {"Content-Type": "text/plain; charset=utf-8"}
        return {"text": text, "truncated": len(data) > TEXT_LIMIT}

    @app.get("/api/status")
    def api_status():
        _, index = state["snap"]
        m = state["meta"]
        return {
            "built_at": m.get("built_at"),
            "count": len(index.entries),
            "failed_shares": m.get("failed_shares", []),
            "skipped_count": m.get("skipped_count", 0),
            "running": reindexer.running,
            "progress": reindexer.progress,
            "last_error": bool(reindexer.last_error),  # くわしい内容は logs にだけ残す
            "notice": state["notice"],
            "shares": [s.name for s in config.shares],
            "types": [{"key": k, "label": TYPE_LABELS[k]} for k in TYPE_ORDER],
            "can_reindex": _is_local(),
            "reindex_time": config.reindex_time,
        }

    @app.post("/api/reindex")
    def api_reindex():
        if not _is_local():  # 昼間にほかのPCから押されて、ファイルサーバ全体を読みに行かないように
            return _error(MSG_REINDEX_LOCAL_ONLY, 403)
        if request.headers.get("X-File-Search") != "1":  # ほかのサイトのページは、この印を付けて送れない
            return _error(MSG_NOT_OWN_SCREEN, 403)
        return {"started": reindexer.start()}

    if start_background:
        reindexer.start_scheduler()
        if _should_build_now(db_path):
            reindexer.start()  # 初回（一覧も予備も無い）だけすぐ作る

    return app


def main():
    try:
        config = load_config(APP_DIR / "config.json")
    except ConfigError as e:
        print(f"[設定のエラー] {e}")
        sys.exit(1)
    from waitress import serve

    app = create_app(APP_DIR, config)
    (APP_DIR / "server_port.txt").write_text(str(config.port), encoding="ascii")
    print(f"ファイル検索 {APP_VERSION} を起動しました。ほかのPCからは http://{socket.gethostname()}:{config.port} を開いてください。")
    serve(app, host="0.0.0.0", port=config.port, threads=SERVER_THREADS)


if __name__ == "__main__":
    main()
