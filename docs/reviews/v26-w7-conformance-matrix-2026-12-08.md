# v26 W7 Conformance Matrix

日期：2026-12-08 · 权威 run：`w7-20261207T190913Z-92515x722662` · 结果：**PASS 44/44** · 边界：`spike_only_not_production`

## 1. 权威对象

| object | identity |
|---|---|
| plan | `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md`，SHA-256 `9cd2e3a4cbb2820ad99eda055dac0b1a412e2c9f74cd804bdc0e05237b22b597` |
| amended-plan review | `docs/reviews/v26-w7-amended-deep-plan-review-2026-12-08.md`，PASS |
| final implementation review | `docs/reviews/v26-w7-final-review-2026-12-08.md`，PASS，SHA-256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` |
| summary | SHA-256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` |
| handoff | SHA-256 `fe9602a020725d5ca6a1802247308d1e65efbcaff9ce05e702b22f73f9d740bb` |
| result token | `pass_w7_e2e_spike_only_not_production` |
| production / release | `production_authorized=false`，`w7_release_created=false` |

## 2. 命题覆盖

| 命题 | 正向证据 | 对抗证据 | 结论 |
|---|---|---|---|
| P1 fresh instance / 无跨步状态 | W7-P01/P02/P05/P06/P07/P08；W7-F01 | W7-F02 known-reuse negative control；W7-F03 trap 后 fresh retry | PASS |
| P2 故障不杀 backend | W7-F04 final positive | invalid request、budget exhaustion、guest trap 后逐次 `SELECT 1` 与 residual 检查 | PASS |
| P3 pin/权威写/replay | W7-PIN01；W7-L01；W7-L05/L06/L07 | pin identity/epoch/status/contract/artifact 伪造；duplicate execution id；bypass write；unknown-after-commit | PASS |
| P4 双语言同 ABI | C17→C++20 与 C++20→C17 正例 | identical A/B、unknown digest、V01/V06/V13 结构负例 | PASS |

## 3. 44-case inventory

| family | count | case ids | 主要断言 |
|---|---:|---|---|
| `primary_batch` | 16 | W7-P01..P16 | 双语言链、oracle bytes、guest_err、artifact/ABI/descriptor 拒绝、input/fuel/trap |
| `pin_control` | 8 | W7-PIN01..PIN08 | authority 独立、ordered chain-set digest、identity/epoch/status fail-closed、duplicate-after-commit |
| `ledger_replay_control` | 8 | W7-L01..L08 | atomic effect/receipt、rollback、bypass 拒绝、self-contained replay、unknown 不重试 |
| `freshness_control` | 4 | W7-F01..F04 | fresh identities、known-reuse negative control、trap 后 fresh retry、per-fault backend survival |
| `cli_control` | 4 | W7-CLI01..CLI04 | malformed、duplicate `$.attempt`、unknown field、`raw_mode_rejected`；DB delta=0 |
| `writer_control` | 4 | W7-W01..W04 | O_EXCL、relative/absolute/symlink escape、secret scan、protected-input stability |

## 4. 关键 hard controls

| control | result | evidence |
|---|---|---|
| Engine accounting | PASS | `engine_new_count=1`；primary batch 共享 engine_id/pid/start_token |
| Fresh Store/Instance | PASS | 每个 guest attempt 新 identity；committed 链与 F03 retry 无复用 |
| Output oracle | PASS | intermediate/final bytes 与 immutable W6 semantics 生成的 fixture oracle 精确相等 |
| Pin authority | PASS | request pin 必须等于独立 expected_pin；ordered A/B set digest 精确重算 |
| Invalid budget pre-guest | PASS | `invalid_budget_context` / `request_validation`；0 guest calls；无 Store/Instance |
| Atomic SQL | PASS | effect+receipt 同事务；L02/L03 注入后 rollback，行数 0/0 |
| Bypass write | PASS | receipt without effect 被 FK/check 拒绝 |
| Replay | PASS | 只消费 committed receipt+envelope；L07 在 registry/artifacts/cwasm read-denied sandbox 下仍 valid；delta=0 |
| Unknown after commit | PASS | 显式丢弃 transport response，按原 execution_id reconcile；`auto_retry_count=0`；1 effect/1 receipt |
| Backend survival | PASS | invalid request、budget exhaustion、guest trap 后均 alive；final positive 1/1 |
| CLI DB isolation | PASS | 每个 CLI case before/after effect/receipt delta=0，24 条断言全部 evaluator 检查 |
| Writer confinement | PASS | relative/absolute/symlink 全部拒绝；outside write=0；secret artifact 不落盘 |
| Protected inputs | PASS | 49 paths before/after path/length/SHA-256 全部相等 |
| W3 dependency preflight | PASS | handoff/summary/15 source hashes 记录；direct dependencies 映射到 W7 cases；W3 PASS 不被当权威 |

## 5. W3 直接依赖复证

| W3 dimension | W7 evidence | disposition |
|---|---|---|
| zero-import success | W7-P01/P02 | re-proved in W7 |
| guest trap / fresh instance | W7-P16/W7-F03 | re-proved in W7 |
| budget fail-closed | W7-P14/W7-P15 | re-proved in W7 |
| invalid budget before guest | W7-INVALID-BUDGET-PREFLIGHT | re-proved in W7；0 guest calls |
| backend survival | W7-F04 | re-proved in W7 |

W3 的 production epoch、hard wall-clock、host import、nested/reentry、crash recovery、multi-backend/platform 等仍在 forbidden dependencies 中，未被 W7 关闭。

## 6. 开放缺口

| id | status |
|---|---|
| `V26-INT-MISS-01` | OPEN — global/table freshness 未覆盖 |
| `V26-INT-MISS-02` | OPEN — deallocation/RSS 证据缺失 |
| `V26-INT-MISS-03` | OPEN — diagnostic serialization accounting 未完成 |
| `V26-INT-MISS-04` | OPEN — crash-time evidence hardening 未完成 |
| `V26-INT-MISS-05` | OPEN — post-trap/KR 语义偏差 |
| `W6-MISS-02` .. `W6-MISS-09` | OPEN — 上游边界原样携带 |

## 7. 非授权

本矩阵不授权生产实现/启用、C1/C4、P0 真实 PostgreSQL、P1 host imports/WASI、合同升版、W7 release、性能/RSS/平台/编译器生态或 crash-complete 声明。
