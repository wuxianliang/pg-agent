"""V29 G2 B5.4-E event gate: proves activation listener dispatch semantics.

The cases in this file use real activation-driven committed effects.  Host
listeners are claimed and settled through the authoritative writer with a
v29_runtime login; in-database listeners are settled by the kernel in the
activation/settlement delta itself.  The only direct bootstrap mutation is the
explicitly labelled historical not_sent/cancelled fixture in E12.
"""

from __future__ import annotations

import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import cordis_b5_fixture as fx  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def _one(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    rows = fx._read_dicts(conn, sql, params)
    check(len(rows) <= 1, "scalar query returned multiple rows")
    return rows[0] if rows else None


def _rows(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    return fx._read_dicts(conn, sql, params)


def host_listener(listener_id: str, mode: str, *, priority: int = 0, filter_value: Any = None) -> dict[str, Any]:
    return {
        "listener_id": listener_id,
        "event": "fiber.activated",
        "mode": mode,
        "priority": priority,
        "filter": filter_value,
        "sync_reads": False,
        "contract_version": "host_v1",
        "exec": {"type": "host", "capability": "listener_call"},
    }


def in_db_listener(
    listener_id: str,
    mode: str,
    exec_spec: dict[str, Any],
    *,
    priority: int = 0,
    filter_value: Any = None,
) -> dict[str, Any]:
    return {
        "listener_id": listener_id,
        "event": "fiber.activated",
        "mode": mode,
        "priority": priority,
        "filter": filter_value,
        "sync_reads": False,
        "contract_version": "in_db_v1",
        "exec": exec_spec,
    }


def world(chain: fx.ScratchChain, label: str) -> fx.OwnerRef:
    check(chain.postgresql_version_num == 180004, f"{label}: live PostgreSQL version")
    check(chain.applied == (1, 2, 3, 4, 5, 7), f"{label}: live G2 chain")
    install = fx.install_root(chain.login_connection, commit=True, label=f"{label} root")
    fiber = _one(chain.bootstrap, "SELECT fiber_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid",
                 (install.payload["fiber_id"],))
    check(fiber is not None, f"{label}: root fiber exists")
    activation = fx.activate(chain.login_connection, chain.bootstrap, install.payload["fiber_id"], label=f"{label} root activation")
    return activation.owner


def drive_to_dispatch(chain: fx.ScratchChain, fiber_id: str, label: str) -> dict[str, Any]:
    conn = chain.login_connection
    obs = chain.bootstrap
    first = fx.reconcile(conn, fiber_id, "on", 0, label=f"{label} on")
    check(first.response.get("disposition") == "committed" and first.response.get("error") is None,
          f"{label}: initial reconcile committed")
    parent = first
    steps = [first]
    for _ in range(96):
        row = fx._continuation_row(obs, parent.effect_id, 0)
        check(row is not None, f"{label}: activation continuation exists")
        if row["kind"] == "dispatch":
            return {"first": first, "parent": parent, "steps": steps, "dispatch": row}
        check(row["kind"] == "command_reconcile", f"{label}: continuation kind before dispatch")
        continuation = fx.advance_child(parent, conn, obs)
        parent = fx.apply_child(conn, continuation, label=f"{label} continuation")
        check(parent.response.get("disposition") == "committed" and parent.response.get("error") is None,
              f"{label}: activation continuation committed")
        steps.append(parent)
    raise AssertionError(f"{label}: activation did not reach a dispatch continuation")


def install_and_activate(chain: fx.ScratchChain, owner: fx.OwnerRef, listeners: list[dict[str, Any]], label: str) -> dict[str, Any]:
    install = fx.install_owned(chain.login_connection, chain.bootstrap, owner, listeners=listeners, label=f"{label} install")
    fiber_id = install.payload["fiber_id"]
    driven = drive_to_dispatch(chain, fiber_id, label)
    driven["install"] = install
    driven["fiber_id"] = fiber_id
    return driven


def dispatch_row(chain: fx.ScratchChain, effect_id: str) -> dict[str, Any]:
    row = _one(chain.bootstrap, "SELECT * FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    check(row is not None and row["kind"] == "dispatch", "dispatch row exists")
    return row


def listener_children(chain: fx.ScratchChain, dispatch_id: str) -> list[dict[str, Any]]:
    rows = _rows(
        chain.bootstrap,
        """
        SELECT * FROM v29_cordis.effects
        WHERE parent_effect_id=%s::uuid AND kind='listener_call'
        ORDER BY ordinal
        """,
        (dispatch_id,),
    )
    ordinals = [row["ordinal"] for row in rows]
    check(len(set(ordinals)) == len(ordinals), "listener child (parent_effect_id, ordinal) uniqueness")
    return rows


def progress_events(chain: fx.ScratchChain, dispatch_id: str) -> list[dict[str, Any]]:
    return _rows(
        chain.bootstrap,
        """
        SELECT * FROM v29_cordis.events
        WHERE entity_type='effect' AND entity_id=%s::uuid AND event_kind='dispatch_progress'
        ORDER BY entity_seq, global_seq
        """,
        (dispatch_id,),
    )


def check_effect_projection(row: dict[str, Any], label: str) -> None:
    check(row["input_digest"] == fx.canonical_digest(row["input"]), f"{label}: input digest recomputed")
    if row["outcome"] is None:
        check(row["outcome_digest"] is None, f"{label}: nonterminal outcome digest empty")
    else:
        check(row["outcome_digest"] == fx.canonical_digest(row["outcome"]), f"{label}: outcome digest recomputed")


def check_snapshot_shape(dispatch: dict[str, Any], expected_mode: str, label: str) -> list[dict[str, Any]]:
    check(dispatch["status"] in {"ready", "succeeded"}, f"{label}: dispatch lifecycle status")
    check_effect_projection(dispatch, f"{label} dispatch")
    data = dispatch["input"]
    check(sorted(data) == ["bail", "dispatch_id", "event", "listeners", "mode", "params", "v"],
          f"{label}: dispatch input exact keys")
    check(data["v"] == 1 and data["dispatch_id"] == dispatch["effect_id"], f"{label}: dispatch input self reference")
    check(data["event"] == "fiber.activated" and data["mode"] == expected_mode, f"{label}: dispatch event/mode")
    check(data["bail"] is (expected_mode in {"serial", "bail"}), f"{label}: dispatch bail flag")
    listeners = data["listeners"]
    check(isinstance(listeners, list) and listeners, f"{label}: dispatch listener snapshot nonempty")
    ordinals = [item["ordinal"] for item in listeners]
    check(ordinals == list(range(len(listeners))), f"{label}: snapshot ordinals compact")
    for item in listeners:
        check(sorted(item) == [
            "contribution_id", "descriptor_digest", "listener_id", "ordinal",
            "provider_episode_id", "provider_epoch", "provider_fiber_id",
        ], f"{label}: snapshot listener exact keys")
        check(isinstance(uuid.UUID(item["contribution_id"]), uuid.UUID), f"{label}: snapshot contribution uuid")
        check(isinstance(uuid.UUID(item["provider_fiber_id"]), uuid.UUID), f"{label}: snapshot provider fiber uuid")
        check(isinstance(uuid.UUID(item["provider_episode_id"]), uuid.UUID), f"{label}: snapshot provider episode uuid")
        check(isinstance(item["provider_epoch"], int) and item["provider_epoch"] >= 1, f"{label}: provider epoch frozen")
        check(isinstance(item["descriptor_digest"], str) and len(item["descriptor_digest"]) == 64,
              f"{label}: descriptor digest frozen")
    return listeners


def check_snapshot_contribution_freeze(chain: fx.ScratchChain, listeners: list[dict[str, Any]], label: str) -> None:
    for item in listeners:
        row = _one(
            chain.bootstrap,
            """
            SELECT c.*, e.epoch AS episode_epoch, e.state AS episode_state
            FROM v29_cordis.contributions c
            JOIN v29_cordis.episodes e ON e.fiber_id=c.fiber_id AND e.episode_id=c.episode_id
            WHERE c.contribution_id=%s::uuid
            """,
            (item["contribution_id"],),
        )
        check(row is not None, f"{label}: snapshot contribution exists")
        check(row["kind"] == "listener" and row["state"] == "active", f"{label}: snapshot source contribution active")
        check(row["fiber_id"] == item["provider_fiber_id"] and row["episode_id"] == item["provider_episode_id"],
              f"{label}: snapshot provider identity matches contribution")
        check(int(row["episode_epoch"]) == int(item["provider_epoch"]), f"{label}: snapshot provider epoch matches contribution episode")
        check(row["descriptor_digest"] == item["descriptor_digest"], f"{label}: snapshot digest matches frozen contribution")
        check(row["descriptor_digest"] == fx.canonical_digest(row["descriptor"]), f"{label}: contribution descriptor digest recomputed")


def check_terminal_result(dispatch: dict[str, Any], mode: str, label: str) -> dict[str, Any]:
    check(dispatch["status"] == "succeeded", f"{label}: dispatch terminal status")
    outcome = dispatch["outcome"]
    check(outcome is not None and outcome["v"] == 1 and outcome["class"] == "success", f"{label}: dispatch success outcome envelope")
    check(outcome["body"]["kind"] == "dispatch", f"{label}: dispatch outcome kind")
    result = outcome["body"]["result"]
    check(result["v"] == 1 and result["mode"] == mode, f"{label}: dispatch result mode")
    if mode != "emit":
        check(result["classification"] in {"complete", "partial", "blocked_unknown"}, f"{label}: classification closed")
    return result


def open_runtime(chain: fx.ScratchChain) -> fx.LoginHandle:
    return fx.open_login(chain.cluster, "v29_runtime")


def claim_host(runtime_conn: Any, effect_id: str, label: str) -> dict[str, Any]:
    _, response, _ = fx.advance(runtime_conn, effect_id, fx.claim(300000), label=f"{label} claim")
    check(response.get("disposition") == "claimed" and response.get("error") is None,
          f"{label}: host claim committed: {response!r}")
    token = response.get("claim")
    check(isinstance(token, dict) and sorted(token) == ["attempt", "fence", "owner"], f"{label}: claim token exact")
    check(isinstance(response.get("input"), dict), f"{label}: claim returns immutable input")
    return token


def check_claimed_row(chain: fx.ScratchChain, effect_id: str, token: dict[str, Any], label: str) -> None:
    claimed = _one(chain.bootstrap, "SELECT * FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    check(claimed is not None and claimed["status"] == "claimed", f"{label}: claim readback status")
    check(claimed["claim_owner"] == token["owner"] and claimed["lease_until"] is not None,
          f"{label}: claim owner and lease readback")
    check(int(claimed["attempt"]) == token["attempt"] and int(claimed["fence"]) == token["fence"],
          f"{label}: claim attempt/fence readback")


def settle_host(
    chain: fx.ScratchChain,
    runtime_conn: Any,
    effect_id: str,
    class_name: str,
    label: str,
    *,
    value: Any = None,
    error_code: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    token = claim_host(runtime_conn, effect_id, label)
    check_claimed_row(chain, effect_id, token, label)
    if class_name == "success":
        body = {"kind": "listener_call", "result": {"value": value}}
        envelope = fx.success(body, token)
    elif class_name == "failure":
        body = {"kind": "listener_call", "error": {"code": error_code or "listener_failed"}}
        envelope = fx.failure(body, token)
    elif class_name == "unknown":
        body = {"kind": "listener_call"}
        envelope = fx.unknown(body, token)
    else:
        raise ValueError(class_name)
    _, response, _ = fx.advance(runtime_conn, effect_id, envelope, label=f"{label} {class_name}")
    check(response.get("disposition") == "committed" and response.get("error") is None,
          f"{label}: host {class_name} committed: {response!r}")
    row = _one(chain.bootstrap, "SELECT * FROM v29_cordis.effects WHERE effect_id=%s::uuid", (effect_id,))
    check(row is not None, f"{label}: settled child row exists")
    expected = {"success": "succeeded", "failure": "failed", "unknown": "unknown"}[class_name]
    check(row["status"] == expected, f"{label}: child terminal status {expected}")
    check(row["outcome"] == envelope, f"{label}: child outcome is the submitted receipt")
    check_effect_projection(row, f"{label} child")
    return response, envelope


def check_ready_effects(response: dict[str, Any], expected_ids: list[str], label: str) -> None:
    ready = response.get("ready_effects")
    check(isinstance(ready, list), f"{label}: settlement response exposes ready_effects")
    actual = sorted(item["effect_id"] for item in ready)
    check(actual == sorted(expected_ids), f"{label}: ready_effects exactly match host children")
    for item in ready:
        check(sorted(item) == ["effect_id", "kind"] and item["kind"] == "listener_call", f"{label}: ready effect shape")


def check_progress_sequence(events: list[dict[str, Any]], label: str) -> None:
    check(bool(events), f"{label}: dispatch progress events exist")
    check([int(row["entity_seq"]) for row in events] == list(range(1, len(events) + 1)),
          f"{label}: dispatch entity_seq starts at 1 and is contiguous")
    seqs = [int(row["global_seq"]) for row in events]
    check(seqs == sorted(seqs) and len(set(seqs)) == len(seqs), f"{label}: dispatch global_seq ordered and unique")
    for row in events:
        check(row["payload_digest"] == fx.canonical_digest(row["payload"]), f"{label}: progress payload digest recomputed")
        payload = row["payload"]
        check(sorted(payload) == ["bailed", "dispatch_id", "effect_id", "joined", "mode", "ordinal", "sealed"],
              f"{label}: progress payload exact keys")


def check_unknown_debt(chain: fx.ScratchChain, child_id: str, label: str) -> None:
    debts = _rows(
        chain.bootstrap,
        """
        SELECT * FROM v29_cordis.debts
        WHERE effect_id=%s::uuid AND kind='dispatch' AND state='open'
        """,
        (child_id,),
    )
    check(len(debts) == 1, f"{label}: exactly one open unknown debt")
    check(debts[0]["reason_code"] == "unknown_effect_debt", f"{label}: unknown debt reason")


def check_global_event_projection(chain: fx.ScratchChain, label: str) -> None:
    events = _rows(chain.bootstrap, "SELECT * FROM v29_cordis.events ORDER BY global_seq")
    seqs = [int(row["global_seq"]) for row in events]
    check(seqs == list(range(1, len(events) + 1)), f"{label}: committed global_seq sequence contiguous from 1")
    allocator = _one(chain.bootstrap, "SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true")
    check(allocator is not None and int(allocator["next_global_seq"]) == len(events) + 1,
          f"{label}: allocator next value matches committed projection")
    grouped: dict[tuple[str, str], list[int]] = {}
    for row in events:
        grouped.setdefault((row["entity_type"], row["entity_id"]), []).append(int(row["entity_seq"]))
        check(row["payload_digest"] == fx.canonical_digest(row["payload"]), f"{label}: event payload digest")
    for entity, values in grouped.items():
        check(values == list(range(1, len(values) + 1)), f"{label}: entity_seq contiguous for {entity[0]}")
    ids = [row["event_id"] for row in events]
    check(len(set(ids)) == len(ids), f"{label}: event ids unique")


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


def backend_pid(connection: Any) -> int:
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_backend_pid()")
        value = int(cursor.fetchone()[0])
    connection.commit()
    return value


def wait_for_advisory_block(observer: Any, blocked_pid: int, blocker_pid: int, label: str, timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    last: dict[str, Any] | None = None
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
                return
        time.sleep(0.02)
    raise AssertionError(f"{label}: pid {blocked_pid} was not observed in advisory wait behind {blocker_pid}; last={last!r}")


def allocator_stats(chain: fx.ScratchChain) -> dict[str, Any]:
    row = _one(
        chain.bootstrap,
        """
        SELECT (SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true) AS next_global_seq,
               (SELECT count(*) FROM v29_cordis.events) AS event_count,
               (SELECT max(global_seq) FROM v29_cordis.events) AS max_global_seq
        """,
    )
    check(row is not None, "event allocator row exists")
    return row


def allocator_nowait_probe(chain: fx.ScratchChain, label: str) -> None:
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
    check(sqlstate == "55P03", f"{label}: allocator row lock probe expected 55P03, got {sqlstate}: {first_line}")


def start_writer(label: str, target: Any) -> dict[str, Any]:
    box: dict[str, Any] = {"value": None, "error": None, "done": threading.Event()}

    def run() -> None:
        try:
            box["value"] = target()
        except BaseException as exc:
            box["error"] = exc
        finally:
            box["done"].set()

    thread = threading.Thread(target=run, name=f"b5e-{label}", daemon=True)
    box["thread"] = thread
    thread.start()
    return box


def finish_writer(box: dict[str, Any], label: str, timeout: float = 15.0) -> Any:
    box["thread"].join(timeout)
    check(not box["thread"].is_alive(), f"{label}: writer thread did not finish")
    if box["error"] is not None:
        raise AssertionError(f"{label}: writer thread failed: {box['error']!r}")
    return box["value"]


def case_e01_emit() -> None:
    label = "E01"
    with fx.scratch_chain("events-e01") as chain:
        owner = world(chain, label)
        listeners = [
            host_listener("e01.priority-low", "emit", priority=1),
            host_listener("e01.priority-high", "emit", priority=3),
            host_listener("e01.priority-mid", "emit", priority=2),
        ]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch = dispatch_row(chain, driven["dispatch"]["effect_id"])
        snap = check_snapshot_shape(dispatch, "emit", label)
        check([item["listener_id"] for item in snap] == [
            "e01.priority-high", "e01.priority-mid", "e01.priority-low",
        ], f"{label}: emit generation follows priority ordering")
        check_snapshot_contribution_freeze(chain, snap, label)
        result = check_terminal_result(dispatch, "emit", label)
        check(sorted(result) == ["generated", "mode", "v"], f"{label}: emit result exact keys")
        check(result["generated"] == [item["listener_id"] for item in snap], f"{label}: emit generated snapshot order")
        children = listener_children(chain, dispatch["effect_id"])
        check(len(children) == 3, f"{label}: every emit child generated")
        check([int(row["ordinal"]) for row in children] == [0, 1, 2], f"{label}: emit child ordinals")
        for row in children:
            snap_item = snap[int(row["ordinal"])]
            check(row["status"] == "ready" and row["outcome"] is None, f"{label}: emit does not wait for host children")
            check(row["input"]["dispatch_id"] == dispatch["effect_id"], f"{label}: emit child dispatch binding")
            check(row["input"]["ordinal"] == row["ordinal"], f"{label}: emit child ordinal matches snapshot")
            check(row["input"]["listener_id"] == snap_item["listener_id"], f"{label}: emit child listener follows snapshot ordinal")
            check(row["input"]["contribution_id"] == snap_item["contribution_id"], f"{label}: emit child contribution follows snapshot")
            check(row["input"]["provider_fiber_id"] == snap_item["provider_fiber_id"], f"{label}: emit child provider fiber follows snapshot")
            check(row["input"]["provider_episode_id"] == snap_item["provider_episode_id"], f"{label}: emit child provider episode follows snapshot")
            check(int(row["input"]["provider_epoch"]) == int(snap_item["provider_epoch"]), f"{label}: emit child provider epoch follows snapshot")
            check(row["input"]["descriptor_digest"] == snap_item["descriptor_digest"], f"{label}: emit child descriptor digest follows snapshot")
            check(sorted(row["input"]) == [
                "acc", "contract", "contribution_id", "descriptor", "descriptor_digest", "dispatch_id", "event",
                "listener_id", "mode", "ordinal", "params", "provider_episode_id", "provider_epoch", "provider_fiber_id", "v",
            ], f"{label}: listener input exact keys")
            check(row["input"]["acc"] is None, f"{label}: emit acc is null")
            check(row["input"]["contract"]["contract_version"] == "host_v1", f"{label}: host contract frozen")
            check_effect_projection(row, f"{label} emit child")
        check_ready_effects(driven["parent"].response, [row["effect_id"] for row in children], label)
        check_global_event_projection(chain, label)
        print("[evidence] E01 emit generated=3 dispatch=succeeded children_ready=3")


def case_e02_parallel_complete() -> None:
    label = "E02"
    with fx.scratch_chain("events-e02") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e02.host-{i}", "parallel") for i in range(3)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch = dispatch_row(chain, driven["dispatch"]["effect_id"])
        check_snapshot_shape(dispatch, "parallel", label)
        check(dispatch["status"] == "ready", f"{label}: parallel dispatch waits for host terminal children")
        children = listener_children(chain, dispatch["effect_id"])
        check(len(children) == 3 and all(row["status"] == "ready" for row in children), f"{label}: parallel creates all children")
        check_ready_effects(driven["parent"].response, [row["effect_id"] for row in children], label)
        runtime = open_runtime(chain)
        responses: list[dict[str, Any]] = []
        try:
            for ordinal in (2, 0, 1):
                child = children[ordinal]
                response, _ = settle_host(chain, runtime.connection, child["effect_id"], "success", f"{label} ord{ordinal}", value={"ordinal": ordinal})
                responses.append(response)
                current = dispatch_row(chain, dispatch["effect_id"])
                if ordinal != 1:
                    check(current["status"] == "ready", f"{label}: parallel dispatch remains open before final terminal child")
                    check_ready_effects(response, [], f"{label} ord{ordinal}")
        finally:
            runtime.connection.close()
        final = dispatch_row(chain, dispatch["effect_id"])
        result = check_terminal_result(final, "parallel", label)
        check(result["joined"] == 3 and result["classification"] == "complete", f"{label}: parallel terminal accounting complete")
        check(result["called"] == [row["input"]["listener_id"] for row in children], f"{label}: parallel called snapshot order")
        check(result["acc"] == [{"ordinal": 0}, {"ordinal": 1}, {"ordinal": 2}], f"{label}: parallel success acc ordinal order")
        check(result["bailed"] is False, f"{label}: parallel bailed false")
        events = progress_events(chain, dispatch["effect_id"])
        check(len(events) == 3, f"{label}: one progress event per settlement")
        check_progress_sequence(events, label)
        check([row["payload"]["ordinal"] for row in events] == [2, 0, 1], f"{label}: progress reflects settlement commit order")
        check([row["payload"]["joined"] for row in events] == [1, 2, 3], f"{label}: progress joined counts every terminal child")
        check([row["payload"]["sealed"] for row in events] == [False, False, True], f"{label}: progress sealed edge exact")
        check_global_event_projection(chain, label)
        print("[evidence] E02 parallel out_of_order=2,0,1 joined=3 classification=complete")


def case_e03_parallel_partial() -> None:
    label = "E03"
    with fx.scratch_chain("events-e03") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e03.host-{i}", "parallel") for i in range(2)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        runtime = open_runtime(chain)
        try:
            settle_host(chain, runtime.connection, children[0]["effect_id"], "failure", f"{label} failure", error_code="e03_failure")
            settle_host(chain, runtime.connection, children[1]["effect_id"], "success", f"{label} success", value={"ok": True})
        finally:
            runtime.connection.close()
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "parallel", label)
        check(result["classification"] == "partial" and result["joined"] == 2, f"{label}: partial classification and joined")
        check(result["acc"][0] == {"error": {"code": "e03_failure"}}, f"{label}: failure projection preserves original error")
        check(result["acc"][1] == {"ok": True}, f"{label}: success projection is ordinal aligned")
        check(result["acc"][0] != {"ok": True}, f"{label}: failure is not aggregated as success")
        events = progress_events(chain, dispatch_id)
        check_progress_sequence(events, label)
        check(events[-1]["payload"]["sealed"] is True and events[-1]["payload"]["joined"] == 2, f"{label}: partial final progress")
        print("[evidence] E03 parallel failure+success joined=2 classification=partial")


def case_e04_parallel_unknown() -> None:
    label = "E04"
    with fx.scratch_chain("events-e04") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e04.host-{i}", "parallel") for i in range(2)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        runtime = open_runtime(chain)
        try:
            settle_host(chain, runtime.connection, children[0]["effect_id"], "unknown", f"{label} unknown")
            check(dispatch_row(chain, dispatch_id)["status"] == "ready", f"{label}: parallel unknown is terminal but does not complete join")
            check_unknown_debt(chain, children[0]["effect_id"], label)
            settle_host(chain, runtime.connection, children[1]["effect_id"], "success", f"{label} success", value={"ok": True})
        finally:
            runtime.connection.close()
        unknown_child = _one(chain.bootstrap, "SELECT * FROM v29_cordis.effects WHERE effect_id=%s::uuid", (children[0]["effect_id"],))
        check(unknown_child["status"] == "unknown", f"{label}: unknown child remains authoritative unknown")
        check(unknown_child["outcome"]["class"] == "unknown" and "result" not in unknown_child["outcome"]["body"],
              f"{label}: unknown child has no fabricated success result")
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "parallel", label)
        check(result["classification"] == "blocked_unknown" and result["joined"] == 2, f"{label}: unknown joins as terminal but blocks success")
        check(result["acc"][0] == {"error": None}, f"{label}: unknown projection is not success")
        check(result["acc"][1] == {"ok": True}, f"{label}: later success projection retained")
        events = progress_events(chain, dispatch_id)
        check(len(events) == 2, f"{label}: unknown settlement is projected exactly once")
        check(events[0]["payload"]["joined"] == 1 and events[0]["payload"]["sealed"] is False, f"{label}: unknown progress counts terminal child")
        check(events[1]["payload"]["joined"] == 2 and events[1]["payload"]["sealed"] is True, f"{label}: final unknown progress sealed")
        print("[evidence] E04 unknown_terminal=true child=unknown classification=blocked_unknown joined=2")


def case_e05_serial() -> None:
    label = "E05"
    with fx.scratch_chain("events-e05") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e05.host-{i}", "serial") for i in range(4)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        check(dispatch_row(chain, dispatch_id)["status"] == "ready", f"{label}: serial dispatch open")
        initial = listener_children(chain, dispatch_id)
        check(len(initial) == 1 and initial[0]["ordinal"] == 0 and initial[0]["status"] == "ready",
              f"{label}: serial materializes only the first host child")
        runtime = open_runtime(chain)
        try:
            response0, _ = settle_host(chain, runtime.connection, initial[0]["effect_id"], "success", f"{label} ord0", value={"step": 0})
            now = listener_children(chain, dispatch_id)
            check(len(now) == 2 and now[1]["ordinal"] == 1 and now[1]["status"] == "ready", f"{label}: ordinary success materializes ordinal 1")
            check_ready_effects(response0, [now[1]["effect_id"]], f"{label} ord0")
            response1, _ = settle_host(chain, runtime.connection, now[1]["effect_id"], "success", f"{label} ord1", value={"step": 1, "bail": True})
            now = listener_children(chain, dispatch_id)
            check(len(now) == 3 and now[2]["ordinal"] == 2 and now[2]["status"] == "ready",
                  f"{label}: serial ignores bail=true and still advances")
            check_ready_effects(response1, [now[2]["effect_id"]], f"{label} ord1")
            response2, _ = settle_host(chain, runtime.connection, now[2]["effect_id"], "failure", f"{label} ord2", error_code="e05_terminal_failure")
            check_ready_effects(response2, [], f"{label} ord2")
        finally:
            runtime.connection.close()
        final_children = listener_children(chain, dispatch_id)
        check(len(final_children) == 3, f"{label}: serial failure does not fabricate the planned fourth child")
        check(not any(int(row["ordinal"]) == 3 for row in final_children), f"{label}: no ordinal exists after failure")
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "serial", label)
        check(len(dispatch["input"]["listeners"]) == 4, f"{label}: serial snapshot retains the unmaterialized fourth listener")
        check(result["joined"] == 3 and result["classification"] == "partial", f"{label}: serial terminal accounting")
        check(result["acc"] == [{"step": 0}, {"step": 1, "bail": True}, {"error": {"code": "e05_terminal_failure"}}],
              f"{label}: serial projections include failure in ordinal order")
        check(result["bailed"] is False, f"{label}: serial bail flag ignored")
        events = progress_events(chain, dispatch_id)
        check(len(events) == 3, f"{label}: serial progress per committed settlement")
        check_progress_sequence(events, label)
        check([row["payload"]["ordinal"] for row in events] == [0, 1, 2], f"{label}: serial progress ordinal order")
        print("[evidence] E05 serial ordinary_success_advances=true bail_ignored=true joined=3")


def case_e06_bail() -> None:
    label = "E06"
    with fx.scratch_chain("events-e06") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e06.host-{i}", "bail") for i in range(3)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        check(len(children) == 1 and children[0]["ordinal"] == 0, f"{label}: bail materializes first child")
        runtime = open_runtime(chain)
        try:
            response0, _ = settle_host(chain, runtime.connection, children[0]["effect_id"], "success", f"{label} ord0", value={"step": 0})
            children = listener_children(chain, dispatch_id)
            check(len(children) == 2 and children[1]["ordinal"] == 1, f"{label}: bail=false ordinary success advances")
            check_ready_effects(response0, [children[1]["effect_id"]], f"{label} ord0")
            response1, _ = settle_host(chain, runtime.connection, children[1]["effect_id"], "success", f"{label} ord1", value={"bail": True, "winner": 1})
            check_ready_effects(response1, [], f"{label} ord1")
        finally:
            runtime.connection.close()
        final_children = listener_children(chain, dispatch_id)
        check(len(final_children) == 2, f"{label}: bail=true stops without materializing later child")
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "bail", label)
        check(result["classification"] == "complete" and result["joined"] == 2, f"{label}: bail terminal accounting")
        check(result["bailed"] is True, f"{label}: bailed projected true")
        check(result["acc"] == {"bail": True, "winner": 1}, f"{label}: first bail result returned")
        events = progress_events(chain, dispatch_id)
        check(len(events) == 2, f"{label}: bail progress rows")
        check(events[-1]["payload"]["bailed"] is True and events[-1]["payload"]["sealed"] is True, f"{label}: final bail progress")
        print("[evidence] E06 bail true_stops=true children=2 classification=complete")


def case_e07_waterfall() -> None:
    label = "E07"
    with fx.scratch_chain("events-e07a") as chain:
        owner = world(chain, label)
        listeners = [
            in_db_listener("e07.seed", "waterfall", {"type": "in_db", "op": "const", "value": []}),
            in_db_listener("e07.append-x", "waterfall", {"type": "in_db", "op": "append", "value": "x"}),
            in_db_listener("e07.append-y", "waterfall", {"type": "in_db", "op": "append", "value": "y"}),
        ]
        driven = install_and_activate(chain, owner, listeners, f"{label}-success")
        dispatch_id = driven["dispatch"]["effect_id"]
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "waterfall", f"{label} success")
        check(result["classification"] == "complete" and result["joined"] == 3, f"{label}: waterfall success terminal accounting")
        check(result["acc"] == ["x", "y"], f"{label}: waterfall final acc")
        children = listener_children(chain, dispatch_id)
        check(len(children) == 3 and all(row["status"] == "succeeded" for row in children), f"{label}: in_db waterfall children committed")
        params = dispatch["input"]["params"]
        check(children[0]["input"]["acc"] == params, f"{label}: first waterfall acc is activation params")
        check(children[1]["input"]["acc"] == [], f"{label}: second acc is first result")
        check(children[2]["input"]["acc"] == ["x"], f"{label}: third acc is chained result")
        for row in children:
            check("next" not in row["input"] and "call_stack" not in row["input"], f"{label}: no synchronous next call stack")
            check_effect_projection(row, f"{label} waterfall child")
    with fx.scratch_chain("events-e07b") as chain:
        owner = world(chain, label)
        listeners = [
            in_db_listener("e07f.seed", "waterfall", {"type": "in_db", "op": "const", "value": []}),
            in_db_listener("e07f.fail", "waterfall", {"type": "in_db", "op": "fail", "code": "wf_boom"}),
            in_db_listener("e07f.echo", "waterfall", {"type": "in_db", "op": "acc"}),
        ]
        driven = install_and_activate(chain, owner, listeners, f"{label}-failure")
        dispatch_id = driven["dispatch"]["effect_id"]
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "waterfall", f"{label} failure")
        check(result["classification"] == "partial" and result["joined"] == 3, f"{label}: waterfall failure passes through but is partial")
        children = listener_children(chain, dispatch_id)
        check(len(children) == 3, f"{label}: waterfall failure does not stop downstream listeners")
        check(children[1]["status"] == "failed", f"{label}: original failing listener is failed")
        check(children[1]["outcome"]["body"]["error"] == {"code": "wf_boom"}, f"{label}: original error preserved")
        check(children[2]["input"]["acc"] == {"error": {"code": "wf_boom"}}, f"{label}: failure forms original error input acc")
        check(children[2]["input"]["acc"] != [], f"{label}: error acc is not converted into a success acc")
        check(children[2]["outcome"]["body"]["result"]["value"] == {"error": {"code": "wf_boom"}},
              f"{label}: downstream acc observes original error object")
        check(sorted(children[2]["input"]) == sorted(children[0]["input"]), f"{label}: downstream input has no extra next/callstack keys")
    with fx.scratch_chain("events-e07c") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e07h.host-{i}", "waterfall") for i in range(3)]
        driven = install_and_activate(chain, owner, listeners, f"{label}-host")
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        check(len(children) == 1 and children[0]["ordinal"] == 0, f"{label}: host waterfall materializes only the first child")
        params = dispatch_row(chain, dispatch_id)["input"]["params"]
        check(children[0]["input"]["acc"] == params, f"{label}: host waterfall first acc is activation params")
        runtime = open_runtime(chain)
        try:
            response0, _ = settle_host(chain, runtime.connection, children[0]["effect_id"], "success", f"{label} host ord0", value=["host-x"])
            children = listener_children(chain, dispatch_id)
            check(len(children) == 2 and children[1]["ordinal"] == 1 and children[1]["status"] == "ready",
                  f"{label}: host waterfall success materializes ordinal one")
            check(children[1]["input"]["acc"] == ["host-x"], f"{label}: host waterfall success acc chained")
            check_ready_effects(response0, [children[1]["effect_id"]], f"{label} host ord0")
            response1, _ = settle_host(chain, runtime.connection, children[1]["effect_id"], "failure", f"{label} host ord1", error_code="wf_host_boom")
            children = listener_children(chain, dispatch_id)
            check(len(children) == 3 and children[2]["ordinal"] == 2 and children[2]["status"] == "ready",
                  f"{label}: host waterfall failure still materializes downstream error input")
            check(children[2]["input"]["acc"] == {"error": {"code": "wf_host_boom"}},
                  f"{label}: host waterfall failure forms original error input")
            check("next" not in children[2]["input"] and "call_stack" not in children[2]["input"],
                  f"{label}: host waterfall input has no synchronous next call stack")
            check_ready_effects(response1, [children[2]["effect_id"]], f"{label} host ord1")
            response2, _ = settle_host(chain, runtime.connection, children[2]["effect_id"], "success", f"{label} host ord2", value={"observed": "error-acc"})
            check_ready_effects(response2, [], f"{label} host ord2")
        finally:
            runtime.connection.close()
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "waterfall", f"{label} host")
        check(result["classification"] == "partial" and result["joined"] == 3, f"{label}: host waterfall terminal accounting")
        check(result["acc"] == {"observed": "error-acc"}, f"{label}: host waterfall final acc is downstream result")
        check(len(listener_children(chain, dispatch_id)) == 3, f"{label}: host waterfall creates no extra ordinal")
    print("[evidence] E07 waterfall acc_chain=true error_acc=true host_error_acc=true no_next_stack=true")


def case_e08_sequential_unknown() -> None:
    label = "E08"
    with fx.scratch_chain("events-e08") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e08.host-{i}", "serial") for i in range(2)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        check(len(children) == 1, f"{label}: serial unknown starts with only ordinal zero")
        runtime = open_runtime(chain)
        try:
            response, _ = settle_host(chain, runtime.connection, children[0]["effect_id"], "unknown", f"{label} unknown")
            check_ready_effects(response, [], f"{label} unknown")
        finally:
            runtime.connection.close()
        final_children = listener_children(chain, dispatch_id)
        check(len(final_children) == 1, f"{label}: unknown does not fabricate a not_sent successor")
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "serial", label)
        check(result["classification"] == "blocked_unknown" and result["joined"] == 1, f"{label}: unknown terminal accounting stops sequence")
        check(result["acc"] == [{"error": None}], f"{label}: serial unknown projection is not success")
        check_unknown_debt(chain, children[0]["effect_id"], label)
        events = progress_events(chain, dispatch_id)
        check(len(events) == 1 and events[0]["payload"]["sealed"] is True, f"{label}: unknown seals sequential dispatch exactly once")
        print("[evidence] E08 serial unknown sealed=true joined=1 fabricated_successor=false")


def case_e09_snapshot_order() -> None:
    label = "E09"
    with fx.scratch_chain("events-e09") as chain:
        owner = world(chain, label)
        first_listeners = [
            host_listener("e09.a-high-early", "parallel", priority=5),
            host_listener("e09.a-high-late", "parallel", priority=5),
            host_listener("e09.a-low", "parallel", priority=0),
        ]
        first = install_and_activate(chain, owner, first_listeners, f"{label}-a")
        second_listeners = [
            host_listener("e09.b-high", "parallel", priority=5),
            host_listener("e09.b-mid", "parallel", priority=1),
        ]
        second = install_and_activate(chain, owner, second_listeners, f"{label}-b")
        dispatch = dispatch_row(chain, second["dispatch"]["effect_id"])
        snap = check_snapshot_shape(dispatch, "parallel", label)
        check_snapshot_contribution_freeze(chain, snap, label)
        check(dispatch["input"]["params"]["fiber_id"] == second["fiber_id"], f"{label}: second activation dispatch selected")
        contribution_rows = _rows(
            chain.bootstrap,
            """
            SELECT contribution_id, fiber_id, episode_id, seq, descriptor
            FROM v29_cordis.contributions
            WHERE kind='listener' AND fiber_id IN (%s::uuid,%s::uuid)
            ORDER BY contribution_id
            """,
            (first["fiber_id"], second["fiber_id"]),
        )
        expected_rows = sorted(
            contribution_rows,
            key=lambda row: (
                -int(row["descriptor"]["priority"]), int(row["seq"]), row["fiber_id"], row["episode_id"], row["contribution_id"]
            ),
        )
        expected_ids = [row["descriptor"]["listener_id"] for row in expected_rows]
        check([item["listener_id"] for item in snap] == expected_ids,
              f"{label}: snapshot order is priority desc then seq/fiber/episode/contribution")
        snapshot_ids = [item["contribution_id"] for item in snap]
        check(snapshot_ids == [row["contribution_id"] for row in expected_rows], f"{label}: snapshot contribution ordering exact")
        first_ids = {item["contribution_id"] for item in dispatch_row(chain, first["dispatch"]["effect_id"])["input"]["listeners"]}
        second_ids = {item["contribution_id"] for item in snap}
        check(first_ids != second_ids and first_ids < second_ids, f"{label}: later activation adds newly active listener provider")
        print(f"[evidence] E09 snapshot_order={','.join(expected_ids)}")


def case_e10_snapshot_isolation() -> None:
    label = "E10"
    with fx.scratch_chain("events-e10") as chain:
        owner = world(chain, label)
        original = install_and_activate(chain, owner, [host_listener("e10.original", "parallel")], f"{label}-original")
        dispatch_id = original["dispatch"]["effect_id"]
        before = dispatch_row(chain, dispatch_id)
        before_input = before["input"]
        before_children = listener_children(chain, dispatch_id)
        check(len(before_input["listeners"]) == 1 and len(before_children) == 1, f"{label}: original dispatch has one frozen listener")
        later = install_and_activate(chain, owner, [host_listener("e10.new", "parallel")], f"{label}-new")
        after = dispatch_row(chain, dispatch_id)
        check(after["input"] == before_input and after["input_digest"] == before["input_digest"],
              f"{label}: existing dispatch snapshot is byte-for-byte stable")
        after_children = listener_children(chain, dispatch_id)
        check([row["effect_id"] for row in after_children] == [row["effect_id"] for row in before_children],
              f"{label}: later listener activation does not append to existing dispatch")
        check(after["input"]["listeners"][0]["listener_id"] == "e10.original", f"{label}: original snapshot unchanged")
        new_dispatch = dispatch_row(chain, later["dispatch"]["effect_id"])
        new_ids = [item["listener_id"] for item in new_dispatch["input"]["listeners"]]
        check("e10.new" in new_ids and "e10.original" in new_ids, f"{label}: newly active listener enters only later snapshots")
        print("[evidence] E10 snapshot_isolation=true existing_children=1 new_listener_absent=true")


def case_e11_replay() -> None:
    label = "E11"
    with fx.scratch_chain("events-e11") as chain:
        owner = world(chain, label)
        driven = install_and_activate(chain, owner, [host_listener("e11.host", "parallel")], label)
        dispatch_id = driven["dispatch"]["effect_id"]
        child = listener_children(chain, dispatch_id)[0]
        runtime = open_runtime(chain)
        try:
            _, envelope = settle_host(chain, runtime.connection, child["effect_id"], "success", label, value={"once": True})

            def replay() -> dict[str, Any]:
                _, response, _ = fx.advance(runtime.connection, child["effect_id"], envelope, label=f"{label} replay")
                check(response.get("disposition") == "replay" and response.get("error") is None,
                      f"{label}: exact settlement replay is recognized")
                check(response.get("emitted") == [] and response.get("ready_effects") == [],
                      f"{label}: replay emits no successor or host readiness")
                return response

            replayed = fx.assert_zero_write(chain.bootstrap, replay, label=f"{label} settlement replay")
            check(replayed["effect_id"] == child["effect_id"], f"{label}: replay effect id exact")
        finally:
            runtime.connection.close()
        check(len(listener_children(chain, dispatch_id)) == 1, f"{label}: replay creates no duplicate child")
        check(len(progress_events(chain, dispatch_id)) == 1, f"{label}: replay creates no duplicate progress event")
        print("[evidence] E11 replay zero_write=true duplicate_progress=false")


def _mutate_bootstrap(connection: Any, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
    connection.rollback()
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
        for statement, params in statements:
            cursor.execute(statement, params)
    connection.commit()


def case_e12_terminal_variants() -> None:
    label = "E12"
    with fx.scratch_chain("events-e12") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e12.host-{i}", "parallel") for i in range(3)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        check(len(children) == 3, f"{label}: parallel historical fixture starts with three children")
        _mutate_bootstrap(chain.bootstrap, [
            ("UPDATE v29_cordis.effects SET status='not_sent', settled_at=clock_timestamp()"
             " WHERE effect_id=%s::uuid AND status='ready'", (children[0]["effect_id"],)),
            ("UPDATE v29_cordis.effects SET status='cancelled', settled_at=clock_timestamp()"
             " WHERE effect_id=%s::uuid AND status='ready'", (children[1]["effect_id"],)),
        ])
        marked = listener_children(chain, dispatch_id)
        check(marked[0]["status"] == "not_sent" and marked[0]["outcome"] is None,
              f"{label}: explicitly labelled historical not_sent fixture")
        check(marked[1]["status"] == "cancelled" and marked[1]["outcome"] is None,
              f"{label}: explicitly labelled historical cancelled fixture")
        runtime = open_runtime(chain)
        try:
            settle_host(chain, runtime.connection, marked[2]["effect_id"], "success", f"{label} survivor", value={"survived": True})
        finally:
            runtime.connection.close()
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "parallel", label)
        check(result["joined"] == 3, f"{label}: not_sent and cancelled count as terminal children")
        check(result["classification"] == "partial", f"{label}: terminal variants are failures, never successes")
        check(result["acc"] == [{"error": None}, {"error": None}, {"survived": True}],
              f"{label}: terminal variants have non-success projections")
        final = listener_children(chain, dispatch_id)
        check(final[0]["status"] == "not_sent" and final[1]["status"] == "cancelled" and final[2]["status"] == "succeeded",
              f"{label}: terminal variant rows remain authoritative")
        print("[evidence] E12 historical_fixture=true not_sent_terminal=true cancelled_terminal=true classification=partial")


def drive_budget_rejection(chain: fx.ScratchChain, fiber_id: str, label: str) -> fx.CommandResult:
    conn = chain.login_connection
    obs = chain.bootstrap
    first = fx.reconcile(conn, fiber_id, "on", 0, label=f"{label} on")
    parent = first
    for _ in range(96):
        row = fx._continuation_row(obs, parent.effect_id, 0)
        check(row is not None, f"{label}: continuation before budget failure exists")
        check(row["kind"] == "command_reconcile", f"{label}: budget failure occurs in reconcile path")
        continuation = fx.advance_child(parent, conn, obs)

        def apply_once() -> fx.CommandResult:
            return fx.apply_child(conn, continuation, label=f"{label} budget continuation")

        before = fx.snapshot(obs)
        result = apply_once()
        if result.response.get("error") is not None:
            after = fx.snapshot(obs)
            diff = fx.snapshot_diff(before, after)
            check(not diff, f"{label}: budget rejection is zero-write, changed {sorted(diff)}")
            check(result.response.get("disposition") is None or result.response.get("disposition") == "error",
                  f"{label}: budget rejection is not committed")
            check(result.response["error"]["code"] == "invalid_outcome", f"{label}: budget error code")
            check(result.response["error"].get("detail", {}).get("reason") == "budget", f"{label}: budget exact reason")
            return result
        check(result.response.get("disposition") == "committed", f"{label}: pre-budget continuation committed")
        parent = result
    raise AssertionError(f"{label}: activation did not hit listener budget")


def check_no_activation_effects(chain: fx.ScratchChain, fiber_id: str, label: str) -> None:
    obs = chain.bootstrap
    check(not _rows(obs, "SELECT * FROM v29_cordis.effects WHERE kind='dispatch' AND input->'params'->>'fiber_id'=%s", (fiber_id,)),
          f"{label}: no partial dispatch row persisted")
    check(not _rows(obs, "SELECT * FROM v29_cordis.effects WHERE kind='listener_call' AND input->'params'->>'fiber_id'=%s", (fiber_id,)),
          f"{label}: no partial listener child persisted")


def case_e13_budget_zero_write() -> None:
    label = "E13"
    with fx.scratch_chain("events-e13") as chain:
        owner = world(chain, label)
        created_listeners = [host_listener(f"e13.created-{i}", "emit") for i in range(16)]
        created_install = fx.install_owned(
            chain.login_connection, chain.bootstrap, owner, listeners=created_listeners, label=f"{label} created-limit install"
        )
        created_fiber = created_install.payload["fiber_id"]
        drive_budget_rejection(chain, created_fiber, f"{label}-created")
        check_no_activation_effects(chain, created_fiber, f"{label}-created")

        first_listeners = [host_listener(f"e13.aggregate-a-{i}", "emit") for i in range(9)]
        first = install_and_activate(chain, owner, first_listeners, f"{label}-aggregate-a")
        first_dispatch = dispatch_row(chain, first["dispatch"]["effect_id"])
        check(len(first_dispatch["input"]["listeners"]) == 9 and first_dispatch["status"] == "succeeded",
              f"{label}: nine-listener emit activation commits below the budget")
        second_listeners = [host_listener(f"e13.aggregate-b-{i}", "emit") for i in range(8)]
        second_install = fx.install_owned(
            chain.login_connection, chain.bootstrap, owner, listeners=second_listeners, label=f"{label} aggregate install"
        )
        second_fiber = second_install.payload["fiber_id"]
        drive_budget_rejection(chain, second_fiber, f"{label}-aggregate")
        check_no_activation_effects(chain, second_fiber, f"{label}-aggregate")
        print("[evidence] E13 created_budget=16 aggregate_listener_budget=17 reject=invalid_outcome/budget zero_write=true")


def case_e14_projection_ordering() -> None:
    label = "E14"
    with fx.scratch_chain("events-e14") as chain:
        owner = world(chain, label)
        listeners = [host_listener(f"e14.host-{i}", "parallel") for i in range(2)]
        driven = install_and_activate(chain, owner, listeners, label)
        dispatch_id = driven["dispatch"]["effect_id"]
        children = listener_children(chain, dispatch_id)
        check(len(children) == 2, f"{label}: two parallel host children exist")
        runtime = open_runtime(chain)
        first_connection = None
        second_connection = None
        release_first = threading.Event()
        first_ready = threading.Event()
        first_output: dict[str, Any] = {}
        first_box = None
        second_box = None
        try:
            token0 = claim_host(runtime.connection, children[0]["effect_id"], f"{label} ordinal0")
            check_claimed_row(chain, children[0]["effect_id"], token0, f"{label} ordinal0")
            token1 = claim_host(runtime.connection, children[1]["effect_id"], f"{label} ordinal1")
            check_claimed_row(chain, children[1]["effect_id"], token1, f"{label} ordinal1")
            first_envelope = fx.success(
                {"kind": "listener_call", "result": {"value": {"race": "ordinal-1-first"}}},
                token1,
            )
            second_envelope = fx.success(
                {"kind": "listener_call", "result": {"value": {"race": "ordinal-0-second"}}},
                token0,
            )
            first_connection = chain.cluster.connect(login=runtime.login)
            second_connection = chain.cluster.connect(login=runtime.login)
            configure_connection(first_connection, f"{label} first")
            configure_connection(second_connection, f"{label} second")
            first_pid = backend_pid(first_connection)
            second_pid = backend_pid(second_connection)
            stats = allocator_stats(chain)
            expected_n = int(stats["next_global_seq"])
            check(int(stats["max_global_seq"]) + 1 == expected_n, f"{label}: allocator precondition contiguous")

            def run_first() -> tuple[bytes, dict[str, Any], bytes]:
                try:
                    result = fx.advance(
                        first_connection,
                        children[1]["effect_id"],
                        first_envelope,
                        commit=False,
                        label=f"{label} first settlement",
                    )
                    first_output["result"] = result
                    first_ready.set()
                    if not release_first.wait(15.0):
                        raise TimeoutError(f"{label}: first settlement release was not set")
                    first_connection.commit()
                    return result
                except BaseException:
                    first_ready.set()
                    raise

            first_box = start_writer(f"{label}-first", run_first)
            check(first_ready.wait(15.0), f"{label}: first settlement returned from advance")
            if "result" not in first_output:
                finish_writer(first_box, f"{label} first startup")
                raise AssertionError(f"{label}: first settlement produced no result")
            first_result = first_output["result"]
            first_response = first_result[1]
            check(first_response.get("disposition") == "committed" and first_response.get("error") is None,
                  f"{label}: first uncommitted settlement response committed")

            second_box = start_writer(
                f"{label}-second",
                lambda: fx.advance(
                    second_connection,
                    children[0]["effect_id"],
                    second_envelope,
                    commit=True,
                    label=f"{label} second settlement",
                ),
            )
            wait_for_advisory_block(chain.bootstrap, second_pid, first_pid, f"{label}: second writer")
            observed = _one(
                chain.bootstrap,
                """
                SELECT (SELECT next_global_seq FROM v29_cordis.event_allocator WHERE singleton=true) AS next_global_seq,
                       (SELECT max(global_seq) FROM v29_cordis.events) AS visible_max,
                       (SELECT count(*) FROM v29_cordis.events WHERE effect_id=%s::uuid) AS uncommitted_event_visible
                """,
                (children[1]["effect_id"],),
            )
            check(observed is not None, f"{label}: observer row exists")
            check(int(observed["next_global_seq"]) == expected_n, f"{label}: uncommitted allocator increment invisible")
            check(int(observed["visible_max"]) == expected_n - 1, f"{label}: uncommitted low event not visible")
            check(int(observed["uncommitted_event_visible"]) == 0, f"{label}: uncommitted settlement event invisible")
            allocator_nowait_probe(chain, f"{label}: allocator row locked")

            release_first.set()
            completed_first = finish_writer(first_box, f"{label} first completion")
            check(completed_first == first_result, f"{label}: first result stable across commit")
            second_result = finish_writer(second_box, f"{label} second completion")
            second_box = None
            first_box = None
            second_response = second_result[1]
            check(second_response.get("disposition") == "committed" and second_response.get("error") is None,
                  f"{label}: second settlement committed")
        finally:
            release_first.set()
            for box in (first_box, second_box):
                if box is not None:
                    box["thread"].join(10.0)
            for connection in (first_connection, second_connection):
                if connection is not None:
                    connection.close()
            runtime.connection.close()

        events = progress_events(chain, dispatch_id)
        check(len(events) == 2, f"{label}: exactly two raced settlement events")
        check_progress_sequence(events, label)
        first_event, second_event = events
        check(int(first_event["global_seq"]) == expected_n, f"{label}: lock-first writer allocated N")
        check(int(second_event["global_seq"]) == expected_n + 1, f"{label}: lock-second writer allocated N+1")
        check(first_event["effect_id"] == children[1]["effect_id"] and first_event["payload"]["ordinal"] == 1,
              f"{label}: first lock/commit event is ordinal one")
        check(second_event["effect_id"] == children[0]["effect_id"] and second_event["payload"]["ordinal"] == 0,
              f"{label}: second lock/commit event is ordinal zero")
        check([int(row["entity_seq"]) for row in events] == [1, 2], f"{label}: same-entity sequence follows commit order")
        dispatch = dispatch_row(chain, dispatch_id)
        result = check_terminal_result(dispatch, "parallel", label)
        check(result["acc"] == [{"race": "ordinal-0-second"}, {"race": "ordinal-1-first"}],
              f"{label}: aggregate remains snapshot ordinal order despite reverse commit order")
        stats_after = allocator_stats(chain)
        check(int(stats_after["next_global_seq"]) == expected_n + 2, f"{label}: allocator advanced exactly twice")
        check(int(stats_after["event_count"]) == int(stats_after["max_global_seq"]), f"{label}: committed sequence has no hole")
        check_global_event_projection(chain, label)
        print("[evidence] E14 lock_order=commit_order=allocation_order ordinal_commit=1,0 entity_seq=1,2")


def live() -> None:
    case_e01_emit()
    case_e02_parallel_complete()
    case_e03_parallel_partial()
    case_e04_parallel_unknown()
    case_e05_serial()
    case_e06_bail()
    case_e07_waterfall()
    case_e08_sequential_unknown()
    case_e09_snapshot_order()
    case_e10_snapshot_isolation()
    case_e11_replay()
    case_e12_terminal_variants()
    case_e13_budget_zero_write()
    case_e14_projection_ordering()
    # Informative, not a terminal claim: the gate contract requires exactly one
    # `[passed]` line, which main() prints with the case count.
    print("[axes] v29 g2 b5 events E01-E14 covered")


def main() -> int:
    global CASES
    CASES = 0
    try:
        import v29.migrations as migrations  # noqa: F401
        try:
            live()
        except migrations.PostgreSQLUnavailable:
            print("[not_run] v29 g2 b5 events; reason=postgresql_unavailable; vectors_pass=0")
            return 2
    except (AssertionError, ValueError, TypeError, KeyError) as exc:
        import traceback

        traceback.print_exc()
        print(f"[failed] v29 g2 b5 events cases={CASES}; error={exc}")
        return 1
    print(f"[passed] v29 g2 b5 events; cases={CASES}; vectors_pass=0")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
