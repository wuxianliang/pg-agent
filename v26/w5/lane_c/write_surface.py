"""Gate-owned W5 write-surface audit.

Classifies registered libpq statement surfaces against a closed W5 spike
allowlist.  Evidence is bounded/redacted by Lane A statement_fingerprint.
"""
from __future__ import annotations

import sys as _identity_sys
_identity_module = _identity_sys.modules[__name__]
if __name__.startswith("v26.w5.lane_c."):
    _identity_sys.modules.setdefault("lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)
elif __name__.startswith("lane_c."):
    _identity_sys.modules.setdefault("v26.w5.lane_c." + __name__.rsplit(".", 1)[-1], _identity_module)

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable, Mapping

WRITE_SURFACE_AUDIT_VERSION = "w5-write-surface-audit-c2-v1"

FIXTURE_WRITE_FUNCTIONS = {
    "w5spike.w5fx_delete_target", "w5spike.w5fx_seed_episode", "w5spike.w5fx_set_episode_fence", "w5spike.w5fx_set_pinc_relied",
    "w5spike.w5fx_update_episode", "w5spike.w5fx_update_inverse_status", "w5spike.w5fx_update_target", "w5spike.w5fx_write_acquire_intent",
    "w5spike.w5fx_write_compensation_debt", "w5spike.w5fx_write_compensation_intent", "w5spike.w5fx_write_degraded_projection",
    "w5spike.w5fx_write_inverse", "w5spike.w5fx_write_pinc_rely", "w5spike.w5fx_write_step_checkpoint", "w5spike.w5fx_write_target",
}
RUNTIME_WRITE_FUNCTIONS = {
    "w5spike.w5cs_control_transition": {"w5_owner"},
    "w5spike.w5cs_create_intent": {"w5_owner"},
    "w5spike.w5cs_reconcile": {"w5_owner"},
    "w5spike.w5cs_settle": {"w5_owner"},
    "w5spike.w5ep_consume_inverse": {"w5_owner"},
    "w5spike.w5ep_final_close": {"w5_owner"},
    "w5spike.w5ordinary_forward_write": {"w5_ordinary"},
}
READ_FUNCTIONS = {
    "w5spike.w5cs_validate_ownership", "w5spike.w5cs_validate_receipt_shape", "w5spike.w5ordinary_admission",
    "w5spike.w5read_episode_status", "w5spike.w5read_ordinary_target", "w5spike.w5read_teardown_safe_pin",
}
EXPECTED_ROLES = {"w5_owner", "w5_fixture", "w5_ordinary", "w5_auditor", "postgres"}


def _sha(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _function_name(fingerprint: Mapping[str, Any]) -> str:
    import re
    text = str(fingerprint.get("statement_text") or "")
    m = re.search(r"\bselect\s+((?:[a-z][a-z0-9_]*\.)?[a-z_][a-z0-9_]*)\s*\(", text, re.I)
    if not m:
        return ""
    name = m.group(1).lower()
    if name.startswith("w5") and not name.startswith("w5spike."):
        return "w5spike." + name
    return name

READ_ONLY_SQL_FUNCTIONS = {
    "count", "version", "current_setting", "session_user", "current_user", "pg_backend_pid", "pg_blocking_pids",
    "pg_current_xact_id", "txid_current", "pg_is_in_recovery", "pg_postmaster_start_time", "now", "clock_timestamp",
}
SCRATCH_CONTROL_FUNCTIONS = {"pg_cancel_backend", "pg_terminate_backend", "pg_reload_conf"}


def _fingerprint(entry: Mapping[str, Any]) -> Mapping[str, Any]:
    nested = entry.get("statement_fingerprint")
    if isinstance(nested, Mapping):
        return nested
    return entry


def _classification(fp: Mapping[str, Any]) -> tuple[str, str | None, str | None]:
    raw = fp.get("classification")
    if isinstance(raw, Mapping):
        return str(raw.get("statement_class") or "unknown"), raw.get("transaction_control"), raw.get("dml_kind")
    if isinstance(raw, str):
        return raw, None, None
    return str(fp.get("statement_class") or "unknown"), fp.get("transaction_control"), fp.get("dml_kind")


def _statement_key(conn: Mapping[str, Any], entry: Mapping[str, Any]) -> dict[str, Any]:
    fp = _fingerprint(entry)
    return {
        "connection_label": conn.get("label"),
        "backend_pid": entry.get("backend_pid"),
        "sequence": entry.get("sequence"),
        "role": entry.get("role"),
        "user": entry.get("user"),
        "application_name": entry.get("application_name"),
        "classification": fp.get("classification"),
        "statement_sha256": fp.get("statement_sha256"),
        "statement_text": fp.get("statement_text"),
        "truncated": fp.get("statement_text_truncated", fp.get("truncated")),
    }


def _committed_write_sequences(entries: list[Mapping[str, Any]]) -> tuple[set[int], list[Mapping[str, Any]]]:
    """Conservative transaction outcome reconstruction for observed writes."""
    committed: set[int] = set()
    pending: list[Mapping[str, Any]] = []
    in_tx = False
    for entry in entries:
        fp = _fingerprint(entry)
        cls, tx_control, _dml = _classification(fp)
        seq = int(entry.get("sequence") or 0)
        ok = entry.get("result_ok") is True
        before = entry.get("transaction_status_before")
        after = entry.get("transaction_status_after")
        if tx_control is not None or cls in {"transaction_control", "transaction_begin", "transaction_commit", "transaction_rollback"}:
            text = str(fp.get("statement_text") or "").strip().upper()
            if text.startswith("BEGIN"):
                in_tx = True
                pending = []
            elif text.startswith("COMMIT"):
                if ok:
                    committed.update(int(x.get("sequence") or 0) for x in pending)
                pending = []
                in_tx = False
            elif text.startswith("ROLLBACK"):
                pending = []
                in_tx = False
            continue
        if not ok or cls not in {"select_function_call", "insert", "update", "delete", "merge", "dml_insert", "dml_update", "dml_delete", "dml_merge"}:
            continue
        if in_tx or before in {"PQTRANS_INTRANS", "PQTRANS_INERROR", "intrans", "inerror"} or after in {"PQTRANS_INTRANS", "PQTRANS_INERROR", "intrans", "inerror"}:
            pending.append(entry)
        elif before in {"PQTRANS_IDLE", "idle"} and after in {"PQTRANS_IDLE", "idle"}:
            committed.add(seq)
        else:
            pending.append(entry)
    return committed, list(pending)


def _static_evidence(w5_dir: Path) -> dict[str, Any]:
    sql_dir = w5_dir / "sql"
    files = sorted(sql_dir.glob("*.sql")) if sql_dir.exists() else []
    grants = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.upper().startswith("GRANT ") and "w5_" in stripped:
                grants.append({"file": str(path), "statement": stripped[:240], "sha256": hashlib.sha256(stripped.encode()).hexdigest()})
    catalog = w5_dir / "fixtures" / "catalog.json"
    catalog_info = {"exists": catalog.exists()}
    if catalog.exists():
        catalog_info["sha256"] = hashlib.sha256(catalog.read_bytes()).hexdigest()
    return {
        "static_role_allowlist": sorted(EXPECTED_ROLES),
        "runtime_write_functions": sorted(RUNTIME_WRITE_FUNCTIONS),
        "fixture_write_functions": sorted(FIXTURE_WRITE_FUNCTIONS),
        "read_functions": sorted(READ_FUNCTIONS),
        "grant_evidence": grants[:200],
        "grant_evidence_count": len(grants),
        "fixture_catalog": catalog_info,
    }


def audit_write_surfaces(registered_connections: Iterable[Any], *, w5_dir: Path) -> dict[str, Any]:
    unauthorized: list[dict[str, Any]] = []
    unapproved: list[dict[str, Any]] = []
    unexplained: list[dict[str, Any]] = []
    surfaces: list[dict[str, Any]] = []
    limitations: list[str] = []
    connections = list(registered_connections)
    if not connections:
        limitations.append("no registered libpq connections; write-surface closure cannot be vacuously proven")
    else:
        present_roles = {getattr(conn, "connect_user", None) or getattr(conn, "user", None) for conn in connections}
        required_harness_roles = {"w5_fixture", "w5_owner", "w5_auditor", "w5_ordinary"}
        missing_roles = sorted(required_harness_roles - present_roles)
        if missing_roles:
            limitations.append("registered connection coverage incomplete; missing harness role(s): " + ",".join(missing_roles))

    for conn in connections:
        info = {"label": getattr(conn, "label", None), "role": getattr(conn, "connect_user", None) or getattr(conn, "user", None)}
        try:
            entries = conn.statement_surface()
        except Exception as exc:  # noqa: BLE001
            limitations.append(f"statement surface unavailable for {info['label']}: {type(exc).__name__}")
            entries = []
        committed, indeterminate_pending = _committed_write_sequences(entries)
        if indeterminate_pending:
            limitations.append(f"transaction outcome indeterminate for {len(indeterminate_pending)} write-like statement(s) on {info['label']}; audit is incomplete")
        for entry in entries:
            fp = _fingerprint(entry)
            cls, tx_control, _dml = _classification(fp)
            role = entry.get("role") or entry.get("session_user") or entry.get("user")
            fn = _function_name(fp)
            seq = int(entry.get("sequence") or 0)
            ok = entry.get("result_ok") is True
            committed_write = seq in committed
            category = "unexplained"
            write_like = False
            approved = False

            if tx_control is not None or cls in {"transaction_control", "transaction_begin", "transaction_commit", "transaction_rollback"}:
                category = "transaction_control"; approved = True
            elif cls in {"select", "other_read"} or (cls == "other" and not ok):
                category = "observability_read_only"; approved = True
            elif cls in {"insert", "update", "delete", "merge", "dml_insert", "dml_update", "dml_delete", "dml_merge"}:
                write_like = True
                # Direct base-table mutation is never an approved runtime surface; failed permission probes are not writes.
                category = "denied_permission_probe" if not ok and entry.get("result_sqlstate") == "42501" else "direct_dml_unapproved"
                approved = category == "denied_permission_probe"
            elif cls == "select_function_call":
                base_fn = fn.rsplit(".", 1)[-1]
                if fn in READ_FUNCTIONS or base_fn in READ_ONLY_SQL_FUNCTIONS:
                    category = "observability_read_only"; approved = True
                elif base_fn in SCRATCH_CONTROL_FUNCTIONS and role == "postgres":
                    category = "scratch_installation_control"; approved = True
                elif fn in FIXTURE_WRITE_FUNCTIONS:
                    write_like = True
                    category = "fixture_closed_set"
                    approved = role == "w5_fixture"
                elif fn in RUNTIME_WRITE_FUNCTIONS:
                    write_like = True
                    category = "runtime_approved_entrypoint"
                    approved = role in RUNTIME_WRITE_FUNCTIONS[fn]
                else:
                    write_like = True
                    category = "unexplained"
            elif cls == "select":
                category = "observability_read_only"; approved = True

            row = _statement_key(info, entry)
            row.update({"category": category, "write_like": write_like, "committed_write": committed_write, "function": fn, "approved": approved, "result_ok": ok, "sqlstate": entry.get("result_sqlstate")})
            surfaces.append(row)
            if write_like and committed_write:
                if not approved:
                    unapproved.append({k: row[k] for k in ("connection_label", "backend_pid", "sequence", "role", "application_name", "classification", "statement_sha256", "statement_text", "function", "category")})
                if role not in EXPECTED_ROLES:
                    unauthorized.append({k: row[k] for k in ("connection_label", "backend_pid", "sequence", "role", "application_name", "statement_sha256", "statement_text", "function", "category")})
                if category == "unexplained":
                    unexplained.append({k: row[k] for k in ("connection_label", "backend_pid", "sequence", "role", "application_name", "statement_sha256", "statement_text", "function")})
            elif write_like and approved is False and ok:
                unapproved.append({k: row[k] for k in ("connection_label", "backend_pid", "sequence", "role", "application_name", "classification", "statement_sha256", "statement_text", "function", "category")})

    invariant_evidence = {}
    invariant_ok = True
    for rel, needles in {
        "v26/w5/lane_a/gate_runners.py": ["_register_scratch_connections(context, scratch)"],
        "v26/w5/lane_b/gate_runners.py": ["_register_scratch_connections(context, scratch)"],
        "v26/w5/lane_c/observation_probes.py": ["register(conn)"],
    }.items():
        path = Path(w5_dir).parent.parent / rel
        try:
            text = path.read_text(encoding="utf-8")
            ok = all(piece in text for piece in needles)
        except OSError:
            ok = False
        invariant_evidence[rel] = {"sweep_registration_pattern_present": ok, "required_patterns": needles}
        invariant_ok = invariant_ok and ok
    if not invariant_ok:
        limitations.append("cannot prove harness sweep-registers every scratch connection from static Lane A/B/C integration evidence")
    complete = not limitations
    return {
        "schema_version": "w5-write-surface-audit-v1",
        "audit_version": WRITE_SURFACE_AUDIT_VERSION,
        "audit_complete": complete,
        "connection_registration_invariant": {"proven": invariant_ok, "invariant": "Lane A/B/C runners sweep-register every scratch/created connection before runner return", "static_evidence": invariant_evidence},
        "limitations": limitations,
        "unauthorized_committed_rows": unauthorized,
        "unapproved_write_surfaces": unapproved,
        "unexplained_committed_rows": unexplained,
        "statement_surface_count": len(surfaces),
        "connection_count": len(connections),
        "registered_roles": sorted({str(getattr(conn, "connect_user", None) or getattr(conn, "user", None) or "unknown") for conn in connections}),
        "statement_surfaces": surfaces,
        "static_evidence": _static_evidence(Path(w5_dir)),
        "artifact_digest": _sha({"surfaces": surfaces, "unauthorized": unauthorized, "unapproved": unapproved, "unexplained": unexplained}),
    }
