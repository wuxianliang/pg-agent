"""Cell runner registry used by the W5 gate orchestration skeleton.

Future Lane A/B/C integration modules may register exactly one runner per
authoritative cell.  A runner is a callable receiving the gate context mapping
and returning a JSON-object observation for Lane C's independent comparator.
Registration never implies pass; unregistered cells remain explicit missing.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from .inventory import CELL_ORDER, CELLS_BY_ID

Runner = Callable[[Mapping[str, Any]], Mapping[str, Any]]


class RunnerRegistryError(ValueError):
    pass


@dataclass(frozen=True)
class RunnerRegistration:
    cell_id: str
    runner: Runner
    origin: str


class CellRunnerRegistry:
    def __init__(self) -> None:
        self._registrations: dict[str, RunnerRegistration] = {}

    def register(self, cell_id: str, runner: Runner, *, origin: str) -> None:
        if cell_id not in CELLS_BY_ID:
            raise RunnerRegistryError(f"cannot register unknown authoritative cell {cell_id!r}")
        if not callable(runner):
            raise RunnerRegistryError(f"runner for {cell_id} is not callable")
        if not origin:
            raise RunnerRegistryError(f"runner for {cell_id} requires a nonempty origin")
        if cell_id in self._registrations:
            first = self._registrations[cell_id]
            raise RunnerRegistryError(f"duplicate runner for {cell_id}: {first.origin} then {origin}")
        self._registrations[cell_id] = RunnerRegistration(cell_id=cell_id, runner=runner, origin=origin)

    def get(self, cell_id: str) -> RunnerRegistration | None:
        return self._registrations.get(cell_id)

    def unregister(self, cell_id: str) -> None:
        self._registrations.pop(cell_id, None)

    def registered_cell_ids(self) -> tuple[str, ...]:
        return tuple(cell_id for cell_id in CELL_ORDER if cell_id in self._registrations)

    def missing_cell_ids(self) -> tuple[str, ...]:
        return tuple(cell_id for cell_id in CELL_ORDER if cell_id not in self._registrations)

    def origins(self) -> dict[str, str]:
        return {cell_id: registration.origin for cell_id, registration in self._registrations.items()}

    def as_facts(self) -> dict[str, Any]:
        return {
            "registered_cell_ids": list(self.registered_cell_ids()),
            "missing_cell_ids": list(self.missing_cell_ids()),
            "origins": self.origins(),
        }


def validate_runner_observation_contract() -> dict[str, Any]:
    """Return the machine-readable runner contract without executing anything."""
    return {
        "runner_signature": "runner(context: Mapping[str, Any]) -> Mapping[str, Any]",
        "required_observation_kind_values": ["observed_pass", "observed_violation", "probe_unbuildable", "not_applicable"],
        "forbidden_fields": ["status", "pass", "fail"],
        "required_fields_for_pass": ["observation_kind", "evidence", "evidence_ref", "iterations", "variants"],
        "infrastructure_error_semantics": "recorded in errors.infrastructure; never converted to pass",
        "integration_module_contract": "optional module exposes register_w5_runners(registry, context)",
    }
