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


def _setup_dispatched(ctx, conn, tag):
    """Drive a real session to a committed boundary; return fixture details."""
    owner, fence, execution_id, record, auth = ctx.fresh(conn, tag)
    transport, session = ctx.session(conn)
    code, claim = session.claim(record, auth)
    expect(code == 0, f"claim control: {code} {claim}")
    code, boundary = session.boundary()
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
        owner, fence, execution_id, record, auth, transport, session, claim, boundary = _setup_dispatched(ctx, conn, "a3pos")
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
            expect(code == 3 and decoded.get("status") == "Unknown",
                   f"stale success must be fully replaced by the typed failure: {code} {decoded}")
            expect(decoded.get("facts") == {}, "no stale facts survive")
            return "failure body replaced stale success", "invocation-local output"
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
        expect(code == 3, f"altered second replay must fail closed with 3, saw {code}")
        expect(raw == b"\x00" * len(raw), "no id written on contradictory replay")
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
        expect(code == 3, f"negative second callback must export 3, saw {code}")
        expect(raw == b"\x00" * len(raw), "no id written")
        return "3 no id", "typed wire failure on second presentation"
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
        expect(code == 2, f"typed conflict on second presentation must export 2, saw {code}")
        expect(raw == b"\x00" * len(raw), "no id written")
        return "2 no id", "typed conflict preserved (scripted at seam)"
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
        expect(int(code) == 0, f"trusted local script must admit: {code} {out.value}")
        outside = b"/etc/passwd"
        out2 = ctypes.create_string_buffer(4096)
        code = lib.v29_process_admit(outside, len(outside), roots, len(roots), out2, len(out2))
        expect(int(code) == 1 and out2.value, f"outside trusted root must refuse with typed text: {code} {out2.value}")
        # A malformed uid entry must not silently map to root.
        bad_roots = (root + "\tnot-a-uid\n").encode()
        out3 = ctypes.create_string_buffer(4096)
        code = lib.v29_process_admit(str(script).encode(), len(str(script)), bad_roots, len(bad_roots), out3, len(out3))
        expect(int(code) == 1, f"malformed uid must refuse admission, not map to root: {code}")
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
        expect(int(lib.v29_probe_buffer_check(probe, 65)) == -4, "buffer_check 65 must be -4")
    finally:
        lib.v29_probe_free(probe)
    return "buffer_check 64=0 65=-4", "native verdicts unchanged"


# ---------------------------------------------------------------------------
# Runner.
# ---------------------------------------------------------------------------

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
    ("a3_positive_session_control", "A3", "v29_owner_session_claim+boundary", "20/21", case_a3_positive_session_control),
    ("a3_boundary_exact_replay", "A3", "v29_owner_session_boundary", 21, case_a3_boundary_exact_replay),
    ("a3_settle_exact_replay", "A3", "v29_owner_session_settle", 23, case_a3_settle_exact_replay),
    ("a3_reread_missing", "A3", "v29_owner_session_reread_record+boundary", "25/26", case_a3_reread_missing),
    ("a3_extra_fact_rejection", "A3", "v29_owner_session_claim", 20, case_a3_extra_fact_rejection),
    ("a3_reconcile_adopted_vs_debt", "A3", "v29_owner_session_reconcile", 24, case_a3_reconcile_adopted_vs_debt),
    ("a4_missing_rust_permit", "A4", "v29_owner_session_boundary", 21, case_a4_missing_rust_permit),
    ("a4_malformed_input", "A4", "v29_owner_session_claim", 20, case_a4_malformed_input),
    ("a4_wrong_thread_refusal", "A4", "v29_owner_session_claim", 20, case_a4_wrong_thread_refusal),
    ("a4_exact_fit_and_short_delivery", "A4", "v29_owner_session_boundary", 21, case_a4_exact_fit_and_short_delivery),
    ("a4_null_output", "A4", "v29_owner_session_boundary", 21, case_a4_null_output),
    ("a4_stale_buffer_no_success", "A4", "v29_owner_session_revalidate", 22, case_a4_stale_buffer_no_success),
    ("a5_execute_positive", "A5", "v29_owner_execute", "30/20/21/26/32/22/7/31/23", case_a5_execute_positive),
    ("a5_execute_boundary_expiry", "A5", "v29_owner_execute", 21, case_a5_execute_boundary_expiry),
    ("a5_execute_create_contradiction", "A5", "v29_owner_execute", 30, case_a5_execute_create_contradiction),
    ("a5_execute_outcome_handoff_negative", "A5", "v29_owner_execute", 31, case_a5_execute_outcome_handoff_negative),
    ("a5_round_trip_owned_positive", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_positive),
    ("a5_round_trip_owned_altered_second", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_altered_second),
    ("a5_round_trip_owned_second_negative", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_second_negative),
    ("a5_round_trip_owned_second_conflict", "A5", "v29_owner_permit_round_trip_owned", 21, case_a5_round_trip_owned_second_conflict),
    ("a6_clock_positive", "A6", "v29_owner_clock_ms", 6, case_a6_clock_positive),
    ("a6_process_admit_lanes", "A6", "v29_process_admit", "na", case_a6_process_admit_lanes),
    ("a6_evidence_append_lanes", "A6", "v29_evidence_append", "na", case_a6_evidence_append_lanes),
    ("a6_probe_lanes", "A6", "v29_probe_buffer_check", "na", case_a6_probe_lanes),
]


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
            if case_id in seen:
                print(f"row|case={case_id}|verdict=FAIL|detail=duplicate case id")
                failures += 1
                continue
            seen.add(case_id)
            row = None
            try:
                projection, durable = fn(ctx)
                row = (case_id, criterion, symbol, op, "PASS", projection, durable, "")
            except CaseFailure as exc:
                if selected:
                    raise
                failures += 1
                row = (case_id, criterion, symbol, op, "FAIL", "", "", str(exc))
            except Exception as exc:  # noqa: BLE001 - fixture failure is not semantic rejection
                if selected:
                    raise
                failures += 1
                row = (case_id, criterion, symbol, op, "FAIL", "", "", f"fixture_error:{type(exc).__name__}:{exc}")
            rows.append(row)
            r = row
            line = (f"row|case={r[0]}|criterion={r[1]}|symbol={r[2]}|op={r[3]}"
                    f"|verdict={r[4]}|projection={r[5] or '-'}|durable={r[6] or '-'}")
            if r[7]:
                line += f"|detail={r[7]}"
            print(line, flush=True)
    missing = [case_id for case_id, _c, _s, _o, _f in manifest if case_id not in seen]
    if missing:
        for case_id in missing:
            print(f"row|case={case_id}|verdict=FAIL|detail=missing")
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
