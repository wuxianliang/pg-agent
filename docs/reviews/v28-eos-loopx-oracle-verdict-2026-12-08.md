# V28 Native EOS × LoopX — RepoPrompt Oracle 裁决记录

- 日期：2026-12-08
- Oracle：RepoPrompt CE，chat `untitled-chat-070A7C`
- 模式：chat
- 输入 brief：`docs/designs/v28-eos-loopx-oracle-brief-2026-12-08.md`
- 输入 context digest：`docs/designs/v28-eos-loopx-oracle-context-2026-12-08.md`
- 原始导出：`prompt-exports/oracle-chat-2026-12-08-224512-untitled-chat-070a7c-bdfd.md`
- 性质：**设计裁决，不构成实施授权**

以下为 Oracle 返回的完整裁决正文。

---

# V28 设计裁决：Native EOS 为主体，LoopX 仅作机制参考

**裁决性质：设计裁决，不构成实施授权。**

## 1. 总裁决

**裁决：Modify A。** 推荐采用 **Native EOS** 作为 V28 的产品身份和架构基座：Epic、Spec、Card、Claim、Gate、Evidence、Decision 等开发治理概念是一等领域对象；运行时权威状态存于 PG。

LoopX **不是必要基础，也不是运行时依赖**；它是可选的机制参考。只借用经得起边界审查的 quota eligibility、fencing、typed receipt、settlement 等语义，不移植 LoopX 的存储、scheduler 或通用 Goal/Todo 模型。**不建设独立的 LoopX 式 Macro Kernel，也不先抽象出通用 Profile 框架。**

| 选项 | 裁决 |
|---|---|
| **A：Native EOS 为主体** | **推荐，作边界修订后接受。** EOS 语义为核心，PG 为运行时权威；LoopX 只提供可选机制参考。 |
| B：Macro Kernel + EOS Profile | 当前不选。过早引入通用模型，增加双重概念和状态映射风险，稀释 Native EOS 目标。 |
| C：EOS 独立实现、不借鉴 LoopX | 不选。会错过可直接参考的 fencing、quota eligibility 和 settlement 语义，但不因此引入 LoopX 依赖。 |
| D：LoopX 单独作为 V28 | 拒绝。与用户明确的 Native EOS 目标不符。 |

**EOS 是 V28 主体，不是 Profile，也不是 PG 外的独立应用。**

---

## 2. 架构图与 V24–V27 边界

```text
用户 / CLI / UI
      │
      ▼
V28 Native EOS
  ├─ PG 中的 EOS 宏观控制状态及唯一写口
  ├─ Card / Claim / Gate / Evidence / Quota
  └─ DispatchIntent / execution receipt
      │ 提交事务后，经 V27 SessionAPI 调用和观察
      ▼
V27 Session Control Plane
      │ session-aware commands
      ▼
V24 执行内核
  └─ run / effect / claim / receipt 等执行域状态
```

- **V24**：执行域唯一写口仍为 `advance`。V28 不直写 V24 表、不直接创建或修改执行域状态。
- **V27**：定位收窄为 **Session Control Plane**，负责 `start/poll/wait/cancel/steer/respond` 等 session API。它不持有 Epic/Card/Quota 等宏观权威状态。V27 当前仍是设计和实施计划；真实闭环必须等对应 SessionAPI 可用并验收。
- **V25**：当前主要是 Rust core/reference owner，生产 PostgreSQL LedgerPort adapter 尚未完成。它不是 V28 的前置依赖，也不能假定已经提供生产执行链路。
- **V26**：不是 V28 前置依赖。W9 是 spike-only，D1–D5 integration debt 未关闭；之后可作为可替换 workflow executor 候选，不能把 spike schema 当生产底座。
- **V28**：可以有宏控制写口，但与 V24 执行域分离，只通过 `DispatchIntent` 和 receipt 连接。不建第二套 worker、queue、scheduler 或 effect claim。

---

## 3. 领域模型、状态机与唯一权威

### 3.1 权威划分

| 内容 | 权威 |
|---|---|
| Epic、Card、Claim、Gate、Quota、DispatchIntent、运行时 Decision 等控制状态 | **PG / V28** |
| 代码、正式设计文档、评审和审计工件 | **Git** |
| `_eos/` Markdown | PG 状态的**单向导出投影**，不得作为第二个可写权威 |
| 运行结果 | V24 执行域；V28 通过 V27 观察并保存关联 receipt |

V28 中的 evidence 记录保存引用、摘要、绑定对象和验证结果；实际文件内容仍由 Git 或对应工件存储权威。PG 状态与 Git 工件发生不一致时，应标记 stale 并重新验证，不能静默择一覆盖。

### 3.2 建议的核心对象

- **Epic**：开发目标、暂停/审批策略及汇总进度。
- **Spec**：结构化需求与验收约束；Spec 修改应有版本与审查记录。
- **Card**：工作单元，包含依赖、stage、lane、`owns_paths`、gate 和 evidence 规则。
- **Claim / PathClaim**：Card 的执行所有权及路径冲突保护；保存递增的 fencing epoch。
- **Decision**：追加式决策记录，保留 actor、原因、范围、时间和关联版本。
- **GateResult / EvidenceRef**：验收结果与证据引用、hash、来源及对应执行 receipt。
- **QuotaReservation / Settlement**：预算预留、最终结算及可审计关联。
- **DispatchIntent / ExecutionReceipt**：V28 宏观控制与 V27/V24 执行之间的协议对象。

### 3.3 建议状态机

这些是 V28 的设计建议，不表示 EOS 当前实现已经采用同一套状态名称。

- **Card**：`proposed → ready → claimed → in_progress → review → done`；可进入 `blocked`、`deferred`、`dropped`、`moved`。Gate 未通过或必要证据缺失时，不得转为 `done`。
- **Claim**：有效 claim 有 owner、`claim_epoch`、有效期和关联执行身份。reclaim 必须递增 epoch；旧 epoch 的写入一律拒绝。租约到期本身不等于已安全完成回收。
- **Gate**：`pending → pass / fail / waived`。waive 必须由具备权限的显式决策产生，并记录审计信息。
- **DispatchIntent**：`created → reserved → submitted → running → receipt_pending → settled`，并允许明确的 `failed`、`cancelled`、`unknown/reconcile_required` 分支。超时不等于失败。
- **Epic**：至少支持 active、paused、completed 等宏观状态；paused 时关闭自动 dispatch 权限，保持 no-spend。

Claim、dispatch 和 gate 是不同状态维度；不能把“run 成功”“Card 完成”“验收通过”合并成一个状态。

---

## 4. API 与事务协议

### 4.1 V28 命令接口

建议先按领域命令定义接口，不在本裁决中指定具体 SQL 或 REST 形式：

- `create/update Epic, Spec, Card`：带版本及权限校验。
- `claim / renew / release / reclaim Card`：使用 CAS 和 fencing epoch。
- `pause / resume / decide`：记录不可覆盖的决策事件。
- `evaluate_dispatch`：纯决策检查，返回 eligibility、拒绝原因、预算与所需权限；不产生 spend。
- `dispatch`：创建并提交 DispatchIntent。
- `observe / reconcile`：通过 V27 SessionAPI 查询执行状态；不把 timeout 自动判为失败。
- `attach_evidence / accept_gate / reject_gate / checkpoint`：显式写入证据、验收与 checkpoint 结果。
- `export_eos`：从 PG 生成 `_eos/` 投影，不反向同步。

### 4.2 宏观控制与执行的两阶段协议

1. **V28 PG 事务内**：校验 Card 版本、claim owner/epoch、PathClaim、Gate 和配额；创建唯一的 `DispatchIntent`；为预算做 reservation；将 Card/claim 与本次执行尝试绑定。
2. **提交后**：调用 V27 SessionAPI。V28 不在 PG 事务内调用 provider、Git、test 或 process，也不直接调用 V24 内部写口。
3. **观察执行**：用稳定的 intent/idempotency identity 经 V27 查询 session/run。V24 执行状态由 V24 管理。
4. **记录 receipt**：receipt 以幂等方式写入 V28，并核对 Card、claim epoch、执行 identity 和 intent。执行成功不自动使 Card 完成。
5. **验收和 settlement**：满足 Gate 与 evidence 要求后才允许 Card 完成；quota 以确定的执行 receipt 结算。确定未启动时才可释放 reservation。
6. **Unknown**：若调用结果不确定，保留 `unknown/reconcile_required`，不自动重试、不重复扣费；通过同一 identity 查询或人工 reconcile。不能确认结果时，不得伪造失败 receipt 或释放占用。

V28 对自己的 PG 状态可以提供事务原子性；V28、V27、V24、Git 之间**不假设存在跨系统原子事务**。DispatchIntent 和 receipt 用于显式管理这一事实。

---

## 5. EOS 映射

| EOS 概念 | V28 建议映射 |
|---|---|
| Epic | PG 中的 Epic；承载宏观状态、开发策略、暂停与汇总。 |
| Spec | PG 中版本化的结构化约束及验收定义；正式文档仍由 Git 权威。 |
| Card | PG 中的一等 Card；EOS 状态为唯一可写状态，不另维护 Goal/Todo 状态。 |
| Claim / `owns_paths` | PG Claim 与 PathClaim；通过 epoch、CAS 和路径冲突检查防止陈旧写入及并发重叠。 |
| Gate / checkpoint | PG 中的 GatePolicy、GateResult、checkpoint 记录；验收命令及外部验证须经有边界的执行路径取得 receipt。 |
| Evidence | PG 中的 EvidenceRef、hash、来源、Git HEAD/执行 receipt 关联；工件本体仍按其存储权威读取。 |
| Decision | PG 中追加式 Decision；正式设计、评审和审计材料仍需关联到 Git。 |
| Board / presence / reservation | 不照搬文件版 board。首个 slice 不要求跨 session message board；如后续需要，应明确区分临时 presence 与权威 claim。 |

---

## 6. LoopX 借用清单

### 必须内建的机制

1. **纯 eligibility 决策**：资格评估与写状态/扣预算分离；paused、权限不足、health 不满足等情形明确拒绝。
2. **Claim fencing**：owner、epoch、expected version、执行 identity 校验；陈旧执行不能继续写入。
3. **Typed intent/receipt 与 settlement**：每个结果有可核对 identity；失败短路，不重复结算。
4. **No-spend monitor 语义**：监控或 eligibility 检查本身不产生 quota spend；暂停时关闭自动权限。
5. **幂等与 unknown 处理**：未知结果必须 reconcile，不自动重跑可能已产生外部效果的操作。
6. **最小 quota reservation**：至少能在 dispatch 前预留、在确定结果后结算或释放，并避免重复计费。

### 可选、应推迟的机制

- 多维 quota、动态优先级和复杂公平调度。
- 通用 Goal/Todo 抽象、自我修复、自动 successor/replan。
- 多 agent 的自主 scheduler、自动 cadence 与大规模 monitor orchestration。
- 面向 research/ops 等领域的通用宏控制 Profile。

EOS 需要明确预算和执行资格，但首个版本应实现最小、可审计的预算约束；不应以“借鉴 LoopX”为由引进通用调度平台。

### 明确不借

- Markdown/JSONL 作为 PG 控制状态的权威。
- JSON 文件 lease、POSIX `flock`、扫描追加 run index。
- LoopX migration bridge 的 promotion 机制或“已有 PG 控制面”的假设。
- LoopX 的通用 Goal/Todo 双层模型作为 EOS 的底层可写状态。
- 第二套 scheduler、queue、worker 或 effect claim。

同理，不照搬 EOS 当前的文件锁、gitignored board、disabled worktree adapter 作为生产并发基础。

---

## 7. Git、gnomon、EGM 与 LoopX adapter 边界

- **Git**：保存代码、正式设计、评审与审计工件。`_eos/` 仅由 PG 单向导出；不得建立 PG 与 Markdown 双写同步。若外部 Git 变更要影响运行时状态，必须经过显式验证/决策命令并记录版本或 commit 关联；这不构成 `_eos/` 反向导入。
- **gnomon**：不是 V28 核心依赖。只有结构化 Spec draft 确实需要字段级分支合并时才可选用；不能成为权威存储、执行协调器或运行时前置条件。
- **EGM**：所给 brief/context 没有赋予 EGM 运行时权威或必需集成角色。因此它不进入关键控制路径；若作为证据或分析消费者使用，也只能提供可审计输入，不能绕过 V28 Gate 或修改 V28/V24 权威状态。
- **LoopX**：只作为概念、机制和测试向量的参考边界；不 import、不 shell out、不作为运行时服务，也不把其文件状态投影成 V28 权威。
- **外部 IO**：V28 不直接调用 provider、Git、test 或 process。未来如需获取这些结果，应走明确的执行边界并返回 typed receipt；不得把外部 IO 放进数据库事务。

---

## 8. 实施阶段与验收 Gate

这是一条**后续规划建议**，不是开工授权；每阶段需独立批准。

1. **合同冻结**：明确 V28 命令、状态、PG/Git 权威、DispatchIntent/receipt identity、unknown 和 settlement 规则。
   **Gate**：不存在第二个可写 Card 状态；不得依赖 V26 spike 或 LoopX runtime。
2. **宏观域 schema 与状态转换**：Epic/Card/Claim/PathClaim/Decision/Gate/Evidence/Quota 最小模型，包含版本 CAS 与 fencing。
   **Gate**：并发 claim 冲突、陈旧 epoch 拒写、pause/no-spend、幂等命令测试通过。
3. **V27/V24 接口合同测试**：先验证 SessionAPI 的 start/observe/cancel/reconcile 与 V24 M2 的关系。
   **Gate**：V28 不直写 V24 表；unknown 不会自动重复执行；V27 不持有宏观 EOS 权威。
4. **单 Card 闭环**：从 claim、dispatch、V24 执行、receipt、Gate/evidence 到 settlement 和 `_eos/` 导出。
   **Gate**：重复提交不重复执行或扣费；成功执行但 Gate 不通过时 Card 不得完成。
5. **扩展能力**：多 Card、复杂 quota、monitor cadence、可选执行器适配。
   **Gate**：每项新增能力必须证明不引入第二套 worker/queue/scheduler，且 V26 仅在 integration debt 关闭后评估。

---

## 9. 主要风险与反对意见

- **“先做通用 Macro Kernel，未来更灵活”**：当前没有足够多的目标领域支撑抽象成本；B 会引入 Goal/WorkItem 与 Epic/Card 的映射和双状态风险。先让 Native EOS 的权威边界稳定。
- **“EOS 已有完整文件模型，可以直接迁移”**：领域语义值得保留，但文件锁、Markdown 状态权威与 PG 实时权威不兼容，不能照搬存储和并发实现。
- **“LoopX 有 PG 迁移设计，可以作为底座”**：context 明确显示当前控制面仍以文件为主，`promotion_allowed=False`、write path disabled。不能把迁移桥误判为生产 PG 控制面。
- **“V27/V24 都已可直接接通”**：V24 M2 已实现，但 V27 仍是计划。没有可验收的 V27 SessionAPI 时，不能宣称真实执行闭环已经具备。
- **“外部调用超时就重试”**：可能重复产生外部效果和费用。必须保持 unknown 并 reconcile。
- **“PG 与 Git 可以互相同步”**：双向自动同步会制造双权威。PG 负责运行时控制状态；Git 负责正式内容与审计工件；`_eos/` 只导出。
- **“quota/monitor 必须带 autonomous scheduler”**：不成立。首个版本只需 eligibility、预算约束和 no-spend monitor 语义；不需要另建 worker 或 scheduler。

---

## 10. 第一里程碑：单 Card、一次 dispatch、一次验收

建议的最小闭环是：

1. 在 PG 创建一个 Epic 和一个带 `owns_paths`、Gate 与 evidence 要求的 Card。
2. agent 原子 claim Card，验证竞争 claim、epoch fencing 和过期 claim reclaim。
3. V28 创建唯一 `DispatchIntent` 并预留预算；提交后通过 V27 SessionAPI 启动并观察一次 session/run。
4. V24 执行域通过既有执行写口推进；V28 只从 V27 观察结果并记录 receipt。
5. 验证 Gate 和 evidence；满足要求后结算 quota、完成 Card，并生成 `_eos/` 导出。
6. 覆盖重复请求、陈旧 claim、pause/no-spend、超时 unknown、失败 receipt、执行成功但 Gate 失败等负向用例。

**可证伪的 kill criteria：**

- 无法在不直写 V24 表的前提下创建和观察执行；
- V27 无法以稳定 identity 支持重复请求后的查询/reconcile，且只能靠自动重试处理 unknown；
- Card 状态必须同时写入 PG 和 Markdown 才能运行；
- claim/path 冲突不能在 PG 权威内可靠 fencing；
- 要完成最小闭环就必须另建一套 worker、queue 或 scheduler；
- 方案必须依赖 V26 spike schema 或 LoopX 文件 runtime 才能成立。

如果任一条件成立，应暂停该闭环并重新裁决接口或边界，而不是以“先实现再补权威性”继续推进。
