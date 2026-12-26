# V29 Wasmtime 52 Spike 报告（2026-12-27）

**状态：** 调查 spike 结果。不是 gate，不产生 PASS，不授权 production activation，不修改任何 frozen 坐标或既有 G5/G6 证据。
**执行方案：** `docs/plans/v29-wasmtime-52-spike-2026-12-27.md`
**决策上游：** `docs/designs/v29-engine-version-policy-2026-12-27.md`
**仓库：** `/Users/wxl/Projects/pg-agent`
**基线：** `main` / `08e9e5b8`（工作区在执行前已有未跟踪文档；执行期间另有一个并发修改的 tracked 文件，见附录）
**机器可读结果：** `v29/.scratch/wasmtime-52-spike/report.json`

## 1. 结论

**判定：GO**（仅表示 52.0.1 可作为 `engine-v2` 候选，不等于 `engine-v2` 获批，也不产出 G6 gate 结论）。

| 问题 | 结论 | 证据摘要 |
|---|---|---|
| **Q1** 52.0.1 是否接受 G5 全部合法 guest，负例 reason 分类是否不变 | **是** | 9/9 引擎层向量分类与 `entered` 逐项相等；`echo` 输出 `one`；fuel 数值变化（echo 383→96），符合允许范围 |
| **Q2** `default-features=false` + `runtime,cranelift,component-model` 是否可构建 | **是** | Rust 1.99.1 下编译成功、harness 运行成功；`component-model` 仍存在，async 是独立 feature 且未启用 |
| **Q3** wasmparser 0.264 与 admission 0.263 是否产生 surface 差异 | **合法 fiber surface 一致；拒绝路径有差异** | `echo` canonical payload 与 framed surface digest 完全一致（`6f98b740…` / `b7ef464d…`）；但 import-only component 在 0.263 resolver 中 panic（`wit-parser 0.263 decoding.rs:1277`），0.264 返回结构化 `component_decode_error`。建议 resolver 同代升级 |
| **Q4** G6 QuickJS 变体在 52 上是否失败转成功 | **是（仅引擎层）** | 9 个 `out-js-qjs*.wasm` 中 5 个在默认 G5 ceilings 下 validate→实例化→`step(b"v29")` 成功并返回 `v29:g6`；StarlingMonkey JS/TS 仅放宽 table 到 8192 后成功；4 个 async 变体仍因 `component-model-async` 未启用被拒 |
| **Q5** 44 cwasm 是否确定不能被 52 反序列化 | **是，重建强制** | 6/6 44 cwasm 均报 `Module was compiled with incompatible version '44'`；52 自身 precompile→deserialize 对照成功 |

**GO 判据核对：** Q2 成立；Q1 全部引擎层向量分类与 44 期望一致；Q4 至少一个 QuickJS 变体由失败转成功（实际 5 个默认 ceilings 成功 + StarlingMonkey 放宽 table 后成功）。因此判 **GO**。

**必须同时带走的限制：**
- Q4 的“成功”是引擎层 `validate → Component::new → 空 Linker 实例化 → step`，**没有**通过 G5 admission 的 65,536-byte component cap 和 1 MiB CBOR envelope cap；JS/TS 的 G6 阻塞（体积 14.856×、envelope 1.239×、StarlingMonkey table 7,712、clean-build 不确定性）**仍然存在**。
- Q1 的 44 期望来自 `v29/tests/test_g5_executor_budget.py` 的 `refused(...)` 与既有 G6 preflight 记录；本 spike 未重建 44 harness（见附录 partial）。
- Q5 的“重建强制”意味着 44 代 `artifact_build` 不能原地复用；需要新 extension 版本、新 manifest/fingerprint、新 build/attestation/approval，旧行保持 append-only 历史。
- 52 的 `ComponentType::exports` 返回 `ComponentExtern`，生产 `executor.rs::export_is_step` 需要 `.ty` 适配（见 §5）。

## 2. 事实表

| 项 | 值 |
|---|---|
| 主机 | Darwin arm64 (macOS 26.6.2) |
| Rust / Cargo | `rustc 1.99.1 (58cf8f9c3 2026-10-13)` / `cargo 1.99.1 (5f94df478 2026-08-27)` |
| wasm-tools | `1.263.0`（仅用于 validate；不是 52 引擎） |
| wasmtime CLI | `51.0.0`（未作为 52 替代；只记录） |
| wasmtime crate | `=52.0.1`，`default-features = false`，features `["runtime", "cranelift", "component-model"]` |
| 52.0.1 MSRV | `rust-version = "1.98.0"`（低于本仓 1.99.1） |
| feature 复核 | `component-model` 仍有效；52 将 async 拆为 `component-model-async` 等独立 feature，本 spike 未启用 |
| lock: wasmparser | `0.264.0` |
| lock: wit-parser | `0.264.0` |
| lock: wasmtime-internal-cranelift | `52.0.1` |
| lock: cranelift-codegen / frontend / wasm / native / entity / control / bforest / bitset / assembler-x64 | 均为 `0.139.1`（注意：并非 52.0.1；`wasmtime-cranelift` 包以 `wasmtime-internal-cranelift 52.0.1` 存在） |
| 与 44 probe lock 的差异 | wasmtime `44.0.0→52.0.1`；wasmtime-internal-cranelift `44.0.0→52.0.1`；wasmparser `0.246.2→0.264.0`；wit-parser `0.246.2→0.264.0`；cranelift-codegen/frontend/native/entity/bforest/bitset `0.131.0→0.139.1`；cranelift-control/assembler-x64 `0.131.3→0.139.1`。44 引擎内部 parser 为 0.246.2，admission resolver 早已是 0.263.0；52 把引擎 parser 推进到 0.264.0 |
| lock 包条目数 | 52 lock 121 条（120 个依赖 + 根包）；完整列表见 `harness/Cargo.lock` / `harness/tree.txt` |
| 构建耗时 | 依赖编译约 `117.32s`；修正 harness API 适配后的最终 build `3.29s`；总约 2 分钟 |
| harness 二进制 | `12,220,032` bytes，SHA-256 `4f6d83df7e52ecbe2455d5ca4befc2fbf31578d132384bc10fe8f825987cffb3` |
| 52 cwasm 大小（echo/fuel/memory/table/import/unknown） | 52,120 / 52,008 / 52,000 / 52,008 / 17,648 / 50,904 bytes |
| 44 cwasm 大小（同序） | 51,872 / 51,864 / 51,864 / 51,872 / 17,576 / 50,880 bytes |
| 保真方式 | `runtime.rs` 原样复制并编译；`budget.rs` 原样复制并编译；Store/limiter/fuel/epoch/typed `step` 调用约定照抄 `executor.rs`；G5 向量走 52 `precompile_component` → `Component::deserialize`，与生产 `runtime.rs` 路径一致 |
| 构建依赖状态 | 52 及 macOS 所需依赖全部从 rsproxy 拉取；`windows-link 0.2.1`（Windows-only）下载 504，导致 `cargo metadata` partial，但不影响 macOS 构建与运行 |

**构建 API 观察：** `runtime.rs` 与 `budget.rs` 在 52 下**未改一行**即可编译。`executor.rs::export_is_step` 不能原样编译：52 的 `ComponentType::exports/imports` 迭代项从 `ComponentItem` 变为 `ComponentExtern { ty: ComponentItem, implements, external_id }`，原代码的 `let ComponentItem::ComponentFunc(func) = &exports[0].1` 需要改为 `&exports[0].1.ty`。这是编译期 API 适配，不是运行时行为漂移。

## 3. G5 漂移表

预算与期望提取自 `v29/tests/test_g5_executor_budget.py`（`refused(...)` 与 `budget_map`）。`entered` 为 0/1。所有向量在 52 上均先 `wasm-tools validate --features component-model`（6/6 rc=0），再走 52 编译/反序列化、import/export 检查、Store/limiter/fuel/epoch 调用。

| 向量 | 44 期望（reason, entered） | 52 实测（reason, entered） | 52 fuel consumed | 实例化 | 备注 |
|---|---|---|---|---|---|
| `echo`（input `one`） | `ok`, 1 | `ok`, 1 | 96（44 实测 383） | 成功 | 输出 `one`；fuel 数值变化允许 |
| `import`（WASI import） | `import_refused`, 0 | `import_refused`, 0 | 0 | 未实例化 | imports=1 |
| `unknown`（export `other`） | `unknown_export`, 0 | `unknown_export`, 0 | 0 | 未实例化 | exports=1 但不是 `step` |
| `fuel`（5,000,000 fuel spin） | `fuel_exhausted`, 1 | `fuel_exhausted`, 1 | 5,000,000 | 成功 | `Trap::OutOfFuel` 分类不变 |
| `memory`（257 pages vs 16 MiB） | `memory_exceeded`, 0 | `memory_exceeded`, 0 | 0 | 失败 | 错误首行 `memory minimum size of 257 pages exceeds memory limits` |
| `table`（1025 vs 1024） | `table_exceeded`, 0 | `table_exceeded`, 0 | 0 | 失败 | 错误首行 `table minimum size of 1025 elements exceeds table limits` |
| `echo` input limit=4, input `12345678` | `input_too_large`, 0 | `input_too_large`, 0 | 0 | 未调用 | `execute()` 预检查层 |
| `echo` output limit=3, input `abcd` | `output_too_large`, 1 | `output_too_large`, 1 | 113 | 成功 | 输出未返回 |
| `echo` depth=2 | `depth_exceeded`, 0 | `depth_exceeded`, 0 | 0 | 未调用 | `execute()` 预检查层 |

**G5 非引擎层断言（未重跑，引擎替换不改变这些层）：** `huge` input → `malformed_envelope`；65537-byte component → `component_too_large`；额外 `path` 字段 / 原始 path bytes → `malformed_envelope`；`cas_root` unset → `cas_root_unset`；approval revoked → `approval_absent`；公开 `execute_step` mask → `executor_unwired`。这些属于 SQL envelope / admission / trust chain / public surface，不是 52 引擎层；本 spike 未连数据库、未改这些层，也不对它们作“实测通过”声明。

**Epoch/cancel（引擎层）：** 用 `fuel.component.wasm`（spin）+ fuel 上限 `1,000,000,000` + 独立 ticker 线程每 10ms `increment_epoch()` + `set_epoch_deadline(1)`。
- cancel 标志在 100ms 置位：回调返回 `UpdateDeadline::Interrupt`，`step` 调用返回错误，harness 分类 `interrupt`，`entered=1`，elapsed 108ms，fuel consumed 5。生产 `executor.rs` 会在 store drop 后走 `Interrupt::Cancel` → `raise_interrupt` → `ERROR / ERRCODE_QUERY_CANCELED`（SQLSTATE 57014）。本 spike 只验证引擎层中断，不连 PG。
- cancel 标志在 1000ms 置位：该 spin guest 在 ~327ms 就耗尽 1e9 fuel，先得到 `fuel_exhausted`，wall-clock 1s cancel 未赢得竞态。这说明该向量上 fuel 硬上限会先于 1s 取消触发；不是 52 行为漂移，但迁移验收需注意 budget/cancel 时序。

**Q5 cwasm 反序列化：** 52 `Component::deserialize` 打开 44 产物（echo/fuel/memory/table/import/unknown 全部 6 个）均失败，错误文本一致：`Module was compiled with incompatible version '44'`。用 52 `Engine::precompile_component` 从对应 `.component.wasm` 重新产出后，6/6 反序列化成功（对照组全部 `control_deserialize_52_ok=true`）。结论：**44 cwasm 必须重建，不能迁移/复用**。

## 4. JS 探针表

S2 对 `v29/.scratch/g6-preflight/js/explore/out-js-qjs*.wasm` 逐个执行：`wasm-tools 1.263.0 validate --features component-model`（9/9 rc=0）→ 52 `Component::new` → 空 `Linker` 实例化（默认 G5 ceilings：memory 16 MiB、table 1024、fuel 1e9、input/output 1 MiB）→ `step(b"v29")`。仅当实例化明确因 table/memory 限额失败时才放宽，且单独标注。**注意：本探针不执行 admission 的 65,536-byte component cap 与 1 MiB CBOR envelope cap。**

| 变体（explore 文件） | 大小 (bytes) | 44 记录 | 52 实测 | 转变 |
|---|---|---|---|---|
| `out-js-qjs-min.wasm` | 1,482,997 | 同类 async 变体 44 compile_error（`waitable.join` 需 async feature）；本文件未在 44 逐字节实测 | compile_error：`waitable.join requires the component model async feature` | 失败→失败（async feature 未启用） |
| `out-js-qjs-opt.wasm` | 994,979 | 同类 async 变体 44 compile_error；本文件未在 44 逐字节实测 | compile_error：`context.get requires the component model async feature` | 失败→失败（async feature 未启用） |
| `out-js-qjs-opt_sync-strip.wasm` | 971,789 | 同类 sync 变体 44 compile_error（`wasm[11]::function[27]` type mismatch）；本文件未在 44 逐字节实测 | **ok**（默认 ceilings，fuel 455,787，输出 `v29:g6`） | 失败→成功 |
| `out-js-qjs-opt_sync.wasm` | 973,369 | 44 同类 build-1 `js-quickjs-opt-sync`：compile_error（type mismatch） | **ok**（默认 ceilings，fuel 455,787，输出 `v29:g6`） | 失败→成功 |
| `out-js-qjs-opt_sync_min.wasm` | 973,540 | 同类 sync 变体 44 compile_error（type mismatch）；本文件未在 44 逐字节实测 | **ok**（默认 ceilings，fuel 455,940，输出 `v29:g6`） | 失败→成功 |
| `out-js-qjs-stub-sync.wasm` | 1,453,406 | 同类 sync 变体 44 compile_error（type mismatch）；本文件未在 44 逐字节实测 | **ok**（默认 ceilings，fuel 444,896，输出 `v29:g6`） | 失败→成功 |
| `out-js-qjs-stub.wasm` | 1,482,830 | 44 同类 build-1 `js-quickjs-stub`：compile_error（`waitable.join` 需 async feature） | compile_error：`waitable.join requires the component model async feature` | 失败→失败（async feature 未启用） |
| `out-js-qjs-sync.wasm` | 1,453,659 | 同类 sync 变体 44 compile_error（type mismatch）；本文件未在 44 逐字节实测 | **ok**（默认 ceilings，fuel 444,992，输出 `v29:g6`） | 失败→成功 |
| `out-js-qjs.wasm` | 1,462,445 | 同类 async 变体 44 compile_error；本文件未在 44 逐字节实测 | compile_error：`waitable.join requires the component model async feature` | 失败→失败（async feature 未启用） |

**补充探针（不在 S2 指定的 `out-js-qjs*` 集合内，单独列出）：**

| 变体 | 大小 (bytes) | 44 记录 | 52 默认 ceilings | 52 放宽后（仅 table=8192，memory 仍 16 MiB） |
|---|---|---|---|---|
| `out-js-sm.wasm`（StarlingMonkey JS） | 11,315,672 | 默认 `table_exceeded`（7712>1024）；放宽 table 后 `call_error`（`cabi_realloc` / wasm function 3800） | `table_exceeded`, entered 0 | **ok**，fuel 9,113,263，输出 `v29:g6` |
| `out-ts-sm.wasm`（StarlingMonkey TS） | 11,315,789 | 同上 | `table_exceeded`, entered 0 | **ok**，fuel 9,113,301，输出 `v29:g6` |
| `out-ts-qjs-stub.wasm`（QuickJS TS stub） | 1,482,867 | 同类 async 变体 44 compile_error | compile_error：`waitable.join requires the component model async feature` | — |

**Q4 解读：**
- 44 的 QuickJS 失败模式有两类：async 变体缺 `component-model-async`；sync 变体在 Cranelift/validator 翻译阶段报类型错误。52 修复了 sync 变体的编译/实例化/调用（5/9 默认 ceilings 成功），并修复了 StarlingMonkey 在放宽 table 后的 `cabi_realloc` trap（44 失败，52 成功）。
- 4 个 async 变体在 52 上仍因 G5 配置未启用 `component-model-async` 而 compile_error。是否启用 async 属于 G7/feature 策略，不在本 spike 范围；本 spike 没有为了“让它通过”而启用 async。
- **G6 仍未解开：** 这些 component 仍远超 65,536 cap（14.856×–172.7×）和 1 MiB envelope cap（1.239×–14.39×）；StarlingMonkey table 7,712 > 1,024；两轮 clean build 字节不一致。引擎版本只解除了“引擎不能编译/调用”这一条，不能据此重判 G6。

## 5. 迁移含义

1. **Resolver 是否必须同代：** 合法 `fiber` world 的 surface **没有差异**——`echo` 在 wasmparser/wit-parser 0.263 与 0.264 下的 canonical payload 均为 182 bytes、SHA-256 `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4`，framed surface digest 均为 `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`（与 G5 `SURFACE` pin 一致），JSON 除 parser coordinate/resolver 字段外完全相同。负例 `fuel/memory/table/unknown` 在两侧都返回 `missing_component_declaration`。**但** import-only component 在 0.263 resolver 上 `rc=101` panic（`wit-parser 0.263 src/decoding.rs:1277 unreachable`），0.264 返回 `rc=2 component_decode_error`。因此：
   - 对合法 G5 `echo` surface 语义而言，0.263/0.264 一致，**不是**“surface 必须同代”的硬证据；
   - 但拒绝路径存在 panic vs 结构化拒绝的差异，且 admission coordinate 与 engine 内部 parser 错配会留下解析面不一致风险。**建议 `engine-v2` 将 resolver 的 wasmparser/wit-parser 一并升到 0.264 代，并重新固化 resolver binary digest 与 admission 证据。** 本 spike 只验证了 parser crates 0.264；host 只有 wasm-tools 1.263.0，未验证 wasm-tools 1.264，完整同代 coordinate 需在 engine-v2 补齐。
2. **cwasm 是否强制重建：** **是，强制。** 44 cwasm 在 52 下全部报 `Module was compiled with incompatible version '44'`；52 自己 `precompile_component` 的产物可正常 `Component::deserialize`。迁移时每个 artifact 都要重建 cwasm，产生新 `cwasm_digest`，并追加新 `engine_fingerprint` / `compiler_options_digest` 的 build 行、attestation 与 approval。旧 44 build 行保持只读历史，不原地改写。
3. **Extension 版本建议：** `1.0.0` → `1.1.0`（若 engine/API 兼容性裁决要求 major 则按裁决）。需要新 runtime manifest、新 `engine_fingerprint` / `manifest_digest`、新 install SQL 与 pinned digest、新 extension package；保留 44 package 与 manifest 作为回滚点。由于 catalog append-only，回滚只需重装 1.0.0 + 44 manifest，旧 build 行仍有效。
4. **代码适配点：**
   - `runtime.rs`、`budget.rs` 在 52 下无需修改（本 spike 原样复制编译通过）。
   - `executor.rs::export_is_step` 需要适配 52 的 `ComponentExtern`（`exports[0].1.ty`）；否则编译失败。`has_import` 只检查是否存在 import，不受影响。
   - `trust_chain.rs` 硬编码的 `"44.0.0"` 与 manifest 中的 fingerprint/digest 属于 `engine-v2` 的正式改动，本 spike 未改任何 tracked 文件。
   - 52 仍默认不启用 `component-model-async`；G5 的 zero-import/WASI-off/同步 step 路径无需 async。
5. **JS/TS 路线含义：** 52 解除了 QuickJS sync 变体的引擎编译/调用失败与 StarlingMonkey 放宽 table 后的 `cabi_realloc` trap；async 变体仍需 `component-model-async`。但 G6 的 component/envelope 上限、StarlingMonkey table 上限与构建不确定性仍是独立阻塞，且本 spike 未验证 admission/approval/receipt 全链路。不能把 Q4 的引擎层成功写成“G6 JS/TS 已可用”。
6. **不默认双引擎：** 52 覆盖了 G5 全部引擎层负例分类，未发现需要长期并存 44 的负例；`engine-v2` 可一次到位 52.0.1。51.0.0 仍是已知可用中间坐标，但本 spike 未评估 51。

## 6. 附录

### 6.1 写集与约束核对

- 写入仅限：`v29/.scratch/wasmtime-52-spike/**`（gitignored）与新报告 `docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`。
- 未 commit、未 push、未 `git add`；未修改任何 tracked 文件（`Cargo.toml` / `Cargo.lock` / `runtime_manifest.json` / SQL / tests / 既有 docs）。
- 网络：仅 `cargo` 从已配置 rsproxy 拉取 52 依赖；resolver264 用 52 已拉取的 wasmparser/wit-parser 0.264 离线构建。未调用 provider、未访问业务服务。
- 数据库：未连接任何数据库；未写共享 `pgembed` prefix。
- S4（PG 内构建/安装/smoke）：**未执行**（可选项；未使用其 45 分钟时间盒）。
- `git status --short` 结束时包含一个并发外部修改的 tracked 文件 `docs/reviews/v29-h5-moonbit-report.md`（本 spike 未触碰，执行前/执行中由其他工作产生）；本 spike 的新增文件只有本报告。

### 6.2 命令与退出码

| 命令 | 退出码 | 日志/产物 |
|---|---|---|
| `rustc +1.99.1 --version`；`cargo +1.99.1 --version`；`wasm-tools --version`；`wasmtime --version` | 0 | 终端记录 |
| `cargo +1.99.1 metadata --format-version 1 > meta.json` | 101（partial） | `logs/s0-metadata.log`、`logs/s0-metadata-offline.log`：`windows-link 0.2.1` 下载 504；macOS 构建不需要 |
| `cargo +1.99.1 generate-lockfile` | 0 | `logs/s0-generate-lockfile.log`、`harness/Cargo.lock` |
| `cargo +1.99.1 tree --locked > tree.txt` | 0（离线重跑；首次在线 101） | `logs/s0-tree.log`、`logs/s0-tree-offline.log`、`harness/tree.txt` |
| `cargo +1.99.1 fetch`（52 依赖） | 101（windows-link 504）；`windows-link` 重试 124 | `logs/s0-fetch.log`、`logs/s0-fetch-windows-link.log` |
| `cargo +1.99.1 build --release --locked`（harness 52） | 首次 101（`ComponentExtern` API 适配），最终 0 | `logs/s0-build.log`、`logs/s0-build-final.log` |
| `wasm-tools validate --features component-model` × 6 G5 guests | 0 ×6 | `logs/validate/{echo,fuel,memory,table,import,unknown}.log` |
| `wasm-tools validate --features component-model` × 9 `out-js-qjs*.wasm` | 0 ×9 | `logs/validate/out-js-qjs*.validate.log` |
| `tools/v29-dig-surface-resolver resolve`（0.263，6 guests） | echo 0；fuel/memory/table/unknown 2；import 101 | `logs/validate/resolver263-*.log`、`out/surface263/` |
| `cargo +1.99.1 build --release --locked`（resolver264） | 0 | `logs/q3-resolver264-build.log` |
| `target-resolver264/release/v29-dig-surface-resolver resolve`（0.264，6 guests） | echo 0；其余 2 | `logs/validate/resolver264-*.log`、`out/surface264/` |
| `target52/release/wasmtime52-spike g5 <guests> out/g5-52.json` | 0 | `out/g5-52.json` |
| `target52/release/wasmtime52-spike cwasm <guests> out/cwasm-52.json` | 0 | `out/cwasm-52.json` |
| `target52/release/wasmtime52-spike epoch <guests> out/epoch-52.json` | 0 | `out/epoch-52.json` |
| `target52/release/wasmtime52-spike js <explore> out/js-52.json` | 0 | `out/js-52.json` |
| `target52/release/wasmtime52-spike js <explore> out/js-52-supplemental.json out-js-sm` | 0 | `out/js-52-supplemental.json` |
| `target52/release/wasmtime52-spike js <explore> out/ts-52-supplemental.json out-ts-` | 0 | `out/ts-52-supplemental.json` |
| `git status --short` | 0 | 见 §6.1 |

### 6.3 Partial / 未执行项

- **`cargo metadata` partial：** 仅 `windows-link 0.2.1` 未拉下（rsproxy 504），导致 metadata 命令失败；`cargo tree`、`cargo build --release` 与运行均成功。
- **44 baseline harness 未运行：** 本机离线缓存缺 44 所需 crate（如 `cpp_demangle 0.4.5` 的 `.crate`、`cranelift-assembler-x64 0.131.3`）；本 spike 网络范围只允许 52 依赖，未额外拉取 44。Q1/Q4 的 44 期望使用 `test_g5_executor_budget.py` 与 G6 preflight 已记录结果，52 侧为本次实测。
- **wasm-tools 1.264 缺失：** host 只有 1.263.0；resolver264 测试使用 wasmparser/wit-parser 0.264，coordinate 标签仍为 `wasm-tools-1.263.0`，完整同代 coordinate 未验证。
- **S4 未执行：** 可选项，未连数据库，未做 PG 内编译/安装/smoke。

### 6.4 产物路径

- 机器可读：`v29/.scratch/wasmtime-52-spike/report.json`
- G5 结果：`v29/.scratch/wasmtime-52-spike/out/g5-52.json`
- cwasm 结果：`v29/.scratch/wasmtime-52-spike/out/cwasm-52.json`
- epoch 结果：`v29/.scratch/wasmtime-52-spike/out/epoch-52.json`
- JS 结果：`v29/.scratch/wasmtime-52-spike/out/js-52.json`、`out/js-52-supplemental.json`、`out/ts-52-supplemental.json`
- Q3 surface：`v29/.scratch/wasmtime-52-spike/out/surface263/`、`out/surface264/`
- 日志：`v29/.scratch/wasmtime-52-spike/logs/`
- harness 源码：`v29/.scratch/wasmtime-52-spike/harness/src/`（`runtime.rs`/`budget.rs` 为原样复制，`main.rs` 为 spike 探针）
- resolver 0.264 副本：`v29/.scratch/wasmtime-52-spike/resolver264/`
