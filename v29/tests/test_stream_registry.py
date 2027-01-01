#!/usr/bin/env python3
"""V29 G8-S WP1 registry: migration 17, g8s profile, stream contract, and ACL.

This gate only proves the installable migration-17 contract. It does not
implement or claim WP2 append/CAS, cursor reads, the terminal trigger, durable
text bytes, or any production write path.
"""
from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
EXPECTED_G5_VERSIONS = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 25)
EXPECTED_VERSIONS = (1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 25)
EXPECTED_COLUMNS = {
    "run_stream_event_kinds": ("kind", "schema_id", "validator_version", "enabled"),
    "run_stream_entries": (
        "global_seq", "run_id", "stream_id", "producer_id", "producer_seq", "kind",
        "payload_ref", "payload_digest", "byte_length", "retention_class", "created_at",
    ),
    "run_stream_producers": (
        "run_id", "stream_id", "producer_id", "identity_kind", "identity_id",
        "next_seq", "last_payload_digest", "created_at",
    ),
    "run_stream_state": (
        "run_id", "principal_id", "session_id", "binding_generation", "closed",
        "terminal_global_seq", "created_at", "closed_at",
    ),
    "run_stream_payloads": (
        "payload_ref", "cas_digest", "cas_offset", "byte_length", "visibility",
        "retention_class", "created_at",
    ),
    "run_stream_retention": (
        "run_id", "stream_id", "retention_class", "earliest_global_seq",
        "latest_global_seq", "updated_at",
    ),
}
EXPECTED_KINDS = (
    ("harness.dispatched", "v29-harness-dispatched-v1", 1, True),
    ("harness.inverse", "v29-harness-inverse-v1", 1, True),
    ("harness.prepared", "v29-harness-prepared-v1", 1, True),
    ("harness.settled", "v29-harness-settled-v1", 1, True),
    ("harness.teardown", "v29-harness-teardown-v1", 1, True),
    ("harness.unknown", "v29-harness-unknown-v1", 1, True),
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


def check_static() -> None:
    entry = migrations.MIGRATION_CATALOG[17]
    check(entry.step_name == "0017_cordis_durable_run_streams", "version 17 step name")
    check(entry.domain == "cordis", "version 17 domain is cordis")
    check(entry.depends_on == (7, 9, 13), "version 17 depends on 7, 9 and 13")
    check(entry.schema_filenames == ("schema_v3_streams.sql",), "version 17 schema filename")
    check(entry.sparse is True, "version 17 is sparse")
    check(entry.deferred is False, "version 17 is executable")
    check(entry.g1_required is False, "version 17 is not a G1 requirement")
    check(20 in migrations.MIGRATION_CATALOG, "version 20 is registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "probe 35 is not registered")
    check(max(migrations.MIGRATION_CATALOG) + 1 == 35, "unknown probe is max(catalog)+1 == 35")

    check(migrations.G8S_REQUIRED_VERSIONS == EXPECTED_VERSIONS, "g8s required versions exact")
    check(
        migrations.REGISTRY_PROFILE_REQUIRED_VERSIONS["g8s"] == EXPECTED_VERSIONS,
        "g8s required profile exact",
    )
    check(
        migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g8s"] == frozenset(EXPECTED_VERSIONS),
        "g8s allowed profile exact",
    )
    check(
        migrations.G5_REQUIRED_VERSIONS == EXPECTED_G5_VERSIONS,
        "g5 remains the exact pre-17 chain plus parser-v2",
    )
    check(17 not in migrations.REGISTRY_PROFILE_ALLOWED_VERSIONS["g5"], "g5 does not allow version 17")

    from v29.cordis.migrations import MIGRATION_STEPS  # noqa: E402

    cordis = {step.version: step for step in MIGRATION_STEPS}
    check(17 in cordis, "cordis registrar declares version 17")
    check(cordis[17].step_name == "0017_cordis_durable_run_streams", "cordis registrar step name")
    check(cordis[17].schema_filename == "schema_v3_streams.sql", "cordis registrar schema file")
    check(cordis[17].domain == "cordis", "cordis registrar domain")
    check(cordis[17].depends_on == (7, 9, 13), "cordis registrar dependencies")

    registry = migrations._load_step_registry(profile="g8s")
    check(tuple(sorted(registry.steps)) == EXPECTED_VERSIONS, "g8s profile loads exactly 1-5 and 7-17")
    check(registry.steps[17].name == "0017_cordis_durable_run_streams", "g8s loads step 17")
    check(registry.steps[17].digest == migrations.G8S_STREAM_GUARDED_STEP_SHA256, "step 17 digest pin")
    migrations._check_profile_registration("g8s", set(EXPECTED_VERSIONS))
    check(True, "g8s profile registration accepts the complete chain")
    for missing in (7, 13, 16, 17):
        _expect_config_error(
            f"g8s rejects a chain missing {missing}",
            str(missing),
            lambda missing=missing: migrations._check_profile_registration(
                "g8s", set(EXPECTED_VERSIONS) - {missing}
            ),
        )
    _expect_config_error(
        "g8s rejects reserved-hole version 6",
        "reserved-hole",
        lambda: migrations._check_profile_registration("g8s", set(EXPECTED_VERSIONS) | {6}),
    )

    manifest = migrations._load_stream_guarded_manifest()
    check(manifest["schema"] == migrations.G8S_STREAM_GUARDED_SCHEMA_ID, "stream manifest schema")
    check(manifest["version"] == 17, "stream manifest version")
    check(manifest["step_name"] == "0017_cordis_durable_run_streams", "stream manifest step name")
    check(tuple(manifest["depends_on"]) == (7, 9, 13), "stream manifest depends_on")
    check(manifest["step_sha256"] == migrations.G8S_STREAM_GUARDED_STEP_SHA256, "stream manifest digest pin")
    check(manifest["step_bytes"] == len(registry.steps[17].buffer.encode("utf-8")), "stream manifest byte count")
    check(manifest["owner"] == "v29_cordis_executor", "stream manifest owner")
    check(manifest["search_path"] == "pg_catalog,v29_cordis,pg_temp", "stream manifest search_path")
    check(len(manifest["functions"]) == 5, "stream manifest declares five functions")
    check(len(manifest["tables"]) == 6, "stream manifest declares six tables")
    check(len(manifest["stream_event_kinds"]) == 6, "stream manifest declares six stream kinds")
    check(manifest["marker"]["event_kind"] == "run_stream_closed", "stream marker event kind")
    check(
        manifest["marker"]["validator"] == "v29_cordis.run_stream_closed_payload_valid",
        "stream marker validator name",
    )
    function_map = {entry["name"]: entry for entry in manifest["functions"]}
    check(
        "v29_cordis.run_stream_project_entry" in function_map,
        "stream manifest declares run_stream_project_entry",
    )
    project_acl = {entry["name"]: entry for entry in manifest["acl"]}
    check(
        project_acl["v29_cordis.run_stream_project_entry"]["execute_grantees"] == ["v29_runtime"],
        "project_entry execute grantee is runtime only",
    )

    step = registry.steps[17]
    check(
        sorted(migrations._scan_guarded_step_functions(step.buffer))
        == sorted(
            (entry["name"], entry["signature"]) for entry in manifest["functions"]
        ),
        "stream function inventory matches the manifest",
    )
    check(
        migrations._object_names(step)["tables"] == tuple(sorted(manifest["tables"])),
        "stream table inventory matches the manifest",
    )
    check(migrations._post_g1_payload_requires_guard(step.buffer), "stream step is function-bearing")
    migrations._validate_stream_guarded_step(step)
    check(True, "real step 17 passes the stream guard")

    mutated = step.buffer + "CREATE TABLE v29_cordis.stream_guard_should_not_exist (id integer);\n"
    _expect_apply_error(
        "stream guard rejects mutated bytes",
        "guard_artifact_invalid",
        lambda: migrations._validate_stream_guarded_step(
            dataclasses.replace(step, buffer=mutated, digest=migrations._sha256_text(mutated))
        ),
    )
    functionless = "CREATE TABLE v29_cordis.stream_guard_should_not_exist (id integer);\n"
    _expect_apply_error(
        "stream guard rejects a functionless step unconditionally",
        "guard_artifact_invalid",
        lambda: migrations._validate_stream_guarded_step(
            migrations.ExecutableStep(
                17,
                "0017_cordis_durable_run_streams",
                functionless,
                migrations._sha256_text(functionless),
                "test-only#functionless",
            )
        ),
    )

    def _guard_rejects_advisory_mutation(label: str, buffer: str, token: str) -> None:
        digest = migrations._sha256_text(buffer)
        patched_manifest = dict(manifest)
        patched_manifest["step_sha256"] = digest
        patched_manifest["step_bytes"] = len(buffer.encode("utf-8"))
        original_loader = migrations._load_stream_guarded_manifest
        original_pin = migrations.G8S_STREAM_GUARDED_STEP_SHA256
        try:
            migrations._load_stream_guarded_manifest = lambda: patched_manifest
            migrations.G8S_STREAM_GUARDED_STEP_SHA256 = digest
            try:
                migrations._validate_stream_guarded_step(
                    dataclasses.replace(step, buffer=buffer, digest=digest)
                )
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"{label}: reason {exc.reason}")
                check(token in str(exc), f"{label}: token {token!r} missing from {exc}")
            else:
                raise AssertionError(label + " was accepted")
        finally:
            migrations._load_stream_guarded_manifest = original_loader
            migrations.G8S_STREAM_GUARDED_STEP_SHA256 = original_pin

    advisory_line = "  PERFORM pg_advisory_xact_lock(24,1);\n"
    check(step.buffer.count(advisory_line) == 1, "stream append advisory line is unique")
    doubled = step.buffer.replace(advisory_line, advisory_line + advisory_line, 1)
    _guard_rejects_advisory_mutation(
        "stream guard rejects a second advisory lock", doubled, "advisory"
    )
    without_advisory = step.buffer.replace(advisory_line, "", 1)
    append_start = step.buffer.index("CREATE FUNCTION v29_cordis.run_stream_append")
    append_part = without_advisory[append_start:]
    absolute_after_lock = append_start + append_part.index("FOR UPDATE;") + len("FOR UPDATE;") + 1
    moved_after_lock = (
        without_advisory[:absolute_after_lock] + advisory_line + without_advisory[absolute_after_lock:]
    )
    _guard_rejects_advisory_mutation(
        "stream guard rejects advisory after a row lock", moved_after_lock, "after a row lock"
    )
    seal_revoke = "REVOKE ALL ON FUNCTION v29_cordis.seal_run_stream(uuid) FROM PUBLIC;"
    seal_end = without_advisory.rindex("END $$;", 0, without_advisory.index(seal_revoke))
    in_seal = without_advisory[:seal_end] + advisory_line + without_advisory[seal_end:]
    _guard_rejects_advisory_mutation(
        "stream guard rejects advisory outside append",
        in_seal,
        "only inside run_stream_append",
    )
    wrong_key = step.buffer.replace("pg_advisory_xact_lock(24,1)", "pg_advisory_xact_lock(24,2)", 1)
    _guard_rejects_advisory_mutation(
        "stream guard rejects a different advisory key", wrong_key, "advisory lock key"
    )

    with contextlib.redirect_stderr(io.StringIO()) as stderr_buffer:
        usage_code = migrations.main(["accept", "--profile", "g4r"])
    check(usage_code == 2 and "usage:" in stderr_buffer.getvalue(), "g4r remains outside accept profiles")


def _columns(cursor, table: str) -> tuple[tuple[str, bool], ...]:
    cursor.execute(
        """
        SELECT a.attname, a.attnotnull
        FROM pg_attribute AS a
        JOIN pg_class AS c ON c.oid = a.attrelid
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = 'v29_cordis' AND c.relname = %s
          AND a.attnum > 0 AND NOT a.attisdropped
        ORDER BY a.attnum
        """,
        (table,),
    )
    return tuple((str(name), bool(notnull)) for name, notnull in cursor.fetchall())


def _assert_schema(cursor) -> None:
    for table, expected in EXPECTED_COLUMNS.items():
        observed = _columns(cursor, table)
        check(tuple(name for name, _notnull in observed) == expected, f"{table} column inventory")
        if table == "run_stream_retention":
            notnull = {name: value for name, value in observed}
            check(notnull["earliest_global_seq"] is False, "retention earliest watermark is nullable")
            check(notnull["latest_global_seq"] is False, "retention latest watermark is nullable")

    cursor.execute(
        """
        SELECT conname, contype
        FROM pg_constraint
        WHERE conrelid = 'v29_cordis.run_stream_entries'::regclass
        ORDER BY conname
        """
    )
    constraints = dict(cursor.fetchall())
    check(constraints.get("run_stream_entries_pkey") == "p", "run_stream_entries global_seq primary key")
    check(constraints.get("run_stream_entries_event_fk") == "f", "run_stream_entries events foreign key")
    check(constraints.get("run_stream_entries_kind_fk") == "f", "run_stream_entries kind foreign key")
    check(constraints.get("run_stream_entries_dedupe_unique") == "u", "run_stream_entries producer dedupe unique")

    cursor.execute(
        "SELECT kind, schema_id, validator_version, enabled FROM v29_cordis.run_stream_event_kinds ORDER BY kind"
    )
    rows = tuple(cursor.fetchall())
    check(rows == EXPECTED_KINDS, f"stream kind registry rows {rows}")


def _assert_acl(cursor) -> None:
    tables = tuple(EXPECTED_COLUMNS)
    cursor.execute(
        """
        SELECT c.relname, pg_get_userbyid(c.relowner),
               has_table_privilege('v29_runtime', c.oid, 'SELECT'),
               has_table_privilege('v29_runtime', c.oid, 'INSERT'),
               has_table_privilege('v29_runtime', c.oid, 'UPDATE'),
               has_table_privilege('v29_runtime', c.oid, 'DELETE'),
               has_table_privilege('v29_readonly', c.oid, 'SELECT'),
               has_table_privilege('v29_loader_admin', c.oid, 'SELECT'),
               has_table_privilege('v29_loader_admin', c.oid, 'INSERT'),
               (SELECT count(*) FROM aclexplode(COALESCE(c.relacl, acldefault('r', c.relowner))) acl
                 WHERE acl.grantee = 0)
        FROM pg_class AS c
        JOIN pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = 'v29_cordis' AND c.relname = ANY(%s)
        ORDER BY c.relname
        """,
        (list(tables),),
    )
    rows = cursor.fetchall()
    check(len(rows) == len(tables), "stream table ACL rows count")
    for name, owner, runtime_select, runtime_insert, runtime_update, runtime_delete, readonly_select, loader_select, loader_insert, public_rows in rows:
        check(owner == "v29_cordis_executor", f"{name} owner is the cordis executor")
        check(bool(runtime_select), f"{name} runtime SELECT")
        check(not runtime_insert, f"{name} runtime INSERT is denied")
        check(not runtime_update, f"{name} runtime UPDATE is denied")
        check(not runtime_delete, f"{name} runtime DELETE is denied")
        check(bool(readonly_select), f"{name} readonly SELECT")
        check(not loader_select, f"{name} loader SELECT is denied")
        check(not loader_insert, f"{name} loader INSERT is denied")
        check(int(public_rows) == 0, f"{name} PUBLIC table privilege is absent")

    functions = tuple(entry["name"].rsplit(".", 1)[-1] for entry in migrations._load_stream_guarded_manifest()["functions"])
    cursor.execute(
        """
        SELECT p.proname, pg_get_userbyid(p.proowner), p.prosecdef, p.proconfig, p.prosrc,
               has_function_privilege('v29_runtime', p.oid, 'EXECUTE'),
               has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'),
               (SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl
                 WHERE acl.grantee = 0)
        FROM pg_proc AS p
        JOIN pg_namespace AS n ON n.oid = p.pronamespace
        WHERE n.nspname = 'v29_cordis' AND p.proname = ANY(%s)
        ORDER BY p.proname
        """,
        (list(functions),),
    )
    rows = cursor.fetchall()
    check(len(rows) == 5, "stream function ACL rows count")
    for name, owner, security_definer, config, source, runtime_execute, loader_execute, public_rows in rows:
        check(owner == "v29_cordis_executor", f"{name} owner is the cordis executor")
        check(
            bool(security_definer) == (name in {"seal_run_stream", "run_stream_append", "run_stream_project_entry"}),
            f"{name} security definer flag",
        )
        config_text = " ".join(config or ())
        check(
            all(part in config_text for part in ("pg_catalog", "v29_cordis", "pg_temp")),
            f"{name} fixed search_path",
        )
        check(
            bool(runtime_execute) == (name == "run_stream_project_entry"),
            f"{name} runtime EXECUTE matches the controlled projection grant",
        )
        check(not loader_execute, f"{name} loader EXECUTE is denied")
        check(int(public_rows) == 0, f"{name} PUBLIC EXECUTE is absent")
        if name == "seal_run_stream":
            check("pg_advisory" not in str(source).lower(), "seal_run_stream does not take an advisory lock")
        if name == "run_stream_project_entry":
            check("pg_advisory" not in str(source).lower(), "run_stream_project_entry does not take an advisory lock")


def _assert_marker_validator(cursor) -> None:
    marker_run = str(uuid.uuid4())
    valid = json.dumps({"v": 1, "run_id": marker_run, "terminal_global_seq": 7})
    cursor.execute("SELECT v29_cordis.run_stream_closed_payload_valid(%s::jsonb)", (valid,))
    check(cursor.fetchone() == (True,), "marker validator accepts the exact v1 marker payload")
    for label, payload in (
        ("missing field", {"v": 1, "run_id": marker_run}),
        ("extra field", {"v": 1, "run_id": marker_run, "terminal_global_seq": 7, "extra": True}),
        ("wrong version", {"v": 2, "run_id": marker_run, "terminal_global_seq": 7}),
        ("zero sequence", {"v": 1, "run_id": marker_run, "terminal_global_seq": 0}),
        ("bad uuid", {"v": 1, "run_id": "not-a-uuid", "terminal_global_seq": 7}),
    ):
        cursor.execute("SELECT v29_cordis.run_stream_closed_payload_valid(%s::jsonb)", (json.dumps(payload),))
        check(cursor.fetchone() == (False,), f"marker validator rejects {label}")


def _create_run_fixture(cursor) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    scope_id = uuid.uuid4()
    install_id = uuid.uuid4()
    fiber_id = uuid.uuid4()
    episode_id = uuid.uuid4()
    digest = "a" * 64
    cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(scope_id),))
    cursor.execute(
        """
        INSERT INTO v29_cordis.installs
          (install_id, scope_id, identity, version, manifest, manifest_digest,
           contracts, contracts_digest, logical_artifact_id, artifact_kind, state)
        VALUES (%s, %s, 'stream-test', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
        """,
        (str(install_id), str(scope_id), digest, digest, digest),
    )
    cursor.execute(
        "INSERT INTO v29_cordis.fibers (fiber_id, install_id, scope_id) VALUES (%s, %s, %s)",
        (str(fiber_id), str(install_id), str(scope_id)),
    )
    cursor.execute(
        "INSERT INTO v29_cordis.episodes (episode_id, fiber_id, epoch, state) VALUES (%s, %s, 0, 'active')",
        (str(episode_id), str(fiber_id)),
    )
    return scope_id, fiber_id, episode_id


def _create_run(cursor, fixture: tuple[uuid.UUID, uuid.UUID, uuid.UUID], *, status: str, ended: bool) -> uuid.UUID:
    scope_id, fiber_id, episode_id = fixture
    run_id = uuid.uuid4()
    if ended:
        cursor.execute(
            """
            INSERT INTO v29_cordis.runs
              (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps, ended_at)
            VALUES (%s, %s, %s, %s, %s, 0, clock_timestamp())
            """,
            (str(run_id), str(fiber_id), str(episode_id), str(scope_id), status),
        )
    else:
        cursor.execute(
            """
            INSERT INTO v29_cordis.runs
              (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps)
            VALUES (%s, %s, %s, %s, %s, 0)
            """,
            (str(run_id), str(fiber_id), str(episode_id), str(scope_id), status),
        )
    return run_id


def _insert_state(cursor, run_id: uuid.UUID) -> None:
    cursor.execute(
        """
        INSERT INTO v29_cordis.run_stream_state
          (run_id, principal_id, session_id, binding_generation, closed)
        VALUES (%s, 'stream-test-principal', %s, 1, false)
        """,
        (str(run_id), str(uuid.uuid4())),
    )


def _assert_seal(cursor) -> None:
    fixture = _create_run_fixture(cursor)
    terminal_run = _create_run(cursor, fixture, status="terminal_success", ended=True)
    _insert_state(cursor, terminal_run)
    cursor.execute("SELECT v29_cordis.run_stream_is_sealed(%s)", (str(terminal_run),))
    check(cursor.fetchone() == (False,), "new stream state is not sealed")
    cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(terminal_run),))
    sealed = cursor.fetchone()[0]
    check(isinstance(sealed, int) and sealed > 0, f"seal_run_stream returned {sealed}")
    cursor.execute(
        """
        SELECT closed, terminal_global_seq, closed_at IS NOT NULL
        FROM v29_cordis.run_stream_state WHERE run_id = %s
        """,
        (str(terminal_run),),
    )
    state = cursor.fetchone()
    check(state[0] is True and state[1] == sealed and state[2] is True, f"sealed stream state {state}")
    cursor.execute("SELECT v29_cordis.run_stream_is_sealed(%s)", (str(terminal_run),))
    check(cursor.fetchone() == (True,), "sealed stream state reports sealed")
    cursor.execute(
        """
        SELECT global_seq, entity_type, entity_id, entity_seq, event_kind, effect_id, payload, payload_digest
        FROM v29_cordis.events
        WHERE entity_type = 'run' AND entity_id = %s AND event_kind = 'run_stream_closed'
        """,
        (str(terminal_run),),
    )
    markers = cursor.fetchall()
    check(len(markers) == 1, f"seal created {len(markers)} marker events")
    global_seq, entity_type, entity_id, entity_seq, event_kind, effect_id, payload, payload_digest = markers[0]
    check(global_seq == sealed, "marker global_seq equals terminal_global_seq")
    check(entity_type == "run" and str(entity_id) == str(terminal_run), "marker entity binding")
    check(entity_seq >= 1, "marker entity_seq positive")
    check(event_kind == "run_stream_closed" and effect_id is None, "marker event kind and effect binding")
    check(
        set(payload) == {"v", "run_id", "terminal_global_seq"},
        f"marker payload keys {sorted(payload)}",
    )
    check(payload["v"] == 1 and payload["run_id"] == str(terminal_run), "marker payload identity")
    check(payload["terminal_global_seq"] == sealed, "marker payload high watermark")
    cursor.execute(
        "SELECT encode(sha256(convert_to(v29_cordis.canonical_json(%s::jsonb), 'UTF8')), 'hex')",
        (json.dumps(payload),),
    )
    check(cursor.fetchone()[0] == payload_digest, "marker payload digest is canonical")
    cursor.execute("SELECT count(*) FROM v29_cordis.run_stream_entries WHERE run_id = %s", (str(terminal_run),))
    check(cursor.fetchone()[0] == 0, "marker is event-only and not a stream entry")
    cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(terminal_run),))
    check(cursor.fetchone()[0] == sealed, "seal_run_stream is idempotent")
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.events WHERE entity_type = 'run' AND entity_id = %s AND event_kind = 'run_stream_closed'",
        (str(terminal_run),),
    )
    check(cursor.fetchone()[0] == 1, "idempotent seal creates no second marker")

    running_run = _create_run(cursor, fixture, status="running", ended=False)
    _insert_state(cursor, running_run)
    cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(running_run),))
    check(cursor.fetchone()[0] is None, "non-terminal run is not sealed")
    cursor.execute("SELECT count(*) FROM v29_cordis.run_stream_state WHERE run_id = %s AND closed = false", (str(running_run),))
    check(cursor.fetchone()[0] == 1, "non-terminal run state stays open")

    stateless_run = _create_run(cursor, fixture, status="terminal_failure", ended=True)
    cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(stateless_run),))
    check(cursor.fetchone()[0] is None, "terminal run without a stream state is not sealed")
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.events WHERE entity_type = 'run' AND entity_id = %s",
        (str(stateless_run),),
    )
    check(cursor.fetchone()[0] == 0, "no marker is invented without a stream state")


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g8s")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-stream-registry") as cluster:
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
            with connection.cursor() as cursor:
                _assert_schema(cursor)
                _assert_acl(cursor)
                _assert_marker_validator(cursor)
                _assert_seal(cursor)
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
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "stream registry scratch cleanup proof")

    bad_sql = "CREATE TABLE v29_cordis.stream_guard_should_not_exist (id integer);\n"
    bad_step = dataclasses.replace(
        registry.steps[17],
        buffer=bad_sql,
        digest=migrations._sha256_text(bad_sql),
    )
    bad_registry = dataclasses.replace(
        registry,
        steps={**registry.steps, 17: bad_step},
    )
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g8s-stream-guard") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"guard negative server version {version_num}")
            try:
                migrations._apply_registered_steps(connection, bad_registry)
            except migrations.MigrationApplyError as exc:
                check(exc.reason == "guard_artifact_invalid", f"functionless step 17 reason {exc.reason}")
            else:
                raise AssertionError("functionless step 17 was accepted")
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regclass('v29_cordis.stream_guard_should_not_exist')")
                check(cursor.fetchone()[0] is None, "functionless step 17 created no table")
                cursor.execute("SELECT 1 FROM v29_migrations.schema_migrations WHERE version = 17")
                check(cursor.fetchone() is None, "functionless step 17 wrote no marker")
            connection.rollback()
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "stream guard scratch cleanup proof")


def main() -> int:
    check_static()
    check_live()
    print(f"[passed] v29 g8s stream registry; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g8s stream registry; cases={CASES}; error={exc}", file=sys.stderr)
        raise
