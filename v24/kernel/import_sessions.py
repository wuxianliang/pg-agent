#!/usr/bin/env python3
"""Offline-capable legacy sessions.json binding import tool.

M2 provides the fail-closed tool and admin-only SQL RPC.  It never mutates the
input file, never creates runs/effects, and writes reports with O_EXCL/0600.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path

import psycopg2
from psycopg2.extras import Json


def _uuid(value):
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def _rows(raw):
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        # Actual sessions.json v2 uses ``conversations``; canonical offline
        # fixtures may use ``sessions``. Exactly one well-formed spelling may
        # be present; mixed or malformed containers are ambiguous evidence.
        has_sessions = "sessions" in raw
        has_conversations = "conversations" in raw
        if has_sessions != has_conversations:
            rows = raw.get("sessions") if has_sessions else raw.get("conversations")
            if isinstance(rows, list):
                return rows
    raise ValueError("sessions_json_shape")


def inspect_rows(raw):
    rows = []
    for index, row in enumerate(_rows(raw)):
        if not isinstance(row, dict):
            rows.append({"index": index, "status": "quarantined", "reason": "row_not_object"})
            continue
        sid = _uuid(row.get("session_id"))
        owner = row.get("owner_principal_id", "local")
        active_run = _uuid(row.get("active_run_id"))
        active_binding = row.get("active_binding") if isinstance(row.get("active_binding"), dict) else None
        binding_run = _uuid((active_binding or {}).get("run_id"))
        bindings = row.get("bindings") if isinstance(row.get("bindings"), list) else []
        result = {"index": index, "session_id": sid, "run_id": active_run,
                  "status": "candidate", "binding_generation": None}
        if sid is None:
            result.update(status="quarantined", reason="invalid_session_id")
        elif owner != "local":
            result.update(status="quarantined", reason="owner_mapping_required")
        elif active_run is None or active_binding is None or binding_run != active_run:
            result.update(status="quarantined", reason="active_binding_mismatch")
        else:
            matches = [i for i, binding in enumerate(bindings)
                       if isinstance(binding, dict) and _uuid(binding.get("run_id")) == active_run]
            if not bindings:
                generation = 1
            elif len(matches) == 1:
                generation = matches[0] + 1
            else:
                generation = None
            if generation is None:
                result.update(status="quarantined", reason="ambiguous_bindings")
            elif row.get("counter_origin") == "legacy_approx" and len(bindings) > 1 and (
                    not isinstance(row.get("receipts"), list)
                    or not isinstance(row.get("start_index"), dict)
                    or any(not isinstance(binding, dict) or not binding.get("at")
                           for binding in bindings)):
                result.update(status="quarantined", reason="legacy_approx_incomplete")
            else:
                result["binding_generation"] = generation
        rows.append(result)
    return rows


def _reserve_report(path):
    """Reserve the evidence path before any SQL mutation can be attempted."""
    return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)


def _write_report(fd, path, report):
    try:
        stream = os.fdopen(fd, "w", encoding="utf-8")
    except Exception:
        os.close(fd)
        raise
    with stream:
        json.dump(report, stream, indent=2, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(path, 0o600)


def _provenance(row, source_digest):
    bindings = row.get("bindings") if isinstance(row.get("bindings"), list) else []
    derivation = ("legacy_active_binding_ordinal" if bindings
                  else "legacy_active_binding_only")
    return {"source": "sessions.json", "source_sha256": source_digest,
            "legacy_owner_principal_id": row.get("owner_principal_id", "local"),
            "counter_origin": row.get("counter_origin"),
            "binding_generation_derivation": derivation,
            "approximate": row.get("counter_origin") == "legacy_approx",
            "derived": True}


def _call(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def apply_rows(dsn, raw):
    candidates = inspect_rows(raw)
    source_digest = hashlib.sha256(json.dumps(raw, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()
    original = {index: row for index, row in enumerate(_rows(raw)) if isinstance(row, dict)}
    conn = psycopg2.connect(dsn)
    try:
        principal = _call(conn, "SELECT v24.principal_id(session_user)")
        for item in candidates:
            if item["status"] != "candidate":
                continue
            source = original[item["index"]]
            response = _call(conn,
                "SELECT v24.session_import_binding(%s,%s,%s,NULL,%s)",
                (item["session_id"], item["run_id"], item["binding_generation"],
                 Json(_provenance(source, source_digest))))
            if response.get("disposition") == "imported":
                item["status"] = "imported"
            elif response.get("error", {}).get("code") == "request_conflict":
                resolved = _call(conn, "SELECT v24.resolve_session(%s,%s)",
                                 (principal, item["session_id"]))
                session = resolved.get("session") if isinstance(resolved, dict) else None
                if session and session.get("current_run_id") == item["run_id"] and (
                        session.get("binding_generation") == item["binding_generation"]):
                    item["status"] = "already_imported"
                else:
                    item["status"] = "conflict"
                    item["reason"] = "binding_conflict"
            else:
                item["status"] = "quarantined"
                item["reason"] = response.get("error", {}).get("code", "import_rejected")
        conn.commit()
        return candidates
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def verify_rows(dsn, raw):
    rows = inspect_rows(raw)
    conn = psycopg2.connect(dsn)
    try:
        principal = _call(conn, "SELECT v24.principal_id(session_user)")
        for item in rows:
            if item["status"] != "candidate":
                continue
            resolved = _call(conn, "SELECT v24.resolve_session(%s,%s)",
                             (principal, item["session_id"]))
            session = resolved.get("session") if isinstance(resolved, dict) else None
            if session and session.get("current_run_id") == item["run_id"] and (
                    session.get("binding_generation") == item["binding_generation"]):
                item["status"] = "verified"
            else:
                item["status"] = "mismatch"
        conn.rollback()
        return rows
    finally:
        conn.close()


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--report", required=True)
    parser.add_argument("--dsn")
    mode = parser.add_mutually_exclusive_group(required=True)
    for name in ("inspect", "apply", "verify"):
        mode.add_argument("--" + name, action="store_true")
    args = parser.parse_args(argv)
    input_path = Path(args.input)
    report_path = Path(args.report)
    report_fd = None
    report_reserved = False
    try:
        before = input_path.read_bytes()
        raw = json.loads(before)
        if not args.inspect and not args.dsn:
            print("dsn_required", file=sys.stderr)
            return 2
        report_fd = _reserve_report(report_path)
        report_reserved = True
        if args.inspect:
            rows = inspect_rows(raw)
        else:
            rows = apply_rows(args.dsn, raw) if args.apply else verify_rows(args.dsn, raw)
        report = {"format": "v24-session-import-report-v1",
                  "mode": "inspect" if args.inspect else "apply" if args.apply else "verify",
                  "rows": rows}
        write_fd = report_fd
        report_fd = None
        _write_report(write_fd, report_path, report)
    except (ValueError, KeyError, psycopg2.Error, OSError):
        if report_fd is not None:
            try:
                os.close(report_fd)
            except OSError:
                pass
        if report_reserved:
            report_path.unlink(missing_ok=True)
        print("import_error", file=sys.stderr)
        return 2
    if input_path.read_bytes() != before:
        print("input_mutated", file=sys.stderr)
        return 2
    print(json.dumps({"status": "ok", "rows": len(rows)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
