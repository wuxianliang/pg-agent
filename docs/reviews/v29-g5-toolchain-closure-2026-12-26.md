# V29 G5 WP1 工具链闭包验证报告（2026-12-26）

**结论：WP1 工具链闭包已达成（`wp1_toolchain_closure_complete`）。**
基线 HEAD `8d7e9eb926646b19dd2c366013bc370d7db38790`；crate root `v29/wasm/pgagent_wasm/`；目标 PG 18.4。

本报告记录本地离线验证与一次经授权的 `cargo fetch --locked` 依赖获取。固定 pin 为 Rust 1.99.1、cargo-pgrx 0.20.1、pgrx `=0.20.1`、pgrx-pg-sys `=0.20.1`、Wasmtime `=44.0.0`、PostgreSQL 18.4；没有回退 0.19.1，没有混用 CLI/crate，没有使用默认 nightly。网络仅用于补齐锁定依赖的 `.crate` archive（registry `rsproxy-sparse`），没有调用真实 provider 或业务网络；fetch 之后的所有验证均以完全离线模式执行。没有 commit/push，没有创建 owner signoff / activation record。

## 1. 结果摘要

| 项目 | 结果 |
|---|---|
| Rust / cargo | 1.99.1 可用（显式 `+1.99.1`） |
| cargo-pgrx | 0.20.1 可用 |
| PG server / headers / pg_config | 18.4，`server_version_num=180004`，同一 pgembed 安装 |
| pgrx / pgrx-pg-sys | 0.20.1；源码与 `.crate` archive 均存在 |
| Wasmtime | 44.0.0；源码与 `.crate` archive 均存在 |
| wasmparser / wit-parser | 0.263.0 与 0.246.2；源码与 `.crate` archive 均存在 |
| 依赖获取 | `cargo +1.99.1 fetch --locked -v` exit 0；补齐 93 个 `.crate` archive（246 → 339）；`Cargo.lock` 版本与 hash 未变 |
| 离线解析 | `metadata --locked --offline` exit 0；`tree --locked --offline` exit 0 |
| release build | exit 0（首次因 Homebrew clang 默认配置失败，设置 `CLANG_NO_DEFAULT_CONFIG=1` 后成功） |
| `cargo pgrx package` | exit 0；生成 PG 18.4 control / SQL / dylib |
| PG 18.4 安装/加载 | 在隔离 PG 18.4 副本中 `CREATE EXTENSION pgagent_wasm VERSION '1.0.0'` exit 0；smoke 返回 `pgagent_wasm 1.0.0` |
| 两轮 clean build | 两轮均在 `cargo clean` 后构建；dylib SHA-256 均为 `c2a377d4b6b9290988985d7ab579c87b6dd41ca63c6330e6587cd99b80400db0`，一致 |
| WP1 工具链闭包 | **已达成**；无剩余 WP1 工具链阻塞 |

## 2. 本次写入文件

写入严格限定在任务允许的路径内。未修改 `v29/wasm/pgagent_wasm/sql/**`、`admission.py`、`approval.py`、`migrations.py`、`ddl_manifest.json`、`expected_contract_manifest.json`、`contracts/**`、`v29/tests/**`、`v26/**`、G0 文件、`uv.lock`、`docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` 或其他 G5 前置/Executor 文件。

| 文件 | SHA-256 | 说明 |
|---|---|---|
| `v29/wasm/pgagent_wasm/Cargo.toml` | `6e046cef6bf228345861d881aa349aee394077f7f42975138414cc3b9a8c6ff5` | 最小 pgrx extension manifest；pin pgrx 0.20.1 / Wasmtime 44.0.0 / wasmparser 0.263.0 / wit-parser 0.263.0 |
| `v29/wasm/pgagent_wasm/Cargo.lock` | `5b2239b933f80e95d9cf77bf315b338d082d6288f9802777554b50b1c35710b5` | 仅由离线解析生成；lockfile v4；181 个包（180 registry + 本地 `pgagent_wasm`）；fetch 未改变其版本或 hash |
| `v29/wasm/pgagent_wasm/rust-toolchain.toml` | `5a7b7b624394e3ece3fb4c9e0391aa400eeebf7a7a1efd18e74c5b68b71cd65e` | `channel = "1.99.1"` |
| `v29/wasm/pgagent_wasm/pgagent_wasm.control` | `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` | extension 1.0.0；`relocatable = false`、`trusted = false`、`superuser = true` |
| `v29/wasm/pgagent_wasm/src/lib.rs` | `11a566b392ed79cca58719f1e92ef4272b5456f2743c4a4b7d182e35004f2015` | 仅 `pg_module_magic!()` + `pgagent_wasm_smoke()`；无 executor/trust chain/admission 逻辑 |
| `v29/wasm/pgagent_wasm/toolchain.lock` | `5fff25de1df9b917d5ee14aea3239ed8b93f39a472a21cb8135f0fa641f1afdc` | 最终工具链事实、fetch 记录、命令退出码、构建/打包/安装结果、两轮 clean build digest |
| `docs/reviews/v29-g5-toolchain-closure-2026-12-26.md` | 本文件 | 验证报告 |

证据日志位于 `v29/.scratch/g5-toolchain-closure/logs/`（gitignored）；构建产物副本位于 `v29/.scratch/g5-toolchain-closure/artifacts/`；隔离 PG 18.4 副本位于 `v29/.scratch/g5-toolchain-closure/pg-isolated/`。本次未创建 crate-local `target/` 或 `.cargo/`。

审计说明：验证期间 crate 目录出现并行工作产生的文件（如 `resolver/`、`resolver_manifest.json`；时间戳晚于本任务开始，不在本任务写入清单内，非本次创建）；本任务未触碰它们。仓库其他路径（如 `docs/designs/v29-g0/**`、`uv.lock`）在同一时段也出现并行工作改动，本任务未写入这些路径。

## 3. 实际版本与路径

| 组件 | 版本 | 路径 / 说明 | 摘要或校验 |
|---|---|---|---|
| Rust | 1.99.1 | `rustc +1.99.1 --version` → `rustc 1.99.1 (58cf8f9c3 2026-10-13)`；toolchain `1.99.1-aarch64-apple-darwin` | rustc sha256 `1ba7bb8e273bd64125f4048d2ecce530e0a6470e565ab1b3aecf0b82b532f7b1` |
| Cargo | 1.99.1 | `cargo +1.99.1 --version` → `cargo 1.99.1 (5f94df478 2026-08-27)` | cargo sha256 `6d576d8058f8ca643e8fce55b64ee3c614ba64c9da2e536bae843e6a2e1f3951` |
| 默认 toolchain | nightly | `rustup toolchain list` 默认 `nightly-aarch64-apple-darwin`；**未使用**；crate 由 `rust-toolchain.toml` 和 `+1.99.1` 固定 | — |
| cargo-pgrx | 0.20.1 | `/Users/wxl/.cargo/bin/cargo-pgrx`；`cargo-pgrx --version` → `cargo 0.20.1`；`cargo pgrx --version` → `cargo-pgrx 0.20.1` | sha256 `eb2b84ff4ce43ccac23e59b6b6b6d209b297d642fae94ed8ecc81d036bc38252` |
| pgrx | 0.20.1 | `~/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/pgrx-0.20.1`；edition 2024，`rust-version = "1.99.1"` | Cargo.lock checksum / `.crate` sha256 `7a5eeb31982060535c8db4728ae2ee22cad62c07431a5cb5659be36b465ee488` |
| pgrx-pg-sys | 0.20.1 | `~/.cargo/registry/src/.../pgrx-pg-sys-0.20.1`；由 pgrx 的精确依赖 `=0.20.1` 锁定 | Cargo.lock checksum / `.crate` sha256 `13c20b908caf1794a32306756e7a5a38a5a9c586efdec6d0a6bcbe6eb0782ad9` |
| pgrx 家族其余 crate | 0.20.1 | pgrx-macros / pgrx-bindgen / pgrx-c-macros / pgrx-pg-config / pgrx-sql-entity-graph 源码与 `.crate` archive 均存在 | 详见 `toolchain.lock` |
| Wasmtime | 44.0.0 | `~/.cargo/registry/src/.../wasmtime-44.0.0`；请求 features `runtime`、`cranelift`、`component-model`，`default-features = false` | Cargo.lock checksum / `.crate` sha256 `fca3f777dfb4db45915f95eeb25cac7f2eeb268797a27e5eb78b072618135c7f` |
| wasmparser | 0.263.0 | admission resolver 直接 pin；源码与 `.crate` archive 均存在 | checksum `4f5fa0a054ae153606df820eb0a84213e28cda41bbe04ba2628e71b6ba100fcb` |
| wit-parser | 0.263.0 | admission resolver 直接 pin；源码与 `.crate` archive 均存在 | checksum `874d6ce9db4261cb66980ab14f3da066b24292497b6f46f988c0d1b9b27913f3` |
| wasm-tools | 1.263.0 | `/opt/homebrew/bin/wasm-tools` | sha256 `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| PostgreSQL | 18.4 | `pg_config` `/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config`；`server_version_num=180004` | pg_config sha256 `d0b3a642d171afd0f162fd3a52cf19b4e0508d8812ef42f14d9456f198d731fd` |
| PG server binary | 18.4 | `.../pginstall/bin/postgres`；`postgres (PostgreSQL) 18.4` | sha256 `e1bc0d7014c5a39d45e0432fd22658d1582eb993335bcaf10447cd484a859808` |
| PG headers | 18.4 | `.../pginstall/include/postgresql/server`；`pg_config.h` 中 `PG_VERSION_NUM 180004` | `pg_config.h` sha256 `b67b162a6cf2e2b2903a478308185bdc492e6364700762cd92286f1044e19a56` |
| pgrx 配置 | — | `~/.pgrx/config.toml` 已注册 `pg18 = ".../pg_config"`；`cargo pgrx info version pg18` → `18.4` | 无需 `cargo pgrx init` |

## 4. 依赖获取记录（仅 cargo fetch）

授权范围仅为锁定依赖的 registry 获取。实际执行：

```text
CARGO_NET_OFFLINE=false RUSTUP_TOOLCHAIN=1.99.1 \
  cargo +1.99.1 fetch --locked -v
```

| 项目 | 结果 |
|---|---|
| 退出码 | 0 |
| 来源 | registry `rsproxy-sparse`（`~/.cargo/config.toml` 既有 source replacement） |
| 下载数量 | 93 个唯一包（`Downloaded ... (registry rsproxy-sparse)` 93 行） |
| `.crate` archive 数量 | 246 → 339（+93） |
| `Cargo.lock` SHA-256 前 | `5b2239b933f80e95d9cf77bf315b338d082d6288f9802777554b50b1c35710b5` |
| `Cargo.lock` SHA-256 后 | `5b2239b933f80e95d9cf77bf315b338d082d6288f9802777554b50b1c35710b5`（未改变） |
| 后续离线确认 | `cargo +1.99.1 fetch --locked --offline` exit 0 |
| 范围 | 仅依赖获取；未访问真实 provider/业务网络；未引入 pgrx 0.19.1；未修改 `Cargo.toml` 或锁定版本 |

下载的 93 个 `.crate` 经 Cargo 校验，sha256 与 `Cargo.lock` checksum 一致（例如 pgrx `7a5eeb31…`、pgrx-pg-sys `13c20b90…`、wasmtime `fca3f777…`、bindgen `787ef8ef…`、wasmparser 0.263.0 `4f5fa0a0…`、wit-parser 0.263.0 `874d6ce9…`）。

## 5. 离线验证命令与退出码

除 fetch 外，以下命令均在 `v29/wasm/pgagent_wasm/` 下执行，环境为 `CARGO_NET_OFFLINE=true`、`RUSTUP_TOOLCHAIN=1.99.1`、`CARGO_TARGET_DIR=v29/.scratch/g5-toolchain-closure/target`；构建/打包另设 `PGRX_PG_CONFIG_PATH=<PG18.4 pg_config>`、`RUSTFLAGS="-Clink-arg=-Wl,-undefined,dynamic_lookup"`、`CLANG_NO_DEFAULT_CONFIG=1`。完整 stdout/stderr 见 `v29/.scratch/g5-toolchain-closure/logs/`。

| 命令 | 退出码 | 结果 |
|---|---|---|
| `cargo +1.99.1 fetch --locked --offline` | 0 | 无缺失依赖；离线闭包检查通过 |
| `cargo +1.99.1 metadata --locked --offline --format-version 1` | 0 | 解析 manifest 与依赖图成功；`pgagent_wasm 1.0.0`，`cdylib`，features `default=["pg18"]`、`pg18=["pgrx/pg18"]` |
| `cargo +1.99.1 tree --locked --offline` | 0 | 依赖树输出 390 行；pgrx 0.20.1 / pgrx-pg-sys 0.20.1 / wasmtime 44.0.0 / wasmparser 0.263.0 与 0.246.2 均在 |
| `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18`（首次，无 `CLANG_NO_DEFAULT_CONFIG`） | **101** | `pgrx-pg-sys` build script 拒绝 Homebrew clang 23.1.6 默认配置；设置 `CLANG_NO_DEFAULT_CONFIG=1` 后解决 |
| `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18`（成功） | 0 | 1m39s；`libpgagent_wasm.dylib` sha256 `c2a377d4b6b9290988985d7ab579c87b6dd41ca63c6330e6587cd99b80400db0` |
| `cargo +1.99.1 clean`（clean build 1 前） | 0 | 清除私有 staging target |
| `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18`（clean build 1） | 0 | 2m37s；dylib sha256 `c2a377d4…` |
| `cargo +1.99.1 clean`（clean build 2 前） | 0 | 再次清除私有 staging target |
| `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18`（clean build 2） | 0 | 2m48s；dylib sha256 `c2a377d4…`（一致） |
| `cargo +1.99.1 pgrx package --pg-config <PG18.4 pg_config> --cargo "--offline --locked" --no-default-features --features pg18 --out-dir v29/.scratch/g5-toolchain-closure/package` | 0 | 生成 control / SQL / `pgagent_wasm.dylib`；dylib sha256 `c2a377d4…` |
| isolated PG 18.4 `initdb` / `pg_ctl start` | 0 | 隔离 prefix 与 PGDATA 启动成功；`dynamic_library_path=$libdir` |
| `CREATE EXTENSION pgagent_wasm VERSION '1.0.0';` + state + `SELECT pgagent_wasm_smoke();` | 0 | `pgagent_wasm\|1.0.0\|public`；smoke `pgagent_wasm 1.0.0`；`probin=$libdir/pgagent_wasm`、`prosrc=pgagent_wasm_smoke_wrapper` |
| `DROP EXTENSION pgagent_wasm; CREATE SCHEMA pgagent_wasm; CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0';` + `SELECT pgagent_wasm.pgagent_wasm_smoke();` | 0 | `pgagent_wasm\|1.0.0\|pgagent_wasm`；smoke `pgagent_wasm 1.0.0` |
| `pg_ctl stop`（隔离集群） | 0 | 已停止；无 server 运行；原共享 PG prefix 无 `pgagent_wasm` 文件 |

## 6. 离线依赖闭包状态

- 活动 Cargo registry：`~/.cargo/registry`，source 替换为 rsproxy sparse index（`~/.cargo/config.toml` 既有配置；未修改）。
- 当前缓存统计：845 个已解压源码目录、339 个 `.crate` archive、610 个 index entry。
- 锁定的 180 个 registry 包：**0 个缺 `.crate` archive，0 个缺已解压源码**；全部 180 个 archive 与 `Cargo.lock` checksum 一致（Cargo 在 fetch/构建时校验）。
- `Cargo.lock` 未改变：SHA-256 仍为 `5b2239b933f80e95d9cf77bf315b338d082d6288f9802777554b50b1c35710b5`；其中仍无 pgrx 0.19.1、无 wasmtime 51。
- 补齐前状态（历史证据）：曾缺 93 个 `.crate` archive，首个阻塞项为 `bindgen 0.73.2`；其中 14 个还缺已解压源码。完整清单见 Appendix A/B；所有 93 个已由授权 fetch 从 `rsproxy-sparse` 补齐。
- `wasmparser 0.263.0` / `wit-parser 0.263.0`（admission resolver 直接 pin）与 Wasmtime 的传递依赖 `wasmparser 0.246.2` / `wit-parser 0.246.2` 均完整；两套 parser 版本在 `Cargo.lock` 中并存，符合设计裁决。
- **结论：离线依赖闭包完整。**

## 7. 构建、打包与安装结果

### 7.1 两轮 clean build

- clean build 1：`cargo +1.99.1 clean` 后执行 release build，exit 0，耗时 2m37s；`libpgagent_wasm.dylib` SHA-256 `c2a377d4b6b9290988985d7ab579c87b6dd41ca63c6330e6587cd99b80400db0`。
- clean build 2：再次 `cargo +1.99.1 clean` 后执行 release build，exit 0，耗时 2m48s；dylib SHA-256 同上。
- 另有首次成功 release build（1m39s）也得到相同 SHA-256；其前一次尝试在 `pgrx-pg-sys` 处因 clang 默认配置失败，随后通过环境变量修复。
- **两轮 clean build 的 binary digest 一致。**

### 7.2 打包

- `cargo +1.99.1 pgrx package` exit 0。
- package 产物（镜像 PG prefix 布局）：
  - `pgagent_wasm.control` sha256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`
  - `pgagent_wasm--1.0.0.sql` sha256 `4e8c29aff2837b33b8af61f451831849e4e67155a26da0eafdcb65c4c1dd76ba`
  - `pgagent_wasm.dylib` sha256 `c2a377d4b6b9290988985d7ab579c87b6dd41ca63c6330e6587cd99b80400db0`
- pgrx 发现并生成 1 个 SQL entity：`pgagent_wasm_smoke()`（`RETURNS TEXT`，`LANGUAGE c`，`MODULE_PATHNAME`，`pgagent_wasm_smoke_wrapper`）。

### 7.3 隔离 PG 18.4 安装/加载

- 将原 pgembed `pginstall`（163 MB）复制到 `v29/.scratch/g5-toolchain-closure/pg-isolated/pginstall`；复制后的 `pg_config` 报告隔离 prefix 的 bindir / pkglibdir / sharedir。
- 仅将 package 中的 control、SQL、dylib 复制进隔离 prefix 的 `share/postgresql/extension/` 与 `lib/postgresql/`；原共享 prefix 未被写入（安装前后均无 `pgagent_wasm*` 文件）。
- 隔离 PGDATA 位于 `v29/.scratch/g5-toolchain-closure/pg-isolated/pgdata`；Unix socket 位于同目录 `sock/`；端口 55433；`listen_addresses=''`。
- 验证结果：
  - `CREATE EXTENSION pgagent_wasm VERSION '1.0.0';` exit 0；`pg_extension` 状态 `pgagent_wasm|1.0.0|public`。
  - `SELECT pgagent_wasm_smoke();` exit 0 → `pgagent_wasm 1.0.0`；`pg_proc` 显示 `probin=$libdir/pgagent_wasm`、`prosrc=pgagent_wasm_smoke_wrapper`。
  - 设计形态：`CREATE SCHEMA pgagent_wasm; CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0';` exit 0；状态 `pgagent_wasm|1.0.0|pgagent_wasm`；`SELECT pgagent_wasm.pgagent_wasm_smoke();` exit 0 → `pgagent_wasm 1.0.0`。
  - `SHOW dynamic_library_path` → `$libdir`；`SHOW data_directory` → 隔离 PGDATA。
  - 集群已停止；原共享 prefix 仍干净。

## 8. 构建环境要求

以下环境变量均已在成功的构建/打包命令中实际使用；没有写入不在写集内的 `.cargo/config.toml`：

| 变量 | 值 | 原因 |
|---|---|---|
| `RUSTFLAGS` | `-Clink-arg=-Wl,-undefined,dynamic_lookup` | macOS cdylib 需要动态解析 PostgreSQL 符号；pgrx 0.20.1 模板通常写入 `.cargo/config.toml`，本任务写集不包含该文件，故用环境变量提供 |
| `CLANG_NO_DEFAULT_CONFIG` | `1` | Homebrew clang 23.1.6 会加载默认配置文件，`pgrx-bindgen` 0.20.1 会拒绝；设置后成功生成 pgrx-pg-sys bindings |
| `PGRX_PG_CONFIG_PATH` | `/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config` | 指向 PG 18.4；`~/.pgrx/config.toml` 也已注册 pg18 |
| `CARGO_TARGET_DIR` | `v29/.scratch/g5-toolchain-closure/target` | 私有 staging；避免在 crate 内创建不在写集内的 `target/` |
| `CARGO_NET_OFFLINE` | 验证阶段 `true`；仅 fetch 阶段 `false` | fetch 阶段经授权获取 registry 依赖；fetch 后所有验证完全离线 |

## 9. 失败/阻塞与 WP1 判定

- **WP1 工具链阻塞：无。** 离线闭包完整，metadata/tree/build/package 均 exit 0，隔离 PG 18.4 安装/加载成功，两轮 clean build digest 一致。
- **已解决的瞬时失败**：首次 release build exit 101，原因为 `pgrx-pg-sys` build script 拒绝 Homebrew clang 默认配置（`/opt/homebrew/Cellar/llvm/23.1.6/etc/clang/arm64-apple-darwin.cfg`）；设置 `CLANG_NO_DEFAULT_CONFIG=1` 后构建成功。未修改任何配置文件。
- **网络范围**：仅执行经授权的 `cargo +1.99.1 fetch --locked -v`，从 `rsproxy-sparse` 下载 93 个锁定依赖 archive；未调用真实 provider/业务网络。`Cargo.lock` 未变。
- **未创建 signoff/activation；未 commit/push。**

**WP1 工具链闭包：已达成。**

仍未完成的 executor 前置（不阻塞 WP1 工具链闭包，但阻塞 executor deep plan）：

1. 固定 resolver binary digest，补齐独立 expected/actual semantic resolution 证据。
2. 完成 deterministic CBOR profile 冻结。
3. 补齐 admission 双轮完整 reproduction 和新增路径范围登记。
4. 进入 G5 executor 正式 deep plan。
5. 按裁决实施 version 15 migration、native executor、trust chain、budget、firewall、receipt 及对应 gate。

production executor 尚未实现/启用；未创建任何 signoff/activation record。

## Appendix A — 补齐前缺失的 `.crate` archive（93，已由 `cargo fetch` 补齐）

以下包在 fetch 前均在 `Cargo.lock` 中锁定但活动 cache 中缺少 `.crate` archive；现在全部存在且 checksum 与 `Cargo.lock` 一致。版本/checksum 以 `Cargo.lock` 为准。

```text
bindgen 0.73.2
block-buffer 0.12.3
cee-scape 0.2.0
cexpr 0.6.0
clang 2.1.0
clang-sys 1.9.1
codepage 0.1.3
const-oid 0.10.3
cpp_demangle 0.4.5
cranelift-assembler-x64 0.131.3
cranelift-assembler-x64-meta 0.131.3
cranelift-bforest 0.131.0
cranelift-bitset 0.131.0
cranelift-codegen 0.131.0
cranelift-codegen-meta 0.131.0
cranelift-codegen-shared 0.131.3
cranelift-control 0.131.3
cranelift-entity 0.131.0
cranelift-frontend 0.131.0
cranelift-isle 0.131.0
cranelift-native 0.131.0
cranelift-srcgen 0.131.3
crypto-common 0.2.2
digest 0.11.3
eyre 0.6.14
fastrand 2.5.0
getrandom 0.2.17
glob 0.3.4
half 1.8.3
hybrid-array 0.4.16
indenter 0.3.4
libloading 0.8.9
mach2 0.4.3
minimal-lexical 0.2.1
nom 7.1.3
object 0.39.1
owo-colors 4.4.2
pgrx 0.20.1
pgrx-bindgen 0.20.1
pgrx-c-macros 0.20.1
pgrx-macros 0.20.1
pgrx-pg-config 0.20.1
pgrx-pg-sys 0.20.1
pgrx-sql-entity-graph 0.20.1
pulley-interpreter 44.0.0
pulley-macros 44.0.0
regex 1.13.2
ring 0.17.14
same-file 1.0.6
seahash 4.1.0
serde_cbor 0.11.2
serde_spanned 1.1.3
sha2 0.11.3
tempfile 3.27.0
toml 1.2.3+spec-1.1.0
toml_datetime 1.1.3+spec-1.1.0
toml_parser 1.1.7+spec-1.1.0
toml_writer 1.2.0+spec-1.1.0
unicode-xid 0.2.6
untrusted 0.9.0
walkdir 2.5.1
wasm-encoder 0.246.2
wasmparser 0.246.2
wasmprinter 0.246.2
wasmtime 44.0.0
wasmtime-environ 44.0.0
wasmtime-internal-component-macro 44.0.0
wasmtime-internal-component-util 44.0.0
wasmtime-internal-core 44.0.0
wasmtime-internal-cranelift 44.0.0
wasmtime-internal-fiber 44.0.0
wasmtime-internal-jit-debug 44.0.0
wasmtime-internal-jit-icache-coherence 44.0.0
wasmtime-internal-unwinder 44.0.0
wasmtime-internal-versioned-export-macros 44.0.0
wasmtime-internal-winch 44.0.0
wasmtime-internal-wit-bindgen 44.0.0
winapi 0.3.9
winapi-i686-pc-windows-gnu 0.4.0
winapi-x86_64-pc-windows-gnu 0.4.0
winch-codegen 44.0.0
windows-sys 0.52.0
windows-targets 0.52.6
windows_aarch64_gnullvm 0.52.6
windows_aarch64_msvc 0.52.6
windows_i686_gnu 0.52.6
windows_i686_gnullvm 0.52.6
windows_i686_msvc 0.52.6
windows_x86_64_gnu 0.52.6
windows_x86_64_gnullvm 0.52.6
windows_x86_64_msvc 0.52.6
winnow 1.0.5
wit-parser 0.246.2
```

## Appendix B — 补齐前同时缺少已解压源码的包（14，已补齐）

```text
block-buffer 0.12.3
const-oid 0.10.3
cranelift-assembler-x64 0.131.3
cranelift-assembler-x64-meta 0.131.3
cranelift-codegen-shared 0.131.3
cranelift-control 0.131.3
cranelift-srcgen 0.131.3
hybrid-array 0.4.16
owo-colors 4.4.2
regex 1.13.2
sha2 0.11.3
toml 1.2.3+spec-1.1.0
toml_parser 1.1.7+spec-1.1.0
walkdir 2.5.1
```

## Appendix C — 关键包校验和（来自 `Cargo.lock` / 已校验 archive）

| 包 | 版本 | Checksum |
|---|---|---|
| pgrx | 0.20.1 | `7a5eeb31982060535c8db4728ae2ee22cad62c07431a5cb5659be36b465ee488` |
| pgrx-pg-sys | 0.20.1 | `13c20b908caf1794a32306756e7a5a38a5a9c586efdec6d0a6bcbe6eb0782ad9` |
| pgrx-macros | 0.20.1 | `ed96a72dae6d00413757dec35ad97d91732e851d45f9bb88186aac95c48292d5` |
| pgrx-bindgen | 0.20.1 | `f478cd6ba4eb717b861db04d8eb135f41ed6b4772c987c0c8784df0aadaf6961` |
| pgrx-c-macros | 0.20.1 | `c38ac789f798b2f770dffbcbb530057adc4f28e1edd639dcaf22e1e72da1a27a` |
| pgrx-pg-config | 0.20.1 | `7b203569e020020019631f260e6087a226fca84e11eed852a55e0842e12bdc59` |
| pgrx-sql-entity-graph | 0.20.1 | `72c5a236d90b23b2c37cbdfd4a11eef10d43e740470e350e8d324207f9f6c93e` |
| wasmtime | 44.0.0 | `fca3f777dfb4db45915f95eeb25cac7f2eeb268797a27e5eb78b072618135c7f` |
| wasmtime-environ | 44.0.0 | `7c5ca1af838cec374931242d07af5d354aedf63f297f95b3625ac863e516ef67` |
| wasmtime-internal-cranelift | 44.0.0 | `69ceb5e079877e7e4565c1e2d86d9db889175d55f7ca0001315576d08c71e634` |
| wasmparser | 0.263.0 | `4f5fa0a054ae153606df820eb0a84213e28cda41bbe04ba2628e71b6ba100fcb` |
| wit-parser | 0.263.0 | `874d6ce9db4261cb66980ab14f3da066b24292497b6f46f988c0d1b9b27913f3` |
| wasmparser | 0.246.2 | `71cde4757396defafd25417cfb36aa3161027d06d865b0c24baaae229aac005d` |
| wit-parser | 0.246.2 | `fd979042b5ff288607ccf3b314145435453f20fc67173195f91062d2289b204d` |
| bindgen | 0.73.2 | `787ef8ef523575546b106a58213d6e6b06198a05c2f757258c68a74273670cfa` |
| cranelift-codegen | 0.131.0 | `96d9315d98d6e0a64454d4c83be2ee0e8055c3f80c3b2d7bcad7079f281a06ff` |
| cranelift-assembler-x64 | 0.131.3 | `3867f7a56768640a79fc660d2f60298251dc6d65b5d1c907706cd1afff024957` |

## Appendix D — 证据文件

| 证据 | 路径 |
|---|---|
| fetch 日志（93 个下载） | `v29/.scratch/g5-toolchain-closure/logs/fetch.err` |
| 离线 fetch 检查 | `v29/.scratch/g5-toolchain-closure/logs/fetch-offline-check.err` |
| metadata（fetch 后） | `v29/.scratch/g5-toolchain-closure/logs/metadata-locked-after-fetch.json` |
| tree（fetch 后） | `v29/.scratch/g5-toolchain-closure/logs/tree-locked-after-fetch.txt` |
| 首次 release build 失败（clang 默认配置） | `v29/.scratch/g5-toolchain-closure/logs/build-release-after-fetch.err` |
| 首次成功 release build | `v29/.scratch/g5-toolchain-closure/logs/build-release-after-fetch-2.err` |
| clean build 1 | `v29/.scratch/g5-toolchain-closure/logs/build-release-clean-2.err` |
| clean build 2 | `v29/.scratch/g5-toolchain-closure/logs/build-release-clean-3.err` |
| `cargo pgrx package` | `v29/.scratch/g5-toolchain-closure/logs/pgrx-package-after-fetch.out` |
| 隔离 PG 安装/加载日志 | `v29/.scratch/g5-toolchain-closure/logs/ext-*.out`、`ext-*.err` |
| 构建产物副本 | `v29/.scratch/g5-toolchain-closure/artifacts/build{1,2,3}/libpgagent_wasm.dylib` |
| package 目录 | `v29/.scratch/g5-toolchain-closure/package/` |
| 隔离 PG 18.4 prefix / PGDATA | `v29/.scratch/g5-toolchain-closure/pg-isolated/pginstall/`、`pgdata/` |
