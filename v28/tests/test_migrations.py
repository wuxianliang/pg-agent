#!/usr/bin/env python3
"""Standalone M1 PostgreSQL migration, drift, ACL, and rollback gate."""
from __future__ import annotations

import contextlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import psycopg2
from psycopg2 import sql
from psycopg2.extensions import TRANSACTION_STATUS_IDLE
from v24.s1.setup_db import server_helper_scope, setup_db
from v28.storage import migrations as m
from v28.tests.harness import ScratchPG, blocked_network, clean_environment, scratch_pg

CASES = 0
IMMUTABLE_TABLES = (
    "schema_migrations", "artifact_blobs", "spec_revisions", "spec_approvals",
    "decisions", "gate_definitions", "card_required_gates", "card_owned_paths",
    "card_moves", "quota_events", "evidence_refs", "execution_receipts",
    "debt_proof_records", "gate_results", "gate_result_evidence", "export_receipts",
    "events", "command_receipts",
)


def check(condition: bool, message: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(message)


def expect_mismatch(conn, operation, label: str) -> None:
    try:
        operation()
    except m.MigrationMismatch as exc:
        check(exc.code == "migration_mismatch", f"{label}: wrong error code")
    else:
        raise AssertionError(f"{label}: drift accepted")
    finally:
        conn.rollback()
        check(conn.get_transaction_status() == TRANSACTION_STATUS_IDLE,
              f"{label}: failed verification left an open transaction")


def verify(conn, scratch):
    return m.verify_baseline(conn, postgres_major=scratch.major,
                             allowed_login_memberships={scratch.login: ("v28_service",)},
                             service_login=scratch.login)


def owner_sql(conn, statement: str, params=None, *, as_owner: bool = True):
    with conn.cursor() as cur:
        if as_owner:
            cur.execute("SET LOCAL ROLE v28_owner")
            cur.execute("SET LOCAL search_path=pg_catalog,pg_temp")
        cur.execute(statement, params)
    conn.commit()


def drift_vectors(scratch) -> None:
    conn = scratch.connect()
    try:
        first = verify(conn, scratch)
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM v28.schema_migrations")
            check(cur.fetchone()[0] == 1, "marker count")
        conn.rollback()
        report = m.install(conn, postgres_major=scratch.major)
        check(report.status == "current" and report.catalog_sha256 == first.catalog_sha256,
              "repeat migration was not an exact no-op")
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM v28.schema_migrations")
            check(cur.fetchone()[0] == 1, "repeat inserted a marker")
        conn.rollback()
        boot = m.bootstrap_groups(conn, allowed_login_memberships={scratch.login: ("v28_service",)},
                                  service_login=scratch.login)
        check(boot.repeated and not boot.created_groups, "bootstrap repeat was not exact")
        check(verify(conn, scratch).catalog_sha256 == first.catalog_sha256,
              "bootstrap repeat changed catalog")
        conn.rollback()

        with conn.cursor() as cur:
            cur.execute("SELECT pg_get_functiondef('v28.guard_card_identity()'::regprocedure)")
            original_card_guard = cur.fetchone()[0]
        conn.rollback()
        changes = (
            ("extra table", "CREATE TABLE v28.drift_table (id integer)", "DROP TABLE v28.drift_table"),
            ("extra type", "CREATE TYPE v28.drift_type AS ENUM ('x')", "DROP TYPE v28.drift_type"),
            ("extra view", "CREATE VIEW v28.drift_view AS SELECT 1 AS id", "DROP VIEW v28.drift_view"),
            ("extra index", "CREATE INDEX drift_index ON v28.epics(title)", "DROP INDEX v28.drift_index"),
            ("extra function", "CREATE FUNCTION v28.drift_fn() RETURNS int LANGUAGE sql AS 'SELECT 1'",
             "DROP FUNCTION v28.drift_fn()"),
            ("extra trigger", "CREATE FUNCTION v28.drift_trigger_fn() RETURNS trigger LANGUAGE plpgsql AS 'BEGIN RETURN NEW; END'",
             "DROP FUNCTION v28.drift_trigger_fn()"),
            ("FK deferral", "ALTER TABLE v28.cards DROP CONSTRAINT f_v28_card_current_claim",
             "ALTER TABLE v28.cards ADD CONSTRAINT f_v28_card_current_claim FOREIGN KEY (current_claim_id, card_id) REFERENCES v28.development_claims(claim_id, card_id) DEFERRABLE INITIALLY DEFERRED"),
            ("index predicate", "DROP INDEX v28.u_v28_claim_one_live_per_card",
             "CREATE UNIQUE INDEX u_v28_claim_one_live_per_card ON v28.development_claims(card_id) WHERE state IN ('active','quiescing')"),
            ("column definition", "ALTER TABLE v28.epics ALTER COLUMN title DROP NOT NULL",
             "ALTER TABLE v28.epics ALTER COLUMN title SET NOT NULL"),
            ("function security", "ALTER FUNCTION v28.raise_append_only() SECURITY DEFINER",
             "ALTER FUNCTION v28.raise_append_only() SECURITY INVOKER"),
            ("function search path", "ALTER FUNCTION v28.raise_append_only() SET search_path=public",
             "ALTER FUNCTION v28.raise_append_only() SET search_path=pg_catalog,v28"),
            ("function owner", "ALTER FUNCTION v28.raise_append_only() OWNER TO v28_service",
             "ALTER FUNCTION v28.raise_append_only() OWNER TO v28_owner"),
            ("function body", """CREATE OR REPLACE FUNCTION v28.guard_card_identity() RETURNS trigger
                LANGUAGE plpgsql VOLATILE SECURITY INVOKER SET search_path=pg_catalog,v28
                AS $$ BEGIN RETURN NEW; END; $$""", original_card_guard),
            ("disabled trigger", "ALTER TABLE v28.events DISABLE TRIGGER t_v28_events_immutable",
             "ALTER TABLE v28.events ENABLE TRIGGER t_v28_events_immutable"),
            ("column privilege", "GRANT UPDATE (title) ON v28.epics TO v28_service",
             "REVOKE UPDATE (title) ON v28.epics FROM v28_service"),
            ("PUBLIC execute", "GRANT EXECUTE ON FUNCTION v28.raise_append_only() TO PUBLIC",
             "REVOKE EXECUTE ON FUNCTION v28.raise_append_only() FROM PUBLIC"),
            ("direct agent DML", "GRANT SELECT ON v28.cards TO v28_agent",
             "REVOKE SELECT ON v28.cards FROM v28_agent"),
            ("role flags", "ALTER ROLE v28_agent NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS",
             "ALTER ROLE v28_agent NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE INHERIT NOREPLICATION NOBYPASSRLS"),
            ("role edge", "REVOKE v28_agent FROM v28_coordinator", "GRANT v28_agent TO v28_coordinator"),
            ("attempt constraint", "ALTER TABLE v28.dispatch_attempts DROP CONSTRAINT dispatch_attempts_result_code_check",
             "ALTER TABLE v28.dispatch_attempts ADD CONSTRAINT dispatch_attempts_result_code_check CHECK (result_code IN ('observed','not_sent','stale_run_fence','uncertain','reconciled'))"),
        )
        for label, change, restore in changes:
            if label == "extra trigger":
                owner_sql(conn, change)
                owner_sql(conn, "CREATE TRIGGER drift_trigger BEFORE INSERT ON v28.epics FOR EACH STATEMENT EXECUTE FUNCTION v28.drift_trigger_fn()")
            else:
                owner_sql(conn, change, as_owner=label not in {"function owner", "role flags", "role edge"})
            expect_mismatch(conn, lambda: verify(conn, scratch), label)
            if label == "extra trigger":
                owner_sql(conn, "DROP TRIGGER drift_trigger ON v28.epics")
            owner_sql(conn, restore, as_owner=label not in {"function owner", "role flags", "role edge"})
            if label == "function owner":
                owner_sql(conn, "REVOKE ALL ON FUNCTION v28.raise_append_only() FROM PUBLIC")
                owner_sql(conn, "GRANT ALL ON FUNCTION v28.raise_append_only() TO v28_owner")
            check(verify(conn, scratch).catalog_sha256 == first.catalog_sha256,
                  f"{label}: restore did not recover baseline")
            conn.rollback()

        # Extensions are part of the closed projection.
        owner_sql(conn, "CREATE EXTENSION hstore WITH SCHEMA v28")
        expect_mismatch(conn, lambda: verify(conn, scratch), "extra extension")
        owner_sql(conn, "DROP EXTENSION hstore")
        check(verify(conn, scratch).catalog_sha256 == first.catalog_sha256,
              "extension removal did not recover baseline")
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT to_jsonb(s) FROM (SELECT extname, extversion FROM pg_extension WHERE extnamespace='v28'::regnamespace) s")
            check(cur.fetchall() == [], "unexpected extension on fresh fixture")
        conn.rollback()

        # A changed DDL byte is rejected before reading namespace state.
        original = m.schema_bytes
        try:
            m.schema_bytes = lambda: original() + b"\n"
            expect_mismatch(conn, lambda: m.verify_baseline(conn, postgres_major=scratch.major),
                            "changed DDL byte")
        finally:
            m.schema_bytes = original

        # Data and current sequence values are deliberately outside the hash.
        owner_sql(conn, "INSERT INTO v28.epics(epic_id,title,status) VALUES ('00000000-0000-0000-0000-000000000001','fixture','active')")
        owner_sql(conn, "INSERT INTO v28.events(aggregate_type,aggregate_id,seq,event_kind,payload,payload_digest) VALUES ('epic','00000000-0000-0000-0000-000000000001',1,'fixture','{}',decode(repeat('00',32),'hex'))")
        owner_sql(conn, "SELECT nextval('v28.events_event_id_seq')")
        check(verify(conn, scratch).catalog_sha256 == first.catalog_sha256,
              "data or sequence value changed fingerprint")
        conn.rollback()
    finally:
        conn.close()


def marker_vectors(scratch) -> None:
    conn = scratch.connect()
    try:
        owner_sql(conn, "ALTER TABLE v28.schema_migrations DISABLE TRIGGER t_v28_schema_migrations_immutable")
        marker = m.CATALOG_SHA256_BY_PG_MAJOR[scratch.major]
        try:
            owner_sql(conn, "DELETE FROM v28.schema_migrations")
            expect_mismatch(conn, lambda: verify(conn, scratch), "missing marker")
            owner_sql(conn, "INSERT INTO v28.schema_migrations(version,name,ddl_sha256,catalog_sha256) VALUES (1,%s,%s,%s)",
                      (m.SCHEMA_MIGRATION_NAME, m.DDL_SHA256, marker))
            for label, sql, params in (
                ("forged marker", "UPDATE v28.schema_migrations SET ddl_sha256=%s", ("0" * 64,)),
                ("unknown version", "UPDATE v28.schema_migrations SET version=2", None),
                ("unknown name", "UPDATE v28.schema_migrations SET name='unknown'", None),
            ):
                owner_sql(conn, sql, params)
                expect_mismatch(conn, lambda: verify(conn, scratch), label)
                owner_sql(conn, "UPDATE v28.schema_migrations SET version=1,name=%s,ddl_sha256=%s,catalog_sha256=%s",
                          (m.SCHEMA_MIGRATION_NAME, m.DDL_SHA256, marker))
        finally:
            owner_sql(conn, "ALTER TABLE v28.schema_migrations ENABLE TRIGGER t_v28_schema_migrations_immutable")
        check(verify(conn, scratch).catalog_sha256 == marker, "marker restoration")
        conn.rollback()
        expect_mismatch(conn, lambda: m.verify_baseline(conn, postgres_major=scratch.major + 1), "wrong major")
        expect_mismatch(conn, lambda: m.verify_login_allowlist(conn, {scratch.login: ("v28_service", "v24_service")}, service_login=scratch.login),
                        "V24 login membership")
    finally:
        conn.close()


def owner_and_acl_vectors(scratch) -> None:
    conn = scratch.connect()
    try:
        first_columns = {}
        with conn.cursor() as cur:
            for table in IMMUTABLE_TABLES:
                cur.execute("""SELECT a.attname FROM pg_attribute a
                    WHERE a.attrelid=%s::regclass AND a.attnum>0 AND NOT a.attisdropped
                    AND a.attidentity='' ORDER BY a.attnum LIMIT 1""", (f"v28.{table}",))
                first_columns[table] = cur.fetchone()[0]
        conn.rollback()
        for table in IMMUTABLE_TABLES:
            for verb in ("UPDATE", "DELETE", "TRUNCATE"):
                try:
                    with conn.cursor() as cur:
                        cur.execute("SET LOCAL ROLE v28_owner")
                        key = first_columns[table]
                        statement = (f"UPDATE v28.{table} SET {key}={key}" if verb == "UPDATE"
                                     else f"DELETE FROM v28.{table}" if verb == "DELETE"
                                     else f"TRUNCATE v28.{table} CASCADE")
                        cur.execute(statement)
                    conn.commit()
                except psycopg2.Error as exc:
                    conn.rollback()
                    check(exc.pgcode == "23514", f"{table} {verb}: expected 23514, got {exc.pgcode}")
                else:
                    raise AssertionError(f"{table} {verb}: append-only guard absent")
                finally:
                    conn.rollback()
        service = scratch.connect(service=True)
        try:
            with service.cursor() as cur:
                cur.execute("SELECT has_table_privilege(current_user,'v28.cards','SELECT,INSERT,UPDATE')")
                check(cur.fetchone()[0], "service table privileges missing")
                cur.execute("SELECT has_table_privilege('v28_agent','v28.cards','SELECT,INSERT,UPDATE,DELETE')")
                check(not cur.fetchone()[0], "agent has direct DML")
                cur.execute("SELECT has_table_privilege('v28_read','v28.artifact_blobs','SELECT')")
                check(not cur.fetchone()[0], "read role has blob access")
                cur.execute("SAVEPOINT v24_privilege")
                try:
                    cur.execute("SELECT has_table_privilege(current_user,'v24.scopes','SELECT')")
                    check(not cur.fetchone()[0], "service has V24 access")
                except psycopg2.Error as exc:
                    check(exc.pgcode == "42501", "unexpected V24 privilege probe error")
                    cur.execute("ROLLBACK TO SAVEPOINT v24_privilege")
                cur.execute("SELECT has_function_privilege('v28_service','v28.raise_append_only()','EXECUTE')")
                check(not cur.fetchone()[0], "service has public function execute")
            service.rollback()
        finally:
            service.close()
        # Single backslash is rejected directly by both path tables.
        for table, values in (
            ("card_owned_paths", ("00000000-0000-0000-0000-000000000010", "00000000-0000-0000-0000-000000000011", "src\\a", "exact")),
            ("path_claims", ("00000000-0000-0000-0000-000000000011", "src\\a", "00000000-0000-0000-0000-000000000012", "00000000-0000-0000-0000-000000000010", 1, "now()")),
        ):
            # Foreign-key failures are acceptable only after path CHECK rejects;
            # use a savepoint and inspect the constraint name explicitly.
            with conn.cursor() as cur:
                cur.execute("SAVEPOINT path_probe")
                try:
                    cur.execute("SET LOCAL ROLE v28_owner")
                    cur.execute(f"INSERT INTO v28.{table} VALUES ({','.join(['%s'] * len(values))})", values)
                except psycopg2.Error as exc:
                    check(exc.diag.constraint_name is not None and
                          (exc.diag.constraint_name.startswith(table + "_") or
                           exc.diag.constraint_name in {"path_claims_repo_id_normalized_path_check",
                                                        "card_owned_paths_repo_id_normalized_path_check"}),
                          f"{table}: wrong rejection: {exc.diag.constraint_name}")
                    check("backslash" not in str(exc), "unexpected path error")
                else:
                    raise AssertionError(f"{table}: single backslash accepted")
                finally:
                    cur.execute("ROLLBACK TO SAVEPOINT path_probe")
            conn.rollback()
        owner_sql(conn, "INSERT INTO v28.artifact_blobs(artifact_hash,media_type,content,size_bytes) VALUES (decode(repeat('01',32),'hex'),'text/plain',decode('00','hex'),1)")
        # UUID principal columns are part of the live catalog projection.
        with conn.cursor() as cur:
            cur.execute("SELECT attname, format_type(atttypid,atttypmod) FROM pg_attribute WHERE attrelid='v28.evidence_refs'::regclass AND attname='producer_principal'")
            check(cur.fetchone() == ("producer_principal", "uuid"), "principal is not uuid")
        conn.rollback()
    finally:
        conn.close()


def group_cleanup_vector() -> None:
    """Created groups are OID-cleaned; preexisting groups survive teardown."""
    with server_helper_scope():
        with scratch_pg(install=False) as scratch:
            created = dict(scratch.created_groups)
            if created:
                check(tuple(created) == m.GROUP_ROLES,
                      "harness did not record bootstrap-created groups in bootstrap order")
                check(all(created[role] == scratch.group_oids[role]
                          for role in m.GROUP_ROLES), "created group OID was not recorded")
            else:
                check(set(scratch.group_oids) == set(m.GROUP_ROLES) and
                      all(scratch.group_oids.values()),
                      "harness did not record preexisting group OIDs")
            maintenance = scratch.fixture.maintenance_dsn
            database = scratch.name
            login = scratch.login
            preserved = {} if created else dict(scratch.group_oids)
        with contextlib.closing(psycopg2.connect(maintenance)) as conn:
            conn.autocommit = True
            with conn.cursor() as cur:
                cur.execute("SELECT 1 FROM pg_database WHERE datname=%s", (database,))
                check(cur.fetchone() is None, "fixture database remains after group cleanup")
                cur.execute("SELECT oid::bigint FROM pg_roles WHERE rolname=%s", (login,))
                check(cur.fetchone() is None, f"fixture-created login remains: {login}")
                for role in m.GROUP_ROLES:
                    cur.execute("SELECT oid::bigint FROM pg_roles WHERE rolname=%s", (role,))
                    row = cur.fetchone()
                    if role in created:
                        check(row is None, f"fixture-created group remains: {role}")
                    else:
                        check(row is not None and int(row[0]) == preserved[role],
                              f"preexisting group was not preserved: {role}")

        # Build a complete preexisting layout before constructing ScratchPG.
        # Its bootstrap is then a repeat, so close() must preserve every group.
        with setup_db() as fixture:
            admin = psycopg2.connect(fixture.admin_dsn)
            scratch = ScratchPG(fixture, Path(fixture.name), fixture.admin_dsn, "", 0)
            try:
                try:
                    before = {role: scalar_role_oid(admin, role) for role in m.GROUP_ROLES}
                    test_created_layout = not any(before.values())
                    admin.rollback()
                    m.bootstrap_groups(admin)
                    scratch.major = m.postgres_major(admin)
                    for role in m.GROUP_ROLES:
                        scratch.group_oids[role] = int(
                            scalar_role_oid(admin, role))
                    admin.rollback()
                finally:
                    admin.close()
                check(scratch.created_groups == {}, "repeat bootstrap claimed preexisting groups")
                scratch.close()
            except BaseException as exc:
                try:
                    scratch.close()
                except Exception as cleanup_error:
                    exc.add_note(f"preexisting-group cleanup failed: {cleanup_error!r}")
                raise
        maintenance = fixture.maintenance_dsn
        with contextlib.closing(psycopg2.connect(maintenance)) as conn:
            conn.autocommit = True
            try:
                for role, oid in scratch.group_oids.items():
                    check(scalar_role_oid(conn, role) == oid,
                          f"preexisting group was not preserved: {role}")
            finally:
                # Remove only a layout this test created itself.  A layout that
                # predated the test remains untouched, just as in production.
                if test_created_layout:
                    with conn.cursor() as cur:
                        for role in reversed(m.GROUP_ROLES):
                            cur.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
                    for role in m.GROUP_ROLES:
                        check(scalar_role_oid(conn, role) is None,
                              f"test-created preexisting group remains: {role}")


def scalar_role_oid(conn, role: str) -> int | None:
    with conn.cursor() as cur:
        cur.execute("SELECT oid::bigint FROM pg_catalog.pg_roles WHERE rolname=%s", (role,))
        row = cur.fetchone()
    return None if row is None else int(row[0])


def rollback_vector() -> None:
    class FailingCursor:
        def __init__(self, inner): self.inner = inner
        def __enter__(self): self.inner.__enter__(); return self
        def __exit__(self, *args): return self.inner.__exit__(*args)
        @property
        def description(self): return self.inner.description
        def execute(self, query, params=None):
            if "INSERT INTO v28.schema_migrations" in query:
                raise RuntimeError("injected before marker insert")
            return self.inner.execute(query, params)
        def fetchone(self): return self.inner.fetchone()
        def fetchall(self): return self.inner.fetchall()

    class FailingConnection:
        def __init__(self, inner): self.inner = inner; self.autocommit = False
        def cursor(self): return FailingCursor(self.inner.cursor())
        def commit(self): return self.inner.commit()
        def rollback(self): return self.inner.rollback()
        def get_transaction_status(self): return self.inner.get_transaction_status()

    with scratch_pg(install=False) as scratch:
        conn = FailingConnection(scratch.connect())
        try:
            try:
                m.install(conn, postgres_major=scratch.major)
            except RuntimeError as exc:
                check("injected before marker insert" in str(exc), "unexpected injected failure")
            else:
                raise AssertionError("injected marker failure committed")
            probe = scratch.connect()
            try:
                with probe.cursor() as cur:
                    cur.execute("SELECT 1 FROM pg_namespace WHERE nspname='v28'")
                    check(cur.fetchone() is None, "partial DDL survived rollback")
                probe.rollback()
            finally:
                probe.close()
        finally:
            conn.rollback()


def main() -> int:
    # V24 serializes fixture setup cluster-wide; never nest two live fixtures.
    group_cleanup_vector()
    rollback_vector()
    with server_helper_scope(), scratch_pg() as first:
        drift_vectors(first)
        marker_vectors(first)
        owner_and_acl_vectors(first)
    # A second independently OID-assigned fresh fixture has the same hash.
    with server_helper_scope(), scratch_pg() as second:
        c = second.connect()
        try:
            check(verify(c, second).catalog_sha256 == m.CATALOG_SHA256_BY_PG_MAJOR[second.major],
                  "fresh fixture OIDs changed fingerprint")
            c.rollback()
        finally:
            c.close()
    print(f"[passed] V28 M1 migrations/drift/ACL/rollback; cases={CASES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
