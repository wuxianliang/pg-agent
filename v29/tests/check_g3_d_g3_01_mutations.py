#!/usr/bin/env python3
"""Fail-closed D-G3-01 mutation audit for the G3-S6 candidate.

The audit deliberately distinguishes three things that a green gate cannot prove by
itself: (1) the expected assertions still exist, (2) each credited behavior is reached
by an independent pristine lane, and (3) a narrow production mutation makes that lane
fail at the named behavioral assertion after its controls.  Mutants are applied only in
serial disposable copies; the candidate tree is never mutated.

F10 report rules for the T5 author (binding rubric; the report itself is intentionally
not written here):
  * write docs/reviews/v29-g3-d-g3-01-conformance-attempt-3.md only after implementation
    and test bytes are frozen and all measurements have completed;
  * register every claim as verified, failed, not run, weaker witness, or out of scope,
    with exact candidate byte/run identity, case IDs, expected/actual observables,
    artifacts, and killed mutation IDs where required;
  * a gate count, callback presence, fixture setup, source match, or compile success is
    not a behavioral witness; unsupported or weaker claims leave D-G3-01 open;
  * include a reviewer-checkable "What this does not prove" section covering native FFI
    versus production callers/deployments, live provider effects, exactly-once IO,
    lease/clock assumptions, cross-host/restart minting, privileged SQL writers,
    untested fields/fault windows/role combinations, mutation survivors, and G4+;
  * reject any report whose claims cannot be traced independently to named executable
    witnesses on the same frozen bytes.  Never edit the rejected prior report.
"""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXTERNAL_PYTHON = Path("/Users/wxl/Projects/pg-agent/.venv/bin/python")
PYTHON = Path(os.environ.get("G3_AUDIT_PYTHON", str(EXTERNAL_PYTHON)))

SUITES = {
    "permit": {
        "script": "v29/tests/test_g3_permit_authority.py",
        "cases": 109,
    },
    "native": {
        "script": "v29/tests/test_g3_native_owner.py",
        "cases": 26,
    },
}

# Closed line inventory re-anchored to the instrumented T4 test bytes.  The total case
# cardinality is checked as well, so deleting an assertion and its registry row cannot
# silently preserve a green audit.
PERMIT_ASSERTION_LINES = frozenset((
    269, 270, 273, 275, 276, 289, 293, 295,
    310, 313, 315, 318, 322, 324, 330, 333,
    342, 359, 362, 386, 389, 392, 405, 407,
    409, 419, 436, 450, 454, 467, 471, 484,
    491, 504, 506, 512, 529, 532, 544, 548,
    552, 588, 601, 605, 609, 619, 622, 636,
    639, 642, 647, 660, 664, 672, 685, 691,
    695, 708, 718, 722, 725, 731, 736, 741,
    752, 775, 790, 796, 800, 804, 816, 828,
    842, 848, 861, 868, 874, 879, 894, 899,
    901, 909, 915, 918, 931, 936, 940, 958,
    967, 980, 991, 1004, 1009, 1024, 1036, 1040,
    1057, 1069, 1076, 1089, 1102,
))
NATIVE_ASSERTION_LINES = frozenset((
    101, 105, 154, 156, 158, 161, 165, 168,
    170, 175, 180, 186, 207, 210, 213, 235,
    267, 289, 307, 327, 346, 369, 370,
))
STRUCTURAL_LINES = {
    "native": frozenset((101, 105)),
    "permit": frozenset(),
}

# Independently transcribed obligation inventory.  Rows below may share a mutation only
# when each row is independently reached in its own selected lane.  Items in
# UNWITNESSED are explicitly not credited by this audit.
REQUIRED_OBLIGATIONS = frozenset((
    "F1-claim-derived-expiry", "F1-expiry-inclusivity", "F2-original-authority",
    "F2-strict-expiry-wire", "F3-definite-rollback-no-rearm",
    "F4-transaction-mode", "F4-rollback-atomicity", "F5-complete-typed-evidence",
    "F5-missing-evidence-debt", "F5-cross-status-evidence-conflict", "POSITIVE-boundary-transition",
    "F5-payload-conflict", "F5-visibility-ambiguity", "F5-witness-time-nonconflict",
    "F8-shared-association", "B1-active-owner-admission", "B2-exact-attempt-no-rewrite",
    "B3-one-outstanding-claim", "B4-single-claim-winner", "B4-distinct-physical-attempt",
    "B5-sql-claimed-guard", "B6-retired-fence", "B7-expired-authorization",
    "B8-ticket-recomputation", "B9-replay-before-freshness", "B12-read-only-replay",
    "B14-stale-revalidate", "B15-settle-conflict", "F6-real-idle-gate",
    "F7-lease-bound", "F7-clock-freshness", "F7-authorization-expiry", "OWNER-thread-affinity",
    "OWNER-integrated-settlement",
))
REQUIRED_BEHAVIORS = frozenset((
    "positive-boundary-transition", "claim-derived-expiry", "expiry-inclusive-equality",
    "replay-before-freshness", "active-owner-admission", "exact-attempt-no-rewrite",
    "one-outstanding-claim", "single-claim-winner", "distinct-physical-attempt",
    "sql-claimed-guard", "retired-fence", "expired-authorization", "ticket-recomputation",
    "read-only-replay-after-ack-loss", "definite-rollback-no-rearm", "stale-revalidate",
    "missing-evidence-debt", "settle-conflict", "cross-status-evidence-conflict",
    "evidence-payload-conflict", "complete-typed-evidence", "witness-time-nonconflict",
    "visibility-ambiguity", "original-authority", "strict-expiry-wire", "shared-association",
    "transaction-autocommit", "transaction-isolation", "capacity-rollback",
    "owner-integrated-settlement", "real-idle-gate", "lease-bound", "clock-freshness",
    "authorization-expiry-action", "thread-affinity",
))


UNWITNESSED = {
    "B5-rust-missing-permit-custody": "no narrow honest mutant can fabricate first-write custody without inventing a permit API",
    "B10-exact-reread-projection": "the integrated reread assertions are retained, but no narrow production mutant isolated projection loss without masking earlier lanes",
    "B11-post-claim-ack-no-remint": "duplicate protection is witnessed in B2/B4, but the exact post-claim-ACK-loss retry lane has no distinct narrow mutant",
    "B13-inflight-conflict-mapping": "the 55P03 fixture is retained as a witness, but no targeted transport mutant isolates only the mapping branch",
    "B16-missing-reread-typing": "missing-shape assertions are retained; no honest narrow mutant was identified",
    "settle-ack-exact-replay": "positive settle replay is retained; the ACK-loss-specific replay lane has no distinct mutant",
    "known-not-sent-positive-settlement": "the missing-proof negative is retained, but the positive seeded-proof lane has no independent production mutant",
    "owner-boundary-ack-no-action": "the no-action behavior is asserted, but continuing after Unknown cannot be narrowly mutated without redesigning the Rust control flow",
    "owner-obligation-cas": "the stale-generation lane is asserted, but bypassing both SQL CAS checks would require a multi-site semantic rewrite rather than a narrow mutant",
    "owner-unprivileged-role": "role enforcement is asserted; weakening database grants is outside the production mutation model",
    "owner-repeat-intent-no-action": "the repeat lane is asserted; its exact stage/no-action split has no narrow targeted mutant",
}


@dataclasses.dataclass(frozen=True)
class Edit:
    path: str
    search: str
    replace: str


@dataclasses.dataclass(frozen=True)
class Row:
    behavior: str
    obligation: str
    suite: str
    lane: str
    target_line: int
    target_fragment: str
    controls: tuple[int, ...]
    edits: tuple[Edit, ...]
    rationale: str


def E(path: str, search: str, replace: str) -> Edit:
    return Edit(path, search, replace)


def R(behavior: str, obligation: str, suite: str, lane: str, target_line: int,
      target_fragment: str, controls: tuple[int, ...], edits: tuple[Edit, ...], rationale: str) -> Row:
    return Row(behavior, obligation, suite, lane, target_line, target_fragment, controls, edits, rationale)


LEDGER = "v29/exec/ledger.py"
NATIVE_PY = "v29/exec/native.py"
OWNER_RS = "v29/exec/native/src/pg_owner_ledger.rs"
LIB_RS = "v29/exec/native/src/lib.rs"

MUT_CONFLICT_UPDATE = (E(LEDGER,
    '"ON CONFLICT DO NOTHING RETURNING execution_id"',
    '"ON CONFLICT (execution_id, attempt) DO UPDATE SET core_state = \'CLAIMED\' RETURNING execution_id"'),)
MUT_IGNORE_TERMINATION = (E(LEDGER,
    '" WHERE owner_id = %s AND termination_evidence IS NULL " + lock,',
    '" WHERE owner_id = %s " + lock,'),)
MUT_REWRITE_AFTER_UNKNOWN = (E(OWNER_RS,
    '("boundary_write", JsonValue::Bool(first_write)),',
    '("boundary_write", JsonValue::Bool(true)),'),)

ROWS = (
    R("positive-boundary-transition", "POSITIVE-boundary-transition", "permit", "positive_unicode_replay", 313,
      "positive boundary must commit", (310,), (E(LEDGER,
        "AND core_state = 'CLAIMED' AND original_fence = %s",
        "AND core_state = 'PLANNED' AND original_fence = %s"),),
      "the atomic CLAIMED-to-DISPATCHED transition is required"),
    R("claim-derived-expiry", "F1-claim-derived-expiry", "permit", "positive_unicode_replay", 324,
      "boundary must store real clock time and exact claim expiry", (310, 313), (E(LEDGER,
        "expiry_ms = int(meta[\"created_at_ms\"]) + int(owner[4])",
        "expiry_ms = int(meta[\"created_at_ms\"]) + int(owner[4]) * 2"),),
      "dropping the original policy bound must be detected"),
    R("expiry-inclusive-equality", "F1-expiry-inclusivity", "permit", "positive_unicode_replay", 333,
      "expiry predicate itself must accept equality", (310,), (E(LEDGER,
        "return int(expiry_ms) < int(now_ms)",
        "return int(expiry_ms) <= int(now_ms)"),),
      "the final authorized millisecond is inclusive"),
    R("replay-before-freshness", "B9-replay-before-freshness", "permit", "positive_unicode_replay", 342,
      "B9 fresh-transaction replay must return exact original receipt", (310, 313, 324), (E(LEDGER,
        "            if existing_boundary is not None:\n                if digest == meta[\"ticket_digest\"]:",
        "            if existing_boundary is not None:\n                if False:"),),
      "immutable replay must precede retirement/freshness"),
    R("active-owner-admission", "B1-active-owner-admission", "permit", "b1_stale_owner", 273,
      "B1 wrong fence must be Invalid/stale_owner", (269, 270), (
        E(LEDGER, "if row is None or row[1] != fence:", "if row is None:"),
        E(LEDGER, 'if record["original_owner"] != auth["owner"] or record["original_fence"] != auth["current_fence"]:', 'if False:'),
      ), "a wrong fence must not be admitted merely because the owner exists"),
    R("exact-attempt-no-rewrite", "B2-exact-attempt-no-rewrite", "permit", "b2_existing_exact_attempt", 293,
      "B2 exact pre-existing attempt must refuse", (289,), MUT_CONFLICT_UPDATE + (
        E(LEDGER,
          '\"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s\",\n                (execution_id, attempt))',
          '\"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s AND false\",\n                (execution_id, attempt))'),
        E(LEDGER,
          '\"SELECT execution_id, attempt FROM v29_exec.execution_records WHERE ticket_digest = %s\",\n                (digest,))',
          '\"SELECT execution_id, attempt FROM v29_exec.execution_records WHERE ticket_digest = %s AND false\",\n                (digest,))'),
      ), "a conflicting insert must not become an update/winner"),
    R("one-outstanding-claim", "B3-one-outstanding-claim", "permit", "b3_occupied_port", 359,
      "B3 occupied-port claim must be local Invalid", (), (E(OWNER_RS,
        "        if self.outstanding.is_some() {\n            return ClaimResult::Invalid(\"outstanding_claim\");\n        }",
        "        if false {\n            return ClaimResult::Invalid(\"outstanding_claim\");\n        }"),),
      "the occupied owner port must refuse a second claim before SQL"),
    R("single-claim-winner", "B4-single-claim-winner", "permit", "b4_cross_thread_duplicate", 389,
      "B4 cross-thread double claim must have one winner", (386,), MUT_CONFLICT_UPDATE,
      "a duplicate insert loser must not be acknowledged as a winner"),
    R("distinct-physical-attempt", "B4-distinct-physical-attempt", "permit", "distinct_physical_attempt", 407,
      "second policy-approved attempt must be insertable", (405,), (E(LEDGER,
        '"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",\n                (execution_id, attempt))\n            if cursor.fetchone() is not None:\n                return _reply("Invalid", reason="intent_already_exists")',
        '"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s",\n                (execution_id,))\n            if cursor.fetchone() is not None:\n                return _reply("Invalid", reason="intent_already_exists")'),),
      "deduplication must use the exact attempt primary key, not the execution id alone"),
    R("sql-claimed-guard", "B5-sql-claimed-guard", "permit", "b5_missing_rust_permit", 436,
      "B5 lower SQL PLANNED row must refuse first write", (419,), (
        E(LEDGER, 'if meta["core_state"] != "CLAIMED":', 'if False:'),
        E(LEDGER, "AND core_state = 'CLAIMED' AND original_fence = %s", "AND core_state IN ('PLANNED','CLAIMED') AND original_fence = %s"),
      ), "SQL must retain an effective CLAIMED guard even below the Rust custody guard"),
    R("retired-fence", "B6-retired-fence", "permit", "b6_retired_fence", 454,
      "B6 stale fence must conflict with no partial boundary", (450,), MUT_IGNORE_TERMINATION,
      "retirement must invalidate the original fence"),
    R("expired-authorization", "B7-expired-authorization", "permit", "b7_expired_authorization", 471,
      "B7 expiry must conflict with rollback", (467,), (E(LEDGER,
        "if self._authorization_expired(expiry_ms, now_ms):",
        "if False:"),),
      "expired authorization must stop first write"),
    R("ticket-recomputation", "B8-ticket-recomputation", "permit", "b8_digest_corruption", 491,
      "B8 durable digest corruption must be distinct corruption", (484,), (
        E(LEDGER, 'elif record_ticket_digest(record) != meta["ticket_digest"]:', 'elif False:'),
        E(LEDGER, '            if digest != meta["ticket_digest"]:\n                return _reply("Conflict", reason="ticket_digest_mismatch")', '            if False:\n                return _reply("Conflict", reason="ticket_digest_mismatch")'),
      ), "stored digests are not authority unless recomputed from the canonical record"),
    R("read-only-replay-after-ack-loss", "B12-read-only-replay", "permit", "b12_boundary_ack_loss", 552,
      "B12 same surviving permit must recover exact read-only replay", (544, 548), MUT_REWRITE_AFTER_UNKNOWN,
      "a surviving permit after ACK loss must not request another write"),
    R("definite-rollback-no-rearm", "F3-definite-rollback-no-rearm", "permit", "precommit_rollback", 647,
      "after a definite pre-commit rollback the demoted permit must be recovery-only", (636, 639, 642), MUT_REWRITE_AFTER_UNKNOWN,
      "even a definite no-write outcome does not rearm first-write authority"),
    R("stale-revalidate", "B14-stale-revalidate", "permit", "revalidate_freshness", 672,
      "B14 stale revalidate must be exact and zero-write", (660, 664), MUT_IGNORE_TERMINATION,
      "stale authentication must not revalidate"),
    R("missing-evidence-debt", "F5-missing-evidence-debt", "permit", "reconcile_empty_debt", 691,
      "missing evidence must become send_uncertain debt", (685,), (
        E(LEDGER,
          'if ambiguous_visibility or not visible_rows or "send_uncertain" in observations or len(responded_payloads) > 1 \\\n                    or (responded_payloads and nonresponded):',
          'if ambiguous_visibility or "send_uncertain" in observations or len(responded_payloads) > 1 \\\n                    or (responded_payloads and nonresponded):'),
        E(LEDGER,
          '            else:\n                outcome = "send_uncertain"\n                response_digest = None\n                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)\n                residual = True',
          '            else:\n                outcome = "responded_ok"\n                response_digest = None\n                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)\n                residual = True'),
      ), "absence of evidence must not be promoted to a successful response"),
    R("settle-conflict", "B15-settle-conflict", "permit", "settle_receipt_conflict", 731,
      "B15 outcome mismatch must conflict without rewrite", (708, 718, 722, 725), (E(LEDGER,
        '                return _reply("Conflict", reason="settle_outcome_conflict")',
        '                return _reply("Replay", self._settle_facts(existing))'),),
      "a settled receipt must not replay a different outcome/digest"),
    R("cross-status-evidence-conflict", "F5-cross-status-evidence-conflict", "permit", "conflicting_evidence", 828,
      "conflicting evidence must degrade to send_uncertain debt", (816,), (E(LEDGER,
        "len(responded_payloads) > 1",
        "len(responded_payloads) > 2"),),
      "conflicting response observations must degrade to debt rather than pick a response"),
    R("evidence-payload-conflict", "F5-payload-conflict", "permit", "reduction", 1069,
      "conflicting typed reduction must produce Debt", (1057,), (E(LEDGER,
        "len(responded_payloads) > 1",
        "len(responded_payloads) > 2"),),
      "same-status/different-payload evidence must conflict rather than pick a response"),
    R("complete-typed-evidence", "F5-complete-typed-evidence", "permit", "typed_evidence", 1036,
      "typed field mismatch monotonic_ms", (1024,), (E(LEDGER,
        "if not any(supplied == canonical for canonical in visible_canonical):",
        'if not any(supplied.get("wire_sha256") == canonical.get("wire_sha256") for canonical in visible_canonical):'),),
      "wire hash or label equivalence cannot substitute for the complete typed payload"),
    R("witness-time-nonconflict", "F5-witness-time-nonconflict", "permit", "reduction", 1069,
      "consistent typed reduction must produce Adopted", (1057,), (E(LEDGER,
        '(canonical["observation"], canonical["response_digest"], bool(canonical["manual_debt"]),\n                 canonical["residual_debt"] is not None)',
        '(canonical["observation"], canonical["response_digest"], bool(canonical["manual_debt"]),\n                 canonical["residual_debt"] is not None, canonical["monotonic_ms"])'),),
      "witness timestamps alone must not contradict the same outcome payload"),
    R("visibility-ambiguity", "F5-visibility-ambiguity", "permit", "hidden_evidence", 1102,
      "ambiguous non-visible evidence must degrade to uncertain debt", (1089,), (E(LEDGER,
        "ambiguous_visibility = True",
        "ambiguous_visibility = False"),),
      "non-visible evidence cannot be ignored as ordinary absence"),
    R("original-authority", "F2-original-authority", "permit", "authority_confusion", 899,
      "unrelated active pair must not authorize first write: owner-unrelated", (894,), (E(LEDGER,
        'if request["owner"] != record["original_owner"] or request["fence"] != record["original_fence"]:',
        'if False:'),),
      "a valid unrelated owner/fence pair is not authority for this record"),
    R("strict-expiry-wire", "F2-strict-expiry-wire", "permit", "authority_confusion", 915,
      "caller-carried expiry must be rejected by strict wire shape", (894,), (E(NATIVE_PY,
        '        require_exact_object(request, {"schema", "op", "execution_id", "attempt", "ticket_digest", "owner",\n                                       "fence", "boundary_write", "obligation_generation"}, "request")',
        '        pass'),),
      "caller-carried expiry must be rejected before SQL"),
    R("shared-association", "F8-shared-association", "permit", "corrupt_association", 936,
      "wrong boundary fence must surface as shared-association corruption", (931,), (E(LEDGER,
        'elif boundary["ticket_digest"] != meta["ticket_digest"] or boundary["fence"] != record["original_fence"]:',
        'elif False:'),),
      "record/boundary association must be recomputed as one authority snapshot"),
    R("transaction-autocommit", "F4-transaction-mode", "permit", "transaction_authority", 958,
      "autocommit must be a no-SQL invalid refusal", (), (E(NATIVE_PY,
        "        if self._connection.autocommit is not False:\n            return self._without_sql(op, out, out_cap, \"Invalid\", \"autocommit_connection\")",
        "        if False:\n            return self._without_sql(op, out, out_cap, \"Invalid\", \"autocommit_connection\")"),),
      "autocommit invocation must be refused rather than adopted"),
    R("transaction-isolation", "F4-transaction-mode", "permit", "transaction_authority", 991,
      "callback must enforce and verify READ COMMITTED", (), (E(NATIVE_PY,
        '                cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")',
        '                cursor.execute("SELECT 1")'),),
      "the owned transaction must enforce READ COMMITTED before data access"),
    R("capacity-rollback", "F4-rollback-atomicity", "permit", "output_capacity", 1009,
      "output-capacity failure must roll back all provisional boundary work", (1004,), (E(NATIVE_PY,
        "            if len(payload) + 1 > out_cap:\n                if not self._rollback_verified_idle():\n                    return -3\n                return -1",
        "            if len(payload) + 1 > out_cap:\n                return -1"),),
      "pre-encoded output failure must roll back provisional writes"),
    R("owner-integrated-settlement", "OWNER-integrated-settlement", "native", "positive_execute_repeat", 154,
      "positive owner execution must settle", (), (E(LEDGER,
        "WHERE execution_id = %s AND attempt = %s AND core_state = 'DISPATCHED'",
        "WHERE execution_id = %s AND attempt = %s AND core_state = 'CLAIMED'"),),
      "the native positive flow requires durable evidence/outcome publication"),
    R("real-idle-gate", "F6-real-idle-gate", "native", "idle_guard", 235,
      "real non-IDLE driver state must prevent fixture action", (), (E(LIB_RS,
        "    if idle != 0 {\n        return fail(\"idle_guard\", \"non_idle_connection\", out, out_cap);\n    }",
        "    if false {\n        return fail(\"idle_guard\", \"non_idle_connection\", out, out_cap);\n    }"),),
      "the real driver IDLE sample must gate the action edge"),
    R("lease-bound", "F7-lease-bound", "native", "insufficient_lease", 307,
      "insufficient lease must prevent fixture action", (), (E(LIB_RS,
        "    if auth.lease.lease_until_ms.saturating_sub(conservative_now_ms) < required_lease_ms {\n        return fail(\"lease_check\", \"insufficient_lease\", out, out_cap);\n    }",
        "    if false {\n        return fail(\"lease_check\", \"insufficient_lease\", out, out_cap);\n    }"),),
      "remaining lease must cover action deadline plus cleanup margin"),
    R("clock-freshness", "F7-clock-freshness", "native", "stale_clock", 327,
      "stale trusted clock sample must prevent fixture action", (), (E(LIB_RS,
        "    if elapsed_since_sample_ms > 1000 {\n        return fail(\"clock_check\", \"stale_clock_sample\", out, out_cap);\n    }",
        "    if false {\n        return fail(\"clock_check\", \"stale_clock_sample\", out, out_cap);\n    }"),),
      "a stale trusted DB-clock sample must stop the action edge"),
    R("authorization-expiry-action", "F7-authorization-expiry", "native", "expiry_clock", 346,
      "expired boundary authorization must prevent fixture action", (), (E(LIB_RS,
        "    if action_complete_ms > boundary.authorization_expiry_ms {\n        return fail(\"clock_check\", \"authorization_expired\", out, out_cap);\n    }",
        "    if false {\n        return fail(\"clock_check\", \"authorization_expired\", out, out_cap);\n    }"),),
      "adequate lease cannot rescue an expired boundary authorization"),
    R("thread-affinity", "OWNER-thread-affinity", "native", "thread_affinity", 370,
      "cross-thread session use must be refused before SQL", (369,), (E(LIB_RS,
        "    if session.thread != std::thread::current().id() {\n        return None;\n    }",
        "    if false {\n        return None;\n    }"),),
      "owner sessions are thread-confined"),
)


class AuditFailure(RuntimeError):
    pass


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parse_witness(path: Path) -> list[dict]:
    if not path.is_file():
        raise AuditFailure("missing witness log")
    rows = []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise AuditFailure(f"malformed witness line {number}") from exc
    return rows


def assertion_rows(rows: list[dict]) -> list[dict]:
    return [row for row in rows if row.get("event") == "assertion"]


def run_suite(suite: str, root: Path, lane: str | None, log: Path, timeout: int = 120) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env["G3_WITNESS_LOG"] = str(log)
    if lane:
        env["G3_WITNESS_LANE"] = lane
    else:
        env.pop("G3_WITNESS_LANE", None)
    env.pop("PYTHONPATH", None)
    cargo_bin = str(Path.home() / ".cargo/bin")
    env["PATH"] = cargo_bin + os.pathsep + env.get("PATH", "")
    command = [str(PYTHON), SUITES[suite]["script"]]
    # File-backed capture plus a process group is deliberate: PostgreSQL/cargo
    # grandchildren may survive a timed-out gate and must not keep stdout pipes open.
    with tempfile.TemporaryFile(mode="w+t") as stdout_file, tempfile.TemporaryFile(mode="w+t") as stderr_file:
        process = subprocess.Popen(command, cwd=root, env=env, stdout=stdout_file,
                                   stderr=stderr_file, text=True, start_new_session=True)
        try:
            returncode = process.wait(timeout=timeout)
            timed_out = False
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, 15)
            except ProcessLookupError:
                pass
            try:
                returncode = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, 9)
                except ProcessLookupError:
                    pass
                returncode = process.wait(timeout=5)
        stdout_file.seek(0); stderr_file.seek(0)
        stdout = stdout_file.read(); stderr = stderr_file.read()
        if timed_out:
            returncode = 124
            stderr += "\nTIMEOUT"
        return subprocess.CompletedProcess(command, returncode, stdout, stderr)


def valid_baseline_terminal(rows: list[dict]) -> bool:
    terminals = [row for row in rows if row.get("event") == "terminal"]
    return bool(rows) and len(terminals) == 1 and rows[-1] is terminals[0] and terminals[0].get("outcome") == "passed"


def require_baseline(suite: str, lane: str | None = None) -> list[dict]:
    with tempfile.TemporaryDirectory(prefix="g3-audit-baseline-") as temp:
        log = Path(temp) / "witness.jsonl"
        result = run_suite(suite, ROOT, lane, log)
        if result.returncode != 0:
            raise AuditFailure(f"baseline {suite}/{lane or 'full'} failed: {result.stderr[-500:]}")
        rows = parse_witness(log)
        if not valid_baseline_terminal(rows):
            raise AuditFailure(f"baseline {suite}/{lane or 'full'} lacks exactly one final passed terminal")
        return rows


def validate_inventory(full: dict[str, list[dict]]) -> dict[str, dict[int, list[dict]]]:
    expected = {"permit": PERMIT_ASSERTION_LINES, "native": NATIVE_ASSERTION_LINES}
    by_line: dict[str, dict[int, list[dict]]] = {}
    for suite, rows in full.items():
        assertions = assertion_rows(rows)
        if len(assertions) != SUITES[suite]["cases"]:
            raise AuditFailure(f"{suite} assertion cardinality {len(assertions)} != {SUITES[suite]['cases']}")
        lines = {int(row["line"]) for row in assertions}
        if lines != expected[suite]:
            raise AuditFailure(f"{suite} assertion line inventory drifted: missing={sorted(expected[suite]-lines)} extra={sorted(lines-expected[suite])}")
        grouped: dict[int, list[dict]] = {}
        for row in assertions:
            if not isinstance(row.get("passed"), bool) or row["passed"] is not True:
                raise AuditFailure(f"{suite} baseline has a non-passing assertion")
            grouped.setdefault(int(row["line"]), []).append(row)
        by_line[suite] = grouped
    return by_line


def validate_rows(by_line: dict[str, dict[int, list[dict]]], rows=ROWS) -> None:
    ids = set()
    obligations = set()
    for row in rows:
        if row.behavior in ids:
            raise AuditFailure(f"duplicate behavior id {row.behavior}")
        ids.add(row.behavior)
        obligations.add(row.obligation)
        if row.obligation not in REQUIRED_OBLIGATIONS:
            raise AuditFailure(f"unknown obligation {row.obligation}")
        target_events = by_line[row.suite].get(row.target_line, [])
        if not target_events:
            raise AuditFailure(f"{row.behavior}: missing target assertion line {row.target_line}")
        if not any(row.target_fragment in event["label"] for event in target_events):
            raise AuditFailure(f"{row.behavior}: target fragment absent at line {row.target_line}")
        for line in row.controls:
            if line == row.target_line or line not in by_line[row.suite]:
                raise AuditFailure(f"{row.behavior}: invalid control line {line}")
        if not row.edits:
            raise AuditFailure(f"{row.behavior}: missing mutation witness")
        for edit in row.edits:
            if edit.path.startswith("v29/tests/") or edit.path == "v29/tests/check_g3_d_g3_01_mutations.py":
                raise AuditFailure(f"{row.behavior}: mutation touches tests")
            if edit.search == edit.replace:
                raise AuditFailure(f"{row.behavior}: no-op mutation")
            path = ROOT / edit.path
            if not path.is_file():
                raise AuditFailure(f"{row.behavior}: missing mutation path {edit.path}")
            count = path.read_text().count(edit.search)
            if count != 1:
                raise AuditFailure(f"{row.behavior}: mutation preimage count {count} in {edit.path}")
    missing = REQUIRED_OBLIGATIONS - obligations
    if missing:
        raise AuditFailure(f"required obligations have no registry row: {sorted(missing)}")
    missing_behaviors = REQUIRED_BEHAVIORS - ids
    extra_behaviors = ids - REQUIRED_BEHAVIORS
    if missing_behaviors or extra_behaviors:
        raise AuditFailure(f"behavior inventory mismatch: missing={sorted(missing_behaviors)} extra={sorted(extra_behaviors)}")


def self_test_registry_validation() -> int:
    checks = 0
    baseline = next(iter(ROWS))
    no_op = dataclasses.replace(baseline, edits=(dataclasses.replace(baseline.edits[0], replace=baseline.edits[0].search),))
    missing_target = dataclasses.replace(baseline, target_line=2)
    missing_witness = dataclasses.replace(baseline, edits=())
    bad_control = dataclasses.replace(baseline, controls=(2,))
    dummy_permit = {line: [{"label": baseline.target_fragment if line == baseline.target_line else "control",
                            "line": line}] for line in {baseline.target_line, *baseline.controls}}
    dummy_inventory = {"permit": dummy_permit, "native": {}}
    for name, mutated, expected in (
        ("no_op", no_op, "no-op mutation"),
        ("missing_target", missing_target, "missing target assertion"),
        ("missing_witness", missing_witness, "missing mutation witness"),
        ("bad_control", bad_control, "invalid control"),
    ):
        checks += 1
        try:
            validate_rows(dummy_inventory, (mutated,))
        except AuditFailure as exc:
            if expected not in str(exc):
                raise AuditFailure(f"self-test {name} rejected for wrong reason: {exc}") from exc
        else:
            raise AuditFailure(f"self-test {name} was not rejected")
    return checks


def self_test_verdict_classification() -> int:
    row = next(iter(ROWS))
    control_line = row.controls[0] if row.controls else row.target_line - 1
    control = {"event": "assertion", "line": control_line, "label": "control", "passed": True, "seq": 1}
    target_label = "witness " + row.target_fragment
    target_pass = {"event": "assertion", "line": row.target_line, "label": target_label, "passed": True, "seq": 2}
    target_fail = dict(target_pass, passed=False)
    baseline = [control, target_pass]
    failure_text = "AssertionError: " + target_label
    passed_result = subprocess.CompletedProcess([], 0, "", "")
    failed_result = subprocess.CompletedProcess([], 1, "", failure_text + "\n")
    correct_terminal = {"event": "terminal", "outcome": "assertion_failure", "detail": target_label}
    correct_witness = [control, target_fail, correct_terminal]
    wrong_stderr = subprocess.CompletedProcess([], 1, "", "AssertionError: unrelated\n")
    extra_terminal = correct_witness + [dict(correct_terminal)]
    terminal_not_final = [control, target_fail, correct_terminal, dict(target_pass, seq=3)]
    cases = (
        ("synthetic_control", verdict(row, baseline, correct_witness, failed_result), "KILLED"),
        ("synthetic_survivor", verdict(row, baseline, [control, target_pass], passed_result), "SURVIVED"),
        ("synthetic_masked", verdict(row, baseline, [dict(control, passed=False)], failed_result), "MASKED"),
        ("synthetic_missing_terminal", verdict(row, baseline, [control, target_fail], failed_result), "INVALID_WITNESS"),
        ("synthetic_wrong_stderr", verdict(row, baseline, correct_witness, wrong_stderr), "INFRA_FAILED"),
        ("synthetic_extra_terminal", verdict(row, baseline, extra_terminal, failed_result), "INVALID_WITNESS"),
        ("synthetic_terminal_not_final", verdict(row, baseline, terminal_not_final, failed_result), "INVALID_WITNESS"),
    )
    for name, actual, expected in cases:
        if actual != expected:
            raise AuditFailure(f"verdict self-test {name}: got {actual}, expected {expected}")
    return len(cases)


def self_test_baseline_terminal_validation() -> int:
    terminal = {"event": "terminal", "outcome": "passed"}
    passing = [{"event": "assertion", "line": 1, "passed": True}, terminal]
    cases = (
        ("baseline_clean", valid_baseline_terminal(passing), True),
        ("baseline_extra_terminal", valid_baseline_terminal(passing + [dict(terminal)]), False),
        ("baseline_terminal_not_final", valid_baseline_terminal([terminal, {"event": "assertion", "line": 2, "passed": True}]), False),
        ("baseline_failed_terminal", valid_baseline_terminal([dict(terminal, outcome="assertion_failure")]), False),
    )
    for name, actual, expected in cases:
        if actual != expected:
            raise AuditFailure(f"baseline terminal self-test {name}: got {actual}, expected {expected}")
    return len(cases)


def verdict(row: Row, baseline_events: list[dict], witness: list[dict], result: subprocess.CompletedProcess) -> str:
    events = assertion_rows(witness)
    failures = [event for event in events if event.get("passed") is False]
    target_matches = [event for event in events if int(event.get("line", -1)) == row.target_line and row.target_fragment in event.get("label", "")]
    target_failures = [event for event in failures if int(event.get("line", -1)) == row.target_line and row.target_fragment in event.get("label", "")]
    if result.returncode == 124:
        return "TIMED_OUT"
    if "cargo build failed" in result.stderr or "error: could not compile" in result.stderr:
        return "BUILD_FAILED"
    if result.returncode == 0:
        return "SURVIVED"
    if not target_matches:
        return "NOT_REACHED" if not failures else "MASKED"
    if not target_failures:
        return "MASKED" if failures else "INVALID_WITNESS"
    if len(failures) != 1 or failures[0] is not target_failures[0]:
        return "MASKED"
    target_index = events.index(target_failures[0])
    prior_lines = [int(event["line"]) for event in events[:target_index]]
    baseline_lines = [int(event["line"]) for event in baseline_events]
    try:
        baseline_target_index = next(i for i, event in enumerate(baseline_events)
                                     if int(event["line"]) == row.target_line and row.target_fragment in event.get("label", ""))
    except StopIteration:
        return "INVALID_WITNESS"
    if prior_lines != baseline_lines[:baseline_target_index]:
        return "INVALID_WITNESS"
    event_by_line = {}
    for event in events[:target_index]:
        event_by_line.setdefault(int(event["line"]), []).append(event)
    for line in row.controls:
        if not any(event.get("passed") is True for event in event_by_line.get(line, [])):
            return "MASKED"
    terminal = [item for item in witness if item.get("event") == "terminal"]
    if len(terminal) != 1 or witness[-1] is not terminal[0] or terminal[0].get("outcome") != "assertion_failure":
        return "INVALID_WITNESS"
    if target_failures[0].get("label") != terminal[0].get("detail"):
        return "INVALID_WITNESS"
    last = [line for line in result.stderr.splitlines() if line.strip()]
    expected_error = "AssertionError: " + str(target_failures[0].get("label"))
    if not last or last[-1] != expected_error:
        return "INFRA_FAILED"
    return "KILLED"


def copy_candidate(destination: Path) -> None:
    def ignore(_directory, names):
        return {name for name in names if name in {".scratch", "__pycache__", "target"} or name.endswith(".pyc")}
    shutil.copytree(ROOT / "v29", destination / "v29", ignore=ignore)
    shutil.copytree(ROOT / "tools", destination / "tools")


def apply_mutation(root: Path, row: Row) -> list[dict]:
    applied = []
    for edit in row.edits:
        path = root / edit.path
        text = path.read_text()
        if text.count(edit.search) != 1:
            raise AuditFailure(f"{row.behavior}: disposable preimage mismatch in {edit.path}")
        before = sha256(path)
        path.write_text(text.replace(edit.search, edit.replace, 1))
        after = sha256(path)
        if before == after:
            raise AuditFailure(f"{row.behavior}: mutation did not change bytes")
        applied.append({"path": edit.path, "preimage_sha256": before, "mutated_sha256": after,
                        "delta_sha256": hashlib.sha256((edit.search + "\0" + edit.replace).encode()).hexdigest()})
    # Multiple exact edits may intentionally affect one file.  Provenance verification is
    # against the final bytes for that path, not an intermediate serialization.
    final_by_path = {}
    for item in applied:
        final_by_path[item["path"]] = sha256(root / item["path"])
    for item in applied:
        item["mutated_sha256"] = final_by_path[item["path"]]
    return applied


def run_mutant(row: Row, lane_baseline: list[dict]) -> tuple[str, list[dict], str]:
    with tempfile.TemporaryDirectory(prefix="g3-mutant-") as temp:
        mutant_root = (Path(temp) / "root").resolve()
        mutant_root.mkdir()
        copy_candidate(mutant_root)
        applied = apply_mutation(mutant_root, row)
        log = Path(temp) / "witness.jsonl"
        result = run_suite(row.suite, mutant_root, row.lane, log)
        for item in applied:
            current = sha256(mutant_root / item["path"])
            if current != item["mutated_sha256"]:
                return "PROVENANCE_FAILED", applied, "mutated source changed during execution"
        try:
            witness = parse_witness(log)
        except AuditFailure:
            return "INVALID_WITNESS", applied, "missing or malformed witness log"
        provenance = [item for item in witness if item.get("event") == "provenance"]
        if len(provenance) != 1 or str(provenance[0].get("root", "")) != str(mutant_root):
            return "PROVENANCE_FAILED", applied, "test did not execute the disposable root"
        try:
            native_library = Path(str(provenance[0].get("native_library", ""))).resolve()
            native_library.relative_to(mutant_root)
            if not native_library.is_file():
                raise ValueError("native library missing")
            for key in ("ledger_file", "native_file", "native_crate_dir"):
                Path(str(provenance[0].get(key, ""))).resolve().relative_to(mutant_root)
        except (OSError, ValueError):
            return "PROVENANCE_FAILED", applied, "executed source/library path escapes the disposable root"
        outcome = verdict(row, assertion_rows(lane_baseline), witness, result)
        detail = (result.stderr or result.stdout).strip().splitlines()
        return outcome, applied, (detail[-1] if detail else "")[:240]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="run one named behavior during development")
    parser.add_argument("--skip-mutants", action="store_true", help="validate inventory/self-tests only")
    args = parser.parse_args()
    cases = 0
    rows = tuple(row for row in ROWS if args.only in (None, row.behavior))
    if not rows:
        print(f"[failed] unknown mutation behavior {args.only}")
        return 2
    try:
        if not PYTHON.is_file():
            raise AuditFailure(f"Python interpreter missing: {PYTHON}")
        cases += self_test_registry_validation()
        cases += self_test_verdict_classification()
        cases += self_test_baseline_terminal_validation()
        full = {}
        for suite in SUITES:
            full[suite] = require_baseline(suite)
            cases += 1
        by_line = validate_inventory(full)
        cases += 1
        corrupted_full = json.loads(json.dumps(full))
        for event in corrupted_full["permit"]:
            if event.get("event") == "assertion":
                event["passed"] = False
                break
        try:
            validate_inventory(corrupted_full)
        except AuditFailure as exc:
            cases += 1
            if "non-passing assertion" not in str(exc):
                raise AuditFailure(f"non-passing pristine self-test rejected for wrong reason: {exc}") from exc
        else:
            raise AuditFailure("non-passing pristine baseline self-test was not rejected")
        validate_rows(by_line, ROWS)
        cases += 1
        try:
            validate_rows(by_line, tuple(row for row in ROWS if row.behavior != "transaction-isolation"))
        except AuditFailure as exc:
            cases += 1
            if "behavior inventory mismatch" not in str(exc):
                raise AuditFailure(f"deleted-row self-test rejected for wrong reason: {exc}") from exc
        else:
            raise AuditFailure("deleted-row self-test was not rejected")
        lane_baselines = {}
        results = []
        if args.skip_mutants:
            print(f"[failed] validation-only mode is not acceptance; cases={cases}")
            return 2
        for row in rows:
            key = (row.suite, row.lane)
            if key not in lane_baselines:
                lane_baselines[key] = require_baseline(row.suite, row.lane)
                cases += 1
            outcome, applied, detail = run_mutant(row, lane_baselines[key])
            cases += 1
            results.append((row, outcome, applied, detail))
            print("mutation_row id={} obligation={} verdict={} target={}:{} sha256={} detail={}".format(
                row.behavior, row.obligation, outcome, row.suite, row.target_line,
                ",".join(item["mutated_sha256"][:16] for item in applied), detail.replace(" ", "_")))
        failures = [item for item in results if item[1] != "KILLED"]
        for suite in ("permit", "native"):
            events = [event for events_at_line in by_line[suite].values() for event in events_at_line]
            structural_ids = {int(event["seq"]) for event in events if int(event["line"]) in STRUCTURAL_LINES[suite]}
            behavioral_ids = set()
            killed = {mutation_row.behavior for mutation_row, outcome, _applied, _detail in results if outcome == "KILLED"}
            for mutation_row in ROWS:
                if mutation_row.suite != suite or mutation_row.behavior not in killed:
                    continue
                for event in by_line[suite].get(mutation_row.target_line, []):
                    if mutation_row.target_fragment in event.get("label", ""):
                        behavioral_ids.add(int(event["seq"]))
            total = len(events)
            uncredited_or_setup = total - len(structural_ids) - len(behavioral_ids)
            print("classification {} structural={} behavioral={} uncredited_or_setup={} total={}".format(
                suite, len(structural_ids), len(behavioral_ids), uncredited_or_setup, total))
        print(f"unwitnessed_count={len(UNWITNESSED)}")
        for name, reason in sorted(UNWITNESSED.items()):
            print(f"unwitnessed id={name} reason={reason}")
        print("f10_rules=frozen_bytes_required witness_trace_required explicit_limits_required weaker_witness_open rejected_report_immutable")
        if failures:
            for row, outcome, _applied, detail in failures:
                print(f"mutation_failure id={row.behavior} verdict={outcome} detail={detail}")
            print(f"[failed] v29 g3 d-g3-01 mutation audit; cases={cases}; failures={len(failures)}")
            return 1
        if args.only:
            print(f"[failed] development selection is not acceptance; cases={cases}; mutants={len(results)}/{len(results)}")
            return 2
        print(f"[passed] v29 g3 d-g3-01 mutation audit; cases={cases}; mutants={len(results)}/{len(results)}; unwitnessed={len(UNWITNESSED)}")
        return 0
    except AuditFailure as exc:
        print(f"[failed] v29 g3 d-g3-01 mutation audit; cases={cases}; reason={exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
