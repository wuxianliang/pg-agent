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
    ProviderOwner,
)
from v27.session.models import canonical_digest


class V24ModelGateway:
    """Execute V24 same-process captured model dispatches without embellishment.

    ``dispatch.operation`` is the capability captured by V24 DriverPort after
    prepare/claim.  This class never chooses a new attempt/effect/run identity,
    never opens a socket itself, and never treats an exception as evidence that
    a provider call was not sent.
    """

    def capabilities(self) -> ProviderCapabilities:
        return ProviderCapabilities(
            model=True,
            tool=False,
            process=False,
            wasm=False,
            interrupt=False,
            cleanup=True,
            subscribe=False,
            status=False,
            reconcile=False,
        )

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any]) -> ProviderOwner:
        return ProviderOwner(owner_key, fence, catalog)

    def send(self, owner: ProviderOwner, dispatch: GatewayDispatch) -> ExecutionResult:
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

    def interrupt(self, owner: ProviderOwner, request_key: str) -> InterruptReceipt:
        del owner, request_key
        return InterruptReceipt(False, "not_dispatched")

    def cleanup(self, owner: ProviderOwner) -> CleanupReceipt:
        del owner
        # DeepSeek-shaped V24 model calls hold no provider-side handle after
        # send returns.  Cleanup is therefore a trivial local no-op; this is
        # not a claim that an in-flight remote call can be interrupted.
        return CleanupReceipt("complete")

    def subscribe(self, owner: ProviderOwner):
        del owner
        return ()

    def status(self, owner: ProviderOwner, dispatch_identity) -> str:
        del owner, dispatch_identity
        return "unknown"

    def reconcile(self, owner: ProviderOwner, dispatch_identity, late_evidence) -> ExecutionResult:
        del owner, late_evidence
        attempt = getattr(dispatch_identity, "attempt_id", str(dispatch_identity))
        return ExecutionResult(
            "send_uncertain",
            digest=canonical_digest({"attempt_id": attempt}),
            cleanup="unknown",
            residual_debt={"reason": "reconcile_unsupported"},
        )

    def close(self, owner: ProviderOwner) -> None:
        del owner


__all__ = ["V24ModelGateway"]
