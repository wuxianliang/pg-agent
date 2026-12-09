"""Ordered terminal barrier: drain, recheck, stage, publish, teardown, successor."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field

TERMINAL_BARRIER_STATES = frozenset({"new", "publication_pending", "complete", "teardown_uncertain"})


@dataclass(frozen=True)
class TerminalBarrierResult:
    state: str
    steps: tuple[str, ...]
    delta: dict | None = None
    residual_debt: dict | None = None
    teardown_attempts: int = 0
    publication_attempts: int = 0

    @property
    def successor_allowed(self) -> bool:
        return self.state == "complete"


@dataclass
class _BarrierState:
    steps: list[str] = field(default_factory=list)
    delta: dict | None = None
    publication_attempts: int = 0
    teardown_attempts: int = 0
    complete: bool = False
    uncertain: bool = False
    residual_debt: dict | None = None


class TerminalCommitBarrier:
    """Process-local ordered barrier executor with transient teardown dedupe."""

    def __init__(self):
        self._states: dict[tuple[str, str, int], _BarrierState] = {}
        self._lock = threading.RLock()

    def run(self, *, session_id: str, run_id: str, binding_generation: int,
                drain_check, recheck, teardown) -> TerminalBarrierResult:
        # Serialize the whole transition.  Drain/recheck/publish/teardown are a
        # single process-local barrier protocol; concurrent callers must not
        # interleave attempts or infer completion from another in-flight call.
        with self._lock:
            key = (str(session_id), str(run_id), int(binding_generation))
            state = self._states.setdefault(key, _BarrierState())
            if state.complete:
                return self._result(state)
            if state.uncertain:
                return self._result(state)

            drained, residual = drain_check()
            if not drained:
                return TerminalBarrierResult("new", tuple(state.steps), residual_debt=residual)
            self._step(state, "drain")
            if residual:
                state.residual_debt = dict(residual)
            if not recheck():
                return TerminalBarrierResult("new", tuple(state.steps), residual_debt=state.residual_debt)
            self._step(state, "recheck")
            if state.delta is None:
                state.delta = {
                    "session_id": str(session_id), "run_id": str(run_id),
                    "binding_generation": int(binding_generation), "terminal": True,
                }
            self._step(state, "stage")
            try:
                # Publish exactly the same staged delta on every retry.
                publish = getattr(self, "publisher", None)
                state.publication_attempts += 1
                if publish is not None:
                    terminal_publish = getattr(publish, "publish_terminal_delta", None)
                    if callable(terminal_publish):
                        terminal_publish(state.delta)
                    else:
                        publish(state.delta)
            except Exception:
                return TerminalBarrierResult(
                    "publication_pending", tuple(state.steps), dict(state.delta), state.residual_debt,
                    state.teardown_attempts, state.publication_attempts,
                )
            self._step(state, "publish")

            state.teardown_attempts += 1
            try:
                cleanup = teardown()
            except Exception:
                cleanup = "uncertain"
            if cleanup != "complete":
                state.uncertain = True
                return TerminalBarrierResult(
                    "teardown_uncertain", tuple(state.steps), dict(state.delta), state.residual_debt,
                    state.teardown_attempts, state.publication_attempts,
                )
            self._step(state, "teardown")
            state.complete = True
            return self._result(state)

    @staticmethod
    def _step(state: _BarrierState, name: str) -> None:
        if name not in state.steps:
            state.steps.append(name)

    @staticmethod
    def _result(state: _BarrierState) -> TerminalBarrierResult:
        value = "complete" if state.complete else "teardown_uncertain" if state.uncertain else "new"
        return TerminalBarrierResult(
            value, tuple(state.steps), None if state.delta is None else dict(state.delta),
            state.residual_debt, state.teardown_attempts, state.publication_attempts,
        )
