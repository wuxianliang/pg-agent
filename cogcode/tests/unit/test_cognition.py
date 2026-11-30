"""U-COG / U-EGM: candidate validation, independent review and approval."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.cognition.models import (  # noqa: E402
    BUDGETS, Binding, CognitionCandidate, CognitionEdge, CognitionNode,
    ManagedScope, RequirementCoverage, ReviewConclusion, ReviewFinding,
    ReviewReport,
)
from cogcode.cognition.overview import overview_hash, render_overview  # noqa: E402
from cogcode.cognition.service import (  # noqa: E402
    ApprovalRequest, build_approved_revision, require_approvable,
)
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.domain.evidence import EvidenceKind, EvidenceRef  # noqa: E402
from cogcode.egm.ports import persona_hash  # noqa: E402
from cogcode.egm.review import (  # noqa: E402
    review_packet, review_packet_hash, run_review,
)
from cogcode.egm.fixtures import FixtureReviewerFactory, fixture_report  # noqa: E402
from tests.support import builders  # noqa: E402
from tests.support.check import (  # noqa: E402
    case, check, equal, main, raises,
)


def test_candidate_valid() -> None:
    candidate = builders.cognition_candidate()
    equal(candidate.content_hash, candidate.candidate_hash)
    equal(len(candidate.nodes), 3)
    equal(candidate.node_map()["task.priority"].semantic_hash(),
          candidate.node_map()["task.priority"].node_hash)
    # Evidence positions do not change the semantic node hash.
    node = candidate.node_map()["task"]
    other = CognitionNode(**{**dict(
        concept_key=node.concept_key, kind=node.kind, title=node.title,
        responsibility=node.responsibility, public_contract=node.public_contract,
        constraints=node.constraints, side_effects=node.side_effects,
        provenance=node.provenance, confidence=node.confidence,
        evidence=(builders.source_evidence(),), status=node.status,
        deprecated_by=node.deprecated_by)})
    equal(node.node_hash, other.node_hash)


def test_candidate_rejects() -> None:
    base = builders.cognition_candidate()
    # duplicate concept key
    raw = base.to_dict()
    raw["nodes"].append(dict(raw["nodes"][0]))
    raises(CogcodeError, lambda: CognitionCandidate.from_dict(raw), "duplicate")
    # missing edge endpoint
    raw = base.to_dict()
    raw["edges"][0]["to"] = "missing.concept"
    raises(CogcodeError, lambda: CognitionCandidate.from_dict(raw), "edge")
    # strong edge without evidence/reason
    raises(CogcodeError, lambda: CognitionEdge(
        from_key="task.priority", to_key="task", kind="read_with"), "evidence")
    raises(CogcodeError, lambda: CognitionEdge(
        from_key="task.priority", to_key="task", kind="read_with",
        evidence=(builders.test_evidence(),)), "reason")
    raises(CogcodeError, lambda: CognitionEdge(
        from_key="task.priority", to_key="task.priority", kind="read_with",
        evidence=(builders.test_evidence(),), reason="x"), "self loop")
    # source_observed without source/AST evidence
    raises(CogcodeError, lambda: CognitionNode(
        concept_key="observed", kind="entity", title="x", responsibility="y",
        provenance="source_observed", evidence=(builders.test_evidence(),)),
        "source observed evidence kind")
    def scoped_node(path: str) -> CognitionCandidate:
        return CognitionCandidate(
            envelope=builders.envelope(), origin="greenfield", map_key="m",
            nodes=(CognitionNode(
                concept_key="observed", kind="entity", title="x",
                responsibility="y", provenance="source_observed",
                evidence=(EvidenceRef(kind=EvidenceKind.SOURCE,
                                      snapshot_id=builders.SNAPSHOT,
                                      path=path, blob_sha256=builders.BLOB,
                                      start_byte=0, end_byte=4),)),),
            managed_scope=(ManagedScope("src/**", "index", ""),
                           ManagedScope("tests/**", "observe", ""),
                           ManagedScope(".venv/**", "exclude", "")),
            author_context_id="ctx").validate()
    # observe scope cannot produce source_observed
    raises(CogcodeError, lambda: scoped_node("tests/test_x.py"), "observe")
    # exclude scope cannot hold evidence
    raises(CogcodeError, lambda: scoped_node(".venv/lib.py"), "exclude")
    # conflicting scopes on the same path
    raises(CogcodeError, lambda: CognitionCandidate(
        envelope=builders.envelope(), origin="greenfield", map_key="m",
        nodes=(CognitionNode(
            concept_key="observed", kind="entity", title="x",
            responsibility="y", provenance="source_observed",
            evidence=(EvidenceRef(kind=EvidenceKind.SOURCE,
                                  snapshot_id=builders.SNAPSHOT,
                                  path="src/a.py", blob_sha256=builders.BLOB,
                                  start_byte=0, end_byte=4),)),),
        managed_scope=(ManagedScope("src/**", "index", ""),
                       ManagedScope("src/a.py", "observe", "")),
        author_context_id="ctx"), "conflict")
    # budget
    old = BUDGETS["max_nodes"]
    try:
        BUDGETS["max_nodes"] = 1
        raises(CogcodeError, lambda: CognitionCandidate(
            envelope=builders.envelope(), origin="greenfield", map_key="m",
            nodes=base.nodes,
            managed_scope=(ManagedScope("src/**", "index", ""),),
            author_context_id="ctx"), "budget")
    finally:
        BUDGETS["max_nodes"] = old


def test_review_flow() -> None:
    candidate = builders.cognition_candidate()
    factory = FixtureReviewerFactory()
    report = run_review(candidate, "ctx-elephant", factory)
    equal(report.candidate_hash, candidate.content_hash)
    equal(report.reviewer_context_id, "ctx-goldfish")
    equal(report.decision, ReviewConclusion.APPROVE)
    equal(report.input_hash, review_packet_hash(candidate))
    equal(report.report_hash, report.content_hash)
    packet = review_packet(candidate)
    check("author_context_id" not in packet)
    check("history" not in packet)
    check(packet["candidate_hash"] == candidate.content_hash)
    # No independent context -> stopped, not a review.
    exc = raises(CogcodeError, lambda: run_review(
        candidate, "ctx-elephant", FixtureReviewerFactory(independent=False)),
        "independent")
    equal(exc.code, ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE)
    equal(exc.disposition, "stopped")
    # Same context id -> stopped.
    exc = raises(CogcodeError, lambda: run_review(
        candidate, "ctx-goldfish", FixtureReviewerFactory(
            context_id="ctx-goldfish")), "same context")
    equal(exc.code, ErrorCode.INDEPENDENT_REVIEW_UNAVAILABLE)
    # Wrong candidate hash in the report.
    def bad(packet):
        report = fixture_report(packet)
        report["candidate_hash"] = "1" * 64
        return report
    raises(CogcodeError, lambda: run_review(
        candidate, "ctx-elephant", FixtureReviewerFactory(builder=bad)),
        "candidate hash")
    # Wrong context id.
    def wrong_context(packet):
        report = fixture_report(packet)
        report["reviewer_context_id"] = "ctx-other"
        return report
    raises(CogcodeError, lambda: run_review(
        candidate, "ctx-elephant",
        FixtureReviewerFactory(builder=wrong_context)), "context id")
    # Persona hash mismatch.
    def wrong_persona(packet):
        report = fixture_report(packet)
        report["persona_hash"] = "2" * 64
        return report
    raises(CogcodeError, lambda: run_review(
        candidate, "ctx-elephant",
        FixtureReviewerFactory(builder=wrong_persona)), "persona")


def test_approval() -> None:
    candidate = builders.cognition_candidate()
    report = run_review(candidate, "ctx-elephant", FixtureReviewerFactory())
    request = ApprovalRequest(
        actor_id=builders.ACTOR, actor_kind="human",
        decision_record_id=builders.stable("decision", "approve"),
        expected_base_revision_id=None, current_revision_id=None,
        rationale="baseline approved",
    )
    require_approvable(candidate, report, request)
    revision = build_approved_revision(
        candidate, report, request, project_id=builders.PROJECT, revision_no=1)
    equal(revision.status, "approved")
    equal(revision.content_hash, candidate.content_hash)
    # non-human actor
    raises(CogcodeError, lambda: require_approvable(
        candidate, report,
        ApprovalRequest(builders.ACTOR, "model", "d", None, None)), "human")
    # stale base
    raises(CogcodeError, lambda: require_approvable(
        candidate, report,
        ApprovalRequest(builders.ACTOR, "human", "d",
                        "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", None)),
        "baseline")
    # non-approving conclusion
    report2 = ReviewReport(
        candidate_id=builders.CANDIDATE_ID,
        candidate_hash=candidate.content_hash,
        reviewer_context_id="ctx-goldfish",
        decision=ReviewConclusion.CONTEST,
        findings=(ReviewFinding("F1", "CONTEST", "ambiguous rule"),),
        persona_hash=persona_hash(), prompt_hash="e" * 64,
        input_hash=review_packet_hash(candidate), output_hash="0" * 64,
    )
    raises(CogcodeError, lambda: require_approvable(candidate, report2, request),
           "conclusion")


def test_overview() -> None:
    candidate = builders.cognition_candidate()
    text = render_overview(candidate.content())
    check("task.priority" in text)
    check("Strong relations" in text)
    equal(overview_hash(candidate.content()),
          overview_hash(candidate.content()))
    raw = candidate.to_dict()
    raw["nodes"][1]["responsibility"] = "changed"
    check(overview_hash(raw) != overview_hash(candidate.content()))


def main_entry() -> None:
    case("candidate_valid", test_candidate_valid)
    case("candidate_rejects", test_candidate_rejects)
    case("review_flow", test_review_flow)
    case("approval", test_approval)
    case("overview", test_overview)
    main("U-COG cognition/review/approval")


if __name__ == "__main__":
    main_entry()
