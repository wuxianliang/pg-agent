"""W5 authoritative gate integration support owned by Lane C.

This module validates frozen input pins, canonically discovers runner
integration modules, executes only registered runners, independently derives
facts/write-surface closure from raw evidence, and builds the authoritative
summary plus green-only handoff closeout.  Missing Lane A/B/C evidence remains
explicit missing/infrastructure, never pass.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c.gate", _identity_module)
elif __name__ == "lane_c.gate":
    _identity_sys.modules.setdefault("v26.w5.lane_c.gate", _identity_module)

from dataclasses import dataclass, field, replace
import importlib
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Mapping

from .assertions import evaluate_hard_assertions, validate_assertion_registry
from .comparator import CellComparison, compare_many
from .closeout import build_w5_handoff_document, handoff_evidence_hashes
from .evidence import EvidenceWriteError, EvidenceWriter, prepare_run_dir, sha256_file, utc_now
from .facts import derive_gate_facts
from .inventory import AUTHORIZATION_BOUNDARY, CELL_ORDER, CELLS_BY_ID, GATE_CELLS, REFERENCE_CELL_IDS, REQUIRED_CELL_IDS, render_boundary_text, validate_inventory
from .miss import miss_rows_as_dicts, validate_miss_registry
from .pins import (
    EXPECTED_FORBIDDEN_DEPENDENCIES,
    IMPLEMENTATION_AUTHORIZATION_EXACT_TEXT,
    PINNED_DEEP_PLAN_INPUT_SHA256,
    PINNED_DEEP_PLAN_SHA256,
    PINNED_IMPLEMENTATION_AUTHORIZATION_SHA256,
    PINNED_INPUT_MANIFEST_SHA256,
    PINNED_W4_HANDOFF_SHA256,
    PINNED_W4_RUN_ID,
    PINNED_W4_SUMMARY_SHA256,
)
from .registry import CellRunnerRegistry, RunnerRegistryError, validate_runner_observation_contract
from .schema import CELL_EVIDENCE_SCHEMA, INDEX_SCHEMA, SUMMARY_SCHEMA, empty_cell_counts, empty_error_channels, validate_cell_evidence_document, validate_index_document, validate_summary_document
from .write_surface import audit_write_surfaces
from .handoff import write_run_scoped_handoff

EXPECTED_W4_COUNTS = {"pass": 1093, "fail": 0, "missing": 9, "not_applicable": 0}
EXPECTED_W4_EMITTED_MISSING = [
    "W4-MISS-04",
    "W4-MISS-06",
    "W4-MISS-08",
    "W4-MISS-09",
    "W4-MISS-10",
    "W4-MISS-15",
    "W4-MISS-16",
    "W4-MISS-17",
    "W4-MISS-18",
]

RUNNER_MODULE_SPECS = (
    ("lane_a", "v26/w5/lane_a/gate_runners.py", "v26.w5.lane_a.gate_runners"),
    ("lane_b", "v26/w5/lane_b/gate_runners.py", "v26.w5.lane_b.gate_runners"),
    ("lane_c_observation_probes", "v26/w5/lane_c/observation_probes.py", "v26.w5.lane_c.observation_probes"),
)

@dataclass(frozen=True)
class PinCheck:
    label: str
    path: str
    expected_sha256: str | None
    actual_sha256: str | None
    exists: bool
    ok: bool
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "path": self.path,
            "expected_sha256": self.expected_sha256,
            "actual_sha256": self.actual_sha256,
            "exists": self.exists,
            "ok": self.ok,
            "detail": self.detail,
        }


@dataclass
class PreflightValidation:
    preflight: dict[str, Any]
    input_manifest: dict[str, Any]
    checks: list[PinCheck] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    w4_pins: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors and all(check.ok for check in self.checks)

    def as_facts(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "checks": [check.as_dict() for check in self.checks],
            "w4_pins": dict(self.w4_pins),
        }


def _read_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(value, dict):
        return None, "top-level JSON value is not an object"
    return value, None


def _repo_relative(path: str) -> bool:
    return bool(path) and not Path(path).is_absolute() and ".." not in Path(path).parts


def _hash_repo_file(repo_root: Path, relative: str) -> tuple[str | None, bool, str | None]:
    if not _repo_relative(relative):
        return None, False, "unsafe non-repository-relative path"
    path = repo_root / relative
    if not path.is_file():
        return None, False, None
    try:
        return sha256_file(path), True, None
    except OSError as exc:
        return None, True, f"{type(exc).__name__}: {exc}"


def validate_frozen_preflight(repo_root: Path) -> PreflightValidation:
    """Validate W4/preflight/input-manifest pins without network or database IO."""
    preflight_path = repo_root / "v26/w5/preflight/wi0-freeze-preflight.json"
    manifest_path = repo_root / "v26/w5/input-manifest.json"
    preflight: dict[str, Any] = {}
    manifest: dict[str, Any] = {}
    errors: list[str] = []
    checks: list[PinCheck] = []

    loaded, error = _read_json(preflight_path)
    if loaded is None:
        errors.append(f"cannot read preflight freeze: {error}")
    else:
        preflight = loaded
    loaded, error = _read_json(manifest_path)
    if loaded is None:
        errors.append(f"cannot read input manifest: {error}")
    else:
        manifest = loaded

    result = PreflightValidation(preflight=preflight, input_manifest=manifest, errors=errors)

    def add_hash_check(label: str, relative: str, expected: str | None, detail: str = "") -> None:
        actual, exists, io_error = _hash_repo_file(repo_root, relative)
        ok = exists and io_error is None and expected is not None and actual == expected
        check_detail = detail
        if io_error:
            check_detail = (check_detail + "; " if check_detail else "") + io_error
        if expected is None:
            check_detail = (check_detail + "; " if check_detail else "") + "no expected hash supplied"
        checks.append(PinCheck(label, relative, expected, actual, exists, ok, check_detail))
        if not ok:
            result.errors.append(f"{label}: hash/existence mismatch for {relative}")

    if preflight.get("schema_version") != "w5-wi0-freeze-preflight-v1":
        result.errors.append("preflight schema_version is not w5-wi0-freeze-preflight-v1")
    if preflight.get("validation_result") != "pass":
        result.errors.append("preflight validation_result is not pass")

    reading_set = preflight.get("reading_set")
    if not isinstance(reading_set, list) or not reading_set:
        result.errors.append("preflight reading_set is missing or empty")
    else:
        for index, row in enumerate(reading_set):
            if not isinstance(row, Mapping):
                result.errors.append(f"preflight reading_set[{index}] is not an object")
                continue
            add_hash_check(
                f"reading_set[{index}]",
                str(row.get("path") or ""),
                str(row.get("sha256") or "") or None,
                "preflight reading-set exact pin",
            )

    # Independent compile-time pins make a consistent simultaneous edit of the
    # manifest/preflight insufficient to move the W4 provenance or plan input.
    add_hash_check("input_manifest_compile_time_pin", "v26/w5/input-manifest.json", PINNED_INPUT_MANIFEST_SHA256)
    add_hash_check("deep_plan_input_compile_time_pin", "docs/plans/v26-w5-deep-plan-input-2026-12-06.md", PINNED_DEEP_PLAN_INPUT_SHA256)
    add_hash_check("deep_plan_compile_time_pin", "docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md", PINNED_DEEP_PLAN_SHA256)
    add_hash_check("implementation_authorization_compile_time_pin", "docs/reviews/v26-w5-implementation-authorization-2026-12-06.md", PINNED_IMPLEMENTATION_AUTHORIZATION_SHA256)
    add_hash_check("w4_summary_compile_time_pin", f"v26/w4/evidence/{PINNED_W4_RUN_ID}/summary.json", PINNED_W4_SUMMARY_SHA256)
    add_hash_check("w4_handoff_compile_time_pin", "v26/w4/handoff/w4-to-w5.json", PINNED_W4_HANDOFF_SHA256)

    w4 = preflight.get("w4_provenance") if isinstance(preflight.get("w4_provenance"), Mapping) else {}
    manifest_w4 = manifest.get("w4_provenance") if isinstance(manifest.get("w4_provenance"), Mapping) else {}
    pin_expectations = {
        "run_id": PINNED_W4_RUN_ID,
        "summary_sha256_actual": PINNED_W4_SUMMARY_SHA256,
        "summary_sha256_expected": PINNED_W4_SUMMARY_SHA256,
        "handoff_sha256_actual": PINNED_W4_HANDOFF_SHA256,
        "handoff_sha256_expected": PINNED_W4_HANDOFF_SHA256,
        "gate_result": "pass_green_spike_only",
        "summary_result": "pass",
        "cell_counts": EXPECTED_W4_COUNTS,
        "emitted_missing": EXPECTED_W4_EMITTED_MISSING,
    }
    for key, expected in pin_expectations.items():
        if w4.get(key) != expected:
            result.errors.append(f"preflight w4_provenance.{key} expected {expected!r}, got {w4.get(key)!r}")
    manifest_expectations = {
        "run_id": PINNED_W4_RUN_ID,
        "summary_sha256": PINNED_W4_SUMMARY_SHA256,
        "handoff_sha256": PINNED_W4_HANDOFF_SHA256,
        "gate_result": "pass_green_spike_only",
        "summary_result": "pass",
        "cell_counts": EXPECTED_W4_COUNTS,
        "unexpected_missing_count": 0,
        "schema_errors": [],
        "evidence_write_errors": [],
        "infrastructure_errors": [],
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
    }
    for key, expected in manifest_expectations.items():
        if manifest_w4.get(key) != expected:
            result.errors.append(f"input manifest w4_provenance.{key} expected {expected!r}, got {manifest_w4.get(key)!r}")

    forbidden = manifest.get("forbidden_dependencies") if isinstance(manifest.get("forbidden_dependencies"), Mapping) else {}
    if forbidden.get("values") != EXPECTED_FORBIDDEN_DEPENDENCIES:
        result.errors.append("input manifest forbidden_dependencies.values mismatch")
    preflight_forbidden = preflight.get("forbidden_dependencies_trust_boundary") if isinstance(preflight.get("forbidden_dependencies_trust_boundary"), Mapping) else {}
    if preflight_forbidden.get("values") != EXPECTED_FORBIDDEN_DEPENDENCIES:
        result.errors.append("preflight forbidden_dependencies_trust_boundary.values mismatch")

    authorization_chain = preflight.get("authorization_chain") if isinstance(preflight.get("authorization_chain"), Mapping) else {}
    startup_flags = authorization_chain.get("startup_input_manifest_historical_flags") if isinstance(authorization_chain.get("startup_input_manifest_historical_flags"), Mapping) else {}
    for key in ("implementation_authorized", "orchestrate_authorized", "sql_gate_or_evidence_generation_authorized"):
        if startup_flags.get(key) is not False:
            result.errors.append(f"startup historical flag {key} is not false")
    authorization = manifest.get("authorization") if isinstance(manifest.get("authorization"), Mapping) else {}
    for key in ("implementation_authorized", "orchestrate_authorized", "sql_gate_or_evidence_generation_authorized"):
        if authorization.get(key) is not False:
            result.errors.append(f"input manifest startup authorization.{key} is not false")

    auth_path = repo_root / "docs/reviews/v26-w5-implementation-authorization-2026-12-06.md"
    try:
        auth_text = auth_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        result.errors.append(f"cannot read implementation authorization: {type(exc).__name__}: {exc}")
    else:
        if IMPLEMENTATION_AUTHORIZATION_EXACT_TEXT not in auth_text:
            result.errors.append("implementation authorization exact text is absent")

    result.checks = checks
    result.w4_pins = {
        "run_id": PINNED_W4_RUN_ID,
        "summary_sha256": PINNED_W4_SUMMARY_SHA256,
        "handoff_sha256": PINNED_W4_HANDOFF_SHA256,
    }
    return result


@dataclass(frozen=True)
class IntegrationInput:
    name: str
    path: str
    status: str
    detail: str
    registered_cells: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "status": self.status,
            "detail": self.detail,
            "registered_cells": list(self.registered_cells),
        }


def _sql_loader_missing_includes(w5_dir: Path) -> tuple[list[str], str | None]:
    loader = w5_dir / "sql" / "000_load.sql"
    if not loader.is_file():
        return [], "v26/w5/sql/000_load.sql is absent"
    try:
        text = loader.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [], f"cannot read SQL loader: {type(exc).__name__}: {exc}"
    missing: list[str] = []
    for match in re.finditer(r"^\\ir\s+([^\s]+)", text, flags=re.MULTILINE):
        include = match.group(1)
        if not (loader.parent / include).is_file():
            missing.append(include)
    return missing, None


def discover_integration_inputs(w5_dir: Path, registry: CellRunnerRegistry, context: Mapping[str, Any]) -> tuple[list[IntegrationInput], list[str], list[str]]:
    """Discover canonical Lane A/B/C runner modules and register their runners.

    Runner modules are imported by canonical package name, never by path-based
    module identity.  File existence is checked against the selected ``w5_dir``
    first so synthetic narrow-test roots can honestly represent missing inputs.
    """
    repo_root = Path(w5_dir).resolve().parent.parent
    repo_text = str(repo_root)
    if repo_text not in sys.path:
        sys.path.insert(0, repo_text)
    inputs: list[IntegrationInput] = []
    schema_errors: list[str] = []
    infrastructure_errors: list[str] = []

    sql_missing, sql_error = _sql_loader_missing_includes(w5_dir)
    if sql_error:
        inputs.append(IntegrationInput("lane_a_sql_loader", "v26/w5/sql/000_load.sql", "missing", sql_error))
    elif sql_missing:
        inputs.append(IntegrationInput("lane_a_sql_loader", "v26/w5/sql/000_load.sql", "incomplete", "SQL loader references files not currently present: " + ",".join(sql_missing)))
    else:
        inputs.append(IntegrationInput("lane_a_sql_loader", "v26/w5/sql/000_load.sql", "present", "loader include closure exists"))

    fixture_root = w5_dir / "fixtures"
    if fixture_root.is_dir():
        inputs.append(IntegrationInput("lane_b_fixture_root", "v26/w5/fixtures", "present", "fixture root exists"))
    else:
        inputs.append(IntegrationInput("lane_b_fixture_root", "v26/w5/fixtures", "missing", "fixture root absent; no A→B→C fixture/fake-executor inputs are available"))

    for name, relative, canonical_module in RUNNER_MODULE_SPECS:
        path = w5_dir.parent.parent / relative
        if not path.is_file():
            detail = "runner integration module absent; dependent authoritative cells remain missing"
            if name == "lane_c_observation_probes":
                detail = "W5-03 observation probe module absent; dependent cells remain missing"
            inputs.append(IntegrationInput(name, relative, "missing", detail))
            continue
        before = set(registry.registered_cell_ids())
        try:
            module = importlib.import_module(canonical_module)
        except Exception as exc:  # noqa: BLE001 - integration interface failure is not a probe violation
            infrastructure_errors.append(f"{name}: canonical import failed for {canonical_module}: {type(exc).__name__}: {exc}")
            inputs.append(IntegrationInput(name, relative, "infrastructure_error", f"canonical import failed: {type(exc).__name__}: {exc}"))
            continue
        register = getattr(module, "register_w5_runners", None)
        if not callable(register):
            schema_errors.append(f"{name}: module does not expose callable register_w5_runners(registry, context)")
            inputs.append(IntegrationInput(name, relative, "interface_error", "missing callable register_w5_runners"))
            continue
        try:
            register(registry, context)
        except (RunnerRegistryError, TypeError, ValueError) as exc:
            schema_errors.append(f"{name}: registration failed: {type(exc).__name__}: {exc}")
            inputs.append(IntegrationInput(name, relative, "interface_error", f"registration failed: {type(exc).__name__}: {exc}"))
            continue
        except Exception as exc:  # noqa: BLE001
            infrastructure_errors.append(f"{name}: registration infrastructure error: {type(exc).__name__}: {exc}")
            inputs.append(IntegrationInput(name, relative, "infrastructure_error", f"registration failed: {type(exc).__name__}: {exc}"))
            continue
        after = set(registry.registered_cell_ids())
        registered = tuple(cell for cell in CELL_ORDER if cell in after - before) if 'CELL_ORDER' in globals() else tuple(sorted(after - before))
        expected_lane = {"lane_a": "A", "lane_b": "B", "lane_c_observation_probes": "C"}[name]
        wrong_lane = tuple(cell_id for cell_id in registered if CELLS_BY_ID[cell_id].lane != expected_lane)
        if wrong_lane:
            for cell_id in wrong_lane:
                registry.unregister(cell_id)
            registered = tuple(cell_id for cell_id in registered if cell_id not in wrong_lane)
            schema_errors.append(f"{name}: attempted cross-lane runner registration for {list(wrong_lane)}")
            inputs.append(IntegrationInput(name, relative, "interface_error", "cross-lane runner registration rejected", registered))
            continue
        inputs.append(IntegrationInput(name, relative, "registered", f"canonical module {canonical_module} registration completed", registered))
    return inputs, schema_errors, infrastructure_errors


@dataclass
class RunnerExecution:
    raw_by_cell: dict[str, Mapping[str, Any] | None] = field(default_factory=dict)
    facts: dict[str, Any] = field(default_factory=dict)
    compensation_checks: list[dict[str, Any]] = field(default_factory=list)
    schema_errors: list[str] = field(default_factory=list)
    infrastructure_errors: list[str] = field(default_factory=list)
    skipped: bool = False
    skip_reason: str = ""


def execute_registered_runners(registry: CellRunnerRegistry, context: Mapping[str, Any], *, skip: bool = False, skip_reason: str = "") -> RunnerExecution:
    execution = RunnerExecution(skipped=skip, skip_reason=skip_reason)
    if skip:
        return execution
    for spec in GATE_CELLS:
        registration = registry.get(spec.cell_id)
        if registration is None:
            continue
        try:
            raw = registration.runner(context)
        except Exception as exc:  # noqa: BLE001 - unexpected runner exceptions are infrastructure, never fail/pass evidence
            execution.raw_by_cell[spec.cell_id] = {
                "observation_kind": "probe_unbuildable",
                "infrastructure_error": f"runner raised {type(exc).__name__}: {exc}",
                "evidence": {},
                "evidence_ref": {},
                "iterations": 0,
                "variants": [],
                "reason": "runner infrastructure exception",
            }
            continue
        execution.raw_by_cell[spec.cell_id] = raw if isinstance(raw, Mapping) else raw  # type: ignore[assignment]
        if not isinstance(raw, Mapping):
            execution.schema_errors.append(f"{spec.cell_id}: runner returned non-object observation")
            continue
        if "facts" in raw:
            execution.schema_errors.append(
                f"{spec.cell_id}: runner-supplied hard-assertion facts are not trusted; use a future gate-owned fact collector"
            )
        checks = raw.get("compensation_checks", [])
        if checks:
            if not isinstance(checks, list):
                execution.schema_errors.append(f"{spec.cell_id}: compensation_checks must be a list")
            else:
                for row in checks:
                    if isinstance(row, dict):
                        execution.compensation_checks.append(row)
                    else:
                        execution.schema_errors.append(f"{spec.cell_id}: compensation check row is not an object")
    return execution


def _nested(value: Mapping[str, Any], dotted: str) -> Any:
    current: Any = value
    for part in dotted.split("."):
        if not isinstance(current, Mapping):
            return None
        current = current.get(part)
    return current


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, (list, tuple, set, frozenset)):
        return [str(item) for item in value if str(item)]
    return [str(value)]


def _uncovered_items(spec: Any, comparison: CellComparison, raw: Mapping[str, Any] | None) -> list[str]:
    items = list(spec.known_uncovered)
    runner_items = _as_list(raw.get("uncovered_items")) if raw is not None and isinstance(raw, Mapping) else []
    if runner_items:
        items.extend(item for item in runner_items if item not in items)
    if comparison.status == "pass":
        return items
    if comparison.reason not in items:
        items.append(comparison.reason)
    if comparison.missing_evidence_keys:
        items.append("missing evidence keys: " + ",".join(comparison.missing_evidence_keys))
    if comparison.missing_variants:
        items.append("missing variants: " + ",".join(comparison.missing_variants))
    return items


def build_cell_entries(
    comparisons: Mapping[str, CellComparison],
    raw_by_cell: Mapping[str, Mapping[str, Any] | None],
    facts: Mapping[str, Any],
) -> list[dict[str, Any]]:
    postgres_version = str(_nested(facts, "environment.postgres_scratch_version") or "PostgreSQL scratch version unavailable：C0 skeleton did not start or verify a scratch database")
    scratch_roles = str(_nested(facts, "environment.scratch_roles") or "named scratch roles unavailable：no stable Lane A SQL/runtime runner interface registered")
    entries: list[dict[str, Any]] = []
    for spec in GATE_CELLS:
        comparison = comparisons[spec.cell_id]
        boundary_text = render_boundary_text(
            spec,
            status=comparison.status,
            execution_state=comparison.execution_state,
            postgres_scratch_version=postgres_version,
            scratch_roles=scratch_roles,
            uncovered_items=_uncovered_items(spec, comparison, raw_by_cell.get(spec.cell_id)),
        )
        entries.append(
            {
                "id": spec.cell_id,
                "status": comparison.status,
                "lane": spec.lane,
                "supporting_lanes": list(spec.supporting_lanes),
                "obligation_class": spec.obligation_class,
                "provenance": spec.provenance,
                "overlap_semantics": spec.overlap_semantics,
                "input_schedule": spec.input_schedule,
                "expected_outcome": spec.expected_outcome,
                "required_evidence_keys": list(spec.required_evidence_keys),
                "required_variants": list(spec.required_variants),
                "minimum_iterations": spec.minimum_iterations,
                "iterations_observed": comparison.iterations_observed,
                "missing_evidence_keys": list(comparison.missing_evidence_keys),
                "missing_variants": list(comparison.missing_variants),
                "boundary_text": boundary_text,
                "evidence_ref": dict(comparison.evidence_ref),
                "reason": comparison.reason,
                "runner_origin": comparison.runner_origin,
                "observation_kind": comparison.observation_kind,
            }
        )
    return entries


def build_cell_evidence_document(
    *,
    run_id: str,
    spec: Any,
    comparison: CellComparison,
    raw: Mapping[str, Any] | None,
    facts: Mapping[str, Any],
) -> dict[str, Any]:
    postgres_version = str(_nested(facts, "environment.postgres_scratch_version") or "PostgreSQL scratch version unavailable：C0 skeleton did not start or verify a scratch database")
    scratch_roles = str(_nested(facts, "environment.scratch_roles") or "named scratch roles unavailable：no stable Lane A SQL/runtime runner interface registered")
    return {
        "schema_version": CELL_EVIDENCE_SCHEMA,
        "run_id": run_id,
        "cell_id": spec.cell_id,
        "status": comparison.status,
        "lane": spec.lane,
        "obligation_class": spec.obligation_class,
        "provenance": spec.provenance,
        "overlap_semantics": spec.overlap_semantics,
        "observation_kind": comparison.observation_kind,
        "reason": comparison.reason,
        "runner_origin": comparison.runner_origin,
        "iterations_observed": comparison.iterations_observed,
        "variants": list(raw.get("variants", [])) if isinstance(raw, Mapping) and isinstance(raw.get("variants", []), (list, tuple)) else [],
        "missing_evidence_keys": list(comparison.missing_evidence_keys),
        "missing_variants": list(comparison.missing_variants),
        "evidence": dict(comparison.evidence),
        "runner_evidence_ref": dict(comparison.evidence_ref),
        "boundary_text": render_boundary_text(
            spec,
            status=comparison.status,
            execution_state=comparison.execution_state,
            postgres_scratch_version=postgres_version,
            scratch_roles=scratch_roles,
            uncovered_items=_uncovered_items(spec, comparison, raw),
        ),
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
    }


def _counts_for_entries(entries: list[Mapping[str, Any]]) -> dict[str, int]:
    counts = empty_cell_counts()
    for row in entries:
        counts[str(row["status"])] += 1
    return counts


def build_summary_document(
    *,
    run_id: str,
    preflight: PreflightValidation,
    registry: CellRunnerRegistry,
    integration_inputs: list[IntegrationInput],
    execution: RunnerExecution,
    comparisons: Mapping[str, CellComparison],
    evidence_writer_ready: bool,
    evidence_write_errors: list[str],
) -> dict[str, Any]:
    facts = dict(execution.facts)
    cell_statuses = {cell_id: comparison.status for cell_id, comparison in comparisons.items()}
    unexpected_missing = [
        {"cell_id": cell_id, "reason": comparisons[cell_id].reason}
        for cell_id in REQUIRED_CELL_IDS
        if comparisons[cell_id].status == "missing"
    ]
    reference_missing = [
        {"cell_id": cell_id, "reason": comparisons[cell_id].reason}
        for cell_id in REFERENCE_CELL_IDS
        if comparisons[cell_id].status == "missing"
    ]
    facts["input_provenance"] = {"all_pins_exact": preflight.ok}
    facts["summary"] = {"unexpected_missing": unexpected_missing}
    facts["evidence_writer"] = {"all_writes_outside_transaction": evidence_writer_ready and not evidence_write_errors}

    hard_results = evaluate_hard_assertions(cell_statuses=cell_statuses, facts=facts)
    entries = build_cell_entries(comparisons, execution.raw_by_cell, facts)
    counts = _counts_for_entries(entries)

    errors = empty_error_channels()
    errors["unexpected"].extend(preflight.errors)
    errors["schema"].extend(validate_inventory())
    errors["schema"].extend(validate_assertion_registry())
    errors["schema"].extend(validate_miss_registry())
    errors["schema"].extend(execution.schema_errors)
    for comparison in comparisons.values():
        errors["schema"].extend(comparison.schema_errors)
        errors["infrastructure"].extend(comparison.infrastructure_errors)
    errors["infrastructure"].extend(execution.infrastructure_errors)
    errors["evidence"].extend(evidence_write_errors)

    hard_assertions = {name: result.as_dict() for name, result in hard_results.items()}
    hard_failures = [name for name, row in hard_results.items() if row.state == "fail"]
    hard_missing = [name for name, row in hard_results.items() if row.state == "missing"]
    failed_cells = [row["id"] for row in entries if row["status"] == "fail"]
    result_reasons: list[str] = []
    if failed_cells:
        result_reasons.append(f"{len(failed_cells)} explicit fail cell(s)")
    if unexpected_missing:
        result_reasons.append(f"{len(unexpected_missing)} required missing cell(s)")
    if hard_failures:
        result_reasons.append("hard assertion fail: " + ",".join(hard_failures[:8]))
    if hard_missing:
        result_reasons.append("hard assertion missing: " + ",".join(hard_missing[:8]))
    for channel in ("unexpected", "schema", "infrastructure", "evidence"):
        if errors[channel]:
            result_reasons.append(f"errors.{channel} nonempty: {len(errors[channel])}")

    green = (
        not result_reasons
        and all(comparisons[cell_id].status == "pass" for cell_id in REQUIRED_CELL_IDS)
        and all(comparisons[cell_id].status in {"pass", "not_applicable", "missing"} for cell_id in REFERENCE_CELL_IDS)
        and not failed_cells
        and not unexpected_missing
        and not hard_failures
        and not hard_missing
        and all(not errors[channel] for channel in errors)
    )

    summary: dict[str, Any] = {
        "schema_version": SUMMARY_SCHEMA,
        "run_id": run_id,
        "result": "pass" if green else "fail",
        "result_reasons": result_reasons,
        "boundary": AUTHORIZATION_BOUNDARY,
        "w4_pins": dict(preflight.w4_pins),
        "summary": counts,
        "errors": errors,
        "cells": entries,
        "miss_dispositions": miss_rows_as_dicts(),
        "compensation_checks": list(execution.compensation_checks),
        "hard_assertions": hard_assertions,
        "runner_registry": registry.as_facts(),
        "runner_observation_contract": validate_runner_observation_contract(),
        "integration_inputs": [row.as_dict() for row in integration_inputs],
        "integration_execution": {"skipped": execution.skipped, "skip_reason": execution.skip_reason},
        "preflight_validation": preflight.as_facts(),
        "unexpected_missing": unexpected_missing,
        "reference_missing": reference_missing,
        "environment": {
            "python_implementation": "cpython",
            "network_accessed": False,
            "real_provider_accessed": False,
            "database_accessed_by_gate_skeleton": False,
        },
        "handoff": {
            "written": False,
            "reason": "pending closeout; authoritative handoff is written only after this semantically green summary is preserved",
            "schema_version": "w5-to-w7-v1",
        },
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
        "generated_at": utc_now(),
    }
    schema_validation_errors = validate_summary_document(summary)
    for error in schema_validation_errors:
        if error not in errors["schema"]:
            errors["schema"].append(error)
    if schema_validation_errors and summary["result"] == "pass":
        summary["result"] = "fail"
        summary["result_reasons"].append("summary schema validation failed")
    return summary


@dataclass
class GateRunResult:
    run_id: str
    run_dir: Path
    summary: dict[str, Any]
    summary_path: Path | None
    index_path: Path | None
    summary_written: bool
    index_written: bool
    evidence_write_errors: list[str]
    result_pass: bool


def new_run_id() -> str:
    return time.strftime("w5-%Y%m%dT%H%M%SZ", time.gmtime()) + f"-{os.getpid()}x{time.time_ns() % 1_000_000:06d}"


def run_gate_skeleton(*, w5_dir: Path, repo_root: Path) -> GateRunResult:
    """Execute authoritative-shaped gate integration and write honest evidence.

    Missing or contradictory evidence remains red; only a semantically green
    summary may construct the immutable W5→W7 handoff.  The index is always
    attempted last and records handoff status truthfully.
    """
    run_id = new_run_id()
    preflight = validate_frozen_preflight(repo_root)
    run_dir = prepare_run_dir(w5_dir / "evidence", run_id, label="evidence")
    connections: list[Any] = []

    def register_connection(conn: Any) -> None:
        if conn not in connections:
            connections.append(conn)

    registry = CellRunnerRegistry()
    context: dict[str, Any] = {
        "run_id": run_id,
        "repo_root": repo_root,
        "w5_dir": w5_dir,
        "boundary": AUTHORIZATION_BOUNDARY,
        "w4_pins": dict(preflight.w4_pins),
        "preflight": preflight.preflight,
        "input_manifest": preflight.input_manifest,
        "register_connection": register_connection,
        "c0_skeleton": False,
        "authoritative_gate_integration": True,
    }
    skip_execution = not preflight.ok
    if preflight.ok:
        integration_inputs, integration_schema_errors, integration_infrastructure_errors = discover_integration_inputs(w5_dir, registry, context)
    else:
        integration_inputs = [
            IntegrationInput(
                name=name,
                path=path,
                status="not_evaluated",
                detail="not evaluated because frozen input/preflight pin validation failed before integration import",
            )
            for name, path in (
                ("lane_a_sql_loader", "v26/w5/sql/000_load.sql"),
                ("lane_b_fixture_root", "v26/w5/fixtures"),
                ("lane_a", "v26/w5/lane_a/gate_runners.py"),
                ("lane_b", "v26/w5/lane_b/gate_runners.py"),
                ("lane_c_observation_probes", "v26/w5/lane_c/observation_probes.py"),
            )
        ]
        integration_schema_errors = []
        integration_infrastructure_errors = []
    skip_reason = "frozen input/preflight pin validation failed; stop condition before runner execution" if skip_execution else ""
    execution = execute_registered_runners(registry, context, skip=skip_execution, skip_reason=skip_reason)
    execution.schema_errors.extend(integration_schema_errors)
    execution.infrastructure_errors.extend(integration_infrastructure_errors)

    raw_by_cell: dict[str, Mapping[str, Any] | None] = {spec.cell_id: execution.raw_by_cell.get(spec.cell_id) for spec in GATE_CELLS}
    comparisons = compare_many(raw_by_cell, GATE_CELLS, origins=registry.origins())

    # Gate-owned derivations: runners remain observation-only.  Facts are not
    # emitted for incomplete coverage; audit limitations also become explicit
    # infrastructure errors rather than vacuous write-surface closure.
    write_surface_audit = audit_write_surfaces(connections, w5_dir=w5_dir)
    if write_surface_audit.get("limitations"):
        execution.infrastructure_errors.extend("write-surface audit limitation: " + str(row) for row in write_surface_audit.get("limitations", []))
    environment_facts = {
        "postgres_scratch_version": "PostgreSQL scratch version measured by cell evidence where present; no additional gate probe executed",
        "scratch_roles": "w5_owner,w5_fixture,w5_ordinary,w5_auditor,postgres static scratch roles",
    }
    fact_support = derive_gate_facts(raw_by_cell=raw_by_cell, write_surface_audit=write_surface_audit, environment=environment_facts)
    execution.facts = dict(fact_support.get("facts", {}))

    writer = EvidenceWriter(run_dir, connections=connections, cell_validator=validate_cell_evidence_document)
    evidence_write_errors: list[str] = []
    evidence_writer_ready = True
    try:
        writer.assert_outside_transactions()
    except EvidenceWriteError as exc:
        evidence_writer_ready = False
        evidence_write_errors.append(f"pre-write transaction-idle check: {type(exc).__name__}: {exc}")

    files: dict[str, str] = {}
    working_comparisons = dict(comparisons)
    for spec in GATE_CELLS:
        comparison = working_comparisons[spec.cell_id]
        if comparison.observation_kind not in {"observed_pass", "observed_violation", "not_applicable"}:
            continue
        try:
            artifact = build_cell_evidence_document(
                run_id=run_id,
                spec=spec,
                comparison=comparison,
                raw=raw_by_cell.get(spec.cell_id),
                facts=execution.facts,
            )
            artifact_path = writer.write_cell_evidence(spec.cell_id, "primary", artifact)
            artifact_relative = artifact_path.relative_to(run_dir).as_posix()
            artifact_hash = sha256_file(artifact_path)
            files[artifact_relative] = artifact_hash
            stored_ref = dict(comparison.evidence_ref)
            stored_ref["stored_cell_evidence"] = {"path": artifact_relative, "sha256": artifact_hash}
            working_comparisons[spec.cell_id] = replace(comparison, evidence_ref=stored_ref)
        except (EvidenceWriteError, OSError, TypeError, ValueError) as exc:
            evidence_write_errors.append(f"cell {spec.cell_id} evidence: {type(exc).__name__}: {exc}")
            if comparison.status == "pass":
                working_comparisons[spec.cell_id] = replace(
                    comparison,
                    status="missing",
                    reason="observed pass cannot be authoritative because its cell evidence artifact was not preserved",
                    execution_state="待实测",
                )
    comparisons = working_comparisons

    # Support artifacts are gate-owned run evidence.  They are written after
    # all per-cell artifacts and before summary; they are indexed, but the
    # green handoff deliberately carries summary/cell hashes only.
    try:
        audit_path = writer.write_json_exclusive(Path("artifacts") / "write-surface-audit.json", write_surface_audit)
        audit_rel = audit_path.relative_to(run_dir).as_posix()
        files[audit_rel] = sha256_file(audit_path)
    except (EvidenceWriteError, OSError, TypeError, ValueError) as exc:
        evidence_write_errors.append(f"write-surface audit artifact: {type(exc).__name__}: {exc}")
    try:
        artifact_facts = dict(fact_support.get("facts", {}))
        artifact_facts["input_provenance"] = {"all_pins_exact": preflight.ok}
        artifact_facts["evidence_writer"] = {"all_writes_outside_transaction": evidence_writer_ready and not evidence_write_errors}
        artifact_facts["summary"] = {"unexpected_missing": [{"cell_id": cell_id, "reason": comparisons[cell_id].reason} for cell_id in REQUIRED_CELL_IDS if comparisons[cell_id].status == "missing"]}
        fact_document = {
            "schema_version": "w5-fact-derivation-v1",
            "run_id": run_id,
            "derivation_version": fact_support.get("derivation_version"),
            "facts": artifact_facts,
            "derivations": fact_support.get("derivations", {}),
            "source_cell_refs": fact_support.get("source_cell_refs", {}),
        }
        fact_path = writer.write_json_exclusive(Path("artifacts") / "fact-derivation.json", fact_document)
        fact_rel = fact_path.relative_to(run_dir).as_posix()
        files[fact_rel] = sha256_file(fact_path)
    except (EvidenceWriteError, OSError, TypeError, ValueError) as exc:
        evidence_write_errors.append(f"fact derivation artifact: {type(exc).__name__}: {exc}")

    summary = build_summary_document(
        run_id=run_id,
        preflight=preflight,
        registry=registry,
        integration_inputs=integration_inputs,
        execution=execution,
        comparisons=comparisons,
        evidence_writer_ready=evidence_writer_ready,
        evidence_write_errors=list(evidence_write_errors),
    )

    summary_path: Path | None = None
    summary_written = False
    try:
        summary_path = writer.write_summary(summary)
        summary_written = True
        files["summary.json"] = sha256_file(summary_path)
    except (EvidenceWriteError, OSError, TypeError, ValueError) as exc:
        evidence_write_errors.append(f"summary: {type(exc).__name__}: {exc}")

    handoff_written = False
    handoff_path: Path | None = None
    handoff_sha256: str | None = None
    handoff_reason = "summary is not semantically green; authoritative handoff is forbidden on red evidence"
    if summary.get("result") == "pass" and summary_written and not evidence_write_errors:
        try:
            handoff_document = build_w5_handoff_document(
                run_id=run_id,
                summary=summary,
                write_surface_audit=write_surface_audit,
                evidence_hashes=handoff_evidence_hashes(files),
            )
            handoff_path = write_run_scoped_handoff(
                w5_dir / "handoff",
                run_id,
                handoff_document,
                connections=connections,
                summary_document=summary,
            )
            handoff_sha256 = sha256_file(handoff_path)
            handoff_written = True
            handoff_reason = "green closeout handoff written immutably"
        except (EvidenceWriteError, OSError, TypeError, ValueError) as exc:
            evidence_write_errors.append(f"handoff: {type(exc).__name__}: {exc}")
            handoff_reason = f"handoff construction/write failed; no retry in same run directory: {type(exc).__name__}: {exc}"
    elif summary.get("result") == "pass":
        handoff_reason = "summary write or earlier evidence error prevented authoritative handoff"
    summary["handoff"] = {
        "written": handoff_written,
        "path": str(handoff_path) if handoff_path else None,
        "sha256": handoff_sha256,
        "reason": handoff_reason,
        "schema_version": "w5-to-w7-v1",
    }

    index: dict[str, Any] = {
        "schema_version": INDEX_SCHEMA,
        "run_id": run_id,
        "generated_at": utc_now(),
        "result": summary.get("result") if handoff_written or summary.get("result") != "pass" else "fail",
        "files": dict(files),
        "summary_written": summary_written,
        "handoff_written": handoff_written,
        "handoff_path": str(handoff_path) if handoff_path else None,
        "handoff_sha256": handoff_sha256,
        "handoff_not_generated_reason": None if handoff_written else handoff_reason,
        "evidence_write_errors": list(evidence_write_errors),
        "index_written_last": True,
        "boundary": AUTHORIZATION_BOUNDARY,
    }
    index_errors = validate_index_document(index)
    if index_errors:
        evidence_write_errors.append("index schema invalid before write: " + "; ".join(index_errors))
    index_path: Path | None = None
    index_written = False
    if not index_errors:
        try:
            index_path = writer.write_index(index)
            index_written = True
        except (EvidenceWriteError, OSError, TypeError, ValueError) as exc:
            evidence_write_errors.append(f"index: {type(exc).__name__}: {exc}")

    result_pass = (
        summary.get("result") == "pass"
        and summary_written
        and handoff_written
        and index_written
        and not evidence_write_errors
    )
    return GateRunResult(
        run_id=run_id,
        run_dir=run_dir,
        summary=summary,
        summary_path=summary_path,
        index_path=index_path,
        summary_written=summary_written,
        index_written=index_written,
        evidence_write_errors=evidence_write_errors,
        result_pass=result_pass,
    )
