# V29 G5H-R1 Closeout — Durable S1 dispatch idempotency（2026-12-27）

**Todo：** `R1-04 独立 review、证据回写与单里程碑提交`（LoopX goal `v29-g5h-r1`）
**基线：** `main` / `ebfbd4b1` + 未提交 R1 改动
**Review：** [`docs/reviews/v29-g5h-r1-review.md`](v29-g5h-r1-review.md)（verdict：`accept-with-fixes`；提交 withdrawn）
**提交状态：** **未提交、未推送**（原因见 §7）。当前工作区保留全部 R1 改动（tracked modified + untracked new files）。

> **状态说明（2026-12-27，R1-FIX-04）：** §1–§8 是首轮收口的历史记录（R1-18 BLOCKED、stage 2 红、提交 withdrawn）。R1-FIX-01/02/03 关闭后的**最终收口**见 §9：18/18 PASS、全 stage 绿、满足提交条件（提交/推送结果见 R1-FIX-04 交付回复）。最终状态以 §9 为准。

---

## 1. 范围与非目标

**交付范围：**

- 默认 `HarnessGateway.send` fail closed（无 admission / 无 execution / 无 recorder builder → withheld，零 invoker）。
- T1 持久化 attempt admission（`v29/runtime/harness_attempts.py`，复用 migration 18/19/21 既有 authority）。
- T2 单连接、单事务、一次 commit 的真实 G5 执行与结算（`v29/runtime/harness_dispatch.py`）。
- 非测试 composition 入口 `compose_harness_dispatch`（未接 worker）。
- `ExecutionResult.settlement/replayed` 合同 + `worker.settlement_envelope` withheld guard。
- R1-01..R1-18 live/unit 矩阵（`v29/tests/test_harness_dispatch_live.py` 等）。

**非目标（本轮未做，也不声称）：**

- observe 执行路径；inverse/teardown 真实 Cordis authority。
- H4 timeout/crash/unknown lane 扩展；§14 G8-S 联合接口。
- production activation；`RuntimeWorker`/driver 的 harness 接线。
- 新增 migration；修改冻结 SQL（`v29/cordis/schema_*.sql`、`v29/cordis/migrations.py`）。
- retention、`v29/exec/native/**`、`v29/wasm/**`、`v26/**`、`docs/designs/**` 的任何改动。

---

## 2. T1/T2 设计摘要（与实现一致）

**T1（admission）：**

1. `HarnessGateway.send` 先做 kind gate；`admission is None` 或 `execution is None` 即刻 withheld。
2. claim 提取 → `pre_boundary_not_sent` 在 admission 前返回 `known_not_sent`。
3. 构建 harness request 与 **唯一**的 attempt record（`build_attempt_record`），`recorder.prepared_request(record, expected_entity_seq=0)`。
4. `SqlAttemptAdmission.admit`：`harness_event_append(prepared)`（不 commit）→ 同事务读 `effects` claim → 复核 → commit/rollback。
5. 只有 `committed` + effect 仍 `claimed` + token 一致 = `fresh`；其余是闭集 `replay/pending/unknown/conflict/stale/refused/integrity_error`，全部在 G5 之前结束。
6. caller 提供的 `harness_attempt_id` 必须逐字等于 `uuid5("v29-harness-attempt:{effect}:{attempt}:{fence}")`，否则 `refused(attempt_conflict)` 且零 SQL。

**T2（execution + settlement）：**

1. 前置：连接 `autocommit=False` 且事务 IDLE；run-scoped attempt 需 `run_stream_state` 存在（F4）。
2. `harness.dispatched(entity_seq=1)` → claim 复核。
3. `G5Invoker.invoke_document`（`commit=False`）**恰好一次**；`execute_calls` 在 `cursor.execute` 前递增。
4. 可选 `harness_episode_snapshot_cas` → `advance_v2`（要求 `committed`）→ `harness.settled/unknown(entity_seq=2)`。
5. **一次** `commit()`；任何异常 rollback、不换连接、不重试；commit 结果不确定标记 `commit_unknown`。
6. 结果统一 `settlement="withheld"`（结算已在事务内完成，调用方不得二次结算）。

**Replay：** 只读已提交的 `effects.outcome`，以 terminal `output_digest` / `receipt_digest=effects.outcome_digest` 绑定；不可证明则 `replay_unavailable` + withheld，绝不合成。

---

## 3. 18 行矩阵与命令/退出码

命令：`uv run --frozen python v29/tests/test_harness_dispatch_live.py` → **exit 2**，`pass=17 fail=0 blocked=1`，`case_count=18`。
证据：`v29/.scratch/r1-03/run-20261227T094557Z-7780/evidence.json`（ignored）。

| ID | 状态 | 证据要点 |
|---|---|---|
| R1-01 | PASS | fresh；seq 1/2/3；execute 1；receipt +1（step id 命中 receipt） |
| R1-02 | PASS | 顺序重复 → replay/withheld；零二次执行 |
| R1-03 | PASS | 2/8 进程 barrier；fresh 恰好 1；execute 合计 1；单 step id；receipt +1 |
| R1-04 | PASS | 伪造 attempt id → refused(attempt_conflict)；改 digest → conflict(event_conflict)；execute 0 |
| R1-05 | PASS | 旧 token → stale；execute 0；无新事件 |
| R1-06 | PASS | 缺 target/非 dispatch/非 s1/listener → refused/错误码；execute 0 |
| R1-07 | PASS | 4 类 fold → integrity_error；live 跨身份 → committed 后 dispatched 被拒并 rollback |
| R1-08 | PASS | prepared-only → pending；dispatched-only → unknown；execute 0 |
| R1-09 | PASS | replay 读 effects.outcome；output_digest 重算一致；receipt_digest 绑定 |
| R1-10 | PASS | failed → responded_error(invalid_response)；not_sent → known_not_sent |
| R1-11 | PASS | 无 effects SELECT → replay_unavailable；无合成；execute 0 |
| R1-12 | PASS | 同 payload replay；events 1→1、stream 1→1 |
| R1-13 | PASS | 同 slot 不同 payload → conflict；无写入 |
| R1-14 | PASS | commits=1；1 receipt；seq 1/2/3；stream 3、next_seq=4 |
| R1-15 | PASS | 5 阶段故障注入：commits=0、rollback、无 receipt/terminal/stream 残留 |
| R1-16 | PASS | commit 后 ACK loss → 重试 replay；execute 仍 1 |
| R1-17 | PASS | 子进程 exit 17；receipts 不变；重试 pending；re-claim 新 attempt 执行 1 次 |
| R1-18 | **BLOCKED** | 5 lane 各执行 1 次 + 重复 replay；缺 C17 denied/timeout/unknown fixture 与 committed lane 资产 |

---

## 4. 关键计数

| 指标 | 值 | 来源 |
|---|---|---|
| `execute_step` 实际调用（每个 admitted attempt） | 1（R1-01/03/09/14/15/16/17）；0（所有非执行裁决） | T2 `execute_calls` + `G5Invoker.execute_calls` 双计数 |
| T2 commit 次数（成功） | 1（R1-14；repro A5） | `transaction.commits` |
| T2 commit 次数（故障） | 0（R1-15 五阶段） | `commits=0` + rollback |
| `step_receipts` | 成功 +1；故障/非执行 0 变化 | bootstrap 计数 |
| events | 成功 seq `[1,2,3]`；故障仅 prepared=1；重复不新增 | `v29_cordis.events` |
| stream | 成功 3 行、producer `next_seq=4`；故障仍 1 | `run_stream_entries` |
| settlement | fresh-T2/replay/非 fresh 全部 `withheld`；legacy single-shot `eligible` | `ExecutionResult.settlement` |
| T1 live | `cases=127`，`fresh=1 per identity`，`receipts=0` | `v29/.scratch/r1-01/summary-…-7612.json` |

---

## 5. 并发 / ACK loss / crash 时间线（摘要）

- **并发 2 进程**：barrier 跨度 0.014 ms；decision `{fresh:1, pending:1}`；`total_invoker_calls=1`；receipt 6→7；单 step id。
- **并发 8 进程**：barrier 跨度 0.254 ms；decision `{fresh:1, pending:6, replay:1}`；`total_invoker_calls=1`；receipt 7→8；单 step id；所有结果 `withheld`。
- **ACK loss（R1-16）**：首次 `commits=1`、staged `dispatched→claim→execute→advance→terminal`、向调用方抛 `dispatch_failed`（withheld）；重试 decision=`replay`、`execute_calls=0`、值取自 `effects.outcome`、receipt 13 不变。
- **Crash（R1-17）**：子进程 `os._exit(17)` 于 commit 前；父进程观测 receipts 13→13、events=1、stream=1、effect 仍 `claimed`；重试 `pending`（零执行）；re-claim 后 attempt 2/fence 2 新 attempt id，执行 1 次、receipt 14、事件 seq 1/2/3，旧 attempt 保留 prepared。

---

## 6. 残差风险

| 风险 | 说明 | 缓解/后续 |
|---|---|---|
| **R1-18 fixture（BLOCKED）** | C17 denied/timeout/unknown 与 committed Rust/MoonBit 资产不存在；现有 lane 来自 ignored `.scratch`，且 normal lane 提交为 `failed`（Host decoder 拒绝 lane 原始输出） | 新 todo **R1-FIX-02** 提供 committed fixtures；在此之前 R1-18 不得写成 PASS |
| **F4 `run_stream_state` 无生产 writer** | run-scoped T2 在缺少 `run_stream_state` 时 `stream_state_missing` rollback；live 测试用 fixture 插入 | 由 G8-S/run 生命周期提供；部署文档必须写明；新 run 未建 stream state 前不能宣称可生产执行 |
| **A5-P 部署 grant** | `GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime` 是单连接 T2 的必要 ACL 前提；代码不执行它 | 写入部署说明；缺失时 T2 fail closed（42501 → `execute_denied`/withheld），不得改用第二连接 |
| **全局 advisory lock 吞吐** | T2 持有 `pg_advisory_xact_lock(24,1)` 到 commit（execute ≈ 50 ms 量级） | R1 不改 SQL；后续评估细粒度锁或批次化 |
| **无 worker 接线** | `RuntimeWorker` 仍用 `FakeProviderGateway`，harness 生产路径未启用；`settlement_envelope` 只加了 withheld guard | 后续 milestone 接线；接线时必须把 withheld 视为“不得结算” |
| **Replay 的 canonical 约束** | 只有 canonical JSON 业务输出可从 `effects.outcome` 重算 `output_digest` | 非 canonical → `replay_unavailable`；不得合成 |
| **Stage 回归红灯（R1 之外）** | `test_harness_lifecycle.py` 过期断言；`test_harness_process_v25_live.py` 离线 cargo | 新 todo **R1-FIX-01** / **R1-FIX-03** |
| **基线文档一致性** | HM 的 H3 “136 live cases” 属历史记录，当前该 gate 为红；本次已在 HM R1 段记录，不改写历史 | 由 R1-FIX-01 修复后重跑并回写 |

---

## 7. GO / NO-GO 与提交状态

| 范围 | 判定 |
|---|---|
| R1 幂等核心（fail closed / 唯一 fresh / 单事务 T2 / execute 恰好 1 / replay 只读已提交事实） | **GO**（17/18 行 PASS，真实 PG+G5 证据） |
| R1-18 跨 lane 全故障覆盖 | **NO-GO / BLOCKED**（fixture 缺口，scoped） |
| R1 里程碑完成（计划 §1.4 第 6 条：18 行全 PASS） | **NO-GO** |
| 完整 stage 回归全绿（计划 §5.5） | **NO-GO**（2 条红灯，均为 R1 之外原因） |
| 提交/推送 | **WITHDRAWN**：未执行 `git add`/`commit`/`push` |

**为什么本轮不提交：** 计划 §5.5 与本次任务都规定 stage 回归“任一失败即 STOP”，而 `test_harness_lifecycle.py`（预存过期断言）与 `test_harness_process_v25_live.py`（离线 cargo）为红；同时 R1-18 BLOCKED 使 §1.4 第 6 条不成立。所需修复均超出 R1-04 写域（计划 §5.5 要求“否则拆新 todo”），因此不强行 commit。工作区保留全部 R1 改动，等待 R1-FIX-01/02/03 关闭后重跑并提交。

---

## 8. 未完成项

1. **R1-FIX-01**：`test_harness_lifecycle.py` 迁移期望 19→21 的修正与重跑（136 live）。
2. **R1-FIX-02**：R1-18 committed fixture provisioning（C17 denied/timeout/unknown + Rust/MoonBit committed lane assets）。
3. **R1-FIX-03**：`test_harness_process_v25_live.py` 的离线 cargo 依赖。
4. **R1-FIX-04**：上述关闭后重跑 R1-04 门禁并提交 `v29: enforce durable S1 dispatch idempotency`、`push origin main`。
5. observe 执行路径、inverse/teardown 真实 authority、H4 异常 lane、§14 G8-S、production activation：明确不在 R1，仍未做。
6. `D-G5H-06` 仍 `open（正式裁决）`；`D-G5H-14` 仍 `documented`；H1–H4 退出表仍 `PENDING`。

---

## 9. 最终收口（R1-FIX-04，2026-12-27）

**结论：ACCEPT / GO。** R1-FIX-01（lifecycle）、R1-FIX-02（committed fixtures）、R1-FIX-03（offline cargo）全部关闭，独立 reviewer 复跑核心 16 条 + stage 13 条全部 exit 0，`test_harness_dispatch_live.py` **18/18 PASS exit 0**。

**证据根：**

- gate 日志与退出码：`v29/.scratch/r1-fix-04/run-20261227T111611Z/{results.tsv,logs/}`（ignored）
- 18 行 live 证据：`v29/.scratch/r1-fix-02/run-20261227T111638Z-18674/evidence.json`（`exit_code=0`、`case_count=18`、`summary={"PASS":18,"FAIL":0,"BLOCKED":0}`）
- fixtures gate：`v29/.scratch/r1-fix-04/run-20261227T111611Z/logs/test_harness_dispatch_fixtures.py.log`（246 cases）
- 独立 review：`docs/reviews/v29-g5h-r1-review.md` §8–§9

### 9.1 18/18 最终矩阵

命令：`uv run --frozen python v29/tests/test_harness_dispatch_live.py` → **exit 0**，`pass=18 fail=0 blocked=0`。

| ID | 场景 | 状态 | 最终证据要点（本轮 run） |
|---|---|---|---|
| R1-01 | 首次 prepared | **PASS** | fresh；execute 1/1；commits=1；receipt 4→5；seq 1/2/3；stream 3 |
| R1-02 | 顺序重复 | **PASS** | 第二次 `replay/withheld/replayed=True`；receipt 6 不变；零二次执行 |
| R1-03 | 2/8 进程并发 | **PASS** | 2 进程 `{fresh:1,pending:1}`、barrier 0.153 ms；8 进程 `{fresh:1,pending:6,replay:1}`、barrier 1.062 ms；两次 total invoker=1、单 step id、receipt 各 +1 |
| R1-04 | 伪造 attempt id / 改 request_digest | **PASS** | `refused(attempt_conflict)` / `conflict(event_conflict)`；execute 0；events/receipt 不变 |
| R1-05 | re-claim 后旧 token | **PASS** | `stale(stale_claim)`；execute 0；无新事件 |
| R1-06 | 缺 target / 非 dispatch / 非 s1 | **PASS** | `missing_target_field` / `operation_not_allowed` / `profile_not_admitted`；execute 0 |
| R1-07 | fold 损坏 / 跨 identity | **PASS** | 4 类 fold → `integrity_error`；live 跨身份 `refused:state_conflict` + rollback |
| R1-08 | prepared-only / dispatched-only | **PASS** | `pending`（fold `prepared`）/ `unknown`（fold `dispatched`）；execute 0 |
| R1-09 | terminal succeeded 重复 | **PASS** | 读 `effects.outcome`；`recomputed_output_digest=da822b12…`；`receipt_digest=outcome_digest`；execute 1→0 |
| R1-10 | terminal failed / not_sent 重复 | **PASS** | failed → `responded_error(invalid_response)`；not_sent → `known_not_sent`；均来自已提交事实 |
| R1-11 | reader 无 effects SELECT | **PASS** | `replay_unavailable`；无合成；execute 0 |
| R1-12 | 同 kind 同 payload 重复 append | **PASS** | `replay`；events 1→1；stream 1→1 |
| R1-13 | 同 slot 不同 payload | **PASS** | `conflict(event_conflict)`；events 1→1 |
| R1-14 | T2 成功全链 | **PASS** | commits=1；stages `dispatched→claim→execute→advance→terminal`；1 receipt；seq 1/2/3；stream 3 |
| R1-15 | T2 各阶段故障注入 | **PASS** | 5 阶段：commits=0、rollback、receipt 不变、仅 prepared（events/stream=1）、effect `claimed` |
| R1-16 | ACK loss 重试 | **PASS** | 首次 commits=1 后抛错 → `send_uncertain/withheld`；重试 `replay`、execute 0、值来自 `effects.outcome` |
| R1-17 | commit 前 crash | **PASS** | 子进程 exit 17；receipt 13→13、events=1、stream=1、effect `claimed`；重试 `pending` 零执行；re-claim attempt 2/fence 2 执行 1 次、receipt 13→14 |
| R1-18 | C17 全故障 + Rust/MoonBit | **PASS** | 8 条 committed lane：每 lane execute 1/1、重复零执行；normal 三语言 `succeeded` 且 `output_digest` 相同；denied/trap/invalid_response/unknown 真实分支；timeout SQLSTATE **57014**、无 receipt/terminal、重试 pending |

### 9.2 最终 gate 计数（全部 exit 0）

| 组 | 结果 |
|---|---|
| 核心（16） | migrations（1..5,7..21 / probe 22 / cleanup pass）、dispatch_repro `--expect=fixed` 43（A1–A9）、protocol 759、gateway 1089、composition 620、idempotency 433、negative 185（`not_implemented=0`）、inverse 827、teardown 1624、process 51、binding_unit 16、attempts 306、attempts_live 127（receipts=0）、dispatch 209、dispatch_live **18/18**、dispatch_fixtures 246 |
| Stage（13） | binding 17、registry 250、lifecycle **138 live**、crash 115、attempt 3242、debt_unit 139、listener 22、listener_live 28、listener_coordinator 26、process_live 17、process_session 25、process_v25 11、process_v25_live **2** |

### 9.3 关键计数（与首轮一致的终态）

| 指标 | 终态 |
|---|---|
| `execute_step` 实际调用/每个 admitted attempt | 1（执行行）；0（replay/pending/unknown/conflict/stale/refused/integrity_error） |
| T2 commit（成功/故障） | 1 / 0 |
| `step_receipts` | 成功 +1；故障/非执行 0 变化；重复 0 变化 |
| events | 成功 seq `[1,2,3]`；故障仅 prepared=1；重复不新增 |
| stream | 成功 3 行（producer next_seq=4）；故障仍 1 |
| settlement | fresh-T2 / replay / 非 fresh 全部 `withheld`；legacy single-shot `eligible` |
| `execute_calls` 双计数 | T2 + `G5Invoker` 每行相等，并与 `step_receipts` 交叉核对 |

### 9.4 GO / NO-GO（最终）

| 范围 | 判定 |
|---|---|
| R1 幂等核心 | **GO**（18/18，真实 PG+G5） |
| R1-18 committed 跨 lane 全故障 + Rust/MoonBit | **GO / PASS** |
| R1 里程碑完成（§1.4 第 6 条） | **GO** |
| 完整 stage 回归 | **GO**（13/13 exit 0；lifecycle 138、process_v25_live 2） |
| 提交/推送 | **GO**：单里程碑 commit `v29: enforce durable S1 dispatch idempotency` + `git push origin main` |

### 9.5 剩余风险（最终）

| 风险 | 状态/说明 | 后续 |
|---|---|---|
| **live G5 host library provisioning** | live gate 从 scratch staging copy 加载 pinned `libpgagent_wasm.dylib`（`sha256=808fb002…`），因 wasm host 依赖的 offline cargo 不可用；lane 资产不来自 scratch；干净 clone 上 live gate 会 BLOCKED（S10），不是 fake | 打包 pinned host library 或补齐其 cargo 闭包；属环境 provisioning |
| **R1-18 fixture 工具链** | 8 lane 每次由 committed 源码重建，依赖 clang/wasm-tools/rustc/moon；缺失即 BLOCKED | manifest 已锁 toolchain/digest；CI 需预置工具链 |
| **F4 `run_stream_state` 无生产 writer** | run-scoped T2 前置失败 `stream_state_missing`；live 用 fixture 插入 | 由 G8-S/run 生命周期提供；部署文档已写明 |
| **A5-P 部署 grant** | `GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime` 是单连接 T2 的 ACL 前提；代码不执行 | 部署时前置；缺失 → `execute_denied`/withheld，不得第二连接 |
| **全局 advisory lock 吞吐** | `pg_advisory_xact_lock(24,1)` 持有到 commit（execute ≈ 50 ms 量级） | 后续评估细粒度锁；R1 不改 SQL |
| **无 worker 接线** | `RuntimeWorker` 仍 `FakeProviderGateway`；只加 `settlement_envelope` withheld guard | 后续 milestone 接线；withheld 必须视为“不得结算” |
| **Replay canonical 约束** | 只有 canonical JSON 业务输出可重算 `output_digest`；否则 `replay_unavailable` | 不得合成；文档已写明 |
| **timeout lane 语义** | 无 receipt/terminal 是真实事实（57014 在写 receipt 前取消） | 不得写成 timeout 终态 |

### 9.6 未做事项（不变）

observe 执行路径；inverse/teardown 真实 Cordis authority；H4 timeout/crash/unknown lane 扩展；§14 G8-S 联合接口；`RuntimeWorker`/driver 生产接线与 production activation；新增 migration / 冻结 SQL 修改；retention 修改。`D-G5H-06` 仍 open，`D-G5H-14` 仍 documented，H1–H4 退出表仍 `PENDING`。
