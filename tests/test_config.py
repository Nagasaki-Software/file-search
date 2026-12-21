import json

import pytest

from config import ConfigError, load_config


def write(tmp_path, data):
    p = tmp_path / "config.json"
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    p.write_text(text, encoding="utf-8")
    return p


def valid():
    return {
        "shares": [{"name": "技術", "path": "\\\\fs\\技術\\"}],
        "port": 8090,
        "reindex_time": "02:00",
    }


def test_load_valid(tmp_path):
    c = load_config(write(tmp_path, valid()))
    assert c.shares[0].name == "技術"
    assert c.shares[0].path == "\\\\fs\\技術"  # 末尾の区切りは取る
    assert c.port == 8090
    assert c.reindex_time == "02:00"


def test_load_with_bom(tmp_path):
    p = tmp_path / "config.json"
    p.write_text(json.dumps(valid(), ensure_ascii=False), encoding="utf-8-sig")
    assert load_config(p).shares[0].name == "技術"


def test_missing_file(tmp_path):
    with pytest.raises(ConfigError, match="見つかりません"):
        load_config(tmp_path / "config.json")


def test_broken_json(tmp_path):
    with pytest.raises(ConfigError, match="書き方"):
        load_config(write(tmp_path, '{"shares": ['))


def test_empty_shares(tmp_path):
    d = valid()
    d["shares"] = []
    with pytest.raises(ConfigError, match="1つ以上"):
        load_config(write(tmp_path, d))


def test_share_without_path(tmp_path):
    d = valid()
    d["shares"] = [{"name": "技術"}]
    with pytest.raises(ConfigError, match="1 番目"):
        load_config(write(tmp_path, d))


def test_duplicate_name(tmp_path):
    d = valid()
    d["shares"].append({"name": "技術", "path": "\\\\fs\\別"})
    with pytest.raises(ConfigError, match="重複"):
        load_config(write(tmp_path, d))


def test_bad_port(tmp_path):
    d = valid()
    d["port"] = "8090"
    with pytest.raises(ConfigError, match="port"):
        load_config(write(tmp_path, d))


@pytest.mark.parametrize("t", ["2:00", "24:00", "02:60", 200])
def test_bad_time(tmp_path, t):
    d = valid()
    d["reindex_time"] = t
    with pytest.raises(ConfigError, match="reindex_time"):
        load_config(write(tmp_path, d))


def test_exclude_default_empty(tmp_path):
    assert load_config(write(tmp_path, valid())).exclude == ()


def test_exclude_list(tmp_path):
    d = valid()
    d["exclude"] = ["古い資料", " 退避 "]
    assert load_config(write(tmp_path, d)).exclude == ("古い資料", "退避")


@pytest.mark.parametrize("bad", ["古い資料", [""], [1], {"a": 1}])
def test_exclude_bad(tmp_path, bad):
    d = valid()
    d["exclude"] = bad
    with pytest.raises(ConfigError, match="exclude"):
        load_config(write(tmp_path, d))
