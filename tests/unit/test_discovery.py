"""mDNS 发现 AirPlay 接收端的单元测试。"""

from __future__ import annotations

from castbridge.core.discovery import (
    FEATURE_NEEDS_FAIRPLAY,
    FEATURE_VIDEO_MIRROR,
    parse_txt_record,
)


def test_parse_txt_record_reads_known_keys() -> None:
    """TXT 记录里的已知键应被解析进 AirPlayReceiver。"""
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
    """features 的 bit 0 置位时应判定为支持视频镜像。"""
    receiver = parse_txt_record(
        "tv", "1.2.3.4", 7000, {"features": hex(FEATURE_VIDEO_MIRROR)}
    )
    assert receiver.supports_mirroring is True
    assert receiver.needs_fairplay is False


def test_needs_fairplay_when_bit14_set() -> None:
    """features 的 bit 14 置位时应判定为需要 FairPlay 握手。"""
    receiver = parse_txt_record(
        "atv", "1.2.3.4", 7000, {"features": hex(FEATURE_NEEDS_FAIRPLAY)}
    )
    assert receiver.needs_fairplay is True


def test_missing_features_defaults_to_zero() -> None:
    """缺少 features 等键时应退化为默认值。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {})
    assert receiver.features == 0
    assert receiver.supports_mirroring is False
    assert receiver.device_id == ""


def test_features_accepts_decimal_and_hex() -> None:
    """features 同时接受十进制与十六进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "1"})
    assert receiver.features == 1
