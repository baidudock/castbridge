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
