"""PostgreSQL repository primitives.

The repository keeps two concerns deliberately small and generic:

* :class:`ImmutableRevisions` appends candidates, review reports and
  cognition revisions; revision rows are never updated (approval is a decision
  + map/alignment record, not a mutable status edit).
* :class:`CommandStore` implements the idempotent command transaction from
  blueprint §11.1: one stored response and one event per
  ``(actor_id, idempotency_key)``.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from psycopg2.extensions import connection as PgConnection

from ..domain.canonical import content_hash as canonical_content_hash
from ..domain.errors import CogcodeError, ErrorCode
from ..domain.ids import new_uuid
from .db import advisory_lock, jsonb, parse_jsonb, transaction

__all__ = [
    "CommandOutcome",
    "CommandStore",
    "EventLog",
    "ImmutableRevisions",
]


def _require_text(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value:
        raise CogcodeError(
            ErrorCode.INVALID_REQUEST,
            f"{name} must be a non-empty string",
            path=f"$.{name}",
        )
    return value


def _hash_matches(expected: str, claimed: Any, name: str,
                  code: ErrorCode = ErrorCode.INVALID_REQUEST) -> str:
    if claimed is not None and claimed != expected:
        raise CogcodeError(
            code,
            f"{name} does not match the canonical content hash",
            path=f"$.{name}",
            details={"expected": expected, "actual": claimed},
        )
    return expected


class ImmutableRevisions:
    """Append-only writes for the cognition revision layer."""

    @staticmethod
    def insert_candidate(
        conn: PgConnection,
        *,
        project_id: Any,
        content: Any,
        candidate_hash: str | None = None,
        author_actor_id: Any | None = None,
        author_context_id: str | None = None,
        status: str = "draft",
        candidate_id: Any | None = None,
    ) -> str:
        """Insert one cognition candidate and return its id."""
        digest = canonical_content_hash(content)
        _hash_matches(digest, candidate_hash, "candidate_hash",
                      ErrorCode.INVALID_CANDIDATE)
        identifier = str(candidate_id or new_uuid())
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cogcode.cognition_candidates
                        (candidate_id, project_id, candidate_hash, content,
                         author_actor_id, author_context_id, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        identifier,
                        str(project_id),
                        digest,
                        jsonb(content),
                        None if author_actor_id is None else str(author_actor_id),
                        author_context_id,
                        status,
                    ),
                )
        return identifier

    @staticmethod
    def insert_review(
        conn: PgConnection,
        *,
        candidate_id: Any,
        candidate_hash: str,
        reviewer_context_id: str,
        persona_hash: str,
        prompt_hash: str,
        input_hash: str,
        output_hash: str,
        decision: str,
        findings: Any,
        report_id: Any | None = None,
        report_hash: str | None = None,
    ) -> str:
        """Insert an independent review report and return its id.

        ``report_hash`` is the canonical hash of the report identity fields;
        passing a different value is rejected.
        """
        identifier = str(report_id or new_uuid())
        report_identity = {
            "candidate_id": str(candidate_id),
            "candidate_hash": str(candidate_hash),
            "reviewer_context_id": str(reviewer_context_id),
            "persona_hash": str(persona_hash),
            "prompt_hash": str(prompt_hash),
            "input_hash": str(input_hash),
            "output_hash": str(output_hash),
            "decision": str(decision),
            "findings": findings,
        }
        digest = canonical_content_hash(report_identity)
        _hash_matches(digest, report_hash, "report_hash")
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cogcode.review_reports
                        (report_id, candidate_id, candidate_hash,
                         reviewer_context_id, persona_hash, prompt_hash,
                         input_hash, output_hash, report_hash, decision, findings)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        identifier,
                        str(candidate_id),
                        str(candidate_hash),
                        str(reviewer_context_id),
                        str(persona_hash),
                        str(prompt_hash),
                        str(input_hash),
                        str(output_hash),
                        digest,
                        str(decision),
                        jsonb(findings),
                    ),
                )
        return identifier

    @staticmethod
    def insert_revision(
        conn: PgConnection,
        *,
        project_id: Any,
        revision_no: int,
        content: Any,
        content_hash: str | None = None,
        candidate_id: Any | None = None,
        review_report_id: Any | None = None,
        decision_record_id: Any | None = None,
        status: str = "draft",
        revision_id: Any | None = None,
    ) -> str:
        """Append one cognition revision and return its id."""
        digest = canonical_content_hash(content)
        _hash_matches(digest, content_hash, "content_hash",
                      ErrorCode.INVALID_CANDIDATE)
        identifier = str(revision_id or new_uuid())
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cogcode.cognition_revisions
                        (revision_id, project_id, revision_no, content_hash,
                         candidate_id, review_report_id, decision_record_id,
                         content, status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        identifier,
                        str(project_id),
                        int(revision_no),
                        digest,
                        None if candidate_id is None else str(candidate_id),
                        None if review_report_id is None else str(review_report_id),
                        None if decision_record_id is None else str(decision_record_id),
                        jsonb(content),
                        status,
                    ),
                )
        return identifier

    @staticmethod
    def get_current_revision(conn: PgConnection, map_id: Any) -> dict[str, Any] | None:
        """Return the revision currently pointed at by ``map_id``, if any."""
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT r.revision_id, r.project_id, r.revision_no,
                           r.content_hash, r.candidate_id, r.review_report_id,
                           r.decision_record_id, r.content, r.status, r.created_at,
                           m.map_id, m.map_key, m.current_revision_id
                      FROM cogcode.maps m
                      LEFT JOIN cogcode.cognition_revisions r
                             ON r.revision_id = m.current_revision_id
                     WHERE m.map_id = %s
                    """,
                    (str(map_id),),
                )
                row = cur.fetchone()
        if row is None or row["revision_id"] is None:
            return None
        return dict(row)

    @staticmethod
    def approve_staged_revision(
        conn: PgConnection,
        revision_id: Any,
        expected_content_hash: str,
    ) -> dict[str, Any]:
        """Lock and validate a staged revision before CAS publication.

        Revisions are append-only, so approval itself is recorded by an
        immutable decision plus the map pointer / published alignment.  This
        method enforces the publish-transaction precondition: the row exists,
        is not superseded, and still has the content hash the plan reviewed.
        """
        with transaction(conn):
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT revision_id, project_id, revision_no, content_hash,
                           candidate_id, review_report_id, decision_record_id,
                           content, status, created_at
                      FROM cogcode.cognition_revisions
                     WHERE revision_id = %s
                     FOR UPDATE
                    """,
                    (str(revision_id),),
                )
                row = cur.fetchone()
                if row is None:
                    raise CogcodeError(
                        ErrorCode.NOT_FOUND,
                        "cognition revision not found",
                        path="$.revision_id",
                        details={"revision_id": str(revision_id)},
                    )
                if row["content_hash"] != expected_content_hash:
                    raise CogcodeError(
                        ErrorCode.STATE_CONFLICT,
                        "staged revision content hash no longer matches",
                        path="$.content_hash",
                        details={
                            "expected": expected_content_hash,
                            "actual": row["content_hash"],
                        },
                    )
                if row["status"] == "superseded":
                    raise CogcodeError(
                        ErrorCode.STATE_CONFLICT,
                        "staged revision is superseded",
                        path="$.status",
                        details={"revision_id": str(revision_id)},
                    )
                return dict(row)


@dataclass(frozen=True)
class CommandOutcome:
    """Handler result: the stored response plus an optional audit event."""

    response: Any
    event_type: str | None = None
    event_payload: Any = None
    project_id: Any | None = None
    correlation_id: Any | None = None


class EventLog:
    """Append-only event stream helper (does not own the transaction)."""

    @staticmethod
    def append(
        conn: PgConnection,
        *,
        project_id: Any,
        event_type: str,
        actor_id: Any | None = None,
        correlation_id: Any | None = None,
        payload: Any = None,
        event_id: Any | None = None,
    ) -> str:
        _require_text(event_type, "event_type")
        identifier = str(event_id or new_uuid())
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO cogcode.events
                    (event_id, project_id, event_type, actor_id,
                     correlation_id, payload)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    identifier,
                    str(project_id),
                    event_type,
                    None if actor_id is None else str(actor_id),
                    None if correlation_id is None else str(correlation_id),
                    jsonb({} if payload is None else payload),
                ),
            )
        return identifier


class CommandStore:
    """Idempotent command execution (blueprint §11.1)."""

    @staticmethod
    def execute(
        conn: PgConnection,
        actor_id: Any,
        idempotency_key: str,
        request_hash: str,
        handler: Callable[[PgConnection], Any],
    ) -> Any:
        """Run ``handler`` once per ``(actor_id, idempotency_key)``.

        The command row, the handler's writes and the optional event commit in
        one transaction.  A replay with the same request hash returns the
        stored response without calling the handler; a different hash raises
        :class:`CogcodeError` with ``REQUEST_CONFLICT``.
        """
        actor = str(actor_id)
        _require_text(idempotency_key, "idempotency_key")
        _require_text(request_hash, "request_hash")

        with transaction(conn):
            # Serialize concurrent retries of the same key; the row lock alone
            # cannot protect a row that does not exist yet.
            advisory_lock(conn, f"cogcode.command:{actor}:{idempotency_key}")

            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT request_hash, response
                      FROM cogcode.command_requests
                     WHERE actor_id = %s AND idempotency_key = %s
                    """,
                    (actor, idempotency_key),
                )
                prior = cur.fetchone()

            if prior is not None:
                if prior["request_hash"] != request_hash:
                    raise CogcodeError(
                        ErrorCode.REQUEST_CONFLICT,
                        "idempotency key reused with a different request hash",
                        path="$.idempotency_key",
                        details={
                            "actor_id": actor,
                            "idempotency_key": idempotency_key,
                            "stored_request_hash": prior["request_hash"],
                            "request_hash": request_hash,
                        },
                    )
                return parse_jsonb(prior["response"])

            outcome = handler(conn)
            event_id = None
            if isinstance(outcome, CommandOutcome):
                response = outcome.response
                if outcome.event_type is not None:
                    if outcome.project_id is None:
                        raise CogcodeError(
                            ErrorCode.INVALID_REQUEST,
                            "a command event requires project_id",
                            path="$.project_id",
                        )
                    event_id = EventLog.append(
                        conn,
                        project_id=outcome.project_id,
                        event_type=outcome.event_type,
                        actor_id=actor,
                        correlation_id=outcome.correlation_id,
                        payload=outcome.event_payload,
                    )
            else:
                response = outcome

            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO cogcode.command_requests
                        (actor_id, idempotency_key, request_hash, status,
                         response, event_id)
                    VALUES (%s, %s, %s, 'succeeded', %s, %s)
                    """,
                    (
                        actor,
                        idempotency_key,
                        request_hash,
                        jsonb(response),
                        event_id,
                    ),
                )
            return response
