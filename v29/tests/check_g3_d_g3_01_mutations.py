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
        "cases": 123,
    },
    "native": {
        "script": "v29/tests/test_g3_native_owner.py",
        "cases": 45,
    },
    "export": {
        "script": "v29/tests/test_g3_export_contract.py",
        "cases": 237,
    },
}

# Closed line inventory re-anchored to the instrumented T4 test bytes.  The total case
# cardinality is checked as well, so deleting an assertion and its registry row cannot
# silently preserve a green audit.
PERMIT_ASSERTION_LINES = frozenset((
    279,280,283,285,286,299,303,305,
    320,322,325,329,331,335,339,341,
    343,352,355,364,381,384,408,411,
    415,430,432,434,444,461,475,479,
    492,504,509,523,530,543,546,551,
    560,565,582,585,597,601,605,642,
    649,657,661,675,681,687,694,700,
    713,716,722,732,735,749,752,755,
    760,773,777,785,798,804,808,821,
    831,835,838,844,849,854,865,888,
    903,909,913,917,929,941,955,961,
    974,981,987,992,1007,1012,1014,1022,
    1028,1031,1044,1049,1053,1071,1080,1093,
    1104,1117,1122,1137,1149,1153,1170,1182,
    1189,1202,1215,
))
NATIVE_ASSERTION_LINES = frozenset((
    101,105,154,156,158,161,165,168,
    170,175,180,182,187,194,202,204,
    224,227,230,252,284,286,307,325,
    345,364,387,388,412,433,
    527,529,535,537,539,544,552,555,
    557,563,568,573,
))
EXPORT_ASSERTION_LINES = frozenset((
    383,391,393,394,397,400,404,421,
    423,425,428,441,445,458,460,491,
    493,495,527,529,549,567,569,593,
    595,612,614,630,633,635,641,656,
    657,662,665,668,683,685,688,705,
    708,709,711,726,727,730,731,748,
    750,769,770,771,787,788,789,790,
    792,794,815,817,837,865,869,887,
    891,898,899,916,942,944,964,976,
    981,991,1001,1003,1007,1008,1009,1010,
    1013,1043,1046,1048,1051,1075,1077,1078,
    1080,1097,1101,1102,1119,1121,1123,1125,
    1127,1152,1155,1157,1198,1199,1201,1214,
    1215,1235,1236,1259,1279,1284,1291,1307,
    1310,1312,1315,1327,1329,1332,1396,1400,
    1411,1412,1423,1433,1443,1455,1458,1461,
    1465,1474,1475,1489,1490,1503,1505,1506,
    1507,1508,1509,1512,1521,1525,1557,1559,
    1570,1572,1582,1584,1599,1603,1623,1627,
    1645,1649,1667,1670,1689,1693,1714,1721,
    1730,1741,1743,1745,1761,1767,1768,1780,
    1781,1789,1790,1798,1799,1800,1807,1808,
    1811,1818,1821,1835,1836,1850,1851,1876,
    1878,1880,1919,1920,1922,1923,1925,1940,
    1944,1946,1948,1993,1996,2014,2079,2088,
))
STRUCTURAL_LINES = {
    "native": frozenset((101, 105)),
    "permit": frozenset(),
    "export": frozenset(),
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
    "B8-ticket-recomputation", "B9-replay-before-freshness", "B10-exact-reread-projection",
    "B11-post-claim-ack-no-remint", "B12-read-only-replay", "B16-missing-reread-typing",
    "B14-stale-revalidate", "B15-settle-conflict", "F6-real-idle-gate",
    "F7-lease-bound", "F7-clock-freshness", "F7-authorization-expiry", "OWNER-thread-affinity",
    "F7-clock-sample-upper-bound", "F7-clock-duration-ceiling", "F7-clock-rtt-age",
    "F7-clock-post-finish-age", "F7-clock-rate-margin", "F7-clock-overflow-fail-closed",
    "OWNER-integrated-settlement", "OWNER-obligation-cas", "OWNER-repeat-intent-stage-reason",
    "settle-ack-exact-replay", "X1-raw-ack-boundary", "X1-raw-ack-settle",
    "X2-invalid-facts-retained", "X3-replay-conflation", "X3-missing-conflation",
    "X3-debt-conflation", "X4-roundtrip-contradiction", "X5-lock-conflict-classification",
    "X6-legacy-create-validation", "X6-legacy-claim-validation", "X6-legacy-read-validation",
    "X6-legacy-request-association", "X6-legacy-generation-validation", "X6-legacy-clock-oversize",
    "X6-create-obligation-binding", "X6-create-stale-facts", "X6-create-status-reason",
    "X6-legacy-length-consistency", "X6-clock-length-consistency", "X6-legacy-unknown-recovery",
    "X6-legacy-utf8-byte-length", "known-not-sent-positive-settlement",
))
REQUIRED_BEHAVIORS = frozenset((
    "positive-boundary-transition", "claim-derived-expiry", "expiry-inclusive-equality",
    "replay-before-freshness", "active-owner-admission", "exact-attempt-no-rewrite",
    "one-outstanding-claim", "single-claim-winner", "distinct-physical-attempt",
    "sql-claimed-guard", "retired-fence", "expired-authorization", "ticket-recomputation",
    "post-claim-ack-no-remint", "exact-reread-projection", "read-only-replay-after-ack-loss",
    "settle-ack-exact-replay", "missing-record-reread-typing",
    "missing-boundary-reread-typing", "definite-rollback-no-rearm", "stale-revalidate",
    "missing-evidence-debt", "settle-conflict", "cross-status-evidence-conflict",
    "evidence-payload-conflict", "complete-typed-evidence", "witness-time-nonconflict",
    "visibility-ambiguity", "original-authority", "strict-expiry-wire", "shared-association",
    "transaction-autocommit", "transaction-isolation", "capacity-rollback",
    "owner-integrated-settlement", "owner-obligation-cas-claim-stop", "owner-repeat-intent-stage-reason",
    "real-idle-gate", "lease-bound", "clock-freshness",
    "clock-sample-upper-bound", "clock-duration-ceiling", "clock-rtt-in-action-bound",
    "clock-elapsed-in-action-bound", "clock-rate-margin-in-action-bound",
    "clock-freshness-total-age-boundary", "authorization-expiry-first-overdue-ms",
    "lease-exact-boundary", "clock-freshness-rate-adjusted",
    "clock-rtt-integration-in-action-bound", "clock-sample-age-wrapping",
    "clock-conservative-now-saturating", "clock-required-lease-saturating",
    "clock-lease-remaining-saturating", "clock-duration-error-swallow",
    "clock-rate-margin-reciprocal-denominator",
    "authorization-expiry-action", "thread-affinity", "export-raw-ack-boundary",
    "export-raw-ack-settle", "export-invalid-facts-retained", "export-replay-conflation",
    "export-missing-conflation", "export-debt-conflation", "export-roundtrip-contradiction",
    "lock-conflict-classification", "export-legacy-create-validation", "export-legacy-claim-validation",
    "export-legacy-read-validation", "export-legacy-request-association", "export-legacy-generation-validation",
    "export-legacy-clock-oversize", "export-create-obligation-binding", "export-create-stale-facts",
    "export-create-status-reason", "export-legacy-length-consistency", "export-clock-length-consistency",
    "export-legacy-unknown-recovery", "export-legacy-utf8-byte-length", "known-not-sent-positive-settlement",
))


UNWITNESSED = {
    "B5-rust-missing-permit-custody": "only custody fabrication remains unwitnessed: deleting the session None branch leaves no DispatchPermit value to pass; the type has no Clone/serde/public constructor, and even an artificially issued permit would not satisfy the private outstanding-claim binding populated only after a validated Committed claim. A compileable bypass must fabricate both custody states or redesign them, not merely remove a check; the concrete lower SQL bypass is witnessed by sql-claimed-guard",
    "owner-boundary-ack-no-action": "only continuation-after-Unknown remains unwitnessed: BoundaryCommitResult::Unknown carries only a static reason and no BoundaryReceipt, while the execute flow needs a validated receipt for reread, clock, evidence, and settlement. On the ACK-loss path Rust has no validated receipt, so deleting the arm cannot type-check; continuing requires fabricating a receipt or adding a recovery/reread redesign",
    "owner-unprivileged-role": "only an in-lane weakened-ACL mutant remains unwitnessed; the current denial is asserted. There is no application-layer role conditional to mutate: the transport invokes v29_exec.obligation_create on the caller connection. Enforcement is the frozen migration/ACL fabric: step 8 is generated and composition/digest checked, its entrypoints are owner-controlled SECURITY DEFINER functions with PUBLIC revoked, and independent G3-S5 registry/role-audit gates own the exact no-PUBLIC/no-direct-write catalog shape. This audit's mutation surface is executable implementation logic under that frozen fabric; synchronously redesigning schema/template/manifest ACLs is a migration-fabric change owned by those catalog gates, not a narrow production-logic mutant for this lane",
    "owner-repeat-intent-no-action": "only the independent physical no-action half remains unwitnessed. The registered owner-repeat-intent-stage-reason mutant witnesses that the durable-intent precheck is load-bearing for stage='claim'/reason='intent_already_exists'. The separate physical assertion is not credited: in the frozen control flow a claim failure returns before the later fixture-action block, so a mutation that preserves the claim-refusal observables never reaches that block, while one that proceeds changes the stage/reason first. This is a reviewer-checkable control-flow scoping argument, not a universal impossibility proof",
}


# Each structural or narrowed residual claim names exact production/gate anchors.
# These anchors do not turn source inspection into a behavioral witness; they make
# the control-flow/ACL premises above fail-closed against silent source drift so a
# reviewer can check the argument rather than trust prose.
STRUCTURAL_ANCHORS = {
    "B5-rust-missing-permit-custody": (
        ("v29/exec/native/src/lib.rs", """    let Some(permit) = session.permit.as_mut() else {
        return emit_local(op, pg_owner_ledger::ExportStatus::Conflict, "missing_rust_permit", out, out_cap);
    };
    let (_result, export) = session.ledger.commit_boundary_with_export(permit);"""),
        ("v29/exec/native/v25-core/src/types.rs", """/// Temporary single-use dispatch permit. No `Clone`, no serde, no public
/// constructor. Mutation of `consumed_boundary_id` is crate-internal and is
/// what lets a repeated in-process presentation return the original replay
/// rather than creating a second boundary.
pub struct DispatchPermit {
    execution_record_digest: Sha256Digest,
    captured_fence: String,
    authorization_expiry_ms: u64,
    consumed_boundary_id: Option<String>,
    permit_id: String,
}"""),
        ("v29/exec/native/v25-core/src/types.rs", "    pub(crate) fn new("),
        ("v29/exec/native/src/pg_owner_ledger.rs", "                self.outstanding = Some(OutstandingState::FirstWrite(OutstandingClaim {"),
        ("v29/exec/native/src/pg_owner_ledger.rs", "        let matching = self.outstanding.as_ref().is_some_and(|state| {"),
    ),
    "owner-boundary-ack-no-action": (
        ("v29/exec/native/v25-core/src/ports.rs", """pub enum BoundaryCommitResult {
    Committed(BoundaryReceipt),
    Replay(BoundaryReceipt),
    Conflict(&'static str),
    Unknown(&'static str),
}"""),
        ("v29/exec/native/src/lib.rs", '        BoundaryCommitResult::Unknown(reason) => fail!("boundary", reason),'),
        ("v29/exec/native/src/lib.rs", "        Ok(Some(stored)) if stored == boundary => {}"),
    ),
    "owner-unprivileged-role": (
        ("v29/exec/native.py", '            cursor.execute("SELECT v29_exec.obligation_create(%s::bytea)",'),
        ("v29/exec/schema_v1.sql", "REVOKE ALL ON SCHEMA v29_exec FROM PUBLIC;"),
        ("v29/exec/schema_v2.sql", """      LANGUAGE sql
      SECURITY DEFINER
      SET search_path = v29_exec, v29_cordis, pg_catalog"""),
        ("v29/exec/schema_v2.sql", "EXECUTE format('ALTER FUNCTION v29_exec.%I(bytea) OWNER TO v29_exec_owner', 'obligation_' || method);"),
        ("v29/exec/schema_v2.sql", "EXECUTE format('REVOKE ALL ON FUNCTION v29_exec.%I(bytea) FROM PUBLIC', 'obligation_' || method);"),
        ("v29/exec/schema_v2.sql", "EXECUTE format('GRANT EXECUTE ON FUNCTION v29_exec.%I(bytea) TO v29_obligation_service', 'obligation_' || method);"),
        ("v29/migrations.py", """    if on_disk != composed:
        raise MigrationApplyError("guard_artifact_invalid",
                                  f"{output_path.name} is not what compose_exec_schema produces")"""),
        ("v29/migrations.py", """    if manifest.get("step_sha256") != recomposed_manifest["step_sha256"]:
        raise MigrationApplyError("guard_artifact_invalid",
                                  "the guarded exec manifest digest does not match a fresh composition")"""),
        ("v29/tests/test_g3_registry.py", 'check(cursor.fetchone()[0] == 0, "no v29_exec function is executable by PUBLIC")'),
        ("v29/tests/test_g3_sql_role_audit.py", 'check(granted == [], f"no business role holds table DML on v29_exec, saw {granted[:3]}")'),
    ),
    "owner-repeat-intent-no-action": (
        ("v29/exec/native/src/lib.rs", '        ClaimResult::Invalid(reason) => fail!("claim", reason),'),
        ("v29/exec/native/src/lib.rs", "    if store.append(&evidence_id, &payload).is_err() {"),
    ),
}

# The residual inventory is independently closed.  In particular, deleting a residual
# from both mutable dictionaries above, or weakening one structural argument by dropping
# an anchor, is a validation failure rather than a silent reduction in scope.
REQUIRED_UNWITNESSED = frozenset((
    "B5-rust-missing-permit-custody",
    "owner-boundary-ack-no-action",
    "owner-unprivileged-role",
    "owner-repeat-intent-no-action",
))
REQUIRED_STRUCTURAL_ANCHOR_PATHS = {
    "B5-rust-missing-permit-custody": (
        "v29/exec/native/src/lib.rs",
        "v29/exec/native/v25-core/src/types.rs",
        "v29/exec/native/v25-core/src/types.rs",
        "v29/exec/native/src/pg_owner_ledger.rs",
        "v29/exec/native/src/pg_owner_ledger.rs",
    ),
    "owner-boundary-ack-no-action": (
        "v29/exec/native/v25-core/src/ports.rs",
        "v29/exec/native/src/lib.rs",
        "v29/exec/native/src/lib.rs",
    ),
    "owner-unprivileged-role": (
        "v29/exec/native.py",
        "v29/exec/schema_v1.sql",
        "v29/exec/schema_v2.sql",
        "v29/exec/schema_v2.sql",
        "v29/exec/schema_v2.sql",
        "v29/exec/schema_v2.sql",
        "v29/migrations.py",
        "v29/migrations.py",
        "v29/tests/test_g3_registry.py",
        "v29/tests/test_g3_sql_role_audit.py",
    ),
    "owner-repeat-intent-no-action": (
        "v29/exec/native/src/lib.rs",
        "v29/exec/native/src/lib.rs",
    ),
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
PG_CLOCK_RS = "v29/exec/native/src/pg_clock.rs"
LEGACY_RS = "v29/exec/native/src/pg_ledger.rs"

MUT_CONFLICT_UPDATE = (E(LEDGER,
    '"ON CONFLICT DO NOTHING RETURNING execution_id"',
    '"ON CONFLICT (execution_id, attempt) DO UPDATE SET core_state = \'CLAIMED\' RETURNING execution_id"'),)
MUT_IGNORE_TERMINATION = (E(LEDGER,
    '" WHERE owner_id = %s AND termination_evidence IS NULL " + lock,',
    '" WHERE owner_id = %s " + lock,'),)
MUT_REWRITE_AFTER_UNKNOWN = (E(OWNER_RS,
    '("boundary_write", JsonValue::Bool(first_write)),',
    '("boundary_write", JsonValue::Bool(true)),'),)
MUT_DUPLICATE_IDENTITY = MUT_CONFLICT_UPDATE + (
    E(LEDGER,
      '"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",\n                (execution_id, attempt))',
      '"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s AND false",\n                (execution_id, attempt))'),
    E(LEDGER,
      '"SELECT execution_id, attempt FROM v29_exec.execution_records WHERE ticket_digest = %s",\n                (digest,))',
      '"SELECT execution_id, attempt FROM v29_exec.execution_records WHERE ticket_digest = %s AND false",\n                (digest,))'),
)
SETTLE_REPLAY_ARM = """                } else {
                    (
                        SettleResult::Replay(receipt),
                        TypedExport::success(ExportStatus::Replay, facts),
                    )
                }"""
MUT_SETTLE_REPLAY_AS_COMMITTED = (E(OWNER_RS,
    SETTLE_REPLAY_ARM,
    SETTLE_REPLAY_ARM.replace("ExportStatus::Replay", "ExportStatus::Committed")),)
MUT_DISABLE_OBLIGATION_CLAIM_CAS = (
    E(LEDGER,
      'if state != "planned" or int(generation) != expected:\n                    return _reply("Invalid", reason="stale_obligation_generation")',
      'if False:\n                    return _reply("Invalid", reason="stale_obligation_generation")'),
    E(LEDGER,
      'if cursor.rowcount != 1:\n                    return _reply("Invalid", reason="stale_obligation_generation")',
      'if False:\n                    return _reply("Invalid", reason="stale_obligation_generation")'),
)


MUT_LEGACY_FABRICATE_VALIDATED = (E(LEGACY_RS,
    '            None => (Step::Unknown, Vec::new(), None),',
    '            None => {\n                let state = if op == OP_CREATE { "planned" } else { "executing" };\n                let generation = if op == OP_CREATE { 1 } else { 2 };\n                (\n                    Step::Committed,\n                    response.clone(),\n                    Some(StateObservation { state: state.to_owned(), generation }),\n                )\n            },'),)

ROWS = (
    R("positive-boundary-transition", "POSITIVE-boundary-transition", "permit", "positive_unicode_replay", 329,
      "positive boundary must commit", (320,), (E(LEDGER,
        "AND core_state = 'CLAIMED' AND original_fence = %s",
        "AND core_state = 'PLANNED' AND original_fence = %s"),),
      "the atomic CLAIMED-to-DISPATCHED transition is required"),
    R("claim-derived-expiry", "F1-claim-derived-expiry", "permit", "positive_unicode_replay", 352,
      "expiry must be derived from original claim created_at plus original policy", (320, 329), (E(LEDGER,
        "        return row\n\n    def _obligation",
        "        return row[:4] + (int(row[4]) * 2,) + row[5:]\n\n    def _obligation"),),
      "dropping the original policy bound must be detected"),
    R("expiry-inclusive-equality", "F1-expiry-inclusivity", "permit", "positive_unicode_replay", 355,
      "same-fixture controlled integer samples must make expiry equality live", (320,), (E(LEDGER,
        "return int(expiry_ms) < int(now_ms)",
        "return int(expiry_ms) <= int(now_ms)"),),
      "the final authorized millisecond is inclusive"),
    R("replay-before-freshness", "B9-replay-before-freshness", "permit", "positive_unicode_replay", 364,
      "B9 fresh-transaction replay must return exact original receipt", (320, 329, 352), (E(LEDGER,
        "            if existing_boundary is not None:\n                if digest == meta[\"ticket_digest\"]:",
        "            if existing_boundary is not None:\n                if False:"),),
      "immutable replay must precede retirement/freshness"),
    R("active-owner-admission", "B1-active-owner-admission", "permit", "b1_stale_owner", 283,
      "B1 wrong fence must be Invalid/stale_owner", (279, 280), (
        E(LEDGER, "if row is None or row[1] != fence:", "if row is None:"),
        E(LEDGER, 'if record["original_owner"] != auth["owner"] or record["original_fence"] != auth["current_fence"]:', 'if False:'),
      ), "a wrong fence must not be admitted merely because the owner exists"),
    R("exact-attempt-no-rewrite", "B2-exact-attempt-no-rewrite", "permit", "b2_existing_exact_attempt", 303,
      "B2 exact pre-existing attempt must refuse", (299,), MUT_DUPLICATE_IDENTITY,
      "a conflicting insert must not become an update/winner"),
    R("one-outstanding-claim", "B3-one-outstanding-claim", "permit", "b3_occupied_port", 381,
      "B3 occupied-port claim must be local Invalid", (), (E(OWNER_RS,
        "        if self.outstanding.is_some() {\n            return (\n                ClaimResult::Invalid(\"outstanding_claim\"),\n                TypedExport::failure(ExportStatus::Invalid, \"outstanding_claim\"),\n            );\n        }",
        "        if false {\n            return (\n                ClaimResult::Invalid(\"outstanding_claim\"),\n                TypedExport::failure(ExportStatus::Invalid, \"outstanding_claim\"),\n            );\n        }"),),
      "the occupied owner port must refuse a second claim before SQL"),
    R("single-claim-winner", "B4-single-claim-winner", "permit", "b4_cross_thread_duplicate", 411,
      "B4 cross-thread double claim must have one winner and one typed duplicate refusal", (408,), MUT_CONFLICT_UPDATE,
      "a duplicate insert loser must not be acknowledged as a winner"),
    R("distinct-physical-attempt", "B4-distinct-physical-attempt", "permit", "distinct_physical_attempt", 432,
      "second policy-approved attempt must be insertable", (430,), (E(LEDGER,
        '"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s AND attempt = %s",\n                (execution_id, attempt))\n            if cursor.fetchone() is not None:\n                return _reply("Invalid", reason="intent_already_exists")',
        '"SELECT 1 FROM v29_exec.execution_records WHERE execution_id = %s",\n                (execution_id,))\n            if cursor.fetchone() is not None:\n                return _reply("Invalid", reason="intent_already_exists")'),),
      "deduplication must use the exact attempt primary key, not the execution id alone"),
    R("sql-claimed-guard", "B5-sql-claimed-guard", "permit", "b5_missing_rust_permit", 461,
      "B5 lower SQL PLANNED row must refuse first write", (444,), (
        E(LEDGER, 'if meta["core_state"] != "CLAIMED":', 'if False:'),
        E(LEDGER, "AND core_state = 'CLAIMED' AND original_fence = %s", "AND core_state IN ('PLANNED','CLAIMED') AND original_fence = %s"),
      ), "SQL must retain an effective CLAIMED guard even below the Rust custody guard"),
    R("retired-fence", "B6-retired-fence", "permit", "b6_retired_fence", 479,
      "B6 stale fence must conflict with no partial boundary", (475,), MUT_IGNORE_TERMINATION,
      "retirement must invalidate the original fence"),
    R("expired-authorization", "B7-expired-authorization", "permit", "b7_expired_authorization", 509,
      "B7 expiry must conflict with rollback", (504,), (E(LEDGER,
        "if self._authorization_expired(expiry_ms, now_ms):",
        "if False:"),),
      "expired authorization must stop first write"),
    R("ticket-recomputation", "B8-ticket-recomputation", "permit", "b8_digest_corruption", 530,
      "B8 durable digest corruption must be distinct corruption", (523,), (
        E(LEDGER, 'elif record_ticket_digest(record) != meta["ticket_digest"]:', 'elif False:'),
        E(LEDGER, '            if digest != meta["ticket_digest"]:\n                return _reply("Conflict", reason="ticket_digest_mismatch")', '            if False:\n                return _reply("Conflict", reason="ticket_digest_mismatch")'),
      ), "stored digests are not authority unless recomputed from the canonical record"),
    R("exact-reread-projection", "B10-exact-reread-projection", "permit", "b10_dispatched_reread", 565,
      "B10 fresh rereads must expose exact DISPATCHED/boundary facts", (560,), (E(OWNER_RS,
        "            TypedFacts::RereadRecord {\n                execution_id, attempt, record, core_state, outcome, outcome_digest, ticket_digest,\n            } => object(vec![\n                (\"attempt\", json_integer(u64::from(*attempt))),\n                (\"core_state\", string(core_state)),\n",
        "            TypedFacts::RereadRecord {\n                execution_id, attempt, record, core_state, outcome, outcome_digest, ticket_digest,\n            } => object(vec![\n                (\"attempt\", json_integer(u64::from(*attempt))),\n                (\"core_state\", string(\"PLANNED\")),\n"),),
      "the validated reread projection must export the actual DISPATCHED core state"),
    R("post-claim-ack-no-remint", "B11-post-claim-ack-no-remint", "permit", "b11_claim_ack_loss", 585,
      "B11 post-ACK-loss duplicate claim must be refused", (582,), MUT_DUPLICATE_IDENTITY,
      "the durable exact-attempt/identity checks must refuse a retry after claim ACK loss rather than reminting a fresh commit"),
    R("missing-record-reread-typing", "B16-missing-reread-typing", "permit", "b16_missing_reread", 732,
      "B16 missing record reread must be Ok(None)-shaped", (), (E(OWNER_RS,
        "    pub(crate) fn reread_record_with_export(\n        &self,\n        execution_id: &str,\n        attempt: u32,\n    ) -> (Result<Option<ExecutionRecord>, PortError>, TypedExport) {\n        let request = envelope(OP_REREAD_RECORD, vec![\n            (\"attempt\", json_integer(u64::from(attempt))),\n            (\"execution_id\", string(execution_id)),\n        ]);\n        let Ok(reply) = self.typed_call(OP_REREAD_RECORD, request) else {\n            return (\n                Err(PortError::VisibilityFailure),\n                TypedExport::failure(ExportStatus::Unknown, \"visibility_failure\"),\n            );\n        };\n        match reply.status.as_str() {\n            \"Missing\" if reply.reason.is_none() && reply.facts.is_empty() => (\n                Ok(None),\n                TypedExport::success(ExportStatus::Missing, TypedFacts::Empty),\n            ),\n",
        "    pub(crate) fn reread_record_with_export(\n        &self,\n        execution_id: &str,\n        attempt: u32,\n    ) -> (Result<Option<ExecutionRecord>, PortError>, TypedExport) {\n        let request = envelope(OP_REREAD_RECORD, vec![\n            (\"attempt\", json_integer(u64::from(attempt))),\n            (\"execution_id\", string(execution_id)),\n        ]);\n        let Ok(reply) = self.typed_call(OP_REREAD_RECORD, request) else {\n            return (\n                Err(PortError::VisibilityFailure),\n                TypedExport::failure(ExportStatus::Unknown, \"visibility_failure\"),\n            );\n        };\n        match reply.status.as_str() {\n            \"Missing\" if reply.reason.is_none() && reply.facts.is_empty() => (\n                Ok(None),\n                TypedExport::success(ExportStatus::Committed, TypedFacts::Empty),\n            ),\n"),),
      "record absence must not collapse into a present/committed result"),
    R("missing-boundary-reread-typing", "B16-missing-reread-typing", "permit", "b16_missing_reread", 735,
      "B16 missing boundary reread must be Ok(None)-shaped", (732,), (E(OWNER_RS,
        "    pub(crate) fn reread_boundary_with_export(\n        &self,\n        execution_id: &str,\n        attempt: u32,\n    ) -> (Result<Option<BoundaryReceipt>, PortError>, TypedExport) {\n        let request = envelope(OP_REREAD_BOUNDARY, vec![\n            (\"attempt\", json_integer(u64::from(attempt))),\n            (\"execution_id\", string(execution_id)),\n        ]);\n        let Ok(reply) = self.typed_call(OP_REREAD_BOUNDARY, request) else {\n            return (\n                Err(PortError::VisibilityFailure),\n                TypedExport::failure(ExportStatus::Unknown, \"visibility_failure\"),\n            );\n        };\n        match reply.status.as_str() {\n            \"Missing\" if reply.reason.is_none() && reply.facts.is_empty() => (\n                Ok(None),\n                TypedExport::success(ExportStatus::Missing, TypedFacts::Empty),\n            ),\n",
        "    pub(crate) fn reread_boundary_with_export(\n        &self,\n        execution_id: &str,\n        attempt: u32,\n    ) -> (Result<Option<BoundaryReceipt>, PortError>, TypedExport) {\n        let request = envelope(OP_REREAD_BOUNDARY, vec![\n            (\"attempt\", json_integer(u64::from(attempt))),\n            (\"execution_id\", string(execution_id)),\n        ]);\n        let Ok(reply) = self.typed_call(OP_REREAD_BOUNDARY, request) else {\n            return (\n                Err(PortError::VisibilityFailure),\n                TypedExport::failure(ExportStatus::Unknown, \"visibility_failure\"),\n            );\n        };\n        match reply.status.as_str() {\n            \"Missing\" if reply.reason.is_none() && reply.facts.is_empty() => (\n                Ok(None),\n                TypedExport::success(ExportStatus::Committed, TypedFacts::Empty),\n            ),\n"),),
      "boundary absence must not collapse into a present/committed result"),
    R("read-only-replay-after-ack-loss", "B12-read-only-replay", "permit", "b12_boundary_ack_loss", 605,
      "B12 same surviving permit must recover exact read-only replay", (597, 601), MUT_REWRITE_AFTER_UNKNOWN,
      "a surviving permit after ACK loss must not request another write"),
    R("settle-ack-exact-replay", "settle-ack-exact-replay", "permit", "settle_ack_loss", 917,
      "settle recovery replay must be exact and stable", (903, 909, 913), MUT_SETTLE_REPLAY_AS_COMMITTED,
      "a validated settle Replay after ACK loss must not be exported as a fresh Committed settlement"),
    R("definite-rollback-no-rearm", "F3-definite-rollback-no-rearm", "permit", "precommit_rollback", 760,
      "after a definite pre-commit rollback the demoted permit must be recovery-only", (749, 752, 755), MUT_REWRITE_AFTER_UNKNOWN,
      "even a definite no-write outcome does not rearm first-write authority"),
    R("stale-revalidate", "B14-stale-revalidate", "permit", "revalidate_freshness", 785,
      "B14 stale revalidate must be exact and zero-write", (773, 777), MUT_IGNORE_TERMINATION,
      "stale authentication must not revalidate"),
    R("missing-evidence-debt", "F5-missing-evidence-debt", "permit", "reconcile_empty_debt", 804,
      "missing evidence must become send_uncertain debt", (798,), (
        E(LEDGER,
          'if ambiguous_visibility or not visible_rows or "send_uncertain" in observations or len(responded_payloads) > 1 \\\n                    or (responded_payloads and nonresponded):',
          'if ambiguous_visibility or "send_uncertain" in observations or len(responded_payloads) > 1 \\\n                    or (responded_payloads and nonresponded):'),
        E(LEDGER,
          '            else:\n                outcome = "send_uncertain"\n                response_digest = None\n                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)\n                residual = True',
          '            else:\n                outcome = "responded_ok"\n                response_digest = None\n                manual = any(bool(canonical["manual_debt"]) for _id, canonical in visible_rows)\n                residual = True'),
      ), "absence of evidence must not be promoted to a successful response"),
    R("settle-conflict", "B15-settle-conflict", "permit", "settle_receipt_conflict", 844,
      "B15 outcome mismatch must conflict without rewrite", (821, 831, 835, 838), (E(LEDGER,
        '                return _reply("Conflict", reason="settle_outcome_conflict")',
        '                return _reply("Replay", self._settle_facts(existing))'),),
      "a settled receipt must not replay a different outcome/digest"),
    R("cross-status-evidence-conflict", "F5-cross-status-evidence-conflict", "permit", "conflicting_evidence", 941,
      "conflicting evidence must degrade to send_uncertain debt", (929,), (E(LEDGER,
        "len(responded_payloads) > 1",
        "len(responded_payloads) > 2"),),
      "conflicting response observations must degrade to debt rather than pick a response"),
    R("evidence-payload-conflict", "F5-payload-conflict", "permit", "reduction", 1182,
      "conflicting typed reduction must produce Debt", (1170,), (E(LEDGER,
        "len(responded_payloads) > 1",
        "len(responded_payloads) > 2"),),
      "same-status/different-payload evidence must conflict rather than pick a response"),
    R("complete-typed-evidence", "F5-complete-typed-evidence", "permit", "typed_evidence", 1149,
      "typed field mismatch monotonic_ms", (1137,), (E(LEDGER,
        "if not any(supplied == canonical for canonical in visible_canonical):",
        'if not any(supplied.get("wire_sha256") == canonical.get("wire_sha256") for canonical in visible_canonical):'),),
      "wire hash or label equivalence cannot substitute for the complete typed payload"),
    R("witness-time-nonconflict", "F5-witness-time-nonconflict", "permit", "reduction", 1182,
      "consistent typed reduction must produce Adopted", (1170,), (E(LEDGER,
        '(canonical["observation"], canonical["response_digest"], bool(canonical["manual_debt"]),\n                 canonical["residual_debt"] is not None)',
        '(canonical["observation"], canonical["response_digest"], bool(canonical["manual_debt"]),\n                 canonical["residual_debt"] is not None, canonical["monotonic_ms"])'),),
      "witness timestamps alone must not contradict the same outcome payload"),
    R("visibility-ambiguity", "F5-visibility-ambiguity", "permit", "hidden_evidence", 1215,
      "ambiguous non-visible evidence must degrade to uncertain debt", (1202,), (E(LEDGER,
        "ambiguous_visibility = True",
        "ambiguous_visibility = False"),),
      "non-visible evidence cannot be ignored as ordinary absence"),
    R("known-not-sent-positive-settlement", "known-not-sent-positive-settlement", "permit", "known_not_sent", 981,
      "legitimate pre-dispatch no-action proof must settle", (974,), (E(LEDGER,
        "                if cursor.fetchone() is None:\n                    return _reply(\"Conflict\", reason=\"pre_dispatch_evidence_missing\")\n",
        "                if True:\n                    return _reply(\"Conflict\", reason=\"pre_dispatch_evidence_missing\")\n"),),
      "a legitimate visible pre-dispatch proof must be sufficient for typed no-action settlement"),
    R("original-authority", "F2-original-authority", "permit", "authority_confusion", 1012,
      "unrelated active pair must not authorize first write: owner-unrelated", (1007,), (E(LEDGER,
        'if request["owner"] != record["original_owner"] or request["fence"] != record["original_fence"]:',
        'if False:'),),
      "a valid unrelated owner/fence pair is not authority for this record"),
    R("strict-expiry-wire", "F2-strict-expiry-wire", "permit", "authority_confusion", 1028,
      "caller-carried expiry must be rejected by strict wire shape", (1007,), (E(NATIVE_PY,
        '        require_exact_object(request, {"schema", "op", "execution_id", "attempt", "ticket_digest", "owner",\n                                       "fence", "boundary_write", "obligation_generation"}, "request")',
        '        pass'),),
      "caller-carried expiry must be rejected before SQL"),
    R("shared-association", "F8-shared-association", "permit", "corrupt_association", 1049,
      "wrong boundary fence must surface as shared-association corruption", (1044,), (E(LEDGER,
        'elif boundary["ticket_digest"] != meta["ticket_digest"] or boundary["fence"] != record["original_fence"]:',
        'elif False:'),),
      "record/boundary association must be recomputed as one authority snapshot"),
    R("transaction-autocommit", "F4-transaction-mode", "permit", "transaction_authority", 1071,
      "autocommit must be a no-SQL invalid refusal", (), (E(NATIVE_PY,
        "        if self._connection.autocommit is not False:\n            return self._without_sql(op, out, out_cap, \"Invalid\", \"autocommit_connection\")",
        "        if False:\n            return self._without_sql(op, out, out_cap, \"Invalid\", \"autocommit_connection\")"),),
      "autocommit invocation must be refused rather than adopted"),
    R("transaction-isolation", "F4-transaction-mode", "permit", "transaction_authority", 1104,
      "callback must enforce and verify READ COMMITTED", (), (E(NATIVE_PY,
        '                cursor.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")',
        '                cursor.execute("SELECT 1")'),),
      "the owned transaction must enforce READ COMMITTED before data access"),
    R("capacity-rollback", "F4-rollback-atomicity", "permit", "output_capacity", 1122,
      "output-capacity failure must roll back all provisional boundary work", (1117,), (E(NATIVE_PY,
        "            if len(payload) + 1 > out_cap:\n                if not self._rollback_verified_idle():\n                    return -3\n                return -1",
        "            if len(payload) + 1 > out_cap:\n                return -1"),),
      "pre-encoded output failure must roll back provisional writes"),
    R("owner-integrated-settlement", "OWNER-integrated-settlement", "native", "positive_execute_repeat", 154,
      "positive owner execution must settle", (), (E(LEDGER,
        "WHERE execution_id = %s AND attempt = %s AND core_state = 'DISPATCHED'",
        "WHERE execution_id = %s AND attempt = %s AND core_state = 'CLAIMED'"),),
      "the native positive flow requires durable evidence/outcome publication"),
    R("owner-repeat-intent-stage-reason", "OWNER-repeat-intent-stage-reason", "native", "positive_execute_repeat", 202,
      "repeat invocation must stop at claim with durable intent refusal", (154, 194), MUT_DUPLICATE_IDENTITY,
      "the durable-intent precheck is load-bearing for the exact claim-stage intent_already_exists stop; this row deliberately does not credit the independent physical no-action half"),
    R("owner-obligation-cas-claim-stop", "OWNER-obligation-cas", "native", "obligation_cas", 284,
      "competing resolved-not-sent obligation must stop at claim with stale generation", (), MUT_DISABLE_OBLIGATION_CLAIM_CAS,
      "the combined precheck-plus-rowcount claim-time obligation CAS enforcement is load-bearing for the claim-stage stop"),
    R("real-idle-gate", "F6-real-idle-gate", "native", "idle_guard", 252,
      "real non-IDLE driver state must prevent fixture action", (), (E(LIB_RS,
        "    if idle != 0 {\n        fail!(\"idle_guard\", \"non_idle_connection\");\n    }",
        "    if false {\n        fail!(\"idle_guard\", \"non_idle_connection\");\n    }"),),
      "the real driver IDLE sample must gate the action edge"),
    R("lease-bound", "F7-lease-bound", "native", "insufficient_lease", 325,
      "insufficient lease must prevent fixture action", (), (E(PG_CLOCK_RS,
        "    let remaining_lease_ms = input.lease_until_ms\n        .checked_sub(conservative_now_ms)\n        .ok_or(ClockBoundError::InsufficientLease)?;\n    if remaining_lease_ms < required_lease_ms {\n        return Err(ClockBoundError::InsufficientLease);\n    }",
        "    let remaining_lease_ms = u64::MAX;\n    if false {\n        return Err(ClockBoundError::InsufficientLease);\n    }"),),
      "remaining lease must cover action deadline plus cleanup margin"),
    R("clock-freshness", "F7-clock-freshness", "native", "stale_clock", 345,
      "stale trusted clock sample must prevent fixture action", (), (E(PG_CLOCK_RS,
        "    if rate_adjusted_age_ms > CLOCK_SAMPLE_FRESHNESS_LIMIT_MS {\n        return Err(ClockBoundError::StaleClockSample);\n    }",
        "    if false {\n        return Err(ClockBoundError::StaleClockSample);\n    }"),),
      "a stale trusted DB-clock sample must stop the action edge"),
    R("authorization-expiry-action", "F7-authorization-expiry", "native", "expiry_clock", 364,
      "expired boundary authorization must prevent fixture action", (), (E(PG_CLOCK_RS,
        "    if action_complete_ms > input.authorization_expiry_ms {\n        return Err(ClockBoundError::AuthorizationExpired);\n    }",
        "    if false {\n        return Err(ClockBoundError::AuthorizationExpired);\n    }"),),
      "adequate lease cannot rescue an expired boundary authorization"),
    R("clock-sample-upper-bound", "F7-clock-sample-upper-bound", "export", "a7_clock_sql_sample_ceiling", 1993,
      "fractional op32 DB clock sample must use the millisecond ceiling", (), (E(LEDGER,
        'cursor.execute("SELECT ceil(extract(epoch from clock_timestamp()) * 1000)::bigint")',
        'cursor.execute("SELECT floor(extract(epoch from clock_timestamp()) * 1000)::bigint")'),),
      "the op32 trusted sample is an upper bound only when fractional milliseconds round up"),
    R("clock-duration-ceiling", "F7-clock-duration-ceiling", "export", "a7_clock_fractional_ceiling", 2014,
      "fractional microsecond inputs must round up", (), (E(PG_CLOCK_RS,
        "    let milliseconds = micros / 1_000 + u128::from(micros % 1_000 != 0);",
        "    let milliseconds = micros / 1_000;"),),
      "fractional local round-trip/elapsed measurements must round up before entering the integer bound"),
    R("clock-rtt-in-action-bound", "F7-clock-rtt-age", "export", "a7_clock_bound_includes_rtt", 2014,
      "conservative action-edge bound must include ceiling RTT", (), (E(PG_CLOCK_RS,
        "    let sample_age_upper_ms = rtt_upper_ms\n        .checked_add(post_finish_elapsed_upper_ms)\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let sample_age_upper_ms = post_finish_elapsed_upper_ms;"),),
      "the unknown position of the DB sample inside its round trip makes the full ceiling RTT part of sample age"),
    R("clock-elapsed-in-action-bound", "F7-clock-post-finish-age", "export", "a7_clock_bound_includes_elapsed", 2014,
      "conservative action-edge bound must include ceiling post-finish elapsed time", (), (E(PG_CLOCK_RS,
        "    let sample_age_upper_ms = rtt_upper_ms\n        .checked_add(post_finish_elapsed_upper_ms)\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let sample_age_upper_ms = rtt_upper_ms;"),),
      "post-finish elapsed time is part of the trusted sample's total age"),
    R("clock-rate-margin-in-action-bound", "F7-clock-rate-margin", "export", "a7_clock_bound_includes_rate_margin", 2014,
      "conservative action-edge bound must include the checked rate margin", (), (E(PG_CLOCK_RS,
        "        .and_then(|value| value.checked_add(rate_margin_ms))",
        "        .and_then(|value| value.checked_add(0))"),),
      "the local monotonic sample age cannot be applied to the DB wall clock without the explicit rate-error margin"),
    R("clock-freshness-total-age-boundary", "F7-clock-freshness", "export", "a7_clock_freshness_total_age", 2014,
      "rate-adjusted total RTT plus post-finish age", (), (E(PG_CLOCK_RS,
        "    if rate_adjusted_age_ms > CLOCK_SAMPLE_FRESHNESS_LIMIT_MS {",
        "    if post_finish_elapsed_upper_ms > CLOCK_SAMPLE_FRESHNESS_LIMIT_MS {"),),
      "freshness may not ignore the round-trip portion of total sample age"),
    R("authorization-expiry-first-overdue-ms", "F7-authorization-expiry", "export", "a7_clock_expiry_edge", 2014,
      "action completion must pass at expiry equality and reject expiry plus one millisecond", (), (E(PG_CLOCK_RS,
        "    if action_complete_ms > input.authorization_expiry_ms {",
        "    if action_complete_ms >= input.authorization_expiry_ms {"),),
      "the expiry boundary is inclusive at equality and the first later millisecond is rejected"),
    R("lease-exact-boundary", "F7-lease-bound", "export", "a7_clock_lease_edge", 2014,
      "lease must pass exact required coverage and reject one millisecond short", (), (E(PG_CLOCK_RS,
        "    if remaining_lease_ms < required_lease_ms {",
        "    if remaining_lease_ms <= required_lease_ms {"),),
      "exactly sufficient lease coverage is valid while one millisecond short is rejected"),
    R("clock-freshness-rate-adjusted", "F7-clock-freshness", "export", "a7_clock_freshness_total_age", 2014,
      "rate-adjusted total RTT plus post-finish age", (), (E(PG_CLOCK_RS,
        "    let rate_adjusted_age_ms = sample_age_upper_ms\n        .checked_add(rate_margin_ms)\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let rate_adjusted_age_ms = sample_age_upper_ms;"),),
      "the freshness limit is wall-clock-domain, so dropping the rate correction from the measured total age under-rejects the first stale input"),
    R("clock-rtt-integration-in-action-bound", "F7-clock-rtt-age", "native", "clock_rtt_in_action_bound", 412,
      "measured clock-sample round-trip time must enter the total sample age", (), (E(PG_CLOCK_RS,
        "    let sample_age_upper_ms = rtt_upper_ms\n        .checked_add(post_finish_elapsed_upper_ms)\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let sample_age_upper_ms = post_finish_elapsed_upper_ms;"),),
      "the integration lane injects real round-trip time inside the op32 invocation; omitting it from the sample age must turn the stale refusal into a settled action"),
    R("clock-sample-age-wrapping", "F7-clock-overflow-fail-closed", "export", "a7_clock_overflow_fail_closed", 2014,
      "overflow and lease-before-now arithmetic must fail closed", (), (E(PG_CLOCK_RS,
        "    let sample_age_upper_ms = rtt_upper_ms\n        .checked_add(post_finish_elapsed_upper_ms)\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let sample_age_upper_ms = rtt_upper_ms\n        .wrapping_add(post_finish_elapsed_upper_ms);"),),
      "wrapping the sample-age addition turns an overflowing round-trip plus elapsed sum into a small fresh age instead of failing closed"),
    R("clock-conservative-now-saturating", "F7-clock-overflow-fail-closed", "export", "a7_clock_overflow_fail_closed", 2014,
      "overflow and lease-before-now arithmetic must fail closed", (), (E(PG_CLOCK_RS,
        "    let conservative_now_ms = input.db_sample_upper_ms\n        .checked_add(sample_age_upper_ms)\n        .and_then(|value| value.checked_add(rate_margin_ms))\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let conservative_now_ms = input.db_sample_upper_ms\n        .saturating_add(sample_age_upper_ms)\n        .saturating_add(rate_margin_ms);"),),
      "saturating the conservative-now chain lets an overflowing database sample become a maximal but accepted present instead of failing closed"),
    R("clock-required-lease-saturating", "F7-clock-overflow-fail-closed", "export", "a7_clock_overflow_fail_closed", 2014,
      "overflow and lease-before-now arithmetic must fail closed", (), (E(PG_CLOCK_RS,
        "    let required_lease_ms = input.action_deadline_ms\n        .checked_add(input.cleanup_margin_ms)\n        .ok_or(ClockBoundError::IntervalOverflow)?;",
        "    let required_lease_ms = input.action_deadline_ms\n        .saturating_add(input.cleanup_margin_ms);"),),
      "saturating the deadline plus cleanup requirement lets an overflowing horizon be exactly met by a maximal lease instead of failing closed"),
    R("clock-lease-remaining-saturating", "F7-clock-overflow-fail-closed", "export", "a7_clock_overflow_fail_closed", 2014,
      "overflow and lease-before-now arithmetic must fail closed", (), (E(PG_CLOCK_RS,
        "    let remaining_lease_ms = input.lease_until_ms\n        .checked_sub(conservative_now_ms)\n        .ok_or(ClockBoundError::InsufficientLease)?;",
        "    let remaining_lease_ms = input.lease_until_ms\n        .saturating_sub(conservative_now_ms);"),),
      "saturating the remaining-lease subtraction reports zero coverage for a lease entirely in the past, which a zero requirement would wrongly accept"),
    R("clock-duration-error-swallow", "F7-clock-overflow-fail-closed", "export", "a7_clock_overflow_fail_closed", 2014,
      "overflow and lease-before-now arithmetic must fail closed", (), (E(PG_CLOCK_RS,
        "    u64::try_from(milliseconds).map_err(|_| ClockBoundError::IntervalOverflow)",
        "    Ok(u64::try_from(milliseconds).unwrap_or(0))"),),
      "swallowing the microsecond conversion overflow as zero turns an unrepresentable duration into a fresh zero-age sample"),
    R("clock-rate-margin-reciprocal-denominator", "F7-clock-rate-margin", "export", "a7_clock_freshness_total_age", 2014,
      "rate-adjusted total RTT plus post-finish age", (), (E(PG_CLOCK_RS,
        "    ceil_div_to_u64(numerator, 1_000_000 - ppm)",
        "    ceil_div_to_u64(numerator, 100_000 - ppm)"),),
      "the reciprocal denominator magnitude is load-bearing for the exact correction; note the simple and reciprocal forms first diverge only at age 1000 ms, which the rate-adjusted freshness boundary already rejects, so the credited denominator mutant is a constant-scale reduction that inflates the margin at the exact fresh boundary"),
    R("thread-affinity", "OWNER-thread-affinity", "native", "thread_affinity", 388,
      "cross-thread session use must be refused before SQL", (387,), (E(LIB_RS,
        "    if session.thread != std::thread::current().id() {\n        return None;\n    }",
        "    if false {\n        return None;\n    }"),),
      "owner sessions are thread-confined"),

    R("export-raw-ack-boundary", "X1-raw-ack-boundary", "export", "a1_boundary_expiry_mismatch", 391,
      "altered expiry must export Unknown rejection", (383,), (E(OWNER_RS,
        "                    || receipt.authorization_expiry_ms != permit.authorization_expiry_ms()\n",
        "                    || false\n"),),
      "raw committed boundary ACK must not win when the validated expiry binding is wrong"),
    R("export-raw-ack-settle", "X1-raw-ack-settle", "export", "a2_settle_outcome_digest_mismatch", 491,
      "altered outcome digest must export Unknown rejection", (), (E(OWNER_RS,
        "                    || receipt.outcome_digest != outcome_digest\n",
        "                    || false\n"),),
      "raw committed settle ACK must not win when the validated outcome digest is wrong"),
    R("export-invalid-facts-retained", "X2-invalid-facts-retained", "export", "a3_reconcile_adopted_vs_debt", 771,
      "witness fields stay internal", (769, 770), (E(OWNER_RS,
        "                let mut entries = vec![(\"reason\", string(reason))];",
        "                let mut entries = vec![(\"reason\", string(reason)), (\"_witness\", string(reason))];"),),
      "an otherwise valid projection must not retain internal/raw witness data"),
    R("export-replay-conflation", "X3-replay-conflation", "export", "a3_boundary_exact_replay", 683,
      "second presentation must be exact replay", (), (E(OWNER_RS,
        "                    (\n                        BoundaryCommitResult::Replay(receipt),\n                        TypedExport::success(ExportStatus::Replay, facts),\n                    )",
        "                    (\n                        BoundaryCommitResult::Replay(receipt),\n                        TypedExport::success(ExportStatus::Committed, facts),\n                    )"),),
      "exact boundary replay must not collapse into a fresh committed success"),
    R("export-missing-conflation", "X3-missing-conflation", "export", "a3_reread_missing", 730,
      "missing boundary must be Missing/0", (726, 727), (E(OWNER_RS,
        "    pub(crate) fn reread_boundary_with_export(\n        &self,\n        execution_id: &str,\n        attempt: u32,\n    ) -> (Result<Option<BoundaryReceipt>, PortError>, TypedExport) {\n        let request = envelope(OP_REREAD_BOUNDARY, vec![\n            (\"attempt\", json_integer(u64::from(attempt))),\n            (\"execution_id\", string(execution_id)),\n        ]);\n        let Ok(reply) = self.typed_call(OP_REREAD_BOUNDARY, request) else {\n            return (\n                Err(PortError::VisibilityFailure),\n                TypedExport::failure(ExportStatus::Unknown, \"visibility_failure\"),\n            );\n        };\n        match reply.status.as_str() {\n            \"Missing\" if reply.reason.is_none() && reply.facts.is_empty() => (\n                Ok(None),\n                TypedExport::success(ExportStatus::Missing, TypedFacts::Empty),\n            ),",
        "    pub(crate) fn reread_boundary_with_export(\n        &self,\n        execution_id: &str,\n        attempt: u32,\n    ) -> (Result<Option<BoundaryReceipt>, PortError>, TypedExport) {\n        let request = envelope(OP_REREAD_BOUNDARY, vec![\n            (\"attempt\", json_integer(u64::from(attempt))),\n            (\"execution_id\", string(execution_id)),\n        ]);\n        let Ok(reply) = self.typed_call(OP_REREAD_BOUNDARY, request) else {\n            return (\n                Err(PortError::VisibilityFailure),\n                TypedExport::failure(ExportStatus::Unknown, \"visibility_failure\"),\n            );\n        };\n        match reply.status.as_str() {\n            \"Missing\" if reply.reason.is_none() && reply.facts.is_empty() => (\n                Ok(None),\n                TypedExport::success(ExportStatus::Committed, TypedFacts::Empty),\n            ),"),),
      "typed absence must not collapse into a present/committed result"),
    R("export-debt-conflation", "X3-debt-conflation", "export", "a3_reconcile_adopted_vs_debt", 787,
      "send_uncertain must adopt as Debt/0", (769, 770, 771), (E(OWNER_RS,
        "                    (ReconcileResult::Debt(reason), TypedExport::success(ExportStatus::Debt, facts))",
        "                    (ReconcileResult::Debt(reason), TypedExport::success(ExportStatus::Adopted, facts))"),),
      "residual debt must not collapse into ordinary adoption"),
    R("export-roundtrip-contradiction", "X4-roundtrip-contradiction", "export", "a5_round_trip_owned_altered_second", 1198,
      "altered second replay must fail closed with 3", (), (E(LIB_RS,
        "        BoundaryCommitResult::Replay(_) => write_outcome(\"boundary_response_unvalidated\", 3),",
        "        BoundaryCommitResult::Replay(_) => write_outcome(&boundary.boundary_id, 4),"),),
      "a contradictory second presentation must not restore default round-trip success"),
    R("export-legacy-create-validation", "X6-legacy-create-validation", "export", "a6_legacy_dispatch_fabricated_create", 1835,
      "fabricated create bytes must not export success", (), MUT_LEGACY_FABRICATE_VALIDATED,
      "a positive byte count for malformed create bytes must not become a validated create acknowledgement"),
    R("export-legacy-claim-validation", "X6-legacy-claim-validation", "export", "a6_legacy_dispatch_fabricated_claim", 1850,
      "fabricated claim bytes must not export success", (), MUT_LEGACY_FABRICATE_VALIDATED,
      "a positive byte count for malformed claim bytes must not become a validated claim acknowledgement"),
    R("export-legacy-read-validation", "X6-legacy-read-validation", "export", "a6_legacy_dispatch_fabricated_read", 1411,
      "fabricated read bytes must not export success", (), MUT_LEGACY_FABRICATE_VALIDATED,
      "a positive byte count for malformed read bytes must not become a validated state/generation observation"),
    R("export-legacy-request-association", "X6-legacy-request-association", "export", "a6_legacy_dispatch_wrong_identity", 1423,
      "wrong request association must not export success", (), (E(LEGACY_RS,
        '    if std::str::from_utf8(&id_bytes).ok()? != expected_execution_id {\n        return None;\n    }\n    let state = component(parts.next(), "state=")?;',
        '    if false {\n        return None;\n    }\n    let state = component(parts.next(), "state=")?;'),),
      "a well-formed reply for another execution id must not satisfy this request"),
    R("export-legacy-generation-validation", "X6-legacy-generation-validation", "export", "a6_legacy_dispatch_wrong_generation", 1433,
      "wrong generation must not export success", (), (E(LEGACY_RS,
        '            Some(observed) if observed.state == "executing" && observed.generation == next_generation => {\n                Ok((Step::Committed, String::from_utf8_lossy(&response).into_owned()))',
        '            Some(observed) if observed.state == "executing" => {\n                Ok((Step::Committed, String::from_utf8_lossy(&response).into_owned()))'),),
      "the final reread must prove the exact post-claim generation"),
    R("export-legacy-clock-oversize", "X6-legacy-clock-oversize", "export", "a6_clock_negative_lanes", 1506,
      "oversize clock report must reject rather than truncate", (1503, 1505), (
        E(LEGACY_RS,
          '    if code <= 0 || code as usize > buffer.len() {',
          '    if code <= 0 {'),
        E(LEGACY_RS,
          '        return Err(REFUSED);\n    }\n    let length = code as usize;',
          '        return Err(REFUSED);\n    }\n    let length = (code as usize).min(buffer.len());'),
        E(LEGACY_RS,
          '    let text = std::str::from_utf8(&buffer[..length]).map_err(|_| REFUSED)?;\n    let value = parse_decimal_u64(text).ok_or(REFUSED)?;',
          '    let text = std::str::from_utf8(&buffer[..length]).map_err(|_| REFUSED)?;\n    let value = text.trim().parse::<u64>().map_err(|_| REFUSED)?;'),
      ), "an oversize length claim must not be clamped into a valid clock reading"),
    R("export-create-obligation-binding", "X6-create-obligation-binding", "export", "a5_execute_create_wrong_obligation", 1599,
      "wrong obligation id must not bind create success", (), (E(LIB_RS,
        '                            && obligation_id == &expected_obligation_id\n',
        '                            && !obligation_id.is_empty()\n'),),
      "create success facts must bind the exact obligation id submitted in the envelope"),
    R("export-create-stale-facts", "X6-create-stale-facts", "export", "a5_execute_create_stale_replay", 1623,
      "stale replayed create facts must not authorize claim", (), (E(LIB_RS,
        '                        i64::from(*generation) == 1\n                            && state == "planned"\n                            && obligation_id == &expected_obligation_id',
        '                        obligation_id == &expected_obligation_id'),),
      "a replayed/stale create acknowledgement must retain planned generation-one facts"),
    R("export-create-status-reason", "X6-create-status-reason", "export", "a5_execute_create_reason_contradiction", 1645,
      "successful status carrying a reason must be contradictory", (), (E(LIB_RS,
        '                && reply.reason().is_none()\n',
        '                && true\n'),),
      "a successful create disposition carrying a reason is contradictory and cannot authorize claim"),
    R("export-legacy-length-consistency", "X6-legacy-length-consistency", "export", "a6_legacy_dispatch_underreported_read", 1443,
      "underreported valid read prefix must not export success", (), (E(LEGACY_RS,
        '        let length = code as usize;\n        if buffer[length..].iter().any(|byte| *byte != 0) {\n            return (Step::Unknown, Vec::new());\n        }\n        (Step::Committed, buffer[..length].to_vec())',
        '        let length = code as usize;\n        (Step::Committed, buffer[..length].to_vec())'),),
      "a shorter reported length must not select a valid prefix while response bytes remain"),
    R("export-clock-length-consistency", "X6-clock-length-consistency", "export", "a6_clock_negative_lanes", 1512,
      "underreported clock prefix must reject length inconsistency", (1503,), (E(LEGACY_RS,
        '    if buffer[length..].iter().any(|byte| *byte != 0) {\n        return Err(REFUSED);\n    }',
        '    if false {\n        return Err(REFUSED);\n    }'),),
      "a shorter reported clock length must not select a valid decimal prefix"),
    R("export-legacy-unknown-recovery", "X6-legacy-unknown-recovery", "export", "a6_legacy_dispatch_unknown_recovery", 1489,
      "readable recovery after unknown claim must stay unknown", (), (E(LEGACY_RS,
        '                return Ok((Step::Unknown, String::from_utf8_lossy(&response).into_owned()));',
        '                return Ok((Step::Committed, String::from_utf8_lossy(&response).into_owned()));'),),
      "a readable recovery observation is evidence, not an upgrade of the lost claim acknowledgement"),
    R("export-legacy-utf8-byte-length", "X6-legacy-utf8-byte-length", "export", "a6_legacy_dispatch_positive", 1400,
      "durable legacy state/generation mismatch", (1396,), (E(NATIVE_PY,
        '            self.transport.callback, encoded_id, len(encoded_id),\n            expected_generation, buffer, len(buffer))',
        '            self.transport.callback, encoded_id, len(external_execution_id),\n            expected_generation, buffer, len(buffer))'),),
      "the exported dispatch must pass the UTF-8 byte length so non-ASCII identities are not truncated"),
    R("lock-conflict-classification", "X5-lock-conflict-classification", "permit", "b13_inflight_lock", 649,
      "B13 contending real callback must classify the in-flight lock", (642,), (E(NATIVE_PY,
        "            if pgcode == \"55P03\":\n                return self._write_typed(op, out, out_cap, \"Conflict\", \"boundary_in_progress\")",
        "            if pgcode == \"55P03\":\n                return self._write_typed(op, out, out_cap, \"Unknown\", \"storage_outcome_unknown\")"),),
      "verified 55P03 rollback/IDLE must keep its exact lock-conflict classification"),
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
    expected = {"permit": PERMIT_ASSERTION_LINES, "native": NATIVE_ASSERTION_LINES, "export": EXPORT_ASSERTION_LINES}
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


def validate_structural_anchors(anchors=STRUCTURAL_ANCHORS, unwitnessed=UNWITNESSED,
                                required_unwitnessed=REQUIRED_UNWITNESSED,
                                required_paths=REQUIRED_STRUCTURAL_ANCHOR_PATHS) -> int:
    if set(unwitnessed) != set(required_unwitnessed):
        raise AuditFailure(
            "unwitnessed inventory mismatch: "
            f"missing={sorted(set(required_unwitnessed) - set(unwitnessed))} extra={sorted(set(unwitnessed) - set(required_unwitnessed))}"
        )
    if set(anchors) != set(unwitnessed):
        raise AuditFailure(
            "structural anchor inventory mismatch: "
            f"missing={sorted(set(unwitnessed) - set(anchors))} extra={sorted(set(anchors) - set(unwitnessed))}"
        )
    if set(required_paths) != set(required_unwitnessed):
        raise AuditFailure("required structural anchor path inventory mismatch")
    checks = 0
    for name, entries in anchors.items():
        if not entries:
            raise AuditFailure(f"{name}: structural claim has no checkable anchors")
        actual_paths = tuple(path_text for path_text, _fragment in entries)
        if actual_paths != required_paths[name]:
            raise AuditFailure(f"{name}: structural anchor path inventory mismatch")
        positions: dict[str, int] = {}
        for path_text, fragment in entries:
            checks += 1
            allowed_gate_paths = {"v29/tests/test_g3_registry.py", "v29/tests/test_g3_sql_role_audit.py"}
            if path_text.startswith("v29/tests/") and path_text not in allowed_gate_paths:
                raise AuditFailure(f"{name}: structural anchor points at non-catalog test code")
            path = ROOT / path_text
            if not path.is_file():
                raise AuditFailure(f"{name}: missing structural anchor path {path_text}")
            text = path.read_text()
            count = text.count(fragment)
            if count != 1:
                raise AuditFailure(f"{name}: structural anchor count {count} in {path_text}")
            position = text.index(fragment)
            if position <= positions.get(path_text, -1):
                raise AuditFailure(f"{name}: structural anchor order mismatch in {path_text}")
            positions[path_text] = position
    return checks


def self_test_structural_anchor_validation() -> int:
    first_key = next(iter(STRUCTURAL_ANCHORS))
    first_entries = STRUCTURAL_ANCHORS[first_key]
    missing_key = {key: value for key, value in STRUCTURAL_ANCHORS.items() if key != first_key}
    synchronized_unwitnessed = {key: value for key, value in UNWITNESSED.items() if key != first_key}
    dropped_anchor = dict(STRUCTURAL_ANCHORS)
    dropped_anchor[first_key] = first_entries[:-1]
    broken = dict(STRUCTURAL_ANCHORS)
    broken[first_key] = ((first_entries[0][0], "structural anchor intentionally absent"),) + first_entries[1:]
    cases = (
        ("missing_key", missing_key, UNWITNESSED, "structural anchor inventory mismatch"),
        ("synchronized_residual_delete", missing_key, synchronized_unwitnessed, "unwitnessed inventory mismatch"),
        ("dropped_anchor", dropped_anchor, UNWITNESSED, "structural anchor path inventory mismatch"),
        ("broken_anchor", broken, UNWITNESSED, "structural anchor count 0"),
    )
    checks = 0
    for name, anchors, unwitnessed, expected in cases:
        checks += 1
        try:
            validate_structural_anchors(anchors, unwitnessed)
        except AuditFailure as exc:
            if expected not in str(exc):
                raise AuditFailure(f"structural anchor self-test {name} rejected for wrong reason: {exc}") from exc
        else:
            raise AuditFailure(f"structural anchor self-test {name} was not rejected")
    return checks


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
    error_class = "CaseFailure" if row.suite == "export" else "AssertionError"
    expected_error = error_class + ": " + str(target_failures[0].get("label"))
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
        cases += self_test_structural_anchor_validation()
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
        structural_anchor_count = validate_structural_anchors()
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
        for suite in ("permit", "native", "export"):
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
        print(f"structural_anchor_count={structural_anchor_count}")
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
