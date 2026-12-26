# T5 — 外部 harness 候选形态参考

> 全部社区/外部观察均为 **external**，访问日期 **2026-12-26**。本文件是形态目录，不是 V29 合同、设计批准、GO/NO-GO 或验收证据。

## 0. 与 V29 合同的隔离

- **scope（非 external claim）**：共享计划只要求 T5 归纳 lifecycle / envelope / capability / composition 候选形态，并明确“仅为参考而非 V29 合同”，见 `v29/.scratch/harness-research/plan.md:40-43`。
- **scope（非 external claim）**：**本文件建立的 V29 合同事实为零。** 下文“候选”表示可带入后续独立内部设计评审的外部模式，不表示字段、状态、权限、顺序、补偿或持久化语义已被 V29 采用。
- **scope（非 external claim）**：详细原始观察与版本限定见 `v29/.scratch/harness-research/t5/evidence.md`；下文保留直接来源，避免把二手归纳当成规范。

## 1. Lifecycle 候选形态

| 标记 | 外部候选形态（不是 V29 合同） | 直接依据 | 不得推出 |
|---|---|---|---|
| **external · L1** | **显式状态机 hooks**：以 `init-state` / connect / message / disconnect / `export-snapshot` 划分初始化、会话输入、业务消息、清理和持久化；每次同步调用返回 `result`。 | [Calcit realtime](https://github.com/calcit-lang/calcit/blob/main/docs/installation/wasi-realtime.md)（访问 2026-12-26；证据 E-CAL-01/03） | 五个 hook 本身不提供 exactly-once、完整 reconnect/replay、状态迁移或热更新协议。 |
| **external · L2** | **串行 actor**：一个 instance 跨消息保存状态，每个 actor 同时只进一个 `handle`； bounded mailbox 与 supervision 管理生命周期。 | [erlang_wasm actors](https://github.com/benoitc/erlang_wasm/blob/main/docs/actors.md)（访问 2026-12-26；E-ERL-01/02/03） | supervision restart 会用新 instance 从头开始；不等于 durable state、全局顺序或处理成功确认。 |
| **external · L3** | **请求 worker + fresh/reuse 双态**：`fresh` 每请求重建 guest 状态，`reuse` 为性能保留状态；deadline 可 kill worker 终止实际工作。 | [erlang_wasm worker](https://github.com/benoitc/erlang_wasm/blob/main/docs/worker.md)（访问 2026-12-26；E-ERL-04/05） | 两种隔离模式不可混写为同一状态语义；fuel 不能替代 wall-clock deadline。 |
| **external · L4** | **task ledger + generation ticket**：task 持有 continuation、operation、waitable、endpoint/resource 与 backpressure obligation；以 non-wrapping generation 和 owner/liveness 检查拒绝 stale/duplicate 操作。 | `/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:106-147`，`/Users/wxl/Projects/rattle-wasm/src/canonical/async_runtime.rs:8-12`（访问 2026-12-26；E-RAT-02） | opaque ticket 不是持久业务 ID，也不自动提供 durable recovery。 |
| **external · L5** | **三类终止分轨**：cooperative cancel（request/event/cleanup/ack）、peer/future drop、hard teardown 分开；正常完成与 cooperative cleanup 各执行一次，hard teardown 不伪造 guest cleanup。 | `/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:187-210`（访问 2026-12-26；E-RAT-04） | peer drop 不等于 guest 已取消；Store teardown 不等于 guest destructor 已运行。 |
| **external · L6** | **snapshot 只保存 guest-visible state**：capture 必须在 call 外；restore 固定 module identity、重建 host imports/capabilities，不恢复 call stack 或 host descriptors。 | [erlang_wasm snapshots](https://github.com/benoitc/erlang_wasm/blob/main/docs/snapshots.md)、[design notes](https://github.com/benoitc/erlang_wasm/blob/main/docs/design-notes.md)（均访问 2026-12-26；E-ERL-08） | snapshot 不是完整 host/checkpoint determinism，也不是可信来源认证；writer 可影响恢复后的初始状态。 |

## 2. Envelope 候选形态

| 标记 | 外部候选形态（不是 V29 合同） | 直接依据 | 不得推出 |
|---|---|---|---|
| **external · E1** | **请求参数与结果事件分离**：Calcit 将 `(sid, payload, op-id, now-ms)` 作为消息输入，将 `frames + dirty + reel-length` 作为 `StepResult`，并以 typed error 表达 wire/snapshot/unknown-op。 | [Calcit realtime](https://github.com/calcit-lang/calcit/blob/main/docs/installation/wasi-realtime.md)（访问 2026-12-26；E-CAL-02） | `op-id` 的 dedup/order/retry/ack 未定义；不能自行补成 idempotency 合同。 |
| **external · E2** | **plain-value actor message + 明确 admission result**：消息类型由 WIT 描述，`post` 返回 `ok/full/closed`；`ok` 只代表入队，处理确认需另一个 guest reply。 | [erlang_wasm actors](https://github.com/benoitc/erlang_wasm/blob/main/docs/actors.md)（访问 2026-12-26；E-ERL-01/02） | queued ≠ handled；`full` 不是已接受，`closed` 也不能告诉调用者此前 queued 消息是否执行。 |
| **external · E3** | **stream + terminal future**：数据流与最终 `result` 分开；消费者可提前 drop stream，terminal future 仍表达结束/错误。endpoint 是 typed value，不是任意 host pointer。 | [Component Model Native Async](https://component-model.bytecodealliance.org/design/async.html)（访问 2026-12-26；E-WASI-01）；`/Users/wxl/Projects/rattle-wasi03/references/WASI/proposals/cli/wit/stdio.wit:14-48` | stream/future 类型不自动规定全局顺序、并发读确定性、业务幂等或 exactly-once。 |
| **external · E4** | **单次消费与 partial commit**：typed endpoint ticket 绑定 kind/direction/owner/generation；partial transfer 只提交接受前缀，resume 不重放已提交前缀，peer drop 显式为 `Dropped`。 | `/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:149-185`（访问 2026-12-26；E-RAT-03） | 这是 Rattle DP4 的受限 payload/ownership 形态，不是所有 runtime 或所有递归/动态类型的通用保证。 |
| **external · E5** | **closed cross-boundary values**：跨边界优先封闭 struct/enum/list/buffer/定宽数值；actor 拒绝 resource/future/stream 混入普通消息，Rattle DP4 也限制动态、递归和嵌套 endpoint payload。 | [Calcit JS/WASI](https://github.com/calcit-lang/calcit/blob/main/docs/targets-js-wasi.md)（访问 2026-12-26；E-CAL-06）；[erlang_wasm actors](https://github.com/benoitc/erlang_wasm/blob/main/docs/actors.md)；`/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:178-185`（后两者访问 2026-12-26） | “closed values”不意味着所有异步 endpoint 都必须禁掉；它要求按通道明确区分普通消息、resource ownership 与 async endpoint。 |

## 3. Capability 候选形态

| 标记 | 外部候选形态（不是 V29 合同） | 直接依据 | 不得推出 |
|---|---|---|---|
| **external · C1** | **world/imports 即能力面**：默认无 ambient authority，host 只实例化显式授予的 imports；0.3 的 world-level grant 仍由 host 在边界决定。 | [WASI security](https://wasi.dev/security)、[WASI 0.3](https://wasi.dev/releases/wasi-p3)（均访问 2026-12-26；E-WASI-03）；`/Users/wxl/Projects/rattle-wasi03/references/WASI/proposals/cli/wit/imports.wit:1-30` | WIT 声明列出能力不等于 host 已授予，也不等于 host import 自身安全。 |
| **external · C2** | **纯 guest / effectful host 分区**：Calcit realtime guest 只做计算和受控状态，network/health/disk snapshot 留在 host；Rattle manifest 只绑定封闭 helper roles，不开放 raw canonical handles/callback pointers。 | [Calcit realtime](https://github.com/calcit-lang/calcit/blob/main/docs/installation/wasi-realtime.md)（访问 2026-12-26；E-CAL-03）；`/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:84-104` | host 执行 effect 并不自动生成业务 receipt、补偿或恢复语义；这些不在外部来源中定义。 |
| **external · C3** | **预算必须分层**：fuel 管指令、deadline 管 wall-clock，另设 memory/host-call/output/staging/queue 等限制；Rattle 再把 per-task cap 与 Store-level limit 组合。 | [erlang_wasm security](https://github.com/benoitc/erlang_wasm/blob/main/docs/security.md)、[worker](https://github.com/benoitc/erlang_wasm/blob/main/docs/worker.md)（访问 2026-12-26；E-ERL-04/06）；`/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:133-147`、`:212-225` | 单一 fuel 或 timeout 不能覆盖阻塞 host call、mailbox、endpoint、host allocation 等所有资源。 |
| **external · C4** | **process isolation 与 security isolation 分开**：Erlang process 可承载 failure/lifetime 和 killable deadline，但同 node 仍共享 memory/schedulers/page budget；互不信任 tenant 需要更强隔离。 | [erlang_wasm security](https://github.com/benoitc/erlang_wasm/blob/main/docs/security.md)（访问 2026-12-26；E-ERL-06） | “每 actor 一个 process”不等于完整安全沙箱，也不限制受信 host imports 的副作用。 |
| **external · C5** | **restore 重新授权**：snapshot compatibility key 绑定 module/ABI/import/capability 配置，restore 使用 fresh imports；descriptor/socket/clock/random 不从旧 host 隐式继承。 | [erlang_wasm snapshots](https://github.com/benoitc/erlang_wasm/blob/main/docs/snapshots.md)（访问 2026-12-26；E-ERL-08） | snapshot 文件验证不等于作者认证，旧 capability 也不应因 snapshot 自动复活。 |
| **external · C6** | **runtime feature 需按子能力核验**：Wasmtime 51 默认启用基本 component-model-async/concurrency，但 more-async-builtins、stackful、threading 标为 very incomplete；release 还修复 fiber bound、cancel/drop、borrow 与 host stream/future 管理问题。 | `/Users/wxl/Projects/rattle-wasi03/references/wasmtime-v51.0.0/crates/wasmtime/src/config.rs:1321-1373`、`:3495-3529`；[Wasmtime v51.0.0 release](https://github.com/bytecodealliance/wasmtime/releases/tag/v51.0.0)（均访问 2026-12-26；E-W51-01/02） | “支持 async”不能扩展为全部扩展 builtins、stack switching、threads 或无界 host 资源都得到支持。 |

## 4. Composition 候选形态

| 标记 | 外部候选形态（不是 V29 合同） | 直接依据 | 不得推出 |
|---|---|---|---|
| **external · P1** | **runtime-owned wakeup propagation**：`async func` / stream / future 让 scheduling 和 wakeup 穿过任意中间 component，消除中间层仅用于转发 readiness 的 event loop。 | [Component Model Native Async](https://component-model.bytecodealliance.org/design/async.html)（访问 2026-12-26；E-WASI-02） | 类型可穿过不等于业务 outcome、cleanup、ordering 或安全策略自动穿过。 |
| **external · P2** | **多层 typed composition + 负控制**：Rattle 用 Outer/Middle/Leaf 和 Rattle/Rust 排列检查 suspension、EOF、全链 cancel cleanup、provider canary、missing/wrong provider 与 artifact hashes。 | `/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:253-272`（访问 2026-12-26；E-RAT-06） | 这是特定 DP4 matrix 的经验证据，不是一般 Component Model 正确性定理。 |
| **external · P3** | **world 不配对时加 thin adapter**：Calcit 顶层 bare world 与 host 的 nested interface world 不一致时，显式 rename/adapter，而不是假定 ABI 名称可自动匹配。 | [Calcit realtime](https://github.com/calcit-lang/calcit/blob/main/docs/installation/wasi-realtime.md)（访问 2026-12-26；E-CAL-04） | adapter 必须保持类型与生命周期语义；仅改名不证明语义等价。 |
| **external · P4** | **静态依赖与 hash binding**：Calcit 文档把 WIT import、`caps`、带 SHA-256 的组件依赖和 `wasm-compose` 连成静态组合路径。 | [Calcit JS/WASI](https://github.com/calcit-lang/calcit/blob/main/docs/targets-js-wasi.md)（访问 2026-12-26；E-CAL-06） | artifact hash 固定身份，不单独证明运行时兼容、能力最小化或业务结算正确。 |
| **external · P5** | **组合支持必须带失败面**：`erlang_wasm` 自身报告 nested linking、re-export 与 async reference tests 的缺口，故参考其 actor/worker 形态时不能顺带接受一个“任意嵌套组合均已解决”的前提。 | [erlang_wasm features](https://github.com/benoitc/erlang_wasm/blob/main/docs/features.md)、[conformance](https://github.com/benoitc/erlang_wasm/blob/main/test/audit/CONFORMANCE.md)（均访问 2026-12-26；E-ERL-10） | 单个 runtime/feature 声明不可替代目标场景的负控制和端到端证据。 |

## 5. 四组可比较的组合参考（仍非 V29 提案）

- **external · R1（state-machine 型）**：Calcit 形态是“五个 lifecycle hooks + typed `StepResult`/frames + 纯 guest 状态 + host-managed network/snapshot”。适合用来比较显式同步步骤边界；其 `op-id`、重放、diff/patch、hot-swap 细节仍为空。来源：[Calcit realtime](https://github.com/calcit-lang/calcit/blob/main/docs/installation/wasi-realtime.md)、[README](https://github.com/calcit-lang/calcit/blob/main/README.md)（均访问 2026-12-26）。
- **external · R2（actor/worker 型）**：`erlang_wasm` 形态是“plain-value typed message + per-actor serial handler + bounded mailbox + supervisor”，或“one-request-at-a-time worker + fresh/reuse + killable deadline”。它清楚地区分 queued 与 handled、restart 与 state recovery，但不提供通用 durable/exactly-once 语义。来源：[actors](https://github.com/benoitc/erlang_wasm/blob/main/docs/actors.md)、[worker](https://github.com/benoitc/erlang_wasm/blob/main/docs/worker.md)（均访问 2026-12-26）。
- **external · R3（canonical async task 型）**：Rattle/WASI 形态是“task ledger + typed operation/endpoint ticket + stream/terminal-future + cooperative/hard cancel 分轨 + per-task/Store limits + runtime wakeup”。它比单 invoke/query 多出明确 suspension、ownership、partial commit 和 cleanup 维度，但 Rattle DP4 当前仍为 experimental candidate 且 `go:false`。来源：`/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md:106-225`、`:323-377`；[Component Model Native Async](https://component-model.bytecodealliance.org/design/async.html)（均访问 2026-12-26）。
- **external · R4（capability/composition 型）**：WASI/Calcit 形态是“WIT world 静态能力面 + host 显式 grants + typed static composition + 必要 adapter”；snapshot 参考则要求 restore 时 fresh imports/capabilities。它们不构成业务权威、结算或补偿合同。来源：[WASI security](https://wasi.dev/security)、[Calcit JS/WASI](https://github.com/calcit-lang/calcit/blob/main/docs/targets-js-wasi.md)、[erlang_wasm snapshots](https://github.com/benoitc/erlang_wasm/blob/main/docs/snapshots.md)（均访问 2026-12-26）。

## 6. 后续内部设计必须单独回答的问题（不是外部事实）

1. **scope**：选择 state-machine、actor、worker、canonical task 中哪一种或哪几种组合，不能仅由“都用 Wasm”决定。
2. **scope**：消息 accepted、started、completed、cancelled、drop、unknown、retry 是否同义，外部参考明确表明它们并不同义。
3. **scope**：同步 step、stream data、terminal outcome、host cleanup 和 persisted snapshot 各由谁拥有、何时结算，需独立定义。
4. **scope**：fresh/reuse、restart/restore、old/new capability、stale generation 的语义需独立定义，不能从 supervisor 或 snapshot 名称推断。
5. **scope**：所有外部 candidate 要成为 V29 合同事实，必须另经 V29 内部设计、精确行号规范和适用机器 gate；本文件不做此提升。

## 7. Done-when 对照

- lifecycle：L1–L6；envelope：E1–E5；capability：C1–C6；composition：P1–P5。
- 每条外部观察均标 **external** 并附本地 `path:line` 或公开 URL 与访问日期；原始证据另见 T5 `evidence.md`。
- 已明确区分外部参考与 V29 合同事实；本文件不作 GO/NO-GO，不宣称任何候选已被采用。
