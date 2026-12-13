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
