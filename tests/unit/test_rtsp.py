from __future__ import annotations

import asyncio
import time

import pytest

from castbridge.sender.protocol.rtsp import (
    RtspClient,
    RtspRequest,
    build_request_line,
    content_length,
    parse_response,
)


def test_build_request_line() -> None:
    """请求行块要以方法、URL、版本开头并以 CRLF 结尾。"""
    line = build_request_line("ANNOUNCE", "rtsp://1.2.3.4/live", 1)
    assert line.startswith(b"ANNOUNCE rtsp://1.2.3.4/live RTSP/1.0\r\n")
    assert line.endswith(b"\r\n")


def test_parse_response_reads_status_and_headers() -> None:
    """状态行、响应头与正文都要能解析出来。"""
    raw = (
        b"RTSP/1.0 200 OK\r\n"
        b"CSeq: 1\r\n"
        b"Content-Length: 2\r\n"
        b"\r\n"
        b"hi"
    )
    response = parse_response(raw)
    assert response.status == 200
    assert response.reason == "OK"
    assert response.headers["cseq"] == "1"
    assert response.body == b"hi"
    assert response.ok is True


def test_parse_response_handles_error_status() -> None:
    """4xx 状态码要能解析出来，且 ok 为 False。"""
    raw = b"RTSP/1.0 454 Session Not Found\r\nCSeq: 3\r\n\r\n"
    response = parse_response(raw)
    assert response.status == 454
    assert response.ok is False


def test_content_length_reads_response_header() -> None:
    """Content-Length 从响应头里读；缺失或非法时按 0 处理。"""
    assert content_length(b"RTSP/1.0 200 OK\r\nContent-Length: 4\r\n\r\n") == 4
    assert content_length(b"RTSP/1.0 200 OK\r\n\r\n") == 0
    assert content_length(b"RTSP/1.0 200 OK\r\nContent-Length: x\r\n\r\n") == 0


def test_client_sends_request_over_tcp(monkeypatch: pytest.MonkeyPatch) -> None:
    """客户端要把请求和 interleaved 帧写到连接上，且 CSeq 只出现一次。"""
    sent: dict[str, bytes] = {}

    class FakeStream:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            return b"abcd"

        def write(self, data: bytes) -> None:
            sent["data"] = sent.get("data", b"") + data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeStream, FakeStream]:
        return FakeStream(), FakeStream()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> RtspResponse:
        client = RtspClient("1.2.3.4")
        await client.connect()
        response = await client.request(
            RtspRequest("ANNOUNCE", "rtsp://1.2.3.4/live", {"CSeq": "1"}, b"")
        )
        await client.send_interleaved(0, b"\xaa\xbb")
        await client.close()
        return response

    response = asyncio.run(scenario())
    assert response.status == 200
    assert b"ANNOUNCE" in sent["data"]
    assert b"$\x00\x00\x02\xaa\xbb" in sent["data"]
    assert sent["data"].count(b"CSeq:") == 1


def test_client_requests_include_the_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """请求 URL 必须带上端口：省略端口等于用默认的 554，真电视会拒绝这次会话。"""
    sent: dict[str, bytes] = {}

    class FakeStream:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            return b""

        def write(self, data: bytes) -> None:
            sent["data"] = sent.get("data", b"") + data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeStream, FakeStream]:
        return FakeStream(), FakeStream()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> None:
        client = RtspClient("1.2.3.4", port=7000)
        await client.connect()
        await client.announce({}, b"")
        await client.record({}, b"")
        await client.flush({})
        await client.close()

    asyncio.run(scenario())
    assert b"ANNOUNCE rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]
    assert b"RECORD rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]
    assert b"FLUSH rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]


def test_client_reads_response_body_by_response_content_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """响应正文长度必须看响应自己的 Content-Length，而不是请求的。"""

    class FakeReader:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\nContent-Length: 4\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            assert count == 4
            return b"abcd"

    class FakeWriter:
        def write(self, data: bytes) -> None:
            return None

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeReader, FakeWriter]:
        return FakeReader(), FakeWriter()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> RtspResponse:
        client = RtspClient("1.2.3.4")
        await client.connect()
        return await client.request(
            RtspRequest("ANNOUNCE", "rtsp://1.2.3.4/live", {"CSeq": "1"}, b"")
        )

    response = asyncio.run(scenario())
    assert response.body == b"abcd"


def test_send_interleaved_times_out_when_the_peer_stops_reading() -> None:
    """对端停止读时，写路径必须按 timeout 报错，不能永远挂着。

    读路径早就包了 wait_for，写路径没有：对端一停读，TCP 发送缓冲填满，
    drain() 会一直挂着，会话既发不出下一帧，也退不出去。
    """

    class _BlockingTransport:
        """记录 abort() 调用的假传输。"""

        def __init__(self) -> None:
            """初始化标记。"""
            self.aborted = False

        def abort(self) -> None:
            """记下强制断开。"""
            self.aborted = True

    class _BlockingWriter:
        """模拟一个写不出去的连接：drain() 永远不返回。"""

        def __init__(self) -> None:
            """准备传输层与写入记录。"""
            self.transport = _BlockingTransport()
            self.written: list[bytes] = []

        def write(self, data: bytes) -> None:
            """假装写成功。"""
            self.written.append(data)

        async def drain(self) -> None:
            """永远不返回，模拟发送缓冲被填满。"""
            await asyncio.sleep(3600)

    client = RtspClient("1.2.3.4", port=7000, timeout=0.2)
    writer = _BlockingWriter()
    client._writer = writer  # type: ignore[assignment]

    async def scenario() -> None:
        """往一个写不出去的连接里发一帧。"""
        await client.send_interleaved(0, b"payload")

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(scenario())
    elapsed = time.monotonic() - started
    assert elapsed < 2.0, f"写路径阻塞了 {elapsed:.2f} 秒，timeout 没生效"
    assert writer.transport.aborted is True
