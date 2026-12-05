# v26-W4 权威行锁与逆账本 — conformance matrix（final green spike-only）

日期：2026-12-05（final addendum 2026-12-06） · 状态：**CURRENT FINAL GREEN spike-only / authoritative gate pass** · 性质：spike 证据矩阵，不是生产批准

正式命令：`uv run --frozen python v26/w4/run_checks.py`

> **当前权威状态（2026-12-06 infra-repair final addendum）**：唯一 infra-repair authoritative full gate `w4-20261205T203321Z-59514x324000` exit 0 / `RESULT PASS`，当前结论为 **green spike-only**。本文件中未加时间限定的“final/red/checkpoint”表述若位于历史小节，均为 2026-12-05 red cycle 的过程真相，不再代表当前 gate 状态；历史机器结果未改写，仅增加时间/归属标注。最终 closeout：`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`。

## Final green spike-only conformance outcome（2026-12-06 infra-repair cycle）

Authoritative run：`w4-20261205T203321Z-59514x324000`；evidence dir `v26/w4/evidence/w4-20261205T203321Z-59514x324000`；command `uv run --frozen python v26/w4/run_checks.py`；exit 0；stdout `RESULT PASS`。

- summary SHA-256：`db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`
- handoff：`v26/w4/handoff/w4-to-w5.json`，SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`，`gate_result=pass_green_spike_only`，summary hash match
- harness-log SHA-256：`3a19404375eaa5c4ccfc3dcbe66816638256a72f50a7a0271db2a372b48c01aa`
- index SHA-256：`2b6878b5651c2cc3af68c2b57c6a9fabe96c142078708bd90dbdc0e8e1c4c13d`；index 记录 `result=pass`、summary/handoff/harness-log/index written
- evidence tree：237 files、275,034,702 bytes；case docs W4-00=1、W4-01=1、W4-02=183、W4-03=45、W4-04=1

### Final counts and classification

| 项 | final state |
|---|---:|
| pass cells | 1093 |
| fail cells | 0 |
| missing cells | 9 |
| not_applicable cells | 0 |
| unexpected missing cells | 0 |
| evidence write errors | 0 |
| schema errors | `[]` |
| top-level `infrastructure_errors` | `[]` |

Emitted preauthorized missing exactly：`W4-MISS-04/06/08/09/10/15/16/17/18`。这些 remaining missing 仍开放；green spike-only 不关闭它们。

### Final case status

| case | final measured | 状态 |
|---|---|---|
| W4-00 fixture/source/environment control | 1/1 valid | pass |
| W4-01 write surface bypass | scanner/positive controls pass，1 case document | pass |
| W4-02 authority row locks/concurrency | 所有 required schedules complete；fail cells 0；unexpected missing 0 | pass |
| W4-03 inverse ledger deterministic matrix | 23/23 deterministic constructs + race COMMIT/ROLLBACK 各 10 valid | pass |
| W4-04 preliminary observation isolation | 1/1 valid；生产适用性仍为 preauthorized missing | pass（spike-only） |

### Final hard assertion outcome

`summary.hard_assertions` 中全部 hard assertions 均为 pass。尤其先前 red/RED-INFRA 直接受影响的三项 hard assertions、以及 aggregate `unexpected_missing` 现在为：

| assertion | final state |
|---|---|
| `writes_without_required_lock` | pass |
| `post_commit_observer_exact` | pass |
| `authority_lock_retained_through_failure_commit` | pass |
| `unexpected_missing` | pass |

Scope note：`writes_without_required_lock` 与 W4-02 的 pass 是 adjudicated spike evidence 合同下的 pass；append/intent 使用 runtime holder → `w4ep_transition_unloading` drain → seal 替代证据链，字面直接 overlap 仍登记为 `W4-MISS-17/18`。`post_commit_observer_exact` 的 pass 也不关闭 DEV-W4-33：现有 cell 只证明 projection shape 与 schedule semantics pass，未实现 expected/unexpected rows、owner、status、identity、roster、seal flag 的独立逐项比较。

### Final concurrent valid iteration matrix

| schedule | COMMIT valid | ROLLBACK valid | complete | final conclusion |
|---|---:|---:|---|---|
| authority-reread | 10 | 10 | yes | pass |
| consumer-episode-share | 10 | 10 | yes | pass |
| canonical-key-order | 10 | 10 | yes | pass |
| lower-tier-lock-probes | 10 | 10 | yes | pass |
| inverse-consumers | 10 | 10 | yes | pass |
| inverse-error-lock-retention | 10 | 10 | yes | pass |
| append-vs-seal | 10 | 10 | yes | pass |
| intent-vs-seal | 10 | 10 | yes | pass |
| valid-concurrent-roots | 10 | 10 | yes | pass |
| invalid-root | 1 | n/a | yes | pass |
| unloading-transition-matrix | 1 | n/a | yes | pass |

`inverse-error-lock-retention:COMMIT` 10/10 valid、0 invalid、0 infrastructure、complete；`ROLLBACK` 同样 10/10/0/0 complete。result summaries 的 truthful `full_result_location` 均非空：COMMIT first `W4-02/000123.json`，ROLLBACK first `W4-02/000133.json`。

### Final conformance conclusion

W4 authoritative gate 当前是 **green spike-only**。这不是生产批准，不证明生产语义，也不授权 W5 之外的任何范围扩张。W5 是否可启动须按 handoff/owner 后续授权裁定；本 matrix 不声称 W5 已启动。

---

## 历史 red checkpoint Case 状态（2026-12-05，已被 final green superseded）

历史 frozen-tree repair run `w4-20261205T140531Z-72855x495000` 的结局在本文后部有独立小节；本小节的 case/hard assertion/并发矩阵与 122 个 fail cells 归因均描述更早的 baseline checkpoint `w4-20261205T125932Z-2603x136000`，不得把两次 run 的计数混同。污染诊断 `w4-20261205T135323Z-41196x239000` 不作 authoritative provenance。

先前补救 run `w4-20261205T125151Z-81757x152000` 保留为过程证据，但因启动后 `checks.py` 仍被 worker 短暂修改，不作为当时权威 provenance。baseline checkpoint `125932` 是冻结源码后的当时权威 run；时间盒偏差见 deviation ledger DEV-W4-15。

## 历史 125932 red checkpoint case table（2026-12-05）

| case | 要求 | 当时实测 | 当时状态 |
|---|---:|---:|---|
| W4-00 fixture/source/environment control | 1 | 1 valid | pass |
| W4-01 write surface bypass | 展开 probes/positive controls | 1 case document；scanner/positive controls pass | pass |
| W4-02 lock/concurrency | 每 schedule COMMIT/ROLLBACK N=10 + deterministic one-shots | 160 COMMIT/ROLLBACK valid schedule iterations + `invalid-root` + `unloading-transition-matrix`；append/intent 每轮 3 类 cells fail | fail |
| W4-03 inverse ledger deterministic matrix | 23 constructs + race N=10 | 23/23 deterministic constructs executed+passed；race COMMIT/ROLLBACK 各 10 valid 且 semantics pass | pass |
| W4-04 preliminary observation isolation | 1 healthy + 1 failed roster/projection | 1 case document；spike projection pass | pass（生产适用性 missing） |

## 历史 125932 red checkpoint Hard assertion 摘要（2026-12-05）

| assertion | then state | 说明 |
|---|---|---|
| `uncovered_write_surfaces` | pass | catalog 实测未发现未授权写面 |
| `absent_approved_write_surfaces` | pass | 授权闭集均在 catalog/manifest 中有对应 |
| `manifest_mismatch` | pass | coordinator/Lane A manifest byte-equivalent |
| `unauthorized_accepted` | pass | 普通 caller/fixture/runtime negative probes 未接受 |
| `unauthorized_committed_delta` | pass | 未授权 probe 无持久 committed delta |
| `writes_without_required_lock` | **fail** | append/intent 字面 overlap 语义未闭合；不能证明完整 lock lattice |
| `required_lock_tier_edges_bound` | pass | manifest lower-tier probes COMMIT/ROLLBACK 各 10 valid 且 pairwise evidence pass |
| `lock_after_reread_exact` | pass | authority reread COMMIT/ROLLBACK 各 10 valid pass |
| `post_commit_observer_exact` | **fail** | append/intent schedule semantics fail 传导到 post-commit observer hard cell；其他 schedules 的 independent projection/semantics 已覆盖 |
| `inverse_prefix_exact` | pass | seq DESC positional prefix evidence pass |
| `inverse_identity_exact` | pass | identity compare evidence pass |
| `inverse_success_atomic` | pass | success write set atomic exact |
| `inverse_failed_not_auto_retried` | pass | ordinary inverse failure durable diagnostic，不自动重试 |
| `corrupt_stop_exact` | pass | 全部 corruption constructs executed+passed |
| `expected_write_sets_exact` | pass | 23/23 deterministic constructs exact frozen write-set coverage |
| `unexplained_committed_rows` | pass | 23/23 deterministic coverage 下 zero unexplained committed rows |
| `ordinary_status_view_hides_inverse_prefix` | pass | spike-local scoped claim only |
| `unexpected_missing` | pass | unexpected missing cells = 0 |

## 历史 125932 red checkpoint 并发 valid iteration 矩阵（2026-12-05）

| schedule | COMMIT valid | ROLLBACK valid | schedule semantics | 结论 |
|---|---:|---:|---|---|
| authority-reread | 10 | 10 | pass/pass | 锁后重读、等待边、exact attribution、runtime roles pass |
| consumer-episode-share | 10 | 10 | pass/pass | 原 rollback comparator artifact 已修；write/lock semantics pass |
| canonical-key-order | 10 | 10 | pass/pass | 原 fixture ownership conflict 已修；低/高 key 顺序与 batch shape pass |
| lower-tier-lock-probes | 10 | 10 | pass/pass | pairwise logical iterations pass |
| inverse-consumers | 10 | 10 | pass/pass | 原 exact-retry precedence bug 已修；COMMIT loser adopt/rollback exactly-once semantics pass |
| inverse-error-lock-retention | 10 | 10 | pass/pass | failure-commit 前锁保持证据 pass |
| append-vs-seal | 10 | 10 | **fail/fail** | reverse edge、post-seal reject、roster/release subfacts true；字面 overlap 被 SQL blockers 阻止，另有 Lane C comparator key artifact |
| intent-vs-seal | 10 | 10 | **fail/fail** | active scan matrix、reverse edge、post-seal acquisition/compensation subfacts true；字面 overlap 被 SQL blockers 阻止 |
| invalid-root | 1 | n/a | pass | pass |
| unloading-transition-matrix | 1 | n/a | pass | pass |

注：append/intent 每轮还有 `construct_runtime_roles_exact` fail。直接原因是 Lane C `EXPECTED_RUNTIME_ROLE_COUNTS` 未登记新 schedule（expected `{}`），不是观察到 unauthorized role；观测 actor 分别为 append `w4_owner×3 + w4_fixture×1`、intent `w4_owner×2 + w4_fixture×1`。

## 历史 125932 red checkpoint：122 个 explicit fail cells 归因（2026-12-05）

| 归因 | 数量 | 处置 |
|---|---:|---|
| aggregate `writes_without_required_lock` / `post_commit_observer_exact` | 2 | append/intent 语义未闭合前保持 fail |
| append/intent `construct_schedule_semantics_exact` | 40 | SQL admission/root-marker/intent-status blockers；append 另有 comparator nested-key artifact |
| append/intent `construct_runtime_roles_exact` | 40 | Lane C expectation 未覆盖新 schedule；补 expectation 后重跑 |
| append/intent `construct_independent_post_commit_projection` | 40 | 直接由 schedule semantics fail 传导；语义修复后再评价 |

## 确定性逆账本矩阵

23/23 constructs executed 且 passed：

`healthy_gap_roster`、`active_intent_seal_matrix`、`terminal_intents_seal`、`post_seal_forward_append_reject`、`post_seal_acquisition_reject`、`post_seal_compensation_planned`、`compensation_reject_identity_fence_ownership`、`concurrent_compensation_adopt_conflict`、`exact_consumed_retry`、`wrong_input_hash_or_descriptor`、`prefix_gap`、`consumed_below_pending`、`consumed_below_inverse_failed`、`consumed_below_compensated_unknown`、`duplicate_effect_identity`、`duplicate_settlement_evidence`、`inverse_failed_frontier`、`owner_effect_id_mismatch`、`owner_effect_version_mismatch`、`observed_domain_mismatch`、`missing_target`、`deterministic_local_inverse_error`、`compensated_unknown_frontier`。

`inverse.json` 原因字段为：`all required deterministic constructs executed; per-construct pass/fail remains evidence-derived`。这不是 production proof，只是 W4 spike scratch schema 下的 deterministic matrix 闭合。

## 当前 remaining preauthorized missing（emitted，未关闭）

| ID | 意义 |
|---|---|
| W4-MISS-04 | PostgreSQL row-lock holder/mode 的一般可见性不外推；本 spike 只证 controlled waiting edge |
| W4-MISS-06 | `compensated_unknown` owner 授权/安全清偿/degraded terminal 未实现 |
| W4-MISS-08 | 外部/provider/process CompensationSpan control/settle/reconcile 未实现 |
| W4-MISS-09 | 完整 RetirementTx、A→B→C、最终 L-Unload 归 W5 |
| W4-MISS-10 | production observation isolation 未关闭 |
| W4-MISS-15 | `effect_target` 部分恢复状态生产可见性隔离未关闭 |
| W4-MISS-16 | compensation intent 跨 attempt retry/settle unknown/reconcile 未关闭 |
| W4-MISS-17 | append 方向“成功 runtime holder × seal scanner 字面直接重叠”在 Active/unsealed admission 与 root-marker 约束下未闭合；本 spike 只采用 adjudicated drain-chain 替代证据 |
| W4-MISS-18 | intent 方向“成功 runtime holder × seal scanner 字面直接重叠”在同样约束下未闭合；fixture-injected scan evidence 不冒充 runtime-produced overlap |

## 历史 125932 red checkpoint 结论（2026-12-05，已被 final green superseded）

在该历史 checkpoint 中，W4 已有显著实质进展：写面封闭、23/23 deterministic inverse matrix、原三条 substantive concurrency/inverse blockers、以及既有锁 schedules 均已转为 pass；unexpected missing 降为 0。尽管如此，W4 **仍未完成**：append-vs-seal 与 intent-vs-seal 的字面竞态合同未闭合，两个 hard assertions 仍 fail。不得引用本 checkpoint 声称 W4 green、完整锁协议闭合或任何生产语义。W5 只能把本 run 作为 red-gap handoff 与方法参照。

## 历史 Oracle-mandated frozen-tree repair rerun — 2026-12-05 red conformance outcome（已被 final green superseded）

Authoritative run：`w4-20261205T140531Z-72855x495000`；summary SHA-256 `fd44c63e675d08734518b343d1676c4e52ef14ebab5699f1ca0ed5f01e151f11`；handoff SHA-256 `fbd2a3117e5db182a8da605848b3a8d29c1d7aa27f674b9cb5e738316fb054cb`。

| 项 | then state | 说明 |
|---|---|---|
| W4-00/W4-01/W4-03/W4-04 | pass | 写面封闭、23/23 deterministic inverse matrix、spike observation projection 仍 pass |
| append-vs-seal | pass | COMMIT/ROLLBACK 各 10 valid；drain chain、nested append comparator、release roster/selection、reverse edge、post-seal reject pass |
| valid-concurrent-roots | pass | COMMIT/ROLLBACK 各 10 valid；backend-scoped marker 下无合法并发 root 被拒绝 |
| invalid-root / unloading-transition-matrix | pass | 同事务第二根（same/different entrypoint）、caller-preheld marker、wrong isolation、unauthorized/direct write probes 闭合 |
| intent-vs-seal | **fail** | drain chain 与 scan defer 子事实为 true，但 evaluation scan matrix 未传播 `evidence_origin=fixture_injected`/`fixture_injected=true`，Lane C 按裁决判 `active_status_matrix_exact=false` |
| inverse-error-lock-retention | **missing** | COMMIT 10/10；ROLLBACK 7/10，iteration 7 infrastructure timeout `timed out waiting for B.B-consume`，系列停止 |
| writes_without_required_lock / post_commit_observer_exact / authority_lock_retained_through_failure_commit | **missing** | 由 inverse-error ROLLBACK 系列未满 N=10 导致；这 3 个是 unexpected missing |
| unexpected_missing | **fail** | unexpected missing cells = 3 |
| handoff | fail | `gate_result=fail`、`sealed_rosters=[]`；adjudication notes 已机器可读 |

40 个 explicit fail cells = intent-vs-seal 20 个 `construct_schedule_semantics_exact` + 20 个 `construct_independent_post_commit_projection` 传导失败。missing=12 = 9 个 preauthorized missing（含新 `W4-MISS-17/18`）+ 3 个 unexpected missing。

本节是 2026-12-05 frozen-tree repair rerun 的历史结论：当时为 **W4 red / W5 blocked / W9 rejection path**。局部 append 与 valid-concurrent-roots pass 当时不改变整体 gate 判定。该历史记录保持真实；当前状态以 2026-12-06 infra-repair final addendum 的 **green spike-only** authoritative run 为准，不授权生产实现、合同升版或范围扩张。
