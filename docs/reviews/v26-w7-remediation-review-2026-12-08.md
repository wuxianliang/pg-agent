# v26 W7 Remediation Independent Review

日期：2026-12-08

## Exact source and run reviewed

- Plan: `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md` (318 lines; the unchanged amended baseline).
- Prior plan review: `docs/reviews/v26-w7-amended-deep-plan-review-2026-12-08.md`.
- Prior FAIL implementation review: `docs/reviews/v26-w7-implementation-review-2026-12-08.md`.
- Fresh run: `w7-20261207T190326Z-86580xf44c17`.
- Evidence: `v26/w7/evidence/w7-20261207T190326Z-86580xf44c17/`.
- Summary SHA-256 independently recomputed: `be9f7d14a4551132633800723df8a7f6b2032b2f86f28c77a4e372ff64a4f5ad` (matches the supplied digest and the fresh handoff).
- Handoff: `v26/w7/handoff/w7-20261207T190326Z-86580xf44c17.json`.
- Reported/observed result: `PASS`, 44/44, `engine_new_count=1`, `protected_inputs_stable=true`, `production_authorized=false`, `w7_release_created=false`.
- All 48 summary `source_hashes` entries were independently recomputed and match current bytes. They also equal the persisted protected-input `after` SHA-256 map.

This was a source/evidence review only. I did not implement W7 and did not run the authoritative gate, Cargo commands, PostgreSQL operations, or any evidence-producing command. I modified no source, plan, evidence, or handoff; this review file is the only file written.

## Verdict

**FAIL**

Closeout must not proceed for this exact source/run. B1, B3, and B5 are substantively repaired, but B2 is not: the required pre-guest invalid-budget dependency remains unproved. B4 is also not fully repaired: the CLI branch never invokes the assertion evaluator, so its 24 declared assertions remain unenforced. The exact 44 IDs and 44 recorded `pass` statuses are real, but they do not close the reviewed gate contract.

## Disposition of prior blockers

### B1 — FIXED for the declared output oracles

- `v26/w7/run_checks.py:194-205` now resolves each declared intermediate/final oracle and compares actual bytes, not hashes alone.
- `v26/w7/run_checks.py:245-258` resolves fixture base64/hex references.
- `v26/w7/vectors/matrix.json` now maps W7-P06 to `w7-input-boundary16` and W7-P08 to `w7-input-simd32`; both also declare the corresponding intermediate oracle.
- Independent recomputation matched every fresh positive final output to its selected fixture oracle:

| Case | Actual/declared SHA-256 |
|---|---|
| W7-P01 | `30f965a891b506caa8b91bcda6702009a4d09eb2588bc71b710e2f0fa836885e` |
| W7-P02 | `6d43d77b6e830a6341fc30980bb314efaca25e2ea499e75fb04b48c9763beed8` |
| W7-P05 | `2189b0f98ff7db6eb7b3a98f95a27d9748d68e89bb18202b249305db8871d295` |
| W7-P06 | `4380809b5dfc2dbbed6e979488dfc65b1325006465a9d2190981cb7577650f9a` |
| W7-P08 | `61e468846c992b3068a9b6161d7c43c03d65265a8beadf6ed423eccb4abee158` |

The basic intermediate oracle also equals the immutable W6 `C16a.c17.bin` bytes. The prior P06/P08 exchange and P01/P02/P05 disagreements are gone. This finding does not extend to assertions outside the output-oracle branch; the CLI omission is B4 below.

### B2 — NOT FIXED: pre-guest invalid-budget rejection is missing

The plan requires W7 to re-prove “invalid budget 在 guest 前拒绝” in addition to trap/freshness, budget fail-closed, and backend survival (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:84-89`).

- `v26/w7/run_checks.py:419-437` records W3 hashes and correctly labels W3 historical observation as non-authoritative. Its direct dependency map contains only `zero_import_success`, `guest_trap_fresh_instance`, `budget_fail_closed`, and `backend_survival`; there is no invalid-budget/pre-guest dimension.
- The only mapped budget cases are W7-P14 and W7-P15 (`:431`). Fresh W7-P14 evidence has **one executed guest step** and stage `raw_outcome_classification`, despite its matrix expectation of `request_admission`; it is an input-bytes-limit failure after a guest call, not an invalid-budget rejection before a guest.
- Fresh W7-P15 likewise has one executed guest step and stage `raw_outcome_classification`; it is fuel exhaustion, not malformed/invalid budget admission.
- No W7 matrix case or gate probe supplies a malformed budget context and verifies rejection with zero guest calls. The host parser can emit `invalid_budget_context` (`v26/w7/src/model.rs:322-343`), but the authoritative matrix never exercises it.
- The persisted `w3-preflight.json` faithfully reflects this incomplete map and therefore does not establish the required direct dependency.

**Minimal correction:** Add a fail-closed W7 invalid-budget probe that rejects before any Store/Instance guest call, map it explicitly in the W3 preflight, and record zero guest calls plus the exact rejection class/stage in protected evidence. Preserve the 44-case accounting explicitly (either an internal probe like W7-F03's retry or a pre-gate matrix/plan amendment). Then perform a fresh authoritative run and review.

### B3 — FIXED

- `v26/w7/run_checks.py:673-704` explicitly models response loss after the SQL commit, discards the transport response, queries the original execution ID, and reconciles the committed receipt/envelope identity.
- The code records `auto_retry_count=0`, derives `guest_calls` from the single original two-step execution, checks exactly one effect and one receipt, and performs no second guest execution or second write.
- Fresh `cases/W7-L08.json` persists `fault=transport_unknown_after_commit`, `response_discarded=true`, the original execution ID, reconciled receipt ID/envelope SHA-256, `auto_retry_count=0`, `guest_calls=2`, and effect/receipt counts of 1/1.
- The evidence does not persist a separate `reconcile_original_execution_id` observation field, but the queried original execution ID, single receipt/envelope, and exact identity checks substantiate the declared reconciliation. This is an evidence-shape limitation, not a discovered retry or duplicate effect.

### B4 — NOT FIXED: CLI assertions are never evaluated

Exact case-ID reconciliation is repaired: `v26/w7/run_checks.py:795-804` checks result count, duplicate IDs, missing IDs, and unexpected IDs. Independent inspection found exactly 44 matrix IDs, 44 case files, and 44 harness-log results, all recorded `pass`.

The requested named sub-controls are also now real and persisted:

- W7-W02 executes relative-parent, absolute, and symlink-child probes (`v26/w7/run_checks.py:371-391`).
- W7-L07 runs under `sandbox-exec` with registry, W6 artifacts, and cwasm read denial (`:317-331`, `:644-668`); fresh evidence records `artifact_registry_unavailable=true` and a projection byte-identical to W7-L05.
- W7-F04 records backend survival after invalid request, budget exhaustion, and trap, per-fault residual counts, and a final positive 1/1 commit (`:716-749`).
- W7-CLI02 injects duplicate `$.attempt` (`:338-343`); fresh evidence records `duplicate_object_member ... attempt`.
- W7-CLI04 requires the exact `raw_mode_rejected` class (`:346-358`, `:753-760`); fresh evidence records that exact class.
- W7-F03 persists the fresh committed retry response and three total guest attempts (`:520-536`, `:579-605`).

However, the CLI branch at `v26/w7/run_checks.py:753-761` checks only CLI exit/schema/class. It never calls `evaluate_assertions`, unlike the batch/replay/writer branches. Each of W7-CLI01..04 declares six assertions (`effect_count=0`, `receipt_count=0`, `no_auto_retry=true`, `no_partial_write=true`, `replay_effect_delta=0`, `replay_receipt_delta=0`). Those 24 assertions have no observations and no evaluator result in the fresh CLI evidence; their `failures: []` means only that the CLI class check passed.

**Why blocking:** The prior B4 correction explicitly requires enforcement of every matrix assertion, not merely the expected CLI class. A malformed CLI request happens to exit before database work in this run, but the gate does not enforce that fact and would still pass if a future CLI path wrote an effect/receipt.

**Minimal correction:** In the CLI branch, construct explicit observations for all six declared assertions and pass them through `evaluate_assertions`; persist those observations with the case evidence. Then perform a fresh authoritative run and review.

### B5 — FIXED

- `v26/w7/harness/runner.py:68-77` computes path, length, and SHA-256 records.
- `v26/w7/run_checks.py:787-791` persists canonical `before`, `after`, `path_set`, and `equal` records and fails closed on inequality.
- Fresh `protected-inputs.json` contains 48 paths with matching before/after path sets and `length_bytes`/`sha256` records; all entries are equal. The summary's 48 post-run source hashes independently match current bytes.
- W7-L02/L03 persist the injected SQL fault and both post-rollback row counts in `control_observation.sql_fault` (`v26/w7/run_checks.py:537-547`); fresh evidence records zero effects and zero receipts for both injections.
- Non-blocking evidence-set note: `v26/w7/run_checks.py:403-416` does not include `v26/w7/fixtures/output-commitment-v1.json` in the protected path set, although W7-W04 checks `contract_hash_stable` at `:779`. That comparison can be vacuously true because both lookups are `None`. This does not change the reported 48-path stability result, but the file should either be protected or the assertion should reference the actual authoritative contract source in the next corrected source.

## Other required checks

| Area | Result | Evidence |
|---|---|---|
| Host-mediated invoke / no host imports | PASS | `v26/w7/src/chain.rs:448-515` performs sequential host A→B execution; `:277-301` delegates each step to the zero-import adapter. Lifecycle records `host_imports=false`; no guest import table, callback, or nested guest→host→guest path was found. |
| Self-contained replay | PASS | `v26/w7/src/ledger.rs:306-405` consumes only Receipt + Envelope and validates commitments/identity without registry, current pin, filesystem, clock, guest, or ledger access. `v26/w7/sql/w7.sql:58-81` is a non-updatable receipt/envelope-only projection. |
| Pin authority / ordered chain-set digest | PASS | Authority is a separate expected-pin input (`v26/w7/src/main.rs:83-95`). `v26/w7/src/pin.rs:6-44` fails closed and defines the ordered `[A,B]` canonical digest; fixture chain-set digests and fresh envelope identities match. |
| One Engine / fresh instances / duplicate semantics | PASS | `v26/w7/src/chain.rs:610-658` creates one HostRuntime per batch and rejects a committed duplicate before guest execution. Fresh evidence has one Engine identity; committed two-step cases have unique Store/Instance IDs. Failed attempts do not enter the committed-execution set. |
| Atomic SQL / no inverse authority | PASS | `v26/w7/run_checks.py:132-168` wraps effect+receipt in one transaction with rollback; `v26/w7/sql/w7.sql:23-52` enforces identity uniqueness/FKs, and `:83` excludes inverse ledger/replay. W7-L02/L03/L04 observations are persisted. |
| Open gaps | PASS | Summary and handoff retain all 13 gaps (`V26-INT-MISS-01..05`, `W6-MISS-02..09`) without promoting them to pass. Production catalog/executor, host imports, performance/RSS, fingerprint, toolchain independence, crash evidence, and related gaps remain open. |
| Handoff truthfulness | PASS | Fresh handoff is `gate_green_pending_independent_review`; its summary hash matches. Both documents state `production_authorized=false` and `w7_release_created=false`. No production/C1/C4/P0/P1/W7-release authority is claimed. |
| Evidence writer | PASS | O_EXCL, mode 0600, symlink/path confinement, and secret scanning remain implemented (`v26/w7/harness/evidence.py:45-104`). Fresh run inventory contains only the expected run artifacts and 44 case files. |
| Prior run preservation | PASS | `v26/w7/evidence/w7-20261207T184459Z-63364x27fa79/` still exists with 44 case files. Its handoff still matches its own preserved summary SHA-256. Neither prior run nor handoff was rewritten. |
| Unrelated dirty files | PASS for this review | Existing dirty/untracked paths outside W7 remain outside the fresh summary/handoff and were not modified. Nothing is staged. No closeout or commit was performed. |

## Closeout disposition

Preserve both runs and both handoffs unchanged. Correct the B2 invalid-budget dependency and B4 CLI assertion enforcement, then produce a fresh authoritative run under the corrected exact source and obtain another independent review. This review is a FAIL for `w7-20261207T190326Z-86580xf44c17`; it does not invalidate the preserved prior FAIL evidence and does not authorize closeout for the fresh run.

**Final verdict: FAIL**

Review file: `docs/reviews/v26-w7-remediation-review-2026-12-08.md`
