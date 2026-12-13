"""Offline V26 executor-contract conformance translator.

The V26 adapter in this milestone is a contract/negative-fixture surface only.
It translates the five V26 outcomes and validates receipt/identity/fence
shape; it does not wire production V26, write receipts, spawn wasm/processes,
or act as a cross-process DriverPort.
"""
from __future__ import annotations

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

V26_OUTCOMES = frozenset({"succeeded", "not_sent", "attempt_failed", "aborted", "unknown"})
V26_RECEIPT_SCHEMA = "v26-execution-receipt-conformance-v1"


class V26ConformanceError(ValueError):
    pass


def _validate_optional_context(context, identity=None, dispatch=None) -> None:
    if context is None:
        return
    if not isinstance(context, GatewayContext):
        raise V26ConformanceError("context_invalid")
    for handle in (*context.capabilities, *context.secrets):
        try:
            validate_handle_binding(handle, context)
        except ValueError as exc:
            raise V26ConformanceError(str(exc)) from exc
    if identity is not None and context.identity != identity:
        raise V26ConformanceError("context_identity_mismatch")
    if dispatch is not None and dispatch.context is not None and dispatch.context != context:
        raise V26ConformanceError("context_identity_mismatch")


def _text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise V26ConformanceError(field)
    return value


def _json_mapping(value: Any, field: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise V26ConformanceError(field)
    return freeze_json(value)


def _cleanup(record: Mapping[str, Any]) -> str:
    value = record.get("cleanup", "unknown")
    return value if value in {"complete", "pending", "unknown"} else "unknown"


class V26FixtureExecutor:
    """Scripted offline five-outcome fixture records."""

    def __init__(self, records: Mapping[str, Mapping[str, Any]]):
        if not isinstance(records, Mapping):
            raise V26ConformanceError("fixture records")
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


def valid_v26_receipt(receipt: Any, identity: DispatchIdentity, outcome: str | None = None) -> bool:
    if not isinstance(receipt, Mapping):
        return False
    try:
        if receipt.get("schema_version") != V26_RECEIPT_SCHEMA:
            return False
        if receipt.get("attempt_id") != identity.attempt_id:
            return False
        if receipt.get("effect_id") != identity.effect_id or receipt.get("run_id") != identity.run_id:
            return False
        if receipt.get("input_hash") != identity.canonical_payload_digest:
            return False
        if outcome is not None and receipt.get("outcome") != outcome:
            return False
        if receipt.get("outcome") not in V26_OUTCOMES:
            return False
        return receipt.get("receipt_digest") == receipt_body_digest(receipt)
    except (TypeError, ValueError):
        return False


def evidence_matches_identity(evidence: Any, identity: DispatchIdentity) -> bool:
    if not isinstance(evidence, Mapping):
        return False
    return (
        evidence.get("attempt_id") == identity.attempt_id
        and evidence.get("effect_id") == identity.effect_id
        and evidence.get("run_id") == identity.run_id
        and evidence.get("input_hash") == identity.canonical_payload_digest
    )


def translate_v26_record(record: Mapping[str, Any], identity: DispatchIdentity) -> ExecutionResult:
    outcome = record.get("outcome")
    if outcome not in V26_OUTCOMES:
        outcome = "unknown"
    cleanup = _cleanup(record)
    digest = canonical_digest(identity.to_mapping())
    value = {"v26_outcome": outcome, "attempt_id": identity.attempt_id}
    valid_receipt = valid_v26_receipt(record.get("receipt"), identity, outcome)
    if outcome in {"succeeded", "attempt_failed"} and valid_receipt:
        return ExecutionResult("responded", value=value, digest=digest, cleanup=cleanup,
                               residual_debt=None if cleanup == "complete" else {"reason": "cleanup_" + cleanup})
    if outcome == "not_sent" and valid_receipt and record.get("negative_evidence") is True:
        return ExecutionResult("known_not_sent", value=value, digest=digest, cleanup=cleanup,
                               residual_debt=None if cleanup == "complete" else {"reason": "cleanup_" + cleanup})
    if outcome == "not_sent":
        reason = "not_sent_without_negative_evidence_or_receipt"
    elif outcome in {"succeeded", "attempt_failed"}:
        reason = "receipt_missing_or_invalid"
    elif outcome == "aborted":
        reason = "abort_does_not_prove_external_outcome"
    else:
        reason = "unknown"
    return ExecutionResult(
        "send_uncertain",
        value=value,
        digest=digest,
        cleanup="unknown" if cleanup == "complete" else cleanup,
        residual_debt={"reason": reason, "automatic_retry": False},
    )


class V26ExecutorGateway:
    """V26 five-outcome contract translator backed only by fixtures."""

    def __init__(self, fixture: V26FixtureExecutor):
        if not isinstance(fixture, V26FixtureExecutor):
            raise V26ConformanceError("fixture executor")
        self.fixture = fixture
        self.send_count = 0

    def capabilities(self) -> ProviderCapabilities:
        return self.contract().capabilities

    def contract(self) -> ProviderContract:
        return ProviderContract(
            capabilities=ProviderCapabilities(
                process=True,
                wasm=True,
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

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any], *, context=None) -> ProviderOwner:
        _validate_optional_context(context)
        return ProviderOwner(owner_key, fence, catalog)

    @staticmethod
    def _validate_fence(owner: ProviderOwner, identity: DispatchIdentity) -> None:
        fence = owner.fence
        if fence.get("run_id") != identity.run_id or fence.get("driver_epoch") != identity.driver_epoch:
            raise V26ConformanceError("fence_identity_mismatch")

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch, *, context=None) -> ExecutionResult:
        _validate_optional_context(context, dispatch.identity, dispatch)
        self._validate_fence(owner, dispatch.identity)
        record = self.fixture.record_for(dispatch.identity.attempt_id)
        if record is None:
            record = freeze_json({"outcome": "unknown", "cleanup": "unknown"})
        self.send_count += 1
        try:
            self.fixture.execute_operation(dispatch.operation)
        except Exception:
            return ExecutionResult(
                "send_uncertain",
                value={"v26_outcome": "unknown", "attempt_id": dispatch.identity.attempt_id},
                digest=canonical_digest(dispatch.identity.to_mapping()),
                cleanup="unknown",
                residual_debt={"reason": "operation_uncertain", "automatic_retry": False},
            )
        return translate_v26_record(record, dispatch.identity)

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
        if not isinstance(dispatch_identity, DispatchIdentity):
            return "unknown"
        record = self.fixture.record_for(dispatch_identity.attempt_id)
        if record is None:
            return "unknown"
        outcome = record.get("outcome")
        receipt_valid = valid_v26_receipt(record.get("receipt"), dispatch_identity, outcome)
        if outcome in {"succeeded", "attempt_failed"} and receipt_valid:
            return "found"
        if outcome == "not_sent" and receipt_valid and record.get("negative_evidence") is True:
            return "known_not_sent"
        if outcome in V26_OUTCOMES:
            return "unknown"
        if record.get("intent_committed") is True:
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
        if not evidence_matches_identity(late_evidence, dispatch_identity):
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "late_evidence_identity_mismatch", "automatic_retry": False})
        outcome = record.get("outcome") if record.get("outcome") in V26_OUTCOMES else "unknown"
        if outcome in {"succeeded", "not_sent", "attempt_failed"} and not valid_v26_receipt(
            record.get("receipt"), dispatch_identity, outcome,
        ):
            return ExecutionResult("send_uncertain", cleanup="unknown",
                                   residual_debt={"reason": "receipt_invalid", "automatic_retry": False})
        return translate_v26_record(record, dispatch_identity)

    def close(self, owner: ProviderOwner, *, context=None) -> None:
        _validate_optional_context(context)
        del owner


__all__ = [
    "V26_OUTCOMES",
    "V26_RECEIPT_SCHEMA",
    "V26ConformanceError",
    "V26ExecutorGateway",
    "V26FixtureExecutor",
    "evidence_matches_identity",
    "receipt_body_digest",
    "translate_v26_record",
    "valid_v26_receipt",
]
