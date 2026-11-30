"""Alignment plan and CAS publication guards (blueprint §11.3, §12.3)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode

__all__ = ["AlignmentPlan", "require_publishable", "PublishGuard"]

_PLAN_STATUS = {"ready", "published", "superseded", "blocked"}


def _uuid(value: object, path: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


def _hex(value: object, path: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(
            char not in "0123456789abcdef" for char in value):
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "expected lowercase sha256", path=path)
    return value


@dataclass(frozen=True)
class AlignmentPlan:
    plan_id: str
    old_snapshot_id: str
    old_snapshot_hash: str
    new_snapshot_id: str
    new_snapshot_hash: str
    base_revision_id: str | None
    candidate_revision_id: str | None
    impact: dict[str, Any]
    changes: dict[str, Any]
    analysis_run_ids: tuple[str, ...] = ()
    verification_run_ids: tuple[str, ...] = ()
    required_contracts: tuple[str, ...] = ()
    approval_hash: str | None = None
    status: str = "ready"
    plan_hash: str = field(default="", compare=False)
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "unsupported schema_version",
                               path="$.schema_version")
        object.__setattr__(self, "plan_id", _uuid(self.plan_id, "$.plan_id"))
        object.__setattr__(self, "old_snapshot_id",
                           _uuid(self.old_snapshot_id, "$.old_snapshot_id"))
        object.__setattr__(self, "new_snapshot_id",
                           _uuid(self.new_snapshot_id, "$.new_snapshot_id"))
        object.__setattr__(self, "old_snapshot_hash",
                           _hex(self.old_snapshot_hash, "$.old_snapshot_hash"))
        object.__setattr__(self, "new_snapshot_hash",
                           _hex(self.new_snapshot_hash, "$.new_snapshot_hash"))
        object.__setattr__(self, "base_revision_id",
                           None if self.base_revision_id is None
                           else _uuid(self.base_revision_id,
                                      "$.base_revision_id"))
        object.__setattr__(self, "candidate_revision_id",
                           None if self.candidate_revision_id is None
                           else _uuid(self.candidate_revision_id,
                                      "$.candidate_revision_id"))
        object.__setattr__(self, "analysis_run_ids",
                           tuple(sorted(_uuid(item, "$.analysis_run_ids")
                                        for item in self.analysis_run_ids)))
        object.__setattr__(self, "verification_run_ids",
                           tuple(sorted(_uuid(item, "$.verification_run_ids")
                                        for item in self.verification_run_ids)))
        object.__setattr__(self, "required_contracts",
                           tuple(sorted(set(self.required_contracts))))
        if self.status not in _PLAN_STATUS:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "invalid plan status", path="$.status")
        if self.approval_hash is not None:
            _hex(self.approval_hash, "$.approval_hash")
        if not isinstance(self.impact, dict) or not isinstance(self.changes, dict):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "impact/changes must be objects", path="$")
        computed = self.compute_hash()
        if self.plan_hash and self.plan_hash != computed:
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               "plan_hash does not match content",
                               path="$.plan_hash")
        object.__setattr__(self, "plan_hash", computed)

    def content(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "old_snapshot_id": self.old_snapshot_id,
            "old_snapshot_hash": self.old_snapshot_hash,
            "new_snapshot_id": self.new_snapshot_id,
            "new_snapshot_hash": self.new_snapshot_hash,
            "base_revision_id": self.base_revision_id,
            "candidate_revision_id": self.candidate_revision_id,
            "impact": self.impact,
            "changes": self.changes,
            "analysis_run_ids": list(self.analysis_run_ids),
            "verification_run_ids": list(self.verification_run_ids),
            "required_contracts": list(self.required_contracts),
        }

    def compute_hash(self) -> str:
        return content_hash(self.content())

    def with_approval(self, approval_hash: str) -> "AlignmentPlan":
        return AlignmentPlan(
            plan_id=self.plan_id,
            old_snapshot_id=self.old_snapshot_id,
            old_snapshot_hash=self.old_snapshot_hash,
            new_snapshot_id=self.new_snapshot_id,
            new_snapshot_hash=self.new_snapshot_hash,
            base_revision_id=self.base_revision_id,
            candidate_revision_id=self.candidate_revision_id,
            impact=self.impact, changes=self.changes,
            analysis_run_ids=self.analysis_run_ids,
            verification_run_ids=self.verification_run_ids,
            required_contracts=self.required_contracts,
            approval_hash=approval_hash, status=self.status,
        )

    def to_dict(self) -> dict[str, Any]:
        payload = self.content()
        payload.update({"plan_id": self.plan_id, "approval_hash": self.approval_hash,
                        "status": self.status, "plan_hash": self.plan_hash})
        return payload


@dataclass(frozen=True)
class PublishGuard:
    expected_base_revision_id: str | None
    current_revision_id: str | None
    expected_plan_hash: str
    approval_hash: str
    current_snapshot_id: str | None = None


def require_publishable(plan: AlignmentPlan, guard: PublishGuard) -> None:
    if plan.status != "ready":
        raise CogcodeError(ErrorCode.STATE_CONFLICT,
                           "alignment plan is not ready", path="$.plan_id",
                           details={"status": plan.status})
    if plan.impact.get("truncated"):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "impact set is truncated; publication requires a human decision",
            path="$.impact",
        )
    if plan.plan_hash != guard.expected_plan_hash:
        raise CogcodeError(ErrorCode.BASELINE_CONFLICT,
                           "plan hash changed", path="$.plan_hash")
    if not plan.approval_hash or plan.approval_hash != guard.approval_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "approval does not match the plan",
                           path="$.approval_hash")
    if plan.base_revision_id != guard.expected_base_revision_id:
        raise CogcodeError(ErrorCode.BASELINE_CONFLICT,
                           "plan base differs from expected base",
                           path="$.base_revision_id")
    if guard.current_revision_id != guard.expected_base_revision_id:
        raise CogcodeError(
            ErrorCode.BASELINE_CONFLICT,
            "current revision changed",
            path="$.current_revision_id",
            details={"expected": guard.expected_base_revision_id,
                     "actual": guard.current_revision_id},
        )
    if guard.current_snapshot_id is not None and (
            plan.old_snapshot_id != guard.current_snapshot_id):
        raise CogcodeError(ErrorCode.BASELINE_CONFLICT,
                           "plan is for a different old snapshot",
                           path="$.old_snapshot_id")
    if not plan.analysis_run_ids or not plan.verification_run_ids:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "plan lacks analysis/verification runs",
                           path="$")
