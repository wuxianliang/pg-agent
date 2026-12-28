# V29 G6-4 final review（independent, 2026-12-28）

**Reviewer:** independent reviewer. I did not author the G6-4 code, tests, conformance matrix, deviation ledger, or README changes. This file is my only write; I did not commit or push, and I did not modify the frozen SQL/control/manifest surface.

**Candidate:** base HEAD `ba2ec45265ff5ba02bbc384ad295f6ce9432ed13` (G6-3 milestone) + the uncommitted G6-4 diff:

- `v29/tests/test_multilang_live.py`
- `v29/tests/test_harness_lifecycle.py`
- `v29/migrations.py`
- `docs/reviews/v29-g6-conformance-matrix.md`
- `docs/reviews/v29-g6-deviation-ledger.md`
- `v29/README.md`

**Verdict: REJECT.** The live matrix and regression evidence are strong and reproducible, but the candidate does not satisfy `G6GuestDispositionMatrix_PASS` / the full `G6LiveMatrix_PASS(C17, Rust, MoonBit)` as the deep plan §7.2 defines them, and `IndependentReview_ACCEPT` is therefore not met. This is a narrow rejection: the defects are a disposition-coverage decision and two missing live assertions, not a failure of the three-language live path itself.

---

## 1. Evidence independently verified

All commands were run from the repository root against the candidate working tree. Counts are observed, not quoted from the matrix.

| Command | Result |
|---|---|
| `uv run --frozen python v29/tests/test_multilang.py` | exit 0; `cases=47; golden=9; dispositions=4; abi_negative=34; negative_layers=7; not_live=15; checks=1957; two_round=identical` |
| `uv run --frozen python v29/tests/test_multilang_live.py` | exit 0; `languages=3; checks=257`; three languages identical on normal response `8633c2268759426f1474183aa740f82de33ebe004c1fa2ba1be6056f9a5e6246` (78 B) / output `84ec1b1552e858c1c91345e3590e4fe8888ab44c359b099cd0f19097b5b48b23` / failure `b67bf2773366081d781c9559c45c360a6961d7b350eefd0d2fce9e6015921569` / refused `e431e7d7b1c54a81acf601a88625cb29d71759552197d5a56c6e5c3d5976512c` |
| `uv run --frozen python v29/tests/test_contracts.py` | exit 0; `cases=400; coverage_rows=48; partition=5/8/35`; `static_preflight=pass`; `migration_accept=pass_green exit_code=0 vectors_pass=5`; `single_loader_hits=2` |
| `uv run --frozen python v29/tests/test_harness_lifecycle.py` | exit 0; `cases=138; live=true` (v25 expectation aligned) |
| `uv run --frozen python v29/tests/test_harness_dispatch_live.py` | exit 0; `pass=18 fail=0 blocked=0`; fixture lanes include `c17-trap/denied/timeout/unknown` |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | exit 0; `cases=542; live=true` |
| `R2_LANE=c17-trap R2_EXPECT=fail uv run --frozen python v29/tests/test_harness_runtime_smoke_live.py` | exit 0; `lane=c17-trap; cases=18; live=true` |
| `uv run --frozen python -m v29.migrations accept --profile g5h` (twice) | both exit 0; exact `applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25 probe=26 cleanup=pass` |
| `uv run --frozen python -c "from v29 import migrations; migrations._check_static()"` | exit 0; `hygiene=pass ... single_loader_hits=2` |

Cross-checks:

- `git diff --name-only ba2ec45265ff5ba02bbc384ad295f6ce9432ed13` returns exactly the six candidate files above; `git diff --check` exits 0.
- The frozen SQL/control/manifest diff against `ba2ec452` is empty; no new migration file exists; the catalog ends at version 25 and version 26 is not registered.
- `v29/wasm/languages/` contains only `c17`, `moonbit`, and `rust`; there is no JS/TS tree. `docs/reviews/v29-g6-js-ts-verdict.md` has SHA-256 `4ed27198b5d135fb975b01bff8bec0a2b021be96d1d6b16bae57a2846ebfec52`, S1 **NO-GO**, S3 **INCONCLUSIVE**, no C/C++ substitution, no Wasmtime 52 JS evidence.
- No production activation was found in the candidate diff or runtime evidence; all live work used disposable scratch PostgreSQL.
- The live evidence JSON records `component_bytes` 11,453 (C17), 9,131 (Rust), 25,776 (MoonBit), matching the matrix; the applied `g5h` set ends at 25; legacy opt-in-off `steps=2`.

## 2. The 17 G6-4 conjuncts (deep plan §7.3)

`G6_1_PASS`, `G6_2_PASS`, and `G6_3_PASS` are prior stage gates and are not part of the 17; I confirmed the current tree does not regress their gate tests (`test_contracts.py`, `test_multilang.py`, `test_multilang_live.py`, `test_harness_lifecycle.py`, `test_harness_dispatch_live.py`). The 17 are mapped below.

| # | Conjunct | Result | Basis |
|---|---|---|---|
| 1 | `G6LiveMatrix_PASS(C17, Rust, MoonBit)` | **PARTIAL — not met as written** | The three-language live matrix is real and reproducible for `ok`, `invalid_input`, `refused`, legacy opt-in off, duplicate/replay, terminal and final model trail. It has no formal-tree live `unknown` case and no formal-tree `trap`/`denied` ABI case (§7.2 requires at least the former and explicitly requires the latter). |
| 2 | `GuestEnvelopeV1_AllS1Languages_PASS` | PASS | Three formal trees parse the canonical envelope request and emit canonical responses; golden 9 / guest-negative 4 per tree; live response bytes equal the locked vectors. |
| 3 | `G6GuestDispositionMatrix_PASS` | **NOT MET** | `ok`, `error/invalid_input`, and `refused/unsupported_operation` are covered by formal-tree live cases; `unknown` is covered only by the R2 fixture lane. §7.2 says the fixture lane is R2 regression only and does not replace formal-tree live evidence. |
| 4 | `RuntimeWorker_OptInOnly_PASS` | PASS | All successful/failing formal runs use `RuntimeWorker(harness_opt_in=True)`; the legacy run with `harness_opt_in=False` writes zero Harness events. |
| 5 | `AtMostOnceExecutionPerAttempt` | PASS | `execute_calls=1` per formal attempt; duplicate/re-drive adds no execution. |
| 6 | `SingleSettlementAuthority` | PASS | One T2 commit, one receipt delta, one `harness.settled` terminal event per formal attempt; no second settlement path observed. |
| 7 | `Duplicate_Replay_Stale_Concurrent_Guarded` | PASS | Formal duplicate/replay is zero-execution; R2 idempotency/composition/attempts/attempt/teardown regression is green. |
| 8 | `G5H_ProfileExactTwice` | PASS | Two clean-scratch accepts, exact applied set, `probe=26`, `cleanup=pass`. |
| 9 | `ProbeRejectsNext` | PASS | Probe 26 is refused; catalog max is 25; no version 26 is registered. |
| 10 | `TwoRoundBuildsAllS1Languages` | PASS | `test_multilang.py` reports `two_round=identical`; each tree's core/component/declared/build.json is byte-identical across rounds. |
| 11 | `R2CoreRegression_PASS` | PASS | Core 16 + stage 13 were exercised; the decisive live commands (`dispatch_live` 18/18, `lifecycle` 138) and the G5 role audit (542 live) were independently re-run; the remaining counts match the retained regression records. |
| 12 | `FrozenSQL_Unchanged` | PASS | Diff against `ba2ec452` is empty for the frozen SQL/control/manifest paths. |
| 13 | `AdditiveMigrationOnly` | PASS | No new migration; catalog max remains 25; `g5h` remains `1–5,7–25`. |
| 14 | `G6DocsComplete` | PASS | Matrix, ledger, README, and this final-review document exist and are mutually consistent on scope/status; the document set required by §7.2 item 3 is complete. |
| 15 | `IndependentReview_ACCEPT` | **NOT MET** | This review is REJECT. |
| 16 | `NoProductionActivation` | PASS | No activation entry or execution; disposable scratch only. |
| 17 | `G6ScopeResolution_PASS` | PASS under B | The four B-branch facts are true: Scope = C17+Rust+MoonBit; JS/TS S1 = NO-GO; no JS tree is claimed; the docs explicitly state the original C17+Rust+JS/TS minimum is not met. D-G6-01 remains OPEN as a residual (see §4). |

**Count: 14 PASS, 3 NOT MET** (`G6LiveMatrix`, `G6GuestDispositionMatrix`, `IndependentReview_ACCEPT`). The matrix's `15/17 PASS / 2 PENDING` is not supported by the plan as written: it counts `G6GuestDispositionMatrix_PASS` as PASS "within range", which is a predicate weakening, and it treats only `IndependentReview_ACCEPT` and the not-yet-created final review as pending.

## 3. Formal-tree evidence vs fixture-lane evidence: blocking

The distinction the candidate draws is factually accurate:

- **Formal G6 trees** (`v29/wasm/languages/c17`, `rust`, `moonbit`) execute canonical envelope requests through real `RuntimeWorker(harness_opt_in=True)` + T1/T2 + G5 + `g5h` + disposable PG 18.4. They cover `ok`, `invalid_input`, `unsupported_operation`, legacy opt-in off, duplicate/replay, terminal and final model trail.
- **R2 fixture lane** (`test_harness_dispatch_live.py` 18/18, smoke variants) covers `unknown`, `trap`, `denied`, `timeout`, and `crash` Host/G5 branches with fixed-response fixtures.

The deep plan §7.2 is explicit: "至少覆盖 guest `error`、`refused`、`unknown` 三类 response 的 Host 结果与 settlement/withheld 语义" and "fixture lane 只作为 R2 回归证据，不替代正式语言树 live 证据；正式语言树还需证明自身 trap/denied 的 ABI 结果". Under that text, the fixture-lane coverage of `unknown` (and `trap`/`denied`) does not satisfy the formal-tree live requirement, and the formal trees do not prove their own trap/denied ABI results. The boundary is therefore **blocking for the predicate as written**, not merely a documentation caveat.

The conflict is real and should not be hidden: the frozen G6-1 contract §4.6 defines only valid dispatch, `invalid_input`, and `unsupported_operation`; the locked vectors record `unknown` as `baseline_producible=false`; and adding a deterministic `unknown`/trap/denied trigger would modify the frozen contract/vectors, which G6-4 is forbidden to do. The candidate correctly refused to fabricate a trigger, and the matrix §4.10 honestly documents the boundary. But honesty about a gap does not satisfy the predicate, and an independent reviewer cannot convert "within range" into the plan's requirement. The remedy is one of:

1. **Reopen G6-1**: add deterministic `unknown` and trap/denied triggers to the frozen contract/vectors, re-run the affected G6-1/G6-2/G6-3/G6-4 gates, and record new digests/counts; or
2. **Amend the plan**: explicitly change §7.2/§7.3 to define `G6GuestDispositionMatrix_PASS` as the three frozen-trigger dispositions plus fixture-lane coverage for the Host-only `unknown`/trap/denied branches, with plan-owner authority; then re-review against the amended predicate.

Until one of those happens, `G6GuestDispositionMatrix_PASS` and the full `G6LiveMatrix_PASS` must be recorded as NOT MET, not PASS.

## 4. Additional blocking test-assertion gap

The formal live `invalid_input` and `unsupported_operation` cases assert the guest response, the Host result (`responded_error`), one `execute_step`, one T2 commit, one receipt, the failed effect, and the failed terminal event. They do **not** assert the worker trail's `settlement == "withheld"` or `driver_decision == "continue"`, although §7.2 explicitly requires the settlement/withheld semantics for error/refused/unknown. Only the normal `ok` case asserts those two fields. The live test should add these assertions for both negative cases and re-run `test_multilang_live.py` (the fields already exist on the same `RuntimeWorker` trail; this is a small test-completeness fix inside the G6-4 write domain).

## 5. D-G6-07, D-G6-09, D-G6-01, and the frozen surface

- **D-G6-07 (documentation drift): RESOLVED.** The matrix §4.9 and ledger R-07 are append-only corrections; the old R2/G5H/engine-policy lines are unchanged. I confirmed `git status --porcelain` contains no old-doc edits.
- **D-G6-09 (single-loader red light): RESOLVED.** `v29/migrations.py` now checks exact equality against `["v29/migrations.py", "v29/tests/_crash_child.py"]`, and `_crash_child.py` is a test-only crash subprocess. `test_contracts.py` exits 0 and a third `psycopg2` loader would still fail the check. One robustness note: the equality is sensitive to `rglob` ordering; a future reordering could produce a false red, but cannot produce a false green or a second production loader.
- **D-G6-01 (A/B scope): OPEN.** B is recorded as the current implementation scope, but the original A (C17+Rust+JS/TS) is unmet and the user-level A/B selection was not separately obtained. Under the plan's B branch, `G6ScopeResolution_PASS` is satisfied by the four recorded facts; D-G6-01 is an open deviation that must accompany any G6-S1 claim. If the user insists on A, G6-S1 is NO-GO/BLOCKED.
- **Frozen surface: unchanged.** No frozen SQL/control/manifest edit, no new migration, no production activation, no second settlement authority, no direct `execute_step` success path. The G6-4 diff is limited to the six files listed above.

## 6. Non-blocking evidence-trail observations

These do not change the substantive results, but the main agent should annotate or replace the retained records before citing "all exit 0":

- The R2 sweep initially failed `test_harness_lifecycle.py` on the stale 24→25 expectation. The fix is in the candidate and the re-run is 138 live; the matrix discloses this. Fine.
- The retained smoke sweep contains an initial `c17-trap` invocation with a mismatched expectation (exit 1, 7 cases). The documented `R2_EXPECT=fail` invocation independently passes 18/18. The final claim is reproducible, but the retained log should show the corrected invocation.
- The G5 sweep contains a `test_g5_role_audit.py` invocation without `--live` (exit 2, usage). The `--live` invocation independently passes 542 live. The final claim is reproducible, but the retained log should show the `--live` invocation.

## 7. Verdict and required actions

**REJECT.** The candidate is close: the three-language live matrix, cross-language digests, at-most-once invariants, R2/G5 regression, `g5h` accepts, contracts gate, JS verdict, frozen surface, and D-G6-07/09 closures are independently verified. The rejection is limited to:

1. **`G6GuestDispositionMatrix_PASS` / full `G6LiveMatrix_PASS`**: no formal-tree live `unknown`, no formal-tree trap/denied ABI; the fixture lane is not a substitute under §7.2. Resolve by reopening G6-1 for deterministic triggers or by amending the plan predicate with plan-owner authority.
2. **Negative live assertions**: add `settlement=withheld` and `driver_decision=continue` checks to the `invalid_input` and `unsupported_operation` cases, then re-run the live gate.
3. **Status bookkeeping**: do not mark `G6GuestDispositionMatrix_PASS` PASS "within range"; correct the matrix §5.3 count (at most 14/17 with this review, not 15/17) and keep `G6-4 = CANDIDATE` / `G6-S1 = PENDING` until the above are resolved and a new independent review accepts.
4. **Scope disclosure**: keep D-G6-01 OPEN; any future G6-S1 claim must be labeled B (C17+Rust+MoonBit), must state that the original A minimum set is unmet, and must not claim JS/TS viability, Wasmtime 52 JS evidence, or "all repository tests green".

This review does not accept the G6-4 stage gate. Fourteen of the seventeen G6-4 conjuncts are verified, but the gate is not satisfied and this review does not declare G6-S1 PASS, G6 PASS, or production readiness.
