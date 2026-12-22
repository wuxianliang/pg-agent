#!/usr/bin/env python3
"""V29 G3-S8 gate (4/4): the G3 acceptance profile is honest.

It must run its own gates, refuse missing evidence lines, and write a private pair
that re-validates. It must never delegate to the frozen G2 runner.
"""
from __future__ import annotations

import copy
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import g3_evidence  # noqa: E402
from v29.exec import accept  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _hex(char: str) -> str:
    return char * 64


def _closeout_fake_bindings() -> tuple[dict, dict, dict, dict]:
    stage_cases = {stage: 2 for stage in g3_evidence.STAGES}
    regression = {
        "status": "pass", "through": "G3-S8", "gates": 24, "cases": 18,
        "aggregate_commands": 19, "aggregate_result": "pass",
        "terminal_digest": _hex("1"), "stage_cases": stage_cases,
        "frozen_result": "pass",
    }
    vectors = {
        "status": "pass", "run_id": "fake-vectors", "manifest_sha256": _hex("2"),
        "vector_summary_digest": _hex("3"), "runner_sha256": _hex("4"),
        "counts": {"pass": 21, "fail": 0, "not_run": 0, "not_applicable": 2},
        "required_count": 21, "deferred_count": 2,
    }
    focused = {
        key: {"status": "pass", "cases": 3, "terminal_digest": _hex(hexdigit)}
        for key, hexdigit in zip(g3_evidence.FOCUSED_CLOSEOUT_GATES, "5678")
    }
    composers = {
        key: {"status": "pass", "terminal_digest": _hex(hexdigit)}
        for key, hexdigit in zip(g3_evidence.COMPOSER_CLOSEOUT_CHECKS, "9a")
    }
    return regression, vectors, focused, composers


def _run_fake_closeout(run_id: str, directory: Path, *, regression: dict | None = None,
                       vectors: dict | None = None, focused: dict | None = None,
                       composers: dict | None = None, prior_run_id: str | None = None) -> tuple[int, str]:
    base_regression, base_vectors, base_focused, base_composers = _closeout_fake_bindings()
    regression = base_regression if regression is None else regression
    vectors = base_vectors if vectors is None else vectors
    focused = base_focused if focused is None else focused
    composers = base_composers if composers is None else composers
    originals = {
        "final_head": accept.final_head,
        "head_tree_digest": accept.head_tree_digest,
        "working_tree_source_digest": accept.working_tree_source_digest,
        "artifact_hashes": accept.artifact_hashes,
        "collect_environment": accept.collect_environment,
    }
    accept.final_head = lambda: "a" * 40
    accept.head_tree_digest = lambda: _hex("b")
    accept.working_tree_source_digest = lambda: _hex("c")
    accept.artifact_hashes = lambda: {"v29/g3_evidence.py": _hex("d")}
    accept.collect_environment = lambda: {
        "python": "3.12", "rust": "rustc test", "postgresql": "PostgreSQL 18", "platform": "test-platform",
    }
    output = io.StringIO()
    try:
        with redirect_stdout(output):
            code = accept.run_closeout(
                run_id,
                regression_runner=lambda: copy.deepcopy(regression),
                vector_runner=lambda: copy.deepcopy(vectors),
                focused_runner=lambda: copy.deepcopy(focused),
                composer_runner=lambda: copy.deepcopy(composers),
                chain_runner=lambda: {
                    "status": "pass", "applied_versions": list(g3_evidence.G4V2_CHAIN),
                    "reserved_hole": 6, "server_version": "PostgreSQL 18 test",
                    "proof_digest": _hex("e"), "cleanup": {"destroyed": True},
                },
                receipt_directory=directory,
                prior_run_id=prior_run_id,
            )
    finally:
        for name, value in originals.items():
            setattr(accept, name, value)
    return code, output.getvalue()


def main() -> int:
    global CASES
    CASES = 0

    # 1. Every stage in the G3 plan has at least one gate, and S0..S8 are all present.
    check(sorted(accept.GATES) == list(g3_evidence.STAGES),
          f"the profile covers every stage, saw {sorted(accept.GATES)}")
    for stage, gates in accept.GATES.items():
        check(len(gates) >= 1, f"{stage} names at least one gate")
        for gate in gates:
            check((ROOT / gate).is_file(), f"{stage} gate exists: {gate}")
    total = sum(len(gates) for gates in accept.GATES.values())
    check(total == 24, f"24 gates across the profile, saw {total}")
    check("v29/tests/test_g3_registry_catalog.py" in accept.GATES["G3-S8"],
          "S8 includes the registry-catalog anti-drift gate")

    # 2. No gate is declared by two stages.
    flat = [gate for gates in accept.GATES.values() for gate in gates]
    check(len(flat) == len(set(flat)), "no gate is declared twice")

    # 3. The profile does not delegate to the frozen G2 runner.
    source = (ROOT / "v29/exec/accept.py").read_text()
    check("accept --profile g2" not in source, "the profile never invokes the G2 runner")
    check("v29/g2_evidence" not in source, "the profile never imports the G2 evidence module")

    # 4. A missing gate is an error, not a silent skip.
    try:
        accept.run_gate("v29/tests/test_g3_missing_gate.py")
        check(False, "a missing gate must raise")
    except accept.AcceptanceError as exc:
        check("does not exist" in str(exc), "the error names the missing gate")

    # 5. A gate that prints no evidence line is refused even when it exits 0.
    probe = ROOT / "v29/tests/.g3_accept_probe.py"
    probe.write_text("print('no evidence here')\nraise SystemExit(0)\n")
    try:
        try:
            accept.run_gate("v29/tests/.g3_accept_probe.py")
            check(False, "a gate without an evidence line must be refused")
        except accept.AcceptanceError as exc:
            check("terminal evidence" in str(exc), "the refusal names the missing evidence")
    finally:
        probe.unlink(missing_ok=True)

    # 6. A gate that prints two evidence lines is refused: one terminal line only.
    probe.write_text("print('[passed] a cases=1')\nprint('[passed] b cases=2')\n")
    try:
        try:
            accept.run_gate("v29/tests/.g3_accept_probe.py")
            check(False, "two evidence lines must be refused")
        except accept.AcceptanceError:
            check(True, "two terminal evidence lines are refused")
    finally:
        probe.unlink(missing_ok=True)

    # 7. A run over a single fast gate writes a private, re-validating pair. The full
    #    profile is deliberately not invoked here: this gate would then re-run every
    #    other gate, and the stage acceptance already runs the profile directly.
    receipts = ROOT / "v29/.scratch/receipts"
    before = set(receipts.glob("*g3-receipt.json")) if receipts.is_dir() else set()
    original_gates = dict(accept.GATES)
    for stage in accept.GATES:
        accept.GATES[stage] = []
    accept.GATES["G3-S8"] = ["v29/tests/.g3_accept_probe.py"]
    probe = ROOT / "v29/tests/.g3_accept_probe.py"
    probe.write_text("print('[passed] probe cases=3')\n")
    try:
        code = accept.main()
    finally:
        accept.GATES.clear()
        accept.GATES.update(original_gates)
        probe.unlink(missing_ok=True)
    check(code == 0, "the profile runs to completion over its declared gates")
    after = set(receipts.glob("*g3-receipt.json"))
    check(len(after) > len(before), "the profile wrote a new receipt")
    latest = max(after, key=lambda path: path.stat().st_mtime)
    payload = json.loads(latest.read_text())
    g3_evidence.validate_receipt(payload)
    check(payload["verdict"] == "pass", "the receipt verdict is pass")
    check(stat.S_IMODE(latest.stat().st_mode) == 0o600, "the receipt is private (0600)")
    coverage_path = latest.with_name(latest.name.replace("g3-receipt", "g3-coverage"))
    check(coverage_path.is_file(), "the matching coverage exists")
    g3_evidence.validate_coverage(json.loads(coverage_path.read_text()))
    check(stat.S_IMODE(coverage_path.stat().st_mode) == 0o600, "the coverage is private (0600)")
    check(str(latest.relative_to(ROOT)).startswith("v29/.scratch/"),
          "the pair is written outside version control")
    check(payload["stages"][-1]["cases"] == 3, "the receipt records the observed case count")

    # 8. The closeout profile names the required live evidence producers.
    check(accept.FOCUSED_GATE_SCRIPTS == {
        "schema_v3": "v29/tests/test_g3_schema_v3.py",
        "settlement_projection": "v29/tests/test_settlement_projection.py",
        "tool_result": "v29/tests/test_g3_tool_result.py",
        "process_wire": "v29/tests/test_g3_process_wire.py",
    }, "closeout binds schema_v3/projection/tool_result/process_wire focused gates")
    check(accept.COMPOSER_SCRIPTS == {
        "exec_schema": "tools/compose_exec_schema.py",
        "cordis_projection": "tools/compose_cordis_projection.py",
    }, "closeout binds both composer checks")
    check("--closeout" in source and "run_full_regression" in source and "run_vector_binding" in source,
          "closeout mode is implemented as a live binding path")

    # 9. The regression binding is parsed from fresh terminal lines, not assumed.
    stage_lines = []
    cumulative = 0
    for stage in g3_evidence.STAGES:
        cumulative += 2
        stage_lines.append(f"g3_stage={stage} gates=1 cases_so_far={cumulative}")
    regression_stdout = "\n".join(stage_lines + [
        "g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true",
        "g3_aggregate=pass commands=19 validate_g0=pass",
        "g3_regression=pass through=G3-S8 gates=24 cases=18",
    ]) + "\n"
    original_run = accept._run
    try:
        accept._run = lambda command, timeout=3600: subprocess.CompletedProcess(
            command, 0, regression_stdout, "")
        parsed = accept.run_full_regression()
    finally:
        accept._run = original_run
    check(parsed["status"] == "pass" and parsed["cases"] == 18 and parsed["gates"] == 24,
          "regression parser accepts exactly positive fresh terminal evidence")
    check(all(parsed["stage_cases"][stage] == 2 for stage in g3_evidence.STAGES),
          "regression parser reconstructs per-stage case counts")
    missing_aggregate = regression_stdout.replace("g3_aggregate=pass commands=19 validate_g0=pass\n", "")
    try:
        accept._run = lambda command, timeout=3600: subprocess.CompletedProcess(
            command, 0, missing_aggregate, "")
        parsed_missing = accept.run_full_regression()
    finally:
        accept._run = original_run
    check(parsed_missing["status"] != "pass", "missing aggregate terminal evidence is not pass")

    # 10. With fresh positive terminal evidence, closeout writes a validating private v2 pair.
    with tempfile.TemporaryDirectory(prefix="v29-g3-closeout-accept-test-") as temporary:
        directory = Path(temporary) / "receipts"
        code, public = _run_fake_closeout("closeout-fixed-run", directory)
        check(code == 0, "positive fresh closeout evidence is accepted")
        files = sorted(directory.iterdir())
        check(len(files) == 2, "positive closeout writes exactly one receipt/coverage pair")
        receipt_path = directory / "closeout-fixed-run-g3-closeout-receipt.json"
        coverage_path = directory / "closeout-fixed-run-g3-closeout-coverage.json"
        receipt = json.loads(receipt_path.read_text())
        coverage = json.loads(coverage_path.read_text())
        g3_evidence.validate_closeout_receipt(receipt)
        g3_evidence.validate_closeout_coverage(coverage)
        check(receipt["regression"]["cases"] == 18 and receipt["regression"]["aggregate_commands"] == 19,
              "closeout receipt binds the observed regression counts")
        check(receipt["vectors"]["counts"] == {"pass": 21, "fail": 0, "not_run": 0, "not_applicable": 2},
              "closeout receipt binds vector pass/not_run/deferred counts")
        check([row["gc_id"] for row in coverage["rows"]] == list(g3_evidence.GC_ROWS),
              "closeout coverage has one row for each GC-01..GC-11")
        check(coverage["receipt_digest"] == receipt["receipt_digest"],
              "coverage is digest-bound to the receipt")
        check(stat.S_IMODE(receipt_path.stat().st_mode) == 0o600 and
              stat.S_IMODE(coverage_path.stat().st_mode) == 0o600,
              "closeout evidence files are private 0600")
        check("g3_closeout=pass" in public and "receipt_digest=" in public and "coverage_digest=" in public,
              "closeout public output carries status and digests")
        check("-receipt.json" not in public and "-coverage.json" not in public and str(directory) not in public,
              "closeout public output does not expose private evidence paths")
        check(all(row["status"] == "pass" for row in coverage["rows"] if row["gc_id"] not in {"GC-11"}),
              "fresh closeout evidence marks GC-01..GC-10 pass")
        check(next(row for row in coverage["rows"] if row["gc_id"] == "GC-11")["status"] == "not_run",
              "GC-11 stays not_run without a prior identical-byte closeout receipt")

        # 10a. A second run bound to an identical-byte prior receipt proves GC-11.
        second_code, _second_public = _run_fake_closeout(
            "closeout-fixed-run-2", directory, prior_run_id="closeout-fixed-run")
        check(second_code == 0, "identical-byte prior closeout receipt is accepted")
        second_coverage = json.loads((directory / "closeout-fixed-run-2-g3-closeout-coverage.json").read_text())
        check(next(row for row in second_coverage["rows"] if row["gc_id"] == "GC-11")["status"] == "pass",
              "GC-11 passes when the prior receipt has identical HEAD/tree/source digests")

        # 10. Reusing the same run id is an O_EXCL refusal, never an overwrite.
        before_bytes = receipt_path.read_bytes()
        before_files = set(directory.iterdir())
        code, rerun_public = _run_fake_closeout("closeout-fixed-run", directory)
        check(code == 1, "closeout rerun with the same run id is refused")
        check(set(directory.iterdir()) == before_files and receipt_path.read_bytes() == before_bytes,
              "the refused rerun leaves the original evidence untouched")

    # 11. A missing regression binding does not write a green pair.
    regression, vectors, focused, composers = _closeout_fake_bindings()
    del regression["terminal_digest"]
    with tempfile.TemporaryDirectory(prefix="v29-g3-closeout-no-regression-") as temporary:
        directory = Path(temporary) / "receipts"
        code, _public = _run_fake_closeout("closeout-missing-regression", directory, regression=regression)
        check(code == 1, "missing regression binding is refused")
        check(not directory.exists() or list(directory.iterdir()) == [],
              "missing regression binding writes no green pair")

    # 12. A vector not_run does not write a green pair.
    _regression, vectors, _focused, _composers = _closeout_fake_bindings()
    vectors["status"] = "not_run"
    vectors["counts"].update({"pass": 20, "not_run": 1})
    with tempfile.TemporaryDirectory(prefix="v29-g3-closeout-vector-notrun-") as temporary:
        directory = Path(temporary) / "receipts"
        code, _public = _run_fake_closeout("closeout-vector-notrun", directory, vectors=vectors)
        check(code == 1, "vector not_run is refused")
        check(not directory.exists() or list(directory.iterdir()) == [],
              "vector not_run writes no green pair")

    # 13. Any required focused-gate failure does not write a green pair.
    _regression, _vectors, focused, _composers = _closeout_fake_bindings()
    focused["process_wire"]["status"] = "fail"
    with tempfile.TemporaryDirectory(prefix="v29-g3-closeout-focused-fail-") as temporary:
        directory = Path(temporary) / "receipts"
        code, _public = _run_fake_closeout("closeout-focused-fail", directory, focused=focused)
        check(code == 1, "a required focused-gate failure is refused")
        check(not directory.exists() or list(directory.iterdir()) == [],
              "a required focused-gate failure writes no green pair")

    print(f"[passed] v29 g3 accept; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
