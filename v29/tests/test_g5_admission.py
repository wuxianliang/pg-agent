#!/usr/bin/env python3
"""V29 G5-S2 gate: layer-B wasm admission on disposable PostgreSQL 18.4."""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
import sys

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v29/wasm/pgagent_wasm/resolver"))

import resolver_pin  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.wasm.pgagent_wasm.admission import (  # noqa: E402
    CONTRACT_ID,
    AdmissionReject,
    admission_context_digest,
    admission_id,
    append_custom_section,
    build_envelope,
    inspect,
    parse_declaration,
    sha256,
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
CONTEXT = "3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700"
ADMISSION = "f10a5b31-5ab9-5096-b8ac-dc27e7a53f30"
SECTIONS = {
    "capabilities": "71222b17c9d7c1ba8b572b189dfd098a428883370f5b0eeeec0b6c6cb5edcc05",
    "exports": "fc525ab56b6d91ca051d7e5054516a12750bd4f470f3c97dc01ebfb468e10a9c",
    "imports": "ba55afd2af153480f2dfecace19783ed2bb7396b9ae8d24d08be93698ce8a409",
    "pgagent_component": "4d46c3babbfe6e6f67a127ed042f43d6464aa2ff669a6ff0071d3524647ef2bd",
}

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def dumps(document: dict) -> bytes:
    return json.dumps(document, separators=(",", ":"), sort_keys=True, ensure_ascii=False).encode()


def base_document() -> dict:
    return json.loads(CANONICAL)


def parse_response(payload: object) -> dict:
    if isinstance(payload, memoryview):
        payload = payload.tobytes()
    if isinstance(payload, bytes):
        payload = payload.decode()
    document = json.loads(payload)
    if not isinstance(document, dict):
        raise AssertionError(f"admission response is not an object: {document!r}")
    return document


def call_admit(connection, envelope: bytes) -> dict:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pgagent_wasm.artifact_admit(%s)", (envelope,))
        payload = cursor.fetchone()[0]
    connection.commit()
    return parse_response(payload)


def counts(connection) -> tuple[int, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admissions")
        admitted = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admission_rejections")
        rejected = int(cursor.fetchone()[0])
    return admitted, rejected


def rejection_rows(connection, artifact: str, reason: str) -> list[tuple]:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT rejection_id::text, reason_code, artifact_digest "
            "FROM pgagent_wasm.artifact_admission_rejections "
            "WHERE artifact_digest = %s AND reason_code = %s",
            (artifact, reason),
        )
        return list(cursor.fetchall())


def expect_python(component: bytes, reason: str) -> None:
    try:
        inspect(component)
    except AdmissionReject as exc:
        check(exc.reason == reason, f"python {reason} classified {exc.reason}")
        return
    raise AssertionError(f"python accepted a component that must be {reason}")


def build_negatives(base: bytes) -> list[tuple[str, bytes]]:
    canonical = CANONICAL.encode()
    good = append_custom_section(base, "pgagent:component", canonical)
    cases: list[tuple[str, bytes]] = [
        ("missing_component_declaration", base),
        ("missing_component_declaration", append_custom_section(base, "component-type", b"{}")),
        ("duplicate_component_declaration", append_custom_section(good, "pgagent:component", canonical)),
        ("noncanonical_encoding", append_custom_section(base, "pgagent:component", canonical.replace(b"{", b"{ ", 1))),
        ("duplicate_key", append_custom_section(
            base,
            "pgagent:component",
            canonical.replace(
                b'"package":"pgagent:fiber-core"',
                b'"package":"pgagent:fiber-core","package":"pgagent:fiber-core"',
                1,
            ),
        )),
    ]
    ordered = base_document()
    ordered["exports"] = ["b", "a"]
    cases.append(("noncanonical_array_order", append_custom_section(base, "pgagent:component", dumps(ordered))))
    unknown = base_document()
    unknown["zzz"] = "q"
    cases.append(("unknown_field", append_custom_section(base, "pgagent:component", dumps(unknown))))
    version = base_document()
    version["schema_version"] = 2
    cases.append(("schema_version_unsupported", append_custom_section(base, "pgagent:component", dumps(version))))
    profile = base_document()
    profile["profile"] = "v29-other-profile"
    cases.append(("unsupported_profile", append_custom_section(base, "pgagent:component", dumps(profile))))
    identity = base_document()
    identity["component"] = {"package": "pgagent:fiber-core", "version": "1.0.0", "world": "other"}
    cases.append(("invalid_component_identity", append_custom_section(base, "pgagent:component", dumps(identity))))
    cases.append(("binary_size_limit", b"\x00" * 65537))
    cases.append(("declaration_size_limit", append_custom_section(base, "pgagent:component", b"x" * 4097)))
    imports = base_document()
    imports["imports"] = [f"n{i:02d}" for i in range(65)]
    cases.append(("import_count_limit", append_custom_section(base, "pgagent:component", dumps(imports))))
    exports = base_document()
    exports["exports"] = [f"e{i:02d}" for i in range(65)]
    cases.append(("export_count_limit", append_custom_section(base, "pgagent:component", dumps(exports))))
    capabilities = base_document()
    capabilities["capabilities"] = [f"c{i:02d}" for i in range(65)]
    cases.append(("capability_count_limit", append_custom_section(base, "pgagent:component", dumps(capabilities))))
    wide = base_document()
    wide["exports"] = ["a" * 257]
    cases.append(("string_size_limit", append_custom_section(base, "pgagent:component", dumps(wide))))
    nonempty = base_document()
    nonempty["capabilities"] = ["net"]
    cases.append(("capabilities_not_empty", append_custom_section(base, "pgagent:component", dumps(nonempty))))
    imported = base_document()
    imported["imports"] = ["host"]
    cases.append(("imports_mismatch", append_custom_section(base, "pgagent:component", dumps(imported))))
    exported = base_document()
    exported["exports"] = ["other"]
    cases.append(("exports_mismatch", append_custom_section(base, "pgagent:component", dumps(exported))))
    return cases


def reject_once(connection, bootstrap, envelope: bytes, component: bytes, reason: str) -> None:
    artifact = sha256(component)
    before = counts(bootstrap)
    first = call_admit(connection, envelope)
    check(first.get("disposition") == "committed", f"{reason} disposition {first}")
    check(first.get("reason_code") == reason, f"{reason} reason {first}")
    check("admission_id" not in first, f"{reason} disclosed an admission id {first}")
    check("rejection_id" in first, f"{reason} omitted rejection_id {first}")
    rows = rejection_rows(bootstrap, artifact, reason)
    check(len(rows) == 1, f"{reason} row count {rows}")
    check(rows[0][0] == first["rejection_id"], f"{reason} id drift {rows} {first}")
    check(rows[0][2] == artifact, f"{reason} artifact evidence drift")
    with bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pgagent_wasm.artifact_admissions WHERE artifact_digest = %s",
            (artifact,),
        )
        admitted = int(cursor.fetchone()[0])
    check(admitted == 0, f"{reason} wrote an admission row")
    second = call_admit(connection, envelope)
    check(second.get("disposition") == "replay", f"{reason} replay disposition {second}")
    check(second.get("rejection_id") == first["rejection_id"], f"{reason} replay id changed")
    check("admission_id" not in second, f"{reason} replay disclosed an admission id")
    check(len(rejection_rows(bootstrap, artifact, reason)) == 1, f"{reason} replay inserted another row")
    check(counts(bootstrap)[0] == before[0], f"{reason} changed admission count")


def expect_failure(connection, statements: list[str], label: str) -> str:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            for statement in statements:
                cursor.execute(statement)
        connection.rollback()
    except Exception as exc:
        connection.rollback()
        if isinstance(exc, AssertionError):
            raise
        return str(exc)
    raise AssertionError(f"{label} succeeded")


def main() -> int:
    global CASES
    CASES = 0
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
    check(contract["expected_wit_source_digest"] == "88347c0fd803bad0fbf0e07a64d70850905af5e590fac377048aec1d3b5d7bfc", "wit source digest pin")
    check(contract["expected_surface_digest"] == "b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334", "surface digest pin")
    check(contract["parser_coordinate"] == PARSER, "contract parser coordinate")
    rc, resolved, _ = resolver_pin.resolve(
        resolver_path,
        COMPONENT_PATH,
        CONTRACT_WIT_PATH,
        "fiber",
        mode="surface",
        embedded="ignore",
    )
    check(rc == 0 and resolved is not None and resolved.get("status") == "ok", "pinned resolver resolves fixture")
    check(resolved.get("surface_digest") == contract["expected_surface_digest"], "pinned resolver surface matches contract")
    check(resolved.get("expected_surface_match") is True, "pinned resolver expected/actual match")
    document_digest = hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest()
    manifest = json.loads((PACKAGE / "expected_contract_manifest.json").read_text())
    check(manifest["contracts"][0]["files"]["contract.json"] == document_digest, "contract.json digest")
    base = COMPONENT_PATH.read_bytes()
    good = append_custom_section(base, "pgagent:component", CANONICAL.encode())
    info = inspect(good)
    check(info["artifact_digest"] == ARTIFACT, "oracle artifact digest")
    check(admission_context_digest() == CONTEXT, "oracle context digest")
    check(str(admission_id(CONTEXT, ARTIFACT, CONTRACT_ID)) == ADMISSION, "oracle admission id")
    check(info["section_digests"] == SECTIONS, "oracle section digests")
    check(parse_declaration(CANONICAL.encode())[1] == CANONICAL, "canonical declaration text")
    negatives = build_negatives(base)
    check(len(negatives) == 19, f"negative fixture count {len(negatives)}")
    seen_missing = 0
    for reason, component in negatives:
        expect_python(component, reason)
        if reason == "missing_component_declaration":
            seen_missing += 1
    check(seen_missing == 2, "missing declaration covers the bare carrier and component-type")
    registry = migrations._load_step_registry(profile="g5")
    step = registry.steps[14]
    guarded = migrations._load_g5_guarded_manifest()
    check(migrations._sha256_text(step.buffer) == guarded["step_sha256"], "step bytes match the guarded manifest")
    observed = sorted(migrations._scan_g5_guarded_step_functions(step.buffer))
    declared = sorted((str(entry["name"]).lower(), str(entry["signature"]).lower()) for entry in guarded["functions"])
    check(observed == declared, "manifest function inventory matches the step")
    check(14 in registry.steps and 15 in registry.steps and 6 not in registry.steps, "g5 loads versions 14 and 15 and not version 6")

    surface = contract["expected_surface_digest"]
    resolver_digest = hashlib.sha256(resolver_path.read_bytes()).hexdigest()
    check(resolver_digest == resolver_manifest["binary"]["sha256"], "resolver binary digest matches manifest")
    good_envelope = build_envelope(good, surface_digest=surface, resolver_digest=resolver_digest)

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-admission")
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
                    "SELECT c.relname, r.rolname FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "JOIN pg_roles r ON r.oid = c.relowner "
                    "WHERE n.nspname = 'pgagent_wasm' AND c.relkind = 'r' ORDER BY 1"
                )
                tables = cursor.fetchall()
                cursor.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'pgagent_wasm' AND table_name = 'artifact_admission_rejections' "
                    "AND column_name IN ('surface_digest', 'section_digests', 'admission_id')"
                )
                forbidden = cursor.fetchall()
                cursor.execute("SELECT pgagent_wasm.uuid5_url(%s)::text", ("v29-wasm-admission:abc",))
                sql_uuid = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT pgagent_wasm.admission_context_digest(%s, %s, 1, %s, 1)",
                    ("v29-wasm-admission-profile-v1", "v29-wasm-admission-declaration-v1", PARSER),
                )
                sql_context = cursor.fetchone()[0]
                cursor.execute("SELECT pgagent_wasm.canonical_json(%s::jsonb)", (CANONICAL,))
                sql_canonical = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT pgagent_wasm.classify_declaration(%s)",
                    (CANONICAL.encode(),),
                )
                sql_class = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT pgagent_wasm.declaration_has_duplicate_key(%s)",
                    ('{"package":"pgagent:fiber-core","package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"}',),
                )
                duplicate = cursor.fetchone()[0]
            check(tables == [
                ("artifact", "v29_wasm_extension_owner"),
                ("artifact_admission_rejections", "v29_wasm_extension_owner"),
                ("artifact_admissions", "v29_wasm_extension_owner"),
                ("artifact_build", "v29_wasm_extension_owner"),
                ("artifact_build_attestation", "v29_wasm_extension_owner"),
                ("expected_wit_contracts", "v29_wasm_extension_owner"),
                ("step_receipts", "v29_wasm_extension_owner"),
            ], f"wasm tables {tables}")
            check(forbidden == [], f"rejection table exposes admission facts {forbidden}")
            check(sql_uuid == str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-wasm-admission:abc")), f"uuid5 {sql_uuid}")
            check(sql_context == CONTEXT, f"sql context digest {sql_context}")
            check(sql_canonical == CANONICAL, f"sql canonical declaration {sql_canonical!r}")
            check(sql_class is None, f"good declaration classified {sql_class}")
            check(duplicate is True, "duplicate component key detected")

            login = "v29a_" + uuid.uuid4().hex[:12]
            check(login.startswith("v29a_"), "loader login shape")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                    "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                )
                cursor.execute("GRANT v29_loader_admin TO " + login)
            bootstrap.commit()
            loader = cluster.connect(login=login)
            try:
                with loader.cursor() as cursor:
                    cursor.execute("SELECT session_user")
                    check(cursor.fetchone()[0] == login, "loader session_user")
                refused = call_admit(loader, b"{}")
                check(refused["disposition"] == "refused" and refused["reason_code"] == "malformed_envelope", f"malformed {refused}")
                check("admission_id" not in refused and "rejection_id" not in refused, "malformed wrote an id")
                check(counts(bootstrap) == (0, 0), "malformed wrote a row")
                not_component = build_envelope(b"not-a-component", surface_digest=surface, resolver_digest=resolver_digest)
                refused = call_admit(loader, not_component)
                check(refused["disposition"] == "refused" and refused["reason_code"] == "not_a_component", f"not a component {refused}")
                check(counts(bootstrap) == (0, 0), "not-a-component wrote a row")
                mismatched = build_envelope(
                    good, artifact_digest="0" * 64, surface_digest=surface, resolver_digest=resolver_digest
                )
                refused = call_admit(loader, mismatched)
                check(
                    refused["disposition"] == "refused" and refused["reason_code"] == "artifact_digest_mismatch",
                    f"digest mismatch {refused}",
                )
                check(counts(bootstrap) == (0, 0), "digest mismatch wrote a row")

                for reason, component in negatives:
                    envelope = build_envelope(component, surface_digest=surface, resolver_digest=resolver_digest)
                    reject_once(loader, bootstrap, envelope, component, reason)

                bad_resolver = build_envelope(
                    good, surface_digest=surface, resolver_digest=resolver_digest, resolver_coordinate="not-the-singleton"
                )
                reject_once(loader, bootstrap, bad_resolver, good, "resolver_coordinate_unsupported")
                absent = call_admit(loader, good_envelope)
                check(absent["disposition"] == "committed" and absent["reason_code"] == "expected_contract_absent", f"absent pin {absent}")
                check("admission_id" not in absent, "absent pin disclosed an admission")
                check(counts(bootstrap) == (0, len(negatives) + 2), f"pre-pin counts {counts(bootstrap)}")

                with bootstrap.cursor() as cursor:
                    cursor.execute(
                        "INSERT INTO pgagent_wasm.expected_wit_contracts ("
                        "contract_id, expected_wit_source_digest, expected_surface_digest, parser_coordinate, "
                        "surface_model_version, package, version, world, contract_document_digest, registered_by"
                        ") VALUES (%s, %s, %s, %s, 1, %s, %s, %s, %s, session_user::text)",
                        (
                            CONTRACT_ID,
                            contract["expected_wit_source_digest"],
                            surface,
                            PARSER,
                            "pgagent:fiber-core",
                            "1.0.0",
                            "fiber",
                            document_digest,
                        ),
                    )
                bootstrap.commit()

                first = call_admit(loader, good_envelope)
                check(first["disposition"] == "committed", f"admit disposition {first}")
                check(first["admission_id"] == ADMISSION, f"admit id {first}")
                check("reason_code" not in first and "rejection_id" not in first, f"admit disclosed a rejection {first}")
                with bootstrap.cursor() as cursor:
                    cursor.execute(
                        "SELECT admission_id::text, artifact_digest, admitted_by, section_digests, "
                        "surface_digest, resolver_digest, expected_wit_source_digest, abi_coordinate, admitted_at "
                        "FROM pgagent_wasm.artifact_admissions"
                    )
                    row = cursor.fetchone()
                sections = row[3]
                if isinstance(sections, str):
                    sections = json.loads(sections)
                check(row[0] == ADMISSION, "stored admission id")
                check(row[1] == ARTIFACT, "stored artifact digest")
                check(row[2] == login, f"admitted_by {row[2]}")
                check(sections == SECTIONS, f"stored section digests {sections}")
                check(row[4] == surface, "stored surface digest")
                check(row[5] == resolver_digest, "stored resolver digest")
                check(row[6] == contract["expected_wit_source_digest"], "stored wit digest")
                check(row[7] == CONTRACT_ID, "stored abi")
                admitted_at = row[8]
                check(counts(bootstrap)[0] == 1, "one admission row")
                replay = call_admit(loader, good_envelope)
                check(replay["disposition"] == "replay" and replay["admission_id"] == ADMISSION, f"replay {replay}")
                with bootstrap.cursor() as cursor:
                    cursor.execute("SELECT count(*), min(admitted_at) FROM pgagent_wasm.artifact_admissions")
                    replay_count, replay_at = cursor.fetchone()
                check(int(replay_count) == 1 and replay_at == admitted_at, "replay changed the admission row")

                wrong_surface = build_envelope(good, surface_digest="f" * 64, resolver_digest=resolver_digest)
                surface_result = call_admit(loader, wrong_surface)
                check(
                    surface_result["disposition"] == "committed"
                    and surface_result["reason_code"] == "expected_contract_mismatch"
                    and "admission_id" not in surface_result,
                    f"surface mismatch {surface_result}",
                )
                check(counts(bootstrap)[0] == 1, "surface mismatch wrote a second admission")

                for table, column in (
                    ("artifact_admissions", "admitted_by"),
                    ("artifact_admission_rejections", "rejected_by"),
                ):
                    for verb in ("UPDATE", "DELETE", "TRUNCATE"):
                        if verb == "UPDATE":
                            statement = f"UPDATE pgagent_wasm.{table} SET {column} = {column}"
                        elif verb == "DELETE":
                            statement = f"DELETE FROM pgagent_wasm.{table}"
                        else:
                            statement = f"TRUNCATE pgagent_wasm.{table}"
                        error = expect_failure(
                            bootstrap,
                            ["SET ROLE v29_wasm_extension_owner", statement],
                            f"owner {verb} {table}",
                        )
                        if verb == "TRUNCATE" and table == "artifact_admissions":
                            check(
                                "cannot truncate a table referenced in a foreign key constraint" in error
                                and 'Table "artifact" references "artifact_admissions"' in error,
                                f"owner {verb} {table}: {error}",
                            )
                            cascade = expect_failure(
                                bootstrap,
                                [
                                    "SET ROLE v29_wasm_extension_owner",
                                    "TRUNCATE pgagent_wasm.artifact_admissions CASCADE",
                                ],
                                "owner TRUNCATE artifact_admissions cascade",
                            )
                            check(
                                "55000" in cascade or "append-only" in cascade,
                                f"owner TRUNCATE artifact_admissions cascade: {cascade}",
                            )
                        else:
                            check("55000" in error or "append-only" in error, f"owner {verb} {table}: {error}")
                        error = expect_failure(loader, [statement], f"loader {verb} {table}")
                        check(
                            "42501" in error or "55000" in error or "permission denied" in error.lower() or "append-only" in error,
                            f"loader {verb} {table}: {error}",
                        )
                duplicate_error = expect_failure(
                    bootstrap,
                    [
                        "SET ROLE v29_wasm_extension_owner",
                        "INSERT INTO pgagent_wasm.artifact_admissions SELECT * FROM pgagent_wasm.artifact_admissions",
                    ],
                    "owner duplicate determinism key",
                )
                check("23505" in duplicate_error or "duplicate key" in duplicate_error.lower(), duplicate_error)
            finally:
                loader.close()
        finally:
            bootstrap.close()
    finally:
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 admission; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 admission; cases={CASES}; error={exc}", file=sys.stderr)
        raise
