#!/usr/bin/env python3
"""V29 G5-S4 gate: wasm artifact approval, the second authority, on PostgreSQL 18.4."""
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
FROZEN_CORDIS_TABLES = frozenset({
    "event_allocator",
    "compensation_policies",
    "operator_approvals",
    "scopes",
    "installs",
    "fibers",
    "episodes",
    "runs",
    "contributions",
    "pins",
    "effects",
    "events",
    "requests",
    "session_bindings",
    "successor_readiness",
    "debts",
    "debt_resolutions",
    "operator_reconcile_windows",
})
OPERATOR_APPROVAL_COLUMNS = frozenset({
    "approval_ref",
    "run_id",
    "obligation_id",
    "compensation_policy_id",
    "issued_by",
    "expiry_ms",
    "revoked_at",
    "consumed_boundary_ref",
    "created_at",
})
BINDING_COLUMNS = (
    "admission_id",
    "grant_seq",
    "admission_context_digest",
    "profile_id",
    "schema_id",
    "schema_version",
    "parser_coordinate",
    "surface_model_version",
    "artifact_digest",
    "expected_contract_id",
    "expected_wit_source_digest",
    "abi_coordinate",
    "surface_digest",
    "section_digests",
    "approved_by",
    "approved_at",
)
FORBIDDEN_NEW_COLUMNS = frozenset({
    "receipt",
    "request_key",
    "execution_id",
    "attempt",
    "fence",
    "generation",
    "session_id",
    "run_id",
    "policy_digest",
    "policy_version",
    "expiry",
    "expiry_ms",
})
ALTER_TARGETS = frozenset({
    "pgagent_wasm.expected_wit_contracts",
    "pgagent_wasm.artifact_admissions",
    "pgagent_wasm.artifact_admission_rejections",
    "v29_cordis.wasm_artifact_approvals",
})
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


def admit_one(loader, artifact: bytes, surface: str, resolver_digest: str) -> str:
    info = inspect(artifact)
    admitted = str(admission_id(CONTEXT, info["artifact_digest"], CONTRACT_ID))
    envelope = build_envelope(artifact, surface_digest=surface, resolver_digest=resolver_digest)
    response = call_function(loader, "SELECT pgagent_wasm.artifact_admit(%s)", envelope)
    check(response["disposition"] == "committed" and response["admission_id"] == admitted, f"admit {response}")
    return admitted


def main() -> int:
    global CASES
    CASES = 0
    if sys.argv[1:] != ["--live"]:
        print("usage: test_g5_approval.py --live", file=sys.stderr)
        return 2
    check(COMPONENT_PATH.is_file(), "approval fixtures are present")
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
    base = append_custom_section(COMPONENT_PATH.read_bytes(), "pgagent:component", CANONICAL.encode())
    other = append_custom_section(base, "pgagent:note", b"x")
    info_b = inspect(base)
    info_c = inspect(other)
    check(info_b["artifact_digest"] != info_c["artifact_digest"], "successor artifact differs")
    registry = migrations._load_step_registry(profile="g5")
    step = registry.steps[14]
    guarded = migrations._load_g5_guarded_manifest()
    check(migrations._sha256_text(step.buffer) == guarded["step_sha256"], "step bytes match the guarded manifest")
    check("INSERT INTO v29_cordis.requests" not in step.buffer, "approval step writes the request ledger")
    alters = set(re.findall(r"ALTER TABLE\s+(\S+)", step.buffer, flags=re.IGNORECASE))
    check(alters == ALTER_TARGETS, f"ALTER TABLE targets {alters ^ ALTER_TARGETS}")
    check(6 not in registry.steps, "version 6 is loaded")
    step15 = registry.steps[15]
    check("INSERT INTO v29_cordis.requests" not in step15.buffer, "executor step writes the request ledger")
    check("query_registrations" not in step15.buffer and "step_query_logs" not in step15.buffer, "executor step creates query tables")
    check("artifact_build_attestation_exact_approval_fk" not in step15.buffer, "executor step revives a 0006 approval foreign key")
    check("step_receipts_exact_approval_fk" not in step15.buffer, "executor step revives a 0006 receipt foreign key")

    scratch = ROOT / "v29" / ".scratch" / "g5-executor-wp2"
    scratch.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(scratch, 0o700)
    migrations.SCRATCH_ROOT = scratch
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "g5-approval")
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
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.requests")
                requests_before = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'v29_cordis' AND c.relkind = 'r'"
                )
                cordis_tables = {row[0] for row in cursor.fetchall()}
                cursor.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'v29_cordis' AND table_name = 'operator_approvals'"
                )
                operator_columns = {row[0] for row in cursor.fetchall()}
                cursor.execute(
                    "SELECT table_schema, table_name, column_name FROM information_schema.columns "
                    "WHERE column_name IN ('approval_id', 'approved_by') "
                    "AND table_schema IN ('pgagent_wasm', 'v29_cordis')"
                )
                approval_columns = cursor.fetchall()
                cursor.execute(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = 'v29_cordis' AND table_name = 'wasm_artifact_approvals'"
                )
                new_columns = {row[0] for row in cursor.fetchall()}
            check(
                cordis_tables == FROZEN_CORDIS_TABLES | {"wasm_artifact_approvals", "wasm_build_bindings"},
                f"cordis tables {sorted(cordis_tables)}",
            )
            check(operator_columns == OPERATOR_APPROVAL_COLUMNS, f"operator_approvals columns {operator_columns}")
            approval_set = set(approval_columns)
            approval_id_tables = {(row[0], row[1]) for row in approval_set if row[2] == "approval_id"}
            approved_by_tables = {(row[0], row[1]) for row in approval_set if row[2] == "approved_by"}
            check(
                approval_id_tables == {
                    ("v29_cordis", "installs"),
                    ("v29_cordis", "wasm_artifact_approvals"),
                    ("v29_cordis", "wasm_build_bindings"),
                    ("pgagent_wasm", "artifact_build_attestation"),
                    ("pgagent_wasm", "step_receipts"),
                },
                f"approval_id tables {sorted(approval_id_tables)}",
            )
            check(approved_by_tables == {("v29_cordis", "wasm_artifact_approvals")}, f"approved_by tables {approved_by_tables}")
            check(("pgagent_wasm", "artifact_admissions", "approval_id") not in approval_set, "admission gained approval_id")
            check(("pgagent_wasm", "artifact_admission_rejections", "approval_id") not in approval_set, "rejection gained approval_id")
            check(FORBIDDEN_NEW_COLUMNS.isdisjoint(new_columns), f"second-authority columns {FORBIDDEN_NEW_COLUMNS & new_columns}")
            check("policy_digest" not in new_columns and "expiry" not in new_columns, "policy columns appeared")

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
            registered = call_function(
                migration,
                "SELECT pgagent_wasm.expected_contract_register(%s)",
                pin_envelope(document_digest, surface, wit),
            )
            check(registered["disposition"] == "committed", f"pin register {registered}")
            migration.close()

            admitted_a = admit_one(loader, base, surface, resolver_digest)
            admitted_b = admit_one(loader, other, surface, resolver_digest)
            planted = str(approval_id(admitted_a, 1))
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_cordis.wasm_artifact_approvals ("
                    "approval_id, admission_id, grant_seq, admission_context_digest, profile_id, schema_id, "
                    "schema_version, parser_coordinate, surface_model_version, artifact_digest, expected_contract_id, "
                    "expected_wit_source_digest, abi_coordinate, surface_digest, section_digests, approved_by"
                    ") VALUES (%s, %s, 1, %s, 'v29-wasm-admission-profile-v1', "
                    "'v29-wasm-admission-declaration-v1', 1, %s, 1, %s, %s, %s, %s, %s, %s::jsonb, 'planted')",
                    (
                        planted,
                        admitted_a,
                        CONTEXT,
                        PARSER,
                        "ab" * 32,
                        CONTRACT_ID,
                        wit,
                        CONTRACT_ID,
                        surface,
                        json.dumps(info_b["section_digests"]),
                    ),
                )
            bootstrap.commit()
            conflict = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_a, base, surface),
            )
            check(
                conflict["disposition"] == "conflict" and conflict["reason_code"] == "approval_conflict",
                f"planted conflict {conflict}",
            )
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.wasm_artifact_approvals WHERE admission_id = %s",
                    (admitted_a,),
                )
                check(int(cursor.fetchone()[0]) == 1, "conflict wrote a second approval")

            missing = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(str(uuid.uuid4()), base, surface),
            )
            check(missing["disposition"] == "refused" and missing["reason_code"] == "admission_required", f"unknown admission {missing}")
            rejection_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "v29-wasm-rejection:not-an-admission"))
            rejected = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(rejection_id, base, surface),
            )
            check(rejected["disposition"] == "refused" and rejected["reason_code"] == "admission_required", f"rejection id {rejected}")
            mismatched = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_b, base, surface),
            )
            check(
                mismatched["disposition"] == "refused" and mismatched["reason_code"] == "admission_digest_mismatch",
                f"digest mismatch {mismatched}",
            )
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.wasm_artifact_approvals WHERE admission_id = %s", (admitted_b,))
                check(int(cursor.fetchone()[0]) == 0, "refused approve wrote a row")

            first = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_b, other, surface),
            )
            expected_b = str(approval_id(admitted_b, 1))
            check(first["disposition"] == "committed" and first["approval_id"] == expected_b, f"approve {first}")
            check(first["grant_seq"] == 1, f"grant seq {first}")
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT approved_at FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s", (expected_b,))
                approved_at = cursor.fetchone()[0]
            replay = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_b, other, surface),
            )
            check(replay["disposition"] == "replay" and replay["approval_id"] == expected_b, f"approve replay {replay}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT approved_at, count(*) FROM v29_cordis.wasm_artifact_approvals "
                    "WHERE admission_id = %s GROUP BY 1",
                    (admitted_b,),
                )
                replay_at, replay_count = cursor.fetchone()
            check(replay_at == approved_at and replay_count == 1, "replay changed the approval")
            loaded = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approval_get(%s)",
                dumps({"approval_id": expected_b, "v": 1}),
            )
            check(loaded["state"] == "active" and loaded["approved_by"] == loader_login, f"get {loaded}")
            check(loaded["artifact_digest"] == info_c["artifact_digest"], "bound artifact digest")
            check(loaded["surface_digest"] == surface, "bound surface digest")
            check(loaded["admission_context_digest"] == CONTEXT, "bound context digest")
            check(loaded["expected_contract_id"] == CONTRACT_ID, "bound contract")
            check(loaded["expected_wit_source_digest"] == wit, "bound wit digest")
            check(loaded["abi_coordinate"] == CONTRACT_ID, "bound abi")
            check(loaded["section_digests"] == info_c["section_digests"], "bound section digests")
            check(loaded["parser_coordinate"] == PARSER, "bound parser")
            active = call_function(
                executor,
                "SELECT v29_cordis.wasm_artifact_approval_get(%s)",
                dumps({"admission_id": admitted_b, "v": 1}),
            )
            check(active["approval_id"] == expected_b and active["state"] == "active", f"active get {active}")
            required = require_envelope(
                admitted_b,
                artifact_digest=info_c["artifact_digest"],
                surface_digest=surface,
                admission_context_digest=CONTEXT,
                expected_contract_id=CONTRACT_ID,
                expected_wit_source_digest=wit,
                abi_coordinate=CONTRACT_ID,
                section_digests=info_c["section_digests"],
            )
            verdict = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", required)
            check(verdict["verdict"] == "approved" and verdict["approval_id"] == expected_b, f"require {verdict}")
            tampered = require_envelope(
                admitted_b,
                artifact_digest="cd" * 32,
                surface_digest=surface,
                admission_context_digest=CONTEXT,
                expected_contract_id=CONTRACT_ID,
                expected_wit_source_digest=wit,
                abi_coordinate=CONTRACT_ID,
                section_digests=info_c["section_digests"],
            )
            denied_digest = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", tampered)
            check(
                denied_digest["verdict"] == "denied" and denied_digest["reason_code"] == "artifact_digest_mismatch",
                f"tampered require {denied_digest}",
            )

            second_id = str(approval_id(admitted_b, 2))
            duplicate = expect_failure(
                bootstrap,
                [
                    "INSERT INTO v29_cordis.wasm_artifact_approvals ("
                    "approval_id, admission_id, grant_seq, admission_context_digest, profile_id, schema_id, "
                    "schema_version, parser_coordinate, surface_model_version, artifact_digest, expected_contract_id, "
                    "expected_wit_source_digest, abi_coordinate, surface_digest, section_digests, approved_by) "
                    "SELECT '" + second_id + "', admission_id, 2, admission_context_digest, profile_id, schema_id, "
                    "schema_version, parser_coordinate, surface_model_version, artifact_digest, expected_contract_id, "
                    "expected_wit_source_digest, abi_coordinate, surface_digest, section_digests, approved_by "
                    "FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = '" + expected_b + "'"
                ],
                "second active approval",
            )
            check("23505" in duplicate or "duplicate key" in duplicate.lower(), duplicate)

            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT " + ", ".join(BINDING_COLUMNS) + " FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s",
                    (expected_b,),
                )
                before_revoke = cursor.fetchone()
            bootstrap.rollback()
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", (revoke_envelope(expected_b),))
                revoked = parse_response(cursor.fetchone()[0])
                cursor.execute("SELECT v29_cordis.wasm_artifact_approval_require(%s)", (required,))
                revoked_verdict = parse_response(cursor.fetchone()[0])
            bootstrap.commit()
            check(revoked["disposition"] == "committed" and revoked["approval_id"] == expected_b, f"revoke {revoked}")
            check(revoked_verdict["verdict"] == "denied", f"require in the revoke transaction {revoked_verdict}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT " + ", ".join(BINDING_COLUMNS) + ", state FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s",
                    (expected_b,),
                )
                after_revoke = cursor.fetchone()
            check(after_revoke[:-1] == before_revoke, "revoke rebound an approval column")
            check(after_revoke[-1] == "revoked", f"revoke state {after_revoke[-1]}")
            again = call_function(loader, "SELECT v29_cordis.wasm_artifact_approval_revoke(%s)", revoke_envelope(expected_b))
            check(again["disposition"] == "replay" and again["approval_id"] == expected_b, f"second revoke {again}")

            successor_artifact = append_custom_section(base, "pgagent:mark", b"y")
            info_s = inspect(successor_artifact)
            admitted_s = admit_one(loader, successor_artifact, surface, resolver_digest)
            successor = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_s, successor_artifact, surface),
            )
            expected_s = str(approval_id(admitted_s, 1))
            check(successor["disposition"] == "committed" and successor["approval_id"] == expected_s, f"successor approve {successor}")
            fresh = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approve(%s)",
                approve_envelope(admitted_b, other, surface),
            )
            expected_b2 = str(approval_id(admitted_b, 2))
            check(fresh["disposition"] == "committed" and fresh["approval_id"] == expected_b2, f"reapprove {fresh}")
            superseded = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approval_supersede(%s)",
                supersede_envelope(expected_b2, expected_s),
            )
            check(superseded["disposition"] == "committed", f"supersede {superseded}")
            with bootstrap.cursor() as cursor:
                cursor.execute(
                    "SELECT state, superseded_by::text FROM v29_cordis.wasm_artifact_approvals WHERE approval_id = %s",
                    (expected_b2,),
                )
                state, pointer = cursor.fetchone()
            check(state == "superseded" and pointer == expected_s, f"supersede pointer {state} {pointer}")
            replay_super = call_function(
                loader,
                "SELECT v29_cordis.wasm_artifact_approval_supersede(%s)",
                supersede_envelope(expected_b2, expected_s),
            )
            check(replay_super["disposition"] == "replay", f"supersede replay {replay_super}")
            denied_old = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", required)
            check(denied_old["verdict"] == "denied", f"superseded require {denied_old}")
            successor_require = require_envelope(
                admitted_s,
                artifact_digest=info_s["artifact_digest"],
                surface_digest=surface,
                admission_context_digest=CONTEXT,
                expected_contract_id=CONTRACT_ID,
                expected_wit_source_digest=wit,
                abi_coordinate=CONTRACT_ID,
                section_digests=info_s["section_digests"],
            )
            still = call_function(executor, "SELECT v29_cordis.wasm_artifact_approval_require(%s)", successor_require)
            check(still["verdict"] == "approved" and still["approval_id"] == expected_s, f"successor require {still}")

            frozen = expect_failure(
                bootstrap,
                [
                    "UPDATE v29_cordis.wasm_artifact_approvals SET artifact_digest = '" + ("ef" * 32) + "' "
                    "WHERE approval_id = '" + expected_s + "'"
                ],
                "owner rewrites artifact_digest",
            )
            check("55000" in frozen or "immutable" in frozen.lower(), frozen)
            frozen_surface = expect_failure(
                bootstrap,
                [
                    "UPDATE v29_cordis.wasm_artifact_approvals SET surface_digest = '" + ("11" * 32) + "' "
                    "WHERE approval_id = '" + expected_s + "'"
                ],
                "owner rewrites surface_digest",
            )
            check("55000" in frozen_surface or "immutable" in frozen_surface.lower(), frozen_surface)
            frozen_admission = expect_failure(
                bootstrap,
                [
                    "UPDATE v29_cordis.wasm_artifact_approvals SET admission_id = '" + str(uuid.uuid4()) + "' "
                    "WHERE approval_id = '" + expected_s + "'"
                ],
                "owner rewrites admission_id",
            )
            check("55000" in frozen_admission or "immutable" in frozen_admission.lower(), frozen_admission)
            with bootstrap.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_cordis.requests")
                requests_after = int(cursor.fetchone()[0])
            check(requests_after == requests_before, "approval wrote v29_cordis.requests")
        finally:
            if loader is not None:
                loader.close()
            if executor is not None:
                executor.close()
            bootstrap.close()
    finally:
        cluster.destroy()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), f"cleanup {cluster.cleanup_proof}")
    print(f"[passed] v29 g5 approval; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5 approval; cases={CASES}; error={exc}", file=sys.stderr)
        raise
