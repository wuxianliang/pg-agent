# V29 G8-F Conformance Matrix（F1a / F1b / F2a / F2b / F3）

- 日期：2026-12-31
- 候选：**`33c58e1d`（`CC-G8F-002-01` 之后；历史候选 `997fb071` 的 `not_qualified` 保留在 §4、不改判）**
- 状态：**G8-F 参考冻结候选矩阵**。只登记已跑 gate、向量 verdict 与 residual；不是 G9、G10 正式 Gate，不表示生产启用。
- 证据代数：`argv` / `exit_code` / `cases` / `profile` / `applied_versions` / `probe_version` / 冻结 step 的 `interior_sha256`+`bytes`；`NOT_RUN` 不计 PASS、不计 cases。
- 执行计划：[G8-F 实现计划](../plans/v29-g8-f-implementation-plan-2026-12-31.md)（F0 实测记录见其 §1.6）。
- 上游交接：[G8-S matrix](v29-g8s-conformance-matrix.md)（`source=G8-S matrix` 的引用行不改号）、[G8-S deviation ledger](v29-g8s-deviation-ledger.md)、[authority addendum](v29-g8s-authority-addendum.md)、[retention addendum](v29-g8s-retention-addendum.md)。
- 偏差与残余：[v29-deviation-ledger.md](v29-deviation-ledger.md)。独立复核：[v29-final-review.md](v29-final-review.md)。

---

## 1. 切片状态

| 切片 | 交付 | 状态 | 证据 |
|---|---|---|---|
| F0 | 只读事实确认 + 计划 §1.6 回写 | complete | plan §1.6.1–§1.6.6；S-1…S-7、Q1/Q3/Q4/Q6、15 个冻结 step、18 个复用 gate 实测 |
| F1a | crash / concurrency 矩阵 | complete | `v29/tests/test_crash_matrix.py`；80 cases、12 executed vectors + 6 reuse rows |
| F1b | observer 隔离 | complete | `v29/tests/test_observer_isolation.py`；141 cases、6 vectors（g4v2 + g4 两个真实 scratch chain） |
| F2a | 安全 / 资源矩阵 | complete（4 条 NOT_RUN 子项） | `v29/tests/test_security_matrix.py`；62 cases、5 pass + 4 NOT_RUN 子项 + 8 reuse rows |
| F2b | 恢复矩阵 | complete | `v29/tests/test_restore.py`；159 cases、9 vectors（RR-001…007 + POS-001/002），`restore_method=cold_copy` |
| F3 | 独立复核与冻结 | 本文 + ledger + final-review + 两轮 clean | §4、§11 |

---

## 2. 证据规则与判定绑定

| 规则 | 内容 |
|---|---|
| 判定绑定 | `judgement.status` → `exit_code`：`pass→0`；`not_qualified→3`；`fail→1`；`blocked→2`（`test_harness_dispatch_live.py` 的既有形态）。本矩阵只接受 `exit_code=0` 的 gate 行计入 PASS。 |
| cases 下限 | 不得低于 F0 §1.6.4 与 G8-S matrix §4.1 记录：`test_g5_executor_trust_chain.py` 133、`budget` 264、`firewall` 221、`trust_chain_matrix --live` 92、`test_cordis_role_audit.py` 4565、`test_stream_append.py` 789、`cursor` 388、`terminal` 272、`payload` 127、`provider` 76、`performance` 671、`read_http` 300。 |
| 计数器真实性 | 所有判据字段来自真实自增点：`provider_sends`（gateway `send` 调用）、`native_sends`（`NativeGatewayStats`）、`settle_receipts`（`v29_exec.settle_receipts` 行数）、`start_calls`（`v29_cordis.requests.verb='start'`）、`attempts`（`sum(effects.attempt)`）、`entries`（`run_stream_entries` 行数）、`new_dispatches`（恢复前后 ready/dispatch 计数）。实例化检查：F1b 在重连窗口 delta=0 后执行一次真实写入使 `start_calls+1`，证明计数器是活的。 |
| 证据脱敏 | 公开文档只含状态/计数/digest/argv/字节数/耗时；原始日志 0600 + gitignored（`prompt-exports/`）。F2a 的 `F2-CRED-001` 对公开证据面做静态扫描（0 命中）。 |
| digest 语义 | `dirty_tree_digest` 在 clean 树上只覆盖 `git status --porcelain` 与 `git diff HEAD`，因此不同候选可能得到同一 digest；候选身份由 `candidate_sha` 绑定，digest 只用于证明两轮之间无工作树变化。 |
| 串行执行 | 两轮 clean 的 gate 逐条串行；`test_native_service_live.py` 在并行执行时曾出现一次假失败（当时单跑 118 cases 绿；`CC-G8F-002-01` 后为 125 cases），故两轮均串行并保留该事实（ledger `D-G8F-RUN-001`）。 |

---

## 3. 编号与冻结面（F0 实测）

| 项 | 真值 |
|---|---|
| catalog max / probe | **33 / 34** |
| `g8s-next` | `1..25,29,30,32,33` |
| `g8-local-agent` | `g8s-next ∪ {31}` |
| 保留洞 | `{6}`（永久） |
| 冻结 step | 14/17/18/19/20/21/22/23/25/26/27/28/29/30/31 的 interior sha256 与 bytes 全部等于模块 guard 常量（明细见 plan §1.6.3） |
| G8-F 自身 | 不新增 migration、不改 probe、不改任何冻结 step 字节 |

---

## 4. 两轮 clean 复现（同一候选）

**当前候选（`CC-G8F-002-01` 之后）**：`33c58e1de957787eb2a9d1edb26653d8d05ec0c6`。

| 轮 | candidate_sha | dirty_tree_digest | gate 数 | 全绿 | 失败 gate | 证据 |
|---|---|---|---:|---:|---|---|
| 1 | `33c58e1de957787eb2a9d1edb26653d8d05ec0c6` | `d802acdc064773cb5d36cf7cc512d34a879c4643dc28d5d4953fcf915912753d` | 37 | 37 | — | `prompt-exports/g8f-round1.json`（0600） |
| 2 | `33c58e1de957787eb2a9d1edb26653d8d05ec0c6` | `d802acdc064773cb5d36cf7cc512d34a879c4643dc28d5d4953fcf915912753d` | 37 | 37 | — | `prompt-exports/g8f-round2.json`（0600） |

**判据结果：成立。** 两轮 `candidate_sha` 与 `dirty_tree_digest` 相同，37/37 `exit_code=0`，`applied_versions` 等于 profile，`probe_version=34`。两轮之后的 `CC-G8F-002-01` closeout 提交为 **doc-only**（`git diff --name-only` 只含 `docs/**` 与 `v29/README.md`，不含测试或产品代码），该顺序已在 ledger `D-G8F-ROUND-001` 披露。

**历史候选（保留，不改判）**：`997fb071` 的两轮为 36/37，唯一失败 `test_native_service_live.py`（`B-G8F-002`），其 F3 判定为 `not_qualified`；该记录见 `prompt-exports/g8f-round{1,2}-invalid-*`/旧轮 JSON 与 [deviation ledger](v29-deviation-ledger.md) `D-G8F-LATE-001`，本节不覆盖。

### 4.1 逐 gate 结果（两轮，当前候选）

| gate | argv（前缀 `uv run --frozen python`） | round 1 | round 2 | cases |
|---|---|---:|---:|---:|
| `test_crash_matrix.py` | `v29/tests/test_crash_matrix.py` | 0 | 0 | 80 |
| `test_observer_isolation.py` | `v29/tests/test_observer_isolation.py` | 0 | 0 | 141 |
| `test_security_matrix.py` | `v29/tests/test_security_matrix.py` | 0 | 0 | 62 |
| `test_restore.py` | `v29/tests/test_restore.py` | 0 | 0 | 159 |
| `test_harness_crash.py` | `v29/tests/test_harness_crash.py` | 0 | 0 | 115 |
| `test_harness_dispatch_live.py` | `v29/tests/test_harness_dispatch_live.py` | 0 | 0 | 18 |
| `test_cordis_concurrency.py` | `v29/tests/test_cordis_concurrency.py` | 0 | 0 | 493 |
| `test_settlement_projection.py` | `v29/tests/test_settlement_projection.py` | 0 | 0 | 206 |
| `test_native_service_live.py` | `v29/tests/test_native_service_live.py` | 0 | 0 | 125 |
| `test_g8_joint.py` | `v29/tests/test_g8_joint.py` | 0 | 0 | 209 |
| `test_g8_read_http.py` | `v29/tests/test_g8_read_http.py` | 0 | 0 | 300 |
| `test_g8_model_adapter.py` | `v29/tests/test_g8_model_adapter.py` | 0 | 0 | 684 |
| `test_g3_process_security.py` | `v29/tests/test_g3_process_security.py` | 0 | 0 | 13 |
| `test_g3_sql_role_audit.py` | `v29/tests/test_g3_sql_role_audit.py` | 0 | 0 | 16 |
| `test_cordis_role_audit.py` | `v29/tests/test_cordis_role_audit.py` | 0 | 0 | 4565 |
| `test_g5_trust_chain_matrix.py` | `v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | 0 | 92 |
| `test_contracts.py` | `v29/tests/test_contracts.py` | 0 | 0 | 400 |
| `test_g5_executor_budget.py` | `v29/tests/test_g5_executor_budget.py` | 0 | 0 | 264 |
| `test_g5_executor_firewall.py` | `v29/tests/test_g5_executor_firewall.py` | 0 | 0 | 221 |
| `test_g5_executor_trust_chain.py` | `v29/tests/test_g5_executor_trust_chain.py` | 0 | 0 | 133 |
| `test_g5_role_audit.py` | `v29/tests/test_g5_role_audit.py --live` | 0 | 0 | 542 |
| `test_g5_executor_role_audit.py` | `v29/tests/test_g5_executor_role_audit.py` | 0 | 0 | 114 |
| `test_cleanup_debt.py` | `v29/tests/test_cleanup_debt.py` | 0 | 0 | 924 |
| `test_stream_registry.py` | `v29/tests/test_stream_registry.py` | 0 | 0 | 197 |
| `test_stream_append.py` | `v29/tests/test_stream_append.py` | 0 | 0 | 789 |
| `test_stream_model_append.py` | `v29/tests/test_stream_model_append.py` | 0 | 0 | 318 |
| `test_stream_terminal.py` | `v29/tests/test_stream_terminal.py` | 0 | 0 | 272 |
| `test_stream_payload.py` | `v29/tests/test_stream_payload.py` | 0 | 0 | 127 |
| `test_stream_provider.py` | `v29/tests/test_stream_provider.py` | 0 | 0 | 76 |
| `test_stream_cursor.py` | `v29/tests/test_stream_cursor.py` | 0 | 0 | 388 |
| `test_stream_backpressure.py` | `v29/tests/test_stream_backpressure.py` | 0 | 0 | 102 |
| `test_stream_faults.py` | `v29/tests/test_stream_faults.py` | 0 | 0 | 35 |
| `test_stream_restore.py` | `v29/tests/test_stream_restore.py` | 0 | 0 | 28 |
| `test_stream_performance.py` | `v29/tests/test_stream_performance.py` | 0 | 0 | 671 |
| `accept_g8s` | `-m v29.migrations accept --profile g8s` | 0 | 0 | 18 live |
| `accept_g8s_next` | `-m v29.migrations accept --profile g8s-next` | 0 | 0 | 18 live |
| `accept_g8_local_agent` | `-m v29.migrations accept --profile g8-local-agent` | 0 | 0 | 18 live |

### 4.2 `CC-G8F-002-01` 的重复验证（新候选之前）

| 项 | 值 |
|---|---|
| 50 次独立运行 | **50/50 exit 0**（`prompt-exports/g8f-cc50-50.json`，0600，749 s） |
| settle guard 触达 / 拒绝 | 50 / 50 |
| 目标 effect 成功结算 / 成功 outcome digest | 0 / 0 |
| `paused_slot != revoked_slot` | 0 |
| 首暂停 slot 分布 | `repo_read_file` 26、`repo_get_code_structure` 24（均 ≥10） |
| 修正 | F2+F1，单文件 `v29/tests/test_native_service_live.py`；patch `e31bb416…`，pre `f99e39b2…` → post `7c88afda…` |
## 5. F1a 向量（crash / concurrency / ACK / late）

`v29/tests/test_crash_matrix.py`：80 cases，12 条 executed vector + 6 条 reuse row。崩溃全部是真实进程死亡（`os._exit(17)`）在编号提交点。

| 向量 | 场景 | verdict | 关键机器值 |
|---|---|---|---|
| `F1-CR-001` | v25_model：claim/boundary 已提交、外呼前进程死亡 | PASS | `crash_commit_ordinal=1`、`child_exit_code=17`、`probe_status=absent`、`provider_sends=0`、`resends=0`、`new_attempts=0`、lease 阻止立即重领 |
| `F1-CR-002` | v25_model：已发送但结果未知、V25 facts 已提交、未投影即死亡 | PASS | `crash_commit_ordinal=2`、`probe_status=committed`、`provider_send_facts=1`（持久 V25 unknown 事实，**不是** gateway 计数）、`gateway_sends_in_window=0`、`status=unknown`、`debt=1`、`duplicate_receipts=0` |
| `F1-CR-003` | v25_model：确定结果已提交、投影未提交即死亡 | PASS | `probe_status=committed`、`projection=committed+replay`、`driver_settle_calls=0`、`duplicate_receipts=0` |
| `F1-CR-006` | stream：R2 字节已落盘、append 未提交即死亡 | PASS | `entries_delta=0`、`orphan_bytes=11`（只记录不回收）、同 digest 重写通过、异字节拒绝 |
| `F1-CR-008` | stream：append 已提交、reader 未读即死亡 | PASS | `entries_delta=1`、同请求 `replay`、`terminal=False`（本向量不涉及 terminal） |
| `F1-CONC-001` | 同 request key 两次 start | PASS | 同 `run_id`、`duplicate_runs=0`、`requests_delta=0` |
| `F1-CONC-002` | 两连接争同一 effect 的 claim/boundary | PASS | 恰好 1 个赢家、`attempts` +1、`duplicate_effects=0` |
| `F1-CONC-003` | 两 writer 投影同一 claim | PASS | `committed` + `replay`、投影收据恰好 1 张、`duplicate_receipts=0` |
| `F1-CONC-005` | 负例：缺 ToolResultRecord 的"成功"、stale claim | PASS | `not_run: tool_result_record_absent`、`stale_claim` 拒绝、`fake_success=0` |
| `F1-ACK-001` | settle 已提交、ACK 丢失 | PASS | 原身份重读 `replay`、`settle_receipts_delta=0`、无第二张投影收据 |
| `F1-ACK-002` | stream append ACK 丢失 | PASS | 同字节 `replay`、`entries_delta=0` |
| `F1-LATE-003` | 迟到第二份结算事实 | PASS | 不应用（`refused/not_run/replay`）、`outcome_digest` 不变、`duplicate_receipts=0` |
| `F1-CR-004` | native：子进程已收帧未回包即崩溃 | reuse | `test_native_service_live.py`（当前候选 125 cases；修正前 118）：无 success receipt、无 resend |
| `F1-CR-005` | native：dispatch 已提交、send 前撤销 | reuse | 同上：release confirmed、`native_sends=0` |
| `F1-CR-007` | stream：seal 已提交、reader 未读 | reuse | `test_stream_terminal.py`（272）+ `test_harness_crash.py` CR-10（115）：marker 不变、零 post-terminal append |
| `F1-CONC-004` | observer 连接尝试 DML | reuse | `test_cordis_role_audit.py`（4565）+ F1b：42501 且快照差分空 |
| `F1-LATE-001` | native 迟到响应（撤销后放行缓存响应） | **PASS（当前候选 `33c58e1d`）** | `test_native_service_live.py` 125 cases、两轮 `exit 0`；`CC-G8F-002-01` 后：目标 effect 必须存在、`status != succeeded`、`outcome_digest IS NULL`、目标 `_settle` 尝试全部被拒、目标无成功 receipt；50 次独立验证 `guard_reached=50`、`target_settle_committed=0`、`slot_mismatch=0` |
| `F1-LATE-001`（历史候选 `997fb071`） | 同上，修正前 | **reuse (narrow, not PASS)** | 旧断言 `all(tool_call != 'succeeded')` 与 fixture 的两个 tool_calls 冲突（成功的是另一 effect `9a4d9804…`），聚合 gate 两轮 `exit=1`；产品谓词 25/25 成立。见 ledger `D-G8F-LATE-001` |
| `F1-LATE-002` | model 迟到 unknown audit | reuse | `test_harness_crash.py` CR-10：events-only，不推进 stream/producer 水位 |

---

## 6. F1b 向量（observer 隔离）

`v29/tests/test_observer_isolation.py`：141 cases，两个真实 scratch chain（`g4v2` 主链 + 精确 `g4` 用于 dispose/lifecycle 对照）。

| 向量 | 场景 | verdict | 关键机器值 |
|---|---|---|---|
| `F1-OBS-001` | observer 角色与权限 | PASS | `v29_readonly` 唯一 membership、与 writer 不同 role id、5 张 `DRIVER_TABLES` 仅 SELECT、`OBSERVER_DISALLOWED_PRIVILEGES` 18 项全 false |
| `F1-OBS-002` | 只读重读零写 | PASS | 4 类只读（`driver.observe`、keyset 分页、count/watermark、projection 只读）包裹 `assert_zero_write`，diff 空 |
| `F1-OBS-003` | observer 不可 drive | PASS | 5 表 × 3 DML + `advance`/`advance_v2` 全 42501；`SqlCordisDriverPort(observer, …)` 构造被拒（`authority_unavailable`）；失败后 diff 仍空 |
| `F1-OBS-004` | 断线重连计数 | PASS | 新 observer LOGIN 重连，`start_calls`/`attempts`/obligations/`settle_receipts`/`cancels` delta=0；随后真实写入使 `start_calls+1` 证明计数是活的 |
| `F1-OBS-005` | N=5 次只读重读 | PASS | 五次结果与首轮逐项相同，快照 diff 空 |
| `F1-OBS-006` | 受限 seam 记录 | PASS | `CordisDisposeDriver`/`CordisLifecycleDriver` 拒绝 duck-typed 替身（精确类型）；真实 `v29_runtime`/`v29_readonly` 构造成功；`run_once(scanner=<替身>)` 只读可用；g4v2 观察者不在 `OBSERVER_PROFILE_CHAINS`（g2/g4）这一限制被显式记录 |

---

## 7. F2a 向量（安全 / 资源）

`v29/tests/test_security_matrix.py`：62 cases，5 pass + 4 NOT_RUN 子项（`F2-SEC-002`、`F2-SEC-003N`、`F2-RES-005T`、`F2-RES-005R`，均 `cases=0`）+ 8 reuse。

| 向量 | 场景 | verdict | 关键机器值 |
|---|---|---|---|
| `F2-SEC-001` | 信任根 11 个编号场景 | PASS | 6 个拒绝码 + `PermissionError` 逐条命中（本 gate 重跑 13 checks） |
| `F2-SEC-002` | admission 通过后替换目标（使用点窗口） | **NOT_RUN** | `reason=use_point_not_observable`、`cases=0`；Python 只导出一次性 `admit()`，`open_admitted` 无调用者，真实启动路径 `admit_launch_path` 无 Python 观测面；per-call 重新判定仅作补充证据，不计 PASS |
| `F2-SEC-003` | 权限位 / 所有权（Python 准入面） | PASS | `0o600/0o640/0o644/0o700/0o750/0o755` 通过；`0o602/0o606/0o620/0o660/0o666/0o777` 拒绝；wrong owner → `wrong_owner`；**实测语义是 0o022（group/world 写）门，不是"必须 0600/0700"**（见 ledger `D-G8F-SEC-003`） |
| `F2-SEC-003N` | native artifact / launch 路径准入 | **NOT_RUN** | `reason=launch_admission_not_exposed_to_python`、`cases=0`：`admit_launch_path` 无 Python 绑定，不计入 SEC-003 的 PASS |
| `F2-CRED-001` | 凭据/推理/续传 token 不泄漏 | PASS | 公开证据面 14 个文件扫描 0 命中（round 时；closeout 新增 final-review 后为 15）；tracked 集合无 key 类文件；子进程 env 为 `{LANG,PATH,PYTHONIOENCODING}` allowlist；本轨证据（`f0-gates/**`、`oracle-chat-2026-12-31-*`、`g8f-round*`）0600 + gitignored |
| `F2-RES-005` | agent-loop 级预算（steps） | PASS | `max_steps ∈ {1,2,5}` 精确约束步数/发送/结算；`terminal=False`、`status=running`（耗尽预算不伪造成功）；与 wasm step 级预算分离（引用 `F2-RES-001`） |
| `F2-RES-005T` | token / wall-clock run 预算 | **NOT_RUN** | `reason=token_and_wall_clock_budget_absent`、`cases=0`：本 profile 只有 `budget={"steps":N}` |
| `F2-RES-005R` | 预算耗尽的 `stop_recovery` 标记 | **NOT_RUN** | `reason=loop_budget_stop_recovery_not_emitted`、`cases=0`：worker 到 `max_steps` 直接停，不写该标记 |
| `F2-RES-007` | 截断 CAS 字节 | PASS | 截断后 `PayloadIntegrityError` fail-closed，零部分字节、零合成正文、零重发；stream 级引用 `G8S-RR-003`/`G8S-RESTORE-001` |
| `F2-SEC-004` | 伪造 principal / run / generation / binding | reuse | `test_g8_read_http.py`（300）：拒绝且零 drive |
| `F2-SEC-005` | role 越权回归 | reuse | `test_cordis_role_audit.py` 4565、`test_g5_role_audit.py --live` 542、`test_g5_executor_role_audit.py` 114、`test_g3_sql_role_audit.py` |
| `F2-SEC-006` | provider URL/重定向/模型 ID | reuse | `test_g8_model_adapter.py`（684，`not_run=0`） |
| `F2-RES-001` | wasm 六项硬预算 | reuse | `test_g5_executor_budget.py`（264） |
| `F2-RES-002` | trap/cancel/rollback/FATAL | reuse | `test_g5_executor_firewall.py`（221） |
| `F2-RES-003` | pre-guest 信任链 | reuse | `test_g5_executor_trust_chain.py`（133） |
| `F2-RES-004` | 信任链矩阵（live） | reuse | `test_g5_trust_chain_matrix.py --live`（92） |
| `F2-RES-006` | 收殓失败 → debt | reuse | `test_cleanup_debt.py`（924）+ `test_native_service_live.py`（当前候选 125；修正前 118） |

---

## 8. F2b 向量（恢复）

`v29/tests/test_restore.py`：159 cases、9 vectors。编号沿用 `v29-retention-restore.md` §5，**不改号**；`restore_method=cold_copy`、`pitr=not_run: pitr_unavailable`；执行顺序按真实 drill 依赖排列（RR-002 → RR-001 → POS-001 → RR-007 → RR-006 → RR-005 → POS-002 → RR-003 → RR-004）。

| 向量 | 场景 | verdict | 关键机器值 |
|---|---|---|---|
| `RR-002` | PG 同点 cold-copy 恢复（scoped） | PASS (scoped) | `pg_is_in_recovery()=false`；entries 3→3、marker/run_status/outcome 全保留；`not_sent_claims=0`；epoch 未记录 → `dispatch_open=false`；`missing effect rows=0`。**未测**更旧时间点（`not_run: pitr_unavailable`）与真实缺行（`not_run: no_missing_row_constructed`） |
| `RR-001` | 同世代 crash 后重读 | PASS | 同 cursor 重读 0 entry 落在 terminal marker；真实 boundary 分类：无 boundary → `same_generation_retryable`，有 boundary（attempt=2 而 producer generation=1）→ `unknown_quarantine`；分类器从不产出 not_sent；entries 3→3 |
| `F2-RR-POS-001` | 同 generation 正确重读（正例） | PASS | `entries_delta=0`、`new_attempts=0`、producer watermark 不变、cursor token 字节相同 |
| `RR-007` | projection 丢失 | PASS | `v29_obs` 四张投影表对本 run 0 行、`run_stream_model_final` 0 行；用 entries+events+store 精确字节重建文本 == 原文；DELETE 后 read/cursor/marker 不变；`SQL_STREAM_PAGE` 不含 `v29_obs` |
| `RR-006` | restore epoch 未完成 | PASS | 真实 pending（owner_generation、dispatch_classification）→ `dispatch_open=false`；operator status 暴露 `pending`/epoch id/`recorded=false`；PG/watermark/CAS 三项真实为真 |
| `RR-005` | owner generation 不连续 | PASS | 真实 reclaim attempt 1→2；恢复后 effect attempt=2 而 producer generation=1 → dispatch 关闭；旧 generation append 被拒（conflict，0 新增 entry/watermark 不动）；新 generation 显式接管后 producer 记 `(2,2)`、pending 清零、`append_delta=1` |
| `F2-RR-POS-002` | 可信根 + 五项对账后才 reopen（正例） | PASS | trusted-root digest 稳定 + 五项全真 → `dispatch_open=true`（顶层 `dispatch_open_at_reopen=true`） |
| `RR-003` | JSONL/stream 高水位断档（截断 R2） | PASS | 仅返回前 1 条，`stop_reason=payload_unavailable`（∈`STOP_REASONS`；并断言 `{payload_unavailable,payload_quarantine} ⊆ STOP_REASONS`）；cursor 停在最后好条目、零合成、0 append/0 attempt；CAS item false → dispatch 重新关闭；修复字节后 3 条原样读回 |
| `RR-004` | stream CAS 缺字节（scoped） | PASS (scoped) | 返回前 2 条 + `payload_unavailable`；effects 行完全不变（status=succeeded、outcome/outcome_digest/文本保留）；追加 1 条 open debt（delivery / payload_unavailable / 绑定 published effect），reader `debt_summary.delivery=1`；0 resend、0 新 dispatch/effect。**未测**外部响应字节 CAS（`not_run: external_response_cas_not_exercised`）；debt 由 drill operator INSERT，非生产 writer seam |

**判据来源**：`entries/marker/effects/debt/dispatch` 全部来自 `run_stream_state|entries|events|producers|effects|debts` 的 SQL；`restore_method`/耗时来自 `ColdCopyRestore.drill()`；`new_dispatches` = effects `ready|claimed` 计数差；`resends` = attempts 差；`quarantine_count` = 该 run open 且 reason 属 quarantine 的 debt 数 + 本次 read 是否停在 quarantine（JSON 内含 `quarantine_count_rule`）。`dispatch_open_final=false` 是 RR-003/004 在正例 reopen 后故意破坏字节、新 epoch 因 CAS 失败保持关闭的 fail-closed 表现，不是回归。

---

## 9. G8-S 引用行（`source=G8-S matrix`，不改号）

G8-F **不重跑** G8-S 的向量；它们的编号、verdict 与 cases 仍以 [G8-S matrix](v29-g8s-conformance-matrix.md) 为准，本表只登记 F 消费了哪些行。

| G8-S 组 | 行数 | verdict（G8-S） | F 的消费点 |
|---|---:|---|---|
| `G8S-APP-001..007` | 7 | PASS | F1a stream 提交/回滚基线 |
| `G8S-CUR-001..007` | 7 | PASS | F1b/§5.2 只读重读与水位 |
| `G8S-BP-001..007` | 7 | PASS | F2a 丢 wake/背压行（`wake` 已裁决为 step 32 trigger） |
| `G8S-TERM-001..006` | 6 | PASS | F1a `F1-CR-007` 引用；seal 高水位 |
| `G8S-RR-001..003` | 3 | PASS（RR-002 为 scoped cold-copy） | F2b 的 RR 映射；`G8S-RR-003` 被 `F2-RES-007` 引用 |
| `G8S-SEC-001..004` | 4 | PASS | F2a 的 `G8S-SEC-*` 引用行 |
| `G8S-RESTORE-001` | 1 | PASS | F2b 的收据格式与 `restore_method=cold_copy` |
| 合计 | **35** | | 不重编号、不改 verdict |

---

## 10. 合法 not_run / residual

| 项 | reason | 依据 |
|---|---|---|
| 使用点替换窗口（TOCTOU） | `use_point_not_observable` | `F2-SEC-002`；Oracle 裁决 `799e3781…` |
| PITR / 生产恢复点 | `pitr_unavailable` | `ScratchCluster` 无 basebackup/archive；继承 `D-G8S-RESTORE-002` |
| 真实删除 / R4 reclamation | `deletion_disabled_by_design` | `retention.py:40`、`:127` |
| 通用 durable execution 增强（A1/A2/A4/A6） | `deferred_by_roadmap_s5` | 路线图 §5 延期声明 |
| patch marker / app_version / 跨版本恢复（A3/A4） | `deferred_by_roadmap_s5` | 同上 |
| 自动接管 / recovery budget | `deferred_by_roadmap_s5` | 同上 |
| 签名 / notarisation / sandbox / cross-UID / network deny / preemptive deadline | `out_of_n2_scope` | A3 复核 §6 |
| 多租户敌对代码 | `not_in_scope` | 主设计 §15 |
| G9 / G10 正式 Gate / 生产启用 | `not_in_scope` | 台账 §5 |
| `model-aware recovery promotion` | `not_implemented` | 台账 §1 residual |
| `v29_exec` owner 控制字符准入 | `pre_existing_domain_residual` | 台账 §1 |
| 跨进程 wake | `out_of_scope_single_process` | 共同合同 §2 |
| dispose/lifecycle 只读观察者仅 g2/g4 链 | residual（见 ledger `D-G8F-OBS-002`） | `sql_query_port.py:97-100` 精确链表 |
| restore epoch 生产持久化 | residual（见 ledger `D-G8F-RESTORE-001`） | `restore_epoch_record_check` 只回 `{recorded:true}`、不写表（`exec/schema_v2.sql:496-524`）；F2b 的 dispatch 门是 gate 内状态机 |
| `NativeGatewayStats.resends` 无自增点 | pre-existing dead counter，不作判据 | ledger `D-G8F-EVID-002` |
| native artifact / launch 路径准入 | `launch_admission_not_exposed_to_python` | `F2-SEC-003N` |
| token / wall-clock run 预算 | `token_and_wall_clock_budget_absent` | `F2-RES-005T` |
| 预算耗尽的 `stop_recovery` 标记 | `loop_budget_stop_recovery_not_emitted` | `F2-RES-005R` |
| 更旧时间点恢复 / 真实缺行 | `pitr_unavailable` / `no_missing_row_constructed` | `RR-002`（scoped） |
| 外部响应字节 CAS | `external_response_cas_not_exercised` | `RR-004`（scoped） |

---

## 11. 判定

- **G8-F：PASS（reference freeze，候选 `33c58e1d`）**。`CC-G8F-002-01` 修正后，37/37 required gate 两轮全绿（§4）；F1a（80）、F1b（141）、F2a（62）、F2b（159）四片全部 `exit 0`；`test_native_service_live.py` 由 118 → 125 cases（新增目标身份与 guard 路径断言），50 次独立验证 50/50。
- **历史判定保留**：候选 `997fb071` 的 `not_qualified`（`B-G8F-002`）仍然有效，不追溯改判；本节只对新候选重新裁定。
- `B-G8F-001`（`F2-CRED-001` 证据权限）已闭合；`B-G8F-002` 在 `CC-G8F-002-01` 下闭合（`FIX_VERIFIED_PENDING_CLEAN` → 本候选两轮 clean 通过）。
- `NOT_RUN` 行（`F2-SEC-002`、`F2-SEC-003N`、`F2-RES-005T/R`、RR-002/RR-004 的 scoped 半边、PITR）仍不计 PASS、不计 cases。
- G8-F 不改变 G8-S 的 35 行 verdict；不覆盖 G9/G10 或生产启用。
