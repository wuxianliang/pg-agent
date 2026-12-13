#!/usr/bin/env python3
"""Standalone N4 advanced coordination and executor-conformance gate."""
from __future__ import annotations

import hashlib
import inspect
import json
import re
import socket
import sys
import urllib.request
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v27.providers.base import DispatchIdentity, GatewayContext, GatewayDispatch, ProviderBudget  # noqa: E402
from v27.providers.fake import FakeExecutorGateway  # noqa: E402
from v27.providers.v25_executor import (  # noqa: E402
    V25ConformanceError,
    V25ExecutorGateway,
    V25FixtureExecutor,
    V25PermitNotRecoverable,
    receipt_body_digest as v25_receipt_digest,
    valid_v25_receipt,
)
from v27.providers.v26_executor import (  # noqa: E402
    V26ConformanceError,
    V26ExecutorGateway,
    V26FixtureExecutor,
    receipt_body_digest as v26_receipt_digest,
    valid_v26_receipt,
)
from v27.runtime.attempt import AttemptLifecycleTracker  # noqa: E402
from v27.runtime.compaction import CompactionCoordinator, CompactionEvidence, CompactionEvidenceError  # noqa: E402
from v27.runtime.decision import DecisionCoordinator  # noqa: E402
from v27.runtime.recovery import assess_debt  # noqa: E402
from v27.session.models import DELIVERY_STATES, DISPOSITIONS, WAKE_REASONS, canonical_digest  # noqa: E402

CASES = 0


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def expect_exception(fn, exc_type, text: str | None = None) -> bool:
    global CASES
    CASES += 1
    try:
        fn()
    except exc_type as exc:
        if text is not None and text not in str(exc):
            raise AssertionError(f"exception text mismatch: {exc}")
        return True
    except Exception as exc:
        raise AssertionError(f"wrong exception type: {type(exc).__name__}") from exc
    raise AssertionError(f"expected {exc_type.__name__}")


def load_vectors():
    with (HERE / "vectors" / "provider_gateway_golden.json").open("r", encoding="utf-8") as handle:
        return json.load(handle)


def identity(kind="tool_call", *, seed="a") -> DispatchIdentity:
    return DispatchIdentity(
        attempt_id=(seed[0] * 64)[:64],
        run_id="00000000-0000-0000-0000-000000000101",
        scope_id="00000000-0000-0000-0000-000000000102",
        effect_id="00000000-0000-0000-0000-000000000103",
        driver_epoch="7",
        task_id="00000000-0000-0000-0000-000000000104",
        kind=kind,
        canonical_payload_digest="f" * 64,
    )


def context_for(ident) -> GatewayContext:
    budget = ProviderBudget(status_query_budget=2, cleanup_ms=5)
    return GatewayContext(
        principal_ref="principal-fixture",
        session_id="00000000-0000-0000-0000-000000000110",
        run_id=ident.run_id,
        binding_generation=1,
        incarnation_id="incarnation-fixture",
        registration_seq=1,
        identity=ident,
        attempt_sequence=1,
        fence_digest="c" * 64,
        catalog_digest="d" * 64,
        budget_digest=budget.digest,
        budget=budget,
    )


def test_n5_provider_contract_declarations(vectors):
    rows = vectors["n5_provider_contracts"]
    gateways = {
        "fake": FakeExecutorGateway(),
        "v25": V25ExecutorGateway(V25FixtureExecutor({})),
        "v26": V26ExecutorGateway(V26FixtureExecutor({})),
    }
    for name, gateway in gateways.items():
        row = rows[name]
        contract = gateway.contract()
        check(contract.capabilities == gateway.capabilities(), f"{name} capabilities diverged from contract")
        check(contract.to_mapping() == {key: value for key, value in row.items() if key != "digest"},
              f"{name} contract shape mismatch")
        check(contract.digest == row["digest"], f"{name} contract digest mismatch")
        check(contract.budget_enforcement == "none", f"{name} overclaimed budget enforcement")
        check(contract.secret_policy == "none_required", f"{name} overclaimed secret surface")
        for method_name in ("start", "send", "interrupt", "cleanup", "subscribe", "status", "reconcile", "close"):
            parameter = inspect.signature(getattr(gateway, method_name)).parameters.get("context")
            check(parameter is not None and parameter.kind is inspect.Parameter.KEYWORD_ONLY,
                  f"{name}.{method_name} missing keyword-only optional context")
    check(gateways["v25"].contract().conformance_only is True, "v25 conformance_only not truthful")
    check(gateways["v26"].contract().conformance_only is True, "v26 conformance_only not truthful")

    no_reconcile = FakeExecutorGateway(reconcile_supported=False).contract()
    row = rows["fake_no_reconcile"]
    check(no_reconcile.to_mapping() == {key: value for key, value in row.items() if key != "digest"},
          "fake no-reconcile contract shape mismatch")
    check(no_reconcile.digest == row["digest"] and no_reconcile.capabilities.reconcile is False,
          "fake no-reconcile contract digest/capability mismatch")

    fake = gateways["fake"]
    ident = identity(kind="model", seed="c")
    context = context_for(ident)
    owner = fake.start("owner-n5-contract", {"run_id": ident.run_id, "driver_epoch": ident.driver_epoch}, {}, context=context)
    calls = []
    def operation():
        calls.append("called")
        return type("Outcome", (), {"disposition": "responded", "wall_ms": 1})()
    result = fake.send(owner, GatewayDispatch(ident, operation, context), context=context)
    check(result.disposition == "responded" and calls == ["called"], "valid optional context rejected by fake")
    wrong_context = context_for(identity(kind="model", seed="d"))
    before = fake.send_count
    expect_exception(lambda: fake.send(owner, GatewayDispatch(ident, operation), context=wrong_context),
                     ValueError, "context_identity_mismatch")
    check(fake.send_count == before and calls == ["called"], "mismatched context reached fake provider operation")
    print("[passed] n5_provider_contract_declarations")


def observation(status="completed", effects=(), pending=False):
    return SimpleNamespace(run={"status": status}, effects=tuple(effects), pending=pending)


def effect(kind="tool_call", status="claimed", effect_id="effect-tool"):
    return {"effect_id": effect_id, "kind": kind, "status": status, "run_id": "run"}


def compaction_evidence(*, tracker=None, status="completed", effects=(), pending=False,
                        debt=None, barrier="complete", successor=True,
                        run_id="run-terminal", binding=1, window=None):
    return CompactionEvidence.from_driver_observation(
        run_id=run_id,
        binding_generation=binding,
        tracker_snapshot=tracker,
        observation=observation(status, effects, pending),
        debt=assess_debt(False, False) if debt is None else debt,
        terminal_barrier_state=barrier,
        successor_arbitrated=successor,
        window={"run_id": run_id, "through_event_seq": 9} if window is None else window,
    )


def test_compaction_active_tool_and_drain_guards(vectors):
    tracker = AttemptLifecycleTracker()
    tracker.capture(identity("tool_call"))
    coordinator = CompactionCoordinator(clock_ms=lambda: 100)
    decision = coordinator.evaluate(compaction_evidence(tracker=tracker.snapshot()))
    check(decision.action == "deferred_active_tool", "active tracker tool did not block compaction")
    check(decision.task is None and coordinator.scheduled_tasks() == (), "active-tool decision created a task")

    decision = coordinator.evaluate(compaction_evidence(effects=(effect(),)))
    check(decision.action == "deferred_active_tool", "claimed DriverPort-observed tool did not block compaction")
    decision = coordinator.evaluate(compaction_evidence(effects=(effect(status="ready"),)))
    check(decision.action == "deferred_active_tool", "ready DriverPort-observed tool did not block compaction")
    check(sorted(vectors["compaction"]["active_tool_statuses"]) == ["claimed", "ready"],
          "active tool golden status set mismatch")

    for pending in (True, None):
        decision = coordinator.evaluate(compaction_evidence(pending=pending))
        check(decision.action == "deferred_observation_pending",
              f"observation pending={pending} did not block compaction")

    for debt_args, state in (((None, False), "unknown"), ((False, None), "unknown"), ((True, False), "debt")):
        decision = coordinator.evaluate(compaction_evidence(debt=assess_debt(*debt_args)))
        check(decision.action == "deferred_debt" and decision.debt_state == state,
              f"tri-state debt {debt_args} did not retain compaction debt")
    expect_exception(lambda: compaction_evidence(effects=({"effect_id": 7, "kind": "tool_call", "status": "claimed"},)),
                     CompactionEvidenceError, "effect drain identity")
    print("[passed] compaction_active_tool_and_debt_drain_fail_closed")


def test_compaction_terminal_successor_and_bounded_schedule(vectors):
    coordinator = CompactionCoordinator(
        clock_ms=lambda: 1_000, schedule_delay_ms=25, schedule_budget_ms=vectors["compaction"]["schedule"]["budget_ms"],
        max_scheduled=vectors["compaction"]["schedule"]["max_scheduled"],
    )
    cases = (
        ({"status": "running"}, "deferred_not_terminal"),
        ({"barrier": "publication_pending"}, "deferred_terminal_barrier"),
        ({"barrier": "teardown_uncertain"}, "deferred_terminal_barrier"),
        ({"successor": False}, "deferred_successor_arbitration"),
    )
    for overrides, expected in cases:
        decision = coordinator.evaluate(compaction_evidence(**overrides))
        check(decision.action == expected and decision.task is None, f"{expected} ordering mismatch")

    first = coordinator.evaluate(compaction_evidence())
    check(first.action == "scheduled" and first.task is not None, "terminal drained arbitrated window not scheduled")
    task = first.task
    check(task.attempt_budget == vectors["compaction"]["schedule"]["attempt_budget"],
          "compaction attempt budget not bounded to golden")
    check(task.inline_provider is False and vectors["compaction"]["schedule"]["inline_provider"] is False,
          "compaction task permits inline provider execution")
    check(task.not_before_ms == 1025 and task.deadline_ms == 31025,
          "compaction schedule delay/deadline wrong")
    check(task.task_id == canonical_digest({
        "run_id": "run-terminal", "binding_generation": 1, "window_digest": task.window_digest,
    }), "compaction task id not deterministic over fence/window")

    duplicate = coordinator.evaluate(compaction_evidence())
    check(duplicate.action == "already_scheduled" and duplicate.task == task,
          "same terminal window was scheduled twice")
    second = coordinator.evaluate(compaction_evidence(binding=2))
    check(second.action == "scheduled" and second.task != task,
          "successor binding did not receive a distinct bounded schedule")
    third = coordinator.evaluate(compaction_evidence(run_id="run-other", window={"run_id": "run-other"}))
    check(third.action == "scheduled", "distinct terminal window below cap was not scheduled")
    fourth = coordinator.evaluate(compaction_evidence(run_id="run-fourth", window={"run_id": "run-fourth"}))
    check(fourth.action == "exhausted" and fourth.task is None,
          "schedule cap did not bound compaction intents")
    check(len(coordinator.scheduled_tasks()) == vectors["compaction"]["schedule"]["max_scheduled"],
          "schedule cap mutated")
    check(set(vectors["compaction"]["actions"]) >= {first.action, duplicate.action, third.action, fourth.action},
          "compaction action escaped golden closed set")
    signature = inspect.signature(CompactionCoordinator.__init__)
    check("provider" not in signature.parameters and "executor" not in signature.parameters and "gateway" not in signature.parameters,
          "compaction coordinator has an inline provider/executor input")
    print("[passed] compaction_terminal_successor_arbitration_bounded_schedule")


def test_decision_request_cancel_and_generation(vectors):
    d0, d1, d2, d3 = "0" * 64, "1" * 64, "2" * 64, "3" * 64
    coordinator = DecisionCoordinator(d0)
    check(coordinator.generation == vectors["decision"]["initial_generation"], "initial decision generation mismatch")

    accepted = coordinator.request(
        request_key="rk", session_id="session", run_id="run", binding_generation=1, payload_digest=d1,
    )
    check(accepted.status == "accepted" and accepted.request.generation == 1, "decision request not accepted at generation 1")
    replay = coordinator.request(
        request_key="rk", session_id="session", run_id="run", binding_generation=1, payload_digest=d1,
    )
    check(replay.status == "replay" and replay.request == accepted.request, "exact decision request was not replay")
    conflict = coordinator.request(
        request_key="rk", session_id="session", run_id="run", binding_generation=1, payload_digest=d2,
    )
    check(conflict.status == vectors["decision"]["same_key_same_generation_different_payload"],
          "same-generation key/payload conflict missing")

    submitted = coordinator.submit_result(accepted.request.decision_id, generation=1, outcome_digest=d3)
    check(submitted.status == "completed", "current-generation decision result rejected")
    ready = coordinator.readiness(accepted.request.decision_id)
    check(ready.state == "ready" and ready.usable and ready.result.outcome_digest == d3,
          "current-generation decision result not ready")

    generation = coordinator.advance_configuration(d2)
    check(generation == vectors["decision"]["advanced_generation"] and coordinator.generation == 2,
          "configuration generation did not advance monotonically")
    stale = coordinator.readiness(accepted.request.decision_id)
    check(stale.state == vectors["decision"]["old_result_after_advance"] and not stale.usable,
          "old decision result remained usable after new configuration")

    renewed = coordinator.request(
        request_key="rk", session_id="session", run_id="run", binding_generation=1, payload_digest=d1,
    )
    check(renewed.status == vectors["decision"]["same_key_new_generation"] and renewed.request.generation == 2,
          "same input in a new configuration did not require a new decision")
    check(renewed.request.decision_id != accepted.request.decision_id,
          "new-generation decision reused old identity")
    old_result_for_new = coordinator.submit_result(renewed.request.decision_id, generation=1, outcome_digest=d3)
    check(old_result_for_new.status == "stale_generation", "old-generation result admitted as current")
    check(coordinator.readiness(renewed.request.decision_id).state == "pending",
          "old-generation result poisoned or satisfied the new-configuration request")
    check(coordinator.submit_result(renewed.request.decision_id, generation=2, outcome_digest=d3).status == "completed",
          "correct new-generation result was blocked by stale evidence")
    check(coordinator.readiness(renewed.request.decision_id).usable,
          "correct new-generation decision result not usable")

    pending = coordinator.request(
        request_key="cancel", session_id="session", run_id="run", binding_generation=1, payload_digest=d1,
    )
    cancelled = coordinator.cancel(pending.request.decision_id)
    check(cancelled.status == "cancelled", "pending decision cancel rejected")
    check(coordinator.cancel(pending.request.decision_id).status == vectors["decision"]["cancel_exact_replay"],
          "exact cancellation repeat was not replay")
    check(coordinator.submit_result(pending.request.decision_id, generation=2, outcome_digest=d3).status == "cancelled",
          "cancelled decision accepted a later result")
    check(coordinator.readiness(pending.request.decision_id).state == "cancelled",
          "cancelled decision readiness wrong")
    check(coordinator.cancel(accepted.request.decision_id).status == "conflict",
          "completed decision was cancellable")
    check(coordinator.readiness("4" * 64).state == "missing", "unknown decision id was not missing")
    check(set(vectors["decision"]["readiness_states"]) == {"ready", "pending", "cancelled", "missing", "stale_generation"},
          "decision readiness golden closed set mismatch")
    check("generation" not in inspect.signature(DecisionCoordinator.advance_configuration).parameters,
          "caller-controlled decision readiness generation surface exists")
    check(not hasattr(coordinator, "set_generation") and not hasattr(coordinator, "restore"),
          "durable/caller-controlled decision generation surface exists")
    print("[passed] decision_request_cancel_readiness_generation")


def v25_receipt(identity, outcome, *, tamper=False):
    receipt = {
        "schema_version": "v25-execution-receipt-conformance-v1",
        "attempt_id": identity.attempt_id,
        "effect_id": identity.effect_id,
        "run_id": identity.run_id,
        "outcome": outcome,
    }
    receipt["receipt_digest"] = v25_receipt_digest(receipt)
    if tamper:
        receipt["receipt_digest"] = "0" * 64
    return receipt


def v25_record(identity, outcome="responded_ok", *, negative=False, cleanup="complete",
               boundary=True, state="settled", receipt=True, tamper=False):
    return {
        "state": state,
        "outcome": outcome,
        "negative_evidence": negative,
        "cleanup": cleanup,
        "boundary_committed": boundary,
        "boundary_id": "boundary-1",
        "receipt": v25_receipt(identity, outcome, tamper=tamper) if receipt else None,
    }


def v25_gateway(record_by_attempt):
    fixture = V25FixtureExecutor(record_by_attempt)
    gateway = V25ExecutorGateway(fixture)
    owner = gateway.start("owner-v25", {"run_id": identity().run_id, "driver_epoch": "7"}, {})
    return fixture, gateway, owner


def bind_and_dispatch(gateway, owner, ident, *, boundary="boundary-1", operation=None):
    permit = gateway.issue_permit(ident, boundary_id=boundary, ticket_digest="e" * 64)
    gateway.bind_permit(owner, permit)
    calls = []
    def op():
        calls.append("called")
        return "fixture-output"
    return permit, GatewayDispatch(ident, operation or op), calls


def test_v25_capabilities_permit_and_positive_translation(vectors):
    ident = identity()
    fixture, gateway, owner = v25_gateway({ident.attempt_id: v25_record(ident)})
    caps = gateway.capabilities()
    expected = vectors["v25"]["capability_shape"]
    for field, value in expected.items():
        check(getattr(caps, field) is value, f"v25 capability {field} mismatch")
    check((caps.model, caps.tool, caps.wasm) == (False, False, False), "v25 adapter overreported non-process capabilities")

    permit, dispatch, calls = bind_and_dispatch(gateway, owner, ident)
    check(permit.serializable is False and permit.same_process_only is True,
          "v25 permit exposed as recoverable/wire token")
    expect_exception(lambda: gateway.rebuild_permit({"permit_id": permit.permit_id}), V25PermitNotRecoverable,
                     "permit_not_recoverable")
    result = gateway.send(owner, dispatch)
    check(result.disposition == vectors["v25"]["outcome_map"]["responded_ok"] == "responded",
          "v25 responded_ok did not map to interpretable responded")
    check(result.cleanup == "complete" and result.residual_debt is None, "v25 positive cleanup/debt wrong")
    check(result.digest == canonical_digest(ident.to_mapping()), "v25 result digest not bound to original identity")
    check(fixture.operation_calls == 1 and calls == ["called"], "v25 fixture execution count wrong")
    check(gateway.status(owner, ident) == "found", "valid v25 receipt did not produce found status")
    evidence = {
        "attempt_id": ident.attempt_id,
        "effect_id": ident.effect_id,
        "run_id": ident.run_id,
        "canonical_payload_digest": ident.canonical_payload_digest,
    }
    check(gateway.reconcile(owner, ident, evidence).disposition == "responded",
          "exact original-identity v25 reconcile rejected")
    check(valid_v25_receipt(v25_receipt(ident, "responded_ok"), ident, "responded_ok"),
          "v25 receipt digest helper/validator mismatch")
    print("[passed] v25_capability_permit_positive_translation")


def test_v25_not_sent_unknown_and_negative_fixtures(vectors):
    ident = identity(seed="b")
    record = v25_record(ident, "known_not_sent", negative=True)
    fixture, gateway, owner = v25_gateway({ident.attempt_id: record})
    permit, dispatch, _ = bind_and_dispatch(gateway, owner, ident)
    result = gateway.send(owner, dispatch)
    check(result.disposition == vectors["v25"]["outcome_map"]["known_not_sent_with_negative_evidence"] == "known_not_sent",
          "v25 explicit negative evidence did not map to known_not_sent")
    check(gateway.status(owner, ident) == "known_not_sent", "v25 explicit negative evidence status wrong")

    uncertain_ident = identity(seed="c")
    uncertain_record = v25_record(uncertain_ident, "known_not_sent", negative=False)
    fixture, gateway, owner = v25_gateway({uncertain_ident.attempt_id: uncertain_record})
    permit, dispatch, _ = bind_and_dispatch(gateway, owner, uncertain_ident)
    result = gateway.send(owner, dispatch)
    check(result.disposition == vectors["v25"]["outcome_map"]["known_not_sent_without_negative_evidence"] == "send_uncertain",
          "v25 not_sent without negative evidence was collapsed")
    check(result.cleanup == "unknown" and result.residual_debt["automatic_retry"] is False,
          "v25 mixed known_not_sent/unknown debt shape")
    check(gateway.status(owner, uncertain_ident) == "unknown",
          "v25 settled-looking record without evidence became pending/found")

    mismatched = identity(seed="d")
    fixture, gateway, owner = v25_gateway({mismatched.attempt_id: v25_record(mismatched)})
    other_permit = gateway.issue_permit(identity(seed="e"), boundary_id="boundary-1", ticket_digest="e" * 64)
    gateway.bind_permit(owner, other_permit)
    before = fixture.operation_calls
    expect_exception(lambda: gateway.send(owner, GatewayDispatch(mismatched, lambda: None)), V25ConformanceError,
                     "permit_identity_mismatch")
    check(fixture.operation_calls == before, "v25 identity mismatch still executed operation")

    fence_bad = identity(seed="3")
    fixture, gateway, owner = v25_gateway({fence_bad.attempt_id: v25_record(fence_bad)})
    bad_fence_owner = gateway.start("bad-fence-v25", {"run_id": "wrong-run", "driver_epoch": "7"}, {})
    permit = gateway.issue_permit(fence_bad, boundary_id="boundary-1", ticket_digest="e" * 64)
    expect_exception(lambda: gateway.bind_permit(bad_fence_owner, permit), V25ConformanceError,
                     "fence_identity_mismatch")
    typed_bad_owner = gateway.start("typed-bad-fence-v25", {"run_id": fence_bad.run_id, "driver_epoch": 7}, {})
    expect_exception(lambda: gateway.bind_permit(typed_bad_owner, permit), V25ConformanceError,
                     "fence_identity_mismatch")
    check(fixture.operation_calls == 0, "v25 fence mismatch reached fixture execution")
    gateway.bind_permit(owner, permit)
    other_owner = gateway.start("other-owner-v25", {"run_id": fence_bad.run_id, "driver_epoch": "7"}, {})
    expect_exception(lambda: gateway.bind_permit(other_owner, permit), V25ConformanceError,
                     "permit_owner_mismatch")

    consumed_ident = identity(seed="f")
    fixture, gateway, owner = v25_gateway({consumed_ident.attempt_id: v25_record(consumed_ident)})
    permit, dispatch, _ = bind_and_dispatch(gateway, owner, consumed_ident)
    gateway.send(owner, dispatch)
    before = fixture.operation_calls
    expect_exception(lambda: gateway.send(owner, dispatch), V25ConformanceError, "permit_consumed")
    check(fixture.operation_calls == before, "consumed v25 permit caused second external operation")

    no_boundary = identity(seed="0")
    fixture, gateway, owner = v25_gateway({no_boundary.attempt_id: v25_record(no_boundary, boundary=False)})
    permit, dispatch, _ = bind_and_dispatch(gateway, owner, no_boundary)
    before = fixture.operation_calls
    expect_exception(lambda: gateway.send(owner, dispatch), V25ConformanceError, "committed_boundary_missing")
    check(fixture.operation_calls == before, "v25 dispatched without committed boundary evidence")

    tampered = identity(seed="1")
    record = v25_record(tampered, tamper=True)
    fixture, gateway, owner = v25_gateway({tampered.attempt_id: record})
    evidence = {
        "attempt_id": tampered.attempt_id,
        "effect_id": tampered.effect_id,
        "run_id": tampered.run_id,
        "canonical_payload_digest": tampered.canonical_payload_digest,
    }
    check(gateway.status(owner, tampered) == "unknown", "tampered v25 receipt produced found status")
    permit, dispatch, _ = bind_and_dispatch(gateway, owner, tampered)
    forged_send = gateway.send(owner, dispatch)
    check(forged_send.disposition == "send_uncertain" and
          forged_send.residual_debt["reason"] == "receipt_missing_or_invalid",
          "tampered v25 receipt produced an interpretable send outcome")
    check(forged_send.residual_debt["automatic_retry"] is False,
          "invalid v25 receipt enabled automatic retry")
    reconcile = gateway.reconcile(owner, tampered, evidence)
    check(reconcile.disposition == "send_uncertain" and reconcile.residual_debt["reason"] == "receipt_invalid",
          "tampered v25 receipt reconciled as a valid outcome")
    check("receipt" not in str(reconcile.value).lower(), "v26/v25 adapter fabricated receipt-shaped output")
    bad_evidence = dict(evidence, effect_id="wrong")
    check(gateway.reconcile(owner, tampered, bad_evidence).residual_debt["reason"] == "late_evidence_identity_mismatch",
          "v25 late evidence identity mismatch not rejected")

    pending_ident = identity(seed="4")
    pending_record = v25_record(pending_ident, outcome=None, receipt=False, state="dispatched")
    pending_record.pop("outcome")
    fixture, gateway, owner = v25_gateway({pending_ident.attempt_id: pending_record})
    check(gateway.status(owner, pending_ident) == "pending", "v25 in-flight boundary evidence was not pending")
    uncertain_status_ident = identity(seed="5")
    uncertain_status_record = v25_record(uncertain_status_ident, "uncertain", receipt=False, state="dispatched")
    fixture, gateway, owner = v25_gateway({uncertain_status_ident.attempt_id: uncertain_status_record})
    check(gateway.status(owner, uncertain_status_ident) == "unknown",
          "v25 uncertain outcome was reported as still pending")

    cleanup_ident = identity(seed="a")
    cleanup_record = v25_record(cleanup_ident, cleanup="pending")
    fixture, gateway, owner = v25_gateway({cleanup_ident.attempt_id: cleanup_record})
    permit, dispatch, _ = bind_and_dispatch(gateway, owner, cleanup_ident)
    cleanup_result = gateway.send(owner, dispatch)
    check(cleanup_result.disposition == "responded" and cleanup_result.cleanup == "pending",
          "v25 cleanup state not translated")
    check(cleanup_result.residual_debt["reason"] == "cleanup_pending",
          "v25 cleanup pending did not retain residual debt")
    print("[passed] v25_not_sent_unknown_permit_receipt_negative_vectors")


def v26_receipt(identity, outcome, *, tamper=False, input_hash=None):
    receipt = {
        "schema_version": "v26-execution-receipt-conformance-v1",
        "attempt_id": identity.attempt_id,
        "effect_id": identity.effect_id,
        "run_id": identity.run_id,
        "input_hash": identity.canonical_payload_digest if input_hash is None else input_hash,
        "outcome": outcome,
    }
    receipt["receipt_digest"] = v26_receipt_digest(receipt)
    if tamper:
        receipt["receipt_digest"] = "0" * 64
    return receipt


def v26_record(identity, outcome, *, negative=False, cleanup="complete", receipt=True, tamper=False,
               input_hash=None):
    return {
        "intent_committed": True,
        "outcome": outcome,
        "negative_evidence": negative,
        "cleanup": cleanup,
        "receipt": v26_receipt(identity, outcome, tamper=tamper, input_hash=input_hash) if receipt else None,
    }


def v26_gateway(records):
    fixture = V26FixtureExecutor(records)
    gateway = V26ExecutorGateway(fixture)
    owner = gateway.start("owner-v26", {"run_id": identity().run_id, "driver_epoch": "7"}, {})
    return fixture, gateway, owner


def test_v26_capabilities_and_five_outcome_translation(vectors):
    ident = identity()
    fixture, gateway, owner = v26_gateway({})
    caps = gateway.capabilities()
    for field, value in vectors["v26"]["capability_shape"].items():
        check(getattr(caps, field) is value, f"v26 capability {field} mismatch")
    check((caps.model, caps.tool) == (False, False), "v26 adapter overreported model/tool capabilities")

    outcomes = (
        ("succeeded", False, "responded"),
        ("attempt_failed", False, "responded"),
        ("not_sent", True, "known_not_sent"),
        ("not_sent", False, "send_uncertain"),
        ("aborted", False, "send_uncertain"),
        ("unknown", False, "send_uncertain"),
    )
    for index, (outcome, negative, expected) in enumerate(outcomes):
        item = identity(kind="process", seed=format(index + 2, "x"))
        record = v26_record(item, outcome, negative=negative)
        fixture, gateway, owner = v26_gateway({item.attempt_id: record})
        result = gateway.send(owner, GatewayDispatch(item, lambda: "fixture"))
        check(result.disposition == expected, f"v26 {outcome}/{negative} mapping mismatch")
        key = outcome + ("_with_negative_evidence" if outcome == "not_sent" and negative else "_without_negative_evidence" if outcome == "not_sent" else "")
        check(vectors["v26"]["outcome_map"][key] == expected, f"v26 golden outcome map mismatch for {key}")
        check(fixture.operation_calls == 1 and gateway.send_count == 1,
              "v26 adapter retried or suppressed exactly-one fixture operation")
        if expected == "send_uncertain":
            check(result.cleanup == "unknown" and result.residual_debt["automatic_retry"] is False,
                  "v26 uncertain outcome missing retained debt")
        elif outcome != "not_sent":
            check(result.cleanup == "complete" and result.residual_debt is None,
                  "v26 interpretable outcome cleanup/debt wrong")
    print("[passed] v26_five_outcome_translation_no_retry")


def test_v26_fence_receipt_and_negative_fixtures(vectors):
    ident = identity(seed="9")
    fixture, gateway, good_owner = v26_gateway({ident.attempt_id: v26_record(ident, "succeeded")})
    bad_owner = gateway.start("bad-owner", {"run_id": "wrong-run", "driver_epoch": "7"}, {})
    before = fixture.operation_calls
    expect_exception(lambda: gateway.send(bad_owner, GatewayDispatch(ident, lambda: None)), V26ConformanceError,
                     "fence_identity_mismatch")
    typed_bad_owner = gateway.start("typed-bad-owner", {"run_id": ident.run_id, "driver_epoch": 7}, {})
    expect_exception(lambda: gateway.send(typed_bad_owner, GatewayDispatch(ident, lambda: None)), V26ConformanceError,
                     "fence_identity_mismatch")
    check(fixture.operation_calls == before, "v26 fence mismatch still executed operation")

    tampered = identity(seed="8")
    record = v26_record(tampered, "succeeded", tamper=True)
    fixture, gateway, owner = v26_gateway({tampered.attempt_id: record})
    evidence = {
        "attempt_id": tampered.attempt_id,
        "effect_id": tampered.effect_id,
        "run_id": tampered.run_id,
        "input_hash": tampered.canonical_payload_digest,
    }
    check(gateway.status(owner, tampered) == "unknown", "tampered v26 receipt produced found status")
    reconcile = gateway.reconcile(owner, tampered, evidence)
    check(reconcile.disposition == "send_uncertain" and reconcile.residual_debt["reason"] == "receipt_invalid",
          "tampered v26 receipt reconciled as valid")
    check("receipt" not in str(reconcile.value).lower(), "v26 adapter fabricated receipt-shaped output")
    bad_evidence = dict(evidence, input_hash="0" * 64)
    check(gateway.reconcile(owner, tampered, bad_evidence).residual_debt["reason"] == "late_evidence_identity_mismatch",
          "v26 late evidence input hash mismatch not rejected")

    wrong_input = identity(seed="7")
    record = v26_record(wrong_input, "succeeded", input_hash="0" * 64)
    fixture, gateway, owner = v26_gateway({wrong_input.attempt_id: record})
    check(gateway.status(owner, wrong_input) == "unknown", "v26 input_hash mismatch produced found status")
    check(not valid_v26_receipt(record["receipt"], wrong_input, "succeeded"),
          "v26 receipt validator accepted input_hash mismatch")

    valid = identity(seed="6")
    fixture, gateway, owner = v26_gateway({valid.attempt_id: v26_record(valid, "succeeded")})
    evidence = {
        "attempt_id": valid.attempt_id,
        "effect_id": valid.effect_id,
        "run_id": valid.run_id,
        "input_hash": valid.canonical_payload_digest,
    }
    check(gateway.reconcile(owner, valid, evidence).disposition == "responded",
          "exact v26 original identity/receipt reconcile rejected")
    check(gateway.status(owner, valid) == "found", "valid v26 receipt status was not found")

    pending = identity(seed="5")
    pending_record = v26_record(pending, "unknown", receipt=False)
    pending_record.pop("outcome")
    fixture, gateway, owner = v26_gateway({pending.attempt_id: pending_record})
    check(gateway.status(owner, pending) == "pending", "v26 committed intent without outcome was not pending")
    unknown = identity(seed="4")
    fixture, gateway, owner = v26_gateway({unknown.attempt_id: v26_record(unknown, "unknown", receipt=False)})
    check(gateway.status(owner, unknown) == "unknown", "v26 unknown outcome was reported as still pending")

    cleanup_ident = identity(seed="3")
    fixture, gateway, owner = v26_gateway({cleanup_ident.attempt_id: v26_record(cleanup_ident, "succeeded", cleanup="unknown")})
    cleanup_result = gateway.send(owner, GatewayDispatch(cleanup_ident, lambda: "fixture"))
    check(cleanup_result.disposition == "responded" and cleanup_result.cleanup == "unknown",
          "v26 cleanup state not translated")
    check(cleanup_result.residual_debt["reason"] == "cleanup_unknown",
          "v26 cleanup unknown did not retain residual debt")
    print("[passed] v26_fence_receipt_identity_negative_vectors")


def test_public_api_freeze_and_static_boundaries(vectors):
    api_hash = hashlib.sha256((HERE / "vectors" / "api_cursor_golden.json").read_bytes()).hexdigest()
    check(api_hash == vectors["public_api_freeze"]["api_cursor_golden_sha256"],
          "N0/N1 public cursor golden changed during N4")
    check(sorted(DISPOSITIONS) == sorted(vectors["public_api_freeze"]["dispositions"]),
          "public disposition closed set changed")
    check(sorted(DELIVERY_STATES) == sorted(vectors["public_api_freeze"]["delivery_states"]),
          "public delivery closed set changed")
    check(sorted(WAKE_REASONS) == sorted(vectors["public_api_freeze"]["wake_reasons"]),
          "public wake closed set changed")

    paths = [
        ROOT / "v27" / "runtime" / "compaction.py",
        ROOT / "v27" / "runtime" / "decision.py",
        ROOT / "v27" / "providers" / "v25_executor.py",
        ROOT / "v27" / "providers" / "v26_executor.py",
    ]
    forbidden_import = re.compile(r"(?m)^\s*(?:import|from)\s+(socket|urllib|requests|psycopg|psycopg2|pgembed|duckdb|v25|v26)\b")
    forbidden_surface = re.compile(r"\b(SELECT|INSERT|UPDATE|DELETE)\s+|\.execute\s*\(|time\.sleep\s*\(|logging\.|print\s*\(",
                                   re.IGNORECASE)
    for path in paths:
        text = path.read_text(encoding="utf-8")
        check(forbidden_import.search(text) is None, f"{path.name} imports network/DB/production v25-v26 module")
        check(forbidden_surface.search(text) is None, f"{path.name} contains SQL/sleep/log/print surface")
        check("DEEPSEEK_API_KEY" not in text and "OPENAI_API_KEY" not in text and "Authorization" not in text,
              f"{path.name} contains secret/provider authorization surface")
    check("provider" not in inspect.signature(CompactionCoordinator.evaluate).parameters,
          "compaction evaluation gained provider input")
    print("[passed] public_api_frozen_and_static_n4_boundaries")


def main() -> int:
    vectors = load_vectors()
    original_create_connection = socket.create_connection
    original_urlopen = urllib.request.urlopen

    def blocked_tcp(*args, **kwargs):
        raise RuntimeError("network access blocked by N4 advanced-contracts tripwire")

    socket.create_connection = blocked_tcp
    urllib.request.urlopen = blocked_tcp
    try:
        test_compaction_active_tool_and_drain_guards(vectors)
        test_compaction_terminal_successor_and_bounded_schedule(vectors)
        test_decision_request_cancel_and_generation(vectors)
        test_n5_provider_contract_declarations(vectors)
        test_v25_capabilities_permit_and_positive_translation(vectors)
        test_v25_not_sent_unknown_and_negative_fixtures(vectors)
        test_v26_capabilities_and_five_outcome_translation(vectors)
        test_v26_fence_receipt_and_negative_fixtures(vectors)
        test_public_api_freeze_and_static_boundaries(vectors)
    finally:
        socket.create_connection = original_create_connection
        urllib.request.urlopen = original_urlopen
    print(f"[passed] v27 N4 advanced coordination contracts; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
