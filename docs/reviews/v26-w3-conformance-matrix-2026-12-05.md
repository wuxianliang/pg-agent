# v26-W3 错误防火墙与预算 enforcement — conformance matrix

日期：2026-12-05 · 状态：**完成（spike-only authoritative gate green）** · 性质：spike 证据矩阵，不是生产批准

正式命令：`uv run --frozen python v26/w3/run_checks.py`

最终 run：`w3-20261205T065150Z-96589x299000`，exit 0 / `RESULT PASS`；四态 `pass=2100, fail=0, not-applicable=0, missing=113`；unexpected missing **0**；evidence write errors 0。全部 missing 均匹配计划预授权 ID：`W3-MISS-01/02/03/04/05/06/07/08/09/11`。

## Case 状态

| case | 要求 | 最终实测 | 状态 |
|---|---:|---:|---|
| W3-01 guest trap | N=30 | 30 valid | pass |
| W3-02A protected ordinary PG ERROR | N=30 | 30 valid | pass；生产实际入口仍 W3-MISS-01 |
| W3-02B outer PG ERROR / abort | N=30 | 30 valid | pass |
| W3-03A explicit cancel | N=30 | 30 valid | pass；in-guest checkpoint pre-trap、fuel 未耗尽、57014 raw、不 typed、无 post-cancel output、四维存活 |
| W3-03B statement timeout | N=30 | 30 valid | pass；source machine distinction 仍 W3-MISS-04 |
| W3-03C cancel/fuel/epoch overlap | R≤10，0 required valid | 1 observation row | pass；受控 overlap/priority/no-misclassification 仍 W3-MISS-03 |
| W3-04A fuel missing/nonfinite | 3/construct | 3+3 valid | pass |
| W3-04B fuel exhaustion | 3 | 3 valid | pass |
| W3-04C deadline invalid/hard-wall-clock | 3/construct | 3/construct valid | pass；hard request encoding W3-MISS-05、production epoch W3-MISS-08 |
| W3-04D memory/table/input/output/serialization caps | 3/construct | 3/construct valid | pass |
| W3-04E compile/instantiation caps | 3/construct | 3/construct valid | pass；deterministic timeout construction W3-MISS-06 |
| W3-04F host SQL time/rows/bytes caps | 3/construct | 3/construct valid | pass；production applicability W3-MISS-07 |
| W3-04G max nesting depth | 3 | 3 valid | pass；nested/reentry closed W3-MISS-09 |
| W3-05 memory/RSS observation | 贯穿循环 | 1005 RSS samples + trend | pass；production threshold/native heap W3-MISS-02/11 |

## 关键绿色证据

1. **四类 N=30 循环全部满足**：trap、protected PG ERROR、explicit cancel、statement timeout 均为 30/30 valid iterations。
2. **cancel-before-budget 主路径已真实构造**：observer 在 target backend guest-active 窗口调用 `pg_cancel_backend`；executor 的 epoch callback 只把 coarse epoch 用作 cancel polling checkpoint，在 PostgreSQL cancel flag 可见时于 guest 内返回 interrupt，并在 `trap_observed` 前写入 `cancel_pending_observed(observation_point=epoch_checkpoint_before_trap)`；证据包含 checkpoint/watchdog tick、fuel limit/remaining，comparator 要求 pre-trap 因果序、fuel 未耗尽且无 watchdog/budget expiry。executor teardown 后 rethrow，client 看到 SQLSTATE `57014`；无 typed outcome、无 post-cancel guest output，四维存活 pass。
3. **statement_timeout 主路径已真实构造**：session timeout 在 spin probe 中触发，in-guest checkpoint 在 trap 前观察到 cancel-pending 且 fuel 未耗尽，最终达到 client `57014`；但 PostgreSQL/spike evidence 不提供机器可分辨 interrupt source，故 W3-MISS-04 保留。
4. **预算帽 fail-closed**：memory/table caps 在 `guest_call`，input 在 `admission`，output 在 `output`，serialization 在 `serialization`，compile/instantiation 在对应早起阶段，host SQL time/rows/bytes 在 `host_sql` 阶段 typed `budget_exhausted`。
5. **host SQL caps 是 test-only 实测不是生产证明**：`pg_sleep`/`generate_series`/`repeat` 通过 test-only host boundary 触发并记录 `host_sql_measurements` 与 `host_sql_budget_exceeded`。
6. **memory/RSS 是观测报告**：最终 observation row 聚合 1005 个 scratch backend RSS samples，报告 min/max/delta；不设置、不证明生产阈值。

## 预授权 missing 覆盖

| ID | 最终意义 |
|---|---|
| W3-MISS-01 | W3-02A 只证明 spike-only protected boundary，不证明生产实际入口 |
| W3-MISS-02 | RSS 趋势不推出 PG memory context/RSS 生产阈值 |
| W3-MISS-03 | 受控 cancel/fuel/epoch overlap 构造与 overlap-specific priority/misclassification 不关闭 |
| W3-MISS-04 | statement timeout 与显式 cancel 的机器可分辨 interrupt source 不关闭 |
| W3-MISS-05 | hard-wall-clock 请求无 frozen machine encoding，不能构造/拒绝 hard-vs-coarse 请求 |
| W3-MISS-06 | compile/instantiation timeout deterministic construction 不关闭；zero-cap 只证明机制 |
| W3-MISS-07 | host SQL caps 只证明 test-only boundary，不证明生产入口/适用性 |
| W3-MISS-08 | backend-local spike ticker 不授权生产 epoch enablement |
| W3-MISS-09 | nested/reentry/threaded worker fibers 保持关闭，未构造 |
| W3-MISS-11 | native heap/OOM killer/真实内存耗尽未构造 |

`W3-MISS-10/12/13/14/15` 没有对应 emitted gate cell，因此不在本次 `summary.preauthorized_missing` 列表中；它们仍然是开放的生产/后续补证边界，不得被本 green gate 关闭。

## 结论

W3 spike 按 authoritative contract 完成。W7 只能使用 `v26/w3/handoff/w3-to-w7.json` 中列出的 spike invariants，且必须保留所有 forbidden dependencies 与 preauthorized missing 边界。
