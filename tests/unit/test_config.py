"""用户设置与配对凭据持久化的单元测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from castbridge.core.config import ConfigStore, Pairing, Settings, default_root


def test_defaults_when_missing(tmp_path: Path) -> None:
    """配置文件不存在时返回默认设置。"""
    store = ConfigStore(tmp_path)
    settings = store.load()
    assert settings.resolution == "1080p"
    assert settings.fps == 60


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    """保存后能读回同样的设置。"""
    store = ConfigStore(tmp_path)
    settings = Settings(device_name="客厅", fps=30)
    store.save(settings)
    assert store.load().device_name == "客厅"
    assert store.load().fps == 30


def test_pairing_persisted_and_removed(tmp_path: Path) -> None:
    """配对凭据可以写入、读回并删除。"""
    store = ConfigStore(tmp_path)
    pairing = Pairing(
        device_id="AA:BB:CC:DD:EE:FF",
        name="客厅电视",
        address="192.168.1.50",
        credentials={"payload": "opaque"},
    )
    store.save_pairing(pairing)
    loaded = store.load_pairings()
    assert loaded["AA:BB:CC:DD:EE:FF"].name == "客厅电视"
    store.remove_pairing("AA:BB:CC:DD:EE:FF")
    assert store.load_pairings() == {}


def test_settings_file_is_json(tmp_path: Path) -> None:
    """settings.json 必须是可解析的 JSON。"""
    store = ConfigStore(tmp_path)
    store.save(Settings())
    data = json.loads(store.settings_path.read_text(encoding="utf-8"))
    assert data["fps"] == 60


def test_pairing_credentials_roundtrip(tmp_path: Path) -> None:
    """凭据内容与地址必须能原样读回。"""
    store = ConfigStore(tmp_path)
    store.save_pairing(
        Pairing(
            device_id="AA:BB:CC:DD:EE:FF",
            name="客厅电视",
            address="192.168.1.50",
            credentials={"payload": "opaque"},
        )
    )
    loaded = store.load_pairings()["AA:BB:CC:DD:EE:FF"]
    assert loaded.credentials == {"payload": "opaque"}
    assert loaded.address == "192.168.1.50"


def test_saving_second_pairing_keeps_first(tmp_path: Path) -> None:
    """新增第二条配对不能覆盖掉第一条。"""
    store = ConfigStore(tmp_path)
    store.save_pairing(Pairing(device_id="A", name="一号", address="10.0.0.1"))
    store.save_pairing(Pairing(device_id="B", name="二号", address="10.0.0.2"))
    assert set(store.load_pairings()) == {"A", "B"}


def test_remove_unknown_pairing_is_noop(tmp_path: Path) -> None:
    """删除不存在的设备不应影响已有配对。"""
    store = ConfigStore(tmp_path)
    store.save_pairing(Pairing(device_id="A", name="一号", address="10.0.0.1"))
    store.remove_pairing("不存在")
    assert set(store.load_pairings()) == {"A"}


def test_structurally_invalid_json_falls_back(tmp_path: Path) -> None:
    """JSON 语法合法但结构不是对象时，也必须回退而不是抛异常。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.settings_path.write_text("[]", encoding="utf-8")
    store.pairings_path.write_text('"不是对象"', encoding="utf-8")
    assert store.load() == Settings()
    assert store.load_pairings() == {}


def test_corrupt_files_fall_back(tmp_path: Path) -> None:
    """文件内容损坏时回退到默认值而不是抛异常。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.settings_path.write_text("{不是合法 JSON", encoding="utf-8")
    store.pairings_path.write_text("{不是合法 JSON", encoding="utf-8")
    assert store.load() == Settings()
    assert store.load_pairings() == {}


def test_pairing_entry_not_object_is_skipped(tmp_path: Path) -> None:
    """配对文件中非对象的条目应被跳过，其余照常读出。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.pairings_path.write_text(
        json.dumps({"A": {"name": "一号", "address": "10.0.0.1"}, "B": "坏数据"}),
        encoding="utf-8",
    )
    loaded = store.load_pairings()
    assert set(loaded) == {"A"}
    assert loaded["A"].name == "一号"


def test_save_pairing_refuses_to_overwrite_corrupt_file(tmp_path: Path) -> None:
    """配对文件损坏时写入必须报错，不能把其它设备的凭据清空。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    original = "{不是合法 JSON"
    store.pairings_path.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError):
        store.save_pairing(Pairing(device_id="A", name="一号", address="10.0.0.1"))
    assert store.pairings_path.read_text(encoding="utf-8") == original


def test_default_root_uses_appdata() -> None:
    """默认根目录是 %APPDATA%/CastBridge。"""
    expected = Path(os.environ.get("APPDATA") or str(Path.home())) / "CastBridge"
    assert default_root() == expected


def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    """未知的配置键应被忽略，不能让加载失败。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.settings_path.write_text(
        json.dumps({"fps": 30, "未来字段": "x"}), encoding="utf-8"
    )
    assert store.load().fps == 30
