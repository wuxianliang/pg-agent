#!/usr/bin/env python3
"""Scoped foundation-v2 c5 final migration-mechanism revalidation harness.

WI2 freezes this corrected harness as an input artifact but does not execute the
final migration mode.  ``--run-c5-final`` is reserved for the separately
orchestrated WI3 single attempt and is scratch-only, offline, fail-closed, and
limited to synthetic disposable PostgreSQL clusters.
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
import shlex
import sys
import uuid
from pathlib import Path
from typing import Any, Mapping

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from v29 import migrations  # noqa: E402
from v29.environment_policy import scrub_process_environment  # noqa: E402
from v29.validation.artifact_keys import sha256_bytes  # noqa: E402
from v29.validation.fv2_core import (  # noqa: E402
    C3_HISTORICAL_FINAL_RUN_IDS,
    C3_STALE_CURRENT_IDENTITIES,
    C4_STALE_CURRENT_IDENTITIES,
    MIGRATION_REVALIDATION_RESULT_DOMAIN,
    PackagingInputError,
    assemble_c5_input_bundle,
    canonical_domain_digest,
    canonical_json_bytes,
    compute_c5_validator_implementation_digest,
)

RUNNER_ID = "fv2-final-migration-mechanism-revalidation-c5-r1"
FIXTURE_MANIFEST_DOMAIN = "v29.foundation-v2.migration-fixture-manifest.v1"
ZERO_DIGEST = "0" * 64
EXPECTED_VERSIONS = [1, 2, 3, 4, 5]

CASE_MATRIX = (
    {"case_id": "MIG-C5-POS-APPLY", "type": "positive", "operation": "apply", "expected": "success exact executable versions 1-5 in dependency order", "durable_write_expectation": "only expected synthetic scratch objects/write receipts"},
    {"case_id": "MIG-C5-POS-REPLAY", "type": "positive", "operation": "replay", "expected": "success replay is idempotent for exact already-applied versions", "durable_write_expectation": "no duplicate object or migration ledger corruption"},
    {"case_id": "MIG-C5-NEG-MISSING-DEPENDENCY", "type": "negative", "operation": "apply with dependency omitted", "expected_refusal": "missing_dependency", "durable_write_expectation": "zero unintended durable partial writes"},
    {"case_id": "MIG-C5-NEG-UNKNOWN-VERSION", "type": "negative", "operation": "target/version higher than known registry", "expected_refusal": "unknown_higher_version", "durable_write_expectation": "zero unintended durable partial writes"},
    {"case_id": "MIG-C5-NEG-DIGEST-MISMATCH", "type": "negative", "operation": "artifact bytes or digest mismatched", "expected_refusal": "digest_mismatch", "durable_write_expectation": "zero unintended durable partial writes"},
    {"case_id": "MIG-C5-NEG-OBJECT-WITHOUT-MARKER", "type": "negative", "operation": "pre-existing object lacks managed marker", "expected_refusal": "object_without_marker", "durable_write_expectation": "zero unintended durable partial writes"},
    {"case_id": "MIG-C5-NEG-MARKER-WITHOUT-OBJECTS", "type": "negative", "operation": "managed marker exists without expected objects", "expected_refusal": "object_missing", "durable_write_expectation": "zero unintended durable partial writes"},
)

FIXTURE_DEFINITIONS = {
    "missing_dependency": {"construction": "harness-local in-memory registry fixture: copy the frozen g1 registry, omit version 1, retain versions 2-5 and their declarations; no central-catalog mutation or registration", "central_catalog_mutation": False},
    "object_without_marker": {"construction": "apply version 1, commit, delete only the version-1 ledger marker, commit, then rerun full apply while durable version-1 objects remain", "central_catalog_mutation": False},
    "unknown_higher_version": {"construction": "apply version 1, then deliberately insert a committed ledger marker at max(migrations.MIGRATION_CATALOG)+1, the first version beyond the current catalog, with zero digest", "central_catalog_mutation": False},
    "digest_mismatch": {"construction": "apply version 1, then deliberately update only its committed ledger digest to a fixed zero digest after proving it differs", "central_catalog_mutation": False},
    "marker_without_objects": {"construction": "apply version 1, then deliberately drop one required version-1 table with CASCADE and commit", "central_catalog_mutation": False},
}


def _canonical(document: Mapping[str, Any]) -> bytes:
    return canonical_json_bytes(document)


def fixture_manifest() -> dict[str, Any]:
    registry = migrations._load_step_registry(profile="g1")
    step_rows = [{"version": version, "step_name": registry.steps[version].name, "digest": registry.steps[version].digest, "source": registry.steps[version].source} for version in sorted(registry.steps)]
    return {"v": 1, "fixture_manifest_id": "fv2-c5-final-migration-fixtures-r1", "runner_id": RUNNER_ID, "synthetic_data_only": True, "central_catalog_mutation": False, "cases": list(CASE_MATRIX), "fixture_definitions": FIXTURE_DEFINITIONS, "executable_versions": step_rows, "forbidden_operations": ["network access or provider access", "managed, persistent, manual, production, or live target access", "reference SQL execution as migration", "version 6 or version 7 target apply", "central-catalog registration of synthetic fixtures", "destructive cleanup of pre-existing objects"]}


def fixture_manifest_digest() -> str:
    return canonical_domain_digest(FIXTURE_MANIFEST_DOMAIN, fixture_manifest())


def harness_source_digest() -> str:
    return sha256_bytes((ROOT / "v29/tests/fv2_final_migration_revalidation_harness.py").read_bytes())


def make_missing_dependency_registry() -> migrations.StepRegistry:
    full = migrations._load_step_registry(profile="g1")
    steps = {version: full.steps[version] for version in (2, 3, 4, 5)}
    declarations = {version: full.declarations[version] for version in (2, 3, 4, 5)}
    return migrations.StepRegistry(steps=steps, runtime_registrar_present=full.runtime_registrar_present, wasm_registrar_present=False, declarations=declarations)


def _ledger_snapshot(connection) -> list[dict[str, Any]]:
    with connection.cursor() as cursor:
        rows = migrations._ledger_rows(cursor)
    connection.rollback()
    return [{"version": version, "name": name, "digest": digest} for version, name, digest in rows]


def _object_snapshot(connection, registry: migrations.StepRegistry) -> dict[str, Any]:
    snapshot: dict[str, Any] = {}
    with connection.cursor() as cursor:
        for version in sorted(registry.steps):
            objects = migrations._object_names(registry.steps[version])
            snapshot[str(version)] = {"objects_present": migrations._objects_present(cursor, objects), "required_objects_missing": migrations._required_objects_missing(cursor, objects)}
    connection.rollback()
    return snapshot


def _state_snapshot(connection, registry: migrations.StepRegistry) -> dict[str, Any]:
    state = {"ledger": _ledger_snapshot(connection), "objects": _object_snapshot(connection, registry)}
    state["digest"] = sha256_bytes(_canonical(state))
    return state


def _safe_sqlstate(exc: BaseException) -> str:
    code = getattr(exc, "pgcode", None) or getattr(getattr(exc, "diag", None), "sqlstate", None)
    return code if isinstance(code, str) and len(code) == 5 and code.isalnum() else "not_available"


def _redacted_first_line(exc: BaseException) -> str:
    line = " ".join(str(exc).splitlines()[0].split()) if str(exc).splitlines() else ""
    lowered = line.lower()
    forbidden = ("host=", "dbname=", "user=", "password=", "postgres://", "postgresql://", "/users/", "/tmp/", "/var/folders/", ".s.pgsql")
    if not line or len(line) > 180 or any(token in lowered for token in forbidden):
        return "redacted"
    return line


def _diagnostic(exc: BaseException, *, phase: str, migration_version: int | None = None, connection: Any = None) -> dict[str, Any]:
    status = "not_available"
    if connection is not None:
        try:
            status = str(connection.get_transaction_status())
        except Exception:
            status = "unavailable"
    return {"exception_class": type(exc).__name__, "sqlstate": _safe_sqlstate(exc), "phase": phase, "migration_version": migration_version, "statement_ordinal": None, "error_first_line": _redacted_first_line(exc), "transaction_status_at_catch": status}


def _invocation_not_invoked(reason: str) -> dict[str, Any]:
    return {"invocation_state": reason, "outcome": "not_invoked", "refusal_class": "not_invoked", "detail_class": "not_invoked", "applied_versions": [], "applied_versions_state": "not_invoked", "diagnostics": []}


def _invoke_apply(connection, registry: migrations.StepRegistry, requested_version: int | None = None, *, phase: str = "apply") -> dict[str, Any]:
    try:
        applied = migrations._apply_registered_steps(connection, registry, requested_version=requested_version)
    except migrations.MigrationApplyError as exc:
        connection.rollback()
        return {"invocation_state": "invoked", "outcome": "refused", "refusal_class": exc.reason, "detail_class": "orchestrator_fail_closed", "applied_versions": [], "applied_versions_state": "not_available_error", "diagnostics": [_diagnostic(exc, phase=phase, migration_version=requested_version, connection=connection)]}
    except Exception as exc:
        connection.rollback()
        return {"invocation_state": "invoked", "outcome": "error", "refusal_class": "unrelated_error", "detail_class": type(exc).__name__, "applied_versions": [], "applied_versions_state": "not_available_error", "diagnostics": [_diagnostic(exc, phase=phase, migration_version=requested_version, connection=connection)]}
    state = "returned_nonempty" if applied else "returned_empty"
    return {"invocation_state": "invoked", "outcome": "success", "refusal_class": "none", "detail_class": "none", "applied_versions": list(applied), "applied_versions_state": state, "diagnostics": []}


def _quote_qualified_name(name: str) -> str:
    parts = name.split(".")
    if len(parts) != 2 or any(not part for part in parts):
        raise migrations.MigrationConfigurationError("fixture object name is not a qualified table name")
    return ".".join('"' + part.replace('"', '""') + '"' for part in parts)


def _first_version_table(registry: migrations.StepRegistry, version: int) -> str:
    tables = migrations._object_names(registry.steps[version])["tables"]
    user_tables = tuple(table for table in tables if table != "v29_migrations.schema_migrations")
    if not user_tables:
        raise migrations.MigrationConfigurationError("fixture cannot identify a required version object")
    return user_tables[0]


def _prepare_negative_fixture(connection, registry: migrations.StepRegistry, case_id: str) -> dict[str, Any]:
    if case_id == "MIG-C5-NEG-MISSING-DEPENDENCY":
        return {"deliberate_fixture_writes": [], "construction": FIXTURE_DEFINITIONS["missing_dependency"]["construction"]}
    first = _invoke_apply(connection, registry, requested_version=1, phase="fixture_setup")
    if first["outcome"] != "success" or first["applied_versions"] != [1]:
        raise migrations.MigrationConfigurationError("negative fixture setup could not apply version 1 exactly")
    writes: list[str] = []
    with connection.cursor() as cursor:
        if case_id == "MIG-C5-NEG-UNKNOWN-VERSION":
            # The unknown-version probe is always the first version beyond the
            # current catalog, so catalog growth cannot turn it into a
            # registered-version probe.
            unknown_version = max(migrations.MIGRATION_CATALOG) + 1
            unknown_name = f"{unknown_version:04d}_unknown"
            cursor.execute("INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (%s, %s, %s)", (unknown_version, unknown_name, ZERO_DIGEST))
            writes.append(f"inserted deliberate unknown version-{unknown_version} ledger marker")
        elif case_id == "MIG-C5-NEG-DIGEST-MISMATCH":
            real_digest = registry.steps[1].digest
            if real_digest == ZERO_DIGEST:
                raise migrations.MigrationConfigurationError("zero fixture digest collides with real step digest")
            cursor.execute("UPDATE v29_migrations.schema_migrations SET digest = %s WHERE version = %s", (ZERO_DIGEST, 1))
            writes.append("updated deliberate version-1 ledger digest mismatch")
        elif case_id == "MIG-C5-NEG-OBJECT-WITHOUT-MARKER":
            cursor.execute("DELETE FROM v29_migrations.schema_migrations WHERE version = %s", (1,))
            if cursor.rowcount != 1:
                raise migrations.MigrationConfigurationError("object_without_marker fixture did not delete exactly one marker")
            writes.append("deleted only the version-1 ledger marker after committed apply")
        elif case_id == "MIG-C5-NEG-MARKER-WITHOUT-OBJECTS":
            table = _first_version_table(registry, 1)
            cursor.execute("DROP TABLE " + _quote_qualified_name(table) + " CASCADE")
            writes.append("dropped one required version-1 table with CASCADE")
        else:
            raise migrations.MigrationConfigurationError("unknown negative fixture case")
    connection.commit()
    return {"deliberate_fixture_writes": writes, "construction": "durable committed fixture mutation before revalidation"}


def _snapshot_difference_count(before: Mapping[str, Any], after: Mapping[str, Any]) -> int:
    count = 0
    before_ledger = {(row["version"], row["name"], row["digest"]) for row in before.get("ledger", [])}
    after_ledger = {(row["version"], row["name"], row["digest"]) for row in after.get("ledger", [])}
    count += len(before_ledger.symmetric_difference(after_ledger))
    before_objects = before.get("objects", {})
    after_objects = after.get("objects", {})
    for version in sorted(set(before_objects) | set(after_objects)):
        b = before_objects.get(version, {})
        a = after_objects.get(version, {})
        if b.get("objects_present") != a.get("objects_present"):
            count += 1
        count += len(set(b.get("required_objects_missing", [])).symmetric_difference(set(a.get("required_objects_missing", []))))
    return count


def _write_measurement(case: Mapping[str, Any], invocation: Mapping[str, Any], baseline: Mapping[str, Any] | None, after: Mapping[str, Any] | None) -> dict[str, Any]:
    if invocation.get("invocation_state") != "invoked" or baseline is None or after is None:
        return {"state": "not_measured", "count": None, "measurement_baseline": "not_available", "measurement_method": "operation not invoked or before/after snapshot incomplete"}
    if case["case_id"] == "MIG-C5-POS-APPLY":
        return {
            "state": "not_measured",
            "count": None,
            "measurement_baseline": "not_applicable_positive_apply",
            "measurement_method": "positive APPLY write attribution is not measured: the current ledger/required-object snapshot cannot distinguish expected first-apply writes from unintended durable writes inside the same invocation; exact state convergence is validated separately and no success/failure-derived count is synthesized",
        }
    measured = _snapshot_difference_count(baseline, after)
    return {"state": "measured", "count": int(measured), "measurement_baseline": "fixture_baseline", "measurement_method": "before/after ledger and required-object snapshot symmetric difference measured from the post-fixture fixture_baseline; deliberate fixture setup writes are excluded"}


def _capture_postgres_log(cluster: migrations.ScratchCluster) -> tuple[dict[str, Any], bytes | None]:
    path = cluster.root / "postgres.log"
    if not path.is_file():
        return {"state": "missing", "sha256": None, "byte_length": 0, "mode": "not_available"}, None
    try:
        data = path.read_bytes()
        mode = oct(path.stat().st_mode & 0o777)
    except OSError:
        return {"state": "unreadable", "sha256": None, "byte_length": 0, "mode": "not_available"}, None
    return {"state": "captured_before_scratch_destruction", "sha256": sha256_bytes(data), "byte_length": len(data), "mode": mode}, data


def _cleanup_cluster(cluster: migrations.ScratchCluster | None) -> tuple[dict[str, Any], bytes | None]:
    if cluster is None:
        return {"pg_ctl_returncode": None, "postmaster_pid_absent": False, "root_removed": False, "destroyed": False, "close_state": "not_created", "destroy_state": "not_created", "postgres_log": {"state": "not_captured", "sha256": None, "byte_length": 0, "mode": "not_available"}}, None
    close_error = None
    destroy_error = None
    try:
        cluster.close()
    except Exception as exc:
        close_error = type(exc).__name__
    log_public, log_bytes = _capture_postgres_log(cluster)
    try:
        destroyed = cluster.destroy()
    except Exception as exc:
        destroy_error = type(exc).__name__
        destroyed = False
    proof = dict(cluster.cleanup_proof)
    proof.update({"destroyed": destroyed, "close_state": "closed" if close_error is None else "error", "close_error_class": close_error or "none", "destroy_state": "destroyed" if destroyed else "error", "destroy_error_class": destroy_error or "none", "postgres_log": log_public})
    return proof, log_bytes


def _empty_snapshot_state() -> dict[str, Any]:
    return {"state": "not_measured", "digest": None, "ledger": [], "objects": {}}


def _snapshot_public(state: Mapping[str, Any] | None) -> dict[str, Any]:
    if state is None:
        return _empty_snapshot_state()
    return {"state": "measured", "digest": state["digest"], "ledger": state["ledger"], "objects": state["objects"]}


def run_case(case: Mapping[str, Any], run_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    cluster: migrations.ScratchCluster | None = None
    lifecycle = {"created": False, "started_target_confirmed": False, "stopped": False, "destroyed": False, "connection_owner_contract": "harness_bare_connection_close_in_finally", "nested_psycopg2_transaction_context": False, "connection_close_state": "not_opened"}
    diagnostics: list[dict[str, Any]] = []
    before = fixture_baseline = after = None
    fixture = {"deliberate_fixture_writes": [], "construction": "none"}
    fixture_setup_state = "not_applicable"
    fixture_setup_error_class = "none"
    invocation = _invocation_not_invoked("not_invoked_harness_error")
    terminal_phase = "preconnection"
    try:
        full_registry = migrations._load_step_registry(profile="g1")
        registry = make_missing_dependency_registry() if case["case_id"] == "MIG-C5-NEG-MISSING-DEPENDENCY" else full_registry
        cluster = migrations.ScratchCluster.create(run_id, case["case_id"].lower().replace("mig-c5-", ""))
        lifecycle["created"] = True
        connection = cluster.connect()
        try:
            version_text, version_num = migrations._check_server_version(connection)
            if version_num != 180004 or not version_text:
                raise migrations.PostgreSQLUnavailable("scratch server version/target class could not be confirmed")
            lifecycle["started_target_confirmed"] = True
            terminal_phase = "fixture_setup"
            before = _state_snapshot(connection, registry)
            if case["type"] == "negative":
                fixture_setup_state = "required"
                try:
                    fixture = _prepare_negative_fixture(connection, registry, str(case["case_id"]))
                    fixture_baseline = _state_snapshot(connection, registry)
                    fixture_setup_state = "success"
                except Exception as exc:
                    fixture_setup_state = "error"
                    fixture_setup_error_class = type(exc).__name__
                    diagnostics.append(_diagnostic(exc, phase="fixture_setup", connection=connection))
                    fixture_baseline = before
                    invocation = _invocation_not_invoked("not_invoked_fixture_setup_error")
            elif case["case_id"] == "MIG-C5-POS-REPLAY":
                fixture_setup_state = "required"
                setup_invocation = _invoke_apply(connection, registry, phase="fixture_setup")
                diagnostics.extend(setup_invocation["diagnostics"])
                if setup_invocation["outcome"] == "success" and setup_invocation["applied_versions"] == EXPECTED_VERSIONS:
                    fixture_setup_state = "success"
                    fixture = {"deliberate_fixture_writes": ["initial positive apply fixture for replay"], "construction": "initial full apply before replay invocation"}
                    fixture_baseline = _state_snapshot(connection, registry)
                    invocation = _invocation_not_invoked("not_invoked_harness_error")
                else:
                    fixture_setup_state = "error"
                    fixture_setup_error_class = setup_invocation["detail_class"]
                    fixture_baseline = before
                    invocation = _invocation_not_invoked("not_invoked_fixture_setup_error")
            else:
                fixture_baseline = before
            if fixture_setup_state in {"not_applicable", "success"}:
                terminal_phase = "replay" if case["case_id"] == "MIG-C5-POS-REPLAY" else "apply"
                invocation = _invoke_apply(connection, registry, phase=terminal_phase)
                diagnostics.extend(invocation["diagnostics"])
            after = _state_snapshot(connection, registry)
        finally:
            try:
                connection.close()
                lifecycle["connection_close_state"] = "closed"
            except Exception as exc:
                lifecycle["connection_close_state"] = "error"
                diagnostics.append(_diagnostic(exc, phase="connection_close"))
    except Exception as exc:
        diagnostics.append(_diagnostic(exc, phase=terminal_phase))
        if invocation.get("invocation_state") == "invoked":
            pass
        elif fixture_setup_state == "required":
            fixture_setup_state = "error"
            fixture_setup_error_class = type(exc).__name__
            invocation = _invocation_not_invoked("not_invoked_fixture_setup_error")
        else:
            invocation = _invocation_not_invoked("not_invoked_harness_error")

    expected_refusal = str(case.get("expected_refusal") or "not_applicable")
    baseline_for_measurement = fixture_baseline if case["type"] == "negative" or case["case_id"] == "MIG-C5-POS-REPLAY" else before
    measurement = _write_measurement(case, invocation, baseline_for_measurement, after)
    if invocation["invocation_state"] != "invoked":
        classification = "fixture_setup_error" if fixture_setup_state == "error" else "harness_error"
    elif case["type"] == "positive":
        classification = "operation_success" if invocation["outcome"] == "success" else "operation_error"
    else:
        if invocation["outcome"] == "refused" and invocation["refusal_class"] == expected_refusal:
            classification = "expected_refusal"
        elif invocation["outcome"] == "success":
            classification = "unexpected_pass"
        else:
            classification = "operation_error"
    state_unchanged = after == fixture_baseline if case["type"] == "negative" and after is not None and fixture_baseline is not None else False
    if case["case_id"] == "MIG-C5-POS-APPLY":
        case_pass = invocation["outcome"] == "success" and invocation["applied_versions"] == EXPECTED_VERSIONS
    elif case["case_id"] == "MIG-C5-POS-REPLAY":
        case_pass = (
            invocation["outcome"] == "success"
            and invocation["applied_versions"] == []
            and after == fixture_baseline
            and measurement.get("state") == "measured"
            and measurement.get("count") == 0
        )
    else:
        case_pass = classification == "expected_refusal" and state_unchanged and measurement.get("count") == 0
    cleanup, log_bytes = _cleanup_cluster(cluster)
    lifecycle["stopped"] = cleanup.get("pg_ctl_returncode") == 0
    lifecycle["destroyed"] = cleanup.get("destroyed") is True
    row = {
        "case_id": case["case_id"], "type": case["type"], "operation": case["operation"],
        "expected": str(case.get("expected") or "not_applicable"), "expected_refusal": expected_refusal,
        "fixture_setup_state": fixture_setup_state, "fixture_setup_error_class": fixture_setup_error_class,
        "invocation_state": invocation["invocation_state"], "migration_phase": terminal_phase,
        "observed_outcome": invocation["outcome"], "observed_refusal": invocation["refusal_class"], "observed_detail_class": invocation["detail_class"],
        "applied_versions": list(invocation["applied_versions"]), "applied_versions_state": invocation["applied_versions_state"],
        "operation_classification": classification, "pass": bool(case_pass),
        "deliberate_fixture_writes": fixture["deliberate_fixture_writes"], "fixture_construction": fixture["construction"],
        "state_before": _snapshot_public(before), "fixture_baseline": _snapshot_public(fixture_baseline), "state_after": _snapshot_public(after),
        "unintended_durable_write": measurement,
        "diagnostics": diagnostics,
        "lifecycle": lifecycle,
        "cleanup": cleanup,
    }
    private = {"case_id": case["case_id"], "diagnostics": copy.deepcopy(diagnostics), "postgres_log_base64": base64.b64encode(log_bytes).decode("ascii") if log_bytes is not None else None, "postgres_log_sha256": cleanup.get("postgres_log", {}).get("sha256"), "toolchain_proof": copy.deepcopy(cluster.toolchain_proof) if cluster is not None else {}}
    return row, private


def validate_final_input_freeze(args: argparse.Namespace) -> dict[str, Any]:
    assembly = assemble_c5_input_bundle(ROOT)
    validator = compute_c5_validator_implementation_digest(ROOT)
    expected = {"worktree": args.expected_worktree_digest, "input_bundle": args.expected_input_bundle_digest, "validator": args.expected_validator_digest}
    actual = {"worktree": assembly["scoped_worktree"]["digest"], "input_bundle": assembly["input_bundle"]["digest"], "validator": validator["digest"]}
    if any(value in C3_STALE_CURRENT_IDENTITIES or value in C4_STALE_CURRENT_IDENTITIES for value in expected.values()):
        raise PackagingInputError("stale_input_bundle", "stale_historical_identity", "c3/c4 digest cannot be used as c5 final migration input identity")
    mismatches = sorted(key for key in expected if expected[key] != actual[key])
    if mismatches:
        raise PackagingInputError("stale_input_bundle", "wrong_candidate_binding", "final migration revalidation input digests do not match the frozen c5 binding: " + ",".join(mismatches))
    return {"assembly": assembly, "validator": validator, "actual": actual}


def _public_argv(argv: list[str]) -> tuple[list[str], str]:
    safe: list[str] = []
    redacted = False
    for token in argv:
        lower = token.lower()
        if token.startswith("/") or ".." in token or any(x in lower for x in (".scratch", "host=", "dbname=", "password=", "api_key", "token", "secret")):
            safe.append("<redacted>")
            redacted = True
        else:
            safe.append(token)
    return safe, "shape_redacted" if redacted else "complete_public_argv"


def run_final(args: argparse.Namespace) -> int:
    environment_proof = scrub_process_environment()
    freeze = validate_final_input_freeze(args)
    run_id = args.run_id or ("c5-final-" + uuid.uuid4().hex)
    run_id_lower = run_id.lower()
    if run_id_lower in {item.lower() for item in C3_HISTORICAL_FINAL_RUN_IDS} or run_id_lower.startswith(("c3", "c4")) or "retry-1" in run_id_lower or "mig-dryrun" in run_id_lower:
        print(json.dumps({"state": "not_attempted", "blocker": "run_id_reuse_or_historical_identity", "credit_emitted": False}, sort_keys=True))
        return 2
    report_root = Path(args.report_root) if args.report_root else ROOT / "v29/.scratch/fv2-c5-final" / run_id
    try:
        report_root.parent.resolve(strict=True).relative_to(ROOT.resolve(strict=True))
    except Exception:
        print(json.dumps({"state": "not_attempted", "blocker": "report_root_outside_repository_or_unavailable", "credit_emitted": False}, sort_keys=True))
        return 2
    if report_root.exists() or report_root.is_symlink():
        print(json.dumps({"state": "not_attempted", "blocker": "report_root_exists_or_symlink", "credit_emitted": False}, sort_keys=True))
        return 2
    worst = []
    for case in CASE_MATRIX:
        label = str(case["case_id"]).lower().replace("mig-c5-", "")
        probe = str(migrations.SCRATCH_ROOT / "pg" / migrations._scratch_root_name(run_id, label) / "socket" / ".s.PGSQL.65535") + "\x00"
        worst.append(len(probe.encode("utf-8")))
    if worst and max(worst) > 100:
        print(json.dumps({"state": "not_attempted", "blocker": "socket_path_length_limit", "max_socket_path_bytes_including_nul": max(worst), "credit_emitted": False}, sort_keys=True))
        return 2
    report_root.mkdir(mode=0o700, parents=True, exist_ok=False)
    os.chmod(report_root, 0o700)
    argv, argv_status = _public_argv(sys.argv)
    command_shell = "PYTHONDONTWRITEBYTECODE=1 uv run --offline --frozen python " + " ".join(shlex.quote(x) for x in argv)
    started = {"runner_id": RUNNER_ID, "run_id": run_id, "fixture_manifest_digest": fixture_manifest_digest(), "harness_source_digest": harness_source_digest(), "input_binding": freeze["actual"], "network_policy": "forbidden", "database_policy": "disposable_scratch_only", "target_class": "unix_socket_only_disposable_postgresql", "environment_scrub_proof": environment_proof, "credit_emitted": False}
    pairs = [run_case(case, run_id) for case in CASE_MATRIX]
    results = [row for row, _private in pairs]
    private_cases = [private for _row, private in pairs]
    clusters_created = sum(1 for row in results if row["lifecycle"].get("created") is True)
    clusters_destroyed = sum(1 for row in results if row["lifecycle"].get("destroyed") is True)
    cleanup_balanced = clusters_created == clusters_destroyed == len(CASE_MATRIX) and all(row["cleanup"].get("pg_ctl_returncode") == 0 and row["cleanup"].get("postmaster_pid_absent") is True and row["cleanup"].get("root_removed") is True for row in results)
    all_pass = all(row["pass"] is True for row in results) and cleanup_balanced
    overall = "pass" if all_pass else "not_proven"
    post_freeze = validate_final_input_freeze(args)
    mutation_state = "unchanged_before_after" if post_freeze["actual"] == freeze["actual"] else "mutated_during_run"
    if mutation_state != "unchanged_before_after":
        overall = "not_proven"
        all_pass = False
    first_toolchain = private_cases[0].get("toolchain_proof") if private_cases else {}
    toolchain_public = {"installation_mode": first_toolchain.get("installation_mode", "unavailable"), "binary_digests": first_toolchain.get("binary_digests", {}), "copy_verification_state": "verified" if first_toolchain.get("installation_mode") == "copied_tree_verified" else "not_verified", "runtime_linkage_state": first_toolchain.get("runtime_linkage_state", "not_proven")}
    canonical_result = {
        "v": 1, "result_kind": "migration_revalidation", "runner_id": RUNNER_ID, "run_id": run_id,
        "database_policy": "disposable_scratch_only", "network_policy": "forbidden",
        "command": {"shell": command_shell, "argv": argv, "argv_status": argv_status, "cwd": "repository-root", "environment_prefix": {"PYTHONDONTWRITEBYTECODE": "1"}, "exit_code": 0 if all_pass else 1},
        "input_binding": {"scope_id": "fv2-candidate-worktree-scope-c5-r1", "input_bundle_rule_id": "fv2-input-bundle-c5-r1", "worktree_digest": freeze["actual"]["worktree"], "input_bundle_digest": freeze["actual"]["input_bundle"], "validator_implementation_digest": freeze["actual"]["validator"], "post_run_worktree_digest": post_freeze["actual"]["worktree"], "post_run_input_bundle_digest": post_freeze["actual"]["input_bundle"], "mutation_state": mutation_state},
        "harness_identity": {"path": "v29/tests/fv2_final_migration_revalidation_harness.py", "sha256": harness_source_digest(), "runner_id": RUNNER_ID},
        "fixture_manifest": {"digest": fixture_manifest_digest(), "digest_domain": FIXTURE_MANIFEST_DOMAIN, "case_count": len(CASE_MATRIX)},
        "postgresql_toolchain": toolchain_public,
        "environment_scrub_proof": environment_proof,
        "case_results": results,
        "case_count": len(results), "positive_pass_count": sum(1 for row in results if row["type"] == "positive" and row["pass"] is True), "negative_pass_count": sum(1 for row in results if row["type"] == "negative" and row["pass"] is True),
        "clusters_created": clusters_created, "clusters_destroyed": clusters_destroyed, "scratch_lifecycle_balanced": cleanup_balanced,
        "overall": overall,
    }
    digest = canonical_domain_digest(MIGRATION_REVALIDATION_RESULT_DOMAIN, canonical_result)
    raw = dict(started)
    raw.update({"canonical_result": canonical_result, "canonical_result_digest": digest, "private_case_evidence": private_cases, "evidence_class": "mechanism_evidence", "credit": {"class": "candidate_input", "scope": "foundation-v2", "transferable_to_g2_plus": False}, "credit_emitted": False})
    raw_bytes = json.dumps(raw, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    raw_path = report_root / "raw-evidence.json"
    fd = os.open(raw_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, raw_bytes)
    finally:
        os.close(fd)
    raw_digest = sha256_bytes(raw_bytes)
    raw_mode = raw_path.stat().st_mode & 0o777 if raw_path.is_file() else None
    raw_retained = raw_path.is_file() and raw_mode == 0o600
    public = {"state": "completed" if raw_retained else "not_proven", "overall": overall, "canonical_result_digest": digest, "raw_evidence_sha256": raw_digest, "raw_evidence_retained": raw_retained, "raw_evidence_mode": oct(raw_mode) if raw_mode is not None else None, "case_count": len(results), "positive_pass_count": canonical_result["positive_pass_count"], "negative_pass_count": canonical_result["negative_pass_count"], "clusters_created": clusters_created, "clusters_destroyed": clusters_destroyed, "cluster_scratch_cleanup_balanced": cleanup_balanced, "environment_scrub_enforced": environment_proof["enforcement_state"] == "enforced", "network_policy": "forbidden", "database_policy": "disposable_scratch_only", "credit_emitted": False}
    print(json.dumps(public, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    return 0 if overall == "pass" and raw_retained else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="scoped future c5 final migration mechanism revalidation harness")
    parser.add_argument("--run-c5-final", action="store_true", help="execute the final matrix once after frozen c5 preconditions; forbidden in WI2")
    parser.add_argument("--fixture-plan", action="store_true", help="print the immutable fixture plan digest without database execution")
    parser.add_argument("--expected-worktree-digest")
    parser.add_argument("--expected-input-bundle-digest")
    parser.add_argument("--expected-validator-digest")
    parser.add_argument("--run-id")
    parser.add_argument("--report-root")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.fixture_plan:
        manifest = fixture_manifest()
        print(json.dumps({"state": "fixture_plan_only_not_evidence", "runner_id": RUNNER_ID, "fixture_manifest_digest": fixture_manifest_digest(), "case_count": len(manifest["cases"]), "central_catalog_mutation": False, "credit_emitted": False}, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
        return 0
    if not args.run_c5_final:
        print(json.dumps({"state": "not_requested", "runner_id": RUNNER_ID, "credit_emitted": False}, sort_keys=True, separators=(",", ":")))
        return 0
    missing = [name for name in ("expected_worktree_digest", "expected_input_bundle_digest", "expected_validator_digest") if getattr(args, name) is None]
    if missing:
        print(json.dumps({"state": "not_attempted", "blocker": "missing_frozen_input_digest_arguments", "missing": missing, "credit_emitted": False}, sort_keys=True, separators=(",", ":")))
        return 2
    try:
        return run_final(args)
    except PackagingInputError as exc:
        print(json.dumps({"state": "not_attempted", "blocker": exc.case, "credit_emitted": False}, sort_keys=True, separators=(",", ":")))
        return 2
    except Exception as exc:
        print(json.dumps({"state": "not_attempted", "blocker": "harness_precondition_error", "error_class": type(exc).__name__, "credit_emitted": False}, sort_keys=True, separators=(",", ":")))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
