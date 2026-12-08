"""Pure InputRouter contract for V27.

The router performs admission/routing only.  Its output is never a state
transition and never a substitute for the V24 durable receipt.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from v27.session.models import FrozenMap, freeze_json, thaw_json

ROUTER_OUTPUTS = frozenset({"start", "follow_up", "steer", "waiting_respond", "refuse"})
ROUTER_REQUEST_KINDS = frozenset({"ordinary", "steer", "respond"})


@dataclass(frozen=True)
class RouterRequest:
    """Normalized user input after a transport adapter has made JSON shapes explicit."""

    kind: str
    request_key: str
    input: Mapping[str, Any] | None = None
    instruction: str | None = None
    response: Mapping[str, Any] | None = None
    interaction_id: str | None = None
    successor_input: Mapping[str, Any] | None = None
    successor_budget: Mapping[str, Any] | None = None

    def __post_init__(self) -> None:
        if self.kind not in ROUTER_REQUEST_KINDS or not isinstance(self.request_key, str) or not self.request_key:
            raise ValueError("router request")
        for field in ("input", "response", "successor_input", "successor_budget"):
            value = getattr(self, field)
            if value is not None:
                if not isinstance(value, Mapping):
                    raise ValueError(field)
                object.__setattr__(self, field, freeze_json(value))


@dataclass(frozen=True)
class RouterPolicy:
    """Immutable deterministic local policy supplied by the composition adapter."""

    successor_input: Mapping[str, Any] | None = None
    successor_budget: Mapping[str, Any] | None = None
    terminal_instruction: str | None = None

    def __post_init__(self) -> None:
        for field in ("successor_input", "successor_budget"):
            value = getattr(self, field)
            if value is not None:
                if not isinstance(value, Mapping):
                    raise ValueError(field)
                object.__setattr__(self, field, freeze_json(value))
        if self.terminal_instruction is not None and (
            not isinstance(self.terminal_instruction, str) or not self.terminal_instruction
        ):
            raise ValueError("terminal_instruction")


@dataclass(frozen=True)
class RouteDecision:
    output: str
    request_key: str
    canonical_request: Mapping[str, Any] | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        if self.output not in ROUTER_OUTPUTS:
            raise ValueError("route output")
        if self.canonical_request is not None:
            object.__setattr__(self, "canonical_request", freeze_json(self.canonical_request))
        if (self.output == "refuse") != (self.reason is not None):
            raise ValueError("refusal reason")


def _refuse(request: RouterRequest, reason: str) -> RouteDecision:
    return RouteDecision("refuse", request.request_key, None, reason)


def _snapshot_value(snapshot: Mapping[str, Any], key: str) -> Any:
    return snapshot.get(key)


def _successor_parts(request: RouterRequest, policy: RouterPolicy) -> tuple[FrozenMap | None, FrozenMap | None]:
    successor_input = request.successor_input if request.successor_input is not None else policy.successor_input
    successor_budget = request.successor_budget if request.successor_budget is not None else policy.successor_budget
    return successor_input, successor_budget


def _steer_payload(
    snapshot: Mapping[str, Any],
    instruction: str,
    successor_input: FrozenMap,
    successor_budget: FrozenMap,
) -> dict[str, Any]:
    return {
        "session_id": _snapshot_value(snapshot, "session_id"),
        "instruction": instruction,
        "expected_run_id": _snapshot_value(snapshot, "run_id"),
        "expected_generation": _snapshot_value(snapshot, "generation"),
        "successor_input": thaw_json(successor_input),
        "successor_budget": thaw_json(successor_budget),
    }


def route_input(
    authoritative_snapshot: Mapping[str, Any],
    normalized_request: RouterRequest,
    local_policy: RouterPolicy | None = None,
) -> RouteDecision:
    """Route using an authoritative snapshot; never mutate or persist anything.

    Frozen rules: waiting ordinary input becomes respond; blocked_unknown
    refuses new steer; terminal input is a complete steer request, not a direct
    successor start; every core steer carries explicit successor candidates.
    """
    if not isinstance(authoritative_snapshot, Mapping):
        raise ValueError("authoritative snapshot")
    if not isinstance(normalized_request, RouterRequest):
        raise ValueError("normalized request")
    policy = local_policy or RouterPolicy()
    if not isinstance(policy, RouterPolicy):
        raise ValueError("local policy")

    snapshot = freeze_json(authoritative_snapshot)
    request = normalized_request
    state = snapshot.get("state")
    session_id = snapshot.get("session_id")
    run_id = snapshot.get("run_id")
    generation = snapshot.get("generation")
    if not isinstance(session_id, str) or not session_id:
        return _refuse(request, "invalid_args")

    waiting = snapshot.get("waiting_interaction")
    waiting_id = waiting.get("interaction_id") if isinstance(waiting, FrozenMap) else None
    if state == "waiting" and isinstance(waiting_id, str) and waiting_id:
        if request.kind == "steer":
            return _refuse(request, "interaction_pending")
        if request.kind == "respond" and request.interaction_id != waiting_id:
            return _refuse(request, "interaction_mismatch")
        response = request.response if request.response is not None else request.input
        if response is None:
            return _refuse(request, "invalid_args")
        payload = {
            "session_id": session_id,
            "interaction_id": waiting_id,
            "response": thaw_json(response),
            "expected_run_id": run_id,
            "expected_generation": generation,
        }
        return RouteDecision("waiting_respond", request.request_key, payload)

    blocked_unknown = state == "blocked_unknown" or snapshot.get("blocked_unknown") is True
    if blocked_unknown and request.kind in {"ordinary", "steer"}:
        return _refuse(request, "blocked_unknown")

    if state in {"missing", "none"} or run_id is None:
        if request.kind != "ordinary" or request.input is None:
            return _refuse(request, "invalid_args")
        return RouteDecision("start", request.request_key, {"input": thaw_json(request.input)})

    if state == "terminal":
        if request.kind not in {"ordinary", "steer"}:
            return _refuse(request, "invalid_args")
        successor_input, successor_budget = _successor_parts(request, policy)
        instruction = request.instruction or policy.terminal_instruction
        if successor_input is None or successor_budget is None or not instruction:
            return _refuse(request, "successor_template_required")
        return RouteDecision(
            "steer",
            request.request_key,
            _steer_payload(snapshot, instruction, successor_input, successor_budget),
        )

    if state != "active":
        return _refuse(request, "invalid_args")
    if request.kind == "ordinary":
        if request.input is None:
            return _refuse(request, "invalid_args")
        return RouteDecision("follow_up", request.request_key, {"input": thaw_json(request.input)})
    if request.kind == "respond":
        return _refuse(request, "interaction_mismatch")

    successor_input, successor_budget = _successor_parts(request, policy)
    if not request.instruction or successor_input is None or successor_budget is None:
        return _refuse(request, "successor_template_required")
    return RouteDecision(
        "steer",
        request.request_key,
        _steer_payload(snapshot, request.instruction, successor_input, successor_budget),
    )


__all__ = [
    "ROUTER_OUTPUTS",
    "ROUTER_REQUEST_KINDS",
    "RouteDecision",
    "RouterPolicy",
    "RouterRequest",
    "route_input",
]
