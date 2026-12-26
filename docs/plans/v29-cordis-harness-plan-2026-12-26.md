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

## 7. LoopX 任务书

> **范围与状态：** 本节把 G5H 开发计划映射为可交给 LoopX 的 Goal/Todo；只写执行映射，不复制合同正文，不新增合同条款。**本节不是 gate PASS，不是任何机器验证结果；所有验证命令均未运行，`期望退出码 0` 只是未来目标。** H2 按 Oracle A+ 裁决拆为 H2a/H2b（见 §7.3）。

> **前置引擎坐标（2026-12-27）：** H2a 的机器证据必须绑定 G5 executor 的已接受 engine 坐标。当前候选为 `wasmtime 52.0.1`（branch `v29/engine-v2`，`engine_fingerprint 92f0f5dc…`；14 个 G5 gate 已在候选树全绿，见 `docs/reviews/v29-engine-v2-candidate-2026-12-27.md` 与 `docs/reviews/v29-g5-conformance-matrix.md` 的 engine-v2 段）。候选合入前，H2a 若在 44 坐标运行，必须标注坐标并在引擎换代后重跑，不得把 44 坐标证据当作最终 PASS。H1 与引擎无关，可在任一坐标开发；parser 0.264 不属于本前置，且不得占用 17（G8-S WP1）或 18（H1），需另排 19+。

**编号说明：** 主计划原 §7 分阶段计划顺延为 §8，原 §8–§13 顺延为 §9–§14；本节为新增 LoopX 任务书 §7。

**简称：** `HM` = `docs/reviews/v29-g5h-conformance-matrix.md`；`HL` = `docs/reviews/v29-g5h-deviation-ledger.md`；`HA` = `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`；`HC` = `docs/designs/v29-cordis-harness-contract-2026-12-26.md`。`raw` = `v29/.scratch/g5h/<todo-id>/`（gitignored、0700/0600，不提交、不覆盖既有证据）。

### 7.1 Goal 边界表

| Goal | 范围 | 依赖 | 完成判定 |
|---|---|---|---|
| **G0 前置** | G8-S WP0 合同闭合（retention class、mixed-writer 锁图、validator/ACL）+ WP1 migration 17（`g8s`、probe 18）+ H0 收口（HA/HM/HL 同步与 Review）。 | 无（H0 HC/HA/HM/HL 为输入；G0 自己完成 H0 收口；不要求 H1）。 | WP0 三项 blocker 关闭；`accept --profile g8s` 两轮 clean scratch；probe 18；H0 HA/HM/HL 一致且 Review PASS；不声称 H1 完成。 |
| **G1 H1** | migration 18（`schema_v4_harness.sql`、专属 guard manifest、`g5h` profile、probe 19）+ 事件化 attempt（`harness_attempts.py`、状态迁移/崩溃测试）。 | G0 PASS。 | `g5h` 精确安装 `1–5,7–18`；17/18 串行；两轮 clean scratch accept；probe 19；legacy validator 不变；attempt 状态机与 CR-01–14 测试通过；Review PASS。 |
| **G2 H2a** | `tool_call` + HarnessGateway over G5 + C17/Rust/MoonBit + ENV 通用/tool 向量 + listener 误路由拒绝。 | G1 PASS；representative guest fixture 获准；§13.4 路径裁决；可信 claim context 与 transaction composition 确定。 | H2a 独立验收 PASS（只覆盖 tool 路径）；三语言同一 request/向量；ENV 通用/tool 向量；step receipt ↔ attempt 关联；无第二次 settlement；listener 误路由拒绝；Review PASS。**H2a PASS 不等于 H2 PASS。** |
| **G3 H3** | episode snapshot CAS + observe + closed-op inverse + teardown/debt/barrier。 | G2 H2a PASS；episode snapshot 承载与权限确认；必要 additive schema 已获准。 | 四 kind 正负例；snapshot CAS/observe/closed-op/teardown/debt/barrier 测试通过；Review PASS。 |
| **G4 H2b** | host `listener_call` + event 五模式 + frozen ordinal/join/短路/聚合 + dispatch debt + late audit + 隔离回归/联合 closeout。 | G2 H2a PASS；G1 PASS；**P2 已获准的 listener writer 接缝**；P2 未获准则 blocked、不启动。 | H2b 独立验收 PASS；H2a + H2b 联合判定 PASS（A+）；Review PASS。**仅 H2a PASS → H2 INCOMPLETE。** |
| **G5 H4** | S3 process body：V25 one-shot process adapter、真实进程 harness、cancel/timeout/unknown/reconcile、零自动重试。 | G1 PASS；G2 H2a PASS；G3 PASS；H4 路径/process fixture 裁决。 | `test_cordis_harness_process.py` PASS；真实 V25 owner→process round trip；timeout/cancel/crash/unknown/reconcile；无事务内外部 IO；Review PASS；仍非 production activation。 |

### 7.2 每个 Goal 的 todos

> **列纪律：** `验证命令` 列全部为未来命令，均标注 `未运行`；`期望退出码` 全部为未来目标 `0`，不代表已通过。`精确写集` 只列该 todo 允许修改/新增的路径；`HM/HL` 为证据回写。G0/G1/G2 实施 todo 使用 `Orchestrate`，各 Goal 最后一个 todo 使用 `Review`；G3/G4/G5 同规则。

#### G0 — 前置（G8-S WP0 + WP1 migration 17 + H0 收口）

| todo-id | 目标 | 精确写集 | 验证命令（未运行） | 期望退出码 | 证据路径 | 停止条件 |
|---|---|---|---|---|---|---|
| **G0-01** | WP0 合同闭合：retention class 逐类映射、mixed-writer 锁图、validator/ACL 归属与 legacy 注入拒绝；G8-S 明确接受 HA 三张同步表。 | `docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`；`docs/reviews/v29-g8s-authority-addendum.md`（新）；`docs/reviews/v29-g8s-retention-addendum.md`（新）；`docs/reviews/v29-g8s-conformance-matrix.md`（新）；`docs/reviews/v29-g8s-deviation-ledger.md`（新）；`HM`；`HL`。 | 未运行：`git diff --check`；WP0 合同审计（G0-04 Review 复核）。 | 0 | HM STR-16/STR-28/GRD-08/GRD-11/BOUND-10；HL D-G5H-03/D-G5H-07；raw G0-01。 | retention class、mixed-writer 锁图、validator/ACL 任一未闭合；需改冻结 SQL/manifest；G8-S 未明确接受 HA 同步表 → `blocked`，不进入 WP1。 |
| **G0-02** | WP1 注册 migration 17（`0017_cordis_durable_run_streams`）+ `g8s` profile + unknown probe 18；两轮 clean scratch accept。 | `v29/cordis/schema_v3_streams.sql`（新）；`v29/cordis/migrations.py`；`v29/migrations.py`；`v29/tests/test_contracts.py`；`v29/tests/test_g3_registry_catalog.py`；`v29/tests/test_g5_registry.py`；`v29/tests/test_g5_executor_registry.py`；`v29/tests/test_stream_contract.py`（新）；WP1 专属 stream guard manifest（新，路径按 WP1 合同登记）；`docs/reviews/v29-g8s-conformance-matrix.md`；`docs/reviews/v29-g8s-deviation-ledger.md`；`HM`；`HL`。 | 未运行：`uv run --frozen python -m v29.migrations accept --profile g8s`；`uv run --frozen python v29/tests/test_stream_contract.py`；`uv run --frozen python v29/tests/test_contracts.py`；`uv run --frozen python v29/tests/test_g5_registry.py`；`uv run --frozen python v29/tests/test_g5_executor_registry.py`；`uv run --frozen python v29/tests/test_g3_registry_catalog.py`。 | 0 | HM MIG-02/MIG-03/MIG-10/MIG-13、STR-01–STR-15/STR-28/STR-34、GRD-01/GRD-02/GRD-09；HL D-G5H-07；raw G0-02。 | 17 不能独立安装；probe 未迁到 18；`g1..g5` 回归变红；冻结 step 7/9/13/14/15/16 的 SQL 或 manifest 被改；guard 未绑定全部 stream SQL 对象 → `blocked`，不得注册 18。 |
| **G0-03** | H0 HA/HM 同步：把 WP0/WP1 结果写回 HA、HM、HL；关闭 HA INCOMPLETE 项；在 HL 追加 `D-G5H-11`（H2 拆分）。 | `HA`；`HM`；`HL`。 | 未运行：`git diff --check`；G0-04 Review 复核 HA/HM/HL 一致性。 | 0 | HM MIG/STR/GRD/BOUND 对应行；HL D-G5H-03/D-G5H-07/D-G5H-11；raw G0-03。 | HA/HM/HL 与 HC 冲突；需改 HC 或 §13.4；retention/锁图/validator 仍未闭合；`D-G5H-11` 未追加 → `blocked`，不进入 G0-04。 |
| **G0-04** | Review G0：独立核对 WP0/WP1/H0 证据；确认 G0 PASS 后才允许 G1。 | `HM`；`HL`（只回写证据）。 | 未运行：`git diff --check`；`uv run --frozen python -m v29.migrations accept --profile g8s`；`uv run --frozen python v29/tests/test_stream_contract.py`；`Review` workflow。 | 0 | HM G0 全部行；HL D-G5H-11；raw G0-04。 | Review 有未闭合 blocker/major；证据不足；越界改动；把 Review PASS 当机器 gate PASS → G0 `INCOMPLETE`，不启动 G1。 |

#### G1 — H1（migration 18 + 事件化 attempt）

| todo-id | 目标 | 精确写集 | 验证命令（未运行） | 期望退出码 | 证据路径 | 停止条件 |
|---|---|---|---|---|---|---|
| **G1-01** | migration 18：`schema_v4_harness.sql` 的 `event_payload_valid` replacement + 窄 `harness_event_append`；专属 `harness_ddl_manifest.json`；Cordis registrar 与 guard 分派；18 缺 17 fail closed。catalog/profile/probe 切换留到 G1-02，避免中间态红灯。 | `v29/cordis/schema_v4_harness.sql`（新）；`v29/cordis/harness_ddl_manifest.json`（新）；`v29/cordis/migrations.py`；`v29/migrations.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python -m v29.migrations accept --profile g8s`；`uv run --frozen python v29/tests/test_contracts.py`；`uv run --frozen python v29/tests/test_g5_registry.py`。 | 0 | HM MIG-02/MIG-03/MIG-10、GRD-01/GRD-02/GRD-09；HL D-G5H-07；raw G1-01。 | replacement 放宽 legacy `advance`/legacy event kind；guard 落入 G2 non-function fallback；18 缺 17 不 fail closed；修改已发布 17 字节 → `blocked`。 |
| **G1-02** | 注册 `g5h` profile（精确 `1–5,7–18`）+ unknown probe 19；更新 registry/profile/probe 测试；17/18 串行。 | `v29/migrations.py`；`v29/cordis/migrations.py`；`v29/tests/test_contracts.py`；`v29/tests/test_g5_registry.py`；`v29/tests/test_g5_executor_registry.py`；`v29/tests/test_g3_registry_catalog.py`；`v29/tests/test_g5h_registry.py`（新）；`HM`；`HL`。 | 未运行：`uv run --frozen python -m v29.migrations accept --profile g5h`；`uv run --frozen python -m v29.migrations accept --profile g8s`；`uv run --frozen python v29/tests/test_g5h_registry.py`；`uv run --frozen python v29/tests/test_contracts.py`；`uv run --frozen python v29/tests/test_g5_registry.py`；`uv run --frozen python v29/tests/test_g5_executor_registry.py`；`uv run --frozen python v29/tests/test_g3_registry_catalog.py`。 | 0 | HM MIG-03/MIG-05/MIG-06/MIG-08/MIG-09；HL D-G5H-07；raw G1-02。 | profile 多装/少装；probe 19 不拒绝；17/18 并行改共享文件；G5/G8-S 历史 profile 边界变化 → `blocked`。 |
| **G1-03** | 新增 `harness_attempts.py`：受控 append、exact replay/conflict/stale、显式 fold、同授权唯一 prepared、崩溃恢复入口；只经窄 writer，不直接 DML。 | `v29/runtime/harness_attempts.py`（新）；`v29/tests/test_g5h_registry.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_g5h_registry.py`；`uv run --frozen python -m v29.migrations accept --profile g5h`。 | 0 | HM ATT-01–ATT-36、IDEM-01–IDEM-14、CR-01/CR-02、AUTH-09/AUTH-11；HL D-G5H-02；raw G1-03。 | 同授权并发出现两个 attempt；直接 INSERT/UPDATE events/effects/debt；exact replay 消耗 allocator；prepared 崩溃不形成 unknown+debt → `blocked`。 |
| **G1-04** | 状态迁移/崩溃测试：七事件连续 `entity_seq`、合法/非法迁移、四分支 fold、CR-01–14、replay/conflict/stale、sealed/late audit；证明 event/entry 原子与回滚。 | `v29/runtime/harness_attempts.py`；`v29/cordis/schema_v4_harness.sql`；`v29/cordis/harness_ddl_manifest.json`；`v29/tests/test_g5h_registry.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_g5h_registry.py`；`uv run --frozen python v29/tests/test_stream_contract.py`。 | 0 | HM ATT-10–ATT-22、IDEM-01–IDEM-13、CR-01–CR-14、GRD-06–GRD-14、STR-13/STR-15；HL D-G5H-02/D-G5H-03/D-G5H-07；raw G1-04。 | 任一 CR 窗口未覆盖；非 committed 消耗 allocator/推进 producer；legacy 注入被接受；event/entry 不能同事务回滚 → `blocked`。G8-S WP2/WP5 联合向量未交付时不得声称跨阶段 PASS。 |
| **G1-05** | Review G1：核对 18 guard、legacy validator、`g5h` profile/probe 19、attempt 状态机与崩溃证据；G1 PASS 后才允许 G2。 | `HM`；`HL`（只回写证据）。 | 未运行：`uv run --frozen python -m v29.migrations accept --profile g5h`；`uv run --frozen python v29/tests/test_g5h_registry.py`；`uv run --frozen python v29/tests/test_contracts.py`；`uv run --frozen python v29/tests/test_g5_registry.py`；`uv run --frozen python v29/tests/test_g5_executor_registry.py`；`uv run --frozen python v29/tests/test_g3_registry_catalog.py`；`Review` workflow。 | 0 | HM G1 全部行；HL D-G5H-02/D-G5H-03/D-G5H-07；raw G1-05。 | Review 有 blocker/major；证据不足；把 registry accept 当 Harness 已执行 → G1 `INCOMPLETE`，不启动 G2。 |

#### G2 — H2a（tool_call + HarnessGateway over G5 + 三语言）

| todo-id | 目标 | 精确写集 | 验证命令（未运行） | 期望退出码 | 证据路径 | 停止条件 |
|---|---|---|---|---|---|---|
| **G2-01** | `harness_protocol.py`：`v29-harness-envelope-v1` canonical CBOR codec、闭集 schema、错误闭集、digest；ENV-01–30 通用/tool 向量（不含 listener 成功路径）。 | `v29/runtime/harness_protocol.py`（新）；`v29/tests/test_cordis_harness.py`（新）；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_g5_executor_budget.py`。 | 0 | HM ENV-01–ENV-30、DIG-*、AUTH-12；HL D-G5H-11；raw G2-01。 | 接受未知字段/重复键/非最短编码/非 canonical key order/trailing bytes；资源检查晚于无界解析；ENV 映射错误 → `blocked`。 |
| **G2-02** | `harness_gateway.py`：既有 `ProviderGateway` 的 Host adapter；`send` → G5 `execute_step` → `ExecutionResult`；Host 联合验证 effect/run/pin/episode/artifact 与 claim token；无第二 authority。 | `v29/runtime/harness_gateway.py`（新）；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_g5_executor_trust_chain.py`；`uv run --frozen python v29/tests/test_g5_g3_g4_integration.py`；`uv run --frozen python v29/tests/test_agent_loop.py`；`uv run --frozen python v29/tests/test_settlement_projection.py`。 | 0 | HM G5-*、AUTH-03/AUTH-04/AUTH-06/AUTH-07/AUTH-08/AUTH-10、ENV-27/ENV-28/ENV-29；HL D-G5H-04/D-G5H-08/D-G5H-09；raw G2-02。 | 绕过 G5 admission/receipt；直接 DML；第二 authority；缺完整 claim token 仍结算；disposition→Cordis outcome 映射错误 → `blocked`。 |
| **G2-03** | C17、Rust、MoonBit 三语言：同一 Harness v1 request/业务向量产生相同规范化结果；两轮 clean build；MoonBit 条件（补丁固化、`cabi_post_step`、升级重验）保持。 | `v29/tests/test_cordis_harness.py`；获准的 representative guest fixture（路径以 H2 前置裁决为准；未获准不启动）；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_g5_executor_trust_chain.py`；`uv run --frozen python v29/tests/test_wasm_executor.py`；`bash v29/wasm/languages/moonbit/build.sh`。 | 0 | HM LANG-01–LANG-04、LANG-13/LANG-14、G5-15/G5-18；HL D-G5H-01/D-G5H-10；raw G2-03。 | 任一语言拒绝或结果不一致；MoonBit 条件未满足；用未获准 fixture 或 scratch 未跟踪工件；以 fresh-instance 替代同实例证明 → `blocked`。 |
| **G2-04** | `tool_call` 真实 G5 step receipt ↔ Harness attempt 唯一关联；`ExecutionResult` → Cordis outcome；无第二次 settlement、无自动重发 uncertain。 | `v29/runtime/harness_gateway.py`；`v29/runtime/harness_attempts.py`；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_settlement_projection.py`；`uv run --frozen python v29/tests/test_g5_executor_trust_chain.py`；`uv run --frozen python v29/tests/test_agent_loop.py`。 | 0 | HM G5-07/G5-08、AUTH-03/AUTH-10、G5-12、PROC-13；HL D-G5H-04/D-G5H-08；raw G2-04。 | receipt 不能归因到 attempt；重复 settlement；用 listener/tool 形状冒充对方；缺 token 仍写 → `blocked`。 |
| **G2-05** | tool 路径 replay/stale/unknown/rollback/崩溃窗口；**listener 误路由拒绝**：H2a 不得用 tool writer/fake gateway/直接 DML 承接 `listener_call`。 | `v29/runtime/harness_protocol.py`；`v29/runtime/harness_gateway.py`；`v29/runtime/harness_attempts.py`；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_wasm_executor.py`；`uv run --frozen python v29/tests/test_g5_executor_budget.py`；`uv run --frozen python v29/tests/test_g5_executor_trust_chain.py`；`uv run --frozen python v29/tests/test_g5_g3_g4_integration.py`；`uv run --frozen python v29/tests/test_agent_loop.py`；`uv run --frozen python v29/tests/test_settlement_projection.py`。 | 0 | HM IDEM-*、CR-03–CR-05、AUTH-05、G5-13、ENV-27/ENV-28、AUTH-12；HL D-G5H-11；raw G2-05。 | listener 误路由被接受；replay 消耗 allocator；stale 仍写；unknown 自动重试；rollback 留半份投影 → `blocked`。 |
| **G2-06** | Review H2a：只按 H2a 范围验收；H2a PASS + H2b 未启动/阻塞 → H2 `INCOMPLETE`；不得启动 G4/G5。 | `HM`；`HL`（只回写证据）。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_wasm_executor.py`；`uv run --frozen python v29/tests/test_g5_executor_budget.py`；`uv run --frozen python v29/tests/test_g5_executor_trust_chain.py`；`uv run --frozen python v29/tests/test_g5_g3_g4_integration.py`；`uv run --frozen python v29/tests/test_agent_loop.py`；`uv run --frozen python v29/tests/test_settlement_projection.py`；`Review` workflow。 | 0 | HM H2-EXIT-01–H2-EXIT-11、H2-EXIT-13、H2a 行；HL D-G5H-11；raw G2-06。 | Review 有 blocker/major；H2a 未 PASS；把 H2a PASS 宣传为完整 H2 PASS → `blocked`；不得启动 G4。 |

#### G3 — H3（episode CAS/inverse/teardown）

| todo-id | 目标 | 精确写集 | 验证命令（未运行） | 期望退出码 | 证据路径 | 停止条件 |
|---|---|---|---|---|---|---|
| **G3-01** | Episode snapshot 逻辑合同落地：首写、空 bytes、连续 revision、CAS conflict、并发单胜者、与 settlement/terminal 原子；先确认既有 episode 持久化承载，必要时 additive migration 单独获准。 | `v29/runtime/harness_attempts.py`；`v29/runtime/harness_protocol.py`；`v29/runtime/harness_gateway.py`；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_g5_g3_g4_integration.py`。 | 0 | HM CAS-01–CAS-05、CAS-09；HL D-G5H-05；raw G3-01。 | snapshot 无持久化承载/权限；CAS 与 settlement/terminal 非原子；revision 跳号/回退；用 latest 重试修复 CAS → `blocked`，不得回改 18。 |
| **G3-02** | observe 只读：读取授权上下文/snapshot/attempt/debt；不创建 claim、不推进业务状态、不返回 state/inverse_hint。 | `v29/runtime/harness_gateway.py`；`v29/runtime/harness_protocol.py`；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_g5_g3_g4_integration.py`。 | 0 | HM OBS-01–OBS-10；HL D-G5H-05；raw G3-02。 | observe 创建 claim/写业务状态/返回 state 或 inverse_hint；暴露通用 SQL query handle；触发 process/provider → `blocked`。 |
| **G3-03** | closed-op inverse：service/listener `delete_row`、child `dispose_child` + tombstone；seq DESC；冻结 pin/ownership；inverse 重放不重复 apply；非法 descriptor 拒绝。 | `v29/runtime/harness_gateway.py`；`v29/runtime/harness_protocol.py`；`v29/runtime/harness_attempts.py`；`v29/tests/test_cordis_harness_inverse.py`（新）；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness_inverse.py`；`uv run --frozen python v29/tests/test_cordis_inverse.py`；`uv run --frozen python v29/tests/test_cordis_harness.py`。 | 0 | HM INV-01–INV-19；HL D-G5H-05；raw G3-03。 | 接受 closed-op 之外的 descriptor；seq 非 DESC；latest 替换冻结 pin；child tombstone 未验证；重复 inverse 重复 apply → `blocked`。 |
| **G3-04** | teardown 沿冻结 pin；失败入 inverse/cleanup debt；unknown 后 late audit 不改 outcome；`accepted_unknown`/readiness/六阶段 barrier 保持。 | `v29/runtime/harness_gateway.py`；`v29/runtime/harness_attempts.py`；`v29/tests/test_cordis_harness_inverse.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness_inverse.py`；`uv run --frozen python v29/tests/test_terminal_barrier.py`；`uv run --frozen python v29/tests/test_cordis_debt.py`；`uv run --frozen python v29/tests/test_cordis_harness.py`。 | 0 | HM TD-01–TD-11、DEBT-*、BAR-*；HL D-G5H-05；raw G3-04。 | failed 伪装 applied；debt 未创建；barrier 六阶段变化；late audit 覆盖 unknown；`accepted_unknown` 变成 success → `blocked`。 |
| **G3-05** | Review H3：四 kind、CAS、observe、inverse/teardown/debt/barrier 证据；G3 PASS 后才允许 G5（G4 另受 P2 阻塞）。 | `HM`；`HL`（只回写证据）。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_cordis_harness_inverse.py`；`uv run --frozen python v29/tests/test_cordis_inverse.py`；`uv run --frozen python v29/tests/test_terminal_barrier.py`；`Review` workflow。 | 0 | HM H3-EXIT-01–H3-EXIT-15；HL D-G5H-05；raw G3-05。 | Review 有 blocker/major；H3 未 PASS；把 H3 局部证据当 H2/H4 证据 → `blocked`；不得启动 G5。 |

#### G4 — H2b（listener；前置阻塞）

> **前置阻塞：** G4 只有在 G2 H2a PASS 且 P2 已获准的 listener writer 接缝存在时才启动。P2 未获准/未实现时，G4-01 保持 `blocked`，G4-02–G4-05 不创建、不启动；不得用 tool writer、fake gateway、直接 DML 替代。

| todo-id | 目标 | 精确写集 | 验证命令（未运行） | 期望退出码 | 证据路径 | 停止条件 |
|---|---|---|---|---|---|---|
| **G4-01** | writer 接缝验证：核对 P2 批准记录、listener writer 的身份/ACL/事务组合/事件写入路径；确认 H2a PASS；登记 H2a/H2b 联合判定所需 HM 行。 | P2 批准的 listener writer 接缝（路径/接口以 P2 裁决为准；批准记录未给路径则停止）；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`git diff --check`；P2 批准记录核对。 | 0 | HM H2-EXIT-12、STR-*、AUTH-08/AUTH-09/AUTH-11、G5-15；HL D-G5H-11；raw G4-01。 | P2 未获准/未实现；H2a 未 PASS；用 tool writer/fake gateway/直接 DML 替代；批准记录无路径 → `blocked`，不启动 G4-02。 |
| **G4-02** | 三语言 listener dispatch：host `listener_call` 经 P2 接缝 dispatch；C17/Rust/MoonBit 同一 listener 向量；独立 listener result schema，不复用 tool/model settlement。 | `v29/runtime/harness_protocol.py`；`v29/runtime/harness_gateway.py`；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_wasm_executor.py`；`uv run --frozen python v29/tests/test_g5_executor_trust_chain.py`；`bash v29/wasm/languages/moonbit/build.sh`。 | 0 | HM LANG-01/LANG-03、G5-15、AUTH-08、H2-EXIT-12；HL D-G5H-11；raw G4-02。 | 复用 tool schema/tool writer；三语言结果不一致；listener result 非独立 schema；P2 接缝被绕过 → `blocked`。 |
| **G4-03** | event 五模式（Oracle A+ 冻结清单）+ frozen ordinal/join/短路/聚合；跨语言一致；不得删减/改名。 | `v29/runtime/harness_protocol.py`；`v29/runtime/harness_gateway.py`；`v29/runtime/harness_attempts.py`；`v29/tests/test_cordis_harness.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_wasm_executor.py`。 | 0 | HM H2-EXIT-12、H2b 新增行；HL D-G5H-11；raw G4-03。 | 五模式未按 A+ 冻结清单；ordinal/join/短路/聚合任一缺失；跨语言不一致 → `blocked`。 |
| **G4-04** | dispatch debt + late audit：listener dispatch unknown → `dispatch` debt；late audit 仅 events-only、不覆盖 unknown、不写 stream/producer、不创建第二结算；sealed audit 行为。 | `v29/runtime/harness_attempts.py`；`v29/runtime/harness_gateway.py`；`v29/tests/test_cordis_harness.py`；`v29/tests/test_cordis_harness_inverse.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_cordis_harness_inverse.py`；`uv run --frozen python v29/tests/test_cordis_debt.py`；`uv run --frozen python v29/tests/test_terminal_barrier.py`。 | 0 | HM DEBT-*、ATT-17/ATT-18、STR-21/STR-22/STR-24、CR-10、BAR-13；HL D-G5H-03/D-G5H-11；raw G4-04。 | listener unknown 未落 dispatch debt；late audit 覆盖 unknown；写 stream/推进 producer；第二结算；sealed audit 绕过 → `blocked`。 |
| **G4-05** | 隔离回归 + 联合 closeout：tool 路径不被 listener 改变；H2a + H2b 联合判定（A+）；两者都 PASS 才 H2 PASS。 | `HM`；`HL`（只回写证据）。 | 未运行：G2-06 所列 7 条 H2a 命令；`uv run --frozen python v29/tests/test_cordis_harness_inverse.py`；`uv run --frozen python v29/tests/test_cordis_debt.py`；`uv run --frozen python v29/tests/test_terminal_barrier.py`；`Review` workflow。 | 0 | HM H2-EXIT-01–H2-EXIT-13、H2b 新增行；HL D-G5H-11；raw G4-05。 | H2a 或 H2b 未 PASS；隔离回归变红；把 H2a PASS 单独宣传为 H2 PASS → H2 `INCOMPLETE`，不启动 G5。 |

#### G5 — H4（S3 process body）

| todo-id | 目标 | 精确写集 | 验证命令（未运行） | 期望退出码 | 证据路径 | 停止条件 |
|---|---|---|---|---|---|---|
| **G5-01** | `harness_process.py`：V25 one-shot process profile；不新增 V25 顶层字段；不把裸 CBOR 交给 process；无 DB 事务内外部 IO；S3 仅 H4 获准后启用。 | `v29/runtime/harness_process.py`（新）；`v29/runtime/harness_gateway.py`；`v29/runtime/harness_protocol.py`；`v29/tests/test_cordis_harness_process.py`（新）；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness_process.py`；`uv run --frozen python v29/tests/test_cordis_harness.py`。 | 0 | HM PROC-07/PROC-10/PROC-16、AUTH-08；HL 无新增（如有偏差再记）；raw G5-01。 | 新增 V25 顶层字段；裸 CBOR 交给 process；事务内外部 IO；S3 profile 未获准 → `blocked`。 |
| **G5-02** | 真实进程 harness：一个真实 process harness（Python 或 Node，按 H4 单一候选）经 V25 owner→process round trip；可信启动/身份/exact wire。 | `v29/runtime/harness_process.py`；`v29/tests/test_cordis_harness_process.py`；获准 process fixture（路径以 H4 裁决为准）；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness_process.py`；`uv run --frozen python v29/tests/test_agent_loop.py`。 | 0 | HM PROC-12；HL 无新增；raw G5-02。 | 无真实 V25 owner→process round trip；fake/fixture 替代真实进程；身份/exact wire 不可信 → `blocked`。 |
| **G5-03** | cancel/timeout/unknown：timeout/cancel/crash/unknown/reconcile/cleanup；零自动重试；不把 `send_uncertain` 当 failure 重发；无事务内外部 IO。 | `v29/runtime/harness_process.py`；`v29/runtime/harness_gateway.py`；`v29/tests/test_cordis_harness_process.py`；`HM`；`HL`。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness_process.py`；`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_cordis_debt.py`；`uv run --frozen python v29/tests/test_terminal_barrier.py`。 | 0 | HM PROC-08/PROC-11、CR-07、DEBT-09/DEBT-10、IDEM-10；HL 无新增；raw G5-03。 | 自动重试；unknown 未 reconcile；cleanup 失败未入债；外部 IO 持打开事务 → `blocked`。 |
| **G5-04** | Review H4：真实 process 闭环、S3 边界、零自动重试、无事务内外部 IO；G5 PASS 后才可声称 H4 完成（仍非 production activation）。 | `HM`；`HL`（只回写证据）。 | 未运行：`uv run --frozen python v29/tests/test_cordis_harness_process.py`；`uv run --frozen python v29/tests/test_cordis_harness.py`；`uv run --frozen python v29/tests/test_cordis_debt.py`；`uv run --frozen python v29/tests/test_terminal_barrier.py`；`Review` workflow。 | 0 | HM H4-EXIT-01–H4-EXIT-13；HL 无新增；raw G5-04。 | Review 有 blocker/major；H4 未 PASS；宣称 production activation/S3 已准入 → `blocked`。 |

### 7.3 跨 Goal 规则

1. **一个 todo = 一次 RepoPrompt workflow。** 实施 todo 使用 `Orchestrate`（G0/G1/G2 明确；G3/G4/G5 同规则）；每个 Goal 最后一个 todo 使用 `Review` 收口。不得把一个 todo 拆成多个 workflow，也不得把多个 todo 合并成一个。
2. **跨 Goal 依赖是人工顺序，LoopX 不建模。** 每个 Goal 的 `start-goal` 文本必须包含前置 Goal 已 PASS 的声明；前置未 PASS 不得启动。G4 还必须包含 P2 已获准的声明。
3. **串行写域。** `v29/migrations.py`、`v29/cordis/migrations.py`、`v29/tests/test_*registry*.py`（含 `test_g5_registry.py`、`test_g5_executor_registry.py`、`test_g3_registry_catalog.py`）、`v29/README.md` 在 G0 与 G1 之间不得并行；G0 WP1 与 G1 H1 必须串行，共享文件单写者。
4. **失败纪律。** 同一 todo 连续 2 次失败（workflow 失败或任一验证命令非 0）→ LoopX `blocked`；不重试第三次。保留两次失败证据，恢复需用户/owner 决定。
5. **H2a/H2b 联合判定（A+）。** 拆分交付，不拆分合同；独立验收，联合判定。H2b 启动前置为已获准的 listener writer 接缝（P2），不得用 tool writer/fake gateway/直接 DML 替代；H2a 不得被宣传为完整 H2 PASS。

| H2a | H2b | H2 总状态 | 可宣称 |
|---|---|---|---|
| PASS | 未启动/阻塞 | **INCOMPLETE** | 只能宣称 H2a PASS；不得宣称 H2 PASS。 |
| PASS | PASS | **PASS** | 可宣称 H2 PASS。 |
| 未 PASS | 任意 | **INCOMPLETE** | 不得宣称 H2 PASS。 |
| PASS | FAIL | 不得 PASS（INCOMPLETE/FAIL，按证据） | 不得宣称 H2 PASS。 |

### 7.4 LoopX 启动模板

**通用命令模板（每个 Goal 一条；`<...>` 必须替换为当次用户可见任务的完整原文）：**

```bash
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal \
  --guided --project . \
  --goal-text='<当次用户可见任务的完整原文；必须包含“前置 Gx 已 PASS”声明>' \
  --host-surface deepseek-harness-native \
  --thread-id "$DSH_SESSION_ID"
```

**每个 Goal 的启动命令（`--goal-text` 用当次完整原文替换；不得用本任务书替代）：**

```bash
# G0 前置
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal --guided --project . --goal-text='<G0 当次用户可见任务完整原文；含“前置：无（起点）。”>' --host-surface deepseek-harness-native --thread-id "$DSH_SESSION_ID"
# G1 H1
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal --guided --project . --goal-text='<G1 当次用户可见任务完整原文；含“前置：G0 已 PASS”声明>' --host-surface deepseek-harness-native --thread-id "$DSH_SESSION_ID"
# G2 H2a
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal --guided --project . --goal-text='<G2 当次用户可见任务完整原文；含“前置：G1 已 PASS”声明>' --host-surface deepseek-harness-native --thread-id "$DSH_SESSION_ID"
# G3 H3
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal --guided --project . --goal-text='<G3 当次用户可见任务完整原文；含“前置：G2 H2a 已 PASS”声明>' --host-surface deepseek-harness-native --thread-id "$DSH_SESSION_ID"
# G4 H2b
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal --guided --project . --goal-text='<G4 当次用户可见任务完整原文；含“前置：G2 H2a 已 PASS；P2 listener writer 接缝已获准”声明>' --host-surface deepseek-harness-native --thread-id "$DSH_SESSION_ID"
# G5 H4
/opt/homebrew/bin/python3 /Users/wxl/.agents/runtime/dsh-loopx-plugin/loopx_cli.py start-goal --guided --project . --goal-text='<G5 当次用户可见任务完整原文；含“前置：G1、G2 H2a、G3 已 PASS”声明>' --host-surface deepseek-harness-native --thread-id "$DSH_SESSION_ID"
```

**goal-text 纪律：** `goal-text` 必须是当次用户可见任务的完整原文，不要把本任务书整段粘贴或用摘要代替；前置 Goal PASS 声明由当次任务原文携带。若原文缺少前置声明，先让用户补全，不自行改写。需要单引号时按 POSIX 规则转义（`'"'"'`）。

| Goal | `goal-text` 中必须出现的前置声明（作为完整原文的一部分） |
|---|---|
| G0 前置 | `前置：无（起点）。` |
| G1 H1 | `前置：G0 已 PASS（证据：HM/HL 对应行与 Review 记录）。` |
| G2 H2a | `前置：G1 已 PASS（证据：HM/HL 对应行与 Review 记录）。` |
| G3 H3 | `前置：G2 H2a 已 PASS（证据：HM/HL 对应行与 Review 记录）。` |
| G4 H2b | `前置：G2 H2a 已 PASS；P2 listener writer 接缝已获准（证据：P2 批准记录与 HM/HL 对应行）。` |
| G5 H4 | `前置：G1、G2 H2a、G3 已 PASS（证据：HM/HL 对应行与 Review 记录）。` |

### 7.5 与 H0 文档的关系

- H0 的 HC、HA、HM、HL 是合同与追踪工件，**不是 LoopX Goal**；G0 负责 H0 收口，不另建 H0 Goal。
- 每个 todo 完成后，把机器证据摘要回写到 HM 对应行族（AUTH/ENV/DIG/ATT/IDEM/CR/MIG/GRD/STR/G5/LANG/CAS/OBS/INV/TD/DEBT/BAR/PROC/BOUND），如新增偏差则在 HL 追加；raw 证据保留在 `v29/.scratch/g5h/<todo-id>/`，不得覆盖既有证据。H0 文档状态（FROZEN/DOCUMENTED）和 Review PASS 不等于机器 gate PASS；HM 的 `PENDING` 只能由合格机器证据转为 `PASS`。
- H2a/H2b 拆分登记为 **`D-G5H-11`**，需在 G0-03 由 HL 追加（本任务不修改 HL）。建议条目内容：`H2 拆为 H2a/H2b；A+：拆分交付、不拆分合同、独立验收、联合判定；H2a PASS + H2b 未启动/阻塞 → H2 INCOMPLETE，两者 PASS → H2 PASS；H2b 前置为 P2 listener writer 接缝；H2a 不得宣传为完整 H2 PASS。`
- H0 计划 §6.2 H2 的退出条件按 H2a/H2b 拆分理解；H0 计划末尾指针指向本节。H0 计划不重写 HC/HA/HM/HL 合同正文。
- 不得把本任务书、H0 文档、Oracle 裁决或 Review PASS 当作任何 gate 已通过；所有验证命令仍为未运行。

## 8. 分阶段计划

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

**H2 拆分（Oracle A+；对应 H0 计划 §6.2 H2）：** H2 已拆为 **H2a**（`tool_call` + HarnessGateway over G5 + C17/Rust/MoonBit + ENV 通用/tool 向量 + listener 误路由拒绝）与 **H2b**（host `listener_call` + event 五模式 + frozen ordinal/join/短路/聚合 + dispatch debt + late audit）；拆分交付、不拆分合同，独立验收、联合判定；H2a PASS + H2b 未启动/阻塞 → H2 INCOMPLETE，两者 PASS → H2 PASS；H2b 启动前置为已获准的 listener writer 接缝（P2）；H2a 不得宣传为完整 H2 PASS。详见 §7。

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

## 9. 与 G6/G7 的关系

| 项 | 结论 |
|---|---|
| G6 正式 | 重裁：wasm 首批 C17/Rust/MoonBit（条件准入）；JS/TS 走 S3/deferred；G6 仍只做 zero-import core |
| G6 并行 | H1/H2 期间可并行做 G6 的 C17/Rust 正式化与 vectors 迁移 |
| G7 | 仍负责 capability/query/reentry；G5H 不碰 host import |
| WASI 0.3 async | 独立探索轨 |
| production activation | 独立；G5H 不改变 G5 的 production 状态 |

## 10. 需要用户拍板

| # | 决策 | 推荐 |
|---|---|---|
| D1 | G5H 用 events 承载关联（不建表） | **是**（唯一约束已够） |
| D2 | migration 18 = harness kind + 窄 append；probe 19 | **是** |
| D3 | inverse 首版 closed-op | **是** |
| D4 | JS/TS 首版 S3 process 或 deferred | process 或 deferred；不放宽 S1 限额 |
| D5 | MoonBit 处置 | **已执行：H5b GO，条件重新准入 S1**（见 H5b 报告） |
| D6 | S4 Erlang host 是否单独立项 | **是** |

## 11. 风险（按概率）

1. **MoonBit 社区 shim 补丁的长期维护**：allocator 与 post-return 需随 MoonBit/上游升级重验；
2. **事件唯一约束/事务边界不足**，重试产生重复 attempt 转换；
3. **G5H 与 G8-S 分开开发导致 producer/global_seq/seal 漂移**；
4. **崩溃或迟到结果**造成 receipt/event/stream 不一致；
5. **S3 异步恢复与 inverse 复杂度**挤占 S1 交付；
6. **migration 编号漂移**（17/18/19）。

## 12. 还需补充研究

| # | 问题 | 方法 | 失败改变什么 |
|---|---|---|---|
| R1 | MoonBit 补丁在上游升级后是否仍成立 | 每次升级重跑 M4b/M5/M7；跟踪 `mizchi/moon_component` | 失效则再移出 S1 |
| R2 | events 唯一约束/事务边界是否足够 | prepared/receipt/settle 三点故障注入 | 需要补最小 CAS 索引 |
| R3 | G8-S 投影重复/乱序/迟到 settle | 并发 append + seal 测试 | 需要单一 stream writer adapter |
| R4 | V25 process 取消/退出/结果未达 | 真实进程 smoke + 强停 | H4 缩减或 S3 不准入 |
| R5 | S2 隔离能力 | 资源耗尽/取消 | S2 不立项 |

## 13. 现在不能声称的事

- 不能声称 G5H 是 gate PASS；
- 不能声称 MoonBit 已达 Rust 同级成熟度；H5 为 NO-GO，H5b 为条件 GO；
- 不能声称多语言 harness 已实现或等价；
- 不能声称 G6/G7 完成；
- 不能声称 production activation 已启用；
- 不能声称 WASI 0.3 async 可用；
- 不能声称 G5 receipt 能证明幂等或结算。

## 14. 引用

- 调查：`docs/reviews/v29-cordis-harness-research/t1–t6`、`summary.md`
- G5：`docs/reviews/v29-g5-conformance-matrix.md`、`v29-g5-deviation-ledger.md`
- G6 preflight：`docs/reviews/v29-g6-preflight-summary.md`
- H5 MoonBit：`docs/plans/v29-h5-moonbit-plan-2026-12-26.md`、`docs/reviews/v29-h5-moonbit-report.md`
- H5b MoonBit：`docs/plans/v29-h5b-moonbit-plan-2026-12-27.md`、`docs/reviews/v29-h5b-moonbit-report.md`
- G8-S：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md`
- Hatchet：`docs/plans/v29-hatchet-streaming-research-2026-12-26.md`
- 设计：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`v29-exec-seam-v1.md`
- Oracle：`new-chat-EBF711`、`new-chat-oracle-2-531064`
