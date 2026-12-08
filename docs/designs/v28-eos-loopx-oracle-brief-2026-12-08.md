# V28 Native EOS × LoopX Macro Control — Oracle Decision Brief

日期：2026-12-08
性质：**设计裁决输入，不是实施授权**
目标仓库：`/Users/wxl/Projects/pg-agent`
参考仓库：`/Users/wxl/Projects/loopx-pgembed`、`/Users/wxl/Projects/eos`

---

## 1. 用户目标与真实问题

用户希望在 pg-agent 的数据库 agent 环境中，原生实现一套 EOS（Epic Operating System）开发协议，作为 V24/V25/V26/V27 之后的 V28。

目前讨论中出现过两种架构表述：

1. **Native EOS 为主体**：EOS 是 V28 的产品形态，借鉴 LoopX 的 quota、monitor、lease/fence、settlement 机制。
2. **LoopX 式 Macro Kernel + EOS Profile**：先造通用宏控制内核，再把 EOS 作为第一个开发领域应用。

用户随后明确指出：LoopX 和 EOS 单独都能完成宏观开发管理，二者不是互相必需。因此本 brief 要求 Oracle 裁决的不是“如何把两个系统拼起来”，而是：

> **对 pg-agent 的既定目标，V28 到底应该以什么为产品身份和架构基座？LoopX 是必要基础、可选参考，还是应排除？EOS 应是主体、Profile，还是独立应用？**

---

## 2. 已确认的调查事实

### 2.1 LoopX 当前实现

- 当前 checkout 是 **Markdown/JSONL 文件控制面 + 纯函数状态机/结算代数**，不是 PG 控制面。
- Goal/Todo 状态主要在 Markdown；event/rollout/run index 在 JSONL。
- task lease 是 per-goal JSON 文件 + POSIX `flock`。
- scheduler state 是 JSON 文件。
- quota spend 通过扫描、追加 `runs/index.jsonl` 完成。
- PG 迁移主要是设计和 migration bridge；`promotion_allowed` 仍为 `False`，canary `write_path="disabled"`。
- 已实现且有测试覆盖：
  - Todo lifecycle；
  - claim/lease/fence；
  - user gate / decision scope；
  - capability gate；
  - quota 状态机；
  - monitor/quiet no-spend；
  - typed TurnEnvelope；
  - validation → writeback → spend settlement 代数；
  - successor/replan/self-repair；
  - host adapter 边界。
- LoopX focused tests：187 passed（由本次调查子 agent 实际运行）。

### 2.2 EOS 当前实现

- EOS 是 **Git 版本化 Markdown/YAML + POSIX 文件锁** 的开发治理系统。
- Card 是 Markdown + YAML front matter。
- `claim_card` 在 `flock` 下检查 `claim_epoch`、`owns_paths`、暂停、配额、跨 epic 冲突。
- `reclaim_card` 通过递增 `claim_epoch` 回收。
- evidence 在完成时计算 SHA-256。
- checkpoint 是 render + validate + stamp STATE.md。
- board/presence/reservation 在 gitignored `.eos-board/`，仍依赖本地文件锁。
- 核心 worktree adapter 仍 disabled。
- EOS 最强的是开发领域语义：
  - Epic/Spec/Card/DAG；
  - owns_paths；
  - acceptance/evidence hash；
  - append-only decision；
  - cold-eye/align/stale；
  - worktree/branch 纪律；
  - human pause/approval；
  - rule conflict lint。

### 2.3 pg-agent 当前基础

- V24 已是可运行执行内核；M2 已实现 session binding/commands，schema 从 10 表扩展到 12 表。
- V24 `advance` 是执行域唯一领域写口。
- V27 目前是设计和实施计划，尚未形成完整 runtime；它负责公共 session API 和瞬态协调，不拥有第二套持久状态机。
- V25 是事务外执行核心，当前主要是 Rust core/reference owner；生产 PostgreSQL adapter 尚未完成。
- V26 W9 已完成 spike-only 裁决；D1–D5 integration debt 未关闭，不能把 spike schema 当生产实现。
- pg-agent 已有原生长期运行设计 brief，明确要求：不 import/shell out LoopX，长期运行能力必须内建。

---

## 3. 不可协商的约束

1. **PG 是原生 EOS 实时状态的权威。**
2. **Git 是代码、正式设计文档、评审和审计工件的权威；`_eos/` Markdown 只能是 PG 的导出投影。**
3. **V24 `advance` 仍是 run/effect/claim/receipt 等执行域唯一写口。**
4. **V28 不直写 V24 表，不直接调用 provider/Git/test/process。**
5. **V28 通过 V27 SessionAPI 创建和观察 session/run。**
6. **外部 IO 不进数据库事务；unknown 不自动重试。**
7. **不建第二套 worker/queue/scheduler/effect claim。**
8. **V28 可以有宏控制写口，但必须与 V24 执行域分离，通过 DispatchIntent/receipt 连接。**
9. **gnomon 不是 V28 核心依赖；只有结构化 spec draft 需要字段级分支合并时才可选。**
10. **V26 不是 V28 前置依赖；它是后续可替换 workflow executor。**

---

## 4. 待裁决的架构选项

### 选项 A：Native EOS 为主体

```text
V28 Native EOS
  ├─ Epic/Spec/Card/DAG
  ├─ Decision/Gate/Evidence
  ├─ Ownership/PathClaim
  ├─ Quota/Monitor/Schedule/Settlement（借鉴 LoopX）
  └─ V27/V24/V25/V26 Adapters
```

- EOS 是 V28 的产品身份。
- LoopX 只是机制参考，不是运行时依赖。
- 不要求存在独立 LoopX Kernel。
- 未来如需泛化，再从 Native EOS 抽取 Macro Kernel。

### 选项 B：LoopX 式 Macro Kernel + EOS Profile

```text
V28 Native Macro Control
  ├─ Generic Goal/WorkItem/Ownership/Grant/Quota/Monitor/Settlement
  └─ EOS Development Profile
       Epic/Spec/Card/Decision/Gate/Evidence
```

- V28 是通用宏控制平台。
- EOS 是第一个领域 Profile。
- 更适合未来还要做 research/ops/CRM 的情况。
- 风险是概念更多、迁移更重、EOS 产品身份被稀释。

### 选项 C：EOS 独立 PG 原生实现，不借鉴 LoopX

- 只保留 EOS 的 Epic/Card/claim/evidence/checkpoint 模型。
- 自行补 quota/monitor/settlement。
- 最简单，但会重复造很多 LoopX 已经验证过的机制。

### 选项 D：LoopX 单独作为 V28，不引入 EOS

- 通用宏控制能力完整。
- 开发体验需要额外补 Epic/Spec/Card、Git 导出、cold-eye 等。
- 与用户“原生 EOS”目标不完全一致。

---

## 5. 两种融合方案的核心模型

### 5.1 如果选 A：Native EOS

- Epic、Card 是一等领域对象。
- WorkOwnership 对应 EOS claim。
- PathClaim 对应 owns_paths。
- GateResult 对应 acceptance/checkpoint。
- EvidenceRef 对应 evidence hash。
- Quota/Monitor/Settlement 是 EOS 内部能力，不要求独立 LoopX 层。

### 5.2 如果选 B：Macro Kernel + EOS Profile

- Epic = Goal(kind=development_epic) + EpicProfile。
- Card = WorkItem(kind=dev_card) + CardProfile。
- Claim = Ownership + PathClaim。
- Gate = 通用 AcceptancePolicy + EOS GateResult。
- EOS Card 状态是 WorkItem + Ownership + GateResult 的投影，不维护第二份可写 status。

---

## 6. 需要 Oracle 回答的问题

1. 对用户明确提出的“pg-agent 原生 EOS”目标，A/B/C/D 哪个最合适？请给出 verdict 和理由。
2. LoopX 对 V28 是**必要基础**、**可选机制参考**，还是**应排除的依赖**？
3. EOS 应该是 V28 的**主体**、**Profile**，还是**独立应用**？
4. 如果选 A，哪些 LoopX 机制必须内建，哪些可以推迟？
5. 如果选 B，如何避免 Epic/Card 与 Goal/WorkItem 双状态、双 scheduler？
6. V28 与 V27 的边界在哪里？V27 是否应继续叫“公共控制面”，还是应收窄为“Session Control Plane”？
7. V28 宏事务与 V24 执行事务如何连接？DispatchIntent 方案是否足够？
8. PG 权威与 Git 导出/import 的边界如何设计才不会双写？
9. gnomon 是否应进入 V28？如果进入，限定在什么范围？
10. 最小可验收 V28 应该是什么？给出第一个 vertical slice 和 kill criteria。
11. 哪些当前 LoopX/EOS 实现细节**不应**照搬？
12. 请给出推荐的模块、数据模型、状态机、API、事务协议、迁移路线和验收 gate。

---

## 7. 请求的 Oracle 输出格式

1. **总裁决**：Accept / Modify / Reject，以及推荐选项。
2. **架构图**：V28 与 V24/V25/V26/V27 的关系。
3. **领域模型**：核心对象、状态机、唯一权威。
4. **API 与事务协议**：命令、receipt、DispatchIntent、settlement。
5. **EOS 映射**：Epic/Spec/Card/Claim/Gate/Evidence/Decision 如何落库。
6. **LoopX 借用清单**：必须借、可选借、明确不借。
7. **Git/gnomon/EGM/LoopX adapter 边界**。
8. **实施阶段与验收 gate**。
9. **主要风险与反对意见**。
10. **第一里程碑**：可执行、可证伪、最小闭环。

---

## 8. 必要上下文文件

### pg-agent

- `docs/designs/v24-kernel-boundary-refactor-2026-12-08.md`
- `docs/designs/v27-session-control-runtime-2026-12-08.md`
- `docs/plans/v27-session-control-runtime-2026-12-08.md`
- `v24/kernel/README.md`
- `v24/kernel/contracts.py`
- `v24/kernel/m2_migration.sql`
- `docs/designs/v25-external-execution-core-design-2026-12-06.md`
- `v26/w9/README.md`
- `v26/integration-debt.md`
- `docs/analysis/v26-native-long-running-agent-oracle-brief-2026-11-17.md`

### LoopX

- `docs/architecture.md`
- `docs/state-interaction-model.md`
- `docs/quota-allocation.md`
- `docs/plans/loopx-on-pgembed-architecture-decisions.md`
- `loopx/control_plane/quota/should_run.py`
- `loopx/control_plane/effect_program.py`
- `loopx/control_plane/work_items/task_lease.py`
- `loopx/control_plane/todos/contract.py`
- `loopx/control_plane/work_items/interaction_contract.py`
- `loopx/control_plane/runtime/event_store_migration_bridge.py`

### EOS

- `docs/ARCHITECTURE.md`
- `instructions/EOS_AGENT_RULES.md`
- `docs/handbooks/EOS_BEST_PRACTICES_HANDBOOK.md`
- `framework/epic.py`（重点：Card 模型、claim、reclaim、evidence、checkpoint）
- `framework/claim_store.py`
- `framework/eos_board.py`
- `framework/eos_orchestrator.py`
- `framework/eos_rules_lint.py`

---

## 9. Oracle 应避免的误判

- 不要因为 LoopX 有 PG 迁移文档就认为它已有 PG 生产实现。
- 不要因为 EOS 是文件系统就认为它不适合作为产品模型；V28 可以在 PG 中重建同一语义。
- 不要把 V26 spike 代码当生产底座。
- 不要把 V27 的 session 控制与 V28 的 macro 控制混为同一层。
- 不要默认“LoopX + EOS 必须融合”；用户已经明确两者单独都可行。
- 不要把 gnomon 当作 EOS 的必要存储基础。
- 不要为了通用性过早引入 research/ops 等领域；先服务用户明确的 Native EOS 目标。
