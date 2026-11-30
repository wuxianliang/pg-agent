"""Single-statement read-only SQL guard (blueprint §14.2)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable

from ..domain.canonical import sha256_hex
from ..domain.errors import CogcodeError, ErrorCode

__all__ = ["QueryLimits", "validate_read_only", "ALLOWED_STATEMENT_TYPES"]

_DENY_FUNCTIONS = frozenset({
    "read_csv", "read_csv_auto", "read_parquet", "parquet_scan",
    "parquet_metadata", "parquet_schema", "read_json", "read_json_auto",
    "read_ndjson", "read_ndjson_auto", "read_text", "read_blob", "glob",
    "sqlite_scan", "sqlite_attach", "postgres_scan", "postgres_attach",
    "iceberg_scan", "delta_scan", "httpfs", "st_read", "read_xlsx",
    "sniff_csv", "read_arrow", "arrow_scan", "getenv", "shell",
    "duckdb_extensions", "load_extension", "install_extension",
})
_DENY_SCHEMAS = frozenset({"pg_catalog", "information_schema", "sqlite_master",
                           "duckdb_catalog", "system"})
_DENY_NODE_TYPES = frozenset({
    "INSERT_NODE", "UPDATE_NODE", "DELETE_NODE", "CREATE_NODE",
    "DROP_NODE", "ALTER_NODE", "ATTACH_NODE", "DETACH_NODE", "PRAGMA_NODE",
    "SET_NODE", "COPY_NODE", "LOAD_NODE", "INSTALL_NODE", "EXPORT_NODE",
    "IMPORT_NODE", "CALL_NODE", "VACUUM_NODE", "CHECKPOINT_NODE",
    "TRANSACTION_NODE",
})
ALLOWED_STATEMENT_TYPES = frozenset({"SELECT"})
_WHITESPACE = re.compile(r"^\s*$")


@dataclass(frozen=True)
class QueryLimits:
    max_sql_bytes: int = 16_384
    max_rows: int = 1000
    max_result_bytes: int = 1_048_576
    timeout_s: float = 5.0

    def __post_init__(self) -> None:
        if not 1 <= self.max_sql_bytes <= 1_048_576:
            raise ValueError("max_sql_bytes")
        if not 1 <= self.max_rows <= 100_000:
            raise ValueError("max_rows")
        if not 1 <= self.max_result_bytes <= 64 * 1024 * 1024:
            raise ValueError("max_result_bytes")
        if not 0 < self.timeout_s <= 60:
            raise ValueError("timeout_s")


def _reject(message: str, path: str = "$.sql") -> CogcodeError:
    return CogcodeError(ErrorCode.UNAUTHORIZED, message, path=path)


def _walk(node: Any, *, ctes: set[str], allowed: frozenset[str]) -> None:
    if isinstance(node, list):
        for item in node:
            _walk(item, ctes=ctes, allowed=allowed)
        return
    if not isinstance(node, dict):
        return
    node_type = node.get("type")
    if node_type in _DENY_NODE_TYPES:
        raise _reject("read-only query rejected: statement node is not SELECT")
    if node.get("class") == "BASE_TABLE" or node_type == "BASE_TABLE":
        table = node.get("table_name")
        schema = node.get("schema_name") or ""
        catalog = node.get("catalog_name") or ""
        if schema and schema not in ("main",):
            raise _reject("schema-qualified table is not allowed")
        if catalog:
            raise _reject("catalog-qualified table is not allowed")
        if table not in allowed and table not in ctes:
            raise _reject(f"table is not in the read-only allowlist: {table}")
    if node.get("class") == "FUNCTION" or node_type == "FUNCTION":
        function = str(node.get("function_name") or "").lower()
        if function in _DENY_FUNCTIONS:
            raise _reject(f"external function is not allowed: {function}")
        schema = node.get("schema") or ""
        if schema and schema not in ("main",):
            raise _reject("schema-qualified function is not allowed")
        if function in _DENY_SCHEMAS:
            raise _reject("system function is not allowed")
    if "cte_map" in node and isinstance(node["cte_map"], dict):
        for item in node["cte_map"].get("map") or ():
            if isinstance(item, dict) and isinstance(item.get("key"), str):
                ctes.add(item["key"])
    for value in node.values():
        _walk(value, ctes=ctes, allowed=allowed)


def _cte_names(ast: dict[str, Any]) -> set[str]:
    names: set[str] = set()

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        if not isinstance(node, dict):
            return
        cte_map = node.get("cte_map")
        if isinstance(cte_map, dict):
            for item in cte_map.get("map") or ():
                if isinstance(item, dict) and isinstance(item.get("key"), str):
                    names.add(item["key"])
        for value in node.values():
            walk(value)

    walk(ast)
    return names


def validate_read_only(sql: str, allowed_objects: Iterable[str],
                       limits: QueryLimits = QueryLimits()) -> str:
    if not isinstance(sql, str):
        raise _reject("SQL must be a string")
    if not sql.strip() or _WHITESPACE.match(sql):
        raise _reject("empty SQL")
    if "\x00" in sql:
        raise _reject("NUL in SQL")
    encoded = sql.encode("utf-8")
    if len(encoded) > limits.max_sql_bytes:
        raise _reject("SQL exceeds the byte limit")
    allowed = frozenset(allowed_objects)
    import duckdb
    try:
        statements = duckdb.extract_statements(sql)
    except Exception:  # noqa: BLE001 - parser failure is a stable rejection
        raise _reject("SQL could not be parsed") from None
    if len(statements) != 1:
        raise _reject("exactly one SQL statement is required")
    statement = statements[0]
    statement_type = getattr(getattr(statement, "type", None), "name", "")
    if statement_type not in ALLOWED_STATEMENT_TYPES:
        raise _reject(f"statement type is not allowed: {statement_type}")
    connection = duckdb.connect()
    try:
        raw = connection.execute("select json_serialize_sql(?)", [sql]).fetchone()
    except Exception:  # noqa: BLE001
        raise _reject("SQL AST could not be produced") from None
    finally:
        connection.close()
    if not raw or not raw[0]:
        raise _reject("empty SQL AST")
    try:
        ast = json.loads(raw[0])
    except (TypeError, ValueError):
        raise _reject("SQL AST is not JSON") from None
    if ast.get("error"):
        raise _reject("SQL AST contains an error")
    statements_ast = ast.get("statements") or []
    if len(statements_ast) != 1:
        raise _reject("exactly one SQL statement is required")
    node = statements_ast[0].get("node") if isinstance(statements_ast[0], dict) else None
    if not isinstance(node, dict):
        raise _reject("SQL AST has no statement node")
    if node.get("type") != "SELECT_NODE":
        raise _reject("only a SELECT/WITH query is allowed")
    ctes = _cte_names(ast)
    _walk(node, ctes=set(ctes), allowed=allowed)
    # The root select list and from table are inside ``node``; the CTE bodies
    # are inside ``cte_map`` and are walked above as well.
    return sha256_hex(encoded)
