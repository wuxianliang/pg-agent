# v26 W7 Amended Deep Plan Independent Review

日期：2026-12-08

Reviewed baseline: `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md`

- SHA-256 verified: `9cd2e3a4cbb2820ad99eda055dac0b1a412e2c9f74cd804bdc0e05237b22b597`
- Length verified: 318 lines
- Review type: PLAN review only
- Actions not performed: no plan/source modification, no `v26/w7` creation, no gate/test run, no staging, no commit, no push
- Prior review superseded for this amended baseline only: `docs/reviews/v26-w7-deep-plan-review-2026-12-08.md`

## Verdict

**PASS**

Automatic Orchestrate **may proceed** under this exact amended baseline. This PASS is limited to the spike-only plan boundary: it does not authorize production implementation or enablement, C1/C4 approval, P0 production PostgreSQL integration, P1 host imports/WASI, contract upgrade, W7 release, performance/RSS/platform/compiler-ecosystem claims, or modification of W2–W6 historical evidence.

## Source basis checked

I worked directly from the amended plan and repository sources, including:

- master W7 scope/gate: `docs/plans/v26-exploratory-validation-plan-2026-12-05.md:180-183`;
- master P1–P4 and W4/W5 inverse split: `docs/plans/v26-exploratory-validation-plan-2026-12-05.md:27-33`, `:163-172`;
- host-import debt: `v26/integration-debt.md:44-55`, `:64`;
- engine fresh-instance, nesting, import, and replay boundaries: `v26/designs/pgwasm-1.0-engine-2026-12-03.md:46-50`, `:62-66`, `:167-185`, `:276-278`;
- W6 boundary and open gaps: `v26/w6/README.md:3`, `:24-30`, `:91`; `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md:33-54`;
- offline integration boundaries/gaps: `docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:69-80`, `:269-282`, `:488-492`; `docs/reviews/v26-integration-deviation-ledger-2026-12-07.md:10-22`, `:35-58`;
- W3 gate-invalid defect record: `docs/reviews/v26-w3-gate-defects-2026-12-05.md:12-23`;
- W4/W5 inverse evidence boundary: `docs/reviews/v26-w5-conformance-matrix-2026-12-06.md:55-90`; `docs/reviews/v26-w5-deviation-ledger-2026-12-06.md:5-32`;
- transaction identity/pin/generation background: `v26/contracts/transaction-boundary-v1.md:274-280`, `:459-476`.

## Disposition of prior blocking findings

### B1 — fixed: replay is now specified as self-contained committed receipt + envelope replay

The master W7 gate requires successful chain posting, no bypass write, and replay reproducible only from receipt + envelope (`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:182-183`). The amended plan now states the required boundary explicitly:

- committed receipt/envelope must embed all pin, contract, artifact, input, output, generation, and attempt identities needed for replay (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:128`);
- `w7_replay` consumes only those committed receipt/envelope bytes or fields and must not read the current `w7_fiber_pin` row, artifact registry, or other mutable/external state (`:128`);
- the receipt envelope repeats the same embedded-identity requirement in the scratch data model (`:136`);
- `w7_replay` is only a read-only projection derived from committed receipt + envelope embedded identities, not a second authority, and is forbidden from rereading the current pin table or artifact registry (`:137`);
- replay does not re-execute the guest and does not duplicate effect (`:128`, `:187`).

This is the exact self-contained semantics missing from the prior baseline. The continued existence of a mutable `w7_fiber_pin` table for execution-time pin validation (`:134`) is not itself a violation, because replay is now explicitly prohibited from consulting it. No blocking finding remains on B1.

### B2 — fixed: inverse-ledger/inverse-replay is explicitly outside W7/P3 scope

The amended P3 row is now `pin/权威写/重放`, with adversarial coverage limited to forged pin, cross-episode use, duplicate execution identity, bypass SQL writes, and use of external mutable state during replay (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:70`). It no longer names inverse-ledger or inverse-replay as W7/P3 scope.

The only remaining inverse references are explicit exclusions/background:

- W4/W5 inverse-ledger evidence is background only, is not a W7 claim, and W4/W5 spike schema must not be copied as a production contract (`:79`);
- W7 does not implement inverse-ledger or inverse-replay; W4/W5 inverse evidence cannot count as W7 positive or adversarial coverage and cannot be marked pass in W7 summary/handoff (`:138`).

That disposition is coherent with the master plan's split: W4 owns registry authority plus inverse ledger, and W5 owns retirement plus inverse replay (`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:163-172`). W5's final spike matrix does contain inverse-positive and adversarial evidence (`docs/reviews/v26-w5-conformance-matrix-2026-12-06.md:72-86`), but the amended W7 plan correctly refuses to launder that upstream evidence into a W7 pass. No blocking finding remains on B2.

### B3 — fixed: the handoff uses truthful `w7_release_created=false` semantics

The amended handoff contract no longer asserts `w7_created=false`. It requires `production_authorized=false` and `w7_release_created=false`, and defines the latter precisely as “this spike did not create a production W7 release,” not as a claim that directory `v26/w7/` does not exist (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:249`). A mechanical search of the amended plan found no remaining `w7_created` field.

This resolves the copied-field defect from the offline integration spike, where `w7_created=false` was truthful because integration did not create `v26/w7` (`docs/plans/v26-integration-observation-spike-plan-2026-12-07.md:492`). No blocking finding remains on B3.

## Regression checklist for prior non-blocking areas

| area | result | source-backed finding |
|---|---|---|
| `invoke` adjudication | no regression | The plan again exposes the conflict: master W7 says `invoke` nesting (`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:182`), while integration debt says exploratory W7 uses wasm bodies and not host-import nesting (`v26/integration-debt.md:47-55`). It openly defines `invoke` as host-mediated spike composition, not a guest-visible host import, with no import-table entry, callback registration, or guest→host→guest nesting (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:34-48`). This is consistent with the engine design, which makes physical guest→host callback→`execute_step`→guest nesting a P1-gated path (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:62-64`, `:276-278`). |
| host-mediated scope | no regression | The plan does not claim guest-initiated cross-body calls, host-import authorization context, capability propagation/budget narrowing, callback cancellation/error firewalling, or nested/reentry/threaded fiber safety (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:52-60`). If real host import is required, the plan stops rather than silently upgrading (`:60`, `:292`). |
| P1–P4 evidence model | no regression | P1 uses fresh Store/Instance per body attempt plus a reuse negative control (`:68`), matching the engine fresh-instance invariant (`v26/designs/pgwasm-1.0-engine-2026-12-03.md:46-47`). P2 is a W7-local fault-survival slice over trap, budget, invalid request, outer abort residue, and continued scratch-backend service (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:69`), not a production firewall claim. P3 now has matched pin/write/replay positive and adversarial scope after inverse removal (`:70`). P4 uses the W6 C17/C++20 same-ABI artifacts with cross-negative rejection (`:71`), consistent with W6's actual green boundary (`v26/w6/README.md:24-30`). The 44-case matrix families and hard assertions cover those dimensions at plan level (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:170-191`). |
| W3 dependency risk | no regression | The W3 defect record invalidates W3 green as evidence but does not assert evidence fabrication (`docs/reviews/v26-w3-gate-defects-2026-12-05.md:12-15`). The amended plan correctly records W3 hashes without treating `RESULT PASS` as authoritative, re-proves only the direct dependencies inside the W7 scratch harness, fails closed if they cannot be established, and keeps production epoch/hard wall-clock/host-import/nested/crash/multi-backend dimensions forbidden (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:84-91`). |
| gap dispositions | no regression | `W6-MISS-02..09` and `V26-INT-MISS-01..05` are all carried open or advanced only spike-only, with production catalog/executor, host imports, performance, fingerprint, independent toolchain, global/table freshness, RSS/deallocation, diagnostic accounting, crash-time evidence, and the post-trap/KR deviation still open (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:197-211`). This matches the upstream open-gap ledgers (`docs/reviews/v26-integration-deviation-ledger-2026-12-07.md:14-18`, `:39-46`; `v26/w6/README.md:91`). The plan explicitly forbids pass-by-citation (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:211`). |
| lane exclusivity | no regression | Lanes A/B/C/coordinator have disjoint write domains; W2–W6, contracts, designs, root manifests, `.gitignore`, and `uv.lock` are read-only; DuckDB, real providers, network, and dependency installation are prohibited; evidence/handoff creation is reserved to the authoritative gate (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:217-228`). |
| gate/evidence/closeout discipline | no regression | The plan names one authoritative command and spike-only token (`:232-242`), prohibits narrow validation from creating real evidence/handoff, requires one authoritative run per phase with red/crash stop, uses run-scoped `O_EXCL` canonical secret-scanned confined evidence, and requires green-only handoff, exact source/run review, read-only closeout, per-path audit, one non-amend commit, and non-force push (`:244-251`, `:275-285`). Stop conditions cover bypass writes, duplicate effects, receipt/effect mismatch, unknown auto-retry, gate red/crash, and review FAIL (`:287-298`). |
| degraded Deep Plan disclosure | no regression | The degraded path is disclosed as a Token Plan exhaustion/direct-source synthesis path, not an Oracle verdict, and independent technical review is still mandatory (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:5`). This review is that independent plan review; it is not an implementation or gate review. |

## Implementation obligations preserved by this PASS

These are already in the plan and are not new review conditions:

1. Replay must implement the literal committed-receipt/envelope-only boundary. Any implementation read of current pin state, artifact registry, or other mutable/external state during `w7_replay` violates the reviewed plan.
2. The initial 44-case matrix may be corrected only before the gate and only by updating plan and matrix first; post-gate count editing is prohibited (`docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md:170`).
3. W6/offline-integration reuse must preserve the documented zero-import admission, expected-ABI, byte/core/cwasm, freshness, and fail-closed ordering rather than treating upstream PASS as W7 authorization (`:77-78`, `:122-128`, `:152-166`).
4. Inverse-ledger/inverse-replay must remain absent from W7 claims, matrix pass accounting, summary, and handoff (`:138`).
5. Any request to upgrade host-mediated `invoke` into a real guest-visible host import is a stop condition, not an Orchestrate implementation choice (`:60`, `:292`).

## Conclusion

The three prior blockers are actually fixed in the amended baseline, and the prior non-blocking areas show no regression. I found no source-backed blocking defect in the amended plan.

**Verdict: PASS**

Automatic Orchestrate may proceed under the exact reviewed SHA-256 baseline.

Review file: `docs/reviews/v26-w7-amended-deep-plan-review-2026-12-08.md`
