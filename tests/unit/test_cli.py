from __future__ import annotations

import pytest

from castbridge.core.cli import SERVICE_SUFFIX, build_parser, main
from castbridge.core.discovery import SERVICE_TYPE, parse_txt_record


def test_parser_has_expected_subcommands() -> None:
    """三个子命令都要在解析器里。"""
    parser = build_parser()
    actions = [
        action
        for action in parser._actions
        if action.__class__.__name__ == "_SubParsersAction"
    ]
    names = set(actions[0].choices.keys())
    assert {"scan", "doctor", "send"} <= names


def test_scan_without_devices_returns_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """没发现设备时要打印提示并返回 0。"""
    monkeypatch.setattr("castbridge.core.cli.discover", lambda timeout=3.0: [])
    assert main(["scan"]) == 0
    assert "未发现" in capsys.readouterr().out


def test_send_without_matching_device_returns_two(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找不到匹配的设备要返回 2。"""
    monkeypatch.setattr("castbridge.core.cli.discover", lambda timeout=3.0: [])
    assert main(["send", "--device", "不存在"]) == 2


def test_send_to_device_without_mirroring_returns_three(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """设备不支持镜像要返回 3 并说明 features。"""
    receiver = parse_txt_record("旧电视", "1.2.3.4", 7000, {"features": "0"})
    monkeypatch.setattr(
        "castbridge.core.cli.discover", lambda timeout=3.0: [receiver]
    )
    assert main(["send", "--device", "旧电视"]) == 3
    assert "不支持" in capsys.readouterr().out


def test_send_reports_missing_pairing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """设备可用但没实现配对时要返回 3 并说明原因。"""
    receiver = parse_txt_record("客厅电视", "1.2.3.4", 7000, {"features": "1"})
    monkeypatch.setattr(
        "castbridge.core.cli.discover", lambda timeout=3.0: [receiver]
    )
    assert main(["send", "--device", "客厅电视"]) == 3
    assert "配对" in capsys.readouterr().out


def test_send_matches_bare_device_name(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """mDNS 实例名是全名，但用户只会敲裸名 —— 两种都要能匹配上。"""
    receiver = parse_txt_record(
        "客厅电视._airplay._tcp.local.", "1.2.3.4", 7000, {"features": "0"}
    )
    monkeypatch.setattr(
        "castbridge.core.cli.discover", lambda timeout=3.0: [receiver]
    )
    assert main(["send", "--device", "客厅电视"]) == 3
    assert "不支持" in capsys.readouterr().out


def test_send_matches_device_name_containing_dots(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """mDNS 实例名允许含点号 —— 照着 scan 输出敲裸名要能选到设备。"""
    receiver = parse_txt_record(
        "Apple TV.2._airplay._tcp.local.", "1.2.3.4", 7000, {"features": "0"}
    )
    monkeypatch.setattr(
        "castbridge.core.cli.discover", lambda timeout=3.0: [receiver]
    )
    assert main(["send", "--device", "Apple TV.2"]) == 3
    assert "不支持" in capsys.readouterr().out


def test_service_suffix_is_derived_from_the_discovery_module() -> None:
    """服务后缀必须由 discovery 的 SERVICE_TYPE 派生，不能两处各写一份。

    两份字面量改一处漏一处，设备名匹配就会静默失配。
    """
    assert SERVICE_SUFFIX == "." + SERVICE_TYPE


def test_doctor_runs_and_returns_zero(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """doctor 要能跑完并返回 0；测试里不真的拉起采集后端。"""

    class FakeBackend:
        """假的采集后端，只提供 doctor 用到的 name 与 stop。"""

        name = "wgc"

        def stop(self) -> None:
            return None

    monkeypatch.setattr(
        "castbridge.sender.capture.select_backend", lambda: FakeBackend()
    )
    assert main(["doctor"]) == 0
    assert "ffmpeg" in capsys.readouterr().out.lower()
