from castbridge.sender.encoder import (
    ENCODER_CANDIDATES,
    EncodeParams,
    build_capture_command,
    build_encode_command,
    parse_encoder_list,
    probe_encoders,
)


def test_encoder_candidates_order_is_fixed() -> None:
    """候选编码器的顺序是固定的。"""
    assert ENCODER_CANDIDATES == ("h264_qsv", "h264_nvenc", "h264_mf", "libx264")


def test_build_encode_command_uses_zero_latency_flags() -> None:
    """编码命令行要有低延迟参数、正确分辨率与码率，并输出 FLV 到管道。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_qsv"
    )
    command = build_encode_command(params)
    joined = " ".join(command)
    assert "-tune" in command and "zerolatency" in command
    assert "-bf" in command and "0" in command
    assert command[-3:] == ["-f", "flv", "pipe:1"]
    assert "h264_qsv" in joined
    assert "1920x1080" in joined
    assert "15000k" in joined


def test_build_encode_command_libx264_uses_preset() -> None:
    """libx264 要用 ultrafast + zerolatency。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="libx264"
    )
    command = build_encode_command(params)
    assert "ultrafast" in command
    assert "zerolatency" in command


def test_build_encode_command_nvenc_avoids_zerolatency() -> None:
    """h264_nvenc 不认 zerolatency（FFmpeg 会直接报错退出），要用 p1 + ll。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="h264_nvenc"
    )
    command = build_encode_command(params)
    assert "zerolatency" not in command
    assert "p1" in command
    assert "ll" in command


def test_build_encode_command_rejects_unknown_encoder() -> None:
    """未知编码器必须抛 ValueError，不能直接丢给 FFmpeg。"""
    params = EncodeParams(
        width=1280, height=720, fps=30, bitrate_kbps=6000, encoder="h264_bogus"
    )
    try:
        build_encode_command(params)
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_parse_encoder_list_matches_ffmpeg_output() -> None:
    """要按 FFmpeg 的真实输出格式来匹配编码器名。"""
    text = (
        " Encoders:\n"
        " V....D h264_nvenc           NVIDIA NVENC H.264 encoder (codec h264)\n"
        " V..... h264_qsv             H.264 / AVC / MPEG-4 AVC (codec h264)\n"
        " V..... libx264              libx264 H.264 / AVC / MPEG-4 AVC (codec h264)\n"
    )
    assert parse_encoder_list(text) == ["h264_qsv", "h264_nvenc", "libx264"]


def test_probe_encoders_returns_ordered_subset() -> None:
    """探测结果只能是候选的子集，且保持候选顺序。"""
    available = probe_encoders()
    assert set(available) <= set(ENCODER_CANDIDATES)
    order = [ENCODER_CANDIDATES.index(name) for name in available]
    assert order == sorted(order)


def test_build_capture_command_gdi_uses_gdigrab() -> None:
    """GDI 采集要用 gdigrab 抓桌面。"""
    params = EncodeParams(
        width=1920, height=1080, fps=60, bitrate_kbps=15000, encoder="h264_mf"
    )
    command = build_capture_command(params, "gdi")
    joined = " ".join(command)
    assert "gdigrab" in joined
    assert "desktop" in joined
