from __future__ import annotations

import asyncio
from pathlib import Path

from castbridge.core.config import Settings
from castbridge.core.discovery import parse_txt_record
from castbridge.sender.protocol.seal import Sealer
from castbridge.sender.session import MirrorSession
from tests.fake_tv.server import FakeAirPlayTv


def test_session_sends_frames_to_fake_tv() -> None:
    """端到端：会话要能把帧送到假电视并被解开。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record(
                "假电视", "127.0.0.1", tv.port, {"features": "1"}
            )
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            result = await session.run(max_frames=3, frame_payload=b"\xaa\xbb\xcc")
            await session.stop()
            return result, tv.session
        finally:
            await tv.stop()

    result, session = asyncio.run(scenario())
    assert result.frames_sent == 3
    assert result.bytes_sent > 0
    assert session.announced is True
    assert session.recorded is True
    assert session.setup_order == ["video"]
    assert session.video_frames == [b"\xaa\xbb\xcc"] * 3


def test_session_counters_are_strictly_monotonic() -> None:
    """每帧的计数器必须严格递增且不复用 —— 这是 nonce 唯一性的前提。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record(
                "假电视", "127.0.0.1", tv.port, {"features": "1"}
            )
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            counters = [await session.send_frame(b"\xaa") for _ in range(3)]
            await session.stop()
            return counters
        finally:
            await tv.stop()

    counters = asyncio.run(scenario())
    assert len(set(counters)) == len(counters), "计数器不能复用"
    assert counters == sorted(counters), "计数器必须严格递增"
    assert counters[1] - counters[0] == 1


def test_session_setup_url_carries_the_port() -> None:
    """SETUP 的请求 URL 必须带端口 —— 省略端口等于默认 554，真机会拒绝。"""

    async def scenario():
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
            await session.stop()
            return tv.session.setup_urls, tv.port
        finally:
            await tv.stop()

    urls, port = asyncio.run(scenario())
    assert urls == [f"rtsp://127.0.0.1:{port}/video"]


def test_session_rejects_an_oversized_frame_with_a_clear_message() -> None:
    """帧超过 RTSP interleaved 的上限时要说清大小与上限，不能只抛一个泛化的 ValueError。"""

    async def scenario() -> str:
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
            try:
                await session.send_frame(b"\x00" * 70000)
            except ValueError as exc:
                return str(exc)
            finally:
                await session.stop()
            raise AssertionError("应当抛出 ValueError")
        finally:
            await tv.stop()

    message = asyncio.run(scenario())
    assert "70024" in message
    assert "65535" in message


def test_probe_shape_follows_setup_order() -> None:
    """SETUP 顺序要能映射成形态名。"""
    from castbridge.sender.probe import choose_shape

    assert choose_shape(["video", "audio"]) == "video-first"
    assert choose_shape(["audio", "video"]) == "audio-first"
    assert choose_shape([]) == "video-first"


def test_probe_shape_roundtrip(tmp_path: Path) -> None:
    """记住的形态要能存下来再读回来。"""
    from castbridge.sender.probe import load_shape, save_shape

    path = tmp_path / "shape.json"
    assert load_shape(path) is None
    save_shape(path, "audio-first")
    assert load_shape(path) == "audio-first"
