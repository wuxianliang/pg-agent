#!/usr/bin/env python3
"""M1 HostDB surface gate: audited RPC surface, roles and fail-closed SQL."""
from __future__ import annotations

import sys
from pathlib import Path
from uuid import uuid4

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v24.host.db import HostContractError, HostDB
from v24.s1.setup_db import server_helper_scope, setup_db


def check(value, detail=""):
    if not value:
        raise AssertionError(detail or "check failed")


def one(conn, sql, params=()):
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchone()[0]


def test_whitelist_is_live(host):
    try:
        host._call(host.control, "SELECT 1", ())
    except HostContractError as exc:
        check(str(exc) == "sql_function_not_allowed", str(exc))
    else:
        raise AssertionError("arbitrary SQL reached the host transport")
    try:
        host._call(host.control, "SELECT * FROM v24.runs", ())
    except HostContractError:
        pass
    else:
        raise AssertionError("raw table SQL passed the HostDB validator")
    print("[passed] whitelist_is_live")


def test_typed_methods_choose_roles(host):
    calls = []
    original = host._call
    def spy(conn, sql, params, **kwargs):
        calls.append((sql, conn is host.control, conn is host.service))
        if sql.startswith("SELECT to_jsonb(t)"):
            return []
        return {"v": 1, "disposition": "committed"}
    host._call = spy
    try:
        run = str(uuid4())
        host.poll(run, 0)
        host.wait_check(run, 1, 1, 0)
        host.start(str(uuid4()), str(uuid4()), {}, {}, "k-start")
        host.cancel(run, 1, "k-cancel")
        host.steer(run, "x", 1, "k-steer")
        host.respond(run, str(uuid4()), {}, 1, "k-respond")
        principal, session = str(uuid4()), str(uuid4())
        host.resolve_session(principal, session)
        host.session_start(principal, session, str(uuid4()), None, {}, {}, "k-session-start")
        host.session_cancel(principal, session, run, 1, "k-session-cancel")
        host.session_steer(principal, session, "x", {}, {}, run, 1, "k-session-steer")
        host.session_respond(principal, session, str(uuid4()), {}, run, 1, "k-session-respond")
        host.scope_control("create_root", None, {}, "r", "k-scope")
        host.install(str(uuid4()), None, b"{}", b"0" * 32, "k-install")
        host.fiber_control(str(uuid4()), "on", 0, "k-fiber")
        host.dispose(str(uuid4()), "k-dispose")
        host.recoverable_effects(str(uuid4()), 1)
        host.recover(str(uuid4()), "k-recover", 1)
        host.claim(str(uuid4()), 1)
        host.settle(str(uuid4()), "success", {"attempt": 1, "fence": 1, "owner": "w"}, "x", {})
    finally:
        host._call = original
    product = calls[:16]
    check(all(is_control for _sql, is_control, _is_service in product),
          "product command/query was sent on the service connection")
    check(not any(is_service for _sql, _is_control, is_service in product),
          "product command used service role")
    check(calls[16][1] and not calls[16][2], "recovery left control role")
    check(all(is_service and not is_control for _sql, is_control, is_service in calls[17:]),
          "claim/settle left service role")
    print("[passed] typed_methods_choose_roles")


def test_execute_and_catalog_matrix(fixture, host):
    admin = fixture.connect()
    try:
        rows = one(admin, """
            SELECT p.proname::text, p.prosecdef, p.provolatile,
                   pg_catalog.has_function_privilege('v24_admin', p.oid, 'EXECUTE'),
                   pg_catalog.has_function_privilege('v24_service', p.oid, 'EXECUTE'),
                   pg_catalog.has_function_privilege('v24_operator', p.oid, 'EXECUTE'),
                   p.prosrc ~* '\\m(insert|update|delete|pg_advisory[a-z_0-9]*)\\M'
              FROM pg_catalog.pg_proc p
              JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
             WHERE n.nspname='v24' AND p.proname IN
                   ('poll','wait_check','host_scopes','host_runs','host_effects',
                    'host_run_effects','host_effect','host_scope_installs',
                    'host_install_fibers','host_run_pins','host_request',
                    'recoverable_effects','start','cancel','steer','respond','advance',
                    'resolve_session','session_start','session_cancel','session_steer',
                    'session_respond')
             ORDER BY p.proname
        """)
        # psycopg fetchone only handled first row above if any; use a cursor for all rows.
        with admin.cursor() as cur:
            cur.execute("""
                SELECT p.proname::text, p.prosecdef, p.provolatile,
                       pg_catalog.has_function_privilege('v24_admin', p.oid, 'EXECUTE'),
                       pg_catalog.has_function_privilege('v24_service', p.oid, 'EXECUTE'),
                       pg_catalog.has_function_privilege('v24_operator', p.oid, 'EXECUTE'),
                       p.prosrc ~* '\\m(insert|update|delete|pg_advisory[a-z_0-9]*)\\M'
                  FROM pg_catalog.pg_proc p
                  JOIN pg_catalog.pg_namespace n ON n.oid=p.pronamespace
                 WHERE n.nspname='v24' AND p.proname IN
                       ('poll','wait_check','host_scopes','host_runs','host_effects',
                        'host_run_effects','host_effect','host_scope_installs',
                        'host_install_fibers','host_run_pins','host_request',
                        'recoverable_effects','start','cancel','steer','respond','advance',
                        'resolve_session','session_start','session_cancel','session_steer',
                        'session_respond')
                 ORDER BY p.proname
            """)
            rows = cur.fetchall()
        check(len(rows) == 23, f"catalog matrix rows={len(rows)}")
        by_name = {row[0]: row for row in rows}
        for name in ("poll", "wait_check", "recoverable_effects") + tuple(
                n for n in by_name if n.startswith("host_")):
            row = by_name[name]
            check(row[1] and row[2] == "s" and not row[6],
                  f"{name} is not a read-only stable definer without writes/advisory")
            check(row[3] and row[4] and row[5], f"{name} EXECUTE matrix drift")
        resolve = by_name["resolve_session"]
        check(resolve[1] and resolve[2] == "s" and not resolve[6],
              "resolve_session is not a read-only stable definer")
        check(resolve[3] and not resolve[4] and resolve[5],
              "resolve_session EXECUTE matrix drift")
        for name in ("start", "cancel", "steer", "respond"):
            row = by_name[name]
            check(not row[1] and row[2] == "v" and row[3] and row[4] and row[5],
                  f"{name} entrypoint contract drift")
        for name in ("session_start", "session_cancel", "session_steer", "session_respond"):
            row = by_name[name]
            check(row[1] and row[2] == "v" and row[3] and not row[4] and row[5],
                  f"{name} session entrypoint contract drift")
        check(by_name["advance"][1] and by_name["advance"][2] == "v", "advance contract drift")
        admin.commit()
    finally:
        admin.close()
    print("[passed] execute_and_catalog_matrix")


def test_raw_table_access_denied(host):
    for conn, label in ((host.control, "control"), (host.service, "service")):
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT count(*) FROM v24.runs")
        except psycopg2.errors.InsufficientPrivilege:
            conn.rollback()
        else:
            conn.rollback()
            raise AssertionError(f"{label} role can read raw v24.runs")
    print("[passed] raw_table_access_denied")


def test_public_read_rpc_executes(host):
    missing = str(uuid4())
    poll = host.poll(missing, 0)
    wait = host.wait_check(missing, 1, 1, 0)
    check(isinstance(poll, dict) and isinstance(wait, dict), "typed read RPC did not execute")
    check("error" in poll and "error" in wait, "missing run unexpectedly visible")
    print("[passed] public_read_rpc_executes")


def main():
    with server_helper_scope(), setup_db() as fixture:
        host = HostDB(fixture.role_dsn("admin"), fixture.role_dsn("service"))
        try:
            test_whitelist_is_live(host)
            test_typed_methods_choose_roles(host)
            test_execute_and_catalog_matrix(fixture, host)
            test_raw_table_access_denied(host)
            test_public_read_rpc_executes(host)
        finally:
            host.close()
    print("[passed] v24 kernel M1 HostDB surface (M2 recovery overload row included)")


if __name__ == "__main__":
    main()
