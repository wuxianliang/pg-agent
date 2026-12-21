"""G3 D-G3-01a export-contract harness (E).

Exercises the real exported native ABI end-to-end against disposable scratch
PostgreSQL.  ACK-level perturbations are applied at the test-only payload seam of
the offline transport: SQL executes and commits the real write, then the response
bytes carried back across the ABI are altered.  Each row proves that a validated
Rust rejection never surfaces as exported success and that only validated facts
appear in success projections.

Output: one deterministic row per manifest case; exactly one terminal pass line.
Exit nonzero on any missing, duplicate, or failing case.
"""
from __future__ import annotations

import ctypes
import hashlib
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

WIRE = native.WIRE_SCHEMA
CASES = 0


def _witness_event(event: dict) -> None:
    path = os.environ.get("G3_WITNESS_LOG")
    if not path:
        return
    payload = {"suite": "export_contract", **event}
    with open(path, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")


def _witness_terminal(outcome: str, detail: str = "") -> None:
    _witness_event({"event": "terminal", "outcome": outcome, "detail": detail, "cases": CASES})


def _witness_provenance() -> None:
    _witness_event({
        "event": "provenance", "root": str(ROOT),
        "ledger_file": str(Path(ledger.__file__).resolve()),
        "native_file": str(Path(native.__file__).resolve()),
        "native_crate_dir": str(native.CRATE_DIR.resolve()),
        "native_library": str(native.LIBRARY.resolve()),
    })


def canonical(value) -> bytes:
    return ledger.canonical_json_bytes(value)


def load(payload: bytes) -> dict:
    return json.loads(payload.decode("utf-8"))


class MutationTransport(native.PermitAuthorityTransport):
    """Transport with per-op occurrence payload rewriting at the test-only seam."""

    def __init__(self, connection) -> None:
        super().__init__(connection)
        self._counts: dict[int, int] = {}
        self._rules: list[tuple[int, int, object]] = []
        self.payload_hook = self._hook

    def add_rule(self, op: int, mutator, occurrence: int = 1) -> None:
        self._rules.append((int(op), int(occurrence), mutator))

    def clear_rules(self) -> None:
        self._rules.clear()

    def _hook(self, op: int, payload: bytes) -> bytes:
        self._counts[op] = self._counts.get(op, 0) + 1
        n = self._counts[op]
        for rule_op, occurrence, mutator in self._rules:
            if rule_op == op and occurrence == n:
                out = mutator(payload)
                if result_is_bytes(out):
                    return out
        return payload


def result_is_bytes(value) -> bool:
    return isinstance(value, (bytes, bytearray))


def edit_facts(**changes):
    """Return a mutator that edits top-level facts keys of the typed reply."""
    def mutate(payload: bytes):
        body = load(payload)
        facts = dict(body.get("facts") or {})
        for key, value in changes.items():
            if value is _DROP:
                facts.pop(key, None)
            else:
                facts[key] = value
        body["facts"] = facts
        return canonical(body)
    return mutate


def edit_body(**changes):
    def mutate(payload: bytes):
        body = load(payload)
        body.update(changes)
        return canonical(body)
    return mutate


def raw_bytes(data: bytes):
    def mutate(_payload: bytes):
        return data
    return mutate


_DROP = object()


class CaseFailure(AssertionError):
    pass


def expect(condition: bool, detail: str) -> None:
    global CASES
    passed = bool(condition)
    line = inspect.currentframe().f_back.f_lineno
    CASES += 1
    _witness_event({
        "event": "assertion", "seq": CASES, "line": line,
        "witness_id": f"export:L{line}", "label": detail, "passed": passed,
    })
    if not passed:
        _witness_terminal("assertion_failure", detail)
        raise CaseFailure(detail)


OUTCOME_NA = "n/a"
OUTCOME_NOT_CAPTURED = "not_captured"
OUTCOME_POSITIVE_INT = "positive-int"
_CASE_OUTCOME = {}


def outcome_part(value) -> str:
    if value is None:
        return OUTCOME_NA
    text = str(value)
    return text if text else "<empty>"


def outcome_matches(expected, actual) -> bool:
    expected_code, expected_status, expected_reason = expected
    actual_code, actual_status, actual_reason = actual
    if expected_code == OUTCOME_POSITIVE_INT:
        try:
            code_matches = actual_code is not None and int(actual_code) > 0
        except (TypeError, ValueError):
            code_matches = False
    else:
        code_matches = actual_code is not None and outcome_part(actual_code) == expected_code
    status_matches = (actual_status is None if expected_status == OUTCOME_NA
                      else actual_status is not None and outcome_part(actual_status) == expected_status)
    reason_matches = (actual_reason is None if expected_reason == OUTCOME_NA
                      else actual_reason is not None and outcome_part(actual_reason) == expected_reason)
    return code_matches and status_matches and reason_matches


def begin_case_outcome(case_id: str, expected) -> None:
    _CASE_OUTCOME.clear()
    _CASE_OUTCOME.update({
        "case_id": case_id, "expected": tuple(str(part) for part in expected),
        "actual": None, "line": None, "passed": False,
    })


def capture_outcome(code, body=None, *, status=None, reason=None) -> None:
    line = inspect.currentframe().f_back.f_lineno
    if not _CASE_OUTCOME or _CASE_OUTCOME.get("case_id") is None:
        raise RuntimeError("structured outcome capture outside a manifest case")
    if _CASE_OUTCOME.get("actual") is not None:
        raise RuntimeError(f"duplicate structured outcome capture in {_CASE_OUTCOME['case_id']}")
    if isinstance(body, dict):
        if status is None:
            status = body.get("status")
        if reason is None:
            reason = body.get("reason")
    actual = (code, status, reason)
    expected = _CASE_OUTCOME["expected"]
    passed = outcome_matches(expected, actual)
    _CASE_OUTCOME.update({"actual": actual, "line": line, "passed": passed})
    _witness_event({
        "event": "outcome", "case": _CASE_OUTCOME["case_id"], "line": line,
        "expected_code": expected[0], "expected_status": expected[1], "expected_reason": expected[2],
        "actual_code": outcome_part(actual[0]), "actual_status": outcome_part(actual[1]),
        "actual_reason": outcome_part(actual[2]), "passed": passed,
    })


def finish_case_outcome():
    expected = _CASE_OUTCOME.get("expected") or (OUTCOME_NOT_CAPTURED,) * 3
    raw_actual = _CASE_OUTCOME.get("actual")
    actual = (tuple(outcome_part(part) for part in raw_actual) if raw_actual is not None
              else (OUTCOME_NOT_CAPTURED,) * 3)
    if raw_actual is None:
        return expected, actual, "structured outcome was not captured"
    if not _CASE_OUTCOME.get("passed"):
        return expected, actual, (
            "structured outcome mismatch: expected "
            f"{expected[0]}/{expected[1]}/{expected[2]} actual {actual[0]}/{actual[1]}/{actual[2]}"
        )
    return expected, actual, ""


def body_status(body: dict) -> str:
    return str(body.get("status"))


def rejection_facts_empty(body: dict) -> bool:
    return body.get("facts") == {}


def fmt(code, body) -> str:
    if isinstance(body, dict) and "status" in body:
        return f"{code}/{body.get('status')}/{body.get('reason')}"
    return f"{code}/na/{body if not isinstance(body, dict) else body.get('stage', body)}"


def activate(conn, owner: str, fence: str, deadline_ms: int = 60000) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) VALUES (%s,%s,1,0,0,%s,1000)",
            (owner, fence, deadline_ms))
    conn.commit()


def scalar(conn, sql, params=()):
    with conn.cursor() as cursor:
        cursor.execute(sql, params)
        value = cursor.fetchone()[0]
    conn.rollback()
    return value


def seed_boundary(conn, record, boundary_id, digest, committed_ms=10, expiry_ms=60000) -> None:
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.dispatch_boundaries "
            "(boundary_id, execution_id, attempt, ticket_digest, fence, committed_at_ms, authorization_expiry_ms) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)",
            (boundary_id, record["execution_id"], record["attempt"], digest,
             record["original_fence"], committed_ms, expiry_ms))
    conn.commit()


def seed_record_row(conn, record, state, outcome=None, outcome_digest=None) -> str:
    digest = ledger.record_ticket_digest(record)
    artifact = record["artifact_ref"]
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.execution_records "
            "(execution_id, attempt, idempotency_key, original_fence, original_owner, artifact_digest, "
            " artifact_mode, runtime_digest, approval_id, descriptor_digest, input_bytes_sha256, budget, "
            " deadline, retry_policy, ticket_digest, core_state, outcome, outcome_digest, created_at_ms, updated_at_ms) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s,%s,%s,%s,0,0)",
            (record["execution_id"], record["attempt"], record["idempotency_key"], record["original_fence"],
             record["original_owner"], artifact["artifact_digest"], artifact["artifact_mode"],
             artifact["runtime_digest"], artifact["approval_id"], artifact["descriptor_digest"],
             record["input_bytes_sha256"], json.dumps(record["budget"], sort_keys=True),
             json.dumps(record["deadline"], sort_keys=True), json.dumps(record["retry_policy"], sort_keys=True),
             digest, state, outcome, outcome_digest))
    conn.commit()
    return digest


def seed_visible_outcome_row(conn, record, outcome, response_digest=None, manual=False, residual=False) -> str:
    digest = ledger.outcome_digest(outcome, response_digest, manual, residual)
    with conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO v29_exec.outcome_receipts "
            "(outcome_receipt_id, execution_id, attempt, outcome, outcome_digest, response_digest, manual_debt, "
            " residual_debt, evidence_refs, visible, committed_at_ms) "
            "VALUES ('outcome-' || gen_random_uuid()::text,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,true,1)",
            (record["execution_id"], record["attempt"], outcome, digest, response_digest, manual, residual,
             json.dumps([])))
    conn.commit()
    return digest


def make_evidence_dict(record, boundary_id, observation, response_digest=None) -> dict:
    artifact = record["artifact_ref"]
    return {
        "artifact_digest": artifact["artifact_digest"], "attempt": record["attempt"],
        "boundary_id": boundary_id, "cleanup_status": "verified_clean",
        "current_fence": record["original_fence"], "execution_id": record["execution_id"],
        "exit_code": 0 if observation.startswith("responded") else None,
        "idempotency_key": record["idempotency_key"],
        "ledger_time_interval": {"lower_bound_ms": 1, "upper_bound_ms": 2},
        "manual_debt": False, "monotonic_ms": 10, "observation": observation,
        "original_fence": record["original_fence"], "residual_debt": None,
        "response_digest": response_digest, "runtime_digest": artifact["runtime_digest"],
        "schema_version": "v25-evidence-record-v2",
        "stderr_truncated": False if observation.startswith("responded") else None,
        "signal": None, "ticket_digest": ledger.record_ticket_digest(record),
        "timed_out": False if observation.startswith("responded") else None,
        "wire_sha256": hashlib.sha256((record["execution_id"] + observation).encode()).hexdigest(),
    }


def seed_evidence_row(conn, evidence, visibility="visible") -> str:
    evidence_id = str(uuid.uuid4())
    flat = ledger.evidence_from_canonical(evidence)
    with conn.cursor() as cursor:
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
    conn.commit()
    return evidence_id


class Ctx:
    """Per-case fixture factory bound to one scratch cluster/owner login."""

    def __init__(self, cluster, login):
        self.cluster = cluster
        self.login = login
        self.seq = 0

    def connect(self):
        return self.cluster.connect(login=self.login)

    def fresh(self, conn, tag):
        self.seq += 1
        suffix = f"{tag}-{self.seq}-{uuid.uuid4().hex[:8]}"
        owner = "owner-" + suffix[:40]
        fence = "fence-" + suffix[:40]
        activate(conn, owner, fence)
        execution_id = "exec-" + suffix
        record = native.make_record(execution_id, 1, "idem-" + execution_id, owner, fence)
        auth = native.make_auth(owner, fence)
        return owner, fence, execution_id, record, auth

    def session(self, conn):
        transport = MutationTransport(conn)
        return transport, native.NativeOwnerSession(transport)


def other_digest(record_digest: str) -> str:
    return hashlib.sha256(("other" + record_digest).encode()).hexdigest()


# ---------------------------------------------------------------------------
# Case implementations.  Each returns (projection, durable) strings on pass.
# ---------------------------------------------------------------------------

def case_a1_boundary_expiry_mismatch(ctx):
    """R1: real committed boundary, altered valid expiry in the ACK."""
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a1")
        transport, session = ctx.session(conn)
        try:
            code, claim = session.claim(record, auth)
            expect(code == 0 and claim.get("status") == "Committed", f"control claim failed: {code} {claim}")
            expiry = int(claim["facts"]["authorization_expiry_ms"])
            transport.add_rule(
                native.OP_BOUNDARY_CORE,
                edit_facts(authorization_expiry_ms=str(expiry + 500)))
            writes_before = [r for r in transport.requests]
            code, body = session.boundary()
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "boundary_response_unvalidated"),
                   f"altered expiry must export Unknown rejection: {code} {body}")
            expect(rejection_facts_empty(body), f"rejection must carry empty facts: {body}")
            expect("boundary_id" not in body.get("facts", {}), "no receipt projection")
            # Durable truth: exactly one boundary with the original expiry.
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
            expect(rows == 1, f"exactly one durable boundary expected, saw {rows}")
            stored_expiry = scalar(
                conn, "SELECT authorization_expiry_ms FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
            expect(int(stored_expiry) == expiry, f"durable expiry must be the original {expiry}, saw {stored_expiry}")
            # The rejection must not become a second first write.
            write_flags = [json.loads(r).get("boundary_write") for r in transport.requests
                           if '"op":21' in r.replace(" ", "") or json.loads(r).get("op") == 21]
            expect(write_flags == [True], f"only the initial first write may be requested: {write_flags}")
            return "facts={} no receipt", f"durable expiry {stored_expiry} unchanged; boundary_write trace {write_flags}"
        finally:
            session.close()
    finally:
        conn.close()


def case_a2_claim_ticket_mismatch(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a2claim")
        transport, session = ctx.session(conn)
        try:
            transport.add_rule(native.OP_CLAIM_CORE, edit_facts(ticket_digest=other_digest("0" * 64)))
            code, body = session.claim(record, auth)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "claim_response_unvalidated"),
                   f"altered ticket must export Unknown rejection: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            code2, body2 = session.boundary()
            expect((code2, body2.get("reason")) == (2, "missing_rust_permit"),
                   f"rejected claim must leave no permit: {code2} {body2}")
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s", (execution_id,))
            expect(rows == 1, f"real SQL commit exists (ACK-only perturbation): {rows}")
            return "facts={}; no permit", f"record row durable={rows}; no remint"
        finally:
            session.close()
    finally:
        conn.close()


def _setup_dispatched(ctx, conn, tag, capture_boundary=False):
    """Drive a real session to a committed boundary; return fixture details."""
    owner, fence, execution_id, record, auth = ctx.fresh(conn, tag)
    transport, session = ctx.session(conn)
    code, claim = session.claim(record, auth)
    expect(code == 0, f"claim control: {code} {claim}")
    code, boundary = session.boundary()
    if capture_boundary:
        capture_outcome(code, boundary)
    expect(code == 0 and boundary.get("status") == "Committed", f"boundary control: {code} {boundary}")
    return owner, fence, execution_id, record, auth, transport, session, claim, boundary


def case_a2_revalidate_deadline_overflow(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a2reval")
        try:
            transport.add_rule(native.OP_REVALIDATE,
                               edit_facts(max_action_deadline_ms="18446744073709551616"))
            code, body = session.revalidate(record, auth)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "revalidate_response_unvalidated"),
                   f"overflow deadline must export Unknown rejection: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            return "facts={}", "no limits adopted"
        finally:
            session.close()
    finally:
        conn.close()


def _setup_receipted(ctx, conn, tag):
    """Seed a RECEIPTED record with visible outcome/boundary for settle lanes."""
    owner, fence, execution_id, record, auth = ctx.fresh(conn, tag)
    response_digest = hashlib.sha256(b"resp" + execution_id.encode()).hexdigest()
    digest = ledger.outcome_digest("responded_ok", response_digest, False, False)
    ticket = seed_record_row(conn, record, "RECEIPTED", "responded_ok", digest)
    boundary_id = "bnd-" + uuid.uuid4().hex[:16]
    seed_boundary(conn, record, boundary_id, ticket)
    seed_visible_outcome_row(conn, record, "responded_ok", response_digest)
    return owner, fence, execution_id, record, auth, digest, ticket, boundary_id


def case_a2_settle_outcome_digest_mismatch(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, digest, ticket, boundary_id = _setup_receipted(ctx, conn, "a2settle")
        transport, session = ctx.session(conn)
        try:
            transport.add_rule(native.OP_SETTLE, edit_facts(outcome_digest=other_digest(digest)))
            identity = {"execution_id": execution_id, "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.settle(identity, auth, "responded_ok", digest)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "settle_response_unvalidated"),
                   f"altered outcome digest must export Unknown rejection: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            count = scalar(conn, "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s", (execution_id,))
            expect(count == 1, f"real settle commit exists under the altered ACK: {count}")
            return "facts={}", f"durable settle receipts={count}; no generation adoption exported"
        finally:
            session.close()
    finally:
        conn.close()


def _setup_reconcile_branch(ctx, conn, tag):
    """Seed DISPATCHED + boundary + responded evidence so reconcile receipts."""
    owner, fence, execution_id, record, auth = ctx.fresh(conn, tag)
    ticket = seed_record_row(conn, record, "DISPATCHED")
    boundary_id = "bnd-" + uuid.uuid4().hex[:16]
    seed_boundary(conn, record, boundary_id, ticket)
    response_digest = hashlib.sha256(b"ev-resp" + execution_id.encode()).hexdigest()
    evidence = make_evidence_dict(record, boundary_id, "responded_ok", response_digest)
    seed_evidence_row(conn, evidence)
    return owner, fence, execution_id, record, auth, ticket, boundary_id, response_digest


def case_a2_reconcile_outcome_digest_mismatch(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, ticket, boundary_id, response_digest = _setup_reconcile_branch(ctx, conn, "a2recon")
        transport, session = ctx.session(conn)
        try:
            digest = ledger.outcome_digest("responded_ok", response_digest, False, False)
            transport.add_rule(native.OP_RECONCILE, edit_facts(outcome_digest=other_digest(digest)))
            identity = {"execution_id": execution_id, "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.reconcile(identity, auth, [])
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "reconcile_response_unvalidated"),
                   f"altered digest must export Unknown rejection: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            return "facts={}", "witness digest recompute rejected echoed copy"
        finally:
            session.close()
    finally:
        conn.close()


def case_a2_reconcile_impossible_reason(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, ticket, boundary_id, response_digest = _setup_reconcile_branch(ctx, conn, "a2reconr")
        transport, session = ctx.session(conn)
        try:
            # outcome_receipted is only compatible with Adopted; force it onto Debt.
            transport.add_rule(native.OP_RECONCILE, edit_body(status="Debt"))
            identity = {"execution_id": execution_id, "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, body = session.reconcile(identity, auth, [])
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "reconcile_response_unvalidated"),
                   f"impossible reason/status combination must be rejected: {code} {body}")
            return "facts={}", "status/reason compatibility enforced"
        finally:
            session.close()
    finally:
        conn.close()


def case_a2_reread_record_outer_ticket(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a2rr")
        try:
            transport.clear_rules()
            transport.add_rule(native.OP_REREAD_RECORD, edit_facts(ticket_digest=other_digest("f" * 64)))
            code, body = session.reread_record(execution_id, 1)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Corrupt", "record_response_unvalidated"),
                   f"mismatched outer ticket must export Corrupt: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            return "facts={}", "digest recompute binds joined record"
        finally:
            session.close()
    finally:
        conn.close()


def case_a2_reread_boundary_wrong_record(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a2rb")
        try:
            other = native.make_record("exec-other-" + uuid.uuid4().hex[:8], 1, "idem-x", owner, fence)

            def swap_record(payload: bytes):
                body = load(payload)
                body["facts"] = dict(body["facts"])
                body["facts"]["record"] = json.loads(canonical(other))
                return canonical(body)
            transport.clear_rules()
            transport.add_rule(native.OP_REREAD_BOUNDARY, swap_record)
            code, body = session.reread_boundary(execution_id, 1)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Corrupt", "boundary_reread_response_unvalidated"),
                   f"foreign joined record must export Corrupt: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            return "facts={}", "record join validated, not dropped"
        finally:
            session.close()
    finally:
        conn.close()


def case_a2_common_parser_wrong_schema(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a2schema")
        transport, session = ctx.session(conn)
        try:
            transport.add_rule(native.OP_CLAIM_CORE, edit_body(schema="v29-wrong/v9"))
            code, body = session.claim(record, auth)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "claim_wire_unknown"),
                   f"wrong schema must fail the common parser: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            return "facts={}", "common parser rejects wrong schema"
        finally:
            session.close()
    finally:
        conn.close()


def case_a2_common_parser_wire_garbage(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a2wire")
        transport, session = ctx.session(conn)
        try:
            transport.add_rule(native.OP_BOUNDARY_CORE, raw_bytes(b"{not-json"))
            code0, claim = session.claim(record, auth)
            expect(code0 == 0, f"claim control: {code0} {claim}")
            code, body = session.boundary()
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "boundary_wire_unknown"),
                   f"unparseable wire must export Unknown wire failure: {code} {body}")
            expect(rejection_facts_empty(body), "empty facts required")
            # The real write committed; a follow-up read-only presentation must not
            # become a second first write.
            transport.clear_rules()
            writes = [json.loads(r).get("boundary_write") for r in transport.requests
                      if json.loads(r).get("op") == 21]
            expect(writes == [True], f"single first write only: {writes}")
            return "facts={}", f"boundary_write trace {writes}"
        finally:
            session.close()
    finally:
        conn.close()


def case_a3_positive_session_control(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a3pos", capture_boundary=True)
        try:
            expected_keys = {"execution_id", "attempt", "ticket_digest", "fence",
                             "authorization_expiry_ms", "obligation_generation"}
            expect(set(claim["facts"]) == expected_keys, f"claim projection closed: {sorted(claim['facts'])}")
            expect(claim["facts"]["execution_id"] == execution_id
                   and claim["facts"]["ticket_digest"] == ledger.record_ticket_digest(record)
                   and claim["facts"]["fence"] == fence,
                   "claim projection matches independent SQL/source values")
            stored = scalar(conn, "SELECT ticket_digest FROM v29_exec.execution_records WHERE execution_id=%s", (execution_id,))
            expect(stored == claim["facts"]["ticket_digest"], "claim digest equals durable digest")
            bkeys = {"boundary_id", "execution_id", "attempt", "ticket_digest", "fence",
                     "committed_at_ms", "authorization_expiry_ms", "obligation_generation"}
            expect(set(boundary["facts"]) == bkeys, f"boundary projection closed: {sorted(boundary['facts'])}")
            row_count = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE boundary_id=%s",
                               (boundary["facts"]["boundary_id"],))
            expect(row_count == 1, "projected boundary id exists durably")
            return f"claim keys {sorted(claim['facts'])}; boundary id present", "values match independent SQL"
        finally:
            session.close()
    finally:
        conn.close()


def case_a3_boundary_exact_replay(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a3rep")
        try:
            code, replay = session.boundary()
            capture_outcome(code, replay)
            expect((code, replay.get("status")) == (4, "Replay"), f"second presentation must be exact replay: {code} {replay}")
            comparable = {k: v for k, v in replay["facts"].items() if k in boundary["facts"]}
            expect(replay["facts"] == boundary["facts"],
                   "replay payload must equal the first validated receipt exactly")
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
            expect(rows == 1, f"no second durable mint: {rows}")
            return "exact payload equality", f"durable boundaries={rows}"
        finally:
            session.close()
    finally:
        conn.close()


def case_a3_settle_exact_replay(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, digest, ticket, boundary_id = _setup_receipted(ctx, conn, "a3srep")
        transport, session = ctx.session(conn)
        try:
            identity = {"execution_id": execution_id, "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, first = session.settle(identity, auth, "responded_ok", digest)
            expect((code, first.get("status")) == (0, "Committed"), f"first settle control: {code} {first}")
            code, replay = session.settle(identity, auth, "responded_ok", digest)
            capture_outcome(code, replay)
            expect((code, replay.get("status")) == (4, "Replay"), f"second settle must be exact replay: {code} {replay}")
            expect(replay["facts"] == first["facts"], "settle replay payload equals first validated receipt")
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.settle_receipts WHERE execution_id=%s", (execution_id,))
            expect(rows == 1, f"no second settle mint: {rows}")
            return "exact payload equality", f"durable settle receipts={rows}"
        finally:
            session.close()
    finally:
        conn.close()


def case_a3_reread_missing(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a3miss")
        transport, session = ctx.session(conn)
        try:
            code, body = session.reread_record("exec-never-" + uuid.uuid4().hex[:8], 1)
            expect((code, body.get("status")) == (0, "Missing"), f"missing record must be Missing/0: {code} {body}")
            expect(body.get("facts") == {}, "Missing carries no facts")
            code, body = session.reread_boundary("exec-never-" + uuid.uuid4().hex[:8], 1)
            capture_outcome(code, body)
            expect((code, body.get("status")) == (0, "Missing"), f"missing boundary must be Missing/0: {code} {body}")
            expect(body.get("facts") == {}, "Missing carries no facts")
            return "Missing/0 facts={} both rereads", "distinction preserved vs Corrupt/Unknown"
        finally:
            session.close()
    finally:
        conn.close()


def case_a3_extra_fact_rejection(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a3extra")
        transport, session = ctx.session(conn)
        try:
            transport.add_rule(native.OP_CLAIM_CORE, edit_facts(unexpected_extra="1"))
            code, body = session.claim(record, auth)
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "claim_response_unvalidated"),
                   f"extra fact must reject the closed projection: {code} {body}")
            expect(rejection_facts_empty(body), "no raw facts may leak through")
            return "facts={}", "closed key set enforced"
        finally:
            session.close()
    finally:
        conn.close()


def case_a3_reconcile_adopted_vs_debt(ctx):
    conn = ctx.connect()
    try:
        # Adopted branch: CLAIMED with no evidence.
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a3rec")
        ticket = seed_record_row(conn, record, "CLAIMED")
        transport, session = ctx.session(conn)
        try:
            identity = {"execution_id": execution_id, "attempt": 1,
                        "original_fence": record["original_fence"], "idempotency_key": record["idempotency_key"]}
            code, adopted = session.reconcile(identity, auth, [])
            expect((code, adopted.get("status")) == (0, "Adopted"), f"adopted control: {code} {adopted}")
            expect(adopted["facts"].get("reason") == "no_new_evidence", f"adopted reason: {adopted}")
            expect("_witness" not in adopted["facts"], "witness fields stay internal")
        finally:
            session.close()
        # Debt branch: DISPATCHED with send_uncertain evidence.
        owner2, fence2, execution2, record2, auth2 = ctx.fresh(conn, "a3debt")
        ticket2 = seed_record_row(conn, record2, "DISPATCHED")
        boundary_id = "bnd-" + uuid.uuid4().hex[:16]
        seed_boundary(conn, record2, boundary_id, ticket2)
        evidence = make_evidence_dict(record2, boundary_id, "send_uncertain")
        seed_evidence_row(conn, evidence)
        transport2, session2 = ctx.session(conn)
        try:
            identity2 = {"execution_id": execution2, "attempt": 1,
                         "original_fence": record2["original_fence"], "idempotency_key": record2["idempotency_key"]}
            code, debt = session2.reconcile(identity2, auth2, [])
            capture_outcome(code, debt)
            expect((code, debt.get("status")) == (0, "Debt"), f"send_uncertain must adopt as Debt/0: {code} {debt}")
            expect(debt["facts"].get("reason") == "send_uncertain_adopted_as_debt", f"debt reason: {debt}")
            expect(debt["facts"].get("outcome") == "send_uncertain", "debt outcome projected")
            expect("_witness" not in debt["facts"], "witness fields stay internal")
            digest = ledger.outcome_digest("send_uncertain", None, False, True)
            expect(debt["facts"].get("outcome_digest") == digest, "projected digest equals independent recompute")
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.v25_residual_debts WHERE execution_id=%s", (execution2,))
            expect(rows == 1, f"durable residual debt row: {rows}")
            return "Adopted/0 vs Debt/0 distinct; no witness leak", f"residual debt durable={rows}"
        finally:
            session2.close()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# A4 — delivery and invocation-local state.
# ---------------------------------------------------------------------------

def case_a4_missing_rust_permit(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a4permit")
        transport, session = ctx.session(conn)
        try:
            before = len(transport.requests)
            code, body = session.boundary()
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (2, "Conflict", "missing_rust_permit"),
                   f"boundary without claim must be local Conflict/2: {code} {body}")
            expect(len(transport.requests) == before, "local refusal must make zero callbacks")
            return "zero callback local refusal", "no durable rows"
        finally:
            session.close()
    finally:
        conn.close()


def case_a4_malformed_input(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a4malf")
        transport, session = ctx.session(conn)
        try:
            lib = session._lib
            buffer = ctypes.create_string_buffer(4096)
            auth_bytes = canonical(auth)
            code = lib.v29_owner_session_claim(session._handle, b"{bad", 4, auth_bytes, len(auth_bytes), buffer, len(buffer))
            body = json.loads(buffer.value.decode())
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (1, "Invalid", "malformed_request"),
                   f"malformed input must be Invalid/1: {code} {body}")
            return "Invalid/1 malformed_request", "input validation before any callback"
        finally:
            session.close()
    finally:
        conn.close()


def case_a4_wrong_thread_refusal(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a4thread")
        transport, session = ctx.session(conn)
        try:
            result = {}
            def foreign():
                buffer = ctypes.create_string_buffer(4096)
                record_bytes = canonical(record)
                auth_bytes = canonical(auth)
                code = session._lib.v29_owner_session_claim(
                    session._handle, record_bytes, len(record_bytes), auth_bytes, len(auth_bytes), buffer, len(buffer))
                result["code"] = int(code)
                result["body"] = json.loads(buffer.value.decode()) if buffer.value else {}
            thread = threading.Thread(target=foreign)
            thread.start()
            thread.join()
            capture_outcome(result["code"], result["body"])
            expect((result["code"], result["body"].get("status"), result["body"].get("reason"))
                   == (1, "Invalid", "thread_affinity_violated"),
                   f"foreign thread must be refused: {result}")
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s", (execution_id,))
            expect(rows == 0, f"refused foreign call writes nothing: {rows}")
            return "thread_affinity_violated/1", f"durable rows={rows}"
        finally:
            session.close()
    finally:
        conn.close()


def case_a4_exact_fit_and_short_delivery(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a4fit")
        transport, session = ctx.session(conn)
        try:
            # Measure the exact body length of the local missing-permit refusal.
            probe = ctypes.create_string_buffer(4096)
            code = session._lib.v29_owner_session_boundary(session._handle, probe, len(probe))
            body_len = len(probe.value)
            expect(code == 2 and body_len > 0, f"control refusal: {code}")
            # Exact fit including terminator succeeds with identical bytes.
            exact = ctypes.create_string_buffer(body_len + 1)
            code = session._lib.v29_owner_session_boundary(session._handle, exact, body_len + 1)
            expect(code == 2 and exact.value == probe.value, "exact fit must deliver identical complete bytes")
            # One too short: delivery failure, no partial overwrite of the canary tail.
            short = ctypes.create_string_buffer(body_len + 1)
            ctypes.memset(short, 0x41, body_len + 1)
            canary = bytes(short[1:])
            code = session._lib.v29_owner_session_boundary(session._handle, short, body_len)
            capture_outcome(code, None)
            expect(code == -1, f"one-too-short must report delivery failure -1, saw {code}")
            expect(bytes(short.raw) == canary or bytes(short.raw) == bytes([0x41]) * (body_len + 1),
                   "failed delivery must not partially overwrite the caller buffer")
            return f"exact={body_len + 1} fit ok; short -1 no partial write", "single complete-buffer writer"
        finally:
            session.close()
    finally:
        conn.close()


def case_a4_null_output(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a4null")
        transport, session = ctx.session(conn)
        try:
            code = session._lib.v29_owner_session_boundary(session._handle, None, 4096)
            capture_outcome(code, None)
            expect(int(code) == -1, f"null output must be delivery failure -1, saw {code}")
            return "null out -1", "no write, no success"
        finally:
            session.close()
    finally:
        conn.close()


def case_a4_stale_buffer_no_success(ctx):
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a4stale")
        try:
            # Capture a real success body, then preload it as stale content under a
            # failing invocation: the failure export must overwrite it completely.
            success_bytes = canonical({"status": "Committed", "facts": dict(boundary["facts"])})
            buffer = ctypes.create_string_buffer(65536)
            ctypes.memmove(buffer, success_bytes, len(success_bytes))
            transport.add_rule(native.OP_REVALIDATE,
                               edit_facts(max_action_deadline_ms="18446744073709551616"))
            record_bytes = canonical(record)
            auth_bytes = canonical(auth)
            code = session._lib.v29_owner_session_revalidate(
                session._handle, record_bytes, len(record_bytes), auth_bytes, len(auth_bytes), buffer, len(buffer))
            decoded = json.loads(buffer.value.decode())
            capture_outcome(code, decoded)
            expect(code == 3 and decoded.get("status") == "Unknown",
                   f"stale success must be fully replaced by the typed failure: {code} {decoded}")
            expect(decoded.get("facts") == {}, "no stale facts survive")
            return "failure body replaced stale success", "invocation-local output"
        finally:
            session.close()
    finally:
        conn.close()


def case_a4_post_good_local_rejection(ctx):
    conn = ctx.connect()
    try:
        shared = ctypes.create_string_buffer(65536)
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a4local")
        transport, session = ctx.session(conn)
        try:
            record_bytes = canonical(record)
            auth_bytes = canonical(auth)
            claim_code = session._lib.v29_owner_session_claim(
                session._handle, record_bytes, len(record_bytes), auth_bytes, len(auth_bytes), shared, len(shared))
            claim_body = json.loads(shared.value.decode())
            expect((claim_code, claim_body.get("status")) == (0, "Committed"),
                   f"post-good lane must start with a real committed claim: {claim_code} {claim_body}")

            control_owner, control_fence, control_execution, control_record, control_auth = ctx.fresh(conn, "a4local-control")
            control_transport, control_session = ctx.session(conn)
            try:
                control_record_bytes = canonical(control_record)
                control_auth_bytes = canonical(control_auth)
                control_claim_code = control_session._lib.v29_owner_session_claim(
                    control_session._handle, control_record_bytes, len(control_record_bytes),
                    control_auth_bytes, len(control_auth_bytes), shared, len(shared))
                control_claim_body = json.loads(shared.value.decode())
                expect((control_claim_code, control_claim_body.get("status")) == (0, "Committed"),
                       f"control lane must start with a real committed claim: {control_claim_code} {control_claim_body}")
                control_boundary_code = control_session._lib.v29_owner_session_boundary(
                    control_session._handle, shared, len(shared))
                control_boundary_body = json.loads(shared.value.decode())
                expect((control_boundary_code, control_boundary_body.get("status")) == (0, "Committed"),
                       f"control lane must leave a real boundary success in the reused buffer: {control_boundary_code} {control_boundary_body}")
                boundary_id = control_boundary_body["facts"]["boundary_id"]
                stale_output = shared.value.decode()
            finally:
                control_session.close()

            _owner2, _fence2, execution2, record2, auth2 = ctx.fresh(conn, "a4local-second")
            second_rows_before = scalar(
                conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s", (execution2,))
            expect(second_rows_before == 0, f"second execution must start without durable rows: {second_rows_before}")
            callbacks_before = len(transport.requests)
            second_record_bytes = canonical(record2)
            second_auth_bytes = canonical(auth2)
            code = session._lib.v29_owner_session_claim(
                session._handle, second_record_bytes, len(second_record_bytes),
                second_auth_bytes, len(second_auth_bytes), shared, len(shared))
            after = shared.value.decode()
            body = json.loads(after) if after else {}
            capture_outcome(code, body)
            expect((code, body.get("status"), body.get("reason")) == (1, "Invalid", "outstanding_claim"),
                   f"post-good second claim must be locally refused as outstanding_claim: {code} {body}")
            expect(len(transport.requests) == callbacks_before,
                   f"post-good local rejection must make zero new callbacks: {len(transport.requests)} != {callbacks_before}")
            second_rows = scalar(
                conn, "SELECT count(*) FROM v29_exec.execution_records WHERE execution_id=%s", (execution2,))
            expect(second_rows == 0, f"post-good local rejection must write zero rows for the second execution: {second_rows}")
            expect(after != stale_output, "post-good local rejection must replace the stale success output")
            expect(boundary_id not in after, "stale boundary ID must not remain as current output")
            expect(rejection_facts_empty(body), "local rejection must carry empty facts")
            control_rows = scalar(
                conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE boundary_id=%s", (boundary_id,))
            expect(control_rows == 1, f"control boundary must remain durable exactly once: {control_rows}")
            return "1/Invalid/outstanding_claim; stale success replaced", "zero second callbacks/rows; control boundary unchanged"
        finally:
            session.close()
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# A5 — direct owner entries.
# ---------------------------------------------------------------------------

POLICY = "a" * 64


def _execute_driver(conn):
    transport = MutationTransport(conn)
    return transport, native.NativeOwnerExecute(transport)


def case_a5_execute_positive(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5exec")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect(code == 0 and report.get("stage") == "settled" and report.get("reason") == "committed",
                   f"positive execute must settle: {code} {report}")
            files = list(Path(evidence_dir).iterdir())
            expect(len(files) == 1, f"exactly one evidence file: {files}")
            state = scalar(conn, "SELECT core_state FROM v29_exec.execution_records WHERE execution_id=%s", (execution_id,))
            expect(state == "SETTLED", f"durable state SETTLED: {state}")
            generation = scalar(conn, "SELECT generation FROM v29_exec.external_obligations WHERE external_execution_id=%s",
                                (execution_id,))
            expect(int(generation) == 6, f"obligation CAS chain ends at 6: {generation}")
            return "0/settled/committed one file", f"state={state} generation={generation}"
    finally:
        conn.close()


def case_a5_execute_boundary_expiry(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execbe")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)

        def bump(payload: bytes):
            body = load(payload)
            facts = dict(body["facts"])
            facts["authorization_expiry_ms"] = str(int(facts["authorization_expiry_ms"]) + 500)
            body["facts"] = facts
            return canonical(body)
        transport.add_rule(native.OP_BOUNDARY_CORE, bump)
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason")) == (1, "boundary", "boundary_response_unvalidated"),
                   f"rejected committed boundary ACK must fail the export: {code} {report}")
            expect(report.get("action_attempted") is False, "no action authority")
            expect(len(list(Path(evidence_dir).iterdir())) == 0, "no evidence file")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(31 not in ops and 23 not in ops, f"no outcome/settle callbacks: {ops}")
            return "1/boundary/boundary_response_unvalidated action=false", f"no file; ops {ops}"
    finally:
        conn.close()


def case_a5_execute_create_contradiction(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execc")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        transport.add_rule(native.OP_CREATE_OBLIGATION, edit_facts(generation=2))
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason"))
                   == (1, "create_obligation", "obligation_create_not_committed"),
                   f"contradictory create result must stop before claim: {code} {report}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(20 not in ops, f"no claim callback: {ops}")
            expect(len(list(Path(evidence_dir).iterdir())) == 0, "no evidence file")
            return "1/create_obligation no claim", f"ops {ops}"
    finally:
        conn.close()


def case_a5_execute_outcome_handoff_negative(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execo")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        transport.add_rule(native.OP_RECORD_OUTCOME, edit_facts(outcome_digest="0" * 64))
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason")) == (3, "record_outcome", "outcome_handoff_unvalidated"),
                   f"negative outcome handoff must be uncertain-after-action: {code} {report}")
            expect(report.get("action_attempted") is True, "action already durable")
            files = list(Path(evidence_dir).iterdir())
            expect(len(files) == 1, f"exactly one evidence file, no automatic rerun: {files}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(23 not in ops, f"no settle call in the op31 negative lane: {ops}")
            count = scalar(conn, "SELECT count(*) FROM v29_exec.evidence_index WHERE execution_id=%s", (execution_id,))
            expect(count == 1, f"SQL may already have committed; record independent state: {count}")
            return "3/record_outcome action=true", f"files={len(files)} evidence_rows={count} no settle"
    finally:
        conn.close()


def _round_trip_owned(transport, execution_id, idem, fence, capacity=4096):
    lib = native._library()
    lib.v29_owner_permit_round_trip_owned.restype = ctypes.c_int64
    lib.v29_owner_permit_round_trip_owned.argtypes = [
        native.LEDGER_CALL, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
        ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    out = ctypes.create_string_buffer(capacity)
    code = lib.v29_owner_permit_round_trip_owned(
        transport.callback, execution_id.encode(), len(execution_id), idem.encode(), len(idem),
        fence.encode(), len(fence), out, len(out))
    return int(code), bytes(out.raw)


def case_a5_round_trip_owned_positive(ctx):
    conn = ctx.connect()
    try:
        transport, execution_id, record, fence = _rt_fixture(ctx, conn, "a5rt")
        code, raw = _round_trip_owned(transport, execution_id, record["idempotency_key"], fence)
        capture_outcome(code, None)
        expect(code == 4, f"good commit + exact replay must export 4, saw {code}")
        boundary_id = raw.split(b"\x00")[0].decode()
        rows = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE boundary_id=%s", (boundary_id,))
        expect(rows == 1 and boundary_id, f"written id is the durable original: {boundary_id!r} rows={rows}")
        total = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
        expect(total == 1, f"no second durable mint: {total}")
        return f"4 id={boundary_id[:16]}…", f"durable boundaries={total}"
    finally:
        conn.close()


def _rt_fixture(ctx, conn, tag):
    # The owned round trip constructs its own Rust-side record/auth for owner-1; the
    # fixture therefore activates owner-1 under a fresh fence per case.
    owner, fence, execution_id, record, auth = ctx.fresh(conn, tag)
    rt_fence = "rt-fence-" + uuid.uuid4().hex[:12]
    with conn.cursor() as cursor:
        cursor.execute(
            "UPDATE v29_exec.owner_incarnations SET termination_evidence='superseded' WHERE owner_id='owner-1'")
        cursor.execute(
            "INSERT INTO v29_exec.owner_incarnations "
            "(owner_id, fence, owner_generation, activated_at_ms, admit_after_ms, "
            " max_action_deadline_ms, cleanup_margin_ms) VALUES ('owner-1',%s,1,0,0,60000,1000)",
            (rt_fence,))
    conn.commit()
    transport = MutationTransport(conn)
    return transport, execution_id, record, rt_fence


def case_a5_round_trip_owned_altered_second(ctx):
    conn = ctx.connect()
    try:
        transport, execution_id, record, fence = _rt_fixture(ctx, conn, "a5rta")

        def alter(payload: bytes):
            body = load(payload)
            facts = dict(body["facts"])
            committed = int(facts["committed_at_ms"])
            expiry = int(facts["authorization_expiry_ms"])
            # Alter only committed_at_ms, keeping it valid and within range.
            facts["committed_at_ms"] = str(max(1, min(committed + 1, expiry)))
            body["facts"] = facts
            return canonical(body)
        transport.add_rule(native.OP_BOUNDARY_CORE, alter, occurrence=2)
        code, raw = _round_trip_owned(transport, execution_id, record["idempotency_key"], fence)
        capture_outcome(code, None, reason=raw.split(b"\x00", 1)[0].decode())
        expect(code == 3, f"altered second replay must fail closed with 3, saw {code}")
        expect(raw.split(b"\x00", 1)[0] == b"boundary_response_unvalidated", "no id written on contradictory replay")
        total = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
        expect(total == 1, f"no second durable first write: {total}")
        return "3 no id written", f"durable boundaries={total}"
    finally:
        conn.close()


def case_a5_round_trip_owned_second_negative(ctx):
    conn = ctx.connect()
    try:
        transport, execution_id, record, fence = _rt_fixture(ctx, conn, "a5rtn")
        transport.add_rule(native.OP_BOUNDARY_CORE, raw_bytes(b"{broken"), occurrence=2)
        code, raw = _round_trip_owned(transport, execution_id, record["idempotency_key"], fence)
        capture_outcome(code, None, reason=raw.split(b"\x00", 1)[0].decode())
        expect(code == 3, f"negative second callback must export 3, saw {code}")
        expect(raw.split(b"\x00", 1)[0] == b"boundary_wire_unknown", "no id written")
        return "3 diagnostic no id", "typed wire failure on second presentation"
    finally:
        conn.close()


def case_a5_round_trip_owned_second_conflict(ctx):
    conn = ctx.connect()
    try:
        transport, execution_id, record, fence = _rt_fixture(ctx, conn, "a5rtc")

        def conflict(payload: bytes):
            body = load(payload)
            body["status"] = "Conflict"
            body["reason"] = "missing_intent"
            body["facts"] = {}
            return canonical(body)
        transport.add_rule(native.OP_BOUNDARY_CORE, conflict, occurrence=2)
        code, raw = _round_trip_owned(transport, execution_id, record["idempotency_key"], fence)
        capture_outcome(code, None, reason=raw.split(b"\x00", 1)[0].decode())
        expect(code == 2, f"typed conflict on second presentation must export 2, saw {code}")
        expect(raw.split(b"\x00", 1)[0] == b"missing_intent", "no id written")
        return "2 diagnostic no id", "typed conflict preserved (scripted at seam)"
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# A6 — legacy/utility entries.
# ---------------------------------------------------------------------------

def _legacy_transport(conn):
    return native.LedgerTransport(conn)


def case_a6_clock_positive(ctx):
    conn = ctx.connect()
    try:
        transport = _legacy_transport(conn)
        lib = native._library()
        lib.v29_owner_clock_ms.restype = ctypes.c_int64
        lib.v29_owner_clock_ms.argtypes = [native.LEDGER_CALL]
        code = lib.v29_owner_clock_ms(transport.callback)
        capture_outcome(code, None)
        expect(code > 0, f"positive clock lane must return the decimal milliseconds, saw {code}")
        return f"clock={code}", "complete decimal positive"
    finally:
        conn.close()


def case_a6_process_admit_lanes(ctx):
    import tempfile
    lib = native._library()
    lib.v29_process_admit.restype = ctypes.c_int64
    lib.v29_process_admit.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
                                      ctypes.c_void_p, ctypes.c_size_t]
    with tempfile.TemporaryDirectory(prefix="v29-admit-") as root:
        script = Path(root) / "ok.sh"
        script.write_text("#!/bin/sh\necho ok\n")
        script.chmod(0o755)
        out = ctypes.create_string_buffer(4096)
        import os
        roots = (root + "\t" + str(os.getuid()) + "\n").encode()
        code = lib.v29_process_admit(str(script).encode(), len(str(script)), roots, len(roots), out, len(out))
        expect(int(code) == 0 and out.value == b"admitted",
               f"trusted local script must admit with matching diagnostic: {code} {out.value}")
        outside = b"/etc/passwd"
        out2 = ctypes.create_string_buffer(4096)
        code = lib.v29_process_admit(outside, len(outside), roots, len(roots), out2, len(out2))
        expect(int(code) == 1 and out2.value == b"escape",
               f"outside trusted root must refuse with matching diagnostic: {code} {out2.value}")
        # A malformed uid entry must not silently map to root.
        bad_roots = (root + "\tnot-a-uid\n").encode()
        out3 = ctypes.create_string_buffer(4096)
        code = lib.v29_process_admit(str(script).encode(), len(str(script)), bad_roots, len(bad_roots), out3, len(out3))
        capture_outcome(code, None, reason=out3.value.decode() or None)
        expect(int(code) == 1 and out3.value == b"root_entry_malformed",
               f"malformed uid must refuse admission with matching diagnostic: {code} {out3.value}")
        return "admit 0 / outside 1 / bad uid 1", "typed refusal text present"


def case_a6_evidence_append_lanes(ctx):
    import tempfile
    lib = native._library()
    lib.v29_evidence_open.restype = ctypes.c_void_p
    lib.v29_evidence_open.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    lib.v29_evidence_append.restype = ctypes.c_int64
    lib.v29_evidence_append.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                        ctypes.c_char_p, ctypes.c_size_t]
    lib.v29_evidence_close.argtypes = [ctypes.c_void_p]
    with tempfile.TemporaryDirectory(prefix="v29-ev-") as directory:
        store = lib.v29_evidence_open(directory.encode(), len(directory))
        expect(store, "evidence store opens")
        payload = b'{"k":1}'
        length = lib.v29_evidence_append(store, b"ref-1", 5, payload, len(payload))
        expect(int(length) == len(payload), f"fresh append returns exact byte length: {length}")
        files = list(Path(directory).iterdir())
        expect(len(files) == 1, f"one durable evidence file observed: {files}")
        dup = lib.v29_evidence_append(store, b"ref-1", 5, payload, len(payload))
        capture_outcome(dup, None)
        expect(int(dup) == -2, f"duplicate reference must be -2: {dup}")
        lib.v29_evidence_close(store)
    return f"append len={int(length)} dup=-2", "one file durable"


def case_a6_probe_lanes(ctx):
    lib = native._library()
    lib.v29_probe_create.restype = ctypes.c_void_p
    lib.v29_probe_buffer_check.restype = ctypes.c_int64
    lib.v29_probe_buffer_check.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    lib.v29_probe_free.argtypes = [ctypes.c_void_p]
    probe = lib.v29_probe_create()
    expect(bool(probe), "probe handle")
    try:
        expect(int(lib.v29_probe_buffer_check(probe, 64)) == 0, "buffer_check 64 must be 0")
        bad_buffer = int(lib.v29_probe_buffer_check(probe, 65))
        capture_outcome(bad_buffer, None)
        expect(bad_buffer == -4, "buffer_check 65 must be -4")
    finally:
        lib.v29_probe_free(probe)
    return "buffer_check 64=0 65=-4", "native verdicts unchanged"


# ---------------------------------------------------------------------------
# Additional required A2/A5/A6 negative lanes.
# ---------------------------------------------------------------------------

class ScriptedLedger:
    """Small ctypes callback speaker for ABI-negative lanes."""

    def __init__(self, replies):
        self.replies = dict(replies)
        self.calls = []
        self._callback = native.LEDGER_CALL(self._invoke)

    @property
    def callback(self):
        return self._callback

    def _invoke(self, op, _request, _request_len, out, out_cap):
        op = int(op)
        self.calls.append(op)
        item = self.replies.get(op, -1)
        if isinstance(item, int):
            return item
        payload, reported = item if isinstance(item, tuple) else (item, None)
        payload = bytes(payload)
        amount = min(len(payload), int(out_cap))
        if amount:
            ctypes.memmove(out, payload, amount)
        return int(reported) if reported is not None else len(payload)


def _legacy_replies(execution_id, read_item):
    return {
        native.OP_CREATE: native.legacy_state_response(native.OP_CREATE, execution_id, "planned", 1).encode(),
        native.OP_CLAIM: native.legacy_state_response(native.OP_CLAIM, execution_id, "executing", 2).encode(),
        native.OP_READ_STATE: read_item,
    }


def _legacy_dispatch(scripted, execution_id):
    lib = native._library()
    lib.v29_owner_dispatch.restype = ctypes.c_int64
    lib.v29_owner_dispatch.argtypes = [native.LEDGER_CALL, ctypes.c_char_p, ctypes.c_size_t,
                                       ctypes.c_uint64, ctypes.c_void_p, ctypes.c_size_t]
    out = ctypes.create_string_buffer(1024)
    ctypes.memmove(out, b"executing:2", len(b"executing:2"))
    encoded_id = execution_id.encode()
    code = lib.v29_owner_dispatch(scripted.callback, encoded_id, len(encoded_id), 1, out, len(out))
    return int(code), out.value.decode("utf-8", "replace")


def case_a6_legacy_dispatch_positive(ctx):
    conn = ctx.connect()
    try:
        execution_id = "legacy-é-" + uuid.uuid4().hex[:12]
        transport = _legacy_transport(conn)
        runtime = native.OwnerRuntime(transport)
        code, body = runtime.dispatch(execution_id, 1)
        capture_outcome(code, body)
        expect((code, body) == (0, "executing:2"), f"positive legacy dispatch projection mismatch: {code} {body!r}")
        conn.commit()
        stored = scalar(conn, "SELECT (SELECT state || ':' || generation FROM v29_exec.external_obligations WHERE external_execution_id=%s)",
                        (execution_id,))
        expect(stored == "executing:2", f"durable legacy state/generation mismatch: {stored}")
        return f"{code}/{body}", f"durable {stored}"
    finally:
        conn.close()


def case_a6_legacy_dispatch_fabricated_read(_ctx):
    execution_id = "legacy-fabricated-" + uuid.uuid4().hex[:8]
    scripted = ScriptedLedger(_legacy_replies(execution_id, b"not-a-state-or-generation"))
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3 and body == "", f"fabricated read bytes must not export success: {code} {body!r}")
    expect(scripted.calls == [native.OP_CREATE, native.OP_CLAIM, native.OP_READ_STATE],
           f"fabricated lane must reach read_state after valid create/claim: {scripted.calls}")
    return "3 empty body", "arbitrary positive bytes rejected at read_state"


def case_a6_legacy_dispatch_wrong_identity(_ctx):
    execution_id = "legacy-id-" + uuid.uuid4().hex[:8]
    wrong = native.legacy_state_response(native.OP_READ_STATE, "other-" + execution_id, "executing", 2).encode()
    scripted = ScriptedLedger(_legacy_replies(execution_id, wrong))
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3 and body == "", f"wrong request association must not export success: {code} {body!r}")
    return "3 empty body", "execution_id association enforced"


def case_a6_legacy_dispatch_wrong_generation(_ctx):
    execution_id = "legacy-gen-" + uuid.uuid4().hex[:8]
    wrong = native.legacy_state_response(native.OP_READ_STATE, execution_id, "executing", 3).encode()
    scripted = ScriptedLedger(_legacy_replies(execution_id, wrong))
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3 and body == "", f"wrong generation must not export success: {code} {body!r}")
    return "3 empty body", "expected generation enforced"


def case_a6_legacy_dispatch_underreported_read(_ctx):
    execution_id = "legacy-underreported-" + uuid.uuid4().hex[:8]
    payload = native.legacy_state_response(native.OP_READ_STATE, execution_id, "executing", 20).encode()
    scripted = ScriptedLedger(_legacy_replies(execution_id, (payload, len(payload) - 1)))
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3 and body == "", f"underreported valid read prefix must not export success: {code} {body!r}")
    return "3 empty body", "trailing response byte detects length inconsistency"


def case_a6_legacy_dispatch_parser_predicates(_ctx):
    execution_id = "legacy-parser-" + uuid.uuid4().hex[:8]
    valid = native.legacy_state_response(native.OP_READ_STATE, execution_id, "executing", 2)
    def run(payload):
        scripted = ScriptedLedger(_legacy_replies(execution_id, payload.encode()))
        return _legacy_dispatch(scripted, execution_id)
    wrong_schema = valid.replace(native.LEGACY_WIRE_SCHEMA, "v29-exec-legacy-ledger/v0", 1)
    code, body = run(wrong_schema)
    expect(code == 3 and body == "", f"wrong legacy schema must not export success: {code} {body!r}")
    wrong_op = valid.replace("op=3", "op=99", 1)
    code, body = run(wrong_op)
    expect(code == 3 and body == "", f"wrong legacy op must not export success: {code} {body!r}")
    bad_state = native.legacy_state_response(native.OP_READ_STATE, execution_id, "not-a-closed-state", 2)
    code, body = run(bad_state)
    expect(code == 3 and body == "", f"out-of-enum legacy state must not export success: {code} {body!r}")
    noncanonical = valid.replace("generation=2", "generation=02", 1)
    code, body = run(noncanonical)
    capture_outcome(code, body)
    expect(code == 3 and body == "", f"noncanonical legacy generation must not export success: {code} {body!r}")
    return "schema/op/state/generation predicates all reject", "otherwise-valid discriminators"


def case_a6_legacy_dispatch_delimiter_refusal(_ctx):
    execution_id = "legacy-delimiter\x1f" + uuid.uuid4().hex[:8]
    scripted = ScriptedLedger(_legacy_replies(execution_id, b"not-a-state-or-generation"))
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 1 and body == "", f"delimiter identity must refuse before SQL/callback: {code} {body!r}")
    expect(scripted.calls == [], f"delimiter identity must not invoke any ledger operation: {scripted.calls}")
    return "1 empty body no callback", "request framing cannot truncate identity"


def case_a6_legacy_dispatch_unknown_recovery(_ctx):
    execution_id = "legacy-unknown-" + uuid.uuid4().hex[:8]
    recovery = native.legacy_state_response(native.OP_RECONCILE_READ, execution_id, "executing", 2).encode()
    scripted = ScriptedLedger({
        native.OP_CREATE: native.legacy_state_response(native.OP_CREATE, execution_id, "planned", 1).encode(),
        native.OP_CLAIM: -3,
        native.OP_RECONCILE_READ: recovery,
    })
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3, f"readable recovery after unknown claim must stay unknown, saw {code} {body!r}")
    expect(body == "executing:2", f"validated recovery observation projection mismatch: {body!r}")
    return f"3 observation={body}", "recovery read cannot upgrade unknown claim"


def _clock_call(payload, reported=None):
    scripted = ScriptedLedger({native.OP_CLOCK_MS: (payload, reported) if reported is not None else payload})
    lib = native._library()
    lib.v29_owner_clock_ms.restype = ctypes.c_int64
    lib.v29_owner_clock_ms.argtypes = [native.LEDGER_CALL]
    return int(lib.v29_owner_clock_ms(scripted.callback))


def case_a6_clock_negative_lanes(_ctx):
    expect(_clock_call(b"12345") == 12345, "scripted clock control must return 12345")
    oversize = b"12345" + b" " * 28
    expect(len(oversize) == 33, "oversize fixture must be 33 bytes")
    expect(_clock_call(oversize, 33) < 0, "oversize clock report must reject rather than truncate")
    expect(_clock_call(b"not-a-number") < 0, "malformed clock observation must reject")
    expect(_clock_call(str(2**63).encode()) < 0, "out-of-range clock observation must reject")
    expect(_clock_call(b"0") < 0, "zero clock observation must reject")
    underreported = _clock_call(b"12345x", 5)
    capture_outcome(underreported, None)
    expect(underreported < 0, "underreported clock prefix must reject length inconsistency")
    return "control=12345 oversize/malformed/range negative", "complete canonical decimal only"


def case_a6_idle_lanes(ctx):
    conn = ctx.connect()
    try:
        transport = _legacy_transport(conn)
        runtime = native.OwnerRuntime(transport)
        expect(runtime.is_idle() == 0, f"idle control must be positive proof 0, saw {runtime.is_idle()}")
        transport.set_txn_open(True)
        nonidle = runtime.is_idle()
        capture_outcome(nonidle, None)
        expect(nonidle == 1, f"non-IDLE must export refusal 1, saw {nonidle}")
        return "idle=0 nonidle=1", "unproven transaction state is not idle"
    finally:
        conn.close()


def _typed_claim_payload(record, auth, op=native.OP_CLAIM_CORE):
    return canonical({
        "schema": WIRE, "op": op, "status": "Committed", "reason": None,
        "facts": {
            "execution_id": record["execution_id"], "attempt": record["attempt"],
            "ticket_digest": ledger.record_ticket_digest(record), "fence": auth["current_fence"],
            "authorization_expiry_ms": "60000", "obligation_generation": None,
        },
    })


def _scripted_claim(record, auth, payload, reported=None):
    scripted = ScriptedLedger({native.OP_CLAIM_CORE: (payload, reported) if reported is not None else payload})
    session = native.NativeOwnerSession(scripted)
    try:
        return session.claim(record, auth)
    finally:
        session.close()


def case_a2_common_parser_wrong_op(_ctx):
    record = native.make_record("exec-wrongop", 1, "idem-wrongop", "owner-parser", "fence-parser")
    auth = native.make_auth("owner-parser", "fence-parser")
    payload = _typed_claim_payload(record, auth, op=99)
    code, body = _scripted_claim(record, auth, payload)
    capture_outcome(code, body)
    expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "claim_wire_unknown"),
           f"wrong response op must fail the live common parser: {code} {body}")
    expect(rejection_facts_empty(body), "wrong-op rejection facts must be empty")
    return "3/Unknown/claim_wire_unknown facts={}", "response op equality enforced"


def case_a2_common_parser_negative_length(_ctx):
    record = native.make_record("exec-negative", 1, "idem-negative", "owner-parser", "fence-parser")
    auth = native.make_auth("owner-parser", "fence-parser")
    # The callback reports a negative length/status; the export must treat it as
    # wire uncertainty, never as a successful empty success.
    code, body = _scripted_claim(record, auth, b"", reported=-1)
    capture_outcome(code, body)
    expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "claim_wire_unknown"),
           f"negative callback length must stay a wire failure: {code} {body}")
    expect(rejection_facts_empty(body), "negative-length rejection facts must be empty")
    return "3/Unknown/claim_wire_unknown", "negative length is not success"


def case_a2_common_parser_oversize_length(_ctx):
    record = native.make_record("exec-oversize", 1, "idem-oversize", "owner-parser", "fence-parser")
    auth = native.make_auth("owner-parser", "fence-parser")
    valid = _typed_claim_payload(record, auth)
    code, body = _scripted_claim(record, auth, valid, reported=65537)
    capture_outcome(code, body)
    expect((code, body.get("status"), body.get("reason")) == (3, "Unknown", "claim_wire_unknown"),
           f"oversize callback length must reject before parsing: {code} {body}")
    expect(rejection_facts_empty(body), "oversize rejection facts must be empty")
    return "3/Unknown/claim_wire_unknown", "reported length 65537 > 65536 rejected"


def case_a5_execute_create_wrong_obligation(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execwo")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        transport.add_rule(native.OP_CREATE_OBLIGATION, edit_facts(obligation_id=str(uuid.uuid4())))
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason"))
                   == (1, "create_obligation", "obligation_create_not_committed"),
                   f"wrong obligation id must not bind create success: {code} {report}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(20 not in ops and len(list(Path(evidence_dir).iterdir())) == 0,
                   f"wrong obligation must stop before claim/action: {ops}")
            return "1/create wrong obligation", f"ops {ops}; no action"
    finally:
        conn.close()


def case_a5_execute_create_stale_replay(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execsr")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        def stale_replay(payload):
            return edit_facts(state="executing", generation=2)(edit_body(status="Replay")(payload))
        transport.add_rule(native.OP_CREATE_OBLIGATION, stale_replay)
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason"))
                   == (1, "create_obligation", "obligation_create_not_committed"),
                   f"stale replayed create facts must not authorize claim: {code} {report}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(20 not in ops and len(list(Path(evidence_dir).iterdir())) == 0,
                   f"stale create must stop before claim/action: {ops}")
            return "1/create stale facts", f"ops {ops}; no action"
    finally:
        conn.close()


def case_a5_execute_create_reason_contradiction(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execrc")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        transport.add_rule(native.OP_CREATE_OBLIGATION, edit_body(reason="successful_but_explained"))
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason"))
                   == (1, "create_obligation", "obligation_create_not_committed"),
                   f"successful status carrying a reason must be contradictory: {code} {report}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(20 not in ops and len(list(Path(evidence_dir).iterdir())) == 0,
                   f"contradictory create must stop before claim/action: {ops}")
            return "1/create reason contradiction", f"ops {ops}; no action"
    finally:
        conn.close()


def case_a5_execute_boundary_replay(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execbr")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        transport.add_rule(native.OP_BOUNDARY_CORE, edit_body(status="Replay"))
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason")) == (1, "boundary", "boundary_response_unvalidated"),
                   f"unproven boundary replay must stop before action: {code} {report}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(report.get("action_attempted") is False and 31 not in ops and 23 not in ops
                   and len(list(Path(evidence_dir).iterdir())) == 0,
                   f"replay must not reach outcome/settle/action: {ops} {report}")
            return "1/boundary/replay-unvalidated action=false", f"ops {ops}; no file"
    finally:
        conn.close()


def case_a5_execute_reread_mismatch(ctx):
    import tempfile
    conn = ctx.connect()
    try:
        owner, fence, execution_id, record, auth = ctx.fresh(conn, "a5execrm")
        envelope = native.make_obligation_create_envelope(execution_id, POLICY)
        transport, driver = _execute_driver(conn)
        transport.add_rule(native.OP_REREAD_BOUNDARY, edit_facts(boundary_id="bnd-wrong-" + uuid.uuid4().hex[:8]))
        with tempfile.TemporaryDirectory(prefix="v29-e5-") as evidence_dir:
            code, report = driver.execute(record, auth, evidence_dir, envelope)
            capture_outcome(code, report)
            expect((code, report.get("stage"), report.get("reason"))
                   == (1, "boundary_visibility", "boundary_visibility_doubt"),
                   f"mismatched boundary reread must stop before action: {code} {report}")
            ops = [json.loads(r).get("op") for r in transport.requests]
            expect(report.get("action_attempted") is False and 31 not in ops and 23 not in ops
                   and len(list(Path(evidence_dir).iterdir())) == 0,
                   f"reread mismatch must not reach outcome/settle/action: {ops} {report}")
            return "1/boundary_visibility action=false", f"ops {ops}; no file"
    finally:
        conn.close()


_NONOWNED_CACHE = None


def _nonowned_rows():
    global _NONOWNED_CACHE
    if _NONOWNED_CACHE is not None:
        return _NONOWNED_CACHE
    import subprocess
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + env.get("PATH", "")
    command = ["cargo", "test", "--release", "--locked", "--offline", "--features", "v29_custody",
               "--test", "export_abi", "--", "--nocapture"]
    result = subprocess.run(command, cwd=native.CRATE_DIR, env=env, capture_output=True, text=True, timeout=600)
    expect(result.returncode == 0, f"non-owned round-trip Rust ABI fixture failed: {result.stderr[-240:]}")
    rows = {}
    for line in result.stdout.splitlines():
        if line.startswith("nonowned_lane|"):
            fields = dict(part.split("=", 1) for part in line.split("|")[1:] if "=" in part)
            rows[fields.get("case")] = fields
    expected = {"positive", "altered_second", "negative_second", "conflict_second", "fresh_second"}
    expect(set(rows) == expected, f"non-owned fixture rows mismatch: {sorted(rows)}")
    _NONOWNED_CACHE = rows
    return rows


def case_a5_round_trip_nonowned_positive(_ctx):
    rows = _nonowned_rows()
    row = rows["positive"]
    capture_outcome(row.get("code"), None)
    expect(row.get("code") == "4" and row.get("id_written") == "true",
           f"non-owned exact replay must export 4 with original id: {row}")
    return f"nonowned code={row.get('code')} id={row.get('id_written')}", "ABI-safe Rust fixture export_abi"


def case_a5_round_trip_nonowned_rejected_second(_ctx):
    rows = _nonowned_rows()
    altered = rows["altered_second"]
    negative = rows["negative_second"]
    fresh = rows["fresh_second"]
    capture_outcome(fresh.get("code"), None)
    expect(altered.get("code") == "3" and altered.get("id_written") == "false",
           f"non-owned contradictory second presentation must fail closed: {altered}")
    expect(negative.get("code") == "3" and negative.get("id_written") == "false",
           f"non-owned malformed second presentation must fail closed: {negative}")
    expect(fresh.get("code") == "3" and fresh.get("id_written") == "false",
           f"non-owned second fresh mint must never be success: {fresh}")
    return "nonowned altered/malformed/fresh second all 3 no id", "ABI-safe Rust fixture export_abi"


def case_a6_evidence_append_io_failure(_ctx):
    import tempfile
    lib = native._library()
    lib.v29_evidence_open.restype = ctypes.c_void_p
    lib.v29_evidence_open.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    lib.v29_evidence_append.restype = ctypes.c_int64
    lib.v29_evidence_append.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t,
                                        ctypes.c_char_p, ctypes.c_size_t]
    lib.v29_evidence_close.argtypes = [ctypes.c_void_p]
    with tempfile.TemporaryDirectory(prefix="v29-ev-io-") as directory:
        store = lib.v29_evidence_open(directory.encode(), len(directory))
        expect(bool(store), "io-failure lane evidence store opens")
        try:
            occupied = Path(directory) / "ref-io"
            occupied.write_bytes(b"original")
            code = lib.v29_evidence_append(store, b"ref-io", 6, b"new", 3)
            capture_outcome(code, None)
            expect(int(code) == -3, f"failed append must be io error -3, saw {code}")
            expect(occupied.read_bytes() == b"original", "failed append must not overwrite existing evidence")
        finally:
            lib.v29_evidence_close(store)
    return "append io=-3 original unchanged", "error is not durability"


def case_a6_probe_negative_callback(_ctx):
    with native.NativeProbe() as probe:
        def explode(_kind):
            raise RuntimeError("probe negative")
        code = probe.step(native.CALL_PY_EXCEPTION, explode)
        capture_outcome(code, None)
        expect(code == native.PYTHON_EXCEPTION, f"negative callback must remain failure, saw {code}")
        expect("probe negative" in probe.handler_error(), "negative callback diagnostic preserved")
    return "step=-3 diagnostic", "no exception-to-success conversion"


def case_a6_probe_nested_refusal(_ctx):
    with native.NativeProbe() as probe:
        code = probe.step(native.CALL_REENTRANT, lambda _kind: probe.nested())
        capture_outcome(code, None)
        expect(code == native.NESTED_CALL_REFUSED, f"nested callback must be refused, saw {code}")
        expect(probe.nested() == native.OK, "reentrancy guard must be released after refusal")
    return "nested=-1 then guard released", "reentrancy is not success"


def case_a6_probe_contained_panic(_ctx):
    with native.NativeProbe() as probe:
        code = probe.panic_probe()
        capture_outcome(code, None)
        expect(code == native.PANIC_CONTAINED, f"contained panic must remain failure, saw {code}")
        expect("deliberate boundary panic" in probe.last_error(), "contained panic diagnostic preserved")
        expect(probe.step(native.CALL_THREAD, lambda _kind: 0) == native.OK,
               "probe must survive contained panic without poisoning")
    return "panic=-2 probe survives", "panic is contained not committed"


def case_a6_probe_txn_unknown_verdict(_ctx):
    with native.NativeProbe() as probe:
        expect(probe.txn(native.CALL_TX_BEGIN) == native.OK, "txn begin marker recorded")
        expect(probe.txn(native.TXN_UNKNOWN) == native.OK, "txn unknown marker recording itself succeeds")
        verdict = probe.txn_verdict()
        capture_outcome(verdict, None)
        expect(verdict == native.UNKNOWN_COMMIT,
               f"recorded unknown must produce UNKNOWN_COMMIT verdict, saw {verdict}")
    return "txn marker 0 verdict=-6", "recording marker is not ledger commit"


def case_a6_probe_bad_buffer_length(_ctx):
    with native.NativeProbe() as probe:
        expect(probe.buffer_check(64) == native.OK, "buffer length 64 control must be exact success")
        bad_length = probe.buffer_check(65)
        capture_outcome(bad_length, None)
        expect(bad_length == native.BUFFER_MISMATCH,
               "bad buffer length 65 must be a probe failure, not success")
    return "buffer 64=0 65=-4", "oversize claim rejected explicitly"


def case_a6_legacy_dispatch_fabricated_create(_ctx):
    execution_id = "legacy-bad-create-" + uuid.uuid4().hex[:8]
    scripted = ScriptedLedger({
        native.OP_CREATE: b"not-a-created-obligation",
        native.OP_CLAIM: native.legacy_state_response(native.OP_CLAIM, execution_id, "executing", 2).encode(),
        native.OP_READ_STATE: native.legacy_state_response(native.OP_READ_STATE, execution_id, "executing", 2).encode(),
    })
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3 and body == "", f"fabricated create bytes must not export success: {code} {body!r}")
    expect(scripted.calls == [native.OP_CREATE], f"fabricated create must stop before claim: {scripted.calls}")
    return "3 empty body", "arbitrary positive create bytes rejected"


def case_a6_legacy_dispatch_fabricated_claim(_ctx):
    execution_id = "legacy-bad-claim-" + uuid.uuid4().hex[:8]
    scripted = ScriptedLedger({
        native.OP_CREATE: native.legacy_state_response(native.OP_CREATE, execution_id, "planned", 1).encode(),
        native.OP_CLAIM: b"not-a-claim-acknowledgement",
        native.OP_READ_STATE: native.legacy_state_response(native.OP_READ_STATE, execution_id, "executing", 2).encode(),
        native.OP_RECONCILE_READ: native.legacy_state_response(native.OP_RECONCILE_READ, execution_id, "executing", 2).encode(),
    })
    code, body = _legacy_dispatch(scripted, execution_id)
    capture_outcome(code, body)
    expect(code == 3 and body == "executing:2", f"fabricated claim bytes must not export success: {code} {body!r}")
    expect(scripted.calls == [native.OP_CREATE, native.OP_CLAIM, native.OP_RECONCILE_READ],
           f"fabricated claim must force reconcile rather than read-state success: {scripted.calls}")
    return "3 observation executing:2", "arbitrary positive claim bytes rejected"


def _round_trip_owned_into(transport, execution_id, idem, fence, out):
    lib = native._library()
    lib.v29_owner_permit_round_trip_owned.restype = ctypes.c_int64
    lib.v29_owner_permit_round_trip_owned.argtypes = [
        native.LEDGER_CALL, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t,
        ctypes.c_char_p, ctypes.c_size_t, ctypes.c_void_p, ctypes.c_size_t]
    return int(lib.v29_owner_permit_round_trip_owned(
        transport.callback, execution_id.encode(), len(execution_id), idem.encode(), len(idem),
        fence.encode(), len(fence), out, len(out)))


def case_a5_round_trip_owned_reused_output_rejections(ctx):
    """Raw ABI: a prior success ID must not survive completed first/second rejections."""
    conn = ctx.connect()
    try:
        out = ctypes.create_string_buffer(4096)
        transport, control_execution, control_record, control_fence = _rt_fixture(ctx, conn, "rt-reuse-control")
        control_code = _round_trip_owned_into(
            transport, control_execution, control_record["idempotency_key"], control_fence, out)
        control_output = out.value.decode()
        expect(control_code == 4 and control_output, f"pristine round-trip control failed: {control_code} {control_output!r}")
        control_rows = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (control_execution,))
        expect(control_rows == 1, f"control boundary must be durable exactly once, saw {control_rows}")
        stored_control = scalar(conn, "SELECT boundary_id FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (control_execution,))
        expect(stored_control == control_output, "control output must be the durable original boundary ID")
        good = bytes(out.raw)

        def conflict_payload(payload):
            body = load(payload)
            body["status"] = "Conflict"; body["reason"] = "missing_intent"; body["facts"] = {}
            return canonical(body)

        def contradictory_replay(payload):
            body = load(payload); facts = dict(body["facts"])
            committed = int(facts["committed_at_ms"]); expiry = int(facts["authorization_expiry_ms"])
            facts["committed_at_ms"] = str(max(1, min(committed + 1, expiry)))
            body["facts"] = facts
            return canonical(body)

        def fresh_mint(payload):
            body = load(payload); body["status"] = "Committed"
            return canonical(body)

        lanes = [
            ("first_conflict", conflict_payload, 1, 2, "missing_intent", 1),
            ("first_malformed", raw_bytes(b"{broken"), 1, 3, "boundary_wire_unknown", 1),
            ("second_contradiction", contradictory_replay, 2, 3, "boundary_response_unvalidated", 2),
            ("second_conflict", conflict_payload, 2, 2, "missing_intent", 2),
            ("second_fresh_mint", fresh_mint, 2, 3, "recovery_lane_write_reported", 2),
        ]
        for name, payload_hook, occurrence, expected_code, expected_output, boundary_calls in lanes:
            transport, execution_id, record, fence = _rt_fixture(ctx, conn, "rt-reuse-" + name)
            transport.add_rule(native.OP_BOUNDARY_CORE, payload_hook, occurrence=occurrence)
            out.raw = good
            before = out.value.decode()
            request_count = len(transport.requests)
            code = _round_trip_owned_into(transport, execution_id, record["idempotency_key"], fence, out)
            after = out.value.decode()
            boundary_ops = [json.loads(item) for item in transport.requests[request_count:]
                            if json.loads(item).get("op") == native.OP_BOUNDARY_CORE]
            rows = scalar(conn, "SELECT count(*) FROM v29_exec.dispatch_boundaries WHERE execution_id=%s", (execution_id,))
            if name == "second_fresh_mint":
                capture_outcome(code, None, reason=after or None)
            expect(before == stored_control, f"{name} lane must reuse initialized success storage, saw {before!r}")
            expect(code == expected_code and after == expected_output,
                   f"{name} rejection must replace stale boundary facts with the typed diagnostic: {code} {after!r}")
            expect(after != stored_control, f"{name} exposed the earlier boundary ID as current output")
            expect(len(boundary_ops) == boundary_calls,
                   f"{name} boundary callback count/order mismatch: {[item.get('boundary_write') for item in boundary_ops]}")
            expect(rows == 1, f"{name} SQL truth must remain exactly one durable boundary, saw {rows}")

        constructor_lanes = (
            ("empty_execution_id", "", control_record["idempotency_key"]),
            ("empty_idempotency_key", control_execution, ""),
        )
        constructor_results = []
        for name, lane_execution_id, lane_idempotency_key in constructor_lanes:
            out.raw = good
            before = out.value.decode()
            scripted = ScriptedLedger({})
            code = _round_trip_owned_into(
                scripted, lane_execution_id, lane_idempotency_key, control_fence, out)
            after = out.value.decode()
            constructor_results.append((name, before, code, tuple(scripted.calls), after))
        expect(tuple((item[0], item[1]) for item in constructor_results) == (
            ("empty_execution_id", stored_control),
            ("empty_idempotency_key", stored_control)),
            f"constructor lanes must reuse initialized success storage in order: {constructor_results!r}")
        expect(tuple(item[2] for item in constructor_results) == (1, 1),
               f"constructor refusal codes mismatch: {constructor_results!r}")
        expect(tuple(item[3] for item in constructor_results) == ((), ()),
               f"constructor refusal must not enter ledger callbacks: {constructor_results!r}")
        expect(tuple(item[4] for item in constructor_results) == ("", ""),
               f"constructor refusal must erase stale output: {constructor_results!r}")
        return "first/second rejections write typed diagnostics, never stale ID", "one durable boundary per independent fixture"
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# A7 — deterministic conservative action-edge clock arithmetic.
# ---------------------------------------------------------------------------

_CLOCK_SQL_FRACTIONAL_BASE_MS = 1_700_000_000_000


class _FractionalClockCursor:
    def __init__(self):
        self.sql = ""

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, _params=None):
        self.sql = str(sql)

    def fetchone(self):
        if "ceil(extract(epoch from clock_timestamp()) * 1000)" in self.sql:
            return (_CLOCK_SQL_FRACTIONAL_BASE_MS + 1,)
        if "floor(extract(epoch from clock_timestamp()) * 1000)" in self.sql:
            return (_CLOCK_SQL_FRACTIONAL_BASE_MS,)
        raise RuntimeError("unexpected controlled clock SQL")


class _FractionalClockConnection:
    def cursor(self):
        return _FractionalClockCursor()


def case_a7_clock_sql_sample_ceiling(_ctx):
    adapter = ledger.attach_connection(ledger.PermitSqlAdapter(), _FractionalClockConnection())
    reply = adapter.clock_sample({})
    upper = int(reply["facts"]["db_time_upper_bound_ms"])
    capture_outcome(0, None)
    expect(upper == _CLOCK_SQL_FRACTIONAL_BASE_MS + 1,
           f"fractional op32 DB clock sample must use the millisecond ceiling, saw {upper}")
    floor_sample = ledger._ms_now(_FractionalClockConnection().cursor())
    expect(floor_sample == _CLOCK_SQL_FRACTIONAL_BASE_MS,
           f"_ms_now must retain floor semantics outside op32, saw {floor_sample}")
    return "op32 ceil / _ms_now floor", "controlled fractional SQL cursor"


def _run_clock_bound_test(test_name: str):
    import subprocess
    env = dict(os.environ)
    env["PATH"] = str(Path.home() / ".cargo/bin") + os.pathsep + env.get("PATH", "")
    command = ["cargo", "test", "--release", "--locked", "--offline", "--features", "v29_custody",
               "--test", "clock_bounds", test_name, "--", "--exact", "--nocapture"]
    return subprocess.run(command, cwd=native.CRATE_DIR, env=env, capture_output=True, text=True, timeout=600)


def _clock_bound_case(test_name: str, label: str):
    result = _run_clock_bound_test(test_name)
    capture_outcome(result.returncode, None)
    detail = (result.stderr or result.stdout).strip().splitlines()
    expect(result.returncode == 0,
           f"{label}: {(detail[-1] if detail else 'no cargo output')[:180]}")
    return f"{test_name}=0", "deterministic integer arithmetic, no sleep"


def case_a7_clock_fractional_ceiling(_ctx):
    return _clock_bound_case("fractional_microsecond_inputs_round_up",
                             "fractional microsecond inputs must round up to milliseconds")


def case_a7_clock_bound_includes_rtt(_ctx):
    return _clock_bound_case("bound_includes_rtt",
                             "conservative action-edge bound must include ceiling RTT")


def case_a7_clock_bound_includes_elapsed(_ctx):
    return _clock_bound_case("bound_includes_post_finish_elapsed",
                             "conservative action-edge bound must include ceiling post-finish elapsed time")


def case_a7_clock_bound_includes_rate_margin(_ctx):
    return _clock_bound_case("bound_includes_rate_margin",
                             "conservative action-edge bound must include the checked rate margin")


def case_a7_clock_freshness_total_age(_ctx):
    return _clock_bound_case("freshness_uses_rate_adjusted_total_age_boundary",
                             "clock freshness must use the rate-adjusted total RTT plus post-finish age at its exact boundary")


def case_a7_clock_expiry_edge(_ctx):
    return _clock_bound_case("expiry_accepts_equality_rejects_first_overdue_ms",
                             "action completion must pass at expiry equality and reject expiry plus one millisecond")


def case_a7_clock_lease_edge(_ctx):
    return _clock_bound_case("lease_accepts_exact_requirement_rejects_one_ms_short",
                             "lease must pass exact required coverage and reject one millisecond short")


def case_a7_clock_overflow_fail_closed(_ctx):
    return _clock_bound_case("overflow_and_saturating_inputs_fail_closed",
                             "overflow and lease-before-now arithmetic must fail closed")


def case_a7_clock_sql_real_pg_fractional(ctx):
    # Real-PostgreSQL integration evidence for the op32 fractional ceiling.  The
    # controlled fake-cursor lane proves which SQL text op32 issues; this lane proves
    # what that SQL does in a real database and that the op32 path executes end-to-end.
    # The fixed timestamptz literal has exactly half a millisecond above an integer
    # millisecond, so correct ceil/floor bracketing is deterministic integer evidence.
    from datetime import datetime, timezone
    epoch_dt = datetime(1970, 1, 1, tzinfo=timezone.utc)
    sample_dt = datetime(2001, 2, 3, 4, 5, 6, 789500, tzinfo=timezone.utc)
    delta = sample_dt - epoch_dt
    total_us = delta.days * 86_400_000_000 + delta.seconds * 1_000_000 + delta.microseconds
    if total_us % 1_000 != 500:
        raise RuntimeError("fixture epoch must end in exactly half a millisecond")
    floor_ms = total_us // 1_000
    conn = ctx.connect()
    try:
        literal = "TIMESTAMPTZ '2001-02-03 04:05:06.7895+00'"
        ceil_val = int(scalar(conn, f"SELECT ceil(extract(epoch from {literal}) * 1000)::bigint"))
        floor_val = int(scalar(conn, f"SELECT floor(extract(epoch from {literal}) * 1000)::bigint"))
        capture_outcome(0, None)
        expect(ceil_val == floor_ms + 1 and floor_val == floor_ms and ceil_val - floor_val == 1,
               f"real PostgreSQL ceil must round the fractional-millisecond epoch up exactly: "
               f"ceil={ceil_val} floor={floor_val} expected_floor={floor_ms}")
        pre = int(scalar(conn, "SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint"))
        adapter = ledger.attach_connection(ledger.PermitSqlAdapter(), conn)
        reply = adapter.clock_sample({})
        result = int(reply["facts"]["db_time_upper_bound_ms"])
        post = int(scalar(conn, "SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint"))
        conn.rollback()
        expect(pre <= result <= post + 1,
               f"real op32 upper bound must bracket the sample instant: pre={pre} result={result} post={post}")
    finally:
        conn.close()
    return "real pg fractional ceil + op32 bracket", "scratch PostgreSQL execution"


# ---------------------------------------------------------------------------
# Runner.
# ---------------------------------------------------------------------------

EXPECTED_OUTCOMES = {
    "a1_boundary_expiry_mismatch": (3, "Unknown", "boundary_response_unvalidated"),
    "a2_claim_ticket_mismatch": (3, "Unknown", "claim_response_unvalidated"),
    "a2_revalidate_deadline_overflow": (3, "Unknown", "revalidate_response_unvalidated"),
    "a2_settle_outcome_digest_mismatch": (3, "Unknown", "settle_response_unvalidated"),
    "a2_reconcile_outcome_digest_mismatch": (3, "Unknown", "reconcile_response_unvalidated"),
    "a2_reconcile_impossible_reason": (3, "Unknown", "reconcile_response_unvalidated"),
    "a2_reread_record_outer_ticket": (3, "Corrupt", "record_response_unvalidated"),
    "a2_reread_boundary_wrong_record": (3, "Corrupt", "boundary_reread_response_unvalidated"),
    "a2_common_parser_wrong_schema": (3, "Unknown", "claim_wire_unknown"),
    "a2_common_parser_wire_garbage": (3, "Unknown", "boundary_wire_unknown"),
    "a2_common_parser_wrong_op": (3, "Unknown", "claim_wire_unknown"),
    "a2_common_parser_negative_length": (3, "Unknown", "claim_wire_unknown"),
    "a2_common_parser_oversize_length": (3, "Unknown", "claim_wire_unknown"),
    "a3_positive_session_control": (0, "Committed", OUTCOME_NA),
    "a3_boundary_exact_replay": (4, "Replay", OUTCOME_NA),
    "a3_settle_exact_replay": (4, "Replay", OUTCOME_NA),
    "a3_reread_missing": (0, "Missing", OUTCOME_NA),
    "a3_extra_fact_rejection": (3, "Unknown", "claim_response_unvalidated"),
    "a3_reconcile_adopted_vs_debt": (0, "Debt", OUTCOME_NA),
    "a4_missing_rust_permit": (2, "Conflict", "missing_rust_permit"),
    "a4_malformed_input": (1, "Invalid", "malformed_request"),
    "a4_wrong_thread_refusal": (1, "Invalid", "thread_affinity_violated"),
    "a4_exact_fit_and_short_delivery": (-1, OUTCOME_NA, OUTCOME_NA),
    "a4_null_output": (-1, OUTCOME_NA, OUTCOME_NA),
    "a4_stale_buffer_no_success": (3, "Unknown", "revalidate_response_unvalidated"),
    "a4_post_good_local_rejection": (1, "Invalid", "outstanding_claim"),
    "a5_execute_positive": (0, OUTCOME_NA, "committed"),
    "a5_execute_boundary_expiry": (1, OUTCOME_NA, "boundary_response_unvalidated"),
    "a5_execute_create_contradiction": (1, OUTCOME_NA, "obligation_create_not_committed"),
    "a5_execute_outcome_handoff_negative": (3, OUTCOME_NA, "outcome_handoff_unvalidated"),
    "a5_execute_create_wrong_obligation": (1, OUTCOME_NA, "obligation_create_not_committed"),
    "a5_execute_create_stale_replay": (1, OUTCOME_NA, "obligation_create_not_committed"),
    "a5_execute_create_reason_contradiction": (1, OUTCOME_NA, "obligation_create_not_committed"),
    "a5_execute_boundary_replay": (1, OUTCOME_NA, "boundary_response_unvalidated"),
    "a5_execute_reread_mismatch": (1, OUTCOME_NA, "boundary_visibility_doubt"),
    "a5_round_trip_owned_positive": (4, OUTCOME_NA, OUTCOME_NA),
    "a5_round_trip_owned_altered_second": (3, OUTCOME_NA, "boundary_response_unvalidated"),
    "a5_round_trip_owned_second_negative": (3, OUTCOME_NA, "boundary_wire_unknown"),
    "a5_round_trip_owned_second_conflict": (2, OUTCOME_NA, "missing_intent"),
    "a5_round_trip_owned_reused_output_rejections": (3, OUTCOME_NA, "recovery_lane_write_reported"),
    "a5_round_trip_nonowned_positive": (4, OUTCOME_NA, OUTCOME_NA),
    "a5_round_trip_nonowned_rejected_second": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_clock_positive": (OUTCOME_POSITIVE_INT, OUTCOME_NA, OUTCOME_NA),
    "a6_clock_negative_lanes": (-1, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_positive": (0, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_fabricated_create": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_fabricated_claim": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_fabricated_read": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_wrong_identity": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_wrong_generation": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_underreported_read": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_parser_predicates": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_delimiter_refusal": (1, OUTCOME_NA, OUTCOME_NA),
    "a6_legacy_dispatch_unknown_recovery": (3, OUTCOME_NA, OUTCOME_NA),
    "a6_idle_lanes": (1, OUTCOME_NA, OUTCOME_NA),
    "a6_process_admit_lanes": (1, OUTCOME_NA, "root_entry_malformed"),
    "a6_evidence_append_lanes": (-2, OUTCOME_NA, OUTCOME_NA),
    "a6_probe_lanes": (-4, OUTCOME_NA, OUTCOME_NA),
    "a6_evidence_append_io_failure": (-3, OUTCOME_NA, OUTCOME_NA),
    "a6_probe_negative_callback": (-3, OUTCOME_NA, OUTCOME_NA),
    "a6_probe_nested_refusal": (-1, OUTCOME_NA, OUTCOME_NA),
    "a6_probe_contained_panic": (-2, OUTCOME_NA, OUTCOME_NA),
    "a6_probe_bad_buffer_length": (-4, OUTCOME_NA, OUTCOME_NA),
    "a6_probe_txn_unknown_verdict": (-6, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_sql_sample_ceiling": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_fractional_ceiling": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_bound_includes_rtt": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_bound_includes_elapsed": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_bound_includes_rate_margin": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_freshness_total_age": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_expiry_edge": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_lease_edge": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_overflow_fail_closed": (0, OUTCOME_NA, OUTCOME_NA),
    "a7_clock_sql_real_pg_fractional": (0, OUTCOME_NA, OUTCOME_NA),
}

MANIFEST = [
    ("a1_boundary_expiry_mismatch", "A1", "v29_owner_session_boundary", 21, case_a1_boundary_expiry_mismatch),
    ("a2_claim_ticket_mismatch", "A2", "v29_owner_session_claim", 20, case_a2_claim_ticket_mismatch),
    ("a2_revalidate_deadline_overflow", "A2", "v29_owner_session_revalidate", 22, case_a2_revalidate_deadline_overflow),
    ("a2_settle_outcome_digest_mismatch", "A2", "v29_owner_session_settle", 23, case_a2_settle_outcome_digest_mismatch),
    ("a2_reconcile_outcome_digest_mismatch", "A2", "v29_owner_session_reconcile", 24, case_a2_reconcile_outcome_digest_mismatch),
    ("a2_reconcile_impossible_reason", "A2", "v29_owner_session_reconcile", 24, case_a2_reconcile_impossible_reason),
    ("a2_reread_record_outer_ticket", "A2", "v29_owner_session_reread_record", 25, case_a2_reread_record_outer_ticket),
    ("a2_reread_boundary_wrong_record", "A2", "v29_owner_session_reread_boundary", 26, case_a2_reread_boundary_wrong_record),
    ("a2_common_parser_wrong_schema", "A2", "v29_owner_session_claim", 20, case_a2_common_parser_wrong_schema),
    ("a2_common_parser_wire_garbage", "A2", "v29_owner_session_boundary", 21, case_a2_common_parser_wire_garbage),
    ("a2_common_parser_wrong_op", "A2", "v29_owner_session_claim", 20, case_a2_common_parser_wrong_op),
    ("a2_common_parser_negative_length", "A2", "v29_owner_session_claim", 20, case_a2_common_parser_negative_length),
    ("a2_common_parser_oversize_length", "A2", "v29_owner_session_claim", 20, case_a2_common_parser_oversize_length),
    ("a3_positive_session_control", "A3", "v29_owner_session_claim+v29_owner_session_boundary", "20/21", case_a3_positive_session_control),
    ("a3_boundary_exact_replay", "A3", "v29_owner_session_boundary", 21, case_a3_boundary_exact_replay),
    ("a3_settle_exact_replay", "A3", "v29_owner_session_settle", 23, case_a3_settle_exact_replay),
    ("a3_reread_missing", "A3", "v29_owner_session_reread_record+v29_owner_session_reread_boundary", "25/26", case_a3_reread_missing),
    ("a3_extra_fact_rejection", "A3", "v29_owner_session_claim", 20, case_a3_extra_fact_rejection),
    ("a3_reconcile_adopted_vs_debt", "A3", "v29_owner_session_reconcile", 24, case_a3_reconcile_adopted_vs_debt),
    ("a4_missing_rust_permit", "A4", "v29_owner_session_boundary", 21, case_a4_missing_rust_permit),
    ("a4_malformed_input", "A4", "v29_owner_session_claim", 20, case_a4_malformed_input),
    ("a4_wrong_thread_refusal", "A4", "v29_owner_session_claim", 20, case_a4_wrong_thread_refusal),
    ("a4_exact_fit_and_short_delivery", "A4", "v29_owner_session_boundary", 21, case_a4_exact_fit_and_short_delivery),
    ("a4_null_output", "A4", "v29_owner_session_boundary", 21, case_a4_null_output),
    ("a4_stale_buffer_no_success", "A4", "v29_owner_session_revalidate", 22, case_a4_stale_buffer_no_success),
    ("a4_post_good_local_rejection", "A4", "v29_owner_session_claim", 20, case_a4_post_good_local_rejection),
    ("a5_execute_positive", "A5", "v29_owner_execute", "30/20/21/26/32/22/7/31/23", case_a5_execute_positive),
    ("a5_execute_boundary_expiry", "A5", "v29_owner_execute", 21, case_a5_execute_boundary_expiry),
    ("a5_execute_create_contradiction", "A5", "v29_owner_execute", 30, case_a5_execute_create_contradiction),
    ("a5_execute_create_wrong_obligation", "A5", "v29_owner_execute", 30, case_a5_execute_create_wrong_obligation),
    ("a5_execute_create_stale_replay", "A5", "v29_owner_execute", 30, case_a5_execute_create_stale_replay),
    ("a5_execute_create_reason_contradiction", "A5", "v29_owner_execute", 30, case_a5_execute_create_reason_contradiction),
    ("a5_execute_boundary_replay", "A5", "v29_owner_execute", 21, case_a5_execute_boundary_replay),
    ("a5_execute_reread_mismatch", "A5", "v29_owner_execute", 26, case_a5_execute_reread_mismatch),
    ("a5_execute_outcome_handoff_negative", "A5", "v29_owner_execute", 31, case_a5_execute_outcome_handoff_negative),
    ("a5_round_trip_owned_positive", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_positive),
    ("a5_round_trip_owned_altered_second", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_altered_second),
    ("a5_round_trip_owned_second_negative", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_second_negative),
    ("a5_round_trip_owned_second_conflict", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_second_conflict),
    ("a5_round_trip_owned_reused_output_rejections", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_reused_output_rejections),
    ("a5_round_trip_nonowned_positive", "A5", "v29_owner_permit_round_trip", 21, case_a5_round_trip_nonowned_positive),
    ("a5_round_trip_nonowned_rejected_second", "A5", "v29_owner_permit_round_trip", 21, case_a5_round_trip_nonowned_rejected_second),
    ("a6_clock_positive", "A6", "v29_owner_clock_ms", 6, case_a6_clock_positive),
    ("a6_clock_negative_lanes", "A6", "v29_owner_clock_ms", 6, case_a6_clock_negative_lanes),
    ("a6_legacy_dispatch_positive", "A6", "v29_owner_dispatch", "1/2/3", case_a6_legacy_dispatch_positive),
    ("a6_legacy_dispatch_fabricated_create", "A6", "v29_owner_dispatch", 1, case_a6_legacy_dispatch_fabricated_create),
    ("a6_legacy_dispatch_fabricated_claim", "A6", "v29_owner_dispatch", 2, case_a6_legacy_dispatch_fabricated_claim),
    ("a6_legacy_dispatch_fabricated_read", "A6", "v29_owner_dispatch", 3, case_a6_legacy_dispatch_fabricated_read),
    ("a6_legacy_dispatch_wrong_identity", "A6", "v29_owner_dispatch", 3, case_a6_legacy_dispatch_wrong_identity),
    ("a6_legacy_dispatch_wrong_generation", "A6", "v29_owner_dispatch", 3, case_a6_legacy_dispatch_wrong_generation),
    ("a6_legacy_dispatch_underreported_read", "A6", "v29_owner_dispatch", 3, case_a6_legacy_dispatch_underreported_read),
    ("a6_legacy_dispatch_parser_predicates", "A6", "v29_owner_dispatch", 3, case_a6_legacy_dispatch_parser_predicates),
    ("a6_legacy_dispatch_delimiter_refusal", "A6", "v29_owner_dispatch", 1, case_a6_legacy_dispatch_delimiter_refusal),
    ("a6_legacy_dispatch_unknown_recovery", "A6", "v29_owner_dispatch", "2/5", case_a6_legacy_dispatch_unknown_recovery),
    ("a6_idle_lanes", "A6", "v29_owner_is_idle", 7, case_a6_idle_lanes),
    ("a6_process_admit_lanes", "A6", "v29_process_admit", "na", case_a6_process_admit_lanes),
    ("a6_evidence_append_lanes", "A6", "v29_evidence_append", "na", case_a6_evidence_append_lanes),
    ("a6_probe_lanes", "A6", "v29_probe_buffer_check", "na", case_a6_probe_lanes),
    ("a6_evidence_append_io_failure", "A6", "v29_evidence_append", "na", case_a6_evidence_append_io_failure),
    ("a6_probe_negative_callback", "A6", "v29_probe_step", "na", case_a6_probe_negative_callback),
    ("a6_probe_nested_refusal", "A6", "v29_probe_step+v29_probe_nested", "na", case_a6_probe_nested_refusal),
    ("a6_probe_contained_panic", "A6", "v29_probe_panic", "na", case_a6_probe_contained_panic),
    ("a6_probe_bad_buffer_length", "A6", "v29_probe_buffer_check", "na", case_a6_probe_bad_buffer_length),
    ("a6_probe_txn_unknown_verdict", "A6", "v29_probe_txn+v29_probe_txn_verdict", "na", case_a6_probe_txn_unknown_verdict),
    ("a7_clock_sql_sample_ceiling", "A7", "op32+pg_clock", 32, case_a7_clock_sql_sample_ceiling),
    ("a7_clock_fractional_ceiling", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_fractional_ceiling),
    ("a7_clock_bound_includes_rtt", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_bound_includes_rtt),
    ("a7_clock_bound_includes_elapsed", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_bound_includes_elapsed),
    ("a7_clock_bound_includes_rate_margin", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_bound_includes_rate_margin),
    ("a7_clock_freshness_total_age", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_freshness_total_age),
    ("a7_clock_expiry_edge", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_expiry_edge),
    ("a7_clock_lease_edge", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_lease_edge),
    ("a7_clock_overflow_fail_closed", "A7", "pg_clock::evaluate_action_edge_clock", "pure", case_a7_clock_overflow_fail_closed),
    ("a7_clock_sql_real_pg_fractional", "A7", "op32", 32, case_a7_clock_sql_real_pg_fractional),
]


def format_row(case_id, criterion, symbol, op, verdict, projection, durable, detail, expected, actual) -> str:
    line = (f"row|case={case_id}|criterion={criterion}|symbol={symbol}|op={op}"
            f"|expected_code={expected[0]}|expected_status={expected[1]}|expected_reason={expected[2]}"
            f"|actual_code={actual[0]}|actual_status={actual[1]}|actual_reason={actual[2]}"
            f"|verdict={verdict}|projection={projection or '-'}|durable={durable or '-'}")
    if detail:
        line += f"|detail={detail}"
    return line


def main() -> int:
    global CASES
    CASES = 0
    _witness_provenance()
    native.build(with_custody=True)
    library = native.LIBRARY.resolve()
    if not library.is_file():
        print("export_contract=fail missing loaded dylib")
        return 1
    loader_identity = hashlib.sha256(library.read_bytes()).hexdigest()
    print(f"loader|dylib={library}|sha256={loader_identity}")

    registry = migrations._load_step_registry(profile="g3")
    manifest_ids = {item[0] for item in MANIFEST}
    if set(EXPECTED_OUTCOMES) != manifest_ids:
        print("export_contract=fail structured outcome inventory mismatch")
        return 1
    rows = []
    seen = set()
    failures = 0
    with migrations.ScratchCluster.create(str(uuid.uuid4()), "g3-export-contract") as cluster:
        boot = cluster.connect()
        try:
            migrations._apply_registered_steps(boot, registry)
            login = "v29p_export" + uuid.uuid4().hex[:8]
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
        ctx = Ctx(cluster, login)
        selected = os.environ.get("G3_WITNESS_LANE")
        manifest = MANIFEST
        if selected:
            if not os.environ.get("G3_WITNESS_LOG"):
                raise RuntimeError("G3_WITNESS_LANE requires G3_WITNESS_LOG")
            manifest = [item for item in MANIFEST if item[0] == selected]
            if not manifest:
                raise RuntimeError(f"unknown G3 witness lane: {selected}")
        for case_id, criterion, symbol, op, fn in manifest:
            expected = tuple(str(part) for part in EXPECTED_OUTCOMES.get(case_id, (OUTCOME_NOT_CAPTURED,) * 3))
            if case_id in seen:
                print(format_row(case_id, criterion, symbol, op, "FAIL", "", "", "duplicate case id",
                                 expected, (OUTCOME_NOT_CAPTURED,) * 3), flush=True)
                failures += 1
                continue
            seen.add(case_id)
            row = None
            begin_case_outcome(case_id, expected)
            try:
                projection, durable = fn(ctx)
                expected, actual, outcome_error = finish_case_outcome()
                if outcome_error:
                    if selected:
                        _witness_terminal("assertion_failure", outcome_error)
                        raise CaseFailure(outcome_error)
                    failures += 1
                    row = (case_id, criterion, symbol, op, "FAIL", projection, durable, outcome_error, expected, actual)
                else:
                    row = (case_id, criterion, symbol, op, "PASS", projection, durable, "", expected, actual)
            except CaseFailure as exc:
                if selected:
                    raise
                failures += 1
                raw_actual = _CASE_OUTCOME.get("actual")
                actual = (tuple(outcome_part(part) for part in raw_actual) if raw_actual is not None
                          else (OUTCOME_NOT_CAPTURED,) * 3)
                row = (case_id, criterion, symbol, op, "FAIL", "", "", str(exc), expected, actual)
            except Exception as exc:  # noqa: BLE001 - fixture failure is not semantic rejection
                if selected:
                    raise
                failures += 1
                raw_actual = _CASE_OUTCOME.get("actual")
                actual = (tuple(outcome_part(part) for part in raw_actual) if raw_actual is not None
                          else (OUTCOME_NOT_CAPTURED,) * 3)
                row = (case_id, criterion, symbol, op, "FAIL", "", "", f"fixture_error:{type(exc).__name__}:{exc}", expected, actual)
            rows.append(row)
            r = row
            print(format_row(r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7], r[8], r[9]), flush=True)
    missing = [case_id for case_id, _c, _s, _o, _f in manifest if case_id not in seen]
    if missing:
        for case_id in missing:
            expected = tuple(str(part) for part in EXPECTED_OUTCOMES.get(case_id, (OUTCOME_NOT_CAPTURED,) * 3))
            print(format_row(case_id, "", "", "", "FAIL", "", "", "missing",
                             expected, (OUTCOME_NOT_CAPTURED,) * 3), flush=True)
        failures += len(missing)
    if failures or not rows:
        _witness_terminal("failed", f"cases={len(rows)} failures={failures + (0 if rows else 1)}")
        print(f"export_contract=fail cases={len(rows)} failures={failures + (0 if rows else 1)}")
        return 1
    _witness_terminal("passed", f"cases={len(rows)}")
    print(f"[passed] v29 g3 export contract; cases={len(rows)}; stage=G3-S6")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
