# Investigation: v26 W4 inverse-error infrastructure timeout root cause

日期：2026-12-06  
授权：`docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md`  
范围：只读调查；未修改源码/SQL/evidence/review/handoff；未重跑完整 gate；本文件是唯一授权写入。

## Summary

**结论分两层陈述，避免把强机制推断伪装成直接观测：**

1. **已直接证明的 harness 设计缺陷（高置信度）：** `inverse-error-lock-retention` 没有保证 B 先于 fixture probe P 进入同一 authority tuple 的 PostgreSQL row-lock 等待队列，却在 A release 后固定先等 B、再 finish/rollback P。若 P 先取得 tuple 队列位置，A release 后 P 可完成 probe 并继续在打开事务中持有 authority row lock；B 随后等待 P，而 harness 又等待 B 返回后才 rollback P，形成跨数据库/客户端的 harness-mediated deadlock。PostgreSQL deadlock detector 看不见“harness 等 B、P rollback 等 harness”这一客户端半边，因此最终表现为 `timed out waiting for B.B-consume`。
2. **对三次实际 timeout 的根因归因（中高置信度、尚无 failure-time 直接锁图）：** 上述 P-first/B-second 顺序反转是当前证据下最能完整解释间歇性、release/iteration 不固定、无 semantic fail、成功样本形状、毫秒级队列余量（最小 0.202 ms）和客户端等待链的根因。Oracle 两 lane 与独立 pair investigator 均认为该机制成立且是 leading diagnosis；但也均指出：由于失败时 `pg_locks`/`pg_blocking_pids`/actor 内部未持久化，还不能把“实际失败就是 P 抢先”当作已直接证明事实。

**最重要的次生根因（已直接证明）：** infrastructure error 的完整 result 只在内存中生成；`checks.py` 的 per-iteration document 构建只取 `series["results"]` 与 `series["invalid_timing_results"]`，从不取 `series["infrastructure_errors"]`。因此失败 iteration 的 actor states、未 finish 的 P 记录、`pg_locks` 采样、close/cancel 证据全部丢失。`summarize_schedule_result()` 仍写 `full_result_location="unique per-iteration case evidence document lane_b_result"`，该字符串对 infrastructure error 不成立。这是独立的 evidence-loss bug，必须先修，否则下一次失败仍无法直接裁决根因。

**边界结论：** 不能降低 N；不能跳过 iteration；不能把 infrastructure missing 改判 pass；不能开始 W5。下一步应进入授权链的 Deep Plan，用最小 harness repair + evidence repair 准备一次完整 authoritative gate。

## Symptoms

- 最新 authoritative gate `w4-20261205T165849Z-78643x235000`：`RESULT FAIL` / RED-INFRA。
- `inverse-error-lock-retention:COMMIT` 在 zero-based iteration 4 停止：`timed out waiting for B.B-consume`；`valid_count=4/10`，`complete=false`，`infrastructure_error_count=1`。
- 同一 run 的 `ROLLBACK` 10/10 valid；全 run explicit semantic fail cells 为 0；`pass=1060 / fail=0 / missing=12 / unexpected_missing=3`，三个 unexpected missing 可由 incomplete series 解释。
- 失败 summary 固定为 `steps_count=17`、`timeline_count=13`、`evaluation=null`、`failure.details={}`；failure result sha256：`e35efa94450e7e303a217c37a4ef161e1fed344e69432d0ab28a706b16c68dca`。
- 历史分布：`135323` COMMIT iteration 7；`140531` ROLLBACK iteration 7；`141521` 两 release 全 10/10；`165849` COMMIT iteration 4。无固定 release、无固定 iteration、无数据依赖迹象。

## Background / Prior Research

- 授权文件要求：以 root-cause evidence 修到 authoritative `RESULT PASS`；每轮 Investigate → Deep Plan → Orchestrate 只允许一个完整 gate；禁止降低 N、跳过 iterations、放宽 Lane C、修改 SQL lock semantics、把 infra missing 转 pass、启动 W5、触碰 `v26/contracts/**`。
- closeout `docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md` §9-10 已判定 RW6 为 RED-INFRA，但明确 timeout 根因未知。
- 前次报告 `docs/investigations/v26-w4-root-cause-2026-12-05.md` 仅把 timeout 归为 harness/environment synchronization stress，并指出缺少 per-iteration failure evidence；本次进一步定位到具体可死锁的等待/排队结构。

## Investigator Findings

### 1. 等待链和 timeout 触发点（直接源码事实）

- `TimingPolicy.result_timeout_s=30.0`：`v26/w4/harness/concurrency.py:391-397`。
- `ActorDriver.wait_result()` 只等 `_records` 中由 worker publish 的 label；超时抛 `HarnessTimeout(f"timed out waiting for {actor}.{label}")`：`concurrency.py:944-958`。
- inverse schedule 的顺序固定为：dispatch B、dispatch P、采样 wait edges、release A、**先 `run.finish(b,"B-consume")`**、commit B、**然后才 finish/rollback P**：`concurrency.py:3818-3842`。
- `run.finish()` 先 `actor.wait_result(...timeout_seconds=result_timeout_s)`，成功后才 `keep()` 并写 timeline `actor_finished`：`concurrency.py:2179-2189`。
- `ScheduleRun.envelope()` 的 `steps` 只来自 `self.steps` 中已 `keep()` 的记录，虽然 `actors` 另含 actor reports：`concurrency.py:2191-2204`。因此失败 summary 的 `steps_count=17` **不能排除 P worker 已完成但未 finish/keep**。

### 2. B/P 竞争的是同一 singleton authority row（直接 SQL 事实）

- consume root entrypoint 第一段锁就是 `cordis_authority ... FOR UPDATE`：`v26/w4/sql/033_runtime_consume_inverse.sql:105-109`；随后才是 episode、inverse、target：`033_runtime_consume_inverse.sql:151-157,483-494,656-660`。
- fixture probe `w4probe_lock_row('authority', ..., 'update')` 也只对同一 `cordis_authority` singleton 做 `FOR UPDATE`：`v26/w4/sql/040_fixture_control.sql:356-365`。
- COMMIT 分支中 B 看到 `inverse_failed` 后在 `033_runtime_consume_inverse.sql:342-354` 早返回；它不需要 inverse/target 低层锁即可返回。P 也从不持有低层业务锁。因此“B 拿到 authority 后又被 P 卡在低层锁”不成立。

### 3. 成功 iteration 的 lock 图显示预期顺序是 `P → B → A`（直接 evidence 事实）

对四个近期 run 中所有成功 inverse-error iteration 做只读扫描：**68/68 个最后 pre-release sample 均为同一规范化形状**：

- B：`wait_event_type=Lock`、`wait_event=transactionid`，`pg_blocking_pids(B)=[A]`；
- P：`wait_event_type=Lock`、`wait_event=tuple`，`pg_blocking_pids(P)=[B]`。

例：`v26/w4/evidence/w4-20261205T165849Z-78643x235000/W4-02/000123.json` iteration 0 的 `pg_locks_samples[1]` 中，B pid 79078 等 A pid 79077 的 transactionid；P pid 79079 等 B pid 79078 的 tuple。更精确的锁行是：B 对 A xid `1328` 持有未授予的 `transactionid ShareLock`，同时对 `cordis_authority (0,1)` 持有 granted `tuple AccessExclusiveLock`；P 对同一 tuple 持有未授予的 `tuple AccessExclusiveLock`。该形状说明：成功路径并非“B/P 独立等 A”，而是 **B 已先占 tuple 队列位置，P 排在 B 后面**。

Pair investigator 对 68 个成功 iteration 的 settled wait-start 差值做了补充测量：B transaction-wait 先于 P tuple-wait 的正间隔最小 **0.202 ms**、中位 **2.14 ms**、最大 **5.525 ms**。这个毫秒级且最小仅 0.202 ms 的余量强烈支持“到达顺序是真实竞态”，而不是宽余量的确定性编排。

这也暴露了选择偏差：所有能被持久化的成功 iteration 当然都是 B-first；失败 iteration 没有锁图。因此 68/68 不证明 inversion 不可能，只证明设计期望/成功形状确为 B-first，且 B 的领先优势经常很小。

### 4. 当前 harness 没有保证 B-first（直接源码事实 + PostgreSQL 机制）

- B 虽先 dispatch（`concurrency.py:3818-3819`），P 随后立即 dispatch（`3820-3822`），但 dispatch 顺序不是 PostgreSQL tuple-lock 队列顺序。
- B 的 entrypoint 是复杂 consume 函数，P 是窄 probe 函数；P 完全可能在 B 到达 authority row 前先进入 tuple lock queue。
- Oracle 两 lane 独立确认 PostgreSQL 机制：同模式 `FOR UPDATE` waiter 的 tuple-lock 队列近似按到达顺序排列；先到达者先拿 tuple lock、再等原 holder xid，后到者排在前一 waiter 的 tuple lock 后。A release 后，队首 waiter 先获得 row lock 并继续持有到自己的 transaction end。
- 若 P 队首：P probe 返回但事务仍 open；B 等 P；harness 等 B；P 的 rollback 在 harness 控制流中排在 B 之后。无 server-side 自动解死锁。
- 若 B 队首：B 先返回，harness commit B，P 再返回并被 rollback；这是 68/68 成功形状。

### 5. edge sampler 超时后仍继续 release，是放大器而非根因（直接源码事实）

`sample_until_edges()` 在 `edge_timeout_s=10s` 后以 `termination_reason="deadline_exceeded"` 返回，而不是 raise：`concurrency.py:1577-1640`。inverse schedule 不检查 `all_required_edges_seen` 或 `termination_reason` 就继续 release A：`concurrency.py:3823-3838`。在真正 inversion 中，B 的 blocker 会是 P，而 `accepted_blockers` 只接受 B←A，因此 sampler 不可能满足 B edge；它会白等 10s 后仍释放 A，进入 30s B timeout。这不会制造底层顺序反转，但会把可诊断的 pre-release inversion 放大成完整 timeout，并浪费证据窗口。

### 6. failure evidence loss 是直接证明的独立 bug

- `run_inverse_error_lock_retention()` 捕获 `HarnessTimeout` 后返回完整 `run.envelope()`，其中包含 actors/timeline/steps/actor_close：`concurrency.py:3891-3895,2191-2204`。
- `_classify_series_result()` 把带 failure 的 valid result 放进 `series["infrastructure_errors"]`：`v26/w4/harness/checks.py:1781-1800`。
- 但 `_schedule_iteration_documents()` 的 `all_results` 只合并 `series["results"]` 与 `series["invalid_timing_results"]`，**不包括 `series["infrastructure_errors"]`**：`checks.py:3116-3131`。
- `summarize_schedule_result()` 却无条件声称 `full_result_location="unique per-iteration case evidence document lane_b_result"`：`checks.py:612-643`。
- 实测 authoritative W4-03 docs 只有成功 iterations；失败 commit-i4 没有 per-iteration document。因此失败时：P 是否已 worker-local 完成、B/P 的 pg_stat_activity/pg_locks、actor close/cancel 是否干净，都不可从磁盘复核。

### 7. 清理/泄漏状态（部分排除）

- 每个 iteration 使用新 harness；Lane C 在调用前后 reset runtime tables，并在 finally 中 close harness：`checks.py:1605-1658,1677-1756`。
- reset 包含 `TRUNCATE` runtime tables 并重建 authority singleton：`checks.py:1605-1647`。若失败 iteration 留下仍持锁/持表锁的开放事务，下一次 reset 或后续 rollback series 很可能受阻；实际同一 run rollback 后续 10/10 全成功，scratch 最终也正常停止并删除。
- 因此“持久累积泄漏导致后续全局污染”基本被排除。失败瞬间 actor close 是否全部干净仍不可知，因为 close report 随 infrastructure result 一起丢失。
- Pair investigator 追加核验：两个 COMMIT 失败 run 后续 ROLLBACK 均 10/10；四份 `harness-log.json` 的最终 `pg_ctl ... stop` 均 `exit_code=0`；无 `scratch-postgres-fast-stop-incomplete` event；summary 记录 `temporary_paths_removed_after_close=true`。
- 相关清理源码：actor cancellation poll `concurrency.py:810-813`；actor close/cancel/join `concurrency.py:989-1029`；harness close actors/connections `concurrency.py:1164-1182`；scratch fast stop/immediate fallback/cleanup `v26/w4/harness/pg_scratch.py:422-471`。

## Oracle reconciliation

Oracle export：`prompt-exports/oracle-chat-2026-12-06-013953-new-chat-4516bf-187d.md`；sha256 `6d7f41f3d5844ddad1b7e7ed80bab467b17d2db8f4693e56f7b6a78b0970d637`。两 lane（`claude-opus-5-5`、`gpt-6.2-sol`）均 completed。注意：RepoPrompt Oracle 未实际看到 curated file selection（lane 1 明确说无 attachments），因此其 file/line 不能作为独立核验；本报告所有 file/line 均由主 investigator 直接核验。Oracle 的价值是独立机制审查。

| inventory item | source lanes | checked evidence | disposition |
|---|---|---|---|
| H1 在 PostgreSQL row-lock/tuple-lock queue 机制下成立 | both | 成功样本的 `P→B→A` 形状；B/P 同 row 同模式 `FOR UPDATE` | accepted |
| dispatch 顺序不等于 tuple queue 到达顺序，P 可偶尔抢先 | both | B 复杂 entrypoint vs P narrow probe；无 ordering barrier | accepted |
| P-first 后 P probe 可返回但事务 open，B 等 P，harness 先等 B，形成 client-mediated deadlock | both | `concurrency.py:3838-3842` 固定等待顺序；probe 事务直到 rollback 才结束 | accepted as mechanism；actual failure attribution unresolved |
| `steps_count=17` 不能排除 P worker-local completion | both | `run.finish()` 成功后才 keep；envelope steps 只含 kept records | accepted |
| 最窄修复是 B dispatch 后等数据库可见 authority-specific B→A barrier，再 dispatch P | both | 与成功证据形状一致，不改 SQL/N/Lane C | accepted |
|  barrier 必须 authority/tuple/xid-specific，不能只看 pg_blocking_pids 有 A | both | B entrypoint 理论上可能因其他锁等 A | accepted |
| 失败实际为 P-first 尚未直接证明 | both | failure-time pg_locks/pg_blocking_pids 缺失 | accepted |
| libpq result loss、release 未生效、环境 stall、泄漏状态不能完全等同排除 | both | 源码/后续成功降低其可能性，但无 failure-time backend state | accepted as residual alternatives |
| lane 1 置信度 H1 约 70%、repair 约 85%；lane 2 称 mechanism high、diagnosis moderate | both | 主观置信度，不是机器事实 | accepted as opinion only |

## Root Cause

### Primary mechanistic root cause（high confidence as a design defect; moderate-high as actual failure attribution）

**Root cause class：harness orchestration race + harness-mediated deadlock，不是 SQL lock-retention 语义失败。**

精确机制：

1. A forced-error consume 在 open transaction 中持有 authority row lock。
2. B 和 P 都被 dispatch 去 `FOR UPDATE` 同一 singleton row，但 harness 没有数据库级 ordering barrier 保证 B 先排入 tuple queue。
3. 成功时 B 先到，形成 `P→B→A`；A release 后 B 先完成，harness commit B，P 再完成并 rollback。
4. 若 P 先到，形成 `B→P→A`；A release 后 P 先完成但继续持有 row lock，B 等 P；harness 却在 `concurrency.py:3839` 先等 B，直到 30s 超时，永远到不了 `3841-3842` 的 P finish/rollback。
5. 该循环跨越数据库与客户端，不是 PostgreSQL 内部 wait-cycle，不会触发 server deadlock error。

**为什么不能把 actual timeout 100% 定性为 P-first：** 三次失败均没有 failure-time lock graph。直接 confirmation 需要看到 release 前 `P→A` + `B→P`，或 release 后 `pg_blocking_pids(B)={P}` 且 P `idle in transaction`。该证据因 §6 evidence-loss bug 不存在。

### Contributing root causes

1. **Evidence persistence defect（已证明）**：infrastructure errors 不进入 per-iteration documents，且 summary 的 `full_result_location` 对失败对象错误。
2. **Edge barrier result ignored（已证明）**：sampler deadline 后仍 release A，未把 pre-release inversion 分类为 invalid/infrastructure diagnostic。
3. **No timeout-time diagnostics（已证明）**：`HarnessTimeout` 对象无 details；schedule catch 只保存 `str(exc)` 和空 details，未在 cleanup 前采样 actor/backend/lock state。

### Negative findings / rejected alternatives

- **SQL inverse-error lock retention 语义错误：不支持。** 同一 frozen SQL 在多个 run 的 COMMIT/ROLLBACK 中反复 pass；最新 run ROLLBACK 10/10，COMMIT 前 4 次 pass；无 semantic fail cell。
- **B 获 authority 后被低层 inverse/target 锁卡住：不成立。** COMMIT 分支在 inverse_failed 早返回前只涉 authority/episode；P 只碰 authority。
- **A release 未发送/未生效：基本排除。** timeout 字符串发生在后续 `B-consume` wait；若 `A-release` 未成功返回，控制流会先在该处失败。
- **持久 cross-iteration 泄漏：基本排除。** 后续 reset 与 rollback 10/10 成功，scratch 正常关闭；但失败瞬间 close 细节不可知。
- **libpq polling/result loss：残余可能，低。** 其实现按 `PQconsumeInput`/`PQisBusy`/`PQgetResult` 标准非阻塞轮询；若发生，timeout 时 B 应为 `idle in transaction` 而非 lock wait。需要 failure snapshot 最终排除。
- **host/environment stall：残余可能，低。** 不足以解释为何总是同一 B wait 且其他 actor/harness 继续；同样需要 failure snapshot 排除。

## Recommendations

### 最小修复候选 R1 — deterministic authority queue ordering（primary repair）

在 `run_inverse_error_lock_retention` 中改 orchestration，不改 SQL、不改 N、不改 Lane C pass/fail 语义：

1. dispatch B；
2. 用 observer 以 bounded wait 等 **authority-specific** pre-release barrier：B 对 `cordis_authority` tuple 已有 granted tuple-lock position，并正等待 A 的 transactionid；不能只用 `A ∈ pg_blocking_pids(B)`；
3. 再 dispatch P；
4. 等 P 对同一 tuple 呈 `pg_blocking_pids(P)={B}` / tuple-wait；
5. 确认后才 release A。

这把成功时天然存在的 `P→B→A` 从偶然变成不变量。它是语义保守修复：测试仍验证同一 authority lock retention，probe 仍是真实 independent fixture probe，只是消除 harness 自己引入的非 deterministic queue race。

### 最小修复候选 R2 — failure evidence persistence（must accompany R1）

1. `_schedule_iteration_documents()` 将 `series["infrastructure_errors"]` 也生成 per-iteration document，保留完整 `lane_b_result`、actor reports、actor_close、lane_c_integration。
2. 修正 summary：只有确实存在 per-iteration document 时才写 `full_result_location`；否则写明确 missing reason。
3. timeout catch/cleanup 前采集一次 observer snapshot：A/B/P pid、backend_xid、state、wait_event、xact_start、query hash/preview、`pg_blocking_pids`、relevant tuple/transactionid pg_locks；并保留 actor-local unpublished records/phases。
4. 若实现成本必须切分，R2 的“infrastructure result 不落盘”是最高优先级，因为它决定下一轮能否直接证实根因。

### 可选 R3 — fail-fast inversion diagnostic

在等待 B 期间低频 observer poll `pg_blocking_pids(B)`；若出现 P，立即记录 `order_inversion_b_blocked_by_p` 并进入 controlled cleanup。该 guard 不应替代 R1，也不应把 timeout 改判 pass；它只缩短诊断时间并防止 30s 盲等。

### 不建议/禁止的修复

- 不改 SQL lock semantics；不给 probe 加 `NOWAIT`/`SKIP LOCKED`；不降低 N；不跳过失败 iteration；不把 infrastructure missing 转 pass；不以反复无诊断 reruns 碰运气。

## Narrow tests before full gate

授权下一阶段可考虑的最小测试集（都不是完整 authoritative gate，不能替代最终 N=10 gate）：

1. **Mechanism reproduction test（P-first forced）：** scratch PostgreSQL 中显式先让 P 排入 authority tuple queue，再 dispatch B；release A；断言 `pg_blocking_pids(B)={P}`，rollback P 后 B 能完成。证明 deadlock 机制真实存在。
2. **Ordering-barrier regression test：** 使用修复后的 B-first barrier 反复跑窄 inverse schedule（建议 50-200 次聚焦迭代）；每次 release 前断言 `B→A` transactionid wait 且 `P→B` tuple wait，release 后 B 完成。任何一次 inversion 即 fail。
3. **Infrastructure persistence serialization test：** 构造/注入一个 synthetic infrastructure error result，断言 per-iteration document 含完整 `lane_b_result`，series summary 不谎报 full location。
4. **Timeout diagnostic test：** 人为制造受控 inversion/timeout，断言 cleanup 前 snapshot 包含 B/P/A pid、wait_event、`pg_blocking_pids`、tuple/xid lock rows、actor-local unpublished records。
5. **Cleanup regression：** 受控 timeout 后 close/cancel 全部 actor；随后 reset `TRUNCATE` 成功，下一窄 iteration 可运行，证明无持久 lock leak。

## Gate retry policy

1. Deep Plan 只规划上述窄修复和测试，不扩大 scope。
2. Orchestrate 实施后在同一 frozen inputs 下运行**一次完整 authoritative W4 gate**。N 仍为 10，两个 release 都必须完整。
3. 若 `RESULT PASS`：按授权进入 closeout/W4 green 判定；W5 仍按原流程解锁。
4. 若同一 timeout 再现：由于 R2 已有 failure-time lock graph，可直接裁决是否仍为 P-first；同一 root cause 经两次 targeted repair 仍存活时，必须升级 Oracle review。
5. 若出现不同 infra/semantic failure：停止，按 evidence 分类，不得连续无授权 reruns。

## Oracle Confirmation Backlog

需 Oracle/owner 确认的命题共 **5** 个：

1. **P-first actual-attribution：** 当前是否接受“机制高置信、实际失败归因未直接证实”的表述，还是必须在修复前先做一次仅诊断性 focused reproduction？（本报告建议接受前者，因为 focused reproduction 可作为窄测试而非完整 gate。）
2. **Ordering repair ownership：** B-before-P queue ordering 是否属于 harness orchestration correctness，而不是改变被测 SQL semantics？（本报告判断是。）
3. **Probe intent：** fixture probe 的 contract 是否要求 P 必须在 release 前已排队？若是，R1 第二阶段 `P→B` barrier 必须保留；若不是，可有更小 repair。
4. **Evidence repair scope：** infrastructure-error persistence 是否可与 R1 同属一个 targeted repair cycle，还是必须单独作为先行 repair？（本报告建议同 cycle，因为它不改变语义且是根因验证必需。）
5. **Inversion fail-fast classification：** 若 guard 在 release 前发现 ordering barrier impossible/inversion，应该分类为 `invalid_timing` 还是 `infrastructure_error`？本报告倾向 infrastructure_error，因为它表示 harness 未能建立 required machine state，而非业务语义结果。

## Investigation Log

### Phase 1 - authoritative failure shape

- 核对 authorization、closeout §9-10、latest `summary.json`/schedules/summaries。
- 结论：RED-INFRA 事实链成立；zero semantic fail；timeout 只造成 incomplete series。

### Phase 2 - harness wait chain

- 追踪 `ActorDriver`、`ScheduleRun`、`run_inverse_error_lock_retention`、`pq_ctypes`。
- 结论：timeout 是 client-side wait deadline；`steps_count` 只反映 finish/keep，不足以判断 B/P server 状态。

### Phase 3 - SQL lock hierarchy

- 核验 consume 和 probe SQL。
- 结论：两者同争 authority singleton；低层锁假设不成立。

### Phase 4 - successful lock-shape distribution

- 只读扫描四个近期 run 的 68 个成功 inverse-error iteration。
- 结论：68/68 成功样本呈 `P→B→A`，证明成功依赖 B-first queue order；但存在 selection bias。

### Phase 5 - evidence persistence

- 核验 `summarize_schedule_result`、series classification、per-iteration document construction、W4-03 docs。
- 结论：infrastructure result 完整对象不落盘，是当前无法直接 root-causing 的独立 defect。

### Phase 6 - Oracle synthesis

- `context_builder` 两次在 MCP route/selection 阶段失败，未能建立自动上下文；已改用人工 curated selection。
- `ask_oracle` 两 lane completed，但 Oracle 未实际接收 curated selection；因此仅采纳其 PostgreSQL/harness 机制审查，不采纳其 file/line 核验。
- 结论：Oracle 独立支持 H1 机制与 B-first barrier repair，同时明确要求 failure-time lock graph 才能 final attribution。

## Appendices

### Appendix A - command/query log（全部为只读，除本报告写入）

- `sed/nl/ripgrep` 阅读 authorization、closeout、prior investigation、`concurrency.py`、`checks.py`、`pq_ctypes.py`、`033_runtime_consume_inverse.sql`、`040_fixture_control.sql`、`pg_scratch.py`、`run_checks.py`。
- Python 只读扫描 `v26/w4/evidence/w4-20261205T{135323,140531,141521,165849}*/W4-02/*.json`，统计 inverse-error success/failure shapes。
- Python 只读读取 latest `summary.json` 的 `inverse-error-lock-retention:COMMIT` summary。
- RepoPrompt `manage_selection` 添加 curated slices；`ask_oracle` 生成 Oracle export；未改源码。
- RepoPrompt pair investigator 完成只读调查；未修改任何文件。其核心追加已并入本报告：68/68 settled chain、wait-start margin 分布、cleanup/leak negative evidence、无直接 contradiction、failure-time evidence 仍缺失。

### Appendix B - digest map

| artifact | sha256 |
|---|---|
| authoritative summary `v26/w4/evidence/w4-20261205T165849Z-78643x235000/summary.json` | `76067dfc667294961406c7a970fd0cc511dabc59dcda943f2c6ecfb439b64e6d` |
| successful example `.../W4-02/000123.json` | `ff499aee8add0c193c17045a71ec2b2d4dcb5da47cd2d7703f53b0e55686175e` |
| authorization | `736da897301f72ff8ebc78ead9628a5efed0a0b16413339f5c8e7fb4b9b1be1b` |
| Oracle export | `6d7f41f3d5844ddad1b7e7ed80bab467b17d2db8f4693e56f7b6a78b0970d637` |
| `v26/w4/harness/concurrency.py` at investigation time | `6c03a9afa4284c7dd9fb1eee089faaaa35fa3af87ef5683a4ab1601af3fbf832` |
| `v26/w4/harness/checks.py` at investigation time | `69ef11bcd2b39085a4c4848211ed952648683bcfcd732dd1a343ae204ac54074` |
| `v26/w4/sql/033_runtime_consume_inverse.sql` | `f2e944b0660f70c5e7471f0d34a10155daf87664412fe1dcb8db9cf2d3a6d6cc` |
| `v26/w4/sql/040_fixture_control.sql` | `3af15cbb3d020f3e27520f8c0f3cbc23411d9ba2b8ca259d691358079b06e83e` |

### Appendix C - key evidence paths

- latest failure summary：`v26/w4/evidence/w4-20261205T165849Z-78643x235000/summary.json $.concurrency_lane.schedules["inverse-error-lock-retention:COMMIT"].infrastructure_error_summaries[0]`
- success lock shape example：`v26/w4/evidence/w4-20261205T165849Z-78643x235000/W4-02/000123.json $.lane_b_result.pg_locks_samples[1]`
- Oracle export：`prompt-exports/oracle-chat-2026-12-06-013953-new-chat-4516bf-187d.md`

## Final Oracle confirmation addendum（2026-12-06）

最终 Oracle 复核已完成（2/2 lanes），完整裁决见 `docs/reviews/v26-w4-infra-root-cause-oracle-confirmation-2026-12-06.md`。首要根因确认为 harness queue-order race + 可能的 client-mediated deadlock；历史实际归因维持中等置信。R1 必须保留 authority-specific B→A 与 P→B 两个屏障；R2 必须扩展到 close 前快照、actor/phase、未 keep records、window 样本，并使用独立 infrastructure 文档标签，不得复用 invalid-timing pass cell。R3 本轮不做。
