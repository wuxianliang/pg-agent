# V29 G5H-R1 独立 review（2026-12-27）

**Todo：** `R1-04 独立 review、证据回写与单里程碑提交`（LoopX goal `v29-g5h-r1`）
**Reviewer：** 未参与 R1-00..R1-03 实现；本报告中的每个结论都来自本轮重新读代码、实跑 gate、核对 diff/计数，不引用实现者的自述结论。
**基线：** `main` / `ebfbd4b1`（`v29: complete G5H final acceptance`）+ 本工作区未提交的 R1 改动。
**范围：** `v29/runtime/{gateway,harness_gateway,harness_dispatch,harness_attempts,worker}.py`、`v29/tests/test_harness_{attempts,attempts_live,composition,dispatch,dispatch_live,dispatch_repro,gateway,idempotency,negative}.py`、本计划与回写文档。
**非范围：** observe、inverse/teardown 真实 authority、H4 异常 lane、G8-S §14、production activation、migration/冻结 SQL。

> **状态说明（2026-12-27，R1-FIX-04）：** §0–§7 是首轮 review 的历史记录，结论为 WITHDRAWN/NO-GO，**原样保留**。R1-FIX-01/02/03 关闭后的独立复跑与最终 verdict 见 §8–§9；最终结论以 §9 为准。

---

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 检查项 1（默认 fail closed） | **PASS** |
| 检查项 2（T1 唯一准入 / 派生 attempt id / pre-boundary） | **PASS** |
| 检查项 3（T2 单连接、单事务、一次 commit、无第二连接/port/observer/重试） | **PASS** |
| 检查项 4（实际 `execute_step` 每 admitted attempt 恰好 1） | **PASS** |
| 检查项 5（replay 只读 `effects.outcome` + digest 绑定 + 不合成） | **PASS（限缩：output 必须是 canonical JSON）** |
| 检查项 6（未改冻结 SQL / 未新增 migration / 未接 worker / 未扩 observe/inverse/H4/G8-S） | **PASS** |
| 检查项 7（R1-01..R1-18 矩阵证据） | **限缩 PASS：17 PASS + R1-18 BLOCKED**（见 §4 裁决） |
| 检查项 8（文档未把 H1–H4 标 PASS / 未关闭 D-G5H-06/14 / 未称 production） | **PASS（本轮已回写并逐项核对）** |
| 核心 11 条 gate | 10 条 exit 0；`test_harness_dispatch_live.py` exit 2（17 PASS / 1 BLOCKED，符合预期） |
| 完整 stage 回归 | **15/17 exit 0；2 条红**（`lifecycle` 预存断言过期、`process_v25_live` 离线 cargo）。见 §6 |
| **Review verdict** | **`accept-with-fixes`（R1 代码/交付范围）** |
| **提交** | **WITHDRAWN / NO-GO（本轮不 commit）**：见 §7 |

结论一句话：R1 的核心目标（同一授权身份在默认路径最多一次真实 G5 执行；重复请求只读已提交事实或 withheld）在真实 PG + 真实 `pgagent_wasm.execute_step` 上成立，17/18 矩阵行 PASS；但计划 §5.5 强制的 stage 回归存在 2 条红灯（均为 R1 之外的预存/环境原因），且 R1-18 为 BLOCKED，按计划 §5.5 “任一失败即 STOP”和 R1-04 的提交条件，本轮不提交。

---

## 1. 实跑命令、退出码与 case 数

全部命令在 `/Users/wxl/Projects/pg-agent` 下执行，`uv run --frozen`，退出码 0 = PASS。

### 1.1 核心 gate

| # | 命令 | 退出码 | case / 关键计数 |
|---|---|---|---|
| 1 | `python -m v29.migrations accept --profile g5h` | 0 | `applied=1,2,3,4,5,7..21`；`probe=22`；`cleanup=pass` |
| 2 | `python v29/tests/test_harness_protocol.py` | 0 | `PASS: 759 cases` |
| 3 | `python v29/tests/test_harness_gateway.py` | 0 | `PASS: 1089 cases`（基线 1028） |
| 4 | `python v29/tests/test_harness_composition.py` | 0 | `PASS: 620 cases` |
| 5 | `python v29/tests/test_harness_idempotency.py` | 0 | `PASS: 433 cases`（基线 406） |
| 6 | `python v29/tests/test_harness_negative.py` | 0 | `cases=185; not_implemented=0`（基线 118 + 1 NOT_IMPLEMENTED） |
| 7 | `python v29/tests/test_harness_attempts.py` | 0 | `cases=306`（T1 纯映射/分类/fake 连接） |
| 8 | `python v29/tests/test_harness_attempts_live.py` | 0 | `cases=127; fresh=1 per identity; receipts=0`（T1 不产生 G5） |
| 9 | `python v29/tests/test_harness_dispatch.py` | 0 | `PASS: 209 cases` |
| 10 | `python v29/tests/test_harness_dispatch_repro.py --expect=fixed` | 0 | `cases=43`；A1–A9 全 PASS；A5 `commits=1`、`receipts+=1`、`events+=2`、`stream+=2`、seq `[1,2,3]` |
| 11 | `python v29/tests/test_harness_dispatch_live.py` | **2** | `pass=17 fail=0 blocked=1`；R1-18 BLOCKED（见 §4） |

证据目录（`v29/.scratch/**` 为 ignored，不入库）：

- repro：`v29/.scratch/r1-00/run-20261227T094520Z-ea4f6751/`
- T1 live：`v29/.scratch/r1-01/summary-20261227T094533Z-7612.json`
- R1-03 live：`v29/.scratch/r1-03/run-20261227T094557Z-7780/evidence.json`（`exit_code=2`、`case_count=18`、`summary={"PASS":17,"FAIL":0,"BLOCKED":1}`）

### 1.2 Stage 回归（计划 §5.5 强制）

| 测试 | 退出码 | case | 备注 |
|---|---|---|---|
| `test_harness_binding.py` | 0 | 17 live | 与计划基线一致 |
| `test_harness_registry.py` | 0 | 250 live | 一致 |
| `test_harness_lifecycle.py` | **1** | 3（中途失败） | **红**：`fresh apply's last step is 19`（见 §6.1） |
| `test_harness_crash.py` | 0 | 115 live | 一致 |
| `test_harness_attempt.py` | 0 | 3242 live | — |
| `test_harness_debt_unit.py` | 0 | 139 | — |
| `test_harness_listener.py` | 0 | 22 | — |
| `test_harness_listener_live.py` | 0 | 28 live | — |
| `test_harness_listener_coordinator.py` | 0 | 26 | — |
| `test_harness_process.py` | 0 | 51 | 一致 |
| `test_harness_process_live.py` | 0 | 17 | — |
| `test_harness_process_session.py` | 0 | 25 | — |
| `test_harness_process_v25.py` | 0 | 11 | — |
| `test_harness_process_v25_live.py` | **1** | — | **红**：离线 cargo 无法下载 `cfg-if v1.0.4`（见 §6.2） |
| `test_harness_binding_unit.py` | 0 | 16 | 一致 |
| `test_harness_inverse.py` | 0 | 827 | 一致 |
| `test_harness_teardown.py` | 0 | 1624 | 一致 |

### 1.3 无回退核对（计划 §1.4 第 7 条）

`protocol 759 / gateway 1089≥1028 / composition 620 / idempotency 433≥406 / negative 185≥118 / inverse 827 / teardown 1624 / process 51 / binding_unit 16` —— 全部不低基线，除 gateway/idempotency/negative 因 R1 新增用例上升。

---

## 2. 逐项检查

### 检查 1 — 默认 `HarnessGateway.send` 无 admission/execution 必须 fail closed — **PASS**

代码路径（`v29/runtime/harness_gateway.py`）：

- `send()` 在 `:1709-1713` 先做 kind gate；`:1717-1721` 在任何 claim/request 之前检查 `config.admission is None` → `_withheld_uncertain(ADMISSION_UNAVAILABLE)`，`config.execution is None` → `DISPATCH_UNAVAILABLE`；两者都返回 `disposition="send_uncertain"` + `settlement="withheld"`（`_withheld_uncertain`，`:1534-1545`）。
- `:1740-1742` 要求 `attempt_recorder.prepared_request` 可调用，否则 `RECORDER_UNAVAILABLE`。
- slot hooks 只在 `_execute_fresh()`、即 **fresh admission 之后** 且 `owns_attempt_events=False` 时被读取（`:1633-1656`）；`owns_attempt_events` 由 T2（`G5DispatchTransaction`/`HarnessDispatchAuthority`）声明为 `True`，因此生产 T2 路径根本不会触达 slot hook。
- `HarnessGatewayConfig.__post_init__` 只校验 `admission.admit`/`execution.execute` 可调用（`:312-341`），不提供任何“默认可执行”的构造。

证据：

- `test_harness_negative.test_default_fail_closed_has_zero_invoker`：默认 config（无 admission）→ `send_uncertain`、`withheld`、`invoker.calls==0`、`recorder.calls==0`。
- `test_harness_idempotency.test_admission_gated_default_behavior`：即使 `slot_lookup`/`slot_store` 全配齐，无 admission 时 `lookup_calls==[]`、`store_calls==[]`、`invoker.calls==0`、`status=="unknown"`；admission 存在但 execution 缺失 → `dispatch_unavailable`；recorder 缺 `prepared_request` → `recorder_unavailable`。
- `test_harness_gateway` 新增 `test_admission_ports` 同样覆盖 4 种 fail-closed 组合。

结论：slot hooks 不能单独授权执行；无持久化 admission 时零 invoker。

### 检查 2 — T1：只有 committed prepared 插入者是 `fresh`；其余全部在 G5 前结束；attempt id 必须等于 uuid5；`pre_boundary_not_sent` → `known_not_sent` — **PASS**

- 决策闭集：`AttemptDecision` = `fresh/replay/pending/unknown/conflict/stale/refused/integrity_error`（`harness_attempts.py:218-228`），`AdmissionResult.may_execute` 只在 `fresh` 为真（`:725-729`）。`SqlAttemptAdmission.admit` 的 `committed` 分支进入 `_fresh()`（`:981-982`、`:1031-1086`），并且 `_fresh()` 还要求 `entity_seq == 1`（`:1040-1050`）与 effect `status='claimed'` 且 token 完全一致（`:1051-1075`），否则 **rollback** 后返回 `refused(effect_terminal|state_conflict)` / `stale`。
- `replay` 分支不要求 effect 仍 claimed（D2 第 8 步），在同一事务内 fold 后 commit，映射 `replay/pending/unknown/integrity_error`（`:983-1000`、`map_disposition:592-619`、`classify_fold:566-589`）。
- 派生身份：`derive_attempt_id` = `uuid5(NAMESPACE_URL, "v29-harness-attempt:{effect}:{attempt}:{fence}")`（`:236-246`）；`admit` 在 **任何 SQL 之前** 比较 record 的 attempt id 与派生值，不等即 `refused(attempt_conflict)`（`:962-969`）；无 DB 流量。gateway 的 `_derive_attempt_id`（`harness_gateway.py:152-166`）字面一致，`_extract_claim` 仍允许 caller 提供 id（`:1064-1071`），但只能“提供相同值”，否则 T1 拒绝。
- 非 dispatch kind：`refused(operation_not_allowed)`（`:957-961`）。
- `pre_boundary_not_sent`：gateway 在 `admit` **之前** 返回 `known_not_sent`（`harness_gateway.py:1727-1730`）；admission 也会在无 cursor 的情况下返回 `pre_boundary_not_sent=True`（`:940-950`），gateway 再映射为 `known_not_sent`（`:1762-1768`）。
- 所有非 fresh 分支在 gateway 中都在 `_execute_fresh` 之前 return（`:1769-1790`）。

证据：

- live：`test_harness_attempts_live.py` 的 13 个 case（fresh / sequential_duplicate / conflict / stale_token / dispatched_only / terminal_replay / non_canonical_output / terminal_effect_refused / pre_boundary / caller_override / missing_episode_epoch / concurrent 2 / concurrent 8），`cases=127`，`receipts=0`。
- live：R1-04（伪造 attempt id → `refused(attempt_conflict)`，伪造 id 的 events=0、effect 事件数不变、receipts 不变；不同 request_digest → `conflict(event_conflict)`，只有 1 条 prepared）、R1-05（旧 token → `stale`，execute 0）、R1-08（prepared-only → `pending`、fold `execution_state=prepared`；dispatched-only → `unknown`，execute 0）。
- 单测：`test_harness_attempts.py` 的 `check_disposition_map`/`check_classify_fold`/`check_identity`/`check_prepared_agreement`/`check_admit_*`/`check_no_execution`（306 cases），其中 `check_admit_committed_rejects` 覆盖 committed 但 effect 已 terminal/跨 token 的 rollback。

### 检查 3 — T2 单 writer / 单事务 / 一次 commit；无第二连接、port、observer、自动重试；`execute_calls` 在 `cursor.execute` 前递增；失败 rollback 无残留 — **PASS**

- `G5DispatchTransaction.execute()`（`harness_dispatch.py:226-261`）：`_precondition()` 要求 `autocommit is False` 且事务状态 IDLE（`:265-271`）；`_run()` 之后 **只有一处** `self.connection.commit()`（`:250-251`），异常统一 `_rollback()`（`:273-278`）。commit 本身失败 → `commit_unknown` 并丢弃连接，不重试（`:252-260`）。
- `_run()` 顺序：`run_stream_state` 前置检查（F4）→ `harness.dispatched(expected_seq=1)` → `_assert_claim` → `_invoke` → 可选 CAS → `advance_v2` → terminal `harness.settled/unknown(expected_seq=2)`（`:297-368`），与计划 D4 的 10 步一致。
- 只有 `self.connection` 一个连接对象；模块内无 `psycopg2.connect`、无 `Thread`、无 `SettlementProjectionWriter`/`SqlSessionPort`/`SqlCordisDriverPort`；仅从 `settlement_projection` 导入常量 `PROJECTION_REQUEST_PREFIX`（`:94`），不读 observer。无 retry 循环。
- 计数：`G5Invoker._execute` 在 `cursor.execute(G5_EXECUTE_SQL)` **之前** `execute_calls += 1`（`harness_gateway.py:533-536`）；T2 侧 `_invoke` 也在调用 invoker 前递增（`harness_dispatch.py:444`）。
- 失败残留：R1-15 在 dispatched 后 / execute 后 / CAS 冲突 / advance 后 / terminal 后注入异常，5 个阶段均 `commits=0`、rollback、`step_receipts` 不变、仅保留 prepared（events=1、stream=1、effect 仍 `claimed`）；repro A6 同样 5 阶段零残留。
- `SUPPORTED` 断言：单测 `test_t2_single_commit_success` 断言 `connection.commits==1`、`rollbacks==0`、`len(connection.append_payloads)==2`、append 顺序 dispatched→settled、`T2 holds exactly one writer connection`；`test_t2_failure_rolls_back` 断言 precondition 失败时 **零 SQL、零 commit**。

一个实现细节（非缺陷，需记录）：T2 成功路径把结果标记为 `settlement="withheld"`（`harness_dispatch.py:358-359`），因为结算已在该事务内完成；调用方不得再次结算。这与 `worker.settlement_envelope` 的新 guard 一致，见 §5 F-1。

### 检查 4 — 每个 admitted attempt 的实际 `execute_step` 调用数恰好 1 — **PASS**

不是只看 receipt：T2 与 invoker 各自有独立计数器，测试同时断言两者，并与 `pgagent_wasm.step_receipts` 交叉核对。

| case | T2 `execute_calls` | `invoker.execute_calls` | receipts |
|---|---|---|---|
| R1-01 first dispatch | 1 | 1 | +1（`step_execution_id` 在 receipt 中） |
| R1-02 顺序重复 | 1（第二次 0） | 1 | 不变 |
| R1-03 并发 2/8 | 合计 1 | 合计 1 | +1，且 `step_ids` 去重后 1 个 |
| R1-04 伪造 id / 改 digest | 0 | 0 | 不变 |
| R1-05 stale token | 0 | 0 | 不变 |
| R1-08 pending / unknown | 0 | 0 | 不变 |
| R1-09 replay | 1（首执）/ 0（replay） | 1 / 0 | 不变 |
| R1-10 failed / not_sent | 1 / 0 | 1 / 0 | 1 / 不变 |
| R1-11 无 SELECT | 0 | 0 | 不变 |
| R1-14 T2 成功 | 1 | 1 | +1 |
| R1-15 5 阶段故障 | 1 | 1 | 不变 |
| R1-16 ACK loss | 1（首次）/ 0（重试） | 1 / 0 | 不变 |
| R1-17 crash | 1（reclaim 后）/ 0（重试） | 1 / 0 | +1（新 attempt） |

并发 2/8 进程：`decision_counts` 分别为 `{fresh:1,pending:1}` 与 `{fresh:1,pending:6,replay:1}`，`total_invoker_calls=1`、`total_t2_execute_calls=1`、`barrier_time_span_ms=0.014/0.254`（barrier 同步，无 sleep）。

### 检查 5 — replay 只读 `effects.outcome`；`receipt_digest=outcome_digest` 绑定；不可恢复 → `replay_unavailable`/withheld，不合成 — **PASS（限缩）**

- `SqlAttemptAdmission.read_terminal_payload` 只读 events 中非 `audit_only` 的 terminal payload（`harness_attempts.py:1152-1178`）；`read_committed_outcome`（`:1182-1347`）逐项绑定：
  - `effects.status == terminal.outcome`；`attempt/fence` 与授权身份一致；
  - `canonical_json(outcome)` 重算 digest 必须等于 `effects.outcome_digest`；
  - `terminal.receipt_digest == effects.outcome_digest`（F3 绑定）——R1-09 实证 `receipt_digest=40dbfd28…` 与 `outcome_digest` 相同；
  - `succeeded`：`body.result` 必须 canonical，`hp.output_digest(canonical_json(result))` 必须等于 terminal `output_digest`（R1-09 重算 `da822b12…` 一致）；否则 `replay_unavailable`；
  - `failed`：必须能从 `effects.outcome` 找到 error code，且与 terminal `reason_code` 相同（R1-10：`invalid_response`）；
  - `not_sent/cancelled/unknown`：`outcome` 必须为 NULL，只按 status/identity 绑定，返回 `known_not_sent`/`responded_error`，不合成输出。
- gateway `_replay_committed`（`harness_gateway.py:1556-1621`）：拿不到 terminal/outcome、或 reader 抛异常 → `_withheld_uncertain(REPLAY_UNAVAILABLE)`；结果 `settlement="withheld"`、`replayed=True`，`value` 直接来自 `effects.outcome.body.result`。
- R1-11：reader 无 `effects` SELECT → `replay_unavailable`（`detail=admission_error`）、`execute_calls=0`、无合成值。

**限缩（不是 FAIL）：** A9 已证明 `effects.outcome` 不含原始 output bytes；绑定只在 S1 canonical JSON 业务输出下成立。非 canonical 输出走 `replay_unavailable`，符合计划 assumption 4 的 fallback。R1-11 的 `detail` 粒度较粗（统一 `admission_error`），属可观测性小缺口（F-3）。

### 检查 6 — 未改冻结 SQL、未新增 migration、未接生产 RuntimeWorker/driver、未做 observe/inverse/H4/G8-S — **PASS**

- `git status --porcelain` 只含本计划列出的路径（见 §7.1），`v29/cordis/**`、`v29/migrations.py`、`v29/exec/**`、`v29/wasm/**`、`v29/runtime/{settlement_projection,sql_session_port,cordis_sql_driver}.py`、`v29/runtime/harness_composition.py` 全 **未修改**。
- `v29/runtime/worker.py` 的唯一改动是 `settlement_envelope` 的 `withheld` guard（`worker.py:74-83`）；`RuntimeWorker.drive` 未接线（`worker.py` 其余不变）。
- 新模块只实现 `dispatch`：`FrozenTarget` 拒绝 `s3_process`（`harness_attempts.py:284-291`）；`harness_dispatch.py` 无 observe/inverse/teardown/H4/G8-S 代码。
- `compose_harness_dispatch`（`harness_dispatch.py:703-812`）是非测试入口但未在 worker/driver 中调用（全仓 grep 只命中测试与自身）。
- `harness_composition.py` 未被修改（计划允许“最小提取”，实现改为在 `harness_attempts.py` 复用同一 recorder，不需要改 composition）。

### 检查 7 — R1-01..R1-18 矩阵证据 — **限缩 PASS：17 PASS + R1-18 BLOCKED**

见 §3 的 18 行表与 §4 的 R1-18 裁决。要点：

- 17 行每条都有真实 PG（多数还有真实 G5）证据、命令、退出码、计数与路径；`execute_calls` 与 receipt 交叉核对。
- R1-18 的 5 个 lane（c17 / c17_invalid_response / c17_trap / rust / moonbit）都实际跑了：每个 lane `execute_calls=1`、`invoker_calls=1`、重复请求 `replay` 且零二次执行；但 **C17 denied/timeout/unknown 三个故障 class 的 fixture 不存在**，且所有 lane 组件只存在于 ignored `v29/.scratch/h2a-harness-guests`，仓库 `v29/tests/fixtures/**` 只有 `process_harness.py`，因此该行 BLOCKED。

### 检查 8 — 文档未把 H1–H4 标 PASS、未关闭 D-G5H-06/14、未称 production activation — **PASS（本轮回写后）**

- HM `## 24` 表仍是“**全部 PENDING**”，H1/H2/H3/H4 共 45 行 `Machine Status` 仍为 `PENDING`；R1 证据只追加在文末新段（见 HM §R1）。
- HM 中仅按计划 §8.2 修正两处事实：H1-EXIT-01 的 migration 集合 `1–5,7–18` → `1–5,7–21`（状态仍 PENDING）、H2b 段“live claim/settle 未做（D-G5H-22）”改为与 WP1 证据一致（状态仍为已关闭的事实记录）。
- HL 的 `D-G5H-06` 仍为 `open（正式裁决）`，`D-G5H-14` 仍为 `documented（H1-03 基线，H2 裁决）`；R1 只在 HL 追加新行，不改这两行。
- final acceptance 追加 R1 段，明确“R1 是 G5H 后续里程碑，不是 production activation”，不覆盖 2026-12-27 原结论。
- README 的 probe/迁移事实已更新为 21/22，并新增 R1 段；未声称生产启用。

---

## 3. R1-01 – R1-18 逐行证据

证据根：`v29/.scratch/r1-03/run-20261227T094557Z-7780/evidence.json`（exit 2，18 cases）。下表 `exec` 指 T2 `execute_calls` / `invoker.execute_calls`。

| ID | 场景 | Lane | exec | 关键计数 / 结果 | 状态 |
|---|---|---|---|---|---|
| R1-01 | 首次 prepared | Live PG+G5 | 1 / 1 | seq `[1,2,3]`；receipt 4→5；stream 3；`step_execution_id=ea402741…` 在 receipt 中 | PASS |
| R1-02 | 顺序重复 | Live PG+G5 | 1 / 1 | 第二次 `replay`、`withheld`、`replayed=True`；receipt 不变 | PASS |
| R1-03 | 2/8 进程并发 | Live PG+G5 | 合计 1 / 1 | `fresh` 恰好 1；barrier 0.014/0.254 ms；单 step id；receipt +1 | PASS |
| R1-04 | 伪造 attempt id / 改 request_digest | Live PG | 0 / 0 | `refused(attempt_conflict)`；`conflict(event_conflict)`；伪造 id events=0 | PASS |
| R1-05 | re-claim 后旧 token | Live PG | 0 / 0 | `stale(stale_claim)`；旧 attempt 无新事件 | PASS |
| R1-06 | 缺 target / 非 dispatch / 非 s1 | Unit | 0 / 0 | `listener_not_supported_in_h2a`、`missing_target_field`、`operation_not_allowed`、`profile_not_admitted` | PASS |
| R1-07 | fold 损坏 / 跨 identity | Unit+Live PG | 0 / 0 | 4 类 fold → `integrity_error`；live 跨身份在 dispatched append 被 `refused:state_conflict`，`commits=0` | PASS |
| R1-08 | prepared-only / dispatched-only | Live PG | 0 / 0 | `pending`（fold `prepared`）/ `unknown`（fold `dispatched`）；receipts 不变 | PASS |
| R1-09 | terminal succeeded 重复 | Live G5 | 1 / 1 | `effects.outcome` 原样返回；`output_digest` 重算一致；`receipt_digest=outcome_digest`；零二次执行 | PASS |
| R1-10 | terminal failed / not_sent 重复 | Live G5 | 1/1、0/0 | failed → `responded_error(invalid_response)`（来自已提交事实）；not_sent → `known_not_sent`（terminal reason `execution_interrupted`） | PASS |
| R1-11 | reader 无 effects SELECT | Live PG | 0 / 0 | `replay_unavailable`；无合成；`effects_select=false`、`events_select=true` | PASS |
| R1-12 | 同 kind 同 payload 重复 append | Live PG | — | `replay`；events 1→1；stream 1→1 | PASS |
| R1-13 | 同 slot 不同 payload | Live PG | — | `conflict(event_conflict)`；events 1→1 | PASS |
| R1-14 | T2 成功全链 | Live G5 | 1 / 1 | `commits=1`；+1 receipt；seq `[1,2,3]`；stream 3、producer `next_seq=4` | PASS |
| R1-15 | T2 各阶段故障 | Live G5 | 1 / 1 | 5 阶段注入：`commits=0`、receipt/stream/settlement 无残留、prepared 保留 | PASS |
| R1-16 | ACK loss 重试 | Live G5 | 1/1、0/0 | 首次 commit 后抛错 → `send_uncertain(withheld)`；重试 `replay`、值来自 `effects.outcome`、receipt 不变 | PASS |
| R1-17 | commit 前 crash | Live G5 | 1（reclaim）/ 0（重试） | 子进程 exit 17；receipts 不变、events=1；重试 `pending`；re-claim 新 attempt（2/2）执行 1 次、+1 receipt | PASS |
| R1-18 | C17 全故障 + Rust/MoonBit | Live G5 | 每 lane 1 / 1 | 5 lane READY、各自恰好一次执行 + 重复 replay；**缺 denied/timeout/unknown 与 committed 资产** | **BLOCKED** |

---

## 4. R1-18 scoped 裁决

**事实核对（本轮独立复核）：**

1. `v29/tests/fixtures/` 只有 `process_harness.py` 一个文件，**没有任何 C17/Rust/MoonBit component**。
2. lane 组件全部来自 `v29/.scratch/h2a-harness-guests/`；该目录被 `.gitignore:24`（`v29/.scratch/`）忽略，`git ls-files v29/.scratch` 为空 → 未提交。
3. 现有 negative lane 只有 `final-guest-trap` 与 `final-invalid-response` 两个；**不存在** denied/timeout/unknown lane 的构建产物（`negative/runs/` 只有两项）。
4. 计划 §5.4 明文：“允许在 `v29/tests/fixtures/**` 复用现有 C17/Rust/MoonBit fixture，**不新增二进制**；若必须新增 fixture，停止并拆分新 todo（S12）”。
5. 因此“用 committed 资产构造 R1-18 lane”在当前仓库内不可达；新增这些 guest 会引入新二进制，属于 S12 scope creep。

**裁决：R1-18 BLOCKED 接受为 scoped 行，但不接受为 PASS。**

- 该行**不得**在任何文档写成 PASS/full PASS；closeout 记为 `BLOCKED（fixture 缺口 + 未提交 lane 资产）`。
- 已完成的 5 lane 证据是真实的（每个 lane 一次真实 `execute_step`、重复零二次执行、终止事实已提交且可精确 replay），可作为“跨 lane 幂等”的 scoped 证据。
- 该缺口**不能**由 R1-04 自己修：需要新的 fixture provisioning todo（见 §7.3 T2）。
- 由于 §1.4 第 6 条要求“R1-01–R1-18 矩阵全部 PASS”，本轮 R1 **不构成完成**；只能记为“17 行 PASS + 1 行 BLOCKED 的 scoped 交付”。

另一个必须披露的限缩：R1-18 的 c17/rust/moonbit “正常”lane 的提交结果是 `failed`（Host decoder 以 `output_schema_mismatch` 拒绝 lane 的原始 Harness-response 输出），R1-18 证明的是“恰好一次执行 + 已提交事实的精确 replay”，**不是**一次成功的 S1 业务 dispatch。测试内已写入该说明（`test_harness_dispatch_live.py:2991-2999`），closeout 必须同步披露。

---

## 5. Findings

| ID | 严重度 | 内容 | 处置 |
|---|---|---|---|
| F-1 | Info | T2 成功路径返回 `settlement="withheld"`（已在本事务结算），与 D3 表格里 fresh 行的字面描述不同。语义正确且必要：worker 再次结算会 `stale_claim`。`settlement_envelope` 已加 guard。 | 文档记录；后续 worker 接线必须把 withheld 视为“不得结算”。 |
| F-2 | Info | `G5DispatchTransaction._failed()` 把 CAS/advance/terminal 阶段的通用异常统一标为 `execute_failed`（R1-15 的 after-advance 即如此）。诊断粒度不足，语义无影响（仍 withheld + rollback）。 | 后续可细分 reason；不阻塞。 |
| F-3 | Info | R1-11 的 `replay_unavailable` 具体原因被折叠为 `admission_error`，无法从 debt 直接区分“无 SELECT 权限”。 | 可观测性改进项。 |
| F-4 | Residual | `run_stream_state` 无生产 writer（R1-00 F4）。T2 在 run-scoped attempt 上先读该行，缺失即 `stream_state_missing` rollback；live 测试用 fixture 插入。 | 必须由 G8-S/run 生命周期提供；closeout 披露。 |
| F-5 | Residual | A5-P 部署前提：`GRANT EXECUTE ON FUNCTION pgagent_wasm.execute_step(bytea) TO v29_runtime`。代码不执行该 GRANT；未授权时 T2 fail closed（`execute_denied`/42501 → withheld）。 | 写入部署说明与 closeout；不得用第二连接绕过。 |
| F-6 | Residual | 全局 `pg_advisory_xact_lock(24,1)` 在 T2 内被持有到 commit（execute ≈ 50 ms 量级）→ 吞吐上限。 | closeout 披露；R1 不改 SQL。 |
| F-7 | Info | R1-18 的 c17/rust/moonbit normal lane 以 `output_schema_mismatch` 提交为 failed（见 §4）。 | 与 R1-18 BLOCKED 一并披露。 |
| F-8 | **Blocking（baseline）** | `test_harness_lifecycle.py` 断言 `applied[-1] == 19`，而 `v29/migrations.py:244` 的 `G5H_REQUIRED_VERSIONS` 已到 21；该测试文件与 migrations 均未被 R1 修改，属 20/21 注册后遗留的过期断言，见 §6.1。 | 新 todo 修复；不并入 R1 提交。 |
| F-9 | **Blocking（环境）** | `test_harness_process_v25_live.py` 在 `cargo build` 时因 `--offline` 无法下载 `cfg-if v1.0.4` 失败，见 §6.2。 | 环境/依赖 todo；或用带网络的受控入口重跑。 |
| F-10 | Info | `_execute_fresh` 在 fresh admission 之后仍可能因 legacy `slot_lookup` 命中而直接 replay（仅测试路径；生产 T2 `owns_attempt_events=True` 不会进入）。 | 记录；slot hooks 已在文档标为 deprecated。 |
| F-11 | Info | 预准入结构性失败仍走旧路径且 `eligible`：`_extract_claim` 失败 → `responded_error(stale_claim)`、`_build_request` 失败 → `responded_error(invalid_input)`（`harness_gateway.py:1723-1738`），与 admission 的 `stale/refused` 分支（`send_uncertain`/withheld）不同。语义安全（此时没有任何 admission、零执行，worker 结算失败等价于 pre-R1 的确定错误），但计划 D3 “refused 全部 withheld” 的字面口径只覆盖 admission 裁决。 | 文档记录；后续 worker 接线时需明确“预准入结构错误可结算、admission 非 fresh 不可结算”。 |

---

## 6. Stage 回归红灯的独立定性

### 6.1 `test_harness_lifecycle.py`（exit 1）——**预存过期断言，与 R1 无关**

- 失败点：`AssertionError: fresh apply's last step is 19`（`test_harness_lifecycle.py:1006`）。
- 同一测试上一行 `check(applied == list(migrations.G5H_REQUIRED_VERSIONS), ...)` **已通过**，而 `v29/migrations.py:244` 为 `tuple(sorted(set(G8S_REQUIRED_VERSIONS) | {18, 19, 20, 21}))`，`G5H_REQUIRED_VERSIONS[-1] == 21`；因此 `applied[-1]` 必为 21，断言 19 必然失败。
- 归因：该测试最后修改于 `569544b6`（“add live H3 lifecycle integration tests”），20/21 分别由 `dcdb4409`、`bbc671f2` 更晚注册；R1 未修改 `test_harness_lifecycle.py`、`v29/migrations.py`、`v29/cordis/**`（`git status` 可证）。测试内下一行 `check(20 not in migrations.MIGRATION_CATALOG, ...)` 同样过期。
- 影响：G5H 基线自 20/21 注册后该 gate 即为红，HM 的 “136 live cases” 属历史记录；R1 不使其恶化，但 R1-04 的“完整 stage 回归全绿”条件无法满足。

### 6.2 `test_harness_process_v25_live.py`（exit 1）——**环境离线，与 R1 无关**

- 失败点：`RuntimeError: cargo build failed: error: failed to download 'cfg-if v1.0.4' ... --offline was specified`（`v29/exec/native.py:157` 抛错）。
- R1 未修改 `v29/exec/**`；R1-00 审计已记录本机离线 cargo registry 的同类限制（`v29-g5h-r1-00-transaction-audit.md:42`）。

**因此：** 这两条红灯不是 R1 引入的回归；但它们确实使计划 §5.5 的“任一失败即 STOP”与 R1-04 的提交条件不成立。

---

## 7. Verdict、提交决定与所需新 todo

### 7.1 工作区核对（提交前）

```
 M v29/runtime/gateway.py
 M v29/runtime/harness_gateway.py
 M v29/runtime/worker.py
 M v29/tests/test_harness_composition.py
 M v29/tests/test_harness_gateway.py
 M v29/tests/test_harness_idempotency.py
 M v29/tests/test_harness_negative.py
?? docs/plans/v29-g5h-r1-dispatch-idempotency-2026-12-27.md
?? docs/reviews/v29-g5h-r1-00-transaction-audit.md
?? v29/runtime/harness_attempts.py
?? v29/runtime/harness_dispatch.py
?? v29/tests/test_harness_attempts.py
?? v29/tests/test_harness_attempts_live.py
?? v29/tests/test_harness_dispatch.py
?? v29/tests/test_harness_dispatch_live.py
?? v29/tests/test_harness_dispatch_repro.py
```

无关 untracked（**不得**入库）：`.egm/`、`docs/plans/v29-g8-*`、`docs/plans/v29-hatchet-streaming-research-2026-12-26.md`、`docs/reviews/v29-h5-moonbit-reclassification-draft-2026-12-27.md`。

### 7.2 Verdict 与提交决定

- **Review verdict：`accept-with-fixes`（限 R1 代码/交付范围）。** 8 项检查中 6 项 PASS、2 项限缩 PASS（检查 5 的 canonical 约束、检查 7 的 R1-18 BLOCKED），无 correctness FAIL。
- **提交：WITHDRAWN（NO-GO）。** 依据：
  1. 计划 §5.5 与本次任务均要求“stage 回归任一失败即 STOP”，而 `lifecycle`、`process_v25_live` 两条为红（原因为 R1 之外，但条件未满足）；
  2. 计划 §1.4 第 6 条要求 18 行全 PASS，R1-18 为 BLOCKED，需先补 fixture todo；
  3. R1-04 的提交条件是“fixes 已完成/复核”，而所需修复全部超出 R1-04 write scope。
- 因此本轮 **未** 执行 `git add` / `git commit` / `git push`；工作区保持未提交，供 lead 裁决或拆分后续 todo。

### 7.3 需要的新 todo

| 新 todo | 内容 | 完成判据 |
|---|---|---|
| **R1-FIX-01** | 修正 `test_harness_lifecycle.py` 的迁移期望：`applied[-1] == 21`、`check(20 not in MIGRATION_CATALOG)` 等过期探测改为 21/22 口径（不改变 H1–H4 PENDING 状态） | 该 gate exit 0，恢复 136 live cases；单独提交（建议 `v29: refresh the H3 lifecycle gate for migrations 20 and 21`） |
| **R1-FIX-02** | R1-18 fixture provisioning：把 C17 `denied`/`timeout`/`unknown` lane 与 Rust/MoonBit lane component 作为**已提交**资产落入 `v29/tests/fixtures/**`（或明确裁定改用受控构建入口），并让 R1-18 断言 committed 资产 | R1-18 由 BLOCKED 转 PASS，或经裁决正式降级该行 scope；不得用 fake/scratch-only 资产冒充 |
| **R1-FIX-03** | `test_harness_process_v25_live.py` 的离线 cargo 依赖（vendored registry 或带网络的受控入口） | 该 gate exit 0，或记录为环境 BLOCKED 并给出可复现的环境要求 |
| **R1-FIX-04** | 上述 1–3 完成后重跑 R1-04 门禁（核心 11 条 + stage 回归 + `--expect=fixed`），再按路径逐项提交并推送 | commit `v29: enforce durable S1 dispatch idempotency`；`git status` 仅余无关 untracked |

在 R1-FIX-01/02/03 关闭前，任何“R1 完成/GO”或“G5H 全绿”的表述都不成立。

---

## 8. R1-FIX-01/02/03 关闭复核与全量复跑（R1-FIX-04，独立 reviewer）

**复核者声明：** 本轮为 R1-FIX-04 独立复核，未参与 FIX-01/02/03 实现；以下每条都来自本轮重新读代码/diff + 实跑，不引用实现者日志结论。
**基线：** `main` / `ebfbd4b1` + R1-FIX-04 提交前的 R1 改动（`git status --porcelain` 与 §7.1 一致，新增 `test_harness_lifecycle.py` 与 `v29/tests/fixtures/harness_dispatch/**`、`test_harness_dispatch_fixtures.py`）。
**本轮证据根：** `v29/.scratch/r1-fix-04/run-20261227T111611Z/`（ignored）；live 证据 `v29/.scratch/r1-fix-02/run-20261227T111638Z-18674/evidence.json`。

### 8.1 FIX-01（lifecycle 19→21）— **CLOSED**

- diff 仅改 `v29/tests/test_harness_lifecycle.py` 的迁移期望：`applied[-1] == 21`、新增 step 20/21 名称断言、unknown probe 22；**未**改 `v29/migrations.py`、`v29/cordis/**`。
- 实跑：exit **0**，`cases=138; live=true`（计划基线 136，实际 138 ≥ 136）。
- 与 `v29/migrations.py:244`（`G5H_REQUIRED_VERSIONS` 末位 21）及 `MIGRATION_CATALOG` 的 20/21 名称逐项核对一致。

### 8.2 FIX-02（committed fixtures）— **CLOSED**

- `git status` 中 `v29/tests/fixtures/harness_dispatch/` **只有文本**：`README.md`、`manifest.json`、`build.py`、`c17/src/*.c`（6）、`rust/{Cargo.toml,Cargo.lock,src/lib.rs}`、`moonbit/impl.mbt`，共 16 个文件、104 KB；`find` 无 `*.wasm/*.cwasm/*.dylib/*.o/*.rlib/target/vendor`。
- fixtures gate：exit **0**，`PASS: 246 cases`。独立核对内容：manifest 8 lane 闭集；所有 `source_digest` 由 committed bytes 重算；`component_digest` 锁定；canonical S1 business output 字节精确（49 B，`sha256=67eb0601…`）；`build.py` 拒绝未知 lane、`../escape`/带分隔符/空 run id、fixture 树内 evidence root、digest 篡改、toolchain 漂移；树卫生同时检查磁盘与 `git ls-files`；只允许 **1 行** `h2a-harness-guests`，且断言该行必须标注为 G5 **host library**（不是 lane 资产）。
- R1-18 live：8 lane 全部经 `build.py` 从 committed 源码构建，`build.digest_match=True` ×8；无任何 lane component 来自 `.scratch`。
- **8 lane 实跑计数（本轮独立 run）：**

| lane | scenario | exec T2/inv | receipt Δ | effect | terminal（kind / reason） | seq | 重复（decision / disp / exec） |
|---|---|---|---|---|---|---|---|
| `c17-normal` | normal | 1 / 1 | +1 | `succeeded` | `harness.settled / —` | 1,2,3 | `replay / responded_ok / 0` |
| `c17-invalid_response` | invalid_response | 1 / 1 | +1 | `failed` | `harness.settled / invalid_response` | 1,2,3 | `replay / responded_error / 0` |
| `c17-trap` | trap | 1 / 1 | +1 | `failed` | `harness.settled / guest_trap` | 1,2,3 | `replay / responded_error / 0` |
| `c17-denied` | denied | 1 / 1 | +1 | `failed` | `harness.settled / guest_denied`（G5 `outcome=denied`、`reason=guest_error`） | 1,2,3 | `replay / responded_error / 0` |
| `c17-timeout` | timeout | 1 / 1 | **0** | `claimed` | 无 terminal（**SQLSTATE 57014**，231.8 ms 被取消） | 1 | `pending / send_uncertain / 0` |
| `c17-unknown` | unknown | 1 / 1 | +1 | `unknown` | `harness.unknown / execution_uncertain` | 1,2,3 | `unknown / send_uncertain / 0` |
| `rust-normal` | normal | 1 / 1 | +1 | `succeeded` | `harness.settled / —` | 1,2,3 | `replay / responded_ok / 0` |
| `moonbit-normal` | normal | 1 / 1 | +1 | `succeeded` | `harness.settled / —` | 1,2,3 | `replay / responded_ok / 0` |

- normal lane **不是改名**：G5 原始 guest output 解码后即 canonical S1 业务 JSON `{"output":{"value":1},"status":"ok","usage":null}`（49 B，`sha256=67eb0601…`）；Host decoder 原样接受，`terminal.output_digest = da822b12…`，三语言完全相同；`terminal.receipt_digest == effects.outcome_digest`。
- fault lane 是真实 authority 分支：invalid_response（G5 ok + 1 字节 `0xff` 被 Host CBOR decoder 拒绝）、trap（`outcome=trap`）、denied（`outcome=denied`）、timeout（无 receipt/terminal，rollback，prepared 保留，重试 `pending`）、unknown（guest `disposition=unknown` → `harness.unknown`）。
- 重复请求零执行：8 lane 的 `G5Invoker.execute_calls` 在第二次 send 后仍为 1，receipt 不变。

### 8.3 FIX-03（offline cargo）— **CLOSED**

- 只补齐 `~/.cargo/registry` 中 3 个 locked crate（`cfg-if 1.0.4`、`libc 0.2.186`、`typenum 1.20.0`），checksum 与 `Cargo.lock` 逐项一致；未改 `v29/exec/**`、`Cargo.toml/lock`、未关闭 `--offline`；`git status --porcelain v29/exec/native` 为空。
- 实跑：`test_harness_process_v25_live.py` exit **0**，`PASS: 2 cases`（真实 `NativeOwnerExecute`）；`test_harness_process_v25.py` exit 0（11）；migrations exit 0。

### 8.4 本轮实跑：核心 16 + stage 13（全部 exit 0）

| # | 命令 | exit | 计数 |
|---|---|---|---|
| 1 | `-m v29.migrations accept --profile g5h` | 0 | `applied=1,2,3,4,5,7..21`；`probe=22`；`cleanup=pass` |
| 2 | `test_harness_dispatch_repro.py --expect=fixed` | 0 | 43；A1–A9 PASS |
| 3 | `test_harness_protocol.py` | 0 | 759 |
| 4 | `test_harness_gateway.py` | 0 | 1089 |
| 5 | `test_harness_composition.py` | 0 | 620 |
| 6 | `test_harness_idempotency.py` | 0 | 433 |
| 7 | `test_harness_negative.py` | 0 | 185；`not_implemented=0`（无 duplicate NOT_IMPLEMENTED） |
| 8 | `test_harness_inverse.py` | 0 | 827 |
| 9 | `test_harness_teardown.py` | 0 | 1624 |
| 10 | `test_harness_process.py` | 0 | 51 |
| 11 | `test_harness_binding_unit.py` | 0 | 16 |
| 12 | `test_harness_attempts.py` | 0 | 306 |
| 13 | `test_harness_attempts_live.py` | 0 | 127 live；`receipts=0` |
| 14 | `test_harness_dispatch.py` | 0 | 209 |
| 15 | `test_harness_dispatch_live.py` | **0** | **`pass=18 fail=0 blocked=0`；`case_count=18`** |
| 16 | `test_harness_dispatch_fixtures.py` | 0 | 246 |
| 17 | `test_harness_binding.py` | 0 | 17 live |
| 18 | `test_harness_registry.py` | 0 | 250 live |
| 19 | `test_harness_lifecycle.py` | 0 | **138 live** |
| 20 | `test_harness_crash.py` | 0 | 115 live |
| 21 | `test_harness_attempt.py` | 0 | 3242 live |
| 22 | `test_harness_debt_unit.py` | 0 | 139 |
| 23 | `test_harness_listener.py` | 0 | 22 |
| 24 | `test_harness_listener_live.py` | 0 | 28 live |
| 25 | `test_harness_listener_coordinator.py` | 0 | 26 |
| 26 | `test_harness_process_live.py` | 0 | 17 |
| 27 | `test_harness_process_session.py` | 0 | 25 |
| 28 | `test_harness_process_v25.py` | 0 | 11 |
| 29 | `test_harness_process_v25_live.py` | **0** | **2（真实 native owner）** |

无回退核对（§1.4 第 7 条）：`protocol 759 / gateway 1089≥1028 / composition 620 / idempotency 433≥406 / negative 185≥118 / inverse 827 / teardown 1624 / process 51 / binding_unit 16` 全部不低基线。

### 8.5 18 行终态与一致性

- `evidence.json`：`exit_code=0`、`case_count=18`、`summary={"PASS":18,"FAIL":0,"BLOCKED":0}`；R1-01..R1-18 全部 `PASS`。
- 关键计数（本轮 run）：
  - R1-01：`execute_calls=1`、`invoker_calls=1`、`commits=1`、receipt 4→5、seq `[1,2,3]`、stream 3。
  - R1-02：第二次 decision `replay`、`settlement=withheld`、`replayed=True`、receipt 不变。
  - R1-03：2 进程 `{fresh:1,pending:1}`、barrier 0.153 ms、total invoker=1、receipt 6→7；8 进程 `{fresh:1,pending:6,replay:1}`、barrier 1.062 ms、total invoker=1、receipt 7→8；单 step id。
  - R1-04/05/06/07/08/11：非执行裁决 `execute_calls=0`、receipt 不变。
  - R1-09：`effects.outcome` 原样；`recomputed_output_digest=da822b12…`；`receipt_digest=effects.outcome_digest`。
  - R1-10：failed `invalid_response` 与 `not_sent` 均来自已提交事实；`not_sent` 的 `execute_calls=0`。
  - R1-12/13：events 1→1、stream 1→1（`replay` / `conflict`）。
  - R1-14：`commits=1`、stages `dispatched→claim→execute→advance→terminal`、seq `[1,2,3]`、stream 3。
  - R1-15：5 阶段注入，`commits=0`、receipt 不变、仅 prepared（events=1、stream=1）、effect 仍 `claimed`。
  - R1-16：首次 `commits=1` 后抛错 → `send_uncertain/withheld`；重试 `replay`、`execute_calls=0`、值来自 `effects.outcome`。
  - R1-17：子进程 `exitcode=17`；父进程 receipt 13→13、events=1、stream=1、effect `claimed`；重试 `pending` 零执行；re-claim attempt 2/fence 2 执行 1 次、receipt 13→14、seq `[1,2,3]`。
  - R1-18：见 §8.2。
- 计数一致：每个执行行的 T2 `execute_calls`、`invoker.execute_calls`、`step_receipts` 增量、`step_execution_id ∈ receipts` 四者一致；重复请求不增加任何一项。

### 8.6 独立复核重点逐项

| 复核点 | 结论 | 证据 |
|---|---|---|
| 1. R1-18 8 lane 只用 committed fixtures/build.py；normal 真 succeeded + 精确 replay；fault 真 denied/timeout(57014)/unknown；重复零执行 | **PASS**（host library 为环境二进制，见 F-12） | §8.2；fixtures gate 246；live evidence |
| 2. fixtures 只有文本、无生成二进制 | **PASS** | `find` + `git status` + fixtures gate 的磁盘/`git ls-files` 双检 |
| 3. 未改冻结 SQL/migration/exec/wasm/v26；未接 production worker；未做 observe/inverse/H4/G8-S；未关闭 D-G5H-06/14；未把 H1–H4 标 PASS | **PASS** | `git status` 无 `v29/cordis/**`、`v29/exec/**`、`v29/wasm/**`、`v26/**`、`docs/designs/**`；`compose_harness_dispatch` 仅测试引用；worker 仅 `withheld` guard；HL/HM 状态未变 |
| 4. 18/18 计数、receipt/step id/effect/terminal/stream/replay 证据一致；不把 scratch-only/fake/decoder 放宽写成 PASS | **PASS** | §8.2、§8.5；Host decoder 未被放宽（invalid_response 仍 `malformed_cbor`） |
| 5. FIX-01/03 纳入最终候选 | **PASS** | §8.1、§8.3；`git status` 含 `test_harness_lifecycle.py`，FIX-03 为仓库外缓存 |

### 8.7 新增 findings（本轮）

| ID | 严重度 | 内容 | 处置 |
|---|---|---|---|
| F-12 | Residual | live G5 gate 的 **host extension library** 从 `v29/.scratch/h2a-harness-guests/c17/bin/libpgagent_wasm.dylib`（`sha256=808fb002…`）加载：`budget.ensure_library()` 在本机因 wasm host 依赖的 offline cargo（autocfg 等）不可用。**lane component 不来自 scratch**；但干净 clone 上 live gate 会 BLOCKED（S10），不是 fake。 | 部署/打包前置：把 pinned host library 作为受控 provisioning 资产（或补齐其 cargo 闭包）；closeout 披露；不得因此放宽断言。 |
| F-13 | Info | fixtures build 依赖本机工具链（clang 23.1.6 / wasm-tools 1.263.0 / rustc 1.102.0-nightly / moon 0.1.20261218）；每次 live run 都重新构建 8 lane，工具链缺失即 BLOCKED。 | manifest 已锁 toolchain/digest；文档记录。 |
| F-14 | Info | timeout lane 的真实事实是“无 receipt/无 terminal”，不是 timeout 终态；manifest 与 live gate 逐条断言该语义。 | 文档记录；不得写成 timeout terminal。 |

### 8.8 首轮 findings 的关闭状态

- F-8（lifecycle 过期断言）：**closed by FIX-01**（exit 0，138 live）。
- F-9（offline cargo）：**closed by FIX-03**（process_v25_live exit 0，2 cases）。
- F-2/F-3/F-7（诊断粒度/可观测性/首轮 R1-18 语义）：**F-7 已由 FIX-02 消除**（normal lane 现为真实 `succeeded`）；F-2/F-3 仍为 Info，不阻塞。
- F-1/F-4/F-5/F-6/F-10/F-11 保持原状态（Info/Residual）。

---

## 9. 最终 verdict 与提交决定（R1-FIX-04）

### 9.1 Verdict

- **Review verdict：`ACCEPT`。** 8 项检查全部 PASS；R1-01..R1-18 全 PASS（真实 PG 18.4 + 真实 `pgagent_wasm.execute_step`）；核心 16 条 + stage 13 条全部 exit 0；无 correctness FAIL、无放宽断言、无 fake/scratch-only lane、无冻结面改动。
- 残留风险见 closeout §9；其中 F-12（host library provisioning）、F-4（`run_stream_state` 无生产 writer）、F-5（A5-P grant）、F-6（全局 advisory lock 吞吐）、F-1/F-11（worker 未接线/预准入错误可结算）必须在后续 milestone 处理。

### 9.2 提交决定

- **GO / commit。** 条件已满足：计划 §5.5 的 15 条核心命令 + R1-04 追加 fixtures gate 全部 exit 0；stage 回归 13 条全部 exit 0；`dispatch_live` 18/18；`lifecycle` 138 live；`process_v25_live` exit 0；`negative` 无 NOT_IMPLEMENTED。
- 单里程碑提交信息：`v29: enforce durable S1 dispatch idempotency`；按路径逐项 `git add`（不使用 `-A`/`.`），`git push origin main`。
- 不入库：`.egm/`、`docs/plans/v29-g8-*`、`docs/plans/v29-hatchet-*`、`docs/reviews/v29-h5-moonbit-reclassification-draft-2026-12-27.md`、`v29/.scratch/**`。

**最终一句话：** R1 的核心承诺（同一授权身份在默认可执行路径最多一次真实 G5；重复请求只读已提交事实或 withheld；18/18 矩阵含 C17 全故障 + Rust/MoonBit committed lane）在真实 PG + 真实 G5 上成立，文档与证据一致，**ACCEPT / GO**。
