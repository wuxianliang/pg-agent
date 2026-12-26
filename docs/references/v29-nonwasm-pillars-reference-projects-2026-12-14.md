# V29 非 Wasm 支柱进一步调查报告：pg_agent_gate、RepoPrompt CE 六动词与 AG-UI

| 项 | 值 |
|---|---|
| 日期 | 2026-12-14 |
| 状态 | 研究结论；不是 G0/G1 修改授权；未实现、未提交、未运行外部项目测试 |
| 主仓库 | `wuxianliang/pg-agent`，调查时 HEAD `f5ade90` |
| 直接问题 | `pg_agent_gate` 对 pg-agent/v29 是否有用；RepoPrompt CE 六动词与 AG-UI 对数据库 Agent 是否有用 |
| 上游文档 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`v27-session-control-runtime-2026-12-08.md`、`v25-external-execution-core-design-2026-12-06.md`、本目录既有 RepoPrompt/V24 调查 |

---

## 1. 一句话结论

1. **pg_agent_gate 有用，但不是 v29 核心四支柱的直接实现依赖。** 它是目前最贴近“数据库自己是裁决者，而不是 MCP/代理层假装裁决者”的参考项目；对 v29 的数据库 query/write capability、审批证据、威胁模型和 hostile SQL Agent 未来形态有实质价值。它不能替代 Cordis、V25 外部执行账本或 V27 会话控制面。
2. **RepoPrompt CE 的六动词不仅是可用参考，而且应继续作为 V27/G4 的首要控制语义来源。** 但需要抽取的是 epoch、exact interaction、terminal settlement、steer delivery、cancel fence 等不变量，而不是照搬 macOS app 的对象模型。
3. **AG-UI 对数据库 Agent 有用，但只在 L4 UI/事件投影层有用。** 它适合表达 tool proposal、before/after 审批、interrupt/resume、cancelled terminal outcome；它不适合作为 v29 的权威 session 控制协议，更不能替代六动词、PG cursor、request key、delivery/unknown 语义。
4. 对数据库 Agent 最合理的分层是：**v29 六动词仍是权威控制面；AG-UI 是可选 UI adapter；pg_agent_gate 是可选 SQL 裁决/证据能力或设计参考；RepoPrompt CE 是六动词实现语义参考。**

---

## 2. 本次核实过的项目与版本

| 项目 | 链接 | 本次核实版本/状态 | 基本判断 |
|---|---|---|---|
| pg_agent_gate | [Manuelreyesbravo/pg_agent_gate](https://github.com/Manuelreyesbravo/pg_agent_gate) | HEAD `1099692f259fea35607e04d81096a348dac4ccad`；Apache-2.0；PG18/19；2026-10 创建；0.4.5 于 2026-12-06 | 真实、活跃、文档/测试异常扎实，但极年轻、采用度极低 |
| pg_living_assertions | [Manuelreyesbravo/pg_living_assertions](https://github.com/Manuelreyesbravo/pg_living_assertions) | pg_agent_gate 的可选/推荐配套 assertion 扩展 | 可借鉴“断言有最后验证时间”的思想；同样是年轻小项目 |
| RepoPrompt CE | [repoprompt/repoprompt-ce](https://github.com/repoprompt/repoprompt-ce) | HEAD `35d3917037536793030b0e65813c53e5ffe60b15`；Apache-2.0；macOS 26+；约 1k stars；活跃 | 六动词语义非常有价值；实现复杂度来自 macOS/provider/worktree 场景 |
| AG-UI | [ag-ui-protocol/ag-ui](https://github.com/ag-ui-protocol/ag-ui) | HEAD `74560babde4db3e801065688e92d1469ce5a8ea1`；1.0 spec + draft | 适合 UI 协议与事件模型，不是控制权威 |
| ACP | [agentclientprotocol/agent-client-protocol](https://github.com/agentclientprotocol/agent-client-protocol) | 前一阶段已调研 | 对 cancel/session/prompt 语义很有价值 |
| DBOS / Restate / Temporal / MassTransit / OpenTofu / Kubernetes / ZIO / OSGi | 见 §8 | 前一阶段已调研 | 分别对应 V25/V24 的实现难点 |

注意：`pg_agent_gate` 的“七个动词”是 `discover/propose/dry_run/commit/propose_and_commit/acts/whoami`，与 v29/V27 的六个会话动词 `start/poll/wait/cancel/steer/respond` **不是同一组概念**，不要因为“动词数量相近”而混用。

---

## 3. pg_agent_gate 对 pg-agent/v29 是否有用

### 3.1 它是什么

项目入口：

- [README](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/README.md)
- [verbs 文档](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/docs/verbs.md)
- [verification 文档](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/docs/verification.md)
- [threat model](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/docs/threat-model.md)
- [execution and record](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/docs/execution-and-record.md)
- [limits](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/docs/limits.md)
- [MCP shim](https://github.com/Manuelreyesbravo/pg_agent_gate/blob/main/docs/mcp.md)

它的核心命题是：

> Agents propose, PostgreSQL decides.

注册为 agent 的非超级用户角色不能直接执行 SQL；只能通过 gate 的七个 SQL 动词：

| verb | 作用 |
|---|---|
| `discover` | 从 live catalog 和该 agent 自身权限推导可见对象 |
| `propose` | 验证一条 SQL 并记录，不执行普通 DML |
| `dry_run` | 在子事务中执行并回滚，展示 before/after 与 assertion 结果 |
| `commit` | 再次验证后执行并保留；同一 proposal 至多 commit 一次 |
| `propose_and_commit` | propose+commit 合并为一次事务/一次 WAL flush 路径 |
| `acts` | 查询该 agent 的提议、执行、拒绝记录 |
| `whoami` | 返回当前 session 是否在 gate 内、agent 身份、durability 模式 |

### 3.2 它真正有价值的地方

#### A. 裁决点在数据库内，不在 MCP/proxy

这和 v29 的“PostgreSQL 是唯一语义权威”高度一致。它不是在外面包一层 MCP server 做检查，而是用 PostgreSQL hooks 在 server 内拦截 agent session。`gated-mcp` 只是无权力 shim：替换它也不会扩大权限。

这对 v29 有直接启发：数据库能力的最终裁决不应只落在 runtime、MCP adapter 或 provider gateway；如果 v29 未来允许“模型生成 SQL”，数据库内仍应有最后一层 fail-closed 裁决。

#### B. 验证顺序本身是安全资产

`verification.md` 明确说明：不能先 `EXPLAIN` 再检查，因为 planning 会执行部分函数；必须先分析 query tree、拒绝危险函数，再计划。它还覆盖了：

- exactly-one-statement；
- writing CTE；
- `set_config()` 与自定义 placeholder；
- SECURITY DEFINER、volatile/user function、aggregate transition function；
- SQL hidden in text-taking functions；
- writing CTE under CTAS/SELECT INTO/materialized view；
- nested utility from trigger/check/default；
- amplified rows from cascade/trigger/rule；
- startup parameter / driver behavior；
- READ COMMITTED 限制；
- dry_run/commit 期间 settings 变化。

这些是普通“SQL allowlist”很容易漏掉的真实攻击面。即使 v29 不直接使用该扩展，也应把它们转成 query capability 的 negative conformance vectors。

#### C. 它把 context 当作安全不变量

它记录 session 开始时的 `role/session_authorization/row_security/session_replication_role/search_path` 和 placeholder 参数，并在 verb 开始、agent SQL 后、返回/保留前重验。这个思想可以直接映射到 v29 query capability 的 snapshot identity：

- search_path；
- RLS context；
- role/session authorization；
- tenant placeholder；
- transaction snapshot；
- parameter schema；
- 输出 encoding/time zone/date style。

v29 当前 query capability 设计应增加这种“context digest/invariant”概念。

#### D. dry_run + commit 是数据库写审批的良好参考

对数据库 Agent，最有价值的人机交互闭环不是“模型说我要执行 SQL，用户点 yes”，而是：

1. `propose` 验证 SQL；
2. `dry_run` 展示会影响哪些行、before/after 是什么、assertion 是否仍成立；
3. 人/operator 审批 exact proposal；
4. `commit` 再次验证同一 proposal；
5. 提议、拒绝、执行、回滚原因全部入账。

这和 v29 的 OperatorApprovalService、approval boundary、capability ceiling 可以组合。

#### E. 审计记录的边界意识很强

`execution-and-record.md` 里几个点值得借鉴：

- writes 可保留最多 50 行 before/after；reads 只保留 counts，因为把读到的数据复制进审计表本身就是泄密；
- append-only trigger 拒绝 UPDATE/DELETE；
- kept change 的 proposal+execution 记录与 change 一起 WAL 持久化；
- `fast`/`durable` 区分“尝试记录”与“真实变更”的 flush 成本；
- rollback 会带走调用者事务中的审计行，因此用 server log 补偿记录。

这正好提醒我们：审计不是“越多越好”，而是要在证据完整性、数据泄露、WAL 成本、调用者事务边界之间做明确选择。

### 3.3 它对 v29 的具体映射

| v29 部位 | pg_agent_gate 可借鉴内容 | 是否建议直接引入 |
|---|---|---|
| L3/L4 数据库 Agent 工具 | propose→dry_run→commit 的 SQL 审批闭环 | 可作为未来数据库写工具的设计参考；不建议 v1 直接依赖 |
| Cordis query capability | context invariant、schema fingerprint、参数/返回 schema、审计化 query log | 高价值参考 |
| OperatorApprovalService | exact proposal、before/after、assertion、TTL、commit 前重验 | 高价值参考 |
| 威胁模型 | “adversary is the agent”、startup params、driver behavior、PL/function 陷阱 | 高价值参考，尤其适合 hostile-agent 后续版本 |
| V25 外部执行 | 双写/审计 durability、rollback 造成证据缺失的问题 | 间接参考 |
| pgagent_wasm | 与 pgrx hook/extension 共存经验 | 需要实验，不可假设兼容 |
| Cordis kernel | 无直接关系 | 不替代 |
| V27 六动词 | 无直接关系 | 不替代 |

### 3.4 为什么不能把它当成 v29 核心依赖

1. **对象不同。** pg_agent_gate 管的是“agent 角色通过 SQL 连接能做什么”；v29 管的是“插件、外部执行、Agent run/session 的权威生命周期”。
2. **v29 首版明确不做任意 guest SQL。** pg_agent_gate 的核心是验证任意单条 SQL；引入它会改变 v29 的能力边界，需要 owner 批准的 addendum，而不是顺手加一个工具。
3. **它需要 agent 直接使用数据库角色/session。** v29 当前原则是插件不持有 PG 凭据，由 host 签发 capability；直接把 agent/plugin 变成数据库登录角色会改写信任链。
4. **它是 pgrx extension + hooks + shared_preload_libraries。** 这与未来 pgagent_wasm/pgwasm 类 extension 的 hook、executor、memory、error handling 是否冲突必须实测。
5. **审计记录可能随调用者事务 rollback 丢失。** 它用 server log 补偿，但 v29 的权威账本要求更强：核心事实不应依赖 server log 才能重建。
6. **项目极年轻。** 代码和文档质量看起来很高，但只有很小采用度，且主要证据来自作者自己的 CI/attack suite；需要独立审计。

### 3.5 结论

**有用，且值得深入研究，但定位应是：**

- **短期：设计参考与攻击向量来源；**
- **中期：可选数据库 SQL 裁决能力/adapter；**
- **长期：如果 v29 做 hostile SQL-writing database agent，可作为核心候选之一。**

不建议在 v29 G2/G3/G4 初始实现中把它列为必需依赖。

---

## 4. RepoPrompt CE 六动词对 v29/V27 的价值

### 4.1 既有调查基础

仓库内已经有多份相关调查，尤其：

- [ce-agent-run-six-verbs-for-v13-2026-10-14.md](ce-agent-run-six-verbs-for-v13-2026-10-14.md)
- [v24-pi-repoprompt-session-turn-run-mapping-2026-11-05.md](v24-pi-repoprompt-session-turn-run-mapping-2026-11-05.md)
- [repoprompt-foundation-audit-2026-12-03.md](repoprompt-foundation-audit-2026-12-03.md)

第一份已经精确记录过当时 `agent_run` 的六动词语义；第二份说明 session/turn/run 不能简单一一映射；第三份说明哪些 RepoPrompt 代码可迁移到 embedded/plugin，哪些不应迁移。

本次重新核实当前 HEAD `35d3917` 后，结论是：**六动词仍然是最值得参考的部分，但 RepoPrompt 当前实现已经比旧调查更强调授权、幂等、redaction、terminal settlement 和跨 host canonical identity。**

关键代码/文档：

- [AgentRunMCPToolService.swift](https://github.com/repoprompt/repoprompt-ce/blob/main/Sources/RepoPrompt/Infrastructure/MCP/Agent/AgentRunMCPToolService.swift)
- [AgentRunMCPToolService+WaitControlAndSteer.swift](https://github.com/repoprompt/repoprompt-ce/blob/main/Sources/RepoPrompt/Infrastructure/MCP/Agent/AgentRunMCPToolService%2BWaitControlAndSteer.swift)
- [AgentRunLifecycleContracts.swift](https://github.com/repoprompt/repoprompt-ce/blob/main/Sources/RepoPromptAgentRuntime/AgentRunLifecycleContracts.swift)
- [AgentRunExecutionHooks.swift](https://github.com/repoprompt/repoprompt-ce/blob/main/Sources/RepoPromptAgentRuntime/Execution/AgentRunExecutionHooks.swift)
- [DomainAgentSessionModels.swift](https://github.com/repoprompt/repoprompt-ce/blob/main/Sources/RepoPromptDomainRuntime/DomainAgentSessionModels.swift)
- [agent-orchestration-guidance.md](https://github.com/repoprompt/repoprompt-ce/blob/main/docs/architecture/agent-orchestration-guidance.md)
- [agent-session-oversight-auto-wake.md](https://github.com/repoprompt/repoprompt-ce/blob/main/docs/architecture/agent-session-oversight-auto-wake.md)

### 4.2 六动词映射判断

| 动词 | RepoPrompt CE 语义 | 对 v29/V27 的价值 |
|---|---|---|
| `start` | 新建 child/session；拒绝调用方直接指定已有 session_id；注册后开 initial epoch | 支持 v29 “start 创建稳定 session+first run”的语义，但 v29 应把 session identity 与 run identity 明确分开 |
| `poll` | 纯读当前快照，不修改状态；多目标 poll 需要整批授权 | 支持“poll 不得推进权威状态”；v29 还需保留自己的 cursor/event window |
| `wait` | waiter 绑定 registration/epoch cursor；epoch advance、steering interrupt、terminal、timeout、expired、cancelled 分开 | 极高价值；v29 应把 wake reason 和 cursor transition 显式化 |
| `cancel` | captured cancellation target；过期/terminal 不可 cancel；提交前重验 origin/authority；不是删除 session | 极高价值；支持“cancel 是控制动作，不是布尔标志” |
| `steer` | active run 同 activation 注入；inactive/terminal 开 steering epoch；授权与幂等账本；投递状态细分 | 极高价值；正是 v29 终态 steer successor/linearization 的参考 |
| `respond` | 必须精确匹配当前 pending interaction_id；不开新 epoch；防止 agent 回答自己的 prompt | 极高价值；exact interaction 应成为 v29 硬合同 |

### 4.3 当前 HEAD 比旧调查更值得吸收的点

#### A. steer 的 delivery 状态比“成功/失败”细得多

当前文档列出：

- `run_started`
- `run_start_failed`
- `steered`
- `queued_follow_up`
- `queued_interrupt`
- `provider_prompt_written`
- `delivered_to_waiting_instruction`
- `target_awaiting_interaction`
- `target_busy`
- `steer_unavailable`
- `steer_not_accepted`
- `steer_unconfirmed` / `delivered_unknown`

这与 v27 的 `accepted | not_dispatched | delivery_uncertain` 完全同向，但更细。v29 不必照搬所有状态，但应保留三个关键区分：

1. control command 是否持久提交；
2. provider/input 是否被接受；
3. 接受结果是否可观测。

尤其“key released”与“key spent”的区分值得吸收：

- 未 staging/未 accepted：idempotency key released，可安全重试；
- provider write receipt 已发生但 outcome 不可观测：key spent，不能自动生成新 key。

#### B. exact interaction 是防错/防越权核心

`respond` 不是“回答某个大概的问题”，而是：

- interaction_id 必须与当前 pending interaction 精确匹配；
- approval/permission 只接受明确 one-time 选项；
- session-wide、policy-amending、secret-field 等 prompt 只能 manual_only；
- 无 genuine one-time allow 时 accept 不可用；
- late/stale answer 不能复活旧工作。

这可直接映射到 v29 的 OperatorApprovalService 和 `respond` 合同。

#### C. watch 与 manage 权限分离

当前 oversight 语义中：

- restricted link 可以 poll/wait 状态和 sanitized snapshot；
- prompt body 需要额外 management fence；
- respond/steer 必须 manage；
- unlink 后立即撤销 lease，不能复活旧 generation。

这对 v29 principal/capability 设计有参考价值：读状态、读敏感 prompt、控制 run 是三种不同能力。

#### D. terminal settlement 是一等权威

`AgentRunTerminalSettlementHooks` 和 `DomainAgentRunTerminalPublicationEnvelope` 把 terminal publication 做成 exactly-once barrier：

- terminal envelope 绑定 epoch + snapshot；
- accepted/stale/rejected 分开；
- successorEpoch 只能在 terminal commit 中产生；
- attachment、usage、interaction cancel、transcript finalization 都是 terminal drain 的一部分。

这正是 v29 `TerminalCommitBarrier` 和 `SuccessorReadiness` 需要的结构。

#### E. lifecycle ownership 明确拒绝 stale/duplicate/out-of-order

`AgentRunLifecycleTracker` 的拒绝理由包括：

- `noActiveOwnership`
- `staleOwnership`
- `duplicateSequence`
- `outOfOrderSequence`
- `nonMonotonicTimestamp`

这对 v29 AttemptLifecycleTracker 和 cursor/event seq 非常有用。特别是：**heartbeat 不是 progress**。这和 v27 设计一致。

### 4.4 不能照搬的部分

1. **它不是数据库权威系统。** RepoPrompt 的 store/runtime 主要是 app 进程内权威 + 持久化元数据；v29 必须把 session binding、request receipt、run/effect/event/terminal successor 都放在 PG 事务中裁决。
2. **对象模型受 macOS app 场景污染。** tab/window/worktree/provider host/detached canonical host 等概念不应进入 v29 公共 API。
3. **provider-specific 分支很多。** Codex/Claude/ACP 的 steering route 不应照搬；v29 应抽象成 provider capability matrix。
4. **headless/app 语义不完全一致。** 既有调查已指出 headless 只完整支持部分 op；v29 应以统一权威语义为准，而不是以某个前端路径为准。
5. **它的 transcript turn ≠ v29 turn/effect。** 既有 session-turn-run 对标报告已经证明不能按名字对齐。

### 4.5 对 v29 的推荐吸收清单

优先级从高到低：

1. exact `interaction_id` 一次性 respond；
2. cancel 的 captured target + 提交前 authority revalidation；
3. steer 的 delivery state、key released/key spent；
4. terminal publication envelope + successor epoch 原子切换；
5. wait cursor 绑定 registration/epoch，wake reason 显式化；
6. manage/watch/redacted-read 三档能力；
7. stale/duplicate/out-of-order/non-monotonic liveness rejection；
8. prompt body redaction 与大小预算。

---

## 5. AG-UI 对数据库 Agent 是否有用

### 5.1 有用，但必须摆正层级

关键文档：

- [AG-UI 1.0 spec](https://github.com/ag-ui-protocol/ag-ui/tree/main/docs/spec/1.0)
- [Run input](https://github.com/ag-ui-protocol/ag-ui/blob/main/docs/spec/1.0/basic/run-input.mdx)
- [Lifecycle events](https://github.com/ag-ui-protocol/ag-ui/blob/main/docs/spec/1.0/events/lifecycle.mdx)
- [Tool calls](https://github.com/ag-ui-protocol/ag-ui/blob/main/docs/spec/1.0/events/tool-calls.mdx)
- [Interrupts](https://github.com/ag-ui-protocol/ag-ui/blob/main/docs/concepts/interrupts.mdx)
- [Subagents](https://github.com/ag-ui-protocol/ag-ui/blob/main/docs/concepts/subagents.mdx)

AG-UI 是 producer→consumer 的事件协议。消费者每次启动交换时发送 `RunAgentInput`，其中包含：

- `threadId/runId`
- 完整 `messages`
- 可选 `tools`
- 可选 `state`
- 可选 `resume`

它没有定义 v29 那种权威控制面：没有 `poll/wait/cancel/steer/respond` 作为数据库事务化命令，也没有 PG cursor、request key、fence、delivery uncertain 或 terminal successor readiness。

### 5.2 对数据库 Agent 特别有用的部分

#### A. Tool-call proposal/approval 形状非常适合 SQL 写操作

AG-UI 的 tool call 语义是：

- agent proposes，application disposes；
- `TOOL_CALL_ARGS` 未闭合前不得行动；
- `TOOL_CALL_END` 只表示参数完整，不表示合法；
- 应用可以在执行副作用工具前要求用户批准。

这和数据库写操作的 propose/dry_run/commit 很匹配。可以设计为：

1. agent 发起 `TOOL_CALL_START`：`database.propose_write`；
2. args 完整后 host 不直接执行，而是调用 pg_agent_gate 或 v29 query/write capability；
3. UI 展示 verification + dry_run before/after；
4. 用户审批后 server 执行 commit；
5. server 发 `TOOL_CALL_RESULT`，而不是让客户端伪造结果。

AG-UI 甚至有 server-owned tool execution 的 metadata 方向：`ag-ui:tool-execution=server`，表示客户端只提交批准/拒绝，不能合成 server-owned tool result。这一点对数据库写尤其重要。

#### B. interrupt/resume 模型可表达审批等待

AG-UI 的 interrupt 模式是：

- run 以 `RUN_FINISHED outcome=interrupt` 结束；
- interrupt 有 `id/reason/message/toolCallId/responseSchema/expiresAt`；
- 下一次同 thread run 携带 `resume[]`；
- resume 必须覆盖所有 open interrupts；
- 同 `(threadId, interruptId, status, payload)` replay 必须幂等；
- interrupt 前必须先发送足够恢复所需的 state/messages snapshot。

这对数据库 Agent 的 approval flow 很有参考价值，尤其是 approval expiry 和 response schema。

#### C. cancelled outcome 是显式终态

AG-UI 1.0 明确区分：

- success/completion；
- interrupt；
- cancelled；
- error；
- consumer 断开连接只是 truncated stream，不等于 cancelled run。

这与 v29 “cancel 是生命周期，不是布尔值”一致。v29 的 AG-UI adapter 不应把 cancel requested 直接映射成 cancelled；只有权威 terminal outcome 确认后才能发 `RUN_FINISHED outcome=cancelled`。

#### D. tool/result content 与 state snapshot 可用于数据库结果呈现

数据库 Agent 需要展示：

- schema/catalog discovery；
- proposed SQL；
- affected rows estimate；
- before/after rows；
- assertion verdict；
- execution/audit receipt；
- error/refusal reason。

这些不一定适合全部塞入 text message。AG-UI 的 tool result content part、state snapshot/delta、activity/custom/passthrough event 可作为 UI 投影层表达。

### 5.3 AG-UI 与 v29 六动词的冲突/边界

| 维度 | v29/V27 六动词 | AG-UI |
|---|---|---|
| 权威 | PG/Cordis session binding、run、effect、event、receipt | producer stream；无数据库权威概念 |
| 控制方向 | start/poll/wait/cancel/steer/respond 都是控制命令 | 消费者主要只在 run 开始时发 `RunAgentInput` |
| cancel | 持久控制动作，受理与 terminal 分离 | producer 最终报告 cancelled outcome；消费者断流只是 truncation |
| waiting input | run 内 waiting interaction，respond 不开新 epoch（RepoPrompt 口径） | interrupt outcome 通常结束当前 run，下一次 run resume |
| cursor | registration/epoch/event seq/binding generation | 无等价权威 cursor；主要面向事件流消费 |
| idempotency | request_key + canonical payload + replay/conflict/unknown | resume 幂等有规则，但不是通用命令账本 |
| state | PG 权威状态 + 可重建 projection | messages/state 由消费者随 RunAgentInput 提供 |

最大的设计张力是：**RepoPrompt/v29 的 `respond` 不开新 epoch，而 AG-UI interrupt/resume 往往意味着前 run terminal、下一个 run resume。** 这不是小问题。v29 如果要接 AG-UI，必须先裁决：

- 方案 A：v29 内部仍保持 waiting interaction 不终态，AG-UI adapter 用 custom/passthrough event 表达 waiting，而不使用标准 interrupt outcome；
- 方案 B：把一次 waiting interaction 建模为 turn/epoch 边界，让 AG-UI interrupt outcome 与 v29 successor/epoch 对齐；
- 方案 C：只对需要人工审批的外部副作用使用 AG-UI interrupt，对普通 ask_user/question 保留 v29 自定义事件。

这需要单独设计评审，不能默认 AG-UI 与六动词天然兼容。

### 5.4 结论

**AG-UI 对数据库 Agent 有用，但应作为 L4 可选 UI/event adapter，不应进入权威控制面。**

推荐架构：

```text
权威控制面：
  v29 six verbs
  → PG/Cordis session binding/run/effect/event/receipt

可选 UI adapter：
  authoritative snapshot/event delta
  → AG-UI RunStarted/TextMessage/ToolCall/StateSnapshot/RunFinished
```

不要反过来让 AG-UI stream 或 client state 决定 v29 run 的合法性。

---

## 6. 对数据库 Agent 的组合建议

如果目标是“数据库 Agent”，三者最合理的组合不是互相替代，而是：

```text
用户/UI
  ↑ AG-UI optional adapter
  ↓
v29 six verbs authoritative API
  ↓
Agent Runtime / InputRouter / TerminalBarrier
  ↓
Cordis run/effect/capability
  ↓
database capability adapter
  ↓
可选：pg_agent_gate-like SQL proposal/dry-run/commit gate
  ↓
PostgreSQL authoritative catalog/data/evidence
```

推荐原则：

1. UI 可以讲 AG-UI；runtime 仍讲六动词。
2. 数据库写工具必须以 server-side decision 为准；客户端只提交批准/拒绝，不伪造 tool result。
3. 若采用 pg_agent_gate 思想，`dry_run` 输出必须经过数据最小化和 redaction；不能把敏感 before/after 全量复制到公开审计或 UI。
4. approval 绑定 exact proposal digest、schema fingerprint、context digest、rows digest/assertion verdict、expiry。
5. AG-UI 的 interrupt id 不能直接当 v29 interaction id；adapter 可以映射，但权威仍以 PG 中 interaction/receipt 为准。

---

## 7. 对 v29 设计稿的候选修改方向

以下不是直接修改冻结文件的建议，而是 owner 批准的 addendum/change package 候选。

### 7.1 新增数据库写能力 addendum（可选）

如果 v29 目标包括“数据库 Agent 能安全写数据库”，应新增独立 capability，而不是开放 arbitrary SQL：

```text
db.write.propose
db.write.dry_run
db.write.commit
db.catalog.discover
```

每个 proposal 至少冻结：

- SQL canonical bytes/digest；
- params canonical digest；
- catalog/schema fingerprint；
- role/search_path/RLS/context digest；
- max_rows/budget/assertion set；
- dry_run result digest；
- expiry；
- approval identity。

### 7.2 query capability 增加 context invariant

即使只做只读 query，也应把以下纳入 query handle：

- search_path；
- role/session authorization；
- row_security；
- tenant/custom placeholder digest；
- snapshot identity；
- DateStyle/TimeZone/encoding 等影响输入输出的 settings；
- allowed parameter/result schema。

### 7.3 V27/G4 六动词补充 RepoPrompt 语义

建议在 V27/v29 G4 合同中显式补入：

- `respond` interaction_id 必须精确匹配当前 pending interaction；
- `cancel` 返回 cancellation receipt，不表示 provider 已 terminal；
- `steer` delivery state 至少区分 accepted/not_dispatched/delivery_uncertain/target_busy/not_accepted；
- idempotency key 在 delivery uncertain 后视为 spent；
- terminal publication envelope 与 successor readiness 原子关联；
- waiter wake reason 显式区分 terminal/input/steering/superseded/timeout/cancelled；
- watch/manage/respond-sensitive-prompt 是不同能力等级。

### 7.4 AG-UI adapter addendum（可选）

若做 UI adapter，应单独规定：

- authoritative six verbs 不受 AG-UI 输入形状影响；
- `cancel` 只能由 v29 control command 发起，AG-UI stream close 不等于 cancel；
- AG-UI interrupt id 与 v29 interaction id 的映射规则；
- interrupt/resume 是否采用 run-boundary 语义；
- 数据库行数据在 state/messages/tool result 中的大小、redaction、retention；
- server-owned tool execution metadata；
- cursor/event window 与 AG-UI stream replay 的关系。

---

## 8. 三个非 Wasm 支柱的整合参考项目表

### 8.1 V24/G2 Cordis 插件组合内核

| 推荐度 | 项目 | 链接 | 对 v29 的用途 | 主要边界 |
|---|---|---|---|---|
| 高 | OpenTofu / Terraform Core | [OpenTofu graph](https://opentofu.org/docs/internals/graph/)、[Terraform destroy notes](https://github.com/hashicorp/terraform/blob/main/docs/destroying.md) | inverse/dispose 逆序、state-derived destroy graph、orphan resource | Terraform 不是 PG 事务权威；external effect 语义较松 |
| 高 | Kubernetes controller-runtime / Kubebuilder | [controller-runtime](https://github.com/kubernetes-sigs/controller-runtime)、[finalizers](https://kubebuilder.io/reference/using-finalizers) | dispose_pending/finalizer/debt/scanner/requeue | eventually consistent；无 v29 evidence/settle 严格性 |
| 高 | ZIO Scope | [ZIO Scope](https://zio.dev/reference/resource/scope/) | inverse/finalizer 逆序、close 幂等、failure aggregation | 内存模型，无 crash recovery |
| 中 | OSGi / Equinox | [OSGi lifecycle](https://osgi.github.io/osgi/core/framework.lifecycle.html)、[Equinox](https://github.com/eclipse-equinox/equinox) | install/start/stop/uninstall、service registry、requirements/capabilities | Java 进程内模型，不是 durable ledger |
| 低/中 | VS Code extension host | [extension host](https://code.visualstudio.com/api/advanced-topics/extension-host)、[activation events](https://code.visualstudio.com/api/references/activation-events) | activation/contribution point/dispose 的产品化经验 | 不适合内核权威语义 |

### 8.2 V25/G3 外部执行核心

| 推荐度 | 项目 | 链接 | 对 v29 的用途 | 主要边界 |
|---|---|---|---|---|
| 高 | DBOS Transact | [dbos-transact-py](https://github.com/dbos-inc/dbos-transact-py)、[system tables](https://docs.dbos.dev/explanations/system-tables) | Postgres-backed durable execution、recovery/deadline/dedup 字段 | workflow checkpoint，不是 external boundary/evidence 账本 |
| 高 | Restate | [restate](https://github.com/restatedev/restate)、[key concepts](https://docs.restate.dev/foundations/key-concepts) | journal、idempotency、side-effect replay | 权威是自己的 log，不暴露 v29 需要的 unknown 细节 |
| 高 | MassTransit Outbox | [outbox docs](https://masstransit.massient.com/concepts/outbox)、[NServiceBus outbox](https://docs.particular.net/nservicebus/outbox/) | 双写失败矩阵、ghost/zombie、outbox/inbox | 面向消息，不是 arbitrary provider/process IO |
| 高 | Temporal | [temporal](https://github.com/temporalio/temporal)、[architecture](https://github.com/temporalio/temporal/blob/main/docs/architecture/README.md) | workflow/activity 边界、event history、saga compensation | 独立集群；activity retry 不能直接套 send_uncertain |
| 中 | Netflix Conductor | [best practices](https://conductor-oss.github.io/conductor/devguide/bestpractices.html)、[saga compensation](https://conductor-oss.github.io/conductor/devguide/cookbook/saga-compensation.html) | worker idempotency、compensation 先读取 completed steps | 架构不必深入，主要看补偿案例 |
| 新增高 | pg_agent_gate | [repo](https://github.com/Manuelreyesbravo/pg_agent_gate) | 数据库内裁决、审计 durability、rollback/transaction 边界反例 | 不是通用外部执行账本 |

### 8.3 V27/G4 Session/Runtime 控制面

| 推荐度 | 项目 | 链接 | 对 v29 的用途 | 主要边界 |
|---|---|---|---|---|
| 最高 | RepoPrompt CE | [repo](https://github.com/repoprompt/repoprompt-ce) | 六动词实现语义、epoch、terminal settlement、steer/cancel/respond | 非 PG 权威；macOS/provider/worktree 复杂度高 |
| 高 | ACP | [agent-client-protocol](https://github.com/agentclientprotocol/agent-client-protocol)、[prompt lifecycle](https://agentclientprotocol.com/protocol/v2/prompt-lifecycle) | session/prompt/cancel/permission/foreground/background | editor-agent JSON-RPC，不是 PG 控制面 |
| 高 | AG-UI | [ag-ui](https://github.com/ag-ui-protocol/ag-ui)、[interrupts](https://github.com/ag-ui-protocol/ag-ui/blob/main/docs/concepts/interrupts.mdx) | UI 事件、tool proposal、interrupt/resume、cancelled outcome | UI 协议，不是权威 runtime API |
| 高 | LangGraph | [langgraph](https://github.com/langchain-ai/langgraph)、[interrupts](https://docs.langchain.com/oss/python/langgraph/interrupts) | thread/checkpoint/interrupt/resume | checkpoint graph，不是 PG event ledger |
| 中 | OpenAI Agents SDK | [openai-agents-python](https://github.com/openai/openai-agents-python)、[streaming](https://github.com/openai/openai-agents-python/blob/main/docs/streaming.md) | immediate/after_turn cancel、stream end 与 bookkeeping 分离 | provider/framework-specific |
| 中 | MCP/LSP cancellation/progress | [MCP cancellation](https://modelcontextprotocol.io/specification/2026-07-28/basic/patterns/cancellation)、[LSP spec](https://microsoft.github.io/language-server-protocol/specifications/lsp/3.19/specification/) | cancel 必须有 response；progress/cursor 单调 | 只是协议细节，不是系统架构 |
| 低/中 | LiveKit Agents | [livekit/agents](https://github.com/livekit/agents) | close/drain/interruption lifecycle | realtime voice 场景，不是数据库控制面 |

---

## 9. 建议的进一步研究顺序

### 第一批：会直接影响 v29 G2/G3/G4 合同

1. **RepoPrompt CE 六动词**：把 exact respond、steer delivery、cancel receipt、terminal publication 提炼成 v29 conformance vectors。
2. **pg_agent_gate verification/threat-model/limits**：把 SQL/context/function 攻击面转化为 query/write capability negative vectors。
3. **AG-UI interrupt/tool-call/cancelled outcome**：决定 v29 waiting interaction 与 interrupt-run 模型是否兼容。
4. **DBOS system tables + Restate journal**：比较它们与 v25 ledger/evidence 的字段级差异。

### 第二批：用于细化实现

5. OpenTofu destroy graph + Kubernetes finalizers：设计 dispose/debt/scanner。
6. Temporal/Conductor compensation：设计 compensation admission 与 inverse debt。
7. ACP v2 cancellation：对照 v29 cancel/pending permission/foreground background。
8. MassTransit/NServiceBus outbox：完善 boundary failure matrix。

### 第三批：可选/后续

9. OSGi/ZIO Scope：生命周期与 finalizer 语义。
10. LangGraph/OpenAI Agents SDK：checkpoint/resume/cancel 细节。
11. pg_living_assertions：如果采纳 pg_agent_gate 的 assertion 思路，再单独评估。

---

## 10. 必须进一步核实的问题

### 10.1 pg_agent_gate

P0：

1. **PG 小版本兼容性**：v29 当前 scratch 验收钉在 PostgreSQL 18.4，而 pg_agent_gate 文档/CI强调 18.7 与 19.0；它能否在 exact 18.4 上通过完整 `make verify`？
2. **与 pgagent_wasm/pgrx 扩展共存**：两个扩展同时使用 executor/object access/function-manager hooks 时是否冲突？`shared_preload_libraries` 顺序是否改变安全语义？
3. **独立安全审计**：当前大量证据来自作者自己的 review/CI；是否有第三方审计或外部用户复现？
4. **审计事务边界**：proposal/execution 记录随调用者事务 rollback 丢失，只用 server log 补偿；这是否违反 v29“权威事实必须在 PG 表内”的要求？能否改成独立事务/无条件 WAL 证据？
5. **read-only/write-only 配置**：能否把 agent 配置成严格只读，或严格 proposal-only？`max_rows=0`、grant、allow_ddl=false 的组合语义需要实测。
6. **dry_run 数据泄露**：before/after 行可能含敏感数据；如何与 v29 公开 evidence 不得含敏感内容的要求协调？
7. **角色模型映射**：v29 插件不持有 PG 凭据；pg_agent_gate 要求 agent role session。如何让 host/capability  mediation 与 agent role 共存，而不是把凭据交给插件？
8. **pg_dump/restore**：agent 标记在 role/global 层面，`pg_dump` 不携带；这与 v29 restore epoch/evidence retention 的冲突如何处理？
9. **性能**：大 catalog、大 audit record、多并发 agent 下的成本；`cost.md` 明确空 record 与真实 schema 可能不同，需要本地 benchmark。
10. **pg_living_assertions 依赖**：是否必须引入？版本如何 pin？其 search_path/context 历史问题是否完全修复？

P1：

11. 是否能只使用其 verification/negative-test 思想，而不把 extension 放入生产关键路径？
12. `propose_and_commit` 与 v29 request key/idempotency 是否能对齐？
13. assertion 失败、dry_run rollback、commit 重验之间是否有 TOCTOU；TTL 与 snapshot/context digest 是否足够？
14. 是否支持 partitioned tables/foreign tables/generated columns/triggers 等 pg-agent 真实 schema 形态？
15. 如果未来 v29 是 trusted plugin 而非 hostile SQL agent，pg_agent_gate 的哪些强约束会过度拒绝正常任务？

### 10.2 RepoPrompt CE 六动词

P0：

1. **版本钉住**：V27 六动词最初参考的是哪个 RepoPrompt commit？当前 HEAD `35d3917` 与 2026-10 旧调查语义已有演进，v29 应固定参考版本还是跟踪 main？
2. **权威持久化边界**：哪些状态真正 durable，哪些只是 app 内存/projection？需要逐字段映射到 v29 PG 表。
3. **cancel 是否等 terminal publication**：旧调查说等到终态快照发布才返回；当前 captured cancellation 是否仍保证？需要在当前代码/测试中确认。
4. **steer delivery 与 v29 delivery enum 映射**：`steer_unconfirmed/delivered_unknown` 是否等同 `delivery_uncertain`；`provider_prompt_written` 是否算 accepted？
5. **key released/key spent**：v29 Request 是否已有同样语义？如果没有，是否需要在 envelope 中显式增加？
6. **interaction 一次性语义**：respond 消费后是否可 replay receipt？同 key 重试与同 interaction 重答如何区分？
7. **terminal publication exactly-once**：`commitID`、epoch CAS、successorKind 如何翻译成 PG 单事务？
8. **watch/manage/redaction**：v29 principal/capability 是否需要拆出 read-status、read-sensitive-prompt、steer/respond 三类权限？
9. **multi-target wait**：v29 是否需要 batch wait？如果需要，cursor 与 authorization 的 all-or-nothing 语义如何实现？
10. **provider-neutral 抽象**：哪些行为是 Codex/Claude/ACP 特有，哪些可作为 Provider Gateway 合同？

P1：

11. RepoPrompt 的 300s expired TTL 是否适合 v29？v29 的 expired handle 是否应该存在，还是所有历史都应可查询？
12. wake 挂账一次性投递是否会与 PG event cursor 重复？需要防止 wake 被误当权威事件。
13. `continuityGeneration` 是否有必要进入 v29？它解决的是“同会话延续 vs 新话题”的 UI/控制问题，还是多余复杂度？
14. RepoPrompt 的 transcript turn 与 v29 run/effect settlement turn 是否需要重新命名，避免再次混淆？
15. 当前 CE 代码量与演进速度很大，哪些文件应作为 frozen reference，而不是持续跟踪？

### 10.3 AG-UI

P0：

1. **1.0 spec 状态**：当前仓库同时有 `spec/1.0` 与 `spec/draft`；1.0 是否已正式冻结？哪些字段仍可能变？
2. **interrupt 与 v29 waiting interaction 的语义冲突**：v29 `respond` 不开新 epoch，而 AG-UI interrupt 通常 terminal 当前 run 并由下一 run resume；采用哪种映射？
3. **cancel 输入通道**：AG-UI 没有通用 cancel verb；v29 cancel 是否永远走 out-of-band authoritative API？stream close 是否只表示 consumer truncation？
4. **server-owned tool execution**：`ag-ui:tool-execution=server` 是否已是稳定约定，还是实现特定 metadata？
5. **resume 幂等与 v29 request_key**：`(threadId, interruptId, status, payload)` replay 规则是否足够，还是必须额外绑定 v29 request key？
6. **完整 messages/state 重传成本**：数据库 Agent 可能有大量 rows/evidence，不能每轮完整重放；如何用 digest/reference/paging？
7. **敏感数据**：before/after rows、schema、assertion detail 进入 messages/state 后会被客户端持久化；redaction/retention 谁负责？
8. **AG-UI stream replay 与 v29 cursor**：断线重连时是以 AG-UI transport replay 为准，还是重新从 v29 poll/cursor 构造 stream？
9. **terminal outcome 映射**：v29 的 `unknown/blocked_unknown` 没有 AG-UI 标准 outcome；应使用 error、custom outcome 还是 passthrough event？
10. **transport 选择**：SSE/protobuf/binary 哪个最适合 v29 API？是否需要双向 channel 或仅靠 control API + event stream？

P1：

11. AG-UI 的 subagent lifecycle 是否适合 Cordis child/fiber/episode 映射，还是会引入错误语义？
12. `StateSnapshot/StateDelta` 是否适合表达 database schema/catalog diff？
13. `TOOL_CALL_RESULT` content part 对表格数据的表达是否太弱；是否需要 custom database result part？
14. AG-UI 是否适合只作为外部 UI 兼容层，而内部 UI 仍用 v29 自己的 event model？

### 10.4 V24/G2 参考项目

1. OpenTofu destroy graph 的具体实现是否可从 state-only 输入构造，还是仍混入 config 语义？
2. Kubernetes finalizer 的 owner reference 级联删除与 Cordis pin/provider inverse 是否真正同构？
3. ZIO Scope finalizer failure aggregation 是否适合 compensation debt，还是过度函数式？
4. OSGi service dynamic rebind 是否与 v29 frozen pin 相冲突？哪些部分只能作为反面教材？

### 10.5 V25/G3 参考项目

1. DBOS checkpoint 与业务写同事务的边界是否可映射到 v25 boundary receipt？哪些字段值得复制？
2. Restate journal 是否记录 enough evidence 以支持跨 restore replay？还是只做 runtime 内部恢复？
3. Temporal activity retry policy 如何防止副作用重复？它与 v29 `send_uncertain` 禁止重发是否冲突？
4. MassTransit/NServiceBus outbox 的 ghost/zombie 矩阵是否能完整覆盖 process spawn/provider ACK loss，而不仅是 broker message？
5. pg_agent_gate 的 audit rollback 问题是否说明 v25 ledger 必须与调用者事务彻底解耦？

### 10.6 V27/G4 参考项目

1. RepoPrompt、ACP、AG-UI 对 cancel 的语义差异如何统一成 v29 cancel receipt/terminal outcome？
2. ACP foreground/background work 是否需要进入 v29？数据库 Agent 是否只有 foreground run？
3. LangGraph checkpoint-style resume 与 v29 event-sourced authority 是否冲突？
4. OpenAI Agents SDK 的 after_turn cancel 是否说明 v29需要 cancel mode，还是 v29应保持单一 cancel？
5. MCP/LSP cancellation 的 transport-specific 规则如何影响 v29 HTTP/SDK/MCP adapter？

---

## 11. 最终建议

### 对 pg_agent_gate

**值得深入研究。** 建议先不要作为 v29 必需依赖，而是完成一个小型验证 spike：

1. 在 exact PostgreSQL 18.4 scratch cluster 编译并运行其 `make verify`；
2. 与 pgagent_wasm  planned extension 共存 smoke；
3. 抽出 negative vectors，尤其是 `set_config`、startup params、SECURITY DEFINER、writing CTE、nested utility、dry_run/commit settings drift；
4. 评估是否能把 audit record 改成满足 v29 evidence retention 的形式；
5. 只有在数据库写 Agent 成为明确目标后，才设计 `db.write.*` capability addendum。

### 对 RepoPrompt CE

**继续作为六动词首要参考，但要冻结抽象，不追实现细节。**

建议形成一份 `v29-six-verbs-repoprompt-derived-invariants` 合同，至少覆盖：

- exact interaction respond；
- cancel receipt；
- steer delivery/key spent；
- terminal publication + successor；
- wait wake reason；
- stale/out-of-order liveness rejection；
- manage/watch/redaction 权限分层。

### 对 AG-UI

**有用，但只放在 L4 adapter。**

建议先做协议映射纸面设计，不急着实现。必须先裁决 interrupt/resume 与 v29 waiting interaction 的冲突，以及 cancel/unknown 的 outcome 映射。

### 对 v29 总体

最重要的架构纪律仍是：

```text
AG-UI 负责“如何展示/交互”；
六动词负责“如何控制 session/run”；
pg_agent_gate 负责“数据库如何裁决 SQL”；
V25 负责“外部副作用如何入账与对账”；
Cordis 负责“插件生命周期如何组合与撤销”。
```

这五者不能互相冒充。只要把边界守住，pg_agent_gate、RepoPrompt CE 和 AG-UI 都能对 v29 产生实质帮助。
