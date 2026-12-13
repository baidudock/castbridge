"""mDNS 发现 AirPlay 接收端的单元测试。"""

from __future__ import annotations

import pytest
import zeroconf

from castbridge.core.discovery import (
    FEATURE_NEEDS_FAIRPLAY,
    FEATURE_VIDEO_MIRROR,
    discover,
    parse_txt_record,
)


def test_parse_txt_record_reads_known_keys() -> None:
    """TXT 记录里的已知键应被正确解析。"""
    receiver = parse_txt_record(
        "客厅电视",
        "192.168.1.50",
        7000,
        {
            "deviceid": "AA:BB:CC:DD:EE:FF",
            "model": "TCL55C6M",
            "features": "0x5A7FFFF7",
            "srcvers": "770.8.1",
            "vv": "1",
            "pk": "abc",
        },
    )
    assert receiver.device_id == "AA:BB:CC:DD:EE:FF"
    assert receiver.model == "TCL55C6M"
    assert receiver.src_vers == "770.8.1"


def test_supports_mirroring_when_bit0_set() -> None:
    """features 的 bit 0 置位表示支持视频镜像。"""
    receiver = parse_txt_record(
        "tv", "1.2.3.4", 7000, {"features": hex(FEATURE_VIDEO_MIRROR)}
    )
    assert receiver.supports_mirroring is True
    assert receiver.needs_fairplay is False


def test_needs_fairplay_when_bit14_set() -> None:
    """features 的 bit 14 置位表示需要 FairPlay 握手。"""
    receiver = parse_txt_record(
        "atv", "1.2.3.4", 7000, {"features": hex(FEATURE_NEEDS_FAIRPLAY)}
    )
    assert receiver.needs_fairplay is True


def test_missing_features_defaults_to_zero() -> None:
    """缺少 features 等键时全部退回到默认值。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {})
    assert receiver.features == 0
    assert receiver.supports_mirroring is False
    assert receiver.device_id == ""


def test_features_accepts_decimal_and_hex() -> None:
    """features 支持十进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "1"})
    assert receiver.features == 1


def test_features_accepts_hex_prefix() -> None:
    """features 支持 0x 前缀的十六进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "0x5A7FFFF7"})
    assert receiver.features == 0x5A7FFFF7


def test_features_accepts_bare_hex() -> None:
    """features 支持不带 0x 前缀的十六进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "5A7FFFF7"})
    assert receiver.features == 0x5A7FFFF7


def test_features_invalid_defaults_to_zero() -> None:
    """features 完全无法解析时按 0 处理。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "not-a-number"})
    assert receiver.features == 0


class _FakeServiceInfo:
    """模拟 zeroconf 的 ServiceInfo。"""

    port = 7000
    properties = {
        b"deviceid": b"AA:BB:CC:DD:EE:FF",
        b"model": b"TCL55C6M",
        b"features": b"0x5A7FFFF7",
        b"flag": None,  # RFC 6763 的布尔属性：只有键没有等号
    }

    def parsed_addresses(self) -> list[str]:
        """返回示例地址。"""
        return ["192.168.1.50"]


class _FakeZeroconf:
    """模拟 zeroconf.Zeroconf，完全不做网络操作。"""

    def __init__(self, *args: object, **kwargs: object) -> None:
        """接受并忽略 zeroconf 的构造参数。"""

    def get_service_info(
        self, type_: str, name: str, timeout: int | None = None
    ) -> _FakeServiceInfo:
        """返回一条固定的假服务信息。"""
        return _FakeServiceInfo()

    def close(self) -> None:
        """模拟关闭 zeroconf 实例。"""


class _FakeBrowser:
    """模拟 zeroconf.ServiceBrowser，按真实 API 的约束做校验。"""

    def __init__(
        self,
        zc: object,
        type_: str,
        handler: object | None = None,
        listener: object | None = None,
        **kwargs: object,
    ) -> None:
        """校验服务类型与监听器传参方式，然后投递一条假服务。"""
        if "listeners" in kwargs:
            raise TypeError("__init__() got an unexpected keyword argument 'listeners'")
        if not type_.endswith(".local."):
            raise ValueError(f"Type {type_!r} must end with '.local.'")
        if listener is None:
            raise TypeError("ServiceBrowser 需要 listener= 传入监听器")
        listener.add_service(zc, type_, "客厅电视._airplay._tcp.local.")

    def cancel(self) -> None:
        """模拟取消浏览。"""


def test_discover_parses_stubbed_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """discover() 应把 mDNS 服务解析成接收端列表（离线打桩，不联网）。"""
    monkeypatch.setattr(zeroconf, "Zeroconf", _FakeZeroconf)
    monkeypatch.setattr(zeroconf, "ServiceBrowser", _FakeBrowser)
    receivers = discover(timeout=0.01)
    assert len(receivers) == 1
    receiver = receivers[0]
    assert receiver.device_id == "AA:BB:CC:DD:EE:FF"
    assert receiver.model == "TCL55C6M"
    assert receiver.address == "192.168.1.50"
    assert receiver.port == 7000
    assert receiver.features == 0x5A7FFFF7
    assert receiver.supports_mirroring is True
