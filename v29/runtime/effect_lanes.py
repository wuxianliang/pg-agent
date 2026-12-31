"""V29 G8-A per-effect settlement lane selection (G8 plan §D.2).

The worker may run up to three settlement lanes in one run.  Which lane an effect
uses is decided **before** the first projection and before ``gateway.send``, by a
resolver supplied by the trusted composition from the run's frozen pin.  The
resolver must not consult mutable inputs: model arguments, browser fields, effect
payloads or gateway replies are all forbidden inputs to the decision.

This module owns only the closed lane vocabulary, the resolver protocol and the
trusted resolvers.  ``v29/runtime/worker.py`` consumes them (the integrator owns
that change); nothing here writes authority, opens a socket or imports a driver.

Lane matrix (§D.2):

===============  ==============  ==================
composition      ``model_call``  ``tool_call``
===============  ==============  ==================
A1 offline       no resolver     no resolver
A4 smoke         ``v25_model``   refused
A3 joint         ``v25_model``   ``native_tool``
===============  ==============  ==================

``effect_lanes`` and the legacy ``harness_opt_in`` are mutually exclusive: the
lane resolver replaces that whole-run switch, so both may never be active.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Mapping, Protocol

EffectLane = Literal["legacy", "v25_model", "native_tool"]

EFFECT_LANES: frozenset[str] = frozenset({"legacy", "v25_model", "native_tool"})
MODEL_EFFECT_KIND = "model_call"
TOOL_EFFECT_KIND = "tool_call"


class EffectLaneError(RuntimeError):
    """No trusted lane exists for this effect; the worker must stop with zero send."""


class EffectLaneResolver(Protocol):
    """Trusted, pin-derived lane selection for one effect of one run."""

    def resolve(self, run_id: str, step: Any) -> EffectLane: ...


@dataclass(frozen=True)
class LanePins:
    """The frozen per-run lane configuration written into the run pin.

    ``None`` refuses that effect kind: the worker stops instead of guessing a
    lane, so a missing native tool contribution can never degrade to fake.
    """

    model: EffectLane = "v25_model"
    tool: EffectLane | None = "native_tool"

    def __post_init__(self) -> None:
        if self.model not in EFFECT_LANES:
            raise ValueError("model lane")
        if self.tool is not None and self.tool not in EFFECT_LANES:
            raise ValueError("tool lane")

    @classmethod
    def smoke(cls) -> "LanePins":
        """A4 live smoke: one tool-free model request, tools refused."""
        return cls(model="v25_model", tool=None)

    @classmethod
    def joint(cls) -> "LanePins":
        """A3 joint qualification: V25 model plus G10 native tools."""
        return cls(model="v25_model", tool="native_tool")


class PinnedEffectLaneResolver:
    """Resolve lanes from the frozen pin only.

    The mapping is copied at construction and is never re-read, so a later
    mutable change cannot move an in-flight run to another lane.  ``resolve``
    reads exactly two values: the pinned ``run_id`` and the claimed effect kind.
    """

    def __init__(self, pins: Mapping[str, LanePins]) -> None:
        frozen: dict[str, LanePins] = {}
        for run_id, pin in dict(pins).items():
            if not isinstance(run_id, str) or not run_id:
                raise ValueError("run_id")
            if not isinstance(pin, LanePins):
                raise ValueError("lane pins")
            frozen[run_id] = pin
        if not frozen:
            raise ValueError("no pinned runs")
        self._pins = frozen

    @property
    def pinned_run_ids(self) -> tuple[str, ...]:
        return tuple(sorted(self._pins))

    def resolve(self, run_id: str, step: Any) -> EffectLane:
        pin = self._pins.get(run_id) if isinstance(run_id, str) else None
        if pin is None:
            raise EffectLaneError("run_not_pinned")
        lane = _lane_for_kind(pin, getattr(step, "kind", None))
        if lane is None:
            raise EffectLaneError("lane_refused")
        return lane


class SmokeEffectLaneResolver:
    """A4 smoke composition: model effects only, every tool effect is refused."""

    def resolve(self, run_id: str, step: Any) -> EffectLane:
        kind = getattr(step, "kind", None)
        if kind == MODEL_EFFECT_KIND:
            return "v25_model"
        if kind == TOOL_EFFECT_KIND:
            raise EffectLaneError("tool_lane_refused")
        raise EffectLaneError("unsupported_effect_kind")


def _lane_for_kind(pin: LanePins, kind: Any) -> EffectLane | None:
    if kind == MODEL_EFFECT_KIND:
        return pin.model
    if kind == TOOL_EFFECT_KIND:
        return pin.tool
    raise EffectLaneError("unsupported_effect_kind")


def assert_opt_in_compatible(*, effect_lanes: Any, harness_opt_in: bool) -> None:
    """Reject the only illegal worker combination before any effect is claimed.

    The integrator calls this from ``RuntimeWorker.__init__``.  Keeping the
    predicate here means the two surfaces cannot drift apart.
    """
    if effect_lanes is not None and bool(harness_opt_in):
        raise ValueError("effect_lanes_harness_opt_in_conflict")


__all__ = [
    "EffectLane", "EFFECT_LANES", "MODEL_EFFECT_KIND", "TOOL_EFFECT_KIND",
    "EffectLaneError", "EffectLaneResolver", "LanePins",
    "PinnedEffectLaneResolver", "SmokeEffectLaneResolver", "assert_opt_in_compatible",
]
