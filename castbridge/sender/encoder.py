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
    """从 `ffmpeg -encoders` 的输出里挑出构建里有的候选编码器，保持候选顺序。"""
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
    """返回本机**真正能跑起来**的候选编码器，按候选优先级排列。

    只看 `ffmpeg -encoders` 只能看出 FFmpeg **构建**支持哪些编码器，看不出显卡驱动
    是否真的能用（例如本机 h264_nvenc 出现在 `-encoders` 里，但驱动版本不够，运行期
    必然失败）。所以这里对每个候选都真实编码一帧，失败的直接剔除。
    """
    if shutil.which(ffmpeg) is None:
        LOGGER.warning("找不到 ffmpeg：%s", ffmpeg)
        return []
    try:
        result = _run_ffmpeg([ffmpeg, "-hide_banner", "-encoders"])
    except (OSError, subprocess.SubprocessError):
        LOGGER.exception("调用 ffmpeg 失败")
        return []
    candidates = parse_encoder_list(result.stdout.decode("utf-8", "replace"))
    return [name for name in candidates if _encoder_can_start(ffmpeg, name)]


def _run_ffmpeg(
    command: list[str], timeout: int = 20, input_bytes: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    """执行一条 FFmpeg 命令并返回结果。

    走字节模式：要往 stdin 喂原始像素时，文本模式会拒绝 bytes 输入。
    """
    return subprocess.run(
        command,
        input=input_bytes,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _encoder_can_start(ffmpeg: str, encoder: str) -> bool:
    """真实编码一帧，判断该编码器在这台机器上是否真的可用。

    用 rawvideo 喂一帧 64x64 的黑图，不依赖 lavfi 滤镜，任何 FFmpeg 构建都跑得起来。
    """
    frame = b"\x00" * (64 * 64 * 4)
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgra",
        "-s",
        "64x64",
        "-r",
        "1",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-c:v",
        encoder,
        "-f",
        "null",
        "-",
    ]
    try:
        result = _run_ffmpeg(command, input_bytes=frame)
    except (OSError, subprocess.SubprocessError):
        LOGGER.debug("编码器 %s 启动失败", encoder, exc_info=True)
        return False
    if result.returncode != 0:
        LOGGER.info("编码器 %s 在本机不可用（运行期失败）", encoder)
        return False
    return True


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
    params: EncodeParams,
    backend: str,
    ffmpeg: str = "ffmpeg",
    offset_x: int = 0,
    offset_y: int = 0,
) -> list[str]:
    """构造采集到原始像素的 FFmpeg 命令行（仅 GDI 后端用）。

    ``offset_x`` / ``offset_y`` 是裁剪原点在**虚拟桌面**里的像素坐标，用来选第二块
    显示器：gdigrab 抓的是整个虚拟桌面，``-video_size`` 只是从原点裁一块出来。
    """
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
        # 必须钉死帧尺寸：gdigrab 默认输出整个虚拟桌面（本机是 3840x1080），
        # 而 GdiBackend.grab() 按 width*height*4 读固定长度，尺寸对不上就永久错位。
        # 注意 -video_size 是 1:1 **裁剪**而不是缩放：它不能放大，
        # 请求尺寸超过虚拟桌面时 FFmpeg 会直接报错退出。
        "-video_size",
        f"{params.width}x{params.height}",
        "-offset_x",
        str(offset_x),
        "-offset_y",
        str(offset_y),
        "-i",
        "desktop",
        "-pix_fmt",
        "bgra",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
