"""Programmable socket-free fake model/provider gateway for N1."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Mapping

from v15.provider.errors import ProviderRejected, ProviderUncertain, detail
from v24.host.deepseek import AdapterFailure, DeepSeekAdapter

from v27.providers.base import (
    CleanupReceipt,
    ExecutionResult,
    GatewayDispatch,
    InterruptReceipt,
    ProviderCapabilities,
    ProviderContract,
    ProviderOwner,
    GatewayContext,
    validate_handle_binding,
)
from v27.providers.gateway import ProviderGatewayAdmission
from v27.session.models import canonical_digest


class FakeModelAdapter(DeepSeekAdapter):
    """DeepSeek-shaped serializer with a fully local programmable send/interpret."""

    def __init__(self, script: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...]):
        super().__init__(api_key="v27-local-fixture", timeout_s=1.0, transport=self)
        self.script = [dict(item) for item in script]
        self.send_calls: list[dict] = []
        self.interpret_calls = 0

    def post(self, url, body, headers, deadline):  # pragma: no cover - never used by send override
        raise AssertionError("fake transport must not be used")

    def send(self, prepared):
        self.send_calls.append(dict(prepared.body))
        if not self.script:
            raise AdapterFailure("script_exhausted")
        mode = self.script[0].get("send", "respond")
        if mode == "respond":
            return 200, b"{}", 1
        if mode == "reject":
            raise ProviderRejected(detail("rejected"))
        if mode == "uncertain":
            raise ProviderUncertain(detail("transport"))
        if mode == "oserror":
            raise OSError("scripted transport uncertainty")
        raise AdapterFailure("script_invalid")

    def interpret(self, prepared, status, raw, wall_ms):
        self.interpret_calls += 1
        if not self.script:
            raise AdapterFailure("script_exhausted")
        outcome = self.script.pop(0)
        usage = outcome.get("usage", {"tokens": 5, "wall_ms": wall_ms})
        kind = outcome.get("kind", "final")
        if kind == "final":
            text = outcome.get("text", "done")
            return {
                "class": "success",
                "result": {"final": {"text": text}, "usage": usage},
                "reply": None,
                "assistant_message": {"role": "assistant", "content": text, "reasoning_content": "fixture"},
                "tool_calls": None,
                "reason": None,
            }
        if kind == "interaction":
            payload = outcome.get("payload", {"prompt": "Continue?"})
            return {
                "class": "success",
                "result": {
                    "interaction": {
                        "schema_digest": "0" * 64,
                        "prompt_digest": "1" * 64,
                        "payload": payload,
                    },
                    "usage": usage,
                },
                "reply": None,
                "assistant_message": None,
                "tool_calls": None,
                "reason": None,
            }
        if kind == "plain":
            return {
                "class": "success",
                "result": {"text": outcome.get("text", "partial"), "usage": usage},
                "reply": None,
                "assistant_message": None,
                "tool_calls": None,
                "reason": None,
            }
        raise AdapterFailure("script_invalid")


def _validate_optional_context(context, identity=None, dispatch=None) -> None:
    if context is None:
        return
    if not isinstance(context, GatewayContext):
        raise ValueError("context_invalid")
    for handle in (*context.capabilities, *context.secrets):
        validate_handle_binding(handle, context)
    if identity is not None and context.identity != identity:
        raise ValueError("context_identity_mismatch")
    if dispatch is not None and dispatch.context is not None and dispatch.context != context:
        raise ValueError("context_identity_mismatch")



@dataclass
class _SendRecord:
    state: str
    outcome: Any
    status_index: int = 0


class FakeExecutorGateway:
    """Fully programmable in-memory executor gateway.

    The fake records dispatch identity and executes the captured same-process
    operation exactly when RuntimeWorker calls ``send``.  It never opens a
    network, database, journal, or provider socket.
    """

    def __init__(self, *, uncertain_statuses: list[str] | None = None,
                 cleanup_state: str = "complete", reconcile_supported: bool = True):
        self.uncertain_statuses = list(uncertain_statuses or ["unknown"])
        self.cleanup_state = cleanup_state
        self.reconcile_supported = reconcile_supported
        self.started: list[ProviderOwner] = []
        self.records: dict[str, _SendRecord] = {}
        self.send_count = 0
        self.interrupt_calls: list[str] = []
        self.cleanup_calls = 0
        self.cleanup_owner_keys: list[str] = []
        self.status_calls: list[str] = []
        self.reconcile_calls: list[str] = []
        self.closed: list[ProviderOwner] = []

    def capabilities(self) -> ProviderCapabilities:
        return self.contract().capabilities

    def contract(self) -> ProviderContract:
        capabilities = ProviderCapabilities(
            model=True, interrupt=True, cleanup=True, subscribe=True,
            status=True, reconcile=self.reconcile_supported,
        )
        lifecycle = ["start", "send", "interrupt", "cleanup", "subscribe", "status"]
        if self.reconcile_supported:
            lifecycle.append("reconcile")
        lifecycle.append("close")
        return ProviderContract(
            capabilities=capabilities,
            lifecycle=tuple(lifecycle),
            secret_policy="none_required",
            budget_enforcement="none",
            conformance_only=False,
        )

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any], *, context=None) -> ProviderOwner:
        _validate_optional_context(context)
        owner = ProviderOwner(owner_key, fence, catalog)
        self.started.append(owner)
        return owner

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch, *, context=None) -> ExecutionResult:
        _validate_optional_context(context, dispatch.identity, dispatch)
        self.send_count += 1
        outcome = dispatch.operation()
        external = getattr(outcome, "disposition", None)
        if external == "responded":
            disposition, state = "responded", "found"
        elif external == "known-not-sent":
            disposition, state = "known_not_sent", "known_not_sent"
        else:
            disposition = "send_uncertain"
            state = "unknown"
        self.records[dispatch.identity.attempt_id] = _SendRecord(state, outcome)
        return ExecutionResult(
            disposition=disposition,
            value=outcome,
            digest=canonical_digest(dispatch.identity.to_mapping()),
            wall_ms=max(0, int(getattr(outcome, "wall_ms", 0) or 0)),
            cleanup="complete" if disposition == "responded" else "unknown",
        )

    def interrupt(self, owner: ProviderOwner, request_key: str, *, context=None) -> InterruptReceipt:
        if owner.contract_digest is not None:
            ProviderGatewayAdmission.validate_optional_verb_context(owner, self.contract(), context)
        else:
            _validate_optional_context(context)
        self.interrupt_calls.append(request_key)
        return InterruptReceipt(True, "accepted")

    def cleanup(self, owner: ProviderOwner, *, context=None) -> CleanupReceipt:
        _validate_optional_context(context)
        self.cleanup_calls += 1
        self.cleanup_owner_keys.append(owner.owner_key)
        residual = {"owner": owner.owner_key} if self.cleanup_state != "complete" else None
        return CleanupReceipt(self.cleanup_state, residual)

    def subscribe(self, owner: ProviderOwner, *, context=None):
        if owner.contract_digest is not None:
            ProviderGatewayAdmission.validate_optional_verb_context(owner, self.contract(), context)
        else:
            _validate_optional_context(context)
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity, *, context=None) -> str:
        identity = dispatch_identity if hasattr(dispatch_identity, "attempt_id") else None
        _validate_optional_context(context, identity)
        attempt_id = dispatch_identity.attempt_id if hasattr(dispatch_identity, "attempt_id") else str(dispatch_identity)
        self.status_calls.append(attempt_id)
        record = self.records.get(attempt_id)
        if record is None:
            return "unknown"
        if record.state in {"found", "known_not_sent"}:
            return record.state
        if not self.uncertain_statuses:
            return "unknown"
        index = min(record.status_index, len(self.uncertain_statuses) - 1)
        value = self.uncertain_statuses[index]
        record.status_index += 1
        return value

    def reconcile(self, owner: ProviderOwner, dispatch_identity, late_evidence, *, context=None) -> ExecutionResult:
        identity = dispatch_identity if hasattr(dispatch_identity, "attempt_id") else None
        _validate_optional_context(context, identity)
        attempt_id = dispatch_identity.attempt_id if hasattr(dispatch_identity, "attempt_id") else str(dispatch_identity)
        self.reconcile_calls.append(attempt_id)
        record = self.records.get(attempt_id)
        if not self.reconcile_supported or record is None:
            return ExecutionResult("send_uncertain", cleanup="unknown", residual_debt={"reason": "reconcile_unavailable"})
        return ExecutionResult("responded", value=record.outcome, cleanup="complete")

    def close(self, owner: ProviderOwner, *, context=None) -> None:
        _validate_optional_context(context)
        self.closed.append(owner)


__all__ = ["FakeExecutorGateway", "FakeModelAdapter"]
