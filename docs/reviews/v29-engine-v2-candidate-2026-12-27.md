# V29 engine-v2 候选验证报告（2026-12-27）

**状态：** 候选验证。代码在独立 worktree / 分支 `v29/engine-v2`，**未合并 main、
未替换 G5 的 44 生产坐标、未授权 production activation**。本报告不是 gate PASS。
**分支基线：** `f09ab297`。
**工作树：** `/Users/wxl/Projects/pg-agent-engine-v2`（main 工作树保持原样）。
**上游：** `docs/designs/v29-engine-version-policy-2026-12-27.md`、
`docs/plans/v29-engine-v2-migration-2026-12-27.md`、
`docs/reviews/v29-wasmtime-52-spike-2026-12-27.md`。

## 1. 改动

| 文件 | 改动 |
|---|---|
| `v29/wasm/pgagent_wasm/Cargo.toml` | `wasmtime = "=52.0.1"`；解析器直接 pin 保持 `0.263.0` |
| `v29/wasm/pgagent_wasm/Cargo.lock` | 定向 `cargo update -p wasmtime --precise 52.0.1`；cranelift 0.131→0.139、wasmparser/wit-parser 传递 0.246→0.264 |
| `v29/wasm/pgagent_wasm/runtime_manifest.json` | `engine.version = 52.0.1`，新 `engine_fingerprint` / `manifest_digest` |
| `v29/wasm/pgagent_wasm/src/trust_chain.rs` | `ENGINE_VERSION` 常量，替换硬编码 `44.0.0` |
| `v29/wasm/pgagent_wasm/src/executor.rs` | `exports[0].1.ty` 适配 `ComponentExtern` |
| `v29/tests/test_g5_executor_trust_chain.py` | 版本常量；`cargo tree` 断言改为 0.263.0 + 0.264.0（原 `-i wasmparser` 在新图上歧义） |
| `v29/tests/test_g5_executor_budget.py` | cwasm helper crate 从 44.0.0 改为 52.0.1 |
| `v29/wasm/pgagent_wasm/toolchain-v2.lock` | 新增候选事实记录；旧 `toolchain.lock` 未改 |

未改：`sql/schema.sql`、`sql/schema_v2_executor.sql`、两个 ddl manifest、
`v29/migrations.py`、`resolver/**`、extension 版本（仍 `1.0.0`）、profile（仍到 16）。

## 2. 坐标

| 项 | 值 |
|---|---|
| wasmtime | `52.0.1` |
| engine_fingerprint | `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5` |
| manifest_digest | `2837f946f6aeb18f3fe4b0a72eb1afa107a896ee1142aa6b4a0868520461f26d` |
| compiler_options_digest | `2cef3cf6…`（不变，符合预期） |
| resolver_digest | `d8e1fdac…`（不变） |
| install SQL digest | `9373352b…`（不变） |
| dylib | 11,891,472 bytes，`69707a6a…` |

## 3. 验证（全部在 disposable scratch，未写共享 prefix）

Executor gates（两个独立进程轮次）：

| Gate | Round 1 | Round 2 |
|---|---|---|
| `test_g5_executor_budget.py` | 244 exit 0 | 244 exit 0 |
| `test_g5_executor_firewall.py` | 195 exit 0 | 195 exit 0 |
| `test_g5_executor_trust_chain.py` | 111 exit 0 | 111 exit 0 |
| `test_g5_executor_role_audit.py` | 101 exit 0 | 101 exit 0 |
| `test_g5_g3_g4_integration.py` | 238 live exit 0 | 238 live exit 0 |
| `test_g5_executor_registry.py` | 131 live exit 0 | 131 live exit 0 |

G5 回归 gates（单轮，均 exit 0）：

| Gate | Cases |
|---|---|
| `test_g5_cbor_profile.py` | 6814（corpus 199） |
| `test_g5_expected_contract.py` | 20 |
| `test_g5_resolver_pin.py` | 122 |
| `test_g5_registry.py`（admission trust chain） | 79 live |
| `test_g5_admission.py` | 355 live |
| `test_g5_approval.py --live` | 74 live |
| `test_g5_role_audit.py --live`（admission） | 542 live |
| `test_g5_trust_chain_matrix.py --live` | 92 live |

构建：`cargo +1.99.1 build --release --no-default-features --features pg18`，
首次成功 142s；`cargo tree -i wasmtime` 只有 `wasmtime v52.0.1`。

## 4. 适配与发现

1. **API：** `ComponentType::exports` 在 52 返回 `ComponentExtern`，`executor.rs`
   取 `.ty`；`runtime.rs` / `budget.rs` 未改。
2. **两代 parser 并存：** admission resolver 仍是 0.263.0，52 内部是 0.264.0；
   `cargo tree -i wasmparser` 因此歧义，测试改为全树断言两个版本都在。这是
   `parser-v2` 要关闭的临时状态（D-ENG2-04）。
3. **package 命名：** pgrx 安装名是 `pgagent_wasm.dylib`，不是构建产物的
   `libpgagent_wasm.dylib`；手工 staging 时必须改名，否则 registry/budget gate
   报 `package libraries 0`。
4. **两次构建字节不同：** 同源、同大小，但 Mach-O 的 target 路径与 `LC_UUID`
   不同（`69707a6a…` vs `d002af93…`），按 observed 记录，不声称字节复现。
5. **镜像 504：** 首次 online build 多次遇到 rsproxy 504，重试后拉齐；不影响
   代码与 lock 语义。
6. **fresh worktree 缺 scratch fixture：** `test_g5_resolver_pin.py` 依赖
   `v29/.scratch/g5-spikes/dig-surface/{corpus,oracle}`；fresh worktree 需从既有
   scratch 复制这两个目录，否则 oracle 子进程不存在。不是代码问题。

## 5. 未完成

- conformance matrix / deviation ledger 的 engine-v2 段（本报告先承载结果，避免改 G5 历史文件）。
- `v29/README.md` 更新。
- `parser-v2`（resolver 0.264 + migration 17）。
- main 合并、push、production activation。

## 6. 回滚

main 工作树未改动；删除分支/worktree 即回到 44 坐标。候选 tree 内回滚只需
`git checkout -- .`。生产安装路径未触碰。
