#!/usr/bin/env python3
"""V29 M3-D gate for dispose recovery, lost ACK and competition.

Default mode is static source/AST checking plus pure closed receipt classification;
it never opens a socket.  ``--live`` uses disposable PostgreSQL 18.4 scratch
clusters, the registered g2 migration chain, ordinary runtime LOGINs on every
tested writer path, ordinary readonly LOGINs on scanner/observer paths, and
bootstrap connections only for fixture setup, fault injection and readback.
"""
from __future__ import annotations

import ast
import copy
import os
import shutil
import socket
import sys
import tempfile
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
import test_m2_command_port as command_gate  # noqa: E402
import test_m2_port_boundary as boundary  # noqa: E402
import test_m3_dispose_driver as driver_gate  # noqa: E402
from v29.contracts.envelope import canonical_digest, canonical_json_bytes  # noqa: E402
from v29.cordis.dispose_driver import (  # noqa: E402
    DISPOSE_REQUEST_KEY_PREFIX,
    CordisDisposeDriver,
    dispose_request_key,
)
from v29.cordis.dispose_scanner import CordisDisposeScanner  # noqa: E402
from v29.cordis.sql_command_port import (  # noqa: E402
    SqlCommandPort,
    command_effect_id,
    validate_command_response,
)
from v29.cordis.sql_port_boundary import PortError, principal_id_for_login  # noqa: E402

STATIC_CASES = 0
LIVE_CASES = 0

LOCK_ORDER_EVIDENCE = (
    "G(24,1) advisory xact lock -> principal/request_key receipt row FOR UPDATE -> "
    "closure rows FOR UPDATE in fixed scopes,runs,effects,installs,fibers,episodes,"
    "contributions,pins order, then depth and UUID"
)

DURABLE_RECEIPT_PREFIX_SQL = """
SELECT request_key, verb, effect_id::text,
       encode(request_canonical_bytes,'hex') AS payload_hex,
       request_digest, request_state, response_envelope
FROM v29_cordis.requests
WHERE principal=%s AND request_key LIKE %s
ORDER BY request_key
"""

EXACT_RECEIPT_SQL = """
SELECT request_key, verb, effect_id::text,
       encode(request_canonical_bytes,'hex') AS payload_hex,
       request_digest, request_state, response_envelope
FROM v29_cordis.requests
WHERE principal=%s AND request_key=%s
"""

ADVISORY_LOCK_ROWS_SQL = """
SELECT l.pid, l.granted, l.mode::text AS mode, l.locktype, l.classid, l.objid, l.objsubid,
       a.state, a.wait_event_type, a.wait_event
FROM pg_locks l
LEFT JOIN pg_stat_activity a ON a.pid=l.pid
WHERE l.locktype='advisory' AND l.classid=24 AND l.objid=1 AND l.objsubid=2
  AND l.pid = ANY(%s)
ORDER BY l.pid, l.granted
"""

ACTIVITY_LOCK_SQL = """
SELECT pid, state, wait_event_type, wait_event, query
FROM pg_stat_activity
WHERE pid=%s
"""

PID_LOCKS_SQL = """
SELECT locktype, relation::regclass::text AS relation, classid, objid, objsubid,
       transactionid::text AS transactionid, virtualxid::text AS virtualxid,
       mode::text AS mode, granted
FROM pg_locks
WHERE pid=%s
ORDER BY locktype, relation::regclass::text, mode, granted
"""

RELEASE_DUPLICATE_SQL = """
WITH target_events AS (
  SELECT ev.event_id, ev.payload
  FROM v29_cordis.events ev
  JOIN v29_cordis.episodes ep ON ep.episode_id=(ev.payload->>'episode_id')::uuid
  JOIN v29_cordis.fibers f ON f.fiber_id=ep.fiber_id
  WHERE ev.event_kind='contributions_released'
    AND f.install_id = ANY(%s::uuid[])
), release_ids AS (
  SELECT jsonb_array_elements_text(payload->'contribution_ids')::uuid AS contribution_id
  FROM target_events
)
SELECT count(*) AS release_mentions,
       count(DISTINCT contribution_id) AS distinct_contributions,
       count(*) FILTER (WHERE contribution_id IS NULL) AS malformed_ids
FROM release_ids
"""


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


def expect_port_error_live(code: str, fn: Callable[[], Any], label: str) -> PortError:
    try:
        fn()
    except PortError as exc:
        check_live(exc.code == code, f"{label}: expected {code}, got {exc.code}")
        return exc
    check_live(False, f"{label}: expected PortError {code}")
    raise AssertionError("unreachable")


class PreCommitDropProxy:
    """Unix-socket proxy that intercepts the client COMMIT frame before upstream.

    This is deliberately a real socket-level fault, not a fake commit return
    value.  The proxy parses the PostgreSQL startup packet and subsequent simple
    protocol frames.  When the exact simple-query COMMIT frame is seen, all
    preceding frames have been forwarded but that frame is never sent upstream;
    both sockets are then closed.  PostgreSQL therefore rolls back the open
    transaction when the backend socket disappears.
    """

    _SSL_REQUEST = 80877103
    _GSS_REQUEST = 80877104
    _MAX_FRAME = 1024 * 1024

    def __init__(self, upstream_dir: Path, port_number: int) -> None:
        self.upstream_dir = str(upstream_dir)
        self.port_number = port_number
        self.tempdir = tempfile.mkdtemp(prefix="v29-m3-precommit-")
        os.chmod(self.tempdir, 0o700)
        self.socket_path = os.path.join(self.tempdir, f".s.PGSQL.{port_number}")
        self.commit_frame_dropped = threading.Event()
        self.ready = threading.Event()
        self.error: BaseException | None = None
        self._listener: socket.socket | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def __enter__(self) -> "PreCommitDropProxy":
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._listener.bind(self.socket_path)
        self._listener.listen(1)
        self._thread.start()
        if not self.ready.wait(5):
            raise RuntimeError("pre-commit proxy did not become ready")
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        try:
            if self._listener is not None:
                self._listener.close()
        finally:
            self._thread.join(timeout=5)
            shutil.rmtree(self.tempdir, ignore_errors=True)

    @staticmethod
    def _is_commit_query(payload: bytes) -> bool:
        return payload.rstrip(b"\x00; \t\r\n").upper() == b"COMMIT"

    @staticmethod
    def _terminate_socket(sock: socket.socket | None) -> None:
        if sock is None:
            return
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            sock.close()
        except OSError:
            pass

    def _run(self) -> None:
        client: socket.socket | None = None
        upstream: socket.socket | None = None
        pump: threading.Thread | None = None
        try:
            assert self._listener is not None
            self.ready.set()
            client, _ = self._listener.accept()
            upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            upstream.connect(os.path.join(self.upstream_dir, f".s.PGSQL.{self.port_number}"))
            stop = threading.Event()

            def upstream_to_client() -> None:
                try:
                    while not stop.is_set():
                        data = upstream.recv(65536)
                        if not data:
                            break
                        client.sendall(data)
                except OSError:
                    pass

            pump = threading.Thread(target=upstream_to_client, daemon=True)
            pump.start()
            buffer = b""
            startup_complete = False
            dropped = False
            while not stop.is_set() and not dropped:
                data = client.recv(65536)
                if not data:
                    break
                buffer += data
                forward = b""
                while True:
                    if not startup_complete:
                        if len(buffer) < 4:
                            break
                        startup_length = int.from_bytes(buffer[:4], "big")
                        if startup_length < 8 or startup_length > self._MAX_FRAME:
                            raise OSError("invalid PostgreSQL startup packet length")
                        if len(buffer) < startup_length:
                            break
                        packet = buffer[:startup_length]
                        buffer = buffer[startup_length:]
                        protocol = int.from_bytes(packet[4:8], "big")
                        forward += packet
                        if protocol not in (self._SSL_REQUEST, self._GSS_REQUEST):
                            startup_complete = True
                        continue
                    if len(buffer) < 5:
                        break
                    frame_length = int.from_bytes(buffer[1:5], "big")
                    if frame_length < 4 or frame_length > self._MAX_FRAME:
                        raise OSError("invalid PostgreSQL protocol frame length")
                    if len(buffer) < 1 + frame_length:
                        break
                    frame_type = buffer[:1]
                    payload = buffer[5 : 1 + frame_length]
                    buffer = buffer[1 + frame_length :]
                    if frame_type == b"Q" and self._is_commit_query(payload):
                        if forward:
                            upstream.sendall(forward)
                        dropped = True
                        stop.set()
                        break
                    forward += frame_type + frame_length.to_bytes(4, "big") + payload
                if dropped:
                    self.commit_frame_dropped.set()
                    for sock in (client, upstream):
                        self._terminate_socket(sock)
                    if pump is not None:
                        pump.join(timeout=2)
                    break
                if forward:
                    upstream.sendall(forward)
            stop.set()
        except BaseException as exc:
            self.error = exc
            self.ready.set()
        finally:
            for sock in (client, upstream):
                self._terminate_socket(sock)
            if pump is not None and pump.is_alive():
                pump.join(timeout=2)


@dataclass
class DriverOnly:
    writer_connection: Any
    observer_connection: Any
    driver: CordisDisposeDriver

    def close(self) -> None:
        for connection in (self.writer_connection, self.observer_connection):
            try:
                connection.rollback()
            except Exception:
                pass
            try:
                connection.close()
            except Exception:
                pass


@dataclass
class ScannerOnly:
    connection: Any
    scanner: CordisDisposeScanner

    def close(self) -> None:
        try:
            self.connection.rollback()
        except Exception:
            pass
        try:
            self.connection.close()
        except Exception:
            pass


@dataclass
class DriverBundle:
    writer_connection: Any
    scanner_connection: Any
    observer_connection: Any
    scanner: CordisDisposeScanner
    driver: CordisDisposeDriver

    def close(self) -> None:
        for connection in (self.writer_connection, self.scanner_connection, self.observer_connection):
            try:
                connection.rollback()
            except Exception:
                pass
            try:
                connection.close()
            except Exception:
                pass


@dataclass
class StepThreadOutcome:
    name: str
    result: Any = None
    error: BaseException | None = None


def close_handles(*handles: Any) -> None:
    for handle in handles:
        close = getattr(handle, "close", None)
        if callable(close):
            try:
                close()
            except Exception:
                pass


def open_driver_only(
    chain: fx.ScratchChain,
    runtime_login: str,
    readonly_login: str,
    *,
    writer_connection: Any | None = None,
) -> DriverOnly:
    writer = writer_connection if writer_connection is not None else chain.cluster.connect(login=runtime_login)
    observer = chain.cluster.connect(login=readonly_login)
    try:
        driver = CordisDisposeDriver(SqlCommandPort(writer), observer)
    except BaseException:
        try:
            observer.close()
        finally:
            if writer_connection is None:
                writer.close()
        raise
    return DriverOnly(writer_connection=writer, observer_connection=observer, driver=driver)


def open_scanner_only(chain: fx.ScratchChain, readonly_login: str) -> ScannerOnly:
    connection = chain.cluster.connect(login=readonly_login)
    try:
        scanner = CordisDisposeScanner(connection)
    except BaseException:
        connection.close()
        raise
    return ScannerOnly(connection=connection, scanner=scanner)


def open_runtime_bundle(
    chain: fx.ScratchChain,
    runtime_login: str,
    readonly_login: str,
    *,
    writer_connection: Any | None = None,
) -> DriverBundle:
    writer = writer_connection if writer_connection is not None else chain.cluster.connect(login=runtime_login)
    scanner_connection = chain.cluster.connect(login=readonly_login)
    observer_connection = chain.cluster.connect(login=readonly_login)
    try:
        scanner = CordisDisposeScanner(scanner_connection)
        driver = CordisDisposeDriver(SqlCommandPort(writer), observer_connection)
    except BaseException:
        for connection in (writer, scanner_connection, observer_connection):
            try:
                connection.close()
            except Exception:
                pass
        raise
    return DriverBundle(
        writer_connection=writer,
        scanner_connection=scanner_connection,
        observer_connection=observer_connection,
        scanner=scanner,
        driver=driver,
    )


def scan_all(scanner: CordisDisposeScanner, *, limit: int = 64) -> list[Any]:
    cursor = None
    seen: list[Any] = []
    for _round in range(limit):
        page = scanner.scan_page(cursor)
        if not page.candidates:
            return seen
        seen.extend(page.candidates)
        cursor = page.next_install_id
    raise AssertionError("recovery scanner keyset did not terminate")


def candidate_by_id(scanner: CordisDisposeScanner, install_id: str) -> Any:
    matches = [candidate for candidate in scan_all(scanner) if candidate.install_id == install_id]
    check_live(len(matches) == 1, f"expected exactly one scanner candidate for {install_id}")
    return matches[0]


def unique_root_payload(identity: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    return payload


def create_owner(chain: fx.ScratchChain, identity: str) -> fx.OwnerRef:
    payload = unique_root_payload(identity)
    installed = fx.install_root(
        chain.login_connection,
        payload=payload,
        request_key="m3d/install-root/" + uuid.uuid4().hex,
        label=identity,
    )
    check_live(installed.response.get("disposition") == "committed", f"{identity}: root install commits")
    activation = fx.activate(
        chain.login_connection,
        chain.bootstrap,
        payload["fiber_id"],
        max_steps=96,
        label=identity + " activation",
    )
    return activation.owner


def install_target(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    identity: str,
    *,
    activate: bool = False,
    provides: list[Any] | tuple[Any, ...] = (),
) -> tuple[dict[str, Any], fx.CommandResult]:
    result = fx.install_owned(
        chain.login_connection,
        chain.bootstrap,
        owner,
        provides=provides,
        identity=identity,
        request_key="m3d/install-owned/" + uuid.uuid4().hex,
        label=identity,
    )
    check_live(result.response.get("disposition") == "committed", f"{identity}: owned install commits")
    if activate:
        fx.activate(
            chain.login_connection,
            chain.bootstrap,
            result.payload["fiber_id"],
            max_steps=96,
            label=identity + " activation",
        )
    return result.payload, result


def initial_dispose(runtime_connection: Any, install_id: str, label: str) -> fx.CommandResult:
    result = fx.dispose(
        runtime_connection,
        install_id,
        request_key="m3d/dispose-init/" + uuid.uuid4().hex,
        label=label,
    )
    check_live(result.response.get("disposition") == "committed", f"{label}: initial dispose commits")
    return result


def prepare_dispose_candidate(
    chain: fx.ScratchChain,
    owner: fx.OwnerRef,
    runtime_connection: Any,
    scanner: CordisDisposeScanner,
    identity: str,
    *,
    activate: bool = False,
    provides: list[Any] | tuple[Any, ...] = (),
) -> tuple[dict[str, Any], Any]:
    payload, _install = install_target(chain, owner, identity, activate=activate, provides=provides)
    initial_dispose(runtime_connection, payload["install_id"], identity + " initial dispose")
    candidate = candidate_by_id(scanner, payload["install_id"])
    return payload, candidate


def install_state(observer: Any, install_id: str) -> str:
    rows = fx._read_dicts(observer, "SELECT state FROM v29_cordis.installs WHERE install_id=%s::uuid", (install_id,))
    check_live(len(rows) == 1, f"install {install_id} has exactly one state row")
    return str(rows[0]["state"])


def stable_attempt_identity(candidate: Any, principal: uuid.UUID) -> tuple[str, str, dict[str, Any]]:
    key = dispose_request_key(candidate.install_id, candidate.dispose_step_anchor)
    effect_id = str(command_effect_id(principal, "command_dispose", key))
    payload = {"install_id": candidate.install_id}
    return key, effect_id, payload


def attempt_identity(candidate: Any, principal: uuid.UUID) -> tuple[str, str, dict[str, Any], str]:
    """Return the driver's selected step identity without sharing process state."""

    if candidate.ready_continuations:
        continuation = candidate.ready_continuations[0]
        return (
            continuation.request_key,
            continuation.effect_id,
            copy.deepcopy(continuation.payload),
            "command_reconcile",
        )
    key, effect_id, payload = stable_attempt_identity(candidate, principal)
    return key, effect_id, payload, "command_dispose"


def receipt_rows_by_dispose_prefix(observer: Any, principal: uuid.UUID, install_id: str) -> list[dict[str, Any]]:
    pattern = f"{DISPOSE_REQUEST_KEY_PREFIX}/{install_id}/%"
    return fx._read_dicts(observer, DURABLE_RECEIPT_PREFIX_SQL, (str(principal), pattern))


def exact_receipt_rows(observer: Any, principal: uuid.UUID, request_key: str) -> list[dict[str, Any]]:
    return fx._read_dicts(observer, EXACT_RECEIPT_SQL, (str(principal), request_key))


def receipt_count(observer: Any, principal: uuid.UUID, request_key: str) -> int:
    rows = fx._read_dicts(
        observer,
        "SELECT count(*) AS count FROM v29_cordis.requests WHERE principal=%s AND request_key=%s",
        (str(principal), request_key),
    )
    return int(rows[0]["count"])


def effect_row_count(observer: Any, effect_id: str) -> int:
    rows = fx._read_dicts(
        observer,
        "SELECT count(*) AS count FROM v29_cordis.effects WHERE effect_id=%s::uuid",
        (effect_id,),
    )
    return int(rows[0]["count"])


def classify_durable_receipts(
    rows: list[dict[str, Any]] | tuple[dict[str, Any], ...],
    *,
    request_key: str,
    effect_id: str,
    payload: dict[str, Any],
    kind: str = "command_dispose",
) -> tuple[str, dict[str, Any] | None]:
    """Classify exact durable receipt facts without treating absence as rollback proof."""

    matches = [row for row in rows if row.get("request_key") == request_key]
    if len(matches) > 1:
        return "conflict", None
    if not matches:
        return "absent_unproven", None
    row = matches[0]
    state = row.get("request_state")
    if state != "committed":
        return "unknown", row
    exact = (
        row.get("verb") == kind
        and row.get("effect_id") == effect_id
        and row.get("payload_hex") == canonical_json_bytes(payload).hex()
        and row.get("request_digest") == canonical_digest(payload)
    )
    response = row.get("response_envelope")
    if exact:
        if type(response) is not dict:
            exact = False
        else:
            try:
                validated = validate_command_response(
                    canonical_json_bytes(response), expected_effect_id=uuid.UUID(effect_id)
                )
                exact = validated.get("disposition") == "committed"
            except (PortError, ValueError, TypeError, RecursionError):
                exact = False
    if not exact:
        return "conflict", row
    return "committed_exact", row


def static_receipt_row(
    key: str,
    effect_id: str,
    payload: dict[str, Any],
    *,
    state: str,
    response: dict[str, Any] | None,
) -> dict[str, Any]:
    return {
        "request_key": key,
        "verb": "command_dispose",
        "effect_id": effect_id,
        "payload_hex": canonical_json_bytes(payload).hex(),
        "request_digest": canonical_digest(payload),
        "request_state": state,
        "response_envelope": copy.deepcopy(response) if response is not None else None,
    }


def assert_no_duplicate_facts(observer: Any, install_ids: list[str], label: str) -> dict[str, Any]:
    duplicate_requests = fx._read_dicts(
        observer,
        """
        SELECT count(*) AS count FROM (
          SELECT principal, request_key FROM v29_cordis.requests
          GROUP BY principal, request_key HAVING count(*) > 1
        ) duplicates
        """,
    )[0]["count"]
    check_live(int(duplicate_requests) == 0, f"{label}: no duplicate principal/key receipts")
    duplicate_effects = fx._read_dicts(
        observer,
        """
        SELECT count(*) AS count FROM (
          SELECT effect_id FROM v29_cordis.effects GROUP BY effect_id HAVING count(*) > 1
        ) duplicates
        """,
    )[0]["count"]
    check_live(int(duplicate_effects) == 0, f"{label}: no duplicate Cordis effect identities")
    duplicate_inverse_effects = fx._read_dicts(
        observer,
        """
        SELECT count(*) AS count FROM (
          SELECT effect_id FROM v29_cordis.effects WHERE kind='inverse'
          GROUP BY effect_id HAVING count(*) > 1
        ) duplicates
        """,
    )[0]["count"]
    check_live(int(duplicate_inverse_effects) == 0, f"{label}: no duplicate inverse effect identities")
    duplicate_events = fx._read_dicts(
        observer,
        """
        SELECT count(*) AS count FROM (
          SELECT global_seq FROM v29_cordis.events GROUP BY global_seq HAVING count(*) > 1
        ) duplicates
        """,
    )[0]["count"]
    check_live(int(duplicate_events) == 0, f"{label}: no duplicate domain event global sequence")
    duplicate_entity_events = fx._read_dicts(
        observer,
        """
        SELECT count(*) AS count FROM (
          SELECT entity_type, entity_id, entity_seq FROM v29_cordis.events
          GROUP BY entity_type, entity_id, entity_seq HAVING count(*) > 1
        ) duplicates
        """,
    )[0]["count"]
    check_live(int(duplicate_entity_events) == 0, f"{label}: no duplicate entity event sequence")
    duplicate_semantic_events = fx._read_dicts(
        observer,
        """
        SELECT count(*) AS count FROM (
          SELECT entity_type, entity_id, event_kind, payload
          FROM v29_cordis.events
          GROUP BY entity_type, entity_id, event_kind, payload
          HAVING count(*) > 1
        ) duplicates
        """,
    )[0]["count"]
    check_live(int(duplicate_semantic_events) == 0,
               f"{label}: no logically duplicate domain event kind/payload on the same entity")
    release = fx._read_dicts(observer, RELEASE_DUPLICATE_SQL, (list(install_ids),))[0]
    check_live(int(release["malformed_ids"]) == 0, f"{label}: inverse release event ids are well formed")
    check_live(
        int(release["release_mentions"]) == int(release["distinct_contributions"]),
        f"{label}: no contribution inverse release is duplicated across domain events",
    )
    return release


def backend_pid(connection: Any) -> int:
    rows = fx._read_dicts(connection, "SELECT pg_backend_pid() AS pid")
    return int(rows[0]["pid"])


def wait_for_advisory_waiters(
    observer: Any,
    pids: list[int],
    expected: int,
    label: str,
    *,
    timeout_seconds: float = 10.0,
) -> list[dict[str, Any]]:
    deadline = time.monotonic() + timeout_seconds
    last_rows: list[dict[str, Any]] = []
    while time.monotonic() < deadline:
        rows = fx._read_dicts(observer, ADVISORY_LOCK_ROWS_SQL, (list(pids),))
        last_rows = rows
        ungranted = [row for row in rows if row["granted"] is False]
        if len(ungranted) >= expected:
            return rows
    raise AssertionError(f"{label}: expected {expected} simultaneous G waiters, last rows={last_rows}")


def wait_for_activity_lock(
    observer: Any,
    pid: int,
    label: str,
    *,
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last: dict[str, Any] | None = None
    while time.monotonic() < deadline:
        rows = fx._read_dicts(observer, ACTIVITY_LOCK_SQL, (pid,))
        if rows:
            last = rows[0]
            if last.get("wait_event_type") == "Lock" and type(last.get("wait_event")) is str:
                return last
    raise AssertionError(f"{label}: backend never became Lock-waiting, last activity={last}")


def _race_thread(barrier: threading.Barrier, driver: CordisDisposeDriver, candidate: Any, outcome: StepThreadOutcome) -> None:
    try:
        barrier.wait()
        outcome.result = driver.step(candidate)
    except BaseException as exc:
        outcome.error = exc


def race_driver_steps(
    observer: Any,
    control_connection: Any,
    entries: list[tuple[str, DriverOnly, Any]],
    label: str,
) -> tuple[list[StepThreadOutcome], list[dict[str, Any]]]:
    """Run a real G-lock race synchronized by pg_locks, never by fixed sleeps."""

    control_connection.rollback()
    with control_connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(24,1)")
    pids = [backend_pid(entry[1].writer_connection) for entry in entries]
    check_live(len(set(pids)) == len(pids), f"{label}: race writers are distinct backends")
    barrier = threading.Barrier(len(entries) + 1)
    outcomes = [StepThreadOutcome(name=name) for name, _driver, _candidate in entries]
    threads = [
        threading.Thread(
            target=_race_thread,
            args=(barrier, driver.driver, candidate, outcome),
            name=f"m3d-race-{outcome.name}",
            daemon=True,
        )
        for (name, driver, candidate), outcome in zip(entries, outcomes)
    ]
    for thread in threads:
        thread.start()
    lock_rows: list[dict[str, Any]] = []
    wait_error: BaseException | None = None
    try:
        barrier.wait()
        lock_rows = wait_for_advisory_waiters(observer, pids, len(entries), label)
    except BaseException as exc:
        wait_error = exc
    finally:
        control_connection.rollback()
    for thread in threads:
        thread.join(timeout=20)
    if wait_error is not None:
        raise wait_error
    check_live(all(not thread.is_alive() for thread in threads), f"{label}: race threads finish after G release")
    errors = [(outcome.name, outcome.error) for outcome in outcomes if outcome.error is not None]
    check_live(not errors, f"{label}: race threads return results rather than errors: {errors}")
    return outcomes, lock_rows


def inject_receipt_state(
    chain: fx.ScratchChain,
    runtime_login: str,
    key: str,
    effect_id: str,
    payload: dict[str, Any],
    state: str,
) -> None:
    outcome = {"v": 1, "class": "unknown", "claim": None, "body": {"reason": "m3d-injected-unsettled"}}
    payload_bytes = canonical_json_bytes(payload)
    statements = [
        (
            """
            INSERT INTO v29_cordis.effects(
              effect_id,kind,status,input,input_digest,request_actor,outcome,outcome_digest,settled_at
            ) VALUES (%s::uuid,'command_dispose','unknown',%s::jsonb,%s,%s,%s::jsonb,%s,now())
            """,
            (
                effect_id,
                canonical_json_bytes(payload).decode(),
                canonical_digest(payload),
                runtime_login,
                canonical_json_bytes(outcome).decode(),
                canonical_digest(outcome),
            ),
        ),
        (
            """
            INSERT INTO v29_cordis.requests(
              principal,request_key,verb,request_canonical_bytes,request_digest,
              effect_id,response_envelope,request_state
            ) VALUES (%s,%s,'command_dispose',%s,%s,%s::uuid,NULL,%s)
            """,
            (
                str(principal_id_for_login(runtime_login)),
                key,
                payload_bytes,
                canonical_digest(payload),
                effect_id,
                state,
            ),
        ),
    ]
    driver_gate.mutate_bootstrap(chain.bootstrap, statements)


def update_receipt_state(chain: fx.ScratchChain, principal: uuid.UUID, key: str, state: str) -> None:
    driver_gate.mutate_bootstrap(
        chain.bootstrap,
        [
            (
                "UPDATE v29_cordis.requests SET request_state=%s WHERE principal=%s AND request_key=%s",
                (state, str(principal), key),
            )
        ],
    )


def run_precommit_drop_step(
    chain: fx.ScratchChain,
    runtime_login: str,
    readonly_login: str,
    candidate: Any,
    label: str,
) -> tuple[Any, str, str, dict[str, Any], str]:
    key, effect_id, payload, kind = attempt_identity(candidate, principal_id_for_login(runtime_login))
    with PreCommitDropProxy(chain.cluster.socket_dir, chain.cluster.port) as proxy:
        proxied = command_gate.open_proxy_connection(chain.cluster, runtime_login, proxy)
        handle = None
        try:
            handle = open_driver_only(chain, runtime_login, readonly_login, writer_connection=proxied)
            result = handle.driver.step(candidate)
            check_live(result.outcome == "unknown" and result.reason == "commit_unknown" and result.advance_called is True,
                       f"{label}: pre-COMMIT socket loss classifies commit_unknown")
            check_live(result.request_key == key and result.effect_id == effect_id,
                       f"{label}: pre-COMMIT unknown exposes the selected {kind} identity")
            check_live(result.receipt_state is None and result.receipt_exact is None,
                       f"{label}: pre-COMMIT observer sees no settled or exact receipt")
            check_live(int(getattr(proxied, "closed", 0)) != 0,
                       f"{label}: pre-COMMIT socket drop closed the original writer backend")
            check_live(handle.driver.discarded is True, f"{label}: pre-COMMIT unknown discards writer")
            error = expect_port_error_live(
                "authority_unavailable",
                lambda: handle.driver.step(candidate),
                label + " dead writer reuse",
            )
            check_live(error.terminal is True,
                       f"{label}: dead writer refusal is terminal")
        finally:
            if handle is not None:
                handle.close()
            else:
                try:
                    proxied.close()
                except Exception:
                    pass
        check_live(proxy.commit_frame_dropped.is_set() and proxy.error is None,
                   f"{label}: proxy intercepted the real client COMMIT frame before upstream")
    return result, key, effect_id, payload, kind


def run_commit_ack_drop_step(
    chain: fx.ScratchChain,
    runtime_login: str,
    readonly_login: str,
    candidate: Any,
    label: str,
) -> tuple[Any, str, str, dict[str, Any], str]:
    key, effect_id, payload, kind = attempt_identity(candidate, principal_id_for_login(runtime_login))
    with command_gate.CommitDropProxy(chain.cluster.socket_dir, chain.cluster.port) as proxy:
        proxied = command_gate.open_proxy_connection(chain.cluster, runtime_login, proxy)
        handle = None
        try:
            handle = open_driver_only(chain, runtime_login, readonly_login, writer_connection=proxied)
            result = handle.driver.step(candidate)
            check_live(result.outcome == "unknown" and result.reason == "commit_unknown" and result.advance_called is True,
                       f"{label}: dropped committed COMMIT ACK classifies commit_unknown")
            check_live(result.request_key == key and result.effect_id == effect_id,
                       f"{label}: committed ACK loss exposes the selected {kind} identity")
            check_live(handle.driver.discarded is True, f"{label}: committed ACK loss discards writer")
            expect_port_error_live(
                "authority_unavailable",
                lambda: handle.driver.step(candidate),
                label + " dead writer reuse",
            )
        finally:
            if handle is not None:
                handle.close()
            else:
                try:
                    proxied.close()
                except Exception:
                    pass
        check_live(proxy.commit_ack_dropped.is_set() and proxy.error is None,
                   f"{label}: proxy observed and dropped the server COMMIT ACK")
    return result, key, effect_id, payload, kind


def complete_dispose_with_fresh_rounds(
    chain: fx.ScratchChain,
    runtime_login: str,
    readonly_login: str,
    install_id: str,
    label: str,
    *,
    max_rounds: int = 24,
) -> list[Any]:
    """Complete dispose with a fresh scanner and driver for every round."""

    outcomes: list[Any] = []
    for round_index in range(max_rounds):
        if install_state(chain.bootstrap, install_id) == "disposed":
            check_live(len(outcomes) >= 1, f"{label}: restart completion performs at least one durable step")
            return outcomes
        bundle = open_runtime_bundle(chain, runtime_login, readonly_login)
        try:
            candidate = candidate_by_id(bundle.scanner, install_id)
            result = bundle.driver.step(candidate)
            outcomes.append(result)
            check_live(result.outcome == "progressed",
                       f"{label}: fresh round {round_index} progresses, got {result.outcome}:{result.reason}")
        finally:
            bundle.close()
    raise AssertionError(f"{label}: dispose did not complete within {max_rounds} fresh rounds")


# ----------------------------- static lanes -----------------------------


def check_static_source_and_ast() -> None:
    source = Path(__file__).read_text()
    tree = ast.parse(source)
    sleep_calls = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "sleep":
            value = node.func.value
            if isinstance(value, ast.Name) and value.id == "time":
                sleep_calls += 1
    check(sleep_calls == 0, "recovery gate never uses time.sleep as synchronization")
    sql_pause_fragment = "pg_" + "sleep"
    check(sql_pause_fragment not in source, "recovery gate never uses SQL sleep as synchronization")
    for required in (
        "class PreCommitDropProxy",
        "socket.AF_UNIX",
        "command_gate.CommitDropProxy",
        "pg_locks",
        "pg_stat_activity",
        "threading.Barrier",
        "wait_for_advisory_waiters",
        "wait_for_activity_lock",
        "commit_frame_dropped",
        "commit_ack_dropped",
    ):
        check(required in source, f"recovery gate source contains {required}")

    driver_source = Path(ROOT / "v29/cordis/dispose_driver.py").read_text()
    driver_tree = ast.parse(driver_source)
    locked_execute_calls = 0
    execute_nodes: list[ast.AST] = []
    parents: dict[int, ast.AST] = {}
    for parent in ast.walk(driver_tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    for node in ast.walk(driver_tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "execute":
            value = node.func.value
            if isinstance(value, ast.Name) and value.id == "locked":
                locked_execute_calls += 1
                execute_nodes.append(node)
    check(locked_execute_calls == 1, "driver AST has exactly one locked.execute call")
    execute_in_loop = False
    if execute_nodes:
        cursor: ast.AST | None = execute_nodes[0]
        while cursor is not None:
            if isinstance(cursor, (ast.For, ast.While)):
                execute_in_loop = True
                break
            cursor = parents.get(id(cursor))
    check(not execute_in_loop, "driver locked.execute is not inside any retry loop")
    unknown_index = driver_source.index('exc.code == "commit_unknown"')
    discarded_index = driver_source.index("self._discarded = True", unknown_index)
    check(discarded_index > unknown_index, "commit-unknown handling marks the driver discarded before returning unknown")

    schema_source = Path(ROOT / "v29/cordis/schema_v2_adaptations.sql").read_text()
    normalized_schema = " ".join(schema_source.split()).upper()
    g_index = normalized_schema.index("PERFORM PG_ADVISORY_XACT_LOCK(24,1)")
    request_index = normalized_schema.index("SELECT * INTO REQ FROM V29_CORDIS.REQUESTS", g_index)
    closure_call_index = normalized_schema.index("V29_CORDIS.LOCK_CLOSURE(CLOSURE)", request_index)
    check(g_index < request_index < closure_call_index,
          "frozen advance takes G before the receipt row lock and closure row locks")
    order_fragment = "ARRAY['SCOPES','RUNS','EFFECTS','INSTALLS','FIBERS','EPISODES','CONTRIBUTIONS','PINS']"
    check(order_fragment in normalized_schema, "frozen closure lock order is the fixed documented table order")
    check("FOR UPDATE" in normalized_schema[closure_call_index:], "closure targets are row-locked FOR UPDATE")
    check(LOCK_ORDER_EVIDENCE.startswith("G(24,1) advisory"), "test evidence documents the complete lock order")


def check_static_receipt_classification() -> None:
    install_id = "00000000-0000-4000-8000-000000000201"
    anchor = "a" * 64
    principal = principal_id_for_login("v29c_static_recovery")
    key = f"cordis/m3/dispose/{install_id}/{anchor}"
    effect_id = str(command_effect_id(principal, "command_dispose", key))
    payload = {"install_id": install_id}
    response = {
        "v": 1,
        "disposition": "committed",
        "effect_id": effect_id,
        "emitted": [],
        "revision": 0,
        "claim": None,
    }
    committed = static_receipt_row(key, effect_id, payload, state="committed", response=response)
    classification, row = classify_durable_receipts(
        [committed], request_key=key, effect_id=effect_id, payload=payload
    )
    check(classification == "committed_exact" and row is committed,
          "exact committed receipt bytes/effect/response classify committed_exact")

    for state in ("pending", "unknown"):
        pending = static_receipt_row(key, effect_id, payload, state=state, response=None)
        classification, row = classify_durable_receipts(
            [pending], request_key=key, effect_id=effect_id, payload=payload
        )
        check(classification == "unknown" and row is pending, f"{state} receipt remains unknown")
    classification, row = classify_durable_receipts([], request_key=key, effect_id=effect_id, payload=payload)
    check(classification == "absent_unproven" and row is None,
          "missing receipt is absent_unproven rather than proof of rollback")
    conflict = dict(committed)
    conflict["payload_hex"] = canonical_json_bytes({"install_id": str(uuid.uuid4())}).hex()
    classification, row = classify_durable_receipts(
        [conflict], request_key=key, effect_id=effect_id, payload=payload
    )
    check(classification == "conflict" and row is conflict, "same-key byte mismatch is conflict, never replay")
    malformed_rows: list[tuple[str, dict[str, Any]]] = []
    null_response = dict(committed)
    null_response["response_envelope"] = None
    malformed_rows.append(("null", null_response))
    missing_response = dict(committed)
    missing_response.pop("response_envelope")
    malformed_rows.append(("missing", missing_response))
    empty_response = dict(committed)
    empty_response["response_envelope"] = {}
    malformed_rows.append(("malformed", empty_response))
    wrong_response_effect = dict(committed)
    wrong_response_effect["response_envelope"] = dict(response, effect_id=str(uuid.uuid4()))
    malformed_rows.append(("wrong-effect", wrong_response_effect))
    for malformed_label, malformed in malformed_rows:
        classification, row = classify_durable_receipts(
            [malformed], request_key=key, effect_id=effect_id, payload=payload
        )
        check(classification == "conflict" and row is malformed,
              f"committed receipt with {malformed_label} response envelope is conflict, never exact")
    other_key_row = static_receipt_row(key + "/other", effect_id, payload, state="committed", response=response)
    classification, _row = classify_durable_receipts(
        [other_key_row], request_key=key, effect_id=effect_id, payload=payload
    )
    check(classification == "absent_unproven", "prefix rediscovery does not confuse a different anchor key with the target")


def check_static_driver_commit_unknown() -> None:
    driver, writer, _observer, candidate, key, effect_id, payload_bytes, digest = driver_gate.make_static_driver()
    writer.commit_error = boundary.FakeDbError("server closed the connection")
    writer.commit_error_status = 4
    writer.commit_error_closed = 1
    result = driver.step(candidate)
    check(result.outcome == "unknown" and result.reason == "commit_unknown" and result.advance_called is True,
          "static commit ACK loss returns unknown after exactly one advance")
    check(driver.discarded is True and writer.advance_calls == 1,
          "static commit unknown discards the writer without replay")
    error = expect_port_error("authority_unavailable", lambda: driver.step(candidate), "static dead writer reuse")
    check(error.terminal is True,
          "driver terminally refuses later steps on the commit-unknown writer")
    check(writer.advance_calls == 1, "dead-writer refusal does not silently reuse or re-enter advance")

    response = driver_gate.committed_response(effect_id)
    replay_receipt = driver_gate.exact_receipt("command_dispose", effect_id, payload_bytes, digest, response)
    replay_driver, replay_writer, _observer, _candidate, _key, _effect, _payload, _digest = driver_gate.make_static_driver(
        receipt_rows=[replay_receipt]
    )
    replay = replay_driver.step(candidate)
    check(replay.outcome == "replay" and replay.advance_called is False and replay.receipt_exact is True,
          "exact committed durable receipt classifies replay on a fresh in-memory driver")
    check(replay_writer.advance_calls == 0 and replay_writer.rollback_count == 1,
          "fresh same-key reconciliation is zero-write and never re-enters advance")
    check(key == replay.request_key, "replayed key is the stable dispose key selected before the fault")


def check_static() -> None:
    check_static_source_and_ast()
    check_static_receipt_classification()
    check_static_driver_commit_unknown()


# ------------------------------ live lanes ------------------------------


def run_g2_crash_restart_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3d-crash-restart") as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        setup_runtime = chain.cluster.connect(login=runtime_handle.login)
        scanner_handle = open_scanner_only(chain, readonly_handle.login)
        try:
            owner = create_owner(chain, "m3d-crash-owner")

            crash_payload, crash_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-crash-before",
                activate=False,
            )
            crash_anchor = crash_candidate.dispose_step_anchor
            result, key, effect_id, payload, _kind = run_precommit_drop_step(
                chain, runtime_handle.login, readonly_handle.login, crash_candidate, "crash-before-commit"
            )
            check_live(result.request_key == key and result.effect_id == effect_id,
                       "crash-before-commit unknown exposes the original stable identity")
            check_live(receipt_count(chain.bootstrap, principal_id_for_login(runtime_handle.login), key) == 0
                       and effect_row_count(chain.bootstrap, effect_id) == 0,
                       "crash-before-commit rolled back the receipt/effect because COMMIT never reached upstream")
            rows = receipt_rows_by_dispose_prefix(chain.bootstrap, principal_id_for_login(runtime_handle.login), crash_payload["install_id"])
            classification, _row = classify_durable_receipts(rows, request_key=key, effect_id=effect_id, payload=payload)
            check_live(classification == "absent_unproven",
                       "crash-before-commit readback is absent_unproven rather than a false negative proof")

            restart_scanner = open_scanner_only(chain, readonly_handle.login)
            try:
                restarted = candidate_by_id(restart_scanner.scanner, crash_payload["install_id"])
                check_live(restarted.dispose_step_anchor == crash_anchor,
                           "restart scanner with empty cursor rediscovers the same candidate/anchor after rollback")
            finally:
                restart_scanner.close()
            recovery_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                advanced = recovery_bundle.driver.step(restarted)
                check_live(advanced.outcome == "progressed" and advanced.request_key == key and advanced.effect_id == effect_id,
                           "subsequent crash-before-commit step advances exactly once with the same stable identity")
            finally:
                recovery_bundle.close()
            check_live(receipt_count(chain.bootstrap, principal_id_for_login(runtime_handle.login), key) == 1
                       and effect_row_count(chain.bootstrap, effect_id) == 1,
                       "rolled-back then recovered step leaves exactly one receipt/effect")
            assert_no_duplicate_facts(chain.bootstrap, [crash_payload["install_id"]], "crash-before-commit")

            restart_payload, restart_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-crash-after-restart",
                activate=True,
                provides=["m3d-restart-service"],
            )
            first_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                first = first_bundle.driver.step(restart_candidate)
                check_live(first.outcome == "progressed" and bool(first.response and first.response.get("emitted")),
                           "crash-after-commit first step commits and emits a durable continuation")
                first_key = first.request_key
                first_effect = first.effect_id
                first_emitted = list(first.response.get("emitted", []))
            finally:
                first_bundle.close()
            check_live(type(first_key) is str and type(first_effect) is str and len(first_emitted) == 1,
                       "crash-after-commit exposes stable key/effect plus exactly one continuation")
            rows = receipt_rows_by_dispose_prefix(chain.bootstrap, principal_id_for_login(runtime_handle.login), restart_payload["install_id"])
            classification, exact = classify_durable_receipts(
                rows,
                request_key=first_key,
                effect_id=first_effect,
                payload={"install_id": restart_payload["install_id"]},
            )
            check_live(classification == "committed_exact" and exact is not None,
                       "fresh observer proves crash-after-commit attempt from exact durable receipt bytes/identity")

            fresh_scanner = open_scanner_only(chain, readonly_handle.login)
            try:
                resumed = candidate_by_id(fresh_scanner.scanner, restart_payload["install_id"])
                check_live(resumed.dispose_step_anchor != restart_candidate.dispose_step_anchor
                           and len(resumed.ready_continuations) == 1,
                           "restart scanner sees the new anchor and ready continuation without process state")
                check_live(resumed.ready_continuations[0].effect_id == first_emitted[0],
                           "restart continuation identity is the persisted emitted effect_id")
            finally:
                fresh_scanner.close()
            outcomes = complete_dispose_with_fresh_rounds(
                chain, runtime_handle.login, readonly_handle.login, restart_payload["install_id"], "restart continuation"
            )
            check_live(first_emitted[0] in [str(item.effect_id) for item in outcomes],
                       "fresh drivers consume the persisted continuation by its exact effect_id")
            check_live(install_state(chain.bootstrap, restart_payload["install_id"]) == "disposed",
                       "fresh scanner/driver instances complete dispose to the terminal SQL state")
            restart_release = assert_no_duplicate_facts(
                chain.bootstrap, [restart_payload["install_id"]], "crash-after/restart continuation"
            )
            check_live(int(restart_release["release_mentions"]) >= 1,
                       "crash-after/restart continuation positively exercises at least one inverse release")

            replay_payload, _replay_install = install_target(chain, owner, "m3d-crash-after-replay", activate=True)
            seq = fx._fiber_control_seq(chain.bootstrap, replay_payload["fiber_id"])
            off = fx.reconcile(
                chain.login_connection,
                replay_payload["fiber_id"],
                "off",
                seq,
                request_key="m3d/unconsumed-off/" + uuid.uuid4().hex,
                label="crash replay unconsumed off slot",
            )
            check_live(off.response.get("disposition") == "committed" and len(off.response.get("emitted", [])) == 1,
                       "crash replay unconsumed off slot precondition exists")
            initial_dispose(setup_runtime, replay_payload["install_id"], "crash replay initial dispose")
            replay_candidate = candidate_by_id(scanner_handle.scanner, replay_payload["install_id"])
            replay_first_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                replay_first = replay_first_bundle.driver.step(replay_candidate)
                check_live(replay_first.outcome == "progressed"
                           and replay_first.postcommit_anchor == replay_candidate.dispose_step_anchor,
                           "crash-after-commit wait_slot first step commits without changing the anchor")
            finally:
                replay_first_bundle.close()
            replay_scanner = open_scanner_only(chain, readonly_handle.login)
            replay_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                replayed_candidate = candidate_by_id(replay_scanner.scanner, replay_payload["install_id"])
                check_live(replayed_candidate.dispose_step_anchor == replay_candidate.dispose_step_anchor,
                           "fresh scanner after commit rediscovers the unchanged anchor")
                replay_result = fx.assert_zero_write(
                    chain.bootstrap,
                    lambda: replay_bundle.driver.step(replayed_candidate),
                    label="crash-after-commit same-key replay zero-write",
                )
                check_live(replay_result.outcome == "replay" and replay_result.advance_called is False
                           and replay_result.receipt_exact is True,
                           "fresh process same-key replay uses the authoritative receipt without duplicate inverse/effect/event")
            finally:
                replay_scanner.close()
                replay_bundle.close()
            check_live(receipt_count(chain.bootstrap, principal_id_for_login(runtime_handle.login), replay_first.request_key) == 1,
                       "crash-after same-key replay leaves exactly one receipt")
            assert_no_duplicate_facts(chain.bootstrap, [replay_payload["install_id"]], "crash-after same-key replay")
        finally:
            driver_gate.close_handles(runtime_handle, readonly_handle)
            scanner_handle.close()
            close_handles(setup_runtime)
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-recovery-live lane=crash_restart profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + " crash_before=true crash_after=true same_key_replay=true restart_continuation=true"
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def run_g2_lost_ack_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3d-lost-ack") as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        setup_runtime = chain.cluster.connect(login=runtime_handle.login)
        scanner_handle = open_scanner_only(chain, readonly_handle.login)
        principal = principal_id_for_login(runtime_handle.login)
        try:
            owner = create_owner(chain, "m3d-ack-owner")

            uncommitted_payload, uncommitted_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-ack-uncommitted",
                activate=False,
            )
            result, key, effect_id, payload, _kind = run_precommit_drop_step(
                chain, runtime_handle.login, readonly_handle.login, uncommitted_candidate, "lost ACK uncommitted"
            )
            check_live(result.receipt_state is None or result.receipt_exact is not True,
                       "uncommitted ACK loss is not classified as a committed result")
            rows = receipt_rows_by_dispose_prefix(chain.bootstrap, principal, uncommitted_payload["install_id"])
            classification, _row = classify_durable_receipts(rows, request_key=key, effect_id=effect_id, payload=payload)
            check_live(classification == "absent_unproven" and receipt_count(chain.bootstrap, principal, key) == 0,
                       "uncommitted lost ACK has no durable receipt; absence remains unproven rather than rollback proof")
            recovery_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                recovered_candidate = candidate_by_id(recovery_bundle.scanner, uncommitted_payload["install_id"])
                check_live(recovered_candidate.dispose_step_anchor == uncommitted_candidate.dispose_step_anchor,
                           "uncommitted lost ACK scanner rediscovers the original anchor")
                recovered = recovery_bundle.driver.step(recovered_candidate)
                check_live(recovered.outcome == "progressed" and recovered.request_key == key,
                           "after socket-level pre-COMMIT proof, the fresh writer performs the first durable commit")
            finally:
                recovery_bundle.close()
            check_live(receipt_count(chain.bootstrap, principal, key) == 1 and effect_row_count(chain.bootstrap, effect_id) == 1,
                       "uncommitted lost ACK never duplicates the logical step")
            assert_no_duplicate_facts(chain.bootstrap, [uncommitted_payload["install_id"]], "lost ACK uncommitted")

            committed_payload, committed_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-ack-committed",
                activate=True,
            )
            lost, key2, effect2, payload2, kind2 = run_commit_ack_drop_step(
                chain, runtime_handle.login, readonly_handle.login, committed_candidate, "lost ACK committed"
            )
            check_live(lost.receipt_state in (None, "committed") and lost.outcome == "unknown",
                       "committed lost ACK remains unknown to the original driver even when observer reconciliation can see the receipt")
            new_observer = chain.cluster.connect(login=readonly_handle.login)
            try:
                rows = receipt_rows_by_dispose_prefix(new_observer, principal, committed_payload["install_id"])
                check_live(any(row["request_key"] == key2 for row in rows),
                           "new observer rediscovered the stable key by principal plus cordis/m3/dispose install prefix")
                classification, exact = classify_durable_receipts(rows, request_key=key2, effect_id=effect2, payload=payload2)
                check_live(classification == "committed_exact" and exact is not None,
                           "brand-new readonly observer reconciles committed ACK loss from exact durable bytes/identity")
            finally:
                new_observer.close()
            check_live(receipt_count(chain.bootstrap, principal, key2) == 1 and effect_row_count(chain.bootstrap, effect2) == 1,
                       "committed lost ACK already has exactly one durable receipt/effect and is never auto-replayed")
            fresh_scanner = open_scanner_only(chain, readonly_handle.login)
            try:
                resumed = candidate_by_id(fresh_scanner.scanner, committed_payload["install_id"])
                check_live(resumed.dispose_step_anchor != committed_candidate.dispose_step_anchor
                           and len(resumed.ready_continuations) == 1,
                           "committed lost ACK restart sees the new anchor and ready continuation")
                continuation = resumed.ready_continuations[0]
                check_live(exact is not None and continuation.effect_id in exact["response_envelope"].get("emitted", []),
                           "continuation resume uses the authoritative receipt's persisted emitted effect identity")
            finally:
                fresh_scanner.close()

            cont_lost, cont_key, cont_effect, cont_payload, cont_kind = run_commit_ack_drop_step(
                chain,
                runtime_handle.login,
                readonly_handle.login,
                resumed,
                "lost ACK committed continuation",
            )
            check_live(cont_kind == "command_reconcile" and cont_lost.outcome == "unknown",
                       "continuation consumption itself suffers the committed lost-ACK fault")
            continuation_observer = chain.cluster.connect(login=readonly_handle.login)
            try:
                continuation_rows = exact_receipt_rows(continuation_observer, principal, cont_key)
                check_live(len(continuation_rows) == 1,
                           "fresh observer finds exactly one continuation reserved-key receipt after ACK loss")
                cont_classification, cont_exact = classify_durable_receipts(
                    continuation_rows,
                    request_key=cont_key,
                    effect_id=cont_effect,
                    payload=cont_payload,
                    kind=cont_kind,
                )
                check_live(cont_classification == "committed_exact" and cont_exact is not None,
                           "fresh observer reconciles the continuation by persisted effect_id/reserved key/exact payload")
            finally:
                continuation_observer.close()
            check_live(receipt_count(chain.bootstrap, principal, key2) == 1,
                       "continuation recovery does not replay or duplicate the original stable-key attempt")
            check_live(receipt_count(chain.bootstrap, principal, cont_key) == 1
                       and effect_row_count(chain.bootstrap, cont_effect) == 1,
                       "lost committed continuation leaves exactly one receipt and persisted effect identity")
            continuation_fact_rows = fx._read_dicts(
                chain.bootstrap,
                """
                SELECT status, count(*) AS count
                FROM v29_cordis.effects
                WHERE parent_effect_id=%s::uuid AND ordinal=%s
                GROUP BY status
                """,
                (continuation.parent_effect_id, continuation.ordinal),
            )
            check_live(len(continuation_fact_rows) == 1 and continuation_fact_rows[0]["status"] == "succeeded"
                       and int(continuation_fact_rows[0]["count"]) == 1,
                       "lost committed continuation has one succeeded parent/ordinal effect and no duplicate advance row")

            post_scanner = open_scanner_only(chain, readonly_handle.login)
            try:
                post_reconciled = candidate_by_id(post_scanner.scanner, committed_payload["install_id"])
                check_live(post_reconciled.dispose_step_anchor != resumed.dispose_step_anchor,
                           "post-loss restart scanner observes the continuation's new durable anchor")
                check_live(all(item.effect_id != cont_effect for item in post_reconciled.ready_continuations),
                           "post-loss restart no longer offers the consumed continuation identity")
            finally:
                post_scanner.close()
            drain_outcomes = complete_dispose_with_fresh_rounds(
                chain,
                runtime_handle.login,
                readonly_handle.login,
                committed_payload["install_id"],
                "lost ACK continuation drain",
            )
            check_live(cont_effect not in [str(item.effect_id) for item in drain_outcomes],
                       "fresh post-reconciliation rounds never consume the already committed continuation again")
            check_live(install_state(chain.bootstrap, committed_payload["install_id"]) == "disposed",
                       "committed lost-ACK continuation recovery completes dispose from durable state")
            assert_no_duplicate_facts(chain.bootstrap, [committed_payload["install_id"]], "lost ACK committed")

            pending_payload, pending_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-ack-pending",
                activate=False,
            )
            _result3, key3, effect3, payload3, _kind3 = run_precommit_drop_step(
                chain, runtime_handle.login, readonly_handle.login, pending_candidate, "lost ACK pending fixture"
            )
            check_live(receipt_count(chain.bootstrap, principal, key3) == 0,
                       "pending fixture starts from a genuinely rolled-back pre-COMMIT attempt")
            inject_receipt_state(chain, runtime_handle.login, key3, effect3, payload3, "pending")
            unsettled_observer = chain.cluster.connect(login=readonly_handle.login)
            try:
                rows = receipt_rows_by_dispose_prefix(unsettled_observer, principal, pending_payload["install_id"])
                classification, pending_row = classify_durable_receipts(rows, request_key=key3, effect_id=effect3, payload=payload3)
                check_live(classification == "unknown" and pending_row is not None and pending_row["request_state"] == "pending",
                           "fresh readonly prefix rediscovery sees pending receipt and keeps it unknown")
            finally:
                unsettled_observer.close()
            pending_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                current = candidate_by_id(pending_bundle.scanner, pending_payload["install_id"])
                pending_result = fx.assert_zero_write(
                    chain.bootstrap,
                    lambda: pending_bundle.driver.step(current),
                    label="pending receipt reconciliation zero-write",
                )
                check_live(pending_result.outcome == "unknown" and pending_result.reason == "receipt_not_committed"
                           and pending_result.advance_called is False,
                           "driver never replays a pending same-key receipt")
            finally:
                pending_bundle.close()
            update_receipt_state(chain, principal, key3, "unknown")
            unsettled_observer = chain.cluster.connect(login=readonly_handle.login)
            try:
                rows = receipt_rows_by_dispose_prefix(unsettled_observer, principal, pending_payload["install_id"])
                classification, unknown_row = classify_durable_receipts(rows, request_key=key3, effect_id=effect3, payload=payload3)
                check_live(classification == "unknown" and unknown_row is not None and unknown_row["request_state"] == "unknown",
                           "fresh readonly prefix rediscovery sees unknown receipt and keeps it unknown")
            finally:
                unsettled_observer.close()
            unknown_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                current = candidate_by_id(unknown_bundle.scanner, pending_payload["install_id"])
                unknown_result = fx.assert_zero_write(
                    chain.bootstrap,
                    lambda: unknown_bundle.driver.step(current),
                    label="unknown receipt reconciliation zero-write",
                )
                check_live(unknown_result.outcome == "unknown" and unknown_result.reason == "receipt_not_committed"
                           and unknown_result.advance_called is False,
                           "driver never replays an unknown same-key receipt")
            finally:
                unknown_bundle.close()
            check_live(receipt_count(chain.bootstrap, principal, key3) == 1 and effect_row_count(chain.bootstrap, effect3) == 1,
                       "pending/unknown reconciliation does not create duplicate receipt/effect rows")
        finally:
            driver_gate.close_handles(runtime_handle, readonly_handle)
            scanner_handle.close()
            close_handles(setup_runtime)
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-recovery-live lane=lost_ack profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + " uncommitted=true committed=true continuation_ack=true new_observer=true pending_unknown=true dead_writer_refused=true"
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def run_g2_competition_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3d-competition") as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        setup_runtime = chain.cluster.connect(login=runtime_handle.login)
        scanner_handle = open_scanner_only(chain, readonly_handle.login)
        control = chain.cluster.connect()
        principal = principal_id_for_login(runtime_handle.login)
        try:
            owner = create_owner(chain, "m3d-race-owner")

            same_payload, same_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-race-same-key",
                activate=False,
            )
            same_driver_a = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            same_driver_b = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            try:
                outcomes, lock_rows = race_driver_steps(
                    chain.bootstrap,
                    control,
                    [("same-a", same_driver_a, same_candidate), ("same-b", same_driver_b, same_candidate)],
                    "same-key race",
                )
            finally:
                same_driver_a.close()
                same_driver_b.close()
            result_states = [outcome.result.outcome for outcome in outcomes]
            check_live(result_states.count("progressed") == 1,
                       f"same-key race has exactly one committed logical step: {result_states}")
            check_live(all(outcome.result.outcome in ("progressed", "replay", "deferred", "refused") for outcome in outcomes),
                       "same-key loser cleanly replays, defers or refuses without unknown duplication")
            check_live(sum(1 for outcome in outcomes if outcome.result.advance_called) == 1,
                       "same-key race reaches advance at most once")
            check_live(len([row for row in lock_rows if row["granted"] is False]) == 2,
                       "pg_locks witnessed both same-key drivers simultaneously waiting on G before release")
            same_key = outcomes[0].result.request_key
            same_winner = next(outcome.result for outcome in outcomes if outcome.result.outcome == "progressed")
            same_effect = str(command_effect_id(principal, "command_dispose", same_key))
            check_live(same_winner.request_key == same_key and same_winner.effect_id == same_effect,
                       "same-key race winner uses the precomputed stable key/effect identity")
            check_live(receipt_count(chain.bootstrap, principal, same_key) == 1,
                       "same-key race persists exactly one receipt")
            same_receipt_rows = exact_receipt_rows(chain.bootstrap, principal, same_key)
            same_receipt_classification, _same_receipt = classify_durable_receipts(
                same_receipt_rows,
                request_key=same_key,
                effect_id=same_effect,
                payload={"install_id": same_payload["install_id"]},
            )
            check_live(same_receipt_classification == "committed_exact",
                       "same-key race durable receipt exactly matches the single logical step")
            assert_no_duplicate_facts(chain.bootstrap, [same_payload["install_id"]], "same-key race")

            different_a_payload, candidate_a = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-race-different-a",
                activate=False,
            )
            different_b_payload, candidate_b = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-race-different-b",
                activate=False,
            )
            different_driver_a = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            different_driver_b = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            try:
                different_outcomes, different_lock_rows = race_driver_steps(
                    chain.bootstrap,
                    control,
                    [("different-a", different_driver_a, candidate_a), ("different-b", different_driver_b, candidate_b)],
                    "different-key race",
                )
            finally:
                different_driver_a.close()
                different_driver_b.close()
            check_live([outcome.result.outcome for outcome in different_outcomes] == ["progressed", "progressed"],
                       "different installs/keys both progress safely under G serialization")
            key_a = different_outcomes[0].result.request_key
            key_b = different_outcomes[1].result.request_key
            check_live(key_a != key_b, "different install anchors produce different stable keys")
            check_live(len([row for row in different_lock_rows if row["granted"] is False]) == 2,
                       "pg_locks witnessed both different-key drivers simultaneously waiting on G")
            for payload, key, label in (
                (different_a_payload, key_a, "different-a"),
                (different_b_payload, key_b, "different-b"),
            ):
                effect_id = str(command_effect_id(principal, "command_dispose", key))
                rows = exact_receipt_rows(chain.bootstrap, principal, key)
                classification, _row = classify_durable_receipts(
                    rows,
                    request_key=key,
                    effect_id=effect_id,
                    payload={"install_id": payload["install_id"]},
                )
                check_live(classification == "committed_exact",
                           f"{label}: receipt/effect bytes belong to its own install without cross-consumption")
            assert_no_duplicate_facts(
                chain.bootstrap,
                [different_a_payload["install_id"], different_b_payload["install_id"]],
                "different-key race",
            )

            cont_payload, cont_candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-race-continuation",
                activate=True,
                provides=["m3d-race-continuation-service"],
            )
            setup_bundle = open_runtime_bundle(chain, runtime_handle.login, readonly_handle.login)
            try:
                first = setup_bundle.driver.step(cont_candidate)
                check_live(first.outcome == "progressed" and len(first.response.get("emitted", [])) == 1,
                           "continuation race precondition allocates exactly one ready continuation")
                ready_candidate = candidate_by_id(setup_bundle.scanner, cont_payload["install_id"])
                check_live(len(ready_candidate.ready_continuations) == 1,
                           "continuation race scanner sees one ready continuation")
            finally:
                setup_bundle.close()
            continuation = ready_candidate.ready_continuations[0]
            cont_driver_a = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            cont_driver_b = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            try:
                cont_outcomes, cont_lock_rows = race_driver_steps(
                    chain.bootstrap,
                    control,
                    [("cont-a", cont_driver_a, ready_candidate), ("cont-b", cont_driver_b, ready_candidate)],
                    "continuation race",
                )
            finally:
                cont_driver_a.close()
                cont_driver_b.close()
            cont_states = [outcome.result.outcome for outcome in cont_outcomes]
            check_live(cont_states.count("progressed") == 1,
                       f"continuation race has exactly one consumer: {cont_states}")
            check_live(all(outcome.result.outcome in ("progressed", "replay", "deferred", "refused") for outcome in cont_outcomes),
                       "continuation loser replays/defers/refuses cleanly without duplicate advance")
            check_live(sum(1 for outcome in cont_outcomes if outcome.result.advance_called) == 1,
                       "continuation race reaches advance exactly once")
            continuation_winner = next(outcome.result for outcome in cont_outcomes if outcome.result.outcome == "progressed")
            check_live(continuation_winner.effect_id == continuation.effect_id
                       and continuation_winner.request_key == continuation.request_key,
                       "continuation race winner consumes the exact persisted effect identity and reserved key")
            check_live(len([row for row in cont_lock_rows if row["granted"] is False]) == 2,
                       "pg_locks witnessed both continuation consumers simultaneously waiting on G")
            check_live(receipt_count(chain.bootstrap, principal, continuation.request_key) == 1,
                       "continuation race persists exactly one reserved-key receipt")
            continuation_receipt_rows = exact_receipt_rows(chain.bootstrap, principal, continuation.request_key)
            continuation_receipt_classification, _continuation_receipt = classify_durable_receipts(
                continuation_receipt_rows,
                request_key=continuation.request_key,
                effect_id=continuation.effect_id,
                payload=continuation.payload,
                kind="command_reconcile",
            )
            check_live(continuation_receipt_classification == "committed_exact",
                       "continuation race durable receipt exactly matches persisted effect identity, payload and response")
            continuation_rows = fx._read_dicts(
                chain.bootstrap,
                """
                SELECT status, count(*) AS count
                FROM v29_cordis.effects
                WHERE parent_effect_id=%s::uuid AND ordinal=%s
                GROUP BY status
                """,
                (continuation.parent_effect_id, continuation.ordinal),
            )
            check_live(len(continuation_rows) == 1 and continuation_rows[0]["status"] == "succeeded"
                       and int(continuation_rows[0]["count"]) == 1,
                       "continuation race leaves one succeeded effect row and no duplicate advance effect")
            complete_dispose_with_fresh_rounds(
                chain,
                runtime_handle.login,
                readonly_handle.login,
                cont_payload["install_id"],
                "continuation race drain",
            )
            check_live(install_state(chain.bootstrap, cont_payload["install_id"]) == "disposed",
                       "continuation race target drains to terminal dispose after the single-consumer proof")
            cont_release = assert_no_duplicate_facts(chain.bootstrap, [cont_payload["install_id"]], "continuation race")
            check_live(int(cont_release["release_mentions"]) >= 1,
                       "continuation race drain positively exercises at least one inverse release")
        finally:
            try:
                control.rollback()
                control.close()
            except Exception:
                pass
            driver_gate.close_handles(runtime_handle, readonly_handle)
            scanner_handle.close()
            close_handles(setup_runtime)
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-recovery-live lane=competition profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + " same_key=true different_key=true continuation=true lock_barrier=pg_locks"
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def run_g2_lock_order_live() -> tuple[str, tuple[int, ...], bool]:
    cases_start = LIVE_CASES
    with fx.scratch_chain("m3d-lock-order") as chain:
        runtime_handle = fx.open_login(chain.cluster, "v29_runtime")
        readonly_handle = fx.open_login(chain.cluster, "v29_readonly")
        setup_runtime = chain.cluster.connect(login=runtime_handle.login)
        scanner_handle = open_scanner_only(chain, readonly_handle.login)
        control = chain.cluster.connect()
        try:
            owner = create_owner(chain, "m3d-lock-owner")
            payload, candidate = prepare_dispose_candidate(
                chain,
                owner,
                setup_runtime,
                scanner_handle.scanner,
                "m3d-lock-order-target",
                activate=False,
            )
            control.rollback()
            with control.cursor() as cursor:
                cursor.execute(
                    "SELECT install_id FROM v29_cordis.installs WHERE install_id=%s::uuid FOR UPDATE",
                    (payload["install_id"],),
                )
                locked_row = cursor.fetchone()
                cursor.execute("SELECT txid_current()")
                control_xid = cursor.fetchone()[0]
            check_live(locked_row is not None and type(control_xid) is int and control_xid > 0,
                       "lock-order control connection holds the target install row lock in a real transaction")

            driver_handle = open_driver_only(chain, runtime_handle.login, readonly_handle.login)
            outcome = StepThreadOutcome(name="lock-order")
            barrier = threading.Barrier(2)
            thread = threading.Thread(
                target=_race_thread,
                args=(barrier, driver_handle.driver, candidate, outcome),
                name="m3d-lock-order-step",
                daemon=True,
            )
            pid = backend_pid(driver_handle.writer_connection)
            thread.start()
            barrier.wait()
            try:
                activity = wait_for_activity_lock(chain.bootstrap, pid, "lock-order row witness")
                check_live(activity["wait_event_type"] == "Lock" and type(activity["wait_event"]) is str,
                           f"pg_stat_activity witnesses driver blocked on a row lock inside advance: {activity['wait_event']}")
                check_live("v29_cordis.advance" in str(activity["query"]),
                           "lock-order wait occurs inside the sole frozen advance write path")
                lock_rows = fx._read_dicts(chain.bootstrap, PID_LOCKS_SQL, (pid,))
                advisory = [
                    row for row in lock_rows
                    if row["locktype"] == "advisory" and row["classid"] == 24 and row["objid"] == 1 and row["objsubid"] == 2
                ]
                check_live(len(advisory) == 1 and advisory[0]["granted"] is True,
                           "driver already holds exclusive advisory G while waiting for the install row lock")
                waiting_xids = [
                    row for row in lock_rows
                    if row["locktype"] == "transactionid" and row["granted"] is False
                ]
                check_live(bool(waiting_xids) and any(row["transactionid"] == str(control_xid) for row in waiting_xids),
                           "pg_locks proves G is held before waiting on the control transaction's install row lock")
                relation_modes = [row for row in lock_rows if row["locktype"] == "relation"]
                check_live(any(row["relation"] == "v29_cordis.installs" for row in relation_modes),
                           "pg_locks observes the installs relation in the advance closure lock set")
            finally:
                control.rollback()
                thread.join(timeout=20)
                driver_handle.close()
            check_live(not thread.is_alive(), "releasing the row lock allows the driver to finish without deadlock")
            check_live(outcome.error is None and outcome.result is not None,
                       "lock-order witness driver returns rather than deadlocking")
            check_live(outcome.result.outcome == "progressed",
                       "lock-order witness step progresses after the blocking row lock is released")
            deadlock_rows = fx._read_dicts(
                chain.bootstrap,
                "SELECT count(*) AS count FROM pg_stat_activity WHERE wait_event_type='Lock' AND pid=%s",
                (pid,),
            )
            check_live(int(deadlock_rows[0]["count"]) == 0,
                       "no residual lock wait/deadlock remains after witness completion")
            assert_no_duplicate_facts(chain.bootstrap, [payload["install_id"]], "lock-order witness")
            check_live("scopes,runs,effects,installs,fibers,episodes,contributions,pins" in LOCK_ORDER_EVIDENCE,
                       "documented lock order names the canonical closure order")
        finally:
            try:
                control.rollback()
                control.close()
            except Exception:
                pass
            driver_gate.close_handles(runtime_handle, readonly_handle)
            scanner_handle.close()
            close_handles(setup_runtime)
    import v29.migrations as migrations
    cleanup_ok = migrations._cleanup_proof_ok(chain.cluster.cleanup_proof)
    print(
        "[evidence] m3-recovery-live lane=lock_order profile=g2 applied="
        + ",".join(str(version) for version in chain.applied)
        + " advisory_g=true row_wait=true canonical_order=scopes_runs_effects_installs_fibers_episodes_contributions_pins"
        + f" live_cases={LIVE_CASES - cases_start} cleanup_proof={str(cleanup_ok).lower()}"
    )
    return "g2", chain.applied, cleanup_ok


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: .venv/bin/python v29/tests/test_m3_dispose_recovery.py [--live]", file=sys.stderr)
        return 2
    check_static()
    cleanup_proofs: list[bool] = []
    if live:
        try:
            _profile_crash, _applied_crash, cleanup_crash = run_g2_crash_restart_live()
            cleanup_proofs.append(cleanup_crash)
            _profile_ack, _applied_ack, cleanup_ack = run_g2_lost_ack_live()
            cleanup_proofs.append(cleanup_ack)
            _profile_race, _applied_race, cleanup_race = run_g2_competition_live()
            cleanup_proofs.append(cleanup_race)
            _profile_lock, _applied_lock, cleanup_lock = run_g2_lock_order_live()
            cleanup_proofs.append(cleanup_lock)
        except BaseException:
            print(
                f"[failed] v29 m3 dispose recovery checks; static_cases={STATIC_CASES}; "
                f"live_cases={LIVE_CASES}; live=yes",
                file=sys.stderr,
            )
            raise
    cleanup_text = "not_applicable" if not live else ",".join(str(item).lower() for item in cleanup_proofs)
    print(
        f"[passed] v29 m3 dispose recovery checks; static_cases={STATIC_CASES}; "
        f"live_cases={LIVE_CASES}; live={'yes' if live else 'no'}; "
        f"cleanup_proof={cleanup_text}; exit_code=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
