#!/usr/bin/env python3
"""V29 G3-S5 gate (1/4): the version-8 exec registry, inventory and ACL surface."""
from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
SERVICE = [
    "create", "mark_boundary_committed", "mark_executing", "mark_evidence_ready",
    "mark_settled", "mark_visibility_unknown", "mark_unknown", "start_compensation",
    "mark_compensated", "mark_compensation_failed", "mark_compensation_not_sent",
    "mark_not_sent", "resolve", "classify_visibility", "reconcile_orphan", "get",
]


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def main() -> int:
    global CASES
    CASES = 0

    manifest = json.loads((ROOT / "v29/exec/guarded_exec_manifest.json").read_text())
    check(manifest["schema"] == "v29-g3-guarded-exec-manifest-v1", "exec manifest schema id")
    check(manifest["step"] == "0008_exec_obligations", "manifest names step 0008")
    check(manifest["function_count"] == 25, f"manifest declares 25 functions, saw {manifest['function_count']}")
    check(manifest["service_methods"] == 16, "manifest declares 16 service methods")
    check(len(manifest["replaces"]) == 16, "16 entrypoints replace baseline stubs")
    check(len(manifest["replaces_all"]) == 18, "18 baseline names are replaced in total")

    result = __import__("subprocess").run(
        [str(ROOT / ".venv/bin/python"), "tools/compose_exec_schema.py", "--check"],
        cwd=ROOT, capture_output=True, text=True, timeout=300)
    check(result.returncode == 0, f"the generated step matches its sources: {result.stderr.strip()[:200]}")

    chain = migrations._load_step_registry(profile="g3")
    check(sorted(chain.steps) == [1, 2, 3, 4, 5, 7, 8], f"g3 chain is 1,2,3,4,5,7,8, saw {sorted(chain.steps)}")
    check(migrations.G3_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8), "G3 required versions")
    check(6 not in chain.steps, "the reserved wasm hole stays unmarked")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-registry") as cluster:
        connection = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(connection, chain)
            check(applied == [1, 2, 3, 4, 5, 7, 8], f"the chain applies, saw {applied}")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
                    "       pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig "
                    "  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    " WHERE n.nspname = 'v29_exec'")
                rows = {row[0]: row for row in cursor.fetchall()}
            check(len(rows) == 25, f"25 functions in v29_exec, saw {len(rows)}")

            for method in SERVICE:
                name = "obligation_" + method
                check(name in rows, f"{name} exists")
                _, arguments, owner, definer, config = rows[name]
                check(arguments == "request_canonical bytea", f"{name} keeps the frozen signature")
                check(owner == "v29_exec_owner", f"{name} is owned by the exec owner")
                check(definer is True, f"{name} is SECURITY DEFINER")
                check("search_path=v29_exec, v29_cordis, pg_catalog" in ",".join(config or ()),
                      f"{name} keeps the frozen search_path")

            check("operator_obligation_reconcile" in rows, "the operator wrapper exists")
            check("restore_epoch_record_check" in rows, "the restore writer exists")

            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    " CROSS JOIN LATERAL aclexplode(p.proacl) a JOIN pg_roles r ON r.oid = a.grantee "
                    " WHERE n.nspname = 'v29_exec' AND a.privilege_type = 'EXECUTE' "
                    "   AND r.rolname = 'public'")
                check(cursor.fetchone()[0] == 0, "no v29_exec function is executable by PUBLIC")

                cursor.execute(
                    "SELECT p.proname, string_agg(r.rolname, ',' ORDER BY r.rolname) "
                    "  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "  CROSS JOIN LATERAL aclexplode(p.proacl) a JOIN pg_roles r ON r.oid = a.grantee "
                    " WHERE n.nspname = 'v29_exec' AND a.privilege_type = 'EXECUTE' "
                    "   AND p.proname IN ('operator_obligation_reconcile', 'restore_epoch_record_check') "
                    " GROUP BY p.proname")
                grants = dict(cursor.fetchall())
            # The owner always holds EXECUTE on what it owns; the only *granted*
            # business role must be the operator.
            wrapper = set((grants.get("operator_obligation_reconcile") or "").split(",")) - {"v29_exec_owner", ""}
            check(wrapper == {"v29_operator"},
                  f"only operators hold a grant on the wrapper, saw {sorted(wrapper)}")
            restore_grants = set((grants.get("restore_epoch_record_check") or "").split(",")) - {"", }
            check(restore_grants <= {"v29_exec_owner"},
                  f"the restore writer has no business grant, saw {sorted(restore_grants)}")

            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.obligation_transitions")
                transitions = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.obligation_receipts")
                receipts = cursor.fetchone()[0]
                cursor.execute("SELECT has_table_privilege('v29_readonly', "
                               "'v29_exec.obligation_receipts', 'SELECT')")
                readonly_receipts = cursor.fetchone()[0]
            check(transitions == 36, f"the transition matrix carries 36 edges, saw {transitions}")
            check(receipts == 0, "the receipt table starts empty")
            check(readonly_receipts is False, "no business role may read internal receipts")
        finally:
            connection.close()

    print(f"[passed] v29 g3 registry; cases={CASES}; stage=G3-S5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
