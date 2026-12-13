"""屏幕采集后端：WGC → DXGI → GDI 三级降级。

本机 FFmpeg 没有 ddagrab 与 gfxcapture，所以 DXGI 走 dxcam，WGC 走 windows-capture，
GDI 走 FFmpeg 的 gdigrab 子进程。
"""

from __future__ import annotations

import subprocess
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

BACKEND_NAMES = ("wgc", "dxgi", "gdi")


@dataclass(frozen=True)
class CaptureFrame:
    """一帧屏幕画面。"""

    width: int
    height: int
    timestamp_ms: int
    pixels: bytes


class CaptureBackend(ABC):
    """采集后端的公共接口。"""

    name: str = ""

    def start(self) -> None:
        """开始采集。"""

    @abstractmethod
    def grab(self) -> CaptureFrame | None:
        """取一帧，没有新帧时返回 None。"""

    def stop(self) -> None:
        """停止采集并释放资源。"""


class WgcBackend(CaptureBackend):
    """Windows Graphics Capture 后端。

    windows-capture 2.x 的用法：构造 WindowsCapture → 注册 on_frame_arrived /
    on_closed 回调 → start_free_threaded() 起线程。回调拿到的 Frame 里，
    像素在 frame.frame_buffer（numpy 的 BGRA 数组）。
    """

    name = "wgc"

    def __init__(self, monitor_index: int = 0) -> None:
        """记录要采集的显示器序号。"""
        self.monitor_index = monitor_index
        self._capture = None
        self._control = None
        self._frame: CaptureFrame | None = None
        self._lock = threading.Lock()

    def start(self) -> None:
        """启动 WGC 采集线程。"""
        from windows_capture import WindowsCapture

        capture = WindowsCapture(
            # windows-capture 2.x 的 monitor_index 是**1 基**的（传 0 会抛
            # "The monitor index must be greater than zero"），
            # 而本项目的 monitor_index 统一是 0 基，这里做一次转换。
            cursor_capture=True,
            monitor_index=self.monitor_index + 1,
        )

        def on_frame_arrived(frame, capture_control) -> None:
            # frame.frame_buffer 是映射内存的零拷贝视图，回调返回后就被释放，
            # 所以必须立刻拷走。
            buffer = frame.frame_buffer
            with self._lock:
                self._frame = CaptureFrame(
                    width=frame.width,
                    height=frame.height,
                    timestamp_ms=int(time.monotonic() * 1000),
                    pixels=buffer.tobytes(),
                )

        def on_closed() -> None:
            return None

        # windows-capture 2.x 的 event() 按**回调函数名**分派：名字必须正好是
        # on_frame_arrived / on_closed，名字不对它会抛 ValueError。
        capture.event(on_frame_arrived)
        capture.event(on_closed)
        self._capture = capture
        self._control = capture.start_free_threaded()

    def grab(self) -> CaptureFrame | None:
        """取最近一帧；没有新帧时返回 None。"""
        with self._lock:
            frame = self._frame
            self._frame = None
        return frame

    def stop(self) -> None:
        """停止采集并释放资源。"""
        if self._control is not None:
            try:
                self._control.stop()
            except Exception:  # noqa: BLE001 - 释放失败不影响主流程
                LOGGER.debug("停止 WGC 采集时出错", exc_info=True)
        self._control = None
        self._capture = None
        with self._lock:
            self._frame = None


class DxgiBackend(CaptureBackend):
    """DXGI Desktop Duplication 后端。"""

    name = "dxgi"

    def __init__(self, monitor_index: int = 0) -> None:
        """记录要采集的显示器序号。"""
        self.monitor_index = monitor_index
        self._camera = None

    def start(self) -> None:
        """启动 DXGI 桌面复制采集。"""
        import dxcam

        # dxcam 0.3 的参数是 device_idx（不是 device_id），而且必须显式要 BGRA：
        # 默认的 RGB 只有 3 字节/像素，而编码器输入按 BGRA 声明。
        self._camera = dxcam.create(
            device_idx=0, output_idx=self.monitor_index, output_color="BGRA"
        )

    def grab(self) -> CaptureFrame | None:
        if self._camera is None:
            return None
        array = self._camera.grab()
        if array is None:
            return None
        return CaptureFrame(
            width=array.shape[1],
            height=array.shape[0],
            timestamp_ms=int(time.monotonic() * 1000),
            pixels=array.tobytes(),
        )

    def stop(self) -> None:
        if self._camera is not None:
            try:
                self._camera.release()
            except Exception:  # noqa: BLE001 - 释放失败不影响主流程
                LOGGER.debug("释放 dxcam 失败", exc_info=True)
        self._camera = None


class GdiBackend(CaptureBackend):
    """FFmpeg gdigrab 子进程后端。"""

    name = "gdi"

    def __init__(self, width: int = 1920, height: int = 1080, fps: int = 60) -> None:
        """记录采集分辨率与帧率。"""
        self.width = width
        self.height = height
        self.fps = fps
        self._process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        """拉起 FFmpeg gdigrab 子进程采集桌面。"""
        from castbridge.sender.encoder import EncodeParams, build_capture_command

        params = EncodeParams(
            width=self.width, height=self.height, fps=self.fps, bitrate_kbps=0,
            encoder="libx264",
        )
        self._process = subprocess.Popen(
            build_capture_command(params, "gdi"),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )

    def grab(self) -> CaptureFrame | None:
        if self._process is None or self._process.stdout is None:
            return None
        size = self.width * self.height * 4
        data = self._process.stdout.read(size)
        if not data or len(data) < size:
            return None
        return CaptureFrame(
            width=self.width,
            height=self.height,
            timestamp_ms=int(time.monotonic() * 1000),
            pixels=data,
        )

    def stop(self) -> None:
        if self._process is not None:
            self._process.kill()
            self._process.wait(timeout=5)
            self._process = None


def select_backend(preferred: str | None = None) -> CaptureBackend:
    """选择采集后端。preferred 为 None 时按 WGC → DXGI → GDI 降级。"""
    if preferred is not None and preferred not in BACKEND_NAMES:
        raise ValueError(f"未知采集后端 {preferred!r}，可选：{BACKEND_NAMES}")
    order = (preferred,) if preferred is not None else BACKEND_NAMES
    for name in order:
        backend = {"wgc": WgcBackend, "dxgi": DxgiBackend, "gdi": GdiBackend}[name]()
        try:
            backend.start()
        except Exception:  # noqa: BLE001 - 换下一个后端
            LOGGER.warning("采集后端 %s 不可用，尝试下一个", name, exc_info=True)
            continue
        LOGGER.info("使用采集后端 %s", name)
        return backend
    raise RuntimeError("没有可用的屏幕采集后端")
