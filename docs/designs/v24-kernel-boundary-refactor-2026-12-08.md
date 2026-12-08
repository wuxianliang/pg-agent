# V24 账本与驱动内核边界收窄设计（修改型）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-08 |
| 状态 | Proposed；EGM 已评审，待 Deep Plan 与实现验收 |
| 性质 | **修改已开发的 V24**，不是重建内核 |
| 依据 | [边界代码审计](../investigations/v24-v27-boundary-code-audit-2026-12-08.md)、[既有会话控制核验设计](v24-session-control-design-verified-2026-11-05.md)、V24 SQL/host/session/UI 源码 |
| EGM | `.egm/reports/6/egm-design-1.md`、`.egm/reports/6/egm-structural-1.md`（私有工作证据，不提交） |
| 配套 | [V27 公共控制面与瞬态运行时设计](v27-session-control-runtime-2026-12-08.md) |

## 1. 目标、非目标与裁决

### 1.1 目标

V24 缩成干净的**持久账本与驱动内核**：持久准入、请求/effect 幂等、CAS、权威读状态、run/effect 账本、领域结算、claim/recover、journal 完整性与恢复债务枚举。公共六动词和产品会话语义归 V27。

### 1.2 非目标

- 不替换 PostgreSQL，不重写 `v24.advance`，不建立第二套状态转移。
- 不在 V24 UI 中继续扩展 session 产品语义。
- 不在本阶段把 DriverPort 升级为跨进程协议。
- 不改变既有六动词的 run 级语义、错误码、游标和优先级来“凑齐”新架构。
- 不以修改 expected、删除 gate 或降低 byte-lock 要求制造绿色。

### 1.3 EGM 意见落地

| EGM 发现 | 裁决 |
|---|---|
| session→run 绑定归属矛盾 | **持久绑定归 V24**；V27 只缓存可重建解析投影。新增绑定必须与 start/终态 successor 命令同事务 |
| Driver/Settlement 写者不清 | V24 DriverAdapter 是唯一 claim/journal/settle 写者；V27 Worker 只调用端口并注入 executor |
| SettlementPort 合同不足 | 本阶段是 DriverPort 的封闭结算子面，不另开写口；所有写仍经 `v24.advance` |
| 旧 SQL 入口可绕过 V27 | 旧 wrapper 只作内核 RPC 底座；UI/CLI 的产品入口统一经 V27 兼容 adapter，不新增旧公共语义 |
| Driver token/跨进程不明 | 第一阶段明确同进程、单 scope 串行；dispatch token 不可持久化、不可跨进程，跨进程另立里程碑 |
| Query 分页与 None/False | 保留 `host_*` 的 limit/has_more/next_cursor；债务未知必须保留，不得清空 |
| wait 检查—订阅竞态 | 强制“注册/游标 → 检查与订阅 → 返回前权威重读”；通知只唤醒，不推进游标 |
| Stage 8：绑定事务路径缺失 | 新增白名单 `session_start/session_steer` 函数，在单事务内锁 binding、调用 advance/start、更新 binding 与回执 |
| Stage 8：解析授权缺失 | `resolve_session(principal, session_id)`；SQL 从登录身份重推 principal，非 owner 不泄露存在性 |
| Stage 8：M1/M2 依赖倒置 | M1 CommandPort 仅 run 级四写；session-aware 命令与 binding 解析全部推迟 M2 |
| Stage 9 round 2：首次绑定并发 | 先获取 principal/session 的 transaction-scoped advisory lock，再锁/读/插 binding；失败全回滚 |
| Stage 9 round 2：M1 签名歧义 | §4.1 分列 M1 run 级与 M2 session-aware 签名，M2 不得改写 M1 合同 |

## 2. 现状基线与兼容合同

### 2.1 必须冻结的行为

| 动词 | 当前权威行为 | 本阶段要求 |
|---|---|---|
| `start` | run 级；`scope_id/owner_fiber_id/input/budget/request_key`；无“同 scope 活动 run”检查 | 原 wrapper 行为不变；session 语义由新的原子 session command 承载 |
| `poll` | `after_revision` 只影响 changed；events 恒为最早 64 条 | 不伪装为 event cursor 分页 |
| `wait_check` | 校验 registration generation；events 按 `after_event_seq`；wake=terminal/interaction/epoch/event/none | 原错误码、wake 优先级和纯读性质不变 |
| `cancel` | generation 非空；终态 `already_terminal`；同键重放 | 不变 |
| `steer` | waiting 不拒绝，会清 interaction；blocked_unknown 拒绝 | V27 在公共层执行 waiting 策略，但不得改写 run 级合同 |
| `respond` | 必须 waiting 且 interaction id 精确匹配 | 不变 |

证据：[47_verbs.sql](../../v24/sql/47_verbs.sql)、[40_interpreters.sql](../../v24/sql/40_interpreters.sql)。先运行并保存 S3/S4/S6 及相关 dp4/dp5/dp6 gate 基线，再改代码。

### 2.2 兼容原则

1. 六个 SQL wrapper 保留为 **kernel Rpc compatibility**，函数名、参数、角色、返回信封和错误码不删不改。
2. 新代码不得直接拼 SQL 或调用未登记函数；只能通过 HostDB 白名单 RPC。
3. 旧 UI/CLI 通过 V27 compatibility facade 使用同一 session API；不得保留两套终态 steer/waiting/respond 解释。
4. 迁移期不双写、不影子派发；同一 scope 同时只有一个有效 driver owner。
5. 只有新公共入口、全部行为 golden、恢复/交接 gate 均通过后，才可退役旧 UI 直接控制路径。

## 3. 目标分层与目录

```text
V27 Session API / Worker / ProviderGateway
                 │ 封闭 RPC + 同进程 DriverPort
                 ▼
V24 kernel adapters
  CommandAdapter / QueryAdapter / DriverAdapter / SettlementAdapter
                 │
       v24.advance + host_* + journal/worker
                 ▼
       PostgreSQL / append-only HostJournal
```

V24 新增/调整模块：

| 模块 | 职责 | 禁止 |
|---|---|---|
| `v24/kernel/contracts.py` | 端口值类型、disposition、游标、绑定命令 | 引入 UI/session store 类型 |
| `v24/kernel/commands.py` | 四写命令 + session 原子命令的封闭 RPC | 任意 SQL、V27 本地裁决 |
| `v24/kernel/queries.py` | snapshot/poll/wait/debt/recovery 有界读 | 写 effect、消费 wake |
| `v24/kernel/driver.py` | 复用 HostWorker prepare/execute/finish，注入 executor | V27 直写 journal |
| `v24/kernel/settlement.py` | 身份校验、receipt replay、late evidence 转发 | 自建回执账本 |
| `v24/kernel/bindings.py` | session→current run 持久绑定读写 | 用 UI `sessions.json` 作权威 |

既有 `v24/session/models.py` 的 `DriverBackend` 是接缝；`SessionBackend` 与 `SessionService` 的产品控制职责在 V27 落地后标记 deprecated compatibility，不继续扩展。

## 4. 四组窄合同

### 4.1 CommandPort

M1 仅实现以下 run 级合同（保持现有 wrapper 可用）：

```text
submit_start(principal, scope_id, owner_fiber_id, input, budget, request_key)
submit_cancel(principal, run_id, expected_generation, request_key)
submit_steer(principal, run_id, instruction, expected_generation, request_key)
submit_respond(principal, run_id, interaction_id, response, expected_generation, request_key)
```

M2 才增加 session-aware 扩展，不改变 M1 方法签名：

```text
session_start(principal, session_id, scope_id, owner_fiber_id, input, budget, request_key)
session_cancel(principal, session_id, expected_generation, request_key)
session_steer(principal, session_id, instruction, expected_generation, request_key)
session_respond(principal, session_id, interaction_id, response, expected_generation, request_key)
resolve_session(principal, session_id) -> BindingSnapshot
```

- session-aware 命令在 V24 内部解析 binding，并执行 CAS。
- 终态 `steer`：在**同一权威事务**内复核旧 run 终态与 expected generation、创建 successor run、更新 session current binding、写入命令回执。不得由 V27 先读后写两次 RPC 拼接。
- 同 `(principal_id, request_key)` 同 canonical payload 返回原 receipt；异 payload 返回 conflict。
- 返回枚举：`committed / replay / conflict / stale / invalid / unknown`。`unknown` 表示调用结果不可判定，不表示未提交；重试必须沿用原 request key。
- 所有领域变更仍唯一经 `v24.advance`；binding 更新与 advance 同事务，失败全回滚。
- 具体事务路径：新增受 HostDB 白名单管理的 `v24.session_start` / `v24.session_steer` SECURITY DEFINER 函数。函数先以 `hashtextextended(principal_id || ':' || session_id, seed)` 获取 **transaction-scoped advisory lock**，再按 `(principal_id, session_id)` 锁定/读取 binding 行；首次启动时行不存在也由同一 advisory lock 串行化。拿到锁后，在同一数据库事务内调用既有 `v24.start` 或 `v24.advance`，随后插入/更新 binding 并返回命令回执；任一语句失败整个事务回滚，因此首次创建失败不会留下孤立 run。`session_steer` 的终态判断、expected_generation 校验、successor start、binding_generation 递增和 current_run 切换共享同一锁与线性化点。advisory lock 碰撞只会造成额外串行化，不会破坏正确性。无需重写 `advance`，但新增函数属于 M2 的显式 schema/RPC 扩展。
- `principal` 来自已验证的登录身份，由 SQL `session_user`/`v24.principal_id` 在函数内重新推导；调用方传参不能自提权。`resolve_session` 必须带 principal，非 owner 返回 `not_found_or_denied`。

### 4.2 QueryPort

```text
snapshot(run_id)
poll(run_id, after_revision)
wait_check(run_id, registration_generation, epoch, after_event_seq)
resolve_session(principal, session_id)
recoverable_effects(scope, after_created_at, after_effect_id, limit)
debt_state(scope) -> {pending_work: bool | None, recovery_has_more: bool | None}
```

- 纯读，不创建 effect、不推进 revision、不消费 wake、不修改 driver offset。
- `recoverable_effects` 保留现有 effect 类型过滤、排序、limit、has_more、next_cursor；禁止无界全量返回。
- `None` = 未知，`False` = 内核明确断言空；任何异常/部分读取都不得把未知转换成 False。
- `poll` 与 `wait_check` 的证据不可互换；QueryPort 不生成公共 session cursor，转换由 V27 完成。

### 4.3 DriverPort（第一阶段同进程）

```text
recover(binding) -> RecoveryPlan
step(scope, allow_dispatch) -> StepResult
complete(scope, token, outcome) -> StepResult
observe(run_id) -> Observation
journal_debt_scopes() -> set[scope]
rehydrate(scope, realm, toolset)
close()
```

- 唯一写者是 V24 DriverAdapter/HostWorker；V27 Worker 是调用与注入 executor 的协调者。
- `prepare` 完成 reconcile/resume/recover/discover/claim；返回 captured dispatch descriptor。
- `execute` 只执行该 descriptor，不重新读取可变配置，不直接写 DB/journal。
- `finish` 只接受原 token、original identity、当前 fence；settle/journal cleanup 由 V24 完成。
- token 是同进程能力对象，不是序列化协议；重启后必须从 journal/DB recover，不得从 V27 本地缓存重建 token。
- `allow_dispatch=False` 禁止一切 fresh/recovered 外部派发，但允许不涉及外部 IO 的维护与恢复。
- 同 scope 串行；不同 scope 的并发上限沿用现有配置，不在本阶段扩大。

### 4.4 SettlementPort

本阶段不新增独立 RPC，而是 DriverPort `complete` 的封闭子合同：

```text
settle(original_identity, current_fence, outcome_digest, receipt)
reconcile_original(original_identity, evidence)
```

- `original_identity` 至少含 scope/run/effect/kind/driver_epoch/task_id；当前 fence 单独传入，不得覆盖原身份。
- replay 使用相同身份与 digest，返回原 receipt；同键异内容 conflict；旧 owner/fence stale；无法判定 unknown。
- late evidence 只追加/关联原 effect，不得把旧 attempt 结果改写成 successor 的结果。
- outcome digest 与 canonical payload 是幂等依据；provider 原文只进 journal，不进入公共回执。
- 所有落账经 `v24.advance`；V27 SettlementClient 无写权限，只转发并展示结果。

## 5. session 持久绑定

### 5.1 所有权与不变量

V24 新增最小 `session_bindings` 账本（具体表/迁移由 Deep Plan 定）：

| 字段 | 含义 |
|---|---|
| `principal_id, session_id` | 主键/授权边界 |
| `current_run_id` | 当前权威 run |
| `binding_generation` | 每次 successor 切换单调递增 |
| `last_command_id` | 最后成功切换绑定的命令身份 |
| `created_at, updated_at` | 审计与排序 |

不变量：

1. 一个 session 同时只有一个 current run；spawn 子 run 不自动成为 session current run。
2. binding 切换与 run 创建/命令回执同事务。
3. V27 projection 丢失可重建；projection 与 binding 不一致时以 V24 为准。
4. 不新增可写 `session_status`，不复制 run 状态到 session 表。
5. legacy session 数据只导入一次并记录 provenance；损坏/歧义 fail-closed，不猜测 current run。

### 5.2 模式变更门槛

当前 SQL 被 dp4/dp5/dp6 byte-lock，且 `v24/load.py` 注册顺序固定。新增绑定表/函数属于显式 frozen-baseline 变更，必须：先保存旧哈希与 golden；在独立里程碑更新迁移、`SQL_LOAD_ORDER`、schema 指纹和 byte-lock；重跑全部受影响 gate。不得把 schema 变更藏进“接口重构”提交。

## 6. 执行与恢复协议

### 6.1 单轮

1. V27 Worker 捕获 StartStopFence，调用 DriverPort `step`。
2. V24 prepare 完成 claim，返回 captured dispatch 与 token。
3. V27 通过 ProviderGateway 执行；结果必须带 `responded / known_not_sent / send_uncertain`。
4. V27 调用 `complete`；V24 先校验 original identity/current fence，再 journal/settle。
5. V27 通过 QueryPort 获取权威状态，TerminalCommitBarrier 在 drain 与重验后发布终态。

### 6.2 崩溃矩阵

| 崩溃点 | 恢复动作 | 禁止 |
|---|---|---|
| prepare 前 | 无副作用，可重新 step | 伪造 attempt |
| claim 后、dispatch 前 | journal debt 枚举并恢复原 effect | 新 key 重发 |
| dispatch 后、finish 前 | 原身份对账；unknown 保持未知 | 把异常当未发送 |
| settle 后、终态发布前 | QueryPort 重读权威终态，补发 projection | 本地状态覆盖账本 |
| cleanup 部分完成 | 保留 debt，幂等重试 cleanup | 宣称 run 终态即清理完成 |

### 6.3 wait 竞态闭合

V27 wait 必须先确认/建立 V24 registration 与 cursor，再登记通知，返回前重新调用 `wait_check`。若 `registration_stale`，重建注册并从权威 snapshot 重定 cursor；run 变化优先于事件。通知仅唤醒；等待期间不持有写事务、不进行 provider IO。每次权威检查都重新校验 epoch/registration。

## 7. 修改里程碑与验收

| 阶段 | 修改范围 | 硬门槛 |
|---|---|---|
| M0 基线冻结 | 六动词 golden、SQL/host 哈希、现有 gates | 全绿；不得改 expected 造绿 |
| M1 端口提取（run 级） | CommandPort 仅四写 run 级 RPC；QueryPort 封闭读；Driver executor 注入；分页/债务 fixtures。session-aware 命令与 resolve_session 推迟到 M2 | 旧六入口行为等价；纯读零写；双 owner 拒绝 |
| M2 持久绑定 | session_bindings 迁移、session-aware CommandPort 扩展、原子 start/终态 steer、legacy 导入 | 并发首次 start 与并发 successor 各只产生一个 current run/成功 successor；同键 replay/conflict；崩溃回滚无孤立 run |
| M3 协调迁出 | SessionService/AgentRuntime 产品职责迁往 V27，V24 留 adapter | UI/CLI 同一 API；冷恢复；waiting respond；terminal drain |
| M4 收窄收口 | journal 最小投影、compatibility 标记、文档/矩阵/台账 | 无第二权威、无影子派发；全部相关 gate 实跑 |

每个阶段独立提交并按 AGENTS.md 推送，除非用户另明确指示本地分支例外。每阶段必须更新计划、README、覆盖矩阵、偏差台账；测试失败即停止，不进入提交。

## 8. 风险与回滚

- **最大风险是 schema byte-lock 与旧 UI 语义耦合**：用 M0/M1 先行隔离，M2 单独验收。
- **绑定迁移损坏**：导入前备份；fail-closed；回滚代码必须同时恢复兼容 schema/数据版本，不得让新代码读旧库。
- **driver 交接双 owner**：旧 owner 停止新派发→盘点在途/unknown→持久 fence 交接→新 owner recover；任一步无法证明唯一性即不交接。
- **V27 projection 漂移**：投影永远可丢弃重建，不得用于命令准入。

## 9. 完成定义

V24 修改完成当且仅当：四组窄合同可独立测试；持久绑定原子正确；旧六动词 golden 全绿；DriverPort 可注入 executor 且崩溃恢复不重复副作用；SessionService/AgentRuntime 不再拥有产品控制权威；所有里程碑测试、收尾工件、逐路径提交与推送均完成。
