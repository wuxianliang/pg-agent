"""Scratch-only SQL surface helpers for the frozen W3 spike interface."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .pq_ctypes import LibpqConnection

ARTIFACT_REGISTRY_DDL_STATEMENTS = (
    "CREATE SCHEMA IF NOT EXISTS w3_spike;",
    """CREATE UNLOGGED TABLE IF NOT EXISTS w3_spike.artifact_registry(
  artifact_digest text PRIMARY KEY,
  component_sha256 text NOT NULL,
  abi_version text NOT NULL,
  spike_only boolean NOT NULL,
  component bytea NOT NULL,
  catalog_row jsonb NOT NULL
);""",
)

EXPECTED_REGISTRY_COLUMNS = (
    ("artifact_digest", "text", "NO"),
    ("component_sha256", "text", "NO"),
    ("abi_version", "text", "NO"),
    ("spike_only", "boolean", "NO"),
    ("component", "bytea", "NO"),
    ("catalog_row", "jsonb", "NO"),
)

REQUIRED_FUNCTION_SIGNATURES = {
    "w3_execute_step": "artifact_digest text, execution_id text, attempt integer, step_label text, abi_version text, input bytea, budget_context jsonb, fault_spec jsonb",
    "w3_debug_take_events": "",
    "w3_debug_internal_state": "",
}


class SqlSurfaceError(RuntimeError):
    pass


def sql_literal(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def jsonb_sql(value: Any) -> str:
    return sql_literal(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))) + "::jsonb"


def bytea_sql(data: bytes) -> str:
    return f"decode('{data.hex()}','hex')"


def quote_ident(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def create_artifact_registry(conn: LibpqConnection) -> None:
    for statement in ARTIFACT_REGISTRY_DDL_STATEMENTS:
        result = conn.execute(statement)
        if not result.ok:
            raise SqlSurfaceError(
                "artifact-registry DDL failed: "
                f"sqlstate={result.sqlstate!r}, error={result.error_message.strip()[:400]!r}"
            )


def verify_artifact_registry(conn: LibpqConnection) -> dict[str, Any]:
    columns_sql = (
        "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
        "WHERE table_schema = 'w3_spike' AND table_name = 'artifact_registry' ORDER BY ordinal_position"
    )
    columns_result = conn.execute(columns_sql)
    columns = [tuple(row) for row in columns_result.rows] if columns_result.ok else []
    columns_match = columns == list(EXPECTED_REGISTRY_COLUMNS)

    persistence_sql = (
        "SELECT c.relpersistence FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'w3_spike' AND c.relname = 'artifact_registry'"
    )
    persistence_result = conn.execute(persistence_sql)
    persistence = persistence_result.rows[0][0] if persistence_result.ok and persistence_result.rows else None

    pk_sql = (
        "SELECT count(*)::text FROM pg_constraint con JOIN pg_class rel ON rel.oid = con.conrelid "
        "JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace "
        "WHERE nsp.nspname = 'w3_spike' AND rel.relname = 'artifact_registry' AND con.contype = 'p'"
    )
    pk_result = conn.execute(pk_sql)
    pk_count_text = pk_result.rows[0][0] if pk_result.ok and pk_result.rows and pk_result.rows[0] else "0"
    try:
        primary_key_present = int(pk_count_text or "0") == 1
    except ValueError:
        primary_key_present = False

    return {
        "schema_table": "w3_spike.artifact_registry",
        "columns": [list(row) for row in columns],
        "columns_match_frozen_interface": columns_match,
        "relpersistence": persistence,
        "unlogged": persistence == "u",
        "primary_key_present": primary_key_present,
        "ddl_match": columns_match and persistence == "u" and primary_key_present,
        "columns_query_ok": columns_result.ok,
        "persistence_query_ok": persistence_result.ok,
        "primary_key_query_ok": pk_result.ok,
    }


def inspect_required_functions(conn: LibpqConnection) -> dict[str, Any]:
    names = sorted(REQUIRED_FUNCTION_SIGNATURES)
    name_list = ", ".join(sql_literal(name) for name in names)
    sql = (
        "SELECT p.proname, n.nspname, pg_get_function_identity_arguments(p.oid) "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        f"WHERE p.proname IN ({name_list}) ORDER BY p.proname, n.nspname"
    )
    result = conn.execute(sql)
    rows = []
    if result.ok:
        rows = [
            {"name": row[0], "schema": row[1], "identity_arguments": row[2]}
            for row in result.rows
        ]
    found: dict[str, list[dict[str, str | None]]] = {}
    missing: list[str] = []
    ambiguous: list[str] = []
    wrong_signature: dict[str, list[str]] = {}
    for name, expected_args in REQUIRED_FUNCTION_SIGNATURES.items():
        matches = [row for row in rows if row["name"] == name and row["identity_arguments"] == expected_args]
        found[name] = matches
        if not matches:
            missing.append(name)
            wrong_signature[name] = [str(row["identity_arguments"]) for row in rows if row["name"] == name]
        elif len(matches) > 1:
            ambiguous.append(name)
    return {
        "status": "available" if result.ok and not missing and not ambiguous else "missing",
        "query_ok": result.ok,
        "rows": rows,
        "found": found,
        "missing": missing,
        "ambiguous": ambiguous,
        "wrong_signature": wrong_signature,
        "expected_signatures": dict(REQUIRED_FUNCTION_SIGNATURES),
    }


def build_execute_step_sql(
    *,
    artifact_digest: str,
    execution_id: str,
    attempt: int,
    step_label: str,
    abi_version: str,
    input_bytes: bytes,
    budget_context: Any,
    fault_spec: Any,
    function_schema: str | None = None,
) -> str:
    """Build the frozen execute call for a future Lane-C execution adapter.

    WI1 does not run this call.  Keeping construction pure and centralized makes
    later adapter plug-ins reviewable and prevents ad-hoc SQL string divergence.
    """
    prefix = "w3_execute_step" if function_schema is None else f"{quote_ident(function_schema)}.w3_execute_step"
    args = [
        sql_literal(artifact_digest),
        sql_literal(execution_id),
        str(int(attempt)),
        sql_literal(step_label),
        sql_literal(abi_version),
        bytea_sql(input_bytes),
        jsonb_sql(budget_context),
        jsonb_sql(fault_spec),
    ]
    return f"SELECT {prefix}({', '.join(args)})::text"


def register_artifact_catalog(conn: LibpqConnection, catalog: dict[str, Any], *, repo_root: Path) -> dict[str, Any]:
    """Register digest-validated Lane A component bytes in the scratch database.

    The registry is scratch-only.  Inserts are independent autocommit statements;
    no explicit transaction is opened.  Digest mismatches or SQL errors are
    infrastructure failures rather than executable fault iterations.
    """
    artifacts = catalog.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        raise SqlSurfaceError("cannot register artifacts: catalog artifacts object is absent or empty")
    registered: list[dict[str, Any]] = []
    for name in sorted(artifacts):
        row = artifacts[name]
        if not isinstance(row, dict):
            raise SqlSurfaceError(f"cannot register artifact {name}: catalog row is not an object")
        raw_path = row.get("path")
        if not isinstance(raw_path, str) or not raw_path:
            raise SqlSurfaceError(f"cannot register artifact {name}: path is missing")
        path = Path(raw_path)
        if not path.is_absolute():
            path = repo_root / path
        try:
            path = path.resolve()
            path.relative_to(repo_root.resolve())
        except (OSError, ValueError) as exc:
            raise SqlSurfaceError(f"cannot register artifact {name}: unsafe artifact path {raw_path!r}") from exc
        if not path.is_file():
            raise SqlSurfaceError(f"cannot register artifact {name}: component file absent: {path}")
        component = path.read_bytes()
        import hashlib

        actual_digest = hashlib.sha256(component).hexdigest()
        expected_digest = row.get("artifact_digest")
        expected_component = row.get("component_sha256")
        if actual_digest != expected_digest or actual_digest != expected_component:
            raise SqlSurfaceError(
                f"cannot register artifact {name}: digest binding mismatch "
                f"actual={actual_digest}, artifact_digest={expected_digest!r}, component_sha256={expected_component!r}"
            )
        catalog_row = dict(row)
        sql = (
            "INSERT INTO w3_spike.artifact_registry("
            "artifact_digest, component_sha256, abi_version, spike_only, component, catalog_row"
            ") VALUES ("
            f"{sql_literal(expected_digest)}, "
            f"{sql_literal(expected_component)}, "
            f"{sql_literal(row.get('abi_version'))}, "
            f"{'true' if row.get('spike_only') is True else 'false'}, "
            f"{bytea_sql(component)}, "
            f"{jsonb_sql(catalog_row)}"
            ")"
        )
        result = conn.execute(sql)
        if not result.ok:
            raise SqlSurfaceError(
                f"artifact registry insert failed for {name}: sqlstate={result.sqlstate!r}, "
                f"error={result.error_message.strip()[:400]!r}"
            )
        registered.append(
            {
                "artifact_name": name,
                "artifact_digest": actual_digest,
                "bytes": len(component),
                "catalog_row_sha256": hashlib.sha256(
                    json.dumps(catalog_row, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
                ).hexdigest(),
            }
        )
    return {"status": "registered", "registered_count": len(registered), "artifacts": registered}
