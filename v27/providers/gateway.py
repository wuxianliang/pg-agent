"""Pure provider-contract negotiation and admission primitives for V27.

This module contains no mutable provider lifecycle state, database access,
network access, or secret broker.  Attempt state remains owned by
AttemptLifecycleTracker and terminal state by TerminalCommitBarrier.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol

from v27.providers.base import (
    BUDGET_ENFORCEMENT_MODES,
    CLEANUP_STATES,
    PROVIDER_BUDGET_SCHEMA_VERSION,
    PROVIDER_CONTRACT_SCHEMA_VERSION,
    PROVIDER_CONTRACT_VERSION,
    PROVIDER_LIFECYCLE_STEPS,
    SECRET_POLICIES,
    CapabilityHandle,
    GatewayContext,
    GatewayDispatch,
    ProviderCapabilities,
    ProviderContract,
    ProviderOwner,
    SecretHandle,
    expected_capability_audience_digest,
    expected_secret_audience_digest,
    validate_handle_binding,
)
from v27.session.models import ERROR_CODES, freeze_json

RUNTIME_PROFILES = frozenset({"production", "compatibility", "conformance"})
INTERNAL_PROVIDER_REJECTION_CODES = frozenset({
    "contract_missing",
    "contract_version_incompatible",
    "context_schema_incompatible",
    "budget_schema_incompatible",
    "capability_unknown",
    "lifecycle_inconsistent",
    "secret_policy_incompatible",
    "budget_enforcement_overclaim",
    "conformance_in_production",
    "legacy_contract_disabled",
    "catalog_secret_direct",
    "capability_handle_invalid",
    "secret_handle_invalid",
    "context_missing",
    "budget_invalid",
    "context_identity_mismatch",
    "incarnation_mismatch",
    "attempt_mismatch",
    "owner_state_invalid",
    "handle_not_recoverable",
})
INTERNAL_TO_PUBLIC_ERROR = {
    "contract_missing": "config_unknown",
    "contract_version_incompatible": "config_unknown",
    "context_schema_incompatible": "config_unknown",
    "budget_schema_incompatible": "config_unknown",
    "lifecycle_inconsistent": "config_unknown",
    "secret_policy_incompatible": "config_unknown",
    "budget_enforcement_overclaim": "config_unknown",
    "conformance_in_production": "config_unknown",
    "legacy_contract_disabled": "config_unknown",
    "capability_unknown": "not_found_or_denied",
    "catalog_secret_direct": "not_found_or_denied",
    "capability_handle_invalid": "not_found_or_denied",
    "secret_handle_invalid": "not_found_or_denied",
    "handle_not_recoverable": "not_found_or_denied",
    "context_missing": "invalid_args",
    "budget_invalid": "invalid_args",
    "context_identity_mismatch": "stale_generation",
    "incarnation_mismatch": "stale_generation",
    "attempt_mismatch": "stale_generation",
    "owner_state_invalid": "stale_generation",
}
CLOSE_STATES = frozenset({"closed", "close_failed"})


class ProviderContractRejection(ValueError):
    def __init__(self, code: str, detail: str | None = None):
        if code not in INTERNAL_PROVIDER_REJECTION_CODES:
            raise ValueError("provider rejection code")
        self.code = code
        self.detail = detail
        super().__init__(code if detail is None else code + ":" + detail)


def public_error_for_internal(code: str) -> str:
    public = INTERNAL_TO_PUBLIC_ERROR.get(code)
    if public is None or public not in ERROR_CODES:
        raise ValueError("provider rejection mapping")
    return public


def _reject(code: str) -> None:
    raise ProviderContractRejection(code)


@dataclass(frozen=True)
class CloseReceipt:
    state: str
    cleanup_state: str = "complete"
    residual_debt: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.state not in CLOSE_STATES:
            raise ValueError("close state")
        if self.cleanup_state not in CLEANUP_STATES:
            raise ValueError("cleanup state")
        if self.residual_debt is not None:
            object.__setattr__(self, "residual_debt", freeze_json(self.residual_debt))


def normalize_close_receipt(receipt, *, cleanup_state: str, residual_debt=None) -> CloseReceipt:
    """Normalize an adapter close result without letting close erase cleanup debt."""
    if cleanup_state not in CLEANUP_STATES:
        raise ProviderContractRejection("owner_state_invalid")
    provider_residual = None
    if receipt is None:
        state = "closed"
    elif isinstance(receipt, CloseReceipt):
        state = receipt.state
        provider_residual = receipt.residual_debt
    else:
        raise ProviderContractRejection("owner_state_invalid")
    merged = {}
    if provider_residual is not None:
        if not isinstance(provider_residual, Mapping):
            raise ProviderContractRejection("owner_state_invalid")
        merged.update(dict(provider_residual))
    if residual_debt is not None:
        if not isinstance(residual_debt, Mapping):
            raise ProviderContractRejection("owner_state_invalid")
        merged.update(dict(residual_debt))
    return CloseReceipt(state, cleanup_state, merged or None)


class ProviderGateway(Protocol):
    def contract(self) -> ProviderContract: ...
    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any], *, context=None) -> ProviderOwner: ...
    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch, *, context=None): ...
    def interrupt(self, owner: ProviderOwner, request_key: str, *, context=None): ...
    def cleanup(self, owner: ProviderOwner, *, context=None): ...
    def subscribe(self, owner: ProviderOwner, *, context=None): ...
    def status(self, owner: ProviderOwner, dispatch_identity, *, context=None): ...
    def reconcile(self, owner: ProviderOwner, dispatch_identity, late_evidence, *, context=None): ...
    def close(self, owner: ProviderOwner, *, context=None): ...


class LegacyProviderContract(ProviderContract):
    pass


@dataclass(frozen=True)
class LegacyProviderProfile:
    lifecycle: tuple[str, ...]
    secret_policy: str
    budget_enforcement: str
    runtime_profile: str
    conformance_only: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.lifecycle, (tuple, list)) or isinstance(self.lifecycle, (str, bytes)):
            raise ValueError("legacy lifecycle")
        lifecycle = tuple(self.lifecycle)
        if len(set(lifecycle)) != len(lifecycle) or any(not isinstance(item, str) or not item for item in lifecycle):
            raise ValueError("legacy lifecycle")
        if any(item not in PROVIDER_LIFECYCLE_STEPS for item in lifecycle):
            raise ValueError("legacy lifecycle")
        object.__setattr__(self, "lifecycle", lifecycle)
        if self.secret_policy not in SECRET_POLICIES:
            raise ValueError("legacy secret policy")
        if self.budget_enforcement not in BUDGET_ENFORCEMENT_MODES:
            raise ValueError("legacy budget enforcement")
        if self.runtime_profile not in RUNTIME_PROFILES:
            raise ValueError("legacy runtime profile")
        if type(self.conformance_only) is not bool:
            raise ValueError("legacy conformance_only")


class LegacyProviderContractShim:
    """Explicit compatibility wrapper for an unversioned same-process gateway."""

    def __init__(self, gateway, profile: LegacyProviderProfile):
        if not isinstance(profile, LegacyProviderProfile):
            raise ProviderContractRejection("contract_missing")
        if hasattr(gateway, "contract"):
            raise ProviderContractRejection("legacy_contract_disabled")
        capabilities_fn = getattr(gateway, "capabilities", None)
        if not callable(capabilities_fn):
            raise ProviderContractRejection("capability_unknown")
        capabilities = capabilities_fn()
        if not isinstance(capabilities, ProviderCapabilities):
            raise ProviderContractRejection("capability_unknown")
        if capabilities.conformance_only != profile.conformance_only:
            raise ProviderContractRejection("lifecycle_inconsistent")
        for name in ("interrupt", "cleanup", "subscribe", "status", "reconcile"):
            if getattr(capabilities, name) != (name in profile.lifecycle):
                raise ProviderContractRejection("lifecycle_inconsistent")
        self._gateway = gateway
        self.profile = profile
        self._contract = LegacyProviderContract(
            capabilities=capabilities,
            lifecycle=profile.lifecycle,
            secret_policy=profile.secret_policy,
            budget_enforcement=profile.budget_enforcement,
            conformance_only=profile.conformance_only,
        )

    @staticmethod
    def _validate_legacy_context(context=None, dispatch=None) -> None:
        if context is not None or (dispatch is not None and getattr(dispatch, "context", None) is not None):
            raise ProviderContractRejection("context_schema_incompatible")

    def contract(self) -> ProviderContract:
        return self._contract

    def capabilities(self) -> ProviderCapabilities:
        return self._contract.capabilities

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any], *, context=None) -> ProviderOwner:
        self._validate_legacy_context(context)
        return self._gateway.start(owner_key, fence, catalog)

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch, *, context=None):
        self._validate_legacy_context(context, dispatch)
        return self._gateway.send(owner, dispatch)

    def interrupt(self, owner: ProviderOwner, request_key: str, *, context=None):
        self._validate_legacy_context(context)
        return self._gateway.interrupt(owner, request_key)

    def cleanup(self, owner: ProviderOwner, *, context=None):
        self._validate_legacy_context(context)
        return self._gateway.cleanup(owner)

    def subscribe(self, owner: ProviderOwner, *, context=None):
        self._validate_legacy_context(context)
        return self._gateway.subscribe(owner)

    def status(self, owner: ProviderOwner, dispatch_identity, *, context=None):
        self._validate_legacy_context(context)
        return self._gateway.status(owner, dispatch_identity)

    def reconcile(self, owner: ProviderOwner, dispatch_identity, late_evidence, *, context=None):
        self._validate_legacy_context(context)
        return self._gateway.reconcile(owner, dispatch_identity, late_evidence)

    def close(self, owner: ProviderOwner, *, context=None):
        self._validate_legacy_context(context)
        close = getattr(self._gateway, "close", None)
        if close is not None:
            return close(owner)
        return None


@dataclass(frozen=True)
class NormalizedProviderGateway:
    gateway: object
    contract: ProviderContract
    runtime_profile: str
    legacy_shim: bool


def negotiate_provider_contract(runtime_profile, provider_contract, *, hard_budget_enforcement: bool = False) -> ProviderContract:
    if type(hard_budget_enforcement) is not bool or hard_budget_enforcement:
        _reject("budget_enforcement_overclaim")
    if runtime_profile not in RUNTIME_PROFILES:
        _reject("contract_missing")
    if not isinstance(provider_contract, ProviderContract):
        _reject("contract_missing")
    if isinstance(provider_contract, LegacyProviderContract) and runtime_profile == "production":
        _reject("legacy_contract_disabled")
    if type(provider_contract.contract_version) is not int or provider_contract.contract_version != PROVIDER_CONTRACT_VERSION:
        _reject("contract_version_incompatible")
    if provider_contract.schema_version != PROVIDER_CONTRACT_SCHEMA_VERSION:
        _reject("contract_version_incompatible")
    if provider_contract.context_schema != "v27-gateway-context/v1":
        _reject("context_schema_incompatible")
    if provider_contract.budget_schema != PROVIDER_BUDGET_SCHEMA_VERSION:
        _reject("budget_schema_incompatible")
    if any(not isinstance(step, str) or step not in PROVIDER_LIFECYCLE_STEPS for step in provider_contract.lifecycle):
        _reject("lifecycle_inconsistent")
    for name in ("interrupt", "cleanup", "subscribe", "status", "reconcile"):
        if getattr(provider_contract.capabilities, name) != (name in provider_contract.lifecycle):
            _reject("lifecycle_inconsistent")
    if provider_contract.conformance_only and runtime_profile == "production":
        _reject("conformance_in_production")
    if provider_contract.budget_enforcement == "hard" and not hard_budget_enforcement:
        _reject("budget_enforcement_overclaim")
    if provider_contract.secret_policy == "handles_required" and runtime_profile == "production":
        _reject("secret_policy_incompatible")
    return provider_contract


def normalize_provider_gateway(gateway, runtime_profile, *, legacy_profile: LegacyProviderProfile | None = None,
                               hard_budget_enforcement: bool = False) -> NormalizedProviderGateway:
    if runtime_profile not in RUNTIME_PROFILES:
        _reject("contract_missing")
    legacy_shim = False
    contract_fn = getattr(gateway, "contract", None)
    if callable(contract_fn):
        contract = contract_fn()
    else:
        if legacy_profile is None:
            if runtime_profile == "production":
                _reject("legacy_contract_disabled")
            _reject("contract_missing")
        if legacy_profile.runtime_profile != runtime_profile:
            _reject("legacy_contract_disabled")
        gateway = LegacyProviderContractShim(gateway, legacy_profile)
        contract = gateway.contract()
        legacy_shim = True
    negotiated = negotiate_provider_contract(
        runtime_profile, contract, hard_budget_enforcement=hard_budget_enforcement,
    )
    return NormalizedProviderGateway(gateway, negotiated, runtime_profile, legacy_shim)


def _reject_handle_validation(exc: ValueError) -> None:
    text = str(exc)
    if text in {"capability_handle_invalid", "secret_handle_invalid", "handle_not_recoverable"}:
        _reject(text)
    _reject("capability_handle_invalid")


class ProviderGatewayAdmission:
    """Stateless validation helpers; no owner/attempt/terminal state is stored here."""

    @staticmethod
    def validate_owner_start(owner: ProviderOwner, contract: ProviderContract, *, catalog_digest: str) -> bool:
        if not isinstance(owner, ProviderOwner) or not isinstance(contract, ProviderContract):
            _reject("owner_state_invalid")
        if owner.contract_digest is not None and owner.contract_digest != contract.digest:
            _reject("owner_state_invalid")
        if owner.catalog_digest is not None and owner.catalog_digest != catalog_digest:
            _reject("incarnation_mismatch")
        return True

    @staticmethod
    def validate_optional_verb_context(
        owner: ProviderOwner, contract: ProviderContract, context: GatewayContext | None,
        *, now_ms: int | None = None,
    ) -> bool:
        if not isinstance(owner, ProviderOwner) or not isinstance(contract, ProviderContract):
            _reject("owner_state_invalid")
        if not isinstance(context, GatewayContext):
            _reject("context_missing")
        if context.budget_digest != context.budget.digest:
            _reject("budget_invalid")
        if owner.contract_digest is not None and owner.contract_digest != contract.digest:
            _reject("owner_state_invalid")
        if owner.catalog_digest is not None and owner.catalog_digest != context.catalog_digest:
            _reject("incarnation_mismatch")
        if owner.fence_digest is not None and owner.fence_digest != context.fence_digest:
            _reject("incarnation_mismatch")
        if owner.incarnation_id is not None and owner.incarnation_id != context.incarnation_id:
            _reject("incarnation_mismatch")
        for handle in (*context.capabilities, *context.secrets):
            if isinstance(handle, CapabilityHandle):
                audience = expected_capability_audience_digest(contract.digest, handle.kind)
            else:
                audience = expected_secret_audience_digest(contract.digest)
            try:
                validate_handle_binding(
                    handle, context, now_ms=now_ms, expected_audience_digest=audience,
                )
            except ValueError as exc:
                _reject("capability_handle_invalid" if isinstance(handle, CapabilityHandle) else "secret_handle_invalid")
        return True

    @staticmethod
    def validate_send(
        owner: ProviderOwner,
        dispatch: GatewayDispatch,
        contract: ProviderContract | None = None,
        *,
        now_ms: int | None = None,
    ) -> bool:
        if not isinstance(owner, ProviderOwner):
            _reject("owner_state_invalid")
        if contract is not None and not isinstance(contract, ProviderContract):
            _reject("contract_missing")
        context = getattr(dispatch, "context", None)
        if context is None:
            _reject("context_missing")
        if not isinstance(context, GatewayContext):
            _reject("context_missing")
        if context.identity != dispatch.identity:
            _reject("context_identity_mismatch")
        if context.budget_digest != context.budget.digest:
            _reject("budget_invalid")
        if owner.contract_digest is not None and contract is not None and owner.contract_digest != contract.digest:
            _reject("owner_state_invalid")
        if owner.catalog_digest is not None and owner.catalog_digest != context.catalog_digest:
            _reject("incarnation_mismatch")
        if owner.fence_digest is not None and owner.fence_digest != context.fence_digest:
            _reject("incarnation_mismatch")
        if owner.incarnation_id is not None and owner.incarnation_id != context.incarnation_id:
            _reject("incarnation_mismatch")
        if (context.capabilities or context.secrets) and contract is None:
            _reject("contract_missing")
        for handle in context.capabilities:
            if getattr(contract.capabilities, handle.kind) is not True:
                _reject("capability_handle_invalid")
            try:
                validate_handle_binding(
                    handle,
                    context,
                    now_ms=now_ms,
                    expected_audience_digest=expected_capability_audience_digest(contract.digest, handle.kind),
                )
            except ValueError as exc:
                _reject_handle_validation(exc)
        for handle in context.secrets:
            try:
                validate_handle_binding(
                    handle,
                    context,
                    now_ms=now_ms,
                    expected_audience_digest=expected_secret_audience_digest(contract.digest),
                )
            except ValueError as exc:
                _reject_handle_validation(exc)
        return True


__all__ = [
    "CLOSE_STATES",
    "INTERNAL_PROVIDER_REJECTION_CODES",
    "INTERNAL_TO_PUBLIC_ERROR",
    "RUNTIME_PROFILES",
    "CloseReceipt",
    "LegacyProviderContract",
    "LegacyProviderContractShim",
    "LegacyProviderProfile",
    "NormalizedProviderGateway",
    "ProviderContractRejection",
    "ProviderGateway",
    "ProviderGatewayAdmission",
    "negotiate_provider_contract",
    "normalize_close_receipt",
    "normalize_provider_gateway",
    "public_error_for_internal",
]
