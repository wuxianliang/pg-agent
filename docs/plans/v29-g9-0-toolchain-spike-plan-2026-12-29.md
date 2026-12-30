# V29 G9-0：工具链 spike 计划（不改生产代码）

**日期：** 2026-12-29
**状态：** 已执行；结果见 [G9-0 spike 报告](../reviews/v29-g9-0-toolchain-spike-report-2026-12-29.md)。只做 scratch 实验，不改 `v29/**` 生产源码、测试、SQL、manifest，不 commit。
**上游：** [G9 Gate 定义](v29-g9-async-multilang-plugins-gate-2026-12-29.md) §3、§11；[WASI 0.3 研究](../investigations/v29-wasi03-multilang-harness-research-2026-12-26.md)。
**产物：** `v29/.scratch/g9-0/**`（gitignored）+ `docs/reviews/v29-g9-0-toolchain-spike-report-2026-12-29.md`。

---

## 0. 目的

在写任何 G9 生产代码之前，回答四个问题：

1. **wasmtime 52.0.1 的 `component-model-async` 能否真实执行 async component**（guest→host→guest、future/stream、取消）？
2. **打开 async feature 是否会移动冻结的 core resolver 字节**，还是 resolver 与 wasmtime 完全解耦？
3. **C17、Rust、MoonBit 能否各自产出真实 async component**（不是 core/host 冒充）？
4. **in-PG executor 的可行性边界**：哪些 async 形态可在 PG backend 内驱动，哪些必须走 L3/V25？

G9-0 只产出 GO/NO-GO 与证据；不实现 G9，不修改 G5/G6/G7，不启用 production。

---

## 1. 已知输入（2026-12-29 盘点）

| 项 | 现状 |
|---|---|
| rustc | 默认 nightly 1.102.0（2026-11-27）；另有 1.100.0、1.99.1 |
| wasm targets | 已安装 `wasm32-unknown-unknown`；`wasm32-wasip3` 在 target-list 中存在但**未安装** |
| rust-src | nightly 已安装，可用 `-Z build-std` 离线构建 wasip3（待验证） |
| clang | 23.1.6 |
| wasm-tools | 1.264.0 |
| wasmtime CLI | 51.0.0（crate 52.0.1 在本地 registry/vendor） |
| wit-bindgen | 本地源码 `references/wit-bindgen-v0.64.1`（含 C、MoonBit、guest-rust generator） |
| MoonBit | **未安装**（无 `moon` 二进制） |
| async 依赖 | vendor 有 `wasmtime-internal-fiber-52.0.1`、`futures-0.3.34`；`async-trait` 只有 registry src（0.1.89/0.1.92），需 path patch |
| 现成 async fixture | `rattle-wasm/target/component-async-*/**.wasm`（Rattle、Rust 真实 async component） |

**约束：** 仓库 `.cargo/config.toml` 指向 188 个 vendored crates；默认离线。任何需要联网的工具链安装（`rustup target add wasm32-wasip3`、MoonBit、wit-bindgen CLI 缺依赖）先记录，不擅自下载。

---

## 2. 假设与判定标准

| ID | 假设 | GO 标准 | NO-GO/阻塞标准 |
|---|---|---|---|
| H1 | wasmtime 52 async 可执行 async component | 真实 fixture 的 async export 被调用并返回；async import 回调成功；取消可见 | 编译失败/instantiate 拒绝/调用挂起 |
| H2 | core resolver 与 wasmtime feature 解耦 | resolver 源码重建得到冻结字节；改父 crate feature 不影响 resolver | 重建字节不一致或 resolver 依赖 wasmtime |
| H3 | Rust 可产出 async component | `wit-bindgen` + `wasm32-unknown-unknown`（或 build-std wasip3）构建出 async export；组件 validate；host 调用成功 | 工具链/宏/ABI 任一失败 |
| H4 | C17 可产出 async component | wit-bindgen C 生成 async glue + clang/wasm-tools 构建成功；host 调用成功 | 生成器不支持/编译器失败 |
| H5 | MoonBit 可产出 async component | moon 工具链 + wit-bindgen moonbit 生成 + 组件构建成功 | 工具链缺失（记录安装需求） |
| H6 | in-PG async executor 可行 | 最小同步驱动（`block_on` 仅 host 同步回调）可在 PG backend 内完成 | 需要 reactor/后台线程，或 PG longjmp 穿越 async 栈 |

---

## 3. 实验步骤

### S0 盘点与 fixture 固定（10 分钟）

- 记录 rustc/clang/wasm-tools/wasmtime/moon 版本；
- 复制 fixture 到 `v29/.scratch/g9-0/fixtures/` 并记录 SHA-256；
- `wasm-tools component wit` 打印 world，确认 async 函数存在。

### S1 wasmtime 52 async host（30–45 分钟）

- 新建 `v29/.scratch/g9-0/engine-host`：
  - `wasmtime = { path = vendor/wasmtime-52.0.1, features = ["std","runtime","cranelift","component-model","component-model-async","anyhow"] }`
  - `[patch.crates-io] async-trait = { path = .../async-trait-0.1.89 }`
  - 用 `futures::executor::block_on` 驱动，不引入 tokio。
- 加载 `runtime.component.wasm`（无 import，export async `immediate`/`yielding`），`run_concurrent` + `call_async` 调用。
- 再加载 `wi3.component.wasm`，实现 `rattle:dp4/wi3-host` 的 async imports（quick/delayed/echo/noop），调用 `immediate`、`suspended`、`twice`、`cancel-echo`。
- 记录：编译结果、调用值、取消行为、两次运行一致性。

### S2 core resolver 字节稳定性（15–30 分钟）

- 读 `v29/wasm/pgagent_wasm/resolver/Cargo.toml`：确认 resolver 是独立 crate、无 wasmtime 依赖。
- 复制 `resolver/` 到 scratch，`cargo build --release --offline --locked`；SHA-256 对比 `resolver_manifest.json` 的 `binary_sha256` / 冻结 digest `b9cb58e0…`。
- 复制 `pgagent_wasm` 父 crate 到 scratch，在副本 Cargo.toml 加 `component-model-async`，只跑 `cargo metadata`/`cargo check --offline`（若时间允许），确认 resolver 不受影响。
- 结论：解耦成立 / 需要独立 crate 或新 profile。

### S3 Rust async guest（30–45 分钟）

- 新建 `v29/.scratch/g9-0/rust-guest`：
  - `wit-bindgen = { path = references/wit-bindgen-v0.64.1/crates/guest-rust }`
  - WIT：`world test { export i; }`，`i.halve: async func(x: u32) -> result<u32,string>`（或 G9 草案 world 的最小版）
  - `wit_bindgen::generate!` + async impl + `export!`
  - `cargo +nightly build --target wasm32-unknown-unknown --release`
  - `wasm-tools component new`（无 WASI import 时直接 new；有则加 adapter）
- 用 S1 host 调用该组件；记录 digest、两轮构建一致性。

### S4 C17 async guest（30–45 分钟，可能降级）

- 先尝试构建 wit-bindgen CLI（本地源码、离线）；若依赖缺失，记录缺哪些 crate，不联网。
- 用 `wit-bindgen c --async ...` 生成 C bindings；clang 编译为 wasm32；`wasm-tools component embed/new`。
- 用 S1 host 调用；若生成器/编译器不支持 async，记录为 NO-GO 或 CONDITIONAL（需手写 canonical ABI）。

### S5 MoonBit（5–10 分钟）

- 确认 `moon` 不存在；检查 `crates/moonbit` 的 async 生成器与 `tests/runtime/moonbit/*` 的期望；
- 结论：GO（若可安装并跑通）/ BLOCKED（工具链缺失，记录安装项与版本要求）。

### S6 in-PG 可行性纸面推演（15 分钟）

- 基于 S1 的 executor 形态，判断 PG backend 内：
  - 只 await host 同步完成的 future：可行（`block_on`，无 reactor）；
  - 任何真实 I/O/后台线程/timer：不可行，必须 L3/V25；
  - PG ERROR/cancel 与 async 栈的边界：C guard 必须在 async 之外收口；
  - 结论写入报告，作为 G9-4/G9-5 的设计输入。

### S7 报告（15 分钟）

- `docs/reviews/v29-g9-0-toolchain-spike-report-2026-12-29.md`：
  - 环境与 fixture digest；
  - H1–H6 逐项 GO/NO-GO/BLOCKED；
  - 命令、退出码、日志路径；
  - 对 G9 范围的影响（是否降为 C17+Rust，是否需新 engine profile，是否需要联网安装）。

---

## 4. 停止条件

- 任何步骤需要修改 `v29/**` 生产文件 → 停止，改用 scratch 副本。
- 任何步骤需要联网下载 → 停止并记录，不擅自安装。
- S1 连续两次失败且错误指向 wasmtime 52 的 async 实现缺陷 → H1 记 NO-GO，不再投入 S3/S4。
- S2 发现 resolver 依赖 wasmtime → 直接结论「同 crate 不可行，需独立 crate/profile」，不再构建父 crate。

---

## 5. 时间盒

总计 2–3 小时；S1/S2 优先。S3/S4 若超时，保留可复现命令与阻塞原因，报告标 `not_run`，不得写成 GO。

---

## 6. 明确不做

- 不改生产代码、测试、SQL、manifest、README；
- 不新增 migration、不改 registry、不 commit；
- 不做 in-PG native 实现（只做 host-side 验证与纸面推演）；
- 不声称 G9 PASS、production activation 或三语言等价。
