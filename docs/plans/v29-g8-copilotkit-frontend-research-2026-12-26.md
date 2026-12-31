# V29 G8 CopilotKit 前端与 Provider 配置方案研究

- 日期：2026-12-26
- 状态：历史 research，不是实施计划，不表示任何 G8 gate 已通过。当前首版按 [G8-A / G8-F 交付计划](v29-g8-agent-delivery.md)：CopilotKit 纳入首版，但以只读 cursor bridge + 预置 Cordis 配置实现；本研究的 ProviderProfile/AgentProfile CRUD 和原 §10 序列不作首版派工；真实 DeepSeek Flash adapter 与联验按当前 G8-A 计划。
- 上游权威：
  - `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`
  - `docs/designs/v29-threat-model.md`
  - `docs/designs/v29-authority-matrix.md`
  - `docs/designs/v29-retention-restore.md`
- 目标：在 G8 中增加一个 CopilotKit 前端，让个人用户可以配置 provider、定义/选择 agent，并通过聊天与工具执行界面使用 V29 agent。

---

## 1. 结论

推荐采用：

```text
React / Next.js
  └─ CopilotKitProvider + CopilotChat
       └─ Copilot Runtime（仅作为服务端 BFF / AG-UI 适配层）
            └─ 自定义 V29BridgeAgent / V29AgentRunner
                 └─ V29 Control API（Python）
                      └─ SessionAPI / Cordis Command Port / Operator API
                           └─ V25OwnerRuntime
                                └─ provider executor / process executor
```

核心原则：

1. **CopilotKit 不拥有 agent loop。** 不使用 `BuiltInAgent` 直接调用模型，否则会绕过 V29 的 Cordis effect、V25 boundary、evidence、debt 和 terminal barrier。
2. **CopilotKit Runtime 只是 AG-UI BFF。** 它负责认证、AG-UI 事件转换、线程连接和 stop 映射，不是第二套 agent 权威。
3. **PostgreSQL 仍是唯一语义权威。** 线程历史、run 状态、cursor、provider 配置、agent 配置和审计均以 V29 权威记录为准；CopilotKit 的内存/SQLite runner 只能作为可丢弃传输缓存。
4. **provider key 永不进入浏览器。** 浏览器只保存 `secret_ref`，真实密钥由服务端 secret broker 在受控 provider executor 内解析。
5. **G8 前端是原 G8 的增量，不替代原 G8。** crash/concurrency/observer/resource/security/restore drill、教程、runbook、独立 final review 仍是 G8 硬门槛。

---

## 2. 为什么这样接 CopilotKit

CopilotKit 当前官方文档提供三种 Relevant 路径：

| 路径 | 是否适合 V29 | 原因 |
|---|---|---|
| `BuiltInAgent` simple/factory mode | **不适合作为主路径** | 它由 CopilotKit 调用模型并管理工具循环，会绕过 V29 单一权威和 V25 执行纪律 |
| 自定义 `AbstractAgent` + Copilot Runtime | **推荐** | 保留 V29 agent loop，只把 V29 事件投影为 AG-UI 事件 |
| `HttpAgent` + `selfManagedAgents` | 技术可行，但非首选 | 当前文档将 production `selfManagedAgents` 归入 Intelligence Enterprise；直接连接时 Runtime auth/middleware 不生效 |

官方资料：

- [Copilot Runtime](https://docs.copilotkit.ai/backend/copilot-runtime)：TypeScript runtime 是唯一可不依赖 Intelligence 使用的 runtime，适合作为开源 BFF。
- [Write your own AG-UI agent](https://docs.copilotkit.ai/backend/custom-ag-ui-agent)：自定义 `AbstractAgent` 接收 `RunAgentInput`，返回 AG-UI 事件流。
- [Use your own LLM backend](https://docs.copilotkit.ai/backend/custom-agent)：factory mode 适合自带 LLM backend，但 V29 应选择更底层的 `AbstractAgent`，而不是让 CopilotKit 接管模型循环。
- [Self-managed agents](https://docs.copilotkit.ai/backend/self-managed-agents)：production 直连需要自行认证授权，且文档标注其属于 Intelligence Enterprise 能力。
- [Runtime HTTP endpoints](https://docs.copilotkit.ai/backend/runtime-endpoints)：Runtime 提供 `/info`、`/agent/:agentId/run`、`/connect`、`/stop/:threadId` 等传输端点。
- [AgentRunner and persistence](https://docs.copilotkit.ai/backend/agent-runner)：默认内存 runner 重启丢失历史；V29 应实现 PG-backed runner 或至少从 PG 重建连接。
- [Authentication](https://docs.copilotkit.ai/auth)：`onRequest` 负责认证，`identifyUser` 负责用户范围；不能只验证 token 而忽略 thread ownership。

---

## 3. 推荐部署形态

### 3.1 单机个人原型

```text
浏览器 http://127.0.0.1:3000
  → Next.js / Copilot Runtime
  → Python V29 Control API（仅回环或 Unix socket）
  → V29 Runtime + V25OwnerRuntime
  → PostgreSQL 18.4 scratch/local
  → provider executor
```

- Next.js 与 Python control service 可以同机不同进程。
- 浏览器不直连 PostgreSQL，不直连 provider，不直连 V29 内部端口。
- 本地默认只绑定 `127.0.0.1`。
- 真实 provider 测试仍是显式操作，不是确定性 gate。

### 3.2 以后远程部署

再增加：

- 反向代理 TLS；
- 会话认证；
- 每个用户的 agent/provider 配置范围；
- provider egress policy；
- 审计与用量视图。

这些不是首版个人原型的阻塞项，但接口从第一天就应按“浏览器不可信”设计。

---

## 4. 前端功能范围

### 4.1 Agent 管理页

每个 agent 配置建议包含：

| 字段 | 说明 |
|---|---|
| `agent_id` / `name` | 稳定 ID 与显示名 |
| `description` | 用途说明 |
| `provider_profile_id` | 引用 provider 配置，不内联 key |
| `model` | 可选覆盖；默认使用 provider profile 的 model |
| `system_prompt_ref` 或受控文本 | 不把 prompt 写入公开日志 |
| `tool_allowlist` | 从已安装、已批准的 Cordis plugin/fiber 中选择 |
| `workspace_id` | 显式工作区，不接受任意路径 |
| `budget` | steps、tool calls、tokens、wall time、bytes |
| `approval_policy` | 哪些工具/动作需要 operator approval |
| `event_policy` | 是否向 UI 展示工具参数、结果摘要、推理摘要 |
| `enabled` | 启用/停用 |
| `config_digest` | canonical 配置摘要，run 创建时冻结 |

UI 能力：

- agent 列表、创建、编辑、复制、启用/停用；
- 选择 provider profile；
- 选择已批准工具；
- 设置预算与审批策略；
- 保存前显示配置 diff 和 digest；
- 启动前显示解析后的有效配置，但不显示 secret。

### 4.2 Provider 管理页

每个 provider profile 建议包含：

| 字段 | 说明 |
|---|---|
| `provider_profile_id` | 稳定 ID |
| `display_name` | 显示名 |
| `protocol` | 首版建议只支持 `openai_chat_completions`；Responses/Anthropic 后续 |
| `base_url` | 服务端校验；禁止 userinfo/query/fragment；默认 HTTPS，loopback HTTP 仅显式开发模式 |
| `model` | 默认模型 |
| `secret_ref` | 指向 secret broker，不存明文 |
| `capabilities` | streaming、tools、json_schema、reasoning summary 等 |
| `limits` | timeout、max input/output bytes、max output tokens |
| `enabled` | 启用/停用 |
| `config_digest` | 不含 secret 的配置摘要 |

UI 能力：

- 新增/编辑/删除 provider profile；
- 设置 API key，保存后只显示 `configured / not_configured`；
- 轮换 key；
- “测试连接”按钮；
- 可选“获取模型列表”，但必须作为受控外部动作；
- 显示最近一次测试的安全状态码和延迟，不显示原始 provider 响应。

### 4.3 Chat 页

使用 CopilotKit 展示：

- 用户/assistant 消息；
- tool call 卡片；
- run 状态；
- cancel；
- steer；
- waiting interaction / approval；
- blocked_unknown、debt、compensating 等异常状态；
- 从 PG 恢复历史。

首版不建议承诺 token 级流式，详见 §8.3。

---

## 5. Provider 与 Agent 配置的权威模型

### 5.1 三个对象分离

```text
ProviderProfile
  - 连接方式、协议、base_url、model、limits
  - secret_ref

AgentProfile
  - system prompt、tool allowlist、workspace、budget、approval policy
  - provider_profile_id

Run
  - 冻结 provider_profile_digest + agent_profile_digest + secret_version
  - 运行中不允许热切换 provider/key/model
```

原因：

- provider 连接是基础设施配置；
- agent 行为是策略配置；
- run 执行事实必须可重放、可审计；
- 密钥轮换不应改变历史 run 的解释。

### 5.2 存储位置

建议新增 additive G8 migration，将非 secret 配置放入 Cordis 管理面：

- `v29_cordis.provider_profiles`
- `v29_cordis.agent_profiles`
- 必要的配置版本/审计记录

但必须通过 Cordis command executor 的封闭管理 API 写入，不能由 Next.js 或 Python web route 直接 `INSERT/UPDATE`。

> 当前 G8 §13.4 写边界只列了测试、教程、runbook、review 和 README，没有前端/control API/provider 配置路径。实施前必须新增 G8 实施计划并完成写边界扩展，不能把本提案当作已授权路径清单。

### 5.3 配置 API 示例

以下为逻辑合同，不代表当前已存在：

```text
GET  /api/v29/providers
POST /api/v29/providers
PATCH /api/v29/providers/{id}
POST /api/v29/providers/{id}/secret
POST /api/v29/providers/{id}/test
POST /api/v29/providers/{id}/rotate-secret

GET  /api/v29/agents
POST /api/v29/agents
PATCH /api/v29/agents/{id}
POST /api/v29/agents/{id}/duplicate
POST /api/v29/agents/{id}/enable|disable
```

所有写操作要求：

- 已认证 principal；
- `request_key`；
- canonical payload；
- replay/conflict；
- 审计记录；
- 不接受浏览器自报 operator/loader 角色。

---

## 6. Provider 密钥方案

### 6.1 推荐：OS keychain + PG secret reference

个人单用户原型首选：

```text
PostgreSQL provider_profiles.secret_ref
  → "keychain://v29/provider/<provider_profile_id>/<secret_version>"
  → macOS Keychain / Linux Secret Service
```

理由：

- 不把 key 写入 Git、浏览器 localStorage、CopilotKit runner、PG 明文、日志或 evidence；
- 个人本机场景部署简单；
- 支持轮换和撤销；
- 与 V29 的 R5 secrets 保留类别一致：secret 不进入 artifact/evidence/log/receipt。

Python 侧抽象：

```text
SecretBroker.resolve(secret_ref) -> SecretHandle
SecretBroker.rotate(profile_id, new_secret) -> secret_version
SecretBroker.revoke(secret_ref)
```

`SecretHandle` 只在受信 provider executor 内可见，不可序列化，不进入 AG-UI 事件。

### 6.2 备选：master key 加密文件

如果跨平台 keychain 不可用：

```text
~/.local/share/v29/secrets/<profile_id>.<version>.enc
master key 来自 OS keychain 或显式环境变量
```

要求：

- 文件 `0600`、目录 `0700`；
- 使用 AEAD；
- PG 只存 `secret_ref` 和 key version；
- master key 不写入仓库；
- 备份策略必须包含“加密文件 + master key 恢复说明”。

不推荐首版做数据库内明文 key，也不推荐只做可逆 base64。

### 6.3 密钥注入边界

- 浏览器 → BFF：只在用户主动保存/轮换时提交一次 secret。
- BFF → Python control API：通过回环/Unix socket，提交给 secret broker。
- Python control API → PG：只存 reference。
- provider executor → provider：在 V25 `send` 的受控执行阶段解析 key。
- 工具子进程：不继承 provider key；保持现有 credential stripping。
- provider key 不进入 process argv/env，不进入 prompt，不进入错误响应。

### 6.4 轮换

1. 新 secret 写入 keychain，得到新 `secret_version`；
2. 创建 candidate profile version；
3. 通过 V25 执行一次有限预算测试；
4. 测试成功后原子切换 profile 当前版本；
5. 旧 secret 标记 retired，但不立即删除，直到没有 in-flight run 引用；
6. 历史 run 继续引用原 version，只能读取/审计，不能重新 dispatch。

---

## 7. Provider 执行合同

### 7.1 不使用 CopilotKit 直接访问 provider

Next.js BFF 不保存 provider key，也不调用 OpenAI/Anthropic SDK。它只把用户动作传给 V29。

模型调用必须走：

```text
Cordis effect
  → V25 claim
  → commit_boundary
  → IdleGuard
  → ProviderExecutor.send
  → evidence append
  → settle / reconcile
```

`provider_test` 和 `models.list` 也属于外部动作，必须使用同样的 V25 纪律，不能由 web route 直接 `fetch()`。

### 7.2 首版协议范围

建议首版只实现一个高价值协议：

```text
openai_chat_completions
```

覆盖 DeepSeek、StepFun、OpenAI-compatible gateway、本地 vLLM/Ollama compatible endpoint。

后续再增加：

- `openai_responses`
- `anthropic_messages`
- 多 provider 路由/fallback

不建议首版做“任意 HTTP provider”，因为很难保证工具调用、流式、usage、错误分类和 SSRF 策略一致。

### 7.3 ProviderProfile 能力声明

不要仅凭 UI 开关虚报能力。executor 必须返回真实能力：

```text
model, tool, streaming, json_schema, reasoning_summary,
interrupt, cleanup, status, reconcile
```

无法支持的项明确 `false/unknown`。例如：

- provider 不支持 tools → 禁止 agent 配置工具；
- 不支持结构化输出 → 禁用依赖 JSON schema 的工具；
- 不支持 interrupt → cancel 只能记录 intent，不能宣称 provider 已停止；
- 无法 reconcile → `send_uncertain` 后进入 `blocked_unknown`，禁止自动重发。

### 7.4 base_url 安全

个人本地 provider 很方便，但仍需防误配置：

- 默认只允许 `https`；
- `http://127.0.0.1` / `http://localhost` 仅开发 profile 显式允许；
- 禁止 URL userinfo、query、fragment；
- 禁止把 key 放在 URL；
- 禁止任意 header；
- TLS 校验开启；
- 不跟随重定向，或每次重定向重新校验目标；
- 限制连接/读取超时、请求体/响应体字节；
- 通过 V25 egress policy；
- 错误只返回稳定 code，不返回 provider 原始 body/header。

---

## 8. AG-UI 映射

### 8.1 身份映射

```text
AG-UI threadId
  → V29 client_session_key（经过格式校验）
  → V29 session_id = UUIDv5(principal, client_session_key)

AG-UI runId
  → 传输关联 ID，不等于 V29 run_id

V29 run_id / driving_generation / binding_generation
  → AG-UI metadata 或 custom event
```

不要让浏览器提供的 `threadId`、`runId`、principal 或 agent ID 直接获得任何权限。服务端必须重新解析并授权。

### 8.2 消息映射

- 新 thread：只把最后一条用户消息作为 V29 `start.input`；
- 同一 thread 后续消息：按 V29 当前 binding 决定 `steer` 或其他合法动作；
- `resume`：映射到 V29 `respond`；
- 浏览器发送的完整消息历史只用于 UI 重建，不能覆盖 V29 权威历史；
- provider 请求的消息数组由 V29 根据权威 run 状态构造。

### 8.3 事件映射

| V29 事实 | AG-UI 投影 |
|---|---|
| run accepted/running | `RUN_STARTED`、`STATE_SNAPSHOT` |
| step/effect 开始结束 | `STEP_STARTED` / `STEP_FINISHED` 或 `CUSTOM` |
| model 最终文本 | `TEXT_MESSAGE_*` |
| tool 提案 | `TOOL_CALL_START/ARGS/END` |
| tool 最终 receipt | `TOOL_CALL_RESULT` |
| waiting interaction | `RUN_FINISHED outcome=interrupt` + `resume` |
| terminal success/failure/cancel/blocked | `RUN_FINISHED` / `RUN_ERROR` + 明确 metadata |
| debt/compensating/restore state | `STATE_SNAPSHOT` / `CUSTOM` |

重要限制：

- V29 v1 的 Provider Gateway `subscribe` 对尾随 provider stream 是禁用的，因此第一版仍应展示**状态/工具事件流 + 最终文本**，不要宣称 token 级流式。
- 如未来支持 provider token stream，必须仍经 V25 evidence/outcome 合同，不能由 Next.js 直接转发 provider SSE 作为权威。
- 不向 UI 发送原始 reasoning。只发送产品允许的摘要或状态。
- 2026-12-26 的 Hatchet 研究进一步建议把流式拆成可靠控制流、尽力 token 流和可选持久文本流；具体设计见 [Hatchet 流式处理研究及 V29 借鉴建议](<v29-hatchet-streaming-research-2026-12-26.md>)。

### 8.4 stop / cancel

CopilotKit 的 stop 不是“撤回已发送动作”：

1. BFF 读取 V29 当前 snapshot；
2. 调用 V29 `cancel(expected_run_id, expected_generation)`；
3. 返回 `cancel_accepted` 等真实控制事实；
4. 如果 run 已进入 `blocked_unknown/compensating`，session cancel 可能非法，需要展示 operator action，而不是伪造成功。

### 8.5 reconnect / history

建议实现 PG-backed `V29AgentRunner`：

- `run`：调用 V29 start/steer/respond；
- `connect`：从 V29 权威 snapshot/events 重建；
- `isRunning`：读 V29 snapshot；
- `stop`：调用 V29 cancel。

CopilotKit 的内存缓存可以保留，但刷新/重启后必须能从 PG 恢复。不能把 `InMemoryAgentRunner` 或 SQLite 当作 V29 的第二权威。

---

## 9. Operator 与审批

V29 的 operator 是独立受认证角色。CopilotKit 的普通聊天用户不能自动获得 operator 权限。

UI 应分两个区域：

### 9.1 普通 Chat

- start/poll/wait/cancel/steer/respond；
- 展示工具和状态；
- 展示“需要 operator 处理”的卡片。

### 9.2 Operator 面板

- obligation reconcile；
- approval issue/get/revoke；
- run reconcile/compensate/cancel；
- barrier resolve；
- request resolve；
- debt resolve；
- restore checklist。

在个人单用户场景，登录用户可能同时是 owner 和 operator，但后端仍应使用不同 scope/role claim 和独立 API，不能把 operator verb 混进普通 agent 工具。

AG-UI interrupt 可以表达等待用户输入，但**不能替代 V29 approval authority**。审批必须由 V29 operator API 签发/消费，浏览器点击“同意”不是授权凭证。

---

## 10. G8 实施拆分建议

建议把 G8 拆成两个连续里程碑，避免用前端工作淹没原 G8 正确性门槛。

### G8-A：Control Plane + CopilotKit 纵向切片

1. G8 写边界与合同补充；
2. ProviderProfile / AgentProfile additive migration；
3. SecretBroker；
4. Provider executor（首个 OpenAI-compatible 协议）；
5. V29 Control API；
6. Next.js CopilotKit BFF；
7. `V29BridgeAgent` + PG-backed runner；
8. 一个端到端 demo：
   - 配置 provider；
   - 配置 agent；
   - 启动会话；
   - 模型调用一个 WASM 工具；
   - 工具 receipt 回到模型；
   - 终端结果在 UI 显示；
   - 刷新后从 PG 恢复。

### G8-B：原 G8 故障、安全、恢复与冻结

1. crash matrix；
2. concurrency matrix；
3. observer isolation；
4. resource/security matrix；
5. delivery/debt/external inverse/fresh install 收口；
6. restore drill；
7. 教程与 runbook；
8. 最终独立 review；
9. reference freeze。

**G8-A 不能被表述为 G8 完成。** 原设计的 G8-B 条件仍必须全部满足。

---

## 11. 验收标准

### 11.1 前端/control plane

- 未认证请求被拒绝；
- 浏览器无法读取 provider key；
- provider profile 保存/轮换有审计；
- 同一 `request_key` replay 不重复写；
- agent 配置引用已批准工具；
- run 冻结配置 digest，运行中改配置不影响当前 run；
- 刷新/重启后历史从 PG 恢复；
- stop 映射到 V29 cancel，不宣称撤回外部副作用；
- blocked_unknown/debt 不被 UI 显示为成功。

### 11.2 Provider

- 无 key 时 `credentials_absent`；
- 测试连接经 V25，无打开 DB 事务；
- `send_uncertain` 不自动重发；
- provider error 脱敏；
- base_url/header/redirect 安全向量通过；
- 工具子进程不继承 provider key；
- key 轮换不破坏历史 run 引用。

### 11.3 CopilotKit 集成

- 不使用 `BuiltInAgent` 作为 V29 主 agent；
- AG-UI thread/run ID 不直接当权限凭证；
- reconnect 不依赖进程内存作为权威；
- 浏览器历史不能覆盖 V29 历史；
- interrupt/resume 与 V29 interaction ID 一致；
- UI 不虚报 token streaming；
- 所有 custom event 有版本化 schema。

---

## 12. 明确不做

首版个人原型不做：

- 多租户 provider key 托管；
- provider key 明文入库；
- 任意 URL/任意 header 的通用 provider；
- 多 provider 自动 fallback；
- 任意前端工具直接执行外部动作；
- 用 CopilotKit Intelligence 取代 V29 PG 权威；
- 用 AG-UI interrupt 取代 V29 operator approval；
- token 级 provider streaming 的虚假承诺；
- 用 UI 验收替代 G8 crash/restore/security gate。

---

## 13. 最终建议

对个人项目，最稳妥的路线是：

1. **Next.js + Copilot Runtime 作为薄 BFF**；
2. **自定义 `AbstractAgent` 桥接 V29 SessionAPI**；
3. **PG-backed runner/rebuild**，不把 CopilotKit 内存当权威；
4. **ProviderProfile / AgentProfile 分离**；
5. **OS keychain 存 key，PG 只存 secret_ref**；
6. **首个 provider 协议只做 OpenAI-compatible**；
7. **真实 provider 测试显式执行，仍走 V25**；
8. **先完成 G8-A 纵向 demo，再完成原 G8-B 故障/恢复/冻结**。

这能让 G8 同时得到两个结果：一个真正可配置、可聊天、可观察的 V29 前端，以及不破坏 V29 单一权威和安全模型的执行链。
