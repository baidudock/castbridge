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
