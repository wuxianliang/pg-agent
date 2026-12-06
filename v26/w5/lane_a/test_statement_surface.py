#!/usr/bin/env python3
"""Narrow additive in-memory libpq statement-surface log checks."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from v26.w5.lane_a.control import W5Scratch
from v26.w5.lane_a.narrow import run_narrow


def main(t):
    with W5Scratch(prefix="v26-w5-test-surface-") as scratch:
        conn = scratch.connect("postgres", "surface_probe")
        conn.execute("BEGIN")
        conn.execute("insert into w5spike.effect_target(target_key,owner_effect_id,owner_effect_version,payload_state,target_version) values('Ksurf','eSurf',1,'{}'::jsonb,1)")
        conn.execute("update w5spike.effect_target set target_version=2 where target_key='Ksurf'")
        conn.execute("delete from w5spike.effect_target where target_key='Ksurf'")
        conn.execute('select w5spike.w5_normalize_target_keys(\'["A"]\'::jsonb)')
        sent_ns = conn.send_query("select 1")
        sent_result = conn.wait_result(time.monotonic() + 5.0)
        conn.execute("ROLLBACK")
        conn.close()
        surface = conn.statement_surface()

        classes = [row["classification"]["statement_class"] for row in surface]
        expected = [
            "transaction_begin",
            "dml_insert",
            "dml_update",
            "dml_delete",
            "select_function_call",
            "select",
            "transaction_rollback",
        ]
        t.check("statement_surface_log", "execute and send_query entries preserve transaction select DML and function-call distinctions", classes == expected, classes=classes)
        t.check(
            "statement_surface_log",
            "entries carry role application backend pid monotonic fingerprint classification transaction and result fields",
            len(surface) == 7
            and all(row["user"] == "postgres" and row["application_name"] == "surface_probe" for row in surface)
            and all(isinstance(row["backend_pid"], int) and row["backend_pid"] > 0 for row in surface)
            and all(isinstance(row["start_monotonic_ns"], int) for row in surface)
            and all(len(row["statement_sha256"]) == 64 for row in surface)
            and all("transaction_status_before" in row and "transaction_status_after" in row and "result_sqlstate" in row for row in surface),
            surface_summary=[{k: row[k] for k in ("sequence", "api", "backend_pid", "completion_state", "result_status", "result_sqlstate")} for row in surface],
        )
        send_entries = [row for row in surface if row["api"] == "send_query"]
        send_ok = (
            len(send_entries) == 1
            and send_entries[0]["dispatch_monotonic_ns"] == sent_ns
            and send_entries[0]["completion_state"] == "complete"
            and send_entries[0]["completion_monotonic_ns"] is not None
            and sent_result.ok
            and send_entries[0]["result_status"] == sent_result.status_name
        )
        t.check("statement_surface_log", "send_query entry is completed by wait_result and retained after close", conn.closed and send_ok, send_entries=send_entries, result_status=sent_result.status_name)
        select_sql = "select 1"
        t.check(
            "statement_surface_log",
            "bounded text and sha256 fingerprint match the retained send statement",
            send_entries and send_entries[0]["statement_text"] == select_sql and send_entries[0]["statement_sha256"] == hashlib.sha256(select_sql.encode()).hexdigest() and send_entries[0]["statement_text_truncated"] is False,
            entry=send_entries[0] if send_entries else {},
        )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_statement_surface", main))
