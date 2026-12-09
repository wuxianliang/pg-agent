#!/usr/bin/env python3
"""V28 M2+M3 dispatch, proof, Gate, settlement, lifecycle, CLI and export slice."""
from __future__ import annotations

import base64
import dataclasses
import hashlib
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope
from v27.adapters.v24_commands import ScopeResolutionError
from v27.session.models import ResponseEnvelope, Error
from v28.adapters.v27 import EndpointConfig
from v28.composition import compose_production
from v28.contracts import (
    AcceptanceCommand, AcceptancePolicy, ApprovalRef, Budget, CardClaimRequest,
    CardAcceptRequest, CardCreateRequest, CardReadyRequest, CardReleaseRequest, CardRejectRequest, CardSubmitRequest,
    Cursor, DispatchCancelRequest,
    DispatchCreateRequest, DispatchDriveRequest, DispatchFenceRequest, DispatchInput,
    DispatchObserveRequest, DispatchSettleRequest, DispatchStartRequest, DispatchSubmitRequest,
    EpicOpenRequest,
    EpicPauseRequest, EvaluateDispatchRequest, EvidenceInput, EvidenceAttachRequest,
    GateDefinitionCreateRequest, GateEvaluateRequest, GateRef,
    PathSpec, PredicateSpec, QuotaSetPolicyRequest, Observation, Snapshot, SpecApproveRequest, SpecRevisionCreateRequest, StartConfig,
    StartMessage, Workspace,
)
from v28.control.commands import BUILTIN_GATE_EVALUATOR_DIGEST
from v28.control.eligibility import EligibilityAttestation
from v28.control.ownership import AuthenticatedContext, ApplicationIdentity, StaticPrincipalRegistry
from v28.tests.harness import enable_scratch_proof_authority, n1_harness, scratch_pg

CASES = 0
REPO = str(uuid.uuid4())
ENDPOINT = "fixture-endpoint"
CATALOG = {"tools": []}
BUDGET = Budget(64, 4000, 0, 60000)
INPUT = DispatchInput((StartMessage("user", "implement"),))
WORKSPACE = Workspace(REPO, "fixture-worktree", "a" * 40, "b" * 40)


def check(value, message):
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(message)


def uid():
    return str(uuid.uuid4())


def ctx(agent):
    return AuthenticatedContext("subject-" + agent, agent)


def req(cls, **values):
    return cls(**values).to_mapping()


def scalar(scratch, statement, params=()):
    connection = scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute(statement, params)
            return cur.fetchone()[0]
    finally:
        connection.rollback()
        connection.close()


def seed_operator_evidence(s, card):
    evidence_id = uid()
    connection = s.scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute("""INSERT INTO v28.evidence_refs
                (evidence_id,epic_id,card_id,card_revision,spec_revision_id,kind,
                 artifact_hash,external_uri,producer_principal,producer_agent)
                VALUES (%s,%s,%s,4,%s,'review',decode(%s,'hex'),%s,%s,'coordinator')""",
                (evidence_id, card["epic"], card["card"], card["spec"],
                 hashlib.sha256(b"operator evidence").hexdigest(), "trusted://operator/" + evidence_id,
                 s.identities["subject-coordinator"].principal))
        connection.commit()
    finally:
        connection.close()
    return evidence_id


def revision_of(s, card_id):
    return int(scalar(s.scratch, "SELECT revision FROM v28.cards WHERE card_id=%s", (card_id,)))


def review_evidence(s, card, revision=None, claim_id=None, epoch=1):
    from v28.contracts import EvidenceInput
    claim_id = card["claim"]["claim_id"] if claim_id is None else claim_id
    revision = revision_of(s, card["card"]) if revision is None else revision
    evidence_id = uid()
    result = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(evidence_id, card["card"], "review", hashlib.sha256(b"review").hexdigest(),
        None, "trusted://review/" + evidence_id, None, None, None, None, None, None, None, None,
        None, None, None), expected_card_revision=revision,
        claim_id=claim_id, expected_claim_epoch=epoch if claim_id is not None else None))
    ok(result, "review evidence")
    return evidence_id


def command_evidence(s, card, revision, exit_code):
    from v28.contracts import AcceptanceCommand, EvidenceAttachRequest, EvidenceInput
    from v28.control.gates import command_digest
    evidence_id = uid()
    output = f"exit={exit_code}".encode()
    value = EvidenceInput(
        evidence_id=evidence_id, card_id=card["card"], kind="command",
        artifact_hash=hashlib.sha256(output).hexdigest(), artifact_blob_hash=None,
        external_uri="trusted://command/" + evidence_id, producer_dispatch_id=None,
        producer_run_id=None, producer_effect_id=None,
        command_digest=command_digest(AcceptanceCommand(("python", "-m", "unittest"))),
        worktree_ref=REPO, base_commit=WORKSPACE.base_commit, head_commit=WORKSPACE.head_commit,
        exit_code=exit_code, output_hash=hashlib.sha256(output).hexdigest(),
        git_head=WORKSPACE.head_commit, quiescence_payload=None)
    result = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=value, expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1))
    ok(result, "command evidence")
    return evidence_id


def submit_review(s, card, revision=None):
    from v28.contracts import CardSubmitRequest
    revision = revision_of(s, card["card"]) if revision is None else revision
    evidence_id = review_evidence(s, card, revision)
    result = s.execute("card_submit", req(CardSubmitRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        evidence_ids=[evidence_id]))
    ok(result, "card submit")
    return revision + 1, evidence_id


def quiescence_evidence(s, card, revision, records, *, claim_id=None, epoch=1,
                        transfer_id=None, producer_agent="coordinator"):
    from v28.contracts import EvidenceAttachRequest, EvidenceInput
    from v28.control.quiescence import payload_for_records
    claim_id = card["claim"]["claim_id"] if claim_id is None else claim_id
    issued = scalar(s.scratch, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')")
    payload = payload_for_records(card_id=card["card"], card_revision=revision,
        claim_id=claim_id, claim_epoch=epoch, transfer_id=transfer_id, records=records,
        producer_principal=s.identities["subject-" + producer_agent].principal,
        producer_agent=producer_agent, issued_at=issued)
    evidence_id = uid()
    result = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(evidence_id, card["card"], "quiescence", payload.content_hash,
        payload.content_hash, None, None, None, None, None, None, None, None, None, None,
        None, payload), expected_card_revision=revision, claim_id=None, expected_claim_epoch=None),
        producer_agent)
    ok(result, "quiescence evidence")
    return evidence_id, payload


def gate_result(s, card, revision, evidence_ids=(), workspace=None):
    from v28.contracts import GateEvaluateRequest
    result_id = uid()
    result = s.execute("gate_evaluate", req(GateEvaluateRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision,
        gate=GateRef(card["gate"], 1), workspace=workspace or WORKSPACE,
        gate_result_id=result_id, ordered_evidence_ids=list(evidence_ids)), "coordinator")
    ok(result, "gate evaluate")
    return result_id, result.envelope.result


def recomposed_slice(s, label, **options):
    fresh = Slice(s.scratch, s.n1, label)
    fresh.identities = s.identities
    fresh.registry = s.registry
    def factory():
        connection = s.scratch.connect(service=True)
        fresh.connections.append(connection)
        return connection
    fresh.composition = fresh.compose(factory, **options)
    fresh.service = fresh.composition.dispatch_service
    fresh.executor = fresh.composition.executor
    if fresh.composition.export_service is not None:
        fresh.composition.export_service.internal_capability = fresh.executor.internal_authority
    return fresh


def acceptance_candidate(s, card=None):
    card = s.card() if card is None else card
    created, row = executed_dispatch(s, card)
    settle_dispatch(s, created, row)
    revision, _review = submit_review(s, card)
    authority = enable_scratch_proof_authority(s.executor, s.scratch, s.n1)
    record = authority.issue(s.executor, dispatch_id=created["dispatch_id"],
        card_revision=revision, claim_id=card["claim"]["claim_id"], claim_epoch=1)
    evidence_id, _payload = quiescence_evidence(s, card, revision, [record])
    gate_id, _gate = gate_result(s, card, revision)
    return {"card": card, "created": created, "row": row, "revision": revision,
            "record": record, "evidence": evidence_id, "gate": gate_id,
            "authority": authority}


def executed_dispatch(s, card):
    created = ok(s.create(card), "executed dispatch create")
    submitted = ok(s.submit(created), "executed dispatch submit")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start(submitted), "executed dispatch start")
    row = s.row(created["dispatch_id"])
    check(row["state"] == "observed", "executed fixture observed")
    return created, row


def settle_dispatch(s, created, row, usage="spent", fence=None, epoch=1):
    result = s.execute("dispatch_settle", req(DispatchSettleRequest, request_key=uid(),
        dispatch_id=created["dispatch_id"],
        expected_dispatch_owner_fence=s.fence(created["dispatch_id"]) if fence is None else fence,
        expected_claim_epoch=epoch, terminal_evidence_id=None, usage=usage), "coordinator")
    ok(result, "dispatch settle")
    return result.envelope.result


def code(result):
    return None if result.envelope.error is None else result.envelope.error.to_mapping()["code"]


def ok(result, label):
    check(result.envelope.ok, f"{label}: {result.envelope}")
    return result.envelope.result


class SimulatedCrash(BaseException):
    pass


class FaultAPI:
    """Fault injection around the real N1 API; never a second executor."""
    def __init__(self, api):
        self.api = api
        self.start_calls = 0
        self.cancel_calls = 0
        self.drive_calls = 0
        self.drive_kwargs = []
        self.cancel_requests = []
        self.start_fault = None
        self.drive_fault = None
        self.cancel_response = None
        self.fail_poll = False
        self.redirect_poll = False
        self.bump_generation_on_drive = False
        self.fail_after_cancel = False
        self.redirect_after_cancel = False

    def __getattr__(self, name):
        return getattr(self.api, name)

    def start(self, request):
        self.start_calls += 1
        if self.start_fault == "before":
            raise SimulatedCrash("pre-call")
        if self.start_fault == "no_send":
            raise ScopeResolutionError("config_unknown")
        if self.start_fault == "timeout":
            raise TimeoutError("timeout")
        response = self.api.start(request)
        if self.start_fault == "after":
            raise SimulatedCrash("post-call")
        if self.start_fault == "invalid":
            return ResponseEnvelope(1, False, "invalid", response.session_id, None, None,
                                    error=Error("invalid_args", False))
        return response

    def recover_session(self, principal, session_id, **kwargs):
        if kwargs.get("drive"):
            self.drive_calls += 1
            self.drive_kwargs.append(dict(kwargs))
            if self.drive_fault == "before":
                raise SimulatedCrash("pre-drive")
            if self.bump_generation_on_drive:
                from v27.session.models import SteerRequest
                binding = self.api.queries.resolve_session(principal, session_id)
                self.api.steer(principal, SteerRequest(
                    session_id=session_id, instruction="authorized fixture control",
                    expected_run_id=str(binding.current_run_id),
                    expected_generation=int(binding.run["driving_generation"]),
                    successor_input={"messages": [{"role": "user", "content": "continue"}]},
                    successor_budget=BUDGET.to_mapping(), request_key="v27-bump-" + uid()))
        result = self.api.recover_session(principal, session_id, **kwargs)
        if kwargs.get("drive") and self.drive_fault == "after":
            raise SimulatedCrash("post-drive")
        return result

    def poll(self, principal, request):
        if self.fail_poll:
            raise TimeoutError("poll failed")
        response = self.api.poll(principal, request)
        if self.redirect_poll:
            return dataclasses.replace(response, run_id=uid(), binding_generation=2,
                                       snapshot=None, cursor=None)
        return response

    def wait(self, principal, request):
        return self.api.wait(principal, request)

    def cancel(self, principal, request):
        self.cancel_calls += 1
        self.cancel_requests.append(request)
        self.fail_poll = self.fail_after_cancel
        self.redirect_poll = self.redirect_after_cancel
        if self.cancel_response is not None:
            return self.cancel_response
        return self.api.cancel(principal, request)


class Slice:
    def __init__(self, scratch, n1, label, owner_registry=None):
        self.scratch, self.n1, self.label = scratch, n1, label
        self.owner_registry = {} if owner_registry is None else owner_registry
        self.api = FaultAPI(n1.api)
        self.identities = {
            "subject-coordinator": ApplicationIdentity(uid(), "coordinator", {"coordinator"}, may_assign_agents=True),
            "subject-admin": ApplicationIdentity(uid(), "admin", {"admin"}),
            "subject-agent-a": ApplicationIdentity(uid(), "agent", {"agent-a"}),
            "subject-agent-b": ApplicationIdentity(uid(), "agent", {"agent-b"}),
        }
        self.registry = StaticPrincipalRegistry(self.identities)
        self.connections = []
        def factory():
            connection = scratch.connect(service=True)
            self.connections.append(connection)
            return connection
        self.composition = self.compose(factory)
        self.service = self.composition.dispatch_service
        self.executor = self.composition.executor

    def compose(self, factory, **options):
        return compose_production(
            factory, self.registry, expected_major=self.scratch.major,
            login_allowlist={self.scratch.login: ("v28_service",)},
            service_login=self.scratch.login, session_api=self.api,
            endpoint_configs={ENDPOINT: EndpointConfig(ENDPOINT, self.n1.scope_id, None, CATALOG)},
            principal_map={self.identities["subject-agent-a"].principal: self.n1.principal,
                           self.identities["subject-agent-b"].principal: self.n1.principal},
            runtime_owner_registry=self.owner_registry,
            eligibility_attestation=EligibilityAttestation(frozenset(), True, lambda *args: True),
            **options)

    def execute(self, verb, value, agent="agent-a"):
        return self.service.execute(verb, value, ctx(agent))

    def card(self, path=None, predicate=None):
        path = path or "m2/" + uid()
        epic, spec, card, gate = uid(), uid(), uid(), uid()
        ok(self.execute("epic_open", req(EpicOpenRequest, request_key=uid(), epic_id=epic,
            title="Epic", scope={}, non_goals=[], acceptance_policy=AcceptancePolicy(False)),
            "coordinator"), "epic")
        brief = b"v28 M2 brief"
        ok(self.execute("spec_revision_create", req(SpecRevisionCreateRequest, request_key=uid(),
            epic_id=epic, expected_epic_revision=1, spec_revision_id=spec,
            parent_revision_id=None, brief_bytes_base64=base64.b64encode(brief).decode(),
            media_type="text/plain", git_uri=None, git_commit=None), "coordinator"), "spec")
        ok(self.execute("spec_approve", req(SpecApproveRequest, request_key=uid(), epic_id=epic,
            expected_epic_revision=2, spec_revision_id=spec,
            approval_ref=ApprovalRef("trusted://review", hashlib.sha256(brief).hexdigest(), None),
            review_evidence_ids=[]), "admin"), "approve")
        ok(self.execute("gate_definition_create", req(GateDefinitionCreateRequest, request_key=uid(),
            gate_definition_id=gate, version=1, expected_previous_version=None,
            predicate_spec=predicate or PredicateSpec((), False), evaluator_digest=BUILTIN_GATE_EVALUATOR_DIGEST),
            "coordinator"), "gate")
        ok(self.execute("card_create", req(CardCreateRequest, request_key=uid(), card_id=card,
            epic_id=epic, expected_epic_revision=3, spec_revision_id=spec, title="Card",
            stage="implementation", lane="default", kind="implementation", severity="normal",
            priority=0, acceptance_commands=[AcceptanceCommand(("python", "-m", "unittest"))],
            owns_paths=[PathSpec(REPO, path, "prefix")], required_gates=[GateRef(gate, 1)]),
            "coordinator"), "card")
        ok(self.execute("card_ready", req(CardReadyRequest, request_key=uid(), card_id=card,
            expected_card_revision=1), "coordinator"), "ready")
        claim = ok(self.execute("card_claim", req(CardClaimRequest, request_key=uid(), card_id=card,
            expected_card_revision=2, claim_id=uid(), owner_agent="agent-a", lease_ms=60000)),
            "claim")
        return {"epic": epic, "spec": spec, "card": card, "gate": gate, "claim": claim,
                "revision": 3, "path": path}

    def quota(self, card):
        if scalar(self.scratch, "SELECT count(*) FROM v28.quota_policies WHERE epic_id=%s", (card["epic"],)):
            return
        ok(self.execute("quota_set_policy", req(QuotaSetPolicyRequest,
            request_key=uid(), epic_id=card["epic"], expected_epic_revision=3,
            expected_quota_version=None, limit_units=20), "admin"), "quota")

    def create(self, card, key=None, agent="agent-a", **patch):
        self.quota(card)
        values = dict(request_key=key or uid(), dispatch_id=uid(), card_id=card["card"],
            claim_id=card["claim"]["claim_id"], expected_card_revision=card["revision"],
            expected_claim_epoch=1, expected_epic_revision=3, workspace=WORKSPACE,
            required_capabilities=[], start=StartConfig(ENDPOINT, INPUT, BUDGET, CATALOG),
            request_key_v27="v27-start-" + uid())
        values.update(patch)
        return self.execute("dispatch_create", req(DispatchCreateRequest, **values), agent)

    def submit(self, created):
        return self.execute("dispatch_submit", req(DispatchSubmitRequest, request_key=uid(),
            dispatch_id=created["dispatch_id"], expected_dispatch_owner_fence=created["owner_fence"]))

    def start(self, submitted, key=None):
        return self.execute("dispatch_start", req(DispatchStartRequest, request_key=key or uid(),
            dispatch_id=submitted["dispatch_id"], expected_dispatch_owner_fence=submitted["owner_fence"]))

    def drive(self, dispatch_id, fence, key=None):
        return self.execute("dispatch_drive", req(DispatchDriveRequest, request_key=key or uid(),
            dispatch_id=dispatch_id, expected_dispatch_owner_fence=fence))

    def cancel(self, dispatch_id, fence, key=None):
        return self.execute("dispatch_cancel", req(DispatchCancelRequest, request_key=key or uid(),
            dispatch_id=dispatch_id, expected_dispatch_owner_fence=fence))

    def fence(self, dispatch_id):
        return int(scalar(self.scratch, "SELECT owner_fence FROM v28.dispatch_intents WHERE dispatch_id=%s",
                          (dispatch_id,)))

    def row(self, dispatch_id):
        connection = self.scratch.connect(service=True)
        try:
            with connection.cursor() as cur:
                cur.execute("SELECT * FROM v28.dispatch_intents WHERE dispatch_id=%s", (dispatch_id,))
                return {c.name: v for c, v in zip(cur.description, cur.fetchone())}
        finally:
            connection.rollback(); connection.close()

    def observation(self, dispatch_id, cursor=None, timeout=0):
        value = {"dispatch_id": dispatch_id, "cursor": None if cursor is None else cursor.to_mapping(),
                 "wait_timeout_ms": timeout}
        return self.execute("dispatch_observe", value)


def active_script():
    return [{"kind": "plain", "text": "one"} for _ in range(18)] + [{"kind": "final", "text": "done"}]


def arm_active(s, plains=18):
    s.n1.model.script = [{"kind": "plain", "text": "partial"} for _ in range(plains)]
    s.n1.model.script.append({"kind": "final", "text": "done"})


def test_concurrent_create(s):
    card = s.card()
    s.quota(card)
    barrier = threading.Barrier(2)
    results = []
    def racer():
        barrier.wait()
        results.append(s.create(card))
    threads = [threading.Thread(target=racer) for _ in range(2)]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    check(sum(item.envelope.ok for item in results) == 1, f"concurrent create one winner: {results}")
    check(any(code(item) == "dispatch_active" for item in results), f"concurrent create loser dispatch_active: {results}")
    created = ok(next(item for item in results if item.envelope.ok), "create")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_intents WHERE card_id=%s", (card["card"],)) == 1,
          "one intent")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE kind='hold'") == 1, "one hold effect")
    submitted = ok(s.submit(created), "submit")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start(submitted), "start")
    check(s.api.start_calls == 1, "exactly one V27 start")
    print("[passed] concurrent_create")


def test_create_submit_crash(s):
    card = s.card()
    s.quota(card)
    slow = Slice(s.scratch, s.n1, s.label + "-create-crash")
    slow.identities = s.identities
    slow.registry = s.registry
    # Rebuild with an ACK-loss hook while sharing the same injected N1 owner.
    def factory():
        connection = s.scratch.connect(service=True)
        slow.connections.append(connection)
        return connection
    slow.composition = slow.compose(factory, after_commit=lambda: (_ for _ in ()).throw(RuntimeError("ack")))
    from v28.control.dispatch import DispatchService
    slow.service = DispatchService(slow.composition.executor, slow.registry,
        slow.composition.dispatch_service.adapter, factory, slow.composition.repository_factory)
    slow.executor = slow.composition.executor
    result = slow.create(card)
    calls_before = s.api.start_calls
    check(code(result) == "unknown", f"create ACK loss unknown: {result}")
    created_id = scalar(s.scratch, "SELECT dispatch_id FROM v28.dispatch_intents WHERE card_id=%s", (card["card"],))
    created = {"dispatch_id": created_id, "owner_fence": s.fence(created_id)}
    check(s.row(created_id)["state"] == "created", "created durable after ACK loss")
    check(s.api.start_calls == calls_before, "create crash zero calls")
    # Recovery/scan sends nothing and does not invent a permit.
    scan = s.execute("dispatch_scan", {"after": None, "limit": 128}, "coordinator")
    check(ok(scan, "scan")["items"], "PG scan sees created intent")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 0, "submit crash no permit")
    submitted = ok(s.submit(created), "explicit submit")
    check(submitted["state"] == "submitting", "submitting after explicit submit")
    check(s.api.start_calls == calls_before, "recovery sends nothing")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start(submitted), "first start after submit")
    # Submit ACK loss is equally durable: same-key replay discovers submitting,
    # while a different key still cannot invent a start attempt.
    card2 = s.card()
    s.quota(card2)
    created2 = ok(s.create(card2), "create2")
    submit_key = uid()
    submit_value = req(DispatchSubmitRequest, request_key=submit_key,
                       dispatch_id=created2["dispatch_id"],
                       expected_dispatch_owner_fence=created2["owner_fence"])
    original_after_commit = s.executor._after_commit
    s.executor._after_commit = lambda: (_ for _ in ()).throw(RuntimeError("submit ack lost"))
    try:
        lost = s.execute("dispatch_submit", submit_value)
    finally:
        s.executor._after_commit = original_after_commit
    check(code(lost) == "unknown", "submit post-commit ACK loss unknown")
    check(s.row(created2["dispatch_id"])["state"] == "submitting", "submit crash preserves submitting")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (created2["dispatch_id"],)) == 0, "submit crash no permit")
    check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                 (created2["dispatch_id"],)) == "held", "submit crash quota held")
    replay_submit = s.execute("dispatch_submit", submit_value)
    check(replay_submit.envelope.ok and replay_submit.envelope.disposition == "replay",
          "submit same-key replay after ACK loss")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start({"dispatch_id": created2["dispatch_id"],
                "owner_fence": s.fence(created2["dispatch_id"])}), "first start after submit crash")
    print("[passed] create_submit_crash")


def test_start_crash_and_provenance(s):
    for fault in ("before", "after", "invalid", "timeout"):
        card = s.card()
        created = ok(s.create(card), "create")
        submitted = ok(s.submit(created), "submit")
        s.n1.model.script.append({"kind": "final", "text": "done"})
        s.api.start_fault = fault
        start_key = uid()
        start_value = req(DispatchStartRequest, request_key=start_key, dispatch_id=created["dispatch_id"],
                          expected_dispatch_owner_fence=submitted["owner_fence"])
        try:
            s.execute("dispatch_start", start_value)
        except SimulatedCrash:
            pass
        s.api.start_fault = None
        attempts = scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                          (created["dispatch_id"],))
        check(attempts == 1, fault + " one durable attempt")
        calls = s.api.start_calls
        replay = s.execute("dispatch_start", start_value)
        check(replay.envelope.ok and replay.envelope.disposition == "replay", fault + " same-key replay")
        check(s.api.start_calls == calls, fault + " replay/no automatic resend")
        if fault == "before":
            check(code(s.observation(created["dispatch_id"])) == "session_missing", "absent binding stays missing")
        check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                     (created["dispatch_id"],)) == "held", fault + " quota held")
        check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                     (created["dispatch_id"],)) == 0, fault + " no terminal receipt")
    # Pre-result-commit crash: external start completed, internal write rolled back.
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    original_handler = s.executor.internal_handler
    def crash_handler(*args):
        raise SimulatedCrash("pre-result-commit")
    s.executor.internal_handler = crash_handler
    try:
        s.start(submitted)
    except SimulatedCrash:
        pass
    finally:
        s.executor.internal_handler = original_handler
    check(scalar(s.scratch, "SELECT state FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == "permitted", "pre-result crash permit retained")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 0, "pre-result crash no receipt")
    # Trusted internal provenance: wrong attempt/fence/session cannot terminate.
    attempt = scalar(s.scratch, "SELECT attempt_id FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                     (created["dispatch_id"],))
    observation = ok(s.observation(created["dispatch_id"]), "observe")
    from v28.contracts import AdapterOutcome, Observation
    obs = Observation.from_mapping(observation)
    bad_attempt = uid()
    outcome = AdapterOutcome(kind="observed", response=None, observed=obs,
                             reason=None, code=None, basis=None).to_mapping()
    try:
        s.executor.execute_internal("dispatch_start_result", {
            "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": bad_attempt,
            "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]), "outcome": outcome}, object())
    except Exception as exc:
        check(type(exc).__name__ == "AuthorizationError", "wrong capability rejected")
    else:
        raise AssertionError("wrong capability accepted")
    internal = s.executor.execute_internal("dispatch_start_result", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": bad_attempt,
        "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]), "outcome": outcome}, s.service)
    check(not internal.envelope.ok, "wrong internal attempt rejected")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 0, "wrong provenance no terminal write")
    from v28.control.commands import InvocationCapability
    foreign = InvocationCapability(created["dispatch_id"], attempt, "start",
                                   s.fence(created["dispatch_id"]), "foreign-incarnation")
    wrong_incarnation = s.executor.execute_internal("dispatch_start_result", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": attempt,
        "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]), "outcome": outcome}, foreign)
    check(not wrong_incarnation.envelope.ok, "wrong incarnation rejected")
    wrong_fence = s.executor.execute_internal("dispatch_start_result", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": attempt,
        "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]) + 1, "outcome": outcome}, s.service)
    check(not wrong_fence.envelope.ok, "wrong fence rejected")
    wrong_session_id = uid()
    wrong_session = dataclasses.replace(
        obs, session_id=wrong_session_id,
        cursor=dataclasses.replace(obs.cursor, session_id=wrong_session_id))
    wrong_session_outcome = AdapterOutcome(kind="observed", response=None, observed=wrong_session,
                                           reason=None, code=None, basis=None).to_mapping()
    wrong_session_result = s.executor.execute_internal("dispatch_start_result", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": attempt,
        "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]),
        "outcome": wrong_session_outcome}, s.service)
    check(not wrong_session_result.envelope.ok, "wrong session observation rejected")
    wrong_dispatch = dataclasses.replace(obs, dispatch_id=uid())
    wrong_dispatch_outcome = AdapterOutcome(kind="observed", response=None, observed=wrong_dispatch,
                                            reason=None, code=None, basis=None).to_mapping()
    wrong_dispatch_result = s.executor.execute_internal("dispatch_start_result", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": attempt,
        "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]),
        "outcome": wrong_dispatch_outcome}, s.service)
    check(not wrong_dispatch_result.envelope.ok, "wrong dispatch observation rejected")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 0, "all wrong provenance preserves no terminal write")
    # Public result submission is not an internal route.
    public = s.execute("dispatch_start_result", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"], "attempt_id": attempt,
        "expected_dispatch_owner_fence": s.fence(created["dispatch_id"]), "outcome": outcome})
    check(code(public) == "invalid_args", "public internal verb rejected")
    # Normal terminal start has both events and one receipt.
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start(submitted), "terminal start")
    row = s.row(created["dispatch_id"])
    check(row["state"] == "observed", f"terminal start observed: {row}")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 1, "one terminal receipt")
    events = scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s AND event_kind='dispatch_submitted'",
                    (created["dispatch_id"],))
    check(events == 1, "dispatch_submitted event")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s AND event_kind='dispatch_observed'",
                 (created["dispatch_id"],)) == 1, "dispatch_observed event")
    print("[passed] start_crash_and_internal_provenance")


def test_definitive_no_send(s):
    card = s.card()
    bad = s.create(card, start=StartConfig("wrong-endpoint", INPUT, BUDGET, CATALOG))
    check(code(bad) == "config_unknown", "preflight config_unknown")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_intents WHERE card_id=%s",
                 (card["card"],)) == 0, "preflight no intent")
    created = ok(s.create(card), "corrected create")
    submitted = ok(s.submit(created), "submit")
    s.api.start_fault = "no_send"
    start_key = uid()
    start_value = req(DispatchStartRequest, request_key=start_key, dispatch_id=created["dispatch_id"],
                      expected_dispatch_owner_fence=submitted["owner_fence"])
    ok(s.execute("dispatch_start", start_value), "definitive no-send permit")
    s.api.start_fault = None
    row = s.row(created["dispatch_id"])
    check(scalar(s.scratch, "SELECT count(*) FROM v28.command_receipts WHERE verb='dispatch_start_result' AND request_key LIKE %s",
                 (f"v28:dispatch:{created['dispatch_id']}:%",)) >= 1, "internal result receipt")
    check(row["state"] == "cancelled" and row["run_id"] is None and row["binding_generation"] is None,
          f"definitive no-send cancelled null identity: {row}")
    check(scalar(s.scratch, "SELECT state||':'||result_code FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == "recorded:not_sent", "recorded not_sent")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE reservation_id=%s AND kind='release'",
                 (row["reservation_id"],)) == 1, "exactly one release")
    receipt = scalar(s.scratch, "SELECT disposition FROM v28.execution_receipts WHERE dispatch_id=%s",
                     (created["dispatch_id"],))
    check(receipt == "known_not_sent", "null no-send receipt")
    calls = s.api.start_calls
    replay = s.execute("dispatch_start", start_value)
    check(replay.envelope.ok and replay.envelope.disposition == "replay", "same-key start replay")
    check(code(s.start(submitted)) in {"invalid_state", "stale_owner_fence"}, "second start key cannot invoke")
    check(s.api.start_calls == calls, "no second start")
    # Fresh admission gets a distinct deterministic session and hold.
    card2 = s.card()
    created2 = ok(s.create(card2), "new intent")
    check(created2["session_id"] != created["session_id"], "new deterministic session")
    check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                 (created2["dispatch_id"],)) == "held", "new hold")
    print("[passed] definitive_start_no_send")


def test_pg_no_send_proof_release(s):
    from v28.contracts import DebtProofRecordRequest
    from v28.control.quiescence import decode_debt_record, payload_for_records
    card = s.card()
    created = ok(s.create(card), "proof create")
    submitted = ok(s.submit(created), "proof submit")
    s.api.start_fault = "no_send"
    ok(s.start(submitted), "proof no-send")
    s.api.start_fault = None
    row = s.row(created["dispatch_id"])
    revision = int(scalar(s.scratch, "SELECT revision FROM v28.cards WHERE card_id=%s", (card["card"],)))
    review_id = uid()
    review_hash = hashlib.sha256(b"review").hexdigest()
    review_attached = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(review_id, card["card"], "review", review_hash,
        None, "trusted://review/" + review_id, None, None, None, None, None, None, None, None,
        None, None, None), expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1))
    check(review_attached.envelope.ok, f"review evidence attach: {review_attached.envelope}")
    submitted_card = s.execute("card_submit", req(CardSubmitRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision, claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, evidence_ids=[review_id]))
    check(submitted_card.envelope.ok, f"proof-backed submit: {submitted_card.envelope}")
    revision += 1
    internal = s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
        request_key=uid(), input={"kind": "pg_no_send", "card_id": card["card"],
        "expected_card_revision": revision, "claim_id": card["claim"]["claim_id"],
        "expected_claim_epoch": 1, "transfer_id": None, "dispatch_id": created["dispatch_id"],
        "expected_dispatch_owner_fence": int(row["owner_fence"]), "record": None}),
        s.executor.internal_authority)
    proof = ok(type("R", (), {"envelope": internal.envelope})(), "pg no-send proof") if False else internal.envelope
    check(proof.ok, f"pg no-send proof ingestion: {proof}")
    digest = proof.result["proof_digest"]
    blob = scalar(s.scratch, "SELECT canonical_bytes FROM v28.debt_proof_records WHERE proof_digest=decode(%s,'hex')", (digest,))
    record = decode_debt_record(bytes(blob))
    fixture_record = dataclasses.replace(record, source="m3_fixture")
    replay = s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
        request_key=uid(), input={"kind": "fixture", "card_id": None, "expected_card_revision": None,
        "claim_id": None, "expected_claim_epoch": None, "transfer_id": None,
        "dispatch_id": None, "expected_dispatch_owner_fence": None,
        "record": fixture_record.to_mapping()}),
        s.executor.internal_authority)
    check(replay.envelope.error is not None and replay.envelope.error.to_mapping()["code"] == "permission_denied",
          "production rejects fixture proof")
    enable_scratch_proof_authority(s.executor, s.scratch, s.n1)
    replay = s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
        request_key=uid(), input={"kind": "fixture", "card_id": None, "expected_card_revision": None,
        "claim_id": None, "expected_claim_epoch": None, "transfer_id": None,
        "dispatch_id": None, "expected_dispatch_owner_fence": None,
        "record": fixture_record.to_mapping()}),
        s.executor.internal_authority)
    check(code(replay) == "permission_denied",
          f"scratch capability rejects a caller-forged fixture record: {replay.envelope}")
    issued = scalar(s.scratch, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\')")
    payload = payload_for_records(card_id=card["card"], card_revision=revision,
        claim_id=card["claim"]["claim_id"], claim_epoch=1, transfer_id=None,
        records=[record], producer_principal=s.identities["subject-agent-a"].principal,
        producer_agent="agent-a", issued_at=issued)
    evidence_id = uid()
    attached = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(evidence_id, card["card"], "quiescence", payload.content_hash,
        payload.content_hash, None, None, None, None, None, None, None, None, None, None,
        None, payload), expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1))
    check(attached.envelope.ok, f"quiescence evidence attach: {attached.envelope}")
    gate_result = uid()
    gated = s.execute("gate_evaluate", req(GateEvaluateRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=revision, gate=GateRef(card["gate"], 1), workspace=WORKSPACE,
        gate_result_id=gate_result, ordered_evidence_ids=[evidence_id]), "coordinator")
    check(gated.envelope.ok and gated.envelope.result["status"] == "passed",
          f"current gate passed: {gated.envelope}")
    settled = s.execute("dispatch_settle", req(DispatchSettleRequest, request_key=uid(),
        dispatch_id=created["dispatch_id"], expected_dispatch_owner_fence=int(row["owner_fence"]),
        expected_claim_epoch=1, terminal_evidence_id=None, usage="released"), "coordinator")
    check(settled.envelope.ok and settled.envelope.result["state"] == "closed",
          f"released usage settlement closes: {settled.envelope}")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE reservation_id=%s AND kind='release'",
                 (row["reservation_id"],)) == 1, "settlement does not release twice")
    accepted = s.execute("card_accept", req(CardAcceptRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=revision, claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        workspace=WORKSPACE, gate_result_ids=[gate_result], quiescence_evidence_id=evidence_id), "coordinator")
    check(accepted.envelope.ok, f"proof-backed acceptance: {accepted.envelope}")
    check(scalar(s.scratch, "SELECT state FROM v28.development_claims WHERE claim_id=%s",
                 (card["claim"]["claim_id"],)) == "released", "claim released exactly")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (card["card"],)) == 0,
          "acceptance removes path claims")
    print("[passed] pg_no_send_proof_release")


def test_drive_single_flight(s):
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    arm_active(s)
    ok(s.start(submitted), "active start")
    before = s.row(created["dispatch_id"])
    s.api.bump_generation_on_drive = True
    check(before["snapshot_status"] == "running", f"active fixture running: {before}")
    barrier = threading.Barrier(2)
    results = []
    keys = [uid(), uid()]
    def racer(index):
        barrier.wait()
        results.append((index, s.drive(created["dispatch_id"], before["owner_fence"], key=keys[index])))
    threads = [threading.Thread(target=racer, args=(index,)) for index in range(2)]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    outcomes = [item for _, item in results]
    check(sum(item.envelope.ok for item in outcomes) == 1, f"drive race one permit: {outcomes}")
    winner = next(index for index, item in results if item.envelope.ok)
    check(s.api.drive_calls == 1, "drive race one invocation")
    check(all("max_steps" not in kwargs for kwargs in s.api.drive_kwargs), "drive has no max_steps argument")
    after = s.row(created["dispatch_id"])
    check(after["driving_generation"] != before["driving_generation"],
          f"generation changed across drive: {before['driving_generation']} -> {after['driving_generation']}")
    check(after["driving_generation"] is not None, "fresh post-drive generation persisted")
    calls = s.api.drive_calls
    replay = s.drive(created["dispatch_id"], before["owner_fence"], key=keys[winner])
    check(replay.envelope.ok and replay.envelope.disposition == "replay", "drive same-key replay")
    check(s.api.drive_calls == calls, "drive replay zero calls")
    check(code(s.drive(created["dispatch_id"], before["owner_fence"])) in {"stale_owner_fence", "invalid_state"},
          "old fence cannot drive")
    check(s.api.drive_calls == calls, "stale drive no call")
    # Fault before pump leaves unresolved; another key cannot acquire a permit.
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    arm_active(s)
    ok(s.start(submitted), "active start")
    before = s.row(created["dispatch_id"])
    s.api.bump_generation_on_drive = False
    # Wrong original identity/generation is rejected before a drive permit/call.
    for column, replacement in (("run_id", uid()),
                                ("binding_generation", int(before["binding_generation"]) + 1),
                                ("driving_generation", int(before["driving_generation"]) + 1)):
        connection = s.scratch.connect(service=True)
        try:
            with connection.cursor() as cur:
                cur.execute(f"UPDATE v28.dispatch_intents SET {column}=%s WHERE dispatch_id=%s",
                            (replacement, created["dispatch_id"]))
            connection.commit()
        finally:
            connection.close()
        calls = s.api.drive_calls
        check(code(s.drive(created["dispatch_id"], before["owner_fence"])) == "invalid_state",
              f"wrong {column} rejected")
        check(s.api.drive_calls == calls, f"wrong {column} no drive call")
        connection = s.scratch.connect(service=True)
        try:
            with connection.cursor() as cur:
                cur.execute(f"UPDATE v28.dispatch_intents SET {column}=%s WHERE dispatch_id=%s",
                            (before[column], created["dispatch_id"]))
            connection.commit()
        finally:
            connection.close()
    s.api.drive_fault = "before"
    try:
        s.drive(created["dispatch_id"], before["owner_fence"])
    except SimulatedCrash:
        pass
    s.api.drive_fault = None
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s AND kind='drive'",
                 (created["dispatch_id"],)) == 1, "faulted drive durable permit")
    check(code(s.drive(created["dispatch_id"], s.fence(created["dispatch_id"]))) == "dispatch_in_flight",
          "unresolved drive excludes another")
    # A fault after the bounded pump has the same no-automatic-retry rule.  It
    # uses a dedicated scope because the prior fault intentionally leaves live
    # runnable work that must not be pumped by another owner.
    with n1_harness(s.scratch, "drive-after", active_script(), max_steps=16) as n1:
        after_slice = Slice(s.scratch, n1, "drive-after")
        card = after_slice.card()
        created = ok(after_slice.create(card), "create")
        submitted = ok(after_slice.submit(created), "submit")
        arm_active(after_slice)
        ok(after_slice.start(submitted), "active start")
        before = after_slice.row(created["dispatch_id"])
        drives_before_fault = after_slice.api.drive_calls
        after_slice.api.drive_fault = "after"
        try:
            after_slice.drive(created["dispatch_id"], before["owner_fence"])
        except SimulatedCrash:
            pass
        after_slice.api.drive_fault = None
        check(after_slice.api.drive_calls == drives_before_fault + 1, "post-pump fault invoked drive once")
        check(scalar(s.scratch, "SELECT state FROM v28.dispatch_attempts WHERE dispatch_id=%s AND kind='drive'",
                     (created["dispatch_id"],)) == "permitted", "post-pump fault retains permit")
        check(code(after_slice.drive(created["dispatch_id"], after_slice.fence(created["dispatch_id"]))) == "dispatch_in_flight",
              "post-pump fault excludes another drive")
    print("[passed] drive_single_flight")


def test_pure_observation(s):
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    arm_active(s)
    ok(s.start(submitted), "active start")
    dispatch_id = created["dispatch_id"]
    def counts():
        return tuple(scalar(s.scratch, statement) for statement in (
            "SELECT count(*) FROM v28.events", "SELECT count(*) FROM v28.command_receipts",
            "SELECT count(*) FROM v28.execution_receipts", "SELECT count(*) FROM v28.dispatch_attempts"))
    before = counts()
    cursor_before = s.row(dispatch_id)["last_cursor"]
    sends = s.api.start_calls + s.api.drive_calls
    first = ok(s.observation(dispatch_id), "poll")
    running_observation = Observation.from_mapping(first)
    second = ok(s.observation(dispatch_id, Cursor.from_mapping(first["cursor"])), "cursor poll")
    third = None
    for _ in range(4):
        candidate = ok(s.observation(dispatch_id, Cursor.from_mapping(second["cursor"]), 1), "wait timeout")
        if candidate["wake"] == {"ready": False, "reason": "none"}:
            third = candidate
            break
        second = candidate
    if third is None:
        third = ok(s.observation(dispatch_id, Cursor.from_mapping(second["cursor"]), 0), "wait zero timeout")
    check(third["wake"] == {"ready": False, "reason": "none"}, "timeout wake none")
    check(counts() == before and s.row(dispatch_id)["last_cursor"] == cursor_before, "pure observation writes nothing")
    check(s.api.start_calls + s.api.drive_calls == sends, "poll/wait never drive")
    stale = dict(first["cursor"], incarnation_id="old-incarnation")
    reset = ok(s.observation(dispatch_id, Cursor.from_mapping(stale)), "stale reset")
    check(reset["cursor_reset"] is True, "one stale cursor reset")
    # Explicit read-only reattachment plus a separate authorized recording.
    drives_before_resume = s.api.drive_calls
    reconcile_value = {"request_key": uid(), "dispatch_id": dispatch_id,
                       "expected_dispatch_owner_fence": s.fence(dispatch_id),
                       "operator_evidence_id": None}
    reconciled = s.execute("dispatch_reconcile", reconcile_value, "coordinator")
    ok(reconciled, "explicit reconcile")
    check(s.api.drive_calls == drives_before_resume, "reconcile never drives")
    check(s.row(dispatch_id)["last_cursor"] is not None, "authorized recording persists cursor")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s AND event_kind='dispatch_reconcile'",
                 (dispatch_id,)) == 1, "one reconcile event")
    # Authorized recording is a separate write and may establish terminal evidence.
    ok(s.drive(dispatch_id, s.fence(dispatch_id)), "drive")
    observed = ok(s.observation(dispatch_id), "terminal poll")
    check(observed["state"] == "observed", f"terminal observation projection: {observed}")
    terminal_row = s.row(dispatch_id)
    receipt_digest = scalar(s.scratch, "SELECT encode(outcome_digest,'hex') FROM v28.execution_receipts WHERE dispatch_id=%s",
                            (dispatch_id,))
    older = s.executor.execute_internal("dispatch_record_observation", {
        "request_key": uid(), "dispatch_id": dispatch_id,
        "expected_dispatch_owner_fence": s.fence(dispatch_id),
        "observed": running_observation.to_mapping(), "source": "reconcile"}, s.service)
    check(not older.envelope.ok, "older running observation rejected after terminal")
    terminal_observation = Observation.from_mapping(observed)
    different_terminal = dataclasses.replace(terminal_observation, snapshot=Snapshot(
        "failed", terminal_observation.snapshot.scope_id,
        terminal_observation.snapshot.driving_generation,
        terminal_observation.snapshot.waiting_interaction_id,
        hashlib.sha256(b"different terminal").hexdigest()))
    contradictory = s.executor.execute_internal("dispatch_record_observation", {
        "request_key": uid(), "dispatch_id": dispatch_id,
        "expected_dispatch_owner_fence": s.fence(dispatch_id),
        "observed": different_terminal.to_mapping(), "source": "reconcile"}, s.service)
    check(not contradictory.envelope.ok, "different terminal observation cannot overwrite receipt")
    check(s.row(dispatch_id)["state"] == terminal_row["state"]
          and s.row(dispatch_id)["snapshot_status"] == terminal_row["snapshot_status"],
          "observation regression preserves terminal projection")
    check(scalar(s.scratch, "SELECT encode(outcome_digest,'hex') FROM v28.execution_receipts WHERE dispatch_id=%s",
                 (dispatch_id,)) == receipt_digest, "observation regression preserves terminal digest")
    print("[passed] pure_observation")


def test_waiting_configuration(s):
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    ok(s.start(submitted), "waiting start")
    row = s.row(created["dispatch_id"])
    check(row["state"] == "submitted" and row["snapshot_status"] == "waiting", "waiting maps submitted")
    check(row["run_id"] is not None and row["binding_generation"] is not None, "waiting references")
    calls = s.api.drive_calls
    check(code(s.drive(created["dispatch_id"], row["owner_fence"])) == "invalid_state", "waiting drive rejected")
    check(s.api.drive_calls == calls, "waiting drive no permit/call")
    wrong = s.create(card, start=StartConfig(ENDPOINT, INPUT, BUDGET, {"tools": [{"name": "bad"}]}))
    check(code(wrong) == "config_unknown", f"catalog mismatch config_unknown: {wrong}")
    check(s.api.start_calls == 1, "config mismatch no send")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE reservation_id=%s AND kind='release'",
                 (row["reservation_id"],)) == 0, "config mismatch no release")
    print("[passed] waiting_configuration")


def test_null_fence_fixed_cancel(s):
    card = s.card()
    created = ok(s.create(card), "create")
    result = ok(s.cancel(created["dispatch_id"], created["owner_fence"]), "local cancel")
    check(result["state"] == "cancelled" and result["v27_authorized"] is False, "local cancel no V27 authority")
    check(s.api.cancel_calls == 0, "local cancel no V27 call")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE reservation_id=%s AND kind='release'",
                 (s.row(created["dispatch_id"])["reservation_id"],)) == 1, "local release once")
    # Null driving fence after authoritative resolve/poll fails before permit.
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    arm_active(s, 34)
    ok(s.start(submitted), "start")
    original_generation = s.row(created["dispatch_id"])["driving_generation"]
    connection = s.scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute("UPDATE v28.dispatch_intents SET driving_generation=NULL WHERE dispatch_id=%s",
                        (created["dispatch_id"],))
        connection.commit()
    finally:
        connection.close()
    result = s.cancel(created["dispatch_id"], s.fence(created["dispatch_id"]))
    check(code(result) == "cancel_fence_unavailable", f"null fence typed rejection: {result}")
    check(s.api.cancel_calls == 0, "null fence no CancelRequest")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s AND kind='cancel'",
                 (created["dispatch_id"],)) == 0, "null fence no attempt")
    # Restore the authoritative fence, then exercise the valid remote path on
    # the same dedicated execution scope.
    connection = s.scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute("UPDATE v28.dispatch_intents SET driving_generation=%s WHERE dispatch_id=%s",
                        (original_generation, created["dispatch_id"]))
        connection.commit()
    finally:
        connection.close()
    ok(s.drive(created["dispatch_id"], s.fence(created["dispatch_id"])), "fresh generation")
    row = s.row(created["dispatch_id"])
    cancel_key = uid()
    cancel_value = req(DispatchCancelRequest, request_key=cancel_key, dispatch_id=created["dispatch_id"],
                       expected_dispatch_owner_fence=row["owner_fence"])
    result = ok(s.execute("dispatch_cancel", cancel_value), "remote cancel")
    request = s.api.cancel_requests[-1]
    check(request.request_key == "v28:cancel:" + created["dispatch_id"], "fixed cancel key")
    check(request.expected_run_id == str(row["run_id"])
          and request.expected_generation == row["driving_generation"], "persisted cancel tuple")
    calls = s.api.cancel_calls
    replay = s.execute("dispatch_cancel", cancel_value)
    check(replay.envelope.ok and replay.envelope.disposition == "replay", "cancel same-key replay")
    check(s.api.cancel_calls == calls, "cancel replay zero calls")
    check(code(s.cancel(created["dispatch_id"], row["owner_fence"], key=uid())) in {"invalid_state", "stale_owner_fence"},
          "second cancel key rejected")
    check(s.api.cancel_calls == calls, "second cancel key no call")
    print("[passed] null_fence_fixed_cancel_key")


def test_stale_remote_cancel(s, modes=("running", "poll_fail", "binding_change")):
    for mode in modes:
        card = s.card()
        created = ok(s.create(card), "create")
        submitted = ok(s.submit(created), "submit")
        arm_active(s, 34)
        ok(s.start(submitted), "start")
        row = s.row(created["dispatch_id"])
        s.api.cancel_response = ResponseEnvelope(1, False, "stale", row["session_id"],
            row["run_id"], row["binding_generation"], error=Error("stale_generation", True))
        s.api.fail_after_cancel = mode == "poll_fail"
        s.api.redirect_after_cancel = mode == "binding_change"
        ok(s.cancel(created["dispatch_id"], row["owner_fence"]), "stale cancel")
        s.api.fail_poll = s.api.redirect_poll = False
        s.api.fail_after_cancel = s.api.redirect_after_cancel = False
        s.api.cancel_response = None
        check(scalar(s.scratch, "SELECT state||':'||result_code FROM v28.dispatch_attempts WHERE dispatch_id=%s AND kind='cancel'",
                     (created["dispatch_id"],)) == "recorded:stale_run_fence", mode + " stale attempt resolved")
        check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s AND state IN ('permitted','unknown')",
                     (created["dispatch_id"],)) == 0, mode + " unresolved set cleared")
        expected = "submitted" if mode == "running" else "unknown"
        check(s.row(created["dispatch_id"])["state"] == expected, mode + " intent mapping")
        check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                     (created["dispatch_id"],)) == "held", mode + " quota held")
        check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                     (created["dispatch_id"],)) == 0, mode + " no replacement terminal receipt")
        calls = s.api.cancel_calls
        check(code(s.cancel(created["dispatch_id"], s.fence(created["dispatch_id"]))) == "invalid_state",
              mode + " no second cancel permit")
        check(s.api.cancel_calls == calls, mode + " no second cancel call")
        if mode == "running":
            ok(s.drive(created["dispatch_id"], s.fence(created["dispatch_id"])), "drive")
            ok(s.drive(created["dispatch_id"], s.fence(created["dispatch_id"])), "terminal drive")
            check(s.row(created["dispatch_id"])["state"] == "observed", f"later original terminal observed: {s.row(created['dispatch_id'])}")
            check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                         (created["dispatch_id"],)) == 1, "later original terminal receipt")
            settle_dispatch(s, created, s.row(created["dispatch_id"]))
            check(s.api.cancel_calls == calls, "terminal settlement after stale cancel sends no cancel")
    print("[passed] definitive_stale_remote_cancel")


def test_paused_unknown(s):
    card = s.card()
    s.quota(card)
    ok(s.execute("epic_pause", req(EpicPauseRequest, request_key=uid(), epic_id=card["epic"],
        expected_epic_revision=3, reason="pause"), "coordinator"), "pause")
    before = scalar(s.scratch, "SELECT count(*) FROM v28.events")
    decision = s.execute("evaluate_dispatch", req(EvaluateDispatchRequest, card_id=card["card"],
        required_capabilities=[], workspace=WORKSPACE))
    check(ok(decision, "paused eligibility")["reason_code"] == "epic_paused", "paused eligibility")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events") == before, "paused eligibility no writes")
    result = s.create(card)
    check(code(result) == "epic_paused", "paused create rejected")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_intents WHERE card_id=%s",
                 (card["card"],)) == 0, "paused create no intent")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_reservations WHERE card_id=%s",
                 (card["card"],)) == 0, "paused create no hold")
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    s.api.start_fault = "timeout"
    ok(s.start(submitted), "ambiguous start authorization")
    s.api.start_fault = None
    check(s.row(created["dispatch_id"])["state"] == "unknown", f"ambiguous start unknown: {s.row(created['dispatch_id'])}")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 1, "ambiguous start one attempt")
    check(code(s.start(submitted)) in {"invalid_state", "stale_owner_fence"}, "unknown start no automatic attempt")
    print("[passed] paused_unknown")


def test_pg_only_recovery(s):
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    ok(s.start(submitted), "start")
    dispatch_id = created["dispatch_id"]
    # Recreate V28 service state solely from PG; no process projection is reused.
    fresh = Slice(s.scratch, s.n1, s.label + "-pg-only")
    row, blob = fresh.service._load(dispatch_id)
    check(row["session_id"] == created["session_id"] and blob is not None, "PG request blob and keys")
    stored = fresh.service.adapter.load_start(row, blob)
    check(stored.request_key == row["request_key"], "persisted V27 start key")
    check(fresh.service.adapter.validate_start(stored) is None, "cold stored config validates")
    # Production proof remains unavailable: paths and claim stay held.
    connection = s.scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute("SELECT status,revision,current_claim_id FROM v28.cards WHERE card_id=%s", (card["card"],))
            before = cur.fetchone()
    finally:
        connection.rollback(); connection.close()
    release = s.execute("card_release", req(CardReleaseRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=before[1], claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=uid()))
    check(code(release) == "quiescence_required", "production proof unavailable")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (card["card"],)) == 1,
          "paths remain held")
    check(scalar(s.scratch, "SELECT status FROM v28.cards WHERE card_id=%s", (card["card"],)) == before[0],
          "card remains held")
    # Non-16 composition is rejected.
    try:
        compose_production(lambda: s.scratch.connect(service=True),
            fresh.registry, expected_major=s.scratch.major,
            login_allowlist={s.scratch.login: ("v28_service",)}, service_login=s.scratch.login,
            session_api=type("API", (), {"worker": type("W", (), {"max_steps": 15})(),
                                         "start": lambda self, request: None})(),
            endpoint_configs={}, principal_map={})
    except ValueError:
        pass
    else:
        raise AssertionError("max_steps != 16 accepted")
    print("[passed] pg_only_recovery_n1_wiring")


def test_start_preflight_and_terminal_cancel(s):
    card = s.card()
    created = ok(s.create(card), "create")
    created_reconcile = s.execute("dispatch_reconcile", {
        "request_key": uid(), "dispatch_id": created["dispatch_id"],
        "expected_dispatch_owner_fence": created["owner_fence"],
        "operator_evidence_id": None}, "coordinator")
    check(code(created_reconcile) == "invalid_state", "created zero-attempt reconcile rejected")
    check(s.row(created["dispatch_id"])["state"] == "created", "created reconcile no projection change")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s AND event_kind='dispatch_reconcile'",
                 (created["dispatch_id"],)) == 0, "created reconcile no event")
    submitted = ok(s.submit(created), "submit")
    config = s.service.adapter.endpoints.pop(ENDPOINT)
    try:
        rejected = s.start(submitted)
    finally:
        s.service.adapter.endpoints[ENDPOINT] = config
    check(code(rejected) == "config_unknown", "start preflight config_unknown")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 0, "start preflight no attempt")
    check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == "held", "start preflight quota held")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start(submitted), "corrected start request gets first permit")
    check(s.api.start_calls >= 1, "corrected start invokes once")
    check(s.row(created["dispatch_id"])["state"] == "observed", "corrected start terminal")
    calls = s.api.cancel_calls
    terminal_cancel = s.cancel(created["dispatch_id"], s.fence(created["dispatch_id"]))
    check(code(terminal_cancel) == "invalid_state", "terminal cancel rejected")
    check(s.api.cancel_calls == calls, "terminal cancel no V27 call")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.dispatch_attempts WHERE dispatch_id=%s AND kind='cancel'",
                 (created["dispatch_id"],)) == 0, "terminal cancel no permit")
    print("[passed] start_preflight_and_terminal_cancel")


def test_redirected_cursor_reset(s):
    from v27.session.models import SteerRequest
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    ok(s.start(submitted), "terminal start")
    first = ok(s.observation(created["dispatch_id"]), "terminal poll")
    old_cursor = Cursor.from_mapping(first["cursor"])
    original_run = s.row(created["dispatch_id"])["run_id"]
    s.n1.model.script.append({"kind": "final", "text": "successor"})
    successor = s.api.steer(s.n1.principal, SteerRequest(
        session_id=created["session_id"], instruction="successor",
        expected_run_id=str(original_run), expected_generation=1,
        successor_input=INPUT.to_mapping(), successor_budget=BUDGET.to_mapping(),
        request_key="v27-redirect-" + uid()))
    check(successor.ok and successor.run_id != str(original_run), "fixture terminal successor")
    redirected = ok(s.observation(created["dispatch_id"], old_cursor), "redirected reset")
    check(redirected["cursor_reset"] is True and redirected["run_id"] == successor.run_id,
          "redirected cursor resets once to successor read")
    check(s.row(created["dispatch_id"])["run_id"] == original_run, "pure redirect does not replace original")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                 (created["dispatch_id"],)) == 1, "redirect creates no replacement receipt")
    print("[passed] redirected_cursor_reset")


def test_cold_reattach_reconcile(s):
    card = s.card()
    created = ok(s.create(card), "create")
    submitted = ok(s.submit(created), "submit")
    s.n1.model.script.append({"kind": "final", "text": "done"})
    original_handler = s.executor.internal_handler
    def crash_handler(*args):
        raise SimulatedCrash("pre-result-commit")
    s.executor.internal_handler = crash_handler
    try:
        try:
            s.start(submitted)
        except SimulatedCrash:
            pass
    finally:
        s.executor.internal_handler = original_handler
    dispatch_id = created["dispatch_id"]
    check(scalar(s.scratch, "SELECT state FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                 (dispatch_id,)) == "permitted", "cold recovery starts with unresolved permit")
    scope, journal_path, principal = s.n1.scope_id, s.n1.journal_path, s.n1.principal
    old_sends = s.n1.gateway.send_count
    evidence_id = seed_operator_evidence(s, card)
    from v28.adapters.v27 import V27Adapter
    row, blob = s.service._load(dispatch_id)
    stored = s.service.adapter.load_start(row, blob)
    foreign_owner = V27Adapter(s.n1.api, s.service.adapter.endpoints,
                               s.service.adapter.principal_map,
                               s.service.adapter._owner_registry)
    try:
        foreign_owner.reattach(stored, dispatch_id)
    except Exception as exc:
        check(getattr(exc, "code", None) == "unknown", "active prior owner blocks reattach")
    else:
        raise AssertionError("reattach accepted while prior owner active")
    foreign_owner.close()
    s.service.close()
    check(s.service.adapter.closed, "prior runtime owner closed before reattach")
    cold_unknown = V27Adapter(s.n1.api, s.service.adapter.endpoints,
                              s.service.adapter.principal_map, {})
    check(not cold_unknown.prior_owner_stopped(stored), "fresh process requires stop attestation")
    cold_attested = V27Adapter(s.n1.api, s.service.adapter.endpoints,
                               s.service.adapter.principal_map, {}, lambda key: True)
    check(cold_attested.prior_owner_stopped(stored), "trusted stop attestation authorizes cold owner")
    with n1_harness(s.scratch, "cold-reopen", [], existing_scope=scope,
                    journal_path=journal_path, principal=principal) as reopened:
        fresh = Slice(s.scratch, reopened, "cold-reopen",
                      owner_registry=s.service.adapter._owner_registry)
        check(fresh.service.adapter.incarnation_id != s.service.adapter.incarnation_id,
              "cold reopen has new incarnation")
        from v28.control.recovery import recover_from_postgres, reconcile_from_postgres
        no_evidence = recover_from_postgres(fresh.service, dispatch_id, ctx("coordinator"))
        check(code(no_evidence) == "evidence_stale", f"unresolved resume requires operator evidence: {no_evidence}")
        result = reconcile_from_postgres(fresh.service, dispatch_id, evidence_id, ctx("coordinator"))
        ok(result, "cold evidence-backed reconcile")
        check(fresh.row(dispatch_id)["state"] == "observed", "cold reconcile records original terminal")
        check(scalar(s.scratch, "SELECT state||':'||result_code FROM v28.dispatch_attempts WHERE dispatch_id=%s",
                     (dispatch_id,)) == "reconciled:reconciled", "cold reconcile reconciles original attempt")
        check(scalar(s.scratch, "SELECT count(*) FROM v28.execution_receipts WHERE dispatch_id=%s",
                     (dispatch_id,)) == 1, "cold reconcile one original receipt")
        check(reopened.gateway.send_count == 0 and old_sends >= 1, "cold reconcile sends nothing")
        check(fresh.api.start_calls == 0 and fresh.api.drive_calls == 0, "cold reconcile no start/drive")
        fresh.service.close()
    print("[passed] cold_reattach_reconcile")


def test_card_reject_and_empty_proof_accept(s):
    card = s.card()
    revision, _review = submit_review(s, card)
    gate_id, _ = gate_result(s, card, revision)
    rejected = s.execute("card_reject", req(CardRejectRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1, reason="changes requested"), "coordinator")
    result = ok(rejected, "card reject")
    check(result["status"] == "in_progress" and result["revision"] == revision + 1,
          "reject returns in-progress at next revision")
    check(scalar(s.scratch, "SELECT state FROM v28.development_claims WHERE claim_id=%s",
                 (card["claim"]["claim_id"],)) == "active", "reject retains claim")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s",
                 (card["card"],)) == 1, "reject retains paths")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.gate_results WHERE gate_result_id=%s",
                 (gate_id,)) == 1, "reject keeps old gate result stored")
    stale_accept = s.execute("card_accept", req(CardAcceptRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision + 1,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1, workspace=WORKSPACE,
        gate_result_ids=[gate_id], quiescence_evidence_id=uid()), "coordinator")
    check(code(stale_accept) == "invalid_state", "rejected card is not accept-able")
    revision, _ = submit_review(s, card)
    evidence_id, _ = quiescence_evidence(s, card, revision, [])
    fresh_gate, _ = gate_result(s, card, revision)
    accept_value = req(CardAcceptRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=revision, claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, workspace=WORKSPACE, gate_result_ids=[fresh_gate],
        quiescence_evidence_id=evidence_id)
    accepted = s.execute("card_accept", accept_value, "coordinator")
    check(ok(accepted, "empty proof accept")["status"] == "done", "empty PG dispatch set accepts")
    counts = tuple(scalar(s.scratch, statement) for statement in (
        "SELECT count(*) FROM v28.events", "SELECT count(*) FROM v28.command_receipts",
        "SELECT count(*) FROM v28.path_claims"))
    replay = s.execute("card_accept", accept_value, "coordinator")
    check(replay.envelope.ok and replay.envelope.disposition == "replay", "accept replay")
    check(counts == tuple(scalar(s.scratch, statement) for statement in (
        "SELECT count(*) FROM v28.events", "SELECT count(*) FROM v28.command_receipts",
        "SELECT count(*) FROM v28.path_claims")), "accept replay has no side effects")
    print("[passed] card_reject_and_empty_proof_accept")


def _unissued_fixture_record(s, created, row, revision, authority):
    from v28.contracts import (CleanupState, DebtFacts, ProofOutcome, ProofSource,
                               TrustedDebtRecord)
    receipt = scalar(s.scratch, "SELECT receipt_id FROM v28.execution_receipts WHERE dispatch_id=%s",
                     (created["dispatch_id"],))
    digest = scalar(s.scratch, "SELECT encode(outcome_digest,'hex') FROM v28.execution_receipts WHERE dispatch_id=%s",
                    (created["dispatch_id"],))
    return TrustedDebtRecord(1, ProofSource.M3_FIXTURE, row["card_id"], revision,
        row["claim_id"], int(row["claim_epoch"]), None, created["dispatch_id"],
        int(row["owner_fence"]), str(row["session_id"]), ProofOutcome.EXECUTED,
        str(row["run_id"]), int(row["binding_generation"]), receipt, digest,
        CleanupState.COMPLETE, DebtFacts(False, False, (), ()),
        authority.producer_principal, authority.producer_agent,
        scalar(s.scratch, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')"))


def _held_snapshot(s, card):
    return (scalar(s.scratch, "SELECT status||':'||revision||':'||coalesce(current_claim_id::text,'') FROM v28.cards WHERE card_id=%s",
                   (card["card"],)),
            scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (card["card"],)))


def test_fixture_and_production_boundary(s):
    from v28.contracts import EvidenceAttachRequest, EvidenceInput
    from v28.control.quiescence import payload_for_records
    card = s.card()
    created, row = executed_dispatch(s, card)
    settle_dispatch(s, created, row)
    authority = enable_scratch_proof_authority(s.executor, s.scratch, s.n1)
    production = recomposed_slice(s, "production-boundary")
    check(production.executor._proof_authority is None, "production has no fixture producer")
    revision = revision_of(s, card["card"])
    absent_record = _unissued_fixture_record(s, created, row, revision, authority)
    payload = payload_for_records(card_id=card["card"], card_revision=revision,
        claim_id=card["claim"]["claim_id"], claim_epoch=1, transfer_id=None,
        records=[absent_record], producer_principal=s.identities["subject-coordinator"].principal,
        producer_agent="coordinator",
        issued_at=scalar(s.scratch, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')"))
    absent_id = uid()
    attached = production.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(absent_id, card["card"], "quiescence", payload.content_hash,
        payload.content_hash, None, None, None, None, None, None, None, None, None, None,
        None, payload), expected_card_revision=revision, claim_id=None, expected_claim_epoch=None),
        "coordinator")
    check(code(attached) == "quiescence_required", "production rejects absent proof at attachment")
    before = _held_snapshot(s, card)
    released = production.execute("card_release", req(CardReleaseRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=absent_id))
    check(code(released) == "quiescence_required", "production absent proof blocks release")
    check(_held_snapshot(s, card) == before, "absent release preserves claim paths revision")
    revision, _ = submit_review(s, card)
    absent_record = _unissued_fixture_record(s, created, row, revision, authority)
    payload = payload_for_records(card_id=card["card"], card_revision=revision,
        claim_id=card["claim"]["claim_id"], claim_epoch=1, transfer_id=None,
        records=[absent_record], producer_principal=s.identities["subject-coordinator"].principal,
        producer_agent="coordinator",
        issued_at=scalar(s.scratch, "SELECT to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD\"T\"HH24:MI:SS.US\"Z\"')"))
    absent_id = uid()
    attached = production.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(absent_id, card["card"], "quiescence", payload.content_hash,
        payload.content_hash, None, None, None, None, None, None, None, None, None, None,
        None, payload), expected_card_revision=revision, claim_id=None, expected_claim_epoch=None),
        "coordinator")
    check(code(attached) == "quiescence_required", "production absent proof blocks acceptance evidence")
    gate_id, _ = gate_result(production, card, revision)
    before = _held_snapshot(s, card)
    accepted = production.execute("card_accept", req(CardAcceptRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1, workspace=WORKSPACE,
        gate_result_ids=[gate_id], quiescence_evidence_id=absent_id), "coordinator")
    check(code(accepted) == "quiescence_required", "production absent proof blocks acceptance")
    check(_held_snapshot(s, card) == before, "absent acceptance preserves claim paths revision")
    record = authority.issue(s.executor, dispatch_id=created["dispatch_id"],
        card_revision=revision, claim_id=card["claim"]["claim_id"], claim_epoch=1)
    evidence_id, _ = quiescence_evidence(s, card, revision, [record])
    before = _held_snapshot(s, card)
    accepted = production.execute("card_accept", req(CardAcceptRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=revision,
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1, workspace=WORKSPACE,
        gate_result_ids=[gate_id], quiescence_evidence_id=evidence_id), "coordinator")
    check(code(accepted) == "quiescence_required", "same fixture-source row is not production proof")
    check(_held_snapshot(s, card) == before, "fixture-row rejection preserves claim paths revision")
    release_card = s.card()
    release_created, release_row = executed_dispatch(s, release_card)
    settle_dispatch(s, release_created, release_row)
    release_revision = revision_of(s, release_card["card"])
    release_record = authority.issue(s.executor, dispatch_id=release_created["dispatch_id"],
        card_revision=release_revision, claim_id=release_card["claim"]["claim_id"], claim_epoch=1)
    release_evidence, _ = quiescence_evidence(s, release_card, release_revision, [release_record])
    before = _held_snapshot(s, release_card)
    released = production.execute("card_release", req(CardReleaseRequest, request_key=uid(),
        card_id=release_card["card"], expected_card_revision=release_revision,
        claim_id=release_card["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=release_evidence))
    check(code(released) == "quiescence_required", "same fixture-source row is not production release proof")
    check(_held_snapshot(s, release_card) == before, "fixture-row release rejection preserves state")
    print("[passed] fixture_and_production_boundary")


def test_proof_canonicalization_and_authority(s):
    from v28.contracts import (DebtFacts, DebtProofRecordRequest, ProofSource,
        QuiescencePayload, TrustedDebtRecord, debt_proof_digest, debt_proof_preimage)
    from v28.control.ownership import AuthorizationError
    golden = TrustedDebtRecord(1, "m3_fixture",
        "00000000-0000-0000-0000-000000000001", 7,
        "00000000-0000-0000-0000-000000000002", 3, None,
        "00000000-0000-0000-0000-000000000003", 9,
        "00000000-0000-0000-0000-000000000004", "executed",
        "00000000-0000-0000-0000-000000000005", 2,
        "00000000-0000-0000-0000-000000000006", "a" * 64, "complete",
        DebtFacts(False, False, (), ()), "00000000-0000-0000-0000-000000000007",
        "fixture", "2026-01-02T03:04:05.000006Z")
    golden_bytes = b'{"kind":"v28.debt_proof","record":{"binding_generation":2,"card_id":"00000000-0000-0000-0000-000000000001","card_revision":7,"claim_epoch":3,"claim_id":"00000000-0000-0000-0000-000000000002","cleanup":"complete","debt":{"open_effect_ids":[],"pending_work":false,"recovery_has_more":false,"residual_debt_ids":[]},"dispatch_id":"00000000-0000-0000-0000-000000000003","execution_receipt_id":"00000000-0000-0000-0000-000000000006","observed_at":"2026-01-02T03:04:05.000006Z","outcome":"executed","owner_fence":9,"producer_agent":"fixture","producer_principal":"00000000-0000-0000-0000-000000000007","run_id":"00000000-0000-0000-0000-000000000005","session_id":"00000000-0000-0000-0000-000000000004","source":"m3_fixture","terminal_digest":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","transfer_id":null,"v":1},"v":1}'
    check(debt_proof_preimage(golden) == golden_bytes, "fixed literal golden proof preimage")
    check(hashlib.sha256(golden_bytes).hexdigest() ==
          "df391efdf0f170fcd211282128f41d74bb6a47423677d384cb22765ca6953d6a",
          "fixed literal golden proof digest")
    candidate = acceptance_candidate(s)
    record = candidate["record"]
    preimage = debt_proof_preimage(record)
    check(hashlib.sha256(preimage).hexdigest() == debt_proof_digest(record), "independent proof hash")
    reordered = TrustedDebtRecord.from_mapping(dict(reversed(list(record.to_mapping().items()))))
    check(debt_proof_digest(reordered) == debt_proof_digest(record), "object key order preserves digest")
    payload_mapping = scalar(s.scratch, "SELECT quiescence_payload FROM v28.evidence_refs WHERE evidence_id=%s",
                             (candidate["evidence"],))
    payload = QuiescencePayload.from_mapping(payload_mapping)
    first = dict(payload.dispatches[0].to_mapping(), dispatch_id="00000000-0000-0000-0000-000000000001")
    second = dict(first, dispatch_id="00000000-0000-0000-0000-000000000002")
    for dispatches in ([first, first], [second, first]):
        try:
            QuiescencePayload.from_mapping(dict(payload_mapping, dispatches=dispatches))
        except (TypeError, ValueError):
            check(True, "duplicate or reordered dispatch proof rejected")
        else:
            raise AssertionError("duplicate/reordered dispatch proof accepted")
    changes = [
        dataclasses.replace(record, source=ProofSource.V28_PG_NO_SEND),
        dataclasses.replace(record, producer_principal=uid()),
        dataclasses.replace(record, observed_at="2000-01-01T00:00:00.000000Z"),
        dataclasses.replace(record, session_id=uid()),
        dataclasses.replace(record, card_revision=record.card_revision + 1),
        dataclasses.replace(record, owner_fence=record.owner_fence + 1),
        dataclasses.replace(record, debt=DebtFacts(True, False, (), ())),
    ]
    check(all(debt_proof_digest(item) != debt_proof_digest(record) for item in changes),
          "proof identity revision fence and debt changes alter digest")
    count = scalar(s.scratch, "SELECT count(*) FROM v28.debt_proof_records")
    backdated = dataclasses.replace(record, observed_at="2000-01-01T00:00:00.000000Z")
    candidate["authority"]._issued.add(debt_proof_digest(backdated))
    rejected_backdated = s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
        request_key=uid(), input={"kind": "fixture", "card_id": None,
        "expected_card_revision": None, "claim_id": None, "expected_claim_epoch": None,
        "transfer_id": None, "dispatch_id": None, "expected_dispatch_owner_fence": None,
        "record": backdated.to_mapping()}), s.executor.internal_authority)
    check(code(rejected_backdated) == "evidence_stale", "backdated fixture proof is rejected")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.debt_proof_records") == count,
          "backdated proof creates no row")
    mapping = record.to_mapping()
    for mutate in (
        lambda value: value.pop("debt"),
        lambda value: value["debt"].pop("pending_work"),
        lambda value: value["debt"].__setitem__("pending_work", None),
        lambda value: value["debt"].__setitem__("unknown", False),
        lambda value: value.__setitem__("unknown", "field"),
    ):
        invalid = dict(mapping)
        invalid["debt"] = dict(mapping["debt"])
        mutate(invalid)
        try:
            TrustedDebtRecord.from_mapping(invalid)
        except (TypeError, ValueError):
            check(True, "closed proof DTO rejects invalid facts")
        else:
            raise AssertionError("invalid proof DTO accepted")
    count = scalar(s.scratch, "SELECT count(*) FROM v28.debt_proof_records")
    forged = dataclasses.replace(record, debt=DebtFacts(False, False, (str(uuid.uuid4()),), ()))
    result = s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
        request_key=uid(), input={"kind": "fixture", "card_id": None,
        "expected_card_revision": None, "claim_id": None, "expected_claim_epoch": None,
        "transfer_id": None, "dispatch_id": None, "expected_dispatch_owner_fence": None,
        "record": forged.to_mapping()}), s.executor.internal_authority)
    check(code(result) == "permission_denied", "nonempty debt fixture record is not issuer-authorized")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.debt_proof_records") == count,
          "forged proof creates no trusted fact")
    for changed in (
            dataclasses.replace(record, transfer_id=uid()),
            dataclasses.replace(record, execution_receipt_id=uid()),
            dataclasses.replace(record, run_id=uid()),
            dataclasses.replace(record, producer_principal=uid())):
        rejected = s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
            request_key=uid(), input={"kind": "fixture", "card_id": None,
            "expected_card_revision": None, "claim_id": None, "expected_claim_epoch": None,
            "transfer_id": None, "dispatch_id": None, "expected_dispatch_owner_fence": None,
            "record": changed.to_mapping()}), s.executor.internal_authority)
        check(code(rejected) == "permission_denied", "wrong issuer/transfer/receipt/run is not issued")
    try:
        s.executor.execute_internal("debt_proof_record", req(DebtProofRecordRequest,
            request_key=uid(), input={"kind": "fixture", "card_id": None,
            "expected_card_revision": None, "claim_id": None, "expected_claim_epoch": None,
            "transfer_id": None, "dispatch_id": None, "expected_dispatch_owner_fence": None,
            "record": record.to_mapping()}), object())
    except AuthorizationError:
        check(True, "unprivileged proof capability rejected")
    else:
        raise AssertionError("unprivileged proof capability accepted")
    chosen = s.executor.execute_internal("debt_proof_record", {
        "request_key": uid(), "input": {"kind": "fixture", "card_id": None,
        "expected_card_revision": None, "claim_id": None, "expected_claim_epoch": None,
        "transfer_id": None, "dispatch_id": None, "expected_dispatch_owner_fence": None,
        "proof_digest": debt_proof_digest(record), "record": record.to_mapping()}},
        s.executor.internal_authority)
    check(code(chosen) == "invalid_args", "caller-chosen proof digest is closed out")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.debt_proof_records") == count,
          "all rejected proof requests create no trusted fact")
    public = s.execute("debt_proof_record", {"request_key": uid(), "input": {}})
    check(code(public) == "invalid_args", "public proof route absent")
    connection = s.scratch.connect(service=False)
    try:
        with connection.cursor() as cur:
            cur.execute("SET ROLE v28_owner")
            try:
                cur.execute("UPDATE v28.debt_proof_records SET producer_agent='owner' WHERE proof_digest=decode(%s,'hex')",
                            (debt_proof_digest(record),))
                connection.commit()
            except Exception as exc:
                check(getattr(exc, "pgcode", None) == "23514", "owner proof row mutation fails 23514")
                connection.rollback()
            else:
                raise AssertionError("owner mutated proof row")
    finally:
        connection.close()
    print("[passed] proof_canonicalization_and_authority")


def test_reclaim_atomic_owner_epoch_paths(s):
    from v28.contracts import (CardReclaimBeginRequest, CardReclaimFinishRequest,
        CardSubmitRequest, DispatchStartRequest, EvidenceAttachRequest, EvidenceInput)
    card = s.card()
    created, row = executed_dispatch(s, card)
    revision = revision_of(s, card["card"])
    old_review = review_evidence(s, card, revision, card["claim"]["claim_id"], 1)
    transfer_id, new_claim_id = uid(), uid()
    begin_value = dict(request_key=uid(), card_id=card["card"],
        expected_card_revision=revision, transfer_id=transfer_id,
        old_claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        new_claim_id=new_claim_id, new_owner_agent="agent-b", lease_ms=60000)
    extra = dict(begin_value, actor_principal=uid())
    check(code(s.execute("card_reclaim_begin", extra)) == "invalid_args",
          "caller actor field is closed")
    check(code(s.execute("card_reclaim_begin", dict(begin_value, new_owner_agent="missing"), "coordinator"))
          == "permission_denied", "missing target mapping fails")
    coordinator = s.identities["subject-coordinator"]
    s.registry._bindings["subject-coordinator"] = dataclasses.replace(coordinator, may_assign_agents=False)
    try:
        unauthorized = s.execute("card_reclaim_begin", begin_value, "coordinator")
        check(code(unauthorized) == "permission_denied",
              f"unauthorized assignment fails: {unauthorized.envelope}")
    finally:
        s.registry._bindings["subject-coordinator"] = coordinator
    check(scalar(s.scratch, "SELECT count(*) FROM v28.claim_transfers WHERE transfer_id=%s",
                 (transfer_id,)) == 0, "failed begins mutate nothing")
    begin_value["request_key"] = uid()
    begun = ok(s.execute("card_reclaim_begin", req(CardReclaimBeginRequest, **begin_value), "coordinator"),
               "reclaim begin")
    check(begun["state"] == "quiescing" and list(begun["captured_dispatch_ids"]) == [created["dispatch_id"]],
          "begin captures exact dispatch set")
    check(scalar(s.scratch, "SELECT state FROM v28.development_claims WHERE claim_id=%s",
                 (card["claim"]["claim_id"],)) == "quiescing", "old claim quiescing")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s AND claim_id=%s",
                 (card["card"], card["claim"]["claim_id"])) == 1, "begin keeps paths held")
    from v28.contracts import CardDropRequest
    drop_decision, _ = append_decision(s, card, "card_drop")
    before = _held_snapshot(s, card)
    blocked_drop = s.execute("card_drop", req(CardDropRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=begun["card_revision"], reason="open transfer",
        decision_id=drop_decision, claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=uid()), "coordinator")
    check(code(blocked_drop) == "invalid_state" and _held_snapshot(s, card) == before,
          "open transfer blocks drop without mutation")
    old_fence = int(row["owner_fence"])
    check(s.fence(created["dispatch_id"]) == old_fence + 1, "begin fences old dispatch owner")
    old_submit = s.execute("card_submit", req(CardSubmitRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=begun["card_revision"],
        claim_id=card["claim"]["claim_id"], expected_claim_epoch=1, evidence_ids=[old_review]))
    check(not old_submit.envelope.ok, "old owner submit fenced")
    old_start = s.execute("dispatch_start", req(DispatchStartRequest, request_key=uid(),
        dispatch_id=created["dispatch_id"], expected_dispatch_owner_fence=old_fence))
    check(code(old_start) == "stale_owner_fence", "old owner dispatch fenced")
    old_evidence = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=EvidenceInput(uid(), card["card"], "review", hashlib.sha256(b"old").hexdigest(),
        None, "trusted://old", None, None, None, None, None, None, None, None, None, None, None),
        expected_card_revision=begun["card_revision"], claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1))
    check(code(old_evidence) == "stale_epoch", "old owner evidence fenced")
    old_settle = s.execute("dispatch_settle", req(DispatchSettleRequest, request_key=uid(),
        dispatch_id=created["dispatch_id"], expected_dispatch_owner_fence=old_fence,
        expected_claim_epoch=1, terminal_evidence_id=None, usage="spent"), "coordinator")
    check(code(old_settle) == "stale_owner_fence", "old owner settlement fenced")
    settle_dispatch(s, created, row, fence=old_fence + 1)
    authority = enable_scratch_proof_authority(s.executor, s.scratch, s.n1)
    record = authority.issue(s.executor, dispatch_id=created["dispatch_id"],
        card_revision=begun["card_revision"], claim_id=card["claim"]["claim_id"],
        claim_epoch=1, transfer_id=transfer_id)
    evidence_id, _ = quiescence_evidence(s, card, begun["card_revision"], [record],
        claim_id=card["claim"]["claim_id"], epoch=1, transfer_id=transfer_id)
    finish_value = dict(request_key=uid(), card_id=card["card"],
        expected_card_revision=begun["card_revision"], transfer_id=transfer_id,
        expected_claim_epoch=1, quiescence_evidence_id=evidence_id)
    stale = s.execute("card_reclaim_finish", req(CardReclaimFinishRequest,
        **dict(finish_value, request_key=uid(), expected_claim_epoch=2)), "coordinator")
    check(code(stale) == "stale_epoch", "stale finish epoch fails")
    mismatched = s.execute("card_reclaim_finish", req(CardReclaimFinishRequest,
        **dict(finish_value, request_key=uid(), quiescence_evidence_id=uid())), "coordinator")
    check(code(mismatched) == "quiescence_required", "mismatched finish proof fails")
    target = s.identities["subject-agent-b"]
    s.registry._bindings["subject-agent-b"] = dataclasses.replace(target, principal=uid())
    try:
        changed = s.execute("card_reclaim_finish", req(CardReclaimFinishRequest,
            **dict(finish_value, request_key=uid())), "coordinator")
        check(code(changed) == "permission_denied", "changed target mapping fails finish")
    finally:
        s.registry._bindings["subject-agent-b"] = target
    check(scalar(s.scratch, "SELECT state FROM v28.claim_transfers WHERE transfer_id=%s",
                 (transfer_id,)) == "quiescing", "failed finishes keep transfer open")
    finished = ok(s.execute("card_reclaim_finish", req(CardReclaimFinishRequest,
        **dict(finish_value, request_key=uid())), "coordinator"),
                  "reclaim finish")
    check(finished["claim_id"] == new_claim_id and finished["claim_epoch"] == 2,
          "finish creates old_epoch+1 claim")
    check(scalar(s.scratch, "SELECT state FROM v28.development_claims WHERE claim_id=%s",
                 (card["claim"]["claim_id"],)) == "released", "old claim released atomically")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s AND claim_id=%s AND claim_epoch=2",
                 (card["card"], new_claim_id)) == 1, "paths rebound to new owner epoch")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s AND claim_id=%s",
                 (card["card"], card["claim"]["claim_id"])) == 0, "no old path ownership remains")
    new_dispatch = s.create(dict(card, revision=finished["card_revision"]), agent="agent-b",
        claim_id=new_claim_id, expected_claim_epoch=2,
        expected_epic_revision=int(scalar(s.scratch, "SELECT revision FROM v28.epics WHERE epic_id=%s",
                                          (card["epic"],))))
    ok(new_dispatch, "new owner dispatch admitted")
    print("[passed] reclaim_atomic_owner_epoch_paths")


def make_target_epic(s):
    epic, spec = uid(), uid()
    ok(s.execute("epic_open", req(EpicOpenRequest, request_key=uid(), epic_id=epic,
        title="Target", scope={}, non_goals=[], acceptance_policy=AcceptancePolicy(False)), "coordinator"), "target epic")
    brief = b"target spec"
    ok(s.execute("spec_revision_create", req(SpecRevisionCreateRequest, request_key=uid(),
        epic_id=epic, expected_epic_revision=1, spec_revision_id=spec,
        parent_revision_id=None, brief_bytes_base64=base64.b64encode(brief).decode(),
        media_type="text/plain", git_uri=None, git_commit=None), "coordinator"), "target spec")
    ok(s.execute("spec_approve", req(SpecApproveRequest, request_key=uid(), epic_id=epic,
        expected_epic_revision=2, spec_revision_id=spec,
        approval_ref=ApprovalRef("trusted://target", hashlib.sha256(brief).hexdigest(), None),
        review_evidence_ids=[]), "admin"), "target approval")
    return epic, spec, 3


def append_decision(s, card, operation, **scope):
    from v28.contracts import DecisionAppendRequest
    decision_id = uid()
    revision = int(scalar(s.scratch, "SELECT revision FROM v28.epics WHERE epic_id=%s", (card["epic"],)))
    value = {"operation": operation, "card_id": card["card"], **scope}
    ok(s.execute("decision_append", req(DecisionAppendRequest, request_key=uid(),
        decision_id=decision_id, epic_id=card["epic"], expected_epic_revision=revision,
        supersedes_id=None, reason=operation, scope=value,
        content_bytes_base64=base64.b64encode(operation.encode()).decode(),
        media_type="text/plain"), "coordinator"), "decision")
    return decision_id, revision + 1


def ready_unclaimed(s):
    card = s.card()
    evidence_id, _ = quiescence_evidence(s, card, 3, [])
    ok(s.execute("card_release", req(CardReleaseRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=3, claim_id=card["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=evidence_id)), "empty release")
    return card


def test_drop_and_move_positive_and_failures(s):
    from v28.contracts import CardBlockRequest, CardDropRequest, CardMoveRequest
    card = ready_unclaimed(s)
    decision_id, epic_revision = append_decision(s, card, "card_drop")
    dropped = ok(s.execute("card_drop", req(CardDropRequest, request_key=uid(),
        card_id=card["card"], expected_card_revision=4, reason="drop", decision_id=decision_id,
        claim_id=None, expected_claim_epoch=None, quiescence_evidence_id=None), "coordinator"), "drop")
    check(dropped["status"] == "dropped" and dropped["revision"] == 5, "drop advances once")
    bad = ready_unclaimed(s)
    before = _held_snapshot(s, bad)
    wrong = s.execute("card_drop", req(CardDropRequest, request_key=uid(), card_id=bad["card"],
        expected_card_revision=4, reason="bad", decision_id=decision_id,
        claim_id=None, expected_claim_epoch=None, quiescence_evidence_id=None), "coordinator")
    check(code(wrong) == "permission_denied" and _held_snapshot(s, bad) == before,
          "bad drop decision leaves prior state")
    stale = s.execute("card_drop", req(CardDropRequest, request_key=uid(), card_id=bad["card"],
        expected_card_revision=3, reason="stale", decision_id=uid(),
        claim_id=None, expected_claim_epoch=None, quiescence_evidence_id=None), "coordinator")
    check(code(stale) == "stale_revision", "bad drop CAS rejected")
    source = ready_unclaimed(s)
    target_epic, target_spec, target_revision = make_target_epic(s)
    move_decision, source_epic_revision = append_decision(s, source, "card_move")
    move_id, target_card = uid(), uid()
    move_value = dict(request_key=uid(), move_id=move_id, card_id=source["card"],
        expected_card_revision=4, expected_source_epic_revision=source_epic_revision,
        target_epic_id=target_epic, expected_target_epic_revision=target_revision,
        target_card_id=target_card, target_spec_revision_id=target_spec, reason="move",
        decision_id=move_decision, claim_id=None, expected_claim_epoch=None,
        quiescence_evidence_id=None)
    bad_move = s.execute("card_move", req(CardMoveRequest, **dict(move_value, expected_card_revision=3)), "coordinator")
    check(code(bad_move) == "stale_revision", "bad move CAS rejected")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.cards WHERE card_id=%s", (target_card,)) == 0,
          "bad move creates no target")
    move_value["request_key"] = uid()
    moved = ok(s.execute("card_move", req(CardMoveRequest, **move_value), "coordinator"), "move")
    check(moved["source_revision"] == 5 and moved["target_revision"] == 1, "move revisions")
    check(scalar(s.scratch, "SELECT epic_id FROM v28.cards WHERE card_id=%s", (source["card"],))
          == source["epic"], "move preserves source Epic identity")
    check(scalar(s.scratch, "SELECT status||':'||revision FROM v28.cards WHERE card_id=%s", (target_card,))
          == "proposed:1", "target starts proposed revision one")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (target_card,)) == 1,
          "target has only move event and no prior history")
    for table in ("development_claims", "dispatch_intents", "evidence_refs", "gate_results"):
        column = "card_id"
        check(scalar(s.scratch, f"SELECT count(*) FROM v28.{table} WHERE {column}=%s", (target_card,)) == 0,
              f"target has no {table} history")
    row = scalar(s.scratch, "SELECT source_epic_id::text||':'||target_epic_id::text||':'||target_spec_revision_id::text FROM v28.card_moves WHERE move_id=%s", (move_id,))
    check(row == f"{source['epic']}:{target_epic}:{target_spec}", "card_moves records identities")
    retained = s.card()
    created, dispatch_row = executed_dispatch(s, retained)
    settle_dispatch(s, created, dispatch_row)
    blocked = ok(s.execute("card_block", req(CardBlockRequest, request_key=uid(),
        card_id=retained["card"], expected_card_revision=revision_of(s, retained["card"]),
        claim_id=retained["claim"]["claim_id"], expected_claim_epoch=1, reason="hold",
        release_claim=False, quiescence_evidence_id=None)), "retained block")
    authority = enable_scratch_proof_authority(s.executor, s.scratch, s.n1)
    record = authority.issue(s.executor, dispatch_id=created["dispatch_id"],
        card_revision=blocked["revision"], claim_id=retained["claim"]["claim_id"], claim_epoch=1)
    evidence_id, _ = quiescence_evidence(s, retained, blocked["revision"], [record])
    drop_decision, _ = append_decision(s, retained, "card_drop")
    before = _held_snapshot(s, retained)
    bad_proof = s.execute("card_drop", req(CardDropRequest, request_key=uid(),
        card_id=retained["card"], expected_card_revision=blocked["revision"], reason="bad proof",
        decision_id=drop_decision, claim_id=retained["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=uid()), "coordinator")
    check(code(bad_proof) == "quiescence_required" and _held_snapshot(s, retained) == before,
          "bad retained-drop proof leaves prior state")
    dropped_retained = ok(s.execute("card_drop", req(CardDropRequest, request_key=uid(),
        card_id=retained["card"], expected_card_revision=blocked["revision"], reason="drop held",
        decision_id=drop_decision, claim_id=retained["claim"]["claim_id"], expected_claim_epoch=1,
        quiescence_evidence_id=evidence_id), "coordinator"), "drop retained claim")
    check(dropped_retained["status"] == "dropped", "retained drop uses shared proof")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s",
                 (retained["card"],)) == 0, "retained drop releases paths")
    residual = s.card()
    ok(s.create(residual), "residual intent seed")
    connection = s.scratch.connect(service=True)
    try:
        with connection.cursor() as cur:
            cur.execute("UPDATE v28.development_claims SET state='released' WHERE claim_id=%s",
                        (residual["claim"]["claim_id"],))
            cur.execute("DELETE FROM v28.path_claims WHERE card_id=%s", (residual["card"],))
            cur.execute("UPDATE v28.cards SET status='ready', revision=5, current_claim_id=NULL WHERE card_id=%s",
                        (residual["card"],))
        connection.commit()
    finally:
        connection.close()
    residual_decision, _ = append_decision(s, residual, "card_drop")
    before = _held_snapshot(s, residual)
    residual_drop = s.execute("card_drop", req(CardDropRequest, request_key=uid(),
        card_id=residual["card"], expected_card_revision=5, reason="residual",
        decision_id=residual_decision, claim_id=None, expected_claim_epoch=None,
        quiescence_evidence_id=None), "coordinator")
    check(code(residual_drop) == "quiescence_required" and _held_snapshot(s, residual) == before,
          "no-claim drop still rejects residual intent and held quota")
    print("[passed] drop_and_move_positive_and_failures")


def test_gate_freshness_and_waiver(s):
    from v28.contracts import (AcceptanceCommand, CardAcceptRequest, GateWaiveRequest,
        Workspace, dto_digest)
    from v28.control.gates import build_gate_input
    candidate = acceptance_candidate(s)
    card = candidate["card"]
    connection = s.scratch.connect(service=True)
    try:
        from v28.storage.repository import Repository
        repository = Repository(connection)
        with repository.transaction():
            card_row = repository.card_snapshot(card["card"])
            spec_row = repository.spec_revision(card["spec"])
            definition = repository.gate_definition(card["gate"], 1)
            required = repository.required_gates(card["card"])[0]
            evidence_rows = [{"evidence_id": uid(), "artifact_hash": hashlib.sha256(b"a").digest()},
                             {"evidence_id": uid(), "artifact_hash": hashlib.sha256(b"b").digest()}]
            class FakeRepository:
                def __init__(self, spec, definition):
                    self.spec, self.definition = spec, definition
                def spec_revision(self, _spec_id):
                    return self.spec
                def gate_definition(self, _gate_id, _version):
                    return self.definition
            base = build_gate_input(FakeRepository(spec_row, definition), card_row,
                                    required, WORKSPACE, evidence_rows)
            variants = []
            variants.append(build_gate_input(FakeRepository(dict(spec_row, content_hash=b"x" * 32), definition),
                card_row, required, WORKSPACE, evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, definition),
                dict(card_row, revision=card_row["revision"] + 1), required, WORKSPACE, evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, definition), card_row, required,
                Workspace(REPO, "other", "c" * 40, WORKSPACE.head_commit), evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, definition), card_row, required,
                Workspace(REPO, "fixture-worktree", WORKSPACE.base_commit, "d" * 40), evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, definition),
                dict(card_row, acceptance_commands=[{"argv": ["different"]}]), required,
                WORKSPACE, evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, definition), card_row, required,
                WORKSPACE, list(reversed(evidence_rows))))
            variants.append(build_gate_input(FakeRepository(spec_row, dict(definition,
                gate_definition_id=uid())), card_row, dict(required, gate_definition_id=uid()),
                WORKSPACE, evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, dict(definition, version=2)),
                card_row, dict(required, gate_version=2), WORKSPACE, evidence_rows))
            variants.append(build_gate_input(FakeRepository(spec_row, dict(definition,
                predicate_digest=b"y" * 32)), card_row, required, WORKSPACE, evidence_rows))
            check(all(dto_digest(item) != dto_digest(base) for item in variants),
                  "every GateInput dimension changes digest")
    finally:
        connection.rollback(); connection.close()
    changed_workspace = Workspace(REPO, "fixture-worktree", "c" * 40, WORKSPACE.head_commit)
    stale = s.execute("card_accept", req(CardAcceptRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, workspace=changed_workspace,
        gate_result_ids=[candidate["gate"]], quiescence_evidence_id=candidate["evidence"]), "coordinator")
    check(code(stale) == "evidence_stale", "workspace change stales stored gate at acceptance")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.gate_results WHERE gate_result_id=%s",
                 (candidate["gate"],)) == 1, "stale gate remains stored")
    original_write = s.executor._write
    original_attestation = s.executor.eligibility_attestation
    in_write = [False]
    allowed_head = [WORKSPACE.head_commit]
    def tracked_write(*args, **kwargs):
        in_write[0] = True
        try:
            return original_write(*args, **kwargs)
        finally:
            in_write[0] = False
    def verifying_head(repo_id, worktree_ref, base_commit, head_commit):
        check(not in_write[0], "workspace verifier runs outside DB transaction")
        return head_commit == allowed_head[0]
    s.executor._write = tracked_write
    s.executor.eligibility_attestation = EligibilityAttestation(frozenset(), True, verifying_head)
    try:
        gate_result(s, card, candidate["revision"])
        allowed_head[0] = "f" * 40
        before = _held_snapshot(s, card)
        changed_head = s.execute("card_accept", req(CardAcceptRequest, request_key=uid(),
            card_id=card["card"], expected_card_revision=candidate["revision"],
            claim_id=card["claim"]["claim_id"], expected_claim_epoch=1, workspace=WORKSPACE,
            gate_result_ids=[candidate["gate"]], quiescence_evidence_id=candidate["evidence"]),
            "coordinator")
        check(code(changed_head) == "evidence_stale", "acceptance re-preverifies current head")
        check(_held_snapshot(s, card) == before, "stale workspace acceptance preserves state")
    finally:
        s.executor._write = original_write
        s.executor.eligibility_attestation = original_attestation
    waiver_decision, _ = append_decision(s, card, "gate_waive",
        gate_definition_id=card["gate"], gate_version=1,
        input_digest=scalar(s.scratch, "SELECT encode(input_digest,'hex') FROM v28.gate_results WHERE gate_result_id=%s",
                            (candidate["gate"],)))
    waived_id = uid()
    waived = s.execute("gate_waive", req(GateWaiveRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], gate=GateRef(card["gate"], 1), workspace=WORKSPACE,
        gate_result_id=waived_id, ordered_evidence_ids=[], waiver_decision_id=waiver_decision), "admin")
    check(ok(waived, "waiver")["status"] == "waived", "authorized current waiver")
    denied = s.execute("gate_waive", req(GateWaiveRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], gate=GateRef(card["gate"], 1), workspace=WORKSPACE,
        gate_result_id=uid(), ordered_evidence_ids=[], waiver_decision_id=waiver_decision), "coordinator")
    check(code(denied) == "permission_denied", "coordinator cannot waive")
    stale_decision, _ = append_decision(s, card, "gate_waive", gate_definition_id=card["gate"],
        gate_version=1, input_digest="0" * 64)
    stale_waiver = s.execute("gate_waive", req(GateWaiveRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], gate=GateRef(card["gate"], 1), workspace=WORKSPACE,
        gate_result_id=uid(), ordered_evidence_ids=[], waiver_decision_id=stale_decision), "admin")
    check(code(stale_waiver) == "waiver_invalid", "stale waiver digest rejected")
    accept_value = req(CardAcceptRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, workspace=WORKSPACE, gate_result_ids=[waived_id],
        quiescence_evidence_id=candidate["evidence"])
    accepted = s.execute("card_accept", accept_value, "coordinator")
    check(ok(accepted, "waived acceptance")["status"] == "done", "current waiver satisfies exact GateInput")
    accept_attestation = s.executor.eligibility_attestation
    s.executor.eligibility_attestation = EligibilityAttestation(
        frozenset(), True, lambda *args: False)
    try:
        replay = s.execute("card_accept", accept_value, "coordinator")
    finally:
        s.executor.eligibility_attestation = accept_attestation
    check(replay.envelope.ok and replay.envelope.disposition == "replay",
          "committed accept replay skips external workspace preflight")
    check(replay.envelope.result["status"] == "done", "accept replay returns original success")
    print("[passed] gate_freshness_and_waiver")


def test_accept_reject_race_replay_and_rollback(s):
    candidate = acceptance_candidate(s)
    card = candidate["card"]
    accept_value = req(CardAcceptRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, workspace=WORKSPACE, gate_result_ids=[candidate["gate"]],
        quiescence_evidence_id=candidate["evidence"])
    reject_value = req(CardRejectRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, reason="race")
    barrier = threading.Barrier(2)
    results = []
    def racer(verb, value):
        barrier.wait()
        results.append((verb, value, s.execute(verb, value, "coordinator")))
    threads = [threading.Thread(target=racer, args=("card_accept", accept_value)),
               threading.Thread(target=racer, args=("card_reject", reject_value))]
    for thread in threads: thread.start()
    for thread in threads: thread.join()
    check(sum(item[2].envelope.ok for item in results) == 1, "accept/reject race one winner")
    check(sum(code(item[2]) == "stale_revision" for item in results) == 1,
          "accept/reject race one stale_revision")
    winner = next(item for item in results if item[2].envelope.ok)
    before = (scalar(s.scratch, "SELECT count(*) FROM v28.events"),
              scalar(s.scratch, "SELECT count(*) FROM v28.command_receipts"))
    replay = s.execute(winner[0], winner[1], "coordinator")
    check(replay.envelope.ok and replay.envelope.disposition == "replay", "race winner replay")
    check(before == (scalar(s.scratch, "SELECT count(*) FROM v28.events"),
                     scalar(s.scratch, "SELECT count(*) FROM v28.command_receipts")),
          "race replay adds no effects")
    candidate = acceptance_candidate(s)
    card = candidate["card"]
    accept_value = req(CardAcceptRequest, request_key=uid(), card_id=card["card"],
        expected_card_revision=candidate["revision"], claim_id=card["claim"]["claim_id"],
        expected_claim_epoch=1, workspace=WORKSPACE, gate_result_ids=[candidate["gate"]],
        quiescence_evidence_id=candidate["evidence"])
    before = _held_snapshot(s, card)
    events_before = scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (card["card"],))
    original = s.executor._before_commit
    s.executor._before_commit = lambda: (_ for _ in ()).throw(RuntimeError("rollback before receipt"))
    try:
        rolled_back = s.execute("card_accept", accept_value, "coordinator")
    finally:
        s.executor._before_commit = original
    check(code(rolled_back) == "unknown", "pre-receipt rollback is unknown")
    check(_held_snapshot(s, card) == before, "rollback leaves card claim paths revision unchanged")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (card["card"],))
          == events_before, "rollback leaves no partial event")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.path_claims WHERE card_id=%s", (card["card"],)) == 1,
          "rollback keeps path claim")
    print("[passed] accept_reject_race_replay_and_rollback")


def test_usage_settlement_edges(s):
    candidate = acceptance_candidate(s)
    created, row = candidate["created"], candidate["row"]
    reservation = scalar(s.scratch, "SELECT reservation_id FROM v28.dispatch_intents WHERE dispatch_id=%s",
                         (created["dispatch_id"],))
    effects = scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE reservation_id=%s", (reservation,))
    spend_effect = scalar(s.scratch, "SELECT effect_id::text FROM v28.quota_events WHERE reservation_id=%s AND kind='spend'", (reservation,))
    check(spend_effect == str(uuid.uuid5(uuid.NAMESPACE_URL, f"v28/quota/{reservation}/spend")),
          "settlement spend effect id is deterministic")
    events = scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (created["dispatch_id"],))
    duplicate = settle_dispatch(s, created, row)
    check(duplicate["reservation_state"] == "spent", "duplicate spend remains spent")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.quota_events WHERE reservation_id=%s", (reservation,))
          == effects, "duplicate spend has one quota effect")
    check(scalar(s.scratch, "SELECT count(*) FROM v28.events WHERE aggregate_id=%s", (created["dispatch_id"],))
          == events, "duplicate settlement adds no event")
    contradictory = s.execute("dispatch_settle", req(DispatchSettleRequest, request_key=uid(),
        dispatch_id=created["dispatch_id"], expected_dispatch_owner_fence=s.fence(created["dispatch_id"]),
        expected_claim_epoch=1, terminal_evidence_id=None, usage="released"), "coordinator")
    check(code(contradictory) == "settlement_conflict", "contradictory settlement rejects")
    unknown_card = s.card()
    unknown_created = ok(s.create(unknown_card), "unknown create")
    unknown_submitted = ok(s.submit(unknown_created), "unknown submit")
    s.api.start_fault = "timeout"
    ok(s.start(unknown_submitted), "ambiguous start")
    s.api.start_fault = None
    unknown = s.execute("dispatch_settle", req(DispatchSettleRequest, request_key=uid(),
        dispatch_id=unknown_created["dispatch_id"],
        expected_dispatch_owner_fence=s.fence(unknown_created["dispatch_id"]),
        expected_claim_epoch=1, terminal_evidence_id=None, usage="spent"), "coordinator")
    check(code(unknown) == "dispatch_unknown", "unknown usage cannot settle")
    check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                 (unknown_created["dispatch_id"],)) == "held", "unknown usage remains held")
    pending_card = s.card(predicate=PredicateSpec(("test",), False))
    pending_revision, _ = submit_review(s, pending_card)
    _pending_gate, pending_result = gate_result(s, pending_card, pending_revision)
    check(pending_result["status"] == "pending", "missing required evidence kind is pending")
    failed_card = s.card(predicate=PredicateSpec((), True))
    failed_created, failed_row = executed_dispatch(s, failed_card)
    settle_dispatch(s, failed_created, failed_row)
    failed_revision, _ = submit_review(s, failed_card)
    command_id = command_evidence(s, failed_card, failed_revision, 1)
    failed_gate, failed_result = gate_result(s, failed_card, failed_revision, [command_id])
    check(failed_result["status"] == "failed", "verified nonzero command exit fails gate")
    accepted = s.execute("card_accept", req(CardAcceptRequest, request_key=uid(),
        card_id=failed_card["card"], expected_card_revision=failed_revision,
        claim_id=failed_card["claim"]["claim_id"], expected_claim_epoch=1, workspace=WORKSPACE,
        gate_result_ids=[failed_gate], quiescence_evidence_id=uid()), "coordinator")
    check(code(accepted) == "gate_unsatisfied", f"gate failure prevents done after spend: {accepted.envelope}")
    check(scalar(s.scratch, "SELECT status FROM v28.cards WHERE card_id=%s", (failed_card["card"],))
          == "review", "failed acceptance keeps review")
    check(scalar(s.scratch, "SELECT state FROM v28.quota_reservations WHERE dispatch_id=%s",
                 (failed_created["dispatch_id"],)) == "spent", "known usage stays spent")
    print("[passed] usage_settlement_edges")


def test_evidence_authority_and_preflight(s):
    from v28.contracts import CardAcceptRequest, EvidenceAttachRequest, EvidenceInput
    owner = s.card()
    owner_created, owner_row = executed_dispatch(s, owner)
    settle_dispatch(s, owner_created, owner_row)
    foreign = s.card()
    foreign_created, foreign_row = executed_dispatch(s, foreign)
    settle_dispatch(s, foreign_created, foreign_row)
    revision = revision_of(s, owner["card"])
    def review_value(card, dispatch_id=None, run_id=None, effect_id=None):
        evidence_id = uid()
        return EvidenceInput(evidence_id=evidence_id, card_id=card["card"], kind="review",
            artifact_hash=hashlib.sha256(b"authority").hexdigest(), artifact_blob_hash=None,
            external_uri="trusted://review/" + evidence_id, producer_dispatch_id=dispatch_id,
            producer_run_id=run_id, producer_effect_id=effect_id, command_digest=None,
            worktree_ref=None, base_commit=None, head_commit=None, exit_code=None,
            output_hash=None, git_head=None, quiescence_payload=None)
    denied = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=review_value(owner), expected_card_revision=revision, claim_id=None,
        expected_claim_epoch=None), "agent-b")
    check(code(denied) == "permission_denied", "null-claim agent Evidence is not a visibility bypass")
    coordinator = s.identities["subject-coordinator"]
    s.registry._bindings["subject-coordinator"] = dataclasses.replace(
        coordinator, epic_ids=frozenset({foreign["epic"]}))
    try:
        hidden = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
            evidence=review_value(owner), expected_card_revision=revision, claim_id=None,
            expected_claim_epoch=None), "coordinator")
        check(code(hidden) == "not_found_or_denied", "Evidence enforces Epic visibility")
    finally:
        s.registry._bindings["subject-coordinator"] = coordinator
    for label, dispatch_id, run_id, effect_id in (
            ("foreign dispatch", foreign_created["dispatch_id"], str(foreign_row["run_id"]), None),
            ("forged run", owner_created["dispatch_id"], uid(), None),
            ("forged effect", owner_created["dispatch_id"], str(owner_row["run_id"]), uid())):
        forged = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
            evidence=review_value(owner, dispatch_id, run_id, effect_id),
            expected_card_revision=revision, claim_id=owner["claim"]["claim_id"],
            expected_claim_epoch=1))
        check(code(forged) == "evidence_stale", f"Evidence rejects {label}")
    reservation = scalar(s.scratch, "SELECT reservation_id FROM v28.dispatch_intents WHERE dispatch_id=%s",
                         (owner_created["dispatch_id"],))
    effect_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"v28/quota/{reservation}/spend"))
    valid = s.execute("evidence_attach", req(EvidenceAttachRequest, request_key=uid(),
        evidence=review_value(owner, owner_created["dispatch_id"], str(owner_row["run_id"]), effect_id),
        expected_card_revision=revision, claim_id=owner["claim"]["claim_id"],
        expected_claim_epoch=1))
    ok(valid, "matching dispatch run receipt effect provenance")
    calls = [0]
    original_attestation = s.executor.eligibility_attestation
    s.executor.eligibility_attestation = EligibilityAttestation(
        frozenset(), True, lambda *args: calls.__setitem__(0, calls[0] + 1) or True)
    try:
        unauthenticated = s.executor.execute("card_accept", req(CardAcceptRequest,
            request_key=uid(), card_id=owner["card"], expected_card_revision=revision,
            claim_id=owner["claim"]["claim_id"], expected_claim_epoch=1, workspace=WORKSPACE,
            gate_result_ids=[], quiescence_evidence_id=uid()), ctx("missing"))
        check(code(unauthenticated) == "permission_denied" and calls[0] == 0,
              "unauthenticated preflight performs no verifier IO")
    finally:
        s.executor.eligibility_attestation = original_attestation
    original_write = s.executor._write
    in_write = [False]
    def tracked_write(*args, **kwargs):
        in_write[0] = True
        try:
            return original_write(*args, **kwargs)
        finally:
            in_write[0] = False
    def verifying_workspace(*args):
        check(not in_write[0], "Evidence workspace verifier runs outside DB transaction")
        return True
    s.executor._write = tracked_write
    s.executor.eligibility_attestation = EligibilityAttestation(
        frozenset(), True, verifying_workspace)
    try:
        command_evidence(s, owner, revision, 0)
    finally:
        s.executor._write = original_write
        s.executor.eligibility_attestation = original_attestation
    print("[passed] evidence_authority_and_preflight")


def main():
    with server_helper_scope(), scratch_pg() as scratch:
        with n1_harness(scratch, "m2", [{"kind": "final", "text": "done"}]) as n1:
            s = Slice(scratch, n1, "m2")
            test_concurrent_create(s)
            test_create_submit_crash(s)
            test_start_crash_and_provenance(s)
            test_definitive_no_send(s)
            test_paused_unknown(s)
            test_pg_only_recovery(s)
            test_pg_no_send_proof_release(s)
            test_start_preflight_and_terminal_cancel(s)
            test_redirected_cursor_reset(s)
            test_cold_reattach_reconcile(s)
        for label, vector in (("drive", test_drive_single_flight),
                              ("observe", test_pure_observation),
                              ("cancel", test_null_fence_fixed_cancel)):
            with n1_harness(scratch, label, active_script(), max_steps=16) as n1:
                vector(Slice(scratch, n1, label))
        for mode in ("running", "poll_fail", "binding_change"):
            with n1_harness(scratch, "stale-" + mode, active_script(), max_steps=16) as n1:
                test_stale_remote_cancel(Slice(scratch, n1, "stale-" + mode), (mode,))
        with n1_harness(scratch, "waiting", [
                {"kind": "interaction", "payload": {"prompt": "continue"}},
                {"kind": "final", "text": "answered"}]) as n1:
            test_waiting_configuration(Slice(scratch, n1, "waiting"))
        with n1_harness(scratch, "m3", [{"kind": "final", "text": "done"}]) as n1:
            s = Slice(scratch, n1, "m3")
            test_card_reject_and_empty_proof_accept(s)
            test_evidence_authority_and_preflight(s)
            test_fixture_and_production_boundary(s)
            test_proof_canonicalization_and_authority(s)
            test_reclaim_atomic_owner_epoch_paths(s)
            test_drop_and_move_positive_and_failures(s)
            test_gate_freshness_and_waiver(s)
            test_accept_reject_race_replay_and_rollback(s)
            test_usage_settlement_edges(s)
            from v28.tests import test_cli, test_git_export
            test_cli.run(s)
            test_git_export.run(s)
    print(f"[passed] v28 M2+M3 vertical slice; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
