# v26 W7 Implementation Independent Review

日期：2026-12-08

## Reviewed source and authoritative run

- Plan: `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md`
  - SHA-256: `9cd2e3a4cbb2820ad99eda055dac0b1a412e2c9f74cd804bdc0e05237b22b597` (matches the amended plan review baseline).
- Prior plan review: `docs/reviews/v26-w7-amended-deep-plan-review-2026-12-08.md`.
- Run: `w7-20261207T184459Z-63364x27fa79`.
- Evidence: `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/`.
- Summary SHA-256: `b8b7c3acb9ff707f30a51f3f0fc373ce61974829c5ba677ef65f09c7266d37b3` (independently recomputed and matched).
- Handoff: `v26/w7/handoff/w7-20261207T184459Z-63364x27fa79.json`.
  - Handoff `summary_sha256` matches the summary bytes above.
- Reported result: `PASS`, 44/44, `engine_new_count=1`, `protected_inputs_stable=true`, `production_authorized=false`, `w7_release_created=false`.

This is an implementation/evidence review, not the earlier plan review. I did not implement W7. I performed mechanical/read-only inspection only: no authoritative gate, Cargo test/build, database operation, or evidence-producing command was run. No source, plan, evidence, or handoff was modified. This review file is the only file written.

## Verdict

**FAIL**

Closeout must not proceed for this exact source/run. The summary's 44/44 count is arithmetically present, but the gate does not enforce the full declared matrix, one required dependency revalidation is absent, and the authoritative evidence contains positive outputs that disagree with the declared fixture oracles. A corrected source/fixture baseline requires a fresh authoritative run and a fresh exact-source/run review; the current evidence must be preserved rather than rewritten.

## Blocking findings

### B1 — Positive committed outputs disagree with the declared output oracles, and the gate never checks them

**Source/evidence:**

- `v26/w7/fixtures/inputs.json:1` declares `expected_chain_*` output bytes for the positive fixtures.
- `v26/w7/vectors/matrix.json:1` binds those oracles to W7-P01, W7-P02, W7-P05, W7-P06, W7-P07, and W7-P08 through `expected.step_outcomes.final_output`.
- `v26/w7/run_checks.py:178-223` evaluates status, step count, receipt counts, replay validity, and selected failure classes. It never reads `expected.step_outcomes.final_output` or `expected.step_outcomes.intermediate_output`.
- `v26/w7/run_checks.py:56-71` only requires an `assertions` object to exist; it does not evaluate the assertions.

Mechanical comparison of the committed evidence against the fixture selected by each matrix case found:

| Case | Declared oracle source | Actual output SHA-256 | Declared expected SHA-256 | Result |
|---|---|---|---|---|
| W7-P01 | `w7-input-basic.expected_chain_c17_cpp20` | `30f965a891b506caa8b91bcda6702009a4d09eb2588bc71b710e2f0fa836885e` | `b78444d42cb1f682fe13423bf280e907fcee160392f98bad1d64f5feb2167a0d` | mismatch |
| W7-P02 | `w7-input-basic.expected_chain_cpp20_c17` | `6d43d77b6e830a6341fc30980bb314efaca25e2ea499e75fb04b48c9763beed8` | `4cb37d0b5483a6028ea952cba95bfa0d4e1d7a37e71a1fe5076212f433b2899f` | mismatch |
| W7-P05 | `w7-input-utf8.expected_chain_c17_cpp20` | `2189b0f98ff7db6eb7b3a98f95a27d9748d68e89bb18202b249305db8871d295` | `0114c4a177d397da9cd99b4c84e8ef8a62c7fbc69284b9a8282738cc24223709` | mismatch |
| W7-P06 | `w7-input-simd32.expected_chain_c17_cpp20` | `4380809b5dfc2dbbed6e979488dfc65b1325006465a9d2190981cb7577650f9a` | `61e468846c992b3068a9b6161d7c43c03d65265a8beadf6ed423eccb4abee158` | mismatch |
| W7-P08 | `w7-input-boundary16.expected_chain_c17_cpp20` | `61e468846c992b3068a9b6161d7c43c03d65265a8beadf6ed423eccb4abee158` | `4380809b5dfc2dbbed6e979488dfc65b1325006465a9d2190981cb7577650f9a` | mismatch |

W7-P07 matched its declared boundary-17 oracle. The W7-P06 and W7-P08 expected hashes are exchanged relative to the committed outputs, which is direct evidence that the fixture oracle mapping is not reliable. W7-P01/W7-P02 also differ at a payload byte (`0a` actual versus `0c` declared).

The affected evidence records are:

- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/cases/W7-P01.json:1`
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/cases/W7-P02.json:1`
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/cases/W7-P05.json:1`
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/cases/W7-P06.json:1`
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/cases/W7-P08.json:1`

**Why blocking:** The plan requires consistent pin/artifact/input/output identity and positive dual-language chain evidence (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:124-128`, `:183-187`). A PASS that does not compare the actual output to the declared oracle cannot establish that property. The current evidence affirmatively contradicts five declared positive oracles.

**Minimal correction:** Derive the correct oracle bytes from the immutable W6 corpus/specification rather than copying observed output, correct the fixture-to-oracle mapping, and make the gate enforce every declared intermediate/final output and every matrix assertion. Then preserve this run and perform a fresh authoritative run and review.

### B2 — Required W3 dependency-risk preflight/revalidation is absent

**Source/evidence:**

- The plan requires W7 to record W3 handoff, summary, and relevant source hashes, re-prove direct W3-dependent dimensions in the W7 scratch harness, and fail closed if that cannot be established (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:82-91`).
- `v26/w7/run_checks.py:302-313` defines protected inputs only for W7, W6 fixtures, and registry-referenced files. It contains no W3 handoff, summary, or source.
- `v26/w7/run_checks.py:538-554` builds the summary from that same protected-input set.
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/summary.json:1` contains zero W3 source/handoff/summary hashes.
- Mechanical search found zero W3 references in `v26/w7/run_checks.py` and no W3 preflight artifact in the run evidence.

The W7 cases do exercise zero-import success, trap, budget failure, and backend survival, but that is not the required W3 provenance/preflight and does not satisfy the plan's explicit fail-closed dependency disposition.

**Why blocking:** The user-requested review explicitly requires W3 dependency risk to be revalidated fail-closed. Treating W7-local runtime observations as sufficient while omitting the mandated W3 hash/preflight record leaves a required plan obligation unimplemented.

**Minimal correction:** Add a fail-closed W3 preflight that records the exact W3 handoff, summary, and relevant source hashes without treating W3 `RESULT PASS` as authority; explicitly map and re-prove each direct dependency in W7; retain production epoch, hard wall-clock, host import, nesting/reentry, crash recovery, and multi-backend dimensions as forbidden. Include those hashes and results in protected evidence, then run a fresh authoritative gate.

### B3 — W7-L08 does not inject or test unknown-after-commit behavior

**Source/evidence:**

- `v26/w7/vectors/matrix.json:1` declares W7-L08 as `transport_unknown_after_commit`, expecting `unknown_not_retried`, `auto_retry_count=0`, `guest_calls=2`, one effect, one receipt, and reconciliation of the original execution ID.
- `v26/w7/run_checks.py:470-481` implements W7-L08 only as: require the ordinary chain response to be `committed`, then count one receipt for its execution ID.
- No transport-unknown fault is injected, no post-commit response loss is simulated, no retry decision is observed, and no guest-call count is checked.
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/cases/W7-L08.json:1` is therefore just a normal two-step committed chain plus a receipt count. It contains no unknown outcome, reconciliation operation, or retry observation.

**Why blocking:** This is a required adversarial control for the plan's “unknown not retried” invariant (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:69-70`, `:127-128`, `:186-187`, `:294`). A normal successful commit cannot prove unknown-after-commit handling.

**Minimal correction:** Implement an explicit post-commit transport-unknown injection followed by reconciliation using the original execution ID and committed receipt/envelope. Record the unknown observation, reconciliation result, `auto_retry_count=0`, `guest_calls=2`, and exactly one effect/receipt. Do not re-execute the guest or write a second effect/receipt. Run a fresh authoritative gate.

### B4 — The 44/44 result is count-based, not exact matrix/assertion reconciliation

**Source/evidence:**

- `v26/w7/run_checks.py:56-71` validates only matrix length, family counts, unique IDs, allowed scope names, and the presence of `expected`/`assertions` objects.
- `v26/w7/run_checks.py:528-536` declares PASS when there are 44 result records and no recorded failures. It does not compare the case IDs or outcomes against all matrix expectations/assertions.
- Several recorded PASS cases do not perform their declared probes:

| Case | Declared control | Actual implementation/evidence |
|---|---|---|
| W7-W02 | relative `../`, absolute path, and symlink-child confinement probes (`v26/w7/vectors/matrix.json:1`) | `v26/w7/run_checks.py:285-290` tests only `../escape.json`; evidence `cases/W7-W02.json:1` says only “path escape rejected.” |
| W7-L07 | deny access to registry, W6 artifacts, and cwasm during replay (`v26/w7/vectors/matrix.json:1`) | `v26/w7/run_checks.py:452-468` runs the same stdin-only replay as W7-L05/L06; it never installs the declared deny paths or records registry unavailability. |
| W7-F04 | backend alive after each fault, final positive committed, zero residual rows (`v26/w7/vectors/matrix.json:1`) | `v26/w7/run_checks.py:490-499` performs only a final `SELECT 1`; `cases/W7-F04.json:1` contains no per-fault survival or residual-row evidence. |
| W7-CLI02 | duplicate `$.attempt` in a valid W7-P01 request (`v26/w7/vectors/matrix.json:1`) | `v26/w7/run_checks.py:258-259` sends two `schema_version` members; `cases/W7-CLI02.json:1` confirms the duplicate is `schema_version`, not `attempt`. |
| W7-CLI04 | expected class `raw_mode_rejected` (`v26/w7/vectors/matrix.json:1`) | `v26/w7/run_checks.py:262-272` accepts any exit-2 CLI-error document; `cases/W7-CLI04.json:1` records class `usage`, not `raw_mode_rejected`. |
| W7-F03 | two-attempt trap-then-fresh-success evidence with three guest attempts (`v26/w7/vectors/matrix.json:1`) | `v26/w7/run_checks.py:394-404` checks the retry in memory, but `:441-443` writes only the first trap response to `cases/W7-F03.json`; the retry response is absent from both that case file and `harness-log.json` case results. |

The 44 case files and 44 harness-log result records do exist, and their recorded statuses are all `pass`. However, the missing probes and unenforced assertions mean the count does not establish the exact 44-case contract.

**Why blocking:** The authoritative gate is the sole basis for the reported PASS. A gate that marks cases PASS without executing their declared adversarial controls or checking their expected outcomes is not a valid reconciliation of the reviewed plan/matrix.

**Minimal correction:** Implement a complete, case-ID-aware evaluator for every matrix `expected` and `assertions` field; execute each declared probe (including absolute/symlink paths, registry denial, per-fault backend survival, duplicate `$.attempt`, and exact CLI classes); and persist the retry/control observations needed to substantiate each PASS. Preserve the 44-case count and fail on missing, duplicate, unexpected, or unevaluated cases. Run a fresh authoritative gate.

### B5 — Protected-input before/after hash records are not persisted

**Source/evidence:**

- `v26/w7/harness/runner.py:68-83` can compute before/after protected-input hash dictionaries.
- `v26/w7/run_checks.py:325` keeps the before dictionary only in process memory; `:522-524` compares it with a newly computed after dictionary.
- `v26/w7/run_checks.py:538-554` persists only the boolean `protected_inputs_stable` and the post-run `source_hashes` map. It never writes the before dictionary, the after dictionary, or a per-path before/after comparison.
- `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/summary.json:1` and `harness-log.json:1` contain no persisted before/after protected-input records.

The 33 post-run source hashes do match current bytes, but that is a different check: it cannot independently establish what the bytes were before the run or that the gate compared the same path set before and after.

Relatedly, the SQL fault-injection code computes post-rollback effect/receipt counts (`v26/w7/run_checks.py:408-417`) but W7-L02/W7-L03 evidence files persist only `failures: []` and the in-memory chain response, not the observed zero counts or injection outcome. The rollback implementation is mechanically sound, but the authoritative evidence does not retain the observations needed to audit it.

**Why blocking:** The plan requires protected-input before/after hashes as run evidence (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:190`, `:248`). A boolean assertion without the underlying before/after records is insufficient for exact-run verification.

**Minimal correction:** Persist canonical before and after protected-input hash maps (including path, length, and SHA-256), the compared path set, and the equality result. Persist the SQL fault-injection observations and post-rollback row counts as well. Run a fresh authoritative gate and preserve this run unchanged.

## Checks that passed or were not blocking

1. **Host-mediated invoke:** PASS. `v26/w7/src/chain.rs:448-515` executes A and B sequentially through the host; `v26/w7/src/chain.rs:277-302` delegates each attempt to the zero-import integration adapter. The adapter creates a fresh `Store` and empty `Linker` and performs one typed call (`v26/integration/host/src/adapter.rs:1783-1827`, `:1904-1941`). No guest import table, callback registration, nested/reentry path, or threaded fiber is present. Request parsing also forbids nonzero nesting and host-SQL budgets (`v26/w7/src/model.rs:283-297`).
2. **Replay boundary:** PASS at source level. `v26/w7/src/ledger.rs:306-405` consumes only `Receipt` and `Envelope`; it performs no filesystem, registry, current-pin, clock, ledger, guest, effect, or receipt operation. `v26/w7/sql/w7.sql:58-81` defines a read-only receipt/envelope-only view. The weak W7-L07 denial probe is covered by B4, not by a discovered replay read.
3. **Pin authority and ordered digest:** PASS. Authority is separate from request bytes (`v26/w7/src/chain.rs:82-88`; `v26/w7/src/main.rs:89-95`, `:170-176`). `v26/w7/src/pin.rs:6-44` fails closed on identity mismatch, epoch zero, inactive status, and ordered A/B digest mismatch. The formula is exactly SHA-256 of canonical JSON containing `artifact_digests:[A,B]` and `schema_version:"v26-w7-chain-artifact-set-v1"`. Both fixture chain-set digests were independently recomputed and matched.
4. **Engine/freshness/duplicate semantics:** PASS at source and observed-evidence level. `v26/w7/src/chain.rs:610-658` creates one `HostRuntime` per batch. Each step delegates to fresh Store/Instance creation. Trap/budget failures do not enter the committed-execution set; duplicate-after-commit is rejected before guest execution (`:615-639`). Identical A/B artifacts are rejected before guest admission (`:413-435`). Mechanical inspection found 26 unique Store IDs and 26 unique Instance IDs among committed two-step cases.
5. **Atomic effect/receipt and bypass constraints:** PASS at source/SQL level. `v26/w7/src/ledger.rs:145-199` invokes the write callback before mutating in-memory authority. `v26/w7/run_checks.py:130-166` wraps effect and receipt inserts in one transaction with rollback. `v26/w7/sql/w7.sql:23-52` enforces unique execution/effect/receipt identities and the receipt-to-effect FK. W7-L02/W7-L03 exercise rollback and W7-L04 probes a receipt without an effect. The missing general assertion reconciliation remains B4; unknown-after-commit remains B3.
6. **W4/W5 inverse exclusion and open gaps:** PASS. `v26/w7/src/ledger.rs:12-17` and `v26/w7/sql/w7.sql:83` explicitly exclude inverse ledger/replay. Summary and handoff carry all 13 open gaps (`V26-INT-MISS-01..05`, `W6-MISS-02..09`) without marking them pass.
7. **Evidence writer and protected inputs:** Writer confinement/O_EXCL/mode mechanisms PASS inspection (`v26/w7/harness/evidence.py:45-104`; handoff `v26/w7/run_checks.py:559-574`). The run directory is 0700 and summary is 0600. All 33 post-run `source_hashes` entries match current bytes. Persisted before/after protected-input evidence is **FAIL** under B5; W7-W02's incomplete probe coverage is B4.
8. **Handoff truthfulness / authorization boundary:** PASS. Summary and handoff both state `production_authorized=false` and `w7_release_created=false`; the handoff status is `gate_green_pending_independent_review`. SQL creates no roles, GRANTs, RLS, production executor rights, or inverse authority. No production/C1/C4/P0/P1/W7-release claim is made.
9. **Run inventory and unrelated dirty files:** PASS for current inclusion/staging state. The W7 evidence root contains only the reviewed run; no W7 red run was found to overwrite. No paths are staged. Dirty files outside W7 remain outside the W7 summary/handoff and were not modified by this review. Prior integration evidence was not used as W7 PASS evidence.
10. **Exact 44-case result:** FAIL as a semantic reconciliation. There are exactly 44 matrix cases, 44 case files, and 44 harness-log results with recorded `pass`; however B1-B5 prevent treating that as a valid exact 44-case PASS.

## Closeout disposition

Do not write closeout artifacts that assert this run is accepted, do not stage/commit it as a completed milestone, and do not create or imply a W7 release. Preserve the current run and handoff unchanged. Address B1-B5, produce a fresh authoritative run under the corrected exact source, and obtain a new independent review before closeout may proceed.

**Final verdict: FAIL**

Review file: `docs/reviews/v26-w7-implementation-review-2026-12-08.md`
