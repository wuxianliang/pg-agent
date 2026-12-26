# V29 Cordis Harness 研究报告汇总（2026-12-26）

**性质：** 只读研究汇总。不是 gate PASS，不是实施计划（实施计划见 `docs/plans/v29-cordis-harness-plan-2026-12-26.md`），不创建 owner signoff。  
**基线：** `d8348ead`。  
**输入：** T1–T5 只读调查（`v29/.scratch/harness-research/` 证据；本目录下的笔记）；G6 preflight（未跟踪研究输入）；RepoPrompt Oracle 双 lane 裁决。

## 1. 结论

**多语言 Cordis harness 可以建立在现有合同之上，不需要新执行内核。** 但“语言中立的插件合同（invoke/query + closed types）”不足以成为 harness：缺的是 **Cordis 语义映射**，不是 WIT 本身。

需要补的最小集：

1. **host 适配层**：`HarnessGateway` 实现 `ProviderGateway`，把 `tool_call`/`listener_call` 路由到 G5（wasm）或 V25（process）。
2. **harness envelope**：闭合、版本化 CBOR，kind ∈ `dispatch | inverse | teardown | observe`。
3. **关联日志**：G5 丢弃 association ID，Host 必须持久化 effect↔attempt↔step 映射。
4. **episode 状态**：guest 无状态，状态由 Cordis 持有，`revision` CAS 写回。
5. **closed-op inverse**：首版只支持可从已存上下文恢复的白名单 op；teardown 走 closing 路径。

## 2. 五组证据的要点

### T1 — Cordis 语义面

- 设计已冻结 plugin manifest（body 仅 `wasm_component`/`process_invoke`）、Install/Fiber/Episode/Contribution 生命周期、pin/coeffect、inverse/compensation、event 五模式、run/DriverPort、debt ledger：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:187-351`。
- harness 作为参与者的最小语义：H-01 认证身份与幂等 … H-14 权威写者分离（详见 `t1-cordis-semantics.md` §3）。
- **已知差异**：设计要求版本化、带原 effect 身份与 observation-domain 约束的 inverse descriptor；当前 G2 append 只校验窄 `{op}`：`v29/cordis/schema_v2.sql:3344-3386`。

### T2 — 现有 dispatch / seam

- 两段权威链：V25 `intent→boundary→execute→evidence→settle`；Cordis 经 settlement projection 写 effect/debt/successor。
- **G4 已有可复用接入点**：`ProviderGateway`（含 `wasm`/`process` capabilities）、`GatewayDispatch`、`ExecutionResult`（V25 四标签）：`v29/runtime/gateway.py:44-89`。
- `RuntimeWorker` 负责 claim/send/settle：`v29/runtime/worker.py:158-215`。
- 生产 V25 执行段已有严格单次动作链，但**没有**「G4 任意 dispatch → NativeOwnerExecute」的生产 composition root。

### T3 — G5 执行面约束

- zero-import、同步单 `step(bytes)->bytes`、fresh Store/Instance、无 host import/async/状态、depth=1、component ≤64 KiB、memory ≤16 MiB、input/output ≤1 MiB。
- `step_receipts` 是事务内执行证据，不是幂等结算。
- **关键缺口**：envelope 的 `effect_id/run_id/external_execution_id` 只被 host 校验，随后在 `Prepared` 中丢弃，不传 guest、不进 receipt：`v29/wasm/pgagent_wasm/src/trust_chain.rs:67-86,224-232`。
- 公开 `execute_step` 把 trust-chain 拒绝掩盖为 `executor_unwired`。

### T4 — 写边界与 migration

- catalog max=16、next-free=17、unknown probe 也是 17；注册 17 必须把 probe 移到 18：`v29/migrations.py:182-186`、`v29/tests/test_g5_registry.py:72-76`。
- §13.4 G7 行只列 README，不足以合法改 G5 native：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1015,1115`。
- 带 function 的新 SQL step 需要自己的 guard manifest；表-only 的 additive step 可走非 function 路径。

### T5 — 社区形态

- calcit（仅方法参考，用户已决定不纳入交付）：单 typed core → Native/JS/WASI；闭合类型边界；effect 标注；realtime world 形态；最小 component 10,144 B、zero-import、两轮一致；未验 Wasmtime 44。
- MoonBit：Wasm/Wasm GC/JS/C 后端；Wasm 后端线性内存 + 引用计数；`#export_name` 可导出；Component Model/canonical ABI 无现行文档，需 preflight。
- erlang_wasm：Erlang/OTP 实现的 Wasm host（WASI 0.3 + async ABI + worker/actor），**不是** Erlang→Wasm 编译器。
- rattle-wasm：component-async-v1 实验 profile，Wasmtime 51；`go: false`。

## 3. A/B/C/D 映射（裁决后）

| 组 | 现有合同覆盖 | 缺失 |
|---|---|---|
| **A 调度与结算** | `ProviderGateway`、`RuntimeWorker`、V25 seam、Cordis effect settle | HarnessGateway、composition root、关联日志、崩溃恢复 |
| **B 反演与补偿** | Contribution.inverse 设计、V25 debt、Cordis debt ledger | closed-op inverse 执行路径、失败转 debt |
| **C 生命周期与状态** | Fiber/Episode/Contribution 生命周期、pin/coeffect | episode 快照 CAS、teardown 调用路径 |
| **D 能力与安全** | G7 草案（capability/query） | 首版不开放；G5H 只做最小准入校验 |

裁决顺序：**D₀ → A → C → B，最后复验 D。**

## 4. Oracle 裁决要点（双 lane 一致）

- H 成立，`ProviderGateway` 是正确外接缝；HarnessGateway 是适配器，不是第二权威。
- 单 `step` + 内部 CBOR kind 可接受；异步/流式才需要新 world。
- guest 无状态、episode 持有状态、`revision` CAS 一致。
- Host 必须维护 effect↔step 关联；prepared 后崩溃 → unknown/debt，不盲重试。
- `{op}` 可显式收窄为 closed-op；否则 descriptor 扩展是前置。
- G6 语言集应重裁：C17/Rust 首批；JS/TS 走 process 或 deferred；不放宽 G5 限额。
- WASI 0.3 async 独立探索；Calcit 不纳入；MoonBit 作为与 Rust 同级的 S1 目标，但准入待 preflight。
- 关联用 `v29_cordis.events`（`UNIQUE(entity_type, entity_id, entity_seq)`），不建平行关联表；仍需 migration 18 注册 harness kind 与窄 append 函数。

## 5. 未决与下一步

完整开发计划、阶段、写域与退出条件见 `docs/plans/v29-cordis-harness-plan-2026-12-26.md`。  
待用户拍板：migration 18/19 的分配、association 事件化、inverse 收窄、JS/TS 路线、MoonBit 准入、S4 host 立项、WASI 0.3 async 立项。
