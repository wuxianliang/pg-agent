"""V29 G4 provider gateway boundary and deterministic fake.

The gateway shape is adapted from V27's transport-neutral provider boundary,
but its outcome vocabulary is the V29/V25 one already frozen in
``v29.exec.seam.V25_OUTCOME_MAPPING``.  The fake provider is socket-free and
does not import the V24/V15 adapters: G4's gate uses only this deterministic
gateway, while the production V25 path remains the G3 native owner boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from v29.exec.seam import V25_OUTCOME_MAPPING

EXECUTION_DISPOSITIONS = frozenset(V25_OUTCOME_MAPPING)
CLEANUP_STATES = frozenset({"complete", "pending", "unknown"})
STATUS_VALUES = frozenset({"found", "known_not_sent", "pending", "unknown"})
# ``eligible`` results may be settled by their owner; ``withheld`` results must
# not be settled by the caller (the attempt is still running, was already
# settled by the executing transaction, or the durable facts disagree).
SETTLEMENT_STATES = frozenset({"eligible", "withheld"})
DRIVER_DECISIONS = frozenset({"continue", "stop_recovery", "stop_rejected"})
PROVIDER_LIFECYCLE = frozenset({
    "start", "send", "interrupt", "cleanup", "subscribe", "status", "reconcile", "close",
})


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

    def to_mapping(self) -> dict[str, bool]:
        return {
            "model": self.model, "tool": self.tool, "process": self.process,
            "wasm": self.wasm, "interrupt": self.interrupt, "cleanup": self.cleanup,
            "subscribe": self.subscribe, "status": self.status, "reconcile": self.reconcile,
        }


@dataclass(frozen=True)
class ProviderOwner:
    owner_key: str
    fence: Mapping[str, Any] = field(default_factory=dict)
    catalog: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class GatewayDispatch:
    effect_id: str
    run_id: str
    kind: str
    input: Mapping[str, Any]
    context: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ExecutionResult:
    disposition: str
    value: Any = None
    error: Mapping[str, Any] | None = None
    cleanup: str = "complete"
    residual_debt: Mapping[str, Any] | None = None
    wall_ms: int = 0
    settlement: str = "eligible"
    replayed: bool = False
    driver_decision: str | None = None

    def __post_init__(self) -> None:
        if self.disposition not in EXECUTION_DISPOSITIONS:
            raise ValueError("execution disposition")
        if self.cleanup not in CLEANUP_STATES:
            raise ValueError("cleanup state")
        if type(self.wall_ms) is not int or self.wall_ms < 0:
            raise ValueError("wall_ms")
        if self.settlement not in SETTLEMENT_STATES:
            raise ValueError("settlement state")
        if self.driver_decision is not None and self.driver_decision not in DRIVER_DECISIONS:
            raise ValueError("driver decision")
        if type(self.replayed) is not bool:
            raise ValueError("replayed")


class ProviderGateway(Protocol):
    def capabilities(self) -> ProviderCapabilities: ...
    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner: ...
    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult: ...
    def interrupt(self, owner: ProviderOwner, request_key: str) -> Mapping[str, Any]: ...
    def cleanup(self, owner: ProviderOwner) -> Mapping[str, Any]: ...
    def subscribe(self, owner: ProviderOwner) -> tuple[Any, ...]: ...
    def status(self, owner: ProviderOwner, dispatch_identity: str) -> str: ...
    def reconcile(self, owner: ProviderOwner, dispatch_identity: str,
                  late_evidence: Mapping[str, Any]) -> ExecutionResult: ...
    def close(self, owner: ProviderOwner) -> None: ...


class FakeProviderGateway:
    """Socket-free programmable provider for the G4 gate.

    ``model_handler`` and each ``tool_handlers[key]`` may be a callable taking
    ``(dispatch, context)`` or a static mapping.  A model result mapping has the
    G2 model result keys; a tool result mapping has the G2 tool result keys.
    Exceptions become conservative ``send_uncertain`` outcomes.
    """

    def __init__(self, *, model_handler: Any = None,
                 tool_handlers: Mapping[str, Any] | None = None,
                 uncertain_effects: set[str] | None = None,
                 known_not_sent_effects: set[str] | None = None,
                 cleanup_state: str = "complete") -> None:
        if cleanup_state not in CLEANUP_STATES:
            raise ValueError("cleanup state")
        self.model_handler = model_handler
        self.tool_handlers = dict(tool_handlers or {})
        self.uncertain_effects = set(uncertain_effects or ())
        self.known_not_sent_effects = set(known_not_sent_effects or ())
        self.cleanup_state = cleanup_state
        self.started: list[ProviderOwner] = []
        self.send_count = 0
        self.closed: list[ProviderOwner] = []
        self.interrupts: list[str] = []

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(model=True, tool=True, interrupt=True, cleanup=True,
                                    subscribe=True, status=True, reconcile=True)

    def start(self, owner_key: str, fence: Mapping[str, Any],
              catalog: Mapping[str, Any]) -> ProviderOwner:
        owner = ProviderOwner(owner_key, dict(fence), dict(catalog))
        self.started.append(owner)
        return owner

    def _invoke(self, handler: Any, dispatch: GatewayDispatch) -> Mapping[str, Any]:
        if callable(handler):
            value = handler(dispatch, dict(dispatch.context))
        else:
            value = handler
        if not isinstance(value, Mapping):
            raise ValueError("provider result is not an object")
        return dict(value)

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        self.send_count += 1
        if dispatch.effect_id in self.known_not_sent_effects:
            return ExecutionResult("known_not_sent", cleanup="complete")
        if dispatch.effect_id in self.uncertain_effects:
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "scripted_uncertain"})
        try:
            if dispatch.kind == "model_call":
                if self.model_handler is None:
                    raise ValueError("model handler missing")
                value = self._invoke(self.model_handler, dispatch)
                return ExecutionResult("responded_ok", value=value, cleanup="complete")
            if dispatch.kind == "tool_call":
                key = str(dispatch.input.get("key", ""))
                if key not in self.tool_handlers:
                    return ExecutionResult("responded_error",
                                           error={"code": "provider_unavailable"},
                                           cleanup="complete")
                value = self._invoke(self.tool_handlers[key], dispatch)
                disposition = "responded_ok" if value.get("status") == "ok" else "responded_error"
                return ExecutionResult(disposition, value=value, cleanup="complete")
            return ExecutionResult("responded_error", error={"code": "provider_unavailable"},
                                   cleanup="complete")
        except Exception as exc:  # noqa: BLE001 - the boundary must be conservative
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "send_exception",
                                                  "error_type": type(exc).__name__})

    def interrupt(self, owner: ProviderOwner, request_key: str) -> Mapping[str, Any]:
        self.interrupts.append(str(request_key))
        return {"accepted": True}

    def cleanup(self, owner: ProviderOwner) -> Mapping[str, Any]:
        return {"state": self.cleanup_state,
                "residual_debt": None if self.cleanup_state == "complete"
                else {"reason": "cleanup_incomplete"}}

    def subscribe(self, owner: ProviderOwner) -> tuple[Any, ...]:
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity: str) -> str:
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity: str,
                  late_evidence: Mapping[str, Any]) -> ExecutionResult:
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": "reconcile_unavailable"})

    def close(self, owner: ProviderOwner) -> None:
        self.closed.append(owner)


__all__ = [
    "EXECUTION_DISPOSITIONS", "CLEANUP_STATES", "STATUS_VALUES", "SETTLEMENT_STATES", "DRIVER_DECISIONS",
    "PROVIDER_LIFECYCLE", "ProviderCapabilities", "ProviderOwner",
    "GatewayDispatch", "ExecutionResult", "ProviderGateway",
    "FakeProviderGateway", "V25_OUTCOME_MAPPING",
]
