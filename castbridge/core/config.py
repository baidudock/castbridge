"""用户设置与配对凭据的持久化。"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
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
        known = {f for f in Settings.__dataclass_fields__}
        return Settings(**{k: v for k, v in data.items() if k in known})

    def save(self, settings: Settings) -> None:
        """将用户设置写入 settings.json。"""
        self.root.mkdir(parents=True, exist_ok=True)
        self.settings_path.write_text(
            json.dumps(asdict(settings), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def load_pairings(self) -> dict[str, Pairing]:
        """读取全部配对凭据；文件缺失或损坏时返回空字典。"""
        if not self.pairings_path.exists():
            return {}
        try:
            data = json.loads(self.pairings_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        out: dict[str, Pairing] = {}
        for device_id, item in data.items():
            out[device_id] = Pairing(
                device_id=device_id,
                name=item.get("name", device_id),
                address=item.get("address", ""),
                credentials=item.get("credentials", {}),
            )
        return out

    def save_pairing(self, pairing: Pairing) -> None:
        """写入或更新一条配对凭据。"""
        pairings = self.load_pairings()
        pairings[pairing.device_id] = pairing
        self.root.mkdir(parents=True, exist_ok=True)
        self.pairings_path.write_text(
            json.dumps(
                {k: asdict(v) for k, v in pairings.items()},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def remove_pairing(self, device_id: str) -> None:
        """删除指定设备的配对凭据；该设备不存在时不做任何事。"""
        pairings = self.load_pairings()
        if device_id in pairings:
            del pairings[device_id]
            self.root.mkdir(parents=True, exist_ok=True)
            self.pairings_path.write_text(
                json.dumps(
                    {k: asdict(v) for k, v in pairings.items()},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
