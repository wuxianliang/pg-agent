"""Stable identity rules from blueprint §3.2."""
from __future__ import annotations

import hashlib
import re
import uuid

__all__ = [
    "COGCODE_NAMESPACE",
    "new_uuid",
    "stable_uuid",
    "require_uuid",
    "is_uuid",
    "concept_key_ok",
    "require_concept_key",
    "symbol_key",
    "semantic_key",
    "node_key",
    "run_key",
    "validate_relative_path",
]

COGCODE_NAMESPACE = uuid.UUID("7b1d0c46-6a1e-5c67-9b2e-6a3f0f1c2d31")

_CONCEPT_KEY = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_CONTRACT_KEY = re.compile(r"^[a-z][a-z0-9_.-]{0,127}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def new_uuid() -> uuid.UUID:
    return uuid.uuid4()


def stable_uuid(name: str, payload: object) -> uuid.UUID:
    """Deterministic UUID for a staged/preallocated identity.

    ``payload`` is canonicalized by the caller or stringified here; use only
    immutable content, never timestamps.
    """
    return uuid.uuid5(COGCODE_NAMESPACE, f"{name}:{payload}")


def require_uuid(value: object, path: str = "$") -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{path}: expected UUID string")
    try:
        return uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise ValueError(f"{path}: invalid UUID") from None


def is_uuid(value: object) -> bool:
    try:
        require_uuid(value)
    except ValueError:
        return False
    return True


def concept_key_ok(value: object) -> bool:
    return isinstance(value, str) and bool(_CONCEPT_KEY.fullmatch(value))


def require_concept_key(value: object, path: str = "$") -> str:
    if not concept_key_ok(value):
        raise ValueError(f"{path}: invalid concept_key")
    assert isinstance(value, str)
    return value


def contract_key_ok(value: object) -> bool:
    return isinstance(value, str) and bool(_CONTRACT_KEY.fullmatch(value))


def symbol_key(module: str, qualname: str, kind: str) -> str:
    return f"{module}:{qualname}:{kind}"


def semantic_key(module: str, qualname: str, kind: str,
                 occurrence: int | None = None) -> str:
    base = f"{module}:{qualname}:{kind}"
    return base if occurrence is None else f"{base}:{occurrence}"


def node_key(blob_sha256: str, raw_type: str, start_byte: int,
             end_byte: int, sibling_index: int) -> str:
    if not _HEX64.fullmatch(blob_sha256):
        raise ValueError("blob_sha256 must be lowercase sha256 hex")
    material = (f"{blob_sha256}|{raw_type}|{start_byte}|{end_byte}|"
                f"{sibling_index}").encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def run_key(snapshot_hash: str, analysis_kind: str, config_hash: str) -> str:
    material = f"{snapshot_hash}|{analysis_kind}|{config_hash}".encode()
    return hashlib.sha256(material).hexdigest()


def validate_relative_path(value: object, *, allow_dot: bool = False,
                           path: str = "$") -> str:
    """Validate a UTF-8 POSIX repository-relative path.

    Rejects absolute paths, backslashes, NUL, empty, ``.``/``..`` components
    and ``.git`` traversal.
    """
    if not isinstance(value, str):
        raise ValueError(f"{path}: path must be a string")
    if value == "":
        raise ValueError(f"{path}: empty path")
    if "\x00" in value:
        raise ValueError(f"{path}: NUL in path")
    if "\\" in value:
        raise ValueError(f"{path}: backslash path")
    if value.startswith("/"):
        raise ValueError(f"{path}: absolute path")
    parts = value.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"{path}: non-canonical path component")
    if any(part == ".git" for part in parts):
        raise ValueError(f"{path}: .git path")
    if not allow_dot and value == ".":
        raise ValueError(f"{path}: dot path")
    return value
