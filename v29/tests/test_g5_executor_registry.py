#!/usr/bin/env python3
"""V29 G5 executor registry: version 15 installs pgagent_wasm and fails closed.

WP1 does not claim parser, budget, firewall, or revoke coverage. A one-byte
probe is not an envelope. The native binding returns malformed_envelope with
entered 0 and does not instantiate a guest. execute_step still masks that
denial as executor_unwired. Historical admission closeout evidence that
stopped at version 14 stays where it is.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
STEP14_DIGEST = "57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d"
DENIAL = b'{"disposition":"refused","entered":0,"reason_code":"malformed_envelope"}'
CRATE = ROOT / "v29" / "wasm" / "pgagent_wasm"
SCRATCH = ROOT / "v29" / ".scratch" / "g5-executor-wp1"
PACKAGE = SCRATCH / "package"
# Reuse the shared scratch cargo cache so a clean-clone run builds once and the
# gate stays bounded; the package itself remains private to this scratch lane.
TARGET = migrations.G5_EXECUTOR_CARGO_TARGET_DIR
EVIDENCE = SCRATCH / "executor-registry"
FROZEN_PATHS = (
    "v29/wasm/pgagent_wasm/sql/schema.sql",
    "v29/wasm/pgagent_wasm/ddl_manifest.json",
)


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def ensure_g5_executor_package() -> dict[str, object]:
    """Stage the supported canonical package: pinned SQL/control + fresh library.

    Raw `cargo pgrx package` output is deliberately not used as the install
    script: generated SQL differs from the pinned script only by metadata, and
    step 15 pins the canonical bytes. The helper builds a fresh library offline
    and stages it with the pinned SQL/control plus a source-digest marker.
    """
    migrations.assert_g5_shared_prefix_clean()
    evidence = migrations.prepare_g5_executor_package(package_dir=PACKAGE, target_dir=TARGET)
    migrations.assert_g5_shared_prefix_clean()
    return evidence


def check_package() -> None:
    files = migrations.g5_executor_package_files(PACKAGE)
    check(files.root == PACKAGE, "package root is the private scratch package")
    check(files.library.name in migrations.G5_EXECUTOR_LIBRARY_NAMES, f"package library {files.library.name}")
    check(files.script.name == migrations.G5_EXECUTOR_PACKAGE_SCRIPT_NAME, "package install script name")
    check(files.control.name == migrations.G5_EXECUTOR_PACKAGE_CONTROL_NAME, "package control name")
    check(files.marker.is_file(), "package source-digest marker is present")
    check(migrations.g5_executor_package_ready(PACKAGE), "package is complete, pinned, and source-fresh")
    source_digest = migrations.g5_executor_source_digest()
    check(
        json.loads(files.marker.read_text(encoding="utf-8"))["source_digest"] == source_digest,
        "package marker matches the current source digest",
    )
    check(
        migrations._sha256_file(files.script) == migrations.G5_EXECUTOR_INSTALL_SQL_SHA256,
        "package install SQL digest is pinned",
    )
    check(
        migrations._sha256_file(files.control) == migrations.G5_EXECUTOR_CONTROL_SHA256,
        "package control digest is pinned",
    )
    evidence = migrations.prepare_g5_executor_package(package_dir=PACKAGE, target_dir=TARGET)
    check(evidence["reused"] is True and evidence["built"] is False, "a fresh package is reused instead of rebuilt")
    original = files.marker.read_bytes()
    try:
        stale = json.loads(original)
        stale["source_digest"] = "0" * 64
        files.marker.write_text(json.dumps(stale, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.chmod(files.marker, 0o600)
        check(not migrations.g5_executor_package_ready(PACKAGE), "a stale source digest is not treated as ready")
    finally:
        files.marker.write_bytes(original)
        os.chmod(files.marker, 0o600)
    check(migrations.g5_executor_package_ready(PACKAGE), "the restored package is ready again")
    check(migrations.g5_shared_prefix_extensions() == (), "shared pgembed prefix stays free of pgagent_wasm files")


def _registry_without(full: migrations.StepRegistry, version: int, step: migrations.ExecutableStep | None = None) -> migrations.StepRegistry:
    steps = dict(full.steps)
    if step is None:
        steps.pop(version, None)
    else:
        steps[version] = step
    declarations = {key: value for key, value in full.declarations.items() if key in steps}
    return migrations.StepRegistry(
        steps=steps,
        runtime_registrar_present=full.runtime_registrar_present,
        wasm_registrar_present=full.wasm_registrar_present,
        declarations=declarations,
    )


def _expect_invalid(step: migrations.ExecutableStep, detail: str) -> None:
    try:
        migrations._validate_g5_executor_step(step)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", f"{detail}: {exc.reason} {exc.detail}")
    else:
        raise AssertionError(detail)


def check_static() -> None:
    expected = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 25)
    check(15 in migrations.MIGRATION_CATALOG, "version 15 is registered")
    check(migrations.MIGRATION_CATALOG[15].step_name == "0015_wasm_executor", "version 15 step name")
    check(migrations.MIGRATION_CATALOG[15].depends_on == (14,), "version 15 depends on 14")
    check(migrations.MIGRATION_CATALOG[15].deferred is False, "version 15 is executable")
    check(16 in migrations.MIGRATION_CATALOG, "version 16 is registered")
    check(migrations.MIGRATION_CATALOG[16].step_name == "0016_g5_g3_g4_association_reads", "version 16 step name")
    check(migrations.MIGRATION_CATALOG[16].depends_on == (15,), "version 16 depends on 15")
    check(17 in migrations.MIGRATION_CATALOG, "version 17 is registered")
    check(migrations.MIGRATION_CATALOG[17].step_name == "0017_cordis_durable_run_streams", "version 17 step name")
    check(migrations.MIGRATION_CATALOG[17].depends_on == (7, 9, 13), "version 17 depends on 7, 9 and 13")
    check(18 in migrations.MIGRATION_CATALOG, "version 18 is registered")
    check(migrations.MIGRATION_CATALOG[18].step_name == "0018_cordis_harness_attempts", "version 18 step name")
    check(migrations.MIGRATION_CATALOG[18].depends_on == (7, 12, 13, 16, 17), "version 18 depends on 7, 12, 13, 16 and 17")
    check(20 in migrations.MIGRATION_CATALOG, "version 20 is registered")
    check(migrations.MIGRATION_CATALOG[20].step_name == "0020_cordis_cleanup_debt", "version 20 step name")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 37 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 37, "unknown probe is max(catalog)+1 == 35")
    check(migrations.MIGRATION_CATALOG[6].deferred is True, "version 6 stays deferred")
    check(migrations.G5_REQUIRED_VERSIONS == expected, "g5 required versions include 15, 16 and parser-v2 25")
    check(migrations.G5_ADMISSION_REQUIRED_VERSIONS == expected[:13], "admission versions stop at 14")
    for profile, versions in migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS.items():
        check(6 not in versions, f"profile {profile} does not require version 6")
    check(14 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow 14")
    check(15 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow 15")
    check(16 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g1"], "g1 does not allow 16")
    g1 = migrations._load_step_registry(profile="g1")
    check(14 not in g1.steps and 15 not in g1.steps and 16 not in g1.steps, "g1 loads neither 14, 15, nor 16")

    registry = migrations._load_step_registry(profile="g5")
    check(tuple(sorted(registry.steps)) == expected, "g5 loads the executor chain")
    manifest = migrations._load_g5_guarded_manifest()
    check(manifest["step_sha256"] == STEP14_DIGEST, "step 14 manifest digest is unchanged")
    check(migrations._sha256_text(registry.steps[14].buffer) == STEP14_DIGEST, "loaded step 14 digest is unchanged")
    diff = subprocess.run(
        ["git", "diff", "HEAD", "--", *FROZEN_PATHS],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    check(diff.returncode == 0 and diff.stdout == "", "schema.sql or ddl_manifest.json differs from HEAD")
    install_path = migrations.G5_EXECUTOR_INSTALL_SQL_PATH
    check(install_path.is_file() and not install_path.is_symlink(), "install script is a regular file")
    check(
        migrations._sha256_file(install_path) == migrations.G5_EXECUTOR_INSTALL_SQL_SHA256,
        "install script digest matches the pin",
    )
    source = (CRATE / "src" / "lib.rs").read_text(encoding="utf-8")
    check("wasmtime::" not in source and "Instance::" not in source, "native binding does not instantiate a guest")
    migrations._validate_g5_executor_step(registry.steps[15])
    check(True, "real step 15 passes the executor validator")

    step = registry.steps[15]
    replaced = step.buffer.replace("VERSION '1.0.0'", "VERSION '9.9.9'", 1)
    _expect_invalid(
        dataclasses.replace(step, buffer=replaced, digest=migrations._sha256_text(replaced)),
        "version 9.9.9 is rejected",
    )
    for label, extra in (
        ("CREATE TABLE", "CREATE TABLE pgagent_wasm.executor_should_not_exist(id integer);\n"),
        ("CREATE SCHEMA", "CREATE SCHEMA executor_should_not_exist;\n"),
        (
            "self-insert",
            "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (15, 'x', '00');\n",
        ),
    ):
        mutated = step.buffer + extra
        _expect_invalid(
            dataclasses.replace(step, buffer=mutated, digest=migrations._sha256_text(mutated)),
            f"{label} in step 15 is rejected",
        )


def _extension_snapshot(connection) -> dict[str, object]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT extversion FROM pg_extension WHERE extname = 'pgagent_wasm' ORDER BY 1")
        versions = [row[0] for row in cursor.fetchall()]
        cursor.execute("SELECT pgagent_wasm.pgagent_wasm_smoke()")
        smoke = cursor.fetchone()[0]
        cursor.execute("SELECT pgagent_wasm._execute_step_native(%s)", (b"\x00",))
        denial = bytes(cursor.fetchone()[0])
        cursor.execute(
            """
            SELECT p.proname
            FROM pg_depend AS dependency
            JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
            JOIN pg_proc AS p ON p.oid = dependency.objid
            WHERE dependency.refclassid = 'pg_extension'::regclass
              AND dependency.classid = 'pg_proc'::regclass
              AND dependency.deptype = 'e'
              AND extension.extname = 'pgagent_wasm'
            ORDER BY p.proname
            """
        )
        members = [row[0] for row in cursor.fetchall()]
        cursor.execute(
            """
            SELECT p.proname, p.prosrc, r.rolname
            FROM pg_proc AS p
            JOIN pg_namespace AS n ON n.oid = p.pronamespace
            JOIN pg_roles AS r ON r.oid = p.proowner
            WHERE n.nspname = 'pgagent_wasm'
              AND p.proname IN ('_execute_step_native', 'pgagent_wasm_smoke')
            ORDER BY p.proname
            """
        )
        bindings = [list(row) for row in cursor.fetchall()]
        cursor.execute(
            "SELECT has_function_privilege('v29_wasm_executor', 'pgagent_wasm._execute_step_native(bytea)', 'EXECUTE')"
        )
        executor_execute = bool(cursor.fetchone()[0])
        cursor.execute(
            """
            SELECT c.relname
            FROM pg_class AS c
            JOIN pg_namespace AS n ON n.oid = c.relnamespace
            WHERE n.nspname = 'pgagent_wasm' AND c.relkind = 'r'
            ORDER BY 1
            """
        )
        tables = [row[0] for row in cursor.fetchall()]
        cursor.execute(
            "SELECT to_regclass('pgagent_wasm.query_registrations'), to_regclass('pgagent_wasm.step_query_logs')"
        )
        absent = list(cursor.fetchone())
    return {
        "extversion": versions,
        "smoke": smoke,
        "denial": denial.hex(),
        "members": members,
        "bindings": bindings,
        "executor_execute": executor_execute,
        "tables": tables,
        "query_tables": absent,
    }


def _assert_snapshot(snapshot: dict[str, object], label: str) -> None:
    check(snapshot["extversion"] == ["1.0.0"], f"{label} extversion {snapshot['extversion']}")
    check(snapshot["smoke"] == "pgagent_wasm 1.0.0", f"{label} smoke {snapshot['smoke']}")
    check(snapshot["denial"] == DENIAL.hex(), f"{label} denial {snapshot['denial']}")
    check(snapshot["members"] == ["_execute_step_native", "pgagent_wasm_smoke"], f"{label} members {snapshot['members']}")
    check(
        snapshot["bindings"] == [
            ["_execute_step_native", "_execute_step_native_wrapper", "v29_wasm_extension_owner"],
            ["pgagent_wasm_smoke", "pgagent_wasm_smoke_wrapper", "v29_wasm_extension_owner"],
        ],
        f"{label} bindings {snapshot['bindings']}",
    )
    check(snapshot["executor_execute"] is False, f"{label} executor can execute native")
    check(
        snapshot["tables"] == [
            "artifact",
            "artifact_admission_rejections",
            "artifact_admissions",
            "artifact_build",
            "artifact_build_attestation",
            "expected_wit_contracts",
            "step_receipts",
        ],
        f"{label} tables {snapshot['tables']}",
    )
    check(snapshot["query_tables"] == [None, None], f"{label} query tables {snapshot['query_tables']}")


def _restart(cluster: migrations.ScratchCluster) -> None:
    """Stop the postmaster and start it again on the same private socket.

    A bare ``pg_ctl restart`` drops the scratch ``-k`` and ``-p`` options and
    does not come back. Stop plus start is the restart this disposable prefix uses.
    """
    pg_ctl = str(cluster.install_dir / "bin" / "pg_ctl")
    migrations._run_copied_binary([pg_ctl, "-D", str(cluster.data_dir), "-m", "fast", "-w", "stop"], timeout=30)
    migrations._run_copied_binary(
        [
            pg_ctl,
            "-D",
            str(cluster.data_dir),
            "-l",
            str(cluster.root / "postgres.log"),
            "-o",
            f"-k {cluster.socket_dir} -c listen_addresses='' -p {cluster.port}",
            "-w",
            "start",
        ],
        timeout=90,
    )
    check((cluster.data_dir / "postmaster.pid").is_file(), "postmaster.pid is absent after restart")


def _reject_step15(connection, registry: migrations.StepRegistry, reason: str | None) -> str:
    observed = ""
    try:
        migrations._apply_registered_steps(connection, registry)
    except migrations.MigrationApplyError as exc:
        observed = exc.reason
        if reason is not None:
            check(exc.reason == reason, f"expected {reason} but got {exc.reason}: {exc.detail}")
    except Exception as exc:
        observed = f"{type(exc).__name__}:{getattr(exc, 'pgcode', '')}"
        check(reason is None, f"expected {reason} but got {observed}: {exc}")
    else:
        raise AssertionError("step 15 apply succeeded")
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 15")
        check(cursor.fetchone() is None, "version 15 row remains after rejection")
        cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'pgagent_wasm'")
        check(cursor.fetchone() is None, "pg_extension remains after rejection")
        cursor.execute("SELECT 1")
        check(cursor.fetchone() == (1,), "SELECT 1 failed after step 15 rejection")
    return observed


def _round(index: int) -> dict[str, object]:
    print(f"[round {index}] fresh cluster", flush=True)
    full = migrations._load_step_registry(profile="g5")
    facts: dict[str, object] = {}
    with migrations.ScratchCluster.create(str(uuid.uuid4()), f"g5-exec-r{index}") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir, PACKAGE)
        connection = cluster.connect()
        try:
            version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version}")
            applied = migrations._apply_registered_steps(connection, full)
            check(applied == list(migrations.G5_REQUIRED_VERSIONS), f"fresh applied {applied}")
            replay = migrations._apply_registered_steps(connection, full)
            check(replay == [], f"replay applied {replay}")
            snapshot = _extension_snapshot(connection)
            _assert_snapshot(snapshot, "fresh")
            connection.close()
            _restart(cluster)
            connection = cluster.connect()
            restarted = _extension_snapshot(connection)
            _assert_snapshot(restarted, "restart")
            try:
                migrations._apply_registered_steps(connection, full, requested_version=6)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "deferred_unregistered", f"version 6 reason {exc.reason}")
                facts["version6"] = exc.reason
            else:
                raise AssertionError("version 6 was executable")
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 6")
                check(cursor.fetchone() is None, "version 6 row was written")
                cursor.execute(
                    "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (37, '0037_unknown', %s)",
                    ("0" * 64,),
                )
            connection.commit()
            try:
                migrations._apply_registered_steps(connection, full)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "unknown_higher_version", f"probe 37 reason {exc.reason}")
                facts["probe26"] = exc.reason
            else:
                raise AssertionError("version 26 was accepted")
            facts["applied"] = applied
            facts["replay"] = replay
            facts["fresh"] = snapshot
            facts["restart"] = restarted
        finally:
            if connection.closed == 0:
                connection.close()

    print(f"[round {index}] upgrade cluster", flush=True)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), f"g5-exec-up-r{index}") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir, PACKAGE)
        connection = cluster.connect()
        try:
            baseline = _registry_without(full, 16)
            before = migrations._apply_registered_steps(connection, baseline)
            expected_baseline = [version for version in migrations.G5_REQUIRED_VERSIONS if version != 16]
            check(before == expected_baseline, f"upgrade baseline {before}")
            upgraded = migrations._apply_registered_steps(connection, full)
            check(upgraded == [16], f"upgrade applied {upgraded}")
            upgrade_snapshot = _extension_snapshot(connection)
            _assert_snapshot(upgrade_snapshot, "upgrade")
            facts["upgrade_from"] = before
            facts["upgrade_applied"] = upgraded
            facts["upgrade"] = upgrade_snapshot
        finally:
            connection.close()

    bad_buffer = full.steps[15].buffer.replace("VERSION '1.0.0'", "VERSION '9.9.9'", 1)
    bad_step = dataclasses.replace(full.steps[15], buffer=bad_buffer, digest=migrations._sha256_text(bad_buffer))
    bad_registry = _registry_without(full, 15, bad_step)
    print(f"[round {index}] bad-version cluster", flush=True)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), f"g5-exec-ver-r{index}") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir, PACKAGE)
        connection = cluster.connect()
        try:
            facts["bad_version"] = _reject_step15(connection, bad_registry, "guard_artifact_invalid")
        finally:
            connection.close()

    print(f"[round {index}] missing-script cluster", flush=True)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), f"g5-exec-miss-r{index}") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir, PACKAGE)
        staged_sql = cluster.install_dir / "share" / "postgresql" / "extension" / "pgagent_wasm--1.0.0.sql"
        check(staged_sql.is_file(), "staged install script is absent before the negative")
        staged_sql.unlink()
        connection = cluster.connect()
        try:
            facts["missing_script"] = _reject_step15(connection, full, None)
        finally:
            connection.close()

    print(f"[round {index}] digest cluster", flush=True)
    original = migrations.G5_EXECUTOR_INSTALL_SQL_SHA256
    migrations.G5_EXECUTOR_INSTALL_SQL_SHA256 = "0" * 64
    try:
        with migrations.ScratchCluster.create(str(uuid.uuid4()), f"g5-exec-digest-r{index}") as cluster:
            try:
                migrations._stage_g5_executor_extension(cluster.install_dir, PACKAGE)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"staged digest reason {exc.reason}")
                connection = cluster.connect()
                try:
                    facts["digest"] = _reject_step15(connection, full, "guard_artifact_invalid")
                finally:
                    connection.close()
            else:
                raise AssertionError("packaged SQL was accepted under a mismatched pin")
    finally:
        migrations.G5_EXECUTOR_INSTALL_SQL_SHA256 = original
    return facts


def check_two_rounds() -> None:
    first = _round(1)
    second = _round(2)
    check(first == second, f"the two executor rounds disagree: {first} vs {second}")
    EVIDENCE.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(EVIDENCE, 0o700)
    path = EVIDENCE / "rounds.json"
    path.write_text(json.dumps({"round1": first, "round2": second}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def main() -> int:
    ensure_g5_executor_package()
    check_package()
    check_static()
    check_two_rounds()
    print(f"[passed] v29 g5 executor registry; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 executor registry; cases={CASES}; error={exc}", file=sys.stderr)
        raise
