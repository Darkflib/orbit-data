"""Strict, compact JSON on the standard library alone.

This replaces `orjson`, every release of which up to and including 3.13.0 has
unfixed memory-safety or key-confusion advisories (GHSA-x24x-6cph-g679,
GHSA-gxwc-9pfr-x84p, GHSA-8w9h-qcf8-jg86, GHSA-xx49-6mph-j9xm). No version could
be pinned instead, and this service decodes documents fetched from elsewhere.

Calling `json` directly would have changed two things, so this module keeps them:

- The published bytes. Consumers see `sha256` of these documents, and the
  catalogue decides whether to cut a release from one, so the output matches what
  `orjson` wrote. The visible difference is small floats: `repr` gives `9.9e-05`
  where the published files have always said `0.000099`.
- Strict decoding. `json` accepts `NaN`, `Infinity`, lone surrogates, a byte
  order mark and UTF-16, and lets some malformed input escape as something other
  than `JSONDecodeError`, which callers would not catch.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from json import JSONDecodeError
from json.encoder import encode_basestring
from typing import Any

__all__ = ["JSONDecodeError", "JSONEncodeError", "dumps", "loads"]

_INTEGER_MINIMUM = -(2**63)
_INTEGER_MAXIMUM = 2**64 - 1
# More digits than any 64-bit integer has. Checked before `int()`, which raises a
# plain `ValueError` on very long input.
_INTEGER_MAXIMUM_LENGTH = 20
# Only meaningful on text that has already parsed as JSON.
_STRING_LITERAL = re.compile(r'"[^"\\]*(?:\\.[^"\\]*)*"')


class JSONEncodeError(TypeError):
    """Raised when a value has no JSON representation."""


def _parse_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("number is infinity when parsed as double")
    return value


def _parse_int(token: str) -> int | float:
    if len(token) <= _INTEGER_MAXIMUM_LENGTH:
        value = int(token)
        if _INTEGER_MINIMUM <= value <= _INTEGER_MAXIMUM:
            return value
    return _parse_float(token)


def _reject_constant(token: str) -> None:
    raise ValueError(f"{token} is not valid JSON")


def loads(payload: bytes) -> Any:
    """Decode one UTF-8 JSON document, raising only `JSONDecodeError`."""

    try:
        text = payload.decode("utf-8")
        document = json.loads(
            text,
            parse_float=_parse_float,
            parse_int=_parse_int,
            parse_constant=_reject_constant,
        )
        if "\\ud" in text or "\\uD" in text:
            # An escaped surrogate without its pair decodes to a string that
            # cannot be written back out as UTF-8. The text is checked rather
            # than the document, which has already dropped the earlier values of
            # any repeated key.
            for literal in _STRING_LITERAL.findall(text):
                json.loads(literal).encode("utf-8")
    except JSONDecodeError:
        raise
    except (ValueError, RecursionError) as exc:
        raise JSONDecodeError(str(exc), "", 0) from exc
    return document


def _float(value: float) -> str:
    if not math.isfinite(value):
        return "null"
    text = float.__repr__(value)
    mantissa, marker, exponent = text.partition("e-")
    if not marker:
        return text
    if exponent != "05":
        return f"{mantissa}e-{int(exponent)}"
    sign = "-" if mantissa.startswith("-") else ""
    return f"{sign}0.0000{mantissa.lstrip('-').replace('.', '')}"


def _scalar(value: Any) -> str | None:
    """Render a scalar, or return None for anything that is not one."""

    if value is None:
        return "null"
    if isinstance(value, str):
        return encode_basestring(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        if not _INTEGER_MINIMUM <= value <= _INTEGER_MAXIMUM:
            raise JSONEncodeError("Integer exceeds 64-bit range")
        return int.__repr__(value)
    if isinstance(value, float):
        return _float(value)
    return None


def _render(value: Any, sort_keys: bool, default: Callable[[Any], Any] | None) -> str:
    scalar = _scalar(value)
    if scalar is not None:
        return scalar
    if isinstance(value, dict):
        if not all(isinstance(key, str) for key in value):
            raise JSONEncodeError("Dict key must be str")
        members = sorted(value.items(), key=lambda item: item[0]) if sort_keys else value.items()
        return (
            "{"
            + ",".join(
                f"{encode_basestring(key)}:{_render(item, sort_keys, default)}"
                for key, item in members
            )
            + "}"
        )
    if isinstance(value, list | tuple):
        return "[" + ",".join([_render(item, sort_keys, default) for item in value]) + "]"
    if default is not None:
        return _render(default(value), sort_keys, default)
    raise JSONEncodeError(f"Type is not JSON serializable: {type(value).__name__}")


def dumps(
    value: Any, *, sort_keys: bool = False, default: Callable[[Any], Any] | None = None
) -> bytes:
    """Encode a value as compact UTF-8 JSON, raising `JSONEncodeError` if it cannot be."""

    try:
        return _render(value, sort_keys, default).encode("utf-8")
    except UnicodeEncodeError as exc:
        raise JSONEncodeError("str is not valid UTF-8: surrogates not allowed") from exc
    except RecursionError as exc:
        raise JSONEncodeError("Recursion limit reached") from exc
