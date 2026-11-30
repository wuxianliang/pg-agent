"""Canonical serialization and content hashing.

One implementation is shared by every service.  The rules are frozen by the
blueprint:

* UTF-8, sorted object keys, ``(',', ':')`` separators, ``ensure_ascii=False``;
* NaN/Infinity rejected (``allow_nan=False``);
* only JSON-native types are accepted; ``bytes``/``set``/custom objects fail
  closed instead of being stringified;
* ``created_at``/random ids/log paths do not belong in the *content* value;
  callers build the content document before hashing.
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Any

__all__ = [
    "CanonicalError",
    "canonical_bytes",
    "canonical_json",
    "content_hash",
    "sha256_bytes",
    "sha256_hex",
    "strip_keys",
]


class CanonicalError(ValueError):
    """A value cannot be represented as canonical JSON."""

    def __init__(self, reason: str, path: str = "$"):
        self.reason = reason
        self.path = path
        super().__init__(f"{reason} at {path}")


def _check(value: Any, path: str) -> None:
    if value is None or isinstance(value, (str, bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise CanonicalError("non_finite_number", path)
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalError("non_string_key", path)
            _check(key, f"{path}.<key>")
            _check(item, f"{path}.{key}")
        return
    raise CanonicalError("unsupported_type", path)


def canonical_json(value: Any) -> str:
    """Return the single canonical JSON text for ``value``."""
    _check(value, "$")
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:  # pragma: no cover - guarded above
        raise CanonicalError("unserializable") from exc


def canonical_bytes(value: Any) -> bytes:
    return canonical_json(value).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return sha256_hex(data)


def content_hash(value: Any) -> str:
    """``sha256(canonical_json(value))`` in lowercase hex."""
    return sha256_hex(canonical_bytes(value))


def strip_keys(value: Any, keys: frozenset[str] | set[str]) -> Any:
    """Return a deep copy without the named keys (content-hash helper)."""
    if isinstance(value, dict):
        return {key: strip_keys(item, keys)
                for key, item in value.items() if key not in keys}
    if isinstance(value, list):
        return [strip_keys(item, keys) for item in value]
    if isinstance(value, tuple):
        return [strip_keys(item, keys) for item in value]
    return value
