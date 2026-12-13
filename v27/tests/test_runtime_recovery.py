#!/usr/bin/env python3
"""Standalone N3 liveness and recovery gate for V27."""
from __future__ import annotations

import dataclasses
import json
import re
import socket
import sys
import tempfile
import threading
import urllib.request
import uuid
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.journal import HostJournal, JournalCorrupt  # noqa: E402
from v27.providers.base import (  # noqa: E402
    DispatchIdentity, ExecutionResult, GatewayDispatch, ProviderBudget, ProviderContract,
    expected_capability_audience_digest, issue_capability_handle, validate_handle_binding,
)
from v27.providers.fake import FakeExecutorGateway  # noqa: E402
from v27.providers.gateway import LegacyProviderProfile, ProviderContractRejection, ProviderGatewayAdmission, public_error_for_internal  # noqa: E402
from v27.runtime.liveness import LivenessMonitor, LivenessRejection  # noqa: E402
from v27.runtime.recovery import (  # noqa: E402
    JournalEvidence,
    RecoveryEvidenceError,
    RecoverySanitizer,
    assess_debt,
    classify_journal,
    uncertain_status_action,
    validate_recovery_admission,
)
from v27.session.models import canonical_digest  # noqa: E402
from v27.runtime.worker import RuntimeWorker  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def denial_code(fn) -> str | None:
    try:
        fn()
    except RecoveryEvidenceError as exc:
        return str(exc)
    except LivenessRejection as exc:
        return exc.code
    except Exception:
        return "wrong_exception"
    return None


class FakeClock:
    def __init__(self, now=0):
        self.now = now

    def __call__(self):
        return self.now


def test_liveness_monitor_vectors():
    clock = FakeClock(100)
    monitor = LivenessMonitor(clock_ms=clock, stale_after_ms=100)
    first = monitor.observe(1, "heartbeat")
    check(first.live and not first.progressing, "heartbeat must not be progress")
    check(first.last_kind == "heartbeat" and first.progress_sequence == 0, "heartbeat mutated progress fields")

    clock.now = 120
    progressed = monitor.observe(2, "progress", evidence_digest={"attempt": "a", "stage": "settled"})
    check(progressed.progressing and progressed.progress_sequence == 2, "progress evidence rejected")
    check(progressed.progress_digest is not None, "progress digest missing")

    check(denial_code(lambda: monitor.observe(2, "heartbeat")) == "stale_sequence",
          "old liveness sequence accepted")
    check(denial_code(lambda: monitor.observe(4, "heartbeat")) == "out_of_order_sequence",
          "out-of-order liveness sequence accepted")
    check(denial_code(lambda: monitor.observe(3, "progress", observed_at_ms=110, evidence_digest="x")) == "clock_regression",
          "clock-regressing pseudo-progress accepted")
    check(denial_code(lambda: monitor.observe(3, "progress")) == "invalid_signal",
          "progress without evidence accepted")
    check(denial_code(lambda: monitor.observe(True, "heartbeat")) == "invalid_signal",
          "boolean liveness sequence accepted")
    check(monitor.snapshot().last_sequence == 2, "rejected signals mutated liveness state")

    clock.now = 250
    stale = monitor.snapshot()
    check(not stale.live and not stale.progressing, "stale owner still claimed live/progressing")
    heartbeat = monitor.emit_heartbeat()
    check(heartbeat.live and not heartbeat.progressing, "heartbeat masqueraded as fresh progress")
    check(heartbeat.progress_sequence == 2 and heartbeat.last_kind == "heartbeat",
          "heartbeat advanced progress sequence")
    check(heartbeat.heartbeat_only, "heartbeat-only state not exposed")

    emitted = monitor.emit_progress({"stage": "finished"})
    check(emitted.last_sequence == 4 and emitted.progress_sequence == 4,
          "local emitter did not allocate monotonic sequence")
    print("[passed] liveness_sequence_clock_and_heartbeat_vectors")


def test_tri_state_debt_vectors(vectors):
    for row in vectors["tri_state_cases"]:
        assessment = assess_debt(row["pending_work"], row["recovery_has_more"])
        check(assessment.state == row["state"], row["id"] + " state")
        check(assessment.retain_debt is row["retain_debt"], row["id"] + " retain")
        check(assessment.pending_work == row["pending_work"], row["id"] + " pending collapsed")
        check(assessment.recovery_has_more == row["recovery_has_more"], row["id"] + " recovery collapsed")
    try:
        assess_debt(0, False)
    except RecoveryEvidenceError:
        pass
    else:
        raise AssertionError("non-bool tri-state accepted")
    print("[passed] debt_unknown_never_collapses_false")


def test_journal_classification_vectors(vectors):
    for row in vectors["crash_windows"]:
        evidence = JournalEvidence(
            tuple(row["prepared"]), tuple(row["started"]),
            tuple(row["finished"]), tuple(row["settled"]),
        )
        assessment = classify_journal(evidence)
        check(not assessment.fail_closed, row["id"] + " unexpectedly failed closed")
        check(len(assessment.effects) == 1, row["id"] + " effect count")
        effect = assessment.effects[0]
        check(effect.window == row["window"], row["id"] + " window")
        check(effect.action == row["action"], row["id"] + " action")
        check(effect.reason == row["reason"], row["id"] + " reason")
        check(effect.original_identity_required and not effect.new_effect_allowed,
              row["id"] + " identity/new-effect invariant")
        check(not effect.automatic_resend_allowed, row["id"] + " automatic resend invariant")

    for status, action in vectors["uncertain_status_actions"].items():
        check(uncertain_status_action(status) == action, "late/unknown status action " + status)
    print("[passed] crash_ack_loss_and_late_result_recovery_vectors")


def vectors_tail_expectation():
    with (HERE / "vectors" / "recovery_golden.json").open("r", encoding="utf-8") as handle:
        return json.load(handle)["journal_tail"]["partial_tail_fail_closed"] is True


def test_journal_tail_fail_closed_and_partial_append():
    digest = "0" * 64
    with tempfile.TemporaryDirectory(prefix="v27-n3-journal-") as td:
        root = Path(td)
        private = root / "private"
        private.mkdir(mode=0o700)
        private.chmod(0o700)
        path = private / "host.jsonl"
        journal = HostJournal.open(path)
        journal.append("effect_prepared", "effect-partial", digest, {"fixture": True})
        journal.close()
        committed_size = path.stat().st_size
        with path.open("ab") as handle:
            handle.write(b'{"v":1,"seq":2,"event_type":"dispatch_started"')
        reopened = HostJournal.open(path)
        try:
            check(len(reopened.records) == 1, "partial append was treated as committed")
            check(path.stat().st_size == committed_size, "partial tail was not trimmed deterministically")
            evidence = JournalEvidence.from_records(reopened.records, tail_state="partial")
            assessment = classify_journal(evidence)
            check(assessment.partial_tail and assessment.fail_closed,
                  "explicit partial tail evidence did not fail closed")
            check(not assessment.effects,
                  "partial tail evidence produced recoverable effects")
            check(vectors_tail_expectation(), "partial-tail golden expectation mismatch")
        finally:
            reopened.close()

        corrupt_dir = root / "corrupt"
        corrupt_dir.mkdir(mode=0o700)
        corrupt_path = corrupt_dir / "host.jsonl"
        journal = HostJournal.open(corrupt_path)
        journal.append("effect_prepared", "effect-corrupt", digest, {"fixture": True})
        journal.close()
        with corrupt_path.open("ab") as handle:
            handle.write(b'not-json\n')
        try:
            HostJournal.open(corrupt_path)
        except JournalCorrupt:
            pass
        else:
            raise AssertionError("corrupt journal tail did not fail closed")
        corrupt = classify_journal(JournalEvidence(tail_state="corrupt"))
        check(corrupt.fail_closed and corrupt.corrupt and not corrupt.effects,
              "corrupt evidence did not fail closed without effects")

    inconsistent = classify_journal(JournalEvidence(started=("effect-no-prepare",), finished=("effect-no-prepare",)))
    check(inconsistent.fail_closed and inconsistent.inconsistent,
          "inconsistent journal indexes did not fail closed")
    check(denial_code(lambda: JournalEvidence.from_records([
        {"event_type": "effect_prepared", "effect_id": None}
    ])) == "journal effect identity", "malformed recognized journal record was silently discarded")
    check(denial_code(lambda: JournalEvidence.from_records([None])) == "journal record",
          "non-mapping journal record was silently discarded")
    print("[passed] partial_append_and_corrupt_tail_fail_closed")


def test_recovery_sanitizer_plan_and_lazy_boundaries(vectors):
    sanitizer = RecoverySanitizer()
    candidate = {
        "effect_id": "effect-1", "kind": "model_call", "replay_policy": "auto",
        "attempt_no": 3, "fence": 7, "request": {"prompt": "redacted-out"},
        "payload": {"content": "redacted-out"},
    }
    plan = SimpleNamespace(scope_id="scope-1", candidates=(candidate,), has_more=None, unknown=False)
    view = sanitizer.sanitize_plan(plan)
    check(view.unknown and view.recovery_debt, "has_more=None was treated as empty")
    check(view.has_more is None, "has_more tri-state collapsed")
    sanitized = dict(view.candidates[0])
    check(set(sanitized) == {"effect_id", "kind", "replay_policy", "attempt_no", "fence"},
          "candidate projection was not minimal")
    check("request" not in sanitized and "payload" not in sanitized,
          "sanitizer leaked prompt/content-shaped recovery payload")

    step = SimpleNamespace(pending_work=False, recovery_has_more=False)
    assessment = sanitizer.assess(
        "scope-1", plan, step=step,
        journal_evidence=JournalEvidence(prepared=("effect-1",)),
        catalog_present=False,
    )
    check(assessment.disposition == "unknown", "unknown debt was hidden by missing config")
    check(assessment.reattach_required and not assessment.active_fabricated and not assessment.scan_performed,
          "lazy/no-scan/no-fabricated-active invariant broken")

    clear_plan = SimpleNamespace(scope_id="scope-1", candidates=(candidate,), has_more=False, unknown=False)
    configured = sanitizer.assess(
        "scope-1", clear_plan, step=step,
        journal_evidence=JournalEvidence(prepared=("effect-1",)),
        catalog_present=False,
    )
    check(configured.disposition == "config_unknown", "missing catalog did not fail closed for dispatch recovery")
    check("catalog_missing" in configured.reasons, "missing catalog reason absent")

    invariants = vectors["invariants"]
    check(invariants["lazy_reattach_only"] and not invariants["session_scan"], "lazy vector inventory")
    check(not invariants["fabricated_active"] and not invariants["automatic_resend"], "recovery safety inventory")
    print("[passed] lazy_recovery_sanitizer_minimal_tri_state_plan")


class MiniDriver:
    def __init__(self, identity):
        self.identity = identity
        self.steps = 0
        self.completed = []

    def step(self, scope_id, *, allow_dispatch=True):
        self.steps += 1
        if self.steps == 1 and allow_dispatch:
            return SimpleNamespace(
                progress=True, dispatch=lambda: SimpleNamespace(disposition="responded", wall_ms=0),
                token=object(), idle=False, pending_work=False, recovery_has_more=False,
            )
        return SimpleNamespace(
            progress=False, dispatch=None, token=None, idle=True,
            pending_work=False, recovery_has_more=False,
        )

    def captured_dispatch(self, step):
        return GatewayDispatch(self.identity, step.dispatch)

    @staticmethod
    def outcome_from_execution(result):
        return result.value

    def complete(self, scope_id, token, outcome):
        self.completed.append((scope_id, token, outcome))
        return SimpleNamespace(progress=False, pending_work=False, recovery_has_more=False)

    def close(self):
        pass


class RecordingGateway:
    def __init__(self, inner):
        self.inner = inner
        self.contexts = []
        self.send_threads = []

    def __getattr__(self, name):
        return getattr(self.inner, name)

    def contract(self):
        return self.inner.contract()

    def capabilities(self):
        return self.inner.capabilities()

    def start(self, *args, **kwargs):
        return self.inner.start(*args, **kwargs)

    def send(self, owner, dispatch, *, context=None):
        self.contexts.append(dispatch.context)
        self.send_threads.append(threading.get_ident())
        return self.inner.send(owner, dispatch, context=context)


def rejection_code(fn) -> str:
    try:
        fn()
    except ProviderContractRejection as exc:
        return exc.code
    return "no_rejection"


class PrecontextDriver(MiniDriver):
    def __init__(self, identity, context):
        super().__init__(identity)
        self.context = context

    def captured_dispatch(self, step):
        return GatewayDispatch(self.identity, step.dispatch, self.context)


class TwoDispatchDriver(MiniDriver):
    def __init__(self, identities):
        super().__init__(identities[0])
        self.remaining = list(identities)

    def step(self, scope_id, *, allow_dispatch=True):
        self.steps += 1
        if allow_dispatch and self.remaining:
            self.identity = self.remaining.pop(0)
            return SimpleNamespace(
                progress=True, dispatch=lambda: SimpleNamespace(disposition="responded", wall_ms=0),
                token=object(), idle=False, pending_work=False, recovery_has_more=False,
            )
        return SimpleNamespace(
            progress=False, dispatch=None, token=None, idle=True,
            pending_work=False, recovery_has_more=False,
        )


class FailingCloseGateway(FakeExecutorGateway):
    def __init__(self):
        super().__init__()
        self.close_calls = 0

    def close(self, owner, *, context=None):
        self.close_calls += 1
        raise RuntimeError("close fixture failure")


class RaisingSendGateway(FakeExecutorGateway):
    def send(self, owner, dispatch, *, context=None):
        self.send_count += 1
        raise RuntimeError("send fixture failure")


def make_lifecycle_binding(session_id, run_id):
    return SimpleNamespace(
        session_id=session_id, current_run_id=run_id, binding_generation=1,
        run={"scope_id": "scope-1", "driving_generation": 1},
    )


def prepare_lifecycle_dispatch(worker, binding, catalog):
    registration = worker.attach(binding)
    admission = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog=catalog,
    )
    return worker.prepare_dispatch(binding, registration, catalog, admission=admission)


def finish_lifecycle_dispatch(worker, prepared):
    result = worker.gateway.send(prepared.owner, prepared.captured)
    worker.finish_dispatch(prepared, result)


def lifecycle_identity(run_id, suffix):
    return DispatchIdentity(
        attempt_id="attempt-" + suffix, run_id=run_id, scope_id="scope-1", effect_id="effect-" + suffix,
        driver_epoch="epoch-1", task_id="task-" + suffix, kind="model_call", canonical_payload_digest="0" * 64,
    )


def test_worker_liveness_and_recovery_wiring():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    identity = DispatchIdentity(
        attempt_id="attempt-1", run_id=run_id, scope_id="scope-1", effect_id="effect-1",
        driver_epoch="epoch-1", task_id="task-1", kind="model_call", canonical_payload_digest="0" * 64,
    )
    clock = FakeClock(500)
    driver = MiniDriver(identity)
    gateway = RecordingGateway(FakeExecutorGateway())
    worker = RuntimeWorker(driver, gateway, liveness_clock=clock)
    binding = SimpleNamespace(
        session_id=session_id, current_run_id=run_id, binding_generation=1,
        run={"scope_id": "scope-1", "driving_generation": 1},
    )
    catalog = {"tools": []}
    registration = worker.attach(binding)
    admission = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog=catalog,
    )
    check(validate_recovery_admission(admission, previous_admission=admission) is True, "fresh recovery admission rejected")
    prepared = worker.prepare_dispatch(binding, registration, catalog, admission=admission)
    context = prepared.captured.context
    check(context is not None and context.identity == identity, "prepared dispatch missing exact immutable context")
    check(context.principal_ref == "principal-fixture" and context.attempt_sequence == 1,
          "context principal or capture sequence wrong")
    check(context.incarnation_id == registration.incarnation_id and context.registration_seq == registration.local_seq,
          "context incarnation binding wrong")
    owner = prepared.owner
    check(owner.contract_digest == worker.provider_contract.digest and owner.catalog_digest == admission.catalog_digest,
          "owner digest metadata missing")
    result = gateway.send(prepared.owner, prepared.captured)
    finish_errors = []

    def wrong_thread_finish():
        try:
            worker.finish_dispatch(prepared, result)
        except Exception as exc:
            finish_errors.append(exc)

    thread = threading.Thread(target=wrong_thread_finish)
    thread.start()
    thread.join()
    check(len(finish_errors) == 1 and isinstance(finish_errors[0], ProviderContractRejection)
          and finish_errors[0].code == "owner_state_invalid"
          and public_error_for_internal(finish_errors[0].code) == "stale_generation",
          "finish outside owner thread bypassed closed error mapping")
    check(prepared.tracker.snapshot().stage == "dispatching", "wrong-thread finish mutated attempt tracker")
    worker.finish_dispatch(prepared, result)
    check(len(driver.completed) == 1 and gateway.send_count == 1, "mini worker fixture did not complete one dispatch")
    snapshot = worker.liveness_snapshot(binding)
    check(snapshot.progressing and snapshot.progress_sequence == 4,
          "worker did not emit prepared/dispatching/execution/settled progress")
    before = snapshot.progress_sequence
    heartbeat = worker.record_heartbeat(binding)
    check(heartbeat.last_sequence == before + 1 and heartbeat.progress_sequence == before,
          "worker heartbeat advanced progress")
    debt = worker.reconcile_debt()
    check(not any(item.get("debt_state") == "unknown" for item in debt.values()),
          "explicit clear debt was converted to unknown")
    check(gateway.contexts == [context], "IO thread did not receive the same immutable context")
    worker.close()

    budget_driver = MiniDriver(identity)
    budget_gateway = FakeExecutorGateway()
    policy_calls = []

    def zero_advisory_budget(principal, current_binding, current_catalog):
        policy_calls.append((principal, int(current_binding.binding_generation)))
        return ProviderBudget(status_query_budget=0, cleanup_ms=0)

    budget_worker = RuntimeWorker(budget_driver, budget_gateway, budget_policy=zero_advisory_budget)
    budget_registration = budget_worker.attach(binding)
    budget_admission = budget_worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog=catalog,
    )
    check(budget_admission.budget_enforcement == "advisory" and budget_admission.budget_view.status_query_budget == 0,
          "composition budget did not remain an explicit advisory view")
    budget_prepared = budget_worker.prepare_dispatch(
        binding, budget_registration, catalog, admission=budget_admission,
    )
    check(budget_driver.steps == 1 and len(policy_calls) == 1,
          "zero-valued advisory budget became a driver pre-claim gate")
    check(budget_prepared.captured.context.budget is budget_admission.budget_view,
          "advisory invocation budget was re-derived instead of carried immutably")
    budget_result = budget_gateway.send(budget_prepared.owner, budget_prepared.captured)
    budget_worker.finish_dispatch(budget_prepared, budget_result)
    check(len(budget_driver.completed) == 1, "advisory budget prevented owner-thread settlement")

    missing_driver = MiniDriver(identity)
    missing_gateway = FakeExecutorGateway()
    missing_worker = RuntimeWorker(missing_driver, missing_gateway)
    missing_registration = missing_worker.attach(binding)
    check(rejection_code(lambda: missing_worker.prepare_dispatch(
        binding, missing_registration, catalog,
    )) == "contract_missing", "missing admission accepted")
    check(missing_driver.steps == 0 and missing_gateway.send_count == 0,
          "missing admission reached driver step or send")

    mismatched_driver = MiniDriver(identity)
    mismatched_worker = RuntimeWorker(mismatched_driver, FakeExecutorGateway())
    mismatched_registration = mismatched_worker.attach(binding)
    bad_admission = mismatched_worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog={"tools": ["mutated"]},
    )
    check(rejection_code(lambda: mismatched_worker.prepare_dispatch(
        binding, mismatched_registration, catalog, admission=bad_admission,
    )) == "incarnation_mismatch", "catalog digest mismatch accepted")
    check(mismatched_driver.steps == 0, "catalog digest mismatch reached driver step")

    identity2 = dataclasses.replace(identity, attempt_id="attempt-2", effect_id="effect-2")
    variants = []
    variants.append(("identity", context, "context_identity_mismatch"))
    variants.append(("incarnation", dataclasses.replace(
        context, identity=identity2, incarnation_id="stale-incarnation",
    ), "incarnation_mismatch"))
    probe_worker = RuntimeWorker(MiniDriver(identity2), FakeExecutorGateway())
    probe_registration = probe_worker.attach(binding)
    variants.append(("attempt", dataclasses.replace(
        context, identity=identity2, incarnation_id=probe_registration.incarnation_id,
        registration_seq=probe_registration.local_seq, attempt_sequence=99,
    ), "attempt_mismatch"))
    for label, bad_context, expected_code in variants:
        variant_driver = PrecontextDriver(identity2, bad_context)
        variant_gateway = FakeExecutorGateway()
        variant_worker = RuntimeWorker(variant_driver, variant_gateway)
        variant_registration = variant_worker.attach(binding)
        if label == "attempt":
            bad_context = dataclasses.replace(
                bad_context, incarnation_id=variant_registration.incarnation_id,
                registration_seq=variant_registration.local_seq,
            )
            variant_driver.context = bad_context
        variant_admission = variant_worker.context_factory.create_admission(
            principal_ref="principal-fixture", binding=binding, catalog=catalog,
        )
        check(rejection_code(lambda: variant_worker.prepare_dispatch(
            binding, variant_registration, catalog, admission=variant_admission,
        )) == expected_code, label + " context mismatch accepted")
        check(variant_gateway.send_count == 0, label + " context mismatch reached send")
        check(variant_driver.steps == 1, label + " context mismatch did not remain post-claim validation")
        check(len(variant_driver.completed) == 1, label + " context mismatch claim was not settled")
        variant_tracker = next(iter(variant_worker._trackers.values()))
        check(variant_tracker.snapshot().stage == "stale", label + " context mismatch tracker did not become stale")
    print("[passed] worker_liveness_recovery_admission_and_owner_thread_wiring")


def test_worker_terminal_cleanup_close_evict_and_repeat_start():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    identities = [lifecycle_identity(run_id, "one"), lifecycle_identity(run_id, "two"), lifecycle_identity(run_id, "three")]
    driver = TwoDispatchDriver(identities)
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    catalog = {"tools": []}

    first = prepare_lifecycle_dispatch(worker, binding, catalog)
    first_owner = first.owner
    check(list(worker._owners) == [first_owner.owner_key], "owner cache is not keyed by owner_key")
    finish_lifecycle_dispatch(worker, first)
    second = prepare_lifecycle_dispatch(worker, binding, catalog)
    check(second.owner is first_owner and len(gateway.started) == 1,
          "repeat start for the same owner_key created a second owner")
    finish_lifecycle_dispatch(worker, second)

    barrier = worker.run_terminal_barrier(binding, lambda: True)
    check(barrier.state == "complete" and barrier.successor_allowed, "terminal lifecycle did not complete")
    check(barrier.steps == ("drain", "recheck", "stage", "publish", "teardown"),
          "terminal lifecycle changed barrier ordering")
    check(gateway.cleanup_calls == 1 and len(gateway.closed) == 1,
          "terminal teardown did not run cleanup then close exactly once")
    check(not worker._owners and not worker._trackers,
          "terminal success did not evict owner/tracker lifecycle state")
    check(worker._close_receipts.get(first_owner.owner_key) is not None,
          "terminal success evicted the close receipt tombstone")
    check(not worker.reconcile_debt(), "terminal success retained resolved reconcile debt")
    check(rejection_code(lambda: prepare_lifecycle_dispatch(worker, binding, catalog)) == "owner_state_invalid",
          "closed owner_key restart did not fail closed")
    check(gateway.send_count == 2 and len(gateway.started) == 1,
          "closed owner_key restart reached send or created another owner")
    check(len(driver.completed) == 3, "closed owner_key restart claim was not settled")
    shutdown = worker.close()
    check(gateway.cleanup_calls == 1 and len(gateway.closed) == 1,
          "repeat close repeated cleanup or close")
    check(shutdown["owners"] == 0 and shutdown["remaining_owners"] == 0,
          "bounded shutdown after eviction was not a no-op")
    print("[passed] worker_terminal_cleanup_close_evict_and_repeat_start")


def test_worker_cleanup_pending_unknown_close_retains_debt_and_blocks_successor():
    for cleanup_state in ("pending", "unknown"):
        session_id = str(uuid.uuid4())
        run_id = str(uuid.uuid4())
        driver = MiniDriver(lifecycle_identity(run_id, "cleanup-" + cleanup_state))
        gateway = FakeExecutorGateway(cleanup_state=cleanup_state)
        worker = RuntimeWorker(driver, gateway)
        binding = make_lifecycle_binding(session_id, run_id)
        prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
        finish_lifecycle_dispatch(worker, prepared)

        barrier = worker.run_terminal_barrier(binding, lambda: True)
        check(barrier.state == "teardown_uncertain" and not barrier.successor_allowed,
              cleanup_state + " cleanup did not block terminal successor")
        check(gateway.cleanup_calls == 1 and len(gateway.closed) == 1,
              cleanup_state + " cleanup did not continue to exactly one close")
        debt = worker.reconcile_debt()
        check(any(item.get("reason") == "cleanup_incomplete" and item.get("cleanup_state") == cleanup_state
                  and item.get("retain_debt") is True for item in debt.values()),
              cleanup_state + " cleanup debt was cleared by close")
        check(worker._owners and worker._trackers, cleanup_state + " cleanup incorrectly evicted owner or tracker")
        worker.run_terminal_barrier(binding, lambda: True)
        worker.close()
        check(gateway.cleanup_calls == 1 and len(gateway.closed) == 1,
              "repeat terminal close repeated cleanup or close after " + cleanup_state + " cleanup")
        check(any(item.get("reason") == "cleanup_incomplete" for item in worker.reconcile_debt().values()),
              "repeat close cleared " + cleanup_state + " cleanup debt")
    print("[passed] worker_cleanup_pending_unknown_close_retains_debt_and_blocks_successor")


def test_worker_close_failure_retains_terminal_debt():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "close"))
    gateway = FailingCloseGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    finish_lifecycle_dispatch(worker, prepared)

    barrier = worker.run_terminal_barrier(binding, lambda: True)
    check(barrier.state == "teardown_uncertain" and not barrier.successor_allowed,
          "close failure did not block terminal successor")
    check(gateway.cleanup_calls == 1 and gateway.close_calls == 1,
          "close failure did not follow exactly one cleanup with exactly one close")
    debt = worker.reconcile_debt()
    check(any(item.get("reason") == "close_failed" and item.get("retain_debt") is True
              for item in debt.values()), "close failure did not retain owner debt")
    check(worker._owners and worker._trackers, "close failure incorrectly evicted owner or tracker")
    worker.close()
    check(gateway.cleanup_calls == 1 and gateway.close_calls == 1,
          "terminal close failure was retried instead of returning the same close receipt")
    print("[passed] worker_close_failure_retains_terminal_debt")


def test_worker_send_exception_finishes_on_owner_thread_without_resend():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "exception"))
    gateway = RaisingSendGateway()
    worker = RuntimeWorker(driver, gateway, reconcile_limit=1)
    binding = make_lifecycle_binding(session_id, run_id)
    registration = worker.attach(binding)
    admission = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog={"tools": []},
    )
    completed = worker.pump(binding, registration, {"tools": []}, admission=admission)
    check(completed == 1 and gateway.send_count == 1, "send exception was retried or not settled")
    check(len(driver.completed) == 1, "send exception did not return to the owner thread for settlement")
    debt = worker.reconcile_debt()
    check(any(item.get("reason") == "status_still_unknown" and item.get("blocked") is True
              for item in debt.values()), "send exception did not retain conservative uncertainty debt")
    tracker = next(iter(worker._trackers.values()))
    check(tracker.snapshot().stage == "blocked_unknown", "send exception tracker did not fail closed")
    worker.close()
    check(any(item.get("reason") == "status_still_unknown" and item.get("blocked") is True
              for item in worker.reconcile_debt().values()),
          "close/evict cleared unresolved send uncertainty debt")
    blocked_barrier = worker.run_terminal_barrier(binding, lambda: True)
    check(blocked_barrier.state == "new" and not blocked_barrier.successor_allowed,
          "unresolved send uncertainty debt did not block successor")
    print("[passed] worker_send_exception_finishes_on_owner_thread_without_resend")


def test_worker_shutdown_with_inflight_is_bounded_and_retains_debt():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "inflight"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    check(prepared.tracker.active, "shutdown fixture did not remain inflight")

    summary = worker.close()
    check(summary["owners"] == 1 and summary["inflight"] == 1 and summary["remaining_owners"] == 1,
          "shutdown-with-inflight did not remain bounded and explicit")
    check(gateway.cleanup_calls == 1 and len(gateway.closed) == 1,
          "shutdown-with-inflight did not perform exactly one cleanup/close attempt")
    debt = worker.reconcile_debt()
    check(any(item.get("reason") == "cleanup_incomplete" and item.get("cleanup_state") == "unknown"
              for item in debt.values()), "shutdown-with-inflight cleared uncertainty debt")
    worker.close()
    check(gateway.cleanup_calls == 1 and len(gateway.closed) == 1,
          "repeat shutdown repeated cleanup or close")
    print("[passed] worker_shutdown_with_inflight_is_bounded_and_retains_debt")




def unchecked_contract(contract, **overrides):
    raw = object.__new__(ProviderContract)
    for field in dataclasses.fields(ProviderContract):
        object.__setattr__(raw, field.name, overrides.get(field.name, getattr(contract, field.name)))
    return raw


def test_pc_negotiation_failure_precedes_driver_claim():
    base = FakeExecutorGateway().contract()

    class StaticGateway:
        def __init__(self, contract_value=None, capabilities=None):
            self._contract = contract_value
            self._capabilities = capabilities
            self.start_count = 0
            self.send_count = 0

        def contract(self):
            if self._contract is None:
                raise AttributeError("contract")
            return self._contract

        def capabilities(self):
            return self._capabilities if self._capabilities is not None else base.capabilities

        def start(self, *args, **kwargs):
            self.start_count += 1
            raise AssertionError("negative negotiation reached start")

        def send(self, *args, **kwargs):
            self.send_count += 1
            raise AssertionError("negative negotiation reached send")

    class NoContractGateway:
        def __init__(self, capabilities=None):
            self._capabilities = capabilities
            self.start_count = 0
            self.send_count = 0

        def capabilities(self):
            return self._capabilities if self._capabilities is not None else base.capabilities

        def start(self, *args, **kwargs):
            self.start_count += 1
            raise AssertionError("negative negotiation reached start")

        def send(self, *args, **kwargs):
            self.send_count += 1
            raise AssertionError("negative negotiation reached send")

    legacy_profile = LegacyProviderProfile(
        lifecycle=("start", "send", "close"), secret_policy="legacy_external",
        budget_enforcement="none", runtime_profile="compatibility", conformance_only=False,
    )
    conformance_capabilities = dataclasses.replace(base.capabilities, conformance_only=True)
    cases = [
        ("missing-contract", NoContractGateway(), "legacy_contract_disabled", {}),
        ("version", StaticGateway(unchecked_contract(base, contract_version=2)), "contract_version_incompatible", {}),
        ("context-schema", StaticGateway(unchecked_contract(base, context_schema="other")), "context_schema_incompatible", {}),
        ("budget-schema", StaticGateway(unchecked_contract(base, budget_schema="other")), "budget_schema_incompatible", {}),
        ("lifecycle", StaticGateway(unchecked_contract(base, capabilities=dataclasses.replace(base.capabilities, status=False))), "lifecycle_inconsistent", {}),
        ("conformance", StaticGateway(dataclasses.replace(base, capabilities=conformance_capabilities, conformance_only=True)), "conformance_in_production", {}),
        ("hard-budget", StaticGateway(dataclasses.replace(base, budget_enforcement="hard")), "budget_enforcement_overclaim", {}),
        ("capability", NoContractGateway(capabilities=object()), "capability_unknown", {
            "runtime_profile": "compatibility", "legacy_profile": legacy_profile,
        }),
    ]
    for label, gateway, expected, kwargs in cases:
        driver = MiniDriver(lifecycle_identity(str(uuid.uuid4()), "negotiation"))
        check(rejection_code(lambda gateway=gateway, kwargs=kwargs: RuntimeWorker(driver, gateway, **kwargs)) == expected,
              "PC-N31/" + label + " negotiation rejection mismatch")
        check(driver.steps == 0 and not driver.completed, "PC-N31/" + label + " reached driver step/claim settlement")
        check((gateway.start_count, gateway.send_count) == (0, 0), "PC-N31/" + label + " reached owner start/send")
    print("[passed] pc_negotiation_failure_precedes_driver_claim")


def test_pc_prepopulated_context_stale_matrix_zero_send():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "context-matrix"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    expected = prepared.captured.context
    variants = (
        ("registration_seq", dataclasses.replace(expected, registration_seq=expected.registration_seq + 1), "incarnation_mismatch"),
        ("binding_generation", dataclasses.replace(expected, binding_generation=expected.binding_generation + 1), "incarnation_mismatch"),
        ("incarnation", dataclasses.replace(expected, incarnation_id="stale-incarnation"), "incarnation_mismatch"),
        ("fence_digest", dataclasses.replace(expected, fence_digest="1" * 64), "context_identity_mismatch"),
        ("attempt_reuse_regression", dataclasses.replace(expected, attempt_sequence=expected.attempt_sequence + 1), "attempt_mismatch"),
    )
    for label, bad_context, expected_code in variants:
        check(rejection_code(lambda bad_context=bad_context: worker._validate_prepopulated_context(bad_context, expected)) == expected_code,
              "PC-N10/N11 " + label + " stale context accepted")
    check(gateway.send_count == 0, "PC-N10/N11 stale prepopulated context reached send")
    snapshot = prepared.tracker.snapshot()
    check(prepared.tracker.reject_stale_sequence(snapshot.sequence + 1) is True, "tracker monotonic sequence rejected successor")
    check(denial_code(lambda: prepared.tracker.reject_stale_sequence(snapshot.sequence)) == "wrong_exception",
          "non-monotonic tracker sequence was not rejected")
    worker.close()
    print("[passed] pc_prepopulated_context_stale_matrix_zero_send")


def test_pc_owner_metadata_mutation_rejected():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "owner-mutation"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    for field, value in (("catalog_digest", "0" * 64), ("contract_digest", "1" * 64),
                         ("incarnation_id", "stale-incarnation"), ("fence_digest", "2" * 64)):
        mutated = dataclasses.replace(prepared.owner, **{field: value})
        check(rejection_code(lambda mutated=mutated: ProviderGatewayAdmission.validate_send(
            mutated, prepared.captured, worker.provider_contract,
        )) in {"incarnation_mismatch", "owner_state_invalid"}, "PC-N26 owner mutation accepted: " + field)
    check(gateway.send_count == 0, "PC-N26 owner mutation reached send")
    worker.close()
    print("[passed] pc_owner_metadata_mutation_rejected")


def test_pc_shared_gateway_does_not_create_singleton_owner():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    gateway = FakeExecutorGateway()
    driver1 = MiniDriver(lifecycle_identity(run_id, "singleton-1"))
    driver2 = MiniDriver(lifecycle_identity(run_id, "singleton-2"))
    worker1 = RuntimeWorker(driver1, gateway)
    worker2 = RuntimeWorker(driver2, gateway)
    binding1 = make_lifecycle_binding(session_id, run_id)
    binding2 = make_lifecycle_binding(str(uuid.uuid4()), run_id)
    prepared1 = prepare_lifecycle_dispatch(worker1, binding1, {"tools": []})
    prepared2 = prepare_lifecycle_dispatch(worker2, binding2, {"tools": []})
    check(prepared1.owner.owner_key != prepared2.owner.owner_key and prepared1.owner is not prepared2.owner,
          "PC-N27 shared gateway created a singleton owner")
    check(rejection_code(lambda: worker2.validate_owner_open(prepared1.owner)) == "owner_state_invalid",
          "PC-N27 cross-worker owner reuse accepted")
    worker1.close()
    worker2.close()
    print("[passed] pc_shared_gateway_does_not_create_singleton_owner")


def test_pc_principal_mismatch_zero_send():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "principal"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    registration = worker.attach(binding)
    catalog = {"tools": []}
    admission = worker.context_factory.create_admission(
        principal_ref="principal-a", binding=binding, catalog=catalog,
    )
    check(rejection_code(lambda: worker.prepare_dispatch(
        binding, registration, catalog, admission=admission, expected_principal="principal-b",
    )) == "incarnation_mismatch", "PC-N38 principal mismatch reached admission")
    check(driver.steps == 0 and len(gateway.started) == 0 and gateway.send_count == 0,
          "PC-N38 principal mismatch reached claim/start/send")
    worker.close()
    print("[passed] pc_principal_mismatch_zero_send")


def test_pc_closed_owner_verb_matrix_zero_callbacks():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = TwoDispatchDriver([
        lifecycle_identity(run_id, "closed-verbs-1"),
        lifecycle_identity(run_id, "closed-verbs-2"),
    ])
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    old_owner = prepared.owner
    old_context = prepared.captured.context
    finish_lifecycle_dispatch(worker, prepared)
    barrier = worker.run_terminal_barrier(binding, lambda: True)
    check(barrier.successor_allowed, "closed-verb fixture did not reach terminal close")
    check(rejection_code(lambda: worker.validate_owner_open(old_owner)) == "owner_state_invalid",
          "PC-N13 closed owner passed open-owner validation")
    check(rejection_code(lambda: worker.prepare_dispatch(
        binding, worker.attach(binding), {"tools": []},
        admission=worker.context_factory.create_admission(
            principal_ref="principal-fixture", binding=binding, catalog={"tools": []},
        ),
    )) == "owner_state_invalid", "PC-N13 closed owner key restarted")
    check(gateway.send_count == 1 and not gateway.interrupt_calls and not gateway.status_calls
          and not gateway.reconcile_calls, "PC-N13 close path invoked send/interrupt/status/reconcile")
    check(old_context.serializable is False and old_context.same_process_only is True,
          "PC-N41 old context lost non-serializable authority markers")
    print("[passed] pc_closed_owner_verb_matrix_zero_callbacks")


def test_pc_post_successor_stale_references_rejected():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    successor_run = "successor-run"
    successor_identity = dataclasses.replace(
        lifecycle_identity(run_id, "successor"), run_id=successor_run, scope_id="scope-2",
        attempt_id="attempt-successor", effect_id="effect-successor", task_id="task-successor",
    )
    driver = TwoDispatchDriver([lifecycle_identity(run_id, "stale-refs"), successor_identity])
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    context = prepared.captured.context
    audience = expected_capability_audience_digest(worker.provider_contract.digest, "model")
    handle = issue_capability_handle(
        handle_id="a" * 64, kind="model", principal_ref=context.principal_ref,
        session_id=context.session_id, run_id=context.run_id, binding_generation=context.binding_generation,
        effect_id=context.identity.effect_id, attempt_id=context.identity.attempt_id,
        incarnation_id=context.incarnation_id, audience_digest=audience,
        expires_at_ms=None, budget_digest=context.budget_digest,
    )
    check(validate_handle_binding(handle, context, expected_audience_digest=audience) is True,
          "PC-N12/N41 fixture handle rejected before successor")
    old_owner = prepared.owner
    old_key = old_owner.owner_key
    finish_lifecycle_dispatch(worker, prepared)
    check(worker.run_terminal_barrier(binding, lambda: True).successor_allowed,
          "PC-N12/N41 fixture did not reach successor")
    successor_binding = SimpleNamespace(
        session_id=session_id, current_run_id=successor_run, binding_generation=2,
        run={"scope_id": "scope-2", "driving_generation": 1},
    )
    successor = prepare_lifecycle_dispatch(worker, successor_binding, {"tools": []})
    check(successor.owner.owner_key != old_key, "PC-N12/N41 successor reused old owner key")
    check(rejection_code(lambda: worker.validate_owner_open(old_owner)) == "owner_state_invalid",
          "PC-N12/N41 old owner remained open after real successor")
    check(denial_code(lambda: validate_handle_binding(
        handle, successor.captured.context, expected_audience_digest=audience,
    )) == "wrong_exception", "PC-N12/N41 old handle accepted by real successor context")
    check(rejection_code(lambda: ProviderGatewayAdmission.validate_send(
        successor.owner, dataclasses.replace(successor.captured, context=context), worker.provider_contract,
    )) == "context_identity_mismatch", "PC-N12/N41 old context accepted by real successor dispatch")
    check(old_key not in worker._owners and old_key in worker._close_receipts,
          "PC-N41 old owner state/tombstone lifecycle after successor is wrong")
    check((session_id, run_id, 1) not in worker._trackers,
          "PC-N41 old tracker was not evicted after real successor")
    check(gateway.send_count == 1, "PC-N12/N41 stale reuse triggered an extra provider send")
    check(not worker.reconcile_debt(), "PC-N41 clean successor retained stale debt")
    worker.close()
    print("[passed] pc_post_successor_stale_references_rejected")


def test_pc_optional_verb_context_matrix_zero_callbacks():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "optional-verbs"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    wrong_context = dataclasses.replace(prepared.captured.context, incarnation_id="wrong-incarnation")
    check(rejection_code(lambda: gateway.interrupt(prepared.owner, "missing")) == "context_missing",
          "PC-N40 interrupt accepted missing context")
    check(rejection_code(lambda: gateway.subscribe(prepared.owner)) == "context_missing",
          "PC-N40 subscribe accepted missing context")
    check(rejection_code(lambda: gateway.interrupt(prepared.owner, "wrong", context=wrong_context)) == "incarnation_mismatch",
          "PC-N40 interrupt accepted wrong binding")
    check(rejection_code(lambda: gateway.subscribe(prepared.owner, context=wrong_context)) == "incarnation_mismatch",
          "PC-N40 subscribe accepted wrong binding")
    check(not gateway.interrupt_calls, "PC-N40 negative interrupt reached callback")
    check(gateway.interrupt(prepared.owner, "valid", context=prepared.captured.context).accepted is True,
          "PC-N40 valid interrupt context rejected")
    check(tuple(gateway.subscribe(prepared.owner, context=prepared.captured.context)) == (),
          "PC-N40 valid subscribe context rejected")
    worker.close()
    print("[passed] pc_optional_verb_context_matrix_zero_callbacks")


def test_pc_late_finish_after_close_rejected_before_status():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "late-finish"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    prepared = prepare_lifecycle_dispatch(worker, binding, {"tools": []})
    result = gateway.send(prepared.owner, prepared.captured)
    worker.close()
    check(rejection_code(lambda: worker.finish_dispatch(prepared, result)) == "owner_state_invalid",
          "PC-N13 late finish after close was accepted")
    check(not gateway.status_calls and not gateway.reconcile_calls and not gateway.interrupt_calls,
          "PC-N13 late finish after close invoked provider verbs")
    print("[passed] pc_late_finish_after_close_rejected_before_status")


def test_pc_catalog_secret_manual_admission_rejected_before_claim():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "catalog-secret"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    registration = worker.attach(binding)
    clean_catalog = {"tools": []}
    secret_catalog = {"tools": [], "nested": [{"api_key": "redacted-fixture"}]}
    admission = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog=clean_catalog,
    )
    forged = dataclasses.replace(admission, catalog_digest=canonical_digest(secret_catalog))
    check(rejection_code(lambda: worker.pump(
        binding, registration, secret_catalog, admission=forged, expected_principal="principal-fixture",
    )) == "catalog_secret_direct", "PC-N22 manual digest-matching admission bypassed catalog denylist")
    check(driver.steps == 0 and not driver.completed, "PC-N22 manual admission reached driver claim")
    check(len(gateway.started) == 0 and gateway.send_count == 0, "PC-N22 manual admission reached owner start/send")
    worker.close()
    print("[passed] pc_catalog_secret_manual_admission_rejected_before_claim")


def test_pc_catalog_mutation_after_admission_rejected_before_claim():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    driver = MiniDriver(lifecycle_identity(run_id, "catalog-mutation"))
    gateway = FakeExecutorGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    registration = worker.attach(binding)
    catalog = {"tools": []}
    admission = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog=catalog,
    )
    catalog["tools"].append("mutated-after-admission")
    check(rejection_code(lambda: worker.prepare_dispatch(binding, registration, catalog, admission=admission)) == "incarnation_mismatch",
          "PC-N42 catalog mutation after admission accepted")
    check(driver.steps == 0 and gateway.send_count == 0 and len(gateway.started) == 0,
          "PC-N42 catalog mutation reached driver claim/start/send")
    owner = ProviderOwner = None
    worker.close()
    print("[passed] pc_catalog_mutation_after_admission_rejected_before_claim")


def test_pc_budget_exhaustion_and_status_query_limit():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())

    class CountingOperationDriver(MiniDriver):
        def __init__(self, identity, disposition="timeout"):
            super().__init__(identity)
            self.operation_calls = 0
            self.disposition = disposition

        def step(self, scope_id, *, allow_dispatch=True):
            self.steps += 1
            if self.steps == 1 and allow_dispatch:
                def operation():
                    self.operation_calls += 1
                    return SimpleNamespace(disposition=self.disposition, wall_ms=0)
                return SimpleNamespace(
                    progress=True, dispatch=operation, token=object(), idle=False,
                    pending_work=False, recovery_has_more=False,
                )
            return SimpleNamespace(progress=False, dispatch=None, token=None, idle=True,
                                   pending_work=False, recovery_has_more=False)

    class PreSendBudgetGateway(FakeExecutorGateway):
        def send(self, owner, dispatch, *, context=None):
            self.send_count += 1
            return ExecutionResult(
                "known_not_sent", value={"reason": "budget_exhausted_before_send"},
                digest=dispatch.context.budget_digest, cleanup="complete",
            )

    identity = lifecycle_identity(run_id, "budget-pre-send")
    driver = CountingOperationDriver(identity)
    gateway = PreSendBudgetGateway()
    worker = RuntimeWorker(driver, gateway)
    binding = make_lifecycle_binding(session_id, run_id)
    completed = worker.pump(binding, worker.attach(binding), {"tools": []}, admission=worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog={"tools": []},
    ))
    check(completed == 1 and gateway.send_count == 1 and driver.operation_calls == 0,
          "PC-N17 pre-send budget exhaustion called provider operation")
    check(len(driver.completed) == 1 and not worker.reconcile_debt(),
          "PC-N17 explicit pre-send negative evidence did not settle cleanly")
    worker.close()

    class UncertainAfterOperationGateway(FakeExecutorGateway):
        pass

    identity2 = lifecycle_identity(run_id, "status-budget")
    driver2 = CountingOperationDriver(identity2)
    inner = UncertainAfterOperationGateway(uncertain_statuses=["unknown", "unknown", "found"])
    gateway2 = RecordingGateway(inner)
    budget = ProviderBudget(status_query_budget=8, cleanup_ms=1)
    worker2 = RuntimeWorker(
        driver2, gateway2, reconcile_limit=1,
        budget_policy=lambda principal, current_binding, catalog: budget,
    )
    binding2 = make_lifecycle_binding(session_id, run_id)
    admission2 = worker2.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding2, catalog={"tools": []},
    )
    completed = worker2.pump(binding2, worker2.attach(binding2), {"tools": []}, admission=admission2)
    check(completed == 1 and inner.send_count == 1 and driver2.operation_calls == 1,
          "PC-N18 uncertain timeout did not invoke exactly one original operation")
    check(gateway2.contexts and gateway2.contexts[0].budget.status_query_budget == 8,
          "PC-N39 advisory status query budget view missing from context")
    check(len(inner.status_calls) == 1, "PC-N39 owner-thread reconcile_limit did not bound status queries")
    debt = worker2.reconcile_debt().get(identity2.attempt_id)
    check(debt is not None and debt.get("queries") == 1 and debt.get("blocked") is True,
          "PC-N39 exhausted owner-thread query limit did not retain blocked debt")
    tracker = next(iter(worker2._trackers.values()))
    check(tracker.snapshot().stage == "blocked_unknown", "PC-N39 exhaustion did not become blocked_unknown")
    worker2.pump(binding2, worker2.attach(binding2), {"tools": []}, admission=admission2)
    check(inner.send_count == 1 and driver2.operation_calls == 1,
          "PC-N23/N39 exhausted uncertainty auto-resent side effects")
    worker2.close()
    print("[passed] pc_budget_exhaustion_status_limit_no_resend")


def test_pc_recovery_admission_budget_widening_rejected():
    session_id = str(uuid.uuid4())
    run_id = str(uuid.uuid4())
    binding = make_lifecycle_binding(session_id, run_id)
    budget = ProviderBudget(status_query_budget=2, cleanup_ms=1)
    driver = MiniDriver(lifecycle_identity(run_id, "recovery-budget"))
    worker = RuntimeWorker(driver, FakeExecutorGateway(), budget_policy=lambda principal, current_binding, catalog: budget)
    admission = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog={"tools": []},
    )
    check(validate_recovery_admission(admission, previous_admission=admission) is True, "PC-N37 fresh advisory recovery admission rejected")
    check(admission.budget_view is budget and admission.budget_enforcement == "advisory",
          "PC-N37 recovery admission reset or re-derived the advisory budget object")
    check(denial_code(lambda: validate_recovery_admission(admission)) == "recovery admission budget lineage",
          "PC-N37 budget-bearing recovery without previous admission accepted")
    widened_budget = ProviderBudget(status_query_budget=3, cleanup_ms=2)
    widened = worker.context_factory.create_admission(
        principal_ref="principal-fixture", binding=binding, catalog={"tools": []},
    )
    widened = dataclasses.replace(widened, budget_view=widened_budget)
    check(denial_code(lambda: validate_recovery_admission(widened, previous_admission=admission)) == "recovery admission budget widening",
          "PC-N37 enlarged recovery budget accepted")
    narrowed_budget = ProviderBudget(status_query_budget=1, cleanup_ms=1)
    narrowed = dataclasses.replace(admission, budget_view=narrowed_budget)
    check(validate_recovery_admission(narrowed, previous_admission=admission) is True,
          "PC-N37 narrowed recovery budget rejected")
    for label, mutate in (
        ("frozen-admission", lambda: setattr(admission, "budget_enforcement", "hard")),
        ("frozen-budget", lambda: setattr(budget, "status_query_budget", 99)),
    ):
        try:
            mutate()
        except dataclasses.FrozenInstanceError:
            pass
        else:
            raise AssertionError("PC-N37 " + label + " mutation accepted")
    check(denial_code(lambda: validate_recovery_admission(dataclasses.replace(
        admission, budget_enforcement="none",
    ))) == "recovery admission budget", "PC-N37 advisory budget downgrade to none accepted")
    check(denial_code(lambda: validate_recovery_admission(dataclasses.replace(
        admission, budget_view=None, budget_enforcement="advisory",
    ))) == "recovery admission budget", "PC-N37 missing budget with advisory claim accepted")
    for widening in ({"max_inflight": 2}, {"side_effect_retries": 1}):
        check(denial_code(lambda widening=widening: dataclasses.replace(budget, **widening)) == "wrong_exception",
              "PC-N37 fixed v1 budget authority widened")
    try:
        dataclasses.replace(budget, max_inflight=2)
    except ValueError:
        pass
    else:
        raise AssertionError("PC-N37 max_inflight widening accepted")
    try:
        dataclasses.replace(budget, side_effect_retries=1)
    except ValueError:
        pass
    else:
        raise AssertionError("PC-N37 side_effect_retries widening accepted")
    check(not hasattr(driver, "reset_budget") and not hasattr(driver, "consume_budget"),
          "PC-N37 driver gained a V24 authoritative budget mutation surface")
    worker.close()
    print("[passed] pc_recovery_admission_budget_widening_rejected")


def test_static_boundaries_and_vector_inventory(vectors):
    check(vectors["format"] == "v27-recovery-n3-vectors-1", "recovery vector format")
    files = [
        ROOT / "v27" / "runtime" / "liveness.py",
        ROOT / "v27" / "runtime" / "recovery.py",
        ROOT / "v27" / "runtime" / "event_publisher.py",
        ROOT / "v27" / "runtime" / "delegation.py",
        ROOT / "v27" / "runtime" / "worker.py",
        ROOT / "v27" / "runtime" / "terminal_barrier.py",
    ]
    forbidden_sql = re.compile(r"\b(?:SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(|psycopg|\bHostDB\b", re.IGNORECASE)
    forbidden_network = re.compile(r"(?m)^\s*(?:import|from)\s+(?:socket|urllib|requests)\b")
    forbidden_sleep = re.compile(r"\btime\.sleep\s*\(")
    forbidden_logging = re.compile(r"(?m)^\s*(?:import\s+logging|from\s+logging|print\s*\()")
    forbidden_secrets = re.compile(r"DEEPSEEK_API_KEY|OPENAI_API_KEY|Authorization|postgresql://|postgres://", re.IGNORECASE)
    for path in files:
        text = path.read_text(encoding="utf-8")
        check(forbidden_sql.search(text) is None, path.name + " exposes SQL/DB surface")
        check(forbidden_network.search(text) is None, path.name + " imports network")
        check(forbidden_sleep.search(text) is None, path.name + " uses time.sleep")
        check(forbidden_logging.search(text) is None, path.name + " logs or prints")
        check(forbidden_secrets.search(text) is None, path.name + " has secret/DSN literal")
    print("[passed] static_boundaries_and_recovery_vector_inventory")


def main() -> int:
    vector_path = HERE / "vectors" / "recovery_golden.json"
    vectors = json.loads(vector_path.read_text(encoding="utf-8"))
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked_tcp(*args, **kwargs):
        raise RuntimeError("network access blocked by N3 recovery tripwire")

    socket.create_connection = blocked_tcp
    urllib.request.urlopen = blocked_tcp
    try:
        test_static_boundaries_and_vector_inventory(vectors)
        test_liveness_monitor_vectors()
        test_tri_state_debt_vectors(vectors)
        test_journal_classification_vectors(vectors)
        test_journal_tail_fail_closed_and_partial_append()
        test_recovery_sanitizer_plan_and_lazy_boundaries(vectors)
        test_worker_liveness_and_recovery_wiring()
        test_worker_terminal_cleanup_close_evict_and_repeat_start()
        test_worker_cleanup_pending_unknown_close_retains_debt_and_blocks_successor()
        test_worker_close_failure_retains_terminal_debt()
        test_worker_send_exception_finishes_on_owner_thread_without_resend()
        test_worker_shutdown_with_inflight_is_bounded_and_retains_debt()
        test_pc_negotiation_failure_precedes_driver_claim()
        test_pc_prepopulated_context_stale_matrix_zero_send()
        test_pc_owner_metadata_mutation_rejected()
        test_pc_shared_gateway_does_not_create_singleton_owner()
        test_pc_principal_mismatch_zero_send()
        test_pc_closed_owner_verb_matrix_zero_callbacks()
        test_pc_post_successor_stale_references_rejected()
        test_pc_optional_verb_context_matrix_zero_callbacks()
        test_pc_late_finish_after_close_rejected_before_status()
        test_pc_catalog_secret_manual_admission_rejected_before_claim()
        test_pc_catalog_mutation_after_admission_rejected_before_claim()
        test_pc_budget_exhaustion_and_status_query_limit()
        test_pc_recovery_admission_budget_widening_rejected()
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N3 runtime liveness and recovery; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
