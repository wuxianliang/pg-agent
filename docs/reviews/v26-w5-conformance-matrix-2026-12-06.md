# v26 W5 conformance matrix · 2026-12-06
状态：**FINAL GREEN spike-only**。本矩阵只覆盖 `docs/plans/v26-w5-retirement-inverse-plan-2026-12-06.md` 的 spike 边界；不是生产验收矩阵。
## Authoritative result
| item | value |
|---|---|
| run id | `w5-20261206T055651Z-62778x419000` |
| command | `uv run --frozen python v26/w5/run_checks.py` |
| exit/result | `0` / `RESULT PASS` |
| counts | `pass=33, fail=0, missing=0, not_applicable=1` |
| summary SHA-256 | `9d9d52d5b9313ae8d566e16851f1052be7c7265bd38a0603e0c9a926326893d6` |
| index SHA-256 | `34f4a2233fc55224430ab3659136e685bc47b51e4d7b77332c7853958fc573d2` |
| handoff | `v26/w5/handoff/w5-20261206T055651Z-62778x419000/w5-to-w7.json` |
| handoff SHA-256 | `4c1da5b39c28248823d9207aa44341c73ec092eb698ccecf5522a6b8be0bb267` |
| hard assertions | `33/33 pass` |
| errors | all four channels empty |
## Gate cells

| cell | lane | status | provenance | overlap semantics | evidence ref |
|---|---|---|---|---|---|
| `W5-01a-two-generation-stale` | A | **pass** | runtime | not_applicable | `` |
| `W5-01b-one-generation-stale` | A | **pass** | runtime | not_applicable | `` |
| `W5-01c-positive-current-owner` | A | **pass** | runtime | not_applicable | `` |
| `W5-02a-missing-target` | A | **pass** | runtime | not_applicable | `` |
| `W5-02b-same-id-different-version` | A | **pass** | runtime | not_applicable | `` |
| `W5-02c-partial-domain-mismatch` | A | **pass** | runtime | not_applicable | `` |
| `W5-02d-positive-exact-reclaim` | A | **pass** | runtime | not_applicable | `` |
| `W5-02e-ordinary-inverse-error` | A | **pass** | runtime | not_applicable | `` |
| `W5-02f-outer-abort-control` | A | **pass** | runtime | not_applicable | `` |
| `W5-02g-consumed-retry-adopt` | A | **pass** | runtime | not_applicable | `` |
| `W5-02h-identity-mismatch-rejected` | A | **pass** | runtime | not_applicable | `` |
| `W5-02i-failed-resume-no-auto-retry` | A | **pass** | runtime | not_applicable | `` |
| `W5-02j-corrupt-stop-regression` | A | **pass** | fixture_injected | not_applicable | `` |
| `W5-02k-first-seal-scan-defer-and-seal` | A | **pass** | runtime | not_applicable | `` |
| `W5-CS-01-intent-seal-defer` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-02-planned-duplicate-adopt-conflict` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-03-control-fence-revalidation` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-04-success-settle-atomic` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-05-conditional-rejected-no-consume` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-06-explicit-failure-zero-new` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-07-unknown-reconcile-original` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-08-settle-response-lost-adopt` | B | **pass** | runtime | not_applicable | `` |
| `W5-CS-09-degraded-audit-separated` | B | **pass** | fixture_injected | not_applicable | `` |
| `W5-CS-10-pre-dispatch-crash-same-attempt` | B | **pass** | runtime | not_applicable | `` |
| `W5-03a-inflight-share-drain` | C | **pass** | runtime | drain_chain | `` |
| `W5-03b1-retire-requested-root-gap-rejected` | C | **pass** | runtime | not_applicable | `` |
| `W5-03b2-unloading-closed-absent-rejected` | C | **pass** | runtime | not_applicable | `` |
| `W5-03b3-nested-lazy-inertia-boundary` | C | **not_applicable** | runtime | not_applicable | `` |
| `W5-03c-teardown-safe-along-pin` | C | **pass** | runtime | not_applicable | `` |
| `W5-03d-close-blocked-by-relied` | C | **pass** | runtime | not_applicable | `` |
| `W5-03e-close-after-relied-clear` | C | **pass** | runtime | not_applicable | `` |
| `W5-03f-ordinary-prefix-adversary` | C | **pass** | runtime | not_applicable | `` |
| `W5-03g-close-blocked-by-failure-or-debt` | C | **pass** | runtime | not_applicable | `` |
| `W5-03h-empty-ledger-close-seal-scan` | C | **pass** | runtime | not_applicable | `` |

## Hard assertions

| assertion | state | source cells |
|---|---|---|
| `abc_stale_inverse_all_blocked` | **pass** | `W5-01a-two-generation-stale`, `W5-01b-one-generation-stale` |
| `authority_auditor_projection_exact` | **pass** | `W5-03f-ordinary-prefix-adversary` |
| `authorized_write_surfaces_closed_in_spike` | **pass** |  |
| `close_guard_relied_exact` | **pass** | `W5-03d-close-blocked-by-relied`, `W5-03e-close-after-relied-clear` |
| `compensation_control_tx_boundaries_exact` | **pass** | `W5-CS-01-intent-seal-defer`, `W5-CS-03-control-fence-revalidation`, `W5-CS-10-pre-dispatch-crash-same-attempt` |
| `compensation_debt_blocks_suffix_and_close` | **pass** | `W5-CS-05-conditional-rejected-no-consume`, `W5-CS-06-explicit-failure-zero-new`, `W5-CS-07-unknown-reconcile-original`, `W5-CS-09-degraded-audit-separated`, `W5-03g-close-blocked-by-failure-or-debt` |
| `compensation_identity_fence_revalidation_exact` | **pass** | `W5-CS-02-planned-duplicate-adopt-conflict`, `W5-CS-03-control-fence-revalidation`, `W5-CS-04-success-settle-atomic`, `W5-CS-07-unknown-reconcile-original`, `W5-CS-08-settle-response-lost-adopt` |
| `corrupt_stop_regression_exact` | **pass** | `W5-02j-corrupt-stop-regression` |
| `degraded_evidence_separate_and_not_exact_prefix` | **pass** | `W5-CS-09-degraded-audit-separated` |
| `evidence_write_outside_transaction` | **pass** |  |
| `external_settle_revalidation_exact` | **pass** | `W5-CS-04-success-settle-atomic`, `W5-CS-05-conditional-rejected-no-consume`, `W5-CS-06-explicit-failure-zero-new` |
| `final_close_independent_tx_exact` | **pass** | `W5-03e-close-after-relied-clear`, `W5-03h-empty-ledger-close-seal-scan` |
| `inflight_landed_before_seal_exact` | **pass** | `W5-03a-inflight-share-drain` |
| `inverse_failed_not_auto_retried_or_skipped` | **pass** | `W5-02i-failed-resume-no-auto-retry` |
| `inverse_intake_seal_exact` | **pass** | `W5-02k-first-seal-scan-defer-and-seal`, `W5-CS-01-intent-seal-defer` |
| `inverse_success_atomic` | **pass** | `W5-01c-positive-current-owner`, `W5-02d-positive-exact-reclaim`, `W5-CS-04-success-settle-atomic` |
| `new_version_effect_preserved` | **pass** | `W5-01a-two-generation-stale`, `W5-01b-one-generation-stale` |
| `ordinary_admission_fail_closed_exact` | **pass** | `W5-03b1-retire-requested-root-gap-rejected`, `W5-03b2-unloading-closed-absent-rejected` |
| `ordinary_inverse_error_boundary_exact` | **pass** | `W5-02e-ordinary-inverse-error` |
| `ordinary_readers_cannot_rely_on_partial_prefix` | **pass** | `W5-03f-ordinary-prefix-adversary` |
| `outer_abort_zero_residue` | **pass** | `W5-02f-outer-abort-control` |
| `ownership_failure_rows_exact` | **pass** | `W5-01a-two-generation-stale`, `W5-01b-one-generation-stale`, `W5-02a-missing-target`, `W5-02b-same-id-different-version`, `W5-02c-partial-domain-mismatch` |
| `positive_inverse_reclaims_only_own_contribution` | **pass** | `W5-01c-positive-current-owner`, `W5-02d-positive-exact-reclaim` |
| `post_commit_observer_exact` | **pass** | `W5-01c-positive-current-owner`, `W5-02d-positive-exact-reclaim`, `W5-02e-ordinary-inverse-error`, `W5-03a-inflight-share-drain` |
| `post_seal_no_forward_inverse_append_empty` | **pass** | `W5-03b1-retire-requested-root-gap-rejected`, `W5-03b2-unloading-closed-absent-rejected`, `W5-03c-teardown-safe-along-pin` |
| `retirement_lock_order_exact` | **pass** | `W5-01a-two-generation-stale`, `W5-01b-one-generation-stale`, `W5-02c-partial-domain-mismatch` |
| `retirement_retry_identity_exact` | **pass** | `W5-02g-consumed-retry-adopt`, `W5-02h-identity-mismatch-rejected` |
| `teardown_safe_along_pin_exact` | **pass** | `W5-03c-teardown-safe-along-pin` |
| `unexpected_missing_empty` | **pass** |  |
| `unexplained_committed_rows_empty` | **pass** |  |
| `w4_input_provenance_pin_exact` | **pass** |  |
| `zero_new_dispatch_after_failure_or_unknown` | **pass** | `W5-CS-05-conditional-rejected-no-consume`, `W5-CS-06-explicit-failure-zero-new`, `W5-CS-07-unknown-reconcile-original`, `W5-CS-08-settle-response-lost-adopt`, `W5-CS-10-pre-dispatch-crash-same-attempt` |
| `zero_new_effect_after_failure_or_unknown` | **pass** | `W5-CS-05-conditional-rejected-no-consume`, `W5-CS-06-explicit-failure-zero-new`, `W5-CS-07-unknown-reconcile-original`, `W5-CS-08-settle-response-lost-adopt`, `W5-CS-10-pre-dispatch-crash-same-attempt` |

## Required cross-cutting facts

| requirement | state | evidence |
|---|---|---|
| W4 input provenance exact | pass | `w4-20261205T203321Z-59514x324000` plus exact summary/handoff SHA-256 pins in summary preflight |
| write surfaces closed in spike | pass | audit complete; 115 registered connections, 1234 statement surfaces; no unauthorized/unapproved/unexplained rows |
| evidence write outside transaction | pass | evidence write errors empty; `index_written_last=true`; run-scoped `O_EXCL` immutable tree |
| unexpected missing empty | pass | `unexpected_missing=[]`; reference missing `[]` |
| network/provider forbidden | pass | summary environment `network_accessed=false`, `real_provider_accessed=false` |

## MISS dispositions

| MISS | emitted | disposition |
|---|---:|---|
| `W4-MISS-01` | false | 保持 production/formal gap |
| `W4-MISS-02` | false | owner/formal gap |
| `W4-MISS-03` | false | formal gap |
| `W4-MISS-04` | true | 保持方法债务 |
| `W4-MISS-05` | false | 保持 missing unless dependency |
| `W4-MISS-06` | true | 部分验证 |
| `W4-MISS-07` | false | owner/formal escalation |
| `W4-MISS-08` | true | 直接验证最小 spike control/evidence slice |
| `W4-MISS-09` | true | 直接验证核心目标 |
| `W4-MISS-10` | true | 部分验证 |
| `W4-MISS-11` | false | owner/formal gap |
| `W4-MISS-12` | false | 最小绑定决策已做：scratch-only required |
| `W4-MISS-13` | false | 部分验证 |
| `W4-MISS-14` | false | 保持 missing/formal |
| `W4-MISS-15` | true | 直接验证核心项 |
| `W4-MISS-16` | true | 部分验证最小 identity/reconcile slice |
| `W4-MISS-17` | true | 保持 direct-overlap missing |
| `W4-MISS-18` | true | 保持 direct-overlap missing |

`W5-03b3-nested-lazy-inertia-boundary` is reference-only `not_applicable` by plan; it is not an unexpected missing and not a pass.
