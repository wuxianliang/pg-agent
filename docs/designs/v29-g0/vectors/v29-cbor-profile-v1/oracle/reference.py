#!/usr/bin/env python3
"""Independent Python reference for the v29-cbor-profile-v1 spike.

This implementation is written from the candidate profile text. It does not
share code with the Rust host-style implementation and does not use a third-
party CBOR library. It intentionally uses only Python's standard library.

Usage:
    python3 reference.py <profile|envelope> <input-file> <canonical-output-file>

For an accepted input, the canonical bytes are written to the output file and
a JSON result is printed to stdout. For a rejected input, no canonical output
is written and the JSON result contains the rejection category. A normal
accept/reject result exits 0; an internal/usage error exits non-zero.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

MAX_INPUT_BYTES = 1_048_576
MAX_DEPTH = 32
MAX_NODES = 65_536


class CborError(Exception):
    def __init__(self, category: str) -> None:
        super().__init__(category)
        self.category = category


# Value representation:
# ("uint", int), ("nint", int), ("bytes", bytes), ("text", str),
# ("array", list[value]), ("map", list[(key_text, value)]),
# ("bool", bool), ("null", None).


def _need(data: bytes, pos: int, count: int) -> None:
    if count < 0 or count > len(data) - pos:
        raise CborError("truncated")


def _read_arg_shortest(data: bytes, pos: int, ai: int) -> tuple[int, int]:
    """Read an unsigned argument and enforce shortest form.

    Returns (value, new_pos). ai 28-31 are rejected by the caller.
    """
    if ai < 24:
        return ai, pos
    if ai == 24:
        _need(data, pos, 1)
        value = data[pos]
        if value < 24:
            raise CborError("non_shortest_encoding")
        return value, pos + 1
    if ai == 25:
        _need(data, pos, 2)
        value = int.from_bytes(data[pos : pos + 2], "big")
        if value <= 0xFF:
            raise CborError("non_shortest_encoding")
        return value, pos + 2
    if ai == 26:
        _need(data, pos, 4)
        value = int.from_bytes(data[pos : pos + 4], "big")
        if value <= 0xFFFF:
            raise CborError("non_shortest_encoding")
        return value, pos + 4
    if ai == 27:
        _need(data, pos, 8)
        value = int.from_bytes(data[pos : pos + 8], "big")
        if value <= 0xFFFFFFFF:
            raise CborError("non_shortest_encoding")
        return value, pos + 8
    if ai in (28, 29, 30):
        raise CborError("invalid_additional_info")
    if ai == 31:
        raise CborError("invalid_additional_info")
    raise CborError("invalid_additional_info")


def _read_arg_raw(data: bytes, pos: int, ai: int) -> tuple[int, int]:
    """Read a tag argument without a shortest-form requirement (tags are forbidden)."""
    if ai < 24:
        return ai, pos
    if ai == 24:
        _need(data, pos, 1)
        return data[pos], pos + 1
    if ai == 25:
        _need(data, pos, 2)
        return int.from_bytes(data[pos : pos + 2], "big"), pos + 2
    if ai == 26:
        _need(data, pos, 4)
        return int.from_bytes(data[pos : pos + 4], "big"), pos + 4
    if ai == 27:
        _need(data, pos, 8)
        return int.from_bytes(data[pos : pos + 8], "big"), pos + 8
    raise CborError("invalid_additional_info")


class Decoder:
    def __init__(self, data: bytes) -> None:
        if len(data) > MAX_INPUT_BYTES:
            raise CborError("resource_input_size")
        self.data = data
        self.pos = 0
        self.nodes = 0

    def decode_item(self, depth: int) -> tuple[Any, ...]:
        self.nodes += 1
        if self.nodes > MAX_NODES:
            raise CborError("resource_node_limit")
        if self.pos >= len(self.data):
            raise CborError("truncated")

        initial = self.data[self.pos]
        self.pos += 1
        major = initial >> 5
        ai = initial & 0x1F

        if major == 0:
            value, self.pos = _read_arg_shortest(self.data, self.pos, ai)
            return ("uint", value)

        if major == 1:
            argument, self.pos = _read_arg_shortest(self.data, self.pos, ai)
            if argument > (1 << 63) - 1:
                raise CborError("integer_out_of_range")
            return ("nint", -1 - argument)

        if major == 2:
            if ai == 31:
                raise CborError("indefinite_length")
            length, self.pos = _read_arg_shortest(self.data, self.pos, ai)
            _need(self.data, self.pos, length)
            payload = self.data[self.pos : self.pos + length]
            self.pos += length
            return ("bytes", payload)

        if major == 3:
            if ai == 31:
                raise CborError("indefinite_length")
            length, self.pos = _read_arg_shortest(self.data, self.pos, ai)
            _need(self.data, self.pos, length)
            payload = self.data[self.pos : self.pos + length]
            self.pos += length
            try:
                text = payload.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                raise CborError("invalid_utf8") from None
            return ("text", text)

        if major == 4:
            if ai == 31:
                raise CborError("indefinite_length")
            length, self.pos = _read_arg_shortest(self.data, self.pos, ai)
            new_depth = depth + 1
            if new_depth > MAX_DEPTH:
                raise CborError("resource_depth")
            if self.nodes + length > MAX_NODES:
                raise CborError("resource_node_limit")
            _need(self.data, self.pos, length)
            items = [self.decode_item(new_depth) for _ in range(length)]
            return ("array", items)

        if major == 5:
            if ai == 31:
                raise CborError("indefinite_length")
            length, self.pos = _read_arg_shortest(self.data, self.pos, ai)
            new_depth = depth + 1
            if new_depth > MAX_DEPTH:
                raise CborError("resource_depth")
            if self.nodes + 2 * length > MAX_NODES:
                raise CborError("resource_node_limit")
            _need(self.data, self.pos, 2 * length)
            pairs: list[tuple[str, tuple[Any, ...]]] = []
            seen: set[bytes] = set()
            previous_key: bytes | None = None
            for _ in range(length):
                key_start = self.pos
                key = self.decode_item(new_depth)
                key_end = self.pos
                key_bytes = self.data[key_start:key_end]
                if key[0] != "text":
                    raise CborError("map_key_type")
                if key_bytes in seen:
                    raise CborError("duplicate_key")
                if previous_key is not None and key_bytes < previous_key:
                    raise CborError("map_key_order")
                seen.add(key_bytes)
                previous_key = key_bytes
                value = self.decode_item(new_depth)
                pairs.append((key[1], value))
            return ("map", pairs)

        if major == 6:
            if ai in (28, 29, 30, 31):
                raise CborError("invalid_additional_info")
            tag, self.pos = _read_arg_raw(self.data, self.pos, ai)
            if tag in (2, 3):
                raise CborError("bignum_forbidden")
            raise CborError("tag_forbidden")

        if major == 7:
            if ai == 20:
                return ("bool", False)
            if ai == 21:
                return ("bool", True)
            if ai == 22:
                return ("null", None)
            if ai == 23:
                raise CborError("simple_forbidden")
            if ai < 20:
                raise CborError("simple_forbidden")
            if ai == 24:
                _need(self.data, self.pos, 1)
                raise CborError("simple_forbidden")
            if ai in (25, 26, 27):
                raise CborError("float_forbidden")
            if ai in (28, 29, 30):
                raise CborError("invalid_additional_info")
            if ai == 31:
                raise CborError("simple_forbidden")

        raise CborError("invalid_additional_info")

    def decode_top(self) -> tuple[Any, ...]:
        value = self.decode_item(0)
        if self.pos != len(self.data):
            raise CborError("trailing_bytes")
        return value


def _encode_uint_header(major: int, value: int) -> bytes:
    if value < 0:
        raise ValueError("negative header value")
    prefix = major << 5
    if value < 24:
        return bytes([prefix | value])
    if value <= 0xFF:
        return bytes([prefix | 24, value])
    if value <= 0xFFFF:
        return bytes([prefix | 25]) + value.to_bytes(2, "big")
    if value <= 0xFFFFFFFF:
        return bytes([prefix | 26]) + value.to_bytes(4, "big")
    if value <= 0xFFFFFFFFFFFFFFFF:
        return bytes([prefix | 27]) + value.to_bytes(8, "big")
    raise ValueError("header value out of range")


def encode_text(text: str) -> bytes:
    payload = text.encode("utf-8")
    return _encode_uint_header(3, len(payload)) + payload


def encode_value(value: tuple[Any, ...]) -> bytes:
    tag = value[0]
    if tag == "uint":
        return _encode_uint_header(0, value[1])
    if tag == "nint":
        return _encode_uint_header(1, -1 - value[1])
    if tag == "bytes":
        payload = value[1]
        return _encode_uint_header(2, len(payload)) + payload
    if tag == "text":
        return encode_text(value[1])
    if tag == "array":
        items = value[1]
        return _encode_uint_header(4, len(items)) + b"".join(encode_value(item) for item in items)
    if tag == "map":
        pairs = value[1]
        encoded_pairs: list[tuple[bytes, tuple[Any, ...]]] = [
            (encode_text(key), item) for key, item in pairs
        ]
        encoded_pairs.sort(key=lambda pair: pair[0])
        body = b"".join(key_bytes + encode_value(item) for key_bytes, item in encoded_pairs)
        return _encode_uint_header(5, len(encoded_pairs)) + body
    if tag == "bool":
        return b"\xf5" if value[1] else b"\xf4"
    if tag == "null":
        return b"\xf6"
    raise ValueError(f"unknown value tag: {tag}")


def validate_envelope(value: tuple[Any, ...]) -> tuple[Any, ...]:
    if value[0] != "map":
        raise CborError("schema_root_type")
    pairs = value[1]
    allowed = {"v", "x"}
    for key, _ in pairs:
        if key not in allowed:
            raise CborError("schema_unknown_field")

    v_value: tuple[Any, ...] | None = None
    x_value: tuple[Any, ...] | None = None
    for key, item in pairs:
        if key == "v":
            v_value = item
        elif key == "x":
            x_value = item

    if v_value is None:
        raise CborError("schema_missing_required")
    if v_value[0] != "uint":
        raise CborError("schema_wrong_type")
    if v_value[1] != 1:
        raise CborError("schema_value_mismatch")
    if x_value is not None and x_value[0] != "bool":
        raise CborError("schema_wrong_type")

    normalized: list[tuple[str, tuple[Any, ...]]] = [("v", ("uint", 1))]
    if x_value is not None and x_value[1] is True:
        normalized.append(("x", ("bool", True)))
    return ("map", normalized)


def process(layer: str, data: bytes) -> tuple[bytes | None, str | None]:
    """Return (canonical_bytes, None) or (None, error_category)."""
    try:
        if len(data) > MAX_INPUT_BYTES:
            raise CborError("resource_input_size")
        value = Decoder(data).decode_top()
        if layer == "envelope":
            value = validate_envelope(value)
        elif layer != "profile":
            raise ValueError(f"unknown layer: {layer}")
        return encode_value(value), None
    except CborError as exc:
        return None, exc.category


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: reference.py <profile|envelope> <input-file> <canonical-output-file>",
            file=sys.stderr,
        )
        return 2
    layer = argv[1]
    input_path = Path(argv[2])
    output_path = Path(argv[3])
    if layer not in ("profile", "envelope"):
        print(f"unknown layer: {layer}", file=sys.stderr)
        return 2
    data = input_path.read_bytes()
    canonical, error = process(layer, data)
    result: dict[str, Any] = {
        "implementation": "python-reference",
        "layer": layer,
        "input_len": len(data),
        "input_sha256": hashlib.sha256(data).hexdigest(),
    }
    if error is None:
        assert canonical is not None
        output_path.write_bytes(canonical)
        result.update(
            {
                "status": "accept",
                "canonical_len": len(canonical),
                "canonical_sha256": hashlib.sha256(canonical).hexdigest(),
            }
        )
    else:
        result.update({"status": "reject", "error_category": error})
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
