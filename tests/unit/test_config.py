"""用户设置与配对凭据持久化的单元测试。"""

from __future__ import annotations

import json
from pathlib import Path

from castbridge.core.config import ConfigStore, Pairing, Settings


def test_defaults_when_missing(tmp_path: Path) -> None:
    """配置文件不存在时应返回默认设置。"""
    store = ConfigStore(tmp_path)
    settings = store.load()
    assert settings.resolution == "1080p"
    assert settings.fps == 60


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    """保存后重新读取应还原同一份设置。"""
    store = ConfigStore(tmp_path)
    settings = Settings(device_name="客厅", fps=30)
    store.save(settings)
    assert store.load().device_name == "客厅"
    assert store.load().fps == 30


def test_pairing_persisted_and_removed(tmp_path: Path) -> None:
    """配对凭据应可写入、读回并删除。"""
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
    """设置文件应为 UTF-8 编码的 JSON 文本。"""
    store = ConfigStore(tmp_path)
    store.save(Settings())
    data = json.loads(store.settings_path.read_text(encoding="utf-8"))
    assert data["fps"] == 60
