"""M1 disposable PostgreSQL fixture; no V27 runtime or execution proofs.

Only the attested local pgembed Unix socket is usable.  The caller enters the
V24 server helper scope, as required by the plan.  Cleanup is OID-checked and
database-first; preexisting V28 groups are preserved.
"""
from __future__ import annotations

import contextlib
import os
import secrets
import socket
import sys
import tempfile
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import parse_dsn
from v24.s1.setup_db import validate_local_dsn
from v28.storage import migrations

_ENV_KEYS = ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "STEPFUN_API_KEY",
             "STEPFUN_CODING_PLAN_API", "V24_LITELLM_API_KEY", "V24_LITELLM_API_BASE")
_TCP = None
_URLOPEN = None


@contextlib.contextmanager
def blocked_network():
    """Fail closed on TCP/provider IO, while allowing local Unix sockets."""
    global _TCP, _URLOPEN
    if _TCP is not None:
        yield
        return
    _TCP, _URLOPEN = socket.create_connection, urllib.request.urlopen

    def blocked(*args, **kwargs):
        raise AssertionError("network/provider access is forbidden in V28 gates")

    socket.create_connection = blocked
    urllib.request.urlopen = blocked
    try:
        # Positive controls hit the tripwire without making a connection.
        for invoke in (lambda: socket.create_connection(("127.0.0.1", 1)),
                       lambda: urllib.request.urlopen("http://127.0.0.1/")):
            try:
                invoke()
            except AssertionError as exc:
                assert str(exc) == "network/provider access is forbidden in V28 gates"
            else:
                raise AssertionError("network tripwire did not fire")
        yield
    finally:
        socket.create_connection, urllib.request.urlopen = _TCP, _URLOPEN
        _TCP = _URLOPEN = None


@contextlib.contextmanager
def clean_environment():
    saved = {key: os.environ.pop(key) for key in os.environ if key.startswith("PG") or key in _ENV_KEYS}
    try:
        yield
    finally:
        for key in list(os.environ):
            if key.startswith("PG") or key in _ENV_KEYS:
                os.environ.pop(key)
        os.environ.update(saved)


def _check_dsn(dsn: str, socket_dir: str, port: int, database: str, user: str | None = None) -> None:
    params = validate_local_dsn(dsn, socket_dir)
    if params.get("port") != str(port) or params.get("dbname") != database:
        raise AssertionError("fixture DSN does not identify the exact port/database")
    if user is not None and params.get("user") != user:
        raise AssertionError("fixture DSN does not identify the exact login")


def _state(conn, role: str):
    with conn.cursor() as cur:
        cur.execute("""SELECT oid::bigint, rolsuper, rolcreatedb, rolcreaterole,
            rolinherit, rolcanlogin, rolreplication, rolbypassrls
            FROM pg_catalog.pg_roles WHERE rolname=%s""", (role,))
        return cur.fetchone()


def _oid(conn, kind: str, name: str):
    query = {"database": "SELECT oid::bigint FROM pg_catalog.pg_database WHERE datname=%s",
             "role": "SELECT oid::bigint FROM pg_catalog.pg_roles WHERE rolname=%s"}[kind]
    with conn.cursor() as cur:
        cur.execute(query, (name,))
        row = cur.fetchone()
    return None if row is None else int(row[0])


def _memberships(conn, role: str) -> frozenset[str]:
    with conn.cursor() as cur:
        cur.execute("""SELECT parent.rolname
            FROM pg_catalog.pg_auth_members AS m
            JOIN pg_catalog.pg_roles AS parent ON parent.oid=m.roleid
            WHERE m.member=%s::regrole""", (role,))
        return frozenset(str(row[0]) for row in cur.fetchall())


def _group_memberships(role: str) -> frozenset[str]:
    expected = {
        "v28_coordinator": frozenset({"v28_agent"}),
        "v28_admin": frozenset({"v28_coordinator"}),
    }
    return expected.get(role, frozenset())


@dataclass
class ScratchPG:
    fixture: object
    root: Path
    admin_dsn: str
    service_dsn: str
    major: int
    group_oids: dict[str, int] = field(default_factory=dict)
    created_groups: dict[str, int] = field(default_factory=dict)
    login: str = ""
    login_oid: int = 0
    cleaned: bool = False

    @property
    def name(self) -> str:
        return self.fixture.name

    def connect(self, *, service: bool = False, autocommit: bool = False):
        dsn = self.service_dsn if service else self.admin_dsn
        conn = psycopg2.connect(dsn)
        conn.autocommit = autocommit
        return conn

    def assert_role_state(self) -> None:
        with contextlib.closing(psycopg2.connect(self.admin_dsn)) as conn:
            for role, oid in self.group_oids.items():
                state = _state(conn, role)
                assert state is not None and int(state[0]) == oid
                expected = (False, False, False, role != "v28_owner", False, False, False)
                assert tuple(state[1:]) == expected
            state = _state(conn, self.login)
            assert state is not None and int(state[0]) == self.login_oid
            assert tuple(state[1:]) == (False, False, False, True, True, False, False)
            conn.rollback()

    def close(self) -> None:
        if self.cleaned:
            return
        self.cleaned = True
        errors = []
        try:
            self.fixture.cleanup()
        except Exception as exc:
            errors.append(exc)
        # The helper scope is still live; maintenance connections remain valid.
        with contextlib.closing(psycopg2.connect(self.fixture.maintenance_dsn)) as conn:
            conn.autocommit = True
            if _oid(conn, "database", self.name) is not None:
                errors.append(AssertionError("fixture database remains"))

            if self.login and not self.login_oid and _oid(conn, "role", self.login) is not None:
                errors.append(AssertionError(f"fixture login has no recorded OID: {self.login}"))
            if self.login and self.login_oid:
                state = _state(conn, self.login)
                if state is None:
                    errors.append(AssertionError(f"fixture login missing before cleanup: {self.login}"))
                elif int(state[0]) != self.login_oid:
                    errors.append(AssertionError(f"role OID changed: {self.login}"))
                elif tuple(state[1:]) != (False, False, False, True, True, False, False):
                    errors.append(AssertionError(f"role attributes changed: {self.login}"))
                elif _memberships(conn, self.login) != frozenset({"v28_service"}):
                    errors.append(AssertionError(f"role memberships changed: {self.login}"))
                else:
                    try:
                        with conn.cursor() as cur:
                            cur.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(self.login)))
                    except Exception as exc:
                        errors.append(exc)

            # bootstrap_groups reports only roles it actually created.  Drop
            # exactly those roles in reverse creation order; never drop a
            # preexisting group even when its name is in GROUP_ROLES.
            for role in reversed(tuple(self.created_groups)):
                oid = self.created_groups[role]
                state = _state(conn, role)
                if state is None:
                    continue
                if int(state[0]) != oid:
                    errors.append(AssertionError(f"role OID changed: {role}"))
                    continue
                if tuple(state[1:]) != (False, False, False, role != "v28_owner", False, False, False):
                    errors.append(AssertionError(f"role attributes changed: {role}"))
                    continue
                if _memberships(conn, role) != _group_memberships(role):
                    errors.append(AssertionError(f"role memberships changed: {role}"))
                    continue
                try:
                    with conn.cursor() as cur:
                        cur.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
                except Exception as exc:
                    errors.append(exc)

            if self.login and self.login_oid and _oid(conn, "role", self.login) is not None:
                errors.append(AssertionError(f"fixture login remains: {self.login}"))
            for role in self.created_groups:
                if _oid(conn, "role", role) is not None:
                    errors.append(AssertionError(f"fixture-created group remains: {role}"))
            for role, oid in self.group_oids.items():
                if role in self.created_groups or not oid:
                    continue
                state = _state(conn, role)
                if state is None or int(state[0]) != oid:
                    errors.append(AssertionError(f"preexisting group was not preserved: {role}"))
                elif tuple(state[1:]) != (False, False, False, role != "v28_owner", False, False, False):
                    errors.append(AssertionError(f"preexisting group attributes changed: {role}"))
                elif _memberships(conn, role) != _group_memberships(role):
                    errors.append(AssertionError(f"preexisting group memberships changed: {role}"))
        if errors:
            raise RuntimeError("V28 scratch cleanup failed") from errors[0]


@dataclass
class N1Harness:
    """Plan §6 V27 N1 fixture carrier; production code never imports this."""
    fixture: object
    root: Path
    label: str
    script: list
    gateway: object | None = None
    max_steps: int = 16
    existing_scope: str | None = None
    journal_path: Path | None = None
    principal: str | None = None
    endpoint: str = "fixture-endpoint"
    catalog: dict = field(default_factory=lambda: {"tools": []})

    def __post_init__(self):
        import hashlib
        import uuid
        from v24.host.db import HostDB
        from v24.host.journal import HostJournal
        from v24.host.worker import HostWorker
        from v24.kernel.bindings import HostSessionBindingPort
        from v24.kernel.commands import HostCommandAdapter
        from v24.kernel.driver import KernelDriverAdapter
        from v24.kernel.queries import HostQueryAdapter
        from v27.adapters.v24_commands import StaticScopeResolver, V24SessionCommandAdapter, fixed_resolution
        from v27.adapters.v24_driver import V24DriverPortAdapter
        from v27.adapters.v24_queries import V24SessionQueryAdapter
        from v27.providers.fake import FakeExecutorGateway, FakeModelAdapter
        from v27.runtime.worker import RuntimeWorker, SessionControlAPI

        class KernelRuntime:
            def __init__(self, db, journal, worker):
                self.db, self.journal, self.worker = db, journal, worker
            def close(self):
                errors = []
                for obj in (self.journal, self.db):
                    try:
                        obj.close()
                    except Exception as exc:
                        errors.append(exc)
                if errors:
                    raise RuntimeError(str(errors[0]))

        self.host = HostDB(self.fixture.role_dsn("admin"), self.fixture.role_dsn("service"))
        try:
            if self.existing_scope is None:
                scope = self.host.scope_control("create_root", None, {}, None, "v28-" + self.label)
                assert scope.get("disposition") == "committed", scope
                self.scope_id = scope["emitted"][0]
            else:
                self.scope_id = str(self.existing_scope)
            self.principal = self.principal or str(uuid.UUID(hashlib.md5(
                self.fixture.roles["admin"].encode("utf-8")).hexdigest()))
            if self.journal_path is None:
                directory = self.root / self.label
                directory.mkdir(mode=0o700)
                self.journal_path = directory / "host.jsonl"
            self.journal_path = Path(self.journal_path)
            self.journal = HostJournal.open(self.journal_path)
            self.model = FakeModelAdapter(self.script)
            self.worker24 = HostWorker(self.host, self.journal, adapter=self.model,
                                       default_lease_ms=1000)
            self.kernel_runtime = KernelRuntime(self.host, self.journal, self.worker24)
            self.driver = V24DriverPortAdapter(KernelDriverAdapter(self.kernel_runtime))
            self.gateway = self.gateway or FakeExecutorGateway()
            resolver = StaticScopeResolver({self.endpoint: fixed_resolution(
                self.scope_id, None, self.catalog)})
            commands = V24SessionCommandAdapter(HostCommandAdapter(self.host), resolver)
            queries = HostQueryAdapter(self.host)
            self.runtime = RuntimeWorker(self.driver, self.gateway, max_steps=self.max_steps,
                                         reconcile_limit=2)
            self.api = SessionControlAPI(commands, V24SessionQueryAdapter(
                HostSessionBindingPort(queries), queries), self.runtime,
                endpoint=self.endpoint)
        except BaseException:
            self.host.close()
            raise

    def close(self):
        self.runtime.close()


class ScratchProofAuthority:
    """Scratch-only issuer for executed fake N1 fixture proof records."""
    def __init__(self, scratch, n1):
        self.scratch = scratch
        self.n1 = n1
        self.producer_principal = str(uuid.uuid4())
        self.producer_agent = "m3-fixture"
        self._issued = set()

    def permits(self, record) -> bool:
        from v28.contracts import debt_proof_digest
        return (getattr(record, "source", None).value == "m3_fixture"
                and debt_proof_digest(record) in self._issued)

    def source_allowed(self, source: str) -> bool:
        return source == "m3_fixture"

    def issue(self, executor, *, dispatch_id: str, card_revision: int,
              claim_id: str, claim_epoch: int, transfer_id: str | None = None):
        """Build and ingest a record only from attested scratch observations."""
        from v27.providers.base import ProviderOwner
        from v27.session.models import PollRequest
        from v28.contracts import (CleanupState, DebtFacts, DebtProofRecordRequest,
            ProofOutcome, ProofSource, TrustedDebtRecord, debt_proof_digest)
        from v28.storage.repository import Repository
        connection = self.scratch.connect(service=True)
        try:
            repository = Repository(connection)
            with repository.transaction():
                row = repository.dispatch(dispatch_id)
                if row is None:
                    raise AssertionError("fixture dispatch missing")
                card = repository.card_snapshot(str(row["card_id"]))
                claim = repository.claim(claim_id)
                receipt = repository.execution_receipt(dispatch_id)
                if (card is None or int(card["revision"]) != card_revision or claim is None
                        or str(claim["card_id"]) != str(row["card_id"])
                        or int(claim["claim_epoch"]) != claim_epoch
                        or str(row["claim_id"]) != claim_id or int(row["claim_epoch"]) != claim_epoch
                        or receipt is None or repository.unresolved_attempt(dispatch_id) is not None
                        or row["state"] not in {"observed", "closed"}
                        or receipt["disposition"] not in {"completed", "failed", "cancelled"}):
                    raise AssertionError("fixture proof requires an observed original execution")
                if transfer_id is not None:
                    transfer = repository.transfer(transfer_id)
                    if (transfer is None or str(transfer["old_claim_id"]) != claim_id
                            or int(transfer["old_claim_epoch"]) != claim_epoch
                            or transfer["state"] != "quiescing"):
                        raise AssertionError("fixture transfer mismatch")
                observed_at = repository.database_time()
        finally:
            connection.close()
        response = self.n1.api.poll(self.n1.principal, PollRequest(str(row["session_id"])))
        fact = response.to_mapping()
        snapshot = fact.get("snapshot") or {}
        if (not fact.get("ok") or fact.get("session_id") != str(row["session_id"])
                or fact.get("run_id") != str(row["run_id"])
                or fact.get("binding_generation") != int(row["binding_generation"])
                or snapshot.get("status") not in {"completed", "failed", "cancelled"}
                or snapshot.get("state") != "terminal"):
            raise AssertionError(f"fixture proof lacks a terminal original N1 observation: fact={fact!r} row={dict(row)!r}")
        cleanup = self.n1.gateway.cleanup(ProviderOwner(
            "v28-fixture:" + str(row["session_id"]) + ":" + str(row["run_id"]),
            {"session_id": str(row["session_id"]), "run_id": str(row["run_id"]),
             "binding_generation": int(row["binding_generation"])}, {}))
        if cleanup.state != "complete":
            raise AssertionError("fixture cleanup is not confirmed")
        record = TrustedDebtRecord(
            1, ProofSource.M3_FIXTURE, str(row["card_id"]), card_revision,
            claim_id, claim_epoch, transfer_id, dispatch_id, int(row["owner_fence"]),
            str(row["session_id"]), ProofOutcome.EXECUTED, str(row["run_id"]),
            int(row["binding_generation"]), str(receipt["receipt_id"]),
            bytes(receipt["outcome_digest"]).hex(), CleanupState.COMPLETE,
            DebtFacts(False, False, (), ()), self.producer_principal,
            self.producer_agent, observed_at)
        digest = debt_proof_digest(record)
        self._issued.add(digest)
        result = executor.execute_internal("debt_proof_record", DebtProofRecordRequest(
            request_key="v28:fixture-proof:" + str(uuid.uuid4()),
            input={"kind": "fixture", "card_id": None, "expected_card_revision": None,
                   "claim_id": None, "expected_claim_epoch": None, "transfer_id": None,
                   "dispatch_id": None, "expected_dispatch_owner_fence": None,
                   "record": record.to_mapping()}).to_mapping(), executor.internal_authority)
        if not result.envelope.ok:
            self._issued.discard(digest)
            raise AssertionError(f"fixture proof ingestion failed: {result.envelope}")
        return record


def enable_scratch_proof_authority(executor, scratch, n1) -> ScratchProofAuthority:
    if scratch is None or n1 is None:
        raise AssertionError("fixture proof authority requires the attested scratch carrier")
    authority = ScratchProofAuthority(scratch, n1)
    executor._proof_authority = authority
    return authority


@contextlib.contextmanager
def n1_harness(scratch, label, script, **options):
    harness = N1Harness(scratch.fixture, scratch.root, label, script, **options)
    try:
        yield harness
    finally:
        harness.close()


@contextlib.contextmanager
def scratch_pg(*, expected_major: int | None = None, install: bool = True):
    """One isolated V24+V28 database and one V28 service login (M1 only)."""
    from v24.s1.setup_db import setup_db

    with clean_environment(), blocked_network(), tempfile.TemporaryDirectory(
            prefix="v28-m1-", dir=ROOT / "prompt-exports" if (ROOT / "prompt-exports").is_dir() else None) as td:
        with setup_db() as fixture:
            assert fixture.loaded_files
            scratch = None
            try:
                admin = psycopg2.connect(fixture.admin_dsn)
                scratch = ScratchPG(fixture, Path(td), fixture.admin_dsn, "", 0)
                try:
                    endpoint = validate_local_dsn(fixture.admin_dsn, parse_dsn(fixture.admin_dsn)["host"])
                    _check_dsn(fixture.admin_dsn, endpoint["host"], int(endpoint["port"]), fixture.name)
                    admin.autocommit = False
                    for role in migrations.GROUP_ROLES:
                        state = _state(admin, role)
                        scratch.group_oids[role] = int(state[0]) if state else 0
                    admin.rollback()
                    bootstrap = migrations.bootstrap_groups(admin)
                    scratch.major = migrations.postgres_major(admin)
                    for role in migrations.GROUP_ROLES:
                        scratch.group_oids[role] = int(_state(admin, role)[0])
                    scratch.created_groups = {
                        role: int(_state(admin, role)[0])
                        for role in bootstrap.created_groups
                    }
                    admin.rollback()
                    # Check again now that bootstrap has been repeated.
                    migrations.bootstrap_groups(admin)
                    scratch.login = f"v28_{fixture.name}_{secrets.token_hex(4)}"
                    with admin:
                        with admin.cursor() as cur:
                            cur.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB "
                                                "NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS").format(
                                sql.Identifier(scratch.login)))
                            cur.execute(sql.SQL("GRANT v28_service TO {}").format(sql.Identifier(scratch.login)))
                        scratch.login_oid = int(_state(admin, scratch.login)[0])
                    admin.rollback()
                    # Passwordless trust on the attested private Unix socket.
                    scratch.service_dsn = parse_dsn(fixture.admin_dsn)
                    scratch.service_dsn["user"] = scratch.login
                    from psycopg2.extensions import make_dsn
                    scratch.service_dsn = make_dsn(**scratch.service_dsn)
                    _check_dsn(scratch.service_dsn, endpoint["host"], int(endpoint["port"]),
                               fixture.name, scratch.login)
                    if install:
                        # Deployment migration identity is transiently allowed
                        # to SET ROLE owner; repository login loses that path
                        # before the fixture is exposed.
                        with admin:
                            with admin.cursor() as cur:
                                cur.execute(sql.SQL("GRANT v28_owner TO {}").format(
                                    sql.Identifier(scratch.login)))
                        service = psycopg2.connect(scratch.service_dsn)
                        try:
                            migrations.install(service, postgres_major=scratch.major)
                        finally:
                            service.close()
                        with admin:
                            with admin.cursor() as cur:
                                cur.execute(sql.SQL("REVOKE v28_owner FROM {}").format(
                                    sql.Identifier(scratch.login)))
                        migrations.verify_login_allowlist(
                            admin, {scratch.login: ("v28_service",)}, service_login=scratch.login)
                        admin.rollback()
                        if expected_major is not None and expected_major != scratch.major:
                            raise AssertionError("scratch PostgreSQL major differs from expected baseline")
                        scratch.assert_role_state()
                finally:
                    admin.close()
                yield scratch
            except BaseException as exc:
                if scratch is not None:
                    try:
                        scratch.close()
                    except Exception as cleanup_error:
                        exc.add_note(f"V28 scratch cleanup failed: {cleanup_error!r}")
                else:
                    fixture.cleanup()
                raise
            finally:
                if scratch is not None:
                    scratch.close()
