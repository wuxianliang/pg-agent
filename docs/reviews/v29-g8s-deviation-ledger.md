# V29 G8-S Deviation Ledger（S0 / S4-full / S6-final-only / S7）

- 日期：2026-12-31
- 基线：`main` = `9212a40e`；产品代码 = `9aaa0acb`
- 状态：G8-S 收口偏差台账。只记录本轨的偏差、residual 与 not_run；不改变 G8-F/G10/G9 分母。
- 对应矩阵：[v29-g8s-conformance-matrix.md](v29-g8s-conformance-matrix.md)；裁决：[authority](v29-g8s-authority-addendum.md)、[retention](v29-g8s-retention-addendum.md)。

---

## 1. 偏差与裁决

| ID | 类别 | 内容 | 处置 | 状态 |
|---|---|---|---|---|
| D-G8S-PLAN-001 | doc | W1 按 r4 修 6 个 minor + 写两份 addendum；计划从 699 行 `d6979e4c…` 变为 702 行 `5137d699…` | 只改 r4 minor/图/行号/文案，不重写波次/分母；新 sha 记录在 addendum §9.2 | closed |
| D-G8S-WAKE-001 | design | wake 采用 additive `pg_notify` trigger（step 32），不是进程内 hub | Q1 scratch probe + `accept` + `test_stream_backpressure` 验证；trigger 只发 hint、异常 fail-open、无 advisory/行锁；fallback poll 保留 | closed |
| D-G8S-WAKE-002 | test | `test_stream_cursor.py` 的 S4-min 静态 guard 原断言“subscriptions 无 LISTEN”，与 S4-full 冲突 | 改为 reader 禁 LISTEN/NOTIFY；subscriptions 允许专用 `LISTEN`，仍禁 publish/写 SQL/advisory/行锁；cases 382→388 | closed |
| D-G8S-FINAL-001 | design | final-only 不新增 sink intent 行；step 33 在 terminal commit 时以“committed prefix byte sum < 真实 final text bytes”派生替换事实 | 保持同事务、不存第二份全文、不新增 entry/seq；正常完整前缀 0 行；provider 76 cases 实跑 | closed |
| D-G8S-FINAL-002 | design | step 33 使用 **deferred constraint trigger**：`validate_and_apply_delta` 先 `run_seal` 后更新 effect outcome，普通 AFTER trigger 看不到 succeeded effect | deferred trigger 在 commit 时同事务读 effect 并插入 fact；`accept`/provider/restore 验证 | closed |
| D-G8S-RESTORE-001 | test | RR-003 截断 R2 经 `ImmutableByteStore` 先报 digest mismatch，reader 记为 `payload_unavailable`，不是 `payload_quarantine` | 两者都是 `STOP_REASONS`；`test_stream_restore.py` 接受 `payload_unavailable|payload_quarantine`，矩阵记录实际 reason；坏条目前正常、零重发 | closed (minor) |
| D-G8S-RESTORE-002 | scope | RR-002 使用 cold-copy **同点快照**，未单独构造更旧 PG 时间点/PITR | 矩阵把 RR-002 记 cold-copy recovery point；PITR/生产恢复点仍 `not_run: pitr_unavailable`，不宣称已验 | residual (minor) |
| D-G8S-PERF-001 | test | W2a 的 writer p95 是 synthetic（无 DB） | W4 `test_stream_performance.py` 用真实 `append_model_text` 重测：control p95≈1.1ms、read p95≈10.7ms、wake p95≈1.2ms、noise≈10.1% | closed |
| D-G8S-COUNT-001 | test | provider 57→76（final-only 实跑）；cursor 382→388（静态 guard 新增 6 checks）；faults 35 vectors；restore 28；performance 671 | 矩阵/台账按新 cases 记录，不把旧基线当回归失败 | closed |
| D-G8S-DOC-001 | doc | 主设计 §13.4.1 指针句、路线图 §3、D.5 的漂移句在 W1 就地修订 | 逐处记录在 authority addendum §7.4；未覆盖其他段落 | closed |

---

## 2. 实跑 gate（两轮摘要）

| argv（`uv run --frozen python`） | exit | cases / 结果 | 备注 |
|---|---:|---|---|
| `-m v29.migrations accept --profile g8s` | 0 | applied `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,25`，probe 34 | 旧 profile 回归 |
| `-m v29.migrations accept --profile g8s-next` | 0 | applied `…,29,30,32,33`，probe 34 | 两轮 |
| `-m v29.migrations accept --profile g8-local-agent` | 0 | applied `…,31,32,33`，probe 34 | 两轮 |
| `v29/tests/test_contracts.py` | 0 | 400 | `static_preflight=pass`、`migration_accept=pass_green` |
| `v29/tests/test_cordis_role_audit.py` | 0 | 4565 | G2 ACL 基线；不覆盖 stream step |
| `v29/tests/test_stream_registry.py` | 0 | 197 | step 17 ACL |
| `v29/tests/test_stream_append.py` | 0 | 789 | APP 组合/rollback |
| `v29/tests/test_stream_model_append.py` | 0 | 318 | step 29；max 33 |
| `v29/tests/test_stream_terminal.py` | 0 | 272 | step 30 + step 33 trigger inventory |
| `v29/tests/test_stream_payload.py` | 0 | 127 | R2/sink |
| `v29/tests/test_stream_provider.py` | 0 | 76 | final-only 实跑；无 `not_run` |
| `v29/tests/test_stream_cursor.py` | 0 | 388 | reader/watermark/quarantine |
| `v29/tests/test_stream_backpressure.py` | 0 | 102 | S4-full |
| `v29/tests/test_stream_faults.py` | 0 | 35 vectors | §9 矩阵 |
| `v29/tests/test_stream_restore.py` | 0 | 28 | cold-copy + RR-003 |
| `v29/tests/test_stream_performance.py` | 0 | 671 | real DB p50/p95/p99 |
| `v29/tests/test_g8_read_http.py` | 0 | 300 | 断线零 drive |
| `v29/tests/test_g8_joint.py` | 0 | 209 | g8-local tail 33 |

两轮完整 `argv`/`exit`/`cases` 见 `prompt-exports/g8s-w5-round{1,2}.json`（0600，gitignored）；本文件只留摘要。

---

## 3. Residual / not_run

| 项 | 状态 | 依据 |
|---|---|---|
| 真实删除 / R4 reclamation | `not_run: deletion_disabled_by_design` | `retention.py:40`；计划 §9 |
| PITR / 生产恢复点 | `not_run: pitr_unavailable` | cold-copy 不是 PITR；不宣称生产恢复 |
| 真实 provider 网络 / A3 重跑 | `not_run` | G8-S gate 离线；A3 已在 `9aaa0acb` 单独 PASS |
| `model-aware recovery promotion` | `not_run` | 台账 §1 residual |
| `v29_exec` owner 控制字符准入 | `pre_existing_domain_residual` | 台账 §1 |
| 跨进程 wake | `out_of_scope_single_process` | 共同合同 §2 |
| G8-F / G10 正式 Gate / G9 | `not_run` | 本轨不覆盖 |
| RR-002 更旧时间点 | `residual (minor)` | 同点 cold-copy；不宣称 PITR |

---

## 4. 判定

- 无 blocker/major 未闭合；`D-G8S-RESTORE-002` 是已披露 minor residual（不把 cold-copy 当 PITR）。
- G8-S 的 S0/S4-full/S6-final-only/S7 已按矩阵收口；G8-F/G10/G9/生产启用不在本判定内。
- 本台账不替代 G8-F 的 crash/concurrency/security/freeze 矩阵；F1/F2 仍须按 G8-F 计划消费本矩阵的向量编号与证据格式。
