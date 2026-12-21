"""G3 acceptance profile.

Runs this repository's G3 gates itself and emits the G3 receipt/coverage pair. It does
not delegate to the frozen G2 runner: G2 keeps its own evidence, and G3 proves its own
stages. A gate whose evidence line is missing fails the run; an exit code alone is
never enough.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import g3_evidence  # noqa: E402

GATES = {
    "G3-S0": ["v29/tests/test_g3_contract.py"],
    "G3-S1": ["v29/tests/test_g3_toolchain.py", "v29/tests/test_g3_native_probe.py"],
    "G3-S2": ["v29/tests/test_g3_port_manifest.py", "v29/tests/test_g3_v25_core.py"],
    "G3-S3": ["v29/tests/test_g3_v25_process.py"],
    "G3-S4": ["v29/tests/test_g3_v25_owner.py"],
    "G3-S5": ["v29/tests/test_g3_registry.py", "v29/tests/test_g3_sql_role_audit.py",
              "v29/tests/test_g3_obligation.py", "v29/tests/test_g3_pg_ledger.py"],
    "G3-S6": ["v29/tests/test_g3_native_owner.py", "v29/tests/test_g3_permit_authority.py",
              "v29/tests/test_g3_export_contract.py",
              "v29/tests/check_g3_d_g3_01_mutations.py"],
    "G3-S7": ["v29/tests/test_g3_process_wire.py", "v29/tests/test_g3_process_security.py",
              "v29/tests/test_g3_evidence_units.py", "v29/tests/test_g3_tool_result.py"],
    "G3-S8": ["v29/tests/test_g3_registry_catalog.py", "v29/tests/test_g3_seam.py",
              "v29/tests/test_g3_end_to_end.py", "v29/tests/test_g3_evidence.py",
              "v29/tests/test_g3_accept.py"],
}
FROZEN_G1_SHA = "f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978"
PASSED = re.compile(r"^\[passed\][^\n]*cases=(\d+)", re.MULTILINE)


class AcceptanceError(RuntimeError):
    pass


def run_gate(script: str) -> int:
    path = ROOT / script
    if not path.is_file():
        raise AcceptanceError(f"declared gate {script} does not exist")
    result = subprocess.run([str(ROOT / ".venv/bin/python"), script], cwd=ROOT,
                            capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        raise AcceptanceError(f"{script} exited {result.returncode}: {result.stderr.strip()[:200]}")
    matches = PASSED.findall(result.stdout)
    if len(matches) != 1:
        raise AcceptanceError(f"{script} printed {len(matches)} terminal evidence lines, expected 1")
    count = int(matches[0])
    if count <= 0:
        raise AcceptanceError(f"{script} reported zero cases")
    return count


def main() -> int:
    run_id = str(uuid.uuid4())
    started = datetime.now(timezone.utc).isoformat()
    stage_results: dict[str, int] = {}
    try:
        for stage, gates in GATES.items():
            total = 0
            for gate in gates:
                total += run_gate(gate)
            stage_results[stage] = total
            print(f"g3_stage={stage} gates={len(gates)} cases={total}")
    except AcceptanceError as exc:
        print(f"g3_accept=fail reason={exc}")
        return 1

    finished = datetime.now(timezone.utc).isoformat()
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT,
                            capture_output=True, text=True).stdout.strip()
    receipt = g3_evidence.build_receipt(
        run_id=run_id, stage_results=stage_results, verdict="pass",
        started_at=started, finished_at=finished, commit=commit,
        applied_versions=[1, 2, 3, 4, 5, 7, 8], reserved_hole=6,
        execution_sha256=FROZEN_G1_SHA)
    coverage = g3_evidence.build_coverage(rows=[
        {"row": stage, "verdict": "pass", "cases": stage_results[stage]}
        for stage in g3_evidence.STAGES])
    g3_evidence.validate_receipt(receipt)
    g3_evidence.validate_coverage(coverage)

    directory = ROOT / "v29/.scratch/receipts"
    receipt_path = g3_evidence.write_private(directory, f"{run_id}-g3-receipt.json", receipt)
    coverage_path = g3_evidence.write_private(directory, f"{run_id}-g3-coverage.json", coverage)
    print(f"g3_accept=pass run_id={run_id} stages={len(stage_results)} "
          f"cases={sum(stage_results.values())} "
          f"receipt_digest={receipt['receipt_digest']} coverage_digest={coverage['coverage_digest']}")
    print(f"g3_receipts={receipt_path.relative_to(ROOT)} {coverage_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
