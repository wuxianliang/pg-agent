"""Offline V25 executor-boundary conformance translator.

This module translates V25 permit/boundary/owner/outcome concepts into the
V27 provider gateway shape for fixtures only.  It is not a session daemon,
cross-process driver, PostgreSQL LedgerPort adapter, or production executor
binding.  DispatchPermit values are transient, single-use objects and are
never reconstructed from serialized recovery data.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v27.providers.base import (
    CleanupReceipt,
    DispatchIdentity,
    ExecutionResult,
    GatewayDispatch,
    InterruptReceipt,
    ProviderCapabilities,
    ProviderContract,
    ProviderOwner,
    GatewayContext,
    validate_handle_binding,
)
from v27.session.models import canonical_digest, freeze_json, thaw_json

V25_OUTCOMES = frozenset({"responded_ok", "responded_error", "uncertain", "known_not_sent"})
V25_RECORD_STATES = frozenset({"planned", "claimed", "boundary_committed", "dispatched", "receipted", "settled"})
V25_RECEIPT_SCHEMA = "v25-execution-receipt-conformance-v1"


class V25ConformanceError(ValueError):
    pass


class V25PermitNotRecoverable(V25ConformanceError):
    pass


def _validate_optional_context(context, identity=None, dispatch=None) -> None:
    if context is None:
        return
    if not isinstance(context, GatewayContext):
        raise V25ConformanceError("context_invalid")
    for handle in (*context.capabilities, *context.secrets):
        try:
            validate_handle_binding(handle, context)
        except ValueError as exc:
            raise V25ConformanceError(str(exc)) from exc
    if identity is not None and context.identity != identity:
        raise V25ConformanceError("context_identity_mismatch")
    if dispatch is not None and dispatch.context is not None and dispatch.context != context:
        raise V25ConformanceError("context_identity_mismatch")


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise V25ConformanceError(field)
    return value


def _bool(value: Any, field: str) -> bool:
    if type(value) is not bool:
        raise V25ConformanceError(field)
    return value


def _digest(value: Any, field: str) -> str:
    text = _text(value, field)
    if len(text) != 64 or any(ch not in "0123456789abcdef" for ch in text):
        raise V25ConformanceError(field)
    return text


def _json_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise V25ConformanceError(field)
    return freeze_json(value)


@dataclass(frozen=True)
class V25DispatchPermit:
    """Transient single-use permit object; never a recovery or wire token."""

    permit_id: str
    identity: DispatchIdentity
    boundary_id: str
    ticket_digest: str

    def __post_init__(self) -> None:
        _digest(self.permit_id, "permit_id")
        if not isinstance(self.identity, DispatchIdentity):
            raise V25ConformanceError("permit identity")
        _text(self.boundary_id, "boundary_id")
        _digest(self.ticket_digest, "ticket_digest")

    @property
    def serializable(self) -> bool:
        return False

    @property
    def same_process_only(self) -> bool:
        return True


class V25FixtureExecutor:
    """Scripted offline fixture records used by the conformance translator."""

    def __init__(self, records: Mapping[str, Mapping[str, Any]]):
        if not isinstance(records, Mapping):
            raise V25ConformanceError("fixture records")
        self.records = {str(key): _json_mapping(value, "fixture record") for key, value in records.items()}
        self.operation_calls = 0

    def record_for(self, attempt_id: str) -> Mapping[str, Any] | None:
        return self.records.get(str(attempt_id))

    def execute_operation(self, operation) -> Any:
        self.operation_calls += 1
        return operation()


def receipt_body_digest(receipt: Mapping[str, Any]) -> str:
    body = dict(thaw_json(freeze_json(receipt)))
    body.pop("receipt_digest", None)
    return canonical_digest(body)


def valid_v25_receipt(receipt: Any, identity: DispatchIdentity, outcome: str | None = None) -> bool:
    if not isinstance(receipt, Mapping):
        return False
    try:
        if receipt.get("schema_version") != V25_RECEIPT_SCHEMA:
            return False
        if receipt.get("attempt_id") != identity.attempt_id:
            return False
        if receipt.get("effect_id") != identity.effect_id or receipt.get("run_id") != identity.run_id:
            return False
        if outcome is not None and receipt.get("outcome") != outcome:
            return False
        if receipt.get("outcome") not in V25_OUTCOMES:
            return False
        expected = receipt_body_digest(receipt)
        return receipt.get("receipt_digest") == expected
    except (TypeError, ValueError):
        return False


def _evidence_matches_identity(evidence: Any, identity: DispatchIdentity) -> bool:
    if not isinstance(evidence, Mapping):
        return False
    return (
        evidence.get("attempt_id") == identity.attempt_id
        and evidence.get("effect_id") == identity.effect_id
        and evidence.get("run_id") == identity.run_id
        and evidence.get("canonical_payload_digest") == identity.canonical_payload_digest
    )


def _cleanup(record: Mapping[str, Any]) -> str:
    value = record.get("cleanup", "unknown")
    return value if value in {"complete", "pending", "unknown"} else "unknown"


def translate_v25_record(record: Mapping[str, Any], identity: DispatchIdentity) -> ExecutionResult:
    outcome = record.get("outcome")
    if outcome not in V25_OUTCOMES:
        outcome = "uncertain"
    cleanup = _cleanup(record)
    digest = canonical_digest(identity.to_mapping())
    value = {"v25_outcome": outcome, "attempt_id": identity.attempt_id}
    receipt_valid = valid_v25_receipt(record.get("receipt"), identity, outcome)
    if outcome in {"responded_ok", "responded_error"} and receipt_valid:
        return ExecutionResult("responded", value=value, digest=digest, cleanup=cleanup,
                               residual_debt=None if cleanup == "complete" else {"reason": "cleanup_" + cleanup})
    if outcome == "known_not_sent" and receipt_valid and record.get("negative_evidence") is True:
        return ExecutionResult("known_not_sent", value=value, digest=digest, cleanup=cleanup,
                               residual_debt=None if cleanup == "complete" else {"reason": "cleanup_" + cleanup})
    if outcome in {"responded_ok", "responded_error"}:
        reason = "receipt_missing_or_invalid"
    elif outcome == "known_not_sent":
        reason = "known_not_sent_without_negative_evidence_or_receipt"
    else:
        reason = "uncertain"
    return ExecutionResult(
        "send_uncertain",
        value=value,
        digest=digest,
        cleanup="unknown" if cleanup == "complete" else cleanup,
        residual_debt={"reason": reason, "automatic_retry": False},
    )


class V25ExecutorGateway:
    """V25 boundary translator constrained to offline conformance fixtures."""

    def __init__(self, fixture: V25FixtureExecutor):
        if not isinstance(fixture, V25FixtureExecutor):
            raise V25ConformanceError("fixture executor")
        self.fixture = fixture
        self._permits: dict[str, V25DispatchPermit] = {}
        self._permit_owners: dict[str, str] = {}
        self._consumed_permit_ids: set[str] = set()
        self.send_count = 0

    def capabilities(self) -> ProviderCapabilities:
        return self.contract().capabilities

    def contract(self) -> ProviderContract:
        return ProviderContract(
            capabilities=ProviderCapabilities(
                process=True,
                cleanup=True,
                status=True,
                reconcile=True,
                conformance_only=True,
            ),
            lifecycle=("start", "send", "cleanup", "status", "reconcile", "close"),
            secret_policy="none_required",
            budget_enforcement="none",
            conformance_only=True,
        )

    def issue_permit(self, identity: DispatchIdentity, *, boundary_id: str, ticket_digest: str) -> V25DispatchPermit:
        material = {
            "attempt_id": identity.attempt_id,
            "boundary_id": _text(boundary_id, "boundary_id"),
            "ticket_digest": _digest(ticket_digest, "ticket_digest"),
        }
        return V25DispatchPermit(canonical_digest(material), identity, material["boundary_id"], material["ticket_digest"])

    def rebuild_permit(self, serialized: Mapping[str, Any]) -> V25DispatchPermit:
        del serialized
        raise V25PermitNotRecoverable("permit_not_recoverable")

    @staticmethod
    def _validate_owner_fence(owner: ProviderOwner, identity: DispatchIdentity) -> None:
        fence = owner.fence
        if fence.get("run_id") != identity.run_id or fence.get("driver_epoch") != identity.driver_epoch:
            raise V25ConformanceError("fence_identity_mismatch")

    def bind_permit(self, owner: ProviderOwner, permit: V25DispatchPermit) -> None:
        if not isinstance(owner, ProviderOwner) or not isinstance(permit, V25DispatchPermit):
            raise V25ConformanceError("permit binding")
        if permit.permit_id in self._consumed_permit_ids:
            raise V25ConformanceError("permit_consumed")
        self._validate_owner_fence(owner, permit.identity)
        bound_owner = self._permit_owners.setdefault(permit.permit_id, owner.owner_key)
        if bound_owner != owner.owner_key:
            raise V25ConformanceError("permit_owner_mismatch")
        self._permits[owner.owner_key] = permit

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any], *, context=None) -> ProviderOwner:
        _validate_optional_context(context)
        return ProviderOwner(owner_key, fence, catalog)

    def _validated_permit(self, owner: ProviderOwner, identity: DispatchIdentity) -> V25DispatchPermit:
        permit = self._permits.get(owner.owner_key)
        if permit is None:
            raise V25ConformanceError("permit_missing")
        if permit.permit_id in self._consumed_permit_ids:
            raise V25ConformanceError("permit_consumed")
        if permit.identity != identity:
            raise V25ConformanceError("permit_identity_mismatch")
        return permit

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch, *, context=None) -> ExecutionResult:
        _validate_optional_context(context, dispatch.identity, dispatch)
        permit = self._validated_permit(owner, dispatch.identity)
        self._validate_owner_fence(owner, dispatch.identity)
        record = self.fixture.record_for(dispatch.identity.attempt_id)
        if record is None or record.get("boundary_committed") is not True:
            raise V25ConformanceError("committed_boundary_missing")
        if record.get("boundary_id") is not None and record.get("boundary_id") != permit.boundary_id:
            raise V25ConformanceError("boundary_identity_mismatch")
        self._consumed_permit_ids.add(permit.permit_id)
        self.send_count += 1
        try:
            self.fixture.execute_operation(dispatch.operation)
        except Exception:
            return ExecutionResult(
                "send_uncertain",
                value={"v25_outcome": "uncertain", "attempt_id": dispatch.identity.attempt_id},
                digest=canonical_digest(dispatch.identity.to_mapping()),
                cleanup="unknown",
                residual_debt={"reason": "operation_uncertain", "automatic_retry": False},
            )
        return translate_v25_record(record, dispatch.identity)

    def interrupt(self, owner: ProviderOwner, request_key: str, *, context=None) -> InterruptReceipt:
        _validate_optional_context(context)
        del owner, request_key
        return InterruptReceipt(False, "not_dispatched")

    def cleanup(self, owner: ProviderOwner, *, context=None) -> CleanupReceipt:
        _validate_optional_context(context)
        del owner
        return CleanupReceipt("complete")

    def subscribe(self, owner: ProviderOwner, *, context=None):
        _validate_optional_context(context)
        del owner
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity, *, context=None) -> str:
        identity = dispatch_identity if isinstance(dispatch_identity, DispatchIdentity) else None
        _validate_optional_context(context, identity)
        del owner
        identity = dispatch_identity if isinstance(dispatch_identity, DispatchIdentity) else None
        if identity is None:
            return "unknown"
        record = self.fixture.record_for(identity.attempt_id)
        if record is None:
            return "unknown"
        outcome = record.get("outcome")
        receipt = record.get("receipt")
        if outcome in {"responded_ok", "responded_error"} and valid_v25_receipt(receipt, identity, outcome):
            return "found"
        if outcome == "known_not_sent" and record.get("negative_evidence") is True:
            return "known_not_sent"
        if outcome in V25_OUTCOMES:
            return "unknown"
        if record.get("state") in {"planned", "claimed", "boundary_committed", "dispatched"}:
            return "pending"
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity, late_evidence, *, context=None) -> ExecutionResult:
        identity = dispatch_identity if isinstance(dispatch_identity, DispatchIdentity) else None
        _validate_optional_context(context, identity)
        del owner
        if not isinstance(dispatch_identity, DispatchIdentity):
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "identity_unknown", "automatic_retry": False})
        record = self.fixture.record_for(dispatch_identity.attempt_id)
        if record is None:
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "record_unknown", "automatic_retry": False})
        if not _evidence_matches_identity(late_evidence, dispatch_identity):
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "late_evidence_identity_mismatch", "automatic_retry": False})
        outcome = record.get("outcome") if record.get("outcome") in V25_OUTCOMES else "uncertain"
        if not valid_v25_receipt(record.get("receipt"), dispatch_identity, outcome):
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "receipt_invalid", "automatic_retry": False})
        return translate_v25_record(record, dispatch_identity)

    def close(self, owner: ProviderOwner, *, context=None) -> None:
        _validate_optional_context(context)
        self._permits.pop(owner.owner_key, None)


__all__ = [
    "V25_OUTCOMES",
    "V25_RECEIPT_SCHEMA",
    "V25_RECORD_STATES",
    "V25ConformanceError",
    "V25DispatchPermit",
    "V25ExecutorGateway",
    "V25FixtureExecutor",
    "V25PermitNotRecoverable",
    "receipt_body_digest",
    "translate_v25_record",
    "valid_v25_receipt",
]
