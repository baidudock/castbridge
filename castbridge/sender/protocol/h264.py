"""H.264 的 avcC 记录构造与 SPS 解析。"""

from __future__ import annotations

import struct
from dataclasses import dataclass

_EXTENDED_PROFILES = (
    100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135,
)

# H.264 表 6-1：各色度格式的 SubWidthC / SubHeightC。
# 4:2:0 是 (2, 2)，4:2:2 是 (2, 1)，4:4:4 是 (1, 1) —— 不能一律当成 4:2:0。
_SUB_WIDTH_HEIGHT = {
    1: (2, 2),  # 4:2:0
    2: (2, 1),  # 4:2:2
    3: (1, 1),  # 4:4:4
}


@dataclass(frozen=True)
class AvcConfig:
    """一段 H.264 配置（avcC）。"""

    data: bytes
    width: int
    height: int
    profile: int
    level: int
    sps: bytes
    pps: bytes


class _BitReader:
    """按位读取 RBSP。"""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._pos = 0

    def read(self, count: int) -> int:
        value = 0
        for _ in range(count):
            byte_index = self._pos >> 3
            if byte_index >= len(self._data):
                raise ValueError("SPS 数据不足")
            bit = (self._data[byte_index] >> (7 - (self._pos & 7))) & 1
            value = (value << 1) | bit
            self._pos += 1
        return value

    def bit(self) -> int:
        return self.read(1)

    def ue(self) -> int:
        """无符号指数哥伦布。"""
        zeros = 0
        while self.bit() == 0:
            zeros += 1
            if zeros > 32:
                raise ValueError("ue(v) 过长")
        if zeros == 0:
            return 0
        return (1 << zeros) - 1 + self.read(zeros)

    def se(self) -> int:
        """有符号指数哥伦布。"""
        k = self.ue()
        return -(k // 2) if k % 2 == 0 else (k + 1) // 2


def _rbsp_trailing(data: bytes) -> bytes:
    """去掉 NAL 头 1 字节，并去掉 emulation prevention 的 0x03。"""
    payload = data[1:] if data else b""
    out = bytearray()
    zeros = 0
    for byte in payload:
        if zeros >= 2 and byte == 0x03:
            zeros = 0
            continue
        out.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return bytes(out)


def _parse_sps(sps: bytes) -> tuple[int, int, int, int]:
    """返回 (profile_idc, level_idc, width, height)。"""
    reader = _BitReader(_rbsp_trailing(sps))
    profile_idc = reader.read(8)
    reader.read(8)  # constraint flags + reserved
    level_idc = reader.read(8)
    reader.ue()  # seq_parameter_set_id

    chroma_format_idc = 1
    separate_colour_plane_flag = 0
    if profile_idc in _EXTENDED_PROFILES:
        chroma_format_idc = reader.ue()
        if chroma_format_idc == 3:
            separate_colour_plane_flag = reader.bit()
        reader.ue()  # bit_depth_luma_minus8
        reader.ue()  # bit_depth_chroma_minus8
        reader.bit()  # qpprime_y_zero_transform_bypass_flag
        if reader.bit():  # seq_scaling_matrix_present_flag
            count = 8 if chroma_format_idc != 3 else 12
            for position in range(count):
                if reader.bit():
                    size = 16 if position < 6 else 64
                    last = 8
                    next_scale = 8
                    for _ in range(size):
                        if next_scale != 0:
                            next_scale = (last + reader.se() + 256) % 256
                        last = next_scale if next_scale != 0 else last

    reader.ue()  # log2_max_frame_num_minus4
    poc_type = reader.ue()
    if poc_type == 0:
        reader.ue()  # log2_max_pic_order_cnt_lsb_minus4
    elif poc_type == 1:
        reader.bit()
        reader.se()
        reader.se()
        for _ in range(reader.ue()):
            reader.se()
    reader.ue()  # max_num_ref_frames
    reader.bit()  # gaps_in_frame_num_value_allowed_flag
    width_mbs_minus1 = reader.ue()
    height_map_units_minus1 = reader.ue()
    frame_mbs_only = reader.bit()
    if not frame_mbs_only:
        reader.bit()  # mb_adaptive_frame_field_flag
    reader.bit()  # direct_8x8_inference_flag
    crop_left = crop_right = crop_top = crop_bottom = 0
    if reader.bit():  # frame_cropping_flag
        crop_left = reader.ue()
        crop_right = reader.ue()
        crop_top = reader.ue()
        crop_bottom = reader.ue()

    width = (width_mbs_minus1 + 1) * 16
    height = (2 - frame_mbs_only) * (height_map_units_minus1 + 1) * 16

    # 按 H.264 规范 7.4.2.1.1 扣除裁剪区域：高度不是 16 的整数倍时
    # （例如 1080p 实际是 1088 行裁掉 8 行），不扣就会多报 8 行。
    chroma_array_type = 0 if separate_colour_plane_flag else chroma_format_idc
    if chroma_array_type == 0:
        crop_unit_x = 1
        crop_unit_y = 2 - frame_mbs_only
    else:
        sub_width, sub_height = _SUB_WIDTH_HEIGHT[chroma_array_type]
        crop_unit_x = sub_width
        crop_unit_y = sub_height * (2 - frame_mbs_only)
    width -= crop_unit_x * (crop_left + crop_right)
    height -= crop_unit_y * (crop_top + crop_bottom)
    return profile_idc, level_idc, width, height


def build_avcc(sps: bytes, pps: bytes) -> bytes:
    """用 SPS/PPS 构造 avcC 记录。"""
    if not sps or not pps:
        raise ValueError("SPS 与 PPS 都不能为空")
    return (
        b"\x01"
        + sps[1:4]
        + b"\xff"
        + b"\xe1"
        + len(sps).to_bytes(2, "big")
        + sps
        + b"\x01"
        + len(pps).to_bytes(2, "big")
        + pps
    )


def parse_avcc(data: bytes) -> AvcConfig:
    """解析 avcC 记录，取出 SPS/PPS 与分辨率。"""
    if not data or len(data) < 7:
        raise ValueError("avcC 记录过短")
    if data[0] != 1:
        raise ValueError(f"avcC 版本不是 1：{data[0]}")
    num_sps = data[5] & 0x1F
    offset = 6
    sps_list: list[bytes] = []
    for _ in range(num_sps):
        if offset + 2 > len(data):
            raise ValueError("avcC 中 SPS 长度越界")
        length = int.from_bytes(data[offset : offset + 2], "big")
        offset += 2
        if offset + length > len(data):
            raise ValueError("avcC 中 SPS 数据越界")
        sps_list.append(data[offset : offset + length])
        offset += length
    if not sps_list:
        raise ValueError("avcC 中没有 SPS")
    if offset >= len(data):
        raise ValueError("avcC 缺少 PPS 数量")
    num_pps = data[offset]
    offset += 1
    pps_list: list[bytes] = []
    for _ in range(num_pps):
        if offset + 2 > len(data):
            raise ValueError("avcC 中 PPS 长度越界")
        length = int.from_bytes(data[offset : offset + 2], "big")
        offset += 2
        if offset + length > len(data):
            raise ValueError("avcC 中 PPS 数据越界")
        pps_list.append(data[offset : offset + length])
        offset += length
    if not pps_list:
        raise ValueError("avcC 中没有 PPS")

    profile_idc, level_idc, width, height = _parse_sps(sps_list[0])
    return AvcConfig(
        data=bytes(data),
        width=width,
        height=height,
        profile=profile_idc,
        level=level_idc,
        sps=sps_list[0],
        pps=pps_list[0],
    )


def iter_nal_units(payload: bytes) -> list[bytes]:
    """把 FLV 帧负载（4 字节长度前缀的 NAL 序列）拆成 NAL 列表。"""
    units: list[bytes] = []
    offset = 0
    while offset + 4 <= len(payload):
        length = struct.unpack_from(">I", payload, offset)[0]
        offset += 4
        if offset + length > len(payload):
            break
        units.append(payload[offset : offset + length])
        offset += length
    return units
