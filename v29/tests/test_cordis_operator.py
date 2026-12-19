#!/usr/bin/env python3
"""V29 G2 B6.A gate: the operator authority surface.

`v29_cordis.debt_resolve(bytea)` is the one frozen G0 entrypoint with no v24
counterpart — v24 had no operator commands, debts were written inline by the
single writer. This gate proves the v29 implementation: authorization is the
operator group (not the declared principal), a valid resolution appends one
`debt_resolutions` row and moves the debt to `resolved` / `accepted_unknown`,
and a repeat of the same `(debt_id, resolution_ref)` replays instead of
appending history.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29.contracts.envelope import canonical_json_bytes  # noqa: E402

CASES = 0


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _request(debt_id: str, kind: str, ref: str) -> bytes:
    return canonical_json_bytes({
        "schema": "v29-cordis-command-request/v1",
        "v": 1,
        "principal": "operator",
        "request_key": "k-" + ref,
        "method": "debt_resolve",
        "payload": {"debt_id": debt_id, "resolution_kind": kind,
                    "resolution_ref": ref, "evidence_ref": "ev-" + ref},
    })


def check_live() -> None:
    import json

    import v29.migrations as migrations

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "b6op") as cluster:
        bootstrap = cluster.connect()
        try:
            registry = migrations._load_step_registry(profile="g2")
            check(
                migrations._apply_registered_steps(bootstrap, registry) == list(migrations.G2_REQUIRED_VERSIONS),
                "G2 chain applies for the operator gate",
            )
            with bootstrap.cursor() as cursor:
                suffix = uuid.uuid4().hex[:8]
                operator = "b6op_" + suffix
                other = "b6rt_" + suffix
                cursor.execute(
                    f"CREATE ROLE {operator} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                    f"NOREPLICATION NOBYPASSRLS"
                )
                cursor.execute(f"CREATE ROLE {other} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE "
                               f"NOREPLICATION NOBYPASSRLS")
                cursor.execute(f"GRANT v29_operator TO {operator}")
                cursor.execute(f"GRANT v29_runtime TO {other}")
            bootstrap.commit()

            with bootstrap.cursor() as cursor:
                cursor.execute("SET ROLE v29_cordis_executor")
                cursor.execute(
                    "INSERT INTO v29_cordis.debts (debt_id, kind, state, principal, reason_code) "
                    "VALUES (gen_random_uuid(), 'inverse', 'open', 'fixture', 'inverse_unknown') "
                    "RETURNING debt_id"
                )
                debt_id = cursor.fetchone()[0]
                cursor.execute(
                    "INSERT INTO v29_cordis.debts (debt_id, kind, state, principal, reason_code) "
                    "VALUES (gen_random_uuid(), 'inverse', 'open', 'fixture', 'inverse_unknown') "
                    "RETURNING debt_id"
                )
                resolved_debt_id = cursor.fetchone()[0]
            bootstrap.commit()

            op = cluster.connect(login=operator)
            try:
                with op.cursor() as cursor:
                    cursor.execute("SELECT n.nspname || '.' || p.proname FROM pg_proc p "
                                   "JOIN pg_namespace n ON n.oid = p.pronamespace "
                                   "WHERE n.nspname = 'v29_cordis' AND p.proname = 'debt_resolve'")
                    check(cursor.fetchone() is not None, "debt_resolve exists in v29_cordis")
                    cursor.execute("SELECT proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
                                   "WHERE n.nspname='v29_cordis' AND p.proname='debt_resolve'")
                    config = ",".join(cursor.fetchone()[0] or ())
                    check("search_path=v29_cordis, v29_exec, pg_catalog" in config,
                          "debt_resolve keeps the frozen G0 search_path")
                    cursor.execute("SELECT has_function_privilege(current_user, "
                                   "'v29_cordis.debt_resolve(bytea)', 'EXECUTE')")
                    check(cursor.fetchone()[0] is True, "the operator group holds EXECUTE")
                    cursor.execute("SELECT has_function_privilege('public', "
                                   "'v29_cordis.debt_resolve(bytea)', 'EXECUTE')")
                    check(cursor.fetchone()[0] is False, "PUBLIC has no EXECUTE")
                op.commit()

                with op.cursor() as cursor:
                    cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (_request(str(debt_id), "accepted_unknown", "r1"),))
                    first = json.loads(bytes(cursor.fetchone()[0]).decode())
                op.commit()
                check(first["disposition"] == "committed", "a valid resolution commits")
                check(first["result"]["state"] == "accepted_unknown", "the debt moves to accepted_unknown")

                with op.cursor() as cursor:
                    cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (_request(str(debt_id), "accepted_unknown", "r1"),))
                    second = json.loads(bytes(cursor.fetchone()[0]).decode())
                op.commit()
                check(second["disposition"] == "replay", "the same resolution_ref replays")

                with bootstrap.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions")
                    resolutions_before_resolved = cursor.fetchone()[0]
                resolved_request = _request(str(resolved_debt_id), "resolved", "s1")
                with op.cursor() as cursor:
                    cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (resolved_request,))
                    resolved_first = json.loads(bytes(cursor.fetchone()[0]).decode())
                op.commit()
                check(resolved_first["disposition"] == "committed", "a resolved resolution commits")
                check(resolved_first["result"]["state"] == "resolved", "the second debt moves to resolved")

                with bootstrap.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions")
                    resolved_count_before = cursor.fetchone()[0]
                check(resolved_count_before == resolutions_before_resolved + 1,
                      "the resolved commit appends one history row")
                with op.cursor() as cursor:
                    cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (resolved_request,))
                    resolved_second = json.loads(bytes(cursor.fetchone()[0]).decode())
                op.commit()
                check(resolved_second["disposition"] == "replay",
                      "an exact retry of a resolved resolution replays")
                check(resolved_second["result"]["resolution_id"] == resolved_first["result"]["resolution_id"],
                      "the resolved replay returns the original resolution_id")
                with bootstrap.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions")
                    check(cursor.fetchone()[0] == resolved_count_before,
                          "the resolved exact retry leaves debt_resolutions unchanged")

                with op.cursor() as cursor:
                    cursor.execute(
                        "SELECT v29_cordis.debt_resolve(%s::bytea)",
                        (_request(str(resolved_debt_id), "resolved", "s2"),),
                    )
                    new_terminal = json.loads(bytes(cursor.fetchone()[0]).decode())
                op.commit()
                check(new_terminal.get("error", {}).get("code") == "already_terminal",
                      "a new resolution_ref against a resolved debt remains terminal")
            finally:
                op.close()

            with bootstrap.cursor() as cursor:
                cursor.execute("SET ROLE v29_cordis_executor")
                cursor.execute("SELECT state, resolution_ref, resolved_at IS NOT NULL FROM v29_cordis.debts "
                               "WHERE debt_id = %s", (debt_id,))
                state, ref, resolved = cursor.fetchone()
                check(state == "accepted_unknown", "the debt row records accepted_unknown")
                check(ref == "r1" and resolved is True, "resolution_ref and resolved_at are both set")
                cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions WHERE debt_id = %s", (debt_id,))
                check(cursor.fetchone()[0] == 1, "exactly one history row was appended")
                cursor.execute("SELECT resolution_kind, principal FROM v29_cordis.debt_resolutions WHERE debt_id = %s",
                               (debt_id,))
                kind, principal = cursor.fetchone()
                check(kind == "accepted_unknown", "the history row carries the accepted_unknown kind")
                cursor.execute("SELECT md5(%s::text)::uuid::text", (operator,))
                check(principal == cursor.fetchone()[0], "the history row records the acting principal")
                cursor.execute("SELECT state, resolution_ref FROM v29_cordis.debts WHERE debt_id = %s",
                               (resolved_debt_id,))
                resolved_state, resolved_ref = cursor.fetchone()
                check((resolved_state, resolved_ref) == ("resolved", "s1"),
                      "the resolved debt keeps its terminal resolution")
                cursor.execute("SELECT count(*) FROM v29_cordis.debt_resolutions WHERE debt_id = %s",
                               (resolved_debt_id,))
                check(cursor.fetchone()[0] == 1, "the resolved retry and terminal refusal append no history")
            bootstrap.rollback()

            rt = cluster.connect(login=other)
            try:
                with rt.cursor() as cursor:
                    cursor.execute("SELECT has_function_privilege(current_user, "
                                   "'v29_cordis.debt_resolve(bytea)', 'EXECUTE')")
                    check(cursor.fetchone()[0] is False, "a runtime-only login has no EXECUTE")
                rt.commit()
            finally:
                rt.close()
        finally:
            bootstrap.close()


def main() -> int:
    check_live()
    print(f"[passed] v29 g2 b6 operator authority; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
