# V29 G5 Executor 架构与迁移裁决（2026-12-26）

**裁决来源：** RepoPrompt Oracle，chat `untitled-chat-96D5E0`（基于 `pg-agent` 上下文）
**裁决基线：** `cb7751f`（当时 `main` / `origin/main`）
**目标平台：** PostgreSQL 18.4
**状态：** A–D 四项架构/迁移决策已定；executor deep plan **HOLD**，需先关闭 §7 的工程前置；production executor 尚未实现/启用。

> **Post-closeout addendum (2026-12-26):** version 16
> `0016_g5_g3_g4_association_reads` is an additive grant-only step for the optional
> G3/G4 association reads (D-G5-18). The A–D decisions remain unchanged; the `g5`
> profile now applies through 16 and the unknown probe is 17.

## 1. 四项唯一裁决

| 编号 | 事项 | 裁决 |
|---|---|---|
| **A** | Executor 架构 | PostgreSQL 18.4 库内 Rust/pgrx extension，名称 **`pgagent_wasm`**；crate root `v29/wasm/pgagent_wasm/`；`crate-type = ["cdylib"]` 只是 PG extension 的构建产物，不是 Python ctypes 架构 |
| **B** | Executor migration | **version 15**，`0015_wasm_executor`，domain `wasm`，`depends_on=(14,)`，SQL `sql/schema_v2_executor.sql`；unknown probe 移到 **16** |
| **C** | 0006 / approval | `0006_wasm.sql` 永久只读 candidate，不执行、不复制成新 G0 candidate、不改 G0 freeze index；step 15 独立建所需对象；approval authority 永远留在 `v29_cordis.wasm_artifact_approvals` |
| **D** | Native toolchain | **cargo-pgrx 0.20.1 + pgrx 0.20.1 + pgrx-pg-sys 0.20.1 + Rust 1.99.1 + Wasmtime 44.0.0 + PostgreSQL 18.4** |

## 2. A：pgrx 库内扩展

固定形态：

| 项目 | 值 |
|---|---|
| extension / crate | `pgagent_wasm` |
| crate root | `v29/wasm/pgagent_wasm/` |
| native entry | `v29/wasm/pgagent_wasm/src/lib.rs` |
| PostgreSQL feature | `pg18` |
| server | 18.4，`server_version_num=180004` |
| extension version | `1.0.0` |
| Wasmtime | `44.0.0` |
| guest world | `pgagent:fiber-core@1.0.0#fiber` |
| guest imports / WASI | zero-import / disabled |

明确禁止：Python `ctypes`/`cffi` 加载 G5 executor；Python 进程内执行 Wasmtime；独立 Wasmtime executor 进程；subprocess 转发；把 executor 合并进 `v29/exec/native`；在 PostgreSQL backend 内启动外部 resolver CLI。Python 仅保留 migration、构建编排、envelope 构造、测试和 evidence harness 职责。

`v29/migrations.py` 继续是唯一 migration orchestrator。Extension 只注册必要 native binding；业务表、索引、约束、业务函数、ACL、trigger 由 step 15 管理。Step 15 在已有 step 14 schema 上执行 `CREATE EXTENSION pgagent_wasm WITH SCHEMA pgagent_wasm VERSION '1.0.0';`；不重复建 schema，不接管 step 14 已有对象，不用 `IF NOT EXISTS` 掩盖预安装/未知安装；extension control 为 `relocatable=false`、`trusted=false`；不向业务角色授予 superuser。

唯一生产执行入口：`pgagent_wasm.execute_step(bytea) RETURNS bytea`，授权 `v29_wasm_executor`；私有 pgrx binding `pgagent_wasm._execute_step_native(bytea)` 仅由受控入口调用。Step 14 的 `artifact_admission_verify`、`v29_cordis.wasm_artifact_approval_require` 保持原 ACL。外层 `execute_step` 为 `SECURITY DEFINER`（owner `v29_wasm_extension_owner`）；私有 native binding 为 `SECURITY INVOKER`；Cordis 私有 helper 由 `v29_cordis_executor` 持有；receipt helper 由 `v29_wasm_receipt_writer` 持有。全部固定安全 `search_path`、显式限定跨 schema 引用、`REVOKE ALL FROM PUBLIC`；`v29_wasm_executor` 不获得 approval/artifact/receipt 表的直接 DML；不暴露通用 SPI、任意 SQL、任意文件路径或任意 cwasm 反序列化接口。不得把 step 14 的 verify/require 重写成另一套 Rust approval 算法。

执行前信任链（step 15 强制顺序）：

```text
受信 execution context
  → 读取并校验 artifact/descriptor/immutable source
  → Native pinned resolver 重算完整 actual surface
  → 独立解析 pinned expected.wit
  → 完整 V29SURF/model-1 payload equality
  → artifact_admission_verify
  → 校验 logical artifact/build/builder/build policy
  → 校验 exact attestation/cwasm/engine/compiler
  → 锁定对应 approval，调用 approval_require
  → 确认返回的 approval_id 与 attestation 精确一致
  → 安全加载已验证 Component
  → fresh Store / fresh Instance
  → guest step
  → 验证输出/预算/receipt
```

要求：重新验证实际 source bytes，而非文件名/mtime/长度；native resolver 使用冻结 singleton parser coordinate；expected WIT 来自受校验的 repository package，不接受 caller inline expected surface；actual/expected 比较完整 canonical payload，不仅比较名称或 digest；cwasm 必须来自受信 builder 且反序列化对象是同一份不可变字节；`approval_require` 返回的 `approval_id` 必须等于当前 attestation 绑定的 approval；任意失败不得进入 guest（包括可能执行 guest 初始化代码的 instantiation）。

Approval revoke 动作边界：executor 在 action boundary 对目标 active approval 取得 `FOR SHARE` 行锁，锁定后执行最终 require 和 exact binding 校验，持锁至当前执行事务结束；撤销/supersede 先完成则执行拒绝，执行先取得锁则状态变更等待事务结束；不得沿用陈旧缓存或在锁竞争后凭旧 snapshot 放行。

与 G3/G4 的身份边界：

| Identity | 唯一来源 | G5 行为 |
|---|---|---|
| `principal` | PostgreSQL 登录身份及 G4 权威 | 重推/验证，不接受插件自报 |
| `session_id` / `run_id` | G4 | 只读关联 |
| `effect_id` | Cordis | 只读引用 |
| `external_execution_id` | G3 adapter/ledger | 只读关联已有映射 |
| `attempt` / `fence` / `generation` | G3/G4 权威 | 通过受信上下文验证，不由 caller 指定 |
| permit / IdleGuard | G3 native owner | 不进入 SQL/envelope/receipt |
| `admission_id` | step 14 | 验证引用 |
| `approval_id` | step 14 | require 返回后精确绑定 |
| `step_execution_id` | G5 native host | 每个实际 step/attempt 由 host 生成 |

不得沿用 v26 `w2_execute_step` 的 caller-supplied `execution_id`/`attempt` 接口。Executor 请求只能携带受控引用、输入和受约束执行参数；权威 attempt/fence/run state 必须从既有受信调用链取得并校验。纯库内 wasm 执行不额外制造 V25 external dispatch/claim/boundary。

禁止建立第二套 authority：不创建第二个 execution ledger、session/run 状态机、command request receipt；不写 `v29_cordis.requests`；不独立签发 approval；不保存/重建 G3 permit；不复制 G3/G4 权威 identity；不建跨 schema FK。`pgagent_wasm.step_receipts` 是 guest execution evidence，不是 command receipt，也不是 G3 settlement ledger。

v26 复用裁决：

| v26 资产 | 裁决 | V29 处理 |
|---|---|---|
| W2 `validate_chain` | PORT | 移植六段验证顺序与 fail-closed invariant，重写为 V29 catalog/API |
| W2 `runtime_manifest.rs` | PORT | 移植 runtime coordinate 重算与固定配置校验 |
| W2 fresh Store/Instance | PORT | 每 step、每 attempt 新建实例 |
| W3 `ResourceLimiter`、fuel、epoch | PORT | 重新实现预算机制并在 PG18.4 重新验证 |
| W3 PG error firewall | PORT | 移植错误隔离原则，重新验证 pgrx 0.20.1 API |
| W2 SPI 查询/旧 catalog | CONSULT | 不直接复制旧表名/字段/approval 查询 |
| W2 fixture generator | CONSULT | 重建 V29 正负向量/tamper cases |
| W6 runtime manifest/ABI 方法 | CONSULT | 采用坐标/重算方法，不接受旧 ABI evidence |
| `w2_known_reuse_control` | RETIRE | 仅可作为测试敏感性反例，不进入生产 |
| W2 `JsonB` execution wire | RETIRE | 改为 frozen deterministic CBOR execution envelope |
| 旧 `pgagent:fiber@0.1.0` | RETIRE | 严禁作为 G5 合格 ABI |
| v26 `vendor/`、`patch.crates-io` | RETIRE | 不导入 V29 production dependency graph |
| spike debug/fault SQL API | RETIRE | 不暴露生产调试入口 |

## 3. B：migration 15

```text
version         = 15
step_name       = 0015_wasm_executor
domain          = wasm
schema_filename = sql/schema_v2_executor.sql
depends_on      = (14,)
sparse          = True
deferred        = False
g1_required     = False
```

- 在 `v29/migrations.py` 增加对应 `MigrationCatalogEntry(15, "0015_wasm_executor", "wasm", "registrar_file", ("sql/schema_v2_executor.sql",), (14,), True, False, False)`。
- `G5_ADMISSION_REQUIRED_VERSIONS = G4R_REQUIRED_VERSIONS | {14}` 保留作 admission baseline；`G5_REQUIRED_VERSIONS = G5_ADMISSION_REQUIRED_VERSIONS | {15}`；`g5` profile 为 `1..5,7..15`；`g1` 仍 `1..5`；`g2..g4r` 保持各自集合；version 6 始终 reserved/deferred。
- unknown probe 从 15 移到 **16**（`0016_unknown`）；同步检查 `v29/migrations.py`、`v29/tests/test_contracts.py`、G4R successor static gate、G5 registry gate 及所有 `15 not in MIGRATION_CATALOG` active negative probes；新负例用 `unknown_version = max(MIGRATION_CATALOG) + 1` 并断言为 16。
- 不新增 registrar 模块；继续用 `v29/wasm/pgagent_wasm/migrations.py`，在 version 14 后追加 `MigrationStep(15, "0015_wasm_executor", "sql/schema_v2_executor.sql", "wasm", (14,))`。SQL 使用独立 marker `-- v29-migration-step: 0015_wasm_executor`，不包含 BEGIN/COMMIT，不自行写 version marker。
- 新增独立 step 15 guarded manifest/validator；step 14 的 `schema.sql` 和 digest 保持不变（当前 digest `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d`），不得修改原 `ddl_manifest.json` 来追加 executor。Step 15 validator 需校验 extension 名称/版本/schema、control/install SQL digest、native binding 的 probin/prosrc/参数/返回类型、extension member inventory、`pgagent_wasm.*` 与 `v29_cordis.*` 两 namespace、native binary 与构建 manifest、owner/ACL/search_path，以及禁止未登记 native SQL function。

## 4. C：0006 与 approval FK

- `docs/designs/v29-g0/sql/0006_wasm.sql` 和 `docs/reviews/v29-g0-reference-freeze.md` 保持字节不变；不修改、不执行、不复制成新 G0 candidate、不更新 G0 freeze index；step 15 是新的 executable successor migration，不是 0006 的启用或重编号。
- 对象处置：

| 0006 对象 | 最终归属 | Step 15 |
|---|---|---|
| `artifact` | `pgagent_wasm.artifact` | 新建、重新定义 |
| `artifact_build` | `pgagent_wasm.artifact_build` | 新建、重新定义 |
| `artifact_approval` | `v29_cordis.wasm_artifact_approvals` | 禁止新建，使用 step 14 |
| `artifact_build_attestation` | `pgagent_wasm.artifact_build_attestation` | 新建、重新定义 |
| `query_registrations` | 后续 G7 | 不建 |
| `step_receipts` | `pgagent_wasm.step_receipts` | 新建、重新定义 |
| `step_query_logs` | 后续 G7 | 不建 |

Step 15 后 `pgagent_wasm` 业务表为七张：`expected_wit_contracts`、`artifact_admissions`、`artifact_admission_rejections`、`artifact`、`artifact_build`、`artifact_build_attestation`、`step_receipts`。G5 为 zero-import Core，不提前建立 query authority/registration/log/capability handle。

- 0006 的两个 FK（`artifact_build_attestation_exact_approval_fk`、`step_receipts_exact_approval_fk`）永久废弃，不改指 Cordis approval，不建跨 schema FK。`approval_id` 作为不可变逻辑引用；加载/执行/receipt append 时重新验证完整绑定；`wasm_artifact_approval_require` 是唯一 active approval verdict；本 schema 内 artifact→build→attestation→receipt 使用精确复合 FK。Step 14 的“无 approval column”审计继续保护 admission 表；step 15 仅允许 attestation/receipt 等 evidence 对象有白名单 `approval_id` 引用，不允许 `approved_by`、approval lifecycle 或第二 approval writer。
- 必须补齐 builder/build policy 绑定：step 15 在 `v29_cordis` 新增不可变 `wasm_build_bindings`（`approval_id` PK、`admission_id`、`logical_artifact_id`、`approved_builder_identity`、`build_policy_digest`、`build_policy_version`）；该表是现有 approval 的不可变扩展明细，不是第二个批准主体。禁止增加 `state`、`approved_by`、`revoked_by`、`superseded_by`、独立 approval_id 签发器或独立 active approval 判定。通过窄 Cordis approval-for-execution API 在同一事务内调用 step 14 原 `wasm_artifact_approve`，验证 artifact/admission/builder/build policy，创建该 approval 的 build binding。已有 admission-only approval 不得自动升级为可执行批准；缺少明细时拒绝执行，需明确 revoke/reapprove 流程，不得静默补授权。此 build policy 是 artifact 构建供应链约束，不是 G7 capability policy，不引入 P5 授权词汇。
- 四张新表边界：`artifact` 绑定 admission、raw source digest、canonical descriptor bytes/digest、ABI、world、language、build policy、CAS visibility；`artifact_build` 精确绑定 logical artifact、engine fingerprint、compiler options、cwasm digest、build status、CAS reference；`artifact_build_attestation` 不可变绑定 exact build/approval/builder identity/build evidence；`step_receipts` 绑定 host-generated step identity、exact build/attestation/approval、ABI、input/output commitment、fuel、budget usage。不复制 0006 的宽松 loader DML grants；所有新写入通过窄 API；不可变身份列由约束/trigger/ACL 共同保护；CAS 存实际不可变字节，PostgreSQL 存 digest/索引/状态。

## 5. D：Native toolchain

| 组件 | 精确版本 |
|---|---|
| PostgreSQL server/headers/pg_config | 18.4，同一 distribution |
| Rust | 1.99.1 |
| cargo-pgrx | 0.20.1 |
| pgrx | `=0.20.1` |
| pgrx-pg-sys | `=0.20.1` |
| pgrx-macros | `=0.20.1` |
| Wasmtime Rust crate | `=44.0.0` |
| wasmparser | `=0.263.0`（admission resolver） |
| wit-parser | `=0.263.0`（admission resolver） |
| wasm-tools | 1.263.0（构建/验证工具） |

选择 0.20.1 + Rust 1.99.1，不回退 0.19.1：当前安装的 cargo-pgrx 是 0.20.1；Rust 1.99.1 满足 pgrx 0.20.1 的 MSRV；v26 的 0.19.1 是历史验证坐标，不是 V29 必须继承的生产 ABI；当前缺少 cargo-pgrx 0.19.1 二进制，vendor 中 pgrx library 源码不能替代 CLI；G5 原本就需重新验证 ABI/PG firewall/budget/trust chain；保留 Wasmtime 44.0.0 避免同时升级 pgrx 与 Wasmtime 两条 runtime 轴。不使用本机 Wasmtime CLI/C API 51.0.0 代替 Rust crate 44.0.0。不修改 `v26/toolchain-lock.toml`、`v26/w2/pgrx/Cargo.toml`、`v26/w2/pgrx/vendor/**`；v26 保持历史可复现性，迁移的是 V29 实现。

Cargo 基线：`edition="2024"`、`rust-version="1.99.1"`、`crate-type=["cdylib"]`、`default=["pg18"]`、`pg18=["pgrx/pg18"]`、`pgrx="=0.20.1"`、`wasmtime="=44.0.0"`（default-features=false，features runtime/cranelift/component-model）、`wasmparser="=0.263.0"`、`wit-parser="=0.263.0"`；`pgrx-pg-sys` 通过 pgrx 精确依赖与 Cargo.lock 锁定，不额外引入第二套 pg-sys；Wasmtime 内部传递 parser 依赖不得替代 admission singleton resolver。

离线构建：`RUSTUP_TOOLCHAIN=1.99.1`、`CARGO_NET_OFFLINE=true`、显式 `PGRX_PG_CONFIG_PATH` 指向 PG 18.4；首次生成 Cargo.lock 仅允许 offline resolution，后续 `--locked --offline`；校验 cargo-pgrx/pgrx/pg-sys 版本一致；记录 CLI/compiler/PG headers/native library/resolver/依赖 integrity hash；不复制 v26 vendor；不升级/安装/补拉依赖；不运行会污染共享 PostgreSQL 安装目录的默认 `cargo pgrx install`；构建产物进入私有 staging，用隔离 PG18.4 副本安装测试（PGDATA 与 `$libdir`/`sharedir/extension` 不同）。如果 0.20.1 完整离线依赖闭包缺失，结果为 `toolchain_incomplete`，停止构建；不回退 0.19.1、不混用 0.20.1 CLI 与 0.19.1 crate、不伪造通过。

## 6. 主要文件变更范围

新增/修改（实施阶段）：

```text
v29/wasm/pgagent_wasm/{Cargo.toml,Cargo.lock,rust-toolchain.toml,toolchain.lock,
  pgagent_wasm.control,executor_ddl_manifest.json,runtime_manifest.json}
v29/wasm/pgagent_wasm/sql/{pgagent_wasm--1.0.0.sql,schema_v2_executor.sql}
v29/wasm/pgagent_wasm/src/{lib,runtime,resolver,trust_chain,executor,budget,firewall,receipt}.rs
v29/tests/{test_wasm_executor,test_g5_executor_registry,test_g5_executor_role_audit,
  test_g5_executor_trust_chain,test_g5_executor_budget,test_g5_executor_firewall}.py
docs/reviews/{v29-g5-conformance-matrix.md,v29-g5-deviation-ledger.md}
v29/migrations.py
v29/wasm/pgagent_wasm/migrations.py
v29/tests/test_contracts.py
v29/tests/test_g5_registry.py
v29/README.md
```

`contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 继续作为独立 expected WIT authority，不得另建可独立演进的 core world 定义。

明确禁止修改：`docs/designs/v29-g0/sql/0006_wasm.sql`、`docs/reviews/v29-g0-reference-freeze.md`、`v29/wasm/pgagent_wasm/sql/schema.sql`、`v29/wasm/pgagent_wasm/ddl_manifest.json`、`v29/wasm/pgagent_wasm/expected_contract_manifest.json`、`v29/exec/native/**`、`v26/**`，以及冻结 G0 carrier、G1–G4 SQL/manifest/历史证据。正式实现前按总体设计 §13.4 完成逐路径增量范围登记；不能通过修改既有 0006 或历史 freeze index 完成。

## 7. 进入 Executor Deep Plan 的前置条件（HOLD）

架构/迁移决策已完成，但 **executor deep plan 仍 HOLD**，需先完成：

1. 固定并验证 native toolchain 离线闭包（0.20.1 / Rust 1.99.1 / PG18.4 / Wasmtime 44.0.0）。
2. 固定 resolver binary digest，补齐独立 expected/actual semantic resolution 证据。
3. 完成 deterministic CBOR profile 冻结。
4. 补齐 admission 双轮完整 reproduction 和新增路径范围登记。
5. 进入 G5 executor 正式 deep plan。
6. 按本裁决实施 version 15、native executor、trust chain、budget、firewall 和 receipt。

不得通过先使用 JSON receipt、临时 resolver digest 或跳过 gate 的方式绕过前置条件。

## 8. 验证门禁（实施后必须执行）

- **Toolchain**：`rustc`/`cargo` 1.99.1、`cargo pgrx` 0.20.1、PG18.4/`server_version_num=180004`、`wasm-tools 1.263.0`；`cargo metadata --locked --offline`、`cargo tree --locked --offline`、`cargo build --release --locked --offline --no-default-features --features pg18`；证明版本闭包、native linking、PG18.4 实际加载。
- **冻结/回归**：`validate_g0_artifacts.py`、`validate_pgagent_component_freeze.py`、`v29.migrations accept`、`accept --profile g2`、`test_contracts.py`、`test_g3_registry_catalog.py`、`check_g3_regression.py --through G3-S8 --full`（遵守 D-G5-06，不省略 `--through`）。
- **Admission 不退化**：`test_g5_expected_contract.py`、`test_g5_registry.py`、`test_g5_admission.py --live`、`test_g5_role_audit.py --live`、`test_g5_approval.py --live`、`test_g5_trust_chain_matrix.py --live`。
- **Migration/extension**：`accept --profile g5` 期望 `applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15`；覆盖 fresh install、14→15 upgrade、replay、unknown 16 拒绝、version 6 deferred、extension 缺失/版本错误/digest 漂移拒绝、native DDL 失败无部分对象/无 15 marker、step 14 digest 不变、无未登记 extension member、无第二 approval/ledger/session/command receipt authority。
- **Executor**：`test_wasm_executor.py --live`、`test_g5_executor_trust_chain.py --live`、`test_g5_executor_budget.py --live`、`test_g5_executor_firewall.py --live`；最低硬门槛包括 guest 在 PG18.4 backend 内（PID 对应）、六段验证任一失败零 guest entry/零完整 receipt、semantic resolver 拒绝名称同而签名/类型/resolved graph 不同、revoked/superseded/旧 grant/错误 builder/policy/attestation 拒绝、fresh Store/Instance、zero-import/WASI-off、fuel/memory/table/bytes/depth 限制、compile/instantiate、PG error firewall、QUERY_CANCELED/外层 abort 正确传播、FATAL 不吞、domain write/receipt 同事务、approval revoke 与 execution action boundary 并发顺序、两轮 clean runs。Wall-clock 仍 coarse/best-effort，RSS/native heap 仍 observed，不得包装为 hard guarantee。

## 9. 仍需用户拍板的事项

**没有剩余的架构、版本、migration 或 approval 归属选择需要用户再次拍板。** 后续依赖闭包验证、resolver pin、CBOR 冻结、范围登记及正式审批程序属于执行前置与治理要求，不是重新开放 A–D 技术选择的理由。

## 10. 结论

| 决策 | 状态 |
|---|---|
| G5 pgrx 库内执行架构 | GO — 已裁决 |
| Version 15 migration 分配 | GO — 已裁决 |
| 0006 与 approval FK 处置 | GO — 已裁决 |
| Native toolchain 版本 | GO — 已裁决 |
| Executor 前置收口工作 | GO — 可以立即开展 |
| 正式 executor deep plan | HOLD — 满足 §7 后进入 |
| Production executor 实现 | 已实现，WP6 两轮证据成立（applied 至 15，step 14/15 digest 与 resolver pin 一致）— production activation 仍未授权 |
| Production activation | 未授权、未启用 |

**最终技术路线固定为：PostgreSQL 18.4 backend + pgrx 0.20.1 + Rust 1.99.1 + Wasmtime 44.0.0 + migration 0015_wasm_executor。**
