# v26 原生长期运行 agent：Oracle 两 lane 设计裁决 Brief

- 日期：2026-11-17
- 状态：Oracle 输入，不是已批准设计
- 目标读者：两条独立 Oracle lane
- 相关：`docs/designs/v25-rust-control-pump-2026-11-06.md`、`docs/designs/v24-session-control-design-verified-2026-11-05.md`、`docs/designs/v23-minimal-agent-loop-2026-10-09.md`
- 外部参考：`/Users/wxl/Projects/loopx`（只读；运行时不得依赖）

## 0. 需要裁决的问题

用户的要求已经改变，不再是“loopx 作为插件还是核心原语”，而是：

> **pg-agent 的产品要实现“开箱即用的长期运行 agent”。基础 loop、session 控制、loopx 机制必须全部在 pg-agent 内，没有外部依赖，浑然一体。**

请每条 lane 独立给出一份**可实施的目标架构设计**，并明确回答：

1. 这个目标是否应该在 v26 做，而不是塞进 v25？
2. 基础 loop、session 控制、macro 控制应该分成几个事务端口/状态机？还是应该合并进一个 `advance`？
3. 如果分成两个端口，如何证明它不是“第二套状态机/第二个 scheduler”，而是同一个产品？
4. session 是否必须从 `sessions.json` 迁到 PostgreSQL？迁移代价和风险是什么？
5. loopx 的哪些机制必须原生移植，哪些可以简化，哪些可以不做？如何证明达到 loopx 的控制水平？
6. 最小可靠 schema、状态机、事务边界、崩溃恢复矩阵是什么？
7. 第一个可验收 milestone 应该是什么？

## 1. 不可协商的产品约束

1. **运行时零 loopx 依赖**：不 import loopx、不 shell out `loopx` CLI、不要求安装 loopx Python 包、不启动 loopx 进程。
2. **基础 loop 保持 v24/v25 的执行权威**：`runs`/`effects` 仍是唯一执行主体；不建第二个 claim/queue/recovery。
3. **长期运行是默认产品能力**：不是可选插件，不是示例脚本；默认 gate 必须覆盖。
4. **人类始终可以 pause/stop/approve**；人类命令优先于自动 turn。
5. **没有 grant 不自动跑；没有 receipt 不完成、不 spend；没有 evidence 不宣称完成。**
6. **外部 IO 不进数据库事务**；provider/tool 调用前两连接 IDLE。
7. **单 owner/单 journal writer** 不能破坏；崩溃后不能重复 turn、不能重复 spend。
8. **不建 workflow 引擎**：RepoPrompt 的 workflow 是提示词模板/编排约定，不是第二套状态机。

## 2. 已确认的 pg-agent 事实

### 2.1 v24 执行内核

- 冻结内核十张表；执行主体是 `v24.runs`，没有 `sessions` 表、没有 `turns` 表。`runs` 字段含 `run_id/scope_id/parent_run_id/status/epoch_no/registration_generation/turn_no/...`（`v24/sql/10_schema.sql:25-61`）。
- run 状态闭集：`running/waiting/completed/failed/cancelled/blocked_unknown`；终态与 `ended_at IS NOT NULL` 等价，`waiting` 与 `interaction IS NOT NULL` 等价（`v24/sql/10_schema.sql:50-57`）。
- `v24.events.seq` 是 per-entity 序号，不是全局 offset（`v24/sql/10_schema.sql:231-244`）。
- `v24.advance` 是唯一领域写口；host 不得直接写私表，不得持 G 锁跨外部 IO（`docs/designs/v25-rust-control-pump-2026-11-06.md:176-188`）。
- v25 接管后 Rust owner 拥有两连接、唯一 journal writer、provider、dispatcher、scheduler、supervisor；Python 只保留 UI/session、catalog 批准快照、兼容门面（`docs/designs/v25-rust-control-pump-2026-11-06.md:53-60`）。
- v25 明确拒绝“Rust 仅 run_once，fair 留 Python”；接管必须整体转移执行侧（同文件 `:60`）。
- v25 的 SQL/事务约束：每次 RPC 独立短事务；显式 READ COMMITTED；provider/backend/文件 IO 前两连接 IDLE；`v24.advance` 唯一领域写口；host 禁止直接 `FROM v24.*` 或任意 SQL（同文件 `:176-188`）。

### 2.2 v24 session 控制

- 已确认结论：**会话是分组与控制门面，不是第二个执行状态机；`runs` 仍是唯一执行主体。不建 `turns` 表、不建 `run_attempts` 表、不建可写 `session.status`。**（`docs/designs/v24-session-control-design-verified-2026-11-05.md:44-51`）
- S0 的 session 存放在 `sessions.json` v2；`session_id` 稳定；一个 session 一个活动 run；六动词 `start/poll/wait/cancel/steer/respond`。
- 六动词的真实语义（节选）：
  - `start(scope_id, owner_fiber_id, input, budget, request_key)`；v24 不检查“同 scope 是否已有活动 run”。
  - `poll(run_id, after_revision)` 返回 run 投影；`wait_check` 才支持 `after_event_seq`。
  - `cancel/steer/respond` 都带 `expected_generation` 与 `request_key`；终态返回 `already_terminal`；`waiting` 的 `steer` 会清 interaction 并推进 generation。
  - 详见 `docs/designs/v24-session-control-design-verified-2026-11-05.md:99-109`。
- S0 的边界：不改 `v24/sql/**`、`v24/load.py`、`v24/host/deepseek.py`；S1 才加 `runs.session_id` 与部分唯一索引（同文件 `:53-66`、`:706-740`）。
- v24 的 `sessions.json` 是 host 文件，不是 DB；Rust macro 无法直接读取，也不能靠它做跨进程/崩溃恢复。

### 2.3 v24 工具/插件 ABI

- 工具插件是 approved adapter → one-shot line-JSON subprocess；生命周期是 `install/prepare/fiber_control/start/tool/final/...`；插件没有 DB/provider 凭据，不能 claim/recover、不能扩展 provides。
- 它是**模型调用的工具后端**，不是 turn 生命周期插件；不能用它承载 goal/quota/scheduler。
- 相关：`v24/s11/README.md`、`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md`、`docs/designs/v25-rust-control-pump-2026-11-06.md:53-60`。

### 2.4 v24 执行循环

- `v24/host/worker.py` 明确“one process, at most one in-flight effect”；`run_once(scope)` 每轮只 claim 一个 effect；`run_until_idle(scope, max_rounds=16)` 有界推进。
- v24 UI 的 `AgentRuntime.drive()` 有 `max_rounds_per_turn=64`，`stats.progress == 0` 时返回 `stalled`（`v24/ui/control.py:44`、`:246-257`）。
- 这说明：基础 loop 已经是“短轮次 + 有界推进”，适合作为长期运行的 micro 层；但它没有 goal cadence、quota、跨 session 调度。

### 2.5 既有分层结论

- v23 明确非目标：long-running scheduler、supervisor、auto tick；Worker 只执行一轮，Control 一个 `execute(op)`，Host 纯 `decide`（`docs/designs/v23-minimal-agent-loop-2026-10-09.md`）。
- v24 的调查结论：session 控制与工具/插件协议正交；RepoPrompt 式 workflow 层（session 对象、workflow prompt/agent 编排、subagent join、transcript）在 v24 当时未实现（`docs/investigations/v24-plugin-vs-agent-sequencing-brief-2026-10-29.md`）。
- v13 的调查结论：RepoPrompt 的 workflow 本质是提示词模板，不是引擎；LLM 才是编排器（`docs/investigations/v13-long-loop-workflow-borrowing-gap-2026-09-28.md`）。

## 3. 已确认的 loopx 事实

### 3.1 权威边界

- `dsh-loopx-plugin` 是 DSH 宿主适配器，不是 loopx 控制面。
- DSH 拥有 Agent/Session 生命周期、模型与工具执行、inbox 排序、session 事件、UI transport、沙箱、provider 凭据、billing、trace；LoopX 拥有 Goal、Agent、Todo、binding、quota、lifecycle、progress、scheduler、evidence、settlement 权威（`/Users/wxl/Projects/loopx/docs/integrations/deepseek-harness-control-plane-adapter.md:49-51`）。
- 文档明确：**Do not duplicate the LoopX control plane inside DSH.** 两条路径必须收敛到同一 Goal/Todo/evidence/settlement 语义；DSH 不拥有 durable decisions/work authority（同文件 `:35-39`）。
- 插件没有 model-facing LoopX tools、没有 binding sidecar、没有 durable Goal/Todo store；它不能替代 loopx 决策，也不能 grant model/tool authority（同文件 `:53-55`）。
- DSH plugin 只有在精确 Session 调用 `loopx` skill 后才激活 Driver；Driver 向 LoopX 问 `quota should-run`，并把 heartbeat 排入同一 Session；LoopX 仍是唯一 Goal/Agent/Todo/quota/binding 权威（`/Users/wxl/Projects/loopx/packages/dsh-loopx-plugin/README.md`）。

### 3.2 Scheduler / heartbeat

- Host 拥有唤醒和外部 effect；LoopX 拥有 cadence proposal 与验证规则；只有绑定 proposal identity 的 host readback 才能形成 durable scheduler ACK（`/Users/wxl/Projects/loopx/docs/development/control-plane-course/07-host-scheduler-and-heartbeat.md:3-4`）。
- Host 是 trigger，不是第二控制面；scheduler 根据已解析 lifecycle 决定下一次 cadence，不独立做业务推理（同文件 `:128`）。
- quiet wait 不 poll、不 spend；monitor 只在 material writeback 时 spend；ACK 本身不构成 delivery、不 spend（同文件 `:211`、`:274-289`）。
- cadence 会因 todo/gate/evidence/monitor due/agent lane 变化而 reset；旧 monitor cadence 不能因“比较省”继续沿用（同文件 `:166`、`:321-324`）。

### 3.3 Quota / TurnEnvelope

- quota 状态包含 `blocked_health/operator_gate/focus_wait/eligible/waiting/throttled/paused`；自动 turn 还会因 `goal_stopped` / `compute_quota_zero` 硬暂停（`/Users/wxl/Projects/loopx/loopx/control_plane/quota/states.py:7-43`）。
- TurnEnvelope 是跨 host 的授权/结算载体；有 action signature、settlement identity、journal；不是单纯的提示词。
- `loopx turn run-once` 的 host adapter 读一个 `loopx_turn_host_request_v0`，执行 bounded `primary_action`，输出一个 `loopx_turn_result_v0`；adapter 不读 goal/todo 状态、不 spend（`/Users/wxl/Projects/loopx/loopx/dsh_goal_mode/README.md`）。

### 3.4 Todo/Goal 状态

- Todo 状态：`open/done/blocked/deferred`；任务类型含 `advancement_task/continuous_monitor/user_gate/user_action/blocker`；有 continuation policy、completion continuation、evidence/monitor metadata（`/Users/wxl/Projects/loopx/loopx/control_plane/todos/contract.py:77-169`）。
- Goal activation 只有 `active/stopped`；pause 不是独立状态，避免第二套状态机（`/Users/wxl/Projects/loopx/loopx/control_plane/goals/activation.py`）。
- 这说明 loopx 的控制水平不是“更多表”，而是：**准入、单次授权、结算、证据、cadence、人类优先、崩溃恢复** 这些不变量。

## 4. 基线方案（需要两条 lane 批判/改进）

这不是已批准方案，只是协调者当前的最佳草案。请两条 lane 独立判断，不要因为它是基线就接受。

### 4.1 总体

> 一个产品、一个 daemon、一个 PostgreSQL、两个事务端口、一个控制循环。

```text
pgagentd (Rust)
  UI/CLI --IPC--> control_advance
                   sessions/goals/todos/bindings/grants/quota/schedule/events
                        |
                        | RunCommand
                        v
                   run_advance / pump
                   runs/effects/tools/provider/journal
                        |
                        | RunReceipt
                        v
                   observe/settle
```

- `control_advance`：session + goal + todo + binding + grant + quota + schedule 的唯一写口。
- `run_advance` / pump：run + effect + tool dispatch + provider + journal 的唯一执行口。
- 同一个 daemon 循环顺序调用两者；`control_advance` 选 goal，`run_once` 选 effect。
- 不建第二个 claim/queue/recovery；不建 workflow 引擎。

### 4.2 一个循环

```text
while running:
    drain session/goal commands        # 人类优先
    control_advance(select_goal)       # 最多创建一个 grant/run
    run_once(fair=True)                # 执行一个 effect
    if run_terminal:
        control_advance(observe_run)   # 应用 receipt、结算 quota
    sleep_until(min(next_wake_at), event)
```

### 4.3 Session S2

- 把 `sessions.json` 迁到 PostgreSQL `sessions` 表。
- 六动词公共合同不变；`control_commands` 做幂等账本。
- 一个 session 一个活动 run 由 `run_links` 唯一索引兜底。
- 理由：Rust daemon 需要读 session/goal binding；本地 JSON 不能支撑跨进程、崩溃恢复、DB 级约束。

### 4.4 最小 schema

| 表 | 作用 |
|---|---|
| `sessions` | 稳定会话身份、当前 run、状态 |
| `control_commands` | 六动词/goal 命令幂等账本 |
| `goals` | 目标、验收、约束、优先级、`next_wake_at`、backoff |
| `todos` | 工作项、依赖 DAG、任务类型、验收、证据要求 |
| `agents` | 执行身份、lane、能力、配额策略 |
| `goal_bindings` | goal ↔ agent ↔ session |
| `run_links` | run ↔ session/goal/grant；一个 session 一个 active run |
| `turn_grants` | 单次 turn 的准入、权限、预算 |
| `turn_receipts` | 结果、证据、实际花费；一个 grant 一个 receipt |
| `quota_ledger` | hold/spend/release/adjust |
| `goal_events` | goal 时间线、等待游标、UI |
| `goal_memory` | 长期记忆、决策、证据摘要 |

硬不变量：

1. 一个 goal 最多一个活动 grant。
2. 一个 session 最多一个活动 run。
3. 一个 agent 最多一个活动 binding。
4. 没有 grant 不启动 goal turn；没有 receipt 不完成、不 spend。
5. spend 绑定 grant，只能一次。
6. todo DAG 无环；done 不可变；单次计划变更有限额。
7. `control_advance` 不做外部 IO；`run_advance` 不写 goal/todo/quota 表。
8. 所有命令 `(principal, request_key)` 幂等；所有状态变更写 event。

建议用 DB role 权限兜底：`pgagent_control` 只能写 control schema，`pgagent_run` 只能写 run schema，UI 不直连 DB。

### 4.5 TurnGrant / turn_submit

- `turn_grants` 是原生授权：`authority`（read/write/exec/delegate）、`budget`、`expires_at`、`turn_instance_id`。
- 工具 dispatcher 在执行副作用工具前校验 grant；越权返回 `authority_denied`。
- 模型必须调用原生 `turn_submit` 工具提交结构化结果：`outcome`、`todo_updates`、`work_evidence`、`validation_evidence`、`next_wake`。
- `turn_submit` 只校验/返回，不直接写 control 表；control 在 `observe_run` 统一应用。
- 没有合法 `turn_submit` → `contract_rejected`，todo blocked，不标完成。

### 4.6 Quota

- grant 创建时 `hold` 最大预算；结算时 `spend` 实际花费并 `release` 余额；过期/撤销释放 hold。
- run unknown 时保留 hold 为 debt，阻塞后续 grant，直到人工/恢复结算。
- 人类主动 turn 走 `human` ledger，不占自动 quota，但仍记账。
- 不单独维护可写余额；由 ledger 聚合。

### 4.7 Scheduler / human

- `goals` 上放 `next_wake_at/backoff_level/last_decision/last_material_fingerprint/wait_reason`。
- `advance` 重置 backoff；`wait` 按 `resume_when` 或 backoff；monitor 无变化指数退避；material change 重置；blocked 不自动 wake；complete/cancelled 停。
- 人类 `steer/respond/pause/approve` 优先级最高；pause 撤销未 claim 的 grant；活动 run 默认跑完当前 turn，`stop now` 走 cancel。
- `user_gate` todo 不自动跑，等待人类决策。

### 4.8 迁移 / 验收

- loopx 只作为一次性迁移源和 conformance fixture；运行时不允许 loopx。
- 控制水平验收：无 grant 不跑、无 receipt 不完成/不 spend、一个 goal 不并发两个 turn、人类可 pause/stop、崩溃不重复、无 busy loop、完成有 evidence。
- 阶段：M0 合同/schema；M1 S2 session；M2 goals/todos/planning；M3 grants/quota/turn_submit + 单 goal；M4 scheduler/human/recovery + 多 goal；M5 memory/UI；M6 loopx import/conformance；M7 包装/硬化。

## 5. 需要两条 lane 重点挑战的点

1. **两个端口是不是“第二套状态机”？** 如果是，替代方案是什么？合并进 `v24.advance` 是否可行？代价是什么？
2. **session S2 的时机**：v25 还没接管完，是否应该先做 S2？S2 会不会破坏 v24 M4 的 34 项 gate？
3. **control/run 的原子性**：admission 时 `control_advance` 是否应该在同一事务调用 `run_start`？还是写 outbox 由 pump 消费？各自 crash 窗口是什么？
4. **settlement 的及时性**：run 终态后由 daemon `observe`，如果 crash 在 settle 前，恢复扫描是否能保证 exactly-once？要不要 v24 出 outbox/trigger？
5. **TurnGrant 是否足够**：DB grant + dispatcher 校验，能否替代 loopx 签名 envelope？跨进程/远程 host 的未来是否需要签名？
6. **quota 模型**：hold/spend/release 是否足够表达 loopx 的 window/throttle/operator gate/focus wait？会不会过度简化？
7. **todo/frontier**：v1 应该移植 loopx 多少规则？最小可用集合是什么？如何避免“计划质量”成为不可验收的模糊项？
8. **scheduler**：native DB timer 是否真的能替代 host ACK？哪些 loopx 语义必须保留（proposal identity、material change reset、quiet no-spend）？
9. **Rust/Python 分工**：macro engine 应该和 pump 同一个 Rust daemon，还是允许 Python 内部模块？如果 Python，如何保证单 owner/lease？
10. **迁移**：v24 `sessions.json` 如何迁？loopx 现有 goal/todo 是否要导入？如何做 dual-run/conformance？
11. **最小 milestone**：如果只能先做一个垂直切片，应该切哪一段？为什么？
12. **最大风险**：这个设计最可能失败的地方是什么？给出可证伪的 gate。

## 6. 要求的输出格式

每条 lane 请输出一份完整设计，至少包含：

1. **裁决摘要**：逐条回答 §0 的 7 个问题，明确“接受/修改/拒绝基线”。
2. **架构**：分层、端口、所有权、单 owner/lease、Rust/Python 放置。
3. **状态模型**：表/字段/状态机/不变量；给出最小 schema，不要只给概念。
4. **关键流程**：start goal → plan → grant → run → turn_submit → observe/settle → next wake；人类 pause/steer/approve 的插入点。
5. **事务与崩溃**：每个事务边界、外部 IO 位置、崩溃矩阵、恢复算法。
6. **Quota/authority**：hold/spend/release、unknown debt、工具越权、人类 turn。
7. **Scheduler**：next wake、backoff、material change、quiet no-spend、多 goal 公平。
8. **Session S2**：迁移、六动词语义、一个活动 run、回滚。
9. **loopx 对齐矩阵**：必须移植/可简化/不做；如何证明控制水平，不是功能堆砌。
10. **阶段计划**：M0–M7 或你认为更合理的切片；每个 gate 的完成判据。
11. **风险与反对意见**：明确写出你不同意基线的地方，以及为什么。
12. **第一里程碑**：一个可实施、可验收的垂直切片。

约束：

- 不要写代码；这是设计裁决。
- 不要假设 loopx 运行时可用。
- 不要用“后续再补”掩盖关键不变量；如果某个不变量第一版做不到，明确说。
- 不要只做批评；必须给出可替代的完整设计。
- 如果认为“两个端口”是错的，给出一个更强的单端口方案，并说明如何避免巨型 `advance`。
- 如果认为“native macro”应该放在 Rust 之外，说明单 owner/lease 和 IPC 边界。

## 7. 协调者当前倾向（仅供挑战，不是结论）

- 倾向两个端口、一个循环；反对把 goal/todo/quota 塞进 `v24.advance`。
- 倾向 session S2 先于 macro 自动循环；否则 Rust 读不到 session binding。
- 倾向 TurnGrant 替代签名 envelope；第一版单机单 owner，不需要跨 host 签名。
- 倾向 quota 先做 hold/spend/release + window，不复制 loopx 全部规则。
- 倾向 v1 只做 todo DAG + 简单 frontier，不移植 loopx 全部 replan 规则。
- 倾向 Rust daemon 拥有 control + run；Python 只做 UI。
- 倾向 v26 做，不塞进 v25；v25 先完成 Rust pump。

请两条 lane 独立裁决，不要互相引用；协调者最后做差异对照和综合。
