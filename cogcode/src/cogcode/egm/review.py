"""Independent review protocol (blueprint §5.2)."""
from __future__ import annotations

from typing import Any

from ..cognition.models import (
    REVIEW_RULES_VERSION, CognitionCandidate, FindingClass, ReviewConclusion,
    ReviewFinding, ReviewReport,
)
from ..domain.canonical import content_hash
from ..domain.errors import CogcodeError, ErrorCode, stopped
from .ports import (
    PINNED_GOLDFISH_PERSONA, GoldfishReviewerFactory, persona_hash,
)

__all__ = [
    "REVIEW_VOCABULARY",
    "review_packet",
    "review_packet_hash",
    "run_review",
    "require_report_matches_candidate",
]

REVIEW_VOCABULARY = {
    "conclusions": [item.value for item in ReviewConclusion],
    "findings": [item.value for item in FindingClass],
    "rule": "CONTEST/ESCALATE are human decisions; only PROPOSE_FIX may "
            "produce a candidate diff; DECLINE records a refusal; APPROVE "
            "still needs a human approval decision.",
}


def review_packet(candidate: CognitionCandidate) -> dict[str, Any]:
    """The minimal packet the Goldfish may see.

    It deliberately excludes ``author_context_id``, author messages, drafts,
    model reasoning and any instruction to agree with a previous model.
    """
    return {
        "rules_version": REVIEW_RULES_VERSION,
        "persona_hash": persona_hash(PINNED_GOLDFISH_PERSONA),
        "candidate_hash": candidate.content_hash,
        "candidate": candidate.content(),
        "evidence": _evidence_index(candidate),
        "vocabulary": REVIEW_VOCABULARY,
    }


def _evidence_index(candidate: CognitionCandidate) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for node in candidate.nodes:
        for item in node.evidence:
            result[item.evidence_id] = item.to_dict()
    for edge in candidate.edges:
        for item in edge.evidence:
            result[item.evidence_id] = item.to_dict()
    for binding in candidate.bindings:
        for item in binding.evidence:
            result[item.evidence_id] = item.to_dict()
    return result


def review_packet_hash(candidate: CognitionCandidate) -> str:
    return content_hash(review_packet(candidate))


def _require_text(raw: dict[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            f"review output missing {key}", path=f"$.{key}",
        )
    return value


def run_review(candidate: CognitionCandidate, author_context_id: str,
               factory: GoldfishReviewerFactory,
               *, persona: str = PINNED_GOLDFISH_PERSONA) -> ReviewReport:
    """Run one independent review or stop.

    The factory is expected to return a context created by the actual agent
    runtime.  If it cannot prove a separate context, the candidate stays in
    ``cognition_drafted``; a same-context second opinion is not a review.
    """
    if not author_context_id:
        raise stopped(ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE,
                      "candidate has no author context id")
    packet = review_packet(candidate)
    input_hash = content_hash(packet)
    reviewer = factory.new_independent_context(persona=persona,
                                               input_hash=input_hash)
    capabilities = getattr(reviewer, "capabilities", None)
    if capabilities is None or not capabilities.independent_context:
        raise stopped(ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE,
                      "no independent reviewer context")
    if not capabilities.context_id:
        raise stopped(ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE,
                      "reviewer context id is empty")
    if capabilities.context_id == author_context_id:
        raise stopped(ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE,
                      "reviewer shares the author context")
    raw = reviewer.review(packet)
    if not isinstance(raw, dict):
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "review output must be an object")
    report_candidate_hash = _require_text(raw, "candidate_hash")
    if report_candidate_hash != candidate.content_hash:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "review report is for a different candidate hash",
            path="$.candidate_hash",
        )
    report_context = _require_text(raw, "reviewer_context_id")
    if report_context != capabilities.context_id:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "review report context does not match the runtime context",
            path="$.reviewer_context_id",
        )
    report_input = _require_text(raw, "input_hash")
    if report_input != input_hash:
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "review report input hash mismatch", path="$.input_hash",
        )
    report_persona = _require_text(raw, "persona_hash")
    if report_persona != persona_hash(persona):
        raise CogcodeError(
            ErrorCode.INVALID_CANDIDATE,
            "review report persona hash mismatch", path="$.persona_hash",
        )
    decision = ReviewConclusion(_require_text(raw, "decision"))
    findings = tuple(ReviewFinding.from_dict(item)
                     for item in raw.get("findings") or ())
    output_hash = content_hash({
        "decision": decision.value,
        "findings": [item.to_dict() for item in findings],
    })
    declared_output = raw.get("output_hash")
    if declared_output is not None and declared_output != output_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "review output hash mismatch", path="$.output_hash")
    return ReviewReport(
        candidate_id=candidate.candidate_id or candidate.content_hash,
        candidate_hash=candidate.content_hash,
        reviewer_context_id=capabilities.context_id,
        decision=decision,
        findings=findings,
        persona_hash=report_persona,
        prompt_hash=_require_text(raw, "prompt_hash"),
        input_hash=input_hash,
        output_hash=output_hash,
    )


def require_report_matches_candidate(candidate: CognitionCandidate,
                                     report: ReviewReport) -> None:
    if report.candidate_hash != candidate.content_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "review report is stale for this candidate",
                           path="$.review_report_id")
    if report.report_hash != report.content_hash:
        raise CogcodeError(ErrorCode.INVALID_CANDIDATE,
                           "review report hash is not canonical",
                           path="$.review_report_id")
