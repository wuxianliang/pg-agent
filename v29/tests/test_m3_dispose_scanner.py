#!/usr/bin/env python3
"""V29 M3-A gate for the read-only Cordis dispose scanner.

Default mode is pure static fault injection and never opens a socket.  ``--live``
uses disposable PostgreSQL ScratchCluster instances, the registered g2 migration
chain, ordinary loader LOGINs for domain writes, and ordinary readonly LOGINs as
the scanner path.  Bootstrap connections are fixture observers only, never the
scanner observer under test.
"""
from __future__ import annotations

import copy
import inspect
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
import test_m2_port_boundary as boundary  # noqa: E402
from v29.contracts.envelope import canonical_digest, canonical_json_bytes  # noqa: E402
from v29.cordis.dispose_scanner import (  # noqa: E402
    DEFAULT_PAGE_SIZE,
    DISPOSE_SCAN_COLUMNS,
    DISPOSE_SCAN_SQL,
    MAX_PAGE_SIZE,
    SCANNER_TABLE_AUTHORITY_PROBE_SQL,
    SCANNER_TABLES,
    CordisDisposeScanner,
    DisposeContinuationFact,
    derive_dispose_step_anchor,
)
from v29.cordis.sql_command_port import command_effect_id  # noqa: E402
from v29.cordis.sql_port_boundary import (  # noqa: E402
    WRITER_IDENTITY_PROBE_SQL,
    WRITER_MEMBERSHIP_PROBE_SQL,
    PortError,
    principal_id_for_login,
)
from v29.cordis.sql_query_port import (  # noqa: E402
    OBSERVER_AUTHORITY_PROBE_SQL,
    OBSERVER_PROFILE_CHAINS,
    OBSERVER_PROFILE_PROBE_SQL,
    SET_TRANSACTION_READ_ONLY_SQL,
)

STATIC_CASES = 0
LIVE_CASES = 0
STATIC_OBSERVER_LOGIN = "v29c_abcdef0123456789abcd"
STATIC_CHAIN_ACTOR = "v29c_0123456789abcdef0123"
STATIC_INSTALL_ID = "00000000-0000-4000-8000-000000000101"
STATIC_SCOPE_ID = "00000000-0000-4000-8000-000000000102"
STATIC_FIBER_ID = "00000000-0000-4000-8000-000000000103"
STATIC_ROOT_DISPOSE_ID = "00000000-0000-4000-8000-000000000104"
STATIC_PROGRESS_DIGEST = "a" * 64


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


class NamedColumn:
    def __init__(self, name: str, type_code: int = 25) -> None:
        self.name = name
        self.type_code = type_code

    def __len__(self) -> int:
        return 7

    def __getitem__(self, index: int) -> Any:
        return (self.name, self.type_code, 0, 0, 0, 0, 0)[index]


def valid_observer_authority() -> tuple[Any, ...]:
    return (
        True, True, True, True,
        False, False, False, False,
        False, False, False, False,
        False, False, False, False,
        False, False, False, False,
        "v29_cordis_executor", True,
    )


def valid_scanner_table_authority() -> list[tuple[Any, ...]]:
    return [(table, True, False, False, False, False) for table in SCANNER_TABLES]


class FakeScannerCursor(boundary.FakeCursor):
    def execute(self, sql: str, params: tuple[Any, ...] | None = None) -> None:
        check(not self.closed, "fake scanner cursor used after close")
        self.connection.execute_log.append((sql, params))
        self.connection._status = 2
        try:
            rows, _type_code = self.connection._execute_result(sql, params)
        except BaseException:
            self.connection._status = 3
            raise
        self._rows = list(rows)
        self._index = 0
        if sql == DISPOSE_SCAN_SQL:
            self.description = [NamedColumn(name) for name in DISPOSE_SCAN_COLUMNS]
        elif sql == SCANNER_TABLE_AUTHORITY_PROBE_SQL:
            self.description = [NamedColumn(name) for name in ("table_name", "select", "insert", "update", "delete", "truncate")]
        else:
            self.description = [boundary.FakeColumn(25)]


class FakeScannerConnection(boundary.FakeConnection):
    def __init__(
        self,
        *,
        login: str = STATIC_OBSERVER_LOGIN,
        profile: str = "g2",
        scan_rows: list[Any] | None = None,
        scanner_authority_rows: list[Any] | None = None,
    ) -> None:
        super().__init__(login=login, group="v29_readonly")
        self.membership_rows = [("v29_readonly",)]
        self.authority_row = valid_observer_authority()
        self.profile = profile
        self.scan_rows = list(scan_rows or [])
        self.scanner_authority_rows = list(
            scanner_authority_rows if scanner_authority_rows is not None else valid_scanner_table_authority()
        )

    def _execute_result(self, sql: str, params: tuple[Any, ...] | None) -> tuple[list[Any], int]:
        fault = self.probe_faults.get(sql)
        if fault is not None:
            raise fault
        if sql == SET_TRANSACTION_READ_ONLY_SQL:
            return [], 25
        if sql == WRITER_IDENTITY_PROBE_SQL:
            return [self.identity_row], 25
        if sql == WRITER_MEMBERSHIP_PROBE_SQL:
            return list(self.membership_rows), 25
        if sql == OBSERVER_AUTHORITY_PROBE_SQL:
            return [self.authority_row], 16
        if sql == OBSERVER_PROFILE_PROBE_SQL:
            return [tuple(row) for row in OBSERVER_PROFILE_CHAINS.get(self.profile, ())], 25
        if sql == SCANNER_TABLE_AUTHORITY_PROBE_SQL:
            return list(self.scanner_authority_rows), 25
        if sql == DISPOSE_SCAN_SQL:
            return list(self.scan_rows), 25
        return [], 25

    def cursor(self) -> FakeScannerCursor:
        return FakeScannerCursor(self)


def continuation_identity() -> tuple[str, str, dict[str, Any]]:
    request_key = f"cordis/reconcile/{STATIC_ROOT_DISPOSE_ID}/0"
    effect_id = str(command_effect_id(principal_id_for_login(STATIC_CHAIN_ACTOR), "command_reconcile", request_key))
    payload = {"fiber_id": STATIC_FIBER_ID, "action": "advance", "expected_control_seq": 3}
    return effect_id, request_key, payload


def continuation_fact(effect_id: str, payload: dict[str, Any], *, status: str = "ready") -> dict[str, Any]:
    return {
        "effect_id": effect_id,
        "parent_effect_id": STATIC_ROOT_DISPOSE_ID,
        "ordinal": 0,
        "status": status,
        "input_digest": canonical_digest(payload),
        "outcome_digest": None,
        "request_actor": STATIC_CHAIN_ACTOR,
    }


def ready_wire_row(effect_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "effect_id": effect_id,
        "parent_effect_id": STATIC_ROOT_DISPOSE_ID,
        "ordinal": 0,
        "status": "ready",
        "input": copy.deepcopy(payload),
        "input_digest": canonical_digest(payload),
        "request_actor": STATIC_CHAIN_ACTOR,
        "attempt": 0,
        "fence": 0,
        "outcome_digest": None,
        "claim_owner": None,
        "lease_until_present": False,
        "settled_at_present": False,
    }


def static_scan_row(*, with_continuation: bool = True, event_progress: bool = True) -> tuple[Any, ...]:
    effect_id, _key, payload = continuation_identity()
    facts = [continuation_fact(effect_id, payload)] if with_continuation else []
    ready = [ready_wire_row(effect_id, payload)] if with_continuation else []
    return (
        STATIC_INSTALL_ID,
        "dispose_pending",
        STATIC_SCOPE_ID,
        "m3-static-install",
        "1",
        None,
        None,
        STATIC_ROOT_DISPOSE_ID,
        STATIC_CHAIN_ACTOR,
        41 if event_progress else None,
        STATIC_ROOT_DISPOSE_ID if event_progress else None,
        STATIC_PROGRESS_DIGEST if event_progress else None,
        STATIC_ROOT_DISPOSE_ID,
        facts,
        ready,
        0,
        0,
        0,
        0,
    )


def make_static_scanner(
    *,
    scan_rows: list[Any] | None = None,
    page_size: int = DEFAULT_PAGE_SIZE,
    connection: FakeScannerConnection | None = None,
) -> tuple[CordisDisposeScanner, FakeScannerConnection]:
    observer = connection if connection is not None else FakeScannerConnection(
        scan_rows=scan_rows if scan_rows is not None else [static_scan_row()]
    )
    scanner = CordisDisposeScanner(observer, page_size=page_size)
    observer.execute_log.clear()
    observer.commit_count = 0
    observer.rollback_count = 0
    return scanner, observer


def check_static_sql_shape() -> None:
    normalized = " ".join(DISPOSE_SCAN_SQL.split()).upper()
    check("I.STATE = 'DISPOSE_PENDING'" in normalized, "scan SQL discovers only dispose_pending intent")
    check("I.INSTALL_ID > %S::UUID" in normalized, "scan SQL uses immutable keyset comparison")
    check("ORDER BY I.INSTALL_ID" in normalized, "page CTE orders by install_id")
    check("LIMIT %S::INTEGER" in normalized, "scan SQL page bound is parameterized")
    check("OFFSET" not in normalized, "scan SQL never uses OFFSET")
    check("FOR UPDATE" not in normalized and "FOR SHARE" not in normalized, "scan SQL takes no row write locks")
    check(normalized.count("%S") == 3, "scan SQL has exactly cursor/cursor/page-size parameters")
    check("INSERT INTO" not in normalized and "DELETE FROM" not in normalized and "V29_CORDIS.ADVANCE" not in normalized,
          "scan SQL contains no write or advance invocation")
    for required in (
        "EVENT_KIND = 'INSTALL_DISPOSE_PROGRESS'",
        "ORDER BY EV.GLOBAL_SEQ DESC",
        "C.KIND = 'COMMAND_RECONCILE'",
        "D.STATE IN ('OPEN', 'RECONCILING')",
        "PIN.RELEASED_AT IS NULL",
        "E.STATUS = 'UNKNOWN'",
        "C.INVERSE->>'OP' = 'UNKNOWN'",
    ):
        check(required in normalized, f"scan SQL missing fixed projection fragment {required}")
    probe = " ".join(SCANNER_TABLE_AUTHORITY_PROBE_SQL.split()).upper()
    for table in SCANNER_TABLES:
        check(f"'{table.upper()}'" in probe, f"scanner ACL probe covers {table}")
    for privilege in ("INSERT", "UPDATE", "DELETE", "TRUNCATE"):
        check(privilege in probe, f"scanner ACL probe rejects {privilege}")
    source = inspect.getsource(sys.modules["v29.cordis.dispose_scanner"])
    for forbidden in ("os.environ", "psycopg.connect", "psycopg2.connect", "v24.cordis.dp6"):
        check(forbidden not in source, f"scanner module does not use {forbidden}")
    signature = inspect.signature(CordisDisposeScanner)
    check(list(signature.parameters) == ["observer_connection", "page_size"], "constructor accepts injected observer plus bounded page size")
    scanner, _observer = make_static_scanner()
    for forbidden in ("execute", "execute_sql", "write", "mutate", "advance"):
        check(not hasattr(scanner, forbidden), f"scanner exposes no write entrypoint {forbidden}")


def check_static_success_and_transactions() -> None:
    scanner, observer = make_static_scanner()
    page = scanner.scan_page()
    check(len(page.candidates) == 1 and page.next_install_id == STATIC_INSTALL_ID, "one row projects one candidate and final cursor")
    candidate = page.candidates[0]
    effect_id, request_key, payload = continuation_identity()
    check(candidate.install_id == STATIC_INSTALL_ID and candidate.state == "dispose_pending", "candidate exposes exact install identity")
    check(candidate.scope_id == STATIC_SCOPE_ID and candidate.identity == "m3-static-install" and candidate.version == "1",
          "candidate exposes immutable install correlation fields")
    check(candidate.owner_fiber_id is None and candidate.owner_episode_id is None, "root owner fields are a null pair")
    check(candidate.root_dispose_verb == "command_dispose"
          and candidate.root_dispose_effect_id == STATIC_ROOT_DISPOSE_ID
          and candidate.root_dispose_request_actor == STATIC_CHAIN_ACTOR,
          "root dispose verb, chain identity and actor remain visible")
    fact = continuation_fact(effect_id, payload)
    expected_anchor = derive_dispose_step_anchor(
        install_id=STATIC_INSTALL_ID,
        progress_global_seq=41,
        progress_effect_id=STATIC_ROOT_DISPOSE_ID,
        progress_payload_digest=STATIC_PROGRESS_DIGEST,
        initial_dispose_effect_id=STATIC_ROOT_DISPOSE_ID,
        continuation_facts=(fact,),
    )
    check(candidate.dispose_step_anchor == expected_anchor, "candidate anchor exactly matches exported pure derivation")
    recomputed_from_candidate = derive_dispose_step_anchor(
        install_id=candidate.install_id,
        progress_global_seq=candidate.progress_global_seq,
        progress_effect_id=candidate.progress_effect_id,
        progress_payload_digest=candidate.progress_payload_digest,
        initial_dispose_effect_id=candidate.initial_dispose_effect_id,
        continuation_facts=candidate.continuation_facts,
    )
    check(recomputed_from_candidate == candidate.dispose_step_anchor,
          "raw candidate constituents recompute the same anchor")
    check(len(candidate.continuation_facts) == 1 and candidate.continuation_facts[0].effect_id == effect_id,
          "candidate exposes immutable continuation fact constituents")
    check(len(candidate.ready_continuations) == 1, "ready real continuation is projected")
    actual = candidate.ready_continuations[0]
    check(actual.effect_id == effect_id and actual.request_key == request_key, "continuation preserves deterministic effect/key identity")
    check(actual.parent_effect_id == STATIC_ROOT_DISPOSE_ID and actual.ordinal == 0, "continuation preserves parent and ordinal")
    check(actual.request_actor == STATIC_CHAIN_ACTOR, "continuation actor is exposed without runtime filtering")
    check(actual.payload == payload and actual.payload_canonical == canonical_json_bytes(payload),
          "continuation exposes exact payload and canonical bytes")
    check(observer.execute_log == [
        (SET_TRANSACTION_READ_ONLY_SQL, None),
        (DISPOSE_SCAN_SQL, (None, None, DEFAULT_PAGE_SIZE)),
    ], "scan is SET READ ONLY plus exactly one fixed parameterized query")
    check(observer.rollback_count == 1 and observer.commit_count == 0, "successful scan rolls back and never commits")
    check(observer.get_transaction_status() == 0, "successful scan leaves observer IDLE")

    page2 = scanner.scan_page(STATIC_INSTALL_ID)
    check(page2.next_install_id == STATIC_INSTALL_ID, "non-empty cursor page preserves scan position")
    check(observer.execute_log[-1] == (DISPOSE_SCAN_SQL, (STATIC_INSTALL_ID, STATIC_INSTALL_ID, DEFAULT_PAGE_SIZE)),
          "cursor is passed as immutable keyset parameter twice")
    scanner_empty, observer_empty = make_static_scanner(scan_rows=[])
    empty_at_end = scanner_empty.scan_page(STATIC_INSTALL_ID)
    check(empty_at_end.candidates == () and empty_at_end.next_install_id == STATIC_INSTALL_ID,
          "empty page preserves the caller's scan-position cursor")
    empty_restart = scanner_empty.scan_page()
    check(empty_restart.next_install_id is None, "empty restart page keeps null restart cursor")
    check(observer_empty.commit_count == 0 and observer_empty.rollback_count == 2, "empty scans rollback independently")


def check_static_anchor_contract() -> None:
    effect_id, _key, payload = continuation_identity()
    fact_ready = continuation_fact(effect_id, payload)
    base = dict(
        install_id=STATIC_INSTALL_ID,
        progress_global_seq=9,
        progress_effect_id=STATIC_ROOT_DISPOSE_ID,
        progress_payload_digest=STATIC_PROGRESS_DIGEST,
        initial_dispose_effect_id=STATIC_ROOT_DISPOSE_ID,
        continuation_facts=(fact_ready,),
    )
    first = derive_dispose_step_anchor(**base)
    check(first == derive_dispose_step_anchor(**base) and len(first) == 64 and first.islower(),
          "anchor derivation is deterministic lowercase sha256 hex")
    fact_succeeded = dict(fact_ready, status="succeeded", outcome_digest="b" * 64)
    check(derive_dispose_step_anchor(**dict(base, continuation_facts=(fact_succeeded,))) != first,
          "continuation terminal status/digest transition changes anchor")
    check(derive_dispose_step_anchor(**dict(base, progress_global_seq=10)) != first,
          "latest progress global_seq transition changes anchor")
    fallback = derive_dispose_step_anchor(**dict(
        base,
        progress_global_seq=None,
        progress_effect_id=None,
        progress_payload_digest=None,
    ))
    check(fallback != first, "initial-effect fallback is distinct anchor material")

    second_fact = dict(fact_ready, effect_id="00000000-0000-4000-8000-000000000105")
    forward = derive_dispose_step_anchor(**dict(base, continuation_facts=(fact_ready, second_fact)))
    reverse = derive_dispose_step_anchor(**dict(base, continuation_facts=[second_fact, fact_ready]))
    check(forward == reverse and forward != first, "continuation facts are canonicalized in stable effect-id order")
    object_form = derive_dispose_step_anchor(**dict(
        base,
        continuation_facts=(DisposeContinuationFact(**fact_ready),),
    ))
    check(object_form == first, "validated fact objects and exact mappings derive identical anchors")

    def expect_anchor_error(label: str, **overrides: Any) -> None:
        kwargs = dict(base)
        kwargs.update(overrides)
        try:
            derive_dispose_step_anchor(**kwargs)
        except ValueError:
            check(True, label)
        else:
            check(False, label)

    expect_anchor_error("duplicate continuation effect identity rejected", continuation_facts=(fact_ready, fact_ready))
    expect_anchor_error(
        "caller-built fact object is revalidated",
        continuation_facts=(DisposeContinuationFact(**dict(fact_ready, status="bogus")),),
    )
    expect_anchor_error("missing initial dispose identity rejected", initial_dispose_effect_id=None)
    expect_anchor_error("progress global seq requires effect identity", progress_effect_id=None)
    expect_anchor_error(
        "orphan progress identity without global seq rejected",
        progress_global_seq=None,
        progress_payload_digest=None,
    )
    expect_anchor_error(
        "uppercase install identity rejected",
        install_id="aaaaaaaa-0000-4000-8000-000000000101".upper(),
    )


def check_static_rejections() -> None:
    for bad in (0, -1, MAX_PAGE_SIZE + 1, True, "32"):
        try:
            CordisDisposeScanner(FakeScannerConnection(), page_size=bad)  # type: ignore[arg-type]
        except ValueError:
            check(True, f"page_size {bad!r} rejected")
        else:
            check(False, f"page_size {bad!r} rejected")

    scanner, observer = make_static_scanner()
    for label, bad_cursor in (
        ("uppercase cursor", "aaaaaaaa-0000-4000-8000-000000000101".upper()),
        ("noncanonical cursor", "0" * 32),
        ("wrong type cursor", 7),
    ):
        expect_port_error("invalid_request", lambda value=bad_cursor: scanner.scan_page(value), label)  # type: ignore[arg-type]
    check(observer.execute_log == [] and observer.rollback_count == 0, "invalid keyset cursors are rejected before SQL")

    busy = FakeScannerConnection()
    busy._status = 2
    expect_port_error("connection_not_idle", lambda: CordisDisposeScanner(busy), "busy observer construction")
    check(busy.execute_log == [], "busy observer is rejected without touching the connection")

    bad_rows = valid_scanner_table_authority()
    bad_rows[2] = ("effects", True, True, False, False, False)
    expect_port_error(
        "authority_unavailable",
        lambda: CordisDisposeScanner(FakeScannerConnection(scanner_authority_rows=bad_rows)),
        "scanner rejects direct INSERT authority on effects",
    )
    missing_select = [(table, table != "installs", False, False, False, False) for table in SCANNER_TABLES]
    expect_port_error(
        "authority_unavailable",
        lambda: CordisDisposeScanner(FakeScannerConnection(scanner_authority_rows=missing_select)),
        "scanner requires SELECT on installs",
    )

    malformed: list[tuple[str, Any]] = [
        ("wrong row width", tuple(list(static_scan_row())[:-1])),
        ("installed row leaked", tuple([STATIC_INSTALL_ID, "installed", *list(static_scan_row())[2:]])),
    ]
    row = list(static_scan_row())
    row[14] = [dict(row[14][0], effect_id="00000000-0000-4000-8000-000000000999")]
    malformed.append(("ready continuation reserved effect mismatch", tuple(row)))
    row = list(static_scan_row())
    row[14] = [dict(row[14][0], input=dict(row[14][0]["input"], action="off"))]
    malformed.append(("ready continuation payload action mismatch", tuple(row)))
    row = list(static_scan_row())
    row[7] = None
    malformed.append(("missing root dispose identity", tuple(row)))
    row = list(static_scan_row())
    row[11] = None
    malformed.append(("missing progress payload digest", tuple(row)))
    row = list(static_scan_row(event_progress=False))
    row[10] = STATIC_ROOT_DISPOSE_ID
    malformed.append(("orphan progress effect without global seq", tuple(row)))
    for label, bad_row in malformed:
        bad_scanner, bad_observer = make_static_scanner(connection=FakeScannerConnection(scan_rows=[bad_row]))
        expect_port_error("invalid_reply", bad_scanner.scan_page, label)
        check(bad_observer.rollback_count == 1 and bad_observer.commit_count == 0,
              f"{label}: malformed scan row rolls back without commit")


def check_static_fallback_and_counts() -> None:
    row = static_scan_row(with_continuation=False, event_progress=False)
    scanner, _observer = make_static_scanner(scan_rows=[row])
    candidate = scanner.scan_page().candidates[0]
    check(candidate.ready_continuations == (), "candidate without ready continuations exposes empty tuple")
    check(candidate.active_pin_count == 0 and candidate.unknown_effect_count == 0
          and candidate.unknown_inverse_count == 0 and candidate.open_or_reconciling_debt_count == 0,
          "diagnostic count fields project exact nonnegative SQL counts")
    expected = derive_dispose_step_anchor(
        install_id=STATIC_INSTALL_ID,
        progress_global_seq=None,
        progress_effect_id=None,
        progress_payload_digest=None,
        initial_dispose_effect_id=STATIC_ROOT_DISPOSE_ID,
        continuation_facts=(),
    )
    check(candidate.dispose_step_anchor == expected, "fallback anchor uses initial succeeded dispose effect identity")


def check_static() -> None:
    check_static_sql_shape()
    check_static_success_and_transactions()
    check_static_anchor_contract()
    check_static_rejections()
    check_static_fallback_and_counts()


def unique_root_payload(identity: str) -> dict[str, Any]:
    payload = copy.deepcopy(fx.ROOT_INSTALL_PAYLOAD)
    payload["install_id"] = str(uuid.uuid4())
    payload["fiber_id"] = str(uuid.uuid4())
    payload["scope"]["id"] = str(uuid.uuid4())
    payload["identity"] = identity
    return payload


def install_unique(connection: Any, identity: str) -> tuple[dict[str, Any], fx.CommandResult]:
    payload = unique_root_payload(identity)
    result = fx.install_root(
        connection,
        payload=payload,
        request_key="m3/install/" + uuid.uuid4().hex,
        label=identity,
    )
    return payload, result


def install_owned_unique(
    connection: Any,
    observer: Any,
    owner: fx.OwnerRef,
    identity: str,
) -> tuple[str, str, fx.CommandResult]:
    result = fx.install_owned(
        connection,
        observer,
        owner,
        identity=identity,
        request_key="m3/install-owned/" + uuid.uuid4().hex,
        label=identity,
    )
    check_live(result.response.get("disposition") == "committed", f"{identity}: owned install commits: {result.response}")
    return result.payload["install_id"], result.payload["fiber_id"], result


def dispose_unique(connection: Any, install_id: str, label: str, *, commit: bool = True) -> fx.CommandResult:
    return fx.dispose(
        connection,
        install_id,
        request_key="m3/dispose/" + uuid.uuid4().hex,
        commit=commit,
        label=label,
    )


def scan_all(scanner: CordisDisposeScanner, *, limit: int = 64) -> list[Any]:
    cursor = None
    seen: list[Any] = []
    rounds = 0
    while True:
        rounds += 1
        if rounds > limit:
            raise AssertionError("keyset scan did not terminate")
        page = scanner.scan_page(cursor)
        if not page.candidates:
            return seen
        ids = [candidate.install_id for candidate in page.candidates]
        if cursor is not None:
            check_live(all(install_id > cursor for install_id in ids), "keyset page strictly advances beyond cursor")
        check_live(len(ids) <= scanner.page_size, "keyset page respects configured page size")
        check_live(ids == sorted(ids) and len(set(ids)) == len(ids), "keyset page is ordered without duplicates")
        seen.extend(page.candidates)
        cursor = page.next_install_id


def candidate_by_id(candidates: list[Any] | tuple[Any, ...], install_id: str) -> Any:
    matches = [candidate for candidate in candidates if candidate.install_id == install_id]
    check_live(len(matches) == 1, f"expected exactly one candidate for {install_id}")
    return matches[0]


def readonly_permission_probe(connection: Any) -> None:
    probes = (
        ("advance execute", "SELECT v29_cordis.advance(%s::uuid, %s::bytea)", (str(uuid.uuid4()), b"{}")),
        ("install table write", "UPDATE v29_cordis.installs SET state=state WHERE false", ()),
        ("effect table delete", "DELETE FROM v29_cordis.effects WHERE false", ()),
    )
    for label, sql, params in probes:
        check_live(connection.get_transaction_status() == 0, f"{label}: probe entry IDLE")
        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, params)
        except Exception as exc:
            sqlstate = getattr(exc, "pgcode", getattr(exc, "sqlstate", None))
            check_live(sqlstate == "42501", f"{label}: readonly observer gets insufficient_privilege, got {sqlstate}")
        else:
            check_live(False, f"{label}: readonly observer unexpectedly executed write-capable SQL")
        connection.rollback()
        check_live(connection.get_transaction_status() == 0, f"{label}: probe rollback exits IDLE")


def run_g2_core_live() -> tuple[str, tuple[int, ...], bool]:
    import v29.migrations as migrations

    cases_start = LIVE_CASES
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "m3-scanner-core")
    connections: list[Any] = []
    cleanup_ok = False
    outcome: tuple[str, tuple[int, ...]] | None = None
    try:
        bootstrap = cluster.connect()
        connections.append(bootstrap)
        registry = migrations._load_step_registry(profile="g2")
        applied = tuple(migrations._apply_registered_steps(bootstrap, registry))
        check_live(applied == migrations.G2_REQUIRED_VERSIONS, f"core live applies exact g2 chain {applied}")

        loader = fx.open_login(cluster, "v29_loader_admin")
        readonly_a = fx.open_login(cluster, "v29_readonly")
        readonly_b = fx.open_login(cluster, "v29_readonly")
        connections.extend([loader.connection, readonly_a.connection, readonly_b.connection])
        scanner = CordisDisposeScanner(readonly_a.connection)
        check_live(scanner.profile == "g2" and scanner.observer_login == readonly_a.login,
                   "scanner binds verified g2 readonly observer")
        check_live(scanner.observer_login != loader.login and scanner.page_size == DEFAULT_PAGE_SIZE,
                   "scanner observer is independent and default page size is 32")

        root_payload, _root_install = install_unique(loader.connection, "m3 core owner root")
        root_activation = fx.activate(
            loader.connection,
            bootstrap,
            root_payload["fiber_id"],
            max_steps=64,
            label="m3 scanner owner root activation",
        )
        owner = root_activation.owner
        check_live(scanner.scan_page().candidates == (), "fresh installed active row with no pin is excluded and never auto-disposed")

        simple_identity = "m3-core-simple-dispose"
        simple_install_id, _simple_fiber_id, _simple_result = install_owned_unique(
            loader.connection,
            bootstrap,
            owner,
            simple_identity,
        )
        check_live(scanner.scan_page().candidates == (), "owned installed row remains excluded before legal dispose intent")

        first_dispose = dispose_unique(loader.connection, simple_install_id, "m3 core initial dispose")
        initial_candidate = candidate_by_id(scan_all(scanner), simple_install_id)
        check_live(initial_candidate.state == "dispose_pending", "legal dispose_pending intent is discovered")
        check_live(initial_candidate.root_dispose_verb == "command_dispose"
                   and initial_candidate.root_dispose_effect_id == str(first_dispose.effect_id)
                   and initial_candidate.root_dispose_request_actor == loader.login,
                   "loader-created chain remains visible with logical root verb/actor exposed")
        check_live(initial_candidate.initial_dispose_effect_id == str(first_dispose.effect_id)
                   and initial_candidate.progress_global_seq is not None
                   and initial_candidate.progress_effect_id == str(first_dispose.effect_id)
                   and initial_candidate.progress_payload_digest is not None,
                   "candidate exposes exact raw install-progress anchor constituents")
        check_live(initial_candidate.continuation_facts == (), "initial dispose request has no continuation facts")
        check_live(initial_candidate.ready_continuations == (), "initial dispose request has no fabricated continuation")
        check_live(initial_candidate.active_pin_count == 0, "absence of pins is diagnostic only, not authorization")
        check_live(len(initial_candidate.dispose_step_anchor) == 64 and initial_candidate.dispose_step_anchor.islower(),
                   "candidate exposes lowercase sha256 dispose-step anchor")
        check_live(initial_candidate.scope_id == owner.scope_id
                   and initial_candidate.identity == simple_identity
                   and initial_candidate.version == "1"
                   and initial_candidate.owner_fiber_id == owner.fiber_id
                   and initial_candidate.owner_episode_id == owner.episode_id,
                   "candidate exposes immutable install identity and owner correlation fields")

        upper_install_id, _upper_fiber_id, _upper_install = install_owned_unique(
            loader.connection,
            bootstrap,
            owner,
            "m3-core-uppercase-dispose",
        )
        upper_dispose = dispose_unique(loader.connection, upper_install_id.upper(), "m3 uppercase initial dispose")
        upper_candidate = candidate_by_id(scan_all(scanner), upper_install_id)
        check_live(upper_candidate.root_dispose_effect_id == str(upper_dispose.effect_id)
                   and upper_candidate.root_dispose_request_actor == loader.login
                   and upper_candidate.initial_dispose_effect_id == str(upper_dispose.effect_id),
                   "schema-legal uppercase install UUID spellings remain discoverable")
        check_live(upper_candidate.dispose_step_anchor == derive_dispose_step_anchor(
            install_id=upper_candidate.install_id,
            progress_global_seq=upper_candidate.progress_global_seq,
            progress_effect_id=upper_candidate.progress_effect_id,
            progress_payload_digest=upper_candidate.progress_payload_digest,
            initial_dispose_effect_id=upper_candidate.initial_dispose_effect_id,
            continuation_facts=upper_candidate.continuation_facts,
        ), "uppercase-root candidate anchor remains exactly reproducible")

        restart_scanner = CordisDisposeScanner(readonly_b.connection)
        restarted_candidate = candidate_by_id(scan_all(restart_scanner), simple_install_id)
        check_live(restarted_candidate.dispose_step_anchor == initial_candidate.dispose_step_anchor,
                   "restart with empty cursor rediscovers identical durable candidate/anchor")

        zero_write_page = fx.assert_zero_write(
            readonly_a.connection,
            lambda: scanner.scan_page(),
            label="m3 scanner core scan",
        )
        check_live(len(zero_write_page.candidates) >= 1 and zero_write_page.next_install_id is not None,
                   "zero-write proof wraps a real nonempty scan")
        readonly_permission_probe(readonly_a.connection)

        active_install_id, active_fiber_id, _active_install = install_owned_unique(
            loader.connection,
            bootstrap,
            owner,
            "m3-core-continuation-install",
        )
        activation = fx.activate(
            loader.connection,
            bootstrap,
            active_fiber_id,
            max_steps=64,
            label="m3 scanner continuation activation",
        )
        check_live(activation.owner.fiber_id == active_fiber_id, "continuation fixture child is active")
        active_first = dispose_unique(loader.connection, active_install_id, "m3 active initial dispose")
        after_first = candidate_by_id(scan_all(scanner), active_install_id)
        active_second = dispose_unique(loader.connection, active_install_id, "m3 active step dispose")
        check_live(len(active_second.response.get("emitted", [])) == 1, "second dispose emits exactly one continuation")
        expected_continuation = fx.advance_child(active_second, loader.connection, bootstrap)
        after_second = candidate_by_id(scan_all(scanner), active_install_id)
        check_live(len(after_second.ready_continuations) == 1, "scanner projects the current real ready continuation")
        actual = after_second.ready_continuations[0]
        check_live(actual.effect_id == expected_continuation.effect_id
                   and actual.request_key == expected_continuation.request_key
                   and actual.parent_effect_id == expected_continuation.parent_effect_id
                   and actual.ordinal == expected_continuation.ordinal,
                   "continuation effect/key/parent/ordinal exactly match authoritative durable row")
        check_live(actual.payload == expected_continuation.payload
                   and actual.payload_canonical == canonical_json_bytes(expected_continuation.payload),
                   "continuation payload and canonical bytes exactly match durable input")
        check_live(actual.request_actor == loader.login
                   and after_second.root_dispose_request_actor == loader.login
                   and after_second.root_dispose_effect_id == str(active_first.effect_id),
                   "logical root and continuation actors are exposed without cross-actor filtering")
        recomputed_live_anchor = derive_dispose_step_anchor(
            install_id=after_second.install_id,
            progress_global_seq=after_second.progress_global_seq,
            progress_effect_id=after_second.progress_effect_id,
            progress_payload_digest=after_second.progress_payload_digest,
            initial_dispose_effect_id=after_second.initial_dispose_effect_id,
            continuation_facts=after_second.continuation_facts,
        )
        check_live(recomputed_live_anchor == after_second.dispose_step_anchor,
                   "live candidate raw constituents recompute its anchor exactly")
        check_live(len(after_second.continuation_facts) == 1, "live candidate exposes the persisted continuation fact")
        continuation_fact_live = after_second.continuation_facts[0]
        check_live(continuation_fact_live.effect_id == actual.effect_id
                   and continuation_fact_live.parent_effect_id == actual.parent_effect_id
                   and continuation_fact_live.ordinal == actual.ordinal
                   and continuation_fact_live.status == "ready"
                   and continuation_fact_live.input_digest == canonical_digest(actual.payload)
                   and continuation_fact_live.outcome_digest is None
                   and continuation_fact_live.request_actor == actual.request_actor,
                   "continuation fact carries exact durable identity, status, digest and actor")
        check_live(after_second.dispose_step_anchor != after_first.dispose_step_anchor,
                   "ready continuation allocation changes the dispose-step anchor")
        check_live(str(active_first.effect_id) != str(active_second.effect_id), "dispose steps have distinct durable identities")

        print(
            "[evidence] m3-scanner-live lane=core profile=g2 applied="
            + ",".join(str(version) for version in applied)
            + " installed_excluded=true dispose_pending=true root_actor_visible=true continuation=true"
            + " restart_rescan=true readonly_acl=true zero_write=true"
            + f" live_cases={LIVE_CASES - cases_start}"
        )
        outcome = ("g2", applied)
    finally:
        for connection in connections:
            try:
                connection.close()
            except Exception:
                pass
        cluster.destroy()
        cleanup_ok = migrations._cleanup_proof_ok(cluster.cleanup_proof)
        check_live(cleanup_ok, "core scratch cleanup proof is complete")
    if outcome is None:
        raise AssertionError("core live finished without an outcome")
    return outcome[0], outcome[1], cleanup_ok


def run_g2_keyset_live() -> tuple[str, tuple[int, ...], bool]:
    import v29.migrations as migrations

    cases_start = LIVE_CASES
    cluster = migrations.ScratchCluster.create(str(uuid.uuid4()), "m3-scanner-keyset")
    connections: list[Any] = []
    cleanup_ok = False
    outcome: tuple[str, tuple[int, ...]] | None = None
    try:
        bootstrap = cluster.connect()
        connections.append(bootstrap)
        registry = migrations._load_step_registry(profile="g2")
        applied = tuple(migrations._apply_registered_steps(bootstrap, registry))
        check_live(applied == migrations.G2_REQUIRED_VERSIONS, f"keyset live applies exact g2 chain {applied}")

        loader_a = fx.open_login(cluster, "v29_loader_admin")
        loader_b = fx.open_login(cluster, "v29_loader_admin")
        readonly = fx.open_login(cluster, "v29_readonly")
        connections.extend([loader_a.connection, loader_b.connection, readonly.connection])
        scanner = CordisDisposeScanner(readonly.connection, page_size=2)

        root_payload, _root_install = install_unique(loader_a.connection, "m3 keyset owner root")
        owner = fx.activate(
            loader_a.connection,
            bootstrap,
            root_payload["fiber_id"],
            max_steps=64,
            label="m3 keyset owner root activation",
        ).owner

        expected_ids: list[str] = []
        for index in range(5):
            install_id, _fiber_id, _result = install_owned_unique(
                loader_a.connection,
                bootstrap,
                owner,
                f"m3-keyset-{index}",
            )
            dispose_unique(loader_a.connection, install_id, f"m3 keyset dispose {index}")
            expected_ids.append(install_id)
        expected_ids.sort()

        cursor = None
        pages: list[list[str]] = []
        empty_cursor = None
        for _round in range(8):
            page = scanner.scan_page(cursor)
            ids = [candidate.install_id for candidate in page.candidates]
            if not ids:
                empty_cursor = page.next_install_id
                break
            pages.append(ids)
            cursor = page.next_install_id
        else:
            check_live(False, "multi-page scan terminates")
        flattened = [install_id for page_ids in pages for install_id in page_ids]
        check_live([len(page_ids) for page_ids in pages] == [2, 2, 1],
                   f"page sizes split 5 candidates as 2/2/1: {[len(page_ids) for page_ids in pages]}")
        check_live(flattened == expected_ids, "multi-page keyset has no duplicates or missed pages")
        check_live(empty_cursor == expected_ids[-1], "terminal empty page preserves final scan-position cursor")

        baseline_ids = {candidate.install_id for candidate in scan_all(scanner)}
        concurrent_install_id, _concurrent_fiber_id, _concurrent_result = install_owned_unique(
            loader_b.connection,
            bootstrap,
            owner,
            "m3-concurrent-added",
        )
        uncommitted = dispose_unique(
            loader_b.connection,
            concurrent_install_id,
            "m3 concurrent uncommitted dispose",
            commit=False,
        )
        during_ids = {candidate.install_id for candidate in scan_all(scanner)}
        check_live(concurrent_install_id not in during_ids, "uncommitted concurrent dispose intent is not visible")
        loader_b.connection.commit()
        check_live(loader_b.connection.get_transaction_status() == 0, "concurrent writer commit exits IDLE")
        after = scan_all(scanner)
        after_ids = {candidate.install_id for candidate in after}
        check_live(concurrent_install_id in after_ids,
                   "committed concurrently added candidate is visible in a subsequent round")
        check_live(baseline_ids.issubset(after_ids), "subsequent round retains previously committed candidates")
        check_live(str(uncommitted.effect_id) == candidate_by_id(after, concurrent_install_id).root_dispose_effect_id,
                   "visible concurrent candidate uses durable committed dispose identity")

        print(
            "[evidence] m3-scanner-live lane=keyset profile=g2 applied="
            + ",".join(str(version) for version in applied)
            + " multipage_no_duplicates=true concurrent_add_visible=true"
            + f" live_cases={LIVE_CASES - cases_start}"
        )
        outcome = ("g2", applied)
    finally:
        for connection in connections:
            try:
                connection.rollback()
            except Exception:
                pass
            try:
                connection.close()
            except Exception:
                pass
        cluster.destroy()
        cleanup_ok = migrations._cleanup_proof_ok(cluster.cleanup_proof)
        check_live(cleanup_ok, "keyset scratch cleanup proof is complete")
    if outcome is None:
        raise AssertionError("keyset live finished without an outcome")
    return outcome[0], outcome[1], cleanup_ok


def main() -> int:
    live = "--live" in sys.argv[1:]
    if any(arg != "--live" for arg in sys.argv[1:]):
        print("usage: uv run --frozen python v29/tests/test_m3_dispose_scanner.py [--live]", file=sys.stderr)
        return 2
    check_static()
    cleanup_proofs: list[bool] = []
    if live:
        try:
            _profile_core, _applied_core, cleanup_core = run_g2_core_live()
            cleanup_proofs.append(cleanup_core)
            _profile_keyset, _applied_keyset, cleanup_keyset = run_g2_keyset_live()
            cleanup_proofs.append(cleanup_keyset)
        except BaseException:
            print(
                f"[failed] v29 m3 dispose scanner checks; static_cases={STATIC_CASES}; "
                f"live_cases={LIVE_CASES}; live=yes",
                file=sys.stderr,
            )
            raise
    cleanup_text = "not_applicable" if not live else ",".join(str(item).lower() for item in cleanup_proofs)
    print(
        f"[passed] v29 m3 dispose scanner checks; static_cases={STATIC_CASES}; "
        f"live_cases={LIVE_CASES}; live={'yes' if live else 'no'}; "
        f"cleanup_proof={cleanup_text}; exit_code=0"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
