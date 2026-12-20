# D-G3-01a conformance report, attempt 4 (engineering remediation)

**Status: evidence candidate only — not closure-ready by assertion of the author.**
D-G3-01a remains open unless the separate reviewer accepts this evidence. This is a new
report; the rejected attempt-3 report is preserved unchanged.

## 1. Frozen candidate identity

The candidate is commit `b4071aa` (branch main), produced by the implementing agent in
`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-agent-151ecf3d-agent` and
integrated into the main checkout by the orchestrator. The digests below were re-verified
against the committed files. The local `.venv` entry was an ignored symlink to
`/Users/wxl/Projects/pg-agent/.venv` so the matrix commands could run from the worktree.

| file | sha256 |
|---|---|
| `v29/exec/native.py` | `ec938d5f6d53f909c359d2d124fb4b011e024016fa704285ecf8c42189b90d03` |
| `v29/exec/native/src/lib.rs` | `1b9940b64f6421de8808c032a6671522995baf6b4e78db397a4ed9bccde9e50f` |
| `v29/exec/native/src/pg_ledger.rs` | `b1584f40e85cd2079b6529cbc2a441ea8f6d39badac4479e2a83e3a36dd86361` |
| `v29/exec/native/src/pg_owner_ledger.rs` | `e34bfd65de5781ccf8196872d2dd2dd4384e0bc0008dadb7dd1af4b2c6d1f94e` |
| `v29/exec/native/tests/export_abi.rs` | `58f41fcef6de8bd1d94647bbab630a7f2c20faf2ba4025623cef6a279a25d101` |
| `v29/tests/test_g3_export_contract.py` | `0a90e10586f6f1eb074580c306ce1cc1e5dbc2fa7de0d234c4847c0545cb4014` |
| `v29/tests/check_g3_d_g3_01_mutations.py` | `00a8931fafa88527140a3ad0ea73d3a4c66fef7b75daac956744d44ad7584657` |
| `v29/exec/native/target/release/libv29_exec_native.dylib` | `e536f7933bfaf559b04345db09cbccf0cacf8371ee508b0ea596b22506845091` |

Fresh private evidence is in `/tmp/g3-dg301a-final-evidence/`:

- `export-contract.stdout`, `.stderr`, `.exit`, and `export-contract.jsonl`;
- `mutation-audit.stdout`, `.stderr`, `.exit`;
- `regression.stdout`, `.stderr`, `.exit`;
- `nm-v29-exports.txt`;
- `i-build-no-feature.*`, `i-build-custody.*`, `nm-no-feature.txt`, and
  `nm-custody.txt` for the structural export inventory.

The export stderr contains only the deliberate `a6_probe_contained_panic` panic text;
that lane passed and the process survived the contained panic.

## 2. Acceptance-command results on the frozen bytes

### E — export contract

Command:

```bash
.venv/bin/python v29/tests/test_g3_export_contract.py
```

Exit 0. Terminal line, verbatim:

```text
[passed] v29 g3 export contract; cases=62; stage=G3-S6
```

The witness log contains 182 assertion events and no failing assertion. The manifest has
62 rows. Its expanded symbol column covers 21 status-bearing exports in the custody
build; multi-export lanes use `+` and every component is an actual `nm` export. The
remaining 8 of the 29 exported `v29` symbols are lifecycle/introspection exports
(`v29_evidence_open`, `v29_evidence_close`, `v29_owner_session_create`,
`v29_owner_session_free`, `v29_probe_create`, `v29_probe_free`, `v29_probe_last_error`,
`v29_probe_thread_id`).

Structural inventory builds were run in distinct scratch target directories, both with
`cargo build --manifest-path v29/exec/native/Cargo.toml --release --locked --offline`:
the no-feature build exited 0 and exported 17 `v29` symbols; the `--features v29_custody`
build exited 0 and exported 29. The 12 feature-dependent absent symbols are exactly the
owner session/execute/round-trip family (`v29_owner_execute`, the two round-trip entries,
and the nine session lifecycle/operation entries). Scratch-build dylib digests are
`15a12e3fd46073e4e426126071228205bbeb7172bd17722e4a633a07b0cb7511` (no feature) and
`85330c266313fdf96d53f8fc4a1cb148863436a37ce6420f5d38921506bfb0f6` (custody); the
harness-loaded target-directory custody dylib digest is separately recorded in §1.

### M — mutation audit

Command run with the same pinned interpreter (the audit default is exactly
`/Users/wxl/Projects/pg-agent/.venv/bin/python`):

```bash
.venv/bin/python v29/tests/check_g3_d_g3_01_mutations.py
```

Exit 0. Terminal lines, verbatim:

```text
classification permit structural=0 behavioral=30 uncredited_or_setup=93 total=123
classification native structural=5 behavioral=6 uncredited_or_setup=18 total=29
classification export structural=0 behavioral=20 uncredited_or_setup=162 total=182
unwitnessed_count=10
f10_rules=frozen_bytes_required witness_trace_required explicit_limits_required weaker_witness_open rejected_report_immutable
[passed] v29 g3 d-g3-01 mutation audit; cases=126; mutants=56/56; unwitnessed=10
```

All 56 mutation rows have `verdict=KILLED`; there is no survivor, `NOT_REACHED`,
`MASKED`, invalid-witness, or provenance failure. The full regression independently ran
this audit again inside G3-S6 and passed.

### G — full regression

Command:

```bash
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full
```

Exit 0. Terminal lines, verbatim:

```text
g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true
g3_aggregate=pass commands=15 validate_g0=pass doctor=pass contracts=pass seam=pass session_g1=pass session_g1r=pass v25_port=pass evidence_store=pass artifact_paths=pass g1_vector_runner=pass accept_default=pass accept_g2=pass g2_registry=pass g2_advance=pass g2_install=pass
g3_regression=pass through=G3-S8 gates=23 cases=881
```

The frozen G1 execution digest remains
`f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`.

## 3. Per-finding remediation

### Finding 1 — legacy dispatch turned arbitrary positive bytes into an exported commit

Review acceptance text, verbatim:

> validate the complete response per legacy operation (exact
> operation/schema, closed state enum, decimal generation, request association) and only
> then map the validated outcome to the ABI return code — the same rule the session path now
> follows.

Files changed:

- `v29/exec/native/src/pg_ledger.rs`
- `v29/exec/native.py`
- `v29/exec/native/src/lib.rs`
- `v29/tests/test_g3_export_contract.py`
- `v29/tests/check_g3_d_g3_01_mutations.py`

Production change:

- Added the versioned wire schema `v29-exec-legacy-ledger/v1` and a closed legacy-state
  enum.
- Positive state replies are fixed-order tagged text with exact schema, decimal op,
  hex execution identity, closed state, and nonzero canonical decimal generation.
- Create, claim, read, reconcile, and append replies are parsed per operation. Exact
  operation, schema, execution identity, state/generation, and append evidence-ref
  association are checked before any ABI success projection.
- A non-negative callback value is only a byte count. Zero length, over-capacity length,
  and nonzero bytes beyond the reported length are uncertainty; byte count alone never
  implies success.
- Python emits strict replies from actual SQL `RETURNING`/read state and returns the
  real written byte length. Non-ASCII execution identities now pass the UTF-8 **byte**
  length, not character count. Unit-separator identities are refused before any SQL
  callback so request framing cannot truncate an identity.
- A post-write acknowledgement-delivery failure for a mutating SQL operation is
  uncertainty, not a definite refusal.
- Dispatch failure clears the bounded output buffer; initialized stale success text is
  not left behind as a current result.

Executable ABI witnesses that would fail without the fix include:

- `a6_legacy_dispatch_positive` — SQL-backed control proves valid create/claim/read reaches
  durable `executing:2` and export `0/executing:2` for a non-ASCII identity.
- `a6_legacy_dispatch_fabricated_create` — `not-a-created-obligation` returns `3`, empty
  body, and stops before claim.
- `a6_legacy_dispatch_fabricated_claim` — `not-a-claim-acknowledgement` remains unknown;
  a valid reconcile observation may be exported as information but does not upgrade the claim.
- `a6_legacy_dispatch_fabricated_read` — the original review probe class,
  `not-a-state-or-generation`, no longer exports code `0`.
- `a6_legacy_dispatch_wrong_identity` and `a6_legacy_dispatch_wrong_generation` —
  otherwise-valid replies with the wrong association/generation are rejected.
- `a6_legacy_dispatch_parser_predicates` — otherwise-valid replies with wrong schema,
  wrong op, out-of-enum state, or noncanonical generation are rejected.
- `a6_legacy_dispatch_underreported_read` — a shorter reported length cannot select a
  valid prefix while nonzero response bytes remain.
- `a6_legacy_dispatch_unknown_recovery` — recovery after an unknown claim stays `3`.
- `a6_legacy_dispatch_delimiter_refusal` — no ledger callback or SQL write occurs for a
  delimiter-containing identity.

Killed production mutants:

- `export-legacy-create-validation`
- `export-legacy-claim-validation`
- `export-legacy-read-validation`
- `export-legacy-request-association`
- `export-legacy-generation-validation`
- `export-legacy-length-consistency`
- `export-legacy-unknown-recovery`
- `export-legacy-utf8-byte-length`

### Finding 2 — legacy clock silently truncated an oversize reply into a valid reading

Relevant matrix acceptance row, verbatim:

> | **A6** | Legacy and utility status returns have no parallel failure-to-success path. | **E A6** plus the applicable gates via **G**: named success/negative controls for each non-session symbol in the last four inventory rows (excluding anything already exercised by A5). Include unknown dispatch even after readable recovery, refusal/non-IDLE, malformed/out-of-range clock observation, admission refusal, duplicate/failed append, probe negative callback, nested refusal, bad buffer length, contained panic, and txn verdict after a recorded unknown. `probe_txn` success means only recording the marker; test that distinction. Fail if a signal is reported as success or a misleading body is returned. |

Files changed:

- `v29/exec/native/src/pg_ledger.rs`
- `v29/tests/test_g3_export_contract.py`
- `v29/tests/check_g3_d_g3_01_mutations.py`

Production change:

- Zero/negative reported lengths, lengths over the 32-byte buffer, trailing nonzero
  bytes beyond the reported length, non-UTF8 bytes, noncanonical decimal text, zero, and
  values above `i64::MAX` reject before a timestamp is exported.
- There is no `.min(buffer.len())` truncation path.

Executable witnesses:

- `a6_clock_positive` — the real SQL transport clock returns a positive complete decimal.
- `a6_clock_negative_lanes` — control `12345` succeeds; a 33-byte report over a 32-byte
  buffer, malformed decimal, `2**63`, textual zero, and an underreported `12345x` prefix
  all reject.

Killed production mutants:

- `export-legacy-clock-oversize`
- `export-clock-length-consistency`

Scope note: `export-legacy-clock-oversize` reproduces the original compound acceptance
path by restoring both clamping and permissive trim parsing. It is an end-to-end witness
against the reviewed vulnerability, not an isolated proof of only the length branch;
because a canonical 32-digit `u64` decimal is already out of range, the harness cannot
isolate oversize-length acceptance from permissive trailing-byte parsing without changing
the production representation or buffer size.

### Finding 3 — `v29_owner_execute` did not bind create success facts to the requested obligation

Relevant matrix acceptance row, verbatim:

> | **A5** | Alternative owner exports do not bypass the contract. | **E A5** + **P**: direct `execute` good control reaches settled with one fixture evidence item and matching durable rows. Rejected boundary ACK, replay and mismatched reread stop at their proper pre-action stages with no file/action evidence or later action-only callbacks; a post-action outcome/settle uncertainty gives code 3 without settled facts and without an automatic rerun. For **both** round-trip symbols exercise a legitimate exact replay and a valid first result followed by a rejected/contradictory second presentation; fail on return 0/4 or successful output on the latter. A session-export failure alone is not evidence that `execute` dispatched. |

Files changed:

- `v29/exec/native/src/lib.rs`
- `v29/exec/native/src/pg_owner_ledger.rs`
- `v29/tests/test_g3_export_contract.py`
- `v29/tests/check_g3_d_g3_01_mutations.py`

Production change:

- The caller-supplied create envelope must have the exact six-field envelope shape,
  schema `v29-exec-seam/v1`, method `create`, integer version 1, nonempty
  principal/request key, and exact nine-key payload.
- Payload `external_execution_id` must equal the execution record id; the exact expected
  `obligation_id` is captured before submission.
- A create reply, whether `Committed` or `Replay`, must carry no reason and exactly three
  facts: generation integer 1, state `planned`, and the exact expected obligation id.
- Otherwise execution fails before claim/action with stage `create_obligation` and reason
  `obligation_create_not_committed`.

Executable witnesses:

- `a5_execute_positive` — valid execute reaches `0/settled/committed`, exactly one fixture
  file, and durable `state=SETTLED generation=6`.
- `a5_execute_create_contradiction` — a contradictory create response stops before claim.
- `a5_execute_create_wrong_obligation` — valid-looking create facts for a foreign
  obligation do not authorize claim or action.
- `a5_execute_create_stale_replay` — replay status with stale generation/state facts does
  not authorize claim or action.
- `a5_execute_create_reason_contradiction` — successful status carrying a reason is
  contradictory and stops before claim/action.

Killed production mutants:

- `export-create-obligation-binding`
- `export-create-stale-facts`
- `export-create-status-reason`

### Finding 4 — required A6 negative lanes and non-owned round-trip evidence were absent

Files changed:

- `v29/tests/test_g3_export_contract.py`
- `v29/exec/native/tests/export_abi.rs`

The export harness now has these named lanes, all passing in the fresh run:

- Common parser: `a2_common_parser_wrong_op`, `a2_common_parser_negative_length`,
  `a2_common_parser_oversize_length` (plus the pre-existing wrong-schema and wire-garbage
  controls).
- Execute negative stages: create contradiction/wrong obligation/stale replay/reason,
  boundary expiry, unproven boundary replay, reread mismatch, and outcome-handoff
  uncertainty.
- Round trips: owned positive exact replay, altered second, negative second, conflict
  second; non-owned positive exact replay and rejected second presentations.
- Legacy dispatch and clock lanes enumerated above.
- Utility/probe lanes: process admission refusals, idle versus transaction-open,
  duplicate and failed evidence append without overwrite, probe negative callback,
  nested refusal and guard release, contained panic and survival, explicit bad buffer
  length (`64` control versus `65` mismatch), and transaction verdict after a recorded
  unknown.

Non-owned round-trip evidence is implemented in `v29/exec/native/tests/export_abi.rs`.
The five Rust fixture cases pass:

1. exact replay exports code `4` with the boundary id;
2. altered replay exports `3` with no id;
3. malformed second response exports `3` with no id;
4. typed conflict exports `2` with no id;
5. fresh second mint exports `3` with no id.

This fixture invokes the same compiled `v29_owner_permit_round_trip` implementation and
toolchain because the non-owned entry takes native Rust `ExecutionRecord`/`CurrentAuth`
values that a Python/C caller cannot construct. It is ABI-delegated structural evidence,
not independent SQL-backed evidence for the owned entry; see §5.

## 4. Mutation census and unwitnessed rows

The registry grew from **43 behavior rows at base head `b1995d3`** to **56 rows**.
The export harness grew from 34 manifest rows at that base to 62. The 13 new export
mutation rows credited in this remediation are:

- `export-legacy-create-validation`
- `export-legacy-claim-validation`
- `export-legacy-read-validation`
- `export-legacy-request-association`
- `export-legacy-generation-validation`
- `export-legacy-clock-oversize`
- `export-create-obligation-binding`
- `export-create-stale-facts`
- `export-create-status-reason`
- `export-legacy-length-consistency`
- `export-clock-length-consistency`
- `export-legacy-unknown-recovery`
- `export-legacy-utf8-byte-length`

Final result: **56/56 killed**. The export suite classification is
`behavioral=20 uncredited_or_setup=162 total=182`; uncredited/setup assertions are not
counted as mutation witnesses.

There are **no new unwitnessed rows** introduced by this remediation. The audit still
carries these 10 pre-existing unwitnessed rows, with the reasons printed by the run:

| row | reason |
|---|---|
| `B10-exact-reread-projection` | a concrete projection perturbation was rejected as non-isolated because the shared production projection expression would fail an earlier reread control rather than uniquely witness B10 |
| `B11-post-claim-ack-no-remint` | duplicate-key perturbation is already credited in B2/B4 and would not isolate ACK-loss reminting from ordinary duplicate-claim prevention |
| `B16-missing-reread-typing` | the perturbation would span two near-identical reread branches or shared status mapping and is broader than the single missing-shape behavior |
| `B5-rust-missing-permit-custody` | removing the permit check cannot compile without fabricating an opaque permit; the lower-layer bypass is instead witnessed by `sql-claimed-guard` |
| `known-not-sent-positive-settlement` | missing-proof negative retained, but the positive seeded-proof lane has no independent production mutant |
| `owner-boundary-ack-no-action` | continuing after Unknown cannot be narrowly mutated without redesigning Rust control flow |
| `owner-obligation-cas` | bypassing both SQL CAS checks is a multi-site semantic rewrite |
| `owner-repeat-intent-no-action` | exact stage/no-action split has no narrow targeted mutant |
| `owner-unprivileged-role` | weakening database grants is outside the production mutation model |
| `settle-ack-exact-replay` | the shared emitter mutation would not distinguish ACK-loss recovery from ordinary replay preservation |

## 5. What this evidence does not prove

This section is part of the evidence claim, not boilerplate:

1. **Not closure or reviewer acceptance.** The separate reviewer must judge whether the
   matrix is satisfied.
2. **R2/F7 remains parked.** No conservative action-edge clock-floor claim is made here,
   and G3 closure is not claimed.
3. **No live provider or production deployment proof.** Evidence uses local scratch
   PostgreSQL, deterministic fixtures, and offline actions only.
4. **No exactly-once external IO or exactly-once permit-use proof.** At-most-one durable
   boundary and exact replay are distinct from exactly one effect in the world.
5. **No hostile native caller or same-process attack resistance.** Valid pointers,
   lengths, UTF-8, object lifetimes, and protocol use remain caller preconditions except
   where explicitly validated defensively.
6. **No privileged SQL-writer, cross-process, cross-host, or restart-global proof.** The
   SQL evidence is bounded real scratch SQL under the supported role/transaction setup.
7. **The non-owned round-trip fixture is same-source ABI-delegated evidence.** It is not
   an independent SQL-backed owner-session lane and not a C caller constructing opaque
   native structs.
8. **Parser-predicate mutation granularity is weaker than the harness granularity.** Wrong
   schema/op/state/noncanonical-generation lanes are executable negatives, but the audit
   does not credit one separate production mutant for every individual parser predicate.
9. **The clock oversize mutant is deliberately compound** for the representation reason
   stated in finding 2; it witnesses the reviewed end-to-end vulnerability, not an isolated
   length-only branch.
10. **Acknowledgement-capacity handling is improved but not separately mutation-credited.**
    A mutating SQL operation whose acknowledgement cannot be delivered is now uncertainty
    rather than definite refusal, but there is no dedicated long-identity mutant.
11. **Mutation testing is schedule/input incomplete.** 56/56 killed narrow mutants does
    not prove all malformed inputs, interleavings, callback implementations, or fault
    windows.
12. **The audit's uncredited/setup assertions are not behavioral proof.** Only named
    killed rows are credited.

## 6. Reviewer attack points

1. Check whether the strict legacy wire schema is an acceptable supported ABI contract or
   an unjustified narrowing; if legitimate callers emit another format, this candidate is
   incomplete rather than wrong.
2. Replay the original probes: fabricated dispatch bytes must not return `0`; a 33-byte
   clock report must not return `12345`; a foreign-obligation create must not reach claim.
3. Independently rerun one R1 mutation and one non-R1 export mutation, as A8 requires.
4. Inspect whether any manifest lane labels or `+` multi-symbol rows obscure exact export
   accounting.
5. Treat every §5 limit as potentially understated; do not convert a green aggregate into
   closure.
