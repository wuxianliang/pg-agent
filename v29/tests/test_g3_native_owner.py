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
import inspect
import json
import os
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import native  # noqa: E402
from v29.exec.ledger import canonical_json_bytes, record_ticket_digest  # noqa: E402

CASES = 0
POLICY = "a" * 64


def _witness_event(event: dict) -> None:
    path = os.environ.get("G3_WITNESS_LOG")
    if not path:
        return
    payload = {"suite": "native_owner", **event}
    try:
        with open(path, "a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
    except OSError as exc:
        raise RuntimeError(f"witness log write failed: {exc}") from exc


def _witness_terminal(outcome: str, detail: str = "") -> None:
    _witness_event({"event": "terminal", "outcome": outcome, "detail": detail, "cases": CASES})


def _witness_provenance() -> None:
    _witness_event({
        "event": "provenance",
        "root": str(ROOT),
        "native_file": str(Path(native.__file__).resolve()), "ledger_file": str(Path(sys.modules["v29.exec.ledger"].__file__).resolve()),
        "native_crate_dir": str(native.CRATE_DIR.resolve()),
        "native_library": str(native.LIBRARY.resolve()),
    })


def check(condition: bool, label: str) -> None:
    global CASES
    passed = bool(condition)
    line = inspect.currentframe().f_back.f_lineno
    CASES += 1
    _witness_event({
        "event": "assertion", "seq": CASES, "line": line,
        "witness_id": f"native:L{line}", "label": label, "passed": passed,
    })
    if not passed:
        _witness_terminal("assertion_failure", label)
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
    _witness_provenance()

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

        def run_positive_execute_repeat() -> None:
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
                check(transport.calls[:9] == expected_order and native.OP_APPROVAL_CHECKPOINT not in transport.calls,
                      f"owner callback order must be create-before-claim and gated handoffs: {transport.calls[:9]}")
                check(transport.transactions == 8 and conn.get_transaction_status() == 0,
                      f"positive owner path must end IDLE after eight committed typed transactions: tx={transport.transactions} status={conn.get_transaction_status()}")
                boundary = row(conn,
                               "SELECT boundary_id, ticket_digest, fence, committed_at_ms, authorization_expiry_ms "
                               "FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=1", (execution_id,))
                check(boundary is not None and boundary[0] == report.get("boundary_id")
                      and boundary[1] == record_ticket_digest(record) and boundary[2] == fence
                      and int(boundary[3]) > 0 and int(boundary[4]) > int(boundary[3]),
                      f"positive boundary receipt content must bind identity/fence and SQL-derived times: {boundary} {report}")
                receipt = row(conn,
                              "SELECT outcome, outcome_digest, visible, evidence_refs "
                              "FROM v29_exec.outcome_receipts WHERE execution_id=%s AND attempt=1", (execution_id,))
                check(receipt is not None and receipt[0] == "responded_ok"
                      and receipt[1] == report.get("outcome_digest") and receipt[2] is True
                      and receipt[3] == [report.get("evidence_id")],
                      f"positive outcome receipt content must bind the fixture evidence and validated digest: {receipt} {report}")

                # Re-invocation is not a retryable action: create replays, claim sees the durable
                # intent, and no second fixture action/evidence file is possible.
                code, repeat = driver.execute(record, auth, evidence_dir, envelope)
                check(code == 1 and repeat.get("stage") == "claim" and repeat.get("reason") == "intent_already_exists",
                      f"repeat invocation must stop at claim with durable intent refusal: {code} {repeat}")
                check(repeat.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 1,
                      f"repeat invocation must not perform another fixture action: {code} {repeat}")

            conn.close()

        def run_boundary_ack_loss() -> None:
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

        def run_idle_guard() -> None:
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

        def run_obligation_cas() -> None:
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
                check(code == 1 and report.get("stage") == "claim" and report.get("reason") == "stale_obligation_generation",
                      f"competing resolved-not-sent obligation must stop at claim with stale generation: {code} {report}")
                check(report.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 0,
                      f"competing resolved-not-sent obligation must not perform fixture action: {code} {report}")
            conn.close()

        def run_unprivileged_role() -> None:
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

        def run_insufficient_lease() -> None:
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

        def run_stale_clock() -> None:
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

        def run_expiry_clock() -> None:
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

        def run_thread_affinity() -> None:
            # The session object is thread-confined; cross-thread use is a typed refusal and no SQL.
            conn = connect()
            transport = native.PermitAuthorityTransport(conn)
            session = native.NativeOwnerSession(transport)
            before = list(transport.calls)
            outcomes = []
            worker_errors = []
            activate(conn, "owner-thread", "fence-thread")
            record = native.make_record("exec-thread", 1, "idem-thread", "owner-thread", "fence-thread")
            auth = native.make_auth("owner-thread", "fence-thread")
            def misuse():
                try:
                    outcomes.append(session.claim(record, auth))
                except BaseException as exc:
                    worker_errors.append(exc)
            thread = threading.Thread(target=misuse)
            thread.start(); thread.join()
            check(not worker_errors, f"thread-affinity worker setup failed: {worker_errors}")
            check(outcomes and outcomes[0][0] == 1 and outcomes[0][1].get("reason") == "thread_affinity_violated"
                  and transport.calls == before,
                  f"cross-thread session use must be refused before SQL: {outcomes}")
            session.close(); conn.close()

        def run_clock_rtt_in_action_bound() -> None:
            # RTT injected inside the OP_CLOCK_SAMPLE round trip must enter the measured
            # total sample age.  The after-commit hook sleeps inside the transport's op32
            # invocation, which is inside the Rust-side clock_started/clock_finished
            # window; the post-finish elapsed portion in this lane is only milliseconds,
            # so the stale refusal can only be explained by the measured round-trip time
            # entering the rate-adjusted total sample age.
            conn = connect()
            owner = "owner-rtt-clock"; fence = "fence-rtt-clock"
            activate(conn, owner, fence)
            execution_id = "exec-rtt-clock-" + uuid.uuid4().hex[:10]
            record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
            auth = native.make_auth(owner, fence)
            envelope = native.make_obligation_create_envelope(execution_id, POLICY)
            transport = native.PermitAuthorityTransport(conn)
            transport.after_commit_hook = lambda op: time.sleep(1.1) if op == native.OP_CLOCK_SAMPLE else None
            driver = native.NativeOwnerExecute(transport)
            with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
                code, report = driver.execute(record, auth, evidence_dir, envelope)
                check(code == 1 and report.get("stage") == "clock_check" and report.get("reason") == "stale_clock_sample"
                      and report.get("action_attempted") is False and len(list(Path(evidence_dir).iterdir())) == 0,
                      f"measured clock-sample round-trip time must enter the total sample age and prevent fixture action: {code} {report}")
            conn.close()

        def run_clock_rtt_moderate_passes() -> None:
            # Control: a moderate injected round-trip time stays inside the rate-adjusted
            # freshness limit, so execution still settles.  The RTT-inclusive bound is
            # exact rather than refusing every nontrivial clock round trip.
            conn = connect()
            owner = "owner-rtt-pass"; fence = "fence-rtt-pass"
            activate(conn, owner, fence)
            execution_id = "exec-rtt-pass-" + uuid.uuid4().hex[:10]
            record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
            auth = native.make_auth(owner, fence)
            envelope = native.make_obligation_create_envelope(execution_id, POLICY)
            transport = native.PermitAuthorityTransport(conn)
            transport.after_commit_hook = lambda op: time.sleep(0.15) if op == native.OP_CLOCK_SAMPLE else None
            driver = native.NativeOwnerExecute(transport)
            with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
                code, report = driver.execute(record, auth, evidence_dir, envelope)
                check(code == 0 and report.get("stage") == "settled" and report.get("action_attempted") is True,
                      f"a moderate measured round-trip time inside the freshness limit must still settle: {code} {report}")
            conn.close()

        import contextlib

        @contextlib.contextmanager
        def approval_cluster_execute(expired: bool):
            """Yield one live fresh g3v2 owner execution with a timed approval fixture.

            The approval reference is fixed before execute because it is part of the
            create envelope.  The after-create hook uses the bootstrap connection only
            as fixture setup to insert that exact bound approval row once op30 has
            committed the obligation; the op33 path itself remains the unprivileged
            owner transport.
            """
            registry_v2 = migrations._load_step_registry(profile="g3v2")
            with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-native-approval") as cluster_v2:
                boot_v2 = cluster_v2.connect()
                conn = None
                try:
                    migrations._apply_registered_steps(boot_v2, registry_v2)
                    login_v2 = "v29p_owner" + uuid.uuid4().hex[:8]
                    with boot_v2.cursor() as cursor:
                        cursor.execute(
                            "CREATE ROLE " + login_v2 + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                        cursor.execute("GRANT v29_exec_owner TO " + login_v2)
                        cursor.execute(
                            "INSERT INTO v29_cordis.compensation_policies "
                            "(compensation_policy_id, policy_version, template, template_canonical_bytes, "
                            " unknown_safe, approval_required, created_by) "
                            "VALUES (%s, 'g3v2', '{}'::jsonb, convert_to('{}', 'UTF8'), true, false, 'seed')",
                            (POLICY,))
                    boot_v2.commit()

                    conn = cluster_v2.connect(login=login_v2)
                    owner = "owner-approval-" + uuid.uuid4().hex[:6]
                    fence = "fence-approval-" + uuid.uuid4().hex[:6]
                    activate(conn, owner, fence)
                    execution_id = "exec-approval-" + uuid.uuid4().hex[:10]
                    record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
                    db_now = int(scalar(conn, "SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint"))
                    auth = native.make_auth(owner, fence, lease_until_ms=db_now + 10000)
                    approval_ref = "v29-approval:" + str(uuid.uuid4())
                    envelope = native.make_obligation_create_envelope(
                        execution_id, POLICY, approval_ref=approval_ref)
                    payload = envelope["payload"]

                    def insert_approval_after_create(op):
                        if op == native.OP_CREATE_OBLIGATION:
                            with boot_v2.cursor() as cursor:
                                cursor.execute(
                                    "INSERT INTO v29_cordis.operator_approvals "
                                    "(approval_ref, run_id, obligation_id, compensation_policy_id, issued_by, expiry_ms, created_at) "
                                    "VALUES (%s,%s,%s,%s,'approval-fixture',%s,clock_timestamp() - interval '2 seconds')",
                                    (approval_ref, payload["run_id"], payload["obligation_id"], POLICY,
                                     1 if expired else 900000))
                            boot_v2.commit()
                            return
                        if op == native.OP_BOUNDARY_CORE:
                            with boot_v2.cursor() as cursor:
                                cursor.execute(
                                    "SELECT boundary_id FROM v29_exec.dispatch_boundaries "
                                    "WHERE execution_id=%s AND attempt=1", (execution_id,))
                                boundary_row = cursor.fetchone()
                                if boundary_row is None:
                                    raise RuntimeError("approval fixture missing committed boundary")
                                cursor.execute(
                                    "UPDATE v29_cordis.operator_approvals SET consumed_boundary_ref=%s "
                                    "WHERE approval_ref=%s", (str(boundary_row[0]), approval_ref))
                                if cursor.rowcount != 1:
                                    raise RuntimeError("approval fixture failed to consume exact boundary")
                            boot_v2.commit()

                    transport = native.PermitAuthorityTransport(conn)
                    transport.after_commit_hook = insert_approval_after_create
                    driver = native.NativeOwnerExecute(transport)
                    with tempfile.TemporaryDirectory(prefix="v29-owner-evidence-") as evidence_dir:
                        code, report = driver.execute(record, auth, evidence_dir, envelope)
                        yield {
                            "code": code, "report": report, "files": sorted(Path(evidence_dir).iterdir()),
                            "transport": transport, "connection": conn,
                            "execution_id": execution_id, "approval_ref": approval_ref,
                        }
                finally:
                    if conn is not None:
                        conn.close()
                    boot_v2.close()

        def run_approval_checkpoint_valid_action() -> None:
            with approval_cluster_execute(expired=False) as result:
                code = result["code"]; report = result["report"]
                conn = result["connection"]; execution_id = result["execution_id"]
                transport = result["transport"]
                check(code == 0 and report.get("stage") == "settled" and report.get("action_attempted") is True,
                      f"valid op33 approval checkpoint must continue to the original fixture action and settle: {code} {report}")
                check(len(result["files"]) == 1 and result["files"][0].is_file() and result["files"][0].stat().st_size > 0,
                      "valid op33 lane preserves exactly one offline evidence file")
                expected_order = [native.OP_CREATE_OBLIGATION, native.OP_CLAIM_CORE, native.OP_BOUNDARY_CORE,
                                  native.OP_REREAD_BOUNDARY, native.OP_CLOCK_SAMPLE, native.OP_REVALIDATE,
                                  native.OP_TXN_OPEN, native.OP_APPROVAL_CHECKPOINT, native.OP_TXN_OPEN,
                                  native.OP_RECORD_OUTCOME, native.OP_SETTLE]
                check(transport.calls == expected_order,
                      f"op33 callback order must be after revalidate/IDLE and before outcome/action settlement: {transport.calls}")
                check(transport.transactions == 9 and conn.get_transaction_status() == 0,
                      f"valid op33 adds exactly one short committed checkpoint transaction and ends IDLE: tx={transport.transactions}")
                check(scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,)) == 1,
                      "valid op33 lane preserves the single committed boundary")
                obligation = row(conn,
                                 "SELECT state, generation FROM v29_exec.external_obligations WHERE external_execution_id=%s",
                                 (execution_id,))
                check(obligation == ("settled", 6),
                      f"valid op33 lane preserves the original obligation CAS chain and never marks it resolved_not_sent: {obligation}")

        def run_approval_checkpoint_expired_no_action() -> None:
            with approval_cluster_execute(expired=True) as result:
                code = result["code"]; report = result["report"]
                conn = result["connection"]; execution_id = result["execution_id"]
                transport = result["transport"]
                check(code == 1 and report.get("stage") == "approval_checkpoint"
                      and report.get("reason") == "approval_expired" and report.get("action_attempted") is False,
                      f"expired op33 approval must fail closed before the fixture action: {code} {report}")
                check(len(result["files"]) == 0,
                      "expired op33 lane writes zero evidence files because the fixture action is never attempted")
                check(native.OP_APPROVAL_CHECKPOINT in transport.calls and native.OP_RECORD_OUTCOME not in transport.calls
                      and native.OP_SETTLE not in transport.calls,
                      f"expired op33 stops at the checkpoint and reaches neither outcome nor settlement: {transport.calls}")
                boundary = row(conn,
                               "SELECT boundary_id, ticket_digest, fence FROM v29_exec.dispatch_boundaries "
                               "WHERE execution_id=%s AND attempt=1", (execution_id,))
                check(boundary is not None and boundary[2].startswith("fence-approval-"),
                      f"expired op33 preserves the already committed boundary rather than rolling it back: {boundary}")
                execution = row(conn,
                                "SELECT core_state, outcome FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=1",
                                (execution_id,))
                check(execution is not None and execution[1] is None,
                      f"expired op33 writes no outcome for the original execution: {execution}")
                obligation = row(conn,
                                 "SELECT state, generation FROM v29_exec.external_obligations WHERE external_execution_id=%s",
                                 (execution_id,))
                check(obligation is not None and obligation[0] != "resolved_not_sent",
                      f"expired op33 must not mark the original obligation resolved_not_sent: {obligation}")

        lane_runners = (
            ("positive_execute_repeat", run_positive_execute_repeat),
            ("boundary_ack_loss", run_boundary_ack_loss),
            ("idle_guard", run_idle_guard),
            ("obligation_cas", run_obligation_cas),
            ("unprivileged_role", run_unprivileged_role),
            ("insufficient_lease", run_insufficient_lease),
            ("stale_clock", run_stale_clock),
            ("expiry_clock", run_expiry_clock),
            ("clock_rtt_in_action_bound", run_clock_rtt_in_action_bound),
            ("clock_rtt_moderate_passes", run_clock_rtt_moderate_passes),
            ("thread_affinity", run_thread_affinity),
            ("approval_checkpoint_valid_action", run_approval_checkpoint_valid_action),
            ("approval_checkpoint_expired_no_action", run_approval_checkpoint_expired_no_action),
        )
        selected_lane = os.environ.get("G3_WITNESS_LANE")
        if selected_lane:
            if not os.environ.get("G3_WITNESS_LOG"):
                raise RuntimeError("G3_WITNESS_LANE requires G3_WITNESS_LOG")
            runners = dict(lane_runners)
            if selected_lane not in runners:
                raise RuntimeError(f"unknown G3 witness lane: {selected_lane}")
            runners[selected_lane]()
        else:
            for _lane_name, runner in lane_runners:
                runner()

    _witness_terminal("passed", f"cases={CASES}")
    print(f"[passed] v29 g3 native owner; cases={CASES}; stage=G3-S6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
