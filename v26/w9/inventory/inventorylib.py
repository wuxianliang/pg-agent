"""Offline W9 Lane A inventory and source-pin support.

This module is deliberately stdlib-only.  It scans protected W2-W8/integration
inputs without executing them, recomputes SHA-256 pins from current bytes, and
classifies dependency/build cache directories as excluded support material.
It does not adjudicate P1-P5 and does not mutate any scanned input.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import stat
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

SCHEMA_VERSION = "v26-w9-lane-a-inventory-v1"
SOURCE_PINS_SCHEMA_VERSION = "v26-w9-lane-a-source-pins-v1"
AUTHORIZATION_BOUNDARY = "spike_only_not_production"

# vendor/target/__pycache__/.build are the plan-required exclusions.  The
# evidence-local build-cache directories have the same dependency/build-cache
# semantics and are therefore treated the same way rather than being pinned as
# evidence bytes.
CACHE_DIR_NAMES = frozenset({"vendor", "target", "__pycache__", ".build", "build-cache"})

EVIDENCE_CLASSES = frozenset(
    {
        "A_direct_reviewed",
        "B_direct_unreviewed",
        "C_contested",
        "D_corroborating",
        "E_counterevidence",
        "F_context",
    }
)

RUN_ID_RE = re.compile(r"^(w[2-8]|integration)-\d{8}T\d{6}Z-[^/\.]+$")

W2_RED_OR_INCOMPLETE = {
    "w2-20261205T023710Z-52142x458000",
    "w2-20261205T023819Z-58731x833000",
    "w2-20261205T023944Z-63002x786000",
    "w2-20261205T024109Z-66824x118000",
    "w2-20261205T024206Z-69744x724000",
    "w2-20261205T024237Z-71345x914000",
}
W2_INTERMEDIATE_GREEN = {
    "w2-20261205T024338Z-74332x275000",
    "w2-20261205T024352Z-75126x164000",
    "w2-20261205T024454Z-79266x699000",
    "w2-20261205T024605Z-82965x230000",
    "w2-20261205T025611Z-9811x487000",
    "w2-20261205T025930Z-20414x120000",
    "w2-20261205T030110Z-24807x536000",
}
W3_RED_OR_INCOMPLETE = {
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
}
W3_INTERMEDIATE_GREEN = {
    "w3-20261205T063246Z-65333x326000",
    "w3-20261205T063445Z-69920x641000",
    "w3-20261205T063718Z-74203x181000",
    "w3-20261205T064428Z-87899x076000",
}
W4_RED_OR_INCOMPLETE = {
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
}

RUN_STATUS_BY_ID: Dict[str, str] = {}
for _run in W2_RED_OR_INCOMPLETE | W3_RED_OR_INCOMPLETE | W4_RED_OR_INCOMPLETE:
    RUN_STATUS_BY_ID[_run] = "red_or_incomplete_superseded"
for _run in W2_INTERMEDIATE_GREEN | W3_INTERMEDIATE_GREEN:
    RUN_STATUS_BY_ID[_run] = "superseded_intermediate_green"
RUN_STATUS_BY_ID.update(
    {
        "w2-20261205T030153Z-27505x711000": "final_authoritative",
        "w2-20261205T030734Z-37372x945000": "independent_rerun",
        "w3-20261205T065150Z-96589x299000": "final_authoritative",
        "w3-20261205T065602Z-7313x989000": "handoff_pointed_rerun",
        "w4-20261205T203321Z-59514x324000": "final_authoritative",
        "w5-20261206T055651Z-62778x419000": "final_authoritative",
        "w6-20261206T152452Z-6251x342000": "incomplete_superseded",
        "w6-20261206T183938Z-20241x904000": "final_authoritative",
        "integration-20261207T124521Z-12980x423223": "incomplete_superseded",
        "integration-20261207T134656Z-99523x792372": "fail_reviewed_superseded",
        "integration-20261207T152704Z-34454x617822": "final_authoritative",
        "w7-20261207T184459Z-63364x27fa79": "red_or_incomplete_superseded",
        "w7-20261207T190326Z-86580xf44c17": "red_or_incomplete_superseded",
        "w7-20261207T190913Z-92515x722662": "final_authoritative",
        "w8-20261208T043927Z-4553xb68411": "fail_reviewed_superseded",
        "w8-20261208T052014Z-1478xfa7357": "final_authoritative",
    }
)

FINAL_EVIDENCE_CLASS_BY_LANE = {
    "w2": "B_direct_unreviewed",
    "w3": "C_contested",
    "w4": "B_direct_unreviewed",
    "w5": "B_direct_unreviewed",
    "w6": "B_direct_unreviewed",
    "integration": "D_corroborating",
    "w7": "D_corroborating",
    "w8": "A_direct_reviewed",
}

EXPECTED_RUN_IDS = sorted(RUN_STATUS_BY_ID)

# Plan-cited independent implementation reviews whose PASS status is part of
# the plan baseline.  Other review documents remain context unless their own
# later Lane B mapping assigns a different use.
INDEPENDENT_PASS_REVIEW_PATHS = {
    "docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md",
    "docs/reviews/v26-w7-final-review-2026-12-08.md",
    "docs/reviews/v26-w8-implementation-review-2026-12-08.md",
}
COUNTEREVIDENCE_REVIEW_PATHS = {
    "docs/reviews/v26-w3-gate-defects-2026-12-05.md",
    "docs/reviews/v26-integration-observation-spike-review-2026-12-07.md",
}

# Exact plan-time fixed pins plus plan-cited authoritative artifact hashes.
# These are verification inputs only; every current hash is recomputed from
# local bytes by the scanner.
PLAN_PINNED_HASHES: Dict[str, str] = {
    "v26/integration-debt.md": "614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf",
    "docs/plans/v26-exploratory-validation-plan-2026-12-05.md": "1adc1a158b8db98fde0507e0e667743d347ebe0ccfbad3e9c84a11060d49c611",
    "docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md": "9a82559038b2221fb228eecd186aa2898868b08570a32151a074d1c9e1574ba0",
    "v26/designs/feasibility-verdict-2026-12-05.md": "302ce61e7dcc035cb8b187c6d5be8ffe7b30d16e9ea9d4d2f0410cc55bfcdee2",
    "v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json": "db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f",
    "v26/w4/handoff/w4-to-w5.json": "f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9",
    "v26/w5/evidence/w5-20261206T055651Z-62778x419000/summary.json": "9d9d52d5b9313ae8d566e16851f1052be7c7265bd38a0603e0c9a926326893d6",
    "v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json": "4c1da5b39c28248823d9207aa44341c73ec092eb698ccecf5522a6b8be0bb267",
    "v26/w6/evidence/w6-20261206T183938Z-20241x904000/summary.json": "c17b1ab2da5f88090cffdf3b06f1ac8c2c6cc6e54e7384503a24b21cba1d523d",
    "v26/w6/handoff/w6-to-w7.json": "b42a3e469b485caf79959111961407323c77c4a5d8ea32a3b98ee9d8c06a455a",
    "v26/integration/evidence/integration-20261207T152704Z-34454x617822/summary.json": "5607e0a401376473b475251bd0961a32a623fbedcdfb33a77e2814d8e28f278d",
    "v26/integration/handoff/integration-20261207T152704Z-34454x617822.json": "9574e85e0a79a0a1239c8355485ec80fe25fd632d1b0571ba4435f61c537183b",
    "docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md": "571170ba99b748765841a95a0ce797d4e8a9a59e9a2af17f825b33f5adcacc86",
    "v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json": "094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249",
    "v26/w7/handoff/w7-20261207T190913Z-92515x722662.json": "fe9602a020725d5ca6a1802247308d1e65efbcaff9ce05e702b22f73f9d740bb",
    "docs/reviews/v26-w7-final-review-2026-12-08.md": "1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba",
    "v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json": "e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25",
    "v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json": "c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8",
    "docs/reviews/v26-w8-implementation-review-2026-12-08.md": "b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a",
}

UNRESOLVED_PLAN_HASH_REFS = [
    {
        "description": "W8 internal canonical sha256 cited by the plan",
        "sha256": "e27f4d15d4e4b698caf3ce0ed31047fd6cb81ee94a07e44ba668de711cd6ea58",
        "status": "embedded_hash_not_a_standalone_path_pin",
        "note": "Lane A inventories exact filesystem paths. No standalone file path was named for this internal canonical value, so it is disclosed rather than silently treated as verified.",
    }
]

# Key artifacts named by the W9 plan baseline. Missing entries are represented
# explicitly after scanning rather than being omitted.
AUTHORITATIVE_EXPECTATIONS = sorted(
    set(PLAN_PINNED_HASHES)
    | {
        "v26/w2/evidence/w2-20261205T030153Z-27505x711000/summary.json",
        "v26/w2/evidence/w2-20261205T030734Z-37372x945000/summary.json",
        "v26/w3/evidence/w3-20261205T065150Z-96589x299000/summary.json",
        "v26/w3/evidence/w3-20261205T065602Z-7313x989000/summary.json",
        "v26/w3/handoff/w3-to-w7.json",
        "docs/reviews/v26-w3-gate-defects-2026-12-05.md",
        "docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md",
        "docs/reviews/v26-w2-conformance-matrix-2026-12-05.md",
        "docs/reviews/v26-w2-deviation-ledger-2026-12-05.md",
        "docs/reviews/v26-w3-conformance-matrix-2026-12-05.md",
        "docs/reviews/v26-w3-deviation-ledger-2026-12-05.md",
        "docs/reviews/v26-w4-conformance-matrix-2026-12-05.md",
        "docs/reviews/v26-w4-deviation-ledger-2026-12-05.md",
        "docs/reviews/v26-w5-conformance-matrix-2026-12-06.md",
        "docs/reviews/v26-w5-deviation-ledger-2026-12-06.md",
        "docs/reviews/v26-w6-conformance-matrix-2026-12-06.md",
        "docs/reviews/v26-w6-deviation-ledger-2026-12-06.md",
        "docs/reviews/v26-w7-conformance-matrix-2026-12-08.md",
        "docs/reviews/v26-w7-deviation-ledger-2026-12-08.md",
        "docs/reviews/v26-w8-conformance-matrix-2026-12-08.md",
        "docs/reviews/v26-w8-deviation-ledger-2026-12-08.md",
        "docs/reviews/v26-integration-conformance-matrix-2026-12-07.md",
        "docs/reviews/v26-integration-deviation-ledger-2026-12-07.md",
    }
)


def utc_now_z() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def relpath_posix(path: Path, root: Path) -> str:
    return path.relative_to(root).as_posix()


def default_scan_specs() -> List[Dict[str, Any]]:
    """Return deterministic Lane A scan roots, as repo-relative paths."""
    specs: List[Dict[str, Any]] = []
    for lane in range(2, 9):
        lane_id = f"w{lane}"
        specs.extend(
            [
                {"path": f"v26/w{lane}/evidence", "source_class": "lane_evidence", "lane": lane_id},
                {"path": f"v26/w{lane}/handoff", "source_class": "lane_handoff", "lane": lane_id},
                {"path": f"v26/w{lane}/README.md", "source_class": "lane_readme", "lane": lane_id},
            ]
        )
    specs.extend(
        [
            {"path": "v26/integration/evidence", "source_class": "integration_evidence", "lane": "integration"},
            {"path": "v26/integration/handoff", "source_class": "integration_handoff", "lane": "integration"},
            {"path": "v26/integration/README.md", "source_class": "integration_readme", "lane": "integration"},
            {"path": "v26/contracts", "source_class": "contract_source", "lane": "v26"},
            {"path": "v26/designs", "source_class": "design_source", "lane": "v26"},
            {"path": "docs/plans", "source_class": "planning_artifact", "include_glob": "v26*"},
            {"path": "docs/reviews", "source_class": "review_source", "include_glob": "v26*"},
            {"path": "v26/integration-debt.md", "source_class": "integration_debt", "lane": "v26"},
        ]
    )
    return specs


def infer_lane(rel: str, declared: Optional[str] = None) -> Optional[str]:
    if declared:
        return declared
    parts = rel.split("/")
    if len(parts) > 1 and parts[0] == "v26" and re.fullmatch(r"w[2-9]", parts[1]):
        return parts[1]
    if rel.startswith("v26/integration/"):
        return "integration"
    name = parts[-1]
    match = re.search(r"v26-(w[2-9]|integration|z\d[a-z]?)", name)
    if match:
        return match.group(1)
    if rel.startswith("v26/") or rel.startswith("docs/"):
        return "v26"
    return None


def extract_run_id(rel: str) -> Optional[str]:
    for part in rel.split("/"):
        candidate = part[:-5] if part.endswith(".json") else part
        if RUN_ID_RE.fullmatch(candidate):
            return candidate
    return None


def run_status_hint(run_id: Optional[str]) -> Optional[str]:
    if not run_id:
        return None
    return RUN_STATUS_BY_ID.get(run_id, "additional_local_evidence_unclassified")


def infer_source_class(rel: str, fallback: str) -> str:
    parts = rel.split("/")
    name = parts[-1]
    if rel.startswith("docs/reviews/"):
        if "conformance-matrix" in name:
            return "conformance_matrix"
        if "deviation-ledger" in name:
            return "deviation_ledger"
        return "review_artifact"
    if rel.startswith("docs/plans/"):
        return "planning_artifact"
    if rel == "v26/integration-debt.md":
        return "integration_debt"
    if rel.startswith("v26/contracts/"):
        return "contract_source"
    if rel.startswith("v26/designs/"):
        return "design_source"
    if "/evidence/" in rel or rel.endswith("/evidence"):
        return "integration_evidence" if rel.startswith("v26/integration/") else "lane_evidence"
    if "/handoff/" in rel or rel.endswith("/handoff") or "/handoff" in rel:
        return "integration_handoff" if rel.startswith("v26/integration/") else "lane_handoff"
    if name == "README.md" and re.match(r"v26/w[2-8]/", rel):
        return "lane_readme"
    if name == "README.md" and rel.startswith("v26/integration/"):
        return "integration_readme"
    return fallback


def infer_artifact_role(rel: str, source_class: str, entry_type: str, excluded: bool = False) -> str:
    name = rel.rsplit("/", 1)[-1]
    parts = rel.split("/")
    if excluded:
        return "dependency_or_build_cache"
    if entry_type == "directory":
        return "directory_root"
    if source_class == "conformance_matrix":
        return "conformance_matrix"
    if source_class == "deviation_ledger":
        return "deviation_ledger"
    if source_class == "planning_artifact":
        return "planning_document"
    if source_class == "integration_debt":
        return "integration_debt_register"
    if source_class == "review_artifact":
        if "implementation-review" in name or "final-review" in name or "remediation-review" in name:
            return "independent_implementation_review"
        if "gate-defects" in name:
            return "defect_review"
        if "plan-review" in name or "deep-plan-review" in name:
            return "plan_review"
        return "review_document"
    if name == "README.md":
        return "lane_readme" if source_class in {"lane_readme", "integration_readme"} else "readme"
    if name == "summary.json":
        return "run_summary"
    if name == "matrix-summary.json":
        return "matrix_summary"
    if name == "harness-log.json":
        return "harness_log"
    if name == "observations.jsonl":
        return "observation_log"
    if name == "protected-inputs.json":
        return "protected_input_manifest"
    if source_class in {"lane_handoff", "integration_handoff"}:
        return "handoff"
    if "fixtures" in parts or "fixture" in parts or "external-fixture-root" in parts:
        return "fixture_input"
    if "cases" in parts or re.match(r"^(W\d|V26-INT)-", name):
        return "case_evidence"
    if name.endswith((".wasm", ".cwasm", ".dylib", ".so", ".a")):
        return "binary_artifact"
    if name.endswith(".wit"):
        return "wit_contract"
    if name.endswith(".sql"):
        return "sql_source"
    if name.endswith(".json"):
        return "json_artifact"
    if name.endswith(".md"):
        return "markdown_source"
    return "source_artifact"


def evidence_hint(
    rel: str,
    source_class: str,
    lane: Optional[str],
    run_id: Optional[str],
    excluded: bool = False,
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Return (class hint, basis code, scope hint). Hints are not verdicts."""
    if excluded:
        return None, "excluded_non_evidentiary_support", None
    if source_class in {"lane_evidence", "lane_handoff", "integration_evidence", "integration_handoff"}:
        status = run_status_hint(run_id)
        if status in {"final_authoritative", "independent_rerun", "handoff_pointed_rerun"}:
            cls = FINAL_EVIDENCE_CLASS_BY_LANE.get(lane or "", "F_context")
            basis = f"{status};lane_review_baseline_hint"
        elif status in {"red_or_incomplete_superseded", "incomplete_superseded", "fail_reviewed_superseded"}:
            cls = "E_counterevidence"
            basis = f"{status};negative_history_preserved"
        else:
            cls = "F_context"
            basis = f"{status or 'no_run_id'};not_final_adjudication_evidence"
        scope = None
        if lane == "integration":
            scope = "offline integration adapter evidence; proposition-level corroboration is a later Lane B/D decision"
        elif lane == "w7":
            scope = "host-mediated composition evidence; not real host-import/capability evidence"
        elif lane == "w3":
            scope = "W3 comparator/provenance contest remains visible; class hint is not a P2 verdict"
        elif lane == "w8":
            scope = "transaction-boundary crash evidence only; in-backend wasm executor semantics remain out of scope"
        return cls, basis, scope
    if rel in INDEPENDENT_PASS_REVIEW_PATHS:
        return "A_direct_reviewed", "plan_cited_independent_pass_review", None
    if rel in COUNTEREVIDENCE_REVIEW_PATHS:
        return "E_counterevidence", "review_records_defect_or_fail_history", None
    return "F_context", "narrative_or_source_context_not_runtime_proof", None


def stat_signature(st: os.stat_result) -> Tuple[int, int, int]:
    return (int(st.st_ino), int(st.st_size), int(st.st_mtime_ns))


def base_entry(
    rel: str,
    entry_type: str,
    source_class: str,
    lane: Optional[str],
    protected_input: bool = True,
) -> Dict[str, Any]:
    run_id = extract_run_id(rel)
    role = infer_artifact_role(rel, source_class, entry_type)
    cls, basis, scope = evidence_hint(rel, source_class, lane, run_id)
    return {
        "path": rel,
        "entry_type": entry_type,
        "availability": "missing",
        "sha256": None,
        "bytes": None,
        "hash_status": "not_hashed_missing",
        "error": None,
        "lane": lane,
        "run_id": run_id,
        "run_status_hint": run_status_hint(run_id),
        "source_class": source_class,
        "artifact_role": role,
        "protected_input": protected_input,
        "protection_basis": "w9_read_only_input",
        "evidence_inclusion": "included",
        "excluded_reason": None,
        "evidence_class_hint": cls,
        "evidence_class_basis": basis,
        "evidence_scope_hint": scope,
    }


def excluded_cache_entry(rel: str, source_class: str, lane: Optional[str]) -> Dict[str, Any]:
    run_id = extract_run_id(rel)
    entry = base_entry(rel, "directory", "excluded_support_material", lane, True)
    entry.update(
        {
            "availability": "present",
            "hash_status": "not_hashed_excluded",
            "artifact_role": "dependency_or_build_cache",
            "evidence_inclusion": "excluded_non_evidentiary_support",
            "excluded_reason": "dependency/build cache directory; contents are neither enumerated as evidence nor sha256-pinned",
            "evidence_class_hint": None,
            "evidence_class_basis": "excluded_non_evidentiary_support",
            "evidence_scope_hint": None,
            "run_id": run_id,
            "run_status_hint": run_status_hint(run_id),
        }
    )
    return entry


def scan_file(full_path: Path, rel: str, source_class: str, lane: Optional[str], repo_root: Path) -> Dict[str, Any]:
    entry = base_entry(rel, "file", source_class, lane, True)
    try:
        before_link = os.stat(full_path, follow_symlinks=False)
    except OSError as exc:
        entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": f"stat_failed:{exc.__class__.__name__}"})
        return entry

    hash_path = full_path
    if stat.S_ISLNK(before_link.st_mode):
        entry["file_kind"] = "symlink"
        entry["hash_subject"] = "symlink_target_bytes"
        try:
            raw_target = os.readlink(full_path)
            resolved = full_path.resolve(strict=True)
        except OSError as exc:
            entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": f"symlink_resolve_failed:{exc.__class__.__name__}"})
            return entry
        entry["link_target"] = raw_target
        try:
            entry["link_target_resolved"] = resolved.relative_to(repo_root).as_posix()
            entry["link_target_within_repo"] = True
        except ValueError:
            entry["link_target_resolved"] = str(resolved)
            entry["link_target_within_repo"] = False
            entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": "symlink_target_outside_repo_not_hashed"})
            return entry
        hash_path = resolved
    else:
        entry["file_kind"] = "regular_file"
        entry["hash_subject"] = "file_bytes"

    try:
        before = os.stat(hash_path, follow_symlinks=False)
    except OSError as exc:
        entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": f"hash_target_stat_failed:{exc.__class__.__name__}"})
        return entry
    if not stat.S_ISREG(before.st_mode):
        entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": "not_a_regular_file"})
        return entry

    digest = hashlib.sha256()
    before_sig = stat_signature(before)
    try:
        with open(hash_path, "rb") as handle:
            while True:
                chunk = handle.read(1024 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError as exc:
        entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": f"read_failed:{exc.__class__.__name__}"})
        return entry

    try:
        after = os.stat(hash_path, follow_symlinks=False)
        after_sig = stat_signature(after)
    except OSError as exc:
        entry.update({"availability": "unreadable", "hash_status": "not_hashed_unreadable", "error": f"posthash_stat_failed:{exc.__class__.__name__}"})
        return entry

    entry["sha256"] = digest.hexdigest()
    entry["bytes"] = int(before.st_size)
    if before_sig == after_sig:
        entry["availability"] = "present"
        entry["hash_status"] = "hashed"
    else:
        entry["availability"] = "unstable"
        entry["hash_status"] = "unstable"
        entry["error"] = "file_stat_changed_during_hash"
        entry["bytes_after_hash"] = int(after.st_size)
    return entry


def should_include_file(rel: str, include_glob: Optional[str]) -> bool:
    if not include_glob:
        return True
    name = rel.rsplit("/", 1)[-1]
    return fnmatch.fnmatchcase(name, include_glob)


def scan_spec(repo_root: Path, spec: Mapping[str, Any]) -> List[Dict[str, Any]]:
    rel_spec = spec["path"].strip("/")
    source_class = spec["source_class"]
    declared_lane = spec.get("lane")
    include_glob = spec.get("include_glob")
    full = repo_root / rel_spec
    entries: List[Dict[str, Any]] = []

    if not full.exists():
        lane = infer_lane(rel_spec, declared_lane)
        refined = infer_source_class(rel_spec, source_class)
        missing = base_entry(rel_spec, "directory" if not full.suffix else "file", refined, lane, True)
        missing["error"] = "scan_root_missing"
        entries.append(missing)
        return entries

    if full.is_file():
        lane = infer_lane(rel_spec, declared_lane)
        refined = infer_source_class(rel_spec, source_class)
        entries.append(scan_file(full, rel_spec, refined, lane, repo_root))
        return entries

    for root, dirnames, filenames in os.walk(full, topdown=True, followlinks=False):
        root_path = Path(root)
        dirnames[:] = sorted(dirnames)
        for dirname in list(dirnames):
            if dirname in CACHE_DIR_NAMES:
                cache_full = root_path / dirname
                cache_rel = relpath_posix(cache_full, repo_root)
                lane = infer_lane(cache_rel, declared_lane)
                entries.append(excluded_cache_entry(cache_rel, source_class, lane))
                dirnames.remove(dirname)
        for filename in sorted(filenames):
            file_full = root_path / filename
            rel = relpath_posix(file_full, repo_root)
            if not should_include_file(rel, include_glob):
                continue
            lane = infer_lane(rel, declared_lane)
            refined = infer_source_class(rel, source_class)
            entries.append(scan_file(file_full, rel, refined, lane, repo_root))
    return entries


def missing_entry_for_path(repo_root: Path, rel: str, error: str) -> Dict[str, Any]:
    source_class = infer_source_class(rel, "expected_input")
    lane = infer_lane(rel)
    entry_type = "file" if Path(rel).suffix else "directory"
    entry = base_entry(rel, entry_type, source_class, lane, True)
    entry["error"] = error
    return entry


def add_missing_expectations(repo_root: Path, artifacts: List[Dict[str, Any]]) -> None:
    present_paths = {entry["path"] for entry in artifacts}
    for rel in AUTHORITATIVE_EXPECTATIONS:
        if rel not in present_paths:
            artifacts.append(missing_entry_for_path(repo_root, rel, "expected_plan_artifact_missing"))
    existing_run_dirs = {
        entry["run_id"]
        for entry in artifacts
        if entry.get("run_id") and entry.get("source_class") in {"lane_evidence", "integration_evidence"}
    }
    for run_id in EXPECTED_RUN_IDS:
        if run_id in existing_run_dirs:
            continue
        lane = run_id.split("-", 1)[0]
        if lane == "integration":
            rel = f"v26/integration/evidence/{run_id}"
            source_class = "integration_evidence"
        else:
            rel = f"v26/{lane}/evidence/{run_id}"
            source_class = "lane_evidence"
        entry = base_entry(rel, "directory", source_class, lane, True)
        entry["error"] = "expected_run_directory_missing"
        artifacts.append(entry)


def parse_summary_counts(data: Mapping[str, Any]) -> Tuple[Any, Any]:
    result: Any = data.get("result", data.get("pass"))
    counts: Any = data.get("cell_counts") or data.get("summary") or data.get("counts")
    matrix = data.get("matrix_evaluation")
    if isinstance(matrix, Mapping):
        result = {"gate_green": matrix.get("gate_green")}
        counts = {
            "case_count_expected": matrix.get("case_count_expected"),
            "case_count_observed": matrix.get("case_count_observed"),
            "missing_cases": len(matrix.get("missing_cases") or []),
            "miss_counters": matrix.get("miss_counters"),
        }
    return result, counts


def enrich_handoff_run_ids(repo_root: Path, artifacts: List[Dict[str, Any]]) -> None:
    """Fill run IDs for lane-level handoff JSON files when they name one exactly."""
    for entry in artifacts:
        if entry.get("source_class") not in {"lane_handoff", "integration_handoff"}:
            continue
        if entry.get("run_id") or entry.get("availability") not in {"present", "unstable"}:
            continue
        try:
            data = json.loads((repo_root / entry["path"]).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            entry["handoff_run_id_parse_status"] = f"parse_failed:{exc.__class__.__name__}"
            continue
        run_id = data.get("run_id") if isinstance(data, Mapping) else None
        if isinstance(run_id, str) and RUN_ID_RE.fullmatch(run_id):
            entry["run_id"] = run_id
            entry["run_status_hint"] = run_status_hint(run_id)
            cls, basis, scope = evidence_hint(entry["path"], str(entry["source_class"]), entry.get("lane"), run_id)
            entry["evidence_class_hint"] = cls
            entry["evidence_class_basis"] = basis + ";run_id_from_handoff_json"
            entry["evidence_scope_hint"] = scope
            entry["handoff_run_id_parse_status"] = "parsed"
        else:
            entry["handoff_run_id_parse_status"] = "run_id_absent_or_invalid"


def build_run_records(repo_root: Path, artifacts: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    grouped: Dict[Tuple[str, str], List[Mapping[str, Any]]] = {}
    for entry in artifacts:
        if entry.get("source_class") not in {"lane_evidence", "integration_evidence"}:
            continue
        run_id = entry.get("run_id")
        lane = entry.get("lane")
        if not run_id or not lane:
            continue
        grouped.setdefault((str(lane), str(run_id)), []).append(entry)

    records: List[Dict[str, Any]] = []
    for (lane, run_id), entries in sorted(grouped.items()):
        evidence_root = f"v26/integration/evidence/{run_id}" if lane == "integration" else f"v26/{lane}/evidence/{run_id}"
        file_entries = [entry for entry in entries if entry.get("entry_type") == "file"]
        summary_rel = None
        for candidate in ("summary.json", "matrix-summary.json"):
            candidate_rel = f"{evidence_root}/{candidate}"
            if any(entry["path"] == candidate_rel for entry in file_entries):
                summary_rel = candidate_rel
                break
        summary_result = None
        summary_counts = None
        summary_parse_status = "absent"
        if summary_rel:
            try:
                data = json.loads((repo_root / summary_rel).read_text(encoding="utf-8"))
                summary_result, summary_counts = parse_summary_counts(data)
                summary_parse_status = "parsed"
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                summary_parse_status = f"parse_failed:{exc.__class__.__name__}"
        cls, basis, scope = evidence_hint(summary_rel or evidence_root, "integration_evidence" if lane == "integration" else "lane_evidence", lane, run_id)
        records.append(
            {
                "lane": lane,
                "run_id": run_id,
                "path": evidence_root,
                "availability": "present",
                "run_status_hint": run_status_hint(run_id),
                "evidence_class_hint": cls,
                "evidence_class_basis": basis,
                "evidence_scope_hint": scope,
                "file_count_in_inventory": len(file_entries),
                "unreadable_file_count": sum(1 for entry in file_entries if entry.get("availability") == "unreadable"),
                "unstable_file_count": sum(1 for entry in file_entries if entry.get("availability") == "unstable"),
                "summary_path": summary_rel,
                "summary_parse_status": summary_parse_status,
                "summary_result": summary_result,
                "summary_counts": summary_counts,
            }
        )

    present_runs = {record["run_id"] for record in records}
    for run_id in EXPECTED_RUN_IDS:
        if run_id in present_runs:
            continue
        lane = run_id.split("-", 1)[0]
        evidence_root = f"v26/integration/evidence/{run_id}" if lane == "integration" else f"v26/{lane}/evidence/{run_id}"
        records.append(
            {
                "lane": lane,
                "run_id": run_id,
                "path": evidence_root,
                "availability": "missing",
                "run_status_hint": run_status_hint(run_id),
                "evidence_class_hint": "E_counterevidence",
                "evidence_class_basis": "expected_run_missing",
                "evidence_scope_hint": None,
                "file_count_in_inventory": 0,
                "unreadable_file_count": 0,
                "unstable_file_count": 0,
                "summary_path": None,
                "summary_parse_status": "absent",
                "summary_result": None,
                "summary_counts": None,
            }
        )
    return sorted(records, key=lambda item: (item["lane"], item["run_id"]))


def verify_plan_pins(artifacts: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    by_path = {entry["path"]: entry for entry in artifacts}
    checks: List[Dict[str, Any]] = []
    for path, expected in sorted(PLAN_PINNED_HASHES.items()):
        entry = by_path.get(path)
        if entry is None:
            status = "missing"
            recomputed = None
        elif entry.get("availability") == "missing":
            status = "missing"
            recomputed = None
        elif entry.get("availability") == "unreadable":
            status = "unreadable"
            recomputed = None
        elif entry.get("hash_status") == "not_hashed_excluded":
            status = "not_hashed_excluded"
            recomputed = None
        else:
            recomputed = entry.get("sha256")
            if entry.get("availability") == "unstable":
                status = "unstable"
            elif recomputed == expected:
                status = "match"
            else:
                status = "mismatch"
        checks.append(
            {
                "path": path,
                "plan_sha256": expected,
                "recomputed_sha256": recomputed,
                "status": status,
                "note": "recomputed during Lane A scan; planning-time value is not trusted as evidence",
            }
        )
    return checks


def increment_nested(bucket: Dict[str, Dict[str, int]], key: str, field: str, amount: int = 1) -> None:
    row = bucket.setdefault(key, {"entries": 0, "hashed_files": 0, "missing_entries": 0, "unreadable_entries": 0, "unstable_entries": 0, "excluded_entries": 0, "bytes_hashed": 0})
    row[field] += amount


def compute_counts(artifacts: Sequence[Mapping[str, Any]], runs: Sequence[Mapping[str, Any]], pin_checks: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    by_source: Dict[str, Dict[str, int]] = {}
    by_lane: Dict[str, Dict[str, int]] = {}
    by_availability: Dict[str, int] = {}
    by_evidence_hint: Dict[str, int] = {}

    for entry in artifacts:
        source = str(entry.get("source_class") or "unknown")
        lane = str(entry.get("lane") or "none")
        availability = str(entry.get("availability") or "unknown")
        hint = str(entry.get("evidence_class_hint") or "none")
        for bucket, key in ((by_source, source), (by_lane, lane)):
            increment_nested(bucket, key, "entries")
            if entry.get("hash_status") == "hashed":
                increment_nested(bucket, key, "hashed_files")
                increment_nested(bucket, key, "bytes_hashed", int(entry.get("bytes") or 0))
            if availability == "missing":
                increment_nested(bucket, key, "missing_entries")
            if availability == "unreadable":
                increment_nested(bucket, key, "unreadable_entries")
            if availability == "unstable":
                increment_nested(bucket, key, "unstable_entries")
            if entry.get("evidence_inclusion") == "excluded_non_evidentiary_support":
                increment_nested(bucket, key, "excluded_entries")
        by_availability[availability] = by_availability.get(availability, 0) + 1
        by_evidence_hint[hint] = by_evidence_hint.get(hint, 0) + 1

    pin_status_counts: Dict[str, int] = {}
    for check in pin_checks:
        status = str(check["status"])
        pin_status_counts[status] = pin_status_counts.get(status, 0) + 1

    return {
        "artifact_entries_total": len(artifacts),
        "file_entries_total": sum(1 for entry in artifacts if entry.get("entry_type") == "file"),
        "directory_entries_total": sum(1 for entry in artifacts if entry.get("entry_type") == "directory"),
        "hashed_files": sum(1 for entry in artifacts if entry.get("hash_status") == "hashed"),
        "bytes_hashed": sum(int(entry.get("bytes") or 0) for entry in artifacts if entry.get("hash_status") == "hashed"),
        "missing_entries": sum(1 for entry in artifacts if entry.get("availability") == "missing"),
        "unreadable_entries": sum(1 for entry in artifacts if entry.get("availability") == "unreadable"),
        "unstable_entries": sum(1 for entry in artifacts if entry.get("availability") == "unstable"),
        "excluded_non_evidentiary_entries": sum(1 for entry in artifacts if entry.get("evidence_inclusion") == "excluded_non_evidentiary_support"),
        "runs_total": len(runs),
        "runs_present": sum(1 for run in runs if run.get("availability") == "present"),
        "runs_missing": sum(1 for run in runs if run.get("availability") == "missing"),
        "plan_pin_checks": pin_status_counts,
        "by_source_class": dict(sorted(by_source.items())),
        "by_lane": dict(sorted(by_lane.items())),
        "by_availability": dict(sorted(by_availability.items())),
        "by_evidence_class_hint": dict(sorted(by_evidence_hint.items())),
    }


def build_inventory(repo_root: Path, generated_utc: Optional[str] = None) -> Dict[str, Any]:
    repo_root = repo_root.resolve()
    artifacts: List[Dict[str, Any]] = []
    specs = default_scan_specs()
    for spec in specs:
        artifacts.extend(scan_spec(repo_root, spec))
    add_missing_expectations(repo_root, artifacts)
    enrich_handoff_run_ids(repo_root, artifacts)

    # Deterministic dedupe by exact path. Earlier scan-root classifications win;
    # exact duplicates should not occur but dedupe makes reused fixtures safe.
    deduped: Dict[str, Dict[str, Any]] = {}
    for entry in artifacts:
        deduped.setdefault(entry["path"], entry)
    artifacts = sorted(deduped.values(), key=lambda item: item["path"])

    runs = build_run_records(repo_root, artifacts)
    pin_checks = verify_plan_pins(artifacts)
    counts = compute_counts(artifacts, runs, pin_checks)
    created = generated_utc or utc_now_z()
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_utc": created,
        "lane": "w9-lane-a-inventory-pins",
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "baseline_status": "lane_a_offline_inventory_baseline_not_a_verdict",
        "does_not_predetermine_p1_p5_verdicts": True,
        "repo_root": str(repo_root),
        "path_format": "repo_relative_posix",
        "scan_method": {
            "mode": "offline_filesystem_scan",
            "hash_algorithm": "sha256",
            "recomputes_current_bytes": True,
            "uses_planning_time_hashes_as_evidence": False,
            "untracked_and_local_files_included": True,
            "cache_directories_excluded_before_descent": sorted(CACHE_DIR_NAMES),
            "cache_policy": "cache directory path is recorded as excluded non-evidentiary support material; contents are not enumerated or hashed as evidence",
            "stability_check": "stat inode/size/mtime captured before and after hashing; changes are reported as unstable",
            "symlink_policy": "file symlinks are pinned by hashing their resolved target bytes only when the target resolves inside the repository; link target metadata is disclosed and outside-repo targets are not hashed",
        },
        "scan_roots": [
            {key: value for key, value in spec.items() if key in {"path", "source_class", "lane", "include_glob"}}
            for spec in specs
        ],
        "counts": counts,
        "plan_pin_verification": pin_checks,
        "unresolved_plan_hash_refs": UNRESOLVED_PLAN_HASH_REFS,
        "runs": runs,
        "artifacts": artifacts,
    }


def build_source_pins(inventory: Mapping[str, Any]) -> Dict[str, Any]:
    pins: List[Dict[str, Any]] = []
    for entry in inventory["artifacts"]:
        pins.append(
            {
                "path": entry["path"],
                "sha256": entry.get("sha256"),
                "bytes": entry.get("bytes"),
                "entry_type": entry.get("entry_type"),
                "availability": entry.get("availability"),
                "hash_status": entry.get("hash_status"),
                "lane": entry.get("lane"),
                "run_id": entry.get("run_id"),
                "run_status_hint": entry.get("run_status_hint"),
                "source_class": entry.get("source_class"),
                "artifact_role": entry.get("artifact_role"),
                "protected_input": entry.get("protected_input"),
                "evidence_inclusion": entry.get("evidence_inclusion"),
                "excluded_reason": entry.get("excluded_reason"),
                "evidence_class_hint": entry.get("evidence_class_hint"),
                "file_kind": entry.get("file_kind"),
                "hash_subject": entry.get("hash_subject"),
                "link_target": entry.get("link_target"),
                "link_target_resolved": entry.get("link_target_resolved"),
                "link_target_within_repo": entry.get("link_target_within_repo"),
                "error": entry.get("error"),
            }
        )
    return {
        "schema_version": SOURCE_PINS_SCHEMA_VERSION,
        "generated_utc": inventory["generated_utc"],
        "lane": inventory["lane"],
        "authorization_boundary": inventory["authorization_boundary"],
        "baseline_status": "lane_a_source_pin_baseline_not_a_verdict",
        "does_not_predetermine_p1_p5_verdicts": True,
        "path_format": inventory["path_format"],
        "counts": inventory["counts"],
        "pins": pins,
    }


def write_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
