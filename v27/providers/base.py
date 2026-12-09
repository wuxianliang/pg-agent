"""Transport-neutral provider/executor gateway types for V27.

These values describe the injected executor boundary only.  They contain no
network, database, SQL, journal, or durable authority objects.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from v27.session.models import freeze_json

EXECUTION_DISPOSITIONS = frozenset({"responded", "known_not_sent", "send_uncertain"})
STATUS_VALUES = frozenset({"found", "known_not_sent", "pending", "unknown"})
CLEANUP_STATES = frozenset({"complete", "pending", "unknown"})


@dataclass(frozen=True)
class ProviderCapabilities:
    model: bool = False
    tool: bool = False
    process: bool = False
    wasm: bool = False
    interrupt: bool = False
    cleanup: bool = False
    subscribe: bool = False
    status: bool = False
    reconcile: bool = False
    conformance_only: bool = False


@dataclass(frozen=True)
class DispatchIdentity:
    attempt_id: str
    run_id: str
    scope_id: str
    effect_id: str
    driver_epoch: str
    task_id: str
    kind: str
    canonical_payload_digest: str

    def to_mapping(self) -> dict[str, str]:
        return {
            "attempt_id": self.attempt_id,
            "run_id": self.run_id,
            "scope_id": self.scope_id,
            "effect_id": self.effect_id,
            "driver_epoch": self.driver_epoch,
            "task_id": self.task_id,
            "kind": self.kind,
            "canonical_payload_digest": self.canonical_payload_digest,
        }


@dataclass(frozen=True)
class GatewayDispatch:
    """Same-process captured dispatch plus its immutable identity."""

    identity: DispatchIdentity
    operation: Callable[[], Any]

    @property
    def same_process_only(self) -> bool:
        return True

    @property
    def serializable(self) -> bool:
        return False

    def __post_init__(self) -> None:
        if not callable(self.operation):
            raise ValueError("dispatch operation")


@dataclass(frozen=True)
class ExecutionResult:
    disposition: str
    value: Any = None
    digest: str | None = None
    events: tuple[Mapping[str, Any], ...] = ()
    wall_ms: int = 0
    cleanup: str = "complete"
    residual_debt: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.disposition not in EXECUTION_DISPOSITIONS:
            raise ValueError("execution disposition")
        if self.cleanup not in CLEANUP_STATES:
            raise ValueError("cleanup state")
        object.__setattr__(self, "events", tuple(freeze_json(item) for item in self.events))
        if self.residual_debt is not None:
            object.__setattr__(self, "residual_debt", freeze_json(self.residual_debt))
        if type(self.wall_ms) is not int or self.wall_ms < 0:
            raise ValueError("wall_ms")


@dataclass(frozen=True)
class InterruptReceipt:
    accepted: bool
    delivery: str = "accepted"

    def __post_init__(self) -> None:
        if type(self.accepted) is not bool or self.delivery not in {"accepted", "not_dispatched", "delivery_uncertain"}:
            raise ValueError("interrupt receipt")


@dataclass(frozen=True)
class CleanupReceipt:
    state: str
    residual_debt: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.state not in CLEANUP_STATES:
            raise ValueError("cleanup state")
        if self.residual_debt is not None:
            object.__setattr__(self, "residual_debt", freeze_json(self.residual_debt))


@dataclass(frozen=True)
class ProviderOwner:
    owner_key: str
    fence: Mapping[str, Any]
    catalog: Mapping[str, Any]

    def __post_init__(self) -> None:
        if not isinstance(self.owner_key, str) or not self.owner_key:
            raise ValueError("owner key")
        object.__setattr__(self, "fence", freeze_json(self.fence))
        object.__setattr__(self, "catalog", freeze_json(self.catalog))


@dataclass(frozen=True)
class ProviderEvent:
    seq: int
    kind: str
    payload: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if type(self.seq) is not int or self.seq < 0 or not isinstance(self.kind, str) or not self.kind:
            raise ValueError("provider event")
        object.__setattr__(self, "payload", freeze_json(self.payload))


__all__ = [
    "CLEANUP_STATES",
    "EXECUTION_DISPOSITIONS",
    "STATUS_VALUES",
    "CleanupReceipt",
    "DispatchIdentity",
    "ExecutionResult",
    "GatewayDispatch",
    "InterruptReceipt",
    "ProviderCapabilities",
    "ProviderEvent",
    "ProviderOwner",
]
