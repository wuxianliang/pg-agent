#!/usr/bin/env python3
"""V29 G5-S5 gate: admission verify, require, and the trust-chain matrix on PostgreSQL 18.4."""
from __future__ import annotations

import hashlib
import json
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
    PROFILE_ID,
    SCHEMA_ID,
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
    supersede_envelope,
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
CONTEXT = "3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700"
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


def pin_envelope(document_digest: str, surface: str, wit: str) -> bytes:
    return dumps(
        {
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
    )


def require_for(admitted: str, info: dict, surface: str, wit: str, **overrides: object) -> bytes:
    fields = {
        "artifact_digest": info["artifact_digest"],
        "surface_digest": surface,
        "admission_context_digest": CONTEXT,
        "expected_contract_id": CONTRACT_ID,
        "expected_wit_source_digest": wit,
        "abi_coordinate": CONTRACT_ID,
        "section_digests": info["section_digests"],
    }
    fields.update(overrides)
    return require_envelope(admitted, **fields)


def flip_hex(digest: str) -> str:
    return digest[:-1] + ("0" if digest[-1] != "0" else "1")


def counts(connection) -> tuple[int, int, int]:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admissions")
        admitted = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admission_rejections")
        rejected = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*) FROM v29_cordis.wasm_artifact_approvals")
        approved = int(cursor.fetchone()[0])
    return admitted, rejected, approved


def active_count(connection, admitted: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.wasm_artifact_approvals "
            "WHERE admission_id = %s AND state = 'active'",
            (admitted,),
        )
        return int(cursor.fetchone()[0])


def expect_check(connection, sql: str, params: tuple, label: str) -> str:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute(sql, params)
        connection.rollback()
    except Exception as exc:
        connection.rollback()
        if isinstance(exc, AssertionError):
            raise
        return f"{getattr(exc, 'pgcode', '')} {exc}"
    raise AssertionError(f"{label} succeeded")


def restart_cluster(cluster) -> None:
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


def race(cluster, logins: list[str], sql: str, payload: bytes) -> tuple[list[dict], list[BaseException]]:
    results: list[dict] = []
    errors: list[BaseException] = []
    barrier = threading.Barrier(2)

    def worker(login: str) -> None:
        connection = cluster.connect(login=login)
        try:
            barrier.wait(timeout=30)
            with connection.cursor() as cursor:
                cursor.execute(sql, (payload,))
                results.append(parse_response(cursor.fetchone()[0]))
            connection.commit()
        except BaseException as exc:
            errors.append(exc)
            connection.rollback()
        finally:
            connection.close()

    threads = [threading.Thread(target=worker, args=(login,)) for login in logins]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=60)
    check(all(not thread.is_alive() for thread in threads), "race thread is still running")
    return results, errors


def main() -> int:
    global CASES
    CASES = 0
    if sys.argv[1:] != ["--live"]:
        print("usage: test_g5_trust_chain_matrix.py --live", file=sys.stderr)
        return 2
    check(COMPONENT_PATH.is_file(), "trust-chain fixtures are present")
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
    surface = contract["expected_surface_digest"]
    wit = contract["expected_wit_source_digest"]
    document_digest = hashlib.sha256(CONTRACT_PATH.read_bytes()).hexdigest()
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
    check(admission_context_digest() == CONTEXT, "context digest constant")
    raw = COMPONENT_PATH.read_bytes()
    good = append_custom_section(raw, "pgagent:component", CANONICAL.encode())
    info = inspect(good)
    admitted = str(admission_id(CONTEXT, info["artifact_digest"], CONTRACT_ID))
    registry = migrations._load_step_registry(profile="g5")
    step = registry.steps[14]
    guarded = migrations._load_g5_guarded_manifest()
    check(migrations._sha256_text(step.buffer) == guarded["step_sha256"], "step bytes match the guarded manifest")
    check("BEGIN;" not in step.buffer and "COMMIT;" not in step.buffer, "step owns a transaction delimiter")
    check(6 not in registry.steps, "version 6 is loaded")
    names = {entry["name"] for entry in guarded["functions"]}
    check("pgagent_wasm.artifact_admission_verify" in names, "verify is in the guarded inventory")
    check("pgagent_wasm.admission_exists" in names, "admission_exists is in the guarded inventory")

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-trust")
    loader = None
    executor = None
    try:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        try:
            version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version {version}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(applied == [1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16], f"applied chain {applied}")
            migration_login = "v29a_" + uuid.uuid4().hex[:12]
            loader_login = "v29a_" + uuid.uuid4().hex[:12]
            executor_login = "v29a_" + uuid.uuid4().hex[:12]
            with bootstrap.cursor() as cursor:
                for login, group in (
                    (migration_login, "v29_migration_admin"),
                    (loader_login, "v29_loader_admin"),
                    (executor_login, "v29_wasm_executor"),
                ):
                    cursor.execute(
                        "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB "
                        "NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                    )
                    cursor.execute("GRANT " + group + " TO " + login)
            bootstrap.commit()
            migration = cluster.connect(login=migration_login)
            loader = cluster.connect(login=loader_login)
            executor = cluster.connect(login=executor_login)

            absent = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(good, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(
                absent["disposition"] == "committed" and absent["reason_code"] == "expected_contract_absent",
                f"T14 admit {absent}",
            )
            check("admission_id" not in absent, f"T14 admit returned an admission id {absent}")
            check(counts(bootstrap) == (0, 1, 0), f"T14 wrote an admission {counts(bootstrap)}")
            refused_approval = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted, good, surface),
            )
            check(
                refused_approval["disposition"] == "refused"
                and refused_approval["reason_code"] == "admission_required",
                f"T14 approve {refused_approval}",
            )
            check(counts(bootstrap)[2] == 0, "T14 approve wrote a row")
            registered = call_function(
                migration,
                "SELECT pgagent_wasm.expected_contract_register(%s)",
                pin_envelope(document_digest, surface, wit),
            )
            check(registered["disposition"] == "committed", f"pin register {registered}")
            migration.close()

            first = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(good, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(first["disposition"] == "committed" and first["admission_id"] == admitted, f"admit {first}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT artifact_digest, section_digests::text, admitted_at FROM pgagent_wasm.artifact_admissions "
                    "WHERE admission_id = %s",
                    (admitted,),
                )
                stored_digest, stored_sections, admitted_at = cursor.fetchone()
            loader.close()
            executor.close()
            bootstrap.close()
            loader = None
            executor = None
            restart_cluster(cluster)
            bootstrap = cluster.connect()
            loader = cluster.connect(login=loader_login)
            executor = cluster.connect(login=executor_login)
            replay = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(good, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(replay["disposition"] == "replay" and replay["admission_id"] == admitted, f"T9 replay {replay}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT artifact_digest, section_digests::text, admitted_at, count(*) "
                    "FROM pgagent_wasm.artifact_admissions WHERE admission_id = %s GROUP BY 1, 2, 3",
                    (admitted,),
                )
                again_digest, again_sections, again_at, again_count = cursor.fetchone()
            check(
                again_digest == stored_digest and again_sections == stored_sections and again_at == admitted_at and again_count == 1,
                "T9 restart changed the admission",
            )

            unapproved = require_for(admitted, info, surface, wit)
            denied_unapproved = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", unapproved)
            check(
                denied_unapproved["verdict"] == "denied" and denied_unapproved["reason_code"] == "approval_absent",
                f"T5 require {denied_unapproved}",
            )
            check(active_count(bootstrap, admitted) == 0, "T5 wrote an approval")

            approved = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted, good, surface),
            )
            expected_approval = str(approval_id(admitted, 1))
            check(approved["disposition"] == "committed" and approved["approval_id"] == expected_approval, f"approve {approved}")
            verdict = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", unapproved)
            check(verdict["verdict"] == "approved" and verdict["approval_id"] == expected_approval, f"T1 require {verdict}")
            before_verify = counts(bootstrap)
            verified = call_function(
                executor,
                "SELECT pgagent_wasm.artifact_admission_verify(%s)",
                approve_envelope(admitted, good, surface),
            )
            check(verified["verdict"] == "verified" and verified["admission_id"] == admitted, f"verify {verified}")
            check(counts(bootstrap) == before_verify, "verify wrote a row")
            wrong_bytes = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admission_verify(%s)",
                approve_envelope(admitted, raw, surface),
            )
            check(
                wrong_bytes["verdict"] == "denied" and wrong_bytes["reason_code"] == "admission_digest_mismatch",
                f"verify mismatch {wrong_bytes}",
            )
            wrong_surface = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admission_verify(%s)",
                approve_envelope(admitted, good, flip_hex(surface)),
            )
            check(wrong_surface["verdict"] == "denied", f"verify surface {wrong_surface}")
            check(counts(bootstrap) == before_verify, "denied verify wrote a row")

            before_tamper = counts(bootstrap)
            tampered = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(admitted, info, surface, wit, artifact_digest=flip_hex(info["artifact_digest"])),
            )
            check(
                tampered["verdict"] == "denied" and tampered["reason_code"] == "artifact_digest_mismatch",
                f"T2 require {tampered}",
            )
            check(counts(bootstrap) == before_tamper, "T2 wrote a row")

            left = append_custom_section(good, "pgagent:note", b"x")
            right = append_custom_section(good, "pgagent:mark", b"y")
            info_left = inspect(left)
            info_right = inspect(right)
            check(info_left["artifact_digest"] != info_right["artifact_digest"], "T8 artifacts differ")
            check(info_left["abi_coordinate"] == info_right["abi_coordinate"] == CONTRACT_ID, "T8 abi is shared")
            left_id = str(admission_id(CONTEXT, info_left["artifact_digest"], CONTRACT_ID))
            right_id = str(admission_id(CONTEXT, info_right["artifact_digest"], CONTRACT_ID))
            left_admit = call_function(
                loader, "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(left, surface_digest=surface, resolver_digest=resolver_digest),
            )
            right_admit = call_function(
                loader, "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(right, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(left_admit["admission_id"] == left_id and right_admit["admission_id"] == right_id, "T8 two admissions")
            left_approval = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(left_id, left, surface),
            )
            check(left_approval["disposition"] == "committed", f"T8 approve {left_approval}")
            other = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(right_id, info_right, surface, wit),
            )
            check(other["verdict"] == "denied" and other["reason_code"] == "approval_absent", f"T8 other require {other}")
            same = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(left_id, info_left, surface, wit),
            )
            check(same["verdict"] == "approved", f"T8 approved label {same}")
            check(active_count(bootstrap, right_id) == 0 and active_count(bootstrap, left_id) == 1, "T8 cross approval")

            revoked = call_function(loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(expected_approval))
            check(revoked["disposition"] == "committed", f"revoke {revoked}")
            denied_revoked = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", unapproved)
            check(denied_revoked["verdict"] == "denied" and denied_revoked["reason_code"] == "approval_absent", f"T3 require {denied_revoked}")

            fresh = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(admitted, good, surface),
            )
            fresh_id = str(approval_id(admitted, 2))
            check(fresh["disposition"] == "committed" and fresh["approval_id"] == fresh_id, f"reapprove {fresh}")
            successor_bytes = append_custom_section(good, "pgagent:next", b"z")
            info_next = inspect(successor_bytes)
            next_id = str(admission_id(CONTEXT, info_next["artifact_digest"], CONTRACT_ID))
            next_admit = call_function(
                loader, "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(successor_bytes, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(next_admit["admission_id"] == next_id, f"successor admit {next_admit}")
            next_approval = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(next_id, successor_bytes, surface),
            )
            next_approval_id = str(approval_id(next_id, 1))
            check(next_approval["approval_id"] == next_approval_id, f"successor approve {next_approval}")
            superseded = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approval_supersede(%s)",
                supersede_envelope(fresh_id, next_approval_id),
            )
            check(superseded["disposition"] == "committed", f"supersede {superseded}")
            denied_old = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", unapproved)
            check(denied_old["verdict"] == "denied" and denied_old["reason_code"] == "approval_absent", f"T4 require {denied_old}")
            still = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(next_id, info_next, surface, wit),
            )
            check(still["verdict"] == "approved" and still["approval_id"] == next_approval_id, f"T4 successor {still}")

            rejected = call_function(
                loader,
                "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(raw, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(rejected["disposition"] == "committed" and "rejection_id" in rejected, f"T6 rejection {rejected}")
            check("admission_id" not in rejected, "T6 rejection carried an admission id")
            denied_rejected = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(rejected["rejection_id"], info, surface, wit),
            )
            check(
                denied_rejected["verdict"] == "denied" and denied_rejected["reason_code"] == "admission_absent",
                f"T6 require {denied_rejected}",
            )

            mutated_parser = PARSER + "-mutated"
            mutated_context = admission_context_digest(parser_coordinate=mutated_parser)
            check(mutated_context != CONTEXT, "mutated parser changes the context digest")
            frozen = expect_check(
                bootstrap,
                "UPDATE pgagent_wasm.artifact_admissions SET parser_coordinate = %s WHERE admission_id = %s",
                (mutated_parser, next_id),
                "T7 owner parser update",
            )
            check("55000" in frozen, frozen)
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT parser_coordinate FROM pgagent_wasm.artifact_admissions WHERE admission_id = %s",
                    (next_id,),
                )
                check(cursor.fetchone()[0] == PARSER, "T7 stored a mutated parser")
            profile_refusal = expect_check(
                bootstrap,
                "INSERT INTO pgagent_wasm.artifact_admissions ("
                "admission_id, admission_context_digest, profile_id, schema_id, schema_version, parser_coordinate, "
                "surface_model_version, artifact_digest, expected_contract_id, expected_wit_source_digest, abi_coordinate, "
                "component_package, component_version, component_world, surface_digest, section_digests, "
                "resolver_coordinate, resolver_digest, admitted_by) VALUES ("
                "%s, %s, %s, %s, 1, %s, 1, %s, %s, %s, %s, 'pgagent:fiber-core', '1.0.0', 'fiber', %s, %s::jsonb, %s, %s, 'owner')",
                (
                    str(admission_id(mutated_context, info_next["artifact_digest"], CONTRACT_ID)),
                    mutated_context,
                    PROFILE_ID,
                    SCHEMA_ID,
                    mutated_parser,
                    info_next["artifact_digest"],
                    CONTRACT_ID,
                    wit,
                    CONTRACT_ID,
                    surface,
                    json.dumps(info_next["section_digests"]),
                    mutated_parser,
                    resolver_digest,
                ),
                "T7 mutated parser insert",
            )
            check("23514" in profile_refusal and "artifact_admissions_profile" in profile_refusal, profile_refusal)
            stays = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(next_id, info_next, surface, wit),
            )
            check(stays["verdict"] == "approved", f"T7 stored row {stays}")
            denied_context = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_require(%s)",
                require_for(next_id, info_next, surface, wit, admission_context_digest=mutated_context),
            )
            check(
                denied_context["verdict"] == "denied" and denied_context["reason_code"] == "admission_digest_mismatch",
                f"T7 mutated context require {denied_context}",
            )

            context_refusal = expect_check(
                bootstrap,
                "INSERT INTO pgagent_wasm.artifact_admissions ("
                "admission_id, admission_context_digest, profile_id, schema_id, schema_version, parser_coordinate, "
                "surface_model_version, artifact_digest, expected_contract_id, expected_wit_source_digest, abi_coordinate, "
                "component_package, component_version, component_world, surface_digest, section_digests, "
                "resolver_coordinate, resolver_digest, admitted_by) VALUES ("
                "%s, %s, %s, %s, 1, %s, 1, %s, %s, %s, %s, 'pgagent:fiber-core', '1.0.0', 'fiber', %s, %s::jsonb, %s, %s, 'owner')",
                (
                    str(admission_id(mutated_context, "ab" * 32, CONTRACT_ID)),
                    mutated_context,
                    PROFILE_ID,
                    SCHEMA_ID,
                    PARSER,
                    "ab" * 32,
                    CONTRACT_ID,
                    wit,
                    CONTRACT_ID,
                    surface,
                    json.dumps(info["section_digests"]),
                    PARSER,
                    resolver_digest,
                ),
                "T13 admission context insert",
            )
            check("23514" in context_refusal and "artifact_admissions_context" in context_refusal, context_refusal)
            orphan = str(uuid.uuid4())
            approval_refusal = expect_check(
                bootstrap,
                "INSERT INTO v29_cordis.wasm_artifact_approvals ("
                "approval_id, admission_id, grant_seq, admission_context_digest, profile_id, schema_id, schema_version, "
                "parser_coordinate, surface_model_version, artifact_digest, expected_contract_id, expected_wit_source_digest, "
                "abi_coordinate, surface_digest, section_digests, approved_by) VALUES ("
                "%s, %s, 1, %s, %s, %s, 1, %s, 1, %s, %s, %s, %s, %s, %s::jsonb, 'owner')",
                (
                    str(approval_id(orphan, 1)),
                    orphan,
                    mutated_context,
                    PROFILE_ID,
                    SCHEMA_ID,
                    PARSER,
                    info["artifact_digest"],
                    CONTRACT_ID,
                    wit,
                    CONTRACT_ID,
                    surface,
                    json.dumps(info["section_digests"]),
                ),
                "T13 approval context insert",
            )
            check("23514" in approval_refusal and "wasm_artifact_approvals_context" in approval_refusal, approval_refusal)

            race_bytes = append_custom_section(good, "pgagent:race", b"r")
            race_info = inspect(race_bytes)
            race_id = str(admission_id(CONTEXT, race_info["artifact_digest"], CONTRACT_ID))
            race_payload = build_envelope(race_bytes, surface_digest=surface, resolver_digest=resolver_digest)
            admitted_race, admit_errors = race(
                cluster,
                [loader_login, loader_login],
                "SELECT pgagent_wasm.artifact_admit(%s)",
                race_payload,
            )
            check(admit_errors == [], f"T10 errors {admit_errors}")
            check(sorted(item["disposition"] for item in admitted_race) == ["committed", "replay"], f"T10 dispositions {admitted_race}")
            check({item["admission_id"] for item in admitted_race} == {race_id}, f"T10 ids {admitted_race}")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pgagent_wasm.artifact_admissions WHERE admission_id = %s", (race_id,))
                check(int(cursor.fetchone()[0]) == 1, "T10 wrote two rows")

            approve_payload = approve_envelope(race_id, race_bytes, surface)
            approved_race, approve_errors = race(
                cluster,
                [loader_login, loader_login],
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_payload,
            )
            check(approve_errors == [], f"T11 errors {approve_errors}")
            check(sorted(item["disposition"] for item in approved_race) == ["committed", "replay"], f"T11 dispositions {approved_race}")
            check(active_count(bootstrap, race_id) == 1, "T11 left two active approvals")

            order_bytes = append_custom_section(good, "pgagent:order", b"o")
            order_info = inspect(order_bytes)
            order_id = str(admission_id(CONTEXT, order_info["artifact_digest"], CONTRACT_ID))
            order_admit = call_function(
                loader, "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(order_bytes, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(order_admit["admission_id"] == order_id, f"order admit {order_admit}")
            order_approved = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(order_id, order_bytes, surface),
            )
            order_approval = str(approval_id(order_id, 1))
            check(order_approved["approval_id"] == order_approval, f"order approve {order_approved}")
            order_revoked = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(order_approval),
            )
            check(order_revoked["disposition"] == "committed", f"T12 revoke first {order_revoked}")
            order_again = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(order_id, order_bytes, surface),
            )
            check(
                order_again["disposition"] == "committed" and order_again["grant_seq"] == 2,
                f"T12 approve after revoke {order_again}",
            )
            check(active_count(bootstrap, order_id) == 1, "T12 revoke-then-approve lost the fresh row")

            quiet_bytes = append_custom_section(good, "pgagent:quiet", b"q")
            quiet_info = inspect(quiet_bytes)
            quiet_id = str(admission_id(CONTEXT, quiet_info["artifact_digest"], CONTRACT_ID))
            quiet_admit = call_function(
                loader, "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(quiet_bytes, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(quiet_admit["admission_id"] == quiet_id, f"quiet admit {quiet_admit}")
            quiet_approved = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(quiet_id, quiet_bytes, surface),
            )
            quiet_approval = str(approval_id(quiet_id, 1))
            check(quiet_approved["approval_id"] == quiet_approval, f"quiet approve {quiet_approved}")
            quiet_revoked = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(quiet_approval),
            )
            check(quiet_revoked["disposition"] == "committed", f"T12 approve then revoke {quiet_revoked}")
            check(active_count(bootstrap, quiet_id) == 0, "T12 approve-then-revoke left an active row")

            overlap_bytes = append_custom_section(good, "pgagent:overlap", b"p")
            overlap_info = inspect(overlap_bytes)
            overlap_id = str(admission_id(CONTEXT, overlap_info["artifact_digest"], CONTRACT_ID))
            overlap_admit = call_function(
                loader, "SELECT pgagent_wasm.artifact_admit(%s)",
                build_envelope(overlap_bytes, surface_digest=surface, resolver_digest=resolver_digest),
            )
            check(overlap_admit["admission_id"] == overlap_id, f"overlap admit {overlap_admit}")
            overlap_approved = call_function(
                loader, "SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(overlap_id, overlap_bytes, surface),
            )
            overlap_approval = str(approval_id(overlap_id, 1))
            check(overlap_approved["approval_id"] == overlap_approval, f"overlap approve {overlap_approved}")
            overlap_results: list[dict] = []
            overlap_errors: list[BaseException] = []
            barrier = threading.Barrier(2)

            def overlap_worker(sql: str, payload: bytes) -> None:
                connection = cluster.connect(login=loader_login)
                try:
                    barrier.wait(timeout=30)
                    with connection.cursor() as cursor:
                        cursor.execute(sql, (payload,))
                        overlap_results.append(parse_response(cursor.fetchone()[0]))
                    connection.commit()
                except BaseException as exc:
                    overlap_errors.append(exc)
                    connection.rollback()
                finally:
                    connection.close()

            threads = [
                threading.Thread(
                    target=overlap_worker,
                    args=("SELECT v29_cordis.wasm_artifact_approve(%s)", approve_envelope(overlap_id, overlap_bytes, surface)),
                ),
                threading.Thread(
                    target=overlap_worker,
                    args=("SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(overlap_approval)),
                ),
            ]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=60)
            check(overlap_errors == [], f"T12 overlap errors {overlap_errors}")
            check(len(overlap_results) == 2, f"T12 overlap results {overlap_results}")
            check(active_count(bootstrap, overlap_id) <= 1, "T12 overlap left two active rows")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT state FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s",
                    (overlap_approval,),
                )
                original_state = cursor.fetchone()[0]
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.wasm_artifact_approvals WHERE admission_id = %s",
                    (overlap_id,),
                )
                overlap_rows = int(cursor.fetchone()[0])
            revoke_won = any(item.get("disposition") == "committed" and item.get("approval_id") == overlap_approval for item in overlap_results)
            approve_won = any(item.get("disposition") == "committed" and item.get("grant_seq") == 2 for item in overlap_results)
            if revoke_won:
                check(original_state == "revoked", f"T12 revoke lost the update {original_state}")
            if approve_won:
                check(active_count(bootstrap, overlap_id) == 1 and overlap_rows == 2, "T12 reapprove lost its row")
            check(overlap_rows in (1, 2), f"T12 overlap row count {overlap_rows}")
            check(not (original_state == "active" and approve_won), "T12 approve and the original row both stayed active")
        finally:
            if loader is not None:
                loader.close()
            if executor is not None:
                executor.close()
            bootstrap.close()
    finally:
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 trust chain; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 trust chain; cases={CASES}; error={exc}", file=sys.stderr)
        raise
