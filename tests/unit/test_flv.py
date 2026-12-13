from castbridge.sender.protocol.flv import (
    FlvError,
    FlvReader,
    VideoTag,
    write_header,
    write_video_tag,
)


def test_reader_returns_config_then_frame() -> None:
    """应依次解出 config 与 frame 两个视频 tag。"""
    stream = write_header()
    stream += write_video_tag("config", 0, b"\x01\x64\x00\x1f", keyframe=True)
    stream += write_video_tag("frame", 33, b"\x00\x00\x00\x02\x65", keyframe=True)
    reader = FlvReader()
    tags = reader.feed(stream)
    assert [tag.kind for tag in tags] == ["config", "frame"]
    assert tags[0].data == b"\x01\x64\x00\x1f"
    assert tags[1].keyframe is True
    assert reader.tags == 2


def test_reader_handles_partial_chunks() -> None:
    """逐字节喂入也应解出完整的 tag。"""
    stream = write_header() + write_video_tag("frame", 40, b"\xaa\xbb", keyframe=True)
    reader = FlvReader()
    collected = []
    for index in range(len(stream)):
        collected.extend(reader.feed(stream[index : index + 1]))
    assert len(collected) == 1
    assert collected[0].data == b"\xaa\xbb"
    assert collected[0].dts_ms == 40


def test_non_frame_tag_is_ignored() -> None:
    """只有文件头时不应产出任何 tag。"""
    reader = FlvReader()
    assert reader.feed(write_header()) == []


def test_reader_rejects_non_flv_stream() -> None:
    """不是 FLV 开头的流必须抛 FlvError。"""
    reader = FlvReader()
    try:
        reader.feed(b"NOTFLV\x00\x00\x00\x09")
    except FlvError:
        return
    raise AssertionError("应当抛出 FlvError")


def test_video_tag_dataclass_defaults() -> None:
    """VideoTag 的字段应按位置顺序保存。"""
    tag = VideoTag("frame", 1, 2, False, b"x")
    assert tag.pts_ms == 2
    assert tag.keyframe is False


def test_reader_keeps_timestamps_unsigned() -> None:
    """FLV 的时间戳是无符号的：超过 2**31 毫秒（约 24.85 天）不能变成负数。

    负时间戳会一路带到发送热路径，把视频包的无符号 64 位时间戳字段炸掉。
    """
    stream = (
        write_header()
        + write_video_tag("frame", 0x80000000, b"\xaa\xbb", keyframe=True)
    )
    reader = FlvReader()
    tags = reader.feed(stream)
    assert len(tags) == 1
    assert tags[0].dts_ms == 0x80000000
    assert tags[0].pts_ms == 0x80000000


def test_reader_clamps_a_negative_composition_offset() -> None:
    """合成时间偏移把 pts 推成负数时要夹到 0，不能把负数带到下游。"""
    stream = (
        write_header()
        + write_video_tag(
            "frame", 0, b"\x00\x00\x00\x02\x65", keyframe=True, cts_ms=-100
        )
    )
    reader = FlvReader()
    tags = reader.feed(stream)
    assert len(tags) == 1
    assert tags[0].pts_ms == 0


def test_end_tag_uses_the_keyframe_frame_type() -> None:
    """序列结束包的帧类型字节必须是 0x17（FFmpeg 实测就是这么写的）。

    tag 布局：11 字节 tag 头 + 1 字节帧类型/codec + 1 字节 AVCVideoPacketType。
    """
    tag = write_video_tag("end", 0, b"")
    assert tag[11] == 0x17
    assert tag[12] == 2
