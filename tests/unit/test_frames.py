"""视频帧源与视频包封装的测试。"""

from __future__ import annotations

import struct

import pytest

from castbridge.sender.media.frames import (
    FLAG_KEYFRAME,
    KIND_CODEC,
    KIND_DATA,
    MAX_VIDEO_PACKET_SIZE,
    SUBTYPE_H264,
    VIDEO_HEADER_SIZE,
    FrameSource,
    MirrorFrame,
    VideoStream,
    build_video_packet,
    split_packet,
)
from castbridge.sender.protocol.flv import write_header, write_video_tag
from castbridge.sender.protocol.h264 import build_avcc, parse_avcc

# 由 FFmpeg (libx264, 320x240, ultrafast) 实际产出的 SPS/PPS
SPS = bytes.fromhex("67f4000b91968141fb0110000003001000000300a8f142aa00")
PPS = bytes.fromhex("68ce0f1920")

# 一个关键帧的 AVCC 负载：4 字节长度前缀 + 一个 IDR NAL
KEYFRAME_PAYLOAD = b"\x00\x00\x00\x03\x65\x88\x84"


def _flv() -> bytes:
    """一段 FLV：先是 avcC，再一个关键帧。"""
    return (
        write_header()
        + write_video_tag("config", 0, build_avcc(SPS, PPS))
        + write_video_tag("frame", 0, KEYFRAME_PAYLOAD, keyframe=True)
    )


def test_frame_source_splits_codec_and_frames() -> None:
    """帧源要把 avcC 与每个视频帧分开吐出来。"""
    frames = FrameSource().feed(_flv())
    assert [frame.kind for frame in frames] == ["codec", "frame"]
    assert frames[0].payload == build_avcc(SPS, PPS)
    assert frames[1].payload == KEYFRAME_PAYLOAD
    assert frames[1].keyframe is True


def test_frame_source_codec_payload_parses_as_avcc() -> None:
    """codec 包的负载必须能被解析成 avcC，拿到 SPS/PPS 与分辨率。"""
    frames = FrameSource().feed(_flv())
    config = parse_avcc(frames[0].payload)
    assert config.sps == SPS
    assert config.pps == PPS
    assert (config.width, config.height) == (320, 240)


def test_frame_source_ignores_end_tag() -> None:
    """序列结束标记不是一帧，不该被吐出来。"""
    frames = FrameSource().feed(_flv() + write_video_tag("end", 33, b""))
    assert [frame.kind for frame in frames] == ["codec", "frame"]


def test_video_packet_header_layout() -> None:
    """视频包的头：长度、类型、标志、子类型、时间戳、宽高。"""
    frame = MirrorFrame("frame", KEYFRAME_PAYLOAD, True, 1234)
    packet = build_video_packet(frame, 320, 240)
    assert len(packet) == VIDEO_HEADER_SIZE + len(KEYFRAME_PAYLOAD)
    assert struct.unpack_from("<I", packet, 0)[0] == len(KEYFRAME_PAYLOAD)
    assert packet[4] == KIND_DATA
    assert packet[5] == FLAG_KEYFRAME
    assert packet[6:8] == SUBTYPE_H264
    assert struct.unpack_from("<Q", packet, 8)[0] == 1234
    assert struct.unpack_from("<ff", packet, 16) == (320.0, 240.0)
    assert packet[VIDEO_HEADER_SIZE:] == KEYFRAME_PAYLOAD


def test_video_packet_codec_kind() -> None:
    """codec 包用类型 1。"""
    frame = MirrorFrame("codec", build_avcc(SPS, PPS), True, 0)
    packet = build_video_packet(frame, 320, 240)
    assert packet[4] == KIND_CODEC
    assert packet[5] == FLAG_KEYFRAME


def test_video_stream_returns_ready_to_send_packets() -> None:
    """视频流直接把编码器的字节变成可以送出的包。"""
    packets = VideoStream(width=320, height=240).feed(_flv())
    assert len(packets) == 2
    assert packets[0][4] == KIND_CODEC
    assert packets[1][4] == KIND_DATA


def test_split_packet_keeps_a_small_packet_whole() -> None:
    """装得下的时候不该切。"""
    packet = build_video_packet(MirrorFrame("frame", KEYFRAME_PAYLOAD, True, 1), 320, 240)
    assert split_packet(packet) == [packet]


def test_split_packet_cuts_an_oversized_packet() -> None:
    """超上限的包要按上限切开，而且拼回去与原包逐字节相同。"""
    payload = b"\x5a" * (MAX_VIDEO_PACKET_SIZE + 123)
    packet = build_video_packet(MirrorFrame("frame", payload, True, 1), 320, 240)
    blocks = split_packet(packet)
    assert len(blocks) == 2
    assert all(len(block) <= MAX_VIDEO_PACKET_SIZE for block in blocks)
    assert b"".join(blocks) == packet


def test_split_packet_rejects_a_limit_smaller_than_the_header() -> None:
    """上限连 128 字节的头都装不下时要报错。"""
    with pytest.raises(ValueError):
        split_packet(b"", max_size=VIDEO_HEADER_SIZE)


def test_video_packet_tolerates_a_negative_timestamp() -> None:
    """负时间戳不能把 struct 炸掉 —— 发送热路径不能被一个英文异常打断。"""
    frame = MirrorFrame("frame", KEYFRAME_PAYLOAD, True, -1)
    packet = build_video_packet(frame, 320, 240)
    assert struct.unpack_from("<Q", packet, 8)[0] == 0xFFFFFFFFFFFFFFFF


def test_video_stream_splits_oversized_frames() -> None:
    """视频流要把超大的视频包切开，否则 RTSP interleaved 装不下。"""
    payload = b"\x01" * (MAX_VIDEO_PACKET_SIZE + 100)
    flv = write_header() + write_video_tag("frame", 0, payload, keyframe=True)
    blocks = VideoStream(width=320, height=240).feed(flv)
    assert len(blocks) == 2
    assert all(len(block) <= MAX_VIDEO_PACKET_SIZE for block in blocks)
