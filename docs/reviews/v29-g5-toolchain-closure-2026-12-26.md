# V29 G5 WP1 工具链闭包验证报告（2026-12-26）

**结论：`toolchain_incomplete` — 未达到 WP1 工具链闭包。**
基线 HEAD `8d7e9eb926646b19dd2c366013bc370d7db38790`；crate root `v29/wasm/pgagent_wasm/`；目标 PG 18.4。

本报告只记录本地离线验证事实。没有联网、没有安装或升级依赖、没有调用真实 provider、没有创建 owner signoff / activation record、没有 commit/push。固定 pin 为 Rust 1.99.1、cargo-pgrx 0.20.1、pgrx `=0.20.1`、pgrx-pg-sys `=0.20.1`、Wasmtime `=44.0.0`、PostgreSQL 18.4；没有回退 0.19.1，没有混用 CLI/crate，没有使用默认 nightly。

## 1. 结果摘要

| 项目 | 结果 |
|---|---|
| Rust / cargo | 1.99.1 可用（显式 `+1.99.1`） |
| cargo-pgrx | 0.20.1 可用 |
| PG server / headers / pg_config | 18.4，`server_version_num=180004`，同一 pgembed 安装 |
| pgrx / pgrx-pg-sys | 0.20.1 源码缓存存在；`.crate` archive 缺失 |
| Wasmtime | 44.0.0 源码缓存存在；`.crate` archive 缺失 |
| wasmparser / wit-parser | 0.263.0 源码与 `.crate` archive 均存在 |
| 离线解析 | 成功（180 个 registry 包；`generate-lockfile --offline` exit 0） |
| 离线取源 | **失败**：93 个 `.crate` archive 缺失；首个阻塞项 `bindgen 0.73.2` |
| release build | 未进入编译（exit 101，缺 `bindgen 0.73.2`） |
| `cargo pgrx package` | 未进入打包（exit 1，`cargo metadata` 失败于同一缺失项） |
| PG 18.4 scratch 安装/加载 extension | 未执行（构建被阻塞）；仅验证了 PG 18.4 scratch 集群本身 |
| 两轮 clean build digest | 未执行，binary digest 不可得 |
| WP1 工具链闭包 | **未达成** |

## 2. 本次写入文件

写入严格限定在任务允许的路径内。未修改 `v29/wasm/pgagent_wasm/sql/**`、`admission.py`、`approval.py`、`migrations.py`、`ddl_manifest.json`、`expected_contract_manifest.json`、`contracts/**`、`v29/tests/**`、`v26/**`、G0 文件、`uv.lock`、`docs/plans/v29-aw-plugin-layer-shape-2026-12-20.md` 或其他 G5 前置/Executor 文件。

| 文件 | SHA-256 | 说明 |
|---|---|---|
| `v29/wasm/pgagent_wasm/Cargo.toml` | `6e046cef6bf228345861d881aa349aee394077f7f42975138414cc3b9a8c6ff5` | 最小 pgrx extension manifest；pin pgrx 0.20.1 / Wasmtime 44.0.0 / wasmparser 0.263.0 / wit-parser 0.263.0 |
| `v29/wasm/pgagent_wasm/Cargo.lock` | `5b2239b933f80e95d9cf77bf315b338d082d6288f9802777554b50b1c35710b5` | 仅由离线解析生成；lockfile v4；181 个包（180 registry + 本地 `pgagent_wasm`） |
| `v29/wasm/pgagent_wasm/rust-toolchain.toml` | `5a7b7b624394e3ece3fb4c9e0391aa400eeebf7a7a1efd18e74c5b68b71cd65e` | `channel = "1.99.1"` |
| `v29/wasm/pgagent_wasm/pgagent_wasm.control` | `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` | extension 1.0.0；`relocatable = false`、`trusted = false`、`superuser = true` |
| `v29/wasm/pgagent_wasm/src/lib.rs` | `11a566b392ed79cca58719f1e92ef4272b5456f2743c4a4b7d182e35004f2015` | 仅 `pg_module_magic!()` + `pgagent_wasm_smoke()`；无 executor/trust chain/admission 逻辑 |
| `v29/wasm/pgagent_wasm/toolchain.lock` | `f981423edc883a808f1a9a5e5794f465301b2b35804381cc8ffea6b5bc26ed2a` | 完整工具链事实、命令退出码、缺失项清单 |
| `docs/reviews/v29-g5-toolchain-closure-2026-12-26.md` | 本文件 | 验证报告 |

证据日志位于 `v29/.scratch/g5-toolchain-closure/logs/`（gitignored）；PG scratch 位于 `v29/.scratch/g5-toolchain-closure/pg-scratch/`（已停止）。本次未创建 crate-local `target/` 或 `.cargo/`。

审计说明：验证期间 crate 目录出现并行工作产生的文件（如 `resolver/`、`resolver_manifest.json`；时间戳晚于本任务开始，不在本任务写入清单内，非本次创建）；本任务未触碰它们。仓库其他路径（如 `docs/designs/v29-g0/**`、`uv.lock`）在同一时段也出现并行工作改动，本任务未写入这些路径。

## 3. 实际版本与路径

| 组件 | 版本 | 路径 / 说明 | 摘要或校验 |
|---|---|---|---|
| Rust | 1.99.1 | `rustc +1.99.1 --version` → `rustc 1.99.1 (58cf8f9c3 2026-10-13)`；toolchain `1.99.1-aarch64-apple-darwin` | rustc sha256 `1ba7bb8e273bd64125f4048d2ecce530e0a6470e565ab1b3aecf0b82b532f7b1` |
| Cargo | 1.99.1 | `cargo +1.99.1 --version` → `cargo 1.99.1 (5f94df478 2026-08-27)` | cargo sha256 `6d576d8058f8ca643e8fce55b64ee3c614ba64c9da2e536bae843e6a2e1f3951` |
| 默认 toolchain | nightly | `rustup toolchain list` 默认 `nightly-aarch64-apple-darwin`；**未使用**；crate 由 `rust-toolchain.toml` 和 `+1.99.1` 固定 | — |
| cargo-pgrx | 0.20.1 | `/Users/wxl/.cargo/bin/cargo-pgrx`；`cargo-pgrx --version` → `cargo 0.20.1`；`cargo pgrx --version` → `cargo-pgrx 0.20.1` | sha256 `eb2b84ff4ce43ccac23e59b6b6b6d209b297d642fae94ed8ecc81d036bc38252` |
| pgrx | 0.20.1 | `~/.cargo/registry/src/rsproxy.cn-e3de039b2554c837/pgrx-0.20.1`；edition 2024，`rust-version = "1.99.1"` | Cargo.lock checksum `7a5eeb31982060535c8db4728ae2ee22cad62c07431a5cb5659be36b465ee488`；**`.crate` 缺失** |
| pgrx-pg-sys | 0.20.1 | `~/.cargo/registry/src/.../pgrx-pg-sys-0.20.1`；由 pgrx 的精确依赖 `=0.20.1` 锁定 | Cargo.lock checksum `13c20b908caf1794a32306756e7a5a38a5a9c586efdec6d0a6bcbe6eb0782ad9`；**`.crate` 缺失** |
| pgrx 家族其余 crate | 0.20.1 | pgrx-macros / pgrx-bindgen / pgrx-c-macros / pgrx-pg-config / pgrx-sql-entity-graph 源码存在 | 均缺 `.crate` archive |
| Wasmtime | 44.0.0 | `~/.cargo/registry/src/.../wasmtime-44.0.0`；请求 features `runtime`、`cranelift`、`component-model`，`default-features = false` | Cargo.lock checksum `fca3f777dfb4db45915f95eeb25cac7f2eeb268797a27e5eb78b072618135c7f`；**`.crate` 缺失** |
| wasmparser | 0.263.0 | admission resolver 直接 pin；源码与 `.crate` archive 均存在 | Cargo.lock checksum `4f5fa0a054ae153606df820eb0a84213e28cda41bbe04ba2628e71b6ba100fcb` |
| wit-parser | 0.263.0 | admission resolver 直接 pin；源码与 `.crate` archive 均存在 | Cargo.lock checksum `874d6ce9db4261cb66980ab14f3da066b24292497b6f46f988c0d1b9b27913f3` |
| wasm-tools | 1.263.0 | `/opt/homebrew/bin/wasm-tools` | sha256 `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| PostgreSQL | 18.4 | `pg_config` `/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config`；`server_version_num=180004` | pg_config sha256 `d0b3a642d171afd0f162fd3a52cf19b4e0508d8812ef42f14d9456f198d731fd` |
| PG server binary | 18.4 | `.../pginstall/bin/postgres`；`postgres (PostgreSQL) 18.4` | sha256 `e1bc0d7014c5a39d45e0432fd22658d1582eb993335bcaf10447cd484a859808` |
| PG headers | 18.4 | `.../pginstall/include/postgresql/server`；`pg_config.h` 中 `PG_VERSION_NUM 180004` | `pg_config.h` sha256 `b67b162a6cf2e2b2903a478308185bdc492e6364700762cd92286f1044e19a56` |
| pgrx 配置 | — | `~/.pgrx/config.toml` 已注册 `pg18 = ".../pg_config"`；`cargo pgrx info version pg18` → `18.4` | 无需 `cargo pgrx init` |

## 4. 命令与退出码

除特别说明外，命令在 `v29/wasm/pgagent_wasm/` 下执行，环境为 `CARGO_NET_OFFLINE=true`、`RUSTUP_TOOLCHAIN=1.99.1`、`CARGO_TARGET_DIR=v29/.scratch/g5-toolchain-closure/target`。完整 stdout/stderr 见 `v29/.scratch/g5-toolchain-closure/logs/`。

| 命令 | 退出码 | 结果 |
|---|---|---|
| `cargo +1.99.1 --version` | 0 | `cargo 1.99.1 (5f94df478 2026-08-27)` |
| `rustc +1.99.1 --version` | 0 | `rustc 1.99.1 (58cf8f9c3 2026-10-13)` |
| `cargo-pgrx --version` | 0 | `cargo 0.20.1` |
| `cargo pgrx --version` | 0 | `cargo-pgrx 0.20.1` |
| `cargo pgrx info pg-config pg18` | 0 | PG 18.4 `pg_config` 路径 |
| `cargo pgrx info version pg18` | 0 | `18.4` |
| `pg_config --version` | 0 | `PostgreSQL 18.4` |
| `postgres --version` | 0 | `postgres (PostgreSQL) 18.4` |
| disposable PG 18.4 scratch：`initdb` → `pg_ctl start` → `psql` → `pg_ctl stop` | 0 | `SELECT current_setting('server_version_num'), current_setting('server_version'), version()` → `180004\|18.4\|PostgreSQL 18.4 ...` |
| `cargo +1.99.1 generate-lockfile --offline` | 0 | `Locking 180 packages...`；`Cargo.lock` sha256 前后一致 |
| `cargo +1.99.1 metadata --no-deps --offline --format-version 1` | 0 | 解析 manifest 成功：`pgagent_wasm 1.0.0`，target `pgagent_wasm` `["cdylib"]`，features `default=["pg18"]`、`pg18=["pgrx/pg18"]` |
| `cargo +1.99.1 metadata --offline --format-version 1`（首次生成 lock） | 101 | 先 `Locking 180 packages` 写出 `Cargo.lock`，随后 `failed to download bindgen v0.73.2` |
| `cargo +1.99.1 metadata --locked --offline --format-version 1` | 101 | `error: failed to download \`bindgen v0.73.2\`` / `attempting to make an HTTP request, but --offline was specified` |
| `cargo +1.99.1 tree --locked --offline` | 101 | 同上 |
| `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18` | 101 | 同上；未进入编译 |
| `cargo +1.99.1 pgrx package --pg-config <PG18.4 pg_config> --cargo "--offline --locked" --no-default-features --features pg18 --out-dir v29/.scratch/g5-toolchain-closure/package` | 1 | `couldn't get cargo metadata`；内部 `cargo metadata` 同样失败于 `bindgen v0.73.2` |

## 5. 离线依赖闭包状态

- 活动 Cargo registry：`~/.cargo/registry`，source 替换为 rsproxy sparse index（`~/.cargo/config.toml` 既有配置；未修改）。
- 活动缓存统计：831 个已解压源码目录、246 个 `.crate` archive、610 个 index entry。
- 离线解析：`cargo +1.99.1 generate-lockfile --offline` 成功，锁定 180 个 registry 包；`Cargo.lock` 稳定且 `--no-deps` metadata 可解析。
- **离线取源失败**：`cargo metadata --locked --offline`、`cargo tree --locked --offline`、release build、`cargo pgrx package` 均卡在 `failed to download \`bindgen v0.73.2\``。Cargo 在下载阶段拒绝联网，未发生网络请求。
- 锁定的 180 个 registry 包中，**93 个缺少 `.crate` archive**；其中 **14 个连已解压源码也不存在**。`pgrx` / `pgrx-pg-sys` / `pgrx-macros` / `pgrx-bindgen` / `pgrx-c-macros` / `pgrx-pg-config` / `pgrx-sql-entity-graph`、`wasmtime` 及其 `wasmtime-*` 44.0.0 家族、`cranelift-*` 0.131.x、`bindgen 0.73.2` 均缺 `.crate` archive；虽然多数已有解压源码，但当前 Cargo 1.99.1 的离线路径仍要求 archive。
- `wasmparser 0.263.0` 与 `wit-parser 0.263.0`（admission resolver 直接 pin）的 `.crate` archive 与源码均存在；但 Wasmtime 44.0.0 的传递依赖 `wasmparser 0.246.2` / `wit-parser 0.246.2` 的 `.crate` archive 缺失。两套 parser 版本在 `Cargo.lock` 中并存，符合设计裁决。
- 备份发现：93 个缺失 archive 中有 15 个存在于无关的备份 cargo-home `/Users/wxl/Projects/pg-agent-v25-backup-20261122/B1-DIAGNOSTIC-20261123T071012Z/rust-diagnostic/cargo-home`；本任务未复制或使用它们，仍有 78 个在两个位置都不存在。
- 完整缺失清单见本报告 Appendix A/B 与 `v29/wasm/pgagent_wasm/toolchain.lock` 的 `[cargo_registry]`。

## 6. 构建、打包与安装结果

- **Release build**：`cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18` exit 101，阻塞于 `bindgen v0.73.2` 下载；未开始编译，没有生成 cdylib，也没有 target 产物。
- **cargo pgrx package**：exit 1，阻塞于 `cargo metadata`（同一 `bindgen` 缺失）；没有生成 package 目录，没有复制 control/SQL，没有安装到任何 PG 目录。
- **PG 18.4 scratch**：`initdb` / `pg_ctl start` / `psql` / `pg_ctl stop` 全通过，确认 `server_version_num=180004`、`version() = PostgreSQL 18.4`；未执行 `CREATE EXTENSION pgagent_wasm`，因为扩展尚未构建。
- **安装/加载验证**：未执行；`pgagent_wasm` 尚未被 PG 识别。
- **两轮 clean build / binary digest**：未执行（构建被阻塞），binary digest 不可得，digest 一致性不适用。
- **构建环境备注**：pgrx 0.20.1 模板通常写入 `.cargo/config.toml`，macOS 需要 `rustflags = ["-Clink-arg=-Wl,-undefined,dynamic_lookup"]`；本任务写集不包含 `.cargo/config.toml`，因此未创建。若后续写集允许，应加入该配置，或在构建命令中通过 `RUSTFLAGS` 提供。该链接参数尚未被实际执行验证（构建在依赖下载阶段即停止）。

## 7. 失败与阻塞

1. **唯一工具链阻塞**：活动 Cargo registry cache 缺少锁定依赖图的 `.crate` archive，首个错误为 `bindgen v0.73.2`。这是 pgrx-pg-sys 0.20.1 的 build-dependency 链（`pgrx-pg-sys` → `pgrx-bindgen` → `bindgen`）所必需。
2. **未发现其他版本/环境阻塞**：Rust 1.99.1、cargo-pgrx 0.20.1、pgrx/pgrx-pg-sys 0.20.1、PG 18.4 server/headers/pg_config、wasmparser/wit-parser 0.263.0、Wasmtime 44.0.0 源码均在本机；PG headers 完整；`~/.pgrx/config.toml` 已注册 PG 18.4，不需要 `cargo pgrx init` 或联网。
3. **未使用网络**：所有命令均带 `--offline` / `CARGO_NET_OFFLINE=true`；失败信息明确为 offline 模式下拒绝 HTTP 请求。
4. **未创建 signoff/activation，未 commit/push**。

## 8. WP1 判定与后续前置

**WP1 工具链闭包：未达成（`toolchain_incomplete`）。**

在保持当前固定 pin（Rust 1.99.1 / cargo-pgrx 0.20.1 / pgrx 0.20.1 / pgrx-pg-sys 0.20.1 / Wasmtime 44.0.0 / PG 18.4）且不回退 0.19.1 的前提下，关闭 WP1 仍需：

1. 为活动 Cargo registry 补齐缺失的 `.crate` archive（或明确批准并记录一个本地 source 策略）；本任务未联网、未补拉、未复制备份缓存。
2. 重新执行并取得 exit 0：
   - `cargo +1.99.1 metadata --locked --offline --format-version 1`
   - `cargo +1.99.1 tree --locked --offline`
   - `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18`
   - `cargo +1.99.1 pgrx package --pg-config <PG18.4 pg_config>`（等价 `--cargo "--offline --locked"`）
3. 在 disposable PG 18.4 scratch 中安装并 `CREATE EXTENSION pgagent_wasm VERSION '1.0.0'`，验证 `pgagent_wasm` 被 PG 识别且 smoke 入口可调用；确认未污染共享 PG 安装目录。
4. 两轮 clean release build，记录 binary digest 并比较一致性。
5. 固定 resolver binary digest，补齐独立 expected/actual semantic resolution 证据。
6. 冻结 deterministic CBOR profile；完成 admission 双轮 reproduction 和新增路径范围登记。
7. 进入 G5 executor deep plan；随后实施 version 15 migration、native executor、trust chain、budget、firewall、receipt 及对应 gate。

仍未完成的 executor 前置（对应裁决 §7）：native toolchain 离线闭包（本报告阻塞项）、resolver binary digest 与独立语义解析证据、deterministic CBOR profile 冻结、admission 双轮 reproduction 与路径范围登记、executor deep plan。production executor 尚未实现/启用；未创建任何 signoff/activation record。

## Appendix A — 缺失的 `.crate` archive（93）

以下包均在 `Cargo.lock` 中锁定，但活动 cache `~/.cargo/registry/cache/rsproxy.cn-e3de039b2554c837/` 中不存在对应 `.crate`；版本/checksum 以 `Cargo.lock` 为准。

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

## Appendix B — 同时缺少已解压源码的包（14）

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

## Appendix C — 关键包校验和（来自 `Cargo.lock`）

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
