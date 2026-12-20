#!/usr/bin/env python3
"""G3-S6/D-G3-01 gate: the real native owner entry drives the PostgreSQL permit lifecycle.

The positive proof is a non-superuser `v29_exec_owner` login executing:
create-before-claim -> claim -> committed boundary -> visibility reread -> revalidate
and obligation executing -> actual IDLE gate -> one deterministic offline fixture action
-> durable evidence/outcome -> settle.  Replay, Unknown, thread misuse, and idle doubt do
not reach the fixture action.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import native  # noqa: E402
from v29.exec.ledger import canonical_json_bytes  # noqa: E402

CASES = 0
POLICY = "a" * 64


def check(condition: bool, label: str) -> None:
    global CASES
    CASES += 1
    if not condition:
        raise AssertionError(label)


def scalar(connection, sql: str, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchone()[0]
    connection.rollback()
    return value


def row(connection, sql: str, params=()):
    with connection.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchone()
    connection.rollback()
    return value


def main() -> int:
    global CASES
    CASES = 0

    # The callback transport still never names permit material, and the native crate
    # carries no database/network client coupling.
    transport_source = (ROOT / "v29/exec/native/src/pg_ledger.rs").read_text()
    code_lines = [line for line in transport_source.splitlines()
                  if line.strip() and not line.strip().startswith("//")]
    code = "\n".join(code_lines)
    check("DispatchPermit" not in code and "core_custody" not in code,
          "the low-level callback transport never handles permit material")
    native_lib = (ROOT / "v29/exec/native/src/lib.rs").read_text().lower()
    for forbidden in ("sqlx", "tokio_postgres", "tcpstream", "std::net"):
        check(forbidden not in native_lib, f"native owner entry carries no {forbidden} coupling")

    registry = migrations._load_step_registry(profile="g3")
    native.build(with_custody=True)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-native-owner") as cluster:
        boot = cluster.connect()
        try:
            migrations._apply_registered_steps(boot, registry)
            login = "v29p_owner" + uuid.uuid4().hex[:8]
            with boot.cursor() as cursor:
                cursor.execute(
                    "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                cursor.execute("GRANT v29_exec_owner TO " + login)
                cursor.execute(
                    "INSERT INTO v29_cordis.compensation_policies "
                    "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
                    " unknown_safe, approval_required, created_by) "
                    "VALUES (%s, 'g3', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'seed')",
                    (POLICY,))
            boot.commit()
        finally:
            boot.close()

        def connect():
            return cluster.connect(login=login)

        def activate(connection, owner: str, fence: str, deadline_ms: int = 60000) -> None:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO v29_exec.owner_incarnations "
                    "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
                    " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,%s,1000)",
                    (owner, fence, deadline_ms))
            connection.commit()

        # Positive non-superuser owner execution.
        conn = connect()
        owner = "owner-real"; fence = "fence-real"
        activate(conn, owner, fence)
        execution_id = "exec-real-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        db_now = int(scalar(conn, "SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint"))
        auth = native.make_auth(owner, fence, lease_until_ms=db_now + 10000)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        driver = native.NativeOwnerExecute(transport)
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 0 and report.get("stage") == "settled" and report.get("action_attempted") is True,
                  f"positive owner execution must settle after exactly one fixture action: {code} {report}")
            check(native.OP_TXN_OPEN in transport.calls, f"positive path must observe real IDLE from the driver: {transport.calls}")
            files = sorted(Path(evidence_dir).iterdir())
            check(len(files) == 1 and files[0].is_file() and files[0].stat().st_size > 0,
                  f"exactly one fsynced offline evidence file must exist, saw {files}")
            payload = files[0].read_bytes()
            check(hashlib.sha256(payload).hexdigest() != "", "evidence payload is readable")
            state = row(conn,
                        "SELECT core_state, outcome, outcome_digest FROM v29_exec.execution_records "
                        "WHERE execution_id=%s AND attempt=1", (execution_id,))
            check(state is not None and state[0] == "SETTLED" and state[1] == "responded_ok"
                  and state[2] == report.get("outcome_digest"),
                  f"owner positive must settle the original execution: {state} {report}")
            check(scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,)) == 1,
                  "positive flow must expose exactly one boundary")
            check(scalar(conn, "SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s", (execution_id,)) == 1,
                  "positive flow must index exactly one typed evidence row")
            obligation = row(conn,
                             "SELECT state, generation FROM v29_exec.external_obligations WHERE external_execution_id=%s",
                             (execution_id,))
            check(obligation == ("settled", 6),
                  f"obligation CAS chain must end settled at generation 6, saw {obligation}")
            expected_order = [native.OP_CREATE_OBLIGATION, native.OP_CLAIM_CORE, native.OP_BOUNDARY_CORE,
                              native.OP_REREAD_BOUNDARY, native.OP_CLOCK_SAMPLE, native.OP_REVALIDATE, native.OP_TXN_OPEN,
                              native.OP_RECORD_OUTCOME, native.OP_SETTLE]
            check(transport.calls[:9] == expected_order,
                  f"owner callback order must be create-before-claim and gated handoffs: {transport.calls[:9]}")

            # Re-invocation is not a retryable action: create replays, claim sees the durable
            # intent, and no second fixture action/evidence file is possible.
            code, repeat = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and repeat.get("stage") == "claim" and repeat.get("reason") == "intent_already_exists"
                  and repeat.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 1,
                  f"repeat invocation must stop before fixture action without retry: {code} {repeat}")

        conn.close()

        # Lost boundary ACK: durable commit may exist, but owner reports Unknown and the
        # fixture action is never reached or retried.
        conn = connect()
        owner = "owner-ack"; fence = "fence-ack"
        activate(conn, owner, fence)
        execution_id = "exec-ack-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        driver = native.NativeOwnerExecute(transport)
        transport.lose_next_ack(native.OP_BOUNDARY_CORE)
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "boundary" and report.get("action_attempted") is False
                  and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"boundary ACK loss must stop before fixture action: {code} {report}")
            check(scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,)) == 1,
                  "the ACK-loss fixture itself should have committed one boundary before acknowledgement loss")
            code, second = driver.execute(record, auth, evidence_dir, envelope)
            check(second.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"Unknown must not auto-repeat the external/action side: {code} {second}")
        conn.close()

        # Idle doubt stops before action; clearing the override restores the actual positive path.
        conn = connect()
        owner = "owner-idle"; fence = "fence-idle"
        activate(conn, owner, fence)
        execution_id = "exec-idle-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        driver = native.NativeOwnerExecute(transport)
        def open_transaction_after_revalidate(op):
            if op == native.OP_REVALIDATE:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT 1")
        transport.after_commit_hook = open_transaction_after_revalidate
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "idle_guard" and report.get("action_attempted") is False
                  and len(list(Path(evidence_dir).iterdir())) == 0
                  and conn.get_transaction_status() != 0,
                  f"real non-IDLE driver state must prevent fixture action: {code} {report}")
        conn.rollback()
        conn.close()

        # Competing resolution of the external obligation before claim fails the generation CAS.
        conn = connect()
        owner = "owner-cas"; fence = "fence-cas"
        activate(conn, owner, fence)
        execution_id = "exec-cas-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        create_report = transport._create_obligation(envelope)
        obligation_id = create_report["facts"]["obligation_id"]
        envelope_mark = {
            "schema": "v29-exec-seam/v1", "v": 1, "principal": "v29-owner",
            "request_key": execution_id + "/competing-resolved-not-sent",
            "method": "mark_not_sent",
            "payload": {"obligation_id": obligation_id, "expected_version": 1},
        }
        with conn.cursor() as cursor:
            cursor.execute("SELECT v29_exec.obligation_mark_not_sent(%s::bytea)",
                           (canonical_json_bytes(envelope_mark),))
        conn.commit()
        driver = native.NativeOwnerExecute(transport)
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "claim" and report.get("reason") == "stale_obligation_generation"
                  and report.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"competing resolved-not-sent obligation must stop before action: {code} {report}")
        conn.close()

        # A login without the owner role cannot use the owner entrypoint or reach the action.
        denied_login = "v29p_denied" + uuid.uuid4().hex[:8]
        role_conn = cluster.connect()
        with role_conn.cursor() as cursor:
            cursor.execute(
                "CREATE ROLE " + denied_login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
        role_conn.commit(); role_conn.close()
        denied = cluster.connect(login=denied_login)
        owner = "owner-denied"; fence = "fence-denied"
        execution_id = "exec-denied-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        driver = native.NativeOwnerExecute(native.PermitAuthorityTransport(denied))
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "create_obligation" and report.get("action_attempted") is False
                  and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"unprivileged role must fail closed before action: {code} {report}")
        denied.close()

        # Lease/expiry doubt also stops before the offline fixture action.
        conn = connect()
        owner = "owner-lease"; fence = "fence-lease"
        activate(conn, owner, fence)
        execution_id = "exec-lease-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        short_auth = native.make_auth(owner, fence, lease_until_ms=1)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        driver = native.NativeOwnerExecute(transport)
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, short_auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "lease_check" and report.get("action_attempted") is False
                  and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"insufficient lease must prevent fixture action: {code} {report}")
        conn.close()

        # A stale trusted clock sample stops before the offline fixture action.
        conn = connect()
        owner = "owner-stale-clock"; fence = "fence-stale-clock"
        activate(conn, owner, fence)
        execution_id = "exec-stale-clock-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        import time
        transport.after_commit_hook = lambda op: time.sleep(1.1) if op == native.OP_REVALIDATE else None
        driver = native.NativeOwnerExecute(transport)
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "clock_check" and report.get("reason") == "stale_clock_sample"
                  and report.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"stale trusted clock sample must prevent fixture action: {code} {report}")
        conn.close()

        # Adequate lease does not rescue an authorization expiry reached before action.
        conn = connect()
        owner = "owner-expiry-clock"; fence = "fence-expiry-clock"
        activate(conn, owner, fence, deadline_ms=250)
        execution_id = "exec-expiry-clock-" + uuid.uuid4().hex[:10]
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport = native.PermitAuthorityTransport(conn)
        transport.after_commit_hook = lambda op: time.sleep(0.3) if op == native.OP_BOUNDARY_CORE else None
        driver = native.NativeOwnerExecute(transport)
        with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            check(code == 1 and report.get("stage") == "clock_check" and report.get("reason") == "authorization_expired"
                  and report.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 0,
                  f"expired boundary authorization must prevent fixture action despite lease: {code} {report}")
        conn.close()

        # The session object is thread-confined; cross-thread use is a typed refusal and no SQL.
        conn = connect()
        transport = native.PermitAuthorityTransport(conn)
        session = native.NativeOwnerSession(transport)
        before = list(transport.calls)
        outcomes = []
        record = native.make_record("exec-thread", 1, "idem-thread", "owner-thread", "fence-thread")
        auth = native.make_auth("owner-thread", "fence-thread")
        def misuse():
            outcomes.append(session.claim(record, auth))
        thread = threading.Thread(target=misuse)
        thread.start(); thread.join()
        check(outcomes and outcomes[0][0] == 1 and outcomes[0][1].get("reason") == "thread_affinity_violated"
              and transport.calls == before,
              f"cross-thread session use must be refused before SQL: {outcomes}")
        session.close(); conn.close()

    print(f"[passed] v29 g3 native owner; cases={CASES}; stage=G3-S6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
