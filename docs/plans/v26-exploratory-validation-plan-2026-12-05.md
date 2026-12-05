# v26 探索性验证计划 —— pgwasm + pg_cordis 多语言插件系统可行性

日期：2026-12-05 · 状态：**提议稿，待 owner 批准；批准前不写代码** · 性质：**路线变更**（改变 v26 的范围与目标，不改变已冻结的 Z 线合同）
取代范围：`docs/plans/v26-roadmap-index-2026-12-03.md` §3–§4 的 A/C/D 首发范围（该文件保留，作为 Z 线执行记录与延后 plan 的索引）
上游事实：Z0–Z5 全部 gate PASS（Z2 CBOR、Z3 Rust+wasmtime/pgrx、Z4 coarse epoch + fuel mandatory、Z5 事务边界 v0-draft）

---

## 0. 一句话

**v26 不再交付 agent 底座，只回答一个问题：`pgwasm` + `pg_cordis` 组成的多语言插件系统，在 PostgreSQL 的事务、崩溃、并发语义下可行不可行。** 产出是**裁决、合同、证据与失败清单**，供正式版（从零整合 V24+V25+V26）参考；试验代码本身是消耗品。

这条改动直接推出的三件事：

1. **B 线（DuckDB / CAD 检索层）移出 v26**——它与「插件系统可行性」无因果关系；
2. **D 线只保留 D1**（Swift wasm 天花板）——多语言命题需要第二个语言载体来证伪；
3. **A/C 线的 43 个 plan 收敛到 10 步**，且端到端闭环提前到第 7 步，而不是第 40 个 plan 之后。

---

## 1. 可行性的命题与反证

探索性项目的失败模式是「验证了组件，没验证系统」。所以先把命题写成可证伪的形式。**任一命题被证伪，v26 就产出否决结论并停止加码——否定是成功产出。**

| # | 命题 | 反证条件（出现即判不可行） |
|---|---|---|
| **P1** | 受信纯计算 body 可以在 PG 库内被加载并执行，且**每步/每 attempt 不共享可变 guest 状态** | 无法证明 fresh instance；或跨 step 观察到 guest 内存/句柄污染 |
| **P2** | 引擎故障不会杀死 backend：trap / ERROR / cancel 之后 backend 存活且可继续服务 | 任一类故障后 backend 崩溃或残留不可清理 |
| **P3** | 组合面的权威在 PG 行内可证明：并发下无旁路写、逆账本可精确回放 | 出现能绕过权威行锁的写入路径；或逆回放无法只回收自己的贡献 |
| **P4** | **至少两种不同语言**的 body 能共享同一 ABI 并被同一引擎装载执行 | 第二种语言无法产出可装载 component，或 ABI 不兼容 |
| **P5** | 崩溃后从 PG 行恢复：不重复效果、不丢逆、不把 unknown 当失败重试 | 任一崩溃窗口产生重复效果或丢失逆 |

**可行性的最小证据 = P1–P5 各自至少一条正向证据 + 一条对抗向量。** 不需要覆盖全部故障矩阵，但每条命题的对抗向量必须真的跑过。

---

## 2. 范围

### 2.1 在范围内

| 步 | 内容 | 对应旧 plan |
|---|---|---|
| W2 | 制品信任链 + execute_step 最小纵切 | C1-lite / C2 |
| W3 | 错误防火墙 + 预算 | C3 / C4-lite |
| W4 | fiber registry 权威写锁 + 逆账本 | A1 / A2a |
| W5 | 退役 + 逆回放 | A4c-lite |
| W6 | 双语言 body 载体 | D1 + 第二语言 |
| W7 | 端到端 fiber 链（含 pin 绑定与落账） | A8-lite |
| W8 | 崩溃矩阵 | A11a-lite |

### 2.2 明确移出（进正式版 backlog）

A3/A5–A7/A9/A10/A11b（准入裁决、acquisition、teardown-release、公平扫描、全量崩溃回归）、C5–C9（query-log 持久化、golden vector CI、query import、capability 传播回归）、**B1–B7 全部**、D2/D2.5/D3/D4/D5、daemon process body、事件四模式、P2 确定性重放、P3 语言梯队、broker/HMR/声明式管理面。

移出项不在 v26 立项，也不再讨论其实现细节；它们的问题清单进 `v26/integration-debt.md`（W0 产出），正式版从问题清单开始。

### 2.3 探索性代码的身份

所有 W 步代码都在 `v26/w<n>/` 下，遵循 Z3 已确立的三条边界：

- **不是生产代码**：`spike code does not automatically become production C1 code`；
- **不构成 C1 实现批准**（Q2 仍未裁决），也不构成 A 线生产验收；
- 每条证据结尾必须写「本证据**不**授权什么」。

---

## 3. 工作流纪律（每一步都遵守）

### 3.1 两步法

```
Step Wn:
  ① Deep Plan   → 产出该步的实施计划 + 证据设计 + 反证向量清单（先于任何代码）
  ② Orchestrate → 按计划分派子任务实施；每个子任务有独立路径所有权
  ③ Gate        → run_checks exit 0；conformance matrix + deviation ledger + README
  ④ Commit      → 逐路径 git add，单次提交（AGENTS.md 既有纪律，禁 git add -A）
```

两条工作流分别对应 RepoPrompt 的 **Deep Plan** 与 **Orchestrate**：前者只产出计划文档，不允许改代码；后者按计划分派子任务，子任务不得编辑共享脚手架（沿用 Z3 的边界约定）。每步的 Deep Plan 产出落盘为 `docs/plans/v26-w<n>-*-plan-2026-mm-dd.md`，Orchestrate 的执行证据落 `v26/w<n>/`。

- **Deep Plan 先于代码**：计划里必须回答该步的「命题 / 反证向量 / 不授权边界」三问；答不出来就退回上一步补证据。
- **Orchestrate 的路径所有权**：每个 W 目录由该步独占；跨目录文件（`v26/README.md`、`v26/integration-debt.md`）由先建者写骨架，后者只追加自己的小节。
- **并行**：W2 / W4 / W6 可在 W1 之后同时开；每条 lane 的 Deep Plan 独立出，不共享 scratch 文件。

### 3.2 每步的固定交付物

```
v26/w<n>/
├── README.md              # 命题、边界、运行方式、证据索引
├── run_checks.py          # gate，exit 0 = pass
├── evidence/              # 机器可读证据（json），不写人类叙事
└── <实施代码>

docs/reviews/v26-w<n>-conformance-matrix-2026-mm-dd.md   # 逐条命题 × 证据
docs/reviews/v26-w<n>-deviation-ledger-2026-mm-dd.md     # 偏差与未覆盖项
```

### 3.3 证据四态（沿用 Z 线口径）

`pass / fail（有效否决证据）/ not-applicable（有证据的不适用）/ missing`。**只有 missing 算未过**；凭可复现证据否决候选，是成功的产出。

---

## 4. 阶段表

| 步 | 目标 | 证伪条件 | 前置 | 规模 |
|---|---|---|---|---|
| **W0** | 范围冻结：改 README 目标；提交 Z4 九件；建 integration-debt；旧 roadmap 标 superseded | — | — | S |
| **W1** | 可行性命题与证据设计（纯文档，无代码） | 命题无法写成可证伪形式 | W0 | S |
| **W2** | 制品信任链 + `execute_step` 零 import 纵切；fresh instance 实证 | P1 反证成立 | W1 | L |
| **W3** | 防火墙（trap/ERROR/cancel）+ 预算（fuel 强制、帽 fail-closed） | P2 反证成立 | W2 | M |
| **W4** | registry 权威行锁 + 逆账本 LIFO/身份 + 并发对抗 | P3 反证成立 | W1, Z5 | L |
| **W5** | teardown 调逆回放 + 所有权校验 + A→B→C 反例 | P3 的逆半段反证 | W4 | M |
| **W6** | 第二种语言载体 + 同 ABI 装载（D1 裁决落点） | P4 反证成立 | W1 | M |
| **W7** | 端到端：body1(语言A) → invoke → body2(语言B)，pin 绑定 + 落账 + 重放证据 | P1–P4 联合反证 | W3, W5, W6 | L |
| **W8** | 崩溃矩阵：执行中回滚、提交后退役、中途 kill backend | P5 反证成立 | W7 | M |
| **W9** | 可行性裁决 + 交接包（含失败清单与 integration debt 定稿） | — | W8 | S |

依赖图：

```
W0 → W1 → { W2, W4, W6 } 并行
            W2 → W3
            W4 → W5
                 { W3, W5, W6 } → W7 → W8 → W9
```

---

## 5. 逐步规格

### W0 范围冻结（文档 + 提交）

- **Deep Plan**：不需要（本文件即输入）；Orchestrate 不做代码。
- **动作**：
  1. `v26/README.md` 目标段改写为「验证可行性 + 产出参考」，并修正 v25 陈述（M0 基线在 main `324ca73`；`v25/rust` 在 `v25/m1-*` 分支；worktree 已删除）；
  2. 逐路径提交 Z4 九件（`v26/z4/`、`v26/designs/epoch-interrupt-decision-v1.md`、两份 review）；
  3. 新建 `v26/integration-debt.md`：L1↔L2 / L1↔L0 / L2↔L0 三处拼缝 + L3 缺位，每处写「正式版必须回答的问题」；
  4. 旧 roadmap 顶部加一行：首发范围由本文件取代，A/B/C/D 的未开工 plan 转入正式版 backlog。
- **Gate**：`git status` 逐路径核对；不改变任何合同与 Z 线语义。

### W1 可行性命题与证据设计（纯文档）

- **Deep Plan 必答**：
  1. P1–P5 各自的**观测手段**是什么（不是「应该成立」，而是「怎么看到它成立」）；
  2. 每步的对抗向量清单（谁在攻击谁、期望什么结局）；
  3. 哪些证据是**闸门级**（缺了就停），哪些是**参考级**。
- **Orchestrate**：不适用（产出即计划）。
- **Gate**：文档结构机检 + owner 评审通过。

### W2 引擎最小纵切（P1）

- **范围**：`artifact → approval → build` 三表的最小可用形状 + `execute_step` 只接受 zero-import component + 每步新实例。
- **Deep Plan 必答**：信任链校验顺序；实例生命周期与 `attempt` 的对应；如何**观测**（而非断言）不共享可变状态。
- **Orchestrate 分工**：lane A 制品链；lane B 执行器；lane C 观测夹具（探针 component）。
- **Gate**：篡改 artifact/cwasm/engine fingerprint 任一环节即拒；探针证明跨 step 无可变状态继承。

### W3 防火墙与预算（P2）

- **范围**：trap / PG ERROR / cancel 三类注入；fuel 强制；预算帽 fail-closed；`wall_clock` 语义按 Z4 owner 裁决（coarse epoch 可选、**fuel 必须**、hard deadline 一律拒绝）。
- **Gate**：三类故障各 N 次循环后 backend 存活、无残留；超帽路径全部 fail-closed。

### W4 组合面最小集（P3 前半）

- **范围**：registry 持锁分配 + 逆账本 LIFO + 每条逆带原 effect 身份。
- **Deep Plan 必答**：权威行锁保护哪些写入口（逐条列）；并发对抗向量怎么构造；旁路写如何被机检发现。
- **Gate**：多 backend 并发推进无法绕过权威锁；逆序严格 seq DESC。

### W5 退役与逆回放（P3 后半）

- **范围**：teardown 经保护路径调逆回放；A→B→C 反例拦截；只回收自己的贡献。
- **Gate**：A→B→C 反例全部拦截；退役不损毁新版本效果。

### W6 双语言 body（P4）

- **范围**：至少两种工具链各产出一个 component，被同一 ABI 装载执行。
- **Deep Plan 必答**：第二语言选谁（Swift 若被 D1 否决，选 C 或 Rust 的不同构建路径）；ABI standard32 / 拒绝 legacy 口径是否两种语言都能满足；装载层的未知 export 精确拒绝。
- **Gate**：两种语言各自正例 + 交叉负例（A 语言组件塞 B 语言的错误形状）。

### W7 端到端（P1–P4 联合）

- **范围**：一条 fiber 链调用两个不同语言的 body，中间经 `invoke` 嵌套；pin 绑定；效果落账；重放证据自包含。
- **Gate**：整链成功落账；重放只凭 receipt + envelope 可复现；无旁路写。

### W8 崩溃矩阵（P5）

- **范围**：执行中回滚、提交后退役、执行中途 `kill -9` backend。
- **Gate**：不重复效果、不丢逆、unknown 不被当失败重试；恢复后系统从 PG 行重建。

### W9 裁决与交接

- **产出**：`v26/designs/feasibility-verdict-2026-mm-dd.md`——P1–P5 逐条结论（pass/fail/NA/missing）、失败清单、integration debt 定稿、正式版输入包索引。
- **Gate**：owner 签认。

---

## 6. 停止条件与预算

出现以下任一情况，**停止后续 W 步，直接进 W9 出否决结论**：

1. P1–P5 任一条被对抗向量证伪且无法在两次修复内闭合；
2. W2 的 fresh-instance 成本使「每 step 新实例」在实际负载下不可接受（以 W7 的端到端耗时为判据，不设绝对阈值，只与冷启动基线比）；
3. W3 出现 backend 崩溃且不可在 pgrx 边界内闭合（即 Z3 的「受控 host boundary」假设失效）；
4. W4 出现可复现的旁路写。

**预算**：W0–W9 合计不超过 **10 个里程碑提交**；每个 W 步只允许一次修复性重跑，第二次仍红即按停止条件处理。

---

## 7. 与既有文档的关系

| 文档 | 关系 |
|---|---|
| `v26-roadmap-index-2026-12-03.md` | **范围被本文件取代**；保留为 Z 线记录与延后 plan 索引 |
| `v26/designs/pgwasm-1.0-engine-2026-12-03.md` | 引擎语义权威（本计划只取其最小子集） |
| `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md` | 目标架构参考；**L4/DuckDB 部分移出 v26** |
| Z1a / Z1b / Z5 合同 | 直接引用，不升版；只有 W 步发现合同缺陷时才走 roadmap §9 升版纪律 |
| Z2 / Z3 / Z4 裁决 | 作为输入事实；W3 必须遵守 Z4 的 owner 裁决语义 |
| `v25-execution-host-core` / `v25-process-backend-contract-v1` | 本计划**不实现** L3；process body 留到正式版，W7 只用 wasm body |

---

## 8. 批准点（owner）

1. 是否接受「B 线整体移出、D 线只留 D1」；
2. 是否接受 W2–W8 作为 **spike-grade** 实施（明确不构成 Q2 的 C1 实现批准）；
3. 是否接受第 6 节的停止条件（尤其第 2 条：以端到端耗时对比冷启动基线，而不设绝对阈值）；
4. 每步开工前是否都要 owner 逐次放行，还是一次性批准 W0–W2。
