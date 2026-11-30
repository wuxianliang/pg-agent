"""C1 gate: migration replay, immutable guards, lease protocol and views."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import psycopg2  # noqa: E402

from cogcode.domain.canonical import canonical_json, content_hash  # noqa: E402
from cogcode.storage.db import (  # noqa: E402
    advisory_lock,
    jsonb,
    parse_jsonb,
    set_local,
    transaction,
)
from cogcode.storage.migrations import load_migrations  # noqa: E402
from tests.support.check import case, check, equal, main  # noqa: E402
from tests.support.pg import MIGRATIONS_DIR, fresh_database  # noqa: E402

# The four storage migrations owned by this gate.  Other workstreams may add
# later migration files to the same directory; the fixture applies them but
# this gate only requires the storage versions to be recorded.
MIGRATION_VERSIONS = (
    "0001_identity_cognition.sql",
    "0002_design_skeleton.sql",
    "0003_snapshot_analysis.sql",
    "0004_verification_alignment_audit.sql",
)

REQUIRED_TABLES = {
    "actors",
    "alignment_plans",
    "analysis_files",
    "analysis_runs",
    "code_edges",
    "code_entities",
    "code_snapshots",
    "cognition_bindings",
    "cognition_candidates",
    "cognition_edges",
    "cognition_nodes",
    "cognition_revisions",
    "command_requests",
    "contract_bindings",
    "contract_results",
    "decisions",
    "design_candidates",
    "design_revisions",
    "design_sections",
    "events",
    "evidence_nodes",
    "intakes",
    "maps",
    "projects",
    "published_alignments",
    "raw_artifacts",
    "review_reports",
    "schema_migrations",
    "skeleton_revisions",
    "skeleton_symbols",
    "skeleton_trace",
    "snapshot_designs",
    "snapshot_files",
    "snapshot_skeletons",
    "source_blobs",
    "structural_checks",
    "verification_case_contracts",
    "verification_cases",
    "verification_runs",
    "workspace_builds",
}

PROJECT_ID = str(uuid.uuid4())
ACTOR_ID = str(uuid.uuid4())
REVISION_ID = str(uuid.uuid4())
REVISION_CONTENT = {
    "schema_version": 1,
    "map_key": "gate",
    "nodes": ["alpha", "beta"],
}
REVISION_HASH = content_hash(REVISION_CONTENT)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _execute(conn, statement: str, params: tuple = ()) -> None:
    with transaction(conn):
        with conn.cursor() as cur:
            cur.execute(statement, params)


def _sqlstate(conn, statement: str, params: tuple = ()) -> str | None:
    """Run a statement, discard its effect, and return SQLSTATE on failure."""
    try:
        with conn.cursor() as cur:
            cur.execute(statement, params)
    except psycopg2.Error as exc:
        conn.rollback()
        return exc.pgcode
    else:
        conn.rollback()
        return None


def _rows(conn, statement: str, params: tuple = ()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(statement, params)
        rows = [dict(row) for row in cur.fetchall()]
    conn.commit()
    return rows


def _scalar(conn, statement: str, params: tuple = ()):
    rows = _rows(conn, statement, params)
    equal(len(rows), 1, "scalar query row count")
    return next(iter(rows[0].values()))


def _seed(conn) -> None:
    _execute(
        conn,
        "INSERT INTO cogcode.projects (project_id, name) VALUES (%s, %s)",
        (PROJECT_ID, "gate-project"),
    )
    _execute(
        conn,
        "INSERT INTO cogcode.actors (actor_id, kind, display) VALUES (%s, %s, %s)",
        (ACTOR_ID, "human", "gate-actor"),
    )
    _execute(
        conn,
        """
        INSERT INTO cogcode.cognition_revisions
            (revision_id, project_id, revision_no, content_hash, content, status)
        VALUES (%s, %s, 1, %s, %s, 'draft')
        """,
        (REVISION_ID, PROJECT_ID, REVISION_HASH, jsonb(REVISION_CONTENT)),
    )
    for concept, title in (("alpha", "Alpha"), ("beta", "Beta")):
        _execute(
            conn,
            """
            INSERT INTO cogcode.cognition_nodes
                (revision_id, concept_key, kind, title, responsibility,
                 provenance, node_hash, status)
            VALUES (%s, %s, 'domain_rule', %s, 'gate fixture',
                    'human_authored', %s, 'active')
            """,
            (
                REVISION_ID,
                concept,
                title,
                content_hash({"concept": concept}),
            ),
        )


def _insert_snapshot(conn, *, snapshot_hash: str | None = None,
                     cognition_revision_id: str | None = None) -> str:
    snapshot_id = str(uuid.uuid4())
    _execute(
        conn,
        """
        INSERT INTO cogcode.code_snapshots
            (snapshot_id, project_id, snapshot_hash, cognition_revision_id)
        VALUES (%s, %s, %s, %s)
        """,
        (
            snapshot_id,
            PROJECT_ID,
            snapshot_hash or content_hash({"snapshot": snapshot_id}),
            cognition_revision_id,
        ),
    )
    return snapshot_id


# ---------------------------------------------------------------------------
# Cases
# ---------------------------------------------------------------------------

def test_required_tables(db) -> None:
    rows = _rows(
        db["conn"],
        """
        SELECT table_name
          FROM information_schema.tables
         WHERE table_schema = 'cogcode' AND table_type = 'BASE TABLE'
        """,
    )
    actual = {row["table_name"] for row in rows}
    equal(REQUIRED_TABLES - actual, set(), "required cogcode tables missing")


def test_migration_ledger(db) -> None:
    # Another workstream may add later migrations to the same directory; the
    # four storage migrations must always be applied and recorded.
    for version in MIGRATION_VERSIONS:
        check(version in db["migrations"], f"fixture did not apply {version}")
    rows = _rows(
        db["conn"],
        "SELECT version FROM cogcode.schema_migrations ORDER BY version",
    )
    recorded = [row["version"] for row in rows]
    for version in MIGRATION_VERSIONS:
        check(version in recorded, f"ledger missing {version}")
    equal(recorded, sorted(recorded), "ledger must be sorted by version")


def test_migration_replay_is_noop(db) -> None:
    applied = load_migrations(db["conn"], MIGRATIONS_DIR)
    equal(applied, (), "second load_migrations must apply nothing")
    check(
        int(_scalar(db["conn"],
                     "SELECT count(*) FROM cogcode.schema_migrations"))
        >= len(MIGRATION_VERSIONS),
        "ledger must retain every applied migration",
    )


def test_connection_helpers(db) -> None:
    conn = db["conn"]
    payload = {"b": [1, 2.5, None], "a": "é"}
    with transaction(conn):
        set_local(conn, "cogcode.gate_flag", "on")
        advisory_lock(conn, "cogcode:gate:helpers")
        with conn.cursor() as cur:
            cur.execute("SELECT current_setting(%s) AS value",
                        ("cogcode.gate_flag",))
            equal(cur.fetchone()["value"], "on", "set_local is transaction-local")
            cur.execute("SELECT %s::jsonb AS document", (jsonb(payload),))
            equal(cur.fetchone()["document"], payload, "canonical jsonb round-trip")
    equal(parse_jsonb(canonical_json(payload)), payload, "parse_jsonb text")
    equal(parse_jsonb(jsonb(payload)), payload, "parse_jsonb adapter")


def test_gnomon_tracked_round_trip(db) -> None:
    conn = db["conn"]
    extensions = {
        row["extname"]
        for row in _rows(conn, "SELECT extname FROM pg_extension")
    }
    for name in ("gnomon", "gnomon_c"):
        check(name in extensions, f"missing extension {name}")
    _execute(conn, "CREATE SCHEMA IF NOT EXISTS spec")
    # spec.source_files is created and tracked by migration 0005; use a
    # separate probe table so the tracked source table stays reserved.
    _execute(
        conn,
        "CREATE TABLE spec.gnomon_probe (path text PRIMARY KEY, "
        "blob_sha256 text NOT NULL)",
    )
    _execute(conn, "SELECT gnomon.track('spec.gnomon_probe')")
    _execute(
        conn,
        "INSERT INTO spec.gnomon_probe (path, blob_sha256) VALUES ('src/app.py', %s)",
        ("a" * 64,),
    )
    _execute(
        conn,
        "UPDATE spec.gnomon_probe SET blob_sha256 = %s WHERE path = 'src/app.py'",
        ("b" * 64,),
    )
    equal(
        _scalar(
            conn,
            "SELECT blob_sha256 FROM spec.gnomon_probe WHERE path = 'src/app.py'",
        ),
        "b" * 64,
        "gnomon tracked table round-trip",
    )


def test_events_append_only(db) -> None:
    conn = db["conn"]
    event_id = str(uuid.uuid4())
    _execute(
        conn,
        """
        INSERT INTO cogcode.events
            (event_id, project_id, event_type, actor_id, payload)
        VALUES (%s, %s, 'gate.event', %s, %s)
        """,
        (event_id, PROJECT_ID, ACTOR_ID, jsonb({"ok": True})),
    )
    equal(
        _sqlstate(
            conn,
            "UPDATE cogcode.events SET payload = %s WHERE event_id = %s",
            (jsonb({"tampered": True}), event_id),
        ),
        "45000",
        "events UPDATE must be rejected",
    )
    equal(
        _sqlstate(conn, "DELETE FROM cogcode.events WHERE event_id = %s",
                  (event_id,)),
        "45000",
        "events DELETE must be rejected",
    )
    equal(
        int(_scalar(conn, "SELECT count(*) FROM cogcode.events WHERE event_id = %s",
                    (event_id,))),
        1,
    )


def test_revision_tables_reject_mutation(db) -> None:
    conn = db["conn"]
    for statement, params in (
        ("UPDATE cogcode.cognition_revisions SET content = content "
         "WHERE revision_id = %s", (REVISION_ID,)),
        ("UPDATE cogcode.cognition_revisions SET status = 'approved' "
         "WHERE revision_id = %s", (REVISION_ID,)),
        ("DELETE FROM cogcode.cognition_revisions WHERE revision_id = %s",
         (REVISION_ID,)),
        ("UPDATE cogcode.cognition_nodes SET title = title "
         "WHERE revision_id = %s", (REVISION_ID,)),
        ("DELETE FROM cogcode.cognition_nodes WHERE revision_id = %s",
         (REVISION_ID,)),
    ):
        equal(_sqlstate(conn, statement, params), "45000",
              f"immutable statement {statement!r}")
    equal(
        int(_scalar(conn, "SELECT count(*) FROM cogcode.cognition_revisions")), 1
    )
    equal(int(_scalar(conn, "SELECT count(*) FROM cogcode.cognition_nodes")), 2)
    # Statement-level TRUNCATE guard on a table with no inbound foreign key.
    equal(
        _sqlstate(conn, "TRUNCATE cogcode.code_entities"),
        "45000",
        "append-only TRUNCATE guard",
    )


def test_foreign_keys_and_unique_constraints(db) -> None:
    conn = db["conn"]
    equal(
        _sqlstate(
            conn,
            """
            INSERT INTO cogcode.cognition_revisions
                (revision_id, project_id, revision_no, content_hash, content)
            VALUES (%s, %s, 4, %s, %s)
            """,
            (str(uuid.uuid4()), str(uuid.uuid4()), "f" * 64, jsonb({})),
        ),
        "23503",
        "unknown project must violate the FK",
    )
    equal(
        _sqlstate(
            conn,
            """
            INSERT INTO cogcode.cognition_revisions
                (revision_id, project_id, revision_no, content_hash, content)
            VALUES (%s, %s, 3, %s, %s)
            """,
            (str(uuid.uuid4()), PROJECT_ID, REVISION_HASH, jsonb({"other": True})),
        ),
        "23505",
        "duplicate content_hash must be unique",
    )
    map_id = str(uuid.uuid4())
    _execute(
        conn,
        "INSERT INTO cogcode.maps (map_id, project_id, map_key) VALUES (%s, %s, 'gate')",
        (map_id, PROJECT_ID),
    )
    equal(
        _sqlstate(
            conn,
            "INSERT INTO cogcode.maps (map_id, project_id, map_key) "
            "VALUES (%s, %s, 'gate')",
            (str(uuid.uuid4()), PROJECT_ID),
        ),
        "23505",
        "duplicate (project_id, map_key) must be unique",
    )


def test_analysis_run_lease_protocol(db) -> None:
    conn = db["conn"]
    snapshot_id = _insert_snapshot(conn)
    run_id = str(uuid.uuid4())
    _execute(
        conn,
        """
        INSERT INTO cogcode.analysis_runs
            (analysis_run_id, snapshot_id, snapshot_hash, run_key, config_hash, status)
        VALUES (%s, %s, %s, %s, %s, 'running')
        """,
        (
            run_id,
            snapshot_id,
            content_hash({"snapshot": snapshot_id}),
            content_hash({"run": run_id}),
            "c" * 64,
        ),
    )
    _execute(
        conn,
        """
        UPDATE cogcode.analysis_runs
           SET lease_owner = 'worker-1', lease_token = 'token-1', attempt = 1,
               expires_at = now() + interval '60 seconds'
         WHERE analysis_run_id = %s
        """,
        (run_id,),
    )
    row = _rows(
        conn,
        "SELECT status, lease_owner, lease_token, attempt "
        "FROM cogcode.analysis_runs WHERE analysis_run_id = %s",
        (run_id,),
    )[0]
    equal(row["status"], "running")
    equal(row["lease_owner"], "worker-1")
    equal(row["attempt"], 1)

    # Moving the run off its snapshot coordinate is never a lease change.
    equal(
        _sqlstate(
            conn,
            "UPDATE cogcode.analysis_runs SET snapshot_hash = %s "
            "WHERE analysis_run_id = %s",
            ("d" * 64, run_id),
        ),
        "45000",
        "analysis_runs non-lease column update must be rejected",
    )
    _execute(
        conn,
        "UPDATE cogcode.analysis_runs SET status = 'succeeded', bundle_sha256 = %s "
        "WHERE analysis_run_id = %s",
        ("b" * 64, run_id),
    )
    equal(
        _sqlstate(
            conn,
            "UPDATE cogcode.analysis_runs SET lease_owner = 'worker-2' "
            "WHERE analysis_run_id = %s",
            (run_id,),
        ),
        "45000",
        "analysis_runs update after success must be rejected",
    )
    equal(
        _sqlstate(conn, "DELETE FROM cogcode.analysis_runs WHERE analysis_run_id = %s",
                  (run_id,)),
        "45000",
        "analysis_runs delete must be rejected",
    )

    failed_run = str(uuid.uuid4())
    _execute(
        conn,
        """
        INSERT INTO cogcode.analysis_runs
            (analysis_run_id, snapshot_id, snapshot_hash, run_key, config_hash, status)
        VALUES (%s, %s, %s, %s, %s, 'running')
        """,
        (
            failed_run,
            snapshot_id,
            content_hash({"snapshot": snapshot_id}),
            content_hash({"run": failed_run}),
            "c" * 64,
        ),
    )
    _execute(
        conn,
        "UPDATE cogcode.analysis_runs SET status = 'failed' "
        "WHERE analysis_run_id = %s",
        (failed_run,),
    )
    equal(
        _sqlstate(
            conn,
            "UPDATE cogcode.analysis_runs SET attempt = attempt + 1 "
            "WHERE analysis_run_id = %s",
            (failed_run,),
        ),
        "45000",
        "analysis_runs update after failure must be rejected",
    )


def test_verification_run_lease_protocol(db) -> None:
    conn = db["conn"]
    snapshot_id = _insert_snapshot(conn)
    run_id = str(uuid.uuid4())
    _execute(
        conn,
        """
        INSERT INTO cogcode.verification_runs
            (verification_run_id, snapshot_id, snapshot_hash, run_key,
             config_hash, status)
        VALUES (%s, %s, %s, %s, %s, 'running')
        """,
        (
            run_id,
            snapshot_id,
            content_hash({"snapshot": snapshot_id}),
            content_hash({"verification": run_id}),
            "e" * 64,
        ),
    )
    _execute(
        conn,
        "UPDATE cogcode.verification_runs SET lease_owner = 'worker-1', "
        "lease_token = 'token-1', attempt = 1 WHERE verification_run_id = %s",
        (run_id,),
    )
    _execute(
        conn,
        "UPDATE cogcode.verification_runs SET status = 'passed', exit_code = 0, "
        "bundle_sha256 = %s WHERE verification_run_id = %s",
        ("f" * 64, run_id),
    )
    equal(
        _sqlstate(
            conn,
            "UPDATE cogcode.verification_runs SET lease_owner = 'worker-2' "
            "WHERE verification_run_id = %s",
            (run_id,),
        ),
        "45000",
        "verification_runs update after a terminal status must be rejected",
    )
    equal(
        _sqlstate(
            conn,
            "DELETE FROM cogcode.verification_runs WHERE verification_run_id = %s",
            (run_id,),
        ),
        "45000",
        "verification_runs delete must be rejected",
    )


def test_code_snapshot_publish_transition(db) -> None:
    conn = db["conn"]
    snapshot_id = _insert_snapshot(conn)
    for statement, params, reason in (
        (
            "UPDATE cogcode.code_snapshots SET snapshot_hash = %s "
            "WHERE snapshot_id = %s",
            ("1" * 64, snapshot_id),
            "snapshot hash update",
        ),
        (
            "UPDATE cogcode.code_snapshots SET publish_status = 'candidate' "
            "WHERE snapshot_id = %s",
            (snapshot_id,),
            "non-transition status update",
        ),
        (
            "UPDATE cogcode.code_snapshots SET publish_status = 'published', "
            "external = %s WHERE snapshot_id = %s",
            (jsonb({"x": 1}), snapshot_id),
            "publish mixed with another column",
        ),
    ):
        equal(_sqlstate(conn, statement, params), "45000", reason)

    _execute(
        conn,
        "UPDATE cogcode.code_snapshots SET publish_status = 'published' "
        "WHERE snapshot_id = %s",
        (snapshot_id,),
    )
    equal(
        _scalar(
            conn,
            "SELECT publish_status FROM cogcode.code_snapshots WHERE snapshot_id = %s",
            (snapshot_id,),
        ),
        "published",
    )
    equal(
        _sqlstate(
            conn,
            "UPDATE cogcode.code_snapshots SET publish_status = 'published' "
            "WHERE snapshot_id = %s",
            (snapshot_id,),
        ),
        "45000",
        "second publication must be rejected",
    )
    equal(
        _sqlstate(conn, "DELETE FROM cogcode.code_snapshots WHERE snapshot_id = %s",
                  (snapshot_id,)),
        "45000",
        "code_snapshots delete must be rejected",
    )


def test_views_and_table_functions(db) -> None:
    conn = db["conn"]
    view_rows = _rows(
        conn,
        "SELECT table_name FROM information_schema.views "
        "WHERE table_schema = 'cogcode'",
    )
    views = {row["table_name"] for row in view_rows}
    for name in ("v_traceability", "v_whole_index"):
        check(name in views, f"missing view {name}")

    routine_rows = _rows(
        conn,
        "SELECT routine_name FROM information_schema.routines "
        "WHERE routine_schema = 'cogcode'",
    )
    routines = {row["routine_name"] for row in routine_rows}
    for name in ("cognition_overview", "trace_concept", "list_contains"):
        check(name in routines, f"missing function {name}")

    overview = _rows(
        conn,
        "SELECT concept_key, kind, title, responsibility, provenance "
        "FROM cogcode.cognition_overview(%s)",
        (REVISION_ID,),
    )
    equal([row["concept_key"] for row in overview], ["alpha", "beta"])
    equal(overview[0]["provenance"], "human_authored")

    equal(
        int(_scalar(
            conn,
            "SELECT count(*) FROM cogcode.v_whole_index WHERE revision_id = %s",
            (REVISION_ID,),
        )),
        2,
    )
    equal(
        _scalar(
            conn,
            "SELECT cogcode.list_contains(array[%s]::uuid[], %s)",
            (REVISION_ID, REVISION_ID),
        ),
        True,
    )
    equal(
        _scalar(
            conn,
            "SELECT cogcode.list_contains(array[%s]::uuid[], %s)",
            (REVISION_ID, str(uuid.uuid4())),
        ),
        False,
    )

    # A snapshot whose cognition coordinate is the inserted revision makes the
    # trace view exercise its left joins and the list_contains() filters.
    snapshot_id = _insert_snapshot(conn, cognition_revision_id=REVISION_ID)
    trace = _rows(
        conn,
        "SELECT concept_key, trace_status FROM cogcode.v_traceability "
        "WHERE snapshot_id = %s ORDER BY concept_key",
        (snapshot_id,),
    )
    equal(
        [(row["concept_key"], row["trace_status"]) for row in trace],
        [("alpha", "missing_skeleton"), ("beta", "missing_skeleton")],
    )

    macro_rows = _rows(
        conn,
        "SELECT concept_key, trace_status FROM cogcode.trace_concept(%s, %s)",
        (REVISION_ID, "alpha"),
    )
    equal(len(macro_rows), 1)
    equal(macro_rows[0]["trace_status"], "missing_skeleton")


def run_cases(db) -> None:
    conn = db["conn"]
    cases = (
        ("required tables", test_required_tables),
        ("migration ledger", test_migration_ledger),
        ("migration replay is a no-op", test_migration_replay_is_noop),
        ("connection helpers", test_connection_helpers),
        ("gnomon tracked table round-trip", test_gnomon_tracked_round_trip),
        ("events append-only", test_events_append_only),
        ("revision tables reject mutation", test_revision_tables_reject_mutation),
        ("foreign keys and unique constraints", test_foreign_keys_and_unique_constraints),
        ("analysis run lease protocol", test_analysis_run_lease_protocol),
        ("verification run lease protocol", test_verification_run_lease_protocol),
        ("code snapshot publish transition", test_code_snapshot_publish_transition),
        ("views and table functions", test_views_and_table_functions),
    )
    for name, fn in cases:
        conn.rollback()
        case(name, lambda fn=fn: fn(db))


with fresh_database() as database:
    try:
        _seed(database["conn"])
    except Exception:
        database["conn"].rollback()
        raise
    run_cases(database)

main("test_migrations")
