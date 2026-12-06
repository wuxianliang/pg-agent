#!/usr/bin/env python3
"""C1 narrow test: exact Lane C runner registration and comparator output shape."""
from __future__ import annotations

from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.comparator import compare_cell  # noqa: E402
from lane_c.inventory import CELL_ORDER, CELLS_BY_ID  # noqa: E402
from lane_c.observation_probes import C1_CELL_IDS, register_w5_runners, run_w5_03b3  # noqa: E402
from lane_c.registry import CellRunnerRegistry, validate_runner_observation_contract  # noqa: E402


def main(t) -> None:
    registry = CellRunnerRegistry()
    register_w5_runners(registry, {"run_id": "w5-c1-registration-shape"})
    expected_inventory_order = tuple(cell for cell in CELL_ORDER if cell.startswith("W5-03"))
    t.check(
        "exact_registration_order",
        "register_w5_runners registers exactly the ten C cells in inventory order",
        registry.registered_cell_ids() == expected_inventory_order == C1_CELL_IDS and len(registry.registered_cell_ids()) == 10,
        registered=list(registry.registered_cell_ids()),
        inventory=list(expected_inventory_order),
    )
    origins = registry.origins()
    t.check(
        "lane_origins",
        "all runner origins identify Lane C observation probes",
        set(origins) == set(C1_CELL_IDS) and len(set(origins.values())) == 1 and "lane_c/observation_probes.py" in next(iter(origins.values())),
        origins=origins,
    )
    contract = validate_runner_observation_contract()
    t.check(
        "static_runner_contract",
        "runner contract still forbids authoritative status/pass/fail and requires observation fields",
        contract["forbidden_fields"] == ["status", "pass", "fail"] and set(contract["required_fields_for_pass"]) == {"observation_kind", "evidence", "evidence_ref", "iterations", "variants"},
        contract=contract,
    )

    b3 = run_w5_03b3({"run_id": "w5-c1-registration-shape"})
    forbidden = {"status", "pass", "fail", "facts"}
    comparison = compare_cell(CELLS_BY_ID["W5-03b3-nested-lazy-inertia-boundary"], b3)
    t.check(
        "reference_comparator_shape",
        "reference nested-lazy cell is not_applicable rather than pass/missing and has no forbidden fields",
        b3["observation_kind"] == "not_applicable"
        and comparison.status == "not_applicable"
        and not forbidden & set(b3)
        and "not_applicable_reason" in b3,
        comparison_status=comparison.status,
        reason=comparison.reason,
        root_keys=sorted(b3),
    )
    required_root = {"observation_kind", "evidence", "evidence_ref", "iterations", "variants"}
    t.check(
        "reference_required_shape",
        "reference output retains required observation fields and explicit empty structured evidence",
        required_root <= set(b3) and set(b3["evidence"]) >= {"captured_pin_digest", "provider_state", "admission_decision"},
        evidence=b3["evidence"],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c1_registration_comparator", main))
