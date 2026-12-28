# V29 G6-4 revision-2 final review (independent, 2026-12-28)

**Reviewer:** independent reviewer. I did not author the revision-2 code, tests, contract/plan edits, vectors, or documentation. This file is my only write: I did not modify any other file, commit, or push. The revision-1 review `docs/reviews/v29-g6-final-review.md` (sha256 `0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`, REJECT) is unchanged and remains the revision-1 historical verdict.

**Candidate:** base HEAD `ba2ec45265ff5ba02bbc384ad295f6ce9432ed13` plus the uncommitted revision-2 worktree: 15 tracked modifications and the new `v29/wasm/vectors/probes.json`. The candidate is:

- contract `docs/designs/v29-g6-guest-contract-2026-12-28.md` (§4.6.1)
- plan `docs/plans/v29-g6-deep-plan-2026-12-28.md` (§7.2/§7.3 pointers, §11)
- vectors `v29/wasm/vectors/probes.json`, `manifest.json`, `build.py`, `README.md`
- formal trees `v29/wasm/languages/c17/src/guest.c`, `rust/src/lib.rs`, `moonbit/harness/guest/impl/impl.mbt`
- gates `v29/tests/test_multilang.py`, `test_multilang_live.py`, `test_harness_lifecycle.py`
- control/doc `v29/migrations.py`, `docs/reviews/v29-g6-conformance-matrix.md`, `docs/reviews/v29-g6-deviation-ledger.md`, `v29/README.md`

`git diff --check` exits 0. `git status --short` also shows unrelated untracked files (`.egm/`, research plans, the revision-1 review, a H5 draft) that are not part of this candidate.

**Verdict: ACCEPT.** I accept the revision-2 candidate for G6-4 and, under the recorded B scope, for G6-S1. `G6LiveMatrix_PASS(C17, Rust, MoonBit)` and `G6GuestDispositionMatrix_PASS` are now satisfied by formal-tree evidence, not by fixture substitution or predicate waiver. This acceptance is conditional on the mechanical documentation update in §12: the matrix, ledger and README still describe the candidate as `CANDIDATE-R2` with 15 PASS / 2 PENDING and must be updated to G6-4 PASS / G6-S1 PASS (B) / 17-of-17 with this review's hash. No required machine evidence is missing.

---

## 1. Reconciliation with the revision-1 REJECT

The revision-1 review rejected the previous candidate on one structural blocking gap, one blocking test-assertion gap, and a bookkeeping error. Revision 2 addresses them as follows; the old review is not rewritten.

| Revision-1 finding | Revision-2 resolution | Independent status |
|---|---|---|
| **Gap 1 (blocking):** no formal-tree live `unknown`, no formal-tree-own trap/denied ABI; §7.2 says the R2 fixture lane is not a substitute; frozen §4.6 had no deterministic trigger | G6-1 was reopened. Contract §4.6.1 defines test-only `g6.unknown` / `g6.trap` / `g6.denied`; plan §11 defines ownership, the required inventory, `G6GuestDispositionMatrix_PASS`, and the R2 requalification; `probes.json` locks the three cases; all three formal trees implement them; the live gate exercises them through `RuntimeWorker`/T1/T2/G5/`g5h` | **Closed.** Verified live on all three formal trees; not fixture coverage. |
| **Gap 2:** `invalid_input` / `unsupported_operation` live cases did not assert `settlement=withheld` / `driver_decision=continue` | Both assertions added in `_failure_run` and the new `_refused_run` | **Closed.** Verified in the test source and by the passing live gate. |
| **Gap 3:** bookkeeping counted the disposition matrix as PASS "within range"; 15/17 was unsupported | Matrix/ledger now record 14 PASS / 3 NOT MET for revision 1 and 15 PASS / 2 PENDING for revision 2, with `G6LiveMatrix_PASS`/`G6GuestDispositionMatrix_PASS` PASS only after the formal probes exist | **Closed for revision 1.** This review supplies the missing fresh ACCEPT and closes the two pending conjuncts (`G6DocsComplete`, `IndependentReview_ACCEPT`); the remaining update is mechanical (§12). |
| Revision-1 non-blocking log-hygiene notes (trap smoke invocation, lifecycle stale expectation) | Lifecycle is aligned to migration 25 and passes 138 live; the retained smoke sweep records the corrected `c17-trap` invocation (18 cases) | **Closed.** |

The revision-1 verdict therefore remains correct for revision 1 and is preserved as history. This review is the fresh independent verdict for revision 2 only.

---

## 2. Commands independently rerun

All commands were run by me from the repository root against the candidate worktree. Counts below are my observations, not quotations.

| Command | Observed result |
|---|---|
| `git status --short`, `git diff --name-only`, `git diff --check` | 15 modified + `probes.json` untracked; `git diff --check` exit 0 |
| `uv run --frozen python v29/tests/test_multilang.py` | exit 0; `cases=50; golden=9; dispositions=4; abi_negative=34; probes=3; negative_layers=7; not_live=15; checks=2108; two_round=identical`; `c17=golden/9/guest-negative/4/probes/3`, `moonbit=…/3`, `rust=…/3` |
| `uv run --frozen python v29/tests/test_multilang_live.py` | exit 0; `languages=3; checks=456`; fresh private-scratch evidence under the gitignored `v29/.scratch/g6-live/` root |
| `uv run --frozen python v29/tests/test_contracts.py` | exit 0; `static_preflight=pass`; `freeze=pass artifacts=42 companions=3 validator_runs=1`; `hygiene=pass … single_loader_hits=2`; `migration_accept=pass_green exit_code=0 vectors_pass=5` |
| `uv run --frozen python v29/tests/test_harness_lifecycle.py` | exit 0; `cases=138; live=true` |
| `uv run --frozen python v29/tests/test_harness_dispatch_live.py` | exit 0; `pass=18 fail=0 blocked=0`; fixture lanes include `c17-trap`, `c17-denied`, `c17-unknown`, `c17-timeout` |
| `uv run --frozen python -m v29.migrations accept --profile g5h` (twice) | both exit 0; `applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25 probe=26 cleanup=pass`; starts `2026-12-28T10:25:54Z` and `2026-12-28T10:26:06Z` |
| Migration catalog read | 24 registered steps, versions `1–5,7–25`, max 25, version 26 not registered; `G5H_REQUIRED_VERSIONS` is exactly `1–5,7–25` |
| Manual formal-tree validation probe (C17, Rust) | `g6.trap` with a 4-byte `call.input` returns the canonical `invalid_input` response (rc 0, no trap); the same request with a valid 8-byte input traps (rc 134); `g6.denied` with `N=2^53` returns `invalid_input`, not `denied` |

Cross-language digests in my live run: normal `8633c226…` (78 B) / output `84ec1b15…`, failure `b67bf277…`, refused `e431e7d7…`, unknown `64408145…` (103 B), identical in C17, Rust and MoonBit. Declared component sizes/digests are C17 12,498 B `2e519f29…`, Rust 10,057 B `2e476d43…`, MoonBit 26,532 B `9315856a…`.

Vector and document digests I recomputed match the claimed values: `golden.json` `1346d86b…`, `abi-negative.json` `f49a971b…`, `probes.json` `95a6fbc4…`, `manifest.json` `6f0b6c29…`, `build.py` `e3746ddd…`; matrix `5fb09cef…`, ledger `4947b25e…`, README `5371aa0f…`. `golden.json` and `abi-negative.json` are byte-unchanged against HEAD.

## 3. Wider evidence inspected (not all rerun)

I inspected the retained revision-2 G6-4 regression and smoke logs rather than rerunning the whole sweep. The regression log contains **47 command lines, all `exit=0`** (36 harness/gate commands + 11 G5 commands; the extra `[result] exit=0` line is `test_harness_dispatch_live.py`'s own summary). The smoke log contains the **11 variants, all `exit=0`**, with the documented counts (default 22; c17/rust/moonbit-normal 23; trap/expect=fail 18; nostream 17; denied 18; crash 48; ACK2 36; ACK3 29; non-IDLE 24). The two decisive commands were independently rerun (`dispatch_live` 18/18, lifecycle 138 live).

The retained regression log does **not** establish an all-repository green claim, and this review does not make one.

## 4. Are the probe operations legitimate?

Yes. The revisions are a definition of test semantics under the contract and plan, not fixture substitution, not production handler behavior, and not a waiver.

- **Authority and ownership.** Contract §4.6.1 names the ops `test-semantics only`, requires full §4.1/§4.2 request validation before any probe observation, and defines the expected ABI/response/Host/effect/terminal/at-most-once observations. Plan §11.1 assigns the definitions to G6-1, the formal-tree implementations to G6-2/G6-3, and execution/verification to G6-4; it explicitly says G6-4 may not waive or synthesize a missing trigger. The revision-2 requalification formulas (`G6_1_PASS_R2`, `G6_2_PASS_R2`, `G6_3_PASS_R2`) are recorded in plan §11.3.
- **Formal-tree implementation, not fixtures.** The ops are branches in the C17, Rust and MoonBit guest sources, gated behind the canonical request parse and `call.op`. The static gate invokes each compiled component directly with the locked request and checks the guest bytes/ABI result; no Host or fixture is involved. The live gate rebuilds the same formal-tree components and drives them through `RuntimeWorker(harness_opt_in=True)`, T1/T2, the real G5 executor and `g5h`. The R2 fixture lane remains separate and is not promoted.
- **Not production handler behavior.** No production module references `g6.unknown` / `g6.trap` / `g6.denied`; the formal trees are test artifacts and there is no production activation. The ops are namespaced `g6.*` and the contract states they must not be exposed as production handler operations.
- **Not a waiver.** §7.2's requirement is preserved, not amended away. This is remedy (1) from the revision-1 review (reopen G6-1 and add deterministic triggers), not remedy (2) (amend the predicate). The historical `golden.json` `DISP-UNKNOWN-01` `baseline_producible=false` is unchanged, so revision-1 history is not rewritten.
- **Validation still comes first.** C17 and Rust were empirically probed: `g6.trap`/`g6.denied` with invalid length or out-of-range `N` return guest `error/invalid_input` instead of trapping/denying. MoonBit has the same order by inspection (`BadInputLen` / `InputOverUint53` are returned before `Unknown`/`Trap`/`Denied`), and its valid-input probes pass the static and live gates.
- **Honest limitation.** `g6.unknown` is a deterministic guest-authored `unknown` envelope, not a genuinely indeterminate execution. Its evidentiary value is the canonical `unknown` encoding plus the Host `send_uncertain` / withheld / `stop_recovery` / effect `unknown` / `harness.unknown` path, which is what §7.2 asked the formal trees to cover. Genuine indeterminacy (crash/timeout) remains R2 fixture/smoke regression only and is not claimed as formal-tree evidence.

## 5. Formal probe matrix and Host observations

Every cell below was exercised live on each of C17, Rust and MoonBit in my rerun (`languages=3; checks=456`).

| Case | Guest ABI / response | Host result | Settlement | Decision | Effect | Terminal | Per attempt | C17 / Rust / MoonBit |
|---|---|---|---|---|---|---|---|---|
| baseline `invoke` N=42 | `ok`, `8633c226…` (78 B) | `responded_ok` | `withheld` | `continue` | `succeeded` | `harness.settled` | 1 execute / 1 receipt / 1 T2 commit | PASS / PASS / PASS |
| `invalid_input` N=2^53 | `error`, `invalid_input`, `b67bf277…` | `responded_error` | `withheld` | `continue` | `failed` | `harness.settled` | 1 / 1 / 1 | PASS / PASS / PASS |
| unsupported `g6.unsupported` | `refused`, `unsupported_operation`, `e431e7d7…` | `responded_error` | `withheld` | `continue` | `failed` | `harness.settled` | 1 / 1 / 1 | PASS / PASS / PASS |
| `g6.unknown` | ABI `ok`; canonical `disposition:"unknown"`, code `outcome_unknown`, detail `guest step outcome could not be determined`, `64408145…` (103 B) | `send_uncertain` | `withheld` | `stop_recovery` | `unknown` | `harness.unknown` (`execution_uncertain`) | 1 / 1 / 1 | PASS / PASS / PASS |
| `g6.trap` | canonical ABI `trap`; no response document | `responded_error` / `guest_trap` | `withheld` | `continue` | `failed` | `harness.settled` (`guest_trap`) | 1 / 1 / 1 | PASS / PASS / PASS |
| `g6.denied` | canonical ABI `err`, UTF-8 `guest step denied`; no response document | `responded_error` / `guest_denied` | `withheld` | `continue` | `failed` | `harness.settled` (`guest_denied`) | 1 / 1 / 1 | PASS / PASS / PASS |
| legacy opt-in off | does not enter the Harness envelope | legacy path | n/a | n/a | n/a | no Harness event | `steps=2`, 0 Harness events | PASS / PASS / PASS |

The live gate asserts the guest response bytes against the locked vector for `unknown`, the G5 public outcome `trap`/`denied` for the two ABI cases, the exact event sequence (`prepared`/`dispatched`/`unknown` or `prepared`/`dispatched`/`settled`), and the terminal reason code. The static gate separately proves, per tree, that `g6.unknown` returns the locked 103-byte response, `g6.trap` produces a wasm trap, and `g6.denied` produces the ABI `err` text — without any Host involvement. That is the anti-fixture evidence: the bytes and ABI outcomes come from the compiled formal guests themselves.

## 6. At-most-once, settlement and response-document evidence

- **Execution:** each of the six attempts per language records exactly one `execute_step`; the duplicate/replay path after terminal settlement adds zero executions, zero receipts and zero events, and a re-drive performs zero steps.
- **Settlement:** each attempt records exactly one T2 commit, one receipt increment, and a three-event `harness_attempt` sequence (seq 1/2/3) ending in one terminal event. There is no second settlement path in the observed trail.
- **Unknown uncertainty:** the unknown attempt is `withheld` with `stop_recovery`, effect `unknown`, and terminal `harness.unknown`; it is not converted to success or failure.
- **Trap/denied:** both are `withheld` with `continue`, effect `failed`, and a single `harness.settled` terminal event.
- **No response document for trap/denied:** the static probes show a canonical ABI trap (no return tuple) and a canonical ABI `err` (a string, not an envelope response). At the Host level the G5 public result is `refused` with outcome `trap`/`denied`, not an `ok` envelope. The live gate does not separately assert the absence of an `output_b64` field, but a guest response document cannot exist behind a trap/err ABI result; the classification is correct.
- **Negative assertions from gap 2:** `_failure_run` and `_refused_run` both assert `settlement=withheld` and `driver_decision=continue`, and the gate passes.

**Residual (non-blocking):** `probes.json` records expected duplicate/replay behaviour for the probe cases (`defined_not_live`), but no live run replays a probe attempt; only the baseline `ok` and failed attempts are replayed. Replay is Host settlement machinery shared with those cases, and the R2 regression covers replay, so I do not treat this as a missing required cell under §11.2 (the required cells are dispositions, not replay). It should nevertheless be either exercised or explicitly delegated to the shared settlement path in a future revision.

## 7. G6-1-R2 / G6-2-R2 / G6-3-R2

- **G6-1-R2:** contract §4.6.1 + `probes.json` (3 cases, `defined_not_live`, `revision2_baseline` = `g5h` `1–5,7–25`, probe 26), the builder generating them deterministically, and `test_multilang.py`'s 2108-check static gate including request round-trip, op/input, expected Host fields, and per-tree probe execution. Original G6-1 evidence and the old review are untouched.
- **G6-2-R2:** C17 and Rust implement the three ops; my rerun rebuilt both trees cleanly and reproduced declared 12,498 B / 10,057 B with the recorded digests; static and live parity hold.
- **G6-3-R2:** MoonBit implements the three ops in the isolated `harness/**` tree; my rerun rebuilt it (26,532 B, `9315856a…`) and reproduced the same live digests; the H5c 13-file preservation check remains inside the static gate and passes; the JS/TS verdict is unchanged.

Historical preservation: the matrix retains §9 (revision-1 post-review 14/3/BLOCKED) and the ledger retains §2.5/§2.6; the matrix's rewritten evidence rows keep the revision-1 values in parentheses (47 cases/1760 checks, 1870, 1957, 257, 269, 127, 191). The original stage PASS conclusions are not overwritten.

## 8. The 17 G6-4 conjuncts

`G6_1_PASS`, `G6_2_PASS` and `G6_3_PASS` are prior stage gates, not part of the 17; they remain PASS and are now requalified as `G6-1-R2`/`G6-2-R2`/`G6-3-R2`. The 17 are:

| # | Conjunct | Verdict | Evidence |
|---|---|---|---|
| 1 | `G6LiveMatrix_PASS(C17, Rust, MoonBit)` | **PASS** | My live rerun: three formal trees × six dispositions + legacy opt-in off + duplicate/replay; 456 checks; cross-language digests identical. |
| 2 | `GuestEnvelopeV1_AllS1Languages_PASS` | **PASS** | Each tree parses the canonical envelope request and emits canonical responses: static golden 9 / guest-negative 4 / probes 3 per tree; live response bytes equal locked vectors; zero imports and one `step` export. |
| 3 | `G6GuestDispositionMatrix_PASS` | **PASS** | Required guests = c17/rust/moonbit; required dispositions = `ok`, `error/invalid_input`, `refused/unsupported_operation`, `unknown/outcome_unknown`, `trap/guest_trap`, `denied/guest_denied`; every cell has live formal-tree evidence with the §11.1 Host/settlement fields; no cell is missing or excluded; timeout/crash are labelled R2 rows, not substitutes. |
| 4 | `RuntimeWorker_OptInOnly_PASS` | **PASS** | All formal runs use `RuntimeWorker(harness_opt_in=True)`; the opt-in-off run writes zero Harness events and performs `steps=2`. |
| 5 | `AtMostOnceExecutionPerAttempt` | **PASS** | One `execute_step` per attempt across all six cases; duplicate/replay adds none; re-drive zero. |
| 6 | `SingleSettlementAuthority` | **PASS** | One T2 commit, one receipt increment and one terminal event per attempt; no second settlement observed. |
| 7 | `Duplicate_Replay_Stale_Concurrent_Guarded` | **PASS** | Baseline duplicate replay is zero-execution; R2 idempotency/composition/attempts/attempt/teardown regression is green; the wider 47-command and 11-smoke sweeps are exit 0. Probe-specific replay is a recorded residual (non-blocking, §6). |
| 8 | `G5H_ProfileExactTwice` | **PASS** | My two independent accepts: exact `applied=1,2,3,4,5,7..25`, `probe=26`, `cleanup=pass`, at `10:25:54Z` / `10:26:06Z`. |
| 9 | `ProbeRejectsNext` | **PASS** | Registered catalog max 25; version 26 is not registered; `g5h` accept reports `probe=26` after the exact set. |
| 10 | `TwoRoundBuildsAllS1Languages` | **PASS** | `two_round=identical`; each tree's core/component/declared/build.json is byte-identical across two clean builds inside the static gate. |
| 11 | `R2CoreRegression_PASS` | **PASS** | Retained 47-command sweep all exit 0; I independently reran `dispatch_live` 18/18 and lifecycle 138 live; 11 smoke variants all exit 0. |
| 12 | `FrozenSQL_Unchanged` | **PASS** | No diff under frozen SQL, the install control manifest, or `v29/wasm/pgagent_wasm/`; `golden.json`/`abi-negative.json` unchanged. The vectors `manifest.json` is regenerated by design and is not a G5 frozen control manifest. |
| 13 | `AdditiveMigrationOnly` | **PASS** | No new migration file; registry max 25; `g5h` remains `1–5,7–25`; version 26 absent. `migrations.py` changes only the D-G6-09 single-loader allowlist, not the migration set. |
| 14 | `G6DocsComplete` | **PASS after the mechanical update** | Matrix, ledger, README and this review exist and agree on scope, evidence and boundaries; the only remaining work is the status/hash update in §12 (and the small corrections in §11). |
| 15 | `IndependentReview_ACCEPT` | **PASS** | This review explicitly ACCEPTs the revision-2 candidate. |
| 16 | `NoProductionActivation` | **PASS** | No activation entry or execution; all live evidence used disposable scratch PostgreSQL; the formal trees are test artifacts. |
| 17 | `G6ScopeResolution_PASS` | **PASS under B** | Scope = C17+Rust+MoonBit; JS/TS S1 = NO-GO; no JS tree; docs explicitly state the original C17+Rust+JS/TS minimum is unmet; D-G6-01 remains OPEN. |

Count: **17 PASS**, conditional only on the documentation update in §12. Together with the three existing documents and that mechanical update, this review satisfies `G6DocsComplete` and `IndependentReview_ACCEPT`; without the update the documented status would contradict this verdict and `G6DocsComplete` should not be recorded PASS. The matrix's current 15 PASS / 2 PENDING is correct *before* this review and is superseded by it.

## 9. Scope, JS/TS and D-G6-01

- `v29/wasm/languages/` contains only `c17`, `moonbit` and `rust`; there is no JS/TS tree. The JS/TS verdict file (sha256 `4ed27198…`) records S1 **NO-GO** and S3 **INCONCLUSIVE**. No C/C++ substitution and no Wasmtime 52 JS evidence exist.
- Scope B is C17+Rust+MoonBit. The original A minimum (C17+Rust+JS/TS) is **not met**. Any G6-S1 PASS must be labelled B and must state that A is unmet.
- **D-G6-01 remains OPEN.** D-G6-07 and D-G6-09 remain RESOLVED (ledger 8 RESOLVED / 1 OPEN). This review does not close D-G6-01.

## 10. Write domain and non-blocking findings

The only change outside tests, documentation, vectors and the formal test trees is `v29/migrations.py` (the D-G6-09 single-loader allowlist adding the test-only `v29/tests/_crash_child.py`). This change is outside the plan §7.4 enumerated modify list, but it is the documented resolution of a pre-existing `test_contracts.py` red light, it does not alter migration semantics, and the check still fails closed if a third loader appears (`single_loader_hits=2`). `v29/tests/test_harness_lifecycle.py` is likewise an expectation alignment (last step 24→25). Neither affects a G6-4 predicate, but both should be recorded as write-domain exceptions.

Non-blocking findings the main agent should correct while doing the status update:

1. **Regression arithmetic.** Matrix §4.6, its E-G6-4-R2 row, §10.4; ledger §2.7; README all state "47 commands (R2 core 16 + stage 13 + runtime 8 + G5 11)". That sums to 48, and §4.6's "core 16 + stage 13 = 29 items; 28 listed, 1 unlisted" is inconsistent with the retained log (36 harness commands = 28 core/stage + 8 runtime, plus 11 G5 = 47). The retained log is consistent with 16 core + 12 stage + 8 runtime + 11 G5 = 47 (the matrix's own table lists 28 core/stage rows and 8 runtime rows); the stated 16 + 13 + 8 + 11 cannot be right. All 47 commands are exit 0 either way; only the breakdown is wrong.
2. **"Pinned wasmtime CLI".** The README, matrix E-G6-R2-STATIC row, ledger §2.7 and the `test_multilang.py` docstring say the static gate uses a "pinned wasmtime CLI". The gate resolves `wasmtime` from `PATH` (51.0.0 at review time), not a pin. The live engine is Wasmtime 52.0.1 through the G5 executor, and the docs elsewhere correctly label the offline probe as 51.0.0 and non-live. The wording should be corrected to "PATH-resolved wasmtime CLI (51.0.0)" or the gate should pin the version.
3. **`probes.json` baseline coordinates.** `probes.json.baseline` (and `manifest.baseline`) retain the revision-1 vectors baseline `g5h 1–5,7–24, probe 25`, while `revision2_baseline` records `1–5,7–25, probe 26`. Keeping both is defensible because `golden.json` is byte-frozen, but the vectors README should label `baseline` as the revision-1 corpus baseline and `revision2_baseline` as current.
4. **Probe replay.** As in §6, probe-level duplicate/replay is defined in `probes.json` (`defined_not_live`) but not live-executed. Either exercise it or state that it is delegated to the shared settlement/replay path.
5. **No-response-document assertion.** The live gate proves trap/denied through the G5 public outcome and the static ABI probes, not through an explicit "no `output_b64`" assertion. The evidence is sound; an explicit absence assertion would make the boundary less inferential.

None of these findings changes a gate verdict. They are documentation/evidence-hygiene corrections.

## 11. Verdict

**ACCEPT.**

I accept the revision-2 candidate for **G6-4** and, under the recorded **B** scope, for **G6-S1**. The formal-tree probe matrix is complete for the six required disposition classes in all three languages, the Host/settlement/effect/terminal observations match contract §4.6.1 and plan §11.1, at-most-once execution/receipt/T2-commit holds, the unknown digest is identical across languages, and trap/denied are genuine formal-tree ABI results rather than fixture responses.

This is an ACCEPT of the revision-2 candidate as reviewed; it is **not** a claim that all repository tests are green, and it is **not** evidence of Wasmtime 52 JS/TS behaviour. The original A minimum set remains unmet, JS/TS S1 remains NO-GO, S3 remains INCONCLUSIVE, and **D-G6-01 remains OPEN**.

## 12. Required actions before the status is final

The following is mechanical bookkeeping, not new evidence. Until it is done, the three documents contradict this review and `G6DocsComplete` must not be recorded PASS.

1. **Matrix**: update §3.3, §5.3 rows 14/15 and the closing counts, §10.4–§10.6, §6 and §7 to **G6-4 PASS**, **G6-S1 PASS (B scope; original A unmet; D-G6-01 OPEN)**, **17/17**, `G6DocsComplete` PASS, `IndependentReview_ACCEPT` PASS. Reference this review path and hash. Add the regression-breakdown correction from §10.1 and the wasmtime wording correction from §10.2.
2. **Ledger**: update §2.7 and §4.6 to the same status, add this review, keep D-G6-01 OPEN and 8 RESOLVED / 1 OPEN, and correct the same regression arithmetic/wording.
3. **README**: update the G6 status table and prose from `CANDIDATE-R2`/15-of-17/`fresh review pending` to G6-4 PASS / G6-S1 PASS (B) / 17-of-17, add this review's path and hash, and correct the "pinned wasmtime" and breakdown wording.
4. **Record this file's SHA-256.** The review cannot embed its own digest; the main agent must compute it after this file is final and put it in the matrix/ledger/README.
5. **Do not rewrite the revision-1 review.** `docs/reviews/v29-g6-final-review.md` stays byte-identical (`0351033c…`), and the revision-1 14/3/BLOCKED readings stay labelled historical.
6. **Do not commit or push on my behalf.** This reviewer did not commit or push. Any milestone commit remains subject to the repository rules and the user's instruction.

## 13. What this review does not claim

- It does not claim G6 PASS, production readiness, or all-repository test green.
- It does not claim JS/TS viability, a JS formal tree, or Wasmtime 52 JS execution evidence.
- It does not claim the original A scope (C17+Rust+JS/TS) is satisfied.
- It does not close D-G6-01; it does not close or reopen D-G6-07/D-G6-09 (both remain RESOLVED).
- It does not treat fixture-lane `unknown`/`trap`/`denied`/`timeout`/`crash` results as formal-tree evidence; only the three formal probe ops are formal-tree evidence.
- It does not certify the retained wider sweep beyond the inspected log (47 commands exit 0, 11 smoke variants exit 0); the decisive commands were independently rerun.
