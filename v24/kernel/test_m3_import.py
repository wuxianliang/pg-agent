#!/usr/bin/env python3
"""M3 import gate: real v2 shape, ordinal generation, quarantine, replay-safe apply."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.s1.setup_db import server_helper_scope, setup_db
from v24.kernel.import_sessions import inspect_rows


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def principal(conn):
    return one(conn, "SELECT v24.principal_id(session_user)")


def count(conn, table):
    value = one(conn, f"SELECT count(*) FROM v24.{table}")
    conn.rollback()
    return value


BUDGET = {"steps": 2, "tokens": 100, "tool_calls": 1, "wall_ms": 1000}


def make_run(conn, key):
    scope = one(conn, "SELECT v24.scope_control('create_root',NULL,'{}',NULL,%s)",
                (key + "-scope",))["emitted"][0]
    started = one(conn, "SELECT v24.start(%s,NULL,%s::jsonb,%s::jsonb,%s)",
                  (scope, json.dumps({}), json.dumps(BUDGET), key))
    check(started["disposition"] == "committed", started)
    conn.commit()
    return started["emitted"][0]


def binding(run, scope="scope", at="2026-12-08T00:00:00Z"):
    return {"run_id": run, "scope_id": scope, "at": at}


def import_fixture(run_a, run_b):
    sid_a, sid_b = str(uuid4()), str(uuid4())
    stale = str(uuid4())
    rows = [
        # Multiple ordered bindings: the active ordinal is derived, not assumed one.
        {"session_id": sid_a, "owner_principal_id": "local", "active_run_id": run_b,
         "active_binding": binding(run_b), "counter_origin": "legacy_approx",
         "bindings": [binding(run_a, at="2026-12-08T00:00:00Z"),
                      binding(run_b, at="2026-12-08T00:01:00Z")],
         "receipts": [], "start_index": {}},
        # A legacy-approximate row whose active binding was never copied into
        # bindings is still single-evidence and imports as generation one.  The
        # absent receipts/start_index keys are explicitly tolerated only in this
        # single-binding case.
        {"session_id": sid_b, "owner_principal_id": "local", "active_run_id": run_a,
         "active_binding": binding(run_a), "counter_origin": "legacy_approx",
         "bindings": []},
        # The remaining rows are fail-closed quarantine cases.
        {"session_id": str(uuid4()), "owner_principal_id": "service", "active_run_id": run_a,
         "active_binding": binding(run_a), "bindings": [binding(run_a)],
         "receipts": {}, "start_index": {}},
        {"session_id": str(uuid4()), "owner_principal_id": "local", "active_run_id": run_b,
         "active_binding": binding(run_a), "bindings": [binding(run_a)],
         "receipts": {}, "start_index": {}},
        {"session_id": str(uuid4()), "owner_principal_id": "local", "active_run_id": run_a,
         "active_binding": binding(run_a), "bindings": [binding(run_a), binding(run_a)],
         "receipts": {}, "start_index": {}},
        {"session_id": str(uuid4()), "owner_principal_id": "local", "active_run_id": run_a,
         "active_binding": binding(run_a), "counter_origin": "legacy_approx",
         "bindings": [{"run_id": stale, "scope_id": "scope"}, binding(run_a)],
         "receipts": {}, "start_index": {}},
        {"session_id": "not-a-uuid", "owner_principal_id": "local", "active_run_id": run_a,
         "active_binding": binding(run_a), "bindings": [binding(run_a)],
         "receipts": {}, "start_index": {}},
        {"session_id": str(uuid4()), "owner_principal_id": "local", "active_run_id": None,
         "active_binding": None, "bindings": [], "state": "closed",
         "receipts": {}, "start_index": {}},
    ]
    return {"format_version": 2, "active_conversation_id": sid_a, "conversations": rows}, (sid_a, sid_b)


def test_real_v2_shape_and_quarantine(db):
    admin = db.connect("admin")
    run_a = make_run(admin, "m3-import-a")
    run_b = make_run(admin, "m3-import-b")
    run_c = make_run(admin, "m3-import-c")
    raw, imported_ids = import_fixture(run_a, run_b)
    rows = inspect_rows(raw)
    check([row["status"] for row in rows] == ["candidate"] * 2 + ["quarantined"] * 6, rows)
    check(rows[0]["binding_generation"] == 2, rows[0])
    check(rows[1]["binding_generation"] == 1, rows[1])
    check([row["reason"] for row in rows[2:]] == [
        "owner_mapping_required", "active_binding_mismatch", "ambiguous_bindings",
        "legacy_approx_incomplete", "invalid_session_id", "active_binding_mismatch"], rows)
    check({row["session_id"] for row in rows[:2]} == set(imported_ids), rows[:2])
    canonical = inspect_rows({"sessions": raw["conversations"]})
    check([(row["status"], row.get("reason"), row.get("binding_generation")) for row in canonical] ==
          [(row["status"], row.get("reason"), row.get("binding_generation")) for row in rows],
          "canonical sessions spelling drifted")
    try:
        inspect_rows({"sessions": [], "conversations": raw["conversations"]})
    except ValueError:
        pass
    else:
        raise AssertionError("mixed session containers were not fail-closed")

    owner = db.connect()
    before = {name: count(owner, name) for name in ("runs", "effects", "requests", "session_bindings")}
    admin.close()
    with tempfile.TemporaryDirectory(prefix="v24-m3-import-") as td:
        input_path = Path(td) / "sessions.json"
        input_path.write_text(json.dumps(raw, sort_keys=True), encoding="utf-8")
        before_bytes = input_path.read_bytes()
        reports = {}
        for mode in ("inspect", "apply", "verify"):
            report = Path(td) / f"{mode}.json"
            cmd = [sys.executable, str(ROOT / "v24/kernel/import_sessions.py"),
                   "--input", str(input_path), "--report", str(report)]
            if mode != "inspect":
                cmd += ["--dsn", db.role_dsn("admin")]
            cmd.append("--" + mode)
            proc = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
            check(proc.returncode == 0, (mode, proc.stdout, proc.stderr))
            reports[mode] = json.loads(report.read_text(encoding="utf-8"))
            check(oct(report.stat().st_mode & 0o777) == "0o600", "report mode")
            check(input_path.read_bytes() == before_bytes, "importer mutated sessions.json")
            replay = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
            check(replay.returncode != 0, "existing report was overwritten")
        check([r["status"] for r in reports["apply"]["rows"][:2]] == ["imported", "imported"],
              reports["apply"])
        check([r["status"] for r in reports["verify"]["rows"][:2]] == ["verified", "verified"],
              reports["verify"])

        # Re-apply is a durable no-overwrite replay surface: both existing rows are
        # reported as already imported and no second binding is written.
        reapply_report = Path(td) / "reapply.json"
        proc = subprocess.run([sys.executable, str(ROOT / "v24/kernel/import_sessions.py"),
                               "--input", str(input_path), "--report", str(reapply_report),
                               "--dsn", db.role_dsn("admin"), "--apply"],
                              cwd=ROOT, text=True, capture_output=True)
        check(proc.returncode == 0, (proc.stdout, proc.stderr))
        reapplied = json.loads(reapply_report.read_text(encoding="utf-8"))
        check([r["status"] for r in reapplied["rows"][:2]] == ["already_imported", "already_imported"],
              reapplied)

        # A binding/run collision is not a benign reapply: it is reported as a
        # conflict, never silently treated as already imported.
        conflict_sid = str(uuid4())
        conflict_raw = {"format_version": 2, "conversations": [
            {"session_id": conflict_sid, "owner_principal_id": "local",
             "active_run_id": run_b, "active_binding": binding(run_b),
             "bindings": [binding(run_b)], "receipts": [], "start_index": {}},
        ]}
        conflict_input = Path(td) / "conflict-sessions.json"
        conflict_input.write_text(json.dumps(conflict_raw, sort_keys=True), encoding="utf-8")
        conflict_report = Path(td) / "conflict-report.json"
        proc = subprocess.run([sys.executable, str(ROOT / "v24/kernel/import_sessions.py"),
                               "--input", str(conflict_input), "--report", str(conflict_report),
                               "--dsn", db.role_dsn("admin"), "--apply"],
                              cwd=ROOT, text=True, capture_output=True)
        check(proc.returncode == 0, (proc.stdout, proc.stderr))
        conflict_rows = json.loads(conflict_report.read_text(encoding="utf-8"))["rows"]
        check(conflict_rows[0]["status"] == "conflict" and
              conflict_rows[0]["reason"] == "binding_conflict", conflict_rows)

        # The report path is reserved before any SQL mutation.  If it already
        # exists, even a valid unimported row must remain unimported.
        reserved_sid = str(uuid4())
        reserved_raw = {"format_version": 2, "conversations": [
            {"session_id": reserved_sid, "owner_principal_id": "local",
             "active_run_id": run_c, "active_binding": binding(run_c),
             "bindings": [binding(run_c)], "receipts": [], "start_index": {}},
        ]}
        reserved_input = Path(td) / "reserved-sessions.json"
        reserved_input.write_text(json.dumps(reserved_raw, sort_keys=True), encoding="utf-8")
        reserved_report = Path(td) / "reserved-report.json"
        reserved_report.write_text("pre-existing evidence placeholder\n", encoding="utf-8")
        bindings_before_reserved = count(owner, "session_bindings")
        proc = subprocess.run([sys.executable, str(ROOT / "v24/kernel/import_sessions.py"),
                               "--input", str(reserved_input), "--report", str(reserved_report),
                               "--dsn", db.role_dsn("admin"), "--apply"],
                              cwd=ROOT, text=True, capture_output=True)
        check(proc.returncode == 2 and "import_error" in proc.stderr,
              (proc.returncode, proc.stdout, proc.stderr))
        check(count(owner, "session_bindings") == bindings_before_reserved,
              "existing report path did not reserve before SQL mutation")
        check(reserved_report.read_text(encoding="utf-8") == "pre-existing evidence placeholder\n",
              "pre-existing report was overwritten")

    admin = db.connect("admin")
    pa = principal(admin)
    first = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, imported_ids[0]))
    second = one(admin, "SELECT v24.resolve_session(%s,%s)", (pa, imported_ids[1]))
    check(first["session"]["binding_generation"] == 2, first)
    provenance = first["session"]["import_provenance"]
    check(provenance["binding_generation_derivation"] == "legacy_active_binding_ordinal", provenance)
    check(provenance["derived"] is True and len(provenance["source_sha256"]) == 64, provenance)
    check(second["session"]["binding_generation"] == 1, second)
    second_provenance = second["session"]["import_provenance"]
    check(second_provenance["binding_generation_derivation"] == "legacy_active_binding_only",
          second_provenance)
    after = {name: count(owner, name) for name in before}
    check(after["session_bindings"] == before["session_bindings"] + 2, (before, after))
    check(all(after[name] == before[name] for name in ("runs", "effects", "requests")),
          (before, after))
    admin.close()
    owner.close()
    print("[passed] m3_import_real_v2_shape_quarantine_reapply")


def main():
    with server_helper_scope(), setup_db() as db:
        test_real_v2_shape_and_quarantine(db)
    print("[passed] v24 kernel M3 import")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
