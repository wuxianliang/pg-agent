"""Evidence schema validation for v26 W5 Lane C.

The validator enforces the plan §9 JSON minimum plus the exact 34-cell machine
inventory.  It is deliberately strict about silence: all authoritative cells
must be present exactly once with full per-case boundary text.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

from typing import Any, Mapping

from .assertions import HARD_ASSERTION_NAMES
from .inventory import AUTHORIZATION_BOUNDARY, CELL_ORDER, CELL_STATUSES, CELLS_BY_ID, boundary_text_is_complete, status_label
from .miss import validate_miss_rows

SUMMARY_SCHEMA = "w5-summary-v1"
CELL_EVIDENCE_SCHEMA = "w5-cell-evidence-v1"
INDEX_SCHEMA = "w5-evidence-index-v1"
HANDOFF_SCHEMA = "w5-to-w7-v1"
ERROR_CHANNELS = ("unexpected", "schema", "evidence", "infrastructure")


def empty_error_channels() -> dict[str, list[str]]:
    return {channel: [] for channel in ERROR_CHANNELS}


def empty_cell_counts() -> dict[str, int]:
    return {"pass": 0, "fail": 0, "missing": 0, "not_applicable": 0}


def _is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _validate_hash(value: Any, label: str, errors: list[str]) -> None:
    if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
        errors.append(f"{label} must be lowercase sha256 hex")


def validate_compensation_checks(value: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(value, list):
        return ["compensation_checks must be a list"]
    required = {"identity", "send_counter_delta", "new_effect_count", "zero_new_dispatch"}
    for index, row in enumerate(value):
        if not isinstance(row, Mapping):
            errors.append(f"compensation_checks[{index}] is not an object")
            continue
        missing = sorted(required - set(row))
        if missing:
            errors.append(f"compensation_checks[{index}] missing keys {missing}")
        if not _is_nonempty_string(row.get("identity")):
            errors.append(f"compensation_checks[{index}].identity must be a nonempty fiber/episode/seq string")
        for key in ("send_counter_delta", "new_effect_count"):
            if not isinstance(row.get(key), int) or isinstance(row.get(key), bool) or row.get(key) < 0:
                errors.append(f"compensation_checks[{index}].{key} must be a nonnegative integer")
        if not isinstance(row.get("zero_new_dispatch"), bool):
            errors.append(f"compensation_checks[{index}].zero_new_dispatch must be boolean")
    return errors


def validate_cell_entries(cells: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(cells, list):
        return ["cells must be a list"]
    ids = [row.get("id") if isinstance(row, Mapping) else None for row in cells]
    if ids != list(CELL_ORDER):
        errors.append("cells must contain the exact 34 authoritative inventory ids in §9.1 order")
    if len(set(str(item) for item in ids)) != len(ids):
        errors.append("duplicate cell id in cells")
    for index, row in enumerate(cells):
        label = f"cells[{index}]"
        if not isinstance(row, Mapping):
            errors.append(f"{label} is not an object")
            continue
        cell_id = row.get("id")
        spec = CELLS_BY_ID.get(str(cell_id))
        if spec is None:
            errors.append(f"{label} has unknown cell id {cell_id!r}")
            continue
        for key in ("id", "status", "lane", "obligation_class", "provenance", "overlap_semantics", "boundary_text", "evidence_ref"):
            if key not in row:
                errors.append(f"{label} missing required key {key}")
        if row.get("status") not in CELL_STATUSES:
            errors.append(f"{label} invalid status {row.get('status')!r}")
        if row.get("lane") != spec.lane:
            errors.append(f"{label} lane {row.get('lane')!r} does not match inventory {spec.lane!r}")
        if row.get("obligation_class") != spec.obligation_class:
            errors.append(f"{label} obligation_class does not match inventory")
        if row.get("provenance") != spec.provenance:
            errors.append(f"{label} provenance does not match inventory")
        if row.get("overlap_semantics") != spec.overlap_semantics:
            errors.append(f"{label} overlap_semantics does not match inventory")
        if not isinstance(row.get("evidence_ref"), Mapping):
            errors.append(f"{label}.evidence_ref must be an object")
        elif row.get("status") == "pass":
            stored = row["evidence_ref"].get("stored_cell_evidence")
            if not isinstance(stored, Mapping) or not _is_nonempty_string(stored.get("path")):
                errors.append(f"{label}.evidence_ref.stored_cell_evidence must identify the preserved cell artifact for pass")
            elif not isinstance(stored.get("sha256"), str) or len(stored.get("sha256")) != 64:
                errors.append(f"{label}.evidence_ref.stored_cell_evidence.sha256 must be sha256 hex")
        if not boundary_text_is_complete(row.get("boundary_text")):
            errors.append(f"{label}.boundary_text is missing the full per-case boundary template")
        else:
            boundary_text = str(row.get("boundary_text"))
            if spec.cell_id not in boundary_text:
                errors.append(f"{label}.boundary_text does not identify its own cell id")
            if row.get("status") in CELL_STATUSES and f"下的{status_label(str(row.get('status')))}判断" not in boundary_text:
                errors.append(f"{label}.boundary_text status label does not match cell status")
        if "required_evidence_keys" in row and list(row.get("required_evidence_keys") or []) != list(spec.required_evidence_keys):
            errors.append(f"{label}.required_evidence_keys does not match inventory")
    return errors


def validate_summary_document(document: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(document, Mapping):
        return ["summary document is not a JSON object"]
    if document.get("schema_version") != SUMMARY_SCHEMA:
        errors.append(f"schema_version must be {SUMMARY_SCHEMA!r}")
    if not _is_nonempty_string(document.get("run_id")) or not str(document.get("run_id")).startswith("w5-"):
        errors.append("run_id must be a nonempty w5-* string")
    if document.get("boundary") != AUTHORIZATION_BOUNDARY:
        errors.append(f"boundary must be {AUTHORIZATION_BOUNDARY!r}")

    pins = document.get("w4_pins")
    if not isinstance(pins, Mapping):
        errors.append("w4_pins must be an object")
    else:
        if not _is_nonempty_string(pins.get("run_id")):
            errors.append("w4_pins.run_id must be nonempty")
        _validate_hash(pins.get("summary_sha256"), "w4_pins.summary_sha256", errors)
        _validate_hash(pins.get("handoff_sha256"), "w4_pins.handoff_sha256", errors)

    counts = document.get("summary")
    if not isinstance(counts, Mapping):
        errors.append("summary counts must be an object")
    else:
        if set(counts) != {"pass", "fail", "missing", "not_applicable"}:
            errors.append("summary counts must exactly contain pass/fail/missing/not_applicable")
        for key in ("pass", "fail", "missing", "not_applicable"):
            if not isinstance(counts.get(key), int) or isinstance(counts.get(key), bool) or counts.get(key) < 0:
                errors.append(f"summary.{key} must be a nonnegative integer")

    error_channels = document.get("errors")
    if not isinstance(error_channels, Mapping):
        errors.append("errors must be an object")
    else:
        for channel in ERROR_CHANNELS:
            if not isinstance(error_channels.get(channel), list):
                errors.append(f"errors.{channel} must be a list")

    cells = document.get("cells")
    cell_errors = validate_cell_entries(cells)
    errors.extend(cell_errors)
    if isinstance(cells, list) and isinstance(counts, Mapping):
        actual = empty_cell_counts()
        for row in cells:
            if isinstance(row, Mapping) and row.get("status") in actual:
                actual[str(row.get("status"))] += 1
        for key, value in actual.items():
            if counts.get(key) != value:
                errors.append(f"summary.{key} count {counts.get(key)!r} does not match cells count {value}")
        if sum(actual.values()) != 34:
            errors.append(f"cells count sum is {sum(actual.values())}, expected 34")

    miss_rows = document.get("miss_dispositions")
    errors.extend(validate_miss_rows(miss_rows if isinstance(miss_rows, list) else []))

    errors.extend(validate_compensation_checks(document.get("compensation_checks")))

    hard = document.get("hard_assertions")
    if not isinstance(hard, Mapping):
        errors.append("hard_assertions must be an object")
    else:
        if sorted(hard) != sorted(HARD_ASSERTION_NAMES):
            errors.append("hard_assertions keys do not exactly match the 33-name registry")
        for name, row in hard.items():
            if not isinstance(row, Mapping) or row.get("state") not in {"pass", "fail", "missing"}:
                errors.append(f"hard_assertions.{name} must be an object with pass/fail/missing state")

    result = document.get("result")
    if result not in {"pass", "fail"}:
        errors.append("result must be pass or fail")
    elif result == "pass" and isinstance(cells, list):
        for row in cells:
            if not isinstance(row, Mapping):
                continue
            spec = CELLS_BY_ID.get(str(row.get("id")))
            if spec is None:
                continue
            if spec.obligation_class == "required" and row.get("status") != "pass":
                errors.append(f"result pass is inconsistent with required cell {spec.cell_id} status {row.get('status')!r}")
            if spec.obligation_class == "reference" and row.get("status") not in {"pass", "not_applicable", "missing"}:
                errors.append(f"result pass is inconsistent with reference cell {spec.cell_id} status {row.get('status')!r}")
        if isinstance(hard, Mapping) and any(isinstance(row, Mapping) and row.get("state") != "pass" for row in hard.values()):
            errors.append("result pass is inconsistent with non-pass hard assertion")
        if isinstance(error_channels, Mapping) and any(error_channels.get(channel) for channel in ERROR_CHANNELS):
            errors.append("result pass is inconsistent with nonempty error channels")
    return errors


def validate_cell_evidence_document(document: Mapping[str, Any]) -> list[str]:
    """Validate a future per-cell/iteration artifact written under a run."""
    errors: list[str] = []
    if not isinstance(document, Mapping):
        return ["cell evidence is not a JSON object"]
    if document.get("schema_version") != CELL_EVIDENCE_SCHEMA:
        errors.append(f"schema_version must be {CELL_EVIDENCE_SCHEMA!r}")
    cell_id = str(document.get("cell_id") or "")
    if cell_id not in CELLS_BY_ID:
        errors.append(f"unknown cell_id {cell_id!r}")
    if not _is_nonempty_string(document.get("run_id")) or not str(document.get("run_id")).startswith("w5-"):
        errors.append("cell evidence run_id must be a nonempty w5-* string")
    if document.get("status") not in CELL_STATUSES:
        errors.append("cell evidence status must be one of pass/fail/missing/not_applicable")
    if document.get("authorization_boundary") != AUTHORIZATION_BOUNDARY:
        errors.append(f"authorization_boundary must be {AUTHORIZATION_BOUNDARY!r}")
    if not boundary_text_is_complete(document.get("boundary_text")):
        errors.append("boundary_text is not the full per-case boundary template")
    elif cell_id in CELLS_BY_ID and cell_id not in str(document.get("boundary_text")):
        errors.append("boundary_text does not identify the cell evidence cell_id")
    if document.get("status") in CELL_STATUSES and f"下的{status_label(str(document.get('status')))}判断" not in str(document.get("boundary_text")):
        errors.append("boundary_text status label does not match cell evidence status")
    if "evidence" not in document or not isinstance(document.get("evidence"), Mapping):
        errors.append("evidence must be an object")
    return errors


def validate_index_document(document: Mapping[str, Any]) -> list[str]:
    errors: list[str] = []
    if document.get("schema_version") != INDEX_SCHEMA:
        errors.append(f"schema_version must be {INDEX_SCHEMA!r}")
    if not _is_nonempty_string(document.get("run_id")):
        errors.append("index run_id must be nonempty")
    if document.get("index_written_last") is not True:
        errors.append("index_written_last must be true")
    if not isinstance(document.get("files"), Mapping):
        errors.append("index files must be an object")
    else:
        for path, digest in document["files"].items():
            if not _is_nonempty_string(path):
                errors.append("index files contains an empty path key")
            _validate_hash(digest, f"index.files.{path}", errors)
    if document.get("boundary") != AUTHORIZATION_BOUNDARY:
        errors.append(f"boundary must be {AUTHORIZATION_BOUNDARY!r}")
    return errors
