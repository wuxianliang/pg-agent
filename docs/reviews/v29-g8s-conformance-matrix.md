# V29 G8-S Conformance Matrix（S0 / S4-full / S6-final-only / S7）

- 日期：2026-12-31
- 基线：`main` = `9212a40e`；产品代码 = `9aaa0acb`
- 状态：**G8-S 收口矩阵**。本文件只登记已跑 gate、向量 verdict 与 residual；不是 G8-F、G9、G10 或生产启用。
- 证据格式：`argv` / `exit` / `cases` / `profile` / `applied_versions` / `probe`；两轮 clean 复现必须同候选。
- 计划与裁决：[G8-S 计划](../plans/v29-g8-s-implementation-plan-2026-12-31.md)、[authority addendum](v29-g8s-authority-addendum.md)、[retention addendum](v29-g8s-retention-addendum.md)、[deviation ledger](v29-g8s-deviation-ledger.md)。

---

## 1. 切片状态

| 切片 | 交付 | 状态 | 证据 |
|---|---|---|---|
| S0 | 锁图/ACL/R1-R2/CAS/wake/final-only + 编号真值 | complete | authority/retention addenda；F1-1…F1-7 表 |
| S1/S2 | step 29 + model writer | complete（首版） | `test_stream_model_append.py`；A3 483 entries |
| S3 | reader/cursor/retention | complete | `test_stream_cursor.py` 388 |
| S4-min | bounded long poll | complete（基线） | `test_g8_read_http.py` 300 |
| S4-full | shared poller/queue/wake/shutdown | complete | `test_stream_backpressure.py` 102；step 32 |
| S5 | terminal seal | complete | `test_stream_terminal.py` 272；A3 marker 504 |
| S6 | payload/sink + final-only | complete | `test_stream_payload.py` 127；`test_stream_provider.py` 76；step 33 |
| S7a | restore primitive | complete | `stream_restore_fixture.py` 1；cold-copy |
| S7b | faults/restore vectors | complete | `test_stream_faults.py` 35 vectors；`test_stream_restore.py` 28 |
| S7c | performance | complete | `test_stream_performance.py` 671 |
| S7d | closeout | this file + ledger + README | — |

---

## 2. 编号、profile 与冻结面

| 项 | 真值 | 证据 |
|---|---|---|
| catalog max / probe | 33 / 34 | `max(MIGRATION_CATALOG)`；`accept` stdout |
| `g8s-next` | `1..25,29,30,32,33` | `G8S_NEXT_REQUIRED_VERSIONS` |
| `g8-local-agent` | `g8s-next + 31` | `G8_LOCAL_AGENT_REQUIRED_VERSIONS` |
| step 17 pin | `e33d4136…` / 32832 | `stream_ddl_manifest.json` |
| step 22 pin | `ce171a67…` / 6150 | `G5H_R2_GUARDED_STEP_*` |
| step 29 pin | `4df7fa8a…` / 17742 | `G8S_MODEL_TEXT_STEP_*` |
| step 30 pin | `53f7adc0…` / 5308 | `G8S_TERMINAL_SEAL_STEP_*` |
| step 31 pin | `505ec736…` / 79536 | `G8S_NATIVE_SERVICE_STEP_*` |
| step 32 pin | `e3fff76e…` / 3360 | `G8S_STREAM_WAKE_STEP_*` |
| step 33 pin | `4f078e4b…` / 6857 | `G8S_MODEL_TEXT_FINAL_STEP_*` |

`test_stream_faults.py` 的 `G8S-TERM-006` 逐 step 重算上述 pin；`test_contracts.py` 复核 400 cases 的 static preflight。

---

## 3. 向量矩阵（Deep Plan §9）

| 向量 | verdict | 来源 gate | 关键断言 |
|---|---|---|---|
| G8S-APP-001 | PASS | `test_stream_faults.py` | 正常 entry 提交，event/entry/producer 各 +1 |
| G8S-APP-002 | PASS | `test_stream_faults.py` | 同 seq replay 零写 |
| G8S-APP-003 | PASS | `test_stream_faults.py` | 跳 seq `gap`，不消耗 allocator |
| G8S-APP-004 | PASS | `test_stream_append.py` | 并发同 producer |
| G8S-APP-005 | PASS | `test_stream_append.py` | 多 producer 独立顺序 |
| G8S-APP-006 | PASS | `test_stream_append.py` | event/entry 同事务 rollback |
| G8S-APP-007 | PASS | `test_stream_faults.py` | terminal 后 `sealed`，零写 |
| G8S-CUR-001 | PASS | `test_stream_cursor.py` | 订阅前回放 |
| G8S-CUR-002 | PASS | `test_stream_cursor.py` | cursor 身份不匹配拒绝 |
| G8S-CUR-003 | PASS | `test_stream_cursor.py` | 空页同快照 watermark |
| G8S-CUR-004 | PASS | `test_stream_cursor.py` | cursor expired/window |
| G8S-CUR-005 | PASS | `test_stream_cursor.py` | retention gap 拒绝 |
| G8S-CUR-006 | PASS | `test_stream_cursor.py` | principal 隔离 |
| G8S-CUR-007 | PASS | `test_stream_cursor.py` | payload digest mismatch |
| G8S-BP-001 | PASS | `test_stream_backpressure.py` | 慢 listener 断开 |
| G8S-BP-002 | PASS | `test_stream_backpressure.py` | 重连追平 |
| G8S-BP-003 | PASS | `test_stream_faults.py` | 丢 wake fallback <1s |
| G8S-BP-004 | PASS | `test_stream_faults.py` | 无 listener poller 退出 |
| G8S-BP-005 | PASS | `test_stream_faults.py` | shutdown 不阻塞、未读帧可枚举 |
| G8S-BP-006 | PASS | `test_stream_backpressure.py` | 控制事件不合并 |
| G8S-BP-007 | PASS | `test_stream_backpressure.py` | text delta 不改权威 entry |
| G8S-TERM-001 | PASS | `test_stream_faults.py` | marker 高水位 |
| G8S-TERM-002 | PASS | `test_stream_faults.py` | terminal 前 chunk 不丢 |
| G8S-TERM-003 | PASS | `test_stream_faults.py` | terminal 后零 append |
| G8S-TERM-004 | PASS | `test_stream_faults.py` | blocked 不 seal；cancelled seal |
| G8S-TERM-005 | PASS | `test_stream_model_append.py` | successor/stream 身份不串 |
| G8S-TERM-006 | PASS | `test_stream_faults.py` | 冻结 step pin 不变 |
| G8S-RR-001 | PASS | `test_stream_restore.py` | 同世代恢复后重读 |
| G8S-RR-002 | PASS (scoped) | `test_stream_restore.py` | cold-copy recovery point（同点快照）；PITR 不宣称，见 ledger residual |
| G8S-RR-003 | PASS | `test_stream_restore.py` | R2 截断 → `payload_unavailable`/quarantine，坏条目前正常 |
| G8S-SEC-001 | PASS | `test_stream_faults.py` | 伪造 binding generation 拒绝 |
| G8S-SEC-002 | PASS | `test_stream_faults.py` | event payload 不含正文 |
| G8S-SEC-003 | PASS | `test_stream_faults.py` | runtime/loader/PUBLIC ACL |
| G8S-SEC-004 | PASS | `test_stream_faults.py` | replay 不重发 |
| G8S-RESTORE-001 | PASS | `test_stream_restore.py` | cold-copy receipt：entries/marker/outcome 不变 |

---

## 4. 两轮 clean 复现

| 轮 | candidate | dirty digest | accept g8s | accept g8s-next | accept g8-local-agent | full gate set |
|---|---|---|---|---|---|---|
| 1 | `9212a40e` | code digest `275785af…`（tracked diff + 7 个新 code 文件；round JSON `b04c51e1…` 含当时 docs） | exit 0, probe 34 | exit 0, applied `…,32,33`, probe 34 | exit 0, applied `…,31,32,33`, probe 34 | all exit 0（见 §4.1） |
| 2 | `9212a40e` | code digest `275785af…`（tracked diff + 7 个新 code 文件；round JSON `b04c51e1…` 含当时 docs） | same | same | same | all exit 0（见 §4.1） |

完整 argv/cases/exit 见 round JSON（0600，gitignored）；本文件只留摘要，不记正文/key。

---

### 4.1 逐 gate cases（两轮相同）

| argv | exit | cases |
|---|---:|---:|
| `v29/tests/test_contracts.py` | 0 | 400 |
| `v29/tests/test_cordis_role_audit.py` | 0 | 4565 |
| `v29/tests/test_stream_registry.py` | 0 | 197 |
| `v29/tests/test_stream_append.py` | 0 | 789 |
| `v29/tests/test_stream_model_append.py` | 0 | 318 |
| `v29/tests/test_stream_terminal.py` | 0 | 272 |
| `v29/tests/test_stream_payload.py` | 0 | 127 |
| `v29/tests/test_stream_provider.py` | 0 | 76 |
| `v29/tests/test_stream_cursor.py` | 0 | 388 |
| `v29/tests/test_stream_backpressure.py` | 0 | 102 |
| `v29/tests/test_stream_faults.py` | 0 | 35 vectors |
| `v29/tests/test_stream_restore.py` | 0 | 28 |
| `v29/tests/test_stream_performance.py` | 0 | 671 |
| `v29/tests/test_g8_read_http.py` | 0 | 300 |
| `v29/tests/test_g8_joint.py` | 0 | 209 |

## 5. 关键证据

- **S4-full**：队列 64 帧、第 65 帧 `backpressure` 断开；共享 poller 一次 tick 服务 N listener；无 listener 线程退出；`close_all` 后 listener=0、未读帧可 drain；丢 100% wake 的 fallback <1s。
- **wake**：step 32 `run_stream_entries_wake` 在真实 append 后触发；`PostgresWakeSource` 收到 `v29_stream_entry`；trigger 的 `EXCEPTION WHEN others` 保证通知失败不 abort append。
- **final-only**：正常完整前缀 → `run_stream_model_final` 0 行；降级 run（1 chunk vs 最终 11 bytes）→ 1 行；reader `model_text_final/v1`/`replace` 与 terminal 同页；同 cursor 重读同帧。
- **restore**：`restore_method=cold_copy`，`restore_elapsed_ms≈622`，`entries_before=3/after=3`，`marker_unchanged=True`，截断 R2 后 `payload_unavailable`/quarantine，零 resend。
- **performance**：control p95 ≈1.1ms（<20），read 64 p95 ≈10.7ms（<30），wake p95 ≈1.2ms（<100），fallback ≈23.7ms（<1s），`env_noise_pct≈10.1%`（<20）。

---

## 6. 合法 not_run / residual

| 项 | 状态 | 原因 |
|---|---|---|
| 真实 provider 网络 / A3 重跑 | `not_run` | G8-S gate 离线；A3 已在 `9aaa0acb` 单独 PASS |
| 真实删除 / R4 reclamation | `not_run: deletion_disabled_by_design` | `DELETION_ENABLED=False` |
| PITR / 生产恢复点 | `not_run: pitr_unavailable` | cold-copy 不是 PITR；不宣称生产恢复 |
| `model-aware recovery promotion` | `not_run` | 台账 residual |
| `v29_exec` owner 控制字符准入 | `pre_existing_domain_residual` | 台账 residual |
| G8-F / G10 正式 Gate / G9 | `not_run` | 不在本轨 |
| 跨进程 wake | `out_of_scope_single_process` | 共同合同 §2 |

**判定**：G8-S 的 S0/S4-full/S6-final-only/S7 已按本矩阵收口；G8-F、G10 正式 Gate、G9、生产启用不在本判定内。
