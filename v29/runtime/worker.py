"""V29 G4 runtime worker.

The worker is a thin same-process coordinator adapted from V27's
capture -> send -> settle discipline.  It never writes authority tables,
never opens a provider socket, and never imports V27's V24 adapters.  Its
injected driver owns the V29 Cordis ``advance`` calls; its gateway owns the
V25-shaped external result boundary; the model/tool loop itself remains the
frozen G2 ``run_delta``/``run_settle_facts`` implementation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol

from v29.runtime.gateway import ExecutionResult, FakeProviderGateway, GatewayDispatch, ProviderOwner


@dataclass(frozen=True)
class RunObservation:
    run_id: str
    status: str
    terminal: bool
    blocked_unknown: bool
    cancel_requested: bool = False
    active_effects: int = 0
    waiting_interaction_id: str | None = None


@dataclass(frozen=True)
class DriverStep:
    effect_id: str
    token: Mapping[str, Any]
    kind: str
    input: Mapping[str, Any]
    context: Mapping[str, Any] = field(default_factory=dict)


class DriverPort(Protocol):
    def observe(self, run_id: str) -> RunObservation: ...
    def step(self, run_id: str, *, allow_dispatch: bool = True) -> DriverStep | None: ...
    def settle(self, run_id: str, effect_id: str, token: Mapping[str, Any],
               outcome: Mapping[str, Any]) -> Mapping[str, Any]: ...
    def refresh(self, run_id: str) -> Mapping[str, Any]: ...


TERMINAL_STATUSES = frozenset({
    "terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked",
})


def _model_error(result: ExecutionResult) -> dict[str, Any]:
    if isinstance(result.error, Mapping) and isinstance(result.error.get("code"), str):
        code = result.error["code"]
    elif result.disposition == "known_not_sent":
        code = "known_not_sent"
    else:
        code = "provider_unavailable"
    return {"code": code}


def _tool_error(result: ExecutionResult) -> dict[str, Any]:
    if result.disposition == "known_not_sent":
        return {"status": "error", "output": {"error": {"code": "known_not_sent"}},
                "usage": None}
    if isinstance(result.error, Mapping) and isinstance(result.error.get("code"), str):
        error = {"code": result.error["code"]}
    else:
        error = {"code": "provider_unavailable"}
    return {"status": "error", "output": {"error": error}, "usage": None}


def settlement_envelope(step: DriverStep, result: ExecutionResult) -> dict[str, Any]:
    """Build the frozen G2 settlement envelope from a gateway result.

    ``unknown`` is the only conservative outcome for uncertain delivery; it
    never becomes a fabricated tool/model success.
    """
    if result.disposition == "send_uncertain":
        return {"v": 1, "class": "unknown", "claim": dict(step.token),
                "body": {"kind": step.kind}}
    if step.kind == "model_call":
        if result.disposition == "responded_ok":
            if not isinstance(result.value, Mapping):
                raise ValueError("model result is not an object")
            return {"v": 1, "class": "success", "claim": dict(step.token),
                    "body": {"kind": "model_call", "result": dict(result.value)}}
        return {"v": 1, "class": "failure", "claim": dict(step.token),
                "body": {"kind": "model_call", "error": _model_error(result)}}
    if step.kind == "tool_call":
        if result.disposition == "responded_ok" and isinstance(result.value, Mapping):
            value = dict(result.value)
            status = value.get("status", "ok")
            if status == "ok":
                return {"v": 1, "class": "success", "claim": dict(step.token),
                        "body": {"kind": "tool_call", "result": value}}
        if result.disposition == "responded_error" and isinstance(result.value, Mapping):
            value = dict(result.value)
            if value.get("status") != "error":
                value = _tool_error(result)
        else:
            value = _tool_error(result)
        return {"v": 1, "class": "failure", "claim": dict(step.token),
                "body": {"kind": "tool_call", "result": value}}
    raise ValueError(f"unsupported effect kind {step.kind!r}")


class RuntimeWorker:
    """Bounded same-process model/tool driver over an injected DriverPort."""

    def __init__(self, driver: DriverPort, gateway: Any = None, *,
                 max_steps: int = 16, terminal_barrier: Any = None,
                 barrier_port: Any = None) -> None:
        if type(max_steps) is not int or max_steps < 1:
            raise ValueError("max_steps")
        self.driver = driver
        self.gateway = gateway if gateway is not None else FakeProviderGateway()
        self.max_steps = max_steps
        self.terminal_barrier = terminal_barrier
        self.barrier_port = barrier_port
        self._owners: dict[str, ProviderOwner] = {}

    def _owner(self, run_id: str) -> ProviderOwner:
        owner = self._owners.get(run_id)
        if owner is None:
            owner = self.gateway.start(str(run_id), {"run_id": str(run_id)},
                                       {"run_id": str(run_id)})
            self._owners[str(run_id)] = owner
        return owner

    def drive(self, run_id: str, *, run_barrier: bool = False) -> dict[str, Any]:
        run_id = str(run_id)
        trail: list[dict[str, Any]] = []
        count = 0
        while count < self.max_steps:
            self.driver.refresh(run_id)
            observation = self.driver.observe(run_id)
            if observation.terminal or observation.blocked_unknown:
                break
            if observation.cancel_requested and observation.active_effects == 0:
                break
            step = self.driver.step(run_id)
            if step is None:
                break
            owner = self._owner(run_id)
            dispatch = GatewayDispatch(
                effect_id=step.effect_id, run_id=run_id, kind=step.kind,
                input=dict(step.input), context=dict(step.context),
            )
            try:
                result = self.gateway.send(owner, dispatch)
                if not isinstance(result, ExecutionResult):
                    raise ValueError("gateway result shape")
            except Exception as exc:  # noqa: BLE001 - external boundary stays unknown
                result = ExecutionResult(
                    "send_uncertain", cleanup="unknown",
                    residual_debt={"reason": "send_exception",
                                   "error_type": type(exc).__name__},
                )
            outcome = settlement_envelope(step, result)
            receipt = self.driver.settle(run_id, step.effect_id, step.token, outcome)
            trail.append({
                "effect_id": step.effect_id, "kind": step.kind,
                "disposition": result.disposition, "receipt": dict(receipt),
            })
            count += 1
        self.driver.refresh(run_id)
        observation = self.driver.observe(run_id)
        barrier_result = None
        if (run_barrier and observation.terminal and self.terminal_barrier is not None
                and self.barrier_port is not None):
            barrier_result = self.terminal_barrier.execute(run_id, self.barrier_port)
        if observation.terminal or observation.blocked_unknown:
            owner = self._owners.pop(run_id, None)
            if owner is not None:
                try:
                    self.gateway.close(owner)
                except Exception:  # noqa: BLE001 - close does not change authority
                    pass
        return {
            "run_id": run_id, "status": observation.status, "steps": count,
            "terminal": observation.terminal,
            "blocked_unknown": observation.blocked_unknown,
            "trail": trail, "barrier": barrier_result,
        }


__all__ = [
    "RunObservation", "DriverStep", "DriverPort", "RuntimeWorker",
    "settlement_envelope", "TERMINAL_STATUSES",
]
