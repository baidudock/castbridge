import inspect
import threading
import time

import pytest

from castbridge.sender.capture import (
    BACKEND_NAMES,
    DxgiBackend,
    GdiBackend,
    WgcBackend,
    select_backend,
)


class _FakePipe:
    """模拟一个可读的字节管道。

    ``read(size)`` 与真实管道一致：数据不够就**一直等**，直到凑满 ``size`` 字节
    或管道关闭（EOF）。真实管道不会「读不到就返回短读」—— 用短读的假管道会把
    「无超时阻塞读」这个缺陷完全藏起来。
    """

    def __init__(self, chunks: list[bytes] | None = None, eof: bool = False) -> None:
        """记下要依次吐出的数据。"""
        self._chunks = list(chunks or [])
        self._buffer = bytearray()
        self._closed = threading.Event()
        self._eof = eof
        self.chunks_served = 0

    def read(self, size: int) -> bytes:
        """凑满 size 字节才返回；管道关闭且数据用完则返回 EOF。"""
        while len(self._buffer) < size:
            if self._chunks:
                self._buffer += self._chunks.pop(0)
                self.chunks_served += 1
                continue
            if self._eof:
                return b""
            # 没有数据了：阻塞等待，直到管道关闭。
            # 等满 10 秒还没关闭就当 EOF —— 让「无超时阻塞读」的回归表现为
            # 「测试失败」，而不是「CI 永久挂起」。
            self._closed.wait(timeout=10)
            return b""
        data = bytes(self._buffer[:size])
        del self._buffer[:size]
        return data

    def close(self) -> None:
        """关闭管道，唤醒阻塞中的读取。"""
        self._closed.set()


class _FakePopen:
    """模拟一个 FFmpeg 子进程。"""

    def __init__(
        self,
        command: list[str],
        stdout: object = None,
        stderr: object = None,
        returncode: int | None = None,
    ) -> None:
        """记下命令、管道与退出码。"""
        self.command = command
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode

    def poll(self) -> int | None:
        """返回退出码；None 表示还活着。"""
        return self.returncode

    def kill(self) -> None:
        """杀掉进程。"""
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        """等待进程结束。"""
        if self.returncode is None:
            self.returncode = 0
        return self.returncode


def test_backend_names_are_fixed() -> None:
    """后端名称与降级顺序是固定的。"""
    assert BACKEND_NAMES == ("wgc", "dxgi", "gdi")


def test_backend_instances_expose_interface() -> None:
    """三个后端都要实现统一接口。"""
    for factory in (WgcBackend, DxgiBackend, GdiBackend):
        backend = factory()
        assert backend.name in BACKEND_NAMES
        assert hasattr(backend, "start")
        assert hasattr(backend, "grab")
        assert hasattr(backend, "stop")


def test_select_backend_rejects_unknown_name() -> None:
    """未知后端名必须抛 ValueError。"""
    try:
        select_backend("nope")
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_wgc_backend_matches_installed_windows_capture() -> None:
    """WGC 后端用到的 windows-capture API 必须与已装版本对得上。"""
    module = pytest.importorskip("windows_capture")
    params = inspect.signature(module.WindowsCapture.__init__).parameters
    assert "cursor_capture" in params, "windows-capture 2.x 用 cursor_capture"
    assert "monitor_index" in params
    for method in ("event", "start_free_threaded"):
        assert hasattr(module.WindowsCapture, method), method
    assert hasattr(module.CaptureControl, "stop"), "stop 在 CaptureControl 上"
    assert not hasattr(module.Frame, "to_array"), "Frame 用 frame_buffer"
    # 2.x 的 event() 按**回调函数名**分派，名字必须是这两个
    dispatch = inspect.getsource(module.WindowsCapture.event)
    assert "on_frame_arrived" in dispatch
    assert "on_closed" in dispatch


def test_wgc_backend_passes_one_based_monitor_index(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WGC 的 monitor_index 是 1 基的，后端要把 0 基序号 +1 再传进去。"""
    module = pytest.importorskip("windows_capture")
    captured: dict[str, object] = {}

    class FakeCapture:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)
            captured["handlers"] = []

        def event(self, handler) -> None:
            captured["handlers"].append(handler.__name__)

        def start_free_threaded(self) -> None:
            return None

    monkeypatch.setattr(module, "WindowsCapture", FakeCapture)
    backend = WgcBackend(monitor_index=0)
    backend.start()
    assert captured["monitor_index"] == 1
    assert captured["cursor_capture"] is True
    # 回调名必须正好是这两个，否则 event() 会抛 ValueError
    assert captured["handlers"] == ["on_frame_arrived", "on_closed"]


def test_wgc_backend_start_refuses_to_run_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """WGC 采集已经在跑时再 start() 必须被拒，否则会漏掉一个采集线程。"""
    module = pytest.importorskip("windows_capture")

    class FakeCapture:
        """假的 WGC 采集对象。"""

        def __init__(self, **kwargs: object) -> None:
            """忽略参数。"""

        def event(self, handler) -> None:
            """忽略回调注册。"""

        def start_free_threaded(self) -> None:
            """假装起了采集线程。"""

    monkeypatch.setattr(module, "WindowsCapture", FakeCapture)
    backend = WgcBackend(monitor_index=0)
    backend.start()
    try:
        with pytest.raises(RuntimeError):
            backend.start()
    finally:
        backend.stop()


def test_dxgi_backend_start_refuses_to_run_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """DXGI 采集已经在跑时再 start() 必须被拒，否则会漏掉一个抓桌面的相机。"""
    module = pytest.importorskip("dxcam")

    class FakeCamera:
        """假的 DXGI 相机。"""

        def release(self) -> None:
            """假装释放。"""

    monkeypatch.setattr(module, "create", lambda **kwargs: FakeCamera())
    backend = DxgiBackend(monitor_index=0)
    backend.start()
    try:
        with pytest.raises(RuntimeError):
            backend.start()
    finally:
        backend.stop()


def test_dxgi_backend_matches_installed_dxcam() -> None:
    """DXGI 后端用到的 dxcam API 必须与已装版本对得上。"""
    module = pytest.importorskip("dxcam")
    params = inspect.signature(module.create).parameters
    assert "device_idx" in params, "dxcam 0.3 用 device_idx"
    assert "output_color" in params
    from dxcam.types import ColorMode

    assert "BGRA" in ColorMode.__args__


def test_gdi_backend_reports_dead_capture_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """FFmpeg 立刻退出时后端必须报错，不能静默地永远出不了帧。"""

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(command, stdout=_FakePipe([]), stderr=stderr, returncode=1)

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(width=64, height=64, fps=1, startup_timeout=1.0)
    try:
        with pytest.raises(RuntimeError):
            backend.start()
    finally:
        backend.stop()


def test_select_backend_gives_up_when_gdi_capture_dies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GDI 采集启动失败时不能假装可用 —— 降级链要兜住它。"""

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(command, stdout=_FakePipe([]), stderr=stderr, returncode=1)

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    with pytest.raises(RuntimeError):
        select_backend("gdi")


def test_gdi_backend_grab_returns_none_without_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """管道里没有新帧时 grab() 要返回 None，不能一直阻塞。

    采集先产出一帧让 start() 通过启动检查，把这一帧取走之后再 grab()，
    就必须按 read_timeout 返回 None。
    """
    frame = b"\x09" * (8 * 8 * 4)

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(
            command, stdout=_FakePipe([frame]), stderr=stderr, returncode=None
        )

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(
        width=8, height=8, fps=1, read_timeout=0.2, startup_timeout=1.0
    )
    backend.start()
    try:
        assert backend.grab() is not None
        started = time.monotonic()
        empty = backend.grab()
        elapsed = time.monotonic() - started
        assert empty is None
        # 光断言「返回 None」不够：把 grab() 改回无超时的阻塞管道读，一样会返回
        # None，只是晚了 10 秒。所以必须同时断言耗时上界。
        assert elapsed < 0.2 + 0.5, f"grab() 阻塞了 {elapsed:.2f} 秒，没有按 read_timeout 返回"
    finally:
        backend.stop()


def test_gdi_backend_reads_frames_from_pipe(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """后台线程读到的帧要能从 grab() 拿到。"""
    frame = b"\x09" * (8 * 8 * 4)

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(
            command, stdout=_FakePipe([frame]), stderr=stderr, returncode=None
        )

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(
        width=8, height=8, fps=60, read_timeout=1.0, startup_timeout=1.0
    )
    backend.start()
    try:
        captured = backend.grab()
        assert captured is not None
        assert captured.pixels == frame
        assert (captured.width, captured.height) == (8, 8)
    finally:
        backend.stop()


def test_gdi_backend_passes_offsets_to_the_capture_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """GdiBackend 必须把裁剪偏移传进 FFmpeg 命令行，否则第二块显示器就丢了。"""
    captured: dict[str, object] = {}

    def fake_build(params, backend, ffmpeg="ffmpeg", offset_x=0, offset_y=0):
        """记录传给命令构建器的偏移。"""
        captured["backend"] = backend
        captured["offset_x"] = offset_x
        captured["offset_y"] = offset_y
        return ["ffmpeg", "-f", "gdigrab", "-i", "desktop"]

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(
            command,
            stdout=_FakePipe([bytes(64 * 64 * 4)]),
            stderr=stderr,
            returncode=None,
        )

    monkeypatch.setattr("castbridge.sender.encoder.build_capture_command", fake_build)
    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(
        width=64, height=64, fps=1, offset_x=1920, offset_y=8, startup_timeout=0.5
    )
    backend.start()
    try:
        assert captured["backend"] == "gdi"
        assert captured["offset_x"] == 1920
        assert captured["offset_y"] == 8
    finally:
        backend.stop()


def test_gdi_backend_start_refuses_to_run_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """同一个后端不能 start() 两次 —— 第二次会漏掉一个持续采屏的 FFmpeg 进程。"""
    frame = b"\x09" * (8 * 8 * 4)

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(
            command, stdout=_FakePipe([frame]), stderr=stderr, returncode=None
        )

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(width=8, height=8, fps=1, startup_timeout=1.0)
    backend.start()
    try:
        with pytest.raises(RuntimeError):
            backend.start()
    finally:
        backend.stop()


def test_gdi_backend_start_fails_when_no_frame_arrives(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """进程活着却一帧都没出时 start() 必须报错 —— 静默成功会一路黑屏。"""

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(
            command, stdout=_FakePipe([]), stderr=stderr, returncode=None
        )

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(width=8, height=8, fps=1, startup_timeout=0.2)
    try:
        with pytest.raises(RuntimeError) as excinfo:
            backend.start()
        assert "没有产出任何帧" in str(excinfo.value)
    finally:
        backend.stop()


def test_gdi_backend_reports_the_real_exit_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """采集进程刚死时，报错里要给出真的退出码，不能是 None。"""

    class _LateExitPopen(_FakePopen):
        """退出码要等 wait() 才给得出的假进程。"""

        def poll(self) -> int | None:
            """退出前一直报「还活着」。"""
            return None

        def wait(self, timeout: float | None = None) -> int:
            """等一会儿才真的退出。"""
            self.returncode = 7
            return self.returncode

    frame = b"\x09" * (8 * 8 * 4)

    def fake_popen(command, stdout=None, stderr=None):
        return _LateExitPopen(
            command,
            stdout=_FakePipe([frame], eof=True),
            stderr=stderr,
            returncode=None,
        )

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(
        width=8, height=8, fps=1, read_timeout=0.5, startup_timeout=1.0
    )
    backend.start()
    try:
        # 先把启动检查用的那一帧取走
        assert backend.grab() is not None
        with pytest.raises(RuntimeError) as excinfo:
            backend.grab()
        assert "退出码 7" in str(excinfo.value)
    finally:
        backend.stop()


def test_select_backend_reports_why_every_backend_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """三级降级全挂时，最终的报错要带上最后一次失败的原因。"""

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(command, stdout=_FakePipe([]), stderr=stderr, returncode=1)

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    with pytest.raises(RuntimeError) as excinfo:
        select_backend("gdi")
    message = str(excinfo.value)
    assert "没有可用的屏幕采集后端" in message
    # 失败原因（FFmpeg 的退出码与 stderr 尾巴）必须能被用户看到
    assert "退出码 1" in message


def test_select_backend_passes_offsets_to_gdi(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """select_backend 必须把偏移透传给 GdiBackend，否则整条链断了。"""
    captured: dict[str, object] = {}

    def fake_build(params, backend, ffmpeg="ffmpeg", offset_x=0, offset_y=0):
        """记录传给命令构建器的偏移。"""
        captured["offset_x"] = offset_x
        captured["offset_y"] = offset_y
        return ["ffmpeg", "-f", "gdigrab", "-i", "desktop"]

    def fake_popen(command, stdout=None, stderr=None):
        # select_backend 建的 GdiBackend 默认是 1920x1080，帧长要跟着对上
        return _FakePopen(
            command,
            stdout=_FakePipe([bytes(1920 * 1080 * 4)]),
            stderr=stderr,
            returncode=None,
        )

    monkeypatch.setattr("castbridge.sender.encoder.build_capture_command", fake_build)
    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = select_backend("gdi", offset_x=1920, offset_y=8)
    try:
        assert captured["offset_x"] == 1920
        assert captured["offset_y"] == 8
    finally:
        backend.stop()


def test_gdi_backend_drops_oldest_frames_when_queue_is_full(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """队列满了要丢**最旧**的帧 —— 留下来的必须是最新的那几帧。

    只断言「队列里有 2 帧」是挡不住回归的：把丢弃策略改成丢最新，同样是 2 帧。
    所以这里必须断言**留下来的帧的内容**。
    """
    size = 8 * 8 * 4
    frames = [bytes([index + 1]) * size for index in range(5)]
    pipe = _FakePipe(frames)

    def fake_popen(command, stdout=None, stderr=None):
        return _FakePopen(command, stdout=pipe, stderr=stderr, returncode=None)

    monkeypatch.setattr("castbridge.sender.capture.subprocess.Popen", fake_popen)
    backend = GdiBackend(
        width=8, height=8, fps=60, queue_size=2, read_timeout=0.5, startup_timeout=0.5
    )
    backend.start()
    try:
        deadline = time.monotonic() + 3.0
        while pipe.chunks_served < len(frames) and time.monotonic() < deadline:
            time.sleep(0.01)
        # 最后一帧的 push 落在读取线程里，等它落地
        time.sleep(0.1)
        first = backend.grab()
        second = backend.grab()
        assert first is not None and second is not None
        # 丢最旧 → 留下 frames[3] 与 frames[4]；丢最新则会留下 frames[0] 与 frames[1]
        assert first.pixels == frames[3]
        assert second.pixels == frames[4]
    finally:
        backend.stop()
