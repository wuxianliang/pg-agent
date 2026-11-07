"""Shared session-service value types and backend protocol."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Protocol


@dataclass(frozen=True)
class StartResult:
    run_id: str
    scope_id: str | None = None
    realm: str | None = None
    binding: dict[str, Any] = field(default_factory=dict)
    run: dict[str, Any] | None = None


@dataclass(frozen=True)
class StepResult:
    progress: bool = False
    dispatch: Callable[[], Any] | None = None
    token: Any = None
    idle: bool = True
    # None means unknown, never "debt cleared". Both False are an explicit
    # backend assertion that its authoritative journal indexes are empty.
    pending_work: bool | None = None
    recovery_has_more: bool | None = None


@dataclass(frozen=True)
class Observation:
    run: dict[str, Any]
    effects: tuple[dict[str, Any], ...] = ()
    # Continue bounded discovery/refresh after the run leaves the step roster.
    pending: bool = False


@dataclass(frozen=True)
class DispatchOutcome:
    """Transport-neutral exec result; backend owns interpretation/settlement.

    An exception alone cannot prove that a request was never sent. Backends
    may return their own outcome type with a more precise disposition.
    """
    value: Any = None
    error: BaseException | None = None
    wall_ms: int = 0
    disposition: str = "responded"

    def __post_init__(self):
        if self.disposition not in ("responded", "known-not-sent", "send-uncertain"):
            raise ValueError("dispatch disposition")
        if (self.disposition == "responded") != (self.error is None):
            raise ValueError("dispatch error/disposition mismatch")


class DriverBackend(Protocol):
    def recover(self, session: dict, binding: dict) -> dict | None:
        ...

    def step(self, scope_id: str, *, allow_dispatch: bool = True) -> StepResult:
        """One phase; False forbids ALL fresh/recovered external dispatch."""
        ...

    def complete(self, scope_id: str, token: Any, outcome: Any) -> StepResult:
        ...

    def observe(self, run_id: str) -> Observation:
        ...

    def journal_debt_scopes(self) -> set[str]:
        ...

    def rehydrate(self, scope_id: str, realm: str, toolset: str) -> None:
        ...

    def close(self) -> None:
        ...


class SessionBackend(Protocol):
    """The only runtime surface the transport-neutral service needs.

    The S0 UI adapter implements this with AgentRuntime.  Tests may use a
    scripted fake.  The service never passes session_id to v24.start; the
    backend only uses it for host-side scope/key bookkeeping.
    """

    def recover(self, session: dict, binding: dict) -> dict | None:
        ...

    def wait_check(self, run_id: str, registration_generation: int,
                   epoch_no: int, after_event_seq: int) -> dict:
        ...

    def start(self, *, session_id: str, message: str, toolset: str | None,
              budget: dict, run_key: str, workspace_root: str | None,
              model: str | None, seed: list[dict] | None = None,
              binding: dict | None = None) -> StartResult:
        ...

    def poll(self, run_id: str, after_revision: int = 0) -> dict:
        ...

    def cancel(self, run_id: str, request_key: str, *, generation: int) -> dict:
        ...

    def steer(self, run_id: str, message: str, generation: int,
              request_key: str) -> dict:
        ...

    def respond(self, run_id: str, interaction_id: str, response: dict,
                generation: int, request_key: str) -> dict:
        ...
