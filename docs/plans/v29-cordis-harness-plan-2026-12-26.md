# V29 Cordis 多语言 Harness 开发计划（G5 完成、G6 未开启）

**状态：** 开发计划 / 待实施。不是 gate PASS，不是 G0 freeze，不是 production activation，不创建 owner signoff。  
**基线：** `pg-agent` `main` / `d8348ead`（2026-12-26）。  
**输入：** 只读调查 `docs/reviews/v29-cordis-harness-research/t1–t5`；G6 preflight 报告（未跟踪研究输入）；RepoPrompt Oracle 双 lane 裁决（`new-chat-1F7D53` / `new-chat-oracle-2-2F4F5E`）。

---

## 0. 一句话

**多语言 harness 不是“再做一个 wasm executor”，而是“把 Cordis 已有的 plugin body 合同接上一条可执行的宿主适配层”。**  
本计划新增一个窄 gate（暂称 **G5H / Cordis Harness**）：不改 G5 world/SQL/receipt，不改 G6 的 zero-import 语言矩阵，不开放 G7 host import；只做 **harness envelope + HarnessGateway + 关联日志 + episode 状态 + closed-op inverse/teardown + 双语言闭环**。

## 1. 当前状态（事实）

| 项 | 状态 | 证据 |
|---|---|---|
| G5 | WP6 closeout；`g5` profile 到 `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16`；version 6 deferred；unknown probe 17 | `docs/reviews/v29-g5-conformance-matrix.md`、`v29-g5-deviation-ledger.md` |
| G5 执行面 | zero-import、同步单 `step(bytes)->bytes`、fresh Store/Instance、无 host import/async/状态、depth=1、component ≤64 KiB、memory ≤16 MiB、input/output ≤1 MiB | `v29/wasm/pgagent_wasm/contracts/.../expected.wit:1-5`、`src/executor.rs:143-200`、`src/budget.rs:8-14` |
| G5 receipt | 事务内执行证据；不是 caller-keyed 幂等结算 | `v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:167-205` |
| G5 association | envelope 的 `effect_id/run_id/external_execution_id` 只做 host 校验，随后在 `Prepared` 中丢弃 | `v29/wasm/pgagent_wasm/src/trust_chain.rs:67-86,224-232` |
| G4 接入点 | `ProviderGateway` + `GatewayDispatch` + `ExecutionResult`（V25 四标签）；`RuntimeWorker` 负责 claim/send/settle | `v29/runtime/gateway.py:44-89`、`v29/runtime/worker.py:158-215` |
| V25 执行段 | 严格单次动作链（create→claim→boundary→reread→revalidate→IDLE→一次动作→evidence→settle），post-action 不自动重放 | `v29/exec/native/src/lib.rs:908-962,1138-1268` |
| 缺失 | 没有「G4 任意 dispatch → NativeOwnerExecute」的生产 composition root | `v29/tests/test_settlement_projection.py:312-336,377-400` |
| Cordis 语义 | manifest/body/lifecycle/pin/inverse/debt/event/run 已在设计中冻结 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:187-351` |
| 写边界 | §13.4 G7 行只列 README，不足以合法修改 G5 native | 同文件 `:1015,1115` |
| G6 | **未开启**；preflight：C17/Rust/vectors/packaging GO；**JS/TS 硬 NO-GO**；无 `v29/wasm/languages/**`、`v29/wasm/vectors/**`、`test_multilang.py` | `docs/reviews/v29-g6-preflight-summary.md`（未跟踪研究输入） |

## 2. 目标与非目标

### 2.1 目标

1. 让一个 harness（Cordis plugin body）能被执行，并把结果写入 Cordis 的 effect outcome / receipt / debt。
2. harness 可以是 **wasm_component**（经 G5）或 **process_invoke**（经 V25）。
3. harness 的操作以**闭合 CBOR envelope** 表达，至少四种 kind：`dispatch`、`inverse`、`teardown`、`observe`。
4. harness 状态由 **Cordis episode** 持有，guest 无状态；状态以 `revision` CAS 写回。
5. 首版支持 C17 与 Rust 两个 wasm harness，跑通双语言闭环；Calcit 作为限时第三 canary。
6. 不改变 G5/G6/G7 的既有合同与证据。

### 2.2 非目标

- 不新增 G5 world、不新增 guest 导出、不改 `pgagent_wasm` SQL/receipt/trust chain。
- 不开放 G7 的 host import / query / reentry；首版 harness 不能回调数据库。
- 不把 JS/TS 塞进 64 KiB 的 G5 上限；不为 JS/TS 放宽 G5 资源限制。
- 不声称 WASI 0.3 async、多语言等价、production activation。
- 不把 `erlang_wasm` 当成 Erlang→Wasm 编译器（它是 Erlang 写的 Wasm host）。

## 3. 架构裁决（Oracle 双 lane 一致）

### 3.1 H 成立，但定位是适配层

**成立。** `ProviderGateway` 是正确的 host 侧外接缝；`HarnessGateway` 按 manifest 把 `wasm_component` 路由到 G5、把 `process_invoke` 路由到 V25；`RuntimeWorker` 继续独占 claim/settle。**不新增第二套调度/结算路径。**

### 3.2 单 `step` + 内部 CBOR kind 可接受

首版不新增 guest 导出或 world。前提：

- envelope 必须**版本化、确定性 CBOR、闭合 schema**；
- kind 严格四种，未知 kind/版本/字段按 closed-key 拒绝；
- `observe` 只读；`dispatch/inverse/teardown` 返回“建议的新状态”，由 Host 校验后提交；
- 异步、流式、可恢复中断**不在首版**，需要另立 world。

### 3.3 Guest 无状态、状态放 episode

与 Cordis 语义一致：episode 持有版本化 harness 快照；fiber/pin/debt 等权威生命周期仍由 Cordis 管理。输出状态必须经 Host 校验并以 `revision` CAS 写入，不能盲信 guest。

### 3.4 G5 receipt 只当执行证据

足以证明“这次 step 执行过”，**不足以**证明关联、幂等或结算。Cordis 的 effect claim/outcome/debt 才是权威。

### 3.5 Host 必须维护 effect↔step 关联

G5 丢弃 association ID，因此 Host 必须持久化唯一 `harness_execution` 记录：`effect_id, run_id, episode_id, attempt, fence, input_digest, step_execution_id, output_digest, disposition`。

- 调用前记录 prepared；
- 返回后绑定 receipt/结果；
- 重试沿用同一 `harness_execution_id`；
- prepared 后崩溃：wasm 可同键重放且只结算一次；process 不得盲重试；
- 可能已执行但结果不可证 → `unknown` + debt，禁止根据孤立 receipt 推断成功。

### 3.6 inverse `{op}` 显式收窄

首版接受 `{op}` descriptor，但**只支持可由已持久化 episode/contribution 上下文完整恢复的白名单 op**；未知 op 在执行前拒绝。若首版要求任意参数化或外部副作用补偿，则 descriptor 扩展是前置条件，不能宣称已实现完整设计。

### 3.7 顺序：D → A → C → B，最后复验 D

- **D₀ 最小能力面**：manifest/capability/budget/policy 准入校验；
- **A 调度与结算**：composition root、关联、settle/reconcile；
- **C 生命周期与状态**：episode 快照、pin、teardown；
- **B 反演与补偿**：closed-op inverse、失败转 debt、successor 约束。

### 3.8 G6 语言集应重裁

- wasm 首批：**C17 + Rust**；
- Calcit：限时第三 canary，不作 G5H 闭环必要条件；
- JS/TS：**不进入 current G5 合同的 wasm 首批**；首版走 process body 或 deferred；
- Python/Erlang：process body 或 deferred；
- 不放宽 component/envelope/table 上限来“救”JS/TS。

### 3.9 WASI 0.3 async 独立

放**独立探索轨**；生产集成留到 G7 之后的新 world。最小验证：固定 Wasmtime 44 的一个真实 component 完成 pending→resume、timeout/cancel、崩溃恢复，证明不重复 settle，并复测尺寸/构建一致性。不得跨等待持有数据库事务。

## 4. 新 gate：G5H（Cordis Harness）

### 4.1 Gate 范围

| 项 | 内容 |
|---|---|
| 入口 | `ProviderGateway` 实现 `HarnessGateway`（`send/start/cleanup/status/reconcile/close`） |
| 协议 | `v29-harness-envelope-v1`（closed CBOR） |
| 关联 | `v29_cordis.harness_executions`（additive） |
| 状态 | episode 快照 + `revision` CAS |
| 反演 | `{op}` closed-op inverse；teardown 走 closing 路径 |
| 语言 | C17 + Rust（wasm）；process body 单列 H4 |
| 非目标 | G7 host import/query、WASI 0.3 async、G6 语言矩阵 |

### 4.2 Envelope（草案，`v29-harness-envelope-v1`）

```text
request =
  v: 1
  kind: dispatch | inverse | teardown | observe
  harness: { logical_artifact_id, build_id, abi_version }
  assoc:   { effect_id, run_id, episode_id, fiber_id, attempt, fence, generation }
  call:    { key, op, input: bytes, budget: {fuel, memory_bytes, table_elements, input_bytes, output_bytes, depth} }
  state:   { revision: uint, bytes: bytes }        # optional, absent = no state
  expect:  { output_schema_version: 1 }

response =
  v: 1
  disposition: ok | error | unknown | refused
  output:    bytes                                  # dispatch/observe
  state:     { revision: uint, bytes: bytes }        # optional new snapshot
  error:     { code, detail }                        # closed code set
  usage:     { fuel_consumed, wall_ms }
  inverse_hint: { op }                               # optional, closed set
```

约束：CBOR 用已冻结的 `v29-cbor-profile-v1`；未知字段、重复键、非最短编码、超限一律拒绝；`assoc` 只作摘要，不是授权。

### 4.3 Host 组件

| 文件（拟新增） | 职责 |
|---|---|
| `v29/runtime/harness_protocol.py` | envelope 编解码、closed schema、kind 分发、错误闭集 |
| `v29/runtime/harness_gateway.py` | `ProviderGateway` 实现；wasm/process 路由；`ExecutionResult` 映射 |
| `v29/runtime/harness_association.py` | effect↔step 关联日志、崩溃恢复、unknown/debt 判定 |
| `v29/cordis/schema_v4_harness.sql`（拟） | `harness_executions` 表 + 窄写函数；additive |
| `v29/tests/test_cordis_harness.py` | 协议/关联/gateway live gate |
| `v29/tests/test_cordis_harness_inverse.py` | closed-op inverse/teardown/debt |

复用而不改写：`v29/runtime/gateway.py`、`v29/runtime/worker.py`、V25 `NativeOwnerExecute`。

### 4.4 Association 表（草案）

```sql
CREATE TABLE v29_cordis.harness_executions (
  harness_execution_id uuid PRIMARY KEY,
  effect_id uuid NOT NULL,
  run_id uuid,
  episode_id uuid,
  attempt bigint NOT NULL,
  fence bigint NOT NULL,
  logical_artifact_id text NOT NULL,
  build_id uuid NOT NULL,
  step_execution_id uuid,
  input_digest text NOT NULL,
  output_digest text,
  disposition text NOT NULL,          -- prepared | ok | error | unknown | refused
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT harness_executions_disposition CHECK (disposition IN (...)),
  CONSTRAINT harness_executions_input_digest CHECK (input_digest ~ '^[0-9a-f]{64}$'),
  CONSTRAINT harness_executions_output_digest CHECK (output_digest IS NULL OR output_digest ~ '^[0-9a-f]{64}$')
);
```

- 只由窄写函数写（SECURITY DEFINER，固定 `search_path`）；
- `prepared` 在调用前提交；`ok/error/unknown/refused` 在返回后提交；
- 崩溃扫描：`prepared` 超时且无 receipt → `unknown` + debt，不自动重派 process。

### 4.5 Cordis 侧的 kind 归属

| effect kind | 首版入口 | 说明 |
|---|---|---|
| `tool_call` | `HarnessGateway.send` | 主路径 |
| `listener_call`（host listener） | `HarnessGateway.send` | 与 event 五模式共用 |
| `host_io` | 暂不 | 需要 G7 或 V25 显式路径 |
| `inverse` | Cordis closing 路径调用 harness `inverse` kind | 不走 `send` 的 claim |
| `compensation` | V25/operator | 不在首版 |
| `dispatch`/`barrier` | 不归 harness | 由 Cordis driver 处理 |

## 5. 分阶段计划

> 纪律：每阶段独立 commit/push，按路径 `git add`，不 `git add -A`；每阶段先绿后提交；失败即 `INCOMPLETE` 保留证据。

### H0 — 定界与合同（1–2 天）

**写域：** `docs/designs/v29-cordis-harness-contract-2026-12-26.md`（新增）、`docs/reviews/v29-g5h-conformance-matrix.md`、`docs/reviews/v29-g5h-deviation-ledger.md`。  
**内容：**

1. 冻结 `v29-harness-envelope-v1` 的 closed schema 与错误闭集；
2. 明确 G5H 的写域（本文件 §4.3/§4.4）；
3. 提出 §13.4 的 G5H 行（新增 Create/Modify 清单），作为后续实施的前置登记；
4. 定义 gate 行：协议、关联、双语言 dispatch、observe、inverse/teardown、崩溃恢复、no-double-settle。

**退出：** 合同文本 + 负例清单 + 写域登记；可由用户直接审阅。不做实现。

### H1 — 关联与迁移（2–3 天）

**写域：** `v29/cordis/schema_v4_harness.sql`、`v29/cordis/migrations.py`、`v29/migrations.py`、`v29/tests/test_g5h_registry.py`、`v29/cordis/sql_harness_port.py`。  
**内容：**

1. 注册 migration **18**（`0018_cordis_harness`），catalog + registrar 一致；
2. 新增 `harness_executions` 表与窄写函数；只含 table/function，不需要 G2/G5 guard；
3. 新 profile `g5h = g5 ∪ {18}`；unknown probe 移到 **19**（硬编码与动态 max+1 同步）；
4. 负例：缺 18 拒绝、18 已注册但 probe 仍为 18 拒绝、stale fence 零写。

> 版本分配：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md` 已声明 G8-S 使用 17。本计划让号，G5H 用 18；若 G8-S 最终不先落地，H0 可改为 G5H=17、G8-S=18，但必须在两边 WP0/H0 同步，不得实现时争抢。

**退出：** fresh apply 到 18、replay、unknown probe 19、关联 round-trip；G5 全套回归不变。

### H2 — HarnessGateway over G5（3–5 天）

**写域：** `v29/runtime/harness_protocol.py`、`v29/runtime/harness_gateway.py`、`v29/runtime/harness_association.py`、`v29/tests/test_cordis_harness.py`。  
**内容：**

1. envelope 编解码 + closed schema 负例；
2. `HarnessGateway.send` 路由到 G5：构造 envelope → `execute_step` → 解析 → `ExecutionResult`；
3. association 日志：prepared/ok/error/unknown/refused；
4. 用 G6 preflight 的 C17 与 Rust component 跑双语言 dispatch；
5. 崩溃注入：prepared 后丢弃结果 → scanner 记 `unknown` + debt；wasm 同键重放只结算一次。

**退出：** C17/Rust 双语言 dispatch→settle 闭环；两轮一致；无第二 authority；G5/G3/G4 回归不变。

### H3 — Episode 状态与 inverse/teardown（3–5 天）

**写域：** 同 H2 三文件 + `v29/tests/test_cordis_harness_inverse.py`、episode 快照迁移（如需新表或列）。  
**内容：**

1. episode 快照读写 + `revision` CAS；guest 返回候选状态，Host 校验后提交；
2. `observe` 只读路径；
3. closing 路径调用 harness `inverse`（closed-op）；未知 op 执行前拒绝；
4. `teardown` 清理；未知/未结算不得 close；失败转 debt；
5. 负例：revision 冲突、teardown 后调用、inverse 重放、debt 阻塞 successor。

**退出：** 四 kind 全绿；inverse/teardown/debt 闭环；无重复结算。

### H4 — Process body（可选，2–4 天）

**写域：** `v29/runtime/harness_process.py`、`v29/tests/test_cordis_harness_process.py`、process profile 文档。  
**内容：** 把同一 envelope 路由到 V25 `NativeOwnerExecute`；首版只做 one-shot；不做 pending-steer、不做外部 provider；进程沙箱/终止/清理需单独验收。

**退出：** 一个真实 process harness（如 Python 或 Node）跑通 dispatch；证明不自动重试、unknown 进 debt；明确其安全保证弱于 wasm。

### H5 — Calcit canary（限时，1–2 天，非阻塞）

**内容：** 用 calcit 生成 10 KB 级 component，验证：

1. Wasmtime 44 能否加载/执行；
2. 同一 envelope 向量是否通过；
3. 两轮构建是否一致。

**退出：** GO/NO-GO/INCONCLUSIVE；失败不阻塞 H1–H3。

## 6. 与相邻 gate 的关系

### 6.1 与 G8-S Durable Run Streams 的接口

**结论：机制上独立 gate，语义上必须联合设计。**

| 维度 | 归属 | 说明 |
|---|---|---|
| 插件执行 | **G5H** | HarnessGateway、envelope、association、episode 状态 |
| 持久流 | **G8-S**（`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`） | `run_stream_entries`、cursor、tail poller、backpressure、terminal high-watermark |
| token delta | **G4/BFF** | 尽力而为展示流，不进 G5H，也不进权威 stream |
| guest 内 streaming | **G7+ / 独立** | WASI 0.3 `stream<T>`；G5 是 zero-import，首版不做 |

三个硬耦合点，必须在 H0 与 G8-S WP0 同时冻结：

1. **单一排序权威**：harness 事件与 stream entry 都使用 `v29_cordis.events.global_seq`；不得出现第二 offset。
2. **terminal/unknown 一致**：harness `unknown` 必须同时是 stream 可见状态，并与 debt 一致；stream 不得把 `unknown` 显示成完成。
3. **长任务可观测性**：S3 process harness 的进度/心跳只有经 durable stream 才能被 UI 订阅；S1 wasm 只能给 step 边界事件。

G5H 需要向 G8-S 提供的 event kind（可扩展 registry，不提前封死）：

```text
harness.prepared / harness.dispatched / harness.settled /
harness.unknown / harness.inverse / harness.teardown
```

G5H 不实现 stream 表、cursor、poller；G8-S 不实现 harness 执行。两者只在 events 的 kind registry 与 terminal high-watermark 上对齐。

### 6.2 与 G6/G7 的关系

| 项 | 结论 |
|---|---|
| G6 正式 | 建议**重裁**：wasm 首批 C17+Rust；JS/TS 走 process 或 deferred；Calcit 作 canary。G6 仍只做 zero-import core，不承担 harness 语义 |
| G6 并行 | H1/H2 期间可并行做 G6 的 C17/Rust 正式化与 vectors 迁移；两者写域不重叠 |
| G7 | 仍负责 capability/query/reentry；G5H 不碰 host import。G7 的 WIT 草案（若含 invoke/query）与 G5H 的 envelope 是两层，不要合并 |
| WASI 0.3 async | 独立探索轨；不在 G5H，也不在 G7 首版 |
| production activation | 仍独立；G5H 不改变 G5 的 production 状态 |

## 7. 需要用户拍板的事项

| # | 决策 | 推荐 |
|---|---|---|
| D1 | 是否为 G5H 注册 migration 18（新增 `harness_executions`），把 17 留给 G8-S | **是**；G8-S 计划已声明 17 |
| D2 | association 日志放 Cordis schema 还是独立 schema | Cordis（`v29_cordis`），与 effect 同域、同事务 |
| D3 | inverse 首版只支持 closed-op 还是等完整 descriptor | **closed-op**，显式收窄并写入 ledger |
| D4 | JS/TS 首版走 process body 还是 deferred | process body（H4）或 deferred；**不放宽 G5 限额** |
| D5 | Calcit 是否纳入 G5H 首版闭环 | 不纳入；限时 canary |
| D6 | WASI 0.3 async 是否单独立项 | **是**，独立探索轨 |

## 8. 风险（按概率）

1. **跨语言 CBOR/状态摘要漂移**：C17 与 Rust 对同一 envelope 的字节解释不一致。
2. **崩溃关联与重复结算**：prepared 窗口 + receipt 丢失导致重复 settle。
3. **Gateway 会话语义阻抗**：`subscribe/interrupt/reconcile` 在同步 wasm 下无法真实实现，可能被伪装。
4. **episode 快照超限或 CAS 冲突**：1 MiB envelope 上限约束状态大小。
5. **process 隔离/终止不足**：process body 的沙箱与清理弱于 wasm。
6. **`{op}` 表达力不足**：closed-op 无法覆盖真实反演需求。
7. **Calcit 运行时兼容性**：Wasmtime 44 可能不兼容。
8. **WASI 0.3 工具链变动**：官方测试/运行时仍在演进。

## 9. 还需补充研究的信息

| # | 问题 | 为什么 | 怎么验证 | 失败会改变什么 |
|---|---|---|---|---|
| R1 | `ProviderGateway.subscribe/interrupt/reconcile` 在同步 wasm harness 下的真实语义 | 避免把不可实现能力伪装成契约 | 读 `gateway.py`/`worker.py` 并做 adapter 原型 | 需要把这三个方法标为 `not_supported` 或另立异步端口 |
| R2 | G5 receipt 与 episode/association 的事务边界 | 决定未知窗口大小 | prepared/receipt/settle 三点故障注入 | 若无法恢复，需强化 association CAS 或只允许纯 wasm 自动恢复 |
| R3 | V25 process runner 的真实可用性 | 决定 JS/TS/Python/Erlang 首版 | 各语言一次 dispatch + 强停 smoke | 失败则对应语言 deferred |
| R4 | Calcit 在 Wasmtime 44 的加载/执行 | 决定第三 canary | 固定工具链实测 | 失败则取消 canary |
| R5 | WASI 0.3 async 在 Wasmtime 44 的可用性 | 决定 async 轨是否可行 | 真实 component + pending/resume/cancel/恢复 | 失败则 async 生产集成继续冻结 |
| R6 | `{op}` descriptor 能否恢复补偿参数 | 决定 inverse 首版范围 | 重启后回放已存 episode/contribution | 失败则 descriptor 扩展成为前置 |

## 10. 现在不能声称的事

- 不能声称 G5H 是 gate PASS；
- 不能声称多语言 harness 已实现或等价；
- 不能声称 G6/G7 已完成；
- 不能声称 production activation 已启用；
- 不能声称 WASI 0.3 async 可用；
- 不能声称 G5 receipt 能证明幂等或结算。

## 11. 引用

- 调查：`docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md`、`t2-dispatch-seam.md`、`t3-g5-execution-constraints.md`、`t4-write-migration-surface.md`、`t5-external-reference-shapes.md`
- G5：`docs/reviews/v29-g5-conformance-matrix.md`、`v29-g5-deviation-ledger.md`、`docs/plans/v29-g5-executor-2026-12-26.md`
- G6 preflight：`docs/reviews/v29-g6-preflight-summary.md`（未跟踪研究输入）
- 设计：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`v29-exec-seam-v1.md`
- 代码：`v29/runtime/gateway.py`、`v29/runtime/worker.py`、`v29/cordis/schema_v2.sql`、`v29/wasm/pgagent_wasm/src/trust_chain.rs`
- Oracle：`new-chat-1F7D53`（Opus）、`new-chat-oracle-2-2F4F5E`（GPT-6.3 Astra High）
