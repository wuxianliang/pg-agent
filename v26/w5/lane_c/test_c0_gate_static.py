#!/usr/bin/env python3
"""C0 narrow test: static gate-orchestration accounting without a gate run.

NON_AUTHORITATIVE_NARROW_TEST — this script validates pins and constructs the
summary purely in memory.  It does not execute ``v26/w5/run_checks.py``, start a
database, or write authoritative evidence/handoff files.
"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_c.comparator import compare_many  # noqa: E402
from lane_c.gate import build_summary_document, discover_integration_inputs, execute_registered_runners, validate_frozen_preflight  # noqa: E402
from lane_c.inventory import GATE_CELLS  # noqa: E402
from lane_c.registry import CellRunnerRegistry  # noqa: E402
from lane_c.schema import validate_summary_document  # noqa: E402


def main() -> int:
    print("NON_AUTHORITATIVE_NARROW_TEST")
    repo_root = Path(__file__).resolve().parents[3]
    preflight = validate_frozen_preflight(repo_root)
    assert preflight.ok, preflight.errors

    with tempfile.TemporaryDirectory(prefix="w5-c0-static-gate-test-") as tmp:
        fake_root = Path(tmp)
        fake_w5 = fake_root / "v26" / "w5"
        fake_w5.mkdir(parents=True)
        registry = CellRunnerRegistry()
        context = {
            "run_id": "w5-c0-static-test",
            "repo_root": fake_root,
            "w5_dir": fake_w5,
            "w4_pins": dict(preflight.w4_pins),
            "preflight": preflight.preflight,
            "input_manifest": preflight.input_manifest,
            "register_connection": lambda conn: None,
            "c0_skeleton": True,
        }
        inputs, schema_errors, infrastructure_errors = discover_integration_inputs(fake_w5, registry, context)
        assert schema_errors == []
        assert infrastructure_errors == []
        statuses = {row.name: row.status for row in inputs}
        assert statuses["lane_a_sql_loader"] == "missing"
        assert statuses["lane_b_fixture_root"] == "missing"
        assert statuses["lane_a"] == "missing"
        assert statuses["lane_b"] == "missing"
        assert statuses["lane_c_observation_probes"] == "missing"
        assert registry.registered_cell_ids() == ()

        execution = execute_registered_runners(registry, context)
        raw = {spec.cell_id: None for spec in GATE_CELLS}
        comparisons = compare_many(raw, GATE_CELLS, origins=registry.origins())
        summary = build_summary_document(
            run_id="w5-c0-static-test",
            preflight=preflight,
            registry=registry,
            integration_inputs=inputs,
            execution=execution,
            comparisons=comparisons,
            evidence_writer_ready=True,
            evidence_write_errors=[],
        )
        assert validate_summary_document(summary) == []
        assert summary["result"] == "fail"
        assert summary["summary"] == {"pass": 0, "fail": 0, "missing": 34, "not_applicable": 0}
        assert len(summary["unexpected_missing"]) == 33
        assert len(summary["reference_missing"]) == 1
        assert summary["hard_assertions"]["w4_input_provenance_pin_exact"]["state"] == "pass"
        assert summary["hard_assertions"]["evidence_write_outside_transaction"]["state"] == "pass"
        assert summary["hard_assertions"]["unexpected_missing_empty"]["state"] == "fail"
        assert summary["errors"]["schema"] == []
        assert summary["errors"]["infrastructure"] == []

    fact_registry = CellRunnerRegistry()
    fact_cell = "W5-01a-two-generation-stale"
    fact_registry.register(
        fact_cell,
        lambda context: {
            "observation_kind": "probe_unbuildable",
            "reason": "narrow fact-trust test",
            "evidence": {},
            "evidence_ref": {},
            "iterations": 0,
            "facts": {"retirement": {"stale_inverse_all_blocked": True}},
        },
        origin="narrow-test",
    )
    fact_execution = execute_registered_runners(fact_registry, {"run_id": "w5-c0-static-test"})
    assert fact_execution.facts == {}
    assert any("hard-assertion facts are not trusted" in error for error in fact_execution.schema_errors)

    print("preflight_pins: exact")
    print("static_summary: 34 missing, zero schema/infrastructure errors, no pass conversion")
    print("NARROW TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
