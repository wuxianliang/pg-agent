#!/usr/bin/env python3
"""Reusable offline support for W9 Lane B machine registers.

Stdlib only. This module reads Lane A's already generated inventory/source-pin
baselines and never rescans or rehashes upstream evidence trees.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

EVIDENCE_CLASSES = {
    "A_direct_reviewed",
    "B_direct_unreviewed",
    "C_contested",
    "D_corroborating",
    "E_counterevidence",
    "F_context",
}
VERDICT_CATEGORIES = {
    "feasible_spike_only",
    "conditionally_feasible_spike_only",
    "not_feasible_observed_in_spike",
    "insufficient_evidence",
}
FAILURE_KINDS = {
    "red_run",
    "fail_review",
    "known_defect",
    "unresolved_contradiction",
    "missing_probe",
    "stop_condition",
}
OBSERVED_STATUSES = {"red", "fail", "incomplete", "contested", "missing"}
FAILURE_DISPOSITIONS = {
    "closed_by_repair",
    "open_limitation",
    "open_contradiction",
    "accepted_scope_limit",
    "stop_condition_active",
}
NON_CLOSED_GAP_STATUSES = {
    "open_carried",
    "partially_advanced_not_closed",
    "missing_probe_confirmed",
    "open_w9_limitation",
}
PROPOSITIONS = {"P1", "P2", "P3", "P4", "P5"}
DECISION_KINDS = {"verdict_adjudication", "evidence_weight", "gap_disposition", "debt_finalization", "scope_boundary"}

# Exact run IDs required by plan section 6.2. Lane A run coverage is checked
# separately and additionally against baseline-inventory.json.
PLAN_SECTION_6_2_RUN_IDS = [
    "w2-20261205T023710Z-52142x458000",
    "w2-20261205T023819Z-58731x833000",
    "w2-20261205T023944Z-63002x786000",
    "w2-20261205T024109Z-66824x118000",
    "w2-20261205T024206Z-69744x724000",
    "w2-20261205T024237Z-71345x914000",
    "w3-20261205T052514Z-41722x696000",
    "w3-20261205T052739Z-45848x265000",
    "w3-20261205T053117Z-48525x372000",
    "w3-20261205T053423Z-53500x939000",
    "w3-20261205T053925Z-62700x524000",
    "w3-20261205T060513Z-5308x832000",
    "w3-20261205T060539Z-6539x210000",
    "w3-20261205T060613Z-7575x571000",
    "w3-20261205T060622Z-8200x513000",
    "w3-20261205T060937Z-14004x303000",
    "w3-20261205T061001Z-15033x621000",
    "w3-20261205T061219Z-21290x456000",
    "w3-20261205T061525Z-26339x493000",
    "w3-20261205T061601Z-28283x060000",
    "w3-20261205T062211Z-38831x839000",
    "w3-20261205T062302Z-41883x792000",
    "w3-20261205T063038Z-58445x468000",
    "w3-20261205T065006Z-94182x702000",
    "w4-20261205T094330Z-13643x353000",
    "w4-20261205T094448Z-23803x178000",
    "w4-20261205T094525Z-25720x558000",
    "w4-20261205T094630Z-33217x461000",
    "w4-20261205T095123Z-67790x531000",
    "w4-20261205T095158Z-70208x459000",
    "w4-20261205T095244Z-74240x381000",
    "w4-20261205T101359Z-2952x325000",
    "w4-20261205T104323Z-12605x014000",
    "w4-20261205T105048Z-33534x273000",
    "w4-20261205T125151Z-81757x152000",
    "w4-20261205T125932Z-2603x136000",
    "w4-20261205T135323Z-41196x239000",
    "w4-20261205T140531Z-72855x495000",
    "w4-20261205T141521Z-82917x493000",
    "w4-20261205T165849Z-78643x235000",
    "w6-20261206T152452Z-6251x342000",
    "integration-20261207T124521Z-12980x423223",
    "integration-20261207T134656Z-99523x792372",
    "w7-20261207T184459Z-63364x27fa79",
    "w7-20261207T190326Z-86580xf44c17",
    "w8-20261208T043927Z-4553xb68411",
]


# Exact pass/fail/missing counts transcribed from plan section 6.2 for the
# enumerate-and-preserve W2/W3/W4 red sequences. Values are tuples
# (fail, missing, pass). Integration/W6/W7/W8 entries are validated by exact
# run identity and disposition because the plan describes them qualitatively.
PLAN_SECTION_6_2_EXPECTED_COUNTS = {
    "w2-20261205T023710Z-52142x458000": (0, 64, 0),
    "w2-20261205T023819Z-58731x833000": (0, 64, 0),
    "w2-20261205T023944Z-63002x786000": (8, 34, 22),
    "w2-20261205T024109Z-66824x118000": (5, 32, 27),
    "w2-20261205T024206Z-69744x724000": (11, 7, 46),
    "w2-20261205T024237Z-71345x914000": (11, 3, 50),
    "w3-20261205T052514Z-41722x696000": (0, 113, 0),
    "w3-20261205T052739Z-45848x265000": (0, 113, 0),
    "w3-20261205T053117Z-48525x372000": (0, 113, 0),
    "w3-20261205T053423Z-53500x939000": (0, 113, 0),
    "w3-20261205T053925Z-62700x524000": (0, 113, 0),
    "w3-20261205T060513Z-5308x832000": (0, 113, 0),
    "w3-20261205T060539Z-6539x210000": (0, 113, 0),
    "w3-20261205T060613Z-7575x571000": (0, 113, 0),
    "w3-20261205T060622Z-8200x513000": (0, 101, 360),
    "w3-20261205T060937Z-14004x303000": (3, 90, 368),
    "w3-20261205T061001Z-15033x621000": (0, 90, 393),
    "w3-20261205T061219Z-21290x456000": (0, 78, 753),
    "w3-20261205T061525Z-26339x493000": (0, 66, 1083),
    "w3-20261205T061601Z-28283x060000": (0, 96, 1083),
    "w3-20261205T062211Z-38831x839000": (8, 74, 1097),
    "w3-20261205T062302Z-41883x792000": (2, 103, 1422),
    "w3-20261205T063038Z-58445x468000": (0, 113, 1959),
    "w3-20261205T065006Z-94182x702000": (5, 113, 1822),
    "w4-20261205T094330Z-13643x353000": (4, 45, 10),
    "w4-20261205T094448Z-23803x178000": (4, 45, 10),
    "w4-20261205T094525Z-25720x558000": (0, 36, 23),
    "w4-20261205T094630Z-33217x461000": (0, 35, 24),
    "w4-20261205T095123Z-67790x531000": (3, 47, 9),
    "w4-20261205T095158Z-70208x459000": (0, 20, 39),
    "w4-20261205T095244Z-74240x381000": (0, 16, 43),
    "w4-20261205T101359Z-2952x325000": (0, 16, 43),
    "w4-20261205T104323Z-12605x014000": (100, 91, 594),
    "w4-20261205T105048Z-33534x273000": (50, 11, 724),
    "w4-20261205T125151Z-81757x152000": (182, 89, 768),
    "w4-20261205T125932Z-2603x136000": (122, 7, 910),
    "w4-20261205T135323Z-41196x239000": (101, 12, 974),
    "w4-20261205T140531Z-72855x495000": (40, 12, 1035),
    "w4-20261205T141521Z-82917x493000": (42, 9, 1051),
    "w4-20261205T165849Z-78643x235000": (0, 12, 1060),
}

CARRIED_GAP_IDS = [
    *[f"W6-MISS-{i:02d}" for i in range(2, 10)],
    *[f"V26-INT-MISS-{i:02d}" for i in range(1, 6)],
    *[f"W8-MISS-{i:02d}" for i in range(1, 5)],
]
W9_GAP_IDS = [f"W9-MISS-{i:02d}" for i in range(1, 6)]
REQUIRED_CONTRADICTION_IDS = {
    "CA-W3-R01",
    "CA-W3-R02",
    "CA-W3-R03",
    "CA-W3-R04",
    "CA-W3-R05",
    "CA-W3-HANDOFF-PROVENANCE",
    "CA-W4-LITERAL-OVERLAP-SUBSTITUTION",
    "CA-W6-TOOLCHAIN-INDEPENDENCE",
    "CA-W7-HOST-MEDIATED-ONLY",
    "CA-INT-OFFLINE-ADAPTER-ONLY",
    "CA-W8-COMMIT-BRANCH-UNCERTAINTY",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def find_repo_root() -> Path:
    here = Path(__file__).resolve()
    for candidate in (Path.cwd(), *here.parents):
        if (candidate / "v26").is_dir() and (candidate / "docs").is_dir():
            return candidate
    raise SystemExit("could not locate repository root containing v26/ and docs/")


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load_lane_a(repo_root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    base = repo_root / "v26" / "w9" / "inventory" / "generated"
    inventory = load_json(base / "baseline-inventory.json")
    pins_doc = load_json(base / "baseline-source-pins.json")
    pin_by_path = {p["path"]: p for p in pins_doc["pins"]}
    run_by_id = {r["run_id"]: r for r in inventory["runs"]}
    return inventory, pins_doc, pin_by_path, run_by_id


def lane_a_baseline_refs(repo_root: Path) -> list[dict[str, Any]]:
    refs = []
    for rel in [
        "v26/w9/inventory/generated/baseline-inventory.json",
        "v26/w9/inventory/generated/baseline-source-pins.json",
    ]:
        path = repo_root / rel
        refs.append({
            "path": rel,
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
            "role": "lane_a_baseline_input",
        })
    return refs


def artifact_ref(pin_by_path: dict[str, dict[str, Any]], path: str, **extra: Any) -> dict[str, Any]:
    """Return a source-backed artifact reference using Lane A's pin, not a fresh tree scan."""
    pin = pin_by_path.get(path)
    if pin is None:
        raise KeyError(f"artifact reference is absent from Lane A source pins: {path}")
    out = {
        "ref_type": "artifact",
        "path": path,
        "sha256": pin.get("sha256"),
        "bytes": pin.get("bytes"),
        "availability": pin.get("availability"),
        "protected_input": pin.get("protected_input"),
        "lane_a_evidence_class_hint": pin.get("evidence_class_hint"),
    }
    out.update(extra)
    return out


def summary_ref(pin_by_path: dict[str, dict[str, Any]], run: dict[str, Any], **extra: Any) -> dict[str, Any]:
    path = run.get("summary_path")
    if not path:
        artifacts = run.get("path")
        raise ValueError(f"run has no summary path: {artifacts}")
    return artifact_ref(pin_by_path, path, run_id=run["run_id"], **extra)


def iter_refs(value: Any):
    if isinstance(value, dict):
        if value.get("ref_type") == "artifact":
            yield value
        for child in value.values():
            yield from iter_refs(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_refs(child)


def count_refs(value: Any) -> int:
    return sum(1 for _ in iter_refs(value))


def quote_present(repo_root: Path, path: str, quote: str) -> bool:
    return quote in (repo_root / path).read_text(encoding="utf-8")


def validate_bundle(bundle: dict[str, Any], inventory: dict[str, Any], pin_by_path: dict[str, dict[str, Any]]) -> list[str]:
    """Narrow offline semantic/schema validation for the Lane B generated bundle."""
    errors: list[str] = []

    def err(msg: str) -> None:
        errors.append(msg)

    evidence_map = bundle.get("evidence-map.json", {})
    failure_register = bundle.get("failure-register.json", {})
    gap_registry = bundle.get("open-gap-registry.json", {})
    contradictions = bundle.get("contradiction-annotations.json", {})
    decisions = bundle.get("decision-record-support.json", {})

    if evidence_map.get("schema_version") != "v26-w9-lane-b-evidence-map-v1":
        err("evidence map schema_version mismatch")
    rows = evidence_map.get("propositions", [])
    if sorted(row.get("proposition") for row in rows) != ["P1", "P2", "P3", "P4", "P5"]:
        err("evidence map does not contain exactly P1..P5 rows")
    for row in rows:
        pid = row.get("proposition", "<unknown>")
        pos = row.get("positive_evidence", [])
        adv = row.get("adversarial_evidence", [])
        ctr = row.get("counterevidence", [])
        explanation = row.get("insufficiency_or_missing_side_explanation")
        if (not pos or not adv or not ctr) and not explanation:
            err(f"{pid}: map row lacks explicit positive/adversarial/counterevidence and lacks missing-side explanation")
        for side_name, side in [("positive", pos), ("adversarial", adv)]:
            for ref in side:
                if ref.get("executed") is not True:
                    err(f"{pid}: {side_name} ref {ref.get('ref_id')} is not explicitly executed=true")
        for cls in row.get("controlled_verdict_categories", []):
            if cls not in VERDICT_CATEGORIES:
                err(f"{pid}: uncontrolled verdict category {cls}")
        if "category" in row or "verdict" in row:
            err(f"{pid}: evidence map prematurely carries a verdict/category field")

    p5_row = next((row for row in rows if row.get("proposition") == "P5"), {})
    branch = p5_row.get("w8_commit_branch_inspection")
    if not isinstance(branch, dict):
        err("P5 row lacks w8_commit_branch_inspection")
    else:
        if branch.get("commit_in_flight_committed_branch_hit") is True:
            err("P5 commit_in_flight_committed_branch_hit must not be true in Lane B inputs")
        if branch.get("commit_in_flight_committed_branch_hit") not in {False, "indeterminate"}:
            err("P5 commit_in_flight_committed_branch_hit must be false or indeterminate")
        if not branch.get("evidence_refs"):
            err("P5 commit branch inspection lacks exact evidence refs")
    accounting = p5_row.get("p5_contributor_accounting", {})
    for required_case in ["W8W-04", "W8W-11"]:
        if required_case not in accounting.get("explicitly_not_minimum_p5_evidence", []):
            err(f"P5 accounting does not explicitly exclude {required_case} from minimum P5 evidence")

    if failure_register.get("schema_version") != "v26-w9-lane-b-failure-register-v1":
        err("failure register schema_version mismatch")
    entries = failure_register.get("entries", [])
    ids = set()
    covered_runs = set()
    for entry in entries:
        eid = entry.get("id")
        if eid in ids:
            err(f"duplicate failure-register id {eid}")
        ids.add(eid)
        if entry.get("kind") not in FAILURE_KINDS:
            err(f"{eid}: uncontrolled kind {entry.get('kind')}")
        if entry.get("observed_status") not in OBSERVED_STATUSES:
            err(f"{eid}: uncontrolled observed_status {entry.get('observed_status')}")
        if entry.get("disposition") not in FAILURE_DISPOSITIONS:
            err(f"{eid}: uncontrolled disposition {entry.get('disposition')}")
        if not entry.get("source_refs"):
            err(f"{eid}: missing source_refs")
        if not entry.get("notes"):
            err(f"{eid}: missing notes")
        for ref in entry.get("source_refs", []):
            if ref.get("run_id"):
                covered_runs.add(ref["run_id"])
        for ref in entry.get("repair_or_final_evidence_refs", []):
            if ref.get("run_id"):
                covered_runs.add(ref["run_id"])
        if not set(entry.get("impact_on_P1_P5", [])) <= PROPOSITIONS:
            err(f"{eid}: invalid proposition impact")
    missing_required = sorted(set(PLAN_SECTION_6_2_RUN_IDS) - covered_runs)
    if missing_required:
        err(f"failure register missing section-6.2 run ids: {missing_required}")
    inventory_runs = {r["run_id"] for r in inventory.get("runs", [])}
    missing_inventory = sorted(inventory_runs - covered_runs)
    if missing_inventory:
        err(f"failure register missing Lane A discovered run ids: {missing_inventory}")

    entries_by_run = {entry.get("run_id"): entry for entry in entries if entry.get("run_id")}
    for rid, expected in PLAN_SECTION_6_2_EXPECTED_COUNTS.items():
        entry = entries_by_run.get(rid)
        if not entry:
            continue
        counts = entry.get("summary_counts") or {}
        actual = (
            counts.get("fail", counts.get("failed", 0)) or 0,
            counts.get("missing", counts.get("missing_cases", 0)) or 0,
            counts.get("pass", counts.get("passed", 0)) or 0,
        )
        if actual != expected:
            err(f"{rid}: section-6.2 counts mismatch expected {expected}, got {actual}")

    if gap_registry.get("schema_version") != "v26-w9-lane-b-open-gap-registry-v1":
        err("open-gap registry schema_version mismatch")
    gaps = {g.get("id"): g for g in gap_registry.get("gaps", [])}
    for gid in CARRIED_GAP_IDS + W9_GAP_IDS:
        gap = gaps.get(gid)
        if not gap:
            err(f"missing required gap {gid}")
            continue
        if gap.get("status") not in NON_CLOSED_GAP_STATUSES or gap.get("non_closed") is not True:
            err(f"gap {gid} is closed or has uncontrolled status {gap.get('status')}")
        if not gap.get("meaning") or not gap.get("canonical_quote"):
            err(f"gap {gid} lacks meaning/canonical quote")
    if gaps.get("V26-INT-MISS-04", {}).get("status") != "partially_advanced_not_closed":
        err("V26-INT-MISS-04 must be exactly partially_advanced_not_closed")
    if gaps.get("W8-MISS-02", {}).get("status") != "missing_probe_confirmed":
        err("W8-MISS-02 must be missing_probe_confirmed after final-run inspection")

    if contradictions.get("schema_version") != "v26-w9-lane-b-contradiction-annotations-v1":
        err("contradiction annotations schema_version mismatch")
    annotations = {a.get("id"): a for a in contradictions.get("annotations", [])}
    missing_ca = sorted(REQUIRED_CONTRADICTION_IDS - set(annotations))
    if missing_ca:
        err(f"missing contradiction annotations: {missing_ca}")
    for aid, ann in annotations.items():
        if ann.get("preserved_as_pass") is not False:
            err(f"{aid}: contradiction does not explicitly preserve not-a-pass semantics")
        if not ann.get("canonical_quote"):
            err(f"{aid}: missing canonical quote")

    if decisions.get("schema_version") != "v26-w9-lane-b-decision-record-support-v1":
        err("decision support schema_version mismatch")
    records = decisions.get("records", [])
    if not records:
        err("decision support has no records")
    seen_ids = set()
    for index, rec in enumerate(records, 1):
        expected = f"W9-DEC-{index:03d}"
        if rec.get("id") != expected:
            err(f"decision id sequence mismatch at {index}: got {rec.get('id')} expected {expected}")
        if rec.get("id") in seen_ids:
            err(f"duplicate decision id {rec.get('id')}")
        seen_ids.add(rec.get("id"))
        if rec.get("kind") not in DECISION_KINDS:
            err(f"{rec.get('id')}: uncontrolled decision kind {rec.get('kind')}")
        if not rec.get("non_authorization") or "no implementation or production authority" not in rec.get("non_authorization", ""):
            err(f"{rec.get('id')}: missing explicit non-authorization")
        if not rec.get("rationale") or not rec.get("source_refs"):
            err(f"{rec.get('id')}: missing rationale/source_refs")
        if rec.get("kind") == "verdict_adjudication":
            if "category" in rec or rec.get("decision") != "pending_final_machine_verdict_not_decided_in_lane_b":
                err(f"{rec.get('id')}: verdict scaffold is premature or malformed")

    # Every artifact reference in every generated artifact must resolve to Lane A's pin projection.
    for artifact_name, artifact in bundle.items():
        if not isinstance(artifact, (dict, list)):
            continue
        for ref in iter_refs(artifact):
            path = ref.get("path")
            if path not in pin_by_path:
                err(f"{artifact_name}: reference path absent from Lane A pins: {path}")
            cls = ref.get("evidence_class")
            if cls is not None and cls not in EVIDENCE_CLASSES:
                err(f"{artifact_name}: uncontrolled evidence class {cls} at {path}")

    # Conservative forbidden positive production claim scan. Non-authorization
    # language is expected; only unambiguous affirmative claims are rejected.
    forbidden_fragments = [
        "production readiness is proven",
        "production ready=true",
        "production_authorized\": true",
        "authorizes production",
    ]
    for artifact_name, artifact in bundle.items():
        text = json.dumps(artifact, ensure_ascii=False, sort_keys=True).lower()
        for fragment in forbidden_fragments:
            if fragment in text:
                err(f"{artifact_name}: forbidden affirmative production claim fragment {fragment!r}")
    return errors
