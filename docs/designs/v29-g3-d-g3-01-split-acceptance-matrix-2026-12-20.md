# V29 G3 — D-G3-01 split acceptance matrix (2026-12-20)

## 1. Decision, scope, and falsifiers

Independent acceptance standard against baseline `8c91caf`; **not** a candidate
report or a closure verdict. The split is correct. It splits the deviation, not
the frozen semantics, and grants no new authority. See the
[owner's option A decision](../reviews/v29-g3-deviation-ledger.md#d-g3-01-scope-decision-owner-2026-12-20-trusted-path-custody),
the [root-cause ruling](../reviews/v29-g3-d-g3-01-root-cause-2026-12-20.md), and
[attempt 3 §7](../reviews/v29-g3-d-g3-01-conformance-attempt-3.md#7-review-outcome-rejected-third-attempt).

| Deviation | Claim | What falsifies it |
|---|---|---|
| **D-G3-01a — engineering** | Under the supported ABI and trusted-component contract, the export cannot turn a validated failure, uncertainty, or non-authorizing result into fresh success. The export code and response agree on the validated outcome, and success facts are validated for this operation and invocation. | One valid ABI invocation with a contradictory or stale acknowledgement that produces fresh success, loses a meaningful outcome distinction, supplies an unvalidated fact as success, or enables action on the refused result. A green SQL gate cannot rebut an ABI counterexample. |
| **D-G3-01b — documentation** | The settled policy is **opaque, non-copyable permit custody on the named trusted owner path, with PostgreSQL deciding durable authorization and uniqueness**. The claim, its assumptions, and the explicit non-claims must appear in active documentation. | Any active closure or conformance text that omits the trust premise, credits an unwitnessed property, or extends the guarantee to a caller, authority, deployment, or effect outside option A. The policy decision is already made; the wording still needs verification. |

The named path is `v29_owner_execute` → Rust `PgOwnerLedger` → Python
`PermitAuthorityTransport` → `v29/exec/ledger.py` on the controlled connection
with the scoped writer. `NativeOwnerSession` exercises the same port through a
separate stepwise ABI; session success is not permission to run an action.
The callback, scoped writer, and safe owner path are trusted components. A
committed claim precedes permit issuance; first write binds the original
attempt/ticket/incarnation and the SQL-derived expiry; exact replay observes an
existing boundary and grants no new dispatch. Neither Rust alone nor an
acknowledgement string decides the durable state.

**Separate, still open:** attempt 3 R2/F7 is not resolved by either half. On this
baseline `ledger.py:746–750` calls a millisecond **floor** an upper bound and
`lib.rs:821–884` uses it at the action edge. Either independently establish a
conservative bound, including fractional rounding, sample latency, ownership
and clock-domain/rate assumptions, and equality/first-rejected edge cases, or
explicitly park the lease/action-edge claim with the open finding. The
integer-millisecond SQL expiry predicate is a different claim. Passing this
matrix alone never closes G3.

## 2. Export contract

**Source of truth.** Complete Rust validation first. Select a typed export
outcome (including any validated diagnostic discriminator), then derive both
the body status and ABI code from that same value. Never parse a serialized
body to decide the code. A parsed envelope, a positive callback byte count,
`last_reply`/raw JSON, and a prior call's result are not typed outcomes. Raw
transport can be input to validation or private diagnostics, never an
authoritative export, even if nonempty or well formed. This covers direct
returns, helpers, delegation, cached state, and every exit, not just
`lib.rs:354–364`.

**Facts.** Export a closed, operation-specific projection of the current
validated result. Each emitted field must have a named producer/validator:
schema, type/range, and identity/association checks where it asserts identity
or authority. A wire key list alone validates neither a value nor its
binding. Fully validated transport fields may be projected; do not forward
extras, raw reason text, stale facts, or a permit representation. Keep
existing supported projections (e.g. fresh state, exact reread and replay);
validate them or use an explicit compatible contract decision, not silent
field deletion. On refusal/uncertainty, emit only the validated status,
allowlisted diagnostic reason, and empty success facts. An output delivery
failure reports failure, not a partial success or proof of rollback. A caller
must discard the output on a delivery error even if its buffer held older data.

### Status-bearing native ABI inventory

Baseline source inventory: `v29/exec/native/src/lib.rs` and `ffi.rs`, scanning
`#[no_mangle]` / `extern "C"` and their feature gates. **21 status-bearing
exports** (including length-or-error and value-or-error). Reconcile the
candidate inventory on both feature builds; added status exports are subject
to the same rule.

| Export(s) | Validated authority, status, and code |
|---|---|
| `v29_owner_session_claim` (20) | `Claimed` → `Committed/0`; typed refusal → `Invalid/1`; uncertainty → `Unknown/3`. Match claim facts to the request and issued authority, never expose the permit. |
| `v29_owner_session_boundary` (21) | `Committed/0` only from validated first-write receipt; `Replay/4` only from validated existing receipt; typed conflict → `Conflict/2`, uncertainty → `Unknown/3`. Missing Rust permit is a local conflict before callback. |
| `v29_owner_session_revalidate` (22) | `Valid/0` only from validated revalidation; `Invalid/1` or `Unknown/3` otherwise, subject to typed corruption below. A valid reply alone is not an action permit. |
| `v29_owner_session_settle` (23) | Validated receipt → `Committed/0` or exact `Replay/4`; `StaleOwner/1`, `Conflict/2`, `Unknown/3` otherwise. |
| `v29_owner_session_reconcile` (24) | `Adopted/0` and `Debt/0` are distinct typed results; code zero here means handled, not dispatched, settled, or debt-free. `StaleOwner/1`, `Conflict/2`, `Unknown/3` otherwise. Validate any exported reason and outcome association. |
| `v29_owner_session_reread_record` (25), `v29_owner_session_reread_boundary` (26) | Validated `Some` → `Committed/0` (read success only); `None` → `Missing/0` with empty facts; validated corruption → `Corrupt/3`; unavailable or unvalidated visibility → `Unknown/3`. Preserve exact validated projection, including any returned join to the original record. |
| `v29_owner_execute` | No session status string; return `0` and a `settled/committed` report only after the validated ordered flow and a newly committed settlement. Pre-action refusal, uncertainty or replay → `1`, truthful stage/reason, `action_attempted=false`; uncertain handoff/settlement after the fixture action → `3`, `action_attempted=true`, no settled facts. Output failure → `-1`, no promised rollback. |
| `v29_owner_permit_round_trip`, `v29_owner_permit_round_trip_owned` | Typed claim/boundary results map to refusal `1`, conflict `2`, uncertainty/inconsistency `3`, exact replay `4`; code `0` only denotes a completed validated fresh commit, not a default for a failed required second presentation. Validate the second receipt against the first, not merely equal IDs. The owned wrapper preserves the delegated verdict. No successful boundary-ID output on an overall rejection. |
| `v29_owner_dispatch` | Legacy `Step` → `0/1/2/3` for committed/refused/conflict/unknown. Successful output is the validated legacy state/generation observation, not a session receipt. Unknown claim followed by a successful recovery read stays unknown; any accompanying read observation is not a success acknowledgement. |
| `v29_owner_is_idle`, `v29_owner_clock_ms` | Positive IDLE proof alone maps to `0` (not IDLE/unproven `1`, ABI error `-1` as applicable). Clock returns a representable, validated nonnegative millisecond value or a negative error; never reinterpret an error, truncated/oversize reply, or out-of-range value as a reading. This clock is not the F7 authorization clock proof. |
| `v29_process_admit`, `v29_evidence_append` | Admission result → `0` admitted, `1` refused, with matching validated diagnostic if delivered. Append result → length on successful durable append, `-1/-2/-3` for invalid/duplicate/IO error as applicable; an error is not a durability certificate. No JSON status. |
| `v29_probe_step`, `v29_probe_nested`, `v29_probe_buffer_check`, `v29_probe_txn`, `v29_probe_txn_verdict`, `v29_probe_panic` | Respect the probe protocol's native verdict / defined callback result; negative failures remain failures. In particular recorded `TXN_UNKNOWN` → `UNKNOWN_COMMIT`; a recorded marker or a successful diagnostic operation is not a ledger commit. No owner success body. |

Common typed-session rules: direct malformed input or wrong-thread use under the
supported handle contract yields typed refusal; a missing/short output buffer
yields `-1` rather than nominal success. Preserve distinct validated SQL
corruption diagnostics (`Corrupt/3`) where required by existing lanes (B8 and
shared association, including revalidate/reread). If the frozen trait enum
coarsens such a result, carry an explicit validated, invocation-local
discriminator under that failure class; do not resurrect a raw-body fallback.
Similarly, any reason or additional projection not in the trait result needs a
validated sidecar or equivalent. `Unknown` caused by a rejected apparent
success must stay `Unknown` and cannot be labeled rollback or safe to retry.

Other exported symbols, inventoried but **not** operation-status entries:
`v29_owner_session_create`, `v29_owner_session_free`, `v29_evidence_open`,
`v29_evidence_close`, `v29_probe_create`, `v29_probe_free`,
`v29_probe_thread_id`, `v29_probe_last_error`. These return handles, no value,
an identity, or a diagnostic-copy length. Null/error sentinels and diagnostics
are not operation success. Lifecycle misuse (dangling pointers, double free,
concurrent unsafe aliasing) is outside the ABI premise.

## 3. Acceptance criteria and executable evidence

**Commands** (from repository root, candidate bytes frozen before the measured
runs). Use a freshly built matching dylib, isolated local scratch PostgreSQL
and offline fixture actions; no live providers. Retain stdout/stderr and exit
status. The reviewer runs these on the same source/build identities, not the
implementer's saved outputs. Use separate fresh private logs for each run.

| Key | Command |
|---|---|
| **I** | `rg -n 'no_mangle\|export_name\|extern "C" fn' v29/exec/native/src`. Separately build each mode with `cargo build --manifest-path v29/exec/native/Cargo.toml --release --locked --offline` (repeat with `--features v29_custody`), setting distinct scratch `CARGO_TARGET_DIR` values. Run `nm -gU "$CARGO_TARGET_DIR/release/libv29_exec_native.dylib" | rg ' _v29_'` for each build on macOS. |
| **E** | `.venv/bin/python v29/tests/test_g3_export_contract.py` — **required new candidate harness at this path**, not present at baseline. It may delegate ABI-safe Rust fixtures (e.g. native types for the non-owned round-trip entry). It must call the actual exported symbols and print one result per required case with criterion ID, case ID, symbol/op, expected and actual code/status/reason, projected-field/durable checks and pass/fail; one terminal pass with a nonzero case count, and nonzero exit on any failure/missing case. |
| **P** | `.venv/bin/python v29/tests/test_g3_permit_authority.py` and `.venv/bin/python v29/tests/test_g3_native_owner.py`. For independent lanes use `G3_WITNESS_LANE=<lane> G3_WITNESS_LOG=<fresh-private-jsonl>` before the chosen command. Use full suites too. |
| **M** | `G3_AUDIT_PYTHON="$PWD/.venv/bin/python" .venv/bin/python v29/tests/check_g3_d_g3_01_mutations.py` (full; neither `--only` nor `--skip-mutants`). Candidate extends the existing registry as needed. |
| **G** | `.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full` (no frozen checks skipped). |
| **D** | `git diff 8c91caf -- docs v29`; separately enumerate new/untracked closure material with `git ls-files --others --exclude-standard -- docs v29`. Discover claim sites with `rg -ni 'D-G3-01\|custody\|exactly.once\|conservative.*clock\|boundary_in_progress' docs/reviews docs/designs v29/README.md v29/exec/g3_contract_v1.json`. Read full sections from the candidate, including the ledger, active conformance matrix and candidate report, not only matches. |

The twelve rows below are individually falsifiable. **I** and **D** supply
structural/textual evidence only. **E**, **P**, **M**, and **G** do not prove
all inputs, failure schedules, or deployments. For branches not exercised by
a legitimate witness, accept an explicit reviewer-checked provenance/control
flow argument as weaker evidence only; an unwitnessed **required** behavioral
case leaves its row open. Source inspection complements, not substitutes for,
the required ABI witnesses.

| ID | Acceptance criterion | Command and failure discriminator |
|---|---|---|
| **A0** | Complete symbol-to-authority and field provenance accounting. | **I**, plus reviewer trace through `lib.rs`, `ffi.rs`, `pg_owner_ledger.rs`, `pg_ledger.rs`, and the Python consumer in `native.py`. Candidate supplies status/code/body and validator map for each covered symbol. Fail on an unclassified symbol, omitted feature build, unvalidated projection field, or path selecting outcome from transport/cache/output text. Inventory/trace is structural, not behavioral proof. |
| **A1** | Reproduce R1 at the ABI. | **E A1**: matched claim and good boundary control. In a fresh valid session replace **only** the boundary ACK expiry with a different valid decimal expiry, retaining a syntactically valid `Committed` envelope and otherwise matching receipt. Require actual `3/Unknown/boundary_response_unvalidated`, no success facts or receipt ID. Use a real committed scratch boundary for the ACK-only fault and independently reread the original unchanged receipt; prove no second first-write request after the failure. This distinguishes uncertain acknowledgement from rollback and exercises Rust semantic validation rather than the wire parser. |
| **A2** | No session operation can publish rejected success. | **E A2**: one good control and one envelope-valid semantic counterexample **per op 20–26**, independently reached: wrong claim identity/ticket, wrong boundary receipt binding (A1 may be referenced), invalid typed revalidate limit, wrong settle outcome digest, invalid reconcile success projection (e.g. impossible outbound fact/association), wrong record identity/ticket on reread, wrong boundary identity/record association on reread. Require exact typed failure and non-success code, no success fields; on reconcile, if a field is explicitly outside the supported projection it must be proven absent and a separate invalid authorized projection case must fail. Also check wrong schema/op, negative/oversize callback length, and malformed body through the common parser, with live exports rather than a parser-only test. |
| **A3** | Typed successes and non-authorizing distinctions survive export, with exact field values. | **E A3** + **P**: positive controls for every typed op; exact `Replay/4` on boundary and settle, `Debt/0` distinct from `Adopted/0`, both `Missing/0` without facts distinct from present, and `Corrupt/3` distinct from missing/visibility failure. Validate exact projections against independent scratch observations (`b10_dispatched_reread`, `b16_missing_reread`, existing settle/reconcile lanes). For otherwise valid success plus extra/unvalidated fields or reason, require rejection or an unchanged closed validated projection; merely rewriting status while copying raw facts fails. |
| **A4** | Output delivery and invocation locality cannot upgrade results. | **E A4**: reuse a live session after a good response, then invoke a local rejection and a callback failure in separate lanes; inspect native code and raw bytes using initialized buffers, not just a Python exception. Test sufficient versus too-short/null output for JSON emitters (and complete-versus-truncated reports on bounded text exports). Require documented delivery failure, no partial success, no stale facts as current facts, and no inference about durable rollback. Existing caller wrappers must not expose a negative delivery code with a stale success as the current verdict. |
| **A5** | Alternative owner exports do not bypass the contract. | **E A5** + **P**: direct `execute` good control reaches settled with one fixture evidence item and matching durable rows. Rejected boundary ACK, replay and mismatched reread stop at their proper pre-action stages with no file/action evidence or later action-only callbacks; a post-action outcome/settle uncertainty gives code 3 without settled facts and without an automatic rerun. For **both** round-trip symbols exercise a legitimate exact replay and a valid first result followed by a rejected/contradictory second presentation; fail on return 0/4 or successful output on the latter. A session-export failure alone is not evidence that `execute` dispatched. |
| **A6** | Legacy and utility status returns have no parallel failure-to-success path. | **E A6** plus the applicable gates via **G**: named success/negative controls for each non-session symbol in the last four inventory rows (excluding anything already exercised by A5). Include unknown dispatch even after readable recovery, refusal/non-IDLE, malformed/out-of-range clock observation, admission refusal, duplicate/failed append, probe negative callback, nested refusal, bad buffer length, contained panic, and txn verdict after a recorded unknown. `probe_txn` success means only recording the marker; test that distinction. Fail if a signal is reported as success or a misleading body is returned. |
| **A7** | The underlying trusted path still delegates durable authority and uniqueness to PostgreSQL. | **P** plus **G**: require named, paired control/negative results for real claim then boundary in distinct transactions; `CLAIMED → DISPATCHED`; competing claims/physical attempts; wrong state, ticket, stale/original fence and expiry derived from stored claim/policy; role enforcement, transaction/IDLE checks; lost claim ACK does not remint and lost boundary ACK yields only exact read-only replay. Include pre-commit lock classification independently via `b13_inflight_lock`: verified rollback/IDLE plus exact `Conflict/boundary_in_progress`, contrasted with uncertain/other failure and no second durable boundary. Fail on contradictory durable state, merely observing requests/return codes without authoritative rereads, or silently skipping a listed case. This is bounded real-SQL evidence, not proof against a privileged writer. |
| **A8** | Tests detect the intended failure, and frozen semantics still pass. | **M**, **G**: exit 0, one positive full-audit terminal, all required mutations killed at their named behavioral assertions, and `g3_regression=pass through=G3-S8`, including frozen G1/G2. Require one trace per new semantic family: raw ACK winning after typed rejection (R1, and at least one non-boundary/shared-emitter witness); valid-status-only rewrite retaining invalid facts; replay/missing/debt conflation (each distinct); failed second presentation upgraded to success; and isolated lock-conflict mapping loss. The reviewer independently selects and replays the R1 mutation and at least one non-R1 mutation. Baseline case/mutant counts are not pass thresholds. |
| **B1** | Current wording matches the owner decision and names the trust path. | **D**: compare full active claim text to the ledger decision and §1. Fail on unnamed trusted components, custody described as a process authority boundary, omitted PostgreSQL decision role, or implied closure of A/G3. Source/type inspection can corroborate what “opaque, non-copyable” means in safe Rust; no behavioral test can prove a documentation claim is correctly scoped. |
| **B2** | Active documentation explicitly includes every non-claim in §4. | **D**: reviewer marks each numbered non-claim against exact document path/section and checks for contradictions elsewhere in active wording. A keyword match or blanket disclaimer is not evidence of coverage. Historical rejected reports stay intact and identifiable as history; no need to rewrite them. |
| **B3** | The limits and unresolved evidence are adjudicated independently, not converted into closure. | **D**, matched to the **E/P/M/G** output: every credited claim has a named witness or is identified as structural only; every residual row has a disposition and consequence. Fail if R2/F7 is silently declared solved, a surviving/unrun witness is treated as green, or an impossibility claim lacks an independently checked counter-argument. If parking F7, name the finding and explicitly carry the cost: no conservative action-edge lease claim and no G3 closure here. This is adjudication of evidence, not a new behavioral test. |

## 4. Required D-G3-01b non-claims

1. **No same-process attack resistance.** Not a sandbox, authority boundary, or
   isolation guarantee against arbitrary code controlling the process, its
   memory, callbacks, writer, or runtime. That would need a separate isolation
   boundary.
2. **No hostile native caller or unsafe-ABI guarantee.** Valid, live,
   properly sized and thread-confined objects are caller preconditions. No
   protection against arbitrary pointers, aliasing, reentrancy beyond the
   tested protocol, or deliberate misuse of authority-bearing hooks. Rust
   privacy and thread-local guards do not establish process-wide authority.
3. **No exactly-once external IO, or exactly-once permit use.** At most one
   durable boundary for the tested attempt and exact read-only replay are
   distinct from exactly one delivery/effect, consumption by every holder, or
   a guarantee against dropping a permit. `Unknown` is not proof of rollback,
   no effect, or safe automatic retry; neither `Replay` nor `Missing` gives
   fresh dispatch authority.
4. **No live-provider or broader production-deployment proof.** The action
   witness is the offline deterministic fixture through the named FFI and
   controlled transport, not a live provider, a rewired external production
   caller, or evidence for other adapters, processes, or deployments.
5. **No global mint/identity guarantee across threads, restarts or hosts.**
   Local issuance/consumption checks and the demonstrated cross-thread SQL
   competition do not demonstrate cross-process or cross-host races, global
   permit-ID uniqueness, or restart-safe minting. Durable SQL identity and
   uniqueness under supported transactions are not the scope of local
   identifiers.
6. **No privileged SQL-writer resistance.** The role/grant and SQL predicates
   describe the scoped path, not protection against a privileged writer, a
   bypassed callback, direct tampering, or untested role combinations.
7. **No independent lease provenance or universal clock guarantee.** The
   private entry's supplied lease is not a separately authenticated lease
   admission result. Integer SQL expiry checks and a bounded fixture check do
   not establish conservative action-edge clock arithmetic or cross-host
   clock assumptions. Record the R2/F7 disposition explicitly.
8. **No exhaustive fault or mutation coverage.** State which fields, timing
   windows, roles, and residual behaviors are untested or supported only by
   weaker evidence, including surviving/unrun mutants. Repeated final-tree
   runs demonstrate repeatability, not independent evidence, staged snapshots
   or a census of all faults. In particular 35/35 meant 35 registered mutants,
   not coverage of the original export defect.
9. **No inference of frozen-semantics changes, G3 closure or G4+ readiness.**
   The scope decision does not relax V25 semantics or settle unrelated
   conformance findings; future gates and operational guarantees need their
   own evidence.

## 5. Three disqualifying moves

1. **Count a mutant killed for the wrong reason.** Reject compile errors,
   fixture/setup failures, unrelated exceptions, timeouts, wrong imported
   module/dylib, and an earlier failing assertion as kills. Require a passing
   pristine lane, unchanged passing prefix/controls, evidence the changed
   branch was reached, then the named semantic failure. Mutate production
   behavior in disposable copies, not assertions or fixtures.
2. **Call a missing witness structural without ruling out a narrow witness.**
   For each proposed exemption, test or rebut a concrete local perturbation
   and an observable isolated lane. For example, `native.py:636–640` maps
   the verified pre-commit `55P03` branch to `boundary_in_progress`:
   changing only that classification while preserving verified rollback can
   target the exact B13 assertion. “Not registered,” “would take work,” or
   “the whole path has several guards” is not an impossibility argument.
3. **Move the goalposts to fit the implementation.** Do not narrow the
   export inventory to the original line, weaken frozen assertions, conflate
   replay/debt/missing with fresh success, silently discard facts callers
   rely on, or restate trusted-path custody as a stronger authority claim.
   Changes to this standard require separate independent adjudication, not
   candidate-authored exclusions.

## 6. Reviewer rubric

1. Record the candidate source revision and hashes of relevant source, test
   and registry bytes, feature/build identity and loaded dylib, local driver
   and scratch profile, command/exit and output location. Agree the expected
   results from this matrix **before** examining candidate outputs. Use the
   independent reviewer, not the implementer, to adjudicate limits.
2. Mark each ID **PASS**, **FAIL**, **NOT RUN**, or **WEAKER** with the command
   and output row or textual/structural evidence, expected vs actual, and
   the exact path/section for each manual decision. Use **PASS** for the
   expressly textual/structural checks only when their own evidence suffices;
   never award behavioral credit from grep, manifests, case totals, or a
   compile-only run. For pre-existing unwitnessed claims, preserve the
   unresolved entries and identify which matrix row, if any, they prevent
   from passing. Apply §5 to all kills and exemptions.
3. **Accept A only if A0–A8 pass; accept the wording of B only if B1–B3
   pass.** A required behavioral row marked WEAKER, NOT RUN or FAIL keeps A
   open; one contradiction keeps B's wording unaccepted even if all tests
   pass. Report separate verdicts and remaining obligations, including
   F7/R2, without inferring G3 closure. No rescore from historical counts or
   from a self-authored limits section.
