import inspect

import pytest

from castbridge.sender.capture import (
    BACKEND_NAMES,
    DxgiBackend,
    GdiBackend,
    WgcBackend,
    select_backend,
)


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


def test_dxgi_backend_matches_installed_dxcam() -> None:
    """DXGI 后端用到的 dxcam API 必须与已装版本对得上。"""
    module = pytest.importorskip("dxcam")
    params = inspect.signature(module.create).parameters
    assert "device_idx" in params, "dxcam 0.3 用 device_idx"
    assert "output_color" in params
    from dxcam.types import ColorMode

    assert "BGRA" in ColorMode.__args__
