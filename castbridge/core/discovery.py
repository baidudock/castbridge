"""通过 mDNS 发现局域网内的 AirPlay 接收端。"""

from __future__ import annotations

import socket
import time
from dataclasses import dataclass
from typing import Mapping

from castbridge.core.logging import get_logger

LOGGER = get_logger(__name__)

SERVICE_TYPE = "_airplay._tcp"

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
        """是否支持视频镜像（features 的 bit 0 置位）。"""
        return bool(self.features & FEATURE_VIDEO_MIRROR)

    @property
    def needs_fairplay(self) -> bool:
        """是否需要 Apple FairPlay 握手（features 的 bit 14 置位）。"""
        return bool(self.features & FEATURE_NEEDS_FAIRPLAY)


def _parse_features(raw: str) -> int:
    raw = (raw or "").strip()
    if not raw:
        return 0
    try:
        return int(raw, 0)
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


def _decode(value: bytes) -> str:
    try:
        return value.decode("utf-8")
    except UnicodeDecodeError:
        return value.decode("utf-8", "replace")


def discover(timeout: float = 3.0) -> list[AirPlayReceiver]:
    """浏览 _airplay._tcp，返回超时前发现的接收端列表。"""
    from zeroconf import ServiceBrowser, Zeroconf

    found: dict[str, AirPlayReceiver] = {}

    class _Listener:
        def add_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            try:
                info = zc.get_service_info(type_, name, timeout=int(timeout * 1000))
            except Exception:  # noqa: BLE001 - 单个服务失败不应中断扫描
                LOGGER.exception("读取服务信息失败: %s", name)
                return
            if info is None:
                return
            addresses = info.parsed_addresses() if hasattr(info, "parsed_addresses") else []
            if not addresses:
                raw = info.addresses or []
                addresses = [socket.inet_ntoa(addr) for addr in raw]
            if not addresses:
                return
            txt = {
                _decode(key): _decode(value)
                for key, value in (info.properties or {}).items()
            }
            receiver = parse_txt_record(name, addresses[0], info.port or 7000, txt)
            found[name] = receiver

        def update_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            self.add_service(zc, type_, name)

        def remove_service(self, zc: Zeroconf, type_: str, name: str) -> None:
            found.pop(name, None)

    zeroconf = Zeroconf()
    try:
        browser = ServiceBrowser(zeroconf, SERVICE_TYPE, listeners=[_Listener()])
        time.sleep(timeout)
        browser.cancel()
    finally:
        zeroconf.close()

    return sorted(found.values(), key=lambda item: item.name)
