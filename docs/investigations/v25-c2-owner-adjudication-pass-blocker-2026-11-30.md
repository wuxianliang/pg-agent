# Investigation: v25 M1 C2 owner-adjudication PASS blocker

## Summary
Investigating why the current C2 line still cannot produce C2 PASS even though the latest W21 sandboxed seed0/seed25 driver runs exit 0 and report 234/234 behavioral cases passed. Focus: the interaction between owner-ruling closures, residual R3/R5 dispositions, ledger closure, and final acceptance logic.

## Symptoms
- Latest W21 final seed0/seed25 exits are 0, with byte-equal closure artifacts, yet the driver result remains `incomplete_open`.
- Final closure still has 29 UNBOUND case rows, 127 UNBOUND branch rows, 153 UNBOUND function refs, 11 UNBOUND done_when rows, and 19 UNBOUND family rows.
- Three OD-8 waiver rows were invalidated by W22 and intentionally reopened.
- R5 replacement PG18 lifecycle has not been executed; the historical scoped L3 handoffs are marked discharged-for-C2-scope, but the final C2 contract does not consume them and they are not replacement evidence.
- The Rust closure logic requires owner-ruling closure counts to be zero even when owner-approved rulings are accepted as dispositions.

## Background / Prior Research
- C2 plan: `docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md`.
- Latest W21 reconcile report: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/w21_reconcile/report.md`.
- Owner signoffs: `v25/rust/crates/pump/tests/c2_spine/owner_ruling_signoff.txt` and `v25/rust/crates/pump/tests/c2_spine/owner_residual_signoff.txt`.
- R5 design inputs: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/oracle_r5_replacement_lifecycle_design_20261130.md` and `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/oracle_r5_concrete_hostdb_implementation_20261130.md`.


### Phase 1.5 external/git archaeology
- Explore probe `4DC8B597-BDCB-48B8-A5D7-A7201D27900E` found that the zero-owner-ruling-count rule is an intentional implementation guard, not an explicit owner-approved acceptance rule. Oracle originally proposed a distinct `complete_with_owner_rulings` state, while the implementation conservatively collapsed the frozen two-state gate into `incomplete_open` whenever any ruling-closed row exists. Key cited locations: `v25/rust/crates/pump/tests/c2_spine/evidence.rs:880-887`, `:1467-1476`; `owner_rulings.rs:2075-2085`, `:2121`; `owner_residual_rulings.rs:1819-1827`, `:1975-1979`; `owner_residual_bindings.json:16494-16499`.
- The same probe found later Oracle/coordinator ratification of the conservative behavior, but no owner signoff that directly approves “owner-ruling closures must make PASS impossible.” The owner signoffs authorize dispositions and require machine evidence; they do not state that use of those dispositions permanently suppresses C2 PASS.
- Git archaeology probe `8765A8DC-ABA0-45AB-A1D7-2EEA087285FE` found the guard exists only in uncommitted WIP: `v25/rust/crates/pump/tests/c2_spine/` and `v25/tests/test_c2_contract.py` are untracked; no commit/ref/stash/reflog/dangling commit contains the zero-count guard or those paths.

## Investigator Findings

### 2026-11-30 deep read-only adjudication pass

#### Verdict in one paragraph

The substantive blocker is not a failing behavioral test. It is a chain of four independent blockers: **(1)** the current Rust/Python acceptance algebra makes owner-ruling closures self-defeating and is internally inconsistent; **(2)** even before that algebra is reached, owner-isolation and external-I/O are hardcoded incomplete; **(3)** 29 case rows remain UNBOUND, with R5 replacement-L3 evidence absent and several rows having no implemented or authorized closure route; and **(4)** the C2 L2 receipt hardcodes `l3_handoffs_closed=False` and never consumes the otherwise passing scoped L3 receipt. Owner signoffs authorize dispositions/evidence paths only; they do **not** authorize PASS despite `incomplete_open`. Therefore all four hypotheses are substantively confirmed, with one precision correction: the historical scoped L3 handoff evidence does exist and is marked `discharged_for_c2_scope`, but it is not R5 replacement evidence and is not consumed by `test_c2_contract.py`.

#### Baseline measured state

- W21 final seed0/seed25 exits were 0, behavioral `cases_*` panics were false, and closure bytes were equal, but the report explicitly says no acceptance/completion/replacement PG18 lifecycle is claimed and the final ledger remains `incomplete_open`: `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/w21_reconcile/report.md:4`, `:8-15`, `:114`.
- Final closure counts are 769/798 closed cases and exactly 29 UNBOUND cases, plus 127 UNBOUND branches, 153 UNBOUND function refs, 11 UNBOUND done_when rows, and 19 UNBOUND families: `evidence/w21_reconcile/final_validation_analysis.json:13-24`; exact case list at `:69-99` and `report.md:68-98`.
- Owner-ruling closures are already nonzero: first foundation `owner_ruling_closed_rows=46` at `final_validation_analysis.json:31-47`; residual `owner_ruling_closed_count=57` at `:1975-1981`. These counts matter because the algebra below requires them to be zero.

#### Hypothesis 1 — acceptance-algebra blocker: CONFIRMED

- The closure generator first inserts validated owner-ruling case/branch closures into the ordinary closed sets: `v25/rust/crates/pump/tests/c2_spine/evidence.rs:609-621` and residual closures at `:623-646`; closed rows are then emitted as CLOSED with owner test IDs at `:711-735`.
- The same file then defines `closure_complete` as exact full counts, zero UNBOUND, **and** `owner_validation.owner_ruling_closed_count == 0` and `residual_validation.owner_ruling_closed_count == 0`: `evidence.rs:883-891`.
- `final_complete` independently requires the same two counts to be zero before emitting `pass`; otherwise the driver emits only `incomplete_open`: `evidence.rs:1471-1485`.
- This is deliberate implementation policy, not an inference: `owner_rulings.rs:2112-2122` says the frozen gate accepts only `pass`/`incomplete_open` and therefore any owner-ruling closure conservatively suppresses a plain top-level pass rather than introducing `complete_with_owner_rulings`. Residual validation likewise enforces `top_level_incomplete_open_when_owner_ruling_closure_exists=true`: `owner_residual_rulings.rs:1819-1827`, `:1975-1981`; the bindings policy repeats it at `owner_residual_bindings.json:16498-16499`.
- Rust and Python disagree in a second, latent way. Python recomputes ledger closure solely from exact counts and zero UNBOUND at `v25/tests/test_c2_contract.py:810-815`, then rejects any mismatch with the Rust summary flag at `:837-840`. If all rows were closed while any owner-ruling count remained nonzero, Rust would report `closure_complete=false`, Python would recompute `true`, and the gate would fail with `c2_driver_ledger_closure_complete_flag`. If that were bypassed, `claimed == "incomplete_open"` with Python `final_complete=true` would hit `c2_driver_result_underclaims_complete_pass`: `test_c2_contract.py:1942-1948`.

**Conclusion:** owner-approved closures are currently mathematically incompatible with plain PASS. This is an owner-contract/gate-algebra blocker, not merely missing evidence.

#### Additional hardcoded Rust completeness blockers

Even if the owner-count contradiction were removed, `final_complete` still could not become true today because:

- `owner_isolation_section` unconditionally emits `result:"incomplete_open"` with open reason `C2-OWNER-ISOLATION-NOT-COMPREHENSIVE`: `evidence.rs:1240-1257`.
- `external_io_section` unconditionally emits `result:"incomplete_open"` and `no_unauthorized_external_io:false`; the comments clarify that false means absence of comprehensive negative proof, not an observed violation: `evidence.rs:1260-1281`.
- `final_complete` requires both owner isolation and external IO to pass: `evidence.rs:1471-1480`.

#### Hypothesis 4 — independent acceptance blocker: CONFIRMED with a precision correction

- `test_c2_contract.py` computes `final_l2_criteria_pass`, but then hardcodes `l3_handoffs_closed = False` and `acceptance = final_l2_criteria_pass and l3_handoffs_closed`: `v25/tests/test_c2_contract.py:2250-2259`.
- The emitted L2 receipt hardcodes both handoffs as `not_discharged` with null digests and L3 as `not_run_u15_pg18_blocked`: `test_c2_contract.py:2283-2291`; it also says development receipts are always `acceptance:false`: `:2297`.
- The SQL-boundary gate can represent discharge: `test_sql_boundary.py:960-995` sets `discharged_for_c2_scope` when lifecycle status is pass, exactly one lifecycle ran, scope fields exist, and both handoff digests are valid. The historical scoped L3 report records outcome pass and both handoffs `discharged_for_c2_scope`, while explicitly preserving `acceptance=false`/`c2_acceptance=false`: `prompt-exports/.../evidence/l3_sql_boundary/report.md:5-12`.

**Conclusion:** handoff discharge is representable in `test_sql_boundary.py`, and a scoped historical receipt exists, but the C2 contract gate cannot consume it: even a complete L2 cannot become acceptance through the current path.

#### Hypothesis 2 — concrete evidence blocker: CONFIRMED

The 29 UNBOUND case rows divide as follows. Counts are exact: 14 R5/L3, 3 invalidated OD-8, 2 non-stats R3/C3, 4 stats R3/C3, 6 OWNER/R4 ordinary-evidence rows, 0 other.

##### A. R5/L3 lifecycle rows — 14

Rows:

- 10 RECONCILE-ORPHAN rows: single/fair × live_orphan, expired_orphan, manual_orphan, terminal_no_outcome, corrupt_claim (`final_validation_analysis.json:77-86`).
- 2 RESUME prepared_missing rows (`:71`, `:73`).
- 2 NOIO SIGKILL rows (`:87-88`).

Implementation/evidence state:

- `r5_row_labels.json` is explicitly a pre-run expectation catalog, not evidence: `r5_row_labels.json:369-371`; Rust enforces that status at `owner_residual_r5.rs:83-88` and expects exactly 14 labels at `:86-89`.
- `owner_residual_r5_bindings.json` is absent. The validator returns `present:false`, `valid:false`, `rows_closed:0` when it is missing: `owner_residual_r5.rs:365-369`. Even if present and valid, the current validator still hardcodes `rows_closed:0`: `:370-376`.
- The offline test actively asserts the bindings file must **not** exist in the current packet: `cases_owner_residual.rs:1854-1858`. Creating a real post-run file without changing that test would make the packet fail.
- Some real machinery exists: `c2_l3_driver.rs` implements an ignored R5 owner child that connects real HostDb, claims/prepares/begins dispatch and parks at KP_DISPATCH: `c2_l3_driver.rs:555-607`; recovery mode is at `:616-633`; the ignored test entry is `:639-652`. Python spawns it with scrubbed environment at `test_sql_boundary.py:1644-1649`.
- Only `live_orphan` and `expired_orphan` are currently implementable: `test_sql_boundary.py:1562-1568`. `manual_orphan`, `terminal_no_outcome`, and `corrupt_claim` are explicitly blocked by missing runtime semantics/writers/parsers: `:1562-1566`; unimplemented variants return `implemented:false` and omit bindings at `:1665-1668`.
- The L3 lifecycle does call the R5 row executor at `test_sql_boundary.py:1858-1859`, but the generator writes only template files with empty `replaces`, placeholder zero tree digest, empty entries, and explicit “template generator only” notes: `:1714-1725`. The validator requires exactly two replacement digests: `owner_residual_r5.rs:271-278`.
- L3 pass/fail validation does not include R5 at all; `l3_validation_summary` checks only the original scoped families/handoffs/cleanup/digests: `test_sql_boundary.py:1893-1896`.
- The old L3 lifecycle is real but insufficient for R5: the W17 attestation reads one passing L3 receipt and asserts both scoped handoffs discharged, then explicitly sets every R5 row `bridge_eligible:false` and says no row is bridged because per-row recovery labels plus same-run Rust journal/recovery evidence are missing: `cases_owner_residual.rs:246-360`, `:371-431`, `:443-446`.

Row-level closure routes:

- `C2.RECONCILE-ORPHAN.single_entry_shared_spine.live_orphan` and `.expired_orphan`: potentially closeable by the already-scaffolded real replacement lifecycle, but only after the authorized final PG18 run actually happens and valid post-run bindings are generated/validated. Current evidence does not exist.
- `C2.RECONCILE-ORPHAN.single_entry_shared_spine.manual_orphan`, `.terminal_no_outcome`, `.corrupt_claim`: need missing product/runtime semantics or an explicit owner-approved fixture/scope decision; the implementation itself names the blockers at `test_sql_boundary.py:1562-1566`.
- All five fair RECONCILE-ORPHAN rows: current labels mark them `open_no_distinct_fair_entry` (for example `r5_row_labels.json:82-106`, `:134-158`); the validator rejects single-path evidence presented as fair at `owner_residual_r5.rs:179-184`. They need real fair-entry evidence or owner scope/reclassification.
- Both RESUME prepared_missing rows and both NOIO SIGKILL rows are pinned strict/open rows: `owner_residual_r5.rs:27-32`; the validator rejects their closure by this evidence class at `:182-184`. The labels mark prepared missing as `open_unconstructible_public_scanner`/`open_no_distinct_fair_entry`: `r5_row_labels.json:4-55`; NOIO rows are `open_strict_pre_invocation_unavailable`/`open_no_distinct_fair_entry`: `:316-367`. They need new truthful evidence seams or owner scope/reclassification.

##### B. Invalidated OD-8 TOKEN rows — 3

Rows: `C2.TOKEN.single_entry_shared_spine.settle_replay`, `.malformed_response`, and `C2.TOKEN.fair_entry_shared_spine.domain_error` (`final_validation_analysis.json:74-76`).

- W21 invalidated the waiver premise and intentionally reopened exactly these rows: `report.md:42-50`; `repin_authorization.txt:10-13`, `:29` says they revert to open/ordinary-evidence-only status and no new waiver is created.
- W22 ordinary repair evidence covers only the two fair rows `fair_entry...settle_replay` and `fair_entry...malformed_response`: `bindings_token_repair.rs:17-31`; it does not close the three still-open rows.

Closure routes: ordinary same-entry behavioral evidence for `single settle_replay` and `fair domain_error`; for `single malformed_response`, either ordinary evidence if exact behavior is now aligned or a new owner-approved repair/waiver/scope decision if the stricter Rust divergence is intentional.

##### C. Non-stats R3/C3 carry-forward rows — 2

Rows: `C2.RESUME.single_entry_shared_spine.host_only_business` and `C2.RESUME.fair_entry_shared_spine.host_only_business` (`final_validation_analysis.json:70`, `:72`). Both are R3 rows in residual scope: `owner_residual_scope.json:1368`, `:1385`.

- The R3 artifact itself says `c2_closure_effect:"none_relocation_is_not_closure"` and the limitation “relocation is a C3 carry-forward obligation and closes no C2 row”: `cases_owner_residual.rs:183-192`, `:208-211`.
- The validator maps `relocated_c3_carry_forward` to outcome `relocated_c3_not_closed`, not closure: `owner_residual_rulings.rs:1937-1942`, and reports `r3_relocation_is_not_c2_closure:true`: `:1975-1979`.

Closure route: under current semantics they cannot close C2 by relocation. They need either ordinary in-C2 evidence or an owner/plan amendment that precisely redefines how C3 carry-forward rows count, followed by gate/validator changes.

##### D. STATS rows — 4, also R3-scoped

Rows: single/fair × `empty_sweep_no_action_progress`, `manual_ids_union_sort` (`final_validation_analysis.json:95-98`). Residual scope marks all four R3: `owner_residual_scope.json:1402`, `:1419`, `:1436`, `:1453`.

- Existing characterization says the exact Python no-action witness is scheduler pass action-progress, while Rust C2 exposes only RoundStats progress; the exact union is multi-scope scheduler aggregation absent from Rust C2: `cases_w7.rs:2500-2515`.
- Therefore they share the R3 blocker: C3 relocation/carry-forward is not C2 closure under current semantics. Closing them requires owner/plan amendment or truthful new C2-visible evidence, not just the existing R3 registry.

##### E. OWNER other_scope rows — 6 owner/design/typestate or ordinary-evidence rows

Rows: single/fair × `other_scope_prepare/release/inspect` (`final_validation_analysis.json:89-94`).

- They are R4 ordinary-behavior rows, not owner-ruling closure candidates: residual scope gives R4 `cap:0`, no allowed dispositions, and lists these six under `ordinary_behavioral_rows`: `owner_residual_scope.json:3944-3964`.
- The first owner signoff authorized minimal product repair followed by behavioral tests for OWNER other-scope divergences: `owner_ruling_signoff.txt:16-18`; the residual signoff says current fail-closed semantics are approved but ordinary behavioral evidence must still be bound: `owner_residual_signoff.txt:11`.
- Closure route: implement/authorize the necessary product/design packet and bind ordinary behavioral tests for each entry/operation, or obtain a new explicit owner scope amendment. Typestate/compile absence cannot close them.

#### Hypothesis 3 — R3 scope blocker: CONFIRMED

R3 relocation is intentionally not C2 closure in both artifact text and validator outcome (`cases_owner_residual.rs:191`, `:208-211`; `owner_residual_rulings.rs:1939-1942`, `:1977`). The plan’s acceptance algebra still requires `12/12,23/23,798/798,516/516,4488/4488` with zero UNBOUND: `docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md:88`; A6/A7 require the exact L2/L3/handoff contract without broadening claims: `:89-90`. Therefore R3 rows need an owner/plan amendment or real in-C2 evidence; no amount of C3 carry-forward registration alone closes them.

#### Owner signoff scope and required amendment

- The first signoff’s context was already `incomplete_open`; its rulings are limited to residual rows and do not authorize network, real provider, live PostgreSQL lifecycle, commit/push, frozen-file drift, compile-only evidence, or weakening tests: `owner_ruling_signoff.txt:6`. It requires row closures to cite signoff and machine-reviewable evidence: `:36`.
- OD-2 authorizes relocation to later pgembed/PG18 L3 SQL evidence and allows that evidence to count for C2 required rows: `owner_ruling_signoff.txt:12-14`. OD-3 authorizes minimal repair plus behavioral tests: `:16-18`. OD-8’s old waiver is at `:32-34` but was later invalidated by W21/W22 (`repin_authorization.txt:29`).
- The residual signoff says all R1-R5 answers are dispositions/authorizations only, not evidence, and same-run evidence is still required: `owner_residual_signoff.txt:3`. R3 is relocation to C3: `:9`; R4 still requires ordinary behavioral evidence: `:11`; R5 closure is accepted through the single authorized L3/PostgreSQL lifecycle plus same-run journal/recovery evidence “where applicable”: `:13`.
- Neither signoff authorizes PASS despite `incomplete_open`, nor says owner-ruling closures must permanently suppress PASS. A further owner decision is required for the top-level acceptance form. Separately, the plan says L3 is exactly one PG18 lifecycle and forbids a second PG18 touch: `docs/plans/v25-m1-c2-shared-worker-spine-plan-2026-11-29.md:298`; because the historical lifecycle already exists and is not R5 replacement evidence, the owner/coordinator must explicitly confirm the replacement/superseding lifecycle authority and final candidate identity before running it.

#### Oracle/design context, not implemented fact

- The exact user-supplied main-checkout Oracle path `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-chat-2026-11-30-210316-new-chat-b0ac59-3e87.md` did not exist; the same filename existed inside this worktree and was read. Both lanes completed (`prompt-exports/oracle-chat-2026-11-30-210316-new-chat-b0ac59-3e87.md:14-17`, `:140`).
- Accepted Oracle claims after code verification: the zero-count algebra is an independent blocker (`oracle-chat...:64-74` and `:126-130`); R5 machinery is not replacement evidence (`:118-119`); the L2 path hardcodes handoffs closed false (`:69`, `:130`); R3 relocation is not C2 closure (`:123-124`).
- Rejected/overbroad Oracle claims: the primary lane’s suggestion that the open RESUME non-prepared rows are “likely digest_mismatch” is wrong; the actual open rows are `host_only_business` (`final_validation_analysis.json:70`, `:72`). Any unqualified claim that L3 handoffs are not discharged is also too broad: the scoped historical SQL-boundary receipt marks both `discharged_for_c2_scope` (`l3_sql_boundary/report.md:5-12`); what is missing is final-C2 consumption/integration and R5 replacement evidence.
- The newer concrete R5 design itself states the expected end state remains `incomplete_open` even if all 14 rows close: `oracle_r5_concrete_hostdb_implementation_20261130.md:31-34`. Its file-impact and implementation-order sections are design requirements, not evidence of implementation: `:177-198`. It also requires post-run bindings outside the frozen tree, validation against archived evidence, and negative fixtures asserting incomplete_open even for complete bindings: `:169-175`. Current implementation does not satisfy that design because the binding file is absent, templates are placeholders, and `rows_closed` is hardcoded zero.

#### Minimal chain of blockers in priority order

1. **Owner-contract/gate-algebra blocker:** decide and encode how validated owner-ruling closures can count toward C2 acceptance. Today they close ledger rows while forcing `closure_complete=false`/`final_complete=false`; Rust and Python also disagree on the meaning of full closure. This is the top blocker because it persists even after all evidence is produced.
2. **Independent hardcoded completeness blockers:** owner-isolation and external-I/O are unconditional `incomplete_open`/false, and L2 hardcodes `l3_handoffs_closed=False`. These must be evidence-derived and integrated with the L3 receipt before any acceptance is possible.
3. **Replacement-L3/R5 evidence blocker:** run the explicitly authorized replacement PG18 lifecycle only after freeze/authorization, generate real post-run bindings, validate them offline, and integrate them into the ledger. Current R5 code is scaffolding plus negative controls, not evidence; at most two single orphan variants have execution machinery, while manual/terminal/corrupt, all fair, prepared_missing, and strict NOIO rows need missing implementation or owner scope decisions.
4. **Scope blocker for R3/stats rows:** relocation to C3 is currently defined as not C2 closure. Either amend the owner/plan acceptance contract and validators or produce admissible in-C2 evidence.
5. **Ordinary implementation/evidence gaps:** close invalidated TOKEN rows with ordinary evidence or new owner rulings; close OWNER other_scope rows through authorized product/design repairs plus ordinary behavioral bindings.

#### Smallest lawful next actions

1. Ask the owner one narrow batch: acceptance form for validated owner-ruling closures; exact treatment of R3/C3 carry-forward rows; disposition of strict/fair/unconstructible R5 rows; whether the replacement PG18 lifecycle supersedes the historical receipt and what exact candidate/tree digest it binds; whether OWNER other_scope rows get a product-repair packet or scope amendment.
2. Before any lifecycle run, align Rust/Python/gate algebra on paper and in validators: owner-count semantics, Python closure recomputation, owner-isolation/external-I/O evidence derivation, L3 receipt consumption, and final acceptance receipt shape.
3. Complete offline evidence and implementation gaps first (TOKEN ordinary bindings, OWNER behavioral evidence or owner-approved scope decision, R5 missing recipes/bindings generation). Do not run PostgreSQL or set `V25_C2_L3_DRIVER` until the replacement lifecycle authority is explicit.
4. Only then freeze the candidate, run the single authorized replacement PG18 lifecycle, generate/validate real post-run bindings, run final seed0/seed25, and preserve honest `incomplete_open` unless the owner-amended acceptance contract is fully satisfied.


### Oracle reconciliation

Two Oracle lanes completed (`claude-opus-5-5`, `gpt-6.2-sol`). Material claims were checked against the code and artifacts:

- Accepted: both lanes identify three independent blocker classes — incomplete evidence, owner/scope gaps, and acceptance-algebra/gate-design blockers. Verified in `evidence.rs:883-891`, `:1471-1485`, `:1240-1278`, `test_c2_contract.py:2255-2259`, and the R5 files.
- Accepted: the zero-owner-ruling-count rule is an independent mathematical blocker even after row closure, because rows closed through owner dispositions still increment owner-ruling counts. Verified in `evidence.rs:619-646`, `:883-891`, `:1479-1480` and `owner_rulings.rs:2038`.
- Accepted: Rust and Python disagree on closure semantics once counts are full: Python recomputes closure from counts/zero-UNBOUND only, while Rust adds owner-count vetoes. Verified in `test_c2_contract.py:735-850` against `evidence.rs:883-891`.
- Accepted: hardcoded negatives independently prevent acceptance: owner-isolation is always `incomplete_open`, external-I/O is always `no_unauthorized_external_io:false` in the negative-proof sense, and L2 hardcodes `l3_handoffs_closed=False`. Verified in `evidence.rs:1240-1278` and `test_c2_contract.py:2255-2259`.
- Accepted with precision: R5 machinery exists but is not replacement evidence. `owner_residual_r5_bindings.json` is absent; `validate_current_postrun_bindings` returns `rows_closed:0` on every path; fair/strict rows are rejected by this evidence class. Verified in `owner_residual_r5.rs:370-382`, `:22-32`, `:184-188`.
- Rejected/overbroad: the first lane’s suggestion that open non-prepared RESUME rows are likely `digest_mismatch`; actual open rows are `host_only_business`. Also rejected any unqualified claim that L3 handoffs are not discharged: the historical scoped handoffs are discharged-for-C2-scope, but they are not final-C2/R5 replacement evidence and are not consumed by `test_c2_contract.py`.
- Unresolved/not evidenced here: the exact closure route for all 127 UNBOUND branches. Current evidence proves branch closure remains a major additional gap, but this investigation did not produce a complete branch-by-branch route table.

## Investigation Log

### Phase 1 - Initial triage
**Hypothesis:** The blocker is acceptance-algebra/owner-ruling semantics rather than a simple failing behavioral test.
**Findings:** W21 report says final seed0/seed25 exit 0, no behavioral `cases_*` panic, closure bytes equal, but final ledger state remains `incomplete_open` and replacement PG18 lifecycle was not executed.
**Evidence:** `prompt-exports/v25-m1-c2-g0-s0a-20261129-01/evidence/w21_reconcile/report.md`.
**Conclusion:** Needs more investigation.

## Root Cause

C2 cannot PASS for a layered set of causes, not because the latest dual-seed behavioral run is red:

1. **The acceptance algebra is self-defeating and not owner-approved.** Owner-ruling dispositions are allowed to close ledger rows, but `closure_complete` and `final_complete` require both owner-ruling closure counts to remain zero. Any use of the owner-approved disposition path therefore makes plain PASS mathematically unreachable. No owner signoff found in this investigation authorizes that consequence; the signoffs authorize row dispositions and demand machine evidence.
2. **The Rust and Python gates do not implement the same completion predicate.** Rust adds owner-count vetoes; Python recomputes closure from exact counts and zero UNBOUND only. If the ledger ever reaches full counts with owner-ruling closures, the gates can disagree and fail closed rather than produce a coherent verdict.
3. **Independent hardcoded incomplete outcomes remain even if all rows close.** Rust owner-isolation and external-I/O sections are unconditional incomplete/false-negative-proof sections, and the L2 receipt hardcodes `l3_handoffs_closed=False` rather than consuming a passing final SQL/L3 receipt.
4. **Real evidence obligations remain open.** Exactly 29 case rows remain UNBOUND, with additional unbound branches/refs/rollups. R5 replacement lifecycle evidence has not been produced; current R5 code is preparation/scaffolding and validators, not closure evidence. The three invalidated OD-8 TOKEN rows and six OWNER other_scope rows still need ordinary evidence or new owner decisions.
5. **Some rows currently have no lawful C2 closure route.** R3 relocation to C3 is explicitly not C2 closure. R5 cannot close fair rows, strict prepared_missing/NOIO rows, and currently unimplemented manual/terminal/corrupt orphan variants without new implementation, truthful evidence seams, or owner scope amendments.

Therefore the correct terminal statement today remains `incomplete_open`. Green seed0/seed25 behavioral evidence is necessary evidence, but it is not sufficient for C2 PASS or acceptance.

## Recommendations

1. **Ask the owner for one narrow decision batch before further lifecycle spending:**
   - whether validated owner-ruling closures may count toward C2 acceptance, and in what top-level form (`pass`, a named qualified completion state, or continued `incomplete_open`);
   - how exact R3/C3 carry-forward rows are accounted for without falsely claiming C3 completion or C2 behavioral closure;
   - disposition of strict/fair/unconstructible R5 rows and unimplemented orphan variants;
   - whether one replacement PG18 lifecycle is authorized to supersede the historical scoped L3 receipt, and exactly which frozen candidate/tree digest it binds;
   - whether OWNER other_scope rows receive product repairs plus ordinary behavioral evidence or a new scope amendment.
2. **Align the gate contract before running the replacement lifecycle.** Make Rust and Python compute the same closure predicate; decide how owner-counted rows are represented; replace hardcoded owner-isolation/external-I/O outcomes with evidence-derived results; and implement explicit consumption of the final L3 receipt/handoffs instead of `l3_handoffs_closed=False`.
3. **Complete offline evidence first.** Produce ordinary bindings for the invalidated TOKEN rows where behavior is now aligned; implement/authorize the OWNER other_scope evidence packet; finish missing R5 recipes or obtain owner scope decisions; preserve negative fixtures and fail-closed validation.
4. **Only after owner authorization and gate alignment:** freeze the candidate, run the single authorized replacement PG18 lifecycle, archive before teardown, generate real post-run bindings, validate from the archive, then run final seed0/seed25 against the same candidate.
5. **Do not claim** C2 PASS, acceptance, M1-SQL, M1-LANGUAGES, or full handoff discharge from green behavioral tests, historical scoped L3 attestation, templates, labels, signoffs, or synthetic fixtures.

## Preventive Measures

- Encode owner-acceptance semantics as an explicit owner-approved contract before implementing closure machinery; do not let conservative implementation defaults silently become acceptance policy.
- Add a negative gate fixture that detects divergence between Rust ledger closure and Python recomputation before full-count closure is reachable.
- Treat hardcoded `incomplete_open`/`false` acceptance sections as completion blockers with explicit tracking IDs, not as implicit permanent states.
- Separate three concepts in every report: row closure, behavioral evidence sufficiency, and top-level acceptance eligibility.
- For lifecycle evidence, bind the exact frozen candidate/tree digest and archive artifacts before teardown; labels, templates, and rehearsals must remain visibly marked as non-evidence.
