"""R2-05a: per-attempt Harness composition over the real Cordis driver seams.

The composition is deliberately dependency-injected: ``ensure_stream`` and
``identity_get`` are SQL function callables, ``compose_dispatch`` is
``compose_harness_dispatch``.  This module wires them but never invents
identity material and never opens a second connection.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from v29.runtime.gateway import ExecutionResult, GatewayDispatch, ProviderCapabilities, ProviderOwner
from v29.runtime.harness_runtime_identity import RuntimeIdentityError, build_attempt_identity

TOOL_KIND = "tool_call"


class RuntimeCompositionError(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


@dataclass
class HarnessRuntimeComposition:
    connection: Any
    driver: Any
    ensure_stream: Callable[[str], Any]
    identity_get: Callable[[str], Mapping[str, Any]]
    compose_dispatch: Callable[..., Any]
    output_decoder: Callable[[str, bytes], Mapping[str, Any]]
    budget: Mapping[str, int]
    state_revision: int = 0

    def __post_init__(self) -> None:
        if getattr(self.connection, "autocommit", None) is not False:
            raise RuntimeCompositionError("autocommit_required")
        driver_conn = getattr(self.driver, "connection", None)
        if driver_conn is not self.connection:
            raise RuntimeCompositionError("connection_mismatch", "driver and composition must share one writer")
        if not callable(self.ensure_stream) or not callable(self.identity_get) or not callable(self.compose_dispatch):
            raise RuntimeCompositionError("invalid_port")

    def _ensure(self, run_id: str) -> None:
        response = self.ensure_stream(run_id)
        if not isinstance(response, Mapping) or response.get("disposition") not in {"created", "replay"}:
            raise RuntimeCompositionError("stream_state_missing", str(response.get("reason") if isinstance(response, Mapping) else ""))

    def build(self, dispatch: GatewayDispatch, *, context: Mapping[str, Any]) -> Any:
        run_id = dispatch.run_id
        self._ensure(run_id)
        pin_id = context.get("pin_id")
        identity = self.identity_get(pin_id)
        attempt = build_attempt_identity(
            context=context, identity=identity, budget=self.budget, state_revision=self.state_revision,
        )
        return self.compose_dispatch(
            connection=self.connection,
            recorder=attempt.recorder,
            output_decoder=self.output_decoder,
            budget=dict(self.budget),
            admission_id=attempt.admission_id,
            build_id=attempt.build_id,
            logical_artifact_id=attempt.logical_artifact_id,
        )


class PerAttemptHarnessGateway:
    """ProviderGateway facade that builds one composition per attempt."""

    def __init__(self, composition: HarnessRuntimeComposition) -> None:
        self.composition = composition
        self.started: list[ProviderOwner] = []
        self.closed: list[ProviderOwner] = []
        self.last_composition: Any = None

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(model=False, tool=True, wasm=True, cleanup=True, status=True, reconcile=True)

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any]) -> ProviderOwner:
        owner = ProviderOwner(owner_key=owner_key, fence=dict(fence or {}), catalog=dict(catalog or {}))
        self.started.append(owner)
        return owner

    @staticmethod
    def _reject(reason: str) -> ExecutionResult:
        return ExecutionResult("responded_error", error={"code": reason}, cleanup="complete",
                               settlement="withheld", driver_decision="stop_rejected")

    @staticmethod
    def _recover(reason: str) -> ExecutionResult:
        return ExecutionResult("send_uncertain", cleanup="unknown",
                               residual_debt={"reason": reason}, settlement="withheld",
                               driver_decision="stop_recovery")

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        if dispatch.kind != TOOL_KIND:
            return self._reject("operation_not_allowed")
        context = dispatch.context
        if not isinstance(context, Mapping):
            return self._reject("invalid_context")
        try:
            built = self.composition.build(dispatch, context=context)
            self.last_composition = built
            gateway = getattr(built, "gateway", built)
            return gateway.send(owner, dispatch)
        except RuntimeIdentityError as exc:
            return self._reject(f"identity_{exc.reason}")
        except RuntimeCompositionError as exc:
            return self._reject(exc.reason)
        except Exception as exc:  # noqa: BLE001 - composition boundary fails closed
            return self._recover(f"composition_{type(exc).__name__}")

    def close(self, owner: ProviderOwner) -> None:
        if owner not in self.closed:
            self.closed.append(owner)

    def status(self, owner: ProviderOwner, dispatch_identity: Mapping[str, Any]) -> Any:
        return {"state": "unknown"}

    def reconcile(self, owner: ProviderOwner, dispatch_identity: Mapping[str, Any], late_evidence: Any) -> ExecutionResult:
        return self._recover("reconcile_unavailable")

    def cleanup(self, owner: ProviderOwner) -> Any:
        return {"state": "complete"}

    def interrupt(self, owner: ProviderOwner, request: Any) -> Any:
        return {"accepted": False}


__all__ = ["RuntimeCompositionError", "HarnessRuntimeComposition", "PerAttemptHarnessGateway"]
