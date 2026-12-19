"""PostgreSQL LedgerPort for V29 G3.

The port is deliberately thin: every method runs one SQL statement inside the caller's
transaction, so a caller that rolls back leaves no ledger trace, and no method opens a
connection of its own.  The obligation service owns the semantics; this module only
maps them onto the v29_exec tables.

`v29/exec/schema_v2_adaptations.sql` is the writer of obligation *state*. The port may
read that state and may write only the append-only evidence rows a run needs.
"""
from __future__ import annotations

from typing import Any, Protocol


class LedgerPort(Protocol):
    """The operations the owner runtime needs from a durable ledger."""

    def current_fence(self, owner_id: str) -> str | None: ...

    def record_record(self, execution_id: str, attempt: int) -> dict[str, Any] | None: ...

    def obligation_state(self, obligation_id: str) -> dict[str, Any] | None: ...

    def append_evidence(self, execution_id: str, evidence_ref: str, attempt: int,
                        outcome: str, outcome_digest: str, committed_at_ms: int) -> None: ...


class PgLedgerPort:
    """A LedgerPort over an already-open connection.

    The connection is supplied by the caller and is never committed here: the caller
    owns the transaction boundary, which is what keeps external IO out of the database
    transaction.
    """

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def current_fence(self, owner_id: str) -> str | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT fence FROM v29_exec.owner_incarnations "
                " WHERE owner_id = %s AND termination_evidence IS NULL "
                " ORDER BY owner_generation DESC LIMIT 1",
                (owner_id,),
            )
            row = cursor.fetchone()
        return None if row is None else str(row[0])

    def record_record(self, execution_id: str, attempt: int) -> dict[str, Any] | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT execution_id, attempt, idempotency_key, original_fence "
                "  FROM v29_exec.execution_records "
                " WHERE execution_id = %s AND attempt = %s",
                (execution_id, attempt),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {"execution_id": row[0], "attempt": row[1],
                "idempotency_key": row[2], "original_fence": row[3]}

    def obligation_state(self, obligation_id: str) -> dict[str, Any] | None:
        with self._connection.cursor() as cursor:
            cursor.execute(
                "SELECT obligation_id, state, generation, external_execution_id, attribution_state "
                "  FROM v29_exec.external_obligations WHERE obligation_id = %s",
                (obligation_id,),
            )
            row = cursor.fetchone()
        if row is None:
            return None
        return {"obligation_id": row[0], "state": row[1], "generation": row[2],
                "external_execution_id": row[3], "attribution_state": row[4]}

    def append_evidence(self, execution_id: str, evidence_ref: str, attempt: int,
                        outcome: str, outcome_digest: str, committed_at_ms: int) -> None:
        """Append one visible outcome receipt carrying the evidence reference.

        `outcome_receipts` is append-only by construction: the row is written once per
        (execution_id, attempt) and never updated, so a second append for the same key
        is a ledger conflict rather than a silent overwrite.
        """
        import json as _json
        import uuid as _uuid

        with self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO v29_exec.outcome_receipts "
                "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, "
                " evidence_refs, visible, committed_at_ms) "
                "VALUES (%s, %s, %s, %s, %s, %s::jsonb, true, %s)",
                (str(_uuid.uuid4()), execution_id, attempt, outcome, outcome_digest,
                 _json.dumps([evidence_ref]), committed_at_ms),
            )


__all__ = ["LedgerPort", "PgLedgerPort"]
