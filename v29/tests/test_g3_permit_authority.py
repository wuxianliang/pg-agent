#!/usr/bin/env python3
"""Replacement G3-S6 permit-authority gate for D-G3-01.

Every counted case is behavioural.  The assertions are keyed on exact typed outcomes,
durable SQL facts, exact replay identity, rollback shape, transaction boundaries, and
recovery by reread/representation of the surviving Rust permit — never on permit ids in
SQL or source-text coincidences.
"""
from __future__ import annotations

import ctypes
import inspect
import json
import os
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import v29.migrations as migrations  # noqa: E402
from v29.exec import ledger, native  # noqa: E402

CASES = 0
OWNER_ROLE_PASSWORDLESS = "v29p_owner"


def _witness_event(event: dict) -> None:
    path = os.environ.get("G3_WITNESS_LOG")
    if not path:
        return
    payload = {"suite": "permit_authority", **event}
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
        "ledger_file": str(Path(ledger.__file__).resolve()),
        "native_file": str(Path(native.__file__).resolve()),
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
        "witness_id": f"permit:L{line}", "label": label, "passed": passed,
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


def invoke_typed(transport, op: int, request: dict, capacity: int = 65536):
    payload = ledger.canonical_json_bytes(request)
    source = ctypes.create_string_buffer(payload, len(payload))
    out = ctypes.create_string_buffer(capacity)
    code = transport.callback(int(op), source, len(payload), out, capacity)
    raw = out.value
    try:
        body = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:
        body = {"unparsed": raw.decode("utf-8", "replace")}
    return int(code), body


def boundary_request(record: dict, digest: str, owner: str, fence: str, write: bool = True):
    return {
        "schema": native.WIRE_SCHEMA, "op": native.OP_BOUNDARY_CORE,
        "execution_id": record["execution_id"], "attempt": record["attempt"],
        "ticket_digest": digest, "owner": owner, "fence": fence,
        "boundary_write": write, "obligation_generation": None,
    }


def activate_owner(connection, owner: str, fence: str, deadline_ms: int = 60000, admit_after_ms: int = 0) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) "
            "VALUES (%s,%s,1,0,%s,%s,1000)",
            (owner, fence, admit_after_ms, deadline_ms))
    connection.commit()


def retire_owner(connection, owner: str, fence: str, successor_fence: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_exec.owner_incarnations SET termination_evidence = 'terminated' "
            " WHERE owner_id = %s AND fence = %s", (owner, fence))
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) "
            "VALUES (%s,%s,2,0,0,60000,1000)", (owner, successor_fence))
    connection.commit()


def seed_record(connection, record: dict, state: str = "PLANNED") -> str:
    digest = ledger.record_ticket_digest(record)
    artifact = record["artifact_ref"]
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
            " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
            " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,NULL,NULL,0,0)",
            (record["execution_id"], record["attempt"], record["idempotency_key"], record["original_fence"],
             record["original_owner"], artifact["artifact_digest"], artifact["artifact_mode"],
             artifact["runtime_digest"], artifact["approval_id"], artifact["descriptor_digest"],
             record["input_bytes_sha256"], json.dumps(record["budget"], sort_keys=True),
             json.dumps(record["deadline"], sort_keys=True), json.dumps(record["retry_policy"], sort_keys=True),
             digest, state))
    connection.commit()
    return digest


def record_state(connection, execution_id: str, attempt: int):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT core_state, ticket_digest, updated_at_ms FROM v29_exec.execution_records "
            " WHERE execution_id=%s AND attempt=%s", (execution_id, attempt))
        row = cursor.fetchone()
    connection.rollback()
    return row


def record_core(connection, execution_id: str, attempt: int):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT core_state, ticket_digest, created_at_ms, updated_at_ms "
            "  FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=%s",
            (execution_id, attempt))
        row = cursor.fetchone()
    connection.rollback()
    return row


def boundaries(connection, execution_id: str, attempt: int):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT boundary_id, ticket_digest, fence, committed_at_ms, authorization_expiry_ms "
            "  FROM v29_exec.dispatch_boundaries WHERE execution_id=%s AND attempt=%s ORDER BY boundary_id",
            (execution_id, attempt))
        rows = cursor.fetchall()
    connection.rollback()
    return rows


def make_evidence(record: dict, boundary_id: str, observation: str, *, response_digest=None,
                  outcome_label: str = "") -> dict:
    import hashlib
    artifact = record["artifact_ref"]
    payload = (record["execution_id"] + ":" + observation + ":" + outcome_label).encode()
    return {
        "artifact_digest": artifact["artifact_digest"],
        "attempt": record["attempt"],
        "boundary_id": boundary_id,
        "cleanup_status": "verified_clean",
        "current_fence": record["original_fence"],
        "execution_id": record["execution_id"],
        "exit_code": 0 if observation.startswith("responded") else None,
        "idempotency_key": record["idempotency_key"],
        "ledger_time_interval": {"lower_bound_ms": 1, "upper_bound_ms": 2},
        "manual_debt": False,
        "monotonic_ms": 10,
        "observation": observation,
        "original_fence": record["original_fence"],
        "residual_debt": None,
        "response_digest": response_digest,
        "runtime_digest": artifact["runtime_digest"],
        "schema_version": "v25-evidence-record-v2",
        "stderr_truncated": False if observation.startswith("responded") else None,
        "signal": None,
        "ticket_digest": ledger.record_ticket_digest(record),
        "timed_out": False if observation.startswith("responded") else None,
        "wire_sha256": hashlib.sha256(payload).hexdigest(),
    }


def seed_durable_evidence(connection, evidence: dict, visibility: str = "visible") -> str:
    evidence_id = str(uuid.uuid4())
    flat = ledger.evidence_from_canonical(evidence)
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.evidence_index "
            "(evidence_id, execution_id, attempt, schema_version, idempotency_key, original_fence, current_fence, "
            " ticket_digest, boundary_id, observation, response_digest, wire_sha256, monotonic_ms, "
            " ledger_time_lower_bound_ms, ledger_time_upper_bound_ms, exit_code, signal, timed_out, stderr_truncated, "
            " cleanup_status, manual_debt, residual_debt, artifact_digest, runtime_digest, visibility, retention_class, settlement_state) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'R3 observation JSONL','pending')",
            (evidence_id, flat["execution_id"], flat["attempt"], flat["schema_version"], flat["idempotency_key"],
             flat["original_fence"], flat["current_fence"], flat["ticket_digest"], flat["boundary_id"], flat["observation"],
             flat["response_digest"], flat["wire_sha256"], flat["monotonic_ms"], flat["ledger_time_lower_bound_ms"],
             flat["ledger_time_upper_bound_ms"], flat["exit_code"], flat["signal"], flat["timed_out"], flat["stderr_truncated"],
             flat["cleanup_status"], flat["manual_debt"], flat["residual_debt"], flat["artifact_digest"], flat["runtime_digest"],
             visibility))
    connection.commit()
    return evidence_id


def seed_visible_outcome(connection, execution_id: str, attempt: int, outcome: str,
                         response_digest=None, manual=False, residual=False, evidence_refs=None) -> str:
    digest = ledger.outcome_digest(outcome, response_digest, manual, residual)
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.outcome_receipts "
            "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, manual_debt, "
            " residual_debt, evidence_refs, visible, committed_at_ms) "
            "VALUES ('outcome-' || gen_random_uuid()::text,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,true,1)",
            (execution_id, attempt, outcome, digest, response_digest, manual, residual,
             json.dumps(evidence_refs or [])))
    connection.commit()
    return digest


def main() -> int:  # noqa: C901 - one ordered behavioural gate
    global CASES
    CASES = 0
    _witness_provenance()
    registry = migrations._load_step_registry(profile="g3")
    native.build(with_custody=True)
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-permit-authority") as cluster:
        boot = cluster.connect()
        try:
            migrations._apply_registered_steps(boot, registry)
            login = OWNER_ROLE_PASSWORDLESS + uuid.uuid4().hex[:8]
            with boot.cursor() as cursor:
                cursor.execute(
                    "CREATE ROLE " + login + " LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS")
                cursor.execute("GRANT v29_exec_owner TO " + login)
            boot.commit()
        finally:
            boot.close()

        def connect():
            return cluster.connect(login=login)

        def session_for(connection):
            transport = native.PermitAuthorityTransport(connection)
            return transport, native.NativeOwnerSession(transport)

        def run_b1_stale_owner() -> None:
            # B1: a missing/wrong active incarnation is exactly stale_owner and writes nothing.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b1"
            fence = "fence-b1"
            activate_owner(conn, owner, fence)
            control = native.make_record("exec-b1-control", 1, "idem-b1-control", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(control, auth)[0] == 0, "B1 positive claim control failed")
            check(session.boundary()[0] == 0, "B1 positive boundary control failed")
            record = native.make_record("exec-b1", 1, "idem-b1", owner, fence)
            code, body = session.claim(record, native.make_auth(owner, "wrong-fence"))
            check(code == 1 and body.get("status") == "Invalid" and body.get("reason") == "stale_owner",
                  f"B1 wrong fence must be Invalid/stale_owner, saw {code} {body}")
            check(record_state(conn, "exec-b1", 1) is None, "B1 stale claim inserted an execution row")
            check(scalar(conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id='exec-b1'") == 0,
                  "B1 stale claim wrote durable state")
            session.close(); conn.close()

        def run_b2_existing_exact_attempt() -> None:
            # B2: a pre-existing exact attempt, even PLANNED, is never mass-updated into a claim.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b2"; fence = "fence-b2"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b2", 1, "idem-b2", owner, fence)
            digest = seed_record(conn, record, "PLANNED")
            before = record_state(conn, "exec-b2", 1)
            check(before is not None and before[0] == "PLANNED" and before[1] == digest,
                  "B2 exact PLANNED setup control missing")
            code, body = session.claim(record, native.make_auth(owner, fence))
            after = record_state(conn, "exec-b2", 1)
            check(code == 1 and body.get("reason") == "intent_already_exists",
                  f"B2 exact pre-existing attempt must refuse, saw {code} {body}")
            check(before == after and before[0] == "PLANNED" and before[1] == digest,
                  "B2 pre-existing PLANNED row was mass-updated")
            session.close(); conn.close()

        def run_positive_unicode_replay() -> None:
            # Positive Unicode/strict-canonical digest round trip and separate claim/boundary transactions.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-positive"; fence = "fence-positive"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-positive", 1, "idem-positive", owner, fence,
                                        byte=17, unicode_text="line\n雪")
            auth = native.make_auth(owner, fence)
            code, claim_body = session.claim(record, auth)
            expected_digest = ledger.record_ticket_digest(record)
            check(code == 0 and claim_body["facts"]["ticket_digest"] == expected_digest,
                  f"positive claim must commit the canonical ticket digest, saw {code} {claim_body}")
            check(transport.transactions == 1 and conn.get_transaction_status() == 0,
                  f"claim must be one committed transaction ending IDLE: tx={transport.transactions} status={conn.get_transaction_status()}")
            claimed = record_core(conn, "exec-positive", 1)
            check(claimed is not None and claimed[0] == "CLAIMED" and claimed[1] == expected_digest
                  and len(boundaries(conn, "exec-positive", 1)) == 0,
                  f"after the claim commit an independent reread must see CLAIMED/no boundary: {claimed}")
            code, boundary_body = session.boundary()
            check(code == 0 and boundary_body["status"] == "Committed",
                  f"positive boundary must commit, saw {code} {boundary_body}")
            check(transport.transactions == 2 and conn.get_transaction_status() == 0
                  and transport.calls[:2] == [native.OP_CLAIM_CORE, native.OP_BOUNDARY_CORE],
                  f"claim and boundary must be two separate committed IDLE transactions, saw {transport.transactions} {transport.calls}")
            stored = record_state(conn, "exec-positive", 1)
            check(stored is not None and stored[0] == "DISPATCHED" and stored[1] == expected_digest,
                  f"positive durable state must be DISPATCHED with the same digest, saw {stored}")
            with conn.cursor() as cursor:
                cursor.execute("SELECT budget FROM v29_exec.execution_records WHERE execution_id='exec-positive' AND attempt=1")
                check(cursor.fetchone()[0]["label"] == "line\n雪", "Unicode/control JSON round trip changed")
            boundary_rows = boundaries(conn, "exec-positive", 1)
            check(len(boundary_rows) == 1, f"positive flow must commit exactly one boundary receipt: {boundary_rows}")
            first_boundary = boundary_rows[0]
            check(first_boundary[1] == expected_digest and first_boundary[2] == fence
                  and first_boundary[3] == int(boundary_body["facts"]["committed_at_ms"])
                  and first_boundary[4] == int(boundary_body["facts"]["authorization_expiry_ms"]),
                  f"boundary receipt must bind the claim digest/fence and exact committed/expiry values: {first_boundary} {boundary_body}")
            with conn.cursor() as cursor:
                cursor.execute("SELECT created_at_ms FROM v29_exec.execution_records WHERE execution_id='exec-positive' AND attempt=1")
                created_ms = int(cursor.fetchone()[0])
            conn.rollback()
            expiry_ms = created_ms + 60000
            check(int(claim_body["facts"]["authorization_expiry_ms"]) == expiry_ms
                  and first_boundary[4] == expiry_ms,
                  f"expiry must be derived from original claim created_at plus original policy: created={created_ms} boundary={first_boundary}")
            check(not ledger.PermitSqlAdapter._authorization_expired(expiry_ms, expiry_ms)
                  and ledger.PermitSqlAdapter._authorization_expired(expiry_ms, expiry_ms + 1),
                  "same-fixture controlled integer samples must make expiry equality live and expiry+1 expired")

            # B9: even after owner rotation, a fresh transaction replay of the same consumed
            # permit reads and returns the exact stored receipt; replay precedes fence/time.
            retire_owner(conn, owner, fence, "fence-positive-next")
            code, replay = session.boundary()
            again = boundaries(conn, "exec-positive", 1)
            check(code == 4 and replay["status"] == "Replay" and replay["facts"]["boundary_id"] == first_boundary[0]
                  and len(again) == 1 and again[0] == first_boundary,
                  f"B9 fresh-transaction replay must return exact original receipt without another row: {code} {replay} {again}")
            session.close(); conn.close()

        def run_b3_occupied_port() -> None:
            # B3: an occupied port refuses a second claim before touching SQL; the first permit remains usable.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b3"; fence = "fence-b3"
            activate_owner(conn, owner, fence)
            record_a = native.make_record("exec-b3-a", 1, "idem-b3-a", owner, fence)
            record_b = native.make_record("exec-b3-b", 1, "idem-b3-b", owner, fence)
            auth = native.make_auth(owner, fence)
            first = session.claim(record_a, auth)
            callbacks_before = list(transport.calls)
            second = session.claim(record_b, auth)
            check(first[0] == 0 and second[0] == 1 and second[1].get("reason") == "outstanding_claim"
                  and transport.calls == callbacks_before,
                  f"B3 occupied-port claim must be local Invalid with no extra SQL callback: {first} {second} {transport.calls}")
            check(session.boundary()[1].get("status") == "Committed", "B3 first permit could not be used after refusal")
            session.close(); conn.close()

        def run_b4_cross_thread_duplicate() -> None:
            # B4: cross-thread duplicate claim competition has exactly one acknowledged winner.
            owner = "owner-b4"; fence = "fence-b4"
            setup = connect()
            activate_owner(setup, owner, fence)
            setup.close()
            shared = native.make_record("exec-b4", 1, "idem-b4", owner, fence)
            outcomes = []
            worker_errors = []
            def claim_worker():
                c = connect()
                t, s = session_for(c)
                try:
                    outcomes.append(s.claim(shared, native.make_auth(owner, fence)))
                except BaseException as exc:
                    worker_errors.append(exc)
                finally:
                    s.close(); c.close()
            threads = [threading.Thread(target=claim_worker), threading.Thread(target=claim_worker)]
            for thread in threads: thread.start()
            for thread in threads: thread.join()
            check(not worker_errors, f"B4 worker setup failed: {worker_errors}")
            statuses = sorted(body.get("status") for _code, body in outcomes)
            reasons = sorted(str(body.get("reason")) for _code, body in outcomes)
            check(statuses == ["Committed", "Invalid"]
                  and any(reason in ("intent_already_exists", "identity_conflict") for reason in reasons),
                  f"B4 cross-thread double claim must have one winner and one typed duplicate refusal: {outcomes}")
            conn = connect()
            check(scalar(conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id='exec-b4'") == 1
                  and scalar(conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id='exec-b4' AND attempt=1 AND ticket_digest=%s",
                             (ledger.record_ticket_digest(shared),)) == 1,
                  "B4 duplicate claim wrote more than one execution row or changed the canonical ticket")
            conn.close()

        def run_distinct_physical_attempt() -> None:
            # A policy-approved second physical attempt is a distinct exact PK, not an overwrite.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-attempts"; fence = "fence-attempts"
            activate_owner(conn, owner, fence)
            auth = native.make_auth(owner, fence)
            one = native.make_record("exec-attempts", 1, "same-key", owner, fence)
            two = native.make_record("exec-attempts", 2, "same-key", owner, fence)
            check(session.claim(one, auth)[0] == 0 and session.boundary()[0] == 0, "first attempt setup failed")
            code, body = session.claim(two, auth)
            check(code == 0 and body["facts"]["attempt"] == 2,
                  f"second policy-approved attempt must be insertable under its exact PK: {code} {body}")
            check(scalar(conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id='exec-attempts'") == 2,
                  "second physical attempt overwrote or duplicated the first")
            session.close(); conn.close()

        def run_b5_missing_rust_permit() -> None:
            # B5: boundary before a Rust claim/permit is a conflict and emits no SQL callback/write.
            conn = connect()
            transport, session = session_for(conn)
            before = list(transport.calls)
            code, body = session.boundary()
            check(code == 2 and body.get("reason") == "missing_rust_permit" and transport.calls == before
                  and scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id='none'") == 0,
                  f"B5 boundary before claim must fail before SQL: {code} {body} {transport.calls}")

            owner = "owner-b5-sql"; fence = "fence-b5-sql"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b5-sql", 1, "idem-b5-sql", owner, fence)
            digest = seed_record(conn, record, "PLANNED")
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_exec.execution_records "
                    "SET created_at_ms=floor(extract(epoch from clock_timestamp()) * 1000)::bigint, "
                    "    updated_at_ms=created_at_ms "
                    "WHERE execution_id='exec-b5-sql' AND attempt=1")
            conn.commit()
            request = boundary_request(record, digest, owner, fence, True)
            sql_code, sql_body = invoke_typed(transport, native.OP_BOUNDARY_CORE, request)
            check(sql_code > 0 and sql_body.get("status") == "Conflict" and sql_body.get("reason") == "state_conflict"
                  and record_state(conn, "exec-b5-sql", 1)[0] == "PLANNED"
                  and len(boundaries(conn, "exec-b5-sql", 1)) == 0,
                  f"B5 lower SQL PLANNED row must refuse first write without a CLAIMED guard bypass: {sql_code} {sql_body}")
            session.close(); conn.close()

        def run_b6_retired_fence() -> None:
            # B6: retirement before boundary is exactly stale_fence and rolls back the transition.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b6"; fence = "fence-b6"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b6", 1, "idem-b6", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0, "B6 claim setup failed")
            retire_owner(conn, owner, fence, "fence-b6-next")
            code, body = session.boundary()
            state = record_state(conn, "exec-b6", 1)
            check(code == 2 and body.get("reason") == "stale_fence" and state[0] == "CLAIMED"
                  and len(boundaries(conn, "exec-b6", 1)) == 0,
                  f"B6 stale fence must conflict with no partial boundary: {code} {body} {state}")
            session.close(); conn.close()

        def run_b7_expired_authorization() -> None:
            # B7: move the stored SQL claim sample backwards deterministically; no wall-clock sleep.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b7"; fence = "fence-b7"
            activate_owner(conn, owner, fence, deadline_ms=1)
            record = native.make_record("exec-b7", 1, "idem-b7", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0, "B7 claim setup failed")
            before = record_core(conn, "exec-b7", 1)
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_exec.execution_records "
                    "   SET created_at_ms = created_at_ms - 2 "
                    " WHERE execution_id='exec-b7' AND attempt=1 "
                    " RETURNING created_at_ms")
                controlled_created_ms = int(cursor.fetchone()[0])
            conn.commit()
            controlled_expiry_ms = controlled_created_ms + 1
            controlled_now_ms = int(scalar(conn, "SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint"))
            check(before is not None and controlled_created_ms == int(before[2]) - 2
                  and ledger.PermitSqlAdapter._authorization_expired(controlled_expiry_ms, controlled_now_ms),
                  f"B7 controlled SQL sample must be strictly expired without sleep: before={before} expiry={controlled_expiry_ms} now={controlled_now_ms}")
            code, body = session.boundary()
            state = record_state(conn, "exec-b7", 1)
            check(code == 2 and body.get("reason") == "authorization_expired" and state[0] == "CLAIMED"
                  and int(record_core(conn, "exec-b7", 1)[2]) == controlled_created_ms
                  and len(boundaries(conn, "exec-b7", 1)) == 0,
                  f"B7 expiry must conflict with rollback: {code} {body} {state}")
            session.close(); conn.close()

        def run_b8_digest_corruption() -> None:
            # B8: durable ticket-digest mismatch is a conflict; no boundary or transition is exposed.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b8"; fence = "fence-b8"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b8", 1, "idem-b8", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0, "B8 claim setup failed")
            wrong = "0" * 64
            with conn.cursor() as cursor:
                cursor.execute("UPDATE v29_exec.execution_records SET ticket_digest=%s WHERE execution_id='exec-b8' AND attempt=1", (wrong,))
            conn.commit()
            code, body = session.boundary()
            state = record_state(conn, "exec-b8", 1)
            check(code == 3 and body.get("status") == "Corrupt" and body.get("reason") == "ticket_digest_mismatch"
                  and state[0] == "CLAIMED" and len(boundaries(conn, "exec-b8", 1)) == 0,
                  f"B8 durable digest corruption must be distinct corruption with no write: {code} {body} {state}")
            session.close(); conn.close()

        def run_b10_dispatched_reread() -> None:
            # B10: separate committed transactions make CLAIMED, then DISPATCHED plus exactly one receipt visible.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b10"; fence = "fence-b10"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b10", 1, "idem-b10", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and transport.transactions == 1
                  and conn.get_transaction_status() == 0, "B10 claim setup failed or did not end IDLE")
            intermediate = record_core(conn, "exec-b10", 1)
            check(intermediate is not None and intermediate[0] == "CLAIMED"
                  and intermediate[1] == ledger.record_ticket_digest(record)
                  and len(boundaries(conn, "exec-b10", 1)) == 0,
                  f"B10 observer between transactions must see exact CLAIMED row and no boundary: {intermediate}")
            code, committed = session.boundary()
            check(code == 0 and committed.get("status") == "Committed" and transport.transactions == 2
                  and conn.get_transaction_status() == 0,
                  f"B10 boundary setup must be a second committed IDLE transaction: {code} {committed}")
            reread_record = session.reread_record("exec-b10", 1)[1]
            reread_boundary = session.reread_boundary("exec-b10", 1)[1]
            boundary_projection = {key: reread_boundary["facts"].get(key) for key in committed["facts"]}
            stored = record_core(conn, "exec-b10", 1)
            rows = boundaries(conn, "exec-b10", 1)
            expected_expiry = int(stored[2]) + 60000 if stored is not None else None
            check(len(rows) == 1 and stored is not None and stored[0] == "DISPATCHED"
                  and rows[0][1] == ledger.record_ticket_digest(record)
                  and rows[0][3] == int(committed["facts"]["committed_at_ms"])
                  and rows[0][4] == expected_expiry,
                  f"B10 durable receipt count/content must match exact transition, digest, time and derived expiry: {stored} {rows} {committed}")
            check(reread_record["facts"]["core_state"] == "DISPATCHED"
                  and boundary_projection == committed["facts"]
                  and reread_boundary["facts"]["record"] == record,
                  f"B10 fresh rereads must expose exact DISPATCHED/boundary facts: {reread_record} {reread_boundary} {committed}")
            session.close(); conn.close()

        def run_b11_claim_ack_loss() -> None:
            # B11: claim ACK loss is Unknown, durable CLAIMED exists, no permit was issued, and retry is refused.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b11"; fence = "fence-b11"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b11", 1, "idem-b11", owner, fence)
            auth = native.make_auth(owner, fence)
            transport.lose_next_ack(native.OP_CLAIM_CORE)
            code, body = session.claim(record, auth)
            state = record_state(conn, "exec-b11", 1)
            check(code == 3 and state is not None and state[0] == "CLAIMED",
                  f"B11 lost claim ACK must stay Unknown with durable CLAIMED row: {code} {body} {state}")
            retry = session.claim(record, auth)
            check(retry[0] == 1 and retry[1].get("reason") == "intent_already_exists",
                  f"B11 post-ACK-loss duplicate claim must be refused, saw {retry}")
            session.close(); conn.close()

        def run_b12_boundary_ack_loss() -> None:
            # B12: boundary ACK loss stays Unknown; the surviving permit replays the exact stored receipt.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-b12"; fence = "fence-b12"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-b12", 1, "idem-b12", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0, "B12 claim setup failed")
            transport.lose_next_ack(native.OP_BOUNDARY_CORE)
            code, body = session.boundary()
            stored = boundaries(conn, "exec-b12", 1)
            check(code == 3 and len(stored) == 1 and record_state(conn, "exec-b12", 1)[0] == "DISPATCHED",
                  f"B12 lost boundary ACK must be Unknown but durable: {code} {body} {stored}")
            code, replay = session.boundary()
            recovery_request = json.loads(transport.requests[-1])
            check(code == 4 and replay["facts"]["boundary_id"] == stored[0][0]
                  and recovery_request.get("boundary_write") is False
                  and len(boundaries(conn, "exec-b12", 1)) == 1,
                  f"B12 same surviving permit must recover exact read-only replay, saw {code} {replay} {recovery_request}")
            session.close(); conn.close()

        def run_b13_inflight_lock() -> None:
            # B13a: a real winner pauses after provisional boundary writes but before COMMIT.
            # A real callback contending for the same row sees typed boundary_in_progress,
            # while an observer sees no uncommitted receipt.  Release yields one receipt/replay.
            owner = "owner-b13"; fence = "fence-b13"
            setup = connect()
            activate_owner(setup, owner, fence)
            setup.close()
            record = native.make_record("exec-b13", 1, "idem-b13", owner, fence)
            auth = native.make_auth(owner, fence)
            digest = ledger.record_ticket_digest(record)
            winner_ready = threading.Event()
            release_winner = threading.Event()
            winner_result = []
            def winner_thread():
                conn = connect()
                transport, session = session_for(conn)
                def hold_at_boundary_commit(op):
                    if op == native.OP_BOUNDARY_CORE:
                        winner_ready.set()
                        return release_winner.wait(timeout=5)
                    return True
                transport.before_commit_hook = hold_at_boundary_commit
                try:
                    winner_result.append(("claim", session.claim(record, auth)))
                    winner_result.append(("boundary", session.boundary()))
                    winner_result.append(("replay", session.boundary()))
                finally:
                    session.close(); conn.close()
            thread = threading.Thread(target=winner_thread)
            thread.start()
            check(winner_ready.wait(timeout=5), "B13 winner did not reach pre-COMMIT with real writes")
            competitor = connect()
            competitor_transport = native.PermitAuthorityTransport(competitor)
            request = boundary_request(record, digest, owner, fence, True)
            conflict_len, conflict_body = invoke_typed(competitor_transport, native.OP_BOUNDARY_CORE, request)
            competitor_idle = competitor.get_transaction_status() == 0
            visible_before_release = boundaries(competitor, "exec-b13", 1)
            check(conflict_len > 0 and conflict_body.get("status") == "Conflict"
                  and conflict_body.get("reason") == "boundary_in_progress"
                  and competitor_idle and competitor_transport.transactions == 0
                  and len(visible_before_release) == 0,
                  f"B13 contending real callback must classify the in-flight lock and roll back IDLE with no visible row: {conflict_len} {conflict_body} {visible_before_release}")
            competitor.close()
            release_winner.set()
            thread.join(timeout=5)
            check(not thread.is_alive(), "B13 winner did not finish after release")
            results = dict(winner_result)
            conn = connect()
            rows = boundaries(conn, "exec-b13", 1)
            check(results["claim"][0] == 0 and results["boundary"][0] == 0 and len(rows) == 1
                  and results["replay"][0] == 4 and results["replay"][1]["facts"]["boundary_id"] == rows[0][0],
                  f"B13 winner must commit exactly one boundary and fresh replay must match: {results} {rows}")
            conn.close()

            # B13b: a valid Rust-held permit reaches the same verified 55P03 mapping when a
            # test-local external transaction holds the attempt row.  The exact conflict is
            # rearmable once; release then permits the legitimate first write, still with one receipt.
            conn = connect()
            transport, session = session_for(conn)
            owner2 = "owner-b13-valid"; fence2 = "fence-b13-valid"
            activate_owner(conn, owner2, fence2)
            valid_record = native.make_record("exec-b13-valid", 1, "idem-b13-valid", owner2, fence2)
            valid_auth = native.make_auth(owner2, fence2)
            check(session.claim(valid_record, valid_auth)[0] == 0, "B13 valid-permit claim setup failed")
            locker = connect()
            with locker.cursor() as cursor:
                cursor.execute(
                    "SELECT 1 FROM v29_exec.execution_records WHERE execution_id='exec-b13-valid' AND attempt=1 FOR UPDATE")
                locked = cursor.fetchone()
            check(locked is not None, "B13 external lock setup missing the claimed row")
            code, body = session.boundary()
            idle_after_conflict = conn.get_transaction_status() == 0
            lock_request = json.loads(transport.requests[-1])
            state_after_conflict = record_state(conn, "exec-b13-valid", 1)
            rows_after_conflict = boundaries(conn, "exec-b13-valid", 1)
            check(code == 2 and body.get("status") == "Conflict" and body.get("reason") == "boundary_in_progress"
                  and idle_after_conflict and lock_request.get("boundary_write") is True
                  and state_after_conflict[0] == "CLAIMED" and len(rows_after_conflict) == 0,
                  f"B13 valid permit must export exact 2/Conflict/boundary_in_progress after verified rollback/IDLE: {code} {body} {state_after_conflict}")
            locker.rollback(); locker.close()
            code, committed = session.boundary()
            committed_rows = boundaries(conn, "exec-b13-valid", 1)
            check(code == 0 and committed.get("status") == "Committed" and len(committed_rows) == 1
                  and record_state(conn, "exec-b13-valid", 1)[0] == "DISPATCHED"
                  and conn.get_transaction_status() == 0,
                  f"B13 released exact lock lane must permit one legitimate first write: {code} {committed} {committed_rows}")
            code, replay = session.boundary()
            replay_request = json.loads(transport.requests[-1])
            check(code == 4 and replay.get("status") == "Replay" and replay_request.get("boundary_write") is False
                  and len(boundaries(conn, "exec-b13-valid", 1)) == 1,
                  f"B13 first write must then be exact read-only replay with no second durable boundary: {code} {replay} {replay_request}")
            session.close(); conn.close()

            # Contrast: a non-lock pre-commit fault is not a broad rearm.  The permit is
            # recovery-only, so a rewrite is refused even though SQL rollback is definite.
            conn = connect()
            transport, session = session_for(conn)
            owner3 = "owner-b13-nonlock"; fence3 = "fence-b13-nonlock"
            activate_owner(conn, owner3, fence3)
            nonlock_record = native.make_record("exec-b13-nonlock", 1, "idem-b13-nonlock", owner3, fence3)
            nonlock_auth = native.make_auth(owner3, fence3)
            check(session.claim(nonlock_record, nonlock_auth)[0] == 0, "B13 non-lock claim setup failed")
            transport.before_commit_hook = lambda op: False if op == native.OP_BOUNDARY_CORE else True
            code, body = session.boundary()
            check(code == 2 and body.get("reason") == "pre_commit_fault"
                  and record_state(conn, "exec-b13-nonlock", 1)[0] == "CLAIMED"
                  and len(boundaries(conn, "exec-b13-nonlock", 1)) == 0,
                  f"B13 non-lock rollback contrast must be definite and zero-write: {code} {body}")
            transport.before_commit_hook = None
            code, body = session.boundary()
            check(code == 2 and body.get("reason") == "missing_outstanding_authority"
                  and len(boundaries(conn, "exec-b13-nonlock", 1)) == 0,
                  f"B13 non-lock failure must not broadly rearm first-write authority: {code} {body}")
            session.close(); conn.close()

        def run_b16_missing_reread() -> None:
            # B16: a missing reread is typed absence, not corruption.
            conn = connect()
            transport, session = session_for(conn)
            code, body = session.reread_record("exec-absent", 1)
            check(code == 0 and body.get("status") == "Missing",
                  f"B16 missing record reread must be Ok(None)-shaped, saw {code} {body}")
            code, body = session.reread_boundary("exec-absent", 1)
            check(code == 0 and body.get("status") == "Missing",
                  f"B16 missing boundary reread must be Ok(None)-shaped, saw {code} {body}")
            session.close(); conn.close()

        def run_precommit_rollback() -> None:
            # Pre-commit failure after real SQL writes rolls back atomically; retry then succeeds once.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-precommit"; fence = "fence-precommit"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-precommit", 1, "idem-precommit", owner, fence)
            auth = native.make_auth(owner, fence)
            transport.before_commit_hook = lambda op: False if op == native.OP_CLAIM_CORE else True
            code, body = session.claim(record, auth)
            check(code == 2 and body.get("reason") == "pre_commit_fault" and record_state(conn, "exec-precommit", 1) is None,
                  f"pre-commit claim failure must be a definite no-write conflict with zero durable rows: {code} {body}")
            transport.before_commit_hook = None
            check(session.claim(record, auth)[0] == 0, "pre-commit claim retry did not succeed")
            transport.before_commit_hook = lambda op: False if op == native.OP_BOUNDARY_CORE else True
            code, body = session.boundary()
            check(code == 2 and body.get("reason") == "pre_commit_fault" and record_state(conn, "exec-precommit", 1)[0] == "CLAIMED"
                  and len(boundaries(conn, "exec-precommit", 1)) == 0,
                  f"pre-commit boundary failure must be a definite no-write witness: {code} {body}")
            transport.before_commit_hook = None
            code, readonly = session.boundary()
            check(code == 2 and readonly.get("reason") == "missing_outstanding_authority"
                  and len(boundaries(conn, "exec-precommit", 1)) == 0,
                  f"after a definite pre-commit rollback the demoted permit must be recovery-only, not a rewrite: {code} {readonly}")
            session.close(); conn.close()

        def run_revalidate_freshness() -> None:
            # Revalidate positive: exact stored boundary expiry is returned for the fresh dispatch.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-revalidate"; fence = "fence-revalidate"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-revalidate", 1, "idem-revalidate", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0, "revalidate claim setup failed")
            committed = session.boundary()[1]
            state_before = record_state(conn, "exec-revalidate", 1)
            code, body = session.revalidate(record, auth)
            check(code == 0 and body["status"] == "Valid"
                  and body["facts"]["authorization_expiry_ms"] == committed["facts"]["authorization_expiry_ms"]
                  and record_state(conn, "exec-revalidate", 1) == state_before,
                  f"positive revalidate must return exact expiry without rewriting state: {code} {body}")

            # B14: revalidate with a retired fence is exactly stale_owner and writes nothing.
            retire_owner(conn, owner, fence, "fence-revalidate-next")
            code, body = session.revalidate(record, native.make_auth(owner, fence))
            check(code == 1 and body.get("reason") == "stale_owner"
                  and record_state(conn, "exec-revalidate", 1) == state_before,
                  f"B14 stale revalidate must be exact and zero-write: {code} {body}")
            session.close(); conn.close()

        def run_reconcile_empty_debt() -> None:
            # Reconcile with no evidence adopts send_uncertain as debt, never success; repeat is adopted without duplicate debt.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-reconcile-empty"; fence = "fence-reconcile-empty"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-reconcile-empty", 1, "idem-reconcile-empty", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "empty reconcile setup failed")
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.reconcile(identity, auth, [])
            state = record_state(conn, "exec-reconcile-empty", 1)
            debts = scalar(conn, "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id='exec-reconcile-empty'")
            check(code == 0 and body["status"] == "Debt" and state[0] == "RECEIPTED" and debts == 1
                  and scalar(conn, "SELECT outcome FROM v29_exec.execution_records WHERE execution_id='exec-reconcile-empty' AND attempt=1") == "send_uncertain",
                  f"missing evidence must become send_uncertain debt with durable receipt facts: {code} {body} {state}")
            code, repeat = session.reconcile(identity, auth, [])
            check(code == 0 and repeat["status"] == "Adopted"
                  and scalar(conn, "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id='exec-reconcile-empty'") == 1,
                  f"repeat empty reconcile must be idempotent without duplicate debt: {code} {repeat}")
            session.close(); conn.close()

        def run_settle_receipt_conflict() -> None:
            # Reconcile typed durable responded evidence, then settle positive and replay exact stored receipt.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-settle"; fence = "fence-settle"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-settle", 1, "idem-settle", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "settle dispatch setup failed")
            boundary_id = boundaries(conn, "exec-settle", 1)[0][0]
            response_digest = "ab" * 32
            evidence = make_evidence(record, boundary_id, "responded_ok", response_digest=response_digest)
            evidence_id = seed_durable_evidence(conn, evidence)
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, reconciled = session.reconcile(identity, auth, [evidence])
            outcome_digest = ledger.outcome_digest("responded_ok", response_digest, False, False)
            state = record_state(conn, "exec-settle", 1)
            check(code == 0 and reconciled["status"] == "Adopted" and state[0] == "RECEIPTED",
                  f"typed durable evidence must reconcile to RECEIPTED: {code} {reconciled} {state}")
            code, settled = session.settle(identity, auth, "responded_ok", outcome_digest)
            first_receipt = dict(settled.get("facts", {}))
            check(code == 0 and settled["status"] == "Committed" and record_state(conn, "exec-settle", 1)[0] == "SETTLED",
                  f"positive settle must commit: {code} {settled}")
            code, replay = session.settle(identity, auth, "responded_ok", outcome_digest)
            check(code == 4 and replay["status"] == "Replay" and replay["facts"] == first_receipt,
                  f"settle replay must return exact stored receipt: {code} {replay} {first_receipt}")

            # B15: a different outcome/digest for the same original identity conflicts without rewriting settlement.
            wrong_digest = ledger.outcome_digest("responded_error", None, False, False)
            code, mismatch = session.settle(identity, auth, "responded_error", wrong_digest)
            check(code == 2 and mismatch.get("reason") in ("settle_outcome_conflict", "settle_outcome_mismatch")
                  and record_state(conn, "exec-settle", 1)[0] == "SETTLED",
                  f"B15 outcome mismatch must conflict without rewrite: {code} {mismatch}")
            same_wrong_digest = ledger.outcome_digest("responded_ok", None, True, False)
            code, wrong_same = session.settle(identity, auth, "responded_ok", same_wrong_digest)
            check(code == 2 and wrong_same.get("reason") in ("settle_outcome_conflict", "settle_outcome_mismatch"),
                  f"B15 same outcome with wrong digest must conflict: {code} {wrong_same}")
            wrong_identity = dict(identity)
            wrong_identity["idempotency_key"] = "wrong-key"
            code, wrong_id = session.settle(wrong_identity, auth, "responded_ok", outcome_digest)
            check(code == 2 and wrong_id.get("reason") == "original_identity_conflict",
                  f"original identity mismatch must be exact conflict: {code} {wrong_id}")

            # Settled late evidence is debt/annotation only; the outcome is immutable.
            late = make_evidence(record, boundary_id, "responded_error", response_digest="12" * 32, outcome_label="late")
            seed_durable_evidence(conn, late)
            outcome_before = record_state(conn, "exec-settle", 1)
            debt_before = scalar(conn, "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id='exec-settle'")
            code, late_result = session.reconcile(identity, auth, [late])
            outcome_after = record_state(conn, "exec-settle", 1)
            debt_after = scalar(conn, "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id='exec-settle'")
            check(code == 0 and late_result["status"] == "Debt" and outcome_before == outcome_after and debt_after == debt_before + 1,
                  f"settled late evidence must append debt without outcome rewrite: {code} {late_result} {outcome_after}")
            session.close(); conn.close()

        def run_missing_visible_receipt() -> None:
            # A receipted row without the visible receipt cannot settle.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-missing-receipt"; fence = "fence-missing-receipt"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-missing-receipt", 1, "idem-missing-receipt", owner, fence)
            auth = native.make_auth(owner, fence)
            seed_record(conn, record, "CLAIMED")
            digest = ledger.record_ticket_digest(record)
            missing_digest = ledger.outcome_digest("responded_ok", None, False, False)
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE v29_exec.execution_records SET core_state='RECEIPTED', outcome='responded_ok', outcome_digest=%s "
                    "WHERE execution_id='exec-missing-receipt' AND attempt=1", (missing_digest,))
            conn.commit()
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, missing = session.settle(identity, auth, "responded_ok", missing_digest)
            check(code == 2 and missing.get("reason") == "outcome_receipt_missing"
                  and record_state(conn, "exec-missing-receipt", 1)[0] == "RECEIPTED",
                  f"missing visible receipt must block settlement without mutation: {code} {missing}")
            session.close(); conn.close()

        def run_settle_ack_loss() -> None:
            response_digest = "ab" * 32

            # Settle ACK loss is Unknown with durable settlement; re-presentation returns exact Replay.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-settle-ack"; fence = "fence-settle-ack"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-settle-ack", 1, "idem-settle-ack", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "settle ACK setup failed")
            boundary_id = boundaries(conn, "exec-settle-ack", 1)[0][0]
            evidence = make_evidence(record, boundary_id, "responded_ok", response_digest=response_digest)
            seed_durable_evidence(conn, evidence)
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            check(session.reconcile(identity, auth, [evidence])[1]["status"] == "Adopted", "settle ACK reconcile setup failed")
            outcome_digest = ledger.outcome_digest("responded_ok", response_digest, False, False)
            transport.lose_next_ack(native.OP_SETTLE)
            code, lost = session.settle(identity, auth, "responded_ok", outcome_digest)
            check(code == 3 and record_state(conn, "exec-settle-ack", 1)[0] == "SETTLED",
                  f"settle ACK loss must be Unknown with durable settlement: {code} {lost}")
            code, first_replay = session.settle(identity, auth, "responded_ok", outcome_digest)
            code2, second_replay = session.settle(identity, auth, "responded_ok", outcome_digest)
            check(code == 4 and code2 == 4 and first_replay["facts"] == second_replay["facts"],
                  f"settle recovery replay must be exact and stable: {first_replay} {second_replay}")
            session.close(); conn.close()

        def run_conflicting_evidence() -> None:
            # Conflicting responded evidence is send_uncertain debt, not either response.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-conflict-ev"; fence = "fence-conflict-ev"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-conflict-ev", 1, "idem-conflict-ev", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "conflicting evidence setup failed")
            boundary_id = boundaries(conn, "exec-conflict-ev", 1)[0][0]
            ev_ok = make_evidence(record, boundary_id, "responded_ok", response_digest="cd" * 32, outcome_label="ok")
            ev_err = make_evidence(record, boundary_id, "responded_error", response_digest="ef" * 32, outcome_label="err")
            seed_durable_evidence(conn, ev_ok); seed_durable_evidence(conn, ev_err)
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.reconcile(identity, auth, [ev_ok, ev_err])
            with conn.cursor() as cursor:
                cursor.execute("SELECT outcome FROM v29_exec.execution_records WHERE execution_id='exec-conflict-ev' AND attempt=1")
                outcome = cursor.fetchone()[0]
            conn.rollback()
            check(code == 0 and body["status"] == "Debt" and outcome == "send_uncertain",
                  f"conflicting evidence must degrade to send_uncertain debt: {code} {body} {outcome}")
            session.close(); conn.close()

        def run_nondurable_evidence() -> None:
            response_digest = "ab" * 32

            # Supplied but non-durable evidence is not authority and causes a zero-write conflict.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-nondurable"; fence = "fence-nondurable"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-nondurable", 1, "idem-nondurable", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "non-durable evidence setup failed")
            boundary_id = boundaries(conn, "exec-nondurable", 1)[0][0]
            evidence = make_evidence(record, boundary_id, "responded_ok", response_digest=response_digest)
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.reconcile(identity, auth, [evidence])
            check(code == 2 and body.get("reason") == "evidence_not_durable"
                  and record_state(conn, "exec-nondurable", 1)[0] == "DISPATCHED",
                  f"non-durable supplied evidence must not be trusted: {code} {body}")
            session.close(); conn.close()

        def run_known_not_sent() -> None:
            # KnownNotSent settles only with legitimate visible pre-dispatch evidence; missing proof is not proof.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-not-sent"; fence = "fence-not-sent"
            activate_owner(conn, owner, fence)
            auth = native.make_auth(owner, fence)
            good = native.make_record("exec-not-sent-good", 1, "idem-not-sent-good", owner, fence)
            check(session.claim(good, auth)[0] == 0, "known-not-sent claim setup failed")
            ev = make_evidence(good, "", "known_not_sent")
            seed_durable_evidence(conn, ev)
            not_sent_digest = seed_visible_outcome(conn, "exec-not-sent-good", 1, "known_not_sent")
            identity = {"execution_id": good["execution_id"], "attempt": 1,
                        "original_fence": good["original_fence"], "idempotency_key": good["idempotency_key"]}
            code, body = session.settle(identity, auth, "known_not_sent", not_sent_digest)
            check(code == 0 and body["status"] == "Committed" and record_state(conn, "exec-not-sent-good", 1)[0] == "SETTLED",
                  f"legitimate pre-dispatch no-action proof must settle: {code} {body}")
            session.close()

            transport, session = session_for(conn)
            bad = native.make_record("exec-not-sent-bad", 1, "idem-not-sent-bad", owner, fence)
            check(session.claim(bad, auth)[0] == 0, "missing-proof claim setup failed")
            bad_digest = seed_visible_outcome(conn, "exec-not-sent-bad", 1, "known_not_sent")
            identity = {"execution_id": bad["execution_id"], "attempt": 1,
                        "original_fence": bad["original_fence"], "idempotency_key": bad["idempotency_key"]}
            code, body = session.settle(identity, auth, "known_not_sent", bad_digest)
            check(code == 2 and body.get("reason") == "pre_dispatch_evidence_missing"
                  and record_state(conn, "exec-not-sent-bad", 1)[0] == "CLAIMED",
                  f"missing pre-dispatch evidence must never prove not-sent: {code} {body}")
            session.close(); conn.close()

        def run_authority_confusion() -> None:
            # T1/F2: a valid but unrelated active owner/fence pair is not first-write authority.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-authority"; fence = "fence-authority"
            activate_owner(conn, owner, fence)
            activate_owner(conn, "owner-unrelated", "fence-unrelated")
            activate_owner(conn, "owner-same-fence", fence)
            record = native.make_record("exec-authority", 1, "idem-authority", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0, "authority-confusion claim setup failed")
            digest = ledger.record_ticket_digest(record)
            for confused_owner, confused_fence in (("owner-unrelated", "fence-unrelated"), ("owner-same-fence", fence)):
                request = boundary_request(record, digest, confused_owner, confused_fence, True)
                code, body = invoke_typed(transport, native.OP_BOUNDARY_CORE, request)
                check(code > 0 and body.get("status") == "Conflict" and body.get("reason") == "original_authority_mismatch",
                      f"unrelated active pair must not authorize first write: {confused_owner} {code} {body}")
            check(len(boundaries(conn, "exec-authority", 1)) == 0 and record_state(conn, "exec-authority", 1)[0] == "CLAIMED",
                  "authority-confusion probes must leave no boundary and no transition")

            # F1/F2: a valid-shaped wrong digest is a logical conflict, while a wire carrying
            # caller expiry is malformed before SQL. Neither may create or replay a boundary.
            wrong_digest_request = boundary_request(record, digest, owner, fence, True)
            wrong_digest_request["ticket_digest"] = "0" * 64
            code, body = invoke_typed(transport, native.OP_BOUNDARY_CORE, wrong_digest_request)
            check(code > 0 and body.get("status") == "Conflict" and body.get("reason") == "ticket_digest_mismatch",
                  f"wrong permit digest must be exact conflict: {code} {body}")
            forged = boundary_request(record, digest, owner, fence, True)
            forged["authorization_expiry_ms"] = str(2**62)
            tx_before = transport.transactions
            code, body = invoke_typed(transport, native.OP_BOUNDARY_CORE, forged)
            check(code > 0 and body.get("status") == "Invalid" and body.get("reason") == "malformed_request"
                  and transport.transactions == tx_before,
                  f"caller-carried expiry must be rejected by strict wire shape before a transaction: {code} {body}")
            check(len(boundaries(conn, "exec-authority", 1)) == 0,
                  "wrong digest/forged expiry probes must not write a boundary")
            session.close(); conn.close()

        def run_corrupt_association() -> None:
            # F8: tampering with the boundary's immutable association is corruption on both
            # boundary reread and revalidate, distinct from an ordinary logical conflict.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-corrupt-assoc"; fence = "fence-corrupt-assoc"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-corrupt-assoc", 1, "idem-corrupt-assoc", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "corrupt-association setup failed")
            with conn.cursor() as cursor:
                cursor.execute("UPDATE v29_exec.dispatch_boundaries SET fence='wrong-fence' WHERE execution_id='exec-corrupt-assoc' AND attempt=1")
            conn.commit()
            code, corrupt_reread = session.reread_boundary("exec-corrupt-assoc", 1)
            check(code == 3 and corrupt_reread.get("status") == "Corrupt"
                  and corrupt_reread.get("reason") == "boundary_association_mismatch",
                  f"wrong boundary fence must surface as shared-association corruption: {code} {corrupt_reread}")
            code, corrupt_revalidate = session.revalidate(record, auth)
            check(code == 3 and corrupt_revalidate.get("status") == "Corrupt"
                  and corrupt_revalidate.get("reason") == "boundary_association_mismatch",
                  f"revalidate must use the same association witness: {code} {corrupt_revalidate}")
            session.close(); conn.close()

        def run_transaction_authority() -> None:
            # T1 transaction authority: autocommit and caller-open transactions are no-SQL
            # refusals; the caller transaction is not rolled back. A session default of
            # repeatable-read is overridden and verified as READ COMMITTED inside the callback.
            conn = connect()
            owner = "owner-txn"; fence = "fence-txn"
            activate_owner(conn, owner, fence)
            transport = native.PermitAuthorityTransport(conn)
            session = native.NativeOwnerSession(transport)
            record = native.make_record("exec-txn-autocommit", 1, "idem-txn-autocommit", owner, fence)
            auth = native.make_auth(owner, fence)
            conn.autocommit = True
            code, body = session.claim(record, auth)
            check(code == 1 and body.get("reason") == "autocommit_connection"
                  and record_state(conn, "exec-txn-autocommit", 1) is None and transport.transactions == 0,
                  f"autocommit must be a no-SQL invalid refusal: {code} {body}")
            conn.autocommit = False
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1")
            before_status = conn.get_transaction_status()
            record2 = native.make_record("exec-txn-open", 1, "idem-txn-open", owner, fence)
            code, body = session.claim(record2, auth)
            check(code == 1 and body.get("reason") == "non_idle_connection"
                  and conn.get_transaction_status() == before_status and before_status != 0,
                  f"caller-open transaction must be refused without takeover or rollback: {code} {body}")
            conn.rollback()
            session.close(); conn.close()

            conn = connect()
            conn.autocommit = True
            try:
                native.PermitAuthorityTransport(conn)
                bind_failed = False
            except ValueError as exc:
                bind_failed = "autocommit" in str(exc)
            check(bind_failed, "autocommit connection must be rejected at bind")
            conn.close()

            conn = connect()
            with conn.cursor() as cursor:
                cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL REPEATABLE READ")
            conn.commit()
            transport = native.PermitAuthorityTransport(conn)
            session = native.NativeOwnerSession(transport)
            record = native.make_record("exec-txn-rc", 1, "idem-txn-rc", owner, fence)
            code, body = session.claim(record, auth)
            check(code == 0 and transport.last_transaction_isolation == "read committed",
                  f"callback must enforce and verify READ COMMITTED despite session default: {code} {body} {transport.last_transaction_isolation}")
            session.close(); conn.close()

        def run_output_capacity() -> None:
            # Pre-encoded output-capacity failure is rollback-only: no partial boundary facts.
            conn = connect()
            transport = native.PermitAuthorityTransport(conn)
            owner = "owner-capacity"; fence = "fence-capacity"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-capacity", 1, "idem-capacity", owner, fence)
            auth = native.make_auth(owner, fence)
            session = native.NativeOwnerSession(transport)
            check(session.claim(record, auth)[0] == 0, "capacity claim setup failed")
            digest = ledger.record_ticket_digest(record)
            tx_before = transport.transactions
            code, body = invoke_typed(transport, native.OP_BOUNDARY_CORE,
                                      boundary_request(record, digest, owner, fence, True), capacity=32)
            check(code == -1 and len(boundaries(conn, "exec-capacity", 1)) == 0
                  and record_state(conn, "exec-capacity", 1)[0] == "CLAIMED"
                  and transport.transactions == tx_before,
                  f"output-capacity failure must roll back all provisional boundary work: {code} {body}")
            session.close(); conn.close()

        def run_typed_evidence() -> None:
            # T2/F5: supplied evidence must equal the complete typed durable payload.  Mutating
            # any authoritative typed field is not a near-match; the caller list never becomes authority.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-typed-ev"; fence = "fence-typed-ev"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-typed-ev", 1, "idem-typed-ev", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "typed-evidence setup failed")
            boundary_id = boundaries(conn, "exec-typed-ev", 1)[0][0]
            evidence = make_evidence(record, boundary_id, "responded_ok", response_digest="aa" * 32)
            seed_durable_evidence(conn, evidence)
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            for field, value in (("monotonic_ms", 11), ("response_digest", "bb" * 32),
                                 ("original_fence", "wrong"), ("cleanup_status", "dirty"),
                                 ("artifact_digest", "00" * 32)):
                mutated = json.loads(json.dumps(evidence))
                mutated[field] = value
                code, body = session.reconcile(identity, auth, [mutated])
                check(code == 2 and body.get("reason") == "evidence_not_durable"
                      and record_state(conn, "exec-typed-ev", 1)[0] == "DISPATCHED",
                      f"typed field mismatch {field} must be zero-write evidence_not_durable: {code} {body}")
            code, body = session.reconcile(identity, auth, [evidence])
            check(code == 0 and body.get("status") == "Adopted" and record_state(conn, "exec-typed-ev", 1)[0] == "RECEIPTED",
                  f"exact complete typed payload must adopt: {code} {body}")
            session.close(); conn.close()

        def run_reduction() -> None:
            # F5 reduction: identical responded payload with different witness timestamps is
            # consistent; same status with a different response digest is authoritative conflict.
            for label, second_digest, expected_outcome, expected_status in (
                ("consistent", "cc" * 32, "responded_ok", "Adopted"),
                ("conflicting", "dd" * 32, "send_uncertain", "Debt"),
            ):
                conn = connect()
                transport, session = session_for(conn)
                owner = "owner-reduce-" + label; fence = "fence-reduce-" + label
                activate_owner(conn, owner, fence)
                record = native.make_record("exec-reduce-" + label, 1, "idem-reduce-" + label, owner, fence)
                auth = native.make_auth(owner, fence)
                check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, label + " reduction setup failed")
                boundary_id = boundaries(conn, record["execution_id"], 1)[0][0]
                first_digest = "cc" * 32
                ev1 = make_evidence(record, boundary_id, "responded_ok", response_digest=first_digest, outcome_label=label + "1")
                ev2 = make_evidence(record, boundary_id, "responded_ok", response_digest=second_digest, outcome_label=label + "2")
                ev2["monotonic_ms"] = 99
                ev2["ledger_time_interval"] = {"lower_bound_ms": 3, "upper_bound_ms": 4}
                seed_durable_evidence(conn, ev1); seed_durable_evidence(conn, ev2)
                identity = {"execution_id": record["execution_id"], "attempt": 1,
                            "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
                code, body = session.reconcile(identity, auth, [ev1, ev2])
                state = record_state(conn, record["execution_id"], 1)
                check(code == 0 and body.get("status") == expected_status and state[0] == "RECEIPTED",
                      f"{label} typed reduction must produce {expected_status}: {code} {body} {state}")
                with conn.cursor() as cursor:
                    cursor.execute("SELECT outcome FROM v29_exec.execution_records WHERE execution_id=%s AND attempt=1",
                                   (record["execution_id"],))
                    outcome = cursor.fetchone()[0]
                conn.rollback()
                check(outcome == expected_outcome,
                      f"{label} reduction outcome mismatch: {outcome} != {expected_outcome}")
                session.close(); conn.close()

        def run_hidden_evidence() -> None:
            # F5 ambiguity: a non-visible index row is not admissible evidence and cannot be
            # ignored as absence; it degrades the receipt to send_uncertain debt.
            conn = connect()
            transport, session = session_for(conn)
            owner = "owner-hidden-ev"; fence = "fence-hidden-ev"
            activate_owner(conn, owner, fence)
            record = native.make_record("exec-hidden-ev", 1, "idem-hidden-ev", owner, fence)
            auth = native.make_auth(owner, fence)
            check(session.claim(record, auth)[0] == 0 and session.boundary()[0] == 0, "hidden-evidence setup failed")
            boundary_id = boundaries(conn, "exec-hidden-ev", 1)[0][0]
            visible = make_evidence(record, boundary_id, "responded_ok", response_digest="ee" * 32, outcome_label="visible")
            hidden = make_evidence(record, boundary_id, "responded_ok", response_digest="ee" * 32, outcome_label="hidden")
            seed_durable_evidence(conn, visible)
            seed_durable_evidence(conn, hidden, visibility="unreadable")
            identity = {"execution_id": record["execution_id"], "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.reconcile(identity, auth, [visible])
            with conn.cursor() as cursor:
                cursor.execute("SELECT outcome FROM v29_exec.execution_records WHERE execution_id='exec-hidden-ev' AND attempt=1")
                outcome = cursor.fetchone()[0]
            conn.rollback()
            check(code == 0 and body.get("status") == "Debt" and outcome == "send_uncertain",
                  f"ambiguous non-visible evidence must degrade to uncertain debt: {code} {body} {outcome}")
            session.close(); conn.close()

        lane_runners = (
            ("b1_stale_owner", run_b1_stale_owner),
            ("b2_existing_exact_attempt", run_b2_existing_exact_attempt),
            ("positive_unicode_replay", run_positive_unicode_replay),
            ("b3_occupied_port", run_b3_occupied_port),
            ("b4_cross_thread_duplicate", run_b4_cross_thread_duplicate),
            ("distinct_physical_attempt", run_distinct_physical_attempt),
            ("b5_missing_rust_permit", run_b5_missing_rust_permit),
            ("b6_retired_fence", run_b6_retired_fence),
            ("b7_expired_authorization", run_b7_expired_authorization),
            ("b8_digest_corruption", run_b8_digest_corruption),
            ("b10_dispatched_reread", run_b10_dispatched_reread),
            ("b11_claim_ack_loss", run_b11_claim_ack_loss),
            ("b12_boundary_ack_loss", run_b12_boundary_ack_loss),
            ("b13_inflight_lock", run_b13_inflight_lock),
            ("b16_missing_reread", run_b16_missing_reread),
            ("precommit_rollback", run_precommit_rollback),
            ("revalidate_freshness", run_revalidate_freshness),
            ("reconcile_empty_debt", run_reconcile_empty_debt),
            ("settle_receipt_conflict", run_settle_receipt_conflict),
            ("missing_visible_receipt", run_missing_visible_receipt),
            ("settle_ack_loss", run_settle_ack_loss),
            ("conflicting_evidence", run_conflicting_evidence),
            ("nondurable_evidence", run_nondurable_evidence),
            ("known_not_sent", run_known_not_sent),
            ("authority_confusion", run_authority_confusion),
            ("corrupt_association", run_corrupt_association),
            ("transaction_authority", run_transaction_authority),
            ("output_capacity", run_output_capacity),
            ("typed_evidence", run_typed_evidence),
            ("reduction", run_reduction),
            ("hidden_evidence", run_hidden_evidence),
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
    print(f"[passed] v29 g3 permit authority; cases={CASES}; stage=G3-S6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
