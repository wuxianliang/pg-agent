# V27 N5 Supabase Design Elevation — Final Pass Review

- Date: 2026-12-14
- Reviewer: final independent read-only review agent
- Verdict: **PASS_WITH_FIXES**
- Reviewed state: current uncommitted post-final-acceptance repair worktree, HEAD `d27bcce v27: correct provider error mapping to public closed set`
- Prior FAIL reviews preserved:
  - `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md`
  - `docs/reviews/v27-supabase-design-elevation-final-rereview-2026-12-14.md`
  - `docs/reviews/v27-supabase-design-elevation-final-acceptance-2026-12-14.md`

## 1. Verdict

**PASS_WITH_FIXES.** The three FAIL-3 blocking areas are substantively repaired in the current implementation:

1. completed-exception UI close now records debt and reaches bounded `worker.close()` plus `backend.close()` even when settlement/finish raises;
2. late `finish_dispatch()` after close fails closed with `owner_state_invalid` before tracker mutation or `status/reconcile/interrupt`;
3. PC-N12/N41 now use a real successor binding/dispatch and stale owner/context/handle rejection is executable; PC-N40 now directly invokes interrupt/subscribe missing-context and wrong-binding negatives plus valid positives.

The remaining catalog denylist, recovery budget lineage, principal, and owner-open boundaries still fail closed in independent memory-only probes. Public API/cursor bytes, `CONTRACT_VERSION=1`, the public error closed set, and the `api_cursor_golden.json` SHA remain unchanged. Historical FAIL reviews remain present and unmodified.

This is not a clean PASS because two non-blocking evidence/audit inconsistencies remain and should be corrected before the milestone evidence is treated as final-quality:

- `close_finish_failed` is invoked but its reason/error type are overwritten in the final owner-close debt entry during the tested settlement-failure shutdown path;
- the PC golden gate metadata still does not reflect where the final direct evidence lives, most clearly PC-N40 omitting `runtime_recovery`; several close/successor tests can also be tightened to assert the exact backend-close/zero-send/tracker-eviction outcomes directly.

These do **not** invalidate the repaired runtime behavior verified here, but they are evidence-quality defects in a milestone whose completion criterion is executable evidence at matrix strength.

## 2. Inputs reviewed

- `docs/reviews/v27-supabase-design-elevation-final-acceptance-2026-12-14.md` — FAIL-3, preserved
- `docs/reviews/v27-supabase-design-elevation-2026-12-13.md` — including final-acceptance repair addendum §13
- `v29/.scratch/g2/v27-n5-acceptance-evidence-20261214.json`
- `docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`
- `v27/providers/{__init__,base,fake,gateway,v24_model,v25_executor,v26_executor}.py`
- `v27/runtime/{provider_context,worker,recovery}.py`
- `v27/ui_adapter.py`
- `v27/tests/test_{provider_contracts,runtime_recovery,ui_adapter,vertical_slice,advanced_contracts,v24_model_provider}.py`
- `v27/tests/vectors/{api_cursor_golden,provider_contract_golden,provider_gateway_golden}.json`
- `v27/README.md`, `docs/reviews/v27-conformance-matrix-2026-12-08.md`, `docs/reviews/v27-deviation-ledger-2026-12-08.md`

## 3. Independent checks performed

### 3.1 Artifact/hash/API freeze checks

- Recomputed all 24 `artifact_sha256` entries in `v29/.scratch/g2/v27-n5-acceptance-evidence-20261214.json` against current worktree bytes: **24/24 matched**.
- Recomputed `v27/tests/vectors/api_cursor_golden.json` SHA-256:

  ```text
  739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8
  ```

  This matches the evidence JSON and `provider_contract_golden.json`.
- `git diff --exit-code HEAD -- v27/session v27/tests/vectors/api_cursor_golden.json` returned `0`; there is no public session/API/cursor diff.
- `git status --short -- v27/session v27/tests/vectors/api_cursor_golden.json` produced no entries.
- `CONTRACT_VERSION == 1`; `ERROR_CODES` contains 20 public codes; `permission_denied` remains absent; `invalid_args` and `stale_generation` remain present.
- Matrix and ledger diffs remain append-only by numstat (`60/0` and `44/0`); `v27/README.md` remains `70/4`, the already-known small metadata/non-claims rewrite rather than strict byte-for-byte append-only history.

### 3.2 Socket-free standalone gates rerun

With provider environment variables unset and bytecode writing disabled:

```text
v27/tests/test_provider_contracts.py -> [passed] v27 N5 provider contract frozen types; cases=629
v27/tests/test_runtime_recovery.py   -> [passed] v27 N3 runtime liveness and recovery; cases=279
v27/tests/test_advanced_contracts.py -> [passed] v27 N4 advanced coordination contracts; cases=202
```

The runtime recovery gate contains its own socket/urllib tripwire. I did not run the DB-backed UI/vertical/M3/V24 suites and did not open a database connection or contact a real provider.

### 3.3 Targeted pure in-memory probes

The following probes used only in-memory fakes/stubs; no database, provider, network socket, journal, or repository file was opened for writing.

1. **UI completed-exception settlement-failure close** using a real `RuntimeWorker` and a manually constructed in-memory `V27UiSessionService` close state:

   ```text
   close_error: null
   service_closed: true
   worker_close_calls: 1
   backend_close_calls: 1
   recorded: [(owner_key, "close_finish_failed", "RuntimeError")]
   provider_cleanup_calls: 1
   provider_close_count: 1
   driver_close_calls: 1
   flights_remaining: 0
   debt_reasons: ["cleanup_incomplete", "settle_pending"]
   ```

   This proves the control-flow blocker from FAIL-3 is repaired: finish/settlement failure no longer skips worker/backend close. See non-blocking finding F1 for the overwritten `close_finish_failed` final reason.

2. **Late finish after bounded worker close**:

   ```text
   late_error: owner_state_invalid
   tracker_stage_before: dispatching
   tracker_stage_after: dispatching
   status_calls: []
   reconcile_calls: []
   interrupt_calls: []
   send_count: 1   # only the original pre-close send
   ```

3. **Real successor stale references**:

   ```text
   barrier_success: true
   successor_prepared: true
   successor_owner_distinct: true
   old_owner_open_error: owner_state_invalid
   supported_stale_send_error: owner_state_invalid
   send_count_before: 1
   send_count_after: 1
   wrong_context_against_successor_error: context_identity_mismatch
   old_handle_against_successor_error: ValueError:capability_handle_invalid
   old_owner_evicted: true
   old_tracker_evicted: true
   close_tombstone: true
   debt_count: 0
   ```

   The same probe also confirmed the scoped architectural caveat: stateless `ProviderGatewayAdmission.validate_send(old_owner, old_captured, contract)` alone returns `no_rejection`, because owner-close state is deliberately owned by `RuntimeWorker`, not by the pure admission helper. The supported composition boundary is therefore `validate_owner_open()` before send; that boundary does reject and produces zero additional send.

4. **Direct optional-verb matrix**:

   ```text
   interrupt_missing: context_missing
   subscribe_missing: context_missing
   interrupt_wrong: incarnation_mismatch
   subscribe_wrong: incarnation_mismatch
   negative_interrupt_calls: []
   valid_interrupt_accepted: true
   valid_subscribe_result: ()
   final_interrupt_calls: ["valid"]
   ```

5. **Catalog/principal/recovery boundaries**:

   ```text
   catalog_error: catalog_secret_direct
   catalog_driver_steps: 0
   catalog_starts: 0
   catalog_sends: 0

   principal_error: incarnation_mismatch
   principal_driver_steps: 0
   principal_starts: 0

   recovery missing_previous: recovery admission budget lineage
   recovery equal: ok
   recovery narrowed: ok
   recovery widened: recovery admission budget widening
   recovery reset_to_none: recovery admission budget widening
   ```

### 3.4 Checks not performed / tool limitation

- I did not run DB-backed `test_ui_adapter.py`, `test_vertical_slice.py`, M3/V27, or V24 UI gates because this review was explicitly prohibited from running database/provider paths. Therefore UI `59` is corroborated by the acceptance evidence and documentation consistency, not independently re-executed here.
- The required RepoPrompt `context_builder` review call failed server-side with `superseded`. This limitation is disclosed; the verdict above is based on direct source verification, standalone socket-free gates, and the memory probes listed here.

## 4. Required confirmation matrix

| Required item | Result | Evidence |
|---|---|---|
| 1. UI close on completed exceptional flight finish/settlement error still records debt and executes `worker.close`/`backend.close` | **PASS** | `v27/ui_adapter.py:748-770`; executable test `v27/tests/test_ui_adapter.py:298-342`; independent probe: worker close 1, backend close 1, provider cleanup/close 1/1, debt retained. |
| 2. Late finish after close fails closed before status/reconcile/interrupt | **PASS** | `finish_dispatch()` validates owner-open before tracker/provider work at `v27/runtime/worker.py:561-569`; direct test `v27/tests/test_runtime_recovery.py:961-975`; probe produced `owner_state_invalid`, unchanged tracker stage, zero provider verbs. |
| 3. PC-N12/N41 use real successor binding/dispatch and reuse old owner/context/handle | **PASS with evidence-hardening note** | `v27/tests/test_runtime_recovery.py:885-932` now constructs successor binding/dispatch. Probe confirms real successor owner, stale owner rejection before send, stale context/handle rejection, owner/tracker eviction, close tombstone, zero extra send. See F3 for strengthening the test assertions. |
| 4. PC-N40 direct interrupt/subscribe missing/wrong-context negatives and valid positives | **PASS with metadata note** | `v27/tests/test_runtime_recovery.py:935-958` directly invokes all four negatives and both positives; `v27/providers/gateway.py:343-372` implements validation; probe reproduced exact codes and zero negative callbacks. See F2 for gate metadata mismatch. |
| 5. Catalog denylist, recovery budget lineage, principal/owner-open remain effective | **PASS** | `v27/runtime/worker.py:199-226`, `v27/runtime/recovery.py:254-305`; probes reproduced zero-step/start/send catalog and principal rejection plus full recovery lineage matrix. |
| 6. Counts are UI 59, recovery 279, provider 629 and documentation agrees | **PASS with UI-rerun boundary** | Evidence JSON, README, matrix, ledger, and design review all agree. Recovery 279/provider 629 independently rerun green here. UI 59 is coordinator evidence because DB-backed UI gate was not run under this review's constraints. No stale `43/53/236/272/628` final-count literals remain in checked current-count locations. |
| 7. Public API/cursor/ERROR_CODES/api_cursor SHA unchanged; historical FAIL reviews preserved | **PASS** | No `v27/session` or API-cursor diff; SHA unchanged; public error closed set unchanged; all three FAIL files present with FAIL verdicts. |

## 5. Blocking findings

**None.** I did not find a current defect that justifies another FAIL verdict under the approved same-process N5 scope.

## 6. Non-blocking required fixes before treating the evidence package as final-quality

### F1 — Preserve final `close_finish_failed` debt details or narrow the repair claim

**Severity: non-blocking evidence/audit defect.**

`V27UiSessionService.close()` correctly invokes `RuntimeWorker.record_shutdown_debt(..., reason="close_finish_failed")` at `v27/ui_adapter.py:761-765`, and the UI test spies that invocation at `v27/tests/test_ui_adapter.py:313-339`.

However, the final owner-close debt entry uses the same `owner-close:<owner_key>` key for all owner lifecycle debt. In the settlement-failure shutdown probe, the later forced cleanup debt overwrote the entry's `reason` and `residual_debt`:

```text
owner-close:<owner>:
  reason: cleanup_incomplete
  residual_debt: {reason: shutdown_inflight}
```

The separately recorded attempt debt remains `settle_pending`, so the required debt-retention safety property is still satisfied. Nevertheless, the specific `close_finish_failed` reason and `RuntimeError` type are not preserved in final debt evidence, even though the repair addendum says close records `close_finish_failed` debt.

Suggested correction direction: either merge/preserve multiple owner-close debt causes, use distinct debt keys for distinct causes, or adjust the documentation/test claim so it says settlement debt is retained without claiming durable `close_finish_failed` reason evidence. Add an assertion on final debt shape, not only the recording spy.

### F2 — PC-N40 golden gate metadata is stale

**Severity: non-blocking evidence metadata defect.**

The direct PC-N40 executable negative/positive matrix now lives in `v27/tests/test_runtime_recovery.py:935-958`, but `v27/tests/vectors/provider_contract_golden.json:657-664` still lists only:

```json
"gates": ["provider_contracts", "vertical_slice"]
```

`provider_contracts` does still validate the public error mapping and static no-unwired-composition boundary, but it does not execute the new direct interrupt/subscribe missing/wrong-context matrix. The row should include `runtime_recovery` or the evidence should be moved/duplicated into a listed gate.

A related minor metadata inconsistency exists for PC-N22: the final worker-boundary forged-admission negative is in `runtime_recovery` (`v27/tests/test_runtime_recovery.py:978-998`) while the row at `provider_contract_golden.json:502-508` lists only `provider_contracts`. This does not invalidate the underlying enforcement, but the golden matrix should accurately point reviewers to the direct evidence.

### F3 — Tighten close/successor test assertions to lock the verified behavior

**Severity: non-blocking test robustness improvement.**

The implementation behavior is correct, but the regression tests can more directly prevent regressions:

1. `test_ui_close_settlement_failure_still_closes_worker` should spy/assert `backend.close()` as well as provider owner close; currently backend close is verified by the implementation path and this review's probe, but not explicitly by the test.
2. `test_pc_post_successor_stale_references_rejected` should assert unchanged `gateway.send_count` around stale reuse attempts and assert old tracker eviction directly; the implementation/probe satisfy both, but the test currently emphasizes owner/context/handle and only checks owner tombstone/no debt.
3. The same test may optionally compose the supported boundary as `validate_owner_open(old_owner)` followed by `validate_send` in one helper to make explicit that the pure admission helper is intentionally stateless and owner state is the worker's responsibility.

These are small evidence-hardening fixes, not newly discovered implementation failures.

## 7. Residual risks and scoped non-claims

These remain appropriate only if kept explicit:

- `ProviderBudget` remains advisory metadata, not hard V24 budget enforcement or a second deduction authority.
- `SecretHandle` remains reserved/opaque; no broker exists and V24 legacy key ownership is not migrated.
- Python object-capability provenance is a same-process reconstruction guard, not perfect unforgeability.
- Recovery lineage intentionally does not recursively prove the baseline admission; composition must supply authentic previous admission evidence.
- `ProviderGatewayAdmission.validate_send()` is intentionally stateless. Closed-owner prevention depends on the supported composition ordering (`RuntimeWorker.validate_owner_open()` before send/finish); it is not adapter-level sandboxing against callers that deliberately bypass the worker.
- `V27UiSessionService.close()` still sets `_closed=True` before cleanup and swallows per-flight finish errors after recording debt. That is acceptable for the verified debt-preserving close semantics, but it means close is not a retryable/error-propagating shutdown API. If operator visibility or retryability is desired, that requires a separate explicit design decision.
- If `RuntimeWorker.close()` itself raises outside its internally normalized provider cleanup/close paths, `backend.close()` is still attempted through `finally`, but the service is already marked closed. This was not triggered by the repaired settlement-failure path and is not a FAIL-3 blocker, but remains a shutdown robustness boundary.
- Full DB-backed UI/vertical/M3/V24 regression results remain coordinator evidence in this review. I independently reran only socket-free provider/runtime/advanced gates and targeted memory probes.

## 8. Historical-review integrity

Observed current SHA-256 values:

```text
0f6f116e8334931b0012d4be17d9579f8e1d21f74ea37fa317394e061d37fa91  docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md
722c6cf9bc2e9f2593c3a6eb41f976d334161f0a5dd9f0f4cb583c2d59fda76a  docs/reviews/v27-supabase-design-elevation-final-rereview-2026-12-14.md
04fc78c1f795dd4b305a4f2e2bf6dbf59145a9f223568200a5c5194e5abd8532  docs/reviews/v27-supabase-design-elevation-final-acceptance-2026-12-14.md
```

All three retain their original FAIL verdicts. The repair addenda are additive and do not rewrite those verdicts.

## 9. Final conclusion

The current state satisfies the seven required final-pass confirmations at the implementation behavior level. I found **no blocking findings**. The correct verdict is **PASS_WITH_FIXES** rather than clean PASS because the final evidence package still contains the non-blocking debt-evidence overwrite and stale golden gate metadata/test-assertion gaps described in §6.
