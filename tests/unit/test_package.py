"""包级别的冒烟测试。"""

from __future__ import annotations

import importlib
import tomllib
from pathlib import Path

import pytest

import castbridge

SUBPACKAGES = [
    "castbridge.core",
    "castbridge.sender",
    "castbridge.sender.protocol",
    "castbridge.sender.timing",
]


def test_version_is_exposed() -> None:
    """包暴露 __version__。"""
    assert castbridge.__version__ == "0.1.0"


def test_version_matches_pyproject() -> None:
    """__version__ 与 pyproject.toml 的 project.version 必须一致。"""
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert data["project"]["version"] == castbridge.__version__


@pytest.mark.parametrize("module", SUBPACKAGES)
def test_subpackages_importable(module: str) -> None:
    """每个子包都能被导入，缺失时指名道姓地失败。"""
    assert importlib.import_module(module) is not None
