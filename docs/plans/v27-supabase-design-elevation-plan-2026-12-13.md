# V27 Supabase Design Elevation 实施计划（N5）

日期：2026-12-13  
状态：**deep plan revised after independent design review；未授权实现、未实现、未提交**  
输出范围：只规划 `v27/**`、相关测试/向量、`v27/README.md`、V27 review 工件；不实施代码、不连接数据库、不调用 provider、不修改 `v29/**`。

设计评审：`docs/reviews/v27-supabase-design-elevation-plan-review-2026-12-13.md`，verdict `ACCEPT_WITH_FIXES`；本版已吸收其 blocking findings。

---

## 0. 目标、证据边界与非目标

### 0.1 目标

把 Supabase Wasm FDW 中值得借鉴的 **显式合同版本化、typed invocation context、分阶段 host/guest 生命周期、fresh instance/teardown、合同负例测试纪律** 提升到 V27 provider/executor gateway 层，形成 V27 N5 设计抬升：

```text
ProviderContract + GatewayContext + ProviderBudget
  → capability/secret handle
  → ProviderGateway admission
  → incarnation/attempt 绑定
  → executable contract negative matrix
```

本计划不引入 Wasm/FDW/WIT 运行时。Supabase 只作为接口设计证据；V27 的权威模型仍是 V24 Command/Query/Driver ports、V27 transient runtime coordination、structured outcome/debt 语义。

### 0.2 证据边界

V27 证据来自当前源码：

- `v27/providers/base.py:18-157`：`ProviderCapabilities`、`DispatchIdentity`、`GatewayDispatch`、`ExecutionResult`、`InterruptReceipt`、`CleanupReceipt`、`ProviderOwner`。
- `v27/providers/fake.py:102-196`：`FakeExecutorGateway` 当前隐式生命周期与可编程 status/reconcile。
- `v27/providers/v24_model.py:25-121`：`V24ModelGateway` truthful capability 与 unknown/debt 语义。
- `v27/providers/v25_executor.py:63-327`、`v27/providers/v26_executor.py:23-245`：offline conformance translators、permit/receipt/negative-evidence 规则。
- `v27/runtime/worker.py:149-247`：`prepare_dispatch/finish_dispatch/pump` owner-thread/IO 分离。
- `v27/runtime/worker.py:249-327`：`send_uncertain` status/reconcile、cleanup/terminal barrier。
- `v27/runtime/incarnation.py:13-61`、`v27/runtime/attempt.py:10-92`：incarnation 与 attempt tracker。
- `v27/ui_adapter.py:680-715`：UI same-process async handoff 中 `prepare_dispatch` owner-thread、`gateway.send` IO-thread、`finish_dispatch` owner-thread。
- `v27/session/models.py:17-30`：公共 API `CONTRACT_VERSION=1`、封闭 disposition/error code；本计划不得改变它。
- `v27/README.md:1-315`：N0-N4 已完成边界与验收命令。

Supabase 证据来自固定只读副本 `v29/.scratch/external/` 及 `docs/plans/v29-g2-supabase-wasm-fdw-lessons-2026-12-13.md`；该 scratch 不是本计划的实施对象，也不被修改：

- `postgres-wasm-fdw/wit/world.wit:3-9`：wide host imports（HTTP/JWT/stats/time/utils）+ routines export。
- `supabase-wrappers-wit/routines.wit:10-34`：`host-version-requirement/init/begin_scan/iter_scan/re_scan/end_scan/begin_modify/...` 显式生命周期。
- `supabase-wrappers-wit/types.wit:110-121`：typed `context` resource 与 string error。
- `supabase-wrappers/wrappers/src/fdw/wasm_fdw/wasm_fdw.rs:35-45`、`:473-475`：semver host requirement 检查。
- 同文件 `:460-469`：WIT v1/v2 instantiate fallback。
- 同文件 `:171-195`：下载 bytes 后 SHA-256 校验。
- `host/http.rs:38-49`、`:67-87`：retry middleware 与 Postgres backend 内同步 `block_on` HTTP。
- `utils.wit:10`、`host/utils.rs:36-42`：guest 可按 id/name 取 vault secret。
- `host/jwt.rs:9-34`：guest 传 private key 给 host 签名。
- `postgres-wasm-fdw/src/lib.rs:21-35`：`static mut` + `Box::leak` 全局实例反例；`:74-89`、`:121-133` 内存行集/cursor 反例。

Residual：`.scratch` 是本地 untracked 证据副本；换机器复核时应按 `docs/plans/v29-g2-supabase-wasm-fdw-lessons-2026-12-13.md` 中固定的 upstream commit 与 manifest SHA-256 重新取得，不把 scratch 当权威版本库。

### 0.3 非目标（硬禁止）

1. 不引入 FDW、WIT、Wasm、SQL runtime、PostgreSQL extension、pgrx、Component Model runtime。
2. 不修改 `v29/**`；尤其不读取/写入 scratch 作为实施输出，不改 V29 gate、SQL、manifest。
3. 不调用真实 provider；不新增 real-provider smoke；不以网络验证作为 gate。
4. 不引入同步 HTTP、backend/backend-thread 内 HTTP、事务内外部 IO。
5. 不引入自动 retry；unknown 只 status/reconcile/retain debt，绝不重发副作用。
6. 不引入 secret 直通：context/catalog/handle 不携带 API key、Authorization、private key、DSN、password。
7. 不引入全局 provider 实例、`static mut` 等价物、跨 incarnation 复用 owner、内存 cursor 权威化。
8. 不改变公共六动词、公共 cursor、`v27/session/models.py:CONTRACT_VERSION` 或 V24 SQL/verb/receipt authority。
9. 不把 V25/V26 conformance translator 说成生产接入；不实现跨进程 DriverPort。
10. 不新增 SQL/schema/migration；若发现必须新增 SQL，立即停止回到设计。

---

## 1. V27 当前架构与不可变 invariant

### 1.1 当前架构

```text
Client/UI/CLI
  → v27.session six verbs（start/poll/wait/cancel/steer/respond）
  → v27.adapters.v24_commands / v24_queries（typed ports only）
  → V24 CommandPort / QueryPort（唯一持久权威）

V27 RuntimeWorker
  → V24DriverPortAdapter.step（owner thread prepare/claim；得到 same-process closure + token）
  → ProviderGateway.send（可在 IO thread；closure 携带原 effect/attempt identity）
  → V24DriverPortAdapter.complete（owner thread settle）
  → status/reconcile（只对账，不重发）
  → TerminalCommitBarrier（drain → recheck → stage → publish → teardown → successor）
```

关键现状：

- `GatewayDispatch` 只是 same-process captured operation + immutable `DispatchIdentity`，`same_process_only=True`、`serializable=False`（`v27/providers/base.py:56-74`）。
- `DispatchIdentity` 已含 `attempt_id/run_id/scope_id/effect_id/driver_epoch/task_id/kind/canonical_payload_digest`（`base.py:32-53`），但**没有 contract version、incarnation、principal、budget、capability/secret scope**。
- `ProviderCapabilities` 只是布尔事实集，无合同版本/兼容矩阵（`base.py:18-29`）。
- `ProviderOwner` 只含 `owner_key/fence/catalog`，无 contract digest、incarnation、catalog digest、owner lifecycle metadata（`base.py:120-130`）。
- `RuntimeWorker.prepare_dispatch` 已在 owner thread capture fence/tracker/owner，并把 `PreparedGatewayDispatch` 交给 IO thread；这方向正确，必须保留（`worker.py:149-199`）。
- `finish_dispatch` 在 owner thread settle；`send_uncertain` 或 cleanup 非 complete 会记录 delivery/debt（`worker.py:201-235`）。
- `_reconcile_uncertain` 已按原 identity 查询 status，缺失 reconcile capability 时 blocked，而不是重发（`worker.py:249-282`）。
- `V24ModelGateway` 不虚报 interrupt/status/reconcile/subscribe；异常与 transport uncertainty 均保持 `send_uncertain` + debt（`v24_model.py:25-121`）。
- V25/V26 只是 offline conformance translator，明确 `conformance_only`；permit/receipt/negative evidence 不知足时保持 uncertainty/debt（`v25_executor.py`、`v26_executor.py`）。

### 1.2 不可变 invariant

N5 任何设计不得削弱以下 invariant：

1. **V24 唯一权威**：session binding、run/effect、request receipt、idempotency、journal、settlement、lease/recovery 均归 V24；V27 不建第二权威。
2. **外部 IO 不进 DB 事务**：只有 V24 DriverPort prepare/claim 后，captured same-process operation 才能在 IO boundary 执行；complete/settle 回 owner thread。
3. **identity 不可改写**：adapter/gateway 不得重新选择 attempt/effect/run/task/driver_epoch，不得重写 payload digest。
4. **unknown 零自动重发**：异常、超时、连接断开、string error、abort 都不能证明未发送；`send_uncertain` 只能 status/reconcile/retain debt。
5. **`known_not_sent` 需要明确 negative evidence/receipt**；普通 exception 永远不足。
6. **capability truthful**：无 interrupt/status/reconcile/subscribe/budget enforcement 就不能宣称。
7. **incarnation fail-closed**：stale endpoint/waiter/worker callback/owner 必须拒绝；incarnation 不是持久 fence。
8. **attempt tracker 单调**：同一 tracker 不并发两个 active attempt；sequence 不回退。
9. **terminal barrier 顺序固定**：drain → recheck → stage → publish → teardown → successor；cleanup unknown/pending 阻塞 successor。
10. **无 secret 面**：日志、错误、receipt、context、review、commit message 不含 prompt/content/reasoning/key/Authorization/DSN。
11. **公共 API 冻结**：`CONTRACT_VERSION=1`、disposition/error/cursor golden 不因 provider contract 升级而改变。
12. **测试 socket-free**：gate 用 fake/programmable adapter；真实 provider smoke 不是 gate，本计划也不新增。

---

## 2. Supabase 设计取舍到 V27 文件/符号的映射

### 2.1 直接借鉴

| Supabase 模式 | 证据 | V27 落点 | 采用方式 |
|---|---|---|---|
| 显式 host/guest ABI 合同 | `world.wit:3-9` | `v27/providers/base.py` 新增 `ProviderContract`；`v27/providers/gateway.py` 新增 negotiation | 借鉴“显式合同”纪律，不引入 WIT |
| host version requirement | `wasm_fdw.rs:35-45,473-475` | `ProviderContract.contract_version` + `negotiate_provider_contract` | exact major/minor matrix；不兼容即 pre-dispatch 拒绝 |
| v1/v2 兼容实例化 | `wasm_fdw.rs:460-469` | `LegacyProviderContractShim` 与 contract v0/v1 matrix | 只允许显式 compatibility shim；禁止静默降级 |
| typed context resource | `types.wit:110-118` | `GatewayContext` | typed immutable context；包含 identity/incarnation/budget/handles/digests |
| 分阶段 routines | `routines.wit:14-34` | `ProviderGatewayAdmission`：contract admission → owner start → send → status/reconcile → cleanup → close | 借鉴显式阶段；不采用同步 scan 语义 |
| checksum/digest 纪律 | `wasm_fdw.rs:171-195` | `catalog_digest/fence_digest/budget_digest/context_digest/handle_id` | 只用于本地合同完整性；不做运行时包下载 |
| fresh instance/teardown 需求（由其反例反推） | `src/lib.rs:21-35` 是反例 | per-owner/per-incarnation lifecycle；`close` 后禁止复用 | 强化现有 `ProviderOwner`/`SessionIncarnationIndex` |
| mock/negative contract 测试 | Supabase mock host/server 测试思路 | `v27/tests/test_provider_contracts.py` + negative matrix | socket-free、programmable、结果 digest golden |

### 2.2 必须改造后使用

| Supabase 设计 | 风险 | V27 改造 |
|---|---|---|
| wide host imports：HTTP/JWT/stats/time/utils | capability 过宽，guest 可任意外呼/取秘钥 | 改为 narrow `CapabilityHandle`；按 kind/audience/principal/run/effect/attempt/expiry/budget 绑定；默认无 handle |
| HTTP host import | `host/http.rs` 同步 `block_on` + retry | V27 不新增 HTTP；外部 IO 只能来自 V24 captured operation；retry budget 固定 0 |
| vault secret 直通 | `utils.wit:10` 返回明文 | 改为 opaque `SecretHandle`；handle 不含明文；V27 不提供 reveal API |
| JWT guest 传 private key | key 进入 guest/provider 内存 | 若未来需要签名，只能 host-side capability 使用 opaque handle；本计划不实现 JWT |
| checksum/cas-cache | Supabase cache key/原子性不足，且 runtime download 不适合 V27 | 只吸收 digest 校验纪律；不做 artifact resolver、不下载、不写 cache |
| semver guest 自报 | guest 可宽声明 | V27 negotiation 以 runtime-supported matrix + adapter contract 双方 exact compatibility 为准，拒绝 unknown version |

### 2.3 明确拒绝

| Supabase 反模式 | V27 拒绝理由/对应 invariant |
|---|---|
| Postgres FDW 内同步调用外部服务 | 违反外部 IO 不进 DB 事务、boundary/evidence/settle 模型 |
| 自动 transient retry | 违反 unknown 零自动重发 |
| arbitrary URL/header/body capability | SSRF/secret exfiltration/capability escape |
| secret 明文返回给 guest | 违反 secret handle/least privilege |
| `static mut` + `Box::leak` 全局实例 | 破坏 fresh owner、reentrancy、incarnation isolation |
| 内存 rows/index 当 cursor | V27 cursor 只能来自 V24 QueryPort 权威事件/projection evidence |
| `re_scan` 不支持、写方法空实现却成功 | V27 不得 stub 伪装成功；capability truthfulness |
| string error | V27 保持 structured `ExecutionResult`/closed rejection code/debt reason |
| `numeric(f64)`/JSON string 当 canonical bytes | V27 保持 canonical JSON digest 与 safe JSON 值纪律 |
| 测试私钥写入 options | secret 管理反例；禁止进入 V27 catalog/context/test fixture |

---

## 3. 目标设计

### 3.1 模块与符号布局

主要写域（实施时才允许创建/修改）：

- `v27/providers/base.py` — frozen value types：`ProviderContract`、`ProviderBudget`、`GatewayContext`、`CapabilityHandle`、`SecretHandle`，并扩展 `GatewayDispatch`/`ProviderOwner`。
- `v27/providers/gateway.py` — `ProviderGateway` protocol、纯 `ProviderGatewayAdmission` 校验、`LegacyProviderContractShim`、contract negotiation/catalog admission；不持有 mutable lifecycle 状态。
- `v27/runtime/provider_context.py` — pure `DispatchAdmission`/`GatewayContextFactory`/advisory `ProviderBudgetPolicy` helpers；不访问 DB/network/provider。
- `v27/runtime/worker.py` — construction-time gateway normalization、prepare/finish context/lifecycle integration。
- `v27/providers/fake.py`、`v27/providers/v24_model.py`、`v27/providers/v25_executor.py`、`v27/providers/v26_executor.py` — truthful contract declaration 与 context validation。
- `v27/ui_adapter.py` — IO handoff 保持 owner/IO/owner 分离，同时传入 principal/context-aware worker call。
- `v27/tests/test_provider_contracts.py`、`v27/tests/vectors/provider_contract_golden.json` — 新合同 gate。
- 既有 `test_vertical_slice.py`、`test_advanced_contracts.py`、`test_v24_model_provider.py`、`test_ui_adapter.py` — 只做必要的合同迁移断言增强，不放松原断言。

### 3.2 `ProviderContract`

目标形状（逻辑合同，不要求 Python 字面完全一致，但实施不得少于这些字段/不变量）：

```text
ProviderContract:
  schema_version = "v27-provider-contract/v1"
  contract_version = 1
  capabilities = ProviderCapabilities
  lifecycle = ordered closed subset of
    start/send/interrupt/cleanup/subscribe/status/reconcile/close
  context_schema = "v27-gateway-context/v1"
  budget_schema = "v27-provider-budget/v1"
  secret_policy = none_required | handles_required | legacy_external
  budget_enforcement = hard | advisory | none
  conformance_only = bool
```

规则：

1. `conformance_only` 必须与 `ProviderCapabilities.conformance_only` 一致，防止 translator 冒充生产 binding。
2. `legacy_external` 只允许当前 `V24ModelGateway` compatibility 表述：provider credential 由 V24 composition/captured adapter 既有 ownership 管理，**不得**经 V27 context/catalog 传递；新 provider 不得声明该值。
3. `budget_enforcement=hard` 只允许 adapter 真能本地证明 enforcement；`V24ModelGateway` 初始只能是 `advisory` 或 `none`，因为 captured V24 operation 的内部 timeout/budget 不由 V27 控制。
4. lifecycle 与 capability 必须一致：声明 `status/reconcile` capability 却不在 lifecycle 中，或反之，都是 contract invalid。
5. contract negotiation 在 owner start 前完成；失败时不得调用 adapter `start/send`，`send_count` 必须为 0。

`v27/providers/gateway.py` 提供：

```text
negotiate_provider_contract(runtime_profile, provider_contract) -> ProviderContract
```

封闭 rejection code 至少：

```text
contract_missing
contract_version_incompatible
context_schema_incompatible
budget_schema_incompatible
capability_unknown
lifecycle_inconsistent
secret_policy_incompatible
budget_enforcement_overclaim
conformance_in_production
legacy_contract_disabled
```

内部 rejection code 不得直接进入公共 `ResponseEnvelope`。N5 冻结以下映射，并在 `V27S-03` golden 中逐行验证：

| internal code | public `ERROR_CODES` |
|---|---|
| `contract_missing` / `contract_version_incompatible` / `context_schema_incompatible` / `budget_schema_incompatible` / `lifecycle_inconsistent` / `secret_policy_incompatible` / `budget_enforcement_overclaim` / `conformance_in_production` / `legacy_contract_disabled` | `config_unknown` |
| `capability_unknown` / `catalog_secret_direct` / `capability_handle_invalid` / `secret_handle_invalid` | `not_found_or_denied` |
| `context_missing` / `budget_invalid` | `invalid_args` |
| `context_identity_mismatch` / `incarnation_mismatch` / `attempt_mismatch` / `owner_state_invalid` | `stale_generation` |
| `handle_not_recoverable` | `not_found_or_denied` |

### 3.3 `ProviderBudget`

目标形状：

```text
ProviderBudget:
  schema_version = "v27-provider-budget/v1"
  wall_ms: int | None
  token_budget: int | None
  input_bytes: int | None
  output_bytes: int | None
  status_query_budget: int        # bounded, default <= 8 in fixtures
  cleanup_ms: int
  max_inflight: int = 1           # v1 must be exactly 1
  side_effect_retries: int = 0    # v1 must be exactly 0
```

语义：

- 这是 **provider invocation view**，不是第二预算账本；V24 SQL run budget 仍是权威预算/扣减/恢复语义。
- `None` 表示该维度无 provider-level hard cap；adapter 不得宣称 hard enforcement。
- `side_effect_retries` 固定 0；任何非 0 值构造失败。status/reconcile 查询预算不是重发副作用预算。
- `max_inflight` v1 固定 1，与 `AttemptLifecycleTracker` 单 active attempt 对齐。
- `status_query_budget` 是 advisory 查询上限；实际有界性由 `RuntimeWorker.reconcile_limit` 保证。`_reconcile_uncertain` 在 owner thread 维护查询计数，耗尽后转入 `blocked_unknown`/debt，零副作用重发；IO thread 不写该计数。
- `budget_digest = canonical_digest(budget.to_mapping())`，context 只引用 digest 与 frozen value；不得扩展为 free-form mapping。
- 若 budget 在 send 前本地耗尽且尚未调用 provider operation，可判 `known_not_sent`；一旦 operation 已调用后结果不明，只能 `send_uncertain` + debt，不得补造成 `known_not_sent`。

`ProviderBudgetPolicy` 是 composition 注入的纯函数/对象，但其结果在 N5 中**只能是 advisory invocation view**：

```text
policy(principal_ref, binding, catalog) -> ProviderBudget | None
```

- 当前 V24 typed DriverPort token 不向 V27 暴露 authoritative remaining budget，因此 N5 不得把 ProviderBudget 变成新的 pre-claim gate，不得二次扣减，也不得在冷恢复时重新生成完整预算。
- `DispatchAdmission` 显式记录 `budget_view` 来源与 `budget_enforcement=advisory|none`；missing/malformed advisory budget 只构造 `invalid_args`/`config_unknown` 的内部 admission 结果，不能假装 V24 budget 已失败。
- 若 composition 明确要求 hard provider budget，则必须先提供可信 remaining-budget 来源与恢复语义；找不到时停止该 slice，不得猜测 unlimited。
- identity 生成后只允许校验 kind 是否被 policy/catalog 允许，不得重新更换 budget 值。

Residual：hard provider budget 与 V24 SQL remaining budget 同源是后续 V24/V27 联合设计，不在 N5 偷偷实现。

### 3.4 `GatewayContext`

目标形状：

```text
GatewayContext:
  schema_version = "v27-gateway-context/v1"
  contract_version = 1
  principal_ref: str
  session_id/run_id/binding_generation
  incarnation_id/registration_seq
  identity: DispatchIdentity
  attempt_sequence: int
  fence_digest/catalog_digest/budget_digest
  budget: ProviderBudget
  capabilities: tuple[CapabilityHandle, ...]
  secrets: tuple[SecretHandle, ...]
  same_process_only = True
  serializable = False
```

规则：

1. context 不携带 catalog payload、input payload、prompt、messages、tool result、provider response、Authorization、API key、DSN、private key。
2. `identity` 必须与 `GatewayDispatch.identity` exact equality；任一字段不同即 `context_identity_mismatch`。
3. `incarnation_id/registration_seq` 必须来自当前 `SessionIncarnationIndex` registration；跨 incarnation、跨 binding generation、跨 run reuse 一律 pre-dispatch fail closed。
4. `attempt_sequence` 来自 `AttemptLifecycleTracker.capture` 的单调 snapshot sequence；回退、reuse、跨 tracker 混用均拒绝。
5. `catalog_digest` 是 canonical digest，不是 catalog 本体；`fence_digest` 同理。provider 需要配置时仍从 `ProviderOwner.catalog` 获得已Admission过的 transient config，但 context 不复制它。
6. `serializable=False` 是语义标记：context/handle 不是 recovery token，不得从 journal/文件/response 重建权限。冷恢复只能重新经 composition/admission 生成。

`GatewayDispatch` 扩展：

```text
GatewayDispatch(identity, operation, context=None)
```

- v0 legacy compatibility 下 `context=None` 可存在，但只允许显式 shim/fixture。
- contract v1 下 ProviderGatewayAdmission 要求 `context` 必填且 digest/identity/attempt/incarnation 全部匹配；缺失即 `context_missing`，不得调用 operation。

### 3.5 capability/secret handle

`CapabilityHandle`：

```text
CapabilityHandle:
  handle_id: sha256 hex
  kind: model | tool | process | wasm
  principal_ref/session_id/run_id/binding_generation
  effect_id/attempt_id/incarnation_id
  audience_digest: str | None
  expires_at_ms: int | None
  budget_digest: sha256 hex
  same_process_only = True
  serializable = False
```

`SecretHandle`：

```text
SecretHandle:
  handle_id: sha256 hex
  secret_ref_digest: sha256 hex       # digest of broker-local reference, never secret material
  audience_digest: sha256 hex
  principal_ref/session_id/run_id/binding_generation
  effect_id/attempt_id/incarnation_id
  expires_at_ms: int | None
  same_process_only = True
  serializable = False
```

硬性规则：

1. handle 是 opaque authorization reference，不是 secret container；没有 `reveal/get/value/key/token` 字段或方法。
2. handle validation 必须 exact binding：kind、principal、session/run/binding generation、effect/attempt、incarnation、audience、expiry、budget digest。
3. expired/wrong audience/wrong attempt/wrong incarnation/serialized reconstruction 全部 fail closed。
4. `SecretHandle` 只在 adapter 背后的 host-side broker 使用；N5 不实现真实 broker、不迁移 DeepSeek key ownership、不提供 secret material 给 provider/guest。
5. `v24_model` 合同应 truthful 标记 `secret_policy=legacy_external`：它既不接收 context secret，也不把既有 V24 adapter key 暴露给 V27；这不是新 provider 的许可模式。
6. catalog admission 拒绝明显 direct-secret key path，例如 `api_key`、`authorization`、`password`、`secret`、`private_key`、`dsn`、`bearer_token`。这不是万能 secret 检测；根本保证仍是 contract 禁止 direct secret + review/static scan。

Residual：现有 `V24ModelGateway` 的 DeepSeek key 在 V24 captured adapter/ composition 内形成，N5 不能声称已把它迁移到 broker；这需要未来 V24/provider composition 设计。N5 只保证 V27 context/catalog/handle 不成为新的明文通道。

### 3.6 `ProviderGateway` lifecycle

`ProviderGateway` protocol 目标：

```text
contract() -> ProviderContract
start(owner_key, fence, catalog, context?) -> ProviderOwner
send(owner, dispatch) -> ExecutionResult
interrupt(owner, request_key, context?) -> InterruptReceipt
cleanup(owner, context?) -> CleanupReceipt
subscribe(owner, context?) -> ordered provider events
status(owner, dispatch_identity, context?) -> found | known_not_sent | pending | unknown
reconcile(owner, dispatch_identity, late_evidence, context?) -> ExecutionResult
close(owner, context?) -> CloseReceipt
```

`CloseReceipt` 是 owner-thread 终态回执，至少包含 `state=closed|close_failed`、`cleanup_state`、可选 `residual_debt`。重复 close 返回同一终态；close 异常只能由 owner thread 转成 `close_failed`/debt，不得在 IO thread 写状态，也不得清债。

`capabilities()` 可保留一个里程碑作为 derived compatibility view；新代码必须以 `contract()` 为准。

N5 **不引入独立 mutable lifecycle 状态机**。`ProviderGatewayAdmission` 只是纯校验函数；attempt 状态唯一由 `AttemptLifecycleTracker` 持有，terminal 状态唯一由 `TerminalCommitBarrier` 持有。

线程与状态所有权：

1. **Owner thread**：完成 `DispatchAdmission`、contract negotiation、catalog/budget-view validation、`tracker.capture/transition`、`driver.step/complete`、cleanup/close/evict。
2. **IO thread**：只接收不可变 `GatewayContext` 与 captured operation，调用 `gateway.send`；不得修改 tracker、owner metadata、guard、debt 或 terminal 状态。
3. **Owner thread finish**：`finish_dispatch` 根据 `ExecutionResult` 更新 tracker/debt；send 抛异常时也必须回到 owner thread 收尾为 `send_uncertain`/debt，不得在 IO thread 直接写权威状态。

`ProviderGatewayAdmission` 责任：

1. owner start 前完成 contract negotiation/catalog admission/advisory budget-view validation。
2. send 前只做纯校验：owner identity、context、identity、incarnation、attempt sequence、fence/catalog/budget digest、capability/secret handles；失败时不调用 operation。
3. 同一 owner 同时最多一个 active attempt；该约束由 `AttemptLifecycleTracker` 执行，admission 不重复记录状态。
4. N5 runtime 的 uncertain 路径继续使用 `gateway.status` + `driver.reconcile_original`；`gateway.reconcile` 是 reserved adapter capability，N5 不接线、不宣称已实现。
5. interrupt accepted 只表示受理；cancel/interrupt 不证明 provider stopped。
6. cleanup pending/unknown 进入 residual debt；close 不得清债。owner close 后禁止 send/status/interrupt。
7. owner 不跨 incarnation、不跨 binding generation、不跨 process reuse；禁止 module/global singleton。
8. legacy v0 adapter 只能经 `LegacyProviderContractShim` 显式包装，且 shim 必须接收显式 legacy profile，不得从布尔 capabilities 推导安全字段；生产 composition 默认 `legacy_contract_disabled`。

### 3.7 incarnation/attempt 绑定

实施精确点：

- 在 `SessionControlAPI`/UI/recovery 边界创建不可变 `DispatchAdmission`，显式携带 `principal_ref`、`runtime_profile`、catalog digest、advisory budget view 与 contract profile；`RuntimeWorker.prepare_dispatch` 接收该参数，不反查 principal、不从 binding 猜。
- `RuntimeWorker.prepare_dispatch` 在 owner thread 验证 admission/catalog/config；hard budget 无权威来源时不得 claim gate，advisory budget 缺失不得伪装成 V24 budget 失败。
- `tracker.capture(identity)` 已返回 `AttemptSnapshot`；N5 保存其 `sequence` 并放入 `GatewayContext.attempt_sequence`。tracker 是唯一 attempt 状态机。
- `PreparedGatewayDispatch` 继续只把 `owner/captured` 交给 IO thread；context 嵌入 captured，`gateway.send(owner, captured)` 形状保持。IO thread 不写 tracker/owner/debt。
- `_owner` 创建 owner 时把 contract digest、catalog digest、incarnation id、fence digest 写入 `ProviderOwner` metadata；同 owner key 重复 start 返回同一 owner，不生成第二实例。
- successor binding generation 切换后旧 owner/context/attempt handle 全部 stale；terminal barrier 完成后按 cleanup→close→evict 顺序释放 `_owners/_trackers/_reconcile_debt`/handles，close 不清债。
- cold recovery 不从 journal/serialization 恢复 context/handle/owner；只重新经 composition root catalog/policy/admission 建立。advisory budget 不得在恢复时重置或扩大；无 remaining-budget 来源时保持 advisory/none。

---

## 4. 兼容与迁移策略

1. **公共 API 零变更**：`CONTRACT_VERSION=1`、六动词、cursor、disposition/error closed set、`api_cursor_golden.json` SHA 不变。Provider contract version 是内部 provider contract，不复用 public API version。
2. **v0 legacy contract**：没有 `contract()` 的现有 gateway 视为 unversioned v0。`LegacyProviderContractShim` 必须接收显式 `LegacyProviderProfile`（lifecycle、secret_policy、budget_enforcement、runtime_profile），不得从布尔 `capabilities()` 推导安全字段；默认禁止在生产 composition 使用，仅 negative/compatibility fixtures 可显式启用。
3. **in-repo adapters 同一里程碑迁移**：`FakeExecutorGateway`、`V24ModelGateway`、`V25ExecutorGateway`、`V26ExecutorGateway` 都声明 v1 contract 并接受/校验 optional context keyword；不允许长期保留双轨 provider implementation。
4. **`GatewayDispatch` 兼容**：新增 `context=None` default，不破坏现有 positional construction；contract v1 runtime path必须提供 context。负例证明缺失 context 被拒，而不是 TypeError 崩溃。
5. **ProviderOwner additive metadata**：新增字段必须有 legacy default；v1 start 后必填。旧 fixture 若构造裸 owner，只能走 legacy shim，不得进入 v1 runtime。
6. **UI handoff 兼容**：`ui_adapter` 继续以 `gateway.send(prepared.owner, prepared.captured)` 跨 IO thread；context 嵌入 captured，不要求 executor future API 改变。owner-thread `prepare/finish` 边界不变。
7. **V25/V26 conformance 不变**：translator 仍 `conformance_only=True`；新增 context/contract 不得让它们看起来可生产接入。
8. **测试迁移**：所有既有 gate 必须保持语义不放松；只可增加合同断言。若某旧断言与 truthful contract 冲突，停止并记录 deviation，不得删除安全断言。
9. **失败迁移策略**：若无法从 composition 得到 principal/runtime_profile，provider dispatch fail closed 为 `config_unknown` 且不 step/claim；advisory budget 缺失不得被升级为新的 V24 claim gate。读路径与 recovery path仍可工作；不得猜测默认 unlimited budget。
10. **未来移除**：v0 shim、legacy secret policy、`capabilities()`-only negotiation 只能在未来单独 milestone 移除；本计划不承诺移除日期。

---

## 5. G2S 风格 execution slices

### 5.1 全局 hard constraints

- **HC-1**：不修改 `v29/**`、不修改 SQL、不修改 `v24/**`；若必须改，停止。
- **HC-2**：不调用真实 provider，不打开 network socket；所有 gate socket-free。
- **HC-3**：不实现/auto-retry 副作用；`send_uncertain` 只 status/reconcile/debt。
- **HC-4**：不把 secret/key/Authorization/DSN/private key/prompt/content/reasoning 写进 source、test、golden、review、日志或 commit message。
- **HC-5**：不改公共 API/cursor golden；若 `api_cursor_golden.json` SHA 变化，停止。
- **HC-6**：每个 slice 的红测试、意外 workspace diff、缺失证据即停；不得 rerun-until-green、不得降低断言。
- **HC-7**：实施 agent 不 stage/commit/push；最终只有协调者在 review pass 和明确授权后按 AGENTS.md 路径逐项提交推送。
- **HC-8**：所有 slice 的写域必须精确；不得 `git add -A`/`git add .`，不得清理/重置用户脏工作区。
- **HC-9**：attempt 状态只由 `AttemptLifecycleTracker` 持有；terminal 状态只由 `TerminalCommitBarrier` 持有；IO thread 不得写 owner/tracker/debt。
- **HC-10**：历史 N0–N4 review 文档只允许 append N5 section，不得重写原段落或 hash。

### 5.2 Slice registry

| slice | depends on | DB class | primary verification | expected artifacts |
|---|---|---|---|---|
| `V27S-00` baseline + M3 | none | existing V24 ephemeral fixture | N0-N4 + M3 V27 contract | baseline evidence only |
| `V27S-01` frozen value types | `V27S-00` | no new DB | `test_provider_contracts.py` | types + golden |
| `V27S-02` adapter declarations | `V27S-01` | no new DB | provider/advanced gates | truthful contracts |
| `V27S-03` admission primitives | `V27S-02` | no new DB | contract negatives | negotiation/context/error mapping |
| `V27S-04` runtime integration | `V27S-03` | existing vertical fixture | vertical/UI/recovery gates | owner/IO/owner integration |
| `V27S-05` lifecycle closure | `V27S-04` | existing vertical fixture | lifecycle negatives | cleanup/close/evict/shutdown |
| `V27S-06` capability/secret hardening | `V27S-05` | no new DB | contract negatives | narrow handles + denylist |
| `V27S-07` negative matrix/static | `V27S-06` | no new DB | PC-N01–N42 | frozen matrix + static scan |
| `V27S-08` full regression/docs | `V27S-07` | full existing regression | all V27 + M3 + V24 UI | README/review/matrix/ledger |
| `V27S-09` independent review/commit | `V27S-08` | read-only review | review PASS | exact-path commit |

### V27S-00 — baseline 与 M3 准入

- **Outcome**：记录 N0–N4 与 M3 V27 contract 全绿基线；不修改仓库。
- **Write domain**：无。
- **验收**：§6.1 全部 baseline 命令，必须包含 `v24/kernel/test_m3_v27_contract.py`。
- **停止条件**：任一 gate 红、公共 golden 漂移、存在归属不明 staged/dirty 内容。
- **Done when**：所有 baseline 命令 exit 0。

### V27S-01 — frozen value types

- **Outcome**：新增 `ProviderContract`、advisory `ProviderBudget`、`GatewayContext`、narrow `CapabilityHandle`、reserved `SecretHandle`、`DispatchAdmission` 与 pure validation/digest。
- **Write domain**：`v27/providers/base.py`、`v27/providers/__init__.py`、`v27/tests/test_provider_contracts.py`、`v27/tests/vectors/provider_contract_golden.json`。
- **Dependencies**：`V27S-00`。
- **验收**：`test_provider_contracts.py`、`test_contracts.py`。
- **Required checks**：immutable/digest、type confusion、`side_effect_retries=0`、`max_inflight=1`、unknown capability/lifecycle、context 无 secret/payload、handle 不可序列化重建。
- **Stop**：需要改 public `CONTRACT_VERSION`、SQL、真实 provider 或使 context serializable。
- **Done when**：两条命令 exit 0，runtime 尚未启用 enforcement。

### V27S-02 — adapter contract declaration

- **Outcome**：四个 in-repo gateway 声明 v1 contract；不启用 runtime enforcement，不虚报 secret broker/hard budget。
- **Write domain**：`v27/providers/fake.py`、`v24_model.py`、`v25_executor.py`、`v26_executor.py`、对应 provider/advanced tests 与 `provider_gateway_golden.json`。
- **Dependencies**：`V27S-01`。
- **验收**：provider contracts、V24 model、advanced contracts。
- **Required checks**：fake truthful；V24 model `legacy_external`；V25/V26 `conformance_only`；permit/receipt/negative-evidence 语义不变。
- **Stop**：需要真实 wiring、receipt writer、迁移 V24 key ownership 或放宽 `conformance_only`。
- **Done when**：三条命令 exit 0。

### V27S-03 — admission primitives、negotiation 与 error mapping

- **Outcome**：实现 `runtime_profile` 显式注入、`DispatchAdmission`、`GatewayContextFactory`、advisory budget policy、contract negotiation、legacy shim、internal→public error mapping；negotiation 失败时不得 `driver.step/claim`。
- **Write domain**：`v27/providers/gateway.py`、`v27/runtime/provider_context.py`、`v27/tests/test_provider_contracts.py`、`v27/tests/vectors/provider_contract_golden.json`。
- **Dependencies**：`V27S-02`。
- **验收**：`test_provider_contracts.py`、`test_contracts.py`。
- **Required checks**：production 默认 deny legacy/conformance-only；显式 legacy profile；principal/runtime_profile 缺失拒绝；所有内部 rejection 映射到既有 public `ERROR_CODES`；public cursor golden SHA 不变。
- **Stop**：需要从 V24 typed port 获取不存在的 authoritative remaining budget；需要新增 public error code；需要从 capabilities 猜安全字段。
- **Done when**：两条命令 exit 0，且 negotiation failure 的 `driver.step` 调用计数为 0。

### V27S-04 — RuntimeWorker owner/IO/owner integration

- **Outcome**：`SessionControlAPI`/UI/recovery 边界构造 `DispatchAdmission`；worker 在 owner thread admission/tracker transition，IO thread 只 send immutable context，owner thread finish/settle。
- **Write domain**：`v27/runtime/worker.py`、`v27/ui_adapter.py`、`v27/runtime/recovery.py`、`v27/tests/test_provider_contracts.py`、`test_vertical_slice.py`、`test_ui_adapter.py`、`test_runtime_recovery.py`、对应 vectors。
- **Dependencies**：`V27S-03`。
- **验收**：provider contracts、vertical slice、UI adapter、runtime recovery、M3 V27 contract。
- **Required checks**：principal 三路一致；context identity/incarnation/attempt mismatch 零 send；IO thread 不写 tracker/owner/debt；finish 回 owner thread；crash windows 不重发。
- **Stop**：需要改 V24 DriverPort/token、跨进程序列化 context、UI 无法保持 owner/IO/owner、principal 无可信来源。
- **Done when**：五条命令 exit 0。

### V27S-05 — cleanup/close/successor/shutdown lifecycle closure

- **Outcome**：补全 owner 资源生命周期，不新增第二状态机；复用 tracker/barrier。
- **Write domain**：`v27/runtime/worker.py`、`v27/providers/gateway.py`、`v27/runtime/provider_context.py`、`v27/tests/test_provider_contracts.py`、`test_vertical_slice.py`、`test_runtime_recovery.py`、对应 vectors。
- **Dependencies**：`V27S-04`。
- **验收**：provider contracts、vertical slice、runtime recovery、M3。
- **Required checks**：terminal cleanup→close→evict；重复 start 同 owner；重复 close 幂等；close 失败保留 debt；cleanup unknown 后 close 不清债且阻塞 successor；send 异常回 owner thread 收尾；shutdown-with-inflight 有界；`_owners/_trackers/_reconcile_debt`/handles 可 evict。
- **Stop**：需要持久化 owner/handle、close 清债、IO thread 写状态、绕过 terminal barrier。
- **Done when**：四条命令 exit 0。

### V27S-06 — capability/secret hardening

- **Outcome**：capability kind 收窄为 model/tool/process/wasm；`SecretHandle` 仅为 reserved opaque reference；catalog direct-secret denylist；conformance-only production deny。
- **Write domain**：`v27/providers/base.py`、`gateway.py`、`v27/runtime/provider_context.py`、`v27/tests/test_provider_contracts.py`、对应 golden。
- **Dependencies**：`V27S-05`。
- **验收**：provider contracts、advanced contracts。
- **Required checks**：wrong/expired/widening handle 拒绝；SecretHandle 无 reveal surface；catalog 已知 direct-secret key 拒绝；V24 legacy key ownership 未迁移且明示；不得声称 broker 已实现。
- **Stop**：需要真实 broker、HTTP/JWT capability、迁移 DeepSeek key、把 secret 放入 context/catalog/captured operation。
- **Done when**：两条命令 exit 0。

### V27S-07 — PC-N01–N42 与 static hardening

- **Outcome**：完整负例矩阵 executable，静态扫描确定覆盖新增源码。
- **Write domain**：`v27/tests/test_provider_contracts.py`、`vectors/provider_contract_golden.json`、`test_advanced_contracts.py`、`test_runtime_recovery.py`（确定性加入新文件静态扫描）、相关 tests。
- **Dependencies**：`V27S-06`。
- **验收**：provider contracts、advanced、vertical、runtime recovery。
- **Required checks**：§6.2 全矩阵；socket tripwire；secret/prompt/content/reasoning 扫描；final `[passed]` cases。
- **Stop**：任一负例需要真实网络/DB/provider；需要隐藏 secret flow；需要删除既有断言。
- **Done when**：四条命令 exit 0，矩阵无 unexplained not_run。

### V27S-08 — 全量回归与 append-only 文档

- **Outcome**：§6.1 全量回归全绿；README/review/matrix/ledger 更新。
- **Write domain**：`v27/README.md`、`docs/reviews/v27-supabase-design-elevation-2026-12-13.md`、`docs/reviews/v27-conformance-matrix-2026-12-08.md`、`docs/reviews/v27-deviation-ledger-2026-12-08.md`。
- **Dependencies**：`V27S-07`。
- **验收**：§6.1 全部命令。
- **Required checks**：历史 N0–N4 段落/hash 不变，仅 append N5；实际命令/exit/cases 才写 PASS；M3 与 V24 UI regression 包含。
- **Stop**：任何 gate 红、需要重写历史证据、public cursor golden 变化。
- **Done when**：全部命令 exit 0，文档只记录真实结果。

### V27S-09 — independent review 与协调者提交

- **Outcome**：独立 design/code review 只读代码，输出 `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md`；PASS 后协调者按精确路径提交。
- **Write domain**：仅 review 文档；review agent 不改实现。
- **Dependencies**：`V27S-08`。
- **验收**：review verdict + git diff boundary + artifact hashes。
- **Stop**：review 非 PASS、越界 diff、secret、未清理证据。
- **Done when**：review PASS 且精确路径 milestone commit/push 完成。

---

## 6. 全量 V27 回归与新合同负例矩阵

### 6.1 全量回归命令（最终必须全部实跑）

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_v24_model_provider.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_ui_adapter.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_runtime_recovery.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_event_publisher.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_delegation.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_advanced_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_provider_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v24/kernel/test_m3_v27_contract.py
```

因 `v27/ui_adapter.py` 是 V24 UI composition seam，impacted V24 UI regression 也必须重跑：

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v24/ui/test_ui_gate.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v24/ui/test_session_api.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v24/ui/test_session_backend.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v24/ui/test_real_entry.py
```

`v24/kernel/test_m3_v27_contract.py` 是强制 gate：它直接覆盖 V27 六动词、冷恢复、terminal barrier、successor 与 V24 SQL 权威。

不要求重跑 V24 M4 48-command suite，除非实施中偏离写域修改了 `v24/**`；一旦发生这种偏离，先停止，不应试图用扩大验收来合法化。

### 6.2 新合同负例矩阵

| ID | 负例 | 预期 |
|---|---|---|
| PC-N01 | gateway 无 `contract()` 且生产 composition 未显式允许 legacy | `legacy_contract_disabled`/`contract_missing`；`send_count=0` |
| PC-N02 | contract version 0/2/负值/string/None | `contract_version_incompatible`；无 owner start |
| PC-N03 | context schema/budget schema 不匹配 | 对应 incompatible code；无 dispatch |
| PC-N04 | lifecycle 声明与 capability bit 不一致 | `lifecycle_inconsistent` |
| PC-N05 | unknown capability 或新增未注册 capability kind | `capability_unknown` |
| PC-N06 | `conformance_only` adapter 被 production composition 使用 | `conformance_in_production` |
| PC-N07 | `budget_enforcement=hard` 但 adapter 无 enforcement surface | `budget_enforcement_overclaim` |
| PC-N08 | contract v1 dispatch 缺 context | `context_missing`；operation 未调用 |
| PC-N09 | context identity 的 attempt/effect/run/scope/task/kind/driver_epoch/digest 任一 mismatch | `context_identity_mismatch`；零 send |
| PC-N10 | stale incarnation/registration_seq/binding_generation/fence digest | `incarnation_mismatch` 或 stale；零 send |
| PC-N11 | attempt sequence 回退、重用、跨 tracker 混用 | `attempt_mismatch`；零 send |
| PC-N12 | successor binding 后旧 owner/context/handle reuse | owner state/stale rejection；零 send |
| PC-N13 | close 后 send/status/reconcile/interrupt | `owner_state_invalid`；零 send |
| PC-N14 | cleanup pending/unknown 后 close 或 terminal successor | residual debt 保留；successor blocked；不得清债 |
| PC-N15 | budget negative/bool/type confusion/zero wall where positive required | construction/admission failure；不调用 provider operation；V24 step 不得仅因 advisory budget 被阻断 |
| PC-N16 | `max_inflight != 1` 或 `side_effect_retries != 0` | `budget_invalid`；不调用 provider operation；V24 step 不得仅因 advisory budget 被阻断 |
| PC-N17 | budget 在 send 前本地耗尽且 operation 未调用 | 可判 `known_not_sent`；零 external operation |
| PC-N18 | operation 调用后 budget/timeout 结果不明 | `send_uncertain` + debt；不得改写 `known_not_sent`；不得重发 |
| PC-N19 | capability handle wrong kind/audience/principal/run/effect/attempt/incarnation/expiry | `capability_handle_invalid`；零 send |
| PC-N20 | serialized data 重建 capability/secret handle | `handle_not_recoverable`/invalid；不得恢复权限 |
| PC-N21 | secret handle 携带 reveal/get/value/key/token surface 或明文 | `secret_handle_invalid`/static failure |
| PC-N22 | catalog/context 含 `api_key/authorization/password/private_key/dsn/bearer_token` key path | `catalog_secret_direct` 或 admission failure；零 start/send |
| PC-N23 | scripted uncertain 后再次成功 | 仍只一次 send；status/reconcile/debt；无 automatic retry |
| PC-N24 | string error/abort/unknown exception | 不得成为 `known_not_sent`；保持 `send_uncertain` 或 debt |
| PC-N25 | status/reconcile late evidence identity mismatch | uncertainty/debt 保留；不得 settle 错误 attempt |
| PC-N26 | owner/catalog/config 在 start 后被 mutate 以改变 digest | frozen digest mismatch；拒绝后续 send |
| PC-N27 | provider owner 作为 module/global singleton 跨 incarnation reuse | `owner_state_invalid`/stale incarnation；禁止 |
| PC-N28 | conformance translator 声称 production wiring/receipt writer/cross-process driver | static/conformance failure |
| PC-N29 | context/to_mapping/golden 中出现 prompt/content/reasoning/key/Authorization/DSN | static security failure |
| PC-N30 | legacy shim 被静默启用而非显式 fixture opt-in | `legacy_contract_disabled` |
| PC-N31 | contract negotiation 失败 | `driver.step/claim` 未调用；`send_count=0` |
| PC-N32 | `gateway.send` 抛异常 | 回 owner thread 收尾为 `send_uncertain`/debt；不得重发 |
| PC-N33 | 同 owner key 重复 start | 返回同一 owner；不创建第二实例 |
| PC-N34 | 重复 close | 幂等成功；不重复 cleanup/evict |
| PC-N35 | close 失败 | 保留 residual/local cleanup debt；不得宣称资源已释放 |
| PC-N36 | cleanup pending/unknown 后 close | debt 保留；successor 仍 blocked |
| PC-N37 | 冷恢复 advisory budget 被重置/扩大 | 拒绝 widening；V24 authoritative budget 不被二次扣减 |
| PC-N38 | core/UI/recovery principal 不一致 | admission 拒绝；零 send |
| PC-N39 | status query budget 耗尽 | `blocked_unknown`/debt；零副作用重发 |
| PC-N40 | interrupt/subscribe 缺 context 或 binding 错误 | 零 callback/subscription；公共错误码映射有效 |
| PC-N41 | successor 后 owner/tracker/debt/handle 未 evict | 资源生命周期测试失败；旧引用 stale |
| PC-N42 | admission 后 contract/catalog 被 mutate | digest mismatch；拒绝后续 send |

正例至少覆盖：v1 exact negotiation、fake full lifecycle、v24 model truthful legacy-external、v25 permit boundary、v26 five outcome、context digest stability、cold reattach 后重新 admission、UI async handoff owner/IO/owner 顺序。

---

## 7. README 与 review 更新大纲（实施收尾时填写）

### 7.1 `v27/README.md` 更新大纲

新增 **N5 — Supabase-inspired provider contract elevation** 章节：

1. Status/date/milestone/scope；明确 N5 仍不是生产 cross-process runtime。
2. N5 files：列出 §3.1 实际新增/修改文件。
3. Provider contract design：
   - `ProviderContract`/version matrix；
   - `GatewayContext` 字段与 non-serializable 语义；
   - `ProviderBudget` 与 V24 authoritative budget 的边界；
   - capability/secret handle 的 opaque binding；
   - ProviderGateway admission 纯校验与 tracker/barrier 状态所有权。
4. Boundary notes：不引入 FDW/WIT/SQL/runtime download/real provider/secret direct/global instance/automatic retry。
5. Compatibility notes：public API/cursor 不变、legacy v0 shim 限制、v24 model `legacy_external` truthful boundary。
6. Acceptance commands and results：逐条粘贴实际运行命令、exit、final `[passed]` 行；不得预写 PASS。
7. Incident/deviation references：链接 conformance matrix、deviation ledger、`v27-supabase-design-elevation-2026-12-13.md`。

### 7.2 `docs/reviews/v27-supabase-design-elevation-2026-12-13.md` 更新大纲

实施收尾时创建/更新该 review，结构：

1. **Evidence boundary**：V27 source refs、Supabase fixed commit/manifest refs、scratch non-authoritative residual。
2. **Current-state conformance**：N0-N4 invariant 与 N5 后仍成立的证据。
3. **Decision matrix**：borrow/adapt/reject 逐项映射到文件/符号/test ids。
4. **Target contract verification**：ProviderContract/GatewayContext/ProviderBudget/handle/lifecycle/incarnation/attempt 的实现位置与 golden。
5. **Negative matrix results**：PC-N01–PC-N42 每行 pass/fail/not_run 及原因；不得留 unexplained not_run。
6. **Regression evidence**：§6.1 每条命令、exit、final line、cases、环境净化说明。
7. **Security review**：secret scan、static network scan、artifact/log/redaction 边界。
8. **Compatibility assessment**：public API hash 不变、legacy shim 使用范围、UI adapter impact。
9. **Deviations/residuals**：本计划 §9 residuals 的最终状态（closed/open/accepted）。
10. **Final verdict**：PASS only if all required commands actually exit 0；否则 INCOMPLETE/BLOCKED 并精确列原因。

同时按 AGENTS.md 更新：

- `docs/reviews/v27-conformance-matrix-2026-12-08.md`：新增 N5 rows 与命令证据。
- `docs/reviews/v27-deviation-ledger-2026-12-08.md`：记录所有 plan-level corrections、residual disposition、未实现/未授权边界。

---

## 8. 风险、停止条件与回滚

### 8.1 主要风险

1. **budget 权威误读**：ProviderBudget 可能被误解为替代 V24 SQL budget；必须通过文档/contract 标记为 invocation view，不得二次扣减或授权额外 work。
2. **principal plumbing 不完整**：core API 与 UI async path 都必须提供同一 principal_ref；无法无猜测获得时 fail closed。
3. **legacy secret ownership 被掩盖**：v24 model key 仍在 V24 composition/captured adapter 中；N5 不得宣称 broker migration 完成。
4. **兼容 shim 变成隐形后门**：legacy v0 只能显式 fixture opt-in；生产默认拒绝。
5. **context 变成新 secret/payload 通道**：context 只含 identity/digest/budget/handle，不含 catalog payload/input/output。
6. **双状态机风险**：N5 不设 mutable lifecycle guard；attempt 状态只由 `AttemptLifecycleTracker` 持有，terminal 状态只由 `TerminalCommitBarrier` 持有，IO thread 不写状态。

### 8.2 立即停止条件

1. 需要修改 `v24/**`、`v29/**`、SQL/schema/migration 才能通过 gate。
2. 需要真实 provider/network/WIT/Wasm/FDW runtime 才能证明合同。
3. 需要把 secret、private key、Authorization、DSN、prompt/content/reasoning 写入 context/catalog/test/golden/review。
4. 需要序列化/持久化 context/handle/permit 才能恢复权限。
5. 需要引入自动 retry、全局实例、跨 incarnation owner reuse、同步 HTTP。
6. 需要改变公共 API/cursor/disposition/error closed set。
7. 任一既有安全/unknown/no-resend 断言必须被删除或放松才能通过。

### 8.3 回滚边界

- N5 未提交前可通过普通工作区 reverting 仅移除本 slice 写域内改动；不得清理用户无关 dirty files。
- 若已提交且需回滚，使用普通 revert commit；不得 force-push、不得重写 main 历史。
- unknown/debt/journal evidence 不是回滚清理对象；不得删除 journal、清债或重写 effect。

---

## 9. Residuals / open questions

1. **Supabase scratch 证据可移植性**：本地 fixed copy 在 untracked `v29/.scratch/external/`；review 必须引用 upstream commit 与 manifest hash，不能依赖 scratch 永久存在。
2. **Authoritative budget exposure**：当前 V24 DriverPort 不向 V27 暴露 remaining budget；N5 ProviderBudget 是 composition/advisory invocation view。hard enforcement 与 SQL budget 同源是后续联合设计。
3. **DeepSeek secret ownership**：N5 不迁移现有 V24 key ownership，只禁止 V27 成为新明文通道；`legacy_external` 是 truthful compatibility，不是目标态推广。
4. **interrupt signature**：当前接口以 `request_key` 为参数，attempt binding主要由 admission/owner state 保证；是否需要在未来 contract v2 改成 context-first interrupt，留待生产 cross-process executor 设计。
5. **principal_ref 表示**：由 `SessionControlAPI`/UI/recovery 边界显式构造 `DispatchAdmission`；worker 不反查 principal。若无法无猜测获得，停止而不是伪造。
6. **cross-process future**：v1 context/handle same-process-only；未来跨进程 executor 需要重新设计 revalidation/wire encoding，不得把本计划的 handle 直接序列化上线。

---

## 10. 完成定义

V27 Supabase Design Elevation（N5）完成当且仅当：

- §5 所有 implementation slices 按顺序完成，`V27S-08` 全量命令实跑全绿；
- public API/cursor golden 不变，`api_cursor_golden.json` SHA 不变；
- `ProviderContract` negotiation、`GatewayContext`、advisory ProviderBudget、narrow capability/reserved secret handle、纯 admission、tracker/barrier 状态所有权、incarnation/attempt binding 均有 executable positive/negative evidence；
- PC-N01–PC-N42 无 unexplained not_run；所有负例 fail closed 且零 unintended external operation；
- `send_uncertain` 仍零自动重发；V25/V26 仍仅 conformance translator；`v24_model` capability/secret/budget enforcement 不虚报；
- 无 FDW/WIT/SQL runtime、无 `v29/**` 修改、无真实 provider、无同步 HTTP、无自动 retry、无新增已知 direct-secret 路径、无全局实例；V24 legacy key ownership 未迁移的残余风险明确保留；
- `v27/README.md`、`docs/reviews/v27-supabase-design-elevation-2026-12-13.md`、conformance matrix、deviation ledger 以 append-only 方式完整记录实际证据，N0–N4 历史段落/hash 不变；
- 独立 review pass 后，按 AGENTS.md 形成一个路径精确的 milestone commit/push，或在无授权时明确保持未提交。
