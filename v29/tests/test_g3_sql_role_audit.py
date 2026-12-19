#!/usr/bin/env python3
"""V29 G3-S5 gate (3/4): the obligation tables have one writer.

The service is the only writer of obligation state.  No business role may INSERT,
UPDATE or DELETE an obligation row directly, and no role may reach the internal
receipt or transition tables.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
GROUPS = ("v29_obligation_service", "v29_runtime", "v29_operator", "v29_readonly")
# obligation_reconciler_leases is a lease registry the baseline lets the service own
# directly; it is not obligation state and is deliberately out of scope here.
TABLES = ("external_obligations", "compensation_attempts", "obligation_receipts",
          "obligation_transitions", "execution_records", "owner_incarnations")


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0
    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-role-audit") as cluster:
        bootstrap = cluster.connect()
        handles: dict[str, object] = {}
        try:
            migrations._apply_registered_steps(bootstrap, registry)

            # 1. No business role holds table-level DML on any exec table.
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT c.relname, a.privilege_type, r.rolname "
                    "  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "  CROSS JOIN LATERAL aclexplode(c.relacl) a JOIN pg_roles r ON r.oid = a.grantee "
                    " WHERE n.nspname = 'v29_exec' AND c.relkind = 'r' "
                    "   AND a.privilege_type IN ('INSERT','UPDATE','DELETE','TRUNCATE') "
                    "   AND r.rolname = ANY(%s) "
                    "   AND c.relname = ANY(%s)",
                    (list(GROUPS), list(TABLES)))
                granted = cursor.fetchall()
            check(granted == [], f"no business role holds table DML on v29_exec, saw {granted[:3]}")

            # 2. Each role, as a real login, is refused a direct write.
            for group in GROUPS:
                login = "v29r_" + uuid.uuid4().hex[:12]
                with bootstrap.cursor() as cursor:
                    cursor.execute("CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                                   "NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                    cursor.execute("GRANT " + group + " TO " + login)
                bootstrap.commit()
                handle = cluster.connect(login=login)
                handles[group] = handle
                for table in ("external_obligations", "obligation_receipts"):
                    handle.rollback()
                    refused = False
                    try:
                        with handle.cursor() as cursor:
                            cursor.execute(
                                "INSERT INTO v29_exec." + table + " DEFAULT VALUES")
                        handle.rollback()
                    except Exception as exc:
                        handle.rollback()
                        refused = "permission denied" in str(exc).lower() or "42501" in str(exc)
                    check(refused, f"{group} cannot INSERT into {table}")

            # 3. The internal tables are invisible to business roles.
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM (VALUES ('v29_obligation_service'),('v29_runtime'),"
                    "('v29_operator'),('v29_readonly')) AS g(role_name), "
                    "LATERAL (SELECT has_table_privilege(g.role_name, 'v29_exec.obligation_receipts', 'SELECT') AS can) AS p "
                    "WHERE p.can")
                check(cursor.fetchone()[0] == 0, "no business role may read obligation_receipts")

            # 4. The operator wrapper is the only granted reconcile path.
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT has_function_privilege('v29_runtime', "
                    "'v29_exec.operator_obligation_reconcile(bytea)', 'EXECUTE'), "
                    "       has_function_privilege('v29_operator', "
                    "'v29_exec.operator_obligation_reconcile(bytea)', 'EXECUTE'), "
                    "       has_function_privilege('public', "
                    "'v29_exec.operator_obligation_reconcile(bytea)', 'EXECUTE')")
                runtime_can, operator_can, public_can = cursor.fetchone()
            check(runtime_can is False, "a runtime login cannot reconcile as an operator")
            check(operator_can is True, "an operator can reconcile")
            check(public_can is False, "PUBLIC cannot reconcile")

            # 5. Nobody can call the restore writer except its owner.
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM (VALUES ('v29_runtime'),('v29_operator'),"
                    "('v29_readonly'),('v29_obligation_service')) AS g(role_name), "
                    "LATERAL (SELECT has_function_privilege(g.role_name, "
                    "'v29_exec.restore_epoch_record_check(bytea)', 'EXECUTE') AS can) AS p "
                    "WHERE p.can")
                check(cursor.fetchone()[0] == 0, "no business role may call the restore writer")

            # 6. The transition matrix is readable but not writable by business roles.
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT has_table_privilege('v29_runtime', "
                               "'v29_exec.obligation_transitions', 'SELECT'), "
                               "has_table_privilege('v29_runtime', "
                               "'v29_exec.obligation_transitions', 'INSERT')")
                can_read, can_write = cursor.fetchone()
            check(can_read is True, "business roles may read the transition matrix")
            check(can_write is False, "business roles may not write the transition matrix")
        finally:
            for handle in handles.values():
                handle.close()
            bootstrap.close()

    print(f"[passed] v29 g3 sql role audit; cases={CASES}; stage=G3-S5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
