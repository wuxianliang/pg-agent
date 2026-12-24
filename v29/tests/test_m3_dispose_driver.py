#!/usr/bin/env python3
"""V29 M3-C gate for the autonomous Cordis dispose driver.

Default mode is pure static fault injection and never opens a socket.  ``--live``
uses disposable PostgreSQL ScratchCluster instances, the registered g2 migration
chain, an ordinary runtime LOGIN on the tested writer path, ordinary readonly
LOGINs for scanner/observer paths, and bootstrap only for fixture setup/readback.
"""
from __future__ import annotations

import ast
import copy
import inspect
import json
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = Path(__file__).resolve().parent
for path in (str(ROOT), str(TEST_DIR)):
    if path not in sys.path:
        sys.path.insert(0, path)

import cordis_b5_fixture as fx  # noqa: E402
import test_cordis_inverse as inverse_gate  # noqa: E402
import test_cordis_pin as pin_gate  # noqa: E402
import test_m2_port_boundary as boundary  # noqa: E402
import test_m3_dispose_scanner as scanner_gate  # noqa: E402
from v29.contracts.envelope import canonical_digest, canonical_json_bytes  # noqa: E402
from v29.cordis.dispose_driver import (  # noqa: E402
    DRIVER_EFFECT_SQL,
    DRIVER_HOST_IO_PRESENT_SQL,
    DRIVER_RECEIPT_SQL,
    DRIVER_REVALIDATE_COLUMNS,
    DRIVER_REVALIDATE_SQL,
    DRIVER_TABLE_AUTHORITY_PROBE_SQL,
    DRIVER_TABLES,
    CordisDisposeDriver,
    dispose_request_key,
)
from v29.cordis.dispose_scanner import CordisDisposeScanner  # noqa: E402
from v29.cordis.sql_command_port import (  # noqa: E402
    COMMAND_EXECUTE_SQL,
    CORDIS_G_LOCK_ACQUIRE_SQL,
    CORDIS_G_LOCK_PROOF_SQL,
    SqlCommandPort,
    command_effect_id,
)
from v29.cordis.sql_port_boundary import PortError, principal_id_for_login  # noqa: E402
from v29.cordis.sql_query_port import (  # noqa: E402
    OBSERVER_AUTHORITY_PROBE_SQL,
    OBSERVER_PROFILE_CHAINS,
    OBSERVER_PROFILE_PROBE_SQL,
    SET_TRANSACTION_READ_ONLY_SQL,
)

STATIC_CASES = 0
LIVE_CASES = 0
STATIC_WRITER_LOGIN = scanner_gate.STATIC_CHAIN_ACTOR
STATIC_OBSERVER_LOGIN = scanner_gate.STATIC_OBSERVER_LOGIN


def check(condition: bool, label: str) -> None:
    global STATIC_CASES
    STATIC_CASES += 1
    if not condition:
        raise AssertionError(label)


def check_live(condition: bool, label: str) -> None:
    global LIVE_CASES
    LIVE_CASES += 1
    if not condition:
        raise AssertionError(label)


def expect_port_error(code: str, fn: Callable[[], Any], label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        return exc
    check(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


def valid_driver_table_authority() -> list[tuple[Any, ...]]:
    return [(table, True, False, False, False, False) for table in DRIVER_TABLES]


class FakeDriverCursor(boundary.FakeCursor):
    def close(self) -> None:
        self.closed = True

    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        check(not self.closed, "fake driver cursor used after close")
        self.connection.execute_log.append((sql, params))
        self.connection._status = 2
        try:
            rows, _type_code = self.connection._execute_result(sql, params)
        except BaseException:
            self.connection._status = 3
            raise
        self._rows = list(rows)
        self._index = 0
        if sql == DRIVER_REVALIDATE_SQL:
            self.description = [scanner_gate.NamedColumn(name) for name in DRIVER_REVALIDATE_COLUMNS]
        elif sql == COMMAND_EXECUTE_SQL:
            self.description = [boundary.FakeColumn(17)]
        elif sql == DRIVER_TABLE_AUTHORITY_PROBE_SQL:
            self.description = [scanner_gate.NamedColumn(name) for name in ("table_name", "select", "insert", "update", "delete", "truncate")]
        else:
            self.description = [boundary.FakeColumn(25)]


class FakeWriterConnection(boundary.FakeConnection):
    def __init__(
        self,
        *,
        facts_row: tuple[Any, ...],
        receipt_rows: list[Any] | None = None,
        reply: bytes,
        advance_pgcode: str | None = None,
    ) -> None:
        super().__init__(login=STATIC_WRITER_LOGIN, group="v29_runtime", reply=reply)
        self.membership_rows = [("v29_runtime",)]
        self.facts_row = facts_row
        self.receipt_rows = list(receipt_rows or [])
        self.advance_pgcode = advance_pgcode
        self.advance_calls = 0
        self.txid = 991

    def _execute_result(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        fault = self.probe_faults.get(sql)
        if fault is not None:
            raise fault
        if sql == CORDIS_G_LOCK_ACQUIRE_SQL:
            return [(None,)], 2278
        if sql == CORDIS_G_LOCK_PROOF_SQL:
            return [(self.txid, True)], 16
        if sql == DRIVER_REVALIDATE_SQL:
            check(params == (scanner_gate.STATIC_INSTALL_ID,), "writer revalidation binds exactly the candidate install")
            return [self.facts_row], 25
        if sql == DRIVER_RECEIPT_SQL:
            return list(self.receipt_rows), 25
        if sql == COMMAND_EXECUTE_SQL:
            self.advance_calls += 1
            if self.advance_pgcode is not None:
                raise boundary.FakeDbError(pgcode=self.advance_pgcode)
            return [(memoryview(self.reply),)], 17
        return super()._execute_result(sql, params)

    def cursor(self) -> FakeDriverCursor:
        return FakeDriverCursor(self)


class FakeObserverConnection(boundary.FakeConnection):
    def __init__(
        self,
        *,
        facts_row: tuple[Any, ...],
        receipt_rows: list[Any] | None = None,
        effect_rows: list[Any] | None = None,
        host_io_present: bool = False,
    ) -> None:
        super().__init__(login=STATIC_OBSERVER_LOGIN, group="v29_readonly")
        self.membership_rows = [("v29_readonly",)]
        self.authority_row = scanner_gate.valid_observer_authority()
        self.facts_row = facts_row
        self.receipt_rows = list(receipt_rows or [])
        self.effect_rows = list(effect_rows or [])
        self.host_io_present = host_io_present

    def _execute_result(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        fault = self.probe_faults.get(sql)
        if fault is not None:
            raise fault
        if sql == SET_TRANSACTION_READ_ONLY_SQL:
            return [], 25
        if sql == OBSERVER_AUTHORITY_PROBE_SQL:
            return [self.authority_row], 16
        if sql == OBSERVER_PROFILE_PROBE_SQL:
            return [tuple(row) for row in OBSERVER_PROFILE_CHAINS["g2"]], 25
        if sql == DRIVER_TABLE_AUTHORITY_PROBE_SQL:
            return valid_driver_table_authority(), 25
        if sql == DRIVER_REVALIDATE_SQL:
            return [self.facts_row], 25
        if sql == DRIVER_RECEIPT_SQL:
            return list(self.receipt_rows), 25
        if sql == DRIVER_EFFECT_SQL:
            return list(self.effect_rows), 25
        if sql == DRIVER_HOST_IO_PRESENT_SQL:
            return [(self.host_io_present,)], 16
        return super()._execute_result(sql, params)

    def cursor(self) -> FakeDriverCursor:
        return FakeDriverCursor(self)


def static_row(*, with_continuation: bool = False) -> tuple[Any, ...]:
    return scanner_gate.static_scan_row(with_continuation=with_continuation, event_progress=True)


def static_candidate(row: tuple[Any, ...]) -> Any:
    observer = scanner_gate.FakeScannerConnection(scan_rows=[row])
    scanner = CordisDisposeScanner(observer)
    page = scanner.scan_page()
    check(len(page.candidates) == 1, "static fixture row projects exactly one candidate")
    return page.candidates[0]


def fresh_identity(candidate: Any, port: SqlCommandPort) -> tuple[str, str, bytes, str]:
    key = dispose_request_key(candidate.install_id, candidate.dispose_step_anchor)
    effect_id = str(command_effect_id(port.principal_id, "command_dispose", key))
    payload = {"install_id": candidate.install_id}
    payload_bytes = canonical_json_bytes(payload)
    return key, effect_id, payload_bytes, canonical_digest(payload)


def committed_response(effect_id: str) -> dict[str, Any]:
    return {"v": 1, "disposition": "committed", "effect_id": effect_id, "emitted": [], "revision": 0, "claim": None}


def make_static_driver(
    *,
    receipt_rows: list[Any] | None = None,
    reply: bytes | None = None,
    advance_pgcode: str | None = None,
    observer_receipt_rows: list[Any] | None = None,
    observer_effect_rows: list[Any] | None = None,
) -> tuple[CordisDisposeDriver, FakeWriterConnection, FakeObserverConnection, Any, str, str, bytes, str]:
    row = static_row(with_continuation=False)
    candidate = static_candidate(row)
    facts_row = row[: len(DRIVER_REVALIDATE_COLUMNS)]
    probe_port = SqlCommandPort(FakeWriterConnection(facts_row=facts_row, reply=b"{}", advance_pgcode=None))
    key, effect_id, payload_bytes, digest = fresh_identity(candidate, probe_port)
    response = committed_response(effect_id)
    raw_reply = reply if reply is not None else canonical_json_bytes(response)
    writer = FakeWriterConnection(
        facts_row=facts_row,
        receipt_rows=receipt_rows,
        reply=raw_reply,
        advance_pgcode=advance_pgcode,
    )
    port = SqlCommandPort(writer)
    observer = FakeObserverConnection(
        facts_row=facts_row,
        receipt_rows=observer_receipt_rows,
        effect_rows=observer_effect_rows,
    )
    driver = CordisDisposeDriver(port, observer)
    writer.execute_log.clear()
    writer.commit_count = 0
    writer.rollback_count = 0
    observer.execute_log.clear()
    observer.commit_count = 0
    observer.rollback_count = 0
    return driver, writer, observer, candidate, key, effect_id, payload_bytes, digest


def exact_receipt(kind: str, effect_id: str, payload_bytes: bytes, digest: str, response: dict[str, Any], *, state: str = "committed") -> tuple[Any, ...]:
    return (kind, effect_id, memoryview(payload_bytes), digest, state, copy.deepcopy(response))


def check_static_source_and_api() -> None:
    source = inspect.getsource(sys.modules["v29.cordis.dispose_driver"])
    normalized_sql = " ".join(DRIVER_REVALIDATE_SQL.split()).upper()
    check("WHERE I.INSTALL_ID=%S::UUID" in normalized_sql, "driver revalidation is exact single-install projection")
    check("I.STATE = 'DISPOSE_PENDING'" not in normalized_sql, "driver revalidation reads current state rather than filtering it away")
    check("FOR UPDATE" not in normalized_sql and "FOR SHARE" not in normalized_sql, "driver revalidation is read-only and takes no row write locks")
    check("INSERT INTO" not in normalized_sql and "DELETE FROM" not in normalized_sql and "V29_CORDIS.ADVANCE" not in normalized_sql,
          "driver revalidation SQL contains no write or advance invocation")
    for fragment in ("C.KIND = 'COMMAND_RECONCILE'", "EVENT_KIND = 'INSTALL_DISPOSE_PROGRESS'", "ORDER BY EV.GLOBAL_SEQ DESC"):
        check(fragment in normalized_sql, f"driver revalidation missing authority fragment {fragment}")
    probe = " ".join(DRIVER_TABLE_AUTHORITY_PROBE_SQL.split()).upper()
    for table in DRIVER_TABLES:
        check(f"'{table.upper()}'" in probe, f"driver observer ACL probe covers {table}")
    for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        check(privilege in probe, f"driver observer ACL probe rejects {privilege}")
    for forbidden in ("self._port.execute(", "psycopg.connect", "psycopg2.connect", "os.environ", "v24.cordis.dp6"):
        check(forbidden not in source, f"driver module does not use {forbidden}")
    for forbidden_sql in ("INSERT INTO V29_CORDIS", "UPDATE V29_CORDIS", "DELETE FROM V29_CORDIS", "TRUNCATE V29_CORDIS"):
        check(forbidden_sql not in source.upper(), f"driver source contains no direct write {forbidden_sql}")
    check(".commit(" not in source, "driver never owns or wraps a commit outside the locked primitive")
    tree = ast.parse(source)
    public_execute_calls = 0
    locked_contexts = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute":
            value = node.func.value
            if isinstance(value, ast.Attribute) and value.attr == "_port":
                public_execute_calls += 1
        if isinstance(node, ast.With):
            for item in node.items:
                if isinstance(item.context_expr, ast.Name) and item.context_expr.id == "execution":
                    locked_contexts += 1
    check(public_execute_calls == 0, "AST proves the driver never calls public SqlCommandPort.execute")
    check(locked_contexts == 1, "AST proves the driver uses exactly one locked execution context")
    signature = inspect.signature(CordisDisposeDriver)
    check(list(signature.parameters) == ["command_port", "observer_connection"], "driver constructor public API is fixed")
    step_signature = inspect.signature(CordisDisposeDriver.step)
    check(list(step_signature.parameters) == ["self", "candidate"], "driver step public API accepts one scanner candidate")


def check_static_key_and_receipt_lanes() -> None:
    row = static_row(with_continuation=False)
    candidate = static_candidate(row)
    expected_key = f"cordis/m3/dispose/{candidate.install_id}/{candidate.dispose_step_anchor}"
    check(dispose_request_key(candidate.install_id, candidate.dispose_step_anchor) == expected_key,
          "stable request key is install_id plus immutable dispose-step anchor")
    expect_port_error("invalid_request", lambda: dispose_request_key("AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA", candidate.dispose_step_anchor),
                      "stable key rejects noncanonical install id")
    expect_port_error("invalid_request", lambda: dispose_request_key(candidate.install_id, "z" * 64),
                      "stable key rejects malformed anchor material")

    driver, writer, _observer, candidate, key, effect_id, payload_bytes, digest = make_static_driver()
    check(key == expected_key and writer.advance_calls == 0, "fresh dispose selection derives the stable storage key before SQL")
    check(effect_id == str(command_effect_id(driver.principal_id, "command_dispose", key)),
          "fresh dispose effect id is the frozen storage identity derivation")

    response = committed_response(effect_id)
    replay_receipt = exact_receipt("command_dispose", effect_id, payload_bytes, digest, response)
    driver, writer, _observer, _candidate, _key, _effect, _payload, _digest = make_static_driver(receipt_rows=[replay_receipt])
    result = driver.step(candidate)
    check(result.outcome == "replay" and result.receipt_exact is True and result.advance_called is False,
          "exact same-key committed receipt classifies replay without advance")
    check(writer.advance_calls == 0 and writer.commit_count == 0 and writer.rollback_count == 1,
          "exact replay is zero-write rollback with no advance call")

    pending = exact_receipt("command_dispose", effect_id, payload_bytes, digest, response, state="pending")
    driver, writer, _observer, _candidate, _key, _effect, _payload, _digest = make_static_driver(receipt_rows=[pending])
    result = driver.step(candidate)
    check(result.outcome == "unknown" and result.reason == "receipt_not_committed" and result.advance_called is False,
          "pending same-key receipt classifies unknown and is not retried")
    check(writer.advance_calls == 0, "pending receipt never re-enters advance")

    conflict = exact_receipt("command_dispose", effect_id, canonical_json_bytes({"install_id": scanner_gate.STATIC_SCOPE_ID}), digest, response)
    driver, writer, _observer, _candidate, _key, _effect, _payload, _digest = make_static_driver(receipt_rows=[conflict])
    result = driver.step(candidate)
    check(result.outcome == "refused" and result.reason == "receipt_conflict" and result.advance_called is False,
          "same-key byte mismatch is a conflict refusal, not a retry")
    check(writer.advance_calls == 0, "conflict receipt never reaches advance")


def check_static_constructor_authority() -> None:
    row = static_row(with_continuation=False)
    facts_row = row[: len(DRIVER_REVALIDATE_COLUMNS)]
    loader_port = SqlCommandPort(boundary.FakeConnection())
    observer = FakeObserverConnection(facts_row=facts_row)
    expect_port_error(
        "authority_unavailable",
        lambda: CordisDisposeDriver(loader_port, observer),
        "driver rejects a loader-admin command port even though loader can execute advance",
    )
    writer = FakeWriterConnection(facts_row=facts_row, reply=b"{}")
    runtime_port = SqlCommandPort(writer)
    expect_port_error(
        "authority_unavailable",
        lambda: CordisDisposeDriver(runtime_port, writer),
        "driver rejects the writer connection as its observer",
    )


def check_static_error_mapping_and_candidate_validation() -> None:
    driver, writer, _observer, candidate, _key, _effect, _payload, _digest = make_static_driver(advance_pgcode="0A000")
    result = driver.step(candidate)
    check(result.outcome == "refused" and result.reason == "sqlstate_0a000" and result.advance_called is True,
          "SQLSTATE 0A000 maps to deterministic refused rather than transient retry")
    check(writer.advance_calls == 1 and writer.commit_count == 0 and writer.rollback_count == 1,
          "unsupported precommit error rolls back exactly once and is not retried")

    driver, writer, _observer, candidate, _key, _effect, _payload, _digest = make_static_driver()
    bad = copy.copy(candidate)
    object.__setattr__(bad, "dispose_step_anchor", "f" * 64)
    result = driver.step(bad)
    check(result.outcome == "refused" and result.reason == "invalid_candidate" and result.advance_called is False,
          "internally inconsistent candidate fails closed before SQL")
    check(writer.execute_log == [], "invalid candidate touches no writer connection")

    driver, writer, _observer, candidate, _key, _effect, _payload, _digest = make_static_driver()
    writer.commit_error = boundary.FakeDbError("server closed the connection")
    writer.commit_error_status = 4
    writer.commit_error_closed = 1
    result = driver.step(candidate)
    check(result.outcome == "unknown" and result.reason == "commit_unknown" and result.advance_called is True,
          "commit acknowledgement loss classifies unknown")
    check(writer.advance_calls == 1 and driver.discarded is True,
          "commit unknown discards the writer and never auto-replays advance")


def check_static() -> None:
    check_static_source_and_api()
    check_static_constructor_authority()
    check_static_key_and_receipt_lanes()
    check_static_error_mapping_and_candidate_validation()


def unique_root_payload(identity: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    return payload


def install_unique(connection: Any, identity: str) -> tuple[dict[str, Any], fx.CommandResult]:
    payload = unique_root_payload(identity)
    result = fx.install_root(connection, payload=payload, request_key="m3c/install/" + uuid.uuid4().hex, label=identity)
    check_live(result.response.get("disposition") == "committed", f"{identity}: install commits")
    return payload, result


def install_owned_unique(chain: fx.ScratchChain, owner: fx.OwnerRef, identity: str) -> tuple[dict[str, Any], fx.CommandResult]:
    result = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        identity=identity,
        request_key="m3c/install-owned/" + uuid.uuid4().hex,
        label=identity,
    )
    check_live(result.response.get("disposition") == "committed", f"{identity}: owned install commits")
    return result.payload, result


def scan_all(scanner: CordisDisposeScanner, *, limit: int = 64) -> list[Any]:
    cursor = None
    seen: list[Any] = []
    for _round in range(limit):
        page = scanner.scan_page(cursor)
        if not page.candidates:
            return seen
        seen.extend(page.candidates)
        cursor = page.next_install_id
    raise AssertionError("scanner keyset did not terminate")


def candidate_by_id(scanner: CordisDisposeScanner, install_id: str) -> Any:
    matches = [candidate for candidate in scan_all(scanner) if candidate.install_id == install_id]
    check_live(len(matches) == 1, f"expected exactly one scanner candidate for {install_id}")
    return matches[0]


def live_driver(chain: fx.ScratchChain) -> tuple[Any, Any, Any, CordisDisposeScanner, CordisDisposeDriver]:
    runtime = fx.open_login(chain.cluster, "v29_runtime")
    scanner_login = fx.open_login(chain.cluster, "v29_readonly")
    observer_login = fx.open_login(chain.cluster, "v29_readonly")
    scanner = CordisDisposeScanner(scanner_login.connection)
    driver = CordisDisposeDriver(SqlCommandPort(runtime.connection), observer_login.connection)
    return runtime, scanner_login, observer_login, scanner, driver


def close_handles(*handles: Any) -> None:
    for handle in handles:
        try:
            handle.connection.rollback()
        except Exception:
            pass
        try:
            handle.connection.close()
        except Exception:
            pass


def initial_dispose(runtime: Any, install_id: str, label: str) -> fx.CommandResult:
    result = fx.dispose(runtime.connection, install_id, request_key="m3c/dispose-init/" + uuid.uuid4().hex, label=label)
    check_live(result.response.get("disposition") == "committed", f"{label}: initial dispose commits")
    return result


def mutate_bootstrap(connection: Any, statements: list[tuple[str, tuple[Any, ...]]]) -> None:
    connection.rollback()
    try:
        with connection.cursor() as cursor:
            cursor.execute("RESET ROLE")
            cursor.execute("SET session_replication_role = replica")
            cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
            for statement, params in statements:
                cursor.execute(statement, params)
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SET session_replication_role = DEFAULT")
        connection.rollback()


def run_g2_core_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3c-core") as chain:
        runtime = scanner_login = observer_login = None
        try:
            runtime, scanner_login, observer_login, scanner, driver = live_driver(chain)
            check_live(driver.writer_login == runtime.login and driver.observer_login == observer_login.login,
                       "driver binds fixed runtime writer and independent readonly observer")
            check_live(driver.profile == "g2", "driver observer verifies the exact g2 migration profile")
            root_payload, _root_install = install_unique(chain.login_connection, "m3c-core-root")
            root_activation = fx.activate(chain.login_connection, chain.bootstrap, root_payload["fiber_id"], label="core root activation")
            owner = root_activation.owner

            payload, _install = install_owned_unique(chain, owner, "m3c-normal")
            initial_dispose(runtime, payload["install_id"], "normal initial dispose")
            normal_candidate = candidate_by_id(scanner, payload["install_id"])
            normal_key = dispose_request_key(normal_candidate.install_id, normal_candidate.dispose_step_anchor)
            check_live(normal_key == f"cordis/m3/dispose/{payload['install_id']}/{normal_candidate.dispose_step_anchor}",
                       "live stable key uses exact install and anchor material")
            normal_result = driver.step(normal_candidate)
            check_live(normal_result.outcome == "progressed" and normal_result.advance_called is True,
                       "normal dispose step progresses through the sole SQL write path")
            check_live(normal_result.request_key == normal_key and normal_result.receipt_exact is True,
                       "normal dispose persists the exact stable-key receipt")
            check_live(normal_result.postcommit_anchor not in (None, normal_candidate.dispose_step_anchor),
                       "normal dispose post-commit observer sees persistent anchor progress")

            def stale_step() -> Any:
                return driver.step(normal_candidate)
            stale = fx.assert_zero_write(chain.bootstrap, stale_step, label="stale anchor driver zero-write")
            check_live(stale.outcome == "deferred" and stale.reason == "stale_anchor" and stale.advance_called is False,
                       "anchor change makes the old candidate stale-deferred with zero write")

            loader_payload, _loader_install = install_owned_unique(chain, owner, "m3c-loader-chain")
            loader_initial = fx.dispose(
                chain.login_connection,
                loader_payload["install_id"],
                request_key="m3c/loader-dispose/" + uuid.uuid4().hex,
                label="loader actor initial dispose",
            )
            check_live(loader_initial.response.get("disposition") == "committed", "loader chain initial dispose commits")
            loader_candidate = candidate_by_id(scanner, loader_payload["install_id"])
            refused = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(loader_candidate),
                label="actor mismatch driver zero-write",
            )
            check_live(refused.outcome == "refused" and refused.reason == "actor_mismatch" and refused.advance_called is False,
                       "loader-created chain remains visible but is refused as actor_mismatch")

            loader_cont_payload, _loader_cont_install = install_owned_unique(chain, owner, "m3c-loader-continuation")
            fx.activate(chain.login_connection, chain.bootstrap, loader_cont_payload["fiber_id"], label="loader continuation activation")
            fx.dispose(
                chain.login_connection,
                loader_cont_payload["install_id"],
                request_key="m3c/loader-cont-init/" + uuid.uuid4().hex,
                label="loader continuation initial dispose",
            )
            loader_step = fx.dispose(
                chain.login_connection,
                loader_cont_payload["install_id"],
                request_key="m3c/loader-cont-step/" + uuid.uuid4().hex,
                label="loader continuation allocating dispose",
            )
            check_live(loader_step.response.get("disposition") == "committed" and bool(loader_step.response.get("emitted")),
                       "loader continuation precondition allocates a ready continuation")
            loader_cont_candidate = candidate_by_id(scanner, loader_cont_payload["install_id"])
            check_live(len(loader_cont_candidate.ready_continuations) == 1
                       and loader_cont_candidate.ready_continuations[0].request_actor == chain.login,
                       "loader-chain continuation remains visible with its original loader actor")
            loader_cont_refused = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(loader_cont_candidate),
                label="loader continuation actor mismatch zero-write",
            )
            check_live(loader_cont_refused.outcome == "refused" and loader_cont_refused.reason == "actor_mismatch",
                       "ready continuation with loader actor is refused as actor_mismatch before identity comparison")

            cont_payload, _cont_install = install_owned_unique(chain, owner, "m3c-continuation")
            fx.activate(chain.login_connection, chain.bootstrap, cont_payload["fiber_id"], label="continuation activation")
            initial_dispose(runtime, cont_payload["install_id"], "continuation initial dispose")
            cont_candidate = candidate_by_id(scanner, cont_payload["install_id"])
            first = driver.step(cont_candidate)
            check_live(first.outcome == "progressed" and bool(first.response and first.response.get("emitted")),
                       "active dispose first step commits and emits a reconcile continuation")
            ready_candidate = candidate_by_id(scanner, cont_payload["install_id"])
            check_live(len(ready_candidate.ready_continuations) == 1, "scanner projects exactly one ready continuation")
            continuation = ready_candidate.ready_continuations[0]
            check_live(continuation.effect_id == first.response["emitted"][0] and continuation.request_actor == runtime.login,
                       "ready continuation preserves SQL-persisted effect identity and runtime actor")
            consumed = driver.step(ready_candidate)
            check_live(consumed.outcome == "progressed" and consumed.effect_id == continuation.effect_id,
                       "ready continuation is consumed with its exact original persisted identity")
            check_live(consumed.request_key == continuation.request_key and consumed.receipt_exact is True,
                       "ready continuation uses the reserved key and exact canonical payload")
            row = fx._effect_row(chain.bootstrap, continuation.effect_id)
            check_live(row["status"] == "succeeded" and row["request_actor"] == runtime.login and row["input"] == continuation.payload,
                       "post-commit readback proves original continuation effect succeeded unchanged")

            replay_payload, _replay_install = install_owned_unique(chain, owner, "m3c-replay")
            fx.activate(chain.login_connection, chain.bootstrap, replay_payload["fiber_id"], label="replay activation")
            seq = fx._fiber_control_seq(chain.bootstrap, replay_payload["fiber_id"])
            off = fx.reconcile(
                chain.login_connection,
                replay_payload["fiber_id"],
                "off",
                seq,
                request_key="m3c/unconsumed-off/" + uuid.uuid4().hex,
                label="unconsumed off slot",
            )
            check_live(off.response.get("disposition") == "committed" and len(off.response.get("emitted", [])) == 1,
                       "unconsumed non-dispose reconcile slot precondition exists")
            initial_dispose(runtime, replay_payload["install_id"], "replay initial dispose")
            replay_candidate = candidate_by_id(scanner, replay_payload["install_id"])
            check_live(len(replay_candidate.ready_continuations) == 0,
                       "non-dispose-chain reconcile slot is not projected as a dispose continuation")
            first_replay_step = driver.step(replay_candidate)
            check_live(first_replay_step.outcome == "progressed" and first_replay_step.postcommit_anchor == replay_candidate.dispose_step_anchor,
                       "wait_slot empty commit consumes the stable key without moving the dispose anchor")
            replay_candidate2 = candidate_by_id(scanner, replay_payload["install_id"])
            check_live(replay_candidate2.dispose_step_anchor == replay_candidate.dispose_step_anchor,
                       "same-key replay precondition keeps the same immutable anchor")
            replay = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(replay_candidate2),
                label="same-key exact replay zero-write",
            )
            check_live(replay.outcome == "replay" and replay.advance_called is False and replay.receipt_exact is True,
                       "same stable key replays the authoritative receipt without a second advance")

            privilege_rows = fx._read_dicts(
                runtime.connection,
                """
                SELECT t.table_name::text,
                       has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'INSERT') AS ins,
                       has_any_column_privilege(session_user,'v29_cordis.'||t.table_name,'UPDATE') AS upd,
                       has_table_privilege(session_user,'v29_cordis.'||t.table_name,'DELETE') AS del,
                       has_table_privilege(session_user,'v29_cordis.'||t.table_name,'TRUNCATE') AS tru
                FROM (VALUES ('contributions'),('debts'),('effects'),('episodes'),('events'),('fibers'),('installs'),('pins'),('requests'),('runs')) t(table_name)
                ORDER BY t.table_name
                """,
            )
            runtime.connection.rollback()
            check_live(len(privilege_rows) == 10 and all(not row["ins"] and not row["upd"] and not row["del"] and not row["tru"] for row in privilege_rows),
                       "fixed runtime writer has no direct INSERT/UPDATE/DELETE/TRUNCATE privilege on Cordis domain tables")
            try:
                with runtime.connection.cursor() as cursor:
                    cursor.execute("UPDATE v29_cordis.installs SET state=state WHERE false")
                runtime.connection.commit()
                check_live(False, "direct runtime table update unexpectedly succeeded")
            except Exception as exc:
                runtime.connection.rollback()
                check_live((getattr(exc, "sqlstate", None) or getattr(exc, "pgcode", None)) == "42501",
                           "direct runtime table write is denied with SQLSTATE 42501")

            host_payload, _host_install = install_owned_unique(chain, owner, "m3c-hostio")
            initial_dispose(runtime, host_payload["install_id"], "host_io initial dispose")
            empty_input: dict[str, Any] = {}
            mutate_bootstrap(
                chain.bootstrap,
                [
                    (
                        """
                        INSERT INTO v29_cordis.effects(effect_id,kind,status,fiber_id,input,input_digest,request_actor,settled_at)
                        VALUES (%s::uuid,'host_io','cancelled',%s::uuid,%s::jsonb,%s,%s,now())
                        """,
                        (str(uuid.uuid4()), host_payload["fiber_id"], "{}", canonical_digest(empty_input), runtime.login),
                    )
                ],
            )
            host_candidate = candidate_by_id(scanner, host_payload["install_id"])
            unsupported = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(host_candidate),
                label="host_io unsupported driver zero-write",
            )
            check_live(unsupported.outcome == "refused" and unsupported.reason == "host_io" and unsupported.advance_called is True,
                       "SQL deterministic unsupported host_io maps to refused with stable reason and no retry")
        finally:
            close_handles(*[handle for handle in (runtime, scanner_login, observer_login) if handle is not None])
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-driver-live lane=core profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def run_g2_pin_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3c-pin") as chain:
        runtime = scanner_login = observer_login = None
        try:
            runtime, scanner_login, observer_login, scanner, driver = live_driver(chain)
            root_payload, _root = install_unique(chain.login_connection, "m3c-pin-root")
            activation = fx.activate(chain.login_connection, chain.bootstrap, root_payload["fiber_id"], label="pin root activation")
            provider_install, _provider_active = pin_gate._install_active(
                chain, activation.owner, provides=["m3c-pin-service"], label="pin provider"
            )
            pin_gate._install_active(chain, activation.owner, requires=["m3c-pin-service"], label="pin consumer")
            pin_count = int(fx._read_dicts(chain.bootstrap, "SELECT count(*) AS count FROM v29_cordis.pins WHERE released_at IS NULL")[0]["count"])
            check_live(pin_count == 1, "external active pin precondition exists")
            target = provider_install.payload["install_id"]
            initial_dispose(runtime, target, "pin initial dispose")
            deferred = None
            before = None
            continuation_key = None
            for round_index in range(24):
                candidate = candidate_by_id(scanner, target)
                check_live(candidate.active_pin_count == 1, "scanner diagnostic sees the active physical pin")
                before = fx.snapshot(chain.bootstrap)
                result = driver.step(candidate)
                if result.outcome == "deferred":
                    deferred = result
                    continuation_key = result.request_key
                    break
                check_live(result.outcome == "progressed", f"pin round {round_index} unexpectedly {result.outcome}:{result.reason}")
            check_live(deferred is not None, "active pin eventually defers a dispose continuation")
            after = fx.snapshot(chain.bootstrap)
            check_live(fx.snapshot_diff(before, after) == {}, "pin-deferred continuation leaves complete zero-write state")
            check_live(deferred.advance_called is True and deferred.response and deferred.response.get("disposition") == "deferred",
                       "pin deferral is SQL-decided deferred after exactly one advance call")
            if continuation_key is not None:
                receipts = fx._read_dicts(
                    chain.bootstrap,
                    "SELECT count(*) AS count FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
                    (str(driver.principal_id), continuation_key),
                )
                check_live(int(receipts[0]["count"]) == 0, "pin deferral writes no command receipt")
        finally:
            close_handles(*[handle for handle in (runtime, scanner_login, observer_login) if handle is not None])
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-driver-live lane=pin profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def resolve_debt(operator: Any, debt_id: Any, kind: str, ref: str) -> dict[str, Any]:
    request = canonical_json_bytes(
        {
            "schema": "v29-cordis-command-request/v1",
            "v": 1,
            "principal": operator.login,
            "request_key": "m3c-dr-" + ref,
            "method": "debt_resolve",
            "payload": {"debt_id": str(debt_id), "resolution_kind": kind, "resolution_ref": ref, "evidence_ref": "ev-" + ref},
        }
    )
    with operator.connection.cursor() as cursor:
        cursor.execute("SELECT v29_cordis.debt_resolve(%s::bytea)", (request,))
        raw = bytes(cursor.fetchone()[0]).decode()
    operator.connection.commit()
    return json.loads(raw)


def run_g2_debt_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3c-debt") as chain:
        runtime = scanner_login = observer_login = operator = None
        try:
            runtime, scanner_login, observer_login, scanner, driver = live_driver(chain)
            operator = fx.open_login(chain.cluster, "v29_operator")
            root_payload, _root = install_unique(chain.login_connection, "m3c-debt-root")
            activation = fx.activate(chain.login_connection, chain.bootstrap, root_payload["fiber_id"], label="debt root activation")
            install, active = inverse_gate._install_active(chain, activation.owner, provides=["m3c-debt-low"], label="inverse target")
            fiber_id = install.payload["fiber_id"]
            inverse_gate._insert_contribution(
                chain.bootstrap,
                fiber_id,
                active.episode_id,
                20,
                "service",
                {"op": "unknown", "debt": {"reason": "m3c-driver"}},
                realm="root",
                key="m3c-unknown-inverse",
            )
            fx.enter_closing(chain.login_connection, chain.bootstrap, fiber_id, label="inverse debt closing")
            debts = fx._read_dicts(
                chain.bootstrap,
                "SELECT * FROM v29_cordis.debts WHERE fiber_id=%s::uuid AND episode_id=%s::uuid AND kind='inverse'",
                (fiber_id, active.episode_id),
            )
            check_live(len(debts) == 1 and debts[0]["state"] == "open", "open inverse debt precondition exists")
            target = install.payload["install_id"]
            initial_dispose(runtime, target, "inverse initial dispose")
            candidate = candidate_by_id(scanner, target)
            check_live(candidate.unknown_inverse_count == 1 and candidate.open_or_reconciling_debt_count == 1,
                       "scanner diagnostics see both physical unknown inverse and open debt")
            blocked = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(candidate),
                label="unknown inverse driver zero-write",
            )
            check_live(blocked.outcome == "deferred" and blocked.reason == "blocked_unknown:inverse" and blocked.advance_called is True,
                       "unknown inverse/open debt blocks as deferred without persistent writes")
            check_live(blocked.response and blocked.response.get("error", {}).get("code") == "blocked_unknown",
                       "SQL blocked_unknown response is preserved as driver evidence")

            mutate_bootstrap(
                chain.bootstrap,
                [("UPDATE v29_cordis.debts SET state='reconciling' WHERE debt_id=%s::uuid", (str(debts[0]["debt_id"]),))],
            )
            reconciling_candidate = candidate_by_id(scanner, target)
            check_live(reconciling_candidate.open_or_reconciling_debt_count == 1,
                       "scanner diagnostic sees the reconciling debt state")
            reconciling_blocked = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(reconciling_candidate),
                label="reconciling debt driver zero-write",
            )
            check_live(reconciling_blocked.outcome == "deferred" and reconciling_blocked.reason == "blocked_unknown:inverse",
                       "reconciling debt remains blocked/deferred with zero write")
            mutate_bootstrap(
                chain.bootstrap,
                [("UPDATE v29_cordis.debts SET state='open' WHERE debt_id=%s::uuid", (str(debts[0]["debt_id"]),))],
            )

            first = resolve_debt(operator, debts[0]["debt_id"], "accepted_unknown", "m3c-r1")
            second = resolve_debt(operator, debts[0]["debt_id"], "resolved", "m3c-r2")
            check_live(first.get("result", {}).get("state") == "accepted_unknown" and second.get("result", {}).get("state") == "resolved",
                       "operator debt_resolve transitions ledger open -> accepted_unknown -> resolved")
            resolved_candidate = candidate_by_id(scanner, target)
            check_live(resolved_candidate.open_or_reconciling_debt_count == 0 and resolved_candidate.unknown_inverse_count == 1,
                       "ledger resolution clears the debt projection but not the physical unknown inverse")
            still_blocked = fx.assert_zero_write(
                chain.bootstrap,
                lambda: driver.step(resolved_candidate),
                label="resolved debt physical inverse zero-write",
            )
            check_live(still_blocked.outcome == "deferred" and still_blocked.reason == "blocked_unknown:inverse",
                       "physical unknown inverse remains deferred after debt_resolve")
        finally:
            close_handles(*[handle for handle in (runtime, scanner_login, observer_login, operator) if handle is not None])
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-driver-live lane=debt profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: .venv/bin/python v29/tests/test_m3_dispose_driver.py [--live]", file=sys.stderr)
        return 2
    check_static()
    cleanup_proofs: list[bool] = []
    if live:
        try:
            _profile_core, _applied_core, cleanup_core = run_g2_core_live()
            cleanup_proofs.append(cleanup_core)
            _profile_pin, _applied_pin, cleanup_pin = run_g2_pin_live()
            cleanup_proofs.append(cleanup_pin)
            _profile_debt, _applied_debt, cleanup_debt = run_g2_debt_live()
            cleanup_proofs.append(cleanup_debt)
        except BaseException:
            print(
                f"[failed] v29 m3 dispose driver checks; static_cases={STATIC_CASES}; "
                f"live_cases={LIVE_CASES}; live=yes",
                file=sys.stderr,
            )
            raise
    cleanup_text = "not_applicable" if not live else ",".join(str(item).lower() for item in cleanup_proofs)
    print(
        f"[passed] v29 m3 dispose driver checks; static_cases={STATIC_CASES}; "
        f"live_cases={LIVE_CASES}; live={'yes' if live else 'no'}; "
        f"cleanup_proof={cleanup_text}; exit_code=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
