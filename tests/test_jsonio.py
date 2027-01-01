"""The published bytes and the decoder's strictness, pinned as literals.

Expected values were recorded from orjson 3.13.0, which `jsonio` replaced.
"""

from __future__ import annotations

from typing import Any

import pytest

from orbit_data import jsonio


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1e-4, b"0.0001"),
        (9.9347502e-05, b"0.000099347502"),
        (-1e-05, b"-0.00001"),
        (1.5e-07, b"1.5e-7"),
        (-2.5e-12, b"-2.5e-12"),
        (5e-324, b"5e-324"),
        (1e15, b"1000000000000000.0"),
        (1e16, b"1e+16"),
        (-0.0, b"-0.0"),
        (float("nan"), b"null"),
        (float("-inf"), b"null"),
        (2**64 - 1, b"18446744073709551615"),
        (-(2**63), b"-9223372036854775808"),
        ([True, False, None, (1, 2)], b"[true,false,null,[1,2]]"),
        ('é😀"\\\n\x01\x7f', '"é😀\\"\\\\\\n\\u0001\x7f"'.encode()),
        ({"b": 1, "a": {"d": [], "c": {}}}, b'{"b":1,"a":{"d":[],"c":{}}}'),
    ],
)
def test_dumps_bytes(value: Any, expected: bytes) -> None:
    """Output matches the bytes already published."""

    assert jsonio.dumps(value) == expected


def test_dumps_sorts_keys_at_every_depth() -> None:
    """Sorting applies to nested objects, not only the outermost."""

    assert jsonio.dumps({"b": 1, "a": [{"d": 1, "c": 2}]}, sort_keys=True) == (
        b'{"a":[{"c":2,"d":1}],"b":1}'
    )


def test_dumps_uses_default_for_unknown_types() -> None:
    """The log formatter relies on this to render arbitrary extras."""

    assert jsonio.dumps({"a": {1}}, default=str) == b'{"a":"{1}"}'


def _circular() -> list[Any]:
    value: list[Any] = []
    value.append(value)
    return value


@pytest.mark.parametrize("value", [2**64, -(2**63) - 1, {1: 2}, {1}, b"x", "\ud800", _circular()])
def test_dumps_rejects(value: Any) -> None:
    """Anything unrepresentable raises the one error callers catch."""

    with pytest.raises(jsonio.JSONEncodeError):
        jsonio.dumps(value)


@pytest.mark.parametrize(
    "payload",
    [
        b"",
        b"[1,]",
        b"01",
        b"NaN",
        b"[Infinity]",
        b"-Infinity",
        b"1e999",
        b"9" * 5000,
        b'"\\ud800"',
        b'{"\\uDC00":1}',
        b'{"a":"\\ud800","a":1}',
        b'{"a":["\\ud800"],"a":1}',
        b'"\xff"',
        b"\xef\xbb\xbf[]",
        "[1]".encode("utf-16"),
        b"[" * 200_000,
    ],
)
def test_loads_rejects_with_json_decode_error(payload: bytes) -> None:
    """Malformed input never escapes as a different exception."""

    with pytest.raises(jsonio.JSONDecodeError):
        jsonio.loads(payload)


def test_loads_accepts_valid_documents() -> None:
    """Valid input decodes, with oversized integers becoming floats."""

    assert jsonio.loads(b' {"a":[1,2.5,-0.0,null,true],"b":"\\ud83d\\ude00"}\n') == {
        "a": [1, 2.5, -0.0, None, True],
        "b": "😀",
    }
    assert jsonio.loads(b"18446744073709551615") == 2**64 - 1
    assert isinstance(jsonio.loads(b"18446744073709551616"), float)
