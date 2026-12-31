#!/usr/bin/env python3
"""G8 canonical boundary gate: Session and M2-D ports translate both ways.

The frozen Python envelope domain spells controls as ``\\u00xx`` while the
frozen SQL/Rust domain uses short escapes.  This gate exercises the two adapted
ports with *real* SQL and real newline-bearing payloads:

* ``SessionAPI(SqlSessionPort)`` starts a run whose ``input.text`` contains a
  real newline, replays the same request, conflicts on a changed payload, and
  still publishes public-canonical response bytes.
* ``SqlCordisDriverPort`` (M2-D prepare/finish) claims that same run, whose
  stored input/context contains a newline, and settles a model result whose
  text spans two lines through the frozen writer.

It also pins the two static refusal directions: NUL never reaches SQL, and a
SQL response that cannot be translated is rejected before COMMIT.  No provider,
network, or non-scratch PostgreSQL is used.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_m2_session_port as m2s  # noqa: E402
import test_settlement_projection as gc08  # noqa: E402
from v29.contracts import sql_canonical  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json  # noqa: E402
from v29.cordis.sql_port_boundary import PortError  # noqa: E402
from v29.runtime.cordis_sql_driver import SqlCordisDriverPort  # noqa: E402
from v29.runtime.gateway import ExecutionResult  # noqa: E402
from v29.runtime.session import SessionAPI, validate_response_envelope  # noqa: E402
from v29.runtime.sql_session_port import SqlSessionPort  # noqa: E402

CASES = 0
INCARNATION = "g8-canonical-incarnation"


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_error(code: str, fn: Any, label: str) -> PortError:
    global CASES
    CASES += 1
    try:
        fn()
    except PortError as exc:
        if exc.code != code:
            raise AssertionError(f"{label}: expected {code}, got {exc.code}")
        return exc
    raise AssertionError(f"{label}: expected PortError {code}")


class RecordingPort:
    """Record the exact public request and the exact public response bytes."""

    def __init__(self, port: SqlSessionPort) -> None:
        self.port = port
        self.requests: list[bytes] = []
        self.responses: list[bytes] = []

    def send(self, raw: bytes) -> bytes:
        self.requests.append(raw)
        response = self.port.send(raw)
        self.responses.append(response)
        return response


def assert_public_bytes(raw: bytes, label: str) -> dict[str, Any]:
    value = parse_canonical_json(raw)
    check(canonical_json_bytes(value) == raw, f"{label} is public canonical")
    validate_response_envelope(value)
    return value


def static_checks() -> None:
    # Inbound: the caller's bytes stay in the public domain, while the SQL
    # request identity is the translated SQL-domain form.
    port, connection = m2s.static_port()
    public_request = canonical_json_bytes(m2s.request(
        "start", input={"text": "第一行\n第二行", "tab": "a\tb"}))
    returned = port.send(public_request)
    check(len(connection.execute_log) == 1, "one translated SQL call")
    _sql, params = connection.execute_log[0]
    sql_request = bytes(params[0])
    parsed_request = parse_canonical_json(public_request)
    check(sql_request == sql_canonical.encode(parsed_request),
          "the SQL request is the SQL canonical encoding of the public request")
    check(sql_request != public_request,
          "a control-bearing public request is not sent as public bytes")
    check(sql_canonical.decode(sql_request) == parsed_request,
          "SQL request bytes decode back to the same semantic request")
    check(returned == m2s.start_reply() and parse_canonical_json(returned),
          "a control-free SQL reply is republished as public canonical bytes")

    # Outbound: a SQL reply whose only control-bearing field is error.detail is
    # converted into the public domain before it is returned.
    sql_reply_value = {
        "v": 1, "ok": False, "disposition": "conflict",
        "error": {"code": "invalid_args", "retryable": False,
                  "detail": {"reason": "第一行\n第二行\ttab"}},
    }
    sql_reply = sql_canonical.encode(sql_reply_value)
    port, connection = m2s.static_port(sql_reply)
    returned = port.send(canonical_json_bytes(m2s.request("start")))
    parsed = assert_public_bytes(returned, "converted SQL reply")
    check(parsed["error"]["detail"]["reason"] == "第一行\n第二行\ttab",
          "the decoded text is preserved exactly across the domain translation")
    check(b"\\u000a" in returned and b"\\u0009" in returned,
          "the public response uses long control escapes")
    check(returned == canonical_json_bytes(sql_reply_value),
          "the returned bytes are exactly the public canonical form")
    check(connection.commit_count == 1, "a translated reply still commits its transaction")

    # A reply in the wrong domain cannot be translated and must fail closed
    # before COMMIT.
    public_reply = canonical_json_bytes(sql_reply_value)
    port, connection = m2s.static_port(public_reply)
    expect_error("invalid_reply", lambda: port.send(canonical_json_bytes(m2s.request("start"))),
                 "a public-domain reply is refused as non-SQL-canonical")
    check(connection.commit_count == 0 and connection.rollback_count == 1,
          "untranslatable reply rolls back before commit")

    # NUL is refused before any SQL statement (jsonb cannot represent it).
    port, connection = m2s.static_port()
    expect_error("invalid_request", lambda: port.send(canonical_json_bytes(
        m2s.request("start", input={"text": "a\x00b"}))), "NUL request refused pre-SQL")
    check(not connection.execute_log and connection.commit_count == 0
          and connection.rollback_count == 0,
          "NUL request touches no SQL and no transaction")


def request_count(world: Any, request_key: str) -> int:
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
            (world.runtime_login, request_key),
        )
        count = cursor.fetchone()[0]
    world.bootstrap.rollback()
    return int(count)


def live_session_checks(world: Any) -> tuple[str, str, dict[str, Any]]:
    recording = RecordingPort(SqlSessionPort(world.runtime))
    api = SessionAPI(recording, incarnation_id=INCARNATION)
    client_key = "g8-canon-client-" + uuid.uuid4().hex
    request_key = "g8-canon-start-" + uuid.uuid4().hex
    input_value = {"text": "第一行\n第二行", "literal": "\\n", "tab": "a\tb"}
    started = api.start(
        principal=world.runtime_login, client_session_key=client_key,
        request_key=request_key, input=input_value, budget={"steps": 4},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(started["ok"] and started["disposition"] == "committed",
          f"newline start commits through the production port: {started}")
    assert_public_bytes(recording.responses[0], "start response")
    session_id, run_id = str(started["session_id"]), str(started["run_id"])

    public_request = recording.requests[0]
    with world.bootstrap.cursor() as cursor:
        cursor.execute(
            "SELECT verb, request_canonical_bytes, response_envelope FROM v29_cordis.requests "
            "WHERE principal=%s AND request_key=%s",
            (world.runtime_login, request_key),
        )
        receipt = cursor.fetchone()
        cursor.execute("SELECT input FROM v29_cordis.runs WHERE run_id=%s::uuid", (run_id,))
        run_input = cursor.fetchone()[0]
    world.bootstrap.rollback()
    check(receipt is not None and receipt[0] == "start", "the start receipt is durable")
    stored = bytes(receipt[1])
    check(stored == sql_canonical.encode(parse_canonical_json(public_request)),
          "the stored receipt is the SQL canonical request identity")
    check(stored != public_request,
          "the durable identity is not the public canonical byte string")
    check(sql_canonical.decode(stored) == parse_canonical_json(public_request),
          "the durable SQL identity decodes to the same semantic request")
    check(isinstance(receipt[2], dict) and receipt[2].get("disposition") == "committed",
          "the stored response envelope is the committed SQL response")
    check(run_input == input_value, "the run input round-trips with the real newline and tab")

    replay = api.start(
        principal=world.runtime_login, client_session_key=client_key,
        request_key=request_key, input=input_value, budget={"steps": 4},
        catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(replay["disposition"] == "replay" and replay["run_id"] == run_id,
          "the same public request replays to the same run")
    assert_public_bytes(recording.responses[-1], "replay response")
    check(request_count(world, request_key) == 1, "replay writes no second request identity")

    conflict = api.start(
        principal=world.runtime_login, client_session_key=client_key,
        request_key=request_key, input={"text": "第一行\r第二行", "literal": "\\n", "tab": "a\tb"},
        budget={"steps": 4}, catalog={"owner_fiber_id": world.runner_fiber},
    )
    check(not conflict["ok"] and conflict["disposition"] == "conflict"
          and conflict["error"]["code"] == "request_conflict",
          f"one changed control character conflicts: {conflict}")
    assert_public_bytes(recording.responses[-1], "conflict response")
    check(request_count(world, request_key) == 1, "conflict writes no second request identity")

    polled = api.poll(session_id)
    check(polled["ok"], "the read-only poll path still works through the translated port")
    assert_public_bytes(recording.responses[-1], "poll response")

    before = request_count(world, "g8-canon-nul-" + uuid.uuid4().hex)
    nul_key = "g8-canon-nul"
    expect_error("invalid_request", lambda: api.start(
        principal=world.runtime_login, client_session_key="g8-canon-nul-client",
        request_key=nul_key, input={"text": "a\x00b"}, budget={"steps": 1},
        catalog={"owner_fiber_id": world.runner_fiber},
    ), "NUL start is refused before SQL admission")
    check(request_count(world, nul_key) == before == 0,
          "NUL start creates no durable request and no run")
    check(world.runtime.get_transaction_status() == 0, "NUL refusal leaves the runtime IDLE")
    return session_id, run_id, input_value


def live_driver_checks(world: Any, run_id: str, input_value: dict[str, Any]) -> None:
    reader = fx.open_login(world.cluster, "v29_readonly")
    try:
        port = SqlCordisDriverPort(world.runtime, reader.connection, legacy_finish=True)
        prepared = port.prepare({"run_id": run_id})
        check(prepared["disposition"] == "prepared",
              f"a run whose stored context contains a newline is claimable: {prepared}")
        dispatch = prepared["dispatch"]
        check(dispatch.context.get("run_input") == input_value,
              "the newline-bearing dispatch context is accepted unchanged")

        text = "第一行\n第二行"
        result = ExecutionResult("responded_ok", value={
            "text": text, "tool_calls": [], "interaction": None,
            "final": True, "usage": None,
        }, wall_ms=7)
        finished = port.finish({"handle": prepared["handle"], "result": result})
        check(finished["disposition"] == "settled",
              f"M2-D settles a newline model result through the frozen writer: {finished}")
        effect = gc08.effect_row(world.bootstrap, dispatch.effect_id)
        check(effect["status"] == "succeeded" and isinstance(effect["outcome"], dict),
              "the effect is terminal success with a stored outcome")
        body = {"kind": "model_call", "result": {
            "text": text, "tool_calls": [], "interaction": None,
            "final": True, "usage": None}}
        # The stored outcome is the closed settlement envelope; its digest is
        # the SQL-computed ``sha256(canonical_json(p_outcome - receipt_key))``.
        stored_outcome = dict(effect["outcome"])
        check(set(stored_outcome) == {"v", "class", "claim", "body"},
              "the stored outcome is the closed settlement envelope")
        check(stored_outcome["body"] == body,
              "the two-line model text round-trips through the SQL writer unchanged")
        check(effect["outcome_digest"] == sql_canonical.digest(stored_outcome),
              "the terminal digest is the SQL canonical digest of the stored envelope")
        check(sql_canonical.decode(sql_canonical.encode(stored_outcome)) == stored_outcome,
              "the stored envelope is exactly SQL canonical")
    finally:
        reader.connection.close()


def main() -> int:
    static_checks()
    world = gc08.open_world()
    try:
        _session_id, run_id, input_value = live_session_checks(world)
        live_driver_checks(world, run_id, input_value)
    finally:
        gc08.close_world(world)
    print(f"[passed] v29 g8 canonical port; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
