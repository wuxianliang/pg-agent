# v26 W4 infra-repair closeout

日期：2026-12-06 · outcome_class：**GREEN-SPIKE-ONLY** · authoritative gate consumed：**true, exactly once in this infra-repair cycle** · 性质：owner-authorized targeted harness/evidence repair closeout；不是生产批准、不是生产语义证明、不是范围扩张授权

## 1. Final decision

W4 authoritative gate 的当前机器状态是 **green spike-only**：

- 唯一 full gate 已按 `docs/plans/v26-w4-infra-repair-plan-2026-12-06.md` §8 恰好运行一次，exit code 0，stdout `RESULT PASS`；
- summary/handoff/harness-log/index 均写出，evidence write errors 为 0，schema errors 为空，top-level `infrastructure_errors` 为空；
- `inverse-error-lock-retention` 的 COMMIT 与 ROLLBACK 系列均恢复为 10/10 valid、0 invalid、0 infrastructure、complete；
- 三个曾由 infrastructure timeout 造成的 unexpected missing（相对历史 red run `w4-20261205T140531Z-72855x495000` 与 RED-INFRA run `w4-20261205T165849Z-78643x235000`）已消失；当前 unexpected missing 为 0；
- 当前 gate emitted missing cells 只剩 9 个 preauthorized missing，未关闭、未收窄。

此结论**仅**适用于 v26 W4 spike schema、scratch PostgreSQL、命名角色、受控 fixture 与显式调度。它不是生产批准，不证明生产锁/逆账本语义，不授权生产 schema/API、角色/GRANT/RLS、完整 RetirementTx/CompensationSpan、外部补偿、owner repair/isolation/degraded close、retention/GC、完整普通观察隔离、PinC/relied guard 或生产启用，也不授权 W5 之外的任何范围扩张。

本 closeout 不启动 W5。W5 是否可启动只能按 `v26/w4/handoff/w4-to-w5.json` 与 owner 后续书面授权裁定；本文不擅自表述为 W5 已启动。

历史 red/RED-INFRA 事实仍是真实过程证据；本文件追加的是 2026-12-06 infra-repair cycle 的最终后续状态。matrix/ledger/README 中的历史小节只增加“历史/superseded/当时”等上下文标注，不改写当时机器结果。`docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md` 按本 writer 约束未被修改，仍保留其 RED-INFRA 历史结论；本 closeout 是当前状态的后续权威指针。

## 2. 提交前写域说明（不是提交授权）

本 closeout writer 的写域严格限于以下 4 个文档：

1. 新建 `docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`；
2. 更新 `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md`；
3. 更新 `docs/reviews/v26-w4-deviation-ledger-2026-12-05.md`；
4. 更新 `v26/w4/README.md`。

本 closeout writer 未修改源码、SQL、fixtures、contracts、designs、evidence、handoff JSON、`prompt-exports/`、`uv.lock`、`pyproject.toml`、其他 W 目录或 `docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md`；未运行 full gate 或窄测试；未 `git add`、未 commit、未 push。

若 owner 后续决定提交，必须按仓库根 `AGENTS.md` 重新检查工作区并按路径逐项暂存；不得把任务前已有 dirty/untracked 文件、无关 W 目录、密钥样文件或本 writer 写域外内容卷入同一提交。

## 3. Repair scope actually closed

权威授权与计划：`docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md` 授权 Investigate → Deep Plan → Orchestrate 的 iterate-until-green 周期，且明确不允许启动 W5、不允许修改 contracts 或既有设计语义；`docs/plans/v26-w4-infra-repair-plan-2026-12-06.md` 是本 cycle 的 targeted repair plan。该后续授权覆盖此前 red cycle 的停止/W9 路径，仅覆盖本 cycle 的 R1/R2 修复与一次 full gate，不构成其他范围扩张。本 cycle 的修复对象是已确认的 client-mediated ordering/infrastructure evidence 问题；根因未重新调查，SQL/锁语义/contracts 未修改，`TimingPolicy` 数值未调整，其他 schedule 的并发语义未修改。

### 3.1 R1 diff 摘要 — ordering repair

`v26/w4/harness/concurrency.py` 的 R1 变更摘要：

- 新增 authority-specific atomic B→A / P→B barrier：B 必须先在 singleton authority tuple queue 上形成可证位置，之后才 dispatch P；P 必须被观察到排在 B 之后。这里 atomic 的含义是“同一条 observer statement 返回的同一 evidence object 内同时满足相关条件”，不是物理同一瞬时；
- B/P ordering 与 window sampling 共用同一个 deadline，不重置、不延长既有 `edge_timeout_s`；
- release A 前新增 atomic window re-check：至少一个 window sample 必须同时满足 B→A 与 P→B predicate；不能只复用松散 edge bit 或跨 sample 拼接；
- 新增 `InfrastructureOrderingError`，ordering/barrier/pre-release 失败分类为 infrastructure，不进入 invalid-timing retry；
- 任一前置条件不满足时不 release A，并在 close/cancel 前捕获 failure diagnostic；
- 新增 bounded observer snapshot，用既有 libpq async primitives 采集失败现场；不修改 observer session state；
- 只在 inverse schedule 接入上述控制流；未改 SQL、`TimingPolicy` 或其他 schedule。

### 3.2 R2 diff 摘要 — failure-evidence persistence repair

R2 变更摘要：

- `v26/w4/harness/matrix.py` 增加 `attempt_kind="infrastructure_error"` vocabulary；valid counting 未放宽，infrastructure 文档不计 valid/invalid timing；
- `v26/w4/harness/checks.py` 消费 stopped series 的 `infrastructure_errors` bucket：真正 infra result 持久化为独立 W4-02 diagnostic document，`execution_observed=false`、无 pass cell、不计 valid；同 bucket deterministic result 保持 truthful `attempt_kind="valid"` / deterministic 标签，也不计 valid、不误标 infra；
- diagnostic document 保留 pre-close actors、failure diagnostic、可得的 lock/window/ordering samples 与 empty-shape observation，不伪造缺失字段；
- `v26/w4/run_checks.py` 提取 `write_iteration_documents()`；只有 `write_iteration()` 真实成功写盘后，才把 digest→relative path 登记进 result location mapping；
- `summarize_schedule_result()` 不再写虚假常量位置：无真实写盘路径时保持 `full_result_location=None` 与明确 missing reason；真实写盘后使用相对于 run dir 的路径。

## 4. Narrow tests T1–T5

默认命令两次完整运行均为：

```bash
uv run --frozen python v26/w4/repair/inverse_error_ordering_evidence_pin.py
```

| run | artifact / log | exit code | per-test stdout | overall |
|---|---|---:|---|---|
| lane run | `prompt-exports/v26-w4-repair-test-output-20261205T202146Z-48953/inverse-error-ordering-evidence-pin.json` | 0 | T1 PASS、T2 PASS、T3 PASS、T4 PASS、T5 PASS | `RESULT PASS`；总耗时 65.571s |
| orchestrator verification | artifact `prompt-exports/v26-w4-repair-test-output-20261205T202458Z-51602/inverse-error-ordering-evidence-pin.json`；stdout log `prompt-exports/v26-w4-narrow-verify-20261205T202458Z.log` | 0 | T1 PASS、T2 PASS、T3 PASS、T4 PASS、T5 PASS | `RESULT PASS` |

逐项关键事实：

- **T1 mirrored P-first mechanism**：用 mirrored barrier 强制 P-first，而不是靠 dispatch 顺序碰运气；P-first mechanism 成立，release 后 B 排在 P 后，P rollback 后 B 能完成并清理；
- **T2 rejection/control flow**：wrong coordinate、wrong xid/granted state、cross-sample stitched edges、deadline expiry 四组 rejection 均通过；另有一条真实 schedule exception path，未出现 `A-release` step/timeline event，结果为 `attempt_kind="infrastructure_error"`、`failure.kind="infrastructure"`；
- **T3 real queue-order regression**：COMMIT 50/50 + ROLLBACK 50/50，合计 100/100 valid；invalid=0、infrastructure=0；持久化 barrier samples 重新运行 predicate 仍满足原子条件；
- **T4 evidence persistence chain**：真实 Lane C series→classify→document→write/readback 链通过；infra document 无 pass cell、不计 valid/invalid，deterministic 对照保持 truthful valid/non-counting 标签且不误标 infra；truthful location、digest、counts 均通过；
- **T5 cleanup/reset regression**：controlled failure 后 A/B/P close/cancel evidence 合格，`thread_alive_after_close=false`；reset 后下一次 valid iteration 成功。

这些窄测试是 full gate 前置验证，不替代 authoritative gate。

## 5. Pre-gate Oracle review

Pre-gate Oracle review export：`prompt-exports/oracle-review-2026-12-06-043221-new-chat-63ef13-8c41.md`。

Verdict：**ready-for-single-full-gate**；无 P0/P1。Oracle 核对 R1 release 前置条件、R2 close 前 capture、infra/deterministic 持久化分类、truthful `full_result_location`、T1–T5 覆盖与系统性 fail 风险，未发现阻止唯一 full gate 的问题。

## 6. Exactly-one authoritative full gate

唯一 full gate command：

```bash
uv run --frozen python v26/w4/run_checks.py
```

机器事实：

- run id：`w4-20261205T203321Z-59514x324000`
- evidence dir：`v26/w4/evidence/w4-20261205T203321Z-59514x324000`
- exit code：0
- stdout：`RESULT PASS`
- full gate log：`prompt-exports/v26-w4-full-gate-20261205T203321Z.log`
- preflight：`prompt-exports/v26-w4-full-gate-preflight-20261205T203321Z.txt`

run id 使用 UTC 时间戳（`20261205T203321Z`）；本文档日期 2026-12-06 是本地收尾日期。preflight 在唯一 gate 前记录的目标 SHA-256 为：`concurrency.py` `4262314973fc7de6f8ac0b9646b1c7b204504dab0901407829eda5b0af3bd9b6`，`checks.py` `ed4f7422179b52310879b82487fcec009a8ddedc9294aca82430e05248a357d7`，`matrix.py` `3e856f275cdfa03524bf7f1b6ce17ff65558bae30e0b33690ddcc581bdaecb60`，`run_checks.py` `619a9aa906e033629d02e3dd73e27c9bab51a2dc1c3df23a53ceead41e290ecc`，repair script `980b597a204c032ea8d93642e7fa5b3a278199ac64dda1ac4d45b447564be602`。本 closeout 只引用该 preflight 记录，不额外声称重新执行冻结校验。

本次 full gate 是 infra-repair cycle 中唯一一次 authoritative full gate；未重跑 full gate。

## 7. Gate counts, classification, and missing

Cell counts：

```text
pass=1093, fail=0, missing=9, not_applicable=0
```

分类事实：

- unexpected missing cells：0
- emitted preauthorized missing：`W4-MISS-04/06/08/09/10/15/16/17/18`
- evidence write errors：0
- schema errors：`[]`
- top-level `infrastructure_errors`：`[]`
- explicit semantic fail cells：0
- hard assertion `unexpected_missing`：pass

本 closeout 所称 remaining missing 是 gate emitted missing cells：只剩上述 9 个 preauthorized missing。它们仍是开放限制，不因 green spike-only 而关闭；deviation ledger 中另有若干非 cell 形 process/design limitations，也不被本 gate 自动关闭。

| ID | 仍开放含义 |
|---|---|
| W4-MISS-04 | PostgreSQL row-lock holder/mode 的一般可见性不外推；本 spike 只证 controlled waiting edge |
| W4-MISS-06 | `compensated_unknown` owner 授权/安全清偿/degraded terminal 未实现 |
| W4-MISS-08 | 外部/provider/process CompensationSpan control/settle/reconcile 未实现 |
| W4-MISS-09 | 完整 RetirementTx、A→B→C、最终 L-Unload 仍属后续授权范围 |
| W4-MISS-10 | production observation isolation 未关闭 |
| W4-MISS-15 | `effect_target` 部分恢复状态生产可见性隔离未关闭 |
| W4-MISS-16 | compensation intent 跨 attempt retry/settle unknown/reconcile 未关闭 |
| W4-MISS-17 | append 方向“成功 runtime holder × seal scanner 字面直接重叠”未闭合；本 spike 使用 adjudicated drain-chain 替代证据 |
| W4-MISS-18 | intent 方向同类字面直接重叠未闭合；fixture-injected scan evidence 不冒充 runtime-produced overlap |

因此，`writes_without_required_lock` 与 W4-02 的 pass 是 adjudicated spike evidence 合同下的 pass；append/intent 依赖 runtime holder → `w4ep_transition_unloading` drain → seal 替代证据链，不是 W4-MISS-17/18 所指字面直接 overlap 的证明。

## 8. Inverse series and truthful result locations

`inverse-error-lock-retention` 两个系列均完整：

| series | valid | invalid | infrastructure | complete | first truthful `full_result_location` |
|---|---:|---:|---:|---|---|
| `inverse-error-lock-retention:COMMIT` | 10/10 | 0 | 0 | true | `W4-02/000123.json` |
| `inverse-error-lock-retention:ROLLBACK` | 10/10 | 0 | 0 | true | `W4-02/000133.json` |

两个系列的 result summaries 的 truthful `full_result_location` 均非空；路径相对于 run dir，并只在对应 iteration document 真实写盘后登记。

## 9. Evidence, handoff, log, and index hashes

| artifact | path | SHA-256 / fact |
|---|---|---|
| summary | `v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json` | `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f` |
| handoff | `v26/w4/handoff/w4-to-w5.json` | `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9` |
| harness log | `v26/w4/evidence/w4-20261205T203321Z-59514x324000/harness-log.json` | `3a19404375eaa5c4ccfc3dcbe66816638256a72f50a7a0271db2a372b48c01aa` |
| index | `v26/w4/evidence/w4-20261205T203321Z-59514x324000/index.json` | `2b6878b5651c2cc3af68c2b57c6a9fabe96c142078708bd90dbdc0e8e1c4c13d` |

Handoff facts：

- `gate_result=pass_green_spike_only`
- `summary_sha256=db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`，与 authoritative summary hash 一致
- handoff path：`v26/w4/handoff/w4-to-w5.json`
- `sealed_rosters` count=2，seq-desc roster lengths `[3,2]`，均为 `append-vs-seal` 的 COMMIT/ROLLBACK spike evidence

Index facts：

- `result=pass`
- `summary_written=true`
- `handoff_written=true`
- `handoff_sha256=f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`
- `harness_log_written=true`
- `index_written_last=true`
- `evidence_write_errors=[]`

Evidence tree：

- 237 files
- 275,034,702 bytes
- case documents：W4-00=1、W4-01=1、W4-02=183、W4-03=45、W4-04=1

## 10. Bounded observer snapshot actual behavior

以下来自 orchestrator verification T4 readback 的 `lane_b_result.failure_diagnostic.observer_snapshot`；计时与控制字段机器上位于其 `bounded_capture` 子对象：

- `observer_snapshot.status=observed`
- `observer_reusable=true`
- `elapsed_ms=30.941`
- send：`attempted=true`、`ok=true`、`duration_ms=0.029`
- poll：`duration_ms=30.206`、`poll_count=3`、`timed_out=false`
- cancel：`attempted=false`
- drain：`attempted=false`
- `strict_total_wall_clock_bound=false`

因此只能表述为 bounded diagnostic capture 的实际观测行为；**不得虚称严格 1s wall-clock bound**。机器证据同时记录 `timeout_seconds=1.0`，并说明 `send_query` flush 另有预先存在的 5s upper bound，cancel/drain 仅在需要时测量。本次观测未进入 timeout/cancel/drain 分支，因此这些证据不覆盖 cancel/drain 路径行为；不得把该分支说成已验证。

## 11. Non-actions preserved

本 cycle 与 closeout writer 收尾保持以下边界：

- 未修改 SQL、contracts、designs、`TimingPolicy` 或其他 schedule 并发语义；
- 未降低 N、skip iteration、把 infra missing/failure 转 pass 或削弱 Lane C；
- 未把窄测试替代 full gate；
- 未在同一 cycle 重跑 full gate；
- 除 authoritative gate 正常生成新 run evidence、handoff 与 harness/index artifacts 外，未修改、删除或重写旧 evidence/handoff/prompt-export artifacts；closeout writer 未写任何 artifact；
- 未启动 W5；
- 未 commit、未 push。

## 12. Final statement

W4 authoritative gate 当前为 **green spike-only**。该结论由唯一 run `w4-20261205T203321Z-59514x324000` 支撑，只证明授权 spike harness 在其显式边界内闭合；它不证明生产语义、不构成生产批准、不授权 W5 之外的范围扩张。W5 是否启动仍取决于 handoff 消费方与 owner 后续书面授权。
