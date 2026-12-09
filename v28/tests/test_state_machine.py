#!/usr/bin/env python3
"""Standalone V28 M1 pure state-machine gate; no I/O or positive proof fixture."""
from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v28.contracts as c  # noqa: E402
import v28.domain.state_machine as sm  # noqa: E402

CASES = 0
U1 = "00000000-0000-0000-0000-000000000001"
U2 = "00000000-0000-0000-0000-000000000002"
U3 = "00000000-0000-0000-0000-000000000003"
U4 = "00000000-0000-0000-0000-000000000004"
NOW = "2026-12-09T00:00:00.000000Z"
LEASE = "2026-12-09T00:45:00.000000Z"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def raises(exc, fn) -> bool:
    try:
        fn()
    except exc:
        return True
    except Exception:
        return False
    return False


def card_context(**patch) -> sm.CardTransitionContext:
    values = {
        "expected_revision": 1, "actual_revision": 1,
        "claim_state": None, "expected_claim_epoch": None,
        "actual_claim_epoch": None, "lease_expires_at": None, "now": NOW,
        "active_epic": True, "evidence_attached": True, "quiescence": None,
        "gates_satisfied": True, "usage_final": True, "residual_debt": False,
        "open_transfer": False, "resume_condition_met": True,
    }
    values.update(patch)
    return sm.CardTransitionContext(**values)


def check_card() -> None:
    legal = {
        "card_create": (None, {}),
        "card_ready": (c.CardState.PROPOSED, {}),
        "card_claim": (c.CardState.READY, {}),
        "card_submit": (c.CardState.CLAIMED, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_submit": (c.CardState.IN_PROGRESS, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_accept": (c.CardState.REVIEW, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1, "quiescence": True}),
        "card_reject": (c.CardState.REVIEW, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_block": (c.CardState.CLAIMED, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_block": (c.CardState.IN_PROGRESS, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_block": (c.CardState.REVIEW, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_defer": (c.CardState.READY, {}),
        "card_defer": (c.CardState.BLOCKED, {}),
        "card_resume": (c.CardState.DEFERRED, {}),
        "card_release": (c.CardState.CLAIMED, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1, "quiescence": True}),
        "card_reclaim_begin": (c.CardState.IN_PROGRESS, {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}),
        "card_reclaim_finish": (c.CardState.BLOCKED, {"claim_state": c.ClaimState.QUIESCING, "expected_claim_epoch": 1, "actual_claim_epoch": 1, "open_transfer": True, "quiescence": True}),
        "card_drop": (c.CardState.PROPOSED, {}),
        "card_move": (c.CardState.DEFERRED, {}),
    }
    for command, (current, patch) in legal.items():
        decision = sm.card_transition(command, current, card_context(**patch))
        check(decision.allowed, command + " legal transition")
        check(sm.card_transition_target(command) in c.CardState, command + " target closed")
    # Every table edge not in the complete public table is invalid.
    for command, from_states in sm.CARD_TRANSITIONS.items():
        for state in [None, *c.CardState]:
            if state in from_states:
                continue
            decision = sm.card_transition(command, state, card_context())
            check(not decision.allowed, command + " illegal source")
    check(not sm.card_transition("card_ready", c.CardState.PROPOSED, card_context(expected_revision=2)), "stale Card CAS")
    check(sm.card_transition("card_ready", c.CardState.PROPOSED, card_context(expected_revision=2)).reason_code is c.ErrorCode.STALE_REVISION, "stale revision code")
    check(sm.card_transition("card_claim", c.CardState.READY, card_context(claim_state=c.ClaimState.ACTIVE)).reason_code is c.ErrorCode.CARD_CLAIMED, "retained claim")
    submit_patch = {"claim_state": c.ClaimState.ACTIVE, "lease_expires_at": LEASE, "expected_claim_epoch": 1, "actual_claim_epoch": 1}
    stale_submit = dict(submit_patch, expected_claim_epoch=2)
    check(sm.card_transition("card_submit", c.CardState.CLAIMED, card_context(**stale_submit)).reason_code is c.ErrorCode.STALE_EPOCH, "stale submit epoch")
    check(sm.card_transition("card_submit", c.CardState.CLAIMED, card_context(**dict(submit_patch, evidence_attached=False))).reason_code is c.ErrorCode.EVIDENCE_STALE, "submit evidence required")
    expired_submit = dict(submit_patch, lease_expires_at=NOW)
    check(sm.card_transition("card_submit", c.CardState.CLAIMED, card_context(**expired_submit)).reason_code is c.ErrorCode.STALE_EPOCH, "expired owner submit fenced")
    check(sm.card_transition("card_accept", c.CardState.REVIEW, card_context(**submit_patch, quiescence=None)).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "accept absent quiescence")
    check(sm.card_transition("card_accept", c.CardState.REVIEW, card_context(**submit_patch, quiescence=True, gates_satisfied=False)).reason_code is c.ErrorCode.GATE_UNSATISFIED, "accept gates")
    check(sm.card_transition("card_accept", c.CardState.REVIEW, card_context(**submit_patch, quiescence=True, usage_final=False)).reason_code is c.ErrorCode.INVALID_STATE, "accept usage final")
    check(sm.card_transition("card_accept", c.CardState.REVIEW, card_context(**submit_patch, quiescence=True, residual_debt=True)).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "accept debt")
    check(sm.card_transition("card_release", c.CardState.CLAIMED, card_context(**submit_patch, quiescence=False)).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "release absent quiescence")
    for command, current in (
        ("card_submit", c.CardState.CLAIMED),
        ("card_accept", c.CardState.REVIEW),
        ("card_release", c.CardState.CLAIMED),
        ("card_reclaim_begin", c.CardState.IN_PROGRESS),
    ):
        decision = sm.card_transition(command, current, card_context(claim_state=None, quiescence=True))
        check(not decision.allowed and decision.reason_code is c.ErrorCode.STALE_EPOCH, command + " missing claim fails closed")
    active_owner_cases = (
        ("card_submit", c.CardState.CLAIMED),
        ("card_accept", c.CardState.REVIEW),
        ("card_reject", c.CardState.REVIEW),
        ("card_block", c.CardState.CLAIMED),
        ("card_release", c.CardState.CLAIMED),
        ("card_reclaim_begin", c.CardState.IN_PROGRESS),
        ("card_reclaim_finish", c.CardState.BLOCKED),
    )
    active_owner_base = {
        "claim_state": c.ClaimState.ACTIVE, "expected_claim_epoch": 1,
        "actual_claim_epoch": 1, "lease_expires_at": LEASE, "quiescence": True,
    }
    for command, current in active_owner_cases:
        for patch in (
            {"expected_claim_epoch": None, "actual_claim_epoch": None},
            {"expected_claim_epoch": None},
            {"actual_claim_epoch": None},
            {"expected_claim_epoch": 2},
            {"lease_expires_at": None},
            {"lease_expires_at": NOW},
        ):
            values = dict(active_owner_base, **patch)
            decision = sm.card_transition(command, current, card_context(**values))
            check(not decision.allowed and decision.reason_code is c.ErrorCode.STALE_EPOCH, command + " active claim incomplete fence fails closed")
    check(sm.card_transition("card_block", c.CardState.CLAIMED, card_context(**submit_patch, release_claim=True, quiescence=None)).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "releasing block absent quiescence")
    check(sm.card_transition("card_reclaim_finish", c.CardState.BLOCKED, card_context(**submit_patch, open_transfer=True, quiescence=True)).reason_code is c.ErrorCode.STALE_EPOCH, "reclaim finish rejects ACTIVE old claim")
    check(sm.card_transition("card_reclaim_finish", c.CardState.BLOCKED, card_context(claim_state=c.ClaimState.QUIESCING, expected_claim_epoch=1, actual_claim_epoch=1, open_transfer=True, quiescence=True)).allowed, "reclaim finish accepts QUIESCING old claim")
    check(sm.card_transition("card_block", c.CardState.CLAIMED, card_context(**submit_patch, release_claim=True, quiescence=True)).allowed, "releasing block with quiescence")
    check(sm.card_transition("card_block", c.CardState.CLAIMED, card_context(**submit_patch, release_claim=False, quiescence=None)).allowed, "retaining block needs no quiescence")
    check(sm.card_transition("card_drop", c.CardState.READY, card_context(claim_state=c.ClaimState.ACTIVE)).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "drop retained claim proof")
    check(sm.card_transition("card_move", c.CardState.READY, card_context(claim_state=c.ClaimState.QUIESCING, quiescence=True, residual_debt=True)).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "move retained claim debt")
    check(sm.card_transition("card_resume", c.CardState.DEFERRED, card_context(resume_condition_met=False)).reason_code is c.ErrorCode.INVALID_STATE, "resume condition")
    check(sm.card_transition("card_ready", c.CardState.PROPOSED, card_context(active_epic=False)).reason_code is c.ErrorCode.EPIC_NOT_ACTIVE, "inactive Epic")
    check(raises(ValueError, lambda: sm.card_transition("not_a_command", None, card_context())), "unknown Card command")


def check_claim() -> None:
    common = {"expected_epoch": 1, "actual_epoch": 1, "lease_expires_at": LEASE, "now": NOW}
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.QUIESCING, quiescence=None, **common).allowed, "active quiescing")
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.RELEASED, quiescence=True, **common).allowed, "active released with proof")
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.EXPIRED, **common).allowed, "active expired")
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.REVOKED, **common).allowed, "active revoked")
    check(sm.claim_transition(c.ClaimState.QUIESCING, c.ClaimState.RELEASED, quiescence=True, **common).allowed, "quiescing released")
    check(not sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.RELEASED, quiescence=None, **common).allowed, "release proof required")
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.RELEASED, quiescence=None, **common).reason_code is c.ErrorCode.QUIESCENCE_REQUIRED, "release proof code")
    for current, target in ((c.ClaimState.RELEASED, c.ClaimState.ACTIVE), (c.ClaimState.EXPIRED, c.ClaimState.RELEASED), (c.ClaimState.REVOKED, c.ClaimState.QUIESCING), (c.ClaimState.QUIESCING, c.ClaimState.REVOKED)):
        check(not sm.claim_transition(current, target, quiescence=True, **common).allowed, "illegal claim transition")
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.EXPIRED, expected_epoch=2, actual_epoch=1, lease_expires_at=LEASE, now=NOW).reason_code is c.ErrorCode.STALE_EPOCH, "claim CAS")
    check(sm.claim_transition(c.ClaimState.ACTIVE, c.ClaimState.QUIESCING, **dict(common, lease_expires_at=NOW)).reason_code is c.ErrorCode.STALE_EPOCH, "expired active cannot quiesce")
    check(sm.claim_owner_operation_allowed(c.ClaimState.ACTIVE, lease_expires_at=LEASE, now=NOW).allowed, "owner active")
    for state in (c.ClaimState.QUIESCING, c.ClaimState.EXPIRED, c.ClaimState.REVOKED, c.ClaimState.RELEASED):
        check(sm.claim_owner_operation_allowed(state, lease_expires_at=LEASE, now=NOW).reason_code is c.ErrorCode.STALE_EPOCH, "owner fenced " + state.value)
    check(sm.claim_owner_operation_allowed(c.ClaimState.ACTIVE, lease_expires_at=NOW, now=NOW).reason_code is c.ErrorCode.STALE_EPOCH, "expiry inclusive")
    check(sm.claim_owner_operation_allowed(c.ClaimState.ACTIVE, lease_expires_at=LEASE, now=NOW, owner_matches=False).reason_code is c.ErrorCode.PERMISSION_DENIED, "owner mismatch")


def check_gate() -> None:
    check(sm.gate_transition(c.GateStatus.PENDING, c.GateStatus.PASSED, input_digest="a" * 64, current_input_digest="a" * 64).allowed, "gate passed")
    check(sm.gate_transition(c.GateStatus.PENDING, c.GateStatus.FAILED, input_digest="a" * 64, current_input_digest="a" * 64).allowed, "gate failed")
    check(sm.gate_transition(c.GateStatus.PENDING, c.GateStatus.WAIVED, input_digest="a" * 64, current_input_digest="a" * 64, waiver_authorized=True).allowed, "gate waived")
    check(sm.gate_transition(c.GateStatus.PENDING, c.GateStatus.WAIVED, input_digest="a" * 64, current_input_digest="a" * 64, waiver_authorized=None).reason_code is c.ErrorCode.WAIVER_INVALID, "waiver authority")
    for current in (c.GateStatus.PASSED, c.GateStatus.FAILED, c.GateStatus.WAIVED):
        check(sm.gate_transition(current, c.GateStatus.STALE, input_digest="a" * 64, current_input_digest="b" * 64).allowed, "gate stale")
        check(sm.gate_transition(current, c.GateStatus.PASSED, input_digest="a" * 64, current_input_digest="b" * 64).reason_code is c.ErrorCode.EVIDENCE_STALE, "stale gate cannot pass")
    check(not sm.gate_transition(c.GateStatus.PASSED, c.GateStatus.FAILED, input_digest="a" * 64, current_input_digest="a" * 64).allowed, "passed immutable")
    check(sm.gate_result_satisfied(c.GateStatus.PASSED, input_digest="a" * 64, current_input_digest="a" * 64).allowed, "passed satisfies")
    check(sm.gate_result_satisfied(c.GateStatus.WAIVED, input_digest="a" * 64, current_input_digest="a" * 64, waiver_authorized=True).allowed, "authorized waiver satisfies")
    check(sm.gate_result_satisfied(c.GateStatus.WAIVED, input_digest="a" * 64, current_input_digest="a" * 64, waiver_authorized=False).reason_code is c.ErrorCode.GATE_UNSATISFIED, "unauthorized waiver")
    check(sm.gate_result_satisfied(c.GateStatus.PASSED, input_digest="a" * 64, current_input_digest="b" * 64).reason_code is c.ErrorCode.EVIDENCE_STALE, "stale result unsatisfied")


def check_dispatch() -> None:
    fence = {"expected_owner_fence": 1, "actual_owner_fence": 1}
    check(sm.dispatch_transition(c.IntentState.CREATED, c.IntentState.SUBMITTING, **fence).allowed, "created submitting")
    check(sm.dispatch_transition(c.IntentState.CREATED, c.IntentState.CANCELLED, known_not_sent=True, **fence).allowed, "created local cancel")
    check(sm.dispatch_transition(c.IntentState.CREATED, c.IntentState.CANCELLED, known_not_sent=False, **fence).reason_code is c.ErrorCode.DISPATCH_UNKNOWN, "created cancel requires no-send")
    check(sm.dispatch_transition(c.IntentState.SUBMITTING, c.IntentState.SUBMITTED, authoritative_observation=True, **fence).allowed, "submitting submitted")
    check(sm.dispatch_transition(c.IntentState.SUBMITTING, c.IntentState.OBSERVED, authoritative_observation=True, known_execution=True, **fence).allowed, "terminal start observed")
    check(sm.dispatch_transition(c.IntentState.SUBMITTED, c.IntentState.OBSERVED, authoritative_observation=True, known_execution=True, **fence).allowed, "submitted observed")
    check(sm.dispatch_transition(c.IntentState.SUBMITTED, c.IntentState.UNKNOWN, unknown_kind=c.UnknownKind.EXECUTION, **fence).allowed, "submitted unknown")
    check(sm.dispatch_transition(c.IntentState.UNKNOWN, c.IntentState.OBSERVED, authoritative_observation=True, known_execution=True, **fence).allowed, "unknown reconcile observed")
    check(sm.dispatch_transition(c.IntentState.UNKNOWN, c.IntentState.UNKNOWN, unknown_kind=c.UnknownKind.EXECUTION, **fence).allowed, "unknown preserved")
    check(sm.dispatch_transition(c.IntentState.UNKNOWN, c.IntentState.CANCELLED, debt_clear=True, **fence).allowed, "unknown clear cancel")
    check(sm.dispatch_transition(c.IntentState.UNKNOWN, c.IntentState.CANCELLED, debt_clear=False, **fence).reason_code is c.ErrorCode.DISPATCH_UNKNOWN, "unknown debt blocks cancel")
    check(sm.dispatch_transition(c.IntentState.OBSERVED, c.IntentState.CLOSED, settlement_complete=True, **fence).allowed, "observed closed")
    check(sm.dispatch_transition(c.IntentState.OBSERVED, c.IntentState.CLOSED, settlement_complete=False, **fence).reason_code is c.ErrorCode.INVALID_STATE, "settlement required")
    check(sm.dispatch_transition(c.IntentState.CREATED, c.IntentState.SUBMITTING, expected_owner_fence=2, actual_owner_fence=1).reason_code is c.ErrorCode.STALE_OWNER_FENCE, "dispatch CAS")
    check(sm.dispatch_transition(c.IntentState.SUBMITTED, c.IntentState.OBSERVED, authoritative_observation=False, known_execution=True, **fence).reason_code is c.ErrorCode.DISPATCH_UNKNOWN, "unverified observation")
    check(sm.dispatch_transition(c.IntentState.SUBMITTING, c.IntentState.UNKNOWN, unknown_kind=None, **fence).reason_code is c.ErrorCode.DISPATCH_UNKNOWN, "unknown kind required")
    check(sm.dispatch_transition(c.IntentState.CLOSED, c.IntentState.CLOSED, **fence).allowed, "closed preserved")
    check(not sm.dispatch_transition(c.IntentState.CLOSED, c.IntentState.OBSERVED, authoritative_observation=True, known_execution=True, **fence).allowed, "closed immutable")
    check(not sm.dispatch_transition(c.IntentState.CANCELLED, c.IntentState.SUBMITTING, **fence).allowed, "cancelled immutable")


def check_quota() -> None:
    check(sm.quota_transition(c.QuotaState.HELD, c.QuotaState.SPENT, known_execution=True).allowed, "known execution spend")
    check(sm.quota_transition(c.QuotaState.HELD, c.QuotaState.RELEASED, known_not_sent=True).allowed, "known no-send release")
    check(sm.quota_transition(c.QuotaState.HELD, c.QuotaState.EXPIRED, explicit_operations_release=True).allowed, "explicit ops expiry")
    check(sm.quota_transition(c.QuotaState.HELD, c.QuotaState.SPENT, known_execution=False).reason_code is c.ErrorCode.SETTLEMENT_CONFLICT, "spend evidence")
    check(sm.quota_transition(c.QuotaState.HELD, c.QuotaState.RELEASED, known_not_sent=False).reason_code is c.ErrorCode.SETTLEMENT_CONFLICT, "release evidence")
    check(sm.quota_transition(c.QuotaState.HELD, c.QuotaState.EXPIRED, explicit_operations_release=False).reason_code is c.ErrorCode.SETTLEMENT_CONFLICT, "expiry authority")
    for target in (c.QuotaState.SPENT, c.QuotaState.RELEASED, c.QuotaState.EXPIRED):
        check(sm.quota_transition(c.QuotaState.HELD, target, known_execution=True, known_not_sent=True, explicit_operations_release=True, unknown_usage=True).reason_code is c.ErrorCode.DISPATCH_UNKNOWN, "unknown quota held")
    for current in (c.QuotaState.SPENT, c.QuotaState.RELEASED, c.QuotaState.EXPIRED):
        check(not sm.quota_transition(current, c.QuotaState.SPENT, known_execution=True).allowed, "settlement final")


def quiescence_view(**patch) -> sm.QuiescenceView:
    values = {
        "card_id": U1, "actual_card_revision": 1, "expected_card_revision": 1,
        "claim_id": U2, "claim_epoch": 1, "expected_claim_epoch": 1,
        "transfer_id": None, "expected_transfer_id": None,
        "dispatch_ids": (U3,), "expected_dispatch_ids": (U3,),
        "all_intents_terminal": True, "all_attempts_resolved": True,
        "all_reservations_final": True, "proof_authority_available": True,
        "evidence_id": U4, "evidence_authorized": True, "issued_at": NOW,
        "now": NOW, "residual_debt": False,
    }
    values.update(patch)
    return sm.QuiescenceView(**values)


def check_quiescence() -> None:
    # Abstract authority-only clearance check, not an execution/proof fixture.
    check(sm.quiescence_allowed(quiescence_view()).allowed, "shared quiescence predicate")
    for patch, code in (
        ({"proof_authority_available": False}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"evidence_authorized": False}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"evidence_id": None}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"issued_at": None}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"issued_at": "2026-12-09T00:00:01.000000Z"}, c.ErrorCode.EVIDENCE_STALE),
        ({"all_intents_terminal": False}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"all_attempts_resolved": False}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"all_reservations_final": False}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"residual_debt": True}, c.ErrorCode.QUIESCENCE_REQUIRED),
        ({"expected_card_revision": 2}, c.ErrorCode.STALE_REVISION),
        ({"expected_claim_epoch": 2}, c.ErrorCode.STALE_EPOCH),
        ({"expected_transfer_id": U1}, c.ErrorCode.EVIDENCE_STALE),
        ({"expected_dispatch_ids": ()}, c.ErrorCode.EVIDENCE_STALE),
    ):
        decision = sm.quiescence_allowed(quiescence_view(**patch))
        check(not decision.allowed and decision.reason_code is code, "quiescence fail-closed " + code.value)
    check(raises(ValueError, lambda: sm.quiescence_allowed(quiescence_view(card_id="ABCDEFAB-0000-0000-0000-000000000001"))), "quiescence UUID strict")
    for patch in (
        {"transfer_id": "not-a-uuid", "expected_transfer_id": "not-a-uuid"},
        {"expected_transfer_id": "not-a-uuid"},
        {"dispatch_ids": ("not-a-uuid",), "expected_dispatch_ids": ("not-a-uuid",)},
        {"expected_dispatch_ids": ("not-a-uuid",)},
        {"evidence_id": "not-a-uuid"},
        {"evidence_id": "ABCDEFAB-0000-0000-0000-000000000001"},
    ):
        decision = sm.quiescence_allowed(quiescence_view(**patch))
        check(not decision.allowed and decision.reason_code is c.ErrorCode.EVIDENCE_STALE, "quiescence malformed UUID rejected")


def check_pure_surface() -> None:
    import ast
    path = ROOT / "v28/domain/state_machine.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    forbidden_calls = {"open", "connect", "execute", "sleep", "start", "poll", "wait", "cancel"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            check(node.func.id not in forbidden_calls, "pure state machine calls no " + node.func.id)
    check(dataclasses.is_dataclass(sm.TransitionDecision) and sm.TransitionDecision.__dataclass_params__.frozen, "decision frozen")
    check(raises(dataclasses.FrozenInstanceError, lambda: setattr(sm.ALLOW, "allowed", False)), "decision immutable")
    check(raises(ValueError, lambda: sm.check_revision(True, 1)), "CAS bool rejected")
    check(raises(ValueError, lambda: sm.check_owner_fence(0, 1)), "fence positive")


def main() -> int:
    check_card()
    check_claim()
    check_gate()
    check_dispatch()
    check_quota()
    check_quiescence()
    check_pure_surface()
    print(f"[passed] v28 M1 state machine; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
