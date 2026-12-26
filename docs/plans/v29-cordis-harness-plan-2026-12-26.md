# V29 Cordis 多语言 Harness 开发计划（G5 完成、G6 未开启）

**状态：** 开发计划 / 待实施。不是 gate PASS，不是 G0 freeze，不是 production activation，不创建 owner signoff。  
**基线：** `pg-agent` `main` / `980e9969`（2026-12-26）。  
**输入：** 只读调查 T1–T6；G6 preflight；Oracle 双 lane 裁决 `new-chat-EBF711` / `new-chat-oracle-2-531064`；用户决定（分级接入、放弃 Calcit、MoonBit 与 Rust 同级、durable stream 同设计分开发）。

---

## 0. 一句话

**多语言 Cordis harness 不是“再做一个 wasm executor”，而是“把 Cordis 已有的 plugin body 合同接上一条事件驱动的宿主适配层”。**  
本计划新增窄 gate **G5H**：不改 G5 world/SQL/receipt，不改 G6 zero-import 语言矩阵，不开放 G7 host import；只做 **harness envelope + HarnessGateway + 事件化关联 + episode 状态 + closed-op inverse/teardown + 语言分级 + 与 G8-S 的流接口**。

## 1. 当前状态（事实）

| 项 | 状态 | 证据 |
|---|---|---|
| G5 | WP6 closeout；`g5` profile 到 `1..16`；version 6 deferred；unknown probe 17 | `docs/reviews/v29-g5-conformance-matrix.md` |
| G5 执行面 | zero-import、同步单 `step(bytes)->bytes`、fresh Store/Instance、无 host import/async/状态、depth=1、component ≤64 KiB、memory ≤16 MiB、input/output ≤1 MiB | `v29/wasm/pgagent_wasm/contracts/.../expected.wit:1-5`、`src/executor.rs:143-200` |
| G5 receipt | 事务内执行证据，不是 caller-keyed 幂等结算 | `sql/schema_v2_executor.sql:167-205` |
| G5 association | envelope 的 `effect_id/run_id/external_execution_id` 只做 host 校验，随后在 `Prepared` 中丢弃 | `src/trust_chain.rs:67-86,224-232` |
| Cordis events | `events` 有 `UNIQUE (entity_type, entity_id, entity_seq)`；`global_seq` 由 `event_allocator` 单写口分配；`event_payload_valid` 是**封闭 kind 集 + ELSE false** | `v29/cordis/schema_v1.sql:563-591`、`schema_v2.sql:852-953` |
| G4 接缝 | `ProviderGateway` + `GatewayDispatch` + `ExecutionResult`（V25 四标签）；`RuntimeWorker` 负责 claim/send/settle | `v29/runtime/gateway.py:44-89`、`worker.py:158-215` |
| V25 | 严格单次动作链（create→claim→boundary→reread→revalidate→IDLE→动作→evidence→settle） | `v29/exec/native/src/lib.rs:908-962,1138-1268` |
| 缺失 | 没有「G4 任意 dispatch → NativeOwnerExecute」的生产 composition root | `v29/tests/test_settlement_projection.py:312-336,377-400` |
| G6 | **未开启**；preflight：C17 GO、Rust GO、vectors GO、packaging GO；**JS/TS NO-GO** | `docs/reviews/v29-g6-preflight-summary.md` |
| MoonBit | Wasm/Wasm GC/JS/C 后端；Wasm 后端线性内存 + 引用计数；`#export_name` 可导出；**Component Model/canonical ABI/WIT 绑定无现行文档** | `moonbit-docs/next/language/ffi.md`、legacy wasi-http 示例（external） |
| G8-S | deep plan 已存在；migration 17；`run_stream_entries` FK `events(global_seq)`；producer 去重、cursor、terminal seal | `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md` |

## 2. 目标与非目标

### 2.1 目标

1. harness 作为 Cordis plugin body 被执行，结果写入 effect outcome / receipt / debt。
2. body 两类：`wasm_component`（G5）与 `process_invoke`（V25）。
3. 操作以闭合 CBOR envelope 表达，kind ∈ `dispatch | inverse | teardown | observe`。
4. harness 状态由 Cordis episode 持有，guest 无状态，`revision` CAS 写回。
5. S1 首批语言：**C17 + Rust + MoonBit**。MoonBit 经 H5（NO-GO）→ H5b（修复 allocator 与 post-return）后**重新准入**，条件是把补丁固化到语言目录并记录上游缺陷。
6. 与 G8-S 共用唯一排序权威 `events.global_seq`；harness 只写 events，G8-S 独占 stream 投影与 seal。
7. 不改 G5/G6/G7 既有合同与证据。

### 2.2 非目标

- 不新增 G5 world、不新增 guest 导出、不改 `pgagent_wasm` SQL/receipt/trust chain。
- 不开放 G7 host import / query / reentry。
- 不为 JS/TS 放宽 G5 限额；JS/TS 走 S3 process 或 deferred。
- 不声称 WASI 0.3 guest 内 async、多语言等价、production activation。
- 不把 Calcit 纳入交付范围（用户已放弃）。

## 3. 语言分级（用户已同意）

| 级别 | 形态 | 准入标准 | 首批语言 |
|---|---|---|---|
| **S1** | 小 wasm in-backend（G5） | zero-import、同步、component ≤64 KiB、memory ≤16 MiB、table ≤1,024、I/O ≤1 MiB、两轮 clean build 一致、Wasmtime 44 可执行、同实例重复调用内存稳定、通过同一 conformance/崩溃/限额测试 | **C17、Rust**（已验证）；**MoonBit**（H5b GO，条件准入） |
| **S2** | 大 wasm in-backend | 独立 resource class；重新证明内存、冷启动、超时、恢复；不得追溯放宽 S1 | 暂不立项 |
| **S3** | process body（V25） | 证明 launch/身份/超时/取消/崩溃后 unknown/reconcile/inverse/teardown；不自动重试 | JS/TS、Python、Erlang（按 H4 逐个准入） |
| **S4** | 外部 host | 身份认证、授权、来源证明、幂等、断连恢复 | Erlang/OTP + erlang_wasm（作为 Cordis 客户端，不是插件） |

**异步边界：** 异步调度、取消、结算统一归 **Cordis**；S1/S2 guest 不暴露 async、宿主重入或后台任务；S3/S4 可在内部 async，但对外服从同一 attempt/幂等/取消合同。

**MoonBit 处置（H5 → H5b）：**

- H5：M4 失败——同实例重复调用在 9,961,472 B（<16 MiB）`MemoryOutOfBounds`；NO-GO、移出 S1。
- H5b：根因是社区 shim `mizchi/moon_component 0.5.7` 的 `wasm_alloc` 用 `size+4` 分配但按 `ptr-8` 释放，且 `init_array8(ptr,0)` 长度置 0；修复为 `size+8`、`init_array8(ptr,size)`，并新增 `cabi_post_step` 调 `cabi_reset()`。
- 结果：同实例 20×1 MiB **20/20**，内存恒定 **4,980,736 B**；16/16 向量、20/20 runs；两轮 digest 一致（core `e1ad76dc…`、component `91534e1d…`、10,828 B）；真实 G5 **120/120** GO。
- 准入：**条件 GO**——补丁必须固化到语言目录模板，`cabi_post_step` 为必需导出，记录上游缺陷；否则再次移出。

证据：`docs/reviews/v29-h5-moonbit-report.md`、`docs/reviews/v29-h5b-moonbit-report.md`。

## 4. 架构裁决（Oracle 双 lane  reconciled）

| 裁决 | 结论 |
|---|---|
| H 是否成立 | **成立**；`ProviderGateway` 是 host 侧外接缝；HarnessGateway 是适配器，不是第二权威 |
| 单 `step` + 内部 CBOR kind | **可接受**；版本化、闭合 schema、四种 kind；异步/流式才需要新 world |
| guest 无状态 / episode 状态 | **一致**；guest 返回候选状态，Host 用 `revision` CAS 提交 |
| G5 receipt | **只当执行证据**，不足以证明关联、幂等、结算 |
| 关联存储 | **用 `v29_cordis.events`，不建平行关联表**；仍需要 migration 来注册 kind/validator（见 §5.4） |
| inverse `{op}` | **显式收窄**为 closed-op；否则 descriptor 扩展是前置 |
| 顺序 | **D₀ → A → C → B**，最后复验 D |
| G6 语言集 | **重裁**：wasm 首批 C17/Rust/MoonBit（MoonBit 条件准入）；JS/TS 走 S3/deferred；不放宽 G5 限额 |
| WASI 0.3 async | **独立探索轨**；G7 之后再考虑合入 |
| durable stream | **同设计、分开发**；G5H 只写 events，G8-S 独占 stream 表/cursor/seal |

## 5. G5H 合同

### 5.1 Envelope（`v29-harness-envelope-v1`）

```text
request =
  v: 1
  kind: dispatch | inverse | teardown | observe
  harness: { logical_artifact_id, build_id, abi_version }
  assoc:   { harness_attempt_id, effect_id, run_id, episode_id, fiber_id, attempt, fence, generation }
  call:    { key, op, input: bytes, budget: {...} }
  state:   { revision: uint, bytes: bytes }        # optional
  expect:  { output_schema_version: 1 }

response =
  v: 1
  disposition: ok | error | unknown | refused
  output:    bytes
  state:     { revision: uint, bytes: bytes }       # optional
  error:     { code, detail }
  usage:     { fuel_consumed, wall_ms }
  inverse_hint: { op }
```

约束：CBOR 用 `v29-cbor-profile-v1`；未知字段/重复键/非最短编码/超限拒绝；`assoc` 只作摘要，不是授权。

### 5.2 Host 组件

| 文件（拟新增） | 职责 |
|---|---|
| `v29/runtime/harness_protocol.py` | envelope 编解码、closed schema、kind 分发、错误闭集 |
| `v29/runtime/harness_gateway.py` | `ProviderGateway` 实现；wasm/process 路由；`ExecutionResult` 映射 |
| `v29/runtime/harness_attempts.py` | 事件化 attempt 状态机：append/读取/恢复/幂等 |
| `v29/cordis/schema_v4_harness.sql` | 扩展 `event_payload_valid` 的 harness kind + 窄 append 函数 |
| `v29/tests/test_cordis_harness.py` | 协议/关联/gateway live gate |
| `v29/tests/test_cordis_harness_inverse.py` | closed-op inverse/teardown/debt |

复用而不改写：`v29/runtime/gateway.py`、`worker.py`、V25 `NativeOwnerExecute`。

### 5.3 事件化关联（替代独立表）

**理由（已核验）：**

- `events` 有 `UNIQUE (entity_type, entity_id, entity_seq)`，可表达「每 attempt 每阶段一条」；
- `global_seq` 由 `event_allocator` 单写口分配，天然是唯一排序权威；
- G8-S 的 `run_stream_entries` 已 FK 到 `events(global_seq)`，事件化关联可直接被投影；
- 独立表会引入第二事实源与跨表核对。

**模型：**

```text
entity_type = 'harness_attempt'
entity_id   = harness_attempt_id
entity_seq  = 1 prepared | 2 dispatched | 3 settled | 4 unknown | 5 inverse_started | 6 inverse_done | 7 torn_down
effect_id   = Cordis effect
payload     = { effect_id, run_id, episode_id, fiber_id, attempt, fence,
                build_id, step_execution_id?, input_digest, output_digest?,
                disposition, reason? }
```

- 每阶段一条；重复 append 同 `(entity, seq)` 被唯一约束拒绝；
- 当前状态 = 该 entity 的最高 `entity_seq`；
- prepared 后崩溃、无 settled → `unknown` + debt，不盲重试；
- wasm 可同键重放且只结算一次；process 不得自动重试。

### 5.4 Migration 18

**必须新增 migration**（Oracle lane 一的“不需要 migration”被证据否定）：

- `event_payload_valid` 是封闭 kind 集且 `ELSE false`；新增 `harness.*` kind 必然修改该函数；
- 需要窄 append 函数（只允许 harness kind、固定 search_path、SECURITY DEFINER），否则 G5H 无法以受控方式写 events；
- function-bearing step 需要自己的 guard manifest（不能复用 G2/G5 manifest）；
- 版本：**G5H = 18**，unknown probe = **19**；G8-S 保持 **17**（其 deep plan 已声明）。

### 5.5 Cordis 侧 kind 归属

| effect kind | 首版入口 |
|---|---|
| `tool_call` | `HarnessGateway.send` |
| `listener_call`（host listener） | `HarnessGateway.send` |
| `inverse` | Cordis closing 路径调用 harness `inverse` kind |
| `teardown` | Cordis closing 路径 |
| `host_io` / `compensation` / `barrier` | 不在首版 |

## 6. 与 G8-S Durable Streams 的接口

**同设计、分开发。** G5H 只写 events；G8-S 写 `run_stream_entries`、producer 水位、cursor、seal。

| 项 | 合同 |
|---|---|
| 六种 kind | `harness.prepared / dispatched / settled / unknown / inverse / teardown`；可扩展 registry，不提前封死未来 kind |
| producer | `producer_id = harness:<harness_attempt_id>`；`producer_seq` = attempt 内单调序号；传输重试复用 producer 与 seq；真正新 attempt 用新 producer 并关联被替代 attempt |
| 排序 | 只用 `events.global_seq`；G5H 不分配、不预占、不二次分配；G8-S 投影继承 |
| terminal | `unknown` 不是 run terminal，不触发 seal；只有 run 进入 terminal 集合才 `seal_run_stream`；封口后迟到 settled 保留在 events 供审计，不改已封口 incarnation |
| payload | 大字节用 payload ref/digest；event payload 只放摘要 |
| cursor | G8-S 用 `after_global_seq`；不与 G4 session `after_event_seq` 混用 |
| 写入 | G5H 调 G8-S 拥有的事务内 append 接口（同一事务完成 producer CAS、global_seq 分配、event + stream entry） |

## 7. 分阶段计划

> 纪律：每阶段独立 commit/push，按路径 `git add`，不 `git add -A`；先绿后提交；失败即 `INCOMPLETE` 保留证据。

### H0 — 联合定界（1–2 天）

**写域：** `docs/designs/v29-cordis-harness-contract-2026-12-26.md`、`docs/reviews/v29-g5h-conformance-matrix.md`、`docs/reviews/v29-g5h-deviation-ledger.md`；与 G8-S WP0 同步的接口附录。  
**内容：** 冻结 envelope、事件状态机、六种 kind、producer 映射、terminal/unknown 规则、migration 判定、S1–S4 准入表。  
**退出：** 合同 + 负例清单 + 写域登记；不做实现。

### H1 — 事件化关联与 migration 18（2–3 天）

**写域：** `v29/cordis/schema_v4_harness.sql`、`v29/cordis/migrations.py`、`v29/migrations.py`、`v29/runtime/harness_attempts.py`、`v29/tests/test_g5h_registry.py`。  
**内容：** 扩展 `event_payload_valid` + 窄 append 函数；注册 18；`g5h` profile；probe 19；attempt 状态机与崩溃恢复测试。  
**退出：** fresh apply/replay/probe；同 `(entity,seq)` 重复被拒；prepared 崩溃 → unknown。

### H2 — C17/Rust HarnessGateway over G5（3–5 天）

**写域：** `v29/runtime/harness_protocol.py`、`harness_gateway.py`、`v29/tests/test_cordis_harness.py`。  
**内容：** envelope 编解码；`send` → `execute_step` → `ExecutionResult`；双语言 dispatch；两轮一致；无第二 authority。  
**退出：** C17/Rust 闭环；G5/G3/G4 回归不变。

### H3 — Episode 状态与 inverse/teardown（3–5 天）

**写域：** 同 H2 + `test_cordis_harness_inverse.py`、episode 快照迁移（如需）。  
**内容：** episode 快照 CAS；`observe`；closed-op inverse；teardown；unknown/reconcile；debt 阻塞 successor。  
**退出：** 四 kind 全绿；无重复结算；inverse 重放被拒。

### H4 — S3 Process body（3–5 天）

**写域：** `v29/runtime/harness_process.py`、`test_cordis_harness_process.py`、process profile 文档。  
**内容：** V25 路由；一个真实 process harness（Python 或 Node）；取消/超时/unknown/reconcile；不自动重试。  
**退出：** process 闭环；安全保证弱于 wasm 显式记录。

### H5 / H5b — MoonBit S1 准入（H5 NO-GO → H5b GO）

**计划：** `docs/plans/v29-h5-moonbit-plan-2026-12-26.md`、`docs/plans/v29-h5b-moonbit-plan-2026-12-27.md`  
**报告：** `docs/reviews/v29-h5-moonbit-report.md`（NO-GO）、`docs/reviews/v29-h5b-moonbit-report.md`（GO）

| 项 | H5 | H5b |
|---|---|---|
| M1 工具链 | PASS | PASS |
| M2 core 零 import | PASS | PASS |
| M3 embed/new、world | PASS | PASS |
| M4 内存/重复调用 | **FAIL**（9.96 MB OOB） | **PASS**（20/20，恒定 4.98 MB） |
| M5 Wasmtime 44 | PASS 11/11 | PASS 16/16、20/20 runs |
| M6 两轮 digest | PASS | PASS（core `e1ad76dc…`、component `91534e1d…`、10,828 B） |
| M7 真实 G5 | PASS | PASS 120/120 |
| M8 与 C17/Rust | PASS | PASS |

**处置：** 重新准入，条件：allocator 补丁固化、`cabi_post_step` 必需、上游缺陷记录。

## 8. 与 G6/G7 的关系

| 项 | 结论 |
|---|---|
| G6 正式 | 重裁：wasm 首批 C17/Rust/MoonBit（条件准入）；JS/TS 走 S3/deferred；G6 仍只做 zero-import core |
| G6 并行 | H1/H2 期间可并行做 G6 的 C17/Rust 正式化与 vectors 迁移 |
| G7 | 仍负责 capability/query/reentry；G5H 不碰 host import |
| WASI 0.3 async | 独立探索轨 |
| production activation | 独立；G5H 不改变 G5 的 production 状态 |

## 9. 需要用户拍板

| # | 决策 | 推荐 |
|---|---|---|
| D1 | G5H 用 events 承载关联（不建表） | **是**（唯一约束已够） |
| D2 | migration 18 = harness kind + 窄 append；probe 19 | **是** |
| D3 | inverse 首版 closed-op | **是** |
| D4 | JS/TS 首版 S3 process 或 deferred | process 或 deferred；不放宽 S1 限额 |
| D5 | MoonBit 处置 | **已执行：H5b GO，条件重新准入 S1**（见 H5b 报告） |
| D6 | S4 Erlang host 是否单独立项 | **是** |

## 10. 风险（按概率）

1. **MoonBit 社区 shim 补丁的长期维护**：allocator 与 post-return 需随 MoonBit/上游升级重验；
2. **事件唯一约束/事务边界不足**，重试产生重复 attempt 转换；
3. **G5H 与 G8-S 分开开发导致 producer/global_seq/seal 漂移**；
4. **崩溃或迟到结果**造成 receipt/event/stream 不一致；
5. **S3 异步恢复与 inverse 复杂度**挤占 S1 交付；
6. **migration 编号漂移**（17/18/19）。

## 11. 还需补充研究

| # | 问题 | 方法 | 失败改变什么 |
|---|---|---|---|
| R1 | MoonBit 补丁在上游升级后是否仍成立 | 每次升级重跑 M4b/M5/M7；跟踪 `mizchi/moon_component` | 失效则再移出 S1 |
| R2 | events 唯一约束/事务边界是否足够 | prepared/receipt/settle 三点故障注入 | 需要补最小 CAS 索引 |
| R3 | G8-S 投影重复/乱序/迟到 settle | 并发 append + seal 测试 | 需要单一 stream writer adapter |
| R4 | V25 process 取消/退出/结果未达 | 真实进程 smoke + 强停 | H4 缩减或 S3 不准入 |
| R5 | S2 隔离能力 | 资源耗尽/取消 | S2 不立项 |

## 12. 现在不能声称的事

- 不能声称 G5H 是 gate PASS；
- 不能声称 MoonBit 已达 Rust 同级成熟度；H5 为 NO-GO，H5b 为条件 GO；
- 不能声称多语言 harness 已实现或等价；
- 不能声称 G6/G7 完成；
- 不能声称 production activation 已启用；
- 不能声称 WASI 0.3 async 可用；
- 不能声称 G5 receipt 能证明幂等或结算。

## 13. 引用

- 调查：`docs/reviews/v29-cordis-harness-research/t1–t6`、`summary.md`
- G5：`docs/reviews/v29-g5-conformance-matrix.md`、`v29-g5-deviation-ledger.md`
- G6 preflight：`docs/reviews/v29-g6-preflight-summary.md`
- H5 MoonBit：`docs/plans/v29-h5-moonbit-plan-2026-12-26.md`、`docs/reviews/v29-h5-moonbit-report.md`
- H5b MoonBit：`docs/plans/v29-h5b-moonbit-plan-2026-12-27.md`、`docs/reviews/v29-h5b-moonbit-report.md`
- G8-S：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`
- Hatchet：`docs/plans/v29-hatchet-streaming-research-2026-12-26.md`
- 设计：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`v29-exec-seam-v1.md`
- Oracle：`new-chat-EBF711`、`new-chat-oracle-2-531064`
