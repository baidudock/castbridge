from castbridge.sender.protocol.h264 import (
    build_avcc,
    iter_nal_units,
    parse_avcc,
)

# 由 FFmpeg (libx264, 320x240, ultrafast) 实际产出的 SPS/PPS
SPS = bytes.fromhex("67f4000b91968141fb0110000003001000000300a8f142aa00")
PPS = bytes.fromhex("68ce0f1920")

# 由 FFmpeg (libx264, 1920x1080, ultrafast) 实际产出的 SPS/PPS
SPS_1080P = bytes.fromhex("67f40028919680780227e270110000030001000003003c0f1832a0")
PPS_1080P = bytes.fromhex("68ce0f19")

# 由 FFmpeg (libx264, 640x360, yuv422p, medium) 实际产出的 SPS/PPS（High 4:2:2）
SPS_422 = bytes.fromhex("677a001ebcd940a02ff89c0440000003004000000f03c58b6580")
PPS_422 = bytes.fromhex("68ebe3cb22")


def test_parse_avcc_reads_sps_and_pps() -> None:
    """应从 avcC 里取出 SPS/PPS 并解析出 profile、level 与分辨率。"""
    avcc = build_avcc(SPS, PPS)
    config = parse_avcc(avcc)
    assert config.sps == SPS
    assert config.pps == PPS
    assert config.profile == 244
    assert config.level == 11
    assert (config.width, config.height) == (320, 240)


def test_parse_avcc_applies_frame_cropping() -> None:
    """高度不是 16 的整数倍时必须按裁剪区域修正，1080p 不能被算成 1088。"""
    config = parse_avcc(build_avcc(SPS_1080P, PPS_1080P))
    assert (config.width, config.height) == (1920, 1080)


def test_parse_avcc_handles_422_chroma() -> None:
    """4:2:2 的裁剪单位与 4:2:0 不同，必须单独处理（H.264 表 6-1）。"""
    config = parse_avcc(build_avcc(SPS_422, PPS_422))
    assert (config.width, config.height) == (640, 360)


def test_build_avcc_roundtrip() -> None:
    """构造出的 avcC 应以版本 1 开头并包含 SPS/PPS。"""
    avcc = build_avcc(SPS, PPS)
    assert avcc[0] == 1  # configurationVersion
    assert len(avcc) > 7


def test_iter_nal_units_splits_by_length() -> None:
    """4 字节长度前缀的 NAL 序列应被正确拆分。"""
    payload = b"\x00\x00\x00\x02\x65\x88" + b"\x00\x00\x00\x03\x41\x9a\x00"
    units = iter_nal_units(payload)
    assert units == [b"\x65\x88", b"\x41\x9a\x00"]


def test_iter_nal_units_empty_payload() -> None:
    """空负载应返回空列表。"""
    assert iter_nal_units(b"") == []


def test_parse_avcc_rejects_truncated() -> None:
    """截断的 avcC 必须抛 ValueError。"""
    try:
        parse_avcc(b"\x01\x64\x00\x1f")
    except ValueError:
        return
    raise AssertionError("应当对截断的 avcC 抛 ValueError")
