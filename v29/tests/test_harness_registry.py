#!/usr/bin/env python3
"""V29 G5H H1-01 registry: migration 18, g5h profile, validator, and guard.

This gate proves the installable migration-18 contract only.  It does not
implement or claim the narrow append writer/state machine (H1-02), attempt
tables, stream writes, allocators, debt writers, or episode snapshots.
"""
from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import re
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
PRESERVED_KINDS = (
    "install_created", "install_reused", "fiber_target_requested", "episode_begun",
    "contributions_appended", "episode_activated", "episode_closing",
    "contributions_released", "pins_released", "episode_closed",
    "install_dispose_progress", "run_progress", "run_refused", "dispatch_progress",
    "receipt",
)
ADDED_KINDS = (
    "harness.prepared", "harness.dispatched", "harness.settled", "harness.unknown",
    "harness.inverse_started", "harness.inverse_done", "harness.torn_down",
)


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _expect_apply_error(label: str, reason: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationApplyError as exc:
        check(exc.reason == reason, f"{label}: expected {reason}, got {exc.reason}: {exc.detail}")
    else:
        raise AssertionError(label + " was not rejected")


def _expect_config_error(label: str, token: str, fn) -> None:
    try:
        fn()
    except migrations.MigrationConfigurationError as exc:
        check(token in str(exc), f"{label}: expected token {token!r}, got {exc}")
    else:
        raise AssertionError(label + " was not rejected")


def _load_manifest() -> dict:
    return json.loads(
        migrations.G5H_HARNESS_GUARDED_MANIFEST_PATH.read_text(encoding="utf-8")
    )


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[18]
    check(entry.step_name == "0018_cordis_harness_attempts", "version 18 step name")
    check(entry.domain == "cordis", "version 18 domain is cordis")
    check(entry.depends_on == (7, 12, 13, 16, 17), "version 18 depends on 7, 12, 13, 16 and 17")
    check(entry.schema_filenames == ("schema_v4_harness.sql",), "version 18 schema filename")
    check(entry.sparse is True, "version 18 is sparse")
    check(entry.deferred is False, "version 18 is executable")
    check(entry.g1_required is False, "version 18 is not a G1 requirement")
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
    check(migrations.G5_REQUIRED_VERSIONS == EXPECTED_G5_VERSIONS, "g5 remains the pre-17 chain plus parser-v2")
    check(
        set(migrations.G8S_REQUIRED_VERSIONS).issubset(migrations.G5H_REQUIRED_VERSIONS),
        "g5h contains the complete g8s chain",
    )
    check(18 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow 18")
    check(18 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 18")
    check(19 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow 19")
    check(19 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 19")
    check(20 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"], "g8s does not allow 20")
    check(20 in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5h"], "g5h allows 20")
    check(17 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow 17")

    from v29.cordis.migrations import MIGRATION_STEPS  # noqa: E402

    cordis = {step.version: step for step in MIGRATION_STEPS}
    check(18 in cordis, "cordis registrar declares version 18")
    check(cordis[18].step_name == "0018_cordis_harness_attempts", "cordis registrar step name")
    check(cordis[18].schema_filename == "schema_v4_harness.sql", "cordis registrar schema file")
    check(cordis[18].domain == "cordis", "cordis registrar domain")
    check(cordis[18].depends_on == (7, 12, 13, 16, 17), "cordis registrar dependencies")

    registry = migrations._load_step_registry(profile="g5h")
    check(tuple(sorted(registry.steps)) == EXPECTED_VERSIONS, "g5h loads exactly 1-5 and 7-20")
    check(registry.steps[18].name == "0018_cordis_harness_attempts", "g5h loads step 18")
    check(
        registry.steps[18].digest == migrations.G5H_HARNESS_GUARDED_STEP_SHA256,
        "step 18 digest pin",
    )
    g8s = migrations._load_step_registry(profile="g8s")
    check(tuple(sorted(g8s.steps)) == EXPECTED_G8S_VERSIONS, "g8s still loads only through 17")
    check(18 not in g8s.steps, "g8s does not load step 18")
    migrations._check_profile_registration("g5h", set(EXPECTED_VERSIONS))
    check(True, "g5h profile registration accepts the complete chain")
    for missing in (7, 12, 13, 16, 17, 18, 19, 20):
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

    # 18 must fail closed when its declared predecessor 17 is not in the registry.
    without_17 = dataclasses.replace(
        registry,
        steps={version: step for version, step in registry.steps.items() if version != 17},
        declarations={version: decl for version, decl in registry.declarations.items() if version != 17},
    )
    _expect_apply_error(
        "g5h step 18 cannot install without registered step 17",
        "missing_dependency",
        lambda: migrations._application_order(without_17),
    )

    manifest = migrations._load_harness_guarded_manifest()
    check(manifest["schema"] == "v29-g5h-harness-ddl-manifest-v1", "harness manifest schema")
    check(manifest["version"] == 18, "harness manifest version")
    check(manifest["step_name"] == "0018_cordis_harness_attempts", "harness manifest step name")
    check(tuple(manifest["depends_on"]) == (7, 12, 13, 16, 17), "harness manifest depends_on")
    check(manifest["step_sha256"] == migrations.G5H_HARNESS_GUARDED_STEP_SHA256, "harness manifest digest pin")
    check(manifest["step_bytes"] == len(registry.steps[18].buffer.encode("utf-8")), "harness manifest byte count")
    check(manifest["owner"] == "v29_cordis_executor", "harness manifest owner")
    check(manifest["search_path"] == "pg_catalog,v29_cordis,pg_temp", "harness manifest search_path")
    check(len(manifest["functions"]) == 3, "harness manifest declares the validator and two narrow functions")
    check(len(manifest["replacements"]) == 1, "harness manifest declares one replacement")
    check(len(manifest["acl"]) == 3, "harness manifest declares three ACL entries")
    check(tuple(manifest["preserved_event_kinds"]) == PRESERVED_KINDS, "harness manifest preserved kinds")
    check(tuple(manifest["added_event_kinds"]) == ADDED_KINDS, "harness manifest added kinds")
    predecessor = manifest["predecessor"]
    check(predecessor["name"] == "v29_cordis.event_payload_valid", "predecessor identity")
    check(predecessor["signature"] == "event_payload_valid(text, jsonb)", "predecessor signature")
    check(
        predecessor["definition_sha256"] == migrations.G5H_HARNESS_PREDECESSOR_DEFINITION_SHA256,
        "predecessor definition digest pin",
    )
    check(
        predecessor["definition_sha256"] == "54aec5aa874e3642ef76a18e3fa2e9026d9864eb592ee2c4e757aaec330b7f43",
        "predecessor definition digest exact",
    )
    schema_v2 = (ROOT / "v29/cordis/schema_v2.sql").read_text(encoding="utf-8")
    step7 = migrations._extract_delimited_sections(schema_v2, "schema_v2.sql")["0007_cordis_kernel"]
    parsed_predecessors = []
    for statement in migrations._split_sql_statements(step7):
        normalized = migrations._normalize_sql(statement)
        if re.match(r"(?i)^CREATE\s+FUNCTION\s+v29_cordis\.event_payload_valid\s*\(", normalized) is None:
            continue
        parsed_predecessors.append(migrations._g5h_harness_parse_function_statement(normalized))
    check(len(parsed_predecessors) == 1, "frozen step 7 declares one event_payload_valid")
    check(
        migrations._sha256_text(parsed_predecessors[0]["prosrc"])
        == migrations.G5H_HARNESS_PREDECESSOR_DEFINITION_SHA256,
        "predecessor digest matches the frozen step-7 function body",
    )

    step = registry.steps[18]
    check(
        sorted(migrations._scan_guarded_step_functions(step.buffer))
        == sorted((entry["name"], entry["signature"]) for entry in manifest["functions"]),
        "harness function inventory matches the manifest",
    )
    check(migrations._object_names(step)["tables"] == (), "step 18 declares no tables")
    check(migrations._object_names(step)["schemas"] == (), "step 18 declares no schemas")
    check(migrations._object_names(step)["roles"] == (), "step 18 declares no roles")
    check(migrations._post_g1_payload_requires_guard(step.buffer), "step 18 is function-bearing")
    migrations._validate_harness_guarded_step(step)
    check(True, "real step 18 passes the harness guard")

    _check_guard_negatives(step, manifest)
    _check_manifest_negatives()
    _check_accept_profile_routing()


def _check_guard_negatives(step: migrations.ExecutableStep, manifest: dict) -> None:
    _expect_apply_error(
        "harness guard rejects a digest mismatch",
        "guard_artifact_invalid",
        lambda: migrations._validate_harness_guarded_step(
            dataclasses.replace(step, digest="0" * 64)
        ),
    )
    mutated = step.buffer + "CREATE TABLE v29_cordis.harness_attempts (id integer);\n"
    _expect_apply_error(
        "harness guard rejects a mutated buffer before the pin check",
        "guard_artifact_invalid",
        lambda: migrations._validate_harness_guarded_step(
            dataclasses.replace(step, buffer=mutated, digest=migrations._sha256_text(mutated))
        ),
    )

    def _guard_rejects_mutation(label: str, buffer: str, token: str) -> None:
        digest = migrations._sha256_text(buffer)
        patched_manifest = dict(manifest)
        patched_manifest["step_sha256"] = digest
        patched_manifest["step_bytes"] = len(buffer.encode("utf-8"))
        original_loader = migrations._load_harness_guarded_manifest
        original_pin = migrations.G5H_HARNESS_GUARDED_STEP_SHA256
        try:
            migrations._load_harness_guarded_manifest = lambda: patched_manifest
            migrations.G5H_HARNESS_GUARDED_STEP_SHA256 = digest
            try:
                migrations._validate_harness_guarded_step(
                    dataclasses.replace(step, buffer=buffer, digest=digest)
                )
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"{label}: reason {exc.reason}")
                check(token in str(exc), f"{label}: token {token!r} missing from {exc}")
            else:
                raise AssertionError(label + " was accepted")
        finally:
            migrations._load_harness_guarded_manifest = original_loader
            migrations.G5H_HARNESS_GUARDED_STEP_SHA256 = original_pin

    signature_mutated = step.buffer.replace(
        "event_payload_valid(p_kind text,p_payload jsonb)",
        "event_payload_valid(p_kind text)",
        1,
    )
    _guard_rejects_mutation(
        "harness guard rejects a function inventory/signature mismatch",
        signature_mutated,
        "function set",
    )
    return_mutated = step.buffer.replace("RETURNS boolean", "RETURNS text", 1)
    _guard_rejects_mutation(
        "harness guard rejects a changed return type",
        return_mutated,
        "return type",
    )
    extra_function = (
        "CREATE FUNCTION v29_cordis.harness_extra_probe() RETURNS integer\n"
        "LANGUAGE sql IMMUTABLE SET search_path=pg_catalog,v29_cordis,pg_temp AS $$ SELECT 1 $$;\n"
    )
    _guard_rejects_mutation(
        "harness guard rejects an undeclared extra function",
        step.buffer + extra_function,
        "function",
    )
    undeclared_table = "CREATE TABLE v29_cordis.harness_attempts (id integer);\n"
    _guard_rejects_mutation(
        "harness guard rejects an undeclared table",
        step.buffer + undeclared_table,
        "undeclared",
    )
    functionless = undeclared_table
    _guard_rejects_mutation(
        "harness guard rejects a functionless step unconditionally",
        functionless,
        "undeclared",
    )
    body_dml = step.buffer.replace(
        " SELECT coalesce(CASE",
        " DELETE FROM v29_cordis.events; SELECT coalesce(CASE",
        1,
    )
    _guard_rejects_mutation(
        "harness guard rejects direct table writes in the function body",
        body_dml,
        "forbidden",
    )
    advisory_line = "  PERFORM pg_advisory_xact_lock(24,1);\n"
    check(step.buffer.count(advisory_line) == 1, "harness append advisory line is unique")
    _guard_rejects_mutation(
        "harness guard rejects a second advisory lock",
        step.buffer.replace(advisory_line, advisory_line + advisory_line, 1),
        "advisory",
    )
    _guard_rejects_mutation(
        "harness guard rejects a missing advisory lock",
        step.buffer.replace(advisory_line, "", 1),
        "advisory",
    )
    fold_advisory = step.buffer.replace(
        "  IF attempt_id IS NULL THEN",
        advisory_line + "  IF attempt_id IS NULL THEN",
        1,
    )
    _guard_rejects_mutation(
        "harness guard rejects an advisory lock inside the fold",
        fold_advisory,
        "advisory",
    )
    without_advisory = step.buffer.replace(advisory_line, "", 1)
    append_start = without_advisory.index("CREATE FUNCTION v29_cordis.harness_event_append")
    lock_end = without_advisory.index("FOR UPDATE;", append_start) + len("FOR UPDATE;")
    moved_after_lock = (
        without_advisory[:lock_end] + "\n" + advisory_line + without_advisory[lock_end:]
    )
    _guard_rejects_mutation(
        "harness guard rejects advisory after a row lock",
        moved_after_lock,
        "after a row lock",
    )
    _guard_rejects_mutation(
        "harness guard rejects a different advisory key",
        step.buffer.replace("pg_advisory_xact_lock(24,1)", "pg_advisory_xact_lock(24,2)", 1),
        "advisory lock key",
    )


def _check_manifest_negatives() -> None:
    original_path = migrations.G5H_HARNESS_GUARDED_MANIFEST_PATH

    def _expect_manifest_rejection(label: str, token: str, mutate) -> None:
        manifest = _load_manifest()
        mutate(manifest)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "harness_ddl_manifest.json"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            migrations.G5H_HARNESS_GUARDED_MANIFEST_PATH = path
            try:
                _expect_config_error(
                    label,
                    token,
                    lambda: migrations._load_harness_guarded_manifest(),
                )
            finally:
                migrations.G5H_HARNESS_GUARDED_MANIFEST_PATH = original_path

    _expect_manifest_rejection(
        "manifest predecessor digest mismatch rejected",
        "predecessor differs",
        lambda manifest: manifest["predecessor"].__setitem__("definition_sha256", "0" * 64),
    )
    _expect_manifest_rejection(
        "manifest function inventory mismatch rejected",
        "function count",
        lambda manifest: manifest["functions"].clear(),
    )
    _expect_manifest_rejection(
        "manifest undeclared field rejected",
        "field set",
        lambda manifest: manifest.__setitem__("undeclared", True),
    )
    _expect_manifest_rejection(
        "manifest step digest mismatch rejected",
        "digest differs",
        lambda manifest: manifest.__setitem__("step_sha256", "0" * 64),
    )
    _expect_manifest_rejection(
        "manifest acl mismatch rejected",
        "acl differs",
        lambda manifest: manifest["acl"][0].__setitem__("execute_grantees", ["v29_runtime"]),
    )
    _expect_manifest_rejection(
        "manifest added kind mismatch rejected",
        "added_event_kinds",
        lambda manifest: manifest["added_event_kinds"].append("harness.extra"),
    )


def _check_accept_profile_routing() -> None:
    original = migrations._accept_g5h_registry
    called: list[bool] = []

    def fake_accept() -> int:
        called.append(True)
        return 0

    migrations._accept_g5h_registry = fake_accept
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            code = migrations.main(["accept", "--profile", "g5h"])
        check(code == 0 and called == [True], "g5h accept profile routes to the g5h runner")
        with contextlib.redirect_stdout(io.StringIO()):
            code = migrations.main(["accept", "--profile=g5h"])
        check(code == 0 and called == [True, True], "g5h accept profile equals form routes to the g5h runner")
    finally:
        migrations._accept_g5h_registry = original
    with contextlib.redirect_stderr(io.StringIO()) as stderr_buffer:
        usage_code = migrations.main(["accept", "--profile", "g4r"])
    check(usage_code == 2 and "g5h" in stderr_buffer.getvalue(), "usage names the g5h profile")


def _base_payload(**overrides) -> dict:
    payload = {
        "v": 1,
        "harness_attempt_id": str(uuid.uuid4()),
        "effect_id": str(uuid.uuid4()),
        "request_kind": "dispatch",
        "fiber_id": str(uuid.uuid4()),
        "episode_id": str(uuid.uuid4()),
        "episode_epoch": 1,
        "attempt": 1,
        "fence": 0,
        "binding_digest": "a" * 64,
        "request_digest": "b" * 64,
        "input_digest": "c" * 64,
        "build_id": str(uuid.uuid4()),
    }
    payload.update(overrides)
    return payload


def _prepared_s1(**overrides) -> dict:
    payload = _base_payload(
        profile="s1_wasm",
        logical_artifact_id=str(uuid.uuid4()),
        abi_version="pgagent:fiber-core@1.0.0#fiber",
        contract_digest="d" * 64,
        descriptor_digest="e" * 64,
        budget_digest="f" * 64,
        state_revision=0,
    )
    payload.update(overrides)
    return payload


def _prepared_s3(**overrides) -> dict:
    payload = _base_payload(
        profile="s3_process",
        logical_artifact_id="9" * 64,
        abi_version="v25-process-invoke-v1",
        contract_digest="d" * 64,
        descriptor_digest="e" * 64,
        budget_digest="f" * 64,
        state_revision=0,
        external_execution_id="exec-1",
        external_obligation_id=str(uuid.uuid4()),
    )
    payload.pop("build_id", None)
    payload.update(overrides)
    return payload


def _inverse_base(**overrides) -> dict:
    payload = _base_payload(
        request_kind="inverse",
        origin_effect_id=str(uuid.uuid4()),
        contribution_id=str(uuid.uuid4()),
        contribution_seq=0,
    )
    payload.update(overrides)
    return payload


def _teardown_base(**overrides) -> dict:
    payload = _base_payload(request_kind="teardown", origin_effect_id=str(uuid.uuid4()))
    payload.update(overrides)
    return payload


def _assert_validator(cursor) -> None:
    def call(kind: str, payload) -> bool:
        cursor.execute(
            "SELECT v29_cordis.event_payload_valid(%s, %s::jsonb)",
            (kind, json.dumps(payload)),
        )
        return cursor.fetchone()[0] is True

    def valid(kind: str, payload: dict, label: str) -> None:
        check(call(kind, payload), f"{kind} accepts {label}")

    def invalid(kind: str, payload, label: str) -> None:
        check(not call(kind, payload), f"{kind} rejects {label}")

    # Seven Harness event kinds, positive shapes.
    valid("harness.prepared", _prepared_s1(), "S1 dispatch prepared")
    valid("harness.prepared", _prepared_s3(), "S3 dispatch prepared")
    valid(
        "harness.prepared",
        _prepared_s1(
            run_id=str(uuid.uuid4()),
            driving_generation=3,
            pin_id=str(uuid.uuid4()),
            state_digest="1" * 64,
            supersedes_attempt_id=str(uuid.uuid4()),
        ),
        "S1 prepared with run, pin and optional digests",
    )
    valid(
        "harness.prepared",
        _inverse_base(
            profile="s1_wasm",
            logical_artifact_id=str(uuid.uuid4()),
            abi_version="pgagent:fiber-core@1.0.0#fiber",
            contract_digest="d" * 64,
            descriptor_digest="e" * 64,
            budget_digest="f" * 64,
            state_revision=0,
            inverse_op="delete_row",
            inverse_digest="1" * 64,
        ),
        "inverse prepared",
    )
    valid(
        "harness.prepared",
        _teardown_base(
            profile="s1_wasm",
            logical_artifact_id=str(uuid.uuid4()),
            abi_version="pgagent:fiber-core@1.0.0#fiber",
            contract_digest="d" * 64,
            descriptor_digest="e" * 64,
            budget_digest="f" * 64,
            state_revision=0,
        ),
        "teardown prepared",
    )
    valid("harness.dispatched", _base_payload(execution_lane="g5"), "g5 dispatched")
    valid(
        "harness.dispatched",
        _base_payload(execution_lane="v25", boundary_digest="1" * 64),
        "v25 dispatched with boundary digest",
    )
    valid("harness.dispatched", _teardown_base(execution_lane="g5"), "teardown dispatched")
    valid(
        "harness.settled",
        _base_payload(outcome="succeeded", audit_only=False, output_digest="1" * 64),
        "succeeded settled",
    )
    valid(
        "harness.settled",
        _base_payload(
            outcome="succeeded",
            audit_only=False,
            output_digest="1" * 64,
            step_execution_id=str(uuid.uuid4()),
            response_digest="2" * 64,
            receipt_digest="3" * 64,
            state_revision_after=1,
            state_digest_after="4" * 64,
        ),
        "succeeded settled with CAS state writeback",
    )
    valid(
        "harness.settled",
        _base_payload(outcome="failed", audit_only=False, reason_code="invalid_input"),
        "failed settled",
    )
    valid(
        "harness.settled",
        _base_payload(outcome="succeeded", audit_only=True, output_digest="1" * 64),
        "audit-only settled",
    )
    valid(
        "harness.unknown",
        _base_payload(reason_code="outcome_unknown", debt_id=str(uuid.uuid4()), debt_kind="execution"),
        "dispatch unknown",
    )
    valid(
        "harness.unknown",
        _inverse_base(
            reason_code="late_evidence",
            debt_id=str(uuid.uuid4()),
            debt_kind="inverse",
            step_execution_id=str(uuid.uuid4()),
            evidence_digest="5" * 64,
        ),
        "inverse unknown with evidence",
    )
    valid(
        "harness.unknown",
        _teardown_base(reason_code="teardown_failed", debt_id=str(uuid.uuid4()), debt_kind="cleanup"),
        "teardown unknown",
    )
    valid(
        "harness.inverse_started",
        _inverse_base(inverse_op="delete_row", inverse_digest="1" * 64),
        "inverse started",
    )
    valid(
        "harness.inverse_done",
        _inverse_base(inverse_op="delete_row", result="applied", audit_only=False),
        "inverse done applied",
    )
    valid(
        "harness.inverse_done",
        _inverse_base(
            inverse_op="dispose_child",
            result="failed",
            audit_only=False,
            reason_code="inverse_failed",
            debt_id=str(uuid.uuid4()),
            step_execution_id=str(uuid.uuid4()),
            receipt_digest="2" * 64,
            response_digest="3" * 64,
        ),
        "inverse done failed with debt",
    )
    valid(
        "harness.torn_down",
        _teardown_base(result="applied", audit_only=False),
        "torn down applied",
    )
    valid(
        "harness.torn_down",
        _teardown_base(
            result="failed",
            audit_only=False,
            reason_code="teardown_failed",
            debt_id=str(uuid.uuid4()),
            step_execution_id=str(uuid.uuid4()),
            receipt_digest="2" * 64,
            response_digest="3" * 64,
        ),
        "torn down failed with debt",
    )
    valid(
        "harness.torn_down",
        _teardown_base(result="applied", audit_only=True),
        "audit-only torn down",
    )

    # Missing required fields, extra fields, and wrong scalar types.
    prepared = _prepared_s1()
    missing_state_revision = dict(prepared)
    missing_state_revision.pop("state_revision")
    invalid("harness.prepared", missing_state_revision, "missing state_revision")
    invalid("harness.prepared", dict(prepared, extra=1), "extra field")
    invalid("harness.prepared", dict(prepared, v=2), "wrong version")
    invalid("harness.prepared", dict(prepared, v="1"), "string version")
    invalid("harness.prepared", dict(prepared, episode_epoch=0), "zero episode_epoch")
    invalid("harness.prepared", dict(prepared, attempt=0), "zero attempt")
    invalid("harness.prepared", dict(prepared, fence=-1), "negative fence")
    invalid("harness.prepared", dict(prepared, request_kind="observe"), "observe request kind")
    invalid(
        "harness.prepared",
        dict(prepared, harness_attempt_id=str(uuid.uuid4()).upper()),
        "uppercase UUID",
    )
    invalid("harness.prepared", dict(prepared, harness_attempt_id="not-a-uuid"), "malformed UUID")
    invalid("harness.prepared", dict(prepared, binding_digest="A" * 64), "uppercase digest")
    invalid("harness.prepared", dict(prepared, binding_digest="abc"), "short digest")
    invalid("harness.prepared", dict(prepared, profile="other"), "unknown profile")
    invalid(
        "harness.prepared",
        dict(prepared, abi_version="v25-process-invoke-v1"),
        "ABI/profile mismatch",
    )
    invalid(
        "harness.prepared",
        dict(prepared, external_execution_id="exec-1"),
        "S1 carrying S3 execution id",
    )
    invalid(
        "harness.prepared",
        _prepared_s3(build_id=str(uuid.uuid4())),
        "S3 carrying build_id",
    )
    s3_missing_obligation = _prepared_s3()
    s3_missing_obligation.pop("external_obligation_id")
    invalid("harness.prepared", s3_missing_obligation, "S3 missing obligation id")
    inverse_prepared = _inverse_base(
        profile="s1_wasm",
        logical_artifact_id=str(uuid.uuid4()),
        abi_version="pgagent:fiber-core@1.0.0#fiber",
        contract_digest="d" * 64,
        descriptor_digest="e" * 64,
        budget_digest="f" * 64,
        state_revision=0,
    )
    invalid("harness.prepared", inverse_prepared, "inverse prepared missing inverse fields")
    invalid(
        "harness.prepared",
        _prepared_s1(inverse_op="delete_row", inverse_digest="1" * 64),
        "dispatch prepared carrying inverse fields",
    )
    invalid("harness.prepared", _prepared_s1(origin_effect_id=str(uuid.uuid4())), "dispatch carrying origin effect")
    invalid(
        "harness.prepared",
        _prepared_s1(run_id=str(uuid.uuid4())),
        "run_id without driving_generation",
    )
    invalid(
        "harness.prepared",
        _prepared_s1(driving_generation=1),
        "driving_generation without run_id",
    )
    invalid(
        "harness.prepared",
        _prepared_s1(pin_id="not-a-uuid"),
        "malformed pin_id",
    )
    invalid(
        "harness.prepared",
        _prepared_s1(state_digest=None),
        "explicit null state_digest",
    )

    # Dispatched constraints.
    invalid("harness.dispatched", _base_payload(execution_lane="other"), "unknown execution lane")
    invalid("harness.dispatched", _base_payload(), "missing execution lane")
    invalid(
        "harness.dispatched",
        _base_payload(execution_lane="g5", boundary_digest="1" * 64),
        "g5 carrying boundary digest",
    )
    invalid(
        "harness.dispatched",
        _base_payload(execution_lane="v25", boundary_digest="not-a-digest"),
        "malformed boundary digest",
    )
    invalid(
        "harness.dispatched",
        _inverse_base(execution_lane="g5"),
        "inverse dispatched (must use inverse_started)",
    )

    # Settled constraints.
    invalid(
        "harness.settled",
        _base_payload(outcome="succeeded", audit_only=False),
        "succeeded without output digest",
    )
    invalid(
        "harness.settled",
        _base_payload(
            outcome="failed",
            audit_only=False,
            reason_code="invalid_input",
            output_digest="1" * 64,
        ),
        "failed with output digest",
    )
    invalid(
        "harness.settled",
        _base_payload(outcome="failed", audit_only=False),
        "failed without reason code",
    )
    invalid(
        "harness.settled",
        _base_payload(outcome="failed", audit_only=False, reason_code="made_up_reason"),
        "failed with arbitrary reason code",
    )
    invalid(
        "harness.settled",
        _base_payload(outcome="succeeded", audit_only="false", output_digest="1" * 64),
        "string audit_only",
    )
    invalid(
        "harness.settled",
        _base_payload(outcome="succeeded", audit_only=True, output_digest="1" * 64,
                      state_revision_after=1, state_digest_after="4" * 64),
        "audit-only state writeback",
    )
    invalid(
        "harness.settled",
        _base_payload(outcome="succeeded", audit_only=False, output_digest="1" * 64,
                      state_revision_after=1),
        "state_revision_after without state_digest_after",
    )
    invalid(
        "harness.settled",
        _base_payload(outcome="failed", audit_only=False, reason_code="invalid_input",
                      state_revision_after=1, state_digest_after="4" * 64),
        "failed settled state writeback",
    )
    invalid(
        "harness.settled",
        _inverse_base(outcome="succeeded", audit_only=False, output_digest="1" * 64),
        "inverse settled request kind",
    )

    # Unknown constraints.
    invalid(
        "harness.unknown",
        _base_payload(reason_code="outcome_unknown", debt_kind="execution"),
        "unknown missing debt_id",
    )
    invalid(
        "harness.unknown",
        _base_payload(reason_code="outcome_unknown", debt_id=str(uuid.uuid4()), debt_kind="other"),
        "unknown bad debt_kind",
    )
    invalid(
        "harness.unknown",
        _base_payload(reason_code="made_up_reason", debt_id=str(uuid.uuid4()), debt_kind="execution"),
        "unknown arbitrary reason code",
    )
    invalid(
        "harness.unknown",
        _base_payload(reason_code="outcome_unknown", debt_id=str(uuid.uuid4())),
        "unknown missing debt_kind",
    )

    # Inverse constraints.
    invalid(
        "harness.inverse_started",
        _inverse_base(inverse_op="delete_row"),
        "inverse started missing inverse_digest",
    )
    invalid(
        "harness.inverse_started",
        _inverse_base(inverse_op="other", inverse_digest="1" * 64),
        "inverse started bad op",
    )
    invalid(
        "harness.inverse_started",
        _base_payload(inverse_op="delete_row", inverse_digest="1" * 64),
        "inverse started dispatch request kind",
    )
    invalid(
        "harness.inverse_done",
        _inverse_base(inverse_op="delete_row", result="failed", audit_only=False, reason_code="inverse_failed"),
        "inverse done failed without debt",
    )
    invalid(
        "harness.inverse_done",
        _inverse_base(inverse_op="delete_row", result="failed", audit_only=False, debt_id=str(uuid.uuid4())),
        "inverse done failed without reason",
    )
    invalid(
        "harness.inverse_done",
        _inverse_base(inverse_op="delete_row", result="other", audit_only=False),
        "inverse done bad result",
    )
    invalid(
        "harness.inverse_done",
        _inverse_base(inverse_op="delete_row", result="applied"),
        "inverse done missing audit_only",
    )
    invalid(
        "harness.inverse_done",
        _inverse_base(inverse_op="delete_row", result="applied", audit_only=False, extra=1),
        "inverse done extra field",
    )
    invalid(
        "harness.torn_down",
        _teardown_base(result="failed", audit_only=False, reason_code="teardown_failed"),
        "torn down failed without debt",
    )
    invalid(
        "harness.torn_down",
        _teardown_base(result="failed", audit_only=False, debt_id=str(uuid.uuid4())),
        "torn down failed without reason",
    )
    invalid(
        "harness.torn_down",
        _teardown_base(result="other", audit_only=False),
        "torn down bad result",
    )
    invalid(
        "harness.torn_down",
        _teardown_base(result="applied", audit_only=False, extra=1),
        "torn down extra field",
    )
    invalid(
        "harness.torn_down",
        _base_payload(result="applied", audit_only=False),
        "torn down dispatch request kind",
    )

    # Existing 15 branches must still work and stay closed.
    scope_id = str(uuid.uuid4())
    fiber_id = str(uuid.uuid4())
    install_created = {
        "scope_id": scope_id,
        "scope_created": True,
        "fiber_id": fiber_id,
        "owner_fiber_id": None,
        "owner_episode_id": None,
        "child_contribution_id": None,
    }
    valid("install_created", install_created, "legacy install_created")
    invalid("install_created", {k: v for k, v in install_created.items() if k != "scope_created"}, "missing scope_created")
    invalid("install_created", dict(install_created, extra=1), "legacy extra field")

    episode_id = str(uuid.uuid4())
    episode_begun = {
        "episode_id": episode_id,
        "epoch": 1,
        "control_seq": 0,
        "require_keys": [],
        "pin_ids": [],
    }
    valid("episode_begun", episode_begun, "legacy episode_begun")
    invalid("episode_begun", dict(episode_begun, epoch=0), "legacy zero epoch")

    run_progress = {
        "run_id": str(uuid.uuid4()),
        "effect_id": str(uuid.uuid4()),
        "effect_kind": "tool_call",
        "step": 0,
        "remaining_steps": 4,
        "phase": "model",
        "sealed": False,
        "reason": None,
    }
    valid("run_progress", run_progress, "legacy run_progress")
    invalid("run_progress", dict(run_progress, phase="other"), "legacy bad phase")

    dispatch_progress = {
        "dispatch_id": str(uuid.uuid4()),
        "effect_id": str(uuid.uuid4()),
        "ordinal": 0,
        "mode": "serial",
        "joined": 0,
        "sealed": False,
        "bailed": False,
    }
    valid("dispatch_progress", dispatch_progress, "legacy dispatch_progress")
    invalid("dispatch_progress", dict(dispatch_progress, mode="other"), "legacy bad mode")

    valid("receipt", {"anything": {"nested": [1, 2, 3]}}, "legacy receipt object")
    invalid("receipt", [1, 2, 3], "legacy receipt non-object")
    invalid("unknown_kind", install_created, "unknown kind remains false")
    invalid("harness.observe", _prepared_s1(), "observe is not an eighth event kind")
    check(not call("harness.prepared", None), "null payload is rejected")
    check(not call("harness.prepared", []), "array payload is rejected")


def _assert_schema_contract(cursor) -> None:
    cursor.execute(
        """
        SELECT p.prosecdef, p.provolatile, p.proconfig, l.lanname,
               pg_get_userbyid(p.proowner), pg_get_function_result(p.oid),
               pg_get_function_identity_arguments(p.oid), p.prosrc
        FROM pg_proc AS p
        JOIN pg_language AS l ON l.oid = p.prolang
        WHERE p.oid = to_regprocedure('v29_cordis.event_payload_valid(text,jsonb)')
        """
    )
    row = cursor.fetchone()
    check(row is not None, "event_payload_valid exists")
    security_definer, volatility, config, language, owner, returns, identity, prosrc = row
    check(security_definer is False, "event_payload_valid remains security invoker")
    check(volatility == "i", "event_payload_valid remains immutable")
    check(language == "sql", "event_payload_valid remains SQL")
    check(owner == "v29_cordis_executor", "event_payload_valid owner")
    check(returns == "boolean", "event_payload_valid returns boolean")
    check(identity == "p_kind text, p_payload jsonb", "event_payload_valid identity arguments")
    check(
        all(part in " ".join(config or ()) for part in ("pg_catalog", "v29_cordis", "pg_temp")),
        "event_payload_valid fixed search_path",
    )
    check(
        "harness.prepared" in prosrc and "harness.torn_down" in prosrc,
        "event_payload_valid carries the seven Harness kinds",
    )
    cursor.execute(
        """
        SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
               has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
               has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
               (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                 WHERE acl.grantee = 0)
        FROM pg_proc AS p
        WHERE p.oid = to_regprocedure('v29_cordis.event_payload_valid(text,jsonb)')
        """
    )
    runtime_execute, loader_execute, readonly_execute, public_rows = cursor.fetchone()
    check(not runtime_execute, "event_payload_valid runtime EXECUTE is denied")
    check(not loader_execute, "event_payload_valid loader EXECUTE is denied")
    check(not readonly_execute, "event_payload_valid readonly EXECUTE is denied")
    check(int(public_rows) == 0, "event_payload_valid PUBLIC EXECUTE is absent")
    cursor.execute(
        "SELECT to_regclass('v29_cordis.harness_attempts'), "
        "to_regprocedure('v29_cordis.harness_event_append(bytea)'), "
        "to_regprocedure('v29_cordis.harness_attempt_fold(uuid)')"
    )
    existence = cursor.fetchone()
    check(existence[0] is None, "no attempt table was created")
    check(existence[1] is not None, "harness_event_append is present")
    check(existence[2] is not None, "harness_attempt_fold is present")
    cursor.execute(
        """
        SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile,
               l.lanname, pg_get_function_result(p.oid), pg_get_function_identity_arguments(p.oid),
               p.proconfig, p.prosrc
        FROM pg_proc AS p
        JOIN pg_language AS l ON l.oid = p.prolang
        WHERE p.oid = to_regprocedure('v29_cordis.harness_event_append(bytea)')
        """
    )
    row = cursor.fetchone()
    check(row is not None, "harness_event_append exists")
    name, owner, security_definer, volatility, language, returns, identity, config, source = row
    check(owner == "v29_cordis_executor", "harness_event_append owner")
    check(security_definer is True, "harness_event_append is security definer")
    check(volatility == "v", "harness_event_append is volatile")
    check(language == "plpgsql", "harness_event_append is plpgsql")
    check(returns == "bytea", "harness_event_append returns bytea")
    check(identity == "request bytea", "harness_event_append identity arguments")
    check(
        all(part in " ".join(config or ()) for part in ("pg_catalog", "v29_cordis", "pg_temp")),
        "harness_event_append fixed search_path",
    )
    check(
        "pg_advisory_xact_lock(24,1)" in str(source),
        "harness_event_append carries the shared advisory lock",
    )
    cursor.execute(
        """
        SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile,
               l.lanname, pg_get_function_result(p.oid), pg_get_function_identity_arguments(p.oid),
               p.proconfig, p.prosrc
        FROM pg_proc AS p
        JOIN pg_language AS l ON l.oid = p.prolang
        WHERE p.oid = to_regprocedure('v29_cordis.harness_attempt_fold(uuid)')
        """
    )
    row = cursor.fetchone()
    check(row is not None, "harness_attempt_fold exists")
    name, owner, security_definer, volatility, language, returns, identity, config, source = row
    check(owner == "v29_cordis_executor", "harness_attempt_fold owner")
    check(security_definer is True, "harness_attempt_fold is security definer")
    check(volatility == "s", "harness_attempt_fold is stable")
    check(language == "plpgsql", "harness_attempt_fold is plpgsql")
    check(returns == "jsonb", "harness_attempt_fold returns jsonb")
    check(identity == "attempt_id uuid", "harness_attempt_fold identity arguments")
    check(
        all(part in " ".join(config or ()) for part in ("pg_catalog", "v29_cordis", "pg_temp")),
        "harness_attempt_fold fixed search_path",
    )
    check(
        "pg_advisory" not in str(source).lower(),
        "harness_attempt_fold does not take an advisory lock",
    )
    for function in ("v29_cordis.harness_event_append(bytea)", "v29_cordis.harness_attempt_fold(uuid)"):
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
                   has_function_privilege('v29_readonly', p.oid, 'EXECUTE'),
                   (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                     WHERE acl.grantee = 0)
            FROM pg_proc AS p
            WHERE p.oid = to_regprocedure(%s)
            """,
            (function,),
        )
        runtime_execute, loader_execute, readonly_execute, public_rows = cursor.fetchone()
        check(runtime_execute is True, f"{function} runtime EXECUTE is granted")
        check(loader_execute is False, f"{function} loader EXECUTE is denied")
        check(readonly_execute is False, f"{function} readonly EXECUTE is denied")
        check(int(public_rows) == 0, f"{function} PUBLIC EXECUTE is absent")


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-harness-registry") as cluster:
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
            with connection.cursor() as cursor:
                _assert_schema_contract(cursor)
                _assert_validator(cursor)
            connection.rollback()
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
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "harness registry scratch cleanup proof")

    # Guard negative live: apply 1..17, reject a functionless step 18, tamper
    # with the predecessor validator, and reject the real step 18.
    g8s_registry = migrations._load_step_registry(profile="g8s")
    functionless_sql = "CREATE TABLE v29_cordis.harness_guard_should_not_exist (id integer);\n"
    bad_step = dataclasses.replace(
        registry.steps[18],
        buffer=functionless_sql,
        digest=migrations._sha256_text(functionless_sql),
    )
    bad_registry = dataclasses.replace(registry, steps={**registry.steps, 18: bad_step})
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-harness-guard") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"guard negative server version {version_num}")
            check(
                migrations._apply_registered_steps(connection, g8s_registry) == list(EXPECTED_G8S_VERSIONS),
                "guard negative applies the g8s predecessor chain",
            )
            try:
                migrations._apply_registered_steps(connection, bad_registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"functionless step 18 reason {exc.reason}")
            else:
                raise AssertionError("functionless step 18 was accepted")
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('v29_cordis.harness_guard_should_not_exist')")
                check(cursor.fetchone()[0] is None, "functionless step 18 created no table")
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 18")
                check(cursor.fetchone() is None, "functionless step 18 wrote no marker")
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    CREATE OR REPLACE FUNCTION v29_cordis.event_payload_valid(p_kind text,p_payload jsonb)
                    RETURNS boolean LANGUAGE sql IMMUTABLE
                    SET search_path=pg_catalog,v29_cordis,pg_temp AS $$ SELECT false $$;
                    ALTER FUNCTION v29_cordis.event_payload_valid(text,jsonb) OWNER TO v29_cordis_executor;
                    REVOKE ALL ON FUNCTION v29_cordis.event_payload_valid(text,jsonb) FROM PUBLIC;
                    """
                )
            connection.commit()
            try:
                migrations._apply_registered_steps(connection, registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"predecessor mismatch reason {exc.reason}")
            else:
                raise AssertionError("step 18 accepted a mismatched predecessor")
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 18")
                check(cursor.fetchone() is None, "predecessor mismatch wrote no step-18 marker")
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "harness guard scratch cleanup proof")


def main() -> int:
    check_static()
    check_live()
    print(f"[passed] v29 g5h harness registry; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h harness registry; cases={CASES}; error={exc}", file=sys.stderr)
        raise
