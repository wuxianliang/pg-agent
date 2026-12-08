#!/usr/bin/env python3
"""Narrow offline smoke test for W9 Lane A inventory support.

This is a standalone stdlib script, not pytest. It scans only the tiny fixture
under v26/w9/inventory/fixtures/smoke and performs no network, database, or
upstream gate access.
"""

from __future__ import annotations

import sys
from pathlib import Path

from inventorylib import build_source_pins, scan_spec

FIXTURE_ROOT = Path(__file__).resolve().parent / "fixtures" / "smoke"
EXPECTED_SUMMARY_SHA256 = "13ad7d733fdb0503ffd133a19a4357473d2594c67753ffd02df6acdc44a5052a"
EXPECTED_CASE_SHA256 = "c78ea42d3aa54ee605ae49ee9a6eaa8402a412ddefce55cf054c22ea145e3749"


def fail(message: str) -> int:
    print(f"RESULT FAIL: {message}")
    return 1


def main() -> int:
    specs = [
        {"path": "w2/evidence", "source_class": "lane_evidence", "lane": "w2"},
        {"path": "w2/handoff", "source_class": "lane_handoff", "lane": "w2"},
        {"path": "w2/README.md", "source_class": "lane_readme", "lane": "w2"},
    ]
    artifacts = []
    for spec in specs:
        artifacts.extend(scan_spec(FIXTURE_ROOT, spec))
    by_path = {entry["path"]: entry for entry in artifacts}

    summary = by_path.get("w2/evidence/w2-20261205T030153Z-27505x711000/summary.json")
    case = by_path.get("w2/evidence/w2-20261205T030153Z-27505x711000/cases/W2-01A.json")
    cache = by_path.get("w2/evidence/target")
    missing_handoff = by_path.get("w2/handoff")

    if not summary or summary["sha256"] != EXPECTED_SUMMARY_SHA256 or summary["bytes"] != 35:
        return fail("summary hash/byte pin mismatch")
    if not case or case["sha256"] != EXPECTED_CASE_SHA256 or case["bytes"] != 33:
        return fail("case hash/byte pin mismatch")
    if summary["lane"] != "w2" or summary["run_id"] != "w2-20261205T030153Z-27505x711000":
        return fail("lane/run classification mismatch")
    if summary["evidence_class_hint"] != "B_direct_unreviewed":
        return fail("final W2 evidence-class hint mismatch")
    if not cache or cache["evidence_inclusion"] != "excluded_non_evidentiary_support" or cache["sha256"] is not None:
        return fail("cache exclusion classification mismatch")
    if not missing_handoff or missing_handoff["availability"] != "missing":
        return fail("missing handoff root was not represented")
    if any(entry["availability"] == "unreadable" for entry in artifacts):
        return fail("unexpected unreadable fixture artifact")

    pins = build_source_pins(
        {
            "artifacts": artifacts,
            "generated_utc": "smoke",
            "lane": "smoke",
            "authorization_boundary": "spike_only_not_production",
            "path_format": "fixture_relative_posix",
            "counts": {},
        }
    )
    if len(pins["pins"]) != len(artifacts):
        return fail("source-pin projection cardinality mismatch")

    print(f"RESULT PASS smoke_entries={len(artifacts)} hashed={sum(1 for x in artifacts if x['hash_status'] == 'hashed')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
