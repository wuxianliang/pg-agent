# v26-W3 错误防火墙与预算 enforcement — deviation ledger

日期：2026-12-05 · 状态：**完成（spike-only authoritative gate green）** · 性质：spike 台账，不是生产批准

最终 authoritative run：`w3-20261205T065150Z-96589x299000`，exit 0 / `RESULT PASS`；`pass=2100, fail=0, not-applicable=0, missing=113`；unexpected missing `0`；evidence write errors `0`。

| id | 项 | 状态 | 影响 / 处置 |
|---|---|---|---|
| DEV-W3-1 | WI1 scaffold gate 红态 | RECORDED_PROCESS | 初跑只证明骨架；后续被真实 matrix 取代 |
| DEV-W3-2 | Lane A artifact/catalog reproducibility | RECORDED_SPIKE_LIMIT | `build_probes.py --check` PASS；不证明生产 runtime |
| DEV-W3-3 | wasmtime 44 component Instance 为 Store-owned 轻量句柄 | RECORDED_LIMIT | fresh evidence 使用 spike-local Store/Instance id 与 teardown events，不谎称独立 deallocation API |
| DEV-W3-4 | 多次整合性 red gate 用于排错 | PROCESS_DEVIATION | 为接入真实 matrix 进行了多次红态整合运行；最终结论只取 `w3-20261205T065150Z-96589x299000` |
| DEV-W3-5 | deterministic rows 曾先局部 pass | RECORDED_PROCESS | 中途 W3-01/02A/02B/04B 局部 pass 未被当作 green-gate 授权 |
| DEV-W3-6 | cancel/timeout 与 budget matrix 已接入 | CLOSED_FOR_SPIKE | 最终 run 全部 case state pass；剩余限制只以 preauthorized missing 表达 |
| DEV-W3-7 | warmup 为 W=3 | RECORDED_FIX | 最终 warmup 3/3 zero-import echo-control success |
| DEV-W3-8 | not-applicable 最终为 0 | RECORDED_ACCOUNTING | 对 construct-specific  accounting，没有用 NA 顶替必跑项：能由 closed-interface/sibling-construct evidence 支持的 cell 记录为 pass；不能构造的 hard/nested/overlap 面记录为预授权 missing。此举不改变生产边界 |
| DEV-W3-9 | 用户本轮禁止提交/推送 | RECORDED_CONSTRAINT | 未 commit、未 push；v26/w3 仍按用户要求保持本地工作区状态 |
| DEV-W3-10 | 首轮 green 候选的 cancel 因果不足与 invalid-timing 聚合问题 | CLOSED_FOR_SPIKE | 反造假发现 spin 曾由 coarse epoch deadline trap 打断后再观察 cancel，不能证明 cancel-before-budget；最终改为 epoch-callback cancel polling checkpoint，要求 pre-trap cancel/fuel evidence，并把 invalid_timing 从 fail/missing 聚合中排除。最终 run `w3-20261205T065150Z-96589x299000` 全部通过 |

## 预授权 missing 的证据化保留

以下条目在最终 `summary.preauthorized_missing` 中列出；每条都不是“尚未实现”，而是有明确 spike 构造边界或生产外推边界。

| ID | 证据化原因 |
|---|---|
| W3-MISS-01 | W3-02A 的 host boundary 是 test-only probe/import；它证明 protected ordinary PG ERROR 防火墙行为，但 frozen spike 没有生产实际 host-import entry，因此不能证明生产入口。 |
| W3-MISS-02 | W3-05 只采样 scratch PostgreSQL backend process RSS（1005 个点）并报告趋势；没有 PG memory context 归因、allocator 归因或生产阈值/容许区间。 |
| W3-MISS-03 | explicit cancel/statement timeout hit 已真实构造，但 executor 没有 interrupt-safe classification barrier/hook 能冻结 cancel、fuel、epoch 在同一竞态点的状态；观测到的是相邻自然 cancel/epoch evidence，不是受控 overlap，因此 overlap construction、overlap-specific priority 与 no-misclassification 不关闭。 |
| W3-MISS-04 | PostgreSQL client/error path 与 spike events 对 explicit cancel 和 statement_timeout 都只暴露 `57014`/cancel-pending 类事实；没有机器可读 interrupt-source 字段，文本只能作辅助，不能机器区分来源。 |
| W3-MISS-05 | frozen `budget_context` 只有 finite wall-clock deadline 字符串，没有 hard-wall-clock 请求的机器编码/入口；因此不存在可被 spike executor 正确识别并拒绝的 hard-vs-coarse 请求。invalid/nonfinite deadline 已实测 fail-closed，但 hard request rejection 不可构造。 |
| W3-MISS-06 | compile/instantiation cap 机制用零/极低 cap 证明了 correct-stage fail-closed 与 backend 不阻塞；但没有受控 compiler/instantiation slowdown shim 或 deterministic timeout construction，不能声称真实超时构造。 |
| W3-MISS-07 | host SQL time/rows/bytes caps 通过 test-only host boundary 实测（`pg_sleep`、`generate_series`、`repeat` 及 `host_sql_measurements`）；没有生产 host import/capability/resource transfer 入口，因此不证明生产适用性。 |
| W3-MISS-08 | epoch ticker/callback 是 backend-local spike placeholder/coarse checkpoint 机制；没有生产 enablement、signal/mask hardening、多 backend/platform soak 或 ticker pathology 补证。 |
| W3-MISS-09 | frozen interface 没有 nested/reentry 请求形状，`max_nesting_depth` 只是 flat integer cap；nested/reentry 与 in-backend threaded worker fibers 按计划关闭且未构造。 |
| W3-MISS-11 | RSS 观测不等于 native heap/OOM killer/真实内存耗尽；spike 没有 allocator-level exhaustion injection。 |

## 未 emitted 但仍开放的计划 missing

`W3-MISS-10/12/13/14/15` 没有对应 emitted gate cell，因此不出现在本次 `summary.preauthorized_missing`；这不表示关闭：

- W3-MISS-10 FATAL/crash/restart/fast-shutdown 仍属后续/补证；
- W3-MISS-12 生产 SQLSTATE/typed-error metadata 精确映射仍未关闭；
- W3-MISS-13 生产 host import/capability/resource transfer/handle 生命周期仍未关闭；
- W3-MISS-14 多 backend overlap、signal/mask hardening、ticker pathology、soak/load、platform matrix 仍未关闭；
- W3-MISS-15 cancel 在 host import/host call 阻塞路径中的完整行为仍未关闭。

## 收尾判定

Authoritative gate green，W3 spike 完成。所有生产语义、hard wall-clock、生产 epoch、生产 host/capability、nested/reentry、FATAL/crash、多 backend/platform、生产 memory/native heap 结论仍被明确禁止外推。未提交、未推送。
