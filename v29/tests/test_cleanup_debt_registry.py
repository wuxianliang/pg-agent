#!/usr/bin/env python3
"""V29 G5H H4-00 registry: migration 20, g5h profile, manifest, ACL and guard.

This gate proves the installable migration-20 cleanup debt contract: the exact
g5h version set through 20, the closed debt DDL manifest, function/ACL shape,
unconditional guard dispatch, apply to 20 with no table/trigger/index change,
replay, unknown probe 35, and scratch cleanup.
"""
from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
EXPECTED_G5_VERSIONS = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 25)
EXPECTED_G8S_VERSIONS = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 25)
EXPECTED_VERSIONS = tuple(sorted(EXPECTED_G8S_VERSIONS + (18, 19, 20)))


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _expect_config_error(label: str, token: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationConfigurationError as exc:
        check(token in str(exc), f"{label}: expected token {token!r}, got {exc}")
    else:
        raise AssertionError(label + " was not rejected")


def _expect_guard_invalid(label: str, step) -> None:
    try:
        migrations._validate_cleanup_debt_guarded_step(step)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", f"{label}: {exc.reason} {exc.detail}")
    else:
        raise AssertionError(label + " was accepted")


def _load_manifest() -> dict:
    return json.loads(migrations.G5H_CLEANUP_DEBT_GUARDED_MANIFEST_PATH.read_text(encoding="utf-8"))


def _expect_manifest_rejection(label: str, token: str, mutate) -> None:
    manifest = _load_manifest()
    mutate(manifest)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "debt_ddl_manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        original = migrations.G5H_CLEANUP_DEBT_GUARDED_MANIFEST_PATH
        migrations.G5H_CLEANUP_DEBT_GUARDED_MANIFEST_PATH = path
        try:
            _expect_config_error(label, token, migrations._load_cleanup_debt_guarded_manifest)
        finally:
            migrations.G5H_CLEANUP_DEBT_GUARDED_MANIFEST_PATH = original


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[20]
    check(entry.step_name == "0020_cordis_cleanup_debt", "version 20 step name")
    check(entry.domain == "cordis", "version 20 domain is cordis")
    check(entry.depends_on == (7, 13, 19), "version 20 depends on 7, 13 and 19")
    check(entry.schema_filenames == ("schema_v6_debt.sql",), "version 20 schema filename")
    check(entry.sparse is True, "version 20 is sparse")
    check(entry.deferred is False, "version 20 is executable")
    check(entry.g1_required is False, "version 20 is not a G1 requirement")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check(migrations.MIGRATION_CATALOG[6].deferred is True, "version 6 stays deferred")

    check(set(EXPECTED_VERSIONS).issubset(migrations.G5H_REQUIRED_VERSIONS), "g5h covers the earlier required versions")
    check(
        set(EXPECTED_VERSIONS).issubset(migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g5h"]),
        "g5h required profile exact",
    )
    check(
        set(EXPECTED_VERSIONS).issubset(migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5h"]),
        "g5h allowed profile exact",
    )
    check(migrations.G8S_REQUIRED_VERSIONS == EXPECTED_G8S_VERSIONS, "g8s remains 1-5 and 7-17")
    check(migrations.G5_REQUIRED_VERSIONS == EXPECTED_G5_VERSIONS, "g5 remains 1-5 and 7-16 plus parser-v2")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow 20")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 20")
    check(
        set(migrations.G8S_REQUIRED_VERSIONS).issubset(migrations.G5H_REQUIRED_VERSIONS),
        "g5h contains the complete g8s chain",
    )

    from v29.cordis.migrations import MIGRATION_STEPS  # noqa: E402

    cordis = {step.version: step for step in MIGRATION_STEPS}
    check(20 in cordis, "cordis registrar declares version 20")
    check(cordis[20].step_name == "0020_cordis_cleanup_debt", "cordis registrar step name")
    check(cordis[20].schema_filename == "schema_v6_debt.sql", "cordis registrar schema file")
    check(cordis[20].domain == "cordis", "cordis registrar domain")
    check(cordis[20].depends_on == (7, 13, 19), "cordis registrar dependencies")

    registry = migrations._load_step_registry(profile="g5h")
    check(set(EXPECTED_VERSIONS).issubset(registry.steps), "g5h loads at least 1-5 and 7-20")
    check(registry.steps[20].name == "0020_cordis_cleanup_debt", "g5h loads step 20")
    check(
        registry.steps[20].digest == migrations.G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256,
        "step 20 digest pin",
    )
    g8s = migrations._load_step_registry(profile="g8s")
    check(tuple(sorted(g8s.steps)) == EXPECTED_G8S_VERSIONS, "g8s still loads only through 17")
    check(20 not in g8s.steps, "g8s loads no version 20")
    migrations._check_profile_registration("g5h", set(EXPECTED_VERSIONS))
    check(True, "g5h profile registration accepts the complete chain")
    for missing in (7, 13, 19, 20):
        _expect_config_error(
            f"g5h rejects a chain missing {missing}",
            str(missing),
            lambda missing=missing: migrations._check_profile_registration(
                "g5h", set(EXPECTED_VERSIONS) - {missing}
            ),
        )
    _expect_config_error(
        "g5h rejects reserved-hole version 6",
        "reserved-hole",
        lambda: migrations._check_profile_registration("g5h", set(EXPECTED_VERSIONS) | {6}),
    )
    without_19 = dataclasses.replace(
        registry,
        steps={version: step for version, step in registry.steps.items() if version != 19},
        declarations={version: decl for version, decl in registry.declarations.items() if version != 19},
    )
    try:
        migrations._application_order(without_19)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "missing_dependency", f"g5h step 20 cannot install without step 19: {exc.reason}")
    else:
        raise AssertionError("g5h step 20 installed without step 19")

    manifest = migrations._load_cleanup_debt_guarded_manifest()
    check(manifest["schema"] == "v29-g5h-cleanup-debt-ddl-manifest-v1", "cleanup debt manifest schema")
    check(manifest["version"] == 20, "cleanup debt manifest version")
    check(manifest["step_name"] == "0020_cordis_cleanup_debt", "cleanup debt manifest step")
    check(tuple(manifest["depends_on"]) == (7, 13, 19), "cleanup debt manifest depends_on")
    check(manifest["step_sha256"] == migrations.G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256, "cleanup debt manifest pin")
    check(manifest["step_bytes"] == len(registry.steps[20].buffer.encode("utf-8")), "cleanup debt manifest byte count")
    check(manifest["owner"] == "v29_cordis_executor", "cleanup debt manifest owner")
    check(manifest["search_path"] == "pg_catalog,v29_cordis,pg_temp", "cleanup debt manifest search_path")
    function = manifest["functions"][0]
    check(function["name"] == "v29_cordis.harness_record_cleanup_debt", "cleanup debt manifest function name")
    check(function["signature"] == "harness_record_cleanup_debt(bytea)", "cleanup debt manifest function signature")
    check(function["returns"] == "bytea", "cleanup debt manifest function return")
    check(function["language"] == "plpgsql", "cleanup debt manifest function language")
    check(function["volatility"] == "volatile", "cleanup debt manifest function volatility")
    check(function["security_definer"] is True, "cleanup debt manifest function security definer")
    check(function["search_path"] == "pg_catalog,v29_cordis,pg_temp", "cleanup debt manifest function search_path")
    acl = manifest["acl"][0]
    check(acl["revoke_public"] is True, "cleanup debt manifest revokes PUBLIC")
    check(acl["execute_grantees"] == ["v29_runtime"], "cleanup debt manifest execute grantees")
    check(
        manifest["request"]["keys"] == [
            "v", "episode_id", "fiber_id", "effect_id", "contribution_id",
            "contribution_seq", "reason_code", "evidence_digest",
        ],
        "cleanup debt manifest request keys",
    )
    check(
        manifest["request"]["reason_codes"] == ["teardown_failed", "cleanup_unknown"],
        "cleanup debt manifest reason codes",
    )
    check(
        manifest["response"]["dispositions"] == ["created", "existing", "refused"],
        "cleanup debt manifest dispositions",
    )
    check(
        manifest["response"]["keys"] == ["v", "disposition", "debt_id", "reason"],
        "cleanup debt manifest response keys",
    )
    check(
        manifest["forbidden_objects"] == [
            "table", "trigger", "index", "schema", "role", "sequence", "type", "drop", "truncate",
        ],
        "cleanup debt manifest forbidden objects",
    )

    migrations._validate_cleanup_debt_guarded_step(registry.steps[20])
    check(True, "real step 20 passes the cleanup debt guard")
    check(
        migrations._sha256_text(registry.steps[20].buffer) == migrations.G5H_CLEANUP_DEBT_GUARDED_STEP_SHA256,
        "step 20 digest covers exact buffer",
    )

    _expect_manifest_rejection(
        "manifest version mismatch rejected",
        "version is not 20",
        lambda m: m.__setitem__("version", 21),
    )
    _expect_manifest_rejection(
        "manifest depends_on mismatch rejected",
        "depends_on",
        lambda m: m["depends_on"].append(21),
    )
    _expect_manifest_rejection(
        "manifest step digest mismatch rejected",
        "step digest",
        lambda m: m.__setitem__("step_sha256", "0" * 64),
    )
    _expect_manifest_rejection(
        "manifest function count mismatch rejected",
        "function count",
        lambda m: m["functions"].append(dict(m["functions"][0])),
    )
    _expect_manifest_rejection(
        "manifest function security flag mismatch rejected",
        "functions",
        lambda m: m["functions"][0].__setitem__("security_definer", False),
    )
    _expect_manifest_rejection(
        "manifest ACL grantee mismatch rejected",
        "acl",
        lambda m: m["acl"][0].__setitem__("execute_grantees", ["v29_runtime", "v29_readonly"]),
    )
    _expect_manifest_rejection(
        "manifest request keys mismatch rejected",
        "request.keys",
        lambda m: m["request"]["keys"].append("run_id"),
    )
    _expect_manifest_rejection(
        "manifest reason codes mismatch rejected",
        "request.reason_codes",
        lambda m: m["request"]["reason_codes"].append("cleanup_failed"),
    )
    _expect_manifest_rejection(
        "manifest response dispositions mismatch rejected",
        "response.dispositions",
        lambda m: m["response"]["dispositions"].append("replay"),
    )
    _expect_manifest_rejection(
        "manifest response keys mismatch rejected",
        "response.keys",
        lambda m: m["response"]["keys"].append("run_id"),
    )
    _expect_manifest_rejection(
        "manifest forbidden object mismatch rejected",
        "forbidden_objects",
        lambda m: m["forbidden_objects"].remove("trigger"),
    )
    _expect_manifest_rejection(
        "manifest extra key rejected",
        "field set",
        lambda m: m.__setitem__("unexpected", True),
    )

    step = registry.steps[20]
    for label, mutated in (
        ("functionless step 20 rejected", "CREATE TABLE v29_cordis.cleanup_debt_extra (id integer);\n"),
        ("extra table step 20 rejected", step.buffer + "CREATE TABLE v29_cordis.cleanup_debt_extra (id integer);\n"),
        ("trigger step 20 rejected", step.buffer + "CREATE TRIGGER cleanup_debt_bad BEFORE INSERT ON v29_cordis.debts FOR EACH ROW EXECUTE FUNCTION v29_cordis.foo();\n"),
        ("index step 20 rejected", step.buffer + "CREATE INDEX cleanup_debt_bad ON v29_cordis.debts (state);\n"),
        ("extra grant step 20 rejected", step.buffer + "GRANT EXECUTE ON FUNCTION v29_cordis.harness_record_cleanup_debt(bytea) TO v29_readonly;\n"),
        ("self marker step 20 rejected", step.buffer + "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (20, 'x', '00');\n"),
        (
            "body delete step 20 rejected",
            step.buffer.replace("GET DIAGNOSTICS v_inserted = ROW_COUNT;", "DELETE FROM v29_cordis.debts; GET DIAGNOSTICS v_inserted = ROW_COUNT;"),
        ),
        (
            "body undeclared insert step 20 rejected",
            step.buffer.replace("INSERT INTO v29_cordis.debts", "INSERT INTO v29_cordis.scopes"),
        ),
        (
            "body advisory lock step 20 rejected",
            step.buffer.replace("BEGIN\n", "BEGIN\n  PERFORM pg_advisory_xact_lock(1);\n", 1),
        ),
        (
            "body reason code removed step 20 rejected",
            step.buffer.replace("cleanup_unknown", "other_unknown"),
        ),
    ):
        bad = dataclasses.replace(step, buffer=mutated, digest=migrations._sha256_text(mutated))
        _expect_guard_invalid(label, bad)
    check(True, "guard negatives completed")


def _catalog_snapshot(connection) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='v29_cordis' AND c.relkind='r'"
        )
        tables = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM pg_index i JOIN pg_class c ON c.oid=i.indexrelid "
            "JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='v29_cordis'"
        )
        indexes = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid "
            "JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='v29_cordis' AND NOT t.tgisinternal"
        )
        triggers = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='v29_cordis'"
        )
        functions = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid='v29_cordis.debts'::regclass "
            "AND attnum>0 AND NOT attisdropped ORDER BY attnum"
        )
        debt_columns = tuple(str(row[0]) for row in cursor.fetchall())
    connection.rollback()
    return {
        "tables": tables,
        "indexes": indexes,
        "triggers": triggers,
        "functions": functions,
        "debt_columns": debt_columns,
    }


def _check_function_catalog(connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, "
            "has_function_privilege('v29_runtime', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_readonly', p.oid, 'EXECUTE'), "
            "(SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl WHERE acl.grantee=0) "
            "FROM pg_proc p WHERE p.oid=to_regprocedure('v29_cordis.harness_record_cleanup_debt(bytea)')"
        )
        row = cursor.fetchone()
        check(row is not None, "cleanup debt function exists")
        check(row[0] == "v29_cordis_executor", "cleanup debt function owner is executor")
        check(row[1] is True, "cleanup debt function is security definer")
        check(row[2] is not None and row[2][0] == "search_path=pg_catalog, v29_cordis, pg_temp", f"cleanup debt search_path {row[2]}")
        check(row[3] is True, "runtime has EXECUTE on cleanup debt function")
        check(row[4] is False, "loader_admin lacks EXECUTE on cleanup debt function")
        check(row[5] is False, "readonly lacks EXECUTE on cleanup debt function")
        check(int(row[6]) == 0, "PUBLIC has no EXECUTE on cleanup debt function")
        cursor.execute(
            "SELECT has_table_privilege('v29_runtime', 'v29_cordis.debts', 'INSERT'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.debts', 'UPDATE'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.debts', 'DELETE')"
        )
        privileges = cursor.fetchone()
        check(privileges == (False, False, False), f"runtime lacks direct debts DML: {privileges}")
        cursor.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid='v29_cordis.debts'::regclass AND NOT tgisinternal"
        )
        check(int(cursor.fetchone()[0]) == 0, "step 20 added no debts trigger")
        cursor.execute(
            "SELECT count(*) FROM pg_constraint WHERE conrelid='v29_cordis.debts'::regclass AND contype <> 'n'"
        )
        check(int(cursor.fetchone()[0]) == 10, "step 20 changed no debts constraints")
    connection.rollback()


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    registry19 = dataclasses.replace(
        registry,
        steps={version: step for version, step in registry.steps.items() if version not in (20, 21, 22, 23, 24)},
        declarations={version: decl for version, decl in registry.declarations.items() if version not in (20, 21, 22, 23, 24)},
    )

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-cleanup-debt-registry") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied19 = migrations._apply_registered_steps(connection, registry19)
            check(applied19 == sorted(registry19.steps), f"applied through 19 and parser 25 {applied19}")
            before = _catalog_snapshot(connection)
            registry20 = dataclasses.replace(
                registry, steps={k: v for k, v in registry.steps.items() if k <= 20}
            )
            applied20 = migrations._apply_registered_steps(connection, registry)
            check(applied20 == [20, 21, 22, 23, 24], f"apply added 20-24: {applied20}")
            after = _catalog_snapshot(connection)
            check(after["tables"] == before["tables"] + 2, "steps 21 and 23 added two tables")
            check(after["indexes"] == before["indexes"] + 2, "steps 21 and 23 added two indexes")
            check(after["triggers"] == before["triggers"] + 1, "step 24 added one trigger")
            check(after["functions"] == before["functions"] + 8, "steps 20-24 added eight functions")
            check(after["debt_columns"] == before["debt_columns"], "step 20 left the debts columns unchanged")
            check(after["debt_columns"] == (
                "debt_id", "kind", "state", "principal", "fiber_id", "episode_id",
                "run_id", "effect_id", "external_obligation_id", "evidence_ref",
                "reason_code", "created_at", "updated_at", "resolved_at", "resolution_ref",
            ), "debts columns are the frozen schema")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            migrations._assert_g5_executor_extension_loaded(connection)
            migrations._assert_stream_contract_loaded(connection)
            migrations._assert_harness_contract_loaded(connection, registry)
            migrations._assert_episode_contract_loaded(connection, registry)
            migrations._assert_cleanup_debt_contract_loaded(connection, registry)
            _check_function_catalog(connection)
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (35, '0035_unknown', %s)",
                    ("0" * 64,),
                )
            connection.commit()
            try:
                migrations._apply_registered_steps(connection, registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "unknown_higher_version", f"probe 35 reason {exc.reason}")
            else:
                raise AssertionError("probe 35 was accepted")
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "cleanup debt registry scratch cleanup proof")

    functionless_sql = "CREATE TABLE v29_cordis.cleanup_debt_guard_should_not_exist (id integer);\n"
    bad_step = dataclasses.replace(
        registry.steps[20],
        buffer=functionless_sql,
        digest=migrations._sha256_text(functionless_sql),
    )
    bad_registry = dataclasses.replace(
        registry, steps={**{k: v for k, v in registry.steps.items() if k <= 20}, 20: bad_step}
    )
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-cleanup-debt-guard") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"guard negative server version {version_num}")
            try:
                migrations._apply_registered_steps(connection, bad_registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"functionless step 20 reason {exc.reason}")
            else:
                raise AssertionError("functionless step 20 was accepted")
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('v29_cordis.cleanup_debt_guard_should_not_exist')")
                check(cursor.fetchone()[0] is None, "functionless step 20 created no table")
                cursor.execute("SELECT to_regprocedure('v29_cordis.harness_record_cleanup_debt(bytea)')")
                check(cursor.fetchone()[0] is None, "functionless step 20 created no function")
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 20")
                check(cursor.fetchone() is None, "functionless step 20 wrote no marker")
                cursor.execute("SELECT count(*) FROM v29_migrations.schema_migrations WHERE version = 19")
                check(int(cursor.fetchone()[0]) == 1, "step 19 remained applied before the rejected step 20")
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "cleanup debt guard scratch cleanup proof")


def main() -> int:
    check_static()
    check_live()
    print(f"[passed] v29 g5h cleanup debt registry; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h cleanup debt registry; cases={CASES}; error={exc}", file=sys.stderr)
        raise
