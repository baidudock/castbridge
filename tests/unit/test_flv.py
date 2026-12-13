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
