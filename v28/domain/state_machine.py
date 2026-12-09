"""Pure V28 Card/Claim/Gate/Dispatch/Quota predicates and eligibility.

No database, clock, network, scheduler, or execution object is imported.  All
inputs are caller-supplied immutable values.  Unknown or absent authority is
never treated as clearance.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from v28.contracts import (
    CardState,
    ClaimState,
    DebtState,
    ErrorCode,
    EvidenceKind,
    GateStatus,
    IntentState,
    QuotaState,
    UnknownKind,
    check_int,
    check_positive,
    check_time,
    check_uuid,
)


@dataclass(frozen=True, slots=True)
class TransitionDecision:
    allowed: bool
    reason_code: ErrorCode | None = None
    retryable: bool = False

    def __bool__(self) -> bool:
        return self.allowed


ALLOW = TransitionDecision(True)


def _decision(code: ErrorCode, *, retryable: bool = False) -> TransitionDecision:
    return TransitionDecision(False, code, retryable)


def _state(enum_type, value, field: str):
    return value if isinstance(value, enum_type) else enum_type(value)


def check_revision(expected: int, actual: int) -> TransitionDecision:
    check_positive(expected, "expected_revision")
    check_positive(actual, "actual_revision")
    if expected != actual:
        return _decision(ErrorCode.STALE_REVISION, retryable=True)
    return ALLOW


def check_epoch(expected: int, actual: int) -> TransitionDecision:
    check_positive(expected, "expected_claim_epoch")
    check_positive(actual, "actual_claim_epoch")
    if expected != actual:
        return _decision(ErrorCode.STALE_EPOCH, retryable=True)
    return ALLOW


def check_owner_fence(expected: int, actual: int) -> TransitionDecision:
    check_positive(expected, "expected_dispatch_owner_fence")
    check_positive(actual, "actual_dispatch_owner_fence")
    if expected != actual:
        return _decision(ErrorCode.STALE_OWNER_FENCE, retryable=True)
    return ALLOW


def claim_is_unexpired(lease_expires_at: str, now: str) -> bool:
    """Expiry is inclusive: at the exact deadline the lease is no longer live."""
    return check_time(lease_expires_at, "lease_expires_at") > check_time(now, "now")


def claim_owner_operation_allowed(
    state: ClaimState | str,
    *,
    lease_expires_at: str,
    now: str,
    owner_matches: bool = True,
) -> TransitionDecision:
    state = _state(ClaimState, state, "state")
    if not owner_matches:
        return _decision(ErrorCode.PERMISSION_DENIED)
    if state is not ClaimState.ACTIVE:
        return _decision(ErrorCode.STALE_EPOCH, retryable=True)
    if not claim_is_unexpired(lease_expires_at, now):
        return _decision(ErrorCode.STALE_EPOCH, retryable=True)
    return ALLOW


@dataclass(frozen=True, slots=True)
class CardTransitionContext:
    expected_revision: int
    actual_revision: int
    claim_state: ClaimState | str | None = None
    expected_claim_epoch: int | None = None
    actual_claim_epoch: int | None = None
    lease_expires_at: str | None = None
    now: str = "9999-12-31T23:59:59.999999Z"
    active_epic: bool = True
    evidence_attached: bool = True
    quiescence: bool | None = None
    gates_satisfied: bool = True
    usage_final: bool = True
    residual_debt: bool = False
    open_transfer: bool = False
    resume_condition_met: bool = True
    release_claim: bool = False


# Complete public Card command table from plan §4.2.  Renew is a Claim
# operation, not a Card state transition.
CARD_TRANSITIONS = {
    "card_create": frozenset({None}),
    "card_ready": frozenset({CardState.PROPOSED}),
    "card_claim": frozenset({CardState.READY}),
    "card_submit": frozenset({CardState.CLAIMED, CardState.IN_PROGRESS}),
    "card_accept": frozenset({CardState.REVIEW}),
    "card_reject": frozenset({CardState.REVIEW}),
    "card_block": frozenset({CardState.CLAIMED, CardState.IN_PROGRESS, CardState.REVIEW}),
    "card_defer": frozenset({CardState.READY, CardState.BLOCKED}),
    "card_resume": frozenset({CardState.DEFERRED}),
    "card_release": frozenset({CardState.CLAIMED, CardState.IN_PROGRESS}),
    "card_reclaim_begin": frozenset({CardState.CLAIMED, CardState.IN_PROGRESS}),
    "card_reclaim_finish": frozenset({CardState.BLOCKED}),
    "card_drop": frozenset({CardState.PROPOSED, CardState.READY, CardState.BLOCKED, CardState.DEFERRED}),
    "card_move": frozenset({CardState.PROPOSED, CardState.READY, CardState.BLOCKED, CardState.DEFERRED}),
}

CARD_TARGETS = {
    "card_create": CardState.PROPOSED,
    "card_ready": CardState.READY,
    "card_claim": CardState.CLAIMED,
    "card_submit": CardState.REVIEW,
    "card_accept": CardState.DONE,
    "card_reject": CardState.IN_PROGRESS,
    "card_block": CardState.BLOCKED,
    "card_defer": CardState.DEFERRED,
    "card_resume": CardState.READY,
    "card_release": CardState.READY,
    "card_reclaim_begin": CardState.BLOCKED,
    "card_reclaim_finish": CardState.CLAIMED,
    "card_drop": CardState.DROPPED,
    "card_move": CardState.MOVED,
}


def card_transition(command: str, current: CardState | str | None,
                    context: CardTransitionContext) -> TransitionDecision:
    """Evaluate one Card command without constructing or mutating any state."""
    try:
        expected_states = CARD_TRANSITIONS[command]
    except KeyError as exc:
        raise ValueError("unknown Card command") from exc
    if current is not None:
        current = _state(CardState, current, "current")
    revision = check_revision(context.expected_revision, context.actual_revision)
    if not revision:
        return revision
    if not context.active_epic:
        return _decision(ErrorCode.EPIC_NOT_ACTIVE)
    claim_required = command in {
        "card_submit", "card_accept", "card_reject", "card_block", "card_release",
        "card_reclaim_begin", "card_reclaim_finish",
    }
    if claim_required:
        if context.claim_state is None:
            return _decision(ErrorCode.STALE_EPOCH, retryable=True)
        if command == "card_reclaim_finish" and context.claim_state is not ClaimState.QUIESCING:
            return _decision(ErrorCode.STALE_EPOCH, retryable=True)
        if command != "card_reclaim_finish" and context.claim_state is not ClaimState.ACTIVE:
            return _decision(ErrorCode.STALE_EPOCH, retryable=True)
        if context.expected_claim_epoch is None or context.actual_claim_epoch is None:
            return _decision(ErrorCode.STALE_EPOCH, retryable=True)
        epoch = check_epoch(context.expected_claim_epoch, context.actual_claim_epoch)
        if not epoch:
            return epoch
        if context.claim_state is ClaimState.ACTIVE:
            if context.lease_expires_at is None:
                return _decision(ErrorCode.STALE_EPOCH, retryable=True)
            if not claim_is_unexpired(context.lease_expires_at, context.now):
                return _decision(ErrorCode.STALE_EPOCH, retryable=True)
    if command == "card_claim":
        if context.claim_state is not None:
            return _decision(ErrorCode.CARD_CLAIMED)
    elif command in {"card_ready", "card_resume", "card_defer"}:
        if context.claim_state in {ClaimState.ACTIVE, ClaimState.QUIESCING}:
            return _decision(ErrorCode.INVALID_STATE)
    elif context.claim_state not in {None, ClaimState.ACTIVE, ClaimState.QUIESCING}:
        return _decision(ErrorCode.STALE_EPOCH, retryable=True)
    if context.open_transfer and command not in {"card_reclaim_finish"}:
        return _decision(ErrorCode.INVALID_STATE)
    if current not in expected_states:
        return _decision(ErrorCode.INVALID_STATE)
    if command == "card_submit" and not context.evidence_attached:
        return _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    if command == "card_accept":
        if not context.gates_satisfied:
            return _decision(ErrorCode.GATE_UNSATISFIED)
        if not context.usage_final:
            return _decision(ErrorCode.INVALID_STATE)
        if context.residual_debt:
            return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    if command == "card_resume" and not context.resume_condition_met:
        return _decision(ErrorCode.INVALID_STATE)
    # Every path that releases a retained Claim shares exactly this gate.
    releases_claim = (
        command in {"card_accept", "card_release", "card_reclaim_finish"}
        or (command == "card_block" and context.release_claim)
    )
    if releases_claim and context.quiescence is not True:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    if command in {"card_drop", "card_move"} and context.claim_state in {ClaimState.ACTIVE, ClaimState.QUIESCING}:
        if context.quiescence is not True or context.residual_debt:
            return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    return ALLOW


def card_transition_target(command: str) -> CardState:
    try:
        return CARD_TARGETS[command]
    except KeyError as exc:
        raise ValueError("unknown Card command") from exc


CLAIM_TRANSITIONS = {
    ClaimState.ACTIVE: frozenset({ClaimState.QUIESCING, ClaimState.RELEASED, ClaimState.EXPIRED, ClaimState.REVOKED}),
    ClaimState.QUIESCING: frozenset({ClaimState.RELEASED}),
    ClaimState.RELEASED: frozenset(),
    ClaimState.EXPIRED: frozenset(),
    ClaimState.REVOKED: frozenset(),
}


def claim_transition(current: ClaimState | str, target: ClaimState | str, *,
                     expected_epoch: int, actual_epoch: int,
                     lease_expires_at: str, now: str,
                     quiescence: bool | None = None) -> TransitionDecision:
    current = _state(ClaimState, current, "current")
    target = _state(ClaimState, target, "target")
    epoch = check_epoch(expected_epoch, actual_epoch)
    if not epoch:
        return epoch
    if target not in CLAIM_TRANSITIONS[current]:
        return _decision(ErrorCode.INVALID_STATE)
    if current is ClaimState.ACTIVE and target in {ClaimState.QUIESCING, ClaimState.RELEASED}:
        if not claim_is_unexpired(lease_expires_at, now):
            return _decision(ErrorCode.STALE_EPOCH, retryable=True)
    if target is ClaimState.RELEASED and quiescence is not True:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    return ALLOW


GATE_TRANSITIONS = {
    GateStatus.PENDING: frozenset({GateStatus.PASSED, GateStatus.FAILED, GateStatus.WAIVED}),
    GateStatus.PASSED: frozenset({GateStatus.STALE}),
    GateStatus.FAILED: frozenset({GateStatus.STALE}),
    GateStatus.WAIVED: frozenset({GateStatus.STALE}),
    GateStatus.STALE: frozenset(),
}


def gate_transition(current: GateStatus | str, target: GateStatus | str, *,
                    input_digest: str, current_input_digest: str,
                    waiver_authorized: bool | None = None) -> TransitionDecision:
    current = _state(GateStatus, current, "current")
    target = _state(GateStatus, target, "target")
    if input_digest != current_input_digest:
        return ALLOW if target is GateStatus.STALE else _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    if target not in GATE_TRANSITIONS[current]:
        return _decision(ErrorCode.INVALID_STATE)
    if target is GateStatus.WAIVED and waiver_authorized is not True:
        return _decision(ErrorCode.WAIVER_INVALID)
    return ALLOW


def gate_result_satisfied(result: GateStatus | str, *, input_digest: str,
                          current_input_digest: str,
                          waiver_authorized: bool | None = None) -> TransitionDecision:
    result = _state(GateStatus, result, "result")
    if input_digest != current_input_digest:
        return _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    if result is GateStatus.PASSED:
        return ALLOW
    if result is GateStatus.WAIVED and waiver_authorized is True:
        return ALLOW
    return _decision(ErrorCode.GATE_UNSATISFIED)


DISPATCH_TRANSITIONS = {
    IntentState.CREATED: frozenset({IntentState.SUBMITTING, IntentState.CANCELLED}),
    IntentState.SUBMITTING: frozenset({IntentState.SUBMITTED, IntentState.UNKNOWN, IntentState.CANCELLED, IntentState.OBSERVED}),
    IntentState.SUBMITTED: frozenset({IntentState.OBSERVED, IntentState.UNKNOWN}),
    IntentState.OBSERVED: frozenset({IntentState.CLOSED}),
    IntentState.UNKNOWN: frozenset({IntentState.OBSERVED, IntentState.CANCELLED, IntentState.UNKNOWN}),
    IntentState.CLOSED: frozenset(),
    IntentState.CANCELLED: frozenset(),
}


def dispatch_transition(current: IntentState | str, target: IntentState | str, *,
                        expected_owner_fence: int, actual_owner_fence: int,
                        authoritative_observation: bool = False,
                        known_execution: bool = False,
                        known_not_sent: bool = False,
                        settlement_complete: bool = False,
                        debt_clear: bool = False,
                        unknown_kind: UnknownKind | str | None = None) -> TransitionDecision:
    current = _state(IntentState, current, "current")
    target = _state(IntentState, target, "target")
    fence = check_owner_fence(expected_owner_fence, actual_owner_fence)
    if not fence:
        return fence
    # Closed is immutable; cancelled can only be finalized by settlement.
    if current in {IntentState.CLOSED, IntentState.CANCELLED}:
        return ALLOW if target is current else _decision(ErrorCode.INVALID_STATE)
    if target not in DISPATCH_TRANSITIONS[current]:
        return _decision(ErrorCode.INVALID_STATE)
    if target in {IntentState.SUBMITTED, IntentState.OBSERVED} and not authoritative_observation:
        return _decision(ErrorCode.DISPATCH_UNKNOWN, retryable=True)
    if target is IntentState.OBSERVED and not (known_execution or known_not_sent):
        return _decision(ErrorCode.DISPATCH_UNKNOWN, retryable=True)
    if target is IntentState.CLOSED and not settlement_complete:
        return _decision(ErrorCode.INVALID_STATE)
    if target is IntentState.CANCELLED:
        if current is IntentState.CREATED:
            if not known_not_sent:
                return _decision(ErrorCode.DISPATCH_UNKNOWN, retryable=True)
        elif current is IntentState.SUBMITTING and known_not_sent:
            # Definitive post-permit start no-send is the sole submitting exit
            # that does not require an execution/debt-clearance observation.
            pass
        elif not debt_clear:
            return _decision(ErrorCode.DISPATCH_UNKNOWN, retryable=True)
    if target is IntentState.UNKNOWN and unknown_kind is None:
        return _decision(ErrorCode.DISPATCH_UNKNOWN, retryable=True)
    return ALLOW


QUOTA_TRANSITIONS = {
    QuotaState.HELD: frozenset({QuotaState.SPENT, QuotaState.RELEASED, QuotaState.EXPIRED}),
    QuotaState.SPENT: frozenset(),
    QuotaState.RELEASED: frozenset(),
    QuotaState.EXPIRED: frozenset(),
}


def quota_transition(current: QuotaState | str, target: QuotaState | str, *,
                     known_execution: bool = False,
                     known_not_sent: bool = False,
                     explicit_operations_release: bool = False,
                     unknown_usage: bool = False) -> TransitionDecision:
    current = _state(QuotaState, current, "current")
    target = _state(QuotaState, target, "target")
    if target not in QUOTA_TRANSITIONS[current]:
        return _decision(ErrorCode.SETTLEMENT_CONFLICT)
    if unknown_usage:
        return _decision(ErrorCode.DISPATCH_UNKNOWN, retryable=True)
    if target is QuotaState.SPENT and not known_execution:
        return _decision(ErrorCode.SETTLEMENT_CONFLICT)
    if target is QuotaState.RELEASED and not known_not_sent:
        return _decision(ErrorCode.SETTLEMENT_CONFLICT)
    if target is QuotaState.EXPIRED and not explicit_operations_release:
        return _decision(ErrorCode.SETTLEMENT_CONFLICT)
    return ALLOW


@dataclass(frozen=True, slots=True)
class QuiescenceView:
    card_id: str
    actual_card_revision: int
    expected_card_revision: int
    claim_id: str
    claim_epoch: int
    expected_claim_epoch: int
    transfer_id: str | None
    expected_transfer_id: str | None
    dispatch_ids: tuple[str, ...]
    expected_dispatch_ids: tuple[str, ...]
    all_intents_terminal: bool
    all_attempts_resolved: bool
    all_reservations_final: bool
    proof_authority_available: bool
    evidence_id: str | None
    evidence_authorized: bool
    issued_at: str | None
    now: str
    residual_debt: bool = False


def quiescence_allowed(view: QuiescenceView) -> TransitionDecision:
    """Shared release predicate.  Missing proof authority always fails closed."""
    check_uuid(view.card_id, "card_id")
    check_uuid(view.claim_id, "claim_id")
    check_positive(view.claim_epoch, "claim_epoch")
    check_positive(view.expected_claim_epoch, "expected_claim_epoch")
    check_time(view.now, "now")
    try:
        for value in (view.transfer_id, view.expected_transfer_id, view.evidence_id):
            if value is not None:
                check_uuid(value, "quiescence UUID")
        for value in (*view.dispatch_ids, *view.expected_dispatch_ids):
            check_uuid(value, "quiescence dispatch UUID")
    except (TypeError, ValueError):
        return _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    revision = check_revision(view.expected_card_revision, view.actual_card_revision)
    if not revision:
        return revision
    epoch = check_epoch(view.expected_claim_epoch, view.claim_epoch)
    if not epoch:
        return epoch
    if view.transfer_id != view.expected_transfer_id:
        return _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    if tuple(view.dispatch_ids) != tuple(view.expected_dispatch_ids):
        return _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    if view.proof_authority_available is not True:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    if not view.evidence_id or view.evidence_authorized is not True:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    if view.issued_at is None:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    issued_at = check_time(view.issued_at, "issued_at")
    if issued_at > view.now:
        return _decision(ErrorCode.EVIDENCE_STALE, retryable=True)
    if not view.all_intents_terminal or not view.all_attempts_resolved or not view.all_reservations_final:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    if view.residual_debt:
        return _decision(ErrorCode.QUIESCENCE_REQUIRED)
    return ALLOW


@dataclass(frozen=True, slots=True)
class EligibilityInput:
    card_id: str
    expected_card_revision: int
    actual_card_revision: int
    epic_state: str
    expected_epic_revision: int
    actual_epic_revision: int
    card_state: CardState | str
    claim_state: ClaimState | str | None
    claim_epoch: int | None
    expected_claim_epoch: int | None
    lease_expires_at: str | None
    now: str
    spec_approved: bool
    gate_eligible: bool
    paths_clear: bool
    workspace_verified: bool
    required_capabilities: tuple[str, ...]
    available_capabilities: tuple[str, ...]
    healthy: bool
    active_intent: bool
    quota_limit_units: int
    quota_used_units: int
    required_evidence_kinds: tuple[EvidenceKind, ...] = ()


@dataclass(frozen=True, slots=True)
class EligibilityDecision:
    eligible: bool
    reason_code: ErrorCode | None
    selected_card: str | None
    required_capabilities: tuple[str, ...]
    reservation_amount: int
    expected_evidence: tuple[EvidenceKind, ...]
    next_action: str

    def to_mapping(self) -> dict:
        return {
            "eligible": self.eligible,
            "reason_code": None if self.reason_code is None else self.reason_code.value,
            "selected_card": self.selected_card,
            "required_capabilities": list(self.required_capabilities),
            "reservation_amount": self.reservation_amount,
            "expected_evidence": [item.value for item in self.expected_evidence],
            "next_action": self.next_action,
        }


def _eligibility(value: EligibilityInput, allowed: bool, code: ErrorCode | None = None) -> EligibilityDecision:
    return EligibilityDecision(
        allowed, code, value.card_id if allowed else None,
        value.required_capabilities, 1 if allowed else 0,
        value.required_evidence_kinds, "create" if allowed else "none",
    )


def evaluate_dispatch(value: EligibilityInput) -> EligibilityDecision:
    """Plan §4.6 ordered, pure, no-write eligibility decision."""
    if not isinstance(value, EligibilityInput):
        raise TypeError("EligibilityInput expected")
    check_uuid(value.card_id, "card_id")
    check_positive(value.expected_card_revision, "expected_card_revision")
    check_positive(value.actual_card_revision, "actual_card_revision")
    check_time(value.now, "now")
    if value.epic_state == "paused":
        return _eligibility(value, False, ErrorCode.EPIC_PAUSED)
    if value.epic_state != "active":
        return _eligibility(value, False, ErrorCode.EPIC_NOT_ACTIVE)
    if value.expected_epic_revision != value.actual_epic_revision:
        return _eligibility(value, False, ErrorCode.STALE_REVISION)
    if value.expected_card_revision != value.actual_card_revision:
        return _eligibility(value, False, ErrorCode.STALE_REVISION)
    if value.card_state not in {CardState.CLAIMED, CardState.IN_PROGRESS}:
        return _eligibility(value, False, ErrorCode.CARD_NOT_READY)
    claim = claim_owner_operation_allowed(
        value.claim_state or ClaimState.RELEASED,
        lease_expires_at=value.lease_expires_at or "1970-01-01T00:00:00.000000Z",
        now=value.now,
    )
    if not claim:
        return _eligibility(value, False, claim.reason_code)
    if value.claim_epoch is None or value.expected_claim_epoch is None:
        return _eligibility(value, False, ErrorCode.STALE_EPOCH)
    if value.claim_epoch != value.expected_claim_epoch:
        return _eligibility(value, False, ErrorCode.STALE_EPOCH)
    if not value.spec_approved:
        return _eligibility(value, False, ErrorCode.INVALID_STATE)
    if not value.gate_eligible:
        return _eligibility(value, False, ErrorCode.GATE_UNSATISFIED)
    if not value.paths_clear:
        return _eligibility(value, False, ErrorCode.PATH_CONFLICT)
    if not value.workspace_verified:
        return _eligibility(value, False, ErrorCode.INVALID_STATE)
    if not set(value.required_capabilities).issubset(set(value.available_capabilities)):
        return _eligibility(value, False, ErrorCode.INVALID_STATE)
    if not value.healthy:
        return _eligibility(value, False, ErrorCode.INVALID_STATE)
    if value.active_intent:
        return _eligibility(value, False, ErrorCode.DISPATCH_ACTIVE)
    check_int(value.quota_limit_units, "quota_limit_units")
    check_int(value.quota_used_units, "quota_used_units")
    if value.quota_used_units + 1 > value.quota_limit_units:
        return _eligibility(value, False, ErrorCode.QUOTA_EXCEEDED)
    return _eligibility(value, True)


# Explicit compatibility aliases for callers that use predicate-style names.
card_transition_allowed = card_transition
claim_transition_allowed = claim_transition
gate_transition_allowed = gate_transition
dispatch_transition_allowed = dispatch_transition
quota_transition_allowed = quota_transition
evaluate_dispatch_eligibility = evaluate_dispatch
