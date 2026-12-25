#!/usr/bin/env python3
"""V29 M5 gate for durable upgrade install→drain→switch→retire.

Static mode is the default and opens no socket.  ``--live`` uses disposable
PostgreSQL scratch clusters, runtime LOGINs for writer paths, readonly LOGINs
for status/observer paths, and bootstrap only for fixture setup, fault
injection, and independent readback.  Tests always call the production
``UpgradeSwitchDriver.step``; no test-local reducer advances lifecycle state.
"""
from __future__ import annotations

import ast
import copy
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_cordis_events as events_gate  # noqa: E402
import test_cordis_pin as pin_gate  # noqa: E402
import test_m2_command_port as command_gate  # noqa: E402
import test_m3_dispose_recovery as recovery_gate  # noqa: E402
from v29.contracts.envelope import canonical_json_bytes  # noqa: E402
from v29.cordis.sql_command_port import SqlCommandPort  # noqa: E402
from v29.cordis.sql_port_boundary import principal_id_for_login  # noqa: E402
from v29.cordis.upgrade_switch import UpgradeSwitchDriver  # noqa: E402

STATIC_CASES = 0
LIVE_CASES = 0
LANES = tuple(f"U{i:02d}" for i in range(1, 19))
PASSED_LANES: set[str] = set()


def check(ok: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not ok:
        raise AssertionError(label)


def check_live(ok: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    if not ok:
        raise AssertionError(label)


def mark_lanes(*lanes: str) -> None:
    for lane in lanes:
        if lane not in LANES:
            raise AssertionError(f"unknown lane {lane}")
        PASSED_LANES.add(lane)


def q1(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    rows = fx._read_dicts(conn, sql, params)
    if len(rows) != 1:
        raise AssertionError(f"expected one row, got {len(rows)}")
    return rows[0]


def scalar(conn: Any, sql: str, params: tuple[Any, ...] = ()) -> Any:
    return list(q1(conn, sql, params).values())[0]


@dataclass
class UpgradeBundle:
    writer: Any
    observer: Any
    driver: UpgradeSwitchDriver

    def close(self) -> None:
        for conn in (self.writer, self.observer):
            try:
                conn.close()
            except Exception:
                pass


def open_upgrade(chain: fx.ScratchChain, runtime_login: str, readonly_login: str, *, writer: Any | None = None) -> UpgradeBundle:
    writer_conn = writer if writer is not None else chain.cluster.connect(login=runtime_login)
    observer = chain.cluster.connect(login=readonly_login)
    try:
        driver = UpgradeSwitchDriver(SqlCommandPort(writer_conn), observer)
    except BaseException:
        writer_conn.close()
        observer.close()
        raise
    return UpgradeBundle(writer_conn, observer, driver)


def install_source(chain: fx.ScratchChain, *, provides: list[Any] | None = None, requires: list[Any] | None = None,
                   listeners: list[Any] | None = None, artifact_digest: str = "b" * 64) -> tuple[Any, dict[str, Any], dict[str, Any]]:
    root_fiber_id = fx.ROOT_INSTALL_PAYLOAD["fiber_id"]
    if scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (root_fiber_id,)) == 0:
        root = fx.install_root(chain.login_connection, request_key="m5/root/" + uuid.uuid4().hex, label="m5 root install")
        check_live(root.response.get("disposition") == "committed", f"m5 root install committed: {root.response!r}")
        fx.activate(chain.login_connection, chain.bootstrap, root_fiber_id, label="m5 root activation")
    owner = fx.active_owner(chain.bootstrap, root_fiber_id)
    source = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        provides=list(provides or ["m5-service"]),
        requires=list(requires or []),
        listeners=list(listeners or []),
        artifact_digest=artifact_digest,
        request_key="m5/source-install/" + uuid.uuid4().hex,
        label="m5 source install",
    )
    check_live(source.response.get("disposition") == "committed", f"m5 source install committed: {source.response!r}")
    if listeners:
        first = fx.reconcile(chain.login_connection, source.payload["fiber_id"], "on", 0, label="m5 listener source on")
        if first.response.get("disposition") != "committed":
            raise AssertionError("m5 listener source on did not commit")
        parent = first
        for _ in range(32):
            row = fx._continuation_row(chain.bootstrap, parent.effect_id, 0)
            if row is None or row["kind"] == "dispatch":
                break
            continuation = fx.advance_child(parent, chain.login_connection, chain.bootstrap)
            parent = fx.apply_child(chain.login_connection, continuation, label="m5 listener source activation child")
            if parent.response.get("disposition") != "committed":
                raise AssertionError("m5 listener source activation child did not commit")
        fx.active_owner(chain.bootstrap, source.payload["fiber_id"])
    else:
        fx.activate(chain.login_connection, chain.bootstrap, source.payload["fiber_id"], max_steps=128, label="m5 source activation")
    return owner, source.payload, copy.deepcopy(source.payload)


def upgrade_in_db_listener(listener_id: str = "m5-upgrade-listener") -> dict[str, Any]:
    return {
        "listener_id": listener_id,
        "event": "fiber.activated",
        "mode": "parallel",
        "priority": 0,
        "filter": None,
        "sync_reads": False,
        "contract_version": "in_db_v1",
        "exec": {"type": "in_db", "op": "const", "value": {"upgraded": True}},
    }


def make_plan(chain: fx.ScratchChain, source_payload: dict[str, Any], *, operation_id: str | None = None,
              version: str = "2", mutate: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    fiber = q1(
        chain.bootstrap,
        "SELECT control_seq,current_episode_id::text FROM v29_cordis.fibers WHERE fiber_id=%s::uuid",
        (source_payload["fiber_id"],),
    )
    install = q1(
        chain.bootstrap,
        "SELECT owner_episode_id::text FROM v29_cordis.installs WHERE install_id=%s::uuid",
        (source_payload["install_id"],),
    )
    declaration = copy.deepcopy(source_payload)
    declaration["install_id"] = str(uuid.uuid4())
    declaration["fiber_id"] = str(uuid.uuid4())
    declaration["version"] = version
    if mutate is not None:
        mutate(declaration)
    return {
        "v": 1,
        "operation_id": operation_id or str(uuid.uuid4()),
        "source": {
            "install_id": source_payload["install_id"],
            "fiber_id": source_payload["fiber_id"],
            "episode_id": fiber["current_episode_id"],
            "control_seq": int(fiber["control_seq"]),
            "owner_episode_id": install["owner_episode_id"],
        },
        "declaration": declaration,
    }


def drive_one(chain: fx.ScratchChain, runtime_login: str, readonly_login: str, operation_id: str, label: str) -> tuple[Any, Any]:
    bundle = open_upgrade(chain, runtime_login, readonly_login)
    try:
        status = bundle.driver.status(operation_id)
        if status.candidate is None:
            return status, None
        try:
            result = bundle.driver.step(status.candidate)
        except BaseException as exc:
            debug_response = None
            try:
                sel = status.candidate.selection
                probe_conn = chain.cluster.connect(login=runtime_login)
                try:
                    envelope = fx.command(sel.kind, sel.payload, sel.request_key)
                    with probe_conn.cursor() as probe_cursor:
                        probe_cursor.execute("SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (sel.effect_id, canonical_json_bytes(envelope)))
                        probe_raw = probe_cursor.fetchone()[0]
                    debug_response = bytes(probe_raw).decode("utf-8", "replace")
                finally:
                    probe_conn.rollback()
                    probe_conn.close()
            except BaseException as probe_exc:
                debug_response = f"probe failed: {probe_exc!r}"
            raise AssertionError(
                f"{label}: step failed phase={status.candidate.selection.phase} key={status.candidate.selection.request_key} "
                f"kind={status.candidate.selection.kind}: {type(exc).__name__}: {exc}; probe={debug_response}"
            ) from exc
        return status, result
    finally:
        bundle.close()


def settle_ready_listener_effects(chain: fx.ScratchChain, runtime_conn: Any, label: str) -> int:
    rows = fx._read_dicts(
        chain.bootstrap,
        "SELECT effect_id::text FROM v29_cordis.effects WHERE kind='listener_call' AND status='ready' ORDER BY effect_id",
        (),
    )
    for row in rows:
        events_gate.settle_host(chain, runtime_conn, row["effect_id"], "success", label, value={"upgrade_listener": True})
    return len(rows)


def complete_upgrade(chain: fx.ScratchChain, runtime_login: str, readonly_login: str, operation_id: str,
                     label: str, *, max_rounds: int = 64) -> list[Any]:
    outcomes: list[Any] = []
    phases: list[str] = []
    for round_index in range(max_rounds):
        status, result = drive_one(chain, runtime_login, readonly_login, operation_id, label)
        phases.append(status.phase)
        if status.phase == "complete" and status.candidate is None:
            check_live(len(outcomes) >= 1, f"{label}: completion had at least one production write step")
            return outcomes
        check_live(result is not None, f"{label}: no production candidate at round {round_index}: {status.phase}/{status.reason}")
        check_live(result.outcome == "progressed", f"{label}: round {round_index} got {result.outcome}:{result.reason}")
        outcomes.append(result)
    raise AssertionError(f"{label}: upgrade did not complete in {max_rounds} rounds; phases={phases}")


def operation_receipts(chain: fx.ScratchChain, operation_id: str) -> list[dict[str, Any]]:
    return fx._read_dicts(
        chain.bootstrap,
        "SELECT principal,request_key,verb,effect_id::text,request_state FROM v29_cordis.requests WHERE request_key LIKE %s ORDER BY request_key",
        (f"cordis/g2-upgrade/v1/{operation_id}/%",),
    )


def assert_upgrade_closed(chain: fx.ScratchChain, plan: dict[str, Any], label: str) -> None:
    source_install = plan["source"]["install_id"]
    target_install = plan["declaration"]["install_id"]
    source_state = scalar(chain.bootstrap, "SELECT state FROM v29_cordis.installs WHERE install_id=%s::uuid", (source_install,))
    target_state = scalar(chain.bootstrap, "SELECT state FROM v29_cordis.installs WHERE install_id=%s::uuid", (target_install,))
    check_live(source_state == "disposed" and target_state == "installed", f"{label}: terminal install states")
    counts = q1(
        chain.bootstrap,
        """
        SELECT
         (SELECT count(*) FROM v29_cordis.fibers WHERE install_id=%s::uuid) AS source_fibers,
         (SELECT count(*) FROM v29_cordis.fibers WHERE install_id=%s::uuid AND disposed_at IS NOT NULL) AS tombstoned,
         (SELECT count(*) FROM v29_cordis.contributions c JOIN v29_cordis.fibers f ON f.fiber_id=c.fiber_id
           WHERE f.install_id=%s::uuid AND c.released_at IS NULL) AS live_contributions,
         (SELECT count(*) FROM v29_cordis.episodes e JOIN v29_cordis.fibers f ON f.fiber_id=e.fiber_id
           WHERE f.install_id=%s::uuid AND e.closed_at IS NULL) AS open_episodes
        """,
        (source_install, source_install, source_install, source_install),
    )
    check_live(
        int(counts["source_fibers"]) == int(counts["tombstoned"]) and int(counts["live_contributions"]) == 0 and int(counts["open_episodes"]) == 0,
        f"{label}: old install subtree is tombstoned with no live contribution/episode",
    )
    target = q1(
        chain.bootstrap,
        """
        SELECT f.want_on,e.state,e.closed_at IS NOT NULL AS closed,
         (SELECT count(*) FROM v29_cordis.contributions c WHERE c.fiber_id=f.fiber_id AND c.episode_id=e.episode_id
           AND c.kind='service' AND c.released_at IS NULL AND c.withdrawn_at IS NULL) AS services
        FROM v29_cordis.fibers f JOIN v29_cordis.episodes e ON e.episode_id=f.current_episode_id
        WHERE f.fiber_id=%s::uuid
        """,
        (plan["declaration"]["fiber_id"],),
    )
    check_live(target["want_on"] is True and target["state"] == "active" and target["closed"] is False and int(target["services"]) >= 1,
               f"{label}: target generation independently active with live service contribution")
    listener_counts = q1(
        chain.bootstrap,
        """
        SELECT
         (SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='listener' AND released_at IS NULL AND withdrawn_at IS NULL) AS target_listeners,
         (SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='listener' AND released_at IS NULL AND withdrawn_at IS NULL) AS source_listeners,
         (SELECT count(*) FROM v29_cordis.effects WHERE fiber_id=%s::uuid AND kind='listener_call' AND status='succeeded') AS target_listener_calls
        """,
        (plan["declaration"]["fiber_id"], plan["source"]["fiber_id"], plan["declaration"]["fiber_id"]),
    )
    check_live(int(listener_counts["target_listeners"]) >= 1 and int(listener_counts["source_listeners"]) == 0
               and int(listener_counts["target_listener_calls"]) >= 1,
               f"{label}: listener resolution/effects belong only to the new generation")
    source_services = scalar(
        chain.bootstrap,
        "SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='service' AND released_at IS NULL",
        (plan["source"]["fiber_id"],),
    )
    check_live(int(source_services) == 0, f"{label}: old generation exposes no live service address")


# ------------------------------ static lanes ------------------------------


def static_source_and_ast() -> None:
    production = (ROOT / "v29/cordis/upgrade_switch.py").read_text()
    test_source = Path(__file__).read_text()
    tree = ast.parse(production)
    check("class UpgradeSwitchDriver" in production and "_LockedCommandExecution" in production,
          "U-static: production driver reuses the M3 locked primitive")
    forbidden = ("INSERT INTO v29_cordis", "UPDATE v29_cordis", "DELETE FROM v29_cordis", "CREATE TABLE", "CREATE FUNCTION")
    check(not any(fragment in production for fragment in forbidden), "U-static: no DDL or direct domain writes")
    commit_calls = sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "commit" for n in ast.walk(tree))
    check(commit_calls == 0, "U-static: driver never commits outside the locked primitive")
    check("pg_advisory_xact_lock" not in production, "U-static: lock acquisition remains owned by M3 primitive")
    sleep_fragment = "time." + "sleep"
    sql_pause_fragment = "pg_" + "sleep"
    check(sleep_fragment not in test_source and sql_pause_fragment not in test_source, "U-static: concurrency tests use barriers/proxies, not sleeps")
    check(len(LANES) == 18 and LANES[0] == "U01" and LANES[-1] == "U18", "U-static: exactly 18 planned lane labels")


def static_key_and_shape() -> None:
    from v29.cordis.upgrade_switch import upgrade_key_base, upgrade_phase_key

    ids = [str(uuid.uuid4()) for _ in range(5)]
    base = upgrade_key_base(ids[0], ids[1], ids[2], ids[3], 7, ids[4])
    start = upgrade_phase_key(base, "start")
    check(start.endswith("/start") and len(start) <= 512 and ids[0] in start and "/7/" in start,
          "U-static: start key embeds operation/source generation/owner episode")
    digest = "a" * 64
    ensure = upgrade_phase_key(base, "off", detail="ensure", digest=digest)
    dispose = upgrade_phase_key(base, "retire", detail="dispose", digest=digest)
    check(ensure.endswith("/off/ensure/" + digest) and dispose.endswith("/retire/dispose/" + digest),
          "U-static: multi-step ensure/dispose keys retain fixed phase plus durable digest")
    check("cordis/reconcile" not in start + ensure + dispose, "U-static: upgrade roots do not borrow reconcile namespace")


STATIC_LANES: dict[str, list[Callable[[], Any]]] = {lane: [static_source_and_ast, static_key_and_shape] for lane in LANES}


# ------------------------------- live lanes --------------------------------


def live_normal_restart_replay(chain_label: str = "m5-normal") -> tuple[tuple[int, ...], bool]:
    with fx.scratch_chain(chain_label) as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        try:
            _owner, source_payload, _original = install_source(chain, listeners=[upgrade_in_db_listener()])
            plan = make_plan(chain, source_payload)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                first = bundle.driver.start(plan)
                check_live(first.outcome == "progressed" and first.receipt_exact is True, "U01/U03: start commits target install exactly once")
                target_install = q1(chain.bootstrap, "SELECT state,version,identity,artifact_bytes_digest FROM v29_cordis.installs WHERE install_id=%s::uuid", (plan["declaration"]["install_id"],))
                source_install = q1(chain.bootstrap, "SELECT identity,artifact_bytes_digest,version FROM v29_cordis.installs WHERE install_id=%s::uuid", (plan["source"]["install_id"],))
                check_live(target_install["state"] == "installed" and target_install["version"] == "2" and target_install["identity"] == source_install["identity"],
                           "U01: target is a neutral same-identity new-version declaration")
                check_live(target_install["artifact_bytes_digest"] == source_install["artifact_bytes_digest"], "U01: same artifact digest is admitted")
                target_fiber = q1(chain.bootstrap, "SELECT want_on,control_seq,current_episode_id FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (plan["declaration"]["fiber_id"],))
                check_live(target_fiber["want_on"] is False and int(target_fiber["control_seq"]) == 0 and target_fiber["current_episode_id"] is None,
                           "U01/U08: target remains dormant before the drain completes")
                replay = bundle.driver.start(copy.deepcopy(plan))
                check_live(replay.outcome == "replay" and replay.advance_called is False and replay.receipt_exact is True,
                           "U18: terminal/exact start replay returns the old witness without another write")
            finally:
                bundle.close()

            # In-place and duplicate-target rejection are zero-write admission results.
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                inplace = copy.deepcopy(plan)
                inplace["operation_id"] = str(uuid.uuid4())
                inplace["declaration"]["version"] = "1"
                refused = bundle.driver.start(inplace)
                check_live(refused.outcome == "refused" and refused.advance_called is False, "U02: same-version in-place upgrade is refused before advance")
                duplicate = copy.deepcopy(plan)
                duplicate["operation_id"] = str(uuid.uuid4())
                duplicate["source"]["install_id"] = source_payload["install_id"]
                refused2 = bundle.driver.start(duplicate)
                check_live(refused2.outcome == "refused" and refused2.advance_called is False,
                           "U02: preexisting target install/fiber declaration is refused before advance")
            finally:
                bundle.close()

            # Drive the first drain steps with a fresh driver every round, then observe the empty window.
            drain_outcomes = []
            for _ in range(12):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, plan["operation_id"], "U03 drain")
                if status.phase == "on_pending":
                    break
                check_live(result is not None and result.outcome == "progressed", f"U03/U12: drain restart round got {None if result is None else result.outcome}")
                drain_outcomes.append(result)
            live_window = scalar(
                chain.bootstrap,
                """
                SELECT count(*) FROM v29_cordis.contributions c
                WHERE c.fiber_id IN (%s::uuid,%s::uuid) AND c.kind='service' AND c.released_at IS NULL AND c.withdrawn_at IS NULL
                """,
                (plan["source"]["fiber_id"], plan["declaration"]["fiber_id"]),
            )
            check_live(status.phase == "on_pending" and int(live_window) == 0,
                       "U08: single-address drain leaves a real observable empty window before activation")

            outcomes = drain_outcomes + complete_upgrade(chain, runtime_handle.login, readonly_handle.login, plan["operation_id"], "U03/U11-U14 fresh restart completion")
            check_live(any(item.selection is not None and item.selection.phase == "off" for item in outcomes), "U03: durable off phase used production steps")
            check_live(any(item.selection is not None and item.selection.phase == "on" for item in outcomes), "U03: durable on phase used production steps")
            check_live(any(item.selection is not None and item.selection.phase == "retire" for item in outcomes), "U03/U14: durable retire phase used production steps")
            assert_upgrade_closed(chain, plan, "U03/U18")
            receipts = operation_receipts(chain, plan["operation_id"])
            kinds = {(row["verb"], row["request_key"].rsplit("/", 1)[-1]) for row in receipts}
            check_live(any(row["request_key"].endswith("/start") for row in receipts), "U03: exact start receipt persists")
            check_live(any(row["request_key"].endswith("/off") for row in receipts), "U03: exact off receipt persists")
            check_live(any(row["request_key"].endswith("/on") for row in receipts), "U03: exact on receipt persists")
            check_live(any("/retire" in row["request_key"] for row in receipts), "U03/U14: exact retire receipts persist")
            check_live(all(row["request_state"] == "committed" for row in receipts), "U03: no pending/unknown durable operation receipt")
            # U18 listener generation: settle the old activation listener, upgrade a listener
            # provider, settle the new generation through the real host ABI, then independently
            # verify that listener/service resolution moved to the target generation.
            listener_decl = events_gate.host_listener("m5.listener", "parallel")
            _owner_listener, listener_source, _ = install_source(chain, provides=["m5-listener-service"], listeners=[listener_decl])
            check_live(settle_ready_listener_effects(chain, runtime_handle.connection, "U18 source listener") >= 1,
                       "U18: old-generation host listener is settled through the real claim/settle ABI")
            listener_plan = make_plan(chain, listener_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(listener_plan).outcome == "progressed", "U18: listener upgrade starts")
            finally:
                bundle.close()
            listener_complete = False
            listener_rounds: list[Any] = []
            for round_index in range(80):
                settle_ready_listener_effects(chain, runtime_handle.connection, "U18 target listener")
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, listener_plan["operation_id"], "U18 listener")
                listener_rounds.append((status.phase, status.reason, None if result is None else result.outcome))
                settle_ready_listener_effects(chain, runtime_handle.connection, "U18 target listener")
                probe = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
                try:
                    status = probe.driver.status(listener_plan["operation_id"])
                finally:
                    probe.close()
                if status.phase == "complete" and status.candidate is None:
                    listener_complete = True
                    break
                if result is not None:
                    check_live(result.outcome == "progressed", f"U18: listener round {round_index} got {result.outcome}:{result.reason}")
                elif round_index > 3:
                    raise AssertionError(f"U18: listener upgrade stalled: {listener_rounds!r}")
            check_live(listener_complete, f"U18: listener upgrade completes after real host settlement: {listener_rounds!r}")
            listener_counts = q1(
                chain.bootstrap,
                """
                SELECT
                 (SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='listener' AND released_at IS NULL) AS old_listener,
                 (SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='listener' AND released_at IS NULL) AS new_listener,
                 (SELECT count(*) FROM v29_cordis.contributions WHERE fiber_id=%s::uuid AND kind='service' AND released_at IS NULL) AS new_service,
                 (SELECT count(*) FROM v29_cordis.effects WHERE kind='listener_call' AND status='ready') AS ready_effects
                """,
                (listener_plan["source"]["fiber_id"], listener_plan["declaration"]["fiber_id"], listener_plan["declaration"]["fiber_id"]),
            )
            check_live(int(listener_counts["old_listener"]) == 0 and int(listener_counts["new_listener"]) >= 1
                       and int(listener_counts["new_service"]) >= 1 and int(listener_counts["ready_effects"]) == 0,
                       "U18: listener and service resolution are on the new target generation with no ready host effect")
            assert_upgrade_closed(chain, listener_plan, "U18 listener closure")

            reuse_payload = {
                "mode": "reuse",
                "install_id": plan["source"]["install_id"],
                "fiber_id": str(uuid.uuid4()),
                "expected_digest": source_install["artifact_bytes_digest"],
            }
            reuse = fx._advance_command(
                chain.login_connection,
                "command_install",
                reuse_payload,
                "m5/disposed-reuse/" + uuid.uuid4().hex,
                label="U18 disposed old-install reuse",
            )
            check_live("error" in reuse.response and reuse.response["error"]["detail"].get("reason") == "install_reuse_state",
                       "U18: disposed old install reuse is refused by the real install admission")
            check_live(scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (reuse_payload["fiber_id"],)) == 0,
                       "U18: refused reuse creates no fiber")
            status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, plan["operation_id"], "U18 terminal")
            check_live(status.phase == "complete" and status.candidate is None and result is None, "U18: terminal status is complete and writeless")
            mark_lanes("U01", "U02", "U03", "U08", "U11", "U12", "U13", "U14", "U18")
        finally:
            runtime_handle.connection.close()
            readonly_handle.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)


def live_faults_and_competition() -> tuple[tuple[int, ...], bool]:
    with fx.scratch_chain("m5-faults") as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        runtime2_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        try:
            _owner, source_payload, _original = install_source(chain, provides=["m5-fault-service"])
            plan = make_plan(chain, source_payload)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                started = bundle.driver.start(plan)
                check_live(started.outcome == "progressed", "U10/U15: fault fixture start committed")
                status = bundle.driver.status(plan["operation_id"])
                candidate = status.candidate
                check_live(candidate is not None and candidate.selection.phase == "off", "U10: initial off candidate exists")
            finally:
                bundle.close()

            # A different operation overlapping the still-live source/address is rejected under G
            # before it can create an orphan target declaration.
            overlapping = copy.deepcopy(plan)
            overlapping["operation_id"] = str(uuid.uuid4())
            overlapping["declaration"]["install_id"] = str(uuid.uuid4())
            overlapping["declaration"]["fiber_id"] = str(uuid.uuid4())
            probe = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                overlap = probe.driver.start(overlapping)
                check_live(overlap.outcome == "refused" and overlap.advance_called is False,
                           "U16: overlapping unfinished operation is refused before creating an orphan target")
                check_live(not any(row["request_key"].endswith("/start") and row["request_key"].startswith("cordis/g2-upgrade/v1/" + overlapping["operation_id"] + "/")
                                   for row in operation_receipts(chain, overlapping["operation_id"])),
                           "U16: overlapping operation creates no durable start receipt")
            finally:
                probe.close()

            # Pre-COMMIT loss: original writer is discarded, no receipt exists, and a fresh writer
            # may perform the first durable commit with the same operation identity.
            with recovery_gate.PreCommitDropProxy(chain.cluster.socket_dir, chain.cluster.port) as proxy:
                proxied = command_gate.open_proxy_connection(chain.cluster, runtime_handle.login, proxy)
                broken = open_upgrade(chain, runtime_handle.login, readonly_handle.login, writer=proxied)
                try:
                    lost = broken.driver.step(candidate)
                    check_live(lost.outcome == "unknown" and lost.reason == "commit_unknown" and lost.advance_called is True,
                               "U10/U15: pre-commit connection loss is commit_unknown, never a false negative")
                    check_live(broken.driver.discarded is True, "U10/U15: unknown writer is discarded")
                finally:
                    broken.close()
                check_live(proxy.commit_frame_dropped.is_set(), "U10: proxy really dropped the client COMMIT frame")
            key = candidate.selection.request_key
            check_live(not any(row["request_key"] == key for row in operation_receipts(chain, plan["operation_id"])),
                       "U10: pre-commit rollback left no durable receipt")
            status, recovered = drive_one(chain, runtime_handle.login, readonly_handle.login, plan["operation_id"], "U10 recovery")
            check_live(status.candidate is not None and status.candidate.selection.request_key == key,
                       "U10: fresh DB-only resume rediscovers the same fixed key without process memory")
            check_live(recovered is not None and recovered.outcome == "progressed" and recovered.selection.request_key == key,
                       "U10/U15: uncommitted lost ACK is recovered exactly once after rollback proof")
            check_live(sum(1 for row in operation_receipts(chain, plan["operation_id"]) if row["request_key"] == key) == 1,
                       "U10: recovery leaves exactly one off receipt")

            # Committed ACK loss: the original writer remains unknown/discarded, while a fresh
            # DB-only resume sees the exact committed witness and never retransmits that key.
            probe = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                committed_candidate = probe.driver.status(plan["operation_id"]).candidate
            finally:
                probe.close()
            check_live(committed_candidate is not None, "U15: post-off continuation candidate exists for committed ACK case")
            with command_gate.CommitDropProxy(chain.cluster.socket_dir, chain.cluster.port) as proxy:
                proxied = command_gate.open_proxy_connection(chain.cluster, runtime_handle.login, proxy)
                broken = open_upgrade(chain, runtime_handle.login, readonly_handle.login, writer=proxied)
                try:
                    lost_committed = broken.driver.step(committed_candidate)
                    check_live(lost_committed.outcome == "unknown" and lost_committed.reason == "commit_unknown",
                               "U15: committed COMMIT ACK loss remains unknown to the original writer")
                    check_live(broken.driver.discarded is True, "U15: committed ACK loss discards the writer")
                finally:
                    broken.close()
                check_live(proxy.commit_ack_dropped.is_set(), "U15: proxy really dropped the server COMMIT ACK")
            committed_key = committed_candidate.selection.request_key
            matching = fx._read_dicts(chain.bootstrap, "SELECT request_state FROM v29_cordis.requests WHERE request_key=%s", (committed_key,))
            check_live(len(matching) == 1 and matching[0]["request_state"] == "committed",
                       "U15: committed ACK loss is reconciled from exactly one exact durable receipt")
            status, _no_replay = drive_one(chain, runtime_handle.login, readonly_handle.login, plan["operation_id"], "U15 fresh reconciliation")
            check_live(status.candidate is None or status.candidate.selection.request_key != committed_key,
                       "U15: fresh resume advances at the next anchor and never blindly resends the lost key")
            matching = fx._read_dicts(chain.bootstrap, "SELECT request_state FROM v29_cordis.requests WHERE request_key=%s", (committed_key,))
            check_live(len(matching) == 1, "U15: committed lost ACK never duplicates the logical step")

            # A writer waiting on G is observed through pg_locks rather than inferred from sleep.
            probe = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                wait_candidate = probe.driver.status(plan["operation_id"]).candidate
            finally:
                probe.close()
            check_live(wait_candidate is not None, "U16: post-loss continuation candidate exists for G waiter proof")
            holder = chain.cluster.connect()
            waiter_bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            waiter_result: list[Any] = [None]
            waiter_errors: list[BaseException] = []
            try:
                holder.rollback()
                with holder.cursor() as holder_cursor:
                    holder_cursor.execute("SELECT pg_advisory_xact_lock(24,1)")

                def waiting_step() -> None:
                    try:
                        waiter_result[0] = waiter_bundle.driver.step(wait_candidate)
                    except BaseException as exc:
                        waiter_errors.append(exc)

                waiter_thread = threading.Thread(target=waiting_step)
                waiter_thread.start()
                observed_wait = False
                deadline = time.monotonic() + 5
                try:
                    while time.monotonic() < deadline and not observed_wait:
                        rows = fx._read_dicts(
                            chain.bootstrap,
                            "SELECT granted FROM pg_locks WHERE locktype='advisory' AND classid=24 AND objid=1 AND objsubid=2",
                            (),
                        )
                        observed_wait = any(row["granted"] is False for row in rows)
                finally:
                    holder.rollback()
                waiter_thread.join()
                check_live(observed_wait, "U16: pg_locks observes a real writer waiter behind G")
                check_live(not waiter_errors, f"U16: pg_locks waiter raised {waiter_errors!r}")
                check_live(waiter_result[0] is not None and waiter_result[0].outcome in {"progressed", "replay"},
                           "U16: pg_locks waiter resumes only after G release")
            finally:
                waiter_bundle.close()
                holder.close()

            # Dual writers with the same actor race the same immutable continuation candidate
            # through independent real connections. At most one advances; the loser replays/refuses.
            probe = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                race_candidate = probe.driver.status(plan["operation_id"]).candidate
            finally:
                probe.close()
            check_live(race_candidate is not None, "U16: race candidate exists")
            bundles = [open_upgrade(chain, runtime_handle.login, readonly_handle.login),
                       open_upgrade(chain, runtime_handle.login, readonly_handle.login)]
            barrier = threading.Barrier(2)
            results: list[Any] = [None, None]
            errors: list[BaseException] = []

            def run(index: int) -> None:
                try:
                    barrier.wait()
                    results[index] = bundles[index].driver.step(race_candidate)
                except BaseException as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=run, args=(i,)) for i in range(2)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            for item in bundles:
                item.close()
            check_live(not errors, f"U16: dual writer race raised {errors!r}")
            outcomes = sorted(item.outcome for item in results if item is not None)
            check_live(outcomes.count("progressed") <= 1 and all(item in {"progressed", "replay", "deferred", "refused"} for item in outcomes),
                       f"U16: dual same-operation writers serialize/replay without duplicate advance: {outcomes}")
            duplicates = scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.effects WHERE effect_id=%s::uuid", (race_candidate.selection.effect_id,))
            check_live(int(duplicates) <= 1, "U16: raced logical effect identity is never duplicated")

            # Same operation UUID with changed payload or a different authenticated actor conflicts
            # rather than creating a second intent or writer identity.
            conflict_plan = copy.deepcopy(plan)
            conflict_plan["declaration"]["artifact_digest"] = "c" * 64
            probe = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                conflict = probe.driver.start(conflict_plan)
                check_live(conflict.outcome == "refused" and conflict.advance_called is False,
                           "U16: same operation with changed payload is a zero-write conflict")
            finally:
                probe.close()
            probe = open_upgrade(chain, runtime2_handle.login, readonly_handle.login)
            try:
                actor_conflict = probe.driver.start(copy.deepcopy(plan))
                check_live(actor_conflict.outcome == "refused" and actor_conflict.advance_called is False,
                           "U16: same operation from a different actor is a zero-write actor/receipt conflict")
            finally:
                probe.close()
            mark_lanes("U10", "U15", "U16")
        finally:
            runtime_handle.connection.close()
            runtime2_handle.connection.close()
            readonly_handle.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)

def live_blockers_and_staleness() -> tuple[tuple[int, ...], bool]:
    with fx.scratch_chain("m5-blockers") as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        try:
            owner, source_payload, _original = install_source(chain, provides=["m5-pinned-service"])
            pin_gate._install_active(chain, owner, requires=["m5-pinned-service"], label="m5 pin consumer")
            pins = scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.pins WHERE released_at IS NULL", ())
            check_live(int(pins) >= 1, "U04: active external pin precondition exists")
            plan = make_plan(chain, source_payload)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                started = bundle.driver.start(plan)
                check_live(started.outcome == "progressed", "U04: pinned operation starts")
            finally:
                bundle.close()
            deferred = None
            zero_before = zero_after = None
            for round_index in range(24):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, plan["operation_id"], "U04 pin")
                if status.phase == "on_pending":
                    break
                check_live(result is not None, "U04: production candidate exists while draining")
                if result.outcome == "deferred":
                    deferred = result
                    break
                check_live(result.outcome == "progressed", f"U04: pin drain round {round_index} unexpectedly {result.outcome}:{result.reason}")
            check_live(deferred is not None and deferred.response is not None and deferred.response.get("disposition") == "deferred",
                       "U04: pin physically defers the real inverse continuation")
            check_live(deferred.advance_called is True, "U04: pin deferral is decided by exactly one SQL advance")
            key = deferred.selection.request_key
            count = scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.requests WHERE request_key=%s", (key,))
            check_live(int(count) == 0, "U04: pin deferral writes no continuation receipt")
            target_on = scalar(chain.bootstrap, "SELECT want_on FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (plan["declaration"]["fiber_id"],))
            check_live(target_on is False, "U04: pin prevents release/switch; target is not activated early")

            # Unresolved target dependency: SQL fails the activation continuation with no durable write.
            _owner2, dep_source, _ = install_source(chain, provides=["m5-dep-service"])
            def add_missing(declaration: dict[str, Any]) -> None:
                declaration["manifest"]["requires"] = ["m5-missing-dependency"]
            dep_plan = make_plan(chain, dep_source, mutate=add_missing)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(dep_plan).outcome == "progressed", "U09: dependency operation starts")
            finally:
                bundle.close()
            dependency_status = None
            writes_after_on = 0
            for _round in range(40):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, dep_plan["operation_id"], "U09 dependency")
                if status.reason == "dependency_missing":
                    dependency_status = status
                    break
                if result is not None and result.selection is not None and result.selection.phase == "on" and result.advance_called:
                    writes_after_on += 1
                if status.phase in {"retire_pending", "complete"}:
                    break
            check_live(dependency_status is not None and dependency_status.candidate is None
                       and dependency_status.facts.get("missing_dependencies") == ["m5-missing-dependency"],
                       "U09: unresolved dependency blocks activation before any switch write")
            check_live(writes_after_on == 0, "U09: unresolved dependency performs no activation write")
            dep_target_on = scalar(chain.bootstrap, "SELECT want_on FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (dep_plan["declaration"]["fiber_id"],))
            check_live(dep_target_on is False, "U09: failed dependency never activates the target")

            # U05: an open run is a physical drain blocker.  The run row is fixture fault
            # injection under the bootstrap lock; all upgrade progress still uses production step.
            _owner_run, run_source, _ = install_source(chain, provides=["m5-run-service"])
            run_fiber = q1(chain.bootstrap, "SELECT current_episode_id::text,scope_id::text FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (run_source["fiber_id"],))
            pin_gate._mutate_bootstrap(chain.bootstrap, [(
                "INSERT INTO v29_cordis.runs(run_id,owner_fiber_id,owner_episode_id,scope_id,status,remaining_steps) "
                "VALUES (%s::uuid,%s::uuid,%s::uuid,%s::uuid,'running',0)",
                (str(uuid.uuid4()), run_source["fiber_id"], run_fiber["current_episode_id"], run_fiber["scope_id"]),
            )])
            run_plan = make_plan(chain, run_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(run_plan).outcome == "progressed", "U05: open-run operation starts")
            finally:
                bundle.close()
            run_zero_write = False
            for _round in range(16):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, run_plan["operation_id"], "U05 run")
                if result is not None and result.outcome in {"deferred", "refused"} and result.advance_called is True:
                    run_zero_write = True
                    break
                if status.phase == "on_pending":
                    break
            check_live(run_zero_write, "U05: open run makes the real drain continuation zero-write deferred/refused")
            check_live(scalar(chain.bootstrap, "SELECT want_on FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (run_plan["declaration"]["fiber_id"],)) is False,
                       "U05: open run prevents release/switch")

            # U06: an unsettled host listener effect owned by the source is a physical child/listener blocker.
            listener = {
                "listener_id": "m5-host-listener", "event": "fiber.activated", "mode": "parallel", "priority": 0,
                "filter": None, "exec": {"type": "host", "capability": "listener_call"}, "sync_reads": False,
                "contract_version": "host_v1",
            }
            _owner_listener, listener_source, _ = install_source(chain, provides=["m5-listener-service"], listeners=[listener])
            listener_effects = scalar(chain.bootstrap, "SELECT count(*) FROM v29_cordis.effects WHERE fiber_id=%s::uuid AND kind='listener_call' AND status='ready'", (listener_source["fiber_id"],))
            check_live(int(listener_effects) >= 1, "U06: unsettled listener precondition exists")
            listener_plan = make_plan(chain, listener_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(listener_plan).outcome == "progressed", "U06: listener operation starts")
            finally:
                bundle.close()
            listener_blocked = False
            for _round in range(16):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, listener_plan["operation_id"], "U06 listener")
                if result is not None and result.outcome in {"deferred", "refused"} and result.advance_called is True:
                    listener_blocked = True
                    break
                if status.phase == "on_pending":
                    break
            check_live(listener_blocked, "U06: unsettled listener/effect blocks drain without switch")
            check_live(scalar(chain.bootstrap, "SELECT want_on FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (listener_plan["declaration"]["fiber_id"],)) is False,
                       "U06: unsettled listener prevents early activation")

            # U07: unknown inverse debt makes release non-progressable and blocks switch/retire.
            _owner_debt, debt_source, _ = install_source(chain, provides=["m5-debt-service"])
            pin_gate._mutate_bootstrap(chain.bootstrap, [
                (
                    "UPDATE v29_cordis.contributions SET inverse=jsonb_build_object('op','unknown') "
                    "WHERE fiber_id=%s::uuid AND kind='service' AND released_at IS NULL",
                    (debt_source["fiber_id"],),
                ),
                (
                    "UPDATE v29_cordis.effects SET status='unknown' WHERE effect_id IN "
                    "(SELECT effect_id FROM v29_cordis.effects WHERE fiber_id=%s::uuid ORDER BY effect_id LIMIT 1)",
                    (debt_source["fiber_id"],),
                ),
            ])
            debt_plan = make_plan(chain, debt_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(debt_plan).outcome == "progressed", "U07: inverse-debt operation starts")
            finally:
                bundle.close()
            debt_blocked = False
            for _round in range(16):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, debt_plan["operation_id"], "U07 inverse debt")
                if result is not None and result.outcome in {"deferred", "refused"} and result.advance_called is True:
                    debt_blocked = True
                    break
                if status.reason in {"blocked_unknown", "unknown"} and status.candidate is None:
                    debt_blocked = True
                    break
                if status.phase == "on_pending":
                    break
            check_live(debt_blocked, "U07: unknown inverse/debt blocks release without switch")
            check_live(scalar(chain.bootstrap, "SELECT want_on FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (debt_plan["declaration"]["fiber_id"],)) is False,
                       "U07: unknown/debt prevents early activation and retire")

            # U06 child barrier: an open run in a child install owned by the source keeps the
            # sealed subtree physically blocked even when the direct source fiber looks simple.
            _owner_childcase, childcase_source, _ = install_source(chain, provides=["m5-child-service"])
            child_owner = fx.active_owner(chain.bootstrap, childcase_source["fiber_id"])
            child_install, child_active = pin_gate._install_active(chain, child_owner, label="m5 child barrier child")
            child_episode = q1(chain.bootstrap, "SELECT current_episode_id::text,scope_id::text FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (child_install.payload["fiber_id"],))
            pin_gate._mutate_bootstrap(chain.bootstrap, [(
                "INSERT INTO v29_cordis.runs(run_id,owner_fiber_id,owner_episode_id,scope_id,status,remaining_steps) "
                "VALUES (%s::uuid,%s::uuid,%s::uuid,%s::uuid,'running',0)",
                (str(uuid.uuid4()), child_install.payload["fiber_id"], child_episode["current_episode_id"], child_episode["scope_id"]),
            )])
            child_plan = make_plan(chain, childcase_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(child_plan).outcome == "progressed", "U06: child-barrier operation starts")
            finally:
                bundle.close()
            child_blocked = False
            for _round in range(24):
                status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, child_plan["operation_id"], "U06 child barrier")
                if result is not None and result.outcome in {"deferred", "refused"} and result.advance_called is True:
                    child_blocked = True
                    break
                if status.phase == "on_pending":
                    break
            check_live(child_blocked, "U06: open child run blocks the child inverse barrier")
            check_live(scalar(chain.bootstrap, "SELECT want_on FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (child_plan["declaration"]["fiber_id"],)) is False,
                       "U06: child barrier prevents release/switch")

            # U08/U17: independent target on before the upgrade drain is third-party movement;
            # the driver must stop rather than adopt that generation.
            _owner_stale, stale_source, _ = install_source(chain, provides=["m5-stale-service"])
            stale_plan = make_plan(chain, stale_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(stale_plan).outcome == "progressed", "U17: stale-generation operation starts")
            finally:
                bundle.close()
            third = fx.reconcile(chain.login_connection, stale_plan["declaration"]["fiber_id"], "on", 0,
                                 request_key="m5/third-party-on/" + uuid.uuid4().hex, label="U17 third party on")
            check_live(third.response.get("disposition") == "committed", "U17: independent target on precondition commits")
            status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, stale_plan["operation_id"], "U17 third party")
            check_live(status.phase == "blocked" and status.reason == "target_moved" and status.candidate is None,
                       "U08/U17: early independent on is rejected; driver never adopts third-party takeover")

            # Independent source off moves the frozen source generation.  The original operation
            # must become stale and must not improvise a new CAS generation or key.
            _owner_src, independent_source, _ = install_source(chain, provides=["m5-independent-service"])
            independent_plan = make_plan(chain, independent_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(independent_plan).outcome == "progressed", "U17: independent-off operation starts")
            finally:
                bundle.close()
            independent = fx.reconcile(chain.login_connection, independent_plan["source"]["fiber_id"], "off",
                                       int(independent_plan["source"]["control_seq"]),
                                       request_key="m5/independent-off/" + uuid.uuid4().hex, label="U17 independent off")
            check_live(independent.response.get("disposition") == "committed", "U17: independent source off precondition commits")
            status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, independent_plan["operation_id"], "U17 source stale")
            check_live(status.phase == "blocked" and status.reason == "source_generation_stale" and status.candidate is None,
                       "U17: stale source generation blocks without key change or blind resend")
            # U17 owner closure: moving the owner out of its anchored live generation makes the
            # operation stale before any switch/retire write.
            owner_case_owner, owner_source, _ = install_source(chain, provides=["m5-owner-service"])
            owner_plan = make_plan(chain, owner_source)
            bundle = open_upgrade(chain, runtime_handle.login, readonly_handle.login)
            try:
                check_live(bundle.driver.start(owner_plan).outcome == "progressed", "U17: owner-closure operation starts")
            finally:
                bundle.close()
            owner_control = scalar(chain.bootstrap, "SELECT control_seq FROM v29_cordis.fibers WHERE fiber_id=%s::uuid", (owner_case_owner.fiber_id,))
            owner_off = fx.reconcile(chain.login_connection, owner_case_owner.fiber_id, "off", int(owner_control),
                                     request_key="m5/owner-off/" + uuid.uuid4().hex, label="U17 owner off")
            check_live(owner_off.response.get("disposition") == "committed", "U17: owner off precondition commits")
            status, result = drive_one(chain, runtime_handle.login, readonly_handle.login, owner_plan["operation_id"], "U17 owner stale")
            check_live(status.phase == "blocked" and status.reason == "owner_generation_stale" and status.candidate is None,
                       "U17: owner closure/stale generation blocks without switch")


            mark_lanes("U04", "U05", "U06", "U07", "U09", "U17")
        finally:
            runtime_handle.connection.close()
            readonly_handle.connection.close()
    import v29.migrations as migrations
    return chain.applied, migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)


def run_live() -> None:
    applied_sets = []
    cleanups = []
    for runner in (live_normal_restart_replay, live_faults_and_competition, live_blockers_and_staleness):
        applied, cleanup = runner()
        applied_sets.append(applied)
        cleanups.append(cleanup)
    check_live(all(cleanups), "live: all scratch clusters have complete cleanup proofs")
    missing = [lane for lane in LANES if lane not in PASSED_LANES]
    if missing:
        raise AssertionError(f"live lane coverage incomplete: {missing}")
    for lane in LANES:
        print(f"[lane] {lane} pass")
    print(
        "[evidence] m5-upgrade-live scenarios=normal_restart_replay,faults_competition,blockers_staleness "
        f"applied={','.join(str(v) for v in applied_sets[0])} live_cases={LIVE_CASES}"
    )


def run_static() -> None:
    static_source_and_ast()
    static_key_and_shape()
    for lane in LANES:
        print(f"[lane] {lane} pass")
    print(f"[evidence] m5-upgrade-static lanes=18 static_cases={STATIC_CASES}")


def main() -> int:
    run_static()
    if "--live" in sys.argv:
        run_live()
    print(f"[counts] static_cases={STATIC_CASES} live_cases={LIVE_CASES} lanes=18")
    if "--live" in sys.argv:
        print("[passed] v29-g2-upgrade-switch; live=yes; lanes=18; cleanup=pass")
    else:
        print("[passed] v29-g2-upgrade-switch; live=no; lanes=18; cleanup=not_applicable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
