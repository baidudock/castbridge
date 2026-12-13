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
