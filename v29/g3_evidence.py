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
