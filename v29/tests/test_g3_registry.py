#!/usr/bin/env python3
"""V29 G3-S5/GC-05 registry gate: legacy g3 plus additive version-10 g3v2 inventory and ACL surface."""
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
    check(manifest["step"] == "0010_exec_obligation_contract_v2", "manifest names step 0010")
    check(manifest["function_count"] == 26, f"manifest declares 26 functions, saw {manifest['function_count']}")
    check(manifest["service_methods"] == 16, "manifest declares 16 service methods")
    check(len(manifest["replaces"]) == 16, "16 entrypoints replace baseline stubs")
    check(len(manifest["replaces_all"]) == 18, "18 baseline names are replaced in total")

    result = __import__("subprocess").run(
        [str(ROOT / ".venv/bin/python"), "tools/compose_exec_schema.py", "--check"],
        cwd=ROOT, capture_output=True, text=True, timeout=300)
    check(result.returncode == 0, f"the generated step matches its sources: {result.stderr.strip()[:200]}")

    legacy_chain = migrations._load_step_registry(profile="g3")
    check(sorted(legacy_chain.steps) == [1, 2, 3, 4, 5, 7, 8], f"legacy g3 chain is unchanged, saw {sorted(legacy_chain.steps)}")
    chain = migrations._load_step_registry(profile="g3v2")
    check(sorted(chain.steps) == [1, 2, 3, 4, 5, 7, 8, 10, 11], f"g3v2 chain is 1,2,3,4,5,7,8,10,11, saw {sorted(chain.steps)}")
    check(migrations.G3_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8), "G3 required versions remain frozen")
    check(migrations.G3V2_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8, 10, 11), "G3V2 required versions")
    check(migrations.MIGRATION_CATALOG[10].step_name == "0010_exec_obligation_contract_v2", "version 10 catalog step name")
    check(migrations.MIGRATION_CATALOG[10].schema_filenames == ("schema_v3.sql",), "version 10 catalog schema file")
    check(migrations.MIGRATION_CATALOG[10].depends_on == (8,), "version 10 catalog dependency")
    check(6 not in chain.steps, "the reserved wasm hole stays unmarked")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-registry") as cluster:
        connection = cluster.connect()
        try:
            applied = migrations._apply_registered_steps(connection, chain)
            check(applied == [1, 2, 3, 4, 5, 7, 8, 10, 11], f"the g3v2 chain applies, saw {applied}")
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT p.proname, pg_get_function_identity_arguments(p.oid), "
                    "       pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig "
                    "  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    " WHERE n.nspname = 'v29_exec'")
                rows = {row[0]: row for row in cursor.fetchall()}
            check(len(rows) == 48, f"48 functions in v29_exec after additive retry migration and op33 checkpoint, saw {len(rows)}")

            for method in SERVICE:
                name = "obligation_" + method
                check(name in rows, f"{name} exists")
                _, arguments, owner, definer, config = rows[name]
                check(arguments == "request_canonical bytea", f"{name} keeps the frozen signature")
                check(owner == "v29_exec_owner", f"{name} is owned by the exec owner")
                check(definer is True, f"{name} is SECURITY DEFINER")
                check("search_path=v29_exec, v29_cordis, pg_catalog" in ",".join(config or ()),
                      f"{name} keeps the frozen search_path")

            for name in ("operator_obligation_reconcile", "restore_epoch_record_check"):
                check(name in rows, f"{name} exists")
                _, arguments, owner, definer, config = rows[name]
                check(arguments == "request_canonical bytea", f"{name} keeps the frozen signature")
                check(owner == "v29_exec_owner", f"{name} is owned by the exec owner")
                check(definer is True, f"{name} is SECURITY DEFINER")
                check("search_path=v29_exec, v29_cordis, pg_catalog" in ",".join(config or ()),
                      f"{name} keeps the frozen search_path")

            check("new_attempt_policy_apply" in rows and "new_attempt_authorization_redeem" in rows,
                  "migration 11 installs the closed policy entrypoint and atomic redeemer")
            check(rows["new_attempt_policy_apply"][2] == "v29_exec_owner" and rows["new_attempt_policy_apply"][3] is True,
                  "new-attempt policy apply is owner-owned security definer")
            check(rows["new_attempt_authorization_redeem"][2] == "v29_exec_owner" and rows["new_attempt_authorization_redeem"][3] is True,
                  "new-attempt redeemer is owner-owned security definer")

            check("compensation_approval_checkpoint" in rows, "op33 approval checkpoint exists")
            _, arguments, owner, definer, config = rows["compensation_approval_checkpoint"]
            check(arguments == "p_request bytea", "op33 approval checkpoint keeps the closed bytea signature")
            check(owner == "v29_exec_owner", "op33 approval checkpoint is owned by the exec owner")
            check(definer is True, "op33 approval checkpoint is SECURITY DEFINER")
            check("search_path=v29_exec, v29_cordis, pg_catalog" in ",".join(config or ()),
                  "op33 approval checkpoint keeps the frozen search_path")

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
                cursor.execute(
                    "SELECT p.proname, string_agg(r.rolname, ',' ORDER BY r.rolname) "
                    "  FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "  CROSS JOIN LATERAL aclexplode(p.proacl) a JOIN pg_roles r ON r.oid = a.grantee "
                    " WHERE n.nspname = 'v29_exec' AND a.privilege_type = 'EXECUTE' "
                    "   AND p.proname LIKE 'obligation!_%' ESCAPE '!' "
                    " GROUP BY p.proname")
                service_grants = dict(cursor.fetchall())
            runtime_grants = {"mark_visibility_unknown", "mark_unknown", "classify_visibility",
                              "reconcile_orphan", "get"}
            for method in SERVICE:
                name = "obligation_" + method
                granted = set((service_grants.get(name) or "").split(",")) - {"v29_exec_owner", ""}
                expected = {"v29_obligation_service"}
                if method in runtime_grants:
                    expected.add("v29_runtime")
                if method == "get":
                    expected.add("v29_operator")
                check(granted == expected,
                      f"{name} preserves the additive EXECUTE grants, saw {sorted(granted)}")

            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.obligation_transitions")
                transitions = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.obligation_receipts")
                receipts = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_exec.obligation_receipts_v2")
                receipts_v2 = cursor.fetchone()[0]
                cursor.execute("SELECT has_table_privilege('v29_readonly', "
                               "'v29_exec.obligation_receipts', 'SELECT')")
                readonly_receipts = cursor.fetchone()[0]
                cursor.execute("SELECT has_table_privilege('v29_readonly', "
                               "'v29_exec.obligation_receipts_v2', 'SELECT')")
                readonly_receipts_v2 = cursor.fetchone()[0]
            check(transitions == 36, f"the transition matrix carries 36 edges, saw {transitions}")
            check(receipts == 0, "the legacy receipt table starts empty")
            check(receipts_v2 == 0, "the v2 receipt table starts empty")
            check(readonly_receipts is False, "no business role may read legacy internal receipts")
            check(readonly_receipts_v2 is False, "no business role may read v2 internal receipts")
        finally:
            connection.close()

    print(f"[passed] v29 g3 registry; cases={CASES}; stage=G3-S5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
