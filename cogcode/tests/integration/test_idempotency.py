"""C1 gate: idempotent command transactions (blueprint §11.1)."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from cogcode.domain.canonical import content_hash  # noqa: E402
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.storage.db import jsonb, transaction  # noqa: E402
from cogcode.storage.repository import (  # noqa: E402
    CommandOutcome,
    CommandStore,
    EventLog,
)
from tests.support.check import case, check, equal, main, raises  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402

PROJECT_ID = str(uuid.uuid4())
ACTOR_ID = str(uuid.uuid4())
OTHER_ACTOR_ID = str(uuid.uuid4())
CORRELATION_ID = str(uuid.uuid4())

KEY = "command-key-1"
OTHER_KEY = "command-key-2"
HASH_A = content_hash({"command": "a"})
HASH_B = content_hash({"command": "b"})


def _execute(conn, statement: str, params: tuple = ()) -> None:
    with transaction(conn):
        with conn.cursor() as cur:
            cur.execute(statement, params)


def _rows(conn, statement: str, params: tuple = ()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(statement, params)
        rows = [dict(row) for row in cur.fetchall()]
    conn.commit()
    return rows


def _scalar(conn, statement: str, params: tuple = ()):
    return next(iter(_rows(conn, statement, params)[0].values()))


def _seed(conn) -> None:
    _execute(
        conn,
        "INSERT INTO cogcode.projects (project_id, name) VALUES (%s, %s)",
        (PROJECT_ID, "idempotency"),
    )
    for actor_id, display in ((ACTOR_ID, "actor-1"), (OTHER_ACTOR_ID, "actor-2")):
        _execute(
            conn,
            "INSERT INTO cogcode.actors (actor_id, kind, display) VALUES (%s, %s, %s)",
            (actor_id, "model", display),
        )


def _counts(conn) -> tuple[int, int, int]:
    return (
        int(_scalar(conn, "SELECT count(*) FROM cogcode.command_requests")),
        int(_scalar(conn, "SELECT count(*) FROM cogcode.events")),
        int(_scalar(conn, "SELECT count(*) FROM cogcode.intakes")),
    )


def test_idempotent_replay(db) -> None:
    conn = db["conn"]
    calls = {"count": 0}

    def handler(tx):
        calls["count"] += 1
        with tx.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cogcode.intakes
                    (intake_id, project_id, intake_hash, content)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    PROJECT_ID,
                    content_hash({"intake": calls["count"]}),
                    jsonb({"call": calls["count"]}),
                ),
            )
        return CommandOutcome(
            response={"ok": True, "call": calls["count"]},
            event_type="test.command",
            event_payload={"call": calls["count"]},
            project_id=PROJECT_ID,
            correlation_id=CORRELATION_ID,
        )

    before = _counts(conn)
    first = CommandStore.execute(conn, ACTOR_ID, KEY, HASH_A, handler)
    equal(first, {"ok": True, "call": 1})
    equal(calls["count"], 1, "handler must run once for a new key")
    after_first = _counts(conn)
    equal(after_first[0], before[0] + 1, "one command request row")
    equal(after_first[1], before[1] + 1, "one event row")
    equal(after_first[2], before[2] + 1, "handler writes committed")

    stored = _rows(
        conn,
        "SELECT request_hash, status, response, event_id FROM cogcode.command_requests "
        "WHERE actor_id = %s AND idempotency_key = %s",
        (ACTOR_ID, KEY),
    )[0]
    equal(stored["request_hash"], HASH_A)
    equal(stored["status"], "succeeded")
    equal(stored["response"], {"ok": True, "call": 1})
    check(stored["event_id"] is not None, "command request must reference its event")

    # Same key and hash: stored response, no handler call, no new event.
    replay = CommandStore.execute(conn, ACTOR_ID, KEY, HASH_A, handler)
    equal(replay, first)
    equal(calls["count"], 1, "replay must not call the handler")
    equal(_counts(conn), after_first, "replay must not add rows")

    # Same key, different request hash: conflict, still no handler call.
    conflict = raises(
        CogcodeError,
        lambda: CommandStore.execute(conn, ACTOR_ID, KEY, HASH_B, handler),
        "different request hash must conflict",
    )
    equal(conflict.code, ErrorCode.REQUEST_CONFLICT)
    equal(calls["count"], 1, "conflict must not call the handler")
    equal(_counts(conn), after_first, "conflict must not add rows")

    # The same key is scoped to an actor: a second actor can execute it.
    other = CommandStore.execute(conn, OTHER_ACTOR_ID, KEY, HASH_B, handler)
    equal(other, {"ok": True, "call": 2})
    equal(calls["count"], 2)
    equal(_counts(conn)[0], after_first[0] + 1)


def test_handler_failure_rolls_back_everything(db) -> None:
    conn = db["conn"]
    before = _counts(conn)

    def boom(tx):
        with tx.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cogcode.intakes
                    (intake_id, project_id, intake_hash, content)
                VALUES (%s, %s, %s, %s)
                """,
                (
                    str(uuid.uuid4()),
                    PROJECT_ID,
                    content_hash({"intake": "boom"}),
                    jsonb({"boom": True}),
                ),
            )
        raise RuntimeError("handler failed")

    raises(RuntimeError, lambda: CommandStore.execute(conn, ACTOR_ID, OTHER_KEY,
                                                      HASH_A, boom))
    equal(_counts(conn), before,
          "failed handler must leave no request, event or intake row")
    equal(
        int(_scalar(
            conn,
            "SELECT count(*) FROM cogcode.intakes WHERE intake_hash = %s",
            (content_hash({"intake": "boom"}),),
        )),
        0,
        "handler write must be rolled back",
    )
    # The session must remain usable after the rollback.
    equal(
        int(_scalar(conn, "SELECT count(*) FROM cogcode.projects")),
        1,
        "session remains usable after rollback",
    )


def test_event_log_append(db) -> None:
    conn = db["conn"]
    before = int(_scalar(conn, "SELECT count(*) FROM cogcode.events"))
    event_id = EventLog.append(
        conn,
        project_id=PROJECT_ID,
        event_type="test.direct",
        actor_id=ACTOR_ID,
        correlation_id=CORRELATION_ID,
        payload={"direct": True},
    )
    conn.commit()
    equal(
        int(_scalar(conn, "SELECT count(*) FROM cogcode.events")), before + 1
    )
    row = _rows(
        conn,
        "SELECT event_type, payload FROM cogcode.events WHERE event_id = %s",
        (event_id,),
    )[0]
    equal(row["event_type"], "test.direct")
    equal(row["payload"], {"direct": True})


def run_cases(db) -> None:
    conn = db["conn"]
    for name, fn in (
        ("idempotent replay", test_idempotent_replay),
        ("handler failure rolls back", test_handler_failure_rolls_back_everything),
        ("event log append", test_event_log_append),
    ):
        conn.rollback()
        case(name, lambda fn=fn: fn(db))


with fresh_database() as database:
    _seed(database["conn"])
    run_cases(database)

main("test_idempotency")
