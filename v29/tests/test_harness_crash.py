#!/usr/bin/env python3
"""V29 G5H H1-03: crash windows, sealed audit, legacy injection and replay order.

This gate only adds tests.  It uses a disposable PostgreSQL 18.4 scratch
cluster and exercises migration 18's narrow ``harness_event_append`` writer,
the read-only ``harness_attempt_fold`` and migration 17's
``run_stream_project_entry`` seam.  It never calls a provider or the network.

Coverage map:

* A (CR-01..CR-14 testable subset): transaction rollback, prepared fold,
  terminal projection rollback, ACK-loss replay, orphan event rollback,
  unknown + late audit, inverse_started fold, teardown failure debt reference,
  and allocator/event/entry failure rollback.
* B: sealed normal append vs sealed events-only audit vs unsealed late audit.
* C: legacy ``advance`` cannot construct Harness events, direct event DML is
  denied, validator negatives and narrow-writer EXECUTE authorization.
* D: replay order baseline for D-G5H-14 (claim/fence check before slot replay).
* E: two-connection slot race and seal-vs-append race without half entries.
"""
from __future__ import annotations

import json
import sys
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402

CASES = 0
TERMINAL_STATUSES = frozenset({
    "terminal_success", "terminal_failure", "terminal_cancelled", "terminal_blocked",
})
HARNESS_EVENT_KINDS = (
    "harness.prepared",
    "harness.dispatched",
    "harness.settled",
    "harness.unknown",
    "harness.inverse_started",
    "harness.inverse_done",
    "harness.torn_down",
)
CR_WINDOWS = {
    "CR-01": ("tested", "prepared commit rollback leaves no event/allocator"),
    "CR-02": ("tested", "prepared committed without follow-up folds as prepared"),
    "CR-03": ("partial", "writer T2 terminal rollback tested; real G5 receipt composition is H2"),
    "CR-04": ("partial", "terminal commit + ACK-loss replay tested; real execute_step is H2"),
    "CR-05": ("partial", "orphan event rollback/project_entry failure tested; G5 receipt association is H2"),
    "CR-06": ("not_applicable", "no external obligation writer/table in migration 18"),
    "CR-07": ("not_applicable", "no V25 boundary/execution writer in migration 18"),
    "CR-08": ("not_applicable", "no SettlementProjectionWriter in migration 18"),
    "CR-09": ("not_applicable", "no V25 ToolResultRecord writer in migration 18"),
    "CR-10": ("tested", "unknown then late audit is events-only and keeps outcome unknown"),
    "CR-11": ("tested", "inverse_started fold stays pending without auto inverse"),
    "CR-12": ("partial", "teardown failure fold/event debt reference tested; debt table writer not tested"),
    "CR-13": ("not_applicable", "no restore epoch/owner generation writer in migration 18"),
    "CR-14": ("tested", "allocator/event/entry failure rolls back the whole append"),
}


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _raw(value) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    return value


def _invoke_raw(cursor, request_bytes: bytes) -> bytes:
    cursor.execute("SELECT v29_cordis.harness_event_append(%s::bytea)", (request_bytes,))
    return _raw(cursor.fetchone()[0])


def _call(cursor, request_value) -> dict:
    request = _canonical(request_value) if isinstance(request_value, dict) else request_value
    return json.loads(_invoke_raw(cursor, request).decode("utf-8"))


def _invoke_project(cursor, request_bytes: bytes) -> bytes:
    cursor.execute("SELECT v29_cordis.run_stream_project_entry(%s::bytea)", (request_bytes,))
    return _raw(cursor.fetchone()[0])


def _project(cursor, request_value) -> dict:
    request = _canonical(request_value) if isinstance(request_value, dict) else request_value
    return json.loads(_invoke_project(cursor, request).decode("utf-8"))


def _expect(
    response: dict,
    disposition: str,
    *,
    reason=None,
    entity_seq=None,
    global_seq=None,
    event_id=None,
    label: str = "",
) -> None:
    ok = response.get("disposition") == disposition and response.get("reason") == reason
    if entity_seq is not None:
        ok = ok and response.get("entity_seq") == entity_seq
    if global_seq is not None:
        ok = ok and response.get("global_seq") == global_seq
    if event_id is not None:
        ok = ok and response.get("event_id") == event_id
    check(ok, f"{label} expected {disposition}/{reason} refs ({entity_seq},{global_seq},{event_id}); got {response}")


def _allocator(cursor) -> int:
    cursor.execute("SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true")
    return int(cursor.fetchone()[0])


def _producer_id(attempt_id) -> str:
    return f"harness:{attempt_id}"


def _state(cursor, attempt_id) -> tuple[int, int, int, int | None]:
    allocator = _allocator(cursor)
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
        (str(attempt_id),),
    )
    events = int(cursor.fetchone()[0])
    producer_id = _producer_id(attempt_id)
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
        (producer_id,),
    )
    entries = int(cursor.fetchone()[0])
    cursor.execute(
        "SELECT next_seq FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
        (producer_id,),
    )
    row = cursor.fetchone()
    producer_next = None if row is None else int(row[0])
    return allocator, events, entries, producer_next


def _create_fixture(cursor, *, policy_ref=None):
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
           contracts, contracts_digest, logical_artifact_id, artifact_kind, state, policy_ref)
        VALUES (%s, %s, 'h1-crash-test', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s,
                'wasm_component', 'installed', %s)
        """,
        (str(install_id), str(scope_id), digest, digest, digest, policy_ref),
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


def _create_run(cursor, fixture, *, status: str = "running") -> uuid.UUID:
    scope_id, fiber_id, episode_id = fixture
    run_id = uuid.uuid4()
    if status in TERMINAL_STATUSES:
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


def _insert_state(cursor, run_id) -> None:
    cursor.execute(
        """
        INSERT INTO v29_cordis.run_stream_state
          (run_id, principal_id, session_id, binding_generation, closed)
        VALUES (%s, 'h1-crash-test', %s, 1, false)
        """,
        (str(run_id), str(uuid.uuid4())),
    )


def _new_open_run(cursor, fixture) -> uuid.UUID:
    run_id = _create_run(cursor, fixture, status="running")
    _insert_state(cursor, run_id)
    return run_id


def _set_run_terminal(cursor, run_id, status: str = "terminal_success") -> None:
    cursor.execute(
        "UPDATE v29_cordis.runs SET status=%s, ended_at=clock_timestamp() WHERE run_id=%s",
        (status, str(run_id)),
    )


def _seal(cursor, run_id) -> int:
    cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(run_id),))
    return int(cursor.fetchone()[0])


def _create_effect(
    cursor,
    fixture,
    run_id=None,
    *,
    kind: str = "tool_call",
    attempt: int = 1,
    fence: int = 1,
    claim_owner: str = "v29_runtime",
    request_actor: str = "h1-crash-test",
    input_value=None,
) -> uuid.UUID:
    _scope_id, fiber_id, episode_id = fixture
    effect_id = uuid.uuid4()
    input_value = {} if input_value is None else input_value
    input_json = json.dumps(input_value)
    cursor.execute(
        "SELECT encode(sha256(convert_to(v29_cordis.canonical_json(%s::jsonb),'UTF8')),'hex')",
        (input_json,),
    )
    input_digest = cursor.fetchone()[0]
    cursor.execute(
        """
        INSERT INTO v29_cordis.effects
          (effect_id, fiber_id, episode_id, run_id, kind, status, input, input_digest,
           request_actor, claim_owner, attempt, fence, lease_until)
        VALUES (%s, %s, %s, %s, %s, 'claimed', %s::jsonb, %s,
                %s, %s, %s, %s, clock_timestamp() + interval '1 hour')
        """,
        (
            str(effect_id), str(fiber_id), str(episode_id),
            None if run_id is None else str(run_id), kind, input_json, input_digest,
            request_actor, claim_owner, attempt, fence,
        ),
    )
    return effect_id


def _base_fields(
    effect_id,
    attempt_id,
    fiber_id,
    episode_id,
    *,
    request_kind: str = "dispatch",
    attempt: int = 1,
    fence: int = 1,
    run_id=None,
    build_id=None,
    origin_effect_id=None,
    contribution_id=None,
    contribution_seq=None,
    pin_id=None,
    binding_digest: str = "b" * 64,
    request_digest: str = "c" * 64,
    input_digest: str = "d" * 64,
) -> dict:
    fields = {
        "v": 1,
        "harness_attempt_id": str(attempt_id),
        "effect_id": str(effect_id),
        "request_kind": request_kind,
        "fiber_id": str(fiber_id),
        "episode_id": str(episode_id),
        "episode_epoch": 1,
        "attempt": attempt,
        "fence": fence,
        "binding_digest": binding_digest,
        "request_digest": request_digest,
        "input_digest": input_digest,
    }
    if build_id is not None:
        fields["build_id"] = str(build_id)
    if run_id is not None:
        fields["run_id"] = str(run_id)
        fields["driving_generation"] = 1
    if request_kind == "inverse":
        fields["origin_effect_id"] = str(origin_effect_id)
        fields["contribution_id"] = str(contribution_id)
        fields["contribution_seq"] = contribution_seq
    elif request_kind == "teardown":
        fields["origin_effect_id"] = str(origin_effect_id)
    if pin_id is not None:
        fields["pin_id"] = str(pin_id)
    return fields


def _new_context(
    cursor,
    fixture,
    *,
    run_id=None,
    request_kind: str = "dispatch",
    effect_kind: str | None = None,
    effect_attempt: int = 1,
    effect_fence: int = 1,
    binding_digest: str = "b" * 64,
    build_id=None,
    origin_effect_id=None,
    contribution_id=None,
    contribution_seq=None,
    pin_id=None,
):
    if effect_kind is None:
        effect_kind = {"dispatch": "tool_call", "inverse": "inverse", "teardown": "barrier"}[request_kind]
    effect_id = _create_effect(
        cursor, fixture, run_id, kind=effect_kind, attempt=effect_attempt, fence=effect_fence
    )
    attempt_id = uuid.uuid4()
    if build_id is None:
        build_id = uuid.uuid4()
    if request_kind == "inverse":
        if origin_effect_id is None:
            origin_effect_id = uuid.uuid4()
        if contribution_id is None:
            contribution_id = uuid.uuid4()
        if contribution_seq is None:
            contribution_seq = 0
    if request_kind == "teardown" and origin_effect_id is None:
        origin_effect_id = uuid.uuid4()
    fields = _base_fields(
        effect_id,
        attempt_id,
        fixture[1],
        fixture[2],
        request_kind=request_kind,
        attempt=effect_attempt,
        fence=effect_fence,
        run_id=run_id,
        build_id=build_id,
        origin_effect_id=origin_effect_id,
        contribution_id=contribution_id,
        contribution_seq=contribution_seq,
        pin_id=pin_id,
        binding_digest=binding_digest,
    )
    return attempt_id, effect_id, fields


def _prepared(fields: dict) -> dict:
    payload = dict(fields)
    payload.update({
        "profile": "s1_wasm",
        "logical_artifact_id": str(uuid.uuid4()),
        "abi_version": "pgagent:fiber-core@1.0.0#fiber",
        "contract_digest": "e" * 64,
        "descriptor_digest": "f" * 64,
        "budget_digest": "1" * 64,
        "state_revision": 0,
    })
    if payload["request_kind"] == "inverse":
        payload["inverse_op"] = "delete_row"
        payload["inverse_digest"] = "2" * 64
    return payload


def _dispatched(fields: dict) -> dict:
    return dict(fields, execution_lane="g5")


def _settled(fields: dict, **extra) -> dict:
    payload = dict(fields)
    payload.update({"outcome": "succeeded", "audit_only": False, "output_digest": "3" * 64})
    payload.update(extra)
    return payload


def _unknown(fields: dict, *, debt_kind: str = "execution", **extra) -> dict:
    payload = dict(fields)
    payload.update({
        "reason_code": "outcome_unknown",
        "debt_id": str(uuid.uuid4()),
        "debt_kind": debt_kind,
    })
    payload.update(extra)
    return payload


def _inverse_started(fields: dict) -> dict:
    return dict(fields, inverse_op="delete_row", inverse_digest="2" * 64)


def _inverse_done(fields: dict, *, result: str = "applied", audit_only: bool = False, **extra) -> dict:
    payload = dict(fields)
    payload.update({"inverse_op": "delete_row", "result": result, "audit_only": audit_only})
    payload.update(extra)
    return payload


def _torn_down(fields: dict, *, result: str = "applied", audit_only: bool = False, **extra) -> dict:
    payload = dict(fields)
    payload.update({"result": result, "audit_only": audit_only})
    payload.update(extra)
    return payload


def _request(
    attempt_id,
    effect_id,
    expected_seq: int,
    kind: str,
    payload: dict,
    *,
    operation: str = "append",
    binding_digest: str | None = None,
    historical: str = "9" * 64,
) -> dict:
    request = {
        "v": 1,
        "operation": operation,
        "effect_id": str(effect_id),
        "harness_attempt_id": str(attempt_id),
        "expected_entity_seq": expected_seq,
        "event_kind": kind,
        "payload": payload,
        "binding_digest": payload["binding_digest"] if binding_digest is None else binding_digest,
    }
    if operation == "audit":
        request["historical_evidence_digest"] = historical
    return request


def _commit(
    cursor,
    attempt_id,
    effect_id,
    expected_seq: int,
    kind: str,
    payload: dict,
    *,
    operation: str = "append",
    binding_digest: str | None = None,
) -> dict:
    before = _allocator(cursor)
    response = _call(
        cursor,
        _request(
            attempt_id, effect_id, expected_seq, kind, payload,
            operation=operation, binding_digest=binding_digest,
        ),
    )
    ok = (
        response.get("disposition") == "committed"
        and response.get("reason") is None
        and response.get("entity_seq") == expected_seq + 1
        and response.get("global_seq") == before
        and _allocator(cursor) == before + 1
    )
    check(ok, f"commit {kind} seq {expected_seq + 1} before allocator {before}: {response}")
    return response


def _expect_no_write(
    cursor,
    attempt_id,
    request_value,
    *,
    disposition: str = "refused",
    reason: str,
    label: str = "",
) -> dict:
    before = _state(cursor, attempt_id)
    response = _call(cursor, request_value)
    after = _state(cursor, attempt_id)
    ok = (
        response.get("disposition") == disposition
        and response.get("reason") == reason
        and after == before
    )
    check(ok, f"{label} expected {disposition}/{reason} and no write; got {response}, {before}->{after}")
    return response


def _fold(cursor, attempt_id) -> dict:
    cursor.execute("SELECT v29_cordis.harness_attempt_fold(%s)", (str(attempt_id),))
    result = cursor.fetchone()[0]
    return result


def _expect_fold(cursor, attempt_id, *, late_audit=None, label: str = "", **expected) -> dict:
    result = _fold(cursor, attempt_id)
    ok = isinstance(result, dict) and result.get("integrity_error") is not True
    for key, value in expected.items():
        ok = ok and result.get(key) == value
    if late_audit is True:
        ok = ok and isinstance(result.get("late_audit"), dict)
    elif late_audit is False:
        ok = ok and result.get("late_audit") is None
    check(ok, f"{label} fold expected {expected} late_audit={late_audit}; got {result}")
    return result


def _install_fail_trigger(connection, table: str, timing: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            CREATE OR REPLACE FUNCTION public.harness_crash_test_fail()
            RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              RAISE EXCEPTION 'forced harness crash failure';
            END $$;
            """
        )
        cursor.execute(f"DROP TRIGGER IF EXISTS harness_crash_test_fail ON {table}")
        cursor.execute(
            f"CREATE TRIGGER harness_crash_test_fail {timing} ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION public.harness_crash_test_fail()"
        )
    connection.commit()


def _remove_fail_trigger(connection, table: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(f"DROP TRIGGER IF EXISTS harness_crash_test_fail ON {table}")
        cursor.execute("DROP FUNCTION IF EXISTS public.harness_crash_test_fail()")
    connection.commit()


def _expect_failure_rollback(
    connection,
    cursor,
    attempt_id,
    request_value,
    table: str,
    timing: str,
    label: str,
) -> tuple[int, int, int, int | None]:
    before = _state(cursor, attempt_id)
    _install_fail_trigger(connection, table, timing)
    failed = False
    response = None
    try:
        response = _invoke_raw(cursor, _canonical(request_value))
    except migrations.psycopg2.Error as exc:
        failed = True
        detail = str(exc)
    else:
        detail = repr(response)
    connection.rollback()
    _remove_fail_trigger(connection, table)
    after = _state(cursor, attempt_id)
    check(failed and after == before, f"{label}: failure did not roll back state {before}->{after} ({detail})")
    return before


def _open_group_login(cluster, group: str):
    login = "v29c_" + uuid.uuid4().hex[:20]
    bootstrap = cluster.connect()
    try:
        with bootstrap.cursor() as cursor:
            cursor.execute(
                migrations._STATIC_SQL(
                    "CREATE ROLE {} LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
                ).format(migrations._STATIC_IDENT(login))
            )
            cursor.execute(
                migrations._STATIC_SQL("GRANT {} TO {}").format(
                    migrations._STATIC_IDENT(group), migrations._STATIC_IDENT(login)
                )
            )
        bootstrap.commit()
    finally:
        bootstrap.close()
    return login, cluster.connect(login=login)


def _role_denied(connection, role: str, sql: str, params, label: str) -> None:
    connection.rollback()
    denied = False
    code = None
    with connection.cursor() as cursor:
        cursor.execute(f"SET ROLE {role}")
        try:
            cursor.execute(sql, params)
            cursor.fetchone()
        except migrations.psycopg2.Error as exc:
            code = exc.pgcode
            denied = code == "42501"
        connection.rollback()
        cursor.execute("RESET ROLE")
        connection.commit()
    check(denied, f"{label}: role {role} expected 42501, got {code}")


def _direct_event_insert_denied(connection, role: str, label: str) -> None:
    connection.rollback()
    denied = False
    code = None
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.events")
        before = int(cursor.fetchone()[0])
        cursor.execute(f"SET ROLE {role}")
        try:
            cursor.execute(
                """
                INSERT INTO v29_cordis.events
                  (event_id, global_seq, effect_id, entity_type, entity_id, entity_seq,
                   event_kind, payload, payload_digest)
                VALUES (gen_random_uuid(), 999999, NULL, 'harness_attempt', %s, 1,
                        'harness.prepared', '{}'::jsonb, %s)
                """,
                (str(uuid.uuid4()), "a" * 64),
            )
        except migrations.psycopg2.Error as exc:
            code = exc.pgcode
            denied = code == "42501"
        connection.rollback()
        cursor.execute("RESET ROLE")
        cursor.execute("SELECT count(*) FROM v29_cordis.events")
        after = int(cursor.fetchone()[0])
        connection.commit()
    check(denied and after == before, f"{label}: role {role} direct events INSERT expected 42501/no write, got {code}")


def check_static() -> None:
    check(
        set(CR_WINDOWS) == {f"CR-{i:02d}" for i in range(1, 15)},
        "CR-01..CR-14 are all classified",
    )
    schema_v2 = (ROOT / "v29/cordis/schema_v2.sql").read_text(encoding="utf-8")
    schema_v4 = (ROOT / "v29/cordis/schema_v4_harness.sql").read_text(encoding="utf-8")
    check("harness." not in schema_v2, "legacy schema_v2 never names a harness event kind")
    check(
        all(kind in schema_v4 for kind in HARNESS_EVENT_KINDS),
        "schema_v4 declares all seven harness event kinds",
    )
    check(
        schema_v4.count("INSERT INTO v29_cordis.events") == 1,
        "schema_v4 has exactly one authoritative events INSERT (harness_event_append)",
    )
    # D-G5H-14 baseline: the narrow writer validates the current claim/fence
    # before looking up the semantic slot and returning replay.
    claim_pos = schema_v4.index("IF v_effect.attempt IS DISTINCT FROM")
    slot_pos = schema_v4.index("v_slot_count=1")
    replay_pos = schema_v4.index("'disposition','replay'")
    check(
        claim_pos < slot_pos < replay_pos,
        "D-G5H-14 source order: claim/fence check precedes slot replay",
    )
    ledger = (ROOT / "docs/reviews/v29-g5h-deviation-ledger.md").read_text(encoding="utf-8")
    check(
        "D-G5H-14" in ledger
        and "claim/fence 校验在前" in ledger
        and "claim 失效后无法 exact replay" in ledger,
        "D-G5H-14 ledger records claim-before-replay behavior",
    )


def _check_contract(connection, registry) -> None:
    migrations._assert_g5_executor_extension_loaded(connection)
    migrations._assert_stream_contract_loaded(connection)
    migrations._assert_harness_contract_loaded(connection, registry)
    cursor = connection.cursor()
    try:
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', 'v29_cordis.harness_event_append(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_runtime', 'v29_cordis.harness_attempt_fold(uuid)', 'EXECUTE'),
                   has_function_privilege('v29_runtime', 'v29_cordis.run_stream_project_entry(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_runtime', 'v29_cordis.event_payload_valid(text,jsonb)', 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', 'v29_cordis.harness_event_append(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_readonly', 'v29_cordis.harness_event_append(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_operator', 'v29_cordis.harness_event_append(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_loader_admin', 'v29_cordis.run_stream_project_entry(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_readonly', 'v29_cordis.run_stream_project_entry(bytea)', 'EXECUTE'),
                   has_function_privilege('v29_operator', 'v29_cordis.run_stream_project_entry(bytea)', 'EXECUTE')
            """
        )
        row = cursor.fetchone()
        check(
            row == (True, True, True, False, False, False, False, False, False, False),
            f"narrow writer/read grant matrix: {row}",
        )
        cursor.execute(
            """
            SELECT bool_and(has_table_privilege(role, 'v29_cordis.events', priv) = false)
            FROM unnest(ARRAY['v29_runtime','v29_readonly','v29_loader_admin','v29_operator']) AS role,
                 unnest(ARRAY['INSERT','UPDATE','DELETE','TRUNCATE']) AS priv
            """
        )
        check(cursor.fetchone()[0] is True, "no runtime/readonly/loader/operator DML grant on events")
        cursor.execute(
            """
            SELECT has_function_privilege('v29_runtime', 'v29_cordis.validate_and_apply_delta(uuid,uuid,jsonb,jsonb,jsonb,text)', 'EXECUTE')
            """
        )
        check(cursor.fetchone()[0] is False, "runtime has no EXECUTE on legacy validate_and_apply_delta")
    finally:
        cursor.close()


def _check_cr01_rollback(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    before = _state(cursor, attempt_id)
    prepared = _prepared(fields)
    response = _call(cursor, _request(attempt_id, effect_id, 0, "harness.prepared", prepared))
    check(response.get("disposition") == "committed", f"CR-01 prepared returned committed before crash: {response}")
    connection.rollback()
    check(_state(cursor, attempt_id) == before, "CR-01 rolled-back prepared left no event/allocator/entry/producer")
    retry = _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared)
    check(
        retry.get("global_seq") == before[0] and _state(cursor, attempt_id)[1:3] == (1, 1),
        "CR-01 retry reuses the uncommitted allocator value and writes one event/entry",
    )
    connection.commit()


def _check_cr02_prepared(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    prepared = _prepared(fields)
    _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared)
    connection.commit()
    _expect_fold(
        cursor, attempt_id,
        operation="dispatch", execution_state="prepared", outcome=None,
        cleanup_result="not_applicable", last_entity_seq=1, late_audit=False,
        label="CR-02 prepared-only",
    )
    before = _state(cursor, attempt_id)
    replay = _call(cursor, _request(attempt_id, effect_id, 0, "harness.prepared", prepared))
    check(
        replay.get("disposition") == "replay" and replay.get("entity_seq") == 1
        and _state(cursor, attempt_id) == before,
        f"CR-02 prepared retry is exact replay with zero writes: {replay}",
    )
    connection.commit()
    unknown = _unknown(fields)
    _commit(cursor, attempt_id, effect_id, 1, "harness.unknown", unknown)
    connection.commit()
    _expect_fold(
        cursor, attempt_id,
        operation="dispatch", execution_state="unknown", outcome="unknown",
        cleanup_result="not_applicable", last_entity_seq=2,
        debt_ids=[unknown["debt_id"]], late_audit=False,
        label="CR-02 unknown fallback",
    )


def _check_cr03_04_terminal(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
    _commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))
    connection.commit()
    settled_payload = _settled(fields)
    request = _request(attempt_id, effect_id, 2, "harness.settled", settled_payload)
    before = _expect_failure_rollback(
        connection, cursor, attempt_id, request,
        "v29_cordis.run_stream_entries", "BEFORE INSERT",
        "CR-03 terminal projection failure",
    )
    retry = _commit(cursor, attempt_id, effect_id, 2, "harness.settled", settled_payload)
    connection.commit()
    check(
        retry.get("global_seq") == before[0] and _state(cursor, attempt_id) == (before[0] + 1, 3, 3, 4),
        "CR-03 retry committed the terminal event exactly once after rollback",
    )
    _expect_fold(
        cursor, attempt_id,
        operation="dispatch", execution_state="completed", outcome="succeeded",
        cleanup_result="not_applicable", last_entity_seq=3, late_audit=False,
        label="CR-04 committed terminal",
    )
    # CR-04: the G5 receipt/terminal transaction committed but the ACK was lost.
    before_replay = _state(cursor, attempt_id)
    replay = _call(cursor, request)
    check(
        replay.get("disposition") == "replay"
        and replay.get("entity_seq") == 3
        and replay.get("global_seq") == retry.get("global_seq")
        and replay.get("event_id") == retry.get("event_id")
        and _state(cursor, attempt_id) == before_replay,
        f"CR-04 ACK-loss retry replays the committed terminal with zero writes: {replay}",
    )
    connection.commit()


def _check_cr05_orphan(connection, cursor, fixture) -> None:
    run_id = _create_run(cursor, fixture, status="running")
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    before = _state(cursor, attempt_id)
    prepared = _prepared(fields)
    response = _call(cursor, _request(attempt_id, effect_id, 0, "harness.prepared", prepared))
    check(
        response.get("disposition") == "refused"
        and response.get("reason") == "projection_unavailable"
        and _state(cursor, attempt_id) == before,
        f"CR-05 missing stream state refused and rolled back event/allocator/entry/producer: {response}",
    )
    connection.commit()
    _insert_state(cursor, run_id)
    connection.commit()
    _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared)
    connection.commit()
    project_request = {
        "v": 1,
        "global_seq": 999999999,
        "run_id": str(run_id),
        "stream_id": f"control:{run_id}",
        "producer_id": _producer_id(attempt_id),
        "producer_seq": 1,
        "kind": "harness.prepared",
        "payload_digest": "a" * 64,
        "payload_ref": None,
        "byte_length": 0,
    }
    before_project = _state(cursor, attempt_id)
    project_response = _project(cursor, project_request)
    check(
        project_response.get("disposition") == "refused"
        and project_response.get("reason") == "event_not_found"
        and _state(cursor, attempt_id) == before_project,
        f"CR-05 orphan project_entry fails closed without entry/producer: {project_response}",
    )
    connection.commit()


def _check_cr10_late_audit(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
    _commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))
    unknown = _unknown(fields)
    _commit(cursor, attempt_id, effect_id, 2, "harness.unknown", unknown)
    connection.commit()
    before_audit = _state(cursor, attempt_id)
    audit_payload = _settled(fields, audit_only=True)
    audit_response = _commit(
        cursor, attempt_id, effect_id, 3, "harness.settled", audit_payload, operation="audit"
    )
    connection.commit()
    check(
        _state(cursor, attempt_id) == (before_audit[0] + 1, 4, before_audit[2], before_audit[3]),
        f"CR-10 late audit is events-only with no entry/producer advance: {_state(cursor, attempt_id)}",
    )
    _expect_fold(
        cursor, attempt_id,
        operation="dispatch", execution_state="unknown", outcome="unknown",
        cleanup_result="not_applicable", last_entity_seq=4,
        debt_ids=[unknown["debt_id"]], late_audit=True,
        label="CR-10 unknown outcome preserved",
    )
    before_replay = _state(cursor, attempt_id)
    replay = _call(
        cursor,
        _request(attempt_id, effect_id, 3, "harness.settled", audit_payload, operation="audit"),
    )
    check(
        replay.get("disposition") == "replay"
        and replay.get("event_id") == audit_response.get("event_id")
        and _state(cursor, attempt_id) == before_replay,
        f"CR-10 duplicate late audit replays with zero writes: {replay}",
    )
    connection.commit()
    conflict = _settled(fields, audit_only=True, output_digest="5" * 64)
    _expect_no_write(
        cursor, attempt_id,
        _request(attempt_id, effect_id, 3, "harness.settled", conflict, operation="audit"),
        disposition="conflict", reason="event_conflict", label="CR-10 conflicting late audit",
    )
    connection.commit()


def _check_cr11_inverse(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id, request_kind="inverse")
    connection.commit()
    _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
    started = _inverse_started(fields)
    _commit(cursor, attempt_id, effect_id, 1, "harness.inverse_started", started)
    connection.commit()
    _expect_fold(
        cursor, attempt_id,
        operation="inverse", execution_state="inverse_started", outcome=None,
        cleanup_result="pending", last_entity_seq=2, late_audit=False,
        label="CR-11 inverse_started crash",
    )
    before = _state(cursor, attempt_id)
    replay = _call(cursor, _request(attempt_id, effect_id, 1, "harness.inverse_started", started))
    check(
        replay.get("disposition") == "replay" and replay.get("entity_seq") == 2
        and _state(cursor, attempt_id) == before,
        f"CR-11 inverse_started retry is replay, not a duplicate inverse: {replay}",
    )
    connection.commit()
    _commit(cursor, attempt_id, effect_id, 2, "harness.inverse_done", _inverse_done(fields))
    connection.commit()
    _expect_fold(
        cursor, attempt_id,
        operation="inverse", execution_state="completed", outcome="applied",
        cleanup_result="applied", last_entity_seq=3, late_audit=False,
        label="CR-11 inverse recovery completion",
    )


def _check_cr12_teardown(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id, request_kind="teardown")
    connection.commit()
    _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
    _commit(cursor, attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))
    debt_id = str(uuid.uuid4())
    failed = _torn_down(fields, result="failed", reason_code="teardown_failed", debt_id=debt_id)
    _commit(cursor, attempt_id, effect_id, 2, "harness.torn_down", failed)
    connection.commit()
    _expect_fold(
        cursor, attempt_id,
        operation="teardown", execution_state="completed", outcome="failed",
        cleanup_result="failed", last_entity_seq=3, debt_ids=[debt_id], late_audit=False,
        label="CR-12 teardown failure debt reference",
    )
    cursor.execute(
        "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s "
        "AND event_kind='harness.torn_down' AND payload->>'result'='failed' AND payload->>'debt_id'=%s",
        (str(attempt_id), debt_id),
    )
    check(cursor.fetchone()[0] == 1, "CR-12 failed torn_down event keeps the debt reference")
    # A failed teardown without a debt reference is rejected at the event layer.
    run_id2 = _new_open_run(cursor, fixture)
    attempt2, effect2, fields2 = _new_context(cursor, fixture, run_id=run_id2, request_kind="teardown")
    connection.commit()
    _commit(cursor, attempt2, effect2, 0, "harness.prepared", _prepared(fields2))
    _commit(cursor, attempt2, effect2, 1, "harness.dispatched", _dispatched(fields2))
    connection.commit()
    bad_failed = _torn_down(fields2, result="failed", reason_code="teardown_failed")
    _expect_no_write(
        cursor, attempt2,
        _request(attempt2, effect2, 2, "harness.torn_down", bad_failed),
        reason="invalid_request", label="CR-12 failed teardown without debt",
    )
    connection.commit()


def _check_cr14_rollback(connection, cursor, fixture) -> None:
    for label, table, timing in (
        ("allocator", "v29_cordis.event_allocator", "BEFORE UPDATE"),
        ("event", "v29_cordis.events", "BEFORE INSERT"),
        ("entry", "v29_cordis.run_stream_entries", "BEFORE INSERT"),
    ):
        run_id = _new_open_run(cursor, fixture)
        attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
        connection.commit()
        prepared = _prepared(fields)
        request = _request(attempt_id, effect_id, 0, "harness.prepared", prepared)
        before = _expect_failure_rollback(
            connection, cursor, attempt_id, request, table, timing, f"CR-14 {label} failure"
        )
        retry = _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared)
        connection.commit()
        check(
            retry.get("global_seq") == before[0]
            and _state(cursor, attempt_id) == (before[0] + 1, 1, 1, 2),
            f"CR-14 {label} failure consumed no allocator and retry committed once",
        )


def _check_sealed_audit(connection, cursor, fixture) -> None:
    # Sealed normal append is refused with zero entry/producer advance.
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    prepared = _prepared(fields)
    prepared_response = _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared)
    connection.commit()
    _set_run_terminal(cursor, run_id)
    marker = _seal(cursor, run_id)
    connection.commit()
    check(isinstance(marker, int) and marker > 0, f"sealed normal: seal marker {marker}")
    before = _state(cursor, attempt_id)
    sealed = _call(cursor, _request(attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields)))
    check(
        sealed.get("disposition") == "refused"
        and sealed.get("reason") == "stream_sealed"
        and _state(cursor, attempt_id) == before,
        f"sealed normal append refused stream_sealed with zero entry/producer advance: {sealed}",
    )
    connection.commit()
    replay = _call(cursor, _request(attempt_id, effect_id, 0, "harness.prepared", prepared))
    check(
        replay.get("disposition") == "replay"
        and replay.get("event_id") == prepared_response.get("event_id")
        and _state(cursor, attempt_id) == before,
        f"sealed exact replay still returns the historical fact: {replay}",
    )
    connection.commit()

    # Sealed late audit commits events-only.
    run_id2 = _new_open_run(cursor, fixture)
    attempt2, effect2, fields2 = _new_context(cursor, fixture, run_id=run_id2)
    connection.commit()
    _commit(cursor, attempt2, effect2, 0, "harness.prepared", _prepared(fields2))
    _commit(cursor, attempt2, effect2, 1, "harness.dispatched", _dispatched(fields2))
    unknown2 = _unknown(fields2)
    _commit(cursor, attempt2, effect2, 2, "harness.unknown", unknown2)
    connection.commit()
    _set_run_terminal(cursor, run_id2, status="terminal_failure")
    marker2 = _seal(cursor, run_id2)
    connection.commit()
    check(isinstance(marker2, int) and marker2 > 0, f"sealed audit: seal marker {marker2}")
    before_audit = _state(cursor, attempt2)
    audit_payload = _settled(fields2, audit_only=True)
    _commit(cursor, attempt2, effect2, 3, "harness.settled", audit_payload, operation="audit")
    connection.commit()
    check(
        _state(cursor, attempt2) == (before_audit[0] + 1, 4, before_audit[2], before_audit[3]),
        "sealed audit committed one event and no entry/producer advance",
    )
    _expect_fold(
        cursor, attempt2,
        operation="dispatch", execution_state="unknown", outcome="unknown",
        cleanup_result="not_applicable", last_entity_seq=4,
        debt_ids=[unknown2["debt_id"]], late_audit=True,
        label="sealed audit keeps unknown outcome",
    )

    # Unsealed unknown + late audit is also events-only.
    run_id3 = _new_open_run(cursor, fixture)
    attempt3, effect3, fields3 = _new_context(cursor, fixture, run_id=run_id3)
    connection.commit()
    _commit(cursor, attempt3, effect3, 0, "harness.prepared", _prepared(fields3))
    _commit(cursor, attempt3, effect3, 1, "harness.dispatched", _dispatched(fields3))
    unknown3 = _unknown(fields3)
    _commit(cursor, attempt3, effect3, 2, "harness.unknown", unknown3)
    connection.commit()
    before3 = _state(cursor, attempt3)
    _commit(cursor, attempt3, effect3, 3, "harness.settled", _settled(fields3, audit_only=True), operation="audit")
    connection.commit()
    check(
        _state(cursor, attempt3) == (before3[0] + 1, 4, before3[2], before3[3]),
        "unsealed late audit is events-only without entry/producer advance",
    )
    _expect_fold(
        cursor, attempt3,
        operation="dispatch", execution_state="unknown", outcome="unknown",
        cleanup_result="not_applicable", last_entity_seq=4,
        debt_ids=[unknown3["debt_id"]], late_audit=True,
        label="unsealed late audit keeps unknown outcome",
    )


def _check_legacy_injection(connection, cursor, fixture, cluster, runtime_login, runtime_conn) -> None:
    # Build a claimed legacy run_start effect so the legacy advance path can
    # be probed before and after a real legacy settlement.  The shared fixture
    # install carries policy_ref='chat_tool' so the legacy run_start domain
    # validator accepts the failure path.
    legacy_effect = _create_effect(
        cursor,
        fixture,
        None,
        kind="run_start",
        attempt=1,
        fence=1,
        claim_owner=runtime_login,
        request_actor=runtime_login,
        input_value={
            "v": 1,
            "fiber_id": str(fixture[1]),
            "episode_id": str(fixture[2]),
            "contract": {"contract_version": "v1", "handler_digest": "a" * 64},
        },
    )
    connection.commit()
    cursor.execute("SELECT count(*) FROM v29_cordis.events WHERE event_kind LIKE 'harness.%'")
    harness_before = int(cursor.fetchone()[0])
    connection.commit()

    # Caller-controlled extra fields cannot smuggle harness events.
    injection = _canonical({
        "v": 1,
        "class": "failure",
        "claim": {"attempt": 1, "fence": 1, "owner": runtime_login},
        "body": {
            "v": 1,
            "error": {"code": "start_failed"},
            "events": [{
                "entity_type": "harness_attempt",
                "event_kind": "harness.prepared",
                "payload": {},
            }],
        },
    })
    with runtime_conn.cursor() as rcursor:
        rcursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (str(legacy_effect), injection))
        inject_response = json.loads(_raw(rcursor.fetchone()[0]).decode("utf-8"))
    runtime_conn.commit()
    cursor.execute("SELECT count(*) FROM v29_cordis.events WHERE event_kind LIKE 'harness.%'")
    harness_after_inject = int(cursor.fetchone()[0])
    check(
        inject_response.get("error", {}).get("code") == "invalid_outcome"
        and harness_after_inject == harness_before,
        f"legacy advance rejects harness-event body injection without writing: {inject_response}",
    )

    raw_delta = _canonical({
        "domain": [],
        "receipt": {"status": "failed"},
        "events": [{
            "entity_type": "harness_attempt",
            "entity_id": str(uuid.uuid4()),
            "event_kind": "harness.prepared",
            "payload": {},
        }],
        "successors": [],
    })
    with runtime_conn.cursor() as rcursor:
        rcursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (str(legacy_effect), raw_delta))
        delta_response = json.loads(_raw(rcursor.fetchone()[0]).decode("utf-8"))
    runtime_conn.commit()
    check(
        delta_response.get("error", {}).get("code") == "invalid_args",
        f"legacy advance rejects a raw delta request: {delta_response}",
    )

    # The real legacy settlement path commits a legacy run_refused event only.
    advance_request = _canonical({
        "v": 1,
        "class": "failure",
        "claim": {"attempt": 1, "fence": 1, "owner": runtime_login},
        "body": {"v": 1, "error": {"code": "start_failed"}},
    })
    with runtime_conn.cursor() as rcursor:
        rcursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (str(legacy_effect), advance_request))
        advance_response = json.loads(_raw(rcursor.fetchone()[0]).decode("utf-8"))
    runtime_conn.commit()
    cursor.execute(
        "SELECT event_kind FROM v29_cordis.events WHERE entity_type='run' AND entity_id=%s",
        (str(legacy_effect),),
    )
    kinds = [row[0] for row in cursor.fetchall()]
    cursor.execute("SELECT count(*) FROM v29_cordis.events WHERE event_kind LIKE 'harness.%'")
    harness_after_advance = int(cursor.fetchone()[0])
    check(
        advance_response.get("disposition") == "committed"
        and kinds == ["run_refused"]
        and harness_after_advance == harness_before,
        f"legacy advance committed only run_refused and no harness event: "
        f"{advance_response} kinds={kinds} harness={harness_after_advance}",
    )

    # Validator negatives and the unknown-kind closed set.
    valid_payload = _prepared(
        _base_fields(
            uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4(),
            run_id=None, build_id=uuid.uuid4(),
        )
    )
    with connection.cursor() as vcursor:
        vcursor.execute(
            "SELECT v29_cordis.event_payload_valid('harness.prepared', %s::jsonb)",
            (json.dumps({"v": 1}),),
        )
        check(vcursor.fetchone()[0] is False, "event_payload_valid rejects a wrong harness payload")
        vcursor.execute(
            "SELECT v29_cordis.event_payload_valid('harness.observe', %s::jsonb)",
            (json.dumps(valid_payload),),
        )
        check(vcursor.fetchone()[0] is False, "event_payload_valid rejects an unknown harness kind")
        vcursor.execute(
            "SELECT v29_cordis.event_payload_valid('harness.prepared', %s::jsonb)",
            (json.dumps(valid_payload),),
        )
        check(vcursor.fetchone()[0] is True, "event_payload_valid accepts a valid harness prepared payload")
    connection.commit()

    # Direct event DML and non-authorized EXECUTE are denied.
    role_conn = cluster.connect()
    try:
        for role in ("v29_runtime", "v29_loader_admin"):
            _direct_event_insert_denied(role_conn, role, "events INSERT")
        for role in ("v29_loader_admin", "v29_readonly"):
            _role_denied(
                role_conn, role,
                "SELECT v29_cordis.harness_event_append(%s::bytea)", (b"",),
                "harness_event_append EXECUTE",
            )
            _role_denied(
                role_conn, role,
                "SELECT v29_cordis.run_stream_project_entry(%s::bytea)", (b"",),
                "run_stream_project_entry EXECUTE",
            )
        _role_denied(
            role_conn, "v29_runtime",
            "SELECT v29_cordis.event_payload_valid(%s, %s::jsonb)",
            ("harness.prepared", "{}"),
            "event_payload_valid EXECUTE",
        )
    finally:
        role_conn.close()

    # Runtime has the narrow grants; invalid bytes are refused, not denied.
    with runtime_conn.cursor() as rcursor:
        rcursor.execute("SELECT v29_cordis.harness_event_append(%s::bytea)", (b"",))
        runtime_append = json.loads(_raw(rcursor.fetchone()[0]).decode("utf-8"))
        rcursor.execute("SELECT v29_cordis.run_stream_project_entry(%s::bytea)", (b"",))
        runtime_project = json.loads(_raw(rcursor.fetchone()[0]).decode("utf-8"))
    runtime_conn.commit()
    check(
        runtime_append.get("disposition") == "refused"
        and runtime_append.get("reason") == "invalid_request"
        and runtime_project.get("disposition") == "refused"
        and runtime_project.get("reason") == "invalid_request",
        f"runtime narrow grants reach validation: append={runtime_append} project={runtime_project}",
    )


def _check_replay_order(connection, cursor, fixture) -> None:
    run_id = _new_open_run(cursor, fixture)
    attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
    connection.commit()
    prepared = _prepared(fields)
    first = _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", prepared)
    connection.commit()
    before = _state(cursor, attempt_id)
    replay = _call(cursor, _request(attempt_id, effect_id, 0, "harness.prepared", prepared))
    check(
        replay.get("disposition") == "replay"
        and replay.get("entity_seq") == 1
        and replay.get("global_seq") == first.get("global_seq")
        and replay.get("event_id") == first.get("event_id")
        and _state(cursor, attempt_id) == before,
        f"D claim match + same payload is exact replay with zero writes: {replay}",
    )
    connection.commit()
    # Change the authoritative claim; the identical historical payload must now
    # be stale, not replay.  This is the D-G5H-14 baseline for H2.
    cursor.execute(
        "UPDATE v29_cordis.effects SET attempt=2, fence=2 WHERE effect_id=%s",
        (str(effect_id),),
    )
    connection.commit()
    _expect_no_write(
        cursor, attempt_id,
        _request(attempt_id, effect_id, 0, "harness.prepared", prepared),
        disposition="stale", reason="stale_claim",
        label="D claim changed (attempt/fence) + same payload is stale, not replay",
    )
    connection.commit()
    # Fence-only drift is also stale.
    run_id2 = _new_open_run(cursor, fixture)
    attempt2, effect2, fields2 = _new_context(
        cursor, fixture, run_id=run_id2, effect_attempt=2, effect_fence=1
    )
    connection.commit()
    prepared2 = _prepared(fields2)
    _commit(cursor, attempt2, effect2, 0, "harness.prepared", prepared2)
    connection.commit()
    cursor.execute("UPDATE v29_cordis.effects SET fence=2 WHERE effect_id=%s", (str(effect2),))
    connection.commit()
    _expect_no_write(
        cursor, attempt2,
        _request(attempt2, effect2, 0, "harness.prepared", prepared2),
        disposition="stale", reason="stale_claim",
        label="D fence mismatch + same payload is stale, not replay",
    )
    connection.commit()


def _concurrent_append(cluster, request_a: bytes, request_b: bytes):
    conn_a = cluster.connect()
    conn_b = cluster.connect()
    result: dict[str, object] = {}
    errors: list[BaseException] = []
    started = threading.Event()

    def worker() -> None:
        try:
            started.set()
            with conn_b.cursor() as cursor:
                raw = _invoke_raw(cursor, request_b)
            conn_b.commit()
            result["b_raw"] = raw
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            try:
                conn_b.rollback()
            except Exception:  # noqa: BLE001
                pass

    try:
        with conn_a.cursor() as cursor:
            raw_a = _invoke_raw(cursor, request_a)
        thread = threading.Thread(target=worker)
        thread.start()
        started_ok = started.wait(timeout=5)
        time.sleep(0.25)
        conn_a.commit()
        thread.join(timeout=20)
        check(
            started_ok and not thread.is_alive() and not errors,
            f"concurrent harness worker finished: started={started_ok} errors={errors}",
        )
        return (
            json.loads(_raw(raw_a).decode("utf-8")),
            json.loads(_raw(result["b_raw"]).decode("utf-8")),
        )
    finally:
        conn_a.close()
        conn_b.close()


def _check_concurrency(cluster, fixture) -> None:
    # Same attempt/same slot, same payload: committed + replay.
    for label, digest_b, expected_b, reason_b in (
        ("same-payload", "b" * 64, "replay", None),
        ("different-payload", "c" * 64, "conflict", "event_conflict"),
    ):
        setup = cluster.connect()
        try:
            with setup.cursor() as cursor:
                run_id = _new_open_run(cursor, fixture)
                attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
                payload_a = _prepared(fields)
                payload_b = dict(payload_a)
                payload_b["binding_digest"] = digest_b
                request_a = _canonical(_request(attempt_id, effect_id, 0, "harness.prepared", payload_a))
                request_b = _canonical(_request(attempt_id, effect_id, 0, "harness.prepared", payload_b))
                start_allocator = _allocator(cursor)
            setup.commit()
        finally:
            setup.close()
        response_a, response_b = _concurrent_append(cluster, request_a, request_b)
        check(
            response_a.get("disposition") == "committed",
            f"{label}: first connection committed: {response_a}",
        )
        check(
            response_b.get("disposition") == expected_b and response_b.get("reason") == reason_b,
            f"{label}: second connection got {expected_b}/{reason_b}: {response_b}",
        )
        verify = cluster.connect()
        try:
            with verify.cursor() as cursor:
                allocator = _allocator(cursor)
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
                    (str(attempt_id),),
                )
                events = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                entries = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT next_seq FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                producer_next = int(cursor.fetchone()[0])
                check(
                    allocator == start_allocator + 1 and events == 1
                    and entries == 1 and producer_next == 2,
                    f"{label}: one allocator/event/entry and producer next_seq=2, "
                    f"got {allocator - start_allocator}/{events}/{entries}/{producer_next}",
                )
        finally:
            verify.close()

    # Seal wins: seal holds the run row; the waiting append observes sealed.
    setup = cluster.connect()
    try:
        with setup.cursor() as cursor:
            run_id = _new_open_run(cursor, fixture)
            attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
            _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
            _set_run_terminal(cursor, run_id)
            start_allocator = _allocator(cursor)
        setup.commit()
    finally:
        setup.close()
    sealer = cluster.connect()
    appender = cluster.connect()
    result: dict[str, object] = {}
    errors: list[BaseException] = []
    started = threading.Event()

    def append_worker() -> None:
        try:
            started.set()
            with appender.cursor() as cursor:
                raw = _invoke_raw(
                    cursor,
                    _canonical(_request(attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))),
                )
            appender.commit()
            result["append"] = json.loads(_raw(raw).decode("utf-8"))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            try:
                appender.rollback()
            except Exception:  # noqa: BLE001
                pass

    try:
        with sealer.cursor() as cursor:
            cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(run_id),))
            marker = int(cursor.fetchone()[0])
        thread = threading.Thread(target=append_worker)
        thread.start()
        started_ok = started.wait(timeout=5)
        time.sleep(0.25)
        sealer.commit()
        thread.join(timeout=20)
        check(
            started_ok and not thread.is_alive() and not errors,
            f"seal-vs-append worker finished: started={started_ok} errors={errors}",
        )
        append_response = result["append"]
        check(
            append_response.get("disposition") == "refused"
            and append_response.get("reason") == "stream_sealed",
            f"seal wins: append refused stream_sealed: {append_response}",
        )
        verify = cluster.connect()
        try:
            with verify.cursor() as cursor:
                allocator = _allocator(cursor)
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
                    (str(attempt_id),),
                )
                events = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                entries = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT next_seq FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                producer_next = int(cursor.fetchone()[0])
                check(
                    marker > 0 and allocator == start_allocator + 1
                    and events == 1 and entries == 1 and producer_next == 2,
                    f"seal wins: only seal marker allocated; harness state stayed 1/1/2, "
                    f"got marker={marker} alloc={allocator - start_allocator} "
                    f"events={events} entries={entries} next={producer_next}",
                )
        finally:
            verify.close()
    finally:
        sealer.close()
        appender.close()

    # Append wins: append holds locks and commits before seal.
    setup = cluster.connect()
    try:
        with setup.cursor() as cursor:
            run_id = _new_open_run(cursor, fixture)
            attempt_id, effect_id, fields = _new_context(cursor, fixture, run_id=run_id)
            _commit(cursor, attempt_id, effect_id, 0, "harness.prepared", _prepared(fields))
            _set_run_terminal(cursor, run_id)
            start_allocator = _allocator(cursor)
        setup.commit()
    finally:
        setup.close()
    appender = cluster.connect()
    sealer = cluster.connect()
    result = {}
    errors = []
    started = threading.Event()

    def seal_worker() -> None:
        try:
            started.set()
            with sealer.cursor() as cursor:
                cursor.execute("SELECT v29_cordis.seal_run_stream(%s)", (str(run_id),))
                marker_value = cursor.fetchone()[0]
            sealer.commit()
            result["marker"] = int(marker_value)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
            try:
                sealer.rollback()
            except Exception:  # noqa: BLE001
                pass

    try:
        with appender.cursor() as cursor:
            raw = _invoke_raw(
                cursor,
                _canonical(_request(attempt_id, effect_id, 1, "harness.dispatched", _dispatched(fields))),
            )
        append_response = json.loads(_raw(raw).decode("utf-8"))
        thread = threading.Thread(target=seal_worker)
        thread.start()
        started_ok = started.wait(timeout=5)
        time.sleep(0.25)
        appender.commit()
        thread.join(timeout=20)
        check(
            started_ok and not thread.is_alive() and not errors,
            f"append-vs-seal worker finished: started={started_ok} errors={errors}",
        )
        check(
            append_response.get("disposition") == "committed"
            and result.get("marker", 0) > 0,
            f"append wins: append committed then seal succeeded: {append_response} marker={result.get('marker')}",
        )
        verify = cluster.connect()
        try:
            with verify.cursor() as cursor:
                allocator = _allocator(cursor)
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.events WHERE entity_type='harness_attempt' AND entity_id=%s",
                    (str(attempt_id),),
                )
                events = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.run_stream_entries WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                entries = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT next_seq FROM v29_cordis.run_stream_producers WHERE producer_id=%s",
                    (_producer_id(attempt_id),),
                )
                producer_next = int(cursor.fetchone()[0])
                cursor.execute(
                    "SELECT count(*) FROM v29_cordis.events WHERE entity_type='run' "
                    "AND entity_id=%s AND event_kind='run_stream_closed'",
                    (str(run_id),),
                )
                seal_markers = int(cursor.fetchone()[0])
                check(
                    allocator == start_allocator + 2
                    and events == 2 and entries == 2 and producer_next == 3
                    and seal_markers == 1,
                    f"append wins: one full entry plus one seal marker, got alloc="
                    f"{allocator - start_allocator} events={events} entries={entries} "
                    f"next={producer_next} markers={seal_markers}",
                )
        finally:
            verify.close()
    finally:
        appender.close()
        sealer.close()


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-harness-crash") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G5H_REQUIRED_VERSIONS), f"fresh applied {applied}")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            connection.commit()
            _check_contract(connection, registry)
            cursor = connection.cursor()
            try:
                fixture = _create_fixture(cursor, policy_ref="chat_tool")
                connection.commit()
                _check_cr01_rollback(connection, cursor, fixture)
                _check_cr02_prepared(connection, cursor, fixture)
                _check_cr03_04_terminal(connection, cursor, fixture)
                _check_cr05_orphan(connection, cursor, fixture)
                _check_cr10_late_audit(connection, cursor, fixture)
                _check_cr11_inverse(connection, cursor, fixture)
                _check_cr12_teardown(connection, cursor, fixture)
                _check_cr14_rollback(connection, cursor, fixture)
                _check_sealed_audit(connection, cursor, fixture)
                _check_replay_order(connection, cursor, fixture)
                runtime_login, runtime_conn = _open_group_login(cluster, "v29_runtime")
                try:
                    _check_legacy_injection(
                        connection, cursor, fixture, cluster, runtime_login, runtime_conn
                    )
                finally:
                    runtime_conn.close()
            finally:
                cursor.close()
        finally:
            connection.close()
        _check_concurrency(cluster, fixture)
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "harness crash scratch cleanup proof")


def main() -> int:
    check_static()
    check_live()
    not_applicable = [
        f"{cr}: {note}"
        for cr, (status, note) in CR_WINDOWS.items()
        if status == "not_applicable"
    ]
    for entry in not_applicable:
        print(f"[not_applicable] {entry}")
    print(f"[passed] v29 g5h harness crash; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h harness crash; cases={CASES}; error={exc}", file=sys.stderr)
        raise
