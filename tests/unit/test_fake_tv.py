import asyncio

from castbridge.sender.protocol.rtsp import RtspClient
from castbridge.sender.protocol.seal import Sealer
from tests.fake_tv.server import FakeAirPlayTv


def test_fake_tv_records_setup_order() -> None:
    """SETUP 的先后顺序要按视频/音频分别记下来。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({"Content-Type": "application/x-apple-binary-plist"}, b"")
            await client.setup(
                "rtsp://127.0.0.1/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.setup(
                "rtsp://127.0.0.1/audio",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=2-3"},
            )
            await client.close()
            return tv.session.setup_order
        finally:
            await tv.stop()

    assert asyncio.run(scenario()) == ["video", "audio"]


def test_fake_tv_decrypts_sealed_frame() -> None:
    """视频通道的密文要能解开还原成明文。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup("rtsp://127.0.0.1/video", {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"})
            await client.record({}, b"")
            sealer = Sealer(b"k" * 32)
            await client.send_interleaved(0, sealer.seal_raw(b"\x01\x02\x03", 1))
            await asyncio.sleep(0.1)
            await client.close()
            return tv.session.video_frames
        finally:
            await tv.stop()

    assert asyncio.run(scenario()) == [b"\x01\x02\x03"]


def test_fake_tv_routes_audio_channel() -> None:
    """音频通道（interleaved=2）的帧要进 audio_frames，不能混进视频。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup(
                "rtsp://127.0.0.1/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.setup(
                "rtsp://127.0.0.1/audio",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=2-3"},
            )
            sealer = Sealer(b"k" * 32)
            await client.send_interleaved(0, sealer.seal_raw(b"\x01", 1))
            await client.send_interleaved(2, sealer.seal_raw(b"\x02", 2))
            await asyncio.sleep(0.1)
            await client.close()
            return tv.session
        finally:
            await tv.stop()

    session = asyncio.run(scenario())
    assert session.video_frames == [b"\x01"]
    assert session.audio_frames == [b"\x02"]
