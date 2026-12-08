"""Transient start/stop fence capture and validation."""
from __future__ import annotations

import threading
from dataclasses import dataclass


class StaleFence(RuntimeError):
    pass


@dataclass(frozen=True)
class CapturedFence:
    session_id: str
    run_id: str
    binding_generation: int
    expected_generation: int
    driver_epoch: str
    incarnation_id: str
    local_fence_seq: int

    def to_mapping(self):
        return {
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "expected_generation": self.expected_generation,
            "driver_epoch": self.driver_epoch,
            "incarnation_id": self.incarnation_id,
            "local_fence_seq": self.local_fence_seq,
        }


class StartStopFenceCoordinator:
    """Single-scope transient ordering fence; durable fencing remains in V24."""

    def __init__(self, incarnation_id: str):
        self.incarnation_id = incarnation_id
        self._lock = threading.Lock()
        self._seq = 0
        self._invalidated: set[tuple[str, str, int]] = set()

    def capture(self, session_id: str, run_id: str, binding_generation: int,
                expected_generation: int, driver_epoch: str) -> CapturedFence:
        with self._lock:
            self._seq += 1
            return CapturedFence(
                session_id, run_id, binding_generation, expected_generation,
                str(driver_epoch), self.incarnation_id, self._seq,
            )

    def validate(self, fence: CapturedFence, *, session_id: str, run_id: str,
                 binding_generation: int, expected_generation: int) -> bool:
        key = (fence.session_id, fence.run_id, fence.binding_generation)
        if (
            fence.incarnation_id != self.incarnation_id
            or key in self._invalidated
            or fence.session_id != session_id
            or fence.run_id != run_id
            or fence.binding_generation != binding_generation
            or fence.expected_generation != expected_generation
        ):
            raise StaleFence("fence")
        return True

    def stop(self, session_id: str, run_id: str, binding_generation: int) -> None:
        with self._lock:
            self._invalidated.add((session_id, run_id, binding_generation))

    def successor(self, old_session: str, old_run: str, old_binding: int) -> None:
        self.stop(old_session, old_run, old_binding)

    def is_stale(self, fence: CapturedFence, **current) -> bool:
        try:
            self.validate(fence, **current)
            return False
        except StaleFence:
            return True
