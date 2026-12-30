#!/usr/bin/env python3
"""V29 G5 WP2 gate: executor catalog, build binding, and ACL on PostgreSQL 18.4.

The native binding still returns executor_unwired. execute_step returns that
denial and does not write a receipt. Approval remains wasm_artifact_approvals.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))

import resolver_pin  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    CONTRACT_ID,
    admission_context_digest,
    admission_id,
    append_custom_section,
    build_envelope,
    inspect,
)
from v29.wasm.pgagent_wasm.approval import (  # noqa: E402
    approval_id,
    approve_envelope,
    dumps,
    require_envelope,
    revoke_envelope,
)

PACKAGE = ROOT / "v29/wasm/pgagent_wasm"
CONTRACT_PATH = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber/contract.json"
CONTRACT_WIT_PATH = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
COMPONENT_PATH = ROOT / "v29/.scratch/g5-spikes/dig-surface/corpus/components/v29_core_impl_b.wasm"
PARSER = "wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0"
STEP14_DIGEST = "57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d"
CANONICAL = (
    '{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},'
    '"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1",'
    '"schema":"v29-wasm-admission-declaration-v1","schema_version":1}'
)
POLICY = "ab" * 32
OTHER_POLICY = "cd" * 32
HEX = "11" * 32
BUILDER = "builder.v1"
OTHER_BUILDER = "builder.v2"
FROZEN_PATHS = (
    "v29/wasm/pgagent_wasm/sql/schema.sql",
    "v29/wasm/pgagent_wasm/ddl_manifest.json",
    "v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0.sql",
    "v29/wasm/pgagent_wasm/pgagent_wasm.control",
    "v29/wasm/pgagent_wasm/src/lib.rs",
    "v29/wasm/pgagent_wasm/expected_contract_manifest.json",
    "v29/wasm/pgagent_wasm/contracts",
    "docs/designs/v29-g0/sql/0006_wasm.sql",
)
# The reviewed parser-v2 re-pin was committed after this G6 baseline. Post-commit
# gates must compare the committed range, not `git diff HEAD`, which is empty.
G6_BASELINE_COMMIT = "b1f63b71109324407304b884832416cab2990860"
# Cumulative G7 reviewed re-pin. The exact changed set from the G6 baseline
# contains these eight files; the original parser-v2 three-file map was stale
# after the host world, extension control and native module wiring landed.
FROZEN_REPIN_SHA256 = {
    "v29/wasm/pgagent_wasm/expected_contract_manifest.json":
        "ffcf32d0b0c40b0e89ca980b247f6a6ff49fb61ef84254532b4db438a2224b29",
    "v29/wasm/pgagent_wasm/pgagent_wasm.control":
        "c54dd46414f43c40d24650aa80eb522ae4fb29967e16f9dc7128abd723dc35eb",
    "v29/wasm/pgagent_wasm/src/lib.rs":
        "6738a1f5508a0868f3f0b0a7bb12704c1d688924389105a7db186adc8da159e8",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/contract.json":
        "07cf4ba82306aa1eacda34b7c3371765d85856d55167d959a96abb6866c61918",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/provenance.md":
        "5aca572466f750f52424f0bc79a8cb7d4de3373c1edc268fe13c10a48934ad32",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/contract.json":
        "0187eaf461505022b082194add0174a2271294a78bd6e65852c3b0bf21d67f48",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/expected.wit":
        "8729f53b0fe657cfc93f653d069d34b52d88bdb77ea05e0c37c30ab1b6ef7775",
    "v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/provenance.md":
        "94a8d1ffd8db165fbb161b83a692906299cc1b3035300540de752e681eb13f36",
}
FROZEN_UNCHANGED_SHA256 = {
    "v29/wasm/pgagent_wasm/sql/schema.sql":
        "c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6",
    "v29/wasm/pgagent_wasm/ddl_manifest.json":
        "b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50",
    "docs/designs/v29-g0/sql/0006_wasm.sql":
        "62af1d80fe3464459152d519d1154452ae43b7c7930d61a29f6b9cd42196ea7f",
}
CATALOG_TABLES = (
    "pgagent_wasm.artifact",
    "pgagent_wasm.artifact_build",
    "pgagent_wasm.artifact_build_attestation",
    "pgagent_wasm.step_receipts",
    "v29_cordis.wasm_build_bindings",
)
FORBIDDEN_COLUMNS = (
    "session_id",
    "run_id",
    "attempt",
    "fence",
    "generation",
    "request_key",
    "execution_id",
    "principal",
    "approved_by",
    "state",
    "revoked_by",
    "superseded_by",
)
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def parse_response(payload: object) -> dict:
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if isinstance(payload, bytes):
        text = payload.decode()
    elif isinstance(payload, str):
        text = payload
    else:
        raise AssertionError(f"response type {type(payload).__name__}")
    document = json.loads(text)
    if not isinstance(document, dict) or text != dumps(document).decode():
        raise AssertionError(f"response is not canonical: {text!r}")
    return document


def call_function(connection, sql: str, payload: bytes) -> dict:
    with connection.cursor() as cursor:
        cursor.execute(sql, (payload,))
        raw = cursor.fetchone()[0]
    connection.commit()
    return parse_response(raw)


def denied(connection, sql: str, label: str, payload: bytes | None = None) -> None:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            if payload is None:
                cursor.execute(sql)
            else:
                cursor.execute(sql, (payload,))
        connection.rollback()
    except Exception as exc:
        connection.rollback()
        if isinstance(exc, AssertionError):
            raise
        code = getattr(exc, "pgcode", None)
        check(code == "42501", f"{label}: sqlstate={code} {exc}")
        return
    raise AssertionError(f"{label} succeeded")


def execution_envelope(admission: str, artifact: bytes, surface: str, logical: str, builder: str, policy: str) -> bytes:
    return dumps(
        {
            "admission_id": admission,
            "approved_builder_identity": builder,
            "artifact_b64": base64.b64encode(artifact).decode("ascii"),
            "build_policy_digest": policy,
            "build_policy_version": "v1",
            "logical_artifact_id": logical,
            "surface_digest": surface,
            "v": 1,
        }
    )


def privilege(connection, role: str, signature: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (role, signature))
        return cursor.fetchone()[0] is True


def table_privilege(connection, role: str, table: str) -> tuple[bool, bool, bool, bool]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT has_table_privilege(%s, %s, 'INSERT'), has_table_privilege(%s, %s, 'UPDATE'), "
            "has_table_privilege(%s, %s, 'DELETE'), has_table_privilege(%s, %s, 'TRUNCATE')",
            (role, table, role, table, role, table, role, table),
        )
        return tuple(flag is True for flag in cursor.fetchone())


def restart(cluster: migrations.ScratchCluster) -> None:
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


def main() -> int:
    global CASES
    CASES = 0
    if sys.argv[1:]:
        print("usage: test_g5_executor_role_audit.py", file=sys.stderr)
        return 2
    changed: set[str] = set()
    for command in (
        ["git", "diff", "--name-only", G6_BASELINE_COMMIT, "HEAD", "--", *FROZEN_PATHS],
        ["git", "diff", "--name-only", "HEAD", "--", *FROZEN_PATHS],
    ):
        diff = subprocess.run(
            command,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        check(diff.returncode == 0, "the protected-path diff could not be read")
        changed.update(line.strip() for line in diff.stdout.splitlines() if line.strip())
    check(changed == set(FROZEN_REPIN_SHA256), f"protected path change set drifted: {sorted(changed)}")
    for relative, digest in FROZEN_REPIN_SHA256.items():
        check(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest,
              f"re-pinned protected bytes drifted: {relative}")
    for relative, digest in FROZEN_UNCHANGED_SHA256.items():
        check(hashlib.sha256((ROOT / relative).read_bytes()).hexdigest() == digest,
              f"protected bytes drifted: {relative}")
    source = (PACKAGE / "src" / "lib.rs").read_text(encoding="utf-8")
    check("wasmtime::" not in source and "Instance::" not in source, "native binding instantiates a guest")
    registry = migrations._load_step_registry(profile="g5")
    guarded = migrations._load_g5_guarded_manifest()
    check(guarded["step_sha256"] == STEP14_DIGEST, "step 14 manifest digest changed")
    check(migrations._sha256_text(registry.steps[14].buffer) == STEP14_DIGEST, "loaded step 14 digest changed")
    executor_manifest = migrations._load_g5_executor_manifest()
    check(registry.steps[15].digest == executor_manifest["step_sha256"], "step 15 digest does not match its manifest")
    migrations._validate_g5_executor_step(registry.steps[15])
    check(True, "step 15 passes the executor validator")
    check("query_registrations" not in registry.steps[15].buffer, "step 15 text names query_registrations")
    check("step_query_logs" not in registry.steps[15].buffer, "step 15 text names step_query_logs")

    check(COMPONENT_PATH.is_file(), "known-good component fixture is present")
    resolver_path = resolver_pin.pinned_resolver_binary()
    resolver_manifest = resolver_pin.load_manifest()
    check(resolver_path.is_file(), "pinned resolver binary is present")
    resolver_digest = hashlib.sha256(resolver_path.read_bytes()).hexdigest()
    check(resolver_digest == resolver_manifest["binary"]["sha256"], "resolver binary digest matches manifest")
    contract = json.loads(CONTRACT_PATH.read_text())
    surface = contract["expected_surface_digest"]
    wit = contract["expected_wit_source_digest"]
    context = admission_context_digest()
    base = append_custom_section(COMPONENT_PATH.read_bytes(), "pgagent:component", CANONICAL.encode())
    other = append_custom_section(base, "pgagent:note", b"x")
    info = inspect(base)
    info_other = inspect(other)
    check(info["artifact_digest"] != info_other["artifact_digest"], "second artifact matches the first")
    rc, resolved, _ = resolver_pin.resolve(
        resolver_path,
        COMPONENT_PATH,
        CONTRACT_WIT_PATH,
        "fiber",
        mode="surface",
        embedded="ignore",
    )
    check(rc == 0 and resolved is not None and resolved.get("surface_digest") == surface, "pinned resolver surface")

    scratch = ROOT / "v29" / ".scratch" / "g5-executor-wp2"
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(scratch, 0o700)
    migrations.SCRATCH_ROOT = scratch
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-executor-role-audit")
    loader = None
    executor = None
    owner = None
    try:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        check((cluster.root.stat().st_mode & 0o777) == 0o700, "scratch cluster root mode")
        staged = cluster.install_dir / "lib" / "postgresql" / "pgagent_wasm.dylib"
        check(staged.is_file() and (staged.stat().st_mode & 0o777) == 0o600, "staged library mode")
        bootstrap = cluster.connect()
        try:
            version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version {version}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied == list(migrations.G5_REQUIRED_VERSIONS), f"applied chain {applied}")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.requests")
                requests_before = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'pgagent_wasm' AND c.relkind = 'r' ORDER BY 1"
                )
                tables = [row[0] for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT to_regclass('pgagent_wasm.query_registrations'), to_regclass('pgagent_wasm.step_query_logs')"
                )
                query_tables = cursor.fetchone()
                cursor.execute(
                    "SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE c.relkind = 'r' AND c.relname LIKE '%artifact_approval%' ORDER BY 1, 2"
                )
                approval_tables = cursor.fetchall()
                cursor.execute(
                    """
                    SELECT nsp_from.nspname, cl_from.relname, nsp_to.nspname, cl_to.relname
                    FROM pg_constraint AS con
                    JOIN pg_class AS cl_from ON cl_from.oid = con.conrelid
                    JOIN pg_namespace AS nsp_from ON nsp_from.oid = cl_from.relnamespace
                    JOIN pg_class AS cl_to ON cl_to.oid = con.confrelid
                    JOIN pg_namespace AS nsp_to ON nsp_to.oid = cl_to.relnamespace
                    WHERE con.contype = 'f'
                      AND (
                        (nsp_from.nspname = 'pgagent_wasm' AND nsp_to.nspname = 'v29_cordis')
                        OR (nsp_from.nspname = 'v29_cordis' AND nsp_to.nspname = 'pgagent_wasm')
                      )
                    """
                )
                cross = cursor.fetchall()
                cursor.execute(
                    """
                    SELECT nsp_to.nspname, cl_to.relname
                    FROM pg_constraint AS con
                    JOIN pg_class AS cl_from ON cl_from.oid = con.conrelid
                    JOIN pg_namespace AS nsp_from ON nsp_from.oid = cl_from.relnamespace
                    JOIN pg_class AS cl_to ON cl_to.oid = con.confrelid
                    JOIN pg_namespace AS nsp_to ON nsp_to.oid = cl_to.relnamespace
                    WHERE con.contype = 'f'
                      AND nsp_from.nspname = 'v29_cordis'
                      AND cl_from.relname = 'wasm_build_bindings'
                    """
                )
                binding_fk = cursor.fetchall()
                cursor.execute(
                    "SELECT table_schema, table_name, column_name FROM information_schema.columns "
                    "WHERE column_name = ANY(%s) AND ("
                    "(table_schema = 'pgagent_wasm' AND table_name IN "
                    "('artifact', 'artifact_build', 'artifact_build_attestation', 'step_receipts')) "
                    "OR (table_schema = 'v29_cordis' AND table_name = 'wasm_build_bindings'))",
                    (list(FORBIDDEN_COLUMNS),),
                )
                forbidden = cursor.fetchall()
                cursor.execute(
                    "SELECT prosrc FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'pgagent_wasm' AND p.proname = 'execute_step'"
                )
                execute_source = cursor.fetchone()[0]
                cursor.execute(
                    """
                    SELECT p.proname
                    FROM pg_depend AS dependency
                    JOIN pg_extension AS extension ON extension.oid = dependency.refobjid
                    JOIN pg_proc AS p ON p.oid = dependency.objid
                    WHERE dependency.deptype = 'e' AND extension.extname = 'pgagent_wasm'
                    ORDER BY 1
                    """
                )
                members = [row[0] for row in cursor.fetchall()]
                cursor.execute(
                    "SELECT p.proname, p.probin, p.prosrc, p.prosecdef, p.proconfig "
                    "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'pgagent_wasm' AND p.proname IN ('_execute_step_native', 'pgagent_wasm_smoke') "
                    "ORDER BY 1"
                )
                natives = cursor.fetchall()
            check(
                tables == [
                    "artifact",
                    "artifact_admission_rejections",
                    "artifact_admissions",
                    "artifact_build",
                    "artifact_build_attestation",
                    "expected_wit_contracts",
                    "step_receipts",
                ],
                f"pgagent_wasm tables {tables}",
            )
            check(query_tables == (None, None), f"query tables {query_tables}")
            check(approval_tables == [("v29_cordis", "wasm_artifact_approvals")], f"approval tables {approval_tables}")
            check(cross == [], f"cross-schema foreign keys {cross}")
            check(binding_fk == [("v29_cordis", "wasm_artifact_approvals")], f"binding foreign key {binding_fk}")
            check(forbidden == [], f"forbidden columns {forbidden}")
            check("INSERT" not in execute_source and "step_receipts" not in execute_source, "execute_step writes a receipt")
            check("_execute_step_native" in execute_source and "executor_unwired" in execute_source, "execute_step ignores native")
            check(members == ["_execute_step_native", "pgagent_wasm_smoke"], f"extension members {members}")
            check(
                natives == [
                    ("_execute_step_native", "$libdir/pgagent_wasm", "_execute_step_native_wrapper", False, None),
                    ("pgagent_wasm_smoke", "$libdir/pgagent_wasm", "pgagent_wasm_smoke_wrapper", False, None),
                ],
                f"native bindings {natives}",
            )
            for role, signature, allowed in (
                ("v29_wasm_executor", "pgagent_wasm.execute_step(bytea)", True),
                ("v29_wasm_executor", "pgagent_wasm._execute_step_native(bytea)", False),
                ("v29_wasm_executor", "pgagent_wasm.step_receipt_append(bytea)", False),
                ("v29_wasm_executor", "v29_cordis.wasm_artifact_approve(bytea)", False),
                ("v29_wasm_executor", "v29_cordis.wasm_artifact_approval_revoke(bytea)", False),
                ("v29_wasm_executor", "v29_cordis.wasm_artifact_approval_supersede(bytea)", False),
                ("v29_wasm_executor", "pgagent_wasm.artifact_admission_verify(bytea)", True),
                ("v29_wasm_executor", "v29_cordis.wasm_artifact_approval_require(bytea)", True),
                ("v29_wasm_extension_owner", "pgagent_wasm.artifact_admission_verify(bytea)", True),
                ("v29_wasm_extension_owner", "v29_cordis.wasm_artifact_approval_require(bytea)", True),
                ("v29_wasm_extension_owner", "v29_cordis.wasm_artifact_approve(bytea)", False),
                ("v29_wasm_extension_owner", "v29_cordis.wasm_artifact_approval_revoke(bytea)", False),
                ("v29_wasm_extension_owner", "v29_cordis.wasm_artifact_approval_supersede(bytea)", False),
            ):
                check(privilege(bootstrap, role, signature) is allowed, f"{role} EXECUTE {signature} is not {allowed}")
            for role in ("v29_wasm_executor", "v29_loader_admin"):
                for table in CATALOG_TABLES:
                    flags = table_privilege(bootstrap, role, table)
                    check(flags == (False, False, False, False), f"{role} DML on {table} is {flags}")
            check(
                table_privilege(bootstrap, "v29_wasm_extension_owner", "v29_cordis.wasm_build_bindings") == (False, False, False, False),
                "extension owner can write the binding table",
            )

            loader_login = "v29a_" + uuid.uuid4().hex[:12]
            executor_login = "v29a_" + uuid.uuid4().hex[:12]
            owner_login = "v29a_" + uuid.uuid4().hex[:12]
            migration_login = "v29a_" + uuid.uuid4().hex[:12]
            with bootstrap.cursor() as cursor:
                for login, group in (
                    (loader_login, "v29_loader_admin"),
                    (executor_login, "v29_wasm_executor"),
                    (owner_login, "v29_wasm_extension_owner"),
                    (migration_login, "v29_migration_admin"),
                ):
                    cursor.execute(
                        "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    )
                    cursor.execute("GRANT " + group + " TO " + login)
            bootstrap.commit()
            migration = cluster.connect(login=migration_login)
            try:
                registered = call_function(
                    migration,
                    "SELECT pgagent_wasm.expected_contract_register(%s)",
                    dumps(
                        {
                            "contract_document_digest": hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest(),
                            "contract_id": CONTRACT_ID,
                            "expected_surface_digest": surface,
                            "expected_wit_source_digest": wit,
                            "package": "pgagent:fiber-core",
                            "parser_coordinate": PARSER,
                            "surface_model_version": 1,
                            "v": 1,
                            "version": "1.0.0",
                            "world": "fiber",
                        }
                    ),
                )
            finally:
                migration.close()
            check(registered["disposition"] == "committed", f"pin register {registered}")
            loader = cluster.connect(login=loader_login)
            executor = cluster.connect(login=executor_login)
            owner = cluster.connect(login=owner_login)
            refused = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(base, surface_digest=surface, resolver_digest=resolver_digest, parser_coordinate="not-the-singleton"),
            )
            check(
                refused["disposition"] == "refused" and refused["reason_code"] == "unsupported_parser_coordinate",
                f"non-singleton admit {refused}",
            )
            admitted = str(admission_id(context, info["artifact_digest"], CONTRACT_ID))
            first_admit = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(base, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(first_admit["disposition"] == "committed" and first_admit["admission_id"] == admitted, f"admit {first_admit}")
            admitted_other = str(admission_id(context, info_other["artifact_digest"], CONTRACT_ID))
            second_admit = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(other, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(second_admit["disposition"] == "committed" and second_admit["admission_id"] == admitted_other, f"second admit {second_admit}")

            logical = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-wp2-logical-a"))
            envelope = execution_envelope(admitted, base, surface, logical, BUILDER, POLICY)
            barrier = threading.Barrier(2)
            results: list[dict] = []
            errors: list[str] = []
            lock = threading.Lock()

            def worker() -> None:
                connection = cluster.connect(login=loader_login)
                try:
                    barrier.wait(timeout=30)
                    document = call_function(connection, "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)", envelope)
                    with lock:
                        results.append(document)
                except Exception as exc:
                    with lock:
                        errors.append(repr(exc))
                finally:
                    connection.close()

            threads = [threading.Thread(target=worker) for _ in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=120)
            check(errors == [] and len(results) == 2, f"concurrent approve {errors} {results}")
            dispositions = sorted(item["disposition"] for item in results)
            check(dispositions == ["committed", "replay"], f"concurrent dispositions {results}")
            expected_approval = str(approval_id(admitted, 1))
            check(all(item["approval_id"] == expected_approval for item in results), f"concurrent approval ids {results}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.wasm_artifact_approvals WHERE admission_id = %s AND state = 'active'",
                    (admitted,),
                )
                active = int(cursor.fetchone()[0])
                cursor.execute("SELECT count(*) FROM v29_cordis.wasm_build_bindings WHERE approval_id = %s", (expected_approval,))
                bound = int(cursor.fetchone()[0])
            check(active == 1 and bound == 1, f"concurrent rows active={active} bindings={bound}")
            replay = call_function(loader, "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)", envelope)
            check(replay["disposition"] == "replay" and replay["approval_id"] == expected_approval, f"replay {replay}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT approval_id::text, approved_builder_identity, build_policy_digest, count(*) "
                    "FROM v29_cordis.wasm_build_bindings GROUP BY 1, 2, 3"
                )
                binding_row = cursor.fetchone()
            check(
                binding_row == (expected_approval, BUILDER, POLICY, 1),
                f"binding identity changed {binding_row}",
            )
            conflict = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
                execution_envelope(admitted, base, surface, logical, OTHER_BUILDER, OTHER_POLICY),
            )
            check(
                conflict["disposition"] == "conflict" and conflict["reason_code"] == "binding_conflict",
                f"policy conflict {conflict}",
            )
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*), min(approved_builder_identity) FROM v29_cordis.wasm_build_bindings")
                conflict_count, conflict_builder = cursor.fetchone()
            check(conflict_count == 1 and conflict_builder == BUILDER, f"conflict wrote a binding {conflict_count} {conflict_builder}")

            plain = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_other, other, surface),
            )
            plain_approval = str(approval_id(admitted_other, 1))
            check(plain["disposition"] == "committed" and plain["approval_id"] == plain_approval, f"plain approve {plain}")
            upgrade = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve_for_execution(%s)",
                execution_envelope(admitted_other, other, surface, str(uuid.uuid4()), BUILDER, POLICY),
            )
            check(
                upgrade["disposition"] == "refused" and upgrade["reason_code"] == "binding_upgrade_forbidden",
                f"upgrade {upgrade}",
            )
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.wasm_build_bindings WHERE approval_id = %s", (plain_approval,))
                upgrade_bindings = int(cursor.fetchone()[0])
                cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
                receipts = int(cursor.fetchone()[0])
            check(upgrade_bindings == 0 and receipts == 0, f"upgrade binding {upgrade_bindings} receipts {receipts}")
            denial = call_function(executor, "SELECT pgagent_wasm.execute_step(%s)", b"\x00")
            check(
                denial["disposition"] == "refused" and denial["reason_code"] == "executor_unwired",
                f"execute_step {denial}",
            )
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
                receipts = int(cursor.fetchone()[0])
            check(receipts == 0, f"unbound execute wrote receipts {receipts}")
            for table, statement in (
                ("artifact", "INSERT INTO pgagent_wasm.artifact DEFAULT VALUES"),
                ("artifact", "UPDATE pgagent_wasm.artifact SET logical_artifact_id = logical_artifact_id"),
                ("artifact", "DELETE FROM pgagent_wasm.artifact"),
                ("artifact", "TRUNCATE pgagent_wasm.artifact"),
                ("artifact_build", "TRUNCATE pgagent_wasm.artifact_build"),
                ("artifact_build_attestation", "TRUNCATE pgagent_wasm.artifact_build_attestation"),
                ("step_receipts", "TRUNCATE pgagent_wasm.step_receipts"),
                ("wasm_build_bindings", "INSERT INTO v29_cordis.wasm_build_bindings DEFAULT VALUES"),
                ("wasm_build_bindings", "UPDATE v29_cordis.wasm_build_bindings SET approval_id = approval_id"),
                ("wasm_build_bindings", "DELETE FROM v29_cordis.wasm_build_bindings"),
                ("wasm_build_bindings", "TRUNCATE v29_cordis.wasm_build_bindings"),
            ):
                denied(executor, statement, f"executor {statement.split()[0]} {table}")
            denied(loader, "INSERT INTO v29_cordis.wasm_build_bindings DEFAULT VALUES", "loader inserts a binding")
            denied(executor, "SELECT pgagent_wasm._execute_step_native(%s)", "executor native", b"\x00")
            denied(executor, "SELECT v29_cordis.wasm_artifact_approve(%s)", "executor approve", b"{}")
            denied(executor, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", "executor revoke", b"{}")
            denied(executor, "SELECT v29_cordis.wasm_artifact_approval_supersede(%s)", "executor supersede", b"{}")
            denied(owner, "SELECT v29_cordis.wasm_artifact_approve(%s)", "extension owner approve", b"{}")
            with executor.cursor() as cursor:
                cursor.execute("SELECT 1")
                check(cursor.fetchone()[0] == 1, "backend did not accept SELECT 1 after a permission error")
            executor.rollback()

            descriptor = b'{"descriptor":"wp2"}'
            descriptor_digest = hashlib.sha256(descriptor).hexdigest()
            build = str(uuid.uuid4())
            attestation = str(uuid.uuid4())
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO pgagent_wasm.artifact ("
                    "logical_artifact_id, admission_id, artifact_digest, descriptor_bytes, descriptor_digest, "
                    "abi_coordinate, world, language, build_policy_digest, build_policy_version, cas_digest"
                    ") VALUES (%s, %s, %s, %s, %s, %s, 'fiber', 'wasm', %s, 'v1', %s)",
                    (logical, admitted, info["artifact_digest"], descriptor, descriptor_digest, CONTRACT_ID, POLICY, HEX),
                )
                cursor.execute(
                    "INSERT INTO pgagent_wasm.artifact_build ("
                    "build_id, logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest, "
                    "build_status, cas_digest) VALUES (%s, %s, %s, %s, %s, 'sealed', %s)",
                    (build, logical, HEX, HEX, HEX, HEX),
                )
                cursor.execute(
                    "INSERT INTO pgagent_wasm.artifact_build_attestation ("
                    "attestation_id, build_id, logical_artifact_id, cwasm_digest, approval_id, builder_identity, "
                    "evidence_digest) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (attestation, build, logical, HEX, expected_approval, BUILDER, HEX),
                )
            bootstrap.commit()
            step_id = str(uuid.uuid4())
            receipt = dumps(
                {
                    "abi_coordinate": CONTRACT_ID,
                    "approval_id": expected_approval,
                    "attestation_id": attestation,
                    "budget": {
                        "depth": 1,
                        "fuel": 10,
                        "input_bytes": 1,
                        "memory_bytes": 1,
                        "output_bytes": 1,
                        "table_elements": 1,
                    },
                    "build_id": build,
                    "fuel_consumed": 1,
                    "fuel_limit": 10,
                    "input_commitment": HEX,
                    "outcome": "ok",
                    "output_commitment": HEX,
                    "step_execution_id": step_id,
                    "v": 1,
                }
            )
            appended = call_function(bootstrap, "SELECT pgagent_wasm.step_receipt_append(%s)", receipt)
            check(appended["disposition"] == "committed" and appended["step_execution_id"] == step_id, f"append {appended}")
            again = call_function(bootstrap, "SELECT pgagent_wasm.step_receipt_append(%s)", receipt)
            check(again["disposition"] == "replay" and again["step_execution_id"] == step_id, f"append replay {again}")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
                receipt_count = int(cursor.fetchone()[0])
            check(receipt_count == 1, f"receipt replay duplicated {receipt_count}")
            denied(executor, "SELECT pgagent_wasm.step_receipt_append(%s)", "executor append", receipt)

            revoked = call_function(loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(expected_approval))
            check(revoked["disposition"] == "committed" and revoked["approval_id"] == expected_approval, f"revoke {revoked}")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.wasm_build_bindings WHERE approval_id = %s", (expected_approval,))
                still_bound = int(cursor.fetchone()[0])
            check(still_bound == 1, "revoke deleted the binding")
            required = require_envelope(
                admitted,
                artifact_digest=info["artifact_digest"],
                surface_digest=surface,
                admission_context_digest=context,
                expected_contract_id=CONTRACT_ID,
                expected_wit_source_digest=wit,
                abi_coordinate=CONTRACT_ID,
                section_digests=info["section_digests"],
            )
            verdict = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", required)
            check(verdict["verdict"] == "denied" and verdict["reason_code"] == "approval_absent", f"require after revoke {verdict}")
            denied(executor, "INSERT INTO v29_cordis.wasm_build_bindings DEFAULT VALUES", "executor rebinds a revoked approval")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.requests")
                requests_after = int(cursor.fetchone()[0])
            check(requests_after == requests_before, "executor catalog wrote v29_cordis.requests")

            for handle in (loader, executor, owner):
                handle.close()
            loader = executor = owner = None
            bootstrap.close()
            restart(cluster)
            bootstrap = cluster.connect()
            executor = cluster.connect(login=executor_login)
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT state FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s", (expected_approval,))
                state = cursor.fetchone()[0]
                cursor.execute("SELECT count(*) FROM v29_cordis.wasm_build_bindings WHERE approval_id = %s", (expected_approval,))
                restarted_bindings = int(cursor.fetchone()[0])
                cursor.execute("SELECT count(*) FROM pgagent_wasm.step_receipts")
                restarted_receipts = int(cursor.fetchone()[0])
            check(state == "revoked" and restarted_bindings == 1 and restarted_receipts == 1, f"restart lost catalog state {state}")
            check(
                table_privilege(bootstrap, "v29_wasm_executor", "pgagent_wasm.step_receipts") == (False, False, False, False),
                "executor gained receipt DML across restart",
            )
            check(
                table_privilege(bootstrap, "v29_wasm_executor", "v29_cordis.wasm_build_bindings") == (False, False, False, False),
                "executor gained binding DML across restart",
            )
            with executor.cursor() as cursor:
                cursor.execute("SELECT 1")
                check(cursor.fetchone()[0] == 1, "backend did not accept SELECT 1 after restart")
            executor.rollback()
        finally:
            for handle in (loader, executor, owner):
                if handle is not None:
                    handle.close()
            bootstrap.close()
    finally:
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 executor role audit; cases={CASES}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 executor role audit; cases={CASES}; error={exc}", file=sys.stderr)
        raise
