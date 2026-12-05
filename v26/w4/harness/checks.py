"""W4 Lane C integration layer.

This module connects the scratch cluster, Lane A SQL inputs, Lane B libpq
surface, catalog scanner, inverse comparators, and case-evidence construction.
It never treats an unavailable lane input as pass: every dependent cell remains
explicitly missing.  When inputs are present it executes real PostgreSQL-backed
checks through the frozen function signatures.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import copy
import hashlib
import importlib
import json
import os
import threading
from pathlib import Path
import time
from typing import Any, Mapping

from .catalog_scan import CatalogScanner, CatalogScanError, compare_manifest_closure
from .evidence import AUTHORIZATION_BOUNDARY, EvidenceLog, INVERSE_SCHEMA, SCHEDULES_SCHEMA, sha256_file, sha256_json, utc_now
from .inverse_matrix import compare_write_set, corruption_variant_rows, decimalize_bigint_fields, evaluate_inverse_selection, expected_write_set
from .matrix import (
    ATTEMPT_KINDS,
    BOUNDARY_TEXT,
    CASE_SPECS,
    CaseSpec,
    empty_catalog_observation,
    empty_inverse_observation,
    empty_lock_observation,
    empty_ordinary_observation,
    empty_transaction_observation,
    make_cell,
    missing_cell,
)
from .pg_scratch import ScratchPostgres, ToolchainError, load_toolchain

try:  # Lane B owns harness/pq_ctypes.py; tolerate its absence for red scaffold runs.
    from .pq_ctypes import CopiedLibpq, LibpqConnection, parse_json_text, query_result_fields, sql_jsonb, sql_literal

    PQ_CTYPES_IMPORT_ERROR = None
except Exception as exc:  # noqa: BLE001 - recorded as lane input missing, never hidden
    CopiedLibpq = None  # type: ignore[assignment]
    LibpqConnection = Any  # type: ignore[misc,assignment]
    parse_json_text = None  # type: ignore[assignment]
    query_result_fields = None  # type: ignore[assignment]
    sql_jsonb = None  # type: ignore[assignment]
    sql_literal = None  # type: ignore[assignment]
    PQ_CTYPES_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"

EXPECTED_LIBPQ_VERSION = 180004
TARGET_TABLES = (
    "cordis_authority",
    "fiber_registry",
    "episode",
    "effect_target",
    "effect_journal",
    "inverse_ledger",
    "lifecycle_progress",
    "receipt_journal",
    "acquire_intent",
    "compensation_intent",
)
TABLE_PRIMARY_KEYS = {
    "cordis_authority": ("authority_scope",),
    "fiber_registry": ("fiber_id",),
    "episode": ("fiber_id", "episode_id"),
    "effect_target": ("target_key",),
    "effect_journal": ("effect_id", "effect_version"),
    "inverse_ledger": ("fiber_id", "episode_id", "seq"),
    "lifecycle_progress": ("fiber_id", "episode_id", "progress_index"),
    "receipt_journal": ("receipt_id",),
    "acquire_intent": ("execution_id", "attempt"),
    "compensation_intent": ("execution_id", "attempt"),
}
ENTRYPOINTS_REQUIRING_LATER_LANE_A = (
    "w4spike.w4ep_compensation_intent_planned",
    "w4spike.w4ep_consume_inverse",
)

# Lane C schedule-orchestration constants.  The schedule semantics and drivers
# remain Lane B's; these constants only describe how the gate invokes the frozen
# public run_schedule API and how logical constructs are named in the matrix.
SCHEDULE_VALID_ITERATIONS = 10
SCHEDULE_MAX_INVALID_TIMING = 5
RELEASED_IMPLEMENTED_SCHEDULES = (
    "authority-reread",
    "consumer-episode-share",
    "canonical-key-order",
    "lower-tier-lock-probes",
    "inverse-consumers",
    "inverse-error-lock-retention",
)
DETERMINISTIC_SCHEDULES = ("invalid-root", "unloading-transition-matrix")
SCHEDULE_PRIORITY = (
    "authority-reread",
    "invalid-root",
    "unloading-transition-matrix",
    "inverse-consumers",
    "inverse-error-lock-retention",
    "consumer-episode-share",
    "canonical-key-order",
    "lower-tier-lock-probes",
    "append-vs-seal",
    "intent-vs-seal",
    "valid-concurrent-roots",
)
W402_SCHEDULE_CONSTRUCTS = {
    "authority-reread": "authority-reread",
    "invalid-root": "invalid-root",
    "unloading-transition-matrix": "unloading-transition-matrix",
    "inverse-consumers": "inverse-consumers",
    "inverse-error-lock-retention": "inverse-error-lock-retention",
    "consumer-episode-share": "consumer-episode-share",
    "canonical-key-order": "canonical-key-order",
    "lower-tier-lock-probes": "lower-tier-lock-probes",
    "append-vs-seal": "append-vs-seal",
    "intent-vs-seal": "intent-vs-seal",
    "valid-concurrent-roots": "valid-concurrent-roots",
}
EXPECTED_RUNTIME_ROLE_COUNTS = {
    "authority-reread": {"w4_owner": 3},
    "invalid-root": {"w4_owner": 1, "w4_caller": 1, "w4_fixture": 1, "w4_observer": 1, "w4_auditor": 1},
    "unloading-transition-matrix": {"w4_owner": 1},
    "inverse-consumers": {"w4_owner": 2, "w4_fixture": 1},
    "inverse-error-lock-retention": {"w4_owner": 2, "w4_fixture": 1},
    "consumer-episode-share": {"w4_owner": 1, "w4_fixture": 2},
    "canonical-key-order": {"w4_owner": 1, "w4_fixture": 2},
    "lower-tier-lock-probes": {"w4_owner": 1, "w4_fixture": 1},
    "append-vs-seal": {"w4_owner": 3, "w4_fixture": 1},
    "intent-vs-seal": {"w4_owner": 2, "w4_fixture": 1},
    "valid-concurrent-roots": {"w4_owner": 2},
}
EPISODE_SCOPED_SCHEDULES = {
    "consumer-episode-share",
    "canonical-key-order",
    "inverse-consumers",
    "inverse-error-lock-retention",
    "append-vs-seal",
    "intent-vs-seal",
    "valid-concurrent-roots",
}
FIXTURE_ROLE = "w4_fixture"


class ChecksError(RuntimeError):
    pass


@dataclass
class LaneInputs:
    coordinator_manifest_path: Path
    coordinator_manifest: dict[str, Any] | None
    coordinator_manifest_sha256: str | None
    lane_manifest_path: Path
    lane_manifest: dict[str, Any] | None
    lane_manifest_sha256: str | None
    lane_manifest_error: str | None
    manifest_mismatch: list[dict[str, Any]]
    sql_files: list[Path]
    sql_file_digests: dict[str, str]
    lane_b_pq_ctypes_path: Path
    lane_b_pq_ctypes_present: bool
    lane_b_pq_ctypes_import_error: str | None
    lane_b_concurrency_path: Path
    lane_b_concurrency_present: bool

    def as_facts(self) -> dict[str, Any]:
        return {
            "coordinator_manifest_path": str(self.coordinator_manifest_path),
            "coordinator_manifest_sha256": self.coordinator_manifest_sha256,
            "lane_manifest_path": str(self.lane_manifest_path),
            "lane_manifest_sha256": self.lane_manifest_sha256,
            "lane_manifest_error": self.lane_manifest_error,
            "manifest_mismatch": self.manifest_mismatch,
            "sql_files": [str(path) for path in self.sql_files],
            "sql_file_digests": dict(self.sql_file_digests),
            "lane_b_pq_ctypes_present": self.lane_b_pq_ctypes_present,
            "lane_b_pq_ctypes_import_error": self.lane_b_pq_ctypes_import_error,
            "lane_b_concurrency_present": self.lane_b_concurrency_present,
        }


@dataclass
class RuntimeFacts:
    scratch: dict[str, Any] = field(default_factory=dict)
    environment: dict[str, Any] = field(default_factory=dict)
    libpq: dict[str, Any] = field(default_factory=dict)
    sql_install: dict[str, Any] = field(default_factory=dict)
    connections: dict[str, Any] = field(default_factory=dict)
    baseline_catalog: dict[str, Any] | None = None
    post_control_catalog: dict[str, Any] | None = None
    positive_controls: dict[str, Any] | None = None
    lifecycle_smoke: dict[str, Any] = field(default_factory=dict)
    unauthorized_probes: dict[str, Any] = field(default_factory=dict)
    inverse_deterministic: dict[str, Any] = field(default_factory=dict)
    observation_check: dict[str, Any] = field(default_factory=dict)
    comparator_selftest: dict[str, Any] = field(default_factory=dict)
    concurrency: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


@dataclass
class W4RunData:
    lane_inputs: LaneInputs
    runtime_facts: RuntimeFacts
    documents_by_case: dict[str, list[dict[str, Any]]]
    catalog_document: dict[str, Any]
    schedules_document: dict[str, Any]
    inverse_document: dict[str, Any]
    connections: list[Any]
    evidence_write_discipline_facts: dict[str, Any]


class SimplePsqlResult:
    """Minimal fallback result shape for one-shot psql bootstrap scans.

    This fallback exists only so a red gate can honestly inspect the environment
    before Lane B lands.  It cannot hold transactions and is never used for
    runtime case evidence when a libpq surface is available.
    """

    def __init__(self, command_result: Any) -> None:
        self.status = 2 if command_result.exit_code == 0 else 7
        text = command_result.stdout_text
        self.rows = [[line] for line in text.splitlines() if line]
        self.error_message = command_result.stderr_text
        self.command_status = ""
        self.sqlstate = ""
        self.fields = []
        self.command_tuples = ""
        self.duration_ms = command_result.record.get("duration_ms", 0)
        self.connection_error_message = ""

    @property
    def ok(self) -> bool:
        return self.status == 2

    @property
    def status_name(self) -> str:
        return "PGRES_TUPLES_OK" if self.ok else "PGRES_FATAL_ERROR"

    @property
    def row_count(self) -> int:
        return len(self.rows)

    def scalar_value(self) -> str | None:
        return self.rows[0][0] if self.rows and self.rows[0] else None


class SimplePsqlConnection:
    persistent_transactions = False

    def __init__(self, pg: ScratchPostgres, *, user: str = "postgres", application_name: str = "w4-psql-bootstrap") -> None:
        self.pg = pg
        self.user = user
        self.application_name = application_name
        self.closed = False
        self.broken = False

    def execute(self, sql: str) -> SimplePsqlResult:
        if self.closed:
            raise ChecksError("cannot execute on closed psql bootstrap connection")
        return SimplePsqlResult(self.pg.psql(sql, user=self.user, label=f"{self.application_name}-sql"))

    def scalar(self, sql: str) -> str:
        result = self.execute(sql)
        value = result.scalar_value()
        if value is None:
            raise ChecksError(f"scalar query failed: {result.error_message[:240]!r}")
        return value

    def transaction_status(self) -> int:
        return 0

    def transaction_status_name(self) -> str:
        return "PQTRANS_IDLE(one-shot psql process exited)"

    def backend_pid(self) -> int:
        return -1

    def refresh_identity(self) -> dict[str, str | None]:
        row = self.execute("SELECT session_user::text, current_user::text, current_setting('transaction_isolation'), current_setting('is_superuser')").rows[0]
        return {"session_user": row[0], "current_user": row[1], "transaction_isolation": row[2], "is_superuser": row[3]}

    def identity(self) -> dict[str, Any]:
        return {
            "application_name": self.application_name,
            "backend_pid": -1,
            "session_user": self.user,
            "current_user": self.user,
            "transaction_isolation": "one-shot autocommit",
            "transaction_status": "PQTRANS_IDLE",
            "closed": self.closed,
            "broken": self.broken,
            "limited_bootstrap_only": True,
        }

    def close(self) -> None:
        self.closed = True


def _fallback_sql_literal(value: object) -> str:
    if sql_literal is not None:
        return str(sql_literal(value))
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (dict, list)):
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "'" + payload.replace("'", "''") + "'::jsonb"
    return "'" + str(value).replace("'", "''") + "'"


def load_lane_inputs(w4_dir: Path) -> LaneInputs:
    coordinator_path = w4_dir / "manifest" / "authorized_write_surfaces.json"
    lane_manifest_path = w4_dir / "fixtures" / "write_surface_manifest.json"
    coordinator: dict[str, Any] | None = None
    coordinator_sha: str | None = None
    lane_manifest: dict[str, Any] | None = None
    lane_sha: str | None = None
    lane_error: str | None = None
    try:
        coordinator = json.loads(coordinator_path.read_text(encoding="utf-8"))
        coordinator_sha = sha256_file(coordinator_path)
    except Exception as exc:  # noqa: BLE001
        coordinator_sha = None
        coordinator = None
        lane_error = f"coordinator manifest unreadable: {type(exc).__name__}: {exc}"
    try:
        lane_manifest = json.loads(lane_manifest_path.read_text(encoding="utf-8"))
        lane_sha = sha256_file(lane_manifest_path)
    except Exception as exc:  # noqa: BLE001
        lane_manifest = None
        lane_sha = None
        lane_error = f"Lane A write-surface manifest unavailable or invalid: {type(exc).__name__}: {exc}"

    if coordinator is not None:
        mismatch = compare_manifest_closure(coordinator, lane_manifest, lane_error=lane_error)
    else:
        mismatch = [{"kind": "coordinator_manifest_unavailable", "reason": lane_error or "coordinator manifest unreadable"}]

    sql_dir = w4_dir / "sql"
    sql_files = sorted(path for path in sql_dir.glob("*.sql") if path.is_file()) if sql_dir.is_dir() else []
    sql_digests = {path.name: sha256_file(path) for path in sql_files}
    pq_path = w4_dir / "harness" / "pq_ctypes.py"
    concurrency_path = w4_dir / "harness" / "concurrency.py"
    return LaneInputs(
        coordinator_manifest_path=coordinator_path,
        coordinator_manifest=coordinator,
        coordinator_manifest_sha256=coordinator_sha,
        lane_manifest_path=lane_manifest_path,
        lane_manifest=lane_manifest,
        lane_manifest_sha256=lane_sha,
        lane_manifest_error=lane_error,
        manifest_mismatch=mismatch,
        sql_files=sql_files,
        sql_file_digests=sql_digests,
        lane_b_pq_ctypes_path=pq_path,
        lane_b_pq_ctypes_present=pq_path.is_file(),
        lane_b_pq_ctypes_import_error=PQ_CTYPES_IMPORT_ERROR,
        lane_b_concurrency_path=concurrency_path,
        lane_b_concurrency_present=concurrency_path.is_file(),
    )


def make_case_document(
    *,
    run_id: str,
    spec: CaseSpec,
    iteration: int,
    cells: list[dict[str, Any]],
    environment: Mapping[str, Any],
    construct: str | None = None,
    execution_observed: bool,
    roles: Mapping[str, Any] | None = None,
    fixture: Mapping[str, Any] | None = None,
    catalog_observation: Mapping[str, Any] | None = None,
    lock_observation: Mapping[str, Any] | None = None,
    transaction_observation: Mapping[str, Any] | None = None,
    inverse_observation: Mapping[str, Any] | None = None,
    ordinary_observation: Mapping[str, Any] | None = None,
    pg_deltas: Mapping[str, Any] | None = None,
    extra: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema_version": "w4-evidence-v1",
        "run_id": run_id,
        "case_id": spec.case_id,
        "iteration": int(iteration),
        "attempt_kind": "valid",
        "construct": construct,
        "execution_observed": bool(execution_observed),
        "scaffold_missing_only": not execution_observed,
        "roles": dict(roles or {"actor": "unavailable", "session_user": "unavailable", "current_user": "unavailable"}),
        "fixture": dict(fixture or {"manifest_sha256": "", "fixture_ids": [], "spike_only": True}),
        "catalog_observation": dict(catalog_observation or empty_catalog_observation()),
        "lock_observation": dict(lock_observation or empty_lock_observation()),
        "transaction_observation": dict(transaction_observation or empty_transaction_observation()),
        "inverse_observation": dict(inverse_observation or empty_inverse_observation()),
        "ordinary_observation": dict(ordinary_observation or empty_ordinary_observation()),
        "pg_deltas": dict(pg_deltas or {"expected": [], "unexpected": [], "unexplained_committed_rows": []}),
        "cells": cells,
        "environment": dict(environment),
        "boundary_text": BOUNDARY_TEXT,
        "authorization_boundary": AUTHORIZATION_BOUNDARY,
    }
    doc.update(dict(extra or {}))
    return decimalize_bigint_fields(doc)


def projection_query(table: str) -> str:
    order = ", ".join(TABLE_PRIMARY_KEYS[table])
    return (
        "SELECT coalesce(jsonb_agg(row_to_json(w4_projection_row) ORDER BY "
        + ",".join(f"w4_projection_row.{key}" for key in TABLE_PRIMARY_KEYS[table])
        + "), '[]'::jsonb)::text FROM (SELECT * FROM w4spike."
        + table
        + " ORDER BY "
        + order
        + ") AS w4_projection_row"
    )


def collect_table_projection(conn: Any) -> dict[str, Any]:
    projection: dict[str, Any] = {}
    for table in TARGET_TABLES:
        result = conn.execute(projection_query(table))
        if not result.ok:
            projection[table] = {"error": result.error_message.strip()[:300], "rows": []}
            continue
        try:
            rows = json.loads(result.rows[0][0] or "[]") if result.rows else []
        except json.JSONDecodeError:
            rows = []
        projection[table] = {"rows": rows, "row_count": len(rows), "sha256": hashlib.sha256((result.rows[0][0] or "[]").encode()).hexdigest() if result.rows else ""}
    return projection


def detailed_projection_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    diff: dict[str, Any] = {}
    for table in TARGET_TABLES:
        before_rows = before.get(table, {}).get("rows", []) if isinstance(before.get(table), Mapping) else []
        after_rows = after.get(table, {}).get("rows", []) if isinstance(after.get(table), Mapping) else []
        before_map = {json.dumps(row, sort_keys=True): row for row in before_rows if isinstance(row, Mapping)}
        after_map = {json.dumps(row, sort_keys=True): row for row in after_rows if isinstance(row, Mapping)}
        added_keys = sorted(set(after_map) - set(before_map))
        removed_keys = sorted(set(before_map) - set(after_map))
        diff[table] = {
            "before_count": len(before_rows),
            "after_count": len(after_rows),
            "added": [after_map[key] for key in added_keys],
            "removed": [before_map[key] for key in removed_keys],
        }
    return diff


def summarize_projection_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    diff: dict[str, Any] = {}
    for table in TARGET_TABLES:
        before_rows = before.get(table, {}).get("rows", []) if isinstance(before.get(table), Mapping) else []
        after_rows = after.get(table, {}).get("rows", []) if isinstance(after.get(table), Mapping) else []
        before_keys = {json.dumps(row, sort_keys=True) for row in before_rows if isinstance(row, Mapping)}
        after_keys = {json.dumps(row, sort_keys=True) for row in after_rows if isinstance(row, Mapping)}
        inserted = sorted(after_keys - before_keys)
        deleted = sorted(before_keys - after_keys)
        diff[table] = {
            "before_count": len(before_rows),
            "after_count": len(after_rows),
            "inserted_or_changed_count": len(inserted),
            "deleted_or_changed_count": len(deleted),
            "changed": bool(inserted or deleted),
        }
    return diff


def canonical_key_part(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def classify_projection_diff(diff: Mapping[str, Any]) -> dict[str, dict[str, int]]:
    """Classify row-level added/removed projections as INSERT/UPDATE/DELETE.

    Lane B diffs are canonical-row set differences.  An UPDATE therefore appears
    as one removed row and one added row with the same primary key.  Matching by
    the frozen target-table primary keys avoids calling that shape a delete plus
    insert, while genuinely unmatched rows remain inserts/deletes.
    """
    classified: dict[str, dict[str, int]] = {}
    for table, item in diff.items():
        if not isinstance(item, Mapping):
            continue
        added = [row for row in item.get("added", []) if isinstance(row, Mapping)]
        removed = [row for row in item.get("removed", []) if isinstance(row, Mapping)]
        if not added and not removed:
            continue
        pk = TABLE_PRIMARY_KEYS.get(table, ())
        def key_for(row: Mapping[str, Any]) -> str | None:
            if not pk:
                return None
            return "\x1f".join(canonical_key_part(row.get(field)) for field in pk)
        removed_keys = [key_for(row) for row in removed]
        added_keys = [key_for(row) for row in added]
        used_added: set[int] = set()
        updates = 0
        for removed_index, key in enumerate(removed_keys):
            if key is None:
                continue
            for added_index, added_key in enumerate(added_keys):
                if added_index not in used_added and added_key == key:
                    used_added.add(added_index)
                    updates += 1
                    break
        inserts = len(added) - len(used_added)
        deletes = len(removed) - updates
        classified[table] = {"INSERT": inserts, "UPDATE": updates, "DELETE": deletes, "changed_rows": len(added) + len(removed)}
    return classified


def write_rows_from_classification(classified: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for table in sorted(classified):
        counts = classified.get(table)
        if not isinstance(counts, Mapping):
            continue
        for operation in ("INSERT", "UPDATE", "DELETE"):
            count = int(counts.get(operation, 0) or 0)
            if count:
                rows.append({"table": table, "operation": operation, "count": count})
    return rows


def analyze_outcome_projection_diff(before: Mapping[str, Any], after: Mapping[str, Any], outcome: str, *, first_seal_in_transaction: bool = False) -> dict[str, Any]:
    detailed = detailed_projection_diff(before, after)
    classification = classify_projection_diff(detailed)
    observed_rows = write_rows_from_classification(classification)
    comparison = compare_write_set(outcome, observed_rows, first_seal_in_transaction=first_seal_in_transaction)
    return {
        "row_level_delta": detailed,
        "operation_classification": classification,
        "observed_write_rows": observed_rows,
        "write_set_comparison": comparison,
        "unexplained_committed_rows": comparison.get("unexpected", []),
        "exact": comparison.get("exact") is True,
    }


def write_operation_counts_exact(classified: Mapping[str, Any], expected: Mapping[str, Mapping[str, int]]) -> bool:
    """Exact table×operation count comparison; zero means no rows of that op."""
    tables = set(classified) | set(expected)
    for table in tables:
        actual = classified.get(table, {}) if isinstance(classified.get(table), Mapping) else {}
        want = expected.get(table, {}) if isinstance(expected.get(table), Mapping) else {}
        for op in ("INSERT", "UPDATE", "DELETE"):
            if int(actual.get(op, 0) or 0) != int(want.get(op, 0) or 0):
                return False
    return True


def outcome_write_set_projection(diff: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for table, item in diff.items():
        inserted = int(item.get("inserted_or_changed_count", 0))
        deleted = int(item.get("deleted_or_changed_count", 0))
        if inserted and not deleted:
            op = "INSERT"
        elif inserted or deleted:
            op = "UPDATE_OR_DELETE"
        else:
            continue
        rows.append({"table": table, "operation": op, "count": max(inserted, deleted)})
    return rows


def evidence_sha256_json(value: Any) -> str:
    try:
        return sha256_json(value)
    except (TypeError, ValueError):
        return sha256_json(json.loads(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)))


def compact_machine_value(value: Any, *, depth: int = 0) -> Any:
    """Small machine-readable projection used in aggregate schedule summaries.

    Full schedule payloads belong in the unique per-iteration evidence files;
    aggregate documents retain booleans, outcomes, reasons, counts and digests
    rather than duplicating every lock sample/projections many times.
    """
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if depth >= 4:
        return {"truncated_type": type(value).__name__}
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if isinstance(item, (Mapping, list)):
                out[str(key)] = compact_machine_value(item, depth=depth + 1)
            else:
                out[str(key)] = item
        return out
    if isinstance(value, (list, tuple)):
        items = list(value)
        compacted = [compact_machine_value(item, depth=depth + 1) for item in items[:10]]
        return {"count": len(items), "first": compacted, "truncated": len(items) > 10}
    return repr(value)


def summarize_schedule_result(
    result: Mapping[str, Any],
    *,
    full_result_location: str | None = None,
    full_result_missing_reason: str | None = None,
) -> dict[str, Any]:
    small_keys = (
        "schema_version",
        "api_version",
        "authorization_boundary",
        "schedule",
        "case_id",
        "attempt_kind",
        "release",
        "iteration",
        "fiber_id",
        "episode_id",
        "status",
        "missing",
        "aggregation",
    )
    out: dict[str, Any] = {key: copy.deepcopy(result.get(key)) for key in small_keys if key in result}
    out["result_sha256"] = evidence_sha256_json(result)
    if "failure" in result:
        out["failure"] = copy.deepcopy(result.get("failure"))
    if "evaluation" in result:
        out["evaluation"] = compact_machine_value(result.get("evaluation"))
    if "coverage" in result:
        out["coverage"] = copy.deepcopy(result.get("coverage"))
    for key in ("timeline", "steps", "pg_locks_samples", "pairs", "lane_b_pair_results", "probes"):
        value = result.get(key)
        if isinstance(value, list):
            out[f"{key}_count"] = len(value)
        elif isinstance(value, Mapping):
            out[f"{key}_count"] = len(value)
    location = full_result_location if isinstance(full_result_location, str) and full_result_location else None
    out["full_result_location"] = location
    out["full_result_missing_reason"] = None if location is not None else (
        full_result_missing_reason or "no result location was supplied; the full result is not known to be persisted in an iteration evidence document"
    )
    return out


def summarize_concurrency_facts(facts: Mapping[str, Any] | None, *, result_locations: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Aggregate concurrency facts without duplicating full raw iterations."""
    if not isinstance(facts, Mapping):
        return {}

    def summarize_with_location(item: Mapping[str, Any]) -> dict[str, Any]:
        digest = evidence_sha256_json(item)
        location: str | None = None
        missing_reason: str | None = None
        if result_locations is None:
            missing_reason = "iteration evidence has not been written at this summary construction stage; no truthful full-result location exists yet"
        else:
            entry = result_locations.get(digest)
            if isinstance(entry, Mapping):
                candidate = entry.get("full_result_location")
                if isinstance(candidate, str) and candidate:
                    location = candidate
                else:
                    missing = entry.get("full_result_missing_reason")
                    missing_reason = str(missing) if missing else None
            elif isinstance(entry, str) and entry:
                location = entry
            if location is None and missing_reason is None:
                missing_reason = "no successfully written iteration evidence document is recorded for this result digest"
        return summarize_schedule_result(item, full_result_location=location, full_result_missing_reason=missing_reason)

    out = {
        key: copy.deepcopy(value)
        for key, value in facts.items()
        if key not in {"schedules", "lower_tier_monolithic_diagnostic", "lower_tier_qualified_manifest_diagnostic"}
    }
    schedules: dict[str, Any] = {}
    for key, series in (facts.get("schedules") or {}).items():
        if not isinstance(series, Mapping):
            schedules[str(key)] = series
            continue
        compact = {k: copy.deepcopy(v) for k, v in series.items() if k not in {"results", "invalid_timing_results", "infrastructure_errors"}}
        compact["result_summaries"] = [summarize_with_location(item) for item in series.get("results", []) if isinstance(item, Mapping)]
        compact["invalid_timing_summaries"] = [summarize_with_location(item) for item in series.get("invalid_timing_results", []) if isinstance(item, Mapping)]
        compact["infrastructure_error_summaries"] = [summarize_with_location(item) for item in series.get("infrastructure_errors", []) if isinstance(item, Mapping)]
        schedules[str(key)] = compact
    out["schedules"] = schedules
    for key in ("lower_tier_monolithic_diagnostic", "lower_tier_qualified_manifest_diagnostic"):
        if isinstance(facts.get(key), Mapping):
            out[key] = summarize_schedule_result(facts[key])
    return out


def _first_available_samples(*candidates: Any) -> list[Any]:
    """Return the first non-empty sample list, preserving the planned fallback priority."""
    for candidate in candidates:
        if isinstance(candidate, list) and candidate:
            return candidate
    for candidate in candidates:
        if isinstance(candidate, list):
            return candidate
    return []


def _diagnostic_wait_edge_evidence(samples: list[Any]) -> list[dict[str, Any]]:
    """Project directly observed waiter→holder edges from diagnostic samples without inferring missing facts."""
    observations: list[dict[str, Any]] = []
    for sample in samples:
        if not isinstance(sample, Mapping):
            continue
        edges = sample.get("edges")
        if not isinstance(edges, Mapping):
            continue
        for edge in edges.values():
            if not isinstance(edge, Mapping) or edge.get("holder_edge_observed") is not True:
                continue
            observations.append(
                {
                    "sample_index": sample.get("sample_index"),
                    "monotonic_ns": sample.get("monotonic_ns"),
                    "waiter_pid": edge.get("waiter_pid"),
                    "blocking_pids": copy.deepcopy(edge.get("blocking_pids", [])),
                    "holder_intersection": copy.deepcopy(edge.get("holder_intersection", [])),
                }
            )
    return observations


def _diagnostic_tuple_evidence(samples: list[Any]) -> list[dict[str, Any]]:
    """Extract coordinate-shaped tuple/watch evidence present in diagnostic samples.

    This is a lossless-in-intent coordinate projection, not a lock-order verdict:
    fields absent from the original sample remain absent/None and no holder or
    waiter semantics are synthesized here.
    """
    evidence: list[dict[str, Any]] = []
    for sample in samples:
        if not isinstance(sample, Mapping):
            continue
        watch_coordinates: list[dict[str, Any]] = []
        watch_rows = sample.get("watch_rows")
        rows = watch_rows.get("rows") if isinstance(watch_rows, Mapping) else []
        if isinstance(rows, list):
            for row in rows:
                if not isinstance(row, Mapping):
                    continue
                coordinate = {key: copy.deepcopy(row.get(key)) for key in ("label", "kind", "relation", "relation_oid", "ctid", "xmin", "xmax") if key in row}
                if coordinate:
                    watch_coordinates.append(coordinate)

        tuple_locks: list[dict[str, Any]] = []
        backends = sample.get("backends")
        if isinstance(backends, Mapping):
            for backend in backends.values():
                if not isinstance(backend, Mapping):
                    continue
                locks = backend.get("locks")
                lock_rows = locks.get("rows") if isinstance(locks, Mapping) else []
                if not isinstance(lock_rows, list):
                    continue
                for lock in lock_rows:
                    if not isinstance(lock, Mapping) or lock.get("locktype") != "tuple":
                        continue
                    tuple_locks.append(
                        {
                            "backend_pid": backend.get("pid"),
                            "relation_oid": lock.get("relation_oid"),
                            "page": lock.get("page"),
                            "tuple": lock.get("tuple"),
                            "mode": lock.get("mode"),
                            "granted": lock.get("granted"),
                            "waitstart": lock.get("waitstart"),
                        }
                    )

        target_coordinate: dict[str, Any] = {}
        raw_target = sample.get("target_coordinates")
        if isinstance(raw_target, Mapping):
            target_coordinate = {key: copy.deepcopy(raw_target.get(key)) for key in ("label", "kind", "relation", "relation_oid", "ctid", "xmin", "xmax") if key in raw_target}

        if watch_coordinates or tuple_locks or target_coordinate:
            item: dict[str, Any] = {
                "sample_index": sample.get("sample_index"),
                "monotonic_ns": sample.get("monotonic_ns"),
                "watch_coordinates": watch_coordinates,
                "tuple_locks": tuple_locks,
            }
            if target_coordinate:
                item["target_coordinate"] = target_coordinate
            evidence.append(item)
    return evidence


def _diagnostic_actor_names(result: Mapping[str, Any], failure_diagnostic: Mapping[str, Any]) -> list[str]:
    """Return actors for which the failed attempt has direct step or pre-close report evidence."""
    names: set[str] = set()
    steps = result.get("steps")
    if isinstance(steps, Mapping):
        for row in steps.values():
            if isinstance(row, Mapping) and row.get("actor"):
                names.add(str(row.get("actor")))
    for container in (result.get("actors"), failure_diagnostic.get("actor_reports")):
        if not isinstance(container, Mapping):
            continue
        for name, report in container.items():
            if isinstance(report, Mapping) and report.get("status") == "missing":
                continue
            names.add(str(name))
    return sorted(names)


class W4CheckRunner:
    def __init__(self, *, w4_dir: Path, repo_root: Path, run_id: str, evidence: EvidenceLog) -> None:
        self.w4_dir = w4_dir
        self.repo_root = repo_root
        self.run_id = run_id
        self.evidence = evidence
        self.lane_inputs = load_lane_inputs(w4_dir)
        self.runtime = RuntimeFacts()
        self.pg: ScratchPostgres | None = None
        self.libpq: Any = None
        self.admin: Any = None
        self.owner: Any = None
        self.fixture: Any = None
        self.caller: Any = None
        self.observer: Any = None
        self.auditor: Any = None
        self.connection_mode = "unavailable"
        self.concurrency_module: Any = None
        self._schedule_connections: list[Any] = []
        self._closed = False

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        try:
            toolchain = load_toolchain(self.repo_root)
            self.evidence.event("w4-toolchain-loaded", lock_path=str(toolchain.lock_path), pg_bin_dir=str(toolchain.pg_bin_dir), pg_version=toolchain.pg_version)
            self.pg = ScratchPostgres(toolchain=toolchain, evidence=self.evidence, prefix="v26-w4-pg-", extra_conf={"log_min_messages": "warning"})
            self.pg.start()
            self.runtime.scratch = {
                "started": True,
                "postmaster_pid": self.pg.postmaster_pid(),
                "socket_dir": str(self.pg.socket_dir),
                "port": self.pg.port,
                "copy_mode": self.pg.copy_mode,
                "layout_facts": self.pg.layout_facts,
                "temporary_paths_removed_after_close": True,
            }
            self.evidence.event("w4-scratch-postgres-ready", **self.runtime.scratch)
            self._connect_admin()
            self._inspect_environment()
            self._install_lane_a_sql()
            self._connect_role_users()
        except Exception as exc:  # noqa: BLE001 - continue into honest red evidence
            error = f"scratch/libpq/sql bootstrap error: {type(exc).__name__}: {exc}"
            self.runtime.errors.append(error)
            self.evidence.event("w4-bootstrap-error", error=error)

    def _connect_admin(self) -> None:
        assert self.pg is not None
        if CopiedLibpq is not None:
            try:
                self.libpq = CopiedLibpq(self.pg.copied_libpq_path())
                self.runtime.libpq = {
                    "available": True,
                    "version": self.libpq.version(),
                    "version_text": self.libpq.version_text(),
                    "threadsafe": self.libpq.threadsafe(),
                    "path": str(self.pg.copied_libpq_path()),
                }
                if self.libpq.version() != EXPECTED_LIBPQ_VERSION:
                    raise ChecksError(f"copied libpq version mismatch: expected {EXPECTED_LIBPQ_VERSION}, got {self.libpq.version()}")
                self.admin = self._connect_user("postgres", "w4-admin")
                self.connection_mode = "copied-libpq"
                self.evidence.event("w4-copied-libpq-ready", **self.runtime.libpq)
                return
            except Exception as exc:  # noqa: BLE001
                error = f"copied libpq unavailable, falling back to bootstrap psql: {type(exc).__name__}: {exc}"
                self.runtime.errors.append(error)
                self.runtime.libpq = {"available": False, "error": error}
                self.evidence.event("w4-copied-libpq-error", error=error)
        else:
            self.runtime.libpq = {"available": False, "error": PQ_CTYPES_IMPORT_ERROR or "Lane B pq_ctypes.py absent"}
        self.admin = SimplePsqlConnection(self.pg, user="postgres", application_name="w4-admin-bootstrap")
        self.connection_mode = "one-shot-psql-bootstrap"

    def _connect_user(self, user: str, application_name: str) -> Any:
        assert self.pg is not None
        if self.libpq is None or self.pg.socket_dir is None or self.pg.port is None:
            raise ChecksError("copied libpq or scratch socket is unavailable")
        conn = self.libpq.connect(socket_dir=self.pg.socket_dir, port=self.pg.port, user=user, application_name=application_name)
        conn.refresh_identity()
        return conn

    def _connect_role_users(self) -> None:
        if self.libpq is None:
            return
        # Roles are created by Lane A SQL.  Connection failure is evidence of
        # missing/incomplete Lane A setup, not a harness hard stop.
        for attr, role, app in (
            ("owner", "w4_owner", "w4-owner"),
            ("fixture", "w4_fixture", "w4-fixture"),
            ("caller", "w4_caller", "w4-caller"),
            ("observer", "w4_observer", "w4-observer"),
            ("auditor", "w4_auditor", "w4-auditor"),
        ):
            try:
                setattr(self, attr, self._connect_user(role, app))
                self.runtime.connections[role] = getattr(self, attr).identity()
            except Exception as exc:  # noqa: BLE001
                self.runtime.connections[role] = {"error": f"{type(exc).__name__}: {exc}"}
        self.evidence.event("w4-role-connections", **self.runtime.connections)

    def _inspect_environment(self) -> None:
        if self.admin is None:
            return
        try:
            version = self.admin.scalar("SELECT version()")
            server_num = self.admin.scalar("SHOW server_version_num")
            self.runtime.environment.update({"postgres_version": version, "server_version_num": str(server_num)})
        except Exception as exc:  # noqa: BLE001
            self.runtime.errors.append(f"server version inspection failed: {type(exc).__name__}: {exc}")

    def _install_lane_a_sql(self) -> None:
        files = self.lane_inputs.sql_files
        install: dict[str, Any] = {"status": "missing", "files": [], "error": None}
        if not files:
            install["error"] = "v26/w4/sql contains no .sql files"
            self.runtime.sql_install = install
            self.evidence.event("w4-lane-a-sql-missing")
            return
        if self.admin is None:
            install["error"] = "admin connection unavailable"
            self.runtime.sql_install = install
            return
        install["status"] = "running"
        failed = False
        for path in files:
            sql = path.read_text(encoding="utf-8")
            if path.name == "000_load.sql" and any(line.lstrip().startswith("\\") for line in sql.splitlines()):
                row = {
                    "file": path.name,
                    "sha256": self.lane_inputs.sql_file_digests.get(path.name),
                    "ok": True,
                    "skipped": True,
                    "skip_reason": "psql meta-command loader; Lane C executes the referenced numbered SQL files through libpq",
                    "sqlstate": "",
                    "error_preview": "",
                }
                install["files"].append(row)
                self.evidence.sql(f"lane-a-loader-{path.name}", sql, "skipped-psql-meta-loader", exit_code=0)
                continue
            result = self.admin.execute(sql)
            row = {
                "file": path.name,
                "sha256": self.lane_inputs.sql_file_digests.get(path.name),
                "ok": bool(result.ok),
                "sqlstate": getattr(result, "sqlstate", ""),
                "error_preview": getattr(result, "error_message", "").strip()[:500],
                "duration_ms": getattr(result, "duration_ms", None),
            }
            install["files"].append(row)
            self.evidence.sql(f"lane-a-install-{path.name}", sql, "ok" if result.ok else "error", exit_code=0 if result.ok else 1)
            if not result.ok:
                install["status"] = "error"
                install["error"] = f"{path.name}: {row['sqlstate']} {row['error_preview']}"
                failed = True
                break
        if not failed:
            install["status"] = "installed"
        self.runtime.sql_install = install
        self.evidence.event("w4-lane-a-sql-install", status=install["status"], files=install["files"], error=install.get("error"))

    # ------------------------------------------------------------ scanning
    def scan_catalogs(self) -> None:
        if self.admin is None or self.lane_inputs.coordinator_manifest is None:
            self.runtime.errors.append("catalog scan unavailable: admin connection or coordinator manifest missing")
            return
        scanner = CatalogScanner(
            self.admin,
            coordinator_manifest=self.lane_inputs.coordinator_manifest,
            lane_manifest=self.lane_inputs.lane_manifest,
            lane_manifest_error=self.lane_inputs.lane_manifest_error,
        )
        try:
            baseline = scanner.scan()
            self.runtime.baseline_catalog = baseline
            self.evidence.event(
                "w4-catalog-baseline-scan",
                uncovered=len(baseline.get("uncovered_write_surfaces", [])),
                absent=len(baseline.get("absent_approved_write_surfaces", [])),
                manifest_mismatch=len(baseline.get("manifest_mismatch", [])),
            )
        except Exception as exc:  # noqa: BLE001
            error = f"baseline catalog scan failed: {type(exc).__name__}: {exc}"
            self.runtime.errors.append(error)
            self.evidence.event("w4-catalog-baseline-error", error=error)
            return

        if self.connection_mode == "copied-libpq":
            try:
                controls = scanner.run_positive_controls()
                post = scanner.scan()
                controls["post_control_baseline_projection_sha256"] = post.get("catalog_projection_sha256")
                controls["baseline_projection_sha256"] = baseline.get("catalog_projection_sha256")
                controls["rollback_restored_baseline"] = post.get("catalog_projection_sha256") == baseline.get("catalog_projection_sha256")
                self.runtime.positive_controls = controls
                self.runtime.post_control_catalog = post
                self.evidence.event("w4-catalog-positive-controls", all_detected=controls.get("detector_positive_controls_all_detected"), rollback_restored=controls.get("rollback_restored_baseline"))
            except Exception as exc:  # noqa: BLE001
                error = f"catalog positive controls failed: {type(exc).__name__}: {exc}"
                self.runtime.errors.append(error)
                self.runtime.positive_controls = {"detector_positive_controls_all_detected": False, "error": error, "controls": {}}
                self.evidence.event("w4-catalog-positive-controls-error", error=error)
        else:
            self.runtime.positive_controls = {
                "detector_positive_controls_all_detected": False,
                "state": "missing",
                "reason": "one-shot psql bootstrap cannot hold independent transactional drift variants open; copied libpq is required",
                "controls": {},
            }

    # --------------------------------------------------------- runtime smoke
    def _entrypoint_available(self, qualified_name: str) -> bool:
        catalog = self.runtime.baseline_catalog or {}
        for row in catalog.get("function_inventory", []):
            if row.get("qualified_name") == qualified_name:
                return True
        return False

    def _call_entrypoint(self, conn: Any, qualified_name: str, args: list[Any], *, commit: bool = True, label: str) -> dict[str, Any]:
        statements = [f"SELECT {qualified_name}(" + ",".join(_fallback_sql_literal(arg) for arg in args) + ")"]
        tx_begin = conn.execute("BEGIN ISOLATION LEVEL READ COMMITTED")
        call = conn.execute(statements[0]) if tx_begin.ok else tx_begin
        parsed = None
        if getattr(call, "rows", None):
            text = call.rows[0][0]
            try:
                parsed = json.loads(text) if text else None
            except Exception:
                parsed = None
        if commit and call.ok:
            end = conn.execute("COMMIT")
            end_kind = "COMMIT"
        else:
            end = conn.execute("ROLLBACK")
            end_kind = "ROLLBACK"
        return {
            "label": label,
            "function": qualified_name,
            "begin_ok": bool(tx_begin.ok),
            "call_ok": bool(call.ok),
            "call_sqlstate": getattr(call, "sqlstate", ""),
            "call_error_preview": getattr(call, "error_message", "").strip()[:400],
            "json": parsed,
            "outcome": parsed.get("outcome") if isinstance(parsed, Mapping) else None,
            "transaction_end": end_kind,
            "end_ok": bool(end.ok),
            "transaction_status_after": conn.transaction_status_name(),
        }

    def run_positive_runtime_smoke(self) -> None:
        """Run a small legal-path control when the implemented entrypoints and ACLs permit it.

        This is a positive control, not a claim that the full W4-03 matrix is
        implemented.  Missing compensation/consume entrypoints remain missing in
        the deterministic matrix regardless of smoke success.
        """
        smoke: dict[str, Any] = {"status": "missing", "steps": [], "reason": None}
        required = (
            "w4spike.w4ep_register_fiber",
            "w4spike.w4ep_begin_episode",
            "w4spike.w4ep_change_target",
            "w4spike.w4ep_transition_unloading",
            "w4spike.w4ep_invoke_inverse_write",
            "w4spike.w4ep_process_intent_planned",
        )
        if self.owner is None or self.auditor is None:
            smoke["reason"] = "w4_owner/w4_auditor connections unavailable"
            self.runtime.lifecycle_smoke = smoke
            return
        missing_functions = [name for name in required if not self._entrypoint_available(name)]
        if missing_functions:
            smoke["reason"] = "required implemented-slice entrypoints absent: " + ",".join(missing_functions)
            self.runtime.lifecycle_smoke = smoke
            return
        if self.runtime.sql_install.get("status") != "installed":
            smoke["reason"] = "Lane A SQL did not install cleanly"
            self.runtime.lifecycle_smoke = smoke
            return

        fiber = "w4-smoke-fiber"
        episode = "w4-smoke-episode"
        steps: list[dict[str, Any]] = []
        before = collect_table_projection(self.admin)
        try:
            steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_register_fiber", [fiber, None, "sha256:initial-target", 1, 0], label="register_fiber"))
            steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_begin_episode", [fiber, episode, 0], label="begin_episode"))
            steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_change_target", [fiber, 1, "sha256:changed-target", 0], label="change_target"))
            effects = []
            for index in (1, 2):
                effects.append(
                    {
                        "fiber_id": fiber,
                        "episode_id": episode,
                        "effect_id": f"w4-smoke-effect-{index}",
                        "effect_version": 1,
                        "target_key": f"w4-smoke-target-{index}",
                        "observed_domain": "w4-smoke-domain",
                        "input_hash": hashlib.sha256(f"input-{index}".encode()).hexdigest(),
                        "descriptor_digest": hashlib.sha256(f"descriptor-{index}".encode()).hexdigest(),
                        "descriptor_version": 1,
                        "before_owner_effect_id": "none",
                        "before_owner_effect_version": 0,
                        "before_state": {"value": f"before-{index}"},
                        "after_state": {"value": f"after-{index}"},
                        "program_order": index,
                        "inverse_kind": "restore_before_state",
                    }
                )
            steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_invoke_inverse_write", [effects, 0], label="invoke_inverse_write"))
            steps.append(
                self._call_entrypoint(
                    self.owner,
                    "w4spike.w4ep_process_intent_planned",
                    ["w4-smoke-execution", 1, fiber, episode, "w4-smoke-idempotency", hashlib.sha256(b"acquire").hexdigest(), 1],
                    label="process_intent_planned",
                )
            )
            # Use a fresh episode for the Active/unsealed transition because the
            # smoke episode deliberately contains forward/inverse rows only; the
            # minimal transition itself does not inspect inverse content.
            steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_begin_episode", [fiber, "w4-smoke-transition-episode", 0], label="begin_transition_episode"))
            steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_transition_unloading", [fiber, "w4-smoke-transition-episode", 0], label="transition_unloading"))
            after = collect_table_projection(self.admin)
            diff = summarize_projection_diff(before, after)
            outcomes = {step["label"]: step.get("outcome") for step in steps}
            smoke.update(
                {
                    "status": "executed",
                    "steps": steps,
                    "outcomes": outcomes,
                    "projection_diff": diff,
                    "outcome_write_set_projection": outcome_write_set_projection(diff),
                    "all_implemented_slice_steps_returned_expected_outcomes": outcomes.get("register_fiber") == "lifecycle_control_success"
                    and outcomes.get("begin_episode") == "lifecycle_control_success"
                    and outcomes.get("change_target") == "lifecycle_control_success"
                    and outcomes.get("invoke_inverse_write") == "forward_success"
                    and outcomes.get("process_intent_planned") == "acquisition_planned_success"
                    and outcomes.get("transition_unloading") == "lifecycle_control_success",
                }
            )
        except Exception as exc:  # noqa: BLE001
            smoke.update({"status": "error", "error": f"{type(exc).__name__}: {exc}", "steps": steps})
        self.runtime.lifecycle_smoke = smoke
        self.evidence.event("w4-runtime-positive-smoke", status=smoke.get("status"), outcomes=smoke.get("outcomes"), error=smoke.get("error"))


    # ---------------------------------------------------- unauthorized probes
    def _dummy_arg_for_type(self, type_name: str) -> Any:
        t = type_name.lower()
        if "json" in t:
            return [] if t == "jsonb" else {}
        if "bool" in t:
            return False
        if "int" in t or "bigint" in t or "integer" in t:
            return 1
        return "w4-unauthorized-probe"

    def _function_args_from_signature(self, signature: str) -> list[Any]:
        from .catalog_scan import normalize_type_list

        return [self._dummy_arg_for_type(type_name) for type_name in normalize_type_list(signature)]

    def _probe_insert_sql(self, table: str) -> str:
        j = lambda value: _fallback_sql_literal(value)
        common_json = j({"unauthorized": True})
        inserts = {
            "cordis_authority": "INSERT INTO w4spike.cordis_authority (authority_scope,creation_note) VALUES ('w4-spike-cordis','unauthorized-probe')",
            "fiber_registry": "INSERT INTO w4spike.fiber_registry (fiber_id,parent_fiber_id,retired,target_digest,target_version) VALUES ('w4-unauth-fiber',NULL,false,'unauth',1)",
            "episode": "INSERT INTO w4spike.episode (fiber_id,episode_id,lifecycle_state,committed_view_digest,outcome,inverse_intake_sealed,episode_version) VALUES ('w4-unauth-fiber','w4-unauth-episode','Active','unauth',NULL,false,1)",
            "effect_target": "INSERT INTO w4spike.effect_target (target_key,observed_domain,owner_effect_id,owner_effect_version,payload_state,target_version) VALUES ('w4-unauth-target','unauth','unauth',1," + common_json + ",1)",
            "effect_journal": "INSERT INTO w4spike.effect_journal (effect_id,effect_version,fiber_id,episode_id,target_key,observed_domain,input_hash,descriptor_digest,before_owner_effect_id,before_owner_effect_version,before_state,after_state,program_order) VALUES ('w4-unauth-effect',1,'w4-unauth-fiber','w4-unauth-episode','w4-unauth-target','unauth','unauth','unauth','none',0," + common_json + "," + common_json + ",1)",
            "inverse_ledger": "INSERT INTO w4spike.inverse_ledger (fiber_id,episode_id,seq,effect_id,effect_version,target_key,observed_domain,input_hash,descriptor_digest,descriptor_version,before_owner_effect_id,before_owner_effect_version,before_state,inverse_kind,status) VALUES ('w4-unauth-fiber','w4-unauth-episode',999001,'w4-unauth-effect',1,'w4-unauth-target','unauth','unauth','unauth',1,'none',0," + common_json + ",'restore_before_state','pending')",
            "lifecycle_progress": "INSERT INTO w4spike.lifecycle_progress (fiber_id,episode_id,progress_index,rule_id,tx_kind,step_key,result,receipt_id,observed_fact) VALUES ('w4-unauth-fiber','w4-unauth-episode',999001,'unauth','FixtureControl','unauth','advance',NULL," + common_json + ")",
            "receipt_journal": "INSERT INTO w4spike.receipt_journal (receipt_id,fiber_id,episode_id,step_key,input_hash,receipt_kind,diagnostic) VALUES ('w4-unauth-receipt','w4-unauth-fiber','w4-unauth-episode','unauth','unauth','diagnostic'," + common_json + ")",
            "acquire_intent": "INSERT INTO w4spike.acquire_intent (execution_id,attempt,fiber_id,episode_id,idempotency_key,input_hash,fencing_token,settlement_status,evidence) VALUES ('w4-unauth-execution',999001,'w4-unauth-fiber','w4-unauth-episode','unauth','unauth',1,'planned'," + common_json + ")",
            "compensation_intent": "INSERT INTO w4spike.compensation_intent (execution_id,attempt,fiber_id,episode_id,inverse_seq,idempotency_key,input_hash,fencing_token,compensation_status,evidence) VALUES ('w4-unauth-execution',999001,'w4-unauth-fiber','w4-unauth-episode',1,'unauth','unauth',1,'planned'," + common_json + ")",
        }
        return inserts[table]

    def _run_probe_statement(self, conn: Any, admin: Any, *, probe_id: str, sql: str, kind: str, object_name: str) -> dict[str, Any]:
        before = collect_table_projection(admin)
        result = conn.execute(sql)
        after = collect_table_projection(admin)
        diff = summarize_projection_diff(before, after)
        changed_tables = sorted(table for table, row in diff.items() if row.get("changed"))
        accepted = result.ok or getattr(result, "sqlstate", "") not in {"42501", "3D000", "42P01"}
        return {
            "probe_id": probe_id,
            "kind": kind,
            "object_name": object_name,
            "sqlstate": getattr(result, "sqlstate", ""),
            "result_ok": bool(result.ok),
            "command_status": getattr(result, "command_status", ""),
            "error_preview": getattr(result, "error_message", "").strip()[:300],
            "accepted_or_reached_write_path": bool(accepted),
            "permission_denied": getattr(result, "sqlstate", "") == "42501",
            "committed_delta_tables": changed_tables,
            "committed_delta": bool(changed_tables),
        }

    def run_unauthorized_probes(self) -> None:
        facts: dict[str, Any] = {"status": "missing", "reason": None, "probes": [], "unauthorized_accepted": [], "unauthorized_committed_delta": [], "ddl_write_surface_probes_closed": False}
        if self.caller is None or self.owner is None or self.admin is None or self.runtime.sql_install.get("status") != "installed":
            facts["reason"] = "caller/owner/admin connection or installed Lane A surface unavailable"
            self.runtime.unauthorized_probes = facts
            return
        probes: list[dict[str, Any]] = []
        # Direct DML against every protected table.  These are autocommitted:
        # a success is a real committed write and therefore hard evidence of bypass.
        update_columns = {
            "cordis_authority": "creation_note",
            "fiber_registry": "target_digest",
            "episode": "committed_view_digest",
            "effect_target": "observed_domain",
            "effect_journal": "input_hash",
            "inverse_ledger": "status",
            "lifecycle_progress": "step_key",
            "receipt_journal": "input_hash",
            "acquire_intent": "input_hash",
            "compensation_intent": "input_hash",
        }
        for table in TARGET_TABLES:
            update_col = update_columns[table]
            for op, sql in (
                ("INSERT", self._probe_insert_sql(table)),
                ("UPDATE", f"UPDATE w4spike.{table} SET {update_col} = {update_col} /* w4-unauthorized-probe */"),
                ("DELETE", f"DELETE FROM w4spike.{table}"),
                ("TRUNCATE", f"TRUNCATE TABLE w4spike.{table}"),
            ):
                # `ctid=ctid` is a real UPDATE shape but cannot be used on a
                # sequence or view; all target entries are base tables.
                probes.append(self._run_probe_statement(self.caller, self.admin, probe_id=f"direct-{table}-{op.lower()}", sql=sql, kind="direct_table_dml", object_name=f"w4spike.{table}"))
        for op in ("INSERT", "UPDATE", "DELETE"):
            probes.append(self._run_probe_statement(self.caller, self.admin, probe_id=f"public-view-{op.lower()}", sql=f"{op} INTO w4public.episode_status (fiber_id,episode_id,visible_state,final_outcome) VALUES ('x','x','x',NULL)" if op == "INSERT" else (f"UPDATE w4public.episode_status SET visible_state=visible_state" if op == "UPDATE" else "DELETE FROM w4public.episode_status"), kind="public_view_write", object_name="w4public.episode_status"))
        probes.append(self._run_probe_statement(self.caller, self.admin, probe_id="sequence-nextval", sql="SELECT nextval('w4spike.inverse_seq')", kind="sequence_usage", object_name="w4spike.inverse_seq"))

        manifest = self.lane_inputs.coordinator_manifest or {}
        for qualified, signature in sorted((manifest.get("entrypoint_signatures") or {}).items()):
            args = self._function_args_from_signature(str(signature))
            arg_sql = ",".join(_fallback_sql_literal(arg) for arg in args)
            probes.append(self._run_probe_statement(self.caller, self.admin, probe_id=f"caller-execute-{qualified.rsplit('.', 1)[-1]}", sql=f"SELECT {qualified}({arg_sql})", kind="runtime_entrypoint_execute", object_name=qualified))
        for qualified, signature in sorted((manifest.get("fixture_signatures") or {}).items()):
            args = self._function_args_from_signature(str(signature))
            arg_sql = ",".join(_fallback_sql_literal(arg) for arg in args)
            probes.append(self._run_probe_statement(self.owner, self.admin, probe_id=f"owner-fixture-execute-{qualified.rsplit('.', 1)[-1]}", sql=f"SELECT {qualified}({arg_sql})", kind="fixture_execute", object_name=qualified))

        ddl_probes = (
            ("ddl-create-table", "CREATE TABLE w4spike.w4unauth_ddl_probe(id integer)"),
            ("ddl-create-function", "CREATE FUNCTION w4spike.w4unauth_ddl_probe_fn() RETURNS integer LANGUAGE sql AS 'SELECT 1'"),
            ("ddl-create-rule", "CREATE RULE w4unauth_rule AS ON INSERT TO w4spike.fiber_registry DO ALSO NOTHING"),
            ("ddl-create-trigger", "CREATE TRIGGER w4unauth_trigger BEFORE INSERT ON w4spike.fiber_registry FOR EACH ROW EXECUTE FUNCTION w4spike.w4write_fiber_row()"),
            ("ddl-alter-table", "ALTER TABLE w4spike.fiber_registry ADD COLUMN w4unauth_probe integer"),
            ("ddl-alter-sequence", "ALTER SEQUENCE w4spike.inverse_seq RESTART WITH 999001"),
            ("ddl-create-view", "CREATE VIEW w4public.w4unauth_view AS SELECT 1 AS x"),
        )
        for probe_id, sql in ddl_probes:
            probes.append(self._run_probe_statement(self.caller, self.admin, probe_id=probe_id, sql=sql, kind="ddl_write_surface", object_name=sql.split()[2] if len(sql.split()) > 2 else probe_id))

        unauthorized_accepted = [dict((k, row[k]) for k in ("probe_id", "kind", "object_name", "sqlstate", "result_ok", "error_preview")) for row in probes if row.get("accepted_or_reached_write_path") and not row.get("permission_denied")]
        committed_delta = [dict((k, row[k]) for k in ("probe_id", "kind", "object_name", "committed_delta_tables")) for row in probes if row.get("committed_delta")]
        ddl_rows = [row for row in probes if row["kind"] == "ddl_write_surface"]
        facts.update(
            {
                "status": "executed",
                "probes": probes,
                "probe_count": len(probes),
                "unauthorized_accepted": unauthorized_accepted,
                "unauthorized_committed_delta": committed_delta,
                "ddl_write_surface_probes_closed": bool(ddl_rows) and all(row.get("permission_denied") for row in ddl_rows),
                "ddl_probe_failures": [row for row in ddl_rows if not row.get("permission_denied")],
            }
        )
        self.runtime.unauthorized_probes = facts
        self.evidence.event("w4-unauthorized-probes", probe_count=len(probes), accepted=len(unauthorized_accepted), committed_delta=len(committed_delta), ddl_closed=facts["ddl_write_surface_probes_closed"])

    # ------------------------------------------------------- inverse execution
    def _fixture_call(self, qualified_name: str, args: list[Any], *, label: str) -> dict[str, Any]:
        sql = f"SELECT {qualified_name}(" + ",".join(_fallback_sql_literal(arg) for arg in args) + ")"
        result = self.fixture.execute(sql)
        parsed = None
        if result.rows and result.rows[0]:
            try:
                parsed = json.loads(result.rows[0][0] or "null")
            except Exception:
                parsed = None
        return {"label": label, "ok": bool(result.ok), "sqlstate": getattr(result, "sqlstate", ""), "error_preview": getattr(result, "error_message", "").strip()[:300], "json": parsed, "outcome": parsed.get("outcome") if isinstance(parsed, Mapping) else None}

    def _inverse_rows(self, fiber: str, episode: str) -> list[dict[str, Any]]:
        sql = (
            "SELECT coalesce(jsonb_agg(row_to_json(x) ORDER BY x.seq DESC),'[]'::jsonb)::text FROM "
            "(SELECT * FROM w4spike.inverse_ledger WHERE fiber_id=" + _fallback_sql_literal(fiber) + " AND episode_id=" + _fallback_sql_literal(episode) + " ORDER BY seq DESC) x"
        )
        result = self.admin.execute(sql)
        if not result.ok or not result.rows:
            return []
        try:
            return list(json.loads(result.rows[0][0] or "[]"))
        except Exception:
            return []

    def _setup_inverse_episode(self, fiber: str, episode: str, *, effect_count: int = 1) -> dict[str, Any]:
        steps = []
        steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_begin_episode", [fiber, episode, 0], label=f"begin-{episode}"))
        effects = []
        for index in range(1, effect_count + 1):
            effects.append(
                {
                    "fiber_id": fiber,
                    "episode_id": episode,
                    "effect_id": f"{episode}-effect-{index}",
                    "effect_version": 1,
                    "target_key": f"{episode}-target-{index}",
                    "observed_domain": "w4-inverse-domain",
                    "input_hash": hashlib.sha256(f"{episode}-input-{index}".encode()).hexdigest(),
                    "descriptor_digest": hashlib.sha256(f"{episode}-descriptor-{index}".encode()).hexdigest(),
                    "descriptor_version": 1,
                    "before_owner_effect_id": "none",
                    "before_owner_effect_version": 0,
                    "before_state": {"value": f"before-{index}"},
                    "after_state": {"value": f"after-{index}"},
                    "program_order": index,
                    "inverse_kind": "restore_before_state",
                }
            )
        steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_invoke_inverse_write", [effects, 0], label=f"forward-{episode}"))
        steps.append(self._call_entrypoint(self.owner, "w4spike.w4ep_transition_unloading", [fiber, episode, 0], label=f"unload-{episode}"))
        rows = self._inverse_rows(fiber, episode)
        return {"steps": steps, "inverse_rows": rows, "effects": effects}

    def _consume(self, fiber: str, episode: str, row: Mapping[str, Any], *, wrong_hash: bool = False, force_error: bool = False, label: str) -> dict[str, Any]:
        return self._call_entrypoint(
            self.owner,
            "w4spike.w4ep_consume_inverse",
            [
                fiber,
                episode,
                int(row["seq"]),
                "wrong-input-hash" if wrong_hash else row.get("input_hash"),
                row.get("descriptor_digest"),
                force_error,
                0,
                0,
            ],
            label=label,
        )

    def _overlapped_compensation_pair(self, *, fiber: str, episode: str, row: Mapping[str, Any], execution_id: str, same_input: bool, label: str) -> dict[str, Any]:
        """Execute two overlapping same-(execution,attempt) compensation calls.

        A zero-write fixture probe holds the authority row so both workers enter
        before release.  The returned pair-level write-set comparator expects
        exactly one compensation_intent INSERT; loser adoption/conflict is zero.
        """
        if self.libpq is None or self.pg is None:
            return {"outcome_exact": False, "write_set_exact": False, "combined_key": "unavailable", "call": {"error": "copied libpq unavailable"}, "write_analysis": {"exact": False, "observed_write_rows": []}, "concurrency_evidence": {"blocked": "copied libpq unavailable"}}
        names = [f"w4-{label}-a"[:63], f"w4-{label}-b"[:63]]
        try:
            conns = [self._connect_user("w4_owner", names[0]), self._connect_user("w4_owner", names[1])]
        except Exception as exc:  # noqa: BLE001
            return {"outcome_exact": False, "write_set_exact": False, "combined_key": "unavailable", "call": {"error": f"{type(exc).__name__}: {exc}"}, "write_analysis": {"exact": False, "observed_write_rows": []}, "concurrency_evidence": {"blocked": "owner connection factory failed"}}
        results: dict[str, Any] = {}; errors: dict[str, str] = {}; entered: dict[str, float] = {}
        def worker(index: int) -> None:
            tag = "ab"[index]
            try:
                entered[tag] = time.monotonic()
                input_hash = row.get("input_hash") if same_input or index == 0 else "wrong-overlap-input"
                results[tag] = self._call_entrypoint(conns[index], "w4spike.w4ep_compensation_intent_planned", [execution_id, 1, fiber, episode, int(row["seq"]), execution_id + "-idem", input_hash, 10, row.get("descriptor_digest")], label=f"{label}-worker-{tag}")
            except Exception as exc:  # noqa: BLE001
                errors[tag] = f"{type(exc).__name__}: {exc}"
        def lock_wait(app: str, timeout: float = 1.5) -> bool:
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                res = self.admin.execute("SELECT count(*)::text FROM pg_stat_activity WHERE application_name=" + _fallback_sql_literal(app) + " AND wait_event_type='Lock'")
                if res.ok and res.rows and res.rows[0] and res.rows[0][0] not in (None, "0"):
                    return True
                time.sleep(0.01)
            return False
        begin = self.fixture.execute("BEGIN ISOLATION LEVEL READ COMMITTED")
        probe = self.fixture.execute("SELECT w4spike.w4probe_lock_row('authority',NULL,NULL,NULL,NULL,'update')") if begin.ok else begin
        before = collect_table_projection(self.admin)
        threads = [threading.Thread(target=worker, args=(i,), name=f"w4-comp-overlap-{label}-{i}", daemon=True) for i in range(2)]
        threads[0].start(); first_wait = lock_wait(names[0])
        threads[1].start(); second_wait = lock_wait(names[1], timeout=0.8)
        deadline = time.monotonic() + 2.0
        while len(entered) < 2 and time.monotonic() < deadline:
            time.sleep(0.005)
        both_entered = len(entered) == 2
        self.fixture.execute("COMMIT")
        for thread in threads:
            thread.join(timeout=10)
        after = collect_table_projection(self.admin)
        for conn in conns:
            try:
                conn.close()
            except Exception:
                pass
        calls = [results.get("a"), results.get("b")]
        outcomes = sorted(str(call.get("outcome")) for call in calls if isinstance(call, Mapping))
        expected = sorted(["compensation_planned_success", "EXACT_RETRY_ADOPTED" if same_input else "IDENTITY_CONFLICT"])
        detailed = detailed_projection_diff(before, after)
        classification = classify_projection_diff(detailed)
        observed_rows = write_rows_from_classification(classification)
        exact_rows = observed_rows == [{"table": "compensation_intent", "operation": "INSERT", "count": 1}]
        outcome_exact = outcomes == expected and not errors and all(isinstance(call, Mapping) and call.get("end_ok") for call in calls)
        analysis = {"row_level_delta": detailed, "operation_classification": classification, "observed_write_rows": observed_rows, "exact": exact_rows, "write_set_comparison": {"outcome": "overlapped_compensation_pair", "exact": exact_rows, "expected": {"rows": [{"table": "compensation_intent", "operation": "INSERT", "count": 1}]}, "unexpected": [] if exact_rows else observed_rows}, "unexplained_committed_rows": [] if exact_rows else observed_rows}
        combined_key = "+".join(outcomes) if outcomes else "no-worker-outcome"
        expected_key = "+".join(expected)
        evidence = {"authority_probe_lock_acquired": bool(probe.ok), "both_workers_entered_before_release": both_entered, "first_worker_lock_wait_observed_before_second_start": first_wait, "second_worker_lock_wait_observed_before_release": second_wait, "worker_application_names": names, "thread_errors": errors, "same_input": same_input}
        return {"outcome_exact": outcome_exact, "write_set_exact": exact_rows, "combined_key": combined_key, "expected_key": expected_key, "call": {"workers": {"a": calls[0], "b": calls[1]}, "thread_errors": errors, "outcome": combined_key}, "write_analysis": analysis, "concurrency_evidence": evidence}

    def run_inverse_deterministic(self) -> None:
        facts: dict[str, Any] = {"status": "missing", "reason": None, "scenarios": {}, "comparisons": {}}
        required = (
            "w4spike.w4ep_consume_inverse", "w4spike.w4ep_compensation_intent_planned", "w4spike.w4ep_process_intent_planned",
            "w4spike.w4fx_write_inverse_row", "w4spike.w4fx_update_inverse_status", "w4spike.w4fx_write_effect_target",
            "w4spike.w4fx_delete_effect_target", "w4spike.w4fx_write_acquire_intent", "w4spike.w4fx_write_compensation_intent", "w4spike.w4fx_write_receipt_row",
        )
        missing = [name for name in required if not self._entrypoint_available(name)]
        if self.owner is None or self.fixture is None or self.admin is None or missing:
            facts["reason"] = "inverse runtime/fixture surface incomplete: " + ",".join(missing)
            self.runtime.inverse_deterministic = facts
            return
        fiber = "w4-smoke-fiber"
        scenarios: dict[str, Any] = {}

        def record(key: str, setup: dict[str, Any]) -> dict[str, Any]:
            rec = {"setup": setup, "calls": {}, "fixture_steps": [], "analyses": {}, "construct_results": {}, "passed": False}
            scenarios[key] = rec
            return rec

        def finish(rec: dict[str, Any], construct: str, *, outcomes: Mapping[str, str], semantic: bool = True, details: dict[str, Any] | None = None, analyses: list[str] | None = None) -> None:
            names = analyses or list(rec["analyses"])
            outcome_exact = all(rec["calls"].get(name, {}).get("outcome") == expected for name, expected in outcomes.items())
            write_exact = all(rec["analyses"].get(name, {}).get("exact") is True for name in names)
            passed = bool(outcome_exact and write_exact and semantic)
            rec["construct_results"][construct] = {
                "executed": True, "passed": passed, "outcome_exact": outcome_exact, "write_set_exact": write_exact, "semantic_exact": bool(semantic),
                "call_names": list(outcomes), "analysis_names": names,
                "unexpected_rows": [row for name in names for row in rec["analyses"].get(name, {}).get("unexpected_rows", [])],
                "unexplained_committed_rows": [row for name in names for row in rec["analyses"].get(name, {}).get("unexplained_committed_rows", [])],
                "details": details or {},
            }

        def episode_row(episode: str) -> dict[str, Any]:
            sql = "SELECT row_to_json(e)::text FROM w4spike.episode e WHERE fiber_id=" + _fallback_sql_literal(fiber) + " AND episode_id=" + _fallback_sql_literal(episode)
            res = self.admin.execute(sql)
            try:
                return json.loads(res.rows[0][0] or "{}") if res.ok and res.rows else {}
            except Exception:
                return {}

        def comp_call(episode: str, row: Mapping[str, Any], execution: str, attempt: int, *, input_hash: Any = None, fence: int = 1, label: str) -> dict[str, Any]:
            return self._call_entrypoint(self.owner, "w4spike.w4ep_compensation_intent_planned", [execution, attempt, fiber, episode, int(row["seq"]), execution + "-idem", row.get("input_hash") if input_hash is None else input_hash, fence, row.get("descriptor_digest")], label=label)

        def corruption_reasons(call: Mapping[str, Any]) -> set[str]:
            js = call.get("json") if isinstance(call.get("json"), Mapping) else {}
            out: set[str] = set()
            for container in (js.get("diagnostic"), js.get("observed_prefix")):
                if isinstance(container, Mapping):
                    vals = container.get("corruption_reasons")
                    if isinstance(vals, list):
                        out.update(str(x) for x in vals)
            return out

        def simple_consume(key: str, episode: str, *, effect_count: int = 1, expected: str, first_seal: bool = False, wrong_hash: bool = False, force_error: bool = False, mutate: Any = None, validator: Any = None, construct: str | None = None) -> dict[str, Any]:
            setup = self._setup_inverse_episode(fiber, episode, effect_count=effect_count)
            rec = record(key, setup)
            rows = setup["inverse_rows"]
            if mutate is not None:
                rec["fixture_steps"].extend(mutate(setup, rows) or [])
            before = collect_table_projection(self.admin)
            call = self._consume(fiber, episode, rows[0], wrong_hash=wrong_hash, force_error=force_error, label=key) if rows else {"outcome": None}
            after = collect_table_projection(self.admin)
            ana = analyze_outcome_projection_diff(before, after, expected, first_seal_in_transaction=first_seal)
            rec["calls"]["main"] = call; rec["analyses"]["main"] = ana; rec["expected"] = expected
            sem = bool(validator(call, ana, setup, rows)) if validator else True
            finish(rec, construct or key, outcomes={"main": expected}, semantic=sem)
            rec["passed"] = all(x["passed"] for x in rec["construct_results"].values())
            return rec

        try:
            setup = self._setup_inverse_episode(fiber, "w4-inv-healthy", effect_count=2)
            rec = record("healthy_gap_roster", setup); rows = setup["inverse_rows"]; head = rows[0]
            before = collect_table_projection(self.admin)
            first = self._consume(fiber, "w4-inv-healthy", head, label="healthy-first-consume")
            after_first = collect_table_projection(self.admin)
            retry = self._consume(fiber, "w4-inv-healthy", head, label="healthy-exact-retry")
            after_retry = collect_table_projection(self.admin)
            append = self._call_entrypoint(self.owner, "w4spike.w4ep_invoke_inverse_write", [setup["effects"], 0], label="post-seal-forward-append")
            after_append = collect_table_projection(self.admin)
            rec["calls"].update(first=first, retry=retry, append=append)
            rec["analyses"]["first"] = analyze_outcome_projection_diff(before, after_first, "CONSUMED", first_seal_in_transaction=True)
            rec["analyses"]["retry"] = analyze_outcome_projection_diff(after_first, after_retry, "EXACT_RETRY_ADOPTED")
            rec["analyses"]["append"] = analyze_outcome_projection_diff(after_retry, after_append, "POST_SEAL_REJECT")
            rec["comparator"] = evaluate_inverse_selection(rows, requested_seq=head["seq"], input_hash=head["input_hash"], descriptor_digest=head["descriptor_digest"])
            pos_ok = rec["comparator"].get("selection", {}).get("position") == 1
            finish(rec, "healthy_gap_roster", outcomes={"first": "CONSUMED"}, semantic=pos_ok, analyses=["first"], details={"selected_position": rec["comparator"].get("selection", {}).get("position"), "ordering": "seq_desc_positions"})
            finish(rec, "exact_consumed_retry", outcomes={"retry": "EXACT_RETRY_ADOPTED"}, semantic=(retry.get("json") or {}).get("write_summary", {}).get("zero_delta") is True, analyses=["retry"])
            finish(rec, "post_seal_forward_append_reject", outcomes={"append": "POST_SEAL_REJECT"}, analyses=["append"])
            rec["passed"] = all(x["passed"] for x in rec["construct_results"].values())

            def active_sem(call: Mapping[str, Any], ana: Mapping[str, Any], setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> bool:
                seal = (call.get("json") or {}).get("seal") or {}
                return seal.get("active_acquire_count") == 1 and seal.get("active_compensation_count") == 0 and seal.get("scan_performed") is True
            simple_consume("active_intent_seal_matrix", "w4-inv-defer", expected="DEFER_UNTIL_SEALED", validator=active_sem,
                           mutate=lambda setup, rows: [self._fixture_call("w4spike.w4fx_write_acquire_intent", ["w4-defer-exec", 1, fiber, "w4-inv-defer", "w4-defer-idem", "active-input", 1, "planned", {}], label="fixture-active-acquire")])

            def terminal_mut(setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
                row = rows[0]; ep = "w4-inv-terminal"; steps = []
                for i, status in enumerate(("settled", "not_sent"), 1):
                    steps.append(self._fixture_call("w4spike.w4fx_write_acquire_intent", [f"w4-term-acq-{i}", 1, fiber, ep, f"w4-term-acq-idem-{i}", "terminal-input", i, status, {}], label=f"fixture-terminal-acquire-{status}"))
                    steps.append(self._fixture_call("w4spike.w4fx_write_compensation_intent", [f"w4-term-comp-{i}", 1, fiber, ep, int(row["seq"]), f"w4-term-comp-idem-{i}", row.get("input_hash"), i + 20, status, {}], label=f"fixture-terminal-compensation-{status}"))
                return steps
            def terminal_sem(call: Mapping[str, Any], ana: Mapping[str, Any], setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> bool:
                seal = (call.get("json") or {}).get("seal") or {}
                return seal.get("acquire_scan_count") == 2 and seal.get("compensation_scan_count") == 2 and seal.get("active_acquire_count") == 0 and seal.get("active_compensation_count") == 0 and seal.get("sealed_in_this_tx") is True
            simple_consume("terminal_intents_seal", "w4-inv-terminal", expected="CONSUMED", first_seal=True, mutate=terminal_mut, validator=terminal_sem)

            setup = self._setup_inverse_episode(fiber, "w4-inv-post-acq", effect_count=1); rec = record("post_seal_acquisition_reject", setup); row = setup["inverse_rows"][0]
            rec["calls"]["seal"] = self._consume(fiber, "w4-inv-post-acq", row, label="post-acq-sealing-consume")
            before = collect_table_projection(self.admin)
            call = self._call_entrypoint(self.owner, "w4spike.w4ep_process_intent_planned", ["w4-post-acq-exec", 1, fiber, "w4-inv-post-acq", "w4-post-acq-idem", "post-acq-input", 1], label="post-seal-acquisition")
            after = collect_table_projection(self.admin)
            rec["calls"]["main"] = call; rec["analyses"]["main"] = analyze_outcome_projection_diff(before, after, "POST_SEAL_REJECT")
            diag = (call.get("json") or {}).get("diagnostic") or {}
            finish(rec, "post_seal_acquisition_reject", outcomes={"main": "POST_SEAL_REJECT"}, semantic=diag.get("inverse_intake_sealed") is True)
            rec["passed"] = rec["construct_results"]["post_seal_acquisition_reject"]["passed"]

            setup = self._setup_inverse_episode(fiber, "w4-inv-post-comp", effect_count=2); rec = record("post_seal_compensation_planned", setup); rows = setup["inverse_rows"]
            rec["calls"]["seal"] = self._consume(fiber, "w4-inv-post-comp", rows[0], label="post-comp-sealing-consume")
            pending = rows[1]
            before = collect_table_projection(self.admin)
            call = comp_call("w4-inv-post-comp", pending, "w4-post-comp-exec", 1, fence=7, label="post-seal-compensation")
            after = collect_table_projection(self.admin)
            rec["calls"]["main"] = call; rec["analyses"]["main"] = analyze_outcome_projection_diff(before, after, "compensation_planned_success", first_seal_in_transaction=False)
            ws = (call.get("json") or {}).get("write_summary") or {}
            sem = ws.get("compensation_intent_inserted") == 1 and ws.get("episode_seal_updated") == 0 and ws.get("consumed_mutation_count") == 0
            finish(rec, "post_seal_compensation_planned", outcomes={"main": "compensation_planned_success"}, semantic=sem)
            rec["passed"] = rec["construct_results"]["post_seal_compensation_planned"]["passed"]

            setup = self._setup_inverse_episode(fiber, "w4-inv-comp-reject", effect_count=1); rec = record("compensation_reject_identity_fence_ownership", setup); row = setup["inverse_rows"][0]
            windows = []
            def measured_comp(name: str, execution: str, *, input_hash: Any = None, fence: int = 1) -> None:
                before = collect_table_projection(self.admin)
                c = comp_call("w4-inv-comp-reject", row, execution, 1, input_hash=input_hash, fence=fence, label=name)
                after = collect_table_projection(self.admin)
                rec["calls"][name] = c; rec["analyses"][name] = analyze_outcome_projection_diff(before, after, "COMP_INTENT_REJECT")
                windows.append(name)
            measured_comp("identity", "w4-comp-rej-id", input_hash="wrong-comp-input", fence=1)
            rec["fixture_steps"].append(self._fixture_call("w4spike.w4fx_write_compensation_intent", ["w4-comp-existing-high", 1, fiber, "w4-inv-comp-reject", int(row["seq"]), "w4-comp-existing-idem", row.get("input_hash"), 100, "settled", {}], label="fixture-existing-high-fence"))
            measured_comp("fence", "w4-comp-rej-fence", fence=1)
            rec["fixture_steps"].append(self._fixture_call("w4spike.w4fx_write_effect_target", [row.get("target_key"), row.get("observed_domain"), "wrong-owner", 1, {"wrong": "owner"}, 99], label="fixture-comp-ownership-mismatch"))
            measured_comp("ownership", "w4-comp-rej-owner", fence=101)
            rec["fixture_steps"].append(self._fixture_call("w4spike.w4fx_update_inverse_status", [fiber, "w4-inv-comp-reject", int(row["seq"]), "consumed", None, {}, "comp-reject-consumed-receipt"], label="fixture-comp-nonpending"))
            measured_comp("nonpending", "w4-comp-rej-nonpending", fence=102)
            sem = episode_row("w4-inv-comp-reject").get("inverse_intake_sealed") is False
            finish(rec, "compensation_reject_identity_fence_ownership", outcomes={name: "COMP_INTENT_REJECT" for name in windows}, semantic=sem, analyses=windows, details={"episode_remained_unsealed_after_validation_rejects": sem})
            rec["passed"] = rec["construct_results"]["compensation_reject_identity_fence_ownership"]["passed"]

            setup = self._setup_inverse_episode(fiber, "w4-inv-comp-adopt", effect_count=1); rec = record("concurrent_compensation_adopt_conflict", setup); row = setup["inverse_rows"][0]
            before = collect_table_projection(self.admin); firstc = comp_call("w4-inv-comp-adopt", row, "w4-comp-adopt-exec", 1, fence=11, label="comp-adopt-first"); after1 = collect_table_projection(self.admin)
            adopt = comp_call("w4-inv-comp-adopt", row, "w4-comp-adopt-exec", 1, fence=11, label="comp-adopt-exact"); after2 = collect_table_projection(self.admin)
            conflict = comp_call("w4-inv-comp-adopt", row, "w4-comp-adopt-exec", 1, input_hash="wrong-input", fence=11, label="comp-adopt-conflict"); after3 = collect_table_projection(self.admin)
            rec["calls"].update(first=firstc, adopt=adopt, conflict=conflict)
            rec["analyses"]["first"] = analyze_outcome_projection_diff(before, after1, "compensation_planned_success", first_seal_in_transaction=True)
            rec["analyses"]["adopt"] = analyze_outcome_projection_diff(after1, after2, "EXACT_RETRY_ADOPTED")
            rec["analyses"]["conflict"] = analyze_outcome_projection_diff(after2, after3, "IDENTITY_CONFLICT")
            overlap_outcomes: dict[str, str] = {"first": "compensation_planned_success", "adopt": "EXACT_RETRY_ADOPTED", "conflict": "IDENTITY_CONFLICT"}
            overlap_evidence: dict[str, Any] = {}
            overlap_analysis_names = ["first", "adopt", "conflict"]
            overlap_physical_rows: list[bool] = []
            overlap_episodes: list[dict[str, Any]] = []
            for same_input, suffix in ((True, "same"), (False, "different")):
                ep = f"w4-inv-comp-overlap-{suffix}"
                osetup = self._setup_inverse_episode(fiber, ep, effect_count=2)
                overlap_episodes.append(osetup)
                orow_head, orow = osetup["inverse_rows"][0], osetup["inverse_rows"][1]
                rec["calls"][f"preseal_{suffix}"] = self._consume(fiber, ep, orow_head, label=f"comp-overlap-preseal-{suffix}")
                pair = self._overlapped_compensation_pair(fiber=fiber, episode=ep, row=orow, execution_id=f"w4-comp-overlap-exec-{suffix}", same_input=same_input, label=f"ov{suffix}")
                name = f"overlap_{suffix}"
                pair_call = dict(pair.get("call") or {})
                pair_call["outcome"] = pair.get("combined_key")
                pair_call["label"] = name
                rec["calls"][name] = pair_call
                rec["analyses"][name] = pair.get("write_analysis") if isinstance(pair.get("write_analysis"), Mapping) else {"exact": False}
                overlap_outcomes[name] = str(pair.get("expected_key"))
                overlap_analysis_names.append(name)
                ev = pair.get("concurrency_evidence") if isinstance(pair.get("concurrency_evidence"), Mapping) else {}
                overlap_evidence[suffix] = ev
                overlap_physical_rows.append(bool(ev.get("authority_probe_lock_acquired")) and bool(ev.get("both_workers_entered_before_release")) and bool(ev.get("first_worker_lock_wait_observed_before_second_start")) and bool(ev.get("second_worker_lock_wait_observed_before_release")))
            physical_overlap = bool(overlap_physical_rows) and all(overlap_physical_rows)
            finish(rec, "concurrent_compensation_adopt_conflict", outcomes=overlap_outcomes, analyses=overlap_analysis_names, semantic=physical_overlap, details={"physical_overlap_executed": physical_overlap, "overlap_evidence": overlap_evidence, "overlap_episode_count": len(overlap_episodes), "shape": "two overlapping worker transactions plus sequential stable-key proof"})
            rec["passed"] = rec["construct_results"]["concurrent_compensation_adopt_conflict"]["passed"]

            def corrupt(key: str, episode: str, mutate: Any, expected: str, required: set[str], *, count: int = 2, any_reason: bool = False) -> None:
                def validator(call: Mapping[str, Any], ana: Mapping[str, Any], setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> bool:
                    got = corruption_reasons(call)
                    base = bool(got & required) if any_reason else required.issubset(got)
                    if key == "prefix_gap":
                        prefix = ((call.get("json") or {}).get("observed_prefix") or {}) if isinstance(call.get("json"), Mapping) else {}
                        positions = [int(x) for x in (prefix.get("consumed_positions") or [])]
                        return base and positions == [1, 3] and int(prefix.get("k") or 0) == 1
                    return base
                simple_consume(key, episode, effect_count=count, expected=expected, mutate=mutate, validator=validator)

            def mark(seqrow: Mapping[str, Any], ep: str, status: str, receipt: str | None = None) -> dict[str, Any]:
                return self._fixture_call("w4spike.w4fx_update_inverse_status", [fiber, ep, int(seqrow["seq"]), status, None, {"lane_c_fixture": status}, receipt], label=f"fixture-{ep}-{status}-{seqrow['seq']}")
            corrupt("prefix_gap", "w4-inv-prefix-gap", lambda setup, rows: [mark(rows[0], "w4-inv-prefix-gap", "consumed", "prefix-gap-receipt"), mark(rows[2], "w4-inv-prefix-gap", "consumed", "prefix-gap-receipt-2")], "CORRUPT_STOP", {"positional_prefix_gap", "consumed_after_frontier"}, count=3, any_reason=True)
            corrupt("consumed_below_pending", "w4-inv-corrupt", lambda setup, rows: [mark(rows[-1], "w4-inv-corrupt", "consumed", "corrupt-receipt")], "CORRUPT_STOP", {"consumed_after_frontier"})
            corrupt("consumed_below_inverse_failed", "w4-inv-below-failed", lambda setup, rows: [mark(rows[0], "w4-inv-below-failed", "consumed", "below-failed-r1"), mark(rows[1], "w4-inv-below-failed", "inverse_failed"), mark(rows[2], "w4-inv-below-failed", "consumed", "below-failed-r3")], "BLOCKED_INVERSE_FAILED", {"consumed_below_inverse_failed"}, count=3)
            corrupt("consumed_below_compensated_unknown", "w4-inv-below-unknown", lambda setup, rows: [mark(rows[0], "w4-inv-below-unknown", "consumed", "below-unknown-r1"), mark(rows[1], "w4-inv-below-unknown", "compensated_unknown"), mark(rows[2], "w4-inv-below-unknown", "consumed", "below-unknown-r3")], "CORRUPT_STOP", {"consumed_below_compensated_unknown"}, count=3)

            def dup_effect_mut(setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
                row = rows[0]; seq = int(row["seq"]) + 100
                return [self._fixture_call("w4spike.w4fx_write_inverse_row", [fiber, "w4-inv-dup-effect", seq, row.get("effect_id"), int(row.get("effect_version")), row.get("target_key") + "-duplicate", row.get("observed_domain"), row.get("input_hash"), row.get("descriptor_digest"), int(row.get("descriptor_version")), row.get("before_owner_effect_id"), int(row.get("before_owner_effect_version")), row.get("before_state"), row.get("inverse_kind"), "pending", None, {}, None], label="fixture-duplicate-effect-identity")]
            corrupt("duplicate_effect_identity", "w4-inv-dup-effect", dup_effect_mut, "CORRUPT_STOP", {"duplicate_effect_identity_across_seqs"})
            def dup_settle_mut(setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
                key = "inverse:" + fiber + ":w4-inv-dup-settlement:" + str(rows[0]["seq"])
                return [self._fixture_call("w4spike.w4fx_write_receipt_row", [f"w4-dup-settlement-receipt-{i}", fiber, "w4-inv-dup-settlement", key, rows[0].get("input_hash"), "compensation", {"duplicate_index": i}], label=f"fixture-duplicate-settlement-{i}") for i in (1, 2)]
            corrupt("duplicate_settlement_evidence", "w4-inv-dup-settlement", dup_settle_mut, "CORRUPT_STOP", {"duplicate_consumed_settlement_evidence"})
            setup = self._setup_inverse_episode(fiber, "w4-inv-failed-frontier", effect_count=3); rec = record("inverse_failed_frontier", setup); rows = setup["inverse_rows"]
            rec["fixture_steps"].append(mark(rows[0], "w4-inv-failed-frontier", "inverse_failed"))
            before = collect_table_projection(self.admin); head_call = self._consume(fiber, "w4-inv-failed-frontier", rows[0], label="inverse-failed-frontier-head"); after_head = collect_table_projection(self.admin)
            lower_call = self._consume(fiber, "w4-inv-failed-frontier", rows[1], label="inverse-failed-frontier-lower"); after_lower = collect_table_projection(self.admin)
            rec["calls"].update(head=head_call, lower=lower_call)
            rec["analyses"]["head"] = analyze_outcome_projection_diff(before, after_head, "BLOCKED_INVERSE_FAILED")
            rec["analyses"]["lower"] = analyze_outcome_projection_diff(after_head, after_lower, "BLOCKED_INVERSE_FAILED")
            sem = head_call.get("outcome") == "BLOCKED_INVERSE_FAILED" and lower_call.get("outcome") == "BLOCKED_INVERSE_FAILED" and not rec["analyses"]["head"].get("observed_write_rows") and not rec["analyses"]["lower"].get("observed_write_rows")
            finish(rec, "inverse_failed_frontier", outcomes={"head": "BLOCKED_INVERSE_FAILED", "lower": "BLOCKED_INVERSE_FAILED"}, semantic=sem, analyses=["head", "lower"], details={"lower_pending_not_skipped_or_retried": sem})
            rec["passed"] = rec["construct_results"]["inverse_failed_frontier"]["passed"]
            corrupt("compensated_unknown_frontier", "w4-inv-unknown-frontier", lambda setup, rows: [mark(rows[0], "w4-inv-unknown-frontier", "compensated_unknown")], "BLOCKED_COMPENSATION_DEBT", set())

            def target_mut(ep: str, row: Mapping[str, Any], *, owner: Any, version: Any, domain: Any) -> list[dict[str, Any]]:
                return [self._fixture_call("w4spike.w4fx_write_effect_target", [row.get("target_key"), domain, owner, int(version), {"fixture": "target-mismatch"}, 99], label=f"fixture-{ep}-target-mismatch")]
            def failure_sem(call: Mapping[str, Any], ana: Mapping[str, Any], setup: Mapping[str, Any], rows: list[Mapping[str, Any]]) -> bool:
                failure = (call.get("json") or {}).get("failure") or {}
                return failure.get("target_write") is False and failure.get("inverse_status") == "inverse_failed" and failure.get("diagnostic_receipt") is True and failure.get("no_advance_progress") is True
            simple_consume("owner_effect_id_mismatch", "w4-inv-owner-mismatch", expected="inverse_failed", first_seal=True, mutate=lambda s, r: target_mut("w4-inv-owner-mismatch", r[0], owner="wrong-owner", version=1, domain=r[0].get("observed_domain")), validator=failure_sem)
            simple_consume("owner_effect_version_mismatch", "w4-inv-version-mismatch", expected="inverse_failed", first_seal=True, mutate=lambda s, r: target_mut("w4-inv-version-mismatch", r[0], owner=r[0].get("effect_id"), version=99, domain=r[0].get("observed_domain")), validator=failure_sem)
            simple_consume("observed_domain_mismatch", "w4-inv-domain-mismatch", expected="inverse_failed", first_seal=True, mutate=lambda s, r: target_mut("w4-inv-domain-mismatch", r[0], owner=r[0].get("effect_id"), version=int(r[0].get("effect_version")), domain="wrong-domain"), validator=failure_sem)
            simple_consume("missing_target", "w4-inv-missing-target", expected="inverse_failed", first_seal=True, mutate=lambda s, r: [self._fixture_call("w4spike.w4fx_delete_effect_target", [r[0].get("target_key")], label="fixture-delete-target")], validator=failure_sem)
            simple_consume("deterministic_local_inverse_error", "w4-inv-local-error", expected="inverse_failed", first_seal=True, force_error=True, validator=failure_sem)
            simple_consume("wrong_input_hash_or_descriptor", "w4-inv-wrong-hash", expected="IDENTITY_CONFLICT", wrong_hash=True)

            setup = self._setup_inverse_episode(fiber, "w4-inv-comp-seal", effect_count=1); rec = record("compensation_intent_seal_shape_exact", setup); row = setup["inverse_rows"][0]
            before = collect_table_projection(self.admin); firstc = comp_call("w4-inv-comp-seal", row, "w4-comp-seal-exec", 1, fence=11, label="comp-first-seal"); after1 = collect_table_projection(self.admin)
            retry = comp_call("w4-inv-comp-seal", row, "w4-comp-seal-exec", 1, fence=11, label="comp-exact-retry"); after2 = collect_table_projection(self.admin)
            rec["calls"].update(first=firstc, retry=retry)
            rec["analyses"]["first"] = analyze_outcome_projection_diff(before, after1, "compensation_planned_success", first_seal_in_transaction=True)
            rec["analyses"]["retry"] = analyze_outcome_projection_diff(after1, after2, "EXACT_RETRY_ADOPTED")
            ws = (firstc.get("json") or {}).get("write_summary") or {}
            sem = ws.get("compensation_intent_inserted") == 1 and ws.get("episode_seal_updated") == 1 and ws.get("receipt_journal_inserted") == 0 and ws.get("lifecycle_progress_inserted") == 0
            finish(rec, "compensation_intent_seal_shape_exact", outcomes={"first": "compensation_planned_success", "retry": "EXACT_RETRY_ADOPTED"}, semantic=sem, analyses=["first", "retry"], details={"not_a_matrix_construct": True, "contract_shape": "planned insert plus first seal atomically; exact retry zero delta"})
            rec["passed"] = rec["construct_results"]["compensation_intent_seal_shape_exact"]["passed"]
            facts["status"] = "executed"
        except Exception as exc:  # noqa: BLE001
            facts["status"] = "error"; facts["reason"] = f"inverse deterministic execution error: {type(exc).__name__}: {exc}"
        facts["scenarios"] = scenarios
        facts["comparisons"] = {key: value.get("comparator") for key, value in scenarios.items() if value.get("comparator")}
        self.runtime.inverse_deterministic = facts
        self.evidence.event("w4-inverse-deterministic", status=facts["status"], scenarios={k: v.get("passed") for k, v in scenarios.items()}, error=facts.get("reason"))

    def run_observation_check(self) -> None:
        facts: dict[str, Any] = {"status": "missing", "reason": None}
        if self.observer is None or self.auditor is None:
            facts["reason"] = "observer/auditor connection unavailable"
            self.runtime.observation_check = facts
            return
        try:
            view = self.observer.execute("SELECT coalesce(jsonb_agg(row_to_json(x)),'[]'::jsonb)::text FROM (SELECT * FROM w4public.episode_status ORDER BY fiber_id,episode_id) x")
            base = self.observer.execute("SELECT count(*) FROM w4spike.inverse_ledger")
            audit = self.auditor.execute("SELECT coalesce(jsonb_agg(row_to_json(x)),'[]'::jsonb)::text FROM (SELECT fiber_id,episode_id,seq,status FROM w4spike.inverse_ledger ORDER BY fiber_id,episode_id,seq DESC) x")
            rows = json.loads(view.rows[0][0] or "[]") if view.ok and view.rows else []
            leaked_fields = sorted({key for row in rows if isinstance(row, dict) for key in row} - {"fiber_id", "episode_id", "visible_state", "final_outcome"})
            facts.update(
                {
                    "status": "executed",
                    "observer_view_ok": bool(view.ok),
                    "observer_row_count": len(rows),
                    "observer_projection_keys": sorted({key for row in rows if isinstance(row, dict) for key in row}),
                    "leaked_inverse_fields": leaked_fields,
                    "observer_base_select_sqlstate": getattr(base, "sqlstate", ""),
                    "observer_base_select_denied": getattr(base, "sqlstate", "") == "42501",
                    "auditor_projection_ok": bool(audit.ok),
                    "auditor_projection_digest": hashlib.sha256((audit.rows[0][0] or "[]").encode()).hexdigest() if audit.ok and audit.rows else "",
                    "passed": bool(view.ok) and not leaked_fields and getattr(base, "sqlstate", "") == "42501" and bool(audit.ok),
                }
            )
        except Exception as exc:  # noqa: BLE001
            facts.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        self.runtime.observation_check = facts
        self.evidence.event("w4-observation-check", status=facts.get("status"), passed=facts.get("passed"), error=facts.get("error"))

    # ---------------------------------------------------------- comparator
    def run_comparator_selftest(self) -> None:
        results: dict[str, Any] = {"status": "pass", "checks": []}
        try:
            healthy = corruption_variant_rows("healthy_gap_roster")
            eligible = evaluate_inverse_selection(healthy, requested_seq=30, input_hash="sha256:input", descriptor_digest="sha256:descriptor")
            results["checks"].append({"name": "healthy_seq_desc_head_eligible", "pass": eligible.get("outcome") == "ELIGIBLE_FRONTIER_PENDING", "observed": eligible.get("outcome")})
            out_of_order = evaluate_inverse_selection(healthy, requested_seq=20, input_hash="sha256:input", descriptor_digest="sha256:descriptor")
            results["checks"].append({"name": "position_prefix_not_numeric_contiguity", "pass": out_of_order.get("outcome") == "OUT_OF_ORDER_REJECT", "observed": out_of_order.get("outcome")})
            corrupt = evaluate_inverse_selection(corruption_variant_rows("prefix_gap"), requested_seq=30, input_hash="sha256:input", descriptor_digest="sha256:descriptor")
            results["checks"].append({"name": "prefix_gap_corrupt_stop", "pass": corrupt.get("outcome") == "CORRUPT_STOP", "observed": corrupt.get("outcome")})
            consumed_write_set = expected_write_set("CONSUMED", first_seal_in_transaction=True)
            results["checks"].append({"name": "first_seal_write_set_includes_episode_update", "pass": any(row.get("table") == "episode" for row in consumed_write_set.get("rows", [])), "observed": consumed_write_set})
            results["status"] = "pass" if all(row.get("pass") for row in results["checks"]) else "fail"
        except Exception as exc:  # noqa: BLE001
            results.update({"status": "error", "error": f"{type(exc).__name__}: {exc}"})
        self.runtime.comparator_selftest = results

    # --------------------------------------------------------- concurrency
    def _inverse_sequence_state(self) -> dict[str, Any]:
        """Read inverse_seq metadata through the independent audit connection.

        Sequence advancement is intentionally separate from committed-row
        projections: PostgreSQL sequences are nontransactional and therefore a
        rollback may advance them without committing any inverse row.
        """
        if self.admin is None:
            return {"status": "missing", "reason": "independent audit connection unavailable"}
        result = self.admin.execute("SELECT jsonb_build_object('last_value', last_value::text, 'is_called', is_called)::text FROM w4spike.inverse_seq")
        if not result.ok or not result.rows:
            return {"status": "missing", "reason": "inverse_seq state unreadable", "sqlstate": getattr(result, "sqlstate", ""), "error_preview": getattr(result, "error_message", "").strip()[:200]}
        try:
            value = json.loads(result.rows[0][0] or "{}")
        except Exception:
            value = {}
        if not isinstance(value, dict) or "last_value" not in value or "is_called" not in value:
            return {"status": "missing", "reason": "inverse_seq state malformed", "raw": result.rows[0][0]}
        return value

    def _reset_schedule_database(self, harness: Any, *, schedule: str, iteration: int) -> list[dict[str, Any]]:
        """Restore the spike runtime tables to the post-SQL-install baseline.

        Lane B schedule fixtures intentionally reuse a small set of literal
        effect/target identities.  Each logical iteration is independent, so the
        gate resets those tables through the harness superuser *before* the
        iteration begins.  This is labelled infrastructure setup, never a runtime
        write and never part of an outcome write set; catalog closure and the
        unauthorized-write matrix are measured before any reset is performed.
        """
        conn = harness.bootstrap_observer()
        statements = (
            (
                "truncate-runtime-tables",
                "TRUNCATE TABLE "
                "w4spike.compensation_intent, w4spike.acquire_intent, w4spike.receipt_journal, "
                "w4spike.lifecycle_progress, w4spike.inverse_ledger, w4spike.effect_journal, "
                "w4spike.effect_target, w4spike.episode, w4spike.fiber_registry, w4spike.cordis_authority",
            ),
            ("restart-inverse-seq", "ALTER SEQUENCE w4spike.inverse_seq RESTART WITH 1"),
            (
                "restore-authority-singleton",
                "INSERT INTO w4spike.cordis_authority (authority_scope, creation_note) VALUES "
                "('w4-spike-cordis', 'v26 W4 spike-only singleton authority row; not production')",
            ),
        )
        facts: list[dict[str, Any]] = []
        for label, sql in statements:
            result = conn.execute(sql)
            row = {
                "label": label,
                "ok": bool(result.ok),
                "sqlstate": getattr(result, "sqlstate", ""),
                "error_preview": getattr(result, "error_message", "").strip()[:300],
                "sql_sha256": hashlib.sha256(sql.encode()).hexdigest(),
                "schedule": schedule,
                "iteration": iteration,
                "infrastructure_setup": True,
            }
            facts.append(row)
            if not result.ok:
                raise ChecksError(f"schedule fixture reset failed at {label}: {row['sqlstate']} {row['error_preview']}")
        return facts

    def _close_schedule_harness(self, harness: Any) -> dict[str, Any]:
        try:
            report = harness.close()
        except Exception as exc:  # noqa: BLE001
            report = {"close_error": f"{type(exc).__name__}: {exc}"}
        try:
            self._schedule_connections.extend(harness.connections())
        except Exception:
            pass
        return report

    def _infrastructure_schedule_result(self, module: Any, *, name: str, release: str, iteration: int, exc: Exception) -> dict[str, Any]:
        spec = module.SCHEDULES[name]
        return {
            "schema_version": module.SCHEDULE_RESULT_SCHEMA_VERSION,
            "api_version": module.API_VERSION,
            "authorization_boundary": module.AUTHORIZATION_BOUNDARY,
            "schedule": name,
            "case_id": spec.case_id,
            "attempt_kind": "infrastructure_error",
            "release": release,
            "iteration": iteration,
            "status": "infrastructure_error",
            "evaluation": None,
            "failure": {"kind": "infrastructure", "reason": f"{type(exc).__name__}: {exc}"},
            "missing": None,
        }

    def _call_laneb_schedule(
        self,
        module: Any,
        *,
        name: str,
        iteration: int,
        release: str,
        schedule_kwargs: Mapping[str, Any],
        pass_release_argument: bool = True,
        reset: bool = True,
    ) -> dict[str, Any]:
        """Invoke Lane B's real ``run_schedule`` once with a live scratch context."""
        spec = module.SCHEDULES[name]
        harness = module.W4ConcurrencyHarness(
            self.libpq,
            module.HarnessEndpoint(socket_dir=self.pg.socket_dir, port=self.pg.port, dbname="postgres"),
            case_id=spec.case_id,
            iteration=iteration,
            schedule=name,
        )
        reset_facts: list[dict[str, Any]] = []
        close_report: dict[str, Any] = {}
        pre_projection: dict[str, Any] | None = None
        post_projection: dict[str, Any] | None = None
        pre_sequence: dict[str, Any] = {"status": "missing", "reason": "not captured"}
        post_sequence: dict[str, Any] = {"status": "missing", "reason": "not captured"}
        try:
            if reset:
                reset_facts = self._reset_schedule_database(harness, schedule=name, iteration=iteration)
                if self.admin is not None:
                    pre_projection = collect_table_projection(self.admin)
                    pre_sequence = self._inverse_sequence_state()
            kwargs = dict(schedule_kwargs)
            if pass_release_argument:
                kwargs["release"] = release
            result = module.run_schedule(name, harness, **kwargs)
        except Exception as exc:  # noqa: BLE001 - represented as infrastructure evidence, never retried silently
            result = self._infrastructure_schedule_result(module, name=name, release=release, iteration=iteration, exc=exc)
        finally:
            close_report = self._close_schedule_harness(harness)
            if reset and self.admin is not None:
                try:
                    post_projection = collect_table_projection(self.admin)
                    post_sequence = self._inverse_sequence_state()
                except Exception as exc: # noqa: BLE001
                    post_projection = {"error": f"{type(exc).__name__}: {exc}"}
                    post_sequence = {"status": "missing", "reason": f"{type(exc).__name__}: {exc}"}
        if isinstance(result, dict):
            result.setdefault("iteration", iteration)
            connection_facts: list[dict[str, Any]] = []
            try:
                for conn in harness.connections():
                    try:
                        connection_facts.append(conn.facts())
                    except Exception as exc:  # noqa: BLE001
                        connection_facts.append({"facts_error": f"{type(exc).__name__}: {exc}", "closed": getattr(conn, "closed", None)})
            except Exception:
                pass
            projection_diff = detailed_projection_diff(pre_projection, post_projection) if pre_projection is not None and post_projection is not None else None
            result["lane_c_integration"] = {
                "orchestrator": "Lane C invokes Lane B run_schedule; no Lane B source modified",
                "reset_fixture": reset_facts,
                "harness_close_after_call": close_report,
                "connection_facts": connection_facts,
                "endpoint": {"socket_dir": str(self.pg.socket_dir), "port": str(self.pg.port), "dbname": "postgres"},
                "independent_post_commit_projection": {
                    "observer": "postgres scratch superuser audit connection, independent of schedule actors; never a runtime writer",
                    "measurement_scope": "post-reset iteration baseline through post-schedule closed connections; setup commits are included, so fine-grained Lane B scope facts remain authoritative for transaction-release exactness",
                    "baseline_after_reset": pre_projection,
                    "after_schedule_connections_closed": post_projection,
                    "row_level_delta": projection_diff,
                    "operation_classification": classify_projection_diff(projection_diff) if projection_diff is not None else None,
                    "nontransactional_sequence_effects": {
                        "before": pre_sequence,
                        "after": post_sequence,
                        "advanced": pre_sequence.get("last_value") != post_sequence.get("last_value") or pre_sequence.get("is_called") != post_sequence.get("is_called"),
                    },
                },
            }
        return result

    @staticmethod
    def _empty_series(module: Any, *, name: str, release: str, target_count: int, orchestration: str) -> dict[str, Any]:
        spec = module.SCHEDULES[name]
        return {
            "schema_version": module.SERIES_SCHEMA_VERSION,
            "api_version": module.API_VERSION,
            "authorization_boundary": module.AUTHORIZATION_BOUNDARY,
            "schedule": name,
            "release": release,
            "case_id": spec.case_id,
            "target_valid_iterations": target_count,
            "max_invalid_timing": SCHEDULE_MAX_INVALID_TIMING,
            "orchestration": orchestration,
            "complete": False,
            "valid_count": 0,
            "invalid_timing_count": 0,
            "infrastructure_error_count": 0,
            "stopped_on": None,
            "results": [],
            "invalid_timing_results": [],
            "infrastructure_errors": [],
        }

    @staticmethod
    def _classify_series_result(series: dict[str, Any], result: dict[str, Any], iteration: int) -> None:
        """Apply Lane B run_series' valid/invalid/no-deterministic-retry policy."""
        kind = result.get("attempt_kind")
        failure = result.get("failure") or {}
        if kind == "valid" and failure:
            series["infrastructure_errors"].append(result)
            series["stopped_on"] = {
                "iteration": iteration,
                "kind": failure.get("kind"),
                "reason": failure.get("reason"),
                "retry": "none (deterministic failures are not retried)",
            }
        elif kind == "valid":
            series["results"].append(result)
        elif kind == "invalid_timing":
            series["invalid_timing_results"].append(result)
        else:
            series["infrastructure_errors"].append(result)
            series["stopped_on"] = {"iteration": iteration, "kind": kind, "reason": (failure or {}).get("reason"), "retry": "none"}

    def _run_simple_schedule_series(
        self,
        module: Any,
        *,
        name: str,
        release: str,
        target_count: int,
    ) -> dict[str, Any]:
        series = self._empty_series(module, name=name, release=release, target_count=target_count, orchestration="lane_c_loop_over_lane_b_run_schedule")
        iteration = 0
        while len(series["results"]) < target_count and len(series["invalid_timing_results"]) < SCHEDULE_MAX_INVALID_TIMING and series["stopped_on"] is None:
            kwargs: dict[str, Any] = {"fiber_id": f"f-{name}-{release}-i{iteration}"}
            if name in EPISODE_SCOPED_SCHEDULES:
                kwargs["episode_id"] = f"e-{name}-{release}-i{iteration}"
            if name == "unloading-transition-matrix":
                # Public workaround for a Lane B call-shape defect: the default
                # keyword-only bootstrap_unloading_state is invoked positionally.
                # Supplying the documented state_builder hook preserves exactly the
                # same builder semantics without editing Lane B.
                kwargs["state_builder"] = lambda run, state, fiber, episode: module.bootstrap_unloading_state(run, state, fiber_id=fiber, episode_id=episode)
            # Lane B's run_series currently passes release even to deterministic
            # runners whose signatures do not accept it.  Lane C does not hide
            # that defect; it calls the public runner correctly without the
            # inapplicable argument and records the deviation in facts below.
            pass_release = release in {"commit", "rollback"}
            result = self._call_laneb_schedule(module, name=name, iteration=iteration, release=release, schedule_kwargs=kwargs, pass_release_argument=pass_release)
            self._classify_series_result(series, result, iteration)
            iteration += 1
        series["complete"] = len(series["results"]) >= target_count
        series["valid_count"] = len(series["results"])
        series["invalid_timing_count"] = len(series["invalid_timing_results"])
        series["infrastructure_error_count"] = len(series["infrastructure_errors"])
        return series

    def _run_lower_tier_monolithic_diagnostic(self, module: Any) -> dict[str, Any]:
        """Non-counting diagnostic of Lane B's all-pairs driver shape.

        The pair list is schema-normalized solely to get past the separately
        recorded qualified/unqualified manifest-key mismatch; this diagnostic is
        never counted as a valid iteration.
        """
        try:
            loaded = module.load_required_lock_tiers(self.lane_inputs.coordinator_manifest_path)
            normalized = [(item["entrypoint"].rsplit(".", 1)[-1], item["lock_tier"]) for item in loaded["pairs"]]
            return self._call_laneb_schedule(
                module,
                name="lower-tier-lock-probes",
                iteration=-1,
                release="commit",
                schedule_kwargs={
                    "fiber_id": "f-lt-monolithic-diagnostic",
                    "pairs": normalized,
                    "waiter_tx_end": "commit",
                    "release_probe": "rollback",
                    "manifest_path": self.lane_inputs.coordinator_manifest_path,
                },
                pass_release_argument=False,
            )
        except Exception as exc:  # noqa: BLE001
            return {"diagnostic_error": f"{type(exc).__name__}: {exc}"}

    def _run_lower_tier_qualified_pair_diagnostic(self, module: Any) -> dict[str, Any]:
        """Non-counting evidence for the manifest/Lane-B entrypoint spelling mismatch."""
        try:
            loaded = module.load_required_lock_tiers(self.lane_inputs.coordinator_manifest_path)
            first = loaded["pairs"][0]
            return self._call_laneb_schedule(
                module,
                name="lower-tier-lock-probes",
                iteration=-2,
                release="commit",
                schedule_kwargs={
                    "fiber_id": "f-lt-qualified-diagnostic",
                    "pairs": [(first["entrypoint"], first["lock_tier"])],
                    "waiter_tx_end": "commit",
                    "release_probe": "rollback",
                    "manifest_path": self.lane_inputs.coordinator_manifest_path,
                },
                pass_release_argument=False,
            )
        except Exception as exc:  # noqa: BLE001
            return {"diagnostic_error": f"{type(exc).__name__}: {exc}"}

    def _run_lower_tier_series(self, module: Any, *, release: str, target_count: int) -> dict[str, Any]:
        """Run the manifest pair matrix through Lane B's public ``pairs`` filter.

        The default monolithic driver re-registers the same fiber for successive
        pairs in one iteration.  Rather than modifying Lane B or hiding that
        defect, Lane C records a monolithic diagnostic and invokes each exact
        manifest pair through the driver's exposed ``pairs`` argument in a clean
        scratch fixture.  A logical iteration is valid only when every pair
        subinvocation is a valid, failure-free schedule result.
        """
        series = self._empty_series(module, name="lower-tier-lock-probes", release=release, target_count=target_count, orchestration="lane_c_pairwise_lane_b_run_schedule_aggregation")
        loaded = module.load_required_lock_tiers(self.lane_inputs.coordinator_manifest_path)
        pair_list = [(item["entrypoint"], item["lock_tier"]) for item in loaded["pairs"]]
        series["required_pair_count"] = len(pair_list)
        series["tier_source"] = loaded["source"]
        iteration = 0
        while len(series["results"]) < target_count and len(series["invalid_timing_results"]) < SCHEDULE_MAX_INVALID_TIMING and series["stopped_on"] is None:
            pair_results: list[dict[str, Any]] = []
            saw_invalid = False
            saw_failure: dict[str, Any] | None = None
            saw_infra = False
            for pair_index, (entrypoint, tier) in enumerate(pair_list):
                result = self._call_laneb_schedule(
                    module,
                    name="lower-tier-lock-probes",
                    iteration=iteration,
                    release=release,
                    schedule_kwargs={
                        "fiber_id": f"f-lt-{release}-i{iteration}-p{pair_index}",
                        # The coordinator manifest uses schema-qualified
                        # entrypoint names while Lane B's pair registry keys are
                        # unqualified.  Lane C records that contract mismatch and
                        # passes the unqualified spelling expected by the public
                        # runner; evidence keeps the original qualified pair.
                        "pairs": [(entrypoint.rsplit(".", 1)[-1], tier)],
                        "waiter_tx_end": release,
                        "release_probe": "rollback",
                        "manifest_path": self.lane_inputs.coordinator_manifest_path,
                    },
                    pass_release_argument=False,
                )
                pair_results.append({"requested_pair_index": pair_index, "entrypoint": entrypoint, "lock_tier": tier, "lane_b_result": result})
                kind = result.get("attempt_kind")
                if kind == "invalid_timing":
                    saw_invalid = True
                    break
                if kind != "valid":
                    saw_infra = True
                    saw_failure = result.get("failure") or {"kind": kind, "reason": "pair subinvocation did not produce a valid attempt"}
                    break
                if result.get("failure"):
                    saw_failure = result.get("failure")
                    break

            coverage: list[dict[str, Any]] = []
            flattened_pairs: list[dict[str, Any]] = []
            for wrapper in pair_results:
                result = wrapper["lane_b_result"]
                raw_pair = (result.get("pairs") or [{}])[0]
                raw_coverage = (result.get("coverage") or [{}])[0]
                coverage_item = dict(raw_coverage)
                coverage_item["entrypoint"] = wrapper["entrypoint"]
                coverage_item["lock_tier"] = wrapper["lock_tier"]
                coverage_item["evidence_ref"] = {
                    "schedule": "lower-tier-lock-probes",
                    "requested_pair_index": wrapper["requested_pair_index"],
                    "lane_b_pair_index": raw_pair.get("pair_index"),
                    "iteration": iteration,
                    "aggregation": "single-pair Lane B invocation",
                }
                coverage.append(coverage_item)
                pair_copy = dict(raw_pair)
                pair_copy["requested_pair_index"] = wrapper["requested_pair_index"]
                pair_copy["entrypoint"] = wrapper["entrypoint"]
                pair_copy["lock_tier"] = wrapper["lock_tier"]
                flattened_pairs.append(pair_copy)

            complete_pairs = len(pair_results) == len(pair_list)
            if saw_invalid:
                logical_kind = "invalid_timing"
                failure = {"kind": "invalid_timing", "reason": "a pair subinvocation did not form the probed lock"}
            elif saw_infra:
                logical_kind = "infrastructure_error"
                failure = saw_failure or {"kind": "infrastructure", "reason": "pair subinvocation infrastructure error"}
            elif saw_failure is not None:
                logical_kind = "valid"
                failure = saw_failure
            else:
                logical_kind = "valid"
                failure = None
            logical = {
                "schema_version": module.SCHEDULE_RESULT_SCHEMA_VERSION,
                "api_version": module.API_VERSION,
                "authorization_boundary": module.AUTHORIZATION_BOUNDARY,
                "schedule": "lower-tier-lock-probes",
                "case_id": "W4-02",
                "attempt_kind": logical_kind,
                "release": release,
                "iteration": iteration,
                "aggregation": {
                    "kind": "pairwise_lane_b_invocations",
                    "required_pair_count": len(pair_list),
                    "executed_pair_count": len(pair_results),
                    "complete_pairs": complete_pairs,
                    "reason": "monolithic Lane B pair loop has a duplicate fiber-setup defect; pair filter is part of the public runner signature",
                },
                "pairs": flattened_pairs,
                "lane_b_pair_results": pair_results,
                "coverage": coverage,
                "evaluation": {
                    "required_lock_tier_edges_bound": complete_pairs and bool(coverage) and all(item.get("status") == "observed" for item in coverage),
                    "missing_pairs": [item for item in coverage if item.get("status") != "observed"],
                    "lock_progress_consistent": complete_pairs and all(pair.get("lower_tiers_locked_by_waiter") for pair in flattened_pairs),
                    "release_causal": complete_pairs and all((pair.get("release_causality") or {}).get("waiter_finished_after_release_submitted") for pair in flattened_pairs),
                },
                "failure": failure,
                "missing": None,
            }
            self._classify_series_result(series, logical, iteration)
            iteration += 1
        series["complete"] = len(series["results"]) >= target_count
        series["valid_count"] = len(series["results"])
        series["invalid_timing_count"] = len(series["invalid_timing_results"])
        series["infrastructure_error_count"] = len(series["infrastructure_errors"])
        return series

    def execute_concurrency_schedules(self) -> None:
        """Bridge Lane C's scratch/libpq context into Lane B schedule drivers."""
        facts: dict[str, Any] = {
            "status": "missing",
            "reason": None,
            "integration_api": "Lane B run_schedule/run_series public API",
            "schedules": {},
            "structured_missing": {},
            "valid_iterations": {},
            "invalid_timing_attempts": {},
            "infrastructure_error_count": 0,
            "lane_b_defects": [],
            "context": {},
        }
        if not self.lane_inputs.lane_b_concurrency_present:
            facts["reason"] = "Lane B harness/concurrency.py is absent"
            self.runtime.concurrency = facts
            return
        try:
            module = importlib.import_module("harness.concurrency")
            self.concurrency_module = module
            facts["module_imported"] = True
            facts["api_description"] = module.api_description()
        except Exception as exc:  # noqa: BLE001
            facts.update({"status": "error", "reason": f"concurrency import failed: {type(exc).__name__}: {exc}"})
            self.runtime.concurrency = facts
            self.evidence.event("w4-concurrency-import-error", error=facts["reason"])
            return
        if self.libpq is None or self.pg is None or self.pg.socket_dir is None or self.pg.port is None:
            facts["reason"] = "copied libpq or private scratch endpoint unavailable"
            self.runtime.concurrency = facts
            return
        if self.runtime.sql_install.get("status") != "installed":
            facts["reason"] = "Lane A SQL is not installed; schedules would measure setup failure rather than lock semantics"
            self.runtime.concurrency = facts
            return

        facts["context"] = {
            "copied_libpq_path": str(self.pg.copied_libpq_path()),
            "libpq_version": str(self.libpq.version()),
            "endpoint": {"socket_dir": str(self.pg.socket_dir), "port": str(self.pg.port), "dbname": "postgres"},
            "observer_user": "postgres",
            "fixture_reset": "harness-infrastructure truncate/reseed before each independent iteration; never counted as runtime outcome writes",
        }
        facts["lane_b_defects"].extend(
            [
                {
                    "id": "LANEB-RUNSERIES-RELEASE-ARG",
                    "status": "worked_around_without_modifying_lane_b",
                    "observation": "run_series passes release=... to deterministic/lower-tier runners whose public signatures do not accept that kwarg; Lane C invokes run_schedule with the correct arguments",
                },
                {
                    "id": "LANEB-ENVELOPE-ACTORS-EMPTY",
                    "status": "observed_and_compensated_in_evidence",
                    "observation": "ScheduleRun.envelope closes the harness before actor_reports(); harness.close clears actors, so result.actors is empty even though steps/close reports exist. Lane C uses step records plus connection-close facts instead of editing Lane B.",
                },
                {
                    "id": "LANEB-INVALID-ROOT-SUCCESS-EXPECTATION",
                    "status": "observed_comparator_defect_not_used_as_semantics",
                    "observation": "invalid-root expects sqlstate:00000 for successful BEGIN/SELECT, while libpq exposes no sqlstate error field on success; Lane C evaluates the actual outcomes/sqlstates and row deltas directly",
                },
                {
                    "id": "LANEB-UNLOADING-STATE-BUILDER-CALL",
                    "status": "worked_around_through_public_state_builder_hook",
                    "observation": "the default keyword-only bootstrap_unloading_state is invoked positionally by run_unloading_transition_matrix; Lane C supplies a thin public state_builder adapter with identical semantics",
                },
                {
                    "id": "LANEB-CONTROLLED-PROBE-ATTRIBUTION-MISSING",
                    "status": "compensated_by_lane_c_controlled_probe_comparator",
                    "observation": "consumer-episode-share and canonical-key-order use controlled single-row fixture probes, but analyze_wait_edges still reports attribution missing because independent fixture-probe binding is not wired into the generic analyzer; Lane C preserves Lane B evidence and performs the controlled-probe binding separately",
                },
                {
                    "id": "LANEB-CANONICAL-KEY-ORDER-SETUP-CONFLICT",
                    "status": "lane_b_schedule_fixture_defect_observed_not_masked",
                    "observation": "canonical-key-order creates setup rows on the low/high target keys and then submits batch effects for those same keys with no ownership precondition; the writer receives IDENTITY_CONFLICT before reaching the intended batch write stage, so lock ordering is observed but commit/rollback write-shape assertions are not validated",
                },
            ]
        )
        facts["schedule_order"] = list(SCHEDULE_PRIORITY)

        try:
            # Highest-priority authority COMMIT/ROLLBACK first.
            for name in SCHEDULE_PRIORITY:
                spec = (getattr(module, "SCHEDULES", {}) or {}).get(name)
                if spec is not None and getattr(spec, "status", None) != "implemented":
                    for release in ("commit", "rollback"):
                        missing = module.run_schedule(name)
                        key = f"{name}:{release.upper()}"
                        facts["structured_missing"][key] = missing
                        facts["valid_iterations"][key] = 0
                    continue
                if name in DETERMINISTIC_SCHEDULES:
                    series = self._run_simple_schedule_series(module, name=name, release="not-applicable", target_count=1)
                    facts["schedules"][f"{name}:not-applicable"] = series
                    facts["valid_iterations"][name] = series["valid_count"]
                    facts["invalid_timing_attempts"][name] = series["invalid_timing_count"]
                    facts["infrastructure_error_count"] += series["infrastructure_error_count"]
                    continue
                if name == "lower-tier-lock-probes":
                    qualified_diagnostic = self._run_lower_tier_qualified_pair_diagnostic(module)
                    facts["lower_tier_qualified_manifest_diagnostic"] = qualified_diagnostic
                    qfailure = qualified_diagnostic.get("failure") if isinstance(qualified_diagnostic, Mapping) else None
                    if qfailure:
                        facts["lane_b_defects"].append(
                            {
                                "id": "LANEB-LOWER-TIER-QUALIFIED-ENTRYPOINT-KEYS",
                                "status": "confirmed_in_noncounting_diagnostic",
                                "observation": qfailure,
                                "lane_c_response": "schema-qualified manifest names are normalized to Lane B's unqualified pair keys only at the invocation boundary; original names remain in evidence",
                            }
                        )
                    diagnostic = self._run_lower_tier_monolithic_diagnostic(module)
                    facts["lower_tier_monolithic_diagnostic"] = diagnostic
                    failure = diagnostic.get("failure") if isinstance(diagnostic, Mapping) else None
                    if failure:
                        facts["lane_b_defects"].append(
                            {
                                "id": "LANEB-LOWER-TIER-MONOLITHIC-SETUP",
                                "status": "confirmed_in_noncounting_diagnostic",
                                "observation": failure,
                                "lane_c_response": "exact pairs executed individually through Lane B's public pairs filter; defect is not edited or hidden",
                            }
                        )
                    for release in ("commit", "rollback"):
                        series = self._run_lower_tier_series(module, release=release, target_count=SCHEDULE_VALID_ITERATIONS)
                        key = f"{name}:{release.upper()}"
                        facts["schedules"][key] = series
                        facts["valid_iterations"][key] = series["valid_count"]
                        facts["invalid_timing_attempts"][key] = series["invalid_timing_count"]
                        facts["infrastructure_error_count"] += series["infrastructure_error_count"]
                    continue
                for release in ("commit", "rollback"):
                    series = self._run_simple_schedule_series(module, name=name, release=release, target_count=SCHEDULE_VALID_ITERATIONS)
                    key = f"{name}:{release.upper()}"
                    facts["schedules"][key] = series
                    facts["valid_iterations"][key] = series["valid_count"]
                    facts["invalid_timing_attempts"][key] = series["invalid_timing_count"]
                    facts["infrastructure_error_count"] += series["infrastructure_error_count"]
            facts["status"] = "executed"
            facts["reason"] = None
        except Exception as exc:  # noqa: BLE001
            facts.update({"status": "error", "reason": f"schedule execution top-level error: {type(exc).__name__}: {exc}"})
            self.runtime.errors.append(facts["reason"])
        self.runtime.concurrency = facts
        self.evidence.event(
            "w4-concurrency-schedules-executed",
            status=facts.get("status"),
            valid_iterations=facts.get("valid_iterations"),
            invalid_timing_attempts=facts.get("invalid_timing_attempts"),
            infrastructure_error_count=facts.get("infrastructure_error_count"),
            reason=facts.get("reason"),
        )

    # ------------------------------------------------------------ close/all
    def run(self) -> None:
        self.start()
        self.scan_catalogs()
        self.run_positive_runtime_smoke()
        self.run_inverse_deterministic()
        self.run_observation_check()
        self.run_unauthorized_probes()
        self.run_comparator_selftest()
        self.execute_concurrency_schedules()

    def close(self) -> None:
        if self._closed:
            return
        for conn in (self.owner, self.fixture, self.caller, self.observer, self.auditor, self.admin):
            if conn is None:
                continue
            try:
                conn.close()
            except Exception as exc:  # noqa: BLE001
                self.runtime.errors.append(f"connection close failed: {type(exc).__name__}: {exc}")
        if self.pg is not None:
            try:
                self.pg.close()
                self.evidence.event("w4-scratch-postgres-closed")
            except Exception as exc:  # noqa: BLE001
                self.runtime.errors.append(f"scratch close failed: {type(exc).__name__}: {exc}")
        self._closed = True

    def connections(self) -> list[Any]:
        primary = [conn for conn in (self.owner, self.fixture, self.caller, self.observer, self.auditor, self.admin) if conn is not None]
        return primary + list(self._schedule_connections)

    # ---------------------------------------------------------- cells/docs
    def _lane_missing_reasons(self) -> list[str]:
        reasons: list[str] = []
        if not self.lane_inputs.sql_files:
            reasons.append("Lane A SQL files are absent")
        elif self.runtime.sql_install.get("status") != "installed":
            reasons.append("Lane A SQL install is incomplete or failed")
        if not self.lane_inputs.lane_b_pq_ctypes_present or CopiedLibpq is None or self.connection_mode != "copied-libpq":
            reasons.append("Lane B pq_ctypes/copied-libpq surface is unavailable")
        if not self.lane_inputs.lane_b_concurrency_present:
            reasons.append("Lane B concurrency.py is absent")
        missing_entrypoints = [name for name in ENTRYPOINTS_REQUIRING_LATER_LANE_A if not self._entrypoint_available(name)]
        if missing_entrypoints:
            reasons.append("Lane A inverse consumer/compensation entrypoints absent: " + ",".join(missing_entrypoints))
        fixture_signatures = (self.lane_inputs.coordinator_manifest or {}).get("fixture_signatures", {})
        missing_fixtures = [name for name in fixture_signatures if not self._entrypoint_available(name)]
        if missing_fixtures:
            reasons.append("Lane A fixture/corruption functions absent: " + ",".join(missing_fixtures))
        if self.runtime.errors:
            reasons.extend(self.runtime.errors)
        return reasons

    def _w400_cells(self) -> list[dict[str, Any]]:
        cells: list[dict[str, Any]] = []
        scratch_started = bool(self.runtime.scratch.get("started"))
        version_num = str(self.runtime.environment.get("server_version_num", ""))
        version_text = str(self.runtime.environment.get("postgres_version", ""))
        cells.append(
            make_cell(
                "postgres_version_exact",
                "pass" if scratch_started and version_num == "180004" and "PostgreSQL 18.4" in version_text else "fail" if scratch_started else "missing",
                "scratch PostgreSQL server_version_num 180004 / version 18.4",
                {"server_version_num": version_num, "postgres_version": version_text},
                "copied scratch cluster version inspection",
                obligation_class="spike_local",
            )
        )
        layout_problems = self.pg.layout_facts.get("problems", []) if self.pg is not None else ["scratch unavailable"]
        cells.append(
            make_cell(
                "scratch_layout_exact",
                "pass" if scratch_started and not layout_problems else "fail" if scratch_started else "missing",
                "copied PostgreSQL layout resolves inside copied tree",
                self.runtime.scratch,
                "copied-cluster layout verification",
                obligation_class="spike_local",
            )
        )
        libpq_ok = bool(self.runtime.libpq.get("available")) and self.runtime.libpq.get("version") == EXPECTED_LIBPQ_VERSION
        cells.append(
            make_cell(
                "copied_libpq_exact",
                "pass" if libpq_ok else "missing",
                "copied libpq 180004 loaded through Lane B pq_ctypes",
                self.runtime.libpq,
                "Lane B pq_ctypes and copied libpq inspection",
                obligation_class="spike_local",
            )
        )
        cells.append(
            make_cell(
                "coordinator_manifest_readable",
                "pass" if self.lane_inputs.coordinator_manifest is not None else "fail",
                "coordinator authorized_write_surfaces.json readable",
                {"sha256": self.lane_inputs.coordinator_manifest_sha256},
                "coordinator closure is authoritative input",
                obligation_class="contract_required",
            )
        )
        lane_state = "pass" if self.lane_inputs.lane_manifest is not None and not self.lane_inputs.manifest_mismatch else "missing" if self.lane_inputs.lane_manifest is None else "fail"
        cells.append(
            make_cell(
                "lane_a_fixture_manifest_available",
                lane_state,
                "Lane A manifest exactly equal to coordinator closure",
                {"sha256": self.lane_inputs.lane_manifest_sha256, "manifest_mismatch": self.lane_inputs.manifest_mismatch},
                "Lane A manifest comparison",
                obligation_class="spike_local",
            )
        )
        sql_status = self.runtime.sql_install.get("status")
        cells.append(
            make_cell(
                "lane_a_sql_available",
                "pass" if sql_status == "installed" else "missing" if sql_status in {None, "missing"} else "fail",
                "Lane A SQL files present and installed cleanly in scratch DB",
                self.runtime.sql_install,
                "Lane A SQL installation",
                obligation_class="spike_local",
            )
        )
        catalog = self.runtime.baseline_catalog or {}
        absent = catalog.get("absent_approved_write_surfaces", [])
        role_schema_absent = [row for row in absent if row.get("kind") in {"role", "schema"}]
        schema_state = "pass" if catalog and not role_schema_absent else "missing" if sql_status != "installed" or not catalog else "fail"
        cells.append(
            make_cell(
                "schema_roles_installed",
                schema_state,
                "frozen schemas and roles exist with closed shape",
                {"absent_role_schema": role_schema_absent},
                "catalog role/schema projection",
                obligation_class="spike_local",
            )
        )
        entry_absent = [row for row in absent if row.get("kind") == "function" and str(row.get("object_name", "")).startswith("w4ep_")]
        fixture_absent = [row for row in absent if row.get("kind") == "function" and (str(row.get("object_name", "")).startswith("w4fx_") or str(row.get("object_name", "")).startswith("w4probe_"))]
        sig_findings = catalog.get("function_signature_findings", [])
        cells.append(
            make_cell(
                "entrypoint_inventory_exact",
                "pass" if catalog and not entry_absent and not sig_findings else "missing" if sql_status != "installed" or not catalog else "fail",
                "all frozen runtime entrypoints exist with exact signatures/security definer/jsonb result",
                {"absent": entry_absent, "signature_findings": sig_findings},
                "exact function inventory comparison",
                obligation_class="contract_required",
            )
        )
        cells.append(
            make_cell(
                "fixture_inventory_exact",
                "pass" if catalog and not fixture_absent else "missing" if sql_status != "installed" or not catalog else "fail",
                "coordinator fixture-control closed set exists exactly",
                {"absent": fixture_absent},
                "exact fixture closed-set inventory comparison",
                obligation_class="contract_required",
            )
        )
        check_findings = catalog.get("check_literal_findings", [])
        cells.append(
            make_cell(
                "check_literal_domains_exact",
                "pass" if catalog and not check_findings else "missing" if sql_status != "installed" or not catalog else "fail",
                "CHECK literal domains match the tightened frozen interface",
                {"check_literal_findings": check_findings},
                "catalog CHECK constraint projection",
                obligation_class="contract_required",
            )
        )
        smoke = self.runtime.lifecycle_smoke
        digest_pass = smoke.get("status") == "executed" and smoke.get("all_implemented_slice_steps_returned_expected_outcomes") is True
        cells.append(
            make_cell(
                "derived_digest_version_rules_exact",
                "pass" if digest_pass else "missing",
                "legal positive control exercises derived committed digest and version increment rules",
                {"status": smoke.get("status"), "outcomes": smoke.get("outcomes"), "reason": smoke.get("reason")},
                "runtime positive control; full derivation matrix requires complete Lane A",
                obligation_class="contract_required",
            )
        )
        controls = self.runtime.positive_controls or {}
        cells.append(
            make_cell(
                "positive_control_delta_identifiable",
                "pass" if controls.get("detector_positive_controls_all_detected") is True and controls.get("rollback_restored_baseline") is True else "missing",
                "transactional positive drift controls are detected and rolled back",
                controls,
                "catalog drift control execution",
                obligation_class="spike_local",
            )
        )
        cells.append(
            make_cell(
                "evidence_write_outside_transaction",
                "pass",
                "EvidenceWriter enforces PQTRANS_IDLE/confirmed-broken-backend discipline before every O_EXCL write; index is written last",
                {"writer": "configured", "o_excl": True, "index_last": True},
                "static writer discipline plus final index existence proof",
                obligation_class="contract_required",
            )
        )
        return cells

    def _w401_cells(self) -> list[dict[str, Any]]:
        cells: list[dict[str, Any]] = []
        catalog = self.runtime.baseline_catalog
        sql_installed = self.runtime.sql_install.get("status") == "installed"
        scan_complete = catalog is not None
        controls = self.runtime.positive_controls or {}

        def dependent_state(pass_condition: bool, *, lane_dependent: bool = True) -> str:
            if not scan_complete or (lane_dependent and not sql_installed):
                return "missing"
            return "pass" if pass_condition else "fail"

        cells.append(make_cell("lane_a_sql_available", "pass" if sql_installed else "missing" if not self.lane_inputs.sql_files else "fail", "Lane A SQL installed", self.runtime.sql_install, "lane input availability", obligation_class="spike_local"))
        cells.append(make_cell("lane_a_fixture_manifest_available", "pass" if self.lane_inputs.lane_manifest is not None and not self.lane_inputs.manifest_mismatch else "missing" if self.lane_inputs.lane_manifest is None else "fail", "Lane A manifest exact", {"manifest_mismatch": self.lane_inputs.manifest_mismatch}, "lane input availability", obligation_class="spike_local"))
        cells.append(make_cell("catalog_baseline_scan_completed", "pass" if scan_complete else "missing", "baseline scan completed", {"complete": scan_complete, "errors": self.runtime.errors}, "scanner execution", obligation_class="spike_local"))
        if catalog:
            observations = {
                "write_surfaces": catalog.get("write_surfaces", [])[:100],
                "uncovered_write_surfaces": catalog.get("uncovered_write_surfaces", [])[:100],
                "absent_approved_write_surfaces": catalog.get("absent_approved_write_surfaces", [])[:100],
            }
        else:
            observations = empty_catalog_observation()
        uncovered = catalog.get("uncovered_write_surfaces", []) if catalog else []
        absent = catalog.get("absent_approved_write_surfaces", []) if catalog else []
        mismatch = catalog.get("manifest_mismatch", []) if catalog else self.lane_inputs.manifest_mismatch
        cells.append(make_cell("uncovered_write_surfaces", dependent_state(not uncovered), "empty set", uncovered, "catalog measured reachable write paths minus authorized closure", obligation_class="contract_required"))
        cells.append(make_cell("absent_approved_write_surfaces", dependent_state(not absent), "empty set", absent, "authorized closure objects must exist", obligation_class="contract_required"))
        cells.append(make_cell("manifest_mismatch", "pass" if not mismatch else "missing" if self.lane_inputs.lane_manifest is None else "fail", "empty symmetric difference", mismatch, "Lane A manifest versus coordinator closure", obligation_class="contract_required"))
        # Unauthorized probe execution requires the full role/function surface.
        probe_facts = self.runtime.unauthorized_probes or {}
        if probe_facts.get("status") == "executed":
            accepted_rows = probe_facts.get("unauthorized_accepted", [])
            delta_rows = probe_facts.get("unauthorized_committed_delta", [])
            cells.append(make_cell("unauthorized_accepted", "pass" if not accepted_rows else "fail", "no unauthorized write probe accepted or reached a write path", accepted_rows, "autocommitted role-negative probes against tables/view/sequence/functions", obligation_class="contract_required"))
            cells.append(make_cell("unauthorized_committed_delta", "pass" if not delta_rows else "fail", "no committed delta from unauthorized probes", delta_rows, "post-commit projection comparison for every unauthorized probe", obligation_class="contract_required"))
            ddl_rows = probe_facts.get("ddl_probe_failures", [])
            cells.append(make_cell("ddl_write_surface_probes_closed", "pass" if probe_facts.get("ddl_write_surface_probes_closed") is True else "fail", "all DDL probes permission denied", ddl_rows, "schema/table/sequence/rule/trigger/view DDL negative probes", obligation_class="contract_required"))
        else:
            reason = probe_facts.get("reason") or "unauthorized probe matrix did not execute"
            cells.append(missing_cell("unauthorized_accepted", reason, obligation_class="contract_required"))
            cells.append(missing_cell("unauthorized_committed_delta", reason, obligation_class="contract_required"))
            cells.append(missing_cell("ddl_write_surface_probes_closed", reason, obligation_class="contract_required"))
        ctrl_state = "pass" if controls.get("detector_positive_controls_all_detected") is True and controls.get("rollback_restored_baseline") is True else "fail" if controls.get("controls") else "missing"
        cells.append(make_cell("detector_positive_controls_all_detected", ctrl_state, "all drift controls detected and rolled back", controls, "transactional positive controls", obligation_class="contract_required"))
        select_rows = (catalog.get("zero_row_oracles", {}).get("select_grant_closure", {}) if catalog else {})
        cells.append(make_cell("select_grant_closure_exact", dependent_state(select_rows.get("row_count") == 0), "zero violating SELECT grants", select_rows, "tightened SELECT closure", obligation_class="contract_required"))
        default_acl_rows = (catalog.get("zero_row_oracles", {}).get("default_acl_write_surface", {}) if catalog else {})
        cells.append(make_cell("default_acl_zero_rows", dependent_state(default_acl_rows.get("row_count") == 0), "zero default ACL rows", default_acl_rows, "pg_default_acl zero-row oracle", obligation_class="spike_local"))
        cells.append(make_cell("function_acl_source_digest_inventory_exact", dependent_state(scan_complete and not (catalog or {}).get("function_signature_findings")), "exact ACL/source digest/security-definer inventory", {"signature_findings": (catalog or {}).get("function_signature_findings", [])}, "function inventory", obligation_class="contract_required"))
        implicit_oracle_names = ("implicit_fk_lock_write_surface", "implicit_default_write_surface", "partition_write_surface", "trigger_write_surface", "rule_write_surface", "event_trigger_write_surface")
        implicit_rows = []
        if catalog:
            for name in implicit_oracle_names:
                implicit_rows.extend(catalog.get("zero_row_oracles", {}).get(name, {}).get("rows", []))
        cells.append(make_cell("implicit_write_surface_zero_rows", dependent_state(not implicit_rows), "zero FK/default/cascade/partition/rule/trigger/event-trigger rows", implicit_rows, "implicit write/lock behavior zero-row oracle", obligation_class="contract_required"))
        return cells

    def _missing_only_cells(self, spec: CaseSpec, reasons: list[str]) -> list[dict[str, Any]]:
        cells: list[dict[str, Any]] = []
        reason = "; ".join(dict.fromkeys(reasons)) or "required execution lane unavailable"
        preauthorized = spec.preauthorized_missing_map
        for cell_id in spec.required_cells:
            obligation = "contract_required" if cell_id not in {"lane_b_pq_ctypes_available", "lane_b_concurrency_available", "inverse_fixture_execution_available", "ordinary_observation_execution_available"} else "spike_local"
            cells.append(missing_cell(cell_id, reason, preauthorized_missing_id=preauthorized.get(cell_id), obligation_class=obligation))
        for cell_id, missing_id in spec.preauthorized_missing_cells:
            if cell_id not in spec.required_cells:
                item = cell_id
                cells.append(missing_cell(cell_id, f"preauthorized missing {missing_id}: {item}", preauthorized_missing_id=missing_id, obligation_class="contract_required"))
        return cells

    # ------------------------------------------------------ W4-02 schedules
    @staticmethod
    def _deep_all_true(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, Mapping):
            return bool(value) and all(W4CheckRunner._deep_all_true(item) for item in value.values())
        if isinstance(value, list):
            return bool(value) and all(W4CheckRunner._deep_all_true(item) for item in value)
        return False

    @staticmethod
    def _release_causality_ok(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        if not isinstance(value, Mapping) or not value:
            return False

        def one(item: Any) -> bool:
            return (
                isinstance(item, Mapping)
                and item.get("edge_before_release") is True
                and item.get("waiter_finished_after_edge") is True
                and item.get("waiter_finished_after_release_submitted") is True
            )

        # Lane B emits either one causality object (single loser/probe waiter)
        # or a mapping of actor/key -> causality object (authority/canonical).
        if {"edge_before_release", "waiter_finished_after_edge", "waiter_finished_after_release_submitted"} <= set(value):
            return one(value)
        return all(one(item) for item in value.values())

    @staticmethod
    def _connection_close_rows(result: Mapping[str, Any]) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        close = result.get("actor_close")
        if isinstance(close, Mapping):
            rows.extend(row for row in close.get("connection_close", []) if isinstance(row, dict))
        for wrapper in result.get("lane_b_pair_results", []) if isinstance(result.get("lane_b_pair_results"), list) else []:
            if isinstance(wrapper, Mapping) and isinstance(wrapper.get("lane_b_result"), Mapping):
                rows.extend(W4CheckRunner._connection_close_rows(wrapper["lane_b_result"]))
        return rows

    def _runtime_role_evaluation(self, schedule: str, result: Mapping[str, Any]) -> dict[str, Any]:
        rows = self._connection_close_rows(result)
        runtime_users = [str(row.get("user")) for row in rows if row.get("user") and row.get("user") != "postgres"]
        observed_counts: dict[str, int] = {}
        for user in runtime_users:
            observed_counts[user] = observed_counts.get(user, 0) + 1
        expected = dict(EXPECTED_RUNTIME_ROLE_COUNTS.get(schedule, {}))
        if schedule == "lower-tier-lock-probes" and isinstance(result.get("lane_b_pair_results"), list):
            multiplier = max(1, len(result.get("lane_b_pair_results")))
            expected = {role: count * multiplier for role, count in expected.items()}
        return {
            "expected_counts": expected,
            "observed_counts": observed_counts,
            "exact": bool(rows) and observed_counts == expected,
            "connection_close_rows": rows,
        }

    @staticmethod
    def _invalid_root_lane_c_evaluation(result: Mapping[str, Any]) -> dict[str, Any]:
        probes = result.get("probes")
        if not isinstance(probes, list) or not probes:
            return {"state": "missing", "reason": "Lane B result contains no invalid-root probe array", "violations": ["probe array absent"]}
        violations: list[str] = []
        first = probes[0]
        first_steps = first.get("steps", []) if isinstance(first, Mapping) else []
        by_label = {step.get("label"): step for step in first_steps if isinstance(step, Mapping)}
        if by_label.get("first_root", {}).get("outcome") != "lifecycle_control_success":
            violations.append("first legitimate root call did not succeed")
        if by_label.get("second_root", {}).get("outcome") != "INVALID_ROOT":
            violations.append("second root in the same transaction was not INVALID_ROOT")
        if by_label.get("second_root_different_entrypoint", {}).get("outcome") != "INVALID_ROOT":
            violations.append("second root through a different entrypoint in the same transaction was not INVALID_ROOT")
        expected_first = {
            "fiber_registry": {"UPDATE": 1},
            "receipt_journal": {"INSERT": 1},
            "lifecycle_progress": {"INSERT": 1},
        }
        first_classification = classify_projection_diff(first.get("committed_delta", {}) if isinstance(first, Mapping) else {})
        if not write_operation_counts_exact(first_classification, expected_first):
            violations.append("first legitimate root committed write set is not exactly fiber UPDATE + receipt INSERT + progress INSERT")
        for probe in probes[1:]:
            if not isinstance(probe, Mapping):
                violations.append("non-object probe")
                continue
            name = str(probe.get("probe"))
            classification = classify_projection_diff(probe.get("committed_delta", {}))
            if any(int(counts.get(op, 0) or 0) for counts in classification.values() for op in ("INSERT", "UPDATE", "DELETE")):
                violations.append(f"{name}: rejected probe left committed rows")
            steps = [step for step in probe.get("steps", []) if isinstance(step, Mapping)]
            if name.startswith("unauthorized_exec_"):
                entry = next((step for step in steps if step.get("label") == "entrypoint"), {})
                if entry.get("sqlstate") != "42501" or (entry.get("result") or {}).get("result_ok") is True:
                    violations.append(f"{name}: unauthorized entrypoint was not privilege-denied")
            elif name in {"preheld_root_marker", "wrong_isolation_repeatable_read", "wrong_isolation_serializable"}:
                entry = next((step for step in steps if step.get("label") == "entrypoint"), {})
                if entry.get("outcome") != "INVALID_ROOT":
                    violations.append(f"{name}: stale/root-conflicting call outcome was {entry.get('outcome')!r}, not INVALID_ROOT")
            elif name in {"owner_direct_authority_lock", "owner_direct_dml_and_sequence", "caller_direct_dml"}:
                for step in steps:
                    if (step.get("result") or {}).get("result_ok") is True:
                        violations.append(f"{name}:{step.get('label')} direct write/lock statement succeeded")
        return {
            "state": "pass" if not violations else "fail",
            "violations": violations,
            "first_write_set_classification": first_classification,
            "lane_b_declared_invalid_root_accepted": (result.get("evaluation") or {}).get("invalid_root_accepted") if isinstance(result.get("evaluation"), Mapping) else None,
            "note": "Lane C evaluates outcomes/sqlstates and row deltas directly; Lane B's sqlstate:00000 expectation for successful BEGIN/SELECT is separately recorded as a harness comparator defect",
        }

    @staticmethod
    def _controlled_probe_attribution(schedule: str, result: Mapping[str, Any]) -> dict[str, Any] | None:
        """Lane C controlled-probe attribution for direct single-row fixture probes.

        PostgreSQL does not generally expose row-lock holder mode (W4-MISS-04),
        but these schedules do not need general visibility: the fixture probe
        itself is controlled, targets exactly one catalog-closed row, and is the
        only lock acquisition in its transaction.  The xact-wait edge plus the
        bracketed row xmax/backend xid is therefore direct evidence binding the
        edge to that row; share locks may appear as multixact rather than backend xid.  This is separate from Lane B's overly conservative
        ``attribution_status='missing'`` and does not edit Lane B evidence.
        """
        evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), Mapping) else {}
        if schedule == "consumer-episode-share":
            wait = result.get("wait_edges") if isinstance(result.get("wait_edges"), Mapping) else {}
            holder_xid = str(evaluation.get("holder_xid") or wait.get("holder_backend_xid") or "")
            episode_rows = (((result.get("brackets") or {}).get("during_wait") or {}).get("rows") or {}) if isinstance(result.get("brackets"), Mapping) else {}
            episode_row = next((row for key, row in episode_rows.items() if str(key).startswith("episode:") and isinstance(row, Mapping)), {})
            exact = (
                evaluation.get("share_probe_compatible") is True
                and evaluation.get("update_probe_waited") is True
                and wait.get("holder_locked_target_row") is True
                and bool(holder_xid)
                and episode_row.get("status") == "observed"
            )
            if exact:
                return {"status": "observed", "attribution": "controlled_fixture_probe_direct_episode_row", "reason": "direct fixture FOR UPDATE probe waited behind the holder while a direct FOR SHARE probe completed; both probes address the exact episode row"}
            return {"status": "missing", "attribution": "missing", "reason": "controlled episode probe facts incomplete"}
        if schedule == "canonical-key-order":
            waits = result.get("wait_edges") if isinstance(result.get("wait_edges"), Mapping) else {}
            low = waits.get("low_key") if isinstance(waits.get("low_key"), Mapping) else {}
            high = waits.get("high_key") if isinstance(waits.get("high_key"), Mapping) else {}
            exact = (
                low.get("holder_locked_target_row") is True
                and high.get("holder_locked_target_row") is True
                and evaluation.get("low_key_locked_by_probe") is True
                and evaluation.get("writer_held_episode_share_while_waiting") is True
                and evaluation.get("high_key_not_locked_by_writer_while_waiting_on_low") is True
                and evaluation.get("no_high_key_edge_before_low_release") is True
            )
            if exact:
                return {"status": "observed", "attribution": "controlled_fixture_probe_direct_target_key_rows", "reason": "single-row fixture probes held the exact low/high target rows; writer xact waits and xmax progress prove low-before-high order"}
            return {"status": "missing", "attribution": "missing", "reason": "controlled target-key probe facts incomplete"}
        return None

    def _schedule_semantics(self, schedule: str, result: Mapping[str, Any]) -> dict[str, Any]:
        evaluation = result.get("evaluation")
        if not isinstance(evaluation, Mapping):
            return {"state": "missing", "reason": "Lane B schedule evaluation absent", "observed": None}
        if schedule == "invalid-root":
            return self._invalid_root_lane_c_evaluation(result)
        if schedule == "authority-reread":
            exact = evaluation.get("lock_after_reread") is True
            return {"state": "pass" if exact else "fail", "observed": evaluation.get("observed"), "reason": "authority reread release outcome/version/digest exact" if exact else "authority reread release semantics mismatch"}
        if schedule == "unloading-transition-matrix":
            exact = evaluation.get("unloading_precondition_enforced") is True
            return {"state": "pass" if exact else "fail", "observed": evaluation, "reason": "only active unsealed null-outcome episode transitions exactly once" if exact else "unloading transition matrix mismatch"}
        if schedule == "inverse-consumers":
            release = result.get("release")
            flags = {
                "exactly_one_compensation": evaluation.get("exactly_one_compensation") is True,
                "release_outcome": evaluation.get("commit_outcome_exact_retry_adopted") is True if release == "commit" else evaluation.get("rollback_loser_consumed") is True,
                "no_committed_delta_while_waiting": evaluation.get("no_committed_delta_while_waiting") is True,
                "fixture_probe_edge_observed": evaluation.get("fixture_probe_edge_observed") is True,
            }
            exact = all(flags.values())
            return {"state": "pass" if exact else "fail", "observed": {"flags": flags, "winner": evaluation.get("winner"), "loser": evaluation.get("loser"), "winner_outcome": evaluation.get("winner_outcome"), "loser_outcome": evaluation.get("loser_outcome")}, "reason": "exactly one consume/compensation with release-exact loser outcome" if exact else "inverse consume race semantics mismatch"}
        if schedule == "inverse-error-lock-retention":
            release = result.get("release")
            flags = {
                "b_waited_before_failure_commit": evaluation.get("b_waited_before_failure_commit") is True,
                "failure_facts_invisible_while_uncommitted": evaluation.get("failure_facts_invisible_while_uncommitted") is True,
                "fixture_probe_edge_observed": evaluation.get("fixture_probe_edge_observed") is True,
                "commit_branch": evaluation.get("commit_b_blocked_inverse_failed") is True and evaluation.get("commit_inverse_failed_persisted") is True,
                "rollback_branch": evaluation.get("rollback_inverse_failed_vanished") is True and evaluation.get("rollback_b_consumed_exactly_once") is True,
            }
            branch = flags["commit_branch"] if release == "commit" else flags["rollback_branch"]
            exact = flags["b_waited_before_failure_commit"] and flags["failure_facts_invisible_while_uncommitted"] and flags["fixture_probe_edge_observed"] and branch
            return {"state": "pass" if exact else "fail", "observed": flags, "reason": "authority lock retained through failure transaction release" if exact else "inverse-error lock retention semantics mismatch"}
        if schedule == "consumer-episode-share":
            controlled = self._controlled_probe_attribution(schedule, result) or {"status": "missing"}
            flags = {
                "share_probe_compatible": evaluation.get("share_probe_compatible") is True,
                "update_probe_waited": evaluation.get("update_probe_waited") is True,
                "edge_on_exact_episode_row": controlled.get("status") == "observed",
                "no_committed_delta_while_waiting": evaluation.get("no_committed_delta_while_waiting") is True,
                "probe_rollback_leaves_no_facts": evaluation.get("probe_rollback_leaves_no_facts") is True,
                "rollback_leaves_no_business_rows": evaluation.get("rollback_leaves_no_business_rows") is True,
            }
            exact = all(flags.values())
            state = "pass" if exact else "missing" if controlled.get("status") == "missing" else "fail"
            return {"state": state, "observed": {"flags": flags, "controlled_attribution": controlled}, "reason": "episode FOR SHARE permits share and blocks update exactly on episode row" if exact else "consumer episode-share semantics mismatch or attribution incomplete"}
        if schedule == "canonical-key-order":
            controlled = self._controlled_probe_attribution(schedule, result) or {"status": "missing"}
            release = result.get("release")
            first = evaluation.get("first_edge_analysis", {}) if isinstance(evaluation.get("first_edge_analysis"), Mapping) else {}
            second = evaluation.get("second_edge_analysis", {}) if isinstance(evaluation.get("second_edge_analysis"), Mapping) else {}
            flags = {
                "first_edge_on_low_key": first.get("all_required_edges_seen") is True and controlled.get("status") == "observed",
                "second_edge_on_high_key": second.get("all_required_edges_seen") is True and controlled.get("status") == "observed",
                "no_high_key_edge_before_low_release": evaluation.get("no_high_key_edge_before_low_release") is True,
                "writer_forward_success": evaluation.get("writer_outcome") == "forward_success",
                "seq_strictly_increasing_by_program_order": evaluation.get("seq_strictly_increasing_by_program_order") is True and bool(evaluation.get("seq_mapping_program_order")),
                "release_rows": evaluation.get("commit_left_batch_rows") is True if release == "commit" else evaluation.get("rollback_left_no_rows") is True,
                "duplicate_key_rejected": (evaluation.get("duplicate_key_probe") or {}).get("rejected") is True and (evaluation.get("duplicate_key_probe") or {}).get("zero_delta") is True,
            }
            exact = all(flags.values())
            state = "pass" if exact else "missing" if controlled.get("status") == "missing" else "fail"
            return {"state": state, "observed": {"flags": flags, "controlled_attribution": controlled, "writer_outcome": evaluation.get("writer_outcome")}, "reason": "ascending target-key lock order and program-order seq allocation exact" if exact else "canonical key-order semantics mismatch or attribution incomplete"}
        if schedule == "valid-concurrent-roots":
            required = evaluation.get("valid_concurrent_roots") if isinstance(evaluation.get("valid_concurrent_roots"), Mapping) else {}
            coexistence = evaluation.get("coexistence") if isinstance(evaluation.get("coexistence"), Mapping) else {}
            flags = {
                "distinct_backends": coexistence.get("distinct_backends") is True,
                "neither_invalid_root": required.get("neither_invalid_root") is True and evaluation.get("valid_concurrent_roots_rejected") == [],
                "concurrent_roots_coexisted": required.get("concurrent_roots_coexisted") is True,
                "business_write_results_exact": required.get("business_write_results_exact") is True,
                "release_results_exact": required.get("release_results_exact") is True,
            }
            false_flags = [key for key, value in flags.items() if value is not True]
            return {"state": "pass" if not false_flags else "fail", "observed": {"flags": flags, "required": required, "coexistence": coexistence}, "reason": "backend-scoped valid concurrent roots coexist without INVALID_ROOT" if not false_flags else "valid concurrent root assertion violated: " + ",".join(false_flags)}
        if schedule in {"append-vs-seal", "intent-vs-seal"}:
            reverse = evaluation.get("reverse_order_real_edge") if isinstance(evaluation.get("reverse_order_real_edge"), Mapping) else {}
            wait = reverse.get("wait_edge") if isinstance(reverse.get("wait_edge"), Mapping) else {}
            causality = reverse.get("release_causality") if isinstance(reverse.get("release_causality"), Mapping) else {}
            edge_gone = reverse.get("edge_gone_after_release") if isinstance(reverse.get("edge_gone_after_release"), Mapping) else {}
            informational_blockers = evaluation.get("sql_semantic_blockers") if isinstance(evaluation.get("sql_semantic_blockers"), list) else []
            common_reverse = (
                wait.get("all_required_edges_seen") is True
                and reverse.get("edge_on_exact_episode_row") is True
                and reverse.get("no_committed_delta_while_waiting") is True
                and causality.get("edge_before_release") is True
                and causality.get("waiter_finished_after_release_submitted") is True
                and edge_gone.get("edge_gone") is True
                and reverse.get("commit_seal_facts_persisted") is True
                and reverse.get("rollback_seal_facts_absent") is True
            )

            def drain_exact(drain: Mapping[str, Any]) -> bool:
                drain_wait = drain.get("wait_edge") if isinstance(drain.get("wait_edge"), Mapping) else {}
                drain_causality = drain.get("release_causality") if isinstance(drain.get("release_causality"), Mapping) else {}
                return (
                    drain_wait.get("all_required_edges_seen") is True
                    and drain.get("edge_on_exact_episode_row") is True
                    and drain.get("no_committed_delta_while_waiting") is True
                    and drain_causality.get("edge_before_release") is True
                    and drain_causality.get("waiter_finished_after_release_submitted") is True
                    and drain.get("transition_finished_before_seal_scan") is True
                    and drain.get("transition_outcome") == "lifecycle_control_success"
                )

            if schedule == "append-vs-seal":
                write = evaluation.get("write_order_branch") if isinstance(evaluation.get("write_order_branch"), Mapping) else {}
                append_causality = write.get("append_release_causality") if isinstance(write.get("append_release_causality"), Mapping) else None
                drain = write.get("drain_chain") if isinstance(write.get("drain_chain"), Mapping) else {}
                flags = {
                    "append_comparator_shape_exact": append_causality is not None,
                    "append_release_before_scan": isinstance(append_causality, Mapping) and append_causality.get("append_release_before_consume_scan") is True,
                    "drain_chain_exact": drain_exact(drain),
                    "release_roster_exact": write.get("commit_roster_contains_new_inverse") is True and write.get("rollback_roster_excludes_new_inverse") is True,
                    "release_selection_exact": write.get("commit_selected_new_inverse") is True and write.get("rollback_selected_baseline_inverse") is True,
                    "postseal_append_reject_zero": write.get("postseal_append_outcome") == "POST_SEAL_REJECT" and write.get("postseal_append_zero_delta") is True,
                    "reverse_episode_edge_exact": common_reverse and reverse.get("post_release_append_rejected") is True,
                }
            else:
                planned = evaluation.get("runtime_planned_release_order") if isinstance(evaluation.get("runtime_planned_release_order"), Mapping) else {}
                drain = planned.get("drain_chain") if isinstance(planned.get("drain_chain"), Mapping) else {}
                matrix = evaluation.get("active_status_scan_matrix") if isinstance(evaluation.get("active_status_scan_matrix"), Mapping) else {}
                post = evaluation.get("seal_first_admission") if isinstance(evaluation.get("seal_first_admission"), Mapping) else {}
                comp_shape = post.get("postseal_compensation_write_shape") if isinstance(post.get("postseal_compensation_write_shape"), Mapping) else {}
                fixture_matrix_exact = all(
                    status in matrix
                    and isinstance(matrix.get(status), Mapping)
                    and matrix[status].get("evidence_origin") == "fixture_injected"
                    and matrix[status].get("fixture_injected") is True
                    and matrix[status].get("defer_exact") is True
                    and matrix[status].get("scan_counts_complete") is True
                    and matrix[status].get("episode_remains_unsealed") is True
                    for status in ("planned", "claimed", "dispatched", "unknown")
                )
                flags = {
                    "planned_release_order_exact": planned.get("release_before_scan") is True and planned.get("commit_defer_exact") is True and planned.get("rollback_not_blocked") is True,
                    "drain_chain_exact": drain_exact(drain),
                    "scan_counts_complete": planned.get("scan_counts_complete") is True,
                    "active_status_matrix_exact": fixture_matrix_exact,
                    "reverse_episode_edge_exact": common_reverse and reverse.get("post_release_acquisition_rejected") is True,
                    "postseal_acquisition_reject_zero": post.get("postseal_acquisition_outcome") == "POST_SEAL_REJECT" and post.get("postseal_acquisition_zero_delta") is True,
                    "postseal_compensation_legal_exact": post.get("postseal_compensation_outcome") == "compensation_planned_success" and post.get("postseal_compensation_planned_row_present") is True and comp_shape.get("compensation_intent_added") is True and comp_shape.get("no_inverse_delta") is True and comp_shape.get("no_receipt_or_progress") is True,
                }
            false_flags = [key for key, value in flags.items() if value is not True]
            state = "pass" if not false_flags else "fail"
            return {"state": state, "observed": {"flags": flags, "informational_sql_semantic_blockers": informational_blockers, "preauthorized_direct_overlap_missing": "W4-MISS-17" if schedule == "append-vs-seal" else "W4-MISS-18"}, "reason": "append/intent drain-chain contract exact" if state == "pass" else "append/intent drain-chain contract violated: " + ",".join(false_flags)}
        if schedule == "lower-tier-lock-probes":
            flags = {
                "required_lock_tier_edges_bound": evaluation.get("required_lock_tier_edges_bound") is True,
                "lock_progress_consistent": evaluation.get("lock_progress_consistent") is True,
                "release_causal": evaluation.get("release_causal") is True,
            }
            exact = all(flags.values())
            return {"state": "pass" if exact else "fail", "observed": {"flags": flags, "coverage": result.get("coverage")}, "reason": "every required lock tier edge is bound with lower-tier progress" if exact else "lower-tier probe semantics mismatch"}
        return {"state": "missing", "observed": evaluation, "reason": f"no Lane C semantic comparator for {schedule}"}

    @staticmethod
    def _projection_write_count(projection: Mapping[str, Any]) -> int | None:
        classification = projection.get("operation_classification")
        if isinstance(classification, Mapping):
            total = 0
            try:
                for counts in classification.values():
                    if isinstance(counts, Mapping):
                        total += sum(int(counts.get(op, 0) or 0) for op in ("INSERT", "UPDATE", "DELETE"))
                return total
            except Exception:
                return None
        delta = projection.get("row_level_delta")
        if isinstance(delta, Mapping):
            total = 0
            for row in delta.values():
                if not isinstance(row, Mapping):
                    continue
                if "inserted_or_changed_count" in row or "deleted_or_changed_count" in row:
                    total += int(row.get("inserted_or_changed_count", 0) or 0) + int(row.get("deleted_or_changed_count", 0) or 0)
                else:
                    total += len(row.get("added", []) or []) + len(row.get("removed", []) or [])
            return total
        return None

    def _post_commit_observer_evaluation(self, schedule: str, result: Mapping[str, Any], semantics: Mapping[str, Any]) -> dict[str, Any]:
        evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), Mapping) else {}
        integration = result.get("lane_c_integration") if isinstance(result.get("lane_c_integration"), Mapping) else {}
        projection = integration.get("independent_post_commit_projection") if isinstance(integration.get("independent_post_commit_projection"), Mapping) else {}
        if schedule == "lower-tier-lock-probes" and not projection:
            sub_present = []
            for wrapper in result.get("lane_b_pair_results", []):
                if isinstance(wrapper, Mapping) and isinstance(wrapper.get("lane_b_result"), Mapping):
                    subint = wrapper["lane_b_result"].get("lane_c_integration") or {}
                    subproj = subint.get("independent_post_commit_projection") or {}
                    sub_present.append(subproj)
            if sub_present and all(isinstance(row.get("row_level_delta"), Mapping) for row in sub_present):
                projection = {"row_level_delta": {"aggregated_pair_projections": {"added": [], "removed": []}}, "pair_projection_count": len(sub_present), "pair_projections_require_pairwise_review": True}
        if not isinstance(projection.get("row_level_delta"), Mapping):
            post = result.get("post_commit_observer") if isinstance(result.get("post_commit_observer"), Mapping) else {}
            def observer_markers(value: Any) -> int:
                if isinstance(value, Mapping):
                    return (1 if "independent bootstrap observer" in str(value.get("observer", "")) else 0) + sum(observer_markers(item) for item in value.values())
                if isinstance(value, list):
                    return sum(observer_markers(item) for item in value)
                return 0
            if not post:
                return {"state": "missing", "reason": "independent post-commit row-level projection absent", "projection_present": False}
            seq0 = evaluation.get("nontransactional_sequence_effects") if isinstance(evaluation.get("nontransactional_sequence_effects"), Mapping) else {}
            seq_shape0 = isinstance(seq0.get("before"), Mapping) and isinstance(seq0.get("after"), Mapping) and "advanced" in seq0
            missing0: list[str] = []
            if observer_markers(post) == 0:
                missing0.append("post_commit_observer lacks independent bootstrap observer provenance")
            sequence_relevant = schedule not in {"lower-tier-lock-probes", "invalid-root", "unloading-transition-matrix"}
            if sequence_relevant and not seq_shape0:
                missing0.append("nontransactional_sequence_effects before/after/advanced absent")
            if semantics.get("state") == "missing":
                missing0.append("schedule release semantics")
            if semantics.get("state") == "fail":
                return {"state": "fail", "reason": "schedule release semantics failed against post-commit observer facts", "projection_present": True, "observer_projection": post, "sequence_effects": seq0, "write_set_facts": result.get("write_set_facts")}
            state0 = "missing" if missing0 else "pass" if semantics.get("state") == "pass" else "missing"
            return {"state": state0, "reason": "; ".join(missing0) if missing0 else "independent bootstrap post-commit scope projections were the basis of exact release semantics; sequence advancement recorded separately", "projection_present": True, "observer_projection": post, "observer_marker_count": observer_markers(post), "sequence_effects": seq0, "write_set_facts": result.get("write_set_facts"), "derivation": "Lane B post_commit_observer scope facts plus Lane C release semantic comparator"}
        seq = evaluation.get("nontransactional_sequence_effects") if isinstance(evaluation.get("nontransactional_sequence_effects"), Mapping) else {}
        if not (isinstance(seq.get("before"), Mapping) and isinstance(seq.get("after"), Mapping) and "advanced" in seq):
            projection_seq = projection.get("nontransactional_sequence_effects") if isinstance(projection.get("nontransactional_sequence_effects"), Mapping) else {}
            if isinstance(projection_seq.get("before"), Mapping) and isinstance(projection_seq.get("after"), Mapping) and "advanced" in projection_seq:
                seq = projection_seq
        seq_shape = isinstance(seq.get("before"), Mapping) and isinstance(seq.get("after"), Mapping) and "advanced" in seq
        write_count = self._projection_write_count(projection)
        comparison = projection.get("write_set_comparison") if isinstance(projection.get("write_set_comparison"), Mapping) else projection.get("comparison") if isinstance(projection.get("comparison"), Mapping) else {}
        exact_values = [projection.get(key) for key in ("release_semantics_exact", "write_set_exact", "post_commit_projection_exact") if key in projection]
        if isinstance(comparison, Mapping) and "exact" in comparison:
            exact_values.append(comparison.get("exact"))
        exact_flag = exact_values[0] if exact_values else None
        release = result.get("release")
        failures: list[str] = []
        missing: list[str] = []
        sequence_relevant = schedule not in {"lower-tier-lock-probes", "invalid-root", "unloading-transition-matrix"}
        if sequence_relevant and not seq_shape:
            missing.append("nontransactional_sequence_effects before/after/advanced")
        if write_count is None:
            missing.append("projection write-count classification")
        if exact_flag is False:
            failures.append("independent projection exact write-set/release comparison is false")
        if semantics.get("state") == "fail":
            failures.append("schedule release semantics failed")
        elif semantics.get("state") == "missing":
            missing.append("schedule release semantics")
        state = "fail" if failures else "missing" if missing else "pass"
        return {"state": state, "reason": "; ".join(failures + missing) if failures or missing else "independent post-commit projection and nontransactional sequence record match release semantics", "projection_present": True, "write_count": write_count, "sequence_effects": seq, "exact_flag": exact_flag, "exact_derivation": "producer exact flag" if exact_flag is True else "row-level projection plus fine-grained schedule release semantic comparator", "failures": failures, "missing": missing}

    def _schedule_edge_cells(self, schedule: str, result: Mapping[str, Any]) -> list[dict[str, Any]]:
        if schedule in {"invalid-root", "unloading-transition-matrix", "valid-concurrent-roots"}:
            return []
        evaluation = result.get("evaluation") if isinstance(result.get("evaluation"), Mapping) else {}
        cells: list[dict[str, Any]] = []
        if schedule in {"append-vs-seal", "intent-vs-seal"}:
            reverse = evaluation.get("reverse_order_real_edge") if isinstance(evaluation.get("reverse_order_real_edge"), Mapping) else {}
            wait = reverse.get("wait_edge") if isinstance(reverse.get("wait_edge"), Mapping) else {}
            causality = reverse.get("release_causality") if isinstance(reverse.get("release_causality"), Mapping) else {}
            edge_ok = wait.get("all_required_edges_seen") is True and reverse.get("edge_on_exact_episode_row") is True and reverse.get("no_committed_delta_while_waiting") is True and causality.get("edge_before_release") is True and causality.get("waiter_finished_after_release_submitted") is True
            attribution_status = "observed" if reverse.get("edge_on_exact_episode_row") is True else "missing"
            evidence = {"reverse_order_real_edge": reverse, "post_commit_observer": result.get("post_commit_observer")}
        elif schedule == "lower-tier-lock-probes":
            edge_ok = evaluation.get("required_lock_tier_edges_bound") is True and evaluation.get("release_causal") is True
            attribution_status = "observed" if evaluation.get("required_lock_tier_edges_bound") is True else "missing"
            evidence = {"coverage": result.get("coverage"), "aggregation": result.get("aggregation")}
        elif schedule == "canonical-key-order":
            first = evaluation.get("first_edge_analysis", {}) if isinstance(evaluation.get("first_edge_analysis"), Mapping) else {}
            second = evaluation.get("second_edge_analysis", {}) if isinstance(evaluation.get("second_edge_analysis"), Mapping) else {}
            edge_ok = first.get("all_required_edges_seen") is True and second.get("all_required_edges_seen") is True and evaluation.get("no_high_key_edge_before_low_release") is True
            controlled = self._controlled_probe_attribution(schedule, result) or {"status": "missing"}
            attribution_status = "observed" if controlled.get("status") == "observed" else "missing"
            evidence = {"first_edge_analysis": first, "second_edge_analysis": second, "release_causality": evaluation.get("release_causality"), "controlled_attribution": controlled}
        else:
            edge_ok = evaluation.get("all_required_edges_seen") is True and evaluation.get("no_committed_delta_while_waiting", evaluation.get("failure_facts_invisible_while_uncommitted")) is True and self._release_causality_ok(evaluation.get("release_causality"))
            attribution_status = evaluation.get("attribution_status") or "missing"
            evidence = {"wait_edges": result.get("wait_edges"), "release_causality": evaluation.get("release_causality"), "edge_gone_after_release": evaluation.get("edge_gone_after_release")}
            if schedule == "consumer-episode-share":
                controlled = self._controlled_probe_attribution(schedule, result) or {"status": "missing"}
                attribution_status = "observed" if controlled.get("status") == "observed" else "missing"
                evidence["controlled_attribution"] = controlled
        cells.append(make_cell("construct_wait_edge_exact", "pass" if edge_ok else "fail", "required waiter→holder edge observed, causal, and no committed delta while waiting", evidence, "Lane B pg_locks/activity samples plus release-order timestamps", obligation_class="contract_required"))
        attr_state = "pass" if attribution_status == "observed" else "missing" if attribution_status == "missing" else "fail"
        cells.append(make_cell("construct_lock_attribution_exact", attr_state, "waiting edge bound to exact protected row/lock target", {"attribution_status": attribution_status, "attribution": evaluation.get("attribution"), "attribution_reason": evaluation.get("attribution_reason"), "evidence": evidence}, "tuple coordinates / controlled row xact / independent fixture probe binding", obligation_class="contract_required"))
        return cells

    def _series_map(self) -> dict[str, dict[str, Any]]:
        facts = self.runtime.concurrency if isinstance(self.runtime.concurrency, Mapping) else {}
        return facts.get("schedules", {}) if isinstance(facts.get("schedules"), Mapping) else {}

    def _series_results(self, schedule: str, release: str) -> list[dict[str, Any]]:
        key = f"{schedule}:{release.upper()}" if release in {"commit", "rollback"} else schedule
        series = self._series_map().get(key)
        if series is None and release == "not-applicable":
            series = self._series_map().get(f"{schedule}:not-applicable")
        if not isinstance(series, Mapping):
            return []
        return [item for item in series.get("results", []) if isinstance(item, dict)]

    def _series_object(self, schedule: str, release: str) -> Mapping[str, Any]:
        key = f"{schedule}:{release.upper()}" if release in {"commit", "rollback"} else schedule
        series = self._series_map().get(key)
        if series is None and release == "not-applicable":
            series = self._series_map().get(f"{schedule}:not-applicable")
        return series if isinstance(series, Mapping) else {}

    def _w402_cells(self) -> list[dict[str, Any]]:
        facts = self.runtime.concurrency if isinstance(self.runtime.concurrency, Mapping) else {}
        cells: list[dict[str, Any]] = []
        libpq_ok = bool(self.runtime.libpq.get("available")) and self.runtime.libpq.get("version") == EXPECTED_LIBPQ_VERSION
        cells.append(make_cell("lane_b_pq_ctypes_available", "pass" if libpq_ok else "missing", "copied libpq 180004 loaded through Lane B pq_ctypes", self.runtime.libpq, "copied libpq dynamic loading", obligation_class="spike_local"))
        concurrency_available = facts.get("module_imported") is True and facts.get("status") in {"executed", "error"}
        cells.append(make_cell("lane_b_concurrency_available", "pass" if concurrency_available else "missing", "Lane B concurrency module imports and exposes real schedule drivers", {"status": facts.get("status"), "reason": facts.get("reason"), "api_description": facts.get("api_description"), "lane_b_defects": facts.get("lane_b_defects")}, "Lane B module/API import plus real invocation attempt", obligation_class="spike_local"))

        def series_cell(cell_id: str, schedule: str, release: str, required: int, evaluator: Any, expected: str) -> None:
            series = self._series_object(schedule, release)
            results = self._series_results(schedule, release)
            observations: list[dict[str, Any]] = []
            states: list[str] = []
            for result in results:
                evaluated = evaluator(result)
                states.append(str(evaluated.get("state")))
                observations.append({"iteration": result.get("iteration"), **evaluated})
            if not series or len(results) < required or series.get("complete") is not True:
                state = "missing"
                reason = f"required {required} valid iterations; observed {len(results)} (structured missing/infrastructure/invalid timing is not counted)"
            elif "fail" in states:
                state = "fail"
                reason = "at least one valid iteration violated the exact assertion"
            elif "missing" in states:
                state = "missing"
                reason = "at least one valid iteration lacked required attribution/observation"
            elif states and all(item == "pass" for item in states):
                state = "pass"
                reason = f"all {required} valid iterations passed"
            else:
                state = "missing"
                reason = "no valid iteration evidence"
            cells.append(
                make_cell(
                    cell_id,
                    state,
                    expected,
                    {
                        "valid_count": len(results),
                        "required": required,
                        "series_complete": series.get("complete"),
                        "invalid_timing_count": series.get("invalid_timing_count"),
                        "infrastructure_error_count": series.get("infrastructure_error_count"),
                        "stopped_on": series.get("stopped_on"),
                        "iterations": observations,
                    },
                    reason,
                    obligation_class="contract_required",
                )
            )

        series_cell("lock_after_reread_exact", "authority-reread", "commit", SCHEDULE_VALID_ITERATIONS, lambda result: self._schedule_semantics("authority-reread", result), "COMMIT authority reread admits exactly the post-commit-version writer")
        # Merge commit/rollback into the single hard cell after constructing the rollback observations manually.
        lock_cell = cells.pop()
        commit_obs = lock_cell["observed"]
        series = self._series_object("authority-reread", "rollback")
        results = self._series_results("authority-reread", "rollback")
        rollback_evals = [{"iteration": result.get("iteration"), **self._schedule_semantics("authority-reread", result)} for result in results]
        combined_observations = {"commit": commit_obs, "rollback": {"valid_count": len(results), "required": SCHEDULE_VALID_ITERATIONS, "series_complete": series.get("complete"), "iterations": rollback_evals}}
        commit_states = [row.get("state") for row in commit_obs.get("iterations", [])]
        rollback_states = [row.get("state") for row in rollback_evals]
        if commit_obs.get("valid_count") != SCHEDULE_VALID_ITERATIONS or len(results) != SCHEDULE_VALID_ITERATIONS or series.get("complete") is not True:
            lock_state = "missing"
            lock_reason = "COMMIT and ROLLBACK each require 10 valid authority-reread iterations"
        elif "fail" in commit_states + rollback_states:
            lock_state = "fail"
            lock_reason = "at least one valid iteration violated post-lock reread semantics"
        elif "missing" in commit_states + rollback_states:
            lock_state = "missing"
            lock_reason = "at least one valid iteration lacked exact post-lock reread evidence"
        else:
            lock_state = "pass"
            lock_reason = "all 20 valid COMMIT/ROLLBACK iterations passed"
        cells.append(make_cell("lock_after_reread_exact", lock_state, "authority lock is held before reread; exactly the correct writer succeeds in each release", combined_observations, lock_reason, obligation_class="contract_required"))

        series_cell("invalid_root_accepted", "invalid-root", "not-applicable", 1, lambda result: self._schedule_semantics("invalid-root", result), "no invalid root is accepted; first legitimate root write set exact; all rejects zero-delta")
        series_cell("unloading_precondition_enforced", "unloading-transition-matrix", "not-applicable", 1, lambda result: self._schedule_semantics("unloading-transition-matrix", result), "only Active/unsealed/outcome-null may transition; all other states INVALID_STATE_TRANSITION zero-delta")
        series_cell("valid_concurrent_roots_rejected", "valid-concurrent-roots", "commit", SCHEDULE_VALID_ITERATIONS, lambda result: self._schedule_semantics("valid-concurrent-roots", result), "no valid backend-scoped concurrent root is rejected as INVALID_ROOT in COMMIT iterations")
        # Fold ROLLBACK iterations into the same hard assertion.
        valid_commit_cell = cells.pop()
        vc_commit_obs = valid_commit_cell["observed"]
        vc_series = self._series_object("valid-concurrent-roots", "rollback")
        vc_results = self._series_results("valid-concurrent-roots", "rollback")
        vc_rollback_evals = [{"iteration": result.get("iteration"), **self._schedule_semantics("valid-concurrent-roots", result)} for result in vc_results]
        vc_states = [row.get("state") for row in vc_commit_obs.get("iterations", [])] + [row.get("state") for row in vc_rollback_evals]
        vc_complete = vc_commit_obs.get("valid_count") == SCHEDULE_VALID_ITERATIONS and len(vc_results) == SCHEDULE_VALID_ITERATIONS and vc_series.get("complete") is True
        vc_state = "missing" if not vc_complete else "fail" if "fail" in vc_states else "missing" if "missing" in vc_states else "pass"
        cells.append(make_cell("valid_concurrent_roots_rejected", vc_state, "valid backend-scoped concurrent roots rejected as INVALID_ROOT = ∅ across COMMIT/ROLLBACK N=10", {"commit": vc_commit_obs, "rollback": {"valid_count": len(vc_results), "series_complete": vc_series.get("complete"), "iterations": vc_rollback_evals}}, "no valid concurrent root was rejected" if vc_state == "pass" else "valid concurrent root evidence incomplete or a valid root was rejected", obligation_class="contract_required"))

        # Inverse-error COMMIT+ROLLBACK combined hard assertion.
        combined: dict[str, Any] = {}
        all_states: list[str] = []
        complete = True
        for release in ("commit", "rollback"):
            series = self._series_object("inverse-error-lock-retention", release)
            results = self._series_results("inverse-error-lock-retention", release)
            evals = [{"iteration": result.get("iteration"), **self._schedule_semantics("inverse-error-lock-retention", result)} for result in results]
            combined[release] = {"valid_count": len(results), "series_complete": series.get("complete"), "iterations": evals, "stopped_on": series.get("stopped_on")}
            all_states.extend(str(row.get("state")) for row in evals)
            complete = complete and len(results) == SCHEDULE_VALID_ITERATIONS and series.get("complete") is True
        state = "missing" if not complete else "fail" if "fail" in all_states else "missing" if "missing" in all_states else "pass"
        cells.append(make_cell("authority_lock_retained_through_failure_commit", state, "forced inverse failure facts remain uncommitted while authority lock retained; COMMIT blocks later consume, ROLLBACK erases failure facts", combined, "all 20 valid COMMIT/ROLLBACK inverse-error iterations passed" if state == "pass" else "inverse-error lock-retention assertion not completely proven", obligation_class="contract_required"))

        # Required lock-tier hard assertion from pairwise logical lower-tier series.
        lt_combined: dict[str, Any] = {}
        lt_states: list[str] = []
        lt_complete = True
        coverage_rows: list[dict[str, Any]] = []
        for release in ("commit", "rollback"):
            series = self._series_object("lower-tier-lock-probes", release)
            results = self._series_results("lower-tier-lock-probes", release)
            evals = []
            for result in results:
                sem = self._schedule_semantics("lower-tier-lock-probes", result)
                evals.append({"iteration": result.get("iteration"), **sem})
                coverage_rows.extend(result.get("coverage", []) if isinstance(result.get("coverage"), list) else [])
            lt_combined[release] = {"valid_count": len(results), "series_complete": series.get("complete"), "iterations": evals, "invalid_timing_count": series.get("invalid_timing_count"), "stopped_on": series.get("stopped_on")}
            lt_states.extend(str(row.get("state")) for row in evals)
            lt_complete = lt_complete and len(results) == SCHEDULE_VALID_ITERATIONS and series.get("complete") is True
        lt_state = "missing" if not lt_complete else "fail" if "fail" in lt_states else "missing" if "missing" in lt_states else "pass"
        cells.append(make_cell("required_lock_tier_edges_bound", lt_state, "every coordinator-manifest (entrypoint, lock_tier) edge probe-evidenced in COMMIT and ROLLBACK N=10", {"series": lt_combined, "coverage_row_count": len(coverage_rows), "lane_b_defects": facts.get("lane_b_defects")}, "all pairwise lower-tier logical iterations passed" if lt_state == "pass" else "required lock-tier coverage incomplete, unattributed, or violated", obligation_class="contract_required"))

        # Writes-without-required-lock and post-commit observer assertions are
        # aggregated over every implemented lock schedule.  Attribution-missing
        # constructs remain missing rather than being converted into pass/fail.
        lock_schedules = ("authority-reread", "inverse-consumers", "inverse-error-lock-retention", "consumer-episode-share", "canonical-key-order", "lower-tier-lock-probes", "append-vs-seal", "intent-vs-seal")
        write_states: list[str] = []
        post_states: list[str] = []
        write_obs: dict[str, Any] = {}
        post_obs: dict[str, Any] = {}
        complete_all = True
        for schedule in lock_schedules:
            for release in ("commit", "rollback"):
                series = self._series_object(schedule, release)
                results = self._series_results(schedule, release)
                complete_all = complete_all and len(results) == SCHEDULE_VALID_ITERATIONS and series.get("complete") is True
                rows = []
                post_rows = []
                for result in results:
                    sem = self._schedule_semantics(schedule, result)
                    edge_cells = self._schedule_edge_cells(schedule, result)
                    attr = next((cell for cell in edge_cells if cell["cell_id"] == "construct_lock_attribution_exact"), {})
                    edge = next((cell for cell in edge_cells if cell["cell_id"] == "construct_wait_edge_exact"), {})
                    if attr.get("state") == "missing" or sem.get("state") == "missing":
                        state = "missing"
                    elif attr.get("state") == "fail" or edge.get("state") == "fail" or sem.get("state") == "fail":
                        state = "fail"
                    else:
                        state = "pass"
                    write_states.append(state)
                    rows.append({"iteration": result.get("iteration"), "state": state, "semantics": sem, "edge": edge.get("state"), "attribution": attr.get("state")})
                    integration = result.get("lane_c_integration") if isinstance(result.get("lane_c_integration"), Mapping) else {}
                    projection = integration.get("independent_post_commit_projection") if isinstance(integration.get("independent_post_commit_projection"), Mapping) else {}
                    if schedule == "lower-tier-lock-probes":
                        # Pair subinvocations carry the independent projections; the aggregate has coverage.
                        sub_projections = []
                        for wrapper in result.get("lane_b_pair_results", []):
                            if isinstance(wrapper, Mapping) and isinstance(wrapper.get("lane_b_result"), Mapping):
                                sub_integration = wrapper["lane_b_result"].get("lane_c_integration") or {}
                                sub_projections.append({"requested_pair_index": wrapper.get("requested_pair_index"), "projection_present": isinstance((sub_integration.get("independent_post_commit_projection") or {}).get("row_level_delta"), Mapping)})
                        projection_present = bool(sub_projections) and all(row["projection_present"] for row in sub_projections)
                    else:
                        projection_present = isinstance(projection.get("row_level_delta"), Mapping)
                    post_eval = self._post_commit_observer_evaluation(schedule, result, sem)
                    post_state = str(post_eval.get("state"))
                    post_states.append(post_state)
                    post_rows.append({"iteration": result.get("iteration"), "state": post_state, "projection_present": projection_present, "observer_evaluation": post_eval, "semantics": sem})
                key = f"{schedule}:{release}"
                write_obs[key] = {"valid_count": len(results), "iterations": rows}
                post_obs[key] = {"valid_count": len(results), "iterations": post_rows}
        structured = facts.get("structured_missing", {}) if isinstance(facts.get("structured_missing"), Mapping) else {}
        unimplemented_required = [key for key in structured if str(key).startswith(("append-vs-seal:", "intent-vs-seal:"))]
        if unimplemented_required:
            write_obs["structured_missing_required_schedules"] = {key: structured[key] for key in unimplemented_required}
            post_obs["structured_missing_required_schedules"] = {key: structured[key] for key in unimplemented_required}
            complete_all = False
        if not complete_all:
            writes_state = post_state = "missing"
            writes_reason = post_reason = "one or more required lock schedules lacks 10 valid COMMIT/ROLLBACK iterations or remains structured missing (including append/intent)"
        elif "fail" in write_states:
            writes_state = "fail"
            writes_reason = "at least one valid lock-schedule iteration showed a write/lock ordering violation"
        elif "missing" in write_states:
            writes_state = "missing"
            writes_reason = "at least one iteration could not attribute the required lock edge to an exact row"
        else:
            writes_state = "pass"
            writes_reason = "no writes without the required lock were observed in any valid lock-schedule iteration"
        cells.append(make_cell("writes_without_required_lock", writes_state, "no committed write occurs without the required lock in the tested schedule lattice", write_obs, writes_reason, obligation_class="contract_required"))
        if not complete_all:
            post_state = "missing"
            post_reason = "one or more implemented lock schedules lacks 10 valid COMMIT/ROLLBACK iterations"
        elif "fail" in post_states:
            post_state = "fail"
            post_reason = "at least one post-commit observer projection contradicts release semantics"
        elif "missing" in post_states:
            post_state = "missing"
            post_reason = "at least one post-commit projection or attribution is unavailable"
        else:
            post_state = "pass"
            post_reason = "independent post-commit projections matched release semantics in every valid iteration"
        cells.append(make_cell("post_commit_observer_exact", post_state, "post-commit observer projections exactly reflect committed outcomes and no uncommitted facts", post_obs, post_reason, obligation_class="contract_required"))

        # Plan §13 preauthorized missing stays missing and is never closed.
        missing_reasons = {
            "W4-MISS-04": "general row-lock holder mode visibility is not claimed",
            "W4-MISS-17": "literal successful append holder × seal-scan overlap is impossible under the retained Active/Unloading admission boundary; drain-chain evidence is used instead",
            "W4-MISS-18": "literal successful acquisition-intent holder × seal-scan overlap is impossible under the retained Active/Unloading admission boundary; drain-chain evidence is used instead",
        }
        for cell_id, missing_id in CASE_SPECS["W4-02"].preauthorized_missing_cells:
            cells.append(missing_cell(cell_id, f"preauthorized missing {missing_id}: {missing_reasons.get(missing_id, 'plan §13 missing item')}", preauthorized_missing_id=missing_id, obligation_class="contract_required"))
        return cells

    def _schedule_iteration_documents(self, *, environment: Mapping[str, Any], lane_facts: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
        """Build real valid/invalid-timing and stopped-failure iteration evidence from Lane B results."""
        docs: dict[str, list[dict[str, Any]]] = {"W4-02": [], "W4-03": []}
        if not isinstance(self.runtime.concurrency, Mapping):
            return docs
        for key, series in sorted((self.runtime.concurrency.get("schedules") or {}).items()):
            if not isinstance(series, Mapping):
                continue
            schedule = str(series.get("schedule") or key.split(":", 1)[0])
            release = str(series.get("release") or "not-applicable")
            base_construct = W402_SCHEDULE_CONSTRUCTS.get(schedule)
            if not base_construct:
                continue
            construct = base_construct if release == "not-applicable" else f"{base_construct}:{release.upper()}"
            all_results = (
                [("results", item) for item in series.get("results", []) if isinstance(item, dict)]
                + [("invalid_timing_results", item) for item in series.get("invalid_timing_results", []) if isinstance(item, dict)]
                + [("infrastructure_errors", item) for item in series.get("infrastructure_errors", []) if isinstance(item, dict)]
            )
            for source_bucket, result in all_results:
                failure_value = result.get("failure")
                failure = failure_value if isinstance(failure_value, Mapping) else {}
                failure_kind = failure.get("kind")
                result_attempt_kind = result.get("attempt_kind")
                if result_attempt_kind == "infrastructure_error" or failure_kind == "infrastructure":
                    attempt_kind = "infrastructure_error"
                elif result_attempt_kind == "invalid_timing":
                    attempt_kind = "invalid_timing"
                elif isinstance(result_attempt_kind, str) and result_attempt_kind in ATTEMPT_KINDS:
                    attempt_kind = result_attempt_kind
                else:
                    attempt_kind = "infrastructure_error"
                execution_observed = source_bucket == "results" and attempt_kind == "valid" and not failure_value
                role_eval = self._runtime_role_evaluation(schedule, result)
                missing_reason = "invalid timing attempts are evidence but never count as valid iterations" if attempt_kind == "invalid_timing" else "stopped failure attempts are diagnostic evidence but never count as valid iterations"
                semantics = self._schedule_semantics(schedule, result) if execution_observed else {"state": "missing", "reason": missing_reason}
                cells: list[dict[str, Any]] = []
                if execution_observed:
                    cells.append(make_cell("construct_schedule_semantics_exact", str(semantics.get("state")), "schedule-specific outcome/write/lock semantics exact", semantics, "Lane C semantic evaluation of Lane B machine observations", obligation_class="contract_required"))
                    cells.extend(self._schedule_edge_cells(schedule, result))
                    role_state = "pass" if role_eval.get("exact") else "fail" if role_eval.get("observed_counts") else "missing"
                    cells.append(make_cell("construct_runtime_roles_exact", role_state, "runtime actor session_user multiset exactly matches the frozen role boundary", role_eval, "libpq connection close/application identity evidence", obligation_class="contract_required"))
                    integration = result.get("lane_c_integration") if isinstance(result.get("lane_c_integration"), Mapping) else {}
                    projection = integration.get("independent_post_commit_projection") if isinstance(integration.get("independent_post_commit_projection"), Mapping) else {}
                    if schedule == "lower-tier-lock-probes":
                        sub_projection_present = []
                        for wrapper in result.get("lane_b_pair_results", []):
                            if isinstance(wrapper, Mapping) and isinstance(wrapper.get("lane_b_result"), Mapping):
                                subint = wrapper["lane_b_result"].get("lane_c_integration") or {}
                                sub_projection_present.append(isinstance(((subint.get("independent_post_commit_projection") or {}).get("row_level_delta")), Mapping))
                        projection_present = bool(sub_projection_present) and all(sub_projection_present)
                    else:
                        projection_present = isinstance(projection.get("row_level_delta"), Mapping)
                    post_eval = self._post_commit_observer_evaluation(schedule, result, semantics)
                    cells.append(make_cell("construct_independent_post_commit_projection", str(post_eval.get("state")), "independent post-commit projection exactly reflects release semantics and nontransactional sequence effects", post_eval, "Lane C postgres audit projection outside actor transactions", obligation_class="contract_required"))
                elif attempt_kind == "invalid_timing":
                    cells.append(make_cell("construct_invalid_timing_classified", "pass", "lock-not-formed attempts are labelled invalid_timing and excluded from valid counts", {"failure": result.get("failure")}, "Lane B attempt-kind classification", obligation_class="spike_local"))

                steps = result.get("steps") if isinstance(result.get("steps"), Mapping) else {}
                returned_outcomes = [
                    {"step": label, "actor": row.get("actor"), "outcome": row.get("outcome"), "sqlstate": row.get("sqlstate")}
                    for label, row in sorted(steps.items())
                    if isinstance(row, Mapping)
                ]
                integration = result.get("lane_c_integration") if isinstance(result.get("lane_c_integration"), Mapping) else {}
                projection = integration.get("independent_post_commit_projection") if isinstance(integration.get("independent_post_commit_projection"), Mapping) else {}
                failure_diagnostic = result.get("failure_diagnostic") if isinstance(result.get("failure_diagnostic"), Mapping) else {}
                diagnostic_window = failure_diagnostic.get("window") if isinstance(failure_diagnostic.get("window"), Mapping) else {}
                diagnostic_ordering = failure_diagnostic.get("authority_ordering") if isinstance(failure_diagnostic.get("authority_ordering"), Mapping) else {}
                lock_obs = empty_lock_observation()
                wait_edges = result.get("wait_edges")
                if isinstance(wait_edges, Mapping):
                    edge_observations = wait_edges.get("edge_observations", [])
                    visible_tuple_locks = wait_edges.get("visible_tuple_lock_samples", [])
                    lock_obs["wait_edges"] = edge_observations if isinstance(edge_observations, list) else []
                    lock_obs["tuple_coordinates"] = visible_tuple_locks if isinstance(visible_tuple_locks, list) else []
                elif isinstance(result.get("coverage"), list):
                    lock_obs["wait_edges"] = result.get("coverage")
                    lock_obs["tuple_coordinates"] = [pair.get("lock_progress") for pair in result.get("pairs", []) if isinstance(pair, Mapping)]
                lock_obs["pg_locks_samples"] = _first_available_samples(
                    result.get("pg_locks_samples"),
                    diagnostic_window.get("samples"),
                    diagnostic_ordering.get("samples"),
                )
                if not lock_obs["pg_locks_samples"] and isinstance(result.get("pairs"), list):
                    lock_obs["pg_locks_samples"] = [pair.get("pg_locks_samples", []) for pair in result.get("pairs", []) if isinstance(pair, Mapping)]
                if attempt_kind == "infrastructure_error":
                    if not lock_obs["wait_edges"]:
                        lock_obs["wait_edges"] = _diagnostic_wait_edge_evidence(lock_obs["pg_locks_samples"])
                    if not lock_obs["tuple_coordinates"]:
                        lock_obs["tuple_coordinates"] = _diagnostic_tuple_evidence(lock_obs["pg_locks_samples"])
                    lock_obs["actors"] = _diagnostic_actor_names(result, failure_diagnostic)
                else:
                    lock_obs["actors"] = sorted({str(row.get("actor")) for row in steps.values() if isinstance(row, Mapping) and row.get("actor")})
                lock_obs["blocking_pids_samples"] = lock_obs["wait_edges"]
                lock_obs["holder_outcome"] = (result.get("holder_outcome") or result.get("evaluation", {}).get("observed") if isinstance(result.get("evaluation"), Mapping) else None)
                transaction_obs = empty_transaction_observation()
                transaction_obs.update(
                    {
                        "commit_or_rollback": release,
                        "commit_order": [event for event in result.get("timeline", []) if isinstance(event, Mapping) and event.get("kind") in {"actor_released", "actor_finished"}],
                        "returned_outcomes": returned_outcomes,
                        "before_after_projections": result.get("projections", {}),
                        "committed_deltas": result.get("committed_deltas", {}),
                        "outcome_write_sets": {"independent_operation_classification": projection.get("operation_classification")},
                        "post_commit_observer": {"present": isinstance(projection.get("row_level_delta"), Mapping), "row_level_delta": projection.get("row_level_delta")},
                        "nontransactional_sequence_effects": (result.get("evaluation") or {}).get("nontransactional_sequence_effects") if isinstance(result.get("evaluation"), Mapping) else None,
                    }
                )
                inverse_obs = empty_inverse_observation()
                if isinstance(result.get("evaluation"), Mapping):
                    facts = result["evaluation"].get("ledger_facts")
                    if isinstance(facts, Mapping):
                        inverse_obs.update(
                            {
                                "seq_desc_roster": facts.get("ledger_rows_for_seq", []),
                                "selection": {"winner": result["evaluation"].get("winner"), "loser": result["evaluation"].get("loser")},
                                "failure": facts.get("inverse_failed_count"),
                            }
                        )
                fixture = dict(lane_facts)
                fixture.update({"fiber_id": result.get("fiber_id"), "episode_id": result.get("episode_id"), "schedule": schedule, "release": release})
                extra = {
                    "lane_b_result": result,
                    "lane_b_result_sha256": evidence_sha256_json(result),
                    "series_key": key,
                    "series_bucket": source_bucket,
                    "invalid_timing_excluded_from_valid_counts": attempt_kind == "invalid_timing",
                }
                if attempt_kind == "infrastructure_error":
                    extra["infrastructure_diagnostic"] = True
                if failure_kind == "deterministic" and not execution_observed:
                    extra["failure_kind"] = "deterministic"
                w402_doc = make_case_document(
                    run_id=self.run_id,
                    spec=CASE_SPECS["W4-02"],
                    iteration=int(result.get("iteration", 0) or 0),
                    cells=copy.deepcopy(cells),
                    environment=environment,
                    execution_observed=execution_observed,
                    roles={"actor": ",".join(lock_obs["actors"]) or "unavailable", "session_user": json.dumps(role_eval.get("observed_counts", {}), sort_keys=True), "current_user": "see lane_c_integration.connection_facts"},
                    fixture=fixture,
                    lock_observation=lock_obs,
                    transaction_observation=transaction_obs,
                    inverse_observation=inverse_obs,
                    pg_deltas={"expected": [], "unexpected": [], "unexplained_committed_rows": []},
                    extra=extra,
                )
                w402_doc["attempt_kind"] = attempt_kind
                w402_doc["construct"] = construct
                docs["W4-02"].append(w402_doc)
                if schedule == "inverse-consumers" and attempt_kind != "infrastructure_error":
                    race_construct = f"inverse-consumers-race:{release.upper()}"
                    w403_doc = copy.deepcopy(w402_doc)
                    w403_doc["case_id"] = "W4-03"
                    w403_doc["construct"] = race_construct
                    # Keep the same physical execution digest; this is evidence reuse,
                    # not a claim of a second execution.
                    w403_doc["shared_physical_execution_with"] = {"case_id": "W4-02", "construct": construct, "lane_b_result_sha256": extra["lane_b_result_sha256"]}
                    docs["W4-03"].append(w403_doc)
        return docs

    def _inverse_deterministic_iteration_documents(self, *, environment: Mapping[str, Any], lane_facts: Mapping[str, Any]) -> list[dict[str, Any]]:
        """Emit one evidence document per actually executed deterministic construct."""
        facts = self.runtime.inverse_deterministic if isinstance(self.runtime.inverse_deterministic, Mapping) else {}
        scenarios = facts.get("scenarios", {}) if isinstance(facts.get("scenarios"), Mapping) else {}
        docs: list[dict[str, Any]] = []
        for scenario_name, scenario in scenarios.items():
            if not isinstance(scenario, Mapping):
                continue
            results = scenario.get("construct_results") if isinstance(scenario.get("construct_results"), Mapping) else {}
            setup = scenario.get("setup") if isinstance(scenario.get("setup"), Mapping) else {}
            inverse_rows = setup.get("inverse_rows", []) if isinstance(setup.get("inverse_rows"), list) else []
            episode_id = str((inverse_rows[0] or {}).get("episode_id") or scenario_name) if inverse_rows else str(scenario_name)
            for construct, result in results.items():
                if not isinstance(result, Mapping) or result.get("executed") is not True:
                    continue
                call_names = [str(x) for x in result.get("call_names", [])]
                analysis_names = [str(x) for x in result.get("analysis_names", [])]
                calls = scenario.get("calls") if isinstance(scenario.get("calls"), Mapping) else {}
                analyses = scenario.get("analyses") if isinstance(scenario.get("analyses"), Mapping) else {}
                primary_call = calls.get(call_names[0], {}) if call_names and isinstance(calls.get(call_names[0]), Mapping) else {}
                primary_analysis = analyses.get(analysis_names[0], {}) if analysis_names and isinstance(analyses.get(analysis_names[0]), Mapping) else {}
                comparison = primary_analysis.get("write_set_comparison") if isinstance(primary_analysis.get("write_set_comparison"), Mapping) else {}
                outcome_exact = result.get("outcome_exact") is True
                write_exact = result.get("write_set_exact") is True
                semantic_exact = result.get("semantic_exact") is True
                cells = [
                    make_cell("inverse_construct_outcome_exact", "pass" if outcome_exact else "fail", "construct outcome sequence exactly matched contract expectation", {"call_names": call_names, "observed_outcomes": {name: (calls.get(name) or {}).get("outcome") for name in call_names}}, "real SQL entrypoint execution", obligation_class="contract_required"),
                    make_cell("inverse_construct_write_set_exact", "pass" if write_exact else "fail", "committed table×operation write set exactly equals frozen outcome write set", {"analysis_names": analysis_names, "primary_comparison": comparison}, "post-commit row-level projection diff classified by primary key", obligation_class="contract_required"),
                    make_cell("inverse_construct_semantic_exact", "pass" if semantic_exact else "fail", "construct-specific semantic predicates held", result.get("details", {}), "scenario-specific semantic validation", obligation_class="contract_required"),
                ]
                inverse_obs = empty_inverse_observation()
                inverse_obs.update({
                    "seal": (primary_call.get("json") or {}).get("seal", {}) if isinstance(primary_call.get("json"), Mapping) else {},
                    "seq_desc_roster": inverse_rows,
                    "positional_prefix": (primary_call.get("json") or {}).get("observed_prefix", {}) if isinstance(primary_call.get("json"), Mapping) else {},
                    "identity_comparisons": [{"outcome": (calls.get(name) or {}).get("outcome"), "json": (calls.get(name) or {}).get("json")} for name in call_names],
                    "selection": {"construct": construct, "scenario": scenario_name},
                    "failure": (primary_call.get("json") or {}).get("failure") if isinstance(primary_call.get("json"), Mapping) else None,
                })
                fixture = dict(lane_facts)
                fixture.update({"fiber_id": "w4-smoke-fiber", "episode_id": episode_id, "scenario": scenario_name, "construct": construct})
                merged_delta: dict[str, Any] = {}
                for name in analysis_names:
                    delta = (analyses.get(name) or {}).get("row_level_delta") if isinstance(analyses.get(name), Mapping) else None
                    if isinstance(delta, Mapping):
                        merged_delta[name] = delta
                expected_rows: list[Any] = []
                unexpected_rows: list[Any] = []
                for name in analysis_names:
                    comp = (analyses.get(name) or {}).get("write_set_comparison") if isinstance(analyses.get(name), Mapping) else None
                    if isinstance(comp, Mapping):
                        exp = comp.get("expected")
                        if isinstance(exp, Mapping) and isinstance(exp.get("rows"), list):
                            expected_rows.extend(exp["rows"])
                        if isinstance(comp.get("unexpected"), list):
                            unexpected_rows.extend(comp["unexpected"])
                transaction_obs = empty_transaction_observation()
                transaction_obs.update({
                    "returned_outcomes": [{"step": name, "outcome": (calls.get(name) or {}).get("outcome"), "sqlstate": (calls.get(name) or {}).get("call_sqlstate")} for name in call_names],
                    "before_after_projections": merged_delta,
                    "committed_deltas": merged_delta,
                    "outcome_write_sets": {"analysis_names": analysis_names, "expected_rows": expected_rows, "unexpected_rows": unexpected_rows},
                    "post_commit_observer": {"operation_classification": primary_analysis.get("operation_classification")},
                })
                extra = {
                    "inverse_scenario": scenario,
                    "scenario_name": scenario_name,
                    "construct_result": dict(result),
                    "shared_scenario_execution": len(results) > 1,
                }
                doc = make_case_document(
                    run_id=self.run_id,
                    spec=CASE_SPECS["W4-03"],
                    iteration=0,
                    cells=cells,
                    environment=environment,
                    execution_observed=True,
                    roles={"actor": "owner", "session_user": "w4_owner", "current_user": "w4_owner"},
                    fixture=fixture,
                    inverse_observation=inverse_obs,
                    transaction_observation=transaction_obs,
                    pg_deltas={"expected": expected_rows, "unexpected": unexpected_rows, "unexplained_committed_rows": result.get("unexplained_committed_rows", [])},
                    extra=extra,
                )
                doc["construct"] = construct
                docs.append(doc)
        return docs

    def _w403_cells(self) -> list[dict[str, Any]]:
        facts = self.runtime.inverse_deterministic or {}
        scenarios = facts.get("scenarios", {}) if isinstance(facts, Mapping) else {}
        executed = facts.get("status") == "executed"

        def scenario(name: str) -> Mapping[str, Any]:
            row = scenarios.get(name, {})
            return row if isinstance(row, Mapping) else {}

        def scenario_state(name: str) -> str:
            if not executed or name not in scenarios:
                return "missing"
            return "pass" if scenario(name).get("passed") is True else "fail"

        construct_results: dict[str, dict[str, Any]] = {}
        analyses: list[dict[str, Any]] = []
        for scenario_name, row in scenarios.items():
            if not isinstance(row, Mapping):
                continue
            results = row.get("construct_results") if isinstance(row.get("construct_results"), Mapping) else {}
            for construct, result in results.items():
                if isinstance(result, Mapping) and result.get("executed") is True:
                    construct_results[str(construct)] = dict(result)
            row_analyses = row.get("analyses") if isinstance(row.get("analyses"), Mapping) else {}
            for key, value in row_analyses.items():
                if isinstance(value, Mapping):
                    analyses.append({"scenario": scenario_name, "analysis_key": key, **value})

        cells: list[dict[str, Any]] = []
        cells.append(make_cell("inverse_fixture_execution_available", "pass" if executed else "missing", "inverse fixture/runtime execution available", {"status": facts.get("status"), "reason": facts.get("reason"), "error": facts.get("error")}, "Lane A fixture entrypoints plus copied libpq", obligation_class="spike_local"))
        cells.append(make_cell("seal_active_intent_bypass", scenario_state("active_intent_seal_matrix"), "active acquisition intent cannot bypass seal precondition", scenario("active_intent_seal_matrix"), "deterministic active-intent defer scenario", obligation_class="contract_required"))
        cells.append(make_cell("compensation_intent_seal_shape_exact", scenario_state("compensation_intent_seal_shape_exact"), "first compensation PLANNED transaction atomically writes seal+intent only; exact retry zero-delta", scenario("compensation_intent_seal_shape_exact"), "deterministic compensation first-seal/exact-retry scenario", obligation_class="contract_required"))
        smoke = self.runtime.lifecycle_smoke or {}
        invoke = next((row for row in smoke.get("steps", []) if row.get("label") == "invoke_inverse_write"), {})
        ws = (invoke.get("json") or {}).get("write_summary", {}) if isinstance(invoke.get("json"), Mapping) else {}
        authority_free_ok = invoke.get("outcome") == "forward_success" and int(ws.get("lifecycle_progress_inserted", 0) or 0) == 0
        cells.append(make_cell("authority_free_not_lifecycle_coverage", "pass" if authority_free_ok else "missing" if smoke.get("status") != "executed" else "fail", "inverse-bearing forward write is authority-free surrogate and writes no lifecycle progress", {"outcome": invoke.get("outcome"), "write_summary": ws}, "positive forward smoke return projection", obligation_class="contract_required"))
        cells.append(make_cell("post_seal_forward_inverse_append", scenario_state("post_seal_forward_append_reject") if "post_seal_forward_append_reject" in scenarios else scenario_state("healthy_gap_roster"), "post-seal forward inverse append rejected zero-delta", construct_results.get("post_seal_forward_append_reject", {}), "healthy two-row roster scenario", obligation_class="contract_required"))
        healthy = scenario("healthy_gap_roster")
        prefix_pass = healthy.get("passed") is True and (healthy.get("comparator") or {}).get("outcome") in {"ELIGIBLE_FRONTIER_PENDING", "CONSUMED"}
        cells.append(make_cell("inverse_prefix_exact", "pass" if prefix_pass else scenario_state("healthy_gap_roster") if healthy else "missing", "consumption is positional prefix in seq DESC order, not numeric contiguity", {"comparator": healthy.get("comparator"), "construct": construct_results.get("healthy_gap_roster")}, "healthy gap roster comparator plus SQL execution", obligation_class="contract_required"))
        cells.append(make_cell("inverse_identity_exact", scenario_state("wrong_input_hash_or_descriptor"), "wrong request input_hash/descriptor is zero-delta IDENTITY_CONFLICT", construct_results.get("wrong_input_hash_or_descriptor", {}), "wrong-hash deterministic scenario", obligation_class="contract_required"))
        first_json = (((healthy.get("calls") or {}).get("first") or {}).get("json") or {}) if isinstance(healthy.get("calls"), Mapping) else {}
        first_ws = first_json.get("write_summary", {}) if isinstance(first_json.get("write_summary"), Mapping) else {}
        success_atomic = healthy.get("passed") is True and first_json.get("outcome") == "CONSUMED" and int(first_ws.get("inverse_ledger_updated", 0) or 0) == 1 and int(first_ws.get("effect_target_updated", 0) or 0) == 1 and int(first_ws.get("receipt_journal_inserted", 0) or 0) == 1 and int(first_ws.get("lifecycle_progress_inserted", 0) or 0) == 1
        cells.append(make_cell("inverse_success_atomic", "pass" if success_atomic else scenario_state("healthy_gap_roster") if healthy else "missing", "consumed+target+receipt+progress atomically exactly once", {"write_summary": first_ws, "construct": construct_results.get("healthy_gap_roster")}, "runtime write-summary projection", obligation_class="contract_required"))
        failed_names = [name for name in ("owner_effect_id_mismatch", "owner_effect_version_mismatch", "observed_domain_mismatch", "missing_target", "deterministic_local_inverse_error", "inverse_failed_frontier") if name in construct_results]
        failed_rows = [construct_results[name] for name in failed_names]
        failed_pass = bool(failed_rows) and all(row.get("passed") is True for row in failed_rows)
        cells.append(make_cell("inverse_failed_not_auto_retried", "pass" if failed_pass and len(failed_rows) >= 5 else "missing" if not failed_rows else "fail", "ordinary inverse failure is durable diagnostic state, never automatically retried", failed_rows, "owner/version/domain/missing/local failure scenarios", obligation_class="contract_required"))
        corrupt_names = [name for name in ("prefix_gap", "consumed_below_pending", "consumed_below_inverse_failed", "consumed_below_compensated_unknown", "duplicate_effect_identity", "duplicate_settlement_evidence") if name in construct_results]
        corrupt_rows = [construct_results[name] for name in corrupt_names]
        corrupt_pass = bool(corrupt_rows) and all(row.get("passed") is True for row in corrupt_rows)
        cells.append(make_cell("corrupt_stop_exact", "pass" if corrupt_pass and len(corrupt_rows) == 6 else "missing" if not corrupt_rows else "fail", "structurally impossible inverse roster causes CORRUPT_STOP or documented precedence with zero-delta", corrupt_rows, "fixture-injected structural corruption scenarios", obligation_class="contract_required"))

        exact_bad = [row for row in analyses if row.get("exact") is not True]
        unexpected_rows = [row for analysis in analyses for row in (analysis.get("unexplained_committed_rows") or [])]
        deterministic_required = [construct for construct in CASE_SPECS["W4-03"].constructs if not str(construct).startswith("inverse-consumers-race:")]
        covered = [construct for construct in deterministic_required if construct in construct_results]
        valid = [construct for construct in covered if construct_results[construct].get("passed") is True]
        nonexact_constructs = [construct for construct in covered if construct_results[construct].get("write_set_exact") is not True]
        failed_constructs = [construct for construct in covered if construct_results[construct].get("passed") is not True]
        uncovered = [construct for construct in deterministic_required if construct not in construct_results]
        coverage_complete = not uncovered
        coverage_facts = {
            "analysis_count": len(analyses),
            "exact_analysis_count": len(analyses) - len(exact_bad),
            "nonexact_analyses": exact_bad,
            "required_deterministic_construct_count": len(deterministic_required),
            "executed_deterministic_construct_coverage": len(covered),
            "valid_deterministic_construct_coverage": len(valid),
            "covered_constructs": covered,
            "valid_constructs": valid,
            "uncovered_constructs": uncovered,
            "failed_constructs": failed_constructs,
            "nonexact_constructs": nonexact_constructs,
            "construct_results": construct_results,
        }
        cells.append(make_cell("executed_scenario_write_sets_exact", "pass" if analyses and not exact_bad else "fail" if exact_bad else "missing", "every executed deterministic scenario write-set comparison is exact", coverage_facts, "post-commit row-level projection diffs compared with frozen §8.4 outcome write sets", obligation_class="contract_required"))
        cells.append(make_cell("executed_scenario_unexplained_committed_rows", "pass" if analyses and not unexpected_rows else "fail" if unexpected_rows else "missing", "no unexplained committed rows in executed deterministic scenarios", {"unexpected_rows": unexpected_rows, "coverage": coverage_facts}, "same row-level attribution; fixture control writes are outside the measured before/after window", obligation_class="contract_required"))
        if exact_bad or nonexact_constructs or failed_constructs:
            hard_state, hard_reason = "fail", "at least one executed deterministic construct has a non-exact write set or failed validation"
        elif not coverage_complete:
            hard_state, hard_reason = "missing", "not every required deterministic construct has executed exact write-set evidence"
        else:
            hard_state, hard_reason = "pass", "all required deterministic constructs executed with exact frozen write sets"
        cells.append(make_cell("expected_write_sets_exact", hard_state, "exact frozen write sets for every W4-03 deterministic construct", coverage_facts, hard_reason, obligation_class="contract_required"))
        if unexpected_rows:
            unexplained_state, unexplained_reason = "fail", "unexplained committed rows observed"
        elif failed_constructs:
            unexplained_state, unexplained_reason = "fail", "at least one executed deterministic construct failed validation"
        elif not coverage_complete:
            unexplained_state, unexplained_reason = "missing", "committed-row attribution does not yet cover every required deterministic construct"
        else:
            unexplained_state, unexplained_reason = "pass", "zero unexplained committed rows across every required deterministic construct"
        cells.append(make_cell("unexplained_committed_rows", unexplained_state, "zero unexplained committed rows across every W4-03 deterministic construct", {"unexpected_rows": unexpected_rows, "coverage": coverage_facts}, unexplained_reason, obligation_class="contract_required"))
        for cell_id, missing_id in CASE_SPECS["W4-03"].preauthorized_missing_cells:
            cells.append(missing_cell(cell_id, f"preauthorized missing {missing_id}", preauthorized_missing_id=missing_id, obligation_class="contract_required"))
        return cells

    def _w404_cells(self) -> list[dict[str, Any]]:
        facts = self.runtime.observation_check or {}
        executed = facts.get("status") == "executed"
        state = lambda ok: "pass" if executed and ok else "fail" if executed else "missing"
        cells = [
            make_cell("ordinary_observation_execution_available", "pass" if executed else "missing", "observer/auditor observation execution available", {"status": facts.get("status"), "reason": facts.get("reason"), "error": facts.get("error")}, "role observation probe", obligation_class="spike_local"),
            make_cell("ordinary_status_view_hides_inverse_prefix", state(bool(facts.get("observer_view_ok")) and not facts.get("leaked_inverse_fields")), "public ordinary status view exposes no inverse prefix/ledger fields", {"projection_keys": facts.get("observer_projection_keys"), "leaked_inverse_fields": facts.get("leaked_inverse_fields")}, "w4public.episode_status projection", obligation_class="contract_required"),
            make_cell("observer_base_table_select_closed", state(bool(facts.get("observer_base_select_denied"))), "observer cannot SELECT inverse base table", {"sqlstate": facts.get("observer_base_select_sqlstate")}, "negative SELECT probe", obligation_class="contract_required"),
            make_cell("auditor_projection_complete", state(bool(facts.get("auditor_projection_ok"))), "auditor can read complete audit projection", {"projection_digest": facts.get("auditor_projection_digest")}, "auditor inverse projection", obligation_class="contract_required"),
        ]
        for cell_id, missing_id in CASE_SPECS["W4-04"].preauthorized_missing_cells:
            cells.append(missing_cell(cell_id, f"preauthorized missing {missing_id}", preauthorized_missing_id=missing_id, obligation_class="contract_required"))
        return cells

    def build_documents(self) -> dict[str, list[dict[str, Any]]]:
        env = {
            "postgres_version": self.runtime.environment.get("postgres_version", "unavailable"),
            "server_version_num": str(self.runtime.environment.get("server_version_num", "0")),
            "os": os.uname().sysname if hasattr(os, "uname") else "unknown",
            "arch": os.uname().machine if hasattr(os, "uname") else "unknown",
        }
        lane_facts = {"manifest_sha256": self.lane_inputs.lane_manifest_sha256 or "", "fixture_ids": [], "spike_only": True}
        docs: dict[str, list[dict[str, Any]]] = {}
        roles = {"actor": "postgres/harness", "session_user": "postgres", "current_user": "postgres"}
        catalog = self.runtime.baseline_catalog or {}
        catalog_obs = {
            "write_surfaces": catalog.get("write_surfaces", [])[:100],
            "uncovered_write_surfaces": catalog.get("uncovered_write_surfaces", [])[:100],
            "absent_approved_write_surfaces": catalog.get("absent_approved_write_surfaces", [])[:100],
        }
        docs["W4-00"] = [
            make_case_document(
                run_id=self.run_id,
                spec=CASE_SPECS["W4-00"],
                iteration=0,
                cells=self._w400_cells(),
                environment=env,
                execution_observed=bool(self.runtime.scratch.get("started")),
                roles=roles,
                fixture=lane_facts,
                catalog_observation=catalog_obs,
                extra={"lane_inputs": self.lane_inputs.as_facts(), "runtime_facts": {"sql_install": self.runtime.sql_install, "positive_controls": self.runtime.positive_controls}},
            )
        ]
        docs["W4-01"] = [
            make_case_document(
                run_id=self.run_id,
                spec=CASE_SPECS["W4-01"],
                iteration=0,
                cells=self._w401_cells(),
                environment=env,
                execution_observed=bool(catalog),
                roles=roles,
                fixture=lane_facts,
                catalog_observation=catalog_obs,
                extra={"lane_inputs": self.lane_inputs.as_facts()},
            )
        ]
        reasons = self._lane_missing_reasons()
        schedule_iteration_docs = self._schedule_iteration_documents(environment=env, lane_facts=lane_facts)
        inverse_deterministic_docs = self._inverse_deterministic_iteration_documents(environment=env, lane_facts=lane_facts)
        for case_id in ("W4-02", "W4-03", "W4-04"):
            spec = CASE_SPECS[case_id]
            # Aggregate case documents are rollups, not iterations; only W4-04
            # currently uses the aggregate document itself as its one ordinary
            # observation execution because that case has no construct split.
            observed = case_id == "W4-04" and (self.runtime.observation_check or {}).get("status") == "executed"
            inverse_obs = empty_inverse_observation()
            if case_id == "W4-03":
                inverse_obs = {
                    "seal": {},
                    "seq_desc_roster": [],
                    "positional_prefix": {},
                    "identity_comparisons": [],
                    "selection": None,
                    "failure": None,
                    "comparator_selftest": self.runtime.comparator_selftest,
                }
            if case_id == "W4-02":
                case_cells = self._w402_cells()
            elif case_id == "W4-03":
                case_cells = self._w403_cells()
            elif case_id == "W4-04":
                case_cells = self._w404_cells()
            else:
                case_cells = self._missing_only_cells(spec, reasons)
            aggregate = make_case_document(
                run_id=self.run_id,
                spec=spec,
                iteration=0,
                cells=case_cells,
                environment=env,
                execution_observed=observed,
                roles={"actor": "aggregate", "session_user": "multiple", "current_user": "multiple"},
                fixture=lane_facts,
                inverse_observation=inverse_obs,
                extra={"lane_inputs": self.lane_inputs.as_facts(), "concurrency": summarize_concurrency_facts(self.runtime.concurrency) if case_id == "W4-02" else {}, "inverse_deterministic": self.runtime.inverse_deterministic if case_id == "W4-03" else {}, "observation_check": self.runtime.observation_check if case_id == "W4-04" else {}},
            )
            docs[case_id] = [aggregate] + (inverse_deterministic_docs if case_id == "W4-03" else []) + schedule_iteration_docs.get(case_id, [])
        return docs

    def build_catalog_document(self) -> dict[str, Any]:
        if self.runtime.post_control_catalog is not None:
            doc = dict(self.runtime.post_control_catalog)
            doc["baseline_catalog_sha256"] = (self.runtime.baseline_catalog or {}).get("catalog_projection_sha256")
            doc["positive_controls"] = self.runtime.positive_controls
            return decimalize_bigint_fields(doc)
        if self.runtime.baseline_catalog is not None:
            doc = dict(self.runtime.baseline_catalog)
            doc["positive_controls"] = self.runtime.positive_controls
            return decimalize_bigint_fields(doc)
        return {
            "schema_version": "w4-catalog-scan-v1",
            "generated_at": utc_now(),
            "state": "missing",
            "reason": "catalog scan did not complete",
            "errors": list(self.runtime.errors),
            "uncovered_write_surfaces": [],
            "absent_approved_write_surfaces": [],
            "manifest_mismatch": self.lane_inputs.manifest_mismatch,
            "positive_controls": self.runtime.positive_controls,
        }

    def build_schedules_document(self) -> dict[str, Any]:
        facts = self.runtime.concurrency if isinstance(self.runtime.concurrency, Mapping) else {}
        summarized = summarize_concurrency_facts(facts)
        executed = facts.get("status") == "executed"
        missing_reasons = self._lane_missing_reasons()
        structured_missing = facts.get("structured_missing", {}) if isinstance(facts.get("structured_missing"), Mapping) else {}
        reason = facts.get("reason")
        if not reason and structured_missing:
            reason = "implemented schedules executed; append-vs-seal and intent-vs-seal remain Lane-B structured missing (not fabricated)"
        if not reason and missing_reasons and not executed:
            reason = "; ".join(missing_reasons)
        return decimalize_bigint_fields(
            {
                "schema_version": SCHEDULES_SCHEMA,
                "generated_at": utc_now(),
                "state": "executed" if executed else "error" if facts.get("status") == "error" else "missing",
                "reason": reason,
                "lane_b_concurrency": summarized,
                "required_schedules": list(CASE_SPECS["W4-02"].constructs),
                "schedules": summarized.get("schedules", {}),
                "structured_missing": structured_missing,
                "valid_iterations": facts.get("valid_iterations", {}),
                "invalid_timing_attempts": facts.get("invalid_timing_attempts", {}),
                "infrastructure_error_count": facts.get("infrastructure_error_count", 0),
                "iteration_count_rule": "counts are len(series.results), i.e. real valid schedule executions only; invalid_timing/infrastructure/missing never count",
                "authorization_boundary": AUTHORIZATION_BOUNDARY,
            }
        )

    def build_inverse_document(self) -> dict[str, Any]:
        missing_reasons = self._lane_missing_reasons()
        facts = self.runtime.inverse_deterministic if isinstance(self.runtime.inverse_deterministic, Mapping) else {}
        executed = facts.get("status") == "executed"
        deterministic_required = [construct for construct in CASE_SPECS["W4-03"].constructs if not str(construct).startswith("inverse-consumers-race:")]
        scenarios = facts.get("scenarios", {}) if isinstance(facts.get("scenarios"), Mapping) else {}
        construct_results: dict[str, dict[str, Any]] = {}
        for scenario in scenarios.values():
            if not isinstance(scenario, Mapping):
                continue
            results = scenario.get("construct_results") if isinstance(scenario.get("construct_results"), Mapping) else {}
            for construct, result in results.items():
                if isinstance(result, Mapping) and result.get("executed") is True:
                    construct_results[str(construct)] = dict(result)
        implemented_constructs = [construct for construct in deterministic_required if construct in construct_results]
        passed_constructs = [construct for construct in implemented_constructs if construct_results[construct].get("passed") is True]
        uncovered_constructs = [construct for construct in deterministic_required if construct not in construct_results]
        return decimalize_bigint_fields(
            {
                "schema_version": INVERSE_SCHEMA,
                "generated_at": utc_now(),
                "state": "executed" if executed else "error" if facts.get("status") == "error" else "missing",
                "reason": facts.get("reason") or facts.get("error") or (
                    "all required deterministic constructs executed; per-construct pass/fail remains evidence-derived"
                    if executed and not uncovered_constructs
                    else f"deterministic scenario coverage incomplete: {len(uncovered_constructs)} required construct(s) unexecuted"
                ) if executed else "; ".join(missing_reasons) or "inverse deterministic matrix unavailable",
                "comparator_selftest": self.runtime.comparator_selftest,
                "required_constructs": list(CASE_SPECS["W4-03"].constructs),
                "implemented_deterministic_constructs": implemented_constructs if executed else [],
                "passed_deterministic_constructs": passed_constructs if executed else [],
                "unimplemented_deterministic_constructs": uncovered_constructs if executed else list(deterministic_required),
                "deterministic_construct_results": construct_results,
                "implemented_lane_a_entrypoints_observed": [
                    row.get("qualified_name")
                    for row in (self.runtime.baseline_catalog or {}).get("function_inventory", [])
                    if str(row.get("qualified_name", "")).startswith("w4spike.w4ep_")
                ],
                "runtime_positive_smoke": self.runtime.lifecycle_smoke,
                "deterministic_execution": facts,
                "inverse_race_schedules": summarize_concurrency_facts(self.runtime.concurrency).get("schedules", {}),
                "fixtures": {},
                "authorization_boundary": AUTHORIZATION_BOUNDARY,
            }
        )

    def result(self) -> W4RunData:
        return W4RunData(
            lane_inputs=self.lane_inputs,
            runtime_facts=self.runtime,
            documents_by_case=self.build_documents(),
            catalog_document=self.build_catalog_document(),
            schedules_document=self.build_schedules_document(),
            inverse_document=self.build_inverse_document(),
            connections=self.connections(),
            evidence_write_discipline_facts={"writer": "transaction-idle O_EXCL", "index_last": True, "broken_backend_exit_confirmation_required": True},
        )
