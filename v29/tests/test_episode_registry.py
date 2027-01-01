#!/usr/bin/env python3
"""V29 G5H H3-01 registry: migration 19, g5h profile, manifest, ACL and guard.

This gate proves the installable migration-19 contract: fresh apply to 19,
replay, unknown probe 35, the exact g5h version set, the closed episode DDL
manifest, table/function ACLs, and unconditional guard dispatch for step 19.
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
EXPECTED_VERSIONS = tuple(sorted(EXPECTED_G8S_VERSIONS + (18, 19, 20, 21, 22, 23, 24)))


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
        migrations._validate_episode_guarded_step(step)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", f"{label}: {exc.reason} {exc.detail}")
    else:
        raise AssertionError(label + " was accepted")


def _load_manifest() -> dict:
    return json.loads(migrations.G5H_EPISODE_GUARDED_MANIFEST_PATH.read_text(encoding="utf-8"))


def _expect_manifest_rejection(label: str, token: str, mutate) -> None:
    manifest = _load_manifest()
    mutate(manifest)
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    try:
        json.dump(manifest, handle)
        handle.close()
        path = Path(handle.name)
        original = migrations.G5H_EPISODE_GUARDED_MANIFEST_PATH
        migrations.G5H_EPISODE_GUARDED_MANIFEST_PATH = path
        try:
            try:
                migrations._load_episode_guarded_manifest()
            except migrations.MigrationConfigurationError as exc:
                check(token in str(exc), f"{label}: expected token {token!r}, got {exc}")
            else:
                raise AssertionError(label + " was accepted")
        finally:
            migrations.G5H_EPISODE_GUARDED_MANIFEST_PATH = original
    finally:
        handle.close()
        Path(handle.name).unlink(missing_ok=True)


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[19]
    check(entry.step_name == "0019_cordis_episode_snapshots", "version 19 step name")
    check(entry.domain == "cordis", "version 19 domain is cordis")
    check(entry.depends_on == (7, 13, 18), "version 19 depends on 7, 13 and 18")
    check(entry.schema_filenames == ("schema_v5_episode.sql",), "version 19 schema filename")
    check(entry.sparse is True, "version 19 is sparse")
    check(entry.deferred is False, "version 19 is executable")
    check(entry.g1_required is False, "version 19 is not a G1 requirement")
    check(20 in migrations.MIGRATION_CATALOG, "version 20 is registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check(migrations.MIGRATION_CATALOG[6].deferred is True, "version 6 stays deferred")

    check(migrations.G5H_REQUIRED_VERSIONS == EXPECTED_VERSIONS, "g5h required versions exact")
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g5h"] == EXPECTED_VERSIONS,
        "g5h required profile exact",
    )
    check(
        migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5h"] == frozenset(EXPECTED_VERSIONS),
        "g5h allowed profile exact",
    )
    check(migrations.G8S_REQUIRED_VERSIONS == EXPECTED_G8S_VERSIONS, "g8s remains 1-5 and 7-17")
    check(migrations.G5_REQUIRED_VERSIONS == EXPECTED_G5_VERSIONS, "g5 remains 1-5 and 7-16 plus parser-v2")
    check(19 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow 19")
    check(19 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 19")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow 20")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 20")
    check(18 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 18")
    check(
        set(migrations.G8S_REQUIRED_VERSIONS).issubset(migrations.G5H_REQUIRED_VERSIONS),
        "g5h contains the complete g8s chain",
    )

    from v29.cordis.migrations import MIGRATION_STEPS  # noqa: E402

    cordis = {step.version: step for step in MIGRATION_STEPS}
    check(19 in cordis, "cordis registrar declares version 19")
    check(cordis[19].step_name == "0019_cordis_episode_snapshots", "cordis registrar step name")
    check(cordis[19].schema_filename == "schema_v5_episode.sql", "cordis registrar schema file")
    check(cordis[19].domain == "cordis", "cordis registrar domain")
    check(cordis[19].depends_on == (7, 13, 18), "cordis registrar dependencies")

    registry = migrations._load_step_registry(profile="g5h")
    check(tuple(sorted(registry.steps)) == EXPECTED_VERSIONS, "g5h loads exactly 1-5 and 7-20")
    check(registry.steps[19].name == "0019_cordis_episode_snapshots", "g5h loads step 19")
    check(
        registry.steps[19].digest == migrations.G5H_EPISODE_GUARDED_STEP_SHA256,
        "step 19 digest pin",
    )
    g8s = migrations._load_step_registry(profile="g8s")
    check(tuple(sorted(g8s.steps)) == EXPECTED_G8S_VERSIONS, "g8s still loads only through 17")
    check(18 not in g8s.steps and 19 not in g8s.steps, "g8s loads neither 18 nor 19")
    migrations._check_profile_registration("g5h", set(EXPECTED_VERSIONS))
    check(True, "g5h profile registration accepts the complete chain")
    for missing in (7, 13, 18, 19, 20):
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
    without_18 = dataclasses.replace(
        registry,
        steps={version: step for version, step in registry.steps.items() if version != 18},
        declarations={version: decl for version, decl in registry.declarations.items() if version != 18},
    )
    try:
        migrations._application_order(without_18)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "missing_dependency", f"g5h step 19 cannot install without step 18: {exc.reason}")
    else:
        raise AssertionError("g5h step 19 installed without step 18")

    manifest = migrations._load_episode_guarded_manifest()
    check(manifest["schema"] == "v29-g5h-episode-ddl-manifest-v1", "episode manifest schema")
    check(manifest["version"] == 19, "episode manifest version")
    check(manifest["step_name"] == "0019_cordis_episode_snapshots", "episode manifest step")
    check(tuple(manifest["depends_on"]) == (7, 13, 18), "episode manifest depends_on")
    check(manifest["step_sha256"] == migrations.G5H_EPISODE_GUARDED_STEP_SHA256, "episode manifest pin")
    check(manifest["step_bytes"] == len(registry.steps[19].buffer.encode("utf-8")), "episode manifest byte count")
    check(manifest["owner"] == "v29_cordis_executor", "episode manifest owner")
    check(manifest["search_path"] == "pg_catalog,v29_cordis,pg_temp", "episode manifest search_path")
    table = manifest["tables"][0]
    check(table["name"] == "v29_cordis.episode_snapshots", "episode manifest table name")
    check(table["columns"] == [
        "episode_id", "fiber_id", "episode_epoch", "snapshot_binding_digest",
        "revision", "state_bytes", "state_digest", "updated_at",
    ], "episode manifest columns exact")
    check("episode_snapshots_state_digest_matches_bytes" in table["constraints"], "episode manifest digest constraint")
    check("episode_snapshots_state_bytes_limit" in table["constraints"], "episode manifest byte limit constraint")
    check("episode_snapshots_episode_epoch_fk" in table["constraints"], "episode manifest epoch FK constraint")
    check(len(table["constraints"]) == 10, "episode manifest constraint count")
    function = manifest["functions"][0]
    check(function["name"] == "v29_cordis.harness_episode_snapshot_cas", "episode manifest function name")
    check(function["signature"] == "harness_episode_snapshot_cas(bytea)", "episode manifest function signature")
    check(function["returns"] == "bytea", "episode manifest function return")
    check(function["language"] == "plpgsql", "episode manifest function language")
    check(function["volatility"] == "volatile", "episode manifest function volatility")
    check(function["security_definer"] is True, "episode manifest function security definer")
    acl = manifest["acl"][0]
    check(acl["revoke_public"] is True, "episode manifest revokes PUBLIC")
    check(acl["execute_grantees"] == ["v29_runtime"], "episode manifest execute grantees")
    check(manifest["request"]["operations"] == ["compare_and_set", "read"], "episode manifest operations")
    check(manifest["request"]["read_keys"] == ["v", "operation", "episode_id"], "episode manifest read keys")
    check(
        manifest["response"]["keys"] == ["v", "disposition", "revision", "state_digest", "reason"],
        "episode manifest response keys",
    )
    check(
        manifest["response"]["dispositions"] == ["ok", "conflict", "refused", "not_found"],
        "episode manifest dispositions",
    )

    migrations._validate_episode_guarded_step(registry.steps[19])
    check(True, "real step 19 passes the episode guard")
    check(
        migrations._sha256_text(registry.steps[19].buffer) == migrations.G5H_EPISODE_GUARDED_STEP_SHA256,
        "step 19 digest covers exact buffer",
    )

    # Manifest negatives.
    _expect_manifest_rejection(
        "manifest version mismatch rejected",
        "version is not 19",
        lambda m: m.__setitem__("version", 20),
    )
    _expect_manifest_rejection(
        "manifest depends_on mismatch rejected",
        "depends_on",
        lambda m: m["depends_on"].append(20),
    )
    _expect_manifest_rejection(
        "manifest step digest mismatch rejected",
        "step digest",
        lambda m: m.__setitem__("step_sha256", "0" * 64),
    )
    _expect_manifest_rejection(
        "manifest table columns mismatch rejected",
        "table columns",
        lambda m: m["tables"][0]["columns"].append("committed_view"),
    )
    _expect_manifest_rejection(
        "manifest table constraints mismatch rejected",
        "table constraints",
        lambda m: m["tables"][0]["constraints"].pop(),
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
        "request",
        lambda m: m["request"]["read_keys"].append("fiber_id"),
    )
    _expect_manifest_rejection(
        "manifest response keys mismatch rejected",
        "response",
        lambda m: m["response"]["keys"].append("state_bytes"),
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

    # Guard negatives on the executable step.
    step = registry.steps[19]
    for label, mutated in (
        ("functionless step 19 rejected", "CREATE TABLE v29_cordis.episode_snapshots (id integer);\n"),
        ("trigger step 19 rejected", step.buffer + "CREATE TRIGGER episode_snapshots_bad BEFORE INSERT ON v29_cordis.episode_snapshots FOR EACH ROW EXECUTE FUNCTION v29_cordis.foo();\n"),
        ("extra table step 19 rejected", step.buffer + "CREATE TABLE v29_cordis.episode_extra (id integer);\n"),
        ("extra grant step 19 rejected", step.buffer + "GRANT EXECUTE ON FUNCTION v29_cordis.harness_episode_snapshot_cas(bytea) TO v29_readonly;\n"),
        ("self marker step 19 rejected", step.buffer + "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (19, 'x', '00');\n"),
    ):
        bad = dataclasses.replace(step, buffer=mutated, digest=migrations._sha256_text(mutated))
        _expect_guard_invalid(label, bad)
    check(True, "guard negatives completed")


def _check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-episode-registry") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(EXPECTED_VERSIONS), f"fresh applied {applied}")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            migrations._assert_g5_executor_extension_loaded(connection)
            migrations._assert_stream_contract_loaded(connection)
            migrations._assert_harness_contract_loaded(connection, registry)
            migrations._assert_episode_contract_loaded(connection, registry)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_get_userbyid(relowner) FROM pg_class WHERE oid='v29_cordis.episode_snapshots'::regclass"
                )
                check(cursor.fetchone()[0] == "v29_cordis_executor", "episode_snapshots owner is executor")
                cursor.execute(
                    "SELECT count(*) FROM pg_constraint WHERE conrelid='v29_cordis.episode_snapshots'::regclass"
                )
                check(int(cursor.fetchone()[0]) >= 10, "episode_snapshots carries all constraints")
                cursor.execute(
                    "SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'), "
                    "has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'), "
                    "has_function_privilege('v29_readonly', p.oid, 'EXECUTE'), "
                    "(SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl WHERE acl.grantee=0) "
                    "FROM pg_proc p WHERE p.oid=to_regprocedure('v29_cordis.harness_episode_snapshot_cas(bytea)')"
                )
                runtime_execute, loader_execute, readonly_execute, public_rows = cursor.fetchone()
                check(runtime_execute is True, "runtime EXECUTE is granted")
                check(loader_execute is False, "loader_admin EXECUTE is denied")
                check(readonly_execute is False, "readonly EXECUTE is denied")
                check(int(public_rows) == 0, "PUBLIC EXECUTE is absent")
                cursor.execute(
                    "SELECT count(*) FROM pg_trigger WHERE tgrelid='v29_cordis.episode_snapshots'::regclass AND NOT tgisinternal"
                )
                check(int(cursor.fetchone()[0]) == 0, "no trigger was created")
                cursor.execute(
                    "SELECT has_table_privilege('v29_runtime', 'v29_cordis.episode_snapshots', 'SELECT'), "
                    "has_table_privilege('v29_readonly', 'v29_cordis.episode_snapshots', 'SELECT')"
                )
                privileges = cursor.fetchone()
                check(privileges == (False, False), f"direct table access is denied: {privileges}")
            connection.rollback()
            # The read path is callable as runtime and returns not_found for an unknown episode.
            cursor = connection.cursor()
            try:
                cursor.execute("SET LOCAL ROLE v29_runtime")
                request = json.dumps(
                    {"v": 1, "operation": "read", "episode_id": str(uuid.uuid4())},
                    sort_keys=True, separators=(",", ":"),
                ).encode("utf-8")
                cursor.execute("SELECT v29_cordis.harness_episode_snapshot_cas(%s::bytea)", (request,))
                raw = cursor.fetchone()[0]
                if isinstance(raw, memoryview):
                    raw = raw.tobytes()
                response = json.loads(raw.decode("utf-8"))
                check(response["disposition"] == "not_found", f"runtime read returns not_found: {response}")
                check(response["reason"] == "episode_not_found", f"runtime read reason: {response}")
                check(set(response) == {"v", "disposition", "revision", "state_digest", "reason"}, "runtime response keys")
            finally:
                connection.rollback()
                cursor.close()
            connection.commit()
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
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "episode registry scratch cleanup proof")

    # Unconditional guard dispatch: a functionless step 19 must be rejected
    # before any marker or table appears, even though it has no functions.
    functionless_sql = "CREATE TABLE v29_cordis.episode_guard_should_not_exist (id integer);\n"
    bad_step = dataclasses.replace(
        registry.steps[19],
        buffer=functionless_sql,
        digest=migrations._sha256_text(functionless_sql),
    )
    bad_registry = dataclasses.replace(registry, steps={**registry.steps, 19: bad_step})
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-episode-guard") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"guard negative server version {version_num}")
            try:
                migrations._apply_registered_steps(connection, bad_registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"functionless step 19 reason {exc.reason}")
            else:
                raise AssertionError("functionless step 19 was accepted")
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('v29_cordis.episode_guard_should_not_exist')")
                check(cursor.fetchone()[0] is None, "functionless step 19 created no table")
                cursor.execute("SELECT to_regclass('v29_cordis.episode_snapshots')")
                check(cursor.fetchone()[0] is None, "functionless step 19 created no snapshot table")
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 19")
                check(cursor.fetchone() is None, "functionless step 19 wrote no marker")
                cursor.execute("SELECT count(*) FROM v29_migrations.schema_migrations WHERE version = 18")
                check(int(cursor.fetchone()[0]) == 1, "step 18 remained applied before the rejected step 19")
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "episode guard scratch cleanup proof")


def main() -> int:
    check_static()
    _check_live()
    print(f"[passed] v29 g5h episode registry; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h episode registry; cases={CASES}; error={exc}", file=sys.stderr)
        raise
