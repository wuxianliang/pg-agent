"""Delivery evidence coordinator; command receipts remain V24 authority."""
from __future__ import annotations

import threading
from dataclasses import dataclass, replace

DELIVERY_VALUES = frozenset({"accepted", "not_dispatched", "delivery_uncertain"})


@dataclass(frozen=True)
class DeliveryRecord:
    state: str = "not_dispatched"
    command_committed: bool = False
    captured_dispatch: bool = False
    uncertain: bool = False

    def __post_init__(self):
        if self.state not in DELIVERY_VALUES:
            raise ValueError("delivery state")


class DeliveryCoordinator:
    def __init__(self):
        self._lock = threading.Lock()
        self._records: dict[tuple[str, str], DeliveryRecord] = {}

    def _key(self, session_id: str, run_id: str):
        return (str(session_id), str(run_id))

    def command_committed(self, session_id: str, run_id: str) -> None:
        with self._lock:
            key = self._key(session_id, run_id)
            prior = self._records.get(key, DeliveryRecord())
            self._records[key] = replace(prior, command_committed=True)

    def captured(self, session_id: str, run_id: str) -> None:
        with self._lock:
            key = self._key(session_id, run_id)
            prior = self._records.get(key, DeliveryRecord())
            self._records[key] = replace(prior, state="accepted", captured_dispatch=True, uncertain=False)

    def uncertain(self, session_id: str, run_id: str) -> None:
        with self._lock:
            key = self._key(session_id, run_id)
            prior = self._records.get(key, DeliveryRecord())
            self._records[key] = replace(prior, state="delivery_uncertain", uncertain=True)

    def not_dispatched(self, session_id: str, run_id: str) -> None:
        with self._lock:
            key = self._key(session_id, run_id)
            prior = self._records.get(key, DeliveryRecord())
            if not prior.captured_dispatch:
                self._records[key] = replace(prior, state="not_dispatched")

    def current(self, session_id: str, run_id: str) -> DeliveryRecord:
        with self._lock:
            return self._records.get(self._key(session_id, run_id), DeliveryRecord())
