"""Approval guards and immutable revision construction (§5.2, §11.3)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import stable_uuid
from .models import (
    CognitionCandidate, CognitionRevision, ReviewConclusion, ReviewReport,
)

__all__ = [
    "ApprovalRequest",
    "require_approvable",
    "build_approved_revision",
    "build_staged_revision",
]


@dataclass(frozen=True)
class ApprovalRequest:
    actor_id: str
    actor_kind: str  # human|model|system
    decision_record_id: str
    expected_base_revision_id: str | None
    current_revision_id: str | None
    rationale: str = ""


def _uuid(value: object, path: str) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError):
        raise CogcodeError(ErrorCode.INVALID_REQUEST, "invalid UUID",
                           path=path) from None


def require_approvable(candidate: CognitionCandidate, report: ReviewReport,
                       request: ApprovalRequest) -> None:
    if candidate.candidate_hash != candidate.content_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "candidate hash is stale", path="$.candidate_hash")
    if request.actor_kind != "human":
        raise CogcodeError(ErrorCode.UNAUTHORIZED,
                           "only a human actor may approve cognition",
                           path="$.actor_kind")
    _uuid(request.actor_id, "$.actor_id")
    if not request.decision_record_id:
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "approval needs a decision record",
                           path="$.decision_record_id")
    if report.candidate_hash != candidate.content_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "review report is for a different candidate hash",
                           path="$.review_report_id")
    if report.report_hash != report.content_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "review report hash is not canonical",
                           path="$.review_report_id")
    if report.decision is not ReviewConclusion.APPROVE:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "review conclusion does not approve the candidate; a human must "
            "resolve CONTEST/ESCALATE/PROPOSE_FIX/DECLINE",
            path="$.review_report_id",
        )
    if (request.expected_base_revision_id
            != request.current_revision_id):
        raise CogcodeError(
            ErrorCode.BASELINE_CONFLICT,
            "expected base revision is not current",
            path="$.expected_base_revision_id",
            details={"expected": request.expected_base_revision_id,
                     "actual": request.current_revision_id},
        )
    if candidate.base_revision_id != request.current_revision_id:
        raise CogcodeError(
            ErrorCode.BASELINE_CONFLICT,
            "candidate was drafted against a different base revision",
            path="$.base_revision_id",
            details={"candidate_base": candidate.base_revision_id,
                     "current": request.current_revision_id},
        )


def build_staged_revision(candidate: CognitionCandidate, report: ReviewReport,
                          request: ApprovalRequest, *, project_id: str,
                          revision_no: int) -> CognitionRevision:
    """Preallocate an immutable, non-current revision for a candidate snapshot."""
    if revision_no < 1:
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           "revision_no must be positive", path="$.revision_no")
    revision_id = stable_uuid(
        "cognition-revision",
        f"{project_id}:{revision_no}:{candidate.content_hash}",
    )
    return CognitionRevision(
        revision_id=str(revision_id),
        project_id=_uuid(project_id, "$.project_id"),
        revision_no=revision_no,
        candidate_id=candidate.candidate_id or candidate.content_hash,
        review_report_id=report.report_id,
        decision_record_id=request.decision_record_id,
        content=candidate.content(),
        status="draft",
    )


def build_approved_revision(candidate: CognitionCandidate, report: ReviewReport,
                            request: ApprovalRequest, *, project_id: str,
                            revision_no: int) -> CognitionRevision:
    require_approvable(candidate, report, request)
    staged = build_staged_revision(candidate, report, request,
                                   project_id=project_id,
                                   revision_no=revision_no)
    return CognitionRevision(
        revision_id=staged.revision_id,
        project_id=staged.project_id,
        revision_no=staged.revision_no,
        candidate_id=staged.candidate_id,
        review_report_id=staged.review_report_id,
        decision_record_id=staged.decision_record_id,
        content=staged.content,
        status="approved",
    )
