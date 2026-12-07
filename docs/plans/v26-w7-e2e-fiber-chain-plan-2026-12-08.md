# v26 W7 End-to-End Fiber Chain Feasibility Spike: Deep Plan

日期：2026-12-08 · 状态：**PLAN BASELINE，待独立技术 Review** · 性质：**spike-only；不是生产实现、生产启用、合同升版或 W7 release 批准**

> Workflow note: the RepoPrompt Deep Plan `design` route failed because its Token Plan quota was exhausted. The `engineer` route created the source-grounded scaffold, but Context Builder discovery and Oracle fallback were unavailable. The final baseline was therefore completed by direct source synthesis from the curated repository sources. This is a recorded **degraded Deep Plan path**, not an Oracle verdict. Independent technical Review remains mandatory before Orchestrate.

## 0. 目标与交付

W7 要回答的唯一问题是：

> 在 PostgreSQL scratch 语义下，两个不同语言的 zero-import body 能否由 host 组成一条端到端 fiber 链，并在 pin 绑定、effect 落账、receipt/envelope 与重放证据上保持身份一致、无旁路写、未知不重试？

交付是：

1. 一个新的、可废弃的 `v26/w7/` spike；
2. 一条 host-mediated 的 `body A -> invoke -> body B` 链；
3. pin 绑定、effect 落账与 self-contained replay 证据；
4. 正例与对抗向量；
5. 一个 run-scoped 权威 gate、独立 Review、closeout 工件和单次里程碑提交。

本计划不交付生产 catalog/executor/trust chain，不批准 C1/C4/P0/P1，不创建 W7 release，不修改 W2–W6 历史 evidence、`v26/contracts/**`、`v26/designs/**` 或无关 dirty 文件。

## 1. 第一个裁决：`invoke` 是否为真实 host import

### 1.1 冲突事实

- 主探索计划把 W7 写成 `body1(语言A) -> invoke -> body2(语言B)`，并要求 pin 绑定、落账与重放（`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:180-184`）。
- `v26/integration-debt.md` D3 明确写明：v26 探索性范围（W7）只用 wasm body，**不用 host import 嵌套**；特权 callback 注册、不可伪造上下文、capability 传播、预算收窄与 callback 错误边界都是正式版问题。
- 引擎设计把 guest -> host callback -> `execute_step` -> guest 视为物理嵌套路径，但该路径不是 P0，必须先满足 nesting depth、lock ordering、budget inheritance、subtransaction error boundary 与 repeated-error backend-survival 矩阵（`v26/designs/pgwasm-1.0-engine-2026-12-03.md:60-66`）。
- W6 的正例全是 zero-import；`W6-MISS-04`（host imports）仍开放。offline integration adapter 也明确不授权 host imports 或 W7。

### 1.2 裁决

**W7 的 `invoke` 定义为 host-mediated 的 spike composition operation，不是 guest-visible host import。**

具体语义：

```text
W7 harness
  -> execute body A with input A
  -> obtain raw Ok output A
  -> invoke = validate pin + construct input B from output A
  -> execute body B with input B
  -> obtain raw Ok output B
  -> atomically post effect/receipt evidence
```

`invoke` 是 W7 harness 的受控函数，不进入 guest import table，不注册 callback，不形成 guest -> host -> guest 的嵌套调用。

### 1.3 该裁决能证明与不能证明的事情

| 可证明 | 不可证明 |
|---|---|
| 两个不同语言 body 可被同一 W7 host 顺序执行 | guest 主动发起跨 body 调用 |
| host 可以在 pin 约束下传递前一步输出 | host import 的授权上下文传递 |
| effect/receipt 可在链级形成一致身份 | capability 传播与预算收窄 |
| receipt + envelope 可重放链级结果 | callback 内 cancel/error firewall |
| fresh instance 每步隔离 | nested/reentry/threaded fiber 安全性 |

若未来要做真实 host import，必须另立 P1 计划，至少补齐：特权注册通道、不可伪造 backend-local context、capability/budget 继承、嵌套深度与锁序、callback 内 ERROR/cancel、重复错误 backend survival、对应对抗矩阵与 owner 授权。W7 不得悄悄把本裁决升级成 host import。

## 2. 命题、反证与证据复用

### 2.1 P1–P4 联合命题

| 命题 | W7 正向证据 | W7 对抗向量 | 通过条件 |
|---|---|---|---|
| P1 fresh instance / 无跨步 guest 状态 | body A、body B 各自 fresh Store/Instance；计数器探针显示初始状态 | 同 attempt 故意复用 instance 的 negative control 必须检出状态继承；trap/budget 后必须新实例 | 正向链无状态继承；negative control 能检出污染 |
| P2 故障不杀 backend | trap、budget、invalid request 后 scratch backend 仍可服务 | 每种故障后继续执行正例；outer abort 后无半写 | 无 backend crash；无残留 effect/receipt |
| P3 pin/权威写/重放 | pin 冻结 provider fiber/episode/contract digest；链级 effect 只经唯一写口 | 伪造 pin、跨 episode、重复 execution_id、旁路 SQL 写、用外部可变状态重放 | 伪造全部拒绝；无旁路写；重放不重复效果且只消费已提交 receipt+envelope |
| P4 双语言同 ABI | W6 C17 与 C++20 artifacts 在同一 W7 Engine 上执行 | 交换错误形状/身份不匹配的 artifact 必须拒绝 | 两种语言正例通过；交叉负例拒绝 |

### 2.2 可复用与不可复用证据

| 上游 | 可复用 | 不可复用/限制 |
|---|---|---|
| W6 | 冻结 C17/C++20 component/cwasm、ABI、identity、corpus oracle、W6 byte/ABI/cwasm 校验顺序 | W6 green 不证明 W7 链级 pin/落账/重放；不证明 host import、性能、生产 fingerprint |
| offline integration | `execute_raw_request` 的 zero-import admission/execution/freshness 语义与测试经验 | 不证明 PostgreSQL 事务、effect ledger、pin 或 replay；不能把其 PASS 当 W7 授权 |
| W5 | scratch PostgreSQL 生命周期与 pin/retirement 的测试模式、失败顺序参考 | W4/W5 inverse-ledger 只作背景，不属于 W7 claim；W4/W5 spike schema 不是生产 schema，不得复制为生产合同 |
| W3 | 已记录的 trap/budget/cancel 观察与 handoff 边界 | `docs/reviews/v26-w3-gate-defects-2026-12-05.md` 判定 W3 gate green invalid；W7 不得把 W3 green 作为未复证维度的证据 |

### 2.3 W3 依赖有效性风险处置

W3 的五个 comparator 缺陷是真实依赖风险，但本阶段不授权修改 W3。W7 采用以下 fail-closed 处置：

1. W7 preflight 记录 W3 handoff、summary 与相关源码 hash，不把 W3 `RESULT PASS` 当权威证明。
2. W7 在自己的 scratch harness 中重新证明本 spike 直接依赖的 W3 维度：zero-import success、trap 后 fresh instance、budget fail-closed、invalid budget 在 guest 前拒绝、故障后 backend survival。
3. 若 W7 preflight 无法建立这些直接依赖，gate 为 red/INCOMPLETE，停止；不得用 W3 历史 green 补洞。
4. W3 的 production epoch、hard wall-clock、host import、nested/reentry、crash recovery、multi-backend/platform 仍在 forbidden dependencies 中。

因此 W3 缺陷**不阻断 W7 plan 的自动实施**，但会阻断任何未复证的 W7 claim。

## 3. W7 spike 架构

### 3.1 组件

```text
v26/w7/
  Cargo.toml                 # W7 host crate，依赖 w6-host 与/或 v26-integration-host 的公开 API
  src/
    lib.rs
    chain.rs                 # host-mediated invoke 与链级身份
    pin.rs                   # pin 解析、digest/epoch/identity 校验
    ledger.rs                # effect/receipt 写入与 replay projection
    model.rs                 # closed request/response/evidence shapes
  fixtures/
    registry.json            # W6 artifact 引用与 W7 pin/contract fixtures
    bodies/                  # 若需要，W7-owned probe bodies；否则 immutable W6 refs
  sql/
    w7.sql                   # scratch-only schema，明确非生产
  vectors/
    matrix.json
  harness/
    ...                      # scratch PostgreSQL、证据写入、CLI 控制
  run_checks.py              # 唯一权威 gate
  evidence/<run-id>/         # O_EXCL、append-only、run-scoped
  handoff/<run-id>.json      # green-only，run-scoped
```

### 3.2 执行模型

1. W7 host 创建一个 wasmtime Engine；Engine identity 记录 `engine_id/pid/start_token`。
2. 每个 body attempt 创建 fresh Store/Instance；禁止跨 step 复用。
3. body A 与 body B 使用 W6 冻结 artifact，身份、expected ABI、component/cwasm digest 在 guest 前校验。
4. `invoke` 只做 host 侧数据转换：前一步 raw `Ok` 输出 -> 后一步输入；任何非 `Ok` 都终止链，不制造后一步输入。
5. 链级 `execution_id` 唯一；`attempt` 单调；`input_hash` 覆盖链级操作、pin/contract/artifact 身份与适用 generation。
6. effect 只在完整链成功后由唯一写口落账；失败不产生成功 effect。receipt 与 effect 在同一 scratch 事务边界内保持一致。
7. 已提交 receipt/envelope 必须内嵌重放所需的全部 pin、contract、artifact、input、output、generation 与 attempt 身份。`w7_replay` 只消费这些已提交 receipt/envelope 字节或字段，不得读取当前 `w7_fiber_pin` 行、artifact registry 或其他可变/外部状态；replay 不重新执行 guest，不重复 effect。

### 3.3 最小 scratch 数据面

W7-owned scratch schema 只证明 spike 语义，必须显式标注 `spike_only_not_production`：

- `w7_fiber_pin`：`pin_id/provider_fiber/provider_episode/contract_digest/artifact_digest/epoch/status`；
- `w7_effect`：`effect_id/execution_id/attempt/input_hash/outcome_hash/pin_id/state`；
- `w7_receipt`：`receipt_id/effect_id/output_commitment_contract/envelope/status`；envelope 内必须嵌 replay 所需的全部 pin/contract/artifact/input/output/generation/attempt 身份；
- `w7_replay`：只从已提交 receipt + envelope 内嵌身份派生的只读投影，不是第二权威；禁止回读当前 pin 表或 artifact registry。
- W7 不实现 inverse-ledger 或 inverse-replay。W4/W5 的 inverse 证据只作背景，不计入 W7 P3 的正向或对抗覆盖，也不得被 W7 summary/handoff 标为 pass。

禁止：

- 把这些表当生产 catalog；
- 升级 `logical-schemas-v2`；
- 引入生产 GRANT/RLS/role 声明；
- 让 receipt writer 获得 loader/execute 管理权；
- 让 replay 投影反向写权威表。

### 3.4 失败顺序

固定顺序：

```text
request parse/closed validation
  -> pin identity/digest/epoch
  -> artifact admission (identity -> byte -> core inspect -> fresh precompile/cwasm -> surface -> descriptor)
  -> budget admission
  -> fresh Store/Instance
  -> typed step bind
  -> one guest call
  -> raw outcome classification
  -> output/envelope commitment
  -> atomic effect + receipt
  -> replay projection
```

任何顺序倒置、未知异常被当作成功、receipt 无对应 effect、effect 无对应 receipt，均为 fail。

## 4. 证据矩阵与初始 inventory

初始 matrix 固定为 **44 expanded cases**；实施前可因源码事实修正，但修正必须更新计划与 matrix 后再跑 gate，不得在 gate 后改计数。

| scope | count | 内容 |
|---|---:|---|
| `primary_batch` | 16 | 双语言链正例、输入传递、artifact/ABI/pin 负例、trap/budget 终止 |
| `pin_control` | 8 | pin 冻结、epoch/digest 不匹配、跨 episode、重复 execution_id |
| `ledger_replay_control` | 8 | 原子落账、无旁路写、receipt/envelope 重放、未知不重试 |
| `freshness_control` | 4 | fresh instance、known-reuse negative control、故障后新实例、backend survival |
| `cli_control` | 4 | malformed/duplicate/unknown case/raw 拒绝 |
| `writer_control` | 4 | O_EXCL、symlink/path escape、secret scan、protected-input stability |

硬断言至少包括：

- `engine_new_count == 1`；所有 primary case 的 `engine_id/pid/start_token` 一致；
- 每个 guest attempt 的 Store/Instance identity 唯一；
- pin/artifact/contract/input/output hash 全链一致；
- 成功链恰好一个 effect 与一个 receipt；
- replay 不新增 effect/receipt，不执行 guest；
- 84 类 pre-guest/early-fail 断言按实际 matrix 计数对账（不硬编码历史 W3 数字）；
- 所有 receipt/projection 标志符合 spike 边界；
- protected inputs before/after hash 稳定；
- fail/missing 为 0 才可 PASS；`not_applicable` 必须有显式理由。

## 5. 开放缺口处置

| gap | W7 disposition | 理由 |
|---|---|---|
| `W6-MISS-02` clang producers | CARRY_OPEN | 只作 corroborating signal，不影响链级身份 |
| `W6-MISS-03` PostgreSQL catalog/executor | ADVANCE_SPIKE_ONLY | W7 证明 scratch PostgreSQL 链级落账；生产 catalog/executor 仍 open |
| `W6-MISS-04` host imports | CARRY_OPEN / OUT_OF_SCOPE | 本计划裁决 `invoke` 为 host-mediated，不开放 guest import |
| `W6-MISS-05` other frontends | CARRY_OPEN | W7 只用 W6 C17/C++20 |
| `W6-MISS-06` performance/latency | CARRY_OPEN | 不做性能承诺；只记录观察 |
| `W6-MISS-07` C++ runtime features | CARRY_OPEN | W6 fixture 限制不变 |
| `W6-MISS-08` production fingerprint | CARRY_OPEN | W7 记录 spike engine identity，不冻结生产 canonical inputs |
| `W6-MISS-09` toolchain independence | CARRY_OPEN | C/C++ 仍同属 LLVM/Clang family |
| `V26-INT-MISS-01` global/table freshness | CARRY_OPEN | W7 只证明 linear-memory fresh instance；不扩展语义 |
| `V26-INT-MISS-02` deallocation/RSS | CARRY_OPEN | 不作为 W7 gate 门禁；不得声称内存已回收 |
| `V26-INT-MISS-03` diagnostic serialization accounting | CARRY_OPEN | W7 evidence 有体积帽，但不声称生产诊断合同 |
| `V26-INT-MISS-04` crash-time transactional evidence | CARRY_OPEN | W7 crash run 仍为 INCOMPLETE；不覆盖、不重试 |
| `V26-INT-MISS-05` post-trap/KR deviation | CARRY_OPEN | 继承 integration 的引擎语义偏差，不改写历史 |

所有 gap 必须出现在 summary、handoff 与 deviation ledger；不得因被引用而标 pass。

## 6. 路径独占实施 lane

| lane | 独占写域 | 职责 |
|---|---|---|
| A | `v26/w7/src/**`、`v26/w7/Cargo.toml`、`v26/w7/Cargo.lock` | W7 host、chain/pin/ledger/model、Rust 单测 |
| B | `v26/w7/fixtures/**`、`v26/w7/sql/**`、`v26/w7/vectors/**` | artifact/pin fixtures、scratch schema、matrix |
| C | `v26/w7/harness/**`、`v26/w7/run_checks.py`、`v26/w7/tests/**` | scratch PostgreSQL、CLI、writer、gate、evidence |
| Coordinator | `docs/plans/v26-w7-*`、`docs/reviews/v26-w7-*`、`v26/w7/README.md` | 计划/评审/closeout；不与其他 lane 抢写代码 |

共享约束：

- 一个 lane 一个写入者；取消的 session 不得与新 session 并发写同一目录。
- W2–W6、contracts、designs、root manifests、`.gitignore`、`uv.lock` 只读。
- 不使用 DuckDB、真实 provider、网络或依赖安装。
- 所有 probe/target 放 `v26/w7/.build/**`，gate 前清理。
- evidence/handoff 只由权威 gate 创建。

## 7. Gate 合同

唯一权威命令：

```bash
PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w7/run_checks.py
```

成功 token：

```text
pass_w7_e2e_spike_only_not_production
```

规则：

1. 窄验证不得创建真实 evidence/handoff。
2. 权威 gate 每阶段只运行一次；red/crash 后保留证据、停止，不重跑、不写 handoff、不提交。
3. evidence 使用 `O_EXCL`、canonical JSON、secret scan、symlink/path confinement、protected-input before/after hash。
4. handoff 为 `v26/w7/handoff/<run-id>.json`，green-only，记录 summary hash、counts、gaps、`production_authorized=false`、`w7_release_created=false`。`w7_release_created` 的精确语义是“本 spike 未创建生产 W7 release”，不表示目录 `v26/w7/` 不存在。
5. gate 后独立 Review 必须针对**确切 source hash 与 run id**；source 变化则 fresh gate + fresh Review。
6. closeout 只读复验 handoff，不改写。

## 8. 独立 Review 与自动 Orchestrate 门

Owner 已免除 owner 评审门。流程为：

```text
Deep Plan baseline
  -> independent technical Review
  -> 无阻断：自动 Orchestrate
  -> 有范围/授权阻断：停止并报告
```

Review 必须明确检查：

- `invoke` 裁决是否忠实解决主计划与 integration-debt 的冲突；
- 是否把 host-mediated 链误称为真实 host import；
- W3 依赖风险是否 fail-closed；
- pin/effect/receipt/replay 是否有第二权威或旁路；
- gap 是否被错误标 pass；
- lane 写域、gate/evidence/handoff 与提交纪律是否完整。

## 9. Closeout 与提交

green + Review PASS 后：

1. 写 `v26/w7/README.md`；
2. 写 `docs/reviews/v26-w7-conformance-matrix-2026-12-08.md`；
3. 写 `docs/reviews/v26-w7-deviation-ledger-2026-12-08.md`；
4. 只读复验 handoff；
5. 逐路径审计，仅暂存 W7 与 W7 plan/review 文档；
6. 单次非 amend milestone commit；
7. 非 force push `origin/main`。

禁止 `git add -A` / `git add .`；禁止把 V25/W3/integration 的无关 dirty 文件或历史 evidence 带入提交。

## 10. Stop conditions

出现任一情况立即停止后续 W 步，保留 red evidence，不 closeout、不提交：

- P1–P4 任一对抗向量证明不可行且无法在两次修复内闭合；
- `invoke` 被要求升级为真实 host import；
- W7 需要修改 W2–W6 历史 evidence、contracts 或 designs 才能继续；
- 发现可复现旁路写、重复 effect、receipt/effect 不一致或 unknown 自动重试；
- scratch backend 崩溃后无法在 W7 边界内清理；
- gate red/crash；
- 独立 Review FAIL；
- 需要生产 enablement、真实 provider/network、DuckDB 或依赖安装。

## 11. 明确非授权

本计划与后续 green 均不授权：

- 生产实现或生产启用；
- C1 identity/descriptor/fingerprint/trust/roles/lifecycle 批准；
- C4 budget/error/receipt 语义批准；
- P0 真实 PostgreSQL 产品集成；
- P1 host imports/WASI；
- W7 release；
- 性能、RSS、跨平台、多 backend、独立编译器生态声明；
- 合同升版；
- 修改 W2–W6 历史证据。

## 12. 当前结论

在 `invoke` 为 host-mediated composition 的裁决下，W7 计划可以在不越界的前提下证明“双语言 body 的 host 组合、pin 绑定、scratch PostgreSQL 落账与 self-contained replay”。它不能证明真实 guest host-import 嵌套；该能力继续作为 P1/正式版开放门禁。

本计划没有需要 owner 额外评审的范围问题。完成独立技术 Review 后，若无阻断发现，按 owner 指令自动启动 RepoPrompt Orchestrate。
