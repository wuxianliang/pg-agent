#!/usr/bin/env python3
"""Scratch-only live tests for the V29 G1 default-ACL forward correction."""
from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import stat
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29 import migrations  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.correction_g1_default_acl import correct_g1_default_acl  # noqa: E402

CASES = 0
OPERATOR = "operator:rp04-forward-correction-test"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def evidence_root(run_id: str) -> Path:
    root = migrations.SCRATCH_ROOT / "forward-correction-tests" / run_id
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(root, 0o700)
    return root


def evidence_dir(root: Path, label: str) -> Path:
    path = root / label
    path.mkdir(mode=0o700)
    os.chmod(path, 0o700)
    return path


def cleanup_evidence_root(root: Path) -> None:
    expected = (migrations.SCRATCH_ROOT / "forward-correction-tests").resolve()
    resolved = root.resolve()
    if resolved.parent == expected and resolved.exists():
        shutil.rmtree(resolved)
    check(not resolved.exists(), "test-created evidence scratch root removed")


def guarded_artifact(function_name: str) -> migrations.ExecutableStep:
    ddl = (
        "CREATE FUNCTION \"v29_cordis\".\"" + function_name + "\"() RETURNS integer LANGUAGE sql "
        "AS $v29_guarded_ddl$ SELECT 1; $v29_guarded_ddl$"
    )
    return migrations.ExecutableStep(7, "0007_test_guarded_function", ddl, hashlib.sha256(ddl.encode("utf-8")).hexdigest(), "test-only guarded artifact")


def check_scratch_server_version(conn) -> None:
    _version, version_num = migrations._check_server_version(conn)
    check(version_num == 180004, "scratch server_version_num is exactly 180004")


def marker_rows(conn):
    with conn.cursor() as cursor:
        rows = migrations._ledger_rows(cursor)
    conn.rollback()
    return rows


def default_observation(conn, inventory):
    with conn.cursor() as cursor:
        value = migrations._read_default_acl_observation(cursor)
    conn.rollback()
    return value


def make_legacy_fixture(conn, registry) -> list[tuple[int, str, str]]:
    check(migrations._apply_registered_steps(conn, registry) == [1, 2, 3, 4, 5], "current steps apply before legacy fixture conversion")
    original = marker_rows(conn)
    check(migrations._classify_g1_acl_lineage(original) == "current", "fixture starts from exact current marker lineage")
    with conn.cursor() as cursor:
        for binding in migrations.DEFAULT_ACL_PROBE_BINDINGS:
            role = migrations._proof_identifier(binding.role, "role")
            schema = migrations._proof_identifier(binding.schema, "schema")
            cursor.execute("ALTER DEFAULT PRIVILEGES FOR ROLE " + role + " GRANT EXECUTE ON FUNCTIONS TO PUBLIC")
            cursor.execute("ALTER DEFAULT PRIVILEGES FOR ROLE " + role + " IN SCHEMA " + schema + " REVOKE ALL ON FUNCTIONS FROM PUBLIC")
        for row in migrations.G1_ACL_LEGACY_TUPLE:
            cursor.execute(
                "UPDATE v29_migrations.schema_migrations SET digest = %s WHERE version = %s AND name = %s",
                (row.digest, row.version, row.name),
            )
    conn.commit()
    legacy = marker_rows(conn)
    check(migrations._classify_g1_acl_lineage(legacy) == "legacy", "fixture rewrites scratch markers to the exact complete legacy tuple")
    inventory = migrations._expected_live_inventory(registry)
    shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
    check(shape["shape"] == "legacy_uncorrected", "fixture live default ACL shape is legacy uncorrected")
    return legacy


def new_legacy_cluster(run_id: str, label: str):
    cluster = migrations.ScratchCluster.create(run_id, label)
    conn = cluster.connect()
    try:
        _version, version_num = migrations._check_server_version(conn)
        check(version_num == 180004, "scratch server_version_num is exactly 180004")
        registry = migrations._load_step_registry()
        legacy_markers = make_legacy_fixture(conn, registry)
        inventory = migrations._expected_live_inventory(registry)
        return cluster, conn, registry, inventory, legacy_markers
    except BaseException:
        try:
            conn.close()
        finally:
            cluster.destroy()
        raise


def snapshot_receipts() -> dict[str, str]:
    root = migrations.SCRATCH_ROOT / "receipts"
    if not root.is_dir():
        return {}
    result = {}
    for path in sorted(root.glob("*.json")):
        if path.is_file() and not path.is_symlink():
            result[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def validate_evidence_file(path: Path, outcome: str) -> dict:
    check(path.is_file() and not path.is_symlink(), "correction evidence is a plain file")
    check(stat.S_IMODE(path.stat().st_mode) == 0o600, "correction evidence mode is exactly 0600")
    check(stat.S_IMODE(path.parent.stat().st_mode) == 0o700, "correction evidence directory mode is exactly 0700")
    raw = path.read_bytes()
    document = json.loads(raw.decode("utf-8"))
    migrations._validate_correction_evidence_document(document)
    check(document["outcome"] == outcome, "correction evidence outcome matches invocation outcome")
    text = raw.decode("utf-8").lower()
    forbidden = ("postgresql://", "postgres://", "host=", "hostaddr", "service=", "password", "authorization", "bearer ", "api_key", "api-key", "sk-", ".s.pgsql", "v29/.scratch", "/users/", "/private/tmp/", "/var/folders/", '"port":', '"dsn":', "socket", "data_path")
    check(not any(token in text for token in forbidden), "correction evidence contains no connection, secret, or raw scratch path token")
    return document


def expect_apply_error(label: str, reason: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationApplyError as exc:
        check(exc.reason == reason, label + " rejects with expected reason " + reason)
        return
    raise AssertionError(label + " did not reject")


def effective_function_privileges(conn, qualified_schema: str, name: str) -> set[tuple[str, str]]:
    with conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT acl.grantee, acl.privilege_type
            FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
            CROSS JOIN LATERAL aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
            WHERE n.nspname=%s AND p.proname=%s
            """,
            (qualified_schema, name),
        )
        rows = {(int(grantee), str(privilege)) for grantee, privilege in cursor.fetchall()}
    conn.rollback()
    return rows


def object_exists(conn, schema: str, name: str, kind: str) -> bool:
    with conn.cursor() as cursor:
        if kind == "function":
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname=%s AND p.proname=%s)", (schema, name))
        else:
            cursor.execute("SELECT EXISTS (SELECT 1 FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname=%s AND c.relname=%s)", (schema, name))
        value = bool(cursor.fetchone()[0])
    conn.rollback()
    return value


def create_cross_schema_fixture(conn, name: str) -> None:
    with conn.cursor() as cursor:
        cursor.execute("CREATE SCHEMA IF NOT EXISTS acl_cross_schema")
        cursor.execute("GRANT CREATE ON SCHEMA acl_cross_schema TO v29_runtime")
        cursor.execute("SET ROLE v29_runtime")
        cursor.execute(f"CREATE FUNCTION acl_cross_schema.\"{name}\"() RETURNS integer LANGUAGE sql AS $x$ SELECT 1; $x$")
        cursor.execute("RESET ROLE")
    conn.commit()


def strict_live_verification(conn, inventory) -> None:
    result = migrations.LiveValidationResult()
    check(migrations._validate_exact_inventory(conn, inventory, result), "corrected legacy exact object/catalog inventory validates")
    conn.rollback()
    acl_result = migrations.LiveValidationResult()
    check(
        migrations._validate_default_acl_revokes(conn, inventory, acl_result, allow_historical_schema_local_rows=True),
        "corrected legacy strict global/default ACL validation passes",
    )
    check(acl_result.stats["default_acl_global_rows_exact"] == 4, "strict validation sees exactly four global function default rows")
    check(acl_result.stats["default_acl_probe_cleanup_absent"] == 8, "strict fixed-name probes have complete rollback cleanup proof")


def test_primary(run_id: str, root: Path) -> None:
    with migrations.ScratchCluster.create(run_id, "primary") as cluster:
        conn = cluster.connect()
        try:
            check_scratch_server_version(conn)
            registry = migrations._load_step_registry()
            inventory = migrations._expected_live_inventory(registry)
            legacy_markers = make_legacy_fixture(conn, registry)
            expect_apply_error("strict runner on complete legacy lineage", "legacy_lineage", lambda: migrations._apply_registered_steps(conn, registry))
            conn.rollback()

            create_cross_schema_fixture(conn, "legacy_cross_function")
            check((0, "EXECUTE") in effective_function_privileges(conn, "acl_cross_schema", "legacy_cross_function"), "legacy cross-schema function receives PUBLIC EXECUTE before correction")
            with conn.cursor() as cursor:
                cursor.execute("DROP FUNCTION acl_cross_schema.legacy_cross_function()")
            conn.commit()

            empty_evidence = evidence_dir(root, "primary-empty")
            expect_apply_error(
                "guard before correction",
                "lineage_not_corrected",
                lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=empty_evidence),
            )
            check(not object_exists(conn, "v29_cordis", "v29_later_guard_probe", "function"), "pre-correction guard rejection happens before DDL execution")

            receipts_before = snapshot_receipts()
            correction_evidence = evidence_dir(root, "primary-correction")
            correlation = str(uuid.uuid4())
            result = correct_g1_default_acl(conn, evidence_dir=correction_evidence, correlation_id=correlation, operator_identity=OPERATOR)
            check(result.outcome == "applied", "exact repairable legacy correction is applied")
            check(result.evidence_path is not None and result.evidence_path.is_file(), "applied correction writes independent evidence")
            check(marker_rows(conn) == legacy_markers, "correction preserves the complete legacy marker tuple exactly")
            check(snapshot_receipts() == receipts_before, "correction leaves pre-existing scratch receipt evidence untouched")
            applied_doc = validate_evidence_file(result.evidence_path, "applied")
            check(applied_doc["lineage_classification"] == "legacy_uncorrected", "applied evidence records pre-correction legacy uncorrected classification")
            check(len(applied_doc["probe_outcomes"]) == 8 and applied_doc["cleanup_proof"]["zero_survivors"] is True, "applied evidence records eight probes and zero survivors")
            check(applied_doc["object_acl_inventory"]["unchanged"] is True, "applied evidence proves object ACL inventory unchanged")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["shape"] == "corrected" and shape["global_function_roles"] == 4, "live corrected shape has exactly four global rows")
            strict_live_verification(conn, inventory)

            repeat_correlation = str(uuid.uuid4())
            repeat = correct_g1_default_acl(conn, evidence_dir=correction_evidence, correlation_id=repeat_correlation, operator_identity=OPERATOR)
            check(repeat.outcome == "verified_already_correct", "repeat correction is verified_already_correct no-op")
            check(repeat.evidence_path != result.evidence_path and repeat.evidence_path is not None, "verify-only rerun writes an independent evidence record")
            validate_evidence_file(repeat.evidence_path, "verified_already_correct")

            create_cross_schema_fixture(conn, "corrected_cross_function")
            check((0, "EXECUTE") not in effective_function_privileges(conn, "acl_cross_schema", "corrected_cross_function"), "corrected global default prevents PUBLIC EXECUTE outside the original schema")
            with conn.cursor() as cursor:
                cursor.execute("SET ROLE v29_runtime")
                cursor.execute("CREATE TABLE acl_cross_schema.corrected_control_table (id integer)")
                cursor.execute("RESET ROLE")
                cursor.execute(
                    """
                    SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
                    CROSS JOIN LATERAL aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) acl
                    WHERE n.nspname='acl_cross_schema' AND c.relname='corrected_control_table' AND acl.grantee=0
                    """
                )
                check(int(cursor.fetchone()[0]) == 0, "cross-schema table control has no PUBLIC table privilege")
            conn.commit()

            expect_apply_error("guard missing owner identity", "owner_identity_invalid", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role=None, function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=correction_evidence))
            expect_apply_error("guard wrong owner identity", "owner_identity_invalid", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_readonly", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=correction_evidence))
            expect_apply_error("guard missing evidence directory contents", "correction_evidence_missing", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=empty_evidence))

            mismatched = evidence_dir(root, "primary-mismatched-evidence")
            bad_doc = dict(applied_doc)
            bad_doc["target_pseudonym"] = "0" * 64
            without = {k: v for k, v in bad_doc.items() if k != "record_digest"}
            bad_doc["record_digest"] = hashlib.sha256(migrations.CORRECTION_RECORD_DOMAIN + b"\x00" + canonical_json_bytes(without)).hexdigest()
            bad_path = mismatched / "mismatched.json"
            bad_path.write_bytes(canonical_json_bytes(bad_doc))
            os.chmod(bad_path, 0o600)
            expect_apply_error("guard mismatched evidence", "correction_evidence_missing", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=mismatched))

            internally_bad_dir = evidence_dir(root, "primary-internally-inconsistent-evidence")
            internally_bad = copy.deepcopy(applied_doc)
            internally_bad["post_default_acl"]["rows"] = []
            without = {k: v for k, v in internally_bad.items() if k != "record_digest"}
            internally_bad["record_digest"] = hashlib.sha256(migrations.CORRECTION_RECORD_DOMAIN + b"\x00" + canonical_json_bytes(without)).hexdigest()
            internally_bad_path = internally_bad_dir / "internally-inconsistent.json"
            internally_bad_path.write_bytes(canonical_json_bytes(internally_bad))
            os.chmod(internally_bad_path, 0o600)
            expect_apply_error("guard internally inconsistent redigested evidence", "correction_evidence_missing", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=internally_bad_dir))
            check(int(conn.get_transaction_status()) == 0, "guard malformed evidence failure leaves the connection idle")

            malformed_enum_dir = evidence_dir(root, "primary-malformed-enum-evidence")
            malformed_enum = copy.deepcopy(applied_doc)
            malformed_enum["outcome"] = []
            without = {k: v for k, v in malformed_enum.items() if k != "record_digest"}
            malformed_enum["record_digest"] = hashlib.sha256(migrations.CORRECTION_RECORD_DOMAIN + b"\x00" + canonical_json_bytes(without)).hexdigest()
            malformed_enum_path = malformed_enum_dir / "0-malformed-enum.json"
            malformed_enum_path.write_bytes(canonical_json_bytes(malformed_enum))
            os.chmod(malformed_enum_path, 0o600)
            expect_apply_error("guard malformed enum evidence", "correction_evidence_missing", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=malformed_enum_dir))
            check(int(conn.get_transaction_status()) == 0, "guard malformed enum failure leaves the connection idle")

            with conn.cursor() as cursor:
                cursor.execute("GRANT EXECUTE ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) TO v29_readonly")
            conn.commit()
            expect_apply_error("guard stale evidence after object ACL drift", "correction_evidence_missing", lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=correction_evidence))
            with conn.cursor() as cursor:
                cursor.execute("REVOKE EXECUTE ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) FROM v29_readonly")
            conn.commit()

            admitted = migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_guard_probe", artifact=guarded_artifact("v29_later_guard_probe"), evidence_dir=correction_evidence)
            check(admitted.admitted and admitted.executed, "guard admits owner-role function DDL after correction with matching evidence")
            check(object_exists(conn, "v29_cordis", "v29_later_guard_probe", "function"), "admitted guarded DDL creates exactly the test function")
            check((0, "EXECUTE") not in effective_function_privileges(conn, "v29_cordis", "v29_later_guard_probe"), "guarded function has no PUBLIC EXECUTE")
            with conn.cursor() as cursor:
                cursor.execute("SELECT pg_get_userbyid(p.proowner) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname='v29_cordis' AND p.proname='v29_later_guard_probe'")
                check(str(cursor.fetchone()[0]) == "v29_cordis_executor", "guarded function owner is the intended owner role")
            conn.rollback()

            collision_correlation = str(uuid.uuid4())
            collision_name = migrations._g1_acl_probe_name(collision_correlation, "function")
            with conn.cursor() as cursor:
                cursor.execute(f"CREATE FUNCTION v29_obs.\"{collision_name}\"() RETURNS integer LANGUAGE sql AS $x$ SELECT 1; $x$")
            conn.commit()
            with conn.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", (migrations.ADVISORY_LOCK_KEY,))
            collision_result = migrations.LiveValidationResult()
            collision_ok = migrations._validate_default_acl_revokes_transaction(
                conn,
                inventory,
                collision_result,
                allow_historical_schema_local_rows=True,
                probe_token=migrations._g1_acl_probe_token(collision_correlation),
                required_shape="legacy_corrected",
            )
            conn.rollback()
            check(not collision_ok, "transaction-bound probe validation fails closed on probe-name collision")
            check(any("preexisting_probe_object" in failure for failure in collision_result.failures), "probe collision failure is recorded")
        finally:
            conn.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "primary scratch cluster completely destroyed")


class InjectionCursor:
    def __init__(self, inner, shared):
        self.inner = inner
        self.shared = shared

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        self.inner.close()
        return False

    def execute(self, sql, params=None):
        if isinstance(sql, str) and sql.startswith("ALTER DEFAULT PRIVILEGES FOR ROLE") and "REVOKE ALL ON FUNCTIONS FROM PUBLIC" in sql:
            self.shared["revokes"] += 1
        elif isinstance(sql, str) and sql.startswith("SAVEPOINT v29sp_exact_") and self.shared["revokes"] >= 4 and not self.shared["injected"]:
            self.shared["injected"] = True
            raise RuntimeError("injected post-correction validation failure")
        return self.inner.execute(sql, params)

    def fetchone(self):
        return self.inner.fetchone()

    def fetchall(self):
        return self.inner.fetchall()


class InjectionConnection:
    def __init__(self, inner):
        self.inner = inner
        self.shared = {"revokes": 0, "injected": False}
        self.autocommit = False

    def cursor(self):
        return InjectionCursor(self.inner.cursor(), self.shared)

    def commit(self):
        return self.inner.commit()

    def rollback(self):
        return self.inner.rollback()

    def get_transaction_status(self):
        return self.inner.get_transaction_status()


class CommitFailConnection:
    def __init__(self, inner):
        self.inner = inner
        self.commit_calls = 0
        self.autocommit = False

    def cursor(self):
        return self.inner.cursor()

    def commit(self):
        self.commit_calls += 1
        raise RuntimeError("simulated lost commit acknowledgement")

    def rollback(self):
        return self.inner.rollback()

    def get_transaction_status(self):
        return self.inner.get_transaction_status()


def test_rollback_and_unknown(run_id: str, root: Path) -> None:
    with migrations.ScratchCluster.create(run_id, "rollback") as cluster:
        conn = cluster.connect()
        try:
            check_scratch_server_version(conn)
            registry = migrations._load_step_registry()
            inventory = migrations._expected_live_inventory(registry)
            make_legacy_fixture(conn, registry)
            evidence = evidence_dir(root, "rollback")
            injected = InjectionConnection(conn)
            result = correct_g1_default_acl(injected, evidence_dir=evidence, correlation_id=str(uuid.uuid4()), operator_identity=OPERATOR)
            check(result.outcome == "failed_rolled_back", "injected post-correction failure reports failed_rolled_back")
            check(injected.shared["injected"] is True, "injected failure point was reached after four correction revokes")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["shape"] == "legacy_uncorrected" and shape["global_function_roles"] == 0, "rollback leaves no partial global default ACL correction")
            validate_evidence_file(result.evidence_path, "failed_rolled_back")

            commit_fail = CommitFailConnection(conn)
            uncertain = correct_g1_default_acl(commit_fail, evidence_dir=evidence, correlation_id=str(uuid.uuid4()), operator_identity=OPERATOR)
            check(uncertain.outcome == "outcome_unknown", "uncertain commit acknowledgement reports outcome_unknown")
            check(commit_fail.commit_calls == 1, "uncertain commit is never blindly replayed inside the invocation")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["shape"] == "legacy_uncorrected", "simulated unacknowledged commit was rolled back and no correction leaked")
            validate_evidence_file(uncertain.evidence_path, "outcome_unknown")
        finally:
            conn.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "rollback scratch cluster completely destroyed")


def test_evidence_failure_regeneration(run_id: str, root: Path) -> None:
    with migrations.ScratchCluster.create(run_id, "evidencefail") as cluster:
        conn = cluster.connect()
        try:
            check_scratch_server_version(conn)
            registry = migrations._load_step_registry()
            inventory = migrations._expected_live_inventory(registry)
            make_legacy_fixture(conn, registry)
            missing_dir = root / "evidence-missing-parent" / "not-created"
            first = correct_g1_default_acl(conn, evidence_dir=missing_dir, correlation_id=str(uuid.uuid4()), operator_identity=OPERATOR)
            check(first.outcome == "correction_committed_evidence_incomplete", "commit success plus evidence write failure reports incomplete evidence outcome")
            check(first.evidence_path is None, "failed evidence publication leaves no evidence path")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["shape"] == "corrected", "committed correction persists after evidence write failure")
            valid_dir = evidence_dir(root, "evidence-regeneration")
            second = correct_g1_default_acl(conn, evidence_dir=valid_dir, correlation_id=str(uuid.uuid4()), operator_identity=OPERATOR)
            check(second.outcome == "verified_already_correct", "verify-only rerun after incomplete evidence observes corrected state")
            validate_evidence_file(second.evidence_path, "verified_already_correct")
        finally:
            conn.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "evidence-failure scratch cluster completely destroyed")


def test_guard_dispatch_and_preflight(run_id: str, root: Path) -> None:
    with migrations.ScratchCluster.create(run_id, "guarddispatch") as cluster:
        conn = cluster.connect()
        try:
            check_scratch_server_version(conn)
            registry = migrations._load_step_registry()
            check(migrations._apply_registered_steps(conn, registry) == [1, 2, 3, 4, 5], "guard dispatch fixture applies exact current steps")
            evidence = evidence_dir(root, "guard-dispatch-empty")
            with conn.cursor() as cursor:
                cursor.execute("GRANT EXECUTE ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) TO v29_readonly")
            conn.commit()
            bad_artifact = guarded_artifact("v29_later_current_probe")
            bad_artifact = migrations.ExecutableStep(bad_artifact.version, bad_artifact.name, bad_artifact.buffer, "0" * 64, bad_artifact.source)
            expect_apply_error(
                "guard artifact digest mismatch",
                "guard_artifact_invalid",
                lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_current_probe", artifact=bad_artifact, evidence_dir=evidence),
            )
            expect_apply_error(
                "guard strict preflight drift",
                "guard_preflight_failed",
                lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_current_probe", artifact=guarded_artifact("v29_later_current_probe"), evidence_dir=evidence),
            )
            check(not object_exists(conn, "v29_cordis", "v29_later_current_probe", "function"), "strict preflight failure rejects before DDL execution")
            with conn.cursor() as cursor:
                cursor.execute("REVOKE EXECUTE ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) FROM v29_readonly")
            conn.commit()

            payloads = (
                "CREATE FUNCTION v29_cordis.v29_future_bad() RETURNS integer LANGUAGE sql AS $x$ SELECT 1; $x$",
                "CREATE OR REPLACE FUNCTION v29_cordis.v29_future_bad() RETURNS integer LANGUAGE sql AS $x$ SELECT 1; $x$",
                "CREATE PROCEDURE v29_cordis.v29_future_bad() LANGUAGE sql AS $x$ SELECT 1; $x$",
                "DO $$ BEGIN END $$",
                "WITH opaque_cte AS (SELECT 1) SELECT 1",
                "CREATE TABLE v29_cordis.v29_future_ctas AS SELECT 1",
            )
            for payload in payloads:
                step = migrations.ExecutableStep(7, "test_future_payload", payload, "0" * 64, "test-only-dispatch-probe")
                future_registry = migrations.StepRegistry(
                    steps={**registry.steps, 7: step},
                    runtime_registrar_present=False,
                    wasm_registrar_present=False,
                )
                expect_apply_error(
                    "post-G1 function or opaque payload dispatch",
                    "unguarded_post_g1_function_ddl",
                    lambda step=step, future_registry=future_registry: migrations._apply_one_step(conn, future_registry, step),
                )
                conn.rollback()
            check(not object_exists(conn, "v29_cordis", "v29_future_bad", "function"), "post-G1 dispatch rejection happens before payload execution")
            check(not migrations._post_g1_payload_requires_guard("CREATE TABLE v29_cordis.v29_future_table (id integer)"), "structured non-function post-G1 table payload is not misclassified as function DDL")
        finally:
            conn.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "guard-dispatch scratch cluster completely destroyed")


def test_negative_matrix(run_id: str, root: Path) -> None:
    with migrations.ScratchCluster.create(run_id, "negatives") as cluster:
        conn = cluster.connect()
        try:
            check_scratch_server_version(conn)
            registry = migrations._load_step_registry()
            inventory = migrations._expected_live_inventory(registry)
            legacy = make_legacy_fixture(conn, registry)
            evidence = evidence_dir(root, "negatives")

            def correction():
                return correct_g1_default_acl(conn, evidence_dir=evidence, correlation_id=str(uuid.uuid4()), operator_identity=OPERATOR)

            def restore_markers():
                with conn.cursor() as cursor:
                    for row in migrations.G1_ACL_LEGACY_TUPLE:
                        cursor.execute("UPDATE v29_migrations.schema_migrations SET digest=%s WHERE version=%s", (row.digest, row.version))
                conn.commit()

            with conn.cursor() as cursor:
                cursor.execute("UPDATE v29_migrations.schema_migrations SET digest=%s WHERE version=1", (migrations.G1_ACL_CURRENT_TUPLE[0].digest,))
            conn.commit()
            mixed = correction()
            check(mixed.outcome == "refused" and mixed.lineage_classification == "mixed", "mixed current/legacy marker lineage refuses closed")
            validate_evidence_file(mixed.evidence_path, "refused")
            expect_apply_error(
                "guard mixed lineage",
                "unknown_or_mixed_lineage",
                lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_negative_probe", artifact=guarded_artifact("v29_later_negative_probe"), evidence_dir=evidence),
            )
            restore_markers()

            with conn.cursor() as cursor:
                cursor.execute("UPDATE v29_migrations.schema_migrations SET digest=%s WHERE version=1", ("f" * 64,))
            conn.commit()
            unknown = correction()
            check(unknown.outcome == "refused" and unknown.lineage_classification == "unknown", "unknown marker digest lineage refuses closed")
            expect_apply_error(
                "guard unknown lineage",
                "unknown_or_mixed_lineage",
                lambda: migrations._execute_guarded_owner_function_ddl(conn, owner_role="v29_cordis_executor", function_name="v29_later_negative_probe", artifact=guarded_artifact("v29_later_negative_probe"), evidence_dir=evidence),
            )
            restore_markers()

            with conn.cursor() as cursor:
                cursor.execute("DELETE FROM v29_migrations.schema_migrations WHERE version=2")
            conn.commit()
            missing = correction()
            check(missing.outcome == "refused" and missing.lineage_classification == "unknown", "missing/non-prefix marker lineage refuses closed")
            with conn.cursor() as cursor:
                row = migrations.G1_ACL_LEGACY_TUPLE[1]
                cursor.execute("INSERT INTO v29_migrations.schema_migrations (version,name,digest) VALUES (%s,%s,%s)", (row.version, row.name, row.digest))
            conn.commit()
            check(marker_rows(conn) == legacy, "negative fixture marker restoration is exact")

            with conn.cursor() as cursor:
                cursor.execute("GRANT EXECUTE ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) TO v29_readonly")
            conn.commit()
            drift = correction()
            check(drift.outcome == "refused", "unexpected explicit object ACL drift refuses correction")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["global_function_roles"] == 0, "object drift refusal performs no default ACL mutation")
            with conn.cursor() as cursor:
                cursor.execute("REVOKE EXECUTE ON FUNCTION v29_cordis.allocate_event_global_seq(bytea) FROM v29_readonly")
            conn.commit()

            with conn.cursor() as cursor:
                cursor.execute("GRANT SELECT (scope_id) ON v29_cordis.scopes TO v29_readonly")
            conn.commit()
            column_drift = correction()
            check(column_drift.outcome == "refused", "explicit column-level object ACL drift refuses correction")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["global_function_roles"] == 0, "column ACL drift refusal performs no default ACL mutation")
            with conn.cursor() as cursor:
                cursor.execute("REVOKE SELECT (scope_id) ON v29_cordis.scopes FROM v29_readonly")
            conn.commit()

            with conn.cursor() as cursor:
                cursor.execute("ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs GRANT EXECUTE ON FUNCTIONS TO PUBLIC")
            conn.commit()
            public = correction()
            check(public.outcome == "refused", "schema-local PUBLIC EXECUTE grant defeats correction and refuses")
            shape = migrations._default_acl_shape_info(default_observation(conn, inventory))
            check(shape["global_function_roles"] == 0, "schema-local PUBLIC negative performs no correction")
            with conn.cursor() as cursor:
                cursor.execute("ALTER DEFAULT PRIVILEGES FOR ROLE v29_runtime IN SCHEMA v29_obs REVOKE ALL ON FUNCTIONS FROM PUBLIC")
            conn.commit()
        finally:
            conn.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "negative scratch cluster completely destroyed")


def test_pure_lineage_classifier() -> None:
    class GuardAclCursor:
        def __init__(self, rows):
            self.rows = rows

        def execute(self, _sql, _params=None):
            return None

        def fetchall(self):
            return list(self.rows)

    owner_positive = [(101, "v29_cordis_executor", 101, "EXECUTE", False, 101)]
    check(migrations._guarded_function_acl_ok(GuardAclCursor(owner_positive), "v29_cordis", "fn", "v29_cordis_executor") is True, "guarded ACL helper accepts exactly the owner EXECUTE entry")
    check(migrations._guarded_function_acl_ok(GuardAclCursor([(101, "v29_cordis_executor", 555, "EXECUTE", False, 101)]), "v29_cordis", "fn", "v29_cordis_executor") is False, "guarded ACL helper rejects a single non-owner EXECUTE grantee")
    check(migrations._guarded_function_acl_ok(GuardAclCursor([(101, "v29_cordis_executor", 101, "EXECUTE", False, 555)]), "v29_cordis", "fn", "v29_cordis_executor") is False, "guarded ACL helper rejects a non-owner grantor")
    check(migrations._guarded_function_acl_ok(GuardAclCursor([(101, "v29_cordis_executor", 0, "EXECUTE", False, 101)]), "v29_cordis", "fn", "v29_cordis_executor") is False, "guarded ACL helper rejects PUBLIC EXECUTE")
    check(migrations._guarded_function_acl_ok(GuardAclCursor([(101, "v29_cordis_executor", 101, "EXECUTE", True, 101)]), "v29_cordis", "fn", "v29_cordis_executor") is False, "guarded ACL helper rejects grant option")

    empty_shape = migrations._default_acl_shape_info({"rows": [], "row_count": 0, "digest": "0" * 64})
    check(empty_shape["shape"] == "legacy_uncorrected", "empty zero-row default ACL catalog is valid legacy uncorrected shape")
    check(empty_shape["global_function_roles"] == 0 and empty_shape["schema_local_function_roles"] == 0, "empty shape reports zero global and schema-local roles")
    current = migrations.G1_ACL_CURRENT_TUPLE
    legacy = migrations.G1_ACL_LEGACY_TUPLE
    check(migrations._classify_g1_acl_lineage(current) == "current", "pure classifier accepts exact ordered current tuple")
    check(migrations._classify_g1_acl_lineage(legacy) == "legacy", "pure classifier accepts exact ordered legacy tuple")
    check(migrations._classify_g1_acl_lineage(legacy[:4]) == "unknown", "pure classifier rejects incomplete tuple")
    check(migrations._classify_g1_acl_lineage((legacy[0], legacy[2], legacy[3], legacy[4])) == "unknown", "pure classifier rejects non-prefix missing tuple")
    mixed = (legacy[0], legacy[1], current[2], legacy[3], legacy[4])
    check(migrations._classify_g1_acl_lineage(mixed) == "mixed", "pure classifier rejects mixed tuple as mixed")
    duplicated = tuple(legacy) + (legacy[0],)
    check(migrations._classify_g1_acl_lineage(duplicated) == "unknown", "pure classifier rejects duplicate identity rows")
    unknown = tuple(migrations.G1AclLineageRow(row.version, row.name, "0" * 64) for row in legacy)
    check(migrations._classify_g1_acl_lineage(unknown) == "unknown", "pure classifier rejects digests outside both tuples")


def main() -> int:
    test_pure_lineage_classifier()
    run_id = "rp04-" + uuid.uuid4().hex
    root = evidence_root(run_id)
    cluster_cleanup_ok = False
    try:
        test_primary(run_id, root)
        test_guard_dispatch_and_preflight(run_id, root)
        test_rollback_and_unknown(run_id, root)
        test_evidence_failure_regeneration(run_id, root)
        test_negative_matrix(run_id, root)
        cluster_cleanup_ok = True
    finally:
        cleanup_evidence_root(root)
    check(cluster_cleanup_ok, "all correction-test scratch clusters reached cleanup assertions")
    print(f"[passed] v29 forward correction tests; cases={CASES}; scratch_cleanup=complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
