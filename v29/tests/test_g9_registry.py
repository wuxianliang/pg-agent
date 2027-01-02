#!/usr/bin/env python3
"""V29 G9-1 async admission registry gate (S/Q/G static + one live scratch).

This gate proves the additive step 34 registry, the g9-only extension upgrade
and the default-closed async admission surface. It does not exercise an
executor (none is installed) and does not count as G9 product PASS.
"""
from __future__ import annotations

import base64
import datetime
import hashlib
import json
import os
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm import async_admission as async_api  # noqa: E402

CASES = 0
PROFILE = "v29-wasm-async-admission-profile-v1"
CONTRACT = "pgagent:fiber-async@1.0.0#fiber"
PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
TARGET = "pg18-aarch64-apple-darwin"
ZERO = "0" * 64


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _leb(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _section(section_id: int, payload: bytes) -> bytes:
    return bytes([section_id]) + _leb(len(payload)) + payload


def _declaration() -> dict:
    return {
        "capabilities": ["invoke", "query"],
        "component": {"package": "pgagent:fiber-async", "version": "1.0.0", "world": "fiber"},
        "exports": ["bounce", "consume-future", "consume-stream", "relay", "step"],
        "imports": ["invoke", "query"],
        "profile": PROFILE,
        "schema": "v29-wasm-admission-declaration-v1",
        "schema_version": 1,
    }


def _component(import_payload: bytes = b"\x00") -> bytes:
    declaration = json.dumps(_declaration(), sort_keys=True, separators=(",", ":")).encode()
    name = b"pgagent:component"
    custom = _leb(len(name)) + name + declaration
    return (
        b"\x00asm\x0d\x00\x01\x00"
        + _section(0, custom)
        + _section(10, import_payload)
        + _section(11, b"\x00")
    )




def _stage_all(cluster, package_dir=None) -> None:
    if package_dir is None:
        migrations._stage_g5_executor_extension(cluster.install_dir)
    else:
        migrations._stage_g5_executor_extension(cluster.install_dir, package_dir=package_dir)
    raw = os.environ.get(migrations.ASYNC_EXECUTOR_LIBRARY_ENV)
    if not raw:
        raise SystemExit(f"{migrations.ASYNC_EXECUTOR_LIBRARY_ENV} is not set")
    migrations._stage_async_executor(
        cluster.install_dir,
        Path(raw),
        migrations.PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql",
    )


def _fresh_dir(label: str) -> Path:
    root = migrations.SCRATCH_ROOT.resolve()
    path = Path(tempfile.mkdtemp(prefix=f"g9-{label}-", dir=root))
    resolved = path.resolve()
    if resolved.parent != root:
        raise SystemExit("scratch directory escaped its private root")
    path.chmod(0o700)
    return path


def _registration_document_from_manifest() -> dict:
    manifest = json.loads(
        (ROOT / "v29/wasm/pgagent_wasm/async_expected_contract_manifest.json").read_text(encoding="utf-8")
    )
    contract = manifest["contracts"][0]
    return {
        "contract_document_digest": contract["contract_document_digest"],
        "contract_id": contract["contract_id"],
        "expected_surface_digest": contract["expected_surface_digest"],
        "expected_wit_source_digest": contract["expected_wit_source_digest"],
        "package": contract["package"],
        "parser_coordinate": contract["parser_coordinate"],
        "profile_id": contract["profile_id"],
        "resolver_coordinate": manifest["resolver"]["admission_envelope"]["required_resolver_coordinate"],
        "resolver_digest": manifest["resolver"]["admission_envelope"]["required_resolver_digest"],
        "schema_id": manifest["registration"]["schema_id"],
        "surface_model_version": 1,
        "v": 1,
        "version": contract["version"],
        "world": contract["world"],
    }


def _registration_bytes_from_manifest() -> bytes:
    return json.dumps(_registration_document_from_manifest(), sort_keys=True, separators=(",", ":")).encode()


def _registration_document() -> dict:
    return _registration_document_from_manifest()


def _envelope(component: bytes, registration: dict, **overrides: object) -> bytes:
    document = {
        "artifact_b64": base64.b64encode(component).decode("ascii"),
        "artifact_digest": hashlib.sha256(component).hexdigest(),
        "expected_contract_id": registration["contract_id"],
        "parser_coordinate": registration["parser_coordinate"],
        "profile_id": registration["profile_id"],
        "resolver_coordinate": registration["resolver_coordinate"],
        "resolver_digest": registration["resolver_digest"],
        "schema_id": "v29-wasm-admission-declaration-v1",
        "schema_version": 1,
        "surface_digest": registration["expected_surface_digest"],
        "surface_model_version": 1,
        "v": 1,
    }
    document.update(overrides)
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


def _policy_envelope(artifact_digest: str, **overrides: object) -> bytes:
    now = datetime.datetime.now(datetime.timezone.utc)
    document = {
        "artifact_digest": artifact_digest,
        "build_id": str(uuid.uuid4()),
        "environment": "qualification",
        "not_after": (now + datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "not_before": (now - datetime.timedelta(seconds=30)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        "profile_id": PROFILE,
        "target": TARGET,
        "v": 1,
        "work_order_id": str(uuid.uuid4()),
    }
    document.update(overrides)
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


def _response(cursor, statement: str, payload: bytes) -> dict:
    cursor.execute(statement, (payload,))
    raw = cursor.fetchone()[0]
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    return json.loads(raw)


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[34]
    check(entry.step_name == "0034_wasm_async_admission", "step 34 name")
    check(entry.domain == "wasm" and entry.artifact_kind == "registrar_file", "step 34 domain/kind")
    check(entry.schema_filenames == ("sql/schema_v8_async.sql",), "step 34 schema file")
    check(entry.depends_on == (28,), "step 34 explicit dependency on 28")
    check(max(migrations.MIGRATION_CATALOG) == 36, "catalog max is 36")
    check(37 not in migrations.MIGRATION_CATALOG, "unknown probe 37 is unregistered")
    check(6 not in migrations.G9_REQUIRED_VERSIONS, "permanent hole 6 stays out of g9")
    check(
        migrations.G9_REQUIRED_VERSIONS == tuple(sorted(set(migrations.G7_REQUIRED_VERSIONS) | {34, 35, 36})),
        "g9 required set is exactly g7 plus 34, 35 and 36",
    )
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g9"] == migrations.G9_REQUIRED_VERSIONS
        and migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g9"] == frozenset(migrations.G9_REQUIRED_VERSIONS),
        "g9 required == allowed",
    )
    for version in (29, 30, 31, 32, 33):
        check(version not in migrations.G9_REQUIRED_VERSIONS, f"g9 excludes later successor {version}")
    for profile, versions in migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS.items():
        if profile == "g9":
            continue
        check(34 not in versions, f"{profile} keeps its exact historical set")
        check(34 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS[profile], f"{profile} does not allow 34")
    registry = migrations._load_step_registry(profile="g9")
    check(tuple(sorted(registry.steps)) == migrations.G9_REQUIRED_VERSIONS, "g9 loads exactly its chain")
    check(registry.steps[34].name == "0034_wasm_async_admission", "loaded step 34 name")
    check(registry.declarations[34].depends_on == (28,), "loaded step 34 dependency")
    old = migrations._load_step_registry(profile="g7")
    check(34 not in old.steps, "old g7 registry never loads step 34")
    manifest = json.loads(
        (ROOT / "v29/wasm/pgagent_wasm/async_ddl_manifest.json").read_text(encoding="utf-8")
    )
    check(manifest["schema"] == migrations.ASYNC_ADMISSION_GUARDED_SCHEMA_ID, "manifest schema")
    check(manifest["step_sha256"] == migrations.ASYNC_ADMISSION_GUARDED_STEP_SHA256, "manifest digest pin")
    check(manifest["step_bytes"] == migrations.ASYNC_ADMISSION_GUARDED_STEP_BYTES, "manifest byte pin")
    check(
        migrations._sha256_text(registry.steps[34].buffer) == manifest["step_sha256"],
        "step 34 bytes match the manifest",
    )
    migrations._validate_async_admission_guarded_step(registry.steps[34])
    current = migrations._load_step_registry()
    check(current.profile == "current" and 34 in current.steps, "current registry discovers 34")
    try:
        migrations._apply_registered_steps(None, current)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "profile_required", f"current profile cannot apply 34: {exc.reason}")
    else:
        raise AssertionError("current profile applied step 34")
    check("CREATE OR REPLACE FUNCTION pgagent_wasm.execute_step" not in registry.steps[34].buffer, "step 34 never replaces execute_step")
    check("CREATE FUNCTION v29_cordis.wasm_artifact_approve" not in registry.steps[34].buffer, "step 34 never creates a second approval entry")
    check("execute_async_step" not in registry.steps[34].buffer, "step 34 installs no async executor")
    for line in registry.steps[34].buffer.splitlines():
        if line.startswith(("ALTER FUNCTION ", "REVOKE ALL ON FUNCTION ", "GRANT EXECUTE ON FUNCTION ")):
            target = line.split()[2] if line.startswith("ALTER FUNCTION ") else line.split()[4]
            check(target.startswith("pgagent_wasm.async_"), f"old function ACL was rewritten: {target}")
    check(31 in migrations.MIGRATION_CATALOG and 34 not in migrations.G8S_NEXT_REQUIRED_VERSIONS, "old g8s-next profile unchanged")


def check_live() -> None:
    registration = _registration_document()
    check(registration["contract_id"] == CONTRACT, "registration contract")
    check(registration["profile_id"] == PROFILE, "registration profile")
    check(registration["parser_coordinate"] == PARSER, "registration parser")
    check(registration["schema_id"] == "v29-wasm-async-expected-contract-v1", "registration schema is independent")
    registry = migrations._load_step_registry(profile="g9")
    migrations._assert_async_staging_bytes()

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-registry", g9_qualification=True) as cluster:
        _stage_all(cluster)
        bootstrap = cluster.connect()
        try:
            migrations._check_server_version(bootstrap)
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied == list(migrations.G9_REQUIRED_VERSIONS), f"g9 apply {applied}")
            check(migrations._apply_registered_steps(bootstrap, registry) == [], "g9 replay applied nothing")
            migrations._assert_async_admission_contract_loaded(bootstrap, registry)
            with bootstrap.cursor() as cursor:
                check(migrations._extension_version(cursor) == "1.2.0", "g9 upgraded the extension")
                check(migrations._extension_member_names(cursor) == sorted(set(migrations.ASYNC_EXTENSION_MEMBERS) | {"_execute_async_step_native", "_read_async_exec_diag", "_execute_async_child_step_native", "_execute_async_vector_probe_native"}), "seven members")
                cursor.execute("SELECT pgagent_wasm.async_qualification_identity()")
                identity = cursor.fetchone()[0]
                check(identity.get("status") == "qualified", f"g9 identity status {identity.get('status')}")
                cursor.execute(
                    "SELECT pgagent_wasm.async_provisioning_digest(cluster_name, server_version_num, in_recovery, "
                    "listen_addresses, database_oid, database_name, postmaster_start_time), identity_digest "
                    "FROM pgagent_wasm.async_provisioning_identity"
                )
                recomputed, pinned = cursor.fetchone()
                check(recomputed == pinned == identity["identity_digest"], "identity digest recomputes")
                cursor.execute(
                    "SELECT pgagent_wasm.async_provisioning_digest(cluster_name, server_version_num, in_recovery, "
                    "listen_addresses, database_oid, database_name, postmaster_start_time + interval '1 second'), "
                    "identity_digest FROM pgagent_wasm.async_provisioning_identity"
                )
                drifted, _ = cursor.fetchone()
                check(drifted != pinned, "identity drift changes the digest")
                for statement in (
                    "UPDATE pgagent_wasm.async_provisioning_identity SET cluster_name = cluster_name",
                    "DELETE FROM pgagent_wasm.async_provisioning_identity",
                ):
                    try:
                        cursor.execute(statement)
                    except migrations.psycopg2.Error:
                        cursor.connection.rollback()
                    else:
                        raise AssertionError(f"identity row allowed {statement}")
                try:
                    cursor.execute("SET cluster_name = 'g9q_" + "0" * 32 + "'")
                except migrations.psycopg2.Error:
                    cursor.connection.rollback()
                else:
                    raise AssertionError("cluster_name GUC was settable by a client")
                cursor.execute(
                    "SELECT has_function_privilege('v29_cordis_executor', "
                    "'pgagent_wasm.async_policy_id(text,text,text,text,text,text)', 'EXECUTE'), "
                    "has_function_privilege('v29_cordis_executor', "
                    "'pgagent_wasm.async_admission_policy_decision(uuid)', 'EXECUTE'), "
                    "has_function_privilege('v29_cordis_executor', 'pgagent_wasm.uuid5_url(text)', 'EXECUTE'), "
                    "has_function_privilege('public', 'pgagent_wasm.async_admission_gate(uuid)', 'EXECUTE')"
                )
                check(cursor.fetchone() == (True, True, False, False), "internal gate grants are cordis-only; uuid5_url ACL unchanged")

                logins = {}
                for role, name in (
                    ("v29_migration_admin", "migration"),
                    ("v29_loader_admin", "loader"),
                    ("v29_readonly", "readonly"),
                ):
                    login = "v29a_" + uuid.uuid4().hex[:12]
                    cursor.execute(
                        "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    )
                    cursor.execute("GRANT " + role + " TO " + login)
                    logins[name] = login
            bootstrap.commit()

            migration = cluster.connect(login=logins["migration"])
            loader = cluster.connect(login=logins["loader"])
            readonly = cluster.connect(login=logins["readonly"])
            try:
                with migration.cursor() as cursor:
                    reply = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.async_expected_contract_register(%s::bytea), 'UTF8')",
                        _registration_bytes_from_manifest(),
                    )
                    check(reply["disposition"] == "committed", f"real pin {reply.get('reason_code', reply.get('disposition'))}")
                migration.commit()
                with migration.cursor() as cursor:
                    bad = _registration_document_from_manifest()
                    bad["expected_surface_digest"] = ZERO
                    reply = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.async_expected_contract_register(%s::bytea), 'UTF8')",
                        json.dumps(bad, sort_keys=True, separators=(",", ":")).encode(),
                    )
                    check(
                        reply["disposition"] == "refused" and reply["reason_code"] == "expected_contract_mismatch",
                        f"first pin cannot be forged: {reply.get('reason_code')}",
                    )
                migration.rollback()
                with loader.cursor() as cursor:
                    bogus = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.artifact_admit(%s::bytea), 'UTF8')",
                        _envelope(_component(), registration),
                    )
                    check(
                        bogus["disposition"] == "refused"
                        and bogus["reason_code"] in {"async_admission_disabled", "artifact_source_untrusted"},
                        f"self-declared admission: {bogus.get('reason_code')}",
                    )
                loader.rollback()
                with readonly.cursor() as cursor:
                    cursor.execute("SELECT count(*) FROM pgagent_wasm.async_admission_policy")
                    check(cursor.fetchone()[0] == 0, "no policy row was seeded")
                    try:
                        cursor.execute("INSERT INTO pgagent_wasm.async_admission_policy DEFAULT VALUES")
                    except migrations.psycopg2.Error:
                        readonly.rollback()
                    else:
                        raise AssertionError("readonly inserted an async policy row")
                    try:
                        cursor.execute("SELECT pgagent_wasm.async_admission_policy_publish(%s::bytea)", (b"{}",))
                    except migrations.psycopg2.Error:
                        readonly.rollback()
                    else:
                        raise AssertionError("readonly executed policy publish")

                trusted = "3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973"
                with loader.cursor() as cursor:
                    reply = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.async_admission_policy_publish(%s::bytea), 'UTF8')",
                        _policy_envelope(trusted),
                    )
                    check(reply["disposition"] == "committed", f"policy publish: {reply.get('reason_code', reply.get('disposition'))}")
                    policy_id = reply["policy_id"]
                loader.commit()
                with loader.cursor() as cursor:
                    reply = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.artifact_admit(%s::bytea), 'UTF8')",
                        _envelope(_component(), registration),
                    )
                    check(
                        reply["disposition"] == "refused" and reply["reason_code"] == "artifact_source_untrusted",
                        f"wrong-source negative only: {reply.get('reason_code')}",
                    )
                loader.rollback()
                with loader.cursor() as cursor:
                    reply = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.async_admission_policy_revoke(%s::bytea), 'UTF8')",
                        json.dumps(
                            {"environment": "qualification", "policy_id": policy_id, "reason_digest": "1" * 64, "v": 1},
                            sort_keys=True,
                            separators=(",", ":"),
                        ).encode(),
                    )
                    check(
                        reply["disposition"] == "committed" and reply["revocation_generation"] == 1,
                        f"policy revoke: {reply.get('reason_code', reply.get('disposition'))}",
                    )
                loader.commit()
                with loader.cursor() as cursor:
                    reply = _response(
                        cursor,
                        "SELECT convert_from(pgagent_wasm.artifact_admit(%s::bytea), 'UTF8')",
                        _envelope(_component(b"\x02"), registration),
                    )
                    check(
                        reply["disposition"] == "refused"
                        and reply["reason_code"] in {"async_admission_disabled", "artifact_source_untrusted"},
                        f"new admission after revoke: {reply.get('reason_code')}",
                    )
                loader.rollback()
            finally:
                migration.close()
                loader.close()
                readonly.close()
        finally:
            bootstrap.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "g9 registry scratch cleanup proof")



def _prefix_registry():
    full = migrations._load_step_registry(profile="g9")
    return migrations.StepRegistry(
        steps={v: st for v, st in full.steps.items() if v not in {34, 35, 36}},
        runtime_registrar_present=full.runtime_registrar_present,
        wasm_registrar_present=full.wasm_registrar_present,
        declarations={v: d for v, d in full.declarations.items() if v not in {34, 35, 36}},
    )


def _tiny_package(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)  # caller passes a fresh mkdtemp dir
    source = migrations.G5_EXECUTOR_PACKAGE_DIR
    for name in ("pgagent_wasm--1.0.0.sql", "pgagent_wasm.control", "pgagent_wasm.dylib"):
        payload = source / name
        (directory / name).write_bytes(payload.read_bytes())
        (directory / name).chmod(0o600)


GUARDS = 0


def check_negative_variants() -> None:
    global GUARDS
    registry = migrations._load_step_registry(profile="g9")
    prefix = _prefix_registry()
    # 1) preinstalled 1.1.0: step 34 verifies, never re-upgrades.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-preinstalled") as cluster:
        _stage_all(cluster)
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            check(migrations._apply_registered_steps(connection, prefix) == list(migrations.G7_REQUIRED_VERSIONS), "preinstall prefix")
            with connection.cursor() as cursor:
                cursor.execute("ALTER EXTENSION pgagent_wasm UPDATE TO '1.1.0'")
            connection.commit()
            check(migrations._apply_registered_steps(connection, registry) == [34, 35, 36], "preinstalled 1.1.0 applies 34, 35 and 36")
            with connection.cursor() as cursor:
                check(migrations._extension_version(cursor) == "1.2.0", "preinstalled 1.1.0 upgrades to 1.2.0")
            check(migrations._apply_registered_steps(connection, registry) == [], "preinstalled replay empty")
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "preinstalled cleanup")

    # 2) missing 1.1.0 upgrade script: provisioning fails before 34; full rollback.
    tiny = _fresh_dir("missing-package")
    _tiny_package(tiny)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-missing") as cluster:
        _stage_all(cluster, package_dir=tiny)
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            migrations._apply_registered_steps(connection, prefix)
            try:
                migrations._apply_registered_steps(connection, registry)
            except migrations.MigrationApplyError:
                pass
            else:
                raise AssertionError("missing 1.1.0 script was accepted")
            connection.rollback()
            with connection.cursor() as cursor:
                check(migrations._extension_version(cursor) == "1.0.0", "failed 34 rolled the extension back")
                check(migrations._extension_member_names(cursor) == list(migrations.ASYNC_EXTENSION_LEGACY_MEMBERS), "legacy members after rollback")
                cursor.execute("SELECT to_regclass('pgagent_wasm.async_admission_policy')")
                check(cursor.fetchone()[0] is None, "failed 34 left no policy table")
                cursor.execute("SELECT count(*) FROM v29_migrations.schema_migrations WHERE version = 34")
                check(cursor.fetchone()[0] == 0, "failed 34 left no marker")
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "missing-package cleanup")

    # 3) dirty marker: marked 34 with a missing object must fail closed on replay.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-dirty") as cluster:
        _stage_all(cluster)
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            migrations._apply_registered_steps(connection, registry)
            with connection.cursor() as cursor:
                cursor.execute("DROP TABLE pgagent_wasm.async_admission_policy")
            connection.commit()
            try:
                migrations._apply_registered_steps(connection, registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "object_missing", f"dirty marker reason {exc.reason}")
            else:
                raise AssertionError("a dirty step-34 marker was accepted")
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "dirty-marker cleanup")

    # 5) current registry on a real cluster: read-only refusal preserves state.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-current") as cluster:
        _stage_all(cluster)
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            migrations._apply_registered_steps(connection, registry)
            current = migrations._load_step_registry()
            try:
                migrations._apply_registered_steps(connection, current)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "profile_required", f"current cluster refusal {exc.reason}")
            else:
                raise AssertionError("current registry applied 34 on a real cluster")
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_migrations.schema_migrations WHERE version = 34")
                check(cursor.fetchone()[0] == 1, "current refusal kept the single 34 marker")
                check(migrations._extension_version(cursor) == "1.2.0", "current refusal kept extension 1.2.0")
                check(migrations._extension_member_names(cursor) == sorted(set(migrations.ASYNC_EXTENSION_MEMBERS) | {"_execute_async_step_native", "_read_async_exec_diag", "_execute_async_child_step_native", "_execute_async_vector_probe_native"}), "current refusal kept members")
                cursor.execute("SELECT pgagent_wasm.async_qualification_identity()")
                identity = cursor.fetchone()[0]
                check(identity.get("status") == "refused", f"unflagged cluster identity: {identity.get('status')}")
                cursor.execute(
                    "SELECT convert_from(pgagent_wasm.async_admission_policy_publish(%s::bytea), 'UTF8')",
                    (_policy_envelope("3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973"),),
                )
                reply = json.loads(cursor.fetchone()[0])
                check(
                    reply["disposition"] == "refused" and reply["reason_code"] == "qualification_identity_untrusted",
                    f"unflagged policy publish: {reply.get('reason_code')}",
                )
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "current-cluster cleanup")

    # 5b) real-catalog tamper: guard passes, in-transaction drift is rejected,
    # rollback restores the exact catalog and an empty replay follows.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-tamper", g9_qualification=True) as cluster:
        _stage_all(cluster)
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            migrations._apply_registered_steps(connection, registry)
            with connection.cursor() as cursor:
                migrations._verify_async_catalog(cursor)

            def tamper(statement: str, label: str) -> None:
                global GUARDS
                with connection.cursor() as cursor:
                    cursor.execute(statement)
                with connection.cursor() as cursor:
                    try:
                        migrations._verify_async_catalog(cursor)
                    except migrations.MigrationApplyError as exc:
                        check(exc.reason == "object_missing", f"{label} reason {exc.reason}")
                    else:
                        raise AssertionError(f"{label} was not rejected")
                connection.rollback()
                with connection.cursor() as cursor:
                    migrations._verify_async_catalog(cursor)
                check(migrations._apply_registered_steps(connection, registry) == [], f"{label} replay not empty")
                GUARDS += 1

            tamper(
                "ALTER FUNCTION pgagent_wasm.async_qualification_identity() "
                "SET search_path = pgagent_wasm, pg_catalog",
                "identity helper path",
            )
            tamper(
                "REVOKE EXECUTE ON FUNCTION pgagent_wasm.async_admission_attest(bytea) FROM v29_migration_admin",
                "attest grant",
            )
            tamper(
                "REVOKE SELECT ON TABLE pgagent_wasm.async_admission_policy FROM v29_readonly",
                "table ACL",
            )
            tamper(
                "ALTER TABLE pgagent_wasm.async_admission_policy DROP CONSTRAINT async_admission_policy_window",
                "check definition",
            )
            tamper(
                "ALTER TABLE v29_cordis.wasm_artifact_approvals DISABLE TRIGGER async_approval_binding_guard",
                "trigger state",
            )
            tamper(
                "CREATE OR REPLACE FUNCTION pgagent_wasm.async_admission_exists(admission uuid) "
                "RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, pg_temp "
                "AS $$ SELECT EXISTS (SELECT 1 FROM pgagent_wasm.artifact_admissions AS pin "
                "WHERE pin.admission_id = async_admission_exists.admission "
                "AND pin.profile_id = 'v29-wasm-async-admission-profile-v1') $$",
                "equivalent body drift",
            )
            check(GUARDS == 6, f"six catalog-drift classes exercised: {GUARDS}")
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "tamper-cluster cleanup")

    # 6) expiry + REPEATABLE READ isolation is fail-closed.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g9-time", g9_qualification=True) as cluster:
        _stage_all(cluster)
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            migrations._apply_registered_steps(connection, registry)
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT convert_from(pgagent_wasm.async_expected_contract_register(%s::bytea), 'UTF8')",
                    (_registration_bytes_from_manifest(),),
                )
                now = datetime.datetime.now(datetime.timezone.utc)
                policy = {
                    "artifact_digest": "3ebdad50680c9c6fe84777a347f72af7e649e84c88bde5576097385dd9ff2973",
                    "build_id": str(uuid.uuid4()),
                    "environment": "qualification",
                    "not_after": (now + datetime.timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    "not_before": (now - datetime.timedelta(seconds=5)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    "profile_id": PROFILE,
                    "target": TARGET,
                    "v": 1,
                    "work_order_id": str(uuid.uuid4()),
                }
                cursor.execute(
                    "SELECT convert_from(pgagent_wasm.async_admission_policy_publish(%s::bytea), 'UTF8')",
                    (json.dumps(policy, sort_keys=True, separators=(",", ":")).encode(),),
                )
                published = json.loads(cursor.fetchone()[0])
                check(published["disposition"] == "committed", f"time policy publish: {published.get('reason_code', published.get('disposition'))}")
                policy_id = published["policy_id"]
                cursor.execute("SELECT pgagent_wasm.async_admission_policy_decision(%s::uuid)", (policy_id,))
                check(cursor.fetchone()[0]["state"] == "enabled", "fresh policy is enabled")
            connection.commit()
            rc = cluster.connect()
            try:
                rc.set_session(isolation_level="REPEATABLE READ", autocommit=False)
                with rc.cursor() as cursor:
                    cursor.execute("SELECT pgagent_wasm.async_admission_policy_decision(%s::uuid)", (policy_id,))
                    check(cursor.fetchone()[0]["state"] == "stale_snapshot", "RR snapshot is fail-closed")
                rc.rollback()
            finally:
                rc.close()
            time.sleep(2.2)
            with connection.cursor() as cursor:
                cursor.execute("SELECT pgagent_wasm.async_admission_policy_decision(%s::uuid)", (policy_id,))
                check(cursor.fetchone()[0]["state"] == "expired", "policy expires on clock")
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "time-cluster cleanup")

    # 4) staging package: wrong or missing 1.1.0 bytes must be refused, G7/G5 untouched.
    bad_parent = _fresh_dir("bad-package")
    bad = bad_parent / "package"
    import shutil
    shutil.copytree(migrations.G5_EXECUTOR_PACKAGE_DIR, bad)
    bad.chmod(0o700)
    for item in bad.iterdir():
        item.chmod(0o600)
    (bad / "pgagent_wasm--1.1.0.sql").write_text("-- wrong\n", encoding="utf-8")
    try:
        migrations._assert_async_staging_bytes(bad)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "guard_artifact_invalid", f"wrong staging reason {exc.reason}")
    else:
        raise AssertionError("wrong 1.1.0 staging bytes were accepted")
    missing = _fresh_dir("missing-files")
    _tiny_package(missing)
    try:
        migrations._assert_async_staging_bytes(missing)
    except migrations.MigrationApplyError as exc:
        check(exc.reason == "extension_package_absent", f"missing staging reason {exc.reason}")
    else:
        raise AssertionError("missing 1.1.0 staging files were accepted")

    # wrong library: missing, empty and non-extension bytes are all refused.
    import shutil
    source = migrations.G5_EXECUTOR_PACKAGE_DIR
    for label, mutate, reason in (
        ("missing-library", lambda d: (d / "pgagent_wasm.dylib").unlink(), "extension_package_absent"),
        ("empty-library", lambda d: (d / "pgagent_wasm.dylib").write_bytes(b""), "guard_artifact_invalid"),
        ("wrong-library", lambda d: (d / "pgagent_wasm.dylib").write_bytes(b"not a dylib"), "guard_artifact_invalid"),
    ):
        parent = _fresh_dir(label)
        target = parent / "package"
        shutil.copytree(source, target)
        target.chmod(0o700)
        mutate(target)
        try:
            migrations._assert_async_staging_bytes(target)
        except migrations.MigrationApplyError as exc:
            check(exc.reason == reason, f"{label} reason {exc.reason}")
        else:
            raise AssertionError(f"{label} was accepted")


def main() -> int:
    check_static()
    check_live()
    check_negative_variants()
    print(f"[passed] v29 g9 async admission registry; cases={CASES}; live=true; guards={GUARDS}; rollback=verified; replay=empty")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 - only stable identifiers are emitted
        kind = type(exc).__name__
        reason = getattr(exc, "reason", None)
        sqlstate = getattr(exc, "pgcode", None) or getattr(getattr(exc, "diag", None), "sqlstate", None)
        digest = hashlib.sha256(
            f"{kind}|{reason}|{sqlstate}".encode()
        ).hexdigest()[:16]
        print(
            f"[failed] v29 g9 async admission registry; cases={CASES}; "
            f"type={kind} reason={reason or '-'} sqlstate={sqlstate or '-'} digest={digest}",
            file=sys.stderr,
        )
        sys.exit(1)
