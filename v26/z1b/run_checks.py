#!/usr/bin/env python3
"""v26-Z1b core schema contract checks.

Runs the bare catalog DDL in a disposable PostgreSQL cluster selected only
through v26/toolchain-lock.toml [postgresql].bin_dir, compares physical shape
with the independent machine-readable inventory in logical-schemas-v0.md, and
asserts each enumerated negative case is rejected.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import tomllib
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
SQL_PATH = ROOT / "v26/contracts/schema/0001_pgagent_wasm_catalog.sql"
LOGICAL_PATH = ROOT / "v26/contracts/schema/logical-schemas-v0.md"
README_PATH = ROOT / "v26/z1b/README.md"
LOCK_PATH = ROOT / "v26/toolchain-lock.toml"
DB_NAME = "z1b_contract_check"
QUERY_LOG_CAP = 256

DIGEST_INPUTS = [
    "v26/contracts/schema/0001_pgagent_wasm_catalog.sql",
    "v26/contracts/schema/logical-schemas-v0.md",
    "v26/z1b/run_checks.py",
    "v26/z1b/README.md",
    "v26/toolchain-lock.toml",
]

RECEIPT_FIELDS = [
    "artifact_digest",
    "source_digest",
    "cwasm_digest",
    "engine_fingerprint",
    "compiler_options_digest",
    "approval_id",
    "build_attestation_id",
    "abi_version",
    "execution_id",
    "attempt",
    "input_hash",
    "output_hash",
    "fuel_consumed",
    "budget_usage",
]

BUDGET_FIELDS = [
    "wall_clock_deadline",
    "fuel_limit",
    "guest_memory_limit",
    "table_limit",
    "host_sql_time_limit",
    "host_sql_row_limit",
    "host_sql_bytes_limit",
    "input_bytes_limit",
    "output_bytes_limit",
    "compile_time_limit",
    "instantiation_time_limit",
    "serialization_bytes_limit",
    "max_nesting_depth",
]

EXPECTED_TABLES = [
    "artifact",
    "artifact_build",
    "artifact_approval",
    "artifact_build_attestation",
    "step_receipt",
    "step_receipt_query_log",
]

COMPOSITION_WORDS = ("fiber", "episode", "pin", "inverse")
ALLOWED_RECEIPT_FK_TABLES = {
    "artifact",
    "artifact_build",
    "artifact_approval",
    "artifact_build_attestation",
}


class CheckFailure(RuntimeError):
    pass


def compact(text: str, limit: int = 400) -> str:
    value = " ".join(text.strip().split())
    if len(value) > limit:
        return value[: limit - 1] + "…"
    return value


def scrub_pg_env() -> dict[str, str]:
    env = os.environ.copy()
    return {key: value for key, value in env.items() if not key.startswith("PG")}


def run(argv: list[str], *, input_text: str | None = None, timeout: int = 30) -> dict[str, Any]:
    try:
        done = subprocess.run(
            argv,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=scrub_pg_env(),
            check=False,
        )
        return {
            "exit": done.returncode,
            "stdout": done.stdout,
            "stderr": done.stderr,
            "text": done.stdout + done.stderr,
        }
    except FileNotFoundError as exc:
        return {"exit": 127, "stdout": "", "stderr": str(exc), "text": str(exc)}
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout if isinstance(exc.stdout, str) else ""
        err = exc.stderr if isinstance(exc.stderr, str) else ""
        return {"exit": 124, "stdout": out, "stderr": err, "text": out + err}


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckFailure(message)


def extract_json_block(text: str, marker: str) -> dict[str, Any]:
    pattern = rf"```{re.escape(marker)}\n(.*?)\n```"
    matches = re.findall(pattern, text, flags=re.S)
    require(len(matches) == 1, f"{marker}: expected exactly one machine block, found {len(matches)}")
    try:
        value = json.loads(matches[0])
    except json.JSONDecodeError as exc:
        raise CheckFailure(f"{marker}: invalid JSON: {exc}") from exc
    require(isinstance(value, dict), f"{marker}: top-level JSON must be an object")
    return value


def extract_table_block(sql_text: str, table_name: str) -> str:
    marker = f"CREATE TABLE IF NOT EXISTS pgagent_wasm.{table_name} ("
    start = sql_text.find(marker)
    require(start >= 0, f"DDL missing create-table block for {table_name}")
    end = sql_text.find("\n);\n", start)
    require(end >= 0, f"DDL create-table block for {table_name} is not terminated")
    return sql_text[start:end + len("\n);\n")]


def load_lock() -> tuple[dict[str, Any], Path]:
    with LOCK_PATH.open("rb") as fh:
        lock = tomllib.load(fh)
    pg = lock.get("postgresql")
    require(isinstance(pg, dict), "toolchain lock missing [postgresql]")
    require(pg.get("status") == "available", "toolchain lock postgresql.status is not available")
    require(isinstance(pg.get("version"), str) and bool(pg.get("version")), "toolchain lock postgresql.version missing")
    bin_dir_value = pg.get("bin_dir")
    require(isinstance(bin_dir_value, str) and bin_dir_value, "toolchain lock postgresql.bin_dir missing")
    bin_dir = (ROOT / bin_dir_value).resolve()
    return pg, bin_dir


def verify_postgresql_toolchain(pg: dict[str, Any], bin_dir: Path) -> None:
    required = ["postgres", "initdb", "pg_ctl", "psql", "pg_config"]
    missing = [name for name in required if not (bin_dir / name).is_file() or not os.access(bin_dir / name, os.X_OK)]
    require(not missing, f"locked PostgreSQL bin_dir missing executables: {', '.join(missing)}")
    checks = [
        ("postgres", "server_version_output"),
        ("psql", "client_version_output"),
        ("pg_config", "pg_config_version_output"),
    ]
    for exe, key in checks:
        result = run([str(bin_dir / exe), "--version"], timeout=10)
        expected = pg.get(key)
        require(result["exit"] == 0, f"{exe} --version failed: {compact(result['text'])}")
        require(result["stdout"].strip() == expected, f"{exe} --version mismatch: expected {expected!r}, got {result['stdout'].strip()!r}")


def static_contract_checks(sql_text: str, logical_text: str) -> dict[str, Any]:
    require("**v0-draft**" in logical_text, "logical schema missing v0-draft signature marker")
    require("Z2 裁决 envelope 物理编码" in logical_text, "logical schema missing Z2 upgrade declaration")
    require("写者无 schema 定义权" in logical_text or "写者无schema定义权" in logical_text, "logical schema missing writer-no-schema-authority statement")
    require("pgagent_wasm_loader" in logical_text and "pgagent_wasm_receipt_writer" in logical_text, "logical schema missing role separation")
    require("二者不是同一角色" in logical_text, "logical schema does not explicitly separate execute_step and receipt roles")
    require("TB1.9" in logical_text and "TB3.2" in logical_text, "logical schema missing Z5 receipt transaction-boundary references")
    require("13 个字段" in logical_text, "logical schema must acknowledge pgwasm §5 has 13 budget fields")
    require("D-Z1b-QUERYLOG-01" in logical_text, "logical schema missing named query-log deviation D-Z1b-QUERYLOG-01")
    require("D-Z1b-BUILDER-02" in logical_text, "logical schema missing named builder deviation D-Z1b-BUILDER-02")
    require("D-Z1b-BUDGET-USAGE-03" in logical_text, "logical schema missing named budget-usage deviation D-Z1b-BUDGET-USAGE-03")
    require("TB1.10" in logical_text and "TB4.1" in logical_text and "TB4.2" in logical_text and "TB4.3" in logical_text, "logical schema missing required Z5 clause references")

    header = logical_text.split("## 文件头：digest 输入全集", 1)[1].split("## 1.", 1)[0]
    digest_entries = re.findall(r"^\d+\. `([^`]+)`", header, flags=re.M)
    require(digest_entries == DIGEST_INPUTS, f"digest input list mismatch: {digest_entries!r}")

    inventory = extract_json_block(logical_text, "json-z1b-field-inventory")
    budget = extract_json_block(logical_text, "json-z1b-budget-context")
    capability = extract_json_block(logical_text, "json-z1b-capability-context")
    typed_error = extract_json_block(logical_text, "json-z1b-typed-error")
    envelope = extract_json_block(logical_text, "json-z1b-envelope-outcome")

    require(inventory.get("version") == "v0-draft", "field inventory is not v0-draft")
    require(inventory.get("schema") == "pgagent_wasm", "field inventory schema mismatch")
    require(inventory.get("core_tables") == EXPECTED_TABLES[:5], "core table list mismatch")
    require(inventory.get("auxiliary_tables") == ["step_receipt_query_log"], "auxiliary table list mismatch")
    inventory_tables = {table["name"]: table for table in inventory.get("tables", []) if isinstance(table, dict)}
    require(set(inventory_tables) == set(EXPECTED_TABLES), f"inventory table set mismatch: {sorted(inventory_tables)}")
    receipt = inventory_tables["step_receipt"]
    require([col["name"] for col in receipt["columns"]] == RECEIPT_FIELDS, "receipt inventory does not match pgwasm §8 field set/order")
    require(receipt["primary_key"] == ["execution_id", "attempt"], "receipt primary key inventory mismatch")

    require(budget.get("field_count") == 13, "budget_context machine block field_count must be 13")
    budget_names = [field["name"] for field in budget.get("fields", [])]
    require(budget_names == BUDGET_FIELDS, f"budget_context fields mismatch: {budget_names!r}")
    require(all(field.get("required") is True for field in budget.get("fields", [])), "budget fields must all be required")
    require(budget.get("usage_accounting") == "child_actual_usage_counts_against_parent_balance", "budget usage accounting rule missing")
    require(budget["fields"][0].get("meet") == "earlier", "wall_clock_deadline meet must be earlier")
    require(all(field.get("meet") == "min" for field in budget["fields"][1:]), "numeric budget fields must use min meet")

    require(capability.get("sql_function_name_is_credential") is False, "capability context must deny SQL function name as credential")
    cap_fields = [field["name"] for field in capability.get("fields", [])]
    require(cap_fields == ["opaque_handle", "granted_capabilities", "execution_identity", "audit_attribution"], "capability_context field list mismatch")

    values = [item.get("value", "") for item in typed_error.get("enum_values", [])]
    require(len(values) == 7 and len(set(values)) == 7, "typed_error enum must contain exactly seven unique values")
    require(all(isinstance(item.get("parent_may_swallow"), bool) for item in typed_error.get("enum_values", [])), "typed_error entries must explicitly answer parent_may_swallow")
    forbidden_values = [value for value in values if re.search(r"cancel|fatal|abort", value, flags=re.I)]
    require(not forbidden_values, f"typed_error enum contains forbidden cancel/fatal/abort values: {forbidden_values!r}")

    envelope_fields = [field["name"] for field in envelope.get("required_logical_fields", [])]
    for required_field in ["step_index", "input_ref", "generation", "content_hash", "manifest_digest", "outcome"]:
        require(required_field in envelope_fields, f"envelope missing required logical field {required_field}")
    require(envelope.get("physical_encoding") == "pending_z2_decision", "envelope physical encoding must remain pending Z2")

    require("pgagent_wasm_loader" in sql_text and "pgagent_wasm_receipt_writer" in sql_text, "DDL comments must register logical loader/receipt-writer roles")
    sql_code = "\n".join(line for line in sql_text.splitlines() if not line.lstrip().startswith("--"))
    require(not re.search(r"\bCREATE\s+(?:OR\s+REPLACE\s+)?(?:FUNCTION|TRIGGER)\b", sql_code, flags=re.I), "DDL must not create functions or triggers")
    require(not re.search(r"\bCREATE\s+(?:POLICY|RULE)\b", sql_code, flags=re.I), "DDL must not create policies or rules")
    require(not re.search(r"\b(?:CREATE\s+ROLE|GRANT\b|REVOKE\b)", sql_code, flags=re.I), "DDL must not implement roles or grants")
    tables = re.findall(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+pgagent_wasm\.([a-z_]+)", sql_code, flags=re.I)
    require(tables == EXPECTED_TABLES, f"DDL create-table sequence mismatch: {tables!r}")
    forbidden_tables = [name for name in tables if any(re.search(rf"(^|_){word}(_|$)", name) for word in COMPOSITION_WORDS)]
    require(not forbidden_tables, f"DDL creates composition-side tables: {forbidden_tables!r}")

    digest_columns = {
        "artifact": ["artifact_digest", "source_digest", "descriptor_digest"],
        "artifact_build": ["artifact_digest", "engine_fingerprint", "compiler_options_digest", "cwasm_digest"],
        "artifact_approval": ["artifact_digest", "build_policy_digest"],
        "artifact_build_attestation": ["artifact_digest", "engine_fingerprint", "compiler_options_digest", "cwasm_digest"],
        "step_receipt": ["artifact_digest", "source_digest", "cwasm_digest", "engine_fingerprint", "compiler_options_digest", "input_hash", "output_hash"],
        "step_receipt_query_log": ["query_handle_digest", "params_hash", "result_hash", "snapshot_evidence_digest"],
    }
    missing_digest_checks: list[str] = []
    for table_name, columns in digest_columns.items():
        block = extract_table_block(sql_text, table_name)
        for column in columns:
            fragment = column + " ~ '^[0-9a-f]" + "{64}$'"
            if fragment not in block:
                missing_digest_checks.append(f"{table_name}.{column}")
    require(not missing_digest_checks, "missing fixed sha256-hex digest constraints: " + ", ".join(missing_digest_checks))
    query_log_block = extract_table_block(sql_text, "step_receipt_query_log")
    require(f"query_seq >= 0 AND query_seq < {QUERY_LOG_CAP}" in query_log_block, "query-log structural cap constraint missing or mismatched")
    receipt_ddl_block = extract_table_block(sql_text, "step_receipt")
    require("octet_length(budget_usage::text) <= 1024" in receipt_ddl_block, "budget_usage structural size cap missing")
    require("encode(sha256(source_blob), 'hex') = source_digest" in extract_table_block(sql_text, "artifact"), "artifact inline source digest binding missing")
    require("encode(sha256(cwasm_blob), 'hex') = cwasm_digest" in extract_table_block(sql_text, "artifact_build"), "artifact_build inline cwasm digest binding missing")

    receipt_block = extract_table_block(sql_text, "step_receipt").lower()
    fk_refs = re.findall(r"references\s+pgagent_wasm\.([a-z_]+)", receipt_block)
    require(set(fk_refs) <= ALLOWED_RECEIPT_FK_TABLES, f"receipt SQL has non-artifact-chain FK targets: {sorted(set(fk_refs) - ALLOWED_RECEIPT_FK_TABLES)}")
    for word in COMPOSITION_WORDS:
        require(not re.search(rf"references\s+[^\n;]*{word}", receipt_block), f"receipt SQL appears to reference composition object containing {word!r}")

    return {
        "inventory": inventory,
        "budget": budget,
        "capability": capability,
        "typed_error": typed_error,
        "envelope": envelope,
    }


class ScratchPostgres:
    def __init__(self, bin_dir: Path):
        self.bin_dir = bin_dir
        self.tmp: tempfile.TemporaryDirectory[str] | None = None
        self.root: Path | None = None
        self.data: Path | None = None
        self.sock: Path | None = None
        self.port = 0
        self.started = False

    def _stop_postmaster(self) -> str:
        if not self.data or not (self.data / "postmaster.pid").exists():
            return ""
        stop = run([
            str(self.bin_dir / "pg_ctl"),
            "-w", "-t", "20",
            "-D", str(self.data),
            "-m", "fast",
            "stop",
        ], timeout=30)
        if stop["exit"] != 0 and (self.data / "postmaster.pid").exists():
            stop = run([
                str(self.bin_dir / "pg_ctl"),
                "-w", "-t", "10",
                "-D", str(self.data),
                "-m", "immediate",
                "stop",
            ], timeout=20)
        if stop["exit"] != 0 or (self.data / "postmaster.pid").exists():
            return "scratch postmaster cleanup failed: " + compact(stop["text"])
        return ""

    def __enter__(self) -> "ScratchPostgres":
        self.tmp = tempfile.TemporaryDirectory(prefix="v26-z1b-pg-")
        try:
            self.root = Path(self.tmp.name)
            self.data = self.root / "data"
            self.sock = self.root / "sock"
            self.sock.mkdir()
            probe = socket.socket()
            probe.bind(("127.0.0.1", 0))
            self.port = int(probe.getsockname()[1])
            probe.close()

            initdb = run([
                str(self.bin_dir / "initdb"),
                "-D", str(self.data),
                "--no-locale",
                "-E", "UTF8",
                "-U", "postgres",
            ], timeout=40)
            require(initdb["exit"] == 0, f"initdb failed: {compact(initdb['text'])}")

            sock_sql = str(self.sock).replace("'", "''")
            with (self.data / "postgresql.conf").open("a", encoding="utf-8") as conf:
                conf.write("\nlisten_addresses = ''\n")
                conf.write(f"unix_socket_directories = '{sock_sql}'\n")
                conf.write(f"port = {self.port}\n")
            start = run([
                str(self.bin_dir / "pg_ctl"),
                "-w", "-t", "25",
                "-D", str(self.data),
                "-l", str(self.root / "postgres.log"),
                "start",
            ], timeout=35)
            if start["exit"] != 0:
                log_path = self.root / "postgres.log"
                log = log_path.read_text(errors="replace") if log_path.exists() else ""
                raise CheckFailure("pg_ctl start failed: " + compact(start["text"] + "\n" + log))
            self.started = True
            return self
        except Exception:
            cleanup_error = self._stop_postmaster()
            if self.tmp:
                self.tmp.cleanup()
            if cleanup_error:
                print("scratch cleanup note after startup failure: " + cleanup_error, file=sys.stderr)
            raise

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        cleanup_error = self._stop_postmaster()
        if self.tmp:
            self.tmp.cleanup()
        if cleanup_error:
            if exc_type is None:
                raise CheckFailure(cleanup_error)
            print("scratch cleanup note: " + cleanup_error, file=sys.stderr)

    def psql(self, database: str, sql: str, *, tuples_only: bool = False, timeout: int = 30) -> dict[str, Any]:
        assert self.sock is not None
        argv = [
            str(self.bin_dir / "psql"),
            "-h", str(self.sock),
            "-p", str(self.port),
            "-U", "postgres",
            "-d", database,
            "-X",
            "-v", "ON_ERROR_STOP=1",
        ]
        if tuples_only:
            argv.extend(["-qAt"])
        argv.extend(["-f", "-"])
        return run(argv, input_text=sql, timeout=timeout)

    def psql_file(self, database: str, path: Path, *, timeout: int = 30) -> dict[str, Any]:
        assert self.sock is not None
        return run([
            str(self.bin_dir / "psql"),
            "-h", str(self.sock),
            "-p", str(self.port),
            "-U", "postgres",
            "-d", database,
            "-X",
            "-v", "ON_ERROR_STOP=1",
            "-f", str(path),
        ], timeout=timeout)

    def query_json(self, database: str, sql: str) -> Any:
        result = self.psql(database, sql, tuples_only=True)
        require(result["exit"] == 0, f"json query failed: {compact(result['text'])}")
        output = result["stdout"].strip()
        require(output, "json query returned empty output")
        try:
            return json.loads(output)
        except json.JSONDecodeError as exc:
            raise CheckFailure(f"json query returned invalid JSON: {compact(output)}") from exc


def compare_shape(pg: ScratchPostgres, inventory: dict[str, Any]) -> None:
    columns = pg.query_json(DB_NAME, r"""
SELECT coalesce(json_agg(json_build_object(
  'table', table_name,
  'column', column_name,
  'type', data_type,
  'nullable', is_nullable,
  'position', ordinal_position
) ORDER BY table_name, ordinal_position)::text, '[]')
FROM information_schema.columns
WHERE table_schema = 'pgagent_wasm';
""")
    actual_tables: dict[str, list[dict[str, Any]]] = {}
    for row in columns:
        actual_tables.setdefault(row["table"], []).append(row)
    inventory_tables = {table["name"]: table for table in inventory["tables"]}
    require(set(actual_tables) == set(inventory_tables), f"physical table set mismatch: actual={sorted(actual_tables)} expected={sorted(inventory_tables)}")

    problems: list[str] = []
    for table_name, spec in inventory_tables.items():
        actual_cols = sorted(actual_tables[table_name], key=lambda row: row["position"])
        expected_cols = spec["columns"]
        if [row["column"] for row in actual_cols] != [col["name"] for col in expected_cols]:
            problems.append(f"{table_name}: column order/name mismatch actual={[row['column'] for row in actual_cols]!r} expected={[col['name'] for col in expected_cols]!r}")
            continue
        for actual, expected in zip(actual_cols, expected_cols):
            if actual["type"] != expected["type"]:
                problems.append(f"{table_name}.{actual['column']}: type actual={actual['type']!r} expected={expected['type']!r}")
            actual_not_null = actual["nullable"] == "NO"
            if actual_not_null != expected["not_null"]:
                problems.append(f"{table_name}.{actual['column']}: not_null actual={actual_not_null} expected={expected['not_null']}")

    pk_rows = pg.query_json(DB_NAME, r"""
SELECT coalesce(json_agg(json_build_object(
  'table', c.relname,
  'column', a.attname,
  'position', keys.ordinality
) ORDER BY c.relname, keys.ordinality)::text, '[]')
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN unnest(con.conkey) WITH ORDINALITY AS keys(attnum, ordinality) ON true
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = keys.attnum
WHERE con.contype = 'p' AND n.nspname = 'pgagent_wasm';
""")
    actual_pks: dict[str, list[str]] = {}
    for row in sorted(pk_rows, key=lambda item: (item["table"], item["position"])):
        actual_pks.setdefault(row["table"], []).append(row["column"])
    for table_name, spec in inventory_tables.items():
        if actual_pks.get(table_name) != spec["primary_key"]:
            problems.append(f"{table_name}: primary key actual={actual_pks.get(table_name)!r} expected={spec['primary_key']!r}")
    require(not problems, "shape mismatch:\n" + "\n".join(problems))


def receipt_fk_checks(pg: ScratchPostgres) -> None:
    rows = pg.query_json(DB_NAME, r"""
SELECT coalesce(json_agg(json_build_object(
  'table', c.relname,
  'schema', n.nspname,
  'name', con.conname,
  'referenced_table', rc.relname,
  'referenced_schema', rn.nspname,
  'definition', pg_get_constraintdef(con.oid)
) ORDER BY c.relname, con.conname)::text, '[]')
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_class rc ON rc.oid = con.confrelid
JOIN pg_namespace rn ON rn.oid = rc.relnamespace
WHERE con.contype = 'f' AND n.nspname = 'pgagent_wasm';
""")
    receipt_fks = [row for row in rows if row["table"] == "step_receipt"]
    require(len(receipt_fks) == 4, f"step_receipt must have exactly four artifact-chain FKs, got {len(receipt_fks)}")
    for row in receipt_fks:
        require(row["referenced_schema"] == "pgagent_wasm", f"receipt FK {row['name']} leaves pgagent_wasm schema")
        require(row["referenced_table"] in ALLOWED_RECEIPT_FK_TABLES, f"receipt FK {row['name']} references non-artifact-chain table {row['referenced_table']}")
        lowered = row["definition"].lower()
        for word in COMPOSITION_WORDS:
            require(word not in lowered, f"receipt FK {row['name']} contains composition-side term {word!r}")
    query_log_fks = [row for row in rows if row["table"] == "step_receipt_query_log"]
    require(len(query_log_fks) == 1 and query_log_fks[0]["referenced_table"] == "step_receipt", "query-log child table must reference only step_receipt")


def hex64(ch: str) -> str:
    require(bool(re.fullmatch(r"[0-9a-f]", ch)), "hex64 helper requires one lowercase hex character")
    return ch * 64


ART = hex64("a")
SRC = hashlib.sha256(b"\x00").hexdigest()
DESC = hex64("c")
ENG = hex64("d")
COMP = hex64("e")
CW = hashlib.sha256(b"\x01").hexdigest()
POL = hex64("1")
INP = hex64("2")
OUT = hex64("3")
QH = hex64("4")
PARAMS = hex64("5")
RESULT = hex64("6")
SNAP = hex64("7")
ART2 = hex64("0")
SRC2 = hashlib.sha256(b"\x02").hexdigest()
DESC2 = hex64("9")
MISSING_ART = "deadbeef" * 8
WRONG_CW = "0123456789abcdef" * 4

APPROVAL_ID = "00000000-0000-4000-8000-000000000001"
ATTESTATION_ID = "00000000-0000-4000-8000-000000000002"
EXECUTION_ID = "00000000-0000-4000-8000-000000000010"
APPROVAL2_ID = "00000000-0000-4000-8000-000000000011"
BUILDER = "builder-test-1"


def positive_fixture_sql() -> str:
    return f"""
INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('{ART}', '{SRC}', '\\x00'::bytea, NULL, '{{"kind":"z1b-positive-fixture"}}'::jsonb, '{DESC}', 'registered');

INSERT INTO pgagent_wasm.artifact_build
  (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, cwasm_blob, cwasm_ref, build_status)
VALUES
  ('{ART}', '{ENG}', '{COMP}', '{CW}', '\\x01'::bytea, NULL, 'built');

INSERT INTO pgagent_wasm.artifact_approval
  (approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, approved_builder_identity)
VALUES
  ('{APPROVAL_ID}', '{ART}', 'owner-test', '2026-12-03T00:00:00+00:00'::timestamptz, 'policy-v0', '{POL}', '{BUILDER}');

INSERT INTO pgagent_wasm.artifact_build_attestation
  (attestation_id, artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, artifact_approval_id, builder_identity, created_at)
VALUES
  ('{ATTESTATION_ID}', '{ART}', '{ENG}', '{COMP}', '{CW}', '{APPROVAL_ID}', '{BUILDER}', '2026-12-03T00:00:01+00:00'::timestamptz);

INSERT INTO pgagent_wasm.step_receipt
  (artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest,
   approval_id, build_attestation_id, abi_version, execution_id, attempt,
   input_hash, output_hash, fuel_consumed, budget_usage)
VALUES
  ('{ART}', '{SRC}', '{CW}', '{ENG}', '{COMP}',
   '{APPROVAL_ID}', '{ATTESTATION_ID}', 'fiber@0.1.0', '{EXECUTION_ID}', 1,
   '{INP}', '{OUT}', 7, '{{"fuel_consumed":7}}'::jsonb);

INSERT INTO pgagent_wasm.step_receipt_query_log
  (execution_id, attempt, query_seq, query_handle_digest, params_hash, result_hash, row_count, bytes, snapshot_evidence_digest)
VALUES
  ('{EXECUTION_ID}', 1, 0, '{QH}', '{PARAMS}', '{RESULT}', 1, 32, '{SNAP}');

INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('{ART2}', '{SRC2}', '\\x02'::bytea, NULL, '{{"kind":"z1b-second-artifact"}}'::jsonb, '{DESC2}', 'registered');

INSERT INTO pgagent_wasm.artifact_approval
  (approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, approved_builder_identity)
VALUES
  ('{APPROVAL2_ID}', '{ART2}', 'owner-test', '2026-12-03T00:00:02+00:00'::timestamptz, 'policy-v0', '{POL}', '{BUILDER}');
"""


def attestation_insert(attestation_id: str, artifact: str = ART, eng: str = ENG, comp: str = COMP, cwasm: str = CW, approval: str = APPROVAL_ID, builder: str = BUILDER) -> str:
    return f"""
INSERT INTO pgagent_wasm.artifact_build_attestation
  (attestation_id, artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, artifact_approval_id, builder_identity, created_at)
VALUES
  ('{attestation_id}', '{artifact}', '{eng}', '{comp}', '{cwasm}', '{approval}', '{builder}', '2026-12-03T00:01:00+00:00'::timestamptz);
"""


def negative_cases() -> list[tuple[str, str, str]]:
    duplicate_receipt = f"""
INSERT INTO pgagent_wasm.step_receipt
  (artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest,
   approval_id, build_attestation_id, abi_version, execution_id, attempt,
   input_hash, output_hash, fuel_consumed, budget_usage)
VALUES
  ('{ART}', '{SRC}', '{CW}', '{ENG}', '{COMP}',
   '{APPROVAL_ID}', '{ATTESTATION_ID}', 'fiber@0.1.0', '{EXECUTION_ID}', 1,
   '{INP}', '{QH}', 8, '{{"fuel_consumed":8}}'::jsonb);
"""
    query_cap = f"""
INSERT INTO pgagent_wasm.step_receipt_query_log
  (execution_id, attempt, query_seq, query_handle_digest, params_hash, result_hash, row_count, bytes, snapshot_evidence_digest)
VALUES
  ('{EXECUTION_ID}', 1, {QUERY_LOG_CAP}, '{QH}', '{PARAMS}', '{RESULT}', 1, 32, '{SNAP}');
"""
    short_digest_artifact = f"""
INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('abc', '{SRC}', NULL, 'fixture-ref', '{{}}'::jsonb, '{DESC}', 'registered');
"""
    bad_charset_artifact = f"""
INSERT INTO pgagent_wasm.artifact
  (artifact_digest, source_digest, source_blob, source_ref, descriptor, descriptor_digest, status)
VALUES
  ('{'A' * 64}', '{SRC}', NULL, 'fixture-ref', '{{}}'::jsonb, '{DESC}', 'registered');
"""
    build_missing_artifact = f"""
INSERT INTO pgagent_wasm.artifact_build
  (artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, cwasm_blob, cwasm_ref, build_status)
VALUES
  ('{MISSING_ART}', '{ENG}', '{COMP}', '{CW}', NULL, 'fixture-ref', 'built');
"""
    approval_missing_artifact = f"""
INSERT INTO pgagent_wasm.artifact_approval
  (approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, approved_builder_identity)
VALUES
  ('00000000-0000-4000-8000-000000000021', '{MISSING_ART}', 'owner-test', '2026-12-03T00:01:01+00:00'::timestamptz, 'policy-v0', '{POL}', '{BUILDER}');
"""
    wrong_source_receipt = f"""
INSERT INTO pgagent_wasm.step_receipt
  (artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest,
   approval_id, build_attestation_id, abi_version, execution_id, attempt,
   input_hash, output_hash, fuel_consumed, budget_usage)
VALUES
  ('{ART}', '{QH}', '{CW}', '{ENG}', '{COMP}',
   '{APPROVAL_ID}', '{ATTESTATION_ID}', 'fiber@0.1.0', '00000000-0000-4000-8000-000000000012', 1,
   '{INP}', '{OUT}', 7, '{{"fuel_consumed":7}}'::jsonb);
"""
    wrong_cwasm_receipt = f"""
INSERT INTO pgagent_wasm.step_receipt
  (artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest,
   approval_id, build_attestation_id, abi_version, execution_id, attempt,
   input_hash, output_hash, fuel_consumed, budget_usage)
VALUES
  ('{ART}', '{SRC}', '{WRONG_CW}', '{ENG}', '{COMP}',
   '{APPROVAL_ID}', '{ATTESTATION_ID}', 'fiber@0.1.0', '00000000-0000-4000-8000-000000000013', 1,
   '{INP}', '{OUT}', 7, '{{"fuel_consumed":7}}'::jsonb);
"""
    return [
        ("attestation references nonexistent approval", attestation_insert("00000000-0000-4000-8000-000000000022", approval="00000000-0000-4000-8000-000000000099"), "artifact_build_attestation_exact_approval_builder_fk"),
        ("attestation references nonexistent build", attestation_insert("00000000-0000-4000-8000-000000000023", cwasm=WRONG_CW), "artifact_build_attestation_exact_build_fk"),
        ("build references nonexistent artifact", build_missing_artifact, "artifact_build_artifact_fk"),
        ("approval references nonexistent artifact", approval_missing_artifact, "artifact_approval_artifact_fk"),
        ("digest length error", short_digest_artifact, "artifact_digest_is_sha256_hex"),
        ("digest charset error", bad_charset_artifact, "artifact_digest_is_sha256_hex"),
        ("builder identity mismatches attestation approval binding", attestation_insert("00000000-0000-4000-8000-000000000024", builder="builder-test-2"), "artifact_build_attestation_exact_approval_builder_fk"),
        ("approval/build artifact mismatch", attestation_insert("00000000-0000-4000-8000-000000000025", approval=APPROVAL2_ID), "artifact_build_attestation_exact_approval_builder_fk"),
        ("receipt source digest mismatches artifact coordinate", wrong_source_receipt, "step_receipt_exact_artifact_source_fk"),
        ("receipt cwasm digest mismatches build coordinate", wrong_cwasm_receipt, "step_receipt_exact_build_fk"),
        ("duplicate receipt same execution_id and attempt", duplicate_receipt, "step_receipt_pkey"),
        ("query-log structural cap", query_cap, "step_receipt_query_log_seq_cap"),
    ]


def run_negative_cases(pg: ScratchPostgres) -> list[str]:
    failures: list[str] = []
    for label, sql, fragment in negative_cases():
        result = pg.psql(DB_NAME, sql)
        if result["exit"] == 0:
            failures.append(f"{label}: INSERT unexpectedly succeeded")
        elif fragment not in result["text"]:
            failures.append(f"{label}: failed but not by expected constraint {fragment!r}: {compact(result['text'])}")
    return failures


def contract_digest() -> str:
    composite = hashlib.sha256()
    for rel in DIGEST_INPUTS:
        path = ROOT / rel
        data = path.read_bytes()
        require(b"\r\n" not in data and b"\r" not in data, f"{rel}: digest input is not LF-only")
        file_digest = hashlib.sha256(data).digest()
        composite.update(rel.encode("utf-8"))
        composite.update(b"\0")
        composite.update(file_digest)
        composite.update(b"\n")
    return composite.hexdigest()


def main() -> int:
    try:
        require(SQL_PATH.is_file(), f"missing {SQL_PATH}")
        require(LOGICAL_PATH.is_file(), f"missing {LOGICAL_PATH}")
        require(README_PATH.is_file(), f"missing {README_PATH}; write README before running gate")
        sql_text = SQL_PATH.read_text(encoding="utf-8")
        logical_text = LOGICAL_PATH.read_text(encoding="utf-8")
        static = static_contract_checks(sql_text, logical_text)
        print("CHECK static_contract ok")

        pg_cfg, bin_dir = load_lock()
        verify_postgresql_toolchain(pg_cfg, bin_dir)
        print(f"CHECK locked_postgresql ok bin_dir={bin_dir}")

        with ScratchPostgres(bin_dir) as pg:
            drop = pg.psql("postgres", f"DROP DATABASE IF EXISTS {DB_NAME};")
            require(drop["exit"] == 0, f"drop database failed: {compact(drop['text'])}")
            create = pg.psql("postgres", f"CREATE DATABASE {DB_NAME};")
            require(create["exit"] == 0, f"create database failed: {compact(create['text'])}")

            first = pg.psql_file(DB_NAME, SQL_PATH, timeout=30)
            require(first["exit"] == 0, f"first DDL install failed: {compact(first['text'])}")
            second = pg.psql_file(DB_NAME, SQL_PATH, timeout=30)
            require(second["exit"] == 0, f"repeat DDL install failed: {compact(second['text'])}")
            print("CHECK ddl_install_reinstall ok")

            compare_shape(pg, static["inventory"])
            print("CHECK logical_inventory_shape ok")

            receipt_fk_checks(pg)
            print("CHECK receipt_no_composition_fk ok")

            fixture = pg.psql(DB_NAME, positive_fixture_sql())
            require(fixture["exit"] == 0, f"positive trust-chain fixture failed: {compact(fixture['text'])}")
            print("CHECK positive_trust_chain ok")

            negative_failures = run_negative_cases(pg)
            require(not negative_failures, "negative case failures:\n" + "\n".join(negative_failures))
            print(f"CHECK negative_cases ok count={len(negative_cases())}")

        digest = contract_digest()
        print(f"CHECK digest_inputs ok count={len(DIGEST_INPUTS)}")
        print(f"CONTRACT_DIGEST {digest}")
        print("RESULT PASS")
        return 0
    except CheckFailure as exc:
        print(f"RESULT FAIL {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
