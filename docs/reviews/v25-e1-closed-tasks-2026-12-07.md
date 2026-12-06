# V25 E1 closed tasks — WI-0 bootstrap evidence

日期：2026-12-07

范围：本文件只记录 WI-0 的封闭任务与 crate bootstrap 证据。权威计划仍为 `docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md`。本文件不是 E1 conformance pass_green 证据，不声称 core 逻辑已实现。后续 E1 最终证据见 `docs/reviews/v25-e1-conformance-evidence-2026-12-07.md`。

## 总结判定

| closed task | WI-0 状态 | 说明 |
|---|---|---|
| CT-1 dependency lock | 完成（仅限 WI-0 bootstrap 范围） | `v25/core/Cargo.lock` 已离线生成；直接依赖只有 `sha2 = "=0.10.9"`；lock 中无 serde/async/database/network/provider/wasmtime/V24/V26 dependency。 |
| CT-2 runtime identity object | **E2-only / deferred，未完成** | 计划 §12 明确属 E2；本轮未实施、未声明完成。 |
| CT-3 executable replacement window | **E2-only / deferred，未完成** | 计划 §12 明确属 E2；本轮未实施、未声明完成。 |
| CT-4 harness runner command shape | 完成（文档形状冻结） | 固定命令已写入 `v25/core/README.md`；真实 runner/checker/vectors 仍属后续 E1 lanes。 |
| CT-5 stale reference review | 完成（只读扫描与分类） | 已按计划 §5.6 从仓库根重跑指定命令并分类；未改任何 stale/reference 文档。 |

## WI-0 crate bootstrap

已创建且仅限以下范围：

- `v25/core/Cargo.toml`
- `v25/core/Cargo.lock`
- `v25/core/.gitignore`（忽略 `/target/`）
- `v25/core/README.md`
- `v25/core/src/lib.rs`
- `v25/core/src/types.rs`
- `v25/core/src/strict_json.rs`
- `v25/core/src/digest.rs`
- `v25/core/src/ports.rs`
- `v25/core/src/state.rs`
- `v25/core/src/conformance.rs`
- `v25/core/src/fake.rs`
- `v25/core/src/fake/{ledger,clock,evidence,idle_guard,executor}.rs`
- `v25/core/src/bin/v25_core_conformance.rs`

除 binary 的 fail-closed placeholder `main` 外，模块文件均为空 placeholder；未实现身份/digest/state machine/ports/fakes/checker/vectors/schema/process spawn。当前 `v25_core_conformance` 若被执行，会打印未实现并 exit 2；这不是 conformance 结果。

## CT-1 dependency lock evidence

### Toolchain

只读核验结果：

```text
rustup toolchain list: 1.96.0-aarch64-apple-darwin
rustc +1.96.0 --version: rustc 1.96.0 (ac68faa20 2026-05-25)
cargo +1.96.0 --version: cargo 1.96.0 (30a34c682 2026-05-25)
```

### Lock generation

执行命令（仓库根）：

```bash
CARGO_NET_OFFLINE=true cargo +1.96.0 generate-lockfile --manifest-path v25/core/Cargo.toml --offline
```

结果：exit 0。Cargo 输出：`Locking 10 packages to latest Rust 1.96.0 compatible versions`；因 `sha2` 使用精确版本 `=0.10.9`，Cargo 同时提示存在更新版 `v0.11.0`，但 lock 未选择它。

### 供应链核验方法

核验未访问网络。方法如下：

1. 解析 `v25/core/Cargo.lock` 中每个 registry package 的 `name/version/checksum`。
2. 只读解析本机 Cargo sparse-index cache：`$HOME/.cargo/registry/index/rsproxy.cn-e3de039b2554c837/.cache/...` 中对应 crate 的索引 metadata。
3. 对锁定版本检查 `pubtime`、`cksum`、`yanked`；`cksum` 必须与 lock checksum 完全一致，且不得 yanked。
4. 检查 `$HOME/.cargo/registry/cache/rsproxy.cn-e3de039b2554c837/<name>-<version>.crate` 已存在，证明离线构建输入在本地 cache 中。
5. 核验时刻为 `2026-12-06T17:33:48Z` UTC（本地 `2026-12-07T01:33:48+0800`）；采用保守 cutoff `2026-11-29T00:00:00Z`（比核验时刻早 7 天以上）；所有 `pubtime` 必须不晚于该 cutoff。本次复核输出 `supply_chain_ok True`。

### 锁定依赖与发布时间

| package | version | pubtime (UTC) | 核验结果 |
|---|---:|---|---|
| block-buffer | 0.10.4 | 2023-03-09T02:08:25Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| cfg-if | 1.0.4 | 2025-10-15T08:12:46Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| cpufeatures | 0.2.17 | 2025-01-25T01:35:46Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| crypto-common | 0.1.7 | 2025-11-12T14:20:00Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| digest | 0.10.7 | 2023-05-19T17:11:30Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| generic-array | 0.14.7 | 2023-03-28T00:01:29Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| libc | 0.2.186 | 2026-04-23T20:00:00Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| sha2 | 0.10.9 | 2025-04-30T14:38:09Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| typenum | 1.20.0 | 2026-04-19T03:36:11Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |
| version_check | 0.9.5 | 2024-07-25T23:38:14Z | pubtime_ok, checksum_ok, crate_cached, not_yanked |

`v25-core 0.0.0` 是本地 package，不是 registry dependency。上表 10 个外部 package 全部满足至少 7 天供应链纪律。`libc` 是 `cpufeatures` 的传递依赖；本 crate 未实现 process spawn，也未直接依赖 `libc`。

补充静态扫描：

```bash
rg -n "serde|tokio|async|postgres|sqlx|diesel|rusqlite|mysql|reqwest|hyper|axum|provider|wasmtime|v24|v26" v25/core/Cargo.toml v25/core/Cargo.lock
```

该扫描无命中，包装命令输出 `forbidden_dependency_scan=clean`、exit 0。

## CT-4 harness runner command shape evidence

固定形状已写入 `v25/core/README.md` 的「CT-4：固定 E1 conformance runner 命令形状」一节。文本命令为：

```bash
cargo +1.96.0 run \
  --manifest-path v25/core/Cargo.toml \
  --locked \
  --bin v25_core_conformance -- \
  --milestone E1 \
  --manifest v25/core/conformance/e1_manifest.json \
  --vectors v25/core/vectors/e1_vectors.json \
  --receipt-out v25/core/conformance/e1_receipt.json \
  --coverage-out v25/core/conformance/e1_coverage.json
```

冻结语义：

- 使用 `cargo +1.96.0`、`--locked`、`--bin v25_core_conformance`；
- 显式 `--milestone E1`；
- 显式 conformance manifest、vector、receipt output、coverage output artifact paths；
- receipt `verdict="pass_green"` 且 coverage `verdict="complete"` 才 exit 0；
- malformed input、missing vector、vector failure、infrastructure error、coverage incomplete 或 receipt 非 `pass_green` 均 exit 非零；
- 不使用 pytest。

当前只冻结命令形状；真实 checker、schema、manifest、vectors、receipt/coverage 生成逻辑尚未实现，后续 E1 lanes 不得把当前 placeholder binary 当作 pass_green 证据。

## CT-5 stale reference review

### 指定命令与实际结果

已从仓库根重跑计划 §5.6 指定的完全相同命令：

```bash
rg -n "v25-(execution-host-core|process-backend-contract-v1|rust-control-pump)" -S .
```

结果：exit 0；输出 49 个匹配行，覆盖 23 个文件，其中 `docs/` 16 个、`v25/` 4 个、`v26/` 3 个。

注意：该精确命令没有 `--hidden`/`--no-ignore`，按 ripgrep 默认行为不遍历隐藏路径和 ignore 规则排除的路径，因此本轮精确输出不含 `.egm` hits。未扩大 CT-5 指定扫描命令；补充显式检查确认 `.egm` 内确有旧引用，但它们不属于这次精确命令输出。按计划 §5.6 的分类规则，EGM 报告若出现此类引用，性质是分析/评审记录，不是当前实施依赖。

扫描在本证据文件创建前执行。本文件为登记分类必然引用旧标识符，因此后续重新扫描会出现本文件 self-hits；这些 self-hits 是 CT-5 证据文本，不是 stale dependency，也不属于上述输入命中计数。

### 分类

#### A. 当前下游引用，已指向新设计，允许

| hit | 分类依据 |
|---|---|
| `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md:392` | 当前行文把 process body 依赖指向 `v25-external-execution-core-design-2026-12-06.md`，并明示旧 `v25-execution-host-core` / `v25-process-backend-contract-v1` 已降为历史参考。 |

补充核对：计划 §5.6 提到的同文件 `:122` 当前不再命中该 regex；现文已改为依赖新设计中的 `v25-process-invoke-v1`。`:392` 仍命中只是因为句子显式登记旧名称为历史参考。

#### B. stale references：仍把旧合同/旧 host core 当作当前依赖或候选权威

这些命中与计划 §5.6 登记一致。本轮按路径纪律未修改；清理需要单独 owner/文档线授权。

| hit | stale 表现 |
|---|---|
| `v26/README.md:14-15` | 仍写 v26 只依赖两份实现无关合同 `v25-execution-host-core-2026-12-03.md` 与 `v25-process-backend-contract-v1-2026-12-03.md`。 |
| `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:177` | 仍写 process body 使用 `v25-execution-host-core` 的三态/fencing/deadline/恢复纪律和 `v25-process-backend-contract-v1` 的进程/artifact/wire profile。 |
| `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:229` | 仍写事务外执行遵守候选 `v25-execution-host-core`、process backend 遵守候选 `v25-process-backend-contract-v1`。 |
| `v26/integration-debt.md:62` | 仍以旧 `v25-execution-host-core` 的非目标条文描述当前集成债务边界。 |

#### C. archive/navigation/reference 语义，允许；本轮不改写历史文档

| hit | 分类 |
|---|---|
| `docs/designs/v25-archive-index-2026-12-06.md:19-22` | 明确将 Rust control pump 设计/计划标为 `ARCHIVED`，旧 execution host core/process backend contract 标为 `SUPERSEDED / REFERENCE`。 |
| `docs/designs/v25-external-execution-core-design-2026-12-06.md:5` | 新权威设计的导航句，明确旧文档均为历史参考。 |
| `docs/designs/v25-execution-host-core-2026-12-03.md:5` | 旧候选文档自身状态行；保留历史语义。 |
| `docs/designs/v25-process-backend-contract-v1-2026-12-03.md:5` | 旧候选文档自身状态行；保留历史语义。 |
| `docs/designs/v25-rust-control-pump-2026-11-06.md:7,466` | 旧 Rust control pump 设计内引用配套计划/历史验收；属于 archived 历史文档。 |
| `docs/designs/cordis-multilang-interplugin-2026-12-02.md:5` | r2 前旧版设计中的既有资产叙述；历史版本参考。 |
| `docs/reviews/cordis-multilang-interplugin-review-2026-12-02.md:3` | 对旧版设计的 review 输入列表；历史 review 记录。 |
| `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md:34` | 旧 M0 conformance matrix 的历史验收交叉引用。 |
| `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md:28` | 旧 M0 deviation ledger 的历史验收交叉引用。 |
| `docs/plans/v25-rust-control-pump-2026-11-06.md:7,413,414,420,421,422,458` | archived 旧总计划及其历史收尾工件清单。 |
| `docs/plans/v25-m0-baseline-2026-11-07.md:3,5,631,652,653,654,806,807,819` | archived 旧 M0 baseline 计划及结果工件引用。 |
| `docs/plans/v24-session-control-m4-signoff-2026-11-06.md:139` | v24 signoff 对当时工作区中 v25 文档的历史事实记录。 |
| `docs/plans/v26-exploratory-validation-plan-2026-12-05.md:219` | 明确本计划不实现 L3、process body 留到正式版；不是 WI-0 中新增依赖，保留为历史/计划上下文。 |
| `docs/analysis/v26-native-long-running-agent-oracle-brief-2026-11-17.md:6,43,44,64` | 历史 Oracle brief 对旧 Rust control pump 设计的引用。 |
| `docs/investigations/selfgraph-vs-pg-agent-memory-graph-2026-11-15.md:49` | 历史 investigation 中对旧 v25 交付面范围的引用。 |
| `v25/README.md:9` | 旧 V25 README 的 M0 计划/review 导航；旧工程仅历史参考。 |
| `v25/gate/generate_scenarios.py:102` | 旧 gate/harness 源 manifest 生成逻辑中的历史引用。 |
| `v25/gate/source_manifest.json:13,14,21,22` | 旧 gate/harness manifest 中冻结的历史输入。 |
| `v25/gate/scenarios.json:1` | 旧 gate/harness 生成的单行 scenarios artifact；作为历史 artifact 命中。 |

### CT-5 结论

精确扫描没有发现新的、超出计划 §5.6 已登记类别的当前依赖：`cordis-multilang-interplugin-r2` 已修正为指向新外部执行核心；`v26/README.md`、`v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md`、`v26/integration-debt.md` 仍为 stale references。其余命中保持 archived/superseded/reference/historical-artifact 语义。WI-0 未改写这些文件；E4a 仍需按计划复核 V26 下游引用。

本节分类是后续 E1 coverage matrix `R-OWNER-ISOLATION` notes 的输入；WI-0 不创建 coverage matrix，也不把该 requirement 标记为 covered。

## Rust test evidence

执行命令（仓库根，逐字）：

```bash
cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked
```

结果：exit 0。关键输出：

```text
   Compiling v25-core v0.0.0 (/Users/wxl/Projects/pg-agent/v25/core)
    Finished `test` profile [unoptimized + debuginfo] target(s) in 0.12s
     Running unittests src/lib.rs (v25/core/target/debug/deps/v25_core-2ba414825bf4d1b8)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

     Running unittests src/bin/v25_core_conformance.rs (v25/core/target/debug/deps/v25_core_conformance-138583015fa10446)

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s

   Doc-tests v25_core

running 0 tests

test result: ok. 0 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.00s
```

解释：0 tests 是 WI-0 placeholder 的预期状态，因为本轮禁止实现真实 core 逻辑。该结果只证明 crate skeleton 与 lock 可编译，不证明任何 E1 vector、conformance schema、fake port 或 state machine 正确性。

## 边界确认

- 未修改 authoritative plan。
- 未修改 `v25/process`、`v25/owner`、旧 `v25/tests`/`vectors`/`gate`/`harness`、`v24`、`v26`、contracts、`.loopx` 或无关 dirty files。
- 未 git commit、未 git push。
- 未实现 process spawn；未添加 serde/async/database/network/provider/wasmtime/V24/V26 dependency。
- 测试与代码不调用真实 provider、不打开网络 socket、不连接数据库。
