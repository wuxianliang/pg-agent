#!/usr/bin/env python3
"""Shared stdlib-only constants and utilities for the W9 Lane E validator."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

AUTHORIZATION_BOUNDARY = "spike_only_not_production"
AUTHORITATIVE_TOKEN = "pass_w9_feasibility_handoff_consistency_spike_only_not_production"
PROPOSITIONS = ["P1", "P2", "P3", "P4", "P5"]
DEBT_IDS = ["D1", "D2", "D3", "D4", "D5"]

CONTROLLED_VERDICT_CATEGORIES = {
    "feasible_spike_only",
    "conditionally_feasible_spike_only",
    "not_feasible_observed_in_spike",
    "insufficient_evidence",
}
CONTROLLED_CONFIDENCE = {"high", "medium", "low"}
CONTROLLED_EVIDENCE_CLASSES = {
    "A_direct_reviewed",
    "B_direct_unreviewed",
    "C_contested",
    "D_corroborating",
    "E_counterevidence",
    "F_context",
}
CONTROLLED_GAP_STATUSES = {
    "open_carried",
    "partially_advanced_not_closed",
    "missing_probe_confirmed",
    "open_w9_limitation",
}
CONTROLLED_FAILURE_KINDS = {
    "red_run",
    "fail_review",
    "known_defect",
    "unresolved_contradiction",
    "missing_probe",
    "stop_condition",
}
CONTROLLED_FAILURE_DISPOSITIONS = {
    "closed_by_repair",
    "open_limitation",
    "open_contradiction",
    "accepted_scope_limit",
    "stop_condition_active",
}
CONTROLLED_FAILURE_OBSERVED = {"red", "fail", "incomplete", "contested", "missing"}

REQUIRED_RED_OR_FAIL_RUNS = {
    # W2 red/incomplete sequence from plan section 6.2.
    "w2-20261205T023710Z-52142x458000",
    "w2-20261205T023819Z-58731x833000",
    "w2-20261205T023944Z-63002x786000",
    "w2-20261205T024109Z-66824x118000",
    "w2-20261205T024206Z-69744x724000",
    "w2-20261205T024237Z-71345x914000",
    # W3 red/fail sequence from plan section 6.2.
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
    # W4 red sequence from plan section 6.2.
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
    # Other red/FAIL-reviewed runs from plan section 6.2.
    "w6-20261206T152452Z-6251x342000",
    "integration-20261207T124521Z-12980x423223",
    "integration-20261207T134656Z-99523x792372",
    "w7-20261207T184459Z-63364x27fa79",
    "w7-20261207T190326Z-86580xf44c17",
    "w8-20261208T043927Z-4553xb68411",
}

REQUIRED_CARRIED_GAP_STATUSES = {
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
    "W8-MISS-02": {"open_carried", "missing_probe_confirmed"},
    "W8-MISS-03": "open_carried",
    "W8-MISS-04": "open_carried",
}
REQUIRED_W9_GAPS = {"W9-MISS-01", "W9-MISS-02", "W9-MISS-03", "W9-MISS-04", "W9-MISS-05"}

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

PLACEHOLDER_TOKENS = (
    "tbd",
    "todo",
    "placeholder",
    "pending_final_machine_verdict",
    "pending_lane_c_machine_debt_finalization",
    "<missing>",
    "fill-in",
    "fill in",
)

VERDICT_MD_PATH = "v26/designs/feasibility-verdict-2026-12-08.md"
HISTORICAL_VERDICT_MD_PATH = "v26/designs/feasibility-verdict-2026-12-05.md"
LANE_D_INPUT_PATH = "v26/w9/verdict/generated/lane-d-verdict-input.json"
W9_README_PATH = "v26/w9/README.md"
DRY_RUN_PREFIX = "v26/w9/.build/w9-dry-evidence/"
EVIDENCE_PREFIX = "v26/w9/evidence/"


@dataclass
class CheckResult:
    check_id: str
    status: str
    errors: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def pass_(cls, check_id: str, **details: Any) -> "CheckResult":
        return cls(check_id=check_id, status="pass", details=details)

    @classmethod
    def fail(cls, check_id: str, errors: Iterable[str], **details: Any) -> "CheckResult":
        return cls(check_id=check_id, status="fail", errors=list(errors), details=details)

    @classmethod
    def missing(cls, check_id: str, errors: Iterable[str], **details: Any) -> "CheckResult":
        return cls(check_id=check_id, status="missing", errors=list(errors), details=details)

    @classmethod
    def not_applicable(cls, check_id: str, reason: str, **details: Any) -> "CheckResult":
        return cls(check_id=check_id, status="not_applicable", details={"reason": reason, **details})


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"JSON artifact is not an object: {path}")
    return value


def dump_json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_json(data), encoding="utf-8")


def is_sha256(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def repo_rel(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def is_safe_repo_relative(path: str) -> bool:
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    parts = Path(path).parts
    return ".." not in parts and not any(part in {"", "."} for part in parts)


def resolve_repo_path(root: Path, rel: str) -> Path:
    if not is_safe_repo_relative(rel):
        raise ValueError(f"unsafe repo-relative path: {rel!r}")
    return root / rel


def iter_text(value: Any) -> Iterable[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from iter_text(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_text(item)


def iter_objects(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from iter_objects(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_objects(item)


def nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def contains_placeholder(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in PLACEHOLDER_TOKENS)


def json_pointer_get(document: Any, pointer: str) -> Any:
    if not pointer.startswith("/"):
        raise KeyError(f"not a JSON pointer: {pointer}")
    current = document
    for raw_part in pointer.strip("/").split("/") if pointer != "/" else [""]:
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(part)]
        elif isinstance(current, dict):
            current = current[part]
        else:
            raise KeyError(pointer)
    return current


def evidence_pointer_candidates(pointer: str) -> list[str]:
    """Normalize the two evidence-map pointer shapes used in W9 artifacts."""
    if pointer.startswith("evidence-map.json#"):
        return [pointer.split("#", 1)[1]]
    if pointer.startswith("#"):
        return [pointer[1:]]
    if pointer.startswith("/"):
        return [pointer]
    return []


def proposition_index(evidence_map: dict[str, Any], prop: str) -> int | None:
    for index, body in enumerate(evidence_map.get("propositions", []) or []):
        if body.get("proposition") == prop:
            return index
    return None


def resolve_evidence_ref(evidence_map: dict[str, Any], ref: Any) -> Any:
    """Resolve an evidence reference object or evidence-map JSON pointer.

    Lane B stores propositions as an array, so references such as
    evidence-map.json#/propositions/P1/adversarial_evidence are first rewritten
    to the numeric array position. Already materialized objects are returned as-is.
    """
    if isinstance(ref, dict):
        return ref
    if not isinstance(ref, str):
        raise KeyError(f"unsupported evidence reference type: {type(ref).__name__}")
    candidates = evidence_pointer_candidates(ref)
    if not candidates:
        raise KeyError(f"unsupported evidence reference: {ref}")
    pointer = candidates[0]
    parts = pointer.strip("/").split("/")
    if len(parts) >= 2 and parts[0] == "propositions" and re.fullmatch(r"P[1-5]", parts[1]):
        idx = proposition_index(evidence_map, parts[1])
        if idx is None:
            raise KeyError(f"unknown proposition in evidence reference: {ref}")
        parts[1] = str(idx)
        pointer = "/" + "/".join(parts)
    return json_pointer_get(evidence_map, pointer)


def collect_artifact_refs(*docs: Any) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    for doc in docs:
        for obj in iter_objects(doc):
            if "path" in obj and ("sha256" in obj or "availability" in obj or "bytes" in obj):
                refs.append(obj)
    return refs


def flatten_errors(prefix: str, errors: Iterable[str]) -> list[str]:
    return [f"{prefix}: {error}" for error in errors]
