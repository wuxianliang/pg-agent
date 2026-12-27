# V29 G5H-R1 — Durable S1 tool dispatch idempotency 实施计划（2026-12-27）

**状态：** PLAN ONLY。本文件不修改 `v29/**`、不改 SQL、不运行实现。
**基线：** `main` / `ebfbd4b1`（`v29: complete G5H final acceptance`）。
**Goal ID：** `v29-g5h-r1`。
**设计基线：** 上一轮 RepoPrompt Oracle 对 R1 的裁决（用户消息中的 R1 设计基线）；本计划已用仓库代码逐项核对，凡与代码不一致处按代码修正。
**参与度：** 用户明确要求低参与度、不提问、不等待确认；本文把所有未决点写成假设与默认裁决。

---

## 0. 结论摘要

R1 可以在**不新增 migration、不修改冻结 SQL** 的前提下实现，前提是 R1-00 的 9 项事务可行性审计全部通过。设计采用两段式：

1. **T1（attempt admission）**：用现有 `v29_cordis.harness_event_append` 写入唯一的 `harness.prepared` 事件，提交后只有插入者得到 `fresh`；任何重复、冲突、过期、待定或不确定的请求都在调用 G5 之前结束。
2. **T2（execution + settlement）**：`fresh` 的调用者在**一个 writer 连接、一个事务、一次 commit** 内完成 `harness.dispatched` → 真实 `pgagent_wasm.execute_step` → receipt/response 校验 → 可选 episode CAS → `v29_cordis.advance_v2` 结算 → `harness.settled/unknown` 终止事件 → 必要的 stream projection。

默认 `HarnessGateway.send` 在未配置 admission 时**fail closed**，不再执行 G5；slot hooks 降级为测试遗留，不得作为持久化 authority。重复请求只读取已提交的 `v29_cordis.effects.outcome` 或返回 withheld 的 `pending/unknown`，不产生第二次执行、结算、事件、投影或状态写回。

**否决权：** R1-00 若证明现有 authority 不能支撑 T1/T2（S01–S05），本计划标记 **BLOCKED**，不得用 fake、slot hook、第二连接或新 migration 伪实现。

---

## 1. 目标、范围、非目标、完成判据

### 1.1 目标

同一合法 Cordis S1 `tool_call` 授权（`effect_id + attempt + fence + request_kind + frozen target identity`），在默认可执行路径上最多进入一次真实 G5 `execute_step`；重复请求只读取已提交事实或进入受控恢复，不产生第二次执行、结算、事件、投影或状态写回。

### 1.2 范围

- S1 `tool_call`（`request_kind='dispatch'`，`profile='s1_wasm'`，`execution_lane='g5'`）。
- 默认 `HarnessGateway.send` 的安全行为。
- 非测试专属的最小 composition 入口：`HarnessDispatchAuthority` / `compose_harness_dispatch`。
- 持久化 attempt admission（T1）与单事务执行/结算（T2）。
- ACK loss、并发、rollback、crash、recovery 的验证。
- 真实 PostgreSQL + 真实 G5 `execute_step` 的 live gate。
- 文档回写：HM、HL、README、final acceptance、R1 closeout。

### 1.3 非目标

- 不实现 `observe` 执行路径（当前只有协议编解码，`v29/runtime/harness_protocol.py:80-88,812-818`）。
- 不扩展 listener（`harness_listener.py` / `harness_listener_coordinator.py`）。
- 不接 inverse/teardown 的真实 Cordis authority。
- 不扩 H4 的 timeout/crash/unknown lane（当前只有 ok lane 经真实 V25 `NativeOwnerExecute`）。
- 不完成 §14 G8-S 联合接口（`docs/designs/v29-cordis-harness-contract-2026-12-26.md:1141`）。
- 不做 production activation；不接 `RuntimeWorker`/driver 的生产 harness 接线（只加 `settlement_envelope` 的 guard）。
- 默认不新增 migration；不改冻结 SQL 的 claim-first 语义（D-G5H-14）。
- 不改 retention、不改 `v29/exec/native/**`、不改 `v29/wasm/**`。

### 1.4 完成判据（机器可判定）

R1 完成当且仅当以下全部成立：

1. `HarnessGateway.send` 在 `admission is None` 时返回 `send_uncertain` + `settlement="withheld"`，且 `invoker.calls == 0`；构造层不再允许“无 admission 但可执行”。
2. 同一 `(effect_id, attempt, fence, request_kind, frozen target identity)` 的第二次 `send` 在 `execute_step` 之前结束；顺序重复与并发重复都满足。
3. 所有真实 G5 场景中，**实际 `execute_step` 调用次数** 每个 admitted attempt 恰好 1；不能只看 `step_receipts` 数量。
4. T2 只有一次 `commit()`；任一阶段失败时 rollback 后没有 G5 receipt、Cordis settlement、harness terminal event 或 stream entry；没有第二连接、没有隐式 commit、没有自动重试。
5. `replay` 只从 `v29_cordis.effects.outcome` 读取已提交事实，并用 terminal event 的 `output_digest` / `reason_code` 做绑定校验；读取失败返回 `replay_unavailable`，不合成精确响应。
6. R1-01–R1-18 矩阵全部 PASS，且每条都有命令、退出码、计数、路径。
7. 既有 gate 无回退：protocol 759、gateway 1028、composition 620、idempotency 406、negative 118、inverse 827、teardown 1624、process 51、binding_unit 16（基线数字，允许增加，不允许减少）。
8. 没有新增 migration，没有修改 `v29/cordis/schema_*.sql`、`v29/cordis/migrations.py`、`v29/exec/native/**`、`v29/wasm/**`。
9. 独立 review PASS；HM/HL/README/final acceptance/R1 closeout 已回写；单里程碑 commit 已按路径逐项暂存（不 `git add -A`）。

---

## 2. 当前状态与证据

### 2.1 默认 Gateway 的重复执行缺陷

- `HarnessGateway.send(owner, dispatch)` 是唯一 S1 tool-call 入口：`v29/runtime/harness_gateway.py:1056`。
- 配置里的 slot hooks 全部可选：`HarnessGatewayConfig.slot_lookup/slot_store/replay_result` 默认 `None`，`v29/runtime/harness_gateway.py:273-276`；校验只检查 callable，`:292-297`。
- `send` 只有在 `slot_lookup is not None` 时才查重：`v29/runtime/harness_gateway.py:1081-1095`；默认路径直接进入 `raw_response = self.config.invoker(request_bytes)`，`:1107`。
- 单测已把该行为钉住：`v29/tests/test_harness_idempotency.py:375-387`（“legacy gateway still re-invokes without slot hooks”，`invoker.calls == 2`，`recorder.calls == 2`）。
- 负向 gate 明确打印未实现：`v29/tests/test_harness_negative.py:409-451`，其中 `:419-420` 断言 invoker 被调用两次；`:446-451` 追加 `"gateway-level duplicate dispatch idempotency: NOT_IMPLEMENTED; same attempt/seq re-invokes G5 (owner H2a-05)"`；`:453-463` 只打印，不失败。
- G5 侧没有 dedupe：`G5_EXECUTE_SQL = "SELECT pgagent_wasm.execute_step(%s)"`，`v29/runtime/harness_gateway.py:105`；调用点 `G5Invoker.invoke`，`:483-504`；每次调用由 G5 自己 mint 新的 `step_execution_id`（`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:270-271` 明确不读调用方身份字段；`v29/wasm/pgagent_wasm/src/executor.rs:80,258-289`）。
- `HarnessGateway`/`G5Invoker`/`HarnessDispatchAdapter`/`HarnessAttemptRecorder` 没有生产 composition：只在 `v29/tests/**` 和 `v29/.scratch/h2a-harness-guests/negative/run.py:572-582` 构造；`RuntimeWorker` 默认用 `FakeProviderGateway`，`v29/runtime/worker.py:116,202-207`。

### 2.2 已有的持久化 authority（无需新 migration）

- 迁移 18/19/20/21 已注册：`v29/cordis/migrations.py:70-109`；`g5h = 1–5,7–21`，unknown probe 22（`docs/reviews/v29-g5h-final-acceptance.md:29`）。
- `harness_event_append(bytea)`：`v29/cordis/schema_v4_harness.sql:355`；`SECURITY DEFINER`，`v29_runtime` 可执行（`:842-845`）。
  - 先取 `pg_advisory_xact_lock(24,1)`，再锁 effect：`:492`。
  - effect 的 `attempt/fence` 必须与 payload 完全一致，否则 `stale/stale_claim`：`:507-512`。
  - 语义 slot：`prepare`/`start`/`terminal`/`late_audit`，每 slot 至多一个：`:524-577`；`>1` 返回 `integrity_error`，`:579-582`。
  - 同 kind 同 payload 返回 `replay`，同 kind 不同 payload 返回 `event_conflict`，terminal 后 append 返回 `terminal_immutable`：`:583-646`。
  - `expected_entity_seq` 必须等于当前 max：`<` 返回 `stale`，`>` 返回 `sequence_gap`；首个事件必须是 `harness.prepared` 且 seq 0：`:648-661`。
  - 事件插入后在同一事务内组合 `run_stream_project_entry`，投影失败 `RAISE P0001` 回滚整个调用：`:786-805`。
- `harness_attempt_fold(uuid)`：只读 fold，验证 seq 连续性、冻结身份、合法转移、terminal 不可变，返回 `integrity_error` 而非猜测；`v29/cordis/schema_v4_harness.sql:847-1038`，`v29_runtime` 可执行 `:1035-1038`。
- `harness_episode_snapshot_cas(bytea)`：`v29/cordis/schema_v5_episode.sql:48`；一张当前快照/ episode，`revision` 是 CAS authority，`state_bytes` 是权威字节存储，`:10,42-46`。
- `v29_cordis.advance(uuid,bytea)`：claim-first；固定 advisory lock `(24,1)` 在行锁之前，`v29/cordis/schema_v2.sql:278`；claim 分支 `UPDATE effects SET status='claimed', attempt=attempt+1, fence=fence+1, ...`，`:404-408`；settle 分支要求 token 精确匹配，`:411-413`。
- `v29_cordis.advance_v2(uuid,bytea)`：v=1 委托 `advance`，v=2 `not_sent` 精确完成，`v29/cordis/schema_v3_projection.sql:14-31`。
- 唯一性：`events_entity_order_unique UNIQUE(entity_type,entity_id,entity_seq)`，`v29/cordis/schema_v1.sql:579`；`requests_effect_unique UNIQUE(effect_id)`，`:607`。
- `effects` 行含 `status/attempt/fence/claim_owner/outcome/outcome_digest`：`v29/cordis/schema_v1.sql:507-529`；`v29_runtime` 对 v1 表（含 `effects`/`events`）有 SELECT：`:794`（`GRANT SELECT ON ALL TABLES`，只覆盖 grant 时已存在的表）。
- `harness_attempt_id` 由 Host 按 `uuid5("v29-harness-attempt:{effect_id}:{attempt}:{fence}")` 派生：`v29/runtime/harness_gateway.py:125-135`；claim 提取允许 caller 覆盖，`:706-713`——这是一个必须收紧的授权身份缺口（见 D6）。
- `HarnessAttemptRecorder` 只做 payload 映射与 canonical 编码，无数据库依赖：`v29/runtime/harness_composition.py:458-465`；`prepared_request()` 默认 `expected_entity_seq=0`，`:1032-1040`；`events()` 默认 prepared 从 0 开始、后续从 1 开始，`:966-980`。
- `HarnessDispatchAdapter` 只接受 `request_kind='dispatch'`：`v29/runtime/harness_composition.py:673-677`；需要调用方先持有 claim token 和 claim-row snapshot，`:190-428`。
- `worker.settlement_envelope` 已把 `ExecutionResult` 映射为冻结的 G2 结算 envelope：`v29/runtime/worker.py:72-105`；`send_uncertain` 只映射为 `unknown`。

### 2.3 为什么 T2 必须绕开现有 port/observer

- `SettlementProjectionWriter` 通过 `self.driver.observer.cursor()` 读事实，并在每次读后 `rollback()`：`v29/runtime/settlement_projection.py:76,88-102,109-135,203-214`。若 `observer is writer`，这些 `rollback()` 会中止调用方事务；若用第二连接，则 receipt 读取不在 T2 事务内。因此 T2 不能复用它，必须在同一 writer 连接上读 receipt/effect。
- `SqlSessionPort` 每次调用要求连接 IDLE、`autocommit is False`，并且“一条 SELECT + 一个自有事务”：`v29/runtime/sql_session_port.py:515-528`；`ensure_idle_connection` 拒绝非 IDLE/autocommit，`v29/runtime/sql_port_boundary.py:302-325`。T2 不能把结算 leg 路由进这些 port。
- `G5Invoker` 明确为组合事务设计：`commit=False` 默认，`v29/runtime/harness_gateway.py:305-323`，只有 `commit=True` 才提交，`:486-491`。
- `SqlCordisDriverPort.prepare` 在 claim 后提交（`v29/runtime/cordis_sql_driver.py:1334`）；`finish` 在结算后另一次提交（`:1683`）。这说明 claim 与 finish 之间本来就是两个事务，T1/T2 可以插在两者之间，但不能把 `finish` 的 port 事务直接嵌套进 T2。
- 外部 IO 不进数据库事务（AGENTS.md，v8 不变量 4）。G5 `execute_step` 是**数据库内**调用，适合 T2；S3 process 是外部 IO，明确不在 R1。

### 2.4 测试与基线

- 单测实跑（用户提供，R1-00 复跑）：harness_protocol 759、gateway 1028、composition 620、idempotency 406、negative 118（1 项 NOT_IMPLEMENTED）、inverse 827、teardown 1624、process 51、binding_unit 16，全部 PASS。
- 真实 PG 的 harness 测试模式：`ScratchCluster.create()` + `_stage_g5_executor_extension()` + `_apply_registered_steps()`；示例 `v29/tests/test_harness_binding.py:60-75`、`v29/tests/test_harness_registry.py:1070-1090`、`v29/tests/test_harness_attempt.py:1712-1730`、`v29/tests/test_harness_crash.py:1588-1593`。
- `ScratchCluster`：`v29/migrations.py:2423`；`create()` `:2444`；`connect()` `:2532-2564`；unix-socket only，无 DSN；子进程环境剥离 `PG*`/API key，`:2328-2329`，`v29/environment_policy.py:34-51`。
- 真实 G5 执行只出现在 G5 gate，不在 harness gate：`v29/tests/test_g5_executor_budget.py:859-869`、`test_g5_g3_g4_integration.py:105,113`、`test_g5_executor_registry.py:231`；调用 helper `call_function()`，`test_g5_executor_budget.py:192-197`。
- `test_harness_dispatch_live.py` **不存在**；这是 R1-03 的新文件。
- 计数惯例：fake invoker/recorder 用 `calls: list[...]`（`test_harness_gateway.py:162-225`）；DB 边界用前后 `SELECT count(*)`（`v29/.scratch/h2a-harness-guests/negative/run.py:555-560`）；每个 gate 是独立脚本，退出码 0 = PASS，命令形如 `uv run --frozen python v29/tests/test_harness_negative.py`。

### 2.5 文档与状态不一致（R1-04 必须修正）

- README 仍写 probe 21：`v29/README.md:772,859,904,965,1029`；实际 migration 21/probe 22：`docs/reviews/v29-g5h-final-acceptance.md:29`。
- HM §24 H1–H4 退出表全部 PENDING：`docs/reviews/v29-g5h-conformance-matrix.md:616,622-677,797`；final acceptance 却声明 G5H complete。
- HM `:878` 仍说 H2b live claim/settle “未做（D-G5H-22）”，而同文件 `:884-894` 已关闭 D-G5H-22/D-G5H-19。
- D-G5H-06 §13.4 路径授权仍 `open（正式裁决）`：`docs/reviews/v29-g5h-deviation-ledger.md:30,66-71`；§13.4 表在 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`。
- D-G5H-14 保持 claim-first、不 exact replay：`docs/reviews/v29-g5h-deviation-ledger.md:110`；final acceptance `:39`。
- §14 G8-S INCOMPLETE：`docs/designs/v29-cordis-harness-contract-2026-12-26.md:1141,1145`。
- R1 在仓库中**没有**已存在的 milestone 或测试矩阵文本；全仓 grep `R1-01`/`R1-18` 无命中。本计划把 Oracle 版本固定为唯一矩阵（第 6 节）。注意 `R1` 在 G5H 旧文档里还可能指 risk row 或 retention class，不要混用。

---

## 3. 设计决策

### D1. Admission authority 复用 migration 18 的 prepared 事件，不新增表

**决定：** T1 的唯一准入事实是 `v29_cordis.events` 中 `entity_type='harness_attempt'`、`entity_id=harness_attempt_id`、`entity_seq=1`、`event_kind='harness.prepared'` 的行。唯一性由 `events_entity_order_unique` 保证（`v29/cordis/schema_v1.sql:579`），写入由 `harness_event_append` 保证（`schema_v4_harness.sql:355-841`）。

**理由：** migration 18 已经把 prepared 定义为“冻结身份的第一事件”，并强制后续事件与之逐字段一致（`schema_v4_harness.sql:671-690`）。新增 attempt 表会制造第二 authority、需要 migration 22，并让 fold/event/stream 三处真值分裂。

**否决的替代：**
- 新 `harness_attempts` 表 + 唯一约束：需要 migration，超出 R1 默认范围。
- 进程内 slot hooks / dict：不跨进程、不跨 crash，正是当前缺陷。
- 只在 `step_receipts` 上做唯一约束：receipt 是 G5 的事后事实，无法阻止第二次 `execute_step`。

### D2. T1 先提交，T2 后执行；只有 `fresh` 进入 T2

**决定：** T1 在一个事务内完成 `harness_event_append(prepared)` + effect 状态复核，然后 commit；只有返回 `committed` 且复核通过的调用者得到 `fresh`。T2 在 T1 提交后另起一个事务。

**T1 算法（必须在实现中按序）：**

1. `HarnessGateway.send` 先做现有 gate：`listener_call` → `listener_not_supported_in_h2a`；非 `tool_call` → `operation_not_allowed`（`harness_gateway.py:1058-1061`）。
2. `_extract_claim` 读取并校验 `attempt/fence/owner/episode_id/fiber_id/effect_id/binding_digest/expected_entity_seq`（`:655-751`）。
3. 若 `pre_boundary_not_sent` 为真，直接返回 `known_not_sent`，**不进入 admission**（否则会留下无终止的 prepared）。
4. 构建 Harness request bytes（现有 `_build_request`，`:753-791`），计算 `request_digest` / `input_digest`。prepared payload 需要 `episode_epoch >= 1`（`schema_v4_harness.sql:170`）；若 claim 缺 `episode_epoch`，在 admission 前返回 `refused(missing_episode_epoch)`，不得合成默认值。
5. 用同一个 `HarnessAttemptRecorder` 构建 pre-execution attempt record；`recorder.prepared_request(record, expected_entity_seq=0)` 生成 canonical bytes（`harness_composition.py:1032-1040`）。
6. 在 admission writer 连接上执行 `SELECT v29_cordis.harness_event_append(%s::bytea)`，**不 commit**。
7. **仅当 disposition = `committed`**：在同一事务内执行 `SELECT status, attempt, fence, claim_owner FROM v29_cordis.effects WHERE effect_id=%s`；要求 `status='claimed'` 且 token 与 claim 完全一致。`harness_event_append` 已经对该行取 `FOR UPDATE`（`schema_v4_harness.sql:494`），所以这条 SELECT 在锁内读到的是权威状态。不满足 → `ROLLBACK`（丢弃刚写的 prepared 与 stream projection），返回 `stale`/`refused(effect_terminal)`；**不执行**。满足 → `COMMIT`，该调用者是唯一 `fresh`。
8. **若 disposition = `replay`**：不要要求 effect 仍是 `claimed`（terminal 的重复请求必须 replay，而不是 refused）。在同一事务内调用 `harness_attempt_fold`，然后 `COMMIT`（无写入），按 `classify_fold` 返回 `replay/pending/unknown/integrity_error`。
9. **其他 disposition**（`conflict`/`stale`/`refused`）：无成功写入，结束事务并按 D3 映射；不执行。
10. 任何异常：`ROLLBACK`；连接丢弃；不重试。

**为什么先 append 再查 effect 状态：** `v29_runtime` 对 `v29_cordis.effects` 只有 SELECT（`schema_v1.sql:794`），不能直接 `SELECT ... FOR UPDATE`。`harness_event_append` 是 `SECURITY DEFINER`，它在函数内对 effect 取 `FOR UPDATE`；同事务内的普通 SELECT 已处于该行锁下。若 effect 已 terminal，回滚会同时撤销 prepared 和 stream projection，不会留下假准入。

**否决的替代：**
- 先普通 SELECT 再 append：存在 terminal 竞态，append 不检查 effect.status。
- `SELECT ... FOR SHARE`：依赖 `v29_runtime` 的额外锁权限，且 R1-00 无法保证；不作为基线。
- 把 T1/T2 合成一个事务：crash 后 rollback 会抹掉准入，重试可能再次执行；与 Oracle 的“T1 明确提交后只有新创建者进入 T2”冲突。

### D3. Admission 裁决是闭集；除 `fresh` 外全部在 G5 之前结束

**决定：** 裁决闭集：

| 裁决 | 触发 | 是否调用 G5 | 返回 |
|---|---|---|---|
| `fresh` | T1 `committed` 且 effect 复核通过 | 是，且仅一次 | T2 的 `ExecutionResult` |
| `replay` | T1 `replay` + fold 显示 terminal `harness.settled` | 否 | 从 `effects.outcome` 读出的已提交结果，`replayed=True`，`settlement="withheld"` |
| `pending` | T1 `replay` + fold 只有 prepared | 否 | `send_uncertain`，`reason="attempt_pending"`，`settlement="withheld"` |
| `unknown` | T1 `replay` + fold 有 dispatched、无 terminal，或 terminal `harness.unknown` | 否 | `send_uncertain`，`reason="attempt_unknown"`，`settlement="withheld"` |
| `conflict` | `harness_event_append` 返回 `conflict`/`event_conflict` | 否 | `send_uncertain`，`reason="attempt_conflict"`，withheld |
| `stale` | 返回 `stale`/`stale_claim` | 否 | `send_uncertain`，`reason="stale_claim"`，withheld |
| `refused` | `refused` + `invalid_request`/`invalid_transition`/`state_conflict`/`effect_terminal`/`admission_error` | 否 | `invalid_request`/`invalid_input`/`operation_not_allowed` → `responded_error`；其余 → `send_uncertain`；全部 withheld |
| `integrity_error` | fold 返回 `integrity_error`，或 SQL 返回 `integrity_error` | 否 | `send_uncertain`，`reason="integrity_error"`，withheld |

**理由：** `ExecutionResult` 的闭集只有 `responded_ok/responded_error/known_not_sent/send_uncertain`（`v29/runtime/gateway.py:14,61-75`）。`pending`/`unknown` 若直接映射为 `send_uncertain` 并被 worker 结算，会把仍在执行的 attempt 误结算为 unknown，导致原 T2 的 `advance_v2` 得到 `stale_claim` 并回滚已执行的 G5。因此必须增加显式的 `settlement="withheld"` 合同，见 D7。

**否决的替代：**
- 新增第五个 disposition：会扩散到 V25 映射、协议和大量测试；R1 不需要。
- 用 `known_not_sent` 表示 pending：语义错误，且会诱导上游结算。

### D4. T2 是单连接、单事务、单 commit；不允许 port/observer/第二连接/自动重试

**决定：** `G5DispatchTransaction.execute()` 在调用方提供的 writer 连接上按以下顺序执行：

1. 前置断言：连接存在、`autocommit is False`、事务状态 IDLE；否则 `T2PreconditionError`，零执行。
2. `harness_event_append(harness.dispatched)`：`expected_entity_seq=1`（prepared 已占 1），payload 复用同一个 recorder，`execution_lane='g5'`。
3. 同事务 `SELECT status, attempt, fence, claim_owner FROM v29_cordis.effects`；要求 `claimed` 且 token 一致；否则 `ROLLBACK`，零执行（覆盖 T1 与 T2 之间的 terminal 竞态）。
4. `G5Invoker.invoke(request_bytes)`：`commit=False`；`G5_EXECUTE_SQL` 只调用一次；调用前把计数器 `execute_calls += 1`。
5. 解析/校验 G5 response（现有 decoder + protocol）；生成 `ExecutionResult` 和 `output_digest`/`response_digest`。
6. 如果 claim/request 声明 writeback：在调用 G5 前要求 CAS writer 与 expected revision，缺失则拒绝；执行后若 decoded response 含 `state` 文档（`harness_protocol.py:1007`），按 `schema_v5_episode.sql:227` 的 `compare_and_set` 合同构造请求并调用 `harness_episode_snapshot_cas`；没有 state → 跳过；CAS 冲突 → 异常 → rollback；CAS 成功才继续。
7. 对 `responded_ok`/`responded_error`/`send_uncertain`：`worker.settlement_envelope(step, result)` 构建 Cordis 结算 envelope；对 `known_not_sent`：直接构造 `advance_v2` v=2 `class="not_sent"` 合同（参考 `settlement_projection.py:286-309`），**不得**走 `settlement_envelope` 的 failure 映射。执行 `SELECT v29_cordis.advance_v2(effect_id, %s::bytea)`；要求 `disposition='committed'`（`replay` 在 fresh T2 中是异常 → rollback）。
8. `harness_event_append(harness.settled/unknown)`：`expected_entity_seq=2`；payload 使用同一 recorder + response/outcome 字段；终止事件必须在同一事务内写入。`known_not_sent` 走 `harness.settled` + `outcome="not_sent"` + `reason_code`（必须属于 `EVENT_REASON_CODES`，`harness_composition.py:68-81`）；默认选 `execution_interrupted`，若 R1-00 证明该 code 不可用则 STOP，不得伪造 reason。
9. `COMMIT` 恰好一次。
10. 任何异常：`ROLLBACK`；禁止在异常路径上 commit、禁止重试、禁止换连接；返回/抛出带 reason 的失败。若 commit 本身结果不确定（连接丢失/40003/57*），标记 `commit_unknown`，连接丢弃，由调用方按“已提交或未提交”两种事实之一处理，不重放。

**理由：**
- `G5Invoker` 的 `commit=False` 就是为这个边界设计的（`harness_gateway.py:305-312`）。
- `advance` 和 `harness_event_append` 都使用 transaction-scoped `pg_advisory_xact_lock(24,1)`（`schema_v2.sql:278`、`schema_v4_harness.sql:492`），可以在同一事务内嵌套；不会自死锁。
- `harness_event_append` 内部已经组合 stream projection，并在失败时 `RAISE P0001` 回滚（`schema_v4_harness.sql:786-805`），T2 不需要单独的 stream writer。
- 只有同一事务才能保证“G5 receipt + Cordis settlement + terminal event + stream entry”原子。

**否决的替代：**
- `SettlementProjectionWriter`：observer 读 + rollback，破坏 T2 事务。
- `SqlSessionPort` / `SqlCordisDriverPort.finish`：port 要求 IDLE、拥有自己的事务，不能嵌套。
- 先 commit receipt 再另起事务结算：ACK loss 会留下“有 receipt、无 settlement/terminal”的半状态；R1 明确禁止。

### D5. Replay 只读已提交的 `effects.outcome`，不合成精确响应

**决定：** `replay` 分支：

1. 用 `harness_attempt_fold` 确认 terminal 是 `harness.settled`（或 `harness.unknown`）。
2. 从 terminal payload 取 `outcome`、`output_digest`、`reason_code`、`step_execution_id`。
3. 以 `v29_runtime` 读取 `SELECT status, attempt, fence, outcome, outcome_digest FROM v29_cordis.effects WHERE effect_id=%s`；要求 `status` 与 terminal `outcome` 一致、`attempt/fence` 与授权身份一致。
4. 对 `succeeded`：从 `effects.outcome` 的 `output` 字段（base64）解码出原始字节，计算 `hp.output_digest(bytes)`，必须等于 terminal payload 的 `output_digest`；不相等 → `replay_unavailable`，不执行。
5. 对 `failed`：要求 `effects.outcome` 非空，且 `effects.outcome.output.error.code` 与 terminal `reason_code` 一致（若 terminal 有 reason_code）；否则 `replay_unavailable`。对 `not_sent`/`cancelled`：`effects.outcome` 按 `effects_terminal_outcome_shape` 为 NULL（`schema_v1.sql:549`），只校验 effect status 与 terminal 的 outcome/reason，返回 `known_not_sent`/`responded_error`，不合成输出。
6. 返回 `ExecutionResult`，`value` 就是 `effects.outcome` 的原样 JSON，`replayed=True`，`settlement="withheld"`。

**理由：** `harness.settled` payload 只有 `output_digest` 和 `reason_code`，**没有**完整响应（`harness_composition.py:792-860`；`schema_v4_harness.sql:225-240`）。D-G5H-14 明确禁止在 claim 失效后 exact replay，也禁止合成精确响应。`effects.outcome` 是 Cordis 已提交事实，`v29_runtime` 有 SELECT（`schema_v1.sql:794`），`output_digest` 提供了事件与 effect 的绑定。

**否决的替代：**
- 从 terminal event 重新构造响应：payload 不含完整输出，必然合成。
- 重新调用 G5 以“确认”结果：直接违反 R1 目标。
- 返回 `responded_ok` + `{"replayed": true}` 占位：合成响应，禁止。

### D6. 授权身份必须由 Host 派生，caller 不能覆盖 `harness_attempt_id`

**决定：** T1 的 attempt identity 固定为：

`harness_attempt_id = uuid5("v29-harness-attempt:{effect_id}:{attempt}:{fence}")`（现有派生，`harness_gateway.py:125-135`），外加 `request_kind='dispatch'` 与 frozen target identity（`profile/build_id/logical_artifact_id/abi_version/contract_digest/descriptor_digest/budget_digest/pin_id/execution_lane/boundary_digest`）。

如果 `dispatch.context` 提供了 `harness_attempt_id`，必须**逐字等于**派生值；否则 `refused(attempt_conflict)`，零执行。禁止用 caller 提供的任意 attempt id 绕过唯一性。

**理由：** 否则同一 `effect_id/attempt/fence` 可以用两个不同 attempt id 各写一个 prepared，各自执行一次 G5，admission 的唯一性被绕过。`_extract_claim` 当前允许可选覆盖（`:706-713`），R1 必须收紧。

**否决的替代：** 在 SQL 里加 `(effect_id, attempt, fence)` 唯一约束：需要 migration，且 events 表已有 `entity_id` 唯一序，不改冻结 SQL。

### D7. 默认 Gateway fail closed；`settlement="withheld"` 是显式合同

**决定：**
- `HarnessGatewayConfig` 新增 `admission: AttemptAdmissionPort | None` 和 `execution: DispatchExecutionPort | None`；`attempt_recorder` 在可执行 gateway 中必须存在，且必须是 `HarnessAttemptRecorder`（或至少暴露 `prepared_request`/`events`），不能是任意 callable（T1 复用它的 `prepared_request`）。
- `HarnessGateway.send`：`admission is None`、`execution is None` 或 `attempt_recorder` 不具备 `prepared_request` → 返回 `send_uncertain` + `error={"code":"admission_unavailable"|"dispatch_unavailable"|"recorder_unavailable"}` + `settlement="withheld"`，`invoker.calls == 0`。构造层保留可构造性（便于 codec/负向测试），但**任何构造路径都不得静默执行**。
- `ExecutionResult` 追加 `settlement: str = "eligible"` 和 `replayed: bool = False`（追加在 `wall_ms` 之后，保持位置参数兼容）；`settlement in {"eligible","withheld"}`。
- `worker.settlement_envelope` 在 `result.settlement == "withheld"` 时抛 `ValueError("settlement_withheld")`。R1 只加这个 guard，不接生产 worker；未来 `RuntimeWorker.drive` 接线时必须捕获并停止该 step，不得把 withheld 结算为 unknown。
- 非 `fresh` 的所有裁决都返回 `withheld`；`replay` 也 `withheld`（已结算，不能二次结算）。

**理由：** 当前 `send_uncertain` 会被 `settlement_envelope` 映射为 `unknown` 并结算（`worker.py:72-105`）。如果 pending 的重复请求这样做，会把仍在执行的 attempt 误结算，原 T2 的 `advance_v2` 会 `stale_claim` 并回滚真实执行。`withheld` 是显式、可测试的阻断。

**否决的替代：**
- 用 `known_not_sent` 阻断：语义错误，且上游可能据此推进。
- 只在文档里写“不要结算”：不可机器校验，必然被后续 wiring 破坏。

### D8. 最小真实 composition，不接 worker

**决定：** 新增 `v29/runtime/harness_dispatch.py`：

- `G5DispatchTransaction`：T2 的单事务实现。
- `HarnessDispatchAuthority`：持有 admission writer/reader 与 T2 writer，提供 `admit(record)` 和 `execute(claim, request, admission, recorder)`。
- `compose_harness_dispatch(...)`：从 `ScratchCluster.connect(login="v29_runtime")` 或生产等价连接构造一个 `HarnessGateway`；这是非测试专属入口，但 R1 不把它接进 `RuntimeWorker`/driver。

**理由：** 当前没有生产 composition root（2.1）。R1 需要一个真实入口来跑 live gate，同时不打开 production activation。`worker.py` 只加 `settlement_envelope` guard。

**否决的替代：** 直接改 `RuntimeWorker.drive` 接 harness：扩大 scope，且 R1 的测试矩阵不需要。

### D9. 不新增 migration；R1-00 是唯一可以否决设计的步骤

**决定：** 所有 SQL 只用 migration 18/19/21 已有函数与表。R1-00 逐项验证：prepared 可写、fold 可读、effect 状态可读、`execute_step` 可回滚、`advance_v2` 可同事务、CAS 可同事务、advisory lock 可嵌套、stream projection 可回滚、`v29_runtime` 权限足够。

若任何一项失败：
- 不允许“先写一个 migration 22 再说”；
- 标记 `BLOCKED`，写 `docs/reviews/v29-g5h-r1-00-transaction-audit.md`，列出缺失 primitive 与最小 amendment proposal；
- 由用户/下一轮 Oracle 单独裁决 migration，R1-01..R1-04 不启动。

### D10. 测试策略：durable 语义必须真实 PG/G5；fake 只用于纯映射

**决定：**
- R1-01..R1-05、R1-08..R1-18 的持久化/执行语义用真实 scratch PostgreSQL；R1-09..R1-11、R1-14..R1-18 用真实 G5 `execute_step`。
- R1-06、R1-07 的纯分类逻辑可单测；R1-07 另加 live `refused/cross_identity` 用例。
- 每个 live 用例统计**实际 `execute_step` 调用次数**（`G5Invoker.execute_calls` 计数器或包装器），并与 `pgagent_wasm.step_receipts` / `step_execution_id` 交叉核对；两者不一致即失败。
- C17 作为全故障矩阵代表 lane（invalid_response、trap、denied、timeout、unknown）；Rust/MoonBit 至少正常 + 重复 dispatch。MoonBit 若 H5b 仍未准入，记录 `moonbit: BLOCKED (H5b NO-GO)`，不用 fake 替代。
- 并发用独立进程 + barrier，不用线程共享连接；禁止用 `sleep` 当同步。
- crash 用子进程 `os._exit` 在 commit 前退出；父进程检查 rollback 后计数。

---

## 4. 执行索引

| ID | Goal | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| R1-00 | 证明 T1/T2 在现有 authority 上可行，并复现默认重复执行 | 9 项审计全绿 + 默认缺陷计数证据；否则 BLOCKED | `v29/tests/test_harness_dispatch_repro.py`（新）、`docs/reviews/v29-g5h-r1-00-transaction-audit.md`（新） | 无 | M |
| R1-01 | 执行前唯一准入（T1） | `fresh` 唯一、重复/冲突/过期/待定/不确定零执行；单测 + live admission 全绿 | `v29/runtime/harness_attempts.py`（新）、`v29/tests/test_harness_attempts.py`（新）、`test_harness_attempts_live.py`（新） | R1-00 | M |
| R1-02 | Gateway fail closed + 最小真实 composition + T2 | 默认无 admission 零执行；fresh 单事务一次 commit；非 fresh withheld；既有 gate 无回退 | `harness_gateway.py`、`harness_dispatch.py`（新）、`gateway.py`、`worker.py`、相关 tests | R1-01 | L |
| R1-03 | 真实 PG/G5 并发与崩溃 gate | R1-01..R1-18 中所有 live 行 PASS；execute 计数每 attempt 恰好 1 | `v29/tests/test_harness_dispatch_live.py`（新） | R1-02 | L |
| R1-04 | 独立 Review + 文档回写 + 单里程碑提交 | Review PASS；HM/HL/README/final acceptance/closeout 更新；路径逐项 commit | `docs/reviews/**`、`v29/README.md`、`docs/plans/**`（仅本计划） | R1-03 | S |

---

## 5. 工作分解（LoopX todos）

以下 5 段 text 可直接作为 `loopx todo add --goal v29-g5h-r1 --text` 的值；每段自包含，不依赖对话上下文。本节的 write scope 是 **R1 实现阶段**的写路径；本计划文件本身只新增本文档，不修改这些路径。

### 5.1 R1-00 — 事务可行性审计与缺陷复现（否决权）

**Title：** `R1-00 事务可行性审计与默认重复执行复现`
**Priority：** P0
**Depends on：** none
**Write scope：**
- `v29/tests/test_harness_dispatch_repro.py`（新）
- `docs/reviews/v29-g5h-r1-00-transaction-audit.md`（新）
- `v29/.scratch/r1-00/**`（ignored evidence，可写）
**禁止修改：** `v29/runtime/**`、`v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`v29/tests/` 既有文件、`v29/README.md`、`docs/reviews/` 既有文件。

**必须产出的证据：**
1. 默认 `HarnessGateway`（无 slot hooks）同一 `(effect_id, attempt, fence)` 连续两次 `send`：`invoker.calls == 2`，两次 `step_execution_id` 不同；真实 PG 下 `step_receipts` 两行。
2. 并发两进程同一 claim：`execute_step` 两次（缺陷基线），记录 barrier 时间线。
3. 9 项审计逐项 PASS/FAIL：
   - A1 `harness_event_append(prepared)` 以 `v29_runtime` 可提交；event/stream 行数。
   - A2 重复 prepared（同 payload）返回 `replay`；不同 `request_digest` 返回 `conflict`。
   - A3 `harness_attempt_fold` 能区分 prepared-only / dispatched-only / terminal settled / terminal unknown。
   - A4 `execute_step` 在调用方事务内可 rollback；rollback 后 `step_receipts`/execution records 为 0。
   - A5 `execute_step` + `harness_event_append(dispatched)` + `advance_v2(success)` + `harness_event_append(settled)` 在同一连接、同一事务、一次 commit 可行；提交后 1 receipt、1 settlement、事件 seq 1/2/3、stream 行数符合契约。
   - A6 在 A5 的每个阶段注入异常并 rollback：receipt/settlement/terminal/stream 均无残留；prepared 保留。
   - A7 `harness_episode_snapshot_cas` 可在同一事务内调用；CAS 冲突可 rollback 全部。
   - A8 `advance_v2` 与 `harness_event_append` 的 `pg_advisory_xact_lock(24,1)` 同事务嵌套不报错、不自死锁。
   - A9 `v29_runtime` 对 `v29_cordis.effects` 的 SELECT 可读 `outcome/outcome_digest`；`effects.outcome` 能按 `output_digest` 绑定到 terminal event。
4. 每一项记录：命令、退出码、连接 login、关键计数、事务状态、失败时的 SQLSTATE。

**验收命令：**
```
uv run --frozen python v29/tests/test_harness_dispatch_repro.py
uv run --frozen python v29/tests/test_harness_negative.py
uv run --frozen python -m v29.migrations accept --profile g5h
```

脚本退出码语义：默认 `--expect=defect`，缺陷按预期复现（计数与失败模式匹配）→ 0；计数/模式不符合预期 → 1。R1-00 不是“修复后 PASS” gate，而是“缺陷证据 + 可行性” gate。R1-02 完成后，同一脚本必须增加 `--expect=fixed` 模式（断言同一 seam 的 `invoker.calls == 1`、`execute_calls == 1`），R1-04 用 `--expect=fixed` 重跑；历史 defect 证据保留在 audit。

**Done：**
- 缺陷复现计数明确（单元 2 次、live 2 次、并发 2 次）。
- 9 项审计全部 PASS，或任一项 FAIL 时输出 `BLOCKED` + 缺失 primitive + 最小 amendment proposal。
- 审计文档包含每个子项的 `path:line` 证据与原始命令输出摘要（不含密钥）。

**Stop：**
- 任一 A1–A9 FAIL 且无法用现有函数/权限解释 → STOP S01/S02/S03/S04/S05，标记 BLOCKED，不写实现。
- 需要新增 migration 才能继续 → 停止，等待单独裁决。
- live 环境不可用（`PostgreSQLUnavailable`）→ 记录环境阻塞，不用 fake 顶替 live 行。

```text
[v29-g5h-r1 / R1-00] 事务可行性审计与默认重复执行复现（否决权）
priority=P0 depends_on=none
Goal: 在真实 scratch PostgreSQL + 真实 G5 上复现默认 HarnessGateway.send 对同一 (effect_id,attempt,fence) 二次调用 execute_step；逐项验证 T1/T2 所需的 9 个现有 authority 原语（prepared 写入、fold 读取、effect 状态读取、execute_step 可回滚、advance_v2 同事务、episode CAS 同事务、advisory lock 嵌套、stream projection 回滚、v29_runtime 读 effects.outcome）。
Write scope: v29/tests/test_harness_dispatch_repro.py（新）；docs/reviews/v29-g5h-r1-00-transaction-audit.md（新）；v29/.scratch/r1-00/**（ignored evidence）。
Forbidden: v29/runtime/**、v29/cordis/**、v29/exec/**、v29/wasm/**、v29/tests/ 既有文件、v29/README.md、docs/reviews/ 既有文件；不改 SQL、不新增 migration。
Acceptance: uv run --frozen python v29/tests/test_harness_dispatch_repro.py；uv run --frozen python v29/tests/test_harness_negative.py；uv run --frozen python -m v29.migrations accept --profile g5h。
Evidence: 每次命令的退出码；默认顺序重复的 invoker.calls=2 与两个不同 step_execution_id；并发两进程的 execute_step=2；A1-A9 逐项 PASS/FAIL、SQLSTATE、连接 login、事务状态、receipt/settlement/event/stream 计数；文档路径。
Done: 缺陷计数可复核；A1-A9 全 PASS；或任一项 FAIL 时明确输出 BLOCKED、缺失 primitive、最小 amendment proposal 与不得继续的理由。
STOP: 任一 A1-A9 FAIL 且现有函数/权限无法解释（S01-S05）；需要新 migration（S02）；live 环境不可用则记录阻塞，不得用 fake 顶替 live 行（S10）。
```

### 5.2 R1-01 — 执行前唯一准入（T1）

**Title：** `R1-01 持久化 attempt admission（T1）`
**Priority：** P0
**Depends on：** R1-00（必须 PASS，不得 BLOCKED）
**Write scope：**
- `v29/runtime/harness_attempts.py`（新）
- `v29/tests/test_harness_attempts.py`（新）
- `v29/tests/test_harness_attempts_live.py`（新）
- 允许在 `v29/runtime/harness_composition.py` 做**仅限** prepared record 复用所需的提取/小重构（不改变现有 payload 语义）。
**禁止修改：** `v29/runtime/harness_gateway.py`（R1-02 才改）、`v29/runtime/gateway.py`、`v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`v29/README.md`、`docs/reviews/**`。

**实现要点：**
- `AttemptDecision` 闭集：`fresh/replay/pending/unknown/conflict/stale/refused/integrity_error`。
- `AttemptIdentity`：`harness_attempt_id/effect_id/attempt/fence/request_kind/request_digest/input_digest/binding_digest/fiber_id/episode_id/episode_epoch/run_id/generation/target`。
- `build_attempt_record(...)`：pre-execution common record；必须与 R1-02 的 dispatched/terminal record 共用同一函数，禁止两套字段。
- `SqlAttemptAdmission`：
  - `admit(record, prepared_request)`：执行 `harness_event_append`（不 commit）→ 同事务读 effect 状态 → 复核 → commit/rollback；映射 disposition。
  - `refold(attempt_id)`：`harness_attempt_fold`；纯分类函数 `classify_fold`。
  - `read_committed_outcome(effect_id, attempt, fence, terminal_payload)`：D5 的绑定读取；失败返回 `None`/`replay_unavailable`，不合成。
  - 任何异常 → `refused(admission_error)`，连接丢弃，不重试。
- caller 提供的 `harness_attempt_id` 必须等于派生值（D6），否则 `refused(attempt_conflict)`。
- `pre_boundary_not_sent` 在 admission 之前返回，不写 prepared（D2 第 3 步）。

**必须产出的证据：**
- 单测：disposition→decision 映射全覆盖；fold 分类全覆盖；caller-override 冲突。
- live admission：
  - 首次 `fresh`，event seq 1；
  - 顺序重复 `replay`+`pending`，零 execute（本模块无 invoker）；
  - 并发 2/8 进程：恰好一个 `fresh`；
  - 同 identity 不同 `request_digest` → `conflict`；
  - 旧 token（effect 被 re-claim 后 attempt/fence 改变）→ `stale`；
  - prepared-only → `pending`；dispatched-only → `unknown`；terminal → `replay`；
  - effect 已 terminal 但同 token → `refused(effect_terminal)`，prepared 不残留。

**验收命令：**
```
uv run --frozen python v29/tests/test_harness_attempts.py
uv run --frozen python v29/tests/test_harness_attempts_live.py
```

**Done：**
- 同一授权身份在并发/顺序重复下只有一个 `fresh`。
- 非 fresh 全部在 G5 前结束，且 T1 不产生任何 G5 调用。
- live 用例的 event/stream 行数与 rollback 残留计数明确。

**Stop：**
- 无法在不改 SQL 的情况下区分 effect terminal → S03。
- 并发下出现两个 `fresh` → S07，停止并保留证据。

```text
[v29-g5h-r1 / R1-01] 持久化 attempt admission（T1）
priority=P0 depends_on=R1-00
Goal: 新增 v29/runtime/harness_attempts.py：用现有 harness_event_append(prepared)+harness_attempt_fold 实现唯一准入；decision 闭集 fresh/replay/pending/unknown/conflict/stale/refused/integrity_error；只有 fresh 允许后续执行；caller 提供的 harness_attempt_id 必须等于 uuid5 派生值；pre_boundary_not_sent 在 admission 前返回。
Write scope: v29/runtime/harness_attempts.py（新）；v29/tests/test_harness_attempts.py（新）；v29/tests/test_harness_attempts_live.py（新）；v29/runtime/harness_composition.py 仅限 prepared record 复用的最小提取。
Forbidden: v29/runtime/harness_gateway.py、v29/runtime/gateway.py、v29/cordis/**、v29/exec/**、v29/wasm/**、v29/README.md、docs/reviews/**；不改 SQL、不新增 migration。
Acceptance: uv run --frozen python v29/tests/test_harness_attempts.py；uv run --frozen python v29/tests/test_harness_attempts_live.py。
Evidence: 首次 fresh 的 event seq=1；顺序重复 replay/pending 且零 G5；2/8 进程并发恰好一个 fresh；不同 request_digest=conflict；旧 token=stale；prepared-only=pending；dispatched-only=unknown；terminal=replay；effect_terminal=refused 且 prepared 回滚；每条命令退出码与计数。
Done: 同一 (effect_id,attempt,fence,request_kind,target identity) 只有一个 fresh；所有非 fresh 在 G5 前结束；live event/stream 行数与 rollback 残留可复核。
STOP: 需要改 SQL/新增 migration 才能识别 effect terminal（S03）；并发出现两个 fresh（S07）；caller 可绕过派生 attempt id（S07）。
```

### 5.3 R1-02 — Gateway + 最小真实 composition + T1/T2

**Title：** `R1-02 默认 Gateway fail closed + 最小 composition + 单事务 T2`
**Priority：** P0
**Depends on：** R1-01
**Write scope：**
- `v29/runtime/harness_gateway.py`
- `v29/runtime/harness_dispatch.py`（新）
- `v29/runtime/gateway.py`（仅 `ExecutionResult` 追加 `settlement`/`replayed`）
- `v29/runtime/worker.py`（仅 `settlement_envelope` withheld guard）
- `v29/tests/test_harness_gateway.py`
- `v29/tests/test_harness_idempotency.py`
- `v29/tests/test_harness_composition.py`
- `v29/tests/test_harness_negative.py`
- `v29/tests/test_harness_dispatch.py`（新，unit）
- `v29/tests/test_harness_dispatch_repro.py`（增加 `--expect=fixed` 模式）
**禁止修改：** `v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`v29/runtime/settlement_projection.py`、`v29/runtime/sql_session_port.py`、`v29/runtime/cordis_sql_driver.py`、`v29/README.md`、`docs/reviews/**`。

**实现要点：**
- `HarnessGatewayConfig` 新增 `admission`、`execution`；`attempt_recorder` 在可执行路径必填。
- `send` 顺序：gate → claim → pre-boundary → request/digests → `admission.admit(record, recorder.prepared_request(record))` → decision switch → fresh 才 `execution.execute(...)`。
- `admission is None` / `execution is None` → `send_uncertain` + `admission_unavailable`/`dispatch_unavailable` + `settlement="withheld"`，零 invoker。
- 移除默认 slot hook 的“执行前查重”职责：slot hooks 保留为测试遗留，admission 优先；不得用 slot hook 替代 admission。
- `ExecutionResult` 追加 `settlement`/`replayed`（末尾，默认 `eligible`/`False`）；`settlement_envelope` 拒绝 withheld。
- `G5DispatchTransaction` 严格按 D4 的 10 步；`execute_calls` 计数器在 `cursor.execute(G5_EXECUTE_SQL)` 之前递增。
- **T2 拥有事件写入**：当 `execution` 是 `G5DispatchTransaction` 时，`HarnessGateway._record_attempt` 不得再 post-hoc 调用 recorder 追加事件（否则会与 T2 的 dispatched/terminal 重复）。recorder 只作为 builder 使用；post-execution 事件序列必须是 `include_prepared=False`、`start_entity_seq=1`。
- `HarnessDispatchAuthority`/`compose_harness_dispatch` 提供非测试入口；不接 `RuntimeWorker.drive`。`compose_harness_dispatch` 必须接收已配置的 `HarnessAttemptRecorder`（含 contract/descriptor/budget/state_revision 等 prepared 字段），不得发明默认值。
- 把现有 `send` 的 response→`ExecutionResult` 映射提取为纯函数，T2 与 `SingleShotExecution` 共用，避免两套 decoder。

**测试改动：**
- `make_gateway` 注入 `FakeAdmission`（默认 fresh）+ `SingleShotExecution`；既有 1028 用例保持语义。
- `test_harness_negative.test_duplicate_dispatch_observation` 改为：第二次 `send` 返回 withheld、`invoker.calls == 1`；删除 `NOT_IMPLEMENTED` 条目，新增 fresh/replay/pending/conflict/stale 用例。
- `test_harness_idempotency` 的 legacy re-invoke 用例改为 admission-gated；slot hook 用例保留为“deprecated hook 不再单独授权执行”的负向用例。
- 新增 `test_harness_dispatch.py`：decision switch、withheld、无 admission、T2 失败映射、commit 次数、无第二连接。

**验收命令：**
```
uv run --frozen python v29/tests/test_harness_protocol.py
uv run --frozen python v29/tests/test_harness_gateway.py
uv run --frozen python v29/tests/test_harness_composition.py
uv run --frozen python v29/tests/test_harness_idempotency.py
uv run --frozen python v29/tests/test_harness_negative.py
uv run --frozen python v29/tests/test_harness_dispatch.py
```

**Done：**
- 默认无 admission 零执行；fresh 路径一次 commit；非 fresh 全部 withheld。
- 既有 case 数不减少（允许增加）；`negative` 不再打印 gateway duplicate NOT_IMPLEMENTED。
- `settlement_envelope` withheld 有单测；`RuntimeWorker` 不接线。

**Stop：**
- 需要改 worker/driver 生产接线才能通过 → S09。
- 需要 port/observer/第二连接 → S04/S06。
- T2 无法保持单事务 → S04。

```text
[v29-g5h-r1 / R1-02] 默认 Gateway fail closed + 最小 composition + 单事务 T2
priority=P0 depends_on=R1-01
Goal: 让 HarnessGateway.send 默认安全：无 admission/execution 时零执行并返回 withheld；fresh 才进入 G5DispatchTransaction；T2 在一个 writer 连接、一个事务、一次 commit 内完成 dispatched→execute_step→receipt/response 校验→可选 episode CAS→advance_v2 settlement→terminal event→stream projection；非 fresh 一律 settlement=withheld；新增 compose_harness_dispatch 非测试入口，但不接 RuntimeWorker。
Write scope: v29/runtime/harness_gateway.py；v29/runtime/harness_dispatch.py（新）；v29/runtime/gateway.py（ExecutionResult 追加 settlement/replayed）；v29/runtime/worker.py（仅 settlement_envelope guard）；v29/tests/test_harness_gateway.py、test_harness_idempotency.py、test_harness_composition.py、test_harness_negative.py、test_harness_dispatch.py（新）。
Forbidden: v29/cordis/**、v29/exec/**、v29/wasm/**、v29/runtime/settlement_projection.py、v29/runtime/sql_session_port.py、v29/runtime/cordis_sql_driver.py、v29/README.md、docs/reviews/**；不改 SQL、不新增 migration、不接生产 worker。
Acceptance: uv run --frozen python v29/tests/test_harness_protocol.py；test_harness_gateway.py；test_harness_composition.py；test_harness_idempotency.py；test_harness_negative.py；test_harness_dispatch.py。
Evidence: 无 admission 时 invoker.calls=0 且 withheld；fresh 路径 commit 恰好 1；duplicate 第二次 invoker.calls 不增；negative 不再输出 gateway duplicate NOT_IMPLEMENTED；既有 case 数前后对比；T2 阶段注入失败的 rollback 计数。
Done: 默认路径 fail closed；同一 attempt 顺序重复零二次执行；fresh T2 单事务一次 commit；非 fresh 全部 withheld；既有 gate 无回退。
STOP: 需要改生产 worker/driver 接线（S09）；需要第二连接/port/observer（S04/S06）；T2 不能单事务（S04）；slot hook 仍能单独授权执行（S07）。
```

### 5.4 R1-03 — 真实 PG/G5 并发与崩溃 gate

**Title：** `R1-03 真实 PG/G5 dispatch live gate`
**Priority：** P0
**Depends on：** R1-02
**Write scope：**
- `v29/tests/test_harness_dispatch_live.py`（新）
- 允许在 `v29/tests/fixtures/**` 复用现有 C17/Rust/MoonBit fixture，不新增二进制；若必须新增 fixture，停止并拆分新 todo（S12），不得把新二进制塞进 R1-03。
**禁止修改：** `v29/runtime/**`、`v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`v29/README.md`、`docs/reviews/**`；不改 SQL、不新增 migration。

**实现要点：**
- 用 `ScratchCluster` + `ensure_g5_executor_package()` + `_stage_g5_executor_extension()` + `_apply_registered_steps()`；登录 `v29_runtime`。
- 用真实的 `HarnessGateway` + `SqlAttemptAdmission` + `G5DispatchTransaction`；不 mock G5。
- 用 `G5Invoker.execute_calls` 计数；每个 attempt 断言恰好 1；与 `pgagent_wasm.step_receipts`、`step_execution_id` 交叉核对。
- 并发用 `multiprocessing` + barrier；每个进程独立 `ScratchCluster.connect()`；断言恰好一个 fresh、其余 replay/pending。
- ACK loss：T2 commit 后、返回前抛异常；重试必须 replay，execute 计数不增。
- crash：T1 在父进程完成并 commit；T2 在子进程执行，commit 前 `os._exit`；父进程断言 receipt=0、terminal=0、prepared=1；重试 pending、零二次执行；租约过期/re-claim 后新 attempt 执行一次。
- C17 全故障：invalid_response、trap、denied、timeout、unknown；每个 lane 断言至多一次 execute、终止事实正确、无第二次结算。若某个 lane 的现有 fixture 不存在，记录缺口并按 S10/S12 处理，不得用 fake 顶替。
- Rust/MoonBit：正常 + 重复 dispatch；MoonBit 若 H5b NO-GO，记录 BLOCKED，不用 fake。

**必须产出的证据：**
- 每个 live case 的 `execute_calls`、`step_receipts`、event seq 1/2/3、stream 行数、settlement disposition。
- 并发时间线（barrier 序号、锁等待、最终 winner）。
- crash 子进程退出码、父进程重试决策、re-claim 后的新 attempt id。
- C17/Rust/MoonBit 的 component digest 与 lane 结果。

**验收命令：**
```
uv run --frozen python v29/tests/test_harness_dispatch_live.py
```
（脚本默认跑完整矩阵；调试用的单 case 选择器只能作为可选参数，不得改变默认全跑。）

**Done：**
- R1-01..R1-18 的 live 行全部 PASS。
- 每个 admitted attempt 的 `execute_step` 实际调用数恰好 1；不存在“receipt 1 行但 execute 2 次”的漏检。
- 所有失败路径都有 rollback 证据；没有第二次结算/事件/投影。

**Stop：**
- 任一 live case 出现 execute >1 → S07，立即停止，不得放宽断言。
- 真实 G5 环境不可用 → S10，标记 BLOCKED，不用 fake 顶替。
- MoonBit 未准入 → 记录 BLOCKED，不伪造 normal+duplicate。

```text
[v29-g5h-r1 / R1-03] 真实 PG/G5 dispatch live gate
priority=P0 depends_on=R1-02
Goal: 新增 v29/tests/test_harness_dispatch_live.py：真实 scratch PostgreSQL + 真实 pgagent_wasm.execute_step，覆盖 fresh、顺序重复、2/8 进程并发、不同 request_digest、旧 token、prepared-only、dispatched-only、terminal replay、ACK loss、commit 前 crash、episode CAS 冲突、stream sealed、C17 全故障 lane、Rust/MoonBit 正常+重复；每个 admitted attempt 的实际 execute_step 调用数必须恰好 1。
Write scope: v29/tests/test_harness_dispatch_live.py（新）；复用 v29/tests/fixtures/** 现有 C17/Rust/MoonBit fixture，不新增二进制。
Forbidden: v29/runtime/**、v29/cordis/**、v29/exec/**、v29/wasm/**、v29/README.md、docs/reviews/**；不改 SQL、不新增 migration。
Acceptance: uv run --frozen python v29/tests/test_harness_dispatch_live.py。
Evidence: 每个 case 的 execute_calls、step_receipts、step_execution_id、event seq 1/2/3、stream 行数、settlement disposition；并发 barrier 时间线与 winner；crash 子进程退出码、父进程重试决策、re-claim 后新 attempt id；C17/Rust/MoonBit digest 与结果。
Done: R1-01..R1-18 所有 live 行 PASS；execute 计数每 attempt 恰好 1；失败路径 rollback 无 receipt/settlement/terminal/stream 残留。
STOP: 任一 live case execute>1（S07）；真实 G5 不可用（S10）；MoonBit 未准入则记录 BLOCKED，不得 fake。
```

### 5.5 R1-04 — 独立 Review + 文档回写 + 单里程碑提交

**Title：** `R1-04 独立 review、证据回写与单里程碑提交`
**Priority：** P1
**Depends on：** R1-03
**Write scope：**
- `docs/reviews/v29-g5h-r1-review.md`（新，独立 review 报告）
- `docs/reviews/v29-g5h-r1-closeout.md`（新）
- `docs/reviews/v29-g5h-conformance-matrix.md`（追加 R1 行）
- `docs/reviews/v29-g5h-deviation-ledger.md`（追加 R1 行；不关闭 D-G5H-06/14）
- `docs/reviews/v29-g5h-final-acceptance.md`（追加 R1 状态）
- `v29/README.md`（修正 probe 21→22；补 migration 21/R1 段）
- 允许 review 发现的必要小修，但必须在 R1-02/R1-03 的 write scope 内；否则拆新 todo。
**禁止修改：** `v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`docs/designs/**`、`v26/**`、`v29/.scratch/**` 既有 evidence；不 `git add -A`/`git add .`。

**Review 独立性：** 由未参与 R1-00..R1-03 实现的独立 review agent（design 或 pair role，或未参与实现的模型）执行；实现者不得自审，也不得用“计划作者已检查”替代独立 review。

**Review 检查单：**
1. 默认 gateway 无 admission 零执行；slot hook 不能单独授权。
2. T1 只有 `committed` 是 fresh；`replay/pending/unknown/conflict/stale/refused/integrity_error` 全部在 G5 前结束。
3. T2 单连接/单事务/一次 commit；无 port/observer/第二连接/自动重试。
4. `execute_step` 实际调用计数每 attempt 1；不是只看 receipt。
5. replay 只读 `effects.outcome`，`output_digest` 绑定；无合成响应。
6. 未改冻结 SQL/未新增 migration/未接 worker/未做 observe/inverse/H4/G8-S。
7. 测试矩阵 18 行全部有证据；C17 全故障、Rust/MoonBit 正常+重复。
8. 文档没有把 H1–H4 退出表标 PASS，没有关闭 D-G5H-06/D-G5H-14，没有声称 production activation。

**验收命令：**
```
uv run --frozen python -m v29.migrations accept --profile g5h
uv run --frozen python v29/tests/test_harness_dispatch_repro.py --expect=fixed
uv run --frozen python v29/tests/test_harness_protocol.py
uv run --frozen python v29/tests/test_harness_gateway.py
uv run --frozen python v29/tests/test_harness_composition.py
uv run --frozen python v29/tests/test_harness_idempotency.py
uv run --frozen python v29/tests/test_harness_negative.py
uv run --frozen python v29/tests/test_harness_inverse.py
uv run --frozen python v29/tests/test_harness_teardown.py
uv run --frozen python v29/tests/test_harness_process.py
uv run --frozen python v29/tests/test_harness_binding_unit.py
uv run --frozen python v29/tests/test_harness_attempts.py
uv run --frozen python v29/tests/test_harness_attempts_live.py
uv run --frozen python v29/tests/test_harness_dispatch.py
uv run --frozen python v29/tests/test_harness_dispatch_live.py
```

以上 15 条是 R1 核心门禁；R1-04 还必须按 `v29/README.md` 的 harness 段跑完整 stage 回归，至少包括 `test_harness_binding.py`（17 live）、`test_harness_registry.py`（250）、`test_harness_lifecycle.py`（136 live）、`test_harness_crash.py`（115）、`test_harness_attempt.py`、`test_harness_debt_unit.py`、`test_harness_listener.py`/`test_harness_listener_live.py`/`test_harness_listener_coordinator.py`、`test_harness_process.py`/`test_harness_process_live.py`/`test_harness_process_session.py`/`test_harness_process_v25.py`/`test_harness_process_v25_live.py`。任一失败即 STOP；不得只跑核心 15 条就提交。

**提交：**
```
git status
git add <按路径逐项>
git status
git commit -m "v29: add durable S1 dispatch admission and one-transaction settlement"
git push origin main
```
- 不 `--force`、不 `--no-verify`；push 前确认工作区只含本里程碑路径。

**Done：**
- 独立 review 报告 `docs/reviews/v29-g5h-r1-review.md` PASS（或 findings 全部修复并有复核记录）。
- 15 条命令全部退出码 0；完整 stage 回归全部退出码 0；case 数不低于基线。
- 文档回写完成；commit 按路径逐项；push 成功或明确记录未 push 的原因。

**Stop：**
- review 发现 execute >1 或冻结 SQL 变更 → S07/S02。
- 文档需要把 H1–H4 标 PASS 才能“通过” → 拒绝，保持 PENDING。
- 工作区混入无关改动 → 停止，逐路径清理，不 `git add -A`。

```text
[v29-g5h-r1 / R1-04] 独立 review、证据回写与单里程碑提交
priority=P1 depends_on=R1-03
Goal: 对 R1-00..R1-03 做独立 correctness/completeness review；确认默认 gateway fail closed、只有 fresh 执行、T2 单事务一次 commit、execute_step 每 attempt 恰好 1、replay 只读 effects.outcome、未改冻结 SQL/未新增 migration/未接 worker/未扩 observe/inverse/H4/G8-S；回写 HM/HL/README/final acceptance/R1 closeout；按路径逐项提交并推送。
Write scope: docs/reviews/v29-g5h-r1-review.md（新）；docs/reviews/v29-g5h-r1-closeout.md（新）；docs/reviews/v29-g5h-conformance-matrix.md；docs/reviews/v29-g5h-deviation-ledger.md；docs/reviews/v29-g5h-final-acceptance.md；v29/README.md；review 发现的必要小修仅限 R1-02/R1-03 write scope。
Forbidden: v29/cordis/**、v29/exec/**、v29/wasm/**、docs/designs/**、v26/**、v29/.scratch/** 既有 evidence；git add -A / git add .；force push；--no-verify。
Acceptance: uv run --frozen python -m v29.migrations accept --profile g5h；protocol/gateway/composition/idempotency/negative/inverse/teardown/process/binding_unit/attempts/attempts_live/dispatch/dispatch_live/dispatch_repro --expect=fixed 全部脚本退出码 0；另跑 v29/README.md 的完整 harness stage 回归（binding/registry/lifecycle/crash/attempt/debt/listener/process）。
Evidence: review 报告路径与结论；15 条命令的退出码与 case 数；HM R1 行、HL R1 行；README probe 22 与 migration 21 段；final acceptance R1 段；closeout 的 GO/NO-GO、residual risks、未完成项；git status 暂存前后；commit hash。
Done: review PASS；所有 gate 无回退；文档明确 D-G5H-06/14 仍 open、H1-H4 仍 PENDING、无 production activation；单里程碑 commit 按路径逐项；push 成功或记录原因。
STOP: execute>1（S07）；冻结 SQL/migration 变更（S02）；文档被迫声称 H1-H4 PASS 或 production activation（S12）；工作区混入无关改动。
```

---

## 6. R1-01 – R1-18 测试矩阵

> 说明：仓库此前没有 R1 矩阵文本（全仓 grep `R1-01`/`R1-18` 无命中）；下表把 Oracle 裁决的 R1 编号固定为唯一版本。**Todo ID 与矩阵 ID 是两套编号**：todo 是 `R1-00`..`R1-04`，矩阵是 `R1-01`..`R1-18`；例如 `R1-02` 在 todo 里指 Gateway/T2，在矩阵里指顺序重复用例，执行时以表格上下文为准。`Live PG` = 真实 scratch PostgreSQL；`Live G5` = 真实 `pgagent_wasm.execute_step`；`Unit` = 纯映射/分类。所有 live 行都必须统计实际 `execute_step` 调用次数。

| ID | 层 | 场景 | 期望 | Lane | 证据 |
|---|---|---|---|---|---|
| R1-01 | Attempt admission | 首次 prepared | `fresh`；event seq=1；无执行 | Live PG | admission 返回值、events 行、execute_calls=0 |
| R1-02 | Attempt admission | 顺序重复同一 identity/digest | 第二次 `replay`/`pending`；零执行；withheld | Live PG | 两次 decision、execute_calls=0、settlement 行=0 |
| R1-03 | Attempt admission | 2/8 进程并发同一 claim | 恰好一个 `fresh`；其余 `replay`/`pending`/`unknown`（取决于 winner 进度）；execute=1 | Live PG + G5 | barrier 时间线、winner、execute_calls 总和=1、receipt=1 |
| R1-04 | Attempt admission | 同一 effect/attempt/fence 不同 `harness_attempt_id` 或 `request_digest` | `refused(attempt_conflict)`/`conflict`；零执行 | Live PG | decision、prepared 行=1、execute_calls=0 |
| R1-05 | Attempt admission | effect 被 re-claim 后旧 token | `stale`；零执行 | Live PG | 旧/新 attempt/fence、decision、execute_calls=0 |
| R1-06 | Attempt admission | 缺 frozen target 字段 / 非 dispatch kind / 非 s1_wasm | `refused`；零执行 | Unit | 每种 reason 的映射表 |
| R1-07 | Attempt admission | fold 损坏/跨 identity | `integrity_error` 或 `refused`；零执行 | Unit + Live PG | 合成 fold 分类表；live 错 binding_digest 的 refused |
| R1-08 | Execution admission | prepared-only / dispatched-only | `pending` / `unknown`；零执行；withheld | Live PG | fold 状态、decision、settlement 行=0 |
| R1-09 | Command replay | terminal succeeded 重复 | 读 `effects.outcome`，`output_digest` 绑定；精确值；零执行/零结算 | Live G5 | effect outcome、terminal output_digest、replayed=True |
| R1-10 | Command replay | terminal failed/not_sent 重复 | `responded_error`/`known_not_sent`；错误码/状态来自已提交事实；零执行 | Live G5 | terminal reason_code、effect status/outcome、decision |
| R1-11 | Command replay | reader 无 `effects` SELECT 权限 | `replay_unavailable`；不合成；零执行 | Live PG | 角色权限探测、decision、execute_calls=0 |
| R1-12 | Event replay | 同 kind 同 payload 重复 append | `replay`；无第二 event/stream 行 | Live PG | event count、stream count、disposition |
| R1-13 | Event replay | 同 slot 不同 payload | `event_conflict`；无写入 | Live PG | disposition、event count 前后 |
| R1-14 | Settlement | T2 成功：dispatched+execute+receipt+advance+terminal+CAS+stream | 一次 commit；1 receipt、1 settlement、事件 seq 1/2/3、stream 行符合契约 | Live G5 | commit 次数、各表 row count、event/stream 行 |
| R1-15 | Settlement | T2 各阶段注入失败（dispatched 后/execute 后/CAS 冲突/advance 后） | rollback；receipt/settlement/terminal/stream 无残留；prepared 保留；零二次执行 | Live G5 | 阶段故障注入、row count、execute_calls=1 |
| R1-16 | ACK loss | T2 commit 成功后调用方异常，重试 | 重试 replay 已提交结果；execute_calls 仍=1 | Live G5 | commit 成功证据、重试 decision、execute_calls |
| R1-17 | Crash/rollback | 子进程 execute 后、commit 前 `os._exit` | receipt=0、settlement=0、terminal=0、prepared=1；重试 pending 零执行；re-claim 后新 attempt 执行一次 | Live G5 | 子进程退出码、父进程计数、re-claim 新 id |
| R1-18 | 跨 lane | C17 全故障（invalid_response/trap/denied/timeout/unknown）+ Rust/MoonBit 正常+重复 | C17 每 lane 至多一次 execute；Rust/MoonBit 正常与重复各一次；MoonBit 未准入则 BLOCKED | Live G5 | 每 lane digest、execute_calls、terminal 事实、MoonBit 状态 |

**C17 代表 lane：** R1-18 必须把 C17 作为完整故障矩阵代表；Rust/MoonBit 只做正常+重复，不要求全故障。C17 guest/admission fixture 复用 `v29/tests/test_g5_executor_registry.py` / `test_g5_executor_budget.py` 已有资产，不新增二进制。

---

## 7. 文件级改动清单

### 7.1 Runtime（新/改）

| 路径 | 类型 | 用途 |
|---|---|---|
| `v29/runtime/harness_attempts.py` | 新 | T1 decision 闭集、identity/record、`SqlAttemptAdmission`、fold 分类、committed outcome 读取 |
| `v29/runtime/harness_dispatch.py` | 新 | `G5DispatchTransaction`（T2）、`HarnessDispatchAuthority`、`compose_harness_dispatch` |
| `v29/runtime/harness_gateway.py` | 改 | 默认 fail closed、admission/execution port、decision switch、slot hooks 降级、execute 计数 |
| `v29/runtime/gateway.py` | 改 | `ExecutionResult` 追加 `settlement`/`replayed` |
| `v29/runtime/worker.py` | 改 | `settlement_envelope` 拒绝 withheld（仅 guard） |
| `v29/runtime/harness_composition.py` | 改（最小，R1-01） | 提取 pre-execution record builder；不改变 payload 语义 |

### 7.2 Tests（新/改）

| 路径 | 类型 | 用途 |
|---|---|---|
| `v29/tests/test_harness_dispatch_repro.py` | 新 | R1-00 缺陷复现 + 9 项审计 |
| `v29/tests/test_harness_attempts.py` | 新 | T1 纯映射/分类单测 |
| `v29/tests/test_harness_attempts_live.py` | 新 | T1 真实 PG 准入/并发/fold |
| `v29/tests/test_harness_dispatch.py` | 新 | Gateway decision switch/T2 单测 |
| `v29/tests/test_harness_dispatch_live.py` | 新 | R1-01..R1-18 live gate |
| `v29/tests/test_harness_gateway.py` | 改 | 注入 FakeAdmission/SingleShotExecution；保持 1028 语义 |
| `v29/tests/test_harness_idempotency.py` | 改 | legacy re-invoke 改为 admission-gated；slot hook 负向 |
| `v29/tests/test_harness_composition.py` | 改 | 适配 admission/execution 构造 |
| `v29/tests/test_harness_negative.py` | 改 | 删除 duplicate NOT_IMPLEMENTED；新增 decision 负向 |

### 7.3 Docs（R1-04 写）

| 路径 | 类型 | 用途 |
|---|---|---|
| `docs/reviews/v29-g5h-r1-00-transaction-audit.md` | 新 | R1-00 审计与 BLOCKED/GO |
| `docs/reviews/v29-g5h-r1-review.md` | 新 | 独立 review 报告与 findings 关闭记录 |
| `docs/reviews/v29-g5h-r1-closeout.md` | 新 | R1 证据、GO/NO-GO、residual risk |
| `docs/reviews/v29-g5h-conformance-matrix.md` | 改 | 追加 R1-01..R1-18 machine status |
| `docs/reviews/v29-g5h-deviation-ledger.md` | 改 | 追加 R1 行；D-G5H-06/14 保持 open |
| `docs/reviews/v29-g5h-final-acceptance.md` | 改 | 追加 R1 状态，不覆盖旧结论 |
| `v29/README.md` | 改 | probe 21→22；migration 21/R1 段与命令 |

### 7.4 只读审计文件（不得修改）

- `v29/cordis/schema_v1.sql`、`schema_v2.sql`、`schema_v2_adaptations.sql`、`schema_v3_projection.sql`、`schema_v3_streams.sql`、`schema_v4_harness.sql`、`schema_v5_episode.sql`、`schema_v6_debt.sql`、`schema_v7_binding.sql`
- `v29/cordis/migrations.py`
- `v29/exec/native/**`、`v29/exec/native.py`
- `v29/wasm/**`
- `v26/**`
- `docs/designs/**`
- `v29/runtime/settlement_projection.py`、`v29/runtime/sql_session_port.py`、`v29/runtime/cordis_sql_driver.py`（R1 不修改；作为约束证据阅读）

---

## 8. 证据与文档回写

### 8.1 证据格式

每个 gate 的 evidence 至少包含：

- 命令原文、工作目录、退出码；
- 连接 login / 数据库名 / 迁移 profile；
- 计数：`execute_calls`、`step_receipts`、`events`（按 entity_id/event_kind）、`run_stream_entries`、`effects` 状态；
- 决策：`fresh/replay/pending/unknown/conflict/stale/refused/integrity_error`；
- 失败时：SQLSTATE、事务状态、是否 rollback、连接是否丢弃；
- 文件路径：`docs/reviews/v29-g5h-r1-00-transaction-audit.md`、`docs/reviews/v29-g5h-r1-closeout.md`、`v29/.scratch/r1-00/**`（ignored）。

禁止写入：API key、Authorization、prompt/content/reasoning、DSN、数据库密码。

### 8.2 HM（conformance matrix）

- 追加 `## R1` 段，18 行，每行：ID、场景、Lane、命令、退出码、machine status（PASS/FAIL/BLOCKED）、证据路径。
- **不**把 H1–H4 退出表（`docs/reviews/v29-g5h-conformance-matrix.md:616-677`）改成 PASS；R1 不关闭这些阶段。
- 修正 `:878` 的 H2b 旧状态，使其与 `:884-894` 一致；修正 `:622` 的 `g5h 1–5,7–18` 为 `1–5,7–21`。

### 8.3 HL（deviation ledger）

- 追加 R1 行：`R1-00` 可行性、`R1-01` T1、`R1-02` T2、`R1-03` live、`R1-04` review。
- 保持 `D-G5H-06` open（§13.4 路径授权未决）。
- 保持 `D-G5H-14` documented；R1 的 replay 规则是它的实现约束，不是关闭它。
- 记录残留：prepared-only pending 的 liveness 依赖 lease 到期/re-claim；R1 不做自动 recovery。

### 8.4 README

- 把 `v29/README.md:772,859,904,965,1029` 的 probe 21 改成 22。
- 新增 migration 21 / H2b / R1 段，列出 R1 命令与结果。
- 不删除既有 H0–H4 记录；只追加/修正事实。

### 8.5 final acceptance

- 追加 R1 段：R1-01..R1-18 结果、执行计数、未完成项（observe/inverse/H4 异常/G8-S/production）。
- 不覆盖 2026-12-27 的 G5H 结论；明确“R1 是 G5H 后续里程碑，不是 production activation”。

### 8.6 R1 closeout

`docs/reviews/v29-g5h-r1-closeout.md` 必含：

1. 范围与非目标；
2. T1/T2 设计摘要；
3. 18 行矩阵与命令/退出码；
4. 关键计数（execute、receipt、event、stream、settlement）；
5. ACK loss/并发/crash 的时间线；
6. 残差与风险（pending liveness、全局 advisory lock 吞吐、MoonBit 状态、无 worker 接线）；
7. GO/NO-GO；
8. 未做事项清单（observe、inverse/teardown、H4 异常、§14、production、migration）。

---

## 9. 风险、STOP 条件、回滚/失败处理

### 9.1 风险

| 风险 | 影响 | 缓解/检测 |
|---|---|---|
| `execute_step` 在调用方事务内有隐式 commit/自治事务 | T2 无法原子 | R1-00 A4/A5；失败即 BLOCKED |
| `advance_v2` 与 `harness_event_append` 的全局 advisory lock 冲突/死锁 | T2 卡住 | R1-00 A8；并发 live |
| `harness_event_append` 的 stream projection 在 terminal 时失败 | 整个 T2 回滚 | R1-15；stream sealed 用例 |
| `effects.outcome` 的 `output_digest` 域不匹配 | replay 不可用 | R1-09/R1-11；不合成，返回 unavailable |
| prepared-only pending 永久占位 | liveness | lease 到期/re-claim 产生新 attempt；R1-17 覆盖 |
| 全局锁 (24,1) 被长 execute 持有 | 吞吐下降 | 记录 lock hold；R1 不改 SQL；closeout 披露 |
| 并发测试不稳定 | 假阴性/假阳性 | barrier + 独立进程 + 有界超时；禁止 sleep 同步 |
| 既有 1028/620 测试大量改构造 | 回退风险 | 只改 `make_gateway` helper；case 数不减少 |
| MoonBit H5b 未准入 | R1-18 不完整 | 记录 BLOCKED，不用 fake |
| 无生产 composition | “默认安全”只在库/测试 | closeout 明确；worker 接线留给后续 |

### 9.2 STOP 条件（S01–S12）

| ID | 条件 | 动作 |
|---|---|---|
| S01 | R1-00 证明现有 authority 无法支撑 T1/T2 | BLOCKED；写审计；不实现 |
| S02 | 需要新增 migration 或修改冻结 SQL（schema_v1..v7、migrations.py） | 停止；单独裁决；R1 不继续 |
| S03 | `harness_event_append(prepared)` 无法以 `v29_runtime` 写入，或缺 frozen target 字段 | BLOCKED |
| S04 | `execute_step`/`advance_v2`/CAS 不能在同一连接同一事务内组合（隐式 commit、第二连接、autocommit） | BLOCKED |
| S05 | advisory lock 嵌套死锁，或 stream projection 无法随 T2 回滚 | BLOCKED |
| S06 | 唯一可行方案是改 `advance` claim-first 或 D-G5H-14 语义 | 停止；不实现 |
| S07 | 任一 live 场景同一 attempt 的 `execute_step` > 1，或并发出现两个 `fresh` | 立即停止；保留证据；不得放宽断言 |
| S08 | replay 必须合成 terminal payload 中不存在的响应 | 停止；改为 `replay_unavailable` |
| S09 | 需要改 `RuntimeWorker`/driver 生产接线或打开 production activation 才能通过 | 停止；拆后续 milestone |
| S10 | 真实 G5/PG 环境不可用，无法跑必需 live 行 | BLOCKED；不用 fake 顶替 |
| S11 | 证据计数不一致（execute 与 receipt 对不上）或缺少命令/退出码 | 停止；补证据后重跑 |
| S12 | scope creep：observe/inverse/teardown/H4/G8-S/retention/无关文件 | 停止；拆分或回退 |

### 9.3 回滚/失败处理

- **R1-00 FAIL：** 不写实现；保留 `test_harness_dispatch_repro.py` 作为缺陷证据；写 audit + BLOCKED；等待 migration/authority 裁决。
- **R1-01/02 FAIL：** 回退本次未提交改动到 HEAD（`git restore` 仅限本 todo 写入的文件；不碰用户改动）；保留失败用例与日志；不得用放宽断言“修复”。
- **R1-03 FAIL（execute >1）：** 立即停止；保留数据库/进程证据；回退 R1-02 的 gateway 改动或修复后全量重跑；不得只跑失败 case。
- **R1-04 review FAIL：** 修复 findings；重跑 15 条命令；不得跳过 review 直接提交。
- **已提交后发现回退：** 用 `git revert <commit>` 追加反向提交；不 `reset --hard`、不 force-push。
- **commit 结果不确定：** 先 `git status`/`git log` 确认是否已提交；不重复 commit；不 amend 已推送历史。
- **push 被拒：** `git fetch origin`，必要时 `git pull --rebase origin main`；不 force。

---

## 10. 假设与待确认项

以下按现有证据自主裁决，写成假设；实现者不需要再向用户提问。

1. **`execute_step` 是事务性的。** 假设它在调用方事务内写入的 receipt/execution record 可随 rollback 消失；R1-00 A4/A5 验证。若不成立 → S04/BLOCKED。
2. **`v29_runtime` 权限足够。** 假设对 `v29_cordis.effects/events` 有 SELECT，对 `harness_event_append`/`harness_attempt_fold`/`advance_v2`/`harness_episode_snapshot_cas`/`execute_step` 有 EXECUTE；R1-00 A1/A7/A9 验证。
3. **prepared payload 可表达 frozen target identity。** 假设 `HarnessAttemptRecorder` 的 prepared 字段（profile/build/logical_artifact/abi/contract/descriptor/budget/state_revision）足以覆盖 R1 的 target；若缺字段 → S03。
4. **`effects.outcome` 的 output digest 可绑定。** 假设 succeeded tool_call 的 `effects.outcome.output` 是 base64 原始输出，`hp.output_digest` 可复算并与 terminal `output_digest` 相等；R1-09 验证。若不成立 → R1-11 的 `replay_unavailable` 是合法结果，不合成。
5. **C17/Rust/MoonBit fixture 可复用。** 假设现有 G5 executor registry/budget gate 的 C17 资产与 Rust/MoonBit 组件可用于 R1-03；MoonBit 若 H5b NO-GO，记录 BLOCKED。
6. **无生产 composition 是已知限制。** R1 只交付库/测试级默认安全与最小入口；不声称生产已启用。
7. **`settlement="withheld"` 是新增合同。** 假设在 `ExecutionResult` 末尾追加字段不破坏现有位置参数；若有调用方按位置传 `wall_ms` 之后的参数，R1-02 需逐一修正并重跑。
8. **R1-04 的 push 按 AGENTS.md 默认执行。** 若用户当次明确不 push，则停在 commit，并在 closeout 记录。

**待确认项（不阻塞，默认已选）：**

- MoonBit 组件当前是否已通过 H5b 准入：默认“未确认则 BLOCKED”，不用 fake。
- C17 全故障 lane 的具体 guest 列表：默认复用 `test_g5_executor_registry.py` / `test_g5_executor_budget.py` 已有 lane；不新增 guest。
- 是否需要在 R1 内提供 operator-facing recovery CLI：默认不提供；pending 通过 lease 到期/re-claim 恢复，文档披露。

---

## 11. 明确不做什么

1. 不修 `observe` 执行路径（只有 codec；`harness_protocol.py:80-88,812-818`）。
2. 不扩展 listener（`harness_listener.py` / `harness_listener_coordinator.py`）。
3. 不接 inverse/teardown 的真实 Cordis authority；H3 live 仍是 fake event/apply/debt。
4. 不扩 H4 的 timeout/crash/unknown lane；ok lane 之外的 V25 证据不在 R1。
5. 不完成 §14 G8-S 联合接口（`docs/designs/v29-cordis-harness-contract-2026-12-26.md:1141`）。
6. 不做 production activation；不接 `RuntimeWorker`/driver 的生产 harness。
7. 不新增 migration；不改冻结 SQL 的 claim-first/D-G5H-14。
8. 不改 retention；不删除/覆盖既有 evidence。
9. 不做 Rust/MoonBit 的全故障矩阵；只做正常+重复 dispatch。
10. 不修改 `v29/exec/native/**`、`v29/wasm/**`、`v26/**`、`docs/designs/**`。
11. 不把 H1–H4 退出表标 PASS；不关闭 D-G5H-06/D-G5H-14。
12. 不用 fake 顶替 R1-03 的 live G5 行；不用 `sleep` 当并发同步。

---

## 12. 参考（path:line）

**Gateway / composition**
- `v29/runtime/harness_gateway.py:105`（G5_EXECUTE_SQL）、`:125-135`（attempt id 派生）、`:258-297`（config/slot hooks）、`:305-323`（G5Invoker commit 边界）、`:483-504`（invoke）、`:655-751`（claim 提取）、`:753-791`（request 构建）、`:852-960`（attempt record）、`:1056`（send）、`:1081-1095`（slot lookup）、`:1107`（invoker 调用）。
- `v29/runtime/gateway.py:14,61-75`（ExecutionResult 闭集）。
- `v29/runtime/harness_composition.py:190-428`（DispatchAdapter）、`:458-465`（AttemptRecorder 无 DB）、`:668-690`（common payload）、`:792-860`（settled payload）、`:966-1040`（events/prepared_request）。
- `v29/runtime/worker.py:72-105`（settlement_envelope）、`:116,157,202-207`（worker drive/FakeGateway）。
- `v29/runtime/cordis_sql_driver.py:1334`（prepare commit）、`:1458`（settlement transaction）、`:1683`（finish commit）。
- `v29/runtime/settlement_projection.py:76,88-102,109-135,203-214`（observer rollback）。
- `v29/runtime/sql_session_port.py:515-528`；`v29/runtime/sql_port_boundary.py:302-325`（IDLE/autocommit）。

**SQL authority**
- `v29/cordis/schema_v1.sql:507-529`（effects）、`:579`（events 唯一序）、`:607`（requests_effect_unique）、`:794`（v29_runtime SELECT）。
- `v29/cordis/schema_v2.sql:221-440`（advance）、`:278`（advisory lock）、`:404-408`（claim update）、`:411-413`（token 校验）。
- `v29/cordis/schema_v3_projection.sql:14-31`（advance_v2）。
- `v29/cordis/schema_v4_harness.sql:355`（harness_event_append）、`:492`（lock）、`:507-512`（stale）、`:524-577`（slots）、`:583-646`（replay/conflict/terminal）、`:648-661`（seq）、`:671-690`（frozen identity）、`:786-805`（stream projection）、`:847-1038`（fold）。
- `v29/cordis/schema_v5_episode.sql:10,42-48`（episode snapshot/CAS）。
- `v29/cordis/migrations.py:70-109`（18/19/20/21 注册）。

**Tests**
- `v29/tests/test_harness_negative.py:42,409-463`（NOT_IMPLEMENTED）。
- `v29/tests/test_harness_idempotency.py:375-387`（legacy re-invoke）。
- `v29/tests/test_harness_gateway.py:162-225`（fake counters）、`:1425-1640`（G5Invoker fake）。
- `v29/tests/test_harness_binding.py:60-75`、`v29/tests/test_harness_registry.py:1070-1090`、`v29/tests/test_harness_attempt.py:1712-1730`、`v29/tests/test_harness_crash.py:1588-1593`（scratch 模式）。
- `v29/migrations.py:2423-2564`（ScratchCluster）、`:2328-2329`（env scrub）；`v29/environment_policy.py:34-51`。
- `v29/tests/test_g5_executor_budget.py:192-197,859-869`、`test_g5_executor_registry.py:231`、`test_g5_g3_g4_integration.py:105,113`（真实 execute_step）。

**Docs**
- `docs/reviews/v29-g5h-final-acceptance.md:1-56`（尤其 `:29` probe 22、`:34-42` 延期项）。
- `docs/reviews/v29-g5h-deviation-ledger.md:30,66-71`（D-G5H-06）、`:110`（D-G5H-14）。
- `docs/reviews/v29-g5h-conformance-matrix.md:616-677,797`（H1-H4 PENDING）、`:878`（H2b 旧状态）、`:884-894`（D-G5H-22/19 关闭）。
- `docs/designs/v29-cordis-harness-contract-2026-12-26.md:1141,1145`（§14 INCOMPLETE）。
- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`（§13.4）。
- `v29/README.md:772,859,904,965,1029`（probe 21）。
- `docs/plans/v29-cordis-harness-plan-2026-12-26.md:332-386`（H0-H5 里程碑）。
- `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2759-3332`（H0 子 todo / stage exit）。

---

## 附录 A：T1/T2 调用序列（伪代码，不是实现）

```text
send(owner, dispatch):
  gate kind == tool_call / not listener
  claim = extract_claim(dispatch, owner)
  if claim.pre_boundary_not_sent: return known_not_sent
  request = build_request(claim, dispatch)
  record = build_attempt_record(claim, request, config)   # common frozen fields
  prepared = recorder.prepared_request(record, expected_entity_seq=0)
  decision = admission.admit(record, prepared)
  switch decision:
    fresh:
      return execution.execute(claim, request, record, decision)
    replay:
      facts = admission.read_committed_outcome(...)
      if facts is None: return withheld("replay_unavailable")
      return replay_result(facts)                       # settlement withheld
    pending:
      return withheld("attempt_pending")
    unknown:
      return withheld("attempt_unknown")
    conflict:
      return withheld("attempt_conflict")
    stale:
      return withheld("stale_claim")
    refused:
      return map_refused(decision.reason)              # settlement withheld
    integrity_error:
      return withheld("integrity_error")

admission.admit(record, prepared):
  disposition = harness_event_append(prepared)           # no commit
  if disposition == committed:
    read effects.status/attempt/fence/claim_owner        # same tx, row locked by append
    if not claimed or token mismatch: rollback; return refused/stale
    commit; return fresh
  if disposition == replay:
    fold = harness_attempt_fold(attempt_id)              # read-only, same tx
    commit; return classify(fold)                        # replay/pending/unknown/integrity_error
  rollback/commit; return mapped                         # conflict/stale/refused
  on exception: rollback; return refused(admission_error)

G5DispatchTransaction.execute(claim, request, record, admission):
  assert conn autocommit=False and IDLE
  append dispatched (expected_seq=1)
  read effects.status/token; if not claimed: rollback; return refused
  execute_calls += 1
  raw = G5Invoker.invoke(request)                       # commit=False, exactly once
  result = decode(raw)
  if state_writeback: harness_episode_snapshot_cas(...)
  envelope = settlement_envelope(step, result)
  advance_v2(effect_id, envelope)                       # require committed
  append terminal settled/unknown (expected_seq=2)
  commit()                                              # exactly once
  on exception: rollback(); return failure               # no retry, no second conn
```

---

## 附录 B：R1-04 门禁清单（复制到 closeout）

- [ ] `uv run --frozen python -m v29.migrations accept --profile g5h`
- [ ] `uv run --frozen python v29/tests/test_harness_dispatch_repro.py --expect=fixed`
- [ ] `uv run --frozen python v29/tests/test_harness_protocol.py`
- [ ] `uv run --frozen python v29/tests/test_harness_gateway.py`
- [ ] `uv run --frozen python v29/tests/test_harness_composition.py`
- [ ] `uv run --frozen python v29/tests/test_harness_idempotency.py`
- [ ] `uv run --frozen python v29/tests/test_harness_negative.py`
- [ ] `uv run --frozen python v29/tests/test_harness_inverse.py`
- [ ] `uv run --frozen python v29/tests/test_harness_teardown.py`
- [ ] `uv run --frozen python v29/tests/test_harness_process.py`
- [ ] `uv run --frozen python v29/tests/test_harness_binding_unit.py`
- [ ] `uv run --frozen python v29/tests/test_harness_attempts.py`
- [ ] `uv run --frozen python v29/tests/test_harness_attempts_live.py`
- [ ] `uv run --frozen python v29/tests/test_harness_dispatch.py`
- [ ] `uv run --frozen python v29/tests/test_harness_dispatch_live.py`
- [ ] 全 stage harness 回归（binding/registry/lifecycle/crash/attempt/debt/listener/process）全部退出码 0
- [ ] 18 行矩阵全部 PASS/BLOCKED 有明确记录
- [ ] `git status` 暂存前/后；按路径逐项 add；无 `git add -A`
- [ ] commit hash；push 结果或未 push 原因

---

## 附录 C：Oracle amendment — R1-FIX-02 授权范围（2026-12-27）

**背景：** 首轮 R1-04 复核把 R1-18 记为 BLOCKED：C17 denied/timeout/unknown 与 Rust/MoonBit lane component 只存在于 ignored `v29/.scratch/h2a-harness-guests`；normal lane 的原始输出是 Harness-response 包，Host decoder 只能提交为 `failed(output_schema_mismatch)`；仓库 `v29/tests/fixtures/**` 没有 committed component。R1-04 写域不允许新增这些 fixture，因此首轮提交 withdrawn。

**Oracle 裁决（2026-12-27）：** 授权在 `v29/tests/fixtures/**` 下新增 **R1-18 专用的 committed fixture 源码 + 锁定 manifest + 测试专属受控构建入口**，用于关闭 R1-18。R1-FIX-03（offline cargo）与本裁决同日确认完成。

**授权范围（仅此）：**

1. 新增 `v29/tests/fixtures/harness_dispatch/**`，内容限于文本源码/清单/构建脚本：`README.md`、`manifest.json`、`build.py`、C17 六个 `.c`、Rust `Cargo.toml`/`Cargo.lock`/`src/lib.rs`、MoonBit `impl.mbt`。
2. 构建产物只写 ignored 证据目录（`v29/.scratch/r1-fix-02/<run-id>/`）；**不得**提交 `wasm`/`cwasm`/`dylib`/`o`/`rlib`/`target`/cargo cache。
3. 允许新增 `v29/tests/test_harness_dispatch_fixtures.py`，并把 `v29/tests/test_harness_dispatch_live.py` 的 R1-18 lane 来源改为该受控构建入口；**不得**放宽 Host decoder、不得把失败改名成功、不得用 fake/scratch-only lane 顶替。
4. 不得改动冻结 SQL、`v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`v26/**`、`docs/designs/**`、migration；不得接 production worker；不得扩大 observe/inverse/H4/G8-S 范围。
5. 允许 R1-FIX-01 修正 `v29/tests/test_harness_lifecycle.py` 的过期迁移期望（19→21/probe 22），仅限测试口径，不改变 migration/SQL。
6. R1-FIX-03 只允许补齐仓库外 Cargo 缓存（checksum 与 `Cargo.lock` 一致），不修改 `v29/exec/**`、Cargo manifest/lockfile，不取消 `--offline`。

**完成条件（不变）：**

- R1-18 必须由 **committed fixtures 构建**的 8 lane 在真实 PG 18.4 + 真实 `execute_step` 上全部 PASS；每 lane 恰好 1 次执行、重复请求零二次执行。
- 三条 normal lane 必须是真实 `succeeded`（Host decoder 原样接受 canonical S1 业务输出）且三语言 `output_digest` 一致；fault lane 必须是真实 authority 分支：`invalid_response` / `guest_trap` / `guest_denied` / `timeout`（真实 SQLSTATE 57014、无 receipt/无 terminal）/ `unknown`（`harness.unknown`）。
- 18/18 与完整 stage 回归全部绿才允许 commit；R1-04 的 core 清单新增 `test_harness_dispatch_fixtures.py`。
- H1–H4 仍 `PENDING`；`D-G5H-06`/`D-G5H-14` 保持原状态；R1 不是 production activation。
- 上述任一条不满足，或出现 decoder 放宽、fake/scratch lane、冻结面改动，仍按 §9 STOP 处理，不得提交。

**执行结果（R1-FIX-04）：** FIX-01（lifecycle 138 live exit 0）、FIX-02（fixtures gate 246；R1-18 8 lane PASS；`dispatch_live` 18/18 exit 0）、FIX-03（`process_v25_live` exit 0，2 cases）全部满足；核心 16 + stage 13 全绿，满足单里程碑提交条件 `v29: enforce durable S1 dispatch idempotency`（提交/推送结果记录在 R1-FIX-04 交付回复）。详见 `docs/reviews/v29-g5h-r1-review.md` §8–§9 与 `docs/reviews/v29-g5h-r1-closeout.md` §9。
