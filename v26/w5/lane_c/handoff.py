"""Run-scoped immutable W5→W7 handoff writer and schema validation.

C0 implements only the writer/validator.  The authoritative gate does not use
this module to emit a handoff until a later green closeout integration exists.
Unlike W4, there is no singleton overwrite path: the only valid authoritative
location is ``v26/w5/handoff/<run-id>/w5-to-w7.json`` and the file is O_EXCL
immutable.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from pathlib import Path
from typing import Any, Iterable, Mapping

from .evidence import EvidenceWriteError, EvidenceWriter, prepare_run_dir, sha256_file
from .inventory import AUTHORIZATION_BOUNDARY
from .miss import validate_miss_rows
from .pins import EXPECTED_FORBIDDEN_DEPENDENCIES, PINNED_W4_HANDOFF_SHA256, PINNED_W4_RUN_ID, PINNED_W4_SUMMARY_SHA256
from .schema import HANDOFF_SCHEMA

HANDOFF_FILENAME = "w5-to-w7.json"
HANDOFF_REQUIRED_KEYS = {
    "schema_version",
    "run_id",
    "result",
    "boundary",
    "w4_pins",
    "write_surface_closure",
    "hard_assertion_summaries",
    "missing_dispositions",
    "forbidden_dependencies",
    "direct_overlap_labels",
    "evidence_hashes",
}
HANDOFF_ASSERTION_GROUPS = ("retirement", "inverse", "compensation", "observation", "admission")
FORBIDDEN_SELF_HASH_KEYS = {"self_sha256", "self_hash", "own_sha256", "own_hash", "w5_handoff_sha256", "w5_to_w7_sha256"}
ALLOWED_OVERLAP_LABELS = {"drain_chain", "drain_chain_only", "missing/unadjudicated", "unadjudicated"}


def _valid_sha256(value: Any) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def _contains_forbidden_self_hash_key(value: Any, path: str = "") -> list[str]:
    found: list[str] = []
    if isinstance(value, Mapping):
        for key, child in value.items():
            key_text = str(key)
            child_path = f"{path}.{key_text}" if path else key_text
            normalized = key_text.lower()
            if normalized in FORBIDDEN_SELF_HASH_KEYS or (normalized == "handoff_sha256" and not child_path.startswith("w4_pins.")):
                found.append(child_path)
            found.extend(_contains_forbidden_self_hash_key(child, child_path))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_contains_forbidden_self_hash_key(child, f"{path}[{index}]"))
    return found


def _validate_green_summary_link(document: Mapping[str, Any], summary_document: Mapping[str, Any], errors: list[str]) -> None:
    if summary_document.get("run_id") != document.get("run_id"):
        errors.append("handoff run_id does not match the green summary run_id")
    if summary_document.get("result") != "pass":
        errors.append("handoff may only be written from a green summary")
    hard = summary_document.get("hard_assertions")
    if not isinstance(hard, Mapping) or any(not isinstance(row, Mapping) or row.get("state") != "pass" for row in hard.values()):
        errors.append("handoff requires every summary hard assertion to be pass")
    cells = summary_document.get("cells")
    if not isinstance(cells, list) or any(not isinstance(row, Mapping) or (row.get("status") == "fail") for row in cells):
        errors.append("handoff requires a summary with no failed cells")


def validate_w5_to_w7_handoff(document: Mapping[str, Any], *, summary_document: Mapping[str, Any] | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(document, Mapping):
        return ["handoff document is not a JSON object"]
    missing_keys = sorted(HANDOFF_REQUIRED_KEYS - set(document))
    if missing_keys:
        errors.append(f"handoff missing required keys: {missing_keys}")
    if "index_sha256" in document:
        errors.append("handoff must not contain index_sha256; the index is written after the handoff and records its hash")
    if document.get("schema_version") != HANDOFF_SCHEMA:
        errors.append(f"handoff schema_version must be {HANDOFF_SCHEMA!r}")
    if not isinstance(document.get("run_id"), str) or not str(document.get("run_id")).startswith("w5-"):
        errors.append("handoff run_id must be a nonempty w5-* string")
    if document.get("result") != "pass_green_spike_only":
        errors.append("handoff is green-closeout-only; result must be pass_green_spike_only")
    if document.get("boundary") != AUTHORIZATION_BOUNDARY:
        errors.append(f"handoff boundary must be {AUTHORIZATION_BOUNDARY!r}")

    pins = document.get("w4_pins")
    expected_pins = {
        "run_id": PINNED_W4_RUN_ID,
        "summary_sha256": PINNED_W4_SUMMARY_SHA256,
        "handoff_sha256": PINNED_W4_HANDOFF_SHA256,
    }
    if pins != expected_pins:
        errors.append("handoff w4_pins do not exactly match the frozen W4 provenance pins")

    closure = document.get("write_surface_closure")
    if not isinstance(closure, Mapping) or not closure:
        errors.append("handoff write_surface_closure must be a nonempty object")
    elif not isinstance(closure.get("unauthorized_committed_rows"), list) or closure.get("unauthorized_committed_rows") != []:
        errors.append("handoff write_surface_closure.unauthorized_committed_rows must be an explicitly empty list")

    groups = document.get("hard_assertion_summaries")
    if not isinstance(groups, Mapping):
        errors.append("handoff hard_assertion_summaries must be an object")
    else:
        if sorted(groups) != sorted(HANDOFF_ASSERTION_GROUPS):
            errors.append("handoff hard_assertion_summaries must exactly contain retirement/inverse/compensation/observation/admission")
        for group in HANDOFF_ASSERTION_GROUPS:
            row = groups.get(group)
            if not isinstance(row, Mapping) or row.get("state") != "pass":
                errors.append(f"handoff hard_assertion_summaries.{group}.state must be pass")

    miss_rows = document.get("missing_dispositions")
    errors.extend("handoff " + error for error in validate_miss_rows(miss_rows if isinstance(miss_rows, list) else []))

    if document.get("forbidden_dependencies") != EXPECTED_FORBIDDEN_DEPENDENCIES:
        errors.append("handoff forbidden_dependencies do not exactly match the frozen forbidden dependency list")

    labels = document.get("direct_overlap_labels")
    if not isinstance(labels, Mapping):
        errors.append("handoff direct_overlap_labels must be an object")
    else:
        if set(labels) != {"W4-MISS-17", "W4-MISS-18"}:
            errors.append("handoff direct_overlap_labels must exactly cover W4-MISS-17 and W4-MISS-18")
        for key, value in labels.items():
            if value not in ALLOWED_OVERLAP_LABELS:
                errors.append(f"handoff direct_overlap_labels.{key} must preserve non-direct/missing overlap semantics")

    evidence_hashes = document.get("evidence_hashes")
    if not isinstance(evidence_hashes, Mapping) or not evidence_hashes:
        errors.append("handoff evidence_hashes must be a nonempty object")
    else:
        for path, digest in evidence_hashes.items():
            if not isinstance(path, str) or not path:
                errors.append("handoff evidence_hashes contains an empty path key")
            if not _valid_sha256(digest):
                errors.append(f"handoff evidence_hashes.{path} must be lowercase sha256 hex")

    self_hash_paths = _contains_forbidden_self_hash_key(document)
    if self_hash_paths:
        errors.append("handoff contains forbidden self-hash keys: " + ",".join(self_hash_paths))
    if summary_document is not None:
        _validate_green_summary_link(document, summary_document, errors)
    return errors


def _authoritative_handoff_root(path: Path) -> bool:
    return path.resolve().parts[-3:] == ("v26", "w5", "handoff")


def write_run_scoped_handoff(
    handoff_root: Path,
    run_id: str,
    document: Mapping[str, Any],
    *,
    connections: Iterable[Any] = (),
    summary_document: Mapping[str, Any] | None = None,
    allow_non_authoritative_root: bool = False,
) -> Path:
    """Validate and write one immutable run-scoped handoff.

    The function returns the written path.  It never writes or replaces a
    singleton path and never computes or embeds the handoff's own hash; callers
    may hash the returned file afterwards for the run index.
    """
    if not allow_non_authoritative_root and not _authoritative_handoff_root(handoff_root):
        raise EvidenceWriteError("refusing handoff outside authoritative v26/w5/handoff root")
    errors = validate_w5_to_w7_handoff(document, summary_document=summary_document)
    if errors:
        raise EvidenceWriteError("refusing invalid W5→W7 handoff: " + "; ".join(errors))
    if document.get("run_id") != run_id:
        raise EvidenceWriteError("handoff run_id does not match the run-scoped directory run_id")
    run_dir = prepare_run_dir(handoff_root, run_id, label="handoff")
    writer = EvidenceWriter(run_dir, connections=connections)
    path = writer.write_json_exclusive(Path(HANDOFF_FILENAME), dict(document))
    _ = sha256_file(path)
    return path
