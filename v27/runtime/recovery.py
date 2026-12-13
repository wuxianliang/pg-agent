"""Lazy cold-recovery sanitizing for the transient V27 runtime.

The sanitizer interprets typed recovery evidence; it does not scan sessions,
fabricate active work, replay side effects, or become a recovery ledger.  V24
remains the authority for bindings, effects, journal contents, and settlement.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v27.providers.base import DispatchAdmission, STATUS_VALUES
from v27.session.models import freeze_json

DEBT_STATES = frozenset({"clear", "debt", "unknown"})
TAIL_STATES = frozenset({"clean", "partial", "corrupt"})
CRASH_WINDOWS = frozenset({"prepared", "started", "finished", "settled"})
RECOVERY_ACTIONS = frozenset({
    "none", "resume_original", "settle_saved", "reconcile_original",
    "replay_settlement", "retain_debt", "fail_closed", "config_unknown",
})
RECOVERY_DISPOSITIONS = frozenset({"ready", "debt", "unknown", "config_unknown", "fail_closed"})


class RecoveryEvidenceError(ValueError):
    pass


def _bool_or_none(value: Any, field: str) -> bool | None:
    if value is None or type(value) is bool:
        return value
    raise RecoveryEvidenceError(field)


@dataclass(frozen=True)
class DebtAssessment:
    pending_work: bool | None
    recovery_has_more: bool | None
    state: str
    retain_debt: bool

    def __post_init__(self) -> None:
        if self.state not in DEBT_STATES or type(self.retain_debt) is not bool:
            raise RecoveryEvidenceError("debt assessment")
        _bool_or_none(self.pending_work, "pending_work")
        _bool_or_none(self.recovery_has_more, "recovery_has_more")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "pending_work": self.pending_work,
            "recovery_has_more": self.recovery_has_more,
            "state": self.state,
            "retain_debt": self.retain_debt,
        }


def assess_debt(pending_work: bool | None, recovery_has_more: bool | None) -> DebtAssessment:
    """Assess tri-state debt without ever converting unknown into False."""
    pending = _bool_or_none(pending_work, "pending_work")
    more = _bool_or_none(recovery_has_more, "recovery_has_more")
    if pending is None or more is None:
        return DebtAssessment(pending, more, "unknown", True)
    if pending or more:
        return DebtAssessment(pending, more, "debt", True)
    return DebtAssessment(False, False, "clear", False)


def _ids(values: tuple[str, ...] | list[str], field: str) -> tuple[str, ...]:
    result = tuple(values)
    if any(not isinstance(item, str) or not item for item in result):
        raise RecoveryEvidenceError(field)
    if len(set(result)) != len(result):
        raise RecoveryEvidenceError(field + " duplicate")
    return result


@dataclass(frozen=True)
class JournalEvidence:
    """Minimal committed journal indexes; payloads are deliberately absent."""

    prepared: tuple[str, ...] = ()
    started: tuple[str, ...] = ()
    finished: tuple[str, ...] = ()
    settled: tuple[str, ...] = ()
    tail_state: str = "clean"

    def __post_init__(self) -> None:
        object.__setattr__(self, "prepared", _ids(self.prepared, "prepared"))
        object.__setattr__(self, "started", _ids(self.started, "started"))
        object.__setattr__(self, "finished", _ids(self.finished, "finished"))
        object.__setattr__(self, "settled", _ids(self.settled, "settled"))
        if self.tail_state not in TAIL_STATES:
            raise RecoveryEvidenceError("tail_state")

    @classmethod
    def from_records(cls, records: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
                     *, tail_state: str = "clean") -> "JournalEvidence":
        groups = {"effect_prepared": [], "dispatch_started": [], "dispatch_finished": [], "settlement_committed": []}
        for record in records:
            if not isinstance(record, Mapping):
                raise RecoveryEvidenceError("journal record")
            event_type = record.get("event_type")
            effect_id = record.get("effect_id")
            if event_type in groups:
                if not isinstance(effect_id, str) or not effect_id:
                    raise RecoveryEvidenceError("journal effect identity")
                groups[event_type].append(effect_id)
        return cls(
            tuple(groups["effect_prepared"]), tuple(groups["dispatch_started"]),
            tuple(groups["dispatch_finished"]), tuple(groups["settlement_committed"]),
            tail_state,
        )


@dataclass(frozen=True)
class EffectRecovery:
    effect_id: str
    window: str
    action: str
    reason: str
    original_identity_required: bool = True
    new_effect_allowed: bool = False
    automatic_resend_allowed: bool = False

    def __post_init__(self) -> None:
        if self.window not in CRASH_WINDOWS or self.action not in RECOVERY_ACTIONS:
            raise RecoveryEvidenceError("effect recovery")
        if not self.effect_id or not self.original_identity_required:
            raise RecoveryEvidenceError("effect identity")
        if self.new_effect_allowed or self.automatic_resend_allowed:
            raise RecoveryEvidenceError("side effect replay forbidden")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "effect_id": self.effect_id,
            "window": self.window,
            "action": self.action,
            "reason": self.reason,
            "original_identity_required": self.original_identity_required,
            "new_effect_allowed": self.new_effect_allowed,
            "automatic_resend_allowed": self.automatic_resend_allowed,
        }


@dataclass(frozen=True)
class JournalRecoveryAssessment:
    effects: tuple[EffectRecovery, ...]
    partial_tail: bool
    corrupt: bool
    fail_closed: bool
    inconsistent: bool = False

    def to_mapping(self) -> dict[str, Any]:
        return {
            "effects": tuple(item.to_mapping() for item in self.effects),
            "partial_tail": self.partial_tail,
            "corrupt": self.corrupt,
            "fail_closed": self.fail_closed,
            "inconsistent": self.inconsistent,
        }


def classify_journal(evidence: JournalEvidence) -> JournalRecoveryAssessment:
    """Classify committed crash windows; unsafe/inconsistent input fails closed."""
    if evidence.tail_state == "corrupt":
        return JournalRecoveryAssessment((), False, True, True, False)
    if evidence.tail_state == "partial":
        return JournalRecoveryAssessment((), True, False, True, False)

    prepared = set(evidence.prepared)
    started = set(evidence.started)
    finished = set(evidence.finished)
    settled = set(evidence.settled)
    inconsistent = not (started <= prepared and finished <= started and settled <= finished)
    if inconsistent:
        return JournalRecoveryAssessment((), evidence.tail_state == "partial", False, True, True)

    ordered: list[str] = []
    seen = set()
    for group in (evidence.prepared, evidence.started, evidence.finished, evidence.settled):
        for effect_id in group:
            if effect_id not in seen:
                seen.add(effect_id)
                ordered.append(effect_id)

    effects = []
    for effect_id in ordered:
        if effect_id in settled:
            window, action, reason = "settled", "replay_settlement", "ack_loss_exact_replay"
        elif effect_id in finished:
            window, action, reason = "finished", "settle_saved", "saved_outcome_no_resend"
        elif effect_id in started:
            window, action, reason = "started", "reconcile_original", "send_uncertain_no_resend"
        else:
            window, action, reason = "prepared", "resume_original", "no_external_io_evidence"
        effects.append(EffectRecovery(effect_id, window, action, reason))
    return JournalRecoveryAssessment(tuple(effects), evidence.tail_state == "partial", False, False, False)


@dataclass(frozen=True)
class SanitizedRecoveryPlan:
    scope_id: str
    candidates: tuple[Mapping[str, Any], ...]
    has_more: bool | None
    unknown: bool
    recovery_debt: bool

    def __post_init__(self) -> None:
        if not isinstance(self.scope_id, str) or not self.scope_id:
            raise RecoveryEvidenceError("scope_id")
        object.__setattr__(self, "candidates", tuple(freeze_json(item) for item in self.candidates))
        _bool_or_none(self.has_more, "has_more")
        if type(self.unknown) is not bool or type(self.recovery_debt) is not bool:
            raise RecoveryEvidenceError("plan flags")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "scope_id": self.scope_id,
            "candidates": tuple(dict(item) for item in self.candidates),
            "has_more": self.has_more,
            "unknown": self.unknown,
            "recovery_debt": self.recovery_debt,
        }


@dataclass(frozen=True)
class RecoveryAssessment:
    scope_id: str
    disposition: str
    plan: SanitizedRecoveryPlan
    debt: DebtAssessment
    journal: JournalRecoveryAssessment
    reattach_required: bool
    active_fabricated: bool
    scan_performed: bool
    reasons: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.disposition not in RECOVERY_DISPOSITIONS:
            raise RecoveryEvidenceError("recovery disposition")
        if self.active_fabricated or self.scan_performed:
            raise RecoveryEvidenceError("lazy recovery invariant")


def uncertain_status_action(status: str) -> str:
    """Map provider status evidence to original-identity recovery action."""
    if status not in STATUS_VALUES:
        raise RecoveryEvidenceError("status")
    if status in {"found", "known_not_sent"}:
        return "reconcile_original"
    return "retain_debt"


def validate_recovery_admission(
    admission: DispatchAdmission, *, previous_admission: DispatchAdmission | None = None,
) -> bool:
    """Validate a fresh advisory-only admission after cold reattach.

    Recovery never reconstructs context, handles, owners, or provider budget
    authority from journal bytes. A budget-bearing fresh admission must be
    accompanied by the previous composition admission and may only narrow or
    preserve every cap; resetting or widening a budget is rejected.
    """
    if not isinstance(admission, DispatchAdmission):
        raise RecoveryEvidenceError("recovery admission")
    if admission.budget_enforcement not in {"advisory", "none"}:
        raise RecoveryEvidenceError("recovery admission budget")
    if admission.budget_view is None:
        if admission.budget_enforcement != "none" or admission.budget_source != "composition_none":
            raise RecoveryEvidenceError("recovery admission budget")
    elif admission.budget_enforcement != "advisory":
        raise RecoveryEvidenceError("recovery admission budget")

    if previous_admission is not None:
        if not isinstance(previous_admission, DispatchAdmission):
            raise RecoveryEvidenceError("recovery admission budget lineage")
        if previous_admission.budget_enforcement not in {"advisory", "none"}:
            raise RecoveryEvidenceError("recovery admission budget")
        if previous_admission.budget_view is None:
            if (previous_admission.budget_enforcement != "none"
                    or previous_admission.budget_source != "composition_none"):
                raise RecoveryEvidenceError("recovery admission budget")
        elif previous_admission.budget_enforcement != "advisory":
            raise RecoveryEvidenceError("recovery admission budget")

    if admission.budget_view is None:
        if previous_admission is not None and previous_admission.budget_view is not None:
            raise RecoveryEvidenceError("recovery admission budget widening")
        return True

    if previous_admission is None:
        raise RecoveryEvidenceError("recovery admission budget lineage")
    previous = previous_admission.budget_view
    if previous is None:
        return True
    for field in ("wall_ms", "token_budget", "input_bytes", "output_bytes", "status_query_budget", "cleanup_ms"):
        old_value = getattr(previous, field)
        new_value = getattr(admission.budget_view, field)
        if new_value is None:
            if old_value is not None:
                raise RecoveryEvidenceError("recovery admission budget widening")
            continue
        if old_value is not None and new_value > old_value:
            raise RecoveryEvidenceError("recovery admission budget widening")
    return True


class RecoverySanitizer:
    """Pure sanitizer for one explicitly reattached binding/scope."""

    @staticmethod
    def assess_step(step) -> DebtAssessment:
        return assess_debt(
            getattr(step, "pending_work", None),
            getattr(step, "recovery_has_more", None),
        )

    @staticmethod
    def sanitize_plan(plan) -> SanitizedRecoveryPlan:
        scope_id = str(getattr(plan, "scope_id", ""))
        candidates = []
        for row in tuple(getattr(plan, "candidates", ()) or ()):
            if not isinstance(row, Mapping):
                raise RecoveryEvidenceError("recovery candidate")
            candidate = {}
            for key in ("effect_id", "kind", "replay_policy"):
                value = row.get(key)
                if value is not None:
                    candidate[key] = str(value)
            for key in ("attempt_no", "fence"):
                value = row.get(key)
                if type(value) is int:
                    candidate[key] = value
            if not candidate.get("effect_id"):
                raise RecoveryEvidenceError("recovery candidate identity")
            candidates.append(candidate)
        has_more = getattr(plan, "has_more", None)
        unknown = bool(getattr(plan, "unknown", False)) or has_more is None
        return SanitizedRecoveryPlan(
            scope_id=scope_id,
            candidates=tuple(candidates),
            has_more=has_more,
            unknown=unknown,
            recovery_debt=unknown or bool(candidates) or has_more is True,
        )

    def assess(self, scope_id: str, plan, *, step=None,
               journal_evidence: JournalEvidence | None = None,
               catalog_present: bool = True) -> RecoveryAssessment:
        plan_view = self.sanitize_plan(plan)
        debt = assess_debt(None, None) if step is None else self.assess_step(step)
        journal = classify_journal(journal_evidence or JournalEvidence())
        reasons: list[str] = []
        if journal.fail_closed:
            disposition = "fail_closed"
            reasons.append("journal_fail_closed")
        elif plan_view.unknown or debt.state == "unknown":
            disposition = "unknown"
            reasons.append("unknown_retains_debt")
        elif not catalog_present and (plan_view.candidates or journal.effects):
            disposition = "config_unknown"
            reasons.append("config_unknown")
        elif plan_view.recovery_debt or debt.state == "debt" or journal.effects:
            disposition = "debt"
            reasons.append("recovery_debt")
        else:
            disposition = "ready"
            reasons.append("no_recovery_debt")
        if not catalog_present:
            reasons.append("catalog_missing")
        return RecoveryAssessment(
            scope_id=str(scope_id),
            disposition=disposition,
            plan=plan_view,
            debt=debt,
            journal=journal,
            reattach_required=bool(plan_view.recovery_debt or debt.retain_debt or journal.effects),
            active_fabricated=False,
            scan_performed=False,
            reasons=tuple(reasons),
        )


__all__ = [
    "CRASH_WINDOWS",
    "DEBT_STATES",
    "RECOVERY_ACTIONS",
    "RECOVERY_DISPOSITIONS",
    "TAIL_STATES",
    "DebtAssessment",
    "EffectRecovery",
    "JournalEvidence",
    "JournalRecoveryAssessment",
    "RecoveryAssessment",
    "RecoveryEvidenceError",
    "RecoverySanitizer",
    "SanitizedRecoveryPlan",
    "assess_debt",
    "classify_journal",
    "uncertain_status_action",
    "validate_recovery_admission",
]
