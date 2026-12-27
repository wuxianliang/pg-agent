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
from v29.contracts.envelope import canonical_json_bytes
from v29.runtime.harness_dispatch import transaction_status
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
        if getattr(self.connection, "closed", 0) not in (0, False):
            raise RuntimeCompositionError("connection_discarded")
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

    def _assert_idle(self) -> None:
        if (getattr(self.connection, "discarded", False) or getattr(self.connection, "v29_discarded", False)
                or getattr(self.connection, "closed", 0) not in (0, False)):
            raise RuntimeCompositionError("connection_discarded")
        if transaction_status(self.connection) != 0:
            raise RuntimeCompositionError("connection_not_idle")

    def build(self, dispatch: GatewayDispatch, *, context: Mapping[str, Any]) -> Any:
        run_id = dispatch.run_id
        self._ensure(run_id)
        pin_id = context.get("pin_id")
        identity = self.identity_get(pin_id)
        episode_id = context.get("episode_id")
        revision = 0
        if isinstance(episode_id, str):
            try:
                with self.connection.cursor() as cursor:
                    cursor.execute("SELECT revision FROM v29_cordis.episode_snapshots WHERE episode_id=%s::uuid", (episode_id,))
                    rev_row = cursor.fetchone()
                self.connection.rollback()
                if rev_row is not None:
                    revision = int(rev_row[0])
            except Exception:
                self.connection.rollback()
                raise RuntimeCompositionError("snapshot_revision_unavailable")
        attempt = build_attempt_identity(
            context=context, identity=identity, budget=self.budget, state_revision=revision,
        )
        composed = self.compose_dispatch(
            connection=self.connection,
            recorder=attempt.recorder,
            output_decoder=self.output_decoder,
            budget=dict(self.budget),
            admission_id=attempt.admission_id,
            build_id=attempt.build_id,
            logical_artifact_id=attempt.logical_artifact_id,
        )
        return type("Built", (), {"gateway": composed.gateway, "attempt": attempt, "raw": composed})()


class PerAttemptHarnessGateway:
    """ProviderGateway facade that builds one composition per attempt."""

    def __init__(self, composition: HarnessRuntimeComposition) -> None:
        self.composition = composition
        self.last_error: str | None = None
        self.last_result: Any = None
        self.started: list[ProviderOwner] = []
        self.closed: list[ProviderOwner] = []
        self.last_composition: Any = None

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(model=False, tool=True, wasm=True, cleanup=True, status=True, reconcile=True)

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any]) -> ProviderOwner:
        owner = ProviderOwner(owner_key=owner_key, fence=dict(fence or {}), catalog=dict(catalog or {}))
        self.started.append(owner)
        return owner

    def _reject(self, reason: str) -> ExecutionResult:
        self.last_error = reason
        result = ExecutionResult("responded_error", error={"code": reason}, cleanup="complete",
                               settlement="withheld", driver_decision="stop_rejected")
        self.last_result = result
        return result

    def _recover(self, reason: str) -> ExecutionResult:
        self.last_error = reason
        result = ExecutionResult("send_uncertain", cleanup="unknown",
                                 residual_debt={"reason": reason}, settlement="withheld",
                                 driver_decision="stop_recovery")
        self.last_result = result
        return result

    def _committed_replay(self, dispatch: GatewayDispatch) -> ExecutionResult | None:
        self.composition._assert_idle()
        from v29.runtime.harness_attempts import SqlAttemptAdmission

        connection = self.composition.connection
        ctx = dispatch.context if isinstance(dispatch.context, Mapping) else {}
        if type(ctx.get("attempt")) is not int or type(ctx.get("fence")) is not int:
            return None
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT status, attempt, fence, last_claim_owner FROM v29_cordis.effects WHERE effect_id=%s::uuid",
                (dispatch.effect_id,),
            )
            row = cursor.fetchone()
        connection.rollback()
        if row is None or row[0] not in ("succeeded", "failed", "unknown"):
            return None
        if int(ctx["attempt"]) != int(row[1]) or int(ctx["fence"]) != int(row[2]):
            return ExecutionResult("responded_error", error={"code": "stale_claim"}, cleanup="complete",
                                   settlement="withheld", replayed=False, driver_decision="stop_rejected")
        owner = ctx.get("owner")
        if not isinstance(owner, str) or not owner or not isinstance(row[3], str) or owner != row[3]:
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "replay_owner_unverifiable"},
                                   settlement="withheld", replayed=False, driver_decision="stop_recovery")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT entity_id FROM v29_cordis.events WHERE effect_id=%s::uuid AND entity_type='harness_attempt' "
                "ORDER BY entity_seq DESC LIMIT 1",
                (dispatch.effect_id,),
            )
            event_row = cursor.fetchone()
        connection.rollback()
        if event_row is None:
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "replay_terminal_unavailable"},
                                   settlement="withheld", replayed=False, driver_decision="stop_recovery")
        admission = SqlAttemptAdmission(connection)
        try:
            terminal = admission.read_terminal_payload(str(event_row[0]))
            outcome = admission.read_committed_outcome(
                dispatch.effect_id, int(ctx["attempt"]), int(ctx["fence"]), terminal,
            )
        except Exception:  # noqa: BLE001 - replay must fail closed
            outcome = None
        if outcome is None:
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "replay_unavailable"},
                                   settlement="withheld", replayed=False, driver_decision="stop_recovery")
        status = getattr(outcome, "effect_status", None)
        if status == "succeeded":
            value = getattr(outcome, "value", None)
            return ExecutionResult("responded_ok", value=dict(value) if isinstance(value, Mapping) else value,
                                   cleanup="complete", settlement="withheld", replayed=True,
                                   driver_decision="continue")
        if status == "failed":
            code = getattr(outcome, "error_code", None)
            return ExecutionResult("responded_error", error={"code": code or "handler_failed"},
                                   cleanup="complete", settlement="withheld", replayed=True,
                                   driver_decision="continue")
        return ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "committed_unknown"},
                               settlement="withheld", replayed=True, driver_decision="stop_recovery")

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
        if dispatch.kind != TOOL_KIND:
            return self._reject("operation_not_allowed")
        try:
            replay = self._committed_replay(dispatch)
        except RuntimeCompositionError as exc:
            return self._recover(exc.reason)
        if replay is not None:
            return replay
        context = dispatch.context
        if not isinstance(context, Mapping):
            return self._reject("invalid_context")
        try:
            context = self._authoritative_context(dispatch, context)
            built = self.composition.build(dispatch, context=context)
            self.last_composition = built
            gateway = getattr(built, "gateway", built)
            attempt = getattr(built, "attempt", None)
            if attempt is not None:
                merged = dict(context)
                merged["binding_digest"] = attempt.binding_digest
                merged["harness_attempt_id"] = None
                call_key = context.get("handler_key") or "tool"
                call_args = context.get("effect_args") if isinstance(context.get("effect_args"), Mapping) else {}
                dispatch = GatewayDispatch(effect_id=dispatch.effect_id, run_id=dispatch.run_id,
                                           kind=dispatch.kind,
                                           input={"key": call_key, "op": "dispatch",
                                                  "input": canonical_json_bytes(call_args), "args": call_args},
                                           context=merged)
            result = gateway.send(owner, dispatch)
            self.last_result = result
            return result
        except RuntimeIdentityError as exc:
            return self._reject(f"identity_{exc.reason}")
        except RuntimeCompositionError as exc:
            if exc.reason in ("connection_not_idle", "connection_discarded"):
                return self._recover(exc.reason)
            return self._reject(exc.reason)
        except Exception as exc:  # noqa: BLE001 - composition boundary fails closed
            return self._recover(f"composition_{type(exc).__name__}")

    def _authoritative_context(self, dispatch: GatewayDispatch, context: Mapping[str, Any]) -> dict[str, Any]:
        merged = dict(context)
        self.composition._assert_idle()
        connection = self.composition.connection
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT e.fiber_id, e.episode_id, e.run_id, e.attempt, e.fence, e.claim_owner, e.request_actor, e.input, "
                "       ep.epoch, r.driving_generation "
                "FROM v29_cordis.effects e "
                "JOIN v29_cordis.episodes ep ON ep.episode_id=e.episode_id AND ep.fiber_id=e.fiber_id "
                "LEFT JOIN v29_cordis.runs r ON r.run_id=e.run_id "
                "WHERE e.effect_id=%s::uuid",
                (dispatch.effect_id,),
            )
            row = cursor.fetchone()
        connection.rollback()
        if row is None:
            raise RuntimeCompositionError("effect_not_found")
        effect_input = row[7] if isinstance(row[7], Mapping) else {}
        claimed_attempt = int(row[3]); claimed_fence = int(row[4]); claimed_owner = row[5]
        ctx_attempt = merged.get("attempt"); ctx_fence = merged.get("fence"); ctx_owner = merged.get("owner")
        if ctx_attempt is None or ctx_fence is None or ctx_owner is None:
            raise RuntimeCompositionError("missing_claim_token")
        if type(ctx_attempt) is not int or type(ctx_fence) is not int or not isinstance(ctx_owner, str) or not ctx_owner:
            raise RuntimeCompositionError("invalid_claim_token")
        if int(ctx_attempt) != claimed_attempt or int(ctx_fence) != claimed_fence or ctx_owner != str(claimed_owner):
            raise RuntimeCompositionError("stale_claim")
        ctx_run = merged.get("run_id")
        if ctx_run is not None and str(ctx_run) != str(row[2]):
            raise RuntimeCompositionError("stale_claim")
        merged.update({
            "effect_id": dispatch.effect_id,
            "fiber_id": str(row[0]), "episode_id": str(row[1]),
            "attempt": claimed_attempt, "fence": claimed_fence, "owner": str(claimed_owner),
            "request_actor": str(row[6]), "episode_epoch": int(row[8]),
            "pin_id": effect_input.get("pin_id"),
            "handler_key": effect_input.get("key") or "tool",
            "effect_args": dict(effect_input.get("args")) if isinstance(effect_input.get("args"), Mapping) else {},
            "operation": "dispatch", "request_kind": "dispatch",
        })
        if row[2] is not None:
            merged["run_id"] = str(row[2])
            merged["generation"] = int(row[9] or 1)
        return merged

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
