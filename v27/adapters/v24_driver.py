"""Narrow V27 adapter over V24's same-process typed DriverPort."""
from __future__ import annotations

from typing import Any

from v15.provider.errors import ProviderRejected, ProviderUncertain, detail
from v24.host.worker import DispatchOutcome
from v24.kernel.driver import KernelDriverAdapter

from v27.providers.base import DispatchIdentity, ExecutionResult, GatewayDispatch
from v27.session.models import canonical_digest


class DriverCapabilityUnavailable(RuntimeError):
    pass


def dispatch_identity(token) -> DispatchIdentity:
    parts = {
        "scope_id": str(token.scope_id),
        "run_id": str(token.run_id),
        "effect_id": str(token.effect_id),
        "task_id": str(token.task_id),
        "driver_epoch": str(token.driver_epoch),
        "kind": str(token.kind),
    }
    attempt = canonical_digest(parts)
    return DispatchIdentity(
        attempt_id=attempt,
        run_id=parts["run_id"],
        scope_id=parts["scope_id"],
        effect_id=parts["effect_id"],
        driver_epoch=parts["driver_epoch"],
        task_id=parts["task_id"],
        kind=parts["kind"],
        canonical_payload_digest=str(token.digest),
    )


class V24DriverPortAdapter:
    """Facade that keeps V27 on the typed DriverPort surface only."""

    def __init__(self, driver: KernelDriverAdapter):
        self._driver = driver

    def step(self, scope_id: str, *, allow_dispatch: bool = True):
        return self._driver.step(scope_id, allow_dispatch=allow_dispatch)

    def complete(self, scope_id: str, token, outcome: DispatchOutcome):
        return self._driver.complete(scope_id, token, outcome)

    def recover(self, binding):
        return self._driver.recover(binding)

    def observe(self, run_id):
        return self._driver.observe(run_id)

    def replay_page(self, run_id, cursor=None):
        return self._driver.replay_page(run_id, cursor)

    def has_history(self, run_id):
        return self._driver.has_history(run_id)

    def journal_debt_scopes(self):
        return self._driver.journal_debt_scopes()

    def close(self):
        self._driver.close()

    @staticmethod
    def captured_dispatch(step_result) -> GatewayDispatch:
        if step_result.dispatch is None or step_result.token is None:
            raise ValueError("step result has no captured dispatch")
        return GatewayDispatch(dispatch_identity(step_result.token), step_result.dispatch)

    @staticmethod
    def outcome_from_execution(result: ExecutionResult) -> DispatchOutcome:
        if isinstance(result.value, DispatchOutcome):
            return result.value
        if result.disposition == "responded":
            return DispatchOutcome("responded", value=result.value, wall_ms=result.wall_ms)
        if result.disposition == "known_not_sent":
            return DispatchOutcome("known-not-sent", error=ProviderRejected(detail("rejected")), wall_ms=result.wall_ms)
        return DispatchOutcome("send-uncertain", error=ProviderUncertain(detail("transport")), wall_ms=result.wall_ms)

    @property
    def reconcile_original_supported(self) -> bool:
        return callable(getattr(self._driver, "reconcile_original", None))

    def reconcile_original(self, original_identity, evidence):
        method = getattr(self._driver, "reconcile_original", None)
        if not callable(method):
            raise DriverCapabilityUnavailable("reconcile_original")
        return method(original_identity, evidence)


__all__ = ["DriverCapabilityUnavailable", "V24DriverPortAdapter", "dispatch_identity"]
