"""结构化日志与管线时延统计的单元测试。"""

from __future__ import annotations

import logging
from pathlib import Path

from castbridge.core.logging import LatencyTracker, get_logger, setup_logging


def test_tracker_reports_median_and_p95() -> None:
    """四个样本时 p95 必须钉死为 40.0，只断言「不小于中位数」等于没测。"""
    tracker = LatencyTracker()
    for value in (10.0, 20.0, 30.0, 40.0):
        tracker.add("capture", value)
    snapshot = tracker.snapshot()
    assert snapshot["capture"]["count"] == 4
    assert snapshot["capture"]["median"] == 25.0
    assert snapshot["capture"]["p95"] == 40.0
    assert snapshot["capture"]["max"] == 40.0


def test_tracker_p95_is_not_always_max() -> None:
    """二十个样本时 p95 必须小于最大值，证明用的是分位数公式而非 max。"""
    tracker = LatencyTracker()
    for value in range(1, 21):
        tracker.add("capture", float(value))
    snapshot = tracker.snapshot()
    assert snapshot["capture"]["median"] == 10.5
    assert snapshot["capture"]["p95"] == 19.0
    assert snapshot["capture"]["p95"] < snapshot["capture"]["max"]


def test_tracker_reset_clears_stages() -> None:
    """reset() 应清空所有阶段。"""
    tracker = LatencyTracker()
    tracker.add("capture", 1.0)
    tracker.reset()
    assert tracker.snapshot() == {}


def test_report_mentions_stage() -> None:
    """report() 的 JSON 文本里应出现阶段名。"""
    tracker = LatencyTracker()
    tracker.add("encode", 7.5)
    assert "encode" in tracker.report()


def test_setup_logging_writes_file(tmp_path: Path) -> None:
    """指定日志文件后，日志内容应写入该文件。"""
    logfile = tmp_path / "castbridge.log"
    setup_logging("DEBUG", logfile)
    get_logger("test").debug("hello")
    logging.shutdown()
    assert "hello" in logfile.read_text(encoding="utf-8")


def test_get_logger_prefixes_non_namespace_names() -> None:
    """名字只是「以 castbridge 开头」但并非其子级时，也必须被加上前缀。"""
    assert get_logger("capture").name == "castbridge.capture"
    assert get_logger("castbridgex").name == "castbridge.castbridgex"
    assert get_logger("castbridge.capture").name == "castbridge.capture"


def test_setup_logging_falls_back_to_info_on_bad_level() -> None:
    """级别名非法时应回退到 INFO，而不是抛 ValueError。"""
    setup_logging("basic_format")
    assert get_logger("test").getEffectiveLevel() == logging.INFO
