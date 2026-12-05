# v26 W4 · 权威行锁与逆账本 Deep Plan

> **已被取代（2026-12-05）**：权威 W4 计划是 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md`（RepoPrompt Deep Plan 产出，592 行）。本文件保留为本地先导稿。


日期：2026-12-05 · 状态：**W4 计划（自主执行，Oracle 裁决兜底）** · 性质：spike 计划，不授权生产实现
上游：`v26/contracts/transaction-boundary-v1.md`（下称 TB）+ `transaction-boundary-v1-owner-decisions-2026-12-05.md`（OD）；W1 §3.4/§3.7 W4/§3.9 W4；`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`
基线：W2 的 scratch PG harness 与 SQL fixture 生成器写法（`v26/w2/sql/README.md`、`v26/w2/harness/pg_scratch.py`）

---

## 1. 范围与不授权边界

**范围**：P3 前半——写面清单与旁路写机检、`CordisAuthority` 权威行锁下的并发推进、逆账本 `seq DESC` 前缀与身份校验。**退役回放（W5）不在本步**。

**不授权**：生产组合面实现；Q1 的 host-mediated invocation 批准；多租户/RSL；GDD 之外的 schema 变更；对 `v26/contracts/**` 的任何修改。

## 2. 逻辑载体 → 本步物理子集

TB §6.3 的 SD-Z5-01…11 中，W4 只绑定前六项；其余留给 W5/W7：

| SD | 逻辑载体 | W4 是否需要 | 本步用途 |
|---|---|---|---|
| SD-Z5-01 | `CordisAuthority` | **需要** | 每域 singleton 权威锁行；所有写入口的首锁 |
| SD-Z5-02 | `Episode` | **需要** | `inverse_intake_sealed`、生命周期状态、`FOR SHARE/FOR UPDATE` |
| SD-Z5-03 | `InverseLedger` | **需要** | `(fiber,episode,seq)` 唯一、状态、descriptor digest、`input_hash` |
| SD-Z5-05 | `AcquireIntent` | **需要** | seal 检查（planned/claimed/dispatched/unknown） |
| SD-Z5-06 | `EffectTarget` | **需要** | `target_key`、`owner_effect_id`、`owner_effect_version`、观测域 |
| SD-Z5-08 | `ReceiptJournal` | 部分 | 只用于「拒绝/延迟」证据行 |
| SD-Z5-04/07/09/10/11 | StepCheckpoint / AdmissionState / PinC / CadLease / CompensationIntent | 否 | W5/W7 绑定 |

## 3. 写面清单（机检的输入）

物理 schema：`cordis`（spike-local）。表一律 `REVOKE ALL ON ... FROM PUBLIC`，只经函数写入。

| 写面 | 操作 | 入口（唯一） | 允许角色 | 首锁 | 后续锁 |
|---|---|---|---|---|---|
| `cordis.authority` | UPDATE（推进 watermark） | `w4_advance_authority()` | `w4_owner`（函数 SECURITY DEFINER） | `authority_scope` 行 `FOR UPDATE` | — |
| `cordis.episode` | INSERT/UPDATE（seal/状态） | `w4_seal_episode()` | `w4_owner` | `CordisAuthority FOR UPDATE` | `Episode FOR UPDATE` |
| `cordis.inverse_ledger` | INSERT（追加逆） | `w4_append_inverse()` | `w4_owner` | `CordisAuthority FOR UPDATE` | `Episode FOR UPDATE` |
| `cordis.inverse_ledger` | UPDATE（consume） | `w4_consume_inverse()` | `w4_owner` | `CordisAuthority FOR UPDATE` | `InverseLedger` 行 `FOR UPDATE` |
| `cordis.acquire_intent` | SELECT（seal 检查） | 无写入口 | — | 已在 authority 锁内 | — |

**旁路写机检**：枚举 `pg_class`/`pg_proc`/`pg_namespace` + 实际角色权限投影，产出 `write_surfaces`；对每个表用普通 caller 直接 `INSERT/UPDATE`，必须被权限拒绝。`uncovered_write_surfaces = ∅` 是 gate 断言。

## 4. 锁协议与并发驱动

1. 所有入口第一动作：`SELECT ... FROM cordis.authority WHERE authority_scope=$1 FOR UPDATE`；**锁后重读**再判断。
2. 驱动：连接 A 持锁（未提交）→ 连接 B/C 调同一入口 → 记录 `pg_blocking_pids(B)` 与等待事件 → A 分别 `COMMIT` / `ROLLBACK` 两种调度 → 记录 B/C 锁后读值与提交写集。
3. 断言：
   - 等待期间 B/C 无权威提交（`unexplained_committed_rows = ∅`）；
   - 锁后读值 = A 提交后的值（COMMIT 调度）或 A 前的值（ROLLBACK 调度）；
   - 不符合首锁谓词的调用（例如不带 `authority_scope`）必须被拒。

## 5. 逆账本（TB4.8–TB4.10 的 spike 实现）

- **seq 分配**：在 `CordisAuthority` 锁内 `INSERT ... seq = (SELECT COALESCE(MAX(seq),0)+1 FROM inverse_ledger WHERE fiber=... AND episode=...)`。分配可以用 max+1（锁内）；**读取已提交前缀不得由 seq 最大值推断**（红线 1）。
- **seal**：`w4_seal_episode()` 在 authority 锁内检查 `AcquireIntent` 与 `CompensationIntent` 是否有 planned/claimed/dispatched/unknown；有则写 defer 证据并返回 `DEFER_UNTIL_SEALED`；无则置 `inverse_intake_sealed=true`。
- **消费**：`w4_consume_inverse()` 读 `ORDER BY seq DESC`，要求 consumed 集恰为长度 `k` 的前缀；出现外逆序、跳过、重复 → `CORRUPT_STOP`；`inverse_failed` 存在 → `BLOCKED_INVERSE_FAILED`。
- **身份**：消费前按 `target_key` 取 `EffectTarget` 行锁，比对 `owner_effect_id` / `owner_effect_version` / 观测域；不匹配写 `inverse_failed` 并保留诊断。

## 6. 证据与机检集合

沿用 W1 §3.1 schema，新增：

```
write_surfaces: [{relation, operation, entrypoint, role, first_lock, subsequent_locks}]
bypass_cases:   [{caller_role, sql, sqlstate, committed_delta}]
lock_cases:     [{holder_pid, waiter_pids, blocking_pids, wait_event, holder_outcome, waiter_after}]
inverse_cases:  [{sealed, seq_sequence, consumed_prefix, next_selected, corrupt_reason}]
```

gate 断言集合：`uncovered_write_surfaces=∅`、`unauthorized_accepted=∅`、`unauthorized_committed_delta=∅`、`writes_without_required_lock=∅`、`inverse_prefix_exact=true`。

## 7. Orchestrate 三条 lane

| lane | 路径（独占） | 内容 | 禁止 |
|---|---|---|---|
| A | `v26/w4/sql/` | schema + 函数 + 权限收口 + 夹具种子 | 不改 harness/扩展 |
| B | `v26/w4/harness/concurrency.py` | 多连接驱动、屏障、阻塞边采集、COMMIT/ROLLBACK 调度 | 不改 SQL 语义 |
| C | `v26/w4/harness/checks.py` + `v26/w4/run_checks.py` | 写面枚举、旁路失败、前缀比较、证据写入 | 不改 A/B |

## 8. Gate

```bash
uv run --frozen python v26/w4/run_checks.py
```

检查项：写面枚举覆盖五张表与四个入口；普通 caller 直写全部被拒且零提交差量；并发 B/C 在 A 持锁时确实等待（`pg_blocking_pids` 非空）；A 两种调度下锁后读值符合预期；逆序严格 `seq DESC`；外逆序/跳过/重复触发 `CORRUPT_STOP`；身份不符写 `inverse_failed`。

## 9. 与 W5 的交接

- 可复用：`w4_seal_episode`、前缀扫描、`CORRUPT_STOP`/`BLOCKED_INVERSE_FAILED` 判定、`EffectTarget` 锁序；
- W5 需要新增：`RetirementTx` 与 `CompensationIntent`/`CompensationSpan`（SD-Z5-11）、A→B→C 三代反例夹具；
- 交接时必须给出「seal 后逆序列 + 每个前缀点的下一条选择」的机读表。

## 10. 未绑定项与 Oracle 裁决点

| 项 | 状态 | 处置 |
|---|---|---|
| `CordisAuthority` 的 `authority_scope` 具体取值域 | `missing` | spike 用单一 scope `'w4-spike'`；生产取值域属 A1 范围 |
| 物理 schema 名是否沿用 `cordis` | `missing` | spike-local；正式版命名由 A1 决定 |
| 多 episode 并发（同 fiber 不同 episode） | `missing` | 本步只做单 episode；W8 再扩 |
| 逆条目的外部/process 类型 | `missing` | W5 的 `CompensationSpan` 才引入 |
