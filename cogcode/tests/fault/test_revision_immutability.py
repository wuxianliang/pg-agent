"""C1 fault gate: immutable revisions reject UPDATE/DELETE, appends still work."""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import psycopg2  # noqa: E402

from cogcode.domain.canonical import content_hash  # noqa: E402
from cogcode.domain.errors import CogcodeError, ErrorCode  # noqa: E402
from cogcode.storage.db import jsonb, transaction  # noqa: E402
from cogcode.storage.repository import ImmutableRevisions  # noqa: E402
from tests.support.check import case, check, equal, main, raises  # noqa: E402
from tests.support.pg import fresh_database  # noqa: E402

PROJECT_ID = str(uuid.uuid4())
ACTOR_ID = str(uuid.uuid4())
MAP_ID = str(uuid.uuid4())

CANDIDATE_CONTENT = {
    "schema_version": 1,
    "origin": "greenfield",
    "map_key": "immutability",
    "nodes": [],
}
REVISION_CONTENT = {
    "schema_version": 1,
    "map_key": "immutability",
    "revision": "one",
    "nodes": [{"concept_key": "alpha", "kind": "domain_rule"}],
}
SECOND_REVISION_CONTENT = {
    "schema_version": 1,
    "map_key": "immutability",
    "revision": "two",
    "nodes": [{"concept_key": "alpha", "kind": "domain_rule"}],
}


def _execute(conn, statement: str, params: tuple = ()) -> None:
    with transaction(conn):
        with conn.cursor() as cur:
            cur.execute(statement, params)


def _rows(conn, statement: str, params: tuple = ()) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute(statement, params)
        rows = [dict(row) for row in cur.fetchall()]
    conn.commit()
    return rows


def _scalar(conn, statement: str, params: tuple = ()):
    return next(iter(_rows(conn, statement, params)[0].values()))


def _sqlstate(conn, statement: str, params: tuple = ()) -> str | None:
    try:
        with conn.cursor() as cur:
            cur.execute(statement, params)
    except psycopg2.Error as exc:
        conn.rollback()
        return exc.pgcode
    else:
        conn.rollback()
        return None


def _seed(conn) -> None:
    _execute(
        conn,
        "INSERT INTO cogcode.projects (project_id, name) VALUES (%s, %s)",
        (PROJECT_ID, "immutability"),
    )
    _execute(
        conn,
        "INSERT INTO cogcode.actors (actor_id, kind, display) VALUES (%s, %s, %s)",
        (ACTOR_ID, "human", "immutability-reviewer"),
    )


def _append_first_revision(conn) -> tuple[str, str, str]:
    candidate_id = ImmutableRevisions.insert_candidate(
        conn,
        project_id=PROJECT_ID,
        content=CANDIDATE_CONTENT,
        author_actor_id=ACTOR_ID,
        author_context_id="author-context",
    )
    review_id = ImmutableRevisions.insert_review(
        conn,
        candidate_id=candidate_id,
        candidate_hash=content_hash(CANDIDATE_CONTENT),
        reviewer_context_id="reviewer-context",
        persona_hash="p" * 64,
        prompt_hash="q" * 64,
        input_hash=content_hash({"input": 1}),
        output_hash=content_hash({"output": 1}),
        decision="PROPOSE_FIX",
        findings=[{"category": "CONTEST", "message": "needs a decision"}],
    )
    revision_id = ImmutableRevisions.insert_revision(
        conn,
        project_id=PROJECT_ID,
        revision_no=1,
        content=REVISION_CONTENT,
        candidate_id=candidate_id,
        review_report_id=review_id,
    )
    return candidate_id, review_id, revision_id


def test_append_and_approve_staged_revision(db) -> None:
    conn = db["conn"]
    candidate_id, review_id, revision_id = _append_first_revision(conn)
    check(candidate_id and review_id and revision_id)

    stored = _rows(
        conn,
        "SELECT revision_no, content_hash, content, status, candidate_id, "
        "review_report_id FROM cogcode.cognition_revisions WHERE revision_id = %s",
        (revision_id,),
    )[0]
    equal(stored["revision_no"], 1)
    equal(stored["content_hash"], content_hash(REVISION_CONTENT))
    equal(stored["content"], REVISION_CONTENT)
    equal(stored["status"], "draft")
    equal(stored["candidate_id"], candidate_id)
    equal(stored["review_report_id"], review_id)

    approved = ImmutableRevisions.approve_staged_revision(
        conn, revision_id, content_hash(REVISION_CONTENT)
    )
    equal(approved["revision_id"], revision_id)
    equal(approved["status"], "draft")
    equal(approved["content_hash"], content_hash(REVISION_CONTENT))

    conflict = raises(
        CogcodeError,
        lambda: ImmutableRevisions.approve_staged_revision(
            conn, revision_id, "0" * 64
        ),
        "content hash mismatch must stop publication",
    )
    equal(conflict.code, ErrorCode.STATE_CONFLICT)

    missing = raises(
        CogcodeError,
        lambda: ImmutableRevisions.approve_staged_revision(
            conn, str(uuid.uuid4()), content_hash(REVISION_CONTENT)
        ),
    )
    equal(missing.code, ErrorCode.NOT_FOUND)


def test_revision_rejects_update_and_delete(db) -> None:
    conn = db["conn"]
    revision_id = str(_scalar(
        conn,
        "SELECT revision_id FROM cogcode.cognition_revisions ORDER BY revision_no LIMIT 1",
    ))
    for statement, params, reason in (
        (
            "UPDATE cogcode.cognition_revisions SET content = %s "
            "WHERE revision_id = %s",
            (jsonb({"tampered": True}), revision_id),
            "content update",
        ),
        (
            "UPDATE cogcode.cognition_revisions SET content_hash = %s "
            "WHERE revision_id = %s",
            ("9" * 64, revision_id),
            "hash update",
        ),
        (
            "UPDATE cogcode.cognition_revisions SET status = 'approved' "
            "WHERE revision_id = %s",
            (revision_id,),
            "status update",
        ),
        (
            "DELETE FROM cogcode.cognition_revisions WHERE revision_id = %s",
            (revision_id,),
            "delete",
        ),
    ):
        equal(_sqlstate(conn, statement, params), "45000", reason)

    equal(
        _scalar(
            conn,
            "SELECT status FROM cogcode.cognition_revisions WHERE revision_id = %s",
            (revision_id,),
        ),
        "draft",
        "rejected update must not change status",
    )
    equal(
        int(_scalar(conn, "SELECT count(*) FROM cogcode.cognition_revisions")), 1
    )


def test_candidate_and_review_are_immutable(db) -> None:
    conn = db["conn"]
    row = _rows(
        conn,
        "SELECT candidate_id, review_report_id FROM cogcode.cognition_revisions "
        "ORDER BY revision_no LIMIT 1",
    )[0]
    candidate_id, review_id = row["candidate_id"], row["review_report_id"]
    decision_id = str(uuid.uuid4())
    _execute(
        conn,
        """
        INSERT INTO cogcode.decisions
            (decision_record_id, actor_id, subject_hash, decision, rationale)
        VALUES (%s, %s, %s, 'approve', 'gate fixture')
        """,
        (decision_id, ACTOR_ID, content_hash(CANDIDATE_CONTENT)),
    )
    for statement, params, reason in (
        (
            "UPDATE cogcode.cognition_candidates SET status = 'approved' "
            "WHERE candidate_id = %s",
            (candidate_id,),
            "candidate status update",
        ),
        (
            "DELETE FROM cogcode.cognition_candidates WHERE candidate_id = %s",
            (candidate_id,),
            "candidate delete",
        ),
        (
            "UPDATE cogcode.review_reports SET decision = 'DECLINE' "
            "WHERE report_id = %s",
            (review_id,),
            "review decision update",
        ),
        (
            "DELETE FROM cogcode.review_reports WHERE report_id = %s",
            (review_id,),
            "review delete",
        ),
        (
            "UPDATE cogcode.decisions SET rationale = 'tampered' "
            "WHERE decision_record_id = %s",
            (decision_id,),
            "decision update",
        ),
        (
            "DELETE FROM cogcode.decisions WHERE decision_record_id = %s",
            (decision_id,),
            "decision delete",
        ),
    ):
        equal(_sqlstate(conn, statement, params), "45000", reason)


def test_append_second_revision_and_move_pointer(db) -> None:
    conn = db["conn"]
    first = str(_scalar(
        conn,
        "SELECT revision_id FROM cogcode.cognition_revisions ORDER BY revision_no LIMIT 1",
    ))
    _execute(
        conn,
        "INSERT INTO cogcode.maps (map_id, project_id, map_key, current_revision_id) "
        "VALUES (%s, %s, 'immutability', %s)",
        (MAP_ID, PROJECT_ID, first),
    )
    equal(
        ImmutableRevisions.get_current_revision(conn, MAP_ID)["revision_id"],
        first,
    )

    second = ImmutableRevisions.insert_revision(
        conn,
        project_id=PROJECT_ID,
        revision_no=2,
        content=SECOND_REVISION_CONTENT,
    )
    check(second != first)
    equal(
        int(_scalar(conn, "SELECT count(*) FROM cogcode.cognition_revisions")), 2
    )
    equal(
        _scalar(
            conn,
            "SELECT content_hash FROM cogcode.cognition_revisions "
            "WHERE revision_id = %s",
            (second,),
        ),
        content_hash(SECOND_REVISION_CONTENT),
    )

    # The map pointer is one of the few mutable records; moving it is allowed
    # while every revision row stays frozen.
    _execute(
        conn,
        "UPDATE cogcode.maps SET current_revision_id = %s WHERE map_id = %s",
        (second, MAP_ID),
    )
    equal(
        ImmutableRevisions.get_current_revision(conn, MAP_ID)["revision_id"],
        second,
    )


def run_cases(db) -> None:
    conn = db["conn"]
    for name, fn in (
        ("append and approve staged revision", test_append_and_approve_staged_revision),
        ("revision rejects update and delete", test_revision_rejects_update_and_delete),
        ("candidate and review are immutable", test_candidate_and_review_are_immutable),
        ("append second revision and move pointer",
         test_append_second_revision_and_move_pointer),
    ):
        conn.rollback()
        case(name, lambda fn=fn: fn(db))


with fresh_database() as database:
    _seed(database["conn"])
    run_cases(database)

main("test_revision_immutability")
