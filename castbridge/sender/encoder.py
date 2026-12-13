"""编码器探测与 FFmpeg 命令行构建。"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

ENCODER_CANDIDATES = ("h264_qsv", "h264_nvenc", "h264_mf", "libx264")

# 各编码器的低延迟参数 —— 不能对所有编码器统一塞 -tune zerolatency：
# h264_nvenc 只认 hq/ll/ull/lossless，填 zerolatency 会让 FFmpeg 直接报错退出；
# h264_mf 根本没有 tune 选项。
_LOW_LATENCY_FLAGS = {
    "h264_qsv": ["-tune", "zerolatency"],
    "h264_nvenc": ["-preset", "p1", "-tune", "ll"],
    "h264_mf": [],
    "libx264": ["-preset", "ultrafast", "-tune", "zerolatency"],
}


@dataclass(frozen=True)
class EncodeParams:
    """编码参数。"""

    width: int
    height: int
    fps: int
    bitrate_kbps: int
    encoder: str


def parse_encoder_list(text: str) -> list[str]:
    """从 `ffmpeg -encoders` 的输出里挑出可用的候选编码器，保持候选顺序。"""
    available: list[str] = []
    for name in ENCODER_CANDIDATES:
        if name == "libx264":
            # libx264 是几乎所有 FFmpeg 构建都带的兜底编码器，直接算可用
            available.append(name)
            continue
        if f" {name} " in text:
            available.append(name)
    return available


def probe_encoders(ffmpeg: str = "ffmpeg") -> list[str]:
    """返回本机实际可用的编码器，按候选优先级排列。

    注意：这里只能看出 FFmpeg **构建**支持哪些编码器，看不出显卡驱动是否真的
    能用（例如本机 h264_nvenc 出现在 `-encoders` 里，但驱动版本不够，运行时会失败），
    调用方要准备好回退。
    """
    if shutil.which(ffmpeg) is None:
        LOGGER.warning("找不到 ffmpeg：%s", ffmpeg)
        return []
    try:
        result = subprocess.run(
            [ffmpeg, "-hide_banner", "-encoders"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        LOGGER.exception("调用 ffmpeg 失败")
        return []
    return parse_encoder_list(result.stdout)


def build_encode_command(params: EncodeParams, ffmpeg: str = "ffmpeg") -> list[str]:
    """构造把原始帧编码成 FLV(H.264) 的 FFmpeg 命令行。"""
    if params.encoder not in ENCODER_CANDIDATES:
        raise ValueError(f"未知编码器 {params.encoder!r}，候选：{ENCODER_CANDIDATES}")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgra",
        "-s",
        f"{params.width}x{params.height}",
        "-r",
        str(params.fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        params.encoder,
    ]
    command += _LOW_LATENCY_FLAGS[params.encoder]
    command += [
        "-bf",
        "0",
        "-g",
        str(params.fps),
        "-b:v",
        f"{params.bitrate_kbps}k",
        "-maxrate",
        f"{params.bitrate_kbps}k",
        "-bufsize",
        f"{params.bitrate_kbps * 2}k",
        "-pix_fmt",
        "yuv420p",
        "-f",
        "flv",
        "pipe:1",
    ]
    return command


def build_capture_command(
    params: EncodeParams, backend: str, ffmpeg: str = "ffmpeg"
) -> list[str]:
    """构造采集到原始像素的 FFmpeg 命令行（仅 GDI 后端用）。"""
    if backend != "gdi":
        raise ValueError(f"只有 gdi 后端用 FFmpeg 采集，收到 {backend!r}")
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "gdigrab",
        "-framerate",
        str(params.fps),
        "-i",
        "desktop",
        "-pix_fmt",
        "bgra",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
