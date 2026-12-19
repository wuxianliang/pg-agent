#!/usr/bin/env python3
"""V29 G3-S8 gate (3/4): the G3 receipt and coverage are self-verifying."""
from __future__ import annotations

import copy
import sys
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

    print(f"[passed] v29 g3 evidence; cases={CASES}; stage=G3-S8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
