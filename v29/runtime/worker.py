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

    A ``withheld`` result is never settled here.  The attempt is either still
    owned by another writer, already settled inside its own transaction, or the
    durable facts cannot be reconciled; converting it to ``unknown`` would
    settle an attempt twice.  This guard is the only R1 change to the worker
    surface; production wiring stays out of scope.
    """
    if result.settlement == "withheld":
        raise ValueError("settlement_withheld")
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
                 barrier_port: Any = None, settlement_projection: Any = None,
                 harness_opt_in: bool = False,
                 effect_lanes: Any = None) -> None:
        if type(max_steps) is not int or max_steps < 1:
            raise ValueError("max_steps")
        if effect_lanes is not None and harness_opt_in:
            raise ValueError("effect_lanes_harness_opt_in_conflict")
        self.driver = driver
        self.gateway = gateway if gateway is not None else FakeProviderGateway()
        self.max_steps = max_steps
        self.terminal_barrier = terminal_barrier
        self.barrier_port = barrier_port
        # Optional GC-08 projection writer.  When present it is the sole path
        # from committed V25 settlement facts into Cordis; a missing fact chain
        # fails closed rather than falling back to a fabricated outcome.
        self.settlement_projection = settlement_projection
        self.harness_opt_in = bool(harness_opt_in)
        # Optional per-effect settlement router (G8-A).  ``None`` keeps the
        # frozen legacy control flow byte-for-byte; a trusted composition
        # supplies it only for runs whose pins/config already chose a lane.
        self.effect_lanes = effect_lanes
        self._owners: dict[str, ProviderOwner] = {}

    def _owner(self, run_id: str) -> ProviderOwner:
        owner = self._owners.get(run_id)
        if owner is None:
            owner = self.gateway.start(str(run_id), {"run_id": str(run_id)},
                                       {"run_id": str(run_id)})
            self._owners[str(run_id)] = owner
        return owner

    def _project(self, run_id: str, step: DriverStep) -> Any:
        if self.settlement_projection is None:
            return None
        return self.settlement_projection.project_effect(run_id, step.effect_id, step.token)

    @staticmethod
    def _projection_disposition(projected: Any) -> str | None:
        if projected is None:
            return None
        if isinstance(projected, Mapping):
            value = projected.get("disposition")
        else:
            value = getattr(projected, "disposition", None)
        return value if isinstance(value, str) else None

    @staticmethod
    def _projection_receipt(projected: Any) -> Mapping[str, Any]:
        if isinstance(projected, Mapping):
            value = projected.get("receipt")
        else:
            value = getattr(projected, "receipt", None)
        return dict(value) if isinstance(value, Mapping) else {"disposition": RuntimeWorker._projection_disposition(projected)}

    def _probe(self, run_id: str, effect_id: str) -> Mapping[str, Any]:
        probe = getattr(self.settlement_projection, "probe", None)
        if probe is None:
            return {"status": "in_doubt", "reason": "projection_probe_unavailable"}
        try:
            result = probe(run_id, effect_id)
        except Exception as exc:  # noqa: BLE001 - a failed probe is never absence
            return {"status": "in_doubt", "reason": "probe_exception",
                    "error_type": type(exc).__name__}
        if not isinstance(result, Mapping):
            return {"status": "in_doubt", "reason": "probe_shape"}
        return result

    def _dispatch(self, run_id: str, step: DriverStep, *, lane: bool) -> ExecutionResult:
        owner = self._owner(run_id)
        dispatch_context = dict(step.context)
        token = step.token if isinstance(step.token, Mapping) else {}
        for name in ("attempt", "fence", "owner"):
            if name in token:
                dispatch_context[name] = token[name]
        dispatch = GatewayDispatch(
            effect_id=step.effect_id, run_id=run_id, kind=step.kind,
            input=dict(step.input), context=dispatch_context,
        )
        try:
            result = self.gateway.send(owner, dispatch)
            if not isinstance(result, ExecutionResult):
                raise ValueError("gateway result shape")
            return result
        except Exception as exc:  # noqa: BLE001 - external boundary stays unknown
            withheld = lane or self.harness_opt_in
            return ExecutionResult(
                "send_uncertain", cleanup="unknown",
                residual_debt={"reason": "send_exception",
                               "error_type": type(exc).__name__},
                settlement="withheld" if withheld else "eligible",
                driver_decision="stop_recovery" if withheld else None,
            )

    def _drive_v25_model(self, run_id: str, step: DriverStep,
                         trail: list[dict[str, Any]]) -> str:
        """Route one model effect through the V25 owner + projection lane.

        Projection is the only path from committed V25 facts into Cordis.  A
        send is allowed only after the projection reports no fact *and* the
        read-only probe proves ``absent``; every other observation stops with
        zero send.  The worker never settles this effect itself.
        """
        base = {"effect_id": step.effect_id, "kind": step.kind, "lane": "v25_model"}
        if self.settlement_projection is None:
            trail.append(dict(base, disposition="lane_projection_missing"))
            return "stop"
        if step.context.get("projection_recovery_only"):
            trail.append(dict(base, disposition="projection_recovery_not_run"))
            return "stop"
        projected = self._project(run_id, step)
        disposition = self._projection_disposition(projected)
        if disposition in {"committed", "replay"}:
            trail.append(dict(base, disposition="projection_recovery",
                              projection=disposition,
                              receipt=self._projection_receipt(projected)))
            return "continue"
        if disposition == "refused":
            trail.append(dict(base, disposition="projection_refused",
                              projection=disposition,
                              receipt=self._projection_receipt(projected)))
            return "stop"
        probe = self._probe(run_id, step.effect_id)
        probe_status = probe.get("status") if isinstance(probe, Mapping) else None
        if probe_status != "absent":
            trail.append(dict(base, disposition="projection_in_doubt",
                              probe=probe_status,
                              probe_reason=(probe.get("reason") if isinstance(probe, Mapping) else None)))
            return "stop"
        result = self._dispatch(run_id, step, lane=True)
        if result.settlement != "withheld":
            trail.append(dict(base, disposition="lane_non_withheld",
                              settlement=result.settlement))
            return "stop"
        projected = self._project(run_id, step)
        disposition = self._projection_disposition(projected)
        if disposition in {"committed", "replay"}:
            trail.append(dict(base, disposition=result.disposition,
                              projection=disposition,
                              receipt=self._projection_receipt(projected)))
            return "continue"
        trail.append(dict(base, disposition="projection_missing_after_send",
                          projection=disposition or "not_run",
                          receipt=self._projection_receipt(projected)))
        return "stop"

    def _drive_native_tool(self, run_id: str, step: DriverStep,
                           trail: list[dict[str, Any]]) -> str:
        """Route one tool effect through the G10 fenced native settlement."""
        base = {"effect_id": step.effect_id, "kind": step.kind, "lane": "native_tool"}
        if step.context.get("projection_recovery_only"):
            trail.append(dict(base, disposition="projection_recovery_not_run"))
            return "stop"
        result = self._dispatch(run_id, step, lane=True)
        trail.append(dict(base, disposition=result.disposition,
                          settlement=result.settlement,
                          driver_decision=result.driver_decision))
        if result.settlement == "withheld" and result.driver_decision == "continue":
            return "continue"
        return "stop"

    def _drive_lane_step(self, run_id: str, step: DriverStep,
                         trail: list[dict[str, Any]]) -> str:
        try:
            lane = self.effect_lanes.resolve(run_id, step)
        except Exception as exc:  # noqa: BLE001 - unresolved lane is never a default
            trail.append({"effect_id": step.effect_id, "kind": step.kind,
                          "disposition": "lane_resolution_failed",
                          "error_type": type(exc).__name__})
            return "stop"
        if lane not in {"legacy", "v25_model", "native_tool"}:
            trail.append({"effect_id": step.effect_id, "kind": step.kind,
                          "disposition": "lane_invalid", "lane": lane})
            return "stop"
        if lane == "legacy":
            return "legacy"
        if lane == "v25_model":
            return self._drive_v25_model(run_id, step, trail)
        return self._drive_native_tool(run_id, step, trail)

    def drive(self, run_id: str, *, run_barrier: bool = False) -> dict[str, Any]:
        run_id = str(run_id)
        trail: list[dict[str, Any]] = []
        count = 0
        connection = getattr(self.driver, "connection", None)
        if (getattr(connection, "discarded", False) or getattr(connection, "v29_discarded", False)
                or getattr(connection, "closed", 0) not in (0, False)):
            return {"run_id": run_id, "status": "unknown", "steps": 0, "terminal": False,
                    "blocked_unknown": True, "trail": [], "barrier": None}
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
            if self.effect_lanes is not None:
                decision = self._drive_lane_step(run_id, step, trail)
                if decision == "continue":
                    count += 1
                    continue
                if decision == "stop":
                    break
                # ``legacy`` keeps the unchanged frozen body below.
            # Crash recovery first: if V25 settlement is already committed for
            # this claimed effect, project that durable fact and never resend
            # the external action.  Projection itself performs no external IO.
            recovered = self._project(run_id, step)
            recovered_disposition = self._projection_disposition(recovered)
            if recovered_disposition in {"committed", "replay"}:
                trail.append({
                    "effect_id": step.effect_id, "kind": step.kind,
                    "disposition": "projection_recovery",
                    "projection": recovered_disposition,
                    "receipt": self._projection_receipt(recovered),
                })
                count += 1
                continue
            if recovered_disposition == "refused":
                trail.append({
                    "effect_id": step.effect_id, "kind": step.kind,
                    "disposition": "projection_refused",
                    "projection": recovered_disposition,
                    "receipt": self._projection_receipt(recovered),
                })
                break
            if step.context.get("projection_recovery_only"):
                trail.append({
                    "effect_id": step.effect_id, "kind": step.kind,
                    "disposition": "projection_recovery_not_run",
                    "projection": recovered_disposition or "not_configured",
                })
                break

            result = self._dispatch(run_id, step, lane=False)

            # Opt-in Harness results settle inside T2 and must never be settled
            # a second time here.  continue means "refresh/observe again";
            # every stop decision leaves the effect to recovery/authority.
            if self.harness_opt_in and (step.kind == "tool_call" or result.settlement == "withheld"):
                trail.append({
                    "effect_id": step.effect_id, "kind": step.kind,
                    "disposition": result.disposition,
                    "driver_decision": result.driver_decision,
                    "settlement": "withheld",
                })
                if result.settlement == "withheld" and result.driver_decision == "continue":
                    count += 1
                    continue
                break

            # In production projection mode the V25 owner must have committed
            # its settle transaction before Cordis is updated.  If that fact is
            # absent or the exact ToolResultRecord is unavailable, fail closed:
            # leave the claim to expire/recover rather than fabricating success
            # or converting known_not_sent into a failure.
            if self.settlement_projection is not None:
                projected = self._project(run_id, step)
                projected_disposition = self._projection_disposition(projected)
                if projected_disposition in {"committed", "replay"}:
                    trail.append({
                        "effect_id": step.effect_id, "kind": step.kind,
                        "disposition": result.disposition,
                        "projection": projected_disposition,
                        "receipt": self._projection_receipt(projected),
                    })
                    count += 1
                    continue
                trail.append({
                    "effect_id": step.effect_id, "kind": step.kind,
                    "disposition": result.disposition,
                    "projection": projected_disposition or "not_run",
                    "receipt": self._projection_receipt(projected),
                })
                break

            # Legacy non-projection drivers remain useful for the frozen G4 loop,
            # but even there a definite not-sent result is never rewritten as a
            # tool/model failure.  It remains claimed for the production V25 +
            # projection path to recover from durable facts.
            if result.disposition == "known_not_sent":
                trail.append({
                    "effect_id": step.effect_id, "kind": step.kind,
                    "disposition": result.disposition, "projection": "not_configured",
                })
                break

            outcome = settlement_envelope(step, result)
            receipt = self.driver.settle(run_id, step.effect_id, step.token, outcome)
            trail.append({
                "effect_id": step.effect_id, "kind": step.kind,
                "disposition": result.disposition, "receipt": dict(receipt),
            })
            count += 1
        connection = getattr(self.driver, "connection", None)
        if (getattr(connection, "discarded", False) or getattr(connection, "v29_discarded", False)
                or getattr(connection, "closed", 0) not in (0, False)):
            observation = RunObservation(run_id=run_id, status="unknown", terminal=False, blocked_unknown=True)
        else:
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
