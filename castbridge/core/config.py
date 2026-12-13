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
