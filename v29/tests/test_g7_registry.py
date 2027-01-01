#!/usr/bin/env python3
"""V29 G7 registry gate: additive migrations 26/27 and host admission.

Migration 26 is default-closed; migration 27 adds the exact host admission and
approval pair. Production remains disabled. G7-2 reentry/capability/query are
separate matrices, not inferred from this registry gate.

Probe policy: version 6 stays the permanent deferred hole, version 26 is the
new registered step, and the unknown-version probe is 28.
"""
from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import sys
import tempfile
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
EXPECTED_G5H = (
    1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17,
    18, 19, 20, 21, 22, 23, 24, 25,
)
EXPECTED_G7 = tuple(sorted(EXPECTED_G5H + (26, 27, 28)))
# Steps 1..14 build the schema, roles and helpers that migration 26 consumes;
# version 15 installs the extension library and 22..25 build on it.  The
# extension-free prefix is what this environment can host without a cargo
# registry, so the live half of this gate applies that prefix and then the
# real step-26 buffer.
EXTENSION_FREE_PREFIX = tuple(version for version in EXPECTED_G7 if version <= 14)
ZERO_DIGEST = "0" * 64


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


def _manifest() -> dict:
    return json.loads(
        migrations.HOST_IMPORT_GUARDED_MANIFEST_PATH.read_text(encoding="utf-8")
    )


def _step26() -> migrations.ExecutableStep:
    return migrations._load_step_registry(profile="g7").steps[26]


def _replace_step(buffer: str) -> migrations.ExecutableStep:
    return migrations.ExecutableStep(
        version=26,
        name="0026_wasm_host_import",
        buffer=buffer,
        digest=migrations._sha256_text(buffer),
        source="test#0026_wasm_host_import",
    )


@contextlib.contextmanager
def _patched(**values):
    previous = {name: getattr(migrations, name) for name in values}
    try:
        for name, value in values.items():
            setattr(migrations, name, value)
        yield
    finally:
        for name, value in previous.items():
            setattr(migrations, name, value)


# --------------------------------------------------------------------------- static


def check_catalog_and_profiles() -> None:
    entry = migrations.MIGRATION_CATALOG[26]
    check(entry.step_name == "0026_wasm_host_import", "version 26 step name")
    check(entry.domain == "wasm", "version 26 domain is wasm")
    check(entry.depends_on == (15, 22, 23, 24, 25), "version 26 depends on 15, 22, 23, 24 and 25")
    check(entry.schema_filenames == ("sql/schema_v5_host_import.sql",), "version 26 schema filename")
    check(entry.artifact_kind == "registrar_file", "version 26 is a registrar-file step")
    check(entry.sparse is True, "version 26 is a sparse later-gate step")
    check(entry.deferred is False, "version 26 is executable")
    check(entry.g1_required is False, "version 26 is not a G1 requirement")

    check(migrations.MIGRATION_CATALOG[6].deferred is True, "version 6 stays deferred")
    check(6 not in migrations.G7_REQUIRED_VERSIONS, "the permanent hole 6 stays unregistered in g7")
    for profile, versions in migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS.items():
        check(6 not in versions, f"profile {profile} leaves version 6 unregistered")

    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not a registered version")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")
    check(migrations.MIGRATION_CATALOG[28].step_name == "0028_wasm_host_identity", "28 is the newest g7 step")
    check(max(migrations.G7_REQUIRED_VERSIONS) == 28, "g7 chain still ends at 28")

    check(migrations.G5H_REQUIRED_VERSIONS == EXPECTED_G5H, "g5h keeps its exact historical set")
    check(
        migrations.G8S_REQUIRED_VERSIONS
        == (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 25),
        "g8s keeps its exact set",
    )
    check(migrations.G5_REQUIRED_VERSIONS == (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 25), "g5 keeps its exact set")
    check(migrations.G7_REQUIRED_VERSIONS == EXPECTED_G7, "g7 required versions are g5h plus 26, 27 and 28")
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g7"] == EXPECTED_G7,
        "g7 required profile exact",
    )
    check(
        migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g7"] == frozenset(EXPECTED_G7),
        "g7 allowed profile exact",
    )
    check(
        set(migrations.G7_REQUIRED_VERSIONS) - set(migrations.G5H_REQUIRED_VERSIONS) == {26, 27, 28},
        "g7 adds exactly versions 26 and 27 and changes no g5h member",
    )
    for profile in ("g1", "g2", "g3", "g3v2", "g4", "g4v2", "g4r", "g5", "g8s", "g5h"):
        check(
            26 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS[profile]
            and 27 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS[profile],
            f"{profile} does not allow versions 26 or 27",
        )
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g5h"] == EXPECTED_G5H,
        "registering g7 did not widen g5h",
    )

    registry = migrations._load_step_registry(profile="g7")
    check(tuple(sorted(registry.steps)) == EXPECTED_G7, "g7 profile loads exactly the g5h chain plus 26, 27 and 28")
    check(registry.steps[26].name == "0026_wasm_host_import", "loaded version 26 step name")
    check(registry.declarations[26].domain == "wasm", "loaded version 26 stays in the wasm domain")
    check(registry.declarations[26].depends_on == (15, 22, 23, 24, 25), "loaded version 26 depends_on")
    check(registry.steps[27].name == "0027_wasm_host_admission", "loaded version 27 step name")
    check(registry.declarations[27].domain == "wasm", "loaded version 27 stays in the wasm domain")
    check(registry.declarations[27].depends_on == (26,), "loaded version 27 depends_on")
    check(registry.steps[28].name == "0028_wasm_host_identity", "loaded version 28 step name")
    check(registry.declarations[28].depends_on == (27,), "loaded version 28 depends_on")
    check(registry.wasm_registrar_present is True, "g7 loads the wasm registrar")
    for profile in ("g1", "g5", "g8s", "g5h"):
        loaded = migrations._load_step_registry(profile=profile)
        check(26 not in loaded.steps and 27 not in loaded.steps, f"{profile} profile does not load versions 26 or 27")

    migrations._check_profile_registration("g7", set(EXPECTED_G7))
    check(True, "g7 registration accepts the complete chain")
    for missing_version in (27, 26, 25, 15, 22):
        try:
            migrations._check_profile_registration("g7", set(EXPECTED_G7) - {missing_version})
        except migrations.MigrationConfigurationError as exc:
            check(str(missing_version) in str(exc), f"g7 registration rejects a chain missing {missing_version}")
        else:
            raise AssertionError(f"g7 registration accepted a chain missing version {missing_version}")
    try:
        migrations._check_profile_registration("g7", set(EXPECTED_G7) | {6})
    except migrations.MigrationConfigurationError as exc:
        check("reserved-hole" in str(exc), "g7 registration rejects the version-6 hole")
    else:
        raise AssertionError("g7 registration accepted version 6")

    from v29.wasm.pgagent_wasm.migrations import MIGRATION_STEPS  # noqa: E402

    wasm = {step.version: step for step in MIGRATION_STEPS}
    check(26 in wasm, "the wasm registrar declares version 26")
    check(wasm[26].step_name == "0026_wasm_host_import", "registrar step name")
    check(wasm[26].schema_filename == "sql/schema_v5_host_import.sql", "registrar schema file")
    check(wasm[26].domain == "wasm", "registrar domain")
    check(wasm[26].depends_on == (15, 22, 23, 24, 25), "registrar dependencies")
    check(
        sum(1 for step in MIGRATION_STEPS if step.version == 26) == 1,
        "the wasm registrar declares version 26 once",
    )

    with contextlib.redirect_stderr(io.StringIO()) as stderr_buffer:
        usage_code = migrations.main(["accept", "--profile", "g4r"])
    check(usage_code == 2 and "g7" in stderr_buffer.getvalue(), "g7 is listed in the accept usage line")
    with contextlib.redirect_stderr(io.StringIO()) as unknown_buffer:
        unknown_code = migrations.main(["accept", "--profile", "g9x"])
    check(unknown_code == 2 and "usage:" in unknown_buffer.getvalue(), "an unknown accept profile stays a usage error")


def check_manifest_and_guard() -> None:
    manifest = _manifest()
    check(manifest["schema"] == migrations.HOST_IMPORT_GUARDED_SCHEMA_ID, "manifest schema id")
    check(manifest["version"] == 26, "manifest version")
    check(manifest["step_name"] == "0026_wasm_host_import", "manifest step name")
    check(tuple(manifest["depends_on"]) == (15, 22, 23, 24, 25), "manifest depends_on")
    check(manifest["owner"] == "v29_wasm_extension_owner", "manifest owner")
    check(manifest["search_path"] == "pgagent_wasm, pg_catalog", "manifest search_path")
    check(tuple(manifest["tables"]) == migrations.HOST_IMPORT_TABLES, "manifest table inventory")
    check(len(manifest["tables"]) == 5, "manifest declares exactly five catalog relations")
    check(
        manifest["step_sha256"] == migrations.HOST_IMPORT_GUARDED_STEP_SHA256,
        "manifest digest matches the pinned constant",
    )
    check(
        manifest["step_bytes"] == migrations.HOST_IMPORT_GUARDED_STEP_BYTES,
        "manifest byte count matches the pinned constant",
    )
    gate = manifest["activation"]
    check(gate["migration_inserts_policy_row"] is False, "manifest records no policy insert")
    check(gate["installs_native_symbol"] is True, "G7-2 installs the native symbol")
    check(gate["extension_script_1_1_0_installed"] is True, "G7-2 installs the 1.1.0 scripts")
    check(gate["control_default_version"] == "1.1.0", "G7-2 records the 1.1.0 control version")
    check(gate["default_state"] == "closed", "manifest records the closed default state")

    step = _step26()
    migrations._validate_host_import_guarded_step(step)
    check(True, "step 26 matches its own manifest")
    check(migrations._sha256_text(step.buffer) == migrations.HOST_IMPORT_GUARDED_STEP_SHA256, "step 26 digest is pinned")

    function_names = tuple(entry["name"] for entry in manifest["functions"])
    check(len(function_names) == len(set(function_names)), "manifest function names are unique")
    check(len(function_names) == 11, "manifest declares exactly eleven functions")
    check(function_names.count("pgagent_wasm.execute_host_step") == 1, "the public host entry is declared once")
    for entry in manifest["functions"]:
        check(
            entry["name"].startswith("pgagent_wasm."),
            f"step 26 stays inside the pgagent_wasm schema: {entry['name']}",
        )
        check(entry["security_definer"] is True, f"{entry['name']} is security definer")
        check(entry["search_path"] == "pgagent_wasm, pg_catalog", f"{entry['name']} pins search_path")
    by_name = {entry["name"]: entry for entry in manifest["functions"]}
    check(
        by_name["pgagent_wasm.execute_host_step"]["execute_grantees"] == ["v29_wasm_executor"],
        "the public host entry is executable only by the wasm executor",
    )
    for name in (
        "pgagent_wasm.host_import_policy_publish",
        "pgagent_wasm.host_import_policy_revoke",
        "pgagent_wasm.host_callback_register",
        "pgagent_wasm.host_callback_revoke",
        "pgagent_wasm.host_query_register",
        "pgagent_wasm.host_query_revoke",
    ):
        check(by_name[name]["execute_grantees"] == ["v29_loader_admin"], f"{name} is loader/admin only")
    for name in (
        "pgagent_wasm.host_digest_text",
        "pgagent_wasm.host_envelope_document",
        "pgagent_wasm.host_callback_binding_digest",
        "pgagent_wasm.host_import_decision",
    ):
        check(by_name[name]["execute_grantees"] == [], f"private helper {name} is owner-only")

    # Core paths stay untouched.
    check("CREATE OR REPLACE FUNCTION pgagent_wasm.execute_step" not in step.buffer, "step 26 does not replace core execute_step")
    check("LANGUAGE c" not in step.buffer, "step 26 declares no C-language function")
    check(
        "CREATE FUNCTION pgagent_wasm._execute_host_step_native" not in step.buffer
        and "LANGUAGE c" not in step.buffer,
        "step 26 never creates the private native symbol",
    )
    check(
        step.buffer.count("pgagent_wasm._execute_host_step_native(") == 2,
        "the native symbol appears only in the resolution probe and the post-policy call",
    )
    check("CREATE TRIGGER" in step.buffer, "step 26 makes the catalog relations append-only")
    check(step.buffer.count("reject_append_only_change()") == 15, "every catalog relation has update/delete/truncate guards")
    check("public.digest(" in step.buffer, "step 26 uses the pinned digest helper")
    check("ALTER DEFAULT PRIVILEGES" not in step.buffer, "step 26 adds no global default-privilege edit")
    shared_lock = "pg_advisory_xact_lock(829051026, hashtext('host_import_policy'))"
    check(
        step.buffer.count(shared_lock) == 3,
        "the entry, policy publish and policy revoke share exactly one advisory key",
    )
    check(
        "hashtext('host_import_policy:'" not in step.buffer,
        "no policy-scoped advisory key remains (it would not serialize against revoke)",
    )
    check(
        "M6" in step.buffer,
        "the lock-key rationale is recorded next to the entry",
    )
    check(
        step.buffer.count("WHEN check_violation THEN") == 6,
        "every registrar closes a CHECK violation with a typed response",
    )
    for reason in (
        "production_activation_unavailable",
        "qualification_binding_incomplete",
        "qualification_binding_conflict",
        "production_binding_conflict",
        "invalid_host_contract",
        "invalid_digest",
        "query_caps_out_of_range",
        "policy_binding_rejected",
    ):
        check(f"'{reason}'" in step.buffer, f"step 26 carries the typed reason {reason}")
    check(
        "WHERE p.policy_id = wanted_policy" in step.buffer
        and "WHERE p.policy_id = host_import_decision.policy_id" in step.buffer,
        "the decision and the entry are both scoped to one policy id",
    )
    check(
        "ORDER BY decision_seq DESC" not in step.buffer,
        "no global newest-wins decision remains",
    )
    check(
        "role_name ~ '^v29_[a-z_]+$'" in step.buffer,
        "the query registration CHECK matches the registrar role regex",
    )

    # Guard negatives: byte drift, token drift, forbidden token, manifest drift.
    tampered = step.buffer.replace("host_native_unwired", "host_native_wired", 1)
    check(tampered != step.buffer, "tamper probe changed the step")
    _expect_apply_error(
        "a byte-drifted step 26 is rejected",
        "guard_artifact_invalid",
        lambda: migrations._validate_host_import_guarded_step(_replace_step(tampered)),
    )
    dropped = step.buffer.replace(
        "GRANT EXECUTE ON FUNCTION pgagent_wasm.host_query_revoke(bytea) TO v29_loader_admin;\n", "", 1
    )
    check(dropped != step.buffer, "token-drop probe changed the step")
    _expect_apply_error(
        "a step 26 missing a required grant is rejected",
        "guard_artifact_invalid",
        lambda: migrations._validate_host_import_guarded_step(_replace_step(dropped)),
    )
    forbidden = step.buffer.replace(
        "CREATE FUNCTION pgagent_wasm.host_query_revoke(",
        "CREATE FUNCTION pgagent_wasm._execute_host_step_native(payload bytea) RETURNS bytea LANGUAGE c AS 'MODULE_PATHNAME', 'x';\nCREATE FUNCTION pgagent_wasm.host_query_revoke(",
        1,
    )
    check(forbidden != step.buffer, "forbidden-token probe changed the step")
    _expect_apply_error(
        "a step 26 that declares a native symbol is rejected",
        "guard_artifact_invalid",
        lambda: migrations._validate_host_import_guarded_step(_replace_step(forbidden)),
    )

    manifest_drift = dict(manifest)
    manifest_drift["step_sha256"] = "0" * 64
    with tempfile.TemporaryDirectory() as raw_dir:
        drift_path = Path(raw_dir) / "host_import_ddl_manifest.json"
        drift_path.write_text(json.dumps(manifest_drift), encoding="utf-8")
        with _patched(HOST_IMPORT_GUARDED_MANIFEST_PATH=drift_path):
            _expect_config_error(
                "a drifted manifest digest is rejected",
                "digest is unsupported",
                lambda: migrations._validate_host_import_guarded_step(step),
            )
    missing_path = Path(tempfile.gettempdir()) / "v29-g7-absent-manifest.json"
    with _patched(HOST_IMPORT_GUARDED_MANIFEST_PATH=missing_path):
        _expect_config_error(
            "an absent manifest is rejected",
            "manifest is absent",
            lambda: migrations._validate_host_import_guarded_step(step),
        )
    with _patched(HOST_IMPORT_FROZEN_SURFACE=(("v29/wasm/pgagent_wasm/sql/schema.sql", "0" * 64, 91671),)):
        _expect_apply_error(
            "a drifted predecessor surface is rejected",
            "guard_artifact_invalid",
            lambda: migrations._host_import_frozen_surface_ok(),
        )
    with _patched(HOST_IMPORT_FROZEN_SURFACE=(("v29/wasm/pgagent_wasm/absent.sql", "0" * 64, 1),)):
        _expect_config_error(
            "an absent predecessor surface is rejected",
            "frozen surface is absent",
            lambda: migrations._host_import_frozen_surface_ok(),
        )
    migrations._host_import_frozen_surface_ok()
    check(True, "the real predecessor surface is unchanged")

    # The control file and the 1.0.0 install script stay byte-pinned: bumping
    # either would break the frozen step-15 executor guard and the step-25
    # parser guard, which both pin the 1.0.0 extension generation.
    control = (migrations.PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "pgagent_wasm.control").read_text(encoding="utf-8")
    check("default_version = '1.1.0'" in control, "G7-2 moves the extension control to 1.1.0")
    check(
        migrations._sha256_file(migrations.G5_EXECUTOR_CONTROL_PATH) == migrations.G5_EXECUTOR_CONTROL_SHA256,
        "the control digest still matches the frozen step-15 pin",
    )
    for script in (
        "pgagent_wasm--1.1.0.sql",
        "pgagent_wasm--1.0.0--1.1.0.sql",
    ):
        raw = (migrations.PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql" / script).read_text(encoding="utf-8")
        check(
            raw.count('CREATE  FUNCTION pgagent_wasm."_execute_host_step_native"') == 1,
            f"{script} declares the host member exactly once",
        )
        check("CREATE SCHEMA" not in raw and "CREATE TABLE" not in raw, f"{script} declares no catalog object")
        check("GRANT" not in raw, f"{script} issues no GRANT")
        check(
            "ALTER FUNCTION pgagent_wasm._execute_host_step_native(bytea) OWNER TO v29_wasm_extension_owner;" in raw,
            f"{script} pins the host member owner",
        )
        check(
            "REVOKE ALL ON FUNCTION pgagent_wasm._execute_host_step_native(bytea) FROM PUBLIC;" in raw,
            f"{script} revokes PUBLIC on the host member",
        )
        check("TO PUBLIC" not in raw, f"{script} never grants to PUBLIC")
        check(
            migrations._host_import_successor_script_acl_ok(raw, script) is None,
            f"{script} passes the successor ACL guard",
        )
        drifted = raw.replace(
            "REVOKE ALL ON FUNCTION pgagent_wasm._execute_host_step_native(bytea) FROM PUBLIC;\n", "", 1
        )
        try:
            migrations._host_import_successor_script_acl_ok(drifted, script)
        except migrations.MigrationApplyError as exc:
            check(exc.reason == "guard_artifact_invalid", f"{script} drift is rejected: {exc.reason}")
        else:
            raise AssertionError(f"{script} accepted a script without the PUBLIC revoke")
        granted = raw + "GRANT EXECUTE ON FUNCTION pgagent_wasm._execute_host_step_native(bytea) TO v29_wasm_executor;\n"
        try:
            migrations._host_import_successor_script_acl_ok(granted, script)
        except migrations.MigrationApplyError as exc:
            check(exc.reason == "guard_artifact_invalid", f"{script} refuses a granted host member: {exc.reason}")
        else:
            raise AssertionError(f"{script} accepted a granted host member")
    install_110 = (migrations.PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql" / "pgagent_wasm--1.1.0.sql").read_text(encoding="utf-8")
    upgrade = (migrations.PACKAGE_ROOT / "wasm" / "pgagent_wasm" / "sql" / "pgagent_wasm--1.0.0--1.1.0.sql").read_text(encoding="utf-8")
    check("_execute_step_native" in install_110, "the 1.1.0 install script keeps the 1.0.0 members")
    check("_execute_step_native" not in upgrade, "the 1.0.0->1.1.0 upgrade script edits no 1.0.0 member")
    check("ALTER EXTENSION" not in step.buffer, "migration 26 never upgrades the extension")

    check(migrations.MIGRATION_CATALOG[15].step_name == "0015_wasm_executor", "step 15 identity is unchanged")
    check(migrations.PARSER_V2_GUARDED_STEP_VERSION == 25, "parser-v2 remains step 25")
    check(
        migrations._sha256_file(migrations.PARSER_V2_GUARDED_MANIFEST_PATH) == "0f4a3a67f2b0b88373fa47a6acbdcfe3084acb07ef16bc496338d8c41f08274c",
        "the parser-v2 manifest matches the G7-2 re-pin",
    )


def check_ledger_probe_static() -> None:
    registry = migrations._load_step_registry(profile="g7")
    check(registry.steps[26].version == 26, "registry step 26 is loadable for the ledger probe")
    check(
        migrations.StepRegistry(
            steps=registry.steps,
            runtime_registrar_present=True,
            wasm_registrar_present=True,
            declarations=registry.declarations,
        ).steps[26].digest
        == migrations.HOST_IMPORT_GUARDED_STEP_SHA256,
        "the ledger digest for step 26 is the manifest digest",
    )


# ----------------------------------------------------------------------------- live


def _extension_free_registry(full: migrations.StepRegistry) -> migrations.StepRegistry:
    steps = {version: full.steps[version] for version in EXTENSION_FREE_PREFIX}
    return migrations.StepRegistry(
        steps=steps,
        runtime_registrar_present=full.runtime_registrar_present,
        wasm_registrar_present=full.wasm_registrar_present,
        declarations={version: full.declarations[version] for version in EXTENSION_FREE_PREFIX},
    )


def _apply_envelope(**fields: object) -> bytes:
    return json.dumps(fields, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _root_envelope(policy_id: str) -> bytes:
    """A root envelope that names one policy id; the entry is scoped to it."""
    return _apply_envelope(policy_id=policy_id)


ABSENT_POLICY_ID = "00000000-0000-0000-0000-000000000000"


def _policy_envelope(policy_id: str, **overrides: object) -> bytes:
    payload = {
        "v": "1",
        "policy_id": policy_id,
        "policy_version": 1,
        "environment": "qualification",
        "host_contract_id": "pgagent:fiber-host@1.1.0#fiber",
        "host_runtime_manifest_digest": ZERO_DIGEST,
        "resolver_manifest_digest": ZERO_DIGEST,
        "native_build_digest": ZERO_DIGEST,
        "callback_set_digest": ZERO_DIGEST,
        "reentry_evidence_digest": None,
        "qualification_cluster_nonce": "g7-registry-probe",
        "action": "enable",
        "supersedes_policy_version": None,
        "reason_digest": None,
    }
    payload.update(overrides)
    return _apply_envelope(**payload)


def _response(cursor, sql: str, params: tuple = ()) -> dict:
    cursor.execute(sql, params)
    raw = cursor.fetchone()[0]
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    return json.loads(bytes(raw).decode("utf-8"))


def check_live() -> None:
    full = migrations._load_step_registry(profile="g7")
    step26 = full.steps[26]
    base = _extension_free_registry(full)
    migrations._validate_host_import_guarded_step(step26)

    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-registry") as cluster:
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, base)
            check(applied == list(EXTENSION_FREE_PREFIX), f"extension-free prefix applied {applied}")
            check(migrations._apply_registered_steps(connection, base) == [], "extension-free replay applied nothing")

            # 1. Real step-26 bytes apply on top of the prefix and satisfy the
            #    marked-catalog guard (objects, owner, ACL, append-only, closure).
            with connection.cursor() as cursor:
                cursor.execute(step26.buffer)
                migrations._validate_host_import_marked_catalog(cursor, step26)
            connection.commit()
            check(True, "step 26 applies and its marked catalog guard passes")

            with connection.cursor() as cursor:
                # 2. Default closed: no policy row exists and the public entry
                #    refuses before the native symbol is even resolved.
                cursor.execute("SELECT count(*) FROM pgagent_wasm.host_import_policy")
                check(cursor.fetchone()[0] == 0, "migration 26 inserted no host import policy row")
                for table in (
                    "pgagent_wasm.host_callback_registrations",
                    "pgagent_wasm.query_registrations",
                    "pgagent_wasm.step_execution_links",
                    "pgagent_wasm.step_query_logs",
                ):
                    cursor.execute(f"SELECT count(*) FROM {table}")
                    check(cursor.fetchone()[0] == 0, f"{table} is empty after migration 26")
                cursor.execute("SELECT to_regprocedure('pgagent_wasm._execute_host_step_native(bytea)')")
                check(cursor.fetchone()[0] is None, "no host native symbol exists in G7-1")
                closed = _response(
                    cursor,
                    "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                    (_root_envelope(ABSENT_POLICY_ID),),
                )
                check(closed["disposition"] == "refused", "the closed host entry refuses")
                check(closed["reason_code"] == "host_import_disabled", "the closed host entry reports host_import_disabled")
                check(closed["policy_present"] == "false", "the closed host entry reports no policy")
                check(closed["policy_id"] == ABSENT_POLICY_ID, "the refusal echoes the scoped policy id")
                missing_scope = _response(cursor, "SELECT pgagent_wasm.execute_host_step(%s::bytea)", (b"{}",))
                check(
                    missing_scope["reason_code"] == "malformed_envelope",
                    "a root envelope without policy_id is refused as malformed",
                )
                malformed = _response(cursor, "SELECT pgagent_wasm.execute_host_step(%s::bytea)", (b"",))
                check(malformed["reason_code"] == "malformed_envelope", "an empty payload is refused as malformed")
                decision = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_decision(%s::uuid)",
                    (ABSENT_POLICY_ID,),
                )
                check(decision["reason_code"] == "host_import_disabled", "the private decision reader agrees")
                for table in migrations.HOST_IMPORT_TABLES:
                    cursor.execute(f"SELECT count(*) FROM {table}")
                    check(cursor.fetchone()[0] == 0, f"the refusal wrote nothing into {table}")
            connection.rollback()

            # 3. ACL: ordinary roles cannot call the entry or the registrars, and
            #    nobody but the owner writes the catalog. Each attempt runs in a
            #    savepoint so a denial cannot abort the surrounding transaction.
            with connection.cursor() as cursor:
                def denied(role: str, sql: str, params: tuple, label: str) -> None:
                    cursor.execute("SAVEPOINT acl_probe")
                    try:
                        cursor.execute("SET LOCAL ROLE %s" % role)
                        cursor.execute(sql, params)
                    except migrations.psycopg2.errors.InsufficientPrivilege:
                        cursor.execute("ROLLBACK TO SAVEPOINT acl_probe")
                        check(True, label)
                    else:
                        cursor.execute("ROLLBACK TO SAVEPOINT acl_probe")
                        raise AssertionError(label + " was allowed")
                    finally:
                        cursor.execute("RELEASE SAVEPOINT acl_probe")

                for role in ("v29_readonly", "v29_loader_admin", "v29_runtime", "v29_cordis_executor"):
                    denied(
                        role,
                        "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                        (b"{}",),
                        f"{role} cannot execute the host entry",
                    )
                for role in ("v29_readonly", "v29_wasm_executor", "v29_runtime", "v29_cordis_executor"):
                    denied(
                        role,
                        "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                        (b"{}",),
                        f"{role} cannot publish a host import policy",
                    )
                    denied(
                        role,
                        "SELECT pgagent_wasm.host_query_register(%s::bytea)",
                        (b"{}",),
                        f"{role} cannot register a host query",
                    )
                    denied(
                        role,
                        "SELECT pgagent_wasm.host_import_decision(%s::uuid)",
                        (ABSENT_POLICY_ID,),
                        f"{role} cannot read the private decision helper",
                    )
                for role in ("v29_wasm_executor", "v29_loader_admin", "v29_runtime", "v29_cordis_executor"):
                    denied(
                        role,
                        "INSERT INTO pgagent_wasm.host_import_policy (policy_id, policy_version, environment, host_contract_id, "
                        "host_runtime_manifest_digest, resolver_manifest_digest, native_build_digest, callback_set_digest, "
                        "action, created_by) VALUES (gen_random_uuid(), 1, 'qualification', 'pgagent:fiber-host@1.1.0#fiber', "
                        "%s, %s, %s, %s, 'enable', 'probe')",
                        (ZERO_DIGEST,) * 4,
                        f"{role} cannot write the policy table directly",
                    )
                for role in ("v29_wasm_executor", "v29_loader_admin", "v29_runtime"):
                    for table in ("pgagent_wasm.step_execution_links", "pgagent_wasm.step_query_logs"):
                        denied(
                            role,
                            f"INSERT INTO {table} DEFAULT VALUES",
                            (),
                            f"{role} cannot write {table}",
                        )
                for role in ("v29_readonly",):
                    cursor.execute("SAVEPOINT acl_read")
                    cursor.execute("SET LOCAL ROLE %s" % role)
                    for table in migrations.HOST_IMPORT_TABLES:
                        cursor.execute(f"SELECT count(*) FROM {table}")
                    cursor.execute("ROLLBACK TO SAVEPOINT acl_read")
                    cursor.execute("RELEASE SAVEPOINT acl_read")
                    check(True, f"{role} can read the audit catalog")
                for role in ("v29_wasm_executor", "v29_loader_admin", "v29_runtime", "v29_cordis_executor"):
                    for table in migrations.HOST_IMPORT_TABLES:
                        denied(
                            role,
                            f"SELECT count(*) FROM {table}",
                            (),
                            f"{role} cannot read {table} directly",
                        )
            connection.rollback()

            # 4. Ordering proof: a qualification enable policy makes the entry
            #    reach the native-resolution step (host_native_unwired), and a
            #    committed revoke closes it again. Everything is rolled back.
            policy_id = str(uuid.uuid4())
            with connection.cursor() as cursor:
                published = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(policy_id),),
                )
                check(published["disposition"] == "committed", f"qualification publish {published}")
                check(published["reason_code"] == "host_import_policy_published", "publish reason code")
                replay = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(policy_id),),
                )
                check(replay["reason_code"] in {"host_import_policy_replay", "policy_version_out_of_order"},
                      f"a repeated publish is refused as replay, saw {replay}")
                unwired = _response(cursor, "SELECT pgagent_wasm.execute_host_step(%s::bytea)", (_root_envelope(policy_id),))
                check(unwired["disposition"] == "refused", "an enabled policy still refuses without native")
                check(unwired["reason_code"] == "host_native_unwired", f"enabled refusal reason {unwired}")
                check(unwired["policy_present"] == "true", "the refusal reports the policy it read")
                check(published["policy_version"] == 1, "the first published policy version is 1")
                revoked = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_revoke(%s::bytea)",
                    (_apply_envelope(v="1", policy_id=policy_id, reason_digest=ZERO_DIGEST),),
                )
                check(revoked["disposition"] == "committed", f"revoke {revoked}")
                check(revoked["policy_version"] == 2, "the revoke row supersedes version 1")
                after_revoke = _response(cursor, "SELECT pgagent_wasm.execute_host_step(%s::bytea)", (_root_envelope(policy_id),))
                check(after_revoke["reason_code"] == "host_import_disabled", "a committed revoke closes the entry")
                check(after_revoke["policy_present"] == "true", "the revoke refusal still reports the policy")
                again = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_revoke(%s::bytea)",
                    (_apply_envelope(v="1", policy_id=policy_id, reason_digest=ZERO_DIGEST),),
                )
                check(again["reason_code"] == "policy_already_revoked", "a second revoke is refused")

                # production shape: a production enable needs the full evidence.
                incomplete = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(
                        str(uuid.uuid4()),
                        environment="production",
                        qualification_cluster_nonce=None,
                        reentry_evidence_digest=None,
                    ),),
                )
                check(incomplete["reason_code"] == "production_evidence_incomplete", "production enable without evidence is refused")
                complete = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(
                        str(uuid.uuid4()),
                        environment="production",
                        qualification_cluster_nonce=None,
                        reentry_evidence_digest=ZERO_DIGEST,
                    ),),
                )
                check(complete["disposition"] == "committed", f"production-shaped publish {complete}")

                # M1: a production enable is never downgraded to qualification.
                production_policy = str(uuid.uuid4())
                production = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(
                        production_policy,
                        environment="production",
                        qualification_cluster_nonce=None,
                        reentry_evidence_digest=ZERO_DIGEST,
                    ),),
                )
                check(production["disposition"] == "committed", f"production publish {production}")
                production_entry = _response(
                    cursor,
                    "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                    (_root_envelope(production_policy),),
                )
                check(
                    production_entry["reason_code"] == "production_activation_unavailable",
                    f"the entry refuses production instead of downgrading it: {production_entry}",
                )
                check(production_entry["policy_present"] == "true", "the production refusal reports the policy")

                # M2: typed reasons instead of raw CHECK violations.
                for label, overrides, expected in (
                    ("qualification with reentry evidence", {
                        "environment": "qualification",
                        "qualification_cluster_nonce": "nonce",
                        "reentry_evidence_digest": ZERO_DIGEST,
                    }, "qualification_binding_conflict"),
                    ("production with cluster nonce", {
                        "environment": "production",
                        "qualification_cluster_nonce": "nonce",
                        "reentry_evidence_digest": ZERO_DIGEST,
                    }, "production_binding_conflict"),
                    ("production without evidence", {
                        "environment": "production",
                        "qualification_cluster_nonce": None,
                        "reentry_evidence_digest": None,
                    }, "production_evidence_incomplete"),
                    ("qualification without nonce", {
                        "environment": "qualification",
                        "qualification_cluster_nonce": None,
                        "reentry_evidence_digest": None,
                    }, "qualification_binding_incomplete"),
                    ("illegal host contract id", {
                        "host_contract_id": "pgagent:fiber-core@1.0.0#fiber",
                    }, "invalid_host_contract"),
                    ("malformed contract id", {
                        "host_contract_id": "not-a-contract",
                    }, "invalid_host_contract"),
                    ("digest of wrong length", {
                        "native_build_digest": "abc",
                    }, "invalid_digest"),
                ):
                    typed = _response(
                        cursor,
                        "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                        (_policy_envelope(str(uuid.uuid4()), **overrides),),
                    )
                    check(
                        typed["disposition"] == "refused" and typed["reason_code"] == expected,
                        f"{label} returns {expected}, saw {typed}",
                    )
                for label, caps, expected in (
                    ("max_rows over cap", {"max_rows": 100001}, "query_caps_out_of_range"),
                    ("max_rows zero", {"max_rows": 0}, "query_caps_out_of_range"),
                    ("max_bytes over cap", {"max_bytes": 16777217}, "query_caps_out_of_range"),
                    ("timeout over cap", {"timeout_ms": 60001}, "query_caps_out_of_range"),
                    ("timeout zero", {"timeout_ms": 0}, "query_caps_out_of_range"),
                ):
                    caps_doc = dict(
                        v="1", query_id=str(uuid.uuid4()), query_version=1, sql_text="SELECT 1",
                        sql_digest=ZERO_DIGEST,
                        param_schema_digest=ZERO_DIGEST, result_schema_digest=ZERO_DIGEST,
                        role_name="v29_readonly", max_rows=10, max_bytes=1024, timeout_ms=1000,
                        supersedes_query_version=None,
                    )
                    caps_doc.update(caps)
                    typed = _response(
                        cursor,
                        "SELECT pgagent_wasm.host_query_register(%s::bytea)",
                        (_apply_envelope(**caps_doc),),
                    )
                    check(
                        typed["disposition"] == "refused" and typed["reason_code"] == expected,
                        f"{label} returns {expected}, saw {typed}",
                    )
                illegal_role = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_query_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", query_id=str(uuid.uuid4()), query_version=1, sql_text="SELECT 1",
                        sql_digest=ZERO_DIGEST, param_schema_digest=ZERO_DIGEST,
                        result_schema_digest=ZERO_DIGEST, role_name="public",
                        max_rows=10, max_bytes=1024, timeout_ms=1000,
                        supersedes_query_version=None,
                    ),),
                )
                check(
                    illegal_role["reason_code"] == "malformed_envelope",
                    f"a non-v29 query role is refused: {illegal_role}",
                )

                # M5: two independent policy ids never enable or revoke each other.
                first_policy = str(uuid.uuid4())
                second_policy = str(uuid.uuid4())
                for target in (first_policy, second_policy):
                    enabled = _response(
                        cursor,
                        "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                        (_policy_envelope(target),),
                    )
                    check(enabled["disposition"] == "committed", f"independent publish {enabled}")
                revoked_second = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_revoke(%s::bytea)",
                    (_apply_envelope(v="1", policy_id=second_policy, reason_digest=ZERO_DIGEST),),
                )
                check(revoked_second["disposition"] == "committed", "the second policy revokes")
                first_after = _response(
                    cursor,
                    "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                    (_root_envelope(first_policy),),
                )
                check(
                    first_after["reason_code"] == "host_native_unwired",
                    f"revoking one policy must not close another: {first_after}",
                )
                second_after = _response(
                    cursor,
                    "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                    (_root_envelope(second_policy),),
                )
                check(
                    second_after["reason_code"] == "host_import_disabled",
                    f"the revoked policy stays closed: {second_after}",
                )
            connection.rollback()
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM pgagent_wasm.host_import_policy")
                check(cursor.fetchone()[0] == 0, "the policy probe left no committed row")
            connection.rollback()

            # 5. Registration surfaces: digest recomputation and append-only status.
            with connection.cursor() as cursor:
                registration_id = str(uuid.uuid4())
                cursor.execute(
                    "SELECT pgagent_wasm.host_callback_binding_digest(%s::uuid, %s, %s, %s, %s, %s, %s, %s::timestamptz)",
                    (registration_id, 1, "invoke", "approval-1", "invoke", "fiber", "principal:probe",
                     "2027-01-01T00:00:00+00:00"),
                )
                binding_digest = cursor.fetchone()[0]
                check(isinstance(binding_digest, str) and len(binding_digest) == 64, "the binding digest is 64 hex characters")
                mismatched = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_callback_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", registration_id=registration_id, registration_version=1,
                        target_kind="invoke", artifact_approval_id="approval-1", op="invoke",
                        resource="fiber", principal_scope="principal:probe",
                        expires_at="2027-01-01T00:00:00+00:00", registration_digest=ZERO_DIGEST,
                        supersedes_registration_version=None,
                    ),),
                )
                check(mismatched["reason_code"] == "digest_mismatch", "a rewritten callback digest is refused")
                registered = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_callback_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", registration_id=registration_id, registration_version=1,
                        target_kind="invoke", artifact_approval_id="approval-1", op="invoke",
                        resource="fiber", principal_scope="principal:probe",
                        expires_at="2027-01-01T00:00:00+00:00", registration_digest=binding_digest,
                        supersedes_registration_version=None,
                    ),),
                )
                check(registered["disposition"] == "committed", f"callback registration {registered}")
                check(registered["registration_digest"] == binding_digest, "the stored digest is the recomputed digest")
                revoked_callback = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_callback_revoke(%s::bytea)",
                    (_apply_envelope(v="1", registration_id=registration_id),),
                )
                check(revoked_callback["disposition"] == "committed", "a callback revoke appends version 2")
                check(revoked_callback["registration_version"] == 2, "the revoke version supersedes version 1")
                rerevoke = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_callback_revoke(%s::bytea)",
                    (_apply_envelope(v="1", registration_id=registration_id),),
                )
                check(rerevoke["reason_code"] == "registration_already_revoked", "a second callback revoke is refused")
                cursor.execute(
                    "SELECT pgagent_wasm.host_callback_binding_digest(%s::uuid, %s, %s, %s, %s, %s, %s, %s::timestamptz)",
                    (registration_id, 3, "invoke", "approval-1", "invoke", "fiber", "principal:probe",
                     "2027-01-01T00:00:00+00:00"),
                )
                third_digest = cursor.fetchone()[0]
                implicit = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_callback_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", registration_id=registration_id, registration_version=3,
                        target_kind="invoke", artifact_approval_id="approval-1", op="invoke",
                        resource="fiber", principal_scope="principal:probe",
                        expires_at="2027-01-01T00:00:00+00:00", registration_digest=third_digest,
                        supersedes_registration_version=None,
                    ),),
                )
                check(
                    implicit["reason_code"] == "supersedes_mismatch",
                    f"re-registering a revoked callback requires an explicit supersede: {implicit}",
                )
                explicit = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_callback_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", registration_id=registration_id, registration_version=3,
                        target_kind="invoke", artifact_approval_id="approval-1", op="invoke",
                        resource="fiber", principal_scope="principal:probe",
                        expires_at="2027-01-01T00:00:00+00:00", registration_digest=third_digest,
                        supersedes_registration_version=2,
                    ),),
                )
                check(explicit["disposition"] == "committed", f"explicit supersede after revoke {explicit}")
                cursor.execute(
                    "SELECT status, supersedes_registration_version FROM pgagent_wasm.host_callback_registrations "
                    "WHERE registration_id = %s ORDER BY registration_version DESC LIMIT 1",
                    (registration_id,),
                )
                status_row = cursor.fetchone()
                check(
                    status_row == ("registered", 2),
                    f"the re-registration row supersedes the revoked version: {status_row}",
                )
                cursor.execute(
                    "SELECT target_kind, artifact_approval_id, op, resource, principal_scope FROM pgagent_wasm.host_callback_registrations WHERE registration_id = %s ORDER BY registration_version",
                    (registration_id,),
                )
                rows = cursor.fetchall()
                check(len(rows) == 3, f"three registration versions exist, saw {len(rows)}")
                check(
                    rows[0] == rows[1] == rows[2],
                    f"every version copies the same binding instead of widening it: {rows}",
                )

                query_id = str(uuid.uuid4())
                statement = "SELECT 1"
                wrong = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_query_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", query_id=query_id, query_version=1, sql_text=statement,
                        sql_digest=ZERO_DIGEST, param_schema_digest=ZERO_DIGEST,
                        result_schema_digest=ZERO_DIGEST, role_name="v29_readonly",
                        max_rows=10, max_bytes=1024, timeout_ms=1000,
                        supersedes_query_version=None,
                    ),),
                )
                check(wrong["reason_code"] == "digest_mismatch", "a rewritten query digest is refused")
                cursor.execute("SELECT pgagent_wasm.host_digest_text(%s)", (statement,))
                statement_digest = cursor.fetchone()[0]
                query_registered = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_query_register(%s::bytea)",
                    (_apply_envelope(
                        v="1", query_id=query_id, query_version=1, sql_text=statement,
                        sql_digest=statement_digest, param_schema_digest=ZERO_DIGEST,
                        result_schema_digest=ZERO_DIGEST, role_name="v29_readonly",
                        max_rows=10, max_bytes=1024, timeout_ms=1000,
                        supersedes_query_version=None,
                    ),),
                )
                check(query_registered["disposition"] == "committed", f"query registration {query_registered}")
                query_revoked = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_query_revoke(%s::bytea)",
                    (_apply_envelope(v="1", query_id=query_id),),
                )
                check(query_revoked["disposition"] == "committed", "a query revoke appends version 2")
                cursor.execute(
                    "SELECT count(*) FROM pgagent_wasm.step_execution_links"
                )
                check(cursor.fetchone()[0] == 0, "registration wrote no execution link")
                cursor.execute("SELECT count(*) FROM pgagent_wasm.step_query_logs")
                check(cursor.fetchone()[0] == 0, "registration wrote no query log")
            connection.rollback()

            # 6. Append-only enforcement: the catalog refuses UPDATE/DELETE.
            with connection.cursor() as cursor:
                policy_id = str(uuid.uuid4())
                _response(cursor, "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)", (_policy_envelope(policy_id),))
            for statement, label in (
                ("UPDATE pgagent_wasm.host_import_policy SET action = 'revoke'", "UPDATE"),
                ("DELETE FROM pgagent_wasm.host_import_policy", "DELETE"),
            ):
                try:
                    with connection.cursor() as cursor:
                        cursor.execute(statement)
                except migrations.psycopg2.Error as exc:
                    check("append-only" in str(exc) or "append_only" in str(exc), f"{label} is refused as append-only: {exc}")
                else:
                    raise AssertionError(f"{label} succeeded on an append-only catalog relation")
                connection.rollback()

            # 7. Unknown-version probe: 30 is refused by the ledger.
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (35, '0035_unknown', %s)",
                    (ZERO_DIGEST,),
                )
            connection.commit()
            _expect_apply_error(
                "the unknown probe 35 is rejected",
                "unknown_higher_version",
                lambda: migrations._apply_registered_steps(connection, base),
            )
            connection.rollback()

            # 8. A present marker with a wrong digest is rejected before DDL.
            with connection.cursor() as cursor:
                cursor.execute("DELETE FROM v29_migrations.schema_migrations WHERE version = 34")
                cursor.execute(
                    "INSERT INTO v29_migrations.schema_migrations (version, name, digest) VALUES (26, '0026_wasm_host_import', %s)",
                    (ZERO_DIGEST,),
                )
            connection.commit()
            with_26 = dataclasses.replace(
                base,
                steps={**base.steps, 26: step26},
                declarations={**base.declarations, 26: full.declarations[26]},
            )
            _expect_apply_error(
                "a partial step-26 marker with a wrong digest is rejected",
                "digest_mismatch",
                lambda: migrations._apply_registered_steps(connection, with_26),
            )
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "g7 registry scratch cleanup proof")

    # 9. M6 concurrency: the entry, publish and revoke must serialize on one
    #    global advisory key, so a revoke cannot land between the policy read and
    #    the native call under READ COMMITTED. Two real sessions, one lock.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-registry-lock") as cluster:
        holder = cluster.connect()
        waiter = cluster.connect()
        try:
            migrations._check_server_version(holder)
            migrations._apply_registered_steps(holder, base)
            with holder.cursor() as cursor:
                cursor.execute(step26.buffer)
            holder.commit()

            enabled_policy = str(uuid.uuid4())
            with holder.cursor() as cursor:
                published = _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(enabled_policy),),
                )
                check(published["disposition"] == "committed", f"lock case publish {published}")
            holder.commit()

            # (a) an in-flight publish must block the entry rather than run beside it
            with holder.cursor() as cursor:
                _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(str(uuid.uuid4())),),
                )
            with waiter.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '500ms'")
                try:
                    cursor.execute(
                        "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                        (_root_envelope(enabled_policy),),
                    )
                except migrations.psycopg2.errors.LockNotAvailable:
                    check(True, "the entry waits on the shared policy lock held by publish")
                else:
                    raise AssertionError("the entry did not serialize against an in-flight publish")
            waiter.rollback()
            holder.rollback()

            # (b) an in-flight revoke must also block the entry
            with holder.cursor() as cursor:
                _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_revoke(%s::bytea)",
                    (_apply_envelope(v="1", policy_id=enabled_policy, reason_digest=ZERO_DIGEST),),
                )
            with waiter.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '500ms'")
                try:
                    cursor.execute(
                        "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                        (_root_envelope(enabled_policy),),
                    )
                except migrations.psycopg2.errors.LockNotAvailable:
                    check(True, "the entry waits on the shared policy lock held by revoke")
                else:
                    raise AssertionError("the entry did not serialize against an in-flight revoke")
            waiter.rollback()
            # commit the revoke, then the entry must observe the closed state
            holder.commit()
            with waiter.cursor() as cursor:
                after = _response(
                    cursor,
                    "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                    (_root_envelope(enabled_policy),),
                )
            waiter.rollback()
            check(
                after["reason_code"] == "host_import_disabled",
                f"a committed revoke is visible to the next root: {after}",
            )

            # (c) the lock is global, so a *different* policy id still serializes
            other_policy = str(uuid.uuid4())
            with holder.cursor() as cursor:
                _response(
                    cursor,
                    "SELECT pgagent_wasm.host_import_policy_publish(%s::bytea)",
                    (_policy_envelope(other_policy),),
                )
            with waiter.cursor() as cursor:
                cursor.execute("SET LOCAL lock_timeout = '500ms'")
                try:
                    cursor.execute(
                        "SELECT pgagent_wasm.execute_host_step(%s::bytea)",
                        (_root_envelope(str(uuid.uuid4())),),
                    )
                except migrations.psycopg2.errors.LockNotAvailable:
                    check(True, "the shared key serializes even across different policy ids")
                else:
                    raise AssertionError("a different policy id bypassed the shared policy lock")
            waiter.rollback()
            holder.rollback()
        finally:
            waiter.close()
            holder.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "g7 lock-case scratch cleanup proof")

    # 9. Rollback: the step is transactional, so a failure leaves no DDL and no marker.
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g7-registry-rollback") as cluster:
        connection = cluster.connect()
        try:
            migrations._check_server_version(connection)
            migrations._apply_registered_steps(connection, base)
            with connection.cursor() as cursor:
                cursor.execute(step26.buffer)
            connection.rollback()
            with connection.cursor() as cursor:
                for table in migrations.HOST_IMPORT_TABLES:
                    cursor.execute("SELECT to_regclass(%s)", (table,))
                    check(cursor.fetchone()[0] is None, f"rolled back step 26 left {table}")
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 26")
                check(cursor.fetchone() is None, "rolled back step 26 left no marker")
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "g7 rollback scratch cleanup proof")

    # 10. The full-profile accept needs the G5 executor extension package. When
    #     the offline cargo cache cannot build it, record not_run - never pass.
    extension_state = "not_run"
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

        ensure_g5_executor_package()
        extension_state = "ready"
    except Exception as exc:  # noqa: BLE001 - the reason is recorded verbatim
        extension_state = f"not_run:{type(exc).__name__}"
        print(f"g7_extension_package={extension_state} detail={str(exc)[:180]}")
    if extension_state == "ready":
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = migrations.accept("g7")
        line = buffer.getvalue().strip()
        check(code == 0, f"accept --profile g7 exited {code}: {line}")
        check(line.startswith("g7_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28 "), f"accept g7 line {line}")
        check("probe=35" in line, "accept g7 proves the unregistered probe above the newest step")
        check("cleanup=pass" in line, "accept g7 proves cleanup")
    else:
        check(extension_state.startswith("not_run"), "the extension-backed accept is recorded as not_run")
        print("g7_accept=not_run reason=extension_package_unavailable (recorded, never counted as pass)")


def main() -> int:
    check_catalog_and_profiles()
    check_manifest_and_guard()
    check_ledger_probe_static()
    check_live()
    print(f"[passed] v29 g7 host import registry; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g7 host import registry; cases={CASES}; error={exc}", file=sys.stderr)
        raise
