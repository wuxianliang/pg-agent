"""SQL/Rust-compatible canonical JSON for the frozen ``v29_cordis`` boundary.

This module is a **narrow wire adapter**, not a second V29 canonical authority.
The authoritative serializers remain:

* ``v29_cordis.canonical_json`` (step 7 SQL, frozen), which re-serialises
  ``jsonb`` through ``to_json(...)::text``; and
* Rust ``v25-core`` ``strict_json``, which uses the same escape table for the
  bytes it projects (``tool_result_projection_bytes`` and every Rust-owned
  digest preimage).

Both spell ``\\b \\t \\n \\f \\r`` with the short escapes, ``\\u00xx`` (lower
case) for the remaining C0 controls, raw UTF-8 for every other scalar, and
order object keys by their UTF-8 bytes.  The frozen Python envelope domain
(:mod:`v29.contracts.envelope`) is a *different*, also frozen domain: it spells
every control character as ``\\u00xx`` (``\\u000a`` for a newline) and its
parser rejects the short escapes.  The two domains agree byte-for-byte on
control-free values and diverge as soon as a newline, tab or other C0
character appears.

The frozen ``advance``/``advance_v2``/``session_*`` functions require
``p_request`` to equal their own canonical bytes and return their own canonical
bytes, so control-bearing payloads must be translated at exactly those SQL
boundaries: encode into this domain on the way in, decode from it on the way
back.  A caller's canonical domain is decided by the contract it calls, never
by sniffing the payload and never by a ``mode=``/``canonical_version=`` switch.

``U+0000`` is deliberately **outside** this adapter's domain even though the
JSON grammar allows it: PostgreSQL ``jsonb`` cannot represent NUL, so such a
value can never be admitted through the SQL boundary.  It is rejected here,
before any statement is prepared, instead of failing later inside PostgreSQL.

For control-free payloads this adapter is byte-identical to the frozen Python
envelope encoder, so existing receipts, digests and evidence keep their exact
bytes.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


class SqlCanonicalError(ValueError):
    """Raised when a value or byte string is outside the SQL canonical domain."""


def _encode_string(value: str) -> str:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:  # lone surrogate
        raise SqlCanonicalError("string is not valid UTF-8") from exc
    pieces = ['"']
    for char in value:
        codepoint = ord(char)
        if char == '"':
            pieces.append('\\"')
        elif char == "\\":
            pieces.append("\\\\")
        elif codepoint == 0x00:
            # PostgreSQL jsonb cannot store U+0000; rejecting it here keeps the
            # refusal at SQL admission instead of a later server-side error.
            raise SqlCanonicalError("U+0000 is not representable in jsonb")
        elif codepoint == 0x08:
            pieces.append("\\b")
        elif codepoint == 0x09:
            pieces.append("\\t")
        elif codepoint == 0x0A:
            pieces.append("\\n")
        elif codepoint == 0x0C:
            pieces.append("\\f")
        elif codepoint == 0x0D:
            pieces.append("\\r")
        elif codepoint < 0x20:
            pieces.append(f"\\u{codepoint:04x}")
        else:
            pieces.append(char)
    pieces.append('"')
    return "".join(pieces)


def _encode_value(value: Any) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if type(value) is str:
        return _encode_string(value)
    if type(value) is float:
        raise SqlCanonicalError("floating point numbers are outside the domain")
    if type(value) is list:
        return "[" + ",".join(_encode_value(item) for item in value) + "]"
    if type(value) is dict:
        for key in value:
            if type(key) is not str:
                raise SqlCanonicalError("object key is not a string")
            try:
                key.encode("utf-8")
            except UnicodeEncodeError as exc:  # lone surrogate key
                raise SqlCanonicalError("object key is not valid UTF-8") from exc
        ordered = sorted(value.items(), key=lambda pair: pair[0].encode("utf-8"))
        return "{" + ",".join(
            _encode_string(key) + ":" + _encode_value(item) for key, item in ordered
        ) + "}"
    raise SqlCanonicalError(f"unsupported value {type(value).__name__}")


def encode(value: Any) -> bytes:
    """Encode ``value`` exactly as ``v29_cordis.canonical_json`` would.

    Alias: :func:`sql_canonical_json_bytes`.
    """
    try:
        return _encode_value(value).encode("utf-8")
    except RecursionError as exc:
        raise SqlCanonicalError("nesting too deep") from exc


def _reject_float(_text: str) -> Any:
    raise SqlCanonicalError("floating point numbers are outside the domain")


def _reject_constant(_text: str) -> Any:
    raise SqlCanonicalError("non-finite numbers are outside the domain")


def _pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, item in pairs:
        if key in result:
            raise SqlCanonicalError("duplicate object key")
        result[key] = item
    return result


def decode(raw: bytes | bytearray | memoryview) -> Any:
    """Decode and verify SQL canonical bytes; never accepts the other domain.

    Alias: :func:`parse_sql_canonical_json`.
    """
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if not isinstance(raw, (bytes, bytearray)):
        raise SqlCanonicalError("canonical bytes required")
    try:
        value = json.loads(
            bytes(raw).decode("utf-8"),
            object_pairs_hook=_pairs,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except SqlCanonicalError:
        raise
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise SqlCanonicalError("malformed canonical JSON") from exc
    encoded = encode(value)
    if encoded != bytes(raw):
        raise SqlCanonicalError("non-canonical JSON bytes")
    return value


def digest(value: Any) -> str:
    """SHA-256 of the SQL canonical bytes for a value owned by SQL/Rust."""
    return hashlib.sha256(encode(value)).hexdigest()


# Explicit names for callers that do not want a generic ``encode``/``decode``
# in their namespace.  They are the same objects, not a second implementation.
sql_canonical_json_bytes = encode
parse_sql_canonical_json = decode


__all__ = [
    "SqlCanonicalError",
    "encode",
    "decode",
    "digest",
    "sql_canonical_json_bytes",
    "parse_sql_canonical_json",
]
