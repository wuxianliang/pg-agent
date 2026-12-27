"""H2b-02: run a dispatch's listener children through claim/execute/settle.

The five listener modes are frozen in the Cordis writer; this coordinator only
decides *which* children run and when to stop, then delegates every durable
effect to the injected claim/settle callables (H2b-01 driver).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

MODES = frozenset({"emit", "parallel", "serial", "bail", "waterfall"})
_STOP_MODES = frozenset({"bail", "waterfall"})


class ListenerCoordinatorError(RuntimeError):
    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class ListenerEntry:
    ordinal: int
    effect_id: str
    key: str | None = None
    contract: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ListenerOutcome:
    ordinal: int
    effect_id: str
    disposition: str
    value: Any = None
    code: str | None = None


@dataclass
class ListenerRunResult:
    mode: str
    outcomes: list[ListenerOutcome] = field(default_factory=list)
    stopped: bool = False
    stop_reason: str | None = None
    debt_ids: list[str] = field(default_factory=list)


def plan_listeners(dispatch_input: Mapping[str, Any]) -> list[ListenerEntry]:
    if not isinstance(dispatch_input, Mapping):
        raise ListenerCoordinatorError("invalid_dispatch", "input must be an object")
    mode = dispatch_input.get("mode")
    if mode not in MODES:
        raise ListenerCoordinatorError("invalid_mode", str(mode))
    raw = dispatch_input.get("listeners", [])
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise ListenerCoordinatorError("invalid_listeners", "listeners must be a sequence")
    entries = []
    seen: set[int] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            raise ListenerCoordinatorError("invalid_listener", "entry must be an object")
        ordinal = item.get("ordinal")
        effect_id = item.get("effect_id")
        if type(ordinal) is not int or ordinal < 0:
            raise ListenerCoordinatorError("invalid_ordinal", str(ordinal))
        if type(effect_id) is not str or not effect_id:
            raise ListenerCoordinatorError("invalid_effect_id", str(effect_id))
        if ordinal in seen:
            raise ListenerCoordinatorError("duplicate_ordinal", str(ordinal))
        seen.add(ordinal)
        entries.append(ListenerEntry(ordinal=ordinal, effect_id=effect_id,
                                     key=item.get("key"), contract=dict(item.get("contract") or {})))
    entries.sort(key=lambda e: e.ordinal)
    return entries


class ListenerCoordinator:
    def __init__(self, *, claim: Callable[[str], Any], settle: Callable[[Any, Mapping[str, Any]], Any],
                 execute: Callable[[ListenerEntry, Any], Mapping[str, Any]],
                 record_debt: Callable[[ListenerEntry, str], str] | None = None) -> None:
        for name, value in (("claim", claim), ("settle", settle), ("execute", execute)):
            if not callable(value):
                raise ValueError(f"{name} must be callable")
        self._claim = claim
        self._settle = settle
        self._execute = execute
        self._record_debt = record_debt

    def run(self, dispatch_input: Mapping[str, Any]) -> ListenerRunResult:
        entries = plan_listeners(dispatch_input)
        mode = str(dispatch_input["mode"])
        result = ListenerRunResult(mode=mode)
        if mode == "emit" or not entries:
            return result
        previous: Any = None
        for entry in entries:
            token = self._claim(entry.effect_id)
            outcome = self._execute(entry, previous)
            if not isinstance(outcome, Mapping):
                raise ListenerCoordinatorError("invalid_outcome", "execute must return an object")
            disposition = outcome.get("disposition")
            if disposition not in ("ok", "error", "unknown"):
                raise ListenerCoordinatorError("invalid_disposition", str(disposition))
            value = outcome.get("value")
            code = outcome.get("code")
            self._settle(token, {"disposition": disposition, "value": value, "code": code})
            result.outcomes.append(ListenerOutcome(entry.ordinal, entry.effect_id, disposition, value, code))
            if disposition == "unknown" and self._record_debt is not None:
                result.debt_ids.append(self._record_debt(entry, "listener_unknown"))
            if disposition != "ok" and mode in _STOP_MODES:
                result.stopped = True
                result.stop_reason = f"{mode}_{disposition}"
                break
            if disposition == "ok":
                previous = value
        return result


__all__ = [
    "MODES",
    "ListenerCoordinatorError",
    "ListenerEntry",
    "ListenerOutcome",
    "ListenerRunResult",
    "plan_listeners",
    "ListenerCoordinator",
]
