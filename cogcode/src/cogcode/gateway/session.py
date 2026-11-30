"""Workspace query gateway: checksum, allowlist, bounded rows and receipts."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..domain.canonical import canonical_json, content_hash, sha256_hex
from ..domain.errors import CogcodeError, ErrorCode
from ..workspace.builder import open_read_only, verify_workspace
from .sqlguard import QueryLimits, validate_read_only

__all__ = ["QueryResult", "WorkspaceSession", "WorkspaceGateway"]


@dataclass(frozen=True)
class QueryResult:
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    truncated: bool
    receipt: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"columns": list(self.columns),
                "rows": [list(row) for row in self.rows],
                "truncated": self.truncated, "receipt": self.receipt}


@dataclass
class WorkspaceSession:
    connection: Any
    workspace_key: str
    snapshot_hash: str
    analysis_run_ids: tuple[str, ...]
    verification_run_ids: tuple[str, ...]
    allowed_objects: frozenset[str]
    path: str
    limits: QueryLimits = field(default_factory=QueryLimits)
    closed: bool = False
    audit: list[dict[str, Any]] = field(default_factory=list)

    def query(self, sql: str) -> QueryResult:
        if self.closed:
            raise CogcodeError(ErrorCode.STATE_CONFLICT,
                               "workspace session is closed")
        sql_sha = validate_read_only(sql, self.allowed_objects, self.limits)
        cursor = self.connection.cursor()
        try:
            try:
                cursor.execute(sql)
            except Exception:  # noqa: BLE001 - DB text is not exposed
                raise CogcodeError(ErrorCode.SANDBOX_FAILURE,
                                   "workspace query failed") from None
            description = cursor.description or ()
            columns = tuple(item[0] for item in description)
            rows: list[tuple[Any, ...]] = []
            truncated = False
            total_bytes = 0
            while True:
                chunk = cursor.fetchmany(256)
                if not chunk:
                    break
                for row in chunk:
                    normalized = tuple(_normalize(value) for value in row)
                    encoded = canonical_json(list(normalized)).encode("utf-8")
                    if len(rows) >= self.limits.max_rows:
                        truncated = True
                        break
                    if total_bytes + len(encoded) > self.limits.max_result_bytes:
                        truncated = True
                        break
                    rows.append(normalized)
                    total_bytes += len(encoded)
                if truncated:
                    break
        finally:
            cursor.close()
        result_sha = content_hash([list(row) for row in rows])
        receipt = {
            "workspace_key": self.workspace_key,
            "snapshot_hash": self.snapshot_hash,
            "analysis_run_ids": list(self.analysis_run_ids),
            "verification_run_ids": list(self.verification_run_ids),
            "sql_sha256": sql_sha,
            "result_sha256": result_sha,
            "rows": len(rows),
            "result_bytes": total_bytes,
            "truncated": truncated,
        }
        self.audit.append(receipt)
        return QueryResult(columns=columns, rows=tuple(rows),
                           truncated=truncated, receipt=receipt)

    def close(self) -> None:
        if not self.closed:
            self.connection.close()
            self.closed = True

    def __enter__(self) -> "WorkspaceSession":
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _normalize(value: Any) -> Any:
    if isinstance(value, (bytes, bytearray)):
        return {"bytes_sha256": sha256_hex(bytes(value)),
                "size": len(value)}
    if isinstance(value, (list, tuple)):
        return [_normalize(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _normalize(item) for key, item in value.items()}
    return value


class WorkspaceGateway:
    """Open only a checksum-verified, analyzed-ready workspace."""

    def open(self, path: str | Path, *, workspace_key: str,
             expected_artifact_sha256: str,
             limits: QueryLimits | None = None) -> WorkspaceSession:
        actual = verify_workspace(path, expected_artifact_sha256)
        connection = open_read_only(path)
        try:
            row = connection.execute(
                "select snapshot_hash, analysis_run_ids, verification_run_ids "
                "from snapshot_meta").fetchone()
            if row is None:
                raise CogcodeError(ErrorCode.RESULT_BUNDLE_INVALID,
                                   "workspace has no snapshot_meta row")
            allowed = set(_allowed_objects(connection))
        except Exception:
            connection.close()
            raise
        return WorkspaceSession(
            connection=connection, workspace_key=workspace_key,
            snapshot_hash=row[0],
            analysis_run_ids=tuple(row[1] or ()),
            verification_run_ids=tuple(row[2] or ()),
            allowed_objects=frozenset(allowed), path=str(path),
            limits=limits or QueryLimits(),
        )


def _allowed_objects(connection) -> list[str]:
    names: list[str] = []
    for table_name, table_type in connection.execute(
            "select table_name, table_type from information_schema.tables "
            "where table_schema = 'main'").fetchall():
        names.append(table_name)
    for row in connection.execute(
            "select function_name from duckdb_functions() "
            "where function_type = 'macro'").fetchall():
        names.append(row[0])
    # The views/macros above are in information_schema.tables or
    # duckdb_functions; keep a defensive explicit floor.
    names.extend(["cognition_overview", "trace_concept"])
    return sorted(set(names))
