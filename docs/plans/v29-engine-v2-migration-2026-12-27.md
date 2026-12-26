# V29 engine-v2：Wasmtime 52 迁移实施计划（2026-12-27）

**状态：** 可交给 Orchestrate 的实施计划。本文只规划，不实现；不授权 production
activation，不创建 owner signoff，不修改 frozen SQL。
**基线：** 起草时 `main` / `5c2542d3`；候选分支 `v29/engine-v2` 基于 `f09ab297`。
**仓库：** `/Users/wxl/Projects/pg-agent`。
**上游：**
`docs/designs/v29-engine-version-policy-2026-12-27.md`（决策记录）、
`docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`（spike GO）、
`docs/plans/v29-wasmtime-52-spike-2026-12-27.md`（spike 方案）、
`docs/plans/v29-g5-executor-2026-12-26.md`（G5 executor 计划）、
`docs/designs/v29-g5-executor-architecture-migration-decision-2026-12-26.md`（架构裁决 A–D）。

**与决策记录的关系：** 本计划把决策记录 §4.2 的「resolver 同代」拆成紧随其后的独立
里程碑 `parser-v2`。原因是 parser coordinate 在 step 14 SQL 里被两处硬编码
（`v29/wasm/pgagent_wasm/sql/schema.sql:43` 的 CHECK 与 `:830` 的 admission 函数），
升级它必须新增 migration。`engine-v2` 不承载 DDL 变更；`parser-v2` 必须在 G6 正式
实施前完成。见 §7。

## 0. 怎么执行

按 WP1→WP5 顺序做。下列文件跨 WP 共用，禁止两个 WP 并行改：

- `v29/wasm/pgagent_wasm/Cargo.toml` / `Cargo.lock`
- `v29/wasm/pgagent_wasm/runtime_manifest.json`
- `v29/wasm/pgagent_wasm/src/trust_chain.rs` / `src/executor.rs`
- `v29/tests/test_g5_executor_trust_chain.py`

一个 WP 的 gate 全绿之后才开始下一个。按 `AGENTS.md`，每个 WP 是一个里程碑：
测试全绿、收尾工件更新、按路径 `git add`、提交、推送；若用户当次要求不提交，以用户
指令为准。禁止 `git add -A`；工作区有并发改动，提交前必须 `git status` 逐项确认。

## 1. 现状、边界与不需要做的动作

### 1.1 spike 已确认的事实（只列与迁移有关）

| 事实 | 值/结论 |
|---|---|
| 目标引擎 | `wasmtime =52.0.1`；MSRV 1.98.0（本仓 Rust 1.99.1 不动） |
| feature 组合 | `default-features=false` + `runtime,cranelift,component-model` 仍有效 |
| G5 行为 | 9/9 引擎层向量 reason/entered 不变；`echo` fuel 383→96 |
| cwasm | 44 产物 6/6 报 `incompatible version '44'`，必须重建 |
| 代码适配 | `runtime.rs` / `budget.rs` 不改；`executor.rs::export_is_step` 需读 `ComponentExtern.ty` |
| parser | 52 内部带 `wasmparser 0.264`；admission resolver 仍固定 0.263 |
| JS/TS | 仅引擎层解除 5/9 QuickJS sync 变体；G6 的体积/envelope/确定性仍阻塞 |

### 1.2 坐标变化

| 项 | engine-v2 前 | engine-v2 后 |
|---|---|---|
| wasmtime crate | `=44.0.0` | `=52.0.1` |
| engine_fingerprint | `36389dc8…` | 新值（生成，不手写） |
| manifest_digest | `0d0593ac…` | 新值 |
| compiler_options_digest | `2cef3cf6…` | **不变**（只哈希 compiler.name） |
| resolver binary digest | `d8e1fdac…` | **不变**（parser-v2 才动） |
| parser coordinate | `wasmparser-0.263.0+…` | **不变** |
| extension 版本 | `1.0.0` | **不变** |
| migration 版本 | `1,2,3,4,5,7..16`（6 deferred） | **不变**（不新增 17） |

### 1.3 为什么 parser 不在本里程碑

`step 14` 的 SQL 有两处 0.263 常量：`expected_wit_contracts_parser` 的 CHECK
（`schema.sql:43`）和 admission 函数里的 `unsupported_parser_coordinate` 分支
（`schema.sql:830`）。改 resolver 代际必须新增 migration 版本替换这两处，并移动
unknown probe、改 profile 与 contract 测试。这属于 `parser-v2`，不属于 engine-v2。
engine-v2 接受「resolver 0.263 / engine 内部 0.264」的临时混合代际，并把该风险
写进 deviation；`parser-v2` 必须在 G6 正式实施前关掉它。

### 1.4 为什么 extension 版本保持 1.0.0

`runtime_manifest.json` 通过 `include_str!` 嵌在 dylib 里（`src/trust_chain.rs:36`），
install SQL 不含引擎版本；因此换引擎只换 dylib 与 manifest，不动
`sql/pgagent_wasm--1.0.0.sql`、`pgagent_wasm.control`、`G5_EXECUTOR_INSTALL_SQL_SHA256`
（`v29/migrations.py:5422`）与 step 15 的 guard。升 extversion 需要新 install SQL +
新 pinned digest + 新 migration 更新 guard，成本远大于收益；引擎代际由
`engine_fingerprint` 与 build/attestation 表达。升级 extversion 留到出现并行安装或
SQL 变更需求时再裁决。

### 1.5 不需要做的迁移动作

- **不需要数据迁移**：production activation 未启用，catalog 是每个 gate 的
  disposable scratch；不存在需要保留的生产 build/approval 行。
- **不需要重新 admission**：合法 `fiber` 的 surface digest 仍是 `b7ef464d…`，
  admission 行（parser 0.263、resolver digest `d8e1fdac…`）继续有效。
- **不需要重新 approve**：approval 绑定 admission/surface/parser，不绑 build_id；
  parser 不变，approval 可复用。
- **不需要改 SQL/migration/profile**；若实施中发现必须改，停止并转入 `parser-v2`。

## 2. 目标、非目标、完成定义

### 2.1 目标

在 PostgreSQL 18.4 backend 内，用 `wasmtime 52.0.1` 对新 engine fingerprint 的
`artifact_build` 执行同一条 `pgagent:fiber-core@1.0.0` step；G5 的拒绝分类、预算、
取消、trap、receipt 语义不变；44 代 build/cwasm 被明确拒绝；全部 G5 gate 双轮通过。

### 2.2 非目标

- parser 0.264 / resolver 重 pin / migration 19+（→ `parser-v2`；17 归 G8-S WP1，18 归 G5H H1）。
- G6 语言流水线、JS/TS 准入、G7 host import / async / WASI。
- 改 ceilings、profile、extension 版本、install SQL、`0006_wasm.sql`、G0 freeze。
- production activation、共享 PG prefix 安装、性能优化。
- 44 证据改写；旧 matrix/ledger 行只标 superseded，不编辑原文。

### 2.3 完成定义

同时满足才算 engine-v2 完成：

1. `uv run --frozen python -m v29.migrations accept --profile g5` 两轮 clean scratch
   都打印 `applied=1,2,3,4,5,7,8,…,16` 且 `cleanup=pass`；unknown 17 被拒绝；**没有 17**。
2. `git diff` 对 `sql/schema.sql`、`sql/schema_v2_executor.sql`、`ddl_manifest.json`、
   `executor_ddl_manifest.json`、`v29/migrations.py` 为空；step 14/15/16 digest 不变。
3. `cargo +1.99.1 build --release --locked --offline` 两轮成功；`cargo pgrx package`
   产出新 dylib；隔离 PG 18.4 安装后 `pgagent_wasm_smoke()` 返回 `pgagent_wasm 1.0.0`。
4. 新 `runtime_manifest.json` 的 `engine.version = 52.0.1`，`engine_fingerprint` /
   `manifest_digest` 由脚本重算且与文件一致；`compiler_options_digest` 仍是
   `2cef3cf6…`，`resolver_digest` 仍是 `d8e1fdac…`。
5. `execute_step` 在 backend PID 内对 echo 成功；receipt 记录新 fingerprint；
   用 44 fingerprint 种下的 build 行被 `engine_fingerprint_mismatch` 拒绝；
   44 cwasm 反序列化报 `incompatible version`。
6. 6 个 executor gate + 8 个 G5 回归 gate 两轮 exit 0；admission 计数不因本里程碑
   上升（role audit 允许因测试对象变化而变，需逐项解释）。
7. conformance matrix 与 deviation ledger 追加 engine-v2 段；旧 44 行保留。
8. production activation 仍未启用。

## 3. 执行索引

| WP | Goal | Done when | Key files | Size |
|---|---|---|---|---|
| WP1 | 工具链闭包：52.0.1 可离线锁定、可构建、可 package | 两轮 clean build + package + 隔离安装/smoke | `Cargo.toml`，`Cargo.lock`，`toolchain-v2.lock`（新），`docs/reviews/v29-engine-v2-toolchain-closure.md`（新） | M |
| WP2 | 执行身份换代：manifest、版本常量、API 适配 | trust chain 接受新 manifest；旧 fingerprint 被拒 | `runtime_manifest.json`，`src/trust_chain.rs`，`src/executor.rs`，`test_g5_executor_trust_chain.py` | M |
| WP3 | 执行路径、预算、取消、cwasm 重建 | budget/firewall/g3g4 绿；echo 在 PG 内成功；44 cwasm 被拒 | `test_g5_executor_budget.py`（含 helper pin），`test_g5_executor_firewall.py`，`test_g5_g3_g4_integration.py` | L |
| WP4 | 全量矩阵与收尾工件 | 14 个 gate 两轮全绿；matrix/ledger 追加 | `docs/reviews/v29-g5-conformance-matrix.md`，`docs/reviews/v29-g5-deviation-ledger.md`，`v29/README.md` | L |
| WP5 | 提交与回滚验证 | 按路径提交/推送；回滚坐标可用 | 同 WP1–WP4 的产物 | S |

## 4. WP 细节

### WP1 — 工具链闭包

1. `Cargo.toml`：`wasmtime = { version = "=52.0.1", default-features = false,
   features = ["runtime","cranelift","component-model"] }`；`wasmparser` /
   `wit-parser` 的直接 pin **保持 0.263.0**（resolver 用），52 的传递 0.264 与之并存。
2. 联网只做一次 `cargo fetch` / 首次 build，随后全部 `--locked --offline`；记录
   `network_scope`。`cargo metadata` 若因 Windows-only crate（如 `windows-link`）504
   失败，记 partial；以 `cargo tree` + build 为准。
3. 记录 `cargo tree -i wasmtime` 与 lock 里的 `wasmtime` / `wasmparser` /
   `wit-parser` / cranelift 家族版本；确认没有第二个 wasmtime 版本。
4. 两轮 clean release build；比较二进制大小、符号与行为。**不要声称字节相等**：
   G5 已记录 Mach-O 的私有 target 路径与 `LC_UUID` 会造成差异，按 observed 记录。
5. `cargo pgrx package` 生成后，用 pinned `pgagent_wasm--1.0.0.sql` + control + 新 dylib
   组成 package（G6 packaging 报告已证明这条 staging 路径）。generated SQL 与 pinned SQL
   的差异只是注释行号与参数名，**不要**用 generated 输出覆盖 pinned，也不要因此改
   install SQL digest。
6. 隔离 PG 18.4：initdb、安装、`CREATE EXTENSION pgagent_wasm VERSION '1.0.0'`、
   `SELECT pgagent_wasm_smoke()`。共享 prefix 不写。

**Gate：** 两轮 offline `--locked` build；package；隔离安装/smoke；lock 断言。
**产物：** `toolchain-v2.lock`（事实记录，不改旧 `toolchain.lock`）与
`docs/reviews/v29-engine-v2-toolchain-closure.md`。

### WP2 — 执行身份换代

1. `src/trust_chain.rs:441` 的 `"44.0.0"` 改为 52.0.1（建议提成常量，manifest 检查
   与报告共用）；`src/executor.rs::export_is_step` 适配 `ComponentExtern.ty`。
2. 生成新 `runtime_manifest.json`：只改 `engine.version`，重算
   `engine_fingerprint` 与 `manifest_digest`。必须用与 `trust_chain.rs` 相同的
   canonical JSON + `domain_line` 过程；脚本落 scratch，两轮重算一致，禁止手写 digest。
3. 断言 `compiler_options_digest` 不变（`2cef3cf6…`）；若变，说明 manifest 结构被
   误改，停止。
4. `test_g5_executor_trust_chain.py:440` 的 `engine.version == "44.0.0"` 改为从
   manifest 派生（不要换成另一个硬编码 52，避免下一次迁移再改一遍）。
5. 种一条 44 fingerprint 的 build 行，验证 trust chain 以
   `engine_fingerprint_mismatch` 拒绝；不是 `manifest_digest_mismatch`。

**Gate：** `test_g5_executor_trust_chain.py`、`test_g5_executor_registry.py`；compile
检查；manifest 两轮重算。

### WP3 — 执行路径、预算、取消

1. `test_g5_executor_budget.py:455` 的临时 helper crate 仍 pin `44.0.0`，必须改为
   52.0.1；否则 precompile 出来的 44 cwasm 无法被 52 扩展反序列化。
2. 重跑 9 个引擎层向量（echo / fuel / memory / table / import / unknown /
   input / output / depth），分类必须与 G5 断言逐项相等；fuel 数值变化记录，不改断言。
3. epoch / cancel：spike 记录 spin guest 在 1e9 fuel 下约 327ms 耗尽，1s 的
   wall-clock cancel 赢不了竞态。**只允许调整测试的 fuel 预算或 spin 规模**，让
   `pg_cancel_backend` 在 fuel 耗尽前触发；`57014`、无 ok receipt、backend 存活三条
   断言一个字都不能放松。
4. cwasm：新引擎重建 6 个 guest；用 44 cwasm 做负例，记录
   `incompatible version '44'`；确认 build 行/attestation 用新 fingerprint 追加成功。
5. `test_g5_g3_g4_integration.py` 的关联读路径在新引擎下重跑（238 cases 基线）。

**Gate：** budget / firewall / g3g4 各两轮；echo 经公开 `execute_step` 成功一次。

### WP4 — 全量矩阵与收尾

1. 跑 6 个 executor gate（budget / firewall / registry / role audit / trust chain /
   g3g4）+ 8 个 G5 回归 gate，两轮；记录每轮计数与 exit code。
2. 断言 step 14/15/16 digest 不变；`accept --profile g5` 仍到 16；unknown 17 拒绝。
3. 在 `docs/reviews/v29-g5-conformance-matrix.md` 追加
   `## engine-v2 (Wasmtime 52.0.1)` 段：新 fingerprint、两轮计数、hard/coarse/observed
   标注；旧 44 行不改，只在新段声明 superseded。
4. 在 `docs/reviews/v29-g5-deviation-ledger.md` 追加条目：
   - D-ENG2-01：引擎 44→52，cwasm 必须重建；
   - D-ENG2-02：fuel 数值漂移（echo 383→96），分类不变；
   - D-ENG2-03：cancel 与 fuel 的竞态（测试预算调整，非语义放松）；
   - D-ENG2-04：resolver 0.263 / engine 0.264 混合代际，`parser-v2` 关闭；
   - D-ENG2-05：0.263 对 import-only component 的 panic（pre-existing，`parser-v2` 修）。
5. 更新 `v29/README.md` 的 G5/engine 段落；不改 resolver README（resolver 未变）。

**Gate：** 14 个 gate 两轮 exit 0；digest 断言；profile 断言。

### WP5 — 提交与回滚

1. `git status` 逐项确认；按路径 add：`Cargo.toml`、`Cargo.lock`、
   `runtime_manifest.json`、`src/trust_chain.rs`、`src/executor.rs`、相关 tests、
   `toolchain-v2.lock`、两份 review 文档、`v29/README.md`。
2. 提交信息：`v29: move the G5 wasm engine to wasmtime 52.0.1`；push 按 `AGENTS.md`。
   并发工作区的无关文件不得卷入。
3. 回滚验证：保留 44 的 package + 旧 manifest；重装后 44 build 行仍可执行。
   （在 scratch 做一次，不写共享 prefix。）

## 5. 证据与文件清单

| 文件 | 动作 |
|---|---|
| `v29/wasm/pgagent_wasm/Cargo.toml` / `Cargo.lock` | 改 pin + 重锁 |
| `v29/wasm/pgagent_wasm/runtime_manifest.json` | 新 version + 新 digest |
| `v29/wasm/pgagent_wasm/src/trust_chain.rs` | 版本常量 |
| `v29/wasm/pgagent_wasm/src/executor.rs` | `ComponentExtern.ty` |
| `v29/tests/test_g5_executor_trust_chain.py` | 版本断言改为派生 |
| `v29/tests/test_g5_executor_budget.py` | helper pin + cancel 预算 |
| `v29/tests/test_g5_executor_firewall.py` | 取消时序（如需） |
| `v29/wasm/pgagent_wasm/toolchain-v2.lock` | 新增事实记录 |
| `docs/reviews/v29-engine-v2-toolchain-closure.md` | 新增 |
| `docs/reviews/v29-g5-conformance-matrix.md` | 追加 engine-v2 段 |
| `docs/reviews/v29-g5-deviation-ledger.md` | 追加 D-ENG2-01..05 |
| `v29/README.md` | G5/engine 段更新 |

**不得修改：** `sql/schema.sql`、`sql/schema_v2_executor.sql`、两个 ddl manifest、
`v29/migrations.py`、`resolver/**`、`v26/**`、`0006_wasm.sql`、G0 freeze。

## 6. 风险与停止条件

| 风险 | 处理 |
|---|---|
| API 漂移超出 spike（Config / ResourceLimiter） | 以编译错误为准；只做机械适配，不改预算语义 |
| fuel / 时序漂移 | 只改测试预算与规模；分类与 SQLSTATE 断言不动 |
| lock 解析到更新的传递 crate | 用 `--precise` + `git diff Cargo.lock` 逐项审；不允许第二个 wasmtime |
| manifest digest 手写/漂移 | 脚本生成、两轮一致、`compiler_options_digest` 必须不变 |
| 旧 44 cwasm 残留在 scratch 被误用 | 测试显式重建；负例显式断言 `incompatible version` |
| 并发工作区改动 | 按路径 add；提交前 `git status` 逐项确认 |

**停止条件（任一命中即停，不绕过）：**

- 需要改 step 14/15/16 的 SQL 或新增 migration → 这是 `parser-v2`，不是 engine-v2。
- `compiler_options_digest` 变化。
- G5 任一 reason 分类变化，或 cancel 的 `57014` 语义无法保持。
- `cargo` 无法得到单一 `wasmtime 52.0.1` 的依赖图。
- packaging 必须改 install SQL 或 pinned digest 才能通过。

## 7. parser-v2 交接（不在本里程碑）

`engine-v2` 完成后、G6 正式实施前，必须完成 `parser-v2`：

1. resolver `Cargo.toml` 的 `wasmparser` / `wit-parser` → `=0.264.0`；
   `resolver/build.py` 的 coordinate/版本常量同步；`wasm-tools` 升到 1.264.x 并记录 digest。
2. 新增 migration **19+**：替换 `expected_wit_contracts_parser` CHECK
   （`schema.sql:43`）与 admission 函数的 0.263 常量（`schema.sql:830`），移动
   unknown probe；profile 扩到新版本。17 已归 G8-S WP1、18 已归 G5H H1，
   `parser-v2` 不得占用。
3. 重新固化 resolver binary digest，更新 `resolver_manifest.json`、
   `runtime_manifest.json.resolver_digest`、`expected_contract_manifest.json` 与各测试常量；
   重跑 admission/approval/expected-contract/resolver-pin 四组证据。
4. 用 import-only component 证明 panic 变为 `component_decode_error`（无 rc=101）。
5. 完成前，G6 不能基于 52 + 0.263 的混合代际产出正式 gate 证据；只能做工具链与 corpus。

## 8. 回滚

- 代码回滚：`git revert` 本里程碑提交（不改写历史）。
- 运行回滚：重装 44 package + 旧 `runtime_manifest.json`；44 build 行（若有）仍有效。
  由于 catalog append-only，52 代行保留但不被 44 manifest 接受；这是预期行为。
- 回滚验证只在 disposable scratch 做，不写共享 `pgembed` prefix。
