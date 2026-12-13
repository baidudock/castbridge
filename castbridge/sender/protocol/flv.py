# SPDX-License-Identifier: MIT
#
# 本文件改编自 MirrorBridge (https://github.com/draczer01/mirrorbridge) 的
# mirrorbridge/mirror/flv.py。
#
# 原文件许可声明（MIT License）：
#
# Copyright (c) 2026 MirrorBridge contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# 改编内容：模块路径与包结构、模块与函数 docstring 译为中文、
# Optional[X] 标注改为 X | None、VideoTag 改为 @dataclass(frozen=True)、
# 补充测试与使用说明。
"""FLV 容器的读写。

AirPlay 镜像的视频不是裸 H.264，而是包在 FLV 里：每个 tag 自带长度，帧到齐即可用，
不用等下一帧来判定边界。tag 还带毫秒时间戳、关键帧标志，开头处带 FFmpeg 写出的 avcC。

布局（Adobe FLV 10.1, E.4）：9 字节头 "FLV" 01 flags offset，随后每个 tag 为
PreviousTagSize(u32) + type(8 音频 / 9 视频 / 18 脚本) + data size(u24) +
timestamp(u24 + 高位字节) + stream id(u24) + data。
视频 tag 的 data 以帧类型与 codec(7=AVC) 开头，再是 AVCPacketType
(0=avcC, 1=NAL 单元, 2=序列结束) 与 composition time offset(SI24, 毫秒)。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

TAG_VIDEO = 9
CODEC_AVC = 7
CONFIG, FRAME, END = "config", "frame", "end"
_ENHANCED_KINDS = {0: CONFIG, 1: FRAME, 2: END, 3: FRAME}


class FlvError(ValueError):
    """流不是带 H.264 的 FLV。"""


@dataclass(frozen=True)
class VideoTag:
    """一个已解出的视频 tag。"""

    kind: str
    dts_ms: int
    pts_ms: int
    keyframe: bool
    data: bytes


def _si24(data: bytes) -> int:
    value = int.from_bytes(data, "big")
    return value - (1 << 24) if value & 0x800000 else value


def _pts(timestamp: int, cts: bytes) -> int:
    """由 dts 与合成时间偏移算出 pts；算出来的负数一律夹到 0。

    FLV 里只有合成时间偏移是有符号的（24 位），时间戳本身是无符号的。
    偏移大到把 pts 推成负数时，负的显示时刻既没有意义也没有地方能表示 ——
    夹到 0 才不会把负数一路带到下游的时间戳字段里。
    """
    value = timestamp + _si24(cts)
    return value if value > 0 else 0


def _video_tag(data: bytes, timestamp: int) -> VideoTag | None:
    first = data[0]
    if first & 0x80:
        keyframe = (first >> 4) & 0x07 == 1
        packet = first & 0x0F
        if data[1:5] != b"avc1":
            raise FlvError(f"FFmpeg 发来的是 {bytes(data[1:5])!r}，不是 H.264")
        kind = _ENHANCED_KINDS.get(packet)
        if kind is None:
            return None
        if packet == 1:
            return VideoTag(kind, timestamp, _pts(timestamp, data[5:8]), keyframe, data[8:])
        return VideoTag(kind, timestamp, timestamp, keyframe, data[5:])
    if first & 0x0F != CODEC_AVC:
        raise FlvError(f"FLV 视频 codec 是 {first & 0x0F}，不是 H.264")
    if len(data) < 5:
        return None
    keyframe = first >> 4 == 1
    kind = {0: CONFIG, 1: FRAME, 2: END}.get(data[1])
    if kind is None:
        return None
    return VideoTag(kind, timestamp, _pts(timestamp, data[2:5]), keyframe, data[5:])


class FlvReader:
    """喂入字节流，每凑齐一个 tag 就返回。"""

    def __init__(self) -> None:
        """创建一个空的读取器。"""
        self._buf = bytearray()
        self._header_done = False
        self.tags = 0

    def feed(self, chunk: bytes) -> list[VideoTag]:
        """喂入字节流，每凑齐一个 tag 就返回。"""
        self._buf += chunk
        out: list[VideoTag] = []
        buf = self._buf
        pos = 0
        if not self._header_done:
            if len(buf) < 9:
                return out
            if buf[:3] != b"FLV":
                raise FlvError("流没有以 FLV 头开始")
            pos = struct.unpack_from(">I", buf, 5)[0] + 4
            if len(buf) < pos:
                return out
            self._header_done = True
        while len(buf) - pos >= 11:
            kind = buf[pos] & 0x1F
            size = int.from_bytes(buf[pos + 1 : pos + 4], "big")
            if len(buf) - pos < 11 + size + 4:
                break
            # FLV 的时间戳是**无符号**的：24 位低字节 + 1 字节高位扩展，
            # 合起来是 32 位无符号毫秒。曾按有符号处理，超过 2**31 毫秒
            # （约 24.85 天）就被当成负数，一路带到发送热路径上炸掉。
            timestamp = int.from_bytes(buf[pos + 4 : pos + 7], "big") | (buf[pos + 7] << 24)
            data = bytes(buf[pos + 11 : pos + 11 + size])
            pos += 11 + size + 4
            self.tags += 1
            if kind == TAG_VIDEO and data:
                tag = _video_tag(data, timestamp)
                if tag is not None:
                    out.append(tag)
        if pos:
            del buf[:pos]
        return out


def write_header() -> bytes:
    """只有视频轨的 FLV 头。"""
    return b"FLV\x01\x01" + struct.pack(">I", 9) + struct.pack(">I", 0)


def write_video_tag(
    kind: str, timestamp_ms: int, data: bytes, keyframe: bool = False, cts_ms: int = 0
) -> bytes:
    """一个 AVC 视频 tag 及其 PreviousTagSize。"""
    packet = {CONFIG: 0, FRAME: 1, END: 2}[kind]
    # 视频 tag 首字节 = 帧类型(高 4 位) | codec id(低 4 位)。序列结束包
    # （AVCVideoPacketType=2）按 FLV 规范要用帧类型 1，实测 FFmpeg 写出来的
    # 也是 0x17；当成帧间帧（0x27）会让一部分解复用器不认这个 tag。
    frame_type = 0x10 if (keyframe or kind in (CONFIG, END)) else 0x20
    body = bytes([frame_type | CODEC_AVC, packet])
    body += (cts_ms & 0xFFFFFF).to_bytes(3, "big") + data
    ts = timestamp_ms & 0xFFFFFFFF
    header = bytes([TAG_VIDEO]) + len(body).to_bytes(3, "big") + (ts & 0xFFFFFF).to_bytes(3, "big")
    header += bytes([ts >> 24]) + b"\x00\x00\x00"
    return header + body + struct.pack(">I", 11 + len(body))
