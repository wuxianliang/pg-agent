# v26-Z4 epoch 中断机制 spike — conformance matrix

更新：2026-12-04（WI5 closeout）；2026-12-05 owner-resolution documentation addendum；2026-12-05 independent-review caveat/procedure addendum。WI5 实施/审阅范围为 `v26/z4/`、`v26/designs/epoch-interrupt-decision-v1.md`、本 review 与 deviation ledger；此前 2026-12-05 owner-resolution 修改范围仅为该 decision、本 review、deviation ledger 与 `v26/z4/README.md` 四个文档；本次 independent-review addendum 只做文档 caveat/procedure 登记，未重跑实验、未修改 runner/probe/candidate/evidence。状态：Z4 spike 最终矩阵与裁决文档已 closeout；owner semantic/direction 已于 2026-12-05 解决；**不是生产 `pgagent_wasm` 批准、不是生产启用批准、不是 Z1b 合同升版**。

## 正式 gate

正式命令（仓库根，严格形式）：

```bash
uv run --frozen python v26/z4/run_checks.py --matrix
```

最终干净重跑：run id `matrix-20261204T150944Z`，exit code **0**，开始 `2026-12-04T15:09:44.241Z`，结束 `2026-12-04T15:11:13.273Z`。机器汇总位于 `v26/z4/evidence/wi3-final-summary.json`、`v26/z4/evidence/matrix-summary.json`、`v26/z4/evidence/matrix-command-log.json`。

最终矩阵计数严格为：`pass=38`、`not-applicable=1`、`fail=0`、`not-executed/missing=0`。必测承重格 `L2`/`L4`/`L6`/`L8`/`L9` 在修正后的干净重跑中全部为 `pass`。

注意：`run_checks.py` 的 matrix 路径的机器完成证据是 exit 0 与上述计数；smoke/gate 叙述中常见的 `RESULT PASS` 或「矩阵完整」只表示预注册矩阵被填满且 harness 自洽。**It is not production approval, and the matrix itself was not owner approval.** 2026-12-05 owner resolution 是后续记录在 decision addendum 与本 review 中的 semantic/direction 裁决；它不 retroactively 把 matrix 改写为 owner approval artifact，也不表示 hard wall-clock 安全证明（the epoch ticker is not hard wall-clock enforcement），并且不消除 WI3 过程偏差。2026-12-05 independent review 另外登记：matrix exit status may not fail on ordinary `fail` rows，因此 exit 0 单独不是 future correctness gate；本次结论依赖逐 row state 与上述 machine counts，而不是只靠 exit 0。

证据隔离事实：clean rerun 前，`matrix_runner.py` 将既有 per-case evidence 归档到 `v26/z4/evidence/archive/matrix-20261204T150944Z/preexisting-case-evidence/`，将既有 top-level matrix command artifacts 归档到 `v26/z4/evidence/archive/matrix-20261204T150944Z/preexisting-command-artifacts/`；最终 `v26/z4/evidence/cases/<case>/` 目录只含本 run id 产物。registry 备份为 `v26/z4/evidence/case-registry-before-matrix-20261204T150944Z.json`；`v26/z4/evidence/matrix-updates.jsonl` 是 append-only 更新记录。该 archive 保存的是 clean rerun 前仍存在的版本，**不能恢复更早已被覆盖/commingled 的完整首次失败 rows**；其中若干 pid/boot-specific exit JSONLs 是有用的 partial raw evidence，但不能等同完整 first-attempt raw rows。

## 结果语义

机器 case state 只能使用下列精确小写 token；本 matrix 的 uppercase 结果列是 review 汇总标签，不是机器 state 的同义词：

- `pass` — 实际执行且满足预注册谓词；在显式 `capture-only` 行中仅表示物理结果完整捕获/分类；
- `fail` — 实际执行且违反预注册谓词；crash/deadlock/misclassification 等负面事实是有效证据；
- `not-applicable` — 有证据支持的结构性不适用；
- `not-executed/missing` — 未执行或证据不足。

`capture-only` 行中的 `pass` 不表示行为安全。最终矩阵无 `fail`、无 `not-executed/missing` 是完整性事实，不是生产安全性证明。

requirements 表中的 uppercase labels 只是 review 汇总：`PASS` 表示该要求在本 closeout 范围内有支持证据；`PASS_LIMITED` 表示证据成立但边界显著；`PASS_WITH_PROCESS_LIMIT` 表示最终 rerun 通过但受 WI3 完整 first-attempt rows 不可重建/commingled 与修正后 harness 限制；`RECORDED`/`RECORDED_OPEN_RISK` 表示事实或风险已记录；`OPEN_OWNER` 表示除已解决的 semantic/direction 外仍有 owner-specific gate 未关闭；`OWNER_RESOLVED` 表示 owner 已于 2026-12-05 解决 semantic/direction 问题，但不构成生产实施/启用/合同批准；`OPEN_ENABLEMENT` 表示 direction 虽已定，但生产启用、合同升版、外部执行体验证或补证 gate 仍开放；`OPEN_PROCEDURE` 表示 downstream repeatability/P0 的 runner/gate procedure 问题仍开放；`NOT_GRANTED` 表示明确未批准；`N/A` 表示该要求对 Z4 spike 结构性不适用。它们不是机器 case state。

## WI3 过程偏差与置信度约束（显著记录）

WI3 不是一次性无污染证据链。`v26/z4/wi3-rerun-disposition-ledger.md` 明确承认：初版 formal runner 复用固定 case directories 且未归档，首次失败的 L4/L8/L9、first L6 attempts、first manual/ticker incidents、CTRL-PERSISTENT-BASELINE intermediate overwritten attempts、early artifact-control harness failures 的**完整 first-attempt rows** 被后续 rerun 覆盖/commingled，不能完整重建。2026-12-05 independent-review correction：不应再说所有 first-attempt exit JSONLs 均不可恢复；若干 pid/boot-specific `z4-exit-pid*-boot*.jsonl` artifacts 在 pre-clean-rerun archive 中幸存，是有用的 partial raw evidence。但固定目录复用使它们可能跨 attempts commingled，既不能替代完整 first-attempt raw rows，也不能单独证明所有 exact error strings/causal chains。`v26/z4/wi3-progress.md` 只保留部分 checkpoint/transcript 事实；它们同样不是 raw evidence 的替代品。

这些首次失败被分类为 harness/probe defects，而不是 candidate-valid failures：例如 armed idle Store 未安装 fuel、manual increment 发生在 deadline installation 前、followup hello 在无 fuel engine 上错误安装 fuel、SIGSEGV injection 因 harness pid/connection defect 未真正发生、classification 读取错误字段。最终 clean rerun 前已加入 evidence isolation/archive correction。2026-12-05 independent-review caveat 进一步区分分类强度：`CTRL-PERSISTENT-BASELINE` 的 first-failure 分类最强，因为有 surviving pre-fix result；L6 non-injection 本身由 surviving normal-exit artifacts 较好支持。对 `CTRL-EPOCH-TICKER-BASELINE` exact first-failure root cause、L4/L8/L9 exact prepare/followup error strings、`CTRL-ARTIFACT-INTEGRITY` early exception details、L6 exact `ps`/connection-close chain，必须附加更强 caveats；这些 exact historical classifications are not uniformly proven。

因此，本 closeout 的置信度措辞必须是：**最终矩阵 `not-executed/missing=0`；它足以支持两个分离的窄结论：在修正后 harness、macOS arm64 锁定环境、单次干净重跑中，backend-local epoch ticker 可 coarse/best-effort 地中断 continuous zero-import guest execution；per-Store deadline selectivity 仅由 host-external same-Engine/two-Store wasmtime primitive probe 证明。** 2026-12-05 independent-review disposition：final narrow-spike pass may be maintained；仅就 narrow spike semantics，不要求 full repetition 或 mandatory targeted rerun。与此同时，final pass 仍只是 narrow corrected-harness single-sample evidence，不是 production approval，不能 retroactively 证明被覆盖/commingled 的首次失败不含 candidate 缺陷，也不足以支持高保证生产生命周期断言。exact first-failure causes unproven 本身不把最终行改为 fail/suspect；高保证/P0 引用必须携带 caveats，若未来需要更高保证或有具体争议，targeted rerun 是显式下游 gate 决定而不是 retroactive status change。

## 要求对照表

| 合同/协调者要求 | 实现与当次证据 | 结果 |
|---|---|---|
| WI1 预注册设计、registry、状态词汇 | `v26/z4/experiment-design.md` 与 `v26/z4/case-registry.json` 固定 39 个 case、四态词汇、 mandatory L2/L4/L6/L8/L9 规则；执行未新增即兴 case | PASS |
| 正式 matrix 命令 exit 0 | `uv run --frozen python v26/z4/run_checks.py --matrix`；run id `matrix-20261204T150944Z`；exit 0 | PASS |
| 四态矩阵填满 | 39 cases：`pass=38`、`not-applicable=1`、`fail=0`、`not-executed/missing=0`；唯一 `not-applicable` 是结构性 `S1-NESTED-SHAPE` | PASS |
| mandatory L2/L4/L6/L8/L9 | 五格均执行并在修正后 clean rerun 为 `pass`；受完整 first-attempt rows 不可重建/commingled 与单次 clean-rerun 限制 | PASS_WITH_PROCESS_LIMIT |
| evidence isolation/archive correction | clean rerun 前归档 pre-existing case dirs/top-level artifacts；最终 case dirs 只含本 run id 产物 | PASS |
| fixed artifact integrity | finite component SHA-256 `557d7ec474fe2912992bf58e498738f87e559d014f895c68c7d6156360675d1b`；spin component SHA-256 `49368b5c69244c9f6fe7b2ea8789257010342eea87253ab4fae413fb8e0d6822`；`CTRL-ARTIFACT-INTEGRITY` 为 `pass`；早期 artifact-control harness failures 的完整 first-attempt row 已被覆盖/commingled，exact early exception details are not uniformly proven，最终值只代表 corrected clean rerun | PASS_WITH_PROCESS_LIMIT |
| L1–L9 lifecycle matrix | 10 个 lifecycle-related cases（含 L2 positive control）全部 `pass`；详见下文逐行统计 | PASS_WITH_PROCESS_LIMIT |
| 固定 process-wide trap policy | 主 lifecycle policy 固定 `macos_use_mach_ports=false`、`signals_based_traps=false`；其他精确 bool 组合只有单行 control，不是 lifecycle proof | PASS |
| mixed trap configuration 边界 | 四个 mixed hazard rows 完整捕获；`HAZ-MIX-M0S0-THEN-M1S1` 为 backend signal/connection-loss，其余本次 controlled trap；混合配置仍禁止 | RECORDED |
| S1 selective interruption | host-external same-Engine/two-Store probe `pass`；worker A +5 ticks 在 75 ms 结束，worker B +30 ticks 在 434 ms 结束，均 `Trap::Interrupt`；只证明 wasmtime primitive selectivity | PASS_LIMITED |
| S1 nested/reentry 边界 | `S1-NESTED-SHAPE` 为结构性 `not-applicable`；`S1-FUTURE-REENTRY` serialized simulation 为 `pass` 但不授权 nested execution | RECORDED |
| S2 epoch trap/F5 分类 | zero-import spin 产生 structured `Trap::Interrupt`；probe boundary SQLSTATE `53000`/class `budget_exhausted_epoch`；无 guest continuation/output | PASS |
| S2 cancel 交互 | host-import cancel/statement_timeout 保真 `57014`；tight-loop + epoch/fuel 中 prior cancel 优先，最终 `57014`；zero-import no-interrupt negative control 显示 pg_cancel 2000 ms 内不终止 continuous guest | PASS_LIMITED |
| S3 ticker PG API boundary | 静态 audit + 动态执行一致：ticker 只用 Rust/wasmtime primitives，signal mask rc=0，residue clean；两个 deliberate hazard rows 为 capture-only `no-immediate-symptom`，不是安全证明 | PASS_LIMITED |
| other-watchdog form map | `WDG-CANDIDATE-FORM-MAP` 填满三候选输入；独立 in-library other watchdog 被拒 | PASS |
| P3 fuel/wall-clock calibration | 三个 P3 rows 全部 `pass`，各 48/48 measurement rows；distribution-only method 成文；不得作为 SLA | PASS_LIMITED |
| M3 裁决成文 | `v26/designs/epoch-interrupt-decision-v1.md` 成文/定稿：2026-12-04 evidence verdict 为 `conditional owner decision`，并加入 2026-12-05 owner-resolution addendum | PASS |
| owner wall-clock semantic/direction 裁决 | 2026-12-05 owner resolution：普通库内执行为 coarse/nondeterministic/best-effort epoch interruption 且 fuel mandatory；该语义不是 hard wall-clock guarantee；backend-local epoch ticker 仅为 P0 设计方向；hard wall-clock 调用必须库内拒绝或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor；nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭 | OWNER_RESOLVED |
| Z1b enforcement-strength contract upgrade | owner resolution 不是合同升版；Z1b contract upgrade 未执行，生产启用前必须按 roadmap §9 完成 | OPEN_ENABLEMENT |
| external executor implementation/validation | hard-wall-clock routing policy 已解决，但 external executor 设计、termination/fence evidence、unknown outcome semantics 与独立验收均未完成；当前不得声称已有可用生产 external executor | OPEN_ENABLEMENT |
| production enablement / 补证 gates | 生产启用未批准；epoch+fuel concurrent matrix、signal/mask hardening、ticker failure injection、cancel/termination paths、target-platform/release matrix、independent review/repeatability 等补证 gates 仍开放 | OPEN_ENABLEMENT |
| Z1b 合同影响评估 | decision §11 明确不改变数据形状、不改变 meet 代数、未修改 Z1b；enforcement-strength 升版必须走 owner/roadmap §9 | PASS |
| 停止条件核对 | 未触发「三候选全部不可接受」；owner semantic/direction decision 已于 2026-12-05 resolved；per-Store primitive selectivity 未失败但范围有限；最终 execution matrix 无红格；enablement/contract/external-executor gates 仍开放 | OWNER_RESOLVED |
| 负证据/边界声明 | macOS-only、host-external S1 非 PostgreSQL 集成证明、capture-only 非安全证明、mixed config 禁止、P3 非 SLA、native heap 未覆盖、direct SQL cancel 限制均已写入 | RECORDED |
| WI3 process deviations | 完整 first-attempt rows 不可重建/commingled、若干 pid/boot-specific exit JSONLs 仅作 partial raw evidence、harness/probe defect 分类强度不均、archive/rerun provenance 已显著记录；置信度受限但 final narrow-spike pass maintained with caveats | RECORDED_OPEN_RISK |
| corrected-runner future gate hazards | 2026-12-05 independent review 登记三项 downstream repeatability/P0 procedure hazards：`harness-evidence.json` 未纳入 `artifact_hashes`（hashes 在写入前计算）；manual-control duration 读取 `elapsed_ms` 而 fact 为 `duration_ms`；matrix exit status 可能不会因 ordinary `fail` rows 失败。本次未修改 runner/probe code；详细关闭责任见 deviation ledger PROC-Z4-11/12/13 | OPEN_PROCEDURE |
| 生产批准 | 未批准生产 `pgagent_wasm`、未批准 probe-local SQLSTATE `53000` 为生产合同、未批准 probe-only exit hook 作为生产 hook | NOT_GRANTED |
| SQL_LOAD_ORDER | Z4 是 spike/scratch probe，不注册进 v8 `SQL_LOAD_ORDER` | N/A |
| 用户当前约束 | 2026-12-05 owner-resolution update 仅写 decision document、conformance matrix、deviation ledger、Z4 README；未重跑实验、未修改 contracts/code/harness/evidence、未 stage、未 commit、未 push | PASS |
| 2026-12-05 independent-review documentation update | 本次只写 conformance matrix、deviation ledger、`v26/z4/wi3-rerun-disposition-ledger.md` 与必要的 Z4 README caveat/pointer；未重跑实验、未修改 runner/probe/contracts/code/evidence/case artifacts、未 stage、未 commit | PASS |

## L1–L9 matrix 统计与位置

Lifecycle-related rows 共 10 个（L1–L9 + `L2-POSITIVE-CONTROL`）：`pass=10`、`fail=0`、`not-applicable=0`、`not-executed/missing=0`。逐 case machine result 位于 `v26/z4/evidence/cases/<lowercase-case-id>/result.json`。`*` 表示该行属于受 WI3 harness/probe-defect、首次尝试证据被覆盖或不完整影响的 corrected clean rerun evidence；它不是机器 state 的一部分。

| row | final machine state | key facts | result location |
|---|---|---|---|
| L1 | `pass` | `shared_preload_libraries` postmaster 未初始化 engine/ticker；首次 backend wasm use 才 lazy 创建 | `v26/z4/evidence/cases/l1/result.json` |
| L2 | `pass` | normal/preload 两阶段均无跨 fork 继承；backend-local engine/ticker identity 按 pid/boot 区分；positive control 证明检测灵敏度 | `v26/z4/evidence/cases/l2/result.json` |
| L2-POSITIVE-CONTROL | `pass` | postmaster 预制 engine 在两个 backend 中可见，证明 inspection 不是只会阴性 | `v26/z4/evidence/cases/l2-positive-control/result.json` |
| L3 | `pass` | 5/5 fresh backends first-use lazy creation；warm reuse 未创建第二个 engine；fresh Store/Instance per typed call | `v26/z4/evidence/cases/l3/result.json` |
| L4* | `pass` | 5/5 正常 backend exit 完成真实 ticker join；harness 毫秒记录 join latency 0 ms，远小于 2000 ms threshold；exit event 顺序完整 | `v26/z4/evidence/cases/l4/result.json` |
| L5 | `pass` | 普通 protected PostgreSQL ERROR 与 guest trap 后同 backend engine/ticker 可被后续 fresh Store 使用；PostgreSQL residue checks clean | `v26/z4/evidence/cases/l5/result.json` |
| L6* | `pass` | controlled FATAL 与经身份核验的外部 SIGSEGV 均被捕获；postmaster/fresh backend recovery 成立，restart cycle 不超过 2；不证明 crash 进程内 cleanup | `v26/z4/evidence/cases/l6/result.json` |
| L7 | `pass` | fast restart 后旧 backend exit 被分类，新 backend 独立 lazy 创建并返回 exact hello | `v26/z4/evidence/cases/l7/result.json` |
| L8* | `pass` | 4/4 overlapping backends 有独立 backend-local engine/ticker，均独立 `Trap::Interrupt`、SQLSTATE `53000`、class `budget_exhausted_epoch`；SQL total duration 约 410–431 ms；`consume_fuel=false` 用于归因 epoch | `v26/z4/evidence/cases/l8/result.json` |
| L9* | `pass` | 10/10 idle backend close path 完成可分类真实 ticker join；join latency 毫秒记录 0 ms、事件顺序精确 | `v26/z4/evidence/cases/l9/result.json` |

L1–L7/L9 的 PostgreSQL-side config echo 为 `epoch_interruption=true, consume_fuel=true`；L8 为 `epoch_interruption=true, consume_fuel=false`。因此矩阵有 sequential/single-backend combined epoch+fuel lifecycle evidence，但**没有 overlapping concurrent backends 同时启用 epoch+fuel 的专门重复矩阵**。L4/L9 的 `before_shmem_exit` + pre-opened JSONL 是 probe-only observation channel，不是生产 hook 批准。

2026-12-05 independent-review row-level caveat：L4/L8/L9 的 final corrected-row passes maintained，但 exact first-failure prepare/followup error strings are not uniformly proven；L6 non-injection 本身由 surviving normal-exit artifacts 较好支持，但 exact `ps`/connection-close chain 仍需 caveat。上述 caveats 不改变本表任何 final machine state，也不要求为 narrow spike semantics 做 full repetition 或 mandatory targeted rerun。

## S1–S3 统计与位置

S1/S2/S3 相关 rows 共 11 个：`pass=10`、`not-applicable=1`、`fail=0`、`not-executed/missing=0`。核心 `S1`、`S2`、`S3` 全部为 `pass`。

- **S1 host-external selective interruption**：一个 wasmtime Engine、两个独立 Store/Instance/worker；worker A deadline +5 ticks，从 probe start 到 end 75 ms，落在预注册 40–150 ms 窗口；worker B deadline +30 ticks，end 434 ms，未在 200 ms 前受 A 影响，落在 250–500 ms 窗口。两者均为 `Trap::Interrupt`。位置：`v26/z4/evidence/cases/s1/result.json`。这是 wasmtime primitive isolation evidence，**不是 PostgreSQL backend lifecycle/integration、nested shape、future reentry 或 in-backend threaded worker proof**。
- **S1 nested/reentry**：`S1-NESTED-SHAPE` 为 `not-applicable`，因为当前 v26/P0 没有已支持 nested concurrent shape；`S1-FUTURE-REENTRY` serialized simulation 为 `pass`，inner `Trap::Interrupt`、outer 在更长 deadline 前完成，但只作 future-reentry-only evidence。位置：`v26/z4/evidence/cases/s1-nested-shape/result.json`、`v26/z4/evidence/cases/s1-future-reentry/result.json`。
- **S2 epoch/F5**：无 prior cancel 的 epoch interruption 是 structured `Trap::Interrupt`，probe boundary SQLSTATE `53000`/class `budget_exhausted_epoch`，无 guest continuation/output。位置：`v26/z4/evidence/cases/s2/result.json`。
- **S2 cancel interaction**：host-import `pg_cancel_backend` 与 `statement_timeout` 均在 bound 内终止并保真 outer SQLSTATE `57014`；tight-loop + epoch 的 cancel observation delay 为 340244000 ns，最终 `57014`/`cancel_with_epoch_interruption`；tight-loop + fuel 的 delay 为 613441000 ns，最终 `57014`/`cancel_with_fuel_interruption`；无 epoch/fuel negative control 中 pg_cancel 后 2000 ms 内未终止，harness identity-check 后 SIGKILL 清理。位置：`v26/z4/evidence/cases/s2-host-cancel/result.json`、`v26/z4/evidence/cases/s2-guest-cancel-epoch/result.json`、`v26/z4/evidence/cases/s2-guest-cancel-fuel/result.json`、`v26/z4/evidence/cases/s2-guest-no-interrupt/result.json`。
- **S3 ticker boundary**：静态 audit 与动态运行一致：ticker 模块无 pgrx/pg_sys/SPI/memory-context 引用，只使用 `Engine::increment_epoch` 与 Rust-owned synchronization/time primitives；signal mask rc=0，epoch interruption 工作，PostgreSQL residue clean。两个 hazard rows（deliberate memory-context/ereport ticker）均为 capture-only `no-immediate-symptom`；这不是安全证明，PostgreSQL API 在 ticker 中仍绝对禁止。位置：`v26/z4/evidence/cases/s3/result.json`、`v26/z4/evidence/cases/s3-ticker-memctx/result.json`、`v26/z4/evidence/cases/s3-ticker-ereport/result.json`。

## P3 method 与统计

P3 rows 共 3 个，全部 `pass`：`P3`、`P3-EPOCH-COMPANION`、`P3-NO-FUEL-BASELINE`，位置分别为 `v26/z4/evidence/cases/p3/result.json`、`v26/z4/evidence/cases/p3-epoch-companion/result.json`、`v26/z4/evidence/cases/p3-no-fuel-baseline/result.json`。每个主行捕获 48/48 measurement rows。

方法：固定 finite-work artifact、固定输入形状、固定 macOS arm64 scratch host、固定编译/config shape；iteration counts 为 10,000 / 100,000 / 1,000,000 / 3,000,000，每档 12 次；主 P3 为 epoch disabled、consume_fuel enabled，记录 consumed fuel 与 typed-call wall ns。该方法只产生 distribution-only empirical calibration，用于 degraded semantics 输入与 fuel budget tuning，**不是 benchmark-grade 性能结论、不是 SLA、不是 worst-case wall-clock bound**。

主 P3 分布：

| iterations | consumed fuel | wall ns min / median / p90 / max |
|---:|---:|---:|
| 10,000 | 320,172（12/12 相同） | 49,292 / 52,958 / 57,666 / 65,000 |
| 100,000 | 3,200,172（12/12 相同） | 458,625 / 470,521 / 480,334 / 482,000 |
| 1,000,000 | 32,000,172（12/12 相同） | 4,565,917 / 4,644,958.5 / 4,734,208 / 4,739,958 |
| 3,000,000 | 96,000,172（12/12 相同） | 13,753,625 / 13,868,854 / 14,112,375 / 14,253,250 |

回归摘要：slope `0.14488180087513622 ns/fuel`、intercept `9363.009222437628 ns`、absolute residual max `335209.1870947331 ns`。epoch-instrumented companion slope `0.14643037012639698 ns/fuel`、residual max `235462.1498781778 ns`。no-fuel baseline 仅作 instrumentation-overhead context；3,000,000 iterations median/max 为 4,937,417/5,040,584 ns。预注册 calibration recipe 对 1,000,000/3,000,000 rows 计算 fuel/ms rate，nearest-rank p95 为 `6990053.644004598 fuel/ms`，`fuel_budget_units=ceil(p95_rate*500ms*1.25)=4368783528`；该数值只用于 spike 内 `S2-GUEST-CANCEL-FUEL` 对照，不是 wall-clock guarantee。

## 三候选裁决、原始 verdict 与 owner-resolution status

Z4 的 **2026-12-04 evidence verdict** 严格为：**`conditional owner decision`**。它的历史含义是：Z4 在证据内提出 conditional recommendation，并把 semantic/execution-location adjudication 交给 owner；matrix 本身不是 owner approval。

**Owner-resolution status update（2026-12-05）：** owner 已裁决 semantic/direction 问题。普通库内执行中的 `wall_clock_deadline` 为 coarse/nondeterministic/best-effort epoch interruption，且 fuel mandatory；该语义不是 hard wall-clock guarantee。backend-local epoch ticker 仅批准为 P0 设计方向，生产启用仍须通过补证 gate。要求 hard wall-clock 的调用不得由库内执行承接，必须拒绝或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。完整 owner text 只在 `v26/designs/epoch-interrupt-decision-v1.md` §0.1 逐字记录。

| candidate | adjudication | evidence/boundary |
|---|---|---|
| backend-local epoch ticker | **owner-approved P0 design direction only；production enablement not approved** | 唯一取得正面证据的库内 time-driven continuous zero-import guest interruption candidate；owner direction 接受其 coarse/nondeterministic/best-effort 语义并保持 fuel mandatory，但它**不是 hard wall-clock enforcement**，生产启用仍受补证 gates 约束 |
| other independent in-library watchdogs | **rejected** | PostgreSQL cancel 不能自行中断 zero-import continuous guest；host checkpoint 只覆盖 host import；locked wasmtime 44 source inventory 未找到 independent per-Store wall-clock cancel API；signal/thread kill 不是 ordinary typed-error resource boundary；`Engine::increment_epoch` 形式只是 epoch ticker 别名 |
| no in-library epoch / degraded semantics / external executor | **hard-wall-clock routing boundary；external validation open** | fuel 提供 deterministic Wasm operator-cost/work bound，但不提供 worst-case wall-clock；owner resolution 未把普通库内执行降为 no-epoch/degraded semantics，但要求 hard wall-clock 的调用必须库内拒绝或路由到经独立验收的 external executor；external executor design/validation 尚未完成 |

该 owner resolution 不改变任何 per-case machine state，不 retroactively 把 matrix 变成 owner approval，也不批准生产实现/启用、Z1b 合同升版、external executor、production exit hook/audit channel 或 probe-local SQLSTATE `53000`。epoch 的「supported」仍只限 locked probe shape 下存在可分类 continuous-guest 中断/lifecycle/typed-boundary 证据，不得解释为 strict hard wall-clock guarantee。作为正面 control 的 manual/ticker epoch rows 同样受首次尝试被覆盖/commingled 或只剩 partial facts 的 WI3 过程限制；最终 control pass 只属于 corrected clean rerun。2026-12-05 independent-review caveat：`CTRL-PERSISTENT-BASELINE` 的 first-failure classification 最强，`CTRL-EPOCH-TICKER-BASELINE` 的 exact first-failure root cause 需要更强 caveat；该 caveat 不改变 final machine states。

## owner resolution 后 ticker/P0 必须承担的义务

owner resolution 已接受普通库内 coarse epoch + mandatory fuel 的 semantic/direction，并仅批准 backend-local epoch ticker 为 P0 设计方向。以下义务来自 decision §10，任一无法满足即不得启用 epoch；生产启用另须关闭补证 gates，且本节不构成生产实施/启用批准：

1. engine/component cache/ticker 不得在 postmaster/`shared_preload_libraries` 初始化；必须在 fork 后 backend 内 first wasm use lazy 创建，且只在创建它的 backend 内复用。
2. 每个 backend runtime 至多一个 backend-local ticker；创建、signal-mask 或 spawn 失败必须 fail closed；ticker 不得共享给 postmaster/其他 backend。
3. ticker 只能执行 `Engine::increment_epoch` 与 Rust-owned mutex/condvar/time/atomic 操作；禁止 pgrx、pg_sys、SPI、memory context、ereport/log、PostgreSQL evidence writing、shared memory、网络/文件 IO 或任何 PostgreSQL API。
4. 正常退出必须由 backend main thread 请求 stop 并真实 Rust `join`；禁止 detach，禁止把进程消失推定为 join；join timeout/deadlock/error 是 lifecycle failure 并 fail closed。Z4 的 `before_shmem_exit`+JSONL 只是 probe-only evidence channel，生产 hook/audit channel 需 owner 批准。
5. 信号屏蔽 evidence 只证明 ticker closure 内 `pthread_sigmask` rc=0；spawn 后到 mask 安装前窗口未关闭。生产若声称从创建即受保护，必须采用 spawning-thread pre-mask/inherited-mask 或等效设计并专门验证。
6. process-wide trap policy 必须固定为 `macos_use_mach_ports=false`、`signals_based_traps=false`；禁止混合 trap configuration。其他 bool 组合只有 control pass，不是 lifecycle-proven alternatives。
7. `panic=abort` 永远禁止；Rust profile 必须 `panic="unwind"`。spike dev profile/offline vendor patch 不自动转移为生产 profile/supply-chain design。
8. 每个 step/attempt/cancelable fiber 使用 fresh Store + fresh Instance；不跨线程共享/迁移 Store；nested/reentry 与 in-backend threaded worker fiber model 保持关闭。
9. fuel 必须保持启用；epoch 不替代 fuel。production evidence-transfer shape 是 `epoch_interruption=true` 与 `consume_fuel=true` 同时启用；`consume_fuel=false` rows 是隔离归因 control，不是省略 fuel 的许可。P0 transfer 前还需补 overlapping concurrent backends 同时启用 epoch+fuel 的承重矩阵，或由 owner 显式接受残余风险。
10. `wall_clock_deadline` 转 tick budget 必须使用 finite UTC timestamptz、实际 arming-time `now`、floor conversion；禁止 ceil；floor 为 0 时 guest entry 前 fail closed。即使严格转换，也只能宣称 coarse/best-effort。
11. probe-local SQLSTATE `53000` 不是生产合同。C4/Z1b 必须把 epoch/fuel 映射到 closed typed error `budget_exhausted` 及 subtype/receipt metadata，或显式批准另一映射；prior cancel 永远优先 `57014` propagation。
12. host import、compile/instantiation/serialization、outer SQL time、native heap/RSS、memory/table/input/output caps 都必须另有预算和审计；epoch 不覆盖 host-call blocking。

## hard wall-clock / external executor routing boundary

owner resolution 没有选择 no-epoch/degraded semantics 作为普通库内执行语义；普通库内 direction 是 coarse epoch + mandatory fuel。下面的 degraded/no-epoch 文字保留为 Z4 原始证据推荐与 traceability 输入，不是 owner 为普通库内执行选择的语义：

> `wall_clock_deadline` is not guaranteed as an in-library interruption boundary during continuous zero-import guest execution. In-library execution enforces `fuel_limit` as a deterministic guest operator-cost/work bound only; conversion from fuel to elapsed time is empirical, environment-specific, and has no worst-case wall-clock bound. Cancellation or timeout is not bounded in wall-clock time and may be observable only after a wasmtime interruption point or host boundary exists; `fuel_limit` bounds operator work, not elapsed time. A caller requiring a hard wall-clock execution boundary must use an external executor or process-isolation boundary; the in-library engine must not claim that guarantee.

对要求 hard wall-clock 的调用，routing policy 已解决：**库内执行不得承接；必须拒绝，或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。** external executor/process isolation 不是 Z4 已证明的库内机制；其设计、实现、独立验收、被 hard-bound 的事件、调度/隔离假设、终止确认证据、termination cannot be confirmed 时的 unknown outcome/compensation 语义均未完成。因此在 external executor 被独立验收前，hard wall-clock 调用不能被声称可由库内或现有外部路径承接。

## Z1b contract impact

当前 Z1b v0-draft 只规定 `wall_clock_deadline` 的数据形状：timestamptz instant、必填、子步 meet 取较早 deadline；其 enforcement strength 明确留待 Z4。Z4 evidence verdict 与 2026-12-05 owner resolution 的合成状态是：

1. 不改变字段数据形状，也不改变 meet 代数；
2. 没有也无权修改 Z1b 合同；**Z1b contract upgrade has not been performed**；任何 enforcement-strength 文字必须按 roadmap §9 升版；
3. owner direction 已选择普通库内 coarse/nondeterministic/best-effort epoch interruption 且 fuel mandatory；合同升版必须明确写入 coarse/nondeterministic/no hard upper bound 语义，否则实现会隐性夸大保证；
4. 要求 hard wall-clock 的调用不得由库内执行承接，必须拒绝或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor；该 external executor 尚未完成设计/验收；
5. C4 不得仅因 matrix 全绿或 owner direction 把 `wall_clock_deadline` 写成「可强制/硬中断」；合同升版前不得声称合同已改，升版后普通库内最多也只能按 decision §9.2 写 coarse/best-effort，且必须保留 fuel mandatory。

## 最终 per-case machine states

`*` 是 process-provenance marker，不是 machine state：该 case 的最终 `pass` 依赖 corrected clean rerun，且完整 first-attempt rows 不可重建、被覆盖/commingled 或只剩 partial facts；若干 surviving pid/boot-specific exit JSONLs 只是 partial raw evidence。具体包括 `CTRL-ARTIFACT-INTEGRITY`、`CTRL-PERSISTENT-BASELINE`、`CTRL-EPOCH-MANUAL`、`CTRL-EPOCH-TICKER-BASELINE`、`L4`、`L6`、`L8`、`L9`。2026-12-05 independent review：exact first-failure root-cause classifications are not uniformly proven，但这本身不把 rows 改为 fail/suspect；state 列仍只使用精确小写 token。

| case | state | result |
|---|---|---|
| `CTRL-ARTIFACT-INTEGRITY`* | `pass` | `v26/z4/evidence/cases/ctrl-artifact-integrity/result.json` |
| `CTRL-POLICY-M0S0` | `pass` | `v26/z4/evidence/cases/ctrl-policy-m0s0/result.json` |
| `CTRL-POLICY-M1S1` | `pass` | `v26/z4/evidence/cases/ctrl-policy-m1s1/result.json` |
| `CTRL-POLICY-M0S1` | `pass` | `v26/z4/evidence/cases/ctrl-policy-m0s1/result.json` |
| `CTRL-POLICY-M1S0` | `pass` | `v26/z4/evidence/cases/ctrl-policy-m1s0/result.json` |
| `CTRL-FRESH-PER-CALL` | `pass` | `v26/z4/evidence/cases/ctrl-fresh-per-call/result.json` |
| `CTRL-PERSISTENT-BASELINE`* | `pass` | `v26/z4/evidence/cases/ctrl-persistent-baseline/result.json` |
| `CTRL-EPOCH-MANUAL`* | `pass` | `v26/z4/evidence/cases/ctrl-epoch-manual/result.json` |
| `CTRL-EPOCH-TICKER-BASELINE`* | `pass` | `v26/z4/evidence/cases/ctrl-epoch-ticker-baseline/result.json` |
| `CTRL-DIRECT-SQL-CANCEL` | `pass` | `v26/z4/evidence/cases/ctrl-direct-sql-cancel/result.json` |
| `L2-POSITIVE-CONTROL` | `pass` | `v26/z4/evidence/cases/l2-positive-control/result.json` |
| `L1` | `pass` | `v26/z4/evidence/cases/l1/result.json` |
| `L2` | `pass` | `v26/z4/evidence/cases/l2/result.json` |
| `L3` | `pass` | `v26/z4/evidence/cases/l3/result.json` |
| `L4`* | `pass` | `v26/z4/evidence/cases/l4/result.json` |
| `L5` | `pass` | `v26/z4/evidence/cases/l5/result.json` |
| `L7` | `pass` | `v26/z4/evidence/cases/l7/result.json` |
| `L8`* | `pass` | `v26/z4/evidence/cases/l8/result.json` |
| `L9`* | `pass` | `v26/z4/evidence/cases/l9/result.json` |
| `S1` | `pass` | `v26/z4/evidence/cases/s1/result.json` |
| `S1-NESTED-SHAPE` | `not-applicable` | `v26/z4/evidence/cases/s1-nested-shape/result.json` |
| `S1-FUTURE-REENTRY` | `pass` | `v26/z4/evidence/cases/s1-future-reentry/result.json` |
| `P3` | `pass` | `v26/z4/evidence/cases/p3/result.json` |
| `P3-EPOCH-COMPANION` | `pass` | `v26/z4/evidence/cases/p3-epoch-companion/result.json` |
| `P3-NO-FUEL-BASELINE` | `pass` | `v26/z4/evidence/cases/p3-no-fuel-baseline/result.json` |
| `S2` | `pass` | `v26/z4/evidence/cases/s2/result.json` |
| `S2-HOST-CANCEL` | `pass` | `v26/z4/evidence/cases/s2-host-cancel/result.json` |
| `S2-GUEST-CANCEL-EPOCH` | `pass` | `v26/z4/evidence/cases/s2-guest-cancel-epoch/result.json` |
| `S2-GUEST-CANCEL-FUEL` | `pass` | `v26/z4/evidence/cases/s2-guest-cancel-fuel/result.json` |
| `S2-GUEST-NO-INTERRUPT` | `pass` | `v26/z4/evidence/cases/s2-guest-no-interrupt/result.json` |
| `S3` | `pass` | `v26/z4/evidence/cases/s3/result.json` |
| `L6`* | `pass` | `v26/z4/evidence/cases/l6/result.json` |
| `S3-TICKER-MEMCTX` | `pass` | `v26/z4/evidence/cases/s3-ticker-memctx/result.json` |
| `S3-TICKER-EREPORT` | `pass` | `v26/z4/evidence/cases/s3-ticker-ereport/result.json` |
| `HAZ-MIX-M0S0-THEN-M1S1` | `pass` | `v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/result.json` |
| `HAZ-MIX-M1S1-THEN-M0S0` | `pass` | `v26/z4/evidence/cases/haz-mix-m1s1-then-m0s0/result.json` |
| `HAZ-MIX-M0S1-THEN-M1S0` | `pass` | `v26/z4/evidence/cases/haz-mix-m0s1-then-m1s0/result.json` |
| `HAZ-MIX-M1S0-THEN-M0S1` | `pass` | `v26/z4/evidence/cases/haz-mix-m1s0-then-m0s1/result.json` |
| `WDG-CANDIDATE-FORM-MAP` | `pass` | `v26/z4/evidence/cases/wdg-candidate-form-map/result.json` |

## 关键证据文件 SHA-256

以下 hash 是本次审阅/2026-12-05 owner-resolution + independent-review documentation update 时 working-tree evidence 的 fingerprint；它们不是 commit-level immutable freeze。`epoch-interrupt-decision-v1.md` 行反映 2026-12-05 post-owner-addendum working tree；实验证据文件未因本次文档更新而改变。

| 文件 | SHA-256 |
|---|---|
| `v26/z4/evidence/wi3-final-summary.json` | `a61ce38242bff7d5732537da8633333933c20fb0b342d6e8dc8639982938d835` |
| `v26/z4/evidence/matrix-summary.json` | `e5a19eb15a70dc928de0308c4fa0dc49fea55bdbd13fda8a1aba7dadd56c8ca1` |
| `v26/z4/evidence/matrix-command-log.json` | `249118e497f4e8daaf4f546fcf034d30dac324933c893819e64b33315424e2fe` |
| `v26/z4/evidence/matrix-updates.jsonl` | `9b15f7c3c0be8b1c5a47b2cd9335e39615a927d1173961e7b1e20cd6ce7baba1` |
| `v26/z4/wi3-rerun-disposition-ledger.md` | `e66baa3ef980a6098541d2381131257b462c870d8564fdbabc71795f3b59ac39` |
| `v26/designs/epoch-interrupt-decision-v1.md` | `9e8a5308e158fe89079b4fbf93def3fd3d0e5985f6e24eabba422f1c192208ab` |
| `v26/z4/component/artifacts/z4-digest-manifest.json` | `8b7afa888131618a73f115c8c483cadc1c966114a72d1b27631de54ade195e6a` |
| `v26/z4/case-registry.json` | `a84f07149bb07cd5033ba32c632e11f2c984fd1be9fe4a5b0787a0a07117e69c` |
| `v26/z4/experiment-design.md` | `5f4e90426c6cbc70aa0d338065ff16c34c89e63aa743eb0bd98c37886c2f19df` |
| `v26/z4/evidence/cases/l4/result.json` | `92a7659dc14e81773542bb8d6fa0334ea8e89dbd171c1e5ed38e0aec1ab91e5d` |
| `v26/z4/evidence/cases/l6/result.json` | `a26892d537f2c68d5fe519a4db811f47c76cc3096d67fe110c433c9a8604d69c` |
| `v26/z4/evidence/cases/l8/result.json` | `895a489e31ee0b5020cff20e55da31be10d2910f8bc31988a43f771b4d6eeb57` |
| `v26/z4/evidence/cases/l9/result.json` | `1b8617d9051569823bb1f0738d87c9ca56dc8a29a4613f3920c5d41e11e6b46d` |
| `v26/z4/evidence/cases/s1/result.json` | `c646cc255178d125141a3e15de6d55ac4ab0796f2558b3a44bc4c40b33edd70d` |
| `v26/z4/evidence/cases/s2/result.json` | `34fbe3529f0d65e95d1e9d678619006952361c684dc0debc88cba97ad5fe27bd` |
| `v26/z4/evidence/cases/s2-guest-no-interrupt/result.json` | `b98dfb498d6593e4b752404afbe0e47a80b46af1e22b0a1ecd9409247fb88f9d` |
| `v26/z4/evidence/cases/s3/result.json` | `514bb92762b65ac40cf26ecb6639740219eb037c35902c52d0e1cfcc20302eac` |
| `v26/z4/evidence/cases/p3/result.json` | `55c2ab44d93c85abf3a81f88133b400d5c8a2563d7e62f27a70c6a1d16c8b162` |
| `v26/z4/evidence/cases/wdg-candidate-form-map/result.json` | `5f999d347424f4675666dd76ac0144a67cf4eb6f626688d52ea89137410e8db8` |
| `v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/result.json` | `c992ec1f3b2e3974df2d3ec5cd1f0f3b10e1081afafd10ec8b6b47a7c6686dbb` |

## 停止条件核对

| stopping condition | result |
|---|---|
| 三候选全部不可接受？ | **否。** epoch 对 coarse interruption 有正面证据；degraded/external 是诚实 fallback。 |
| 是否需要 owner-level decision？ | **语义/direction 层面已于 2026-12-05 resolved（OWNER_RESOLVED）。** 普通库内执行为 coarse/nondeterministic/best-effort epoch interruption 且 fuel mandatory；hard wall-clock 调用必须库内拒绝或路由到经独立验收的 external executor。production enablement、Z1b contract upgrade、external executor validation 与生产 exit-hook/audit gate 仍开放。 |
| per-Store selective interruption 是否失败？ | **否，但范围有限。** host-external same-Engine primitive evidence 通过；PostgreSQL in-backend threaded/nested shape 未证明。 |
| 是否仍有 execution gate red？ | **最终修正后 clean matrix 无 red。** L2/L4/L6/L8/L9 全 `pass`，唯一 `not-applicable` 是允许的 S1 nested-shape；该结论受完整 first-attempt rows 不可重建/commingled 与 exact first-failure classifications are not uniformly proven 限制。2026-12-05 independent-review disposition 是 final narrow-spike pass maintained with caveats；narrow semantics 不要求 full repetition 或 mandatory targeted rerun。execution matrix 无 red 不等于生产启用批准；补证、合同、external executor 与生产 hook/audit gates 仍开放。 |

## 非目标与边界确认

- 所有证据均为 **macOS arm64 only**；不得外推 Linux、其他 PostgreSQL/wasmtime/pgrx/Rust 版本或生产部署。Linux 需要独立 matrix。
- host-external S1 不是 PostgreSQL integration proof；它不证明 backend lifecycle、nested shape、future reentry 或 in-backend threaded worker。
- capture-only 的 no-crash/no-immediate-symptom 不是 safety proof；mixed trap configurations 永远禁止，非复现不是许可。
- P3 不是 SLA/性能承诺/worst-case wall-clock bound。
- PostgreSQL memory-context residue checks 不覆盖 wasmtime/native malloc heap、RSS 或 allocator-level ownership。
- direct SQL cancel/statement_timeout control 只证明 SQL-entry control；Z4 另覆盖 host-import cancel 与 tight-loop pg_cancel+epoch/fuel/no-interrupt，但未覆盖 tight-loop statement_timeout、`pg_terminate_backend`、SIGTERM/fast-shutdown。
- epoch/fuel 不唤醒 blocking host call；host import 必须另有 interrupt-safe checkpoint/deadline 设计。
- probe-local SQLSTATE `53000` 与 class tags 不是生产合同。
- owner semantic/direction 已批准，但未批准生产 `pgagent_wasm`、生产实现或生产启用；未批准 probe-only exit hook/JSONL channel 作为生产 hook/audit channel；未批准 release profile/supply-chain transfer。
- 2026-12-05 independent review 登记的 corrected-runner hazards（`artifact_hashes`/`harness-evidence.json` ordering、manual duration field provenance、matrix exit-status semantics）只是 downstream repeatability/P0 procedure issues；本次未修改 runner/probe code，也不改变 final machine states。
- 未修改 Z1b 合同、roadmap、上游设计、Z3、`pyproject.toml`、`uv.lock`；未 stage、未 commit、未 push。
