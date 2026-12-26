# V29 Cordis 多语言插件：WASI 0.3 异步 harness 可行性研究

**日期：** 2026-12-26

**基线：** `pg-agent` HEAD `2e1b2da1`；本地参考 `rattle-wasm` HEAD `5c509ea5`、`rattle-wasi03` 工作区。

**性质：** **独立研究方向 / 预调查，不是 G6 或 G7 的实施计划，不是 gate，不改变当前 V29 合同。**

## 0. 结论摘要

**多语言插件基于 WASI 0.3 形成统一异步 harness，在技术上存在可行路径，但当前不能作为 V29 G6 的简单“加语言”直接落地。**

更准确地说，这是三件不同的事：

1. **WASI 0.3 本身已经存在并支持原生 async。** WASI v0.3.0 于 2026-06-11 发布，v0.3.3 于 2026-12-08 发布；0.3.3 还引入协作式线程 built-ins。WASI 0.3 在 WASI 0.2 之上增加 `async func`、`stream<T>`、`future<T>`，并改变 WASI I/O 形状。
2. **社区项目已有 async component 的证据，但没有一个现成的“五语言安全异步插件 harness”。** `rattle-wasm` 的 `component-async-v1` 是目前最完整的本机参考，但它仍是实验 profile，gate 状态为 `matrix-green-awaiting-review4`、`go: false`；它也不是通用多语言 harness。
3. **V29 当前的 G5/G6/G7 合同与这个目标不兼容。** G5 是 zero-import、WASI off、同步 `step`、Wasmtime 44.0.0、64 KiB component / 16 MiB memory / depth 1；G6 只做 C17 + Rust + JS/TS 的 zero-import core；G7 的 host world 是同步 `invoke`/`query`，host import 尚未开放。WASI 0.3 异步插件通信需要新的 host world、capability/authority 模型、Wasmtime 51、component-model-async、新的 admission profile 和新的限额。

**对“最终效果”的判断：** 如果按当前社区工具链直接推进，最现实的结果不是“五个语言完全对等”，而是：

- **Rust**：最可能成为首批真正的 WASI 0.3 async guest；
- **Rattle（经 rattle-wasm）**：可做实验性 async 候选/参考，但需要 DP4 Review4 和后续设计 review 才能谈生产；
- **JS/TS**：jco 运行时侧对 WASI 0.3 较成熟，但 ComponentizeJS 的 async **import** 支持仍有限，且运行时体积大；
- **Python**：`componentize-py` 存在，但公开资料仍以 WASI 0.2 为主，WASI 0.3/async 尚未证明；
- **Erlang**：未找到 OTP 官方 wasm32-wasi/WASI 0.3 目标；社区有 BEAM-on-WASI 的 Kettlecorn，但它是实验性 BEAM 沙箱，不是 WASI 0.3 component async 插件工具链。

因此建议把它登记为**独立研究轨道**，先做工具链矩阵和两个语言的异步最小证明，不要现在修改 G6/G7 的正式范围。

## 1. 为什么这不是一个普通的 G6 语言扩展

当前 V29 的约束（已实现/已冻结）：

| 项目 | 当前 V29 状态 | 与 WASI 0.3 多语言 harness 的关系 |
|---|---|---|
| G5 executor | `pgagent_wasm.execute_step(bytea)`；zero-import core `pgagent:fiber-core@1.0.0#fiber`；WASI off；单同步 `step` | 不能承载 host imports、async imports、streams/futures 或多插件通信 |
| Wasmtime | G5 固定 `44.0.0`，`runtime + cranelift + component-model`，没有 `component-model-async`/`wasmtime-wasi` | rattle-wasm async 使用 Wasmtime `51.0.0/51.0.2` + `component-model-async` + `wasmtime-wasi p3`；升级会改变 engine fingerprint、resolver pin 和 step 证据 |
| G5 限额 | component ≤ 65,536 bytes；memory ≤ 16 MiB；table ≤ 1024；depth = 1；input/output ≤ 1 MiB | JS 引擎约 8 MB；Python/Erlang runtime 更大；depth 1 也不能支持 reentry |
| G6 范围 | 最小集 C17 + Rust + JS/TS；只做 zero-import core；JS/TS 必须非 LLVM 前端 | Python、Erlang、rattle-wasm、WASI 0.3 async 都不在当前 G6 合同里 |
| G7 范围 | host world `pgagent:fiber-host@1.1.0` 的同步 `invoke`/`query`；host import 关闭；reentry/PG error firewall 是 G7 风险 | 插件异步通信需要新的 async host world、capability handle、预注册 query、预算/撤销/快照和 reentry 语义 |
| 安全模型 | G7 的 capability/RLS/预算/撤销/身份授权尚未实现；G5 的 association gate 只证明只读关联，不是 capability authority | WASI 0.3 的 async 机制本身不是安全边界；“安全插件交流”必须由 V29 G7+ authority 层提供 |

关键结论：

- **G6 不应直接接收这套 harness。** G6 仍应是 zero-import core 的语言矩阵；WASI 0.3 async 插件通信属于 G7+ 或新的独立 gate。
- **不能只把 G5 的 Wasmtime 44 换成 51。** 这会改变 G5 engine fingerprint、resolver pin、step 14/15/16 证据和现有 gate；需要新版本、新 migration 和完整重验。
- **不能把 WASI 0.3 当作“安全”本身。** `async func`、`stream<T>`、`future<T>`、task/waitable 解决的是调度和通信形状；capability、RLS、预算、撤销、G3/G4 身份绑定仍必须由 V29 的 host authority 提供。

## 2. 社区项目现状

### 2.1 WASI 0.3 / Component Model async

- [WASI releases](https://github.com/WebAssembly/WASI/releases)：v0.3.0 于 2026-06-11 发布；[v0.3.3](https://github.com/WebAssembly/WASI/releases/tag/v0.3.3) 于 2026-12-08 发布。
- WASI 0.3 的关键变化：`async func`、`stream<T>`、`future<T>`；`wasi:io` 的 stream/pollable 资源模型被 stream/future 取代；read/write 与 task/waitable 调度成为一等公民。
- v0.3.3 增加协作式线程 built-ins，要求运行时和工具链支持对应 built-ins。它不代表所有运行时都已启用 threads/shared memory/stack switching。

### 2.2 rattle-wasm / rattle-wasi03

本地 [rattle-wasm](file:///Users/wxl/Projects/rattle-wasm) 是 **Rattle 语言的 WebAssembly 后端**，不是独立语言。其 [component-async-v1 文档](/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md) 记录了已实现的实验 profile：

| 能力 | 当前状态 |
|---|---|
| async freestanding imports/exports | 支持 |
| callback-based stackless lift / canonical async lower | 支持 |
| async string/list 参数与结果 | 支持 |
| `stream<u8>`/`stream<u32>`/fixed-layout record/tuple stream | 支持 |
| `future<u32>`/`future<result<_, error-code>>` | 支持 |
| task、subtask、waitable-set、callback、`task.return` | 支持 |
| guest 协作取消、host hard cancellation | 支持（有边界） |
| resource `own` 跨 suspension | 受控 task-owned 支持 |
| resource `borrow` 跨 suspension | 禁止 |
| instance-level backpressure | 支持，非 per-stream flow control |
| WASI 0.3 p3 stdout/stderr/stdin stream+future | DP4 test lane 支持 |
| Rattle/Rust p3 composition | 支持 |
| production custom async world | **不支持** |
| stackful async / threads / shared memory / stack switching | **禁止** |
| 动态/递归 endpoint payload | **不支持** |
| async resource constructors/methods/statics/dtors | **不支持** |
| 自动 Rattle 语言级 `async fn` 导出 | **未实现**，需要显式 continuation hooks |

当前 gate 状态是 **`matrix-green-awaiting-review4`**，`review4_required: true`，`go: false`。DP4 的 WI-9 是绿色候选，**不是 G4 GO**；仍需要独立 Review4 和后续 RepoPrompt design-agent review。它使用：

- Wasmtime `51.0.0`（spike 使用 `51.0.2`）；
- `wasmtime-wasi` p3；
- `wasmparser = 0.263.0`；
- `wit-bindgen = 0.64.1`；
- 独立的 `component-async-v1` profile、legacy async naming、DP4-only `cm_more_async_builtins` 例外。

因此它适合作为**异步 ABI/runtime 的参考实现**，不能直接当作 V29 的生产多语言 harness。

### 2.3 Rust

[rattle-wasi03 技术路线](/Users/wxl/Projects/rattle-wasi03/roadmap/rattle-wasi03-technical-route.md) 记录：

- Rust `wasm32-wasip3` 已是 Tier 2；Rust 1.100 起 stable；要求 LLVM 23、wasi-sdk 34+；支持 std；协作式线程尚未完整启用。
- Wasmtime 官方建议 46+；本机为 51.0.0；`wasmtime-wasi` 的 WASIp3 实现仍被标为 experimental、unstable、incomplete。
- wit-bindgen 0.64.1 提供 WIT 绑定与 async runtime 参考；wasm-tools 1.263.0 支持 `component embed/new`、WIT 提取、async callback/stackful 元数据生成。
- rattle-wasm 的 Rust p3 reference 使用 `wasm32-unknown-unknown` + `wit-bindgen 0.64.1` async 特性，而不是 V29 G5 当前的 `wasm32-wasip2` 同步 core 路线。

结论：**Rust 是最有可能先跑通 WASI 0.3 async 的语言**，但 V29 需要独立锁定 Rust 1.100+ / `wasm32-wasip3`（或经过验证的 `wasm32-unknown-unknown` + wit-bindgen 路线）和 Wasmtime 51；这与 G5 的 Rust 1.99.1/pgrx 0.20.1 是两套工具链。

### 2.4 JavaScript / TypeScript

- [jco](https://github.com/bytecodealliance/jco) 是 Bytecode Alliance 的 JS component 工具链；当前 README 明确支持 WASI 0.3.0 默认路径，包含 `preview3-shim`、`jco scaffold`、`componentize-js` 等；最新组件化工具 `componentize-js` 已到 0.25.x。
- [ComponentizeJS](https://github.com/bytecodealliance/ComponentizeJS) 是 JS/TS → Component 的主要社区工具。它嵌入 SpiderMonkey，README 明确说 **async 只支持 exported functions，imported functions 仍只能是同步，等待 component-model async 支持**；引擎嵌入约 8 MB，项目仍标为 experimental。
- 本地未安装 `jco`/`componentize-js`，需要先安装并锁定版本才能做真实 spike。

结论：**JS/TS 作为 WASI 0.3 component 的“运行时”较成熟；作为“异步插件”受 ComponentizeJS async import 限制。** 如果插件之间需要 async import（而不是同步函数携带 stream/future），JS/TS 目前不能假设一等支持；体积也超过 G5 现有 component/memory 上限。

### 2.5 Python

- [componentize-py](https://github.com/bytecodealliance/componentize-py) 是 Bytecode Alliance 的 Python → Component 工具，要求 Python 3.10+；README 的示例仍使用 `wasi:cli/command@0.2.0`，未声明 WASI 0.3/async 支持。
- 本地未安装 `componentize-py`；Python 3.12/3.13/3.14 可用，但没有组件化工具链。
- Python runtime 体积远大于 G5 的 64 KiB component 限制。

结论：**Python 的 WASI 0.3/async 可行性未证明。** 需要独立 spike 验证：能否以 `wasi:cli@0.3.0` / 自定义 async WIT world 生成 component；是否支持 async imports；组件大小、内存和 clean-build 复现是否满足新 profile。若不能，Python 只能作为同步 core 或 host-side 语言，不能作为首批异步插件。

### 2.6 Erlang

- 未找到 Erlang/OTP 官方 `wasm32-wasi`/`wasm32-wasip3` 目标；[Erlang/OTP README](https://github.com/erlang/otp) 不声明 WASI/WebAssembly target；本地未安装 Erlang。
- 社区项目 [Kettlecorn](https://github.com/mjrusso/kettlecorn) 将 OTP 29 / Elixir 1.20 的 BEAM 运行在 Wasmtime 的 WASI 沙箱中，支持 GenServer/消息/监督、受限 host 函数和文件系统；但它明确是 experimental，并依赖 Wasmtime 的 component-model threading（未完成、默认关闭），不是 WASI 0.3 component async 插件工具链。
- [erlang_wasm](https://github.com/benoitc/erlang_wasm) 是“用 Erlang/OTP 实现的 WebAssembly runtime”，不是把 Erlang 编译成 WASI component；不要把两者混为一谈。

结论：**Erlang 是五个语言中最不确定的一项。** 现有社区证据说明“BEAM 可以在 WASI 沙箱里跑”，但不等同于“Erlang 插件可以作为 WASI 0.3 async component 与 Rust/JS 插件安全异步通信”。若必须保留 Erlang，需要单独研究 Kettlecorn 路线或第三方 BEAM-on-WASM 编译器，并接受其 experimental/threading 风险。

## 3. V29 Cordis 多语言插件的“最终效果”判断

### 3.1 可能达到的效果

在**独立新轨道**中，较现实的第一阶段目标不是“五语言全量 async”，而是：

1. **Rust async guest**：使用 `wasm32-wasip3`（或经过验证的 wit-bindgen async 路线）+ Wasmtime 51，作为第一个 async 插件语言和参考实现。
2. **Rattle via rattle-wasm**：作为实验性第二语言/异步 ABI 参考，前提是 DP4 Review4 通过并接受其 profile 限制。
3. **JS/TS**：先验证 jco 运行时和 ComponentizeJS 的 async export/同步 import 边界；只有在 async import 需求被证明可接受或组件化工具支持后才升级为一等 async 插件。
4. **Python/Erlang**：先做工具链可行性 spike；在证据不足前标记为 deferred/not-first-class。

最终可能形成两层生态：

- **第一层（async-capable）**：Rust + Rattle（实验）；可能再加 JS/TS（受限）。
- **第二层（deferred/同步）**：Python、Erlang；或只能作为 host-side/同步 core，不能作为异步插件。

### 3.2 当前无法达到的效果

- **五个语言完全对等、全部支持 WASI 0.3 async imports/exports、全部通过同一 V29 admission/trust chain**：当前没有证据，工具链和 V29 架构都不支持。
- **直接依赖 WASI 0.3 获得安全隔离**：不能。安全仍需要 V29 G7+ 的 capability handle、RLS、预算、撤销、G3/G4 身份和 host-mediated authority。
- **在 G5 现有 executor 上直接运行 Python/JS/Erlang runtime**：不能。64 KiB component、16 MiB memory、depth 1、WASI off 会直接拒绝。
- **把 rattle-wasm 当作现成生产 harness**：不能。DP4 `go: false`，且其限制包括 no stackful/threads/shared memory/stack switching、no dynamic/recursive endpoint payload、no async resource constructors/methods、no automatic Rattle async fn、legacy async naming、DP4-only `cm_more_async_builtins`。

## 4. 需要解决的关键设计问题

### 4.1 异步插件通信的 WIT 合同

需要先定义一个新的 async host world，而不是复用当前同步 `fiber-host@1.1.0`：

- 插件 export 什么 async 函数？
- 插件之间通过 host-mediated `invoke`/`query`，还是通过 component composition 直接链接？
- 是否使用 `stream<T>`/`future<T>` 作为参数/结果？
- 取消、背压、超时、错误传播的形状是什么？
- 是否允许嵌套 async 调用/reentry？深度和预算如何 meet？
- 结果和异常如何映射到 V29 receipt/outcome？

### 4.2 安全/authority 模型

“安全插件异步交流”需要 V29 自己的 authority 层：

- capability handle 绑定 principal、run/effect/attempt、fiber/episode、allowed op、resource scope、expiry、budget、revocation；
- handle/table index 不进入 receipt/digest；
- query 必须预注册，绑定 SQL digest、参数/结果 schema、search_path、RLS、time/row/byte cap；
- host import 必须在最内层子事务 + `PG_TRY/PG_CATCH` 收口，禁止 `siglongjmp` 穿过 Wasmtime/Rust 栈；
- 与 G3 permit/G4 run identity 的边界：G5 association gate 只证明只读关联，不是 capability authority；
- 不能形成第二套 ledger/session/command receipt/approval。

### 4.3 Runtime 与限额

- 升级/并行引入 Wasmtime 51 + `component-model-async` + `wasmtime-wasi p3`；
- 新的 admission profile：component size、memory、table、fuel、depth、input/output、stream/future buffer、host SQL/row/byte caps；
- Python/JS/Erlang runtime 体积需要单独测量；很可能需要比 G5 现有 64 KiB/16 MiB 大得多的 profile，且不能假装是同一个 admission profile；
- 现有 G5 的 `depth=1`、WASI off、zero-import core 不能直接支持 reentry/async host calls；
- 新的 migration version（例如 17+）和新的 G7+ profile 需要单独的 gate/证据，不能回写 step 14/15/16。

### 4.4 组合与调度

- Component Model async 的 task/waitable/stream/future 由 runtime 调度；Wasmtime 51 的 async 实现仍标 experimental/unstable/incomplete；
- rattle-wasm 的 async 是 stackless callback-based，不支持 stackful/threads/shared memory/stack switching；WASI 0.3.3 的协作线程又是另一个维度；
- 直接 component composition 与 host-mediated 通信的安全语义不同：前者可能绕过 host capability，后者需要新的 host world 和 scheduler；
- 需要决定“便捷”是指语言内 `async/await`、组件间 stream/future，还是 V29 host API 的异步调用；三者不是同一个合同。

## 5. 建议的研究路线

### 阶段 0：只读调查（本文）

- 记录社区工具链和 V29 约束；
- 明确这不是 G6/G7 实施，不修改任何现有合同。

### 阶段 1：工具链矩阵 spike

在独立 scratch / 独立分支中进行，不接入 V29 G5/G6/G7：

| 语言 | 最小验证 |
|---|---|
| Rust | `wasm32-wasip3` 或 wit-bindgen async；真实 component；Wasmtime 51 上 async guest→host→guest；两轮 clean build |
| Rattle / rattle-wasm | 使用 DP4 `component-async-v1` 作为参考；确认 Review4 状态；最小 async component；不把它当生产 |
| JS/TS | jco 当前版本 + ComponentizeJS 当前版本；验证 async exports、sync imports 携带 stream/future；记录 async import 限制和 8 MB 引擎体积 |
| Python | componentize-py 当前版本；验证 `wasi:cli@0.3`/自定义 async world；记录是否支持 async imports、组件大小、内存 |
| Erlang | 调查 Kettlecorn 路线或第三方 BEAM-on-WASM；确认是否只是 BEAM 沙箱，还是可生成 WASI 0.3 component；记录 threading/experimental 限制 |

### 阶段 2：两个语言的异步最小证明

建议先做 **Rust + Rattle** 或 **Rust + JS/TS**，不要一开始做五个：

- 一个 host-mediated async `invoke`/`query`；
- 一个 `stream<u8>`/`future<u32>` 往返；
- 取消、背压、预算、错误传播；
- capability handle 与 V29 G3/G4 身份绑定；
- 真实 Wasmtime 51 backend；两轮 clean reproduction；
- 与现有 G5 admission/trust chain 的隔离：不污染 G5 step 14/15/16。

### 阶段 3：Go/No-Go

建议的退出条件：

- 至少两个语言能真实生成 WASI 0.3 async component，并通过同一 WIT/同一 host harness 完成 guest→host→guest；
- 取消、背压、预算、错误传播、RLS/authority 边界有可复现证据；
- 组件大小/内存/工具链可在新的 admission profile 下固定；
- 没有第二 authority、没有绕过 V29 capability 的 direct composition；
- rattle-wasm DP4 若作为候选，必须至少通过 Review4 并明确不是 production 声明。

若这些条件不成立，**不应把“五语言 WASI 0.3 异步 harness”写成 V29 目标**；应保留为研究结论，并把 G6/G7 继续按现有 zero-import core / 同步 host world 推进。

## 6. 对 V29 当前 gate 的影响

**本文件不改变以下事实：**

- G5 当前仍是 zero-import core、WASI off、Wasmtime 44.0.0、component ≤ 64 KiB、memory ≤ 16 MiB、depth = 1；production activation 未启用。
- G6 当前范围仍是 C17 + Rust + JS/TS 的 zero-import core；Python、Erlang、rattle-wasm、WASI 0.3 async 不在当前 G6 合同里。
- G7 当前 host import 是同步 `invoke`/`query`，host import 关闭；reentry、PG error firewall、capability、query/query log 尚未实现。
- 本文件不是 G6/G7 的 gate、不是 migration、不是 production activation，也不声称任何语言已经通过 WASI 0.3 async 验收。

如果未来决定推进这条研究线，需要单独开一个 **“WASI 0.3 async harness / 多语言插件”** 的 research/gate，而不是把变更塞进现有 G5/G6/G7 的 WP 或 migration。

## 7. 参考

- [WASI releases](https://github.com/WebAssembly/WASI/releases)
- [WASI v0.3.3](https://github.com/WebAssembly/WASI/releases/tag/v0.3.3)
- [rattle-wasm COMPONENT-ASYNC.md](/Users/wxl/Projects/rattle-wasm/docs/COMPONENT-ASYNC.md)
- [rattle-wasm host/component Cargo.toml](/Users/wxl/Projects/rattle-wasm/host/component/Cargo.toml)
- [rattle-wasi03 technical route](/Users/wxl/Projects/rattle-wasi03/roadmap/rattle-wasi03-technical-route.md)
- [rattle-wasi03 WORKSPACE](/Users/wxl/Projects/rattle-wasi03/WORKSPACE.md)
- [jco](https://github.com/bytecodealliance/jco)
- [ComponentizeJS](https://github.com/bytecodealliance/ComponentizeJS)
- [componentize-py](https://github.com/bytecodealliance/componentize-py)
- [Erlang/OTP](https://github.com/erlang/otp)
- [Kettlecorn](https://github.com/mjrusso/kettlecorn)
- [erlang_wasm](https://github.com/benoitc/erlang_wasm)
- [V29 G5 runtime manifest](v29/wasm/pgagent_wasm/runtime_manifest.json)
- [V29 G5 executor plan](docs/plans/v29-g5-executor-2026-12-26.md)
- [V29 G5 architecture/migration decision](docs/designs/v29-g5-executor-architecture-migration-decision-2026-12-26.md)
- [V29 multilang Cordis design](docs/designs/v29-multilang-cordis-agent-2026-12-09.md)
