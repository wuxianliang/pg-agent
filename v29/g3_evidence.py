"""G3 receipt and coverage evidence.

G2 owns the migration receipt. G3 needs its own pair because its gates, its stage list
and its deviations are different: reusing the G2 schema would either weaken the frozen
G2 evidence or overstate what G3 proves.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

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


def write_private(directory: Path, name: str, payload: dict) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n")
    path.chmod(0o600)
    return path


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
