#!/usr/bin/env python3
"""V29 G3-S5 gate (4/4): the PostgreSQL LedgerPort is thin, transactional and honest.

Every method runs inside the caller's transaction and never opens its own connection.
A rolled-back caller leaves no trace, which is what keeps external IO out of the
database transaction.
"""
from __future__ import annotations

import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec.ledger import LedgerPort, PgLedgerPort  # noqa: E402

CASES = 0


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


REQUIRED = {
    "artifact_digest": "c" * 64,
    "artifact_mode": "script",
    "runtime_digest": "d" * 64,
    "approval_id": "no-approval",
    "descriptor_digest": "e" * 64,
    "input_bytes_sha256": "f" * 64,
    "budget": "{}",
    "deadline": "{}",
    "retry_policy": ('{"schema_version":"v25-retry-policy-v1","automatic_retry":"forbidden",'
                     '"new_attempt":"requires_new_policy_commit"}'),
    "ticket_digest": "1" * 64,
    "core_state": "PLANNED",
    "created_at_ms": 0,
    "updated_at_ms": 0,
}


def _insert_execution(connection, execution_id: str) -> None:
    """Insert one execution record with every NOT NULL column supplied."""
    import json as _json
    values = {
        "execution_id": execution_id,
        "attempt": 1,
        "idempotency_key": "idem-" + uuid.uuid4().hex[:8],
        "original_fence": "fence-1",
        "original_owner": "owner-1",
        **REQUIRED,
    }
    columns = sorted(values)
    placeholders = ", ".join(f"%({name})s::jsonb" if isinstance(values[name], str) and name in
                             {"budget", "deadline", "retry_policy"} else f"%({name})s"
                             for name in columns)
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records (" + ", ".join(columns) + ") "
            "VALUES (" + placeholders + ")", values)


def main() -> int:
    global CASES
    CASES = 0

    # The port declares exactly the four operations the owner runtime needs.
    methods = {name for name in dir(LedgerPort) if not name.startswith("_")}
    check(methods == {"current_fence", "record_record", "obligation_state", "append_evidence"},
          f"LedgerPort exposes four operations, saw {sorted(methods)}")

    source = (ROOT / "v29/exec/ledger.py").read_text()
    check("import psycopg2" not in source and "from psycopg2" not in source,
          "the port never imports a driver: the connection is supplied by the caller")
    check(".commit(" not in source, "the port never commits: the caller owns the transaction")
    check("FakeLedger" not in source, "no fake ledger is referenced from the production port")

    registry = migrations._load_step_registry(profile="g3")
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-ledger") as cluster:
        connection = cluster.connect()
        try:
            migrations._apply_registered_steps(connection, registry)
            port = PgLedgerPort(connection)

            # 1. An unknown owner has no fence, and an unknown obligation has no state.
            check(port.current_fence("nobody") is None, "an unknown owner has no fence")
            check(port.record_record("missing", 1) is None, "an unknown execution has no record")
            check(port.obligation_state(str(uuid.uuid4())) is None, "an unknown obligation has no state")

            # 2. A rolled-back caller leaves nothing behind.
            execution_id = "exec-" + uuid.uuid4().hex[:10]
            _insert_execution(connection, execution_id)
            record = port.record_record(execution_id, 1)
            check(record is not None, "a written record is readable inside the transaction")
            check(record["original_fence"] == "fence-1", "the record carries its fence")
            connection.rollback()
            check(port.record_record(execution_id, 1) is None,
                  "a rolled-back record leaves no trace")

            # 3. The evidence append is a real insert, and a second append for the same
            #    key is a ledger conflict rather than an overwrite.
            _insert_execution(connection, execution_id)
            port.append_evidence(execution_id, "ev-1", 1, "responded_ok", "a" * 64, 1700000000000)
            connection.commit()
            with connection.cursor() as cursor:
                cursor.execute("SELECT evidence_refs FROM v29_exec.outcome_receipts "
                               " WHERE execution_id = %s AND attempt = 1", (execution_id,))
                refs = cursor.fetchone()[0]
            check(refs == ["ev-1"], f"the evidence reference is recorded, saw {refs}")

            conflicted = False
            try:
                port.append_evidence(execution_id, "ev-2", 1, "responded_ok", "b" * 64, 1700000000001)
            except Exception as exc:
                connection.rollback()
                conflicted = "duplicate" in str(exc).lower() or "unique" in str(exc).lower()
            check(conflicted, "a second append for the same receipt is refused")
            with connection.cursor() as cursor:
                cursor.execute("SELECT count(*) FROM v29_exec.outcome_receipts "
                               " WHERE execution_id = %s", (execution_id,))
                check(cursor.fetchone()[0] == 1, "the refused append wrote no second row")
        finally:
            connection.close()

    print(f"[passed] v29 g3 pg ledger; cases={CASES}; stage=G3-S5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
