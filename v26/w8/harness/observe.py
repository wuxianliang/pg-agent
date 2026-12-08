"""Independent PostgreSQL-row observer for the W8 crash-matrix spike.

Every export opens one fresh physical scratch connection, uses one read-only
REPEATABLE READ transaction for a consistent 11-table snapshot, never mutates
authoritative or audit state, and closes that connection before returning.
Connection/export failure is represented as ``unknown`` plus
``retention_completeness=incomplete_or_unproven``; the module never downgrades
such a result to negative ``not_committed`` evidence.
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable, Iterable, Mapping, Sequence

from v26.w8.harness.pq import LibpqConnection, sql_literal

OBSERVER_API_VERSION = "w8-independent-observer-v1"
OBSERVER_SNAPSHOT_SCHEMA = "w8-observer-export-v1"
RETENTION_COMPLETE = "complete"
RETENTION_INCOMPLETE = "incomplete_or_unproven"
STATUS_COMPLETE = "complete"
STATUS_UNKNOWN = "unknown"

# Plan §3.5 exact table order.  Column types are fixed by Lane B's w8.sql and
# are restated here so the observer can canonicalize values independently of
# psql/libpq text representation accidents.
TABLE_SPECS: tuple[dict[str, Any], ...] = (
    {
        "name": "w8_authority",
        "columns": [("fiber_id", "text"), ("authority_digest", "text"), ("current_fencing_token", "int"), ("detail_json", "json")],
        "identity": ["fiber_id"],
    },
    {
        "name": "w8_fiber_pin",
        "columns": [
            ("pin_id", "text"), ("fiber_id", "text"), ("episode_id", "text"), ("contract_digest", "text"),
            ("artifact_set_digest", "text"), ("epoch", "int"), ("status", "text"),
        ],
        "identity": ["pin_id"],
    },
    {
        "name": "w8_episode",
        "columns": [
            ("fiber_id", "text"), ("episode_id", "text"), ("state", "text"), ("inverse_intake_sealed", "bool"),
            ("inverse_count", "int"), ("consumed_prefix", "int"), ("retire_requested", "bool"), ("close_receipt_id", "text"),
        ],
        "identity": ["fiber_id", "episode_id"],
    },
    {
        "name": "w8_effect",
        "columns": [
            ("effect_id", "text"), ("execution_id", "text"), ("attempt", "int"), ("step_key", "text"),
            ("fiber_id", "text"), ("episode_id", "text"), ("input_hash", "text"), ("state", "text"), ("payload_json", "json"),
        ],
        "identity": ["effect_id"],
    },
    {
        "name": "w8_receipt",
        "columns": [
            ("receipt_id", "text"), ("effect_id", "text"), ("execution_id", "text"), ("attempt", "int"),
            ("envelope_sha256", "text"), ("envelope", "json"), ("status", "text"),
        ],
        "identity": ["receipt_id"],
    },
    {
        "name": "w8_inverse",
        "columns": [
            ("fiber_id", "text"), ("episode_id", "text"), ("seq", "int"), ("inverse_id", "text"),
            ("execution_id", "text"), ("attempt", "int"), ("effect_id", "text"), ("spec_digest", "text"),
            ("spec_json", "json"), ("status", "text"), ("settlement_json", "json"), ("consumed_in_tx", "text"),
        ],
        "identity": ["fiber_id", "episode_id", "seq"],
    },
    {
        "name": "w8_retire_journal",
        "columns": [
            ("retire_tx_id", "text"), ("fiber_id", "text"), ("episode_id", "text"), ("seq", "int"),
            ("outcome", "text"), ("pg_xid", "int"), ("lock_order_json", "json"), ("detail_json", "json"),
        ],
        "identity": ["retire_tx_id"],
    },
    {
        "name": "w8_compensation_intent",
        "columns": [
            ("intent_id", "text"), ("fiber_id", "text"), ("episode_id", "text"), ("seq", "int"),
            ("inverse_id", "text"), ("execution_id", "text"), ("attempt", "int"), ("status", "text"),
            ("outbound_digest", "text"), ("spec_digest", "text"), ("spec_json", "json"),
        ],
        "identity": ["intent_id"],
    },
    {
        "name": "w8_control_journal",
        "columns": [
            ("event_id", "text"), ("intent_id", "text"), ("event_kind", "text"), ("pg_xid", "int"),
            ("event_digest", "text"), ("detail_json", "json"),
        ],
        "identity": ["event_id"],
    },
    {
        "name": "w8_compensation_debt",
        "columns": [
            ("debt_id", "text"), ("fiber_id", "text"), ("episode_id", "text"), ("seq", "int"),
            ("debt_kind", "text"), ("status", "text"), ("detail_json", "json"),
        ],
        "identity": ["debt_id"],
    },
    {
        "name": "w8_reconcile_journal",
        "columns": [
            ("reconcile_id", "text"), ("execution_id", "text"), ("attempt", "int"), ("decision", "text"),
            ("basis_json", "json"), ("lock_order_json", "json"), ("decided_in_tx", "text"),
        ],
        "identity": ["reconcile_id"],
    },
)

TABLE_ORDER = tuple(spec["name"] for spec in TABLE_SPECS)
TABLE_SPEC_BY_NAME = {spec["name"]: spec for spec in TABLE_SPECS}
AUTHORITATIVE_TABLES = ("w8_authority", "w8_fiber_pin", "w8_episode", "w8_effect", "w8_receipt", "w8_inverse")
AUDIT_TABLES = ("w8_retire_journal", "w8_compensation_intent", "w8_control_journal", "w8_compensation_debt", "w8_reconcile_journal")

ConnectFactory = Callable[[], LibpqConnection]


class ObserverError(RuntimeError):
    """Observer API contract failure."""


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def _parse_json_text(text: str | None) -> Any:
    if text is None or text == "":
        return None
    return json.loads(text)


def _canonical_value(value: str | None, kind: str, *, table: str, column: str) -> Any:
    if value is None:
        return None
    if kind == "text":
        return value
    if kind == "int":
        try:
            return int(value)
        except ValueError as error:
            raise ObserverError(f"{table}.{column} is not an integer text value: {value!r}") from error
    if kind == "bool":
        if value in {"t", "true"}:
            return True
        if value in {"f", "false"}:
            return False
        raise ObserverError(f"{table}.{column} is not a boolean text value: {value!r}")
    if kind == "json":
        return _parse_json_text(value)
    raise ObserverError(f"unknown observer column kind {kind!r}")


def _canonical_row(table: str, raw: Mapping[str, str | None]) -> dict[str, Any]:
    spec = TABLE_SPEC_BY_NAME[table]
    row: dict[str, Any] = {}
    for column, kind in spec["columns"]:
        if column not in raw:
            raise ObserverError(f"query result for {table} lacks column {column}")
        row[column] = _canonical_value(raw[column], kind, table=table, column=column)
    return row


def _sql_select_list(spec: Mapping[str, Any]) -> str:
    expressions: list[str] = []
    for column, kind in spec["columns"]:
        if kind == "json":
            expressions.append(f'"{column}"::text AS "{column}"')
        else:
            expressions.append(f'"{column}"')
    return ", ".join(expressions)


def _scope_clauses(table: str, scope: Mapping[str, Any] | None) -> list[str]:
    if not scope:
        return []
    spec = TABLE_SPEC_BY_NAME[table]
    columns = {column for column, _kind in spec["columns"]}
    clauses: list[str] = []

    def add_text(column: str, key: str) -> None:
        value = scope.get(key)
        if value is not None and column in columns:
            clauses.append(f'"{column}"=' + sql_literal(str(value)))

    def add_int(column: str, key: str) -> None:
        value = scope.get(key)
        if value is not None and column in columns:
            clauses.append(f'"{column}"=' + sql_literal(int(value)))

    add_text("fiber_id", "fiber_id")
    add_text("episode_id", "episode_id")
    add_text("execution_id", "execution_id")
    add_int("attempt", "attempt")

    effect_ids = scope.get("effect_ids")
    if effect_ids is not None and "effect_id" in columns:
        values = sorted(str(value) for value in effect_ids)
        if values:
            clauses.append('"effect_id" IN (' + ",".join(sql_literal(value) for value in values) + ")")
        else:
            clauses.append("1=0")
    intent_ids = scope.get("intent_ids")
    if intent_ids is not None and "intent_id" in columns:
        values = sorted(str(value) for value in intent_ids)
        if values:
            clauses.append('"intent_id" IN (' + ",".join(sql_literal(value) for value in values) + ")")
        else:
            clauses.append("1=0")
    reconcile_ids = scope.get("reconcile_ids")
    if reconcile_ids is not None and "reconcile_id" in columns:
        values = sorted(str(value) for value in reconcile_ids)
        if values:
            clauses.append('"reconcile_id" IN (' + ",".join(sql_literal(value) for value in values) + ")")
        else:
            clauses.append("1=0")
    return clauses


def _order_clause(spec: Mapping[str, Any]) -> str:
    return " ORDER BY " + ", ".join(f'"{column}"' for column in spec["identity"])


def _query_table(conn: LibpqConnection, spec: Mapping[str, Any], scope: Mapping[str, Any] | None) -> dict[str, Any]:
    table = spec["name"]
    sql = f'SELECT {_sql_select_list(spec)} FROM w8spike."{table}"'
    clauses = _scope_clauses(table, scope)
    if clauses:
        sql += " WHERE " + " AND ".join("(" + clause + ")" for clause in clauses)
    sql += _order_clause(spec)
    result = conn.execute(sql)
    if not result.ok:
        raise ObserverError(
            f"export query failed for {table}: status={result.status_name} sqlstate={result.sqlstate!r} "
            f"error={' '.join(result.error_message.split())[:500]!r}"
        )
    rows = [_canonical_row(table, raw) for raw in result.row_dicts()]
    row_hashes = [sha256_json(row) for row in rows]
    identities = []
    for row, row_hash in zip(rows, row_hashes):
        identities.append(
            {
                "key": {column: row.get(column) for column in spec["identity"]},
                "alternate_identity": _alternate_identity(table, row),
                "row_sha256": row_hash,
            }
        )
    return {
        "table": table,
        "schema": "w8spike",
        "row_count": len(rows),
        "identity_key": list(spec["identity"]),
        "columns": [column for column, _kind in spec["columns"]],
        "rows": rows,
        "row_sha256": row_hashes,
        "identities": identities,
        "sha256": sha256_json(rows),
        "query_sha256": sha256_text(sql),
        "scoped": bool(clauses),
    }


def _alternate_identity(table: str, row: Mapping[str, Any]) -> dict[str, Any]:
    if table == "w8_effect":
        return {"execution_id": row.get("execution_id"), "attempt": row.get("attempt"), "step_key": row.get("step_key")}
    if table == "w8_inverse":
        return {"inverse_id": row.get("inverse_id"), "execution_id": row.get("execution_id"), "attempt": row.get("attempt")}
    if table == "w8_episode":
        return {"fiber_id": row.get("fiber_id"), "episode_id": row.get("episode_id")}
    if table == "w8_compensation_intent":
        return {
            "fiber_id": row.get("fiber_id"), "episode_id": row.get("episode_id"), "seq": row.get("seq"),
            "execution_id": row.get("execution_id"), "attempt": row.get("attempt"),
        }
    return {}


def _identity_projection(table: str, row: Mapping[str, Any]) -> dict[str, Any]:
    base = {"table": table, "row_sha256": sha256_json(row)}
    if table == "w8_effect":
        base.update({key: row.get(key) for key in ("effect_id", "execution_id", "attempt", "step_key", "fiber_id", "episode_id", "input_hash", "state")})
    elif table == "w8_receipt":
        base.update({key: row.get(key) for key in ("receipt_id", "effect_id", "execution_id", "attempt", "envelope_sha256", "status")})
    elif table == "w8_inverse":
        base.update({key: row.get(key) for key in ("fiber_id", "episode_id", "seq", "inverse_id", "execution_id", "attempt", "effect_id", "spec_digest", "status", "consumed_in_tx")})
        spec_json = row.get("spec_json") or {}
        base["target_key"] = spec_json.get("target_key") if isinstance(spec_json, Mapping) else None
    elif table == "w8_retire_journal":
        base.update({key: row.get(key) for key in ("retire_tx_id", "fiber_id", "episode_id", "seq", "outcome", "pg_xid")})
    elif table == "w8_compensation_intent":
        base.update({key: row.get(key) for key in ("intent_id", "fiber_id", "episode_id", "seq", "inverse_id", "execution_id", "attempt", "status", "outbound_digest")})
    elif table == "w8_control_journal":
        base.update({key: row.get(key) for key in ("event_id", "intent_id", "event_kind", "event_digest")})
    elif table == "w8_compensation_debt":
        base.update({key: row.get(key) for key in ("debt_id", "fiber_id", "episode_id", "seq", "debt_kind", "status")})
    elif table == "w8_reconcile_journal":
        base.update({key: row.get(key) for key in ("reconcile_id", "execution_id", "attempt", "decision", "decided_in_tx")})
    else:
        base.update(dict(row))
    return base


def _multiset_projection(tables: Mapping[str, Mapping[str, Any]]) -> dict[str, Any]:
    projections: dict[str, Any] = {}
    for table in TABLE_ORDER:
        rows = list((tables.get(table) or {}).get("rows") or [])
        entries = sorted((_identity_projection(table, row) for row in rows), key=canonical_json)
        projections[table] = {
            "row_count": len(entries),
            "multiset": entries,
            "multiset_sha256": sha256_json(entries),
        }
    effect_entries = projections["w8_effect"]["multiset"]
    inverse_entries = projections["w8_inverse"]["multiset"]
    target_entries: dict[str, list[dict[str, Any]]] = {}
    for entry in inverse_entries:
        target = entry.get("target_key") or "<missing-target-key>"
        target_entries.setdefault(str(target), []).append(entry)
    target_projection = {
        target: {
            "inverse_count": len(entries),
            "inverse_ids": sorted(str(entry.get("inverse_id")) for entry in entries),
            "status_counts": _counts(str(entry.get("status")) for entry in entries),
            "multiset_sha256": sha256_json(entries),
        }
        for target, entries in sorted(target_entries.items())
    }
    return {
        "tables": projections,
        "observed_effect_multiset": effect_entries,
        "observed_effect_multiset_sha256": sha256_json(effect_entries),
        "observed_inverse_multiset": inverse_entries,
        "observed_inverse_multiset_sha256": sha256_json(inverse_entries),
        "target_projection": target_projection,
        "target_projection_sha256": sha256_json(target_projection),
    }


def _counts(values: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for value in values:
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))


def _inverse_identity(row: Mapping[str, Any]) -> dict[str, Any]:
    seq = int(row.get("seq") or 0)
    inverse_count = int(row.get("_inverse_count") or 0)
    x = inverse_count - seq + 1 if inverse_count and seq else None
    return {"seq": seq, "inverse_id": row.get("inverse_id"), "x": x, "status": row.get("status"), "row_sha256": sha256_json({k: v for k, v in row.items() if not k.startswith("_")})}


def recompute_desc_prefix(inverse_rows: Sequence[Mapping[str, Any]], episode: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Recompute the TB4.9 DESC consumed-prefix shape independently.

    Legal shapes are exactly:
    * k=0: no consumed row and all seq n..1 pending;
    * 0<k<n: x[1..k] consumed (seq n..n-k+1) and the remaining nonempty suffix pending;
    * k=n: the full DESC sequence consumed and the pending suffix empty.

    A consumed row below a pending row, an unexpected status, duplicate/missing
    seqs, or an episode counter mismatch is corruption evidence, never a valid
    alternate ordering.
    """
    normalized: list[dict[str, Any]] = []
    for row in inverse_rows:
        item = dict(row)
        item["seq"] = int(item.get("seq") or 0)
        normalized.append(item)
    declared_count = int((episode or {}).get("inverse_count") or 0) if episode is not None else 0
    n = declared_count or max((int(row["seq"]) for row in normalized), default=0)
    for row in normalized:
        row["_inverse_count"] = n
    rows_desc = sorted(normalized, key=lambda item: int(item["seq"]), reverse=True)
    seqs = sorted(int(row["seq"]) for row in normalized)
    duplicate_seqs = sorted({seq for seq in seqs if seqs.count(seq) > 1})
    missing_seqs = [seq for seq in range(1, n + 1) if seq not in set(seqs)] if n else []
    unexpected_seqs = [seq for seq in seqs if seq < 1 or (n and seq > n)]
    contiguous = not duplicate_seqs and not missing_seqs and not unexpected_seqs
    count_matches = len(normalized) == n

    invalid_statuses = [
        {"seq": int(row["seq"]), "inverse_id": row.get("inverse_id"), "status": row.get("status")}
        for row in rows_desc
        if row.get("status") not in {"pending", "consumed"}
    ]
    consumed_chain = 0
    seen_pending = False
    holes: list[dict[str, Any]] = []
    for row in rows_desc:
        status = row.get("status")
        if status == "consumed":
            if seen_pending:
                holes.append(
                    {
                        "kind": "consumed_below_pending_in_desc_order",
                        "seq": int(row["seq"]),
                        "inverse_id": row.get("inverse_id"),
                    }
                )
            else:
                consumed_chain += 1
        elif status == "pending":
            seen_pending = True

    consumed_desc = [_inverse_identity(row) for row in rows_desc if row.get("status") == "consumed"]
    pending_desc = [_inverse_identity(row) for row in rows_desc if row.get("status") == "pending"]
    order_valid = not holes and not invalid_statuses and contiguous and count_matches
    prefix_matches_episode = None
    episode_prefix = None
    if episode is not None:
        episode_prefix = int((episode or {}).get("consumed_prefix") or 0)
        prefix_matches_episode = episode_prefix == consumed_chain

    corruption: list[dict[str, Any]] = []
    corruption.extend({"kind": "hole_or_out_of_order", **hole} for hole in holes)
    corruption.extend({"kind": "invalid_inverse_status", **item} for item in invalid_statuses)
    if duplicate_seqs:
        corruption.append({"kind": "duplicate_seqs", "seqs": duplicate_seqs})
    if missing_seqs:
        corruption.append({"kind": "missing_seqs", "seqs": missing_seqs})
    if unexpected_seqs:
        corruption.append({"kind": "unexpected_seqs", "seqs": unexpected_seqs})
    if not count_matches:
        corruption.append({"kind": "inverse_count_mismatch", "declared_inverse_count": n, "observed_rows": len(normalized)})
    if prefix_matches_episode is False:
        corruption.append({"kind": "episode_consumed_prefix_mismatch", "episode_consumed_prefix": episode_prefix, "recomputed_consumed_prefix": consumed_chain})

    if not order_valid or prefix_matches_episode is False:
        shape = "corrupt"
    elif n == 0:
        shape = "empty"
    elif consumed_chain == 0:
        shape = "k0"
    elif consumed_chain < n:
        shape = "k_lt_n"
    elif consumed_chain == n:
        shape = "k_eq_n"
    else:
        shape = "corrupt"
        corruption.append({"kind": "consumed_chain_exceeds_inverse_count", "recomputed_consumed_prefix": consumed_chain, "inverse_count": n})

    consumed_x_positions = sorted(int(item["x"]) for item in consumed_desc if item.get("x") is not None)
    expected_x_positions = list(range(1, consumed_chain + 1))
    x_shape_exact = consumed_x_positions == expected_x_positions
    if order_valid and not x_shape_exact:
        corruption.append({"kind": "consumed_x_position_mismatch", "observed_x_positions": consumed_x_positions, "expected_x_positions": expected_x_positions})
        order_valid = False
        shape = "corrupt"

    next_inverse = None
    if shape in {"k0", "k_lt_n"} and n:
        next_seq = n - consumed_chain
        for row in rows_desc:
            if int(row["seq"]) == next_seq:
                next_inverse = _inverse_identity(row)
                break

    return {
        "schema_version": "w8-desc-prefix-recompute-v1",
        "fact_class": "runtime_produced",
        "inverse_count": n,
        "observed_inverse_rows": len(normalized),
        "program_order_seqs": list(range(1, n + 1)) if n else [],
        "retirement_order_desc_seqs": [int(row["seq"]) for row in rows_desc],
        "retirement_order_x_mapping": [{"x": n - int(row["seq"]) + 1, "seq": int(row["seq"]), "inverse_id": row.get("inverse_id")} for row in rows_desc] if n else [],
        "recomputed_consumed_prefix": consumed_chain,
        "episode_consumed_prefix": episode_prefix,
        "prefix_matches_episode": prefix_matches_episode,
        "desc_order_valid": order_valid,
        "intake_complete": contiguous and count_matches,
        "shape": shape,
        "k": consumed_chain,
        "n": n,
        "k_lt_n_shape_valid": shape in {"k0", "k_lt_n"},
        "k_eq_n_shape_valid": shape == "k_eq_n",
        "pending_suffix_empty": shape == "k_eq_n",
        "next_inverse": next_inverse,
        "consumed_identity_set_desc": consumed_desc,
        "pending_identity_set_desc": pending_desc,
        "consumed_identity_multiset_sha256": sha256_json(consumed_desc),
        "pending_identity_multiset_sha256": sha256_json(pending_desc),
        "holes": holes,
        "invalid_statuses": invalid_statuses,
        "corruption_evidence": corruption,
    }


def _prefixes_by_episode(tables: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    inverse_rows = list((tables.get("w8_inverse") or {}).get("rows") or [])
    episodes = list((tables.get("w8_episode") or {}).get("rows") or [])
    out: list[dict[str, Any]] = []
    for episode in sorted(episodes, key=lambda row: (str(row.get("fiber_id")), str(row.get("episode_id")))):
        fiber = episode.get("fiber_id")
        ep = episode.get("episode_id")
        rows = [row for row in inverse_rows if row.get("fiber_id") == fiber and row.get("episode_id") == ep]
        prefix = recompute_desc_prefix(rows, episode)
        prefix.update({"fiber_id": fiber, "episode_id": ep})
        out.append(prefix)
    return out


def _empty_snapshot(
    *,
    label: str,
    scope: Mapping[str, Any] | None,
    fixture_constructed: Any,
    error: str,
    started_ns: int,
) -> dict[str, Any]:
    finished_ns = time.monotonic_ns()
    return {
        "schema_version": OBSERVER_SNAPSHOT_SCHEMA,
        "api_version": OBSERVER_API_VERSION,
        "fact_class": "runtime_produced",
        "label": label,
        "status": STATUS_UNKNOWN,
        "outcome": STATUS_UNKNOWN,
        "retention_completeness": RETENTION_INCOMPLETE,
        "negative_inference_permitted": False,
        "scope": dict(scope or {}),
        "tables": {},
        "table_order": list(TABLE_ORDER),
        "table_count_exported": 0,
        "expected_table_count": len(TABLE_ORDER),
        "multiset_projections": {},
        "prefix_by_episode": [],
        "errors": [{"stage": "connect", "error": error[:800]}],
        "observer": {
            "fresh_connection": False,
            "fresh_connection_enforced": True,
            "connection_opened": False,
            "read_only_repeatable_read": False,
            "started_monotonic_ns": started_ns,
            "finished_monotonic_ns": finished_ns,
            "duration_ms": round((finished_ns - started_ns) / 1_000_000, 3),
        },
        "provenance_partition": _provenance_partition(fixture_constructed),
    }


def _provenance_partition(fixture_constructed: Any) -> dict[str, Any]:
    fixture = fixture_constructed if fixture_constructed is not None else []
    # Strict JSON validation/digest.  If callers pass non-JSON input the export
    # must fail closed rather than silently mislabel provenance.
    fixture_json = canonical_json(fixture)
    return {
        "observer_output_fact_class": "runtime_produced",
        "runtime_produced": [
            "committed PostgreSQL row state observed through a fresh connection",
            "observer connection/query/consistency metadata",
            "recomputed DESC prefix and multiset projections",
        ],
        "fixture_constructed": fixture,
        "fixture_constructed_sha256": sha256_text(fixture_json),
        "partition_rule": "fixture inputs/specs never prove runtime lifecycle; exported PG rows and observer metadata are runtime-produced observations",
    }


def export_snapshot(
    connect_factory: ConnectFactory,
    *,
    scope: Mapping[str, Any] | None = None,
    label: str = "snapshot",
    fixture_constructed: Any = None,
) -> dict[str, Any]:
    """Export all 11 w8spike tables through one fresh connection.

    ``connect_factory`` must return a newly opened, idle ``LibpqConnection``
    with an empty statement surface.  The observer owns and closes that
    connection.  Scoped exports filter rows but still query all 11 tables, so
    retention/completeness refers to the complete table surface requested by
    the harness rather than an arbitrary subset.
    """
    started_ns = time.monotonic_ns()
    conn: LibpqConnection | None = None
    errors: list[dict[str, Any]] = []
    tables: dict[str, dict[str, Any]] = {}
    observer_facts: dict[str, Any] = {
        "fresh_connection": False,
        "fresh_connection_enforced": True,
        "connection_opened": False,
        "read_only_repeatable_read": False,
        "started_monotonic_ns": started_ns,
    }
    try:
        conn = connect_factory()
        observer_facts["connection_opened"] = True
        observer_facts["backend_pid"] = conn.backend_pid()
        observer_facts["application_name"] = conn.application_name
    except Exception as error:  # connection failure is unknown evidence, never negative evidence
        return _empty_snapshot(label=label, scope=scope, fixture_constructed=fixture_constructed, error=f"{type(error).__name__}: {error}", started_ns=started_ns)

    close_evidence: dict[str, Any] = {"closed": False, "close_error": None}
    try:
        if conn.closed or conn.pending or conn.broken or conn.transaction_status_name() != "PQTRANS_IDLE" or len(conn.statement_surface()) != 0:
            raise ObserverError(
                "connect_factory did not return a fresh idle connection with an empty statement surface: "
                f"closed={conn.closed} pending={conn.pending} broken={conn.broken} "
                f"tx={conn.transaction_status_name()} statements={len(conn.statement_surface())}"
            )
        observer_facts["fresh_connection"] = True
        begin = conn.execute("BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        if not begin.ok:
            raise ObserverError(f"observer BEGIN failed: {begin.status_name} {begin.sqlstate!r} {' '.join(begin.error_message.split())[:300]!r}")
        observer_facts["read_only_repeatable_read"] = True
        for spec in TABLE_SPECS:
            tables[spec["name"]] = _query_table(conn, spec, scope)
        commit = conn.execute("COMMIT")
        if not commit.ok:
            raise ObserverError(f"observer COMMIT failed: {commit.status_name} {commit.sqlstate!r} {' '.join(commit.error_message.split())[:300]!r}")
    except Exception as error:
        errors.append({"stage": "export", "error": f"{type(error).__name__}: {str(error)[:800]}"})
        try:
            if not conn.closed and not conn.pending and conn.transaction_status_name() in {"PQTRANS_INTRANS", "PQTRANS_INERROR"}:
                conn.execute("ROLLBACK")
        except Exception as rollback_error:
            errors.append({"stage": "rollback", "error": f"{type(rollback_error).__name__}: {str(rollback_error)[:500]}"})
    finally:
        try:
            conn.close()
            close_evidence["closed"] = True
        except Exception as close_error:
            close_evidence["close_error"] = f"{type(close_error).__name__}: {str(close_error)[:300]}"
            errors.append({"stage": "close", "error": str(close_evidence["close_error"])})

    finished_ns = time.monotonic_ns()
    complete = not errors and len(tables) == len(TABLE_ORDER) and close_evidence["closed"] is True
    observer_facts.update(
        {
            "finished_monotonic_ns": finished_ns,
            "duration_ms": round((finished_ns - started_ns) / 1_000_000, 3),
            "close": close_evidence,
            "statement_count": len(conn.statement_surface()),
        }
    )
    snapshot = {
        "schema_version": OBSERVER_SNAPSHOT_SCHEMA,
        "api_version": OBSERVER_API_VERSION,
        "fact_class": "runtime_produced",
        "label": label,
        "status": STATUS_COMPLETE if complete else STATUS_UNKNOWN,
        "outcome": STATUS_COMPLETE if complete else STATUS_UNKNOWN,
        "retention_completeness": RETENTION_COMPLETE if complete else RETENTION_INCOMPLETE,
        "negative_inference_permitted": bool(complete),
        "scope": dict(scope or {}),
        "tables": tables,
        "table_order": list(TABLE_ORDER),
        "table_count_exported": len(tables),
        "expected_table_count": len(TABLE_ORDER),
        "multiset_projections": _multiset_projection(tables) if tables else {},
        "prefix_by_episode": _prefixes_by_episode(tables) if tables else [],
        "errors": errors,
        "observer": observer_facts,
        "provenance_partition": _provenance_partition(fixture_constructed),
    }
    # Force strict JSON representability at the API boundary.
    canonical_json(snapshot)
    return snapshot


def scratch_connect_factory(scratch: Any, application_name: str = "w8_observer") -> ConnectFactory:
    """Return a factory that opens a fresh W8 scratch connection per export."""
    counter = {"value": 0}

    def connect() -> LibpqConnection:
        counter["value"] += 1
        return scratch.connect(f"{application_name}_{counter['value']}")

    return connect


def negative_inference_permitted(snapshot: Mapping[str, Any] | None) -> bool:
    return bool(
        snapshot
        and snapshot.get("status") == STATUS_COMPLETE
        and snapshot.get("retention_completeness") == RETENTION_COMPLETE
        and snapshot.get("negative_inference_permitted") is True
        and int(snapshot.get("table_count_exported") or 0) == len(TABLE_ORDER)
        and not (snapshot.get("errors") or [])
    )


def assess_negative_inference(
    snapshot: Mapping[str, Any] | None,
    *,
    step_key: str | None = None,
    execution_id: str | None = None,
    attempt: int | None = None,
) -> dict[str, Any]:
    """Assess whether absent committed rows may support ``not_committed``.

    A positive match means negative inference is impossible.  An incomplete or
    erroneous export means the only permissible outcome is ``unknown`` evidence.
    """
    if not negative_inference_permitted(snapshot):
        return {
            "assessment": "unknown",
            "permitted": False,
            "reason": "retention_or_completeness_incomplete_or_unproven",
            "retention_completeness": (snapshot or {}).get("retention_completeness") if isinstance(snapshot, Mapping) else RETENTION_INCOMPLETE,
            "matching_effect_rows": [],
        }
    rows = list((((snapshot or {}).get("tables") or {}).get("w8_effect") or {}).get("rows") or [])
    matches = []
    for row in rows:
        step_match = step_key is None or row.get("step_key") == step_key
        exec_match = execution_id is None or row.get("execution_id") == execution_id
        attempt_match = attempt is None or int(row.get("attempt") or 0) == int(attempt)
        if (step_key is not None and step_match) or (execution_id is not None and exec_match and attempt_match):
            matches.append(_identity_projection("w8_effect", row))
    if matches:
        return {
            "assessment": "committed_rows_present",
            "permitted": False,
            "reason": "matching_committed_effect_rows_present",
            "retention_completeness": RETENTION_COMPLETE,
            "matching_effect_rows": matches,
        }
    return {
        "assessment": "not_committed_negative_inference_permitted",
        "permitted": True,
        "reason": "complete_scratch_retention_and_all_table_export_without_matching_committed_row",
        "retention_completeness": RETENTION_COMPLETE,
        "matching_effect_rows": [],
    }


def _row_key(table: str, row: Mapping[str, Any]) -> tuple[Any, ...]:
    spec = TABLE_SPEC_BY_NAME[table]
    key = tuple(row.get(column) for column in spec["identity"])
    if any(value is None for value in key):
        return ("<missing-identity>", sha256_json(row))
    return key


def compare_exports(before: Mapping[str, Any], after: Mapping[str, Any], *, label: str = "comparison") -> dict[str, Any]:
    """Compute exact per-table row deltas between baseline/checkpoint/final exports."""
    table_deltas: dict[str, Any] = {}
    exact_equal = True
    authoritative_delta = False
    audit_delta = False
    for table in TABLE_ORDER:
        before_rows = list((((before.get("tables") or {}).get(table)) or {}).get("rows") or [])
        after_rows = list((((after.get("tables") or {}).get(table)) or {}).get("rows") or [])
        before_by_key = {_row_key(table, row): row for row in before_rows}
        after_by_key = {_row_key(table, row): row for row in after_rows}
        added_keys = sorted((key for key in after_by_key if key not in before_by_key), key=canonical_json)
        removed_keys = sorted((key for key in before_by_key if key not in after_by_key), key=canonical_json)
        changed = []
        for key in sorted((key for key in before_by_key if key in after_by_key), key=canonical_json):
            old = before_by_key[key]
            new = after_by_key[key]
            if sha256_json(old) != sha256_json(new):
                changed.append({"key": list(key), "before_sha256": sha256_json(old), "after_sha256": sha256_json(new), "before_row": old, "after_row": new})
        table_equal = not added_keys and not removed_keys and not changed
        exact_equal = exact_equal and table_equal
        if not table_equal and table in AUTHORITATIVE_TABLES:
            authoritative_delta = True
        if not table_equal and table in AUDIT_TABLES:
            audit_delta = True
        table_deltas[table] = {
            "exact_equal": table_equal,
            "row_count_before": len(before_rows),
            "row_count_after": len(after_rows),
            "sha256_before": sha256_json(before_rows),
            "sha256_after": sha256_json(after_rows),
            "added_keys": [list(key) for key in added_keys],
            "removed_keys": [list(key) for key in removed_keys],
            "changed_rows": changed,
            "added_rows": [after_by_key[key] for key in added_keys],
            "removed_rows": [before_by_key[key] for key in removed_keys],
        }
    result = {
        "schema_version": "w8-observer-export-diff-v1",
        "api_version": OBSERVER_API_VERSION,
        "fact_class": "runtime_produced",
        "label": label,
        "before_status": before.get("status"),
        "after_status": after.get("status"),
        "comparison_complete": before.get("status") == STATUS_COMPLETE and after.get("status") == STATUS_COMPLETE,
        "exact_equal": exact_equal,
        "authoritative_delta": authoritative_delta,
        "audit_delta": audit_delta,
        "authoritative_tables": list(AUTHORITATIVE_TABLES),
        "audit_tables": list(AUDIT_TABLES),
        "table_deltas": table_deltas,
        "provenance_partition": {
            "runtime_produced": ["before/after PostgreSQL export comparison"],
            "fixture_constructed": [],
            "partition_rule": "comparison classifies table deltas; it does not reclassify fixture-constructed specs as runtime facts",
        },
    }
    canonical_json(result)
    return result


def compare_export_stages(
    baseline: Mapping[str, Any],
    *,
    checkpoint: Mapping[str, Any] | None = None,
    final: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Baseline/checkpoint/final comparison bundle used by Lane E case evidence."""
    result = {
        "schema_version": "w8-observer-stage-comparison-v1",
        "api_version": OBSERVER_API_VERSION,
        "fact_class": "runtime_produced",
        "baseline_status": baseline.get("status"),
        "checkpoint_status": checkpoint.get("status") if isinstance(checkpoint, Mapping) else None,
        "final_status": final.get("status") if isinstance(final, Mapping) else None,
        "baseline_to_checkpoint": compare_exports(baseline, checkpoint, label="baseline_to_checkpoint") if checkpoint is not None else None,
        "checkpoint_to_final": compare_exports(checkpoint, final, label="checkpoint_to_final") if checkpoint is not None and final is not None else None,
        "baseline_to_final": compare_exports(baseline, final, label="baseline_to_final") if final is not None else None,
        "provenance_partition": {
            "runtime_produced": ["stage-wise PostgreSQL export comparisons"],
            "fixture_constructed": [],
            "partition_rule": "stage comparison measures runtime row deltas; fixture inputs remain non-runtime evidence",
        },
    }
    canonical_json(result)
    return result


def multiset_comparison(observed_entries: Sequence[Mapping[str, Any]], expected_entries: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Small exact multiset helper for Lane E's W1 common fields."""
    observed = sorted((dict(entry) for entry in observed_entries), key=canonical_json)
    expected = sorted((dict(entry) for entry in expected_entries), key=canonical_json)
    missing = list(expected)
    extra = list(observed)
    # Deterministic multiset subtraction by canonical representation.
    remaining = list(observed)
    for entry in expected:
        encoded = canonical_json(entry)
        for index, candidate in enumerate(remaining):
            if canonical_json(candidate) == encoded:
                remaining.pop(index)
                break
    missing_entries = []
    remaining_expected = list(expected)
    for entry in observed:
        encoded = canonical_json(entry)
        for index, candidate in enumerate(remaining_expected):
            if canonical_json(candidate) == encoded:
                remaining_expected.pop(index)
                break
    missing_entries = remaining_expected
    return {
        "exact_match": canonical_json(observed) == canonical_json(expected),
        "observed_count": len(observed),
        "expected_count": len(expected),
        "observed_multiset_sha256": sha256_json(observed),
        "expected_multiset_sha256": sha256_json(expected),
        "missing_entries": missing_entries,
        "unexpected_entries": remaining,
    }


__all__ = [
    "AUDIT_TABLES",
    "AUTHORITATIVE_TABLES",
    "OBSERVER_API_VERSION",
    "OBSERVER_SNAPSHOT_SCHEMA",
    "RETENTION_COMPLETE",
    "RETENTION_INCOMPLETE",
    "STATUS_COMPLETE",
    "STATUS_UNKNOWN",
    "TABLE_ORDER",
    "TABLE_SPECS",
    "ObserverError",
    "assess_negative_inference",
    "canonical_json",
    "compare_exports",
    "compare_export_stages",
    "export_snapshot",
    "multiset_comparison",
    "negative_inference_permitted",
    "recompute_desc_prefix",
    "scratch_connect_factory",
    "sha256_json",
    "sha256_text",
]
