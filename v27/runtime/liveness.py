"""Monotonic process-local liveness evidence for transient runtime owners.

Liveness is coordination evidence only.  It is not a durable fence, never
proves provider progress, and is discarded with the process incarnation.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from v27.session.models import canonical_digest

LIVENESS_KINDS = frozenset({"heartbeat", "progress"})
LIVENESS_REJECTIONS = frozenset({
    "invalid_signal", "stale_sequence", "out_of_order_sequence", "clock_regression",
})


class LivenessRejection(RuntimeError):
    """A sequence/clock invariant was violated; the signal is not accepted."""

    def __init__(self, code: str):
        if code not in LIVENESS_REJECTIONS:
            raise ValueError("liveness rejection code")
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class LivenessSnapshot:
    last_sequence: int
    last_observed_at_ms: int | None
    last_kind: str | None
    heartbeat_sequence: int
    heartbeat_at_ms: int | None
    progress_sequence: int
    progress_at_ms: int | None
    progress_digest: str | None
    now_ms: int
    live: bool
    progressing: bool
    heartbeat_only: bool

    def to_mapping(self) -> dict[str, Any]:
        return {
            "last_sequence": self.last_sequence,
            "last_observed_at_ms": self.last_observed_at_ms,
            "last_kind": self.last_kind,
            "heartbeat_sequence": self.heartbeat_sequence,
            "heartbeat_at_ms": self.heartbeat_at_ms,
            "progress_sequence": self.progress_sequence,
            "progress_at_ms": self.progress_at_ms,
            "progress_digest": self.progress_digest,
            "now_ms": self.now_ms,
            "live": self.live,
            "progressing": self.progressing,
            "heartbeat_only": self.heartbeat_only,
        }


def _int_ms(value: Any, field: str) -> int:
    if type(value) is not int or value < 0:
        raise LivenessRejection("invalid_signal")
    return value


def _sequence(value: Any) -> int:
    if type(value) is not int or value < 1:
        raise LivenessRejection("invalid_signal")
    return value


def progress_evidence_digest(evidence: Any) -> str:
    """Return non-empty evidence for a progress transition."""
    if isinstance(evidence, str):
        if not evidence:
            raise LivenessRejection("invalid_signal")
        return evidence
    try:
        return canonical_digest(evidence)
    except (TypeError, ValueError) as exc:
        raise LivenessRejection("invalid_signal") from exc


class LivenessMonitor:
    """Validate one serialized liveness stream.

    ``observe`` is for externally supplied sequences.  ``emit_*`` allocates the
    next local sequence for a same-process owner.  Heartbeats refresh presence
    only; they never advance the separate progress evidence fields.
    """

    def __init__(self, *, clock_ms: Callable[[], int] | None = None,
                 stale_after_ms: int = 5000, require_contiguous: bool = True):
        if type(stale_after_ms) is not int or stale_after_ms < 1:
            raise ValueError("stale_after_ms")
        self.clock_ms = clock_ms or (lambda: time.monotonic_ns() // 1_000_000)
        self.stale_after_ms = stale_after_ms
        self.require_contiguous = require_contiguous
        self._lock = threading.Lock()
        self._last_sequence = 0
        self._last_observed_at_ms: int | None = None
        self._last_kind: str | None = None
        self._heartbeat_sequence = 0
        self._heartbeat_at_ms: int | None = None
        self._progress_sequence = 0
        self._progress_at_ms: int | None = None
        self._progress_digest: str | None = None

    def _now(self) -> int:
        return _int_ms(self.clock_ms(), "now_ms")

    def _observe_locked(self, sequence: int, kind: str, observed_at_ms: int | None,
                        evidence_digest: str | None) -> LivenessSnapshot:
        sequence = _sequence(sequence)
        if kind not in LIVENESS_KINDS:
            raise LivenessRejection("invalid_signal")
        at = self._now() if observed_at_ms is None else _int_ms(observed_at_ms, "observed_at_ms")
        if self._last_sequence:
            if sequence <= self._last_sequence:
                raise LivenessRejection("stale_sequence")
            if self.require_contiguous and sequence != self._last_sequence + 1:
                raise LivenessRejection("out_of_order_sequence")
        if self._last_observed_at_ms is not None and at < self._last_observed_at_ms:
            raise LivenessRejection("clock_regression")
        if kind == "progress":
            if evidence_digest is None:
                raise LivenessRejection("invalid_signal")
            digest = progress_evidence_digest(evidence_digest)
        else:
            digest = None

        self._last_sequence = sequence
        self._last_observed_at_ms = at
        self._last_kind = kind
        if kind == "progress":
            self._progress_sequence = sequence
            self._progress_at_ms = at
            self._progress_digest = digest
        # Progress is also presence evidence.  A heartbeat never writes the
        # progress fields, even if a caller supplies progress-looking metadata.
        self._heartbeat_sequence = sequence
        self._heartbeat_at_ms = at
        return self._snapshot_locked(at)

    def observe(self, sequence: int, kind: str, *, observed_at_ms: int | None = None,
                evidence_digest: Any = None) -> LivenessSnapshot:
        with self._lock:
            return self._observe_locked(sequence, kind, observed_at_ms, evidence_digest)

    def observe_heartbeat(self, sequence: int, *, observed_at_ms: int | None = None) -> LivenessSnapshot:
        return self.observe(sequence, "heartbeat", observed_at_ms=observed_at_ms)

    def observe_progress(self, sequence: int, evidence: Any, *, observed_at_ms: int | None = None) -> LivenessSnapshot:
        return self.observe(
            sequence, "progress", observed_at_ms=observed_at_ms,
            evidence_digest=progress_evidence_digest(evidence),
        )

    def emit_heartbeat(self, *, observed_at_ms: int | None = None) -> LivenessSnapshot:
        with self._lock:
            return self._observe_locked(self._last_sequence + 1, "heartbeat", observed_at_ms, None)

    def emit_progress(self, evidence: Any, *, observed_at_ms: int | None = None) -> LivenessSnapshot:
        digest = progress_evidence_digest(evidence)
        with self._lock:
            return self._observe_locked(self._last_sequence + 1, "progress", observed_at_ms, digest)

    def _snapshot_locked(self, now: int | None = None) -> LivenessSnapshot:
        current = self._now() if now is None else _int_ms(now, "now_ms")
        last_at = self._last_observed_at_ms
        progress_at = self._progress_at_ms
        live = bool(
            last_at is not None
            and current >= last_at
            and current - last_at <= self.stale_after_ms
        )
        progressing = bool(
            progress_at is not None
            and current >= progress_at
            and current - progress_at <= self.stale_after_ms
        )
        return LivenessSnapshot(
            last_sequence=self._last_sequence,
            last_observed_at_ms=last_at,
            last_kind=self._last_kind,
            heartbeat_sequence=self._heartbeat_sequence,
            heartbeat_at_ms=self._heartbeat_at_ms,
            progress_sequence=self._progress_sequence,
            progress_at_ms=progress_at,
            progress_digest=self._progress_digest,
            now_ms=current,
            live=live,
            progressing=progressing,
            heartbeat_only=bool(live and self._last_kind == "heartbeat" and not progressing),
        )

    def snapshot(self, *, now_ms: int | None = None) -> LivenessSnapshot:
        with self._lock:
            return self._snapshot_locked(now_ms)


__all__ = [
    "LIVENESS_KINDS",
    "LIVENESS_REJECTIONS",
    "LivenessMonitor",
    "LivenessRejection",
    "LivenessSnapshot",
    "progress_evidence_digest",
]
