"""R2-04: opt-in routing between the legacy provider gateway and Harness S1."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v29.runtime.gateway import (
    ExecutionResult,
    GatewayDispatch,
    ProviderCapabilities,
    ProviderOwner,
)

HARNESS_KIND = "tool_call"


@dataclass(frozen=True)
class RoutedOwner:
    owner_key: str
    fence: Mapping[str, Any]
    catalog: Mapping[str, Any]
    model: ProviderOwner
    tool: ProviderOwner | None


class RoutingGateway:
    """Route S1 tool_call to Harness and everything else to the legacy gateway.

    ``enabled=False`` is a byte-for-byte pass-through to the legacy gateway;
    enabling it requires an explicit ``tool_gateway``.
    """

    def __init__(self, model_gateway: Any, tool_gateway: Any = None, *, enabled: bool = False) -> None:
        if model_gateway is None:
            raise ValueError("model_gateway is required")
        if enabled and tool_gateway is None:
            raise ValueError("enabled routing requires a tool_gateway")
        self.model_gateway = model_gateway
        self.tool_gateway = tool_gateway
        self.enabled = bool(enabled)

    def capabilities(self) -> ProviderCapabilities:
        base = self.model_gateway.capabilities()
        if not self.enabled or self.tool_gateway is None:
            return base
        tool = self.tool_gateway.capabilities()
        return ProviderCapabilities(
            model=base.model, tool=True, process=False, wasm=base.wasm or tool.wasm,
            interrupt=base.interrupt, cleanup=True, subscribe=base.subscribe,
            status=base.status and tool.status, reconcile=base.reconcile and tool.reconcile,
        )

    def start(self, owner_key: str, fence: Mapping[str, Any], catalog: Mapping[str, Any]) -> Any:
        model = self.model_gateway.start(owner_key, fence, catalog)
        if not self.enabled or self.tool_gateway is None:
            return model
        tool = self.tool_gateway.start(owner_key, fence, catalog)
        return RoutedOwner(owner_key=owner_key, fence=dict(fence or {}),
                           catalog=dict(catalog or {}), model=model, tool=tool)

    def send(self, owner: Any, dispatch: GatewayDispatch) -> ExecutionResult:
        if dispatch.kind == HARNESS_KIND and self.enabled and self.tool_gateway is not None:
            if not isinstance(owner, RoutedOwner) or owner.tool is None:
                return ExecutionResult("responded_error", error={"code": "owner_mismatch"}, cleanup="complete")
            return self.tool_gateway.send(owner.tool, dispatch)
        if isinstance(owner, RoutedOwner):
            return self.model_gateway.send(owner.model, dispatch)
        return self.model_gateway.send(owner, dispatch)

    def close(self, owner: Any) -> None:
        if isinstance(owner, RoutedOwner):
            try:
                self.model_gateway.close(owner.model)
            finally:
                if owner.tool is not None and self.tool_gateway is not None:
                    self.tool_gateway.close(owner.tool)
            return
        self.model_gateway.close(owner)

    def status(self, owner: Any, dispatch_identity: Mapping[str, Any]) -> Any:
        if isinstance(owner, RoutedOwner):
            return self.model_gateway.status(owner.model, dispatch_identity)
        return self.model_gateway.status(owner, dispatch_identity)

    def reconcile(self, owner: Any, dispatch_identity: Mapping[str, Any], late_evidence: Any) -> Any:
        if isinstance(owner, RoutedOwner):
            return self.model_gateway.reconcile(owner.model, dispatch_identity, late_evidence)
        return self.model_gateway.reconcile(owner, dispatch_identity, late_evidence)

    def cleanup(self, owner: Any) -> Any:
        if isinstance(owner, RoutedOwner):
            result = self.model_gateway.cleanup(owner.model)
            if owner.tool is not None and self.tool_gateway is not None:
                self.tool_gateway.cleanup(owner.tool)
            return result
        return self.model_gateway.cleanup(owner)

    def interrupt(self, owner: Any, request: Any) -> Any:
        if isinstance(owner, RoutedOwner):
            return self.model_gateway.interrupt(owner.model, request)
        return self.model_gateway.interrupt(owner, request)


__all__ = ["HARNESS_KIND", "RoutedOwner", "RoutingGateway"]
