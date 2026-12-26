# V29 G5 Executor 架构与迁移裁决（2026-12-26）

**裁决来源：** RepoPrompt Oracle，chat `untitled-chat-947F17`
**裁决基线：** `cb7751f`（`main` / `origin/main`）
**目标平台：** PostgreSQL 18.4
**适用范围：** V29 G5 production Wasm executor 的架构与 migration 选择
**状态：** ACCEPT — 可以进入 G5 executor Deep Plan / 分阶段实现；不表示 executor 已完成，也不表示生产激活。

## 1. 唯一裁决

| 事项 | 裁决 |
|---|---|
| **A. 执行架构** | PostgreSQL 18.4 库内 **pgrx extension `pgagent_wasm_executor`**；Python 不进入 Wasm 执行链，不复用 G3 的 Python `ctypes` cdylib 架构 |
| **B. Migration** | 新增 **`0015_wasm_executor`**，`depends_on=(14,)`；`G5_REQUIRED_VERSIONS` 增加 15，`g5` profile 为 `1..5,7..15`；unknown probe 移到 **16** |
| **C. 0006 / approval** | `0006_wasm.sql` 永久保留为冻结的 G0 candidate，永不执行/原地修改；step 15 独立写最小 executor DDL；永不创建 `pgagent_wasm.artifact_approval` 及其两个 FK；approval 唯一 authority 保持 `v29_cordis.wasm_artifact_approvals` |
| **D. 工具链** | 统一 **pgrx 0.19.1 + cargo-pgrx 0.19.1 + pgrx-pg-sys 0.19.1 + Rust 1.96.0 + Wasmtime 44.0.0 + PostgreSQL 18.4**；禁止用已安装的 cargo-pgrx 0.20.1 代替 |

## 2. A：pgrx 库内扩展

固定工程结构：

```text
v29/wasm/pgagent_wasm/                      # 已有 admission/approval/trust-chain
├── sql/schema.sql                          # step 14，保持职责不变
├── sql/0015_wasm_executor.sql              # 新增 step 15
└── executor_migration.py                   # 新增 registrar

v29/wasm/pgagent_wasm_executor/             # 新增 pgrx extension
├── Cargo.toml
├── Cargo.lock
├── rust-toolchain.toml
├── pgagent_wasm_executor.control
├── src/{lib,authority,executor,host,limits}.rs
└── tests/
```

- extension 名称：`pgagent_wasm_executor`；schema：`pgagent_wasm`；初始版本 `1.0.0`；`relocatable = false`；pgrx feature `pg18`；Wasmtime `44.0.0`。
- 唯一生产执行入口：`pgagent_wasm.execute_step(jsonb) RETURNS jsonb`，`VOLATILE`、`PARALLEL UNSAFE`、固定 `search_path`、`REVOKE EXECUTE ... FROM PUBLIC`，只授权指定 runtime dispatch role。
- `verify` 只读；`require` 强制验证；`execute_step` 必须在可信上下文中调用 canonical require，成功后才实例化/执行 Wasm。不得保留第二套 Rust approval 算法。
- 授权、artifact digest、WIT/context digest 校验、artifact 读取和 Wasm 实例化必须在同一个受控 PostgreSQL transaction 内，防止 TOCTOU；不得使用先前 Python verify 结果或缓存 approval 作为当前执行授权。
- pgrx 生成的动态库是 PostgreSQL extension 的构建产物，不是被禁止的 Python `ctypes` 架构；Python 可继续做 migration/orchestration/管理/测试，但不能承担生产执行或最终授权判定。
- 与 G3/G4 的边界：只消费 G3 `effect_id`/`external_execution_id`/attempt/fence/permit、G4 principal/session/run/generation 和外部已分配的 wasm `step_execution_id`；不 mint、不续期、不复制第二套 ledger/session/receipt，不写 `v29_cordis.requests`，不建跨 schema FK 复制 G3/G4 身份。
- v26 复用：port pgrx/PG18 构建、Wasmtime 初始化/资源限制、WIT 绑定、错误边界；consult SQL/部署/兼容性经验；retire v26 自有 approval、执行身份、receipt authority、旧权限模型和旧执行路径。`v29/exec/native` 的 Python ctypes 架构不作为 G5 executor 复用对象。
- 安全边界：每次执行 fresh `Store`/instance；fuel/memory/stack/IO/host-call 限制；PG cancel/statement timeout 协同；参数化 SPI；只读 query registration；默认关闭 WASI；禁止 guest 自由文件/网络/env/进程访问和任意 SQL。Wasmtime 与 PG backend 的 signal/trap/线程/栈/错误展开兼容性必须在扩大实现前通过独立 P0 门禁。

## 3. B：migration 15

- `version=15`；`step_name=0015_wasm_executor`；`depends_on=(14,)`；domain 沿用 step 14 的 wasm domain，不新建 domain；registrar 为 `v29/wasm/pgagent_wasm/executor_migration.py`。
- `G5_REQUIRED_VERSIONS = G4R_REQUIRED_VERSIONS | {14, 15}`；`g5` profile 为 `1..5,7..15`；`g1` 仍为 `1..5`；`g4r` 等既有 profile 不变。
- unknown probe 从 15 移到 **16**（`0016_unknown`）；version 6 继续 reserved/deferred，禁止用 `set(range(1,16))` 等写法误纳入 6。
- step 14 继续拥有 admission/rejection/approval trust-chain/WIT/verify/require；step 15 只负责 executor 接入、执行辅助对象、受限 query registration、运行入口和 ACL，不重写 14，不替代 admission/approval authority。
- step 15 必须在 extension 安装失败/版本不匹配/缺少 14 时失败且不记录成功 migration；数据库 migration 不编译 Rust、不下载依赖、不复制系统动态库、不执行 OS 命令。

## 4. C：0006 与 approval FK

- `docs/designs/v29-g0/sql/0006_wasm.sql` 永久保留为只读历史 candidate；不执行、不原地修改、不整体复制后删 FK、不更新 G0 freeze hash、不打开 version 6。采用语义级 copy-on-write：step 15 独立编写最小 executor DDL，取必要语义但不继承旧 authority。
- `pgagent_wasm.artifact_approval` 永不作为 V29 production 表创建；指向它的两个 FK 永不物化；不把两个 FK 改指 Cordis approval，也不在 `pgagent_wasm` 建 approval 镜像表。
- approval 唯一 authority：`v29_cordis.wasm_artifact_approvals`；执行时通过 canonical require/权威引用和 digest 校验，不用 FK 存在性替代当前授权检查。
- step 15 仅新增三张最小 executor 辅助表：
  - `pgagent_wasm.executor_artifacts`：实际可执行 Wasm bytes + 内容完整性；不包含 approved/trusted/active 状态；每次执行重验 digest；
  - `pgagent_wasm.executor_query_registrations`：受限 host query 定义，绑定 query identity/version/参数/结果类型/WIT contract；禁止 guest 任意 SQL 和原地替换后沿用旧授权；
  - `pgagent_wasm.executor_step_query_logs`：非权威执行观测日志；不存可重放 permit/凭据/敏感原始输入，不作为授权、effect 完成或 step 成功判断依据。
- 不新建 `artifact_build` / `artifact_build_attestation` / `step_receipts` 等独立 authority；消费已有 admission/trust-chain 的 build/attestation 证据，execution evidence 返回给原有 receipt 权威路径。若现有 trust-chain 无法提供必需绑定或 receipt 接口，阻止对应执行链进入可用状态，补齐原 authority，而不是由 executor 另建一套。

## 5. D：工具链统一

固定版本矩阵：

| 组件 | 唯一允许版本 |
|---|---|
| PostgreSQL server/headers/`pg_config` | 18.4 |
| Rust | 1.96.0 |
| `cargo-pgrx` | 0.19.1 |
| `pgrx` | `=0.19.1` |
| `pgrx-pg-sys` | `=0.19.1` |
| `pgrx-tests`（如使用） | `=0.19.1` |
| `wasmtime` | `=44.0.0` |
| pgrx PG feature | `pg18` |
| Cargo resolution | 提交 `Cargo.lock`，locked/offline |

- 选择 0.19.1 + Rust 1.96.0 的理由：匹配 v26 已有 pin、已有 pgrx 0.19.1 源码/vendor 和 Rust 1.96 最低版本；避免同时做 pgrx/Rust/vendor 升级。当前安装的 cargo-pgrx 0.20.1 不应决定生产 pin。
- 隔离安装 cargo-pgrx 0.19.1 到独立工具目录（例如 `~/.local/pg-agent/v29-g5-tools`），不覆盖全局 0.20.1；使用 `cargo +1.96.0 install cargo-pgrx --version '=0.19.1' --locked --offline --root <tools>`；验证 `cargo-pgrx --version` 和 `cargo +1.96.0 pgrx --version` 均为 0.19.1。
- 如果本地离线缓存不完整：按“检查已有缓存/v26 vendor → 清点缺失精确版本/checksum → 受控补齐离线包 → 重新 `--locked --offline` 安装 → 保存版本/依赖/产物摘要”的顺序处理；在此之前状态为 `BLOCKED_TOOLCHAIN_BOOTSTRAP`。
- 禁止：用 cargo-pgrx 0.20.1 构建 pgrx 0.19.1；把 pgrx 升到 0.20.1 适配已安装 CLI；使用默认 nightly；修改 v26 vendor 版本标识冒充匹配；删除 lockfile/放松 pin 求一次成功。
- 构建/安装边界：显式指定 PG 18.4 `pg_config`，禁止 PATH 隐式选择其他 PostgreSQL；`cargo pgrx package` 后在隔离 PG18.4 安装 extension 文件，再执行 migration 15；生产只消费受控构建产物。

## 6. 实施顺序（Deep Plan 固定为 WP1–WP6）

| WP | 内容 | 完成门禁 |
|---|---|---|
| WP1 | Toolchain bootstrap、PG18.4 extension 空载构建与安装 | 精确版本、离线构建、库内 SQL smoke |
| WP2 | Wasmtime 库内最小运行及 PostgreSQL backend 生存性 | trap、fuel、memory、取消、事务恢复 |
| WP3 | `0015_wasm_executor` registrar、DDL、ACL、profile | 14→15、fresh install、6 deferred、16 unknown |
| WP4 | Canonical require、artifact digest、上下文/撤销一致性 | 所有授权负例在 Guest 执行前阻断 |
| WP5 | 受限 WIT host imports、query registration、执行结果/日志 | 无任意 SQL、无第二套 authority |
| WP6 | G3/G4/G5 集成、完整回归、证据与架构复核 | 全部门禁通过，形成技术验收报告 |

WP1–WP2 必须先于扩大实现完成，避免大量 migration/业务逻辑完成后才发现 Wasmtime 与 PG backend 存在不可接受兼容性问题。技术探针不得提供绕过正式 require 的生产入口。

## 7. 最小验证要求

- Toolchain：Rust/cargo 1.96.0、cargo-pgrx 0.19.1、PG 18.4、`server_version_num=180004`、headers 与 server 一致。
- 构建：`cargo +1.96.0 metadata --locked --offline`、`cargo tree --locked --offline`、`cargo check --locked --offline`、`cargo +1.96.0 pgrx package --pg-config <PG18.4>`；pgrx 组件 0.19.1、Wasmtime 44.0.0、仅 `pg18`、无网络/无 nightly fallback。
- Migration：fresh `g5` 加载 `1..5,7..15`；已有 14 的数据库只执行 15；重复应用不重复对象；显式 6 仍 deferred；缺 14 时 15 拒绝；`0016_unknown` 拒绝；`g1` 仍仅 1..5；extension 缺失/版本不匹配/中途失败不留下成功 migration 记录。
- Extension 身份：`pgagent_wasm_executor 1.0.0` 在 `pgagent_wasm`；`pgagent_wasm.artifact_approval` 和 `pgagent_wasm.step_receipts` 为 NULL；`v29_cordis.wasm_artifact_approvals` 存在；executor 三张表无跨 schema FK。
- Authority 负例：无 admission/approval、approval 撤销、artifact/WIT/context digest 不一致、伪造 principal/session/run、stale generation/fence/attempt/permit、缺 `step_execution_id`、伪造 executor log、重复调用等必须在 Guest 执行前拒绝；授权失败时 guest execution/host call/authority writes 为零；成功/失败不得新增 Cordis request、approval 或 G3/G4 身份。
- Backend 生存性：fuel exhaustion、memory growth、stack exhaustion、trap、非法 host import、SPI error、query cancellation、statement_timeout、rollback、连续失败后合法执行均不得导致 backend crash/postmaster restart、跨请求状态泄漏或授权旁路。

## 8. 仍需用户拍板的事项

**没有。** 架构、extension/crate 名称、migration 15、version 6 历史地位、approval authority/两个旧 FK、executor 持久化范围、Rust/pgrx/Wasmtime pin、v26 复用范围和 G3/G4 身份边界均已裁决。

缺少 cargo-pgrx 0.19.1 离线材料、库内 canonical require 接入、Wasmtime signal 安全性和既有 receipt 接口核验属于工程验证事项，不是等待用户重新选择的架构问题。生产 activation/部署不在本裁决范围内；本裁决不表示 executor 已完成。

## 9. 结论

**ACCEPT：V29 G5 以 PostgreSQL 18.4 库内 `pgagent_wasm_executor` pgrx extension 为唯一执行架构，通过 `0015_wasm_executor` 接入已有 step 14 trust-chain，保持 Cordis approval 单一 authority，永久保留 version 6 冻结状态，统一采用 v26 已有工具链 pin。现在可以直接进入 G5 executor Deep Plan 与分阶段实现，无需再次进行架构选型。**
