"""屏幕采集后端：WGC → DXGI → GDI 三级降级。

本机 FFmpeg 没有 ddagrab 与 gfxcapture，所以 DXGI 走 dxcam，WGC 走 windows-capture，
GDI 走 FFmpeg 的 gdigrab 子进程。
"""

from __future__ import annotations

import os
import queue
import subprocess
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import IO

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
        if self._capture is not None:
            # 再 start() 一次会漏掉一个还在跑的采集线程与图形资源。
            raise RuntimeError("WGC 采集已经在运行，请先 stop()")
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
        if self._camera is not None:
            # 再 start() 一次会漏掉一个还在抓桌面的 DXGI 相机。
            raise RuntimeError("DXGI 采集已经在运行，请先 stop()")
        import dxcam

        # dxcam 0.3 的参数是 device_idx（不是 device_id），而且必须显式要 BGRA：
        # 默认的 RGB 只有 3 字节/像素，而编码器输入按 BGRA 声明。
        self._camera = dxcam.create(
            device_idx=0, output_idx=self.monitor_index, output_color="BGRA"
        )

    def grab(self) -> CaptureFrame | None:
        """抓取一帧；桌面没有变化时返回 None。"""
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
        """释放 dxcam 相机。"""
        if self._camera is not None:
            try:
                self._camera.release()
            except Exception:  # noqa: BLE001 - 释放失败不影响主流程
                LOGGER.debug("释放 dxcam 失败", exc_info=True)
        self._camera = None


class GdiBackend(CaptureBackend):
    """FFmpeg gdigrab 子进程后端。

    gdigrab 抓的是**整个虚拟桌面**，``-video_size`` 只是从 ``-offset_x/-offset_y``
    指定的原点开始裁一块 ``width x height`` 的区域 —— 它是 1:1 **裁剪**而不是缩放，
    也不能放大：请求尺寸超过虚拟桌面时 FFmpeg 会直接报错退出。

    帧由后台线程从管道读出来放进有界队列：主线程的 ``grab()`` 不直接读管道，
    否则 FFmpeg 一卡住，发送会话就再也退不出来。队列满了丢最旧的帧 —— 迟到的画面
    对实时投屏没有价值，但不能让它把采集端堵死。
    """

    name = "gdi"

    def __init__(
        self,
        width: int = 1920,
        height: int = 1080,
        fps: int = 60,
        offset_x: int = 0,
        offset_y: int = 0,
        queue_size: int = 4,
        read_timeout: float = 2.0,
        startup_timeout: float = 5.0,
    ) -> None:
        """记录采集分辨率、帧率、裁剪原点与队列参数。"""
        self.width = width
        self.height = height
        self.fps = fps
        self.offset_x = offset_x
        self.offset_y = offset_y
        self.queue_size = queue_size
        self.read_timeout = read_timeout
        self.startup_timeout = startup_timeout
        self._process: subprocess.Popen[bytes] | None = None
        self._frames: queue.Queue[bytes] = queue.Queue(maxsize=max(1, queue_size))
        self._reader: threading.Thread | None = None
        self._stderr: IO[bytes] | None = None
        self._error: str | None = None

    @property
    def pending_frames(self) -> int:
        """当前排队等待发送的帧数。"""
        return self._frames.qsize()

    def start(self) -> None:
        """拉起 FFmpeg gdigrab 子进程采集桌面，并在后台线程读取帧。"""
        if self._process is not None:
            # 再 start() 一次会漏掉一个还在采屏的 FFmpeg 进程（外加它的管道
            # 与读取线程）。任何重试逻辑都得先 stop()。
            raise RuntimeError("GDI 采集已经在运行，请先 stop()")
        from castbridge.sender.encoder import EncodeParams, build_capture_command

        params = EncodeParams(
            width=self.width, height=self.height, fps=self.fps, bitrate_kbps=0,
            encoder="libx264",
        )
        # stderr 必须留下来：FFmpeg 启动失败时（比如请求尺寸超过虚拟桌面），
        # 唯一的线索就在这里，丢进 DEVNULL 就只剩"没帧"这种没法定位的现象。
        self._stderr = tempfile.TemporaryFile()
        self._frames = queue.Queue(maxsize=max(1, self.queue_size))
        self._error = None
        self._process = subprocess.Popen(
            build_capture_command(
                params,
                "gdi",
                offset_x=self.offset_x,
                offset_y=self.offset_y,
            ),
            stdout=subprocess.PIPE,
            stderr=self._stderr,
        )
        self._reader = threading.Thread(
            target=self._read_loop, name="castbridge-gdi-reader", daemon=True
        )
        self._reader.start()
        self._wait_startup()

    def grab(self) -> CaptureFrame | None:
        """取一帧；采集进程已经死掉时抛 RuntimeError。"""
        if self._process is None:
            return None
        self._raise_if_failed()
        try:
            data = self._frames.get(timeout=self.read_timeout)
        except queue.Empty:
            self._raise_if_failed()
            return None
        return CaptureFrame(
            width=self.width,
            height=self.height,
            timestamp_ms=int(time.monotonic() * 1000),
            pixels=data,
        )

    def stop(self) -> None:
        """停止采集：结束子进程、回收读取线程并释放 stderr 临时文件。"""
        process, self._process = self._process, None
        reader, self._reader = self._reader, None
        if process is not None:
            try:
                process.kill()
            except OSError:
                pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                LOGGER.warning("gdigrab 子进程没有按时退出")
            if process.stdout is not None:
                try:
                    process.stdout.close()
                except OSError:
                    pass
        if reader is not None and reader.is_alive():
            reader.join(timeout=2)
        stderr, self._stderr = self._stderr, None
        if stderr is not None:
            try:
                stderr.close()
            except OSError:
                pass

    def _read_loop(self) -> None:
        """后台线程：不停地从管道读固定长度的帧，放进有界队列。"""
        process = self._process
        if process is None or process.stdout is None:
            return
        size = self.width * self.height * 4
        try:
            while True:
                data = process.stdout.read(size)
                if not data or len(data) < size:
                    break
                self._push(data)
        except (OSError, ValueError):
            pass
        finally:
            if self._error is None:
                self._error = self._describe_exit(process)

    def _push(self, data: bytes) -> None:
        """把一帧放进队列；队列满了就丢最旧的一帧。"""
        try:
            self._frames.put_nowait(data)
        except queue.Full:
            try:
                self._frames.get_nowait()
                self._frames.put_nowait(data)
            except (queue.Empty, queue.Full):
                pass

    def _wait_startup(self) -> None:
        """等第一帧到货或子进程死掉，确认这次采集真的起来了。

        FFmpeg 启动失败是**立刻**退出的（例如请求尺寸超过虚拟桌面），必须在这里
        就把错误抛出去，采集后端的降级链才兜得住这种失败。

        进程活着却一帧都没出，同样算失败：静默返回会让上层以为采集正常，
        接着投出去一路黑屏，而且没有任何报错可查。
        """
        process = self._process
        if process is None:
            return
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(self._describe_exit(process))
            if not self._frames.empty():
                return
            time.sleep(0.02)
        raise RuntimeError(
            f"gdigrab 采集在 {self.startup_timeout} 秒内没有产出任何帧：{self._stderr_tail()}"
        )

    def _raise_if_failed(self) -> None:
        """采集子进程已经死掉时抛出 RuntimeError，带上退出码与 stderr 尾巴。"""
        process = self._process
        if process is None:
            return
        if process.poll() is None and self._error is None:
            return
        raise RuntimeError(self._error or self._describe_exit(process))

    def _describe_exit(self, process: subprocess.Popen[bytes]) -> str:
        """描述采集子进程的退出情况：退出码 + stderr 尾巴。"""
        code = process.poll()
        if code is None:
            # 进程还没被回收时 poll() 拿不到退出码。同一次故障在 start() 与
            # grab() 两条路径上给出两个不同的退出码会把排障带偏，这里等它真的
            # 退出（最多 2 秒）再取。
            try:
                code = process.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                return f"gdigrab 采集进程仍在运行但已停止出帧：{self._stderr_tail()}"
        return f"gdigrab 采集进程已退出（退出码 {code}）：{self._stderr_tail()}"

    def _stderr_tail(self, limit: int = 500) -> str:
        """取 FFmpeg 的 stderr 尾部，用来定位启动失败的原因。"""
        stderr = self._stderr
        if stderr is None:
            return ""
        try:
            stderr.seek(0, os.SEEK_END)
            size = stderr.tell()
            stderr.seek(max(0, size - limit))
            data = stderr.read()
        except (OSError, ValueError):
            return ""
        return data.decode("utf-8", "replace").strip()


def select_backend(
    preferred: str | None = None,
    *,
    monitor_index: int = 0,
    offset_x: int = 0,
    offset_y: int = 0,
) -> CaptureBackend:
    """选择采集后端。preferred 为 None 时按 WGC → DXGI → GDI 降级。

    ``monitor_index`` 给 WGC/DXGI 用；``offset_x`` / ``offset_y`` 给 GDI 用，
    用来指定在虚拟桌面里裁剪哪一块。
    """
    if preferred is not None and preferred not in BACKEND_NAMES:
        raise ValueError(f"未知采集后端 {preferred!r}，可选：{BACKEND_NAMES}")
    order = (preferred,) if preferred is not None else BACKEND_NAMES
    last_error: Exception | None = None
    for name in order:
        backend: CaptureBackend
        if name == "gdi":
            backend = GdiBackend(offset_x=offset_x, offset_y=offset_y)
        else:
            backend = {"wgc": WgcBackend, "dxgi": DxgiBackend}[name](
                monitor_index=monitor_index
            )
        try:
            backend.start()
        except Exception as exc:  # noqa: BLE001 - 换下一个后端
            last_error = exc
            LOGGER.warning("采集后端 %s 不可用，尝试下一个", name, exc_info=True)
            try:
                backend.stop()
            except Exception:  # noqa: BLE001 - 清理失败不影响换下一个
                LOGGER.debug("清理失败的采集后端时出错", exc_info=True)
            continue
        LOGGER.info("使用采集后端 %s", name)
        return backend
    # 三个后端都失败时，最终的报错要带上最后一次失败的原因（FFmpeg 的退出码
    # 与 stderr 就在里面），否则用户只看到一句「没有可用的屏幕采集后端」，
    # 无从知道是尺寸越界、驱动缺失还是权限问题。
    detail = f"：{last_error}" if last_error is not None else ""
    raise RuntimeError(f"没有可用的屏幕采集后端{detail}") from last_error
