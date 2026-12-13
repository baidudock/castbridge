"""把编码器的 FLV 字节流变成 AirPlay 镜像要的视频包。

编码器（FFmpeg）吐出来的是 FLV。FLV 视频 tag 的负载本身就是 AirPlay 镜像要的
AVCC 格式（4 字节长度前缀的 NAL 序列），所以这里要做的只是把 FLV 的外皮拆掉：
开头那个 config tag 给出 avcC（里面有 SPS/PPS），之后的每个 frame tag 就是一帧。

视频包的形态参考 MirrorBridge（MIT，https://github.com/draczer01/mirrorbridge）
的镜像视频包：128 字节头 + 负载。头的字段依次是负载长度(u32 LE)、类型、标志、
子类型、时间戳、宽高（各 4 字节 float32 LE），其余是保留区。类型 1 是 codec 包
（负载是 avcC），类型 0 是数据包（负载是 AVCC 序列），标志的 0x10 位表示关键帧。

本文件是全新实现，没有复制 MirrorBridge 的代码；上面的链接只是说明线格式的来源。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from castbridge.sender.protocol.flv import FlvReader
from castbridge.sender.protocol.rtsp import MAX_INTERLEAVED_PAYLOAD

VIDEO_HEADER_SIZE = 128
KIND_DATA = 0
KIND_CODEC = 1
SUBTYPE_H264 = b"\x16\x01"
FLAG_KEYFRAME = 0x10

# 密封一帧要多出 24 字节：8 字节计数器前缀（SealedFrame.to_bytes 里的
# struct.pack(">Q", counter)）+ 16 字节 ChaCha20-Poly1305 tag。
SEALED_OVERHEAD = 24

# 一个视频包最多能有多大：RTSP interleaved 的长度字段是 16 位（65535 字节），
# 密封还要占 SEALED_OVERHEAD 字节。真实分辨率下这个上限一定会被碰到 ——
# 实测 1080p@60fps/15Mbps 的关键帧最大 982,033 字节、单 NAL 最大 130,370 字节。
MAX_VIDEO_PACKET_SIZE = MAX_INTERLEAVED_PAYLOAD - SEALED_OVERHEAD


@dataclass(frozen=True)
class MirrorFrame:
    """一个待发送的视频包的内容。"""

    kind: str
    payload: bytes
    keyframe: bool
    timestamp_ms: int


class FrameSource:
    """把编码器的 FLV 字节流拆成一个个视频包。"""

    def __init__(self) -> None:
        """创建一个空的帧源。"""
        self._reader = FlvReader()

    def feed(self, chunk: bytes) -> list[MirrorFrame]:
        """喂入编码器吐出的字节，返回这批凑齐的视频包。"""
        frames: list[MirrorFrame] = []
        for tag in self._reader.feed(chunk):
            if tag.kind == "config":
                frames.append(MirrorFrame("codec", tag.data, True, tag.pts_ms))
            elif tag.kind == "frame":
                frames.append(MirrorFrame("frame", tag.data, tag.keyframe, tag.pts_ms))
        return frames


def build_video_packet(frame: MirrorFrame, width: int, height: int) -> bytes:
    """把一个视频包封成 128 字节头 + 负载。"""
    header = bytearray(VIDEO_HEADER_SIZE)
    struct.pack_into("<I", header, 0, len(frame.payload))
    header[4] = KIND_CODEC if frame.kind == "codec" else KIND_DATA
    header[5] = FLAG_KEYFRAME if frame.keyframe else 0
    header[6:8] = SUBTYPE_H264
    # 时间戳字段是无符号 64 位：万一上游递来个负数，也要能写进去 ——
    # 不能让 struct 抛一个英文的 struct.error 把发送热路径打断。
    struct.pack_into("<Q", header, 8, frame.timestamp_ms & 0xFFFFFFFFFFFFFFFF)
    struct.pack_into("<ff", header, 16, float(width), float(height))
    return bytes(header) + frame.payload


def split_packet(packet: bytes, max_size: int = MAX_VIDEO_PACKET_SIZE) -> list[bytes]:
    """把一个视频包切成能塞进 RTSP interleaved 的若干块。

    切分只发生在**整包字节流**上：接收方先读 128 字节的头（偏移 0 是逻辑负载的
    总长度），再按总长度把后续字节攒齐 —— 与真机「独立视频连接」上的读法一致。
    """
    if max_size <= VIDEO_HEADER_SIZE:
        raise ValueError(
            f"单块上限 {max_size} 字节连 {VIDEO_HEADER_SIZE} 字节的头都装不下"
        )
    if len(packet) <= max_size:
        return [packet]
    return [
        packet[start : start + max_size]
        for start in range(0, len(packet), max_size)
    ]


class VideoStream:
    """把编码器的字节流变成可以直接送进会话的视频包。"""

    def __init__(self, width: int, height: int) -> None:
        """记录画面尺寸。"""
        self.width = width
        self.height = height
        self._source = FrameSource()

    def feed(self, chunk: bytes) -> list[bytes]:
        """喂入编码器吐出的字节，返回这批可以送出的视频包字节块。

        一个视频包超过 RTSP interleaved 的上限时会被切成多块 —— 接收方按 128 字节
        头里的逻辑负载总长度重新拼回去。
        """
        blocks: list[bytes] = []
        for frame in self._source.feed(chunk):
            blocks.extend(
                split_packet(build_video_packet(frame, self.width, self.height))
            )
        return blocks
