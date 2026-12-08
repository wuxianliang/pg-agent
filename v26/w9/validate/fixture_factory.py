#!/usr/bin/env python3
"""Synthetic minimal W9 package fixture factory.

The fixture is intentionally self-contained and synthetic: it exercises validator
structure without adjudicating real P1-P5 evidence or writing authoritative W9
artifacts. Files are created only inside the caller-provided temporary root.
"""

from __future__ import annotations

import copy
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from .common import AUTHORIZATION_BOUNDARY, HISTORICAL_VERDICT_MD_PATH, PROPOSITIONS, dump_json
from .materialize import artifact_hash_entry, build_run_source_pins, build_summary, materialize_verdict

RUN_ID = "w9-fixture-positive"

ALL_RUN_IDS = [
    "integration-20261207T124521Z-12980x423223",
    "integration-20261207T134656Z-99523x792372",
    "integration-20261207T152704Z-34454x617822",
    "w2-20261205T023710Z-52142x458000",
    "w2-20261205T023819Z-58731x833000",
    "w2-20261205T023944Z-63002x786000",
    "w2-20261205T024109Z-66824x118000",
    "w2-20261205T024206Z-69744x724000",
    "w2-20261205T024237Z-71345x914000",
    "w2-20261205T024338Z-74332x275000",
    "w2-20261205T024352Z-75126x164000",
    "w2-20261205T024454Z-79266x699000",
    "w2-20261205T024605Z-82965x230000",
    "w2-20261205T025611Z-9811x487000",
    "w2-20261205T025930Z-20414x120000",
    "w2-20261205T030110Z-24807x536000",
    "w2-20261205T030153Z-27505x711000",
    "w2-20261205T030734Z-37372x945000",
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
    "w3-20261205T063246Z-65333x326000",
    "w3-20261205T063445Z-69920x641000",
    "w3-20261205T063718Z-74203x181000",
    "w3-20261205T064428Z-87899x076000",
    "w3-20261205T065006Z-94182x702000",
    "w3-20261205T065150Z-96589x299000",
    "w3-20261205T065602Z-7313x989000",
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
    "w4-20261205T203321Z-59514x324000",
    "w5-20261206T055651Z-62778x419000",
    "w6-20261206T100756Z-73726x988023000",
    "w6-20261206T103807Z-1432x063401000",
    "w6-20261206T152452Z-6251x342000",
    "w6-20261206T183938Z-20241x904000",
    "w7-20261207T184459Z-63364x27fa79",
    "w7-20261207T190326Z-86580xf44c17",
    "w7-20261207T190913Z-92515x722662",
    "w8-20261208T043927Z-4553xb68411",
    "w8-20261208T052014Z-1478xfa7357",
]

REQUIRED_RED_IDS = {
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
}

GAP_STATUSES = {
    "W6-MISS-02": "open_carried",
    "W6-MISS-03": "open_carried",
    "W6-MISS-04": "open_carried",
    "W6-MISS-05": "open_carried",
    "W6-MISS-06": "open_carried",
    "W6-MISS-07": "open_carried",
    "W6-MISS-08": "open_carried",
    "W6-MISS-09": "open_carried",
    "V26-INT-MISS-01": "open_carried",
    "V26-INT-MISS-02": "open_carried",
    "V26-INT-MISS-03": "open_carried",
    "V26-INT-MISS-04": "partially_advanced_not_closed",
    "V26-INT-MISS-05": "open_carried",
    "W8-MISS-01": "open_carried",
    "W8-MISS-02": "missing_probe_confirmed",
    "W8-MISS-03": "open_carried",
    "W8-MISS-04": "open_carried",
    "W9-MISS-01": "open_w9_limitation",
    "W9-MISS-02": "open_w9_limitation",
    "W9-MISS-03": "open_w9_limitation",
    "W9-MISS-04": "open_w9_limitation",
    "W9-MISS-05": "open_w9_limitation",
}

CONTRADICTION_IDS = [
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
]


def _write_text(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _write_json(root: Path, rel: str, value: Any) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(value), encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_positive_fixture(base: Path) -> dict[str, Any]:
    """Build a complete synthetic positive package below base and return its layout."""
    if base.exists():
        shutil.rmtree(base)
    root = base / "repo"
    root.mkdir(parents=True)
    created = "2026-12-08T00:00:00Z"

    source_texts: dict[str, str] = {
        "docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md": "# synthetic W9 plan fixture\n\nThis synthetic source pins controlled boundaries for validator tests.\n",
        "v26/w7/README.md": "# synthetic W7 source\n\nHost-mediated scratch composition source text.\n",
        "v26/w8/README.md": "# synthetic W8 source\n\nTransaction-boundary scratch recovery source text.\n",
        "docs/reviews/v26-w8-implementation-review-2026-12-08.md": "# synthetic W8 review\n\nCOMMIT-in-flight committed branch was not hit; rolled-back branch only.\n",
        HISTORICAL_VERDICT_MD_PATH: "# historical verdict\n\nHistorical 2026-12-05 adjudication preserved as immutable input.\n",
        "v26/w2/evidence/w2-20261205T030153Z-27505x711000/summary.json": "{\"result\":\"green\",\"synthetic\":true}\n",
        "v26/w9/run_checks.py": "# synthetic W9 gate entry point fixture\n",
        "v26/w9/validate/materialize.py": "# synthetic W9 materialization source fixture\n",
        "v26/w9/inventory/generate_inventory.py": "# synthetic W9 inventory generator fixture\n",
    }

    # Per-proposition positive/adversarial/counter case files, plus the W8 branch probe.
    case_paths: dict[tuple[str, str], str] = {}
    for prop in PROPOSITIONS:
        for side in ("positive", "adversarial", "counter"):
            lane = {"P1": "w2", "P2": "w3", "P3": "w4", "P4": "w6", "P5": "w8"}[prop]
            run = {
                "P1": "w2-20261205T030153Z-27505x711000",
                "P2": "w3-20261205T065150Z-96589x299000",
                "P3": "w4-20261205T203321Z-59514x324000",
                "P4": "w6-20261206T183938Z-20241x904000",
                "P5": "w8-20261208T052014Z-1478xfa7357",
            }[prop]
            case = f"{prop}-{side.upper()}-SYNTHETIC"
            rel = f"v26/{lane}/evidence/{run}/cases/{case}.json"
            case_paths[(prop, side)] = rel
            source_texts[rel] = json.dumps({"case_id": case, "executed": True, "synthetic_fixture": True}, sort_keys=True) + "\n"
    commit_case_rel = "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-02.json"
    source_texts[commit_case_rel] = json.dumps(
        {
            "case_id": "W8W-02",
            "executed": True,
            "injection": {"hit_clone_id": "W8W-02-hit1"},
            "recovery": {"branch": "rolled_back_zero_rows"},
            "runtime": {"hit_attempt_records": [{"effect_rows": 0}]},
        },
        sort_keys=True,
    ) + "\n"

    for rel, text in source_texts.items():
        _write_text(root, rel, text)
    (root / "v26/contracts/__pycache__").mkdir(parents=True)

    addendum_rel = "v26/w9/debt/generated/w9-finalization-addendum.md"
    addendum_text = "## 2026-12-08 W9 finalization addendum\n\nSynthetic question-register addendum. Questions are informed but not answered.\n"
    _write_text(root, addendum_rel, addendum_text)
    integration_rel = "v26/integration-debt.md"
    prefix_text = "# integration debt\n\nOriginal protected questions.\n"
    _write_text(root, integration_rel, prefix_text + addendum_text)
    prefix_bytes = prefix_text.encode("utf-8")
    combined_bytes = (prefix_text + addendum_text).encode("utf-8")
    append_result = {
        "schema_version": "v26-w9-integration-debt-append-result-v1",
        "path": integration_rel,
        "operation": "append_only_w9_finalization_addendum",
        "status": "appended",
        "before_sha256": hashlib.sha256(prefix_bytes).hexdigest(),
        "before_bytes": len(prefix_bytes),
        "after_sha256": hashlib.sha256(combined_bytes).hexdigest(),
        "after_bytes": len(combined_bytes),
        "appended_bytes": len(addendum_text.encode("utf-8")),
        "existing_bytes_preserved_byte_identical": True,
        "addendum_occurrences_after": 1,
        "idempotence_marker": "## 2026-12-08 W9 finalization addendum",
        "non_authorization": "Question register only; no implementation or production authority.",
    }
    _write_json(root, "v26/w9/debt/generated/integration-debt-append-result.json", append_result)
    _write_json(
        root,
        "v26/w9/handoff/generated/optional-follow-up-catalog.json",
        {"schema_version": "v26-w9-optional-follow-up-catalog-v1", "authorization_boundary": AUTHORIZATION_BOUNDARY, "entries": []},
    )

    source_file_paths = sorted(source_texts)

    def class_for(rel: str) -> str:
        if "/cases/" in rel or rel.endswith("/summary.json"):
            return "A_direct_reviewed" if "/w8/" in rel else "B_direct_unreviewed"
        if "review" in rel:
            return "A_direct_reviewed"
        return "F_context"

    def ref(rel: str, role: str, evidence_class: str | None = None, **extra: Any) -> dict[str, Any]:
        path = root / rel
        data = path.read_bytes()
        out = {
            "ref_type": "artifact",
            "path": rel,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "availability": "present",
            "protected_input": True,
            "evidence_class": evidence_class or class_for(rel),
            "lane_a_evidence_class_hint": class_for(rel),
            "role": role,
        }
        out.update(extra)
        return out

    def case_ref(prop: str, side: str, role: str) -> dict[str, Any]:
        rel = case_paths[(prop, side)]
        case_id = f"{prop}-{side.upper()}-SYNTHETIC"
        return ref(rel, role, class_for(rel), case_id=case_id, matrix_cell=case_id, executed=True, run_id=rel.split("/")[3])

    commit_ref = ref(
        commit_case_rel,
        "commit_branch_inspection",
        "E_counterevidence",
        case_id="W8W-02",
        matrix_cell="W8W-02",
        executed=True,
        run_id="w8-20261208T052014Z-1478xfa7357",
    )

    plan_ref = ref("docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md", "governing_plan_source", "F_context")
    w7_ref = ref("v26/w7/README.md", "w7_implication_evidence", "D_corroborating")
    w8_ref = ref("v26/w8/README.md", "w8_implication_evidence", "D_corroborating")
    final_summary_ref = ref("v26/w2/evidence/w2-20261205T030153Z-27505x711000/summary.json", "final_repair_summary", "B_direct_unreviewed")
    integration_baseline_ref = {
        "ref_type": "artifact",
        "path": integration_rel,
        "sha256": append_result["before_sha256"],
        "bytes": append_result["before_bytes"],
        "availability": "present",
        "protected_input": True,
        "evidence_class": "F_context",
        "lane_a_evidence_class_hint": "F_context",
        "role": "question_or_boundary_source",
        "pin_semantics": "lane_a_pre_lane_c_baseline_pin",
    }

    # Lane A synthetic inventory and pins.
    inventory_runs = []
    for rid in ALL_RUN_IDS:
        lane = rid.split("-", 1)[0]
        inventory_runs.append(
            {
                "lane": lane,
                "run_id": rid,
                "path": f"v26/{lane}/evidence/{rid}" if lane.startswith("w") else f"v26/integration/evidence/{rid}",
                "availability": "present",
                "run_status_hint": "red_or_incomplete_superseded" if rid in REQUIRED_RED_IDS else "final_or_superseded_green",
                "evidence_class_hint": "E_counterevidence" if rid in REQUIRED_RED_IDS else "B_direct_unreviewed",
                "summary_result": False if rid in REQUIRED_RED_IDS else True,
                "summary_counts": {"pass": 0 if rid in REQUIRED_RED_IDS else 1, "fail": 1 if rid in REQUIRED_RED_IDS else 0, "missing": 0},
            }
        )
    lane_a_inventory = {
        "schema_version": "v26-w9-lane-a-inventory-v1",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "runs": inventory_runs,
        "artifacts": [],
    }
    lane_a_pins = {"schema_version": "v26-w9-lane-a-source-pins-v1", "authorization_boundary": AUTHORIZATION_BOUNDARY, "pins": []}
    for rel in source_file_paths:
        data = (root / rel).read_bytes()
        lane_a_pins["pins"].append(
            {
                "path": rel,
                "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "entry_type": "file",
                "availability": "present",
                "hash_status": "hashed",
                "protected_input": True,
                "evidence_class_hint": class_for(rel),
                "evidence_inclusion": "included",
            }
        )
    # Lane A is intentionally pre-Lane-C for the integration-debt register: its
    # baseline pin is the pre-append prefix, while the final run pin is recomputed
    # after the authorized append-only addendum.
    lane_a_pins["pins"].append(
        {
            "path": integration_rel,
            "sha256": append_result["before_sha256"],
            "bytes": append_result["before_bytes"],
            "entry_type": "file",
            "availability": "present",
            "hash_status": "hashed",
            "protected_input": True,
            "evidence_class_hint": "F_context",
            "evidence_inclusion": "included",
        }
    )
    lane_a_pins["pins"].extend(
        [
            {
                "path": "v26/contracts/__pycache__",
                "sha256": None,
                "bytes": None,
                "entry_type": "directory",
                "availability": "present",
                "hash_status": "not_hashed_excluded",
                "protected_input": True,
                "evidence_class_hint": "F_context",
                "evidence_inclusion": "excluded_non_evidentiary_support",
            },
            {
                "path": "v26/w2/handoff",
                "sha256": None,
                "bytes": None,
                "entry_type": "directory",
                "availability": "missing",
                "hash_status": "not_hashed_missing",
                "protected_input": True,
                "evidence_class_hint": "F_context",
                "evidence_inclusion": "included",
            },
        ]
    )
    _write_json(root, "v26/w9/inventory/generated/baseline-inventory.json", lane_a_inventory)
    _write_json(root, "v26/w9/inventory/generated/baseline-source-pins.json", lane_a_pins)

    # Lane B evidence map.
    evidence_props = []
    for prop in PROPOSITIONS:
        body = {
            "proposition": prop,
            "row_id": f"{prop}-EVIDENCE-ROW",
            "proposition_scope": f"synthetic bounded spike scope for {prop}",
            "evidence_map_status": "mapped_for_adjudication_not_a_verdict",
            "controlled_verdict_categories": [
                "conditionally_feasible_spike_only",
                "feasible_spike_only",
                "insufficient_evidence",
                "not_feasible_observed_in_spike",
            ],
            "positive_evidence": [case_ref(prop, "positive", "positive_runtime")],
            "adversarial_evidence": [case_ref(prop, "adversarial", "adversarial_runtime")],
            "counterevidence": [case_ref(prop, "counter", "counterevidence")],
            "corroborating_evidence": [],
            "substitutions_and_missing_vectors": [
                {"id": f"{prop}-SYNTHETIC-MISSING", "kind": "missing_vector", "explanation": f"synthetic missing vector for {prop}", "affected_gap_ids": ["W9-MISS-05"], "source_refs": [plan_ref]}
            ],
            "insufficiency_or_missing_side_explanation": f"synthetic residual missing side for {prop}",
        }
        if prop == "P5":
            body["w8_commit_branch_inspection"] = {
                "commit_in_flight_committed_branch_hit": False,
                "final_run_id": "w8-20261208T052014Z-1478xfa7357",
                "observed_branch": "rolled_back_zero_row_followed_by_explicit_retry",
                "evidence_refs": [commit_ref],
                "exact_json_pointers": {"branch": "/recovery/branch", "hit_identity": "/injection/hit_clone_id"},
                "preservation_rule": "false or indeterminate only unless exact case evidence proves a hit",
            }
        evidence_props.append(body)
    evidence_map = {
        "schema_version": "v26-w9-lane-b-evidence-map-v1",
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production_not_implementation_authorization",
        "evidence_class_controlled_vocabulary": ["A_direct_reviewed", "B_direct_unreviewed", "C_contested", "D_corroborating", "E_counterevidence", "F_context"],
        "propositions": evidence_props,
        "non_production_conversion_rule": "synthetic fixture only; no production conversion",
    }

    # Failure register covering every Lane A run.
    failure_entries = []
    for index, rid in enumerate(ALL_RUN_IDS, start=1):
        red = rid in REQUIRED_RED_IDS
        failure_entries.append(
            {
                "id": f"FR-{index:03d}",
                "kind": "red_run" if red else "missing_probe",
                "run_id": rid,
                "lane_or_gate": rid.split("-", 1)[0],
                "artifact_path": "v26/w2/evidence/w2-20261205T030153Z-27505x711000/summary.json",
                "case_or_matrix_cell": None,
                "source_refs": [final_summary_ref],
                "observed_status": "red" if red else "missing",
                "disposition": "closed_by_repair" if red else "accepted_scope_limit",
                "repair_or_final_evidence_refs": [final_summary_ref] if red else [],
                "impact_on_P1_P5": ["P1"],
                "notes": "synthetic failure-register coverage entry; upstream history is represented without erasure",
                "summary_counts": {"pass": 0 if red else 1, "fail": 1 if red else 0, "missing": 0},
                "summary_result": False if red else True,
            }
        )
    failure_register = {
        "schema_version": "v26-w9-lane-b-failure-register-v1",
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production",
        "controlled_vocabulary": {
            "kind": ["fail_review", "known_defect", "missing_probe", "red_run", "stop_condition", "unresolved_contradiction"],
            "observed_status": ["contested", "fail", "incomplete", "missing", "red"],
            "disposition": ["accepted_scope_limit", "closed_by_repair", "open_contradiction", "open_limitation", "stop_condition_active"],
        },
        "entries": failure_entries,
        "register_semantics": "synthetic complete coverage fixture",
    }

    gaps = []
    for index, (gid, status) in enumerate(GAP_STATUSES.items(), start=1):
        gaps.append(
            {
                "id": gid,
                "status": status,
                "non_closed": True,
                "carried_from": "synthetic",
                "affected_propositions": ["P1"],
                "canonical_quote": f"synthetic canonical quote for {gid}",
                "meaning": f"synthetic meaning for {gid}",
                "closure_rule": "must not be treated as closed or converted into a pass in W9",
                "source_refs": [plan_ref],
            }
        )
    open_gap_registry = {
        "schema_version": "v26-w9-lane-b-open-gap-registry-v1",
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production",
        "non_closure_rule": "carried gaps are never closed by citation",
        "gaps": gaps,
    }

    annotations = []
    for aid in CONTRADICTION_IDS:
        annotations.append(
            {
                "id": aid,
                "title": f"synthetic {aid}",
                "affected_propositions": ["P5" if "W8" in aid else "P2"],
                "canonical_quote": f"synthetic contradiction quote for {aid}",
                "consequence": "synthetic consequence; weight is reduced or limitation remains open",
                "non_laundering_rule": "must reduce/condition evidentiary weight or remain a missing/contradiction input; never silently becomes positive proof",
                "preserved_as_pass": False,
                "status": "preserved_open_not_laundered",
                "related_gap_or_defect_ids": ["W8-MISS-02"] if "W8" in aid else ["W9-MISS-04"],
                "source_refs": [commit_ref if "W8" in aid else plan_ref],
            }
        )
    contradiction_annotations = {
        "schema_version": "v26-w9-lane-b-contradiction-annotations-v1",
        "authorization_boundary": "offline_document_evidence_adjudication_only_not_production",
        "annotations": annotations,
    }

    # Lane C-compatible synthetic debt delta: exactly 28 formal questions.
    debt_counts = {"D1": 6, "D2": 6, "D3": 6, "D4": 5, "D5": 5}
    debt_items = []
    for debt_id, count in debt_counts.items():
        decisions_required = []
        for i in range(1, count + 1):
            decisions_required.append(
                {
                    "id": f"{debt_id}-FVD-{i:02d}",
                    "decision_question": f"synthetic formal decision {i} for {debt_id}",
                    "status": "deferred_to_formal_version",
                    "answered_in_v26": False,
                    "informed_but_not_answered_by_w7_w8": True,
                    "question_register_not_design_answer": True,
                    "non_authorization": "This entry is a question/decision register only. It grants no implementation, production, owner-gate, release, dependency-installation, or upstream-rerun authority.",
                }
            )
        debt_items.append(
            {
                "debt_id": debt_id,
                "title": f"synthetic {debt_id}",
                "original_questions_preserved": True,
                "original_questions": [{"index": 1, "question": f"original synthetic question for {debt_id}"}],
                "question_register_not_design_answer": True,
                "w7_implications": [{"statement": f"synthetic W7 implication for {debt_id}", "evidence_refs": [w7_ref]}],
                "w8_implications": [{"statement": f"synthetic W8 implication for {debt_id}", "evidence_refs": [w8_ref]}],
                "formal_version_decisions_required": decisions_required,
                "explicitly_not_decided_in_v26": [f"the formal design answer for {debt_id} is explicitly not decided in v26"],
                "evidence_refs": [plan_ref, w7_ref, w8_ref, integration_baseline_ref],
                "non_authorization": "This entry is a question/decision register only. It grants no implementation, production, owner-gate, release, dependency-installation, or upstream-rerun authority.",
            }
        )
    debt_delta = {
        "schema_version": "v26-w9-integration-debt-delta-v1",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "artifact_semantics": "synthetic machine-readable question register fixture only",
        "does_not_answer_formal_version_questions": True,
        "debt_items": debt_items,
        "w5_addendum_questions_preserved": [
            {
                "id": f"W5-ADD-Q{i}",
                "statement_original": f"synthetic W5 question {i}",
                "statement_normalized": f"synthetic W5 normalized question {i}",
                "related_debt_ids": ["D1"],
                "preserved": True,
                "informed_but_not_answered_in_v26": True,
                "question_register_not_design_answer": True,
                "non_authorization": "This entry is a question/decision register only. It grants no implementation, production, owner-gate, release, dependency-installation, or upstream-rerun authority.",
            }
            for i in range(1, 5)
        ],
        "non_authorization": "question register only",
    }

    # Lane D synthetic input interface. Content is deliberately labeled synthetic.
    lane_d_props: dict[str, Any] = {}
    for pindex, prop in enumerate(PROPOSITIONS, start=1):
        condition_id = f"FVC-{prop}-01"
        lane_d_props[prop] = {
            "category": "conditionally_feasible_spike_only",
            "decision_statement": f"SYNTHETIC FIXTURE ONLY: {prop} is conditionally feasible within the synthetic bounded spike scope.",
            "rationale": f"Synthetic fixture rationale for {prop}; this exercises validation shape and is not real adjudication.",
            "scope_statement": f"synthetic bounded spike-only scope for {prop}",
            "positive_evidence_refs": [case_ref(prop, "positive", "positive_runtime")],
            "adversarial_evidence_refs": [case_ref(prop, "adversarial", "adversarial_runtime")],
            "counterevidence_refs": [case_ref(prop, "counter", "counterevidence")],
            "substitutions_or_missing_vectors": [{"id": f"{prop}-SYNTHETIC-MISSING", "explanation": "synthetic missing vector", "source_refs": [plan_ref]}],
            "proves": [f"synthetic bounded positive behavior for {prop}"],
            "does_not_prove": ["production readiness or broad runtime behavior"],
            "residual_risks": [f"synthetic residual risk for {prop}"],
            "formal_version_conditions": {
                condition_id: {
                    "statement": f"synthetic unresolved formal-version condition for {prop}",
                    "source_refs": [plan_ref],
                    "debt_refs": [f"integration-debt-delta.json#/debt_items/D{min(pindex, 5)}/formal_version_decisions_required/D{min(pindex, 5)}-FVD-01"],
                    "gap_refs": ["open-gap-registry.json#/gaps/W9-MISS-05"],
                }
            },
            "confidence": "medium",
            "source_refs": [plan_ref],
        }
    lane_d_input = {
        "schema_version": "v26-w9-lane-d-verdict-input-v1",
        "run_id": RUN_ID,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "fixture_only_not_a_w9_verdict": True,
        "propositions": lane_d_props,
        "w8_commit_branch_inspection": copy.deepcopy(evidence_props[-1]["w8_commit_branch_inspection"]),
    }
    _write_json(root, "v26/w9/verdict/generated/lane-d-verdict-input.json", lane_d_input)

    # Lane B stable decision support records/scaffolds.
    support_records = []
    def base_record(i: int, kind: str, subject: str, question: str, decision: str, rationale: str) -> dict[str, Any]:
        return {
            "id": f"W9-DEC-{i:03d}",
            "kind": kind,
            "subject": subject,
            "question": question,
            "decision": decision,
            "rationale": rationale,
            "source_refs": [plan_ref],
            "verdict_refs": [],
            "gap_refs": [],
            "debt_refs": [],
            "status": "decided",
            "non_authorization": "scaffold non-authorization replaced by Lane C materialization",
        }
    for i, prop in enumerate(PROPOSITIONS, start=1):
        support_records.append(base_record(i, "verdict_adjudication", prop, f"Which controlled spike-only verdict category should adjudicate {prop}?", "pending final machine verdict", "Lane B supplies source-backed evidence support while Lane D supplies the final category."))
    for i in range(6, 13):
        support_records.append(base_record(i, "evidence_weight", f"evidence-weight-{i}", f"How is evidence weight bounded in synthetic decision {i}?", "evidence weight is explicitly bounded", "Synthetic source-backed evidence-weight rationale."))
    support_records.append(base_record(13, "scope_boundary", "W9", "May spike evidence be converted into production authority?", "no production conversion is permitted", "Synthetic scope boundary rationale."))
    gap_ids = list(GAP_STATUSES)
    for offset, gid in enumerate(gap_ids, start=14):
        rec = base_record(offset, "gap_disposition", gid, f"What is the W9 disposition for {gid}?", "the gap remains open and non-closed", "Synthetic gap disposition preserves the canonical gap as open.")
        rec["gap_refs"] = [f"open-gap-registry.json#/gaps/{gid}"]
        support_records.append(rec)
    for offset, debt_id in enumerate(["D1", "D2", "D3", "D4", "D5"], start=36):
        rec = base_record(offset, "debt_finalization", debt_id, f"What does W9 decide about {debt_id}?", "formal question remains deferred", "Synthetic debt finalization support.")
        rec["debt_refs"] = [f"integration-debt-delta.json#/debt_items/{debt_id}"]
        support_records.append(rec)
    decision_support = {"schema_version": "v26-w9-lane-b-decision-record-support-v1", "records": support_records}
    _write_json(root, "v26/w9/mapping/generated/decision-record-support.json", decision_support)

    # Write core canonical copies into the single run evidence directory.
    evidence_dir = f"v26/w9/evidence/{RUN_ID}"
    artifact_paths = {
        "evidence_map": f"{evidence_dir}/evidence-map.json",
        "failure_register": f"{evidence_dir}/failure-register.json",
        "open_gap_registry": f"{evidence_dir}/open-gap-registry.json",
        "contradiction_annotations": f"{evidence_dir}/contradiction-annotations.json",
        "integration_debt_delta": f"{evidence_dir}/integration-debt-delta.json",
        "source_pins": f"{evidence_dir}/source-pins.json",
        "verdict": f"{evidence_dir}/verdict.json",
        "decisions": f"{evidence_dir}/decisions.json",
        "next_steps": f"{evidence_dir}/next-steps.json",
        "index": f"{evidence_dir}/index.json",
        "summary": f"{evidence_dir}/summary.json",
        "lane_a_inventory": "v26/w9/inventory/generated/baseline-inventory.json",
        "lane_a_source_pins": "v26/w9/inventory/generated/baseline-source-pins.json",
        "decision_record_support": "v26/w9/mapping/generated/decision-record-support.json",
        "integration_debt_append_result": "v26/w9/debt/generated/integration-debt-append-result.json",
        "lane_d_verdict_input": "v26/w9/verdict/generated/lane-d-verdict-input.json",
    }
    canonical_input_paths = {
        "evidence_map": "v26/w9/mapping/generated/evidence-map.json",
        "failure_register": "v26/w9/mapping/generated/failure-register.json",
        "open_gap_registry": "v26/w9/mapping/generated/open-gap-registry.json",
        "contradiction_annotations": "v26/w9/mapping/generated/contradiction-annotations.json",
        "integration_debt_delta": "v26/w9/debt/generated/integration-debt-delta.json",
    }
    for logical, doc in (
        ("evidence_map", evidence_map),
        ("failure_register", failure_register),
        ("open_gap_registry", open_gap_registry),
        ("contradiction_annotations", contradiction_annotations),
        ("integration_debt_delta", debt_delta),
    ):
        _write_json(root, canonical_input_paths[logical], doc)
        _write_json(root, artifact_paths[logical], doc)

    verdict = materialize_verdict(RUN_ID, lane_d_input, created)
    _write_json(root, artifact_paths["verdict"], verdict)

    from v26.w9.handoff.handofflib import materialize_decisions, materialize_next_steps

    package_ref = {
        "ref_type": "artifact",
        "path": artifact_paths["integration_debt_delta"],
        "sha256": _sha(root / artifact_paths["integration_debt_delta"]),
        "bytes": (root / artifact_paths["integration_debt_delta"]).stat().st_size,
        "availability": "present",
        "protected_input": False,
        "evidence_class": "F_context",
        "role": "run_scoped_integration_debt_delta_input",
    }
    decisions = materialize_decisions(RUN_ID, decision_support, debt_delta, lane_d_input, created_utc=created, package_artifact_refs={"integration_debt_delta": package_ref})
    next_steps = materialize_next_steps(RUN_ID, debt_delta, lane_d_input, [], created_utc=created, package_artifact_refs={"integration_debt_delta": package_ref})
    _write_json(root, artifact_paths["decisions"], decisions)
    _write_json(root, artifact_paths["next_steps"], next_steps)

    verdict_md_rel = "v26/designs/feasibility-verdict-2026-12-08.md"

    def render_decisions() -> str:
        chunks = []
        for rec in decisions["decisions"]:
            chunks.append(
                "\n".join(
                    [
                        f"### {rec['id']}",
                        f"- id: {rec['id']}",
                        f"- kind: {rec['kind']}",
                        f"- subject: {rec['subject']}",
                        f"- question: {rec['question']}",
                        f"- decision: {rec['decision']}",
                        f"- rationale: {rec['rationale']}",
                        f"- status: {rec['status']}",
                        f"- non_authorization: {rec['non_authorization']}",
                        f"- verdict_refs: {json.dumps(rec.get('verdict_refs', []), ensure_ascii=False, sort_keys=True)}",
                        f"- gap_refs: {json.dumps(rec.get('gap_refs', []), ensure_ascii=False, sort_keys=True)}",
                        f"- debt_refs: {json.dumps(rec.get('debt_refs', []), ensure_ascii=False, sort_keys=True)}",
                        f"- source_refs: {json.dumps([r.get('path') for r in rec.get('source_refs', []) if isinstance(r, dict)], ensure_ascii=False, sort_keys=True)}",
                    ]
                )
            )
        return "\n\n".join(chunks)

    def render_next_steps() -> str:
        chunks = []
        for rec in next_steps["recommendations"]:
            chunks.append(
                "\n".join(
                    [
                        f"### {rec['id']}",
                        f"- id: {rec['id']}",
                        f"- classification: {rec['classification']}",
                        f"- action: {rec['action']}",
                        f"- rationale: {rec['rationale']}",
                        f"- non_authorization: {rec['non_authorization']}",
                        f"- proposition_refs: {json.dumps(rec.get('addresses', {}).get('proposition_refs', []), ensure_ascii=False, sort_keys=True)}",
                        f"- gap_refs: {json.dumps(rec.get('addresses', {}).get('gap_refs', []), ensure_ascii=False, sort_keys=True)}",
                        f"- debt_refs: {json.dumps(rec.get('addresses', {}).get('debt_refs', []), ensure_ascii=False, sort_keys=True)}",
                        f"- source_refs: {json.dumps([r.get('path') for r in rec.get('source_refs', []) if isinstance(r, dict)], ensure_ascii=False, sort_keys=True)}",
                    ]
                )
            )
        return "\n\n".join(chunks)

    verdict_md = f"""# Synthetic W9 Feasibility Verdict Fixture

This fixture is synthetic and spike-only. It does not claim production readiness and grants no implementation authority.

`{HISTORICAL_VERDICT_MD_PATH}` is cited as the historical 2026-12-05 verdict. This synthetic document supersedes it only as the current adjudication shape while the historical document is preserved as history and not overwritten or rewritten.

## W9 Decision Log

{render_decisions()}

## Recommended Next Steps

{render_next_steps()}
"""
    _write_text(root, verdict_md_rel, verdict_md)
    readme_rel = "v26/w9/README.md"
    _write_text(
        root,
        readme_rel,
        "# synthetic W9 README\n\nMachine deliverables: decisions.json and next-steps.json. Human sections: #w9-decision-log and #recommended-next-steps.\n",
    )

    # Pin only after all current W9 source/generated files and the verdict MD exist.
    source_pins = build_run_source_pins(root, RUN_ID, created, lane_a_pins, append_result)
    _write_json(root, artifact_paths["source_pins"], source_pins)

    from v26.w9.handoff.handofflib import build_index

    verdict_md_hash = artifact_hash_entry(root, verdict_md_rel)
    index = build_index(
        RUN_ID,
        created,
        source_pins["pins"],
        {p: {"verdict_ref": f"verdict.json#/{p}", "evidence_refs": [f"evidence-map.json#/propositions/{p}/positive_evidence/0"], "gap_refs": []} for p in PROPOSITIONS},
        {
            "verdict_md": {"path": verdict_md_rel, "sha256": verdict_md_hash["sha256"]},
            "decision_log_md": {"path": verdict_md_rel, "sha256": verdict_md_hash["sha256"], "anchor": "#w9-decision-log"},
            "recommended_next_steps_md": {"path": verdict_md_rel, "sha256": verdict_md_hash["sha256"], "anchor": "#recommended-next-steps"},
        },
    )
    _write_json(root, artifact_paths["index"], index)

    summary = build_summary(
        root,
        RUN_ID,
        created,
        artifact_paths,
        verdict_md_rel,
        check_counts={"pass": 19, "fail": 0, "missing": 0, "not_applicable": 0},
        authoritative=False,
    )
    summary["result"] = "synthetic_fixture_materialized_non_authoritative"
    _write_json(root, artifact_paths["summary"], summary)

    # Include a synthetic green-only handoff shape inside the ephemeral fixture so
    # Lane E exercises Lane C handoff validation and the explicit integration-debt
    # append exception without creating any real W9 handoff artifact.
    from v26.w9.handoff.handofflib import build_handoff

    handoff_rel = f"v26/w9/handoff/{RUN_ID}.json"
    handoff = build_handoff(
        RUN_ID,
        True,
        artifact_hash_entry(root, artifact_paths["summary"]),
        artifact_hash_entry(root, artifact_paths["decisions"]),
        artifact_hash_entry(root, artifact_paths["next_steps"]),
        artifact_hash_entry(root, verdict_md_rel),
        source_pins["protected_input_hash_manifest"]["entries"],
    )
    _write_json(root, handoff_rel, handoff)
    artifact_paths["handoff"] = handoff_rel

    written = [artifact_paths[name] for name in ("evidence_map", "failure_register", "open_gap_registry", "contradiction_annotations", "integration_debt_delta", "source_pins", "verdict", "decisions", "next_steps", "index", "summary")]
    written += [verdict_md_rel, readme_rel, handoff_rel]
    return {
        "root": root,
        "run_id": RUN_ID,
        "artifact_paths": artifact_paths,
        "verdict_md_path": verdict_md_rel,
        "readme_path": readme_rel,
        "handoff_path": handoff_rel,
        "written_paths": written,
        "dry_run_outputs": [],
    }
