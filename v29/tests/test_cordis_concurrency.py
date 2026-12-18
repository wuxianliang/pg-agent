"""V29 G2 B5.4-C concurrency gate.

This gate exercises the ported kernel through the single authoritative
``v29_cordis.advance`` writer with independent connections.  It proves the
concurrent duplicate/conflict/generation losers, allocator row locking,
commit-order visibility, rollback reuse, per-entity ordering, and zero-write
replay/conflict/deferred behavior.  Business requests use the real loader
login created by the frozen B5 fixture; bootstrap connections are used only
for observation, lock probes, and synchronization.
"""

from __future__ import annotations

import copy
import hashlib
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cordis_b5_fixture as fx  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _rows(connection: Any, query: str, params: tuple[Any, ...] | list[Any] = ()) -> list[dict[str, Any]]:
    return fx._read_dicts(connection, query, params)


def _one(connection: Any, query: str, params: tuple[Any, ...] | list[Any] = ()) -> dict[str, Any] | None:
    rows = _rows(connection, query, params)
    return rows[0] if rows else None


def _spawn(label: str, target: Callable[[], Any]) -> dict[str, Any]:
    box: dict[str, Any] = {"label": label, "value": None, "error": None, "done": threading.Event()}

    def run() -> None:
        try:
            box["value"] = target()
        except BaseException as exc:  # retained for the joining thread to report
            box["error"] = exc
        finally:
            box["done"].set()

    thread = threading.Thread(target=run, name=f"b5c-{label}", daemon=True)
    box["thread"] = thread
    thread.start()
    return box


def _finish(box: dict[str, Any], label: str, timeout: float = 15.0) -> Any:
    box["thread"].join(timeout)
    check(not box["thread"].is_alive(), f"{label}: thread did not finish within {timeout} seconds")
    if box["error"] is not None:
        raise AssertionError(f"{label}: writer thread failed: {box['error']!r}")
    return box["value"]


def configure_connection(connection: Any, label: str) -> None:
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL READ COMMITTED")
        cursor.execute("SET statement_timeout = '8s'")
        cursor.execute("SET lock_timeout = '8s'")
    connection.commit()
    with connection.cursor() as cursor:
        cursor.execute("SHOW transaction_isolation")
        isolation = str(cursor.fetchone()[0])
        cursor.execute("SHOW statement_timeout")
        statement_timeout = str(cursor.fetchone()[0])
        cursor.execute("SHOW lock_timeout")
        lock_timeout = str(cursor.fetchone()[0])
    connection.rollback()
    check(isolation.lower() == "read committed", f"{label}: connection is not READ COMMITTED")
    check(statement_timeout not in {"0", "0ms", "0s"}, f"{label}: statement timeout is not finite")
    check(lock_timeout not in {"0", "0ms", "0s"}, f"{label}: lock timeout is not finite")


def _backend_pid(connection: Any) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        value = int(cursor.fetchone()[0])
    connection.commit()
    return value


def _session_lock(connection: Any) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_lock(24,1)")
    connection.commit()


def _session_unlock(connection: Any, label: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_unlock(24,1)")
        released = bool(cursor.fetchone()[0])
    connection.commit()
    check(released, f"{label}: session advisory lock was not held")


def _wait_for_blocker(observer: Any, blocked_pid: int, blocker_pid: int, label: str, timeout: float = 5.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
    matching: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        rows = _rows(
            observer,
            """
            SELECT pg_blocking_pids(%s) AS blockers, wait_event_type, wait_event, state
            FROM pg_stat_activity WHERE pid=%s
            """,
            (blocked_pid, blocked_pid),
        )
        if rows:
            last = rows[0]
            if (
                blocker_pid in last["blockers"]
                and last["wait_event_type"] == "Lock"
                and last["wait_event"] == "advisory"
            ):
                matching = last
                break
        time.sleep(0.02)
    check(
        matching is not None,
        f"{label}: pid {blocked_pid} was not observed in an advisory lock wait behind {blocker_pid}; last={last!r}",
    )
    return matching


def _assert_advisory_state(observer: Any, holder_pid: int, waiter_pids: list[int], label: str) -> None:
    pids = [holder_pid, *waiter_pids]
    rows = _rows(
        observer,
        """
        SELECT pid, granted, locktype, classid, objid
        FROM pg_locks
        WHERE locktype='advisory' AND classid=24 AND objid=1 AND pid = ANY(%s::int[])
        ORDER BY pid, granted
        """,
        (pids,),
    )
    check(
        any(row["pid"] == holder_pid and row["granted"] is True for row in rows),
        f"{label}: holder pid {holder_pid} does not hold advisory lock (24,1): {rows!r}",
    )
    for waiter in waiter_pids:
        check(
            any(row["pid"] == waiter and row["granted"] is False for row in rows),
            f"{label}: waiter pid {waiter} has no pending advisory lock row: {rows!r}",
        )


@dataclass(frozen=True)
class RaceResult:
    first_result: Any
    competitor_result: Any
    before_competitor: dict[str, Any]
    after_competitor: dict[str, Any]
    first_pid: int
    competitor_pid: int


def race_pair(
    chain: Any,
    first_writer: Callable[[Any], Any],
    competitor_writer: Callable[[Any], Any],
    *,
    label: str,
    first_action: str = "commit",
    while_first_open: Callable[[Any], None] | None = None,
) -> RaceResult:
    """Serialize two writers through the writer advisory lock with a sentinel.

    The initial head connection lets the first writer and sentinel queue in a
    known order.  Once the first writer owns the transaction-scoped advisory
    lock and has returned from ``advance`` with its transaction still open,
    the competitor is started.  Both writer transactions and the sentinel's
    session lock are released only inside their owning threads.  The sentinel,
    already queued before the competitor, preserves a deterministic
    post-commit/pre-competitor observer window.
    """
    if first_action not in {"commit", "rollback"}:
        raise ValueError("first_action must be commit or rollback")

    observer = chain.bootstrap
    head = chain.cluster.connect()
    sentinel = chain.cluster.connect()
    first_connection = chain.cluster.connect(login=chain.login)
    competitor_connection = chain.cluster.connect(login=chain.login)
    first_box: dict[str, Any] | None = None
    sentinel_box: dict[str, Any] | None = None
    competitor_box: dict[str, Any] | None = None
    abort = threading.Event()
    first_release = threading.Event()
    sentinel_release = threading.Event()
    try:
        configure_connection(head, f"{label} head")
        configure_connection(sentinel, f"{label} sentinel")
        configure_connection(first_connection, f"{label} first")
        configure_connection(competitor_connection, f"{label} competitor")
        head_pid = _backend_pid(head)
        sentinel_pid = _backend_pid(sentinel)
        first_pid = _backend_pid(first_connection)
        competitor_pid = _backend_pid(competitor_connection)

        first_ready = threading.Event()
        sentinel_acquired = threading.Event()
        first_output: dict[str, Any] = {}

        def run_first() -> Any:
            try:
                result = first_writer(first_connection)
                first_output["result"] = result
                first_ready.set()
            except BaseException:
                first_ready.set()
                raise
            deadline = time.monotonic() + 15.0
            while not first_release.wait(0.05):
                if abort.is_set():
                    first_connection.rollback()
                    raise RuntimeError(f"{label}: race aborted while the first transaction was open")
                if time.monotonic() >= deadline:
                    first_connection.rollback()
                    raise TimeoutError(f"{label}: first writer release event was not set")
            if abort.is_set():
                first_connection.rollback()
                raise RuntimeError(f"{label}: race aborted at first transaction completion")
            if first_action == "commit":
                first_connection.commit()
            else:
                first_connection.rollback()
            return result

        def run_sentinel() -> None:
            _session_lock(sentinel)
            sentinel_acquired.set()
            deadline = time.monotonic() + 15.0
            while not sentinel_release.wait(0.05):
                if time.monotonic() >= deadline:
                    _session_unlock(sentinel, f"{label}: sentinel timeout release")
                    raise TimeoutError(f"{label}: sentinel release event was not set")
            _session_unlock(sentinel, f"{label}: sentinel release")

        _session_lock(head)
        first_box = _spawn(f"{label}-first", run_first)
        _wait_for_blocker(observer, first_pid, head_pid, f"{label}: first writer queued behind head")
        sentinel_box = _spawn(f"{label}-sentinel", run_sentinel)
        _wait_for_blocker(observer, sentinel_pid, head_pid, f"{label}: sentinel queued behind head")

        _session_unlock(head, f"{label}: head release")
        ready_observed = first_ready.wait(15.0)
        check(ready_observed, f"{label}: first writer did not return from advance")
        if first_box["error"] is not None:
            raise AssertionError(f"{label}: first writer failed before transaction completion: {first_box['error']!r}")
        if "result" not in first_output:
            raise AssertionError(f"{label}: first writer returned no result before transaction completion")
        first_result = first_output["result"]
        _wait_for_blocker(observer, sentinel_pid, first_pid, f"{label}: sentinel blocked by first writer")

        competitor_box = _spawn(f"{label}-competitor", lambda: competitor_writer(competitor_connection))
        _wait_for_blocker(observer, competitor_pid, first_pid, f"{label}: competitor blocked by first writer")
        _assert_advisory_state(
            observer,
            first_pid,
            [sentinel_pid, competitor_pid],
            f"{label}: first writer advisory lock order",
        )

        if while_first_open is not None:
            while_first_open(first_result)

        first_release.set()
        completed_first = _finish(first_box, f"{label}: first writer transaction")
        check(completed_first == first_result, f"{label}: first writer result changed across transaction completion")

        acquired_observed = sentinel_acquired.wait(15.0)
        check(acquired_observed, f"{label}: sentinel did not acquire the advisory lock")
        if sentinel_box["error"] is not None:
            raise AssertionError(f"{label}: sentinel failed: {sentinel_box['error']!r}")
        check(
            not competitor_box["done"].is_set(),
            f"{label}: competitor entered before the sentinel preserved the observation window",
        )
        _wait_for_blocker(observer, competitor_pid, sentinel_pid, f"{label}: competitor blocked by sentinel")
        _assert_advisory_state(
            observer,
            sentinel_pid,
            [competitor_pid],
            f"{label}: sentinel advisory lock order",
        )
        before_competitor = fx.snapshot(observer)

        sentinel_release.set()
        _finish(sentinel_box, f"{label}: sentinel release")
        competitor_result = _finish(competitor_box, f"{label}: competitor")
        after_competitor = fx.snapshot(observer)
        return RaceResult(
            first_result=completed_first,
            competitor_result=competitor_result,
            before_competitor=before_competitor,
            after_competitor=after_competitor,
            first_pid=first_pid,
            competitor_pid=competitor_pid,
        )
    finally:
        abort.set()
        sentinel_release.set()
        try:
            head.close()
        except Exception:
            pass
        for box in (first_box, sentinel_box, competitor_box):
            if box is not None:
                box["thread"].join(10.0)
        for connection in (competitor_connection, first_connection, sentinel, head):
            try:
                connection.close()
            except Exception:
                pass


def _root_payload_variant(label: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    namespace = uuid.NAMESPACE_URL
    payload["install_id"] = str(uuid.uuid5(namespace, f"v29-b5c/{label}/install"))
    payload["fiber_id"] = str(uuid.uuid5(namespace, f"v29-b5c/{label}/fiber"))
    payload["scope"]["id"] = str(uuid.uuid5(namespace, f"v29-b5c/{label}/scope"))
    payload["identity"] = f"b5c-{label}"
    payload["artifact_digest"] = hashlib.sha256(f"v29-b5c-artifact/{label}".encode("utf-8")).hexdigest()
    return payload


def _assert_committed(result: fx.CommandResult, label: str) -> None:
    check(result.response.get("v") == 1, f"{label}: response version")
    check(result.response.get("disposition") == "committed", f"{label}: not committed: {result.response!r}")
    check(result.response.get("effect_id") == str(result.effect_id), f"{label}: response effect id")
    check(isinstance(result.response.get("emitted"), list), f"{label}: emitted is not a list")
    check(result.response.get("claim") is None, f"{label}: unexpected claim")


def _request_rows(observer: Any, principal: uuid.UUID, request_key: str) -> list[dict[str, Any]]:
    return _rows(
        observer,
        "SELECT * FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
        (str(principal), request_key),
    )


def _effect_rows(observer: Any, effect_id: uuid.UUID | str) -> list[dict[str, Any]]:
    return _rows(observer, "SELECT * FROM v29_cordis.effects WHERE effect_id=%s::uuid", (str(effect_id),))


def _event_rows_for_effect(observer: Any, effect_id: uuid.UUID | str) -> list[dict[str, Any]]:
    return _rows(observer, "SELECT * FROM v29_cordis.events WHERE effect_id=%s::uuid ORDER BY global_seq", (str(effect_id),))


def _allocator_stats(observer: Any) -> dict[str, Any]:
    row = _one(
        observer,
        """
        SELECT (SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true) AS next_global_seq,
               (SELECT count(*) FROM v29_cordis.events) AS event_count,
               (SELECT max(global_seq) FROM v29_cordis.events) AS max_global_seq
        """,
    )
    if row is None:
        raise AssertionError("event allocator row is missing")
    return row


def _allocator_nowait_probe(chain: Any, label: str) -> None:
    probe = chain.cluster.connect()
    sqlstate: str | None = None
    first_line = "probe unexpectedly acquired the row lock"
    try:
        configure_connection(probe, f"{label} probe")
        with probe.cursor() as cursor:
            try:
                cursor.execute("SELECT singleton FROM v29_cordis.event_allocator WHERE singleton=true FOR UPDATE NOWAIT")
                cursor.fetchall()
            except Exception as exc:
                sqlstate = getattr(exc, "pgcode", None)
                first_line = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        probe.rollback()
    finally:
        probe.close()
    check(sqlstate == "55P03", f"{label}: allocator NOWAIT probe expected 55P03, got {sqlstate}: {first_line}")


def _assert_single_receipt_effect_event(
    observer: Any,
    principal: uuid.UUID,
    result: fx.CommandResult,
    *,
    label: str,
    expected_successors: int,
) -> None:
    _assert_committed(result, label)
    requests = _request_rows(observer, principal, result.request_key)
    effects = _effect_rows(observer, result.effect_id)
    events = _event_rows_for_effect(observer, result.effect_id)
    successors = _rows(
        observer,
        "SELECT * FROM v29_cordis.effects WHERE parent_effect_id=%s::uuid ORDER BY ordinal",
        (str(result.effect_id),),
    )
    check(len(requests) == 1, f"{label}: expected exactly one request receipt")
    check(len(effects) == 1, f"{label}: expected exactly one effect row")
    check(len(events) == 1, f"{label}: expected exactly one event row")
    check(len(successors) == expected_successors, f"{label}: successor count changed")
    check(
        result.response.get("emitted") == [row["effect_id"] for row in successors],
        f"{label}: emitted successors do not exactly match persisted successors",
    )
    if requests:
        check(requests[0]["response_envelope"] == result.response, f"{label}: stored receipt changed")
        check(requests[0]["effect_id"] == str(result.effect_id), f"{label}: receipt effect binding")
    if events:
        check(events[0]["effect_id"] == str(result.effect_id), f"{label}: event effect binding")


def _install_inactive(chain: Any, owner: Any, label: str) -> fx.CommandResult:
    result = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        identity=f"b5c-{label}",
        request_key=f"b5c/{label}/install",
        label=f"{label} install",
    )
    _assert_committed(result, f"{label} install")
    check(result.response.get("emitted") == [], f"{label} install unexpectedly emitted continuations")
    return result


def _c01(chain: Any) -> Any:
    observer = chain.bootstrap

    # Concurrent identical install: install has the documented replay envelope adaptation.
    # This is also the scratch's sole ownerless root; later independent fibers are owned.
    install_payload = _root_payload_variant("c01-install")
    install_key = "b5c/c01/install/duplicate"
    install_race = race_pair(
        chain,
        lambda conn: fx.install_root(conn, payload=install_payload, request_key=install_key, commit=False, label="c01 first install"),
        lambda conn: fx.install_root(conn, payload=install_payload, request_key=install_key, commit=True, label="c01 duplicate install"),
        label="c01-install",
    )
    first_install = install_race.first_result
    duplicate_install = install_race.competitor_result
    check(duplicate_install.effect_id == first_install.effect_id, "c01 install duplicate effect id mismatch")
    check(duplicate_install.request_bytes == first_install.request_bytes, "c01 install duplicate canonical request bytes differ")
    expected_replay = dict(first_install.response)
    expected_replay["disposition"] = "replay"
    check(duplicate_install.response == expected_replay, "c01 install replay envelope is not the install-specific replay form")
    check(duplicate_install.raw_response == fx.canonical_json_bytes(expected_replay), "c01 install replay raw response bytes differ from the disposition-only rewrite")
    check(install_race.before_competitor == install_race.after_competitor, "c01 concurrent identical install changed the committed snapshot")
    _assert_single_receipt_effect_event(
        observer,
        chain.principal,
        first_install,
        label="c01 install duplicate",
        expected_successors=0,
    )
    stored = _request_rows(observer, chain.principal, install_key)[0]
    check(stored["response_envelope"]["disposition"] == "committed", "c01 install replay rewrote the stored committed receipt")
    check(stored["request_canonical_bytes"] == fx.canonical_json_bytes(install_payload).hex(), "c01 install receipt payload bytes changed")

    def serial_install_replay() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(
            chain.login_connection,
            first_install.effect_id,
            first_install.envelope,
            commit=True,
            label="c01 serial install replay",
        )

    replayed = fx.assert_zero_write(observer, serial_install_replay, label="c01 serial install replay")
    check(replayed[1] == expected_replay, "c01 serial install replay envelope mismatch")
    check(replayed[0] == fx.canonical_json_bytes(expected_replay), "c01 serial install replay raw response bytes mismatch")

    # Activate the sole root once.  Every later independently writable fiber is
    # an owned inactive fiber; this avoids relying on invalid additional roots.
    fx.activate(chain.login_connection, observer, install_payload["fiber_id"], label="c01 root activation")
    owner = fx.active_owner(observer, install_payload["fiber_id"])

    # Concurrent identical ordinary reconcile: the existing non-install contract
    # returns the stored committed envelope unchanged rather than rewriting disposition.
    reconcile_target = _install_inactive(chain, owner, "c01-reconcile-target")
    reconcile_fiber = reconcile_target.payload["fiber_id"]
    reconcile_key = "b5c/c01/reconcile/duplicate"
    reconcile_race = race_pair(
        chain,
        lambda conn: fx.reconcile(conn, reconcile_fiber, "on", 0, request_key=reconcile_key, commit=False, label="c01 first reconcile"),
        lambda conn: fx.reconcile(conn, reconcile_fiber, "on", 0, request_key=reconcile_key, commit=True, label="c01 duplicate reconcile"),
        label="c01-reconcile",
    )
    first_reconcile = reconcile_race.first_result
    duplicate_reconcile = reconcile_race.competitor_result
    check(duplicate_reconcile.effect_id == first_reconcile.effect_id, "c01 reconcile duplicate effect id mismatch")
    check(duplicate_reconcile.request_bytes == first_reconcile.request_bytes, "c01 reconcile duplicate canonical request bytes differ")
    check(duplicate_reconcile.response == first_reconcile.response, "c01 reconcile replay did not preserve the stored committed envelope")
    check(duplicate_reconcile.raw_response == first_reconcile.raw_response, "c01 reconcile replay raw response bytes changed")
    check(duplicate_reconcile.response.get("disposition") == "committed", "c01 reconcile replay must keep the existing committed disposition")
    check(reconcile_race.before_competitor == reconcile_race.after_competitor, "c01 concurrent identical reconcile changed the committed snapshot")
    _assert_single_receipt_effect_event(
        observer,
        chain.principal,
        first_reconcile,
        label="c01 reconcile duplicate",
        expected_successors=1,
    )
    successor = _rows(
        observer,
        "SELECT * FROM v29_cordis.effects WHERE parent_effect_id=%s::uuid",
        (str(first_reconcile.effect_id),),
    )[0]
    check(successor["kind"] == "command_reconcile" and successor["status"] == "ready", "c01 reconcile successor is not the single ready continuation")
    check(successor["effect_id"] == first_reconcile.response["emitted"][0], "c01 reconcile successor identity mismatch")

    # Concurrent identical dispose: same non-install replay contract and no duplicate effect.
    dispose_target = _install_inactive(chain, owner, "c01-dispose-target")
    dispose_install_id = dispose_target.payload["install_id"]
    dispose_key = "b5c/c01/dispose/duplicate"
    dispose_race = race_pair(
        chain,
        lambda conn: fx.dispose(conn, dispose_install_id, request_key=dispose_key, commit=False, label="c01 first dispose"),
        lambda conn: fx.dispose(conn, dispose_install_id, request_key=dispose_key, commit=True, label="c01 duplicate dispose"),
        label="c01-dispose",
    )
    first_dispose = dispose_race.first_result
    duplicate_dispose = dispose_race.competitor_result
    check(duplicate_dispose.effect_id == first_dispose.effect_id, "c01 dispose duplicate effect id mismatch")
    check(duplicate_dispose.request_bytes == first_dispose.request_bytes, "c01 dispose duplicate canonical request bytes differ")
    check(duplicate_dispose.response == first_dispose.response, "c01 dispose replay did not preserve the stored committed envelope")
    check(duplicate_dispose.raw_response == first_dispose.raw_response, "c01 dispose replay raw response bytes changed")
    check(dispose_race.before_competitor == dispose_race.after_competitor, "c01 concurrent identical dispose changed the committed snapshot")
    _assert_single_receipt_effect_event(
        observer,
        chain.principal,
        first_dispose,
        label="c01 dispose duplicate",
        expected_successors=0,
    )
    return owner


def _c02(chain: Any, owner: Any) -> tuple[str, dict[str, Any], dict[str, Any]]:
    observer = chain.bootstrap
    winner_target = _install_inactive(chain, owner, "c02-winner-target")
    conflict_target = _install_inactive(chain, owner, "c02-conflict-target")
    winner_fiber = winner_target.payload["fiber_id"]
    conflict_fiber = conflict_target.payload["fiber_id"]
    key = "b5c/c02/same-key-conflict"

    # Independently prove the conflicting payload is domain-valid before using
    # it as the race loser.  The probe is rolled back, so the race still starts
    # with no receipt for this key.
    validity_probe = chain.cluster.connect(login=chain.login)
    try:
        configure_connection(validity_probe, "c02 loser validity probe")
        probe_result = fx.reconcile(
            validity_probe,
            conflict_fiber,
            "on",
            0,
            request_key=key,
            commit=False,
            label="c02 loser validity probe",
        )
        _assert_committed(probe_result, "c02 loser payload validity")
        validity_probe.rollback()
    finally:
        validity_probe.close()

    race = race_pair(
        chain,
        lambda conn: fx.reconcile(conn, winner_fiber, "on", 0, request_key=key, commit=False, label="c02 winner"),
        lambda conn: fx.reconcile(conn, conflict_fiber, "on", 0, request_key=key, commit=True, label="c02 conflict"),
        label="c02-conflict",
    )
    winner = race.first_result
    loser = race.competitor_result
    check(winner.effect_id == loser.effect_id, "c02 racers do not have the same effect id")
    check(winner.request_bytes != loser.request_bytes, "c02 racers do not have distinct canonical request bytes")
    payload_a = winner.envelope["body"]["payload"]
    payload_b = loser.envelope["body"]["payload"]
    check(payload_a != payload_b, "c02 did not race two distinct valid canonical payloads")
    expected_error = {"v": 1, "error": {"code": "request_conflict", "detail": {}}}
    check(loser.response == expected_error, f"c02 loser was not the deterministic request_conflict refusal: {loser.response!r}")
    check(race.before_competitor == race.after_competitor, "c02 request_conflict loser changed the committed snapshot")
    _assert_single_receipt_effect_event(
        observer,
        chain.principal,
        winner,
        label="c02 winner",
        expected_successors=1,
    )
    receipt = _request_rows(observer, chain.principal, key)[0]
    check(receipt["request_digest"] == fx.canonical_digest(payload_a), "c02 receipt digest is not the winner payload digest")
    check(receipt["request_canonical_bytes"] == fx.canonical_json_bytes(payload_a).hex(), "c02 receipt bytes are not the winner canonical bytes")
    effect = _effect_rows(observer, winner.effect_id)[0]
    check(effect["input"] == payload_a, "c02 effect input is not the winner payload")
    check(effect["input"] != payload_b, "c02 effect input was overwritten by the loser payload")
    return key, payload_a, payload_b


def _c03(chain: Any, owner: Any) -> None:
    observer = chain.bootstrap
    setup = _install_inactive(chain, owner, "c03-target")
    fiber_id = setup.payload["fiber_id"]
    winner_key = "b5c/c03/generation/winner"
    loser_key = "b5c/c03/generation/loser"
    race = race_pair(
        chain,
        lambda conn: fx.reconcile(conn, fiber_id, "on", 0, request_key=winner_key, commit=False, label="c03 generation winner"),
        lambda conn: fx.reconcile(conn, fiber_id, "on", 0, request_key=loser_key, commit=True, label="c03 generation loser"),
        label="c03-generation",
    )
    winner = race.first_result
    loser = race.competitor_result
    _assert_committed(winner, "c03 generation winner")
    expected_error = {"v": 1, "error": {"code": "stale_generation", "detail": {"reason": "reconcile_generation"}}}
    check(loser.response == expected_error, f"c03 loser was not the deterministic stale_generation refusal: {loser.response!r}")
    check(race.before_competitor == race.after_competitor, "c03 stale_generation loser changed the committed snapshot")
    check(_request_rows(observer, chain.principal, loser_key) == [], "c03 loser unexpectedly wrote a request receipt")
    check(_effect_rows(observer, loser.effect_id) == [], "c03 loser unexpectedly wrote an effect row")
    winner_events = _event_rows_for_effect(observer, winner.effect_id)
    check(len(winner_events) == 1 and winner_events[0]["event_kind"] == "fiber_target_requested", "c03 winner did not write exactly one control event")
    fiber = fx._fiber_row(observer, fiber_id)
    check(int(fiber["control_seq"]) == 1 and fiber["want_on"] is True, "c03 winner control transition missing")
    successors = _rows(
        observer,
        "SELECT * FROM v29_cordis.effects WHERE parent_effect_id=%s::uuid",
        (str(winner.effect_id),),
    )
    check(len(successors) == 1 and successors[0]["effect_id"] == winner.response["emitted"][0], "c03 winner continuation missing")


def _c04(chain: Any, owner: Any) -> None:
    observer = chain.bootstrap
    target_a = _install_inactive(chain, owner, "c04-first-target")
    target_b = _install_inactive(chain, owner, "c04-second-target")
    fiber_a = target_a.payload["fiber_id"]
    fiber_b = target_b.payload["fiber_id"]
    stats = _allocator_stats(observer)
    expected_n = int(stats["next_global_seq"])
    check(int(stats["max_global_seq"]) + 1 == expected_n, "c04 allocator precondition is not contiguous")
    key_a = "b5c/c04/first-event"
    key_b = "b5c/c04/second-event"
    observed: list[dict[str, Any]] = []

    def while_open(_first: fx.CommandResult) -> None:
        row = _one(
            observer,
            """
            SELECT (SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true) AS next_global_seq,
                   (SELECT max(global_seq) FROM v29_cordis.events) AS visible_max,
                   (SELECT count(*) FROM v29_cordis.events WHERE global_seq=%s) AS uncommitted_low_visible
            """,
            (expected_n,),
        )
        observed.append(row)
        _allocator_nowait_probe(chain, "c04 allocator row")

    race = race_pair(
        chain,
        lambda conn: fx.reconcile(conn, fiber_a, "on", 0, request_key=key_a, commit=False, label="c04 first event"),
        lambda conn: fx.reconcile(conn, fiber_b, "on", 0, request_key=key_b, commit=True, label="c04 second event"),
        label="c04-allocator",
        while_first_open=while_open,
    )
    first = race.first_result
    second = race.competitor_result
    _assert_committed(first, "c04 first")
    _assert_committed(second, "c04 second")
    check(len(first.response["emitted"]) == 1, "c04 first writer did not complete the post-event continuation emission")
    check(len(observed) == 1, "c04 observer probe did not run")
    row = observed[0]
    check(int(row["next_global_seq"]) == expected_n, "c04 observer saw the uncommitted allocator increment")
    check(int(row["visible_max"]) == expected_n - 1, "c04 observer cursor passed the uncommitted low sequence")
    check(int(row["uncommitted_low_visible"]) == 0, "c04 uncommitted low event was visible")
    pair = _rows(
        observer,
        "SELECT global_seq,effect_id,event_kind,payload_digest,payload FROM v29_cordis.events WHERE global_seq IN (%s,%s) ORDER BY global_seq",
        (expected_n, expected_n + 1),
    )
    check(len(pair) == 2, "c04 did not commit exactly the two expected events")
    check(int(pair[0]["global_seq"]) == expected_n and pair[0]["effect_id"] == str(first.effect_id), "c04 first commit did not receive N")
    check(int(pair[1]["global_seq"]) == expected_n + 1 and pair[1]["effect_id"] == str(second.effect_id), "c04 second commit did not receive N+1")
    check(pair[0]["event_kind"] == "fiber_target_requested" and pair[1]["event_kind"] == "fiber_target_requested", "c04 unexpected event kinds")
    for event in pair:
        check(event["payload_digest"] == fx.canonical_digest(event["payload"]), "c04 event payload digest mismatch")
    after = _allocator_stats(observer)
    check(int(after["next_global_seq"]) == expected_n + 2, "c04 allocator did not advance exactly twice")
    check(int(after["max_global_seq"]) == expected_n + 1, "c04 cursor did not reach N+1 after both commits")
    check(int(after["event_count"]) == int(after["max_global_seq"]), "c04 event sequence has a committed gap")


def _c05(chain: Any, owner: Any) -> None:
    observer = chain.bootstrap
    target_a = _install_inactive(chain, owner, "c05-rollback-target")
    target_b = _install_inactive(chain, owner, "c05-surviving-target")
    fiber_a = target_a.payload["fiber_id"]
    fiber_b = target_b.payload["fiber_id"]
    stats = _allocator_stats(observer)
    expected_n = int(stats["next_global_seq"])
    key_a = "b5c/c05/rollback-event"
    key_b = "b5c/c05/surviving-event"
    observed: list[dict[str, Any]] = []

    def while_open(_first: fx.CommandResult) -> None:
        row = _one(
            observer,
            """
            SELECT (SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true) AS next_global_seq,
                   (SELECT count(*) FROM v29_cordis.events WHERE global_seq=%s) AS uncommitted_low_visible
            """,
            (expected_n,),
        )
        observed.append(row)
        _allocator_nowait_probe(chain, "c05 allocator row")

    race = race_pair(
        chain,
        lambda conn: fx.reconcile(conn, fiber_a, "on", 0, request_key=key_a, commit=False, label="c05 rollback first"),
        lambda conn: fx.reconcile(conn, fiber_b, "on", 0, request_key=key_b, commit=True, label="c05 surviving second"),
        label="c05-rollback",
        first_action="rollback",
        while_first_open=while_open,
    )
    rolled_back = race.first_result
    survivor = race.competitor_result
    _assert_committed(rolled_back, "c05 rollback first writer response")
    _assert_committed(survivor, "c05 survivor")
    check(len(rolled_back.response["emitted"]) == 1, "c05 rollback writer did not complete the post-event continuation emission")
    # The kernel cannot know that the caller will later roll back; a successful
    # response therefore proves the same post-event write path whose committed
    # sequence binding C04 verifies.  The subsequent absence of A's rows is
    # then evidence of rollback rather than non-allocation.
    check(len(observed) == 1, "c05 observer probe did not run")
    check(int(observed[0]["next_global_seq"]) == expected_n, "c05 observer saw the uncommitted allocator increment")
    check(int(observed[0]["uncommitted_low_visible"]) == 0, "c05 uncommitted low event was visible")
    check(_effect_rows(observer, rolled_back.effect_id) == [], "c05 rollback left an effect row")
    check(_request_rows(observer, chain.principal, key_a) == [], "c05 rollback left a request receipt")
    check(_event_rows_for_effect(observer, rolled_back.effect_id) == [], "c05 rollback left an event row")
    rolled_back_fiber = fx._fiber_row(observer, fiber_a)
    check(int(rolled_back_fiber["control_seq"]) == 0 and rolled_back_fiber["want_on"] is False, "c05 rollback left the fiber control transition")
    survivor_events = _event_rows_for_effect(observer, survivor.effect_id)
    check(len(survivor_events) == 1, "c05 survivor did not write exactly one event")
    check(int(survivor_events[0]["global_seq"]) == expected_n, "c05 survivor did not reuse the rolled-back sequence N")
    check(survivor_events[0]["entity_id"] == fiber_b, "c05 survivor event is bound to the wrong fiber")
    after = _allocator_stats(observer)
    check(int(after["next_global_seq"]) == expected_n + 1, "c05 allocator did not advance exactly once after rollback")
    check(int(after["event_count"]) == int(after["max_global_seq"]), "c05 rollback left a permanent allocator hole")
    diff = fx.snapshot_diff(race.before_competitor, race.after_competitor)
    check(
        set(diff) == {"fibers", "effects", "events", "event_allocator", "requests"},
        f"c05 survivor wrote unexpected sections: {sorted(diff)}",
    )


def _continuation_step(connection: Any, observer: Any, parent: fx.CommandResult, label: str) -> fx.CommandResult:
    continuation = fx.advance_child(parent, connection, observer)
    return fx.apply_child(connection, continuation, label=label)


def _c06(chain: Any, owner: Any, conflict_key: str) -> None:
    observer = chain.bootstrap
    conn = chain.login_connection
    install_a = _install_inactive(chain, owner, "c06-entity-a")
    install_b = _install_inactive(chain, owner, "c06-entity-b")
    fiber_a = install_a.payload["fiber_id"]
    fiber_b = install_b.payload["fiber_id"]

    a0 = fx.reconcile(conn, fiber_a, "on", 0, request_key="b5c/c06/a0", label="c06 A on")
    b0 = fx.reconcile(conn, fiber_b, "on", 0, request_key="b5c/c06/b0", label="c06 B on")
    a1 = _continuation_step(conn, observer, a0, "c06 A begin")
    b1 = _continuation_step(conn, observer, b0, "c06 B begin")
    a2 = _continuation_step(conn, observer, a1, "c06 A activate")
    b2 = _continuation_step(conn, observer, b1, "c06 B activate")
    check(fx._continuation_row(observer, a2.effect_id, 0) is None, "c06 A activation did not finish")
    check(fx._continuation_row(observer, b2.effect_id, 0) is None, "c06 B activation did not finish")

    command_order = [a0, b0, a1, b1, a2, b2]
    global_positions: list[int] = []
    for result in command_order:
        rows = _event_rows_for_effect(observer, result.effect_id)
        check(len(rows) == 1, "c06 activation step did not produce exactly one event")
        global_positions.append(int(rows[0]["global_seq"]))
    check(global_positions == sorted(global_positions), "c06 global_seq order differs from authoritative commit order")
    combined = _rows(
        observer,
        """
        SELECT * FROM v29_cordis.events
        WHERE entity_type='fiber' AND entity_id IN (%s::uuid,%s::uuid)
        ORDER BY global_seq
        """,
        (fiber_a, fiber_b),
    )
    check(len(combined) == 6, "c06 expected exactly three events per fiber")
    check([row["entity_id"] for row in combined] == [fiber_a, fiber_b, fiber_a, fiber_b, fiber_a, fiber_b], "c06 commits are not interleaved")
    for fiber_id in (fiber_a, fiber_b):
        entity_rows = [row for row in combined if row["entity_id"] == fiber_id]
        check([int(row["entity_seq"]) for row in entity_rows] == [1, 2, 3], "c06 entity_seq does not start at 1 and increment independently")
        check(
            [row["event_kind"] for row in entity_rows] == ["fiber_target_requested", "episode_begun", "episode_activated"],
            "c06 unexpected fiber activation event sequence",
        )
    for row in combined:
        check(row["payload_digest"] == fx.canonical_digest(row["payload"]), "c06 event payload digest mismatch")

    def replay_a0() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(conn, a0.effect_id, a0.envelope, commit=True, label="c06 replay")

    before_replay = _allocator_stats(observer)
    replayed = fx.assert_zero_write(observer, replay_a0, label="c06 replay zero write")
    after_replay = _allocator_stats(observer)
    check(replayed[1] == a0.response, "c06 reconcile replay did not return the stored envelope")
    check(replayed[0] == a0.raw_response, "c06 reconcile replay raw response bytes changed")
    check(before_replay == after_replay, "c06 replay consumed allocator or event state")

    conflict_target = _install_inactive(chain, owner, "c06-conflict-target")
    conflict_payload = {"fiber_id": conflict_target.payload["fiber_id"], "action": "on", "expected_control_seq": 0}
    conflict_envelope = fx.command("command_reconcile", conflict_payload, conflict_key)
    conflict_effect = fx.effect_id_for(chain.principal, "command_reconcile", conflict_key)

    def conflicting_payload() -> tuple[bytes, dict[str, Any], bytes]:
        return fx.advance(conn, conflict_effect, conflict_envelope, commit=True, label="c06 conflict zero write")

    before_conflict = _allocator_stats(observer)
    conflict = fx.assert_zero_write(observer, conflicting_payload, label="c06 conflict zero write")
    after_conflict = _allocator_stats(observer)
    check(conflict[1] == {"v": 1, "error": {"code": "request_conflict", "detail": {}}}, "c06 conflict was not the deterministic refusal")
    check(before_conflict == after_conflict, "c06 conflict consumed allocator or event state")

    # A real activation pin makes the provider P6 continuation deferred.  The
    # deferred response is a zero-write control result: no request receipt, no
    # event allocation, no inverse, and no pin release.
    provider_install = fx.install_owned(
        conn,
        observer,
        owner,
        provides=["svc.defer"],
        request_key="b5c/c06/provider-install",
        label="c06 provider install",
    )
    provider_fiber = provider_install.payload["fiber_id"]
    fx.activate(conn, observer, provider_fiber, label="c06 provider activation")
    consumer_install = fx.install_owned(
        conn,
        observer,
        owner,
        requires=["svc.defer"],
        request_key="b5c/c06/consumer-install",
        label="c06 consumer install",
    )
    consumer_fiber = consumer_install.payload["fiber_id"]
    fx.activate(conn, observer, consumer_fiber, label="c06 consumer activation")
    pins = _rows(
        observer,
        "SELECT * FROM v29_cordis.pins WHERE consumer_fiber_id=%s::uuid AND key='svc.defer' AND released_at IS NULL",
        (consumer_fiber,),
    )
    check(len(pins) == 1, "c06 activation did not create the live provider pin")
    contribution_id = pins[0]["contribution_id"]

    control = fx.enter_closing(conn, observer, provider_fiber, label="c06 provider closing")
    slot = fx.p6_slot(conn, observer, provider_fiber, control, label="c06 provider P6 slot")
    before_deferred = _allocator_stats(observer)

    def deferred_p6() -> fx.CommandResult:
        return fx.apply_child(conn, slot.continuation, label="c06 deferred P6")

    deferred = fx.assert_zero_write(observer, deferred_p6, label="c06 deferred zero write")
    after_deferred = _allocator_stats(observer)
    expected_deferred = {
        "v": 1,
        "disposition": "deferred",
        "effect_id": slot.continuation.effect_id,
        "emitted": [],
        "revision": 0,
        "claim": None,
    }
    check(deferred.response == expected_deferred, f"c06 P6 was not the deterministic deferred response: {deferred.response!r}")
    check(before_deferred == after_deferred, "c06 deferred consumed allocator or event state")
    continuation_row = fx._effect_row(observer, slot.continuation.effect_id)
    check(continuation_row["status"] == "ready", "c06 deferred consumed the ready continuation")
    check(continuation_row["outcome"] is None and continuation_row["settled_at"] is None, "c06 deferred wrote continuation outcome")
    check(_request_rows(observer, chain.principal, slot.continuation.request_key) == [], "c06 deferred wrote a request receipt")
    pin_after = _rows(observer, "SELECT * FROM v29_cordis.pins WHERE pin_id=%s::uuid", (pins[0]["pin_id"],))[0]
    check(pin_after["released_at"] is None, "c06 deferred released the blocking pin")
    contribution_after = _rows(
        observer,
        "SELECT * FROM v29_cordis.contributions WHERE contribution_id=%s::uuid",
        (contribution_id,),
    )[0]
    check(contribution_after["released_at"] is None, "c06 deferred released the blocked contribution")

    final_stats = _allocator_stats(observer)
    check(int(final_stats["event_count"]) == int(final_stats["max_global_seq"]), "c06 final allocator sequence has a hole")
    check(int(final_stats["next_global_seq"]) == int(final_stats["max_global_seq"]) + 1, "c06 final allocator cursor is inconsistent")


def _live() -> None:
    with fx.scratch_chain("concurrency") as chain:
        configure_connection(chain.login_connection, "fixture login")
        configure_connection(chain.bootstrap, "bootstrap observer")
        check(chain.postgresql_version_num == 180004, "live PostgreSQL version is not 18.4")
        check(chain.applied == (1, 2, 3, 4, 5, 7), "unexpected G2 migration chain")
        owner = _c01(chain)
        conflict_key, _winner_payload, _conflict_payload = _c02(chain, owner)
        _c03(chain, owner)
        _c04(chain, owner)
        _c05(chain, owner)
        _c06(chain, owner, conflict_key)


def main() -> int:
    global CASES
    CASES = 0
    import v29.migrations as migrations

    try:
        try:
            _live()
        except migrations.PostgreSQLUnavailable:
            print("[not_run] v29 g2 b5 concurrency; reason=postgresql_unavailable; vectors_pass=0")
            return 2
    except Exception as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g2 b5 concurrency cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 concurrency; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
