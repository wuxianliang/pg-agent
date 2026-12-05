"""Independent narrow canonical-CBOR implementation for the W2 output_hash spot check.

This module implements only the data types needed by logical-schemas-v2 §7.3:
text strings, byte strings, unsigned integers, arrays, and text-keyed maps.  It
uses RFC 8949 preferred/definite-length shortest-width encoding and emits map
keys in deterministic encoded-byte lexicographic order.  It deliberately does
not implement floats, tags, undefined, indefinite lengths, or general CBOR
decoding.
"""
from __future__ import annotations

import hashlib
from typing import Any

OUTPUT_HASH_DOMAIN = "pgagent-envelope-cbor-v1"
OUTPUT_HASH_SCHEMA = "pgagent-output-hash-schema-v1"
OUTPUT_COMMITMENT_CONTRACT = "pgagent-output-commitment-cbor-v1"

TYPED_ERROR_ENUM = frozenset(
    {
        "budget_exhausted",
        "guest_trap",
        "business_error",
        "host_sql_error",
        "load_rejected",
        "authorization_denied",
        "capacity_denied",
    }
)


class CborCommitmentError(ValueError):
    pass


def _type_and_length(major: int, length: int) -> bytes:
    if length < 0:
        raise CborCommitmentError("negative CBOR length")
    if length < 24:
        return bytes([(major << 5) | length])
    if length <= 0xFF:
        return bytes([(major << 5) | 24, length])
    if length <= 0xFFFF:
        return bytes([(major << 5) | 25]) + length.to_bytes(2, "big")
    if length <= 0xFFFFFFFF:
        return bytes([(major << 5) | 26]) + length.to_bytes(4, "big")
    if length <= 0xFFFFFFFFFFFFFFFF:
        return bytes([(major << 5) | 27]) + length.to_bytes(8, "big")
    raise CborCommitmentError("CBOR length exceeds uint64")


def encode_uint(value: int) -> bytes:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise CborCommitmentError(f"expected non-negative int, got {value!r}")
    return _type_and_length(0, value)


def encode_bytes(value: bytes) -> bytes:
    if not isinstance(value, bytes):
        raise CborCommitmentError(f"expected bytes, got {type(value).__name__}")
    return _type_and_length(2, len(value)) + value


def encode_text(value: str) -> bytes:
    if not isinstance(value, str):
        raise CborCommitmentError(f"expected str, got {type(value).__name__}")
    encoded = value.encode("utf-8", errors="strict")
    return _type_and_length(3, len(encoded)) + encoded


def encode_array(items: list[Any]) -> bytes:
    return _type_and_length(4, len(items)) + b"".join(encode_cbor(item) for item in items)


def encode_map(value: dict[str, Any]) -> bytes:
    if not isinstance(value, dict):
        raise CborCommitmentError(f"expected dict, got {type(value).__name__}")
    encoded_items: list[tuple[bytes, bytes]] = []
    seen: set[bytes] = set()
    for key, item in value.items():
        key_bytes = encode_text(key)
        if key_bytes in seen:
            raise CborCommitmentError(f"duplicate encoded map key: {key!r}")
        seen.add(key_bytes)
        encoded_items.append((key_bytes, encode_cbor(item)))
    encoded_items.sort(key=lambda pair: pair[0])
    return _type_and_length(5, len(encoded_items)) + b"".join(key + item for key, item in encoded_items)


def encode_cbor(value: Any) -> bytes:
    if isinstance(value, bool):
        raise CborCommitmentError("booleans are outside the narrow W2 commitment subset")
    if isinstance(value, int):
        return encode_uint(value)
    if isinstance(value, bytes):
        return encode_bytes(value)
    if isinstance(value, str):
        return encode_text(value)
    if isinstance(value, list):
        return encode_array(value)
    if isinstance(value, dict):
        return encode_map(value)
    raise CborCommitmentError(f"unsupported narrow-subset CBOR type: {type(value).__name__}")


def output_preimage(branch: int, body: dict[str, Any]) -> bytes:
    """Encode the exact §7.3 preimage, with body embedded as a data item."""
    if branch not in (0, 1):
        raise CborCommitmentError(f"unknown output commitment branch: {branch!r}")
    if not isinstance(body, dict):
        raise CborCommitmentError("output commitment body must be a map")
    if branch == 0:
        if set(body) != {"result"} or not isinstance(body["result"], bytes):
            raise CborCommitmentError("W2 branch-0 body must be exactly {'result': bytes}")
    else:
        if set(body) != {"code", "detail"}:
            raise CborCommitmentError("branch-1 body must be exactly {'code', 'detail'}")
        if body["code"] not in TYPED_ERROR_ENUM:
            raise CborCommitmentError(f"typed_error code outside the closed enum: {body['code']!r}")
        if not isinstance(body["detail"], bytes):
            raise CborCommitmentError("typed_error detail must be bytes")
    return encode_cbor([OUTPUT_HASH_DOMAIN, OUTPUT_HASH_SCHEMA, [branch, body]])


def output_hash_for_result(payload: bytes) -> tuple[str, bytes]:
    """Return (lowercase hex SHA-256, exact preimage) for a W2 successful result."""
    preimage = output_preimage(0, {"result": payload})
    return hashlib.sha256(preimage).hexdigest(), preimage


def output_hash_for_typed_error(code: str, detail: bytes) -> tuple[str, bytes]:
    preimage = output_preimage(1, {"code": code, "detail": detail})
    return hashlib.sha256(preimage).hexdigest(), preimage


def spot_check_result_hash(output_bytes: bytes, receipt_output_hash: str) -> dict[str, Any]:
    """Independent comparator input for one successful W2 fixture output."""
    recomputed, preimage = output_hash_for_result(output_bytes)
    return {
        "contract": OUTPUT_COMMITMENT_CONTRACT,
        "preimage_sha256": hashlib.sha256(preimage).hexdigest(),
        "preimage_hex": preimage.hex(),
        "preimage_bytes": len(preimage),
        "recomputed_output_hash": recomputed,
        "receipt_output_hash": receipt_output_hash,
        "match": recomputed == receipt_output_hash,
        "not_raw_output_sha256": hashlib.sha256(output_bytes).hexdigest() != recomputed,
    }
