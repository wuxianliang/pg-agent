# V27 N5 Supabase Design Elevation — Final Independent Review

- Date: 2026-12-14
- Reviewer: independent read-only review agent
- Verdict: **FAIL**
- Reviewed state: current uncommitted N5 worktree, HEAD `d27bcce v27: correct provider error mapping to public closed set`

## 1. Verdict

**FAIL.** N5 must not be treated as complete, committed, or pushed in the current state.

The implementation contains substantial real progress: frozen provider value types, truthful adapter contract declarations, owner/IO/owner handoff in the happy path, close receipt normalization, worker lifecycle debt handling, public API/cursor freeze evidence, and a large executable contract gate are present. However, the current state does not satisfy the approved plan's completion definition:

1. catalog direct-secret validation is not enforced at the final owner-thread admission boundary and can be bypassed by a digest-matching hand-constructed `DispatchAdmission`;
2. the UI service shutdown path never invokes `RuntimeWorker.close()`, so UI shutdown-with-inflight does not perform the required bounded owner cleanup/close/debt handling;
3. PC-N37 is marked PASS even though neither implementation nor test evidence rejects reset/widened recovery advisory budgets;
4. several PC rows marked PASS have only positive evidence, partial evidence, or evidence for a different assertion than the approved matrix row.

These are not cosmetic documentation issues. They directly affect S-05/S-06/S-07 lifecycle and secret-hardening objectives and the plan's explicit requirement that PC-N01–PC-N42 be executable fail-closed negatives with zero unintended external operation.

## 2. Verification scope and method

### 2.1 Inputs reviewed

- `docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`
- `docs/reviews/v27-supabase-design-elevation-plan-review-2026-12-13.md`
- `docs/reviews/v27-supabase-design-elevation-2026-12-13.md`
- `v29/.scratch/g2/v27-n5-implementation-evidence-20261214.json`
- `v27/providers/{__init__,base,fake,gateway,v24_model,v25_executor,v26_executor}.py`
- `v27/runtime/{worker,provider_context,recovery}.py`
- `v27/ui_adapter.py`
- `v27/tests/test_provider_contracts.py`, `test_runtime_recovery.py`, `test_vertical_slice.py`, `test_ui_adapter.py`, `test_v24_model_provider.py`, `test_advanced_contracts.py`
- `v27/tests/vectors/provider_contract_golden.json` and related golden vectors
- append-only diffs in `v27/README.md`, `docs/reviews/v27-conformance-matrix-2026-12-08.md`, and `docs/reviews/v27-deviation-ledger-2026-12-08.md`

### 2.2 Independent checks performed

- Recomputed all 24 artifact SHA-256 values recorded in the implementation evidence JSON; all matched the current worktree bytes.
- Confirmed `v27/tests/vectors/api_cursor_golden.json` remains byte-identical to HEAD, SHA-256 `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`.
- Ran the pure in-memory provider contract gate once with provider environment variables unset and bytecode writing disabled:

  ```text
  env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
    PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v27/tests/test_provider_contracts.py
  [passed] v27 N5 provider contract frozen types; cases=628
  ```

- Ran a socket-free, database-free, in-memory negative probe using `FakeExecutorGateway` only. Result:

  ```text
  {'factory_create_admission': 'catalog_secret_direct',
   'worker_prepare_with_manual_admission': 'accepted',
   'gateway_starts': 1,
   'driver_steps': 1}
  ```

  This probe did not open a database connection, network socket, or real provider.

### 2.3 Checks not performed

- I did not run the full regression set because parts of it create temporary journal/runtime artifacts and exercise the V24 local database harness. Therefore, the reported full-gate exits remain implementation-evidence claims, not independent reproductions, except for the provider-contract gate above.
- I did not run or contact a real provider, open a network socket, modify implementation files, stage anything, commit anything, or push anything.
- The required `context_builder` independent review call failed server-side as `superseded`; this review therefore used direct manual source/evidence verification plus the two small probes described above. This limitation is disclosed rather than hidden.

## 3. What is verifiably strong

These parts should be preserved; the FAIL verdict is not a claim that all N5 work is wrong.

1. **Public API/cursor freeze is real.** `CONTRACT_VERSION` remains 1, the public cursor golden is byte-identical, and the internal-to-public error table maps only into existing public error codes. In particular, the corrected public code is `not_found_or_denied`, not `permission_denied`.
2. **Frozen value types are substantially implemented.** `ProviderContract`, `ProviderBudget`, `GatewayContext`, `DispatchAdmission`, handles, immutable copying behavior, digest stability, schema/version closed sets, and constructor validation are directly exercised in `test_provider_contracts.py`.
3. **Adapter truthfulness improved.** `V24ModelGateway` truthfully declares model+cleanup only, `legacy_external` secret ownership, no hard budget enforcement, and no interrupt/status/reconcile/subscribe claims. V25/V26 remain `conformance_only` offline translators.
4. **Owner/IO/owner happy path is real in UI integration.** `v27/ui_adapter.py` prepares admission and dispatch on the owner thread, submits the same normalized gateway's `send` to the IO executor, and finishes on the owner thread. `test_ui_adapter.py` records send/finish thread ids and immutable context identity.
5. **Worker lifecycle machinery exists.** `RuntimeWorker` keeps attempt state in `AttemptLifecycleTracker`, terminal sequencing in `TerminalCommitBarrier`, performs cleanup before close, caches close receipts, retains cleanup/close debt, and evicts owner/tracker state only after complete cleanup plus closed close receipt.
6. **Several lifecycle negatives are executable.** Runtime tests cover repeated start for the same owner key, idempotent close, close failure debt, cleanup-unknown debt/successor blocking, send exception return to owner thread, bounded worker shutdown, and no automatic resend after uncertainty.
7. **No automatic side-effect retry was introduced.** Uncertain outcomes remain debt-bearing and the tests assert zero resend.
8. **No tracked v24 production file or SQL file is modified in the N5 diff.** The numerous untracked `v29/.scratch` files are scratch/evidence noise rather than implementation files; the authoritative evidence JSON itself is one of those inputs.
9. **Conformance matrix and deviation ledger diffs are append-only.** I observed no removed lines in either file. `v27/README.md` is mostly append-only but does rewrite top-level Date/Milestone/Scope and the final explicit non-claims paragraph; see observations.
10. **The three S-07 red stops appear substantively justified.** They are test fixture/static-scan corrections rather than production semantic weakenings; details and one minor assertion-quality note are below.

## 4. Blocking findings

### B1 — Catalog direct-secret rejection is not enforced at the final worker admission boundary

**Severity: blocking. Affects S-06 and PC-N22.**

The plan requires the owner thread to perform catalog/budget-view validation before owner start and send, and PC-N22 requires catalog direct-secret key paths to fail admission with zero start/send.

`GatewayContextFactory.create_admission()` does scan the catalog through `validate_catalog_secret_denylist()` at `v27/runtime/provider_context.py:104-110`. That is good, but it is not the final enforcement point. `RuntimeWorker._validate_admission()` at `v27/runtime/worker.py:199-218` validates only:

- admission type;
- runtime/contract profile equality;
- catalog digest equality;
- budget shape/enforcement consistency.

It does **not** call `validate_catalog_secret_denylist(catalog)` or otherwise inspect the catalog before `_owner()` calls `gateway.start()` and `ProviderGatewayAdmission.validate_send()` permits dispatch.

The in-memory probe confirmed the consequence:

- factory-created admission for `{"api_key": "redacted-fixture"}` is correctly rejected as `catalog_secret_direct`;
- a hand-constructed but digest-matching `DispatchAdmission` for the same catalog is accepted by `RuntimeWorker.prepare_dispatch()`;
- the driver is stepped and `FakeExecutorGateway.start()` is reached.

This means PC-N22's claimed categorical “zero start/send” property holds only if every caller honestly uses the factory. The security boundary is therefore composition-convention-based rather than worker-enforced. Given the plan's owner-thread validation requirement and the fact that catalogs are passed directly to provider `start()`, this must either be fixed in the worker or explicitly narrowed in the matrix/design threat model. The current unconditional PC-N22 PASS is not justified.

Required correction direction: re-run the same pure catalog denylist validation in `RuntimeWorker._validate_admission()` before driver claim/start, and add a regression that uses a digest-matching non-factory admission to assert zero step/start/send. If the coordinator intentionally excludes forged same-process admissions from the threat model, the matrix and review must say so explicitly rather than claiming unconditional zero start/send.

### B2 — UI close/stop never invokes `RuntimeWorker.close()`

**Severity: blocking. Affects S-05 lifecycle closure and shutdown-with-inflight.**

`RuntimeWorker.close()` at `v27/runtime/worker.py:682-707` implements bounded owner shutdown: snapshot owners, count inflight, perform cleanup/close, force cleanup uncertainty for active attempts, close the driver, and report remaining owners.

But the UI service never calls it. `V27UiSessionService.close()` at `v27/ui_adapter.py:745-749` only:

1. sets `_closed`;
2. calls `stop_io()`;
3. calls `backend.close()`.

`stop_io()` at `v27/ui_adapter.py:742-743` is only `ThreadPoolExecutor.shutdown(wait=False, cancel_futures=True)`. It does not wait for an in-flight provider call, finish the prepared dispatch on the owner thread, perform owner cleanup, close provider owners, preserve debt, or evict lifecycle state. `backend.close()` closes the kernel backend, not the `RuntimeWorker` provider-owner lifecycle.

The UI path is exactly where asynchronous IO-in-flight exists (`v27/ui_adapter.py:733-735`). Therefore, closing the UI service during a flight can abandon a prepared owner/tracker pair and skip the lifecycle closure that S-05 requires. There is also no `worker.close` reference anywhere in `test_ui_adapter.py`; the UI tests validate owner/IO/owner happy-path threading but not UI shutdown-with-inflight.

Required correction direction: define and implement the UI close ordering explicitly, likely including owner-thread worker closure after IO future cancellation/settlement policy is decided; then add a UI shutdown-with-inflight test that proves bounded cleanup/close/debt retention without waiting indefinitely or writing state from the IO thread.

### B3 — PC-N37 PASS is a false positive: recovery budget widening is not actually rejected

**Severity: blocking. Affects S-04/S-07 evidence integrity and the approved matrix.**

Plan line 406 says cold recovery must not reset or widen advisory budget; PC-N37 requires “拒绝 widening；V24 authoritative budget 不被二次扣减.”

The implementation of `validate_recovery_admission()` at `v27/runtime/recovery.py:254-270` checks only that:

- the object is a `DispatchAdmission`;
- enforcement is `advisory` or `none`;
- `None` budget is paired with `none/composition_none`;
- non-`None` budget is paired with `advisory`.

There is no comparison with any previous admission/budget, no monotonicity/narrowing rule, no durable or composition-provided remaining-budget lineage, and no other recovery call path that performs such a comparison.

`test_pc_recovery_admission_budget_widening_rejected()` at `v27/tests/test_runtime_recovery.py:889-936` does not test a cold-recovery budget being reset or enlarged. It proves only that:

- frozen dataclasses cannot be mutated in place;
- `max_inflight` and `side_effect_retries` constructors reject non-v1 values;
- an advisory claim without a budget object is rejected;
- a fresh admission carries the same advisory object rather than re-deriving it.

Those are useful invariants, but they are not the PC-N37 negative. A fresh advisory budget with larger `status_query_budget` or `cleanup_ms` would still satisfy `validate_recovery_admission()` because no previous value is consulted. The implementation review's statement that `recovery.py` provides “budget widening rejection,” and the matrix row marking PC-N37 PASS, are therefore unsupported.

Required correction direction: either implement an explicit previous-admission/budget narrowing comparison at the recovery composition boundary and test smaller/equal/larger values, or formally reclassify PC-N37 as an accepted residual/open deviation and remove the claimed PASS. Given the approved matrix, the former is required for N5 completion.

### B4 — The PC matrix is not fully executable as approved; multiple PASS rows are unsupported or materially weaker than their approved negatives

**Severity: blocking for S-07/S-08 evidence integrity.**

The golden matrix contains PC-N01 through PC-N42 exactly once and contains no literal `not_run`. That shape check is not enough. Several rows do not have concrete executable evidence for the approved negative:

| PC row | Audit result |
|---|---|
| PC-N12 | Partial. Successor binding/stale cursor behavior and owner teardown are tested, but no direct post-successor reuse matrix for the old owner, old context, and old handles. |
| PC-N13 | Weak/partial. Close-restart/send prevention is tested, but there is no close-after `send/status/reconcile/interrupt` matrix. The golden expected text adds “composition 不再调用 reserved verbs,” which is narrower than the approved row. |
| PC-N14 | Partial. cleanup `unknown` is covered; cleanup `pending` is not lifecycle-tested through close/successor. |
| PC-N22 | Partial and blocked by B1. Factory-created admissions are tested, but worker-boundary enforcement is bypassable. |
| PC-N26 | Partial. Catalog mutation after admission is covered; owner/config mutation coverage is indirect rather than a systematic digest matrix. |
| PC-N27 | Structural only. I found no executable injected global/module singleton cross-incarnation reuse negative; absence of a global in current source is inspection evidence, not an executable fail-closed matrix case. |
| PC-N36 | Partial. cleanup `unknown` is covered; cleanup `pending` is not. |
| PC-N37 | Unsupported/false positive; see B3. |
| PC-N38 | Unsupported negative. I found positive assertions that core/UI principals match, but no concrete core/UI/recovery principal-mismatch case asserting admission/authoritative-resolution rejection with zero send. |
| PC-N39 | Weak. The test sets both `reconcile_limit=2` and `ProviderBudget.status_query_budget=2`, so it does not isolate whether the advisory budget view has any enforcement semantics. It does prove bounded owner-thread status queries, but not the row as written. |
| PC-N40 | Unsupported/partial. Truthful `not_dispatched`/empty subscription behavior is tested elsewhere, but I found no missing-context or wrong-binding interrupt/subscribe negative matrix proving zero callback/subscription and closed public-error mapping. |
| PC-N41 | Partial. Successful eviction is asserted, but stale use of old owner/tracker/debt/handle references after successor is not directly tested. |

Rows with stronger direct evidence include PC-N01–N11, PC-N15–N21, PC-N23–N25, PC-N28–N35, and PC-N42. Even for those rows, the full regression exits other than `test_provider_contracts.py` remain evidence claims rather than independently reproduced results in this review.

Because the completion definition requires all PC negatives to be executable and fail closed, the current documentation cannot accurately claim a complete PC-N01–PC-N42 PASS matrix.

## 5. S-07 red-stop assessment

### Red stop 1 — static secret scan false positive

Root cause is credible: the scan matched the literal denylist key `authorization` in source, not an actual credential. Narrowing the production-source regex to credential-shaped `Authorization` assignment/header patterns while retaining bearer/DSN/key-name scans is a justified test correction. It does not itself hide a known secret flow.

Residual observation: static secret scanning is heuristic either way; it is supporting evidence, not proof of absence.

### Red stop 2 — missing-contract fixture

Root cause is credible. A method that exists but raises `AttributeError` is not equivalent to a gateway that lacks `contract()`. Correcting the fixture to model a genuinely missing contract method is appropriate and does not lower the intended negotiation assertion.

### Red stop 3 — stale sequence input

Root cause is credible. `snapshot.sequence + 1` is a valid future sequence for this tracker API, while the current/lower sequence is stale. Correcting the input is appropriate.

Minor assertion-quality note: the test expects the sentinel `"wrong_exception"` from the generic `denial_code()` helper rather than asserting a precise exception type/code from `reject_stale_sequence()`. It still fails if the stale sequence is accepted, so this is not a blocking weakening, but a direct `RuntimeError`/contract-specific assertion would be clearer.

Across all three red stops, I found no evidence that production validation was weakened to make the gates pass. The corrections are test/static-scan modeling corrections. This does not cure the independent PC evidence gaps listed above.

## 6. Documentation and append-only assessment

- `docs/reviews/v27-conformance-matrix-2026-12-08.md`: observed diff is additive only.
- `docs/reviews/v27-deviation-ledger-2026-12-08.md`: observed diff is additive only.
- `v27/README.md`: the N5 section itself is appended, but the top-level Date/Milestone/Scope lines and final explicit non-claims paragraph are rewritten. That may be acceptable as current-status metadata, but it is not byte-for-byte “append-only” in the strictest sense and should not be described as such without qualification.
- `v27/README.md` currently claims all commands exited 0 and that recovery has “no budget widening.” Those claims are not accurate as unconditional completion evidence because of B3 and because this review did not reproduce the full regression set.
- `docs/reviews/v27-supabase-design-elevation-2026-12-13.md` marks PC-N13/N22/N37/N38/N39 PASS. Those rows are not justified at the approved matrix strength; see B1–B4.

## 7. Non-blocking observations

1. `RuntimeWorker.pump()` executes `gateway.send()` synchronously on the owner thread in the unit-style path (`v27/runtime/worker.py:590-594`), while the UI path demonstrates actual IO-thread execution. This is acceptable as a deterministic fixture path if documented, but pump alone must not be cited as proof of owner/IO/owner separation.
2. PC-N39 should use unequal values for `reconcile_limit` and `ProviderBudget.status_query_budget` if the latter is intended to have observable semantics; otherwise the documentation should state plainly that the enforceable cap is the worker's owner-thread `reconcile_limit` and the provider budget is advisory metadata only.
3. `legacy_external` is truthful for the current V24 model adapter. There is no runtime allowlist preventing a future same-process provider from self-declaring `legacy_external`; this is consistent with the acknowledged same-process object-capability limitation, but should remain an explicit trust assumption.
4. Optional context validation in direct adapters is fail-closed when expiry-bearing handles are present because no deterministic clock/audience is supplied there. That is safe, but it means direct adapter handle use is effectively limited to empty/self-validating fixture contexts unless callers understand the constraint.
5. The evidence JSON is internally consistent and artifact hashes match, but hash integrity proves byte identity only; it does not prove that every test assertion corresponds to the approved negative matrix row.
6. The static scans are useful but necessarily heuristic. They should remain supporting evidence rather than substitutes for semantic negatives.

## 8. Required outcome before re-review

At minimum, the coordinator should require all of the following before any PASS/PASS_WITH_FIXES verdict:

1. enforce or explicitly re-scope the catalog direct-secret boundary and prove the chosen boundary with a zero-step/zero-start/zero-send regression;
2. integrate `RuntimeWorker.close()` or an equivalent bounded lifecycle-close protocol into UI service shutdown and test shutdown-with-inflight;
3. implement and test real recovery advisory-budget narrowing/reset rejection, or formally reopen PC-N37 as an accepted deviation rather than PASS;
4. add or correct executable evidence for PC-N12/N13/N14/N26/N27/N36/N38/N39/N40/N41 at the approved matrix strength;
5. update README/review/matrix/ledger so they no longer claim unconditional PC completion or budget-widening rejection before those corrections exist;
6. rerun the required full regression set after the corrections and record exact commands, exits, and final `[passed]` lines.

Until then, the correct milestone state is **FAIL / incomplete**, not ready for milestone commit or push.
