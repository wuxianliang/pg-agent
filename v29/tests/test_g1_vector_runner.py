"""Executable checks for the v29 G1 closed-vector runner."""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.errors import ContractError
from v29.exec import seam
from v29.g1_vector_runner import (
    CLOSED_VECTOR_IDS,
    ES_CANON_NEGATIVE_INPUT_NAMES,
    RUNNER_IDENTITY,
    VECTOR_CASES,
    VectorContractError,
    load_vector_contract,
    run_closed_vectors,
    vector_artifact_digest,
)

CHECKS = 0


def check(condition: bool, label: str) -> None:
    global CHECKS
    CHECKS += 1
    if not condition:
        raise AssertionError(label)


def load_documents():
    base = ROOT / "docs/designs/v29-g0/vectors"
    return {name: json.loads((base / name).read_text(encoding="utf-8")) for name in ("manifest.json", "am.json", "es.json", "oa.json", "rr.json", "tm.json")}


def family_for(vector_id: str) -> str:
    return vector_id.split("-", 1)[0].lower() + ".json"


def redigest(docs, row) -> None:
    row["vector_digest"] = vector_artifact_digest(row)
    for mirror in docs["manifest.json"]["vectors"]:
        if mirror["vector_id"] == row["vector_id"]:
            mirror["vector_digest"] = row["vector_digest"]


def expect_contract_error(label: str, mutate) -> None:
    global CHECKS
    docs = load_documents()
    mutate(docs)
    try:
        load_vector_contract(docs)
    except VectorContractError:
        CHECKS += 1
        return
    raise AssertionError(label)


def find_row(docs, vector_id: str):
    family = docs[family_for(vector_id)]
    return next(row for row in family["vectors"] if row["vector_id"] == vector_id)


def check_contract_fail_closed() -> None:
    check(RUNNER_IDENTITY == "v29-g1-vector-runner-v1", "runner identity exact")
    check(len(CLOSED_VECTOR_IDS) == 5 and len(set(CLOSED_VECTOR_IDS)) == 5, "exactly five closed vector IDs")
    contract = load_vector_contract()
    check(tuple(contract["vector_digests"]) == CLOSED_VECTOR_IDS, "closed vector order/digests exact")

    def wrong_runner(docs):
        row = find_row(docs, "AM-MIG-001")
        row["runner"] = "stale-runner"
        redigest(docs, row)
    expect_contract_error("wrong runner identity accepted", wrong_runner)

    def disabled(docs):
        row = find_row(docs, "ES-CANON-001")
        row["executable"] = False
        row["harness_input"]["status"] = "not_executable"
        redigest(docs, row)
    expect_contract_error("disabled vector accepted", disabled)

    def missing(docs):
        docs["am.json"]["vectors"] = [row for row in docs["am.json"]["vectors"] if row["vector_id"] != "AM-MIG-001"]
        docs["manifest.json"]["vectors"] = [row for row in docs["manifest.json"]["vectors"] if row["vector_id"] != "AM-MIG-001"]
    expect_contract_error("missing vector accepted", missing)

    def nonclosed_executable(docs):
        row = find_row(docs, "AM-ROLE-001")
        row["executable"] = True
        redigest(docs, row)
    expect_contract_error("non-closed executable vector accepted", nonclosed_executable)

    def golden_byte(docs):
        row = find_row(docs, "ES-CANON-001")
        golden = row["harness_input"]["golden"]
        raw = bytearray.fromhex(golden["request_hex"])
        raw[0] ^= 1
        golden["request_hex"] = bytes(raw).hex()
        redigest(docs, row)
    expect_contract_error("altered golden byte accepted", golden_byte)

    def golden_newline(docs):
        row = find_row(docs, "ES-CANON-001")
        row["harness_input"]["golden"]["terminal_lf"] = True
        redigest(docs, row)
    expect_contract_error("terminal newline provenance accepted", golden_newline)

    def provenance(docs):
        row = find_row(docs, "ES-CANON-001")
        row["harness_input"]["golden"]["provenance"]["authority"] = "runner_output"
        redigest(docs, row)
    expect_contract_error("runner-derived golden provenance accepted", provenance)

    def empty_negative_matrix(docs):
        row = find_row(docs, "ES-CANON-001")
        row["harness_input"]["golden"]["negative_inputs"] = []
        redigest(docs, row)
    expect_contract_error("empty golden negative matrix accepted", empty_negative_matrix)

    def renamed_negative_matrix(docs):
        row = find_row(docs, "ES-CANON-001")
        row["harness_input"]["golden"]["negative_inputs"][0]["name"] = "renamed_negative"
        redigest(docs, row)
    expect_contract_error("wrong golden negative matrix names accepted", renamed_negative_matrix)
    check(len(ES_CANON_NEGATIVE_INPUT_NAMES) == 8, "golden negative matrix closed-set size")

    expected = {"seam_version": 1, "v25_core_digest": "1" * 64, "cordis_schema_versions": [1, 2, 3, 4, 5, 6]}
    actual = copy.deepcopy(expected)
    check(seam.validate_version_compatibility(actual, expected) is actual, "production compatibility semantics missing")
    actual["v25_core_digest"] = "2" * 64
    try:
        seam.validate_version_compatibility(actual, expected)
    except ContractError:
        check(True, "production compatibility mismatch fails closed")
    else:
        raise AssertionError("production compatibility mismatch accepted")


def check_live_runner() -> dict:
    outcome = run_closed_vectors()
    execution = outcome["vector_execution"]
    check(execution["runner_identity"] == RUNNER_IDENTITY, "live runner identity mismatch")
    check(len(execution["runner_sha256"]) == 64, "live runner digest missing")
    check(execution["execution_status"] == "executed", "runner did not execute")
    check(tuple(execution["executed_vector_ids"]) == CLOSED_VECTOR_IDS, "runner executed wrong ID set")
    check(tuple(row["vector_id"] for row in execution["results"]) == CLOSED_VECTOR_IDS, "runner result rows wrong/order mismatch")
    for row in execution["results"]:
        check(row["result"] == "pass", row["vector_id"] + " did not pass: " + json.dumps(row["cases"], sort_keys=True))
        check(tuple(row["cases"]) == VECTOR_CASES[row["vector_id"]], row["vector_id"] + " case keys mismatch")
        check(len(row["result_digest"]) == 64, row["vector_id"] + " result digest missing")
    check(outcome["cleanup_ok"] is True, "vector scratch cleanup proof incomplete")
    check(len(outcome["cleanup_entries"]) == 9, "vector cleanup entries count mismatch")
    return outcome


def main() -> int:
    check_contract_fail_closed()
    outcome = check_live_runner()
    digest = hashlib.sha256(json.dumps(outcome["vector_execution"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    vectors_pass = sum(1 for row in outcome["vector_execution"]["results"] if row["result"] == "pass")
    print(f"[passed] v29 g1 vector runner checks; cases={CHECKS}; vectors_pass={vectors_pass}; execution_sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
