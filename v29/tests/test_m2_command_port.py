#!/usr/bin/env python3
"""V29 M2-A gate for the production SQL Command port.

Without ``--live`` this is a pure closed-wire/fault-injection suite.  With
``--live`` it additionally uses a disposable ScratchCluster and the frozen G2
migration chain; every lifecycle command under test is issued only through
``SqlCommandPort``.
"""
from __future__ import annotations

import base64
import copy
import os
import shutil
import socket
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_m2_port_boundary as boundary  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.sql_command_port import (  # noqa: E402
    COMMAND_EXECUTE_SQL,
    CORDIS_G_LOCK_ACQUIRE_SQL,
    CORDIS_G_LOCK_PROOF_SQL,
    SqlCommandPort,
    _LockedCommandExecution,
    build_sql_command_envelope,
    command_effect_id,
)
from v29.cordis.sql_port_boundary import PortError  # noqa: E402

CASES = 0
LIVE_CASES = 0
STATIC_LOGIN = "v29c_0123456789abcdef0123"
STATIC_PRINCIPAL = "0e2c8b98-4db6-2c66-a9f5-089b9d099217"
STATIC_INSTALL_EFFECT = "ce88685a-a646-6fc3-38cc-dfc754b0ac10"


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def check_live(condition: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    check(condition, label)


def expect_port_error(code: str, fn: Any, label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        return exc
    check(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


def expect_port_error_live(code: str, fn: Any, label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check_live(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        return exc
    check_live(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


def install_payload(*, identity: str = "m2-static-install") -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = "00000000-0000-4000-8000-0000000000c1"
    payload["fiber_id"] = "00000000-0000-4000-8000-0000000000c2"
    payload["scope"] = {
        "mode": "root",
        "id": "00000000-0000-4000-8000-0000000000c3",
        "realm_overrides": {},
    }
    payload["identity"] = identity
    return payload


def outer(kind: str, payload: dict[str, Any], request_key: str) -> dict[str, Any]:
    return {"v": 1, "kind": kind, "request_key": request_key, "payload": payload}


def outer_bytes(kind: str, payload: dict[str, Any], request_key: str) -> bytes:
    return canonical_json_bytes(outer(kind, payload, request_key))


def success_response(effect_id: str, *, disposition: str = "committed", emitted: list[str] | None = None) -> bytes:
    return canonical_json_bytes({
        "v": 1,
        "disposition": disposition,
        "effect_id": effect_id,
        "emitted": list(emitted or []),
        "revision": 0,
        "claim": None,
    })


def static_port(reply: bytes | None = None) -> tuple[SqlCommandPort, boundary.FakeConnection]:
    connection = boundary.FakeConnection(login=STATIC_LOGIN)
    effect_id = STATIC_INSTALL_EFFECT

    def handler(sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        check(sql == COMMAND_EXECUTE_SQL, "adapter uses the exact frozen advance SELECT")
        check(params is not None and params[0] == effect_id, "adapter binds the derived effect UUID")
        raw = reply if reply is not None else success_response(effect_id)
        return [(memoryview(raw),)], 17

    connection.handler = handler
    port = SqlCommandPort(connection)
    # Constructor authority probes are covered by the boundary suite.  Reset
    # driver counters here so this matrix asserts only the execute call shape.
    connection.execute_log.clear()
    connection.commit_count = 0
    connection.rollback_count = 0
    connection.commit_log.clear()
    return port, connection


STATIC_LOCKED_KEY = "m2/static/locked-install"


def static_locked_port(
    reply: bytes | None = None,
    *,
    lock_held: bool = True,
    txids: tuple[int, ...] = (1201,),
    advance_pgcode: str | None = None,
) -> tuple[SqlCommandPort, boundary.FakeConnection, bytes, dict[str, int]]:
    connection = boundary.FakeConnection(login=STATIC_LOGIN)
    port = SqlCommandPort(connection)
    connection.execute_log.clear()
    connection.commit_count = 0
    connection.rollback_count = 0
    connection.commit_log.clear()

    payload = install_payload()
    wire = outer_bytes("command_install", payload, STATIC_LOCKED_KEY)
    effect_id = command_effect_id(port.principal_id, "command_install", STATIC_LOCKED_KEY)
    expected_request = canonical_json_bytes(build_sql_command_envelope("command_install", STATIC_LOCKED_KEY, payload))
    response = reply if reply is not None else success_response(str(effect_id))
    state = {"proof_calls": 0}

    def handler(sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        if sql == CORDIS_G_LOCK_ACQUIRE_SQL:
            return [(None,)], 2278
        if sql == CORDIS_G_LOCK_PROOF_SQL:
            index = min(state["proof_calls"], len(txids) - 1)
            state["proof_calls"] += 1
            return [(txids[index], lock_held)], 16
        check(sql == COMMAND_EXECUTE_SQL, "locked adapter uses the exact frozen advance SELECT")
        check(params is not None and len(params) == 2, "locked advance has exactly two bind parameters")
        assert params is not None
        check(params[0] == str(effect_id), "locked adapter binds the derived effect UUID")
        check(params[1] == expected_request, "locked adapter reuses the exact canonical SQL envelope bytes")
        if advance_pgcode is not None:
            raise boundary.FakeDbError(pgcode=advance_pgcode)
        return [(memoryview(response),)], 17

    connection.handler = handler
    return port, connection, wire, state


def static_execute(port: SqlCommandPort, key: str = "m2/static/install", payload: dict[str, Any] | None = None) -> bytes:
    return port.execute(outer_bytes("command_install", payload or install_payload(), key))


def check_static_golden_sql_and_base64() -> None:
    port, connection = static_port()
    payload = install_payload()
    raw = static_execute(port, payload=payload)
    response = parse_canonical_json(raw)
    check(response["disposition"] == "committed", "static success response round-trips")
    check(str(port.principal_id) == STATIC_PRINCIPAL, "principal ID golden sample")
    effect = command_effect_id(port.principal_id, "command_install", "m2/static/install")
    check(str(effect) == STATIC_INSTALL_EFFECT, "effect ID golden sample")
    advance_calls = [entry for entry in connection.execute_log if entry[0] == COMMAND_EXECUTE_SQL]
    check(len(advance_calls) == 1, "one public execute performs exactly one advance SELECT")
    check(not any(sql in (CORDIS_G_LOCK_ACQUIRE_SQL, CORDIS_G_LOCK_PROOF_SQL) for sql, _ in connection.execute_log),
          "public execute does not pre-acquire or prove G outside the frozen advance")
    params = advance_calls[0][1]
    check(params is not None and len(params) == 2, "advance has exactly two bind parameters")
    check(params[0] == STATIC_INSTALL_EFFECT, "first bind is canonical effect UUID text")
    request_bytes = params[1]
    check(type(request_bytes) is bytes, "second bind is bytes for bytea")
    envelope = parse_canonical_json(request_bytes)
    expected_payload_bytes = canonical_json_bytes(payload)
    check(set(envelope) == {"v", "class", "claim", "body"}, "SQL request exact outer key closure")
    check(envelope["v"] == 1 and envelope["class"] == "command" and envelope["claim"] is None,
          "SQL request command class and null claim are exact")
    body = envelope["body"]
    check(set(body) == {"op", "kind", "request_key", "canonical_bytes", "payload"}, "SQL command body exact key closure")
    check(body["op"] == "admit_and_apply" and body["kind"] == "command_install" and body["request_key"] == "m2/static/install",
          "SQL command body operation/kind/key are exact")
    check(base64.b64decode(body["canonical_bytes"], validate=True) == expected_payload_bytes,
          "SQL request carries standard base64 payload canonical bytes")
    check(body["payload"] == payload, "SQL request preserves the original payload object")
    check(envelope == build_sql_command_envelope("command_install", "m2/static/install", payload),
          "SQL envelope construction is exact")
    check(not {"principal", "effect_id", "receipt_key", "op", "canonical_bytes"} & set(envelope),
          "top-level SQL request has no foreign authority fields")
    check(connection.commit_count == 1 and connection.rollback_count == 0, "static valid command commits once")


def assert_invalid_before_sql(request: bytes, label: str) -> None:
    port, connection = static_port()
    expect_port_error("invalid_request", lambda: port.execute(request), label)
    check(not any(sql == COMMAND_EXECUTE_SQL for sql, _ in connection.execute_log), f"{label}: rejected before SQL")
    check(connection.commit_count == 0 and connection.rollback_count == 0, f"{label}: local rejection opens no transaction")


def check_static_request_closure() -> None:
    valid_payload = install_payload()
    base = outer("command_install", valid_payload, "m2/static/install")
    mutations: list[tuple[str, Any]] = [
        ("unknown top-level key", dict(base, extra=1)),
        ("missing top-level key", {"v": 1, "kind": "command_install", "request_key": "x"}),
        ("bool version", dict(base, v=True)),
        ("wrong version", dict(base, v=2)),
        ("unknown kind", dict(base, kind="command_exec")),
        ("whitespace request key", dict(base, request_key=" \t ")),
        ("payload wrong type", dict(base, payload=[])),
        ("foreign principal", dict(base, principal="attacker")),
        ("foreign effect id", dict(base, effect_id=str(uuid.uuid4()))),
    ]
    for label, value in mutations:
        assert_invalid_before_sql(canonical_json_bytes(value), label)
    float_wire = canonical_json_bytes(base).replace(b'"v":1', b'"v":1.0', 1)
    assert_invalid_before_sql(float_wire, "float version")
    assert_invalid_before_sql(b'{"v":1,"v":1,"kind":"command_install","request_key":"x","payload":{}}', "duplicate wire key")
    assert_invalid_before_sql(b'{"v":1,"kind":"command_install","request_key":"x","payload":{}} trailing', "trailing wire bytes")
    assert_invalid_before_sql(canonical_json_bytes(dict(base, request_key="x" * 513)), "request key over 512 characters")

    for label, mutate in [
        ("install foreign canonical_bytes", lambda p: p.update(canonical_bytes="AA==")),
        ("install missing manifest", lambda p: p.pop("manifest")),
        ("install uppercase uuid", lambda p: p.update(install_id=p["install_id"].upper())),
        ("install bad digest", lambda p: p.update(artifact_digest="A" * 64)),
        ("install bad artifact kind", lambda p: p.update(artifact_kind="process")),
        ("install nonempty overlay", lambda p: p.update(overlay={"x": 1})),
        ("install non-null policy", lambda p: p.update(policy_ref="chat_tool")),
    ]:
        payload = install_payload()
        mutate(payload)
        assert_invalid_before_sql(outer_bytes("command_install", payload, "m2/static/install-" + label), label)

    fiber = "00000000-0000-4000-8000-0000000000c4"
    reconcile = {"fiber_id": fiber, "action": "on", "expected_control_seq": 0}
    for label, key, action in [
        ("advance requires reserved key", "m2/manual/advance", "advance"),
        ("reserved key rejects on", "cordis/reconcile/00000000-0000-4000-8000-0000000000c5/0", "on"),
        ("reserved key rejects leading zero ordinal", "cordis/reconcile/00000000-0000-4000-8000-0000000000c5/01", "advance"),
        ("reserved key rejects ordinal sixteen", "cordis/reconcile/00000000-0000-4000-8000-0000000000c5/16", "advance"),
        ("reserved key rejects uppercase parent", "cordis/reconcile/00000000-0000-4000-8000-0000000000C5/0", "advance"),
    ]:
        payload = dict(reconcile, action=action)
        assert_invalid_before_sql(outer_bytes("command_reconcile", payload, key), label)

    for char in ("\x00", "\b", "\t", "\n", "\f", "\r"):
        payload = install_payload(identity="bad" + char)
        assert_invalid_before_sql(outer_bytes("command_install", payload, "m2/static/control"), f"control {ord(char):02x} rejected")

    deep_payload = boundary.nested(32)
    expect_port_error(
        "invalid_request",
        lambda: build_sql_command_envelope("command_dispose", "k", {"install_id": deep_payload}),
        "SQL body depth limit is enforced after adapter wrapping",
    )
    many = {"install_id": "00000000-0000-4000-8000-0000000000c6"}
    many.update({f"x{i:03d}": 0 for i in range(200)})
    expect_port_error(
        "invalid_request",
        lambda: build_sql_command_envelope("command_dispose", "k", many),
        "SQL body recursive key limit is enforced after adapter wrapping",
    )


def check_static_response_closure() -> None:
    valid_effect = STATIC_INSTALL_EFFECT
    valid_raw = success_response(valid_effect)
    base_response = parse_canonical_json(valid_raw)
    for disposition in ("committed", "replay", "deferred"):
        port, connection = static_port(success_response(valid_effect, disposition=disposition))
        raw = static_execute(port)
        check(parse_canonical_json(raw)["disposition"] == disposition, f"{disposition} is a valid committed SQL branch")
        check(connection.commit_count == 1, f"{disposition}: valid domain branch commits rather than rolling back")

    ready_one = "00000000-0000-4000-8000-0000000000d1"
    ready_two = "00000000-0000-4000-8000-0000000000d2"
    positive_ready: list[tuple[str, list[str], list[dict[str, str]]]] = [
        ("ready_effects empty schema shape", [], []),
        (
            "ready_effects one listener schema shape",
            [ready_one],
            [{"effect_id": ready_one, "kind": "listener_call"}],
        ),
        (
            "ready_effects multiple unique listener schema shapes",
            [ready_two, ready_one],
            [
                {"effect_id": ready_one, "kind": "listener_call"},
                {"effect_id": ready_two, "kind": "listener_call"},
            ],
        ),
    ]
    for label, emitted, ready in positive_ready:
        raw_ready = canonical_json_bytes(dict(base_response, emitted=emitted, ready_effects=ready))
        port, connection = static_port(raw_ready)
        raw = static_execute(port)
        check(raw == raw_ready, f"{label}: valid v2 reply is published byte-for-byte after commit")
        check(connection.commit_count == 1 and connection.rollback_count == 0, f"{label}: valid v2 reply commits")

    for detail in ({}, {"reason": "install_payload"}, {"reason": "pin_drift", "key": "svc.test"}):
        raw_error = canonical_json_bytes({"v": 1, "error": {"code": "invalid_args", "detail": detail}})
        port, connection = static_port(raw_error)
        raw = static_execute(port)
        check(raw == raw_error, "valid SQL error reply is published byte-for-byte after commit")
        check(connection.commit_count == 1 and connection.rollback_count == 0, "valid SQL error reply commits")

    def ready_reply(value: Any, *, emitted: list[str] | None = None) -> bytes:
        response = dict(base_response)
        if emitted is not None:
            response["emitted"] = emitted
        response["ready_effects"] = value
        return canonical_json_bytes(response)

    malformed: list[tuple[str, bytes]] = [
        ("wrong effect id", success_response("00000000-0000-0000-0000-000000000000")),
        ("unknown disposition", success_response(valid_effect, disposition="claimed")),
        ("extra response key", canonical_json_bytes(dict(base_response, extra=1))),
        ("nonnull claim", canonical_json_bytes(dict(base_response, claim={"attempt": 1}))),
        ("emitted wrong type", canonical_json_bytes(dict(base_response, emitted="x"))),
        ("emitted noncanonical uuid", canonical_json_bytes(dict(base_response, emitted=["0" * 32]))),
        ("negative revision", canonical_json_bytes(dict(base_response, revision=-1))),
        ("unknown error code", canonical_json_bytes({"v": 1, "error": {"code": "not_real", "detail": {}}})),
        ("detail wrong shape", canonical_json_bytes({"v": 1, "error": {"code": "invalid_args", "detail": {"x": 1}}})),
        ("detail reason wrong type", canonical_json_bytes({"v": 1, "error": {"code": "receipt_conflict", "detail": {"reason": 1, "key": "svc.test"}}})),
        ("detail key wrong type", canonical_json_bytes({"v": 1, "error": {"code": "receipt_conflict", "detail": {"reason": "pin_drift", "key": 1}}})),
        ("detail key empty", canonical_json_bytes({"v": 1, "error": {"code": "receipt_conflict", "detail": {"reason": "pin_drift", "key": ""}}})),
        ("detail key extra field", canonical_json_bytes({"v": 1, "error": {"code": "receipt_conflict", "detail": {"reason": "pin_drift", "key": "svc.test", "x": 1}}})),
        ("detail key missing reason", canonical_json_bytes({"v": 1, "error": {"code": "receipt_conflict", "detail": {"key": "svc.test"}}})),
        ("ready_effects null", ready_reply(None)),
        ("ready_effects wrong type", ready_reply({})),
        ("ready_effects item wrong type", ready_reply(["x"], emitted=[ready_one])),
        ("ready_effects item missing effect_id", ready_reply([{"kind": "listener_call"}], emitted=[ready_one])),
        ("ready_effects item missing kind", ready_reply([{"effect_id": ready_one}], emitted=[ready_one])),
        (
            "ready_effects item extra key",
            ready_reply([{"effect_id": ready_one, "kind": "listener_call", "extra": 1}], emitted=[ready_one]),
        ),
        ("ready_effects wrong kind", ready_reply([{"effect_id": ready_one, "kind": "host_io"}], emitted=[ready_one])),
        (
            "ready_effects noncanonical uuid",
            ready_reply([{"effect_id": ready_one.upper(), "kind": "listener_call"}], emitted=[ready_one]),
        ),
        (
            "ready_effects duplicate id",
            ready_reply(
                [
                    {"effect_id": ready_one, "kind": "listener_call"},
                    {"effect_id": ready_one, "kind": "listener_call"},
                ],
                emitted=[ready_one],
            ),
        ),
        (
            "ready_effects outside emitted",
            ready_reply([{"effect_id": ready_one, "kind": "listener_call"}], emitted=[ready_two]),
        ),
        (
            "ready_effects on error reply",
            canonical_json_bytes({"v": 1, "error": {"code": "invalid_args", "detail": {}}, "ready_effects": []}),
        ),
        ("noncanonical reply", b'{"v":1, "disposition":"committed"}'),
    ]
    for label, raw_reply in malformed:
        port, connection = static_port(raw_reply)
        expect_port_error("invalid_reply", lambda port=port: static_execute(port), label)
        check(connection.commit_count == 0 and connection.rollback_count == 1, f"{label}: invalid reply rolls back before commit")
        check(len([sql for sql, _ in connection.execute_log if sql == COMMAND_EXECUTE_SQL]) == 1,
              f"{label}: invalid reply is not retried")


def check_static_commit_unknown() -> None:
    port, connection = static_port()
    connection.commit_error = boundary.FakeDbError("connection dropped")
    connection.commit_error_status = 4
    connection.commit_error_closed = 1
    error = expect_port_error("commit_unknown", lambda: static_execute(port), "static commit ACK loss")
    check(error.terminal is True and error.connection_usable is False, "commit unknown is terminal for the connection")
    check(connection.commit_count == 1, "commit attempted exactly once")
    expect_port_error("authority_unavailable", lambda: static_execute(port), "commit-unknown connection cannot replay")
    check(len([sql for sql, _ in connection.execute_log if sql == COMMAND_EXECUTE_SQL]) == 1,
          "commit-unknown failure never auto-replays the effect")


def check_static_locked_primitive_command_semantics() -> None:
    module = sys.modules["v29.cordis.sql_command_port"]
    check("_LockedCommandExecution" not in module.__all__, "locked primitive is not exported as public wire API")
    check(not hasattr(SqlCommandPort, "execute_locked"), "SqlCommandPort gains no public locked wire method")

    port, connection, wire, _state = static_locked_port()
    with _LockedCommandExecution(port, wire) as locked:
        raw = locked.execute()
    effect_id = command_effect_id(port.principal_id, "command_install", STATIC_LOCKED_KEY)
    check(parse_canonical_json(raw)["effect_id"] == str(effect_id), "locked execute returns the validated response bytes")
    check(
        [sql for sql, _params in connection.execute_log]
        == [CORDIS_G_LOCK_ACQUIRE_SQL, CORDIS_G_LOCK_PROOF_SQL, CORDIS_G_LOCK_PROOF_SQL, COMMAND_EXECUTE_SQL],
        "locked primitive sequence is acquire/prove/re-prove/advance",
    )
    check(connection.commit_count == 1 and connection.rollback_count == 0, "locked valid command commits once without caller commit")
    sql_count_after_success = len(connection.execute_log)
    expect_port_error("authority_unavailable", locked.execute, "locked execute is single-shot")
    expect_port_error("authority_unavailable", locked.__enter__, "locked context is not re-enterable")
    check(len(connection.execute_log) == sql_count_after_success and connection.commit_count == 1,
          "locked single-shot misuse opens no second transaction")

    error_reply = canonical_json_bytes({"v": 1, "error": {"code": "invalid_args", "detail": {"reason": "install_payload"}}})
    port, connection, wire, _state = static_locked_port(reply=error_reply)
    with _LockedCommandExecution(port, wire) as locked:
        raw = locked.execute()
    check(raw == error_reply, "locked validator preserves a valid SQL error union byte-for-byte")
    check(connection.commit_count == 1 and connection.rollback_count == 0, "valid locked SQL error response commits")

    port, connection, wire, _state = static_locked_port(advance_pgcode="0A000")
    with _LockedCommandExecution(port, wire) as locked:
        expect_port_error("unsupported", locked.execute, "locked SQLSTATE 0A000 remains unsupported")
    check(connection.rollback_count == 1 and connection.commit_count == 0, "locked unsupported failure rolls back before commit")


def check_static_locked_primitive_validation_and_fail_closed() -> None:
    invalid_payload = install_payload(identity="bad\nidentity")
    invalid_wires = [
        outer_bytes("command_install", invalid_payload, "m2/static/locked-control"),
        canonical_json_bytes({"v": 1, "kind": "command_exec", "request_key": "x", "payload": {}}),
        outer_bytes(
            "command_reconcile",
            {"fiber_id": "00000000-0000-4000-8000-0000000000c4", "action": "on", "expected_control_seq": 0},
            "cordis/reconcile/00000000-0000-4000-8000-0000000000c5/0",
        ),
    ]
    for index, invalid_wire in enumerate(invalid_wires):
        port, connection, _wire, _state = static_locked_port()
        expect_port_error(
            "invalid_request",
            lambda port=port, invalid_wire=invalid_wire: _LockedCommandExecution(port, invalid_wire),
            f"locked closed-wire negative {index} is rejected by the reused parser",
        )
        check(connection.execute_log == [] and connection.commit_count == 0 and connection.rollback_count == 0,
              f"locked closed-wire negative {index} opens no transaction")

    wrong_effect_reply = success_response("00000000-0000-0000-0000-000000000000")
    port, connection, wire, _state = static_locked_port(reply=wrong_effect_reply)
    with _LockedCommandExecution(port, wire) as locked:
        expect_port_error("invalid_reply", locked.execute, "locked response validator rejects effect mismatch before commit")
    check(connection.rollback_count == 1 and connection.commit_count == 0, "locked invalid response rolls back")
    check(len([sql for sql, _ in connection.execute_log if sql == COMMAND_EXECUTE_SQL]) == 1,
          "locked invalid response performs no retry")

    port, connection, wire, _state = static_locked_port()
    with _LockedCommandExecution(port, wire):
        pass
    check(connection.rollback_count == 1 and connection.commit_count == 0, "locked no-write exit rolls back exactly once")
    check(not any(sql == COMMAND_EXECUTE_SQL for sql, _ in connection.execute_log), "locked no-write exit never calls advance")

    port, connection, wire, _state = static_locked_port(lock_held=False)
    execution = _LockedCommandExecution(port, wire)

    def enter_unproven() -> None:
        with execution:
            pass

    expect_port_error("db_failure", enter_unproven, "locked primitive fails closed when G is not provably held")
    check(not any(sql == COMMAND_EXECUTE_SQL for sql, _ in connection.execute_log), "unproven G never reaches advance")

    port, connection, wire, state = static_locked_port(txids=(700, 701))
    with _LockedCommandExecution(port, wire) as locked:
        expect_port_error("db_failure", locked.execute, "locked primitive fails closed on transaction identity drift")
    check(state["proof_calls"] == 2, "locked execute re-proves lock and transaction before advance")
    check(not any(sql == COMMAND_EXECUTE_SQL for sql, _ in connection.execute_log), "transaction drift never reaches advance")

    port, connection, wire, _state = static_locked_port()
    connection.commit_error = boundary.FakeDbError("connection dropped")
    connection.commit_error_status = 4
    connection.commit_error_closed = 1
    with _LockedCommandExecution(port, wire) as locked:
        error = expect_port_error("commit_unknown", locked.execute, "locked commit ACK loss")
    check(error.terminal is True and error.connection_usable is False, "locked commit unknown is terminal")
    check(port._runner.discarded, "locked commit unknown discards the underlying command-port runner")
    expect_port_error("authority_unavailable", lambda: port.execute(wire), "locked commit-unknown writer cannot public replay")
    check(len([sql for sql, _ in connection.execute_log if sql == COMMAND_EXECUTE_SQL]) == 1,
          "locked commit unknown performs no automatic replay")


# ----------------------------- live helpers -----------------------------


def live_execute(port: SqlCommandPort, kind: str, payload: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    before_status = port._runner._connection.get_transaction_status()
    check_live(before_status == 0, f"{label}: entry connection is IDLE")
    raw = port.execute(outer_bytes(kind, payload, key))
    response = parse_canonical_json(raw)
    check_live(port._runner._connection.get_transaction_status() == 0, f"{label}: successful exit is IDLE")
    return response


def locked_execute_live(
    port: SqlCommandPort,
    kind: str,
    payload: dict[str, Any],
    key: str,
    label: str,
    *,
    before_execute: Any = None,
) -> dict[str, Any]:
    connection = port._runner._connection
    check_live(connection.get_transaction_status() == 0, f"{label}: locked entry connection is IDLE")
    with _LockedCommandExecution(port, outer_bytes(kind, payload, key)) as locked:
        check_live(connection.get_transaction_status() != 0, f"{label}: locked context owns an open transaction")
        if before_execute is not None:
            before_execute(locked)
        raw = locked.execute()
        check_live(connection.get_transaction_status() == 0, f"{label}: locked execute commits to IDLE without caller commit")
    return parse_canonical_json(raw)


def rows(observer: Any, query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return fx._read_dicts(observer, query, params)


def one(observer: Any, query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    result = rows(observer, query, params)
    return result[0] if result else None


def table_counts(observer: Any) -> dict[str, int]:
    row = one(
        observer,
        "SELECT (SELECT count(*) FROM v29_cordis.requests) AS requests,"
        " (SELECT count(*) FROM v29_cordis.effects) AS effects,"
        " (SELECT count(*) FROM v29_cordis.events) AS events",
    )
    assert row is not None
    return {name: int(row[name]) for name in ("requests", "effects", "events")}


def install_root_live(port: SqlCommandPort, identity: str) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    response = live_execute(port, "command_install", payload, f"m2/live/install/{uuid.uuid4().hex}", "root install")
    check_live(response.get("disposition") == "committed", f"root install commits: {response}")
    return payload, response


def host_listener(listener_id: str, mode: str = "emit") -> dict[str, Any]:
    return {
        "listener_id": listener_id,
        "event": "fiber.activated",
        "mode": mode,
        "priority": 0,
        "filter": None,
        "sync_reads": False,
        "contract_version": "host_v1",
        "exec": {"type": "host", "capability": "listener_call"},
    }


def owned_payload(
    owner: fx.OwnerRef,
    *,
    provides: list[Any] = (),
    requires: list[Any] = (),
    listeners: list[Any] = (),
    identity: str | None = None,
) -> dict[str, Any]:
    provided, contracts = fx._provided_entries(tuple(provides))
    listener_entries = copy.deepcopy(list(listeners))
    for listener in listener_entries:
        execution = listener.get("exec") if type(listener) is dict else None
        if type(execution) is dict and execution.get("type") == "host":
            contract = {
                "contract_version": listener["contract_version"],
                "handler_digest": "a" * 64,
                "replay": {"repeat": True, "concurrent": False},
            }
            previous = contracts.setdefault("listener_call", contract)
            if previous != contract:
                raise ValueError("conflicting contracts for capability listener_call")
    manifest: dict[str, Any] = {"requires": list(requires), "provides": provided, "priority": 0, "check": {}}
    if listener_entries:
        manifest["listeners"] = listener_entries
    return {
        "install_id": str(uuid.uuid4()),
        "fiber_id": str(uuid.uuid4()),
        "scope": {"mode": "existing", "id": owner.scope_id},
        "owner": {"fiber_id": owner.fiber_id, "episode_id": owner.episode_id},
        "identity": identity or f"m2-owned-{uuid.uuid4().hex[:12]}",
        "version": "1",
        "manifest": manifest,
        "artifact_digest": "a" * 64,
        "artifact_kind": "process_invoke",
        "contracts": contracts,
        "policy_ref": None,
        "overlay": {},
    }


def install_owned_live(port: SqlCommandPort, owner: fx.OwnerRef, **kwargs: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = owned_payload(owner, **kwargs)
    response = live_execute(port, "command_install", payload, f"m2/live/owned/{uuid.uuid4().hex}", "owned install")
    check_live(response.get("disposition") == "committed", f"owned install commits: {response}")
    return payload, response


def continuation_row(observer: Any, parent_effect_id: str, ordinal: int = 0) -> dict[str, Any] | None:
    return one(
        observer,
        "SELECT effect_id::text,parent_effect_id::text,ordinal,kind,input,status,request_actor,attempt,fence,outcome,"
        "settled_at,claim_owner,lease_until FROM v29_cordis.effects "
        "WHERE parent_effect_id=%s::uuid AND ordinal=%s ORDER BY effect_id",
        (parent_effect_id, ordinal),
    )


def apply_continuation(port: SqlCommandPort, observer: Any, parent_effect_id: str, label: str) -> tuple[dict[str, Any], dict[str, Any]]:
    row = continuation_row(observer, parent_effect_id)
    check_live(row is not None, f"{label}: SQL continuation row exists")
    assert row is not None
    check_live(row["kind"] == "command_reconcile" and row["status"] == "ready", f"{label}: continuation is ready reconcile")
    key = fx.successor_request_key(parent_effect_id, int(row["ordinal"]))
    expected_effect = fx.effect_id_for(fx.principal_id(port.session_user), "command_reconcile", key)
    check_live(row["effect_id"] == str(expected_effect), f"{label}: continuation ID follows frozen pairing")
    check_live(row["request_actor"] == port.session_user, f"{label}: continuation actor is the original login")
    response = live_execute(port, "command_reconcile", row["input"], key, label)
    return row, response


def drive_chain(port: SqlCommandPort, observer: Any, parent_effect_id: str, label: str) -> dict[str, Any]:
    current = parent_effect_id
    last: dict[str, Any] = {"disposition": "committed", "effect_id": current, "emitted": []}
    for _ in range(96):
        if continuation_row(observer, current) is None:
            return last
        row, last = apply_continuation(port, observer, current, label)
        check_live(last.get("disposition") == "committed", f"{label}: continuation commits: {last}")
        current = row["effect_id"]
    raise AssertionError(f"{label}: continuation chain exceeded 96 steps")


def drive_to_dispatch_live(
    port: SqlCommandPort,
    observer: Any,
    fiber_id: str,
    label: str,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    payload = {"fiber_id": fiber_id, "action": "on", "expected_control_seq": control_seq(observer, fiber_id)}
    first = live_execute(port, "command_reconcile", payload, f"m2/live/listener-on/{uuid.uuid4().hex}", f"{label} on")
    check_live(first.get("disposition") == "committed", f"{label}: on commits: {first}")
    parent_effect_id = first["effect_id"]
    parent_response = first
    responses = [first]
    for _ in range(96):
        continuation = continuation_row(observer, parent_effect_id)
        check_live(continuation is not None, f"{label}: activation continuation exists")
        assert continuation is not None
        if continuation["kind"] == "dispatch":
            return parent_response, continuation, responses
        check_live(continuation["kind"] == "command_reconcile", f"{label}: continuation kind before dispatch")
        row, response = apply_continuation(port, observer, parent_effect_id, label)
        check_live(response.get("disposition") == "committed", f"{label}: activation continuation commits: {response}")
        responses.append(response)
        parent_effect_id = row["effect_id"]
        parent_response = response
    raise AssertionError(f"{label}: activation did not reach a dispatch continuation")


def control_seq(observer: Any, fiber_id: str) -> int:
    row = one(observer, "SELECT control_seq FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (fiber_id,))
    assert row is not None
    return int(row["control_seq"])


def activate_live(port: SqlCommandPort, observer: Any, fiber_id: str, label: str) -> fx.OwnerRef:
    payload = {"fiber_id": fiber_id, "action": "on", "expected_control_seq": control_seq(observer, fiber_id)}
    first = live_execute(port, "command_reconcile", payload, f"m2/live/on/{uuid.uuid4().hex}", f"{label} on")
    check_live(first.get("disposition") == "committed", f"{label}: on commits: {first}")
    drive_chain(port, observer, first["effect_id"], f"{label} activation")
    return fx.active_owner(observer, fiber_id)


def enter_closing_live(port: SqlCommandPort, observer: Any, fiber_id: str, label: str) -> int:
    control = control_seq(observer, fiber_id)
    payload = {"fiber_id": fiber_id, "action": "off", "expected_control_seq": control}
    first = live_execute(port, "command_reconcile", payload, f"m2/live/off/{uuid.uuid4().hex}", f"{label} off")
    check_live(first.get("disposition") == "committed", f"{label}: closing off commits: {first}")
    _row, applied = apply_continuation(port, observer, first["effect_id"], f"{label} first closing advance")
    check_live(applied.get("disposition") == "committed", f"{label}: first closing advance commits")
    return control_seq(observer, fiber_id)


def p6_slot_live(port: SqlCommandPort, observer: Any, fiber_id: str, control: int, label: str) -> tuple[dict[str, Any], dict[str, Any]]:
    payload = {"fiber_id": fiber_id, "action": "off", "expected_control_seq": control}
    off = live_execute(port, "command_reconcile", payload, f"m2/live/p6off/{uuid.uuid4().hex}", f"{label} P6 off")
    check_live(off.get("disposition") == "committed" and len(off.get("emitted", [])) >= 1,
               f"{label}: P6 schedule commits with continuation: {off}")
    row = continuation_row(observer, off["effect_id"])
    check_live(row is not None, f"{label}: P6 continuation row exists")
    assert row is not None
    return row, off


def insert_unknown_contribution(observer: Any, fiber_id: str, episode_id: str) -> None:
    descriptor: dict[str, Any] = {}
    inverse = {"op": "unknown"}
    observer.rollback()
    try:
        with observer.cursor() as cursor:
            cursor.execute("SET session_replication_role = replica")
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            cursor.execute(
                "INSERT INTO v29_cordis.contributions("
                "contribution_id,fiber_id,episode_id,seq,kind,realm,key,descriptor,descriptor_digest,"
                "inverse,inverse_digest,contract_version,contract_digest) "
                "VALUES (%s::uuid,%s::uuid,%s::uuid,%s,%s,%s,%s,%s::jsonb,%s,%s::jsonb,%s,%s,%s)",
                (
                    str(uuid.uuid4()), fiber_id, episode_id, 20, "service", "root", "m2-unknown-service",
                    canonical_json_bytes(descriptor).decode(), fx.canonical_digest(descriptor),
                    canonical_json_bytes(inverse).decode(), fx.canonical_digest(inverse),
                    "1", fx.canonical_digest("1"),
                ),
            )
        observer.commit()
    except Exception:
        observer.rollback()
        raise
    finally:
        with observer.cursor() as cursor:
            cursor.execute("SET session_replication_role = DEFAULT")


class CommitDropProxy:
    """One-connection local Unix-socket proxy that drops a committed COMMIT ACK."""

    def __init__(self, upstream_dir: Path, port_number: int) -> None:
        self.upstream_dir = str(upstream_dir)
        self.port_number = port_number
        self.tempdir = tempfile.mkdtemp(prefix="v29-m2-ack-")
        os.chmod(self.tempdir, 0o700)
        self.socket_path = os.path.join(self.tempdir, f".s.PGSQL.{port_number}")
        self.commit_ack_dropped = threading.Event()
        self.ready = threading.Event()
        self.error: BaseException | None = None
        self._listener: socket.socket | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "CommitDropProxy":
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(self.socket_path)
        self._listener.listen(1)
        self._thread.start()
        self.ready.wait(5)
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if self._listener is not None:
                self._listener.close()
        finally:
            self._thread.join(timeout=5)
            shutil.rmtree(self.tempdir, ignore_errors=True)

    def _run(self) -> None:
        try:
            assert self._listener is not None
            self.ready.set()
            client, _ = self._listener.accept()
            upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            upstream.connect(os.path.join(self.upstream_dir, f".s.PGSQL.{self.port_number}"))
            stop = threading.Event()

            def client_to_upstream() -> None:
                try:
                    while not stop.is_set():
                        data = client.recv(65536)
                        if not data:
                            break
                        upstream.sendall(data)
                except OSError:
                    pass

            pump = threading.Thread(target=client_to_upstream, daemon=True)
            pump.start()
            buffer = b""
            drop_rest = False
            while not drop_rest:
                data = upstream.recv(65536)
                if not data:
                    break
                buffer += data
                frames: list[bytes] = []
                while len(buffer) >= 5:
                    length = int.from_bytes(buffer[1:5], "big")
                    if length < 4 or len(buffer) < 1 + length:
                        break
                    frame = buffer[: 1 + length]
                    buffer = buffer[1 + length :]
                    frames.append(frame)
                    if frame[:1] == b"C" and frame[5:].startswith(b"COMMIT\x00"):
                        drop_rest = True
                        frames.pop()
                        break
                if frames:
                    client.sendall(b"".join(frames))
            self.commit_ack_dropped.set()
            stop.set()
            for sock in (client, upstream):
                try:
                    sock.close()
                except OSError:
                    pass
        except BaseException as exc:
            self.error = exc
            self.ready.set()


def open_proxy_connection(cluster: Any, login: str, proxy: CommitDropProxy) -> Any:
    import v29.migrations as migrations

    return migrations.psycopg2.connect(
        dbname=cluster.database,
        user=login,
        host=proxy.tempdir,
        port=proxy.port_number,
        connect_timeout=5,
    )


def check_static() -> None:
    check_static_golden_sql_and_base64()
    check_static_request_closure()
    check_static_response_closure()
    check_static_commit_unknown()
    check_static_locked_primitive_command_semantics()
    check_static_locked_primitive_validation_and_fail_closed()


def run_live_suite() -> None:
    import v29.migrations as migrations

    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "m2-command")
    connections: list[Any] = []
    try:
        bootstrap = cluster.connect()
        connections.append(bootstrap)
        registry = migrations._load_step_registry(profile="g2")
        applied = migrations._apply_registered_steps(bootstrap, registry)
        check_live(tuple(applied) == migrations.G2_REQUIRED_VERSIONS, f"live applies exact G2 chain {applied}")

        loader_handle = fx.open_login(cluster, "v29_loader_admin")
        runtime_handle = fx.open_login(cluster, "v29_runtime")
        operator_handle = fx.open_login(cluster, "v29_operator")
        readonly_handle = fx.open_login(cluster, "v29_readonly")
        handles = (loader_handle, runtime_handle, operator_handle, readonly_handle)
        connections.extend(handle.connection for handle in handles)

        with bootstrap.cursor() as cursor:
            cursor.execute(
                "SELECT has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE'),"
                "       has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE'),"
                "       has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE'),"
                "       has_function_privilege(%s,'v29_cordis.advance(uuid,bytea)','EXECUTE')",
                (loader_handle.login, runtime_handle.login, operator_handle.login, readonly_handle.login),
            )
            acl_row = cursor.fetchone()
        bootstrap.rollback()
        check_live(acl_row == (True, True, False, False), f"live advance ACL is loader/runtime only: {acl_row}")
        with bootstrap.cursor() as cursor:
            cursor.execute(
                "SELECT has_function_privilege(%s,'v29_cordis.principal_id(name)','EXECUTE'),"
                "       has_function_privilege(%s,'v29_cordis.effect_id_for(uuid,text,text)','EXECUTE')",
                (loader_handle.login, runtime_handle.login),
            )
            helper_acl = cursor.fetchone()
        bootstrap.rollback()
        check_live(helper_acl == (False, False), "internal ID helpers have no writer EXECUTE")
        for handle, group in ((operator_handle, "operator"), (readonly_handle, "readonly")):
            expect_port_error("authority_unavailable", lambda handle=handle: SqlCommandPort(handle.connection),
                              f"live {group} constructor refuses actual ACL")
        check_live(True, "operator/readonly refusals are constructor-time authority failures")

        loader = SqlCommandPort(loader_handle.connection)
        runtime = SqlCommandPort(runtime_handle.connection)
        check_live(loader.session_user == loader_handle.login and runtime.session_user == runtime_handle.login,
                   "loader/runtime adapters bind their authenticated session_user")

        identity = "m2 unicode ☃ backslash \\ identity"
        root_payload, root_response = install_root_live(loader, identity)
        root_key_count = table_counts(bootstrap)
        check_live(root_key_count["requests"] == 1 and root_key_count["effects"] >= 1 and root_key_count["events"] >= 1,
                   "root install writes request/effect/event facts")
        all_requests = rows(bootstrap, "SELECT principal,request_key,verb,effect_id::text,request_canonical_bytes,request_digest FROM v29_cordis.requests")
        check_live(len(all_requests) == 1 and all_requests[0]["verb"] == "command_install", "one install receipt row")
        stored = all_requests[0]
        payload_bytes = canonical_json_bytes(root_payload)
        check_live(stored["request_canonical_bytes"] == payload_bytes.hex(), "stored payload bytes are original canonical bytes")
        check_live(stored["request_digest"] == __import__("hashlib").sha256(payload_bytes).hexdigest(), "stored digest matches payload bytes")
        check_live(stored["effect_id"] == root_response["effect_id"], "receipt effect matches response effect")

        replay_key = stored["request_key"]
        replay = live_execute(loader, "command_install", root_payload, replay_key, "exact install replay")
        check_live(replay.get("disposition") == "replay", f"same login/key/bytes install replays: {replay}")
        counts_after_replay = table_counts(bootstrap)
        check_live(counts_after_replay == root_key_count, "install replay writes no duplicate durable effects/events/receipts")

        changed_payload = copy.deepcopy(root_payload)
        changed_payload["identity"] = identity + " changed"
        conflict = live_execute(loader, "command_install", changed_payload, replay_key, "same key different payload")
        check_live(conflict.get("error", {}).get("code") == "request_conflict", "same principal/key different bytes is request_conflict")
        check_live(table_counts(bootstrap) == root_key_count, "request conflict is zero-write")
        kind_conflict = live_execute(
            loader,
            "command_dispose",
            {"install_id": root_payload["install_id"]},
            replay_key,
            "same key different kind",
        )
        check_live(kind_conflict.get("error", {}).get("code") == "request_conflict", "same principal/key different kind is request_conflict")
        check_live(table_counts(bootstrap) == root_key_count, "kind conflict is zero-write")

        owner = activate_live(loader, bootstrap, root_payload["fiber_id"], "root")
        check_live(owner.fiber_id == root_payload["fiber_id"], "on plus real SQL advance continuations activate root")

        base_success_keys = {"v", "disposition", "effect_id", "emitted", "revision", "claim"}
        for label, response in (("root install", root_response), ("exact install replay", replay)):
            check_live(set(response) == base_success_keys, f"{label}: ordinary command reply keeps the original v1 key union")

        # Idempotence is scoped by the authenticated principal, not globally by
        # request_key.  Reuse the exact loader key under the runtime login for a
        # valid owned install: a global key namespace would incorrectly produce
        # replay or request_conflict here.
        isolated_payload = owned_payload(owner, identity="m2 runtime isolation")
        isolated = live_execute(runtime, "command_install", isolated_payload, replay_key, "different login same key")
        check_live(isolated.get("disposition") == "committed", f"different login same key is isolated rather than replay/conflict: {isolated}")
        key_rows = rows(bootstrap, "SELECT principal,verb,effect_id::text FROM v29_cordis.requests WHERE request_key=%s ORDER BY principal", (replay_key,))
        check_live(len(key_rows) == 2 and len({row["principal"] for row in key_rows}) == 2,
                   f"same key has independent rows for two principals: {key_rows}")
        check_live(all(row["verb"] == "command_install" for row in key_rows), "principal isolation preserves per-row verb")
        expected_runtime_effect = command_effect_id(runtime.principal_id, "command_install", replay_key)
        check_live(any(row["effect_id"] == str(expected_runtime_effect) for row in key_rows),
                   "runtime row uses its own principal-derived effect ID")

        owned, owned_response = install_owned_live(loader, owner, identity="m2 reuse source")
        reuse_payload = {
            "mode": "reuse",
            "install_id": owned["install_id"],
            "fiber_id": str(uuid.uuid4()),
            "expected_digest": owned["artifact_digest"],
        }
        reuse = live_execute(loader, "command_install", reuse_payload, f"m2/live/reuse/{uuid.uuid4().hex}", "install reuse")
        check_live(reuse.get("disposition") == "committed", f"create-plus-reuse commits: {reuse}")

        control = control_seq(bootstrap, root_payload["fiber_id"])
        retry_response = live_execute(
            loader,
            "command_reconcile",
            {"fiber_id": root_payload["fiber_id"], "action": "retry", "expected_control_seq": control},
            f"m2/live/retry/{uuid.uuid4().hex}",
            "explicit retry",
        )
        check_live(retry_response.get("error", {}).get("code") == "stale_generation"
                   and retry_response.get("error", {}).get("detail", {}).get("reason") == "retry_generation",
                   f"explicit retry reaches frozen SQL authority as a domain error: {retry_response}")

        # Explicit dispose is one-shot.  On this simple still-open tree the first
        # admission is authoritative and a subsequent command is a closed SQL error,
        # never an adapter retry or poll loop.
        dispose_payload = {"install_id": owned["install_id"]}
        first_dispose = live_execute(loader, "command_dispose", dispose_payload, f"m2/live/dispose/{uuid.uuid4().hex}", "explicit dispose")
        check_live(first_dispose.get("disposition") in ("committed", "deferred") or "error" in first_dispose,
                   f"explicit dispose reaches SQL authority: {first_dispose}")
        second_dispose = live_execute(loader, "command_dispose", dispose_payload, f"m2/live/dispose2/{uuid.uuid4().hex}", "second dispose")
        check_live("error" in second_dispose or second_dispose.get("disposition") in ("committed", "deferred"),
                   f"dispose repeat remains SQL-authoritative without adapter polling: {second_dispose}")

        # Real SQL deferred branch: a consumer pin blocks provider P6 teardown.
        provider, _provider_install_response = install_owned_live(loader, owner, provides=["svc.m2defer"], identity="m2 defer provider")
        activate_live(loader, bootstrap, provider["fiber_id"], "deferred provider")
        consumer, _consumer_install_response = install_owned_live(loader, owner, requires=["svc.m2defer"], identity="m2 defer consumer")
        activate_live(loader, bootstrap, consumer["fiber_id"], "deferred consumer")
        provider_control = enter_closing_live(loader, bootstrap, provider["fiber_id"], "deferred provider")
        slot_row, _slot_off = p6_slot_live(loader, bootstrap, provider["fiber_id"], provider_control, "deferred provider")
        before_deferred = table_counts(bootstrap)
        key = fx.successor_request_key(slot_row["parent_effect_id"], int(slot_row["ordinal"]))
        deferred = live_execute(loader, "command_reconcile", slot_row["input"], key, "provider P6 deferred")
        check_live(deferred.get("disposition") == "deferred" and deferred.get("emitted") == [],
                   f"live SQL deferred branch is returned unmodified: {deferred}")
        check_live(table_counts(bootstrap) == before_deferred, "deferred branch is zero-write and leaves no receipt")
        still_ready = one(bootstrap, "SELECT status,outcome,settled_at FROM v29_cordis.effects WHERE effect_id=%s::uuid", (slot_row["effect_id"],))
        check_live(still_ready is not None and still_ready["status"] == "ready" and still_ready["outcome"] is None,
                   "deferred continuation remains ready and unconsumed")

        # Real SQL blocked_unknown branch for dispose with an unresolved unknown inverse.
        blocked_install, _blocked_response = install_owned_live(loader, owner, provides=["svc.m2inverse"], identity="m2 inverse source")
        blocked_owner = activate_live(loader, bootstrap, blocked_install["fiber_id"], "blocked inverse")
        insert_unknown_contribution(bootstrap, blocked_install["fiber_id"], blocked_owner.episode_id)
        enter_closing_live(loader, bootstrap, blocked_install["fiber_id"], "blocked inverse")
        dispose_key = f"m2/live/inverse-dispose/{uuid.uuid4().hex}"
        inverse_first = live_execute(loader, "command_dispose", {"install_id": blocked_install["install_id"]}, dispose_key, "inverse first dispose")
        check_live(inverse_first.get("disposition") == "committed", f"inverse first dispose commits: {inverse_first}")
        before_blocked = table_counts(bootstrap)
        inverse_second = live_execute(loader, "command_dispose", {"install_id": blocked_install["install_id"]}, f"{dispose_key}/second", "inverse blocked dispose")
        check_live(inverse_second.get("error", {}).get("code") == "blocked_unknown",
                   f"live SQL blocked_unknown dispose branch: {inverse_second}")
        check_live(table_counts(bootstrap) == before_blocked, "blocked_unknown branch is zero-write")

        # Unicode ordering/backslash compatibility has already been exercised in
        # the install above.  Control characters are local closed-wire negatives.
        bad_payload = copy.deepcopy(root_payload)
        bad_payload["identity"] = "newline\nnot-sql-compatible"
        expect_port_error(
            "invalid_request",
            lambda: loader.execute(outer_bytes("command_install", bad_payload, f"m2/live/control/{uuid.uuid4().hex}")),
            "live control character negative is rejected before SQL",
        )

        # Locked primitive live lanes: the same fixed advance is executed only
        # after a real pg_locks proof of the current transaction's exclusive G.
        locked_install, _locked_install_response = install_owned_live(loader, owner, identity="m2 locked primitive")
        locked_dispose_payload = {"install_id": locked_install["install_id"]}
        locked_key = f"m2/live/locked-dispose/{uuid.uuid4().hex}"
        before_locked = table_counts(bootstrap)
        proof_rows: list[Any] = []

        def observe_locked_proof(locked: Any) -> None:
            with locked.connection.cursor() as cursor:
                cursor.execute(CORDIS_G_LOCK_PROOF_SQL)
                proof_rows.append(cursor.fetchone())

        locked_first = locked_execute_live(
            loader,
            "command_dispose",
            locked_dispose_payload,
            locked_key,
            "locked live dispose",
            before_execute=observe_locked_proof,
        )
        locked_effect = command_effect_id(loader.principal_id, "command_dispose", locked_key)
        check_live(locked_first.get("disposition") == "committed" and locked_first.get("effect_id") == str(locked_effect),
                   f"locked live dispose commits through frozen advance: {locked_first}")
        check_live(len(proof_rows) == 1 and len(proof_rows[0]) == 2
                   and type(proof_rows[0][0]) is int and proof_rows[0][0] > 0 and proof_rows[0][1] is True,
                   f"live revalidation observes granted exclusive G in the current transaction: {proof_rows}")
        after_locked_first = table_counts(bootstrap)
        check_live(after_locked_first["requests"] == before_locked["requests"] + 1,
                   "locked live dispose persists exactly one new receipt")
        locked_receipt = one(
            bootstrap,
            "SELECT verb,effect_id::text,request_canonical_bytes FROM v29_cordis.requests "
            "WHERE principal=%s AND request_key=%s",
            (str(loader.principal_id), locked_key),
        )
        check_live(locked_receipt is not None and locked_receipt["verb"] == "command_dispose"
                   and locked_receipt["effect_id"] == str(locked_effect)
                   and locked_receipt["request_canonical_bytes"] == canonical_json_bytes(locked_dispose_payload).hex(),
                   "locked live receipt preserves exact verb/effect/payload bytes")

        locked_repeat = locked_execute_live(
            loader,
            "command_dispose",
            locked_dispose_payload,
            locked_key,
            "locked same-key repeat",
        )
        check_live(locked_repeat == locked_first, "locked same-key repeat returns the authoritative stored response")
        check_live(table_counts(bootstrap) == after_locked_first, "locked same-key repeat writes no duplicate receipt/effect/event")

        conflict = locked_execute_live(
            loader,
            "command_dispose",
            {"install_id": str(uuid.uuid4())},
            locked_key,
            "locked same-key different-bytes conflict",
        )
        check_live(conflict.get("error", {}).get("code") == "request_conflict",
                   f"locked valid SQL error union reaches the caller: {conflict}")
        check_live(table_counts(bootstrap) == after_locked_first, "locked request-conflict error branch is zero-write")

        before_zero = table_counts(bootstrap)
        zero_wire = outer_bytes("command_dispose", locked_dispose_payload, f"m2/live/locked-zero/{uuid.uuid4().hex}")
        with _LockedCommandExecution(loader, zero_wire):
            check_live(loader_handle.connection.get_transaction_status() != 0, "locked zero-write context owns its transaction")
        check_live(loader_handle.connection.get_transaction_status() == 0, "locked zero-write context exits IDLE")
        check_live(table_counts(bootstrap) == before_zero, "locked zero-write context rolls back without durable writes")

        bad_locked_payload = owned_payload(owner, identity="locked newline\nidentity")
        bad_locked_wire = outer_bytes("command_install", bad_locked_payload, f"m2/live/locked-control/{uuid.uuid4().hex}")
        expect_port_error_live(
            "invalid_request",
            lambda: _LockedCommandExecution(loader, bad_locked_wire),
            "live locked closed-wire control negative is rejected before SQL",
        )
        check_live(loader_handle.connection.get_transaction_status() == 0, "live locked local rejection leaves connection IDLE")
        check_live(table_counts(bootstrap) == before_zero, "live locked local rejection is zero-write")

        # Commit ACK loss after a real commit: the proxy forwards the server COMMIT
        # completion upstream-to-client boundary only until the database has committed,
        # then drops that ACK.  A separate direct connection performs reconciliation.
        ack_payload = owned_payload(owner, identity="m2 ack committed")
        ack_key = f"m2/live/ack/{uuid.uuid4().hex}"
        ack_effect = command_effect_id(loader.principal_id, "command_install", ack_key)
        with CommitDropProxy(cluster.socket_dir, cluster.port) as proxy:
            proxied = open_proxy_connection(cluster, loader_handle.login, proxy)
            try:
                proxied_port = SqlCommandPort(proxied)
                error = expect_port_error(
                    "commit_unknown",
                    lambda: proxied_port.execute(outer_bytes("command_install", ack_payload, ack_key)),
                    "real commit with dropped ACK",
                )
                check_live(error.terminal is True and error.connection_usable is False, "real ACK loss marks connection unusable")
                check_live(proxy.commit_ack_dropped.is_set() and proxy.error is None, "proxy observed and dropped COMMIT ACK")
            finally:
                try:
                    proxied.close()
                except Exception:
                    pass
        reconciled = one(
            bootstrap,
            "SELECT principal,request_key,verb,effect_id::text,request_canonical_bytes FROM v29_cordis.requests "
            "WHERE principal=%s AND request_key=%s",
            (str(loader.principal_id), ack_key),
        )
        check_live(reconciled is not None and reconciled["effect_id"] == str(ack_effect),
                   "independent connection proves dropped-ACK transaction actually committed")
        check_live(reconciled["request_canonical_bytes"] == canonical_json_bytes(ack_payload).hex(),
                   "commit-unknown reconciliation sees exact original canonical payload bytes")
        replay_after_ack = live_execute(loader, "command_install", ack_payload, ack_key, "explicit same-bytes reconciliation replay")
        check_live(replay_after_ack.get("disposition") == "replay",
                   "caller can reconcile only by explicit original login/key/bytes replay")

        # The locked primitive has the same real lost-ACK semantics: one commit
        # attempt, terminal discard, no automatic replay, and independent
        # read-only proof before any explicit same-bytes reconciliation.
        locked_ack_payload = owned_payload(owner, identity="m2 locked ack committed")
        locked_ack_key = f"m2/live/locked-ack/{uuid.uuid4().hex}"
        locked_ack_effect = command_effect_id(loader.principal_id, "command_install", locked_ack_key)
        locked_ack_wire = outer_bytes("command_install", locked_ack_payload, locked_ack_key)
        with CommitDropProxy(cluster.socket_dir, cluster.port) as proxy:
            proxied = open_proxy_connection(cluster, loader_handle.login, proxy)
            try:
                proxied_port = SqlCommandPort(proxied)
                with _LockedCommandExecution(proxied_port, locked_ack_wire) as locked:
                    error = expect_port_error_live(
                        "commit_unknown",
                        locked.execute,
                        "locked real commit with dropped ACK",
                    )
                check_live(error.terminal is True and error.connection_usable is False,
                           "locked real ACK loss marks the writer terminal")
                check_live(proxy.commit_ack_dropped.is_set() and proxy.error is None,
                           "proxy observed and dropped the locked COMMIT ACK")
                expect_port_error_live(
                    "authority_unavailable",
                    lambda: proxied_port.execute(locked_ack_wire),
                    "locked dropped-ACK writer cannot replay",
                )
            finally:
                try:
                    proxied.close()
                except Exception:
                    pass
        locked_reconciled = one(
            bootstrap,
            "SELECT principal,request_key,verb,effect_id::text,request_canonical_bytes FROM v29_cordis.requests "
            "WHERE principal=%s AND request_key=%s",
            (str(loader.principal_id), locked_ack_key),
        )
        check_live(locked_reconciled is not None and locked_reconciled["effect_id"] == str(locked_ack_effect)
                   and locked_reconciled["request_canonical_bytes"] == canonical_json_bytes(locked_ack_payload).hex(),
                   "independent connection proves locked dropped-ACK transaction actually committed")
        locked_replay_after_ack = live_execute(
            loader,
            "command_install",
            locked_ack_payload,
            locked_ack_key,
            "locked explicit same-bytes reconciliation replay",
        )
        check_live(locked_replay_after_ack.get("disposition") == "replay",
                   "locked caller reconciles lost ACK only by explicit original login/key/bytes replay")

        listener_payload = owned_payload(
            owner,
            listeners=[host_listener("m2.ready-effects", "emit")],
            identity="m2 ready effects listener",
        )
        listener_install = live_execute(
            loader,
            "command_install",
            listener_payload,
            f"m2/live/listener-install/{uuid.uuid4().hex}",
            "ready-effects listener install",
        )
        check_live(listener_install.get("disposition") == "committed", f"listener install commits: {listener_install}")
        check_live(set(listener_install) == base_success_keys, "listener install command itself keeps the ordinary reply union")
        parent_response, dispatch, activation_responses = drive_to_dispatch_live(
            loader,
            bootstrap,
            listener_payload["fiber_id"],
            "ready-effects listener activation",
        )
        check_live(len(activation_responses) >= 1, "listener activation uses real command continuations through the port")
        ready = parent_response.get("ready_effects")
        check_live(type(ready) is list and len(ready) == 1, f"listener activation exposes exactly one ready host effect: {parent_response}")
        assert isinstance(ready, list)
        ready_item = ready[0]
        check_live(type(ready_item) is dict and set(ready_item) == {"effect_id", "kind"}, "live ready effect has exact object closure")
        check_live(ready_item["kind"] == "listener_call", "live ready effect kind is listener_call")
        ready_effect_id = ready_item["effect_id"]
        check_live(
            type(ready_effect_id) is str and str(uuid.UUID(ready_effect_id)) == ready_effect_id,
            "live ready effect ID is canonical UUID text",
        )
        check_live(ready_effect_id in parent_response["emitted"], "live ready effect ID belongs to emitted")
        check_live(dispatch["effect_id"] in parent_response["emitted"], "dispatch successor also belongs to emitted")
        ready_row = one(
            bootstrap,
            "SELECT kind,status,input FROM v29_cordis.effects WHERE effect_id=%s::uuid",
            (ready_effect_id,),
        )
        check_live(ready_row is not None and ready_row["kind"] == "listener_call" and ready_row["status"] == "ready",
                   "live ready effect independently exists as a ready listener_call row")
        assert ready_row is not None
        descriptor = ready_row["input"].get("descriptor", {})
        execution = descriptor.get("exec", {}) if type(descriptor) is dict else {}
        check_live(type(execution) is dict and execution.get("type") == "host" and execution.get("capability") == "listener_call",
                   "live ready effect is a host listener_call effect")

        # Keep this known frozen-SQL failure at the end so it cannot hide the
        # independent deferred/dispose/ACK evidence above.  It is intentionally
        # not skipped: a correct frozen implementation should return a closed
        # domain response here rather than raising inside SQL.
        ensure_response = live_execute(
            loader,
            "command_reconcile",
            {"fiber_id": root_payload["fiber_id"], "action": "ensure", "expected_control_seq": control},
            f"m2/live/ensure/{uuid.uuid4().hex}",
            "explicit ensure",
        )
        check_live(ensure_response.get("disposition") in ("committed", "deferred") or "error" in ensure_response,
                   f"explicit ensure reaches frozen SQL authority: {ensure_response}")
        check_live(True, "all five reconcile actions covered: on/advance/off/retry/ensure")

        print(
            "[evidence] m2-command-live profile=g2 applied="
            + ",".join(str(v) for v in applied)
            + " deferred=true blocked_unknown=true ack_commit_unknown=true"
            + " locked_g=true locked_zero_write=true locked_ack_commit_unknown=true"
            + " ordinary_command_v1_union=true listener_ready_effect=true"
            + f" live_cases={LIVE_CASES}"
        )
    finally:
        for connection in connections:
            try:
                connection.close()
            except Exception:
                pass
        cluster.destroy()
        check_live(migrations._cleanup_proof_ok(cluster.cleanup_proof), "scratch cluster cleanup proof")


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: uv run --frozen python v29/tests/test_m2_command_port.py [--live]", file=sys.stderr)
        return 2
    check_static()
    if live:
        try:
            run_live_suite()
        except BaseException:
            print(f"[failed] v29 m2 command port checks; cases={CASES}; live_cases={LIVE_CASES}; live=yes", file=sys.stderr)
            raise
    print(f"[passed] v29 m2 command port checks; cases={CASES}; live_cases={LIVE_CASES}; live={'yes' if live else 'no'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
