"""Transport-neutral provider/executor gateway types for V27.

These values describe the injected executor boundary only.  They contain no
network, database, SQL, journal, or durable authority objects.
"""
from __future__ import annotations

import threading
import weakref
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping

from v27.session.models import canonical_digest, freeze_json

EXECUTION_DISPOSITIONS = frozenset({"responded", "known_not_sent", "send_uncertain"})
STATUS_VALUES = frozenset({"found", "known_not_sent", "pending", "unknown"})
CLEANUP_STATES = frozenset({"complete", "pending", "unknown"})

PROVIDER_CONTRACT_SCHEMA_VERSION = "v27-provider-contract/v1"
PROVIDER_CONTRACT_VERSION = 1
PROVIDER_BUDGET_SCHEMA_VERSION = "v27-provider-budget/v1"
GATEWAY_CONTEXT_SCHEMA_VERSION = "v27-gateway-context/v1"
PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION = "v27-provider-handle-audience/v1"
PROVIDER_LIFECYCLE_STEPS = frozenset({
    "start", "send", "interrupt", "cleanup", "subscribe", "status", "reconcile", "close",
})
CAPABILITY_KINDS = frozenset({"model", "tool", "process", "wasm"})
SECRET_POLICIES = frozenset({"none_required", "handles_required", "legacy_external"})
BUDGET_ENFORCEMENT_MODES = frozenset({"hard", "advisory", "none"})
ADMISSION_BUDGET_ENFORCEMENT_MODES = frozenset({"advisory", "none"})


def _check_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(field)
    return value


def _check_bool(value: Any, field: str) -> bool:
    if type(value) is not bool:
        raise ValueError(field)
    return value


def _check_int(value: Any, field: str, *, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(field)
    return value


def _check_optional_positive_int(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if type(value) is not int or value <= 0:
        raise ValueError(field)
    return value


def _check_digest(value: Any, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64 or value != value.lower():
        raise ValueError(field)
    try:
        int(value, 16)
    except ValueError as exc:
        raise ValueError(field) from exc
    return value


def _check_optional_digest(value: Any, field: str) -> str | None:
    if value is None:
        return None
    return _check_digest(value, field)


def _frozen_string_tuple(value: Any, field: str) -> tuple[str, ...]:
    if not isinstance(value, (tuple, list)) or isinstance(value, (str, bytes)):
        raise ValueError(field)
    result = tuple(value)
    if len(set(result)) != len(result):
        raise ValueError(field)
    for item in result:
        _check_text(item, field)
    return result


def _not_serializable(instance: Any) -> None:
    raise TypeError(f"{type(instance).__name__} is not serializable authority")


def expected_capability_audience_digest(contract_digest: str, kind: str) -> str:
    _check_digest(contract_digest, "provider contract digest")
    if kind not in CAPABILITY_KINDS:
        raise ValueError("capability kind")
    return canonical_digest({
        "schema_version": PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION,
        "handle_class": "capability",
        "contract_digest": contract_digest,
        "kind": kind,
    })


def expected_secret_audience_digest(contract_digest: str) -> str:
    _check_digest(contract_digest, "provider contract digest")
    return canonical_digest({
        "schema_version": PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION,
        "handle_class": "secret",
        "contract_digest": contract_digest,
    })


_HANDLE_PROVENANCE_LOCK = threading.RLock()
_HANDLE_PROVENANCE_REFS: dict[int, weakref.ReferenceType] = {}


def _register_handle_provenance(handle: "CapabilityHandle | SecretHandle") -> None:
    key = id(handle)

    def drop(ref, *, key=key):
        with _HANDLE_PROVENANCE_LOCK:
            if _HANDLE_PROVENANCE_REFS.get(key) is ref:
                del _HANDLE_PROVENANCE_REFS[key]

    ref = weakref.ref(handle, drop)
    with _HANDLE_PROVENANCE_LOCK:
        _HANDLE_PROVENANCE_REFS[key] = ref


def _has_handle_provenance(handle: "CapabilityHandle | SecretHandle") -> bool:
    with _HANDLE_PROVENANCE_LOCK:
        ref = _HANDLE_PROVENANCE_REFS.get(id(handle))
        return ref is not None and ref() is handle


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

    def __post_init__(self) -> None:
        for name in ("model", "tool", "process", "wasm", "interrupt", "cleanup", "subscribe", "status", "reconcile", "conformance_only"):
            _check_bool(getattr(self, name), f"capability {name}")

    def to_mapping(self) -> dict[str, bool]:
        return {
            "model": self.model,
            "tool": self.tool,
            "process": self.process,
            "wasm": self.wasm,
            "interrupt": self.interrupt,
            "cleanup": self.cleanup,
            "subscribe": self.subscribe,
            "status": self.status,
            "reconcile": self.reconcile,
            "conformance_only": self.conformance_only,
        }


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
class ProviderContract:
    capabilities: ProviderCapabilities
    lifecycle: tuple[str, ...]
    secret_policy: str
    budget_enforcement: str
    conformance_only: bool
    schema_version: str = PROVIDER_CONTRACT_SCHEMA_VERSION
    contract_version: int = PROVIDER_CONTRACT_VERSION
    context_schema: str = GATEWAY_CONTEXT_SCHEMA_VERSION
    budget_schema: str = PROVIDER_BUDGET_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.capabilities, ProviderCapabilities):
            raise ValueError("provider contract capabilities")
        if self.schema_version != PROVIDER_CONTRACT_SCHEMA_VERSION:
            raise ValueError("provider contract schema")
        if type(self.contract_version) is not int or self.contract_version != PROVIDER_CONTRACT_VERSION:
            raise ValueError("provider contract version")
        if self.context_schema != GATEWAY_CONTEXT_SCHEMA_VERSION:
            raise ValueError("provider context schema")
        if self.budget_schema != PROVIDER_BUDGET_SCHEMA_VERSION:
            raise ValueError("provider budget schema")
        lifecycle = _frozen_string_tuple(self.lifecycle, "provider lifecycle")
        if any(step not in PROVIDER_LIFECYCLE_STEPS for step in lifecycle):
            raise ValueError("provider lifecycle")
        object.__setattr__(self, "lifecycle", lifecycle)
        if self.secret_policy not in SECRET_POLICIES:
            raise ValueError("provider secret policy")
        if self.budget_enforcement not in BUDGET_ENFORCEMENT_MODES:
            raise ValueError("provider budget enforcement")
        _check_bool(self.conformance_only, "provider conformance_only")
        if self.conformance_only != self.capabilities.conformance_only:
            raise ValueError("provider conformance consistency")
        for name in ("interrupt", "cleanup", "subscribe", "status", "reconcile"):
            if getattr(self.capabilities, name) != (name in lifecycle):
                raise ValueError("provider lifecycle consistency")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "contract_version": self.contract_version,
            "capabilities": self.capabilities.to_mapping(),
            "lifecycle": list(self.lifecycle),
            "context_schema": self.context_schema,
            "budget_schema": self.budget_schema,
            "secret_policy": self.secret_policy,
            "budget_enforcement": self.budget_enforcement,
            "conformance_only": self.conformance_only,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_mapping())


@dataclass(frozen=True)
class ProviderBudget:
    status_query_budget: int
    cleanup_ms: int
    wall_ms: int | None = None
    token_budget: int | None = None
    input_bytes: int | None = None
    output_bytes: int | None = None
    max_inflight: int = 1
    side_effect_retries: int = 0
    schema_version: str = PROVIDER_BUDGET_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != PROVIDER_BUDGET_SCHEMA_VERSION:
            raise ValueError("provider budget schema")
        _check_optional_positive_int(self.wall_ms, "wall_ms")
        _check_optional_positive_int(self.token_budget, "token_budget")
        _check_optional_positive_int(self.input_bytes, "input_bytes")
        _check_optional_positive_int(self.output_bytes, "output_bytes")
        _check_int(self.status_query_budget, "status_query_budget")
        _check_int(self.cleanup_ms, "cleanup_ms")
        if self.max_inflight != 1 or type(self.max_inflight) is not int:
            raise ValueError("max_inflight")
        if self.side_effect_retries != 0 or type(self.side_effect_retries) is not int:
            raise ValueError("side_effect_retries")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "wall_ms": self.wall_ms,
            "token_budget": self.token_budget,
            "input_bytes": self.input_bytes,
            "output_bytes": self.output_bytes,
            "status_query_budget": self.status_query_budget,
            "cleanup_ms": self.cleanup_ms,
            "max_inflight": self.max_inflight,
            "side_effect_retries": self.side_effect_retries,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_mapping())


@dataclass(frozen=True)
class CapabilityHandle:
    handle_id: str
    kind: str
    principal_ref: str
    session_id: str
    run_id: str
    binding_generation: int
    effect_id: str
    attempt_id: str
    incarnation_id: str
    audience_digest: str | None
    expires_at_ms: int | None
    budget_digest: str

    def __post_init__(self) -> None:
        _check_digest(self.handle_id, "capability handle_id")
        if self.kind not in CAPABILITY_KINDS:
            raise ValueError("capability kind")
        _check_text(self.principal_ref, "capability principal_ref")
        _check_text(self.session_id, "capability session_id")
        _check_text(self.run_id, "capability run_id")
        _check_int(self.binding_generation, "capability binding_generation", minimum=1)
        _check_text(self.effect_id, "capability effect_id")
        _check_text(self.attempt_id, "capability attempt_id")
        _check_text(self.incarnation_id, "capability incarnation_id")
        _check_optional_digest(self.audience_digest, "capability audience_digest")
        if self.expires_at_ms is not None:
            _check_int(self.expires_at_ms, "capability expires_at_ms")
        _check_digest(self.budget_digest, "capability budget_digest")

    @property
    def same_process_only(self) -> bool:
        return True

    @property
    def serializable(self) -> bool:
        return False

    def __reduce__(self):
        _not_serializable(self)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


@dataclass(frozen=True)
class SecretHandle:
    handle_id: str
    secret_ref_digest: str
    audience_digest: str
    principal_ref: str
    session_id: str
    run_id: str
    binding_generation: int
    effect_id: str
    attempt_id: str
    incarnation_id: str
    expires_at_ms: int | None

    def __post_init__(self) -> None:
        _check_digest(self.handle_id, "secret handle_id")
        _check_digest(self.secret_ref_digest, "secret_ref_digest")
        _check_digest(self.audience_digest, "secret audience_digest")
        _check_text(self.principal_ref, "secret principal_ref")
        _check_text(self.session_id, "secret session_id")
        _check_text(self.run_id, "secret run_id")
        _check_int(self.binding_generation, "secret binding_generation", minimum=1)
        _check_text(self.effect_id, "secret effect_id")
        _check_text(self.attempt_id, "secret attempt_id")
        _check_text(self.incarnation_id, "secret incarnation_id")
        if self.expires_at_ms is not None:
            _check_int(self.expires_at_ms, "secret expires_at_ms")

    @property
    def same_process_only(self) -> bool:
        return True

    @property
    def serializable(self) -> bool:
        return False

    def __reduce__(self):
        _not_serializable(self)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


def issue_capability_handle(**fields) -> CapabilityHandle:
    handle = CapabilityHandle(**fields)
    _register_handle_provenance(handle)
    return handle


def issue_secret_handle(**fields) -> SecretHandle:
    handle = SecretHandle(**fields)
    _register_handle_provenance(handle)
    return handle


@dataclass(frozen=True)
class GatewayContext:
    principal_ref: str
    session_id: str
    run_id: str
    binding_generation: int
    incarnation_id: str
    registration_seq: int
    identity: DispatchIdentity
    attempt_sequence: int
    fence_digest: str
    catalog_digest: str
    budget_digest: str
    budget: ProviderBudget
    capabilities: tuple[CapabilityHandle, ...] = ()
    secrets: tuple[SecretHandle, ...] = ()
    schema_version: str = GATEWAY_CONTEXT_SCHEMA_VERSION
    contract_version: int = PROVIDER_CONTRACT_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != GATEWAY_CONTEXT_SCHEMA_VERSION:
            raise ValueError("gateway context schema")
        if type(self.contract_version) is not int or self.contract_version != PROVIDER_CONTRACT_VERSION:
            raise ValueError("gateway context contract version")
        _check_text(self.principal_ref, "context principal_ref")
        _check_text(self.session_id, "context session_id")
        _check_text(self.run_id, "context run_id")
        _check_int(self.binding_generation, "context binding_generation", minimum=1)
        _check_text(self.incarnation_id, "context incarnation_id")
        _check_int(self.registration_seq, "context registration_seq", minimum=1)
        if not isinstance(self.identity, DispatchIdentity):
            raise ValueError("context identity")
        _check_int(self.attempt_sequence, "context attempt_sequence", minimum=1)
        _check_digest(self.fence_digest, "context fence_digest")
        _check_digest(self.catalog_digest, "context catalog_digest")
        _check_digest(self.budget_digest, "context budget_digest")
        if not isinstance(self.budget, ProviderBudget):
            raise ValueError("context budget")
        if not isinstance(self.capabilities, (tuple, list)) or isinstance(self.capabilities, (str, bytes)):
            raise ValueError("context capabilities")
        if not isinstance(self.secrets, (tuple, list)) or isinstance(self.secrets, (str, bytes)):
            raise ValueError("context secrets")
        capabilities = tuple(self.capabilities)
        secrets = tuple(self.secrets)
        if any(not isinstance(handle, CapabilityHandle) for handle in capabilities):
            raise ValueError("context capabilities")
        if any(not isinstance(handle, SecretHandle) for handle in secrets):
            raise ValueError("context secrets")
        capability_ids = tuple(handle.handle_id for handle in capabilities)
        secret_ids = tuple(handle.handle_id for handle in secrets)
        if len(set(capability_ids)) != len(capability_ids):
            raise ValueError("capability_handle_invalid")
        if len(set(secret_ids)) != len(secret_ids):
            raise ValueError("secret_handle_invalid")
        if set(capability_ids) & set(secret_ids):
            raise ValueError("capability_handle_invalid")
        object.__setattr__(self, "capabilities", capabilities)
        object.__setattr__(self, "secrets", secrets)

    @property
    def same_process_only(self) -> bool:
        return True

    @property
    def serializable(self) -> bool:
        return False

    def __reduce__(self):
        _not_serializable(self)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self

    def to_mapping(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "contract_version": self.contract_version,
            "principal_ref": self.principal_ref,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "binding_generation": self.binding_generation,
            "incarnation_id": self.incarnation_id,
            "registration_seq": self.registration_seq,
            "identity": self.identity.to_mapping(),
            "attempt_sequence": self.attempt_sequence,
            "fence_digest": self.fence_digest,
            "catalog_digest": self.catalog_digest,
            "budget_digest": self.budget_digest,
            "budget": self.budget.to_mapping(),
            "capabilities": [handle.handle_id for handle in self.capabilities],
            "secrets": [handle.handle_id for handle in self.secrets],
            "same_process_only": True,
            "serializable": False,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_mapping())


@dataclass(frozen=True)
class DispatchAdmission:
    principal_ref: str
    runtime_profile: str
    catalog_digest: str
    budget_view: ProviderBudget | None
    budget_source: str
    budget_enforcement: str
    contract_profile: str

    def __post_init__(self) -> None:
        _check_text(self.principal_ref, "admission principal_ref")
        _check_text(self.runtime_profile, "admission runtime_profile")
        _check_digest(self.catalog_digest, "admission catalog_digest")
        if self.budget_view is not None and not isinstance(self.budget_view, ProviderBudget):
            raise ValueError("admission budget_view")
        _check_text(self.budget_source, "admission budget_source")
        if self.budget_enforcement not in ADMISSION_BUDGET_ENFORCEMENT_MODES:
            raise ValueError("admission budget enforcement")
        _check_text(self.contract_profile, "admission contract_profile")

    def to_mapping(self) -> dict[str, Any]:
        return {
            "principal_ref": self.principal_ref,
            "runtime_profile": self.runtime_profile,
            "catalog_digest": self.catalog_digest,
            "budget_view": None if self.budget_view is None else self.budget_view.to_mapping(),
            "budget_source": self.budget_source,
            "budget_enforcement": self.budget_enforcement,
            "contract_profile": self.contract_profile,
        }

    @property
    def digest(self) -> str:
        return canonical_digest(self.to_mapping())


def validate_dispatch_context(dispatch: "GatewayDispatch") -> bool:
    if dispatch.context is None:
        raise ValueError("context_missing")
    if dispatch.context.identity != dispatch.identity:
        raise ValueError("context_identity_mismatch")
    return True


def validate_handle_binding(
    handle: CapabilityHandle | SecretHandle,
    context: GatewayContext,
    *,
    now_ms: int | None = None,
    expected_audience_digest: str | None = None,
) -> bool:
    if not isinstance(handle, (CapabilityHandle, SecretHandle)):
        raise ValueError("capability_handle_invalid")
    if not isinstance(context, GatewayContext):
        raise ValueError("context_missing")
    error = "secret_handle_invalid" if isinstance(handle, SecretHandle) else "capability_handle_invalid"
    if (
        handle.principal_ref != context.principal_ref
        or handle.session_id != context.session_id
        or handle.run_id != context.run_id
        or handle.binding_generation != context.binding_generation
        or handle.effect_id != context.identity.effect_id
        or handle.attempt_id != context.identity.attempt_id
        or handle.incarnation_id != context.incarnation_id
    ):
        raise ValueError(error)
    if isinstance(handle, CapabilityHandle) and handle.budget_digest != context.budget_digest:
        raise ValueError(error)
    try:
        expected = None if expected_audience_digest is None else _check_digest(
            expected_audience_digest, "expected audience_digest",
        )
    except ValueError as exc:
        raise ValueError(error) from exc
    if expected is None or handle.audience_digest != expected:
        raise ValueError(error)
    if now_ms is not None:
        try:
            _check_int(now_ms, "now_ms")
        except ValueError as exc:
            raise ValueError(error) from exc
    if handle.expires_at_ms is not None and (now_ms is None or handle.expires_at_ms <= now_ms):
        raise ValueError(error)
    if not _has_handle_provenance(handle):
        raise ValueError("handle_not_recoverable")
    return True


@dataclass(frozen=True)
class GatewayDispatch:
    """Same-process captured dispatch plus its immutable identity."""

    identity: DispatchIdentity
    operation: Callable[[], Any]
    context: GatewayContext | None = None

    @property
    def same_process_only(self) -> bool:
        return True

    @property
    def serializable(self) -> bool:
        return False

    def __post_init__(self) -> None:
        if not callable(self.operation):
            raise ValueError("dispatch operation")
        if self.context is not None and not isinstance(self.context, GatewayContext):
            raise ValueError("dispatch context")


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
    contract_digest: str | None = None
    catalog_digest: str | None = None
    incarnation_id: str | None = None
    fence_digest: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.owner_key, str) or not self.owner_key:
            raise ValueError("owner key")
        object.__setattr__(self, "fence", freeze_json(self.fence))
        object.__setattr__(self, "catalog", freeze_json(self.catalog))
        _check_optional_digest(self.contract_digest, "owner contract_digest")
        _check_optional_digest(self.catalog_digest, "owner catalog_digest")
        if self.incarnation_id is not None:
            _check_text(self.incarnation_id, "owner incarnation_id")
        _check_optional_digest(self.fence_digest, "owner fence_digest")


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
    "ADMISSION_BUDGET_ENFORCEMENT_MODES",
    "BUDGET_ENFORCEMENT_MODES",
    "CAPABILITY_KINDS",
    "CLEANUP_STATES",
    "EXECUTION_DISPOSITIONS",
    "GATEWAY_CONTEXT_SCHEMA_VERSION",
    "PROVIDER_BUDGET_SCHEMA_VERSION",
    "PROVIDER_CONTRACT_SCHEMA_VERSION",
    "PROVIDER_CONTRACT_VERSION",
    "PROVIDER_HANDLE_AUDIENCE_SCHEMA_VERSION",
    "PROVIDER_LIFECYCLE_STEPS",
    "SECRET_POLICIES",
    "STATUS_VALUES",
    "CapabilityHandle",
    "CleanupReceipt",
    "DispatchAdmission",
    "DispatchIdentity",
    "ExecutionResult",
    "GatewayContext",
    "GatewayDispatch",
    "InterruptReceipt",
    "ProviderBudget",
    "ProviderCapabilities",
    "ProviderContract",
    "ProviderEvent",
    "ProviderOwner",
    "SecretHandle",
    "expected_capability_audience_digest",
    "expected_secret_audience_digest",
    "issue_capability_handle",
    "issue_secret_handle",
    "validate_dispatch_context",
    "validate_handle_binding",
]
