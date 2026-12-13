"""Pure composition helpers for V27 provider dispatch admission/context.

These helpers never access a database, network, provider process, journal, or
secret broker. They only combine explicitly injected composition evidence
into immutable admission and same-process context values. Provider budget is
advisory only and never authorizes or blocks a V24 claim by itself.
"""
from __future__ import annotations

from typing import Any, Mapping

from v27.providers.base import (
    DispatchAdmission,
    GatewayContext,
    ProviderBudget,
    expected_capability_audience_digest,
    expected_secret_audience_digest,
    validate_handle_binding,
)
from v27.providers.gateway import ProviderContractRejection, RUNTIME_PROFILES
from v27.session.models import canonical_digest

DIRECT_SECRET_CATALOG_KEYS = frozenset({
    "api_key", "authorization", "password", "secret", "private_key", "dsn", "bearer_token",
    "access_token", "refresh_token", "client_secret", "secret_material", "api_secret", "auth_token", "passwd",
})


def _normalized_catalog_key(key) -> str:
    if not isinstance(key, str):
        return ""
    return "".join(char for char in key.strip().lower() if char.isalnum())


_DIRECT_SECRET_CATALOG_KEYS_NORMALIZED = frozenset(
    _normalized_catalog_key(key) for key in DIRECT_SECRET_CATALOG_KEYS
)


def validate_catalog_secret_denylist(catalog: Mapping[str, Any]) -> None:
    def walk(value) -> None:
        if isinstance(value, Mapping):
            for key, item in value.items():
                if _normalized_catalog_key(key) in _DIRECT_SECRET_CATALOG_KEYS_NORMALIZED:
                    raise ProviderContractRejection("catalog_secret_direct")
                walk(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                walk(item)

    walk(catalog)


def empty_provider_budget_view() -> ProviderBudget:
    return ProviderBudget(status_query_budget=0, cleanup_ms=0)


class ProviderBudgetPolicy:
    """Explicit composition-injected advisory budget policy."""

    def __init__(self, policy):
        if not callable(policy):
            raise ValueError("budget policy")
        self._policy = policy

    def evaluate(self, principal_ref: str, binding, catalog: Mapping[str, Any]) -> ProviderBudget | None:
        try:
            result = self._policy(principal_ref, binding, catalog)
        except ProviderContractRejection:
            raise
        except Exception as exc:
            raise ProviderContractRejection("budget_invalid") from exc
        if result is not None and not isinstance(result, ProviderBudget):
            raise ProviderContractRejection("budget_invalid")
        return result


class GatewayContextFactory:
    def __init__(self, *, runtime_profile: str, contract_profile: str, budget_policy=None, clock_ms=None):
        if runtime_profile not in RUNTIME_PROFILES:
            raise ProviderContractRejection("contract_missing")
        if not isinstance(contract_profile, str) or not contract_profile:
            raise ProviderContractRejection("contract_missing")
        self.runtime_profile = runtime_profile
        self.contract_profile = contract_profile
        if budget_policy is not None and not isinstance(budget_policy, ProviderBudgetPolicy):
            budget_policy = ProviderBudgetPolicy(budget_policy)
        self.budget_policy = budget_policy
        if clock_ms is not None and not callable(clock_ms):
            raise ProviderContractRejection("contract_missing")
        self.clock_ms = clock_ms

    def _now_ms(self) -> int:
        if self.clock_ms is None:
            raise ProviderContractRejection("capability_handle_invalid")
        try:
            value = self.clock_ms()
        except Exception as exc:
            raise ProviderContractRejection("capability_handle_invalid") from exc
        if type(value) is not int or value < 0:
            raise ProviderContractRejection("capability_handle_invalid")
        return value

    def create_admission(self, *, principal_ref: str, binding, catalog: Mapping[str, Any] | None) -> DispatchAdmission:
        if not isinstance(principal_ref, str) or not principal_ref:
            raise ProviderContractRejection("contract_missing")
        if not isinstance(catalog, Mapping):
            raise ProviderContractRejection("contract_missing")
        validate_catalog_secret_denylist(catalog)
        try:
            catalog_digest = canonical_digest(catalog)
        except (TypeError, ValueError) as exc:
            raise ProviderContractRejection("contract_missing") from exc
        budget_view = None
        budget_source = "composition_none"
        if self.budget_policy is not None:
            budget_view = self.budget_policy.evaluate(principal_ref, binding, catalog)
            budget_source = "composition_policy"
        enforcement = "advisory" if budget_view is not None else "none"
        try:
            return DispatchAdmission(
                principal_ref=principal_ref,
                runtime_profile=self.runtime_profile,
                catalog_digest=catalog_digest,
                budget_view=budget_view,
                budget_source=budget_source,
                budget_enforcement=enforcement,
                contract_profile=self.contract_profile,
            )
        except ValueError as exc:
            raise ProviderContractRejection("contract_missing") from exc

    @staticmethod
    def _binding_parts(binding) -> tuple[str, str, int]:
        try:
            return (
                str(binding.session_id),
                str(binding.current_run_id),
                int(binding.binding_generation),
            )
        except (AttributeError, TypeError, ValueError) as exc:
            raise ProviderContractRejection("context_identity_mismatch") from exc

    def create_context(self, *, admission: DispatchAdmission, binding, registration, identity,
                       attempt_sequence: int, fence, capabilities=(), secrets=(),
                       expected_contract_digest: str | None = None) -> GatewayContext:
        if not isinstance(admission, DispatchAdmission):
            raise ProviderContractRejection("contract_missing")
        session_id, run_id, binding_generation = self._binding_parts(binding)
        if (
            getattr(registration, "session_id", None) != session_id
            or getattr(registration, "run_id", None) != run_id
            or getattr(registration, "binding_generation", None) != binding_generation
        ):
            raise ProviderContractRejection("incarnation_mismatch")
        if getattr(identity, "run_id", None) != run_id:
            raise ProviderContractRejection("context_identity_mismatch")
        if type(attempt_sequence) is not int or attempt_sequence < 1:
            raise ProviderContractRejection("attempt_mismatch")
        budget = admission.budget_view if admission.budget_view is not None else empty_provider_budget_view()
        fence_mapping = fence.to_mapping() if hasattr(fence, "to_mapping") else fence
        if not isinstance(fence_mapping, Mapping):
            raise ProviderContractRejection("incarnation_mismatch")
        try:
            fence_identity = dict(fence_mapping)
            fence_identity.pop("local_fence_seq", None)
            fence_digest = canonical_digest(fence_identity)
        except (TypeError, ValueError) as exc:
            raise ProviderContractRejection("incarnation_mismatch") from exc
        capabilities = tuple(capabilities)
        secrets = tuple(secrets)
        now_ms = None
        if capabilities or secrets:
            if expected_contract_digest is None:
                raise ProviderContractRejection("contract_missing")
            try:
                expected_capability_audience_digest(expected_contract_digest, "model")
                expected_secret_audience_digest(expected_contract_digest)
            except ValueError as exc:
                raise ProviderContractRejection("contract_missing") from exc
            now_ms = self._now_ms()
        try:
            context = GatewayContext(
                principal_ref=admission.principal_ref,
                session_id=session_id,
                run_id=run_id,
                binding_generation=binding_generation,
                incarnation_id=registration.incarnation_id,
                registration_seq=registration.local_seq,
                identity=identity,
                attempt_sequence=attempt_sequence,
                fence_digest=fence_digest,
                catalog_digest=admission.catalog_digest,
                budget_digest=budget.digest,
                budget=budget,
                capabilities=tuple(capabilities),
                secrets=tuple(secrets),
            )
        except ValueError as exc:
            text = str(exc)
            if text in {"capability_handle_invalid", "secret_handle_invalid"}:
                raise ProviderContractRejection(text) from exc
            if "attempt_sequence" in text:
                raise ProviderContractRejection("attempt_mismatch") from exc
            if "budget" in text:
                raise ProviderContractRejection("budget_invalid") from exc
            raise ProviderContractRejection("context_identity_mismatch") from exc
        for handle in context.capabilities:
            try:
                validate_handle_binding(
                    handle,
                    context,
                    now_ms=now_ms,
                    expected_audience_digest=expected_capability_audience_digest(expected_contract_digest, handle.kind),
                )
            except ValueError as exc:
                text = str(exc)
                if text in {"capability_handle_invalid", "secret_handle_invalid", "handle_not_recoverable"}:
                    raise ProviderContractRejection(text) from exc
                raise ProviderContractRejection("capability_handle_invalid") from exc
        for handle in context.secrets:
            try:
                validate_handle_binding(
                    handle,
                    context,
                    now_ms=now_ms,
                    expected_audience_digest=expected_secret_audience_digest(expected_contract_digest),
                )
            except ValueError as exc:
                text = str(exc)
                if text in {"capability_handle_invalid", "secret_handle_invalid", "handle_not_recoverable"}:
                    raise ProviderContractRejection(text) from exc
                raise ProviderContractRejection("capability_handle_invalid") from exc
        return context


__all__ = [
    "DIRECT_SECRET_CATALOG_KEYS",
    "GatewayContextFactory",
    "ProviderBudgetPolicy",
    "empty_provider_budget_view",
    "validate_catalog_secret_denylist",
]
