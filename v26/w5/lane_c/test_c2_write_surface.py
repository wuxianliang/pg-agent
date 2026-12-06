#!/usr/bin/env python3
"""C2 narrow test: write-surface audit positive/negative/coverage semantics."""
from __future__ import annotations

import hashlib
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lane_a.narrow import run_narrow  # noqa: E402
from lane_c.facts import derive_gate_facts  # noqa: E402
from lane_c.write_surface import audit_write_surfaces  # noqa: E402


def classification(sql: str) -> dict:
    first = sql.split(None, 1)[0].upper()
    if first == "BEGIN":
        return {"first_keyword": first, "statement_class": "transaction_begin", "transaction_control": "begin", "dml_kind": None, "is_select": False, "is_function_call": False}
    if first == "COMMIT":
        return {"first_keyword": first, "statement_class": "transaction_commit", "transaction_control": "commit", "dml_kind": None, "is_select": False, "is_function_call": False}
    if first in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
        return {"first_keyword": first, "statement_class": "dml_" + first.lower(), "transaction_control": None, "dml_kind": first.lower(), "is_select": False, "is_function_call": False}
    fn = first == "SELECT" and "w5spike.w5" in sql.lower() and "(" in sql
    return {"first_keyword": first, "statement_class": "select_function_call" if fn else "select", "transaction_control": None, "dml_kind": None, "is_select": first == "SELECT", "is_function_call": fn}


def entry(seq: int, role: str, sql: str, *, ok: bool = True, sqlstate: str = "", before: str = "PQTRANS_IDLE", after: str = "PQTRANS_IDLE") -> dict:
    cls = classification(sql)
    out = {
        "sequence": seq,
        "api": "execute",
        "user": role,
        "role": role,
        "session_user": role,
        "current_user": role,
        "application_name": "c2-narrow",
        "backend_pid": 1000 + seq,
        "transaction_status_before": before,
        "transaction_status_after": after,
        "completion_state": "complete",
        "result_status": "PGRES_TUPLES_OK" if ok else "PGRES_FATAL_ERROR",
        "result_ok": ok,
        "result_sqlstate": sqlstate,
        "result_command_status": "SELECT 1" if ok else "",
        "statement_text": sql[:240],
        "statement_text_truncated": len(sql) > 240,
        "statement_text_limit": 240,
        "statement_length": len(sql),
        "statement_sha256": hashlib.sha256(sql.encode()).hexdigest(),
        "classification": cls,
    }
    return out


class FakeConnection:
    def __init__(self, role: str, entries: list[dict], label: str | None = None):
        self.connect_user = role
        self.user = role
        self.label = label or role + "-conn"
        self.backend_pid = 4242
        self.closed = True
        self.broken = False
        self._entries = entries

    def statement_surface(self):
        return list(self._entries)


def positive_connections() -> list[FakeConnection]:
    return [
        FakeConnection("w5_fixture", [entry(1, "w5_fixture", "BEGIN", before="PQTRANS_IDLE", after="PQTRANS_INTRANS"), entry(2, "w5_fixture", "SELECT w5spike.w5fx_write_target('K')", before="PQTRANS_INTRANS", after="PQTRANS_INTRANS"), entry(3, "w5_fixture", "COMMIT", before="PQTRANS_INTRANS", after="PQTRANS_IDLE")]),
        FakeConnection("w5_owner", [entry(1, "w5_owner", "SELECT w5spike.w5ep_final_close('F','E')")]),
        FakeConnection("w5_ordinary", [entry(1, "w5_ordinary", "SELECT w5spike.w5ordinary_forward_write('K','{}')")]),
        FakeConnection("w5_auditor", [entry(1, "w5_auditor", "SELECT * FROM w5spike.inverse_ledger")]),
    ]


def main(t) -> None:
    positive = audit_write_surfaces(positive_connections(), w5_dir=Path("v26/w5"))
    t.check(
        "positive_allowlisted_surface",
        "approved runtime/fixture/read-only/transaction-control surfaces produce measured empty closure lists",
        positive["audit_complete"] is True and positive["unauthorized_committed_rows"] == [] and positive["unapproved_write_surfaces"] == [] and positive["unexplained_committed_rows"] == [],
        counts={"surfaces": positive["statement_surface_count"], "connections": positive["connection_count"]},
    )
    t.check(
        "bounded_redacted_artifact_detail",
        "surface rows preserve role/application/class/hash/count detail without requiring secret values",
        all(row.get("role") and row.get("application_name") and row.get("classification") and row.get("statement_sha256") for row in positive["statement_surfaces"]),
        first=positive["statement_surfaces"][0] if positive["statement_surfaces"] else {},
    )
    t.check(
        "registration_invariant_and_catalog_static_evidence",
        "stronger Lane A/B/C connection-registration invariant is statically proven and fixture catalog path resolves",
        positive["connection_registration_invariant"]["proven"] is True
        and positive["static_evidence"]["fixture_catalog"]["exists"] is True
        and all(isinstance(row.get("backend_pid"), int) for row in positive["statement_surfaces"])
        and all(isinstance(row.get("truncated"), bool) for row in positive["statement_surfaces"]),
        invariant=positive["connection_registration_invariant"],
        fixture_catalog=positive["static_evidence"]["fixture_catalog"],
    )

    negative_entries = [entry(1, "rogue_role", "INSERT INTO w5spike.effect_target VALUES ('x')")]
    negative = audit_write_surfaces(positive_connections() + [FakeConnection("rogue_role", negative_entries, "rogue-conn")], w5_dir=Path("v26/w5"))
    t.check(
        "negative_direct_committed_write",
        "committed direct base-table write is unapproved and unauthorized",
        len(negative["unapproved_write_surfaces"]) == 1 and len(negative["unauthorized_committed_rows"]) == 1,
        unapproved=negative["unapproved_write_surfaces"],
        unauthorized=negative["unauthorized_committed_rows"],
    )
    facts_negative = derive_gate_facts(raw_by_cell={}, write_surface_audit=negative)["facts"]["write_surfaces"]
    t.check(
        "negative_lists_are_nonempty_measurements",
        "affirmatively contradictory audit emits nonempty write-surface lists",
        bool(facts_negative["unapproved_write_surfaces"]) and bool(facts_negative["unauthorized_committed_rows"]),
    )

    incomplete = audit_write_surfaces([positive_connections()[0]], w5_dir=Path("v26/w5"))
    facts_incomplete = derive_gate_facts(raw_by_cell={}, write_surface_audit=incomplete)
    t.check(
        "incomplete_connection_coverage_not_vacuous_pass",
        "missing harness role coverage is a limitation and write-surface facts are omitted",
        incomplete["audit_complete"] is False and bool(incomplete["limitations"]) and "write_surfaces" not in facts_incomplete["facts"],
        limitations=incomplete["limitations"],
    )


if __name__ == "__main__":
    raise SystemExit(run_narrow("test_c2_write_surface", main))
