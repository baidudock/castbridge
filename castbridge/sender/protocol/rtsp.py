"""AirPlay 使用的 RTSP 会话客户端（TCP 7000）。"""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass, field

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

RTSP_VERSION = "RTSP/1.0"

# RTSP interleaved 的负载长度字段是 16 位，单次发送的上限就是 65535 字节。
MAX_INTERLEAVED_PAYLOAD = 0xFFFF


@dataclass(frozen=True)
class RtspResponse:
    """一条 RTSP 响应。"""

    status: int
    reason: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    @property
    def ok(self) -> bool:
        """状态码落在 2xx 区间时为 True。"""
        return 200 <= self.status < 300


@dataclass(frozen=True)
class RtspRequest:
    """一条 RTSP 请求。"""

    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


def build_request_line(method: str, url: str, cseq: int) -> bytes:
    """构造 RTSP 请求行块：请求行 + 强制的 CSeq 头 + 结尾 CRLF。"""
    return f"{method} {url} {RTSP_VERSION}\r\nCSeq: {cseq}\r\n".encode("utf-8")


def parse_response(raw: bytes) -> RtspResponse:
    """解析 RTSP 响应。"""
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", "replace").split("\r\n")
    if not lines or not lines[0]:
        raise ValueError("RTSP 响应为空")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2 or not parts[1].isdigit():
        raise ValueError(f"RTSP 状态行无法解析：{lines[0]!r}")
    status = int(parts[1])
    reason = parts[2] if len(parts) > 2 else ""
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        headers[key.strip().lower()] = value.strip()
    return RtspResponse(status=status, reason=reason, headers=headers, body=body)


def content_length(head: bytes) -> int:
    """从**报文头**里取 Content-Length（请求/响应都适用）；缺失或非法时按 0 处理。"""
    for line in head.decode("utf-8", "replace").split("\r\n")[1:]:
        key, sep, value = line.partition(":")
        if sep and key.strip().lower() == "content-length":
            try:
                return max(0, int(value.strip()))
            except ValueError:
                return 0
    return 0


class RtspClient:
    """一条 RTSP/TCP 连接上的会话。"""

    def __init__(self, address: str, port: int = 7000, timeout: float = 5.0) -> None:
        """记录对端地址、端口与超时；连接在 connect() 里建立。"""
        self.address = address
        self.port = port
        self.timeout = timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._cseq = 0

    def _next_cseq(self) -> int:
        """返回下一个自增的 CSeq。"""
        self._cseq += 1
        return self._cseq

    async def connect(self) -> None:
        """建立到对端的 TCP 连接。"""
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.address, self.port), timeout=self.timeout
        )

    async def request(self, req: RtspRequest) -> RtspResponse:
        """发送一条 RTSP 请求并解析响应。"""
        if self._writer is None or self._reader is None:
            raise RuntimeError("尚未连接")
        headers = dict(req.headers)
        cseq = int(headers["CSeq"]) if "CSeq" in headers else self._next_cseq()
        headers["CSeq"] = str(cseq)
        headers.setdefault("User-Agent", "AirPlay/550.10")
        headers["Content-Length"] = str(len(req.body))

        payload = build_request_line(req.method, req.url, cseq)
        for key, value in headers.items():
            if key.lower() == "cseq":
                continue  # CSeq 已由请求行块写过一次，不能重复
            payload += f"{key}: {value}\r\n".encode("utf-8")
        payload += b"\r\n" + req.body

        self._writer.write(payload)
        await self._drain()

        head = await asyncio.wait_for(
            self._reader.readuntil(b"\r\n\r\n"), timeout=self.timeout
        )
        # 响应正文长度看**响应**的 Content-Length，而不是请求的
        length = content_length(head)
        body = b""
        if length:
            body = await asyncio.wait_for(
                self._reader.readexactly(length), timeout=self.timeout
            )
        response = parse_response(head + body)
        LOGGER.debug("%s -> %s", req.method, response.status)
        return response

    def _live_url(self) -> str:
        """返回会话用的 RTSP URL。

        端口必须写出来：省略端口等于用默认的 554，而 AirPlay 的 RTSP 在 7000，
        真电视会直接拒绝这个请求。
        """
        return f"rtsp://{self.address}:{self.port}/live"

    async def announce(self, headers: dict[str, str], body: bytes) -> RtspResponse:
        """发送 ANNOUNCE 请求。"""
        return await self.request(
            RtspRequest("ANNOUNCE", self._live_url(), headers, body)
        )

    async def setup(self, url: str, headers: dict[str, str]) -> RtspResponse:
        """发送 SETUP 请求。"""
        return await self.request(RtspRequest("SETUP", url, headers, b""))

    async def record(self, headers: dict[str, str], body: bytes) -> RtspResponse:
        """发送 RECORD 请求。"""
        return await self.request(
            RtspRequest("RECORD", self._live_url(), headers, body)
        )

    async def flush(self, headers: dict[str, str]) -> RtspResponse:
        """发送 FLUSH 请求。"""
        return await self.request(
            RtspRequest("FLUSH", self._live_url(), headers, b"")
        )

    async def send_interleaved(self, channel: int, payload: bytes) -> None:
        """按 RTSP interleaved 格式发送一帧数据（$ + 通道 + 2 字节长度 + 负载）。"""
        if self._writer is None:
            raise RuntimeError("尚未连接")
        if len(payload) > MAX_INTERLEAVED_PAYLOAD:
            raise ValueError(
                f"单帧 {len(payload)} 字节超过 interleaved 上限 "
                f"{MAX_INTERLEAVED_PAYLOAD} 字节"
            )
        frame = b"$" + bytes([channel]) + struct.pack(">H", len(payload)) + payload
        self._writer.write(frame)
        await self._drain()

    async def _drain(self) -> None:
        """把写缓冲刷出去，并给写路径加上超时。

        读路径的 readuntil 早就包了 wait_for，写路径却没有：对端一旦停止读，
        TCP 发送缓冲填满，drain() 会**一直**挂着 —— 会话既发不出下一帧，也
        退不出去（stop() 关不掉它）。写路径必须和读路径一样有上界。
        """
        if self._writer is None:
            raise RuntimeError("尚未连接")
        try:
            await asyncio.wait_for(self._writer.drain(), timeout=self.timeout)
        except TimeoutError as exc:
            # 写不动了：强制断开，别让关闭阶段卡在「把缓冲刷出去」上。
            try:
                self._writer.transport.abort()
            except Exception:  # noqa: BLE001 - 强制断开失败不影响主流程
                LOGGER.debug("强制断开 RTSP 连接时出错", exc_info=True)
            raise TimeoutError(f"写入 RTSP 数据超时（{self.timeout} 秒）") from exc

    async def close(self) -> None:
        """关闭连接并释放读写端。"""
        if self._writer is not None:
            self._writer.close()
            try:
                # 关闭也可能卡住：缓冲里的数据送不出去时，等连接真正关闭会
                # 一直等下去。给它一个上界，close() 必须能返回。
                await asyncio.wait_for(self._writer.wait_closed(), timeout=self.timeout)
            except Exception:  # noqa: BLE001 - 关闭失败不影响主流程
                LOGGER.debug("关闭 RTSP 连接时出错", exc_info=True)
        self._reader = None
        self._writer = None
