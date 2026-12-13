# CastBridge M0+M1 实施计划：仓库骨架 + 发送端协议链路

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 搭起 CastBridge 仓库骨架与 CI，并实现 AirPlay 镜像**发送端**的完整协议链路（发现 → 配对 → RTSP 会话 → FLV/密封推流 → NTP 授时），用假电视桩证明「发出的帧能被 FFmpeg 解回来」。

**Architecture:** 三层结构。`core/` 放共享内核（配置、日志、mDNS 发现、CLI）；`sender/` 放功能 1 的发送端（采集、编码、协议、授时）；`tests/fake_tv/` 放一台可解密的假电视，让整条链路无需真电视即可端到端验证。协议层参考 MIT 的 MirrorBridge 实现（保留版权声明），配对与发现复用 MIT 的 pyatv。

**Tech Stack:** Python 3.12（venv 在 `<repo>/.venv`）、`zeroconf` 0.154.1、`pyatv` 0.18.0、`cryptography` 51.0.1、`windows-capture` 2.0.1、`dxcam` 0.3.0、`av` 19.1.0、PySide6 6.12.1、FFmpeg 9.1（系统 PATH）、pytest 9.2.0、GitHub Actions。

## Global Constraints

- Python 版本固定 **3.12**，只用 `<repo>/.venv\Scripts\python.exe`，不用系统 Python 3.14。
- pip 索引用 **清华源** `https://pypi.tuna.tsinghua.edu.cn/simple`。**禁止使用 `pyzeroconf`**（所有镜像 404），只能用 `zeroconf`。
- 本机 FFmpeg **无 `ddagrab`、无 `gfxcapture`**，采集只能走 `windows-capture`(WGC) / `dxcam`(DXGI) / GDI 三级降级。
- 编码器候选顺序固定：`h264_qsv` → `h264_nvenc` → `h264_mf` → `libx264`。
- 许可：仓库整体 **GPL-3.0**。凡改编自 MirrorBridge 的文件，**文件头必须保留** MIT 版权声明并注明改编自 `github.com/draczer01/mirrorbridge`。
- 命名：包名 `castbridge`，测试包 `tests`，全部公开函数/类带类型注解与 docstring，docstring 统一用中文；面向用户的文案也用中文。
- 本阶段**不做**：真电视联调（M2）、UxPlay 接收端（M3）、UI/托盘（M4）、Apple TV/FairPlay 路径。
- 每个任务结束必须 `git commit`，提交信息用 conventional commits + 中文描述。
- 运行测试统一用：`.\.venv\Scripts\python.exe -m pytest -q`

---

## File Structure

```
castbridge/
  __init__.py              __version__，包入口
  py.typed                 空文件，标记类型信息
  core/
    __init__.py
    config.py              Settings、ConfigStore（设置 + 配对凭据持久化）
    logging.py             结构化日志 + LatencyTracker 时延统计
    discovery.py           AirPlayReceiver、parse_txt_record、discover
    cli.py                 scan / doctor / send 子命令
  sender/
    __init__.py
    capture.py             采集后端选择（WGC → DXGI → GDI）
    encoder.py             编码器探测与 FFmpeg 命令构建
    probe.py               SETUP 形态探测与记忆（本阶段只留接口）
    session.py             发送会话编排
    protocol/
      __init__.py
      flv.py               FLV 容器读写（改编自 MirrorBridge，MIT）
      h264.py              avcC 记录与 SPS 解析
      seal.py              会话密钥派生 + ChaCha20-Poly1305 密封
      hap.py               HAP 配对与 pair-verify（封装 pyatv）
      rtsp.py              RTSP 客户端（ANNOUNCE/SETUP/RECORD/FLUSH）
      plist.py             最小 bplist00 写入器
    timing/
      __init__.py
      ntp.py               NTP 授时应答
tests/
  conftest.py
  unit/                    单元测试
  fake_tv/                 假电视桩
  integration/             端到端
docs/
  superpowers/specs/       设计规格
  superpowers/plans/       本计划
```

---

### Task 1: 仓库骨架、打包元数据与 CI

**Files:**
- Create: `pyproject.toml`
- Create: `LICENSE`（GPL-3.0 全文，从 https://www.gnu.org/licenses/gpl-3.0.txt 获取）
- Create: `castbridge/__init__.py`
- Create: `castbridge/py.typed`
- Create: `castbridge/core/__init__.py`
- Create: `castbridge/sender/__init__.py`
- Create: `castbridge/sender/protocol/__init__.py`
- Create: `castbridge/sender/timing/__init__.py`
- Create: `tests/__init__.py`
- Create: `tests/unit/__init__.py`
- Create: `tests/conftest.py`
- Create: `.github/workflows/ci.yml`
- Create: `README.md`

**Interfaces:**
- Consumes: 无
- Produces: 包 `castbridge`，属性 `castbridge.__version__`（字符串 `"0.1.0"`）；pytest 可从仓库根导入 `castbridge`

- [ ] **Step 1: 写失败测试**

`tests/unit/test_package.py`：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_package.py -q`
Expected: 收集期 ERROR —— `ModuleNotFoundError: No module named 'castbridge'`（`import castbridge` 写在模块级，尚未实现时 pytest 在收集阶段就报错）

- [ ] **Step 3: 写实现**

`castbridge/__init__.py`：

```python
"""CastBridge: AirPlay 镜像发送端与接收端（Windows）。"""

__version__ = "0.1.0"
```

`castbridge/py.typed` 留空。其余 `__init__.py` 留空（`castbridge/core/__init__.py` 除外，它也可为空）。

`LICENSE`：GPL-3.0 许可证全文。从 https://www.gnu.org/licenses/gpl-3.0.txt 下载到仓库根，文件名为 `LICENSE`。该文件必须随包分发——`license-files = ["LICENSE"]` 依赖它。

`pyproject.toml`：

```toml
[build-system]
requires = ["setuptools>=77", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "castbridge"
version = "0.1.0"
description = "AirPlay 镜像投屏软件：PC 投到电视，苹果设备投到本机"
readme = "README.md"
requires-python = ">=3.12,<3.13"
license = "GPL-3.0-only"
license-files = ["LICENSE"]
dependencies = [
    "zeroconf>=0.154.0",
    "pyatv>=0.18.0",
    "cryptography>=51.0.0",
    "av>=19.0.0",
    "sounddevice>=0.5.6",
    "numpy>=2.5.0",
]

[project.optional-dependencies]
# 仅 Windows 可用：WGC 与 DXGI 采集后端依赖
windows = ["windows-capture>=2.0.1", "dxcam>=0.3.0"]
dev = ["pytest>=9.2.0", "pytest-timeout>=2.4.0", "pyinstaller>=6.22.0"]

[project.scripts]
castbridge = "castbridge.core.cli:main"

[tool.setuptools.packages.find]
include = ["castbridge*"]

[tool.setuptools.package-data]
castbridge = ["py.typed"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "-ra"
# 单个用例超过 120 秒就判失败：没有超时的话，一个挂死的用例会直接把 CI 卡到
# 流水线超时（例如等待一个永远不返回的 socket 读）。
timeout = 120
```

`.github/workflows/ci.yml`：

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
jobs:
  windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      # 托管 runner 镜像**不带 FFmpeg**。装上它，编码器探测那条用例才能真的
      # 跑一次真实探测，而不是因为 PATH 上没有 ffmpeg 直接早退。
      # 装不上也不该让整条流水线红掉 —— 用例本身不依赖真实 ffmpeg。
      - name: 安装 FFmpeg
        run: choco install ffmpeg --no-progress
        continue-on-error: true
      - run: python -m pip install -e ".[dev,windows]" --index-url https://pypi.tuna.tsinghua.edu.cn/simple
      - run: python -m pytest -q
  ubuntu:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: 安装 FFmpeg
        run: sudo apt-get update && sudo apt-get install -y ffmpeg
        continue-on-error: true
      - run: python -m pip install -e ".[dev]" --index-url https://pypi.tuna.tsinghua.edu.cn/simple
      - name: 仅跑协议层单测（无 Windows 依赖）
        run: python -m pytest -q tests/unit
```

`README.md` 写入项目名、一句话简介、许可（GPL-3.0）、当前阶段（M0+M1）与构建/测试命令。

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_package.py -q`
Expected: PASS（6 passed）

再跑一次全量：Run: `.\.venv\Scripts\python.exe -m pytest -q` → Expected: PASS

- [ ] **Step 5: 提交**

```bash
git add pyproject.toml LICENSE castbridge tests .github README.md
git commit -m "feat(core): 初始化仓库骨架、打包元数据与 CI"
```

---

### Task 2: 结构化日志与时延统计

**Files:**
- Create: `castbridge/core/logging.py`
- Create: `tests/unit/test_logging.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `setup_logging(level: str = "INFO", logfile: Path | None = None) -> None`
  - `get_logger(name: str) -> logging.Logger`
  - `class LatencyTracker`：`add(stage: str, ms: float)`、`snapshot() -> dict[str, dict[str, float]]`（每个 stage 返回 `count`/`median`/`p95`/`max`）、`report() -> str`、`reset() -> None`；每个 stage 记录中位数与 p95

- [ ] **Step 1: 写失败测试**

`tests/unit/test_logging.py`：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_logging.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.core.logging'`

- [ ] **Step 3: 写实现**

`castbridge/core/logging.py`：

```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_logging.py -q`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/core/logging.py tests/unit/test_logging.py
git commit -m "feat(core): 新增结构化日志与管线时延统计"
```

---

### Task 3: 配置与配对凭据存储

**Files:**
- Create: `castbridge/core/config.py`
- Create: `tests/unit/test_config.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `@dataclass class Settings`：`device_name: str = "CastBridge"`、`resolution: str = "1080p"`、`fps: int = 60`、`bitrate_kbps: int = 15000`、`latency_profile: str = "normal"`（`low`/`normal`/`smooth`）、`include_audio: bool = True`、`log_level: str = "INFO"`、`log_to_file: bool = True`
  - `@dataclass class Pairing`：`device_id: str`、`name: str`、`address: str`、`credentials: dict[str, str]`（pyatv 序列化后的凭据字符串及其元数据）
  - `class ConfigStore`：`__init__(root: Path | None = None)`（默认 `%APPDATA%/CastBridge`）；属性 `settings_path: Path`、`pairings_path: Path`；方法 `load() -> Settings`、`save(settings: Settings) -> None`、`load_pairings() -> dict[str, Pairing]`、`save_pairing(pairing: Pairing) -> None`、`remove_pairing(device_id: str) -> None`
  - `default_root() -> Path`：返回 `%APPDATA%/CastBridge`（无 `APPDATA` 时退回用户主目录）
  - 行为约定：`load()` / `load_pairings()` 在文件缺失、JSON 非法或顶层结构不是对象时回退到默认值；`save_pairing()` / `remove_pairing()` 在配对文件已存在但无法解析时抛 `ValueError`，拒绝覆盖以免丢失其它设备的凭据；所有写盘都是「先写 `.tmp` 再 `os.replace`」的原子替换。

- [ ] **Step 1: 写失败测试**

`tests/unit/test_config.py`：

```python
"""用户设置与配对凭据持久化的单元测试。"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from castbridge.core.config import ConfigStore, Pairing, Settings, default_root


def test_defaults_when_missing(tmp_path: Path) -> None:
    """配置文件不存在时返回默认设置。"""
    store = ConfigStore(tmp_path)
    settings = store.load()
    assert settings.resolution == "1080p"
    assert settings.fps == 60


def test_save_and_load_roundtrip(tmp_path: Path) -> None:
    """保存后能读回同样的设置。"""
    store = ConfigStore(tmp_path)
    settings = Settings(device_name="客厅", fps=30)
    store.save(settings)
    assert store.load().device_name == "客厅"
    assert store.load().fps == 30


def test_pairing_persisted_and_removed(tmp_path: Path) -> None:
    """配对凭据可以写入、读回并删除。"""
    store = ConfigStore(tmp_path)
    pairing = Pairing(
        device_id="AA:BB:CC:DD:EE:FF",
        name="客厅电视",
        address="192.168.1.50",
        credentials={"payload": "opaque"},
    )
    store.save_pairing(pairing)
    loaded = store.load_pairings()
    assert loaded["AA:BB:CC:DD:EE:FF"].name == "客厅电视"
    store.remove_pairing("AA:BB:CC:DD:EE:FF")
    assert store.load_pairings() == {}


def test_settings_file_is_json(tmp_path: Path) -> None:
    """settings.json 必须是可解析的 JSON。"""
    store = ConfigStore(tmp_path)
    store.save(Settings())
    data = json.loads(store.settings_path.read_text(encoding="utf-8"))
    assert data["fps"] == 60


def test_pairing_credentials_roundtrip(tmp_path: Path) -> None:
    """凭据内容与地址必须能原样读回。"""
    store = ConfigStore(tmp_path)
    store.save_pairing(
        Pairing(
            device_id="AA:BB:CC:DD:EE:FF",
            name="客厅电视",
            address="192.168.1.50",
            credentials={"payload": "opaque"},
        )
    )
    loaded = store.load_pairings()["AA:BB:CC:DD:EE:FF"]
    assert loaded.credentials == {"payload": "opaque"}
    assert loaded.address == "192.168.1.50"


def test_saving_second_pairing_keeps_first(tmp_path: Path) -> None:
    """新增第二条配对不能覆盖掉第一条。"""
    store = ConfigStore(tmp_path)
    store.save_pairing(Pairing(device_id="A", name="一号", address="10.0.0.1"))
    store.save_pairing(Pairing(device_id="B", name="二号", address="10.0.0.2"))
    assert set(store.load_pairings()) == {"A", "B"}


def test_remove_unknown_pairing_is_noop(tmp_path: Path) -> None:
    """删除不存在的设备不应影响已有配对。"""
    store = ConfigStore(tmp_path)
    store.save_pairing(Pairing(device_id="A", name="一号", address="10.0.0.1"))
    store.remove_pairing("不存在")
    assert set(store.load_pairings()) == {"A"}


def test_structurally_invalid_json_falls_back(tmp_path: Path) -> None:
    """JSON 语法合法但结构不是对象时，也必须回退而不是抛异常。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.settings_path.write_text("[]", encoding="utf-8")
    store.pairings_path.write_text('"不是对象"', encoding="utf-8")
    assert store.load() == Settings()
    assert store.load_pairings() == {}


def test_corrupt_files_fall_back(tmp_path: Path) -> None:
    """文件内容损坏时回退到默认值而不是抛异常。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.settings_path.write_text("{不是合法 JSON", encoding="utf-8")
    store.pairings_path.write_text("{不是合法 JSON", encoding="utf-8")
    assert store.load() == Settings()
    assert store.load_pairings() == {}


def test_pairing_entry_not_object_is_skipped(tmp_path: Path) -> None:
    """配对文件中非对象的条目应被跳过，其余照常读出。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.pairings_path.write_text(
        json.dumps({"A": {"name": "一号", "address": "10.0.0.1"}, "B": "坏数据"}),
        encoding="utf-8",
    )
    loaded = store.load_pairings()
    assert set(loaded) == {"A"}
    assert loaded["A"].name == "一号"


def test_save_pairing_refuses_to_overwrite_corrupt_file(tmp_path: Path) -> None:
    """配对文件损坏时写入必须报错，不能把其它设备的凭据清空。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    original = "{不是合法 JSON"
    store.pairings_path.write_text(original, encoding="utf-8")
    with pytest.raises(ValueError):
        store.save_pairing(Pairing(device_id="A", name="一号", address="10.0.0.1"))
    assert store.pairings_path.read_text(encoding="utf-8") == original


def test_default_root_uses_appdata() -> None:
    """默认根目录是 %APPDATA%/CastBridge。"""
    expected = Path(os.environ.get("APPDATA") or str(Path.home())) / "CastBridge"
    assert default_root() == expected


def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    """未知的配置键应被忽略，不能让加载失败。"""
    store = ConfigStore(tmp_path)
    store.root.mkdir(parents=True, exist_ok=True)
    store.settings_path.write_text(
        json.dumps({"fps": 30, "未来字段": "x"}), encoding="utf-8"
    )
    assert store.load().fps == 30
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_config.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.core.config'`

- [ ] **Step 3: 写实现**

`castbridge/core/config.py`：

```python
"""用户设置与配对凭据的持久化。"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class Settings:
    """用户可调的应用设置。"""

    device_name: str = "CastBridge"
    resolution: str = "1080p"
    fps: int = 60
    bitrate_kbps: int = 15000
    latency_profile: str = "normal"
    include_audio: bool = True
    log_level: str = "INFO"
    log_to_file: bool = True


@dataclass
class Pairing:
    """与某台接收端建立的配对凭据。"""

    device_id: str
    name: str
    address: str
    credentials: dict[str, str] = field(default_factory=dict)


def default_root() -> Path:
    """返回默认配置根目录，即 ``%APPDATA%/CastBridge``。"""
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "CastBridge"


class ConfigStore:
    """读写 settings.json 与 pairings.json。"""

    def __init__(self, root: Path | None = None) -> None:
        """初始化存储目录；未指定时使用默认根目录。"""
        self.root = Path(root) if root is not None else default_root()
        self.settings_path = self.root / "settings.json"
        self.pairings_path = self.root / "pairings.json"

    def load(self) -> Settings:
        """读取用户设置；文件缺失或损坏时返回默认设置。"""
        if not self.settings_path.exists():
            return Settings()
        try:
            data = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return Settings()
        if not isinstance(data, dict):
            return Settings()
        known = {f.name for f in fields(Settings)}
        return Settings(**{k: v for k, v in data.items() if k in known})

    def save(self, settings: Settings) -> None:
        """将用户设置写入 settings.json。"""
        self._write_json(self.settings_path, asdict(settings))

    def load_pairings(self) -> dict[str, Pairing]:
        """读取全部配对凭据；文件缺失或损坏时返回空字典。"""
        pairings = self._read_pairings()
        return {} if pairings is None else pairings

    def save_pairing(self, pairing: Pairing) -> None:
        """写入或更新一条配对凭据。

        配对文件已存在但无法解析时抛出 :class:`ValueError`，避免用空集合
        覆盖掉其它设备已经保存的凭据。
        """
        pairings = self._read_pairings()
        if pairings is None:
            raise ValueError(f"配对文件已损坏，拒绝覆盖：{self.pairings_path}")
        pairings[pairing.device_id] = pairing
        self._write_pairings(pairings)

    def remove_pairing(self, device_id: str) -> None:
        """删除指定设备的配对凭据；该设备不存在时不做任何事。"""
        pairings = self._read_pairings()
        if pairings is None:
            raise ValueError(f"配对文件已损坏，拒绝覆盖：{self.pairings_path}")
        if device_id in pairings:
            del pairings[device_id]
            self._write_pairings(pairings)

    def _read_pairings(self) -> dict[str, Pairing] | None:
        """读取已保存的配对；文件缺失返回空字典，损坏返回 ``None``。"""
        if not self.pairings_path.exists():
            return {}
        try:
            data = json.loads(self.pairings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        out: dict[str, Pairing] = {}
        for device_id, item in data.items():
            if not isinstance(item, dict):
                continue
            credentials = item.get("credentials", {})
            out[device_id] = Pairing(
                device_id=device_id,
                name=item.get("name", device_id),
                address=item.get("address", ""),
                credentials=credentials if isinstance(credentials, dict) else {},
            )
        return out

    def _write_pairings(self, pairings: dict[str, Pairing]) -> None:
        """把配对集合写回 pairings.json。"""
        self._write_json(
            self.pairings_path, {k: asdict(v) for k, v in pairings.items()}
        )

    def _write_json(self, path: Path, payload: object) -> None:
        """把对象以 JSON 原子地写入指定路径：先写临时文件再整体替换。"""
        self.root.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_name(path.name + ".tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        os.replace(tmp_path, path)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_config.py -q`
Expected: PASS（13 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/core/config.py tests/unit/test_config.py
git commit -m "feat(core): 新增设置与配对凭据持久化"
```

---

### Task 4: mDNS 发现 AirPlay 接收端

**Files:**
- Create: `castbridge/core/discovery.py`
- Create: `tests/unit/test_discovery.py`

**Interfaces:**
- Consumes: `castbridge.core.logging.get_logger`
- Produces:
  - `FEATURE_VIDEO_MIRROR = 0x00000001`（bit 0：支持视频镜像）
  - `FEATURE_NEEDS_FAIRPLAY = 0x00004000`（bit 14：需 Apple FairPlay 握手）
  - `@dataclass(frozen=True) class AirPlayReceiver`：`name: str`、`address: str`、`port: int`、`device_id: str`、`model: str`、`features: int`、`src_vers: str`、`vv: str`、`pk: str`；属性 `supports_mirroring: bool`、`needs_fairplay: bool`
  - `parse_txt_record(name: str, address: str, port: int, txt: Mapping[str, str]) -> AirPlayReceiver`
  - `discover(timeout: float = 3.0) -> list[AirPlayReceiver]`（浏览器服务类型 `_airplay._tcp.local.` —— zeroconf 0.154.1 要求服务类型必须是全限定名，否则抛 `BadTypeInNameException`）

- [ ] **Step 1: 写失败测试**

`tests/unit/test_discovery.py`：

```python
"""mDNS 发现 AirPlay 接收端的单元测试。"""

from __future__ import annotations

import pytest
import zeroconf

from castbridge.core.discovery import (
    FEATURE_NEEDS_FAIRPLAY,
    FEATURE_VIDEO_MIRROR,
    discover,
    parse_txt_record,
)


def test_parse_txt_record_reads_known_keys() -> None:
    """TXT 记录里的已知键应被正确解析。"""
    receiver = parse_txt_record(
        "客厅电视",
        "192.168.1.50",
        7000,
        {
            "deviceid": "AA:BB:CC:DD:EE:FF",
            "model": "TCL55C6M",
            "features": "0x5A7FFFF7",
            "srcvers": "770.8.1",
            "vv": "1",
            "pk": "abc",
        },
    )
    assert receiver.device_id == "AA:BB:CC:DD:EE:FF"
    assert receiver.model == "TCL55C6M"
    assert receiver.src_vers == "770.8.1"


def test_supports_mirroring_when_bit0_set() -> None:
    """features 的 bit 0 置位表示支持视频镜像。"""
    receiver = parse_txt_record(
        "tv", "1.2.3.4", 7000, {"features": hex(FEATURE_VIDEO_MIRROR)}
    )
    assert receiver.supports_mirroring is True
    assert receiver.needs_fairplay is False


def test_needs_fairplay_when_bit14_set() -> None:
    """features 的 bit 14 置位表示需要 FairPlay 握手。"""
    receiver = parse_txt_record(
        "atv", "1.2.3.4", 7000, {"features": hex(FEATURE_NEEDS_FAIRPLAY)}
    )
    assert receiver.needs_fairplay is True


def test_missing_features_defaults_to_zero() -> None:
    """缺少 features 等键时全部退回到默认值。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {})
    assert receiver.features == 0
    assert receiver.supports_mirroring is False
    assert receiver.device_id == ""


def test_features_accepts_decimal_and_hex() -> None:
    """features 支持十进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "1"})
    assert receiver.features == 1


def test_features_accepts_hex_prefix() -> None:
    """features 支持 0x 前缀的十六进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "0x5A7FFFF7"})
    assert receiver.features == 0x5A7FFFF7


def test_features_accepts_bare_hex() -> None:
    """features 支持不带 0x 前缀的十六进制写法。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "5A7FFFF7"})
    assert receiver.features == 0x5A7FFFF7


def test_features_invalid_defaults_to_zero() -> None:
    """features 完全无法解析时按 0 处理。"""
    receiver = parse_txt_record("tv", "1.2.3.4", 7000, {"features": "not-a-number"})
    assert receiver.features == 0


class _FakeServiceInfo:
    """模拟 zeroconf 的 ServiceInfo。"""

    port = 7000
    properties = {
        b"deviceid": b"AA:BB:CC:DD:EE:FF",
        b"model": b"TCL55C6M",
        b"features": b"0x5A7FFFF7",
        b"flag": None,  # RFC 6763 的布尔属性：只有键没有等号
    }

    def parsed_addresses(self) -> list[str]:
        """返回示例地址。"""
        return ["192.168.1.50"]


class _FakeZeroconf:
    """模拟 zeroconf.Zeroconf，完全不做网络操作。"""

    def __init__(self, *args: object, **kwargs: object) -> None:
        """接受并忽略 zeroconf 的构造参数。"""

    def get_service_info(
        self, type_: str, name: str, timeout: int | None = None
    ) -> _FakeServiceInfo:
        """返回一条固定的假服务信息。"""
        return _FakeServiceInfo()

    def close(self) -> None:
        """模拟关闭 zeroconf 实例。"""


class _FakeBrowser:
    """模拟 zeroconf.ServiceBrowser，按真实 API 的约束做校验。"""

    def __init__(
        self,
        zc: object,
        type_: str,
        handler: object | None = None,
        listener: object | None = None,
        **kwargs: object,
    ) -> None:
        """校验服务类型与监听器传参方式，然后投递一条假服务。"""
        if "listeners" in kwargs:
            raise TypeError("__init__() got an unexpected keyword argument 'listeners'")
        if not type_.endswith(".local."):
            raise ValueError(f"Type {type_!r} must end with '.local.'")
        if listener is None:
            raise TypeError("ServiceBrowser 需要 listener= 传入监听器")
        listener.add_service(zc, type_, "客厅电视._airplay._tcp.local.")

    def cancel(self) -> None:
        """模拟取消浏览。"""


def test_discover_parses_stubbed_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """discover() 应把 mDNS 服务解析成接收端列表（离线打桩，不联网）。"""
    monkeypatch.setattr(zeroconf, "Zeroconf", _FakeZeroconf)
    monkeypatch.setattr(zeroconf, "ServiceBrowser", _FakeBrowser)
    receivers = discover(timeout=0.01)
    assert len(receivers) == 1
    receiver = receivers[0]
    assert receiver.device_id == "AA:BB:CC:DD:EE:FF"
    assert receiver.model == "TCL55C6M"
    assert receiver.address == "192.168.1.50"
    assert receiver.port == 7000
    assert receiver.features == 0x5A7FFFF7
    assert receiver.supports_mirroring is True
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_discovery.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.core.discovery'`

- [ ] **Step 3: 写实现**

`castbridge/core/discovery.py`：

```python
"""通过 mDNS 发现局域网内的 AirPlay 接收端。"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass
from typing import Mapping

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

SERVICE_TYPE = "_airplay._tcp.local."

FEATURE_VIDEO_MIRROR = 0x00000001
FEATURE_NEEDS_FAIRPLAY = 0x00004000


@dataclass(frozen=True)
class AirPlayReceiver:
    """一台 AirPlay 接收端（Apple TV / 第三方 AirPlay 2 电视）。"""

    name: str
    address: str
    port: int
    device_id: str = ""
    model: str = ""
    features: int = 0
    src_vers: str = ""
    vv: str = ""
    pk: str = ""

    @property
    def supports_mirroring(self) -> bool:
        """是否支持视频镜像（features 的 bit 0）。"""
        return bool(self.features & FEATURE_VIDEO_MIRROR)

    @property
    def needs_fairplay(self) -> bool:
        """是否需要 Apple FairPlay 握手（features 的 bit 14）。"""
        return bool(self.features & FEATURE_NEEDS_FAIRPLAY)


def _parse_features(raw: str) -> int:
    """解析 features 位掩码。

    真实设备发的是 ``0x`` 前缀的十六进制（``0x5A7FFFF7``）或十进制，两种都能
    正确解析。注意**裸十六进制按十进制解读**：``int(raw, 0)`` 只在没有前缀时
    才当十进制，所以 ``"4001"`` 解析成 4001 而不是 0x4001 —— 不要依赖裸
    十六进制这种写法。
    """
    raw = (raw or "").strip()
    if not raw:
        return 0
    try:
        return int(raw, 0)
    except ValueError:
        pass
    try:
        return int(raw, 16)
    except ValueError:
        LOGGER.warning("无法解析 features=%r，按 0 处理", raw)
        return 0


def parse_txt_record(
    name: str, address: str, port: int, txt: Mapping[str, str]
) -> AirPlayReceiver:
    """把 mDNS 的 TXT 记录解析成 AirPlayReceiver。"""
    txt = {str(k): str(v) for k, v in (txt or {}).items()}
    return AirPlayReceiver(
        name=name,
        address=address,
        port=port,
        device_id=txt.get("deviceid", ""),
        model=txt.get("model", ""),
        features=_parse_features(txt.get("features", "")),
        src_vers=txt.get("srcvers", ""),
        vv=txt.get("vv", ""),
        pk=txt.get("pk", ""),
    )


def _decode(value: bytes | None) -> str:
    """把 TXT 属性的字节值解码成文本；没有值的布尔属性返回空串。"""
    if value is None:
        return ""
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("utf-8", "replace")


def discover(timeout: float = 3.0) -> list[AirPlayReceiver]:
    """浏览 _airplay._tcp.local.，返回超时前发现的接收端列表。"""
    from zeroconf import ServiceBrowser, Zeroconf

    found: dict[str, AirPlayReceiver] = {}

    class _Listener:
        """zeroconf 的 ServiceListener 实现。"""

        def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """收到新服务时读取并解析它的 TXT 记录。"""
            try:
                info = zc.get_service_info(type_, name, timeout=int(timeout * 1000))
                if info is None:
                    return
                addresses = (
                    info.parsed_addresses()
                    if hasattr(info, "parsed_addresses")
                    else []
                )
                if not addresses:
                    raw = info.addresses or []
                    addresses = [socket.inet_ntoa(addr) for addr in raw]
                if not addresses:
                    return
                txt = {
                    _decode(key): _decode(value)
                    for key, value in (info.properties or {}).items()
                }
                receiver = parse_txt_record(
                    name, addresses[0], info.port or 7000, txt
                )
            except Exception:  # noqa: BLE001 - 单个服务失败不应中断扫描
                LOGGER.exception("读取服务信息失败: %s", name)
                return
            found[name] = receiver

        def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """服务信息更新时重新解析。"""
            self.add_service(zc, type_, name)

        def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """服务下线时从结果里移除。"""
            found.pop(name, None)

    zeroconf = Zeroconf()
    try:
        browser = ServiceBrowser(zeroconf, SERVICE_TYPE, listener=_Listener())
        time.sleep(timeout)
        browser.cancel()
    finally:
        zeroconf.close()

    return sorted(found.values(), key=lambda item: item.name)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_discovery.py -q`
Expected: PASS（9 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/core/discovery.py tests/unit/test_discovery.py
git commit -m "feat(core): 新增 mDNS 发现 AirPlay 接收端"
```

---

### Task 5: FLV 容器读写

**Files:**
- Create: `castbridge/sender/protocol/flv.py`
- Create: `tests/unit/test_flv.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `TAG_VIDEO = 9`、`CODEC_AVC = 7`
  - `class FlvError(ValueError)`
  - `@dataclass(frozen=True) class VideoTag`：`kind: str`（`"config"`/`"frame"`/`"end"`）、`dts_ms: int`、`pts_ms: int`、`keyframe: bool`、`data: bytes`
  - `class FlvReader`：`feed(chunk: bytes) -> list[VideoTag]`、属性 `tags: int`
  - `write_header() -> bytes`
  - `write_video_tag(kind: str, timestamp_ms: int, data: bytes, keyframe: bool = False, cts_ms: int = 0) -> bytes`

**上游来源**：本文件改编自 [MirrorBridge](https://github.com/draczer01/mirrorbridge) 的 `mirrorbridge/mirror/flv.py`（MIT 许可），文件头必须保留原版权声明并注明改编。

- [ ] **Step 1: 写失败测试**

`tests/unit/test_flv.py`：

```python
from castbridge.sender.protocol.flv import (
    FlvError,
    FlvReader,
    VideoTag,
    write_header,
    write_video_tag,
)


def test_reader_returns_config_then_frame() -> None:
    """应依次解出 config 与 frame 两个视频 tag。"""
    stream = write_header()
    stream += write_video_tag("config", 0, b"\x01\x64\x00\x1f", keyframe=True)
    stream += write_video_tag("frame", 33, b"\x00\x00\x00\x02\x65", keyframe=True)
    reader = FlvReader()
    tags = reader.feed(stream)
    assert [tag.kind for tag in tags] == ["config", "frame"]
    assert tags[0].data == b"\x01\x64\x00\x1f"
    assert tags[1].keyframe is True
    assert reader.tags == 2


def test_reader_handles_partial_chunks() -> None:
    """逐字节喂入也应解出完整的 tag。"""
    stream = write_header() + write_video_tag("frame", 40, b"\xaa\xbb", keyframe=True)
    reader = FlvReader()
    collected = []
    for index in range(len(stream)):
        collected.extend(reader.feed(stream[index : index + 1]))
    assert len(collected) == 1
    assert collected[0].data == b"\xaa\xbb"
    assert collected[0].dts_ms == 40


def test_non_frame_tag_is_ignored() -> None:
    """只有文件头时不应产出任何 tag。"""
    reader = FlvReader()
    assert reader.feed(write_header()) == []


def test_reader_rejects_non_flv_stream() -> None:
    """不是 FLV 开头的流必须抛 FlvError。"""
    reader = FlvReader()
    try:
        reader.feed(b"NOTFLV\x00\x00\x00\x09")
    except FlvError:
        return
    raise AssertionError("应当抛出 FlvError")


def test_video_tag_dataclass_defaults() -> None:
    """VideoTag 的字段应按位置顺序保存。"""
    tag = VideoTag("frame", 1, 2, False, b"x")
    assert tag.pts_ms == 2
    assert tag.keyframe is False


def test_reader_keeps_timestamps_unsigned() -> None:
    """FLV 的时间戳是无符号的：超过 2**31 毫秒（约 24.85 天）不能变成负数。

    负时间戳会一路带到发送热路径，把视频包的无符号 64 位时间戳字段炸掉。
    """
    stream = (
        write_header()
        + write_video_tag("frame", 0x80000000, b"\xaa\xbb", keyframe=True)
    )
    reader = FlvReader()
    tags = reader.feed(stream)
    assert len(tags) == 1
    assert tags[0].dts_ms == 0x80000000
    assert tags[0].pts_ms == 0x80000000


def test_reader_clamps_a_negative_composition_offset() -> None:
    """合成时间偏移把 pts 推成负数时要夹到 0，不能把负数带到下游。"""
    stream = (
        write_header()
        + write_video_tag(
            "frame", 0, b"\x00\x00\x00\x02\x65", keyframe=True, cts_ms=-100
        )
    )
    reader = FlvReader()
    tags = reader.feed(stream)
    assert len(tags) == 1
    assert tags[0].pts_ms == 0


def test_end_tag_uses_the_keyframe_frame_type() -> None:
    """序列结束包的帧类型字节必须是 0x17（FFmpeg 实测就是这么写的）。

    tag 布局：11 字节 tag 头 + 1 字节帧类型/codec + 1 字节 AVCVideoPacketType。
    """
    tag = write_video_tag("end", 0, b"")
    assert tag[11] == 0x17
    assert tag[12] == 2
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_flv.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.protocol.flv'`

- [ ] **Step 3: 写实现**

`castbridge/sender/protocol/flv.py` 顶部保留 MIT 声明：

```python
# SPDX-License-Identifier: MIT
#
# 本文件改编自 MirrorBridge (https://github.com/draczer01/mirrorbridge) 的
# mirrorbridge/mirror/flv.py。
#
# 原文件许可声明（MIT License）：
#
# Copyright (c) 2026 MirrorBridge contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# 改编内容：模块路径与包结构、模块与函数 docstring 译为中文、
# Optional[X] 标注改为 X | None、VideoTag 改为 @dataclass(frozen=True)、
# 补充测试与使用说明。
"""FLV 容器的读写。

AirPlay 镜像的视频不是裸 H.264，而是包在 FLV 里：每个 tag 自带长度，帧到齐即可用，
不用等下一帧来判定边界。tag 还带毫秒时间戳、关键帧标志，开头处带 FFmpeg 写出的 avcC。

布局（Adobe FLV 10.1, E.4）：9 字节头 "FLV" 01 flags offset，随后每个 tag 为
PreviousTagSize(u32) + type(8 音频 / 9 视频 / 18 脚本) + data size(u24) +
timestamp(u24 + 高位字节) + stream id(u24) + data。
视频 tag 的 data 以帧类型与 codec(7=AVC) 开头，再是 AVCPacketType
(0=avcC, 1=NAL 单元, 2=序列结束) 与 composition time offset(SI24, 毫秒)。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

TAG_VIDEO = 9
CODEC_AVC = 7
CONFIG, FRAME, END = "config", "frame", "end"
_ENHANCED_KINDS = {0: CONFIG, 1: FRAME, 2: END, 3: FRAME}


class FlvError(ValueError):
    """流不是带 H.264 的 FLV。"""


@dataclass(frozen=True)
class VideoTag:
    """一个已解出的视频 tag。"""

    kind: str
    dts_ms: int
    pts_ms: int
    keyframe: bool
    data: bytes


def _si24(data: bytes) -> int:
    value = int.from_bytes(data, "big")
    return value - (1 << 24) if value & 0x800000 else value


def _pts(timestamp: int, cts: bytes) -> int:
    """由 dts 与合成时间偏移算出 pts；算出来的负数一律夹到 0。

    FLV 里只有合成时间偏移是有符号的（24 位），时间戳本身是无符号的。
    偏移大到把 pts 推成负数时，负的显示时刻既没有意义也没有地方能表示 ——
    夹到 0 才不会把负数一路带到下游的时间戳字段里。
    """
    value = timestamp + _si24(cts)
    return value if value > 0 else 0


def _video_tag(data: bytes, timestamp: int) -> VideoTag | None:
    first = data[0]
    if first & 0x80:
        keyframe = (first >> 4) & 0x07 == 1
        packet = first & 0x0F
        if data[1:5] != b"avc1":
            raise FlvError(f"FFmpeg 发来的是 {bytes(data[1:5])!r}，不是 H.264")
        kind = _ENHANCED_KINDS.get(packet)
        if kind is None:
            return None
        if packet == 1:
            return VideoTag(kind, timestamp, _pts(timestamp, data[5:8]), keyframe, data[8:])
        return VideoTag(kind, timestamp, timestamp, keyframe, data[5:])
    if first & 0x0F != CODEC_AVC:
        raise FlvError(f"FLV 视频 codec 是 {first & 0x0F}，不是 H.264")
    if len(data) < 5:
        return None
    keyframe = first >> 4 == 1
    kind = {0: CONFIG, 1: FRAME, 2: END}.get(data[1])
    if kind is None:
        return None
    return VideoTag(kind, timestamp, _pts(timestamp, data[2:5]), keyframe, data[5:])


class FlvReader:
    """喂入字节流，每凑齐一个 tag 就返回。"""

    def __init__(self) -> None:
        """创建一个空的读取器。"""
        self._buf = bytearray()
        self._header_done = False
        self.tags = 0

    def feed(self, chunk: bytes) -> list[VideoTag]:
        """喂入字节流，每凑齐一个 tag 就返回。"""
        self._buf += chunk
        out: list[VideoTag] = []
        buf = self._buf
        pos = 0
        if not self._header_done:
            if len(buf) < 9:
                return out
            if buf[:3] != b"FLV":
                raise FlvError("流没有以 FLV 头开始")
            pos = struct.unpack_from(">I", buf, 5)[0] + 4
            if len(buf) < pos:
                return out
            self._header_done = True
        while len(buf) - pos >= 11:
            kind = buf[pos] & 0x1F
            size = int.from_bytes(buf[pos + 1 : pos + 4], "big")
            if len(buf) - pos < 11 + size + 4:
                break
            # FLV 的时间戳是**无符号**的：24 位低字节 + 1 字节高位扩展，
            # 合起来是 32 位无符号毫秒。曾按有符号处理，超过 2**31 毫秒
            # （约 24.85 天）就被当成负数，一路带到发送热路径上炸掉。
            timestamp = int.from_bytes(buf[pos + 4 : pos + 7], "big") | (buf[pos + 7] << 24)
            data = bytes(buf[pos + 11 : pos + 11 + size])
            pos += 11 + size + 4
            self.tags += 1
            if kind == TAG_VIDEO and data:
                tag = _video_tag(data, timestamp)
                if tag is not None:
                    out.append(tag)
        if pos:
            del buf[:pos]
        return out


def write_header() -> bytes:
    """只有视频轨的 FLV 头。"""
    return b"FLV\x01\x01" + struct.pack(">I", 9) + struct.pack(">I", 0)


def write_video_tag(
    kind: str, timestamp_ms: int, data: bytes, keyframe: bool = False, cts_ms: int = 0
) -> bytes:
    """一个 AVC 视频 tag 及其 PreviousTagSize。"""
    packet = {CONFIG: 0, FRAME: 1, END: 2}[kind]
    # 视频 tag 首字节 = 帧类型(高 4 位) | codec id(低 4 位)。序列结束包
    # （AVCVideoPacketType=2）按 FLV 规范要用帧类型 1，实测 FFmpeg 写出来的
    # 也是 0x17；当成帧间帧（0x27）会让一部分解复用器不认这个 tag。
    frame_type = 0x10 if (keyframe or kind in (CONFIG, END)) else 0x20
    body = bytes([frame_type | CODEC_AVC, packet])
    body += (cts_ms & 0xFFFFFF).to_bytes(3, "big") + data
    ts = timestamp_ms & 0xFFFFFFFF
    header = bytes([TAG_VIDEO]) + len(body).to_bytes(3, "big") + (ts & 0xFFFFFF).to_bytes(3, "big")
    header += bytes([ts >> 24]) + b"\x00\x00\x00"
    return header + body + struct.pack(">I", 11 + len(body))
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_flv.py -q`
Expected: PASS（5 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/protocol/flv.py tests/unit/test_flv.py
git commit -m "feat(sender): 新增 FLV 容器读写（改编自 MirrorBridge，MIT）"
```

---

### Task 6: avcC 记录与 SPS 解析

**Files:**
- Create: `castbridge/sender/protocol/h264.py`
- Create: `tests/unit/test_h264.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `@dataclass(frozen=True) class AvcConfig`：`data: bytes`（完整 avcC 记录）、`width: int`、`height: int`、`profile: int`、`level: int`、`sps: bytes`、`pps: bytes`
  - `parse_avcc(data: bytes) -> AvcConfig`
  - `build_avcc(sps: bytes, pps: bytes) -> bytes`
  - `iter_nal_units(payload: bytes) -> list[bytes]`（FLV 帧负载是 4 字节长度前缀的 NAL 序列）

- [ ] **Step 1: 写失败测试**

`tests/unit/test_h264.py`：

```python
from castbridge.sender.protocol.h264 import (
    build_avcc,
    iter_nal_units,
    parse_avcc,
)

# 由 FFmpeg (libx264, 320x240, ultrafast) 实际产出的 SPS/PPS
SPS = bytes.fromhex("67f4000b91968141fb0110000003001000000300a8f142aa00")
PPS = bytes.fromhex("68ce0f1920")

# 由 FFmpeg (libx264, 1920x1080, ultrafast) 实际产出的 SPS/PPS
SPS_1080P = bytes.fromhex("67f40028919680780227e270110000030001000003003c0f1832a0")
PPS_1080P = bytes.fromhex("68ce0f19")

# 由 FFmpeg (libx264, 640x360, yuv422p, medium) 实际产出的 SPS/PPS（High 4:2:2）
SPS_422 = bytes.fromhex("677a001ebcd940a02ff89c0440000003004000000f03c58b6580")
PPS_422 = bytes.fromhex("68ebe3cb22")


def test_parse_avcc_reads_sps_and_pps() -> None:
    """应从 avcC 里取出 SPS/PPS 并解析出 profile、level 与分辨率。"""
    avcc = build_avcc(SPS, PPS)
    config = parse_avcc(avcc)
    assert config.sps == SPS
    assert config.pps == PPS
    assert config.profile == 244
    assert config.level == 11
    assert (config.width, config.height) == (320, 240)


def test_parse_avcc_applies_frame_cropping() -> None:
    """高度不是 16 的整数倍时必须按裁剪区域修正，1080p 不能被算成 1088。"""
    config = parse_avcc(build_avcc(SPS_1080P, PPS_1080P))
    assert (config.width, config.height) == (1920, 1080)


def test_parse_avcc_handles_422_chroma() -> None:
    """4:2:2 的裁剪单位与 4:2:0 不同，必须单独处理（H.264 表 6-1）。"""
    config = parse_avcc(build_avcc(SPS_422, PPS_422))
    assert (config.width, config.height) == (640, 360)


def test_build_avcc_roundtrip() -> None:
    """构造出的 avcC 应以版本 1 开头并包含 SPS/PPS。"""
    avcc = build_avcc(SPS, PPS)
    assert avcc[0] == 1  # configurationVersion
    assert len(avcc) > 7


def test_iter_nal_units_splits_by_length() -> None:
    """4 字节长度前缀的 NAL 序列应被正确拆分。"""
    payload = b"\x00\x00\x00\x02\x65\x88" + b"\x00\x00\x00\x03\x41\x9a\x00"
    units = iter_nal_units(payload)
    assert units == [b"\x65\x88", b"\x41\x9a\x00"]


def test_iter_nal_units_empty_payload() -> None:
    """空负载应返回空列表。"""
    assert iter_nal_units(b"") == []


def test_parse_avcc_rejects_truncated() -> None:
    """截断的 avcC 必须抛 ValueError。"""
    try:
        parse_avcc(b"\x01\x64\x00\x1f")
    except ValueError:
        return
    raise AssertionError("应当对截断的 avcC 抛 ValueError")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_h264.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.protocol.h264'`

- [ ] **Step 3: 写实现**

`castbridge/sender/protocol/h264.py`：

```python
"""H.264 的 avcC 记录构造与 SPS 解析。"""

from __future__ import annotations

import struct
from dataclasses import dataclass

_EXTENDED_PROFILES = (
    100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135,
)

# H.264 表 6-1：各色度格式的 SubWidthC / SubHeightC。
# 4:2:0 是 (2, 2)，4:2:2 是 (2, 1)，4:4:4 是 (1, 1) —— 不能一律当成 4:2:0。
_SUB_WIDTH_HEIGHT = {
    1: (2, 2),  # 4:2:0
    2: (2, 1),  # 4:2:2
    3: (1, 1),  # 4:4:4
}


@dataclass(frozen=True)
class AvcConfig:
    """一段 H.264 配置（avcC）。"""

    data: bytes
    width: int
    height: int
    profile: int
    level: int
    sps: bytes
    pps: bytes


class _BitReader:
    """按位读取 RBSP。"""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read(self, count: int) -> int:
        value = 0
        for _ in range(count):
            byte_index = self._pos >> 3
            if byte_index >= len(self._data):
                raise ValueError("SPS 数据不足")
            bit = (self._data[byte_index] >> (7 - (self._pos & 7))) & 1
            value = (value << 1) | bit
            self._pos += 1
        return value

    def bit(self) -> int:
        return self.read(1)

    def ue(self) -> int:
        """无符号指数哥伦布。"""
        zeros = 0
        while self.bit() == 0:
            zeros += 1
            if zeros > 32:
                raise ValueError("ue(v) 过长")
        if zeros == 0:
            return 0
        return (1 << zeros) - 1 + self.read(zeros)

    def se(self) -> int:
        """有符号指数哥伦布。"""
        k = self.ue()
        return -(k // 2) if k % 2 == 0 else (k + 1) // 2


def _rbsp_trailing(data: bytes) -> bytes:
    """去掉 NAL 头 1 字节，并去掉 emulation prevention 的 0x03。"""
    payload = data[1:] if data else b""
    out = bytearray()
    zeros = 0
    for byte in payload:
        if zeros >= 2 and byte == 0x03:
            zeros = 0
            continue
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def _parse_sps(sps: bytes) -> tuple[int, int, int, int]:
    """返回 (profile_idc, level_idc, width, height)。"""
    reader = _BitReader(_rbsp_trailing(sps))
    profile_idc = reader.read(8)
    reader.read(8)  # constraint flags + reserved
    level_idc = reader.read(8)
    reader.ue()  # seq_parameter_set_id

    chroma_format_idc = 1
    separate_colour_plane_flag = 0
    if profile_idc in _EXTENDED_PROFILES:
        chroma_format_idc = reader.ue()
        if chroma_format_idc == 3:
            separate_colour_plane_flag = reader.bit()
        reader.ue()  # bit_depth_luma_minus8
        reader.ue()  # bit_depth_chroma_minus8
        reader.bit()  # qpprime_y_zero_transform_bypass_flag
        if reader.bit():  # seq_scaling_matrix_present_flag
            count = 8 if chroma_format_idc != 3 else 12
            for position in range(count):
                if reader.bit():
                    size = 16 if position < 6 else 64
                    last = 8
                    next_scale = 8
                    for _ in range(size):
                        if next_scale != 0:
                            next_scale = (last + reader.se() + 256) % 256
                        last = next_scale if next_scale != 0 else last

    reader.ue()  # log2_max_frame_num_minus4
    poc_type = reader.ue()
    if poc_type == 0:
        reader.ue()  # log2_max_pic_order_cnt_lsb_minus4
    elif poc_type == 1:
        reader.bit()
        reader.se()
        reader.se()
        for _ in range(reader.ue()):
            reader.se()
    reader.ue()  # max_num_ref_frames
    reader.bit()  # gaps_in_frame_num_value_allowed_flag
    width_mbs_minus1 = reader.ue()
    height_map_units_minus1 = reader.ue()
    frame_mbs_only = reader.bit()
    if not frame_mbs_only:
        reader.bit()  # mb_adaptive_frame_field_flag
    reader.bit()  # direct_8x8_inference_flag
    crop_left = crop_right = crop_top = crop_bottom = 0
    if reader.bit():  # frame_cropping_flag
        crop_left = reader.ue()
        crop_right = reader.ue()
        crop_top = reader.ue()
        crop_bottom = reader.ue()

    width = (width_mbs_minus1 + 1) * 16
    height = (2 - frame_mbs_only) * (height_map_units_minus1 + 1) * 16

    # 按 H.264 规范 7.4.2.1.1 扣除裁剪区域：高度不是 16 的整数倍时
    # （例如 1080p 实际是 1088 行裁掉 8 行），不扣就会多报 8 行。
    chroma_array_type = 0 if separate_colour_plane_flag else chroma_format_idc
    if chroma_array_type == 0:
        crop_unit_x = 1
        crop_unit_y = 2 - frame_mbs_only
    else:
        sub_width, sub_height = _SUB_WIDTH_HEIGHT[chroma_array_type]
        crop_unit_x = sub_width
        crop_unit_y = sub_height * (2 - frame_mbs_only)
    width -= crop_unit_x * (crop_left + crop_right)
    height -= crop_unit_y * (crop_top + crop_bottom)
    return profile_idc, level_idc, width, height


def build_avcc(sps: bytes, pps: bytes) -> bytes:
    """用 SPS/PPS 构造 avcC 记录。"""
    if not sps or not pps:
        raise ValueError("SPS 与 PPS 都不能为空")
    return (
        b"\x01"
        + sps[1:4]
        + b"\xff"
        + b"\xe1"
        + len(sps).to_bytes(2, "big")
        + sps
        + b"\x01"
        + len(pps).to_bytes(2, "big")
        + pps
    )


def parse_avcc(data: bytes) -> AvcConfig:
    """解析 avcC 记录，取出 SPS/PPS 与分辨率。"""
    if not data or len(data) < 7:
        raise ValueError("avcC 记录过短")
    if data[0] != 1:
        raise ValueError(f"avcC 版本不是 1：{data[0]}")
    num_sps = data[5] & 0x1F
    offset = 6
    sps_list: list[bytes] = []
    for _ in range(num_sps):
        if offset + 2 > len(data):
            raise ValueError("avcC 中 SPS 长度越界")
        length = int.from_bytes(data[offset : offset + 2], "big")
        offset += 2
        if offset + length > len(data):
            raise ValueError("avcC 中 SPS 数据越界")
        sps_list.append(data[offset : offset + length])
        offset += length
    if not sps_list:
        raise ValueError("avcC 中没有 SPS")
    if offset >= len(data):
        raise ValueError("avcC 缺少 PPS 数量")
    num_pps = data[offset]
    offset += 1
    pps_list: list[bytes] = []
    for _ in range(num_pps):
        if offset + 2 > len(data):
            raise ValueError("avcC 中 PPS 长度越界")
        length = int.from_bytes(data[offset : offset + 2], "big")
        offset += 2
        if offset + length > len(data):
            raise ValueError("avcC 中 PPS 数据越界")
        pps_list.append(data[offset : offset + length])
        offset += length
    if not pps_list:
        raise ValueError("avcC 中没有 PPS")

    profile_idc, level_idc, width, height = _parse_sps(sps_list[0])
    return AvcConfig(
        data=bytes(data),
        width=width,
        height=height,
        profile=profile_idc,
        level=level_idc,
        sps=sps_list[0],
        pps=pps_list[0],
    )


def iter_nal_units(payload: bytes) -> list[bytes]:
    """把 FLV 帧负载（4 字节长度前缀的 NAL 序列）拆成 NAL 列表。"""
    units: list[bytes] = []
    offset = 0
    while offset + 4 <= len(payload):
        length = struct.unpack_from(">I", payload, offset)[0]
        offset += 4
        if offset + length > len(payload):
            break
        units.append(payload[offset : offset + length])
        offset += length
    return units
```

> 这套 SPS 位域解析已经用真实 SPS（FFmpeg 产出）实测通过，覆盖四条色度路径：
> - 4:2:0 Baseline（profile_idc=66，chroma_format_idc 缺省为 1）：320×240 → level=13、640×480 → 30、1280×720 → 31、1920×1080 → 40、3840×2160 → 51，宽高全对。
> - 4:2:0 High（profile_idc=100，显式 chroma_format_idc=1）：1280×720 / 1920×1080 / 3840×2160 宽高全对。
> - 4:4:4（profile_idc=244，显式 chroma_format_idc=3）：五个分辨率宽高全对。
> - 4:2:2（profile_idc=122，显式 chroma_format_idc=2）：640×360 宽高全对。
>
> 仓库内固化了两条真实 SPS 的回归用例（4:4:4 与 4:2:2）；4:2:0 的两条路径由控制器在本机外部实测，CI 内无等价用例。
>
> 两个坑都已经踩过并修掉：① **frame cropping 未扣除** —— 高度不是 16 的整数倍时（1080p、360p 等）必须按规范 7.4.2.1.1 扣除裁剪区域，否则 1080p 会被算成 1088；② **4:2:2 的裁剪单位与 4:2:0 不同** —— H.264 表 6-1 规定 4:2:0 是 (2,2)、4:2:2 是 (2,1)、4:4:4 是 (1,1)，把 4:2:2 一律当 4:2:0 会让 640×360 被算成 640×352。
>
> 若换用别的 SPS 出现偏差，**以测试为准调整 `_parse_sps` 的位偏移**，不要修改测试里的期望值。

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_h264.py -q`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/protocol/h264.py tests/unit/test_h264.py
git commit -m "feat(sender): 新增 avcC 记录构造与 SPS 解析"
```
---

### Task 7: 会话密钥派生与 ChaCha20-Poly1305 密封

**Files:**
- Create: `castbridge/sender/protocol/seal.py`
- Create: `tests/unit/test_seal.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `derive_session_key(shared_secret: bytes, salt: bytes, info: bytes) -> bytes`（HKDF-SHA256，输出 32 字节）
  - `@dataclass(frozen=True) class SealedFrame`：`counter: int`、`ciphertext: bytes`、`tag: bytes`；方法 `to_bytes() -> bytes`（counter 8 字节大端 + ciphertext + tag）
  - `class Sealer`：`__init__(key: bytes)`；`seal(plaintext: bytes, counter: int) -> SealedFrame`；`open(sealed: SealedFrame) -> bytes`；`seal_raw(plaintext: bytes, counter: int) -> bytes`（counter||ciphertext||tag 连续字节，供流式发送）

- [ ] **Step 1: 写失败测试**

`tests/unit/test_seal.py`：

```python
import pytest
from cryptography.exceptions import InvalidTag

from castbridge.sender.protocol.seal import (
    SealedFrame,
    Sealer,
    derive_session_key,
)


def test_derive_session_key_is_deterministic() -> None:
    """同样的输入必须派生出同样的 32 字节密钥。"""
    key_a = derive_session_key(b"secret", b"salt", b"info")
    key_b = derive_session_key(b"secret", b"salt", b"info")
    assert key_a == key_b
    assert len(key_a) == 32


def test_derive_session_key_depends_on_all_inputs() -> None:
    """共享密钥、salt、info 任一变化都必须派生出不同的密钥。"""
    base = derive_session_key(b"secret", b"salt", b"info")
    assert derive_session_key(b"other", b"salt", b"info") != base
    assert derive_session_key(b"secret", b"other", b"info") != base
    assert derive_session_key(b"secret", b"salt", b"other") != base


def test_seal_open_roundtrip() -> None:
    """密封后应能原样解封。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello airplay", 1)
    assert sealer.open(sealed) == b"hello airplay"


def test_sealed_frame_carries_counter() -> None:
    """密封帧要带着计数器，且能原样序列化往返。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"data", 7)
    assert sealed.counter == 7
    assert SealedFrame.from_bytes(sealed.to_bytes()).counter == 7


def test_open_rejects_tampered_ciphertext() -> None:
    """密文被篡改必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    broken = SealedFrame(sealed.counter, b"X" + sealed.ciphertext[1:], sealed.tag)
    try:
        sealer.open(broken)
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_open_rejects_wrong_counter() -> None:
    """计数器不对必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    try:
        sealer.open(SealedFrame(2, sealed.ciphertext, sealed.tag))
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_seal_raw_is_prefixed_with_counter() -> None:
    """连续字节形式必须是 counter 开头。"""
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert int.from_bytes(raw[:8], "big") == 9
    assert len(raw) > 8


def test_seal_raw_puts_the_tag_in_the_last_16_bytes() -> None:
    """Poly1305 tag 必须落在最后 16 字节 —— 接收端就是从尾部切它的。

    断言必须**直接比对 AEAD 出来的 tag**，不能拿 ``SealedFrame.from_bytes(raw).tag``
    来比：from_bytes 自己就是从尾部切 16 字节当 tag 的，两边恒等、证明力为零 ——
    把线格式改成 ``counter‖tag‖ciphertext`` 它照样绿。
    """
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert len(raw) == 8 + len(b"abc") + 16
    assert raw[-16:] == sealer.seal(b"abc", 9).tag
    # 往返：尾部那 16 字节必须真的能当 tag 用
    assert sealer.open(SealedFrame.from_bytes(raw)) == b"abc"


def test_seal_rejects_a_counter_out_of_range() -> None:
    """计数器越界必须抛 ValueError，而不是 struct 抛的英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(ValueError):
        sealer.seal(b"data", -1)
    with pytest.raises(ValueError):
        sealer.seal(b"data", 1 << 64)


def test_seal_rejects_a_non_integer_counter() -> None:
    """计数器不是整数时必须抛 TypeError，不能让 struct 抛英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(TypeError):
        sealer.seal(b"data", "1")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_seal.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.protocol.seal'`

- [ ] **Step 3: 写实现**

`castbridge/sender/protocol/seal.py`：

```python
"""会话密钥派生与 ChaCha20-Poly1305 密封。

AirPlay 镜像的每帧都用「计数器派生的 nonce」加密，接收方按同一计数器解密。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_LENGTH = 32
NONCE_LENGTH = 12
TAG_LENGTH = 16


def derive_session_key(shared_secret: bytes, salt: bytes, info: bytes) -> bytes:
    """由 pair-verify 的共享密钥派生会话密钥。"""
    return HKDF(
        algorithm=SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        info=info,
    ).derive(shared_secret)


def _counter_bytes(counter: int) -> bytes:
    """把计数器编成 8 字节大端；非法值在这里就被挡住。

    计数器必须是 0..2**64-1 的整数。越界时 struct 抛的是英文的 struct.error，
    那种异常既不继承 ValueError、也没有中文说明，调用方既接不住也看不懂。
    """
    if isinstance(counter, bool) or not isinstance(counter, int):
        raise TypeError(f"计数器必须是整数，收到 {type(counter).__name__}")
    if not 0 <= counter <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError(f"计数器必须在 0 到 2**64-1 之间，收到 {counter}")
    return struct.pack(">Q", counter)


def _nonce(counter: int) -> bytes:
    """计数器转 12 字节 nonce：4 字节零 + 8 字节大端计数器。"""
    return b"\x00" * 4 + _counter_bytes(counter)


@dataclass(frozen=True)
class SealedFrame:
    """一帧密封后的数据。"""

    counter: int
    ciphertext: bytes
    tag: bytes

    def to_bytes(self) -> bytes:
        """序列化为 counter||ciphertext||tag 的连续字节。"""
        return _counter_bytes(self.counter) + self.ciphertext + self.tag

    @staticmethod
    def from_bytes(data: bytes) -> SealedFrame:
        """从 counter||ciphertext||tag 的连续字节还原。"""
        if len(data) < 8 + TAG_LENGTH:
            raise ValueError("密封数据过短")
        counter = struct.unpack_from(">Q", data, 0)[0]
        tag = data[-TAG_LENGTH:]
        ciphertext = data[8:-TAG_LENGTH]
        return SealedFrame(counter, ciphertext, tag)


class Sealer:
    """按帧计数器密封与解封。

    安全前置条件：同一把密钥下，计数器必须**严格单调递增**且不得回绕。
    nonce 完全由计数器派生，同一计数器用两次会让两次密封产生完全相同的密文，
    构成 two-time-pad 泄露。计数器由调用方（发送会话）负责保证。
    """

    def __init__(self, key: bytes) -> None:
        """用 32 字节会话密钥创建密封器。"""
        if len(key) != KEY_LENGTH:
            raise ValueError(f"密钥必须是 {KEY_LENGTH} 字节，收到 {len(key)}")
        self._aead = ChaCha20Poly1305(key)

    def seal(self, plaintext: bytes, counter: int) -> SealedFrame:
        """密封一帧；counter 在同一密钥下必须严格单调递增。"""
        sealed = self._aead.encrypt(_nonce(counter), plaintext, None)
        return SealedFrame(counter, sealed[:-TAG_LENGTH], sealed[-TAG_LENGTH:])

    def open(self, sealed: SealedFrame) -> bytes:
        """解封一帧；密文或计数器不匹配时抛 InvalidTag。"""
        return self._aead.decrypt(
            _nonce(sealed.counter), sealed.ciphertext + sealed.tag, None
        )

    def seal_raw(self, plaintext: bytes, counter: int) -> bytes:
        """密封并序列化成 counter||ciphertext||tag；counter 同样必须单调递增。"""
        return self.seal(plaintext, counter).to_bytes()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_seal.py -q`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/protocol/seal.py tests/unit/test_seal.py
git commit -m "feat(sender): 新增会话密钥派生与 ChaCha20-Poly1305 密封"
```

---

### Task 8: 配对凭据、TLV8 编解码与传输层

**Files:**
- Create: `castbridge/sender/protocol/hap.py`
- Create: `tests/unit/test_hap.py`

**Interfaces:**
- Consumes: `castbridge.core.logging.get_logger`
- Produces:
  - `@dataclass(frozen=True) class PairingCredentials`：`device_id: str`、`name: str`、`ltpk: bytes`、`ltsk: bytes`、`atv_id: bytes`、`client_id: bytes`；方法 `to_dict() -> dict[str, str]`、`from_dict(data: dict[str, str]) -> PairingCredentials`
  - `class PairingError(RuntimeError)`
  - `def encode_tlv8(data: dict) -> bytes`（TLV8 编码，底层用 pyatv 的 `hap_tlv8.write_tlv`；`IntEnum` 值自动转成小端字节）
  - `def decode_tlv8(payload: bytes) -> dict`（TLV8 解码；**自行校验 tag/length/value 结构**，负载非法时抛 `PairingError`；返回原始字节值）
  - `def describe_error(payload: bytes) -> str | None`（从错误 TLV 里取出可读错误文本；不是错误则返回 `None`）
  - `class HapTransport(Protocol)`：`async def post(path: str, payload: bytes) -> bytes`
  - `class HttpHapTransport`：`__init__(address: str, port: int, timeout: float = 10.0)`，实现 `post`

> **pyatv 0.18.0 的 `hap_tlv8` 实测事实**（控制器已核对源码并验证）：① HAP 的 State TLV（类型 6）在 pyatv 里叫 **`TlvValue.SeqNo`**，没有 `TlvValue.State`；② `write_tlv` 要求**所有值都是字节**（内部取 `len(value)`），传枚举会抛 `TypeError`，所以枚举必须由 `encode_tlv8` 转成小端字节；③ `read_tlv` **不做任何结构校验** —— `read_tlv(b"\xff\xff\xff")` 返回 `{255: b"\xff"}` 而不抛异常，`read_tlv(b"\x01")` 抛 `IndexError`，所以「非法负载抛 `PairingError`」这条契约必须由 `decode_tlv8` 自行实现结构校验来兑现；④ 解出来的 TLV 值是**字节**，`ErrorCode(code)` 需要先 `int.from_bytes(code, "little")` 才能翻译出枚举名。

**范围说明（重要）**：本任务只交付**配对所需的基础件**——凭据模型、TLV8 编解码、错误翻译与 HTTP 传输层。完整的 HAP 握手（`pair-setup` 的 M1–M4 与 `pair-verify`）依赖真实电视才能验证，**放到 M2 完成**。M1 的端到端测试走假电视桩，假电视不校验配对，因此不受影响。本任务不得出现返回空值或 `NotImplementedError` 的占位函数。

- [ ] **Step 1: 写失败测试**

`tests/unit/test_hap.py`：

```python
import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from castbridge.sender.protocol.hap import (
    HttpHapTransport,
    PairingCredentials,
    PairingError,
    decode_tlv8,
    describe_error,
    encode_tlv8,
)


def _credentials() -> PairingCredentials:
    """构造一组固定的配对凭据。"""
    return PairingCredentials(
        device_id="AA:BB:CC:DD:EE:FF",
        name="客厅电视",
        ltpk=b"\x01" * 32,
        ltsk=b"\x02" * 32,
        atv_id=b"\x03" * 32,
        client_id=b"\x04" * 32,
    )


def test_credentials_roundtrip_through_dict() -> None:
    """凭据经字典往返后应完全相等。"""
    restored = PairingCredentials.from_dict(_credentials().to_dict())
    assert restored == _credentials()


def test_credentials_dict_is_json_safe() -> None:
    """凭据字典必须能被 JSON 序列化。"""
    data = _credentials().to_dict()
    assert all(isinstance(value, str) for value in data.values())
    assert json.loads(json.dumps(data))["name"] == "客厅电视"


def test_tlv8_roundtrip() -> None:
    """TLV8 编码后应能原样解回。

    注意 pyatv 0.18.0 里 HAP 的 State TLV（类型 6）叫 ``TlvValue.SeqNo``，
    没有 ``TlvValue.State``；枚举值由 ``encode_tlv8`` 自动转成小端字节。
    """
    from pyatv.auth.hap_tlv8 import Method, State, TlvValue

    payload = encode_tlv8(
        {
            TlvValue.Method: Method.PairSetup,
            TlvValue.SeqNo: State.M1,
            TlvValue.PublicKey: b"\x11\x22\x33",
        }
    )
    decoded = decode_tlv8(payload)
    assert decoded[TlvValue.PublicKey] == b"\x11\x22\x33"
    assert decoded[TlvValue.SeqNo] == b"\x01"


def test_decode_tlv8_rejects_garbage() -> None:
    """长度字段越界的负载必须抛 PairingError。"""
    try:
        decode_tlv8(b"\xff\xff\xff")
    except PairingError:
        return
    raise AssertionError("应当抛出 PairingError")


def test_decode_tlv8_rejects_truncated() -> None:
    """被截断的 TLV8 负载必须抛 PairingError。"""
    try:
        decode_tlv8(b"\x01")
    except PairingError:
        return
    raise AssertionError("应当抛出 PairingError")


def test_describe_error_reads_error_code() -> None:
    """错误 TLV 应翻译成可读的枚举名。"""
    from pyatv.auth.hap_tlv8 import ErrorCode, TlvValue

    payload = encode_tlv8({TlvValue.Error: ErrorCode.Authentication})
    assert "Authentication" in (describe_error(payload) or "")


def test_describe_error_returns_none_for_normal_payload() -> None:
    """不是错误负载时返回 None。"""
    from pyatv.auth.hap_tlv8 import Method, State, TlvValue

    payload = encode_tlv8({TlvValue.Method: Method.PairSetup, TlvValue.SeqNo: State.M1})
    assert describe_error(payload) is None


def test_describe_error_returns_none_for_corrupt_payload() -> None:
    """损坏的负载不能凭空造出错误码，必须与 decode_tlv8 的结论一致。"""
    assert describe_error(b"\x07\x05\x01") is None


def test_http_transport_posts_payload() -> None:
    """HTTP 传输层应把负载 POST 到指定路径。"""
    received: dict[str, bytes] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 的约定
            length = int(self.headers.get("Content-Length", "0"))
            received["path"] = self.path.encode()
            received["body"] = self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *args) -> None:
            return

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        transport = HttpHapTransport("127.0.0.1", server.server_port)
        response = asyncio.run(transport.post("/pair-setup", b"hello"))
    finally:
        server.shutdown()
        server.server_close()

    assert response == b"ok"
    assert received["path"] == b"/pair-setup"
    assert received["body"] == b"hello"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_hap.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.protocol.hap'`

- [ ] **Step 3: 写实现**

`castbridge/sender/protocol/hap.py`：

```python
"""HAP 配对的基础件：凭据模型、TLV8 编解码、错误翻译与 HTTP 传输层。

完整的 pair-setup / pair-verify 握手需要真实电视才能验证，放在 M2 完成。
TLV8 的编解码复用 MIT 的 pyatv（pyatv.auth.hap_tlv8）。
"""

from __future__ import annotations

import asyncio
import base64
from dataclasses import dataclass
from enum import IntEnum
from typing import Protocol

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

PAIR_SETUP_PATH = "/pair-setup"
PAIR_VERIFY_PATH = "/pair-verify"


class PairingError(RuntimeError):
    """配对相关操作失败。"""


def _b64(data: bytes) -> str:
    """把字节编码成 base64 文本。"""
    return base64.b64encode(data).decode("ascii")


def _unb64(data: str) -> bytes:
    """把 base64 文本解码回字节。"""
    return base64.b64decode(data.encode("ascii"))


@dataclass(frozen=True)
class PairingCredentials:
    """与一台接收端建立的 HAP 配对凭据。"""

    device_id: str
    name: str
    ltpk: bytes
    ltsk: bytes
    atv_id: bytes
    client_id: bytes

    def to_dict(self) -> dict[str, str]:
        """转成可 JSON 序列化的形式（字节用 base64）。"""
        return {
            "device_id": self.device_id,
            "name": self.name,
            "ltpk": _b64(self.ltpk),
            "ltsk": _b64(self.ltsk),
            "atv_id": _b64(self.atv_id),
            "client_id": _b64(self.client_id),
        }

    @staticmethod
    def from_dict(data: dict[str, str]) -> PairingCredentials:
        """从字典还原凭据；字段不是合法 base64 时抛 PairingError。"""
        try:
            return PairingCredentials(
                device_id=data.get("device_id", ""),
                name=data.get("name", ""),
                ltpk=_unb64(data.get("ltpk", "")),
                ltsk=_unb64(data.get("ltsk", "")),
                atv_id=_unb64(data.get("atv_id", "")),
                client_id=_unb64(data.get("client_id", "")),
            )
        except ValueError as exc:
            raise PairingError(f"配对凭据格式非法：{exc}") from exc


def encode_tlv8(data: dict) -> bytes:
    """把 TLV8 字典编码成字节；枚举值按小端整数编码。

    pyatv 的 ``write_tlv`` 要求所有值都是字节（它内部要取 ``len(value)``），
    所以这里先把 ``IntEnum``（Method / State / ErrorCode）转成小端字节。
    """
    from pyatv.auth.hap_tlv8 import write_tlv

    payload = {
        int(key): value.to_bytes(1, "little") if isinstance(value, IntEnum) else value
        for key, value in data.items()
    }
    try:
        return write_tlv(payload)
    except Exception as exc:  # noqa: BLE001 - 统一转成 PairingError
        raise PairingError(f"TLV8 编码失败：{exc}") from exc


def decode_tlv8(payload: bytes) -> dict:
    """解码 TLV8 字节，非法负载抛 PairingError。

    pyatv 的 ``read_tlv`` 不做结构校验（长度字段越界也只是把值截短），
    所以这里先自己走一遍 tag/length/value 结构，确认合法再交给它解码。
    返回的字典是原始字节值，调用方按 TLV 类型自行解释。
    """
    from pyatv.auth.hap_tlv8 import read_tlv

    if not payload:
        raise PairingError("TLV8 负载为空")
    pos = 0
    while pos < len(payload):
        if pos + 2 > len(payload):
            raise PairingError(f"TLV8 负载在偏移 {pos} 处被截断")
        length = payload[pos + 1]
        if pos + 2 + length > len(payload):
            raise PairingError(f"TLV8 长度字段越界：偏移 {pos}，长度 {length}")
        pos += 2 + length
    try:
        return read_tlv(payload)
    except Exception as exc:  # noqa: BLE001 - 统一转成 PairingError
        raise PairingError(f"TLV8 解码失败：{exc}") from exc


def describe_error(payload: bytes) -> str | None:
    """若负载里带错误码，返回可读的错误文本；否则返回 None。

    走的是本模块自己的 ``decode_tlv8``（而不是 pyatv 不校验结构的 ``read_tlv``），
    否则一份损坏的负载会被截短后翻译成一个看起来合法的错误码，与
    ``decode_tlv8`` 对同一份负载的结论矛盾。
    """
    from pyatv.auth.hap_tlv8 import ErrorCode, TlvValue

    try:
        decoded = decode_tlv8(payload)
    except PairingError:
        return None
    raw = decoded.get(TlvValue.Error)
    if raw is None:
        return None
    code = int.from_bytes(raw, "little")
    try:
        return ErrorCode(code).name
    except ValueError:
        return str(code)


class HapTransport(Protocol):
    """HAP 端点需要的最小 HTTP 能力。"""

    async def post(self, path: str, payload: bytes) -> bytes:
        """向指定路径 POST 二进制负载并返回响应体。"""
        ...


class HttpHapTransport:
    """用标准库 http.client 直连设备的 HAP 端点。"""

    def __init__(self, address: str, port: int, timeout: float = 10.0) -> None:
        """记录设备地址、端口与超时。"""
        self.address = address
        self.port = port
        self.timeout = timeout

    async def post(self, path: str, payload: bytes) -> bytes:
        """异步 POST 二进制负载；实际请求放在线程里执行。"""
        import http.client

        def _do() -> bytes:
            connection = http.client.HTTPConnection(
                self.address, self.port, timeout=self.timeout
            )
            try:
                connection.request(
                    "POST",
                    path,
                    body=payload,
                    headers={"Content-Type": "application/octet-stream"},
                )
                response = connection.getresponse()
                return response.read()
            finally:
                connection.close()

        return await asyncio.to_thread(_do)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_hap.py -q`
Expected: PASS（9 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/protocol/hap.py tests/unit/test_hap.py
git commit -m "feat(sender): 新增配对凭据、TLV8 编解码与传输层"
```
---

### Task 9: 最小 bplist00 写入器

**Files:**
- Create: `castbridge/sender/protocol/plist.py`
- Create: `tests/unit/test_plist.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `dumps(obj: object) -> bytes`（二进制 plist，`bplist00` 开头）
  - `loads(data: bytes) -> object`（用标准库 `plistlib` 解析；失败抛 `ValueError`）

**格式要点**（已实测验证，勿凭记忆改动）：

| 类型 | 编码 |
|---|---|
| 布尔 | `0x08` / `0x09` |
| 整数 | `0x10`+1字节、`0x11`+2字节、`0x12`+4字节、`0x13`+8字节**有符号**（负数一律用 8 字节） |
| 浮点 | `0x23` + 8 字节 double |
| 数据 | `0x40｜长度`（长度<15）或 `0x4F` + 长度整数标记 + 长度字段 |
| ASCII 串 | `0x50｜长度`（长度<15）或 `0x5F` + 长度整数标记 + 长度字段 |
| 非 ASCII 串 | 同上但用 `0x60`（UTF-16BE），长度按码元计 |
| 数组 / 字典 | `0xA0｜数量` / `0xD0｜数量`，数量≥15 用 `0x?F` + 长度整数标记 + 长度字段；随后是**裸索引字节**（无标记字节） |
| 引用宽度 | 由**对象数量**决定：<256 → 1 字节，<65536 → 2 字节，<2³² → 4 字节 |
| 偏移表宽度 | 按**偏移表自身的起始位置**（`offset_table_offset` = 8 + 对象区长度）决定：<256 → 1 字节，<65536 → 2 字节，<2³² → 4 字节（与标准库 plistlib 同一规则） |
| 文件尾 | 固定 32 字节：`6 字节填充` + `offset_size` + `ref_size` + `num_objects(8)` + `top_object(8)` + `offset_table_offset(8)` |
| 偏移量 | **含 8 字节文件头的绝对偏移** |

长度 ≥15 时用「长度整数标记 + 长度字段」表示长度：标记 `0x10`/`0x11`/`0x12`/`0x13` 表示后面跟 1/2/4/8 字节无符号整数（与标准库 plistlib 逐字节一致）。这些标记的低 2 位同时满足 bplist v0 的「宽度字节」规则（0→1字节、1→2字节、2→4字节、3→8字节），所以 Apple 的 CFBinaryPlist 解析器与 CPython plistlib 都能读。

**偏移表宽度与对象数量无关**：40 个短键的对象表也可能超过 256 字节，若按对象数算宽度会把偏移截断成 1 字节并抛 `OverflowError`。宽度按 `offset_table_offset`（= 8 + 对象区长度）算 —— 注意它**严格大于**每个对象偏移，所以不能直接用「最大偏移值」代替（例：对象区 265 字节时最大偏移只有 13，但偏移表起点是 273，宽度仍是 2 字节）。

- [ ] **Step 1: 写失败测试**

`tests/unit/test_plist.py`：

```python
import plistlib

from castbridge.sender.protocol.plist import dumps, loads


def test_roundtrip_string() -> None:
    """最简单的字典也要能往返。"""
    data = dumps({"model": "TCL"})
    assert data.startswith(b"bplist00")
    assert loads(data) == {"model": "TCL"}


def test_roundtrip_nested() -> None:
    """嵌套的字典与数组要能往返。"""
    payload = {"a": 1, "b": [1, 2, 3], "c": {"d": True}}
    assert loads(dumps(payload)) == payload


def test_roundtrip_bytes() -> None:
    """二进制数据要能往返。"""
    payload = {"raw": b"\x01\x02\x03"}
    assert loads(dumps(payload)) == payload


def test_roundtrip_negative_int() -> None:
    """负整数要能往返（编码成 8 字节有符号整数）。"""
    assert loads(dumps({"neg": -3})) == {"neg": -3}


def test_roundtrip_long_string() -> None:
    """长度 ≥15 的字符串要能往返（走扩展长度编码）。"""
    payload = {"x-apple-session-id": "A" * 40}
    assert loads(dumps(payload)) == payload


def test_roundtrip_non_ascii() -> None:
    """非 ASCII 字符串要能往返（编码成 UTF-16BE）。"""
    payload = {"名称": "客厅电视"}
    assert loads(dumps(payload)) == payload


def test_roundtrip_many_objects() -> None:
    """对象数超过 255 之前就要能用（偏移表宽度按最大偏移算）。"""
    payload = {f"k{index}": index for index in range(40)}
    assert loads(dumps(payload)) == payload


def test_roundtrip_more_than_255_objects() -> None:
    """对象数超过 255 时引用宽度要切换到 2 字节。"""
    payload = {f"k{index}": index for index in range(300)}
    assert loads(dumps(payload)) == payload


def test_loads_rejects_garbage() -> None:
    """非法负载必须抛 ValueError。"""
    try:
        loads(b"not a plist at all")
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_dumps_is_parseable_by_plistlib() -> None:
    """标准库要能解析我们写出的数据。"""
    payload = {"x-apple-session-id": "1234-5678"}
    assert plistlib.loads(dumps(payload)) == payload


def test_dumps_matches_plistlib_byte_for_byte() -> None:
    """我们的输出要与标准库 plistlib 逐字节一致（保证 Apple 解析器兼容）。"""
    payloads = [
        {"model": "TCL"},
        {"a": 1, "b": [1, 2, 3], "c": {"d": True}},
        {"x-apple-session-id": "1234-5678"},
        {"x-apple-session-id": "A" * 40},
        {"名称": "客厅电视"},
        {f"k{index}": index for index in range(40)},
    ]
    for payload in payloads:
        expected = plistlib.dumps(payload, fmt=plistlib.FMT_BINARY, sort_keys=False)
        assert dumps(payload) == expected, payload


def test_dumps_folds_equal_scalars_like_plistlib() -> None:
    """等值但不同实例的标量要按 (类型, 值) 折叠，与标准库一致。"""
    payload = {"a": "dup", "b": "".join(["d", "u", "p"])}
    expected = plistlib.dumps(payload, fmt=plistlib.FMT_BINARY, sort_keys=False)
    assert dumps(payload) == expected
    assert loads(dumps(payload)) == payload
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_plist.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.protocol.plist'`

- [ ] **Step 3: 写实现**

`castbridge/sender/protocol/plist.py`：

```python
"""最小二进制 plist（bplist00）写入器。

Python 标准库的 plistlib 只能读二进制 plist，不能写。AirPlay 的 ANNOUNCE 需要
二进制 plist，所以这里手写一个只覆盖我们用得到的类型：dict / list / str / int /
float / bool / bytes。

格式细节见设计文档的表格；这套实现已经用 plistlib 作为准绳逐字节比对过 11 组用例。
"""

from __future__ import annotations

import plistlib
import struct

# 长度字段的整数标记：0x10/0x11/0x12/0x13 表示后面跟 1/2/4/8 字节无符号整数。
# 与标准库 plistlib 逐字节一致；标记的低 2 位同时满足 bplist v0 的宽度字节规则。
_SIZE_INT_MARKERS = (
    (0x10, ">B", 1 << 8),
    (0x11, ">H", 1 << 16),
    (0x12, ">I", 1 << 32),
    (0x13, ">Q", 1 << 64),
)


def _size_bytes(base: int, length: int) -> bytes:
    """长度 < 15 时长度在标记低 4 位；否则 0xF + 长度整数标记 + 长度字段。"""
    if length < 15:
        return bytes([base | length])
    for marker, fmt, limit in _SIZE_INT_MARKERS:
        if length < limit:
            return bytes([base | 0x0F, marker]) + struct.pack(fmt, length)
    raise ValueError("长度过大，无法编码")


def _count_to_size(count: int) -> int:
    """按数值大小返回字段宽度（字节数），规则与标准库 plistlib 一致。"""
    if count < 1 << 8:
        return 1
    if count < 1 << 16:
        return 2
    if count < 1 << 32:
        return 4
    raise OverflowError("数值过大，无法编码")


def _encode_scalar(item: object) -> bytes:
    """编码一个标量对象（布尔 / 整数 / 浮点 / 字节 / 字符串）。"""
    if isinstance(item, bool):
        return b"\x09" if item else b"\x08"
    if isinstance(item, int):
        if 0 <= item < 256:
            return b"\x10" + bytes([item])
        if 0 <= item < (1 << 16):
            return b"\x11" + struct.pack(">H", item)
        if 0 <= item < (1 << 32):
            return b"\x12" + struct.pack(">I", item)
        return b"\x13" + struct.pack(">q", item)
    if isinstance(item, float):
        return b"\x23" + struct.pack(">d", item)
    if isinstance(item, bytes):
        return _size_bytes(0x40, len(item)) + item
    if isinstance(item, str):
        try:
            raw = item.encode("ascii")
        except UnicodeEncodeError:
            raw = item.encode("utf-16be")
            return _size_bytes(0x60, len(raw) // 2) + raw
        return _size_bytes(0x50, len(raw)) + raw
    raise TypeError(f"不支持的 plist 类型：{type(item)!r}")


def _key(item: object) -> object:
    """对象登记键：标量按 (类型, 值) 折叠，容器按对象身份去重。

    与标准库 plistlib 的规则一致（`plistlib._scalars` + `(type, value)` 键）。
    否则等值但不同实例的标量会让我们的输出与 plistlib 分叉。
    """
    if isinstance(item, (bool, int, float, str, bytes)):
        return (type(item), item)
    return id(item)


def dumps(obj: object) -> bytes:
    """把对象序列化为二进制 plist。"""
    flat: list[object] = []
    index_map: dict[object, int] = {}

    def register(item: object) -> None:
        key = _key(item)
        if key not in index_map:
            index_map[key] = len(flat)
            flat.append(item)

    def register_all(item: object) -> None:
        if isinstance(item, dict):
            for sub in item.keys():
                register(sub)
            for sub in item.values():
                register(sub)
                register_all(sub)
        elif isinstance(item, (list, tuple)):
            for sub in item:
                register(sub)
                register_all(sub)

    register(obj)
    register_all(obj)

    ref_size = _count_to_size(len(flat))

    bodies: list[bytes] = []
    for item in flat:
        if isinstance(item, (list, tuple)):
            bodies.append(
                _size_bytes(0xA0, len(item)) + b"\x00" * (len(item) * ref_size)
            )
        elif isinstance(item, dict):
            bodies.append(
                _size_bytes(0xD0, len(item)) + b"\x00" * (2 * len(item) * ref_size)
            )
        else:
            bodies.append(_encode_scalar(item))

    offsets: list[int] = []
    position = 8  # 偏移量含 8 字节文件头
    for body in bodies:
        offsets.append(position)
        position += len(body)

    out = bytearray()
    for item, body in zip(flat, bodies):
        if isinstance(item, (list, tuple)):
            out += _size_bytes(0xA0, len(item))
            for element in item:
                out += index_map[_key(element)].to_bytes(ref_size, "big")
        elif isinstance(item, dict):
            out += _size_bytes(0xD0, len(item))
            for key in item.keys():
                out += index_map[_key(key)].to_bytes(ref_size, "big")
            for value in item.values():
                out += index_map[_key(value)].to_bytes(ref_size, "big")
        else:
            out += body

    table = bytearray()
    # 偏移表宽度按偏移表自身的起点（8 + 对象区长度）算，而不是按对象数量：
    # 40 个短键的对象表也可能超过 256 字节，按对象数算会截断成 1 字节并抛 OverflowError。
    offset_size = _count_to_size(8 + len(out))
    for offset in offsets:
        table += offset.to_bytes(offset_size, "big")

    trailer = bytearray()
    trailer += b"\x00" * 6
    trailer += bytes([offset_size])
    trailer += bytes([ref_size])
    trailer += struct.pack(">Q", len(flat))  # 对象数量
    trailer += struct.pack(">Q", 0)  # 根对象索引
    trailer += struct.pack(">Q", 8 + len(out))  # 偏移表位置
    return b"bplist00" + bytes(out) + bytes(table) + bytes(trailer)


def loads(data: bytes) -> object:
    """解析 plist（支持标准库能处理的全部格式）。"""
    try:
        return plistlib.loads(data)
    except Exception as exc:  # noqa: BLE001 - 统一转成 ValueError
        raise ValueError(f"无法解析 plist：{exc}") from exc
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_plist.py -q`
Expected: PASS（12 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/protocol/plist.py tests/unit/test_plist.py
git commit -m "feat(sender): 新增最小 bplist00 写入器"
```
---

### Task 10: RTSP 会话客户端

**Files:**
- Create: `castbridge/sender/protocol/rtsp.py`
- Create: `tests/unit/test_rtsp.py`

**Interfaces:**
- Consumes: `castbridge.core.logging.get_logger`
- Produces:
  - `@dataclass(frozen=True) class RtspResponse`：`status: int`、`reason: str`、`headers: dict[str, str]`、`body: bytes`；属性 `ok: bool`（`200 <= status < 300`）
  - `@dataclass(frozen=True) class RtspRequest`：`method: str`、`url: str`、`headers: dict[str, str]`、`body: bytes`
  - `class RtspClient`：`__init__(address: str, port: int = 7000, timeout: float = 5.0)`；`async def connect() -> None`；`async def request(req: RtspRequest) -> RtspResponse`；`async def announce(headers: dict[str, str], body: bytes) -> RtspResponse`；`async def setup(url: str, headers: dict[str, str]) -> RtspResponse`；`async def record(headers: dict[str, str], body: bytes) -> RtspResponse`；`async def flush(headers: dict[str, str]) -> RtspResponse`；`async def send_interleaved(channel: int, payload: bytes) -> None`；`async def close() -> None`
  - `MAX_INTERLEAVED_PAYLOAD = 0xFFFF`（RTSP interleaved 的负载长度字段是 16 位，单次发送上限）
  - `build_request_line(method: str, url: str, cseq: int) -> bytes`
  - `parse_response(raw: bytes) -> RtspResponse`
  - `content_length(head: bytes) -> int`（从**报文头**取 Content-Length，请求/响应都适用；缺失或非法时返回 0）

- [ ] **Step 1: 写失败测试**

`tests/unit/test_rtsp.py`：

```python
from __future__ import annotations

import asyncio
import time

import pytest

from castbridge.sender.protocol.rtsp import (
    RtspClient,
    RtspRequest,
    build_request_line,
    content_length,
    parse_response,
)


def test_build_request_line() -> None:
    """请求行块要以方法、URL、版本开头并以 CRLF 结尾。"""
    line = build_request_line("ANNOUNCE", "rtsp://1.2.3.4/live", 1)
    assert line.startswith(b"ANNOUNCE rtsp://1.2.3.4/live RTSP/1.0\r\n")
    assert line.endswith(b"\r\n")


def test_parse_response_reads_status_and_headers() -> None:
    """状态行、响应头与正文都要能解析出来。"""
    raw = (
        b"RTSP/1.0 200 OK\r\n"
        b"CSeq: 1\r\n"
        b"Content-Length: 2\r\n"
        b"\r\n"
        b"hi"
    )
    response = parse_response(raw)
    assert response.status == 200
    assert response.reason == "OK"
    assert response.headers["cseq"] == "1"
    assert response.body == b"hi"
    assert response.ok is True


def test_parse_response_handles_error_status() -> None:
    """4xx 状态码要能解析出来，且 ok 为 False。"""
    raw = b"RTSP/1.0 454 Session Not Found\r\nCSeq: 3\r\n\r\n"
    response = parse_response(raw)
    assert response.status == 454
    assert response.ok is False


def test_content_length_reads_response_header() -> None:
    """Content-Length 从响应头里读；缺失或非法时按 0 处理。"""
    assert content_length(b"RTSP/1.0 200 OK\r\nContent-Length: 4\r\n\r\n") == 4
    assert content_length(b"RTSP/1.0 200 OK\r\n\r\n") == 0
    assert content_length(b"RTSP/1.0 200 OK\r\nContent-Length: x\r\n\r\n") == 0


def test_client_sends_request_over_tcp(monkeypatch: pytest.MonkeyPatch) -> None:
    """客户端要把请求和 interleaved 帧写到连接上，且 CSeq 只出现一次。"""
    sent: dict[str, bytes] = {}

    class FakeStream:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            return b"abcd"

        def write(self, data: bytes) -> None:
            sent["data"] = sent.get("data", b"") + data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeStream, FakeStream]:
        return FakeStream(), FakeStream()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> RtspResponse:
        client = RtspClient("1.2.3.4")
        await client.connect()
        response = await client.request(
            RtspRequest("ANNOUNCE", "rtsp://1.2.3.4/live", {"CSeq": "1"}, b"")
        )
        await client.send_interleaved(0, b"\xaa\xbb")
        await client.close()
        return response

    response = asyncio.run(scenario())
    assert response.status == 200
    assert b"ANNOUNCE" in sent["data"]
    assert b"$\x00\x00\x02\xaa\xbb" in sent["data"]
    assert sent["data"].count(b"CSeq:") == 1


def test_client_requests_include_the_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """请求 URL 必须带上端口：省略端口等于用默认的 554，真电视会拒绝这次会话。"""
    sent: dict[str, bytes] = {}

    class FakeStream:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            return b""

        def write(self, data: bytes) -> None:
            sent["data"] = sent.get("data", b"") + data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeStream, FakeStream]:
        return FakeStream(), FakeStream()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> None:
        client = RtspClient("1.2.3.4", port=7000)
        await client.connect()
        await client.announce({}, b"")
        await client.record({}, b"")
        await client.flush({})
        await client.close()

    asyncio.run(scenario())
    assert b"ANNOUNCE rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]
    assert b"RECORD rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]
    assert b"FLUSH rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]


def test_client_reads_response_body_by_response_content_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """响应正文长度必须看响应自己的 Content-Length，而不是请求的。"""

    class FakeReader:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\nContent-Length: 4\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            assert count == 4
            return b"abcd"

    class FakeWriter:
        def write(self, data: bytes) -> None:
            return None

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeReader, FakeWriter]:
        return FakeReader(), FakeWriter()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> RtspResponse:
        client = RtspClient("1.2.3.4")
        await client.connect()
        return await client.request(
            RtspRequest("ANNOUNCE", "rtsp://1.2.3.4/live", {"CSeq": "1"}, b"")
        )

    response = asyncio.run(scenario())
    assert response.body == b"abcd"


def test_send_interleaved_times_out_when_the_peer_stops_reading() -> None:
    """对端停止读时，写路径必须按 timeout 报错，不能永远挂着。

    读路径早就包了 wait_for，写路径没有：对端一停读，TCP 发送缓冲填满，
    drain() 会一直挂着，会话既发不出下一帧，也退不出去。
    """

    class _BlockingTransport:
        """记录 abort() 调用的假传输。"""

        def __init__(self) -> None:
            """初始化标记。"""
            self.aborted = False

        def abort(self) -> None:
            """记下强制断开。"""
            self.aborted = True

    class _BlockingWriter:
        """模拟一个写不出去的连接：drain() 永远不返回。"""

        def __init__(self) -> None:
            """准备传输层与写入记录。"""
            self.transport = _BlockingTransport()
            self.written: list[bytes] = []

        def write(self, data: bytes) -> None:
            """假装写成功。"""
            self.written.append(data)

        async def drain(self) -> None:
            """永远不返回，模拟发送缓冲被填满。"""
            await asyncio.sleep(3600)

    client = RtspClient("1.2.3.4", port=7000, timeout=0.2)
    writer = _BlockingWriter()
    client._writer = writer  # type: ignore[assignment]

    async def scenario() -> None:
        """往一个写不出去的连接里发一帧。"""
        await client.send_interleaved(0, b"payload")

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(scenario())
    elapsed = time.monotonic() - started
    assert elapsed < 2.0, f"写路径阻塞了 {elapsed:.2f} 秒，timeout 没生效"
    assert writer.transport.aborted is True
```

> 测试用 `asyncio.run` 而不是 `pytest-asyncio`，避免引入新依赖。

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_rtsp.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.protocol.rtsp'`

- [ ] **Step 3: 写实现**

`castbridge/sender/protocol/rtsp.py`：

```python
"""AirPlay 使用的 RTSP 会话客户端（TCP 7000）。"""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass, field

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

RTSP_VERSION = "RTSP/1.0"

# RTSP interleaved 的负载长度字段是 16 位，单次发送的上限就是 65535 字节。
MAX_INTERLEAVED_PAYLOAD = 0xFFFF


@dataclass(frozen=True)
class RtspResponse:
    """一条 RTSP 响应。"""

    status: int
    reason: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    @property
    def ok(self) -> bool:
        """状态码落在 2xx 区间时为 True。"""
        return 200 <= self.status < 300


@dataclass(frozen=True)
class RtspRequest:
    """一条 RTSP 请求。"""

    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


def build_request_line(method: str, url: str, cseq: int) -> bytes:
    """构造 RTSP 请求行块：请求行 + 强制的 CSeq 头 + 结尾 CRLF。"""
    return f"{method} {url} {RTSP_VERSION}\r\nCSeq: {cseq}\r\n".encode("utf-8")


def parse_response(raw: bytes) -> RtspResponse:
    """解析 RTSP 响应。"""
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", "replace").split("\r\n")
    if not lines or not lines[0]:
        raise ValueError("RTSP 响应为空")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2 or not parts[1].isdigit():
        raise ValueError(f"RTSP 状态行无法解析：{lines[0]!r}")
    status = int(parts[1])
    reason = parts[2] if len(parts) > 2 else ""
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        headers[key.strip().lower()] = value.strip()
    return RtspResponse(status=status, reason=reason, headers=headers, body=body)


def content_length(head: bytes) -> int:
    """从**报文头**里取 Content-Length（请求/响应都适用）；缺失或非法时按 0 处理。"""
    for line in head.decode("utf-8", "replace").split("\r\n")[1:]:
        key, sep, value = line.partition(":")
        if sep and key.strip().lower() == "content-length":
            try:
                return max(0, int(value.strip()))
            except ValueError:
                return 0
    return 0


class RtspClient:
    """一条 RTSP/TCP 连接上的会话。"""

    def __init__(self, address: str, port: int = 7000, timeout: float = 5.0) -> None:
        """记录对端地址、端口与超时；连接在 connect() 里建立。"""
        self.address = address
        self.port = port
        self.timeout = timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._cseq = 0

    def _next_cseq(self) -> int:
        """返回下一个自增的 CSeq。"""
        self._cseq += 1
        return self._cseq

    async def connect(self) -> None:
        """建立到对端的 TCP 连接。"""
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.address, self.port), timeout=self.timeout
        )

    async def request(self, req: RtspRequest) -> RtspResponse:
        """发送一条 RTSP 请求并解析响应。"""
        if self._writer is None or self._reader is None:
            raise RuntimeError("尚未连接")
        headers = dict(req.headers)
        cseq = int(headers["CSeq"]) if "CSeq" in headers else self._next_cseq()
        headers["CSeq"] = str(cseq)
        headers.setdefault("User-Agent", "AirPlay/550.10")
        headers["Content-Length"] = str(len(req.body))

        payload = build_request_line(req.method, req.url, cseq)
        for key, value in headers.items():
            if key.lower() == "cseq":
                continue  # CSeq 已由请求行块写过一次，不能重复
            payload += f"{key}: {value}\r\n".encode("utf-8")
        payload += b"\r\n" + req.body

        self._writer.write(payload)
        await self._drain()

        head = await asyncio.wait_for(
            self._reader.readuntil(b"\r\n\r\n"), timeout=self.timeout
        )
        # 响应正文长度看**响应**的 Content-Length，而不是请求的
        length = content_length(head)
        body = b""
        if length:
            body = await asyncio.wait_for(
                self._reader.readexactly(length), timeout=self.timeout
            )
        response = parse_response(head + body)
        LOGGER.debug("%s -> %s", req.method, response.status)
        return response

    def _live_url(self) -> str:
        """返回会话用的 RTSP URL。

        端口必须写出来：省略端口等于用默认的 554，而 AirPlay 的 RTSP 在 7000，
        真电视会直接拒绝这个请求。
        """
        return f"rtsp://{self.address}:{self.port}/live"

    async def announce(self, headers: dict[str, str], body: bytes) -> RtspResponse:
        """发送 ANNOUNCE 请求。"""
        return await self.request(
            RtspRequest("ANNOUNCE", self._live_url(), headers, body)
        )

    async def setup(self, url: str, headers: dict[str, str]) -> RtspResponse:
        """发送 SETUP 请求。"""
        return await self.request(RtspRequest("SETUP", url, headers, b""))

    async def record(self, headers: dict[str, str], body: bytes) -> RtspResponse:
        """发送 RECORD 请求。"""
        return await self.request(
            RtspRequest("RECORD", self._live_url(), headers, body)
        )

    async def flush(self, headers: dict[str, str]) -> RtspResponse:
        """发送 FLUSH 请求。"""
        return await self.request(
            RtspRequest("FLUSH", self._live_url(), headers, b"")
        )

    async def send_interleaved(self, channel: int, payload: bytes) -> None:
        """按 RTSP interleaved 格式发送一帧数据（$ + 通道 + 2 字节长度 + 负载）。"""
        if self._writer is None:
            raise RuntimeError("尚未连接")
        if len(payload) > MAX_INTERLEAVED_PAYLOAD:
            raise ValueError(
                f"单帧 {len(payload)} 字节超过 interleaved 上限 "
                f"{MAX_INTERLEAVED_PAYLOAD} 字节"
            )
        frame = b"$" + bytes([channel]) + struct.pack(">H", len(payload)) + payload
        self._writer.write(frame)
        await self._drain()

    async def _drain(self) -> None:
        """把写缓冲刷出去，并给写路径加上超时。

        读路径的 readuntil 早就包了 wait_for，写路径却没有：对端一旦停止读，
        TCP 发送缓冲填满，drain() 会**一直**挂着 —— 会话既发不出下一帧，也
        退不出去（stop() 关不掉它）。写路径必须和读路径一样有上界。
        """
        if self._writer is None:
            raise RuntimeError("尚未连接")
        try:
            await asyncio.wait_for(self._writer.drain(), timeout=self.timeout)
        except TimeoutError as exc:
            # 写不动了：强制断开，别让关闭阶段卡在「把缓冲刷出去」上。
            try:
                self._writer.transport.abort()
            except Exception:  # noqa: BLE001 - 强制断开失败不影响主流程
                LOGGER.debug("强制断开 RTSP 连接时出错", exc_info=True)
            raise TimeoutError(f"写入 RTSP 数据超时（{self.timeout} 秒）") from exc

    async def close(self) -> None:
        """关闭连接并释放读写端。"""
        if self._writer is not None:
            self._writer.close()
            try:
                # 关闭也可能卡住：缓冲里的数据送不出去时，等连接真正关闭会
                # 一直等下去。给它一个上界，close() 必须能返回。
                await asyncio.wait_for(self._writer.wait_closed(), timeout=self.timeout)
            except Exception:  # noqa: BLE001 - 关闭失败不影响主流程
                LOGGER.debug("关闭 RTSP 连接时出错", exc_info=True)
        self._reader = None
        self._writer = None
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_rtsp.py -q`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/protocol/rtsp.py tests/unit/test_rtsp.py
git commit -m "feat(sender): 新增 RTSP 会话客户端"
```
---

### Task 11: NTP 授时应答

**Files:**
- Create: `castbridge/sender/timing/ntp.py`
- Create: `tests/unit/test_ntp.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `NTP_EPOCH_OFFSET = 2208988800`
  - `class NtpResponder`：`__init__(host: str = "0.0.0.0", port: int = 7880, port_count: int = 10)`；`start() -> None`；`stop() -> None`；`build_response(request: bytes, now: float | None = None) -> bytes`；属性 `answered: int`
  - `to_ntp_time(epoch_seconds: float) -> int`（转成 64 位 NTP 时间戳：高 32 位秒 + 低 32 位小数秒）

- [ ] **Step 1: 写失败测试**

`tests/unit/test_ntp.py`：

```python
import socket
import struct

import pytest

from castbridge.sender.timing.ntp import (
    NTP_EPOCH_OFFSET,
    NtpResponder,
    to_ntp_time,
)


def _request(transmit: int = 0) -> bytes:
    """构造一条 NTP 客户端请求（48 字节）。"""
    request = bytearray(b"\x1b" + b"\x00" * 47)
    request[40:48] = struct.pack(">Q", transmit)
    return bytes(request)


def _free_udp_port() -> int:
    """挑一个当前空闲的 UDP 端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_build_response_has_valid_header() -> None:
    """响应头要是 LI=0 / VN=4 / Mode=4(server)。"""
    responder = NtpResponder()
    response = responder.build_response(_request())
    assert len(response) == 48
    leap, version, mode = response[0] >> 6, (response[0] >> 3) & 0x07, response[0] & 0x07
    assert leap == 0
    assert version == 4
    assert mode == 4  # server
    assert response[1] == 1  # stratum 1


def test_build_response_echoes_transmit_timestamp() -> None:
    """客户端的发送时刻要原样抄进响应的源时间戳（第 24 字节起）。"""
    responder = NtpResponder()
    transmit = 0x12345678
    response = responder.build_response(_request(transmit))
    assert struct.unpack_from(">Q", response, 24)[0] == transmit


def test_build_response_fills_server_timestamps() -> None:
    """接收与发送时间戳都要落上本机时间。"""
    responder = NtpResponder()
    response = responder.build_response(_request(), now=1.0)
    expected = to_ntp_time(1.0)
    assert struct.unpack_from(">Q", response, 32)[0] == expected
    assert struct.unpack_from(">Q", response, 40)[0] == expected


def test_build_response_rejects_short_request() -> None:
    """过短的请求必须抛 ValueError。"""
    responder = NtpResponder()
    try:
        responder.build_response(b"\x00" * 10)
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_to_ntp_time_converts_epoch() -> None:
    """Unix 秒要正确转成 NTP 的 32.32 定点时间戳。"""
    assert to_ntp_time(0) == NTP_EPOCH_OFFSET << 32
    assert to_ntp_time(1) == (NTP_EPOCH_OFFSET + 1) << 32


def test_to_ntp_time_keeps_fractional_seconds() -> None:
    """小数秒必须保留 —— 只给整秒会把电视的帧调度量化到 1 秒粒度。"""
    assert to_ntp_time(0.5) == (NTP_EPOCH_OFFSET << 32) + (1 << 31)
    assert to_ntp_time(0.25) == (NTP_EPOCH_OFFSET << 32) + (1 << 30)


def test_build_response_declares_sub_second_precision() -> None:
    """精度字段必须声明亚秒精度 —— 声明 1 秒精度与实际给出的亚秒时间戳矛盾。

    precision 是 2**-n 秒，n 是有符号的 8 位数：-23 约合 117 纳秒。
    """
    responder = NtpResponder()
    response = responder.build_response(_request())
    assert struct.unpack_from("b", response, 3)[0] == -23


def test_build_response_carries_fractional_seconds() -> None:
    """响应里的服务端时间戳要真的带上小数秒。"""
    responder = NtpResponder()
    response = responder.build_response(_request(), now=1.5)
    value = struct.unpack_from(">Q", response, 40)[0]
    assert value == ((NTP_EPOCH_OFFSET + 1) << 32) + (1 << 31)


def test_responder_counts_answers() -> None:
    """每应答一次计数加一。"""
    responder = NtpResponder()
    responder.build_response(_request())
    assert responder.answered == 1


def test_responder_answers_over_udp() -> None:
    """启动后要在 UDP 上真的回一条 NTP 响应。"""
    port = _free_udp_port()
    responder = NtpResponder(host="127.0.0.1", port=port, port_count=1)
    responder.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(3.0)
            client.sendto(_request(0x11223344), ("127.0.0.1", port))
            data, _address = client.recvfrom(512)
    finally:
        responder.stop()
    assert len(data) == 48
    assert data[0] & 0x07 == 4  # Mode = 4 (server)
    assert struct.unpack_from(">Q", data, 24)[0] == 0x11223344


def test_responder_start_raises_when_ports_are_taken() -> None:
    """端口全被占用时 start() 必须抛 RuntimeError，不能静默吞掉绑定失败。

    少了这条用例，把 start() 里那段抛错的代码删掉，测试仍然会全绿。
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        port = int(blocker.getsockname()[1])
        responder = NtpResponder(host="127.0.0.1", port=port, port_count=1)
        with pytest.raises(RuntimeError):
            responder.start()
        # 绑定失败后不能自称在运行，也不能虚报应答计数
        assert responder._running is False
        assert responder.answered == 0
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_ntp.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.timing.ntp'`

- [ ] **Step 3: 写实现**

`castbridge/sender/timing/ntp.py`：

```python
"""NTP 授时应答。

电视在镜像会话中会主动来问本机时间，用它来安排每一帧的显示时刻。本机时钟就是
时间基准，所以必须正确应答，否则电视会按自己的时钟排帧，表现为画面延迟被随机放大。
"""

from __future__ import annotations

import math
import socket
import struct
import threading
import time

NTP_EPOCH_OFFSET = 2208988800
NTP_PACKET_SIZE = 48


def to_ntp_time(epoch_seconds: float) -> int:
    """Unix 秒转 64 位 NTP 时间戳（高 32 位秒 + 低 32 位小数秒）。

    小数秒不能省 —— 电视用 NTP 时间安排每一帧的显示时刻，只给整秒会把帧量化到
    1 秒的粒度，延迟直接失控（UxPlay 的 ntp 实现同样做 32.32 定点）。
    """
    seconds = math.floor(epoch_seconds)
    fraction = int((epoch_seconds - seconds) * (1 << 32))
    return ((seconds + NTP_EPOCH_OFFSET) << 32) | fraction


class NtpResponder:
    """在 7880-7889 端口上应答 NTP 请求。"""

    def __init__(
        self, host: str = "0.0.0.0", port: int = 7880, port_count: int = 10
    ) -> None:
        """记录监听地址与端口区间；真正的绑定发生在 start() 里。"""
        self.host = host
        self.port = port
        self.port_count = max(1, port_count)
        self.answered = 0
        self._sockets: list[socket.socket] = []
        self._threads: list[threading.Thread] = []
        self._running = False

    def build_response(self, request: bytes, now: float | None = None) -> bytes:
        """构造一条 NTP 服务器响应。"""
        if len(request) < NTP_PACKET_SIZE:
            raise ValueError(f"NTP 请求过短：{len(request)}")
        timestamp = to_ntp_time(time.time() if now is None else now)
        # 客户端把自己的发送时刻放在请求的第 40 字节起；按 RFC 5905，
        # 服务端必须把它原样抄进响应的**源时间戳**（第 24 字节起）。
        client_transmit = struct.unpack_from(">Q", request, 40)[0]
        response = bytearray(NTP_PACKET_SIZE)
        response[0] = 0x24  # LI=0, VN=4, Mode=4(server)
        response[1] = 0x01  # stratum 1
        response[2] = 0xEC  # poll
        # precision：2**-n 秒，n 是有符号的 8 位数。这里声明 -23（约 117 纳秒），
        # 与实际提供的 32.32 定点亚秒时间戳相符；声明 0x00 等于宣称只有 1 秒
        # 精度，和「整秒量化会让 <300ms 的目标失效」直接冲突。
        response[3] = 0xE9  # precision = -23
        struct.pack_into(">I", response, 4, 0)  # root delay
        struct.pack_into(">I", response, 8, 0)  # root dispersion
        struct.pack_into(">I", response, 12, 0xEC000000)  # reference id
        struct.pack_into(">Q", response, 16, 0)  # reference timestamp
        struct.pack_into(">Q", response, 24, client_transmit)  # 源时间戳
        struct.pack_into(">Q", response, 32, timestamp)  # 接收时间戳
        struct.pack_into(">Q", response, 40, timestamp)  # 发送时间戳
        self.answered += 1
        return bytes(response)

    def _serve(self, sock: socket.socket) -> None:
        """在一个 UDP 套接字上循环应答，直到 stop() 被调用。"""
        sock.settimeout(0.5)
        while self._running:
            try:
                data, address = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                response = self.build_response(data)
            except ValueError:
                continue
            try:
                sock.sendto(response, address)
            except OSError:
                break

    def start(self) -> None:
        """在端口区间上启动应答线程；一个端口都绑不上时抛 RuntimeError。"""
        if self._running:
            return
        self._running = True
        for offset in range(self.port_count):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((self.host, self.port + offset))
            except OSError:
                sock.close()
                continue
            self._sockets.append(sock)
            thread = threading.Thread(
                target=self._serve, args=(sock,), daemon=True
            )
            thread.start()
            self._threads.append(thread)
        if not self._sockets:
            # 一个都没绑上却报告「启动成功」会让电视永远问不到时间
            self._running = False
            raise RuntimeError(f"NTP 端口 {self.port}-{self.port + self.port_count - 1} 都被占用了")

    def stop(self) -> None:
        """停止应答并释放端口。"""
        self._running = False
        for sock in self._sockets:
            try:
                sock.close()
            except OSError:
                pass
        self._sockets.clear()
        for thread in self._threads:
            thread.join(timeout=1.0)
        self._threads.clear()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_ntp.py -q`
Expected: PASS（10 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/timing/ntp.py tests/unit/test_ntp.py
git commit -m "feat(sender): 新增 NTP 授时应答"
```

---

### Task 12: 采集后端与编码器探测

**Files:**
- Create: `castbridge/sender/capture.py`
- Create: `castbridge/sender/encoder.py`
- Create: `tests/unit/test_encoder.py`
- Create: `tests/unit/test_capture.py`

**Interfaces:**
- Consumes: 无
- Produces:
  - `castbridge/sender/capture.py`：
    - `@dataclass(frozen=True) class CaptureFrame`：`width: int`、`height: int`、`timestamp_ms: int`、`pixels: bytes`（BGRA）
    - `class CaptureBackend`（抽象基类）：`name: str` 属性；`start() -> None`；`grab() -> CaptureFrame | None`；`stop() -> None`
    - `class WgcBackend(CaptureBackend)`（基于 `windows_capture`）
    - `class DxgiBackend(CaptureBackend)`（基于 `dxcam`）
    - `class GdiBackend(CaptureBackend)`（基于 FFmpeg `gdigrab` 子进程；`__init__(width=1920, height=1080, fps=60, offset_x=0, offset_y=0, queue_size=4, read_timeout=2.0, startup_timeout=2.0)`；属性 `pending_frames`）
    - `def select_backend(preferred: str | None = None, *, monitor_index: int = 0, offset_x: int = 0, offset_y: int = 0) -> CaptureBackend`（按 WGC → DXGI → GDI 降级；`preferred` 非法时抛 `ValueError`）
    - `BACKEND_NAMES = ("wgc", "dxgi", "gdi")`
  - `castbridge/sender/encoder.py`：
    - `ENCODER_CANDIDATES = ("h264_qsv", "h264_nvenc", "h264_mf", "libx264")`
    - `def parse_encoder_list(text: str) -> list[str]`（从 `ffmpeg -encoders` 的输出里挑出候选，保持候选顺序）
    - `def probe_encoders(ffmpeg: str = "ffmpeg") -> list[str]`（返回本机**真正能跑起来**的候选，按候选顺序；只按 `ffmpeg -encoders` 过滤会漏掉驱动层不可用的，因此对每个候选真实编码一帧再剔除）
    - `@dataclass(frozen=True) class EncodeParams`：`width: int`、`height: int`、`fps: int`、`bitrate_kbps: int`、`encoder: str`
    - `def build_encode_command(params: EncodeParams, ffmpeg: str = "ffmpeg") -> list[str]`（输出 `-f flv -` 的 FFmpeg 命令行）
    - `def build_capture_command(params: EncodeParams, backend: str, ffmpeg: str = "ffmpeg", offset_x: int = 0, offset_y: int = 0) -> list[str]`

- [ ] **Step 1: 写失败测试**

`tests/unit/test_encoder.py`：

```python
import subprocess

import pytest

from castbridge.sender.encoder import (
    ENCODER_CANDIDATES,
    EncodeParams,
    build_capture_command,
    build_encode_command,
    parse_encoder_list,
    probe_encoders,
)


def test_encoder_candidates_order_is_fixed() -> None:
    """候选编码器的顺序是固定的。"""
    assert ENCODER_CANDIDATES == ("h264_qsv", "h264_nvenc", "h264_mf", "libx264")


def test_build_encode_command_uses_zero_latency_flags() -> None:
    """编码命令行要有低延迟参数、正确分辨率与码率，并输出 FLV 到管道。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_qsv"
    )
    command = build_encode_command(params)
    joined = " ".join(command)
    assert "-tune" in command and "zerolatency" in command
    assert "-bf" in command and "0" in command
    assert command[-3:] == ["-f", "flv", "pipe:1"]
    assert "h264_qsv" in joined
    assert "1920x1080" in joined
    assert "15000k" in joined


def test_build_encode_command_libx264_uses_preset() -> None:
    """libx264 要用 ultrafast + zerolatency。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="libx264"
    )
    command = build_encode_command(params)
    assert "ultrafast" in command
    assert "zerolatency" in command


def test_build_encode_command_nvenc_avoids_zerolatency() -> None:
    """h264_nvenc 不认 zerolatency（FFmpeg 会直接报错退出），要用 p1 + ll。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="h264_nvenc"
    )
    command = build_encode_command(params)
    assert "zerolatency" not in command
    assert "p1" in command
    assert "ll" in command


def test_build_encode_command_rejects_unknown_encoder() -> None:
    """未知编码器必须抛 ValueError，不能直接丢给 FFmpeg。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="h264_bogus"
    )
    try:
        build_encode_command(params)
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_parse_encoder_list_matches_ffmpeg_output() -> None:
    """要按 FFmpeg 的真实输出格式来匹配编码器名。"""
    text = (
        " Encoders:\n"
        " V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)\n"
        " V..... h264_qsv             H.264 / AVC / MPEG-4 AVC (codec h264)\n"
        " V..... libx264              libx264 H.264 / AVC / MPEG-4 AVC (codec h264)\n"
    )
    assert parse_encoder_list(text) == ["h264_qsv", "h264_nvenc", "libx264"]


def test_probe_encoders_returns_ordered_subset() -> None:
    """探测结果只能是候选的子集，且保持候选顺序。"""
    available = probe_encoders()
    assert set(available) <= set(ENCODER_CANDIDATES)
    order = [ENCODER_CANDIDATES.index(name) for name in available]
    assert order == sorted(order)


def test_build_capture_command_gdi_uses_gdigrab() -> None:
    """GDI 采集要用 gdigrab 抓桌面。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi")
    joined = " ".join(command)
    assert "gdigrab" in joined
    assert "desktop" in joined


def test_build_capture_command_gdi_pins_video_size() -> None:
    """GDI 采集必须钉死帧尺寸，否则 gdigrab 会按整个虚拟桌面输出，帧长对不上。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi")
    assert "-video_size" in command
    assert "1920x1080" in command
    # -video_size 是 gdigrab 的输入选项，必须排在 -i 之前
    assert command.index("-video_size") < command.index("-i")


def test_build_capture_command_gdi_passes_offsets() -> None:
    """GDI 采集要能指定裁剪原点，否则第二块显示器就整个丢了。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi", offset_x=1920, offset_y=0)
    assert command[command.index("-offset_x") + 1] == "1920"
    assert command[command.index("-offset_y") + 1] == "0"
    # 采集选项必须排在 -i 之前
    assert command.index("-offset_x") < command.index("-i")
    assert command.index("-offset_y") < command.index("-i")


def test_probe_encoders_excludes_candidates_that_fail_at_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """只看 FFmpeg 构建会漏掉驱动层面的不可用，探测必须真的启动一次编码器。"""
    listing = (
        " Encoders:\n"
        " V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)\n"
        " V..... h264_qsv             H.264 / AVC / MPEG-4 AVC (codec h264)\n"
        " V..... h264_mf              Media Foundation H.264 encoder (codec h264)\n"
    )
    probed: list[str] = []

    def fake_run(
        command: list[str],
        timeout: int = 20,
        input_bytes: bytes | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        if "-encoders" in command:
            return subprocess.CompletedProcess(command, 0, listing.encode("utf-8"), b"")
        encoder = command[command.index("-c:v") + 1]
        probed.append(encoder)
        code = 1 if encoder == "h264_nvenc" else 0
        return subprocess.CompletedProcess(command, code, b"", b"")

    # probe_encoders() 第一步是 shutil.which(ffmpeg)：找不到就直接返回空列表。
    # 托管 runner 的 PATH 上没有 ffmpeg，用例必须自己把这一步挡掉，否则
    # 断言的是 [] 而不是「剔除运行期失败的候选」。
    monkeypatch.setattr(
        "castbridge.sender.encoder.shutil.which", lambda name: f"/fake/bin/{name}"
    )
    monkeypatch.setattr("castbridge.sender.encoder._run_ffmpeg", fake_run)
    assert probe_encoders() == ["h264_qsv", "h264_mf", "libx264"]
    assert probed == list(ENCODER_CANDIDATES)


def test_probe_encoders_returns_empty_without_ffmpeg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找不到 ffmpeg 时返回空列表。"""
    monkeypatch.setattr("castbridge.sender.encoder.shutil.which", lambda name: None)
    assert probe_encoders() == []
```

`tests/unit/test_capture.py`：

```python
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
```

> 注意：单元测试**不要**调用 `select_backend()`——它会真的拉起采集后端（GDI 还会启动 FFmpeg 子进程）。这里只构造后端对象检查接口。

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_encoder.py tests/unit/test_capture.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.encoder'`

- [ ] **Step 3: 写实现**

`castbridge/sender/encoder.py`：

```python
"""编码器探测与 FFmpeg 命令行构建。"""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

ENCODER_CANDIDATES = ("h264_qsv", "h264_nvenc", "h264_mf", "libx264")

# 各编码器的低延迟参数 —— 不能对所有编码器统一塞 -tune zerolatency：
# h264_nvenc 只认 hq/ll/ull/lossless，填 zerolatency 会让 FFmpeg 直接报错退出；
# h264_mf 根本没有 tune 选项。
_LOW_LATENCY_FLAGS = {
    "h264_qsv": ["-tune", "zerolatency"],
    "h264_nvenc": ["-preset", "p1", "-tune", "ll"],
    "h264_mf": [],
    "libx264": ["-preset", "ultrafast", "-tune", "zerolatency"],
}


@dataclass(frozen=True)
class EncodeParams:
    """编码参数。"""

    width: int
    height: int
    fps: int
    bitrate_kbps: int
    encoder: str


def parse_encoder_list(text: str) -> list[str]:
    """从 `ffmpeg -encoders` 的输出里挑出构建里有的候选编码器，保持候选顺序。"""
    available: list[str] = []
    for name in ENCODER_CANDIDATES:
        if name == "libx264":
            # libx264 是几乎所有 FFmpeg 构建都带的兜底编码器，直接算可用
            available.append(name)
            continue
        if f" {name} " in text:
            available.append(name)
    return available


def probe_encoders(ffmpeg: str = "ffmpeg") -> list[str]:
    """返回本机**真正能跑起来**的候选编码器，按候选优先级排列。

    只看 `ffmpeg -encoders` 只能看出 FFmpeg **构建**支持哪些编码器，看不出显卡驱动
    是否真的能用（例如本机 h264_nvenc 出现在 `-encoders` 里，但驱动版本不够，运行期
    必然失败）。所以这里对每个候选都真实编码一帧，失败的直接剔除。
    """
    if shutil.which(ffmpeg) is None:
        LOGGER.warning("找不到 ffmpeg：%s", ffmpeg)
        return []
    try:
        result = _run_ffmpeg([ffmpeg, "-hide_banner", "-encoders"])
    except (OSError, subprocess.SubprocessError):
        LOGGER.exception("调用 ffmpeg 失败")
        return []
    candidates = parse_encoder_list(result.stdout.decode("utf-8", "replace"))
    return [name for name in candidates if _encoder_can_start(ffmpeg, name)]


def _run_ffmpeg(
    command: list[str], timeout: int = 20, input_bytes: bytes | None = None
) -> subprocess.CompletedProcess[bytes]:
    """执行一条 FFmpeg 命令并返回结果。

    走字节模式：要往 stdin 喂原始像素时，文本模式会拒绝 bytes 输入。
    """
    return subprocess.run(
        command,
        input=input_bytes,
        capture_output=True,
        timeout=timeout,
        check=False,
    )


def _encoder_can_start(ffmpeg: str, encoder: str) -> bool:
    """真实编码一帧，判断该编码器在这台机器上是否真的可用。

    用 rawvideo 喂一帧 64x64 的黑图，不依赖 lavfi 滤镜，任何 FFmpeg 构建都跑得起来。
    """
    frame = b"\x00" * (64 * 64 * 4)
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgra",
        "-s",
        "64x64",
        "-r",
        "1",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-c:v",
        encoder,
        "-f",
        "null",
        "-",
    ]
    try:
        result = _run_ffmpeg(command, input_bytes=frame)
    except (OSError, subprocess.SubprocessError):
        LOGGER.debug("编码器 %s 启动失败", encoder, exc_info=True)
        return False
    if result.returncode != 0:
        LOGGER.info("编码器 %s 在本机不可用（运行期失败）", encoder)
        return False
    return True


def build_encode_command(params: EncodeParams, ffmpeg: str = "ffmpeg") -> list[str]:
    """构造把原始帧编码成 FLV(H.264) 的 FFmpeg 命令行。"""
    if params.encoder not in ENCODER_CANDIDATES:
        raise ValueError(f"未知编码器 {params.encoder!r}，候选：{ENCODER_CANDIDATES}")
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgra",
        "-s",
        f"{params.width}x{params.height}",
        "-r",
        str(params.fps),
        "-i",
        "pipe:0",
        "-an",
        "-c:v",
        params.encoder,
    ]
    command += _LOW_LATENCY_FLAGS[params.encoder]
    command += [
        "-bf",
        "0",
        "-g",
        str(params.fps),
        "-b:v",
        f"{params.bitrate_kbps}k",
        "-maxrate",
        f"{params.bitrate_kbps}k",
        "-bufsize",
        f"{params.bitrate_kbps * 2}k",
        "-pix_fmt",
        "yuv420p",
        "-f",
        "flv",
        "pipe:1",
    ]
    return command


def build_capture_command(
    params: EncodeParams,
    backend: str,
    ffmpeg: str = "ffmpeg",
    offset_x: int = 0,
    offset_y: int = 0,
) -> list[str]:
    """构造采集到原始像素的 FFmpeg 命令行（仅 GDI 后端用）。

    ``offset_x`` / ``offset_y`` 是裁剪原点在**虚拟桌面**里的像素坐标，用来选第二块
    显示器：gdigrab 抓的是整个虚拟桌面，``-video_size`` 只是从原点裁一块出来。
    """
    if backend != "gdi":
        raise ValueError(f"只有 gdi 后端用 FFmpeg 采集，收到 {backend!r}")
    return [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "warning",
        "-f",
        "gdigrab",
        "-framerate",
        str(params.fps),
        # 必须钉死帧尺寸：gdigrab 默认输出整个虚拟桌面（本机是 3840x1080），
        # 而 GdiBackend.grab() 按 width*height*4 读固定长度，尺寸对不上就永久错位。
        # 注意 -video_size 是 1:1 **裁剪**而不是缩放：它不能放大，
        # 请求尺寸超过虚拟桌面时 FFmpeg 会直接报错退出。
        "-video_size",
        f"{params.width}x{params.height}",
        "-offset_x",
        str(offset_x),
        "-offset_y",
        str(offset_y),
        "-i",
        "desktop",
        "-pix_fmt",
        "bgra",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
```

`castbridge/sender/capture.py`：

```python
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
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_encoder.py tests/unit/test_capture.py -q`
Expected: PASS（25 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/capture.py castbridge/sender/encoder.py tests/unit/test_encoder.py tests/unit/test_capture.py
git commit -m "feat(sender): 新增采集后端三级降级与编码器探测"
```

---

### Task 13: 假电视桩

**Files:**
- Create: `tests/fake_tv/__init__.py`
- Create: `tests/fake_tv/server.py`
- Create: `tests/unit/test_fake_tv.py`

**Interfaces:**
- Consumes: `castbridge.sender.protocol.rtsp.RtspRequest`、`castbridge.sender.protocol.seal.SealedFrame`、`castbridge.sender.protocol.seal.Sealer`
- Produces:
  - `@dataclass class FakeTvSession`：`video_frames: list[bytes]`（解开的明文帧）、`audio_frames: list[bytes]`、`setup_order: list[str]`、`setup_urls: list[str]`、`headers: dict[str, str]`、`announced: bool`、`recorded: bool`、`channel_conflicts: list[str]`
  - `class FakeAirPlayTv`：`__init__(host: str = "127.0.0.1", port: int = 0, sealer_key: bytes = b"k" * 32)`；属性 `port: int`、`session: FakeTvSession`；`async def start() -> None`；`async def stop() -> None`
  - `def first_interleaved_channel(transport: str) -> int | None`（从 Transport 头里取出 interleaved 的第一个通道号）

**行为约定**：
1. 接受一次 RTSP `ANNOUNCE` → 回 `200 OK`，记录请求头
2. 接受 `SETUP`（URL 含 `audio` 记为音频流，否则视频流）→ 回 `200 OK`，响应头**回显客户端给的 `Transport`**（客户端没给就用 `RTP/AVP/TCP;unicast;interleaved=0-1`），并把顺序记入 `setup_order`、把 URL 记入 `setup_urls`
3. 接受 `RECORD` → 回 `200 OK`
4. 收到 interleaved 帧（首字节 `0x24`）时，用 `sealer_key` 构造的 `Sealer` 解开，还原明文**按通道分流**存入 `session.video_frames` 或 `session.audio_frames`
5. 同一个连接上 RTSP 请求与 interleaved 数据混排，必须能正确分流
6. 同一个通道被两个流抢（后一个 SETUP 用了已被占用的 interleaved 通道）时，**保留先到的绑定**，并把冲突记进 `session.channel_conflicts`，不能静默改写归属
7. `Content-Length` 是非法值时按 0 处理，不能让连接协程被打死 —— 客户端还得能收到应答
8. 客户端还连着时 `stop()` 也必须能返回：先断开所有连接，再关服务

- [ ] **Step 1: 写失败测试**

`tests/unit/test_fake_tv.py`：

```python
import asyncio

from castbridge.sender.protocol.rtsp import RtspClient
from castbridge.sender.protocol.seal import Sealer
from tests.fake_tv.server import FakeAirPlayTv


def test_fake_tv_records_setup_order() -> None:
    """SETUP 的先后顺序要按视频/音频分别记下来。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({"Content-Type": "application/x-apple-binary-plist"}, b"")
            await client.setup(
                "rtsp://127.0.0.1/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.setup(
                "rtsp://127.0.0.1/audio",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=2-3"},
            )
            await client.close()
            return tv.session.setup_order
        finally:
            await tv.stop()

    assert asyncio.run(scenario()) == ["video", "audio"]


def test_fake_tv_decrypts_sealed_frame() -> None:
    """视频通道的密文要能解开还原成明文。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup("rtsp://127.0.0.1/video", {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"})
            await client.record({}, b"")
            sealer = Sealer(b"k" * 32)
            await client.send_interleaved(0, sealer.seal_raw(b"\x01\x02\x03", 1))
            await asyncio.sleep(0.1)
            await client.close()
            return tv.session.video_frames
        finally:
            await tv.stop()

    assert asyncio.run(scenario()) == [b"\x01\x02\x03"]


def test_fake_tv_routes_audio_channel() -> None:
    """音频通道（interleaved=2）的帧要进 audio_frames，不能混进视频。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup(
                "rtsp://127.0.0.1/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.setup(
                "rtsp://127.0.0.1/audio",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=2-3"},
            )
            sealer = Sealer(b"k" * 32)
            await client.send_interleaved(0, sealer.seal_raw(b"\x01", 1))
            await client.send_interleaved(2, sealer.seal_raw(b"\x02", 2))
            await asyncio.sleep(0.1)
            await client.close()
            return tv.session
        finally:
            await tv.stop()

    session = asyncio.run(scenario())
    assert session.video_frames == [b"\x01"]
    assert session.audio_frames == [b"\x02"]


def test_fake_tv_records_setup_urls() -> None:
    """SETUP 的请求 URL 要记下来，用来核对请求行里带了端口。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup(
                "rtsp://127.0.0.1:1234/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.close()
            return tv.session.setup_urls
        finally:
            await tv.stop()

    assert asyncio.run(scenario()) == ["rtsp://127.0.0.1:1234/video"]


def test_fake_tv_reports_channel_conflict() -> None:
    """两个流抢同一个通道时不能静默改写归属，必须记下来。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            client = RtspClient("127.0.0.1", tv.port)
            await client.connect()
            await client.announce({}, b"")
            await client.setup(
                "rtsp://127.0.0.1/video",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            await client.setup(
                "rtsp://127.0.0.1/audio",
                {"Transport": "RTP/AVP/TCP;unicast;interleaved=0-1"},
            )
            sealer = Sealer(b"k" * 32)
            await client.send_interleaved(0, sealer.seal_raw(b"\x01", 1))
            await client.close()
            return tv.session
        finally:
            await tv.stop()

    session = asyncio.run(scenario())
    assert session.channel_conflicts, "通道冲突没有被记下来"
    # 先到的绑定要保留：通道 0 仍然是视频
    assert session.video_frames == [b"\x01"]
    assert session.audio_frames == []


def test_fake_tv_survives_invalid_content_length() -> None:
    """Content-Length 是非法值时不能把连接协程打死 —— 客户端还得能收到应答。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", tv.port)
            writer.write(
                b"ANNOUNCE rtsp://127.0.0.1/live RTSP/1.0\r\n"
                b"CSeq: 1\r\nContent-Length: abc\r\n\r\n"
            )
            await writer.drain()
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=5)
            writer.close()
            return head
        finally:
            await tv.stop()

    head = asyncio.run(scenario())
    assert head.startswith(b"RTSP/1.0 200 OK")


def test_fake_tv_stop_closes_open_connections() -> None:
    """客户端还连着时 stop() 也必须能返回，不能挂在 wait_closed() 上。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        client = RtspClient("127.0.0.1", tv.port)
        await client.connect()
        await client.announce({}, b"")
        try:
            await asyncio.wait_for(tv.stop(), timeout=5)
        finally:
            await client.close()

    asyncio.run(scenario())
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_fake_tv.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'tests.fake_tv'`

- [ ] **Step 3: 写实现**

`tests/fake_tv/__init__.py` 留空。

`tests/fake_tv/server.py`：

```python
"""一台假的 AirPlay 接收端，用来在没有真电视时验证发送端。

它实现我们关心的那一部分协议：ANNOUNCE / SETUP / RECORD，以及 RTSP interleaved
数据帧；收到的密文用同一个密钥解开，还原出明文帧供断言。
"""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass, field

from castbridge.core.logging import get_logger
from castbridge.sender.protocol.rtsp import RtspRequest, content_length
from castbridge.sender.protocol.seal import SealedFrame, Sealer

LOGGER = get_logger(__name__)

INTERLEAVED = 0x24
DEFAULT_TRANSPORT = "RTP/AVP/TCP;unicast;interleaved=0-1"


def first_interleaved_channel(transport: str) -> int | None:
    """从 Transport 头里取出 interleaved 的第一个通道号，取不到返回 None。"""
    for part in transport.split(";"):
        key, _, value = part.strip().partition("=")
        if key.strip().lower() == "interleaved":
            first = value.split("-")[0].strip()
            if first.isdigit():
                return int(first)
    return None


@dataclass
class FakeTvSession:
    """一次镜像会话中假电视记录到的内容。"""

    video_frames: list[bytes] = field(default_factory=list)
    audio_frames: list[bytes] = field(default_factory=list)
    setup_order: list[str] = field(default_factory=list)
    setup_urls: list[str] = field(default_factory=list)
    headers: dict[str, str] = field(default_factory=dict)
    announced: bool = False
    recorded: bool = False
    channel_conflicts: list[str] = field(default_factory=list)


class FakeAirPlayTv:
    """假电视：一个最小 RTSP 服务端。"""

    def __init__(
        self, host: str = "127.0.0.1", port: int = 0, sealer_key: bytes = b"k" * 32
    ) -> None:
        """记录监听地址、端口与解密用的密钥。"""
        self.host = host
        self.port = port
        self.session = FakeTvSession()
        self._server: asyncio.AbstractServer | None = None
        self._sealer = Sealer(sealer_key)
        self._writers: set[asyncio.StreamWriter] = set()
        self._channel_kind: dict[int, str] = {}

    async def start(self) -> None:
        """启动服务，并记下实际监听的端口。"""
        self._server = await asyncio.start_server(self._handle, self.host, self.port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        """停止服务，并断开所有还连着的客户端。

        Python 3.12 的 ``Server.wait_closed()`` 会等到所有连接断开为止，客户端不关
        连接的话这里会永远挂着 —— 所以先把还连着的连接主动断掉。
        """
        for writer in list(self._writers):
            try:
                writer.close()
            except Exception:  # noqa: BLE001 - 断开失败不影响收尾
                LOGGER.debug("断开假电视的客户端连接时出错", exc_info=True)
        self._writers.clear()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    async def _handle(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        """处理一条客户端连接：RTSP 请求与 interleaved 数据混排。"""
        buffer = bytearray()
        self._writers.add(writer)
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                buffer += chunk
                while buffer:
                    if buffer[0] == INTERLEAVED:
                        if len(buffer) < 4:
                            break
                        channel = buffer[1]
                        length = struct.unpack_from(">H", buffer, 2)[0]
                        if len(buffer) < 4 + length:
                            break
                        payload = bytes(buffer[4 : 4 + length])
                        del buffer[: 4 + length]
                        self._on_interleaved(channel, payload)
                        continue

                    index = buffer.find(b"\r\n\r\n")
                    if index < 0:
                        break
                    head = bytes(buffer[:index])
                    lines = head.decode("utf-8", "replace").split("\r\n")
                    if not lines or not lines[0]:
                        del buffer[: index + 4]
                        continue
                    parts = lines[0].split(" ", 2)
                    method = parts[0]
                    url = parts[1] if len(parts) > 1 else "/"
                    headers: dict[str, str] = {}
                    for line in lines[1:]:
                        if ":" in line:
                            key, _, value = line.partition(":")
                            headers[key.strip().lower()] = value.strip()
                    # Content-Length 可能是非法的，要按 0 处理：int() 直接抛出去
                    # 会把连接协程打死，那客户端就只拿到 EOF，再也收不到应答。
                    length = content_length(head)
                    if len(buffer) < index + 4 + length:
                        break
                    body = bytes(buffer[index + 4 : index + 4 + length])
                    del buffer[: index + 4 + length]
                    await self._dispatch(RtspRequest(method, url, headers, body), writer)
        except (ConnectionError, EOFError, OSError):
            pass
        finally:
            self._writers.discard(writer)
            writer.close()

    def _on_interleaved(self, channel: int, payload: bytes) -> None:
        """解开一帧密文，按通道分到视频或音频列表。"""
        kind = self._channel_kind.get(channel)
        if kind is None:
            return
        try:
            sealed = SealedFrame.from_bytes(payload)
            plain = self._sealer.open(sealed)
        except Exception:  # noqa: BLE001 - 解不开就当噪声丢弃
            return
        if kind == "audio":
            self.session.audio_frames.append(plain)
        else:
            self.session.video_frames.append(plain)

    async def _dispatch(
        self, request: RtspRequest, writer: asyncio.StreamWriter
    ) -> None:
        """处理一条 RTSP 请求并回应答。"""
        cseq = request.headers.get("cseq", "1")
        if request.method == "ANNOUNCE":
            self.session.announced = True
            self.session.headers.update(request.headers)
            await self._reply(writer, 200, "OK", cseq)
        elif request.method == "SETUP":
            kind = "audio" if "audio" in request.url.lower() else "video"
            self.session.setup_order.append(kind)
            self.session.setup_urls.append(request.url)
            transport = request.headers.get("transport", "")
            channel = first_interleaved_channel(transport)
            if channel is not None:
                previous = self._channel_kind.get(channel)
                if previous is not None and previous != kind:
                    # 同一个通道被两个流抢：不能静默改写归属，否则帧会凭空跑到
                    # 另一个列表里，而且没有任何症状能让人发现。保留先到的绑定，
                    # 并把冲突记下来。
                    conflict = f"通道 {channel} 同时被 {previous} 与 {kind} 使用"
                    self.session.channel_conflicts.append(conflict)
                    LOGGER.warning("假电视检测到通道冲突：%s", conflict)
                else:
                    self._channel_kind[channel] = kind
            await self._reply(
                writer,
                200,
                "OK",
                cseq,
                extra={"Transport": transport or DEFAULT_TRANSPORT},
            )
        elif request.method == "RECORD":
            self.session.recorded = True
            await self._reply(writer, 200, "OK", cseq)
        else:
            await self._reply(writer, 200, "OK", cseq)

    async def _reply(
        self,
        writer: asyncio.StreamWriter,
        status: int,
        reason: str,
        cseq: str,
        extra: dict[str, str] | None = None,
    ) -> None:
        """回一条 RTSP 应答，正文长度固定为 0。"""
        payload = f"RTSP/1.0 {status} {reason}\r\nCSeq: {cseq}\r\n".encode("utf-8")
        for key, value in (extra or {}).items():
            payload += f"{key}: {value}\r\n".encode("utf-8")
        payload += b"Content-Length: 0\r\n\r\n"
        writer.write(payload)
        await writer.drain()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_fake_tv.py -q`
Expected: PASS（7 passed）

- [ ] **Step 5: 提交**

```bash
git add tests/fake_tv tests/unit/test_fake_tv.py
git commit -m "test(sender): 新增假电视桩用于协议链路验证"
```
---

### Task 14: 发送会话编排

**Files:**
- Create: `castbridge/sender/session.py`
- Create: `castbridge/sender/probe.py`
- Create: `tests/integration/__init__.py`
- Create: `tests/integration/test_end_to_end.py`

**Interfaces:**
- Consumes: `castbridge.core.discovery.AirPlayReceiver`、`castbridge.core.config.Settings`、`castbridge.sender.protocol.rtsp.RtspClient`、`castbridge.sender.protocol.rtsp.MAX_INTERLEAVED_PAYLOAD`、`castbridge.sender.protocol.seal.Sealer`
- Produces:
  - `@dataclass(frozen=True) class SessionResult`：`frames_sent: int`、`bytes_sent: int`、`seconds: float`、`stopped_reason: str`
  - `class MirrorSession`：`__init__(receiver: AirPlayReceiver, settings: Settings, sealer: Sealer, client: RtspClient | None = None)`；`async def setup() -> None`；`async def send_frame(payload: bytes) -> int`；`async def run(max_frames: int | None = None, frame_payload: bytes = b"") -> SessionResult`；`async def stop() -> None`
  - `castbridge/sender/probe.py`：`PROBE_SHAPES = ("video-first", "audio-first")`；`def choose_shape(order: list[str]) -> str`；`def load_shape(path: Path) -> str | None`；`def save_shape(path: Path, shape: str) -> None`

- [ ] **Step 1: 写失败测试**

`tests/integration/test_end_to_end.py`：

```python
from __future__ import annotations

import asyncio
from pathlib import Path

from castbridge.core.config import Settings
from castbridge.core.discovery import parse_txt_record
from castbridge.sender.protocol.seal import Sealer
from castbridge.sender.session import MirrorSession
from tests.fake_tv.server import FakeAirPlayTv


def test_session_sends_frames_to_fake_tv() -> None:
    """端到端：会话要能把帧送到假电视并被解开。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record(
                "假电视", "127.0.0.1", tv.port, {"features": "1"}
            )
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            result = await session.run(max_frames=3, frame_payload=b"\xaa\xbb\xcc")
            await session.stop()
            return result, tv.session
        finally:
            await tv.stop()

    result, session = asyncio.run(scenario())
    assert result.frames_sent == 3
    assert result.bytes_sent > 0
    assert session.announced is True
    assert session.recorded is True
    assert session.setup_order == ["video"]
    assert session.video_frames == [b"\xaa\xbb\xcc"] * 3


def test_session_counters_are_strictly_monotonic() -> None:
    """每帧的计数器必须严格递增且不复用 —— 这是 nonce 唯一性的前提。"""
    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record(
                "假电视", "127.0.0.1", tv.port, {"features": "1"}
            )
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            counters = [await session.send_frame(b"\xaa") for _ in range(3)]
            await session.stop()
            return counters
        finally:
            await tv.stop()

    counters = asyncio.run(scenario())
    assert len(set(counters)) == len(counters), "计数器不能复用"
    assert counters == sorted(counters), "计数器必须严格递增"
    assert counters[1] - counters[0] == 1


def test_session_setup_url_carries_the_port() -> None:
    """SETUP 的请求 URL 必须带端口 —— 省略端口等于默认 554，真机会拒绝。"""

    async def scenario():
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record("假电视", "127.0.0.1", tv.port, {"features": "1"})
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            await session.stop()
            return tv.session.setup_urls, tv.port
        finally:
            await tv.stop()

    urls, port = asyncio.run(scenario())
    assert urls == [f"rtsp://127.0.0.1:{port}/video"]


def test_session_rejects_an_oversized_frame_with_a_clear_message() -> None:
    """帧超过 RTSP interleaved 的上限时要说清大小与上限，不能只抛一个泛化的 ValueError。"""

    async def scenario() -> str:
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record("假电视", "127.0.0.1", tv.port, {"features": "1"})
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            try:
                await session.send_frame(b"\x00" * 70000)
            except ValueError as exc:
                return str(exc)
            finally:
                await session.stop()
            raise AssertionError("应当抛出 ValueError")
        finally:
            await tv.stop()

    message = asyncio.run(scenario())
    assert "70024" in message
    assert "65535" in message


def test_probe_shape_follows_setup_order() -> None:
    """SETUP 顺序要能映射成形态名。"""
    from castbridge.sender.probe import choose_shape

    assert choose_shape(["video", "audio"]) == "video-first"
    assert choose_shape(["audio", "video"]) == "audio-first"
    assert choose_shape([]) == "video-first"


def test_probe_shape_roundtrip(tmp_path: Path) -> None:
    """记住的形态要能存下来再读回来。"""
    from castbridge.sender.probe import load_shape, save_shape

    path = tmp_path / "shape.json"
    assert load_shape(path) is None
    save_shape(path, "audio-first")
    assert load_shape(path) == "audio-first"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_end_to_end.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.session'`

- [ ] **Step 3: 写实现**

`castbridge/sender/probe.py`：

```python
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
```

`castbridge/sender/session.py`：

```python
"""发送端会话编排：RTSP 会话 + 帧密封 + 推送。"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

from castbridge.core.config import Settings
from castbridge.core.discovery import AirPlayReceiver
from castbridge.core.logging import get_logger
from castbridge.sender.protocol.plist import dumps
from castbridge.sender.protocol.rtsp import MAX_INTERLEAVED_PAYLOAD, RtspClient
from castbridge.sender.protocol.seal import Sealer

LOGGER = get_logger(__name__)


@dataclass(frozen=True)
class SessionResult:
    """一次会话的结果。"""

    frames_sent: int = 0
    bytes_sent: int = 0
    seconds: float = 0.0
    stopped_reason: str = ""


class MirrorSession:
    """把加密后的帧推给接收端。

    帧的来源由外部注入（采集 + 编码管线），本类只负责会话与传输，便于端到端测试。
    """

    def __init__(
        self,
        receiver: AirPlayReceiver,
        settings: Settings,
        sealer: Sealer,
        client: RtspClient | None = None,
    ) -> None:
        """记录接收端、配置与密封器；连接在 setup() 里建立。"""
        self.receiver = receiver
        self.settings = settings
        self.sealer = sealer
        self.client = client or RtspClient(receiver.address, receiver.port)
        self._counter = 0
        self._stop = asyncio.Event()

    async def setup(self) -> None:
        """建立 RTSP 会话：ANNOUNCE → SETUP → RECORD。"""
        await self.client.connect()
        await self.client.announce(
            {
                "Content-Type": "application/x-apple-binary-plist",
                "x-apple-version": "1.0",
                "x-apple-client-name": "CastBridge",
                "x-apple-client-id": self.settings.device_name,
            },
            # ANNOUNCE 正文必须是真的二进制 plist —— Content-Type 声明的是
            # application/x-apple-binary-plist，空正文会让电视直接拒绝这次会话。
            dumps(
                {
                    "deviceID": self.settings.device_name,
                    "model": self.settings.device_name,
                    "srcvers": "170.16",
                    "vv": 1,
                    "sessionID": 1,
                    "location": 0,
                    "source-version": 1,
                }
            ),
        )
        await self.client.setup(
            f"rtsp://{self.receiver.address}:{self.receiver.port}/video",
            {
                "Transport": "RTP/AVP/TCP;unicast;interleaved=0-1",
                "Content-Type": "video/mp4",
            },
        )
        if self.settings.include_audio:
            await self.client.setup(
                f"rtsp://{self.receiver.address}:{self.receiver.port}/audio",
                {
                    "Transport": "RTP/AVP/TCP;unicast;interleaved=2-3",
                    "Content-Type": "audio/mpeg",
                },
            )
        await self.client.record({"Range": "npt=0.000-"}, b"")

    def _next_sealed(self, payload: bytes) -> tuple[int, bytes]:
        """用当前计数器密封一帧并推进计数器，返回 (计数器, 密封后的字节)。

        计数器必须严格单调递增且不得回绕 —— 同一密钥下重复用同一个计数器，会让
        两次密封产出完全相同的密文，构成 two-time-pad 泄露。
        """
        counter = self._counter
        self._counter += 1
        return counter, self.sealer.seal_raw(payload, counter)

    async def send_frame(self, payload: bytes) -> int:
        """密封并推送一帧，返回本次使用的计数器。"""
        counter, sealed = self._next_sealed(payload)
        # RTSP interleaved 的长度字段是 16 位，超了会在传输层抛一个泛化的
        # ValueError；这里提前拦下来，把真正的帧大小与上限说清楚。
        if len(sealed) > MAX_INTERLEAVED_PAYLOAD:
            raise ValueError(
                f"单帧 {len(sealed)} 字节超过 RTSP interleaved 上限 "
                f"{MAX_INTERLEAVED_PAYLOAD} 字节，发送方需要先分片"
            )
        await self.client.send_interleaved(0, sealed)
        return counter

    async def stop(self) -> None:
        """结束会话并关闭连接。"""
        self._stop.set()
        await self.client.close()

    async def run(
        self, max_frames: int | None = None, frame_payload: bytes = b""
    ) -> SessionResult:
        """跑一次会话；max_frames 为 None 时一直跑到 stop() 被调用。"""
        started = time.monotonic()
        frames = 0
        total_bytes = 0
        reason = "完成"
        try:
            # setup 也要在 try 里：握手失败时不能把连接漏在外面
            await self.setup()
            while not self._stop.is_set():
                if max_frames is not None and frames >= max_frames:
                    reason = "达到 max_frames"
                    break
                _counter, sealed = self._next_sealed(frame_payload)
                await self.client.send_interleaved(0, sealed)
                frames += 1
                total_bytes += len(sealed)
                await asyncio.sleep(1 / max(1, self.settings.fps))
        except asyncio.CancelledError:
            reason = "被取消"
            raise
        except Exception as exc:  # noqa: BLE001 - 记录后结束会话
            LOGGER.exception("会话异常结束")
            reason = f"异常：{exc}"
        finally:
            await self.client.close()
        return SessionResult(
            frames_sent=frames,
            bytes_sent=total_bytes,
            seconds=time.monotonic() - started,
            stopped_reason=reason,
        )
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/integration/test_end_to_end.py -q`
Expected: PASS（6 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/session.py castbridge/sender/probe.py tests/integration
git commit -m "feat(sender): 新增发送会话编排与形态记忆"
```
---

### Task 14.5: 编码帧源与假电视出画面

**背景**：设计规格第 4.4 节要求「假电视桩……断言送出的帧能被 FFmpeg 解回来」，第 11 节把 M1 的交付物写成「假电视能出画面」。前面的任务里，编码器（Task 12）产出的 FLV 与 avcC（Task 5/6）没有任何下游消费方 —— 送出去的是不透明的字节。本任务补上这一段：把编码器的 FLV 拆成 AirPlay 镜像要的 AVCC 负载，并让假电视真的把画面解出来。

**为什么必须分片**：RTSP interleaved 的负载长度字段是 16 位，单次发送上限 65535 字节，而密封还要多占 24 字节（8 字节计数器前缀 + 16 字节 Poly1305 tag）→ 一个视频包最多 65511 字节。控制器在本机用真实编码器实测（libx264 + ultrafast + zerolatency）：

| 分辨率 | 最大帧 | 最大单个 NAL | 超过 65511 的帧 |
|---|---|---|---|
| 320×240@30（本次测试用） | 50,639 | 16,753 | 0 |
| 1280×720@30 / 6Mbps | 663,057 | 88,398 | 4 |
| 1920×1080@30 / 15Mbps | 1,586,167 | 210,674 | 4 |
| 1920×1080@60 / 15Mbps（**项目默认设置**） | 982,033 | 130,370 | 3 |
| 3840×2160@30 / 30Mbps | 4,848,764 | 610,830 | 5 |

单个 NAL 就可能超过 64KB，所以**按 NAL 切也不够**，只能按字节切。分片只发生在整包字节流上：接收方先读 128 字节的头（偏移 0 是逻辑负载的总长度），再按总长度把后续字节攒齐 —— 与真机「独立视频连接」上的读法一致，M2 若改用 MirrorBridge 式独立视频连接（`dataPort`）时这套读法也不用改。

**Files:**
- Create: `castbridge/sender/media/__init__.py`
- Create: `castbridge/sender/media/frames.py`
- Create: `tests/unit/test_frames.py`
- Create: `tests/integration/test_picture.py`

**Interfaces:**
- Consumes: `castbridge.sender.protocol.flv.FlvReader`（Task 5）、`castbridge.sender.protocol.h264.parse_avcc`（Task 6）、`castbridge.sender.protocol.rtsp.MAX_INTERLEAVED_PAYLOAD`（Task 10）、`castbridge.sender.session.MirrorSession`（Task 14）、`tests.fake_tv.server.FakeAirPlayTv`（Task 13）
- Produces:
  - `castbridge/sender/media/frames.py`：
    - `VIDEO_HEADER_SIZE = 128`、`KIND_DATA = 0`、`KIND_CODEC = 1`、`SUBTYPE_H264 = b"\x16\x01"`、`FLAG_KEYFRAME = 0x10`
    - `SEALED_OVERHEAD = 24`（密封一帧多出的字节数：8 字节计数器前缀 + 16 字节 Poly1305 tag）
    - `MAX_VIDEO_PACKET_SIZE = MAX_INTERLEAVED_PAYLOAD - SEALED_OVERHEAD`（一个视频包能有多大）
    - `@dataclass(frozen=True) class MirrorFrame`：`kind: str`（`"codec"`/`"frame"`）、`payload: bytes`、`keyframe: bool`、`timestamp_ms: int`
    - `class FrameSource`：`feed(chunk: bytes) -> list[MirrorFrame]`
    - `def build_video_packet(frame: MirrorFrame, width: int, height: int) -> bytes`
    - `def split_packet(packet: bytes, max_size: int = MAX_VIDEO_PACKET_SIZE) -> list[bytes]`
    - `class VideoStream`：`__init__(width: int, height: int)`、`feed(chunk: bytes) -> list[bytes]`
- 行为约定：
  1. `FrameSource` 喂入编码器吐出的 FLV 字节后，返回的 `MirrorFrame` 列表里，第一个是 `kind="codec"`（`payload` 是 avcC 记录），之后每个是 `kind="frame"`（`payload` 是 4 字节长度前缀的 AVCC 序列）。FLV 的 `end` 标记不算一帧。
  2. `build_video_packet` 产出 **128 字节头 + 负载**：偏移 0 是负载长度(u32 LE)、4 是类型、5 是标志（`0x10` = 关键帧）、6..7 是子类型、8..15 是时间戳(u64 LE)、16..23 是宽高（各 4 字节 float32 LE），其余是保留区。
  3. `VideoStream.feed` 把一批编码器字节变成一批可以直接送进会话的视频包。
  4. 一个视频包超过 `MAX_VIDEO_PACKET_SIZE` 时，`VideoStream.feed` 把它按**整包字节流**切成多块（每块不超过上限）；接收方按 128 字节头里的逻辑负载总长度把整包攒回来 —— 切块后拼回去必须与原包逐字节相同。

- [ ] **Step 1: 写失败测试**

`tests/unit/test_frames.py`：

```python
"""视频帧源与视频包封装的测试。"""

from __future__ import annotations

import struct

import pytest

from castbridge.sender.media.frames import (
    FLAG_KEYFRAME,
    KIND_CODEC,
    KIND_DATA,
    MAX_VIDEO_PACKET_SIZE,
    SUBTYPE_H264,
    VIDEO_HEADER_SIZE,
    FrameSource,
    MirrorFrame,
    VideoStream,
    build_video_packet,
    split_packet,
)
from castbridge.sender.protocol.flv import write_header, write_video_tag
from castbridge.sender.protocol.h264 import build_avcc, parse_avcc

# 由 FFmpeg (libx264, 320x240, ultrafast) 实际产出的 SPS/PPS
SPS = bytes.fromhex("67f4000b91968141fb0110000003001000000300a8f142aa00")
PPS = bytes.fromhex("68ce0f1920")

# 一个关键帧的 AVCC 负载：4 字节长度前缀 + 一个 IDR NAL
KEYFRAME_PAYLOAD = b"\x00\x00\x00\x03\x65\x88\x84"


def _flv() -> bytes:
    """一段 FLV：先是 avcC，再一个关键帧。"""
    return (
        write_header()
        + write_video_tag("config", 0, build_avcc(SPS, PPS))
        + write_video_tag("frame", 0, KEYFRAME_PAYLOAD, keyframe=True)
    )


def test_frame_source_splits_codec_and_frames() -> None:
    """帧源要把 avcC 与每个视频帧分开吐出来。"""
    frames = FrameSource().feed(_flv())
    assert [frame.kind for frame in frames] == ["codec", "frame"]
    assert frames[0].payload == build_avcc(SPS, PPS)
    assert frames[1].payload == KEYFRAME_PAYLOAD
    assert frames[1].keyframe is True


def test_frame_source_codec_payload_parses_as_avcc() -> None:
    """codec 包的负载必须能被解析成 avcC，拿到 SPS/PPS 与分辨率。"""
    frames = FrameSource().feed(_flv())
    config = parse_avcc(frames[0].payload)
    assert config.sps == SPS
    assert config.pps == PPS
    assert (config.width, config.height) == (320, 240)


def test_frame_source_ignores_end_tag() -> None:
    """序列结束标记不是一帧，不该被吐出来。"""
    frames = FrameSource().feed(_flv() + write_video_tag("end", 33, b""))
    assert [frame.kind for frame in frames] == ["codec", "frame"]


def test_video_packet_header_layout() -> None:
    """视频包的头：长度、类型、标志、子类型、时间戳、宽高。"""
    frame = MirrorFrame("frame", KEYFRAME_PAYLOAD, True, 1234)
    packet = build_video_packet(frame, 320, 240)
    assert len(packet) == VIDEO_HEADER_SIZE + len(KEYFRAME_PAYLOAD)
    assert struct.unpack_from("<I", packet, 0)[0] == len(KEYFRAME_PAYLOAD)
    assert packet[4] == KIND_DATA
    assert packet[5] == FLAG_KEYFRAME
    assert packet[6:8] == SUBTYPE_H264
    assert struct.unpack_from("<Q", packet, 8)[0] == 1234
    assert struct.unpack_from("<ff", packet, 16) == (320.0, 240.0)
    assert packet[VIDEO_HEADER_SIZE:] == KEYFRAME_PAYLOAD


def test_video_packet_codec_kind() -> None:
    """codec 包用类型 1。"""
    frame = MirrorFrame("codec", build_avcc(SPS, PPS), True, 0)
    packet = build_video_packet(frame, 320, 240)
    assert packet[4] == KIND_CODEC
    assert packet[5] == FLAG_KEYFRAME


def test_video_stream_returns_ready_to_send_packets() -> None:
    """视频流直接把编码器的字节变成可以送出的包。"""
    packets = VideoStream(width=320, height=240).feed(_flv())
    assert len(packets) == 2
    assert packets[0][4] == KIND_CODEC
    assert packets[1][4] == KIND_DATA


def test_split_packet_keeps_a_small_packet_whole() -> None:
    """装得下的时候不该切。"""
    packet = build_video_packet(MirrorFrame("frame", KEYFRAME_PAYLOAD, True, 1), 320, 240)
    assert split_packet(packet) == [packet]


def test_split_packet_cuts_an_oversized_packet() -> None:
    """超上限的包要按上限切开，而且拼回去与原包逐字节相同。"""
    payload = b"\x5a" * (MAX_VIDEO_PACKET_SIZE + 123)
    packet = build_video_packet(MirrorFrame("frame", payload, True, 1), 320, 240)
    blocks = split_packet(packet)
    assert len(blocks) == 2
    assert all(len(block) <= MAX_VIDEO_PACKET_SIZE for block in blocks)
    assert b"".join(blocks) == packet


def test_split_packet_rejects_a_limit_smaller_than_the_header() -> None:
    """上限连 128 字节的头都装不下时要报错。"""
    with pytest.raises(ValueError):
        split_packet(b"", max_size=VIDEO_HEADER_SIZE)


def test_video_packet_tolerates_a_negative_timestamp() -> None:
    """负时间戳不能把 struct 炸掉 —— 发送热路径不能被一个英文异常打断。"""
    frame = MirrorFrame("frame", KEYFRAME_PAYLOAD, True, -1)
    packet = build_video_packet(frame, 320, 240)
    assert struct.unpack_from("<Q", packet, 8)[0] == 0xFFFFFFFFFFFFFFFF


def test_video_stream_splits_oversized_frames() -> None:
    """视频流要把超大的视频包切开，否则 RTSP interleaved 装不下。"""
    payload = b"\x01" * (MAX_VIDEO_PACKET_SIZE + 100)
    flv = write_header() + write_video_tag("frame", 0, payload, keyframe=True)
    blocks = VideoStream(width=320, height=240).feed(flv)
    assert len(blocks) == 2
    assert all(len(block) <= MAX_VIDEO_PACKET_SIZE for block in blocks)
```

`tests/integration/test_picture.py`：

```python
"""端到端：送过去的帧必须能被假电视解成真正的画面。"""

from __future__ import annotations

import asyncio
import struct
from pathlib import Path

import av
import numpy as np

from castbridge.core.config import Settings
from castbridge.core.discovery import parse_txt_record
from castbridge.sender.media.frames import (
    FLAG_KEYFRAME,
    KIND_CODEC,
    KIND_DATA,
    MAX_VIDEO_PACKET_SIZE,
    VIDEO_HEADER_SIZE,
    VideoStream,
)
from castbridge.sender.protocol.h264 import parse_avcc
from castbridge.sender.protocol.seal import Sealer
from castbridge.sender.session import MirrorSession
from tests.fake_tv.server import FakeAirPlayTv

START_CODE = b"\x00\x00\x00\x01"
WIDTH = 320
HEIGHT = 240


def _encode_flv(path: Path) -> bytes:
    """用 PyAV（FFmpeg 的 Python 绑定）编一段真能解码的 H.264，包进 FLV。"""
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=30)
        context = stream.codec_context
        context.width = WIDTH
        context.height = HEIGHT
        context.pix_fmt = "yuv420p"
        context.options = {"tune": "zerolatency"}
        for index in range(6):
            pixels = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
            pixels[:, :, 0] = (index * 37) % 256
            pixels[:, :, 1] = (index * 11) % 256
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = index
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path.read_bytes()


def _encode_large_flv(
    path: Path, width: int, height: int, fps: int, bitrate_kbps: int
) -> bytes:
    """编一段噪点画面：关键帧大到会撑破 RTSP interleaved 的 64KB 上限。"""
    with av.open(str(path), "w") as out:
        stream = out.add_stream("libx264", rate=fps)
        context = stream.codec_context
        context.width = width
        context.height = height
        context.pix_fmt = "yuv420p"
        context.options = {"tune": "zerolatency"}
        context.bit_rate = bitrate_kbps * 1000
        for index in range(6):
            pixels = np.random.randint(0, 256, (height, width, 3), dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(pixels, format="rgb24")
            frame.pts = index
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path.read_bytes()


def _reassemble(blocks: list[bytes]) -> list[bytes]:
    """把分块到达的视频包字节流拼回完整的视频包。

    接收方的读法：先读 128 字节的头（偏移 0 是逻辑负载的总长度），再按总长度把
    后续字节攒齐 —— 与真机「独立视频连接」上的读法一致。
    """
    packets: list[bytes] = []
    buffer = bytearray()
    for block in blocks:
        buffer += block
        while len(buffer) >= VIDEO_HEADER_SIZE:
            payload_len = struct.unpack_from("<I", buffer, 0)[0]
            total = VIDEO_HEADER_SIZE + payload_len
            if len(buffer) < total:
                break
            packets.append(bytes(buffer[:total]))
            del buffer[:total]
    assert not buffer, f"有 {len(buffer)} 字节没拼完"
    return packets


def _avcc_to_annexb(payload: bytes) -> bytes:
    """AVCC（4 字节长度前缀）转 Annex-B（起始码）。"""
    out = bytearray()
    pos = 0
    while pos < len(payload):
        size = struct.unpack_from(">I", payload, pos)[0]
        out += START_CODE + payload[pos + 4 : pos + 4 + size]
        pos += 4 + size
    return bytes(out)


def test_fake_tv_decodes_the_frames_into_a_picture(tmp_path: Path) -> None:
    """假电视要能把送过去的帧解成真正的画面 —— 这是 M1 的交付物。"""
    flv = _encode_flv(tmp_path / "source.flv")

    async def scenario() -> list[bytes]:
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record("假电视", "127.0.0.1", tv.port, {"features": "1"})
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            stream = VideoStream(width=WIDTH, height=HEIGHT)
            for block in stream.feed(flv):
                await session.send_frame(block)
            await session.stop()
        finally:
            await tv.stop()
        # 必须在 tv.stop() 之后读：stop() 会等假电视的连接处理协程跑完，
        # 那时帧才真的被解开收进 video_frames。
        return tv.session.video_frames

    packets = _reassemble(asyncio.run(scenario()))
    assert packets, "假电视一个视频包都没收到"

    size, kind = struct.unpack_from("<IB", packets[0], 0)
    assert kind == KIND_CODEC
    config = parse_avcc(packets[0][VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])
    assert (config.width, config.height) == (WIDTH, HEIGHT)

    annexb = bytearray(START_CODE + config.sps + START_CODE + config.pps)
    for packet in packets[1:]:
        size, kind, flags = struct.unpack_from("<IBB", packet, 0)
        assert kind == KIND_DATA
        if flags & FLAG_KEYFRAME:
            annexb += START_CODE + config.sps + START_CODE + config.pps
        annexb += _avcc_to_annexb(packet[VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])

    out = tmp_path / "decoded.h264"
    out.write_bytes(bytes(annexb))
    decoded: list[tuple[int, int]] = []
    with av.open(str(out)) as source:
        for frame in source.decode(video=0):
            decoded.append((frame.width, frame.height))
    assert decoded, "FFmpeg 一个画面都没解出来"
    assert all(size == (WIDTH, HEIGHT) for size in decoded)


def test_fake_tv_decodes_a_frame_larger_than_the_interleaved_limit(
    tmp_path: Path,
) -> None:
    """关键帧超过 RTSP interleaved 的 64KB 上限时，要能分块送出并且照样解出画面。

    真实分辨率下这必然发生：实测 1080p@60fps/15Mbps 的关键帧最大 982,033 字节、
    单个 NAL 最大 130,370 字节 —— 连按 NAL 切都不够，只能按字节切。
    """
    flv = _encode_large_flv(tmp_path / "large.flv", 1280, 720, 30, 6000)

    async def scenario() -> list[bytes]:
        tv = FakeAirPlayTv()
        await tv.start()
        try:
            receiver = parse_txt_record("假电视", "127.0.0.1", tv.port, {"features": "1"})
            session = MirrorSession(
                receiver=receiver,
                settings=Settings(fps=60, include_audio=False),
                sealer=Sealer(b"k" * 32),
            )
            await session.setup()
            stream = VideoStream(width=1280, height=720)
            blocks = stream.feed(flv)
            assert len(blocks) > 1, "这一帧应该被切成多块"
            for block in blocks:
                assert len(block) <= MAX_VIDEO_PACKET_SIZE
                await session.send_frame(block)
            await session.stop()
        finally:
            await tv.stop()
        return tv.session.video_frames

    packets = _reassemble(asyncio.run(scenario()))
    assert packets, "假电视一个视频包都没收到"

    size, kind = struct.unpack_from("<IB", packets[0], 0)
    assert kind == KIND_CODEC
    config = parse_avcc(packets[0][VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])
    assert (config.width, config.height) == (1280, 720)

    annexb = bytearray(START_CODE + config.sps + START_CODE + config.pps)
    for packet in packets[1:]:
        size, kind, flags = struct.unpack_from("<IBB", packet, 0)
        assert kind == KIND_DATA
        if flags & FLAG_KEYFRAME:
            annexb += START_CODE + config.sps + START_CODE + config.pps
        annexb += _avcc_to_annexb(packet[VIDEO_HEADER_SIZE : VIDEO_HEADER_SIZE + size])

    out = tmp_path / "decoded_large.h264"
    out.write_bytes(bytes(annexb))
    decoded: list[tuple[int, int]] = []
    with av.open(str(out)) as source:
        for frame in source.decode(video=0):
            decoded.append((frame.width, frame.height))
    assert decoded, "FFmpeg 一个画面都没解出来"
    assert all(size == (1280, 720) for size in decoded)
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_frames.py tests/integration/test_picture.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.sender.media.frames'`

- [ ] **Step 3: 写实现**

`castbridge/sender/media/__init__.py`：

```python
"""发送端的媒体层：把编码器的输出变成 AirPlay 镜像要的格式。"""
```

`castbridge/sender/media/frames.py`：

```python
"""把编码器的 FLV 字节流变成 AirPlay 镜像要的视频包。

编码器（FFmpeg）吐出来的是 FLV。FLV 视频 tag 的负载本身就是 AirPlay 镜像要的
AVCC 格式（4 字节长度前缀的 NAL 序列），所以这里要做的只是把 FLV 的外皮拆掉：
开头那个 config tag 给出 avcC（里面有 SPS/PPS），之后的每个 frame tag 就是一帧。

视频包的形态参考 MirrorBridge（MIT，https://github.com/draczer01/mirrorbridge）
的镜像视频包：128 字节头 + 负载。头的字段依次是负载长度(u32 LE)、类型、标志、
子类型、时间戳、宽高（各 4 字节 float32 LE），其余是保留区。类型 1 是 codec 包
（负载是 avcC），类型 0 是数据包（负载是 AVCC 序列），标志的 0x10 位表示关键帧。

本文件是全新实现，没有复制 MirrorBridge 的代码；上面的链接只是说明线格式的来源。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from castbridge.sender.protocol.flv import FlvReader
from castbridge.sender.protocol.rtsp import MAX_INTERLEAVED_PAYLOAD

VIDEO_HEADER_SIZE = 128
KIND_DATA = 0
KIND_CODEC = 1
SUBTYPE_H264 = b"\x16\x01"
FLAG_KEYFRAME = 0x10

# 密封一帧要多出 24 字节：8 字节计数器前缀（SealedFrame.to_bytes 里的
# struct.pack(">Q", counter)）+ 16 字节 ChaCha20-Poly1305 tag。
SEALED_OVERHEAD = 24

# 一个视频包最多能有多大：RTSP interleaved 的长度字段是 16 位（65535 字节），
# 密封还要占 SEALED_OVERHEAD 字节。真实分辨率下这个上限一定会被碰到 ——
# 实测 1080p@60fps/15Mbps 的关键帧最大 982,033 字节、单 NAL 最大 130,370 字节。
MAX_VIDEO_PACKET_SIZE = MAX_INTERLEAVED_PAYLOAD - SEALED_OVERHEAD


@dataclass(frozen=True)
class MirrorFrame:
    """一个待发送的视频包的内容。"""

    kind: str
    payload: bytes
    keyframe: bool
    timestamp_ms: int


class FrameSource:
    """把编码器的 FLV 字节流拆成一个个视频包。"""

    def __init__(self) -> None:
        """创建一个空的帧源。"""
        self._reader = FlvReader()

    def feed(self, chunk: bytes) -> list[MirrorFrame]:
        """喂入编码器吐出的字节，返回这批凑齐的视频包。"""
        frames: list[MirrorFrame] = []
        for tag in self._reader.feed(chunk):
            if tag.kind == "config":
                frames.append(MirrorFrame("codec", tag.data, True, tag.pts_ms))
            elif tag.kind == "frame":
                frames.append(MirrorFrame("frame", tag.data, tag.keyframe, tag.pts_ms))
        return frames


def build_video_packet(frame: MirrorFrame, width: int, height: int) -> bytes:
    """把一个视频包封成 128 字节头 + 负载。"""
    header = bytearray(VIDEO_HEADER_SIZE)
    struct.pack_into("<I", header, 0, len(frame.payload))
    header[4] = KIND_CODEC if frame.kind == "codec" else KIND_DATA
    header[5] = FLAG_KEYFRAME if frame.keyframe else 0
    header[6:8] = SUBTYPE_H264
    # 时间戳字段是无符号 64 位：万一上游递来个负数，也要能写进去 ——
    # 不能让 struct 抛一个英文的 struct.error 把发送热路径打断。
    struct.pack_into("<Q", header, 8, frame.timestamp_ms & 0xFFFFFFFFFFFFFFFF)
    struct.pack_into("<ff", header, 16, float(width), float(height))
    return bytes(header) + frame.payload


def split_packet(packet: bytes, max_size: int = MAX_VIDEO_PACKET_SIZE) -> list[bytes]:
    """把一个视频包切成能塞进 RTSP interleaved 的若干块。

    切分只发生在**整包字节流**上：接收方先读 128 字节的头（偏移 0 是逻辑负载的
    总长度），再按总长度把后续字节攒齐 —— 与真机「独立视频连接」上的读法一致。
    """
    if max_size <= VIDEO_HEADER_SIZE:
        raise ValueError(
            f"单块上限 {max_size} 字节连 {VIDEO_HEADER_SIZE} 字节的头都装不下"
        )
    if len(packet) <= max_size:
        return [packet]
    return [
        packet[start : start + max_size]
        for start in range(0, len(packet), max_size)
    ]


class VideoStream:
    """把编码器的字节流变成可以直接送进会话的视频包。"""

    def __init__(self, width: int, height: int) -> None:
        """记录画面尺寸。"""
        self.width = width
        self.height = height
        self._source = FrameSource()

    def feed(self, chunk: bytes) -> list[bytes]:
        """喂入编码器吐出的字节，返回这批可以送出的视频包字节块。

        一个视频包超过 RTSP interleaved 的上限时会被切成多块 —— 接收方按 128 字节
        头里的逻辑负载总长度重新拼回去。
        """
        blocks: list[bytes] = []
        for frame in self._source.feed(chunk):
            blocks.extend(
                split_packet(build_video_packet(frame, self.width, self.height))
            )
        return blocks
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_frames.py tests/integration/test_picture.py -q`
Expected: PASS（12 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/sender/media tests/unit/test_frames.py tests/integration/test_picture.py
git commit -m "feat(sender): 新增编码帧源并让假电视解出真实画面"
```

---
### Task 15: CLI 骨架

**Files:**
- Create: `castbridge/core/cli.py`
- Create: `tests/unit/test_cli.py`

**Interfaces:**
- Consumes: `castbridge.core.discovery.discover`、`castbridge.core.config.ConfigStore`、`castbridge.sender.encoder.probe_encoders`
- Produces:
  - `def build_parser() -> argparse.ArgumentParser`
  - `def main(argv: list[str] | None = None) -> int`（`scan` / `doctor` / `send` 三个子命令）

**行为约定**：
- `castbridge scan` 列出发现的接收端（名称、地址、是否支持镜像、是否需要 FairPlay）；无设备时打印提示并返回 0
- `castbridge doctor` 打印 FFmpeg 路径、可用编码器、采集后端可用性、Python 版本；任何一项缺失都打印警告但仍返回 0
- `castbridge send --device NAME`：
  - 找不到匹配的接收端 → 返回 2
  - 接收端不支持视频镜像 → 返回 3，并说明其 `features` 位
  - 接收端需要 Apple FairPlay → 返回 3，并说明本版本未实现
  - 接收端可用但**本阶段尚未实现配对握手**，无法生成接收端认可的加密流 → 返回 3，并明确说明「配对将在 M2 接入」

> `send` 在 M1 阶段**不伪装成已投屏**：任何无法真正推屏的情况都要返回非零并说清原因。

- [ ] **Step 1: 写失败测试**

`tests/unit/test_cli.py`：

```python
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
```

- [ ] **Step 2: 运行测试确认失败**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_cli.py -q`
Expected: FAIL —— `ModuleNotFoundError: No module named 'castbridge.core.cli'`

- [ ] **Step 3: 写实现**

`castbridge/core/cli.py`：

```python
"""命令行入口。

castbridge scan      列出局域网内的 AirPlay 接收端
castbridge doctor    自查 FFmpeg / 编码器 / 采集后端
castbridge send      向指定接收端投屏
"""

from __future__ import annotations

import argparse
import platform
import shutil
import sys

from castbridge.core.discovery import SERVICE_TYPE, AirPlayReceiver, discover
from castbridge.core.logging import get_logger, setup_logging
from castbridge.sender.encoder import probe_encoders

LOGGER = get_logger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """构造命令行解析器。"""
    parser = argparse.ArgumentParser(
        prog="castbridge", description="AirPlay 镜像投屏：PC 投到电视，苹果设备投到本机"
    )
    subparsers = parser.add_subparsers(dest="command")

    scan = subparsers.add_parser("scan", help="列出局域网内的 AirPlay 接收端")
    scan.add_argument("--timeout", type=float, default=3.0, help="扫描秒数")

    subparsers.add_parser("doctor", help="自查运行环境")

    send = subparsers.add_parser("send", help="向接收端投屏")
    send.add_argument("--device", required=True, help="接收端名称")
    send.add_argument("--timeout", type=float, default=3.0, help="扫描秒数")

    return parser


def _cmd_scan(timeout: float) -> int:
    """列出局域网内的 AirPlay 接收端。"""
    receivers = discover(timeout=timeout)
    if not receivers:
        print("未发现 AirPlay 接收端。检查是否在同一局域网、是否开启了访客网络隔离。")
        return 0
    print(f"发现 {len(receivers)} 台接收端：")
    for item in receivers:
        mirror = "支持镜像" if item.supports_mirroring else "不支持镜像"
        fairplay = "需 FairPlay" if item.needs_fairplay else "免 FairPlay"
        print(
            f"  - {item.name}  {item.address}:{item.port}  "
            f"[{mirror}][{fairplay}]  model={item.model or '未知'}"
        )
    return 0


def _cmd_doctor() -> int:
    """自查运行环境：FFmpeg、编码器、采集后端、Python 版本。"""
    print(f"Python: {platform.python_version()} ({sys.executable})")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        print(f"FFmpeg: {ffmpeg}")
    else:
        print("FFmpeg: 未找到 —— 请安装并加入 PATH")
    encoders = probe_encoders()
    if encoders:
        print(f"可用编码器: {', '.join(encoders)}")
    else:
        print("可用编码器: 无 —— 投屏将不可用")
    try:
        from castbridge.sender.capture import select_backend

        backend = select_backend()
        print(f"采集后端: {backend.name}")
        backend.stop()
    except Exception as exc:  # noqa: BLE001 - doctor 只报告不失败
        print(f"采集后端: 不可用（{exc}）")
    return 0


# mDNS 实例名的服务后缀。实例名本身**允许含点号**（RFC 6763 §4.1），
# 所以要按这个已知后缀剥离，不能按第一个点切。后缀由 discovery 的
# SERVICE_TYPE 派生 —— 两处各写一份字面量，改一处漏一处就会让设备名匹配
# 静默失配。
SERVICE_SUFFIX = "." + SERVICE_TYPE


def _matches_device(item: AirPlayReceiver, device: str) -> bool:
    """按裸名或完整 mDNS 实例名匹配设备。

    AirPlayReceiver.name 存的是完整实例名（例如「客厅电视._airplay._tcp.local.」），
    而用户只会敲裸名，两种都要认。

    实例名里可以带点号（RFC 6763 §4.1 允许，现实设备名如「Apple TV.2」
    「Living.Room TV」都属此类），所以裸名要按已知的服务后缀剥离，
    按第一个点切会把「Apple TV.2」截成「Apple TV」，导致 scan 能列出、
    send 却说找不到。
    """
    wanted = device.strip().lower()
    name = item.name.lower()
    label = name[: -len(SERVICE_SUFFIX)] if name.endswith(SERVICE_SUFFIX) else name
    return wanted in (name, label)


def _cmd_send(device: str, timeout: float) -> int:
    """向指定接收端投屏；无法真正推屏时返回非零并说清原因。"""
    receivers = discover(timeout=timeout)
    matches = [item for item in receivers if _matches_device(item, device)]
    if not matches:
        print(f"未找到名为 {device!r} 的接收端。可用设备：")
        for item in receivers:
            print(f"  - {item.name}")
        return 2
    receiver = matches[0]
    if not receiver.supports_mirroring:
        print(
            f"{receiver.name} 不支持视频镜像"
            f"（features={receiver.features:#x}），无法投屏。"
        )
        return 3
    if receiver.needs_fairplay:
        print(f"{receiver.name} 需要 Apple FairPlay 握手，本版本尚未实现。")
        return 3
    print(
        f"已找到 {receiver.name}（{receiver.address}）。"
        "但本阶段尚未实现 HAP 配对握手，无法生成接收端认可的加密流；"
        "配对将在 M2 接入。"
    )
    return 3


def main(argv: list[str] | None = None) -> int:
    """命令行主入口，返回进程退出码。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging("INFO")

    if args.command == "scan":
        return _cmd_scan(args.timeout)
    if args.command == "doctor":
        return _cmd_doctor()
    if args.command == "send":
        return _cmd_send(args.device, args.timeout)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_cli.py -q`
Expected: PASS（8 passed）

再跑全量：Run: `.\.venv\Scripts\python.exe -m pytest -q` → Expected: 全部 PASS（≥ 71 passed）

- [ ] **Step 5: 提交**

```bash
git add castbridge/core/cli.py tests/unit/test_cli.py
git commit -m "feat(cli): 新增 scan/doctor/send 命令行骨架"
```

---

### Task 16: 最终审查修复轮（发布阻塞项）

**来源**：M0+M1 的**最终全分支审查**（审查范围 `7fcde8d..738223b`）给出的 4 个 Important
与 9 个裁定升级的 Minor。本轮只处理**发布阻塞**的那几条 —— 审查结论里明确写着「不做就不该推」。

**本轮要修的发现**

| 编号 | 位置 | 问题 | 改法 |
|---|---|---|---|
| I-1 | `tests/unit/test_encoder.py`、`.github/workflows/ci.yml` | 托管 runner 的 PATH 上**没有 FFmpeg**，而 `probe_encoders()` 第一步是 `shutil.which(ffmpeg)`，找不到就直接返回空列表 —— 那条用例断言的是 `["h264_qsv","h264_mf","libx264"]`，于是**两个 CI job 当场变红** | 用例里同时 monkeypatch `shutil.which`，让它不依赖运行环境；两个 job 都显式装 FFmpeg（`continue-on-error`，装不上也不该让流水线红） |
| I-2 | `castbridge/sender/protocol/flv.py`、`castbridge/sender/media/frames.py` | FLV 时间戳按**有符号**处理，超过 2**31 毫秒（约 24.85 天）就变成负数，一路带到发送热路径，把视频包的无符号 64 位时间戳字段炸成一个英文的 `struct.error` | FLV 时间戳按**无符号**读；合成时间偏移算出的负 pts 夹到 0；写包时再掩一层 `& 0xFFFFFFFFFFFFFFFF` |
| M-5 | `castbridge/sender/protocol/seal.py` | 计数器越界时 struct 抛英文的 `struct.error` —— 那种异常不继承 `ValueError`，调用方既接不住也看不懂 | 计数器取值统一走 `_counter_bytes()`，越界抛 `ValueError`、非整数抛 `TypeError`，都是中文说明 |
| M-6 | `tests/unit/test_seal.py` | 没有断言 tag 落在尾部 16 字节 —— 线格式写错了也测不出来 | 补一条断言：尾部 16 字节就是 Poly1305 tag，总长 = 8 + 密文 + 16 |
| M-7 | `castbridge/core/discovery.py` | `_parse_features` 的 docstring 声称支持「裸十六进制」，但 `int(raw, 0)` 把 `"4001"` 当**十进制**（4001 而不是 0x4001），文档是错的 | 只改 docstring 说清真实行为；**行为不动**（真实设备发的是 `0x` 前缀或十进制） |
| M-8 | `castbridge/sender/protocol/flv.py` | `write_video_tag` 的序列结束包落在帧间分支（首字节 `0x27`），而 FLV 规范与 FFmpeg 实测都是 `0x17` | 序列结束包按关键帧帧类型写（`0x17`）。实测依据：FFmpeg 真实产出的 FLV 里，视频 tag 依次是 `0x17/0`、`0x17/1`、`0x27/1`、`0x27/1`、`0x17/2` |
| M-9 | `.gitattributes`（新增） | 仓库 `core.autocrlf=true` 却没有 `.gitattributes`，Windows 重新 checkout 会得到 CRLF 工作区，破坏本项目「计划代码块 ↔ 工作区文件逐字节对拍」的纪律 | 加 `.gitattributes`：`* text=auto eol=lf` |

**本轮要动的文件**（内容以本节为准；同样的内容也已回填到各自原任务段）：


`castbridge/sender/protocol/flv.py`：

```python
# SPDX-License-Identifier: MIT
#
# 本文件改编自 MirrorBridge (https://github.com/draczer01/mirrorbridge) 的
# mirrorbridge/mirror/flv.py。
#
# 原文件许可声明（MIT License）：
#
# Copyright (c) 2026 MirrorBridge contributors
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# 改编内容：模块路径与包结构、模块与函数 docstring 译为中文、
# Optional[X] 标注改为 X | None、VideoTag 改为 @dataclass(frozen=True)、
# 补充测试与使用说明。
"""FLV 容器的读写。

AirPlay 镜像的视频不是裸 H.264，而是包在 FLV 里：每个 tag 自带长度，帧到齐即可用，
不用等下一帧来判定边界。tag 还带毫秒时间戳、关键帧标志，开头处带 FFmpeg 写出的 avcC。

布局（Adobe FLV 10.1, E.4）：9 字节头 "FLV" 01 flags offset，随后每个 tag 为
PreviousTagSize(u32) + type(8 音频 / 9 视频 / 18 脚本) + data size(u24) +
timestamp(u24 + 高位字节) + stream id(u24) + data。
视频 tag 的 data 以帧类型与 codec(7=AVC) 开头，再是 AVCPacketType
(0=avcC, 1=NAL 单元, 2=序列结束) 与 composition time offset(SI24, 毫秒)。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

TAG_VIDEO = 9
CODEC_AVC = 7
CONFIG, FRAME, END = "config", "frame", "end"
_ENHANCED_KINDS = {0: CONFIG, 1: FRAME, 2: END, 3: FRAME}


class FlvError(ValueError):
    """流不是带 H.264 的 FLV。"""


@dataclass(frozen=True)
class VideoTag:
    """一个已解出的视频 tag。"""

    kind: str
    dts_ms: int
    pts_ms: int
    keyframe: bool
    data: bytes


def _si24(data: bytes) -> int:
    value = int.from_bytes(data, "big")
    return value - (1 << 24) if value & 0x800000 else value


def _pts(timestamp: int, cts: bytes) -> int:
    """由 dts 与合成时间偏移算出 pts；算出来的负数一律夹到 0。

    FLV 里只有合成时间偏移是有符号的（24 位），时间戳本身是无符号的。
    偏移大到把 pts 推成负数时，负的显示时刻既没有意义也没有地方能表示 ——
    夹到 0 才不会把负数一路带到下游的时间戳字段里。
    """
    value = timestamp + _si24(cts)
    return value if value > 0 else 0


def _video_tag(data: bytes, timestamp: int) -> VideoTag | None:
    first = data[0]
    if first & 0x80:
        keyframe = (first >> 4) & 0x07 == 1
        packet = first & 0x0F
        if data[1:5] != b"avc1":
            raise FlvError(f"FFmpeg 发来的是 {bytes(data[1:5])!r}，不是 H.264")
        kind = _ENHANCED_KINDS.get(packet)
        if kind is None:
            return None
        if packet == 1:
            return VideoTag(kind, timestamp, _pts(timestamp, data[5:8]), keyframe, data[8:])
        return VideoTag(kind, timestamp, timestamp, keyframe, data[5:])
    if first & 0x0F != CODEC_AVC:
        raise FlvError(f"FLV 视频 codec 是 {first & 0x0F}，不是 H.264")
    if len(data) < 5:
        return None
    keyframe = first >> 4 == 1
    kind = {0: CONFIG, 1: FRAME, 2: END}.get(data[1])
    if kind is None:
        return None
    return VideoTag(kind, timestamp, _pts(timestamp, data[2:5]), keyframe, data[5:])


class FlvReader:
    """喂入字节流，每凑齐一个 tag 就返回。"""

    def __init__(self) -> None:
        """创建一个空的读取器。"""
        self._buf = bytearray()
        self._header_done = False
        self.tags = 0

    def feed(self, chunk: bytes) -> list[VideoTag]:
        """喂入字节流，每凑齐一个 tag 就返回。"""
        self._buf += chunk
        out: list[VideoTag] = []
        buf = self._buf
        pos = 0
        if not self._header_done:
            if len(buf) < 9:
                return out
            if buf[:3] != b"FLV":
                raise FlvError("流没有以 FLV 头开始")
            pos = struct.unpack_from(">I", buf, 5)[0] + 4
            if len(buf) < pos:
                return out
            self._header_done = True
        while len(buf) - pos >= 11:
            kind = buf[pos] & 0x1F
            size = int.from_bytes(buf[pos + 1 : pos + 4], "big")
            if len(buf) - pos < 11 + size + 4:
                break
            # FLV 的时间戳是**无符号**的：24 位低字节 + 1 字节高位扩展，
            # 合起来是 32 位无符号毫秒。曾按有符号处理，超过 2**31 毫秒
            # （约 24.85 天）就被当成负数，一路带到发送热路径上炸掉。
            timestamp = int.from_bytes(buf[pos + 4 : pos + 7], "big") | (buf[pos + 7] << 24)
            data = bytes(buf[pos + 11 : pos + 11 + size])
            pos += 11 + size + 4
            self.tags += 1
            if kind == TAG_VIDEO and data:
                tag = _video_tag(data, timestamp)
                if tag is not None:
                    out.append(tag)
        if pos:
            del buf[:pos]
        return out


def write_header() -> bytes:
    """只有视频轨的 FLV 头。"""
    return b"FLV\x01\x01" + struct.pack(">I", 9) + struct.pack(">I", 0)


def write_video_tag(
    kind: str, timestamp_ms: int, data: bytes, keyframe: bool = False, cts_ms: int = 0
) -> bytes:
    """一个 AVC 视频 tag 及其 PreviousTagSize。"""
    packet = {CONFIG: 0, FRAME: 1, END: 2}[kind]
    # 视频 tag 首字节 = 帧类型(高 4 位) | codec id(低 4 位)。序列结束包
    # （AVCVideoPacketType=2）按 FLV 规范要用帧类型 1，实测 FFmpeg 写出来的
    # 也是 0x17；当成帧间帧（0x27）会让一部分解复用器不认这个 tag。
    frame_type = 0x10 if (keyframe or kind in (CONFIG, END)) else 0x20
    body = bytes([frame_type | CODEC_AVC, packet])
    body += (cts_ms & 0xFFFFFF).to_bytes(3, "big") + data
    ts = timestamp_ms & 0xFFFFFFFF
    header = bytes([TAG_VIDEO]) + len(body).to_bytes(3, "big") + (ts & 0xFFFFFF).to_bytes(3, "big")
    header += bytes([ts >> 24]) + b"\x00\x00\x00"
    return header + body + struct.pack(">I", 11 + len(body))
```

`tests/unit/test_flv.py`：

```python
from castbridge.sender.protocol.flv import (
    FlvError,
    FlvReader,
    VideoTag,
    write_header,
    write_video_tag,
)


def test_reader_returns_config_then_frame() -> None:
    """应依次解出 config 与 frame 两个视频 tag。"""
    stream = write_header()
    stream += write_video_tag("config", 0, b"\x01\x64\x00\x1f", keyframe=True)
    stream += write_video_tag("frame", 33, b"\x00\x00\x00\x02\x65", keyframe=True)
    reader = FlvReader()
    tags = reader.feed(stream)
    assert [tag.kind for tag in tags] == ["config", "frame"]
    assert tags[0].data == b"\x01\x64\x00\x1f"
    assert tags[1].keyframe is True
    assert reader.tags == 2


def test_reader_handles_partial_chunks() -> None:
    """逐字节喂入也应解出完整的 tag。"""
    stream = write_header() + write_video_tag("frame", 40, b"\xaa\xbb", keyframe=True)
    reader = FlvReader()
    collected = []
    for index in range(len(stream)):
        collected.extend(reader.feed(stream[index : index + 1]))
    assert len(collected) == 1
    assert collected[0].data == b"\xaa\xbb"
    assert collected[0].dts_ms == 40


def test_non_frame_tag_is_ignored() -> None:
    """只有文件头时不应产出任何 tag。"""
    reader = FlvReader()
    assert reader.feed(write_header()) == []


def test_reader_rejects_non_flv_stream() -> None:
    """不是 FLV 开头的流必须抛 FlvError。"""
    reader = FlvReader()
    try:
        reader.feed(b"NOTFLV\x00\x00\x00\x09")
    except FlvError:
        return
    raise AssertionError("应当抛出 FlvError")


def test_video_tag_dataclass_defaults() -> None:
    """VideoTag 的字段应按位置顺序保存。"""
    tag = VideoTag("frame", 1, 2, False, b"x")
    assert tag.pts_ms == 2
    assert tag.keyframe is False


def test_reader_keeps_timestamps_unsigned() -> None:
    """FLV 的时间戳是无符号的：超过 2**31 毫秒（约 24.85 天）不能变成负数。

    负时间戳会一路带到发送热路径，把视频包的无符号 64 位时间戳字段炸掉。
    """
    stream = (
        write_header()
        + write_video_tag("frame", 0x80000000, b"\xaa\xbb", keyframe=True)
    )
    reader = FlvReader()
    tags = reader.feed(stream)
    assert len(tags) == 1
    assert tags[0].dts_ms == 0x80000000
    assert tags[0].pts_ms == 0x80000000


def test_reader_clamps_a_negative_composition_offset() -> None:
    """合成时间偏移把 pts 推成负数时要夹到 0，不能把负数带到下游。"""
    stream = (
        write_header()
        + write_video_tag(
            "frame", 0, b"\x00\x00\x00\x02\x65", keyframe=True, cts_ms=-100
        )
    )
    reader = FlvReader()
    tags = reader.feed(stream)
    assert len(tags) == 1
    assert tags[0].pts_ms == 0


def test_end_tag_uses_the_keyframe_frame_type() -> None:
    """序列结束包的帧类型字节必须是 0x17（FFmpeg 实测就是这么写的）。

    tag 布局：11 字节 tag 头 + 1 字节帧类型/codec + 1 字节 AVCVideoPacketType。
    """
    tag = write_video_tag("end", 0, b"")
    assert tag[11] == 0x17
    assert tag[12] == 2
```

`castbridge/sender/media/frames.py`：

```python
"""把编码器的 FLV 字节流变成 AirPlay 镜像要的视频包。

编码器（FFmpeg）吐出来的是 FLV。FLV 视频 tag 的负载本身就是 AirPlay 镜像要的
AVCC 格式（4 字节长度前缀的 NAL 序列），所以这里要做的只是把 FLV 的外皮拆掉：
开头那个 config tag 给出 avcC（里面有 SPS/PPS），之后的每个 frame tag 就是一帧。

视频包的形态参考 MirrorBridge（MIT，https://github.com/draczer01/mirrorbridge）
的镜像视频包：128 字节头 + 负载。头的字段依次是负载长度(u32 LE)、类型、标志、
子类型、时间戳、宽高（各 4 字节 float32 LE），其余是保留区。类型 1 是 codec 包
（负载是 avcC），类型 0 是数据包（负载是 AVCC 序列），标志的 0x10 位表示关键帧。

本文件是全新实现，没有复制 MirrorBridge 的代码；上面的链接只是说明线格式的来源。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from castbridge.sender.protocol.flv import FlvReader
from castbridge.sender.protocol.rtsp import MAX_INTERLEAVED_PAYLOAD

VIDEO_HEADER_SIZE = 128
KIND_DATA = 0
KIND_CODEC = 1
SUBTYPE_H264 = b"\x16\x01"
FLAG_KEYFRAME = 0x10

# 密封一帧要多出 24 字节：8 字节计数器前缀（SealedFrame.to_bytes 里的
# struct.pack(">Q", counter)）+ 16 字节 ChaCha20-Poly1305 tag。
SEALED_OVERHEAD = 24

# 一个视频包最多能有多大：RTSP interleaved 的长度字段是 16 位（65535 字节），
# 密封还要占 SEALED_OVERHEAD 字节。真实分辨率下这个上限一定会被碰到 ——
# 实测 1080p@60fps/15Mbps 的关键帧最大 982,033 字节、单 NAL 最大 130,370 字节。
MAX_VIDEO_PACKET_SIZE = MAX_INTERLEAVED_PAYLOAD - SEALED_OVERHEAD


@dataclass(frozen=True)
class MirrorFrame:
    """一个待发送的视频包的内容。"""

    kind: str
    payload: bytes
    keyframe: bool
    timestamp_ms: int


class FrameSource:
    """把编码器的 FLV 字节流拆成一个个视频包。"""

    def __init__(self) -> None:
        """创建一个空的帧源。"""
        self._reader = FlvReader()

    def feed(self, chunk: bytes) -> list[MirrorFrame]:
        """喂入编码器吐出的字节，返回这批凑齐的视频包。"""
        frames: list[MirrorFrame] = []
        for tag in self._reader.feed(chunk):
            if tag.kind == "config":
                frames.append(MirrorFrame("codec", tag.data, True, tag.pts_ms))
            elif tag.kind == "frame":
                frames.append(MirrorFrame("frame", tag.data, tag.keyframe, tag.pts_ms))
        return frames


def build_video_packet(frame: MirrorFrame, width: int, height: int) -> bytes:
    """把一个视频包封成 128 字节头 + 负载。"""
    header = bytearray(VIDEO_HEADER_SIZE)
    struct.pack_into("<I", header, 0, len(frame.payload))
    header[4] = KIND_CODEC if frame.kind == "codec" else KIND_DATA
    header[5] = FLAG_KEYFRAME if frame.keyframe else 0
    header[6:8] = SUBTYPE_H264
    # 时间戳字段是无符号 64 位：万一上游递来个负数，也要能写进去 ——
    # 不能让 struct 抛一个英文的 struct.error 把发送热路径打断。
    struct.pack_into("<Q", header, 8, frame.timestamp_ms & 0xFFFFFFFFFFFFFFFF)
    struct.pack_into("<ff", header, 16, float(width), float(height))
    return bytes(header) + frame.payload


def split_packet(packet: bytes, max_size: int = MAX_VIDEO_PACKET_SIZE) -> list[bytes]:
    """把一个视频包切成能塞进 RTSP interleaved 的若干块。

    切分只发生在**整包字节流**上：接收方先读 128 字节的头（偏移 0 是逻辑负载的
    总长度），再按总长度把后续字节攒齐 —— 与真机「独立视频连接」上的读法一致。
    """
    if max_size <= VIDEO_HEADER_SIZE:
        raise ValueError(
            f"单块上限 {max_size} 字节连 {VIDEO_HEADER_SIZE} 字节的头都装不下"
        )
    if len(packet) <= max_size:
        return [packet]
    return [
        packet[start : start + max_size]
        for start in range(0, len(packet), max_size)
    ]


class VideoStream:
    """把编码器的字节流变成可以直接送进会话的视频包。"""

    def __init__(self, width: int, height: int) -> None:
        """记录画面尺寸。"""
        self.width = width
        self.height = height
        self._source = FrameSource()

    def feed(self, chunk: bytes) -> list[bytes]:
        """喂入编码器吐出的字节，返回这批可以送出的视频包字节块。

        一个视频包超过 RTSP interleaved 的上限时会被切成多块 —— 接收方按 128 字节
        头里的逻辑负载总长度重新拼回去。
        """
        blocks: list[bytes] = []
        for frame in self._source.feed(chunk):
            blocks.extend(
                split_packet(build_video_packet(frame, self.width, self.height))
            )
        return blocks
```

`tests/unit/test_frames.py`：

```python
"""视频帧源与视频包封装的测试。"""

from __future__ import annotations

import struct

import pytest

from castbridge.sender.media.frames import (
    FLAG_KEYFRAME,
    KIND_CODEC,
    KIND_DATA,
    MAX_VIDEO_PACKET_SIZE,
    SUBTYPE_H264,
    VIDEO_HEADER_SIZE,
    FrameSource,
    MirrorFrame,
    VideoStream,
    build_video_packet,
    split_packet,
)
from castbridge.sender.protocol.flv import write_header, write_video_tag
from castbridge.sender.protocol.h264 import build_avcc, parse_avcc

# 由 FFmpeg (libx264, 320x240, ultrafast) 实际产出的 SPS/PPS
SPS = bytes.fromhex("67f4000b91968141fb0110000003001000000300a8f142aa00")
PPS = bytes.fromhex("68ce0f1920")

# 一个关键帧的 AVCC 负载：4 字节长度前缀 + 一个 IDR NAL
KEYFRAME_PAYLOAD = b"\x00\x00\x00\x03\x65\x88\x84"


def _flv() -> bytes:
    """一段 FLV：先是 avcC，再一个关键帧。"""
    return (
        write_header()
        + write_video_tag("config", 0, build_avcc(SPS, PPS))
        + write_video_tag("frame", 0, KEYFRAME_PAYLOAD, keyframe=True)
    )


def test_frame_source_splits_codec_and_frames() -> None:
    """帧源要把 avcC 与每个视频帧分开吐出来。"""
    frames = FrameSource().feed(_flv())
    assert [frame.kind for frame in frames] == ["codec", "frame"]
    assert frames[0].payload == build_avcc(SPS, PPS)
    assert frames[1].payload == KEYFRAME_PAYLOAD
    assert frames[1].keyframe is True


def test_frame_source_codec_payload_parses_as_avcc() -> None:
    """codec 包的负载必须能被解析成 avcC，拿到 SPS/PPS 与分辨率。"""
    frames = FrameSource().feed(_flv())
    config = parse_avcc(frames[0].payload)
    assert config.sps == SPS
    assert config.pps == PPS
    assert (config.width, config.height) == (320, 240)


def test_frame_source_ignores_end_tag() -> None:
    """序列结束标记不是一帧，不该被吐出来。"""
    frames = FrameSource().feed(_flv() + write_video_tag("end", 33, b""))
    assert [frame.kind for frame in frames] == ["codec", "frame"]


def test_video_packet_header_layout() -> None:
    """视频包的头：长度、类型、标志、子类型、时间戳、宽高。"""
    frame = MirrorFrame("frame", KEYFRAME_PAYLOAD, True, 1234)
    packet = build_video_packet(frame, 320, 240)
    assert len(packet) == VIDEO_HEADER_SIZE + len(KEYFRAME_PAYLOAD)
    assert struct.unpack_from("<I", packet, 0)[0] == len(KEYFRAME_PAYLOAD)
    assert packet[4] == KIND_DATA
    assert packet[5] == FLAG_KEYFRAME
    assert packet[6:8] == SUBTYPE_H264
    assert struct.unpack_from("<Q", packet, 8)[0] == 1234
    assert struct.unpack_from("<ff", packet, 16) == (320.0, 240.0)
    assert packet[VIDEO_HEADER_SIZE:] == KEYFRAME_PAYLOAD


def test_video_packet_codec_kind() -> None:
    """codec 包用类型 1。"""
    frame = MirrorFrame("codec", build_avcc(SPS, PPS), True, 0)
    packet = build_video_packet(frame, 320, 240)
    assert packet[4] == KIND_CODEC
    assert packet[5] == FLAG_KEYFRAME


def test_video_stream_returns_ready_to_send_packets() -> None:
    """视频流直接把编码器的字节变成可以送出的包。"""
    packets = VideoStream(width=320, height=240).feed(_flv())
    assert len(packets) == 2
    assert packets[0][4] == KIND_CODEC
    assert packets[1][4] == KIND_DATA


def test_split_packet_keeps_a_small_packet_whole() -> None:
    """装得下的时候不该切。"""
    packet = build_video_packet(MirrorFrame("frame", KEYFRAME_PAYLOAD, True, 1), 320, 240)
    assert split_packet(packet) == [packet]


def test_split_packet_cuts_an_oversized_packet() -> None:
    """超上限的包要按上限切开，而且拼回去与原包逐字节相同。"""
    payload = b"\x5a" * (MAX_VIDEO_PACKET_SIZE + 123)
    packet = build_video_packet(MirrorFrame("frame", payload, True, 1), 320, 240)
    blocks = split_packet(packet)
    assert len(blocks) == 2
    assert all(len(block) <= MAX_VIDEO_PACKET_SIZE for block in blocks)
    assert b"".join(blocks) == packet


def test_split_packet_rejects_a_limit_smaller_than_the_header() -> None:
    """上限连 128 字节的头都装不下时要报错。"""
    with pytest.raises(ValueError):
        split_packet(b"", max_size=VIDEO_HEADER_SIZE)


def test_video_packet_tolerates_a_negative_timestamp() -> None:
    """负时间戳不能把 struct 炸掉 —— 发送热路径不能被一个英文异常打断。"""
    frame = MirrorFrame("frame", KEYFRAME_PAYLOAD, True, -1)
    packet = build_video_packet(frame, 320, 240)
    assert struct.unpack_from("<Q", packet, 8)[0] == 0xFFFFFFFFFFFFFFFF


def test_video_stream_splits_oversized_frames() -> None:
    """视频流要把超大的视频包切开，否则 RTSP interleaved 装不下。"""
    payload = b"\x01" * (MAX_VIDEO_PACKET_SIZE + 100)
    flv = write_header() + write_video_tag("frame", 0, payload, keyframe=True)
    blocks = VideoStream(width=320, height=240).feed(flv)
    assert len(blocks) == 2
    assert all(len(block) <= MAX_VIDEO_PACKET_SIZE for block in blocks)
```

`castbridge/core/discovery.py`：

```python
"""通过 mDNS 发现局域网内的 AirPlay 接收端。"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass
from typing import Mapping

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

SERVICE_TYPE = "_airplay._tcp.local."

FEATURE_VIDEO_MIRROR = 0x00000001
FEATURE_NEEDS_FAIRPLAY = 0x00004000


@dataclass(frozen=True)
class AirPlayReceiver:
    """一台 AirPlay 接收端（Apple TV / 第三方 AirPlay 2 电视）。"""

    name: str
    address: str
    port: int
    device_id: str = ""
    model: str = ""
    features: int = 0
    src_vers: str = ""
    vv: str = ""
    pk: str = ""

    @property
    def supports_mirroring(self) -> bool:
        """是否支持视频镜像（features 的 bit 0）。"""
        return bool(self.features & FEATURE_VIDEO_MIRROR)

    @property
    def needs_fairplay(self) -> bool:
        """是否需要 Apple FairPlay 握手（features 的 bit 14）。"""
        return bool(self.features & FEATURE_NEEDS_FAIRPLAY)


def _parse_features(raw: str) -> int:
    """解析 features 位掩码。

    真实设备发的是 ``0x`` 前缀的十六进制（``0x5A7FFFF7``）或十进制，两种都能
    正确解析。注意**裸十六进制按十进制解读**：``int(raw, 0)`` 只在没有前缀时
    才当十进制，所以 ``"4001"`` 解析成 4001 而不是 0x4001 —— 不要依赖裸
    十六进制这种写法。
    """
    raw = (raw or "").strip()
    if not raw:
        return 0
    try:
        return int(raw, 0)
    except ValueError:
        pass
    try:
        return int(raw, 16)
    except ValueError:
        LOGGER.warning("无法解析 features=%r，按 0 处理", raw)
        return 0


def parse_txt_record(
    name: str, address: str, port: int, txt: Mapping[str, str]
) -> AirPlayReceiver:
    """把 mDNS 的 TXT 记录解析成 AirPlayReceiver。"""
    txt = {str(k): str(v) for k, v in (txt or {}).items()}
    return AirPlayReceiver(
        name=name,
        address=address,
        port=port,
        device_id=txt.get("deviceid", ""),
        model=txt.get("model", ""),
        features=_parse_features(txt.get("features", "")),
        src_vers=txt.get("srcvers", ""),
        vv=txt.get("vv", ""),
        pk=txt.get("pk", ""),
    )


def _decode(value: bytes | None) -> str:
    """把 TXT 属性的字节值解码成文本；没有值的布尔属性返回空串。"""
    if value is None:
        return ""
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("utf-8", "replace")


def discover(timeout: float = 3.0) -> list[AirPlayReceiver]:
    """浏览 _airplay._tcp.local.，返回超时前发现的接收端列表。"""
    from zeroconf import ServiceBrowser, Zeroconf

    found: dict[str, AirPlayReceiver] = {}

    class _Listener:
        """zeroconf 的 ServiceListener 实现。"""

        def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """收到新服务时读取并解析它的 TXT 记录。"""
            try:
                info = zc.get_service_info(type_, name, timeout=int(timeout * 1000))
                if info is None:
                    return
                addresses = (
                    info.parsed_addresses()
                    if hasattr(info, "parsed_addresses")
                    else []
                )
                if not addresses:
                    raw = info.addresses or []
                    addresses = [socket.inet_ntoa(addr) for addr in raw]
                if not addresses:
                    return
                txt = {
                    _decode(key): _decode(value)
                    for key, value in (info.properties or {}).items()
                }
                receiver = parse_txt_record(
                    name, addresses[0], info.port or 7000, txt
                )
            except Exception:  # noqa: BLE001 - 单个服务失败不应中断扫描
                LOGGER.exception("读取服务信息失败: %s", name)
                return
            found[name] = receiver

        def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """服务信息更新时重新解析。"""
            self.add_service(zc, type_, name)

        def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """服务下线时从结果里移除。"""
            found.pop(name, None)

    zeroconf = Zeroconf()
    try:
        browser = ServiceBrowser(zeroconf, SERVICE_TYPE, listener=_Listener())
        time.sleep(timeout)
        browser.cancel()
    finally:
        zeroconf.close()

    return sorted(found.values(), key=lambda item: item.name)
```

`castbridge/sender/protocol/seal.py`：

```python
"""会话密钥派生与 ChaCha20-Poly1305 密封。

AirPlay 镜像的每帧都用「计数器派生的 nonce」加密，接收方按同一计数器解密。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_LENGTH = 32
NONCE_LENGTH = 12
TAG_LENGTH = 16


def derive_session_key(shared_secret: bytes, salt: bytes, info: bytes) -> bytes:
    """由 pair-verify 的共享密钥派生会话密钥。"""
    return HKDF(
        algorithm=SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        info=info,
    ).derive(shared_secret)


def _counter_bytes(counter: int) -> bytes:
    """把计数器编成 8 字节大端；非法值在这里就被挡住。

    计数器必须是 0..2**64-1 的整数。越界时 struct 抛的是英文的 struct.error，
    那种异常既不继承 ValueError、也没有中文说明，调用方既接不住也看不懂。
    """
    if isinstance(counter, bool) or not isinstance(counter, int):
        raise TypeError(f"计数器必须是整数，收到 {type(counter).__name__}")
    if not 0 <= counter <= 0xFFFFFFFFFFFFFFFF:
        raise ValueError(f"计数器必须在 0 到 2**64-1 之间，收到 {counter}")
    return struct.pack(">Q", counter)


def _nonce(counter: int) -> bytes:
    """计数器转 12 字节 nonce：4 字节零 + 8 字节大端计数器。"""
    return b"\x00" * 4 + _counter_bytes(counter)


@dataclass(frozen=True)
class SealedFrame:
    """一帧密封后的数据。"""

    counter: int
    ciphertext: bytes
    tag: bytes

    def to_bytes(self) -> bytes:
        """序列化为 counter||ciphertext||tag 的连续字节。"""
        return _counter_bytes(self.counter) + self.ciphertext + self.tag

    @staticmethod
    def from_bytes(data: bytes) -> SealedFrame:
        """从 counter||ciphertext||tag 的连续字节还原。"""
        if len(data) < 8 + TAG_LENGTH:
            raise ValueError("密封数据过短")
        counter = struct.unpack_from(">Q", data, 0)[0]
        tag = data[-TAG_LENGTH:]
        ciphertext = data[8:-TAG_LENGTH]
        return SealedFrame(counter, ciphertext, tag)


class Sealer:
    """按帧计数器密封与解封。

    安全前置条件：同一把密钥下，计数器必须**严格单调递增**且不得回绕。
    nonce 完全由计数器派生，同一计数器用两次会让两次密封产生完全相同的密文，
    构成 two-time-pad 泄露。计数器由调用方（发送会话）负责保证。
    """

    def __init__(self, key: bytes) -> None:
        """用 32 字节会话密钥创建密封器。"""
        if len(key) != KEY_LENGTH:
            raise ValueError(f"密钥必须是 {KEY_LENGTH} 字节，收到 {len(key)}")
        self._aead = ChaCha20Poly1305(key)

    def seal(self, plaintext: bytes, counter: int) -> SealedFrame:
        """密封一帧；counter 在同一密钥下必须严格单调递增。"""
        sealed = self._aead.encrypt(_nonce(counter), plaintext, None)
        return SealedFrame(counter, sealed[:-TAG_LENGTH], sealed[-TAG_LENGTH:])

    def open(self, sealed: SealedFrame) -> bytes:
        """解封一帧；密文或计数器不匹配时抛 InvalidTag。"""
        return self._aead.decrypt(
            _nonce(sealed.counter), sealed.ciphertext + sealed.tag, None
        )

    def seal_raw(self, plaintext: bytes, counter: int) -> bytes:
        """密封并序列化成 counter||ciphertext||tag；counter 同样必须单调递增。"""
        return self.seal(plaintext, counter).to_bytes()
```

`tests/unit/test_seal.py`：

```python
import pytest
from cryptography.exceptions import InvalidTag

from castbridge.sender.protocol.seal import (
    SealedFrame,
    Sealer,
    derive_session_key,
)


def test_derive_session_key_is_deterministic() -> None:
    """同样的输入必须派生出同样的 32 字节密钥。"""
    key_a = derive_session_key(b"secret", b"salt", b"info")
    key_b = derive_session_key(b"secret", b"salt", b"info")
    assert key_a == key_b
    assert len(key_a) == 32


def test_derive_session_key_depends_on_all_inputs() -> None:
    """共享密钥、salt、info 任一变化都必须派生出不同的密钥。"""
    base = derive_session_key(b"secret", b"salt", b"info")
    assert derive_session_key(b"other", b"salt", b"info") != base
    assert derive_session_key(b"secret", b"other", b"info") != base
    assert derive_session_key(b"secret", b"salt", b"other") != base


def test_seal_open_roundtrip() -> None:
    """密封后应能原样解封。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello airplay", 1)
    assert sealer.open(sealed) == b"hello airplay"


def test_sealed_frame_carries_counter() -> None:
    """密封帧要带着计数器，且能原样序列化往返。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"data", 7)
    assert sealed.counter == 7
    assert SealedFrame.from_bytes(sealed.to_bytes()).counter == 7


def test_open_rejects_tampered_ciphertext() -> None:
    """密文被篡改必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    broken = SealedFrame(sealed.counter, b"X" + sealed.ciphertext[1:], sealed.tag)
    try:
        sealer.open(broken)
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_open_rejects_wrong_counter() -> None:
    """计数器不对必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    try:
        sealer.open(SealedFrame(2, sealed.ciphertext, sealed.tag))
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_seal_raw_is_prefixed_with_counter() -> None:
    """连续字节形式必须是 counter 开头。"""
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert int.from_bytes(raw[:8], "big") == 9
    assert len(raw) > 8


def test_seal_raw_puts_the_tag_in_the_last_16_bytes() -> None:
    """Poly1305 tag 必须落在最后 16 字节 —— 接收端就是从尾部切它的。

    断言必须**直接比对 AEAD 出来的 tag**，不能拿 ``SealedFrame.from_bytes(raw).tag``
    来比：from_bytes 自己就是从尾部切 16 字节当 tag 的，两边恒等、证明力为零 ——
    把线格式改成 ``counter‖tag‖ciphertext`` 它照样绿。
    """
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert len(raw) == 8 + len(b"abc") + 16
    assert raw[-16:] == sealer.seal(b"abc", 9).tag
    # 往返：尾部那 16 字节必须真的能当 tag 用
    assert sealer.open(SealedFrame.from_bytes(raw)) == b"abc"


def test_seal_rejects_a_counter_out_of_range() -> None:
    """计数器越界必须抛 ValueError，而不是 struct 抛的英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(ValueError):
        sealer.seal(b"data", -1)
    with pytest.raises(ValueError):
        sealer.seal(b"data", 1 << 64)


def test_seal_rejects_a_non_integer_counter() -> None:
    """计数器不是整数时必须抛 TypeError，不能让 struct 抛英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(TypeError):
        sealer.seal(b"data", "1")
```

`tests/unit/test_encoder.py`：

```python
import subprocess

import pytest

from castbridge.sender.encoder import (
    ENCODER_CANDIDATES,
    EncodeParams,
    build_capture_command,
    build_encode_command,
    parse_encoder_list,
    probe_encoders,
)


def test_encoder_candidates_order_is_fixed() -> None:
    """候选编码器的顺序是固定的。"""
    assert ENCODER_CANDIDATES == ("h264_qsv", "h264_nvenc", "h264_mf", "libx264")


def test_build_encode_command_uses_zero_latency_flags() -> None:
    """编码命令行要有低延迟参数、正确分辨率与码率，并输出 FLV 到管道。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_qsv"
    )
    command = build_encode_command(params)
    joined = " ".join(command)
    assert "-tune" in command and "zerolatency" in command
    assert "-bf" in command and "0" in command
    assert command[-3:] == ["-f", "flv", "pipe:1"]
    assert "h264_qsv" in joined
    assert "1920x1080" in joined
    assert "15000k" in joined


def test_build_encode_command_libx264_uses_preset() -> None:
    """libx264 要用 ultrafast + zerolatency。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="libx264"
    )
    command = build_encode_command(params)
    assert "ultrafast" in command
    assert "zerolatency" in command


def test_build_encode_command_nvenc_avoids_zerolatency() -> None:
    """h264_nvenc 不认 zerolatency（FFmpeg 会直接报错退出），要用 p1 + ll。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="h264_nvenc"
    )
    command = build_encode_command(params)
    assert "zerolatency" not in command
    assert "p1" in command
    assert "ll" in command


def test_build_encode_command_rejects_unknown_encoder() -> None:
    """未知编码器必须抛 ValueError，不能直接丢给 FFmpeg。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="h264_bogus"
    )
    try:
        build_encode_command(params)
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_parse_encoder_list_matches_ffmpeg_output() -> None:
    """要按 FFmpeg 的真实输出格式来匹配编码器名。"""
    text = (
        " Encoders:\n"
        " V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)\n"
        " V..... h264_qsv             H.264 / AVC / MPEG-4 AVC (codec h264)\n"
        " V..... libx264              libx264 H.264 / AVC / MPEG-4 AVC (codec h264)\n"
    )
    assert parse_encoder_list(text) == ["h264_qsv", "h264_nvenc", "libx264"]


def test_probe_encoders_returns_ordered_subset() -> None:
    """探测结果只能是候选的子集，且保持候选顺序。"""
    available = probe_encoders()
    assert set(available) <= set(ENCODER_CANDIDATES)
    order = [ENCODER_CANDIDATES.index(name) for name in available]
    assert order == sorted(order)


def test_build_capture_command_gdi_uses_gdigrab() -> None:
    """GDI 采集要用 gdigrab 抓桌面。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi")
    joined = " ".join(command)
    assert "gdigrab" in joined
    assert "desktop" in joined


def test_build_capture_command_gdi_pins_video_size() -> None:
    """GDI 采集必须钉死帧尺寸，否则 gdigrab 会按整个虚拟桌面输出，帧长对不上。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi")
    assert "-video_size" in command
    assert "1920x1080" in command
    # -video_size 是 gdigrab 的输入选项，必须排在 -i 之前
    assert command.index("-video_size") < command.index("-i")


def test_build_capture_command_gdi_passes_offsets() -> None:
    """GDI 采集要能指定裁剪原点，否则第二块显示器就整个丢了。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi", offset_x=1920, offset_y=0)
    assert command[command.index("-offset_x") + 1] == "1920"
    assert command[command.index("-offset_y") + 1] == "0"
    # 采集选项必须排在 -i 之前
    assert command.index("-offset_x") < command.index("-i")
    assert command.index("-offset_y") < command.index("-i")


def test_probe_encoders_excludes_candidates_that_fail_at_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """只看 FFmpeg 构建会漏掉驱动层面的不可用，探测必须真的启动一次编码器。"""
    listing = (
        " Encoders:\n"
        " V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)\n"
        " V..... h264_qsv             H.264 / AVC / MPEG-4 AVC (codec h264)\n"
        " V..... h264_mf              Media Foundation H.264 encoder (codec h264)\n"
    )
    probed: list[str] = []

    def fake_run(
        command: list[str],
        timeout: int = 20,
        input_bytes: bytes | None = None,
    ) -> subprocess.CompletedProcess[bytes]:
        if "-encoders" in command:
            return subprocess.CompletedProcess(command, 0, listing.encode("utf-8"), b"")
        encoder = command[command.index("-c:v") + 1]
        probed.append(encoder)
        code = 1 if encoder == "h264_nvenc" else 0
        return subprocess.CompletedProcess(command, code, b"", b"")

    # probe_encoders() 第一步是 shutil.which(ffmpeg)：找不到就直接返回空列表。
    # 托管 runner 的 PATH 上没有 ffmpeg，用例必须自己把这一步挡掉，否则
    # 断言的是 [] 而不是「剔除运行期失败的候选」。
    monkeypatch.setattr(
        "castbridge.sender.encoder.shutil.which", lambda name: f"/fake/bin/{name}"
    )
    monkeypatch.setattr("castbridge.sender.encoder._run_ffmpeg", fake_run)
    assert probe_encoders() == ["h264_qsv", "h264_mf", "libx264"]
    assert probed == list(ENCODER_CANDIDATES)


def test_probe_encoders_returns_empty_without_ffmpeg(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """找不到 ffmpeg 时返回空列表。"""
    monkeypatch.setattr("castbridge.sender.encoder.shutil.which", lambda name: None)
    assert probe_encoders() == []
```

`.github/workflows/ci.yml`：

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
jobs:
  windows:
    runs-on: windows-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      # 托管 runner 镜像**不带 FFmpeg**。装上它，编码器探测那条用例才能真的
      # 跑一次真实探测，而不是因为 PATH 上没有 ffmpeg 直接早退。
      # 装不上也不该让整条流水线红掉 —— 用例本身不依赖真实 ffmpeg。
      - name: 安装 FFmpeg
        run: choco install ffmpeg --no-progress
        continue-on-error: true
      - run: python -m pip install -e ".[dev,windows]" --index-url https://pypi.tuna.tsinghua.edu.cn/simple
      - run: python -m pytest -q
  ubuntu:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: 安装 FFmpeg
        run: sudo apt-get update && sudo apt-get install -y ffmpeg
        continue-on-error: true
      - run: python -m pip install -e ".[dev]" --index-url https://pypi.tuna.tsinghua.edu.cn/simple
      - name: 仅跑协议层单测（无 Windows 依赖）
        run: python -m pytest -q tests/unit
```

`.gitattributes`：

```
# 仓库里的文本一律以 LF 存储与检出。
#
# 本机 git 配了 core.autocrlf=true，没有 .gitattributes 时 Windows 重新
# checkout 会得到 CRLF 工作区，破坏本项目「计划代码块 ↔ 工作区文件逐字节
# 对拍」的纪律（预演脚本与审查都按 LF 口径比对）。
* text=auto eol=lf
```


- [ ] **Step 1: 写失败测试**

先按上面的清单补测试（每个编号至少一条），再改实现：

- `tests/unit/test_flv.py`：时间戳保持无符号、负的合成偏移夹到 0、序列结束包首字节是 `0x17`
- `tests/unit/test_frames.py`：负时间戳不能把 `struct` 炸掉
- `tests/unit/test_seal.py`：tag 在尾部 16 字节、计数器越界抛 `ValueError`
- `tests/unit/test_encoder.py`：`probe_encoders` 那条用例不依赖 PATH 上的 ffmpeg

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_flv.py tests/unit/test_frames.py tests/unit/test_seal.py tests/unit/test_encoder.py -q`
Expected: FAIL（此时实现还没改）

- [ ] **Step 2: 改实现**

按上面每个编号的「改法」改对应文件。**文件内容以本节给出的代码块为准，逐字节照抄**，
不要自己重新组织代码。

- [ ] **Step 3: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: 全部 PASS（≥ 157 passed；修复前是 150 passed）

- [ ] **Step 4: 提交**

```bash
git add castbridge/sender/protocol/flv.py castbridge/sender/media/frames.py castbridge/sender/protocol/seal.py tests/unit/test_flv.py tests/unit/test_frames.py tests/unit/test_seal.py tests/unit/test_encoder.py .github/workflows/ci.yml .gitattributes
git commit -m "fix(sender): 修掉时间戳越界、计数器校验与 CI 缺 FFmpeg"
```

---

### Task 17: 最终审查修复轮（M2 联调前必须修项）

**来源**：同一份最终全分支审查。这一轮的几条**不阻塞 M1 发布**，但审查结论写着
「M2 联调前必须做，别带到真电视上」—— 现在改比真机联调时再改便宜得多。

**本轮要修的发现**

| 编号 | 位置 | 问题 | 改法 |
|---|---|---|---|
| I-3 | `castbridge/sender/protocol/rtsp.py` | **写路径**没有超时：读路径的 `readuntil` 包了 `wait_for`，写路径的 `drain()` 却裸奔。对端一停读，TCP 发送缓冲填满，`drain()` 会一直挂着 —— 会话既发不出下一帧，也退不出去（`stop()` 关不掉它）。实测 `timeout=1.0` 时写路径阻塞了 20 秒 | 写路径统一走 `_drain()`：`wait_for` 包住 `drain()`，超时强制断开并抛中文的 `TimeoutError`；`close()` 的 `wait_closed()` 也加上界 |
| I-4 | `castbridge/sender/timing/ntp.py` | 响应的 precision 字段是 `0x00`，等于宣称「只有 1 秒精度」，与实际提供的 32.32 定点亚秒时间戳直接矛盾，也与设计规格 §7 的 ≤300ms 目标冲突 | 改成 `0xE9`（有符号的 -23，约 117 纳秒） |
| M-1 | `castbridge/sender/capture.py` | 同一个后端连着 `start()` 两次会**漏掉**一个还在采屏的 FFmpeg 进程（外加管道与读取线程）—— 实测第一次 `start()` 的 pid 在第二次 `start()` 后仍然存活 | 三个后端的 `start()` 开头都判「已经在运行」，重复启动直接抛 `RuntimeError` |
| M-2 | `castbridge/sender/capture.py` | `grab()` 报的退出码是 `None`（`poll()` 早于进程回收），而 `start()` 报的是真退出码 —— 同一故障两条路径给出矛盾诊断，排障会被带偏 | `_describe_exit()` 在 `poll()` 为 `None` 时 `wait()` 一会儿再取码 |
| M-3 | `castbridge/sender/capture.py` | 三级降级全挂时只抛一句「没有可用的屏幕采集后端」，用户完全无从知道原因（尺寸越界？驱动缺失？权限？） | 把最后一次失败的原因并进最终报错，并 `from last_error` 链上 |
| M-4 | `castbridge/sender/capture.py` | 进程活着却一帧都没出时，`_wait_startup()` **静默返回** —— 采集「成功」但永远出不来帧，投屏一路黑屏且没有任何报错 | 超时后抛 `RuntimeError`（带上 stderr 尾巴）；默认启动超时从 2 秒放宽到 5 秒，避免冷启动误判 |
| N-4 | `castbridge/core/cli.py` | `SERVICE_SUFFIX` 与 `discovery.SERVICE_TYPE` 是两份独立字面量，改一处漏一处就会让设备名匹配**静默失配** | 后缀由 `discovery.SERVICE_TYPE` 派生 |
| N-5 | 4 个 `__init__.py`、`tests/conftest.py` | 模块 docstring 缺失或不是中文，与仓库内其它文件不一致 | 各补一行中文 docstring |

**本轮要动的文件**（内容以本节为准；同样的内容也已回填到各自原任务段）：


`castbridge/sender/protocol/rtsp.py`：

```python
"""AirPlay 使用的 RTSP 会话客户端（TCP 7000）。"""

from __future__ import annotations

import asyncio
import struct
from dataclasses import dataclass, field

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

RTSP_VERSION = "RTSP/1.0"

# RTSP interleaved 的负载长度字段是 16 位，单次发送的上限就是 65535 字节。
MAX_INTERLEAVED_PAYLOAD = 0xFFFF


@dataclass(frozen=True)
class RtspResponse:
    """一条 RTSP 响应。"""

    status: int
    reason: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""

    @property
    def ok(self) -> bool:
        """状态码落在 2xx 区间时为 True。"""
        return 200 <= self.status < 300


@dataclass(frozen=True)
class RtspRequest:
    """一条 RTSP 请求。"""

    method: str
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    body: bytes = b""


def build_request_line(method: str, url: str, cseq: int) -> bytes:
    """构造 RTSP 请求行块：请求行 + 强制的 CSeq 头 + 结尾 CRLF。"""
    return f"{method} {url} {RTSP_VERSION}\r\nCSeq: {cseq}\r\n".encode("utf-8")


def parse_response(raw: bytes) -> RtspResponse:
    """解析 RTSP 响应。"""
    head, _, body = raw.partition(b"\r\n\r\n")
    lines = head.decode("utf-8", "replace").split("\r\n")
    if not lines or not lines[0]:
        raise ValueError("RTSP 响应为空")
    parts = lines[0].split(" ", 2)
    if len(parts) < 2 or not parts[1].isdigit():
        raise ValueError(f"RTSP 状态行无法解析：{lines[0]!r}")
    status = int(parts[1])
    reason = parts[2] if len(parts) > 2 else ""
    headers: dict[str, str] = {}
    for line in lines[1:]:
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        headers[key.strip().lower()] = value.strip()
    return RtspResponse(status=status, reason=reason, headers=headers, body=body)


def content_length(head: bytes) -> int:
    """从**报文头**里取 Content-Length（请求/响应都适用）；缺失或非法时按 0 处理。"""
    for line in head.decode("utf-8", "replace").split("\r\n")[1:]:
        key, sep, value = line.partition(":")
        if sep and key.strip().lower() == "content-length":
            try:
                return max(0, int(value.strip()))
            except ValueError:
                return 0
    return 0


class RtspClient:
    """一条 RTSP/TCP 连接上的会话。"""

    def __init__(self, address: str, port: int = 7000, timeout: float = 5.0) -> None:
        """记录对端地址、端口与超时；连接在 connect() 里建立。"""
        self.address = address
        self.port = port
        self.timeout = timeout
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._cseq = 0

    def _next_cseq(self) -> int:
        """返回下一个自增的 CSeq。"""
        self._cseq += 1
        return self._cseq

    async def connect(self) -> None:
        """建立到对端的 TCP 连接。"""
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.address, self.port), timeout=self.timeout
        )

    async def request(self, req: RtspRequest) -> RtspResponse:
        """发送一条 RTSP 请求并解析响应。"""
        if self._writer is None or self._reader is None:
            raise RuntimeError("尚未连接")
        headers = dict(req.headers)
        cseq = int(headers["CSeq"]) if "CSeq" in headers else self._next_cseq()
        headers["CSeq"] = str(cseq)
        headers.setdefault("User-Agent", "AirPlay/550.10")
        headers["Content-Length"] = str(len(req.body))

        payload = build_request_line(req.method, req.url, cseq)
        for key, value in headers.items():
            if key.lower() == "cseq":
                continue  # CSeq 已由请求行块写过一次，不能重复
            payload += f"{key}: {value}\r\n".encode("utf-8")
        payload += b"\r\n" + req.body

        self._writer.write(payload)
        await self._drain()

        head = await asyncio.wait_for(
            self._reader.readuntil(b"\r\n\r\n"), timeout=self.timeout
        )
        # 响应正文长度看**响应**的 Content-Length，而不是请求的
        length = content_length(head)
        body = b""
        if length:
            body = await asyncio.wait_for(
                self._reader.readexactly(length), timeout=self.timeout
            )
        response = parse_response(head + body)
        LOGGER.debug("%s -> %s", req.method, response.status)
        return response

    def _live_url(self) -> str:
        """返回会话用的 RTSP URL。

        端口必须写出来：省略端口等于用默认的 554，而 AirPlay 的 RTSP 在 7000，
        真电视会直接拒绝这个请求。
        """
        return f"rtsp://{self.address}:{self.port}/live"

    async def announce(self, headers: dict[str, str], body: bytes) -> RtspResponse:
        """发送 ANNOUNCE 请求。"""
        return await self.request(
            RtspRequest("ANNOUNCE", self._live_url(), headers, body)
        )

    async def setup(self, url: str, headers: dict[str, str]) -> RtspResponse:
        """发送 SETUP 请求。"""
        return await self.request(RtspRequest("SETUP", url, headers, b""))

    async def record(self, headers: dict[str, str], body: bytes) -> RtspResponse:
        """发送 RECORD 请求。"""
        return await self.request(
            RtspRequest("RECORD", self._live_url(), headers, body)
        )

    async def flush(self, headers: dict[str, str]) -> RtspResponse:
        """发送 FLUSH 请求。"""
        return await self.request(
            RtspRequest("FLUSH", self._live_url(), headers, b"")
        )

    async def send_interleaved(self, channel: int, payload: bytes) -> None:
        """按 RTSP interleaved 格式发送一帧数据（$ + 通道 + 2 字节长度 + 负载）。"""
        if self._writer is None:
            raise RuntimeError("尚未连接")
        if len(payload) > MAX_INTERLEAVED_PAYLOAD:
            raise ValueError(
                f"单帧 {len(payload)} 字节超过 interleaved 上限 "
                f"{MAX_INTERLEAVED_PAYLOAD} 字节"
            )
        frame = b"$" + bytes([channel]) + struct.pack(">H", len(payload)) + payload
        self._writer.write(frame)
        await self._drain()

    async def _drain(self) -> None:
        """把写缓冲刷出去，并给写路径加上超时。

        读路径的 readuntil 早就包了 wait_for，写路径却没有：对端一旦停止读，
        TCP 发送缓冲填满，drain() 会**一直**挂着 —— 会话既发不出下一帧，也
        退不出去（stop() 关不掉它）。写路径必须和读路径一样有上界。
        """
        if self._writer is None:
            raise RuntimeError("尚未连接")
        try:
            await asyncio.wait_for(self._writer.drain(), timeout=self.timeout)
        except TimeoutError as exc:
            # 写不动了：强制断开，别让关闭阶段卡在「把缓冲刷出去」上。
            try:
                self._writer.transport.abort()
            except Exception:  # noqa: BLE001 - 强制断开失败不影响主流程
                LOGGER.debug("强制断开 RTSP 连接时出错", exc_info=True)
            raise TimeoutError(f"写入 RTSP 数据超时（{self.timeout} 秒）") from exc

    async def close(self) -> None:
        """关闭连接并释放读写端。"""
        if self._writer is not None:
            self._writer.close()
            try:
                # 关闭也可能卡住：缓冲里的数据送不出去时，等连接真正关闭会
                # 一直等下去。给它一个上界，close() 必须能返回。
                await asyncio.wait_for(self._writer.wait_closed(), timeout=self.timeout)
            except Exception:  # noqa: BLE001 - 关闭失败不影响主流程
                LOGGER.debug("关闭 RTSP 连接时出错", exc_info=True)
        self._reader = None
        self._writer = None
```

`tests/unit/test_rtsp.py`：

```python
from __future__ import annotations

import asyncio
import time

import pytest

from castbridge.sender.protocol.rtsp import (
    RtspClient,
    RtspRequest,
    build_request_line,
    content_length,
    parse_response,
)


def test_build_request_line() -> None:
    """请求行块要以方法、URL、版本开头并以 CRLF 结尾。"""
    line = build_request_line("ANNOUNCE", "rtsp://1.2.3.4/live", 1)
    assert line.startswith(b"ANNOUNCE rtsp://1.2.3.4/live RTSP/1.0\r\n")
    assert line.endswith(b"\r\n")


def test_parse_response_reads_status_and_headers() -> None:
    """状态行、响应头与正文都要能解析出来。"""
    raw = (
        b"RTSP/1.0 200 OK\r\n"
        b"CSeq: 1\r\n"
        b"Content-Length: 2\r\n"
        b"\r\n"
        b"hi"
    )
    response = parse_response(raw)
    assert response.status == 200
    assert response.reason == "OK"
    assert response.headers["cseq"] == "1"
    assert response.body == b"hi"
    assert response.ok is True


def test_parse_response_handles_error_status() -> None:
    """4xx 状态码要能解析出来，且 ok 为 False。"""
    raw = b"RTSP/1.0 454 Session Not Found\r\nCSeq: 3\r\n\r\n"
    response = parse_response(raw)
    assert response.status == 454
    assert response.ok is False


def test_content_length_reads_response_header() -> None:
    """Content-Length 从响应头里读；缺失或非法时按 0 处理。"""
    assert content_length(b"RTSP/1.0 200 OK\r\nContent-Length: 4\r\n\r\n") == 4
    assert content_length(b"RTSP/1.0 200 OK\r\n\r\n") == 0
    assert content_length(b"RTSP/1.0 200 OK\r\nContent-Length: x\r\n\r\n") == 0


def test_client_sends_request_over_tcp(monkeypatch: pytest.MonkeyPatch) -> None:
    """客户端要把请求和 interleaved 帧写到连接上，且 CSeq 只出现一次。"""
    sent: dict[str, bytes] = {}

    class FakeStream:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            return b"abcd"

        def write(self, data: bytes) -> None:
            sent["data"] = sent.get("data", b"") + data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeStream, FakeStream]:
        return FakeStream(), FakeStream()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> RtspResponse:
        client = RtspClient("1.2.3.4")
        await client.connect()
        response = await client.request(
            RtspRequest("ANNOUNCE", "rtsp://1.2.3.4/live", {"CSeq": "1"}, b"")
        )
        await client.send_interleaved(0, b"\xaa\xbb")
        await client.close()
        return response

    response = asyncio.run(scenario())
    assert response.status == 200
    assert b"ANNOUNCE" in sent["data"]
    assert b"$\x00\x00\x02\xaa\xbb" in sent["data"]
    assert sent["data"].count(b"CSeq:") == 1


def test_client_requests_include_the_port(monkeypatch: pytest.MonkeyPatch) -> None:
    """请求 URL 必须带上端口：省略端口等于用默认的 554，真电视会拒绝这次会话。"""
    sent: dict[str, bytes] = {}

    class FakeStream:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            return b""

        def write(self, data: bytes) -> None:
            sent["data"] = sent.get("data", b"") + data

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeStream, FakeStream]:
        return FakeStream(), FakeStream()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> None:
        client = RtspClient("1.2.3.4", port=7000)
        await client.connect()
        await client.announce({}, b"")
        await client.record({}, b"")
        await client.flush({})
        await client.close()

    asyncio.run(scenario())
    assert b"ANNOUNCE rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]
    assert b"RECORD rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]
    assert b"FLUSH rtsp://1.2.3.4:7000/live RTSP/1.0" in sent["data"]


def test_client_reads_response_body_by_response_content_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """响应正文长度必须看响应自己的 Content-Length，而不是请求的。"""

    class FakeReader:
        async def readuntil(self, separator: bytes) -> bytes:
            return b"RTSP/1.0 200 OK\r\nCSeq: 1\r\nContent-Length: 4\r\n\r\n"

        async def readexactly(self, count: int) -> bytes:
            assert count == 4
            return b"abcd"

    class FakeWriter:
        def write(self, data: bytes) -> None:
            return None

        async def drain(self) -> None:
            return None

        def close(self) -> None:
            return None

        async def wait_closed(self) -> None:
            return None

    async def fake_open(host: str, port: int, **kwargs) -> tuple[FakeReader, FakeWriter]:
        return FakeReader(), FakeWriter()

    monkeypatch.setattr("asyncio.open_connection", fake_open)

    async def scenario() -> RtspResponse:
        client = RtspClient("1.2.3.4")
        await client.connect()
        return await client.request(
            RtspRequest("ANNOUNCE", "rtsp://1.2.3.4/live", {"CSeq": "1"}, b"")
        )

    response = asyncio.run(scenario())
    assert response.body == b"abcd"


def test_send_interleaved_times_out_when_the_peer_stops_reading() -> None:
    """对端停止读时，写路径必须按 timeout 报错，不能永远挂着。

    读路径早就包了 wait_for，写路径没有：对端一停读，TCP 发送缓冲填满，
    drain() 会一直挂着，会话既发不出下一帧，也退不出去。
    """

    class _BlockingTransport:
        """记录 abort() 调用的假传输。"""

        def __init__(self) -> None:
            """初始化标记。"""
            self.aborted = False

        def abort(self) -> None:
            """记下强制断开。"""
            self.aborted = True

    class _BlockingWriter:
        """模拟一个写不出去的连接：drain() 永远不返回。"""

        def __init__(self) -> None:
            """准备传输层与写入记录。"""
            self.transport = _BlockingTransport()
            self.written: list[bytes] = []

        def write(self, data: bytes) -> None:
            """假装写成功。"""
            self.written.append(data)

        async def drain(self) -> None:
            """永远不返回，模拟发送缓冲被填满。"""
            await asyncio.sleep(3600)

    client = RtspClient("1.2.3.4", port=7000, timeout=0.2)
    writer = _BlockingWriter()
    client._writer = writer  # type: ignore[assignment]

    async def scenario() -> None:
        """往一个写不出去的连接里发一帧。"""
        await client.send_interleaved(0, b"payload")

    started = time.monotonic()
    with pytest.raises(TimeoutError):
        asyncio.run(scenario())
    elapsed = time.monotonic() - started
    assert elapsed < 2.0, f"写路径阻塞了 {elapsed:.2f} 秒，timeout 没生效"
    assert writer.transport.aborted is True
```

`castbridge/sender/timing/ntp.py`：

```python
"""NTP 授时应答。

电视在镜像会话中会主动来问本机时间，用它来安排每一帧的显示时刻。本机时钟就是
时间基准，所以必须正确应答，否则电视会按自己的时钟排帧，表现为画面延迟被随机放大。
"""

from __future__ import annotations

import math
import socket
import struct
import threading
import time

NTP_EPOCH_OFFSET = 2208988800
NTP_PACKET_SIZE = 48


def to_ntp_time(epoch_seconds: float) -> int:
    """Unix 秒转 64 位 NTP 时间戳（高 32 位秒 + 低 32 位小数秒）。

    小数秒不能省 —— 电视用 NTP 时间安排每一帧的显示时刻，只给整秒会把帧量化到
    1 秒的粒度，延迟直接失控（UxPlay 的 ntp 实现同样做 32.32 定点）。
    """
    seconds = math.floor(epoch_seconds)
    fraction = int((epoch_seconds - seconds) * (1 << 32))
    return ((seconds + NTP_EPOCH_OFFSET) << 32) | fraction


class NtpResponder:
    """在 7880-7889 端口上应答 NTP 请求。"""

    def __init__(
        self, host: str = "0.0.0.0", port: int = 7880, port_count: int = 10
    ) -> None:
        """记录监听地址与端口区间；真正的绑定发生在 start() 里。"""
        self.host = host
        self.port = port
        self.port_count = max(1, port_count)
        self.answered = 0
        self._sockets: list[socket.socket] = []
        self._threads: list[threading.Thread] = []
        self._running = False

    def build_response(self, request: bytes, now: float | None = None) -> bytes:
        """构造一条 NTP 服务器响应。"""
        if len(request) < NTP_PACKET_SIZE:
            raise ValueError(f"NTP 请求过短：{len(request)}")
        timestamp = to_ntp_time(time.time() if now is None else now)
        # 客户端把自己的发送时刻放在请求的第 40 字节起；按 RFC 5905，
        # 服务端必须把它原样抄进响应的**源时间戳**（第 24 字节起）。
        client_transmit = struct.unpack_from(">Q", request, 40)[0]
        response = bytearray(NTP_PACKET_SIZE)
        response[0] = 0x24  # LI=0, VN=4, Mode=4(server)
        response[1] = 0x01  # stratum 1
        response[2] = 0xEC  # poll
        # precision：2**-n 秒，n 是有符号的 8 位数。这里声明 -23（约 117 纳秒），
        # 与实际提供的 32.32 定点亚秒时间戳相符；声明 0x00 等于宣称只有 1 秒
        # 精度，和「整秒量化会让 <300ms 的目标失效」直接冲突。
        response[3] = 0xE9  # precision = -23
        struct.pack_into(">I", response, 4, 0)  # root delay
        struct.pack_into(">I", response, 8, 0)  # root dispersion
        struct.pack_into(">I", response, 12, 0xEC000000)  # reference id
        struct.pack_into(">Q", response, 16, 0)  # reference timestamp
        struct.pack_into(">Q", response, 24, client_transmit)  # 源时间戳
        struct.pack_into(">Q", response, 32, timestamp)  # 接收时间戳
        struct.pack_into(">Q", response, 40, timestamp)  # 发送时间戳
        self.answered += 1
        return bytes(response)

    def _serve(self, sock: socket.socket) -> None:
        """在一个 UDP 套接字上循环应答，直到 stop() 被调用。"""
        sock.settimeout(0.5)
        while self._running:
            try:
                data, address = sock.recvfrom(512)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                response = self.build_response(data)
            except ValueError:
                continue
            try:
                sock.sendto(response, address)
            except OSError:
                break

    def start(self) -> None:
        """在端口区间上启动应答线程；一个端口都绑不上时抛 RuntimeError。"""
        if self._running:
            return
        self._running = True
        for offset in range(self.port_count):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((self.host, self.port + offset))
            except OSError:
                sock.close()
                continue
            self._sockets.append(sock)
            thread = threading.Thread(
                target=self._serve, args=(sock,), daemon=True
            )
            thread.start()
            self._threads.append(thread)
        if not self._sockets:
            # 一个都没绑上却报告「启动成功」会让电视永远问不到时间
            self._running = False
            raise RuntimeError(f"NTP 端口 {self.port}-{self.port + self.port_count - 1} 都被占用了")

    def stop(self) -> None:
        """停止应答并释放端口。"""
        self._running = False
        for sock in self._sockets:
            try:
                sock.close()
            except OSError:
                pass
        self._sockets.clear()
        for thread in self._threads:
            thread.join(timeout=1.0)
        self._threads.clear()
```

`tests/unit/test_ntp.py`：

```python
import socket
import struct

import pytest

from castbridge.sender.timing.ntp import (
    NTP_EPOCH_OFFSET,
    NtpResponder,
    to_ntp_time,
)


def _request(transmit: int = 0) -> bytes:
    """构造一条 NTP 客户端请求（48 字节）。"""
    request = bytearray(b"\x1b" + b"\x00" * 47)
    request[40:48] = struct.pack(">Q", transmit)
    return bytes(request)


def _free_udp_port() -> int:
    """挑一个当前空闲的 UDP 端口。"""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def test_build_response_has_valid_header() -> None:
    """响应头要是 LI=0 / VN=4 / Mode=4(server)。"""
    responder = NtpResponder()
    response = responder.build_response(_request())
    assert len(response) == 48
    leap, version, mode = response[0] >> 6, (response[0] >> 3) & 0x07, response[0] & 0x07
    assert leap == 0
    assert version == 4
    assert mode == 4  # server
    assert response[1] == 1  # stratum 1


def test_build_response_echoes_transmit_timestamp() -> None:
    """客户端的发送时刻要原样抄进响应的源时间戳（第 24 字节起）。"""
    responder = NtpResponder()
    transmit = 0x12345678
    response = responder.build_response(_request(transmit))
    assert struct.unpack_from(">Q", response, 24)[0] == transmit


def test_build_response_fills_server_timestamps() -> None:
    """接收与发送时间戳都要落上本机时间。"""
    responder = NtpResponder()
    response = responder.build_response(_request(), now=1.0)
    expected = to_ntp_time(1.0)
    assert struct.unpack_from(">Q", response, 32)[0] == expected
    assert struct.unpack_from(">Q", response, 40)[0] == expected


def test_build_response_rejects_short_request() -> None:
    """过短的请求必须抛 ValueError。"""
    responder = NtpResponder()
    try:
        responder.build_response(b"\x00" * 10)
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_to_ntp_time_converts_epoch() -> None:
    """Unix 秒要正确转成 NTP 的 32.32 定点时间戳。"""
    assert to_ntp_time(0) == NTP_EPOCH_OFFSET << 32
    assert to_ntp_time(1) == (NTP_EPOCH_OFFSET + 1) << 32


def test_to_ntp_time_keeps_fractional_seconds() -> None:
    """小数秒必须保留 —— 只给整秒会把电视的帧调度量化到 1 秒粒度。"""
    assert to_ntp_time(0.5) == (NTP_EPOCH_OFFSET << 32) + (1 << 31)
    assert to_ntp_time(0.25) == (NTP_EPOCH_OFFSET << 32) + (1 << 30)


def test_build_response_declares_sub_second_precision() -> None:
    """精度字段必须声明亚秒精度 —— 声明 1 秒精度与实际给出的亚秒时间戳矛盾。

    precision 是 2**-n 秒，n 是有符号的 8 位数：-23 约合 117 纳秒。
    """
    responder = NtpResponder()
    response = responder.build_response(_request())
    assert struct.unpack_from("b", response, 3)[0] == -23


def test_build_response_carries_fractional_seconds() -> None:
    """响应里的服务端时间戳要真的带上小数秒。"""
    responder = NtpResponder()
    response = responder.build_response(_request(), now=1.5)
    value = struct.unpack_from(">Q", response, 40)[0]
    assert value == ((NTP_EPOCH_OFFSET + 1) << 32) + (1 << 31)


def test_responder_counts_answers() -> None:
    """每应答一次计数加一。"""
    responder = NtpResponder()
    responder.build_response(_request())
    assert responder.answered == 1


def test_responder_answers_over_udp() -> None:
    """启动后要在 UDP 上真的回一条 NTP 响应。"""
    port = _free_udp_port()
    responder = NtpResponder(host="127.0.0.1", port=port, port_count=1)
    responder.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
            client.settimeout(3.0)
            client.sendto(_request(0x11223344), ("127.0.0.1", port))
            data, _address = client.recvfrom(512)
    finally:
        responder.stop()
    assert len(data) == 48
    assert data[0] & 0x07 == 4  # Mode = 4 (server)
    assert struct.unpack_from(">Q", data, 24)[0] == 0x11223344


def test_responder_start_raises_when_ports_are_taken() -> None:
    """端口全被占用时 start() 必须抛 RuntimeError，不能静默吞掉绑定失败。

    少了这条用例，把 start() 里那段抛错的代码删掉，测试仍然会全绿。
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as blocker:
        blocker.bind(("127.0.0.1", 0))
        port = int(blocker.getsockname()[1])
        responder = NtpResponder(host="127.0.0.1", port=port, port_count=1)
        with pytest.raises(RuntimeError):
            responder.start()
        # 绑定失败后不能自称在运行，也不能虚报应答计数
        assert responder._running is False
        assert responder.answered == 0
```

`castbridge/sender/capture.py`：

```python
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
```

`tests/unit/test_capture.py`：

```python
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
```

`castbridge/core/cli.py`：

```python
"""命令行入口。

castbridge scan      列出局域网内的 AirPlay 接收端
castbridge doctor    自查 FFmpeg / 编码器 / 采集后端
castbridge send      向指定接收端投屏
"""

from __future__ import annotations

import argparse
import platform
import shutil
import sys

from castbridge.core.discovery import SERVICE_TYPE, AirPlayReceiver, discover
from castbridge.core.logging import get_logger, setup_logging
from castbridge.sender.encoder import probe_encoders

LOGGER = get_logger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """构造命令行解析器。"""
    parser = argparse.ArgumentParser(
        prog="castbridge", description="AirPlay 镜像投屏：PC 投到电视，苹果设备投到本机"
    )
    subparsers = parser.add_subparsers(dest="command")

    scan = subparsers.add_parser("scan", help="列出局域网内的 AirPlay 接收端")
    scan.add_argument("--timeout", type=float, default=3.0, help="扫描秒数")

    subparsers.add_parser("doctor", help="自查运行环境")

    send = subparsers.add_parser("send", help="向接收端投屏")
    send.add_argument("--device", required=True, help="接收端名称")
    send.add_argument("--timeout", type=float, default=3.0, help="扫描秒数")

    return parser


def _cmd_scan(timeout: float) -> int:
    """列出局域网内的 AirPlay 接收端。"""
    receivers = discover(timeout=timeout)
    if not receivers:
        print("未发现 AirPlay 接收端。检查是否在同一局域网、是否开启了访客网络隔离。")
        return 0
    print(f"发现 {len(receivers)} 台接收端：")
    for item in receivers:
        mirror = "支持镜像" if item.supports_mirroring else "不支持镜像"
        fairplay = "需 FairPlay" if item.needs_fairplay else "免 FairPlay"
        print(
            f"  - {item.name}  {item.address}:{item.port}  "
            f"[{mirror}][{fairplay}]  model={item.model or '未知'}"
        )
    return 0


def _cmd_doctor() -> int:
    """自查运行环境：FFmpeg、编码器、采集后端、Python 版本。"""
    print(f"Python: {platform.python_version()} ({sys.executable})")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        print(f"FFmpeg: {ffmpeg}")
    else:
        print("FFmpeg: 未找到 —— 请安装并加入 PATH")
    encoders = probe_encoders()
    if encoders:
        print(f"可用编码器: {', '.join(encoders)}")
    else:
        print("可用编码器: 无 —— 投屏将不可用")
    try:
        from castbridge.sender.capture import select_backend

        backend = select_backend()
        print(f"采集后端: {backend.name}")
        backend.stop()
    except Exception as exc:  # noqa: BLE001 - doctor 只报告不失败
        print(f"采集后端: 不可用（{exc}）")
    return 0


# mDNS 实例名的服务后缀。实例名本身**允许含点号**（RFC 6763 §4.1），
# 所以要按这个已知后缀剥离，不能按第一个点切。后缀由 discovery 的
# SERVICE_TYPE 派生 —— 两处各写一份字面量，改一处漏一处就会让设备名匹配
# 静默失配。
SERVICE_SUFFIX = "." + SERVICE_TYPE


def _matches_device(item: AirPlayReceiver, device: str) -> bool:
    """按裸名或完整 mDNS 实例名匹配设备。

    AirPlayReceiver.name 存的是完整实例名（例如「客厅电视._airplay._tcp.local.」），
    而用户只会敲裸名，两种都要认。

    实例名里可以带点号（RFC 6763 §4.1 允许，现实设备名如「Apple TV.2」
    「Living.Room TV」都属此类），所以裸名要按已知的服务后缀剥离，
    按第一个点切会把「Apple TV.2」截成「Apple TV」，导致 scan 能列出、
    send 却说找不到。
    """
    wanted = device.strip().lower()
    name = item.name.lower()
    label = name[: -len(SERVICE_SUFFIX)] if name.endswith(SERVICE_SUFFIX) else name
    return wanted in (name, label)


def _cmd_send(device: str, timeout: float) -> int:
    """向指定接收端投屏；无法真正推屏时返回非零并说清原因。"""
    receivers = discover(timeout=timeout)
    matches = [item for item in receivers if _matches_device(item, device)]
    if not matches:
        print(f"未找到名为 {device!r} 的接收端。可用设备：")
        for item in receivers:
            print(f"  - {item.name}")
        return 2
    receiver = matches[0]
    if not receiver.supports_mirroring:
        print(
            f"{receiver.name} 不支持视频镜像"
            f"（features={receiver.features:#x}），无法投屏。"
        )
        return 3
    if receiver.needs_fairplay:
        print(f"{receiver.name} 需要 Apple FairPlay 握手，本版本尚未实现。")
        return 3
    print(
        f"已找到 {receiver.name}（{receiver.address}）。"
        "但本阶段尚未实现 HAP 配对握手，无法生成接收端认可的加密流；"
        "配对将在 M2 接入。"
    )
    return 3


def main(argv: list[str] | None = None) -> int:
    """命令行主入口，返回进程退出码。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging("INFO")

    if args.command == "scan":
        return _cmd_scan(args.timeout)
    if args.command == "doctor":
        return _cmd_doctor()
    if args.command == "send":
        return _cmd_send(args.device, args.timeout)
    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
```

`tests/unit/test_cli.py`：

```python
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
```

`castbridge/core/discovery.py`：

```python
"""通过 mDNS 发现局域网内的 AirPlay 接收端。"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass
from typing import Mapping

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

SERVICE_TYPE = "_airplay._tcp.local."

FEATURE_VIDEO_MIRROR = 0x00000001
FEATURE_NEEDS_FAIRPLAY = 0x00004000


@dataclass(frozen=True)
class AirPlayReceiver:
    """一台 AirPlay 接收端（Apple TV / 第三方 AirPlay 2 电视）。"""

    name: str
    address: str
    port: int
    device_id: str = ""
    model: str = ""
    features: int = 0
    src_vers: str = ""
    vv: str = ""
    pk: str = ""

    @property
    def supports_mirroring(self) -> bool:
        """是否支持视频镜像（features 的 bit 0）。"""
        return bool(self.features & FEATURE_VIDEO_MIRROR)

    @property
    def needs_fairplay(self) -> bool:
        """是否需要 Apple FairPlay 握手（features 的 bit 14）。"""
        return bool(self.features & FEATURE_NEEDS_FAIRPLAY)


def _parse_features(raw: str) -> int:
    """解析 features 位掩码。

    真实设备发的是 ``0x`` 前缀的十六进制（``0x5A7FFFF7``）或十进制，两种都能
    正确解析。注意**裸十六进制按十进制解读**：``int(raw, 0)`` 只在没有前缀时
    才当十进制，所以 ``"4001"`` 解析成 4001 而不是 0x4001 —— 不要依赖裸
    十六进制这种写法。
    """
    raw = (raw or "").strip()
    if not raw:
        return 0
    try:
        return int(raw, 0)
    except ValueError:
        pass
    try:
        return int(raw, 16)
    except ValueError:
        LOGGER.warning("无法解析 features=%r，按 0 处理", raw)
        return 0


def parse_txt_record(
    name: str, address: str, port: int, txt: Mapping[str, str]
) -> AirPlayReceiver:
    """把 mDNS 的 TXT 记录解析成 AirPlayReceiver。"""
    txt = {str(k): str(v) for k, v in (txt or {}).items()}
    return AirPlayReceiver(
        name=name,
        address=address,
        port=port,
        device_id=txt.get("deviceid", ""),
        model=txt.get("model", ""),
        features=_parse_features(txt.get("features", "")),
        src_vers=txt.get("srcvers", ""),
        vv=txt.get("vv", ""),
        pk=txt.get("pk", ""),
    )


def _decode(value: bytes | None) -> str:
    """把 TXT 属性的字节值解码成文本；没有值的布尔属性返回空串。"""
    if value is None:
        return ""
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("utf-8", "replace")


def discover(timeout: float = 3.0) -> list[AirPlayReceiver]:
    """浏览 _airplay._tcp.local.，返回超时前发现的接收端列表。"""
    from zeroconf import ServiceBrowser, Zeroconf

    found: dict[str, AirPlayReceiver] = {}

    class _Listener:
        """zeroconf 的 ServiceListener 实现。"""

        def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """收到新服务时读取并解析它的 TXT 记录。"""
            try:
                info = zc.get_service_info(type_, name, timeout=int(timeout * 1000))
                if info is None:
                    return
                addresses = (
                    info.parsed_addresses()
                    if hasattr(info, "parsed_addresses")
                    else []
                )
                if not addresses:
                    raw = info.addresses or []
                    addresses = [socket.inet_ntoa(addr) for addr in raw]
                if not addresses:
                    return
                txt = {
                    _decode(key): _decode(value)
                    for key, value in (info.properties or {}).items()
                }
                receiver = parse_txt_record(
                    name, addresses[0], info.port or 7000, txt
                )
            except Exception:  # noqa: BLE001 - 单个服务失败不应中断扫描
                LOGGER.exception("读取服务信息失败: %s", name)
                return
            found[name] = receiver

        def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """服务信息更新时重新解析。"""
            self.add_service(zc, type_, name)

        def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            """服务下线时从结果里移除。"""
            found.pop(name, None)

    zeroconf = Zeroconf()
    try:
        browser = ServiceBrowser(zeroconf, SERVICE_TYPE, listener=_Listener())
        time.sleep(timeout)
        browser.cancel()
    finally:
        zeroconf.close()

    return sorted(found.values(), key=lambda item: item.name)
```

`castbridge/core/__init__.py`：

```python
"""核心层：配置、日志、mDNS 发现与命令行入口。"""
```

`castbridge/sender/__init__.py`：

```python
"""发送端：采集、编码、协议链路与镜像会话。"""
```

`castbridge/sender/protocol/__init__.py`：

```python
"""协议层：FLV、H.264、HAP、RTSP 与密封。"""
```

`castbridge/sender/timing/__init__.py`：

```python
"""时间同步层：NTP 授时应答。"""
```

`tests/conftest.py`：

```python
"""CastBridge 测试套件共用的 pytest 固件。"""
```


- [ ] **Step 1: 写失败测试**

先按上面的清单补测试（每个编号至少一条），再改实现：

- `tests/unit/test_rtsp.py`：对端停止读时写路径按 `timeout` 报错
- `tests/unit/test_ntp.py`：precision 字段声明的是亚秒精度（`-23`）
- `tests/unit/test_capture.py`：重复 `start()` 被拒、没有帧时 `start()` 报错、
  退出码不是 `None`、降级链报错带原因

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_rtsp.py tests/unit/test_ntp.py tests/unit/test_capture.py -q`
Expected: FAIL（此时实现还没改）

- [ ] **Step 2: 改实现**

按上面每个编号的「改法」改对应文件。**文件内容以本节给出的代码块为准，逐字节照抄**，
不要自己重新组织代码。

- [ ] **Step 3: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest -q`
Expected: 全部 PASS（≥ 166 passed）

- [ ] **Step 4: 提交**

```bash
git add castbridge/sender/protocol/rtsp.py castbridge/sender/timing/ntp.py castbridge/sender/capture.py castbridge/core/cli.py castbridge/core/discovery.py castbridge/core/__init__.py castbridge/sender/__init__.py castbridge/sender/protocol/__init__.py castbridge/sender/timing/__init__.py tests/unit/test_rtsp.py tests/unit/test_ntp.py tests/unit/test_capture.py tests/unit/test_cli.py tests/conftest.py
git commit -m "fix(sender): 给写路径加超时、修 NTP 精度并加固采集诊断"
```

---

### Task 18: 复审发现的两个测试缺口补强

**来源**：两轮修复的**定向复审**（结论 PASS，0 Critical / 0 Important / 3 Minor）。
复审者除规定的 9 条变异体外**自加了 3 条**，其中 2 条暴露了本轮修复自己的验收缺口：
实现是对的，但**锁不住**。这两条直接削弱「修好了」的证据，不能带着它们发布。

| 编号 | 位置 | 问题 | 改法 |
|---|---|---|---|
| F-1 | `tests/unit/test_seal.py` | M-6 的断言**自指**：`raw[-16:] == SealedFrame.from_bytes(raw).tag` —— 而 `from_bytes` 自己就是「从尾部切 16 字节当 tag」，两边恒等、**证明力为零**。实测把线格式改成 `counter‖tag‖ciphertext` 后 `test_seal.py` 依然 10 passed 一条不红 | 改成**直接比对 AEAD 出来的 tag**（`raw[-16:] == sealer.seal(b"abc", 9).tag`），再补一条往返断言（`sealer.open(SealedFrame.from_bytes(raw)) == b"abc"`） |
| F-2 | `tests/unit/test_capture.py` | M-1 给 WGC / DXGI / GDI 三个后端都加了重复启动守卫，但**只有 GDI 那条有回归测试**。实测单独去掉 WGC 或 DXGI 的守卫，`test_capture.py` 17 passed 一条不红 | 给 WGC 与 DXGI 各补一条重复 `start()` 被拒的用例 |

**本轮要动的文件**（内容以本节为准；同样的内容也已回填到各自原任务段）：


`tests/unit/test_seal.py`：

```python
import pytest
from cryptography.exceptions import InvalidTag

from castbridge.sender.protocol.seal import (
    SealedFrame,
    Sealer,
    derive_session_key,
)


def test_derive_session_key_is_deterministic() -> None:
    """同样的输入必须派生出同样的 32 字节密钥。"""
    key_a = derive_session_key(b"secret", b"salt", b"info")
    key_b = derive_session_key(b"secret", b"salt", b"info")
    assert key_a == key_b
    assert len(key_a) == 32


def test_derive_session_key_depends_on_all_inputs() -> None:
    """共享密钥、salt、info 任一变化都必须派生出不同的密钥。"""
    base = derive_session_key(b"secret", b"salt", b"info")
    assert derive_session_key(b"other", b"salt", b"info") != base
    assert derive_session_key(b"secret", b"other", b"info") != base
    assert derive_session_key(b"secret", b"salt", b"other") != base


def test_seal_open_roundtrip() -> None:
    """密封后应能原样解封。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello airplay", 1)
    assert sealer.open(sealed) == b"hello airplay"


def test_sealed_frame_carries_counter() -> None:
    """密封帧要带着计数器，且能原样序列化往返。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"data", 7)
    assert sealed.counter == 7
    assert SealedFrame.from_bytes(sealed.to_bytes()).counter == 7


def test_open_rejects_tampered_ciphertext() -> None:
    """密文被篡改必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    broken = SealedFrame(sealed.counter, b"X" + sealed.ciphertext[1:], sealed.tag)
    try:
        sealer.open(broken)
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_open_rejects_wrong_counter() -> None:
    """计数器不对必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    try:
        sealer.open(SealedFrame(2, sealed.ciphertext, sealed.tag))
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_seal_raw_is_prefixed_with_counter() -> None:
    """连续字节形式必须是 counter 开头。"""
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert int.from_bytes(raw[:8], "big") == 9
    assert len(raw) > 8


def test_seal_raw_puts_the_tag_in_the_last_16_bytes() -> None:
    """Poly1305 tag 必须落在最后 16 字节 —— 接收端就是从尾部切它的。

    断言必须**直接比对 AEAD 出来的 tag**，不能拿 ``SealedFrame.from_bytes(raw).tag``
    来比：from_bytes 自己就是从尾部切 16 字节当 tag 的，两边恒等、证明力为零 ——
    把线格式改成 ``counter‖tag‖ciphertext`` 它照样绿。
    """
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert len(raw) == 8 + len(b"abc") + 16
    assert raw[-16:] == sealer.seal(b"abc", 9).tag
    # 往返：尾部那 16 字节必须真的能当 tag 用
    assert sealer.open(SealedFrame.from_bytes(raw)) == b"abc"


def test_seal_rejects_a_counter_out_of_range() -> None:
    """计数器越界必须抛 ValueError，而不是 struct 抛的英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(ValueError):
        sealer.seal(b"data", -1)
    with pytest.raises(ValueError):
        sealer.seal(b"data", 1 << 64)


def test_seal_rejects_a_non_integer_counter() -> None:
    """计数器不是整数时必须抛 TypeError，不能让 struct 抛英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(TypeError):
        sealer.seal(b"data", "1")
```

`tests/unit/test_capture.py`：

```python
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
```


- [ ] **Step 1: 写测试**

只改两个测试文件：`tests/unit/test_seal.py`（改 F-1 的断言）与
`tests/unit/test_capture.py`（加 F-2 的两条用例）。

- [ ] **Step 2: 运行测试确认通过**

Run: `.\.venv\Scripts\python.exe -m pytest tests/unit/test_seal.py tests/unit/test_capture.py -q`
Expected: PASS（29 passed）

再跑全量：Run: `.\.venv\Scripts\python.exe -m pytest -q` → Expected: 全部 PASS（166 passed）

- [ ] **Step 3: 提交**

```bash
git add tests/unit/test_seal.py tests/unit/test_capture.py
git commit -m "test(sender): 让密封线格式与采集守卫的用例真能挡住回归"
```

---

> **复审的第三条（F-3，记账不修）**：`core/discovery.py` 里 `_parse_features` 的
> docstring 说「`int(raw, 0)` 只在没有前缀时才当十进制」，实测 `int("010", 0)` 会抛
> ValueError 并落到 `int(raw, 16)` 兜底（读成 16，即按十六进制）。M-7 点名的
> `"4001"` → 4001 是对的，docstring 也已经明说「不要依赖裸十六进制」，只是这句
> 概括对带前导 0 的写法不成立。按 Minor 只记账的全局口径，**本轮不改**。
