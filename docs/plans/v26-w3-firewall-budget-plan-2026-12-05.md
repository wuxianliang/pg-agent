# v26 W3 · 错误防火墙与预算 Deep Plan

> **已被取代（2026-12-05）**：权威 W3 计划是 `docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md`（RepoPrompt Deep Plan 产出，610 行，含注入点绑定表与生产外推 missing 列）。本文件保留为本地先导稿与差异对照。


日期：2026-12-05 · 状态：**W3 计划（自主执行，Oracle 裁决兜底）** · 性质：spike 计划，不授权生产实现
上游：`docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §5 W3；W1 §3.3/§3.7 W3/§3.9 W3；`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`
基线：W2 已交付 `v26/w2/pgrx` 的 `w2_execute_step(artifact_digest, execution_id, attempt, step_label, abi_version, input, budget_context)` 与 `w2_known_reuse_control`，以及 scratch PG harness。

---

## 1. 范围与不授权边界

**范围**：六类故障各跑 N 轮，判定「backend 存活 + 无残留 + 下一请求可用」——guest trap、fuel 耗尽、预算超帽、外部 cancel、statement_timeout、受保护 PG ERROR（settlement 路径）。

**不授权**：生产防火墙实现或启用；cancel/statement_timeout 语义终审；Linux 与并发 backend；嵌套/重入与 in-backend threaded worker fibers（Z4 owner 裁决仍关闭）；host import 开放。

## 2. 故障注入点绑定表（本步的承重表）

| # | 故障类 | 注入点（具体） | 命中确认（机器可见） | 期望外层分类 |
|---|---|---|---|---|
| F1 | guest trap | 探针 component 内 `unreachable`，经 `w3_execute_step` | `guest_entered=true` 且 `trap_kind=unreachable_code_reached` | typed outcome `guest_trap`（局部回滚，backend 存活） |
| F2 | fuel 耗尽 | `budget_context.fuel` 给小值 + spin 组件 | `fuel_consumed` 达上限且 `guest_entered=true` | typed outcome `out_of_fuel` |
| F3 | 预算超帽 | `budget_context.memory_limit` 给 1 MiB + 组件内大分配 | ResourceLimiter 拒绝事件（limiter callback 计数 >0） | typed outcome `budget_exceeded` |
| F4 | 外部 cancel | 另一连接 `pg_cancel_backend(<target pid>)`，目标跑长 guest（fuel 足够大） | target 观测到 pending cancel；外层 SQLSTATE `57014` | 外层 ERROR（F5 传播），**不得**被吞成 typed outcome |
| F5 | statement_timeout | target 会话 `SET statement_timeout='200ms'` + 长 guest | 同上，`57014` 且来源为 timeout | 外层 ERROR（F5） |
| F6 | 受保护 PG ERROR | **候选 A（默认）**：settlement 路径注入——receipt 写入触发唯一约束冲突；**候选 B（默认 missing）**：test-only host import 调 SQL 抛错 | 候选 A：`receipt_write_error` 事件 + 外层可继续 | 局部回滚 + 可提交诊断；backend 存活 |

**F6 候选 B 需 host import，而 W2 已把 zero-import 关闭为硬边界**。本步默认只用候选 A；若候选 A 无法覆盖「受保护子事务内的 PG ERROR」语义，该格记 `missing`，并在 W9 前提交 Oracle 裁决（问题：是否允许 W3 开一个 test-only host import 通道）。

## 3. 存活四维（每轮都判）

| 维度 | 探针 | 期望 |
|---|---|---|
| 进程 | target `SELECT pg_backend_pid()`；observer `pg_stat_activity.backend_start` | 同一 PID + 同一 backend_start，无异常退出 |
| 连接 | 关闭自动重连；记录连接错误与事务状态 | 原连接可用；进入 failed transaction 时先 `ROLLBACK` 再验 |
| 残留 | `pg_locks`（按 PID）、`xact_start`、`backend_xid`/`backend_xmin`、子事务深度、活跃 Store/Instance 计数、RSS | 无本轮新增且应释放的锁/xid/子事务/实例；RSS 在预登记区间内 |
| 下一请求 | 原连接 `SELECT 1`，再跑一次已知成功的 `w3_execute_step` | 返回 1；guest 输出匹配；fresh instance |

## 4. 预算纪律（按 Z4 owner 裁决）

- `fuel` **强制**：缺 fuel 或非有限值 → admission 阶段拒绝，不进 guest；
- epoch 可选、coarse、nondeterministic；`wall_clock_deadline` 只表示 best-effort 中断；
- **要求 hard wall-clock 的调用必须拒绝**，不得由库内承接；
- 每轮记录：budget 输入、guest entry、实际计量、拒绝阶段、结果分类。

## 5. 循环与采样

- F1/F2/F3：N=5 轮；F4/F5：N=3 轮；F6：N=3 轮。
- warm baseline：每类注入前采样 3 次，记录 RSS 与锁基线；区间在运行前冻结。
- **注入未命中必须记 `missing`，不得记 `pass`**（W2 首轮教训：注入没命中却绿灯）。

## 6. 证据 schema

沿用 W1 §3.1 的 case/cell，新增字段：

```
case:  case_id, fault_class(F1..F6), injection_point, round_index
cell:  assertion_id, expected_ref, observed_ref, comparison, state,
       hit_proof, outer_class, survival{process,connection,residue,next_request}
```

证据落点：`v26/w3/evidence/<run-id>/<case-id>.json`；run id 由 `run_checks.py` 生成。

## 7. Orchestrate 三条 lane

| lane | 路径（独占） | 内容 | 禁止 |
|---|---|---|---|
| A | `v26/w3/components/` + `v26/w3/harness/faults.py` | trap/spin/alloc 三种探针组件；故障驱动（cancel/timeout 注入、轮次调度） | 不碰 pgrx 源码与 SQL fixture |
| B | `v26/w3/pgrx/` | 从 W2 复制并加：trap/fuel/budget 分类、`receipt_write_error` 注入点、存活计数导出 | 不改 W2、不改 contracts |
| C | `v26/w3/harness/`（survival/evidence）+ `v26/w3/run_checks.py` | 四维存活观测、RSS/锁投影、证据写入、gate | 不改 A/B 路径 |

## 8. Gate

```bash
uv run --frozen python v26/w3/run_checks.py
```

检查项：六类 × N 轮全部执行；任一 backend crash → `fail`；残留集合非空 → `fail`；注入未命中 → `missing`；F4/F5 出现可吞噬的 typed outcome → `fail`；F6 若用候选 A 且未覆盖子事务语义 → `missing` 并写缺口。

## 9. 与 W7 的交接

- 可复用的故障驱动接口：`inject(fault_class, target_pid, round)`；
- W7 的端到端链需要「故障注入不破坏下一条链」的证据：交接时给出**每类故障后同一 backend 成功跑完一次完整 execute_step 的最小记录**；
- W7 的冷启动基线口径由 W3 的 warm baseline 直接沿用。

## 10. 未绑定项与 Oracle 裁决点

| 项 | 状态 | 处置 |
|---|---|---|
| F6 候选 B（host import 注入） | `missing` | 若候选 A 不足，提交 Oracle 裁决：是否开 test-only import 通道 |
| cancel 与 epoch/fuel trap 并发优先级 | `missing` | 已知 prior cancel 优先；并发格本步不构造，Oracle 裁决是否推迟到 W8 |
| `before_shmem_exit`/审计通道 | `missing` | Z4 已明确 probe-only 不得转生产，本步不碰 |
| Linux/多 backend | `missing` | 不在 v26 范围（macOS arm64 单 backend） |
