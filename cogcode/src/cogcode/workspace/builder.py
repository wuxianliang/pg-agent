"""Atomic analyzed-ready workspace build and read-only open (§10.2)."""
from __future__ import annotations

import hashlib
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from ..domain.canonical import canonical_json, content_hash
from ..domain.errors import CogcodeError, ErrorCode
from .ddl import create_schema, workspace_content_hash

__all__ = ["WorkspaceBuild", "build_workspace", "open_read_only",
           "verify_workspace"]


@dataclass(frozen=True)
class WorkspaceBuild:
    workspace_key: str
    path: str
    artifact_sha256: str
    phase: str
    counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"workspace_key": self.workspace_key, "path": self.path,
                "artifact_sha256": self.artifact_sha256, "phase": self.phase,
                "counts": dict(self.counts)}


_TABLES = (
    "snapshot_meta", "source_files", "cognition_nodes", "cognition_edges",
    "cognition_bindings", "snapshot_designs", "design_sections",
    "snapshot_skeletons", "skeleton_symbols", "skeleton_trace",
    "contract_bindings", "code_entities", "code_edges", "evidence_nodes",
    "analysis_runs", "verification_runs", "verification_case_contracts",
    "contract_results", "raw_ast_nodes",
)
_JSON_COLUMNS = {
    "snapshot_meta": set(),
    "source_files": set(),
    "cognition_nodes": {"public_contract_json", "constraints_json"},
    "cognition_edges": {"evidence_json"},
    "cognition_bindings": {"evidence_json"},
    "design_sections": {"content_json"},
    "skeleton_symbols": {"signature_json", "allowed_calls_json",
                         "write_scope_json"},
    "contract_bindings": {"required_evidence_json"},
    "code_edges": {"candidate_keys_json", "evidence_json"},
    "evidence_nodes": {"evidence_json"},
    "verification_case_contracts": {"evidence_json"},
    "contract_results": {"evidence_json"},
    "raw_ast_nodes": {"scope"},
}


def _prepare_row(table: str, row: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(row)
    for column in _JSON_COLUMNS.get(table, ()):
        value = result.get(column)
        if value is None:
            continue
        if not isinstance(value, str):
            result[column] = canonical_json(value)
    return result


def _insert(connection, table: str, rows: Iterable[Mapping[str, Any]]) -> int:
    prepared = [_prepare_row(table, row) for row in rows]
    if not prepared:
        return 0
    columns = sorted(prepared[0])
    for row in prepared:
        if set(row) != set(columns):
            raise CogcodeError(ErrorCode.INVALID_REQUEST,
                               f"inconsistent columns for {table}")
    placeholders = ", ".join("?" for _ in columns)
    statement = (f"insert into {table} ({', '.join(columns)}) values "
                 f"({placeholders})")
    connection.executemany(statement, [[row[column] for column in columns]
                                       for row in prepared])
    return len(prepared)


def build_workspace(path: str | Path, *, workspace_key: str,
                    snapshot_meta: Mapping[str, Any],
                    rows: Mapping[str, Iterable[Mapping[str, Any]]] | None = None,
                    **table_rows: Iterable[Mapping[str, Any]]) -> WorkspaceBuild:
    """Build at ``path.tmp`` and rename only after every table is loaded."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    if temporary.exists():
        temporary.unlink()
    combined = dict(rows or {})
    combined.update(table_rows)
    unknown = set(combined) - set(_TABLES)
    if unknown:
        raise CogcodeError(ErrorCode.INVALID_REQUEST,
                           f"unknown workspace tables: {sorted(unknown)}")
    meta = dict(snapshot_meta)
    meta["workspace_key"] = workspace_key
    import duckdb
    connection = duckdb.connect(str(temporary))
    counts: dict[str, int] = {}
    try:
        create_schema(connection)
        counts["snapshot_meta"] = _insert(connection, "snapshot_meta", [meta])
        for table in _TABLES:
            if table == "snapshot_meta":
                continue
            counts[table] = _insert(connection, table, combined.get(table, ()))
        connection.execute("checkpoint")
        artifact_sha = workspace_content_hash(connection)
    finally:
        connection.close()
    if target.exists():
        target.unlink()
    temporary.rename(target)
    return WorkspaceBuild(workspace_key=workspace_key, path=str(target),
                          artifact_sha256=artifact_sha, phase="analyzed_ready",
                          counts=counts)


def open_read_only(path: str | Path, *, memory_limit: str = "512MB",
                   threads: int = 1):
    """Open a workspace with external access disabled and one writer thread."""
    target = Path(path)
    if not target.is_file():
        raise CogcodeError(ErrorCode.NOT_FOUND, "workspace unavailable",
                           path=str(path))
    import duckdb
    connection = duckdb.connect(str(target), read_only=True)
    try:
        connection.execute("SET enable_external_access = false")
        connection.execute("SET memory_limit = ?", [memory_limit])
        connection.execute("SET threads = ?", [int(threads)])
    except Exception:
        connection.close()
        raise
    return connection


def verify_workspace(path: str | Path, expected_sha256: str) -> str:
    connection = open_read_only(path)
    try:
        actual = workspace_content_hash(connection)
    finally:
        connection.close()
    if actual != expected_sha256:
        raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                           "workspace artifact checksum mismatch",
                           path="$.artifact_sha256")
    return actual
