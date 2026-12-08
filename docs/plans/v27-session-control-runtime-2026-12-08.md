# V27 Session Control Runtime 实施计划（N0-N4）

- 日期：2026-12-08
- 状态：implementation plan，尚未授权开始改代码
- 输出范围：只覆盖 **V27 Session Control Runtime 新建**；不覆盖 v26/W9，不实施 V24 Kernel Boundary Refactor
- 权威输入：`docs/designs/v27-session-control-runtime-2026-12-08.md`、`docs/designs/v24-kernel-boundary-refactor-2026-12-08.md`、`docs/plans/v24-kernel-boundary-refactor-2026-12-08.md`、`docs/investigations/v24-v27-boundary-code-audit-2026-12-08.md`、`AGENTS.md`

## 0. 计划边界与关键裁量

### 0.1 范围

V27 是新的公共控制面与瞬态执行协调层：UI、CLI、MCP、SDK 共用 `start/poll/wait/cancel/steer/respond` 六动词；V27 RuntimeWorker 协调 attempt、Stop fence、delivery、terminal drain、teardown、cold recovery 与 provider/executor gateway。所有命令合法性、幂等、CAS、持久 binding、run/effect 账本、journal 与结算仍归 V24。

目标链路：

```text
Client → V27 SessionAPI → V24 CommandPort / QueryPort
V27 RuntimeWorker → V24 DriverPort → Provider/ExecutorGateway
```

本计划只规划 `v27/` 及必要的窄集成点。V24 M0-M4 的 SQL、kernel ports、migration、legacy import 由 `docs/plans/v24-kernel-boundary-refactor-2026-12-08.md` 独立实施；本计划不替它实现，也不把 V24 工作重新排期为 V27 任务。

### 0.2 不可违反的权威边界

1. V27 MUST NOT 直连 HostDB、持有 psycopg connection/cursor、拼 SQL、直写 V24 表或 journal。
2. V27 MUST NOT 实现第二套幂等、run 状态转移、session→run persistent binding、receipt ledger 或 settlement ledger。
3. V27 projection/cache/wait loop 永远不是权威终态；权威状态只能来自 V24 QueryPort。
4. 外部 IO 不进入数据库事务；provider/tool socket 只能在 V24 DriverPort prepare/claim 之后、complete/settle 之前由注入 executor/gateway 执行。
5. 异常、超时、连接断开不能证明未发送；`send_uncertain` 不自动重发。
6. 同 scope 同时间只有一个经 fence 验证的 driver owner；migration 期不双写、不影子派发。
7. 所有 gate 是仓库根独立脚本 `uv run python ...`，不是 pytest；不使用真实 provider 网络。

### 0.3 对设计的必要澄清

这些是实现前必须冻结的 plan-level correction；实施时写入 `docs/reviews/v27-deviation-ledger-2026-12-08.md`：

1. **session-aware 写命令使用 composite fence。** V24 M2 计划已证明仅有 `expected_generation` 不足：successor run 的 generation 会重置。因此 V27 公共 `cancel/steer/respond` 必须携带 `(expected_run_id, expected_generation)`；`binding_generation` 只用于游标/审计，不替代 run identity。
2. **`session_steer` 内部必须携带 successor candidates。** V24 `start` 要求 object 形状的 `input/budget`。V27 调用 V24 `session_steer` 前必须确定 `successor_input/successor_budget`，即使当前 run 仍处于 active 分支；二者进入同一 canonical payload，保证 active/terminal 竞态下同 key replay 稳定。
3. **core public steer 必须显式携带 successor candidates。** `successor_input/successor_budget` 是 `steer` 的必填 canonical 字段；active 分支不使用它们，但它们仍进入 canonical payload。UI/CLI 或 SDK convenience adapter 可以在调用 core API 前用 deterministic policy 构造这两个字段，构造失败则本地返回 `successor_template_required`；core API 不接受隐式模板、不读取 composition 可变默认值，从而保证 response loss/cold reattach 后同 key 同 payload 仍可 exact replay。
4. **session id deterministic 派生，且不依赖 V27 事先知道 SQL principal UUID。** `session_id = uuid5(NAMESPACE_URL, "pg-agent/v27/session/client/" + client_session_key)`，其中 `client_session_key` 按 transport 收到的 exact Unicode string 参与 UUIDv5 UTF-8 编码，不做 Unicode normalization。session identity 的授权边界仍是 V24 `(principal_id, session_id)`；不同 principal 使用同一 client key 时只会在各自 principal partition 下解析，互不泄露。相同 request key/payload 由 V24 `session_commands` exact replay，异 payload 由 V24 conflict。V27 不另存 client key 权威表。
5. **read response 不扩展 disposition 闭集。** 设计冻结 `committed/replay/conflict/stale/invalid/unknown`。`poll/wait` 成功形成权威读信封时使用 `committed`（表示本次读 envelope 完成，不表示写入）；run/binding/epoch/incarnation/window 不匹配使用 `stale`，具体原因只在 `error.code` 中为 `redirected/cursor_stale/cursor_expired`。`redirected` 不是 disposition。
6. **第一阶段 projection store 仅内存、可丢弃。** N0-N4 不实现本地持久 projection 文件。重启后通过 V24 binding/query/journal debt 重建；若 UI 需要长历史页，只能重新按 QueryPort 可读窗口构建，不能伪造已不可读历史。
7. **cold recovery 是 lazy reattach，不做全 session 扫描。** V24 M2 没有 session binding 枚举公共合同；V27 启动后不伪造 active worker。客户端再次 `poll/wait/write` 或 composition root 明确 reattach 时，V27 用 `resolve_session` + DriverPort recovery 重建。若未来要求自主扫描所有 session，必须先扩展 V24 QueryPort 并重新评审。
8. **endpoint/catalog 是 transient config，不是权威。** 冷恢复缺失时，读路径仍可工作；任何需要外部 dispatch 的操作必须标记 `config_unknown`/recovery debt 并等待 composition root 重新供给，不得用旧猜测 catalog 派发。core `steer` 不依赖 transient successor template。
9. **N4 的 V25/V26 adapter 是 conformance adapter + fixture，不是生产接入承诺。** V26 当前 integration evidence 明确 offline/spike 性质；V25 也不是 session daemon。N4 只验证翻译合同、identity/fence/unknown 矩阵与 negative fixtures；生产物理绑定另立计划。
10. **V24 文件 ownership 串行化。** `v24/host/db.py` 与 kernel ports 由 V24 M1/M2 独占修改；V27 N1 只消费，缺能力即 blocked。`v24/ui/control.py` 的底层 RPC 收窄也先归 V24 M1；V27 N2 只能在 M2 后、V24 M3 前做 narrow product composition/cutover 编辑。`v24/session/service.py/driver.py/store.py` 的 compatibility/read-only freeze 归 V24 M3，V27 N2 不编辑。两条里程碑线不得在同一文件上并行未提交修改。
11. **endpoint/catalog 是 scope resolution 输入，不直接进入 V24 session command canonical payload。** V27 composition 的 `ScopeResolver` 必须把 `(principal, endpoint, catalog)` deterministic 解析为已 provisioning 的 `(scope_id, owner_fiber_id, catalog_digest)`；V24 canonical payload 只含解析后的 scope/owner/input/budget。不同 endpoint alias 若解析到同一 scope/owner/input/budget，exact replay 是语义等价；若解析结果不同，canonical payload 不同从而产生 conflict。N1 fixture 必须预先 provisioning scope/owner，不要求 V27 创建 scope；N2 才能使用 UI composition 的窄 provisioning seam。若该 seam 不存在，N2 blocked，不得让 V27 直接调用 scope/install/fiber SQL。

## 1. 当前事实基线

### 1.1 V24 已存在并可复用的接缝

- `v24/session/models.py:56-77` 已有 `DriverBackend`：`recover/step/complete/observe/journal_debt_scopes/rehydrate/close`；`StepResult.dispatch` 是同进程 closure，不是可序列化协议；`pending_work/recovery_has_more=None` 表示未知且不得清债。
- `v24/session/models.py:37-53` 与 `v24/host/worker.py:88-105` 已有三态 `DispatchOutcome`：`responded/known-not-sent/send-uncertain`。
- `v24/host/worker.py:737-838` 已有 prepare/execute/finish：prepare 做 reconcile/resume/recover/discover/claim；execute 只执行 captured dispatch；finish settle/journal cleanup。`execute_dispatch` 不访问 DB/journal/registry。
- `v24/host/db.py` 使用 control/service 两连接、读白名单、每次 RPC commit/rollback 与 IDLE 检查；但 `_ALLOWED_SQL_FUNCTIONS` 目前未 enforcement，且 `v24/ui/control.py` 仍有 `_rpc` 直调 SQL。V24 M1 负责收窄，本计划只消费收窄后的 ports。
- 当前 V24 model adapter 只有 `preflight/configured/lease_ms/build/send/interpret`；没有 `interrupt/cleanup/status/reconcile/subscribe`。V27 adapter capability 不得虚报。

### 1.2 V24 里程碑依赖

| V27 需求 | V24 能力 | 硬依赖 |
|---|---|---|
| run-level command/query/driver adapter | M1：`submit_start/cancel/steer/respond`、封闭 QueryPort、Driver executor 注入 | N1 编码可开始 |
| pre-provisioned scope/owner resolution | M1/M2 或 composition seam：窄 ScopeResolver/provisioning surface；N1 fixture 可预先 provisioning | N1 hard gate/N2 cutover |
| public session-aware commands | M2：`session_start/cancel/steer/respond`、原子 terminal successor、`session_bindings/session_commands` | N1 hard gate |
| resolve session / composite fence replay | M2：`resolve_session(principal, session_id)`、expected run+generation CAS | N1 hard gate |
| recoverable effects/debt | M1 bounded surface；M2 cursor-shaped pagination | N1/N3 recovery gate |
| UI/CLI cutover joint gate | V24 M3 等待 V27 N2 存在 | N2 完成后才能解锁 V24 M3 |

因此：N0 完全独立；N1 可以在 V24 M1 后实现 adapter/runtime 代码，但 **N1 不得在 V24 M2 前宣称完成**；N2 是 V24 M3 的 joint-gate 前置，不是 V24 M3 的实现内容。

### 1.3 数据所有权

| 数据 | 唯一权威 | V27 可持有 |
|---|---|---|
| session→current run、binding generation、session command receipt | V24 SQL | 可丢弃投影 |
| run/effect/request/event/fence/outcome/recovery evidence | V24 SQL/journal | 引用、digest、最小字段 |
| provider raw response/transcript | V24 HostJournal | 默认不持久化；只允许 digest/reference |
| draft、routing、local queue、liveness、publication/teardown pending | V27 | 内存态/可重建 transient state |
| UI projection/event page | V27 projection | 可重建；不得决定命令合法性 |
| endpoint/catalog/successor template | composition/V27 transient config | 缺失时阻塞外部 dispatch，不猜测 |

## 2. 公共 API 合同

### 2.1 共同规则

- 所有写命令必须携带 `request_key`；长度、字符与 canonical object 规则以 V24 SQL 为准，V27 先做 transport shape validation。
- canonical JSON：UTF-8、对象 key 排序、无 insignificant whitespace；V27 可计算 digest 用于日志/对账，但持久 replay/conflict 只以 V24 receipt 为准。
- 同 key 同 canonical payload：返回原 receipt；同 key 异 payload：`conflict`；调用结果 unknown：保留原 key 对账，禁止客户端/SDK 自动生成新 key。
- `principal` 是已验证身份上下文；SQL 仍从 `session_user` 重推，调用方不能自提权。
- error envelope：`error.code` 稳定闭集 + `retryable: bool`；不得包含 prompt/content/reasoning/key/Authorization/DSN。

### 2.2 六动词输入与行为

| API | 输入 | 行为 |
|---|---|---|
| `start` | `principal, client_session_key, input, budget, request_key, endpoint?, catalog?` | deterministic 派生 session id；调用 V24 `session_start`；重复 client key 解析到同一 session partition，同 request key/payload exact replay |
| `poll` | `session_id, cursor?` | resolve binding；返回 V24 权威 snapshot、固定有界事件窗口（初版 cap 64）、下一 cursor；不消费 wake |
| `wait` | `session_id, cursor, timeout_ms` | registration/cursor → 订阅 → `wait_check` → 返回前权威重读；通知只唤醒，超时不是失败 |
| `cancel` | `session_id, expected_run_id, expected_generation, request_key` | 调用 V24 `session_cancel`；受理不等于 provider 已停止 |
| `steer` | `session_id, instruction, expected_run_id, expected_generation, successor_input, successor_budget, request_key` | active run 由 V24 run steer；terminal run 由 V24 同事务创建 successor、递增 binding generation、切换 current run |
| `respond` | `session_id, interaction_id, response, expected_run_id, expected_generation, request_key` | 精确匹配 waiting interaction；不得伪造模型响应；waiting 普通问题优先于 steer |

`cancel/steer/respond` 的 `(expected_run_id, expected_generation)` 都是必填；core `steer` 的 `successor_input/successor_budget` 也都是必填。V24 内部先验证 binding current run，再执行 run generation CAS；V27 不用本地 projection 替代。UI/CLI adapter 可以在调用 core API 前从会话配置 deterministic 构造 successor candidates，但传给 core 后它们就是 canonical request 的一部分。

`client_session_key` 是 session identity 输入，不是独立于 request key 的第二张幂等账本。同一 principal 下相同 client key 必解析到同一 deterministic session id：相同 request key 且 canonical payload 相同走 V24 exact replay；request key 或 input/budget/endpoint/catalog 任一不同且 binding 已存在时，返回 `conflict + session_exists`，不得创建第二个 session/current run，也不得把旧 session 当作新 start 成功。

### 2.3 响应信封

```text
{
  v, ok, disposition, session_id, run_id, binding_generation,
  snapshot?, cursor?, wake?, delivery?, error?
}
```

- `disposition ∈ committed | replay | conflict | stale | invalid | unknown`。
- 写命令：`committed` 表示 V24 durable receipt 已形成；`replay` 表示 exact replay；`conflict` 表示同 key 异 payload；`stale` 表示 composite fence/run generation 不匹配；`invalid` 表示本地或 SQL shape/authorization validation 失败且无 durable command receipt；`unknown` 表示提交结果不可判定。
- 读命令：成功权威读信封用 `committed`；cursor/binding/run/epoch 不匹配用 `stale` + 精确 error code；读结果不可判定用 `unknown`。
- `delivery ∈ accepted | not_dispatched | delivery_uncertain`，只描述命令到 runtime/executor 的交付证据，与 V24 command receipt 是否 committed 严格分离。
- `wake` 仅出现在 `wait` 或明确要求 wake 的 read response 中，形状为 `{ready: boolean, reason: terminal|interaction|epoch|event|none}`；优先级沿用 V24 `wait_check`：terminal > interaction > epoch > event > none。timeout 时 `ready=false, reason=none`，不新增 `timeout` reason。
- `snapshot` 是 V24 run projection 的最小公共投影；不加入 V27 猜测状态。

稳定 error code 至少包括：`invalid_args, request_conflict, session_exists, not_found_or_denied, stale_generation, already_terminal, interaction_pending, interaction_mismatch, blocked_unknown, session_busy, setup_incomplete, successor_template_required, redirected, cursor_stale, cursor_expired, registration_stale, config_unknown, provider_unavailable, teardown_uncertain, unknown`。

### 2.4 公共 cursor

```text
cursor = {
  v,
  session_id, run_id, binding_generation,
  registration_generation, epoch_no,
  after_event_seq, after_revision,
  incarnation_id
}
```

字段来源：

- `session_id/run_id/binding_generation`：V24 `resolve_session`；
- `registration_generation/epoch_no/after_event_seq/after_revision`：QueryPort `poll/wait_check` 返回值；
- `incarnation_id`：V27 process 启动时生成，仅用于拒绝旧 endpoint/旧 waiter，不是持久权威。

规则：

1. `after_revision` 与 `after_event_seq` 是不同证据，不互相替代。
2. 通知不是游标；只有 V24 `poll/wait_check` 的返回能推进 cursor。
3. run/binding 改变：返回 `stale + redirected`，附新 run 的权威 snapshot/cursor；事件窗口只含新 run，不跨 run 拼接 offset。
4. epoch/registration/incarnation 不匹配：返回 `stale + cursor_stale`。V24 没有独立 server-side registration 创建端口；`registration_generation` 是 run projection 的当前证据。所谓重建注册只是 V27 丢弃旧 cursor、用当前 projection 重定 registration/epoch，不是调用隐藏写口。
5. 当前 V24 events 是 append-only 且按 `(entity_type,entity_id,seq)` 可读，M1/M2 没有权威事件保留期；因此 N1 不得人为制造 `cursor_expired`。只有未来 QueryPort/projection 显式返回 `window_start` 且请求的 `after_event_seq` 早于它时，才返回 `stale + cursor_expired`、当前 snapshot 与 `window_start`；不得伪造缺失历史。
6. wait timeout：`ok=true, disposition=committed, wake={ready:false,reason:none}`，附当前权威 snapshot 与新 cursor；不是 terminal/failure。
7. V27 projection 压缩只能影响本地 UI 页，不改变 V24 events，也不使权威事件重新可读。

### 2.5 poll/wait 读取算法

先定义内部 helper `read_window(run_id, after_event_seq)`，它不消费 wake、不写状态：

1. 调 `QueryPort.poll(run_id, 0)` 只取当前 run projection 中的 `registration_generation/epoch_no/revision`；**丢弃 poll 的 events 字段**，因为冻结的 V24 `poll` events 恒为最早 64 条，不能伪装成 cursor 分页。
2. 用 projection 当前值调 `QueryPort.wait_check(run_id, registration_generation, epoch_no, after_event_seq)`；若因并发 epoch/registration 变化得到 `registration_stale`，重新执行步骤 1，最多重试一次，仍 stale 则返回 `cursor_stale`。
3. 公共 snapshot 使用 `wait_check` 返回的 run projection；公共事件窗口使用 `wait_check` 返回的 `seq > after_event_seq` 的有界 suffix。下一 cursor 的 `after_revision` 取该 projection 的 `revision`；若窗口非空，`after_event_seq` 推进到最后一条事件的 seq，否则保持输入值。

`poll`：

1. `resolve_session(principal, session_id)`；非 owner/missing 统一 `not_found_or_denied`。
2. 若 cursor 存在且 `run_id/binding_generation` 不等于当前 binding：对新 current run 调 `read_window(run_id, 0)`，返回 `stale + redirected`、新 snapshot、新 cursor；事件窗口只含新 run。
3. 若 cursor 的 registration/epoch/incarnation 与当前证据不匹配，调用 `read_window(run_id, 0)` 构造当前 snapshot/首轮事件窗口和带当前 incarnation 的新 cursor，但返回 `stale + cursor_stale`，不得假装旧 cursor 被接受。
4. 否则调用 `read_window(run_id, cursor.after_event_seq or 0)`；`after_revision` 用 cursor 值或 0 只用于计算 changed，不把 `poll.events` 当成分页证据。
5. 返回前再次 `resolve_session`；若 binding/run 在两次读之间改变，丢弃已组装窗口，按步骤 2 返回最新 `redirected`，不得跨 run/epoch 拼接。

`wait`：

1. 验证并规范化 cursor；incarnation 不匹配立即 `cursor_stale`。
2. `resolve_session` 并用 cursor 的 registration/epoch 执行首次 `wait_check`。若 `registration_stale`，用当前 projection 重定 registration/epoch 后重试一次；重试仍失败则返回 `cursor_stale`。
3. 若首次检查 wake 非 none，权威重读 binding 后返回。
4. 登记本 incarnation 的 in-memory subscriber；subscriber 只是 wakeup，不携带权威结论。
5. 订阅后立即再次 `wait_check`，闭合检查—订阅竞态；timeout 前被通知唤醒时也再次执行 `wait_check`。每次返回前重新校验 binding/run/epoch/registration。
6. timeout 或唤醒都必须返回最新权威 snapshot/cursor 或精确 stale/error；等待期间不持有 DB transaction，不执行 provider IO。

## 3. Runtime Coordinator 合同

### 3.1 调用顺序

```text
SessionAPI
  → InputRouter + DeliveryCoordinator（本地 admission 与交付解释）
  → V24 CommandPort（唯一持久裁决）
  → AttemptLifecycleTracker + StartStopFence
  → RuntimeWorker
      → V24 DriverPort.step（prepare/claim，得到 captured dispatch/token）
      → ProviderGateway.execute/send（外部 IO，使用原 dispatch identity）
      → V24 DriverPort.complete（settle/journal cleanup）
  → V24 QueryPort（权威重读）
  → TerminalCommitBarrier
  → EventPublisher / Teardown / RecoverySanitizer
```

InputRouter 可以用权威 snapshot 做早期 refusal（例如 waiting interaction 未 respond、blocked_unknown），但 early refusal 不是权威状态转移；并发竞态下仍以 V24 receipt 为准。

#### SessionIncarnationIndex

- 每个 V27 process 启动生成一个 `incarnation_id`，并为 `(endpoint, session_id, run_id, binding_generation)` 登记当前 owner/view。
- endpoint、waiter、worker callback 必须携带 incarnation；stale endpoint 一律拒绝，重启后重新登记，不复用旧 owner。
- incarnation 只防 stale in-process control，不是持久 fence；持久 owner/fence 仍由 V24 driver token/epoch 裁决。

#### InputRouter

InputRouter 是纯路由/admission 模块，输入为权威 snapshot + normalized request + local policy，输出闭集为 `start/follow_up/steer/waiting_respond/refuse`。它不得直接写 V24、不得用本地 projection 做决定。至少冻结：waiting 普通输入必须走 `respond`；`blocked_unknown` 拒绝新 steer；terminal 不直接 start successor，而是构造完整 `steer` canonical request 后交 V24 atomic `session_steer`；路由结果只作早期 refusal，最终合法性仍由 V24 receipt 决定。

### 3.2 AttemptLifecycleTracker

V27 attempt 是 transient coordination view，不是第二账本。`attempt_id` deterministic 派生自原 dispatch identity：`sha256(canonical(scope_id, run_id, effect_id, task_id, driver_epoch, kind))`。adapter 不得重新选择 attempt 或改写身份。

阶段闭集：

| stage | 进入条件 | 允许动作 |
|---|---|---|
| `none` | 无 captured dispatch | DriverPort.step |
| `prepared` | step 返回 dispatch/token | capture fence，准备外部 IO |
| `dispatching` | gateway send 已调用且未返回 | 不并发第二个 send |
| `responded` | gateway 返回可解释结果 | 调 DriverPort.complete |
| `known_not_sent` | adapter 有明确未发送证据 | 调 complete；只允许策略性恢复/重试原 effect |
| `send_uncertain` | 超时/异常/结果不明 | 调 complete 为 unknown，启动 status/reconcile |
| `settle_pending` | complete 结果未知或 response lost | 用原 identity/digest 对账，不换新 key |
| `settled` | V24 complete receipt committed/replay | authority re-read |
| `stale` | token/owner/fence 不匹配 | 停止推进，交 recovery |
| `debt` | cleanup/reconcile pending/unknown | 保留债务，幂等重试 |
| `blocked_unknown` | adapter 无法对账或 bounded policy 耗尽 | 升级/人工恢复，不自动重发 |

liveness sequence 单调递增；乱序、旧 sequence、时钟回拨造成的伪活跃必须拒绝。

### 3.3 StartStopFence

- deferred producer 创建任务前捕获 fence；fence 至少含 `session_id/run_id/binding_generation/expected_generation/driver_epoch/incarnation_id/local_fence_seq`。
- `local_fence_seq` 由 V27 单 scope 串行协调器单调分配，只作 transient ordering；持久 fence 仍是 V24 token/driver epoch。
- follow-up/steer 不刷新旧 fence；stop/cancel 或 successor binding 切换后，旧 producer/token 一律 stale。
- RuntimeWorker 在每次 `step/complete` 前同时检查本地 fence 与 V24 token identity；任一不匹配即停止推进，不得重写原 identity。

### 3.4 DeliveryCoordinator

| delivery | 含义 | 允许恢复 |
|---|---|---|
| `not_dispatched` | command receipt committed，但未 captured dispatch 或 gateway 明确未调用 | 可从原 effect/identity 继续；不得新建 effect |
| `accepted` | command 已被 runtime worker 接收并形成 captured dispatch handoff | 等待 provider/executor 结果；不代表 provider 已停止或完成 |
| `delivery_uncertain` | handoff/send/ack 结果不明 | 原 identity 对账；禁止自动重发副作用 |

enqueue reject 不等于 provider `known_not_sent`；provider accepted 不等于 command committed；cancel accepted 不等于进程/model 已停止。

### 3.5 TerminalCommitBarrier

固定顺序：`drain → recheck → stage → publish → teardown → successor`。

1. **drain**：证明无 active/in-flight dispatch；允许 residual cleanup debt 存在，但必须记录，不得清债。
2. **recheck**：QueryPort 权威 snapshot 仍为 terminal，run/generation/binding 未改变。
3. **stage**：组装最小 terminal projection/event delta。
4. **publish**：EventPublisher 单写者发布；失败不撤销 V24 已提交终态，重放同一 delta。
5. **teardown**：本地 owner/subscription/provider handle 幂等清理，exactly-once 标记只作 transient dedupe；结果 uncertain 时返回 `teardown_uncertain` 并阻塞 successor。
6. **successor**：只有前五步完成或证明安全跳过（无本地资源）后，才允许 terminal steer 调用 V24 atomic successor。

V24 只保证 terminal run/generation/successor start/binding switch 原子性；客户端是否已读、事件是否发布、teardown 是否完成不是 V24 SQL 谓词。

### 3.6 RecoverySanitizer 与 debt

- cold start 不伪造 active；先 `resolve_session`/DriverPort recover，再决定是否需要 reattach。
- `pending_work=None` 或 `recovery_has_more=None` 一律 unknown，保留 debt；只有显式 `False` 才能视为空。
- claim 后未 dispatch：恢复原 effect，不用新 request key。
- settle committed 但 response lost：用原 identity/digest exact replay 对账。
- cleanup pending/unknown：run terminal 也不能清除 residual debt。
- journal corrupt/partial append：fail closed；不得 silent reset。

## 4. Provider / Executor Gateway 合同

### 4.1 端口形状

```text
capabilities() -> {model, tool, process, wasm, interrupt, cleanup, subscribe, status, reconcile}
start(owner, fence, catalog) -> provider_owner
send(owner, dispatch) -> ExecutionResult
interrupt(owner, request_key) -> InterruptReceipt
cleanup(owner) -> CleanupReceipt
subscribe(owner) -> ordered provider events
status(owner, dispatch_identity) -> found | known_not_sent | pending | unknown
reconcile(owner, dispatch_identity, late_evidence) -> ExecutionResult
close(owner)
```

`dispatch` 必须携带 `attempt_id/run_id/scope_id/effect_id/driver_epoch/task_id/kind/canonical_payload_digest`；adapter 不得重新选择 attempt、effect、run 或改写 payload。

```text
ExecutionResult:
  disposition = responded | known_not_sent | send_uncertain
  value/digest?, events?, wall_ms?
  cleanup = complete | pending | unknown
  residual_debt?
```

- `responded` 只表示获得可解释结果，不等于 run terminal。
- `known_not_sent` 必须有明确 adapter evidence；普通异常/超时默认 `send_uncertain`。
- `interrupt accepted` 只表示受理，不证明 provider 已停止。
- cleanup pending/unknown 必须进入 residual debt。

### 4.2 `send_uncertain` 对账协议

1. RuntimeWorker 立即用原 identity 调用 DriverPort.complete，把 outcome 记为 `send_uncertain`/unknown；不得等待无限期对账才 settle unknown。
2. 记录 transient reconcile debt：原 dispatch identity、outcome digest、fence、首次 uncertain 时间、已查询次数。
3. 用同一 identity 调 gateway `status`：
   - `found`：把 late evidence 与原 identity 一起交 V24 `complete/reconcile_original`；只有 V24 committed/replay 后才清除 debt；
   - `known_not_sent`：交 V24 reconcile 原 effect；不得自动新建 effect或新 key；是否策略性重试由恢复策略/用户命令决定；
   - `pending/unknown`：保留 debt，按注入 clock 的 bounded backoff 查询；默认 policy 为 8 次、初始 100ms、指数 cap 5s，测试必须用 fake clock；
   - adapter 宣告无法对账：进入 `blocked_unknown` 升级路径，不无限自旋。
4. `reconcile_original` 只追加/关联原 effect late evidence；不得把旧 attempt 结果改写为 successor attempt。
5. 对账过程中若 owner/fence stale：停止推进，保留原 identity 和 debt，交恢复/交接协议。
6. 任何阶段 response lost：用原 identity/digest 查询或 replay，不生成新 request key。

### 4.3 adapter 能力底线

| adapter | 阶段 | 能力事实 | 禁止虚报 |
|---|---|---|---|
| `fake` | N0/N1 | 完整可编程 status/reconcile/interrupt/cleanup | 不访问网络/DB |
| `v24_model` | N2 | model send；可对 preflight/rejected 判 known_not_sent；无可靠 interrupt/status/reconcile/subscribe | uncertain 后不得声称可 reconcile；capability 必须标 false/unknown-only |
| `v25_executor` | N4 | 只翻译 v25 boundary/executor/owner 概念；用 fixture 验证 | 不声称 session daemon/跨进程 driver 已完成 |
| `v26_executor` | N4 | contract/negative fixture only；当前 integration 是 offline/spike 证据 | 不作为生产 receipt writer 或 V26 接入验收 |

## 5. Milestones N0-N4

### N0 — 合同骨架与 golden vectors

**Goal**：冻结六动词 transport-neutral types、cursor、canonicalization、错误/disposition 与 fake port contract；无 SQL、无 UI、无真实 provider。

**Dependencies**：无 V24 里程碑依赖。

**Key files — 新建**：

- `v27/__init__.py`
- `v27/session/__init__.py`
- `v27/session/models.py`
- `v27/session/api.py`
- `v27/session/input_router.py`
- `v27/adapters/__init__.py`
- `v27/adapters/contracts.py`
- `v27/tests/test_contracts.py`
- `v27/tests/vectors/api_cursor_golden.json`
- `v27/README.md`
- `docs/reviews/v27-conformance-matrix-2026-12-08.md`
- `docs/reviews/v27-deviation-ledger-2026-12-08.md`

**Key files — 修改**：无。

**明确排除**：数据库、SQL、HostDB import、真实 provider、UI/CLI 迁移、liveness/compaction/delegation/decision、V25/V26 adapter。

**Done when**：

- immutable value types/deepcopy/frozen closed sets golden 通过；
- deterministic session id、canonical payload、request-key replay/conflict 形状 golden 通过；
- InputRouter 对 start/follow_up/steer/waiting_respond/refuse 的纯函数 golden 通过；
- cursor 字段来源、redirected/cursor_stale/cursor_expired/timeout vectors golden 通过；
- fake Command/Query contract 不泄露 connection/cursor/raw SQL；
- no-network/no-DB guard 实际生效；
- README/matrix/ledger 建立且记录本节 0.3 全部 correction。

**验收命令**：

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
```

**Size**：S/M。**Commit boundary**：只含 N0 列出的 v27 contract/test/docs 文件；不得含 runtime/provider/UI/V24 修改。建议 commit：`v27: add session control contracts`。

### N1 — same-process vertical slice：attempt/fence/delivery/terminal

**Goal**：用 V24 kernel ports + fake executor 打通 `start→poll→wait→steer/respond→cancel→terminal→recover` 纵切；证明 unknown 不重发、terminal barrier 顺序、冷恢复不伪造 active。

**Dependencies**：

- 编码前置：V24 M1 run-level Command/Query/Driver ports 存在；
- hard gate 前置：V24 M2 session-aware commands、binding、outer receipt、composite fence、atomic terminal successor 全绿；
- 若 M2 未完成，N1 保持 blocked，不得用 V27 local fake authority 代替。

**Key files — 新建**：

- `v27/runtime/__init__.py`
- `v27/runtime/incarnation.py`
- `v27/runtime/attempt.py`
- `v27/runtime/start_stop_fence.py`
- `v27/runtime/delivery.py`
- `v27/runtime/terminal_barrier.py`
- `v27/runtime/worker.py`
- `v27/providers/__init__.py`
- `v27/providers/base.py`
- `v27/providers/fake.py`
- `v27/adapters/v24_commands.py`
- `v27/adapters/v24_queries.py`
- `v27/adapters/v24_driver.py`
- `v27/tests/test_vertical_slice.py`
- `v27/tests/vectors/vertical_slice_golden.json`

**Key files — 修改**：

- 无 V24 文件。`v24/host/db.py`、kernel ports 与 session-aware RPC 均由 V24 M1/M2 拥有；若能力缺失，N1 blocked。
- `v27/README.md`、conformance matrix、deviation ledger。

**明确排除**：liveness/recovery publisher/delegation/compaction/decision 完整实现、V25/V26 adapter、跨进程 driver、真实 provider、UI cutover。

N1 DB fixture 复用 V24 M2 验收后的 ephemeral/OID-verified fixture（例如 `v24/s1/setup_db.py` 或其 M2 successor）；V27 不创建、不注册、不复制任何 SQL。fixture 只证明 V27 adapter 能消费真实 V24 ports；V24 schema/catalog/fingerprint 仍由 V24 自己的 gates 负责。测试在调用 V27 `start` 前必须用 V24 fixture 自身的受控路径预先创建 scope/owner fiber，并把该 fixed endpoint/catalog 注入 ScopeResolver；这不是 V27 运行时 provisioning。

**Done when**：

- start/poll/wait/cancel/steer/respond 全链使用 V24 session-aware ports；
- SessionIncarnationIndex 拒绝 stale endpoint/旧 waiter/旧 worker callback；
- active steer 不切换 binding；terminal steer 在 drain/recheck/stage/publish/teardown 后由 V24 原子创建 successor；
- stop/start、follow-up fence、publication retry、teardown once、waiting respond 精确一次 fixtures 通过；
- crash at prepared/started/finished、ACK loss、late result、cold reattach fixtures 通过；
- `send_uncertain` 不自动重发，status/reconcile/blocked_unknown vectors 通过；
- external IO 前 DB connections IDLE；fake executor 无网络。

**验收命令**：

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
```

**Size**：L。**Commit boundary**：只含 N1 runtime/provider fake/V24 narrow adapter seam/test/docs；不得含 V24 SQL/schema/migration、UI cutover、真实 provider adapter。建议 commit：`v27: add same-process runtime slice`。

### N2 — V24 model provider 与 UI/CLI compatibility entry

**Goal**：把 V27 接到现有 V24 model execution 能力，并把既有 UI/CLI 公共入口切到 V27 compatibility facade；为 V24 M3 joint gate 提供消费者证据。

**Dependencies**：N1 hard gate 全绿；V24 M2 全绿。

**Key files — 新建**：

- `v27/providers/v24_model.py`
- `v27/ui_adapter.py`
- `v27/tests/test_v24_model_provider.py`
- `v27/tests/test_ui_adapter.py`
- `v27/tests/vectors/ui_adapter_golden.json`

**Key files — 修改**：

- `v24/ui/session_app.py`、`v24/ui/app.py`、`v24/ui/real.py`：仅把 public control path 切到 V27 facade；不得新增 legacy mutating path。
- `v24/ui/control.py`：仅在 V24 M1 已落地、M3 未开始的串行窗口内完成 product composition seam；V24 DB/journal/worker 仍归 kernel adapter。
- `v27/README.md`、matrix、ledger；`v24/session/service.py/driver.py/store.py` 的 freeze/deprecation 与 V24 侧 joint-gate 文档由 V24 M3 自己更新，V27 N2 不编辑。

**明确排除**：新 provider 网络 gate、真实 provider 作为验收条件、V24 schema 变更、第二公共入口、V25/V26 接入。

**Done when**：

- UI/CLI adapter 对同一六动词行为一致；adapter 不直接访问 SQL/HostDB；
- endpoint/catalog → scope/owner/catalog_digest 的 resolver/provisioning seam 有 deterministic fixtures；缺 catalog 时 `config_unknown`，不猜测、不直调 scope/install/fiber SQL；
- legacy compatibility path 对同一 session 不再形成第二个 mutating authority；
- waiting respond、terminal steer successor、cold start reattach、no-shadow static inventory 通过；
- `v24_model` capability 不虚报 interrupt/reconcile；uncertain 进入 unknown/debt 而非自动重试；
- fake gates 全绿。V27-level real provider smoke 不是 gate；在当前 AGENTS 允许入口未扩展前，不得新增 v27 real-network smoke。

**验收命令**：

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_v24_model_provider.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_ui_adapter.py
```

**Size**：M/L。**Commit boundary**：只含 provider adapter、UI/CLI compatibility cutover、tests/docs；不得夹带 V24 M3 legacy import 实施。建议 commit：`v27: route session control through ui facade`。

### N3 — liveness、recovery、publisher、delegation

**Goal**：完善瞬态运行时安全性：单调 liveness、冷恢复 sanitizer、单写者 event publication、delegation authority。

**Dependencies**：N1 hard gate；N2 可并行准备但 N3 验收必须在 N2 cutover 不回归后进行。

**Key files — 新建**：

- `v27/runtime/liveness.py`
- `v27/runtime/recovery.py`
- `v27/runtime/event_publisher.py`
- `v27/runtime/delegation.py`
- `v27/tests/test_runtime_recovery.py`
- `v27/tests/test_event_publisher.py`
- `v27/tests/test_delegation.py`
- `v27/tests/vectors/recovery_golden.json`

**Key files — 修改**：`v27/runtime/worker.py`、`v27/runtime/terminal_barrier.py` 只接入新模块；`v27/README.md`、matrix、ledger。

**明确排除**：持久 projection 成为权威、恢复权限、自动重放副作用、跨进程 driver、持久 grant ledger。

N3 DelegationAuthority 第一阶段是 **process-local fail-closed authority**：grants/revocations 只存在于当前 incarnation；冷恢复从空 authority 开始，必须由 owner 显式 regrant。这样 revoked grant 不会复活，且不需要虚构 V24 grant QueryPort。若产品要求跨重启持久授权，停止并另立设计，不在 N3 偷偷加表或本地权威文件。

**Done when**：

- sequence 乱序/旧序号/时钟回拨被拒绝；heartbeat 不冒充 progress；
- prepared/started/finished crash、partial append/corrupt tail、ACK loss、late result 冷恢复 vectors 通过；
- publication 单写者、coalesce 不丢权威顺序、写失败重放同 event、重启后可重建；
- revoked grant 不复活，恢复描述不恢复权限，跨 session 拒绝；
- unknown/debt 三态不塌缩为 False。

**验收命令**：

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_v24_model_provider.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_ui_adapter.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_runtime_recovery.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_event_publisher.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_delegation.py
```

**Size**：M。**Commit boundary**：只含 N3 runtime modules/tests/docs。建议 commit：`v27: add runtime recovery and publication guards`。

### N4 — compaction、decision、V25/V26 conformance adapters

**Goal**：增加高级协调模块，并以合同/fixture 深度验证 V25/V26 executor gateway 翻译，不改变公共 API。

**Dependencies**：N3 全绿；公共 API/cursor golden 已冻结。

**Key files — 新建**：

- `v27/runtime/compaction.py`
- `v27/runtime/decision.py`
- `v27/providers/v25_executor.py`
- `v27/providers/v26_executor.py`
- `v27/tests/test_advanced_contracts.py`
- `v27/tests/vectors/provider_gateway_golden.json`

**Key files — 修改**：`v27/providers/base.py` 仅增加必要 capability typing；`v27/README.md`、matrix、ledger。

**明确排除**：生产 V26 wiring、跨进程 DriverPort、替换 V24 内核、自动 compaction 调真实 provider、公共 API 变更。

N4 compaction 的 active-tool 证据只能来自 AttemptLifecycleTracker、DriverPort.observe 与 journal/debt 三态；decision readiness generation 是 V27 composition-local 单调配置 generation，不是 V24 持久权威。两者都不得要求未存在的 V24 grant/tool/readiness 查询端口。

**Done when**：

- active tool 存在时 compaction 不启动；terminal+tool drain+successor arbitration 后有界调度；不 inline 调 provider；
- decision request/cancel/readiness generation fixtures 通过，旧结果不得用于新配置；
- V25/V26 adapter 只做 identity/fence/outcome/cleanup/debt 翻译 conformance；negative vectors 证明 not_sent/unknown 不混、permit 不可恢复重建、receipt 不伪造；
- 公共六动词/cursor golden 不变。

**验收命令**：

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_v24_model_provider.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_ui_adapter.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_runtime_recovery.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_event_publisher.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_delegation.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_advanced_contracts.py
```

**Size**：M。**Commit boundary**：只含 N4 advanced modules/adapter conformance/tests/docs。建议 commit：`v27: add advanced coordination contracts`。

## 6. 测试向量总矩阵

| 类别 | 精确向量 | 阶段 |
|---|---|---|
| 六动词 | start/poll/wait/cancel/steer/respond happy path；waiting respond；active steer；terminal successor | N0/N1 |
| request key | 同 key 同 payload exact replay；同 key 异 payload conflict；response lost 后同 key 对账；禁止新 key | N0/N1 |
| fence | stale generation；stale run id；successor generation reset 后旧 composite fence 不命中；binding mismatch | N0/N1 |
| cursor | run changed redirected；epoch/registration/incarnation stale；N0 fake contract 覆盖 future window_start expired 分支，N1 验证 append-only V24 不人为制造 expired；timeout 非 failure；通知不推进 cursor | N0/N1 |
| 竞态 | stop/start、follow-up 不刷新旧 fence、wait 检查—订阅、终态 steer 并发、publication retry、teardown once | N1 |
| delivery | enqueue reject≠provider not_sent；accepted≠provider stopped；not_dispatched/uncertain 严格分离 | N1 |
| provider unknown | known_not_sent 明确证据；timeout/OSError → send_uncertain；status found/known_not_sent/pending/unknown；adapter 无法对账 → blocked_unknown | N1/N4 |
| crash recovery | prepare 前、claim 后 dispatch 前、dispatch 后 finish 前、settle 后 publish 前、cleanup 部分完成、late result、ACK loss | N1/N3 |
| journal/debt | pending_work=None 保留 debt；recoverable pagination 无重复/漏行；journal corrupt fail closed；run terminal 不清 cleanup debt | N1/N3 |
| publication | 单写者、并发写、coalesce 保序、写失败重放同 event、重启重建 | N3 |
| delegation | revoked grant、衰减 scope、跨 session、恢复不复活权限 | N3 |
| security | secret scan、最小 journal projection、日志不含 prompt/content/reasoning/key、non-owner 不泄露存在性 | N0-N3 |
| no-network | socket/urllib opener tripwire；静态 import scan；fake executor only；无 time.sleep，用 fake clock/lock evidence | 全部 |

每个 gate 的最终行必须是单行 `[passed] ...; cases=N`；`exit 0 + marker` 为通过，`exit 1` 失败。required check 不得输出 `[SKIP]`，不得以 exit 2 表示“跳过但接受”。

## 7. 收尾工件、提交与推送边界

实施每个 milestone 时按 AGENTS.md 顺序执行：测试全绿 → 更新收尾工件 → 按路径 `git add` → commit → push。当前任务只生成计划，不授权实现或提交代码。

1. V27 不新增 SQL；若实施中发现必须新增 SQL，立即停止并回到设计/计划评审，不得把 schema 变更夹带进 V27 milestone。
2. 每个 milestone 更新：`v27/README.md`、`docs/reviews/v27-conformance-matrix-2026-12-08.md`、`docs/reviews/v27-deviation-ledger-2026-12-08.md`。
3. 同一 milestone 的全部 gate 都要实跑，不只跑新增 gate；失败即停止，不进入提交。
4. `git add` 必须按路径逐项添加；不得 `git add -A`/`git add .`；不得提交 `.env`、key、provider transcript 或 evidence 原文。
5. 不得 force-push main；push 分叉时停下来按 AGENTS.md 的安全流程处理。

## 8. 风险、停止条件与回滚

### 8.1 风险

- **V24 M2 未完成导致 N1 无法真实闭环**：接受 blocked，不用 fake authority 冒充完成。
- **successor template/config 冷恢复缺失**：阻塞外部 dispatch，保留 read path 与 recovery debt；不得猜测 catalog。
- **v24 model adapter unknown 无法对账**：这是真实能力边界；必须表现为 blocked_unknown/debt，不得包装成成功。
- **publication/teardown 与 terminal successor 顺序耦合过强**：若长期 `teardown_uncertain`，successor 必须等待恢复裁决，不能绕过。
- **projection 漂移**：projection 永远可丢弃重建；任何命令准入不得读 projection。

### 8.2 停止条件

发现以下任一情况必须停止并回到设计层，不得在实施中抛硬币：

1. 需要 V27 持久保存 client/session binding 才能完成 replay；
2. 需要枚举所有 session 才能满足产品恢复，而 V24 无对应 QueryPort；
3. 需要 SQL 强制 drain cursor 才能满足 terminal successor 安全；
4. 需要跨进程 dispatch token 或真实 provider interrupt/reconcile 能力却被标成 N1/N2 验收；
5. 需要新增 SQL/schema 或修改 V24 verb 语义才能通过 V27 gate。

### 8.3 回滚边界

- N0/N1 未 cutover 前可通过普通 revert 移除 `v27/` 新树与窄 seam；不得碰 V24 unknown/journal debt。
- N2 cutover 后不得通过重新启用 legacy mutating path 回滚同一 session；无法证明一致时保持 read-only/blocked，按 V24 M3 的备份/forward-fix 规则处理。
- unknown、residual debt、late evidence 永远不是“清理绿色”的对象；不得删除 journal、清空 debt 或重写 effect。

## 9. 完成定义

V27 Session Control Runtime 完成当且仅当：

- N0-N4 每个 milestone 的验收命令实际运行且全绿，并分别提交/推送；
- 六动词公共 API 可供 UI/CLI/MCP/SDK 共用，session id、composite fence、request-key replay/conflict/unknown、InputRouter/Incarnation 语义有 golden；
- 所有持久裁决经 V24 CommandPort/QueryPort/DriverPort；V27 无第二权威、无 raw SQL、无双 owner、无影子派发；
- cursor 的 redirected/cursor_stale/cursor_expired/timeout/run-switch 语义可执行验证；
- attempt/fence/delivery/terminal barrier、provider `send_uncertain` status/reconcile、late evidence、cleanup debt、冷恢复均有 executable fixtures；
- V24 model adapter capability 不虚报；N4 V25/V26 仅为 conformance adapter/fixture，未冒充生产接入；
- README、conformance matrix、deviation ledger 记录全部 correction、依赖、gate、commit 与残余限制。
