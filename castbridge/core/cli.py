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
