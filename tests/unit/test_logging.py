"""结构化日志与管线时延统计的单元测试。"""

from __future__ import annotations

import logging
from pathlib import Path

from castbridge.core.logging import LatencyTracker, get_logger, setup_logging


def test_tracker_reports_median_and_p95() -> None:
    """样本的中位数与 p95 应按阶段统计出来。"""
    tracker = LatencyTracker()
    for value in (10.0, 20.0, 30.0, 40.0):
        tracker.add("capture", value)
    snapshot = tracker.snapshot()
    assert snapshot["capture"]["count"] == 4
    assert snapshot["capture"]["median"] == 25.0
    assert snapshot["capture"]["p95"] >= snapshot["capture"]["median"]


def test_tracker_reset_clears_stages() -> None:
    """reset 之后不再保留任何阶段的样本。"""
    tracker = LatencyTracker()
    tracker.add("capture", 1.0)
    tracker.reset()
    assert tracker.snapshot() == {}


def test_report_mentions_stage() -> None:
    """文本报告里应出现阶段名。"""
    tracker = LatencyTracker()
    tracker.add("encode", 7.5)
    assert "encode" in tracker.report()


def test_setup_logging_writes_file(tmp_path: Path) -> None:
    """配置日志后，调试级别的消息应写入指定文件。"""
    logfile = tmp_path / "castbridge.log"
    setup_logging("DEBUG", logfile)
    get_logger("test").debug("hello")
    logging.shutdown()
    assert "hello" in logfile.read_text(encoding="utf-8")
