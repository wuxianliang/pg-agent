#!/usr/bin/env python3
"""V29 G5H H3-04: lifecycle live integration tests.

This gate composes the already implemented H3 pieces on one disposable
PostgreSQL 18.4 scratch cluster:

* migration 19's real ``harness_episode_snapshot_cas`` for first write,
  consecutive revisions, conflict zero-write, closed-episode refusal,
  single-winner concurrency and read;
* real Cordis contribution rows planned by ``plan_inverse`` and driven through
  fake event/apply/debt ports for replay, pin blocking and failure debt;
* real Cordis pin rows planned by ``plan_teardown`` and driven through fake
  ports for failed apply -> debt -> blocked readiness;
* real episode state rows evaluated by ``evaluate_readiness`` with fake debt
  and cleanup facts.

The inverse/teardown event and apply writers, debt writer, and event bindings
are deliberately fake: H3-02/H3-03 are pure coordinators and migration 18's
event append writer is not invoked here.  The episode snapshot CAS and every
row used as planning input are real database facts.  No real provider or
network call is made.

Run with:

    uv run --frozen python v29/tests/test_harness_lifecycle.py
"""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
TESTS = Path(__file__).resolve().parent
for _path in (ROOT, TESTS):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import v29.migrations as migrations  # noqa: E402
import cordis_b5_fixture as fx  # noqa: E402
from v29.contracts.envelope import (  # noqa: E402
    canonical_json_bytes,
    parse_canonical_json,
)
from v29.runtime import harness_inverse as hi  # noqa: E402
from v29.runtime import harness_teardown as ht  # noqa: E402

CASES = 0

RESPONSE_KEYS = frozenset({"v", "disposition", "revision", "state_digest", "reason"})
EVENT_DISPOSITIONS = frozenset({"committed", "replay", "conflict", "stale", "refused"})
DEBT_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd"
BINDING_DIGEST = "a" * 64
STATE_DOMAIN = b"v29.harness.state.v1\x00"


def check(value: bool, detail: str) -> None:
    global CASES
    CASES += 1
    if not value:
        raise AssertionError(detail)


def _state_digest(data: bytes) -> str:
    return hashlib.sha256(STATE_DOMAIN + data).hexdigest()


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _raw_bytes(value: Any) -> bytes:
    if isinstance(value, memoryview):
        return value.tobytes()
    if isinstance(value, bytearray):
        return bytes(value)
    if isinstance(value, bytes):
        return value
    raise AssertionError(f"bytea value is not bytes: {type(value)}")


def _cas_request(
    episode_id: str,
    fiber_id: str,
    epoch: int,
    binding: str,
    expected: int,
    state: bytes,
) -> dict[str, Any]:
    return {
        "v": 1,
        "operation": "compare_and_set",
        "episode_id": str(episode_id),
        "fiber_id": str(fiber_id),
        "episode_epoch": int(epoch),
        "snapshot_binding_digest": binding,
        "expected_revision": int(expected),
        "state_bytes": _b64(state),
        "state_digest": _state_digest(state),
    }


def _read_request(episode_id: str) -> dict[str, Any]:
    return {"v": 1, "operation": "read", "episode_id": str(episode_id)}


def _invoke_raw(cursor: Any, request: bytes) -> bytes:
    cursor.execute("SELECT v29_cordis.harness_episode_snapshot_cas(%s::bytea)", (request,))
    return _raw_bytes(cursor.fetchone()[0])


def _parse(raw: Any) -> dict[str, Any]:
    value = _raw_bytes(raw)
    response = parse_canonical_json(value)
    check(
        isinstance(response, dict) and value == canonical_json_bytes(response),
        "CAS response is a canonical JSON object",
    )
    return response


def _cas_call(connection: Any, request_value: dict[str, Any]) -> dict[str, Any]:
    request = canonical_json_bytes(request_value)
    with connection.cursor() as cursor:
        raw = _invoke_raw(cursor, request)
    connection.commit()
    return _parse(raw)


def _expect(
    response: dict[str, Any],
    disposition: str,
    *,
    reason: Any,
    revision: Any,
    state_digest: Any,
) -> None:
    check(
        response.get("disposition") == disposition and response.get("reason") == reason,
        f"expected disposition/reason {disposition}/{reason}: {response}",
    )
    check(
        response.get("revision") == revision and response.get("state_digest") == state_digest,
        f"expected revision/digest {revision}/{state_digest}: {response}",
    )


def _snapshot_row(connection: Any, episode_id: str) -> tuple[Any, ...] | None:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT fiber_id, episode_epoch, snapshot_binding_digest, revision,
                   state_bytes, state_digest, updated_at
            FROM v29_cordis.episode_snapshots WHERE episode_id=%s
            """,
            (str(episode_id),),
        )
        row = cursor.fetchone()
    if row is None:
        return None
    return (
        str(row[0]), int(row[1]), row[2], int(row[3]),
        _raw_bytes(row[4]), row[5], row[6],
    )


def _snapshot_count(connection: Any, episode_id: str) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM v29_cordis.episode_snapshots WHERE episode_id=%s",
            (str(episode_id),),
        )
        return int(cursor.fetchone()[0])


def _concurrent_cas(cluster: Any, request_a: bytes, request_b: bytes) -> tuple[dict[str, Any], dict[str, Any]]:
    conn_a = cluster.connect()
    conn_b = cluster.connect()
    result: dict[str, Any] = {}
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
        check(started.wait(timeout=5), "concurrent CAS worker started")
        time.sleep(0.25)
        conn_a.commit()
        thread.join(timeout=20)
        check(not thread.is_alive(), "concurrent CAS worker finished")
        check(not errors, f"concurrent CAS worker error: {errors}")
        return _parse(raw_a), _parse(result["b_raw"])
    finally:
        conn_a.close()
        conn_b.close()


# ---------------------------------------------------------------------------
# Real Cordis fixture reads and pin fixture SQL
# ---------------------------------------------------------------------------


def _fetch_episode(connection: Any, episode_id: str) -> dict[str, Any]:
    rows = fx._read_dicts(
        connection,
        "SELECT episode_id, fiber_id, epoch, state, closed_at FROM v29_cordis.episodes "
        "WHERE episode_id=%s::uuid",
        (str(episode_id),),
    )
    if len(rows) != 1:
        raise AssertionError(f"expected one episode row for {episode_id}, got {len(rows)}")
    return rows[0]


def _fetch_contributions(connection: Any, fiber_id: str, episode_id: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        connection,
        """
        SELECT c.contribution_id, c.fiber_id, c.episode_id, c.seq, c.kind,
               c.realm, c.key, c.descriptor, c.descriptor_digest, c.inverse,
               c.inverse_digest, c.contract_version, c.contract_digest,
               c.state, c.withdrawn_at, c.released_at, e.epoch
        FROM v29_cordis.contributions c
        JOIN v29_cordis.episodes e
          ON e.episode_id=c.episode_id AND e.fiber_id=c.fiber_id
        WHERE c.fiber_id=%s::uuid AND c.episode_id=%s::uuid
        ORDER BY c.seq DESC, c.contribution_id
        """,
        (str(fiber_id), str(episode_id)),
    )


def _fetch_pins(
    connection: Any,
    fiber_id: str,
    episode_id: str,
    contributions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows = fx._read_dicts(
        connection,
        """
        SELECT pin_id, contribution_id, key, consumer_fiber_id, consumer_episode_id,
               provider_fiber_id, provider_episode_id, provider_epoch,
               contract_digest, frozen_descriptor, released_at
        FROM v29_cordis.pins
        WHERE provider_fiber_id=%s::uuid AND provider_episode_id=%s::uuid
        ORDER BY pin_id
        """,
        (str(fiber_id), str(episode_id)),
    )
    by_id = {row["contribution_id"]: row for row in contributions}
    for row in rows:
        contribution = by_id.get(row["contribution_id"])
        if contribution is None:
            raise AssertionError(f"pin {row['pin_id']} references an unloaded contribution")
        row["fiber_id"] = row["provider_fiber_id"]
        row["episode_id"] = row["provider_episode_id"]
        row["episode_epoch"] = row["provider_epoch"]
        row["descriptor_digest"] = contribution["descriptor_digest"]
    return rows


def _seed_pin(
    connection: Any,
    consumer: fx.OwnerRef,
    contribution: dict[str, Any],
    key: str,
) -> str:
    pin_id = str(uuid.uuid4())
    descriptor = canonical_json_bytes(contribution["descriptor"]).decode("utf-8")
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO v29_cordis.pins(
              pin_id, consumer_fiber_id, consumer_episode_id, key, contribution_id,
              provider_fiber_id, provider_episode_id, provider_epoch,
              contract_digest, frozen_descriptor)
            VALUES (%s::uuid, %s::uuid, %s::uuid, %s, %s::uuid,
                    %s::uuid, %s::uuid, %s, %s, %s::jsonb)
            """,
            (
                pin_id,
                consumer.fiber_id,
                consumer.episode_id,
                key,
                contribution["contribution_id"],
                contribution["fiber_id"],
                contribution["episode_id"],
                int(contribution["epoch"]),
                contribution["contract_digest"],
                descriptor,
            ),
        )
    connection.commit()
    return pin_id


def _release_pins(connection: Any, pin_ids: list[str]) -> None:
    connection.rollback()
    with connection.cursor() as cursor:
        for pin_id in pin_ids:
            cursor.execute(
                "UPDATE v29_cordis.pins SET released_at=now() WHERE pin_id=%s::uuid",
                (pin_id,),
            )
    connection.commit()


# ---------------------------------------------------------------------------
# Fake ports and synthetic bindings
# ---------------------------------------------------------------------------


def _event_response(disposition: str) -> dict[str, Any]:
    success = disposition in ("committed", "replay")
    return {
        "v": 1,
        "disposition": disposition,
        "entity_seq": 2 if success else None,
        "global_seq": 9 if success else None,
        "event_id": str(uuid.uuid4()) if success else None,
        "reason": None if success else "event_conflict",
    }


class EventLog:
    def __init__(self, script: Any = None, default: Any = "committed") -> None:
        self.requests: list[bytes] = []
        self.script = list(script or [])
        self.default = default

    def __call__(self, request: bytes) -> Any:
        self.requests.append(request)
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        if isinstance(entry, str) and entry in EVENT_DISPOSITIONS:
            return _event_response(entry)
        return entry

    def decoded(self, index: int) -> dict[str, Any]:
        return json.loads(self.requests[index].decode("utf-8"))

    def kinds(self) -> list[str]:
        return [self.decoded(index)["event_kind"] for index in range(len(self.requests))]


class ApplyLog:
    def __init__(self, script: Any = None, default: Any = True) -> None:
        self.calls: list[Any] = []
        self.script = list(script or [])
        self.default = default

    def __call__(self, item: Any) -> Any:
        self.calls.append(item)
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        return entry


class DebtLog:
    def __init__(self, script: Any = None, default: Any = DEBT_ID) -> None:
        self.calls: list[tuple[Any, str]] = []
        self.script = list(script or [])
        self.default = default

    def __call__(self, item: Any, reason: str) -> Any:
        self.calls.append((item, reason))
        entry = self.script.pop(0) if self.script else self.default
        if isinstance(entry, Exception):
            raise entry
        return entry


def _inverse_binding() -> dict[str, Any]:
    return {
        "harness_attempt_id": str(uuid.uuid4()),
        "effect_id": str(uuid.uuid4()),
        "attempt": 1,
        "fence": 0,
        "binding_digest": BINDING_DIGEST,
        "request_digest": "b" * 64,
        "input_digest": "c" * 64,
        "origin_effect_id": str(uuid.uuid4()),
        "build_id": str(uuid.uuid4()),
    }


def _with_inverse_binding(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bound: list[dict[str, Any]] = []
    for row in rows:
        copy = dict(row)
        copy["event_binding"] = _inverse_binding()
        bound.append(copy)
    return bound


def _teardown_binding(pin: dict[str, Any]) -> dict[str, Any]:
    return {
        "harness_attempt_id": str(uuid.uuid4()),
        "effect_id": str(uuid.uuid4()),
        "attempt": 1,
        "fence": 0,
        "binding_digest": "d" * 64,
        "request_digest": "e" * 64,
        "input_digest": "f" * 64,
        "origin_effect_id": str(uuid.uuid4()),
        "profile": ht.PROFILE_S1_WASM,
        "logical_artifact_id": str(uuid.uuid4()),
        "abi_version": ht.S1_ABI_VERSION,
        "budget_digest": "1" * 64,
        "state_revision": 0,
        "build_id": str(uuid.uuid4()),
        "execution_lane": "g5",
        "pin_id": pin["pin_id"],
        "contract_digest": pin["contract_digest"],
        "descriptor_digest": pin["descriptor_digest"],
    }


def _with_teardown_binding(pins: list[dict[str, Any]]) -> list[dict[str, Any]]:
    bound: list[dict[str, Any]] = []
    for pin in pins:
        copy = dict(pin)
        copy["event_binding"] = _teardown_binding(pin)
        bound.append(copy)
    return bound


# ---------------------------------------------------------------------------
# Snapshot CAS live coverage
# ---------------------------------------------------------------------------


def _check_snapshot_cas(
    cluster: Any,
    connection: Any,
    root_episode: dict[str, Any],
    closed_episode: dict[str, Any],
    consumer_episode: dict[str, Any],
) -> None:
    root_id = root_episode["episode_id"]
    root_fiber = root_episode["fiber_id"]
    root_epoch = int(root_episode["epoch"])

    response = _cas_call(connection, _read_request(root_id))
    check(set(response) == RESPONSE_KEYS, "CAS response keys are closed")
    _expect(
        response, "not_found", reason="snapshot_not_found", revision=None, state_digest=None,
    )
    check(_snapshot_count(connection, root_id) == 0, "read before first CAS creates no row")

    response = _cas_call(
        connection,
        _cas_request(root_id, root_fiber, root_epoch, BINDING_DIGEST, 0, b""),
    )
    _expect(
        response, "ok", reason=None, revision=1, state_digest=_state_digest(b""),
    )
    row = _snapshot_row(connection, root_id)
    if row is None:
        raise AssertionError("first CAS did not insert a snapshot row")
    check(row[0] == root_fiber and row[1] == root_epoch, "snapshot row carries real episode identity")
    check(
        row[2] == BINDING_DIGEST and row[3] == 1
        and row[4] == b"" and row[5] == _state_digest(b""),
        "snapshot row carries binding, revision 1 and empty bytes",
    )

    response = _cas_call(
        connection,
        _cas_request(root_id, root_fiber, root_epoch, BINDING_DIGEST, 1, b"abc"),
    )
    _expect(response, "ok", reason=None, revision=2, state_digest=_state_digest(b"abc"))
    response = _cas_call(
        connection,
        _cas_request(root_id, root_fiber, root_epoch, BINDING_DIGEST, 2, b"hello"),
    )
    _expect(response, "ok", reason=None, revision=3, state_digest=_state_digest(b"hello"))
    row = _snapshot_row(connection, root_id)
    check(row is not None and row[4] == b"hello", "consecutive CAS persisted the latest bytes")

    before = _snapshot_row(connection, root_id)
    response = _cas_call(
        connection,
        _cas_request(root_id, root_fiber, root_epoch, BINDING_DIGEST, 1, b"stale"),
    )
    _expect(
        response, "conflict", reason="revision_conflict",
        revision=3, state_digest=_state_digest(b"hello"),
    )
    check(_snapshot_row(connection, root_id) == before, "conflicting CAS writes nothing")

    response = _cas_call(connection, _read_request(root_id))
    _expect(response, "ok", reason=None, revision=3, state_digest=_state_digest(b"hello"))
    check("state_bytes" not in response, "read response does not expose state bytes")
    check(_snapshot_row(connection, root_id) == before, "read does not modify the snapshot")

    closed_id = closed_episode["episode_id"]
    response = _cas_call(
        connection,
        _cas_request(
            closed_id,
            closed_episode["fiber_id"],
            int(closed_episode["epoch"]),
            BINDING_DIGEST,
            0,
            b"closed",
        ),
    )
    _expect(response, "refused", reason="episode_closed", revision=None, state_digest=None)
    check(_snapshot_count(connection, closed_id) == 0, "closed episode CAS writes nothing")

    consumer_id = consumer_episode["episode_id"]
    consumer_fiber = consumer_episode["fiber_id"]
    consumer_epoch = int(consumer_episode["epoch"])
    seed = _cas_call(
        connection,
        _cas_request(consumer_id, consumer_fiber, consumer_epoch, BINDING_DIGEST, 0, b"seed"),
    )
    _expect(seed, "ok", reason=None, revision=1, state_digest=_state_digest(b"seed"))
    request_a = canonical_json_bytes(
        _cas_request(consumer_id, consumer_fiber, consumer_epoch, BINDING_DIGEST, 1, b"winner-a"),
    )
    request_b = canonical_json_bytes(
        _cas_request(consumer_id, consumer_fiber, consumer_epoch, BINDING_DIGEST, 1, b"winner-b"),
    )
    response_a, response_b = _concurrent_cas(cluster, request_a, request_b)
    dispositions = sorted([response_a["disposition"], response_b["disposition"]])
    check(dispositions == ["conflict", "ok"], f"exactly one concurrent CAS wins: {dispositions}")
    winner = response_a if response_a["disposition"] == "ok" else response_b
    loser = response_b if winner is response_a else response_a
    check(winner["revision"] == 2, "concurrent winner revision is 2")
    check(loser["reason"] == "revision_conflict", "concurrent loser is a revision conflict")
    check(loser["revision"] == 2, "concurrent loser observes revision 2")
    final = _snapshot_row(connection, consumer_id)
    if final is None:
        raise AssertionError("concurrent CAS did not leave a snapshot row")
    check(final[3] == 2, "concurrent final revision is 2")
    winner_bytes = b"winner-a" if winner is response_a else b"winner-b"
    check(
        final[4] == winner_bytes and final[5] == _state_digest(winner_bytes),
        "concurrent final bytes and digest are the winner's",
    )


# ---------------------------------------------------------------------------
# Inverse + teardown live coverage
# ---------------------------------------------------------------------------


def _check_inverse_and_teardown(
    chain: fx.ScratchChain,
    episode: dict[str, Any],
    contributions: list[dict[str, Any]],
    pins: list[dict[str, Any]],
    pin_child_id: str,
    pin_service_id: str,
) -> None:
    blocked_plan = hi.plan_inverse(episode, contributions, pins)
    check(
        blocked_plan.status == hi.STATUS_BLOCKED
        and blocked_plan.reason == hi.REASON_BLOCKED_BY_PIN,
        "live pin blocks the inverse plan with blocked_by_pin",
    )
    check([item.seq for item in blocked_plan.items] == [2, 1, 0], "inverse plan is strict seq DESC")
    check(
        blocked_plan.blocked_item is not None
        and blocked_plan.blocked_item.seq == 2
        and blocked_plan.blocked_item.contribution_id == contributions[0]["contribution_id"],
        "highest-seq real contribution is the blocked position",
    )
    check(pin_child_id in blocked_plan.blocked_by_pin, "blocked plan carries the real pin id")
    check(blocked_plan.items[0].status == hi.STATUS_BLOCKED, "blocked item status is blocked")
    check(blocked_plan.items[1].executable, "unpinned middle item remains executable")
    check(
        blocked_plan.items[2].status == hi.STATUS_BLOCKED
        and pin_service_id in blocked_plan.items[2].blocked_by_pin,
        "the second real pin blocks the low-seq contribution",
    )
    check(
        [item.op for item in blocked_plan.items]
        == [hi.OP_DISPOSE_CHILD, hi.OP_DELETE_ROW, hi.OP_DELETE_ROW],
        "real contribution kinds map to the closed inverse ops",
    )

    events = EventLog()
    apply = ApplyLog()
    debt = DebtLog()
    blocked_run = hi.run_inverse(
        blocked_plan,
        {"event_append": events, "apply_inverse": apply, "record_debt": debt},
    )
    check(
        blocked_run.status == hi.RUN_STATUS_BLOCKED
        and blocked_run.reason == hi.REASON_BLOCKED_BY_PIN,
        "pin-blocked inverse run stops",
    )
    check(blocked_run.pending == blocked_plan.items, "pin-blocked run leaves all items pending")
    check(events.requests == [], "pin-blocked inverse appends no event")
    check(apply.calls == [], "pin-blocked inverse applies nothing")
    check(debt.calls == [], "pin-blocked inverse records no debt")

    teardown_plan = ht.plan_teardown(episode, pins, contributions)
    check(
        teardown_plan.status == ht.STATUS_READY and len(teardown_plan.items) == 2,
        "real pins produce a ready teardown plan with one item per pin",
    )
    check(
        {item.pin_id for item in teardown_plan.items} == {pin_child_id, pin_service_id},
        "teardown items carry the real pin ids",
    )
    check(all(item.seq is None for item in teardown_plan.items), "real pins carry no seq")
    check(
        teardown_plan.items[0].episode_id == episode["episode_id"]
        and teardown_plan.items[0].fiber_id == episode["fiber_id"]
        and teardown_plan.items[0].episode_epoch == int(episode["epoch"]),
        "teardown item carries the real provider identity",
    )

    bound_teardown_plan = ht.plan_teardown(episode, _with_teardown_binding(pins), contributions)
    check(bound_teardown_plan.status == ht.STATUS_READY, "bound teardown plan is ready")
    events = EventLog()
    apply = ApplyLog(default=False)
    debt = DebtLog(default=DEBT_ID)
    failed = ht.run_teardown(
        bound_teardown_plan,
        {"event_append": events, "apply_teardown": apply, "record_debt": debt},
    )
    check(
        failed.status == ht.RUN_STATUS_FAILED
        and failed.failed == (bound_teardown_plan.items[0],),
        "failed teardown run reports its failed item",
    )
    check(failed.pending == bound_teardown_plan.items, "failed teardown leaves the plan pending")
    check(failed.debt_ids == (DEBT_ID,), "failed teardown records the authoritative debt id")
    check(apply.calls == [bound_teardown_plan.items[0]], "teardown apply was called once")
    check(
        len(debt.calls) == 1 and debt.calls[0][1] == ht.REASON_POSTCONDITION_FAILED,
        "teardown failure records postcondition_failed",
    )
    check(
        events.kinds() == [ht.EVENT_PREPARED, ht.EVENT_DISPATCHED, ht.EVENT_TORN_DOWN],
        "failed teardown appends prepared/dispatched/torn_down",
    )
    failed_payload = events.decoded(2)["payload"]
    check(failed_payload["result"] == "failed", "failed teardown event result")
    check(failed_payload["reason_code"] == ht.EVENT_FAILED_REASON_CODE, "failed teardown event reason")
    check(failed_payload["debt_id"] == DEBT_ID, "failed teardown event carries debt id")
    check(
        failed_payload["pin_id"] == bound_teardown_plan.items[0].pin_id,
        "failed teardown event carries the real pin id",
    )

    blocked_readiness = ht.evaluate_readiness(
        episode, [{"debt_id": DEBT_ID, "state": "open"}], "clean",
    )
    check(
        blocked_readiness.status == ht.STATUS_BLOCKED
        and blocked_readiness.reason == ht.REASON_DEBT_OPEN,
        "failure debt blocks readiness",
    )
    check(blocked_readiness.dispose_ready is False, "failure debt blocks dispose")
    check(blocked_readiness.successor_ready is False, "failure debt blocks successor")
    check(blocked_readiness.blocking_debt_ids == (DEBT_ID,), "readiness carries the blocking debt id")
    check(blocked_readiness.episode_closed is False, "closing episode is not closed")

    _release_pins(chain.bootstrap, [pin_child_id, pin_service_id])
    pins_after = _fetch_pins(
        chain.bootstrap, episode["fiber_id"], episode["episode_id"], contributions,
    )
    check(
        len(pins_after) == 2 and all(pin["released_at"] is not None for pin in pins_after),
        "released pins are no longer live",
    )

    raw_ready = hi.plan_inverse(episode, contributions, pins_after)
    check(
        raw_ready.status == hi.STATUS_READY and raw_ready.reason is None,
        "released pins unblock the real-row inverse plan",
    )
    check([item.seq for item in raw_ready.items] == [2, 1, 0], "ready inverse plan keeps seq DESC")
    check(all(item.executable for item in raw_ready.items), "ready inverse plan items are executable")

    bound_plan = hi.plan_inverse(episode, _with_inverse_binding(contributions), pins_after)
    check(
        bound_plan.status == hi.STATUS_READY
        and [item.event_binding is not None for item in bound_plan.items] == [True, True, True],
        "bound inverse plan is ready with synthetic event bindings",
    )

    replay_events = EventLog(default="replay")
    replay_apply = ApplyLog()
    replay_debt = DebtLog()
    replay = hi.run_inverse(
        bound_plan,
        {
            "event_append": replay_events,
            "apply_inverse": replay_apply,
            "record_debt": replay_debt,
        },
    )
    check(
        replay.status == hi.RUN_STATUS_COMPLETE
        and replay.replayed == bound_plan.items
        and replay.applied == ()
        and replay.completed == bound_plan.items,
        "replayed inverse run completes every item as replayed",
    )
    check(replay_apply.calls == [], "replayed inverse skips apply_inverse")
    check(
        replay_events.kinds() == [hi.EVENT_INVERSE_STARTED] * len(bound_plan.items),
        "replayed inverse appends only started events",
    )
    check(replay_debt.calls == [], "replayed inverse records no debt")

    fail_events = EventLog(default="committed")
    fail_apply = ApplyLog(default=False)
    fail_debt = DebtLog(default=DEBT_ID)
    failure = hi.run_inverse(
        bound_plan,
        {
            "event_append": fail_events,
            "apply_inverse": fail_apply,
            "record_debt": fail_debt,
        },
    )
    check(
        failure.status == hi.RUN_STATUS_FAILED
        and failure.failed == (bound_plan.items[0],),
        "failed inverse run reports its failed item",
    )
    check(failure.pending == bound_plan.items, "failed inverse leaves the plan pending")
    check(failure.debt_ids == (DEBT_ID,), "failed inverse records the debt id")
    check(fail_apply.calls == [bound_plan.items[0]], "failed inverse applied once")
    check(
        len(fail_debt.calls) == 1 and fail_debt.calls[0][1] == hi.REASON_POSTCONDITION_FAILED,
        "inverse failure records postcondition_failed",
    )
    check(
        fail_events.kinds() == [hi.EVENT_INVERSE_STARTED, hi.EVENT_INVERSE_DONE],
        "failed inverse appends started then failed done",
    )
    failed_inverse_payload = fail_events.decoded(1)["payload"]
    check(failed_inverse_payload["result"] == "failed", "failed inverse event result")
    check(
        failed_inverse_payload["reason_code"] == hi.EVENT_FAILED_REASON_CODE,
        "failed inverse event reason",
    )
    check(failed_inverse_payload["debt_id"] == DEBT_ID, "failed inverse event carries debt id")
    check(
        failed_inverse_payload["contribution_id"] == bound_plan.items[0].contribution_id,
        "failed inverse event carries the real contribution id",
    )

    success_events = EventLog(default="committed")
    success_apply = ApplyLog(default=True)
    success_debt = DebtLog()
    success = hi.run_inverse(
        bound_plan,
        {
            "event_append": success_events,
            "apply_inverse": success_apply,
            "record_debt": success_debt,
        },
    )
    check(
        success.status == hi.RUN_STATUS_COMPLETE
        and success.applied == bound_plan.items
        and success.completed == bound_plan.items,
        "successful inverse run completes and applies every item",
    )
    check(success_apply.calls == list(bound_plan.items), "successful inverse applies in seq DESC")
    check(
        success_events.kinds() == [hi.EVENT_INVERSE_STARTED, hi.EVENT_INVERSE_DONE] * len(bound_plan.items),
        "successful inverse appends started/done pairs",
    )
    check(success_debt.calls == [], "successful inverse records no debt")


# ---------------------------------------------------------------------------
# Readiness live coverage
# ---------------------------------------------------------------------------


def _check_readiness(closed_episode: dict[str, Any], provider_episode: dict[str, Any]) -> None:
    ready = ht.evaluate_readiness(closed_episode, [], "clean")
    check(
        ready.status == ht.STATUS_READY and ready.reason is None,
        "real closed episode with no debt and clean cleanup is ready",
    )
    check(ready.episode_closed is True, "ready result sees the real closed state")
    check(ready.dispose_ready is True, "ready result allows dispose")
    check(ready.successor_ready is True, "ready result allows successor")
    check(ready.blocking_debt_ids == (), "ready result has no blocking debt")
    check(ready.cleanup_state == "clean", "ready result records clean cleanup")

    blocked = ht.evaluate_readiness(
        closed_episode, [{"debt_id": DEBT_ID, "state": "open"}], "clean",
    )
    check(
        blocked.status == ht.STATUS_BLOCKED and blocked.reason == ht.REASON_DEBT_OPEN,
        "open debt blocks a real closed episode",
    )
    check(blocked.dispose_ready is False, "open debt blocks dispose")
    check(blocked.blocking_debt_ids == (DEBT_ID,), "open debt is reported")
    check(blocked.cleanup_state == "clean", "clean cleanup is still reported")

    accepted = ht.evaluate_readiness(
        closed_episode, [{"debt_id": DEBT_ID, "state": "accepted_unknown"}], "clean",
    )
    check(
        accepted.status == ht.STATUS_BLOCKED and accepted.reason == ht.REASON_DEBT_OPEN,
        "accepted_unknown debt still blocks",
    )
    check(accepted.accepted_unknown_debt_ids == (DEBT_ID,), "accepted_unknown debt is reported")
    check(accepted.dispose_ready is False, "accepted_unknown debt blocks dispose")

    cleanup = ht.evaluate_readiness(closed_episode, [], "pending")
    check(
        cleanup.status == ht.STATUS_BLOCKED and cleanup.reason == ht.REASON_CLEANUP_PENDING,
        "pending cleanup blocks a real closed episode",
    )
    check(cleanup.cleanup_state == "pending", "pending cleanup state is reported")

    closing = ht.evaluate_readiness(provider_episode, [], "clean")
    check(
        closing.status == ht.STATUS_BLOCKED
        and closing.reason == ht.REASON_EPISODE_NOT_CLOSED,
        "real closing episode is not ready",
    )
    check(closing.episode_closed is False, "closing episode is reported not closed")

    missing = ht.evaluate_readiness(closed_episode, None, "clean")
    check(
        missing.status == ht.STATUS_REFUSED and missing.reason == ht.REASON_DEBTS_REQUIRED,
        "missing debt list is refused",
    )


# ---------------------------------------------------------------------------
# Live setup
# ---------------------------------------------------------------------------


def _check_world(cluster: Any, chain: fx.ScratchChain) -> None:
    root = fx.install_root(chain.login_connection, label="lifecycle root")
    root_activation = fx.activate(
        chain.login_connection, chain.bootstrap, root.payload["fiber_id"],
        max_steps=128, label="lifecycle root activation",
    )
    owner = root_activation.owner
    check(root.response.get("disposition") == "committed", "root install is committed")
    check(owner.fiber_id == root.payload["fiber_id"], "root activation owns the root fiber")

    closed_install = fx.install_owned(
        chain.login_connection, chain.bootstrap, owner, label="lifecycle closed",
    )
    closed_fiber = closed_install.payload["fiber_id"]
    closed_activation = fx.activate(
        chain.login_connection, chain.bootstrap, closed_fiber,
        max_steps=128, label="lifecycle closed activation",
    )
    closed_control = fx.enter_closing(
        chain.login_connection, chain.bootstrap, closed_fiber,
        label="lifecycle closed closing",
    )
    fx.drain(
        chain.login_connection, chain.bootstrap, closed_fiber, closed_control,
        label="lifecycle closed drain",
    )
    closed_episode = _fetch_episode(chain.bootstrap, closed_activation.owner.episode_id)
    check(closed_episode["state"] == "closed", "closed fixture episode is really closed")

    provider_install = fx.install_owned(
        chain.login_connection, chain.bootstrap, owner,
        provides=["lifecycle-a", "lifecycle-b"], label="lifecycle provider",
    )
    provider_fiber = provider_install.payload["fiber_id"]
    provider_activation = fx.activate(
        chain.login_connection, chain.bootstrap, provider_fiber,
        max_steps=128, label="lifecycle provider activation",
    )
    provider_owner = provider_activation.owner

    child_install = fx.install_owned(
        chain.login_connection, chain.bootstrap, provider_owner, label="lifecycle child",
    )
    child_fiber = child_install.payload["fiber_id"]
    fx.activate(
        chain.login_connection, chain.bootstrap, child_fiber,
        max_steps=128, label="lifecycle child activation",
    )

    consumer_install = fx.install_owned(
        chain.login_connection, chain.bootstrap, owner, label="lifecycle consumer",
    )
    consumer_fiber = consumer_install.payload["fiber_id"]
    consumer_activation = fx.activate(
        chain.login_connection, chain.bootstrap, consumer_fiber,
        max_steps=128, label="lifecycle consumer activation",
    )
    consumer_owner = consumer_activation.owner

    contributions_before = _fetch_contributions(
        chain.bootstrap, provider_fiber, provider_owner.episode_id,
    )
    check(
        [contribution["seq"] for contribution in contributions_before] == [2, 1, 0],
        "real contributions are strict seq DESC",
    )
    check(
        [contribution["kind"] for contribution in contributions_before]
        == ["child", "service", "service"],
        "real contributions cover child and service kinds",
    )
    pin_child_id = _seed_pin(
        chain.bootstrap, consumer_owner, contributions_before[0], "lifecycle-child-pin",
    )
    pin_service_id = _seed_pin(
        chain.bootstrap, consumer_owner, contributions_before[2], "lifecycle-service-pin",
    )

    fx.enter_closing(
        chain.login_connection, chain.bootstrap, provider_fiber,
        label="lifecycle provider closing",
    )
    provider_episode = _fetch_episode(chain.bootstrap, provider_owner.episode_id)
    check(provider_episode["state"] == "closing", "provider episode is really closing")
    contributions = _fetch_contributions(
        chain.bootstrap, provider_fiber, provider_owner.episode_id,
    )
    pins = _fetch_pins(
        chain.bootstrap, provider_fiber, provider_owner.episode_id, contributions,
    )
    check(len(pins) == 2, "two real pin rows were loaded")
    check(
        {pin["pin_id"] for pin in pins} == {pin_child_id, pin_service_id},
        "real pin rows match the seeded pins",
    )
    check(
        all(pin["released_at"] is None for pin in pins),
        "both real pins are live before release",
    )

    root_episode = _fetch_episode(chain.bootstrap, owner.episode_id)
    consumer_episode = _fetch_episode(chain.bootstrap, consumer_owner.episode_id)
    check(root_episode["state"] == "active", "root episode is active")
    check(consumer_episode["state"] == "active", "consumer episode is active")

    cas_connection = cluster.connect()
    try:
        _check_snapshot_cas(
            cluster, cas_connection, root_episode, closed_episode, consumer_episode,
        )
        _check_inverse_and_teardown(
            chain, provider_episode, contributions, pins,
            pin_child_id, pin_service_id,
        )
        _check_readiness(closed_episode, provider_episode)
    finally:
        cas_connection.close()


def check_live() -> None:
    from test_g5_executor_registry import ensure_g5_executor_package  # noqa: E402

    ensure_g5_executor_package()
    registry = migrations._load_step_registry(profile="g5h")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g5h-lifecycle") as cluster:
        migrations._stage_g5_executor_extension(cluster.install_dir)
        bootstrap = cluster.connect()
        login_connection = None
        try:
            _version, version_num = migrations._check_server_version(bootstrap)
            check(version_num == 180004, f"server version is 18.4: {version_num}")
            applied = migrations._apply_registered_steps(bootstrap, registry)
            check(
                applied == list(migrations.G5H_REQUIRED_VERSIONS),
                f"fresh g5h apply reached 25: {applied}",
            )
            check(applied[-1] == 25, "fresh apply's last step is 25")
            check(
                registry.steps[19].name == "0019_cordis_episode_snapshots",
                "registry step 19 is the episode snapshot step",
            )
            check(
                registry.steps[20].name == "0020_cordis_cleanup_debt",
                "registry step 20 is the cleanup debt step",
            )
            check(
                registry.steps[21].name == "0021_cordis_harness_event_bindings",
                "registry step 21 is the harness event binding step",
            )
            check(max(migrations.MIGRATION_CATALOG) + 1 not in migrations.MIGRATION_CATALOG, "unknown probe 29 is not registered")
            check(
                migrations._apply_registered_steps(bootstrap, registry) == [],
                "g5h replay applies nothing",
            )
            handle = fx.open_login(cluster, "v29_loader_admin")
            login_connection = handle.connection
            chain = fx.ScratchChain(
                cluster=cluster,
                bootstrap=bootstrap,
                login_connection=login_connection,
                login=handle.login,
                group=handle.group,
                principal=handle.principal,
                registry=registry,
                applied=tuple(applied),
                postgresql_version=_version,
                postgresql_version_num=version_num,
            )
            _check_world(cluster, chain)
        finally:
            if login_connection is not None:
                login_connection.close()
            bootstrap.close()
    check(migrations._cleanup_proof_ok(cluster.cleanup_proof), "scratch cleanup proof is complete")


def main() -> int:
    check_live()
    print(f"[passed] v29 g5h lifecycle live; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"[failed] v29 g5h lifecycle live; cases={CASES}; error={exc}", file=sys.stderr)
        raise
