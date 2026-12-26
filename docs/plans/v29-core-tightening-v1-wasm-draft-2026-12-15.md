---
id: v29-core-tightening-v1-wasm
type: core-patch
status: DRAFT / technical proposal only / no separate owner authorization required
target_design: >-
  docs/designs/v29-multilang-cordis-agent-2026-12-09.md
  §5.2、§6.1–§6.5、§7.1–§7.3、§11–§13、§14；只读引用，不修改
oracle_ids: [W2, W3, W6, W10, W7]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - repository-design-sections-and-current-schema-checked
    - external-reference-code-and-RustSec-claims-unverified
depends_on: [v29-wasm-abi-spike-v1]
blocks: []
owner_decisions: [OD-4, OD-5, OD-P1-1, OD-P1-2]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 Wasm core tightening v1（owner 决策草案）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件不授权代码、SQL、测试或设计文件修改。  
上游：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`docs/designs/v29-authority-matrix.md`、`docs/designs/v29-threat-model.md`。  
关联：`docs/plans/v29-wasm-abi-spike-v1-draft-2026-12-15.md`（W1）、`docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md`（W4）、`docs/plans/v29-capability-policy-v1-draft-2026-12-15.md`（W5/W9）、`docs/plans/v29-core-tightening-v1-g4-draft-2026-12-15.md`（P2：query context/session hygiene）。

## 1. Scope / Non-scope

本包只提出 W2、W3、W6、W10、W7 的 core normative delta：

- fresh mutable runtime layer；
- 闭集执行结果与 PG cancel/error 边界；
- 预注册只读 query 的唯一数据库访问面；
- host 侧 CBOR 规范化后再计算 receipt/evidence digest；
- Rust Component Model 工具链与可复现构建要求。

不包含 W1 WIT resource ABI 定稿，不开放 host import，不引入 query cursor、数据库写 capability、composition、OCI/sigstore 完整供应链，也不把 MCP/ACP/AG-UI 纳入核心。P4/P5 的 admission/policy digest 规则不在本包重复定义。

## 2. Normative delta

### INV-W2 Fresh mutable runtime layer

- **目标章节**：主设计 §6.2（拟替换 fresh 语义段）、§6.4（拟收紧 fresh attempt 预算语义）、§13 G5（拟增补门槛）。
- **拟文本**：
  1. 每个 step 的每个 attempt MUST 新建并独立销毁 `Store`、`Instance`、`ResourceTable` 和 WASI context；成功、业务错误、trap、cancel、timeout 后均不得把这些可变对象交给后续 attempt。
  2. 跨 attempt 可共享的对象只限 immutable `Engine`、immutable `Component` 和经当前 engine/build 坐标校验的 cwasm/编译缓存。
  3. **在 P3 以实测证明 `InstancePre` 不携带 attempt、Store、WASI、resource、revocation、budget 或其他可变状态之前，MUST NOT 跨 attempt 共享 `InstancePre`。** P3 的有利结论也只允许另提 core delta，不自动修改本条。
  4. 性能优化 MUST NOT 回退为可变 `Store`/`Instance`/`ResourceTable` pooling；WASI 默认全关的要求不变。
  5. `ResourceTable` index、guest handle integer 和其他 Store-local 表示 MUST NOT 作为跨 attempt 身份，也不得进入 receipt/evidence digest。
- **理由**：resource 失效、WASI 状态和 guest memory 隔离都依赖完整 fresh mutable layer；pgwasm 的 pooled slot 只能作为反例。来源：W2。

### INV-W3 Closed `ExecOutcome` and backend-survival taxonomy

- **目标章节**：主设计 §6.2（拟替换错误段）、§6.3（拟明确 admission 零 guest）、§6.4（拟区分 timeout/cancel/fuel）、§12（拟增补 receipt 分类）、§13 G5（拟增补全 variant 矩阵）；威胁模型 §5 `TM-WASM-002`（拟收紧）。
- **拟文本**：
  1. Wasm executor 的每个执行结果 MUST 归入下列闭集，禁止新增 `unknown`、`host_error` 等兜底 variant 掩盖分类失败：
     ```text
     ExecOutcome = Ok
                 | PgCancel
                 | PgStatementTimeout
                 | EpochDeadline
                 | FuelExhausted
                 | GuestTrap{code}
                 | PgErrorCaught(PG_TRY)
                 | HostPanic(Rust)
                 | AdmissionReject
     ```
  2. `PgCancel` 与 `PgStatementTimeout` 即使都表现为 SQLSTATE `57014`，也 MUST 由结构化 `reason_source` 区分；SQLSTATE 不能单独决定 outcome。`EpochDeadline` 不得仅因映射为 `57014` 就并入前两者。
  3. host import 内的可捕获 PG ERROR MUST 在最内层合法边界以子事务和 `PG_TRY/PG_CATCH` 收口，禁止 `siglongjmp` 穿过 Wasmtime/Rust 栈帧。Rust panic MUST 在设计的 Rust/FFI containment 边界收口，禁止 unwind 穿过 C/PostgreSQL 帧；无法建立该边界的构建或路径不得开放。
  4. `PgCancel`、外层 abort 和不可恢复 PG FATAL 的传播规则不得被普通 guest error 吞掉。不可恢复 FATAL 不属于 `PgErrorCaught(PG_TRY)`，不得伪造完整 step receipt，也不要求 backend 在 FATAL 后继续存活。
  5. `AdmissionReject` 发生在 guest 入口之前，只写 admission 失败事实，不写伪造的完整 step receipt。其余每个 variant 的 receipt 至少包含 `attempt_id`、`exec_outcome`、`reason_source` 和 artifact/build/ABI 坐标；仅携带下表允许的诊断字段，不记录 secret、raw prompt 或 guest memory。
  6. **同一 attempt 对所有 variant 都禁止自动重试。** 更高层只有在既有 replay/attempt 规则允许时才能显式创建新 attempt；同请求重放不得重执行。分类失败是实现缺陷并阻塞 G5，不得转换成新的 `unknown` outcome。
  7. pgwasm 文档、测试或实现不得作为 cancel、fresh 或 backend-survival 的正面证明；V29 必须在 PostgreSQL 18.4 backend 独立实测。

| `ExecOutcome` | 结构化 receipt 要求 | 同 attempt 自动重试 | backend 要求 |
|---|---|---|---|
| `Ok` | `exec_outcome=Ok`、canonical output digest、预算用量 | 不适用 | MUST 存活；同 session 后续调用可成功 |
| `PgCancel` | `reason_source=pg_cancel`、可含 `sqlstate=57014` | MUST NOT | MUST 存活；同 session 后续调用可成功 |
| `PgStatementTimeout` | `reason_source=pg_statement_timeout`、可含 `sqlstate=57014` | MUST NOT | MUST 存活；同 session 后续调用可成功 |
| `EpochDeadline` | `reason_source=epoch_deadline`、epoch/deadline 证据 | MUST NOT | MUST 存活；同 session 后续调用可成功 |
| `FuelExhausted` | `reason_source=fuel_exhausted`、fuel 预算/用量 | MUST NOT | MUST 存活；同 session 后续调用可成功 |
| `GuestTrap{code}` | `reason_source=guest_trap`、结构化 `trap_code` | MUST NOT | MUST 存活；同 session 后续调用可成功 |
| `PgErrorCaught(PG_TRY)` | `reason_source=pg_error_caught`、捕获边界和可公开 SQLSTATE | MUST NOT | MUST 存活；子事务已回滚，后续调用可成功 |
| `HostPanic(Rust)` | `reason_source=host_panic`、containment boundary；不记 panic payload | MUST NOT | MUST 存活；同 session 后续调用可成功 |
| `AdmissionReject` | admission outcome、结构化 reject reason；无完整 step receipt | MUST NOT | MUST 存活；不得进入 guest |

- **理由**：统一 `57014` 或字符串错误会混淆用户取消、预算耗尽和宿主缺陷，且无法证明错误边界安全。来源：W3。

### INV-W6 Pre-registered read-only query boundary

- **目标章节**：主设计 §7.1（拟澄清 DB capability 不签发）、§7.2（拟替换 query 边界段）、§11.1/§11.3（拟收紧无凭据约束）、§13 G7（拟增补 negative vectors）；威胁模型 §3 host import 行（拟收紧）。物理对象是现有 G0 candidate `pgagent_wasm.query_registrations` 的拟修订/收紧，不是新建注册表。
- **拟文本**：
  1. guest 只能以 host 签发、绑定当前执行上下文的 query handle 调用**预注册、预校验、只读**查询；handle 必须关联 `pgagent_wasm.query_registrations` 中的 `query_handle_digest` 及其注册行，不得由 guest 提供 SQL 文本。
  2. raw SQL、任意 SPI、仅以 `SELECT/WITH/VALUES/TABLE` 等前缀放行的 SPI、多语句、写 CTE、`FOR UPDATE`、volatile/危险函数 MUST 全部拒绝。
  3. guest MUST NOT 获得 connection、pool、transaction、独立 connection/transaction 的创建接口，也不得持有任何 PG DSN、role credential 或其他数据库 capability。
  4. 现有 candidate 注册行已绑定 `sql_digest`、`parameter_schema`、`result_schema`、`fixed_search_path`、`rls_identity` 及 time/row/byte cap；本包拟收紧其执行时重验与 snapshot 继承约束，snapshot 继承不能保证时 fail-closed，不另建同义注册字段。
  5. query result cursor/resource streaming 不在本包开放；结果保持 bounded bytes envelope。
  6. 本包只拥有 Wasm guest→host 的 raw query import boundary 与上述 registration object 的使用约束。`context_digest`、query context 的 canonical serialization、session/settings/catalog hygiene 由 P2 `v29-core-tightening-v1-g4` 的 INV-NW-01/NW-02 拥有；本包不重定义这些规则，双方 G7 vectors 必须联跑，且不形成第二 context authority。
- **理由**：前缀过滤无法阻止 writing CTE 等危险 SQL，独立连接/事务会破坏调用者快照与 PG 权威。来源：W6；与 P2 的边界交叉引用为 2026-12-15 修订。

### INV-W10 Host-canonicalized CBOR evidence

- **目标章节**：主设计 §5.2 deterministic CBOR 段（拟交叉引用）、§6.1 envelope 段（拟收紧）、§12 receipt 段（拟替换 digest 输入规则）、§13 G0/G5（拟增补向量）；统一 artifact 名称为 `v29-cbor-profile-v1`，其 G0 合同位置由 OD-5 决定。
- **拟文本**：
  1. guest 产出的 CBOR MUST 先由 host 按独立版本化的 `v29-cbor-profile-v1` 严格解码、schema 校验并确定性重编码；receipt/evidence digest 的输入 MUST 是 host 产生的 canonical bytes，不得直接是 guest 原始 bytes。
  2. 不符合 profile 或 envelope schema 的输入 MUST reject；不得通过修复重复键、猜测类型、Unicode 规范化、浮点归并或忽略未知字段进行 best-effort 修正。
  3. profile MUST 明确定义 integer range 与最短编码、map key 排序、indefinite length、duplicate key、UTF-8、float/NaN/-0、tag、bignum、unknown field 的接受或拒绝规则。它不得直接套用 §5.2 `canonical_json`，也不得宣称等同 ACT dCBOR。
  4. 对 profile 接受的两个语义相同表示，host 规范化后的 bytes 与 digest MUST 相同。若 profile 采用保守的唯一编码输入，则语义等价向量使用 envelope schema 明确定义的等价形式（例如省略有默认值的 optional 字段与显式给出该默认值），不得借非法编码制造等价。
  5. resource index、pointer、Store-local handle、host 语言 map 遍历顺序不得进入 canonical bytes 或 digest。
  6. 主设计 §5.2/§6.1 要求 profile 字节由 G0 冻结。无论 OD-5 选择哪个文档位置，都必须遵守 §10.4 的迁移纪律与 §13.3 的 G0 写入/变更边界，经显式 G0 change flow 将合同路径和 digest 纳入 freeze index；不得以 P1 附录或独立 addendum 绕过冻结。本草案不创建或修改任何 G0 文件。
- **理由**：跨语言 receipt/evidence 需要 host 收口确定性，而当前仓库没有完整 v29 CBOR profile。来源：W10。

### INV-W7 Locked Rust toolchain and reproducible build

- **目标章节**：主设计 §6.5 Rust 行（拟替换参考路线）、§13.4 G6（拟收紧 `toolchain.lock` 与构建门槛）、§14 风险 5（拟增补复现要求）。
- **拟文本**：
  1. Rust guest 的规范路线 MUST 为 `wasm32-wasip2 + wit-bindgen + wasm-tools`；不再把 `cargo-component` 作为推荐或必需路径。
  2. compiler target、Rust toolchain、`wit-bindgen`、`wasm-tools`、adapter/library、编译 flags 和 integrity hash MUST 锁入对应 `toolchain.lock`；Cargo.lock 继续必需。
  3. `wasm-tools component new` 是否必需 MUST 由锁定 target 的实际输出形态决定，不得无条件加入或省略；admission/validation/inspection 仍使用锁定 `wasm-tools`。
  4. G6 MUST 在两个独立 clean build 环境中从同一 lock/source 构建，所得 component artifact bytes 及 `artifact_digest` 一致；不一致则 G6 不通过。
  5. 本条不降低 C17、Rust、JS/TS 最小语言集，也不以 C/C++ 替代 JS/TS。
- **理由**：工具链漂移会直接改变 ABI、artifact bytes 与 digest；外部弃用证据仍需 owner 复核。来源：W7。

## 3. Schema / authority-matrix delta

本包不新建 schema 或 role，也不直接改变 GRANT；它提出的是对**现有 G0 candidate reference contract** 的拟修订/收紧，不是 greenfield 对象清单。

仓库核对结果：`docs/designs/v29-g0/sql/0006_wasm.sql` 已存在，其 digest 已列入 `docs/reviews/v29-g0-reference-freeze.md`，状态为 candidate；`v29/migrations.py` 已注册 version 6 `0006_wasm`，但 `deferred=True`、`g1_required=False`，未作为可执行 migration 应用。该 candidate 已定义 `pgagent_wasm` schema，以及 `artifact`、`artifact_build`、`artifact_approval`、`artifact_build_attestation`、`query_registrations`、`step_receipts`、`step_query_logs`，并已声明 `v29_wasm_extension_owner`、`v29_wasm_executor`、`v29_wasm_receipt_writer` 等 roles。

因此，INV-W3 的物理 delta 是拟修订现有 candidate `pgagent_wasm.step_receipts`：该表当前没有 `attempt_id` 或 `exec_outcome` 列，本包拟增补 host 生成的 `attempt_id` 身份列、覆盖 INV-W3 闭集的 `exec_outcome` CHECK、`reason_source` 及所需参数化 detail 列，而不是声称修改一张已应用表或新建虚构 receipt object。不得复用 V25 `v29_exec.outcome_receipts.outcome` 或 `settle_receipts.outcome` 的四值闭集（`known_not_sent/responded_ok/responded_error/send_uncertain`）。INV-W6 同样收紧现有 candidate `query_registrations` 的注册/执行边界，并与 P2 的 query context/session hygiene 分工联跑。

candidate 中的 `v29_wasm_receipt_writer` 继续是 step receipt/query log 的窄写者，不再称为“未来 role”。approval/policy 的 candidate 放置矛盾及所需 0006 amendment 由 P4/P5 显式处理；本包不独立迁移 approval。authority matrix §2–§5 本包无其他 before/after 行。

## 4. Conformance vectors

以下均为拟新增 vector，不是已运行结果。

| Vector ID | Gate | Setup | Action | Expected | Covers INV |
|---|---|---|---|---|---|
| P1-G5-FRESH-001 | G5 | 同一 backend 连续两个成功 attempt；开启仅用于测试的可观测 WASI state | 第一 attempt 写 guest memory/WASI 测试状态后返回 | 第二 attempt 不可见；Store/Instance/ResourceTable/WASI ctx 身份均不同 | W2 |
| P1-G5-FRESH-002 | G5 | host-internal resource 测试夹具，不开放生产 host world | 第二 attempt 重放第一 attempt 的 table index/handle | fail-closed；随后正常调用成功 | W2 |
| P1-G7-FRESH-003 | G7 | 真实 host-world guest，两个 attempt | 跨 attempt 重放 handle；变化 Store-local index | 旧 handle 拒绝；权威 query/capability digest 不受 index 影响 | W2 |
| P1-G5-OUTCOME-001 | G5 | 每个 `ExecOutcome` variant 一个独立可重复触发器 | 逐一触发并检查 receipt，再在同 session 执行健康 step | 精确落入对应 variant；除 admission 无完整 step receipt 外字段完整；backend 存活且健康 step 成功 | W3 |
| P1-G5-CANCEL-002 | G5 | 分别制造 `pg_cancel_backend` 与 statement timeout，两者可同为 `57014` | 执行并比较结构化 receipt | 分别得到 `PgCancel` 与 `PgStatementTimeout`，不按 SQLSTATE 合并 | W3 |
| P1-G5-BUDGET-003 | G5 | 分别配置低 epoch deadline 与低 fuel | 触发 epoch 和 fuel 故障 | 分别为 `EpochDeadline`、`FuelExhausted`；不互相误报 | W3 |
| P1-G5-HOSTERR-004 | G5 | host import 子事务 PG ERROR 与独立 Rust panic 夹具 | 触发错误并观察 unwind/longjmp 边界 | 分别为 `PgErrorCaught(PG_TRY)`、`HostPanic(Rust)`；无跨栈传播；后续 step 成功 | W3 |
| P1-G5-FATAL-005 | G5 | 不可恢复 PG FATAL/外层 abort 夹具 | 触发并恢复连接 | 不伪造 `ExecOutcome=Ok` 或完整 receipt；不宣称原 backend 存活 | W3 |
| P1-G5-ADMIT-006 | G5 | digest/ABI/engine 不匹配的 artifact | 尝试执行 | `AdmissionReject`；零 guest entry、零完整 step receipt | W3 |
| P1-G7-QUERY-001 | G7 | 合法预注册只读 handle 与一组恶意 payload | 分别尝试 raw SQL、未注册 handle、多语句、writing CTE、`FOR UPDATE`、volatile function | 全部 reject；合法 handle 仍按冻结 schema/snapshot 执行 | W6 |
| P1-G7-QUERY-002 | G7 | guest 无 PG secret 的受控环境 | 尝试创建 transaction、第二连接、pool 或注入 DSN/search_path/身份切换 | 接口不存在或 fail-closed；无第二 DB capability | W6 |
| P1-G7-QUERY-003 | G7 | 预注册查询配置 row/byte/time cap 与 RLS | 越 cap、参数/返回 schema 不匹配、快照不能继承 | 全部 fail-closed；query log digest/row/bytes/snapshot evidence 完整 | W6 |
| P1-G0-CBOR-001 | G0/G5 | 独立 `v29-cbor-profile-v1` 候选及正负压料 | 覆盖 integer/key order/indefinite/duplicate/UTF-8/float/NaN/-0/tag/bignum/unknown field | 每项行为与 profile 一致；非 profile 输入 reject，无 best-effort 修正 | W10 |
| P1-G5-CBOR-002 | G5 | 两个 profile/schema 均接受且语义相同的 guest envelope；另备非法编码 | host 规范化后计算 receipt/evidence digest | 合法等价表示 digest 相同；非法编码 reject；raw guest bytes 不直接入 digest | W10 |
| P1-G6-BUILD-001 | G6 | 同一 source/lock，两套 clean build 环境 | 构建 Rust guest，运行锁定 wasm-tools validation | artifact bytes 与 `artifact_digest` 一致；lock/integrity/ABI negative 证据齐全 | W7 |

## 5. Exclusions / no-go

- 禁止池化或复用可变 `Store`、`Instance`、`ResourceTable`；在 P3 证明前同样禁止共享 `InstancePre`。
- 禁止 resource index 进入 evidence/receipt/digest，禁止把 handle 当密码学 token。
- 禁止 raw SQL、prefix-only SPI、pool、独立 transaction/connection、guest 持有 DB capability 或任何 `db.write`。
- 禁止未经 host canonicalize 的 guest bytes 直接进入 receipt/evidence digest。
- 禁止 component-model-async executor 作为 PG in-backend 同步 executor 的替代证明。
- 禁止以 pgwasm 的文档、忽略测试或生产路径作为 fresh/cancel/cwasm trust 正面证据。
- 不在本包引入 query cursor/streaming、composition/flattening、WIT resource ABI 定稿、MCP/ACP/AG-UI、完整 OCI/sigstore 或 Python 首发。
- 不授予 artifact install/load/approve/grant/attach-policy 的 agent-facing 方法。

## 6. Open decisions & unknowns

| ID | 问题 | 选项 | 默认建议 | 验证方式 | 阻塞？ |
|---|---|---|---|---|---|
| OD-4 | 是否接受 cargo-component 弃用/unmaintained 证据 | 接受；要求补充证据；保留现路线 | owner 直接复核 Bytecode Alliance 文档与 `RUSTSEC-2025-0174` 后接受 W7 | 原文复核记录 | 阻塞 W7，不阻塞 W2/W3/W6/W10 |
| OD-5 | `v29-cbor-profile-v1` 放在哪里 | 经 G0 change flow 新建独立 G0 合同文件并更新 freeze index；P1 新附录；独立 addendum | 优先独立 G0 合同文件；任何选项均须按 §10.4/§13.3 完成 owner 批准、freeze 路径裁决与 digest 更新，P1 只保留 host 收口不变量 | profile 逐条矩阵、跨语言 corpus 与 freeze-index 变更记录 | 阻塞 profile 定稿，不改变 draft 状态 |
| OD-P1-1 | P3 若证明 `InstancePre` 无状态，何时允许共享 | 另提窄 core delta；继续禁止 | 继续禁止，直至独立证明和 owner 决策 | P3 状态审计、并发/跨 attempt vectors | 是，阻塞任何共享 |
| OD-P1-2 | `wasm-tools component new` 是否为 Rust build 必需步骤 | 必需；非必需 | 由 target 输出实测决定 | 锁定工具链最小构建 | 阻塞 G6 build recipe，不阻塞本草案 |

## 7. Definition of done

- W2/W3/W6/W10/W7 均有真实设计章节、拟 normative 文本和至少一个 vector。
- `ExecOutcome` 九个 variant 均有 receipt、retry 与 backend-survival 语义，无 `unknown` 兜底。
- P3 未完成前 `InstancePre` 共享保持禁止。
- schema 部分明确 `0006_wasm` 是已存在、已注册但 deferred/not applied 的 G0 candidate contract；`step_receipts`/`query_registrations` 为 candidate 既有对象，本包只提出修订/收紧，未假改既有 V25 outcome 表。
- 所有 rollup Wasm no-go 均映射到 exclusion 或 vector；没有声明任何 gate 已运行或通过。
- owner 逐项批准且后续实现 gate 实跑全绿之前，本文件始终不构成实施授权。

## 8. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | 初稿：W2/W3/W6/W10/W7；解析真实设计章节；核对 deferred `0006_wasm` 与既有 V25 outcome 边界。 |
| 2026-12-15 | 修订：纠正 0006 candidate 对象状态，衔接 P2 query context，补充 G0 CBOR freeze 选项及 frontmatter 依赖/owner IDs；补齐 `step_receipts.attempt_id` 拟修订项。 |
