"""Bounded compaction scheduling contracts for the transient V27 runtime.

Compaction here is only a coordination decision: this module consumes typed
attempt, DriverPort-observation, and tri-state debt evidence and emits a
bounded schedule intent.  It never calls a provider, never compacts inline,
and never treats unknown journal/debt evidence as an empty tool drain.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Mapping

from v27.runtime.attempt import ACTIVE_STAGES, AttemptSnapshot
from v27.runtime.recovery import DEBT_STATES, DebtAssessment
from v27.runtime.terminal_barrier import TERMINAL_BARRIER_STATES
from v27.session.models import canonical_digest, freeze_json

COMPACTION_ACTIONS = frozenset({
    "deferred_active_tool",
    "deferred_debt",
    "deferred_observation_pending",
    "deferred_not_terminal",
    "deferred_terminal_barrier",
    "deferred_successor_arbitration",
    "scheduled",
    "already_scheduled",
    "exhausted",
})
TERMINAL_RUN_STATUSES = frozenset({"completed", "failed", "cancelled", "blocked_unknown"})
ACTIVE_TOOL_STATUSES = frozenset({"ready", "claimed"})


class CompactionEvidenceError(ValueError):
    pass


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise CompactionEvidenceError(field)
    return value


def _bool(value: Any, field: str) -> bool:
    if type(value) is not bool:
        raise CompactionEvidenceError(field)
    return value


def _bool_or_none(value: Any, field: str) -> bool | None:
    if value is None or type(value) is bool:
        return value
    raise CompactionEvidenceError(field)


def _int(value: Any, field: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise CompactionEvidenceError(field)
    return value


def minimal_effect_projection(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Keep only drain evidence; request/payload/content never enters compaction."""
    if not isinstance(effect, Mapping):
        raise CompactionEvidenceError("effect evidence")
    projected: dict[str, Any] = {}
    for key in ("effect_id", "kind", "status", "run_id"):
        value = effect.get(key)
        if value is not None:
            if not isinstance(value, str) or not value:
                raise CompactionEvidenceError("effect drain identity")
            projected[key] = value
    if "ordinal" in effect:
        if type(effect.get("ordinal")) is not int or effect["ordinal"] < 0:
            raise CompactionEvidenceError("effect drain ordinal")
        projected["ordinal"] = effect["ordinal"]
    if not projected.get("effect_id") or not projected.get("kind") or not projected.get("status"):
        raise CompactionEvidenceError("effect drain identity")
    return projected


@dataclass(frozen=True)
class CompactionEvidence:
    """Minimal evidence needed for one compaction scheduling decision."""

    run_id: str
    binding_generation: int
    run_status: str
    terminal: bool
    terminal_barrier_state: str
    successor_arbitrated: bool
    tracker_snapshot: AttemptSnapshot | None
    effects: tuple[Mapping[str, Any], ...]
    observation_pending: bool | None
    debt: DebtAssessment
    window: Mapping[str, Any]

    def __post_init__(self) -> None:
        _text(self.run_id, "run_id")
        _int(self.binding_generation, "binding_generation", 1)
        _text(self.run_status, "run_status")
        _bool(self.terminal, "terminal")
        if self.terminal != (self.run_status in TERMINAL_RUN_STATUSES):
            raise CompactionEvidenceError("terminal/run_status mismatch")
        _bool(self.successor_arbitrated, "successor_arbitrated")
        if self.terminal_barrier_state not in TERMINAL_BARRIER_STATES:
            raise CompactionEvidenceError("terminal_barrier_state")
        if self.tracker_snapshot is not None and not isinstance(self.tracker_snapshot, AttemptSnapshot):
            raise CompactionEvidenceError("tracker_snapshot")
        object.__setattr__(self, "effects", tuple(freeze_json(minimal_effect_projection(item)) for item in self.effects))
        _bool_or_none(self.observation_pending, "observation_pending")
        if not isinstance(self.debt, DebtAssessment) or self.debt.state not in DEBT_STATES:
            raise CompactionEvidenceError("debt")
        object.__setattr__(self, "window", freeze_json(self.window))

    @classmethod
    def from_driver_observation(cls, *, run_id: str, binding_generation: int,
                                tracker_snapshot: AttemptSnapshot | None,
                                observation, debt: DebtAssessment,
                                terminal_barrier_state: str,
                                successor_arbitrated: bool,
                                window: Mapping[str, Any]) -> "CompactionEvidence":
        """Project a DriverPort.observe-shaped object without owning or querying it."""
        run = getattr(observation, "run", None)
        if not isinstance(run, Mapping):
            raise CompactionEvidenceError("observation run")
        effects = tuple(minimal_effect_projection(item) for item in tuple(getattr(observation, "effects", ()) or ()))
        pending = getattr(observation, "pending", None)
        status = str(run.get("status") or "")
        return cls(
            run_id=run_id,
            binding_generation=binding_generation,
            run_status=status,
            terminal=status in TERMINAL_RUN_STATUSES,
            terminal_barrier_state=terminal_barrier_state,
            successor_arbitrated=successor_arbitrated,
            tracker_snapshot=tracker_snapshot,
            effects=effects,
            observation_pending=pending if type(pending) is bool else None,
            debt=debt,
            window=window,
        )

    @property
    def active_tool(self) -> bool:
        snapshot = self.tracker_snapshot
        if snapshot is not None and snapshot.stage in ACTIVE_STAGES:
            identity = snapshot.identity
            if identity is not None and identity.kind == "tool_call":
                return True
        for effect in self.effects:
            if effect.get("kind") == "tool_call" and effect.get("status") in ACTIVE_TOOL_STATUSES:
                return True
        return False

    @property
    def window_digest(self) -> str:
        return canonical_digest(self.window)


@dataclass(frozen=True)
class CompactionTask:
    """Bounded schedule intent; it is not execution and cannot call a provider."""

    task_id: str
    run_id: str
    binding_generation: int
    window_digest: str
    not_before_ms: int
    deadline_ms: int
    attempt_budget: int = 1
    inline_provider: bool = False

    def __post_init__(self) -> None:
        for value, field in ((self.task_id, "task_id"), (self.run_id, "run_id"), (self.window_digest, "window_digest")):
            _text(value, field)
        _int(self.binding_generation, "binding_generation", 1)
        _int(self.not_before_ms, "not_before_ms")
        _int(self.deadline_ms, "deadline_ms")
        _int(self.attempt_budget, "attempt_budget", 1)
        if self.attempt_budget > 4 or self.deadline_ms < self.not_before_ms or self.inline_provider:
            raise CompactionEvidenceError("unbounded compaction task")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "window_digest": self.window_digest,
            "not_before_ms": self.not_before_ms,
            "deadline_ms": self.deadline_ms,
            "attempt_budget": self.attempt_budget,
            "inline_provider": self.inline_provider,
        }


@dataclass(frozen=True)
class CompactionDecision:
    action: str
    reason: str
    active_tool: bool
    debt_state: str
    task: CompactionTask | None = None

    def __post_init__(self) -> None:
        if self.action not in COMPACTION_ACTIONS:
            raise CompactionEvidenceError("compaction action")
        _text(self.reason, "reason")
        _bool(self.active_tool, "active_tool")
        if self.debt_state not in DEBT_STATES:
            raise CompactionEvidenceError("debt_state")
        if (self.action in {"scheduled", "already_scheduled"}) != (self.task is not None):
            raise CompactionEvidenceError("task/action mismatch")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "action": self.action,
            "reason": self.reason,
            "active_tool": self.active_tool,
            "debt_state": self.debt_state,
            "task": None if self.task is None else self.task.to_mapping(),
        }


class CompactionCoordinator:
    """Process-local bounded scheduler for compaction intents.

    The coordinator is discardable with the process incarnation.  It has no
    provider, executor, database, journal, or compaction implementation input;
    callers remain responsible for executing any accepted intent through the
    normal V24/V27 command/effect authority in a separate design.
    """

    def __init__(self, *, clock_ms=None, schedule_delay_ms: int = 0,
                 schedule_budget_ms: int = 30_000, max_scheduled: int = 64):
        self.clock_ms = clock_ms or (lambda: time.monotonic_ns() // 1_000_000)
        self.schedule_delay_ms = _int(schedule_delay_ms, "schedule_delay_ms")
        self.schedule_budget_ms = _int(schedule_budget_ms, "schedule_budget_ms", 1)
        self.max_scheduled = _int(max_scheduled, "max_scheduled", 1)
        self._lock = threading.RLock()
        self._tasks: dict[tuple[str, int, str], CompactionTask] = {}

    def _now(self) -> int:
        return _int(self.clock_ms(), "clock_ms")

    @staticmethod
    def _key(evidence: CompactionEvidence) -> tuple[str, int, str]:
        return (evidence.run_id, evidence.binding_generation, evidence.window_digest)

    def evaluate(self, evidence: CompactionEvidence) -> CompactionDecision:
        if not isinstance(evidence, CompactionEvidence):
            raise CompactionEvidenceError("evidence")
        active_tool = evidence.active_tool
        debt_state = evidence.debt.state
        if active_tool:
            return CompactionDecision("deferred_active_tool", "active_tool_present", True, debt_state)
        if debt_state != "clear":
            return CompactionDecision("deferred_debt", "journal_debt_not_provably_clear", False, debt_state)
        if evidence.observation_pending is not False:
            return CompactionDecision("deferred_observation_pending", "tool_drain_not_provably_complete", False, debt_state)
        if not evidence.terminal:
            return CompactionDecision("deferred_not_terminal", "run_not_terminal", False, debt_state)
        if evidence.terminal_barrier_state != "complete":
            return CompactionDecision("deferred_terminal_barrier", "terminal_barrier_incomplete", False, debt_state)
        if not evidence.successor_arbitrated:
            return CompactionDecision(
                "deferred_successor_arbitration", "successor_not_arbitrated", False, debt_state,
            )

        key = self._key(evidence)
        with self._lock:
            existing = self._tasks.get(key)
            if existing is not None:
                return CompactionDecision("already_scheduled", "same_window_already_scheduled", False, debt_state, existing)
            if len(self._tasks) >= self.max_scheduled:
                return CompactionDecision("exhausted", "schedule_cap_reached", False, debt_state)
            now = self._now()
            not_before = now + self.schedule_delay_ms
            material = {
                "run_id": evidence.run_id,
                "binding_generation": evidence.binding_generation,
                "window_digest": evidence.window_digest,
            }
            task = CompactionTask(
                task_id=canonical_digest(material),
                run_id=evidence.run_id,
                binding_generation=evidence.binding_generation,
                window_digest=evidence.window_digest,
                not_before_ms=not_before,
                deadline_ms=not_before + self.schedule_budget_ms,
                attempt_budget=1,
                inline_provider=False,
            )
            self._tasks[key] = task
            return CompactionDecision("scheduled", "bounded_intent_scheduled", False, debt_state, task)

    def scheduled_tasks(self) -> tuple[CompactionTask, ...]:
        with self._lock:
            return tuple(self._tasks.values())


__all__ = [
    "ACTIVE_TOOL_STATUSES",
    "COMPACTION_ACTIONS",
    "TERMINAL_RUN_STATUSES",
    "CompactionCoordinator",
    "CompactionDecision",
    "CompactionEvidence",
    "CompactionEvidenceError",
    "CompactionTask",
    "minimal_effect_projection",
]
