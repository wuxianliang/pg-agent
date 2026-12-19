#!/usr/bin/env python3
"""Live wiring and storage checks for the V29 G2 accept evidence pair."""
from __future__ import annotations

import ast
import contextlib
import io
import os
import stat
import subprocess
import sys
import tempfile
import uuid
from collections import Counter
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29 import g2_evidence as ev  # noqa: E402
from v29 import migrations  # noqa: E402

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def expect_raises(label: str, operation: Callable[[], None], error_type: type[BaseException]) -> None:
    global CASES
    CASES += 1
    try:
        operation()
    except error_type:
        return
    except Exception as exc:
        raise AssertionError(f"{label} raised {type(exc).__name__}, not {error_type.__name__}") from exc
    raise AssertionError(label + " was not rejected")


def parse_status_fields(line: str) -> dict[str, str]:
    return {key: value for key, value in (token.split("=", 1) for token in line.split()[1:] if "=" in token)}


def source_wiring_checks() -> None:
    source_path = ROOT / "v29" / "migrations.py"
    source = source_path.read_text(encoding="utf-8")
    module = ast.parse(source)
    check(source.count("def _write_private_json(") == 1, "more than one private JSON writer exists")
    check('importlib.import_module("v29.g2_evidence")' in source, "G2 evidence import is not lazy through importlib")
    for node in module.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            imported = getattr(node, "module", "") or ""
            names = {alias.name for alias in node.names}
            check(not (imported == "v29.g2_evidence" or "v29.g2_evidence" in names), "G2 evidence is imported at module import time")
    accept_node = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "accept")
    body = accept_node.body[1:] if accept_node.body and isinstance(accept_node.body[0], ast.Expr) else accept_node.body
    first = body[0]
    branch_source = ast.get_source_segment(source, first) or ""
    check(isinstance(first, ast.If) and 'profile == "g2"' in branch_source and "_accept_g2_registry()" in branch_source, "accept lacks the exact G2 dispatch branch")
    forbidden = {"_g2_evidence_module", "build_receipt_g2", "build_coverage_g2", "validate_receipt_g2", "validate_coverage_g2", "validate_receipt_coverage_consistency_g2", "build_expected_context_g2", "parse_matrix_rows_g2"}
    remainder = ast.Module(body=body[1:], type_ignores=[])
    used = {node.id if isinstance(node, ast.Name) else node.attr for node in ast.walk(remainder) if isinstance(node, (ast.Name, ast.Attribute))}
    check(not (used & forbidden), "the shared G1/g1-r path references G2 evidence construction or validation")
    g2_node = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "_accept_g2_registry")
    g2_source = ast.get_source_segment(source, g2_node) or ""
    build_index = g2_source.find("_build_and_validate_g2_documents(")
    write_index = g2_source.find("_write_private_json(coverage_path")
    check(0 <= build_index < write_index, "G2 private artifacts are written before in-memory validation")


def classifier_checks() -> None:
    install = next(spec for spec in ev.G2_GATE_SPECS if spec.name == "install")
    passed = ev.classify_gate_output_g2(install, 0, "uv startup noise\n[passed] v29 g2 root command_install commit/replay; cases=188; vectors_pass=0\n")
    check(passed.result == "pass" and passed.case_count == 188, "exit-zero green install output is not classified as pass")
    not_run = ev.classify_gate_output_g2(install, 0, "[not_run] v29 g2 root command_install commit/replay; reason=postgresql_18_unavailable; vectors_pass=0\n")
    check(not_run.result == "not_run", "exit-zero not_run install output is not classified as not_run")
    insufficient = ev.classify_gate_output_g2(install, 0, "[passed] v29 g2 root command_install commit/replay; cases=187; vectors_pass=0\n")
    check(insufficient.result == "fail", "exit-zero wrong-count install output is not classified as fail")


def private_writer_checks() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT) as temporary:
        root = Path(temporary)
        target = root / "occupied.json"
        target.write_text("{}", encoding="utf-8")
        os.chmod(target, 0o600)
        expect_raises("pre-existing private JSON target", lambda: migrations._write_private_json(target, {"x": 1}), FileExistsError)
        real_parent = root / "real"
        real_parent.mkdir()
        symlink_parent = root / "linked"
        symlink_parent.symlink_to(real_parent, target_is_directory=True)
        expect_raises("symlink private JSON parent", lambda: migrations._write_private_json(symlink_parent / "doc.json", {"x": 1}), migrations.MigrationConfigurationError)
        check(not (real_parent / "doc.json").exists(), "symlink-parent negative wrote through the symlink")


def fault_injected_unavailable_check() -> None:
    gate_calls: list[object] = []
    original_scratch_root = migrations.SCRATCH_ROOT
    original_create = migrations.ScratchCluster.create
    original_execute_gates = migrations._execute_g2_gates

    def unavailable_create(cls, *args, **kwargs):
        raise migrations.PostgreSQLUnavailable("injected test unavailability")

    def forbidden_gate_execution(*args, **kwargs):
        gate_calls.append(args)
        raise AssertionError("G2 gate execution was reached after PostgreSQL unavailability")

    migrations.ScratchCluster.create = classmethod(unavailable_create)
    migrations._execute_g2_gates = forbidden_gate_execution
    with tempfile.TemporaryDirectory(dir=ROOT) as temporary:
        scratch_root = Path(temporary) / "scratch"
        migrations.SCRATCH_ROOT = scratch_root
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                code = migrations._accept_g2_registry()
        finally:
            migrations.SCRATCH_ROOT = original_scratch_root
            migrations.ScratchCluster.create = original_create
            migrations._execute_g2_gates = original_execute_gates
        lines = output.getvalue().splitlines()
        check(code == 2, "fault-injected PostgreSQL unavailability did not return exit code 2")
        check(bool(lines) and lines[-1].startswith("g2_accept=not_run "), "fault-injected run did not end with g2_accept=not_run")
        check(not gate_calls, "a gate subprocess stage was reached after PostgreSQL unavailability")
        check(not scratch_root.exists() or not any(scratch_root.iterdir()), "fault-injected run wrote receipt evidence")


def live_acceptance_pair_check() -> None:
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = migrations._accept_g2_registry()
    lines = output.getvalue().splitlines()
    check(code == 0, "live G2 accept did not return exit code 0")
    accept_lines = [line for line in lines if line.startswith("g2_accept=pass ")]
    evidence_lines = [line for line in lines if line.startswith("g2_evidence=pass ")]
    check(len(accept_lines) == 1, "live G2 accept did not print exactly one pass status line")
    check(len(evidence_lines) == 1, "live G2 accept did not print exactly one evidence status line")
    accept_fields = parse_status_fields(accept_lines[0])
    check(accept_fields.get("applied") == "1,2,3,4,5,7", "live G2 applied-version status mismatch")
    check(accept_fields.get("reserved_hole") == "6", "live G2 reserved-hole status mismatch")
    check(accept_fields.get("cleanup") == "pass", "live G2 cleanup status mismatch")
    fields = parse_status_fields(evidence_lines[0])
    run_id = fields.get("run_id", "")
    check(str(uuid.UUID(run_id)) == run_id, "evidence run_id is not canonical lowercase UUID text")
    check(fields.get("gates") == "8" and fields.get("cases") == "2585", "evidence status gate/case totals mismatch")
    receipt_path = migrations.SCRATCH_ROOT / "receipts" / f"{run_id}-receipt.json"
    coverage_path = migrations.SCRATCH_ROOT / "receipts" / f"{run_id}-coverage.json"
    check(receipt_path.is_file() and coverage_path.is_file(), "live receipt/coverage pair is absent")
    check(stat.S_IMODE(receipt_path.stat().st_mode) == 0o600, "receipt mode is not 0600")
    check(stat.S_IMODE(coverage_path.stat().st_mode) == 0o600, "coverage mode is not 0600")
    check(stat.S_IMODE(receipt_path.parent.stat().st_mode) == 0o700, "receipt directory mode is not 0700")
    receipt = migrations.parse_canonical_json(receipt_path.read_bytes())
    coverage = migrations.parse_canonical_json(coverage_path.read_bytes())
    check(receipt["run_id"] == run_id and coverage["run_id"] == run_id, "persisted pair run IDs mismatch")
    check(receipt["receipt_digest"] == fields.get("receipt_digest"), "status receipt digest differs from persisted receipt")
    check(coverage["coverage_digest"] == fields.get("coverage_digest"), "status coverage digest differs from persisted coverage")
    check(coverage["receipt_digest"] == receipt["receipt_digest"], "persisted coverage does not bind the persisted receipt digest")
    check(coverage["matrix_row_set_digest"] == fields.get("matrix_row_set_digest"), "status matrix row-set digest mismatch")
    for artifact_path in (receipt_path, coverage_path):
        relative = artifact_path.relative_to(ROOT).as_posix()
        ignored = subprocess.run(["git", "check-ignore", relative], cwd=ROOT, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        check(ignored.returncode == 0, "live receipt/coverage artifact is not ignored by git")
    static_output = io.StringIO()
    with contextlib.redirect_stdout(static_output):
        static_context = migrations._prepare_g2_static_context()
    expected_context = ev.build_expected_context_g2(
        migration_steps=static_context.migration_steps,
        generation={key: static_context.generation[key] for key in ("schema_v2_sha256", "manifest_sha256", "step_sha256")},
        function_rows=receipt["function_inventory"]["rows"],
        function_live_count=receipt["function_inventory"]["live_count"],
        acl_rows=receipt["acl_inventory"]["rows"],
        artifact_digests=static_context.artifact_digests,
        matrix_row_set=static_context.matrix_row_set,
    )
    ev.validate_receipt_g2(receipt, expected_context)
    ev.validate_coverage_g2(coverage, expected_context)
    ev.validate_receipt_coverage_consistency_g2(receipt, coverage, expected_context)
    counts = Counter(row["result"] for row in coverage["rows"])
    check(counts.get("pass") == 2, "coverage pass partition mismatch")
    check(counts.get("partial") == 2, "coverage partial partition mismatch")
    check(counts.get("not_run") == 11, "coverage not_run partition mismatch")
    check(counts.get("not_applicable") == 7, "coverage non-claim partition mismatch")
    park_rows = [row for row in coverage["rows"] if row["row_id"].startswith("G2-PARK-")]
    check(len(park_rows) == 6 and all(row["result"] == "not_run" for row in park_rows), "explicit §4e.1 parks are not visible as not_run")
    receipt_row = next(row for row in coverage["rows"] if row["row_id"] == "G2-RECEIPT-COVERAGE")
    check(receipt_row["result"] == "pass", "receipt/coverage matrix row did not derive pass")


def main() -> int:
    source_wiring_checks()
    classifier_checks()
    private_writer_checks()
    fault_injected_unavailable_check()
    live_acceptance_pair_check()
    print(f"[passed] v29 g2 accept evidence; cases={CASES} missing_pg_no_write=pass mode_0600=pass")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
