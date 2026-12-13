"""记录并记忆电视接受的 SETUP 形态。

不同厂商的电视对「先 SETUP 音频还是先 SETUP 视频」要求不同，成功过的形态要记住，
下次直接用。
"""

from __future__ import annotations

import json
from pathlib import Path

PROBE_SHAPES = ("video-first", "audio-first")


def choose_shape(order: list[str]) -> str:
    """按观察到的 SETUP 顺序返回形态名。"""
    if not order:
        return "video-first"
    return "audio-first" if order[0] == "audio" else "video-first"


def load_shape(path: Path) -> str | None:
    """读取记住的形态。"""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    shape = data.get("shape")
    return shape if shape in PROBE_SHAPES else None


def save_shape(path: Path, shape: str) -> None:
    """记住形态。"""
    if shape not in PROBE_SHAPES:
        raise ValueError(f"未知形态 {shape!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"shape": shape}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
