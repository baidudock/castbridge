"""一台假的 AirPlay 接收端，用来在没有真电视时验证发送端。

它实现我们关心的那一部分协议：ANNOUNCE / SETUP / RECORD，以及 RTSP interleaved
数据帧；收到的密文用同一个密钥解开，还原出明文帧供断言。
"""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass, field

from castbridge.core.logging import get_logger
from castbridge.sender.protocol.rtsp import RtspRequest, content_length
from castbridge.sender.protocol.seal import SealedFrame, Sealer

LOGGER = get_logger(__name__)

INTERLEAVED = 0x24
DEFAULT_TRANSPORT = "RTP/AVP/TCP;unicast;interleaved=0-1"


def first_interleaved_channel(transport: str) -> int | None:
    """从 Transport 头里取出 interleaved 的第一个通道号，取不到返回 None。"""
    for part in transport.split(";"):
        key, _, value = part.strip().partition("=")
        if key.strip().lower() == "interleaved":
            first = value.split("-")[0].strip()
            if first.isdigit():
                return int(first)
    return None


@dataclass
class FakeTvSession:
    """一次镜像会话中假电视记录到的内容。"""

    video_frames: list[bytes] = field(default_factory=list)
    audio_frames: list[bytes] = field(default_factory=list)
    setup_order: list[str] = field(default_factory=list)
    setup_urls: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    announced: bool = False
    recorded: bool = False
    channel_conflicts: list[str] = field(default_factory=list)


class FakeAirPlayTv:
    """假电视：一个最小 RTSP 服务端。"""

    def __init__(
        self, host: str = "127.0.0.1", port: int = 0, sealer_key: bytes = b"k" * 32
    ) -> None:
        """记录监听地址、端口与解密用的密钥。"""
        self.host = host
        self.port = port
        self.session = FakeTvSession()
        self._server: asyncio.AbstractServer | None = None
        self._sealer = Sealer(sealer_key)
        self._writers: set[asyncio.StreamWriter] = set()
        self._channel_kind: dict[int, str] = {}

    async def start(self) -> None:
        """启动服务，并记下实际监听的端口。"""
        self._server = await asyncio.start_server(self._handle, self.host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """停止服务，并断开所有还连着的客户端。

        Python 3.12 的 ``Server.wait_closed()`` 会等到所有连接断开为止，客户端不关
        连接的话这里会永远挂着 —— 所以先把还连着的连接主动断掉。
        """
        for writer in list(self._writers):
            try:
                writer.close()
            except Exception:  # noqa: BLE001 - 断开失败不影响收尾
                LOGGER.debug("断开假电视的客户端连接时出错", exc_info=True)
        self._writers.clear()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """处理一条客户端连接：RTSP 请求与 interleaved 数据混排。"""
        buffer = bytearray()
        self._writers.add(writer)
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                buffer += chunk
                while buffer:
                    if buffer[0] == INTERLEAVED:
                        if len(buffer) < 4:
                            break
                        channel = buffer[1]
                        length = struct.unpack_from(">H", buffer, 2)[0]
                        if len(buffer) < 4 + length:
                            break
                        payload = bytes(buffer[4 : 4 + length])
                        del buffer[: 4 + length]
                        self._on_interleaved(channel, payload)
                        continue

                    index = buffer.find(b"\r\n\r\n")
                    if index < 0:
                        break
                    head = bytes(buffer[:index])
                    lines = head.decode("utf-8", "replace").split("\r\n")
                    if not lines or not lines[0]:
                        del buffer[: index + 4]
                        continue
                    parts = lines[0].split(" ", 2)
                    method = parts[0]
                    url = parts[1] if len(parts) > 1 else "/"
                    headers: dict[str, str] = {}
                    for line in lines[1:]:
                        if ":" in line:
                            key, _, value = line.partition(":")
                            headers[key.strip().lower()] = value.strip()
                    # Content-Length 可能是非法的，要按 0 处理：int() 直接抛出去
                    # 会把连接协程打死，那客户端就只拿到 EOF，再也收不到应答。
                    length = content_length(head)
                    if len(buffer) < index + 4 + length:
                        break
                    body = bytes(buffer[index + 4 : index + 4 + length])
                    del buffer[: index + 4 + length]
                    await self._dispatch(RtspRequest(method, url, headers, body), writer)
        except (ConnectionError, EOFError, OSError):
            pass
        finally:
            self._writers.discard(writer)
            writer.close()

    def _on_interleaved(self, channel: int, payload: bytes) -> None:
        """解开一帧密文，按通道分到视频或音频列表。"""
        kind = self._channel_kind.get(channel)
        if kind is None:
            return
        try:
            sealed = SealedFrame.from_bytes(payload)
            plain = self._sealer.open(sealed)
        except Exception:  # noqa: BLE001 - 解不开就当噪声丢弃
            return
        if kind == "audio":
            self.session.audio_frames.append(plain)
        else:
            self.session.video_frames.append(plain)

    async def _dispatch(
        self, request: RtspRequest, writer: asyncio.StreamWriter
    ) -> None:
        """处理一条 RTSP 请求并回应答。"""
        cseq = request.headers.get("cseq", "1")
        if request.method == "ANNOUNCE":
            self.session.announced = True
            self.session.headers.update(request.headers)
            await self._reply(writer, 200, "OK", cseq)
        elif request.method == "SETUP":
            kind = "audio" if "audio" in request.url.lower() else "video"
            self.session.setup_order.append(kind)
            self.session.setup_urls.append(request.url)
            transport = request.headers.get("transport", "")
            channel = first_interleaved_channel(transport)
            if channel is not None:
                previous = self._channel_kind.get(channel)
                if previous is not None and previous != kind:
                    # 同一个通道被两个流抢：不能静默改写归属，否则帧会凭空跑到
                    # 另一个列表里，而且没有任何症状能让人发现。保留先到的绑定，
                    # 并把冲突记下来。
                    conflict = f"通道 {channel} 同时被 {previous} 与 {kind} 使用"
                    self.session.channel_conflicts.append(conflict)
                    LOGGER.warning("假电视检测到通道冲突：%s", conflict)
                else:
                    self._channel_kind[channel] = kind
            await self._reply(
                writer,
                200,
                "OK",
                cseq,
                extra={"Transport": transport or DEFAULT_TRANSPORT},
            )
        elif request.method == "RECORD":
            self.session.recorded = True
            await self._reply(writer, 200, "OK", cseq)
        else:
            await self._reply(writer, 200, "OK", cseq)

    async def _reply(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        cseq: str,
        extra: dict[str, str] | None = None,
    ) -> None:
        """回一条 RTSP 应答，正文长度固定为 0。"""
        payload = f"RTSP/1.0 {status} {reason}\r\nCSeq: {cseq}\r\n".encode("utf-8")
        for key, value in (extra or {}).items():
            payload += f"{key}: {value}\r\n".encode("utf-8")
        payload += b"Content-Length: 0\r\n\r\n"
        writer.write(payload)
        await writer.drain()
