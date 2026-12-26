# V29 G6 preflight packaging report（G6-P0-B）

- Task: G6-P0-B — G5 packaging reconciliation
- Baseline HEAD: `3b81981520a0caef444114a231864ca18797c013`（实际 `git rev-parse HEAD`，也是 `v29/.scratch/g6-preflight/_shared/baseline.json` 的 `source_head`）。任务书页首写 `2e1b2da1`；本报告以实际 HEAD 为准，并把该差异列为待主代理确认项。
- Verdict: **GO**（canonical artifact = pinned `pgagent_wasm--1.0.0.sql` / `pgagent_wasm.control` + 重新构建的 library；raw `cargo pgrx package` SQL 只作兼容性检查，不得直接作为安装脚本）
- Scope / non-scope: 本任务只比较 G5 extension install SQL/control、`cargo pgrx schema` / `cargo pgrx package` 输出、step 14/15/16、`executor_ddl_manifest.json`、`runtime_manifest.json`，并在 disposable PostgreSQL 18.4 上做两轮 install/replay/restart/upgrade/G5 gate 验证。未做 production activation，未改 pinned SQL/control/manifest，未改 `v29/wasm/**`、`v29/migrations.py`、G0/G5 冻结文件或 shared `pgembed` prefix，未 commit/push，未调用真实 provider。

## 1. 工具链与构建环境

| 项 | 值 |
|---|---|
| Host | `aarch64-apple-darwin`，macOS 26.6.2 build 25G83 |
| Rust | `rustc 1.99.1 (58cf8f9c3 2026-10-13)` |
| Cargo | `cargo 1.99.1 (5f94df478 2026-08-27)` |
| cargo-pgrx / pgrx | `cargo-pgrx 0.20.1`，crate `pgrx = "=0.20.1"` |
| Wasmtime | `44.0.0`（`Cargo.lock` 锁定） |
| PostgreSQL | `PostgreSQL 18.4`，`server_version_num = 180004`，`pg_config = /Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config` |
| clang | `/opt/homebrew/opt/llvm/bin/clang`，Homebrew clang 23.1.6 |
| wasm-tools | `wasm-tools 1.263.0` |
| Python | `uv run --frozen python`（仓库 `.venv`） |

每轮构建/验证环境变量：

```text
RUSTUP_TOOLCHAIN=1.99.1
CARGO_NET_OFFLINE=true
CLANG_NO_DEFAULT_CONFIG=1
CARGO_INCREMENTAL=0
RUSTFLAGS=-Clink-arg=-Wl,-undefined,dynamic_lookup
PGRX_PG_CONFIG_PATH=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin/pg_config
CARGO_TARGET_DIR=<lane>/round-N/cargo-target   # 每轮独立
PYTHONDONTWRITEBYTECODE=1                      # Python gates
```

Shared `pgembed` prefix 只作为只读 `pg_config`/`initdb`/`postgres` 来源；两轮开始与结束 `find /Users/wxl/Projects/pgembed/src/pgembed/pginstall -name 'pgagent_wasm*'` 均为空。所有安装目标都是 lane 内 disposable cluster 的私有 prefix。

## 2. 命令与退出码

### 2.1 构建/生成

| Round | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `cargo +1.99.1 metadata --locked --offline` | 0 | metadata locked/offline |
| 1 | `cargo +1.99.1 pgrx schema --release --no-default-features --features pg18` | 0 | stdout SQL digest `9c9be868…37126` |
| 1 | `cargo +1.99.1 pgrx package --pg-config … --cargo '--offline --locked' --no-default-features --features pg18 --out-dir …/round-1/package` | 0 | generated SQL `9c9be868…37126`；control `32acf216…c0c5`；dylib `47efe566…8bc` |
| 2 | `cargo +1.99.1 metadata --locked --offline` | 0 | metadata locked/offline |
| 2 | `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18` | 0 | release cdylib built in round-2 target |
| 2 | `cargo +1.99.1 pgrx schema --release --no-default-features --features pg18` | 0 | stdout SQL digest `9c9be868…37126` |
| 2 | `cargo +1.99.1 pgrx package … --out-dir …/round-2/package` | 0 | generated SQL `9c9be868…37126`；control `32acf216…c0c5`；dylib `bc0930b6…910` |

Round 1 的 `cargo pgrx package` 内部实际执行的 cargo 命令（日志）：

```text
env -u PGRX_PG_CONFIG_AS_ENV CARGO_PGRX_EXTVERSION="1.0.0" \
  /Users/wxl/.rustup/toolchains/1.99.1-aarch64-apple-darwin/bin/cargo \
  rustc --lib --manifest-path …/v29/wasm/pgagent_wasm/Cargo.toml \
  --release --features pg18 --no-default-features \
  --message-format=json-render-diagnostics --offline --locked
```

Round 1/2 都实际完成了从 `src/lib.rs` 出发的离线 release 构建；Round 2 另外显式执行了 `cargo metadata` 与 `cargo build`。

### 2.2 两轮 PostgreSQL 18.4 验证

每轮命令逻辑上是 `uv run --frozen python v29/.scratch/g6-preflight/packaging/runner/run_gate.py <round-N> <gate>`；runner 只在进程内把 G5 test 的 scratch 常量重写到本 lane 的 `round-N/redirect/**`，并把 `migrations.SCRATCH_ROOT`、`G5_EXECUTOR_PACKAGE_DIR` 指向本 lane，不写旧 G5 scratch。两轮退出码均为 0：

| Gate | Round 1 | Round 2 | 结果 |
|---|---:|---:|---|
| `accept --profile g5` | 0 | 0 | `applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16 cleanup=pass` |
| `test_g5_registry.py` | 0 | 0 | `cases=79; live=true` |
| `test_g5_admission.py --live` | 0 | 0 | `cases=355; live=true` |
| `test_g5_role_audit.py --live` | 0 | 0 | `cases=542; live=true` |
| `test_g5_approval.py --live` | 0 | 0 | `cases=74; live=true` |
| `test_g5_executor_registry.py` | 0 | 0 | `cases=131; live=true` |
| `test_g5_executor_role_audit.py` | 0 | 0 | `cases=101` |
| `test_g5_executor_trust_chain.py` | 0 | 0 | `cases=111` |
| `test_g5_executor_budget.py` | 0 | 0 | `cases=244` |
| `test_g5_executor_firewall.py` | 0 | 0 | `cases=195` |
| `test_g5_g3_g4_integration.py` | 0 | 0 | `cases=238; live=true` |

两轮 `summary.json` 都记录 `overall_exit=0`、`protected_unchanged=True`、`shared_prefix_before == shared_prefix_after`。Round 1/2 的每个 gate 输出、退出码、日志位于 `v29/.scratch/g6-preflight/packaging/round-{1,2}/logs/`。

### 2.3 专项分析脚本

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `uv run --frozen python v29/.scratch/g6-preflight/packaging/analysis/compare_artifacts.py` | 0 | `failed_checks=[]`；pinned/generated/schema/control/manifest 交叉检查通过 |
| `uv run --frozen python v29/.scratch/g6-preflight/packaging/analysis/catalog_snapshot.py round-1` | 0 | `failed_checks=[]`；catalog snapshot round-1 |
| `uv run --frozen python v29/.scratch/g6-preflight/packaging/analysis/catalog_snapshot.py round-2` | 0 | `failed_checks=[]`；catalog snapshot round-2，与 round-1 完全相同 |
| `uv run --frozen python v29/.scratch/g6-preflight/packaging/analysis/generated_candidate.py` | 0 | generated SQL 被 step-15 guard 拒绝；direct install 与 full step-15 body 兼容性记录 |
| `python3 v29/.scratch/g6-preflight/packaging/analysis/compare_candidates.py` | 0 | `only_expected_differences=true` |

## 3. Digests 与制品

### 3.1 SQL / control / manifest

| 制品 | SHA-256 |
|---|---|
| Pinned `sql/pgagent_wasm--1.0.0.sql` | `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b` |
| Generated `cargo pgrx schema` SQL | `9c9be86883041122b5bbf4203384e363a2d5c05718b80e8a1bed4180d1937126` |
| Generated `cargo pgrx package` SQL | `9c9be86883041122b5bbf4203384e363a2d5c05718b80e8a1bed4180d1937126` |
| Pinned/generated control | `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` |
| `executor_ddl_manifest.json` file | `8de72dc446255a8e18e808f6def2d76802fd5490e5599fb17c7096701d731e4a` |
| `runtime_manifest.json` file | `8867317ae937cf4101e380ff234476d7fad66a59755bb8b991a57ab66d3218ea` |
| `ddl_manifest.json` file | `b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50` |
| Step 14 loaded buffer / file | `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d` / `c0dc9bf8e696b52dda8413eee704b554cb56a9163b522c5447fc4e50e99bada6` |
| Step 15 loaded buffer / file | `fe04cd8c843cb928ddb3271220eca94c24045996940a6d32bcfe8a099b79e915` / `d7598320ff5c7b1a5cca16bb34b63999a814a16e4a3150ead60dd946b2ed5574` |
| Step 16 loaded buffer / file | `c5f4af7d4958fc268bda9588a5e01fe7d4bc56b8e83d05a92e97d402cfa8c16b` / `be8d50589955f569814c75e2a54f84c6ed9cabdb8d5bd6102e223096078e1bcb` |

`executor_ddl_manifest.json` 的 `install_sql_sha256` 与 pinned SQL 相等，`control_sha256` 与 control 相等，`step_sha256` 与 loaded step 15 buffer 相等。`runtime_manifest.json` 的 `engine_fingerprint`、`compiler_options_digest`、`manifest_digest` 用 canonical JSON/domain line 重算后与文件值精确相等；engine `wasmtime 44.0.0`、`wasi=off`、`fuel=on`、`epoch_interruption=on`、ABI `pgagent:fiber-core@1.0.0#fiber`、resolver digest `d8e1fdac…4dbb`、parser coordinate `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`、ceilings（65536/16 MiB/1024/1e9/1 MiB/1 MiB/depth 1）均与 shared baseline 一致。

### 3.2 Library

| 制品 | SHA-256 | 大小 | Mach-O LC_UUID |
|---|---|---|---:|---|
| Round 1 `pgagent_wasm.dylib` | `47efe566c12fd5fdf61a3cfc5fadb695fc6fc3f8337793d698c25d0d236e28bc` | 13,347,632 | `AC6F3037-545F-347A-935C-F6FC051F4CF7` |
| Round 2 `pgagent_wasm.dylib` | `bc0930b6648e0be946f53e09b4d5ba03afc905237d81823f045914cf9eb05910` | 13,347,632 | `73DA3CB7-9F9B-33E2-9B61-14A6C3675C44` |
| 现有 `g5-executor-wp1/package` dylib | `c1c36d611ecc97771dc423d94c916290e08dcd2a6facb0587bfa0bfd24a2d0ee` | 13,347,632 | `E3C1FB38-92AD-3F02-B06C-60CDCF9CC885` |
| 现有 `package.rebuilt-20261226` dylib | `035c753e29ee10cead3f328c38140cfd784bb75b2079a74f30802522b20c51ce` | 13,347,632 | `787A8BE1-E0BC-3D59-B14F-FB0960C2D749` |

两轮 dylib 及已有 dylib 的导出符号相同：`__execute_step_native_wrapper`（C 符号 `_execute_step_native_wrapper`）、`_pgagent_wasm_smoke_wrapper`（C 符号 `pgagent_wasm_smoke_wrapper`）、`_PG_init`。dylib 字节不相同来自私有 `CARGO_TARGET_DIR` 路径嵌入和 Mach-O `LC_UUID`；G5 conformance matrix 已把 release dylib 字节一致性标为 `observed`，本任务同样不声称字节级可复现。行为与 catalog 在 round 1/2 一致。

## 4. 差异分类：pinned vs generated

`cargo pgrx schema` 与 `cargo pgrx package` 生成的 SQL 字节完全相同（均 `9c9be868…37126`）。与 pinned `9373352b…c21b` 的完整 diff 只有以下行：

```diff
--- src/lib.rs:15
+++ src/lib.rs:42
--- src/lib.rs:21
+++ src/lib.rs:48
-	"_payload" bytea /* Vec < u8 > */
+	"payload" bytea /* Vec < u8 > */
```

即：

| 检查项 | pinned | generated | 结论 |
|---|---|---|---|
| pgrx header / connected objects 注释 | 相同 | 相同 | 无变化 |
| 源码行号注释 | `src/lib.rs:15`、`:21` | `src/lib.rs:42`、`:48` | comment-only，metadata-only |
| `_execute_step_native` 参数名 | `_payload` | `payload` | `pg_proc.proargnames` 变化；named-argument 兼容性变化 |
| 函数身份（name + arg types + return） | `_execute_step_native(bytea) RETURNS bytea`；`pgagent_wasm_smoke() RETURNS text` | 相同 | 无 ABI/identity 变化 |
| `STRICT` / `LANGUAGE c` / `MODULE_PATHNAME` | 相同 | 相同 | 无变化 |
| wrapper symbol (`prosrc`) | `_execute_step_native_wrapper`、`pgagent_wasm_smoke_wrapper` | 相同 | 无变化 |
| `probin`（安装后） | `$libdir/pgagent_wasm` | 相同 | 无变化 |
| extension member 集合 | 恰好两个函数 | 相同 | 无变化 |
| control | `relocatable=false`、`superuser=true`、`trusted=false`、`default_version=1.0.0`、`module_pathname=$libdir/pgagent_wasm` | 相同（digest 也相同） | 无变化 |
| install SQL 内 `CREATE SCHEMA/TABLE`、`GRANT/REVOKE` | 无 | 无 | 无变化 |
| step 15 owner/ACL/search_path | 由 step 15 统一施加 | 相同 | 无 install 语义变化 |
| step 15 对 native 的调用 | `pgagent_wasm._execute_step_native(payload)`，位置参数 | 相同 | 不受参数名影响 |

### 4.1 ABI / 安装语义判断

- **不是 ABI 变化**：C wrapper 符号、`MODULE_PATHNAME`、参数/返回类型、`STRICT`、`LANGUAGE c` 均未变；`pg_proc.probin` / `prosrc` 在安装后相同。
- **不是安装语义变化**：两种 install SQL 都只创建两个 extension member，不建 schema/table，不包含 owner/ACL/search_path/GRANT/REVOKE；step 15 对 owner、`REVOKE ALL FROM PUBLIC`、GRANT、`search_path` 的施加完全相同。Control 字节相同。
- **是 SQL 元数据/命名参数 API 变化**：`_execute_step_native` 的输入参数名从 `_payload` 变为 `payload`，会改变 `pg_proc.proargnames`、`pg_get_function_arguments` 以及 named-argument 调用；不影响位置参数调用。对 G5 当前合同（位置参数调用；step 15 也是位置参数）是 metadata-only；但不能称为纯 cosmetic，因为 named-argument 调用者会受影响。

### 4.2 Named-argument 兼容性实测

在 disposable PG 18.4 上，pinned SQL 完整安装后：

| 调用 | 结果 |
|---|---|
| `SELECT pgagent_wasm._execute_step_native('\x00'::bytea)` | 成功，返回 `malformed_envelope` denial |
| `SELECT pgagent_wasm._execute_step_native(_payload => '\x00'::bytea)` | 成功，返回同一 denial |
| `SELECT pgagent_wasm._execute_step_native(payload => '\x00'::bytea)` | 失败，SQLSTATE `42883`，`function pgagent_wasm._execute_step_native(payload => bytea) does not exist` |

Generated SQL 直接安装后（以及 generated SQL 安装后执行完整 step-15 body 去掉 `CREATE EXTENSION` 行）：

| 调用 | 结果 |
|---|---|
| 位置参数 | 成功 |
| `_payload =>` | 失败，SQLSTATE `42883` |
| `payload =>` | 成功 |

`v29` 当前代码和测试中没有 named-argument 调用；`execute_step(bytea)` 是公开入口，step 15 对 native 的调用也是位置参数。因此当前 G5 行为不受影响；如果未来把 generated SQL 当作 1.0.0 的 canonical install SQL，会破坏使用 `_payload =>` 的已有调用者。

### 4.3 Generated SQL 作为候选的结论

- Step 15 guard 对 generated SQL 的拒绝：`_validate_g5_executor_step` 返回 `MigrationApplyError`，`reason=guard_artifact_invalid`，`detail=extension install script digest drifted`。原因：step 15 validator 与 `executor_ddl_manifest.json` 都把 install SQL digest 固定在 `9373352b…c21b`，而 generator 输出是 `9c9be868…37126`。
- Generated SQL 本身可以 `CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0'`；在直接安装 + step-15 body（去掉重复的 `CREATE EXTENSION`）后，完整 catalog 与 pinned 完整安装逐项比较，唯一差异是 `_execute_step_native` 的 `proargnames` / `pg_get_function_arguments` / `pg_get_function_identity_arguments`（`payload` vs `_payload`）。extension、extension members、`probin`、`prosrc`、owner、ACL、`search_path`、tables、schemas、语言、返回类型均相同（`compare_candidates.py` 的 `only_expected_differences=true`）。
- 因此 generated SQL 不能直接通过 G5 step-15 guard；但差异不构成 ABI/安装语义变化。按任务允许的 canonical artifact 方案，保留 pinned SQL/control 即可，不需要为 1.0.0 新开 extension version。

## 5. Catalog 与 manifest 一致性

两轮 `catalog_snapshot.py` 的 catalog 完全相同，`failed_checks=[]`：

- Extension：`pgagent_wasm`，`extversion=1.0.0`，schema `pgagent_wasm`，extension owner 为执行迁移的 superuser `v29_bootstrap`（scratch bootstrap 登录）。
- Extension members（`pg_depend` + `pg_proc`）：恰好 `_execute_step_native` 与 `pgagent_wasm_smoke`。
- 成员属性：`probin=$libdir/pgagent_wasm`；`prosrc=_execute_step_native_wrapper` / `pgagent_wasm_smoke_wrapper`；owner 均为 `v29_wasm_extension_owner`；`prosecdef=false`；`proconfig=NULL`（无 search_path）。
- 成员 ACL：`_execute_step_native` 仅 `v29_wasm_extension_owner` EXECUTE；`pgagent_wasm_smoke` 为 owner + `v29_migration_admin` EXECUTE；PUBLIC 无 EXECUTE。
- `pgagent_wasm.execute_step(bytea)`：owner `v29_wasm_extension_owner`，SECURITY DEFINER，`search_path=pgagent_wasm, v29_cordis, pg_catalog`，ACL owner + `v29_wasm_executor` EXECUTE。
- `pgagent_wasm.step_receipt_append(bytea)`：owner `v29_wasm_extension_owner`，SECURITY DEFINER，`search_path=pgagent_wasm, pg_catalog`，仅 owner EXECUTE。
- `pgagent_wasm.receipt_budget_closed(jsonb)`：owner `v29_wasm_extension_owner`，SECURITY DEFINER，`search_path=pgagent_wasm, pg_catalog`，仅 owner EXECUTE。
- `v29_cordis.wasm_artifact_approve_for_execution(bytea)`：owner `v29_cordis_executor`，SECURITY DEFINER，`search_path=v29_cordis, pgagent_wasm, pg_catalog`，owner + `v29_loader_admin` EXECUTE。
- `v29_cordis.wasm_execution_share_lock(uuid,uuid)`：owner `v29_cordis_executor`，SECURITY DEFINER，`search_path=v29_cordis, pgagent_wasm, pg_catalog`，owner + `v29_wasm_extension_owner` EXECUTE。
- `v29_cordis.wasm_build_binding_guard()`：owner `v29_cordis_executor`，SECURITY DEFINER，`search_path=v29_cordis, pg_catalog`。
- 表 owner：四张 `pgagent_wasm` 新表 + `v29_cordis.wasm_build_bindings` 与 `executor_ddl_manifest.json` 的 owners 一致；step 15 的 GRANT/REVOKE 集合与 manifest 的 `execute_grants` 一致（`compare_artifacts.py` 交叉检查通过）。
- 其他 `pgagent_wasm` 表（step 14 的 `expected_wit_contracts`、`artifact_admissions`、`artifact_admission_rejections`）与 schema owner 均保持 step 14 状态；`pgagent_wasm`/`v29_cordis` schema ACL 与既有 G5 证据一致。
- `runtime_manifest.json` 的 engine/compiler/ceilings/ABI/resolver/parser 字段与 shared baseline 和 `executor_ddl_manifest.json` 一致。

## 6. 两轮安装 / replay / restart / upgrade 证据

`test_g5_executor_registry.py` 在每轮内部又跑了两套独立 round，两套事实完全相同：

- Fresh：`applied=[1,2,3,4,5,7,8,9,10,11,12,13,14,15,16]`；`replay=[]`；restart 后 extversion 仍 `1.0.0`、smoke 仍 `pgagent_wasm 1.0.0`、members 仍恰好两个、bindings `prosrc` 与 owner 不变、executor 无 native EXECUTE、表集合符合预期、query 表不存在。
- Upgrade：baseline `[1,2,3,4,5,7,8,9,10,11,12,13,14,15]` → `upgrade_applied=[16]`；升级后 snapshot 断言通过。
- Negative：version 6 → `deferred_unregistered`；probe 17 → `unknown_higher_version`；version 9.9.9 → `guard_artifact_invalid`；install SQL digest 不匹配 → `guard_artifact_invalid`；缺失 extension script → `InvalidParameterValue:22023`（`CREATE EXTENSION` 失败且无 version 15 marker、无 pg_extension 行、后续 `SELECT 1` 成功）。
- `accept --profile g5` 两轮均 `applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16 cleanup=pass`，version 6 未加载，probe 17 拒绝。

## 7. Canonical artifact 建议

**建议：保留 pinned `v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0.sql`（`9373352b…c21b`）和 `pgagent_wasm.control`（`32acf216…c0c5`）作为 1.0.0 的 canonical artifact。`cargo pgrx schema` / `cargo pgrx package` 的 generated SQL（`9c9be868…37126`）只作为兼容性检查。**

理由：

1. 两种 SQL 的 extension member 身份、C wrapper、`probin`/`prosrc`、owner/ACL/search_path、control 和安装语义一致；差异只有源码行号注释与 `_execute_step_native` 参数名。
2. 当前 G5 合同使用位置参数；step 15 也使用位置参数。没有 named-argument 调用者，也没有 ABI/安装语义变化，因此没有为 1.0.0 新开 extension version 的必要。
3. Step 15 validator 和 `executor_ddl_manifest.json` 已把 pinned install SQL/control digest 固定；G5 的 `_stage_g5_executor_extension` 和 `_validate_g5_executor_step` 都会拒绝 generated SQL（`guard_artifact_invalid`）。回写 pin 会改变 G5 已冻结的 step 15 validator 常量以及 manifest/step 15 的绑定关系，违反 G5 冻结边界，也会让已安装的 1.0.0 与新 install script 不一致。
4. 如果未来需要改 native 参数名/新增 native member，必须走**新 extension version + upgrade script + additive migration**，不能改 1.0.0 install SQL。新版本需要同时更新 extension SQL/control、upgrade script、manifest/digest pin、step 15 之后的迁移校验，并明确 named-argument 兼容策略（保留 `_payload` 或要求位置参数）。本任务只在报告中提出，不实施。

### 7.1 最小必要 packaging 变更建议（未实施）

当前 `test_g5_executor_registry.py` 的 `ensure_g5_executor_package()` 在 package 缺失时会运行 `cargo pgrx package`，随后要求 packaged SQL digest 等于 pinned；但 generator 输出是 `9c9be868…37126`，因此 clean scratch 上没有预先 staged package 时该重建路径会失败。最小必要变更（建议留给 G6/主代理决定，不在本任务写集内实施）：

- 在 package 构建/测试 harness 中显式保留 pinned SQL/control，只把新构建的 dylib 放进 package；并在 build 后做一次语义兼容检查（extension members、argument types、`prosrc`、`probin`、control），不要要求 generated SQL 字节等于 pinned。
- 或者在仓库内增加独立 packaging 脚本，把 “`cargo pgrx package` + staged pinned SQL/control” 作为唯一受支持的 G5 package 构建路径，并在 G6/G7 gate 中引用。
- 该变更不触碰 pinned SQL/control、step 15、manifest；当前任务未修改任何测试或生产文件。

### 7.2 当前 pinned package 是否可稳定复现/安装/升级

| 问题 | 结论 | 证据 |
|---|---|---|
| pinned SQL/control 是否可复现 | **是，字节级** | 工作树 `sql/pgagent_wasm--1.0.0.sql` = `9373352b…c21b`，control = `32acf216…c0c5`，与 `executor_ddl_manifest.json` 的 pin 一致；两轮构建均读取同一文件，未回写 |
| library 是否可复现 | **可离线重建；非字节级可复现** | 两轮 clean target 构建 exit 0；dylib digest 分别为 `47efe566…8bc` / `bc0930b6…910`，差异来自 Mach-O `LC_UUID` 与私有 target 路径；行为与 catalog 两轮一致 |
| raw `cargo pgrx package` 是否产出 pinned SQL | **否** | 两轮 generator 输出均为 `9c9be868…37126`；step-15 guard 拒绝，`guard_artifact_invalid` / `extension install script digest drifted` |
| pinned package 是否可稳定安装 | **是** | 两轮 fresh install 到 16、replay、restart 全部通过；`accept --profile g5` 两轮 `applied=1..16 cleanup=pass` |
| pinned package 是否可稳定升级 | **是** | 两轮 `15 → 16` upgrade 通过（`upgrade_from=1..15`、`upgrade_applied=[16]`）；fresh 链也覆盖 `14 → 15 → 16` |
| G5 复验是否可重复 | **是** | 两轮 11 个 gate 全部 exit 0，cases 一致；extension member/owner/ACL/probin/prosrc/search_path 与 manifest 一致 |
| clean-clone 直接重建 | **当前需要 staging 修正** | `ensure_g5_executor_package()` 在 package 缺失时会因 generated SQL ≠ pinned 而失败；最小变更见 §7.1 |

**结论：** 按本任务允许的 canonical artifact 方案（保留 pinned 1.0.0 SQL/control，generated 输出只做兼容性检查），当前 pinned package 可稳定安装、升级和两轮复验，Verdict 为 **GO**。如果验收定义额外要求 “raw `cargo pgrx package` 直接产出 pinned SQL”，则该特定要求当前不成立，需要先做 §7.1 的 packaging staging 修正；这不影响已确认的 ABI/安装语义结论，也不构成新 extension version 的理由。

## 8. 需用户/架构决定项与剩余风险

1. **Packaging harness 决策（主要剩余风险）**：是否接受“pinned SQL/control + fresh library”的 staging 作为正式构建路径，并修正 `ensure_g5_executor_package()`/构建脚本，使 clean clone 不依赖手工 package。当前 raw `cargo pgrx package` 输出不能直接通过 step 15 guard；这是可复现的 fail-closed 行为，不是安装失败，但影响 clean-clone CI/未来 production activation 的构建流程。
2. **Release dylib 字节复现**：两轮/已有 dylib 字节不同（Mach-O `LC_UUID` 与私有 target 路径）；行为与 catalog 两轮一致。若 production activation 要求字节级可复现，需要额外的 linker/build 配置；否则保持 G5 的 `observed` 分类即可。
3. **Named-argument 兼容策略**：pinned 1.0.0 的参数名是 `_payload`；generated 是 `payload`。未来若开放 named-argument 调用或引入新 extension version，需要决定保留旧名、只允许位置参数，还是通过新版本迁移。
4. **Baseline HEAD 差异**：任务书页首 `2e1b2da1` 与实际/shared baseline 的 `3b81981520a0caef444114a231864ca18797c013` 不一致；本报告使用实际 HEAD，请主代理确认任务书基线注记是否需要修正。

## 9. Protected paths

**未触碰保护路径。** 写入严格限于：

- `v29/.scratch/g6-preflight/packaging/**`（本 lane 的 runner、analysis、round-1/2 证据、artifacts）
- `docs/reviews/v29-g6-preflight-packaging-report.md`（本报告）

没有修改 `v29/.scratch/g5-executor-wp1/package`、pinned install SQL/control、step 14/15/16 文件、`executor_ddl_manifest.json`、`runtime_manifest.json`、`v29/wasm/**`、`v29/migrations.py`、G0/G5 冻结文件或 shared `pgembed` prefix；没有 commit/push。disposable PG 18.4 的 Unix socket 临时目录位于 `/tmp/v29s-*`，由 harness 在 cluster 销毁时删除，不属于仓库保护路径。

## 10. 对 G6 正式实现的建议

1. G5/G6 继续以 pinned 1.0.0 SQL/control 为 canonical extension artifact；`cargo pgrx schema`/`package` 只做兼容性检查，不作为 install SQL 来源。
2. 在 G6 正式实施前完成第 7.1 节的 packaging staging 修正，确保 clean scratch 可以离线重建并复验 G5 package。
3. 对 G6/G7 新增的 native 入口，先决定 extension 版本策略：如果新增/改名 native member，使用新 extension version + upgrade script + additive migration；不要修改 1.0.0 install SQL 或回写 step 15 digest。
4. 保留 step 15 的 install SQL/control/member digest guard 与 `executor_ddl_manifest.json` 的 pin；继续把 named-argument 兼容性纳入 packaging gate（至少检查 `pg_proc.proargnames`/`pg_get_function_arguments` 与 manifest 的预期一致）。
5. 将 release dylib 字节一致性继续标为 `observed`，除非另行决定投入可复现构建。

## 11. Evidence index

所有证据都在本任务 lane 内（`v29/.scratch/g6-preflight/packaging/`）：

- `baseline.json`：实际 HEAD、工具链、环境变量、任务开始时保护路径 digest。
- `round-1/summary.json`、`round-2/summary.json`：每轮命令、退出码、passed line、protected/shared 前后状态。
- `round-{1,2}/logs/*.out|err|exit`：11 个 gate 的原始输出与退出码；`gates-console.log` 为摘要。
- `round-{1,2}/redirect/g5-executor-wp1/executor-registry/rounds.json`：fresh/replay/restart/upgrade/negative 事实。
- `artifacts/round-{1,2}/SHA256SUMS`、`generated--1.0.0.sql`、`pinned--1.0.0.sql`、`pgagent_wasm.control`、`pgagent_wasm.dylib`。
- `round-{1,2}/schema/pgrx-schema.sql` 与 `pgrx-schema.exit`。
- `analysis/artifact-comparison.json`、`analysis/catalog-snapshot-pinned-round-{1,2}.json`、`analysis/generated-candidate.json`、`analysis/candidate-catalog-comparison.json`、`analysis/final-summary.json`。
- `runner/run_gate.py`、`runner/run_gates.py`、`runner/stage_package.py`：lane-local 重定向与 staging 脚本。
- 本报告：`docs/reviews/v29-g6-preflight-packaging-report.md`。

