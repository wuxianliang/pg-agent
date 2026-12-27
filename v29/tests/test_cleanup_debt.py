#!/usr/bin/env python3
"""V29 G5H H4-00: narrow cleanup debt writer over migration 20.

This gate exercises ``v29_cordis.harness_record_cleanup_debt(bytea)`` on a
disposable PostgreSQL 18.4 scratch cluster.  It proves first creation,
deterministic debt ids, duplicate-request idempotency, resolved /
accepted_unknown non-reopen, closed request validation, episode/fiber/
contribution/effect/run validation, refusal semantics, authorization 42501,
absence of direct debt DML, unchanged debts schema, and the Python
``CleanupDebtPort`` request/response mapping.
"""
from __future__ import annotations

import hashlib
import json
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.runtime import harness_debt as hd  # noqa: E402

CASES = 0
RESPONSE_KEYS = frozenset({"v", "disposition", "debt_id", "reason"})
DISPOSITIONS = frozenset({"created", "existing", "refused"})
REFUSAL_REASONS = frozenset({
    "invalid_request",
    "episode_not_found",
    "fiber_mismatch",
    "episode_not_closing",
    "contribution_not_found",
    "contribution_mismatch",
    "effect_not_found",
    "effect_mismatch",
    "run_mismatch",
    "debt_conflict",
})
DIGEST_A = "a" * 64
DIGEST_B = "b" * 64


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _raw_bytes(value) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    check(isinstance(value, bytes), f"bytea value is bytes, got {type(value)}")
    return value


def _expected_debt_id(episode_id, fiber_id, effect_id, contribution_id, seq, reason_code) -> str:
    key = "|".join([
        str(episode_id),
        str(fiber_id),
        "" if effect_id is None else str(effect_id),
        "" if contribution_id is None else str(contribution_id),
        "" if seq is None else str(seq),
        reason_code,
    ])
    return str(uuid.UUID(hashlib.md5(key.encode("utf-8")).hexdigest()))


def _request(
    episode_id,
    fiber_id,
    *,
    effect_id=None,
    contribution_id=None,
    contribution_seq=None,
    reason="teardown_failed",
    evidence_digest=DIGEST_A,
):
    return {
        "v": 1,
        "episode_id": str(episode_id),
        "fiber_id": str(fiber_id),
        "effect_id": None if effect_id is None else str(effect_id),
        "contribution_id": None if contribution_id is None else str(contribution_id),
        "contribution_seq": contribution_seq,
        "reason_code": reason,
        "evidence_digest": evidence_digest,
    }


def _invoke_raw(connection, request_bytes: bytes, *, role: str = "v29_runtime") -> bytes:
    with connection.cursor() as cursor:
        cursor.execute(f"SET LOCAL ROLE {role}")
        cursor.execute("SELECT v29_cordis.harness_record_cleanup_debt(%s::bytea)", (request_bytes,))
        raw = cursor.fetchone()[0]
    connection.commit()
    return _raw_bytes(raw)


def _parse_response(raw: bytes) -> dict:
    check(isinstance(raw, bytes), f"response is bytes, got {type(raw)}")
    response = json.loads(raw.decode("utf-8"))
    check(isinstance(response, dict), "response is a JSON object")
    check(set(response) == RESPONSE_KEYS, f"response keys are closed: {sorted(response)}")
    check(response["v"] == 1, f"response version is 1: {response['v']}")
    check(response["disposition"] in DISPOSITIONS, f"response disposition is closed: {response['disposition']}")
    check(response["debt_id"] is None or hd._is_uuid(response["debt_id"]), f"response debt_id type: {response['debt_id']!r}")
    check(response["reason"] is None or response["reason"] in REFUSAL_REASONS, f"response reason closed: {response['reason']!r}")
    check(raw == _canonical(response), "response bytes are canonical JSON")
    return response


def _call(connection, payload, *, role: str = "v29_runtime") -> dict:
    request = payload if isinstance(payload, (bytes, bytearray)) else _canonical(payload)
    return _parse_response(_invoke_raw(connection, bytes(request), role=role))


def _count_debts(connection) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM v29_cordis.debts")
        count = int(cursor.fetchone()[0])
    connection.rollback()
    return count


def _debt_row(connection, debt_id):
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT kind, state, principal, fiber_id, episode_id, run_id, effect_id,
                   external_obligation_id, evidence_ref, reason_code,
                   resolved_at, resolution_ref
            FROM v29_cordis.debts WHERE debt_id=%s
            """,
            (str(debt_id),),
        )
        row = cursor.fetchone()
    connection.rollback()
    return row


def _expect_refused(connection, payload, reason: str, label: str) -> dict:
    before = _count_debts(connection)
    response = _call(connection, payload)
    check(response["disposition"] == "refused", f"{label}: disposition {response['disposition']}")
    check(response["debt_id"] is None, f"{label}: refused debt_id is null")
    check(response["reason"] == reason, f"{label}: reason {response['reason']} != {reason}")
    check(_count_debts(connection) == before, f"{label}: refusal wrote no debt")
    return response


def _expect_sqlstate(connection, sqlstate: str, label: str, fn) -> None:
    try:
        fn()
    except migrations.psycopg2.Error as exc:
        check(exc.pgcode == sqlstate, f"{label}: expected {sqlstate}, got {exc.pgcode}: {exc}")
        connection.rollback()
    else:
        raise AssertionError(label + " did not fail")


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


def _create_scope_install(cursor) -> tuple[uuid.UUID, uuid.UUID]:
    scope_id = uuid.uuid4()
    install_id = uuid.uuid4()
    cursor.execute("INSERT INTO v29_cordis.scopes (scope_id) VALUES (%s)", (str(scope_id),))
    cursor.execute(
        """
        INSERT INTO v29_cordis.installs
          (install_id, scope_id, identity, version, manifest, manifest_digest,
           contracts, contracts_digest, logical_artifact_id, artifact_kind, state)
        VALUES (%s, %s, 'h4-cleanup-debt-test', '1', '{}'::jsonb, %s, '{}'::jsonb, %s, %s, 'wasm_component', 'installed')
        """,
        (str(install_id), str(scope_id), DIGEST_A, DIGEST_B, DIGEST_A),
    )
    return scope_id, install_id


def _create_fiber(cursor, scope_id, install_id, owner_fiber_id=None, owner_episode_id=None) -> uuid.UUID:
    fiber_id = uuid.uuid4()
    cursor.execute(
        "INSERT INTO v29_cordis.fibers "
        "(fiber_id, install_id, scope_id, owner_fiber_id, owner_episode_id) "
        "VALUES (%s, %s, %s, %s, %s)",
        (
            str(fiber_id), str(install_id), str(scope_id),
            None if owner_fiber_id is None else str(owner_fiber_id),
            None if owner_episode_id is None else str(owner_episode_id),
        ),
    )
    return fiber_id


def _create_episode(cursor, fiber_id, *, state="active") -> uuid.UUID:
    episode_id = uuid.uuid4()
    if state == "closed":
        cursor.execute(
            "INSERT INTO v29_cordis.episodes (episode_id, fiber_id, epoch, state, closed_at) "
            "VALUES (%s, %s, 0, 'closed', now())",
            (str(episode_id), str(fiber_id)),
        )
    else:
        cursor.execute(
            "INSERT INTO v29_cordis.episodes (episode_id, fiber_id, epoch, state) VALUES (%s, %s, 0, %s)",
            (str(episode_id), str(fiber_id), state),
        )
    return episode_id


def _create_contribution(cursor, fiber_id, episode_id, seq: int) -> uuid.UUID:
    contribution_id = uuid.uuid4()
    cursor.execute(
        """
        INSERT INTO v29_cordis.contributions
          (contribution_id, fiber_id, episode_id, seq, kind, descriptor,
           descriptor_digest, inverse, inverse_digest, contract_version, contract_digest)
        VALUES (%s, %s, %s, %s, 'cell', '{}'::jsonb, %s, '{}'::jsonb, %s, 'h4-cleanup-v1', %s)
        """,
        (str(contribution_id), str(fiber_id), str(episode_id), seq, DIGEST_A, DIGEST_B, DIGEST_A),
    )
    return contribution_id


def _create_run(cursor, scope_id, fiber_id, episode_id) -> uuid.UUID:
    run_id = uuid.uuid4()
    cursor.execute(
        """
        INSERT INTO v29_cordis.runs
          (run_id, owner_fiber_id, owner_episode_id, scope_id, status, remaining_steps)
        VALUES (%s, %s, %s, %s, 'running', 0)
        """,
        (str(run_id), str(fiber_id), str(episode_id), str(scope_id)),
    )
    return run_id


def _create_effect(cursor, fiber_id, episode_id, run_id=None) -> uuid.UUID:
    effect_id = uuid.uuid4()
    cursor.execute(
        """
        INSERT INTO v29_cordis.effects
          (effect_id, fiber_id, episode_id, run_id, kind, status, input, input_digest,
           request_actor, attempt, fence)
        VALUES (%s, %s, %s, %s, 'inverse', 'ready', '{}'::jsonb, %s, 'h4-cleanup-test', 0, 0)
        """,
        (
            str(effect_id), str(fiber_id), str(episode_id),
            None if run_id is None else str(run_id), DIGEST_A,
        ),
    )
    return effect_id


def _create_fixture(connection) -> dict:
    with connection.cursor() as cursor:
        scope_id, install_id = _create_scope_install(cursor)
        root_fiber = _create_fiber(cursor, scope_id, install_id)
        root_episode = _create_episode(cursor, root_fiber, state="active")
        closing_fiber = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
        closed_fiber = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
        active_fiber = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
        reloading_fiber = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
        other_fiber = _create_fiber(cursor, scope_id, install_id, root_fiber, root_episode)
        closing_episode = _create_episode(cursor, closing_fiber, state="closing")
        closed_episode = _create_episode(cursor, closed_fiber, state="closed")
        active_episode = _create_episode(cursor, active_fiber, state="active")
        reloading_episode = _create_episode(cursor, reloading_fiber, state="reloading")
        other_episode = _create_episode(cursor, other_fiber, state="closing")
        closing_run = _create_run(cursor, scope_id, closing_fiber, closing_episode)
        other_run = _create_run(cursor, scope_id, other_fiber, other_episode)
        closing_contribution = _create_contribution(cursor, closing_fiber, closing_episode, 3)
        other_contribution = _create_contribution(cursor, other_fiber, other_episode, 0)
        closing_effect = _create_effect(cursor, closing_fiber, closing_episode, closing_run)
        closed_effect = _create_effect(cursor, closed_fiber, closed_episode, None)
        other_effect = _create_effect(cursor, other_fiber, other_episode, other_run)
        bad_run_effect = _create_effect(cursor, closed_fiber, closed_episode, other_run)
    connection.commit()
    return {
        "scope_id": scope_id,
        "closing_episode": closing_episode,
        "closing_fiber": closing_fiber,
        "closing_contribution": closing_contribution,
        "closing_effect": closing_effect,
        "closing_run": closing_run,
        "closed_episode": closed_episode,
        "closed_fiber": closed_fiber,
        "closed_effect": closed_effect,
        "active_episode": active_episode,
        "active_fiber": active_fiber,
        "reloading_episode": reloading_episode,
        "reloading_fiber": reloading_fiber,
        "other_episode": other_episode,
        "other_fiber": other_fiber,
        "other_contribution": other_contribution,
        "other_effect": other_effect,
        "other_run": other_run,
        "bad_run_effect": bad_run_effect,
    }


# ---------------------------------------------------------------------------
# Catalog contract
# ---------------------------------------------------------------------------


def _check_catalog_contract(connection) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_get_userbyid(p.proowner), p.prosecdef, p.provolatile, p.proconfig, "
            "pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid), l.lanname, "
            "has_function_privilege('v29_runtime', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_loader_admin', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_readonly', p.oid, 'EXECUTE'), "
            "has_function_privilege('v29_operator', p.oid, 'EXECUTE'), "
            "(SELECT count(*) FROM aclexplode(COALESCE(p.proacl, acldefault('f', p.proowner))) acl WHERE acl.grantee=0) "
            "FROM pg_proc p JOIN pg_language l ON l.oid=p.prolang "
            "WHERE p.oid=to_regprocedure('v29_cordis.harness_record_cleanup_debt(bytea)')"
        )
        row = cursor.fetchone()
        check(row is not None, "cleanup debt function exists")
        check(row[0] == "v29_cordis_executor", "function owner is executor")
        check(row[1] is True, "function is security definer")
        check(row[2] == "v", "function is volatile")
        check(row[3] is not None and row[3][0] == "search_path=pg_catalog, v29_cordis, pg_temp", f"function search_path {row[3]}")
        check(row[4] == "request bytea", "function identity arguments")
        check(row[5] == "bytea", "function returns bytea")
        check(row[6] == "plpgsql", "function language is plpgsql")
        check(row[7] is True, "runtime has EXECUTE")
        check(row[8] is False, "loader_admin lacks EXECUTE")
        check(row[9] is False, "readonly lacks EXECUTE")
        check(row[10] is False, "operator lacks EXECUTE")
        check(int(row[11]) == 0, "PUBLIC has no EXECUTE")
        cursor.execute(
            "SELECT has_table_privilege('v29_runtime', 'v29_cordis.debts', 'INSERT'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.debts', 'UPDATE'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.debts', 'DELETE')"
        )
        privileges = cursor.fetchone()
        check(privileges == (False, False, False), f"runtime lacks direct debts DML: {privileges}")
        cursor.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid='v29_cordis.debts'::regclass AND NOT tgisinternal"
        )
        check(int(cursor.fetchone()[0]) == 0, "no trigger on debts")
        cursor.execute(
            "SELECT count(*) FROM pg_constraint WHERE conrelid='v29_cordis.debts'::regclass AND contype <> 'n'"
        )
        check(int(cursor.fetchone()[0]) == 10, "debts constraint count unchanged")
        cursor.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conrelid='v29_cordis.debts'::regclass AND conname='debts_kind_closed'"
        )
        definition = str(cursor.fetchone()[0])
        check("cleanup" in definition, "debts_kind_closed still allows cleanup")
        cursor.execute(
            "SELECT count(*) FROM pg_attribute WHERE attrelid='v29_cordis.debts'::regclass "
            "AND attnum>0 AND NOT attisdropped"
        )
        check(int(cursor.fetchone()[0]) == 15, "debts column count unchanged")
    connection.rollback()


def _check_authorization(connection, fixture) -> None:
    payload = _request(
        fixture["closing_episode"], fixture["closing_fiber"],
        effect_id=fixture["closing_effect"],
        contribution_id=fixture["closing_contribution"],
        contribution_seq=3,
    )
    request = _canonical(payload)
    for role in ("v29_readonly", "v29_loader_admin", "v29_operator"):
        _expect_sqlstate(
            connection, "42501", f"{role} lacks EXECUTE",
            lambda role=role: _invoke_raw(connection, request, role=role),
        )
    # Direct DML is denied even though the function is SECURITY DEFINER.
    fixed = "00000000-0000-0000-0000-000000000001"
    for label, statement in (
        ("runtime INSERT debts denied", f"INSERT INTO v29_cordis.debts (debt_id,kind,state,principal,reason_code) VALUES ('{fixed}','cleanup','open','x','teardown_failed')"),
        ("runtime UPDATE debts denied", f"UPDATE v29_cordis.debts SET state='resolved' WHERE debt_id='{fixed}'"),
        ("runtime DELETE debts denied", f"DELETE FROM v29_cordis.debts WHERE debt_id='{fixed}'"),
    ):
        def run(statement=statement):
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL ROLE v29_runtime")
                cursor.execute(statement)
        _expect_sqlstate(connection, "42501", label, run)
    check(True, "direct debts DML denied as runtime")


# ---------------------------------------------------------------------------
# Basic creation / idempotency / deterministic ids
# ---------------------------------------------------------------------------


def _check_basic(connection, fixture) -> None:
    ep = fixture["closing_episode"]
    fb = fixture["closing_fiber"]
    ef = fixture["closing_effect"]
    ct = fixture["closing_contribution"]
    payload = _request(ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=3)
    expected_id = _expected_debt_id(ep, fb, ef, ct, 3, "teardown_failed")
    response = _call(connection, payload)
    check(response["disposition"] == "created", f"first request created: {response}")
    check(response["debt_id"] == expected_id, f"deterministic debt_id {response['debt_id']} != {expected_id}")
    check(response["reason"] is None, "created response reason is null")
    row = _debt_row(connection, expected_id)
    check(row is not None, "debt row exists")
    with connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.principal_id(session_user)::text")
        principal = str(cursor.fetchone()[0])
    connection.rollback()
    check(row[0] == "cleanup", "debt kind is cleanup")
    check(row[1] == "open", "debt state is open")
    check(row[2] == principal, f"debt principal {row[2]} != {principal}")
    check(str(row[3]) == str(fb), "debt fiber_id matches")
    check(str(row[4]) == str(ep), "debt episode_id matches")
    check(str(row[5]) == str(fixture["closing_run"]), "debt run_id derived from effect")
    check(str(row[6]) == str(ef), "debt effect_id matches")
    check(row[7] is None, "debt external_obligation_id is null")
    check(row[8] == DIGEST_A, "debt evidence_ref is the evidence digest")
    check(row[9] == "teardown_failed", "debt reason_code matches")
    check(row[10] is None and row[11] is None, "open debt has no resolution fields")
    check(_count_debts(connection) == 1, "one debt row after first request")

    # Duplicate request returns existing and writes nothing.
    again = _call(connection, payload)
    check(again["disposition"] == "existing", f"duplicate request is existing: {again}")
    check(again["debt_id"] == expected_id, "duplicate request returns same debt_id")
    check(again["reason"] is None, "existing response reason is null")
    check(_count_debts(connection) == 1, "duplicate request wrote no row")

    # Same key with a different evidence digest is still existing and does not overwrite evidence.
    changed = _request(
        ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=3,
        evidence_digest=DIGEST_B,
    )
    again_changed = _call(connection, changed)
    check(again_changed["disposition"] == "existing", "same key with new evidence is existing")
    check(again_changed["debt_id"] == expected_id, "same key with new evidence keeps debt_id")
    check(_debt_row(connection, expected_id)[8] == DIGEST_A, "existing evidence_ref is not overwritten")

    # Same identity but another closed reason code is a distinct debt.
    unknown_payload = _request(
        ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=3,
        reason="cleanup_unknown",
    )
    unknown_id = _expected_debt_id(ep, fb, ef, ct, 3, "cleanup_unknown")
    unknown_response = _call(connection, unknown_payload)
    check(unknown_response["disposition"] == "created", "cleanup_unknown creates a distinct debt")
    check(unknown_response["debt_id"] == unknown_id, "cleanup_unknown deterministic debt_id")
    check(_debt_row(connection, unknown_id)[9] == "cleanup_unknown", "cleanup_unknown reason stored")
    check(_count_debts(connection) == 2, "two debts after second reason code")

    # Different contribution_seq is a distinct debt.
    seq_payload = _request(ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=4)
    seq_id = _expected_debt_id(ep, fb, ef, ct, 4, "teardown_failed")
    seq_response = _call(connection, seq_payload)
    check(seq_response["disposition"] == "created", "different contribution_seq creates a distinct debt")
    check(seq_response["debt_id"] == seq_id, "different contribution_seq deterministic debt_id")
    check(_count_debts(connection) == 3, "three debts after distinct seq")

    # Null contribution and null effect are accepted and deterministic.
    null_payload = _request(ep, fb)
    null_id = _expected_debt_id(ep, fb, None, None, None, "teardown_failed")
    null_response = _call(connection, null_payload)
    check(null_response["disposition"] == "created", "null effect/contribution creates a debt")
    check(null_response["debt_id"] == null_id, "null effect/contribution deterministic debt_id")
    null_row = _debt_row(connection, null_id)
    check(null_row[5] is None and null_row[6] is None, "null effect leaves run_id and effect_id null")
    check(_count_debts(connection) == 4, "four debts after null effect/contribution")

    # Contribution without seq and seq without contribution are both accepted.
    no_seq_payload = _request(ep, fb, effect_id=ef, contribution_id=ct)
    no_seq_id = _expected_debt_id(ep, fb, ef, ct, None, "teardown_failed")
    no_seq_response = _call(connection, no_seq_payload)
    check(no_seq_response["disposition"] == "created", "contribution without seq creates a debt")
    check(no_seq_response["debt_id"] == no_seq_id, "contribution without seq deterministic debt_id")
    seq_only_payload = _request(ep, fb, contribution_seq=7)
    seq_only_id = _expected_debt_id(ep, fb, None, None, 7, "teardown_failed")
    seq_only_response = _call(connection, seq_only_payload)
    check(seq_only_response["disposition"] == "created", "seq without contribution creates a debt")
    check(seq_only_response["debt_id"] == seq_only_id, "seq without contribution deterministic debt_id")
    check(_count_debts(connection) == 6, "six debts after independent contribution fields")

    # Closed episode with an effect that has no run writes run_id NULL.
    closed_payload = _request(
        fixture["closed_episode"], fixture["closed_fiber"],
        effect_id=fixture["closed_effect"],
    )
    closed_id = _expected_debt_id(
        fixture["closed_episode"], fixture["closed_fiber"],
        fixture["closed_effect"], None, None, "teardown_failed",
    )
    closed_response = _call(connection, closed_payload)
    check(closed_response["disposition"] == "created", "closed episode creates a debt")
    check(closed_response["debt_id"] == closed_id, "closed episode deterministic debt_id")
    closed_row = _debt_row(connection, closed_id)
    check(closed_row[1] == "open", "closed episode debt is open")
    check(closed_row[5] is None, "effect without run leaves run_id null")
    check(_count_debts(connection) == 7, "seven debts after closed episode")

    # Effect with a run writes the validated run_id.
    run_row = _debt_row(connection, expected_id)
    check(str(run_row[5]) == str(fixture["closing_run"]), "effect run_id is written when safe")


def _check_resolution_states(connection, fixture) -> None:
    ep = fixture["closing_episode"]
    fb = fixture["closing_fiber"]
    ef = fixture["closing_effect"]
    ct = fixture["closing_contribution"]

    # resolved debt is returned as existing and never reopened.
    resolved_payload = _request(
        ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=3,
        reason="teardown_failed", evidence_digest=DIGEST_B,
    )
    resolved_id = _expected_debt_id(ep, fb, ef, ct, 3, "teardown_failed")
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_cordis.debts SET state='resolved', resolved_at=now(), resolution_ref='resolved-test' "
            "WHERE debt_id=%s",
            (resolved_id,),
        )
    connection.commit()
    resolved_response = _call(connection, resolved_payload)
    check(resolved_response["disposition"] == "existing", "resolved debt returns existing")
    check(resolved_response["debt_id"] == resolved_id, "resolved debt keeps debt_id")
    row = _debt_row(connection, resolved_id)
    check(row[1] == "resolved", "resolved debt is not reopened")
    check(row[10] is not None and row[11] == "resolved-test", "resolved fields are preserved")
    check(_count_debts(connection) == 7, "resolved replay wrote no row")

    # accepted_unknown debt is returned as existing and never reopened.
    accepted_payload = _request(
        ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=5,
        reason="cleanup_unknown",
    )
    accepted_id = _expected_debt_id(ep, fb, ef, ct, 5, "cleanup_unknown")
    created = _call(connection, accepted_payload)
    check(created["disposition"] == "created", "accepted_unknown fixture created")
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_cordis.debts SET state='accepted_unknown', resolved_at=now(), resolution_ref='accepted-test' "
            "WHERE debt_id=%s",
            (accepted_id,),
        )
    connection.commit()
    accepted_response = _call(connection, accepted_payload)
    check(accepted_response["disposition"] == "existing", "accepted_unknown returns existing")
    check(accepted_response["debt_id"] == accepted_id, "accepted_unknown keeps debt_id")
    accepted_row = _debt_row(connection, accepted_id)
    check(accepted_row[1] == "accepted_unknown", "accepted_unknown is not reopened")
    check(accepted_row[10] is not None and accepted_row[11] == "accepted-test", "accepted_unknown fields preserved")
    check(_count_debts(connection) == 8, "accepted_unknown replay wrote no row")

    # reconciling debt stays reconciling.
    reconciling_payload = _request(
        ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=6,
    )
    reconciling_id = _expected_debt_id(ep, fb, ef, ct, 6, "teardown_failed")
    created = _call(connection, reconciling_payload)
    check(created["disposition"] == "created", "reconciling fixture created")
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_cordis.debts SET state='reconciling' WHERE debt_id=%s",
            (reconciling_id,),
        )
    connection.commit()
    reconciling_response = _call(connection, reconciling_payload)
    check(reconciling_response["disposition"] == "existing", "reconciling debt returns existing")
    check(_debt_row(connection, reconciling_id)[1] == "reconciling", "reconciling debt state is preserved")
    check(_count_debts(connection) == 9, "reconciling replay wrote no row")

    # A colliding row of another kind is refused instead of returned as cleanup.
    conflict_episode = fixture["other_episode"]
    conflict_fiber = fixture["other_fiber"]
    conflict_id = _expected_debt_id(
        conflict_episode, conflict_fiber, None, None, None, "teardown_failed",
    )
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.debts
              (debt_id, kind, state, principal, fiber_id, episode_id, reason_code)
            VALUES (%s, 'execution', 'open', 'conflict-principal', %s, %s, 'teardown_failed')
            """,
            (conflict_id, str(conflict_fiber), str(conflict_episode)),
        )
    connection.commit()
    _expect_refused(
        connection,
        _request(conflict_episode, conflict_fiber),
        "debt_conflict",
        "colliding non-cleanup debt is refused",
    )
    check(_debt_row(connection, conflict_id)[0] == "execution", "conflicting row is untouched")


def _check_deterministic_ids(connection, fixture) -> None:
    ep = fixture["closing_episode"]
    fb = fixture["closing_fiber"]
    ef = fixture["closing_effect"]
    ct = fixture["closing_contribution"]
    cases = [
        (ep, fb, ef, ct, 3, "teardown_failed"),
        (ep, fb, ef, ct, 3, "cleanup_unknown"),
        (ep, fb, ef, None, 3, "teardown_failed"),
        (ep, fb, None, ct, 3, "teardown_failed"),
        (ep, fb, None, None, None, "cleanup_unknown"),
        (fixture["closed_episode"], fixture["closed_fiber"], fixture["closed_effect"], None, None, "teardown_failed"),
    ]
    ids = set()
    for index, (episode, fiber, effect, contribution, seq, reason) in enumerate(cases):
        expected = _expected_debt_id(episode, fiber, effect, contribution, seq, reason)
        response = _call(
            connection,
            _request(
                episode, fiber, effect_id=effect, contribution_id=contribution,
                contribution_seq=seq, reason=reason,
            ),
        )
        check(response["disposition"] in ("created", "existing"), f"deterministic case {index} accepted")
        check(response["debt_id"] == expected, f"deterministic case {index} debt_id")
        ids.add(response["debt_id"])
    check(len(ids) == len(cases), "different keys produce different debt ids")
    # Replaying every case returns the same id.
    for index, (episode, fiber, effect, contribution, seq, reason) in enumerate(cases):
        expected = _expected_debt_id(episode, fiber, effect, contribution, seq, reason)
        response = _call(
            connection,
            _request(
                episode, fiber, effect_id=effect, contribution_id=contribution,
                contribution_seq=seq, reason=reason,
            ),
        )
        check(response["disposition"] == "existing", f"deterministic replay {index} existing")
        check(response["debt_id"] == expected, f"deterministic replay {index} debt_id")


# ---------------------------------------------------------------------------
# Validation and semantic refusals
# ---------------------------------------------------------------------------


def _check_request_validation(connection, fixture) -> None:
    ep = fixture["closing_episode"]
    fb = fixture["closing_fiber"]
    ef = fixture["closing_effect"]
    ct = fixture["closing_contribution"]
    base = _request(ep, fb, effect_id=ef, contribution_id=ct, contribution_seq=3)
    base_bytes = _canonical(base)
    check(base_bytes == _canonical(json.loads(base_bytes.decode())), "base request is canonical")

    # Byte-level invalid requests.
    for label, raw in (
        ("empty request", b""),
        ("malformed JSON", b"{"),
        ("non-object JSON", b"[]"),
        ("non-canonical JSON", base_bytes.replace(b",", b", ", 1)),
        ("oversized request", b" " * (1_048_576 + 1)),
    ):
        _expect_refused(connection, raw, "invalid_request", label)
    null_response = _parse_response(_invoke_raw(connection, None))
    check(null_response["disposition"] == "refused", "null bytea request is refused")
    check(null_response["reason"] == "invalid_request", "null bytea request reason")

    # Missing keys.
    for key in (
        "v", "episode_id", "fiber_id", "effect_id", "contribution_id",
        "contribution_seq", "reason_code", "evidence_digest",
    ):
        payload = dict(base)
        payload.pop(key)
        _expect_refused(connection, payload, "invalid_request", f"missing {key}")

    # Extra key.
    payload = dict(base)
    payload["run_id"] = str(uuid.uuid4())
    _expect_refused(connection, payload, "invalid_request", "extra run_id key")

    # Version and field type validation.
    for label, mutate in (
        ("v=2", lambda p: p.__setitem__("v", 2)),
        ("v=string", lambda p: p.__setitem__("v", "1")),
        ("v=null", lambda p: p.__setitem__("v", None)),
        ("episode_id uppercase", lambda p: p.__setitem__("episode_id", str(ep).upper())),
        ("episode_id non-uuid", lambda p: p.__setitem__("episode_id", "not-a-uuid")),
        ("fiber_id non-uuid", lambda p: p.__setitem__("fiber_id", "not-a-uuid")),
        ("effect_id non-uuid", lambda p: p.__setitem__("effect_id", "not-a-uuid")),
        ("contribution_id non-uuid", lambda p: p.__setitem__("contribution_id", "not-a-uuid")),
        ("reason other", lambda p: p.__setitem__("reason_code", "other")),
        ("reason empty", lambda p: p.__setitem__("reason_code", "")),
        ("reason number", lambda p: p.__setitem__("reason_code", 1)),
        ("reason null", lambda p: p.__setitem__("reason_code", None)),
        ("evidence uppercase", lambda p: p.__setitem__("evidence_digest", DIGEST_A.upper())),
        ("evidence short", lambda p: p.__setitem__("evidence_digest", "a" * 63)),
        ("evidence long", lambda p: p.__setitem__("evidence_digest", "a" * 65)),
        ("evidence nonhex", lambda p: p.__setitem__("evidence_digest", "g" * 64)),
        ("evidence number", lambda p: p.__setitem__("evidence_digest", 1)),
        ("evidence null", lambda p: p.__setitem__("evidence_digest", None)),
        ("seq negative", lambda p: p.__setitem__("contribution_seq", -1)),
        ("seq overflow", lambda p: p.__setitem__("contribution_seq", 2_147_483_648)),
        ("seq string", lambda p: p.__setitem__("contribution_seq", "3")),
        ("seq bool", lambda p: p.__setitem__("contribution_seq", True)),
        ("seq float", lambda p: p.__setitem__("contribution_seq", 3.0)),
    ):
        payload = dict(base)
        mutate(payload)
        _expect_refused(connection, payload, "invalid_request", label)

    # Semantic refusals.
    _expect_refused(
        connection,
        _request(uuid.uuid4(), uuid.uuid4()),
        "episode_not_found",
        "unknown episode",
    )
    _expect_refused(
        connection,
        _request(ep, fixture["other_fiber"]),
        "fiber_mismatch",
        "episode/fiber mismatch",
    )
    _expect_refused(
        connection,
        _request(fixture["active_episode"], fixture["active_fiber"]),
        "episode_not_closing",
        "active episode refused",
    )
    _expect_refused(
        connection,
        _request(fixture["reloading_episode"], fixture["reloading_fiber"]),
        "episode_not_closing",
        "reloading episode refused",
    )
    _expect_refused(
        connection,
        _request(ep, fb, contribution_id=uuid.uuid4(), contribution_seq=0),
        "contribution_not_found",
        "unknown contribution",
    )
    _expect_refused(
        connection,
        _request(ep, fb, contribution_id=fixture["other_contribution"], contribution_seq=0),
        "contribution_mismatch",
        "contribution from another episode",
    )
    _expect_refused(
        connection,
        _request(ep, fb, effect_id=uuid.uuid4()),
        "effect_not_found",
        "unknown effect",
    )
    _expect_refused(
        connection,
        _request(ep, fb, effect_id=fixture["other_effect"]),
        "effect_mismatch",
        "effect from another episode",
    )
    _expect_refused(
        connection,
        _request(fixture["closed_episode"], fixture["closed_fiber"], effect_id=fixture["bad_run_effect"]),
        "run_mismatch",
        "effect run owned by another episode",
    )


# ---------------------------------------------------------------------------
# Python port mapping
# ---------------------------------------------------------------------------


def _check_port(connection, fixture) -> None:
    item = {
        "pin_id": str(uuid.uuid4()),
        "contribution_id": str(fixture["closing_contribution"]),
        "fiber_id": str(fixture["closing_fiber"]),
        "episode_id": str(fixture["closing_episode"]),
        "episode_epoch": 0,
        "seq": 9,
        "key": "slot:tools:stack",
        "origin_effect_id": str(fixture["closing_effect"]),
        "contract_digest": DIGEST_A,
        "descriptor_digest": DIGEST_B,
    }

    def execute(request: bytes) -> bytes:
        return _invoke_raw(connection, request, role="v29_runtime")

    port = hd.CleanupDebtPort(execute)
    expected_teardown = _expected_debt_id(
        fixture["closing_episode"], fixture["closing_fiber"],
        fixture["closing_effect"], fixture["closing_contribution"], 9, "teardown_failed",
    )
    debt_id = port.record(item, "apply_failed")
    check(debt_id == expected_teardown, "port maps apply_failed to teardown_failed")
    row = _debt_row(connection, debt_id)
    check(row is not None and row[9] == "teardown_failed", "port stored teardown_failed")
    check(
        row[8] == hd.cleanup_debt_evidence_digest(item, "teardown_failed"),
        "port evidence digest is deterministic",
    )
    before_repeat = _count_debts(connection)
    repeated = port.record(item, "postcondition_failed")
    check(repeated == debt_id, "port postcondition_failed maps to the same teardown_failed debt")
    check(_count_debts(connection) == before_repeat, "port replay is idempotent")

    unknown_id = port.record(item, "cleanup_unknown")
    expected_unknown = _expected_debt_id(
        fixture["closing_episode"], fixture["closing_fiber"],
        fixture["closing_effect"], fixture["closing_contribution"], 9, "cleanup_unknown",
    )
    check(unknown_id == expected_unknown, "port cleanup_unknown uses its own debt_id")
    check(_debt_row(connection, unknown_id)[9] == "cleanup_unknown", "port stored cleanup_unknown")

    # Port errors are fail-closed.
    for label, fn, token in (
        ("port invalid reason", lambda: port.record(item, "other"), "invalid_reason"),
        ("port missing episode", lambda: port.record({"fiber_id": item["fiber_id"]}, "teardown_failed"), "invalid_item"),
        ("port bad uuid", lambda: port.record({**item, "episode_id": "bad"}, "teardown_failed"), "invalid_item"),
        ("port bad evidence", lambda: port.record({**item, "evidence_digest": "bad"}, "teardown_failed"), "invalid_item"),
    ):
        try:
            fn()
        except hd.HarnessDebtError as exc:
            check(exc.reason == token, f"{label}: reason {exc.reason} != {token}")
        else:
            raise AssertionError(label + " was accepted")

    def refused_execute(request: bytes) -> bytes:
        return _invoke_raw(connection, request, role="v29_runtime")

    refused_port = hd.CleanupDebtPort(refused_execute)
    try:
        refused_port.record(
            {"episode_id": str(uuid.uuid4()), "fiber_id": str(uuid.uuid4())},
            "teardown_failed",
        )
    except hd.HarnessDebtError as exc:
        check(exc.reason == "episode_not_found", f"port refusal reason {exc.reason}")
    else:
        raise AssertionError("port accepted a refused response")

    def broken_execute(request: bytes) -> bytes:
        raise RuntimeError("executor unavailable")

    broken_port = hd.CleanupDebtPort(broken_execute)
    try:
        broken_port.record(item, "teardown_failed")
    except hd.HarnessDebtError as exc:
        check(exc.reason == "execute_failed", f"port executor failure reason {exc.reason}")
    else:
        raise AssertionError("port accepted an executor failure")

    invalid_port = hd.CleanupDebtPort(lambda request: b"not-json")
    try:
        invalid_port.record(item, "teardown_failed")
    except hd.HarnessDebtError as exc:
        check(exc.reason == "invalid_response", f"port invalid response reason {exc.reason}")
    else:
        raise AssertionError("port accepted an invalid response")


def _check_table_isolation(connection, fixture) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid='v29_cordis.debts'::regclass AND NOT tgisinternal"
        )
        check(int(cursor.fetchone()[0]) == 0, "no debt trigger exists")
        cursor.execute(
            "SELECT count(*) FROM pg_constraint WHERE conrelid='v29_cordis.debts'::regclass AND contype <> 'n'"
        )
        check(int(cursor.fetchone()[0]) == 10, "debt constraint set remains frozen")
        cursor.execute(
            "SELECT count(*) FROM pg_attribute WHERE attrelid='v29_cordis.debts'::regclass "
            "AND attnum>0 AND NOT attisdropped"
        )
        check(int(cursor.fetchone()[0]) == 15, "debt column set remains frozen")
        cursor.execute(
            "SELECT has_table_privilege('v29_runtime', 'v29_cordis.debts', 'INSERT'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.debts', 'UPDATE'), "
            "has_table_privilege('v29_runtime', 'v29_cordis.debts', 'DELETE')"
        )
        check(cursor.fetchone() == (False, False, False), "runtime has no direct debt DML")
        cursor.execute(
            "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace "
            "WHERE n.nspname='v29_cordis' AND p.proname LIKE 'harness_record_cleanup_debt%'"
        )
        check(int(cursor.fetchone()[0]) == 1, "exactly one cleanup debt function")
        cursor.execute(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname='v29_cordis' AND c.relname LIKE '%cleanup_debt%'"
        )
        check(int(cursor.fetchone()[0]) == 0, "migration 20 created no cleanup debt table")
    connection.rollback()


def _check_static() -> None:
    manifest = migrations._load_cleanup_debt_guarded_manifest()
    check(manifest["version"] == 20, "manifest version 20")
    check(manifest["functions"][0]["signature"] == "harness_record_cleanup_debt(bytea)", "manifest signature")
    check(manifest["request"]["reason_codes"] == ["teardown_failed", "cleanup_unknown"], "manifest reason codes")
    check(manifest["response"]["dispositions"] == ["created", "existing", "refused"], "manifest dispositions")
    check(hd.SQL_FUNCTION == "v29_cordis.harness_record_cleanup_debt", "port SQL function constant")
    check(hd.SQL_REASON_CODES == frozenset({"teardown_failed", "cleanup_unknown"}), "port reason code set")


def check_live() -> None:
    tests = Path(__file__).resolve().parent
    if str(tests) not in sys.path:
        sys.path.insert(0, str(tests))
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-cleanup-debt") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        connection = cluster.connect()
        try:
            _version, version_num = migrations._check_server_version(connection)
            check(version_num == 180004, f"server version {version_num}")
            applied = migrations._apply_registered_steps(connection, registry)
            check(applied == list(migrations.G5H_REQUIRED_VERSIONS), f"fresh applied {applied}")
            check(migrations._apply_registered_steps(connection, registry) == [], "replay applied nothing")
            _check_catalog_contract(connection)
            fixture = _create_fixture(connection)
            _check_authorization(connection, fixture)
            _check_basic(connection, fixture)
            _check_resolution_states(connection, fixture)
            _check_deterministic_ids(connection, fixture)
            _check_request_validation(connection, fixture)
            _check_port(connection, fixture)
            _check_table_isolation(connection, fixture)
        finally:
            connection.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "cleanup debt scratch cleanup proof")


def main() -> int:
    _check_static()
    check_live()
    print(f"[passed] v29 g5h cleanup debt; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h cleanup debt; cases={CASES}; error={exc}", file=sys.stderr)
        raise
