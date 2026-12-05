# v26 W4 RED-INFRA 修复实施计划

日期：2026-12-06 · 状态：READY-FOR-ORCHESTRATE · 性质：owner-authorized targeted harness/evidence repair plan，不是生产批准

## 0. 结论

本 cycle 一次性实施两项不可分割的修复：

- **R1 ordering repair**：只在 `run_inverse_error_lock_retention` 内，把 B-before-P 从“dispatch 顺序希望”改成 PostgreSQL lock graph 可证的 authority tuple queue ordering barrier；release A 前再次验证原子样本中的 B→A 与 P→B edges。失败不 release A，按 `infrastructure_error` 终止并保留证据。
- **R2 failure-evidence repair**：在 close/cancel 前捕获 observer snapshot、actor reports/phases、published-but-unkept records、ordering/window samples；把 `infrastructure_errors` 持久化为独立 `attempt_kind="infrastructure_error"` 诊断文档；这些文档不计 valid/invalid timing、不产生 pass cell；`full_result_location` 只在对应文档真实写盘后写入。

窄测试为 **T1–T5 共 5 项**。窄测试全绿后，本 cycle 只运行一次 authoritative gate：

```bash
uv run --frozen python v26/w4/run_checks.py
```

## 1. 权威依据、provenance 与边界

权威输入：

1. `docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md`
2. `docs/investigations/v26-w4-infra-timeout-root-cause-2026-12-06.md`
3. `docs/reviews/v26-w4-infra-root-cause-oracle-confirmation-2026-12-06.md`

根因不得重新调查。已确认机制是：B/P 同争 singleton authority row；dispatch flush order 不保证 PostgreSQL tuple queue order；P-first 可让 P 在 release 后先持 row lock并保持事务，B 等 P，而 harness 固定先等 B，形成 client-mediated deadlock。`sample_until_edges()` deadline 后仍 release 是放大器；failure-time evidence 不落盘是独立 evidence-loss defect。

**Oracle reconciliation（本次 Deep Plan 的 plan pass）**：2/2 lanes completed。primary lane 的导出在 current-state 分析中部截断；Oracle 2 完整。两 lane 一致且被源码支持的部分采纳：R1 单样本 atomic barrier、共享 deadline、不 release、infra 分类；R2 close 前捕获、独立 infra 文档、truthful location、T1–T5。primary 独有但无法完整核验的后续文本不采纳。Oracle 2 建议用 PostgreSQL `statement_timeout` 做 bounded snapshot；源码核验后**拒绝**该单 lane 方案，改用现有 libpq async primitives（`send_query`/`poll_result`/`cancel`）实现调用侧有界快照，避免修改 observer session state。context_builder MCP route 首次失败且未产生设计内容；这不影响源码事实，但记录为工具链缺口。

**Bounded design critique**：单 lane review completed，verdict 为 approve-with-fixes，无 P0。已采纳并修正四项 P1：T1 mirrored barrier（否则测试自身仍有 race）、不做全局 envelope reorder、deterministic failure 不得误标 infra、`full_result_location` 提取可复用 write helper 使 T4 在 gate 前覆盖同一 seam。已采纳 P2 中可核验项：显式 sample access paths、pre-release re-run barrier facts 而非复用 loose edge bit、capture 输入预初始化、post_release/unknown stage、infra doc fallback sample extraction、T2 四组措辞、窄测试可在 full gate 前修复重跑。未采纳/无行动：`full_result_location` 除旧 evidence 与计划文档外无代码消费者，保留 key + `None` 是兼容选择。

### 禁止事项

不得：修改 SQL/锁语义/contracts；降低 N、skip iteration、把 infra missing/failure 转 pass；削弱 Lane C；修改 `TimingPolicy` 既有数值或延长现有 timeout；改其他 schedule 的并发语义；启动 W5；网络/provider IO；用窄测试替代完整 gate；在同一 cycle 重跑完整 gate。R3 fail-fast inversion guard 本轮不做。

## 2. 当前关键事实（pre-change line references）

- `ActorDriver.dispatch()` 只证明 statement bytes flushed；`wait_result()` timeout 会形成 `timed out waiting for B.B-consume`：`v26/w4/harness/concurrency.py:898-958`。
- `ActorDriver.records()/record()` 能读 published-but-unkept records；`report()` 含 phase、transaction status、steps：`concurrency.py:974-980,1032-1041`。
- `ActorDriver.close()` cancel/abort/join 并返回 `closed_cleanly`、cancel、connection/worker 证据：`concurrency.py:989-1030`。
- `W4ConcurrencyHarness.close()` 先清空 `_actors` 再关闭 actors/connections：`concurrency.py:1164-1181`。
- `ScheduleRun.envelope()` 当前先 `harness.close()` 再 `actor_reports()`，导致 actors evidence 丢失：`concurrency.py:2191-2204`。
- `WaitEdgeSampler.snapshot()` 单语句采集 blocker/activity/locks/watch rows：`concurrency.py:1234-1368`；`sample_once()` 在同一 snapshot 形成 edges：`concurrency.py:1541-1575`；`sample_until_edges()` 保留 samples、`first_edge`、`termination_reason`、`all_required_edges_seen`：`concurrency.py:1577-1640`。
- inverse schedule 当前在 `concurrency.py:3818-3822` 连续 dispatch B/P，`:3823-3830` sampling，未检查 edge 结果就在 `:3838` release A，再 `:3839-3842` 固定先 finish B 后 finish/rollback P。
- 成功样本的 B：`transactionid/ShareLock` ungranted且 xid=A `backend_xid`，`tuple/AccessExclusiveLock` granted于 `cordis_authority` page/tuple，`pg_blocking_pids(B)=[A]`；P：同 tuple ungranted tuple lock，`pg_blocking_pids(P)=[B]`。
- `run_series()`/Lane C 已把 non-valid 或 `failure.kind=infrastructure` 归入 `series["infrastructure_errors"]` 并停止：`concurrency.py:5400-5478`、`v26/w4/harness/checks.py:1782-1800`。
- `_schedule_iteration_documents()` 当前只消费 `results` 与 `invalid_timing_results`：`checks.py:3116-3238`；`matrix.ATTEMPT_KINDS` 当前缺 `infrastructure_error`：`matrix.py:17-19`；valid counting 已只接受 `attempt_kind=="valid"` 且 `execution_observed`：`matrix.py:529-563`。
- `summarize_schedule_result()` 当前无条件写虚假 location：`checks.py:612-643`。
- evidence 写入要求 transaction idle/closed、validate、O_EXCL：`v26/w4/harness/evidence.py:288-324`；authoritative write/gate flow：`v26/w4/run_checks.py:249-379`。

## 3. R1 设计：deterministic authority queue ordering

### 3.1 新增内部 helper（只在 `concurrency.py`）

新增两个私有 bounded polling helpers（必须分开，因为 schedule 需要在 first barrier 成立后才 dispatch P）：

```python
_wait_for_inverse_first_authority_barrier(
    sampler, *, waiter_pid, holder_pid, a_xid, authority_target, deadline, phase_provider, sample_index_start=0
)
_wait_for_inverse_second_authority_barrier(
    sampler, *, first_pid, second_pid, authority_target, deadline, phase_provider, sample_index_start
)
```

生产调用分别为 `(waiter=B, holder=A)` 与 `(first=B, second=P)`；T1 mirrored control 使用 `(waiter=P, holder=A)` 与 `(first=P, second=B)`。每个 helper 返回 `{status, termination_reason, barrier, samples, next_sample_index, missing}`；schedule 将两阶段合并为结构化 `authority_ordering`：

```json
{
  "status": "observed|missing",
  "termination_reason": "required_edges_observed|deadline_exceeded|missing_prerequisite",
  "b_before_p": true,
  "p_waits_behind_b": true,
  "b_barrier": {"sample_index": 0, "monotonic_ns": 0, "coordinate": {}, "blocking_pids": []},
  "p_barrier": {"sample_index": 0, "monotonic_ns": 0, "coordinate": {}, "blocking_pids": []},
  "b_edge_before_p_dispatch": true,
  "p_edge_before_a_release": null,
  "samples": []
}
```

合并规则：`status="observed"` 仅当两个阶段都 observed；`b_before_p`/`p_waits_behind_b` 分别只由对应阶段的原子 sample 设置；`samples` 按 `sample_index` 严格递增拼接，第二阶段从第一阶段 `next_sample_index` 继续，禁止重置或覆盖。若第一阶段 missing，则不运行第二阶段，`p_barrier` 为 null/`missing` 并明确 `not_attempted` reason。

实现要求：

1. 使用 `sampler.sample_once()`/`snapshot()` 的同一 observer statement；不得跨样本拼接 barrier。
2. authority coordinate 从同一 snapshot 的 watched row `ctid/relation_oid` 解析；用 `parse_ctid` 得到 page/tuple，并与 lock row 的 `relation_oid/page/tuple` 统一以字符串规范化比较。缺 coordinate 即 missing，不得猜 relation name。
3. **B→A barrier** 在同一个 sample 同时满足：
   - B locks 中存在 `locktype="tuple"`、`mode="AccessExclusiveLock"`、`granted=True`、authority `relation_oid/page/tuple` 完全相同的 row；
   - B locks 中存在 `locktype="transactionid"`、`mode="ShareLock"`、`granted=False`、`transactionid == str(a_xid)` 的 row；
   - 同一 backend 的 `blocking_pids` 包含 A pid。
4. **P→B barrier** 在同一个 sample 同时满足：
   - B 仍持有同 coordinate 的 granted tuple lock；
   - P locks 中存在同 coordinate、`mode="AccessExclusiveLock"`、`granted=False` 的 tuple lock；
   - `pg_blocking_pids(P) == [B]`。这是 controlled singleton 环境中的 direct blocker equality；T1 也要求 release 后 exact `{P}`。
5. B、P 两个阶段共用同一个 `MonotonicDeadline`；P 阶段不得重置 budget。`edge_timeout_s` 仍为 10 秒，数值不改。poll interval 仍用 `sample_interval_ms`。
6. helper 不 mutate SQL/actor；只观察。actor 提前完成、pid/backend/row/lock 字段缺失、sample missing都不是 invalid timing；继续到 deadline 后按 infra missing 返回。

另增纯函数（便于 T2 synthetic tests）：

```python
_inverse_first_waiter_facts(sample, *, coordinate, waiter_pid, holder_pid, a_xid)
_inverse_second_waiter_facts(sample, *, coordinate, first_pid, second_pid)
```

返回每个子条件的 boolean 与 missing reason。first-waiter predicate 检查“首个 waiter 已拿到 tuple queue position 并等待 holder xid”；second-waiter predicate 检查“first 仍持 tuple queue position，second 在同一 tuple 上等待 first”。生产路径使用 `(first=B, second=P, holder=A)`；T1 mirrored control 使用 `(first=P, second=B, holder=A)`。两个函数都必须只读一个 sample，禁止跨 sample 状态。读取路径必须显式固定为：`sample["status"]`、`sample["backends"][str(pid)]["blocking_pids"]`、`sample["backends"][str(pid)]["locks"]["rows"]`、`sample["watch_rows"]["rows"]`。`sample["status"] != "observed"`、缺 backend、缺 rows、authority watch row 不唯一时返回 missing，不 raise。这里的 atomic 指“同一条 observer statement 返回的同一 evidence object”，不是物理同一瞬时；由于 queue position 一旦形成在 release 前单调保持，这足够证明 ordering。`_window_has_atomic_inverse_edges()` 对每个 sample 同时调用这两个 predicates。

### 3.2 schedule 控制流

只修改 `run_inverse_error_lock_retention` 的 ordering/control flow；其他 schedule 不改并发逻辑。

1. 保持现有 A setup/arm。若 `a_xid` 缺失，不能验证 B barrier，直接按 infrastructure error 终止（不是 invalid timing）。
2. `run.begin(b)` + `dispatch_waiter(b)` 后，创建一次 `edge_deadline = run.deadline(harness.timing.edge_timeout_s)`。
3. 等 B→A authority barrier。未观察到：不 dispatch P、不 release A；捕获 R2 evidence；返回 infra。
4. 只有 B barrier 成功后 `run.begin(probe)` + dispatch P。记录 `p_dispatched_monotonic_ns`，并验证/填充 `b_edge_before_p_dispatch`。
5. 用剩余同一 deadline 等 P→B barrier。
6. 保留现有 `sampler.sample_until_edges()` 作为 Lane C window evidence，仍使用同一个 deadline 的剩余时间。ordering helper samples 存 `authority_ordering.samples`；window samples 继续存 `pg_locks_samples`。
7. release A 前必须同时满足：
   - `window["all_required_edges_seen"] is True`；
   - 存在至少一个 window sample 同时满足 B→A 与 P→B 的 authority barrier facts（新增 `_window_has_atomic_inverse_edges()` 必须对每个 sample 重新调用 `_inverse_first_waiter_facts()` 与 `_inverse_second_waiter_facts()`；不得直接复用 `edges[*].holder_edge_observed`，因为 P 的 accepted blockers 包含 A/B，单独 edge bit 不能证明 P→B）；
   - `authority_ordering.status == "observed"`。
8. 任一不满足：不得调用 `run.release(a, "A-release", release)`；捕获 evidence、close/cancel、按 infra 返回。只有全部满足才沿用现有 release → finish B → B commit → finish P → P rollback → semantic evaluation。
9. release 后填充 `authority_ordering.p_edge_before_a_release`（比较 P barrier sample `monotonic_ns` 与 A release submitted ns；同步时钟同为 monotonic ns）。成功 result 顶层增加 `authority_ordering`；`fixture_probe_edge_observed` 仍以真实 P edge/barrier 为准。

### 3.3 分类

inverse schedule 的 exception mapping 调整为：

- `InvalidTiming` → `attempt_kind="invalid_timing"`，不变；
- `ScheduleFailure` → `attempt_kind="valid"` + `failure.kind="deterministic"`，不变；
- `HarnessTimeout`、其他 `HarnessError`（包括新 ordering barrier failure）、unexpected exception → `attempt_kind="infrastructure_error"`、`failure.kind="infrastructure"`、`status="infrastructure_error"`。

新增 `InfrastructureOrderingError(HarnessError)`，`details` 至少含 `stage`（`missing_a_xid|b_barrier|p_barrier|pre_release|post_release|unknown`）、`authority_ordering`、coordinate、a/b/p pid、deadline remaining。catch 顺序必须先 `InvalidTiming`、`ScheduleFailure`，再 `HarnessTimeout/HarnessError`，最后 unexpected。ordering failure 绝不能落入 invalid-timing retry。`sampler/targets/ordering/window/a/b/probe` 等 capture 输入必须在 `try` 前初始化为 `None`/empty，避免 exception handler 自身 `UnboundLocalError`。

## 4. R2 设计：failure-time evidence 与持久化

### 4.1 close 前捕获

在 `concurrency.py` 新增私有 helper：

```python
_capture_inverse_failure_evidence(run, sampler, *, actors, targets, ordering, window, stage)
```

返回 `failure_diagnostic`：

```json
{
  "capture": {"status": "observed|partial|missing", "captured_before_close": true, "duration_ms": 0, "errors": []},
  "stage": "b_barrier",
  "observer_snapshot": {},
  "actor_reports": {"A": {}, "B": {}, "P": {}},
  "actor_phases": {"A": {}, "B": {}, "P": {}},
  "published_not_kept_records": {"A": [], "B": [], "P": []},
  "authority_ordering": {},
  "window": {"summary": {}, "samples": []}
}
```

规则：

1. 在任何 infra exception return 前调用；此时 actors 尚未 close。
2. actor reports 用 `run.actor_reports()` 现场捕获；phases 用现有 `_phase_provider(run)()` 或等价 helper 捕获；published-not-kept 用 `actor.records()` 与 `run.steps` key 差集计算。
3. observer snapshot 使用新增 `WaitEdgeSampler.snapshot_bounded()`。先把现有 `snapshot()` 的 JSON normalization 提取为 shared private builder，sync/bounded 两条路径共用同一 shape；bounded 执行路径使用现有 libpq `send_query()` + nonblocking `poll_result()`，超时后 `cancel()` 并短 drain。上限为固定的 diagnostic capture budget（建议 `_FAILURE_SNAPSHOT_TIMEOUT_S = 1.0`；这是新增诊断预算，不调整任何既有 TimingPolicy 数值）。由于 `send_query` 自身 flush 已有 5s 上界，实现必须在 evidence 中记录各阶段 duration/timeout/cancel result，不得虚称严格 1s wall-clock；若 cancel/drain 后 observer 不可复用，标记 broken/missing，不得继续复用。
4. capture 最多一次、不 retry。任何 capture 异常只追加 `capture.errors` 或 structured missing；原 exception 永远是 `failure.reason`。
5. **不改全局 `ScheduleRun.envelope()` 顺序**。`envelope()` 的 `**extra` 在默认 `actors` 后展开，因此 inverse infra return 可在 `extra` 中显式传 `"actors": failure_diagnostic["actor_reports"]`，只覆盖本次 infra envelope；其他 schedule 的 evidence shape不变，避免 single gate 的额外爆炸半径。
6. infra envelope 顶层增加 `failure_diagnostic` 和上述 pre-close `actors`；成功 envelope也可带 `authority_ordering`，但不得带失败诊断噪声。`actor_close` 继续保留 close/cancel reports，供 reset/next iteration 判断；不要在 diagnostic 内重复 `close_evidence` 字段。

### 4.2 infra iteration document schema

`matrix.py`：

- `ATTEMPT_KINDS` 增加 `"infrastructure_error"`。不改 `CELL_STATES`、不改 `count_iterations()`。由于 `is_valid_iteration()` 已要求 `attempt_kind=="valid"` 且 `execution_observed=True`，infra 自动不计 valid，也不计 invalid。

`checks.py::_schedule_iteration_documents()`：

- 除现有 valid/invalid lists 外，新增消费 `series["infrastructure_errors"]`。注意该 bucket 是 series 停止桶，既可能含真正 infra，也可能含 `attempt_kind="valid" + failure.kind="deterministic"`；文档标签必须从 result 派生，不得一律写 infra。
- 对 `attempt_kind="infrastructure_error"` 或 `failure.kind="infrastructure"` 的 result，生成独立 W4-02 infrastructure diagnostic document：
  - `attempt_kind="infrastructure_error"`；
  - `execution_observed=False`；
  - `construct` 仍为 `inverse-error-lock-retention:COMMIT|ROLLBACK`；
  - `cells=[]`（validator 允许空 list），绝不得生成 `construct_invalid_timing_classified` 或任何 pass cell；
  - `extra.lane_b_result` 为完整 infra result，`extra.infrastructure_diagnostic=True`，并保留 digest/series key；
  - `lock_observation` 使用 `empty_lock_observation()` 后填充可得 actors、wait/tuple evidence；samples 必须按优先级从 top-level `pg_locks_samples`、`failure_diagnostic.window.samples`、`failure_diagnostic.authority_ordering.samples` 防御性提取；不可得字段保持空/None，不伪造；
  - `transaction_observation`、`inverse_observation` 用 empty shape 填充可得 returned outcomes/projections/ledger facts，缺字段保持 structured empty；
  - roles/fixture/environment 与现有 iteration docs 一致；
  - 不复制到 W4-03（现有 inverse-error evidence 只在 W4-02 schedule docs 中展开）。
- 对同 bucket 中的 deterministic result，本 patch 选择持久化但保持真实标签：`attempt_kind` 必须保持 `"valid"`、`execution_observed=False`、`extra.failure_kind="deterministic"`、同样无 pass cell；绝不能误标成 infrastructure。该决定只是补齐 stopped-series diagnostic evidence，不改变 valid counting（`execution_observed=False` 已排除计数）。T4 至少断言一种 deterministic sample 不会被贴上 `infrastructure_error` 标签。

### 4.3 truthful `full_result_location`

最小一致设计：

1. `summarize_schedule_result(result, *, full_result_location=None, full_result_missing_reason=None)` 不再写常量字符串。保留键以便机器检测：只有显式传入真实 path 才写字符串；否则写 `full_result_location=None` 与明确 `full_result_missing_reason`。
2. 把 `run_checks.py` 当前 inline iteration write loop 提取为可复用 helper，建议签名 `write_iteration_documents(writer, documents_by_case, record_write) -> (evidence_write_errors, result_locations)`；`record_write(path)` 继续沿用现有 closure 把成功写出的文件加入 `evidence_sha256/written_paths`，helper 不改变 case ordering、label format（`000001.json`）、validator、O_EXCL 或错误记录语义。`run_checks.py` 与 T4 都调用同一 helper，避免 digest→path wiring 到唯一 full gate 才首次执行。
3. 只有 `writer.write_iteration()` 成功后，才记录 location。digest key 优先使用 document 已携带的 `extra.lane_b_result_sha256`（该 digest 与 summary 的 result hash 来源一致）；没有该字段时才从 `extra.lane_b_result` 重算并记录 `digest_source`。带 `shared_physical_execution_with` 的 W4-03 deep-copy 不覆盖 W4-02 原始 path，避免同一 digest 的 location 歧义。
4. final summary 构造 `concurrency_lane` 时把该 mapping 传入 `summarize_concurrency_facts()`；后者把它传给每个 `summarize_schedule_result()`。build aggregate/schedules document 的早期 summaries 没有已写 path时必须保持 `None`，不得预先声称位置。
5. 对所有 attempt kinds 同样适用；不得只对 infra 特判。路径必须相对于 run_dir，如 `W4-02/000123.json`。T4 必须断言读回文件中的 `extra.lane_b_result_sha256` 等于 summary entry 的 `result_sha256`。

## 5. 窄测试 T1–T5

新增脚本：`v26/w4/repair/inverse_error_ordering_evidence_pin.py`。沿用现有 repair scripts：`sys.path` 指向 `v26/w4`、argparse、artifact JSON 写 `prompt-exports/`、逐项输出 `RESULT T1 PASS|FAIL` … `RESULT T5 PASS|FAIL`。退出码：0 全绿；1 semantic/assertion failure；2 scratch/bootstrap/infrastructure failure。默认命令：

```bash
uv run --frozen python v26/w4/repair/inverse_error_ordering_evidence_pin.py
```

### T1 — 强制 P-first 机制复现

用 scratch PostgreSQL 与内部 setup helpers 手工编排，不改生产 schedule。不能只说“先 dispatch P 再 dispatch B”——那仍是同一个 dispatch race。必须用 mirrored barrier 强制 P-first：

1. A forced-error armed/open transaction；
2. dispatch P，并有界等待 mirrored first-waiter predicate：P 持有 authority coordinate 的 granted tuple lock，同时对 A xid 有 ungranted transactionid wait且 `pg_blocking_pids(P)` 含 A；
3. 只有该 predicate 成立后 dispatch B，并有界等待 B 在同一 tuple 上排到 P 后（同一样本中 P tuple lock仍 granted、B tuple lock ungranted、`pg_blocking_pids(B)==[P]`）；
4. release A，先 `wait_result(P)`，再在 deadline 内 poll 断言 `pg_blocking_pids(B)==[P]` 且 P `state="idle in transaction"`；
5. rollback P 后 B 能完成；最后清理 B/P 并 close。

若 mirrored barrier 未形成，T1 是 infrastructure/assertion failure，不得 release A 后继续碰运气。此测试证明机制，不改变 SQL/entrypoint。

### T2 — inversion/barrier failure 拒绝 release

四组 rejection cases：

1. wrong tuple/relation coordinate；
2. wrong xid 或 xid lock granted 状态错误；
3. cross-sample stitched edges（B 条件只在 sample1、P 条件只在 sample2）；
4. deadline expiry（可与 controlled inversion共用或单独 case；若合并，artifact 必须列明）。

用 synthetic samples 直接测纯 predicate，再用 monkeypatched/fake sampler 或 controlled helper failure 走一次真实 schedule exception path。断言：无 `A-release` step/timeline event；`attempt_kind="infrastructure_error"`；`failure.kind="infrastructure"`；`failure_diagnostic` 存在且含 snapshot或 snapshot-missing、actors、samples。严禁把 synthetic helper 单元结果说成真实 PostgreSQL inversion；T1 才是机制实测。

### T3 — 真实 queue-order regression

COMMIT 50 次 + ROLLBACK 50 次（合计100，可配置但默认不得低于50/50），通过真实 schedule path 运行，kwargs 必须与 Lane C 当前调用一致（包括默认 `arm_mode`；不得为了稳定性改 `arm_mode`）。每次断言：

- `authority_ordering.b_before_p` 与 `p_waits_behind_b` 为 true；
- `b_edge_before_p_dispatch` true、`p_edge_before_a_release` true（它们是 control-flow evidence，但不能替代 lock predicate）；
- 对持久化的 `authority_ordering.samples` 重新运行 `_inverse_first_waiter_facts()` / `_inverse_second_waiter_facts()`，确认对应 barrier sample 仍独立满足全部 tuple/xid/blocker 条件；
- `window.all_required_edges_seen` true；
- semantic outcome 符合 release branch。

任一次失败即 T3 FAIL；修复 narrow-test/implementation 后可在 full gate 前重跑窄测试，这不消耗“一次完整 gate”额度；不得把失败 iteration retry 后当作同次通过。该测试不是 gate，也不改变 authoritative N=10。

### T4 — failure evidence persistence chain

走真实 Lane C 链：`_run_simple_schedule_series → _call_laneb_schedule → _classify_series_result`，把得到的 series 放入 `runner.runtime.concurrency["schedules"]`，再调用 `_schedule_iteration_documents → summarize_concurrency_facts`。这就是权威表述中“run_series→classify”的实际 Lane C 实现；不要直接调用 Lane B `run_series()` 后绕过 classifier。用受控 monkeypatch/helper failure 产生一个 infra result；document 写出必须调用 §4.3 同一个 `write_iteration_documents()` helper，然后在 test artifact 目录重新读 JSON。断言：

- persisted document `attempt_kind="infrastructure_error"`、`execution_observed=False`；
- `extra.lane_b_result.failure_diagnostic.actor_reports` 或 top-level actors 非空；
- `cells` 无 state `"pass"`，尤其无 `construct_invalid_timing_classified`；
- valid count 与 failure 前相同，invalid count 不增加；
- deterministic sample 不会被贴上 `infrastructure_error` 标签；
- summary 中该 result 的 `full_result_location` 指向实际读回的文件；未写成功模拟为 `None` + missing reason；
- 读回文件的 `extra.lane_b_result_sha256` 等于 summary entry 的 `result_sha256`；
- close/cancel evidence 存在。

### T5 — cleanup/reset regression

造成一次 controlled barrier timeout/infra failure。断言 `actor_close` 中 A/B/P（若 P 未 dispatch则标记 absent）均 `closed_cleanly` 或有明确 cancel+close evidence，`thread_alive_after_close=False`，无未说明 worker close error。随后执行 harness reset/next narrow valid iteration，必须成功。该测试证明失败清理不会污染下一次 scratch iteration。

## 6. 实施顺序与 Orchestrate lanes

1. **Lane R1/R2-concurrency（owner: concurrency implementer）**：只改 `v26/w4/harness/concurrency.py`。先加 pure predicate/helper与 bounded snapshot，再接 inverse control flow、exception classification、failure capture；不改全局 `ScheduleRun.envelope()` 顺序，只在 inverse infra `extra` 中覆盖 pre-close actors。交付合同：success envelope 含 `authority_ordering`；infra envelope 含 `failure_diagnostic` + pre-close `actors` + `actor_close`。
2. **Lane R2-persistence（owner: evidence implementer）**：改 `matrix.py`、`checks.py`、`run_checks.py`。依赖 Lane 1 的 envelope shape；三文件必须作为一个 atomic evidence-chain patch 验收。
3. **Lane narrow-tests（owner: test implementer）**：新增 repair script；依赖前两条 lane。可并行先写 skeleton/mocks，但最终断言必须跑真实 scratch。
4. **Gate owner**：窄测试全绿后运行唯一一次 full gate 并保存完整输出/run dir；不得修改代码来“再试一次”。

共享文件冲突规则：`concurrency.py` 只归 Lane 1；`checks.py/matrix.py/run_checks.py` 只归 Lane 2；repair script 只归 Lane 3。任何跨界修改必须停下来合并原因，不得静默扩大 scope。

## 7. 风险与边界情况

- **tuple lock identity normalization**：必须比较 relation oid + page + tuple，不接受 relation name-only。`ctid` parse 失败即 missing。
- **early actor exit / actor absent**：按 infra missing 处理；不得当成 invalid timing。
- **observer capture broken**：诊断只记 missing/error，不覆盖原 failure。cancel/drain 失败也必须进 capture errors。
- **shared deadline budget消耗**：B/P ordering 与 window sampling 共用现有 10s edge budget。若 deadline expiry，分类 infra 而不是延长时间。
- **matrix vocabulary扩展**：新增 persisted evidence value；旧 reader 可能拒绝。W4 是 spike-only authoritative harness，本计划接受该向前演进，不得为兼容旧 reader而伪造 attempt kind。
- **envelope blast radius**：不做全局 reorder；只有 inverse infra envelope 通过 `extra` 覆盖 pre-close actors。若实施者发现 `extra` 不能覆盖（源码当前显示可以），必须停下来重新评估，不得顺手改全局 envelope。

## 8. Gate、green/red 与 closeout

唯一 full gate：

```bash
uv run --frozen python v26/w4/run_checks.py
```

**Green** 只有同时满足：退出码 0、stdout `RESULT PASS`、summary pass、无 evidence-write errors、summary/handoff/log/index 全部写出、green handoff shape成立。green 后只按仓库规则收尾/提交/push（若该 milestone 的测试与工件齐备），不得启动 W5。

**Full-gate red** 包括 nonzero exit、`RESULT FAIL`、任何 unexpected missing、evidence write error、infra timeout复发。Full gate red 时停止本 cycle，保存 run directory/stdout/narrow artifacts；不得重跑 full gate、不得降低 N、不得skip、不得削弱 Lane C、不得把 infra转pass。若同一根因两次 targeted repair 后仍复现，先升级 Oracle root-cause review。

**Narrow-test red** 发生在 full gate 前，不消耗 full-gate 次数。T1–T5任一失败时不得进入 full gate；可以修复 implementation/narrow test 后重跑窄测试，但每次运行必须完整报告 T1–T5，不得把同一失败 iteration retry 后计为通过。

Closeout 必须记录：窄测试命令/退出码/逐项结果、唯一 full gate command/exit/run_id/evidence_dir、cell counts、preauthorized/unexpected missing、R1/R2 文件 diff 摘要、剩余 `missing`（若有）。

## 9. 当前仍标记 missing 的事项

- 无阻碍实施的用户级 missing。
- 实施期需现场确认并写入 closeout 的 bounded fact：`snapshot_bounded()` 的实际 elapsed/cancel/drain 行为；不得以未实测的严格 wall-clock 表述替代机器证据。
- `write_iteration_documents()` 的最终归属（`checks.py` helper 或 `run_checks.py` 私有函数）是 implementation detail；无论归属，T4 与 authoritative gate 必须调用同一实现。
