#!/usr/bin/env python3
"""Offline fixture-positive/negative validation for the W9 Lane E skeleton.

No pytest, network, database, provider, upstream gate, authoritative gate, or dry-run
rehearsal. The synthetic package is built in a temporary directory under
v26/w9/validate and removed after the run.
"""

from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from v26.w9.validate.bundle import load_bundle  # noqa: E402
from v26.w9.validate.checks import run_checks  # noqa: E402
from v26.w9.validate.common import AUTHORITATIVE_TOKEN, dump_json  # noqa: E402
from v26.w9.validate.fixture_factory import build_positive_fixture  # noqa: E402
from v26.w9.run_checks import load_required_inputs  # noqa: E402

TMP_ROOT = Path(__file__).resolve().parent / ".fixture-tmp"


def _write_json(root: Path, rel: str, doc: Any) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(doc), encoding="utf-8")


def _read_json(root: Path, rel: str) -> dict[str, Any]:
    return json.loads((root / rel).read_text(encoding="utf-8"))


def _bundle(layout: dict[str, Any], *, dry_outputs: list[str] | None = None):
    return load_bundle(
        layout["root"],
        layout["run_id"],
        layout["artifact_paths"],
        verdict_md_path=layout["verdict_md_path"],
        readme_path=layout["readme_path"],
        handoff_path=layout.get("handoff_path"),
        dry_run=False,
        dry_run_outputs=dry_outputs if dry_outputs is not None else layout.get("dry_run_outputs", []),
        written_paths=layout.get("written_paths", []),
        fixture_label="synthetic-positive",
    )


def _clone_positive(source_layout: dict[str, Any], destination: Path) -> dict[str, Any]:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True)
    target_root = destination / "repo"
    shutil.copytree(source_layout["root"], target_root)
    layout = copy.deepcopy(source_layout)
    layout["root"] = target_root
    return layout


def mutate_malformed_verdict(layout: dict[str, Any]) -> dict[str, Any]:
    (layout["root"] / layout["artifact_paths"]["verdict"]).write_text("{not-json\n", encoding="utf-8")
    return {}


def mutate_missing_lane_d_input(layout: dict[str, Any]) -> dict[str, Any]:
    (layout["root"] / layout["artifact_paths"]["lane_d_verdict_input"]).unlink()
    return {}


def mutate_missing_decisions(layout: dict[str, Any]) -> dict[str, Any]:
    (layout["root"] / layout["artifact_paths"]["decisions"]).unlink()
    return {}


def mutate_missing_next_steps(layout: dict[str, Any]) -> dict[str, Any]:
    (layout["root"] / layout["artifact_paths"]["next_steps"]).unlink()
    return {}


def mutate_unsupported_recommendation(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["next_steps"]
    doc = _read_json(layout["root"], rel)
    doc["recommendations"][0]["source_refs"] = []
    _write_json(layout["root"], rel, doc)
    return {}


def mutate_authorization_bearing_recommendation(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["next_steps"]
    doc = _read_json(layout["root"], rel)
    doc["recommendations"][0]["action"] = "You are authorized to implement now and deploy to production."
    _write_json(layout["root"], rel, doc)
    return {}


def mutate_missing_b1_sections(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["verdict_md_path"]
    path = layout["root"] / rel
    text = path.read_text(encoding="utf-8")
    text = text.replace("## W9 Decision Log", "## Decision Log").replace("## Recommended Next Steps", "## Next Steps")
    path.write_text(text, encoding="utf-8")
    return {}


def mutate_link_only_b1_sections(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["verdict_md_path"]
    text = """# Synthetic W9 Feasibility Verdict Fixture

`v26/designs/feasibility-verdict-2026-12-05.md` is cited as the historical 2026-12-05 verdict. This synthetic document supersedes it only as the current adjudication shape while the historical document is preserved as history and not overwritten or rewritten.

## W9 Decision Log

See [decisions.json](../w9/evidence/w9-fixture-positive/decisions.json).

## Recommended Next Steps

See [next-steps.json](../w9/evidence/w9-fixture-positive/next-steps.json).
"""
    (layout["root"] / rel).write_text(text, encoding="utf-8")
    return {}


def mutate_dry_run_path_escape(layout: dict[str, Any]) -> dict[str, Any]:
    return {"dry_outputs": [f"v26/w9/evidence/{layout['run_id']}/dry-diagnostic.json"]}


def mutate_dry_authoritative_reference(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["index"]
    doc = _read_json(layout["root"], rel)
    doc["dry_run_diagnostic_reference"] = "v26/w9/.build/w9-dry-evidence/w9-fixture-positive/diagnostic.json"
    _write_json(layout["root"], rel, doc)
    return {}


def mutate_carried_gap_closed(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["open_gap_registry"]
    doc = _read_json(layout["root"], rel)
    for gap in doc["gaps"]:
        if gap["id"] == "W6-MISS-09":
            gap["status"] = "closed"
            gap["non_closed"] = False
            gap["closure_evidence_refs"] = [{"path": "v26/w7/README.md", "sha256": "0" * 64, "bytes": 0, "availability": "present", "role": "illegitimate_later_green_citation"}]
    _write_json(layout["root"], rel, doc)
    return {}


def mutate_w8_true_inferred(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["verdict"]
    doc = _read_json(layout["root"], rel)
    inspection = doc["w8_commit_branch_inspection"]
    inspection["commit_in_flight_committed_branch_hit"] = True
    replacement = copy.deepcopy(inspection["evidence_refs"][0])
    replacement.pop("case_id", None)
    replacement.pop("matrix_cell", None)
    replacement["role"] = "inference_only_not_case_evidence"
    inspection["evidence_refs"] = [replacement]
    _write_json(layout["root"], rel, doc)
    return {}


def mutate_protected_upstream_hash(layout: dict[str, Any]) -> dict[str, Any]:
    path = layout["root"] / "v26/w7/README.md"
    path.write_text(path.read_text(encoding="utf-8") + "mutation after baseline\n", encoding="utf-8")
    return {}


def mutate_protected_directory_to_file(layout: dict[str, Any]) -> dict[str, Any]:
    path = layout["root"] / "v26/contracts/__pycache__"
    path.rmdir()
    path.write_text("not a directory anymore\n", encoding="utf-8")
    return {}


def mutate_protected_missing_directory_present(layout: dict[str, Any]) -> dict[str, Any]:
    (layout["root"] / "v26/w2/handoff").mkdir(parents=True)
    return {}


def mutate_generated_catalog_hash(layout: dict[str, Any]) -> dict[str, Any]:
    path = layout["root"] / layout["artifact_paths"]["lane_a_source_pins"]
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    return {}


def mutate_non_file_pin_fabricated_hash(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["source_pins"]
    doc = _read_json(layout["root"], rel)
    pin = next(pin for pin in doc["pins"] if pin["path"] == "v26/contracts/__pycache__")
    pin["sha256"] = "0" * 64
    pin["bytes"] = 0
    _write_json(layout["root"], rel, doc)
    return {}


def mutate_production_readiness_claim(layout: dict[str, Any]) -> dict[str, Any]:
    path = layout["root"] / layout["verdict_md_path"]
    path.write_text(path.read_text(encoding="utf-8") + "\nProduction readiness is granted.\n", encoding="utf-8")
    return {}


def mutate_missing_prerequisite_coverage(layout: dict[str, Any]) -> dict[str, Any]:
    rel = layout["artifact_paths"]["next_steps"]
    doc = _read_json(layout["root"], rel)
    # Remove the final verdict-condition prerequisite. Since it is last, IDs remain contiguous.
    doc["recommendations"] = doc["recommendations"][:-1]
    _write_json(layout["root"], rel, doc)
    return {}


MUTATIONS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "malformed_verdict": mutate_malformed_verdict,
    "missing_lane_d_input": mutate_missing_lane_d_input,
    "missing_decisions": mutate_missing_decisions,
    "missing_next_steps": mutate_missing_next_steps,
    "unsupported_recommendation": mutate_unsupported_recommendation,
    "authorization_bearing_recommendation": mutate_authorization_bearing_recommendation,
    "missing_b1_sections": mutate_missing_b1_sections,
    "link_only_b1_sections": mutate_link_only_b1_sections,
    "dry_run_path_escape": mutate_dry_run_path_escape,
    "dry_authoritative_reference": mutate_dry_authoritative_reference,
    "carried_gap_closed": mutate_carried_gap_closed,
    "w8_true_inferred": mutate_w8_true_inferred,
    "protected_upstream_hash_mutation": mutate_protected_upstream_hash,
    "protected_directory_to_file": mutate_protected_directory_to_file,
    "protected_missing_directory_present": mutate_protected_missing_directory_present,
    "generated_catalog_hash_mutation": mutate_generated_catalog_hash,
    "non_file_pin_fabricated_hash": mutate_non_file_pin_fabricated_hash,
    "production_readiness_claim": mutate_production_readiness_claim,
    "missing_formal_prerequisite_coverage": mutate_missing_prerequisite_coverage,
}


def _negative_manifest() -> list[dict[str, str]]:
    path = Path(__file__).resolve().parent / "fixtures" / "negative-cases.json"
    return json.loads(path.read_text(encoding="utf-8"))["fixtures"]


def positive() -> int:
    if TMP_ROOT.exists():
        shutil.rmtree(TMP_ROOT)
    layout = build_positive_fixture(TMP_ROOT / "positive")
    bundle = _bundle(layout)
    result = run_checks(bundle)
    counts = result["check_counts"]
    token_in_result = AUTHORITATIVE_TOKEN in json.dumps(result, ensure_ascii=False)
    print(
        "FIXTURE POSITIVE "
        f"validation_green={str(result['green']).lower()} "
        f"pass={counts['pass']} fail={counts['fail']} missing={counts['missing']} "
        f"not_applicable={counts['not_applicable']} authoritative_token_emitted={str(token_in_result).lower()}"
    )
    if not result["green"]:
        for check in result["checks"]:
            if check["errors"]:
                print(f"{check['check_id']}:")
                for error in check["errors"][:20]:
                    print(f"- {error}")
                if len(check["errors"]) > 20:
                    print(f"- ... {len(check['errors']) - 20} more")
    source_doc = _read_json(layout["root"], layout["artifact_paths"]["source_pins"])
    pin_by_path = {pin["path"]: pin for pin in source_doc["pins"]}
    manifest_by_path = {entry["path"]: entry for entry in source_doc["protected_input_hash_manifest"]["entries"]}
    semantic_errors: list[str] = []
    directory_pin = pin_by_path.get("v26/contracts/__pycache__", {})
    if not (
        directory_pin.get("availability") == "non_file"
        and directory_pin.get("entry_type") == "directory"
        and directory_pin.get("hash_status") == "not_hashed_excluded"
        and directory_pin.get("sha256") is None
        and directory_pin.get("bytes") is None
        and manifest_by_path.get("v26/contracts/__pycache__", {}).get("status") == "non_file_excluded"
    ):
        semantic_errors.append("protected directory is not truthfully non_file_excluded with null hash/bytes")
    missing_pin = pin_by_path.get("v26/w2/handoff", {})
    if not (
        missing_pin.get("availability") == "missing"
        and missing_pin.get("sha256") is None
        and missing_pin.get("bytes") is None
        and manifest_by_path.get("v26/w2/handoff", {}).get("status") == "missing"
    ):
        semantic_errors.append("protected missing directory is not truthfully missing with null hash/bytes")
    for rel in (
        "v26/w9/inventory/generated/baseline-inventory.json",
        "v26/w9/inventory/generated/baseline-source-pins.json",
        "v26/w9/README.md",
        "v26/w9/run_checks.py",
        layout["verdict_md_path"],
    ):
        pin = pin_by_path.get(rel, {})
        if pin.get("availability") != "present" or not pin.get("sha256") or not isinstance(pin.get("bytes"), int):
            semantic_errors.append(f"W9 current source/generated artifact absent from catalog: {rel}")
    forbidden_catalog_entries = [
        rel
        for rel in pin_by_path
        if rel.startswith(("v26/w9/evidence/", "v26/w9/handoff/", "v26/w9/.build/"))
        or (rel.startswith("v26/w9/") and "__pycache__" in Path(rel).parts)
    ]
    if forbidden_catalog_entries:
        semantic_errors.append(f"excluded W9 subtree present in catalog: {forbidden_catalog_entries}")
    for error in semantic_errors:
        print(f"SEMANTIC {error}")
    shutil.rmtree(TMP_ROOT, ignore_errors=True)
    return 0 if result["green"] and not token_in_result and not semantic_errors else 1


def negative() -> int:
    if TMP_ROOT.exists():
        shutil.rmtree(TMP_ROOT)
    positive_layout = build_positive_fixture(TMP_ROOT / "positive-template")
    failures = []
    total_errors = 0
    for fixture in _negative_manifest():
        layout = _clone_positive(positive_layout, TMP_ROOT / fixture["id"])
        overrides = MUTATIONS[fixture["operation"]](layout)
        bundle = _bundle(layout, dry_outputs=overrides.get("dry_outputs"))
        result = run_checks(bundle)
        errors = [error for check in result["checks"] for error in check["errors"]]
        total_errors += len(errors)
        matched = any(fixture["expect_error_fragment"] in error for error in errors)
        token_in_result = AUTHORITATIVE_TOKEN in json.dumps(result, ensure_ascii=False)
        closed = (not result["green"]) and bool(errors) and not token_in_result
        print(
            f"{fixture['id']} validation_green={str(result['green']).lower()} "
            f"errors={len(errors)} expected_fragment_matched={str(matched).lower()} "
            f"fail_closed={str(closed).lower()} authoritative_token_emitted={str(token_in_result).lower()}"
        )
        if not matched or not closed:
            failures.append(fixture["id"])
            print(f"  expected fragment: {fixture['expect_error_fragment']}")
            for error in errors[:8]:
                print(f"  - {error}")
    # Directly probe the future gate's input loader without executing the
    # authoritative gate: absent Lane D input must be a pre-write fail-closed error.
    preflight_layout = _clone_positive(positive_layout, TMP_ROOT / "NEG-LANE-D-PREINPUT")
    (preflight_layout["root"] / preflight_layout["artifact_paths"]["lane_d_verdict_input"]).unlink()
    _docs, input_errors = load_required_inputs(preflight_layout["root"])
    preflight_matched = any("Lane D verdict input missing fail-closed" in error for error in input_errors)
    print(
        "NEG-LANE-D-PREINPUT-GATE "
        f"input_errors={len(input_errors)} expected_fragment_matched={str(preflight_matched).lower()} "
        f"fail_closed={str(bool(input_errors) and preflight_matched).lower()} authoritative_token_emitted=false"
    )
    if not preflight_matched:
        failures.append("NEG-LANE-D-PREINPUT-GATE")
    print(
        f"FIXTURE NEGATIVE cases={len(_negative_manifest())} preflight_cases=1 "
        f"total_validation_errors={total_errors} failed_expectations={len(failures)}"
    )
    shutil.rmtree(TMP_ROOT, ignore_errors=True)
    return 1 if failures else 0


def main() -> int:
    if len(sys.argv) != 2 or sys.argv[1] not in {"positive", "negative", "all"}:
        print("usage: python v26/w9/validate/test_fixtures.py positive|negative|all", file=sys.stderr)
        return 2
    mode = sys.argv[1]
    if mode == "positive":
        return positive()
    if mode == "negative":
        return negative()
    positive_rc = positive()
    negative_rc = negative()
    return 0 if positive_rc == 0 and negative_rc == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
