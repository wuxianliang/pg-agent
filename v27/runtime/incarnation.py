"""In-process session incarnation ownership index."""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass


class StaleIncarnation(RuntimeError):
    pass


@dataclass(frozen=True)
class IncarnationRegistration:
    incarnation_id: str
    endpoint: str
    session_id: str
    run_id: str
    binding_generation: int
    local_seq: int


class SessionIncarnationIndex:
    """Reject stale endpoints/waiters/worker callbacks for this process only."""

    def __init__(self, incarnation_id: str | None = None):
        self.incarnation_id = incarnation_id or uuid.uuid4().hex
        self._lock = threading.Lock()
        self._seq = 0
        self._owners: dict[str, IncarnationRegistration] = {}

    def register(self, endpoint: str, session_id: str, run_id: str, binding_generation: int) -> IncarnationRegistration:
        if not endpoint or not session_id or not run_id or binding_generation < 1:
            raise ValueError("incarnation registration")
        with self._lock:
            self._seq += 1
            registration = IncarnationRegistration(
                self.incarnation_id, endpoint, session_id, run_id, binding_generation, self._seq,
            )
            self._owners[session_id] = registration
            return registration

    def validate(self, registration: IncarnationRegistration) -> bool:
        if registration.incarnation_id != self.incarnation_id:
            raise StaleIncarnation("incarnation")
        current = self._owners.get(registration.session_id)
        if current != registration:
            raise StaleIncarnation("endpoint")
        return True

    def is_current(self, registration: IncarnationRegistration) -> bool:
        try:
            return self.validate(registration)
        except StaleIncarnation:
            return False

    def retire(self, registration: IncarnationRegistration) -> None:
        with self._lock:
            key = registration.session_id
            if self._owners.get(key) == registration:
                del self._owners[key]
