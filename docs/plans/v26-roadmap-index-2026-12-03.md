# v26 实施路线索引 —— 5 线 43 plan 依赖图与总则

日期：2026-12-03（同日按 Oracle 双 lane 审查修订：A2b 提前封退役窗口、B6 独占发布、capability 传播并入 C7/C8-M2、新增 Z0/启动表/级联表、依赖表单一权威化） · 状态：**路线稿，未经 owner 裁决** · 上游权威：`docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md`、`v26/designs/pgwasm-1.0-engine-2026-12-03.md`、`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md` · 裁决依据：`prompt-exports/oracle-plan-2026-12-03-192330-new-chat-ecbb5a-a52d.md`（划分裁决）、`prompt-exports/oracle-review-2026-12-03-194642-new-chat-ecbb5a-fd25.md`（文档审查，本稿是其修复版）

> **2026-12-05 范围变更（owner 裁决）**：v26 首发范围由
> `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` 取代——v26 只做
> `pgwasm` + `pg_cordis` 的探索性可行性验证（W0–W9）。本文件保留 Z 线执行记录；
> A/B/C/D 中未开工的 plan 视为**正式版 backlog**，不再是 v26 首发承诺。

本文件只记录**划分、依赖与总则**。设计语义以三份设计稿为唯一权威；plan 正文独立成文。**逐 plan 前置表（§4）是依赖关系的唯一权威**——§3 依赖图从该表派生，只做视觉辅助；两者冲突时以前置表为准并修图。

---

## §0 执行状态与风险登记（2026-12-04 建立；2026-12-05 补记 Z4 行与 Z3 签认）

本节是 v26 当前执行状态入口；plan 正文首页仍保留历史规格状态，不作为实时看板。

| milestone | 验收状态 | 发布状态 | 下游/owner 阻塞 | 证据 |
|---|---|---|---|---|
| Z0 | gate PASS（2026-12-03；2026-12-04 frozen 复跑 PASS） | 已提交 | 无 | `v26/z0/README.md`；Z0 conformance/deviation |
| Z1a | gate PASS（2026-12-04 frozen 复跑） | 已提交 `6c0e619` | C1 继承 ABI 边界 | `v26/z1a/README.md`；Z1a conformance/deviation |
| Z1b | v0 gate PASS（2026-12-04 frozen 复跑）；v1 Z4 deadline slice PASS（2026-12-05）；v2 Z2 envelope/output_hash slice PASS（2026-12-05） | v0 已提交 `a26c04f`；v1/v2 合同升版工件当前 untracked/未提交 | C1/C4/C5 继承 schema 边界；当前逻辑合同为 `logical-schemas-v2.md` v2-draft（v0/v1 快照保留）；production enablement 未批准 | `v26/z1b/README.md`；`v26/contracts/schema/logical-schemas-v2.md`；`v26/z1b/check_v2_upgrade.py`；Z1b conformance/deviation |
| Z2 | gate PASS（2026-12-04 frozen 复跑；M2 fail=0/missing=0）；owner-delegated Oracle 方向签认已登记（2026-12-05） | spike 已提交 `d954e09`；signoff addendum 与 Z1b v2 合同升版工件当前 untracked/未提交 | `pgagent-envelope-cbor-v1` 方向已签认；无 in-band wrapper；receipt-level `output_commitment_contract` bundle + CBOR-array preimage；production envelope/output_hash vectors、独立 codec oracle 与 C6 验收仍开放；不是 production codec approval | `v26/z2/README.md`；`v26/designs/envelope-format-decision-v1-owner-signoff-2026-12-05.md`；`v26/contracts/schema/logical-schemas-v2.md`；Z2 conformance/deviation |
| Z3 | gate PASS（2026-12-04 frozen 复跑；scaffold/pgrx/C 三 gate） | 已提交 `37e63db` | Rust+wasmtime/pgrx 是 spike 载具，不是 C1 批准；macOS mixed trap-config hazard 移交 Z4；**语言方向裁决已获 owner-delegated Oracle 签认（2026-12-05，方向级）**——签认 Rust+wasmtime crate 为主方向、pgrx 为暂定 PG binding/skeleton；不是 C1 生产实现批准或 production enablement；纯 C 回退与 Rust+极小 C shim 重审保留；Q2 引擎立项仍是独立 owner gate | `v26/z3/README.md`；`v26/z3/z4-handoff.md`；Z3 conformance/deviation |
| Z4 | matrix PASS（2026-12-04 run `matrix-20261204T150944Z` exit 0；pass=38/not-applicable=1/fail=0/missing=0；必测格 L2/L4/L6/L8/L9 修正后干净重跑全 pass）——窄口径：修正后 harness、macOS arm64 锁定环境、单次干净重跑，受 WI3 首次失败原始证据丢失与 harness-defect 分类限制（PROC-Z4-1/2/3） | **未提交**：`v26/z4/`、`epoch-interrupt-decision-v1.md` 与两份 review 全部 untracked；证据 hash 是 working-tree/run-pinned fingerprint，不是 commit-level freeze（PROC-Z4-6） | owner semantic/direction 2026-12-05 **已批准**（普通库内 coarse/nondeterministic/best-effort epoch interruption + fuel mandatory；backend-local epoch ticker 仅 P0 设计方向；hard wall-clock 调用库内拒绝或路由到经独立验收的 external executor）；**生产启用未批准**；Z1b `wall_clock_deadline` 强制强度切片已落入 `logical-schemas-v1.md` v1-draft，并随 Z2 切片原样继承进当前 `logical-schemas-v2.md` v2-draft（两者及 checker 均 untracked/未提交）；external executor、生产 exit hook/audit channel 仍开放；epoch+fuel overlapping matrix 与 signal/mask hardening 的 design-only 预注册已落于 `v26/z4/p0-supplement-design.md`（未执行、不关闭 gates）；其余补证 gates（DEV-Z4-9/11/12/14/20 等）全开放 | `v26/z4/README.md`；`v26/designs/epoch-interrupt-decision-v1.md` §0.1（owner 原文）；Z4 conformance/deviation；残余风险索引 `v26/risk-register-2026-12-04.md` F 节 |
| Z5 | structural PASS + digest 一致（2026-12-04）；owner-decision addendum structural PASS（2026-12-05） | v0-draft 快照已登记；closeout `2e80963`；owner-decision addendum untracked/未提交 | 8 个 Q-new 已为 `owner-decided`（2026-12-05 owner-delegated Oracle，单详细 lane partial evidence）；owner-decision overlay 的 roadmap/risk 级联已登记；完整 merged v1 contract/walkthrough 与受影响 A 线 plan 的逐版本引用仍是 A 线深入前债务，不是 Phase Z 完成条件；不阻塞 Z1a/Z1b | `v26/contracts/transaction-boundary-v1-q-new.md`；`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md`；Z5 conformance/deviation |

集中风险登记：`v26/risk-register-2026-12-04.md`。Z5 的「digest 快照冻结」不是 owner 语义终审；下游引用 v0-draft 自动继承草案地位。日常 Python gate 使用 `uv run --frozen`，避免外层 uv 改写 `uv.lock`。

## §1 总则（所有 plan 共同遵守）

1. **单 plan 一次提交**：一个 plan = 一个里程碑 = gate 全绿后按 AGENTS.md 流程一次提交。一个 plan 内可以分阶段验收，但只有一次提交；若确需两次提交，拆成两个 plan 并更新总数。
2. **每 plan 自带局部故障验收**：凡涉及效果写入/逆消费/派发/重试的 plan，必须自带事务中止、提交结果未知（UNKNOWN）、重试三类局部测试——每个 plan 正文声明自己适用的切点；不得指望 A11b/B7/D5 集中补正确性。集中矩阵只做跨组件反例。
3. **spike 的产出是裁决 + 证据，不是生产代码**：spike 的「成功」可以是否决某个方案。spike 证据单元格四态：**pass / fail（有效否决证据）/ not-applicable（有证据的不适用）/ missing**。只有 missing 算未过——候选凭可复现的阻断证据被否决是 spike 的成功产出，不是卡住。
4. **合同版本归口**：Z1a/Z1b 产出的是合同**草案签章**（v0-draft），不是冻结。Z2/Z3/Z4 裁决落入合同时按 §9 级联表升版；下游 plan 按版本号引用合同，合同升版时在 roadmap 登记受影响 plan。
5. **先测后优化**：性能优化类工作一律不进首发 plan；实测瓶颈出现后单独立项。Theorem 66 步数上界不得用作 SLA 依据（r2 §19.13）。
6. **两条工程红线贯穿全部 A/B 线 plan**（r2 §13）：
   a. **不得用 PG sequence 的 currval/lastval 当「已提交的最大 ID」**——先领小号的事务可以后提交，并发下最大值 ≠ 已提交前缀；代次分配、发布 watermark、lifecycle 进度计数凡充当可读的「已提交时间线」，必须在持锁事务内推进。
   b. **首发单权威写入点**——目标变更、lifecycle 规则步推进、退役逆消费、发布切换全部经同一权威行锁串行化，不得有旁路，不做多 backend 并行 lifecycle。
7. **依赖未满足不开工**：每个 plan 正文首页列「前置 plan + 前置裁决」，前置未绿则该 plan 只许做准备性阅读，不写生产代码。
8. **机制/策略倒置检查**：pgagent_wasm native 代码中出现 fiber/episode/pin 字样即 CI 红（pgwasm 设计 §15.5 纪律一；保留字清单维护在 `v26/contracts/wit/reserved-keywords.txt`，单一来源）；pg_cordis 纯 SQL、对引擎零源码依赖。
9. **排除项登记**（显式延迟，非遗忘）：daemon process body 与事件四模式不进 v26 首发；P2 确定性重放、P3 语言梯队只留合同占位；broker/HMR/声明式管理面按 r2 §19.9–11 延迟。**A9 缓建期间的共享写纪律**：首发 catalog 审批**拒绝注册** shared-mutable 分类的 op——首发负载（repoprompt 纯计算核、sitting_duck 检索）无此类需求，出现明确需求时触发 A9 立项，此前该分类不可调度而非无保护执行。若 A10a 实施中发现有界迭代需要 fiber 中间状态 checkpoint，立即停工上报，评估是否补 daemon 支持（登记为潜在 A10.5）。
10. **诚实口径**：所有「结构性成立」的宣称在设计稿层面都是待证伪断言；gate 没过就是没过。引文分清三类出处：设计稿原文、实测证据、本路线新裁决——不得以设计章节引用冒充原约束。

## §2 许可级别

每个 plan 处于三级许可之一，前置表逐项标注：

| 级别 | 含义 |
|---|---|
| **可取证** | 可启动 spike/探针/文档工作，产出证据与裁决输入，不写生产代码 |
| **可实施** | 可写生产代码并提交 |
| **可冻结** | 其产出可被下游引用为冻结依赖（合同类 plan 专用） |

r2 §18 Q1（host-mediated invocation 架构裁决）/Q2（引擎立项）是 owner 事件不是 plan：**Q1 未批准前 A5 及之后 plan 不可实施**（A1–A4c 是 registry/逆账本/规则机械层，不依赖该裁决，可实施）；**Q2 未批准前 C 线全部停留可取证**。D1 是纯取证 spike，不受 Q1/Q2 约束。

## §3 依赖图（派生视图，以 §4 前置表为准）

```
立即可启动(可取证/可实施): Z0 → {Z1a, Z1b, Z2, Z3, Z5, B1} 并行;  D1 并行
Z3 → Z4(借骨架)

A 线: A1 → A2a → A2b ─┐
      A1 → A3 ────────┼→ A4b → A4c → A11a → A5 → A6 → A7 → A10a → A8 → A10b → A11b
      Z5 → A4a ───────┘                                [A9: 条件触发, 默认不建]

B 线: B1 → {B2, B3} → B4 → B6 → B7

C 线: C1 → C2 → C3 → C4 → C5 → C6 → C7/C8(M1→M2) → C9

D 线: D1 → D2 ←(C7/C8 全绿, A8) → D2.5 → D3 ←(B7) → D4 → D5
```

关键交付依赖链：**Z5 → A1 → A2a → A2b → A4a → A4b → A4c → A10a → A8**（组合面主线）。

## §4 逐 plan 前置表（唯一权威）

### Phase Z：前置裁决（7 个）

| # | plan | 一句话 gate | 前置 | 许可 |
|---|---|---|---|---|
| Z0 | 工具链 lockfile | `v26/toolchain-lock.toml` 覆盖 PG/pgrx/wasmtime/wasm-tools/Rust/DuckDB/sitting_duck 版本，全部实测安装验证 | 无 | 可实施 |
| Z1a | WIT 合同定义 | fiber@0.1.0 world 钉死版 wasm-tools 校验过；ABI 行为逐项锁定成文（规范约束与实测观察分列） | Z0 | 可实施 |
| Z1b | 核心 schema 合同 | catalog 五表+receipt 纯 DDL 安装过；约束负例全拒；receipt 写入权责合同成文 | Z0 | 可实施 |
| Z2 | E2 envelope spike | 矩阵填满+每个漂移有根因（非零漂移）；裁决成文；golden vector 双语一致 | Z0 | 可取证 |
| Z3 | E1 语言 spike | E1–E5 矩阵无 missing；裁决成文附证据 | Z0 | 可取证 |
| Z4 | E4 epoch spike | 必测格全执行；三候选裁决成文；wall_clock 语义变更归口清晰 | Z3 | 可取证 |
| Z5 | 事务边界合同 | 五章成文+四场景交错表走查（SQL 伪码/决策树/覆盖机检） | Z0 | 可实施，**阻塞 A1/A2a/A3/A4a** |

Oracle 上轮裁决的 A0（MVCC-pin 语义 spike）**已并入 Z5 §2.5**，不再单立。

### Phase A：组合面 pg_cordis（16 个，process body 先行）

| # | plan | 一句话 gate | 前置 |
|---|---|---|---|
| A1 | fiber registry schema + 权威写锁 | 多 backend 并发推进无法绕过权威行锁（对抗性并发向量，列明受保护写入口与提交交错） | Z5 |
| A2a | 逆账本 schema + LIFO + 身份记录 | 嵌套 fork/部分回滚严格 seq DESC；每条逆携带原 effect 身份/所有权声明 | Z5, A1 |
| A2b | 所有权校验 + 逆消费事务行为 | A→B→C 反例拦截入 `inverse_failed`；补偿+消费标记+进度同事务 | A2a |
| A3 | committed view/pin 解析 | 解析向量全绿；READ COMMITTED 快照漂移按 Z5 §2.5 映射表逐项验证 | Z5, A1 |
| A4a | 九规则模型+裁决表+逐条向量 | 每条规则（稳定 ID）启用条件/前置/转移/失败结局/逆影响成表；事务包络列引用 Z5 §2.2 而非重定义 | Z5 |
| A4b | 稳态与依赖规则实施 | A4a 表中稳态/依赖组向量对实施转绿；A4b+A4c 覆盖并集 = A4a 全表 | A3, A4a |
| A4c | 终态规则 + 逆账本集成 | teardown 正确调起经 A2b 保护的逆回放；teardown-release 正例可达 | A2b, A4b |
| A5 | 准入裁决表全量测试向量 + 正确性集成 | r2 §6.4 表每格至少准入通过+拒否各一向量；覆盖映射表（行×列→向量 ID）；集成断言 | A4c；**Q1 批准** |
| A6 | acquisition 协议 | 状态机+旧 owner 迟到写入 fencing 拒+**跨 backend 接管**（owner 崩溃后另一 backend 接管、恢复后可 release） | A5 |
| A7 | teardown-release 协议 | §6.3 正例+r1 死锁反例回归（多 backend+崩溃恢复）；含 fencing token 对抗向量补强 A2b | A6 |
| A10a | 最小有界迭代 + guard 正确性 | 超限 fail-closed；deferred guard 必重扫；写明 pump 主体/N 计量单位/让出点/重扫入口 | A4c |
| A8 | one-shot process body 端到端 | 首个端到端 fiber 调用落账；**显式核验路径经 A2b 保护、不依赖任何被排除设施**（防循环等待） | A7, A10a |
| A10b | 公平扫描 + 活性 | M13/M14 展开为可引用向量入口与预期结果 | A8 |
| A9 | shared-mutable key 锁机器 | **条件触发**：出现明确共享写需求才立项；此前 catalog 拒绝注册该分类（总则 9） | 显式需求登记 |
| A11a | 部分崩溃矩阵 harness | **范围明确**：执行中回滚（覆盖 A4a/b 路径）+ 提交后退役（覆盖 A4c）自动化；不含 acquisition/准入（归 A11b） | A4c |
| A11b | 全量端到端崩溃回归 | r2 §12 七场景 + §13 四矩阵全绿；案例清单可定位 | A10b |

### Phase B：CAD 检索层（6 个）

| # | plan | 一句话 gate | 前置 |
|---|---|---|---|
| B1 | generation_allocator + path_state schema | **两个性质分别验证**：持锁分配的身份唯一性 + 已发布可见性序；I_g 重物化正确 | Z0 |
| B2 | postgres_scanner 实测 spike | 锁版本行为证据成文；**明确解锁 B4 的哪项假设** | Z0 |
| B3 | sitting_duck ingestion 管线 | 幂等；派生键全语义输入钉死入 PG | B1 |
| B4 | derivation worker + 代次构造 | 交付**经校验、可供发布**的不可变代次+COMPLETE manifest（DuckDB 库内原子）；**不含发布写入** | B2, B3 |
| B6 | 发布 watermark + 查询网关 | **独占 CAD 权威发布写入**（明确 PG 事务写指针）；裸基表不可达；降级策略断言覆盖：发布前缺失/发布后缺失/旧代次有有效 pin 三态 | B4 |
| B7 | CAD 反例矩阵 | 北星 4/7 五反例全绿；案例清单可定位 | B6 |

### Phase C：pgagent_wasm 引擎（8 个）

| # | plan | 一句话 gate | 前置 |
|---|---|---|---|
| C1 | 仓中仓骨架 + catalog 信任链 | 全链校验（列明信任根与校验顺序）；任一环节篡改即拒 | Z1a, Z1b, Z3；**Q2 批准** |
| C2 | 最小 execute_step（zero-import） | fresh instance per step/attempt 实证（重复调用未继承可变实例状态的反证）；无 WASI | C1 |
| C3 | 错误防火墙实施（按 Z3 裁决形态） | §10 矩阵 P0 项；连续 ERROR/trap/cancel 后 backend 存活 | C2, Z3 |
| C4 | 端到端预算强制 | 帽 fail-closed；meet 收窄单元验证；预算耗尽状态表；wall_clock 语义按 Z4 裁决执行 | C3, Z4 |
| C5 | query-log 持久化（按 Z1b 裁决的存放形态实施） | 日志写入失败时 receipt 与执行结果的落定行为成文并执行；体积有界降级 | C4 |
| C6 | Rust golden vector CI | 固定输入→固定 hash 零漂移；引用精确版本 fixture；向量在 Z2 裁决后冻结 | C2, Z2 |
| C7/C8 | P1 query import + invoke 嵌套（单 plan 两里程碑一次提交） | **M1**：单层 query 句柄权限/行字节时间帽/RLS/search_path 矩阵绿；**M2**：嵌套重入+逐调用授权默认拒绝+**嵌套路径 capability 传播/收窄/拒否用例**+失败账目三分断言（已消耗记账/未用预留释放/receipt 与写入收尾） | C4, C5 |
| C9 | capability 传播跨模式回归 | 继承/收窄/隔离三模式跨组件回归矩阵成表 | C7/C8 |

**owner 裁决项登记**：query import 能否在 invoke 矩阵通过前单独开放（pgwasm §12「同批评估」纪律 vs D2 日程）。保守默认：**D2 等 C7/C8 全绿**；owner 另裁则更新本表。

### Phase D：迁移与集成（6 个）

| # | plan | 一句话 gate | 前置 |
|---|---|---|---|
| D1 | full-swift-wasm spike | Foundation/Codable/标准库覆盖率+编译可行性证据包；**产出语言路线裁决输入** | Z0 |
| D2 | repoprompt 批次一 codemap 核 | 以 fiber 身份被调用并落账；**实现路径按 D1 裁决**（或点名获准备选路径） | D1, C7/C8 全绿, A8 |
| D2.5 | 双写验证 harness | **唯一权威写路径 + shadow 只读比对**（不产生双重权威效果）；最小样本量/通过比例/允许差异方向成文；混代/重复效果零容忍 | D2 |
| D3 | CAD 搜索集成 | RegexCore 与已发布代次检索**分别设 gate** 独立可验收 | B7, C7/C8, D2.5 |
| D4 | 上下文组装切片 | 组装 golden vector 绿 | D2, D3 |
| D5 | agent loop 接缝 + 北星验收 | 北星 1–7 全矩阵；**两阶段验收一次提交**（集成验证→全矩阵） | D4 |

## §5 Spike 裁决级联表

| 裁决 | 结果 | 级联影响 |
|---|---|---|
| Z2 | CBOR / canonical JSON / 混合 | golden vector 冻结（C6 前置解除）；envelope 物理编码落入 Z1b 合同升版；D 线全部迁移负载的编码义务确定 |
| Z3 | pgrx / 纯 C / **双否** | C1–C3 实施形态确定；Z4 载具确定；**双否 = 停止上报，回 r2 §18 Q2 评审库内路线前提** |
| Z4 | epoch / watchdog / 降级语义 | C4 的 wall_clock_deadline 语义强度；Z1b 合同该字段注释升版；若降级语义不满足产品需求 → owner 裁决执行位置变更 |
| Z2/Z3/Z4 任一否决 | — | 按总则 3 是有效产出；受影响下游 plan 在 roadmap 登记「待重审」 |

## §6 交付物目录树

```
v26/
├── toolchain-lock.toml          # Z0
├── contracts/
│   ├── wit/                     # Z1a: fiber.wit + README + reserved-keywords.txt
│   ├── schema/                  # Z1b: 0001_pgagent_wasm_catalog.sql + logical-schemas-v0.md
│   ├── transaction-boundary-v1.md   # Z5
│   └── abi-lock-v0.md           # Z1a
├── designs/                     # 三份设计稿 + spike 裁决文档
│   ├── envelope-format-decision-v1.md   # Z2
│   ├── engine-language-decision-v1.md   # Z3
│   └── epoch-interrupt-decision-v1.md   # Z4
├── z0/ z1a/ z1b/ z2/ z3/ z4/ z5/    # 各 plan 的 harness/证据（spike 性质）
└── README.md                    # v26 线导航（既有）
```

并行开工冲突纪律：`contracts/` 各子目录归对应 plan 独占；跨目录文件（如 README）由先建者写骨架、后者只追加自己小节。

## §7 首周启动表

| plan | 首个复现命令/审阅入口 | 环境依赖 | 交付路径 | 证据不足时的并行工作 |
|---|---|---|---|---|
| Z0 | 手工核查 + `v26/z0/verify.py` | 本机 PG/Rust/DuckDB 安装 | `v26/toolchain-lock.toml` | 无（最前置） |
| Z1a | `uv run python v26/z1a/run_checks.py` | Z0 的 wasm-tools | `v26/contracts/wit/` | 合同文本起草不等工具链 |
| Z1b | `uv run python v26/z1b/run_checks.py` | scratch PG（Z0 版本） | `v26/contracts/schema/` | 逻辑 schema 文档先行 |
| Z2 | `v26/z2/` 双语 harness | Rust+Swift 工具链 | `v26/designs/envelope-format-decision-v1.md` | 裁决维度表/语料设计 |
| Z3 | `v26/z3/` 骨架构建脚本 | scratch PG + 编译链 | `v26/designs/engine-language-decision-v1.md` | wasmtime-c-api 覆盖度纸面核对 |
| Z5 | 文档审阅（无命令） | 无 | `v26/contracts/transaction-boundary-v1.md` | —（纯文档） |
| D1 | `v26/spikes/swift-embedded-component/` 既有基础扩展 | Swift 工具链 | spike 证据包 | — |
| B1 | scratch PG + migration 脚本 | Z0 | B 线 schema | — |

裁决人登记：Z2/Z3/Z4 裁决由 owner 签认（它们改变合同与实施形态）；Q1/Q2 为 r2 §18 既有 owner 事件。

## §8 与 Oracle 裁决的差异登记（诚实清单，两轮合并）

第一轮（划分裁决）修正维持：A0 并入 Z5 §2.5；A5 改「全量测试向量」措辞；B4/B5 合并；A4 三层拆；lane 1 排期表仅作参考。
第二轮（文档审查）吸收与处置：

1. **A2 重排**（lane 2 #2，accepted）：所有权校验核心不依赖 fencing，A2b 提前至 A4c 之前封死退役窗口；fencing 对抗向量留 A7 补强。
2. **Z1b 不收 fiber 表维持**（lane 1 P0-5 rejected——其「execution_id 是 fiber 主键」前提错误，receipt 引用 fiber 反而违反机制/策略倒置；lane 2 接受）：但吸收其内核——receipt 写入权责合同与「关联责任在组合面一侧」写入 Z1b。
3. **C7/C8 不拆 plan**：维持同批评估纪律，D2 等全绿；query 单开登记为 owner 裁决项（lane 2 #5 部分 unresolved 的保守化处置）。
4. **SAVEPOINT 层**（lane 1 P0-3 部分 accepted）：错误边界层本已存在，但 attempt 重试与错误边界/外层事务的关系确为空白，写入 Z5 §2.1 义务；lane 1 的嵌套图（lifecycle 事务嵌在组合事务内）不取——lifecycle 推进是 host 独立事务。
5. 其余 P0/P1/P2（spike 四态、Z5 走查重写、依赖表权威化、三新表、措辞具体化）全部吸收，不再逐条列举——裁决原文见导出件。

## §9 合同版本归口纪律

1. 合同工件（`v26/contracts/**`）版本号独立演进；任何修改升版并在文件头登记变更原因（spike 裁决/设计修订/实施证伪）。
2. spike 裁决落入合同的流程：裁决文档冻结 → 合同升版 PR → 受影响下游 plan 在 roadmap 标注 → 下游按新版本号引用。
3. 下游 plan 引用合同时必须写明版本号；引用 v0-draft 的下游产出物自动继承草案地位。


### Z1b schema 合同升版登记（2026-12-05）

| 合同工件 | 签章 | digest 输入全集位置 | 本快照 digest | 下游影响 |
|---|---|---|---|---|
| `v26/contracts/schema/logical-schemas-v0.md` | `v0-draft` | 文件头「digest 输入全集」五项 | `89f3582e3811aca2bbbaec791d9e6846e2d455de873158d683a6bc2690176cb2` | 历史 v0 快照保留；不再作为当前 Z2/Z4 后下游引用目标 |
| `v26/contracts/schema/logical-schemas-v1.md` | `v1-draft` | 文件头「digest 输入全集」四项 | `50d6e868148a765dfbe10073414c75650f714b4c328802daba03ffbb67adc8c6` | 仅 Z4 `wall_clock_deadline` 强制强度切片；已被 v2 全量快照继承，通常不再单独引用 |
| `v26/contracts/schema/logical-schemas-v2.md` | `v2-draft` | 文件头「digest 输入全集」六项 | `df6d1d636585f811ff0a9b553e2726c30ae983da81f164de6ab396ae312f585a` | 当前 Z1b 下游引用目标；包含 Z4 deadline 语义继承与 Z2 envelope/output_hash 切片。受影响下游：C1 schema/角色实施、C4 预算与 receipt usage、C5 query-log/重放边界、C6 production envelope/output_hash vectors、A 线需要 receipt/execution_id 的 plan。以上引用必须写 `logical-schemas-v2` v2-draft；该登记不是 production enablement approval |

补充边界：`0002_pgagent_wasm_catalog.sql` 是 v2 全量版本化 standalone DDL 快照，不是已验收的生产 migration framework；v0/v1/v2 均未被原地改写。production envelope vectors、独立 output_hash vectors、descriptor closed schema/binding 与生产 codec 验收仍属后续 C 线义务。

### Z5 owner-decision overlay 登记（2026-12-05）

`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` 是 8 个 Q-new 的精确 owner-decision overlay；它不是完整 merged v1 contract，不改变 v0-draft digest，也不把 Q-new 状态推进到 `contract-updated`。下游引用 Q-new 相关语义时必须引用「`transaction-boundary-v1.md` v0-draft + 2026-12-05 owner-decision addendum」组合。

受影响下游标注：A1/A2a/A3/A4a 仍按 v0-draft 解除 Z5 前置阻塞；但 A2b/A4a 深入、A4b/A4c process 接缝、A6 acquisition/seal、provider/process 外部逆实施与 retention/GC 设计必须同时读取 overlay。完整合同正文/BNF/规则表/W1–W4 walkthrough 合并、新的 digest 输入全集与新版本签章是 A 线深入前债务；本登记刻意不伪装其已完成。

### Z5 冻结登记（2026-12-03）

| 合同工件 | 签章 | digest 输入全集位置 | 本快照 digest | 下游影响 |
|---|---|---|---|---|
| `v26/contracts/transaction-boundary-v1.md` | `v0-draft` | 文件头「digest 输入全集」七项 | `7ea431c660fbf898eb740483579085bcd4d918be8cc9178e237d1bbdf32ecc02` | Z5 对 A1/A2a/A3/A4a 的前置阻塞按本快照解除；按本条第 3 款，下游引用 `v0-draft` 的产出自动继承草案地位，Q-new/N-Z5 的 owner 归并触发升版与影响面重审 |
