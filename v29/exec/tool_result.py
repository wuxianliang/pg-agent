"""Tool-result buffering, promotion and recovery.

A tool result is produced once. It is buffered, promoted to durable evidence, and only
then made visible; recovery reads the buffer instead of re-running the tool.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ToolResultBuffer:
    pending: dict[tuple[str, int], bytes] = field(default_factory=dict)
    promoted: dict[tuple[str, int], bytes] = field(default_factory=dict)

    def buffer(self, execution_id: str, attempt: int, payload: bytes) -> None:
        """Buffer a result. A second buffer for the same key keeps the first payload."""
        self.pending.setdefault((execution_id, attempt), payload)

    def promote(self, execution_id: str, attempt: int) -> str:
        """Promote a buffered result exactly once."""
        key = (execution_id, attempt)
        if key in self.promoted:
            return "already_promoted"
        payload = self.pending.get(key)
        if payload is None:
            return "buffered"
        self.promoted[key] = payload
        return "promoted"

    def recover(self, execution_id: str, attempt: int) -> bytes | None:
        key = (execution_id, attempt)
        return self.promoted.get(key) or self.pending.get(key)

    def promote_to_evidence(self, store, execution_id: str, attempt: int) -> str:
        """Promote through the durable evidence store, then mark the result visible."""
        key = (execution_id, attempt)
        payload = self.pending.get(key)
        if payload is None:
            return "buffered"
        if key in self.promoted:
            return "already_promoted"
        store.append(f"{execution_id}/{attempt}", payload)
        self.promoted[key] = payload
        return "promoted"
