#!/usr/bin/env python3
"""Standalone V28 M1 PostgreSQL storage/claim/receipt/crash gate.

Runs every migration/drift/ACL vector, then M1 command and ownership vectors on
an attested scratch_pg fixture.  No real network/provider or M2/M3 module is used.
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope
from v28.composition import compose_production
from v28.contracts import (
    AcceptanceCommand, AcceptancePolicy, ApprovalRef, ArtifactImportRequest,
    CardAcceptRequest, CardBlockRequest, CardClaimRequest, CardCreateRequest, CardDeferRequest,
    CardDropRequest, CardReadyRequest, CardReclaimBeginRequest, CardReclaimFinishRequest,
    CardReleaseRequest, CardRejectRequest, CardRenewRequest, CardResumeRequest, CardSubmitRequest,
    DecisionAppendRequest, EvaluateDispatchRequest,
    EpicCloseRequest, EpicOpenRequest, EpicPauseRequest, EpicResumeRequest, GateDefinitionCreateRequest, GateRef,
    PathSpec, PredicateSpec, ResumeCondition, SpecApproveRequest,
    SpecRevisionCreateRequest, Workspace,
)
from v28.control.commands import BUILTIN_GATE_EVALUATOR_DIGEST
from v28.control.eligibility import EligibilityAttestation
from v28.control.ownership import AuthenticatedContext, ApplicationIdentity, AuthorizationError, StaticPrincipalRegistry
from v28.storage import migrations as migration_module
from v28.storage.repository import Repository
from v28.tests import test_migrations as migration_gate
from v28.tests.harness import scratch_pg

CASES = 0


def check(condition, message):
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def uid():
    import uuid
    return str(uuid.uuid4())


TEST_REPO_ID = uid()


def ctx(agent):
    return AuthenticatedContext("subject-" + agent, agent)


def request(cls, **values):
    return cls(**values).to_mapping()


def execute(executor, verb, value, agent="coordinator"):
    return executor.execute(verb, value, ctx(agent))


def ok(result, label):
    check(result.envelope.ok, f"{label}: {result.envelope.error}")
    return result.envelope.result


def error(result, code, label):
    check(not result.envelope.ok and result.envelope.error is not None
          and result.envelope.error.to_mapping()["code"] == code,
          f"{label}: expected {code}, got {result.envelope}")


def scalar(conn, statement, params=()):
    with conn.cursor() as cur:
        cur.execute(statement, params)
        return cur.fetchone()[0]


def setup_card(executor, *, path=None, path_kind="prefix", title="Card"):
    if path is None:
        path = "shared/" + uid()
    epic_id, spec_id, card_id, gate_id = uid(), uid(), uid(), uid()
    ok(execute(executor, "epic_open", request(EpicOpenRequest,
        request_key=uid(), epic_id=epic_id, title="Epic", scope={}, non_goals=[],
        acceptance_policy=AcceptancePolicy(False))), "epic open")
    brief = b"v28 brief\x00\xff"
    ok(execute(executor, "spec_revision_create", request(SpecRevisionCreateRequest,
        request_key=uid(), epic_id=epic_id, expected_epic_revision=1,
        spec_revision_id=spec_id, parent_revision_id=None,
        brief_bytes_base64=base64.b64encode(brief).decode(), media_type="application/octet-stream",
        git_uri=None, git_commit=None)), "spec create")
    ok(execute(executor, "spec_approve", request(SpecApproveRequest,
        request_key=uid(), epic_id=epic_id, expected_epic_revision=2,
        spec_revision_id=spec_id,
        approval_ref=ApprovalRef("trusted://review/" + spec_id, hashlib.sha256(brief).hexdigest(), None),
        review_evidence_ids=[]), "admin"), "spec approve")
    ok(execute(executor, "gate_definition_create", request(GateDefinitionCreateRequest,
        request_key=uid(), gate_definition_id=gate_id, version=1,
        expected_previous_version=None,
        predicate_spec=PredicateSpec((), False), evaluator_digest=BUILTIN_GATE_EVALUATOR_DIGEST)),
       "gate definition")
    ok(execute(executor, "card_create", request(CardCreateRequest,
        request_key=uid(), card_id=card_id, epic_id=epic_id, expected_epic_revision=3,
        spec_revision_id=spec_id, title=title, stage="implementation", lane="default",
        kind="implementation", severity="normal", priority=0,
        acceptance_commands=[AcceptanceCommand(("python", "-m", "unittest"))],
        owns_paths=[PathSpec(TEST_REPO_ID, path, path_kind)], required_gates=[GateRef(gate_id, 1)])),
       "card create")
    ready = ok(execute(executor, "card_ready", request(CardReadyRequest,
        request_key=uid(), card_id=card_id, expected_card_revision=1)), "card ready")
    check(ready["status"] == "ready", "card ready projection")
    return epic_id, spec_id, card_id, gate_id


def claim(executor, card_id, agent="agent-a", key=None):
    value = request(CardClaimRequest, request_key=key or uid(), card_id=card_id,
                    expected_card_revision=2, claim_id=uid(), owner_agent=agent,
                    lease_ms=60000)
    return ok(execute(executor, "card_claim", value, agent), "claim"), value


def command_vectors(scratch):
    identities = {
        "subject-coordinator": ApplicationIdentity(uid(), "coordinator", {"coordinator"}, may_assign_agents=True),
        "subject-admin": ApplicationIdentity(uid(), "admin", {"admin"}),
        "subject-agent-a": ApplicationIdentity(uid(), "agent", {"agent-a"}),
        "subject-agent-b": ApplicationIdentity(uid(), "agent", {"agent-b"}),
    }
    registry = StaticPrincipalRegistry(identities)

    opened_connections = []
    class TrackingConnection:
        def __init__(self, inner):
            self.inner = inner
            self.autocommit = False
        def __getattr__(self, name):
            return getattr(self.inner, name)
    def factory():
        connection = TrackingConnection(scratch.connect(service=True))
        opened_connections.append(connection)
        return connection

    def production(**options):
        return compose_production(
            factory, registry, expected_major=scratch.major,
            login_allowlist={scratch.login: ("v28_service",)},
            service_login=scratch.login, **options)

    composition = production()
    executor = composition.executor
    executor.eligibility_attestation = EligibilityAttestation(
        frozenset(), True, lambda *args: True)
    check(composition.session_api is None, "M1 composition invents no runtime")
    try:
        compose_production(factory, registry, expected_major=scratch.major + 1,
                           login_allowlist={scratch.login: ("v28_service",)},
                           service_login=scratch.login)
    except migration_module.MigrationMismatch:
        pass
    else:
        raise AssertionError("composition opened executor on baseline mismatch")
    ambiguous = dict(identities)
    ambiguous["subject-agent-a-2"] = ApplicationIdentity(uid(), "agent", {"agent-a"})
    try:
        StaticPrincipalRegistry(ambiguous).resolve_agent("agent-a", epic_id=uid())
    except AuthorizationError:
        pass
    else:
        raise AssertionError("ambiguous agent mapping resolved")

    # Decision content is bounded and registered for artifact verification;
    # artifact deduplication compares media type and exact bytes.
    decision_epic = uid()
    ok(execute(executor, "epic_open", request(EpicOpenRequest, request_key=uid(),
        epic_id=decision_epic, title="Decision Epic", scope={}, non_goals=[],
        acceptance_policy=AcceptancePolicy(False))), "decision epic")
    decision_content = b"decision\x00bytes"
    decision_hash = hashlib.sha256(decision_content).hexdigest()
    decision = ok(execute(executor, "decision_append", request(DecisionAppendRequest,
        request_key=uid(), decision_id=uid(), epic_id=decision_epic,
        expected_epic_revision=1, supersedes_id=None, reason="record",
        scope={"operation": "fixture"}, content_bytes_base64=base64.b64encode(decision_content).decode(),
        media_type="application/octet-stream")), "decision append")
    check(decision["content_hash"] == decision_hash and decision["epic_revision"] == 2,
          "decision digest/revision")
    imported = ok(execute(executor, "artifact_import", request(ArtifactImportRequest,
        request_key=uid(), artifact_hash=decision_hash, media_type="application/octet-stream",
        bytes_base64=base64.b64encode(decision_content).decode(), purpose="trusted_receipt",
        provenance=ApprovalRef("trusted://decision", decision_hash, None))), "artifact dedupe")
    check(imported["inserted"] is False, "artifact dedupe did not compare exact bytes")
    error(execute(executor, "artifact_import", request(ArtifactImportRequest,
        request_key=uid(), artifact_hash=decision_hash, media_type="application/octet-stream",
        bytes_base64=base64.b64encode(decision_content).decode(), purpose="trusted_receipt",
        provenance=ApprovalRef("trusted://wrong", "0"*64, None))),
        "artifact_hash_mismatch", "artifact provenance hash")
    verified = execute(executor, "artifact_verify", {"artifact_hash": decision_hash,
        "expected_size_bytes": len(decision_content)}, "agent-a")
    check(verified.envelope.ok and verified.envelope.result["valid"] is True,
          "registered decision artifact verify")
    ok(execute(executor, "epic_close", request(EpicCloseRequest, request_key=uid(),
        epic_id=decision_epic, expected_epic_revision=2, disposition="completed",
        reason="complete")), "epic close")

    # Approval provenance must name the exact immutable Spec artifact.
    approval_epic, approval_spec = uid(), uid()
    ok(execute(executor, "epic_open", request(EpicOpenRequest, request_key=uid(),
        epic_id=approval_epic, title="Approval Epic", scope={}, non_goals=[],
        acceptance_policy=AcceptancePolicy(False))), "approval epic")
    approval_brief = b"approval brief"
    ok(execute(executor, "spec_revision_create", request(SpecRevisionCreateRequest,
        request_key=uid(), epic_id=approval_epic, expected_epic_revision=1,
        spec_revision_id=approval_spec, parent_revision_id=None,
        brief_bytes_base64=base64.b64encode(approval_brief).decode(), media_type="text/plain",
        git_uri=None, git_commit=None)), "approval spec")
    error(execute(executor, "spec_approve", request(SpecApproveRequest,
        request_key=uid(), epic_id=approval_epic, expected_epic_revision=2,
        spec_revision_id=approval_spec, approval_ref=ApprovalRef("trusted://wrong", "0"*64, None),
        review_evidence_ids=[]), "admin"), "artifact_hash_mismatch", "Spec approval provenance")

    # A review-evidence policy rejects both empty and nonexistent evidence.
    evidence_epic, evidence_spec = uid(), uid()
    ok(execute(executor, "epic_open", request(EpicOpenRequest, request_key=uid(),
        epic_id=evidence_epic, title="Evidence Policy", scope={}, non_goals=[],
        acceptance_policy=AcceptancePolicy(True))), "evidence policy epic")
    ok(execute(executor, "spec_revision_create", request(SpecRevisionCreateRequest,
        request_key=uid(), epic_id=evidence_epic, expected_epic_revision=1,
        spec_revision_id=evidence_spec, parent_revision_id=None,
        brief_bytes_base64=base64.b64encode(approval_brief).decode(), media_type="text/plain",
        git_uri=None, git_commit=None)), "evidence policy spec")
    error(execute(executor, "spec_approve", request(SpecApproveRequest,
        request_key=uid(), epic_id=evidence_epic, expected_epic_revision=2,
        spec_revision_id=evidence_spec,
        approval_ref=ApprovalRef("trusted://review", hashlib.sha256(approval_brief).hexdigest(), None),
        review_evidence_ids=[]), "admin"), "milestone_unavailable", "empty review evidence")
    error(execute(executor, "spec_approve", request(SpecApproveRequest,
        request_key=uid(), epic_id=evidence_epic, expected_epic_revision=2,
        spec_revision_id=evidence_spec,
        approval_ref=ApprovalRef("trusted://review", hashlib.sha256(approval_brief).hexdigest(), None),
        review_evidence_ids=[uid()]), "admin"), "evidence_stale", "missing review evidence")

    # A real nonempty existing EvidenceRef satisfies the review policy and is
    # persisted through the uuid[] SQL cast.
    evidence_card, review_evidence_id = uid(), uid()
    ok(execute(executor, "card_create", request(CardCreateRequest,
        request_key=uid(), card_id=evidence_card, epic_id=evidence_epic,
        expected_epic_revision=2, spec_revision_id=evidence_spec, title="Review evidence card",
        stage="implementation", lane="default", kind="implementation", severity="normal",
        priority=0, acceptance_commands=[], owns_paths=[], required_gates=[])),
       "review evidence card")
    conn = factory()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO v28.evidence_refs(evidence_id,epic_id,card_id,card_revision,
                spec_revision_id,kind,artifact_hash,external_uri,producer_principal,producer_agent)
                VALUES (%s,%s,%s,1,%s,'review',decode(%s,'hex'),%s,%s,'admin')""",
                (review_evidence_id, evidence_epic, evidence_card, evidence_spec,
                 hashlib.sha256(b"review evidence").hexdigest(), "trusted://review-evidence",
                 identities["subject-admin"].principal))
        conn.commit()
    finally:
        conn.close()
    approved = ok(execute(executor, "spec_approve", request(SpecApproveRequest,
        request_key=uid(), epic_id=evidence_epic, expected_epic_revision=2,
        spec_revision_id=evidence_spec,
        approval_ref=ApprovalRef("trusted://review", hashlib.sha256(approval_brief).hexdigest(), None),
        review_evidence_ids=[review_evidence_id]), "admin"), "existing review evidence approval")
    check(approved["approved"] is True, "review evidence approval result")
    conn = factory()
    try:
        check(scalar(conn, "SELECT %s=ANY(review_evidence_ids) FROM v28.spec_approvals WHERE spec_revision_id=%s",
                     (review_evidence_id, evidence_spec)) is True, "review evidence uuid[] persistence")
    finally:
        conn.rollback(); conn.close()

    # Concurrent artifact imports serialize the principal event aggregate;
    # both commit with distinct sequence numbers rather than unique/unknown.
    conn = factory()
    try:
        artifact_events_before = scalar(conn,
            "SELECT count(*) FROM v28.events WHERE aggregate_type='principal' AND aggregate_id=%s",
            (identities["subject-coordinator"].principal,))
    finally:
        conn.rollback(); conn.close()
    artifact_barrier = threading.Barrier(2)
    artifact_results = []
    def artifact_racer(index):
        content = f"artifact-{index}".encode()
        digest = hashlib.sha256(content).hexdigest()
        value = request(ArtifactImportRequest, request_key=uid(), artifact_hash=digest,
                        media_type="text/plain", bytes_base64=base64.b64encode(content).decode(),
                        purpose="trusted_receipt", provenance=ApprovalRef("trusted://artifact", digest, None))
        artifact_barrier.wait()
        artifact_results.append(executor.execute("artifact_import", value, ctx("coordinator")))
    threads = [threading.Thread(target=artifact_racer, args=(index,)) for index in range(2)]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    check(len(artifact_results) == 2 and all(item.envelope.ok for item in artifact_results),
          "concurrent artifact imports")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_type='principal' AND aggregate_id=%s",
                     (identities["subject-coordinator"].principal,)) == artifact_events_before + 2,
              "principal event aggregate lost an event")
    finally:
        conn.rollback(); conn.close()

    # Setup, immutable brief bytes, one approval, replay/conflict and per-principal keys.
    epic_id, spec_id, card_id, gate_id = setup_card(executor, path="src/a")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.spec_approvals WHERE spec_revision_id=%s", (spec_id,)) == 1,
              "spec approval count")
        brief = bytes(scalar(conn, "SELECT content FROM v28.artifact_blobs a JOIN v28.spec_revisions s USING(artifact_hash) WHERE s.spec_revision_id=%s", (spec_id,)))
        check(brief == b"v28 brief\x00\xff", "approval mutated revision bytes")
    finally:
        conn.rollback(); conn.close()

    pause = request(EpicPauseRequest, request_key=uid(), epic_id=epic_id,
                    expected_epic_revision=3, reason="pause")
    first = execute(executor, "epic_pause", pause)
    ok(first, "pause")
    before_events = None
    conn = factory()
    try:
        before_events = scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (epic_id,))
    finally:
        conn.rollback(); conn.close()
    replay = execute(executor, "epic_pause", pause)
    check(replay.envelope.disposition == "replay" and replay.envelope.ok, "same-key replay")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (epic_id,)) == before_events,
              "replay added event")
    finally:
        conn.rollback(); conn.close()
    changed = dict(pause, reason="different")
    error(execute(executor, "epic_pause", changed), "request_key_conflict", "changed bytes beat stale CAS")
    stale_pause = dict(pause, request_key=uid(), expected_epic_revision=1)
    error(execute(executor, "epic_pause", stale_pause), "stale_revision", "new key stale CAS")
    stale_replay = execute(executor, "epic_pause", stale_pause)
    check(stale_replay.envelope.disposition == "replay"
          and stale_replay.envelope.error.to_mapping()["code"] == "stale_revision",
          "deterministic error receipt replay")
    invalid = execute(executor, "epic_pause", dict(pause, request_key=uid(), unexpected=True))
    error(invalid, "invalid_args", "closed DTO")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.command_receipts WHERE request_key=%s", (pause["request_key"],)) == 1,
              "receipt count")
    finally:
        conn.rollback(); conn.close()
    ok(execute(executor, "epic_resume", request(EpicResumeRequest, request_key=pause["request_key"],
        epic_id=epic_id, expected_epic_revision=4, reason="resume"), "admin"), "same key other principal")

    # Gate version insertion preserves version 1.
    ok(execute(executor, "gate_definition_create", request(GateDefinitionCreateRequest,
        request_key=uid(), gate_definition_id=gate_id, version=2, expected_previous_version=1,
        predicate_spec=PredicateSpec((), True), evaluator_digest=BUILTIN_GATE_EVALUATOR_DIGEST)),
       "gate v2")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.gate_definitions WHERE gate_definition_id=%s", (gate_id,)) == 2,
              "gate versions")
        check(scalar(conn, "SELECT predicate_spec::text FROM v28.gate_definitions WHERE gate_definition_id=%s AND version=1", (gate_id,)) is not None,
              "gate v1 preserved")
    finally:
        conn.rollback(); conn.close()

    # Claim, renew, stale epoch and retained Claim before stale revision.
    claimed, claim_request = claim(executor, card_id)
    check(claimed["claim_epoch"] == 1 and claimed["card_revision"] == 2, "claim result")
    ok(execute(executor, "card_renew", request(CardRenewRequest, request_key=uid(), card_id=card_id,
        expected_card_revision=3, claim_id=claimed["claim_id"], expected_claim_epoch=1,
        lease_ms=120000), "agent-a"), "renew")
    error(execute(executor, "card_renew", request(CardRenewRequest, request_key=uid(), card_id=card_id,
        expected_card_revision=3, claim_id=claimed["claim_id"], expected_claim_epoch=2,
        lease_ms=120000), "agent-a"), "stale_epoch", "stale renew")
    error(execute(executor, "card_claim", request(CardClaimRequest, request_key=uid(), card_id=card_id,
        expected_card_revision=1, claim_id=uid(), owner_agent="agent-b", lease_ms=1000), "agent-b"),
        "card_claimed", "retained claim precedes stale revision")

    # Cross-Epic segment boundary: src/a prefix excludes src/a/b, permits src/ab.
    _, _, second_card, _ = setup_card(executor, path="src/a/b", title="conflict")
    error(execute(executor, "card_claim", request(CardClaimRequest, request_key=uid(), card_id=second_card,
        expected_card_revision=2, claim_id=uid(), owner_agent="agent-b", lease_ms=1000), "agent-b"),
        "path_conflict", "segment descendant conflict")
    _, _, third_card, _ = setup_card(executor, path="src/ab", title="disjoint")
    ok(execute(executor, "card_claim", request(CardClaimRequest, request_key=uid(), card_id=third_card,
        expected_card_revision=2, claim_id=uid(), owner_agent="agent-b", lease_ms=1000), "agent-b"),
       "src/a and src/ab disjoint")

    # Expiry fences the owner but is not path release.  A descendant still
    # conflicts while the expired PathClaim row remains present.
    _, _, expired_card, _ = setup_card(executor, path="expired/src", title="expired owner")
    expired_claim, _ = claim(executor, expired_card)
    conn = factory()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE v28.development_claims SET lease_expires_at=now()-interval '1 millisecond' WHERE claim_id=%s",
                        (expired_claim["claim_id"],))
            cur.execute("UPDATE v28.path_claims SET expires_at=now()-interval '1 millisecond' WHERE claim_id=%s",
                        (expired_claim["claim_id"],))
        conn.commit()
        check(scalar(conn, "SELECT count(*) FROM v28.path_claims WHERE claim_id=%s AND expires_at<now()",
                     (expired_claim["claim_id"],)) == 1, "expired PathClaim was removed")
    finally:
        conn.rollback(); conn.close()
    _, _, expired_descendant, _ = setup_card(executor, path="expired/src/child", title="expired conflict")
    error(execute(executor, "card_claim", request(CardClaimRequest, request_key=uid(), card_id=expired_descendant,
        expected_card_revision=2, claim_id=uid(), owner_agent="agent-b", lease_ms=1000), "agent-b"),
        "path_conflict", "expired PathClaim cannot be bypassed")

    # LIKE metacharacters are literal path bytes.  The disjoint probes reject
    # the old wildcard false-positive; the descendant probes retain fencing.
    for literal, lookalike in (("src/a%b", "src/axb"), ("src/a_b", "src/axz")):
        _, _, wildcard_card, _ = setup_card(executor, path=literal, title="literal " + literal)
        claim(executor, wildcard_card)
        _, _, wildcard_disjoint, _ = setup_card(executor, path=lookalike + "/child", title="wildcard disjoint")
        ok(execute(executor, "card_claim", request(CardClaimRequest, request_key=uid(), card_id=wildcard_disjoint,
            expected_card_revision=2, claim_id=uid(), owner_agent="agent-b", lease_ms=1000), "agent-b"),
           f"{literal} does not wildcard-match {lookalike}")
        _, _, wildcard_descendant, _ = setup_card(executor, path=literal + "/child", title="literal descendant")
        error(execute(executor, "card_claim", request(CardClaimRequest, request_key=uid(), card_id=wildcard_descendant,
            expected_card_revision=2, claim_id=uid(), owner_agent="agent-b", lease_ms=1000), "agent-b"),
            "path_conflict", f"{literal} literal descendant conflict")

    # Block retains the Claim; defer/resume works only without retained ownership.
    _, _, lifecycle_card, _ = setup_card(executor, path="lifecycle/" + uid(), title="lifecycle")
    ok(execute(executor, "card_defer", request(CardDeferRequest, request_key=uid(), card_id=lifecycle_card,
        expected_card_revision=2, reason="later", resume_condition=ResumeCondition(None))), "defer")
    ok(execute(executor, "card_resume", request(CardResumeRequest, request_key=uid(), card_id=lifecycle_card,
        expected_card_revision=3)), "resume")
    # Use a fresh ready Card for the remaining lifecycle assertions.
    _, _, lifecycle_card, _ = setup_card(executor, path="lifecycle2/" + uid(), title="lifecycle2")
    lifecycle_claim, _ = claim(executor, lifecycle_card)
    blocked = ok(execute(executor, "card_block", request(CardBlockRequest, request_key=uid(),
        card_id=lifecycle_card, expected_card_revision=3, claim_id=lifecycle_claim["claim_id"],
        expected_claim_epoch=1, reason="waiting", release_claim=False,
        quiescence_evidence_id=None), "agent-a"), "block retain")
    check(blocked["status"] == "blocked" and blocked["claim_retained"] is True, "blocked projection")

    # M3 positive lifecycle is live; malformed/out-of-order calls remain fenced.
    _, _, phase_card, _ = setup_card(executor, path="phase/" + uid(), title="phase")
    phase_claim, _ = claim(executor, phase_card)
    error(execute(executor, "card_submit", request(CardSubmitRequest,
        request_key=uid(), card_id=phase_card, expected_card_revision=3,
        claim_id=phase_claim["claim_id"], expected_claim_epoch=1,
        evidence_ids=[]), "agent-a"), "evidence_stale", "M3 submit requires evidence")
    error(execute(executor, "card_reject", request(CardRejectRequest, request_key=uid(),
        card_id=phase_card, expected_card_revision=3, claim_id=phase_claim["claim_id"],
        expected_claim_epoch=1, reason="changes requested"), "coordinator"),
        "invalid_state", "M3 reject requires review")
    transfer_id = uid()
    ok(execute(executor, "card_reclaim_begin", request(CardReclaimBeginRequest,
        request_key=uid(), card_id=phase_card, expected_card_revision=3, transfer_id=transfer_id,
        old_claim_id=phase_claim["claim_id"], expected_claim_epoch=1, new_claim_id=uid(),
        new_owner_agent="agent-b", lease_ms=60000)), "M3 reclaim begin starts quiescence")
    conn = factory()
    try:
        check(scalar(conn, "SELECT status||':'||revision FROM v28.cards WHERE card_id=%s", (phase_card,)) == "blocked:4",
              "reclaim begin projects blocked Card")
        check(scalar(conn, "SELECT state FROM v28.development_claims WHERE claim_id=%s", (phase_claim["claim_id"],)) == "quiescing",
              "reclaim begin fences old Claim")
        check(scalar(conn, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (phase_card,)) == 1,
              "unavailable phase dropped paths")
        # Storage-only review fixture for the M1 acceptance guard; no public M3
        # submit/proof path is implemented.
        with conn.cursor() as cur:
            cur.execute("UPDATE v28.cards SET status='review', revision=4 WHERE card_id=%s", (phase_card,))
        conn.commit()
    finally:
        conn.close()
    error(execute(executor, "card_accept", request(CardAcceptRequest, request_key=uid(),
        card_id=phase_card, expected_card_revision=4, claim_id=phase_claim["claim_id"],
        expected_claim_epoch=1, workspace=Workspace(TEST_REPO_ID, "wt", "a"*40, "b"*40),
        gate_result_ids=[], quiescence_evidence_id=uid())), "stale_epoch", "accept transfer epoch is fenced")

    # Release/accept/reclaim-finish are closed without production proof.
    error(execute(executor, "card_release", request(CardReleaseRequest, request_key=uid(), card_id=card_id,
        expected_card_revision=3, claim_id=claimed["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=uid()), "agent-a"), "quiescence_required", "release proof unavailable")
    error(execute(executor, "card_reclaim_finish", request(CardReclaimFinishRequest, request_key=uid(),
        card_id=card_id, expected_card_revision=3, transfer_id=uid(), expected_claim_epoch=1,
        quiescence_evidence_id=uid())), "not_found_or_denied", "finish absent transfer")
    error(execute(executor, "card_drop", request(CardDropRequest, request_key=uid(), card_id=card_id,
        expected_card_revision=3, reason="drop", decision_id=uid(), claim_id=claimed["claim_id"],
        expected_claim_epoch=1, quiescence_evidence_id=uid())), "invalid_state", "drop active claimed Card")

    # Paused pure eligibility touches no tables and returns epic_paused.
    _, _, paused_card, _ = setup_card(executor, title="paused")
    paused_claim, _ = claim(executor, paused_card)
    conn = factory()
    try:
        paused_epic = scalar(conn, "SELECT epic_id FROM v28.cards WHERE card_id=%s", (paused_card,))
    finally:
        conn.rollback(); conn.close()
    ok(execute(executor, "epic_pause", request(EpicPauseRequest, request_key=uid(), epic_id=paused_epic,
        expected_epic_revision=3, reason="pause")), "pause eligibility epic")
    conn = factory()
    try:
        counts = (scalar(conn, "SELECT count(*) FROM v28.events"), scalar(conn, "SELECT count(*) FROM v28.command_receipts"))
    finally:
        conn.rollback(); conn.close()
    verifier_calls = []
    def paused_verifier(*args):
        verifier_calls.append(args)
        raise AssertionError("paused eligibility called workspace verifier")
    attestation = EligibilityAttestation(frozenset(), True, paused_verifier)
    eligibility_executor = production(eligibility_attestation=attestation).executor
    eligibility = ok(execute(eligibility_executor, "evaluate_dispatch", request(EvaluateDispatchRequest,
        card_id=paused_card, required_capabilities=[], workspace=Workspace(TEST_REPO_ID, "wt", "a"*40, "b"*40)),
        "agent-a"), "pure eligibility")
    check(eligibility["reason_code"] == "epic_paused" and eligibility["reservation_amount"] == 0,
          "paused eligibility")
    check(not verifier_calls, "paused fast path called verifier")
    conn = factory()
    try:
        check((scalar(conn, "SELECT count(*) FROM v28.events"), scalar(conn, "SELECT count(*) FROM v28.command_receipts")) == counts,
              "pure eligibility wrote state")
    finally:
        conn.rollback(); conn.close()

    # Missing quota policy is evaluated last by the pure predicate.  Earlier
    # access/Claim failures therefore retain their typed reason, while an
    # otherwise eligible Card reaches the verifier and then quota_exceeded.
    _, _, quota_card, _ = setup_card(executor, path="quota/" + uid(), title="quota")
    quota_claim, _ = claim(executor, quota_card)
    quota_verifier_calls = []
    def quota_verifier(*args):
        quota_verifier_calls.append(args)
        return True
    missing_policy = production(eligibility_attestation=EligibilityAttestation(
        frozenset(), True, quota_verifier)).executor
    non_owner = ok(execute(missing_policy, "evaluate_dispatch", request(EvaluateDispatchRequest,
        card_id=quota_card, required_capabilities=[], workspace=Workspace(TEST_REPO_ID, "wt", "a"*40, "b"*40)),
        "agent-b"), "non-owner missing quota")
    check(non_owner["reason_code"] == "permission_denied" and not quota_verifier_calls,
          "non-owner missing quota order")
    quota_decision = ok(execute(missing_policy, "evaluate_dispatch", request(EvaluateDispatchRequest,
        card_id=quota_card, required_capabilities=[], workspace=Workspace(TEST_REPO_ID, "wt", "a"*40, "b"*40)),
        "agent-a"), "missing quota policy")
    check(quota_decision["reason_code"] == "quota_exceeded" and quota_verifier_calls,
          "missing quota policy evaluated after workspace")
    conn = factory()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE v28.development_claims SET state='quiescing' WHERE claim_id=%s",
                        (quota_claim["claim_id"],))
        conn.commit()
    finally:
        conn.close()
    quiescing = ok(execute(missing_policy, "evaluate_dispatch", request(EvaluateDispatchRequest,
        card_id=quota_card, required_capabilities=[], workspace=Workspace(TEST_REPO_ID, "wt", "a"*40, "b"*40)),
        "agent-a"), "quiescing missing quota")
    check(quiescing["reason_code"] == "stale_epoch", "quiescing missing quota order")

    _, _, eligible_card, _ = setup_card(executor, path="eligible/" + uid(), title="eligible")
    claim(executor, eligible_card)
    conn = factory()
    try:
        with conn.cursor() as cur:
            cur.execute("""INSERT INTO v28.quota_policies(epic_id,limit_units)
                SELECT epic_id,10 FROM v28.cards WHERE card_id=%s""", (eligible_card,))
        conn.commit()
    finally:
        conn.close()
    from psycopg2.extensions import TRANSACTION_STATUS_IDLE
    def idle_verifier(*args):
        verifier_calls.append(args)
        return opened_connections[-1].inner.get_transaction_status() == TRANSACTION_STATUS_IDLE
    with_policy = production(eligibility_attestation=EligibilityAttestation(
        frozenset(), True, idle_verifier)).executor
    eligible = ok(execute(with_policy, "evaluate_dispatch", request(EvaluateDispatchRequest,
        card_id=eligible_card, required_capabilities=[], workspace=Workspace(TEST_REPO_ID, "wt", "a"*40, "b"*40)),
        "agent-a"), "eligible pure decision")
    check(eligible["eligible"] is True and verifier_calls, "workspace verifier outside transaction")

    # Concurrent claim: one live Claim, one PathClaim set and one successful event/receipt set.
    _, _, race_card, _ = setup_card(executor, path="race/" + uid(), title="race")
    barrier = threading.Barrier(2)
    outcomes = []
    def racer(agent):
        local = production().executor
        value = request(CardClaimRequest, request_key=uid(), card_id=race_card,
                        expected_card_revision=2, claim_id=uid(), owner_agent=agent, lease_ms=60000)
        barrier.wait()
        outcomes.append((agent, local.execute("card_claim", value, ctx(agent))))
    threads = [threading.Thread(target=racer, args=(agent,)) for agent in ("agent-a", "agent-b")]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    check(sum(item[1].envelope.ok for item in outcomes) == 1, "claim race winner count")
    loser = next(item[1] for item in outcomes if not item[1].envelope.ok)
    error(loser, "card_claimed", "claim race loser")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.development_claims WHERE card_id=%s AND state='active'", (race_card,)) == 1,
              "one live claim")
        check(scalar(conn, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (race_card,)) == 1,
              "one path claim")
        check(scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s AND event_kind='card_claim'", (race_card,)) == 1,
              "one claim event")
        check(scalar(conn, "SELECT count(*) FROM v28.command_receipts WHERE verb='card_claim' AND response->'result'->>'card_id'=%s AND response->>'ok'='true'", (race_card,)) == 1,
              "one successful claim receipt")
    finally:
        conn.rollback(); conn.close()

    # Same-key waiter: first pauses after inserting its uncommitted receipt and
    # holds the advisory lock; waiter must reread after lock and replay.
    waiter_epic = uid()
    entered, release = threading.Event(), threading.Event()
    def pause_before_commit(): entered.set(); release.wait(10)
    slow = production(before_commit=pause_before_commit).executor
    waiter = production().executor
    waiter_value = request(EpicOpenRequest, request_key=uid(), epic_id=waiter_epic,
                           title="waiter", scope={}, non_goals=[], acceptance_policy=AcceptancePolicy(False))
    results = []
    t1 = threading.Thread(target=lambda: results.append(slow.execute("epic_open", waiter_value, ctx("coordinator"))))
    t1.start(); check(entered.wait(10), "first receipt transaction did not reach commit")
    t2 = threading.Thread(target=lambda: results.append(waiter.execute("epic_open", waiter_value, ctx("coordinator"))))
    t2.start(); release.set(); t1.join(); t2.join()
    check(len(results) == 2 and all(item.envelope.ok for item in results), "same-key waiter results")
    check(sorted(item.envelope.disposition for item in results) == ["committed", "replay"], "waiter locked replay")

    # Force the unique-receipt recovery path by bypassing only the advisory
    # lock.  Both transactions pass lookup and finish distinct domain writes;
    # the loser must roll back to its savepoint and reread the winning row.
    race_epics = [uid(), uid()]
    for epic in race_epics:
        ok(execute(executor, "epic_open", request(EpicOpenRequest, request_key=uid(), epic_id=epic,
            title="receipt race", scope={}, non_goals=[], acceptance_policy=AcceptancePolicy(False))),
           "receipt race setup")
    receipt_barrier = threading.Barrier(2)
    class NoAdvisoryRepository(Repository):
        def lock_receipt(self, principal, request_key):
            return None
        def insert_command_receipt(self, *args, **kwargs):
            receipt_barrier.wait(10)
            return super().insert_command_receipt(*args, **kwargs)
    race_key = uid()
    race_results = []
    def receipt_racer(epic):
        local = production(repository_factory=NoAdvisoryRepository).executor
        value = request(EpicPauseRequest, request_key=race_key, epic_id=epic,
                        expected_epic_revision=1, reason="race")
        race_results.append((epic, local.execute("epic_pause", value, ctx("coordinator"))))
    threads = [threading.Thread(target=receipt_racer, args=(epic,)) for epic in race_epics]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    check(sum(item[1].envelope.ok for item in race_results) == 1, "receipt race winner count")
    loser_epic, loser_result = next(item for item in race_results if not item[1].envelope.ok)
    error(loser_result, "request_key_conflict", "unique receipt conflict")
    conn = factory()
    try:
        check(scalar(conn, "SELECT status FROM v28.epics WHERE epic_id=%s", (loser_epic,)) == "active",
              "losing receipt mutation survived savepoint rollback")
        check(scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s AND event_kind='epic_pause'", (loser_epic,)) == 0,
              "losing receipt event survived")
        check(scalar(conn, "SELECT count(*) FROM v28.command_receipts WHERE principal=%s AND request_key=%s",
                     (identities["subject-coordinator"].principal, race_key)) == 1, "winning receipt reread")
    finally:
        conn.rollback(); conn.close()

    # Crash before commit leaves no partial Epic/event/receipt; same key retries.
    crash_epic = uid()
    crash_value = request(EpicOpenRequest, request_key=uid(), epic_id=crash_epic,
                          title="crash", scope={}, non_goals=[], acceptance_policy=AcceptancePolicy(False))
    crash = production(before_commit=lambda: (_ for _ in ()).throw(RuntimeError("crash"))).executor
    error(crash.execute("epic_open", crash_value, ctx("coordinator")), "unknown", "crash window")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.epics WHERE epic_id=%s", (crash_epic,)) == 0, "crash partial epic")
        check(scalar(conn, "SELECT count(*) FROM v28.command_receipts WHERE request_key=%s", (crash_value["request_key"],)) == 0,
              "crash partial receipt")
    finally:
        conn.rollback(); conn.close()
    ok(execute(executor, "epic_open", crash_value), "same-key crash retry")

    # Commit succeeds but its ACK is lost.  The caller sees unknown; a same-key
    # retry must replay the durable receipt rather than repeat domain effects.
    ack_epic = uid()
    ack_value = request(EpicOpenRequest, request_key=uid(), epic_id=ack_epic,
                        title="ack lost", scope={}, non_goals=[], acceptance_policy=AcceptancePolicy(False))
    ack_lost = production(after_commit=lambda: (_ for _ in ()).throw(RuntimeError("ack lost"))).executor
    error(ack_lost.execute("epic_open", ack_value, ctx("coordinator")), "unknown", "ambiguous commit")
    replay_ack = execute(executor, "epic_open", ack_value)
    check(replay_ack.envelope.ok and replay_ack.envelope.disposition == "replay", "ambiguous commit same-key replay")
    conn = factory()
    try:
        check(scalar(conn, "SELECT count(*) FROM v28.epics WHERE epic_id=%s", (ack_epic,)) == 1,
              "ambiguous commit domain row count")
        check(scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (ack_epic,)) == 1,
              "ambiguous commit duplicated event")
    finally:
        conn.rollback(); conn.close()

    # Seed a nonterminal intent as a storage fixture.  Release and releasing
    # block must preserve Card, Claim, paths, revision and domain events.
    _, _, debt_card, _ = setup_card(executor, path="debt/" + uid(), title="debt")
    debt_claim, _ = claim(executor, debt_card)
    conn = factory()
    try:
        with conn.cursor() as cur:
            cur.execute("SET CONSTRAINTS ALL DEFERRED")
            digest = hashlib.sha256(b"stored start").digest()
            cur.execute("INSERT INTO v28.artifact_blobs(artifact_hash,media_type,content,size_bytes) VALUES (%s,'application/json',%s,12)",
                        (digest, b"stored start"))
            dispatch, reservation, session = uid(), uid(), uid()
            cur.execute("""INSERT INTO v28.quota_reservations(reservation_id,epic_id,card_id,dispatch_id,state)
                VALUES (%s,(SELECT epic_id FROM v28.cards WHERE card_id=%s),%s,%s,'held')""",
                (reservation, debt_card, debt_card, dispatch))
            cur.execute("""INSERT INTO v28.dispatch_intents(dispatch_id,card_id,card_revision,claim_id,claim_epoch,
                kind,request_key,cancel_request_key,client_session_key,session_id,request_blob_hash,input_hash,
                reservation_id,owner_principal,state) VALUES (%s,%s,3,%s,1,
                'implementation',%s,%s,%s,%s,%s,%s,%s,%s,'submitted')""",
                (dispatch, debt_card, debt_claim["claim_id"], "v27:start", "v28:cancel:"+dispatch,
                 "v28:"+dispatch, session, digest, digest, reservation,
                 identities["subject-agent-a"].principal))
        conn.commit()
    finally:
        conn.close()
    def debt_snapshot():
        conn = factory()
        try:
            return (scalar(conn, "SELECT status||':'||revision FROM v28.cards WHERE card_id=%s", (debt_card,)),
                    scalar(conn, "SELECT state FROM v28.development_claims WHERE claim_id=%s", (debt_claim["claim_id"],)),
                    scalar(conn, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (debt_card,)),
                    scalar(conn, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (debt_card,)))
        finally:
            conn.rollback(); conn.close()
    before = debt_snapshot()
    error(execute(executor, "card_release", request(CardReleaseRequest, request_key=uid(), card_id=debt_card,
        expected_card_revision=3, claim_id=debt_claim["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=uid()), "agent-a"), "quiescence_required", "release active dispatch")
    check(debt_snapshot() == before, "release changed fenced state")
    error(execute(executor, "card_block", request(CardBlockRequest, request_key=uid(), card_id=debt_card,
        expected_card_revision=3, claim_id=debt_claim["claim_id"], expected_claim_epoch=1,
        reason="block", release_claim=True, quiescence_evidence_id=uid()), "agent-a"),
        "quiescence_required", "releasing block active dispatch")
    check(debt_snapshot() == before, "releasing block changed fenced state")

    # Two application principals may use the same request key independently.
    shared_key = uid()
    for agent in ("agent-a", "agent-b"):
        # Use separate already-authorized Cards; key identity is principal-scoped.
        _, _, independent_card, _ = setup_card(executor, path="independent/"+uid(), title=agent)
        ok(execute(executor, "card_claim", request(CardClaimRequest, request_key=shared_key,
            card_id=independent_card, expected_card_revision=2, claim_id=uid(), owner_agent=agent,
            lease_ms=1000), agent), "principal-scoped key")
    print(f"[passed] V28 M1 command/ownership/receipt/crash vectors; cases={CASES}")


def main():
    # Execute all migration cases through the storage entry point, including a
    # second independently OID-assigned fixture and injected DDL rollback.
    check(migration_gate.main() == 0, "migration gate returned nonzero")
    with server_helper_scope(), scratch_pg() as scratch:
        command_vectors(scratch)
    print(f"[passed] V28 M1 storage; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
