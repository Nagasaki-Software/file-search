---
name: verify
description: file-search の動作確認。app.py・config.py・indexer.py・search.py・store.py・reindex.py・migrate.py などの .py、static/ の画面、.bat、config の項目を変えたら、完了報告やコミットの前に使う。文書だけの変更では不要。
---

# file-search の動作確認

## 守ること

- 本番の `config.json`・`title.txt`・`data`・`logs` に触れない。`smoke.py` は一時フォルダに写しと架空の共有を作り、空いているポートで動かす。
- 本物のファイルサーバを読みに行かない。利用者が起動しているアプリは止めない。
- 新しい部品を入れない（標準ライブラリと、アプリの `.venv` だけで動く）。

## 自動の確認

アプリのフォルダで、`.venv` の Python を使う（worktree では、本体フォルダの `.venv`）。

1. `python -m pytest -q`
2. `python .claude/skills/verify/smoke.py`（終了コード 0 で合格）

`smoke.py` は `app.py` を実際に起動し、検索・本文・CSV・作り直しに加えて、PC名とIPアドレスで開けること、知らない宛先名・印の無い作り直し・リンクへの差し替え・長すぎる検索を断ることを確かめる。

## 変えた場所ごとの確認

| 変えたもの | 追加で見ること |
|---|---|
| `static/`・画面に返す項目 | ブラウザで、検索→行を選ぶ→画像・PDF・テキスト・SVG のプレビュー→CSV→作り直し（確認で「OK」）。ライトとダークの両方。コンソールにエラーが無いこと |
| 応答のヘッダー（CSP など） | PDF が右側に出ること。SVG が右側と新しいタブの両方で見えること |
| `config.py` | 古い `config.json`（新しい項目が無いもの）でも起動すること |
| `migrate.py`・`.bat` | `.bat` が cp932・CRLF のままか。架空の古いフォルダから写せるか |
| 画面の文言・設定項目 | README と `docs/manual/取扱説明書.md` を直し、`make_pdf.py` で PDF を作り直したか |

## 報告

合格件数と `smoke.py` の結果、目で見たもの、確かめていないものを分けて書く。
ほかのPCからの接続（ファイアウォール）と、本物のファイルサーバでの切断は、ここでは確かめられない。
