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
