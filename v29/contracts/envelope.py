"""Canonical JSON and v29-exec-seam/v1 envelope primitives."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable

from .errors import CanonicalJSONError, EnvelopeError

ENVELOPE_VERSION = 1
SAFE_INTEGER_MIN = -(2**53 - 1)
SAFE_INTEGER_MAX = 2**53 - 1

REQUEST_REQUIRED_KEYS = frozenset({"v", "request_key", "method", "payload"})
REQUEST_OPTIONAL_KEYS = frozenset({"obligation_id", "expected_version"})
REQUEST_CLOSED_KEYS = REQUEST_REQUIRED_KEYS | REQUEST_OPTIONAL_KEYS

RESPONSE_REQUIRED_KEYS = frozenset({"v", "ok", "disposition", "error"})
RESPONSE_OPTIONAL_KEYS = frozenset({"obligation", "receipt"})
RESPONSE_CLOSED_KEYS = RESPONSE_REQUIRED_KEYS | RESPONSE_OPTIONAL_KEYS

DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "unknown"})

_UUID_TEXT = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)

_ERROR_REQUIRED_KEYS = frozenset({"code", "retryable"})
_ERROR_OPTIONAL_KEYS = frozenset({"detail"})
_ERROR_CLOSED_KEYS = _ERROR_REQUIRED_KEYS | _ERROR_OPTIONAL_KEYS


def _check_string(value: str) -> None:
    if any(0xD800 <= ord(char) <= 0xDFFF for char in value):
        raise CanonicalJSONError("lone surrogate rejected")


def _validate_json_value(value: Any, active: set[int]) -> None:
    if value is None or type(value) is bool:
        return
    if type(value) is int:
        if not SAFE_INTEGER_MIN <= value <= SAFE_INTEGER_MAX:
            raise CanonicalJSONError("unsafe integer rejected")
        return
    if type(value) is float:
        raise CanonicalJSONError("float rejected")
    if type(value) is str:
        _check_string(value)
        return
    if type(value) is list:
        identity = id(value)
        if identity in active:
            raise CanonicalJSONError("cyclic JSON value rejected")
        active.add(identity)
        try:
            for item in value:
                _validate_json_value(item, active)
        finally:
            active.remove(identity)
        return
    if type(value) is dict:
        identity = id(value)
        if identity in active:
            raise CanonicalJSONError("cyclic JSON value rejected")
        active.add(identity)
        try:
            for key, item in value.items():
                if type(key) is not str:
                    raise CanonicalJSONError("object key is not a string")
                _check_string(key)
                _validate_json_value(item, active)
        finally:
            active.remove(identity)
        return
    raise CanonicalJSONError("unsupported JSON value")


def validate_json_value(value: Any) -> None:
    try:
        _validate_json_value(value, set())
    except RecursionError as exc:
        raise CanonicalJSONError("nesting too deep") from exc


def canonical_key_bytes(key: str) -> bytes:
    if type(key) is not str:
        raise CanonicalJSONError("object key is not a string")
    _check_string(key)
    return key.encode("utf-8")


def _encode_string(value: str) -> str:
    pieces = ['"']
    for char in value:
        codepoint = ord(char)
        if char == '"':
            pieces.append('\\"')
        elif char == "\\":
            pieces.append("\\\\")
        elif codepoint <= 0x1F:
            pieces.append(f"\\u{codepoint:04x}")
        else:
            pieces.append(char)
    pieces.append('"')
    return "".join(pieces)


def _encode_json_value(value: Any) -> str:
    if value is None:
        return "null"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is int:
        return str(value)
    if type(value) is str:
        return _encode_string(value)
    if type(value) is list:
        return "[" + ",".join(_encode_json_value(item) for item in value) + "]"
    if type(value) is dict:
        items = sorted(value.items(), key=lambda pair: canonical_key_bytes(pair[0]))
        return "{" + ",".join(
            _encode_string(key) + ":" + _encode_json_value(item) for key, item in items
        ) + "}"
    raise CanonicalJSONError("unsupported JSON value")


def canonical_json_bytes(value: Any) -> bytes:
    validate_json_value(value)
    try:
        return _encode_json_value(value).encode("utf-8")
    except RecursionError as exc:
        raise CanonicalJSONError("nesting too deep") from exc


def canonical_digest(value: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _object_from_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise CanonicalJSONError("duplicate object key")
        result[key] = value
    return result


def _reject_float(_value: str) -> None:
    raise CanonicalJSONError("float or exponent number rejected")


def _reject_constant(_value: str) -> None:
    raise CanonicalJSONError("non-JSON constant rejected")


def _parse_int(value: str) -> int:
    digits = value[1:] if value.startswith("-") else value
    if len(digits) > len(str(SAFE_INTEGER_MAX)):
        raise CanonicalJSONError("unsafe integer rejected")
    parsed = int(value)
    if not SAFE_INTEGER_MIN <= parsed <= SAFE_INTEGER_MAX:
        raise CanonicalJSONError("unsafe integer rejected")
    return parsed


def parse_canonical_json(data: bytes | bytearray) -> Any:
    if not isinstance(data, (bytes, bytearray)):
        raise CanonicalJSONError("canonical JSON input must be bytes")
    raw = bytes(data)
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError as exc:
        raise CanonicalJSONError("invalid UTF-8") from exc
    try:
        value = json.loads(
            text,
            object_pairs_hook=_object_from_pairs,
            parse_int=_parse_int,
            parse_float=_reject_float,
            parse_constant=_reject_constant,
        )
    except CanonicalJSONError:
        raise
    except (ValueError, RecursionError) as exc:
        raise CanonicalJSONError("invalid JSON") from exc
    validate_json_value(value)
    if canonical_json_bytes(value) != raw:
        raise CanonicalJSONError("non-canonical JSON bytes")
    return value


def _check_envelope_keys(value: dict[str, Any], required: frozenset[str], optional: frozenset[str], label: str) -> None:
    keys = set(value)
    closed = required | optional
    if keys - closed:
        raise EnvelopeError(f"unknown {label} field")
    if required - keys:
        raise EnvelopeError(f"missing {label} field")


def _check_version(value: Any) -> None:
    if type(value) is not int or value != ENVELOPE_VERSION:
        raise EnvelopeError("unsupported envelope version")


def validate_request_envelope(value: Any, methods: Iterable[str]) -> dict[str, Any]:
    validate_json_value(value)
    if type(value) is not dict:
        raise EnvelopeError("request envelope is not an object")
    _check_envelope_keys(value, REQUEST_REQUIRED_KEYS, REQUEST_OPTIONAL_KEYS, "request")
    _check_version(value["v"])
    if type(value["request_key"]) is not str:
        raise EnvelopeError("request_key is not a string")
    if type(value["method"]) is not str:
        raise EnvelopeError("method is not a string")
    if value["method"] not in frozenset(methods):
        raise EnvelopeError("unknown method")
    if type(value["payload"]) is not dict:
        raise EnvelopeError("payload is not an object")
    if "obligation_id" in value:
        obligation_id = value["obligation_id"]
        if type(obligation_id) is not str or _UUID_TEXT.fullmatch(obligation_id) is None:
            raise EnvelopeError("obligation_id is not a UUID string")
    if "expected_version" in value and type(value["expected_version"]) is not int:
        raise EnvelopeError("expected_version is not an integer")
    return value


def _validate_error_value(error: Any) -> None:
    if error is None:
        return
    if type(error) is not dict:
        raise EnvelopeError("error is not null or an object")
    _check_envelope_keys(error, _ERROR_REQUIRED_KEYS, _ERROR_OPTIONAL_KEYS, "error")
    if type(error["code"]) is not str:
        raise EnvelopeError("error.code is not a string")
    if type(error["retryable"]) is not bool:
        raise EnvelopeError("error.retryable is not a boolean")
    if "detail" in error and type(error["detail"]) is not str:
        raise EnvelopeError("error.detail is not a string")


def validate_response_envelope(value: Any) -> dict[str, Any]:
    validate_json_value(value)
    if type(value) is not dict:
        raise EnvelopeError("response envelope is not an object")
    _check_envelope_keys(value, RESPONSE_REQUIRED_KEYS, RESPONSE_OPTIONAL_KEYS, "response")
    _check_version(value["v"])
    if type(value["ok"]) is not bool:
        raise EnvelopeError("ok is not a boolean")
    if type(value["disposition"]) is not str or value["disposition"] not in DISPOSITIONS:
        raise EnvelopeError("unknown disposition")
    for field in ("obligation", "receipt"):
        if field in value and type(value[field]) is not dict:
            raise EnvelopeError(f"{field} is not an object")
    if "error" in value:
        _validate_error_value(value["error"])
    return value


def parse_request_envelope(data: bytes | bytearray, methods: Iterable[str]) -> dict[str, Any]:
    return validate_request_envelope(parse_canonical_json(data), methods)


def encode_request_envelope(value: Any, methods: Iterable[str]) -> bytes:
    return canonical_json_bytes(validate_request_envelope(value, methods))


def parse_response_envelope(data: bytes | bytearray) -> dict[str, Any]:
    return validate_response_envelope(parse_canonical_json(data))


def encode_response_envelope(value: Any) -> bytes:
    return canonical_json_bytes(validate_response_envelope(value))


__all__ = [
    "ENVELOPE_VERSION",
    "SAFE_INTEGER_MIN",
    "SAFE_INTEGER_MAX",
    "REQUEST_REQUIRED_KEYS",
    "REQUEST_OPTIONAL_KEYS",
    "REQUEST_CLOSED_KEYS",
    "RESPONSE_REQUIRED_KEYS",
    "RESPONSE_OPTIONAL_KEYS",
    "RESPONSE_CLOSED_KEYS",
    "DISPOSITIONS",
    "validate_json_value",
    "canonical_key_bytes",
    "canonical_json_bytes",
    "canonical_digest",
    "parse_canonical_json",
    "validate_request_envelope",
    "validate_response_envelope",
    "parse_request_envelope",
    "encode_request_envelope",
    "parse_response_envelope",
    "encode_response_envelope",
]
