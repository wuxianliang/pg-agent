"""V24 model executor gateway.

This adapter is deliberately small: V24's model adapter can build, send and
interpret a model call, but it has no reliable interrupt, status, reconcile or
subscription surface.  The gateway therefore reports those capabilities as
absent and preserves uncertainty as debt instead of retrying side effects.
"""
from __future__ import annotations

from typing import Any, Mapping

from v15.provider.errors import ProviderRejected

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
from v27.session.models import canonical_digest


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



class V24ModelGateway:
    """Execute V24 same-process captured model dispatches without embellishment.

    ``dispatch.operation`` is the capability captured by V24 DriverPort after
    prepare/claim.  This class never chooses a new attempt/effect/run identity,
    never opens a socket itself, and never treats an exception as evidence that
    a provider call was not sent.
    """

    def capabilities(self) -> ProviderCapabilities:
        return self.contract().capabilities

    def contract(self) -> ProviderContract:
        return ProviderContract(
            capabilities=ProviderCapabilities(
                model=True,
                tool=False,
                process=False,
                wasm=False,
                interrupt=False,
                cleanup=True,
                subscribe=False,
                status=False,
                reconcile=False,
            ),
            lifecycle=("start", "send", "cleanup", "close"),
            secret_policy="legacy_external",
            budget_enforcement="none",
            conformance_only=False,
        )

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any], *, context=None) -> ProviderOwner:
        _validate_optional_context(context)
        return ProviderOwner(owner_key, fence, catalog)

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch, *, context=None) -> ExecutionResult:
        _validate_optional_context(context, dispatch.identity, dispatch)
        del owner  # The captured dispatch already carries its V24 identity.
        try:
            outcome = dispatch.operation()
        except ProviderRejected as exc:
            return ExecutionResult(
                "known_not_sent",
                value={"reason": str(exc)},
                digest=canonical_digest(dispatch.identity.to_mapping()),
                cleanup="complete",
            )
        except Exception as exc:
            return ExecutionResult(
                "send_uncertain",
                value={"error_type": type(exc).__name__},
                digest=canonical_digest(dispatch.identity.to_mapping()),
                cleanup="unknown",
                residual_debt={"reason": "send_uncertain", "reconcile": "unsupported"},
            )

        disposition = getattr(outcome, "disposition", None)
        wall_ms = max(0, int(getattr(outcome, "wall_ms", 0) or 0))
        digest = canonical_digest(dispatch.identity.to_mapping())
        if disposition == "responded":
            return ExecutionResult("responded", value=outcome, digest=digest,
                                   wall_ms=wall_ms, cleanup="complete")
        if disposition == "known-not-sent":
            return ExecutionResult("known_not_sent", value=outcome, digest=digest,
                                   wall_ms=wall_ms, cleanup="complete")
        return ExecutionResult(
            "send_uncertain",
            value=outcome,
            digest=digest,
            wall_ms=wall_ms,
            cleanup="unknown",
            residual_debt={"reason": "send_uncertain", "reconcile": "unsupported"},
        )

    def interrupt(self, owner: ProviderOwner, request_key: str, *, context=None) -> InterruptReceipt:
        _validate_optional_context(context)
        del owner, request_key
        return InterruptReceipt(False, "not_dispatched")

    def cleanup(self, owner: ProviderOwner, *, context=None) -> CleanupReceipt:
        _validate_optional_context(context)
        del owner
        # DeepSeek-shaped V24 model calls hold no provider-side handle after
        # send returns.  Cleanup is therefore a trivial local no-op; this is
        # not a claim that an in-flight remote call can be interrupted.
        return CleanupReceipt("complete")

    def subscribe(self, owner: ProviderOwner, *, context=None):
        _validate_optional_context(context)
        del owner
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity, *, context=None) -> str:
        identity = dispatch_identity if hasattr(dispatch_identity, "attempt_id") else None
        _validate_optional_context(context, identity)
        del owner, dispatch_identity
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity, late_evidence, *, context=None) -> ExecutionResult:
        identity = dispatch_identity if hasattr(dispatch_identity, "attempt_id") else None
        _validate_optional_context(context, identity)
        del owner, late_evidence
        attempt = getattr(dispatch_identity, "attempt_id", str(dispatch_identity))
        return ExecutionResult(
            "send_uncertain",
            digest=canonical_digest({"attempt_id": attempt}),
            cleanup="unknown",
            residual_debt={"reason": "reconcile_unsupported"},
        )

    def close(self, owner: ProviderOwner, *, context=None) -> None:
        _validate_optional_context(context)
        del owner


__all__ = ["V24ModelGateway"]
