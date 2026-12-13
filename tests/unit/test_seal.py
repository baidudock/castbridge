import pytest
from cryptography.exceptions import InvalidTag

from castbridge.sender.protocol.seal import (
    SealedFrame,
    Sealer,
    derive_session_key,
)


def test_derive_session_key_is_deterministic() -> None:
    """同样的输入必须派生出同样的 32 字节密钥。"""
    key_a = derive_session_key(b"secret", b"salt", b"info")
    key_b = derive_session_key(b"secret", b"salt", b"info")
    assert key_a == key_b
    assert len(key_a) == 32


def test_derive_session_key_depends_on_all_inputs() -> None:
    """共享密钥、salt、info 任一变化都必须派生出不同的密钥。"""
    base = derive_session_key(b"secret", b"salt", b"info")
    assert derive_session_key(b"other", b"salt", b"info") != base
    assert derive_session_key(b"secret", b"other", b"info") != base
    assert derive_session_key(b"secret", b"salt", b"other") != base


def test_seal_open_roundtrip() -> None:
    """密封后应能原样解封。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello airplay", 1)
    assert sealer.open(sealed) == b"hello airplay"


def test_sealed_frame_carries_counter() -> None:
    """密封帧要带着计数器，且能原样序列化往返。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"data", 7)
    assert sealed.counter == 7
    assert SealedFrame.from_bytes(sealed.to_bytes()).counter == 7


def test_open_rejects_tampered_ciphertext() -> None:
    """密文被篡改必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    broken = SealedFrame(sealed.counter, b"X" + sealed.ciphertext[1:], sealed.tag)
    try:
        sealer.open(broken)
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_open_rejects_wrong_counter() -> None:
    """计数器不对必须抛 InvalidTag。"""
    sealer = Sealer(b"k" * 32)
    sealed = sealer.seal(b"hello", 1)
    try:
        sealer.open(SealedFrame(2, sealed.ciphertext, sealed.tag))
    except InvalidTag:
        return
    raise AssertionError("应当抛出 InvalidTag")


def test_seal_raw_is_prefixed_with_counter() -> None:
    """连续字节形式必须是 counter 开头。"""
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert int.from_bytes(raw[:8], "big") == 9
    assert len(raw) > 8


def test_seal_raw_puts_the_tag_in_the_last_16_bytes() -> None:
    """Poly1305 tag 必须落在最后 16 字节 —— 接收端就是从尾部切它的。

    断言必须**直接比对 AEAD 出来的 tag**，不能拿 ``SealedFrame.from_bytes(raw).tag``
    来比：from_bytes 自己就是从尾部切 16 字节当 tag 的，两边恒等、证明力为零 ——
    把线格式改成 ``counter‖tag‖ciphertext`` 它照样绿。
    """
    sealer = Sealer(b"k" * 32)
    raw = sealer.seal_raw(b"abc", 9)
    assert len(raw) == 8 + len(b"abc") + 16
    assert raw[-16:] == sealer.seal(b"abc", 9).tag
    # 往返：尾部那 16 字节必须真的能当 tag 用
    assert sealer.open(SealedFrame.from_bytes(raw)) == b"abc"


def test_seal_rejects_a_counter_out_of_range() -> None:
    """计数器越界必须抛 ValueError，而不是 struct 抛的英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(ValueError):
        sealer.seal(b"data", -1)
    with pytest.raises(ValueError):
        sealer.seal(b"data", 1 << 64)


def test_seal_rejects_a_non_integer_counter() -> None:
    """计数器不是整数时必须抛 TypeError，不能让 struct 抛英文异常。"""
    sealer = Sealer(b"k" * 32)
    with pytest.raises(TypeError):
        sealer.seal(b"data", "1")
