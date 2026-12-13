# V27 N5 Supabase Design Elevation — Final Independent Re-review

- Date: 2026-12-14
- Reviewer: independent read-only re-review agent
- Verdict: **FAIL**
- Reviewed state: current uncommitted post-repair worktree, HEAD `d27bcce v27: correct provider error mapping to public closed set`
- Prior review preserved at: `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md`

## 1. Verdict

**FAIL.** The repair is real and substantial, but it does not yet close the prior FAIL at the approved N5 completion strength.

Closed or substantially closed:

1. the final worker admission boundary now re-runs the catalog direct-secret denylist, and a digest-matching hand-built admission is rejected before driver claim/start/send;
2. recovery admission now has explicit `previous_admission` lineage for budget-bearing recovery, rejects missing lineage/widening/reset-to-none, and accepts equal/narrowed budgets without recursively requiring baseline lineage;
3. principal mismatch, closed-owner restart, owner metadata mutation, shared-gateway isolation, cleanup `pending`/`unknown`, and PC-N39 all have new or strengthened executable evidence;
4. public API/cursor bytes and public error closed set remain unchanged.

Not closed:

1. `V27UiSessionService.close()` has a completed-exception flight branch that raises `AttributeError` before `RuntimeWorker.close()` or `backend.close()` runs;
2. a prepared dispatch finished after bounded worker close is not rejected as closed-owner use and can still drive `gateway.status`, so PC-N13 remains both under-evidenced and implementation-unsafe;
3. PC-N12, PC-N40, and PC-N41 remain partial at the approved matrix strength; PC-N27 is acceptable only under the repaired shared-object interpretation, not as a literal module/global singleton proof;
4. documentation still contains inconsistent pre/post-repair counts while claiming a complete repaired matrix.

Because the plan requires all PC-N01–PC-N42 negatives to be executable and fail closed, these are blocking rather than cosmetic issues.

## 2. Verification scope and method

### 2.1 Inputs reviewed

- `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md`
- `docs/reviews/v27-supabase-design-elevation-2026-12-13.md`, including the repair addendum
- `v29/.scratch/g2/v27-n5-post-repair-evidence-20261214.json`
- `docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`
- `v27/providers/{base,gateway,fake,v24_model,v25_executor,v26_executor}.py`
- `v27/runtime/{provider_context,worker,recovery}.py`
- `v27/ui_adapter.py`
- `v27/tests/test_{provider_contracts,runtime_recovery,ui_adapter,vertical_slice,advanced_contracts}.py`
- `v27/tests/vectors/{provider_contract_golden,provider_gateway_golden,api_cursor_golden}.json`
- `v27/README.md`, `docs/reviews/v27-conformance-matrix-2026-12-08.md`, `docs/reviews/v27-deviation-ledger-2026-12-08.md`

### 2.2 Independent checks performed

- Recomputed all 24 `artifact_sha256` entries in the post-repair evidence JSON against current worktree bytes: **24/24 matched**.
- Recomputed `api_cursor_golden.json` SHA-256: `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`, matching the evidence and golden declaration.
- Ran `git diff --exit-code HEAD -- v27/session v27/tests/vectors/api_cursor_golden.json`: exit `0`; no public session/API/cursor diff.
- Ran only socket-free, database-free standalone gates, with provider environment unset and bytecode writing disabled:
  - `v27/tests/test_provider_contracts.py` → `[passed] ... cases=629`
  - `v27/tests/test_runtime_recovery.py` → `[passed] ... cases=262`
  - `v27/tests/test_advanced_contracts.py` → `[passed] ... cases=202`
- Ran three targeted pure in-memory probes:
  1. digest-matching manual catalog-secret admission → `catalog_secret_direct`, `driver_steps=0`, `starts=0`, `sends=0`, `completed=0`;
  2. budget-bearing recovery matrix → missing previous `recovery admission budget lineage`, equal `ok`, narrowed `ok`, widened `recovery admission budget widening`, reset-to-none `recovery admission budget widening`;
  3. close/late-finish and UI close edge probes described below.

### 2.3 Checks not performed

- I did not run the DB-backed vertical/UI/M3/V24 regression suite, did not open a database connection, did not contact a provider, and did not modify implementation files.
- The required `context_builder` review call again failed server-side as `superseded`; this limitation is disclosed. The review therefore uses direct source/evidence verification plus the small memory-only gates/probes above.

## 3. Original blocking findings: closure assessment

| Prior finding | Re-review result | Evidence |
|---|---|---|
| B1 catalog denylist bypass at worker boundary | **Closed** | `RuntimeWorker._validate_admission()` now calls `validate_catalog_secret_denylist(catalog)` before digest/budget validation at `v27/runtime/worker.py:199-221`; `prepare_dispatch()` invokes it before `driver.step()` at `v27/runtime/worker.py:475-488`. Executable test `test_pc_catalog_secret_manual_admission_rejected_before_claim` at `v27/tests/test_runtime_recovery.py:882-902` asserts zero claim/start/send. My independent probe reproduced zero claim/start/send. |
| B2 UI close did not call worker close | **Partially closed, with new blocking edge** | `V27UiSessionService.close()` now calls `stop_io()`, finishes completed flights, calls `worker.close()`, then closes backend at `v27/ui_adapter.py:748-764`. `RuntimeWorker.close()` is bounded and debt-preserving at `v27/runtime/worker.py:694-719`. Tests exist at `v27/tests/test_ui_adapter.py:245-270` and `v27/tests/test_runtime_recovery.py:660-681`. However the completed-exception branch is broken and close-after-late-finish is not fail-closed; see findings R1/R2. |
| B3 PC-N37 budget widening false positive | **Closed at the repaired contract strength** | `validate_recovery_admission()` at `v27/runtime/recovery.py:254-305` shape-validates `previous_admission` without recursive lineage, requires it for budget-bearing recovery, rejects dropping/widening caps, and accepts equal/narrowed caps. Test coverage at `v27/tests/test_runtime_recovery.py:1006-1066`; my probe reproduced the matrix. |
| B4 PC matrix incomplete | **Not closed** | Several rows improved, especially N14/N22/N26/N36/N37/N38/N39, but N12/N13/N40/N41 remain partial or failing at the approved strength; see §5. |

## 4. Blocking findings

### R1 — UI close can fail before worker/backend close when a completed flight raised

**Severity: blocking. Affects S-05 lifecycle closure.**

`v27/ui_adapter.py:755-759` does:

```python
except Exception as exc:
    result = self.worker.result_from_send_exception(flight.prepared.identity, exc)
self.worker.finish_dispatch(flight.prepared, result)
```

`RuntimeWorker` has no `result_from_send_exception` method; the available helper is the module-level `send_exception_result` (`v27/runtime/worker.py:50-58`). I confirmed `hasattr(RuntimeWorker, "result_from_send_exception") == False`.

Pure memory probe using a completed `Future` with an exception produced:

```text
ui_close_completed_exception_probe {
  'error': "AttributeError:'Worker' object has no attribute 'result_from_send_exception'",
  'calls': [],
  'flights_remaining': 1,
}
```

The `try/finally` that calls `worker.close()` and `backend.close()` starts only after the flight loop (`v27/ui_adapter.py:760-764`), so this exception skips both lifecycle close operations. This is exactly a provider-IO uncertainty case where conservative debt handling is most important.

Required correction: use the module-level `send_exception_result()` or add a real worker method, ensure worker/backend close cannot be bypassed by flight normalization failure, and add an executable UI close test for a completed exceptional future as well as the existing in-flight future case.

### R2 — Close-after-late-finish is not fail-closed and can invoke `status` on a closed owner

**Severity: blocking. Affects S-05 and PC-N13.**

`RuntimeWorker.close()` correctly snapshots and closes owners without waiting for IO. But `finish_dispatch()` (`v27/runtime/worker.py:550-587`) has no closed-owner/`validate_owner_open()` guard. After bounded close of an in-flight prepared dispatch, a late owner-thread finish is still accepted; if the result is uncertain, `_reconcile_uncertain()` (`v27/runtime/worker.py:610-632`) can call `gateway.status()` using the closed owner.

Independent memory probe result:

```text
late_finish_after_close_probe {
  'close_summary': {'owners': 1, 'inflight': 1, 'malformed': 0, 'remaining_owners': 1},
  'late_error': None,
  'status_calls_before': 0,
  'status_calls_after': 1,
  'reconcile_calls_after': 0,
  'owner_closed': 1,
  'debt_reasons': ['cleanup_incomplete', 'status_still_unknown'],
}
```

This contradicts PC-N13's approved negative: close 后 `send/status/reconcile/interrupt` must produce `owner_state_invalid` or be compositionally impossible with zero send/callback. The added test named `test_pc_closed_owner_verb_matrix_zero_callbacks` (`v27/tests/test_runtime_recovery.py:851-879`) does not actually invoke send/status/reconcile/interrupt after close; it only observes that the close path itself did not invoke them. That is useful but not the approved negative.

Required correction: define the late-finish contract explicitly. Either close invalidates prepared dispatches/trackers so late finish fails with `owner_state_invalid` before status/reconcile, or the design must document dropped late IO as the only supported composition path and prove that path in every integration. Add direct close-after verb matrix tests.

### R3 — PC matrix still is not complete at approved strength

**Severity: blocking for S-07/S-08 evidence integrity.**

The following rows remain deficient even after the repair:

- **PC-N12 — partial.** The approved negative is successor-binding reuse of old owner/context/handle. `test_pc_closed_owner_verb_matrix_zero_callbacks` covers terminal close on the same binding, not a successor-binding reuse matrix. `old_context` is only checked for non-serializable markers at `v27/tests/test_runtime_recovery.py:877-878`; no old handle is rebound or reused. Vertical successor tests prove positive eviction at `v27/tests/test_vertical_slice.py:253-261` but do not attempt old owner/context/handle reuse afterward.
- **PC-N13 — failing/unsupported.** See R2. The implementation probe shows close-after status can occur rather than `owner_state_invalid`; the test does not exercise the verb matrix it names.
- **PC-N40 — partial.** The approved negative is interrupt/subscribe with missing context or wrong binding. Existing evidence proves truthful `not_dispatched`/empty subscription behavior (`v27/tests/test_v24_model_provider.py:139-146`) and statically shows no `gateway.interrupt`/`gateway.subscribe` composition call (`v27/tests/test_provider_contracts.py:971-974`). There is still no executable missing-context/wrong-binding interrupt/subscribe matrix proving zero callback/subscription under those inputs.
- **PC-N41 — partial.** Positive eviction is tested, but stale use of old owner/tracker/debt/handle references after a successor is not directly tested. The current evidence is mostly successful cleanup/eviction plus non-serializable markers, not the approved stale-reference negative.

PC-N27 is improved and I do not count it as blocking by itself: `test_pc_shared_gateway_does_not_create_singleton_owner` (`v27/tests/test_runtime_recovery.py:809-827`) executably shares one gateway across two workers, proves per-worker/per-binding owner separation, and rejects cross-worker owner reuse with `owner_state_invalid`. That is adequate evidence for the repaired shared-object isolation interpretation, but it is not a literal proof about every possible module/global singleton or same-owner-key cross-incarnation scenario; this should remain a stated limitation.

## 5. PC-N01–PC-N42 row-by-row evidence assessment

Statuses below mean “supported at the approved executable negative strength in the current worktree.” They are evidence assessments, not claims that I reran DB-backed gates.

| Row | Status | Assessment |
|---|---|---|
| PC-N01 | PASS | missing production contract/legacy opt-in rejection with zero driver/start/send: provider contract gate and `test_pc_negotiation_failure_precedes_driver_claim` |
| PC-N02 | PASS | version 0/2/negative/string/None rejection matrix |
| PC-N03 | PASS | context/budget schema incompatibility rejection matrix |
| PC-N04 | PASS | lifecycle/capability inconsistency and unknown lifecycle rejection |
| PC-N05 | PASS | unknown capability surface/kind rejection with zero send |
| PC-N06 | PASS | conformance-only contract rejected in production |
| PC-N07 | PASS | hard budget overclaim rejected, including decorative flag negative |
| PC-N08 | PASS | missing v1 context rejected before provider operation |
| PC-N09 | PASS | eight identity field mismatch variants rejected before operation |
| PC-N10 | PASS | stale registration/binding/incarnation/fence matrix in provider/runtime tests |
| PC-N11 | PASS | attempt regression/non-monotonic sequence rejection; evidence is weaker on literal cross-tracker mixing but the core fail-closed sequence boundary is executable |
| PC-N12 | **PARTIAL** | no direct post-successor old owner/context/handle reuse matrix |
| PC-N13 | **FAIL** | close-after late finish can call `status`; no direct close-after verb matrix |
| PC-N14 | PASS | runtime test now loops both cleanup `pending` and `unknown`, preserves debt, blocks successor, and avoids repeated cleanup/close |
| PC-N15 | PASS | constructor/type/zero-value budget negatives and advisory non-blocking evidence |
| PC-N16 | PASS | `max_inflight`/`side_effect_retries` fixed v1 authority negatives |
| PC-N17 | PASS | pre-send explicit negative evidence settles `known_not_sent` without provider operation |
| PC-N18 | PASS | post-operation uncertainty remains `send_uncertain` plus debt/no resend |
| PC-N19 | PASS | wrong/expired/audience/principal/run/effect/attempt/incarnation handle matrix with zero send |
| PC-N20 | PASS | serialized handle reconstruction blocked by provenance check |
| PC-N21 | PASS | no reveal/get/value/key/token surface; static secret scan |
| PC-N22 | PASS | final worker boundary now rejects manual digest-matching direct-secret catalog before claim/start/send |
| PC-N23 | PASS | uncertainty does not auto-resend; exactly-once evidence across runtime/vertical/advanced gates |
| PC-N24 | PASS | unknown/string/abort-shaped failures remain uncertain/debt rather than `known_not_sent` |
| PC-N25 | PASS | late evidence identity mismatch rejected in V25/V26 conformance negatives |
| PC-N26 | PASS | owner metadata mutation and catalog digest mutation reject subsequent admission/send |
| PC-N27 | PASS with scope caveat | executable shared-gateway/cross-worker owner isolation; not a literal proof against every module/global singleton pattern |
| PC-N28 | PASS | V25/V26 truthful conformance-only declarations/static production-claim boundaries |
| PC-N29 | PASS | payload/secret-shaped keys scanned from mappings/source/golden surfaces |
| PC-N30 | PASS | legacy shim requires explicit compatibility profile and is denied in production |
| PC-N31 | PASS | negotiation failure precedes driver step/claim and owner start/send |
| PC-N32 | PASS | send exception returns to owner thread as uncertainty/debt, no resend |
| PC-N33 | PASS | same owner key reuses one owner; no second provider start |
| PC-N34 | PASS | repeat close uses cached receipt/no repeated cleanup-close |
| PC-N35 | PASS | close failure preserves debt and blocks successor |
| PC-N36 | PASS | cleanup `pending` and `unknown` close paths both preserve debt/block successor |
| PC-N37 | PASS | budget-bearing recovery lineage rejects missing/widened/reset and accepts equal/narrowed |
| PC-N38 | PASS | common worker boundary rejects principal mismatch before claim/start/send; core/UI/recovery pass explicit expected principal |
| PC-N39 | PASS as clarified | uses unequal `reconcile_limit=1` and advisory `status_query_budget=8`; deviation ledger correctly states the enforceable cap is owner-thread `reconcile_limit`, while ProviderBudget remains advisory metadata |
| PC-N40 | **PARTIAL** | no direct missing-context/wrong-binding interrupt/subscribe negative matrix |
| PC-N41 | **PARTIAL** | positive eviction exists, but stale post-successor owner/tracker/debt/handle reuse is not directly tested |
| PC-N42 | PASS | post-admission catalog mutation causes digest mismatch before claim/start/send |

## 6. Public API/cursor/error freeze

This item is clean:

- `api_cursor_golden.json` SHA-256 remains `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`.
- `git diff --exit-code HEAD -- v27/session v27/tests/vectors/api_cursor_golden.json` returned `0`.
- `CONTRACT_VERSION=1` is asserted in `v27/tests/test_provider_contracts.py:287-290`.
- Internal provider rejections map only into existing `ERROR_CODES`; `permission_denied` is explicitly absent (`v27/tests/test_provider_contracts.py:515-523`).
- Public disposition/delivery/wake closed sets are checked in `v27/tests/test_advanced_contracts.py:646-655`.

## 7. Documentation assessment

- The original FAIL review is preserved and the repair addendum does not rewrite it; this is correct.
- Matrix and ledger diffs are append-only by line count (`36/0` and `29/0` additions/deletions respectively). `v27/README.md` rewrites the top-level status and final non-claims paragraph, as the prior review already noted.
- `docs/reviews/v27-deviation-ledger-2026-12-08.md` accurately clarifies PC-N39: `RuntimeWorker.reconcile_limit` is the enforceable owner-thread bound and advisory `status_query_budget` is metadata.
- **Documentation defect:** `v27/README.md:363` still says UI adapter `43`, while the post-repair evidence, review addendum, matrix addendum, and actual current gate count are `48`.
- **Documentation defect:** `docs/reviews/v27-conformance-matrix-2026-12-08.md:334` still records pre-repair counts `UI 43, recovery 236, provider 628` in the N5 PASS row; line 349 later records corrected post-repair counts. The contradiction should be resolved by an explicit correction/addendum rather than left as two inconsistent PASS rows.
- More importantly, `docs/reviews/v27-supabase-design-elevation-2026-12-13.md` still claims the full PC-N01–PC-N42 matrix is executable/PASS. That claim is not accurate at the approved strength because of R1–R3.

## 8. Residual risks and scoped non-claims

These residual risks remain appropriate if explicitly documented:

- ProviderBudget remains advisory; it is not hard V24 budget enforcement.
- SecretHandle remains reserved/opaque; no broker exists and V24 legacy key ownership is not migrated.
- Python object-capability provenance is a same-process reconstruction guard, not perfect unforgeability.
- Recovery lineage intentionally does not recursively prove the baseline admission; therefore the composition must supply authentic previous admission evidence.
- The full DB-backed regression results remain coordinator evidence claims in this re-review; I independently reran only the three memory/socket-free gates listed above.

## 9. Required corrections before PASS

1. Fix UI close exceptional-flight normalization and guarantee `worker.close()`/`backend.close()` run; add a completed-exception close test.
2. Define and enforce close-after-late-finish semantics so closed owners cannot be used for send/status/reconcile/interrupt; add direct PC-N13 verb matrix evidence.
3. Add direct post-successor stale owner/context/handle/debt reference tests sufficient for PC-N12 and PC-N41.
4. Add missing-context/wrong-binding interrupt/subscribe negatives or explicitly narrow PC-N40 through an approved deviation; do not leave the current row as unconditional PASS.
5. Correct README/matrix counts and qualify the PC matrix claim until the rows above are genuinely executable.

Until those are done, N5 must remain uncommitted as a milestone and the correct verdict is **FAIL**.
