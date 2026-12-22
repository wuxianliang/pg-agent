"""G3 receipt and coverage evidence.

G2 owns the migration receipt. G3 needs its own pair because its gates, its stage list
and its deviations are different: reusing the G2 schema would either weaken the frozen
G2 evidence or overstate what G3 proves.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable

RECEIPT_SCHEMA = "v29-g3-receipt-v1"
COVERAGE_SCHEMA = "v29-g3-coverage-v1"
RECEIPT_DOMAIN = b"v29-g3-receipt-v1\x00"
COVERAGE_DOMAIN = b"v29-g3-coverage-v1\x00"

STAGES = ("G3-S0", "G3-S1", "G3-S2", "G3-S3", "G3-S4", "G3-S5", "G3-S6", "G3-S7", "G3-S8")
VERDICTS = ("pass", "partial", "not_run", "not_applicable")


class EvidenceError(ValueError):
    """Raised when a document does not satisfy its schema."""


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def digest(domain: bytes, value: Any) -> str:
    return hashlib.sha256(domain + canonical_bytes(value)).hexdigest()


def build_receipt(*, run_id: str, stage_results: dict[str, int], verdict: str,
                  started_at: str, finished_at: str, commit: str,
                  applied_versions: list[int], reserved_hole: int | None,
                  execution_sha256: str) -> dict:
    payload = {
        "schema": RECEIPT_SCHEMA,
        "gate": "G3",
        "run_id": run_id,
        "verdict": verdict,
        "started_at": started_at,
        "finished_at": finished_at,
        "commit": commit,
        "applied_versions": applied_versions,
        "reserved_hole": reserved_hole,
        "stages": [{"stage": stage, "cases": stage_results.get(stage, 0)}
                   for stage in STAGES],
        "frozen_g1_execution_sha256": execution_sha256,
    }
    payload["receipt_digest"] = digest(RECEIPT_DOMAIN, payload)
    return payload


def build_coverage(*, rows: list[dict]) -> dict:
    for row in rows:
        if row.get("verdict") not in VERDICTS:
            raise EvidenceError(f"unknown verdict {row.get('verdict')!r}")
    payload = {"schema": COVERAGE_SCHEMA, "rows": rows,
               "counts": {verdict: sum(1 for row in rows if row["verdict"] == verdict)
                          for verdict in VERDICTS}}
    payload["coverage_digest"] = digest(COVERAGE_DOMAIN, payload)
    return payload


def validate_receipt(receipt: dict) -> None:
    if receipt.get("schema") != RECEIPT_SCHEMA:
        raise EvidenceError("receipt schema id")
    stages = [row["stage"] for row in receipt.get("stages", [])]
    if stages != list(STAGES):
        raise EvidenceError("receipt does not cover S0..S8 in order")
    if receipt.get("verdict") not in ("pass", "partial"):
        raise EvidenceError("receipt verdict")
    if receipt.get("frozen_g1_execution_sha256") != "f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978":
        raise EvidenceError("the frozen G1 digest changed")
    expected = digest(RECEIPT_DOMAIN, {key: value for key, value in receipt.items()
                                       if key != "receipt_digest"})
    if expected != receipt.get("receipt_digest"):
        raise EvidenceError("receipt digest does not match its content")


def validate_coverage(coverage: dict) -> None:
    if coverage.get("schema") != COVERAGE_SCHEMA:
        raise EvidenceError("coverage schema id")
    expected = digest(COVERAGE_DOMAIN, {key: value for key, value in coverage.items()
                                        if key != "coverage_digest"})
    if expected != coverage.get("coverage_digest"):
        raise EvidenceError("coverage digest does not match its content")
    for row in coverage.get("rows", []):
        if row.get("verdict") not in VERDICTS:
            raise EvidenceError(f"unknown verdict {row.get('verdict')!r}")


def write_private_exclusive(directory: Path, name: str, payload: dict,
                            validator: Callable[[dict], None] | None = None) -> Path:
    """Write one JSON evidence document privately, exactly once, and re-read it.

    Evidence is append-only: ``O_EXCL`` makes a rerun or duplicate emission fail
    instead of replacing a retained artifact.  The bytes written are read back and
    validated before the path is returned, so a caller cannot mistake a partial or
    corrupted write for evidence.
    """
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    path = directory / name
    payload_bytes = (json.dumps(payload, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(payload_bytes)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)
    path.chmod(0o600)
    reread = path.read_bytes()
    if reread != payload_bytes:
        raise EvidenceError(f"evidence readback mismatch for {path.name}")
    document = json.loads(reread.decode("utf-8"))
    if validator is not None:
        validator(document)
    return path


def write_private(directory: Path, name: str, payload: dict) -> Path:
    return write_private_exclusive(directory, name, payload)


VECTOR_RESULT_SCHEMA = "v29-g3-vector-result-v1"
VECTOR_RESULT_DOMAIN = b"v29-g3-vector-result-v1\x00"
VECTOR_STATUSES = ("pass", "fail", "not_run", "not_applicable")
HEX64 = "0123456789abcdef"


def vector_result_digest(document: dict) -> str:
    """Digest one vector-result document with ``result_digest`` excluded."""
    material = {key: value for key, value in document.items() if key != "result_digest"}
    return digest(VECTOR_RESULT_DOMAIN, material)


def seal_vector_result(document: dict) -> dict:
    document["result_digest"] = vector_result_digest(document)
    return document


def _hex64(value: object) -> bool:
    return type(value) is str and len(value) == 64 and all(char in HEX64 for char in value)


def validate_vector_result(document: dict) -> None:
    """Fail closed unless one per-vector result has the complete binding shape."""
    if document.get("schema") != VECTOR_RESULT_SCHEMA:
        raise EvidenceError("vector result schema id")
    if document.get("status") not in VECTOR_STATUSES:
        raise EvidenceError("vector result status outside closed set")
    for key in ("vector_digest", "manifest_sha256", "runner_sha256", "result_digest"):
        if not _hex64(document.get(key)):
            raise EvidenceError(f"vector result lacks hex digest {key}")
    if type(document.get("vector_id")) is not str or not document["vector_id"]:
        raise EvidenceError("vector result lacks vector_id")
    if type(document.get("runner_identity")) is not str or not document["runner_identity"]:
        raise EvidenceError("vector result lacks runner identity")
    assertions = document.get("assertions")
    if type(assertions) is not list:
        raise EvidenceError("vector result assertions are not indexed rows")
    seen: set[int] = set()
    for row in assertions:
        if type(row) is not dict or type(row.get("index")) is not int or row["index"] < 0:
            raise EvidenceError("vector assertion row lacks a nonnegative frozen index")
        if row["index"] in seen:
            raise EvidenceError("duplicate vector assertion frozen index")
        seen.add(row["index"])
        if type(row.get("assertion")) is not str:
            raise EvidenceError("vector assertion row lacks frozen text")
        if row.get("status") not in VECTOR_STATUSES:
            raise EvidenceError("vector assertion status outside closed set")
    forbidden = document.get("forbidden_probes")
    if type(forbidden) is not list:
        raise EvidenceError("vector forbidden probes are not indexed rows")
    forbidden_seen: set[int] = set()
    for row in forbidden:
        if type(row) is not dict or type(row.get("index")) is not int or row["index"] < 0:
            raise EvidenceError("vector forbidden row lacks a nonnegative frozen index")
        if row["index"] in forbidden_seen:
            raise EvidenceError("duplicate vector forbidden frozen index")
        forbidden_seen.add(row["index"])
        if type(row.get("forbidden")) is not str:
            raise EvidenceError("vector forbidden row lacks frozen text")
        if row.get("status") not in ("pass", "fail", "not_run", "not_applicable"):
            raise EvidenceError("vector forbidden status outside closed set")
    external_io = document.get("external_io")
    if type(external_io) is not dict or not (type(external_io.get("observed_count")) is int or external_io.get("observed_count") is None):
        raise EvidenceError("vector result lacks observed external IO count")
    write_tally = document.get("write_tally")
    if type(write_tally) is not dict or type(write_tally.get("observation_window")) is not dict:
        raise EvidenceError("vector result lacks write tally observation window")
    expected = vector_result_digest(document)
    if expected != document.get("result_digest"):
        raise EvidenceError("vector result digest does not match its content")


def write_vector_result_exclusive(directory: Path, vector_id: str, document: dict) -> Path:
    """Write one private vector result with O_EXCL and mode 0600.

    The directory is created private when absent, but an existing run directory or
    file is never overwritten.  The filename is fixed to the vector id so duplicate
    emission in one run fails closed through FileExistsError.
    """
    import os

    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        directory.chmod(0o700)
    except OSError:
        pass
    path = directory / f"{vector_id}.json"
    payload = (json.dumps(document, indent=1, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            fd = -1
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    finally:
        if fd >= 0:
            os.close(fd)
    path.chmod(0o600)
    return path


def vector_public_summary(rows: list[dict]) -> dict:
    """Return the deliberately small public projection: status/count/digest only."""
    ordered = sorted(rows, key=lambda row: row.get("vector_id", ""))
    counts = {status: sum(1 for row in ordered if row.get("status") == status)
              for status in VECTOR_STATUSES}
    projection = {
        "schema": "v29-g3-vector-public-summary-v1",
        "counts": counts,
        "vectors": [{
            "vector_id": row.get("vector_id"),
            "status": row.get("status"),
            "result_digest": row.get("result_digest"),
        } for row in ordered],
    }
    projection["summary_digest"] = digest(b"v29-g3-vector-public-summary-v1\x00", projection)
    return projection


# GC-09 closeout evidence v2.  The v1 receipt/coverage schema above remains the
# historical G3-stage pair; v2 is additive and binds the final closeout inputs.
CLOSEOUT_RECEIPT_SCHEMA = "v29-g3-closeout-receipt-v2"
CLOSEOUT_COVERAGE_SCHEMA = "v29-g3-closeout-coverage-v2"
CLOSEOUT_RECEIPT_DOMAIN = b"v29-g3-closeout-receipt-v2\x00"
CLOSEOUT_COVERAGE_DOMAIN = b"v29-g3-closeout-coverage-v2\x00"
CLOSEOUT_RECEIPT_VERDICTS = ("pass", "partial", "fail", "not_run")
CLOSEOUT_COVERAGE_STATUSES = ("pass", "partial", "fail", "not_run", "not_applicable")
GC_ROWS = tuple(f"GC-{index:02d}" for index in range(1, 12))
G4V2_CHAIN = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12)
FOCUSED_CLOSEOUT_GATES = ("schema_v3", "settlement_projection", "tool_result", "process_wire")
COMPOSER_CLOSEOUT_CHECKS = ("exec_schema", "cordis_projection")


def closeout_receipt_digest(document: dict) -> str:
    material = {key: value for key, value in document.items() if key != "receipt_digest"}
    return digest(CLOSEOUT_RECEIPT_DOMAIN, material)


def closeout_coverage_digest(document: dict) -> str:
    material = {key: value for key, value in document.items() if key != "coverage_digest"}
    return digest(CLOSEOUT_COVERAGE_DOMAIN, material)


def build_closeout_receipt(*, run_id: str, verdict: str, started_at: str, finished_at: str,
                           final_head: str, tree_digest: str, source_digest: str,
                           environment: dict, applied_versions: list[int], reserved_hole: int,
                           chain_proof_digest: str,
                           stage_results: dict[str, int], regression: dict, vectors: dict,
                           focused_gates: dict, composer_checks: dict,
                           artifact_hashes: dict, cleanup_proof: dict) -> dict:
    payload = {
        "schema": CLOSEOUT_RECEIPT_SCHEMA,
        "gate": "G3-closeout",
        "run_id": run_id,
        "verdict": verdict,
        "started_at": started_at,
        "finished_at": finished_at,
        "final_head": final_head,
        "tree_digest": tree_digest,
        "source_digest": source_digest,
        "environment": environment,
        "applied_chain": {
            "profile": "g4v2",
            "versions": list(applied_versions),
            "reserved_hole": reserved_hole,
            "chain_proof_digest": chain_proof_digest,
        },
        "stages": [{"stage": stage, "cases": int(stage_results.get(stage, 0))}
                   for stage in STAGES],
        "regression": regression,
        "vectors": vectors,
        "focused_gates": focused_gates,
        "composer_checks": composer_checks,
        "artifact_hashes": artifact_hashes,
        "cleanup_proof": cleanup_proof,
    }
    payload["receipt_digest"] = closeout_receipt_digest(payload)
    return payload


def _require_mapping(value: object, label: str) -> dict:
    if type(value) is not dict:
        raise EvidenceError(label)
    return value


def _require_nonempty_string(value: object, label: str) -> None:
    if type(value) is not str or not value:
        raise EvidenceError(label)


def _require_hex64(value: object, label: str) -> None:
    if not _hex64(value):
        raise EvidenceError(label)


def _require_nonnegative_int(value: object, label: str) -> None:
    if type(value) is not int or value < 0:
        raise EvidenceError(label)


def _validate_closeout_environment(environment: object) -> None:
    environment = _require_mapping(environment, "closeout environment binding missing")
    for key in ("python", "rust", "postgresql", "platform"):
        _require_nonempty_string(environment.get(key), f"closeout environment lacks {key}")


def _validate_closeout_regression(regression: object) -> None:
    regression = _require_mapping(regression, "closeout regression binding missing")
    if regression.get("status") != "pass":
        raise EvidenceError("closeout regression binding is not pass")
    for key in ("gates", "cases", "aggregate_commands"):
        if type(regression.get(key)) is not int or regression[key] <= 0:
            raise EvidenceError(f"closeout regression lacks positive {key}")
    if regression.get("aggregate_result") != "pass":
        raise EvidenceError("closeout regression aggregate result is not pass")
    _require_hex64(regression.get("terminal_digest"), "closeout regression terminal digest missing")
    if regression.get("through") != "G3-S8":
        raise EvidenceError("closeout regression does not bind the full G3-S8 scope")
    stage_cases = _require_mapping(regression.get("stage_cases"), "closeout regression stage cases missing")
    if list(stage_cases) != list(STAGES):
        raise EvidenceError("closeout regression stage cases do not cover S0..S8 in order")
    for stage in STAGES:
        if type(stage_cases.get(stage)) is not int or stage_cases[stage] <= 0:
            raise EvidenceError("closeout regression stage case count is not positive")
    if sum(stage_cases.values()) != regression["cases"]:
        raise EvidenceError("closeout regression cases do not equal the S0..S8 stage total")


def _validate_closeout_vectors(vectors: object) -> None:
    vectors = _require_mapping(vectors, "closeout vector binding missing")
    if vectors.get("status") not in CLOSEOUT_COVERAGE_STATUSES:
        raise EvidenceError("closeout vector status outside closed set")
    _require_hex64(vectors.get("manifest_sha256"), "closeout vector manifest sha missing")
    _require_hex64(vectors.get("vector_summary_digest"), "closeout vector summary digest missing")
    _require_hex64(vectors.get("runner_sha256"), "closeout vector runner sha missing")
    _require_nonempty_string(vectors.get("run_id"), "closeout vector run id missing")
    counts = _require_mapping(vectors.get("counts"), "closeout vector counts missing")
    total = 0
    for key in VECTOR_STATUSES:
        _require_nonnegative_int(counts.get(key), f"closeout vector count {key} missing")
        total += counts[key]
    if total != 23:
        raise EvidenceError("closeout vector counts do not bind all 23 frozen vectors")
    if counts["not_applicable"] != 2:
        raise EvidenceError("closeout vector counts do not preserve the two deferred rows")
    _require_nonnegative_int(vectors.get("required_count"), "closeout vector required count missing")
    _require_nonnegative_int(vectors.get("deferred_count"), "closeout vector deferred count missing")
    if vectors["required_count"] != 21 or vectors["deferred_count"] != 2:
        raise EvidenceError("closeout vector required/deferred counts mismatch")


def _validate_focused_result(row: object, label: str, *, cases_required: bool) -> None:
    row = _require_mapping(row, f"closeout focused gate {label} missing")
    if row.get("status") not in CLOSEOUT_COVERAGE_STATUSES:
        raise EvidenceError(f"closeout focused gate {label} status outside closed set")
    if cases_required and row.get("status") == "pass":
        if type(row.get("cases")) is not int or row["cases"] <= 0:
            raise EvidenceError(f"closeout focused gate {label} lacks positive cases")
    _require_hex64(row.get("terminal_digest"), f"closeout focused gate {label} terminal digest missing")


def _validate_closeout_focused(focused: object) -> None:
    focused = _require_mapping(focused, "closeout focused gate binding missing")
    if tuple(sorted(focused)) != tuple(sorted(FOCUSED_CLOSEOUT_GATES)):
        raise EvidenceError("closeout focused gate set mismatch")
    for key in FOCUSED_CLOSEOUT_GATES:
        _validate_focused_result(focused.get(key), key, cases_required=True)


def _validate_closeout_composers(composers: object) -> None:
    composers = _require_mapping(composers, "closeout composer binding missing")
    if tuple(sorted(composers)) != tuple(sorted(COMPOSER_CLOSEOUT_CHECKS)):
        raise EvidenceError("closeout composer check set mismatch")
    for key in COMPOSER_CLOSEOUT_CHECKS:
        _validate_focused_result(composers.get(key), key, cases_required=False)


def _validate_closeout_artifacts(artifacts: object) -> None:
    artifacts = _require_mapping(artifacts, "closeout artifact hash binding missing")
    if not artifacts:
        raise EvidenceError("closeout artifact hash binding is empty")
    for path, sha in artifacts.items():
        _require_nonempty_string(path, "closeout artifact path is not a string")
        _require_hex64(sha, f"closeout artifact hash for {path} missing")


def _validate_closeout_cleanup(cleanup: object) -> None:
    cleanup = _require_mapping(cleanup, "closeout cleanup proof missing")
    if cleanup.get("status") not in CLOSEOUT_COVERAGE_STATUSES:
        raise EvidenceError("closeout cleanup proof status outside closed set")
    _require_hex64(cleanup.get("proof_digest"), "closeout cleanup proof digest missing")
    refs = cleanup.get("evidence_refs")
    if type(refs) is not list or not refs or any(type(ref) is not str or not ref for ref in refs):
        raise EvidenceError("closeout cleanup proof lacks evidence references")
    facts = cleanup.get("facts")
    if type(facts) is not dict:
        raise EvidenceError("closeout cleanup proof lacks verifiable facts")
    if digest(b"v29-g3-closeout-cleanup-proof-v1\x00", facts) != cleanup.get("proof_digest"):
        raise EvidenceError("closeout cleanup proof digest does not match its facts")


def validate_closeout_receipt(receipt: dict) -> None:
    if type(receipt) is not dict or receipt.get("schema") != CLOSEOUT_RECEIPT_SCHEMA:
        raise EvidenceError("closeout receipt schema id")
    if receipt.get("gate") != "G3-closeout":
        raise EvidenceError("closeout receipt gate id")
    _require_nonempty_string(receipt.get("run_id"), "closeout receipt lacks run_id")
    if receipt.get("verdict") not in CLOSEOUT_RECEIPT_VERDICTS:
        raise EvidenceError("closeout receipt verdict outside closed set")
    for key in ("started_at", "finished_at"):
        _require_nonempty_string(receipt.get(key), f"closeout receipt lacks {key}")
    final_head = receipt.get("final_head")
    if type(final_head) is not str or len(final_head) != 40 or any(char not in HEX64 for char in final_head):
        raise EvidenceError("closeout receipt lacks full final HEAD")
    _require_hex64(receipt.get("tree_digest"), "closeout receipt tree digest missing")
    _require_hex64(receipt.get("source_digest"), "closeout receipt source digest missing")
    _validate_closeout_environment(receipt.get("environment"))
    chain = _require_mapping(receipt.get("applied_chain"), "closeout applied chain missing")
    if chain.get("profile") != "g4v2" or tuple(chain.get("versions") or ()) != G4V2_CHAIN:
        raise EvidenceError("closeout applied chain is not the complete g4v2 chain")
    if chain.get("reserved_hole") != 6:
        raise EvidenceError("closeout applied chain does not reserve hole 6")
    _require_hex64(chain.get("chain_proof_digest"), "closeout applied chain proof digest missing")
    stages = receipt.get("stages")
    if type(stages) is not list or [row.get("stage") if type(row) is dict else None for row in stages] != list(STAGES):
        raise EvidenceError("closeout receipt does not cover S0..S8 in order")
    for row in stages:
        if type(row) is not dict:
            raise EvidenceError("closeout stage row is not an object")
        _require_nonnegative_int(row.get("cases"), "closeout stage case count is invalid")
    _validate_closeout_regression(receipt.get("regression"))
    regression_stage_cases = receipt["regression"]["stage_cases"]
    if {row["stage"]: row["cases"] for row in stages} != regression_stage_cases:
        raise EvidenceError("closeout top-level stage counts do not match the regression binding")
    _validate_closeout_vectors(receipt.get("vectors"))
    _validate_closeout_focused(receipt.get("focused_gates"))
    _validate_closeout_composers(receipt.get("composer_checks"))
    _validate_closeout_artifacts(receipt.get("artifact_hashes"))
    _validate_closeout_cleanup(receipt.get("cleanup_proof"))
    if closeout_receipt_digest(receipt) != receipt.get("receipt_digest"):
        raise EvidenceError("closeout receipt digest does not match its content")


def build_closeout_coverage(*, run_id: str, receipt_digest: str, rows: list[dict]) -> dict:
    payload = {
        "schema": CLOSEOUT_COVERAGE_SCHEMA,
        "run_id": run_id,
        "receipt_digest": receipt_digest,
        "rows": rows,
        "counts": {status: sum(1 for row in rows if row.get("status") == status)
                   for status in CLOSEOUT_COVERAGE_STATUSES},
    }
    payload["coverage_digest"] = closeout_coverage_digest(payload)
    return payload


def validate_closeout_coverage(coverage: dict) -> None:
    if type(coverage) is not dict or coverage.get("schema") != CLOSEOUT_COVERAGE_SCHEMA:
        raise EvidenceError("closeout coverage schema id")
    _require_nonempty_string(coverage.get("run_id"), "closeout coverage lacks run_id")
    _require_hex64(coverage.get("receipt_digest"), "closeout coverage lacks receipt digest binding")
    rows = coverage.get("rows")
    if type(rows) is not list or [row.get("gc_id") if type(row) is dict else None for row in rows] != list(GC_ROWS):
        raise EvidenceError("closeout coverage does not contain GC-01..GC-11 in order")
    for row in rows:
        if row.get("status") not in CLOSEOUT_COVERAGE_STATUSES:
            raise EvidenceError(f"closeout coverage {row.get('gc_id')} status outside closed set")
        refs = row.get("evidence_refs")
        if type(refs) is not list or not refs or any(type(ref) is not str or not ref for ref in refs):
            raise EvidenceError(f"closeout coverage {row.get('gc_id')} lacks evidence references")
    counts = coverage.get("counts")
    if type(counts) is not dict:
        raise EvidenceError("closeout coverage counts missing")
    for status in CLOSEOUT_COVERAGE_STATUSES:
        expected = sum(1 for row in rows if row.get("status") == status)
        if counts.get(status) != expected:
            raise EvidenceError("closeout coverage counts do not partition rows")
    if closeout_coverage_digest(coverage) != coverage.get("coverage_digest"):
        raise EvidenceError("closeout coverage digest does not match its content")


def write_closeout_pair(directory: Path, run_id: str, receipt: dict, coverage: dict) -> tuple[Path, Path]:
    """Write the v2 pair append-only and validate both documents after readback."""
    validate_closeout_receipt(receipt)
    validate_closeout_coverage(coverage)
    if run_id != receipt.get("run_id") or run_id != coverage.get("run_id"):
        raise EvidenceError("closeout pair run id does not match both documents")
    if coverage.get("receipt_digest") != receipt.get("receipt_digest"):
        raise EvidenceError("closeout coverage is not digest-bound to its receipt")
    for name in (f"{run_id}-g3-closeout-receipt.json", f"{run_id}-g3-closeout-coverage.json"):
        if not name or Path(name).name != name or "\\" in name or "\x00" in name:
            raise EvidenceError("closeout evidence filename is not a safe single path component")
    receipt_path = write_private_exclusive(
        directory, f"{run_id}-g3-closeout-receipt.json", receipt, validate_closeout_receipt)
    coverage_path = write_private_exclusive(
        directory, f"{run_id}-g3-closeout-coverage.json", coverage, validate_closeout_coverage)
    return receipt_path, coverage_path
