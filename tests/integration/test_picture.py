"""端到端：送过去的帧必须能被假电视解成真正的画面。"""

from __future__ import annotations

import asyncio
import struct
from pathlib import Path

import av
import numpy as np

from castbridge.core.config import Settings
from castbridge.core.discovery import parse_txt_record
from castbridge.sender.media.frames import (
    FLAG_KEYFRAME,
    KIND_CODEC,
    KIND_DATA,
    MAX_VIDEO_PACKET_SIZE,
    VIDEO_HEADER_SIZE,
    VideoStream,
)
from castbridge.sender.protocol.h264 import parse_avcc
from castbridge.sender.protocol.seal import Sealer
from castbridge.sender.session import MirrorSession
from tests.fake_tv.server import FakeAirPlayTv

START_CODE = b"\x00\x00\x00\x01"
WIDTH = 320
HEIGHT = 240


def _encode_flv(path: Path) -> bytes:
    """用 PyAV（FFmpeg 的 Python 绑定）编一段真能解码的 H.264，包进 FLV。"""
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=30)
        context = stream.codec_context
        context.width = WIDTH
        context.height = HEIGHT
        context.pix_fmt = "yuv420p"
        context.options = {"tune": "zerolatency"}
        for index in range(6):
            pixels = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            pixels[:, :, 0] = (index * 37) % 256
            pixels[:, :, 1] = (index * 11) % 256
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = index
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path.read_bytes()


def _encode_large_flv(
    path: Path, width: int, height: int, fps: int, bitrate_kbps: int
) -> bytes:
    """编一段噪点画面：关键帧大到会撑破 RTSP interleaved 的 64KB 上限。"""
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=fps)
        context = stream.codec_context
        context.width = width
        context.height = height
        context.pix_fmt = "yuv420p"
        context.options = {"tune": "zerolatency"}
        context.bit_rate = bitrate_kbps * 1000
        for index in range(6):
            pixels = np.random.randint(0, 256, (height, width, 3), dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = index
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path.read_bytes()


def _reassemble(blocks: list[bytes]) -> list[bytes]:
    """把分块到达的视频包字节流拼回完整的视频包。

    接收方的读法：先读 128 字节的头（偏移 0 是逻辑负载的总长度），再按总长度把
    后续字节攒齐 —— 与真机「独立视频连接」上的读法一致。
    """
    packets: list[bytes] = []
    buffer = bytearray()
    for block in blocks:
        buffer += block
        while len(buffer) >= VIDEO_HEADER_SIZE:
            payload_len = struct.unpack_from("<I", buffer, 0)[0]
            total = VIDEO_HEADER_SIZE + payload_len
            if len(buffer) < total:
                break
            packets.append(bytes(buffer[:total]))
            del buffer[:total]
    assert not buffer, f"有 {len(buffer)} 字节没拼完"
    return packets


def _avcc_to_annexb(payload: bytes) -> bytes:
    """AVCC（4 字节长度前缀）转 Annex-B（起始码）。"""
    out = bytearray()
    pos = 0
    while pos < len(payload):
        size = struct.unpack_from(">I", payload, pos)[0]
        out += START_CODE + payload[pos + 4 : pos + 4 + size]
        pos += 4 + size
    return bytes(out)


def test_fake_tv_decodes_the_frames_into_a_picture(tmp_path: Path) -> None:
    """假电视要能把送过去的帧解成真正的画面 —— 这是 M1 的交付物。"""
    flv = _encode_flv(tmp_path / "source.flv")

    async def scenario() -> list[bytes]:
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record("假电视", "127.0.0.1", tv.port, {"features": "1"})
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            stream = VideoStream(width=WIDTH, height=HEIGHT)
            for block in stream.feed(flv):
                await session.send_frame(block)
            await session.stop()
        finally:
            await tv.stop()
        # 必须在 tv.stop() 之后读：stop() 会等假电视的连接处理协程跑完，
        # 那时帧才真的被解开收进 video_frames。
        return tv.session.video_frames

    packets = _reassemble(asyncio.run(scenario()))
    assert packets, "假电视一个视频包都没收到"

    size, kind = struct.unpack_from("<IB", packets[0], 0)
    assert kind == KIND_CODEC
    config = parse_avcc(packets[0][VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])
    assert (config.width, config.height) == (WIDTH, HEIGHT)

    annexb = bytearray(START_CODE + config.sps + START_CODE + config.pps)
    for packet in packets[1:]:
        size, kind, flags = struct.unpack_from("<IBB", packet, 0)
        assert kind == KIND_DATA
        if flags & FLAG_KEYFRAME:
            annexb += START_CODE + config.sps + START_CODE + config.pps
        annexb += _avcc_to_annexb(packet[VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])

    out = tmp_path / "decoded.h264"
    out.write_bytes(bytes(annexb))
    decoded: list[tuple[int, int]] = []
    with av.open(str(out)) as source:
        for frame in source.decode(video=0):
            decoded.append((frame.width, frame.height))
    assert decoded, "FFmpeg 一个画面都没解出来"
    assert all(size == (WIDTH, HEIGHT) for size in decoded)


def test_fake_tv_decodes_a_frame_larger_than_the_interleaved_limit(
    tmp_path: Path,
) -> None:
    """关键帧超过 RTSP interleaved 的 64KB 上限时，要能分块送出并且照样解出画面。

    真实分辨率下这必然发生：实测 1080p@60fps/15Mbps 的关键帧最大 982,033 字节、
    单个 NAL 最大 130,370 字节 —— 连按 NAL 切都不够，只能按字节切。
    """
    flv = _encode_large_flv(tmp_path / "large.flv", 1280, 720, 30, 6000)

    async def scenario() -> list[bytes]:
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record("假电视", "127.0.0.1", tv.port, {"features": "1"})
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            stream = VideoStream(width=1280, height=720)
            blocks = stream.feed(flv)
            assert len(blocks) > 1, "这一帧应该被切成多块"
            for block in blocks:
                assert len(block) <= MAX_VIDEO_PACKET_SIZE
                await session.send_frame(block)
            await session.stop()
        finally:
            await tv.stop()
        return tv.session.video_frames

    packets = _reassemble(asyncio.run(scenario()))
    assert packets, "假电视一个视频包都没收到"

    size, kind = struct.unpack_from("<IB", packets[0], 0)
    assert kind == KIND_CODEC
    config = parse_avcc(packets[0][VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])
    assert (config.width, config.height) == (1280, 720)

    annexb = bytearray(START_CODE + config.sps + START_CODE + config.pps)
    for packet in packets[1:]:
        size, kind, flags = struct.unpack_from("<IBB", packet, 0)
        assert kind == KIND_DATA
        if flags & FLAG_KEYFRAME:
            annexb += START_CODE + config.sps + START_CODE + config.pps
        annexb += _avcc_to_annexb(packet[VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])

    out = tmp_path / "decoded_large.h264"
    out.write_bytes(bytes(annexb))
    decoded: list[tuple[int, int]] = []
    with av.open(str(out)) as source:
        for frame in source.decode(video=0):
            decoded.append((frame.width, frame.height))
    assert decoded, "FFmpeg 一个画面都没解出来"
    assert all(size == (1280, 720) for size in decoded)
