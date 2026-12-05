# v26 W4 Oracle 裁决：append/intent 与 seal 的竞态语义

日期：2026-12-05 · 状态：**已裁决；待实施与 authoritative gate 补跑** · 性质：spike 合同解释，不改 `v26/contracts/**` 或权威计划原文
Oracle group：`1FCE139A-0FFD-42FB-BA62-8E1EAC0F6F77`（2/2 lanes completed）
导出：`prompt-exports/oracle-plan-2026-12-05-211248-new-chat-9c3e83-6a01.md`

## 0. 裁决摘要

采用 **D（混合）**：

1. 保留 `Active/unsealed` 的 append/intent 准入与 locked `Unloading` 的 seal 前置；不放宽 admission。
2. 修正全局 transaction root marker：改为 backend-scoped，并用 `pg_locks` 自持检测拒绝同事务第二根。
3. 将计划 §7.3 row 7 的「成功 holder × seal scanner 直接重叠」重解释为真实的 **append/intent → transition_unloading drain → seal** 因果链。
4. 直接成功重叠按保守口径登记为 preauthorized missing（`W4-MISS-17/18`），不冒充 pass；Oracle 1 曾建议 `not-applicable`，Oracle 2 建议 missing，本裁决取更严格的 missing。
5. 修复 Lane C 两个 harness 缺陷，并新增硬断言 `valid_concurrent_roots_rejected = ∅`。
6. 授权一次 Oracle-mandated repair rerun；若仍红，按排程进入 W9 否决路径，不再无限修复。

## 1. Oracle reconciliation

| 材料 claim | 来源 lane | 核对证据 | disposition |
|---|---|---|---|
| 直接成功 holder×seal overlap 与 Active-only admission 互斥 | Oracle 1 + Oracle 2 | `transaction-boundary-v1.md:496`（TB5.4：根步/新步边界要求 provider Active；Unloading 非 teardown_safe 拒绝）；W4 SQL admission | accepted |
| lifecycle/seal 必须以 `Episode FOR UPDATE` 排空已入场 share holder | Oracle 1 + Oracle 2 | `transaction-boundary-v1.md:480`（TB5.8） | accepted |
| 全局 fixed-key advisory marker 把跨 backend 等待变成拒绝，是 spike SQL 缺陷 | Oracle 1 + Oracle 2 | `v26/w4/sql/030_runtime_lifecycle.sql:70-91` 等所有入口均用 `(1463025665,1)` | accepted |
| 同 session 重复取 advisory xact lock 总成功，不能靠 `pg_try_*` 检测第二根 | Oracle 1 + Oracle 2 | 现有 SQL 已先用 `pg_locks` 自持检测（:70-76），但 key 未按 backend 区分 | accepted |
| `claimed/dispatched/unknown` 无 runtime transition writer，不能冒充 runtime overlap | Oracle 1 + Oracle 2 | W4-MISS-08 已预授权；计划 §8.5 用 fixture 做四状态矩阵 | accepted |
| 放宽 Unloading admission 以制造直接 overlap | Oracle 1 + Oracle 2 均否决 | 会破坏 TB5.4/TB5.8 的 retire 前排空与入场纪律 | rejected |
| 将两个 schedule 整体移出 W4 | Oracle 1 + Oracle 2 均否决 | drain 竞态当前可用真实 runtime 入口验证 | rejected |
| 7c 直接重叠应判 `not-applicable` | Oracle 1 | 状态机不可达有证据，但原计划曾将其列为硬条件 | unresolved（本裁决取更保守的 preauthorized missing） |
| 7c 直接重叠应登记 `W4-MISS-17/18` | Oracle 2 | 避免事后削弱硬门槛；保留原计划缺口 | accepted |
| 修 Lane C nested comparator 与 role expectation | Oracle 1 + Oracle 2 | README「仍红的确切原因」2/3；原始 evidence key shape | accepted |
| 新增合法并发 root 共存硬断言 | Oracle 1 | marker 修复后必须证明跨 backend 不再全局互斥 | accepted |
| 整个 authoritative gate 必须重跑 | Oracle 1 + Oracle 2 | marker 触及全部入口 source digest | accepted |

## 2. 合同核对

- **TB5.4**（`v26/contracts/transaction-boundary-v1.md:496`）：普通根步/新步边界要求 provider Active；provider 已 Unloading 时非 teardown_safe 拒绝 `provider_retiring`。
- **TB5.8**（同文件 :480）：库内根步先取 consumer `Episode FOR SHARE`；lifecycle/seal 在 `CordisAuthority` 后对同一行 `FOR UPDATE`，以此排空已入场步。
- 因此「成功 append/intent holder」与「同一时刻成功 seal scanner」在 W4 状态机中不可达；真实竞态是 holder 与 `w4ep_transition_unloading` 的 drain。
- 本裁决不放宽 admission、不增加 runtime intent transition writer、不改合同，只修正 spike 的验收口径与 root marker 实现。

## 3. 实施义务

### Lane A

- 所有 runtime root entrypoint 的 marker 改为 W4 保留双整数 advisory key，使用固定命名空间 + `pg_backend_pid()`。
- 取锁前检查当前数据库、PID、key 的 granted marker；已持有即 `INVALID_ROOT`。
- 未持有时尝试排他 xact lock；失败 fail-closed，并与 episode 等待边分开记录。
- marker 仍在合同首锁之后、任何业务写之前。
- 同步 `manifest/authorized_write_surfaces.json`、`fixtures/write_surface_manifest.json`、`INTERFACE-FROZEN.md`。

### Lane B

- 7a：append/intent holder（Active，episode SHARE，带 prewrite delay）与 `w4ep_transition_unloading` waiter；COMMIT/ROLLBACK 各 10。
- 7b：seal-holder（Unloading/unsealed，episode FOR UPDATE）与 append/intent waiter；COMMIT/ROLLBACK 各 10。
- 7d：fixture 注入 planned/claimed/dispatched/unknown 扫描矩阵，标 `evidence_origin=fixture_injected`。
- 新增合法并发 root 共存 schedule（不同 backend、同一 episode），COMMIT/ROLLBACK 各 10。
- invalid-root 增补：同 tx 第二根（同/异入口）、调用方预占 marker。

### Lane C

- append comparator 读 `write_order_branch.append_release_causality.append_release_before_consume_scan`；缺 key/shape 错误判 harness error 或 missing，不得默认 false。
- `EXPECTED_RUNTIME_ROLE_COUNTS` 显式补 append/intent；`w4_fixture` 仅允许 setup/probe/injector。
- `construct_independent_post_commit_projection` 独立比较 expected/unexpected rows、owner、status、identity、roster 位置、seal flag。
- `writes_without_required_lock` 保持硬断言；新增 `valid_concurrent_roots_rejected = ∅`。
- 登记 `W4-MISS-17/18`（append/intent 直接成功重叠），保留 `W4-MISS-08`（runtime claimed/dispatched/unknown 生命周期）。

## 4. Rerun 授权与停止条件

- 排程原允许每步一次修复性重跑；W4 第一轮修复已揭示「计划内部状态机矛盾」，属于新证据，不是同一实现失败的第二次重试。
- 协调者依据 owner「Oracle 裁决，你执行」的授权，准许多一次 **Oracle-mandated repair rerun**。
- 本次必须冻结全部源码后运行完整 `uv run --frozen python v26/w4/run_checks.py`；局部 smoke 不算。
- 若本次仍红：停止 W4 修复，保留 red checkpoint，直接进入 W9 否决结论；不得再开第三轮修复。

## 5. W5 启动条件

只有同时满足以下条件才可开始 W5：

1. authoritative gate exit 0 / `RESULT PASS`；
2. 所有 hard assertions pass，`unexpected_missing=0`；
3. handoff `gate_result=pass_green_spike_only` 且 `sealed_rosters` 非空；
4. handoff 记录 7c 的 missing 理由、marker 已 backend-scoped、W4-MISS-08 的 fixture/runtime 边界。
