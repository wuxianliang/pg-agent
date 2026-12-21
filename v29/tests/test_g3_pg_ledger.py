#!/usr/bin/env python3
"""V29 G3-S5 gate (4/4): the PostgreSQL LedgerPort is thin, transactional and honest.

Every method runs inside the caller's transaction and never opens its own connection.
A rolled-back caller leaves no trace, which is what keeps external IO out of the
database transaction.
"""
from __future__ import annotations

import hashlib
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import native  # noqa: E402
from v29.exec.ledger import (  # noqa: E402
    LedgerPort,
    PermitSqlAdapter,
    PgLedgerPort,
    attach_connection,
    record_ticket_digest,
)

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


def activate_owner(connection, owner: str, fence: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) "
            "VALUES (%s,%s,1,0,0,60000,1000)",
            (owner, fence))
    connection.commit()


def seed_obligation(connection, execution_id: str, policy_id: str) -> str:
    obligation_id = str(uuid.uuid4())
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_cordis.compensation_policies "
            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
            " unknown_safe, approval_required, created_by) "
            "VALUES (%s, 'g3-ledger-test', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'seed')",
            (policy_id,))
        cursor.execute(
            "INSERT INTO v29_exec.external_obligations "
            "(obligation_id, external_execution_id, origin_execution_id, effect_id, run_id, episode_id, fiber_id, "
            " attribution_state, state, generation, compensation_policy_id, compensation_parameters) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'unattributed','planned',1,%s,'{}'::jsonb)",
            (obligation_id, execution_id, "origin-" + execution_id, str(uuid.uuid4()), str(uuid.uuid4()),
             str(uuid.uuid4()), str(uuid.uuid4()), policy_id))
    connection.commit()
    return obligation_id


def known_not_sent_evidence(record: dict) -> dict:
    artifact = record["artifact_ref"]
    return {
        "artifact_digest": artifact["artifact_digest"],
        "attempt": record["attempt"],
        "boundary_id": "",
        "cleanup_status": "verified_clean",
        "current_fence": record["original_fence"],
        "execution_id": record["execution_id"],
        "exit_code": None,
        "idempotency_key": record["idempotency_key"],
        "ledger_time_interval": {"lower_bound_ms": 1, "upper_bound_ms": 2},
        "manual_debt": False,
        "monotonic_ms": 10,
        "observation": "known_not_sent",
        "original_fence": record["original_fence"],
        "residual_debt": None,
        "response_digest": None,
        "runtime_digest": artifact["runtime_digest"],
        "schema_version": "v25-evidence-record-v2",
        "stderr_truncated": None,
        "signal": None,
        "ticket_digest": record_ticket_digest(record),
        "timed_out": None,
        "wire_sha256": hashlib.sha256((record["execution_id"] + ":known_not_sent").encode()).hexdigest(),
    }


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

    registry = migrations._load_step_registry(profile="g3v2")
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

            # 4. known_not_sent runs the complete production dispatch chain:
            # claim CAS -> typed pre-dispatch evidence/outcome receipt -> settle.
            # record_outcome deliberately does not cross mark_evidence_ready; settle
            # consumes the visible receipt and dispatches to mark_not_sent.
            owner = "owner-ledger-notsent"
            fence = "fence-ledger-notsent"
            activate_owner(connection, owner, fence)
            notsent_execution = "exec-ledger-notsent-" + uuid.uuid4().hex[:8]
            obligation_id = seed_obligation(connection, notsent_execution, "a" * 64)
            permit_adapter = attach_connection(PermitSqlAdapter(), connection)
            permit_record = native.make_record(notsent_execution, 1, "idem-ledger-notsent", owner, fence)
            permit_auth = native.make_auth(owner, fence)
            ticket_digest = record_ticket_digest(permit_record)
            claim = permit_adapter.claim({
                "record": permit_record,
                "auth": permit_auth,
                "ticket_digest": ticket_digest,
                "obligation_required": True,
                "expected_obligation_generation": 1,
            })
            check(claim["status"] == "Committed" and claim["facts"]["obligation_generation"] == "2",
                  f"not-sent chain claim commits the first-claim obligation CAS: {claim}")
            connection.commit()

            outcome_reply = permit_adapter.record_outcome({
                "evidence_id": str(uuid.uuid4()),
                "evidence": known_not_sent_evidence(permit_record),
                "outcome": "known_not_sent",
                "obligation_generation": 2,
            })
            check(outcome_reply["status"] == "Committed" and outcome_reply["facts"]["outcome"] == "known_not_sent",
                  f"known_not_sent outcome receipt commits: {outcome_reply}")
            check(outcome_reply["facts"]["obligation_generation"] == "2",
                  "known_not_sent record_outcome does not advance obligation generation")
            connection.commit()
            with connection.cursor() as cursor:
                cursor.execute("SELECT core_state, outcome FROM v29_exec.execution_records "
                               " WHERE execution_id = %s AND attempt = 1", (notsent_execution,))
                pre_settle_core = cursor.fetchone()
                cursor.execute("SELECT state, generation FROM v29_exec.external_obligations "
                               " WHERE obligation_id = %s", (obligation_id,))
                pre_settle_obligation = cursor.fetchone()
                cursor.execute("SELECT count(*) FROM v29_exec.evidence_index "
                               " WHERE execution_id = %s AND attempt = 1 AND observation = 'known_not_sent' "
                               " AND visibility = 'visible' AND boundary_id IS NULL", (notsent_execution,))
                visible_pre_dispatch = int(cursor.fetchone()[0])
            connection.rollback()
            check(pre_settle_core == ("CLAIMED", None),
                  "known_not_sent record_outcome leaves the pre-boundary execution CLAIMED")
            check(pre_settle_obligation == ("planned", 2),
                  "known_not_sent record_outcome does not call mark_evidence_ready")
            check(visible_pre_dispatch == 1,
                  "the visible pre-dispatch known_not_sent evidence row is durable")

            identity = {
                "execution_id": notsent_execution,
                "attempt": 1,
                "idempotency_key": permit_record["idempotency_key"],
                "original_fence": fence,
            }
            settle = permit_adapter.settle({
                "identity": identity,
                "auth": permit_auth,
                "outcome": "known_not_sent",
                "outcome_digest": outcome_reply["facts"]["outcome_digest"],
                "obligation_generation": 2,
            })
            check(settle["status"] == "Committed" and settle["facts"]["outcome"] == "known_not_sent" and
                  settle["facts"]["obligation_generation"] == "3",
                  f"settle dispatches known_not_sent to mark_not_sent: {settle}")
            connection.commit()
            with connection.cursor() as cursor:
                cursor.execute("SELECT core_state, outcome FROM v29_exec.execution_records "
                               " WHERE execution_id = %s AND attempt = 1", (notsent_execution,))
                settled_core = cursor.fetchone()
                cursor.execute("SELECT state, generation FROM v29_exec.external_obligations "
                               " WHERE obligation_id = %s", (obligation_id,))
                settled_obligation = cursor.fetchone()
                cursor.execute("SELECT count(*) FROM v29_exec.settle_receipts "
                               " WHERE execution_id = %s AND attempt = 1 AND outcome = 'known_not_sent'",
                               (notsent_execution,))
                settle_receipts = int(cursor.fetchone()[0])
            connection.rollback()
            check(settled_core == ("SETTLED", "known_not_sent"),
                  "the original execution settles as known_not_sent")
            check(settled_obligation == ("resolved_not_sent", 3),
                  "the obligation reaches resolved_not_sent through the same settlement chain")
            check(settle_receipts == 1, "exactly one known_not_sent settle receipt is durable")
            replay = permit_adapter.settle({
                "identity": identity,
                "auth": permit_auth,
                "outcome": "known_not_sent",
                "outcome_digest": outcome_reply["facts"]["outcome_digest"],
                "obligation_generation": 2,
            })
            check(replay["status"] == "Replay", f"known_not_sent settle replay is exact: {replay}")
            connection.commit()
        finally:
            connection.close()

    print(f"[passed] v29 g3 pg ledger; cases={CASES}; stage=G3-S5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
