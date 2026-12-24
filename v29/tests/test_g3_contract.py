#!/usr/bin/env python3
"""V29 G3-S0 gate: the frozen G3 contract and the regression manifest.

This gate proves the contract in `v29/exec/g3_contract_v1.json` still describes the
repository it claims to describe: the 18 executable entrypoints and their grants, the
files G3 may not edit, the closed disposition set, the replay-principal rule, and a
gate sequence in which every stage names runnable gates.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _sha(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def _contract() -> dict:
    return json.loads((ROOT / "v29/exec/g3_contract_v1.json").read_text())


def _static() -> None:
    contract = _contract()
    check(contract["schema"] == "v29-g3-contract-v1", "contract schema id")
    check(contract["goal"] == "v29-g3-execution", "contract names the LoopX goal")
    check((ROOT / contract["plan"]).is_file(), "the plan the contract points at exists")

    # Entrypoints: exactly the 18 declared, none of them a V25 core service method.
    sql = (ROOT / "v29/exec/schema_v1.sql").read_text()
    names = re.findall(r"CREATE FUNCTION v29_exec\.(\w+)\(request_canonical bytea\)", sql)
    declared = contract["entrypoints"]["methods"]
    check(contract["entrypoints"]["count"] == 18, "contract declares 18 entrypoints")
    check(len(names) == 18, f"schema_v1 declares 18 entrypoints, saw {len(names)}")
    check([row["name"] for row in declared] == names, "contract entrypoints equal the SQL declarations")
    check(all(row["kind"] in {"service", "operator", "restore"} for row in declared), "every kind is known")
    check(sum(1 for row in declared if row["kind"] == "service") == 16, "16 service methods")
    check(sum(1 for row in declared if row["kind"] == "operator") == 1, "1 operator wrapper")
    check(sum(1 for row in declared if row["kind"] == "restore") == 1, "1 restore writer")
    check(contract["entrypoints"]["not_v25_core_methods"] is True, "the entrypoints are not V25 core methods")

    # Grants must match the SQL exactly, both directions.
    for row in declared:
        live = sorted(re.findall(
            r"GRANT EXECUTE ON FUNCTION v29_exec\." + row["name"] + r"\(request_canonical bytea\) TO (\w+);", sql))
        check(live == row["grantees"], f"grant matrix for {row['name']} matches the SQL")
    granted = {row["name"] for row in declared if row["grantees"]}
    restore = next(row for row in declared if row["kind"] == "restore")
    check(restore["grantees"] == [], "the restore writer is not granted to any role")

    # Dispositions and replay rule are closed.
    check(contract["dispositions"] == ["committed", "claimed", "replay", "deferred"], "disposition set is closed")
    check(contract["replay_principal"]["binding"] == "session_user", "replay binds the session user")
    check(contract["replay_principal"]["envelope_principal_is_advisory"] is True,
          "the envelope principal is advisory, not authoritative")

    # FFI and permit custody obligations are staged where the plan says.
    check(contract["ffi"]["protocol_proved_in"] == "G3-S1", "the FFI protocol is proved in S1")
    check(contract["ffi"]["live_lifecycle_proved_in"] == "G3-S6", "the live lifecycle is proved in S6")
    check(contract["ffi"]["s1_must_not_claim_live_evidence"] is True, "S1 cannot claim live evidence")
    check(len(contract["ffi"]["negatives"]) == 9, "nine FFI negatives are enumerated")
    custody = contract["permit_custody"]
    check(custody["clone_impl_forbidden"] and custody["serialize_impl_forbidden"],
          "permit cloning and serialization stay forbidden")
    check(custody["hook_count"] == 4, "four custody functions: two observers, two authorities")
    check(custody["authority_functions"] == 2, "two of them carry authority")
    check(custody["second_consumption_returns_original_boundary"] is True,
          "a repeated presentation returns the original boundary")
    check(custody["independent_port_outside_core"] is True,
          "the PostgreSQL LedgerPort lives outside the vendored core")

    # Forbidden edits are byte-pinned and still present.
    forbidden = contract["forbidden_edits"]
    check(len(forbidden) == 5, f"five evidence-critical files stay byte-frozen, saw {len(forbidden)}")
    successor = json.loads((ROOT / "v29/exec/g3_contract_v3.json").read_text())
    historical_pins = successor["d_g2_17_amendment"]["predecessor_forbidden_pins"]
    for row in forbidden:
        path = ROOT / row["path"]
        check(path.is_file(), f"frozen file {row['path']} exists")
        if row["path"] in historical_pins:
            # v1 remains a historical contract after the explicit v3 amendment.
            # Its original pin must match the recorded predecessor exactly; v3's
            # active gate checks the replacement bytes and unchanged pins live.
            check(row["sha256"] == historical_pins[row["path"]],
                  f"historical frozen pin {row['path']} matches v3 lineage")
        else:
            check(_sha(row["path"]) == row["sha256"], f"frozen file {row['path']} is byte-identical")

    # A file that a later gate must extend cannot be byte-frozen; it is protected by
    # re-running the frozen gate instead, which the regression runner does every stage.
    permitted = contract.get("permitted_edits") or []
    check(len(permitted) == 1, "exactly one file is permitted to change")
    check(permitted[0]["path"] == "v29/migrations.py", "the permitted file is the orchestrator")
    check(permitted[0]["protected_by"].startswith(".venv/bin/python -m v29.migrations accept"),
          "the permitted file's protection is the frozen G2 acceptance")


def _gate_sequence() -> None:
    contract = _contract()
    stages = [row["stage"] for row in contract["gate_sequence"]]
    check(stages == [f"G3-S{index}" for index in range(9)], "the gate sequence is exactly S0..S8")
    for row in contract["gate_sequence"]:
        expected = ".venv/bin/python tools/check_g3_regression.py --through " + row["stage"]
        if row["stage"] == "G3-S8":
            expected += " --full"
        check(row["acceptance"] == expected, f"{row['stage']} acceptance is the exact regression runner command")
        for gate in row["gates"]:
            # A stage may only name gates it will own; S0 owns none.
            # Gates are `test_g3_*` except the mutation audit, which is a `check_*`
            # harness by design: it runs mutants rather than asserting behaviour.
            check(gate.startswith(("v29/tests/test_g3_", "v29/tests/check_g3_")),
                  f"{row['stage']} names a G3 gate: {gate}")
    check(contract["gate_sequence"][0]["gates"] == ["v29/tests/test_g3_contract.py"],
          "S0 owns exactly its own contract gate")
    declared_gates = [gate for row in contract["gate_sequence"] for gate in row["gates"]]
    check(len(declared_gates) == len(set(declared_gates)), "no gate is declared by two stages")
    check("v29/tests/test_g3_registry_catalog.py" in contract["gate_sequence"][8]["gates"],
          "S8 declares the registry-catalog anti-drift gate")

    # The frozen G1/G2 evidence the runner must re-check is named.
    frozen = contract["frozen_evidence"]
    check(frozen["g1"]["required_line"] == "migration_accept=pass_green", "G1 pass line is pinned")
    check(frozen["g1"]["execution_sha256"].startswith("f931811e"), "G1 execution digest is pinned")
    check(len(frozen["g2"]["required_lines"]) == 2, "both G2 pass lines are required")
    check(len(frozen["cordis_gates"]) == 9, "all nine Cordis gates are in the frozen set")


def main() -> int:
    global CASES
    CASES = 0
    _static()
    _gate_sequence()
    print(f"[passed] v29 g3 contract; cases={CASES}; stage=G3-S0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
