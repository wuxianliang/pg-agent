# V27 公共 Session Control API 与瞬态运行时设计（新建型）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-08 |
| 状态 | Proposed；EGM 已评审，待 Deep Plan 与实现验收 |
| 性质 | **从零开发 V27**；V24 已存在并主要做内核收窄 |
| 依据 | [边界代码审计](../investigations/v24-v27-boundary-code-audit-2026-12-08.md)、[V24 内核设计](v24-kernel-boundary-refactor-2026-12-08.md)、RepoPrompt CE 协调模块 |
| EGM | `.egm/reports/7/egm-design-1.md`（私有工作证据，不提交） |

## 1. 产品定义

V27 是 RepoPrompt 式**公共控制面 + 瞬态执行协调层**，不是 provider，也不是第二套持久状态机。UI、CLI、MCP、SDK 共用同一组六动词；所有命令合法性和持久结果由 V24 裁决。

```text
Client → V27 SessionAPI → V24 CommandPort / QueryPort
V27 RuntimeWorker → V24 DriverPort → Provider/ExecutorGateway
```

### 1.1 目标

- 稳定 session identity 与六动词 API：start/poll/wait/cancel/steer/respond。
- session→run 解析投影、终态 steer 开 successor、等待/通知/重连。
- attempt ownership、Stop fence、交付收据、terminal drain、teardown、冷恢复。
- provider-neutral 执行网关与最小事件发布。

### 1.2 非目标

- 不直接连接 HostDB、不直写 V24 表/journal、不实现第二套幂等或状态转移。
- 不把本地 projection、缓存、wait 循环当作权威终态。
- 不在 V27 保存 provider transcript 作为第二事实源。
- 不在第一阶段做跨进程 driver 或 V26 接入。

## 2. 替代方案（EGM blocker 闭环）

| 方案 | 优点 | 拒绝理由 |
|---|---|---|
| V24 继续拥有公共 API，V27 只做薄 facade | 改动少 | 产品语义继续留在内核，无法独立替换 UI/provider；违背审计裁决 |
| V27 自持 session→run 持久绑定 | 实现直接 | 形成第二权威；终态 steer 并发与冷恢复无法只靠 projection 保证 |
| V27 只做 SDK，不迁 runtime | 范围小 | 无法统一 Stop/attempt/delivery/terminal 语义；旧 AgentRuntime 仍是事实 composition root |
| **V27 控制/协调 + V24 持久账本/驱动** | 清晰唯一权威，可替换 provider，保留既有内核 | 需要端口提取、绑定原子命令和迁移验收；成本可分段 |

选择最后一项。性能上同进程 RPC 增加一次窄边界调用，但避免双状态机的一致性成本；跨进程优化推迟到合同冻结之后。

## 3. 公共 API 合同

### 3.1 寻址与输入

| API | 输入 | 行为 |
|---|---|---|
| `start` | principal、client_session_key、input、budget、request_key、可选 endpoint/catalog | 创建稳定 session id 与首个 run；重复 client key/request key 返回原结果 |
| `poll` | session_id、可选 cursor | 返回权威 snapshot + 有界事件 + 下一 cursor |
| `wait` | session_id、cursor、timeout | 注册/检查/订阅/重读；返回 snapshot、wake、cursor |
| `cancel` | session_id、expected_generation、request_key | 经 V24 原子命令；受理不等于 provider 已停止 |
| `steer` | session_id、instruction、expected_generation、request_key | 活动 run 调 V24 run steer；终态由 V24 原子创建 successor 并切换 binding |
| `respond` | session_id、interaction_id、response、expected_generation、request_key | 精确匹配 waiting interaction；不伪造模型响应 |

所有写命令必须携带 request key。同键同 canonical payload 重放原回执；同键异 payload 冲突；结果未知时保留原 key 对账，禁止自动生成新 key。

### 3.2 响应信封

```text
{
  v, ok, disposition, session_id, run_id, binding_generation,
  snapshot?, cursor?, delivery?, error?
}
```

- `disposition`: `committed | replay | conflict | stale | invalid | unknown`。
- `snapshot`: V24 权威 run projection 的最小公共投影，不添加本地猜测状态。
- `delivery`: `accepted | not_dispatched | delivery_uncertain`，与命令是否持久提交分开。
- `error`: 稳定 code + 可重试标志；不返回 prompt/content/reasoning/密钥。

### 3.3 公共 cursor

```text
cursor = {
  session_id, run_id, binding_generation,
  registration_generation, epoch_no, after_event_seq,
  after_revision, incarnation_id
}
```

- `after_revision` 与 `after_event_seq` 是不同证据，不互相替代。
- run/binding 变化时返回新 cursor，客户端丢弃旧 run 的事件 offset。
- registration stale 时由 V27 重建注册并以权威 snapshot 重定 cursor。
- 通知不是游标；只有 V24 `wait_check`/`poll` 返回值能推进 cursor。
- wait 超时不是失败终态；返回当前权威 snapshot 和新 cursor。
- `session_id/run_id/binding_generation` 来自 V24 binding；`registration_generation/epoch_no/after_event_seq/after_revision` 来自 QueryPort 返回值；`incarnation_id` 由 V27 启动时生成，只用于拒绝旧 endpoint，不是持久权威。
- run/binding 变化：返回 `redirected` + 新 run 的 snapshot/cursor，事件窗口只含新 run，不跨 run 拼接 offset。epoch 或 incarnation 不匹配：返回 `cursor_stale`，客户端用新 cursor 重试；registration stale：V27 重建注册并重定 cursor。
- 若请求的 `after_event_seq` 早于当前可读取窗口，返回 `cursor_expired` + 当前权威 snapshot 与可读窗口起点；不假装补齐历史。压缩不得改变 V24 权威 events；V27 projection 压缩只影响可重建 UI 页。

### 3.4 V24 能力映射与依赖

| V27 需求 | 当前基础 | V24 必须提供/扩展 | 依赖阶段 |
|---|---|---|---|
| start/poll/cancel/steer/respond | `v24.start/poll/cancel/steer/respond` + HostDB | 白名单 CommandPort/QueryPort；保持原语义 | V24 M1 |
| session 解析、终态 steer successor | 当前无持久 session binding | `session_bindings` + 原子 `session_start/session_steer` + `resolve_session(principal, session_id)` | V24 M2 |
| wait/cursor | `v24.wait_check` + registration/epoch/event seq | 纯读 QueryPort + 注册/cursor 所需权威字段 | V24 M1/M2 |
| attempt/fence/delivery | DriverBackend/StepResult/DispatchOutcome | 同进程 DriverPort、original identity/current fence、executor 注入 | V24 M1 |
| recovery/debt | journal debt、host_* 分页 | 有界 recoverable_effects、None/False 债务语义 | V24 M1 |
| settlement/late evidence | advance/effect/request 账本 | complete 子面 receipt replay；V27 无结算写权 | V24 M1 |

因此 N0 可先以 fake contract 开发；N1 的端到端闭环必须等 V24 M1/M2 对应能力完成，不能靠 V27 本地补权威。

### 3.5 终态 steer 线性化合同

V24 `session_steer(principal, session_id, instruction, expected_generation, request_key)` 是唯一入口。事务按 `(principal, session_id)` 锁 binding，验证 current run 与 generation：活动 run 调原 run steer；终态则创建 successor、递增 binding_generation、原子切换 current_run、写回执。并发不同 key 的请求串行化，后到者看到新 binding/generation；同 key 同 payload 返回原 receipt，异 payload conflict。V27 不先查终态再分派两个不同命令。

## 4. 数据所有权

| 数据 | 唯一权威/存储者 | V27 可持有 |
|---|---|---|
| session→current run 持久绑定、binding generation | V24 | 可丢弃投影 |
| run/effect/command receipt/fence/outcome/recovery evidence | V24 | 引用、digest、最小状态 |
| provider 原文、raw response、transcript | V24 HostJournal | 经授权的 digest/引用；默认不持久化原文 |
| draft、偏好、本地队列、路由、liveness、publication/teardown pending | V27 | 所有；均可在重启后重建/重新对账 |
| UI projection/event page | V27 projection store | 可重建最小字段；不得决定命令合法性 |

保留与访问：journal 原文保留期由 V24 journal 策略管理；V27 默认只保存 event kind、时间、身份、digest、状态和引用。敏感字段按最小权限过滤，日志与公开报告不含 prompt/content/reasoning/key。

## 5. Runtime Coordinator 合同

所有模块遵循：单 scope 串行协调；状态由明确 owner 写；外部 IO 不进入数据库事务；异常不能证明未发送。

| 模块 | 输入 → 输出 | 核心不变量 |
|---|---|---|
| `SessionIncarnationIndex` | endpoint+binding → incarnation | 拒绝 stale endpoint；重启重新登记，不复用旧 owner |
| `AttemptLifecycleTracker` | run/fence/event → attempt stage | 单调 liveness sequence；乱序/旧 sequence 拒绝 |
| `InputRouter` | snapshot+input+policy → start/follow-up/steer/waiting/refuse | waiting 普通问题要求 respond；路由不直接写 V24 |
| `DeliveryCoordinator` | command receipt+dispatch receipt → delivery state | not-dispatched 与 uncertain 严格区分；uncertain 不自动重发 |
| `StartStopFence` | start/stop/follow-up → captured fence | deferred producer 创建任务前捕获；follow-up 不刷新旧 fence |
| `TerminalCommitBarrier` | drain→recheck→stage→publish→teardown→successor | 只有 V24 权威终态可提交；发布失败不撤销已提交终态；teardown once |
| `LivenessMonitor` | heartbeat/progress → live/stale | heartbeat 不等于 progress；拒绝时钟回拨造成的伪活跃 |
| `RecoverySanitizer` | 持久 binding+journal debt → recovery plan | 冷恢复不伪造 active；unknown 保持 unknown |
| `EventPublisher` | authoritative delta → publication receipt | 单写者、coalesce 不丢权威顺序；写失败重放同事件 |
| `DelegationAuthority` | grant/revocation → current authority | 恢复描述不恢复权限；revoked 不复活 |
| `CompactionScheduler` | terminal+tool drain+successor → compaction job | active tool 存在不启动；不 inline 调 provider |
| `DecisionCoordinator` | request+cancel+readiness generation → decision | 取消/配置变化后旧结果不能用于新配置 |

### 5.1 调用顺序

```text
SessionAPI
  → InputRouter + DeliveryCoordinator（受理与幂等解释）
  → V24 CommandPort（持久裁决）
  → AttemptLifecycleTracker + StartStopFence
  → RuntimeWorker
      → V24 DriverPort.step（prepare/claim）
      → ProviderGateway.execute（captured dispatch）
      → V24 DriverPort.complete（settle）
  → V24 QueryPort（权威重读）
  → TerminalCommitBarrier
  → EventPublisher / Teardown / RecoverySanitizer
```

## 6. Provider / Executor Gateway

### 6.1 合同

```text
capabilities() -> {model, tool, process, wasm, interrupt, cleanup}
start(owner, fence, catalog) -> provider_owner
send(owner, dispatch) -> ExecutionResult
interrupt(owner, request_key) -> InterruptReceipt
cleanup(owner) -> CleanupReceipt
subscribe(owner) -> ordered provider events
status(owner, dispatch_identity) -> found | known_not_sent | pending | unknown
reconcile(owner, dispatch_identity, late_evidence) -> ExecutionResult
close(owner)
```

`dispatch` 必须携带 attempt_id、run_id、scope_id、effect_id、driver_epoch/task_id、canonical payload digest；adapter 不得重新选择 attempt 或改写身份。

### 6.2 结果语义

```text
ExecutionResult:
  disposition = responded | known_not_sent | send_uncertain
  value/digest?, events?, wall_ms?
  cleanup = complete | pending | unknown
  residual_debt?
```

- `responded` 只表示获得可解释结果，不等于 run 已终态。
- `known_not_sent` 必须有 adapter 的明确证据；超时/异常默认 `send_uncertain`。
- `interrupt accepted` 只表示请求受理，不等于 provider 已停止；terminal barrier 仍须 drain。
- cleanup unknown/pending 必须进入 residual debt，不得因 run 终态而清除。
- `send_uncertain` 后，RuntimeWorker 使用原 dispatch identity 调用 gateway `status/reconcile`，并将带原 effect/run/attempt/fence 身份的 late evidence 交给 V24 `complete/reconcile_original`。`found` 才能继续 settle；`known_not_sent` 才允许策略性重试；`pending/unknown` 保留债务并按有界退避查询。adapter 明确宣告无法对账时进入 `blocked_unknown` 升级路径，不能无限自旋或自动重发；长期缺失由运维/恢复策略裁决，不伪报完成。
- V24、V25、V26 adapter 仅实现各自外部 IO，不拥有持久状态转移。

## 7. 故障与 unknown 矩阵

| 边界 | 观察 | 持久证据 | 允许动作 | 禁止 |
|---|---|---|---|---|
| Command RPC | committed/replay | V24 request/effect receipt | 推进协调 | 新 key 重放 |
| Command RPC | unknown | 原 request key、canonical digest | 同键查询/重试对账 | 当作失败另开 run |
| prepare/claim | claimed，未 dispatch | V24 journal debt | 恢复原 effect | 新 effect 重发 |
| provider send | known_not_sent | adapter receipt | 按明确策略重试原 effect | 伪造 responded |
| provider send | send_uncertain | dispatch identity + journal | 对账/等待 late evidence | 自动重发副作用 |
| complete/settle | stale owner/fence | original identity + current fence | 记录 stale，交恢复 | 改写原身份 |
| terminal publish | 写失败 | V24 已提交终态 | 重放 projection | 回滚 V24 终态 |
| cleanup | pending/unknown | residual debt | 幂等重试/保留债务 | 宣称全部完成 |

## 8. 部署与交接

### 8.1 阶段

1. **同进程统一入口**：V27 API/Worker 与 V24 adapter 同进程；UI/CLI 经 V27；单 scope 单 driver。
2. **按 scope 独立部署**：API 与 worker 可分离，但 driver owner 必须经持久 fence 验证；跨进程 DriverPort 另立合同。
3. **替换内核/接 V26**：V27 API 不变，仅替换 adapter 并单独验收物理绑定。

### 8.2 交接协议

旧 owner 停止新派发 → 盘点在途/unknown/debt → 验证旧 owner 不再推进 → 持久 fence 转移 → 新 owner 从 V24 recover → 对账完成后开放 dispatch。任何一步未知都不交接；禁止两 owner 并行影子派发。

回滚只允许回到仍兼容的 V27/V24 版本；binding/schema 不匹配时 fail-closed，不得让新代码读旧权威数据。

### 8.3 EGM Stage 9 意见落地

| 发现 | 裁决 |
|---|---|
| V24 能力未证明 | §3.4 逐项列出当前基础、必需扩展与 M1/M2 依赖；N1 不得本地补权威 |
| 终态 steer 无线性化合同 | §3.5 冻结唯一 V24 原子入口、锁、generation 与并发结果 |
| 首批文件边界缺失 | N0/N1 文件清单见 §9；其余模块只留合同，不提前实现 |
| cursor 失效不完整 | §3.3 增加 redirected/cursor_stale/cursor_expired、窗口起点与字段来源 |
| provider unknown 无对账闭环 | §6.2 增加 status/reconcile、原身份 late evidence、found/known_not_sent/pending/unknown 动作与升级路径 |

## 9. 实施阶段与硬门槛

| 阶段 | 交付 | 硬门槛 |
|---|---|---|
| N0 合同骨架 | 六动词 API、类型、V24 fake contract fixtures | API/cursor/错误 golden；无 SQL 依赖 |
| N1 垂直闭环 | V24 Command/Query/Driver adapters + fake executor + attempt/fence/delivery/terminal | start→poll→wait→steer/respond→cancel→terminal→recover 全链；unknown 不重发 |
| N2 真实宿主接入 | 复用 V24 model adapter；统一 UI/CLI 入口 | fake gates 全绿；受控 real smoke 非 gate；单 owner |
| N3 运行时完善 | liveness、recovery、publisher、delegation | 乱序/回拨/冷恢复/ revoked fixtures |
| N4 高级能力 | compaction、decision、V25/V26 gateway adapters | 各自合同与故障矩阵；不改变公共 API |

P0 不是“六动词接口文件” alone：N1 必须包含一个 fake executor 的端到端闭环，否则不能以“Provider Gateway 在 P1”为理由交付不可运行骨架。

### 9.1 首批文件边界

| 阶段 | 新建 | 修改 | 明确排除 |
|---|---|---|---|
| N0 | `v27/__init__.py`、`v27/session/models.py`、`v27/session/api.py`、`v27/adapters/contracts.py`、`v27/tests/test_contracts.py` | 无 V24 文件 | 数据库、真实 provider、UI 迁移 |
| N1 | `v27/runtime/attempt.py`、`start_stop_fence.py`、`delivery.py`、`terminal_barrier.py`、`worker.py`、`v27/providers/base.py`、`fake.py`、`v27/adapters/v24_commands.py`、`v24_queries.py`、`v24_driver.py`、`v27/tests/test_vertical_slice.py` | `v24/host/db.py` 仅白名单端口；`v24/ui/control.py` 仅增加 V27 composition 入口（实际依赖 V24 M1/M2） | liveness/compaction/delegation/decision 实现；V25/V26 adapter；跨进程 |
| N2 | `v27/providers/v24_model.py`、`v27/ui_adapter.py` | 既有 UI/CLI 入口切到 V27 | 新 provider 网络 gate |

N0/N1 的每个模块只能通过合同接口协作；不得在 `session/api.py` 直接 import HostDB，或在 fake provider 中复制持久状态转移。

## 10. 测试与完成定义

- 六动词完整矩阵：start/poll/wait/cancel/steer/respond；同键 replay/conflict；stale generation；unknown wall。
- 竞态：stop/start、follow-up fence、wait 检查—订阅、终态 steer 并发、publication retry、teardown once。
- 恢复：prepared/started/finished crash、ACK loss、late result、partial append/corrupt tail、冷恢复。
- 安全：secret scan、最小 journal projection、revoked grant、跨 session 拒绝。
- 反例：本地终态不得覆盖 V24；异常不得推断未发送；通知不得推进权威 cursor；run 终态不得清除 cleanup debt。
- 每个里程碑按 AGENTS.md 实跑全部相关 gate、更新收尾工件、逐路径提交并推送。

V27 完成当且仅当：统一六动词 API 可运行；所有持久裁决经 V24；无第二权威/双 owner；unknown 与交付语义有可执行 fixtures；冷恢复、terminal barrier 和 provider cleanup 全链验证通过。
