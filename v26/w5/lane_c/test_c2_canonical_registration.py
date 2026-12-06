#!/usr/bin/env python3
"""C2 narrow test: canonical module identity, exact registration, interface errors."""
from __future__ import annotations

import importlib
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.gate import discover_integration_inputs  # noqa: E402
from lane_c.inventory import CELL_ORDER, CELLS_BY_ID  # noqa: E402
from lane_c.registry import CellRunnerRegistry  # noqa: E402


def main(t) -> None:
    import lane_c.gate as narrow_gate
    canonical_gate = importlib.import_module("v26.w5.lane_c.gate")
    t.check("canonical_gate_identity", "narrow and canonical gate imports resolve to one module object", narrow_gate is canonical_gate)
    import lane_c.observation_probes as narrow_probes
    canonical_probes = importlib.import_module("v26.w5.lane_c.observation_probes")
    t.check("canonical_probe_identity", "narrow and canonical observation-probe imports resolve to one module object", narrow_probes is canonical_probes)

    canonical_control = importlib.import_module("v26.w5.lane_a.control")
    canonical_pq = importlib.import_module("v26.w5.lane_a.pq_ctypes")
    canonical_race = importlib.import_module("v26.w5.lane_b.race_drivers")
    dependency_identity = (
        canonical_probes.W5Scratch is canonical_control.W5Scratch
        and canonical_probes.parse_json_text is canonical_pq.parse_json_text
        and canonical_probes.sample_wait_edge is canonical_race.sample_wait_edge
        and sys.modules.get("v26.w5.lane_a.control") is canonical_control
        and sys.modules.get("v26.w5.lane_a.pq_ctypes") is canonical_pq
        and sys.modules.get("v26.w5.lane_b.race_drivers") is canonical_race
        and ("lane_a.control" not in sys.modules or sys.modules["lane_a.control"] is canonical_control)
        and ("lane_a.pq_ctypes" not in sys.modules or sys.modules["lane_a.pq_ctypes"] is canonical_pq)
        and ("lane_b.race_drivers" not in sys.modules or sys.modules["lane_b.race_drivers"] is canonical_race)
    )
    t.check(
        "canonical_dependency_identity",
        "observation probes use canonical Lane A/B dependency module identities without duplicate top-level copies",
        dependency_identity,
        control_module=canonical_probes.W5Scratch.__module__,
        pq_module=canonical_probes.parse_json_text.__module__,
        race_module=canonical_probes.sample_wait_edge.__module__,
        duplicate_modules=[name for name in ("lane_a.control", "lane_a.pq_ctypes", "lane_b.race_drivers") if name in sys.modules],
    )

    repo_root = Path(__file__).resolve().parents[3]
    w5_dir = repo_root / "v26" / "w5"
    registry = CellRunnerRegistry()
    inputs, schema_errors, infrastructure_errors = discover_integration_inputs(
        w5_dir,
        registry,
        {"run_id": "w5-c2-registration-discovery", "repo_root": repo_root, "w5_dir": w5_dir, "register_connection": lambda conn: None},
    )
    t.check("exact_34_inventory_order", "all 34 authoritative cells are registered exactly once in inventory order", registry.registered_cell_ids() == tuple(CELL_ORDER), registered=list(registry.registered_cell_ids()))
    expected = {"A": 14, "B": 10, "C": 10}
    lanes = {cell: CELLS_BY_ID[cell].lane for cell in registry.registered_cell_ids()}
    counts = {lane: sum(1 for value in lanes.values() if value == lane) for lane in expected}
    t.check("correct_lane_counts", "registered cells have correct authoritative lanes", counts == expected, counts=counts, expected=expected)
    statuses = {row.name: row.status for row in inputs}
    t.check("canonical_discovery_green_interface", "canonical discovery registers lane modules without schema/infrastructure errors", not schema_errors and not infrastructure_errors and statuses.get("lane_a") == statuses.get("lane_b") == statuses.get("lane_c_observation_probes") == "registered", statuses=statuses, schema_errors=schema_errors, infrastructure_errors=infrastructure_errors)

    lane_a_module = importlib.import_module("v26.w5.lane_a.gate_runners")
    original = lane_a_module.register_w5_runners
    try:
        lane_a_module.register_w5_runners = None
        bad_registry = CellRunnerRegistry()
        bad_inputs, bad_schema, bad_infra = discover_integration_inputs(w5_dir, bad_registry, {"run_id": "w5-c2-interface-error"})
        row = next(row for row in bad_inputs if row.name == "lane_a")
        t.check("interface_error_not_pass", "missing register interface remains schema/interface error, never pass", row.status == "interface_error" and bool(bad_schema), status=row.status, schema_errors=bad_schema)

        def raising_register(registry, context):
            raise RuntimeError("synthetic registration infrastructure failure")

        lane_a_module.register_w5_runners = raising_register
        infra_registry = CellRunnerRegistry()
        infra_inputs, infra_schema, infra_errors = discover_integration_inputs(w5_dir, infra_registry, {"run_id": "w5-c2-infra-error"})
        row = next(row for row in infra_inputs if row.name == "lane_a")
        t.check("infrastructure_error_not_pass", "registration exception remains infrastructure error, never pass", row.status == "infrastructure_error" and bool(infra_errors), status=row.status, infrastructure_errors=infra_errors, schema_errors=infra_schema)
    finally:
        lane_a_module.register_w5_runners = original


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c2_canonical_registration", main))
