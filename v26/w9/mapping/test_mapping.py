#!/usr/bin/env python3
"""Narrow offline validation for W9 Lane B generated machine registers.

Stdlib only; no pytest, network, database, upstream gate execution, or evidence
tree rehashing. Exit 0 means the canonical bundle and mutation fixtures pass.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mappinglib import find_repo_root, load_json, load_lane_a, validate_bundle  # noqa: E402

ARTIFACTS = [
    "evidence-map.json",
    "failure-register.json",
    "open-gap-registry.json",
    "contradiction-annotations.json",
    "decision-record-support.json",
]


def load_bundle(repo: Path) -> dict[str, object]:
    base = repo / "v26" / "w9" / "mapping" / "generated"
    return {name: load_json(base / name) for name in ARTIFACTS}


def entry_mentions_run(entry: dict, run_id: str) -> bool:
    if entry.get("run_id") == run_id:
        return True
    for key in ("source_refs", "repair_or_final_evidence_refs"):
        if any(ref.get("run_id") == run_id for ref in entry.get(key, [])):
            return True
    return False


def apply_fixture(bundle: dict[str, object], fixture: dict) -> dict[str, object]:
    mutated = copy.deepcopy(bundle)
    op = fixture["operation"]
    if op == "remove_failure_run":
        rid = fixture["run_id"]
        entries = mutated["failure-register.json"]["entries"]
        mutated["failure-register.json"]["entries"] = [e for e in entries if not entry_mentions_run(e, rid)]
    elif op == "close_gap":
        gid = fixture["gap_id"]
        for gap in mutated["open-gap-registry.json"]["gaps"]:
            if gap["id"] == gid:
                gap["status"] = "closed"
                gap["non_closed"] = False
    elif op == "empty_p1_evidence_sides":
        row = next(r for r in mutated["evidence-map.json"]["propositions"] if r["proposition"] == "P1")
        row["positive_evidence"] = []
        row["adversarial_evidence"] = []
        row["counterevidence"] = []
        row["insufficiency_or_missing_side_explanation"] = None
    elif op == "assign_premature_verdict":
        row = next(r for r in mutated["evidence-map.json"]["propositions"] if r["proposition"] == fixture["proposition"])
        row["category"] = "feasible_spike_only"
    else:
        raise AssertionError(f"unknown fixture operation {op}")
    return mutated


def validate_exact_case_identifiers(repo: Path, bundle: dict[str, object]) -> list[str]:
    """Check exact upstream case IDs/matrix cells used by summary-backed references."""
    errors: list[str] = []
    evidence_map = bundle["evidence-map.json"]

    w2 = load_json(repo / "v26/w2/evidence/w2-20261205T030153Z-27505x711000/summary.json")
    w3 = load_json(repo / "v26/w3/evidence/w3-20261205T065150Z-96589x299000/summary.json")
    w4 = load_json(repo / "v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json")
    w5 = load_json(repo / "v26/w5/evidence/w5-20261206T055651Z-62778x419000/summary.json")
    w6 = load_json(repo / "v26/w6/evidence/w6-20261206T183938Z-20241x904000/summary.json")

    universes = {
        "w2-20261205T030153Z-27505x711000": {c["case_id"] for c in w2["cases"]},
        "w3-20261205T065150Z-96589x299000": set(w3["case_states"]),
        "w4-20261205T203321Z-59514x324000": set(w4["case_states"]),
        "w5-20261206T055651Z-62778x419000": {c.get("cell_id") or c.get("id") for c in w5["cells"]},
        "w6-20261206T183938Z-20241x904000": set(w6["case_states"]) | set(w6["control_global_cell_states"]),
    }
    w4_constructs = set()
    for state in w4["case_states"].values():
        w4_constructs.update(state.get("construct_required_iterations", {}))

    def walk(value):
        if isinstance(value, dict):
            if value.get("ref_type") == "artifact" and value.get("case_id"):
                rid = value.get("run_id")
                universe = universes.get(rid)
                if universe is not None:
                    cid = value["case_id"]
                    cell = value.get("matrix_cell")
                    if cid not in universe:
                        errors.append(f"{value.get('ref_id')}: case_id {cid!r} absent from exact upstream summary for {rid}")
                    if rid == "w4-20261205T203321Z-59514x324000":
                        if cell and cell != cid and cell not in w4_constructs:
                            errors.append(f"{value.get('ref_id')}: W4 matrix cell {cell!r} absent from exact construct inventory")
                    elif cell and cell != cid and cell not in universe:
                        errors.append(f"{value.get('ref_id')}: matrix cell {cell!r} absent from exact upstream summary for {rid}")
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(evidence_map)
    return errors


def main() -> int:
    repo = find_repo_root()
    inventory, _pins_doc, pin_by_path, _run_by_id = load_lane_a(repo)
    bundle = load_bundle(repo)

    errors = validate_bundle(bundle, inventory, pin_by_path)
    if errors:
        print("canonical bundle validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print("canonical bundle schema/semantic validation: PASS")

    identifier_errors = validate_exact_case_identifiers(repo, bundle)
    if identifier_errors:
        print("exact case/matrix identifier validation failed:")
        for error in identifier_errors:
            print(f"- {error}")
        return 1
    print("exact case/matrix identifier validation: PASS")

    # Verify canonical quoted text is truly present in the cited upstream source.
    quote_errors = []
    for artifact_name, items_key in [
        ("open-gap-registry.json", "gaps"),
        ("contradiction-annotations.json", "annotations"),
    ]:
        for item in bundle[artifact_name][items_key]:
            if item["id"] == "CA-W3-HANDOFF-PROVENANCE":
                matrix_text = (repo / item["source_refs"][0]["path"]).read_text(encoding="utf-8")
                handoff_text = (repo / item["source_refs"][1]["path"]).read_text(encoding="utf-8")
                if "w3-20261205T065150Z-96589x299000" not in matrix_text:
                    quote_errors.append("CA-W3-HANDOFF-PROVENANCE: final run id absent from matrix source")
                if '"run_id": "w3-20261205T065602Z-7313x989000"' not in handoff_text:
                    quote_errors.append("CA-W3-HANDOFF-PROVENANCE: handoff run id absent from handoff source")
                continue
            source = item["source_refs"][0]["path"]
            text = (repo / source).read_text(encoding="utf-8")
            if item["canonical_quote"] not in text:
                quote_errors.append(f"{item['id']}: canonical quote absent from {source}")
    if quote_errors:
        print("canonical quote validation failed:")
        for error in quote_errors:
            print(f"- {error}")
        return 1
    print("canonical quote presence validation: PASS")

    fixture_doc = load_json(repo / "v26" / "w9" / "mapping" / "fixtures" / "negative-fixtures.json")
    fixture_errors = []
    for fixture in fixture_doc["fixtures"]:
        mutated = apply_fixture(bundle, fixture)
        errors = validate_bundle(mutated, inventory, pin_by_path)
        if not any(fixture["expect_error_fragment"] in error for error in errors):
            fixture_errors.append(
                f"{fixture['id']}: expected fragment {fixture['expect_error_fragment']!r}, got {errors!r}"
            )
    if fixture_errors:
        print("negative fixture validation failed:")
        for error in fixture_errors:
            print(f"- {error}")
        return 1
    print(f"negative fixture validation: PASS ({len(fixture_doc['fixtures'])} fixtures)")

    counts = {
        "evidence_map_rows": len(bundle["evidence-map.json"]["propositions"]),
        "failure_entries": len(bundle["failure-register.json"]["entries"]),
        "gap_entries": len(bundle["open-gap-registry.json"]["gaps"]),
        "contradiction_annotations": len(bundle["contradiction-annotations.json"]["annotations"]),
        "decision_records_or_scaffolds": len(bundle["decision-record-support.json"]["records"]),
    }
    print("counts: " + json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
