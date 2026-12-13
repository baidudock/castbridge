import plistlib

from castbridge.sender.protocol.plist import dumps, loads


def test_roundtrip_string() -> None:
    """最简单的字典也要能往返。"""
    data = dumps({"model": "TCL"})
    assert data.startswith(b"bplist00")
    assert loads(data) == {"model": "TCL"}


def test_roundtrip_nested() -> None:
    """嵌套的字典与数组要能往返。"""
    payload = {"a": 1, "b": [1, 2, 3], "c": {"d": True}}
    assert loads(dumps(payload)) == payload


def test_roundtrip_bytes() -> None:
    """二进制数据要能往返。"""
    payload = {"raw": b"\x01\x02\x03"}
    assert loads(dumps(payload)) == payload


def test_roundtrip_negative_int() -> None:
    """负整数要能往返（编码成 8 字节有符号整数）。"""
    assert loads(dumps({"neg": -3})) == {"neg": -3}


def test_roundtrip_long_string() -> None:
    """长度 ≥15 的字符串要能往返（走扩展长度编码）。"""
    payload = {"x-apple-session-id": "A" * 40}
    assert loads(dumps(payload)) == payload


def test_roundtrip_non_ascii() -> None:
    """非 ASCII 字符串要能往返（编码成 UTF-16BE）。"""
    payload = {"名称": "客厅电视"}
    assert loads(dumps(payload)) == payload


def test_roundtrip_many_objects() -> None:
    """对象数超过 255 之前就要能用（偏移表宽度按最大偏移算）。"""
    payload = {f"k{index}": index for index in range(40)}
    assert loads(dumps(payload)) == payload


def test_roundtrip_more_than_255_objects() -> None:
    """对象数超过 255 时引用宽度要切换到 2 字节。"""
    payload = {f"k{index}": index for index in range(300)}
    assert loads(dumps(payload)) == payload


def test_loads_rejects_garbage() -> None:
    """非法负载必须抛 ValueError。"""
    try:
        loads(b"not a plist at all")
    except ValueError:
        return
    raise AssertionError("应当抛出 ValueError")


def test_dumps_is_parseable_by_plistlib() -> None:
    """标准库要能解析我们写出的数据。"""
    payload = {"x-apple-session-id": "1234-5678"}
    assert plistlib.loads(dumps(payload)) == payload


def test_dumps_matches_plistlib_byte_for_byte() -> None:
    """我们的输出要与标准库 plistlib 逐字节一致（保证 Apple 解析器兼容）。"""
    payloads = [
        {"model": "TCL"},
        {"a": 1, "b": [1, 2, 3], "c": {"d": True}},
        {"x-apple-session-id": "1234-5678"},
        {"x-apple-session-id": "A" * 40},
        {"名称": "客厅电视"},
        {f"k{index}": index for index in range(40)},
    ]
    for payload in payloads:
        expected = plistlib.dumps(payload, fmt=plistlib.FMT_BINARY, sort_keys=False)
        assert dumps(payload) == expected, payload


def test_dumps_folds_equal_scalars_like_plistlib() -> None:
    """等值但不同实例的标量要按 (类型, 值) 折叠，与标准库一致。"""
    payload = {"a": "dup", "b": "".join(["d", "u", "p"])}
    expected = plistlib.dumps(payload, fmt=plistlib.FMT_BINARY, sort_keys=False)
    assert dumps(payload) == expected
    assert loads(dumps(payload)) == payload
