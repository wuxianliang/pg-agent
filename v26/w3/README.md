# v26 W3 · 错误防火墙与预算 enforcement spike

日期：2026-12-05 · 状态：**完成（spike-only authoritative gate green）** · 性质：spike-grade 验证，不是生产实现或生产启用批准

权威计划：`docs/plans/v26-w3-firewall-budget-plan-repoprompt-2026-12-05.md`。冻结接口：`v26/w3/INTERFACE-FROZEN.md`。

## 不授权边界

即使 gate 已绿，本目录证据也**不授权**生产实现/启用、hard wall-clock guarantee、生产 epoch ticker enablement、生产 host import/capability/resource transfer、nested/reentry、in-backend threaded worker fibers、FATAL/崩溃矩阵、多 backend/platform soak matrix、生产 memory/RSS 阈值、native heap 真实耗尽结论。计划 §13 的 missing/待实测不得被引用为已关闭生产事实。

## Authoritative gate

```bash
uv run --frozen python v26/w3/run_checks.py
```

最终完整实跑：

- run id：`w3-20261205T065150Z-96589x299000`
- exit code：`0`，stdout 末尾 `RESULT PASS`
- evidence：`v26/w3/evidence/w3-20261205T065150Z-96589x299000/summary.json`
- summary SHA-256：`6e6235b04a025ad352bde32063e2aefab80072d6dc797ea5219f15a8ac9943a9`
- 四态：`pass=2100, fail=0, not-applicable=0, missing=113`
- unexpected missing：`0`；evidence write errors：`0`
- preauthorized missing：`W3-MISS-01/02/03/04/05/06/07/08/09/11`
- warmup：`W=3`，3/3 zero-import echo-control success
- handoff：`v26/w3/handoff/w3-to-w7.json` 由本次 authoritative gate 写入，`gate_result=pass_green_spike_only`

## W3 是否完成

**是：按计划开头的 Done-when 合同，W3 spike 可判完成。** 依据是 authoritative gate exit 0 / `RESULT PASS`、trap/受保护普通 PG ERROR/显式 cancel/statement timeout 四类循环均有 30 个 valid iterations、所有预算帽构造在正确阶段 fail-closed或按计划预登记 missing、逐 iteration evidence 已落盘、README/matrix/ledger/handoff 已收尾。

这个“完成”只表示 **spike validation complete**；它不表示生产可实施、生产启用或 hard wall-clock 保证。

## 第二轮反造假修正

14:45 前后的两次 green 候选仍保留一个因果漏洞：spin guest 实际由 coarse epoch deadline trap 打断，随后才观察到 cancel-pending，不能证明 cancel-before-budget。最终 run 已改为 `epoch_deadline_callback` 的 **cancel polling checkpoint**：checkpoint 只在 PostgreSQL cancel/timeout flag 已可见时返回 `UpdateDeadline::Interrupt`，并在 trap 前记录 `observation_point=epoch_checkpoint_before_trap`、`checkpoint_index`、`fuel_limit`、`fuel_remaining`、`watchdog_tick_budget`。comparator 现在要求该 pre-trap checkpoint 位于 `guest_entered` 与 `trap_observed` 之间、fuel 未耗尽、无 watchdog/budget-expiry 事件；early-cancel/no-guest-entry 尝试归类为 `invalid_timing` 且不参与 fail/missing 聚合。最终证据示例：W3-03A checkpoint 5/2000、fuel remaining 约 9.929B/10B、elapsed 约 14ms；W3-03B checkpoint 40/2000、fuel remaining 约 9.39B/10B、elapsed 约 101ms。

## 实测矩阵摘要

| case | valid iterations | 最终状态 | 关键实测 |
|---|---:|---|---|
| W3-01 guest trap | 30/30 | pass | zero-import trap typed `guest_trap`、无 output、事件因果序、fresh Store/Instance、四维存活 |
| W3-02A protected ordinary PG ERROR | 30/30 | pass（含 W3-MISS-01） | test-only host boundary `select 1/0`，source SQLSTATE `22012` 保留，内部子事务回滚，typed `host_sql_error` |
| W3-02B outer PG ERROR | 30/30 | pass | cleanup 后 raw SQLSTATE `38000` 到达客户端，不包装 typed outcome，无授权事实残留 |
| W3-03A explicit cancel | 30/30 | pass | `pg_cancel_backend` 在 guest 活跃窗口命中；in-guest checkpoint 在 wasmtime `Interrupt` trap 前观察到 cancel-pending，fuel 仍剩余，raw SQLSTATE `57014` 到达客户端，不吞为 typed outcome，无 post-cancel guest output，四维存活 |
| W3-03B statement timeout | 30/30 | pass（含 W3-MISS-04） | session `statement_timeout` 在 spin 中触发；in-guest checkpoint 在 trap 前观察到 cancel-pending 且 fuel 仍剩余，raw `57014`，受控 spike timeout window；机器 interrupt-source 区分仍 missing |
| W3-03C cancel/fuel/epoch overlap | 0 required | pass（含 W3-MISS-03） | 记录相邻自然 cancel/epoch evidence；受控 overlap 构造诚实 missing |
| W3-04A missing/nonfinite fuel | 3+3 | pass | admission fail-closed，未进 guest |
| W3-04B fuel exhaustion | 3/3 | pass | spin probe fuel 耗尽 typed `budget_exhausted`，fuel metering，fresh instance |
| W3-04C deadline validation | 3/construct | pass（含 W3-MISS-05/08） | invalid finite/nonfinite deadline fail-closed；hard wall-clock 请求无机器编码，预授权 missing |
| W3-04D memory/table/input/output/serialization caps | 3/cap | pass | correct first failing stage，typed `budget_exhausted`，无未授权效果 |
| W3-04E compile/instantiation caps | 3/cap | pass（含 W3-MISS-06） | cap 机制在 compile/instantiate 正确阶段 fail-closed、backend 不阻塞；deterministic timeout construction 仍 missing |
| W3-04F host SQL time/rows/bytes caps | 3/cap | pass（含 W3-MISS-07） | test-only host SQL boundary 实测 time/rows/bytes cap 在 `host_sql` 阶段 typed `budget_exhausted`；生产适用性 missing |
| W3-04G max nesting depth | 3 | pass（含 W3-MISS-09） | frozen interface 无 nested/reentry 请求形状；nested/reentry closed 保持预授权 missing |
| W3-05 memory/RSS observation | observation row | pass（含 W3-MISS-02/11） | warm baseline + 1005 个 iteration RSS sample + cross-iteration trend；生产阈值/native heap exhaustion missing |

## Lane 状态

- Lane A injectors/catalog：完成；`uv run --frozen python v26/w3/injectors/build_probes.py --check` exit 0 / `RESULT PASS`。
- Lane B pgrx executor：spike-only executor 完成到本 gate 所需范围；生产语义未打开。
- Lane C harness/gate：scratch PostgreSQL/libpq/registry/evidence/comparator/adapter 完整运行；authoritative gate green。

## 收尾工件

- conformance matrix：`docs/reviews/v26-w3-conformance-matrix-2026-12-05.md`
- deviation ledger：`docs/reviews/v26-w3-deviation-ledger-2026-12-05.md`
- gate 缺陷记录与最小复现命令：[docs/reviews/v26-w3-gate-defects-2026-12-05.md](../../docs/reviews/v26-w3-gate-defects-2026-12-05.md)（DEF-W3-R01..R05；§10 为只读复现命令；修复前绿灯仅是比较器输出）
- gate-generated W7 handoff：`v26/w3/handoff/w3-to-w7.json`

## 本地纪律

按用户本轮明确要求：未提交、未 push；未修改 `v26/w2/**`、`v26/z*/**`、`v26/contracts/**`、`v26/designs/**`。
