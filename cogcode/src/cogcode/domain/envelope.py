"""Cross-layer envelope and base coordinate (blueprint §3.1)."""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, fields
from typing import Any, Iterable

from .canonical import content_hash
from .errors import CogcodeError, ErrorCode

__all__ = ["BaseCoordinate", "Envelope", "config_hash_of"]

_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _uuid_or_none(value: object, path: str) -> str | None:
    if value is None:
        return None
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "expected UUID", path=path) from None


def _uuid_list(values: Iterable[object], path: str) -> tuple[str, ...]:
    result = []
    for index, value in enumerate(values):
        item = _uuid_or_none(value, f"{path}[{index}]")
        if item is None:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "null id in list", path=f"{path}[{index}]")
        result.append(item)
    if len(set(result)) != len(result):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "duplicate id", path=path)
    return tuple(sorted(result))


def _hash_or_none(value: object, path: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "expected lowercase sha256 hex", path=path)
    return value


@dataclass(frozen=True)
class BaseCoordinate:
    snapshot_id: str | None = None
    snapshot_hash: str | None = None
    cognition_revision_id: str | None = None
    design_revision_ids: tuple[str, ...] = ()
    skeleton_revision_ids: tuple[str, ...] = ()
    overview_sha256: str | None = None
    intake_hash: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "snapshot_id",
                           _uuid_or_none(self.snapshot_id, "$.base.snapshot_id"))
        object.__setattr__(self, "cognition_revision_id",
                           _uuid_or_none(self.cognition_revision_id,
                                         "$.base.cognition_revision_id"))
        object.__setattr__(self, "snapshot_hash",
                           _hash_or_none(self.snapshot_hash,
                                         "$.base.snapshot_hash"))
        object.__setattr__(self, "overview_sha256",
                           _hash_or_none(self.overview_sha256,
                                         "$.base.overview_sha256"))
        object.__setattr__(self, "intake_hash",
                           _hash_or_none(self.intake_hash,
                                         "$.base.intake_hash"))
        object.__setattr__(self, "design_revision_ids",
                           _uuid_list(self.design_revision_ids,
                                      "$.base.design_revision_ids"))
        object.__setattr__(self, "skeleton_revision_ids",
                           _uuid_list(self.skeleton_revision_ids,
                                      "$.base.skeleton_revision_ids"))
        if (self.snapshot_id is None) != (self.snapshot_hash is None):
            raise CogcodeError(
                ErrorCode.INVALID_REQUEST,
                "snapshot_id and snapshot_hash must both be set or both null",
                path="$.base",
            )

    def is_empty(self) -> bool:
        return self == BaseCoordinate()

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "snapshot_hash": self.snapshot_hash,
            "cognition_revision_id": self.cognition_revision_id,
            "design_revision_ids": list(self.design_revision_ids),
            "skeleton_revision_ids": list(self.skeleton_revision_ids),
            "overview_sha256": self.overview_sha256,
            "intake_hash": self.intake_hash,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any] | None) -> "BaseCoordinate":
        if raw is None:
            return cls()
        if not isinstance(raw, dict):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "base must be an object", path="$.base")
        unknown = set(raw) - {item.name for item in fields(cls)}
        if unknown:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               f"unknown base fields: {sorted(unknown)}",
                               path="$.base")
        return cls(
            snapshot_id=raw.get("snapshot_id"),
            snapshot_hash=raw.get("snapshot_hash"),
            cognition_revision_id=raw.get("cognition_revision_id"),
            design_revision_ids=tuple(raw.get("design_revision_ids") or ()),
            skeleton_revision_ids=tuple(raw.get("skeleton_revision_ids") or ()),
            overview_sha256=raw.get("overview_sha256"),
            intake_hash=raw.get("intake_hash"),
        )


@dataclass(frozen=True)
class Envelope:
    project_id: str
    correlation_id: str
    actor_id: str
    idempotency_key: str
    base: BaseCoordinate
    config_hash: str
    semantic_config_hash: str | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "unsupported schema_version",
                               path="$.schema_version")
        for name in ("project_id", "correlation_id", "actor_id"):
            value = getattr(self, name)
            object.__setattr__(self, name, _uuid_or_none(value, f"$.{name}"))
        object.__setattr__(self, "idempotency_key",
                           _hash_or_none(self.idempotency_key,
                                         "$.idempotency_key"))
        object.__setattr__(self, "config_hash",
                           _hash_or_none(self.config_hash, "$.config_hash"))
        object.__setattr__(self, "semantic_config_hash",
                           _hash_or_none(self.semantic_config_hash,
                                         "$.semantic_config_hash"))
        if isinstance(self.base, dict):
            object.__setattr__(self, "base", BaseCoordinate.from_dict(self.base))
        if not isinstance(self.base, BaseCoordinate):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "base must be a BaseCoordinate", path="$.base")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "correlation_id": self.correlation_id,
            "actor_id": self.actor_id,
            "idempotency_key": self.idempotency_key,
            "base": self.base.to_dict(),
            "config_hash": self.config_hash,
            "semantic_config_hash": self.semantic_config_hash,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "Envelope":
        if not isinstance(raw, dict):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "envelope must be an object", path="$")
        unknown = set(raw) - {item.name for item in fields(cls)}
        if unknown:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               f"unknown envelope fields: {sorted(unknown)}",
                               path="$")
        payload = dict(raw)
        payload["base"] = BaseCoordinate.from_dict(
            payload.get("base") if isinstance(payload.get("base"), dict)
            else BaseCoordinate())
        return cls(**payload)

    def command_hash(self, payload: Any) -> str:
        """Hash the domain payload for idempotency conflict detection."""
        return content_hash(payload)


def config_hash_of(config: dict[str, Any]) -> str:
    """Hash the machine-rule configuration (toolchain/rules/versions)."""
    if not isinstance(config, dict):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "config must be an object", path="$.config")
    return content_hash(config)
