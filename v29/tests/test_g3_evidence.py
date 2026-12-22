#!/usr/bin/env python3
"""V29 G3-S8 gate (3/4): the G3 receipt and coverage are self-verifying."""
from __future__ import annotations

import copy
import json
import stat
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from v29 import g3_evidence as evidence  # noqa: E402

CASES = 0
FROZEN = "f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978"


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _receipt(**overrides) -> dict:
    kwargs = dict(run_id="run-1", stage_results={stage: 10 for stage in evidence.STAGES},
                  verdict="pass", started_at="a", finished_at="b", commit="c0ffee",
                  applied_versions=[1, 2, 3, 4, 5, 7, 8], reserved_hole=6,
                  execution_sha256=FROZEN)
    kwargs.update(overrides)
    return evidence.build_receipt(**kwargs)


def _hex(char: str) -> str:
    return char * 64


def _closeout_receipt(**overrides) -> dict:
    regression = {
        "status": "pass", "through": "G3-S8", "gates": 24, "cases": 1170,
        "aggregate_commands": 19, "aggregate_result": "pass",
        "terminal_digest": _hex("1"), "stage_cases": {stage: 130 for stage in evidence.STAGES},
        "frozen_result": "pass",
    }
    vectors = {
        "status": "pass", "run_id": "vectors-1", "manifest_sha256": _hex("2"),
        "vector_summary_digest": _hex("3"), "runner_sha256": _hex("4"),
        "counts": {"pass": 21, "fail": 0, "not_run": 0, "not_applicable": 2},
        "required_count": 21, "deferred_count": 2,
    }
    focused = {
        key: {"status": "pass", "cases": 7, "terminal_digest": _hex(hexdigit)}
        for key, hexdigit in zip(evidence.FOCUSED_CLOSEOUT_GATES, "5678")
    }
    composers = {
        key: {"status": "pass", "terminal_digest": _hex(hexdigit)}
        for key, hexdigit in zip(evidence.COMPOSER_CLOSEOUT_CHECKS, "9a")
    }
    cleanup_facts = {"basis": "test cleanup facts", "status": "pass"}
    kwargs = dict(
        run_id="closeout-test", verdict="pass", started_at="start", finished_at="finish",
        final_head="b" * 40, tree_digest=_hex("c"), source_digest=_hex("d"),
        environment={"python": "3.12", "rust": "rustc test", "postgresql": "PostgreSQL 18",
                     "platform": "test-platform"},
        applied_versions=list(evidence.G4V2_CHAIN), reserved_hole=6,
        chain_proof_digest=_hex("5"),
        stage_results={stage: 130 for stage in evidence.STAGES},
        regression=regression, vectors=vectors, focused_gates=focused,
        composer_checks=composers, artifact_hashes={"v29/g3_evidence.py": _hex("e")},
        cleanup_proof={"status": "pass",
                       "proof_digest": evidence.digest(b"v29-g3-closeout-cleanup-proof-v1\x00", cleanup_facts),
                       "evidence_refs": ["regression:g3_frozen"], "facts": cleanup_facts},
    )
    kwargs.update(overrides)
    return evidence.build_closeout_receipt(**kwargs)


def _closeout_coverage(receipt: dict) -> dict:
    rows = [
        {"gc_id": gc_id, "status": "partial" if gc_id in {"GC-05", "GC-06", "GC-07", "GC-08", "GC-09"} else "pass",
         "evidence_refs": ["test-evidence:" + gc_id]}
        for gc_id in evidence.GC_ROWS
    ]
    for row in rows:
        if row["gc_id"] in {"GC-10", "GC-11"}:
            row["status"] = "not_run"
    return evidence.build_closeout_coverage(
        run_id=receipt["run_id"], receipt_digest=receipt["receipt_digest"], rows=rows)


def expect_evidence_error(label: str, document: dict, validator) -> None:
    try:
        validator(document)
        check(False, label)
    except evidence.EvidenceError:
        check(True, label)


def main() -> int:
    global CASES
    CASES = 0

    # 1. A well-formed receipt validates and names its own schema.
    receipt = _receipt()
    evidence.validate_receipt(receipt)
    check(receipt["schema"] == "v29-g3-receipt-v1", "the receipt has its own schema id")
    check(len(receipt["stages"]) == 9, "the receipt covers nine stages")
    check([row["stage"] for row in receipt["stages"]] == list(evidence.STAGES),
          "the stages are in order")
    check(receipt["applied_versions"] == [1, 2, 3, 4, 5, 7, 8], "the applied chain is recorded")
    check(receipt["reserved_hole"] == 6, "the reserved hole is named")

    # 2. Any content change breaks the digest.
    tampered = copy.deepcopy(receipt)
    tampered["stages"][0]["cases"] = 11
    try:
        evidence.validate_receipt(tampered)
        check(False, "a tampered receipt must not validate")
    except evidence.EvidenceError:
        check(True, "a tampered receipt is rejected")

    # 3. The frozen G1 digest cannot change.
    bad_frozen = _receipt(execution_sha256="0" * 64)
    try:
        evidence.validate_receipt(bad_frozen)
        check(False, "a changed G1 digest must not validate")
    except evidence.EvidenceError:
        check(True, "a changed G1 digest is rejected")

    # 4. Domain separation: the same content under two domains gives two digests.
    receipt_digest = evidence.digest(evidence.RECEIPT_DOMAIN, {"x": 1})
    coverage_digest = evidence.digest(evidence.COVERAGE_DOMAIN, {"x": 1})
    check(receipt_digest != coverage_digest, "the two domains are separated")

    # 5. Coverage validates and counts its verdicts.
    coverage = evidence.build_coverage(rows=[
        {"row": "a", "verdict": "pass"},
        {"row": "b", "verdict": "partial"},
        {"row": "c", "verdict": "not_run"},
        {"row": "d", "verdict": "not_applicable"},
    ])
    evidence.validate_coverage(coverage)
    check(coverage["counts"] == {"pass": 1, "partial": 1, "not_run": 1, "not_applicable": 1},
          f"the counts partition the rows, saw {coverage['counts']}")

    # 6. An unknown verdict is refused at build time.
    try:
        evidence.build_coverage(rows=[{"row": "a", "verdict": "probably"}])
        check(False, "an unknown verdict must be refused")
    except evidence.EvidenceError:
        check(True, "an unknown verdict is refused")

    # 7. A tampered coverage digest is rejected.
    tampered_coverage = copy.deepcopy(coverage)
    tampered_coverage["rows"][0]["verdict"] = "not_run"
    try:
        evidence.validate_coverage(tampered_coverage)
        check(False, "a tampered coverage must not validate")
    except evidence.EvidenceError:
        check(True, "a tampered coverage is rejected")

    # 8. The additive v2 closeout receipt validates its complete binding shape.
    closeout = _closeout_receipt()
    evidence.validate_closeout_receipt(closeout)
    check(closeout["schema"] == "v29-g3-closeout-receipt-v2", "v2 receipt schema id")
    check(closeout["applied_chain"]["profile"] == "g4v2", "v2 receipt binds the g4v2 profile")
    check(closeout["applied_chain"]["versions"] == list(evidence.G4V2_CHAIN),
          "v2 receipt binds the complete g4v2 migration chain")
    check(closeout["applied_chain"]["reserved_hole"] == 6, "v2 receipt binds reserved hole 6")
    check(closeout["vectors"]["counts"]["pass"] == 21 and closeout["vectors"]["counts"]["not_applicable"] == 2,
          "v2 receipt binds pass/deferred vector counts")

    # 9. Any v2 content tamper breaks the v2 receipt digest.
    tampered_closeout = copy.deepcopy(closeout)
    tampered_closeout["regression"]["cases"] += 1
    expect_evidence_error("a tampered v2 receipt is rejected", tampered_closeout,
                          evidence.validate_closeout_receipt)

    # 10. A missing vector binding is rejected even when the outer digest is resealed.
    missing_vector = copy.deepcopy(closeout)
    del missing_vector["vectors"]
    missing_vector["receipt_digest"] = evidence.closeout_receipt_digest(missing_vector)
    expect_evidence_error("a v2 receipt without vector binding is rejected", missing_vector,
                          evidence.validate_closeout_receipt)

    # 11. A missing regression binding is rejected even when the outer digest is resealed.
    missing_regression = copy.deepcopy(closeout)
    missing_regression["regression"] = {}
    missing_regression["receipt_digest"] = evidence.closeout_receipt_digest(missing_regression)
    expect_evidence_error("a v2 receipt without regression binding is rejected", missing_regression,
                          evidence.validate_closeout_receipt)

    # 12. The v2 coverage binds exactly GC-01..GC-11 and detects digest tampering.
    closeout_coverage = _closeout_coverage(closeout)
    evidence.validate_closeout_coverage(closeout_coverage)
    check([row["gc_id"] for row in closeout_coverage["rows"]] == list(evidence.GC_ROWS),
          "v2 coverage contains GC-01..GC-11 in order")
    check(all(row["evidence_refs"] for row in closeout_coverage["rows"]),
          "every v2 coverage row carries evidence references")
    tampered_gc = copy.deepcopy(closeout_coverage)
    tampered_gc["rows"][0]["status"] = "not_run"
    expect_evidence_error("a tampered v2 coverage is rejected", tampered_gc,
                          evidence.validate_closeout_coverage)

    # 13. v2 evidence is append-only O_EXCL/0600, read back, and revalidated.
    with tempfile.TemporaryDirectory(prefix="v29-g3-closeout-evidence-test-") as temporary:
        directory = Path(temporary) / "receipts"
        receipt_path, coverage_path = evidence.write_closeout_pair(
            directory, closeout["run_id"], closeout, closeout_coverage)
        check(stat.S_IMODE(receipt_path.stat().st_mode) == 0o600, "v2 receipt file is 0600")
        check(stat.S_IMODE(coverage_path.stat().st_mode) == 0o600, "v2 coverage file is 0600")
        check(stat.S_IMODE(directory.stat().st_mode) == 0o700, "v2 evidence directory is 0700")
        evidence.validate_closeout_receipt(json.loads(receipt_path.read_text()))
        before = receipt_path.read_bytes()
        try:
            evidence.write_closeout_pair(directory, closeout["run_id"], closeout, closeout_coverage)
            check(False, "an O_EXCL rerun must refuse to overwrite evidence")
        except FileExistsError:
            check(True, "an O_EXCL rerun refuses to overwrite evidence")
        check(receipt_path.read_bytes() == before, "the refused rerun leaves the first evidence bytes intact")

    print(f"[passed] v29 g3 evidence; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
