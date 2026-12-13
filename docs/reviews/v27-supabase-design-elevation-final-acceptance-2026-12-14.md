# V27 N5 Supabase Design Elevation — Final Acceptance Review

- Date: 2026-12-14
- Reviewer: final independent read-only review agent
- Verdict: **FAIL**
- Reviewed state: current uncommitted post-re-review repair worktree, HEAD `d27bcce v27: correct provider error mapping to public closed set`
- Prior FAIL reviews preserved:
  - `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md`
  - `docs/reviews/v27-supabase-design-elevation-final-rereview-2026-12-14.md`

## 1. Verdict

**FAIL.** The final repair is real and substantial, but the current state still does not satisfy the approved N5 completion definition.

Confirmed as repaired or still valid:

1. the normal completed-exception UI close path no longer raises `AttributeError`; `RuntimeWorker.result_from_send_exception()` exists and the ordinary normalization path reaches `worker.close()` and `backend.close()`;
2. a late `finish_dispatch()` after bounded worker close now fails closed with `owner_state_invalid` before tracker mutation or `status/reconcile/interrupt`;
3. the final worker admission boundary re-runs the catalog direct-secret denylist; forged digest-matching admissions are rejected before driver/start/send;
4. recovery budget lineage rejects missing lineage, widening, and reset-to-none while accepting equal/narrowed budgets;
5. principal mismatch and closed-owner send composition fail before external provider send;
6. README/matrix counts are now internally consistent with the final evidence counts;
7. public API/cursor bytes, `CONTRACT_VERSION=1`, the public error closed set, and `api_cursor_golden.json` SHA remain unchanged;
8. both historical FAIL reviews remain present and the repair addenda do not rewrite them.

Blocking issues remain:

1. **UI close still does not guarantee `worker.close()`/`backend.close()` when completion settlement of an exceptional flight raises.** The flight loop sits before the `try/finally`; because `_closed` is set first, the failed close cannot be retried. A real `RuntimeWorker` memory probe left the owner unclosed, provider cleanup/close uncalled, backend close uncalled, and only local settle debt recorded.
2. **PC-N40 still lacks direct executable interrupt/subscribe missing-context/wrong-binding evidence.** The new test validates `send` admission, not the optional verbs. A direct probe of production-normalizable `FakeExecutorGateway` showed `interrupt(..., context=None)` is accepted and recorded.
3. **PC-N12/PC-N41 still lack a direct actual-successor stale-reference reuse negative.** The added test completes the old terminal barrier and uses a synthetic mutated context, but does not establish a successor binding/dispatch and then reuse retained old owner/context/handle/debt references through the supported boundary.
4. Consequently, the documentation's unconditional full PC-N01–PC-N42 PASS claim remains stronger than the executable evidence.

This verdict is not a claim that the implementation direction is wrong. The owner-open fix, catalog boundary, recovery lineage, and public freeze are genuine. The remaining failure is lifecycle-close robustness plus evidence/contract closure at the approved matrix strength.

## 2. Inputs reviewed

- `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md` — FAIL-1, preserved
- `docs/reviews/v27-supabase-design-elevation-final-rereview-2026-12-14.md` — FAIL-2, preserved
- `docs/reviews/v27-supabase-design-elevation-2026-12-13.md` — including repair addenda §11/§12
- `docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`
- `v29/.scratch/g2/v27-n5-final-evidence-20261214.json`
- `v27/providers/{__init__,base,fake,gateway,v24_model,v25_executor,v26_executor}.py`
- `v27/runtime/{provider_context,worker,recovery}.py`
- `v27/ui_adapter.py`
- `v27/tests/test_{provider_contracts,runtime_recovery,ui_adapter,vertical_slice,advanced_contracts,v24_model_provider}.py`
- `v27/tests/vectors/{api_cursor_golden,provider_contract_golden,provider_gateway_golden}.json`
- `v27/README.md`, `docs/reviews/v27-conformance-matrix-2026-12-08.md`, `docs/reviews/v27-deviation-ledger-2026-12-08.md`

## 3. Independent checks performed

### 3.1 Hash, freeze, and documentation consistency checks

- Recomputed all 24 `artifact_sha256` entries in `v29/.scratch/g2/v27-n5-final-evidence-20261214.json` against current worktree bytes: **24/24 matched**.
- Recomputed `api_cursor_golden.json` SHA-256:

  ```text
  739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8
  ```

  This matches the evidence JSON and provider-contract golden declaration.
- `git diff --exit-code HEAD -- v27/session v27/tests/vectors/api_cursor_golden.json` returned `0`; no public session/API/cursor diff.
- `CONTRACT_VERSION == 1`; `ERROR_CODES` contains 20 existing public codes; `permission_denied` is absent.
- No tracked `v24/**`, SQL, or `v29/**` implementation file is modified in the current diff.
- README final counts and matrix final counts match the evidence JSON: contracts 246, vertical 125, V24 model 32, UI 53, recovery 272, event 44, delegation 33, advanced 202, provider 629.
- No stale pre-repair count literals `UI 43`, `recovery 236`, or `provider 628` remain in the README/matrix locations checked.

### 3.2 Memory/socket-free gates independently rerun

With provider environment variables unset and bytecode writing disabled:

```text
v27/tests/test_runtime_recovery.py   -> [passed] ... cases=272
v27/tests/test_provider_contracts.py -> [passed] ... cases=629
v27/tests/test_advanced_contracts.py -> [passed] ... cases=202
```

These gates include their own network/tripwire assertions. I did not treat them as DB-backed UI acceptance.

### 3.3 Targeted pure in-memory probes

The following probes used only in-memory fakes/stubs; no database, provider, network socket, or real journal was opened:

1. normal UI completed-exception close control flow:
   - normalization called;
   - `finish` called;
   - `worker_close` called;
   - `backend_close` called;
   - no `AttributeError`.
2. exceptional-flight settlement-failure close control flow using real `RuntimeWorker`:

   ```text
   close_error: settlement store unavailable
   backend_close_calls: 0
   worker_close_receipts: 0
   owners_remaining: 1
   provider_cleanup_calls: 0
   provider_closed_owners: 0
   service_closed_flag: true
   ```

3. late finish after close:

   ```text
   late_error: owner_state_invalid
   status_calls: []
   reconcile_calls: []
   interrupt_calls: []
   sends: 1   # only the original pre-close send
   ```

4. forged digest-matching catalog-secret admission:

   ```text
   error: catalog_secret_direct
   driver_steps: 0
   starts: 0
   sends: 0
   ```

5. recovery lineage matrix:

   ```text
   missing_previous: recovery admission budget lineage
   equal: ok
   narrowed: ok
   widened: recovery admission budget widening
   reset_to_none: recovery admission budget widening
   ```

6. principal mismatch:

   ```text
   error: incarnation_mismatch
   driver_steps: 0
   starts: 0
   sends: 0
   ```

7. direct raw optional-verb probe:

   ```text
   FakeExecutorGateway.interrupt(owner, "rk-missing", context=None)
     -> accepted=true, delivery=accepted
   interrupt_recorded: ["rk-missing"]
   FakeExecutorGateway.subscribe(owner, context=None)
     -> ()

   V24ModelGateway.interrupt(..., context=None)
     -> accepted=false, delivery=not_dispatched
   V24ModelGateway.subscribe(..., context=None)
     -> ()
   ```

### 3.4 Checks not performed

- I did not run the full DB-backed vertical/UI/M3/V24 suite, did not open a database connection, did not contact a real provider, and did not modify implementation files.
- The required `context_builder` review call failed server-side with `Context Builder discovery finished without its MCP route`. This limitation is disclosed rather than hidden.
- A supplementary `ask_oracle` review was collected. One lane returned no substantive review content; the other independently identified the same close-guarantee and PC evidence concerns. All material claims used here were independently checked against source and the memory probes above; Oracle output is not primary evidence.

## 4. Required confirmation matrix

| Required item | Result | Assessment |
|---|---|---|
| 1. UI completed-exception close no longer raises `AttributeError`; `worker.close`/`backend.close` must be reached | **FAIL / partially repaired** | Ordinary exceptional future path is repaired, but close is still bypassable when `finish_dispatch()` raises during settlement. See B1. |
| 2. Late finish after close fails closed before `status/reconcile/interrupt` | **PASS** | `finish_dispatch()` validates owner-open first; probe produced `owner_state_invalid` and zero provider verbs. |
| 3. PC-N12/N13/N40/N41 have direct executable evidence; PC-N01–N42 no unexplained `not_run` | **FAIL** | Matrix shape has PC-N01–N42 exactly once and no literal `not_run`, but N12/N40/N41 remain partial at approved strength; N13 is adequate only with the explicit scoped no-reserved-verbs interpretation. See §5–§6. |
| 4. Catalog denylist, recovery budget lineage, principal/owner-open boundaries remain valid | **PASS with composition-scope caveat** | Independent probes confirm fail-closed behavior before external start/send. Owner-open is a same-process composition boundary, not adapter-level sandboxing. |
| 5. README/matrix counts agree with final evidence: UI 53, recovery 272, provider 629 | **PASS** | Counts are consistent; stale pre-repair count literals are absent. |
| 6. Public API/cursor/ERROR_CODES and `api_cursor_golden` SHA unchanged | **PASS** | No public diff; SHA and closed set unchanged. |
| 7. Historical FAIL reviews preserved; docs do not confuse pre/post repair | **PASS for preservation / FAIL for final claims** | FAIL reviews are preserved and addenda are clearly post-repair. However final matrix/review claims of direct full PC PASS are not accurate under B2–B4. |

## 5. Blocking findings

### B1 — UI close can still bypass `worker.close()` and `backend.close()` when exceptional-flight settlement fails

**Severity: blocking. Affects S-05 lifecycle closure and shutdown-with-inflight/uncertainty handling.**

`V27UiSessionService.close()` at `v27/ui_adapter.py:748-764` currently does:

1. sets `_closed = True` before cleanup;
2. shuts down the IO executor;
3. loops over completed flights and calls `self.worker.finish_dispatch(...)`;
4. only after that loop enters:

   ```python
   try:
       self.worker.close()
   finally:
       self.backend.close()
   ```

`RuntimeWorker.finish_dispatch()` can legitimately raise after preserving settle debt. In particular, `driver.complete()` failure is caught, recorded as `settle_pending`, and then re-raised at `v27/runtime/worker.py:571-579`. That is exactly a plausible uncertainty path when external IO has already occurred and local settlement evidence cannot be committed.

The real-worker memory probe therefore produced:

```text
close_error: settlement store unavailable
backend_close_calls: 0
worker_close_receipts: 0
owners_remaining: 1
provider_cleanup_calls: 0
provider_closed_owners: 0
service_closed_flag: true
```

This means the provider owner was not cleanup/closed, the backend was not closed, and `_closed=True` prevents a later close call from retrying the path. The existing executable test `test_ui_close_normalizes_completed_exceptional_flight` at `v27/tests/test_ui_adapter.py:273-295` covers only the successful settlement path and checks debt/`_closed`; it does not inject settlement failure or spy on `worker.close()`/`backend.close()`.

Required correction direction: restructure close so flight finalization itself is inside cleanup-aware `try/finally` nesting; always attempt both `worker.close()` and `backend.close()` even if normalization/finish/settlement raises, while preserving the first error after cleanup. Do not mark the service irrevocably closed before those attempts. Add an executable completed-exception plus settlement-failure close test with close spies.

### B2 — PC-N40 remains unsupported at the approved direct-negative strength; the fake optional-verb path accepts missing context

**Severity: blocking for S-07/S-08 evidence integrity and potentially implementation-relevant if optional verbs are wired.**

The approved row is:

```text
PC-N40 interrupt/subscribe 缺 context 或 binding 错误 -> 零 callback/subscription；公共错误码映射有效
```

The added test `test_pc_optional_verb_context_matrix_zero_callbacks` at `v27/tests/test_runtime_recovery.py:921-942` does **not** call `interrupt()` or `subscribe()`. It calls `ProviderGatewayAdmission.validate_send()` with:

- a dispatch whose context is `None`;
- a dispatch whose context has a wrong incarnation.

It then asserts that `gateway.interrupt_calls`, `status_calls`, and `reconcile_calls` are empty. Those calls are empty because the test never invokes the optional verbs. The static scan at `v27/tests/test_provider_contracts.py:971-974` likewise proves only that current worker/UI composition does not contain `gateway.interrupt` or `gateway.subscribe`; it is not executable evidence of behavior under missing/wrong context inputs.

This is not merely a missing test nuance. `FakeExecutorGateway` declares production-capable contract values (`conformance_only=False`, interrupt/subscribe capabilities true), but `_validate_optional_context()` at `v27/providers/fake.py:98-100` returns immediately when `context is None`; `interrupt()` at `v27/providers/fake.py:189-192` then records the request and returns accepted. The independent probe reproduced:

```text
interrupt_result: accepted=true, delivery=accepted
interrupt_recorded: ["rk-missing"]
```

`V24ModelGateway` truthfully returns `not_dispatched` and empty subscription, so the current production V24 path has zero external effect. Nevertheless, PC-N40 is written as a missing/wrong-context negative, not merely as a truthfulness positive. Either the contract needs an explicit optional-verb admission boundary and direct executable tests, or the row must be formally narrowed through an approved deviation. Neither is present.

Additional evidence-mapping defect: the golden row for PC-N40 lists gates `provider_contracts` and `vertical_slice`; the new optional-context test lives in `runtime_recovery`, which is not listed for that row. This does not cause the failure by itself, but it reinforces that the matrix claim and actual evidence are not aligned.

### B3 — PC-N12/PC-N41 still do not test stale reuse after an actual successor binding

**Severity: blocking for S-07/S-08 evidence integrity.**

`test_pc_post_successor_stale_references_rejected` at `v27/tests/test_runtime_recovery.py:885-918` is improved and useful, but it is not yet the approved negative. It:

1. prepares and finishes one old dispatch;
2. runs the terminal barrier for the old binding;
3. checks old owner rejection through `validate_owner_open()`;
4. constructs a synthetic `stale_context` by `dataclasses.replace(... run_id="successor-run", binding_generation+1, incarnation_id="successor-incarnation")`;
5. validates the old capability handle against that synthetic context;
6. checks owner/tracker/debt maps are empty.

What it does not do:

- attach or prepare an actual successor binding/dispatch for the same session;
- retain references across that real successor transition;
- attempt to reuse the retained old owner plus old context plus old handle through the supported send/admission boundary and assert zero send;
- demonstrate stale debt-reference behavior after the successor beyond observing that the old positive teardown had no debt.

The vertical test at `v27/tests/test_vertical_slice.py:230-260` does perform a real terminal successor and confirms cleanup/close/eviction, but it does not attempt old owner/context/handle reuse afterward. Combining a positive successor test with a synthetic stale-context unit test is supportive evidence, not the direct executable negative required by PC-N12/PC-N41.

This is an evidence gap rather than a proven implementation failure: the owner tombstone/receipt design likely rejects stale owners correctly. But N5 completion requires executable negative evidence at matrix strength, not inference.

### B4 — The unconditional full PC matrix PASS claim remains inaccurate

**Severity: blocking for evidence integrity.**

The matrix shape check is valid: `provider_contract_golden.json` contains PC-N01–PC-N42 exactly once, each row has non-empty negative/expected/positive evidence text, and no literal `not_run` exists. The memory-only provider/runtime/advanced gates are green.

However, shape plus green gates does not prove every row at the approved negative strength. Because PC-N12, PC-N40, and PC-N41 remain partial/unsupported as described above, the following current claims are stronger than the evidence:

- `docs/reviews/v27-conformance-matrix-2026-12-08.md:333` — `PC-N01–PC-N42 executable matrix | PASS`
- `docs/reviews/v27-conformance-matrix-2026-12-08.md:358-359` — direct post-successor and PC-N40 repairs marked PASS
- `docs/reviews/v27-supabase-design-elevation-2026-12-13.md:199-203` — repair addendum claiming direct PC-N12/N40/N41 evidence and final green matrix
- `v27/README.md:377` — reference to full PC-N01–PC-N42 results as recorded PASS evidence

Required correction direction: either implement the missing executable evidence/contract corrections and rerun the relevant gates, or explicitly narrow the approved matrix through an authorized deviation. Do not leave the current unconditional PASS wording.

## 6. PC-N12/N13/N40/N41 detailed assessment

| Row | Final assessment | Evidence assessment |
|---|---|---|
| PC-N12 | **PARTIAL** | Old owner rejection and synthetic successor-context handle mismatch are executable, but no actual successor binding/dispatch is established before stale reuse. No direct zero-send reuse matrix. |
| PC-N13 | **PASS for repaired late-finish scope; scoped caveat for full verb row** | `test_pc_late_finish_after_close_rejected_before_status` at `v27/tests/test_runtime_recovery.py:945-959` directly proves late finish fails before status/reconcile/interrupt. Closed-owner restart is rejected before external send. `gateway.reconcile` and `gateway.interrupt` remain unwired in N5 composition; this is acceptable only under the explicit scoped composition-impossibility interpretation, not as a literal all-verb adapter matrix. |
| PC-N40 | **FAIL/UNSUPPORTED** | No direct interrupt/subscribe missing-context or wrong-binding invocation exists; fake interrupt accepts missing context. See B2. |
| PC-N41 | **PARTIAL** | Positive eviction is well evidenced; direct stale post-successor reuse of retained owner/context/handle/debt references is not. See B3. |

Rows outside these four were not re-audited line-by-line to the same depth in this final acceptance pass, but the prior FAIL reviews already assessed them, the relevant memory-only gates are green, and the final repairs did not appear to weaken their evidence. They are not the basis for this FAIL verdict.

## 7. Boundaries independently confirmed

1. **Catalog direct-secret denylist.** `RuntimeWorker._validate_admission()` re-runs `validate_catalog_secret_denylist()` before digest/budget validation at `v27/runtime/worker.py:199-221`, and `prepare_dispatch()` invokes it before driver claim at `v27/runtime/worker.py:475-488`. The forged digest-matching admission probe produced `catalog_secret_direct` with zero driver steps, owner starts, and sends.
2. **Recovery budget lineage.** `validate_recovery_admission()` at `v27/runtime/recovery.py:254-305` requires previous admission for budget-bearing recovery, validates previous shape without recursive baseline lineage, rejects widening/reset-to-none, and accepts equal/narrowed budgets. The independent matrix probe matched that behavior.
3. **Principal boundary.** `_validate_admission()` rejects mismatched `expected_principal` before driver step; probe produced `incarnation_mismatch` with zero driver/start/send.
4. **Owner-open boundary before external send/finish.** `validate_owner_open()` rejects owners with close receipts or missing owner registration at `v27/runtime/worker.py:223-226`; `finish_dispatch()` checks it before tracker/driver/provider reconciliation at `v27/runtime/worker.py:554-558`; `pump()` checks before `gateway.send()` at `v27/runtime/worker.py:606-608`; UI submits IO only after the same check at `v27/ui_adapter.py:735-738`.
5. **Late finish after close.** The probe produced `owner_state_invalid` and zero status/reconcile/interrupt calls. This closes the narrow re-review R2 implementation bug.

Scoped caveat: owner-open enforcement is a same-process composition boundary. It is not a claim that a caller bypassing the worker cannot invoke raw adapter methods. The documentation now partly acknowledges this for close semantics; PC-N40 remains problematic because its row explicitly concerns optional-verb context negatives.

## 8. Public API/cursor/error freeze

This item is clean:

- `CONTRACT_VERSION=1` unchanged.
- `v27/session` and `v27/tests/vectors/api_cursor_golden.json` have no diff from HEAD.
- `api_cursor_golden.json` SHA-256 remains `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`.
- Internal provider rejection mapping still targets only existing `ERROR_CODES`; `permission_denied` is absent.
- No new public API/cursor/error surface was introduced.

## 9. Documentation and historical-review integrity

- FAIL-1 and FAIL-2 review files are both present, retain their FAIL verdicts, and are explicitly referenced by the repair addenda. Their current SHA-256 values observed in this review are:

  ```text
  0f6f116e8334931b0012d4be17d9579f8e1d21f74ea37fa317394e061d37fa91  final-review
  722c6cf9bc2e9f2593c3a6eb41f976d334161f0a5dd9f0f4cb583c2d59fda76a  final-rereview
  ```

- Matrix and ledger diffs relative to HEAD are append-only by numstat (`49/0` and `36/0`). `v27/README.md` still rewrites a small number of top-level metadata/final non-claim lines (`70/4`), as prior reviews already observed; this is not the basis for FAIL but should not be described as strict byte-for-byte append-only.
- Count drift is repaired: README, matrix, and evidence agree on UI 53, recovery 272, provider 629, and no stale `43/236/628` count literals remain in the checked final-count locations.
- The remaining documentation defect is substantive rather than numerical: final PASS/direct-evidence claims outrun the actual PC evidence because of B2–B4.

## 10. Residual risks and non-claims that remain appropriate

These are acceptable only if they remain explicit:

- `ProviderBudget` is advisory metadata, not hard V24 budget enforcement and not a second deduction authority.
- `SecretHandle` is reserved/opaque; no broker exists and V24 legacy key ownership is not migrated.
- Python object-capability provenance is a same-process reconstruction guard, not perfect unforgeability.
- Recovery lineage does not recursively prove the baseline admission; composition must supply authentic previous admission evidence.
- The DB-backed UI/vertical/M3/V24 regression results are coordinator evidence claims in this review; I independently reran only memory/socket-free gates and probes.
- Closed-owner restart can perform local post-claim rejection settlement before external send is blocked; this review did not treat that as a violation because the approved PC-N13 zero side-effect boundary is external send/status/reconcile/interrupt, but the ordering should remain documented.

## 11. Required corrections before any PASS verdict

1. Restructure `V27UiSessionService.close()` so worker/backend close attempts are guaranteed even when completed-flight normalization, settlement, or finish raises; add an executable completed-exception + settlement-failure close test with spies.
2. Define and enforce the supported v1 optional-verb admission boundary for interrupt/subscribe, or explicitly narrow PC-N40 through an approved deviation. If the row remains as written, add direct missing-context/wrong-binding interrupt/subscribe invocations proving zero callback/subscription and correct public error mapping.
3. Add direct actual-successor stale-reference tests for PC-N12/PC-N41: establish a real successor binding/dispatch, then attempt retained old owner/context/handle/debt reuse through the supported boundary and assert fail-closed zero send while the successor remains usable.
4. Align matrix gate membership and PASS wording with the actual evidence after the above repairs; do not claim direct PC-N12/N40/N41 evidence before it exists.
5. Rerun the required standalone gates after repair and update the evidence JSON/counts only from real runs.
