#!/usr/bin/env python3
"""V29 G5-S3 gate: wasm admission functions, ACL, and the role audit.

EXECUTE on artifact_admission_rules is granted to the roles that read the
constants. It is not granted to PUBLIC: REVOKE ALL FROM PUBLIC is the standing
rule for every new function.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))

import resolver_pin  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    CONTRACT_ID,
    append_custom_section,
    build_envelope,
    inspect,
)

PACKAGE = ROOT / "v29/wasm/pgagent_wasm"
CONTRACT_PATH = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber/contract.json"
CONTRACT_WIT_PATH = PACKAGE / "contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit"
COMPONENT_PATH = ROOT / "v29/.scratch/g5-spikes/dig-surface/corpus/components/v29_core_impl_b.wasm"
PARSER = "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0"
CANONICAL = (
    '{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},'
    '"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1",'
    '"schema":"v29-wasm-admission-declaration-v1","schema_version":1}'
)
ARTIFACT = "e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc"
ADMISSION = "f10a5b31-5ab9-5096-b8ac-dc27e7a53f30"
SECTIONS = {
    "capabilities": "71222b17c9d7c1ba8b572b189dfd098a428883370f5b0eeeec0b6c6cb5edcc05",
    "exports": "fc525ab56b6d91ca051d7e5054516a12750bd4f470f3c97dc01ebfb468e10a9c",
    "imports": "ba55afd2af153480f2dfecace19783ed2bb7396b9ae8d24d08be93698ce8a409",
    "pgagent_component": "4d46c3babbfe6e6f67a127ed042f43d6464aa2ff669a6ff0071d3524647ef2bd",
}
RULES = {
    "binary_limit": 65536,
    "contract_id": CONTRACT_ID,
    "count_limit": 64,
    "declaration_limit": 4096,
    "parser_coordinate": PARSER,
    "profile_id": "v29-wasm-admission-profile-v1",
    "schema_id": "v29-wasm-admission-declaration-v1",
    "schema_version": 1,
    "string_limit": 256,
    "surface_model_version": 1,
    "v": 1,
}
GROUPS = (
    "v29_loader_admin",
    "v29_wasm_executor",
    "v29_runtime",
    "v29_operator",
    "v29_readonly",
    "v29_migration_admin",
    "v29_cordis_executor",
    "v29_wasm_receipt_writer",
)
BUSINESS = (
    "v29_loader_admin",
    "v29_wasm_executor",
    "v29_runtime",
    "v29_operator",
    "v29_readonly",
)
EXECUTE = {
    "artifact_admit": frozenset({"v29_loader_admin"}),
    "artifact_admission_get": frozenset({"v29_loader_admin", "v29_readonly"}),
    "artifact_admission_rules": frozenset({
        "v29_readonly",
        "v29_loader_admin",
        "v29_migration_admin",
        "v29_wasm_executor",
        "v29_cordis_executor",
    }),
    "expected_contract_register": frozenset({"v29_migration_admin"}),
    "admission_binding": frozenset({"v29_cordis_executor"}),
    "canonical_json": frozenset({"v29_cordis_executor"}),
    "closed_response": frozenset({"v29_cordis_executor"}),
    "declaration_has_duplicate_key": frozenset({"v29_cordis_executor"}),
    "admission_exists": frozenset({"v29_cordis_executor"}),
    "artifact_admission_verify": frozenset({"v29_loader_admin", "v29_wasm_executor"}),
    "execute_step": frozenset({"v29_wasm_executor"}),
    "pgagent_wasm_smoke": frozenset({"v29_migration_admin"}),
    "_execute_step_native": frozenset(),
    "step_receipt_append": frozenset(),
    "receipt_budget_closed": frozenset(),
}
SIGNATURES = {
    "artifact_admit": "pgagent_wasm.artifact_admit(bytea)",
    "artifact_admission_get": "pgagent_wasm.artifact_admission_get(bytea)",
    "artifact_admission_rules": "pgagent_wasm.artifact_admission_rules()",
    "expected_contract_register": "pgagent_wasm.expected_contract_register(bytea)",
    "admission_binding": "pgagent_wasm.admission_binding(uuid, bytea)",
    "canonical_json": "pgagent_wasm.canonical_json(jsonb)",
    "closed_response": "pgagent_wasm.closed_response(jsonb)",
    "declaration_has_duplicate_key": "pgagent_wasm.declaration_has_duplicate_key(text)",
    "admission_exists": "pgagent_wasm.admission_exists(uuid)",
    "artifact_admission_verify": "pgagent_wasm.artifact_admission_verify(bytea)",
    "execute_step": "pgagent_wasm.execute_step(bytea)",
    "pgagent_wasm_smoke": "pgagent_wasm.pgagent_wasm_smoke()",
    "_execute_step_native": "pgagent_wasm._execute_step_native(bytea)",
    "step_receipt_append": "pgagent_wasm.step_receipt_append(bytea)",
    "receipt_budget_closed": "pgagent_wasm.receipt_budget_closed(jsonb)",
}
SELECT_GRANTS = {
    "artifact_admissions": frozenset({"v29_readonly"}),
    "artifact_admission_rejections": frozenset({"v29_readonly"}),
    "expected_wit_contracts": frozenset({
        "v29_loader_admin",
        "v29_cordis_executor",
        "v29_wasm_executor",
        "v29_readonly",
    }),
}
TABLES = (
    "artifact_admissions",
    "artifact_admission_rejections",
    "expected_wit_contracts",
    "artifact",
    "artifact_build",
    "artifact_build_attestation",
    "step_receipts",
)
DML = (
    ("artifact_admissions", "INSERT INTO pgagent_wasm.artifact_admissions DEFAULT VALUES"),
    ("artifact_admissions", "UPDATE pgagent_wasm.artifact_admissions SET admitted_by = admitted_by"),
    ("artifact_admissions", "DELETE FROM pgagent_wasm.artifact_admissions"),
    ("artifact_admission_rejections", "INSERT INTO pgagent_wasm.artifact_admission_rejections DEFAULT VALUES"),
    ("artifact_admission_rejections", "UPDATE pgagent_wasm.artifact_admission_rejections SET rejected_by = rejected_by"),
    ("artifact_admission_rejections", "DELETE FROM pgagent_wasm.artifact_admission_rejections"),
    ("expected_wit_contracts", "INSERT INTO pgagent_wasm.expected_wit_contracts DEFAULT VALUES"),
    ("expected_wit_contracts", "UPDATE pgagent_wasm.expected_wit_contracts SET registered_by = registered_by"),
    ("expected_wit_contracts", "DELETE FROM pgagent_wasm.expected_wit_contracts"),
    ("artifact", "INSERT INTO pgagent_wasm.artifact DEFAULT VALUES"),
    ("artifact", "UPDATE pgagent_wasm.artifact SET logical_artifact_id = logical_artifact_id"),
    ("artifact", "DELETE FROM pgagent_wasm.artifact"),
    ("artifact", "TRUNCATE pgagent_wasm.artifact"),
    ("artifact_build", "INSERT INTO pgagent_wasm.artifact_build DEFAULT VALUES"),
    ("artifact_build", "UPDATE pgagent_wasm.artifact_build SET build_id = build_id"),
    ("artifact_build", "DELETE FROM pgagent_wasm.artifact_build"),
    ("artifact_build", "TRUNCATE pgagent_wasm.artifact_build"),
    ("artifact_build_attestation", "INSERT INTO pgagent_wasm.artifact_build_attestation DEFAULT VALUES"),
    ("artifact_build_attestation", "UPDATE pgagent_wasm.artifact_build_attestation SET attestation_id = attestation_id"),
    ("artifact_build_attestation", "DELETE FROM pgagent_wasm.artifact_build_attestation"),
    ("artifact_build_attestation", "TRUNCATE pgagent_wasm.artifact_build_attestation"),
    ("step_receipts", "INSERT INTO pgagent_wasm.step_receipts DEFAULT VALUES"),
    ("step_receipts", "UPDATE pgagent_wasm.step_receipts SET step_execution_id = step_execution_id"),
    ("step_receipts", "DELETE FROM pgagent_wasm.step_receipts"),
    ("step_receipts", "TRUNCATE pgagent_wasm.step_receipts"),
)
LOGIN_RE = re.compile(r"^v29a_[0-9a-f]{12}$")
CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def dumps(document: dict) -> bytes:
    return json.dumps(document, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()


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
    if not isinstance(document, dict):
        raise AssertionError(f"response is not an object: {document!r}")
    if text != dumps(document).decode():
        raise AssertionError(f"response is not canonical: {text}")
    return document


def pin_envelope(document_digest: str, surface: str, wit: str, **overrides: object) -> bytes:
    document = {
        "contract_document_digest": document_digest,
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
    document.update(overrides)
    return dumps(document)


def call_function(connection, sql: str, payload: bytes | None = None) -> dict:
    with connection.cursor() as cursor:
        if payload is None:
            cursor.execute(sql)
        else:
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
        text = str(exc)
        code = getattr(exc, "pgcode", None)
        check(code == "42501" or "42501" in text or "permission denied" in text.lower(), f"{label}: {text}")
        return
    raise AssertionError(f"{label} succeeded")


def counts(connection) -> tuple[int, int, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admissions")
        admitted = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admission_rejections")
        rejected = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM pgagent_wasm.expected_wit_contracts")
        pins = int(cursor.fetchone()[0])
    return admitted, rejected, pins


def main() -> int:
    global CASES
    CASES = 0
    if sys.argv[1:] != ["--live"]:
        print("usage: test_g5_role_audit.py --live", file=sys.stderr)
        return 2
    check(COMPONENT_PATH.is_file(), "known-good component fixture is present")
    resolver_path = resolver_pin.pinned_resolver_binary()
    resolver_manifest = resolver_pin.load_manifest()
    check(resolver_path.is_file(), "pinned resolver binary is present")
    check(
        hashlib.sha256(resolver_path.read_bytes()).hexdigest() == resolver_manifest["binary"]["sha256"],
        "resolver binary digest matches manifest",
    )
    check(
        resolver_pin.source_tree_sha256() == resolver_manifest["resolver"]["source_tree_sha256"],
        "resolver source digest matches manifest",
    )
    check(resolver_manifest["parser"]["coordinate"] == PARSER, "resolver manifest parser coordinate")
    check(
        resolver_manifest["admission_envelope"]["required_resolver_digest"] == resolver_manifest["binary"]["sha256"],
        "manifest envelope binds resolver digest",
    )
    contract = json.loads(CONTRACT_PATH.read_text())
    document_digest = hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest()
    surface = contract["expected_surface_digest"]
    wit = contract["expected_wit_source_digest"]
    check(wit == "88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc", "wit source digest pin")
    check(surface == "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334", "surface digest pin")
    rc, resolved, _ = resolver_pin.resolve(
        resolver_path,
        COMPONENT_PATH,
        CONTRACT_WIT_PATH,
        "fiber",
        mode="surface",
        embedded="ignore",
    )
    check(rc == 0 and resolved is not None and resolved.get("status") == "ok", "pinned resolver resolves fixture")
    check(resolved.get("surface_digest") == surface, "pinned resolver surface matches contract")
    check(resolved.get("expected_surface_match") is True, "pinned resolver expected/actual match")
    resolver_digest = hashlib.sha256(resolver_path.read_bytes()).hexdigest()
    check(resolver_digest == resolver_manifest["binary"]["sha256"], "resolver binary digest matches manifest")
    good = append_custom_section(COMPONENT_PATH.read_bytes(), "pgagent:component", CANONICAL.encode())
    info = inspect(good)
    check(info["artifact_digest"] == ARTIFACT, "oracle artifact digest")
    check(info["section_digests"] == SECTIONS, "oracle section digests")
    registry = migrations._load_step_registry(profile="g5")
    guarded = migrations._load_g5_guarded_manifest()
    step = registry.steps[14]
    check(migrations._sha256_text(step.buffer) == guarded["step_sha256"], "step bytes match the guarded manifest")
    observed = sorted(migrations._scan_g5_guarded_step_functions(step.buffer))
    declared = sorted((str(entry["name"]).lower(), str(entry["signature"]).lower()) for entry in guarded["functions"])
    check(observed == declared, "manifest function inventory matches the step")
    wasm_observed = [item for item in observed if item[0].startswith("pgagent_wasm.")]
    check(len(wasm_observed) == 22, f"wasm function inventory count {len(wasm_observed)}")
    check("BEGIN;" not in step.buffer and "COMMIT;" not in step.buffer, "step owns a transaction delimiter")
    check(6 not in registry.steps and 14 in registry.steps and 15 in registry.steps, "g5 loads versions 14 and 15 and not version 6")

    good_pin = pin_envelope(document_digest, surface, wit)
    conflict_pin = pin_envelope(document_digest, surface[:-1] + ("0" if surface[-1] != "0" else "1"), wit)
    bad_parser = pin_envelope(document_digest, surface, wit, parser_coordinate="not-the-singleton")
    bad_surface_model = pin_envelope(document_digest, surface, wit, surface_model_version=2)
    bad_identity = pin_envelope(document_digest, surface, wit, contract_id="pgagent:fiber-core@9.9.9#fiber")
    duplicate_pin = good_pin[:-1] + b',"v":1}'
    absent_get = dumps({"admission_id": "00000000-0000-0000-0000-000000000000", "v": 1})
    good_admit = build_envelope(good, surface_digest=surface, resolver_digest=resolver_digest)

    scratch = ROOT / "v29" / ".scratch" / "g5-executor-wp2"
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(scratch, 0o700)
    migrations.SCRATCH_ROOT = scratch
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-role-audit")
    handles: dict[str, object] = {}
    try:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        try:
            version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version {version}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied == [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16], f"applied chain {applied}")

            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT p.proname, p.prosecdef, p.proconfig, r.rolname "
                    "FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "JOIN pg_roles r ON r.oid = p.proowner "
                    "WHERE n.nspname = 'pgagent_wasm' ORDER BY 1"
                )
                functions = cursor.fetchall()
                cursor.execute(
                    "SELECT count(*) FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "CROSS JOIN LATERAL aclexplode(coalesce(p.proacl, acldefault('f', p.proowner))) a "
                    "WHERE n.nspname = 'pgagent_wasm' AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'"
                )
                public_execute = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT p.proname, r.rolname "
                    "FROM pg_proc p "
                    "JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "CROSS JOIN LATERAL aclexplode(p.proacl) a "
                    "JOIN pg_roles r ON r.oid = a.grantee "
                    "WHERE n.nspname = 'pgagent_wasm' AND a.privilege_type = 'EXECUTE' AND r.oid <> p.proowner "
                    "ORDER BY 1, 2"
                )
                execute_rows = cursor.fetchall()
                cursor.execute(
                    "SELECT c.relname, r.rolname, a.privilege_type "
                    "FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "CROSS JOIN LATERAL aclexplode(c.relacl) a "
                    "JOIN pg_roles r ON r.oid = a.grantee "
                    "WHERE n.nspname = 'pgagent_wasm' AND c.relkind = 'r' AND r.oid <> c.relowner "
                    "ORDER BY 1, 2, 3"
                )
                table_rows = cursor.fetchall()
                cursor.execute(
                    "SELECT count(*) FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "CROSS JOIN LATERAL aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a "
                    "WHERE n.nspname = 'pgagent_wasm' AND c.relkind = 'r' AND a.grantee = 0"
                )
                public_table = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT count(*) FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'pgagent_wasm' AND (c.relrowsecurity OR c.relforcerowsecurity)"
                )
                rls = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                    "WHERE conname IN ("
                    "'artifact_admissions_profile', 'artifact_admission_rejections_profile', "
                    "'expected_wit_contracts_parser', 'expected_wit_contracts_surface_model')"
                )
                constraints = dict(cursor.fetchall())
                cursor.execute(
                    "SELECT prosrc FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                    "WHERE n.nspname = 'pgagent_wasm' AND p.proname = 'artifact_admit'"
                )
                admit_source = cursor.fetchone()[0]
            check(len(functions) == 27, f"pgagent_wasm function count {len(functions)}")
            for name, definers, config, owner in functions:
                check(owner == "v29_wasm_extension_owner", f"{name} owner {owner}")
                if name in {"pgagent_wasm_smoke", "_execute_step_native"}:
                    check(definers is False, f"{name} is SECURITY DEFINER")
                    check(config is None, f"{name} search_path {config}")
                elif name == "execute_step":
                    check(definers is True, f"{name} is not SECURITY DEFINER")
                    check(
                        list(config or ()) == ["search_path=pgagent_wasm, v29_cordis, pg_catalog"],
                        f"{name} search_path {config}",
                    )
                else:
                    check(definers is True, f"{name} is not SECURITY DEFINER")
                    check(list(config or ()) == ["search_path=pgagent_wasm, pg_catalog"], f"{name} search_path {config}")
            check(public_execute == 0, f"PUBLIC holds function EXECUTE {public_execute}")
            expected_execute = sorted(
                (name, role) for name, roles in EXECUTE.items() for role in roles
            )
            check(execute_rows == expected_execute, f"function execute grants {execute_rows}")
            expected_tables = sorted(
                (table, role, "SELECT") for table, roles in SELECT_GRANTS.items() for role in roles
            )
            check(table_rows == expected_tables, f"table grants {table_rows}")
            check(public_table == 0, f"PUBLIC holds a table privilege {public_table}")
            check(rls == 0, f"row level security is enabled on {rls} relations")
            for name in (
                "artifact_admissions_profile",
                "artifact_admission_rejections_profile",
                "expected_wit_contracts_parser",
            ):
                check(PARSER in constraints[name], f"{name} does not pin the rules parser")
                check(RULES["profile_id"] in constraints[name] or name.endswith("_parser"), f"{name} does not pin the profile")
            check("surface_model_version = 1" in constraints["expected_wit_contracts_surface_model"], "surface model check drifted")
            check("65536" in admit_source, "admit no longer enforces the published binary limit")
            rules_doc = call_function(bootstrap, "SELECT pgagent_wasm.artifact_admission_rules()")
            check(rules_doc == RULES, f"rules document {rules_doc}")
            for role in GROUPS:
                for function_name, signature in SIGNATURES.items():
                    with bootstrap.cursor() as cursor:
                        cursor.execute("SELECT has_function_privilege(%s, %s, 'EXECUTE')", (role, signature))
                        allowed = cursor.fetchone()[0] is True
                    check(allowed is (role in EXECUTE[function_name]), f"{role} execute {function_name} is {allowed}")
            for role in BUSINESS:
                for table in TABLES:
                    with bootstrap.cursor() as cursor:
                        cursor.execute(
                            "SELECT has_table_privilege(%s, %s, 'INSERT'), "
                            "has_table_privilege(%s, %s, 'UPDATE'), "
                            "has_table_privilege(%s, %s, 'DELETE'), "
                            "has_table_privilege(%s, %s, 'TRUNCATE')",
                            (
                                role, f"pgagent_wasm.{table}",
                                role, f"pgagent_wasm.{table}",
                                role, f"pgagent_wasm.{table}",
                                role, f"pgagent_wasm.{table}",
                            ),
                        )
                        insert_ok, update_ok, delete_ok, truncate_ok = cursor.fetchone()
                    check(
                        insert_ok is False and update_ok is False and delete_ok is False and truncate_ok is False,
                        f"{role} holds DML on {table}",
                    )

            logins: dict[str, str] = {}
            for group in GROUPS:
                login = "v29a_" + uuid.uuid4().hex[:12]
                check(LOGIN_RE.fullmatch(login) is not None, "login shape")
                if group not in GROUPS:
                    raise AssertionError(group)
                with bootstrap.cursor() as cursor:
                    cursor.execute(
                        "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    )
                    cursor.execute("GRANT " + group + " TO " + login)
                logins[group] = login
            bootstrap.commit()
            for group, login in logins.items():
                handles[group] = cluster.connect(login=login)

            for group in GROUPS:
                handle = handles[group]
                for table, statement in DML:
                    denied(handle, statement, f"{group} {statement.split()[0]} {table}")

            for group in GROUPS:
                handle = handles[group]
                if group in EXECUTE["artifact_admission_rules"]:
                    seen = call_function(handle, "SELECT pgagent_wasm.artifact_admission_rules()")
                    check(seen == RULES, f"{group} rules drifted")
                else:
                    denied(handle, "SELECT pgagent_wasm.artifact_admission_rules()", f"{group} rules")
                if group == "v29_loader_admin":
                    refused = call_function(handle, "SELECT pgagent_wasm.artifact_admit(%s)", b"{}")
                    check(refused["disposition"] == "refused" and refused["reason_code"] == "malformed_envelope", f"loader malformed admit {refused}")
                else:
                    denied(handle, "SELECT pgagent_wasm.artifact_admit(%s)", f"{group} admit", b"{}")
                if group == "v29_migration_admin":
                    refused = call_function(handle, "SELECT pgagent_wasm.expected_contract_register(%s)", b"{}")
                    check(refused["disposition"] == "refused" and refused["reason_code"] == "malformed_envelope", f"register malformed {refused}")
                else:
                    denied(handle, "SELECT pgagent_wasm.expected_contract_register(%s)", f"{group} register", b"{}")
                if group in EXECUTE["artifact_admission_get"]:
                    missing = call_function(handle, "SELECT pgagent_wasm.artifact_admission_get(%s)", absent_get)
                    check(missing["disposition"] == "refused" and missing["reason_code"] == "admission_absent", f"{group} absent get {missing}")
                    check("admission_id" not in missing, f"{group} absent get disclosed an id")
                else:
                    denied(handle, "SELECT pgagent_wasm.artifact_admission_get(%s)", f"{group} get", absent_get)
            check(counts(bootstrap) == (0, 0, 0), f"probes wrote rows {counts(bootstrap)}")

            migration = handles["v29_migration_admin"]
            bad = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", bad_parser)
            check(bad["disposition"] == "refused" and bad["reason_code"] == "unsupported_parser_coordinate", f"bad parser {bad}")
            bad = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", bad_surface_model)
            check(bad["disposition"] == "refused" and bad["reason_code"] == "unsupported_surface_model_version", f"bad surface model {bad}")
            bad = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", bad_identity)
            check(bad["disposition"] == "refused" and bad["reason_code"] == "malformed_envelope", f"bad identity {bad}")
            bad = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", duplicate_pin)
            check(bad["disposition"] == "refused" and bad["reason_code"] == "malformed_envelope", f"duplicate pin key {bad}")
            check(counts(bootstrap) == (0, 0, 0), f"refused register wrote a pin {counts(bootstrap)}")

            first = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", good_pin)
            check(first["disposition"] == "committed" and first["contract_id"] == CONTRACT_ID, f"register {first}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT registered_at, registered_by, expected_surface_digest, count(*) "
                    "FROM pgagent_wasm.expected_wit_contracts GROUP BY 1, 2, 3"
                )
                registered_at, registered_by, stored_surface, pin_count = cursor.fetchone()
            check(pin_count == 1, f"pin count {pin_count}")
            check(registered_by == logins["v29_migration_admin"], f"registered_by {registered_by}")
            check(stored_surface == surface, "stored surface digest")
            replay = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", good_pin)
            check(replay["disposition"] == "replay" and replay["contract_id"] == CONTRACT_ID, f"register replay {replay}")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT registered_at, count(*) FROM pgagent_wasm.expected_wit_contracts GROUP BY 1")
                replay_at, replay_count = cursor.fetchone()
            check(replay_at == registered_at and replay_count == 1, "replay changed the pin row")
            conflict = call_function(migration, "SELECT pgagent_wasm.expected_contract_register(%s)", conflict_pin)
            check(
                conflict["disposition"] == "conflict" and conflict["reason_code"] == "expected_contract_mismatch",
                f"register conflict {conflict}",
            )
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT expected_surface_digest, count(*) FROM pgagent_wasm.expected_wit_contracts GROUP BY 1")
                conflict_surface, conflict_count = cursor.fetchone()
            check(conflict_surface == surface and conflict_count == 1, "conflict rewrote the pin")

            loader = handles["v29_loader_admin"]
            admitted = call_function(loader, "SELECT pgagent_wasm.artifact_admit(%s)", good_admit)
            check(admitted["disposition"] == "committed" and admitted["admission_id"] == ADMISSION, f"admit {admitted}")
            get_envelope = dumps({"admission_id": ADMISSION, "v": 1})
            loaded = call_function(loader, "SELECT pgagent_wasm.artifact_admission_get(%s)", get_envelope)
            visible = call_function(handles["v29_readonly"], "SELECT pgagent_wasm.artifact_admission_get(%s)", get_envelope)
            check(loaded == visible, "readonly get differs from the loader get")
            check(loaded["admission_id"] == ADMISSION, f"get id {loaded}")
            check(loaded["artifact_digest"] == ARTIFACT, f"get artifact {loaded['artifact_digest']}")
            check(loaded["section_digests"] == SECTIONS, f"get sections {loaded['section_digests']}")
            check(loaded["admitted_by"] == logins["v29_loader_admin"], f"admitted_by {loaded['admitted_by']}")
            check(loaded["expected_contract_id"] == CONTRACT_ID, "get contract id")
            check(loaded["parser_coordinate"] == PARSER, "get parser")
            check(loaded["profile_id"] == RULES["profile_id"], "get profile")
            check("disposition" not in loaded, "get success invented a disposition")
            check(counts(bootstrap) == (1, 0, 1), f"final counts {counts(bootstrap)}")
            denied(handles["v29_wasm_executor"], "SELECT pgagent_wasm.artifact_admission_get(%s)", "executor get after admit", get_envelope)
            denied(handles["v29_wasm_executor"], "SELECT pgagent_wasm.artifact_admit(%s)", "executor admit after pin", good_admit)
        finally:
            for handle in handles.values():
                handle.close()
            bootstrap.close()
    finally:
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 role audit; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 role audit; cases={CASES}; error={exc}", file=sys.stderr)
        raise
