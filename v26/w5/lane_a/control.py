"""W5 Lane A scratch-cluster control helpers.

These helpers are local narrow-test infrastructure only.  They use the copied
PostgreSQL 18.4 installation over a private Unix socket, never network or a
real provider, and never write authoritative W5 evidence/handoff files.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any, Iterable, Mapping

from .pg_scratch import ScratchPostgres
from .pq_ctypes import (
    CopiedLibpq,
    LibpqConnection,
    LibpqError,
    QueryResult,
    parse_json_text,
    sql_jsonb,
    sql_literal,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
SQL_LOADER = REPO_ROOT / "v26" / "w5" / "sql" / "000_load.sql"
KEY_RE = re.compile(r"^[A-Za-z0-9_.:/-]+$")


class ControlError(RuntimeError):
    pass


def canonical_target_keys(keys: Iterable[str]) -> list[str]:
    ordered = sorted(str(key) for key in keys)
    if not ordered:
        raise ValueError("observed domain must not be empty")
    if len(ordered) != len(set(ordered)):
        raise ValueError("observed domain contains duplicate keys")
    for key in ordered:
        if not KEY_RE.fullmatch(key):
            raise ValueError(f"non-canonical scratch target key: {key!r}")
    return ordered


def canonical_domain_text(keys: Iterable[str]) -> str:
    # Scratch keys are restricted to ASCII without quotes/backslashes, so this
    # is exactly the canonical JSON array binding used by the SQL verifier.
    return "[" + ",".join('"' + key + '"' for key in canonical_target_keys(keys)) + "]"


def canonical_domain_digest(keys: Iterable[str]) -> str:
    return hashlib.sha256(canonical_domain_text(keys).encode("utf-8")).hexdigest()


def stable_digest(value: Any) -> str:
    """Stable scratch-evidence digest for JSON-compatible auditor projections."""
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()


def require_ok(result: QueryResult, label: str) -> QueryResult:
    if not result.ok:
        raise ControlError(
            f"{label} failed: status={result.status_name} sqlstate={result.sqlstate!r} "
            f"error={result.error_message.strip()[:500]!r} fields={result.error_fields!r}"
        )
    return result


def parse_single_json(result: QueryResult, label: str) -> dict[str, Any]:
    require_ok(result, label)
    row = result.first()
    if not row or row[0] is None:
        raise ControlError(f"{label} returned no jsonb row")
    value = parse_json_text(row[0])
    if not isinstance(value, dict):
        raise ControlError(f"{label} returned invalid JSON payload: {row[0][:240]!r}")
    return value


def json_call_sql(function_call: str) -> str:
    return f"SELECT {function_call}"


class W5Scratch:
    """One copied PostgreSQL scratch cluster with W5 Lane A SQL loaded."""

    def __init__(self, *, prefix: str = "v26-w5-lane-a-") -> None:
        self.pg = ScratchPostgres(prefix=prefix)
        self.libpq: CopiedLibpq | None = None
        self.connections: list[LibpqConnection] = []

    def __enter__(self) -> "W5Scratch":
        try:
            self.pg.start()
            self.load_sql()
            self.libpq = CopiedLibpq(self.pg.copied_libpq_path())
            return self
        except Exception:
            self.close()
            raise

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def close(self) -> None:
        for conn in self.connections:
            try:
                conn.close()
            except Exception:
                pass
        self.pg.close()

    def load_sql(self) -> None:
        if not SQL_LOADER.is_file():
            raise ControlError(f"missing SQL loader: {SQL_LOADER}")
        psql = self.pg.install_bin_dir / "psql" if self.pg.install_bin_dir else None
        if psql is None:
            raise ControlError("scratch PostgreSQL installation is not copied yet")
        result = self.pg.evidence.run(
            [
                str(psql),
                "-h",
                str(self.pg.socket_dir),
                "-p",
                str(self.pg.port),
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-XAtq",
                "-v",
                "ON_ERROR_STOP=1",
                "-f",
                str(SQL_LOADER),
            ],
            cwd=REPO_ROOT,
            timeout=30,
        )
        if result.exit_code != 0:
            raise ControlError(
                "W5 Lane A SQL load failed: "
                f"exit={result.exit_code} stderr={result.stderr_text.strip()[:1000]!r}"
            )

    def connect(self, role: str, application_name: str) -> LibpqConnection:
        if self.libpq is None:
            raise ControlError("scratch libpq is not initialized")
        conn = self.libpq.connect(
            socket_dir=self.pg.socket_dir,
            port=self.pg.port,
            dbname="postgres",
            user=role,
            application_name=application_name,
        )
        self.connections.append(conn)
        return conn

    def postgres(self) -> LibpqConnection:
        return self.connect("postgres", "w5lanea_postgres")


def execute_json_function(conn: LibpqConnection, label: str, call: str) -> dict[str, Any]:
    return parse_single_json(conn.execute(json_call_sql(call)), label)


def fixture_call(conn: LibpqConnection, label: str, call: str, *, allow_missing: bool = False) -> dict[str, Any]:
    value = execute_json_function(conn, label, call)
    allowed = {"fixture_written"} | ({"MISSING"} if allow_missing else set())
    if value.get("outcome") not in allowed:
        raise ControlError(f"fixture call {label} rejected: {value!r}")
    return value


def seed_episode(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    *,
    state: str = "Unloading",
    retire_requested: bool = True,
    sealed: bool = False,
    committed_view_digest: str = "cv-fixture",
    episode_version: int = 1,
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "seed_episode",
        "w5spike.w5fx_seed_episode("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(state),
                sql_literal(retire_requested),
                sql_literal(sealed),
                sql_literal(committed_view_digest),
                sql_literal(episode_version),
            ]
        )
        + ")",
    )


def write_target(
    fixture: LibpqConnection,
    key: str,
    owner_effect: str,
    owner_version: int,
    payload: Any,
    target_version: int,
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "write_target",
        "w5spike.w5fx_write_target("
        + ",".join(
            [sql_literal(key), sql_literal(owner_effect), sql_literal(owner_version), sql_jsonb(payload), sql_literal(target_version)]
        )
        + ")",
    )


def update_target(
    fixture: LibpqConnection,
    key: str,
    owner_effect: str,
    owner_version: int,
    payload: Any,
    target_version: int,
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "update_target",
        "w5spike.w5fx_update_target("
        + ",".join(
            [sql_literal(key), sql_literal(owner_effect), sql_literal(owner_version), sql_jsonb(payload), sql_literal(target_version)]
        )
        + ")",
    )


def delete_target(fixture: LibpqConnection, key: str) -> dict[str, Any]:
    return fixture_call(fixture, "delete_target", f"w5spike.w5fx_delete_target({sql_literal(key)})", allow_missing=True)


def inverse_input_hash(fiber: str, episode: str, seq: int, effect_id: str, effect_version: int) -> str:
    body = f"{fiber}|{episode}|{seq}|{effect_id}|{effect_version}"
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def write_inverse(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    effect_id: str,
    effect_version: int,
    keys: Iterable[str],
    restore_state: Mapping[str, Any],
    *,
    input_hash: str | None = None,
    descriptor_digest: str | None = None,
    inverse_kind: str = "pg_native_restore",
) -> dict[str, Any]:
    ordered = canonical_target_keys(keys)
    digest = canonical_domain_digest(ordered)
    actual_input = input_hash or inverse_input_hash(fiber, episode, seq, effect_id, effect_version)
    actual_descriptor = descriptor_digest or hashlib.sha256(
        json.dumps({"effect": effect_id, "version": effect_version, "domain": ordered}, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return fixture_call(
        fixture,
        "write_inverse",
        "w5spike.w5fx_write_inverse("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(seq),
                sql_literal(effect_id),
                sql_literal(effect_version),
                sql_literal(actual_input),
                sql_literal(actual_descriptor),
                sql_jsonb(ordered),
                sql_literal(digest),
                sql_jsonb(dict(restore_state)),
                sql_literal(inverse_kind),
            ]
        )
        + ")",
    )


def inverse_identity(
    fiber: str,
    episode: str,
    seq: int,
    effect_id: str,
    effect_version: int,
    keys: Iterable[str],
) -> tuple[str, str, str]:
    ordered = canonical_target_keys(keys)
    return (
        inverse_input_hash(fiber, episode, seq, effect_id, effect_version),
        hashlib.sha256(
            json.dumps({"effect": effect_id, "version": effect_version, "domain": ordered}, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest(),
        canonical_domain_digest(ordered),
    )


def restore_piece(owner_effect: str, owner_version: int, target_version: int, payload: Any) -> dict[str, Any]:
    return {
        "owner_effect_id": owner_effect,
        "owner_effect_version": owner_version,
        "target_version": target_version,
        "payload": payload,
    }


def consume_inverse_tx(
    owner: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    input_hash: str,
    descriptor_digest: str,
    *,
    force_inverse_error: bool = False,
    cancel_delay_ms: int = 0,
) -> dict[str, Any]:
    """Run one caller-controlled RetirementTx and commit returned facts.

    If the function itself is cancelled or raises, the transaction is rolled
    back and the returned object carries ``query_error`` instead of a result.
    """
    begin = require_ok(owner.execute("BEGIN"), "consume BEGIN")
    call = (
        "w5spike.w5ep_consume_inverse("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(seq),
                sql_literal(input_hash),
                sql_literal(descriptor_digest),
                sql_literal(force_inverse_error),
                sql_literal(cancel_delay_ms),
            ]
        )
        + ")"
    )
    query = owner.execute(json_call_sql(call))
    if not query.ok:
        rollback = owner.execute("ROLLBACK")
        return {
            "result": None,
            "query_error": {
                "status_name": query.status_name,
                "sqlstate": query.sqlstate,
                "error_message": query.error_message.strip(),
                "error_fields": query.error_fields,
            },
            "rollback_ok": rollback.ok,
            "transaction_status_after_rollback": owner.transaction_status_name(),
        }
    try:
        result = parse_single_json(query, "consume_inverse")
    except Exception as exc:  # noqa: BLE001 - rollback before surfacing local parse failure
        rollback = owner.execute("ROLLBACK")
        return {
            "result": None,
            "query_error": {"status_name": "LOCAL_PARSE_ERROR", "sqlstate": None, "error_message": str(exc), "error_fields": {}},
            "rollback_ok": rollback.ok,
            "transaction_status_after_rollback": owner.transaction_status_name(),
        }
    commit = owner.execute("COMMIT")
    if not commit.ok:
        rollback = owner.execute("ROLLBACK")
        return {
            "result": None,
            "query_error": {"status_name": commit.status_name, "sqlstate": commit.sqlstate, "error_message": "COMMIT failed: " + commit.error_message.strip(), "error_fields": commit.error_fields},
            "rollback_ok": rollback.ok,
            "commit_ok": False,
            "transaction_status_after_commit": owner.transaction_status_name(),
        }
    return {
        "result": result,
        "query_error": None,
        "commit_ok": True,
        "commit_error": "",
        "transaction_status_after_commit": owner.transaction_status_name(),
    }


def owner_tx_call(owner: LibpqConnection, label: str, call: str) -> dict[str, Any]:
    """Run one caller-controlled short SQL transaction and commit its returned facts."""
    require_ok(owner.execute("BEGIN"), label + " BEGIN")
    query = owner.execute(json_call_sql(call))
    if not query.ok:
        rollback = owner.execute("ROLLBACK")
        return {
            "result": None,
            "query_error": {
                "status_name": query.status_name,
                "sqlstate": query.sqlstate,
                "error_message": query.error_message.strip(),
                "error_fields": query.error_fields,
            },
            "rollback_ok": rollback.ok,
            "transaction_status_after_rollback": owner.transaction_status_name(),
        }
    try:
        result = parse_single_json(query, label)
    except Exception as exc:  # noqa: BLE001 - rollback before surfacing local parse failure
        rollback = owner.execute("ROLLBACK")
        return {"result": None, "query_error": {"status_name": "LOCAL_PARSE_ERROR", "sqlstate": None, "error_message": str(exc), "error_fields": {}}, "rollback_ok": rollback.ok}
    commit = owner.execute("COMMIT")
    if not commit.ok:
        rollback = owner.execute("ROLLBACK")
        return {"result": None, "query_error": {"status_name": commit.status_name, "sqlstate": commit.sqlstate, "error_message": "COMMIT failed: " + commit.error_message.strip(), "error_fields": commit.error_fields}, "rollback_ok": rollback.ok, "commit_ok": False}
    return {"result": result, "query_error": None, "commit_ok": True, "commit_error": ""}


def compensation_identity_call(
    prefix: str,
    fiber: str,
    episode: str,
    seq: int,
    execution_id: str,
    attempt: int,
    idempotency_key: str,
    input_hash: str,
    fencing_token: int,
    extra_args: Iterable[str] = (),
) -> str:
    return (
        prefix
        + "("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(seq),
                sql_literal(execution_id),
                sql_literal(attempt),
                sql_literal(idempotency_key),
                sql_literal(input_hash),
                sql_literal(fencing_token),
                *list(extra_args),
            ]
        )
        + ")"
    )


def create_compensation_intent_tx(
    owner: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    input_hash: str,
    descriptor_digest: str,
    *,
    execution_id: str,
    attempt: int = 1,
    idempotency_key: str,
    fencing_token: int = 1,
    external_condition_id: str,
) -> dict[str, Any]:
    # The intent signature puts descriptor_digest before fencing_token, so it
    # cannot use the common positional identity helper directly.
    call = (
        "w5spike.w5cs_create_intent("
        + ",".join(
            [
                sql_literal(fiber), sql_literal(episode), sql_literal(seq), sql_literal(execution_id), sql_literal(attempt),
                sql_literal(idempotency_key), sql_literal(input_hash), sql_literal(descriptor_digest), sql_literal(fencing_token), sql_literal(external_condition_id),
            ]
        )
        + ")"
    )
    return owner_tx_call(owner, "compensation_create_intent", call)


def compensation_control_tx(
    owner: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    input_hash: str,
    *,
    execution_id: str,
    attempt: int = 1,
    idempotency_key: str,
    fencing_token: int = 1,
    transition: str,
) -> dict[str, Any]:
    call = compensation_identity_call(
        "w5spike.w5cs_control_transition", fiber, episode, seq, execution_id, attempt, idempotency_key, input_hash, fencing_token,
        [sql_literal(transition)],
    )
    return owner_tx_call(owner, "compensation_control_" + transition, call)


def settle_compensation_tx(
    owner: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    input_hash: str,
    *,
    execution_id: str,
    attempt: int = 1,
    idempotency_key: str,
    fencing_token: int = 1,
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    call = compensation_identity_call(
        "w5spike.w5cs_settle", fiber, episode, seq, execution_id, attempt, idempotency_key, input_hash, fencing_token,
        [sql_jsonb(dict(receipt))],
    )
    return owner_tx_call(owner, "compensation_settle", call)


def reconcile_compensation_tx(
    owner: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    input_hash: str,
    *,
    execution_id: str,
    attempt: int = 1,
    idempotency_key: str,
    fencing_token: int = 1,
) -> dict[str, Any]:
    call = compensation_identity_call(
        "w5spike.w5cs_reconcile", fiber, episode, seq, execution_id, attempt, idempotency_key, input_hash, fencing_token
    )
    return owner_tx_call(owner, "compensation_reconcile", call)


def synthetic_fake_receipt(
    fiber: str,
    episode: str,
    seq: int,
    *,
    execution_id: str,
    attempt: int,
    idempotency_key: str,
    input_hash: str,
    fencing_token: int,
    condition_digest: str,
    external_condition_id: str,
    scripted_outcome: str,
    invocation_index: int,
    receipt_id: str | None = None,
) -> dict[str, Any]:
    """Synthetic receipt for Lane A control tests only; not a Lane B executor driver."""
    return {
        "schema": "w5-fake-executor-receipt-v1",
        "receipt_id": receipt_id or ("fxreceipt-" + execution_id + "-" + str(attempt) + "-" + scripted_outcome),
        "inverse_identity": {"fiber_id": fiber, "episode_id": episode, "seq": seq},
        "execution_identity": {
            "execution_id": execution_id,
            "attempt": attempt,
            "idempotency_key": idempotency_key,
            "input_hash": input_hash,
            "fencing_token": fencing_token,
        },
        "condition_digest": condition_digest,
        "external_condition_id": external_condition_id,
        "scripted_outcome": scripted_outcome,
        "fake_invocation_index": invocation_index,
        "no_new_effect_log_position": invocation_index,
        "evidence_origin": "fake_executor_spike",
    }


def set_episode_fence(fixture: LibpqConnection, fiber: str, episode: str, fencing_token: int) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "set_episode_fence",
        "w5spike.w5fx_set_episode_fence(" + ",".join([sql_literal(fiber), sql_literal(episode), sql_literal(fencing_token)]) + ")",
    )


def write_degraded_projection(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    *,
    execution_id: str,
    attempt: int = 1,
    detail: Any = None,
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "write_degraded_projection",
        "w5spike.w5fx_write_degraded_projection("
        + ",".join([sql_literal(fiber), sql_literal(episode), sql_literal(seq), sql_literal(execution_id), sql_literal(attempt), sql_jsonb(detail if detail is not None else {})])
        + ")",
    )


def final_close_tx(owner: LibpqConnection, fiber: str, episode: str) -> dict[str, Any]:
    require_ok(owner.execute("BEGIN"), "final close BEGIN")
    query = owner.execute(
        json_call_sql(
            "w5spike.w5ep_final_close(" + ",".join([sql_literal(fiber), sql_literal(episode)]) + ")"
        )
    )
    if not query.ok:
        rollback = owner.execute("ROLLBACK")
        return {
            "result": None,
            "query_error": {
                "status_name": query.status_name,
                "sqlstate": query.sqlstate,
                "error_message": query.error_message.strip(),
                "error_fields": query.error_fields,
            },
            "rollback_ok": rollback.ok,
        }
    try:
        result = parse_single_json(query, "final_close")
    except Exception as exc:  # noqa: BLE001 - rollback before surfacing local parse failure
        rollback = owner.execute("ROLLBACK")
        return {"result": None, "query_error": {"status_name": "LOCAL_PARSE_ERROR", "sqlstate": None, "error_message": str(exc), "error_fields": {}}, "rollback_ok": rollback.ok}
    commit = owner.execute("COMMIT")
    if not commit.ok:
        rollback = owner.execute("ROLLBACK")
        return {"result": None, "query_error": {"status_name": commit.status_name, "sqlstate": commit.sqlstate, "error_message": "COMMIT failed: " + commit.error_message.strip(), "error_fields": commit.error_fields}, "rollback_ok": rollback.ok, "commit_ok": False}
    return {"result": result, "query_error": None, "commit_ok": True, "commit_error": ""}


def rows(conn: LibpqConnection, sql: str, label: str) -> list[dict[str, str | None]]:
    return require_ok(conn.execute(sql), label).row_dicts()


def scalar(conn: LibpqConnection, sql: str, label: str) -> str | None:
    return require_ok(conn.execute(sql), label).scalar_value()


def system_table_snapshot(
    conn: LibpqConnection,
    table: str,
    *,
    where_sql: str = "",
    order_sql: str = "",
    label: str | None = None,
) -> dict[str, Any]:
    """Read one small scratch table as an independent auditor projection.

    The projection intentionally includes physical row identity/system columns
    (``ctid``, ``xmin``, ``xmax``) in addition to the declared columns.  These
    are evidence values only; raw xmin equality semantics are interpreted by
    callers rather than being inflated into a transaction proof.
    """
    if not re.fullmatch(r"[a-z][a-z0-9_]*", table):
        raise ValueError(f"unsafe scratch table name for auditor snapshot: {table!r}")
    where = where_sql.strip()
    order = order_sql.strip()
    if where and not where.lower().startswith("where "):
        raise ValueError("where_sql must be a complete WHERE clause")
    if order and not order.lower().startswith("order by "):
        raise ValueError("order_sql must be a complete ORDER BY clause")
    sql = f"select ctid::text as ctid,xmin::text as xmin,xmax::text as xmax,* from w5spike.{table}"
    if where:
        sql += " " + where
    if order:
        sql += " " + order
    found = rows(conn, sql, label or (table + " snapshot"))
    logical = [
        {key: value for key, value in row.items() if key not in {"ctid", "xmin", "xmax"}}
        for row in found
    ]
    return {
        "table": table,
        "row_count": len(found),
        "rows": found,
        "digest": stable_digest(found),
        "logical_rows": logical,
        "logical_digest": stable_digest(logical),
    }


def compare_snapshots(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Machine comparison of two snapshots produced by system_table_snapshot.

    ``unchanged`` is the authoritative logical-row comparison (declared columns
    only).  ``physical_unchanged`` additionally requires ctid/xmin/xmax equality;
    a false value with unchanged logical rows is labelled as a lock-only system
    column delta rather than as a target/data write.
    """
    before_logical = before.get("logical_rows", before.get("rows"))
    after_logical = after.get("logical_rows", after.get("rows"))
    unchanged = before_logical == after_logical
    physical_unchanged = before.get("rows") == after.get("rows")
    return {
        "before_digest": before.get("digest"),
        "after_digest": after.get("digest"),
        "before_logical_digest": before.get("logical_digest"),
        "after_logical_digest": after.get("logical_digest"),
        "before_row_count": before.get("row_count"),
        "after_row_count": after.get("row_count"),
        "unchanged": unchanged,
        "physical_unchanged": physical_unchanged,
        "lock_only_system_column_delta": unchanged and not physical_unchanged,
    }


def target_key_diff(before: Mapping[str, Any], after: Mapping[str, Any]) -> dict[str, Any]:
    """Exact key-level logical diff for effect_target snapshots.

    Locking a row FOR UPDATE may change xmax without changing logical content;
    logical rows are therefore the correct diff basis.  The full physical rows
    remain in the enclosing snapshot evidence.
    """
    before_rows = before.get("logical_rows", before.get("rows")) if isinstance(before.get("logical_rows", before.get("rows")), list) else []
    after_rows = after.get("logical_rows", after.get("rows")) if isinstance(after.get("logical_rows", after.get("rows")), list) else []
    before_by_key = {row.get("target_key"): row for row in before_rows if isinstance(row, Mapping)}
    after_by_key = {row.get("target_key"): row for row in after_rows if isinstance(row, Mapping)}
    before_keys = set(before_by_key)
    after_keys = set(after_by_key)
    changed = sorted(key for key in before_keys & after_keys if before_by_key[key] != after_by_key[key])
    added = sorted(after_keys - before_keys)
    removed = sorted(before_keys - after_keys)
    return {
        "changed_keys": changed,
        "added_keys": added,
        "removed_keys": removed,
        "write_keys": sorted(changed + added + removed),
    }


def write_acquire_intent(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    *,
    execution_id: str = "fx-acquire-1",
    status: str = "planned",
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "write_acquire_intent",
        "w5spike.w5fx_write_acquire_intent("
        + ",".join(
            [
                sql_literal(execution_id),
                sql_literal(1),
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal("idem-" + execution_id),
                sql_literal("input-" + execution_id),
                sql_literal(1),
                sql_literal(status),
                sql_jsonb({"evidence_origin": "fixture_injected"}),
            ]
        )
        + ")",
    )


def write_compensation_intent(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    inverse_seq: int,
    *,
    execution_id: str = "fx-comp-1",
    status: str = "planned",
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "write_compensation_intent",
        "w5spike.w5fx_write_compensation_intent("
        + ",".join(
            [
                sql_literal(execution_id),
                sql_literal(1),
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(inverse_seq),
                sql_literal("idem-" + execution_id),
                sql_literal("input-" + execution_id),
                sql_literal(1),
                sql_literal(status),
                sql_jsonb({"evidence_origin": "fixture_injected"}),
            ]
        )
        + ")",
    )


def write_compensation_debt(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    inverse_seq: int,
    *,
    debt_kind: str = "unknown",
    status: str = "unresolved",
    detail: Any = None,
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "write_compensation_debt",
        "w5spike.w5fx_write_compensation_debt("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(inverse_seq),
                sql_literal(debt_kind),
                sql_literal(status),
                sql_jsonb(detail if detail is not None else {"evidence_origin": "fixture_injected"}),
            ]
        )
        + ")",
    )


def write_pinc_rely(
    fixture: LibpqConnection,
    *,
    pin_id: str,
    provider_fiber: str,
    provider_episode: str,
    key: str = "K",
    relied: bool = True,
    status: str = "valid",
    pinned_payload: Any = None,
    contract_digest: str = "contract-fixture",
    pinned_digest: str = "pin-digest-fixture",
    consumer_fiber: str = "consumer-f",
    consumer_episode: str = "consumer-e",
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "write_pinc_rely",
        "w5spike.w5fx_write_pinc_rely("
        + ",".join(
            [
                sql_literal(consumer_fiber),
                sql_literal(consumer_episode),
                sql_literal(key),
                sql_literal(provider_fiber),
                sql_literal(provider_episode),
                sql_literal(pin_id),
                sql_literal(contract_digest),
                sql_literal(relied),
                sql_literal(status),
                sql_jsonb(pinned_payload),
                sql_literal(pinned_digest),
            ]
        )
        + ")",
    )


def set_pinc_relied(fixture: LibpqConnection, pin_id: str, relied: bool, status: str) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "set_pinc_relied",
        "w5spike.w5fx_set_pinc_relied(" + ",".join([sql_literal(pin_id), sql_literal(relied), sql_literal(status)]) + ")",
    )


def update_inverse_status(
    fixture: LibpqConnection,
    fiber: str,
    episode: str,
    seq: int,
    status: str,
    *,
    failure_code: str | None = None,
    diagnostic: Any = None,
    consumed_receipt_id: str | None = None,
) -> dict[str, Any]:
    return fixture_call(
        fixture,
        "update_inverse_status",
        "w5spike.w5fx_update_inverse_status("
        + ",".join(
            [
                sql_literal(fiber),
                sql_literal(episode),
                sql_literal(seq),
                sql_literal(status),
                sql_literal(failure_code),
                sql_jsonb(diagnostic),
                sql_literal(consumed_receipt_id),
            ]
        )
        + ")",
    )


def read_episode_status(ordinary_or_auditor: LibpqConnection, fiber: str, episode: str) -> dict[str, Any]:
    return execute_json_function(
        ordinary_or_auditor,
        "read_episode_status",
        "w5spike.w5read_episode_status(" + ",".join([sql_literal(fiber), sql_literal(episode)]) + ")",
    )


def read_ordinary_target(ordinary: LibpqConnection, fiber: str, episode: str, key: str) -> dict[str, Any]:
    return execute_json_function(
        ordinary,
        "read_ordinary_target",
        "w5spike.w5read_ordinary_target(" + ",".join([sql_literal(fiber), sql_literal(episode), sql_literal(key)]) + ")",
    )


def read_teardown_safe_pin(ordinary: LibpqConnection, pin_id: str) -> dict[str, Any]:
    return execute_json_function(
        ordinary,
        "read_teardown_safe_pin",
        "w5spike.w5read_teardown_safe_pin(" + sql_literal(pin_id) + ")",
    )


def ordinary_admission(
    ordinary: LibpqConnection,
    *,
    snapshot_id: str,
    consumer_fiber: str,
    consumer_episode: str,
    key: str,
    provider_fiber: str,
    provider_episode: str,
    contract_digest: str = "contract-fixture",
    caller_target_equals_committed_view: bool = True,
    caller_omega_digest: str = "omega-fixture",
    captured_pin_id: str | None = None,
    captured_pin_digest: str | None = None,
    op_class: str = "ordinary_write",
) -> dict[str, Any]:
    args = [
        sql_literal(snapshot_id),
        sql_literal(consumer_fiber),
        sql_literal(consumer_episode),
        sql_literal(key),
        sql_literal(provider_fiber),
        sql_literal(provider_episode),
        sql_literal(contract_digest),
        sql_literal(caller_target_equals_committed_view),
        sql_literal(caller_omega_digest),
        sql_literal(captured_pin_id),
        sql_literal(captured_pin_digest),
        sql_literal(op_class),
    ]
    return execute_json_function(
        ordinary,
        "ordinary_admission",
        "w5spike.w5ordinary_admission(" + ",".join(args) + ")",
    )


def forward_inverse_identity(
    fiber: str,
    episode: str,
    key: str,
    consumer_fiber: str,
    consumer_episode: str,
    snapshot_id: str,
    forward_effect_id: str,
    forward_effect_version: int,
) -> tuple[str, str, str]:
    """Scratch-only digest binding for the minimal ordinary forward-write surrogate."""
    material = {
        "fiber": fiber,
        "episode": episode,
        "key": key,
        "consumer_fiber": consumer_fiber,
        "consumer_episode": consumer_episode,
        "snapshot_id": snapshot_id,
        "forward_effect_id": forward_effect_id,
        "forward_effect_version": forward_effect_version,
    }
    canonical = json.dumps(material, sort_keys=True, separators=(",", ":")).encode("utf-8")
    input_hash = hashlib.sha256(b"forward-input|" + canonical).hexdigest()
    descriptor_digest = hashlib.sha256(b"forward-descriptor|" + canonical).hexdigest()
    return input_hash, descriptor_digest, canonical_domain_digest([key])


def ordinary_forward_write(
    ordinary: LibpqConnection,
    *,
    snapshot_id: str,
    consumer_fiber: str,
    consumer_episode: str,
    key: str,
    provider_fiber: str,
    provider_episode: str,
    forward_effect_id: str,
    forward_effect_version: int,
    forward_payload: Any,
    contract_digest: str = "contract-fixture",
    caller_target_equals_committed_view: bool = True,
    caller_omega_digest: str = "omega-fixture",
    captured_pin_id: str | None = None,
    captured_pin_digest: str | None = None,
    op_class: str = "ordinary_forward_write",
    inverse_input_hash: str | None = None,
    inverse_descriptor_digest: str | None = None,
    observed_domain_digest: str | None = None,
) -> dict[str, Any]:
    """Issue the approved ordinary forward-write entrypoint in the caller's transaction.

    This helper deliberately does not BEGIN/COMMIT; tests/drivers control the
    holder transaction so FOR SHARE retention and COMMIT/ROLLBACK atomicity are
    externally observable.
    """
    default_input, default_descriptor, default_domain = forward_inverse_identity(
        provider_fiber,
        provider_episode,
        key,
        consumer_fiber,
        consumer_episode,
        snapshot_id,
        forward_effect_id,
        forward_effect_version,
    )
    args = [
        sql_literal(snapshot_id),
        sql_literal(consumer_fiber),
        sql_literal(consumer_episode),
        sql_literal(key),
        sql_literal(provider_fiber),
        sql_literal(provider_episode),
        sql_literal(contract_digest),
        sql_literal(caller_target_equals_committed_view),
        sql_literal(caller_omega_digest),
        sql_literal(captured_pin_id),
        sql_literal(captured_pin_digest),
        sql_literal(op_class),
        sql_literal(forward_effect_id),
        sql_literal(forward_effect_version),
        sql_jsonb(forward_payload),
        sql_literal(inverse_input_hash or default_input),
        sql_literal(inverse_descriptor_digest or default_descriptor),
        sql_literal(observed_domain_digest or default_domain),
    ]
    return execute_json_function(
        ordinary,
        "ordinary_forward_write",
        "w5spike.w5ordinary_forward_write(" + ",".join(args) + ")",
    )
