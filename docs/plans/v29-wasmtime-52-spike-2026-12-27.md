# V29 Wasmtime 52 Spike 执行方案（2026-12-27）

**状态：** 可执行的调查 spike。不是 gate，不产生 PASS，不授权 production activation，
不修改任何 frozen 坐标。
**基线：** `main` / `08e9e5b8`。
**决策上游：** `docs/designs/v29-engine-version-policy-2026-12-27.md`。
**目标：** 在把引擎线从 `wasmtime 44.0.0` 换到 `52.0.x` 之前，量化四件事：
G5 合法/非法 guest 的行为漂移、构建可行性、admission resolver 的同代耦合、
以及 52 是否真正解开 G6 的 JS/TS 阻塞。

## 0. 要回答的问题

| 编号 | 问题 | 判据 |
|---|---|---|
| Q1 | 52.0.1 是否接受 G5 的全部合法 guest，负例 reason 分类是否不变 | 分类逐项相等；fuel 数值可变 |
| Q2 | 52 下 `default-features=false` + `runtime,cranelift,component-model` 是否仍可构建 | 编译 + 运行成功 |
| Q3 | 52 传递的 `wasmparser 0.264` 与 admission 的 `0.263` 是否产生 surface 差异 | 同一 component 的 surface/validate 结论一致 |
| Q4 | G6 preflight 里被 44 拒绝的 QuickJS 变体，在 52 上是否 validate/instantiate/调用成功 | 至少一个变体从失败转成功 |
| Q5 | 44 产出的 cwasm 是否确定不能被 52 反序列化（重建是否强制） | 反序列化报错，或明确记录不适用 |

## 1. 已核事实（执行者先复核，再往下走）

- registry index（本地缓存）有 `52.0.0` / `52.0.1`，均未 yanked；
  `52.0.1` 的 `rust_version = 1.98.0`，低于本仓固定的 Rust `1.99.1`。
- `52.0.1` 依赖 `wasmparser ^0.264.0`（非 optional）、`wit-parser ^0.264.0`（optional）、
  cranelift 家族 `=52.0.1`。
- 本机 crate cache 没有 52 归档；已解压源码只有 `44.0.0 / 48.0.7 / 51.0.0 / 51.0.2`。
  构建 52 需要一次 registry 拉取（rsproxy 可达，2026-12-27 实测 HTTP 200）。
- 本机 CLI 是 `wasmtime 51.0.0`，`wasm-tools 1.263.0`；CLI 不代表 52。
- 关键只读输入已保留：
  - G5 guest 组件：`v29/.scratch/g6-preflight/packaging/round-1/redirect/g5-executor-wp4/guests/`
    （`echo/fuel/memory/table/import/unknown` 的 `.component.wasm` 与 `.wat`）；
  - G6 JS 产物：`v29/.scratch/g6-preflight/js/explore/out-js-qjs-*.wasm`（约 1 MB 级）；
  - 证据摘要：`v29/.scratch/g6-preflight/js/evidence/*.json`。

## 2. 硬约束

1. **写集只有两处：** `v29/.scratch/wasmtime-52-spike/**`（已被 gitignore）和
   新报告 `docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`。不得修改任何 tracked
   文件（`Cargo.toml` / `Cargo.lock` / `runtime_manifest.json` / SQL / tests / docs 既有条目）。
2. **不 commit、不 push、不 `git add`。** 结束时 `git status --short` 只应出现新报告
   （以及本方案与决策记录，如果尚未提交）。
3. **网络范围：** 只允许 cargo 从已配置的 rsproxy 拉取依赖（`cargo fetch` / build）。
   不调用任何 provider、不访问业务服务、不下载无关资源。每条联网命令记录到报告。
4. **PG：** 默认不连任何数据库。如果要跑可选的 S4，只能用 `v29/.scratch/` 下的
   disposable 集群；禁止写共享 `pgembed` prefix，禁止连生产/共享实例。
5. **fail-closed：** 缺依赖、缺工具、缺产物、编译失败都必须原样记录为
   `toolchain_missing` / `build_failed` / `input_absent` / `not_run`，不得推测结果，
   不得把未跑写成通过。
6. **不改 G5 证据：** step 14/15 digest、admission 计数、conformance matrix、
   deviation ledger 都只读；本次不产出任何 gate 结论。

## 3. 阶段

### S0 — 依赖闭包与 feature 复核（20 分钟）

在 `v29/.scratch/wasmtime-52-spike/harness/` 建一个独立 bin crate：

```toml
[package]
name = "wasmtime52-spike"
version = "0.1.0"
edition = "2024"

[dependencies]
wasmtime = { version = "=52.0.1", default-features = false,
             features = ["runtime", "cranelift", "component-model"] }
```

用 `cargo +1.99.1`（或 `RUSTUP_TOOLCHAIN=1.99.1`）执行：

```bash
cargo metadata --format-version 1 > meta.json
cargo tree --locked > tree.txt      # 第一次会生成 lock；记录 lock 里 wasmparser 版本
cargo build --release               # 记录耗时、结束码
```

记录：新增/删除的包、`wasmparser`/`wit-parser`/`cranelift-*` 的精确版本、feature 是否
被接受（若 `component-model` 改名或拆分，记录正确组合）、`rustc --version`。
如果 `component-model` 在 52 中拆出 async 子 feature，只记录，不启用 async。

### S1 — G5 向量在 52 上的行为（60 分钟）

**保真优先：** 不要重新实现 Config。把
`v29/wasm/pgagent_wasm/src/runtime.rs` 原样复制进 harness（该文件注明不依赖 pgrx，
就是给 scratch helper 用的），`budget.rs` 的 limiter 部分按需复制；调用约定从
`src/executor.rs` 抄（`component::Linker` + typed func），不要自创。

guest 直接用保留产物：

```
v29/.scratch/g6-preflight/packaging/round-1/redirect/g5-executor-wp4/guests/
```

先 `wasm-tools 1.263.0 validate --features component-model` 逐个确认，再跑：
`echo`、`fuel`、`memory`、`table`、`import`、`unknown`。期望分类从
`v29/tests/test_g5_executor_budget.py` 的 `refused(...)` 断言提取（先读，再跑），
不要凭记忆。每个向量记录：`entered`、reason 字符串、trap 文本首行、
fuel 消耗（若可读）、实例化是否成功。

再加两条：

- **epoch/cancel**：spin guest + 1 秒 epoch deadline，从另一线程 tick；记录
  trap/interrupt 分类，和 44 的 `QUERY_CANCELED` 语义对照（只看引擎层，不看 PG）。
- **cwasm（Q5）**：同目录已有 44 代预编译产物
  （`echo.cwasm` / `fuel.cwasm` / `memory.cwasm` / `table.cwasm` / `import.cwasm` /
  `unknown.cwasm`）。直接用 52 `Component::deserialize` 打开 `echo.cwasm`，记录
  成功或错误文本；再用 52 自己的 `precompile_component` 产出并反序列化一次作为对照。
  该步骤不依赖额外构建。

### S2 — G6 JS/TS 探针（30 分钟）

对 `v29/.scratch/g6-preflight/js/explore/` 下的 `out-js-qjs*.wasm` 逐个：
`validate` → `Component::new` → 空 Linker 实例化 → 调 `step(b"v29")`。
记录每一步的失败点与错误文本。默认 ceilings 先按 G5（16 MiB / 1024 表）跑；
只有在实例化明确因限额失败时才放宽，并单独标注「放宽后结果」，避免把额度问题和
引擎能力混在一起。

对照 G6 preflight 已记录的 44 失败模式（validator/feature 问题、StarlingMonkey
`cabi_realloc` trap）。结论只写「52 上是否复现/是否解除」，不重判 G6 的
体积/envelope/确定性阻塞。

### S3 — 报告（20 分钟）

写 `docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`，中文，含：

1. 结论：Q1–Q5 逐项回答 + `GO` / `CONDITIONAL` / `NO-GO`；
2. 事实表：版本、MSRV、lock 里的 parser 版本、构建耗时、二进制大小；
3. 漂移表：每个 G5 向量 `44 期望 → 52 实测`；
4. JS 探针表：每个变体 `44 → 52`；
5. 迁移含义：resolver 是否必须同代、cwasm 是否强制重建、extension 版本建议；
6. 附录：全部命令、退出码、日志路径、报告 JSON 路径。

同时在 `v29/.scratch/wasmtime-52-spike/report.json` 落一份机器可读结果
（每个向量一条记录：name / expected / actual / entered / reason / fuel / error）。

### S4 — 可选：PG 内构建烟测（45 分钟，超时即止）

只做「能编译、能装、能 smoke」，不做完整 trust chain：

1. 复制 `v29/wasm/pgagent_wasm` 到 scratch（**不动原树**），pin 改 52.0.1；
2. `trust_chain.rs` 里硬编码的 `"44.0.0"` 在副本中改成 `"52.0.1"`，并明确标注这是
   spike 副本、不是迁移方案；
3. `cargo pgrx package`（沿用 `CLANG_NO_DEFAULT_CONFIG=1`、`RUSTFLAGS=-Clink-arg=-Wl,-undefined,dynamic_lookup`、
   `PGRX_PG_CONFIG_PATH=<PG18.4 pg_config>`、私有 `CARGO_TARGET_DIR`）；
4. 在 `v29/.scratch/` 建 disposable PG 18.4 集群，装扩展，跑 `pgagent_wasm_smoke()`。

如果 packaging 因 pinned install SQL digest 或 manifest 校验失败，记录失败点即止，
不要为了通过而改 SQL 或放宽 guard。

## 4. 判定

| 判定 | 条件 |
|---|---|
| **GO** | Q2 成立；Q1 全部向量分类与 44 期望一致（fuel 数值变化允许）；Q4 至少一个 QuickJS 变体由失败转成功 |
| **CONDITIONAL** | Q1/Q2 成立，但 Q4 无变化 → 引擎升级仍应做（T1/T3），但不能宣称解开 G6 JS/TS |
| **NO-GO** | 任一 G5 合法 guest 被拒、reason 分类改变（如 `memory_exceeded` → `trap`）、或依赖闭包无法构建 |

判定为 GO 也不等于 `engine-v2` 获批；它只提供迁移里程碑的输入。

## 5. 时间盒与 partial

S0 20m / S1 60m / S2 30m / S3 20m / S4 45m。任一阶段超时，记录 `partial` 与已完成
部分，继续下一阶段；不要为了跑完而跳步或伪造数据。构建失败时保留完整 stderr 尾部
（≤ 200 行）到 scratch 日志。

## 6. 非目标

- 不做完整 G5 gate 重跑，不改 `runtime_manifest.json`，不产出 `engine-v2` 迁移方案。
- 不评估 51；只在报告里注明「51.0.0 是已知可用的中间坐标」。
- 不评估 Swift 工具链；Swift 属于 G6 语言准入，另行立项。
- 不评估 52 的调试特性（watchpoint / record-replay）；它们不在生产路径上。
