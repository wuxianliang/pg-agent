# V29 Cordis Harness Research — T2 现有 dispatch / seam

- 基线：HEAD `d8348ead009755a6846e793f8f506ab2717720f9`
- 性质：只读事实报告，不是架构裁决、实施计划或 gate PASS。
- 方法：静态阅读指定合同、`v29/exec/**`、`v29/runtime/**`、Cordis writer 与 G3/G4 测试脚本；本次未运行测试、未连接数据库、未访问网络。
- 配套证据账本：`v29/.scratch/harness-research/t2/evidence.md`。
- 标记：**事实** / **推断** / **未验证** 分开陈述；内部事实均给精确 `file:line`。

## 0. 核心发现

1. **现有主链不是 `handler → effect.outcome` 一步写入，而是两段权威链。** V25 段为 `intent → boundary → execute → evidence → V25 settle`，Cordis 段再经 settlement projection 写 effect/debt/successors；该顺序及字段所有权由 seam 合同明确固定（`docs/designs/v29-exec-seam-v1.md:80-87`）。
2. **G4 model/tool loop 已有可复用接入点，但 gate 默认是 deterministic fake。** `ProviderGateway` 提供 transport-neutral lifecycle，`RuntimeWorker` 负责 claim/send/settle；源码同时声明生产 V25 路径仍是 G3 native owner boundary（`v29/runtime/gateway.py:1-8`、`v29/runtime/gateway.py:78-89`）。
3. **生产 V25 执行段已实现严格的单次动作链。** NativeOwnerExecute 依次执行 obligation create、claim、boundary、boundary reread、clock/lease/revalidate、IDLE gate、一次 action、evidence、outcome、settle；post-action 失败不自动重放（`v29/exec/native/src/lib.rs:908-962`、`v29/exec/native/src/lib.rs:963-1054`、`v29/exec/native/src/lib.rs:1138-1268`）。
4. **unknown 是一等结算事实，不是异常字符串。** `send_uncertain` 映射 Cordis `unknown` 并形成 execution debt；`known_not_sent` 则需要可信的 pre-boundary 负证据，不能被改写为普通 failure（`v29/exec/seam.py:61-66`、`v29/exec/ledger.py:748-768`、`v29/cordis/schema_v2.sql:6248-6278`）。
5. **通用“G4 任意 dispatch 自动映射到 NativeOwnerExecute”的生产 composition root 本次未证明。** 现有真实 process projection 测试是手工构造 V25 record/obligation，再分别调用 owner 和 projection；不能将这条测试 lane 外推为任意语言 harness 已完成接线（`v29/tests/test_settlement_projection.py:312-336`、`v29/tests/test_settlement_projection.py:377-400`）。

## 1. effect 派发 → 执行 → 结算：完整还原

### 1.1 G4 session/run/effect 入口

**事实。** `SessionAPI.start` 构造 `request_key/session_id/client_session_key/input/budget/catalog`，通过 SessionPort 发送；facade 自身不拥有数据库、网络或 provider 对象（`v29/runtime/session.py:358-392`）。SQL `session_start` 处理 replay/conflict，调用 `g4_run_create`，并在同一 authority transaction 中写 run、session request receipt 和 session binding（`v29/runtime/schema_v1.sql:507-590`）。

**事实。** `g4_run_create` 创建 run、冻结 provider pins，并创建第一个 ready `model_call`。model input 绑定 `run_id/pin_id/key/digests/contract`，所以后续 model 调用不是无身份的 free function（`v29/runtime/schema_v1.sql:249-271`、`v29/runtime/schema_v1.sql:274-337`）。

### 1.2 Cordis claim

**事实。** `CordisSqlDriver.step` 选择 ready model/tool effect，发送 v1 `class=claim` 给 `advance_v2`，返回 `DriverStep(effect_id,token,kind,input,context)`；context 包括 Cordis 中的 run input、pending steer 和 model/tool history（`v29/runtime/cordis_sql_driver.py:128-201`）。`advance_v2` 对 v1 直接委托冻结 `advance`，没有第二份 writer 逻辑（`v29/cordis/schema_v3_projection_base.sql:27-31`）。

**事实。** Cordis 在 claim 时检查 contract、closure、barrier 和 busy/replay 条件，然后推进 `attempt/fence` 并以 `session_user` 为 owner。后续 success/failure/unknown 必须呈现完全相同的 `{attempt,fence,owner}`，否则 `stale_claim`（`v29/cordis/schema_v2_base.sql:381-453`）。

### 1.3 worker 的 recovery-first 与两条执行 lane

**事实。** worker 在新 send 前先查 V25 settlement projection；committed/replay 的 projection 直接完成恢复，refused 或 recovery-only 不进入 gateway send（`v29/runtime/worker.py:158-200`）。只有需要新 dispatch 时，才构造 `GatewayDispatch(effect_id,run_id,kind,input,context)` 并调用 `gateway.send`（`v29/runtime/worker.py:201-215`）。

现有代码必须区分两条 lane：

| Lane | 执行与结算 | 边界 / 限制 |
|---|---|---|
| G4 fake / legacy | `ProviderGateway.send → settlement_envelope → driver.settle → advance/run_delta`（`v29/runtime/worker.py:242-260`） | gate fake 是 socket-free；`known_not_sent` 不走 legacy settle，而是保留 claim 并停止，等待 V25+projection（`v29/runtime/gateway.py:92-99`、`v29/runtime/worker.py:242-250`）。 |
| V25 execute → projection | `NativeOwnerExecute → durable V25 receipts → SettlementProjectionWriter → advance/advance_v2`（`v29/exec/native/src/lib.rs:908-962`、`v29/runtime/settlement_projection.py:250-310`） | projection 模式要求 V25 settle 已 committed；缺事实链或 ToolResultRecord 时停止，不伪造 Cordis success（`v29/runtime/worker.py:217-240`）。通用 G4→owner 自动桥接见 §5 未验证项。 |

### 1.4 生产 V25 执行段

**事实 — identity binding。** Python 入口发送 `v29-owner-execute/v1` 的 `record/auth/evidence_dir/obligation_envelope` 和可选 `process_context`（`v29/exec/native.py:1061-1087`）。Rust 要求 obligation 的 `external_execution_id` 与 record 完全相同，并验证 exact obligation/effect identity；Cordis `effect/run/episode/fiber` 由 obligation payload 绑定到 V25 execution（`v29/exec/native/src/lib.rs:773-849`）。

**事实 — create/claim/boundary。** create 必须得到 generation 1/state planned；claim 产生单次 permit；boundary 必须首次 committed，replay 不授权新 action，unknown/conflict 也不进入 action（`v29/exec/native/src/lib.rs:908-962`）。SQL claim 对既有 `(execution_id,attempt)` 返回 `intent_already_exists`，对 ticket identity collision 返回 `identity_conflict`（`v29/exec/ledger.py:426-440`）。

**事实 — action 前 guards。** boundary 后必须 reread 到相同 durable receipt，再进行 DB clock sample、revalidate、deadline/lease/expiry 检查和实际 IDLE 检查；可选 approval checkpoint 后也重新检查 IDLE（`v29/exec/native/src/lib.rs:963-1054`）。Executor port 本身只接受 committed BoundaryReceipt，注释明确不存在第二条 unauthenticated path（`v29/exec/native/v25-core/src/ports.rs:258-266`）。

**事实 — exactly once attempt，而非 exactly once external effect。** `PreparedProcessInvocation.execute_once` 在 trusted roots 验证后调用 vendored executor 一次；报告拒绝 `retry_count != 0` 或 `external_io_count > 1`，responded outcome 要求恰好一次 IO（`v29/exec/native/src/process_executor.rs:176-202`、`v29/exec/native/src/process_executor.rs:230-252`）。这证明的是本实现不自动重试，不是对外部世界“恰好一次”的理想化保证。

**事实 — evidence/outcome/settle。** action 后先 append evidence，再 record outcome，最后 settle；对 responded outcome，exact response bytes 先落 guard-local slot，settle 前重新认证 digest。动作之后的失败保持 `action_attempted=true`，不自动 replay（`v29/exec/native/src/lib.rs:1056-1101`、`v29/exec/native/src/lib.rs:1138-1268`）。

**事实 — SQL receipt 顺序。** `record_outcome` 在 attempt lock 下验证 evidence/record/boundary binding，写 visible evidence/outcome receipt，并将 execution 推到 RECEIPTED；ToolResultRecord 先是 pending（`v29/exec/ledger.py:885-1007`）。`settle` 只消费 visible 且 outcome/digest 相符的 receipt；exact replay 返回 Replay，不同结果 Conflict；responded outcome 同时将 ToolResultRecord 置为 settled（`v29/exec/ledger.py:713-824`）。

### 1.5 V25 settlement → Cordis effect/debt/successors

**事实。** `SettlementProjectionWriter` 不是 executor：不做外部 IO、不 redispatch、不直接写 authority tables，所有 terminal mutation 只经 `advance/advance_v2`（`v29/runtime/settlement_projection.py:1-9`）。它交叉核验 settle receipt、outcome receipt、execution、obligation、effect 和 ToolResultRecord，包括 SETTLED core、visible receipt、identity/fence/ticket、input digest 和 exact claim token（`v29/runtime/settlement_projection.py:95-220`）。

**事实。** outcome 投影保持语义分裂：`send_uncertain` 走 v1 `class=unknown`；`known_not_sent` 走 v2 `class=not_sent`；responded outcome 必须从 settled ToolResultRecord 恢复精确 response body，缺失或 digest/shape 不符返回 not_run/refused（`v29/runtime/settlement_projection.py:222-248`、`v29/runtime/settlement_projection.py:250-310`）。

**事实。** 对 model/tool 的 success/failure，`run_delta` 通过 `run_settle_facts` 计算 run state、budget 和后续 model/tool successors；unknown 使用无 successors 的 `unknown_delta`（`v29/cordis/schema_v2.sql:4330-4376`、`v29/cordis/schema_v2.sql:1860-1870`）。unknown apply 在同一事务中创建绑定 effect/run 的 open execution debt，reason 为 `unknown_effect_debt`（`v29/cordis/schema_v2.sql:6248-6278`）。effect、events 和 ready successors 最后由同一权威 apply 阶段写入（`v29/cordis/schema_v2.sql:6324-6374`）。

## 2. V25 seam：字段、状态、幂等、retry、unknown

### 2.1 字段所有权与必要字段

| 类别 | 必要事实 | 精确证据 |
|---|---|---|
| request / response | request 闭集为 `v/request_key/method/payload` 加可选 `obligation_id/expected_version`；response 为 `v/ok/disposition/error` 加可选 `obligation/receipt` | `v29/contracts/envelope.py:15-23`、`v29/contracts/envelope.py:205-260` |
| LedgerPort | `claim(record,current_auth)`、`commit_boundary(permit)`、`revalidate(current_auth,record)`、`settle(original_identity,current_auth,outcome,outcome_digest)`、原身份 reconcile/reread | `v29/exec/seam.py:49-58`、`v29/exec/native/v25-core/src/ports.rs:56-94` |
| ExecutionRecord | `execution_id/attempt/idempotency_key/original_fence/original_owner/artifact_ref/input_bytes_sha256/budget/deadline/retry_policy` | `v29/exec/native/v25-core/src/types.rs:209-228` |
| original vs current auth | OriginalIdentity 保持 execution/attempt/original_fence/idempotency_key；CurrentAuth 另含 owner/current_fence/lease；successor 可 reconcile，不能 redispatch 原 attempt | `v29/exec/native/v25-core/src/types.rs:343-349`、`v29/exec/native/v25-core/src/types.rs:414-420` |
| permit / receipts | permit 单次消费；boundary 与 settle receipt 都绑定 execution/attempt/ticket/fence/time，settle 另绑定 outcome/digest | `v29/exec/native/v25-core/src/types.rs:422-512` |
| evidence | 绑定 execution/attempt/idempotency/fences/ticket/boundary、observation/digests、clock/cleanup/debt/artifact/runtime metadata | `v29/exec/native/v25-owner/src/owner.rs:895-930` |
| obligation | 绑定 external/origin execution 与 Cordis effect/run/episode/fiber；state+generation 由 ExternalObligationService 所有 | `docs/designs/v29-obligation-api-v1.md:17-35`、`v29/exec/schema_v1.sql:289-295` |
| G4 dispatch/result | dispatch=`effect_id/run_id/kind/input/context`；result=`disposition/value/error/cleanup/residual_debt/wall_ms` | `v29/runtime/gateway.py:49-75` |
| process reservation | 形状为 `v25:<external_execution_id>:<attempt>`；不是跨 attempt 去重键 | `v29/exec/native/src/process_executor.rs:160-171`、`docs/designs/v29-exec-seam-v1.md:100-107` |

**事实。** 字段所有权禁止 adapter 双写权威事实：Cordis 身份/组合生命周期归 Cordis/ExternalObligationService，V25 execution/attempt/boundary/outcome/evidence 归 V25 ports，ToolResultRecord 归 V25OwnerRuntime guard/settle 路径（`docs/designs/v29-exec-seam-v1.md:80-87`）。

### 2.2 状态必须分层解释

| 层 | 状态 / 分类 | 证据 |
|---|---|---|
| seam disposition | `committed/replay/conflict/stale/unknown` | `v29/contracts/envelope.py:23` |
| V25 core | `PLANNED/CLAIMED/DISPATCHED/RECEIPTED/SETTLED`；SETTLED 本身不代表外部成功 | `v29/exec/native/v25-core/src/state.rs:1-31` |
| external outcome | `known_not_sent/responded_ok/responded_error/send_uncertain` | `v29/exec/native/v25-core/src/types.rs:514-541` |
| Cordis 映射 | 分别为 `not_sent/succeeded/failed/unknown` | `v29/exec/seam.py:61-66` |
| obligation | `planned/boundary_committed/executing/evidence_ready/settled/visibility_unknown/unknown/compensating/compensation_not_sent/resolved_not_sent/resolved` | `v29/exec/schema_v1.sql:275-286` |
| Cordis effect | `ready/claimed/succeeded/failed/not_sent/unknown/cancelled`；not_sent/cancelled 不携带 response outcome | `v29/cordis/schema_v1.sql:542-551` |
| G4 cleanup/status | cleanup=`complete/pending/unknown`；status=`found/known_not_sent/pending/unknown` | `v29/runtime/gateway.py:16-22` |

**事实。** `visibility_unknown` 是 ledger 可见性不可证明，不等于 provider 已发出但结果不明的 `send_uncertain`。owner 在 admission 和 dispatch 前 probe ledger visibility；obligation crash vector 禁止可见性不明时外呼或补偿猜测（`v29/exec/native/v25-owner/src/owner.rs:531-547`、`docs/designs/v29-obligation-api-v1.md:106-110`）。

### 2.3 幂等与 replay

- **事实 — service 请求：** replay identity 是 session principal + request_key + method + canonical payload digest；相同请求返回 stored result，不同 payload/method 是 request_conflict（`v29/exec/schema_v2_adaptations.sql:54-60`、`v29/exec/schema_v2_adaptations.sql:85-96`）。principal 不来自 envelope 自报，而来自 `session_user`（`v29/exec/seam.py:381-428`）。
- **事实 — durable V25 intent：** 已存在 `(execution_id,attempt)` 不会因 idempotency_key 相同而变成可重发许可；重复 NativeOwnerExecute 的既有测试断言在 claim 停止且没有第二次 action/evidence（`v29/exec/ledger.py:426-440`、`v29/tests/test_g3_native_owner.py:198-205`）。
- **事实 — boundary/settle：** boundary 只按 exact ticket replay，settle 只按 exact outcome+digest replay；mismatch 均 Conflict（`v29/exec/ledger.py:532-547`、`v29/exec/ledger.py:734-746`）。
- **事实 — not_sent projection：** requests table 是唯一 receipt authority；exact effect/request replay，terminal row 缺 exact receipt 时 fail closed，不造第二 receipt（`v29/cordis/schema_v3_projection_base.sql:61-93`）。

### 2.4 Retry 与 unknown 的处理

**事实 — 禁止自动 retry。** v1 RetryPolicy 只有 `automatic_retry=forbidden` 与 `new_attempt=requires_new_policy_commit`（`v29/exec/native/v25-core/src/types.rs:164-207`）。新 physical attempt 的 durable authorization 要求前一 attempt 已 SETTLED known_not_sent、零 boundary、完整一致的 visible known-not-sent evidence、无 restore/owner-generation ambiguity（`v29/exec/schema_v3_retry_base.sql:659-718`）。

**事实 — peer dedup 不是口头承诺。** 新 attempt 必须保持 execution/artifact/policy identity，peer promise 为 `same_key_non_repetition`，且选定 wire key 的解码字节跨 attempt 相同（`v29/exec/schema_v3_retry_base.sql:586-616`、`v29/exec/schema_v3_retry_base.sql:721-750`）。默认 reservation 含 attempt，不能擅自当作跨 attempt 相同键（`v29/exec/native/src/process_executor.rs:160-171`）。

**事实 — ack recovery 不等于外部重试。** claim unknown 先 reread record，只有确定不存在时才允许一次 ledger claim 重试；settle unknown 的一次 re-presentment 不调用 executor，第二次 unknown 即失败（`v29/exec/native/v25-owner/src/owner.rs:703-743`、`v29/exec/native/v25-owner/src/owner.rs:964-1000`）。boundary unknown 时，reread 到 boundary 会走 uncertain-without-executor，查无 boundary 才可 pre-boundary known-not-sent（`v29/exec/native/v25-owner/src/owner.rs:615-641`）。

**事实 — reconcile 保守归并。** 它只使用 durable snapshot；无 visible evidence、visibility ambiguous、含 send_uncertain、多个 responded payload 或 responded/non-responded 混合都会归为 send_uncertain，必要时形成 debt（`v29/exec/ledger.py:1063-1107`、`v29/exec/ledger.py:1131-1184`）。已 settled 后的 late evidence 只做 `late_evidence_annotation_only` debt，不覆盖 outcome（`v29/exec/ledger.py:1109-1123`）。

## 3. G4 model/tool 接入与既有测试意图

**事实 — provider seam。** `ProviderGateway` 闭集为 `capabilities/start/send/interrupt/cleanup/subscribe/status/reconcile/close`；owner 带 `owner_key/fence/catalog`（`v29/runtime/gateway.py:18-22`、`v29/runtime/gateway.py:41-46`、`v29/runtime/gateway.py:78-89`）。fake 按 kind 调 model_handler 或按 `input.key` 调 tool_handler；异常归 send_uncertain，缺失 tool 归 responded_error（`v29/runtime/gateway.py:128-163`）。

**事实 — receipt 不由语言 handler 直接写库。** worker 将 ExecutionResult 统一翻成 model/tool settlement envelope，Cordis 再验证 pin、contract、descriptor digest、batch 和 budget（`v29/runtime/worker.py:72-104`、`v29/cordis/schema_v2.sql:3021-3074`）。model result 的 intents 由 Cordis 生成带 pin/descriptor/contract 的 successors（`v29/cordis/schema_v2.sql:3076-3135`）。

**既有测试脚本的静态证据（本次未执行）：**

- 垂直 lane 断言 model → 两个 tool → model → terminal_success，第二个 model 从 Cordis history 收到两个 pinned tool receipts，send_count=4（`v29/tests/test_agent_loop.py:384-429`）。
- unknown lane 断言 run=blocked_unknown、在第二个 model 前停止、创建 debt，operator resolve 后进入 terminal_blocked（`v29/tests/test_agent_loop.py:517-543`）。
- 真实 process projection lane 断言一次 spawn、record_outcome 先于 settle、projection 不 respawn，重复 projection 为 replay（`v29/tests/test_settlement_projection.py:331-400`）。
- crash-after-V25-settle lane 用 counting gateway 断言 recovery 零 send，并经 projection 到 not_sent（`v29/tests/test_settlement_projection.py:586-618`）。

## 4. 可复用 seam 与不可另造边界

### 4.1 事实支持的复用建议

1. **复用 canonical/outcome 常量，但保留显式 envelope adapter。** `V25_OUTCOME_MAPPING` 和 `SEAM_WRITE_ORDER` 已集中定义，G4 gateway 也复用同一 mapping（`v29/exec/seam.py:61-75`、`v29/runtime/gateway.py:14-16`）。但是 shared parser 顶层闭集不含 `schema/principal`，G3 translator 要求 schema 并从 session_user 重写 principal，SQL dispatcher 从 payload 读取 expected_version；这些入口不能未经验证就互换 bytes（`v29/contracts/envelope.py:15-17`、`v29/exec/seam.py:381-428`、`v29/exec/schema_v2_adaptations.sql:127-141`）。
2. **语言执行器接到现有 Executor/ProviderGateway 一侧，而不是另写 ledger。** V25 Executor 只接受 committed boundary，G4 worker 已提供 dispatch/result 形状（`v29/exec/native/v25-core/src/ports.rs:258-266`、`v29/runtime/gateway.py:49-89`）。
3. **复用 NativeOwnerExecute 的单次动作与 evidence/settle 纪律。** 其 guards 和 post-action failure 语义已经具体实现，不应为 harness 再发明一套 claim/boundary 顺序（`v29/exec/native/src/lib.rs:908-1054`、`v29/exec/native/src/lib.rs:1185-1268`）。
4. **复用 SettlementProjectionWriter 做 V25→Cordis 终态与 crash recovery。** 它已经提供 fact validation、ToolResultRecord 恢复、无 IO replay 和 worker recovery-first 接入（`v29/runtime/settlement_projection.py:1-9`、`v29/runtime/worker.py:171-200`）。
5. **所有 Cordis 状态变化继续经 `advance/advance_v2`，obligation 状态继续经统一 service。** `CordisSqlDriver` 只经这两个 writer；obligation 的直接 DML 已撤销，16 个 wrapper 共用 `apply_obligation`（`v29/runtime/cordis_sql_driver.py:52-100`、`v29/exec/schema_v2_adaptations.sql:215-247`）。

### 4.2 不可另造的边界

- **不可另造 authority writer 或 external outcome。** Cordis effect 表明确要求外部动作 settlement 引用 V25 receipts，不独立改写 external outcomes（`v29/cordis/schema_v1.sql:556`）。
- **不可在 DB transaction 内执行外部动作。** 现有 owner 在 action 前证明 IDLE，projection 本身不做外部 IO（`v29/exec/native/src/lib.rs:996-1002`、`v29/runtime/settlement_projection.py:1-9`）。
- **不可用 Cordis 重发重建 ToolResultRecord。** projection 必须从 durable settled record 恢复精确 body（`v29/runtime/settlement_projection.py:222-248`）。
- **不可把 `known_not_sent` 写成 failure，或把 `send_uncertain` 写成 success。** legacy worker 对前者停止，projection 对后者写 unknown+debt（`v29/runtime/worker.py:242-250`、`v29/runtime/settlement_projection.py:250-285`）。
- **不可凭 idempotency_key/reservation 自行重试。** 必须满足 durable new-attempt authorization（`v29/exec/schema_v3_retry_base.sql:659-750`）。
- **不可把 `SqlCordisDriverPort.finish` 当通用生产替代。** 该类不是 RuntimeWorker 默认 DriverPort，finish 需要 explicit legacy/no-V25 opt-in，且 known_not_sent 返回 unsupported（`v29/runtime/cordis_sql_driver.py:977-985`、`v29/runtime/cordis_sql_driver.py:1644-1670`）。

## 5. 推断与未验证

### 5.1 INFERENCE — 对候选多语言 harness 架构的含义

1. **最小 harness 合同应是“Cordis 参与者合同”，不是单纯 invoke/query ABI。** 至少要携带 Cordis effect/claim 与 V25 execution/boundary/outcome 的映射，并保留 replay、unknown、new-attempt authorization 和 recovery；这些语义无法从单一函数签名推导（`v29/exec/native/v25-core/src/types.rs:209-228`、`v29/runtime/worker.py:171-200`、`v29/exec/schema_v3_retry_base.sql:659-750`）。
2. **合理复用点是两层 adapter：语言 handler → V25 Executor/owner；V25 committed facts → Cordis projection。** 这样语言实现不直接获得 obligation/effect/event/debt 写权（`v29/exec/native/v25-core/src/ports.rs:258-266`、`v29/runtime/settlement_projection.py:1-9`）。这是基于现有边界的推断，不是已批准设计。
3. **in-backend 与 external host 可共享 outcome/receipt/projection 语义，但不能共享“动作期间同一事务/同一快照”的表述。** 当前 external 路径在动作前显式 IDLE，动作后再进入短 ledger/projection 事务（`v29/exec/native/src/lib.rs:996-1054`、`v29/exec/native/src/lib.rs:1185-1268`）。

### 5.2 UNVERIFIED — 不得写成已完成的事实

1. **通用生产桥接未验证。** 测试 lane 手工构造 record/obligation 并调用 NativeOwnerExecute；尚未据此证明任意 G4 model/tool 或任意语言 handler 都有自动 V25 映射（`v29/tests/test_settlement_projection.py:312-336`）。
2. **真实 provider reconcile 未验证。** fake 的 status 恒 unknown，reconcile 恒 send_uncertain/reconcile_unavailable（`v29/runtime/gateway.py:175-183`）。
3. **跨入口 byte-level envelope compatibility 未验证。** seam 文档本身仍是 G0 candidate，shared parser 与 G3 translator 形状不同；需要专门兼容性证据，而不是宣称单一 byte envelope 已统一（`docs/designs/v29-exec-seam-v1.md:3-11`、`v29/contracts/envelope.py:15-23`、`v29/exec/seam.py:340-428`）。
4. **本次没有新执行证据。** 所有测试引用均为静态阅读既有断言；本报告不声称这些 gate 在当前工作区重新通过，也不评估 G6/G7 就绪度。
5. **完整 compensation/authority 矩阵不在 T2 结论内。** 本报告只覆盖原 attempt dispatch/settle 及其必要 obligation 状态；补偿准入、审批与 unknown_safe 的完整合同见 `docs/designs/v29-obligation-api-v1.md:75-101`，需相应专题验证。

## 6. Done-when 对照

- **effect 派发→执行→结算链：** §1 已从 session/run/effect、claim、V25 execute、receipt 到 Cordis projection/debt/successors 逐段还原始精确行号。
- **V25 seam 字段/状态/幂等/retry/unknown：** §2 分层列示，未混淆 core、external、obligation、effect 与 visibility 状态。
- **G4 model/tool 接入：** §3 定位 ProviderGateway、RuntimeWorker、Cordis run successors 与既有测试 lane。
- **可复用 seam 与不可另造边界：** §4 给出实现依据；§5 将架构推断和未验证项单列，不作 GO/NO-GO 裁决。
