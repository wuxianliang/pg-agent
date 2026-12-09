#!/usr/bin/env python3
"""V28 M2 dispatch/quota/V27 N1 vertical slice on scratch PG only."""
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
    CardCreateRequest, CardReadyRequest, CardReleaseRequest, Cursor, DispatchCancelRequest,
    DispatchCreateRequest, DispatchDriveRequest, DispatchFenceRequest, DispatchInput,
    DispatchObserveRequest, DispatchStartRequest, DispatchSubmitRequest, EpicOpenRequest,
    EpicPauseRequest, EvaluateDispatchRequest, GateDefinitionCreateRequest, GateRef,
    PathSpec, PredicateSpec, QuotaSetPolicyRequest, Observation, Snapshot, SpecApproveRequest, SpecRevisionCreateRequest, StartConfig,
    StartMessage, Workspace,
)
from v28.control.commands import BUILTIN_GATE_EVALUATOR_DIGEST
from v28.control.eligibility import EligibilityAttestation
from v28.control.ownership import AuthenticatedContext, ApplicationIdentity, StaticPrincipalRegistry
from v28.tests.harness import n1_harness, scratch_pg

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
            principal_map={self.identities["subject-agent-a"].principal: self.n1.principal},
            runtime_owner_registry=self.owner_registry,
            eligibility_attestation=EligibilityAttestation(frozenset(), True, lambda *args: True),
            **options)

    def execute(self, verb, value, agent="agent-a"):
        return self.service.execute(verb, value, ctx(agent))

    def card(self, path=None):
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
            predicate_spec=PredicateSpec((), False), evaluator_digest=BUILTIN_GATE_EVALUATOR_DIGEST),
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

    def create(self, card, key=None, **patch):
        self.quota(card)
        values = dict(request_key=key or uid(), dispatch_id=uid(), card_id=card["card"],
            claim_id=card["claim"]["claim_id"], expected_card_revision=card["revision"],
            expected_claim_epoch=1, expected_epic_revision=3, workspace=WORKSPACE,
            required_capabilities=[], start=StartConfig(ENDPOINT, INPUT, BUDGET, CATALOG),
            request_key_v27="v27-start-" + uid())
        values.update(patch)
        return self.execute("dispatch_create", req(DispatchCreateRequest, **values))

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
    print(f"[passed] v28 M2 vertical slice; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
