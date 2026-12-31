#!/usr/bin/env python3
"""V29 G8-F F1b gate: Cordis observer isolation against real scratch PostgreSQL.

What this gate proves
---------------------
* the dedicated observer LOGIN is a member of exactly ``v29_readonly``, is a
  different role id from the ``v29_runtime`` writer in the same database, holds
  SELECT on the five ``DRIVER_TABLES`` and holds none of the
  ``OBSERVER_DISALLOWED_PRIVILEGES``;
* read-only re-reads (the production ``driver.observe`` projection plus direct
  keyset/watermark SELECTs) persist nothing: no row/``xmin``/ACL diff;
* every drive attempt on the observer session (INSERT/UPDATE/DELETE on each
  driver table, ``v29_cordis.advance``/``advance_v2``) is denied with SQLSTATE
  42501 and still leaves the database unchanged; the identity-enforcing
  constructor ``SqlCordisDriverPort`` refuses the observer as writer;
* reconnecting with a brand-new observer LOGIN and repeating read-only
  re-reads changes no real counter (session ``start`` request rows, sum of
  ``effects.attempt``, external obligations, settle receipts, cancel requests),
  and a following real writer activity proves those counters are live, not
  dead;
* five read-only passes leave an identical snapshot;
* the exact-type seams are recorded: ``CordisDisposeDriver`` and
  ``CordisLifecycleDriver`` reject duck-typed command ports and the writer
  connection, real ``v29_runtime``/``v29_readonly`` sessions construct them,
  and ``CordisLifecycleDriver.run_once(scanner=...)`` accepts a duck-typed
  read-only scanner.

What this gate deliberately does not do
---------------------------------------
It adds no ACL model, grants or revokes nothing, changes no role, and does not
claim run-level or same-UID isolation: a writer and observer reached through the
same database UID, or the same role through another path, is *not* evidence of
isolation and stays deferred to B2.  Isolation here means only separate LOGINs,
separate role ids, distinct privileges and zero persisted writes.

The gate is live only against a disposable ``v29.migrations.ScratchCluster``.
It opens no network socket and calls no provider.  It is a standalone script,
not a pytest suite: exit code 0 means passed.
"""
from __future__ import annotations

import json

import sys
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for _path in (str(ROOT), str(TEST_DIR)):
    if _path not in sys.path:
        sys.path.insert(0, _path)


import cordis_b5_fixture as fx  # noqa: E402
import v29.migrations as migrations  # noqa: E402
from v29.contracts import sql_canonical  # noqa: E402
from v29.cordis.dispose_driver import (  # noqa: E402
    DISPOSE_DRIVER_CONSTRUCT_OPERATION,
    CordisDisposeDriver,
)
from v29.cordis.dispose_scanner import CordisDisposeScanner  # noqa: E402
from v29.cordis.lifecycle_driver import (  # noqa: E402
    LIFECYCLE_DRIVER_CONSTRUCT_OPERATION,
    CordisLifecycleDriver,
)
from v29.cordis.sql_command_port import SqlCommandPort  # noqa: E402
from v29.cordis.sql_port_boundary import PortError, sqlstate_of  # noqa: E402
from v29.cordis.sql_query_port import verify_query_observer  # noqa: E402
from v29.runtime.cordis_sql_driver import (  # noqa: E402
    DRIVER_TABLES,
    OBSERVER_DISALLOWED_PRIVILEGES,
    OBSERVER_WRITE_AUTHORITY_PROBE_SQL,
    CordisSqlDriver,
    SqlCordisDriverPort,
)
from v29.runtime.session import SessionAPI  # noqa: E402
from v29.runtime.settlement_projection import SettlementProjectionWriter  # noqa: E402
from v29.runtime.sql_session_port import SqlSessionPort  # noqa: E402

GATE = "v29 g8f observer isolation"
CASES = 0
VECTOR_CASES: dict[str, int] = {}
LIVE_READ_REPEATS = 5

COUNTER_SQL = {
    # Every counter is a real row count, never an in-process tally.
    "start_calls": "SELECT count(*)::bigint FROM v29_cordis.requests WHERE verb='start'",
    "attempts": "SELECT coalesce(sum(attempt), 0)::bigint FROM v29_cordis.effects",
    "sends": "SELECT count(*)::bigint FROM v29_exec.external_obligations",
    "settle_receipts": "SELECT count(*)::bigint FROM v29_exec.settle_receipts",
    "cancels": "SELECT count(*)::bigint FROM v29_cordis.requests WHERE verb='cancel'",
}

SESSION_IDENTITY_SQL = """
SELECT session_user::text, current_user::text,
       (SELECT r.oid::bigint FROM pg_roles r WHERE r.rolname = session_user)
"""

DATABASE_IDENTITY_SQL = """
SELECT current_database()::text,
       (SELECT d.oid::bigint FROM pg_database d WHERE d.datname = current_database())
"""

ROLE_SHAPE_SQL = """
SELECT r.rolname::text, r.rolcanlogin, r.rolinherit, r.rolsuper, r.rolcreatedb,
       r.rolcreaterole, r.rolreplication, r.rolbypassrls,
       (SELECT array_agg(g.rolname::text ORDER BY g.rolname)
          FROM pg_auth_members m JOIN pg_roles g ON g.oid = m.roleid
         WHERE m.member = r.oid)
FROM pg_roles r WHERE r.rolname = %s
"""

TABLE_PRIVILEGES_SQL = """
SELECT has_table_privilege(session_user, %s, 'SELECT'),
       has_table_privilege(session_user, %s, 'INSERT'),
       has_table_privilege(session_user, %s, 'UPDATE'),
       has_table_privilege(session_user, %s, 'DELETE')
"""

FIRST_COLUMN_SQL = """
SELECT a.attname::text FROM pg_attribute a
WHERE a.attrelid = %s::regclass AND a.attnum > 0 AND NOT a.attisdropped
  AND a.attgenerated = ''
ORDER BY a.attnum LIMIT 1
"""


def check(condition: bool, label: str) -> None:
    """Record one asserted case; a failed case aborts the gate."""
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_sqlstate_42501(connection: Any, statement: str, label: str,
                          params: tuple[Any, ...] | None = None) -> None:
    """Assert one observer-side drive attempt is refused by PostgreSQL ACLs."""
    try:
        with connection.cursor() as cursor:
            cursor.execute(statement, params)
    except BaseException as exc:  # noqa: BLE001 - a different error is a gate failure
        if sqlstate_of(exc) != "42501":
            raise AssertionError(
                f"{label}: expected SQLSTATE 42501, got {type(exc).__name__}: {exc}"
            ) from None
        check(sqlstate_of(exc) == "42501", f"{label} (sqlstate 42501)")
    else:
        raise AssertionError(f"{label}: observer statement unexpectedly succeeded")
    finally:
        connection.rollback()


def expect_authority_unavailable(label: str, operation: Callable[[], Any],
                                 expected_operation: str | None = None) -> None:
    try:
        operation()
    except PortError as exc:
        check(exc.code == "authority_unavailable", f"{label} (code authority_unavailable)")
        if expected_operation is not None:
            check(exc.operation == expected_operation,
                  f"{label} (operation {expected_operation})")
    else:
        raise AssertionError(f"{label}: construction was accepted")


def rows(connection: Any, query: str, params: tuple[Any, ...] = ()) -> list[Any]:
    with connection.cursor() as cursor:
        cursor.execute(query, params)
        fetched = cursor.fetchall()
    connection.rollback()
    return list(fetched)


def session_identity(connection: Any) -> tuple[str, str, int]:
    row = rows(connection, SESSION_IDENTITY_SQL)[0]
    return str(row[0]), str(row[1]), int(row[2])


def database_identity(connection: Any) -> tuple[str, int]:
    row = rows(connection, DATABASE_IDENTITY_SQL)[0]
    return str(row[0]), int(row[1])


def role_shape(connection: Any, login: str) -> dict[str, Any]:
    row = rows(connection, ROLE_SHAPE_SQL, (login,))[0]
    return {
        "rolname": str(row[0]),
        "can_login": row[1],
        "inherit": row[2],
        "super": row[3],
        "createdb": row[4],
        "createrole": row[5],
        "replication": row[6],
        "bypassrls": row[7],
        "memberships": list(row[8] or []),
    }


def table_privileges(connection: Any, table: str) -> dict[str, bool]:
    row = rows(connection, TABLE_PRIVILEGES_SQL, (table, table, table, table))[0]
    return {"select": row[0], "insert": row[1], "update": row[2], "delete": row[3]}


def first_column(connection: Any, table: str) -> str:
    row = rows(connection, FIRST_COLUMN_SQL, (table,))[0]
    return str(row[0])


def read_effect_page(connection: Any, cursor_position: str | None = None,
                     limit: int = 2) -> list[tuple[Any, ...]]:
    """Direct keyset page over ``v29_cordis.effects`` on the observer session."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT effect_id::text, kind, status, attempt FROM v29_cordis.effects "
            "WHERE (%s::uuid IS NULL OR effect_id > %s::uuid) "
            "ORDER BY effect_id LIMIT %s",
            (cursor_position, cursor_position, limit),
        )
        fetched = cursor.fetchall()
    connection.rollback()
    return [tuple(row) for row in fetched]


def read_watermark(connection: Any) -> dict[str, Any]:
    """Direct count/watermark read: stays valid without any write path."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT count(*)::bigint FROM v29_cordis.runs")
        runs = int(cursor.fetchone()[0])
        cursor.execute("SELECT count(*)::bigint FROM v29_cordis.effects")
        effects = int(cursor.fetchone()[0])
        cursor.execute(
            "SELECT coalesce(max(created_at), 'epoch'::timestamptz) FROM v29_cordis.effects"
        )
        stamp = cursor.fetchone()[0]
    connection.rollback()
    return {"runs": runs, "effects": effects, "stamp": stamp}


def live_counts(connection: Any) -> dict[str, int]:
    """Read every counter from its real table on the observer session."""
    counts: dict[str, int] = {}
    with connection.cursor() as cursor:
        for name, statement in COUNTER_SQL.items():
            cursor.execute(statement)
            counts[name] = int(cursor.fetchone()[0])
    connection.rollback()
    return counts


def open_world(label: str, tag: str, profile: str,
               expected: tuple[int, ...], *, with_loader: bool) -> SimpleNamespace:
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), tag)
    try:
        bootstrap = cluster.connect()
        registry = migrations._load_step_registry(profile=profile)
        applied = tuple(migrations._apply_registered_steps(bootstrap, registry))
        check(applied == expected, f"{label}: applied {profile} chain {applied}")
        loader = fx.open_login(cluster, "v29_loader_admin") if with_loader else None
        runtime = fx.open_login(cluster, "v29_runtime")
        observer = fx.open_login(cluster, "v29_readonly")
    except BaseException:
        try:
            cluster.destroy()
        except BaseException:
            pass
        raise
    connections = [handle.connection for handle in (loader, runtime, observer)
                   if handle is not None] + [bootstrap]
    return SimpleNamespace(
        label=label, profile=profile, cluster=cluster, bootstrap=bootstrap,
        loader=None if loader is None else loader.connection,
        runtime=runtime.connection, observer=observer.connection,
        loader_login=None if loader is None else loader.login,
        runtime_login=runtime.login, observer_login=observer.login,
        connections=connections,
    )


def close_world(world: SimpleNamespace) -> None:
    for connection in world.connections:
        try:
            connection.close()
        except BaseException:
            pass
    world.cluster.destroy()
    check(migrations._cleanup_proof_ok(world.cluster.cleanup_proof),
          f"{world.label}: scratch cleanup proof incomplete ({world.cluster.cleanup_proof})")


def build_fixture(world: SimpleNamespace) -> SimpleNamespace:
    """Real loader-installed world plus one started run and one claimed effect.

    Mirrors ``v29/tests/test_settlement_projection.py:53`` (``open_world``) and
    ``:122`` (``start_run``): ordinary LOGINs, frozen SQL writers, no bootstrap
    write for domain state.  ``fx.install_root`` / ``fx.activate`` /
    ``fx.install_owned`` are the fixture helpers at
    ``v29/tests/cordis_b5_fixture.py:492/717/841``.
    """
    loader, bootstrap = world.loader, world.bootstrap
    root = fx.install_root(loader, label="g8f root")
    root_owner = fx.activate(
        loader, bootstrap, root.payload["fiber_id"], max_steps=64,
        label="g8f root activation",
    ).owner
    model = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:model:main", "descriptor": {"capability": "model_call"},
                   "contract_version": "g8f-model-v1"}],
        label="g8f model provider",
    )
    fx.activate(loader, bootstrap, model.payload["fiber_id"], max_steps=64,
                label="g8f model activation")
    tools = fx.install_owned(
        loader, bootstrap, root_owner,
        provides=[{"key": "slot:tools:main", "descriptor": {"capability": "tool_call"},
                   "contract_version": "g8f-tools-v1"}],
        label="g8f tool provider",
    )
    fx.activate(loader, bootstrap, tools.payload["fiber_id"], max_steps=64,
                label="g8f tool activation")
    runner = fx.install_owned(
        loader, bootstrap, root_owner,
        requires=["slot:model:main", "slot:tools:main"], label="g8f runner",
    )
    runner_owner = fx.activate(loader, bootstrap, runner.payload["fiber_id"], max_steps=64,
                               label="g8f runner activation").owner

    # Real six-verb session port on the v29_runtime writer session
    # (``v29/runtime/sql_session_port.py:530``); no test-local stub.
    api = SessionAPI(SqlSessionPort(world.runtime))
    started = api.start(
        principal=world.runtime_login,
        client_session_key="g8f-client-" + uuid.uuid4().hex,
        request_key="g8f-start-" + uuid.uuid4().hex,
        input={"text": "g8f observer isolation"},
        budget={"steps": 4},
        catalog={"owner_fiber_id": runner_owner.fiber_id},
    )
    check(started.get("ok") is True and started.get("disposition") == "committed",
          "fixture: session start commits on the runtime writer")
    run_id = str(started["run_id"])
    # ``CordisSqlDriver(connection, observer)``: writer and observer are separate
    # sessions; ``step`` claims through the frozen SQL writer.
    driver = CordisSqlDriver(world.runtime, world.observer, lease_ms=3000,
                             claim_owner="g8f-observer")
    step = driver.step(run_id)
    check(step is not None and step.kind == "model_call",
          "fixture: a real model_call effect is claimed from the started run")
    return SimpleNamespace(run_id=run_id, driver=driver, api=api,
                           effect_id=step.effect_id,
                           runner_fiber=runner_owner.fiber_id)


def vector_001_observer_authority(world: SimpleNamespace) -> None:
    """F1-OBS-001: readonly LOGIN shape, distinct role id, minimal table ACL.

    Production evidence: ``OBSERVER_DISALLOWED_PRIVILEGES``
    (``v29/runtime/cordis_sql_driver.py:287``), ``DRIVER_TABLES``
    (``v29/runtime/cordis_sql_driver.py:373``) and the constructor probes
    ``OBSERVER_AUTHORITY_PROBE_SQL`` / ``OBSERVER_WRITE_AUTHORITY_PROBE_SQL``
    consumed by ``_verify_driver_identity``
    (``v29/runtime/cordis_sql_driver.py:717``).
    """
    observer, writer = world.observer, world.runtime
    observer_user, observer_current, observer_oid = session_identity(observer)
    writer_user, writer_current, writer_oid = session_identity(writer)
    check(observer_user == world.observer_login,
          "001: observer session_user is the dedicated readonly LOGIN")
    check(observer_current == observer_user,
          "001: observer current_user is not widened by SET ROLE")
    check(writer_user == world.runtime_login,
          "001: writer session_user is the dedicated runtime LOGIN")
    check(writer_current == writer_user,
          "001: writer current_user is not widened by SET ROLE")
    check(observer_oid != writer_oid,
          "001: observer and writer are different role ids")
    check(database_identity(observer) == database_identity(writer),
          "001: observer and writer authenticate against the same database")

    shape = role_shape(observer, world.observer_login)
    check(shape["rolname"] == world.observer_login, "001: observer role row resolves")
    check(shape["can_login"] is True and shape["inherit"] is True
          and shape["super"] is False and shape["createdb"] is False
          and shape["createrole"] is False and shape["replication"] is False
          and shape["bypassrls"] is False,
          "001: observer LOGIN attributes are the frozen non-privileged shape")
    check(shape["memberships"] == ["v29_readonly"],
          "001: observer has exactly one membership, v29_readonly")
    writer_shape = role_shape(writer, world.runtime_login)
    check(writer_shape["memberships"] == ["v29_runtime"],
          "001: writer has exactly one membership, v29_runtime")

    probe = rows(observer, OBSERVER_WRITE_AUTHORITY_PROBE_SQL)
    observed = {str(row[0]): row[1] for row in probe}
    check(len(probe) == len(OBSERVER_DISALLOWED_PRIVILEGES),
          "001: the write-authority probe covers every disallowed privilege")
    check(set(observed) == set(OBSERVER_DISALLOWED_PRIVILEGES),
          "001: probe object names match OBSERVER_DISALLOWED_PRIVILEGES exactly")
    for name in OBSERVER_DISALLOWED_PRIVILEGES:
        check(observed.get(name) is False,
              f"001: observer lacks the disallowed privilege {name}")

    for table in DRIVER_TABLES:
        flags = table_privileges(observer, table)
        check(flags["select"] is True, f"001: observer can SELECT {table}")
        check(flags["insert"] is False, f"001: observer cannot INSERT {table}")
        check(flags["update"] is False, f"001: observer cannot UPDATE {table}")
        check(flags["delete"] is False, f"001: observer cannot DELETE {table}")


def vector_002_read_only_reread(world: SimpleNamespace, fixture: SimpleNamespace) -> None:
    """F1-OBS-002: production observe + direct page/watermark reads write nothing.

    Read paths covered: ``CordisSqlDriver.observe``
    (``v29/runtime/cordis_sql_driver.py:109``) which reads through
    ``self.observer`` and finishes with a rollback; a direct keyset page and
    watermark read; and ``SettlementProjectionWriter.committed_settlement_exists``
    (``v29/runtime/settlement_projection.py:88``), the fourth independent
    observer seam.  Differential evidence uses ``fx.snapshot`` /
    ``fx.snapshot_diff`` / ``fx.assert_zero_write``
    (``v29/tests/cordis_b5_fixture.py:920/1047/1058``).
    """
    observer = world.observer
    driver = fixture.driver
    check(driver.connection is world.runtime,
          "002: driver writer connection is the runtime session")
    check(driver.observer is observer,
          "002: driver observer connection is the readonly session")

    baseline = fx.snapshot(observer)
    observation = fx.assert_zero_write(
        observer, lambda: driver.observe(fixture.run_id), label="002 observe")
    check(observation.run_id == fixture.run_id,
          "002: observe projects the requested run id")
    check(observation.status == "running" and observation.terminal is False,
          "002: observe reports the live running status")
    page = fx.assert_zero_write(
        observer, lambda: read_effect_page(observer, limit=2), label="002 keyset page")
    check(len(page) >= 1, "002: the keyset page returns the claimed effect")
    check(all(len(row) == 4 for row in page),
          "002: the keyset page keeps the closed projection shape")
    watermark = fx.assert_zero_write(
        observer, lambda: read_watermark(observer), label="002 watermark")
    check(watermark["effects"] >= 1 and watermark["runs"] == 1,
          "002: the watermark read sees the committed run and effect")
    projection = SettlementProjectionWriter(driver)
    check(projection.driver is driver,
          "002: the projection writer reads through the shared observer driver")
    settled = fx.assert_zero_write(
        observer, lambda: projection.committed_settlement_exists(fixture.effect_id),
        label="002 projection receipt read")
    check(settled is False,
          "002: no committed V25 settlement receipt exists for the claimed effect")
    after = fx.snapshot(observer)
    check(not fx.snapshot_diff(baseline, after),
          "002: no persisted row/xmin/ACL diff across read-only calls")


def vector_003_observer_cannot_drive(world: SimpleNamespace,
                                     fixture: SimpleNamespace) -> None:
    """F1-OBS-003: every drive attempt is 42501 and the identity gate refuses.

    ``_verify_driver_identity`` is only invoked by ``SqlCordisDriverPort``
    (``v29/runtime/cordis_sql_driver.py:1007``, guard at ``:1018``-``:1027``);
    ``CordisSqlDriver.__init__`` (``:54``) merely aliases ``connection`` and
    therefore relies on the ACLs proven above.  Both facts are recorded instead
    of pretending the plain constructor is a guard.
    """
    observer = world.observer
    baseline = fx.snapshot(observer)
    for table in DRIVER_TABLES:
        column = first_column(observer, table)
        check(bool(column), f"003: {table} exposes an assignable probe column")
        expect_sqlstate_42501(observer, f"INSERT INTO {table} DEFAULT VALUES",
                              f"003: observer INSERT {table}")
        expect_sqlstate_42501(
            observer, f"UPDATE {table} SET {column} = {column} WHERE false",
            f"003: observer UPDATE {table}")
        expect_sqlstate_42501(observer, f"DELETE FROM {table} WHERE false",
                              f"003: observer DELETE {table}")
    for function in ("advance", "advance_v2"):
        expect_sqlstate_42501(
            observer,
            f"SELECT v29_cordis.{function}(%s::uuid, %s::bytea)",
            f"003: observer cannot execute v29_cordis.{function}",
            (str(uuid.uuid4()), sql_canonical.encode({"v": 1})),
        )
    after = fx.snapshot(observer)
    check(not fx.snapshot_diff(baseline, after),
          "003: denied drive attempts leave no persisted change")

    # The identity-enforcing constructor refuses observer-as-writer and a
    # readonly connection in the writer slot.
    expect_authority_unavailable(
        "003: SqlCordisDriverPort rejects observer as writer",
        lambda: SqlCordisDriverPort(observer, observer),
    )
    expect_authority_unavailable(
        "003: SqlCordisDriverPort rejects a readonly writer connection",
        lambda: SqlCordisDriverPort(observer, world.runtime),
    )

    # Honest record of the second seam: the plain driver has no constructor
    # identity probe, so the zero-write guarantee rests on the ACLs proven
    # above, not on object identity.
    plain = CordisSqlDriver(observer, observer)
    check(plain.connection is observer and plain.observer is observer,
          "003: plain CordisSqlDriver aliases the observer session")
    try:
        plain.advance(str(uuid.uuid4()), {"v": 1})
    except BaseException as exc:  # noqa: BLE001 - a different error is a gate failure
        if sqlstate_of(exc) != "42501":
            raise AssertionError(
                f"003: aliased driver write raised {type(exc).__name__}: {exc}"
            ) from None
        check(sqlstate_of(exc) == "42501",
              "003: a write through the aliased driver is denied by ACL (42501)")
    else:
        raise AssertionError("003: aliased driver write unexpectedly succeeded")
    finally:
        observer.rollback()


def vector_004_reconnect_counters(world: SimpleNamespace,
                                  fixture: SimpleNamespace) -> None:
    """F1-OBS-004: a rebuilt observer session changes no real counter.

    Counters come from tables the readonly role may SELECT: session ``start``
    request rows (``v29_cordis.requests.verb``), ``sum(effects.attempt)``,
    ``v29_exec.external_obligations``, ``v29_exec.settle_receipts`` and cancel
    request rows.  A second real ``session_start`` afterwards proves the
    counters are live rather than dead.
    """
    observer = world.observer
    before = live_counts(observer)
    check(before["start_calls"] == 1,
          "004: exactly one real session_start request row exists")
    check(before["attempts"] >= 1,
          "004: the claimed effect produced a real attempt count")
    check(all(isinstance(value, int) for value in before.values()),
          "004: every counter is an integer row count")

    reconnect = fx.open_login(world.cluster, "v29_readonly")
    world.connections.append(reconnect.connection)
    check(reconnect.login != world.observer_login,
          "004: reconnect uses a brand-new observer LOGIN")
    check(reconnect.connection is not observer,
          "004: reconnect opens a physically distinct observer session")
    reconnected = reconnect.connection
    baseline = fx.snapshot(reconnected)
    observation = fixture.driver.observe(fixture.run_id)  # still writer's driver
    check(observation.status == "running",
          "004: the old driver observer reads the live run")
    fresh = CordisSqlDriver(world.runtime, reconnected, lease_ms=3000,
                            claim_owner="g8f-reconnect")
    check(fresh.observer is reconnected,
          "004: the rebuilt driver reads through the new observer session")
    check(fresh.observe(fixture.run_id).status == "running",
          "004: the rebuilt observer reads the same live run")
    check(read_effect_page(reconnected, limit=4) == read_effect_page(observer, limit=4),
          "004: reconnect projects the identical keyset page")
    check(read_watermark(reconnected) == read_watermark(observer),
          "004: reconnect projects the identical watermark")
    after = live_counts(reconnected)
    for name in COUNTER_SQL:
        check(after[name] == before[name],
              f"004: counter {name} has zero delta after reconnect")
    check(not fx.snapshot_diff(baseline, fx.snapshot(reconnected)),
          "004: reconnecting observer reads leave no persisted change")

    # Live-counter control: one more real writer transaction must move a counter
    # that the readonly observer can read, otherwise the delta-0 assertion above
    # would be vacuous.
    started = fixture.api.start(
        principal=world.runtime_login,
        client_session_key="g8f-live-" + uuid.uuid4().hex,
        request_key="g8f-live-" + uuid.uuid4().hex,
        input={"text": "g8f live counter"},
        budget={"steps": 4},
        catalog={"owner_fiber_id": fixture.runner_fiber},
    )
    check(started.get("ok") is True and started.get("disposition") == "committed",
          "004: the live-counter control start commits")
    live = live_counts(reconnected)
    check(live["start_calls"] == before["start_calls"] + 1,
          "004: the start counter is live and moved by a real writer commit")
    check(live["attempts"] == before["attempts"],
          "004: the attempt counter stayed put because the new effect is unclaimed")


def vector_005_repeat_reads(world: SimpleNamespace, fixture: SimpleNamespace) -> None:
    """F1-OBS-005: N=5 identical read-only passes leave an identical snapshot."""
    observer = world.observer
    baseline = fx.snapshot(observer)
    first: tuple[Any, ...] | None = None
    for index in range(LIVE_READ_REPEATS):
        observation = fixture.driver.observe(fixture.run_id)
        page = read_effect_page(observer, limit=4)
        watermark = read_watermark(observer)
        current = (observation.status, observation.active_effects,
                   tuple(page), watermark["runs"], watermark["effects"],
                   watermark["stamp"])
        if first is None:
            first = current
        check(current == first, f"005: read-only pass {index + 1} matches pass 1")
    after = fx.snapshot(observer)
    check(not fx.snapshot_diff(baseline, after),
          "005: five read-only passes leave no persisted diff")


class DuckReadOnlyScanner:
    """Duck-typed scanner accepted by ``run_once``: only two members are used.

    ``CordisLifecycleDriver.run_once`` (``v29/cordis/lifecycle_driver.py:856``)
    takes ``scanner`` as a plain parameter and calls ``scanner.scan_page(...)``
    plus ``scanner.page_size``; unlike the command ports it is not pinned to a
    concrete type.  This stand-in performs one real readonly SELECT on the
    verified observer connection and returns an empty page.
    """

    page_size = 8

    def __init__(self, connection: Any) -> None:
        self._connection = connection
        self.calls = 0

    def scan_page(self, position: Any = None, include_resolved_debt: bool = False) -> Any:
        self.calls += 1
        check(position is None, "006: duck scanner receives the empty cursor")
        check(include_resolved_debt is False,
              "006: duck scanner receives include_resolved_debt=False")
        with self._connection.cursor() as cursor:
            cursor.execute("SELECT count(*)::bigint FROM v29_cordis.installs")
            total = int(cursor.fetchone()[0])
        self._connection.rollback()
        check(total == 0, "006: the g4 fixture has no installs for the empty page")
        return SimpleNamespace(candidates=[], next_work_kind=None, next_work_id=None)


def vector_006_seams(world_g4v2: SimpleNamespace, world_g4: SimpleNamespace) -> None:
    """F1-OBS-006: record the exact-type seams and the one duck-typed seam.

    * ``CordisDisposeDriver.__init__`` rejects non-``SqlCommandPort`` objects at
      ``v29/cordis/dispose_driver.py:584``;
    * ``CordisLifecycleDriver.__init__`` does the same at
      ``v29/cordis/lifecycle_driver.py:457`` and then verifies the observer at
      ``:463`` through ``verify_query_observer``
      (``v29/cordis/sql_query_port.py:185``), which only admits the exact g2/g4
      migration chains (``sql_query_port.py:97``-``:100``).  The g4v2 observer
      used by vectors 001-005 is therefore outside that table; the real
      construction control runs on an exact g4 cluster.
    * ``run_once`` is the single seam that accepts a duck-typed stand-in.
    """
    # A stand-in that satisfies every duck-typed attribute is still refused:
    # the gate is exact type identity, not attribute presence.
    duck_port = SimpleNamespace(
        _identity=SimpleNamespace(group="v29_runtime",
                                  session_user=world_g4.runtime_login),
        _runner=SimpleNamespace(_connection=object()),
        session_user=world_g4.runtime_login,
        principal_id=uuid.uuid4(),
        execute=lambda request: b"",
    )
    expect_authority_unavailable(
        "006: CordisDisposeDriver refuses a duck-typed command port",
        lambda: CordisDisposeDriver(duck_port, world_g4.observer),
        DISPOSE_DRIVER_CONSTRUCT_OPERATION,
    )
    expect_authority_unavailable(
        "006: CordisLifecycleDriver refuses a duck-typed command port",
        lambda: CordisLifecycleDriver(duck_port, world_g4.observer),
        LIFECYCLE_DRIVER_CONSTRUCT_OPERATION,
    )

    # Real v29_runtime writer and v29_readonly observer: the control that shows
    # the refusals above are type-driven, not authority-driven.
    port = SqlCommandPort(world_g4.runtime)
    check(type(port) is SqlCommandPort,
          "006: the verified runtime port is the exact SqlCommandPort type")
    check(port.session_user == world_g4.runtime_login,
          "006: the real command port binds the runtime LOGIN")
    check(port._identity.group == "v29_runtime",
          "006: the real command port is bound to the runtime group")
    expect_authority_unavailable(
        "006: CordisDisposeDriver refuses the writer connection as observer",
        lambda: CordisDisposeDriver(port, port._runner._connection),
        DISPOSE_DRIVER_CONSTRUCT_OPERATION,
    )
    expect_authority_unavailable(
        "006: CordisLifecycleDriver refuses the writer connection as observer",
        lambda: CordisLifecycleDriver(port, port._runner._connection),
        LIFECYCLE_DRIVER_CONSTRUCT_OPERATION,
    )
    dispose_driver = CordisDisposeDriver(port, world_g4.observer)
    check(dispose_driver._writer_login == world_g4.runtime_login,
          "006: CordisDisposeDriver constructs on real runtime/readonly sessions")
    lifecycle = CordisLifecycleDriver(port, world_g4.observer)
    check(lifecycle._writer_login == world_g4.runtime_login,
          "006: CordisLifecycleDriver constructs on real runtime/readonly sessions")
    scanner = CordisDisposeScanner(world_g4.observer)
    check(scanner.profile == "g4",
          "006: the verified observer is on the exact g4 chain")
    check(scanner.observer_login == world_g4.observer_login,
          "006: the scanner binds the readonly LOGIN")

    duck = DuckReadOnlyScanner(world_g4.observer)
    result = fx.assert_zero_write(
        world_g4.observer, lambda: lifecycle.run_once(duck),
        label="006 duck-typed scanner round")
    check(duck.calls == 1, "006: run_once drove the duck-typed scanner once")
    check(result.outcome == "idle", "006: an empty page yields the idle outcome")
    check(result.step is None and result.scanned == 0 and result.pages == 1,
          "006: the empty-page round reports no step, no scan and one page")
    check(result.next_cursor_position is None,
          "006: an empty page reports no continuation cursor")

    # Recorded boundary: the g4v2 chain used by 001-005 is outside the exact
    # OBSERVER_PROFILE_CHAINS table, so dispose/lifecycle observers cannot be
    # verified there.  This is a profile-table limit, not an ACL widening.
    world_g4v2.observer.rollback()
    expect_authority_unavailable(
        "006: a g4v2 observer is outside OBSERVER_PROFILE_CHAINS (g2/g4 only)",
        lambda: verify_query_observer(world_g4v2.observer),
    )


def run_gate() -> None:
    worlds: list[SimpleNamespace] = []
    world_g4v2 = open_world("g4v2 world", "g8f-observer-g4v2", "g4v2",
                            migrations.G4V2_REQUIRED_VERSIONS, with_loader=True)
    worlds.append(world_g4v2)
    world_g4 = open_world("g4 world", "g8f-observer-g4", "g4",
                          migrations.G4_REQUIRED_VERSIONS, with_loader=False)
    worlds.append(world_g4)
    try:
        fixture = build_fixture(world_g4v2)
        for name, call in (
            ("F1-OBS-001", lambda: vector_001_observer_authority(world_g4v2)),
            ("F1-OBS-002", lambda: vector_002_read_only_reread(world_g4v2, fixture)),
            ("F1-OBS-003", lambda: vector_003_observer_cannot_drive(world_g4v2, fixture)),
            ("F1-OBS-004", lambda: vector_004_reconnect_counters(world_g4v2, fixture)),
            ("F1-OBS-005", lambda: vector_005_repeat_reads(world_g4v2, fixture)),
            ("F1-OBS-006", lambda: vector_006_seams(world_g4v2, world_g4)),
        ):
            before = CASES
            call()
            VECTOR_CASES[name] = CASES - before
    finally:
        # Cleanup is itself a gate step.  When the body already failed, keep the
        # original error visible instead of overwriting it with a cleanup error.
        pending = sys.exc_info()[0] is not None
        failure: BaseException | None = None
        for world in reversed(worlds):
            try:
                close_world(world)
            except BaseException as exc:  # noqa: BLE001 - cleanup is a real gate step
                failure = failure or exc
        if failure is not None and not pending:
            raise failure


def main() -> int:
    try:
        run_gate()
    except Exception as exc:  # noqa: BLE001 - the gate reports its own failure line
        detail = " ".join(str(exc).split()) or type(exc).__name__
        print(f"[failed] {GATE}; cases={CASES}; error={detail}", file=sys.stderr)
        return 1
    print(json.dumps({"slice": "g8f-observer-isolation", "cases": CASES,
                      "vector_cases": VECTOR_CASES}, sort_keys=True, separators=(",", ":")))
    print(f"[passed] {GATE}; cases={CASES}; live=true")
    return 0


if __name__ == "__main__":
    sys.exit(main())
