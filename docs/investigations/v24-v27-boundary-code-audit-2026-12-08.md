# V24 / V27 边界代码审计与开发清单

日期：2026-12-08
性质：只读代码审计 + Oracle 裁决落地；不实施代码。
Oracle 输入：[oracle-chat-2026-12-08-111603-untitled-chat-69b1f4-3c74.md](<prompt-exports/oracle-chat-2026-12-08-111603-untitled-chat-69b1f4-3c74.md>)

## 0. 工具降级与证据边界

本轮按用户要求派出 RepoPrompt `explore` agent，并依次尝试显式 Step-5、`engineer`、`design` 路由。所有会话均停在 provider 队列中，`agent_manage.get_log` 只有初始 user message，没有任何工具调用或代码读取。相关会话已全部取消。

因此本文**不冒充 RepoPrompt explore agent 的调查结果**，而是基于协调者直接读取 V24、V25、V26 与 RepoPrompt CE 源码后的代码级审计，并结合 Oracle 的三层拆分裁决。所有结论均给出 file:line，可独立复核。

## 1. Oracle 裁决的准确含义

Oracle verdict：**Modify**。

- V27 拥有公共六动词 API 与瞬态 runtime 协调。
- V24 内核拥有持久准入、幂等、CAS、权威读状态、run/effect 账本与领域结算。
- V24 不应退化成 provider；provider-like 的是外部执行和事件适配器。
- 六动词按层拆，不按动词整体搬迁。

目标链路：

```text
客户端 → V27 Public Session API → V24 权威命令/查询面
V27 Runtime Worker → V24 DriverBackend → Provider/Executor adapter
```

## 2. V24 当前实现事实

### 2.1 六动词仍是 run 级 SQL 入口

- `poll` / `wait_check` 是 run 级只读 DEFINER，直接读 `runs` / `events`：[47_verbs.sql:35-70](<v24/sql/47_verbs.sql#L35-L70>)、[47_verbs.sql:96-144](<v24/sql/47_verbs.sql#L96-L144>)。
- `cancel` / `steer` / `respond` / `start` 是 INVOKER wrapper，只做本地 shape 校验后调用 `v24.advance`：[47_verbs.sql:73-94](<v24/sql/47_verbs.sql#L73-L94>)、[47_verbs.sql:147-169](<v24/sql/47_verbs.sql#L147-L169>)、[47_verbs.sql:172-195](<v24/sql/47_verbs.sql#L172-L195>)、[47_verbs.sql:198-224](<v24/sql/47_verbs.sql#L198-L224>)。
- 持久幂等键由 `(principal_id, request_key)` 派生 effect id；同键不同 payload 由 `advance` 冲突拒绝。当前 wrapper 已把 `request_key` 与 canonical payload 传入唯一写口。
- `poll` 的 `after_revision` 与 `wait_check` 的 `registration_generation / epoch / after_event_seq` 是不同证据，不能互相替代。

### 2.2 SessionService 已承担产品控制语义

[SessionService](<v24/session/service.py#L37-L48>) 当前拥有：

- session store、principal、driver、锁、wait rotation、recovery errors；
- owner 线程路由与 waiter 唤醒：[service.py:84-108](<v24/session/service.py#L84-L108>)；
- session→run 解析、presentation、replay、interaction payload：[service.py:128-187](<v24/session/service.py#L128-L187>)；
- close session 时先 cancel、再 dispose、再删除本地 store：[service.py:198-220](<v24/session/service.py#L198-L220>)。

这些都是 V27 公共控制面与瞬态协调职责，不应继续留在 V24 内核。

### 2.3 backend protocol 已是正确接缝

[v24/session/models.py](<v24/session/models.py#L56-L113>) 已定义：

- `DriverBackend`：`recover / step / complete / observe / journal_debt_scopes / rehydrate / close`；
- `SessionBackend`：`start / poll / cancel / steer / respond / wait_check`。

这说明 V24 已具备“内核驱动面”和“会话操作面”的抽象点。目标架构应稳定这两个窄面，而不是让 V27 直接调用 SQL 或持有 HostDB。

### 2.4 AgentRuntime 是单体 composition root

[v24/ui/control.py:42-69](<v24/ui/control.py#L42-L69>) 的 `AgentRuntime` 同时创建：

- HostDB；
- HostJournal；
- PluginDispatcher / registry；
- HostWorker；
- UI scopes/plugins/discoveries/active run caches。

它应重构为 V27 的 composition root；V24 只保留 DB/journal/worker 的 kernel adapter。

### 2.5 HostWorker 已具备 prepare / execute / finish 分段

[worker.py:722-838](<v24/host/worker.py#L722-L838>) 已把一轮拆成：

- `prepare`：reconcile / resume / recover / discover / claim；
- `execute`：只执行 captured dispatch；
- `finish`：settle / late generation / journal cleanup。

这是 V27 runtime worker 应复用的驱动面，但 provider/tool 的具体执行应通过 adapter 注入，而不是继续绑在 V24 UI runtime。

### 2.6 当前主要风险

1. **公共 API 与持久权威混在 V24**：SQL wrapper 同时服务 UI/CLI，未来 V27 接入会出现两个公共入口。
2. **SessionService 本地 store 与 DB run 状态并存**：`active_run_id`、bindings、waiters、presentation 都可能成为第二读模型。
3. **AgentRuntime 直接持有 HostDB/Journal/Worker**：V27 无法独立替换 provider 或执行后端。
4. **Stop / delivery / terminal 易混淆**：worker 的 `dispatch_started` 是本地 journal 事件，不是 V25 committed boundary；`cancel` 受理也不等于 provider 已停止。
5. **恢复债务与业务终态易混淆**：`StepResult.pending_work=None` 表示未知，只有明确 False 才能断言索引为空；run 终态不等于清理完成。
6. **旧六入口迁移前必须核验事务路径**：当前选中材料展示 wrapper 调用 `advance`，但完整幂等/CAS/恢复行为仍需以 SQL 与 gate 为准，不能只凭 Python 推断。

## 3. V24 应该改什么

### 3.1 保留：账本内核

V24 继续拥有：

- `runs / effects / requests / events / pins / installs` 等权威持久状态；
- `v24.advance` 唯一领域写口；
- `start / cancel / steer / respond` 的持久准入、幂等、CAS、状态转移与结算；
- `poll / wait_check` 的权威快照、游标、唤醒检查；
- claim / settle / recover / debt enumeration；
- HostDB 的封闭 RPC 白名单与 IDLE 纪律；
- HostJournal 的 append-only、fsync、read-back、崩溃恢复。

### 3.2 移出：产品控制与运行时协调

迁往 V27：

- 公共 `start / poll / wait / cancel / steer / respond` API；
- `session_id → current run` 解析；
- 终态 `steer` 开新 run 的产品语义；
- `user_turn_no`、session snapshot、cursor 组合；
- wait 循环、通知、订阅、重连；
- 输入路由、draft、producer/queue；
- attempt ownership、Stop fence、terminal drain、teardown；
- UI presentation、replay page、interaction payload 组装；
- AgentRuntime composition root。

### 3.3 稳定四组窄合同

#### A. CommandPort

```text
submit_start(principal, scope, input, budget, request_key)
submit_cancel(principal, run_id, expected_generation, request_key)
submit_steer(principal, run_id, expected_generation, instruction, request_key)
submit_respond(principal, run_id, interaction_id, response, expected_generation, request_key)
```

返回必须区分：`committed / replay / conflict / stale / invalid / unknown`。持久准入与领域变更在同一权威提交边界内。

#### B. QueryPort

```text
snapshot(run_id)
poll(run_id, after_revision)
wait_check(run_id, registration_generation, epoch, after_event_seq)
recoverable_effects(scope)
debt_state(scope)
```

纯读，不创建 effect、不推进 revision、不消费 wake。

#### C. DriverPort

沿用并收窄现有 `DriverBackend`：

```text
recover(session_binding)
step(scope, allow_dispatch)
complete(scope, token, outcome)
observe(run_id)
journal_debt_scopes()
rehydrate(scope, realm, toolset)
close()
```

V27 worker 调用 DriverPort；V24 driver 负责 claim/journal/settle，provider adapter 只做外部 IO。

#### D. SettlementPort

稳定 effect 身份、当前 fence CAS、original identity、outcome digest、receipt replay、late evidence。V25 的 `LedgerPort/Executor` 约束可作为参考，但不能绕过 V24 现有 `advance`。

### 3.4 V24 改造 work items

| 优先级 | Work item | Key files | Done when | 测试向量 | 禁止事项 |
|---|---|---|---|---|---|
| P0 | 冻结六动词行为基线 | `v24/sql/47_verbs.sql`、`30_advance.sql`、`40_interpreters.sql`、现有 S3/S4/S6 gates | 每个动词的寻址、幂等、CAS、错误码、终态/等待行为有 golden | replay、同键异 payload、ACK loss、stale generation、unknown wall | 不改 expected 造绿 |
| P0 | 提取 CommandPort | `v24/sql/47_verbs.sql`、`v24/host/db.py` | V27 可经窄 RPC 提交四写动词，不直连表 | 命令重放、冲突、过期、结果未知 | 不暴露任意 SQL |
| P0 | 提取 QueryPort | `47_verbs.sql`、`49_host_reads.sql`、`v24/host/db.py` | V27 可读权威 snapshot/cursor/wait/debt | poll/wait 纯读、竞态、注册失效 | 不把通知当权威 |
| P0 | 明确 DriverPort | `v24/session/models.py`、`v24/host/worker.py` | prepare/execute/finish 可独立注入 executor | prepared/started/finished crash、late result | 不让 V27 直写 journal |
| P1 | 拆分 AgentRuntime | `v24/ui/control.py`、`v24/session/service.py` | UI 只调用 V27 Session API；V24 保留 kernel adapter | UI/CLI 共用同一 backend | 不保留 UI runtime 第二权威 |
| P1 | 收窄 SessionService | `v24/session/service.py`、`store.py` | 会话分组/投影迁往 V27；V24 只留 durable binding/query | 冷恢复、终态 steer、waiting respond | 不新建 session_status 表 |
| P1 | Journal 最小投影 | `v24/host/journal.py`、V25 evidence adapter | V27 只消费最小 metadata/digest，不读 provider 原文 | secret scan、partial append、corrupt tail | 不把 transcript 当 evidence |
| P2 | Kernel 替换准备 | `v24/sql/**`、迁移文档 | 可在不改 V27 公共 API 的前提下替换内核 | contract fixtures、双实现对照 | 不双写、不影子派发 |

### 3.5 暂时保留的兼容入口

迁移期可保留：

- `v24.start/cancel/steer/respond/poll/wait_check` 作为 V27 adapter 的底层 RPC；
- `HostDB` 的两连接模型与 IDLE 检查；
- `HostWorker` 的 prepare/execute/finish；
- 现有 SQL wrapper 供旧客户端使用。

但新架构公共入口必须统一到 V27；旧入口只能标记为 compatibility，不得再扩展产品语义。

## 4. V27 应该开发什么

### 4.1 公共 Session Control API

V27 对外提供：

- `start(session_id 新建)`
- `poll(session_id)`
- `wait(session_id, cursor)`
- `cancel(session_id, expected_generation)`
- `steer(session_id, instruction, expected_generation)`
- `respond(session_id, interaction_id, response, expected_generation)`

职责：

- 稳定 session identity；
- 请求格式、错误语义、兼容策略；
- session→run 解析；
- 终态 steer 开新 run；
- 等待、订阅、唤醒、重连；
- UI/CLI/MCP/SDK 共用。

V27 不直接决定持久状态；所有写命令经 V24 CommandPort。

### 4.2 Runtime Coordinator 模块

| 模块 | 职责 | RepoPrompt CE 参考 |
|---|---|---|
| `SessionIncarnationIndex` | session/tab/binding incarnation，拒绝 stale endpoint | `AgentSessionIncarnationIndex.swift` |
| `AttemptLifecycleTracker` | attempt ownership、stage、liveness sequence | `AgentRunAttemptLifecycle.swift`、`AgentRunLifecycleContracts.swift` |
| `InputRouter` | 纯路由策略：start/follow-up/steer/waiting/refuse | `AgentSessionInputRouting.swift` |
| `DeliveryCoordinator` | accepted/not-dispatched/delivery-uncertain 收据 | `AgentSessionMessageDelivery.swift` |
| `StartStopFence` | deferred producer 创建任务前捕获，跨 follow-up 保留 | `AgentRunStartStopFence.swift` |
| `TerminalCommitBarrier` | drain→重验→stage→publish→teardown→successor | `AgentRunTerminalCommitBarrier.swift` |
| `ProviderGateway` | provider-neutral start/send/interrupt/cleanup/event contract | `NativeAgentRuntimeControlling.swift` |
| `LivenessMonitor` | 真实 progress vs heartbeat，stale/乱序拒绝 | `AgentRunLifecycleTracker.swift` |
| `RecoverySanitizer` | 冷恢复不伪造 active；unknown 保持 unknown | `AgentSessionRestoreSupport.swift` |
| `EventPublisher` | 单写者、coalesce、publication receipt | `AgentSessionDiskWriter.swift` |
| `DelegationAuthority` | 恢复描述不恢复权限，revoked 不复活 | `DelegationScopeContinuityRecovery.swift` |
| `CompactionScheduler` | terminal 后、successor arbitration 后有界压缩 | `AgentSelfCompactTerminalScheduler.swift` |
| `DecisionCoordinator` | request ownership、cancellation、readiness generation | `DecisionCoordinator.swift` |

### 4.3 V24 Adapter

V27 内开发：

- `V24CommandClient`：调用 CommandPort；
- `V24QueryClient`：调用 QueryPort；
- `V24DriverClient`：调用 DriverPort；
- `V24SettlementClient`：处理 receipt/replay/late evidence；
- `V24JournalProjection`：把 V24 journal 投影成 V27 最小事件；
- `V24RegistryAdapter`：把 V24 approved registry 映射为 provider/tool catalog。

Adapter 不得直写 V24 表，不得自己实现第二套幂等或状态转移。

### 4.4 Provider / Executor Adapter

V27 通过统一 `ExecutorGateway` 分派：

- V24 model provider adapter；
- V25 `ReferenceOwner` / `ProcessInvokeExecutor`；
- V26 Fiber / pgwasm body；
- 未来其他 control/execution backend。

统一结果至少区分：

- `responded`
- `known_not_sent`
- `send_uncertain`
- cleanup/residual debt annotation

异常本身不能证明未发送。

### 4.5 数据所有权

| 数据 | 所有者 |
|---|---|
| session→run 持久绑定、run/effect 状态、命令回执、fence、outcome、恢复证据 | **V24 内核** |
| draft、偏好、本地队列、路由、liveness、publication pending、teardown pending、UI projection | **V27** |
| provider 原文、raw response、transcript | V24 journal 或 V27 投影层，按最小权限暴露 |
| 一旦承诺“输入已持久接收”，恢复依据必须在 V24 | **V24** |

V27 可以保存可重建 projection，但不能让 projection 决定命令是否合法。

### 4.6 部署形态

1. **第一阶段**：V27 与 V24 同进程，V27 统一公共入口。
2. **第二阶段**：V27 API 与 worker 可按 scope 独立部署，但同一执行作用域只能有一个经持久 fence 验证的有效 driver owner。
3. **第三阶段**：V24 内核替换或 V26 接入；V27 公共 API 保持不变。

## 5. V27 开发 work items

| 优先级 | Work item | Key files | Done when | 测试向量 | 禁止事项 |
|---|---|---|---|---|---|
| P0 | Session Control API | `v27/runtime/session_api.*` | 六动词公共语义稳定，UI/CLI 共用 | start/poll/wait/cancel/steer/respond 全套 | 不再直调 SQL |
| P0 | V24 Command/Query Adapter | `v27/adapters/v24_*` | 所有写经 CommandPort，读经 QueryPort | replay/conflict/stale/unknown | 不直写表 |
| P0 | Attempt + Fence | `v27/runtime/attempt.*`、`start_stop_fence.*` | stale producer 不能提交到新 attempt | stop/start 竞态、follow-up fence | 不刷新旧 fence |
| P0 | Delivery Coordinator | `v27/runtime/delivery.*` | not-dispatched 与 uncertain 严格区分 | enqueue reject、provider uncertain、late result | 不自动重发 uncertain |
| P0 | Terminal Barrier | `v27/runtime/terminal_barrier.*` | drain/owner/publication/teardown 分阶段可恢复 | duplicate commit、publication retry、teardown once | 不把本地状态当终态 |
| P1 | Provider Gateway | `v27/providers/*` | provider-neutral contract，V24/V25/V26 可接入 | model/tool/process/wasm 统一结果 | 不绑定具体 provider |
| P1 | Liveness + Recovery | `v27/runtime/liveness.*`、`recovery.*` | 冷恢复不伪造 active，unknown 保持 unknown | sequence 乱序、时钟回拨、cold restore | 不重建 permit |
| P1 | Event Publisher | `v27/runtime/event_publisher.*` | 单写者、coalesce、receipt、失败不撤销已提交 | 并发写、写失败、重启 | 不覆盖权威历史 |
| P1 | Delegation Authority | `v27/runtime/delegation.*` | 权限不随恢复复活，扩权显式批准 | revoked grant、衰减 scope、跨 session | 不把 provenance 当权限 |
| P2 | Compaction Scheduler | `v27/runtime/compaction.*` | terminal 后有界压缩，active tool 存在时不启动 | tool drain、successor、local input wins | 不 inline 调 provider |
| P2 | Decision Coordinator | `v27/runtime/decision.*` | request/cancellation/readiness fence | cancel race、readiness 变化 | 不把旧结果用于新配置 |

## 6. 迁移顺序

1. **钉 V24 合同基线**：六动词、幂等、CAS、游标、恢复、债务。
2. **V27 入口切到同一 V24 内核**：旧客户端继续可用，不双写、不影子派发。
3. **迁 SessionService / AgentRuntime 协调职责到 V27**：V24 保留 Command/Query/Driver/Settlement。
4. **按 scope 交接 driver**：停旧 owner 新派发 → 盘点在途/未知 → fence 交接 → 新 owner 恢复。
5. **最后才替换内核或接 V26**：V27 API 不变，V24/V26 物理绑定单独验收。

## 7. 最终结论

V24 不是被删掉，而是**缩成干净的账本与驱动内核**：持久准入、幂等、CAS、权威读状态、run/effect、结算与恢复。

V27 不是再写一个 provider，而是**完整的 RepoPrompt 式公共控制面与 runtime 协调层**：六动词 API、session/attempt、输入路由、交付收据、Stop fence、terminal barrier、provider gateway、liveness、冷恢复、事件发布、委托与压缩。

六动词的归属因此是：

- **公共 API：V27**
- **持久裁决与账本：V24**
- **瞬态执行协调：V27**
