"""config.json の読み込み。書き間違いは日本語の ConfigError にする。"""
import json
import re
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Share:
    name: str
    path: str


@dataclass(frozen=True)
class Config:
    shares: tuple
    port: int
    reindex_time: str
    exclude: tuple = ()
    hosts: tuple = ()


_TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_HOST_RE = re.compile(r"^[^\s:/\\]+$")


def load_config(path):
    path = Path(path)
    if not path.exists():
        raise ConfigError(
            f"{path.name} が見つかりません。config.sample.json をコピーして {path.name} を作ってください。"
        )
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as e:
        raise ConfigError(
            f"{path.name} の {e.lineno} 行目 {e.colno} 文字目あたりの書き方が正しくありません（{e.msg}）。"
        ) from e
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} の書き方が正しくありません。config.sample.json と同じ形にしてください。")

    raw = data.get("shares")
    if not isinstance(raw, list) or not raw:
        raise ConfigError("shares に共有フォルダを1つ以上書いてください。")
    shares = []
    seen = set()
    for i, s in enumerate(raw, 1):
        name = str(s.get("name", "")).strip() if isinstance(s, dict) else ""
        share_path = str(s.get("path", "")).strip() if isinstance(s, dict) else ""
        if not name or not share_path:
            raise ConfigError(f"shares の {i} 番目に name と path を書いてください。")
        if name in seen:
            raise ConfigError(f"shares の name「{name}」が重複しています。別の名前にしてください。")
        seen.add(name)
        shares.append(Share(name, share_path.rstrip("\\/")))

    port = data.get("port", 8090)
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ConfigError("port は 1〜65535 の数字で書いてください（例: 8090）。")

    t = data.get("reindex_time", "02:00")
    if not isinstance(t, str) or not _TIME_RE.match(t):
        raise ConfigError('reindex_time は "02:00" のように 24時間表記の 時:分 で書いてください。')

    ex = data.get("exclude", [])
    if not isinstance(ex, list) or not all(isinstance(x, str) and x.strip() for x in ex):
        raise ConfigError('exclude は ["古い資料", "退避"] のように、除外するフォルダ名の一覧で書いてください。')

    hosts = data.get("hosts", [])
    if not isinstance(hosts, list) or not all(isinstance(x, str) and _HOST_RE.match(x.strip()) for x in hosts):
        raise ConfigError('hosts は ["files.example.local"] のように、名前だけの一覧で書いてください（http:// やポート番号は書きません）。')

    return Config(tuple(shares), port, t, tuple(x.strip() for x in ex), tuple(x.strip() for x in hosts))
