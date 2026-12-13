"""会话密钥派生与 ChaCha20-Poly1305 密封。

AirPlay 镜像的每帧都用「计数器派生的 nonce」加密，接收方按同一计数器解密。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_LENGTH = 32
NONCE_LENGTH = 12
TAG_LENGTH = 16


def derive_session_key(shared_secret: bytes, salt: bytes, info: bytes) -> bytes:
    """由 pair-verify 的共享密钥派生会话密钥。"""
    return HKDF(
        algorithm=SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        info=info,
    ).derive(shared_secret)


def _nonce(counter: int) -> bytes:
    """计数器转 12 字节 nonce：4 字节零 + 8 字节大端计数器。"""
    return b"\x00" * 4 + struct.pack(">Q", counter)


@dataclass(frozen=True)
class SealedFrame:
    """一帧密封后的数据。"""

    counter: int
    ciphertext: bytes
    tag: bytes

    def to_bytes(self) -> bytes:
        """序列化为 counter||ciphertext||tag 的连续字节。"""
        return struct.pack(">Q", self.counter) + self.ciphertext + self.tag

    @staticmethod
    def from_bytes(data: bytes) -> SealedFrame:
        """从 counter||ciphertext||tag 的连续字节还原。"""
        if len(data) < 8 + TAG_LENGTH:
            raise ValueError("密封数据过短")
        counter = struct.unpack_from(">Q", data, 0)[0]
        tag = data[-TAG_LENGTH:]
        ciphertext = data[8:-TAG_LENGTH]
        return SealedFrame(counter, ciphertext, tag)


class Sealer:
    """按帧计数器密封与解封。

    安全前置条件：同一把密钥下，计数器必须**严格单调递增**且不得回绕。
    nonce 完全由计数器派生，同一计数器用两次会让两次密封产生完全相同的密文，
    构成 two-time-pad 泄露。计数器由调用方（发送会话）负责保证。
    """

    def __init__(self, key: bytes) -> None:
        """用 32 字节会话密钥创建密封器。"""
        if len(key) != KEY_LENGTH:
            raise ValueError(f"密钥必须是 {KEY_LENGTH} 字节，收到 {len(key)}")
        self._aead = ChaCha20Poly1305(key)

    def seal(self, plaintext: bytes, counter: int) -> SealedFrame:
        """密封一帧；counter 在同一密钥下必须严格单调递增。"""
        sealed = self._aead.encrypt(_nonce(counter), plaintext, None)
        return SealedFrame(counter, sealed[:-TAG_LENGTH], sealed[-TAG_LENGTH:])

    def open(self, sealed: SealedFrame) -> bytes:
        """解封一帧；密文或计数器不匹配时抛 InvalidTag。"""
        return self._aead.decrypt(
            _nonce(sealed.counter), sealed.ciphertext + sealed.tag, None
        )

    def seal_raw(self, plaintext: bytes, counter: int) -> bytes:
        """密封并序列化成 counter||ciphertext||tag；counter 同样必须单调递增。"""
        return self.seal(plaintext, counter).to_bytes()
