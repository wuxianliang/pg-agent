# V29 引擎版本策略：G5 冻结与 Wasmtime 升级触发条件（2026-12-27）

**状态：** 决策记录 candidate。只记录技术决策、触发条件与迁移形状；不授权 production
activation，不修改 G0 冻结、step 14/15 字节或既有 G5 证据，也不创建 owner signoff。
**基线：** `main` / `08e9e5b8`。
**仓库：** `/Users/wxl/Projects/pg-agent`。
**上游：**
`docs/designs/v29-g5-executor-architecture-migration-decision-2026-12-26.md`（下称「架构裁决」）、
`docs/plans/v29-g5-executor-2026-12-26.md`（下称「G5 计划」）、
`docs/investigations/v29-wasi03-multilang-harness-research-2026-12-26.md`（下称「WASI 0.3 研究」）、
`docs/reviews/v29-g6-preflight-summary.md`（下称「G6 preflight」）。
**配套：** `docs/plans/v29-wasmtime-52-spike-2026-12-27.md`（执行方案）。
**实施计划：** `docs/plans/v29-engine-v2-migration-2026-12-27.md`。
**Spike 结果：** 已执行（2026-12-27），判定 **GO**（仅候选资格）。
`docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`，机器可读结果
`v29/.scratch/wasmtime-52-spike/report.json`。结果见 §6。

## 0. 摘要

| 问题 | 裁决 |
|---|---|
| G5 现在是否把 pin 换到 52 | **否** |
| 引擎线是否升级 | **是**，作为独立里程碑 `engine-v2` |
| 升级时点 | **G6 正式实施之前** |
| 目标版本 | `52.0.1`（spike 判定 GO；最终由 `engine-v2` 裁决） |
| parser 升级 | 独立里程碑 `parser-v2`（migration 17），G6 前完成 |
| G5 的 44 证据 | 原样保留，标 superseded，不原地改写 |
| 是否双引擎长期并存 | **否**（spike 已证明 52 覆盖 G5 全部引擎层负例） |
| 52 的 component-model 新特性 | 只进入 G6/G7 的准入论证，不作为 G5 的验收理由 |

## 1. 现有坐标与事实

G5 的执行坐标（已冻结，见 `v29/wasm/pgagent_wasm/runtime_manifest.json` 与
`v29/wasm/pgagent_wasm/toolchain.lock`）：

| 项 | 值 |
|---|---|
| wasmtime crate | `=44.0.0`（`default-features=false`，features `runtime,cranelift,component-model`） |
| engine_fingerprint | `36389dc81e7130f04b67baee5af0e83d62a995d524347f9c468727ee33c1f602` |
| manifest_digest | `0d0593ac0fb1dcce735d73817661a52403322a4ae071906081f5e5b91911b486` |
| compiler_options_digest | `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f` |
| admission resolver | `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`，binary digest `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| 本机 CLI | `wasmtime 51.0.0`；`wasm-tools 1.263.0` |
| 本机 crate cache | 编写时有 44.0.0 / 48.0.7 / 51.0.0 / 51.0.2 源码；spike 已从 rsproxy 拉取 52.0.1 |

候选升级坐标（2026-12-27 从本地 registry index 读到，spike 已复核）：

| 项 | 值 |
|---|---|
| 最新版本 | `52.0.1`（`52.0.0` 同存在，均未 yanked） |
| `rust_version` | `1.98.0`，低于本仓固定的 Rust `1.99.1`，无需移动 Rust 轴 |
| 直接依赖 | `wasmparser ^0.264.0`（非 optional）、`wit-parser ^0.264.0`（optional）、`wasmtime-internal-cranelift =52.0.1`；cranelift-codegen 等为 `0.139.1` |
| 与现有 pin 的关系 | 与 resolver 的 `=0.263.0` 不同代；是否必须同步升级由 spike 判定 |

关于 52 的功能描述（WIT `map<K,V>` 默认开启、资源借用优化、访客 watchpoint、
record/replay 基础设施）来自外部材料，本仓库没有验证过。本决策不以其为依据；
即使全部属实，它们也不落在 G5 的执行路径上（见 §2）。

## 2. 为什么不是在 G5 里改 pin

G5 的 ABI 是 `pgagent:fiber-core@1.0.0` 的单一 world：

```wit
world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

zero-import、WASI off、同步 step、fresh Store/Instance、`fuel` +
memory/table/bytes/depth 上限。`map`、资源借用、watchpoint、record/replay 都没有落点。

更关键的是，引擎版本在 G5 里是**执行身份**，不是依赖坐标：

1. `engine.version` 参与 `engine_fingerprint` 的规范化哈希；运行时校验把 `44.0.0`
   硬编码在拒绝路径里（`v29/wasm/pgagent_wasm/src/trust_chain.rs:441`）。
2. `pgagent_wasm.artifact_build` 的唯一坐标是
   `(logical_artifact_id, engine_fingerprint, compiler_options_digest, cwasm_digest)`，
   且表上有 append-only 触发器（`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:88`）。
   build 行的 fingerprint 与当前 manifest 不一致即 `engine_fingerprint_mismatch`
   （`src/trust_chain.rs:209`）。
3. cwasm 走 `Engine::precompile_component` + `Component::deserialize`
   （`src/runtime.rs:51`），序列化产物与引擎版本及配置绑定。
4. extension 安装 SQL 的 digest 固定在 step 15 的 guard 里；换 extension 版本就要新
   install SQL、新 pinned digest，并更新对应证据。

因此「把 44 换成 52」的实际内容是：新 dylib + 新 runtime manifest + 新 build/
attestation 种子 + 6 个 executor gate 双轮重跑 + 8 个回归 + matrix/ledger 追加。
对 G5 的验收目标，这是纯支出；而旧行不可改写，只能并列成两代。

## 3. 触发条件

任一满足即启动 `engine-v2`；T2 目前已经成立。

| 编号 | 条件 | 现状 |
|---|---|---|
| T1 | 44 命中影响 in-backend 执行路径的安全公告，且 44 不在上游补丁窗口 | 未核实；44 已落后 8 个 release，需按上游 policy 复核 |
| T2 | G6 语言工具链产物在 44 上被 validator/feature 拒绝 | **已发生**：QuickJS 两个变体在 44.0.0 上失败，同字节在 51.0.0 上正常（G6 preflight §2.1）；spike 实测 52 下 5/9 QuickJS 变体在引擎层恢复，4 个 async 变体仍缺 `component-model-async` |
| T3 | G7 需要 host import / resource / async | 未开始；WASI 0.3 async 需要 51+ 的 `component-model-async`（WASI 0.3 研究 §1） |
| T4 | pgrx/PG/Rust 轴被迫移动，44 无法与新图共存 | 未发生；52 的 MSRV 1.98.0 与 Rust 1.99.1 兼容 |

T2 已成立，所以本决策的实质是**排序**：把引擎升级放在 G6 正式实施之前，一次完成；
而不是等 G6 证据也建在 44 上之后再做，导致一次作废两代证据。

## 4. engine-v2 的迁移形状

1. **版本一次到位。** 在 spike 给出的受支持版本中选定一个（当前候选 52.0.1），
   不做 44→51→52 两次跳；每跳一次都要重建一次执行身份。
2. **resolver 同代拆到 `parser-v2`。** spike 实测合法 `fiber` 的 canonical surface 在
   0.263/0.264 下完全相同（payload `6f98b740…`、framed `b7ef464d…`），但 0.263 对
   import-only component 会 panic（`wit-parser 0.263 decoding.rs:1277`），0.264 返回
   结构化 `component_decode_error`。parser coordinate 在 step 14 SQL 里被两处硬编码
   （`sql/schema.sql:43` 的 CHECK 与 `:830` 的 admission 函数），升它必须新增 migration。
   因此 `engine-v2` 保持 resolver 0.263，`parser-v2` 紧随其后、在 G6 前完成 0.264 同代
   升级；两代混用期间 admission 用 0.263 算 surface、engine 用 0.264 做 validate，
   该风险由 D-ENG2-04 记录；0.263 的 panic 由 D-ENG2-05 记录并在 `parser-v2` 关闭。
3. **extension 版本保持 `1.0.0`。** `runtime_manifest.json` 是 `include_str!` 嵌入
   （`src/trust_chain.rs:36`），install SQL 不含引擎版本；换引擎只换 dylib 与 manifest，
   不动 install SQL、control、`G5_EXECUTOR_INSTALL_SQL_SHA256` 与 step 15 guard。
   引擎代际由新 `engine_fingerprint`/`manifest_digest` 表达。升 extversion 需要新
   install SQL + 新 pinned digest + 新 migration 更新 guard，推迟到出现并行安装或
   SQL 变更需求时再裁决。
4. **artifact 换代而不是迁移。** 44 代 build 行保持只读历史；新代重建 cwasm、
   attestation。`step_receipts` 的历史行不重写。spike 已实测 6/6 个 44 cwasm 在 52
   下报 `Module was compiled with incompatible version '44'`，重建是强制的。
   production activation 未启用，catalog 是每次 gate 的 disposable scratch，所以这是
   测试种子换代而非生产数据迁移；parser 不变，admission 与 approval 可复用。
5. **重验。** 6 个 executor gate（budget / firewall / registry / role audit /
   trust chain / G3-G4 integration）+ 8 个 G5 回归 gate，两轮 clean；更新
   conformance matrix 与 deviation ledger（新增条目，不改写旧条目）。
6. **回滚坐标。** 保留 44 的 extension package 与 manifest 作为回滚点；由于目录
   append-only，回滚只需重装 1.0.0 + 44 manifest，旧 build 行仍然有效。
7. **不默认双引擎。** 同一个 PG backend 里长期并存两个 wasmtime 版本会带来双份
   CVE 跟进与双份证据面；spike 未发现 52 无法覆盖的 G5 负例，因此不并存 44。

## 5. 本决策不做什么

- 不把 52 写进 G5 计划，不改架构裁决 D 的结论；G5 的冻结证据保持 44 坐标。
- 不改写 step 14/15 字节、`0006_wasm.sql`、G0 freeze index。
- 不把「52 能跑 JS/TS」当成 G6 gate pass：体积 14.8×、envelope 1.24×、构建不确定性
  仍是独立阻塞，引擎版本只解其中一条。
- 不以调试特性（watchpoint / record-replay）作为 production 理由；生产路径不挂调试器。
- 不通过本文件授权 production activation 或共享 PG prefix 上的安装。

## 6. Spike 结果（2026-12-27）

执行方案 `docs/plans/v29-wasmtime-52-spike-2026-12-27.md`；报告
`docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`；机器可读结果
`v29/.scratch/wasmtime-52-spike/report.json`。判定 **GO**，仅表示 52.0.1 具备
`engine-v2` 候选资格，不是 `engine-v2` 批准，也不产出任何 G5/G6 gate 结论。

| 编号 | 问题 | 结果 |
|---|---|---|
| Q1 | G5 合法 guest 与负例分类是否不变 | **是**。9/9 引擎层向量 reason/entered 与 44 期望一致；`echo` fuel 383→96，属允许的数值变化 |
| Q2 | 52 的 feature 组合能否构建运行 | **是**。`default-features=false` + `runtime,cranelift,component-model` 在 Rust 1.99.1 下可构建可运行；`executor.rs::export_is_step` 需适配 `ComponentExtern.ty` |
| Q3 | parser 是否必须同代 | 合法 `fiber` surface 一致（payload `6f98b740…`、framed `b7ef464d…`）；0.263 对 import-only component panic，0.264 结构化拒绝 → `parser-v2` 同代升级 |
| Q4 | JS/TS 是否解阻 | **仅引擎层**。5/9 QuickJS sync 变体恢复，StarlingMonkey 放宽 table 后可调用；4 个 async 变体仍缺 `component-model-async`；G6 体积/envelope/确定性阻塞未解 |
| Q5 | 44 cwasm 能否复用 | **不能**。6/6 报 `Module was compiled with incompatible version '44'`；52 自产 cwasm 反序列化成功 |

限制：44 baseline 未在本机重跑（对照取 G5 测试与 G6 preflight 记录）；`wasm-tools 1.264`
未验证（host 只有 1.263.0）；S4（PG 内编译/安装/smoke）未执行。GO 覆盖引擎层与构建层，
未覆盖 pgrx packaging。

## 7. 后果

- G6 实施被 `engine-v2` 前置；G6 的 JS/TS 路线裁决与引擎版本裁决合并成一次。
- 在 `engine-v2` 完成前，G6 只能做工具链与 corpus 工作，不能产出基于 44 的正式 gate 证据。
- GO 已成立：`engine-v2` 的目标版本可定为 `52.0.1`。若 packaging 阶段出现 NO-GO，
  回退到 `51.0.x` 并重跑同一判据，不降级为「继续用 44 做 G6」。
- 0.263 resolver 对 import-only component 的 panic 记 D-ENG2-05；`engine-v2` 只记录
  与复核 pgrx panic 边界，`parser-v2` 用 0.264 结构化拒绝关闭它。
- `parser-v2`（resolver 0.264 + migration 17）紧随 `engine-v2`，必须在 G6 前关闭
  0.263/0.264 混合代际；否则 G6 不能基于混合代际产出正式 gate 证据。
- 52 只解除了 G6 的「引擎不能编译/调用」；体积 14.8×、envelope 1.24×、
  StarlingMonkey table 7,712、clean-build 不确定性仍是 G6 自己的阻塞。
