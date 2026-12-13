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
