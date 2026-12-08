"""Transient attempt lifecycle tracking; V24 remains the durable ledger."""
from __future__ import annotations

import threading
from dataclasses import dataclass

from v27.providers.base import DispatchIdentity
from v27.session.models import canonical_digest

ATTEMPT_STAGES = frozenset({
    "none", "prepared", "dispatching", "responded", "known_not_sent",
    "send_uncertain", "settle_pending", "settled", "stale", "debt", "blocked_unknown",
})
ACTIVE_STAGES = frozenset({"prepared", "dispatching", "responded", "known_not_sent", "send_uncertain", "settle_pending"})
TERMINAL_LOCAL_STAGES = frozenset({"settled", "stale", "debt", "blocked_unknown"})


def deterministic_attempt_id(parts) -> str:
    return canonical_digest(parts)


@dataclass(frozen=True)
class AttemptSnapshot:
    identity: DispatchIdentity | None
    stage: str
    sequence: int


class AttemptLifecycleTracker:
    """Monotonic transient attempt view for one serialized worker."""

    def __init__(self):
        self._lock = threading.Lock()
        self._sequence = 0
        self._current = AttemptSnapshot(None, "none", 0)

    def capture(self, identity: DispatchIdentity) -> AttemptSnapshot:
        with self._lock:
            if self._current.stage not in {"none", *TERMINAL_LOCAL_STAGES}:
                raise RuntimeError("attempt_already_active")
            self._sequence += 1
            self._current = AttemptSnapshot(identity, "prepared", self._sequence)
            return self._current

    def _advance(self, expected: set[str], stage: str) -> AttemptSnapshot:
        if stage not in ATTEMPT_STAGES:
            raise ValueError("attempt stage")
        with self._lock:
            if self._current.stage not in expected:
                raise RuntimeError("attempt_stage_transition")
            self._sequence += 1
            self._current = AttemptSnapshot(self._current.identity, stage, self._sequence)
            return self._current

    def mark_dispatching(self):
        return self._advance({"prepared"}, "dispatching")

    def mark_execution(self, disposition: str):
        if disposition == "responded":
            return self._advance({"dispatching"}, "responded")
        if disposition == "known_not_sent":
            return self._advance({"dispatching"}, "known_not_sent")
        return self._advance({"dispatching"}, "send_uncertain")

    def mark_settled(self):
        return self._advance({"responded", "known_not_sent", "send_uncertain", "settle_pending"}, "settled")

    def mark_settle_pending(self):
        return self._advance({"responded", "known_not_sent", "send_uncertain"}, "settle_pending")

    def mark_stale(self):
        return self._advance({"prepared", "dispatching", "responded", "known_not_sent", "send_uncertain", "settle_pending"}, "stale")

    def mark_debt(self):
        return self._advance({"settled", "send_uncertain", "settle_pending"}, "debt")

    def mark_blocked_unknown(self):
        return self._advance({"send_uncertain", "settle_pending", "debt", "settled"}, "blocked_unknown")

    def reject_stale_sequence(self, sequence: int) -> bool:
        with self._lock:
            if type(sequence) is not int or sequence <= self._sequence:
                raise RuntimeError("stale_liveness_sequence")
            return True

    def snapshot(self) -> AttemptSnapshot:
        with self._lock:
            return self._current

    @property
    def active(self) -> bool:
        return self.snapshot().stage in ACTIVE_STAGES
