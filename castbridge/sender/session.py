"""发送端会话编排：RTSP 会话 + 帧密封 + 推送。"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from castbridge.core.config import Settings
from castbridge.core.discovery import AirPlayReceiver
from castbridge.core.logging import get_logger
from castbridge.sender.protocol.plist import dumps
from castbridge.sender.protocol.rtsp import MAX_INTERLEAVED_PAYLOAD, RtspClient
from castbridge.sender.protocol.seal import Sealer

LOGGER = get_logger(__name__)


@dataclass(frozen=True)
class SessionResult:
    """一次会话的结果。"""

    frames_sent: int = 0
    bytes_sent: int = 0
    seconds: float = 0.0
    stopped_reason: str = ""


class MirrorSession:
    """把加密后的帧推给接收端。

    帧的来源由外部注入（采集 + 编码管线），本类只负责会话与传输，便于端到端测试。
    """

    def __init__(
        self,
        receiver: AirPlayReceiver,
        settings: Settings,
        sealer: Sealer,
        client: RtspClient | None = None,
    ) -> None:
        """记录接收端、配置与密封器；连接在 setup() 里建立。"""
        self.receiver = receiver
        self.settings = settings
        self.sealer = sealer
        self.client = client or RtspClient(receiver.address, receiver.port)
        self._counter = 0
        self._stop = asyncio.Event()

    async def setup(self) -> None:
        """建立 RTSP 会话：ANNOUNCE → SETUP → RECORD。"""
        await self.client.connect()
        await self.client.announce(
            {
                "Content-Type": "application/x-apple-binary-plist",
                "x-apple-version": "1.0",
                "x-apple-client-name": "CastBridge",
                "x-apple-client-id": self.settings.device_name,
            },
            # ANNOUNCE 正文必须是真的二进制 plist —— Content-Type 声明的是
            # application/x-apple-binary-plist，空正文会让电视直接拒绝这次会话。
            dumps(
                {
                    "deviceID": self.settings.device_name,
                    "model": self.settings.device_name,
                    "srcvers": "170.16",
                    "vv": 1,
                    "sessionID": 1,
                    "location": 0,
                    "source-version": 1,
                }
            ),
        )
        await self.client.setup(
            f"rtsp://{self.receiver.address}:{self.receiver.port}/video",
            {
                "Transport": "RTP/AVP/TCP;unicast;interleaved=0-1",
                "Content-Type": "video/mp4",
            },
        )
        if self.settings.include_audio:
            await self.client.setup(
                f"rtsp://{self.receiver.address}:{self.receiver.port}/audio",
                {
                    "Transport": "RTP/AVP/TCP;unicast;interleaved=2-3",
                    "Content-Type": "audio/mpeg",
                },
            )
        await self.client.record({"Range": "npt=0.000-"}, b"")

    def _next_sealed(self, payload: bytes) -> tuple[int, bytes]:
        """用当前计数器密封一帧并推进计数器，返回 (计数器, 密封后的字节)。

        计数器必须严格单调递增且不得回绕 —— 同一密钥下重复用同一个计数器，会让
        两次密封产出完全相同的密文，构成 two-time-pad 泄露。
        """
        counter = self._counter
        self._counter += 1
        return counter, self.sealer.seal_raw(payload, counter)

    async def send_frame(self, payload: bytes) -> int:
        """密封并推送一帧，返回本次使用的计数器。"""
        counter, sealed = self._next_sealed(payload)
        # RTSP interleaved 的长度字段是 16 位，超了会在传输层抛一个泛化的
        # ValueError；这里提前拦下来，把真正的帧大小与上限说清楚。
        if len(sealed) > MAX_INTERLEAVED_PAYLOAD:
            raise ValueError(
                f"单帧 {len(sealed)} 字节超过 RTSP interleaved 上限 "
                f"{MAX_INTERLEAVED_PAYLOAD} 字节，发送方需要先分片"
            )
        await self.client.send_interleaved(0, sealed)
        return counter

    async def stop(self) -> None:
        """结束会话并关闭连接。"""
        self._stop.set()
        await self.client.close()

    async def run(
        self, max_frames: int | None = None, frame_payload: bytes = b""
    ) -> SessionResult:
        """跑一次会话；max_frames 为 None 时一直跑到 stop() 被调用。"""
        started = time.monotonic()
        frames = 0
        total_bytes = 0
        reason = "完成"
        try:
            # setup 也要在 try 里：握手失败时不能把连接漏在外面
            await self.setup()
            while not self._stop.is_set():
                if max_frames is not None and frames >= max_frames:
                    reason = "达到 max_frames"
                    break
                _counter, sealed = self._next_sealed(frame_payload)
                await self.client.send_interleaved(0, sealed)
                frames += 1
                total_bytes += len(sealed)
                await asyncio.sleep(1 / max(1, self.settings.fps))
        except asyncio.CancelledError:
            reason = "被取消"
            raise
        except Exception as exc:  # noqa: BLE001 - 记录后结束会话
            LOGGER.exception("会话异常结束")
            reason = f"异常：{exc}"
        finally:
            await self.client.close()
        return SessionResult(
            frames_sent=frames,
            bytes_sent=total_bytes,
            seconds=time.monotonic() - started,
            stopped_reason=reason,
        )
