"""结构化日志与管线时延统计。"""

from __future__ import annotations

import json
import logging
import statistics
import sys
from pathlib import Path

LOGGER_NAME = "castbridge"


def setup_logging(level: str = "INFO", logfile: Path | None = None) -> None:
    """配置根日志器：控制台 + 可选文件。重复调用会先清空已有 handler。"""
    root = logging.getLogger(LOGGER_NAME)
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()

    root.setLevel(logging.getLevelNamesMapping().get(level.upper(), logging.INFO))
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s %(message)s", "%H:%M:%S"
    )

    console = logging.StreamHandler(sys.stderr)
    console.setFormatter(formatter)
    root.addHandler(console)

    if logfile is not None:
        logfile.parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(logfile, encoding="utf-8")
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)-7s %(name)s %(message)s")
        )
        root.addHandler(file_handler)

    root.propagate = False


def get_logger(name: str) -> logging.Logger:
    """取得带统一前缀的子日志器。"""
    if name == LOGGER_NAME or name.startswith(LOGGER_NAME + "."):
        return logging.getLogger(name)
    return logging.getLogger(f"{LOGGER_NAME}.{name}")


class LatencyTracker:
    """按阶段累计时延样本，输出中位数与 p95。"""

    def __init__(self) -> None:
        """创建一个空的时延统计器。"""
        self._samples: dict[str, list[float]] = {}

    def add(self, stage: str, ms: float) -> None:
        """记录某个阶段的一次耗时样本（毫秒）。"""
        self._samples.setdefault(stage, []).append(float(ms))

    def snapshot(self) -> dict[str, dict[str, float]]:
        """返回各阶段的样本数、中位数、p95 与最大值。"""
        out: dict[str, dict[str, float]] = {}
        for stage, values in self._samples.items():
            ordered = sorted(values)
            p95_index = max(0, min(len(ordered) - 1, int(round(0.95 * (len(ordered) - 1)))))
            out[stage] = {
                "count": float(len(ordered)),
                "median": statistics.median(ordered),
                "p95": ordered[p95_index],
                "max": ordered[-1],
            }
        return out

    def report(self) -> str:
        """把当前统计结果序列化为 JSON 文本。"""
        return json.dumps(self.snapshot(), ensure_ascii=False, sort_keys=True)

    def reset(self) -> None:
        """清空所有已记录的样本。"""
        self._samples.clear()
