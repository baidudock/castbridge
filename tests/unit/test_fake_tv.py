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


def test_fake_tv_records_setup_urls() -> None:
    """SETUP 的请求 URL 要记下来，用来核对请求行里带了端口。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup(
                "rtsp://127.0.0.1:1234/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.close()
            return tv.session.setup_urls
        finally:
            await tv.stop()

    assert asyncio.run(scenario()) == ["rtsp://127.0.0.1:1234/video"]


def test_fake_tv_reports_channel_conflict() -> None:
    """两个流抢同一个通道时不能静默改写归属，必须记下来。"""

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
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            sealer = Sealer(b"k" * 32)
            await client.send_interleaved(0, sealer.seal_raw(b"\x01", 1))
            await client.close()
            return tv.session
        finally:
            await tv.stop()

    session = asyncio.run(scenario())
    assert session.channel_conflicts, "通道冲突没有被记下来"
    # 先到的绑定要保留：通道 0 仍然是视频
    assert session.video_frames == [b"\x01"]
    assert session.audio_frames == []


def test_fake_tv_survives_invalid_content_length() -> None:
    """Content-Length 是非法值时不能把连接协程打死 —— 客户端还得能收到应答。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", tv.port)
            writer.write(
                b"ANNOUNCE rtsp://127.0.0.1/live RTSP/1.0\r\n"
                b"CSeq: 1\r\nContent-Length: abc\r\n\r\n"
            )
            await writer.drain()
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
            writer.close()
            return head
        finally:
            await tv.stop()

    head = asyncio.run(scenario())
    assert head.startswith(b"RTSP/1.0 200 OK")


def test_fake_tv_stop_closes_open_connections() -> None:
    """客户端还连着时 stop() 也必须能返回，不能挂在 wait_closed() 上。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        client = RtspClient("127.0.0.1", tv.port)
        await client.connect()
        await client.announce({}, b"")
        try:
            await asyncio.wait_for(tv.stop(), timeout=5)
        finally:
            await client.close()

    asyncio.run(scenario())
