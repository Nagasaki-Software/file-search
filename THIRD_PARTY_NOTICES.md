# 使っている他の人の部品

このリポジトリには、他の人が作ったファイルは入っていません。
次の部品は、`初回セットアップ.bat` を実行したときに、インターネットから入ります（`requirements.txt`）。
それぞれの部品は、それぞれのライセンスに従います。

## アプリを動かすのに使うもの

| 部品 | 役割 | ライセンス | 入手先 |
|---|---|---|---|
| Flask | Web アプリの土台 | BSD-3-Clause | https://github.com/pallets/flask |
| waitress | Web サーバ | ZPL 2.1 | https://github.com/Pylons/waitress |

Flask といっしょに、Werkzeug・MarkupSafe・click（BSD-3-Clause）、Jinja2・itsdangerous・colorama（BSD）、blinker（MIT）が入ります。

## テストにだけ使うもの

| 部品 | ライセンス | 入手先 |
|---|---|---|
| pytest | MIT | https://github.com/pytest-dev/pytest |

pytest といっしょに、iniconfig・pluggy（MIT）、packaging（Apache-2.0 または BSD-2-Clause）、Pygments（BSD-2-Clause）が入ります。
