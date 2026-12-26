# V29 G5H H0 联合定界：合同冻结实施级开发计划

**主交付路径：** `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md`
**仓库：** `/Users/wxl/Projects/pg-agent`
**基线：** `main` / `da64d629c78c8dda5c31a82f06eca342e10b44c4`
**日期：** 2026-12-27
**状态：** `PLAN / NOT IMPLEMENTED`
**执行方式：** Orchestrate，文档限定任务
**预计工作量：** 1–2 天

> 本文是 H0 开发计划的完整重写稿，不是 H0 合同本身，也不是 H0 完成证据。本文不构成 G0 freeze、gate PASS、生产启用许可或 owner signoff。
>
> 本次依据提供的只读上下文编制，未执行工具、修改仓库文件、运行测试、连接数据库、commit 或 push。下文所有新增接口、字段、错误码、状态迁移和验收入口均为计划要求，不是已实现事实。

---

# 1. Summary

G5H H0 的目标是冻结一份可以被 H1、H2、H3 和 G8-S WP0 分别消费的、边界明确的 Cordis Harness 合同。采用**窄适配层、事件化归因、既有权威复用、联合接口冻结、独立阶段验证**的方案：不重构 G5 executor，不新增第二套执行或结算权威；通过版本化 CBOR envelope 表达四类操作，通过 Cordis append-only events 承载七阶段 attempt 事实，通过 G8-S 单一 stream writer 投影六种控制事件，通过 episode revision CAS 管理持久状态，通过现有 closed-op inverse 和 terminal barrier 约束清理与恢复。H0 仅交付四份文档工件，明确 migration 18、profile、guard、probe 19 与后续机器验证合同，不实现任何生产行为。

## 1.1 H0 的四个交付物

| ID | 路径 | 操作 | 权威内容 |
|---|---|---|---|
| HC | `docs/designs/v29-cordis-harness-contract-2026-12-26.md` | New | Harness v1 主合同 |
| HA | `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md` | New | G5H / G8-S 联合接口、迁移协调与冲突裁决 |
| HM | `docs/reviews/v29-g5h-conformance-matrix.md` | New | 合同追踪、负例、状态及未来机器验证矩阵 |
| HL | `docs/reviews/v29-g5h-deviation-ledger.md` | Modify | 既有偏差保留、合同与实现差异及处置登记 |

主合同沿用上位计划指定的 `2026-12-26` 文件名，文件内部写明实际冻结工作日期为 `2026-12-27`。不为了日期一致性另起同名合同。

**[直接观察]** 上位计划已将 H0 定义为联合定界阶段，写域包括合同、matrix、ledger 和联合接口附录，退出条件是合同、负例清单与写域登记，不是实现。

依据：`docs/plans/v29-cordis-harness-plan-2026-12-26.md:180-184`。

## 1.2 硬性禁止项

H0 及其 Orchestrate 子任务均不得：

- 修改任何 `v29/**` 生产代码、测试、SQL、migration、manifest、WIT 或 lockfile。
- 创建 harness runtime module、stream 表、episode snapshot 表或关联表。
- 修改 G5 world、native executor、receipt、trust chain、预算上限。
- 修改 G0 freeze 工件或主设计 §13.4。
- 启动 G6、G7、G8-F，或宣称其前置条件已经满足。
- 覆盖、移动、提交现有未跟踪 G8-S deep plan 与 Hatchet research 输入。
- 修改 H5 原始 evidence、scratch、历史报告或 H5b 独立实验计划。
- 创建 production activation、owner signoff、gate PASS 或新的机器执行结果。
- commit、push、stage 文件，或在文档范围之外产生持久化工件。

**[直接观察]** 主设计要求 G0 后的写域调整必须逐路径裁决，后续阶段不得自行扩张；当前 §13.4 尚无 G5H 行。

依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`。

**[设计裁决]** 本计划指定的四份文档是 H0 的限定交付范围，不等于后续生产路径已获 G0 授权。H0 应登记后续路径需求，而不是修改冻结设计使之看似已经获批。

---

# 2. Current-state analysis

## 2.1 证据使用规则

后续 HC、HA、HM、HL 必须区分以下四类陈述：

| 标记 | 含义 | 可否作为机器 PASS |
|---|---|---|
| `[直接观察]` | 提供的源码、设计、既有报告直接陈述的事实 | 仅能证明相应既有事实 |
| `[推断]` | 从直接观察推导出的约束、缺口或失败链 | 否 |
| `[设计裁决]` | H0 为消除歧义而选择的新合同规则 | 否 |
| `[待验证]` | 需要后续实现、测试、权限审计或跨阶段确认的结论 | 否 |

所有重要事实必须能够追溯至 `path:start-end`。引用研究报告时，应明确其属于静态研究、既有机器结果或外部参考，不得混淆。

本计划中的基线与未跟踪文件状态沿用现有 H0 草稿记录；Orchestrate 开始时必须重新核对，不把本计划中的基线描述当成新执行的 Git 检查结果。

依据：

- `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1-17`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:1-15`
- `docs/reviews/v29-cordis-harness-research/t5-external-reference-shapes.md:1-12`

## 2.2 现有架构与职责

### 2.2.1 Cordis 是组合面权威

**[直接观察]** 主设计已经区分了 Install、Fiber、Episode、Contribution、Pin、Effect、Event、Debt、Successor 和多种 generation。它们不是同一对象的多个名称，也不能合并成一条 guest 自行维护的生命周期。

其中：

- Fiber 是插件实例的逻辑身份。
- Episode 是一次 activation 的持久生命周期。
- Contribution 保存注册、descriptor、inverse 和 contract digest。
- Pin 冻结 provider、episode、epoch、contract 与解析对象。
- Effect 保存可 claim 和结算的执行义务。
- Event 保存 append-only 组合事实。
- Debt 是未决责任的唯一 Cordis 台账。
- SuccessorReadiness 是 terminal successor 的持久 witness。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:185-351`
- `docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:14-54`
- `v29/cordis/schema_v1.sql:413-453`
- `v29/cordis/schema_v1.sql:508-591`
- `v29/cordis/schema_v1.sql:694-756`

**[推断]** 只定义语言中立的 `invoke/query` 请求与响应无法保留这些语义。尤其不能通过一个类型正确的 DTO 证明：

1. principal 已由认证连接确定；
2. 调用使用了原冻结 pin，而非 latest provider；
3. claim token 仍然有效；
4. 外部动作是否实际发出；
5. inverse 是否满足原 ownership 与 observation-domain 约束；
6. unknown 是否已入债；
7. terminal successor 是否满足完整 barrier。

研究中的九类反例已经给出这些遗漏导致的失败链。

依据：`docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md:17-159`。

### 2.2.2 G4 已有 Host 接入缝，但不等于完整 Harness

**[直接观察]** `v29/runtime/gateway.py` 已定义：

- `ProviderCapabilities`
- `ProviderOwner`
- `GatewayDispatch`
- `ExecutionResult`
- `ProviderGateway`

`ProviderGateway` 包含八个生命周期方法：

`start / send / interrupt / cleanup / subscribe / status / reconcile / close`，另有 `capabilities()`。

`GatewayDispatch` 的当前结构为：

`effect_id / run_id / kind / input / context`

`ExecutionResult` 的当前结构为：

`disposition / value / error / cleanup / residual_debt / wall_ms`

依据：`v29/runtime/gateway.py:14-89`。

**[直接观察]** `RuntimeWorker.drive()` 的执行顺序是：

1. refresh 与 observe；
2. 判断 terminal、blocked_unknown、cancel 条件；
3. 通过 DriverPort 获得 `DriverStep`；
4. 优先检查已提交的 V25 settlement projection；
5. 仅在需要新派发时构造 `GatewayDispatch`；
6. 调用 `gateway.send()`；
7. production projection 模式重新读取已提交事实；
8. legacy 模式通过 `settlement_envelope()` 和 `driver.settle()` 结算。

`DriverStep.token` 与 `GatewayDispatch.context` 当前不是同一个字段。`drive()` 构造 dispatch 时并未显式传递 `step.token`。

依据：

- `v29/runtime/worker.py:18-49`
- `v29/runtime/worker.py:155-215`
- `v29/runtime/worker.py:217-262`

**[推断]** 不得假设实现一个 `HarnessGateway.send()` 就自然获得所有 claim、pin、episode 与结算上下文。尤其：

- 不得从 guest bytes 中重新获取 claim 凭据。
- 不得从 `GatewayDispatch.effect_id` 单独推导当前 attempt。
- 不得假设 legacy `settlement_envelope()` 可处理所有 harness kind。
- 不得假设已有 production composition root 能将任意 G4 dispatch 自动交给 V25 native owner。

现有 `settlement_envelope()` 明确只处理 model/tool；其余 effect kind 会报 unsupported。

依据：

- `v29/runtime/worker.py:72-105`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:17-37`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:126-159`

**H0 要求：** 将上下文传递与 writer 接线列为 H2/H3 的硬验证项，不能以现有 Protocol 形状作为已接通的证据。

### 2.2.3 G5 是同步 pure-step executor，不是 Harness settlement authority

**[直接观察]** G5 唯一 guest ABI 为：

`step(input: list<u8>) -> result<list<u8>, string>`

world 为 `pgagent:fiber-core@1.0.0#fiber`，无 host import。

依据：`v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit:1-5`。

**[直接观察]** 当前 G5 native execution envelope 必须包含：

`admission_id / budget / build_id / input / logical_artifact_id / v`

仅允许额外三个 association 字段：

`effect_id / external_execution_id / run_id`

预算键固定为：

`depth / fuel / input_bytes / memory_bytes / output_bytes / table_elements`

依据：`v29/wasm/pgagent_wasm/src/trust_chain.rs:38-54`。

**[直接观察]** `check_associations()` 分别检查相关 ID 在当前 `session_user` 下是否存在，但 `Prepared` 不携带这些 association。返回给 guest 的 payload 仍然只是 `Prepared.input`。

因此，合法的三个独立 ID 不自动证明它们属于同一业务执行链。

依据：

- `v29/wasm/pgagent_wasm/src/trust_chain.rs:67-87`
- `v29/wasm/pgagent_wasm/src/trust_chain.rs:215-232`
- `v29/wasm/pgagent_wasm/src/trust_chain.rs:282-323`

**[直接观察]** `pgagent_wasm.step_receipts` 保存 step ID、build、attestation、approval、ABI、input/output commitment、fuel、budget 和 `ok/trap/denied`，不保存 effect、run、attempt、fence、principal 等组合归因列。

公开 `execute_step(bytea)` 将部分 native refusal 掩码为 `executor_unwired`。

依据：

- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:167-205`
- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:253-301`
- `docs/reviews/v29-g5-conformance-matrix.md:105-122`

**[直接观察]** 相同输入可以重新执行并产生新的 `step_execution_id`；receipt 随外层事务提交，外层 rollback 会撤销该 receipt。

依据：

- `docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:60-90`
- `docs/reviews/v29-g5-conformance-matrix.md:76-103`

**[设计裁决]**

- G5 receipt 只作 execution evidence。
- `v29_cordis.events` 是 Harness 组合归因的唯一事实来源。
- G5 的 native envelope 与 Harness guest envelope 保持独立。
- 不扩展 G5 receipt，不新增平行 harness association 表。
- 不将 G5 `ok` 等同于 Harness `ok`，更不等同于 Cordis `succeeded`。

### 2.2.4 V25 是外部动作与外部执行证据权威

**[直接观察]** `V25_OUTCOME_MAPPING` 定义四标签映射：

| V25 / Gateway | Cordis |
|---|---|
| `responded_ok` | `succeeded` |
| `responded_error` | `failed` |
| `known_not_sent` | `not_sent` |
| `send_uncertain` | `unknown` |

`SEAM_WRITE_ORDER` 明确为：

`intent → boundary → execute → evidence → v25_settle → cordis_settlement_projection`

依据：`v29/exec/seam.py:61-75`。

**[直接观察]** V25 外部执行还要求独立提交 obligation、持有单次 permit、boundary commit、reread、lease/revalidate、IdleGuard、一次外部动作、精确 response evidence、settle。

重复 claim 不产生第二次动作许可。ACK loss 只允许账本恢复，不允许重新执行。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:507-555`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:42-62`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:90-123`

**[直接观察]** `SettlementProjectionWriter` 不执行外部 IO，不直接写权威表。它核验已提交事实，对 responded outcome 要求精确的 settled `ToolResultRecord`；对 `known_not_sent` 使用 v2 `not_sent`，对 `send_uncertain` 使用 v1 `unknown`。

依据：

- `v29/runtime/settlement_projection.py:1-15`
- `v29/runtime/settlement_projection.py:220-310`

**[设计裁决]** Harness 的 process adapter 后续必须复用这条链，不能自行生成外部 outcome、receipt、permit 或重试授权。S1 的 PG 内 pure-step 与 S3 的外部 process 不得被描述成同一事务模型。

### 2.2.5 Cordis events 的能力与限制

**[直接观察]** `v29_cordis.events` 已提供：

- `event_id` 主键。
- `UNIQUE(global_seq)`。
- `UNIQUE(entity_type, entity_id, entity_seq)`。
- `entity_seq >= 1`。
- JSON object payload。
- 64 位小写 SHA-256 hex digest。
- append-only trigger。

依据：

- `v29/cordis/schema_v1.sql:563-591`
- `v29/cordis/schema_v2.sql:6474-6485`

**[直接观察]** `event_allocator` 是单行序号源。G2 writer 在写事务内更新 allocator，保持行锁至提交，并以 canonical JSON 计算 event payload digest。

依据：

- `v29/cordis/schema_v1.sql:73-86`
- `v29/cordis/schema_v2.sql:6324-6350`

**[推断]** 唯一约束只能阻止重复的实体序号，不能单独保证：

- 首个事件一定是 prepared。
- 每个后续事件连续。
- 同一阶段不会以新 seq 重复提交。
- settled 与 unknown 不会同时被当成执行结局。
- 迟到证据不会重开已结算 outcome。
- 两个不同 attempt UUID 不会绑定同一个 claim。
- stale owner 不能追加新事件。

因此，主计划中的“最高 `entity_seq` 就是当前状态”不能成为正式合同。

**[直接观察]** 当前 `event_payload_valid(text,jsonb)` 使用封闭 CASE 和 `ELSE false`。`validate_delta` 在校验事件时显式调用该函数，并限制单个 delta 中的事件数。

依据：

- `v29/cordis/schema_v2.sql:852-954`
- `v29/cordis/schema_v2.sql:3170-3190`

**[设计裁决]** migration 18 必须采用 additive replacement 方式扩展 validator，并有独立的窄 append 边界。仅在 Python 中声明新 kind，或直接复用 `receipt` kind 承载 Harness payload，均不满足要求。

### 2.2.6 Inverse、teardown 与 debt 的现有边界

**[直接观察]** 当前 contribution append 只支持：

| Contribution kind | inverse 精确形状 |
|---|---|
| `service` | `{op: delete_row}` |
| `listener` | `{op: delete_row}` |
| `child` | `{op: dispose_child}` |

`child` descriptor 还必须具有精确的 `child_fiber_id`。

依据：`v29/cordis/schema_v2.sql:3340-3400`。

**[直接观察]** inverse apply 会检查 released/withdrawn 后置条件、child tombstone 和 live pin；pin release 与 episode close 有独立操作。

`unknown` effect 的债务类别依据 effect kind 派生，其中 `listener_call` 为 dispatch debt，`tool_call` 为 execution debt。

依据：`v29/cordis/schema_v2.sql:6190-6300`。

**[直接观察]** 主设计要求 inverse 按 contribution `seq DESC` 处理，并要求验证原 effect、ownership 和 observation domain。`accepted_unknown` 不是成功，不能改写原 outcome。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:249-281`
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:326-351`

**[推断]** 不能从 `{op}` 形状推出完整外部 inverse descriptor 已经存在。也不能认为现有 `inverse->>'op'='unknown'` 的债务投影分支证明正常注册路径已经接受 `unknown` descriptor。

**[设计裁决]** 首版只支持能从既有权威记录恢复全部上下文的 closed-op。任何需要 guest 提供任意资源目标、补偿参数或新 descriptor 的操作均不进入首版。

### 2.2.7 G8-S 当前冲突

**[直接观察]** 上位 Harness 计划规定：

- G5H 只拥有 harness events 语义。
- G8-S 独占 stream 表、producer 水位、cursor 和 seal。
- sealed stream 后迟到的 settled 事实仍应留在 events 供审计。

依据：`docs/plans/v29-cordis-harness-plan-2026-12-26.md:162-174`。

**[直接观察]** 当前 G8-S deep plan 推荐在 run 行锁下检查 `closed`，若 terminal 先提交，则后续 append 被拒绝。

其 WP2 gate 也要求 run terminal 后拒绝 append。

依据：

- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:350-370`
- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:700-717`

**[推断]** 如果只有一个不区分用途的 append API，则 terminal 后拒绝 event+entry 与保留晚到审计事实存在冲突。

**[设计裁决]** 区分正常投影写路径和 `events-only` 审计路径。正常 stream append 的拒绝规则不变；迟到审计通过受控 Cordis writer 完成，不修改 sealed stream。

### 2.2.8 Migration、profile 与 guard 现状

**[直接观察]**

| 项目 | 当前事实 |
|---|---|
| catalog max | 16 |
| unknown probe | 17 |
| version 6 | reserved / deferred |
| `g5` | 1–5、7–16 |
| Cordis registrar | 1、2、7、12 |
| function-bearing guard | 13、14、15 有专属分派，其他未特判可能落入 G2 guard |

依据：

- `v29/migrations.py:167-239`
- `v29/cordis/migrations.py:21-55`
- `v29/migrations.py:2074-2135`
- `v29/migrations.py:6790-6839`
- `v29/tests/test_g5_registry.py:55-124`

**[直接观察]** `_check_profile_registration("g5")` 的局部 required 字面集合只列至 15，但完整 `G5_REQUIRED_VERSIONS` 已包含 16。

依据：`v29/migrations.py:810-890`。

**[推断]** 新 profile 不应复制这份局部字面集合，而应使用独立完整 required/allowed 版本集合。是否需要修正旧 G5 局部检查属于后续独立审计，不能借 H0 越权修改。

**[直接观察]** G8-S deep plan 仍以 17 为实施目标，未完成 migration 注册；其 WP1 将 probe 改为 18。Harness 主计划已经进一步确定 H1 使用 18、最终 unknown probe 为 19。

依据：

- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:508-543`
- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:590-666`
- `docs/plans/v29-cordis-harness-plan-2026-12-26.md:140-150`

**[设计裁决]** 冻结 17 → 18 → 19 的串行实施计划，不提前修改任何真实版本或 probe。

### 2.2.9 语言准入与历史证据

**[直接观察]** G5 的当前硬限制与 runtime 环境为：

- component ≤ 65,536 B。
- memory ≤ 16,777,216 B。
- table ≤ 1,024。
- input/output/serialization ≤ 1,048,576 B。
- depth ≤ 1。
- fuel ≤ 1,000,000,000。
- Wasmtime 44.0.0。
- WASI off。

依据：

- `v29/wasm/pgagent_wasm/runtime_manifest.json:1-29`
- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:11-39`
- `docs/reviews/v29-g5-conformance-matrix.md:76-103`

**[直接观察]** MoonBit H5 总体为 NO-GO。M4 同实例重复调用在 9,961,472 B 时发生非预期 `MemoryOutOfBounds`，低于 16 MiB，且不是 limiter 正常拒绝。

依据：

- `docs/reviews/v29-h5-moonbit-report.md:3-11`
- `docs/reviews/v29-h5-moonbit-report.md:42-51`
- `docs/reviews/v29-h5-moonbit-report.md:285-289`
- `docs/reviews/v29-g5h-deviation-ledger.md:8-14`

**[设计裁决]** S1 当前仅 C17 + Rust。H5b 是独立并行实验，不自动修改 H0 语言集合，不关闭 `D-G5H-01`。

---

# 3. Design

## 3.1 总体方案与架构边界

### 3.1.1 采用 targeted change，不采用 broader refactor

**结论：采用 targeted change。**

已有系统提供了可复用的核心能力：

- Cordis authority、effect、event、debt、pin、barrier。
- G4 Gateway Protocol 与 DriverPort。
- V25 native owner、LedgerPort、evidence 与 settlement projection。
- G5 executor、trust chain、budget 和 execution receipt。
- G8-S 已规划的单一 stream writer 与 terminal fence。

缺口主要是这些既有能力之间的**协议、归因、调用次序与恢复约束**，不是执行内核缺失。

依据：

- `docs/reviews/v29-cordis-harness-research/summary.md:7-23`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:126-159`
- `docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:9-30`

### 3.1.2 权威划分

HC 必须包含以下 authority matrix。

| 事实 | 唯一权威 | Harness 的合法职责 | 禁止事项 |
|---|---|---|---|
| principal、request replay | Cordis command/session writer | 提交规范化请求、读取 receipt | 接受 guest 自报 principal |
| effect、attempt、fence、owner | Cordis claim/settlement writer | 绑定并呈现原 token | 自增 attempt、复制 permit |
| provider pin、episode、epoch | Cordis lifecycle/pin writer | 按冻结对象调用 | 解析 latest 替换旧 pin |
| artifact approval、step 执行 | G5 | 构造 native envelope、核验执行结果 | 绕过 trust chain |
| `step_execution_id` | G5 executor | 录入验证后的关联事实 | 自行生成可信 step ID |
| 外部 execution、boundary、outcome | V25 | 调用现有端口并消费证据 | 自行模拟 settle |
| obligation 状态 | ExternalObligationService | 调用版本化 service | 直接改 obligation 表 |
| Harness attempt 组合事实 | Cordis events | 经窄 writer 追加、折叠恢复 | 新建平行 authority |
| episode snapshot | Cordis | 提交候选 bytes 和期望 revision | guest 自行提交 revision |
| debt、resolution、readiness | Cordis | 提交事实、读取结果 | 自行 resolve 或置 ready |
| `global_seq` | Cordis event allocator | 请求受控 append | 本地计数、预分配 |
| entry、producer、水位、cursor、seal | G8-S | 消费联合接口 | 自建 offset 或直接写 stream 表 |

**依据：**

- `docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:38-91`
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:531-555`
- `v29/cordis/schema_v1.sql:563-591`
- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:232-281`

### 3.1.3 后续组件职责

以下为 H0 必须描述的未来实现组件，不授权在本阶段创建。

| 组件 | 未来路径 | 类型与职责 |
|---|---|---|
| HarnessProtocol | `v29/runtime/harness_protocol.py` | 无状态 codec、closed schema、错误分类、digest |
| HarnessGateway | `v29/runtime/harness_gateway.py` | 既有 `ProviderGateway` 的同步 Host adapter |
| HarnessAttempts | `v29/runtime/harness_attempts.py` | 受控 append、事件折叠、replay 判定、恢复协调 |
| Harness SQL contract | `v29/cordis/schema_v4_harness.sql` | migration 18 的 validator replacement 与窄 writer |
| Harness process adapter | `v29/runtime/harness_process.py` | H4 的 V25 process profile 接缝 |

组件名与路径来自上位计划，新增的详细职责属于本计划裁决。

依据：`docs/plans/v29-cordis-harness-plan-2026-12-26.md:103-116`。

---

## 3.2 A — `v29-harness-envelope-v1`

### 3.2.1 协议分层

HC 必须分别定义四层协议，不允许合并：

| 层 | 协议 | 编码 | 目的 |
|---|---|---|---|
| L1 | Cordis command / DriverPort | 既有 canonical JSON 及内部类型 | 身份、claim、effect settlement |
| L2 | `v29-harness-envelope-v1` | deterministic CBOR | Host 与 Harness body 的业务调用 |
| L3-W | `v29-wasm-exec-envelope-v1` | G5 deterministic CBOR | Host 调用 G5 executor |
| L3-P | `v25-process-invoke-v1` | V25 JSON frame + LF | 外部 process 执行 |

S1 的实际数据流：

```text
Cordis claim + frozen invocation context
  → Host 构造 Harness request CBOR
  → 作为 G5 native envelope.input 的 bytes
  → pgagent_wasm.execute_step
  → G5 public result JSON bytea
  → 提取并解码 guest output bytes
  → Harness response CBOR
  → Host 业务/身份/预算验证
  → ExecutionResult
  → Cordis authority settlement + Harness event
```

**[直接观察]** G5 的 native envelope 具有独立闭集，G5 public result 也不是原始 guest bytes。

依据：

- `v29/wasm/pgagent_wasm/src/trust_chain.rs:235-294`
- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:253-301`
- `docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:31-51`

### 3.2.2 CBOR 规范与版本

**[设计裁决]** Harness v1 使用 `v29-cbor-profile-v1` 的严格子集。

| 属性 | 规则 |
|---|---|
| 顶层 | 非空 CBOR map |
| Map key | UTF-8 text，按既有 encoded-key ordering |
| 长度 | definite-length only |
| 整数 | shortest-form，字段限定 unsigned integer |
| 重复键 | 所有层级拒绝 |
| 未知键 | 所有层级拒绝 |
| 不允许类型 | 本协议未显式声明的类型，包括浮点、tag、null、负整数 |
| 文档上限 | 单个 Harness request/response ≤ 1,048,576 B |
| 深度 | ≤ 32 |
| 节点 | ≤ 65,536 |
| 末尾 | 禁止 trailing bytes |
| 文本 | 严格 UTF-8，不允许非法编码 |
| 版本 | `v` 精确为 unsigned integer 1 |
| 数值 | 不接受 bool、字符串数字或隐式类型转换 |

`v=2`、缺少版本、错误类型、版本降级都必须拒绝；不得忽略未来字段以实现所谓 forward compatibility。

后续新增字段、修改字段含义或改变闭集时必须定义新版本，不能静默放宽 v1。

依据：`v29/wasm/pgagent_wasm/src/cbor.rs:1-45`。

### 3.2.3 共享标量定义

以下是新合同的规范化标量定义。

| 名称 | CBOR 类型 | 限制 |
|---|---|---|
| `UuidText` | text | 36 字节，小写标准 UUID 形态 |
| `DigestHex` | text | 64 位小写十六进制 |
| `Uint53` | uint | 0 至 9,007,199,254,740,991 |
| `Positive53` | uint | 1 至 9,007,199,254,740,991 |
| `KeyText` | text | 1–256 UTF-8 字节，非空白，无控制字符 |
| `OpText` | text | 1–128 UTF-8 字节，必须属于冻结 handler 操作集 |
| `AbiText` | text | 1–256 UTF-8 字节，精确匹配所选 profile |
| `DetailText` | text | 0–1,024 UTF-8 字节，已脱敏 |
| `PayloadBytes` | bstr | 可为空；受 envelope 总大小及冻结业务预算共同约束 |
| `StateBytes` | bstr | 0–65,536 B；还必须满足外层总大小 |

使用 `Uint53` 是为了使 Harness 参与 JSON 事件投影时不引入跨语言整数精度歧义。数据库中超过该范围的真实计数器不得截断或取模，必须拒绝当前 v1 调用并登记版本扩展需求。

**[直接观察]** 主设计规定 canonical JSON 使用安全整数，CBOR 则具有独立的 deterministic profile。

依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:202-229`。

### 3.2.4 Request 顶层闭集

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `v` | uint | 是 | 固定 1 |
| `kind` | text | 是 | `dispatch / inverse / teardown / observe` |
| `harness` | map | 是 | 已冻结的 body 身份摘要 |
| `assoc` | map | 是 | Host 派生的调用关联摘要 |
| `call` | map | 是 | 操作与输入 |
| `state` | map | 条件 | 已存在快照时提供 |
| `expect` | map | 是 | 输出 schema 期望 |

不得额外加入 `principal`、`request_key`、`claim_owner`、`permit`、`global_seq`、`producer_id` 或任意 authority token。

#### `harness`

| 字段 | 类型 | 条件 | 语义 |
|---|---|---|---|
| `logical_artifact_id` | `UuidText` 或 `DigestHex` | 必填 | S1 使用实际 G5 catalog UUID；S3 使用已冻结 process descriptor 的逻辑身份表示 |
| `build_id` | `UuidText` | S1 必填；S3 禁止 | G5 已批准并与 attestation 绑定的 build |
| `abi_version` | `AbiText` | 必填 | S1 固定 `pgagent:fiber-core@1.0.0#fiber`；S3 固定 `v25-process-invoke-v1` |

profile 由 Host 的已批准 `BodyDescriptor` 决定，不由 guest 提交或选择。S1 与 S3 的两种字段条件由已选 profile 判定，而不是接受任意混合。

**[直接观察]** 主设计对逻辑 artifact identity 使用 digest 公式，而实际 G5 artifact catalog 的 `logical_artifact_id` 为 UUID。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:202-229`
- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:41-60`

**[设计裁决]** S1 直接使用实际 catalog UUID，不将其冒充设计中的 SHA-256 digest，也不从 UUID 推导虚构 digest。artifact/source/descriptor digest 必须继续在 Host 的冻结上下文中单独核验。

**[待验证]** H2 必须证明真实 catalog ID、descriptor identity 和 digest 的绑定。S3 逻辑身份的实际持久化表示由 H4 对照批准 descriptor 验证；在无法无损表达时，不准入该 profile。

#### `assoc`

为保留上位计划候选字段，v1 的字段名 `generation` 只表示 `run.driving_generation`，不允许承载其他 generation。

| 字段 | 类型 | 条件 | 来源 |
|---|---|---|---|
| `harness_attempt_id` | `UuidText` | 必填 | Host 签发或从已有 attempt 恢复 |
| `effect_id` | `UuidText` | 必填 | 当前执行或观察所绑定的 Cordis effect |
| `run_id` | `UuidText` | 有 run 时必填；无 run 时禁止 | 权威 effect/run 关系 |
| `episode_id` | `UuidText` | 必填 | 调用所绑定的 provider 或 closing episode |
| `fiber_id` | `UuidText` | 必填 | 与上述 episode 配对的 fiber |
| `attempt` | `Positive53` | 必填 | 原有效 claim 的 attempt |
| `fence` | `Uint53` | 必填 | 原 claim fence，且不大于 attempt |
| `generation` | `Uint53` | 与 `run_id` 同时存在或同时省略 | 原 run 的 driving generation |

约束：

1. `tool_call` 必须有 run。
2. `listener_call` 依据实际权威归因决定是否存在 run。
3. closing 操作绑定负责该操作的合法 Cordis effect 和原 pin，不伪造 run。
4. observe 只针对已有合法执行上下文，引用已有 attempt 进行观察，不自行创建执行许可。
5. 缺少可信 effect 或 claim 上下文时拒绝，不能填零 UUID、借用别的 effect 或虚构 token。
6. `episode_id/fiber_id` 标识操作目标；当 consumer effect 和 provider episode 不同时，必须通过冻结 pin 证明关联，不能要求两者无条件相等。
7. `binding_generation`、`owner_generation`、`obligation.generation`、episode epoch、fiber `control_seq` 在 Host 权威上下文中分别保存，不复用 `generation`。

**所有 assoc 字段对 guest 都只是摘要，不是授权。** Host 不能通过读取 guest 回传的关联值完成授权。

#### `call`

| 字段 | 类型 | 必填 | 规则 |
|---|---|---|---|
| `key` | `KeyText` | 是 | 来自冻结 contribution/handler 标识 |
| `op` | `OpText` | 是 | 与 kind、冻结 descriptor 和授权目标一致 |
| `input` | `PayloadBytes` | 是 | 对应业务 schema 的精确输入 bytes |
| `budget` | map | 是 | Host 计算后的有效预算 |

不同 kind 的 `op`：

| kind | 允许的 op |
|---|---|
| `dispatch` | 已冻结贡献合同中明确批准的 handler 操作 |
| `inverse` | `delete_row / dispose_child` |
| `teardown` | 固定 `teardown` |
| `observe` | 固定 `observe` |

`call.key` 不是 command idempotency key。真正的 request replay 仍由已认证 principal、request key 与 exact canonical command 决定。

业务 `input` 不能被当成任意 guest SQL、路径、外呼凭据、角色切换或动态 handler selector。

#### `budget`

S1 budget 的键精确为下列六项：

| 字段 | CBOR 类型 | 合同范围 |
|---|---|---|
| `depth` | uint | 固定 1 |
| `fuel` | uint | 1–1,000,000,000 |
| `input_bytes` | uint | 1–1,048,576 |
| `memory_bytes` | uint | 1–16,777,216 |
| `output_bytes` | uint | 1–1,048,576 |
| `table_elements` | uint | 0–1,024 |

**预算计算规则：**

- Host 对每项取 approved profile、冻结 pin、调用剩余额度和 G5 ceiling 中的最小允许值。
- Guest 不能提交预算升级请求。
- 零剩余预算在 Host admission 阶段拒绝；不靠执行后失败模拟预算拒绝。
- `input_bytes` 针对完整 Harness request bytes。
- `output_bytes` 针对完整 Harness response bytes。
- 内层通过后，还必须检查整个 G5 native envelope 的 serialized size。
- 最终传给 G5 的预算不得宽于已验证的有效预算。

S3 不复用虚假的 Wasmtime fuel/memory 保障。S3 传输按 §3.2.11 的 profile-specific adapter 处理，实际资源约束由 V25 ProcessDescriptor 与 owner 负责。

依据：

- `v29/wasm/pgagent_wasm/src/trust_chain.rs:262-280`
- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:11-39`
- `v29/wasm/pgagent_wasm/runtime_manifest.json:1-29`

#### `state`

| 字段 | 类型 | 规则 |
|---|---|---|
| `revision` | `Uint53` | 当前权威 revision |
| `bytes` | `StateBytes` | 当前被冻结的快照 |

- 首次调用且无快照：request 省略 `state`，逻辑期望 revision 为 0。
- 已存在快照：必须传入完整 `state`。
- 空 bytes 与不存在快照不同。
- `state` 缺失不得解释为删除已有状态。
- 不允许显式 null。
- state 属于 Host/episode，不属于 guest instance。

#### `expect`

精确单键：

| 字段 | 类型 | 值 |
|---|---|---|
| `output_schema_version` | uint | 固定 1 |

不允许 guest 自行协商另一 output schema。

### 3.2.5 Response 闭集

| 字段 | 类型 | 必填 |
|---|---|---|
| `v` | uint，固定 1 | 是 |
| `disposition` | `ok / error / unknown / refused` | 是 |
| `output` | bstr | 仅 `ok` |
| `state` | map | 仅允许符合条件的成功 dispatch |
| `error` | map | 所有非 `ok` |
| `usage` | map | 可选 |
| `inverse_hint` | map | 仅允许成功 dispatch |

精确条件矩阵：

| disposition | output | state | error | usage | inverse_hint |
|---|---|---|---|---|---|
| `ok` | 必填 | 条件允许 | 禁止 | 可选 | 条件允许 |
| `error` | 禁止 | 禁止 | 必填 | 可选 | 禁止 |
| `unknown` | 禁止 | 禁止 | 必填 | 可选 | 禁止 |
| `refused` | 禁止 | 禁止 | 必填 | 可选 | 禁止 |

进一步限制：

- `observe` 不允许返回 state 或 inverse_hint。
- `inverse`、`teardown` 不允许改变通用 episode snapshot。
- `inverse`、`teardown` 成功时，`output` 为零长度 bstr；实际后置条件由 Cordis writer 核验。
- dispatch 成功的 `output` 必须通过对应冻结业务 schema。
- S1 tool 首版将 `output` 解码为既有 Cordis tool result 所需的 canonical JSON object，不能把任意 bytes 直接作为 `ExecutionResult.value`。
- listener 使用其独立冻结结果 schema，不能复用 model/tool settlement 形状冒充成功。
- 不允许在 output 中返回可以被 Host 自动执行的动态指令。

**[直接观察]** 当前 worker 对 `tool_call` 成功要求 Mapping，并根据 `status` 等字段生成业务 settlement；未知 effect kind 不在该函数支持范围。

依据：`v29/runtime/worker.py:72-105`。

#### `response.state`

与 request.state 具有相同键集，但 revision 语义明确为：

> **候选状态所依据的旧 revision，而不是 guest 建议的新 revision。**

首次写回必须返回 `revision=0`。随后写回必须精确等于 request 的 revision。新 revision 由 Cordis CAS 成功后递增。

#### `response.error`

精确闭集：

| 字段 | 类型 | 要求 |
|---|---|---|
| `code` | text | 对应 disposition 的允许错误码 |
| `detail` | `DetailText` | 必填，可为空 |

detail 仅作已脱敏诊断，不允许包含：

- secret、环境变量、认证头；
- 原始用户 prompt、reasoning；
- SQL、stack trace；
- 未授权路径；
- 原始输入或输出正文。

#### `response.usage`

精确闭集：

| 字段 | 类型 | 说明 |
|---|---|---|
| `fuel_consumed` | `Uint53` | guest 声明的非权威诊断值 |
| `wall_ms` | `Uint53` | guest 声明的非权威诊断值 |

两项必须同时提供。S1 不要求 guest 具备时钟或 fuel introspection，无测量能力时省略整个 `usage`。

Host 的结算预算只采信 G5 receipt、V25 evidence 和 Host 观测，不采用 guest 自报值扣费、退费或证明 deadline。

#### `response.inverse_hint`

精确单键：

`op ∈ delete_row | dispose_child`

只允许提示已冻结 contribution 的同一 op，不创建新的 execution obligation，不替代 contribution.inverse，不携带资源地址、原 effect 或 compensation policy。

### 3.2.6 身份与授权边界

HC 必须区分以下三类数据：

| 类型 | 示例 | 处理方式 |
|---|---|---|
| 权威凭据 | principal、owner、claim token、permit、approval | 只在 Host/授权端口持有 |
| guest 可见摘要 | effect ID、run ID、attempt、fence、generation | Host 构造，只用于关联和确定性业务输入 |
| guest 候选输出 | output、state bytes、inverse_hint | 先验证，再由 Host 请求 authority 写入 |

每次执行前必须联合验证：

1. authenticated principal 与授权范围；
2. effect 当前状态与原 `attempt/fence/owner`；
3. effect 与 run 的真实关联；
4. consumer 与 provider 的冻结 pin；
5. provider fiber、episode、epoch；
6. contribution、contract 与 descriptor digest；
7. artifact、build、attestation、approval；
8. operation 与 budget；
9. lifecycle 状态、cancel 和 generation；
10. 对 S3，external execution 与 obligation 的联合身份绑定。

不能使用三个独立 EXISTS 查询替代联合验证。

**[直接观察]** 现有 G5 association 校验仅逐项验证对应身份，G5 execution receipt 不保存这些身份。

依据：

- `v29/wasm/pgagent_wasm/src/trust_chain.rs:282-323`
- `docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md:98-129`
- `docs/reviews/v29-g5-deviation-ledger.md:85-104`

### 3.2.7 Digest 与 canonical bytes

**[设计裁决]** HC 必须冻结不同用途的 digest 域，所有 SHA-256 输出均为小写 hex。以下字符串按 ASCII/UTF-8 编码，`\0` 表示单个 NUL 字节。

| Digest | 输入 |
|---|---|
| `request_digest` | `"v29.harness.request.v1\0"` + 完整 canonical Harness request CBOR |
| `response_digest` | `"v29.harness.response.v1\0"` + 完整 canonical Harness response CBOR |
| `input_digest` | `"v29.harness.input.v1\0"` + `call.input` 原始字节 |
| `output_digest` | `"v29.harness.output.v1\0"` + 成功 `output` 原始字节 |
| `state_digest` | `"v29.harness.state.v1\0"` + snapshot 原始字节 |
| `binding_digest` | `"v29.harness.binding.v1\0"` + Host 冻结归因对象的 canonical JSON |
| `payload_digest` | 沿用 Cordis：SHA-256(canonical JSON event payload)，不添加新域 |

`binding_digest` 的输入对象必须包含：

- `v`
- `request_actor`
- `effect_id`
- `effect_kind`
- `attempt`
- `fence`
- `claim_owner`
- `fiber_id`
- `episode_id`
- `episode_epoch`
- `request_kind`
- `logical_artifact_id`
- `abi_version`
- `handler_key`
- `operation`
- `contract_digest`
- `descriptor_digest`
- `budget_digest`

条件字段：

- `run_id` 与 `driving_generation` 成对出现。
- 有 pin 时包含 `pin_id`。
- S1 包含 `build_id`、`admission_id`、`approval_id`、`attestation_id`、`artifact_digest`。
- S3 包含 `external_execution_id`、`external_obligation_id`、原 V25 execution attempt、原 fence 和已批准 process profile digest。
- inverse/teardown 需要 `origin_effect_id`；针对 contribution 的 inverse 还包含 `contribution_id`、`contribution_seq`、`inverse_digest`。
- `budget_digest` 对实际生效的 profile budget canonical JSON 使用 `"v29.harness.budget.v1\0"` 域。

该完整对象仅在 Host 权威上下文中构造。事件保存其 digest 与恢复所需的非敏感字段，不复制完整凭据。

**不能混用：**

- G5 raw byte commitment 与 Harness domain-separated digest。
- Cordis effect `input_digest` 与 Harness `call.input` digest。
- process descriptor digest 与 artifact raw bytes digest。
- event `payload_digest` 与 guest `response_digest`。

**[直接观察]** G2 当前 event digest 使用 canonical JSON；G5 receipt 保存独立的 input/output commitments；barrier 已有自己的 digest domains。

依据：

- `v29/cordis/schema_v2.sql:6328-6343`
- `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:167-199`
- `v29/runtime/barrier.py:15-38`

**[设计裁决]** exact replay 不能只比较一个跨域 digest。必须比较冻结身份与相应 canonical 数据；原 bytes 无法恢复时不得合成回复。

### 3.2.8 错误码闭集

错误至少分成 guest 业务层、Host admission/codec 层、authority 层、execution 层。不得将不同层的错误码直接混成同一个 guest 错误字段。

#### Guest response 错误码

| disposition | v1 允许 code |
|---|---|
| `error` | `invalid_input`、`invalid_state`、`handler_failed`、`inverse_failed`、`teardown_failed` |
| `refused` | `unsupported_operation`、`unsupported_schema`、`state_required`、`operation_refused` |
| `unknown` | `outcome_unknown`、`result_unavailable` |

附加约束：

- `inverse_failed` 仅适用于 inverse。
- `teardown_failed` 仅适用于 teardown。
- `ok` 禁止携带 `error`。
- guest 不得返回 `known_not_sent`、`stale_claim`、`approval_invalid` 等需要 Host 权威证明的状态。

#### Host codec / admission 错误码

| 类别 | 允许 code |
|---|---|
| 编码 | `malformed_cbor`、`noncanonical_cbor`、`duplicate_key`、`trailing_bytes` |
| Schema | `unknown_field`、`missing_field`、`invalid_type`、`invalid_value`、`unsupported_version`、`invalid_kind` |
| 资源 | `document_too_large`、`depth_exceeded`、`node_limit_exceeded`、`input_too_large`、`output_too_large`、`state_too_large`、`budget_exceeded` |
| Admission | `association_unverified`、`pin_mismatch`、`artifact_mismatch`、`operation_not_allowed`、`profile_not_admitted` |
| 输出 | `invalid_response`、`output_schema_mismatch`、`invalid_inverse_hint` |

#### Authority / append 错误码

`unauthorized`、`stale_claim`、`stale_generation`、`state_conflict`、`request_conflict`、`attempt_conflict`、`event_conflict`、`sequence_gap`、`invalid_transition`、`terminal_immutable`、`evidence_missing`、`evidence_mismatch`、`stream_sealed`、`projection_unavailable`、`integrity_error`。

G8-S 原有 `producer_payload_conflict` 等错误在联合接口层保留原名，Host 可以将其归类为 `event_conflict`，不得抹去底层原因。

#### Execution adapter 错误码

`executor_unwired`、`guest_trap`、`guest_denied`、`guest_error`、`execution_interrupted`、`execution_uncertain`、`settlement_unavailable`、`reconcile_required`、`internal_error`。

规则：

- 公共 G5 返回 `executor_unwired` 时保留其公开语义，不虚构 native 精确拒绝原因。
- G5/V25 原始 reason code 只作为受控诊断证据，不自动进入新的 guest enum。
- 非白名单异常对外统一为 `internal_error`；具体内部诊断进入受限 evidence。
- `internal_error` 不能自动被解释成 `known_not_sent`。
- 所有新增 code 需通过将来的版本变化或显式合同修订，不允许任意字符串扩容。

### 3.2.9 Disposition 与四标签映射

**核心规则：按可信执行事实分类，不能只看 guest disposition。**

| 来源与条件 | Host / Gateway 结果 | Cordis 处理 |
|---|---|---|
| 有效 `ok`，业务结果完整 | `responded_ok` | `succeeded` |
| 有效 `error`，确定业务失败 | `responded_error` | `failed` |
| 有效 `refused`，guest 已执行并明确拒绝 | `responded_error` | `failed` |
| 有效 `unknown`，尚无确定结局 | `send_uncertain` | `unknown` + debt |
| 可信、完整的 V25 pre-boundary 负证据 | `known_not_sent` | v2 `not_sent` |
| 外部动作可能发生但结果不可判定 | `send_uncertain` | `unknown` + debt |
| S1 有确定 G5 trap/denied evidence | `responded_error` | 已授权执行的确定失败 |
| S1 G5 已确定执行，但 Harness output 不合法 | `responded_error` | 协议失败，不接受候选状态 |
| S1 执行事务结果不可见，不能证明结局 | `send_uncertain` | 保守恢复；必要时 unknown + debt |
| Host admission 在 claim 前拒绝 | 不生成 `ExecutionResult` 结局 | 拒绝请求，零执行 |
| stale/unauthorized authority 操作 | 不生成伪造结局 | 零权威写 |
| V25 已有不可变 settle，但精确响应缺失 | 不生成替代结局 | projection 停止，debt/quarantine |

特殊情况：

1. G5 public `executor_unwired` 本身不产生可信的 V25 pre-boundary 负证据。
2. 纯 S1 已经有合法 claim、且 Host 能确定 G5 拒绝的情况，按宿主执行失败处理，不伪造 V25 execution record。
3. `known_not_sent` 不进入 legacy `settlement_envelope()`。
4. S3 中 guest 的业务 `unknown/error/refused` 不能覆盖 V25 已提交的 physical execution outcome。两层不一致时必须保留 V25 结局，停止正常成功投影并进入对账。
5. `cancelled` 是 Cordis 生命周期结局，不是新增的第五个 V25 disposition。

依据：

- `v29/exec/seam.py:61-75`
- `v29/runtime/worker.py:72-105`
- `v29/runtime/worker.py:217-260`
- `v29/runtime/settlement_projection.py:250-310`

### 3.2.10 大小边界与验证顺序

Host 的校验顺序固定为：

1. 实际传输文档长度。
2. CBOR 结构限制、重复键与 canonical encoding。
3. 顶层版本和字段闭集。
4. 嵌套类型、条件字段与数值范围。
5. operation 与业务 schema。
6. 权威上下文、claim、generation、pin、approval。
7. 实际有效预算和重编码后的文档长度。
8. S1 外层 G5 native envelope 总长度。
9. 执行。
10. G5/V25 执行证据与响应完整性。
11. Harness response、业务输出、候选 state。
12. 最终 authority transaction。

资源检查优先于无界解析；任何失败不得继续执行后续授权动作。

**[直接观察]** G5 的 whole-document ceiling 在测量 guest input 前就会生效。H5 既有 golden input 中已经出现原始业务输入未超过 1 MiB、但 native envelope 超限的情况。

依据：

- `v29/wasm/pgagent_wasm/src/cbor.rs:28-45`
- `docs/reviews/v29-g5-conformance-matrix.md:82-95`
- `docs/reviews/v29-h5-moonbit-report.md:240-268`

**[设计裁决]** 不冻结一个对所有 Harness 请求通用的“最大业务 input 字节数”。必须以实际 canonical 编码长度逐层检查，因为 optional association、state 和 artifact 字段会影响可用空间。

### 3.2.11 S3 的协议兼容边界

S3 仍遵循同一业务 kind、关联、replay、结果和 cancellation 合同，但不得修改 V25 v1 wire schema。

首版按以下方式定界：

- Host 维护逻辑 Harness 调用对象。
- S1 将其编码为完整 Harness CBOR。
- S3 通过由 descriptor 明确批准的 `args.input` 业务映射传递操作和业务输入。
- 不把 Harness CBOR 的裸字节帧直接交给 V25 process。
- 不新增 V25 顶层字段。
- 不以 `reservation` 替代业务 request key。
- 不把任意 process stdout 当作可直接投影的 Harness response。

V25 原有 framing 上限保持不变：

- request ≤ 1 MiB，含终止 LF。
- response ≤ 64 KiB，含终止 LF。
- stderr 保留上限 16 KiB 或 descriptor 更小值。
- response 严格 JSON，不能假定其原始输出本身已是 canonical JSON。

依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:580-620`。

**[待验证]** H4 必须为获准的实际 process descriptor 冻结逐字段 adapter mapping、二进制 state 表示、结果归一化及真实 owner→process round trip。没有获准映射的 process profile 必须拒绝，不允许 H2 伪造 S3 已闭环。

### 3.2.12 Envelope 必备负例

HM 必须至少逐行登记以下向量。每个变体独立计数，不允许用一个“解析失败”泛化所有拒绝。

| ID | 负例 | 预期 |
|---|---|---|
| ENV-01 | 空文档、截断 CBOR | `malformed_cbor` |
| ENV-02 | 顶层或嵌套重复键 | `duplicate_key` |
| ENV-03 | 非最短整数或长度编码 | `noncanonical_cbor` |
| ENV-04 | 非 canonical key order | `noncanonical_cbor` |
| ENV-05 | indefinite-length item | `noncanonical_cbor` |
| ENV-06 | trailing bytes | `trailing_bytes` |
| ENV-07 | 非法 UTF-8、非法 CBOR item | `malformed_cbor` |
| ENV-08 | 顶层或嵌套未知字段 | `unknown_field` |
| ENV-09 | 缺少必需字段 | `missing_field` |
| ENV-10 | uint 被 bool、string、negative 替代 | `invalid_type` |
| ENV-11 | `v=0/2`，或 output schema 不支持 | `unsupported_version` |
| ENV-12 | 未知 kind、kind 大小写变化 | `invalid_kind` |
| ENV-13 | op 与 kind/descriptor 不匹配 | `operation_not_allowed` |
| ENV-14 | 错误 UUID、错误 digest、非规范文本 | `invalid_value` |
| ENV-15 | `run_id/generation` 单独存在 | `invalid_value` |
| ENV-16 | `fence > attempt`、attempt=0 | `invalid_value` |
| ENV-17 | 文档 1 MiB+1、深度 33、节点 65,537 | 对应资源拒绝 |
| ENV-18 | 内层合法但 native 外层超限 | Host 拒绝，零 guest 调用 |
| ENV-19 | state 65,537 B 或超过冻结预算 | `state_too_large` 或预算拒绝 |
| ENV-20 | budget 未知键、字段缺失、超过上限 | schema 或预算拒绝 |
| ENV-21 | `ok` 缺 output，或 `error` 携带 output | `invalid_response` |
| ENV-22 | 非成功响应携带 state | `invalid_response` |
| ENV-23 | observe 返回 state 或 inverse_hint | `invalid_response` |
| ENV-24 | 未知 guest error.code | `invalid_response` |
| ENV-25 | 非法 inverse_hint、额外目标参数 | `invalid_inverse_hint` |
| ENV-26 | guest 注入 principal、permit、producer 或 offset | `unknown_field` |
| ENV-27 | G5 native envelope 被误送给 Harness decoder | 拒绝 |
| ENV-28 | Harness envelope 被误送给 G5 native decoder | 保留原 G5 拒绝 |
| ENV-29 | 伪造但格式正确的 effect/run/pin 组合 | `association_unverified` |
| ENV-30 | 业务 output 无法满足冻结 tool/listener schema | `output_schema_mismatch` |

每个资源负例配套 `limit-1 / limit / limit+1` 正负控制，但若其他外层限制先触发，必须单独记录触发层，不能把 unreachable case 记作 PASS。

---

## 3.3 B — Harness attempt 七事件状态机

### 3.3.1 Attempt 身份与生命周期

**[设计裁决]** 一个 `harness_attempt_id` 表示一次由 Host 授权的业务操作尝试，不表示整个 run、整个 episode 或所有 cleanup 工作。

| 操作 | Attempt 归属 |
|---|---|
| `dispatch` | 一个合法 Cordis 执行 claim |
| `inverse` | 一个 closing 操作中一个确定的 contribution seq |
| `teardown` | 一个合法 closing 目标及其冻结 pin 上的一次清理调用 |
| `observe` | 只读观察已有 attempt，不创建新执行 attempt |

这样可以表示一个 episode 下多个 contribution 的逆序清理，而不需要在同一个 attempt 上重复使用 `inverse_started` 或 `inverse_done`。

#### 防止同一授权创建多个 attempt

Host 必须在同一 authority transaction 内完成以下逻辑：

1. 锁定权威 effect，以及适用的 run、closing/target 行。
2. 根据冻结授权身份读取已有 `prepared`。
3. 若相同授权已存在，返回其原 `harness_attempt_id`。
4. 若相同授权出现不同 binding/input，则 conflict。
5. 只有不存在合法旧 attempt，并且当前 claim 仍有效时，才可创建新 UUID 和 prepared。
6. 两个并发准备者必须在同一锁上串行化。

授权身份至少包括：

`effect_id + attempt + fence + request_kind + target identity`

其中 inverse 的 target identity 是 `contribution_id + contribution_seq`；teardown 是 `episode_id + pin_id/冻结目标`。

不能仅凭不同 UUID 绕过一次性授权。

### 3.3.2 三层枚举

HC 和 HA 必须明确区分：

| 层 | 枚举 |
|---|---|
| Guest request kind，4 种 | `dispatch / inverse / teardown / observe` |
| Cordis attempt event kind，7 种 | `harness.prepared / harness.dispatched / harness.settled / harness.unknown / harness.inverse_started / harness.inverse_done / harness.torn_down` |
| G8-S stream kind，6 种 | `harness.prepared / harness.dispatched / harness.settled / harness.unknown / harness.inverse / harness.teardown` |

不得将 `observe` 注册成隐式第八个 attempt event，也不得合并 inverse 的开始和完成事实。

### 3.3.3 `entity_seq` 的正式语义

上位计划中的 1–7 为候选阶段编号。正式合同将它们解释为**阶段目录编号**，不是数据库中的固定序号。

| 阶段目录 | Event kind |
|---|---|
| P1 | `harness.prepared` |
| P2 | `harness.dispatched` |
| P3 | `harness.settled` |
| P4 | `harness.unknown` |
| P5 | `harness.inverse_started` |
| P6 | `harness.inverse_done` |
| P7 | `harness.torn_down` |

数据库字段固定为：

- `entity_type = harness_attempt`
- `entity_id = harness_attempt_id`
- `entity_seq = 该 attempt 已接受事件的连续序号，从 1 开始`
- `effect_id = 当前操作绑定的 Cordis effect`
- `event_kind = 上述七种之一`

**阶段编号不等于 entity_seq。**

例如：

| 分支 | 实际 entity_seq |
|---|---|
| 正常 dispatch | 1 prepared → 2 dispatched → 3 settled |
| prepared 后崩溃 | 1 prepared → 2 unknown |
| 正常 inverse | 1 prepared → 2 inverse_started → 3 inverse_done |
| 正常 teardown | 1 prepared → 2 dispatched → 3 torn_down |
| unknown 后收到可信迟到结果 | 1 prepared → 2 dispatched → 3 unknown → 4 settled(audit-only) |

这一调整是对上位计划候选模型的显式细化，必须在 HC 和 HL 登记，不得静默保留固定编号与连续序号两种互斥规则。

依据：`docs/plans/v29-cordis-harness-plan-2026-12-26.md:117-140`。

### 3.3.4 Event payload 闭集

事件 payload 使用 Cordis canonical JSON，而非 CBOR。

所有事件都必须满足：

- 禁止未知字段。
- 所有必需字段必须存在。
- 可选字段缺失与显式 null 不等价；v1 不接受 null。
- UUID、digest 和整数规则与 HC 标量定义一致。
- 所有事件摘要 canonical JSON UTF-8 长度 ≤ 65,536 B。
- 不保存业务 input/output 原始 bytes、完整 snapshot、token、secret、raw error detail。
- `payload_digest` 由写者重算，不能接受调用者提交的可信 digest。
- `event_id/global_seq/entity_seq/created_at` 属于 event 行元数据，不重复作为 payload 的 authority 字段。

#### 公共字段集合 `B`

以下字段是每个阶段 payload 的必需字段：

| 字段 | JSON 类型 | 语义 |
|---|---|---|
| `v` | integer | 固定 1 |
| `harness_attempt_id` | UUID string | 必须等于 entity_id |
| `effect_id` | UUID string | 必须等于 event 行 effect_id |
| `request_kind` | string | `dispatch / inverse / teardown` |
| `fiber_id` | UUID string | 冻结目标 fiber |
| `episode_id` | UUID string | 冻结目标 episode |
| `episode_epoch` | positive integer | 冻结 epoch |
| `attempt` | positive integer | 原 claim attempt |
| `fence` | nonnegative integer | 原 claim fence |
| `binding_digest` | DigestHex | 冻结 Host 归因摘要 |
| `request_digest` | DigestHex | Harness request commitment |
| `input_digest` | DigestHex | 业务输入 commitment |

条件公共字段：

| 条件 | 必须出现 |
|---|---|
| 有 run | `run_id`、`driving_generation` |
| S1 | `build_id` |
| S3 | `external_execution_id`、`external_obligation_id` |
| inverse | `origin_effect_id`、`contribution_id`、`contribution_seq` |
| teardown | `origin_effect_id` |
| 有冻结 pin | `pin_id` |

公共字段与条件字段在 attempt 生命周期内不可变化。

#### 阶段专属字段

以下表中的字段与 `B` 合并成精确闭集。`?` 表示按照后续条件允许出现，而不是接收任意扩展。

| Event | 必需附加字段 | 条件附加字段 |
|---|---|---|
| `prepared` | `profile`、`logical_artifact_id`、`abi_version`、`contract_digest`、`descriptor_digest`、`budget_digest`、`state_revision` | `state_digest?`、`supersedes_attempt_id?`、`inverse_digest?`、`inverse_op?` |
| `dispatched` | `execution_lane` | `boundary_digest?` |
| `settled` | `outcome`、`audit_only` | `step_execution_id?`、`response_digest?`、`output_digest?`、`reason_code?`、`receipt_digest?`、`state_revision_after?`、`state_digest_after?` |
| `unknown` | `reason_code`、`debt_id`、`debt_kind` | `step_execution_id?`、`evidence_digest?` |
| `inverse_started` | `inverse_op`、`inverse_digest` | 无 |
| `inverse_done` | `inverse_op`、`result`、`audit_only` | `step_execution_id?`、`receipt_digest?`、`response_digest?`、`reason_code?`、`debt_id?` |
| `torn_down` | `result`、`audit_only` | `step_execution_id?`、`receipt_digest?`、`response_digest?`、`reason_code?`、`debt_id?` |

字段约束：

| 字段 | 规则 |
|---|---|
| `profile` | `s1_wasm / s3_process`；S3 仅 H4 获准后启用 |
| `execution_lane` | `g5 / v25` |
| `state_revision` | 无初始快照时为 0 |
| `state_digest` | 有快照时必填 |
| `supersedes_attempt_id` | 只在独立授权的新 attempt 中出现 |
| `inverse_op` | `delete_row / dispose_child` |
| `inverse_digest` | 必须等于原 contribution 的已验证 digest |
| `boundary_digest` | 仅 V25，引用已 committed boundary |
| `outcome` | `succeeded / failed / not_sent / cancelled` |
| `result` | `applied / failed` |
| `audit_only` | JSON boolean |
| `debt_kind` | 当前操作对应的 `execution / dispatch / inverse / cleanup / settlement` |
| `reason_code` | HC 错误闭集或已明确映射的恢复原因 |
| `receipt_digest` | 对既有权威 receipt 所定义的 digest 引用，不编造新 receipt |
| `evidence_digest` | 经核验的既有证据摘要 |

恢复原因补充闭集：

`prepared_interrupted / dispatch_interrupted / receipt_unavailable / settlement_interrupted / late_evidence / inverse_failed / teardown_failed / restore_ambiguous`。

条件要求：

1. `prepared` 的 `inverse_op/inverse_digest` 仅 inverse 必填。
2. S1 有真实 G5 receipt 时必须保存其 `step_execution_id`；pre-guest refusal 不伪造 step ID。
3. 有合法 guest response 时保存 `response_digest`；没有合法 response 时不得合成。
4. `succeeded` 必须有通过业务校验的输出摘要；成功的零长度 output 也要计算摘要。
5. `failed/not_sent/cancelled` 必须有原因；不得携带伪造成功 output。
6. `not_sent` 必须能核验相应负证据。
7. `state_revision_after` 与 `state_digest_after` 成对出现，且只能用于成功、实际 CAS 已提交的 dispatch。
8. `inverse_done/torn_down` 的 `result=failed` 必须有 `reason_code/debt_id`；不表示资源已释放。
9. `audit_only=true` 禁止 state 写回字段，禁止创建第二份 settlement。
10. V25 外部效果的 terminal 摘要需要能够通过 authority 引用恢复其已提交事实。

**[待验证]** H1 必须用 exact-keys 与条件分支测试证明所有合法、非法组合。不能仅以 JSON object 类型或 regex 校验替代关系验证。

### 3.3.5 合法状态迁移图

#### Dispatch

```text
初始
  → prepared
      → dispatched
          → settled
          → unknown
      → unknown
      → settled〔仅可信 pre-dispatch 非执行／取消事实〕
```

- 正常 `succeeded` 必须有 dispatched。
- 有已验证执行失败也必须保留相应执行事实。
- `prepared → settled` 不允许用于伪造“未记录 dispatched 的成功”。
- 对于明确的 Host admission failure，在 authority 已接受 claim 且能够证明没有执行时，可保留确定性失败结局，但不得将其冒充 V25 `known_not_sent`。

#### Inverse

```text
初始
  → prepared
      → inverse_started
          → inverse_done(applied)
          → inverse_done(failed + debt)
          → unknown
      → unknown
```

`inverse_started` 是该分支的执行开始事件，不再重复追加 `dispatched`。

#### Teardown

```text
初始
  → prepared
      → dispatched
          → torn_down(applied)
          → torn_down(failed + debt)
          → unknown
      → unknown
```

#### Observe

```text
已有权威快照 / attempt
  → 只读观察
  → 返回观察结果或拒绝
```

observe 不创建执行 attempt，不改变业务状态、claim、delivery、debt、producer 或 stream。若经 G5 执行纯观察 guest，G5 自身的 execution evidence 仍适用；不得将这种执行证据解释成业务写入权限。H3 的权威 observer 读取不要求调用 guest。

### 3.3.6 终态与迟到审计

每个 attempt 只有一个逻辑执行结局：

- dispatch：普通 settled 或 unknown。
- inverse：普通 inverse_done 或 unknown。
- teardown：普通 torn_down 或 unknown。

允许的唯一额外 terminal 后事件是：

| 已有结局 | 新证据 | 允许的事件 |
|---|---|---|
| dispatch unknown | 可信确定结局 | `settled(audit_only=true)` |
| inverse unknown | 可信确定结局 | `inverse_done(audit_only=true)` |
| teardown unknown | 可信确定结局 | `torn_down(audit_only=true)` |

每个 attempt 最多一条对应的 terminal late-audit annotation。

约束：

- 晚到证据不得覆盖 unknown。
- 已有确定结局后到达 unknown 通知不创建新的业务事件。
- 相同晚到证据重复时 exact replay。
- 相同审计槽位出现不同证据时 conflict，转入人工/权威对账。
- 不创建新的 claim、新的执行 permit 或新的 effect outcome。
- 即使 stream 尚未 seal，`audit_only=true` 也走 events-only，避免让展示流将 unknown 误读为恢复成功。
- 已有普通 `settled` 后产生的其他异常证据，使用现有 debt/resolution/annotation 路径，不重复插入第二条 Harness settled。

冻结 episode 或 run 的当前状态不能作为拒绝所有历史审计的唯一依据；审计必须单独鉴权并证明其与历史 attempt 的绑定。

### 3.3.7 从事件恢复状态

禁止使用：

> `max(entity_seq)` 所在行的 kind = 当前逻辑状态。

必须使用显式 fold。

输入：同一实体按 `entity_seq ASC` 排列的事件。

输出至少包括：

| 派生字段 | 语义 |
|---|---|
| `operation` | 原始 dispatch/inverse/teardown |
| `identity` | 冻结 binding 与 claim 身份 |
| `execution_state` | `prepared / dispatched / inverse_started / completed / unknown` |
| `outcome` | 原始不可变执行结局或未确定 |
| `cleanup_result` | `not_applicable / pending / applied / failed / unknown` |
| `debt_ids` | 已关联债务引用 |
| `last_entity_seq` | 最新已接受实体事件位置 |
| `late_audit` | 无或一条已验证迟到审计摘要 |
| `projection_state` | 由 G8-S 事实验证，不从最大序号猜测 |

折叠规则：

1. 第一条必须为 `prepared` 且 `entity_seq=1`。
2. 后续序号必须连续。
3. 公共身份字段逐条匹配 prepared。
4. 每一条事件都必须通过合法状态迁移表。
5. 普通终态一旦产生不可替换。
6. late audit 只更新 `late_audit`，不更新 `outcome`。
7. debt 引用不等于 debt 已解决；当前 debt 状态必须从 Cordis debt authority 读取。
8. 缺事件、跳号、重复语义槽、跨身份引用或非法转移时返回 `integrity_error`，停止自动执行。

时间复杂度为单 attempt `O(n)`，额外状态 `O(1)`，其中 v1 一条合法链最多四条事件。无需建立第二份权威状态表。

### 3.3.8 Append 语义：exact replay / conflict / stale

未来窄 append 接口的逻辑输入包括：

- 已认证的 Host 调用上下文。
- 目标 effect/attempt identity。
- 期望的上一实体序号。
- 期望阶段与 event kind。
- 已规范化的阶段 payload。
- 适用的 claim、generation、pin、receipt/evidence 引用。
- 普通追加或受控审计操作。

Host 不得提交可信的 `event_id`、`global_seq` 或 producer identity。

逻辑结果闭集：

| disposition | 含义 |
|---|---|
| `committed` | 新事件和要求的投影已经在同一事务提交 |
| `replay` | 返回既有相同事实，不产生新写入 |
| `conflict` | 相同 identity/槽位存在不同事实 |
| `stale` | 原 claim、generation、revision 或期望前序失效 |
| `refused` | 非法权限、形状、状态迁移或证据 |
| `unknown` | 提交结果不可见，必须重读 |

该 append disposition 与 Guest disposition、V25 四标签相互独立。

#### 判定顺序

1. 认证调用者及历史记录读取权限。
2. 校验输入形状、canonical bytes 和目标范围。
3. 锁定相应权威对象。
4. 对请求的语义槽位查询已有事件。
5. 已存在且完整身份、事件类型与 canonical payload 一致，返回 replay。
6. 同槽位不同事实，返回 conflict。
7. 对需要新写入的操作重新核验 claim、generation、pin、lease 或审计授权。
8. 检查 expected predecessor 与状态迁移。
9. 预检所需 authority settlement、CAS 和投影条件。
10. 仅在全部接受后分配 `global_seq`。
11. 原子提交所有必需事实。
12. 提交 ACK 丢失时只重读，不重新执行 guest/process。

**Replay 可以在原 claim 已失效后返回历史事实，但只能通过已授权的只读历史身份核验。** 它不恢复旧 claim，不获得继续追加权限。

#### 语义槽位

| 槽位 | 可接受事件 |
|---|---|
| `prepare` | prepared |
| `start` | dispatched 或 inverse_started，依操作类型而定 |
| `terminal` | settled / unknown / inverse_done / torn_down 中的一个普通结局 |
| `late_audit` | 对应操作的一条 audit-only completion |

`UNIQUE(entity_type,entity_id,entity_seq)` 是最后一道存储保护，不是语义槽位检查的替代。

#### 特殊输入处理

| 输入 | 结果 |
|---|---|
| 首条不是 prepared | `refused / invalid_transition` |
| expected seq 超过下一位置 | `refused / sequence_gap` |
| 已有槽位且内容完全相同 | `replay` |
| 已有槽位且内容不同 | `conflict / event_conflict` |
| 预期前序过期且不存在 exact replay | `stale` |
| stale worker 尝试追加新结果 | `stale / stale_claim` |
| 终态后再次要求普通 settlement | `refused / terminal_immutable` |
| 拿新 attempt UUID 重用同一授权 | 返回既有 identity 或 `attempt_conflict` |
| 相同 request key 但不同 canonical request | `request_conflict` |

以上所有非 committed 情况不得消耗新的 event allocator 序号，不得推进 producer 水位。

### 3.3.9 事务与崩溃恢复

#### S1：PG 内 pure-step

**[设计裁决]** S1 使用两个明确的持久化边界：

**事务 T1：prepare**

- 核验 claim、冻结 pin、artifact、budget、目标 episode。
- 创建或恢复唯一 prepared。
- 在适用情况下由 G8-S 同事务投影。
- 提交后才允许进入执行阶段。

**事务 T2：execute and finalize**

- 重验原 claim、generation 和 episode revision。
- 记录开始事件。
- 调用真实 G5 `execute_step`。
- 解析并验证结果及对应 receipt。
- 对成功候选状态执行 CAS。
- 通过原 Cordis authority 完成 effect 结算。
- 追加对应 terminal attempt event。
- 对仍开放的 stream 执行同事务投影。
- 全部提交，或整笔回滚。

G5 的 receipt、业务 settlement、episode CAS 和 terminal event 不得在相互无证明关联的提交中分裂。

若现有 DriverPort 或 gateway 无法提供这一事务组合，H2 必须停止并登记所需的 additive authority/composition 接口，不能以多个独立提交冒充原子性。

#### S3：外部 process

S3 必须保持独立事务与外部执行边界：

```text
Cordis claim / prepared commit
  → ExternalObligation 独立提交
  → V25 intent / claim
  → committed boundary
  → reread / revalidate / IdleGuard
  → 单次 process 动作
  → 本地 evidence
  → V25 record_outcome / settle
  → Cordis settlement projection
  → Harness terminal event
```

`dispatched` 只能引用已经验证的 V25 boundary。若 owner 单次调用内部没有安全的中途事件回调，就在恢复/投影时依据已提交 boundary 补记缺失的 started fact；不能为了事件实时性拆开 permit custody 或在 IdleGuard 中插入 SQL。

在缺少不可变 V25 事实时不得绕过 owner 人为完成 chain。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:507-555`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:42-62`

#### 崩溃窗口矩阵

| ID | 窗口 | 恢复行为 | 禁止 |
|---|---|---|---|
| CR-01 | prepared 提交前崩溃 | 重读 authority，确认是否有 prepared | 把 ACK 丢失当成不存在 |
| CR-02 | prepared 已提交，无后续事实 | 等 owner 停止或 lease expiry + grace；无确定结局则 unknown + debt | 自动重发 |
| CR-03 | G5 已返回，T2 未提交 | 重读 transaction 结果；回滚后无法确认则按未决 attempt 恢复 | 使用进程内返回值冒充持久 receipt |
| CR-04 | G5 receipt 与 terminal 同事务提交，ACK 丢失 | 读取已提交链并 replay | 再次 `execute_step` |
| CR-05 | 存在孤立 G5 receipt，缺可信关联 | quarantine/debt；只能使用可证明的历史关联 | 按 PID、时间或相同 input 猜测 |
| CR-06 | 外部 obligation planned，无已确认 claim | 由既有 service/reconciler 依据 CAS 分类 | Harness 自行推断未发送 |
| CR-07 | V25 boundary 已提交，动作结局未知 | reconcile original，未知则 unknown + debt | 自动重新启动进程 |
| CR-08 | V25 settled，Cordis 未投影 | 优先 `SettlementProjectionWriter`，零外部动作 | 重新执行 |
| CR-09 | V25 responded，ToolResultRecord 缺失 | 停止 projection，追加 settlement debt/quarantine | 伪造 response 或改原 outcome |
| CR-10 | unknown 后迟到可信 completion | events-only late audit | 覆盖 unknown |
| CR-11 | inverse_started 后崩溃 | 检查权威后置条件、receipt 与原 attempt；无法确认则 inverse debt | 自动重复 inverse |
| CR-12 | teardown 失败或取消 | cleanup debt，保持 barrier 限制 | 伪造 torn_down(applied) |
| CR-13 | PG restore 或 owner generation 不连续 | 默认关闭 dispatch，在恢复世代完成对账 | 以缺行推断 not_sent |
| CR-14 | allocator/entry/event 任一步失败 | 全事务 rollback | 保留半份投影 |

`prepared` 后无 settled 进入 unknown 是保守兜底，不覆盖已经能够证明的确定结局或已提交的 V25 权威事实。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:557-579`
- `v29/runtime/worker.py:155-250`
- `v29/runtime/settlement_projection.py:250-310`

### 3.3.10 Debt 与 terminal barrier

| 操作 | 未决责任 |
|---|---|
| tool dispatch unknown | `execution` |
| listener dispatch unknown | `dispatch` |
| inverse unknown 或失败 | `inverse` |
| teardown/cleanup 失败 | `cleanup` |
| 已有执行事实但无法安全投影 | `settlement` |

已有 Cordis writer 已创建同一债务时必须复用，不重复插入。新的 debt 必须由合法的 Cordis writer 创建。

若对应 writer 未覆盖某种新增失败类别，H1/H3 必须先提出明确 additive authority 扩展需求；migration 18 不因本计划而获得直接改写任意 debt 的权限。

**[直接观察]** G4 现有 barrier 六阶段：

`drain → recheck → assemble → publish → teardown → ready_for_successor`

依据：`v29/runtime/barrier.py:1-38`。

**[设计裁决]**

- 不增加第七阶段。
- Harness `unknown` 是 attempt 结局，不是 run terminal。
- `blocked_unknown` 不触发 stream seal。
- 未解决的 execution/dispatch/inverse/compensation/settlement debt 阻止 ready。
- 未完成 cleanup 及待处理的追加 resolution 阻止 successor。
- `accepted_unknown` 不变成 success，仍受原设计的 dispose/successor 限制。
- terminal 与 published barrier digest 不因迟到 evidence 重写。
- 不以 stream 已封口推断 readiness 已满足。
- delivery debt 不得被误用为阻止所有 successor 的统一条件。

依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:318-351`。

---

## 3.4 Episode CAS、observe、inverse 与 teardown

### 3.4.1 Episode snapshot 逻辑合同

**[设计裁决]** Episode 拥有 Harness snapshot。一个 episode 在一个冻结 body binding 下只有一个当前 snapshot。

H3 必须实现的逻辑状态：

| 字段 | 类型 | 初始值 |
|---|---|---|
| `episode_id` | UUID | 已有 episode |
| `fiber_id` | UUID | 该 episode 所属 fiber |
| `episode_epoch` | positive integer | 原 episode epoch |
| `binding_digest` | DigestHex | 绑定 body、contract、descriptor 的稳定状态身份 |
| `revision` | nonnegative integer | 0 |
| `state_bytes` | bytes | 无快照 |
| `state_digest` | DigestHex | 无快照 |

注意：snapshot 的 `binding_digest` 是稳定的 episode/body identity，不得使用随 attempt/fence 变化的 attempt `binding_digest`。HC 应将此字段明确命名为 `snapshot_binding_digest`，其域为 `"v29.harness.snapshot-binding.v1\0"`，输入为稳定的 fiber、episode、epoch、artifact、ABI、contract 和 descriptor 身份。

`committed_view`、`iterator`、`episode_epoch` 与 snapshot revision 具有不同语义，不允许直接借用现有字段隐藏新的状态机。

**[待验证]** H3 必须先验证既有 episode 持久化模型能否无损承载这组逻辑状态。如不具备，需要独立 additive migration、guard、profile 协调和写域裁决，不得回改已发布的 migration 18。

### 3.4.2 CAS 规则

Host 执行成功后：

1. 读取 response.state。
2. 没有 `state` 时保持原 snapshot，不递增 revision。
3. 有 `state` 时校验旧 revision 与 request 同值。
4. 锁内重新核验 fiber、episode、epoch 与 `snapshot_binding_digest`。
5. 确认 operation 允许写回且 episode 尚未失效。
6. 仅当权威 revision 等于请求旧 revision 时写入。
7. Host 将 revision 精确递增 1。
8. 由 Host 从新 bytes 计算 digest。
9. 与对应 Harness terminal event 和业务 settlement 一起提交。

CAS 冲突：

- 不覆盖较新状态。
- 不自动重新执行 guest。
- 不以“读取最新 snapshot 后重复 send”修复。
- 不提交带有错误 state 的成功结局。
- 若已经发生外部执行，保持外部不可变结局并进入 settlement debt/reconcile。
- revision 溢出时 fail closed，不 wraparound。

### 3.4.3 Observe

observe 只允许读取：

- 已授权的 frozen invocation context；
- 已授权的 episode snapshot；
- 已有 attempt 事实摘要；
- 明确允许的 debt/terminal 观察结果。

不允许：

- 任意 SQL、通用 query handle；
- 将 observe 结果当作 claim；
- 修改 snapshot；
- 创建 execution permit；
- 调整 control sequence、lease 或 generation；
- 通过 observe 触发 process、provider、inverse 或 teardown。

**[直接观察]** 当前 G5 不提供 host import，主设计将 query handle、invoke 和 reentry 分配给 G7。

依据：

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:454-479`
- `docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:9-30`

### 3.4.4 Inverse 与 teardown

H3 必须使用以下顺序：

1. 读取 closing episode 和持久化逆序游标。
2. 按 `contribution.seq DESC` 获取待处理项。
3. 锁定 contribution，核验原 ownership、epoch、descriptor、contract 与 inverse digest。
4. 验证不存在阻塞 release 的 live pin。
5. `child` 必须满足现有 child disposal/tombstone 后置条件。
6. 为这一 seq 创建或恢复唯一 inverse attempt。
7. 在 Host 内验证 closed-op；guest 只能返回候选判断，实际资源变更由 Cordis 合法 writer 执行。
8. 只有权威后置条件成立才追加 `inverse_done(applied)`。
9. 失败或无法证明时登记对应 debt，不写虚假 released 状态。
10. teardown 必须沿原始冻结 pin；不得重新解析 latest。
11. 只有所有 seq 都已应用、已结算或按设计合法入债后，才允许推进原有 close 判定。
12. dispose、successor 另按现有 debt 和 barrier 条件重验。

空 contribution 集合不要求伪造 inverse 事件。已处理的相同 seq 只能 replay，不重复执行。

不支持的 descriptor 扩展进入 H3 的单独前置变更申请，不属于 migration 18。

---

## 3.5 C — G5H / G8-S 联合接口

联合接口必须独立冻结在 HA：

`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`

HC 引用 HA，不重复维护第二份完整 producer、cursor、terminal 规范。

### 3.5.1 唯一写者与调用接口

**[设计裁决]**

- G5H 定义七个 Harness event 的业务语义、关联身份及阶段 validator。
- G8-S 定义六个 stream kind 的 registry binding、producer CAS、entry、cursor 与 seal。
- 正常写入通过 migration 17 提供的内部事务型 stream append 能力完成。
- migration 18 的窄 Harness writer 负责验证 Harness 调用合法性，再委托该内部能力完成有投影的 append。
- G8-S 不重新解释业务 settlement。
- G5H 不直接写 `run_stream_entries`。
- guest 不直接接触 stream writer。

逻辑正常接口：

`append_harness_control(validated_attempt_fact, expected_predecessor) → append_result`

逻辑审计接口：

`append_harness_audit(verified_historical_fact) → audit_result`

上述为合同层操作名称，不规定 H0 创建两个 SQL 函数。migration 18 可通过同一窄入口的两个受控分支承载；操作模式由权威事实决定，不接受 guest 任意选择。

### 3.5.2 六种 stream kind 的 registry

| Cordis event | G8-S stream kind | schema_id | validator_version |
|---|---|---|---|
| `harness.prepared` | `harness.prepared` | `v29-harness-prepared-v1` | 1 |
| `harness.dispatched` | `harness.dispatched` | `v29-harness-dispatched-v1` | 1 |
| `harness.settled` | `harness.settled` | `v29-harness-settled-v1` | 1 |
| `harness.unknown` | `harness.unknown` | `v29-harness-unknown-v1` | 1 |
| `harness.inverse_started` | `harness.inverse` | `v29-harness-inverse-v1` | 1 |
| `harness.inverse_done` | `harness.inverse` | `v29-harness-inverse-v1` | 1 |
| `harness.torn_down` | `harness.teardown` | `v29-harness-teardown-v1` | 1 |

stream projection 的公共 descriptor 来自 event，至少包含：

- 原 `global_seq`。
- 原 event kind。
- `harness_attempt_id`。
- `entity_seq`。
- 映射后的 stream kind。
- 经过授权的 payload 摘要。
- 原 `payload_digest`。

`harness.inverse` 的两种形态由其来源 `event_kind` 精确区分：

- `inverse_started`。
- `inverse_done`。

reader 可以派生 `phase=started/done`，但该字段属于展示 projection，不改变 event payload 与 digest。

`harness.teardown` 的来源固定为 `harness.torn_down`。

不对同一 Harness 事实同时写一条 `harness.*` event 和一条 `run_stream_chunk` 包装 event。每个可投影的 Harness 事件只能使用一个 allocator 序号、一个 authoritative event 和一条对应 entry。

### 3.5.3 Stream 与 producer identity

| 字段 | 冻结值 |
|---|---|
| `stream_id` | `control:<run_id>` |
| `producer_id` | `harness:<harness_attempt_id>` |
| `identity_kind` | `harness_attempt` |
| `identity_id` | 该 attempt 的 UUID 文本 |
| `producer_seq` | 当前 producer 已接受的可投影事件数 + 1，从 1 开始 |
| `retention_class` | 与 G8-S 权威 control event 相同的获准 retention class |

所有身份均由 Host 从受控 authority 上下文派生。guest、客户端 DTO 和业务 output 均不得指定 producer 或 stream identity。

无 run 的合法 lifecycle 操作：

- 允许写 Cordis events。
- 不创建虚构 run。
- 不创建 stream entry 或 producer 水位。
- 不进入 run cursor。

### 3.5.4 `producer_seq` 是否等于 `entity_seq`

**结论：不冻结二者恒等。**

`entity_seq` 表示当前 attempt 的全部权威事件位置；`producer_seq` 表示当前 producer 的可投影控制事件位置。

正常 run-scoped 事件在没有排除项时两者数值可以相同，但不能将此实现结果提升为永久合同。

明确排除：

- `audit_only=true`。
- sealed stream 后仅允许审计的事实。
- 无 run 的 attempt。
- 未形成合法 Harness 事件的 observe。

上述排除项不推进 producer 水位。

**[推断]** 将二者强制绑定会让 events-only 审计与 producer 连续性发生矛盾，也会使未来合法非投影事件形成虚假 gap。

### 3.5.5 去重与新 attempt

G8-S 去重键：

`(run_id, stream_id, producer_id, producer_seq)`

规则：

| 情况 | 处理 |
|---|---|
| 相同 key、相同冻结身份与 payload digest | 返回既有 entry，零新写 |
| 相同 key、不同 digest 或 source event 绑定 | `producer_payload_conflict` |
| 下一合法 seq | 接受 |
| 超过下一 seq | gap，拒绝 |
| 已过期且无法证明原 entry | 显式 expired/无法恢复，不创建新 identity |
| ACK loss | 使用原 producer、原 seq 重读 |
| 新授权 attempt | 新 UUID、新 producer，seq 从 1 开始 |

新 attempt 必须引用 `supersedes_attempt_id`，并满足独立授权条件。V25 物理重试还必须满足其原有 durable new-attempt policy。

`send_uncertain` 不允许触发自动新 attempt。

依据：

- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:274-322`
- `docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:100-123`
- `docs/plans/v29-hatchet-streaming-research-2026-12-26.md:84-159`

### 3.5.6 正常 append 的原子性与锁

HA 必须冻结以下逻辑顺序：

1. 认证、输入及业务闭集检查。
2. 按统一权威锁纪律取得对应 run 锁。
3. 取得需要的 effect、episode、contribution 等业务锁并重验。
4. 查询已存在语义槽和精确 replay。
5. 检查 run terminal 与 stream sealed 状态。
6. 在同一事务内校验 producer identity 与 `next_seq`。
7. 仅对真正的新事实推进 producer CAS。
8. 通过现有 Cordis allocator 取得一个 `global_seq`。
9. 写入 authoritative Harness event。
10. G8-S 使用相同 `global_seq` 创建对应 entry。
11. 提交相关业务事实。
12. 提交后允许 best-effort wake。

不允许：

- 在 producer 去重之前预留 Harness 的 `global_seq`。
- 在 Python 中缓存将来的 offset。
- 先提交 event，再依赖异步任务补 control entry。
- 为 entry 再分配一个 `global_seq`。
- 在持锁期间进行外部 IO。
- 使用 G1 未实现的 allocator stub 假装已有可用 API。

**[直接观察]** G8-S WP2 已明确要求 dedupe 在 allocator 之前，且 G1 allocator helper 仍是 stub。

依据：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:677-717`。

**[待验证]** WP0 必须对 G2 `advance`、G4 barrier、G4R readiness/debt、G8-S terminal trigger 和 G5H writer 的完整锁图进行交叉审计。上述顺序是新增路径的目标约束，不是现有全部 writer 已经无环的证明。

如果既有 writer 需要在取得 allocator 锁后再等待尚未持有的 producer/run 锁，则应在 WP0 停止并调整事务组合，不得将死锁风险推迟至 closeout。

### 3.5.7 Terminal 集合与 seal

**[直接观察]** 当前 `RuntimeWorker.TERMINAL_STATUSES` 为：

- `terminal_success`
- `terminal_failure`
- `terminal_cancelled`
- `terminal_blocked`

依据：`v29/runtime/worker.py:43-49`。

**[设计裁决]** HA 将以上四项冻结为本次联合接口的 terminal 集合。

以下均不自动 seal：

- Harness attempt `unknown`。
- run `blocked_unknown`。
- pending cleanup。
- 待确认 cancel。
- waiting interaction。
- compensating。
- 单个 tool/listener 已结算。
- guest 返回 `refused` 或 `error`。

G8-S 的 `run_stream_closed` marker：

- 由 migration 17 的 G8-S writer 和 validator 独占。
- 在 run 首次进入已确认 terminal 集合时提交。
- 同一 stream incarnation 只生成一次。
- `terminal_global_seq` 是该 incarnation 的最终 stream 高水位。
- 不新增或修改现有六阶段 barrier。
- 后续 Cordis events 可以具有更大的 `global_seq`，但不因此变成 stream entry。

### 3.5.8 解决 sealed stream 与 late audit 冲突

**正式裁决：正常 append 继续拒绝；受控 late audit 只写 events。**

| 场景 | Cordis event | stream entry | producer 水位 | effect/debt |
|---|---|---|---|---|
| 正常 append，run 开放 | 新事件 | 新 entry | 推进 | 按 authority 正常处理 |
| exact replay | 返回旧事件 | 返回已有 entry | 不变 | 不变 |
| seal 后普通新 append | 拒绝 | 无 | 不变 | 不变 |
| seal 后历史 attempt 的可信迟到 completion | 允许受控审计事件 | 无 | 不变 | 不覆盖既有结局 |
| 未 seal 的 unknown 迟到可信 completion | 允许受控审计事件 | 无 | 不变 | 不覆盖 unknown |
| 伪造 late 或无历史绑定 | 拒绝 | 无 | 不变 | 不变 |
| 无 run 的合法 closing 事实 | 允许 | 无 | 不适用 | 由 lifecycle writer 处理 |

#### 受控审计路径的条件

必须同时满足：

1. 存在该 attempt 的 prepared 事实。
2. 存在能够证明历史授权的 binding。
3. 存在已经确定的原始业务结局，或能从独立 Cordis/V25 authority 核验其历史终态。
4. 新 evidence 与该历史 attempt 精确关联。
5. 当前调用者具有历史审计追加权限。
6. 没有冲突的既有 late-audit 槽位。
7. 写入不会改变已发布 outcome、pin、snapshot、readiness、successor 或 seal。

禁止将过期的普通 worker token 当成 late-audit 权限。

若原 settling transaction 根本未完成，且现有 authority 无法证明其历史结局，则不能仅凭迟到回复伪造 `settled`。必须进入 recovery/debt 路径。

#### 两种并发顺序

**Append 先取得 run 锁：**

- 完成 event + entry。
- terminal writer 等待。
- terminal marker 随后提交。
- marker 的 stream 高水位覆盖此前 entry。

**Terminal 先取得 run 锁：**

- 提交 closed marker 与最终水位。
- 普通 append 看到 closed 后拒绝，零写。
- 只有独立满足审计条件的请求，才可通过受控 events-only 路径获得新的 Cordis 序号。
- 此序号可以大于 marker，但不得改变 marker 与 stream incarnation。

在同一业务事务中既产生最后一个可投影 Harness 结局又导致 run terminal 时，必须先完成该结局的正常 event+entry，再执行 terminal seal。若已有 terminal trigger 调用顺序使这一点无法证明，WP0/H1 必须停止并重新裁决集成点。

### 3.5.9 Cursor、历史 run 与 retention

冻结以下边界：

| 项目 | G8-S | G5H |
|---|---|---|
| cursor | `v29-stream-cursor/v1` | 不另建 |
| 位置 | `after_global_seq` | 仅用于引用 |
| G4 session v1 | 保持 `after_event_seq` | 不混用 |
| principal | authenticated subject | 不信任 guest |
| historical run | 按 stream 固化身份授权 | 不跟随 successor |
| terminal | reader 追平 `terminal_global_seq` 后结束 | 不额外推进 |
| late audit | 不从 sealed stream 返回 | 单独授权的 event/audit 读面 |
| 过期 | `cursor_expired + window_start` 或明确 gap | 不重新执行以补数据 |

Harness 控制事件采用以下 retention 约束：

- 使用 G8-S 与权威 control event 对应的同一获准 retention class。
- 不为 Harness 单独建立第六种 retention authority。
- 去重证据必须覆盖全部允许的 replay 窗口。
- 业务债务未解决或存在恢复依赖时，不得因 stream 展示过期删除必要的权威事实。
- payload 只承载摘要；大字节使用既有获准 immutable reference，不使用 G5 artifact CAS 冒充通用存储。
- G8-S 草案中的默认 7 天仅作为展示 retention 目标，不能直接升级成 Harness 权威事件的删除策略。

**[待验证]** 当前提供的上下文没有完整 R1–R5 的逐类定义。HA 必须将其标为 WP0 的明确前置项：按正式 retention 文档确定真实 class ID、最短保留窗口及恢复引用规则。无法确认时，禁止启用 Harness stream retention 删除；联合 retention 条款不得标记为 FROZEN。

依据：

- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:254-281`
- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:309-370`
- `docs/plans/v29-hatchet-streaming-research-2026-12-26.md:127-180`

### 3.5.10 G8-S WP0/WP1/WP2 必须同步的条款

HA 是 H0 唯一新增的联合规则来源。以下是对 G8-S 当前草稿的**规范性修订要求**，不要求 H0 修改未跟踪的 deep plan 文件本身。

#### WP0 — Contract freeze

| ID | 当前冲突或缺口 | 必须同步的结论 |
|---|---|---|
| WP0-01 | 只协调 G7 的 17/18 | 同时协调 G5H，冻结 G8-S=17、G5H=18 |
| WP0-02 | producer identity 不含 Harness | 加入 `harness_attempt` |
| WP0-03 | 未定义 Harness stream_id | `control:<run_id>` |
| WP0-04 | 未定义七阶段与六 kind 映射 | 采用 HA registry 表 |
| WP0-05 | 未区分 event 与 entry 的 terminal 拒绝 | 正常 append 拒绝，授权 late audit events-only |
| WP0-06 | 未闭合 validator 所有权 | 17 管 stream schema；18 管 Harness event 业务 schema |
| WP0-07 | 未证明 mixed writer 锁图 | 联合审计 run、effect、producer、allocator、barrier |
| WP0-08 | retention 未逐类映射 | 明确 control class、重放窗口、未决债务保留 |
| WP0-09 | terminal 集合未明确 | 与现有四个 run terminal 状态一致 |
| WP0-10 | 未定义无 run lifecycle | events-only，不伪造 stream |
| WP0-11 | 未定义 feature disabled 行为 | 不启动要求 stream 的新 run-scoped Harness attempt |
| WP0-12 | §13.4 无 G5H/G8-S 联合路径 | 分别登记并走正式路径裁决 |

#### WP1 — Migration 17

| ID | 必须同步的实现合同 |
|---|---|
| WP1-01 | 17 先落地，独立安装时不依赖尚不存在的 18 |
| WP1-02 | 提供所有必需的受控内部 append/CAS/allocator/entry 能力 |
| WP1-03 | 提供 sealed 状态判定与 `run_stream_closed` marker validator |
| WP1-04 | 能将来源 event kind 与展示 stream kind 分开映射 |
| WP1-05 | 可注册 HA 六种 stream schema；在 18 未安装、未通过业务验证前不可由普通调用者直接发布 Harness fact |
| WP1-06 | G8-S 通用入口拒绝伪造 `harness_attempt` identity |
| WP1-07 | 不静态依赖 migration 18 内的函数，不产生循环依赖 |
| WP1-08 | 只在真实注册 17 后迁移 unknown probe 至 18 |
| WP1-09 | 17 自有 manifest、guard、完整 profile 和 ACL 证据 |
| WP1-10 | stream disabled 不产生新的 stream 写入，既有恢复事实不得被错误解释为未执行 |

注册方式明确为：17 预留并拥有六种投影 schema 的 registry 定义及内部受限分派能力；18 的合法 Harness writer 是这些 schema 的业务调用方。17 不需要修改冻结 G2 validator 来提前认可尚未生效的 Harness 业务事件。

#### WP2 — Append writer

| ID | 必须同步的验证 |
|---|---|
| WP2-01 | Host 派生 producer，guest 自报拒绝 |
| WP2-02 | 同 seq 同 digest 返回旧 entry，零 offset |
| WP2-03 | 同 seq 异 digest、不同原始 event identity 拒绝 |
| WP2-04 | 跳号拒绝，不能预占 offset |
| WP2-05 | 多 producer 独立连续 |
| WP2-06 | 单次 event+entry 原子提交与回滚 |
| WP2-07 | terminal-first 拒绝普通 append |
| WP2-08 | append-first 后 seal 覆盖该 entry |
| WP2-09 | sealed 后受控 late audit 零 stream 写入 |
| WP2-10 | audit-only 不推进 producer_seq |
| WP2-11 | G4 session cursor 不变，stream reader 不越过 terminal |
| WP2-12 | 并发相同业务授权只产生一个 attempt identity |

其中需要 migration 18 的跨阶段向量由 G8-S WP2 预登记，并由 H1 在联合 profile 中完成。WP2 不得在只有 17 的环境中声称这些跨阶段向量已通过。

---

## 3.6 Migration 18、profile、guard 与写域

### 3.6.1 版本分配

**[设计裁决]**

| 时间点 | catalog max | 真正未注册的 unknown probe | 可用 profile |
|---|---:|---:|---|
| 当前基线 | 16 | 17 | 既有 g1–g5 |
| G8-S WP1 注册完成后 | 17 | 18 | 既有 profile + g8s |
| G5H H1 注册完成后 | 18 | 19 | 既有 profile + g8s + g5h |

规则：

- 19 是最终联合基线上的 unknown probe，不是预先注册的空 migration。
- 若未来真实注册 19，probe 再随 catalog max+1 前移。
- H0 不修改当前 probe 17。
- 6 始终 deferred，不可作为替代编号。
- 不允许抢占、覆盖或重新解释已发布的 17/18。

### 3.6.2 依赖与 profile 闭包

**结论：migration 18 依赖 migration 17。**

推荐冻结以下目标：

| 项目 | 值 |
|---|---|
| Step 17 | `0017_cordis_durable_run_streams` |
| Step 17 domain | `cordis` |
| Step 17 depends_on | `(7, 9, 13)` |
| Step 18 | `0018_cordis_harness_attempts` |
| Step 18 domain | `cordis` |
| Step 18 SQL | `schema_v4_harness.sql` |
| Step 18 depends_on | `(7, 12, 13, 16, 17)` |
| Step 18 sparse | true |
| Step 18 deferred | false |
| Step 18 g1_required | false |

显式依赖理由：

- 7：Cordis event、validator、allocator 与核心 authority。
- 12：V25 settlement projection 接口。
- 13：readiness/debt 串行化基础。
- 16：G5 association read contract。
- 17：G8-S 事务内 writer 与 terminal fence 合同。

完整 profile：

| Profile | 精确 required/allowed |
|---|---|
| `g5` | `1–5, 7–16` |
| `g8s` | `1–5, 7–17` |
| `g5h` | `1–5, 7–18` |

既有 G1、G2、G3、G4 及其版本化 profile 保持原集合，不能把 H1 的新增版本反向加入 G5。

这不是要求 H1 等待 G8-S WP7。H1 的实施前置是 WP0 联合合同闭合，以及 17 的 SQL 契约和 profile 已经稳定安装；G8-S Python 订阅、文本 sink 与性能工作可以继续独立推进。

依据：

- `v29/migrations.py:167-239`
- `v29/tests/test_g5_registry.py:72-124`
- `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:508-543`

### 3.6.3 Migration 18 允许的 SQL 变化

H0 只冻结范围，不生成 DDL。

#### 允许

1. Additive `CREATE OR REPLACE`：
   `v29_cordis.event_payload_valid(text,jsonb) → boolean`。
2. 新增一个窄 SECURITY DEFINER Harness append 入口：
   `v29_cordis.harness_event_append(bytea) → bytea`。
3. 对上述对象必要且最小的 owner、REVOKE、EXECUTE 权限声明。
4. 专属 manifest 和 migration guard 分派。

#### 不允许

- 修改冻结 step 7 SQL 文件及其旧 manifest。
- 修改已发布 step 17 的字节与 digest。
- 修改 G5 executor、trust chain、receipt 或 association grant。
- 创建独立 attempt authoritative table。
- 创建新 event allocator 或 stream offset authority。
- 向 Harness 开放任意 event INSERT。
- 创建通用 debt、effect、pin 或 readiness DML API。
- 扩展 arbitrary inverse descriptor。
- 在 18 中夹带未裁决的 episode snapshot schema。

### 3.6.4 Validator replacement 兼容性

replacement 的强制后置条件：

- 函数名、参数、返回类型与既有接口一致。
- 保留既有所有 event kind 的语义。
- 保留既有 `receipt` 行为，不借此扩大 Harness 权限。
- 新增且仅新增七种 Harness event 的严密形状校验。
- 保持未知 kind `ELSE false`。
- 兼容 WP1 之后的有效 predecessor definition。
- 不改变 legacy `advance` 能接受的业务 outcome 或新增对调用者可控的任意 Harness event 注入面。

**重要限制：** `event_payload_valid` 只是 payload 形状验证，不应承担 principal、claim、状态迁移和历史关联授权。

**[待验证]** 因为现有 `validate_delta` 会调用该函数，H1 必须验证 replacement 不会意外让 legacy `advance` 路径接受调用方构造的 Harness event。若存在绕过窄 writer 的路径，立即停止 H1，不得继续扩大 validator 接受面。

依据：`v29/cordis/schema_v2.sql:852-954`、`v29/cordis/schema_v2.sql:3170-3190`。

### 3.6.5 窄 SECURITY DEFINER writer

目标约束：

| 属性 | 目标 |
|---|---|
| owner | `v29_cordis_executor` |
| search_path | 固定 `pg_catalog, v29_cordis, pg_temp` |
| 参数 | 一个版本化、规范化的 closed request bytea |
| 返回 | 规范化 append disposition 和事实引用 |
| PUBLIC | 无 EXECUTE |
| 业务写入口 | 限已有授权 runtime writer 范围 |
| loader/readonly/guest | 不因新增入口获得 Harness append 权 |
| DML | 调用者不获得 events、stream、effect、debt 表直接写权限 |

内部 append request 与 Harness guest envelope 是不同合同。

其逻辑闭集包括：

- `v`
- `operation`
- `effect_id`
- `harness_attempt_id`
- `expected_entity_seq`
- `event_kind`
- `payload`
- `binding_digest`
- 普通操作所需的原 claim 引用，或审计操作所需的历史证据引用。

`operation` 只允许 `append / audit`。writer 必须自行判定调用者与事实是否允许对应操作，不能仅凭请求字段决定。

禁止调用者提供：

- 新 `global_seq`。
- `event_id`。
- 任意 `entity_type`。
- 自选 producer。
- 任意 SQL、目标 schema/table。
- 绕过 terminal 的标志。
- 可信的自报 principal。

**[待验证]** H1 必须核验现有角色继承、执行权与 security-definer 实际归属，特别是 event writer 是否能够通过受控接口核验 receipt，而无需获得 G5 表的额外写权。无法闭合时提交权限前置需求，不隐式扩大 grant。

### 3.6.6 专属 guard manifest

推荐未来路径：

`v29/cordis/harness_ddl_manifest.json`

必须包含：

- schema ID：`v29-g5h-harness-ddl-manifest-v1`。
- version 18。
- step name。
- 完整 depends_on。
- exact SQL byte count。
- exact SQL SHA-256。
- predecessor validator 身份与预期 definition digest。
- 新增/替换函数完整 signature inventory。
- owner。
- 固定 search_path。
- SECURITY DEFINER 属性。
- EXECUTE grants 与 PUBLIC revoke。
- 禁止的直接表写与未声明对象。
- 明确的 replacement allowlist。

guard 必须针对 18 无条件分派。即使恶意或错误版本删除全部函数，也不能落入 non-function exemption。

**[直接观察]** 当前 `_apply_one_step()` 对 13、14、15 已有专属无条件 guard；未特判的后续 function-bearing step 可能进入 G2 fallback。

依据：

- `v29/migrations.py:2074-2135`
- `v29/cordis/guarded_projection_manifest.json:1-24`
- `v29/wasm/pgagent_wasm/executor_ddl_manifest.json:1-50`

### 3.6.7 必须串行协调的共享文件

以下为未来 WP1/H1 共享写域，不是 H0 写域。

| 路径 | WP1 责任 | H1 责任 |
|---|---|---|
| `v29/migrations.py` | 注册 17、g8s、guard、probe 18 | 注册 18、g5h、guard、probe 19 |
| `v29/cordis/migrations.py` | Cordis registrar 17 | Cordis registrar 18 |
| `v29/tests/test_contracts.py` | current/probe 更新至 17/18 | 更新至 18/19 |
| `v29/tests/test_g5_registry.py` | 17 真实、18 未注册 | 18 真实、19 未注册 |
| `v29/tests/test_g5_executor_registry.py` | 静态/live probe 协调 | 同步至 19 |
| `v29/tests/test_g3_registry_catalog.py` | 验证无错误 unknown token | 复验，必要改动须另获路径许可 |
| `v29/README.md` | g8s 入口与历史边界 | g5h 入口与历史边界 |

`fv2_final_migration_revalidation_harness.py` 的动态 max+1 逻辑应先验证，无需预设修改。

依据：

- `docs/reviews/v29-cordis-harness-research/t4-write-migration-surface.md:38-82`
- `v29/migrations.py:6790-6839`
- `v29/migrations.py:7868-7920`

WP1 与 H1 不得同时编辑上述共享文件。

---

## 3.7 D — S1–S4 语言准入

### 3.7.1 语言等级合同

| 等级 | 执行形态 | 首版语言 | 必须证明 | 后续写域与证据 |
|---|---|---|---|---|
| S1 | 小 wasm in-backend | C17、Rust | zero-import、同步、G5 全限额、fresh Store/Instance、两轮 clean build、Wasmtime 44、真实 G5、同一 Harness 正负例与 crash 语义 | H2/H3 runtime 与独立测试；guest 工件路径需单独获批；build/receipt/vector/crash evidence |
| S2 | 大 wasm in-backend | 无 | 新 resource class、内存、冷启动、超时、恢复、权限、成本边界 | 单独设计与准入 gate；不改 S1 ceiling |
| S3 | V25 one-shot process | Python 或 Node 作为 H4 单一候选；JS/TS、Erlang 后续逐个准入 | 身份、exact wire、可信启动、timeout、cancel、crash、unknown/reconcile、cleanup、零自动重试 | `harness_process.py`、process gate、真实 native owner evidence |
| S4 | 外部认证 Host | 例如 Erlang/OTP + erlang_wasm | 认证、授权、身份来源、幂等、断连恢复、历史读取隔离 | 单独项目、独立威胁模型与端口合同 |

S4 是 Cordis 客户端/外部 Host，不是声明 Erlang 已经成为 S1 wasm guest。

S3 不宣称对子进程执行后的网络、文件和后续 exec 实现了逐项隔离。若部署要求这些保障，必须另行证明，否则该 profile 禁止启用。

依据：

- `docs/plans/v29-cordis-harness-plan-2026-12-26.md:54-71`
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:484-505`
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:580-620`

### 3.7.2 S1 必须保持的资源等级

| 检查 | 等级 | 门槛 |
|---|---|---|
| component size | hard | ≤65,536 B |
| linear memory | hard | ≤16,777,216 B |
| table | hard | ≤1,024 |
| input/output/serialization | hard | 各层适用上限 ≤1,048,576 B |
| fuel | hard | ≤1,000,000,000 |
| depth | hard | 1 |
| imports | hard | 0 |
| guest async / WASI | hard | 不启用 |
| fresh Store/Instance | hard | 每次调用隔离 |
| build reproducibility | hard | 两轮独立 clean build，关键 digest 一致 |
| epoch interruption | coarse | 不宣称 hard wall-clock deadline |
| mid-compile interruption | coarse | 不承诺硬中断 |
| RSS / native heap | observed | 仅记录，不能作为 guest memory 上限证据 |

依据：`docs/reviews/v29-g5-conformance-matrix.md:76-103`。

### 3.7.3 MoonBit 与 H5b

HC、HM、HL 的共同表述必须是：

> MoonBit H5 总体 NO-GO，当前不属于 G5H S1。`D-G5H-01` 保持 open。H5b 是独立重新准入实验，不能以历史 fresh-instance 成功替代同实例安全证明。

必须保留：

- H5 M4 的失败位置与性质。
- M1/M2/M3/M5/M6/M7/M8 的历史结果与总体 NO-GO 的区别。
- 未证明 post-return、realloc、buffer 生命周期中具体哪一项是根因。
- 不修改 H5 既有 evidence。
- 不自动落地 `v29/wasm/languages/moonbit/**`。
- 不通过 JS 后端或提高限额绕过失败。

重新准入的最低条件：

1. 独立 lane 复现并定位问题。
2. 修复 canonical ABI 内存回收/复用。
3. 重跑 H5 M4、M5、M7。
4. 满足 H5b 追加的 repeat、clean build 和跨语言一致性要求。
5. 在独立报告中形成重新准入建议。
6. 经独立裁决后再修改 HC 语言集合与 HL 状态。

若使用 1 MiB 原始输入进行同实例 memory stress，必须将其与可通过 G5 外层 envelope 和 output cap 的正式向量分开。诊断用超输出 case 不能充当 S1 端到端成功证据。

依据：

- `docs/plans/v29-h5-moonbit-plan-2026-12-26.md:1-27`
- `docs/reviews/v29-h5-moonbit-report.md:42-51`
- `docs/reviews/v29-h5-moonbit-report.md:285-289`
- `docs/plans/v29-h5b-moonbit-plan-2026-12-27.md:8-29`
- `docs/plans/v29-h5b-moonbit-plan-2026-12-27.md:66-104`
- `docs/reviews/v29-g5h-deviation-ledger.md:8-14`

---

## 3.8 E — Conformance matrix 与 deviation ledger

### 3.8.1 Matrix 结构

HM 固定路径：

`docs/reviews/v29-g5h-conformance-matrix.md`

每行必须具有以下列：

| 列 | 要求 |
|---|---|
| `ID` | 唯一、稳定、可从合同引用 |
| `Requirement` | 单一可验证要求 |
| `Contract` | HC/HA 精确章节及完成后的行号 |
| `Basis` | 既有来源 `path:start-end` |
| `Class` | `hard / coarse / observed` |
| `Doc Status` | `FROZEN / DOCUMENTED / INCOMPLETE` |
| `Machine Status` | `PENDING / PASS / FAIL` |
| `Owner Phase` | H1/H2/H3/H4、G8-S WP 或独立 gate |
| `Positive` | 正例输入与期望结果 |
| `Negative` | 负例及预期拒绝 |
| `Invariant` | 失败后的必须保持状态 |
| `Target` | 未来测试入口或审计方法 |
| `Evidence` | 机器证据路径；未执行留空并注明未运行 |
| `Deviation` | 对应 ledger ID，若无则标明无 |

合同中所有 `MUST` 类规则必须有至少一行矩阵追踪。多个独立拒绝原因应拆行，不能只写“覆盖异常情况”。

### 3.8.2 文档状态与机器状态严格分列

| 文档状态 | 定义 |
|---|---|
| `FROZEN` | 本阶段已完成逐字段/逐行为定界，跨文档无冲突，后续不需要再选择设计 |
| `DOCUMENTED` | 已明确记录边界、事实、非目标或指定未来阶段的验证项，但尚未形成完整实施许可 |
| `INCOMPLETE` | 仍有实质冲突、缺必需接口、缺写域登记、缺负例或缺来源 |

| 机器状态 | 定义 |
|---|---|
| `PENDING` | 尚无对应实施版本的合格执行证据 |
| `PASS` | 对应 gate 实际执行且完整证据满足门槛 |
| `FAIL` | 对应 gate 实际执行并观察到违反要求 |

**H0 的所有新增机器行必须为 `PENDING`。**

允许分别记录 H5 的历史 M4 FAIL、G5 的历史执行证据，但必须放在独立的“历史输入”区，不能污染 G5H 当前 gate 状态。

`hard/coarse/observed` 表示证据性质，不代表结果。`hard + PENDING` 是合法状态。

依据：`docs/reviews/v29-g5-conformance-matrix.md:1-25`、`docs/reviews/v29-g5-conformance-matrix.md:76-122`。

### 3.8.3 必备矩阵行族

| 行族 | 至少覆盖 | Owner |
|---|---|---|
| `AUTH-*` | principal、request replay/conflict、跨身份拼接、冻结 pin 和 stale | H1/H2 |
| `ENV-*` | §3.2.12 全部正负向量 | H2 |
| `DIG-*` | 各 digest 域、canonical bytes、异域替换拒绝 | H1/H2 |
| `ATT-*` | 七阶段、三个执行分支、observe 零执行授权 | H1/H3 |
| `IDEM-*` | 同授权不同 UUID、重复事件、不同 payload、跳号、过期 token | H1 |
| `CR-*` | §3.3.9 全部崩溃窗口 | H1–H4 |
| `MIG-*` | 17→18→19、profile 闭包、legacy 不变 | H1 |
| `GRD-*` | digest、函数 inventory、owner、ACL、search_path、legacy 注入拒绝 | H1 |
| `STR-*` | 七对六、producer、dedupe、terminal、late audit、cursor | H1/G8-S |
| `G5-*` | 两层 envelope、zero-import、receipt、错误掩码、rollback | H2 |
| `LANG-*` | C17/Rust 双语言一致性及资源等级 | H2/H3 |
| `CAS-*` | 首写、空 bytes、并发、stale、rollback、revision 溢出 | H3 |
| `OBS-*` | 只读授权、无 SQL、观察不产生 permit | H3 |
| `INV-*` | 两种 closed-op、非法 descriptor、逆序、pin、child tombstone、失败入债 | H3 |
| `TD-*` | teardown-safe、冻结 pin、cleanup debt 和重复清理 | H3 |
| `DEBT-*` | unknown、accepted_unknown、resolution、终态不可改写 | H1/H3 |
| `BAR-*` | 六阶段不变、ready 与 successor 的锁内重验 | H3 |
| `PROC-*` | V25 framing、一次动作、ACK loss、restore、cleanup | H4 |
| `BOUND-*` | G0 路径登记、S2/S4 deferred、G6/G7 非目标、无 activation | H0 文档边界 |

### 3.8.4 H-01–H-14 与 S1–S9 追踪

HM 还必须包含以下完整交叉索引：

| T1 最小语义 | 矩阵行族 |
|---|---|
| H-01 认证与幂等 | AUTH、IDEM |
| H-02 持久归因 | AUTH、ATT、DIG |
| H-03 只读发现与写时重验 | OBS、AUTH |
| H-04 冻结依赖与能力 | AUTH、G5 |
| H-05 Contribution/inverse | INV |
| H-06 Claim 与一次性 attempt | ATT、IDEM |
| H-07 Terminal/unknown | ATT、DEBT |
| H-08 Event/cursor | STR |
| H-09 Pin-aware teardown/inverse | TD、INV |
| H-10 Debt 不改结局 | DEBT、BAR |
| H-11 分域 generation/CAS | CAS、AUTH |
| H-12 Terminal barrier/successor | BAR |
| H-13 外部 IO 边界 | PROC、CR |
| H-14 权威写者分离 | GRD、MIG、AUTH |

同时为 T6 的九个反例分别保留一个可执行负例：

| T6 反例 | 必须观察到的正确行为 |
|---|---|
| S1 provider 换代后重新解析 latest | 拒绝替换冻结 pin |
| S2 缺 inverse 账本 | 不允许伪造 close |
| S3 timeout 被当作 failure 自动 retry | unknown/debt，零重新执行 |
| S4 旧 worker 用 effect_id 结算新 attempt | stale 零写 |
| S5 guest 伪造 principal | 权限拒绝 |
| S6 两个 query reader 同时执行 | 只有一次合法 claim |
| S7 外部 IO 与父事务 rollback | 独立 obligation 可恢复 |
| S8 合法独立 ID 被拼接 | 联合身份验证拒绝 |
| S9 缺 generation 或提前 successor | stale 或 barrier blocked |

依据：

- `docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:38-54`
- `docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md:27-159`

### 3.8.5 Ledger 更新规则

HL 继续采用既有表：

`ID / 偏差 / 证据 / 处置 / 状态`

保留 `D-G5H-01` 及原有历史基线，不覆盖原证据。

建议在现有台账后追加以下设计差异记录：

| ID | 已观察到的差异 | H0 处置 | 预期状态 |
|---|---|---|---|
| `D-G5H-02` | 主计划固定阶段序号与分支、迟到事实不兼容 | 连续 entity_seq + 显式 fold | documented，待 H1 |
| `D-G5H-03` | G8-S terminal 拒绝与 Harness late audit 冲突 | 正常 append 与 events-only audit 分离 | open，待 WP0/H1 联合验证 |
| `D-G5H-04` | G5 receipt 不含归因，原生 association 分项验证 | Host 联合验证 + 唯一事件归因 | open，待 H2 |
| `D-G5H-05` | 设计中的完整 inverse descriptor 超出现有 `{op}` | 首版显式收窄 | documented，待 H3 |
| `D-G5H-06` | 主设计 §13.4 无 G5H 路径 | 登记后续 Create/Modify 需求 | open，待正式路径裁决 |
| `D-G5H-07` | 17/18/probe 的不同计划时间点 | 17→18→19 串行迁移 | open，待 WP1/H1 |
| `D-G5H-08` | GatewayDispatch 未显式携带完整 claim token，且无通用生产桥证明 | 要求 Host 受控上下文与原子组合验证 | open，待 H2 |
| `D-G5H-09` | G5 catalog 逻辑 artifact UUID 与主设计 digest 表述不同 | 各自保留身份与 digest 域 | open，待 H2 |

这些是**已存在的设计与实现差异**，不是新发现的机器测试失败。

若执行时台账已出现相同 ID，必须保留已有记录并顺延新编号。不得覆盖 H5b 并行工作产生的条目。

---

## 3.9 F — 开放问题正式裁决

以下逐项替代当前 72 行草稿的开放问题，不保留无责任阶段的模糊 TODO。

| ID | 结论 | 推荐 | 理由 | 待验证 |
|---|---|---|---|---|
| Q1 Envelope | Harness 与 G5 native 是不同协议 | 按 §3.2 独立闭集、digest 和错误映射 | native association 不进入 Prepared/receipt | H2 双层 codec、真实 guest、全部负例 |
| Q2 事件状态 | 采用连续 seq 和显式分支 fold | 单操作 attempt、唯一 terminal 槽、受控 late audit | 最高序号不能表达不可变 unknown | H1 并发、crash、replay；H3 inverse |
| Q3 Stream | 七 event 映射六 stream kind，producer_seq 独立 | `control:<run_id>`，Host 派生 producer | events-only 审计不能制造 producer gap | WP0/WP2/H1 联合负例 |
| Q4 Migration | 18 显式依赖 17 | 17→18→19，g5h 包含完整 g8s | 防止动态缺接口与双写者 | WP1 注册 17、H1 注册 18，分别两轮 accept |
| Q5 联合附录 | 使用独立 HA 文件 | H0 只写四份 docs，登记后续路径 | §13.4 无新 gate 权限 | G8-S WP0 对照；正式 G0 逐路径裁决 |
| Q6 Matrix | 文档状态与机器状态分离 | H0 新机器行全部 PENDING | 防止合同定义被误报为运行证据 | H1/H2/H3 各自按 gate 更新 |
| Q7 归因上下文 | 不把 `GatewayDispatch` 视为完整 claim | 保留现有 Protocol；Host 从可信调用上下文绑定原 token | 当前 worker 未显式传递 token | H2 composition 与事务边界验证 |
| Q8 Episode snapshot | 权威 revision CAS，guest 只提交候选 | H3 独立存储评估；不夹带进 18 | 当前未证明已有 snapshot schema | H3 schema/迁移与并发测试 |
| Q9 Inverse descriptor | 首版仅 closed-op | 从原 contribution 与冻结上下文恢复 | 当前 append guard 不支持通用 descriptor | H3 ownership 和 observation-domain 证明 |
| Q10 Retention | Harness 继承获准 control class | WP0 冻结真实 R1–R5 映射；未知时禁止删除 | 当前上下文不足以确定真实 class ID | WP0 retention addendum |
| Q11 MoonBit | 当前仍为 NO-GO | 独立 H5b lane，不改 S1 | H5 M4 已实测失败 | H5b 独立报告与后续准入裁决 |
| Q12 Process | 业务语义可共用，wire 不共用 | 保留 V25 JSON framing 和 owner authority | V25 v1 不接受任意 CBOR wire | H4 descriptor mapping、真实一次动作证明 |

其中 Q10 是跨阶段合同前置项：如果 WP0 未能确认真实 retention class，相关 HM 行必须保持 `INCOMPLETE`，不得把联合合同整体标记成已完整冻结。

---

## 3.10 Tradeoffs 与已拒绝替代

| 已拒绝方案 | 拒绝理由 |
|---|---|
| 新建独立 Harness executor | 重复 G5/V25 已有执行能力与权限控制 |
| 将 G5 native envelope 作为 Harness wire | 原生字段闭集不同，且 association 不进入 guest 可信上下文 |
| 给 step_receipts 新增 effect/run/attempt 列 | 破坏 G5 已有边界，仍不能证明 Cordis settlement |
| 新建 Harness association authority 表 | 与 events 形成双事实源，增加恢复与跨表一致性责任 |
| 固定 entity_seq=阶段编号 | 合法分支会产生跳号，迟到审计会覆盖逻辑结局 |
| 只依靠数据库唯一约束 | 无法证明阶段合法、同授权唯一 attempt 或 stale 防护 |
| 将 unknown 当失败后自动 retry | 可能重复已有外部副作用，违反 V25 规则 |
| sealed 后允许新 stream entry | 破坏 terminal 高水位和已完成 reader 的一致性 |
| sealed 后拒绝一切 Cordis 查证事实 | 丢失合法历史审计与恢复证据 |
| producer_seq 永远等于 entity_seq | 不能安全容纳 audit-only 和非投影事件 |
| event 与正常 control entry 异步双提交 | crash 后可能出现不可恢复的半份控制事实 |
| 在 migration 18 中修改 G5 或 G2 已发布字节 | 破坏既有 digest、guard 和历史回放 |
| 独立实现 guest 状态管理 | 与 fresh Store/Instance 和 episode 单写者冲突 |
| 首版支持任意 inverse descriptor | 现有 schema 与权限不足，无法证明观测域 |
| 以 MoonBit fresh-instance 正例覆盖 M4 | 与既定 H5 准入规则冲突 |
| 把 Hatchet/第三方 actor 模型作为 V29 合同 | 外部模式不是 V29 权威、权限或恢复证明 |

依据：

- `docs/reviews/v29-cordis-harness-research/t5-external-reference-shapes.md:49-72`
- `docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md:131-181`
- `docs/plans/v29-hatchet-streaming-research-2026-12-26.md:461-485`

---

# 4. File-by-file impact

## 4.1 H0 真实交付写集

### 4.1.1 HC — New

`docs/designs/v29-cordis-harness-contract-2026-12-26.md`

固定章节结构：

1. Status、基线、适用范围、非目标。
2. 术语、证据等级和规范词。
3. Authority matrix 与 Host 信任边界。
4. 四层协议与数据流。
5. `v29-harness-envelope-v1` 逐字段闭集。
6. CBOR、canonical bytes、digest domain。
7. Guest/Host/execution 错误码与四标签映射。
8. Attempt identity、七事件 payload、状态迁移图。
9. Append、replay、conflict、stale 与恢复。
10. Episode snapshot、CAS、observe。
11. Inverse、teardown、debt 与 barrier。
12. Migration 18、guard、profile 边界。
13. S1–S4。
14. 联合接口引用及版本治理。
15. 正负例索引与后续阶段责任。
16. 未获准路径及 STOP 条件。

**依赖：** 只读基线、HA 接口定义、HM 稳定 ID。

**禁止：** 不提交 SQL/Python/Rust 实现，不包含完整生产函数或 patch，不复制 G5 native contract 作为新合同。

### 4.1.2 HA — New

`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`

固定章节结构：

1. Status、接口所有者和冲突来源。
2. 与两份上位计划的规范性差异。
3. 七 event 到六 stream kind 映射。
4. Payload registry、schema ID 与 validator 归属。
5. Producer identity、stream_id、producer_seq。
6. Dedupe、gap、retry/new attempt。
7. 单 allocator、事务组合和锁序要求。
8. Terminal 判定、seal 和 events-only audit。
9. Cursor、historical run、retention 与权限。
10. Migration 17/18/19 协调及 profile 闭包。
11. WP0/WP1/WP2 同步条款。
12. 联合正负例和消费者责任。
13. 尚待 WP0 验证的项目及 STOP 条件。

**依赖：** HC 的 event 基础模型；最终必须与 HC 同步校对。

**禁止：** 不建立真实 registry，不定义第二套 stream writer，不改未跟踪 G8-S 草稿。

### 4.1.3 HM — New

`docs/reviews/v29-g5h-conformance-matrix.md`

必须新增：

- 文档状态和机器状态图例。
- 完整行族与验证不变量。
- H-01–H-14 和 S1–S9 的双向追踪。
- ENV、ATT、CR、MIG、STR、CAS、INV 等具体向量。
- 正负控制和边界值。
- H1/H2/H3/H4 阶段退出矩阵。
- 历史证据专区。
- 未来命令专区，全部标注未运行。
- 外部依赖与 incomplete 列表。

**依赖：** HC、HA 初稿完成，ID 稳定。

**禁止：** 不以预期值作为 observed result，不从 G5 旧结果推导新的 G5H PASS。

### 4.1.4 HL — Modify

`docs/reviews/v29-g5h-deviation-ledger.md`

修改要求：

- 保留原有文件说明、基线、`D-G5H-01` 和重新准入条件。
- 新增 H0 baseline addendum。
- 登记 §3.8.5 的实际设计差异。
- 每条必须有明确证据引用、处置、后续 owner 和关闭条件。
- 区分 `documented`、`open`、`resolved`。
- 不将未执行的 H1/H2/H3 目标写成 resolved。
- 不记录没有来源的猜测性“已发生失败”。

**依赖：** HC、HA 的裁决与 HM 行号。

---

## 4.2 后续阶段路径登记需求

以下只登记在 HC 的 future write-boundary appendix，**H0 不编辑这些路径**。

| 阶段 | 路径 | 类型 | 登记理由 |
|---|---|---|---|
| H1 | `v29/cordis/schema_v4_harness.sql` | New | migration 18 |
| H1 | `v29/cordis/harness_ddl_manifest.json` | New | 专属 guard |
| H1 | `v29/runtime/harness_attempts.py` | New | attempt 协调与恢复 |
| H1 | `v29/tests/test_g5h_registry.py` | New | profile、allocator、guard、权限与 attempt gate |
| H1 | `v29/cordis/migrations.py` | Modify | Cordis registrar |
| H1 | `v29/migrations.py` | Modify | catalog、profile、guard、accept、probe |
| H1 | `v29/tests/test_contracts.py` | Modify | current/probe |
| H1 | `v29/tests/test_g5_registry.py` | Modify | 既有 profile 与新 probe |
| H1 | `v29/tests/test_g5_executor_registry.py` | Modify | static/live probe |
| H2 | `v29/runtime/harness_protocol.py` | New | codec 与 closed schemas |
| H2 | `v29/runtime/harness_gateway.py` | New | ProviderGateway adapter |
| H2 | `v29/tests/test_cordis_harness.py` | New | 双语言、真实 G5、业务 settlement |
| H3 | `v29/runtime/harness_attempts.py` | Modify | CAS 与 closing recovery |
| H3 | `v29/runtime/harness_protocol.py` | Modify | 四 kind 完整验证 |
| H3 | `v29/runtime/harness_gateway.py` | Modify | observe/inverse/teardown |
| H3 | `v29/tests/test_cordis_harness_inverse.py` | New | inverse、pin、debt、teardown |
| H4 | `v29/runtime/harness_process.py` | New | V25 process bridge |
| H4 | `v29/tests/test_cordis_harness_process.py` | New | process conformance |
| 后续 | `v29/README.md` | Modify | 通过实际验证后的使用与历史说明 |

以下情况不得预先猜测路径并自动扩权：

- 需要新增正式 guest fixture 或构建脚本。
- 需要修改 `RuntimeWorker`、DriverPort 或现有 SQL writer。
- 需要新增 episode snapshot migration。
- 需要新增 inverse descriptor migration。
- 需要新增 G5 receipt 受控读取端口。
- 需要修改 G8-S 已发布 SQL。

必须先进入后续变更申请，完成逐路径裁决。

**[直接观察]** 当前 §13.4 已为 G5、G6、G7 分别限定文件，但没有授权新 G5H gate 直接继承这些范围。

依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`。

---

# 5. Risks and migration

本节描述 H0 必须冻结的未来实施风险。H0 自身不产生数据库 schema、持久化或协议运行时变化。

## 5.1 Migration 兼容与 rollback

后续 H1 要求：

1. 在干净 scratch 中从 frozen profile 安装。
2. 现有 G5 profile 的版本、旧 SQL 与 manifest digest 保持不变。
3. 17 单独安装不得依赖 18。
4. 18 缺少已声明的 17 时必须 fail closed。
5. 18 replacement 必须验证正确的 predecessor。
6. 新 reader/writer 必须保留既有 event kind 的解释。
7. 未支持 Harness 的旧 reader 不得将新 kind 解释为其他业务事实。
8. 不通过旧 profile 对更高版本数据库实施强制降级。
9. 不做 destructive down migration。
10. 禁用新功能时保留已提交事件、receipt、stream 与 debt；禁止自动重新派发未判明的工作。
11. 重新启用前必须校验 schema/profile、producer 水位、terminal fence 与恢复世代。

**[设计裁决]** 发生 implementation defect 时采用新的 additive 修复步骤，不修改已发布的 17/18 字节。

## 5.2 风险清单

| ID | 风险 | 后果 | 处置 |
|---|---|---|---|
| R01 | 误把 G5 receipt 当结算 | 重复动作或错误归因 | Host 联合绑定、execution-only evidence |
| R02 | 同一 claim 创建两个 attempt | 双重执行 | 权威锁内查找 prepared |
| R03 | `entity_seq` 被当成阶段号 | 非法跳号或晚到覆盖 | 连续序号、显式 fold |
| R04 | replacement 扩大 legacy 写权 | 绕过窄 append | H1 legacy injection negatives |
| R05 | stream 与 event 分开提交 | 控制事实断裂 | 同事务写入 |
| R06 | terminal 与 append 锁序错误 | post-seal entry 或死锁 | WP0 锁图审计与双顺序并发测试 |
| R07 | `executor_unwired` 被过度解释 | 错误 not_sent 或错误重试 | 保留公开拒绝分类 |
| R08 | 依赖不存在的 G4→V25 通用桥 | 虚假 process 闭环 | H4 真实 native owner 验证 |
| R09 | CAS 结果与 settlement 不原子 | 丢状态、错误成功 | H2/H3 共事务门槛 |
| R10 | inverse 缺原身份 | 新 episode 资源被错误释放 | closed-op + authority postcondition |
| R11 | restore 后缺行当作未发送 | 重复外部动作 | restore epoch quarantine |
| R12 | producer 去重过早过期 | ACK loss 生成新事件 | retention 覆盖允许的 replay 窗口 |
| R13 | 17、18 并行改 registry | catalog 冲突 | 串行写共享文件 |
| R14 | H5b 工作覆盖现有 ledger | 历史 NO-GO 丢失 | HL 单写者，重新读取后合并 |
| R15 | 文档冻结被宣传为 gate PASS | 证据失真 | 独立 Doc/Machine 状态 |
| R16 | §13.4 写域未登记 | 后续实施越权 | 停止相关生产写入，先走路径裁决 |

## 5.3 STOP 条件

### H0 必须停止完整冻结声明的情况

出现以下任一项时，将相应合同或矩阵行标记为 `INCOMPLETE`：

- 基线与已提供证据无法对应，且无法说明偏移来源。
- 四份文档之外出现必须修改的文件才能完成当前文档任务。
- HC 与 HA 对 event、terminal 或 allocator 产生互斥定义。
- 同一字段仍有两个不同的权威来源。
- 同一个错误既被映射为 `known_not_sent` 又被映射为普通 failure。
- 事件合法转移图无法覆盖某个必须支持的 operation。
- 需要使用无法验证的伪造 claim、principal、step ID 或 producer。
- G8-S WP0 未能明确 retention class、validator 归属或必要的内部 append 接口。
- 仍有关键负例没有后续 owner 或验证路径。
- 需要修改 G0 freeze 才能继续当前实际写入。
- 发生与 H5b 并行修改同一 ledger 的不可安全合并冲突。

应保留已经完成的非冲突文档和证据，不降低要求，不创建提交来掩盖不完整状态。

### 后续实施必须停止的情况

- 需要编辑任何已发布的 frozen SQL 或 manifest。
- 17/18 已被其他工作流占用。
- 无法通过同一 run 锁证明 seal 与 append 串行化。
- 需要第二套 event/offset/receipt authority。
- 无法保证普通 event 与 entry 的原子提交。
- 无法证明重复授权只产生一次新执行。
- 新增 validator 使 legacy 调用者可以注入 Harness event。
- 无法建立可信的 claim、pin、artifact 和 receipt 联合身份。
- S1 正常实现要求放宽 G5 上限或开放 host import。
- 外部执行要求持有打开的 PG 事务。
- 需要自动重发 `send_uncertain`。
- H3 snapshot CAS 或 inverse 后置条件无法与 writer 原子组合。
- 需要把 MoonBit 当作已准入的 S1 语言才能完成首版。

---

# 6. Implementation order

## 6.1 Orchestrate 工作拓扑

```text
H0-00 基线与引用核对
        │
        ├── H0-10 HC：协议与权威
        │       └── H0-20 HC：attempt、恢复与生命周期
        │               └── H0-30 HC：migration 与语言准入
        │
        └── H0-40 HA：G8-S 联合接口
                        │
          H0-30 + H0-40│
                        ▼
               H0-50 联合冲突收敛
                        │
              ┌─────────┴─────────┐
              ▼                   ▼
       H0-60 HM 矩阵         H0-70 HL 台账
              └─────────┬─────────┘
                        ▼
               H0-80 独立一致性审查
                        ▼
               H0-90 文档状态收尾
```

并行纪律：

- HC 始终只允许一个写者。
- HA 可以独立起草，但必须使用本计划已经指定的 event 和 producer 合同。
- HM 与 HL 在核心合同稳定后可并行。
- H5b 可以并行实验，但不得同时覆盖本次 HL 写入。
- 最终跨四文件收敛由单一 writer 完成。
- 各任务输出通过原目标文档传递，不新增中间计划、scratch 或独立 review 文件。

Size 使用：

- XS：15–30 分钟。
- S：30–60 分钟。
- M：1–2 小时。
- L：2–3 小时。

---

## H0-00 — 基线、写域与引用核对

**Goal**

确认本计划适用的 repository baseline、文件状态、只读输入和写入边界，避免基于过期 HEAD 或已经变更的 migration 事实继续编写。

**写集**

无。只读任务。

**依赖**

无。

**执行内容**

1. 核对 `main` 与 `da64d629`。
2. 核对目标计划、上位 Harness、G8-S、Hatchet、G5H ledger 文件状态。
3. 核对 G8-S 与 Hatchet research 是否仍为应保护的未跟踪输入。
4. 核对 HC、HA、HM 是否已被其他工作流创建。
5. 核对当前 catalog max、probe、G5 required versions。
6. 核对 H5b 是否已经产生新的独立结论，但不得自行据此改变 S1。
7. 核对本文引用的源码片段及原草稿 Background 的 file:line。

**产出**

文档任务内部使用的 verified baseline 与差异列表。

**Done when**

- 所有目标路径存在性与修改权明确。
- 已有工作被识别并保护。
- 证据偏移有明确处理结论。
- 无未解决的写域冲突。

**禁止项**

不修改文件，不运行数据库、guest、provider 或 gate，不 stage/commit/push。

**Size：S**

---

## H0-10 — 主合同：权威、协议和错误分类

**Goal**

产生 HC 的基础部分，使未来 H2 实现者不需要重新决定 guest wire、身份传递、budget 或错误映射。

**写集**

- New：`docs/designs/v29-cordis-harness-contract-2026-12-26.md`

**依赖**

H0-00。

**执行内容**

1. 写入状态、适用范围与禁止项。
2. 建立 authority matrix。
3. 冻结 protocol layers。
4. 逐字段定义 request/response。
5. 冻结 CBOR 类型、上限和版本。
6. 明确 G5 native envelope 与 Harness envelope 的嵌套关系。
7. 冻结 digest domains。
8. 写入完整 disposition 和错误映射。
9. 写入 ENV 系列负例及正控制。

**产出**

HC §1–§7 初稿。

**Done when**

- 每个 map 都有 exact key 集。
- 所有 optional 字段均有对应存在/禁止条件。
- 所有枚举都已闭合。
- 每个错误均能定位到产生层和处理层。
- guest 不获得 authority token。
- 明确 S3 wire 不复用 G5 native envelope。
- 无替代的第二 authority。

**禁止项**

不实现 codec，不生成 guest source，不修改 G5 文件。

**Size：L**

---

## H0-20 — 主合同：七事件状态机、恢复、CAS 与 closing

**Goal**

冻结 H1/H3 使用的状态机、原子性、故障恢复和生命周期约束。

**写集**

- Modify：`docs/designs/v29-cordis-harness-contract-2026-12-26.md`

**依赖**

H0-10。

**执行内容**

1. 冻结 attempt 的身份和创建授权。
2. 区分目录阶段号与连续 entity_seq。
3. 逐阶段写入 payload 闭集。
4. 写入 dispatch、inverse、teardown 生命周期图和 observe 边界。
5. 定义语义槽位、exact replay/conflict/stale 判定。
6. 定义显式 fold 和 late-audit annotation。
7. 定义 S1 与 S3 事务边界。
8. 写入 CR-01 至 CR-14。
9. 定义 snapshot CAS。
10. 定义 contribution 逆序、pin、debt 与六阶段 barrier。

**产出**

HC §8–§11 初稿。

**Done when**

- 每一阶段都有合法前序和非法后序。
- 每个 attempt 只有一个普通终局。
- prepared 崩溃和 settled ACK loss 的处理不混淆。
- late settled 不覆盖 unknown。
- stale 新写零 mutation。
- inverse failure 不伪装成 release。
- 无自动重试 unknown 的分支。
- 不依赖最大 seq 直接判断业务状态。

**禁止项**

不编写 SQL、migration、状态机运行代码或 crash runner。

**Size：L**

---

## H0-30 — 主合同：migration 18、guard、准入与写域

**Goal**

确定未来 H1/H2/H3 的实施前置和 S1–S4 证据责任。

**写集**

- Modify：`docs/designs/v29-cordis-harness-contract-2026-12-26.md`

**依赖**

H0-20。

**执行内容**

1. 冻结 migration 18 的允许对象与禁止对象。
2. 指定 `event_payload_valid` additive replacement 的兼容要求。
3. 冻结窄 append、guard、owner、search_path 与 ACL 要求。
4. 写明精确 profile 集合和 17/18/19 时间点。
5. 写明 S1–S4 分级、历史证据与未来证据。
6. 保留 MoonBit NO-GO 和 D-G5H-01 open。
7. 登记所有后续 Create/Modify 路径需求。
8. 表明登记不等于 §13.4 已授权。

**产出**

HC §12–§16 初稿。

**Done when**

- 不存在 H0 实施 migration 的措辞。
- 旧 profile 精确集合不受影响。
- 18 确认依赖 17。
- 19 没有被写成当前 probe。
- S1 当前只有 C17/Rust。
- 没有 G6/G7/production 已完成的表述。

**禁止项**

不修改 §13.4、G0 freeze、README、注册文件、语言目录或 H5b 结果。

**Size：M**

---

## H0-40 — G5H / G8-S 联合接口附录

**Goal**

关闭 G5H 与 G8-S 对 event/entry、producer、terminal、cursor、migration 和验证职责的冲突。

**写集**

- New：`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`

**依赖**

H0-00；可与 H0-10 至 H0-30 并行。

**执行内容**

1. 记录两份上位计划的现存冲突。
2. 写入七 event 到六 kind 的精确映射。
3. 定义 registry schema ID 与 validator owner。
4. 定义 run-scoped 与无 run 路径。
5. 定义 producer identity 与独立 producer_seq。
6. 定义 normal append、exact replay、gap、conflict。
7. 定义单一 allocator 与锁序要求。
8. 定义 terminal 集合、seal、迟到审计。
9. 写入 cursor、retention 和历史 run 规则。
10. 写入 WP0、WP1、WP2 的逐条规范性修订。
11. 记录 WP0 尚需核验的正式 retention class、ACL 与锁图。

**产出**

完整 HA 初稿。

**Done when**

- 不存在“seal 后所有 event 都拒绝”和“seal 后所有 event 都正常投影”两种互斥规则。
- 普通 append 与事件审计的权限、写入和读面完全区分。
- 新事件只分配一次 `global_seq`。
- 同 seq 传输重试不消耗 offset。
- 17 可独立安装，18 不形成循环依赖。
- 未获验证的跨阶段前置项有明确 owner 与 STOP 状态。

**禁止项**

不修改 G8-S deep plan、Hatchet research、G8-S registry 或 stream 实现文件。

**Size：L**

---

## H0-50 — 联合合同冲突收敛

**Goal**

将 HC 和 HA 收敛为一份可以交给不同 workstream 使用的联合合同，消除双重定义。

**写集**

- Modify：`docs/designs/v29-cordis-harness-contract-2026-12-26.md`
- Modify：`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`

**依赖**

H0-30、H0-40。

**执行内容**

逐项核对：

- 4 / 7 / 6 枚举数量。
- event_kind 拼写。
- inverse 两种 phase。
- entity_seq 与 producer_seq。
- audit_only 语义。
- `control:<run_id>`。
- UUID 和 generation 分域。
- payload digest。
- terminal 集合。
- migration 版本、profile 和 probe 时间点。
- 普通事件 writer 与审计 writer 的归属。
- 无 run 操作。
- 受控读取和 retention。
- H1/H2/H3/H4 责任边界。

**产出**

相互引用、无重复权威定义的 HC 与 HA。

**Done when**

- 所有共享名词只有一个规范来源。
- 两份文档对相同场景给出同一预期结果。
- 所有保留问题已按“结论 + 推荐 + 理由 + 待验证”表达。
- 未闭合 blocker 被明确标识，没有假装已经冻结。

**禁止项**

不得通过删掉失败场景或放宽条件完成一致性检查。

**Size：M**

---

## H0-60 — Conformance matrix

**Goal**

将 HC 和 HA 的每个规范要求映射到独立、可机器判定的未来证据行。

**写集**

- New：`docs/reviews/v29-g5h-conformance-matrix.md`

**依赖**

H0-50。

**执行内容**

1. 建立双状态列与 evidence class。
2. 按 §3.8.3 建立所有行族。
3. 展开 ENV、CR 与联合接口测试。
4. 建立 T1 H-01–H-14、T6 S1–S9 双向索引。
5. 标记 H1/H2/H3/H4 机器 owner。
6. 列出未运行的未来命令。
7. 将历史 G5/H5 evidence 单独列出。
8. 补齐失败后零写、无重发、无 watermark 漂移等具体不变量。

**产出**

完整 HM。

**Done when**

- 不存在没有 owner 的规范性要求。
- 不存在只有成功用例而缺少对应负例的关键规则。
- 所有新增机器状态为 PENDING。
- 历史 M4 FAIL 和 G5 旧证据不进入 G5H PASS。
- 不存在未运行却写了观察结果或 case count 的行。

**禁止项**

不得运行未来目标命令或制造 evidence 文件。

**Size：L**

---

## H0-70 — Deviation ledger

**Goal**

维护既有 H5 偏差并登记 H0 已确认的合同差异、权限缺口及跨阶段责任。

**写集**

- Modify：`docs/reviews/v29-g5h-deviation-ledger.md`

**依赖**

H0-50；可与 H0-60 并行。

**执行内容**

1. 再读当前 ledger，保护并行变化。
2. 原样保留 D-G5H-01 的事实、证据和 open 状态。
3. 登记 §3.8.5 中适用的设计差异。
4. 每条补齐文件行号、处置、责任阶段与关闭判定。
5. 对照 HC、HA 的规范性差异。

**产出**

带有 H0 addendum 的 HL。

**Done when**

- 无历史证据覆盖。
- 没有将根因假设写成已证实事实。
- 没有虚构运行失败。
- 所有 open 偏差都有明确的后续验证责任。
- H5b 未经独立裁决不得关闭 D-G5H-01。

**禁止项**

不写 H5b 报告，不修改 H5/H5b scratch，不覆盖其他 writer 的新条目。

**Size：S**

---

## H0-80 — 独立文档一致性审查

**Goal**

对四份工件进行反例驱动的独立只读审查。

**写集**

无。

**依赖**

H0-60、H0-70。

**执行内容**

至少执行以下文档推演：

1. 正常 S1 tool dispatch。
2. 同请求精确 replay。
3. 同 claim 使用第二个 UUID。
4. 不同 ID 在同一 principal 下交叉拼接。
5. prepared 后崩溃。
6. G5 receipt 事务 rollback。
7. V25 已 settled 但 Cordis 未投影。
8. terminal-first 与 append-first。
9. unknown 后迟到 completion。
10. sealed 后伪造普通 append。
11. inverse 不按 DESC 或错误 op。
12. snapshot CAS 冲突。
13. pin 尚未释放的 teardown。
14. `known_not_sent` 误走 legacy failure。
15. missing ToolResultRecord。
16. MoonBit fresh-instance 成功误推 S1。
17. migration 17 已落地、18 尚未落地的中间状态。
18. G0 路径权限尚未获批。
19. 无 run 的合法 closing 操作。
20. 恢复世代缺失 evidence。

逐项检查 HC、HA、HM、HL 是否得出一致结果。

**产出**

供最终收敛任务消费的问题清单，按 blocker、major、minor 分类；不新增 review 文件。

**Done when**

- 每个 blocker 有精确文档定位。
- 所有问题区分事实错误、设计冲突和待验证项。
- 不将文档审查写成机器验证。

**禁止项**

不直接改文档，不运行数据库与测试。

**Size：M**

---

## H0-90 — 四文件统一收尾

**Goal**

修正独立审查中发现的问题，形成准确的 H0 文档状态和后续 phase readiness。

**写集**

按需修改以下四个且仅此四个文件：

- `docs/designs/v29-cordis-harness-contract-2026-12-26.md`
- `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`
- `docs/reviews/v29-g5h-conformance-matrix.md`
- `docs/reviews/v29-g5h-deviation-ledger.md`

**依赖**

H0-80。

**执行内容**

1. 修正文档冲突。
2. 核对最终引用行号。
3. 统一术语、状态和交叉索引。
4. 检查全部硬性禁止项。
5. 核对 H0 实际变化路径。
6. 逐项判断 Doc Status。
7. 列出进入 H1 前仍需完成的前置项。
8. 输出文档完成摘要，不修改主计划状态冒充 H0 已执行。

**Done when**

- 满足 §6.4 文档验收条件，或者明确报告 `INCOMPLETE`。
- 没有未解释的 blocker/major。
- 不存在新增机器 PASS。
- 不存在 H0 范围之外的改动。
- 不存在 commit/push/activation/signoff。

**禁止项**

不得用“后续再补”隐藏 H0 仍有互斥规则；不得修改冻结设计以消除写域问题。

**Size：M**

---

## 6.2 后续阶段退出条件

以下均为未来实施阶段的目标，不属于 H0 实际执行内容。

### H1 — 事件化关联与 migration 18

**前置：**

- HC、HA 对 H1 所需合同已冻结。
- G8-S WP0 核心接口已闭合。
- migration 17 已真实注册并可安装。
- H1 生产路径已有正式逐路径裁决。
- 没有 unresolved allocator、validator、ACL 或锁图 blocker。

**退出条件：**

1. `g5h` 精确安装 `1–5,7–18`。
2. G5、G8-S profile 仍保持历史边界。
3. version 6 未加载。
4. unknown 19 正确拒绝。
5. 两轮 clean scratch fresh apply、replay、cleanup。
6. migration 18 的 manifest 与函数 inventory 通过。
7. legacy event validation 行为未被放宽。
8. 非 Harness kind 不能经窄 writer 写入。
9. 所有合法状态迁移和非法跳转有独立证据。
10. 同授权并发 prepared 只有一个 attempt。
11. exact replay 不产生新 event、entry 或 allocator 消耗。
12. prepared 崩溃在具备 recovery 条件时形成正确 unknown 与 debt。
13. 重复、跳号、冲突、迟到和 sealed audit 全部可判定。
14. event/entry 正常路径原子提交与回滚。
15. authority role 审计无新增越权。

H1 不能因 registry accept 成功而宣称 Harness 已执行或 C17/Rust 已闭环。

### H2 — C17/Rust HarnessGateway over G5

**2026-12-27 Oracle 裁决（A+）：** H2 已拆为 **H2a**（`tool_call` + HarnessGateway over G5 + C17/Rust/MoonBit + ENV 通用/tool 向量 + listener 误路由拒绝）与 **H2b**（host `listener_call` + event 五模式 + frozen ordinal/join/短路/聚合 + dispatch debt + late audit）；拆分交付、不拆分合同，独立验收、联合判定；H2 总状态 = H2a PASS + H2b 未启动/阻塞 → INCOMPLETE，两者 PASS → PASS；H2b 启动前置为已获准的 listener writer 接缝（P2）；H2a 不得宣传为完整 H2 PASS。详见主计划 §7。

**前置：**

- H1 已满足对应机器门槛。
- 有获准的 representative Harness guest fixture。
- 可信 claim context 和 transaction composition 已确定。
- 不需要修改 G5 world、native SQL、receipt 或 trust chain。

**退出条件：**

1. C17、Rust 均能解析相同 Harness v1 request。
2. 同一业务向量产生相同规范化结果。
3. 两轮 clean build 符合 S1 要求。
4. 真实 G5 admission、approval、build、attestation、CAS、execute、receipt 可验证。
5. guest input 与 native 外层 envelope 严格分层。
6. ENV 系列全部正负向量通过。
7. Host 验证 effect/run/pin/episode/artifact 联合身份。
8. 已证明 step receipt ↔ Harness attempt 的真实关联。
9. execution disposition 与 Cordis outcome 正确映射。
10. 无第二次 settlement，无自动重发 uncertain。
11. stale、ACL、rollback 和崩溃窗口有故障注入证据。
12. 实际支持的 `tool_call` 与 host `listener_call` 路径分别验证；不得用 tool 证据替代 listener。
13. G5、G3、G4 回归不变。

若 listener 的独立 writer 接缝尚未获准或未实现，该行保持 PENDING/INCOMPLETE，不能省略后宣称 H2 全部闭环。

### H3 — Episode CAS、observe、inverse、teardown

**前置：**

- H2 已验证基本 dispatch。
- episode snapshot 存储与权限已经确认。
- 必需的额外 additive schema 已独立获准。
- closing 操作可获取合法 effect/claim 和冻结目标身份。

**退出条件：**

1. 四种 request kind 均有正式正负控制。
2. snapshot 首写、空 bytes、连续 revision 和 CAS conflict 通过。
3. 多 writer 并发只允许一个相同期望 revision 成功。
4. CAS、settlement 和权威事件不存在部分提交。
5. observe 不创建 claim，不推进业务状态。
6. service/listener inverse 使用 `delete_row`。
7. child inverse 使用 `dispose_child`，验证 tombstone。
8. closing 顺序为 seq DESC。
9. 原 pin 和 ownership 不能被 latest 替换。
10. inverse 重放不重复 apply。
11. inverse/teardown failure 有可恢复 debt。
12. unknown 迟到证据不覆盖原结局。
13. `accepted_unknown`、cleanup debt 和 readiness 保持原合同。
14. 六阶段 terminal barrier 不变。
15. 没有使用未经授权的外部 inverse 或补偿扩展。

---

## 6.3 未来机器验证入口

**以下命令全部为未来目标入口，本文未运行，不代表当前文件或 CLI 已存在，不代表通过。**

### H1 目标

```bash
uv run --frozen python -m v29.migrations accept --profile g8s
uv run --frozen python -m v29.migrations accept --profile g5h

uv run --frozen python v29/tests/test_g5h_registry.py
uv run --frozen python v29/tests/test_contracts.py
uv run --frozen python v29/tests/test_g3_registry_catalog.py
uv run --frozen python v29/tests/test_g5_registry.py
uv run --frozen python v29/tests/test_g5_executor_registry.py
```

联合 G8-S 目标：

```bash
uv run --frozen python v29/tests/test_stream_contract.py
uv run --frozen python v29/tests/test_stream_append.py
uv run --frozen python v29/tests/test_stream_terminal.py
uv run --frozen python v29/tests/test_stream_cursor.py
```

### H2 目标

```bash
uv run --frozen python v29/tests/test_cordis_harness.py
uv run --frozen python v29/tests/test_wasm_executor.py
uv run --frozen python v29/tests/test_g5_executor_budget.py
uv run --frozen python v29/tests/test_g5_executor_trust_chain.py
uv run --frozen python v29/tests/test_g5_g3_g4_integration.py
uv run --frozen python v29/tests/test_agent_loop.py
uv run --frozen python v29/tests/test_settlement_projection.py
```

### H3 目标

```bash
uv run --frozen python v29/tests/test_cordis_harness.py
uv run --frozen python v29/tests/test_cordis_harness_inverse.py
uv run --frozen python v29/tests/test_cordis_inverse.py
uv run --frozen python v29/tests/test_terminal_barrier.py
```

### H4 独立目标

```bash
uv run --frozen python v29/tests/test_cordis_harness_process.py
```

上述入口实施前应核验真实测试文件和 CLI 参数，并记录所需 fixture、版本和环境。

Live evidence 最低要求：

- 使用 disposable PostgreSQL 18.4，`server_version_num=180004`。
- 独立 scratch 和 scrubbed child environment。
- 有限 timeout、无真实 provider。
- 不覆盖共享 PostgreSQL 安装目录。
- 保留精确命令、版本、exit code、运行 ID、输入摘要和输出证据。
- 每轮提供 cleanup proof。
- 两轮 clean reproduction 独立记录。
- 失败尝试保留证据，不能覆盖后只展示成功结果。

已有 G5 的历史运行方式仅作为 evidence discipline 范本。

依据：`docs/reviews/v29-g5-conformance-matrix.md:11-25`。

---

## 6.4 H0 文档验收清单

H0-90 必须逐项核对下表，而不是只检查四个文件是否存在。

| ID | 检查 | 完成标准 |
|---|---|---|
| DOC-01 | 工件范围 | HC、HA、HM、HL 四份文档齐全 |
| DOC-02 | 状态声明 | 明确不是 gate PASS、activation 或 owner signoff |
| DOC-03 | 基线 | HEAD、输入状态、历史证据边界准确 |
| DOC-04 | 引用 | 重要事实均有有效 `path:start-end` |
| DOC-05 | Protocol | request/response 全字段、类型、条件与错误码闭合 |
| DOC-06 | CBOR | canonical、digest、双层大小限制无歧义 |
| DOC-07 | Authority | guest 与 Host 权限边界完整 |
| DOC-08 | Execution | G5/V25 事务模型分离 |
| DOC-09 | State machine | 七事件、连续 seq、合法转移、显式 fold 完整 |
| DOC-10 | Replay | exact、conflict、stale、unknown、late 各有明确行为 |
| DOC-11 | Recovery | CR-01–CR-14 全覆盖 |
| DOC-12 | Lifecycle | CAS、observe、inverse、teardown、debt、barrier 完整 |
| DOC-13 | Stream | 四/七/六层枚举及映射一致 |
| DOC-14 | Terminal | normal append 与 late audit 互不冲突 |
| DOC-15 | Migration | 17→18→19 与真实当前状态严格区分 |
| DOC-16 | Guard | 18 专属 manifest、dispatch、ACL 和 legacy 验证要求完整 |
| DOC-17 | Languages | S1=C17/Rust；MoonBit NO-GO；S2/S3/S4 边界清晰 |
| DOC-18 | Traceability | T1 H-01–H-14 与 T6 S1–S9 全覆盖 |
| DOC-19 | Evidence | 新增 machine status 全部 PENDING |
| DOC-20 | Ledger | D-G5H-01 open，新增差异均有 owner 和关闭条件 |
| DOC-21 | Write boundary | §13.4 只登记未来裁决需求，未越权修改 |
| DOC-22 | G8-S 同步 | WP0/WP1/WP2 具体修订条款完整 |
| DOC-23 | Pending 项 | 每项具备结论、推荐、理由、待验证阶段 |
| DOC-24 | 非目标 | 无代码、SQL、migration、stream 实现或 gate 执行 |
| DOC-25 | 工作区 | 无越界修改、无 commit、无 push |

### 引用核验规则

每个 file:line 引用需检查：

1. 路径对应实际仓库文件。
2. 行号覆盖被引用的语句或报告结论。
3. 不把研究推断写成直接源码事实。
4. 不把历史运行结果写成本次重跑。
5. 不使用失效引用证明新状态。
6. HC/HA/HM/HL 交叉引用在最终文档定稿后重新确定行号。
7. 未跟踪输入可以作为只读设计依据，但共享合同不得只依赖其他人不可获得的本地路径；必要规则必须完整落入 HA。
8. scratch evidence 若未提供实际文件，引用对应已提交报告，不声称已重新读取该 scratch。

---

## 6.5 最终状态判定与交接

### 可标记为 `H0 DOCUMENTATION FROZEN`

仅当：

- 四份文档已实际形成。
- DOC-01 至 DOC-25 全部满足。
- 核心合同不存在互斥规则。
- G8-S 联合接口所需的 WP0 前置项已经闭合。
- 重要规范均具有可追踪的负例和后续机器验证责任。
- 不存在未解释的 blocker 或 major。

此状态只表示文档合同完成，不表示 H1 可未经写域授权直接改生产文件。

### 必须标记为 `H0 INCOMPLETE`

存在下列情形之一：

- 关键合同仍无法确定。
- G8-S 的 validator、锁序或 retention 前置项未闭合。
- 文档引用无法支撑重要事实。
- 缺少必要的权限或状态机定义。
- 必须越过当前写域才能完成合同。
- 四文件之间仍存在冲突。

保持已完成章节的独立 `FROZEN` 或 `DOCUMENTED` 状态，明确阻塞原因和负责阶段，不将局部完成升级为全局完成。

### Orchestrate 最终交接摘要

交接时只报告：

1. 实际新增和修改的四份文档路径。
2. HC 已冻结的合同范围。
3. HA 对 G8-S WP0/WP1/WP2 的同步要求。
4. HM 文档状态统计与全部未来机器 PENDING 状态。
5. HL 新增偏差及现有 `D-G5H-01` 状态。
6. H1 前必须获得的正式路径裁决与 migration 17 前置。
7. 是否存在未解决 blocker。
8. 本阶段未运行的机器验证入口。
9. 无代码、SQL、migration、commit、push、activation 或 owner signoff 的明确声明。

---

> **2026-12-27 裁决更新：** 用户已决定 **MoonBit 作为 S1 第三语言接入**（H5b 条件 GO + H5c 落地）。本计划 §3.7 与 Q11 的 “S1 = C17 + Rust / MoonBit NO-GO” 为编制时口径；现行合同以 `docs/designs/v29-cordis-harness-contract-2026-12-26.md` §13 与 `docs/reviews/v29-g5h-conformance-matrix.md` 的 `LANG-*` 行为准。本计划其余内容不变。

**计划结束状态：`PLAN / NOT IMPLEMENTED`。**

本计划解决的是 H0 如何产出合同、联合附录、验收矩阵和偏差台账。只有实际完成上述四份工件并通过文档一致性验收，才可单独判断 H0 文档冻结状态；本计划本身不能作为该判断的完成证据。

> **LoopX 任务书指针：** G5H 的 LoopX Goal/Todo 映射见 `docs/plans/v29-cordis-harness-plan-2026-12-26.md` §7；H2 已拆为 H2a/H2b（A+：拆分交付，不拆分合同；独立验收，联合判定），本文件 §6.2 H2 的退出条件以该拆分为准。
