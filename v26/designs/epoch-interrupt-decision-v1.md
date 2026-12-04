# v26-Z4 epoch 中断机制裁决：`epoch-interrupt-decision-v1`

日期：2026-12-04；owner-resolution addendum：2026-12-05  
状态：**Z4 spike 裁决文档 + 2026-12-05 owner semantic/direction resolution addendum；不是生产 P0 实现批准、不是生产启用批准、不是 Z1b 合同升版**  
证据运行：`matrix-20261204T150944Z`（`uv run --frozen python v26/z4/run_checks.py --matrix`，exit 0）  
平台/工具链：macOS arm64；PostgreSQL 18.4；Rust/cargo 1.96.0；pgrx/cargo-pgrx 0.19.1；wasmtime crate exactly 44.0.0（`default-features=false`，features `runtime`,`cranelift`,`component-model`；Z4 使用的是该 crate，不是 wasmtime-c-api/CLI 51.0.0）；wasm-tools 1.263.0；Python 3.12.11/uv 0.11.26；精确事实来源 `v26/toolchain-lock.toml`  
输入：`docs/plans/v26-z4-epoch-interrupt-spike-plan-2026-12-03.md`、`v26/z4/README.md`、`v26/z4/experiment-design.md`、`v26/z4/case-registry.json`、`v26/z4/evidence/wi3-final-summary.json`、`v26/z4/wi3-rerun-disposition-ledger.md`、`v26/z4/wi3-progress.md`、`v26/designs/engine-language-decision-v1.md`、`v26/z3/z4-handoff.md`、`v26/contracts/schema/logical-schemas-v0.md`、`v26/toolchain-lock.toml`

## 0. 裁决摘要

**裁决（2026-12-04 evidence closeout 的历史证据结论）：`conditional owner decision`（条件性 owner 裁决）。** 该词在原始 closeout 中的含义是「Z4 在证据内提出 conditional recommendation，并把 semantic/execution-location adjudication 交给 owner」；它不是 owner 已经签认，也不是 matrix 自身构成 owner approval。2026-12-05 的 owner resolution 记录于 §0.1；它只关闭 semantic/direction 问题，不 retroactively 改变证据矩阵含义。

1. **backend-local epoch ticker 是唯一取得正面证据的库内 time-driven continuous zero-import guest wall-clock 候选。** 在锁定 macOS arm64 环境中，最终干净重跑证明：它能把连续 spin guest 中断为结构化 `Trap::Interrupt`，按 Store deadline 产生选择性中断，并在修正后的 probe harness 下通过 L2/L4/L6/L8/L9 必测生命周期格。这里的「唯一」不否认 fuel 也能以 `OutOfFuel` 中断 continuous guest；fuel 是 deterministic work/operator-cost bound，不是 wall-clock/time-driven 候选。证据见 `v26/z4/evidence/cases/s1/result.json`、`v26/z4/evidence/cases/s2/result.json`、`v26/z4/evidence/cases/l8/result.json`、`v26/z4/evidence/wi3-final-summary.json`。该结论依赖接受 WI3 对首次失败的 harness-defect 分类，并且只有一次修正后干净矩阵。
2. **该机制不是 strict wall-clock enforcement；它只是 coarse tick-based approximate enforcement。** wasmtime 44 文档自身把 epoch 定义为 arbitrary periods、coarse-grained interruption，并明示不是 deterministic fixed finite interval；Z4 probe ticker 又是 10 ms `Condvar::wait_timeout` 循环，受线程调度、睡眠漂移和进程饥饿影响。实测时间必须按各自原点理解：S1 记录的是 **probe start → worker end**，+5 tick worker 为 75 ms、+30 tick worker 为 434 ms；backend ticker control 的 5 tick SQL/hard-cap total duration 为 86.831 ms；L8 各行 SQL total duration 约 410–431 ms。它们不是精确 arm-to-trap lateness 测量，不能反推准确 overshoot ratio；但它们落在预注册宽窗口内且明显不是 fixed-interval scheduler evidence。真正否决「硬墙钟保证」的是 wasmtime epoch 语义、ticker sleep/调度结构和这些宽窗口结果的组合。
3. 因此，**Z4 的原始证据结论是：若 Z1b/产品要求 `wall_clock_deadline` 是库内硬墙钟上界，Z4 不能宣布满足；语义或执行位置必须由 owner 裁决。** Z4 只能提出证据约束下的推荐，不得自行升级合同。该 semantic/direction 问题后来已由 §0.1 的 owner resolution 关闭；合同升版和生产启用仍未完成。
4. **other watchdog 不是可用的独立库内答案。** PostgreSQL cancel 在 zero-import 连续 guest 中本身不产生中断点；host checkpoint 只覆盖 host import；wasmtime 44 source inventory 未找到独立 per-Store wall-clock cancel API；signal/thread kill 不是普通 typed-error 资源边界；`Engine::increment_epoch` 形式只是 epoch ticker 别名。证据见 `v26/z4/evidence/cases/wdg-candidate-form-map/result.json`、`v26/z4/evidence/cases/s2-guest-no-interrupt/result.json`。
5. **no in-library epoch / degraded semantics / external executor 仍是合法 fallback。** fuel 给确定性 Wasm operator-cost/work 上界，但不能给最坏墙钟上界。owner resolution 后，普通库内执行的 direction 是 coarse epoch + mandatory fuel；任何要求 hard wall-clock 的调用仍不得由库内承接，必须拒绝或路由到经独立验收的 external executor。
6. 不是所有候选都不可接受：epoch 对「粗粒度库内中断」有正面证据；per-Store selective interruption 在 wasmtime primitive 层没有失败；最终矩阵无红格。**是否允许把 `wall_clock_deadline` 表述为这种粗粒度语义，在原始 closeout 时是 owner-level semantic/execution-location adjudication；该 direction 问题现已由 §0.1 resolution 回答。**

## 0.1 Owner resolution addendum（2026-12-05）

以下 owner resolution 日期为 **2026-12-05**，发生在 Z4 evidence matrix、原始 conditional recommendation 与 WI5 closeout 之后。它不是 matrix 自身产生的批准，也不把 `pass=38` 改写为生产可信度或生产启用许可；它只是 owner 对原先开放的 semantic/direction 问题作出的后续裁决。

Owner text, verbatim:

> 批准 wall_clock_deadline 在普通库内执行中表示 coarse、nondeterministic、best-effort epoch interruption，且必须保持 fuel mandatory；该语义不是 hard wall-clock guarantee。backend-local epoch ticker 仅批准为 P0 设计方向，生产启用须通过补证 gate。任何要求 hard wall-clock 的调用不得由库内执行承接，必须拒绝或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。

### 已在 semantic/direction 层解决

1. 普通库内执行中的 `wall_clock_deadline` 表示 **coarse、nondeterministic、best-effort epoch interruption**。
2. **fuel remains mandatory**；epoch 不得替代 deterministic fuel/operator-cost bound。
3. 该语义**不是 hard wall-clock guarantee**，不得被表述为库内硬上界。
4. backend-local epoch ticker **仅批准为 P0 设计方向**。
5. **生产启用未被批准**；生产启用仍须通过补证 gate。
6. 任何要求 hard wall-clock 的调用**不得由库内执行承接**；必须拒绝，或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。
7. **nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。**

### 仍未关闭 / 未被批准

- **Z1b contract upgrade has not been performed**；本文档没有修改 Z1b 合同。
- **production enablement is not approved**；P0 design direction 不等于生产实现或启用批准。
- **external executor design/validation is not complete**；termination/fence evidence、unknown outcome semantics、receipt/compensation 与独立验收均未完成。
- **production backend-exit hook/audit channel remains unapproved**；Z4 probe-only `before_shmem_exit`+JSONL 通道仍不得转移为生产通道。
- 补证 gates 仍开放，至少包括：overlapping concurrent backends 同时启用 epoch+fuel 的承重矩阵、signal/mask hardening、ticker failure injection/heartbeat/join pathology/soak/load、cancel/termination paths（tight-loop `statement_timeout`、`pg_terminate_backend`、SIGTERM/fast-shutdown 等）、target-platform/release matrix，以及 independent review/repeatability。

本 addendum 不改变任何 per-case machine state，不消除 WI3 首次失败原始证据损失，不扩大 macOS arm64-only 证据范围，也不批准混合 trap configuration、nested/reentry、in-backend threaded worker fibers 或 probe-local SQLSTATE `53000`。

## 1. 证据矩阵完整性

最终汇总 `v26/z4/evidence/wi3-final-summary.json`：39 个 case 中 `pass=38`、`not-applicable=1`；无 `fail`、无 `not-executed/missing`。唯一 `not-applicable` 是 `S1-NESTED-SHAPE`：设计本身允许在未支持 nested concurrent shape 时标记非适用；它不能削弱 host-external S1，也不证明 nested shape。必测承重格全部执行并通过：

| mandatory row | final state | 关键证据 |
|---|---:|---|
| L2 | pass | normal/preload 两阶段均无连接时继承 engine；backend-local lazy engine/ticker 身份按 pid/boot 区分；positive control 证明检查能识别 postmaster 预制 engine。`v26/z4/evidence/cases/l2/result.json`、`v26/z4/evidence/cases/l2-positive-control/result.json` |
| L4 | pass* | 5/5 正常 backend exit 完成真实 ticker join，join latency 在 harness 毫秒记录中为 0 ms、远小于 2000 ms threshold，exit event 顺序完整。`v26/z4/evidence/cases/l4/result.json` |
| L6 | pass* | controlled FATAL 与经身份核验的外部 SIGSEGV 都被捕获；postmaster/fresh backend recovery 成立，restart cycle 不超过 2。`v26/z4/evidence/cases/l6/result.json` |
| L8 | pass* | 4/4 overlapping backends 有独立 backend-local engine/ticker，均独立得到 `Trap::Interrupt`、SQLSTATE `53000`、class `budget_exhausted_epoch`。`v26/z4/evidence/cases/l8/result.json` |
| L9 | pass* | 10/10 idle backend close path 完成可分类真实 ticker join，join latency 在 harness 毫秒记录中为 0 ms、事件顺序精确。`v26/z4/evidence/cases/l9/result.json` |

\* `pass*` 表示**修正后干净重跑 pass**；L4/L8/L9 first failing raw evidence 与 first L6 attempts 的完整原始证据不可恢复，最终被分类为 harness/probe defects。接受这些 pass 必须同时接受该 root-cause 分类与单次 clean-rerun 限制；详见 §12。

`CTRL-ARTIFACT-INTEGRITY` 同时通过：fixed finite/spin component digest 精确匹配 frozen inputs，world/signature validation 与 hello/trap smoke 一致；finite component SHA-256 `557d7ec474fe2912992bf58e498738f87e559d014f895c68c7d6156360675d1b`，spin component SHA-256 `49368b5c69244c9f6fe7b2ea8789257010342eea87253ab4fae413fb8e0d6822`。证据：`v26/z4/evidence/cases/ctrl-artifact-integrity/result.json`。

`pass` 只表示预注册谓词或 capture-only 记录完整；在 capture-only hazard 中它不表示行为安全。最终矩阵完整性不等于生产安全性证明。

## 2. 生命周期证据 L1–L9 与固定 trap policy

主 lifecycle policy 是精确 bool 组合：

```text
macos_use_mach_ports = false
signals_based_traps  = false
```

Z4 同时记录了另外三个精确 bool 组合的单行 control pass（`CTRL-POLICY-M0S1/M1S0/M1S1`），但这些只是 control，不是各自完整 L1–L9 lifecycle proof。四个 mixed-policy hazard 中，`HAZ-MIX-M0S0-THEN-M1S1` 捕获 backend connection/signal loss，另外三个混合顺序本次表现为 controlled trap；无论如何，固定结论都是**禁止混合 trap configuration**。非复现不是许可，mixed hazard 也不是根因证明。证据：`v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/result.json` 及同目录另外三个 `haz-mix-*` result。

生命周期事实按行归纳：

- **L1 preload**：`shared_preload_libraries` postmaster 未初始化 engine/ticker；首次 backend wasm use 才 lazy 创建本 backend 状态。`v26/z4/evidence/cases/l1/result.json`。
- **L2 fork/backend boundary**：normal 与 preload phase 均无跨 fork 继承状态，两个 backend engine id 独立；positive control 证明检测灵敏度。`v26/z4/evidence/cases/l2/result.json`。
- **L3 lazy creation**：5/5 fresh backends first-use lazy creation；同 backend warm reuse 未创建第二个 engine；fresh Store/Instance per typed call。`v26/z4/evidence/cases/l3/result.json`。
- **L4 normal exit**：5/5 armed-idle-store backend close path 完整记录 `exit_hook_enter → ticker_stop_requested → join_begin → join_end_or_join_error → exit_hook_leave`，真实 join，不是 detach 或进程消失推定。`v26/z4/evidence/cases/l4/result.json`。
- **L5 ERROR 后**：普通 protected PostgreSQL ERROR 与 guest trap 后同 backend engine/ticker 仍可被后续 fresh Store 使用，PostgreSQL residue checks clean。`v26/z4/evidence/cases/l5/result.json`。
- **L6 FATAL/crash**：controlled FATAL 的 exit hook join 成功；SIGSEGV 只在核验 scratch target pid/parent/postmaster.pid 后注入，postmaster recovery 与 fresh backend validation pass。crash 进程内当然无法证明死后 join；本行证明的是 postmaster/fresh-chain recovery，不是 crash-safe cleanup。`v26/z4/evidence/cases/l6/result.json`。
- **L7 postmaster restart**：fast restart 后旧 backend exit 被分类，新 backend 独立 lazy 创建并返回 exact hello。`v26/z4/evidence/cases/l7/result.json`。
- **L8 concurrent backends**：4 个重叠 backend 各自 engine/ticker 独立；没有跨 backend engine/store/instance 共享证据。各行 `consume_fuel=false` 以避免 fuel 伪装 epoch 结果。`v26/z4/evidence/cases/l8/result.json`。
- **L9 ticker join**：10 个 scripted-delay idle close path 全部 classifiable 且 join within bound。`v26/z4/evidence/cases/l9/result.json`。

L1–L7 与 L9 的 PostgreSQL-side config echo 均为 `epoch_interruption=true, consume_fuel=true`；L8 为 `epoch_interruption=true, consume_fuel=false`，这是为了把 overlapping-backend interruption 明确归因于 epoch 而非 fuel。因而矩阵有 sequential/single-backend combined epoch+fuel lifecycle evidence，但**没有 overlapping concurrent backends 同时启用 epoch+fuel 的专门重复矩阵**；这必须在 P0 transfer 前补齐或显式作为残余风险接受。

L4/L9 的退出观测通道本身是 **probe-only**：backend main thread 在 lazy guard 初始化时注册 `before_shmem_exit` hook，使用预先打开的 per-backend/per-case JSONL OS evidence file 记录 join 事件，并由外部 pid/log corroborate；ticker 不写该文件。这个 probe 通道证明「真实 join 可以被观测/执行」，但不等于批准生产直接使用同一 hook、文件通道或观测格式；生产 P0 必须使用 owner-approved backend-exit hook 与审计通道，同时保留同等真实 join 语义。`join_bound_ms` 是观测 fail threshold，不是把 join 变安全的异步 timeout。

**残余限制**：这些行的 PostgreSQL memory-context/residue 检查不覆盖 wasmtime/native malloc heap；单次或少量样本的 no-crash/no-residue 不是 ABI、线程安全、fork 安全或长期内存所有权证明。平台不能外推 Linux。

## 3. 核心裁决问题：连续 zero-import guest 中谁能强制 `wall_clock_deadline`？

zero-import guest 在连续执行时没有 host import checkpoint；fuel 只限制确定性 Wasm operator-cost/work，不限制墙钟；PostgreSQL cancel 信号也不会自动穿过 wasm guest 紧循环。因此候选只有三类：

1. backend-local epoch ticker 推进 Engine epoch，Store 以相对 tick budget 触发 `Trap::Interrupt`；
2. 其他 watchdog；
3. 不要库内 epoch，接受 degraded semantics 或把硬墙钟需求移到外部 executor。

下文把候选 3 简称为 **degraded/external branch**；`outer-only fallback` 是该 branch 在合同 enforcement-strength 上的一种姿态，不是第四个候选。

`WDG-CANDIDATE-FORM-MAP` 固化的三候选 machine dimension labels（`v26/z4/evidence/cases/wdg-candidate-form-map/result.json`）是：

- backend-local epoch ticker：`backend/process lifecycle and thread-join safety=supported`；`continuous zero-import guest wall-clock enforceability=supported`；`typed ordinary error boundary=supported`；
- other watchdog：`continuous zero-import guest wall-clock enforceability=structurally-excluded`；`independent per-Store wall-clock API=structurally-unavailable-in-locked-wasmtime-shape`；`typed ordinary error boundary=insufficient-evidence`；
- no in-library epoch / degraded semantics or external executor：`fuel instruction-count bounds=supported`；`hard wall-clock guarantee=refuted`；`external executor=out-of-scope-owner-decision`。

其中 `out-of-scope-owner-decision` 是 WDG evidence-map 在实验时固定的历史 machine dimension label，含义只是「external executor 不属于 Z4 库内证据范围」；它不表示 2026-12-05 之后 semantic/direction 仍未裁决。当前 owner resolution 见 §0.1。

这里的 epoch `supported` 必须按预注册探针语义理解为「在 locked probe shape 下存在可分类 continuous-guest 中断/lifecycle/typed-boundary 证据」，**不能**理解为 strict hard wall-clock guarantee；§4.3 的 wasmtime 语义与实测漂移优先约束解释。

Z4 的证据回答是：**只有候选 1 在库内 continuous zero-import guest 中实际产生了可分类的 time-driven 中断，但它只能提供粗粒度、非确定性、tick-based enforcement。**候选 2 没有独立可用机制；候选 3 诚实但不能满足库内 wall-clock deadline。fuel/候选 3 也能以 `OutOfFuel` 中断 continuous guest，但那是 deterministic operator-cost/work 中断，不是 wall-clock enforcement。

wasmtime 44 源码文档的承重句由 WDG inventory 固定引用（`v26/z4/evidence/cases/wdg-candidate-form-map/result.json` 记录 `store.rs` 路径和 SHA-256）：

- `Store::set_epoch_deadline` 是相对当前 Engine epoch 的 tick 数；达到条件的是 `Engine::increment_epoch()` 至少被调用该 tick 数；
- epoch deadline trap 是 coarse-grained interruption，**not a deterministic deadline of a fixed, finite interval**；deterministic interruption 应看 fuel；
- epoch/fuel 不帮助唤醒阻塞在 host call 中的 wasm；
- compiled epoch check 不能被恶意 wasm 避开，但触发时间取决于 embedder 如何推进 epoch。

Z4 probe ticker 实现本身也钉死了粗粒度性质：`v26/z4/pgrx/src/ticker.rs` 中线程每轮 `Condvar::wait_timeout(..., 10ms)` 后调用一次 `Engine::increment_epoch`；这不是 deadline scheduler，没有补偿已经发生的漂移，也不能防止操作系统长期不调度 ticker/backend。S1 host probe 使用同一 primitive（`v26/z4/pgrx/src/bin/z4_s1_host_probe.rs`）。

## 4. 候选一：backend-local epoch ticker

### 4.1 正面证据

- continuous zero-import spin 可被中断并结构化分类：`Trap::Interrupt`、root cause 为 wasmtime trap、typed call 返回 error、无 guest continuation/output。`v26/z4/evidence/cases/s2/result.json`。
- 无 prior cancel 时 outer probe boundary 是 SQLSTATE `53000`/class `budget_exhausted_epoch`；注意这只是 probe-local 分类，不是生产 SQLSTATE 合同。`v26/z4/evidence/cases/s2/result.json`。
- backend-local ticker control 在 1000 ms hard cap 内 86.831 ms 结束，stop/join 成功，signal mask rc=0。`v26/z4/evidence/cases/ctrl-epoch-ticker-baseline/result.json`。
- manual epoch control 证明 deadline-install-then-increment 的机制本身可分类，不需要 ticker；但 manual control 不是生产 watchdog。`v26/z4/evidence/cases/ctrl-epoch-manual/result.json`。
- lifecycle matrix 最终干净重跑通过 §2 所述 L1–L9。
- S3 静态 audit 与动态运行一致：ticker 模块只使用 `Engine::increment_epoch` 与 Rust-owned synchronization/time primitives，无 pgrx/pg_sys/SPI/memory-context 引用，signal mask rc=0。`v26/z4/evidence/cases/s3/result.json`、`v26/z4/pgrx/src/ticker.rs`。

### 4.2 隔离粒度与资源模型

wasmtime 的 epoch counter 是 **Engine-wide**；deadline 是 **Store-local relative tick budget**。S1 host-external probe 在同一个 Engine 上跑两个独立 Store/Instance/worker：

| worker | deadline | observed end relative to probe start | interpretation |
|---|---:|---:|---|
| A | +5 ticks（probe-local 50 ms） | 75 ms | 在预注册 40–150 ms 窗口内 `Trap::Interrupt` |
| B | +30 ticks（probe-local 300 ms） | 434 ms | 未在 200 ms 前受 A 影响；在 250–500 ms 窗口内独立 `Trap::Interrupt` |

证据：`v26/z4/evidence/cases/s1/result.json`。这证明 **wasmtime primitive 层 per-Store deadline selectivity**；它不证明 PostgreSQL lifecycle、nested shape、future in-backend threaded worker，也不证明任意时刻可以精准取消某一 Store。Engine-wide tick source 仍是共享调度源，选择性来自每个 Store 的相对 deadline 不同，而不是独立的硬取消通道。

`S1-FUTURE-REENTRY` 的 serialized simulation 中 inner Store `Trap::Interrupt`、outer 在更长 deadline 前完成；它是 future-reentry-only 证据，不授权开放 nested execution。`v26/z4/evidence/cases/s1-future-reentry/result.json`。`S1-NESTED-SHAPE` 为 `not-applicable`：当前 v26/P0 没有已支持 nested concurrent shape。`v26/z4/evidence/cases/s1-nested-shape/result.json`。

**资源模型建议（严格限证据内）**：每个 cancelable fiber/step/attempt 一个 fresh Store + fresh Instance；同一 backend 内可共享 backend-local persistent Engine 与只读 component cache，但绝不共享可变 Store/Instance。不要在同一 backend 内引入多线程并发 worker fiber 模型；Z4 没有该形态的 PostgreSQL 证据。nested guest→host→guest 在 P0/P1 保持关闭，除非未来新增预注册 reentry matrix 并通过。

### 4.3 为什么它不是 strict wall-clock enforcement

1. **tick 不是时间单位。** tick 只是 embedder 推进 epoch 的次数。10 ms 是 probe 线程的 nominal sleep interval，不是 wasmtime 或 OS 承诺。
2. **sleep/wait 有调度漂移。** `wait_timeout` 至少等待指定时长，唤醒后还要重新获得 CPU/mutex；每次循环后再等待下一个 interval，误差可积累。
3. **deadline conversion 有相位与取整误差。** Z1b 的 `timestamptz` 必须先转成「距当前多少 tick」。无论 floor/ceil，tick phase 都不是调用时刻对齐的；ticker 晚跑时实际中断更晚。
4. **wasmtime 明确不提供 deterministic fixed interval。** epoch 是 coarse-grained；deterministic work bound 是 fuel 的职责。
5. **检查点只在 wasmtime instrumented wasm code 中生效。** continuous zero-import spin 覆盖到了检查点；但 host call 阻塞不由 epoch/fuel 唤醒，host import 必须另有 interrupt/deadline 设计。
6. **实测确认宽窗口而非精确 deadline。** 预注册窗口本身很宽：S1 A 40–150 ms、B 250–500 ms；S2 40–150 ms。它们适合裁决存在性/选择性，不是墙钟精度验收。

结论：epoch 可作为**库内粗粒度兜底中断层**，不得作为 hard wall-clock guarantee。owner resolution 已确定：要求硬保证的调用不得由普通库内执行承接，必须拒绝或路由到经独立验收的 external executor。

## 5. 候选二：其他 watchdog forms

`WDG-CANDIDATE-FORM-MAP` 是 mandatory analysis-only row；它只使用预注册形态，不允许执行后发明新机制。结果：`v26/z4/evidence/cases/wdg-candidate-form-map/result.json`。

| form | adjudication | 证据/理由 |
|---|---|---|
| `timer_plus_pg_cancel_backend` | **不能作为 continuous guest hard deadline** | host-import interrupt-aware loop 可正确传播 cancel（S2-HOST-CANCEL），但 zero-import no-interrupt 控制中 pg_cancel 后 2000 ms 内步不终止，最终只能外部 SIGKILL 清理。`v26/z4/evidence/cases/s2-host-cancel/result.json`、`v26/z4/evidence/cases/s2-guest-no-interrupt/result.json` |
| `timer_plus_host_checkpoint_flag` | **结构性排除于 zero-import tight-loop 问题** | fixed spin workload 无 host callback/checkpoint；不能假设不存在的中断点 |
| `timer_plus_supported_per_store_cancel_api` | **锁定 wasmtime 44 shape 中结构不可用** | source inventory 找到 `set_epoch_deadline`/`epoch_deadline_trap`，未找到 independent per-store wall-clock cancel API；API absence 是 structural evidence，不是实验 fail |
| `timer_plus_engine_epoch_increment` | **epoch ticker 别名** | 不得把同一机制重复计为 independent other-watchdog 证据 |
| `timer_plus_signal_or_thread_kill_inside_backend` | **排除为库内 typed cancellation** | 销毁线程/进程可以是 cleanup 或外部隔离事实，但不是普通 library step typed-error boundary |
| `external_supervisor_process_isolation` | **只属于 external-executor branch** | 可构成 owner-level future program，不可冒充库内 watchdog |
| `fuel_only_instruction_budget` | **不是 wall-clock watchdog** | 只支持 degraded instruction-count semantics |

裁决：**reject other watchdog 作为独立库内 continuous-guest deadline candidate。**

## 6. 候选三：no in-library epoch / degraded semantics / external executor

### 6.1 fuel 能证明什么

P3 在 fixed finite-work artifact、固定硬件/编译选项、单 scratch host 上捕获 48/48 行；每档 12 次，epoch disabled、consume_fuel enabled。确切分布 facts（`v26/z4/evidence/cases/p3/result.json`）：

| iterations | consumed fuel（12/12 完全相同） | wall ns min / median / p90 / max |
|---:|---:|---:|
| 10,000 | 320,172 | 49,292 / 52,958 / 57,666 / 65,000 |
| 100,000 | 3,200,172 | 458,625 / 470,521 / 480,334 / 482,000 |
| 1,000,000 | 32,000,172 | 4,565,917 / 4,644,958.5 / 4,734,208 / 4,739,958 |
| 3,000,000 | 96,000,172 | 13,753,625 / 13,868,854 / 14,112,375 / 14,253,250 |

回归摘要：slope `0.14488180087513622 ns/fuel`、intercept `9363.009222437628 ns`、absolute residual max `335209.1870947331 ns`。epoch-instrumented companion 也捕获 48/48 行，slope `0.14643037012639698 ns/fuel`、residual max `235462.1498781778 ns`（`v26/z4/evidence/cases/p3-epoch-companion/result.json`）。no-fuel baseline 只作 instrumentation-overhead context：该 baseline 是 `consume_fuel=false, epoch_interruption=false`；3,000,000 iterations 的 wall median/max 为 4,937,417/5,040,584 ns（`v26/z4/evidence/cases/p3-no-fuel-baseline/result.json`）。同一 iteration level 的 P3 fuel-enabled median 13,868,854 ns 约为该 baseline median 的 2.81×；这只是本 artifact/本机的 instrumentation-overhead context，不是性能承诺或上界。这些都不是 benchmark-grade 性能结论。

预注册 fuel-budget calibration method 也被执行而未 retroactively 修改：对 iteration count 为 1,000,000 或 3,000,000 的 24 个成功 P3 rows，计算 `rate_i = consumed_fuel / (typed_call_wall_ns / 1_000_000)`（fuel/ms）；升序排序后 nearest-rank p95 为 `ceil(0.95 * 24)` 的第 23 个 1-based item；实测 p95 rate 为 `6990053.644004598 fuel/ms`；`fuel_budget_units = ceil(p95_rate * 500 ms * 1.25) = 4368783528`（测量行：`v26/z4/evidence/cases/p3/artifacts/measurement-rows.json`）。`S2-GUEST-CANCEL-FUEL` result 记录的 budget 正是 `4368783528`（`v26/z4/evidence/cases/s2-guest-cancel-fuel/result.json`）。该方法只是 spike 内可复现的 calibration recipe，不是 wall-clock guarantee。

### 6.2 fuel 不能证明 worst wall-clock bound

fuel 的强性质是**确定性 Wasm operator-cost/work bound**（本文中的 instruction-count 只是简写；它不是机器指令数，也不保证每种 Wasm 操作有相同成本模型）。它不能给严格 worst wall-clock：

- 样本只覆盖固定 artifact、固定输入形状、macOS arm64、单 scratch 环境、未受控 host load；
- OS 可以任意延迟或饥饿 backend/ticker 调度，理论上墙钟延迟无硬上界；
- 不同 artifact、编译器、CPU、内存压力、并发、功耗/频率策略都会改变 fuel/ns ratio；
- observed max 是样本最大值，不是数学 worst case；
- regression residual 本身就说明 ratio 不是常量；
- host call、编译、实例化、序列化、PostgreSQL 调度时间不在 guest fuel 内。

因此候选 3 是诚实的 fallback，但它**不能声称库内 wall-clock deadline 可强制**。owner resolution 已确定 hard wall-clock 调用的 routing policy：库内不得承接，必须拒绝或路由到 external executor。外部 supervisor/process isolation 仍只是未完成的 **owner-level candidate**；Z4 没有证明它能给出硬 deadline，external executor 的设计/独立验收也必须定义被 bound 的事件（guest 终止、supervisor 观察、caller receipt 还是资源回收）、调度/隔离假设、termination/fence evidence，以及终止不可确认时的 unknown outcome/compensation 语义。那已经不是 pgagent_wasm 库内 typed step boundary；不得由 Z4 伪装成库内证据或现成硬保证。

## 7. S2 cancel/F5 语义裁决

1. **无 prior cancel 的 epoch interruption**：结构化 `Trap::Interrupt` 可在 typed-call 层识别；probe boundary 分类为 SQLSTATE `53000`、class `budget_exhausted_epoch`，backend 存活且 residue clean。`v26/z4/evidence/cases/s2/result.json`。
2. **host import cancel/timeout**：在显式 interrupt-aware host loop 中，`pg_cancel_backend` 与 `statement_timeout` 都在 bound 内终止；ordered Drop sentinels 证明该 probe 路径没有把 PostgreSQL longjmp 直接跳过 wasmtime/Rust frames；outer boundary 保真 SQLSTATE `57014`/class `query_canceled_host_import`。`v26/z4/evidence/cases/s2-host-cancel/result.json`。
3. **guest tight loop + epoch + cancel**：observer/sender 记录的 cancel request timestamp 先于 backend/trap timestamp；backend 对 cancellation 的 observation 发生在 epoch interruption/host boundary。最终 outer boundary 是 SQLSTATE `57014`/class `cancel_with_epoch_interruption`。关键限制：cancel request 到 cancel/trap observation 的间隔为 `340244000 ns`；即 PostgreSQL cancel 并非自行打断 continuous guest，而是在 epoch interruption/host boundary 后被 backend 观察和保真传播。`v26/z4/evidence/cases/s2-guest-cancel-epoch/result.json`。
4. **guest tight loop + fuel + cancel**：同类结论；observer/sender 记录的 cancel request 先于 backend `OutOfFuel` observation，最终 `57014`/`cancel_with_fuel_interruption`，delay `613441000 ns`。`v26/z4/evidence/cases/s2-guest-cancel-fuel/result.json`。
5. **zero-import no-interrupt negative control**：无 epoch/fuel 时 pg_cancel 后 2000 ms 内步不终止；harness 核验 scratch identity 后 SIGKILL，client connection loss，postmaster recovery validated。该行是 capture-only 负证据，不是安全证明。`v26/z4/evidence/cases/s2-guest-no-interrupt/result.json`。

**明确回答**：PostgreSQL cancel itself does **not** interrupt continuous zero-import guest execution. 它只能在 host import 显式 interrupt checkpoint、wasmtime epoch/fuel interruption 后的 host boundary、或其他尚未存在且未证明的机制处被观察。`57014` 永远不得成为 guest/父步可吞噬 typed outcome；它只能在最窄边界内为 cleanup 暂时捕获，随后由 outer SQL boundary 按 F5 保真重抛或使外层事务失败。

## 8. S3 ticker PG API 边界

S3 positive row 支持「可以构造一个不调用 PG API 的 ticker」：静态 audit 无 pgrx/pg_sys/SPI/memory-context 引用，动态 epoch interruption 工作，signal mask rc=0，residue clean。`v26/z4/evidence/cases/s3/result.json`。

两个 hazard rows 都是 capture-only `no-immediate-symptom`：

- `S3-TICKER-MEMCTX`：deliberate memory-context hazard ticker 启动后 5 s 未见 immediate symptom，fresh validation pass。`v26/z4/evidence/cases/s3-ticker-memctx/result.json`。
- `S3-TICKER-EREPORT`：deliberate ereport/logging hazard ticker 同样 no-immediate-symptom。`v26/z4/evidence/cases/s3-ticker-ereport/result.json`。

**no-immediate-symptom 不是安全证明。** PostgreSQL API、memory context、ereport/log、SPI、shared-memory 或 evidence writing 在 ticker thread 中仍然绝对禁止。正确解释只是：禁止纪律是必要的，且 hazard 不能反向证明「偶尔没崩所以可用」。ticker 只允许 `Engine::increment_epoch` 与 Rust-owned synchronization/time primitives；evidence/log writing 属于 backend main thread 或外部 observer，不属于 ticker。

## 9. 条件性选择语义与 owner resolution

### 9.1 Z4 推荐

**Z4 原始证据推荐（2026-12-04；不是 owner approval itself）：在且仅在 owner 接受 coarse enforcement 语义时，条件性选择 backend-local epoch ticker + mandatory fuel 的 defense-in-depth：**

- epoch 负责 continuous zero-import guest 的粗粒度中断兜底；
- fuel 负责确定性 Wasm operator-cost/work bound；
- `wall_clock_deadline` 不得被表述为库内硬上界；
- host import/compile/instantiation/serialization/outer SQL 时间必须另有独立预算与 interrupt-safe design；
- PostgreSQL cancel 仍按 F5 保真传播，不因为 epoch/fuel 先触发而被吞掉。

### 9.2 owner 已接受的 coarse epoch 方向——仍待合同化的建议文本

owner resolution 已在 semantic/direction 层接受普通库内 coarse epoch + mandatory fuel 方向。以下仍只是**建议文本**，不是合同修改，也不是 Z1b 升版：

> `wall_clock_deadline` is converted by the in-library engine into a floor-rounded epoch-tick budget for continuous guest execution. This provides coarse, nondeterministic, best-effort interruption only. Interruption may occur earlier or later than the nominal deadline; the in-library mechanism provides no hard upper bound, and ticker/backend scheduling delay can make lateness arbitrarily large. `fuel_limit` remains the only deterministic in-guest work bound. PostgreSQL cancellation may be observed only after a wasmtime interruption point or host boundary. A caller requiring hard wall-clock isolation must use an external executor or process-isolation boundary.

### 9.3 hard wall-clock / no-in-library fallback 语义文字（历史推荐与外部路由输入）

owner resolution 没有把普通库内执行降为 no-epoch/degraded semantics；普通库内 direction 是 coarse epoch + mandatory fuel。以下 degraded 文本保留为 Z4 原始证据推荐与 traceability 输入。对要求 hard wall-clock 的调用，owner resolution 的 routing policy 是库内拒绝或路由到经独立验收的 external executor；该 external executor 尚未完成设计/验收：

> `wall_clock_deadline` is not guaranteed as an in-library interruption boundary during continuous zero-import guest execution. In-library execution enforces `fuel_limit` as a deterministic guest operator-cost/work bound only; conversion from fuel to elapsed time is empirical, environment-specific, and has no worst-case wall-clock bound. Cancellation or timeout is not bounded in wall-clock time and may be observable only after a wasmtime interruption point or host boundary exists; `fuel_limit` bounds operator work, not elapsed time. A caller requiring a hard wall-clock execution boundary must use an external executor or process-isolation boundary; the in-library engine must not claim that guarantee.

### 9.4 owner resolution outcome

Z4 原先把下列问题交给 owner；**2026-12-05 owner resolution 已关闭其中的 semantic/direction 层问题**：

1. `wall_clock_deadline` 是否允许只是 coarse/best-effort in-library enforcement？**已解决：普通库内执行为 coarse、nondeterministic、best-effort epoch interruption，且 fuel mandatory。**
2. hard wall-clock 调用如何路由？**routing policy 已解决：库内执行不得承接，必须拒绝或路由到经独立验收的 external executor。**
3. external executor 的执行位置、termination/fence evidence、unknown outcome/compensation、调用方保证和验收责任？**仍未完成。** owner resolution 只给出路由方向和验收要求，未给出或批准具体 external executor 设计。
4. probe-local SQLSTATE `53000` 是否可进入生产错误映射，或 C4/Z1b 升版另选 SQLSTATE/typed-error metadata？**仍开放，属于合同/错误映射 gate。**

因此，owner semantic/direction 不再处于未定状态；但 Z1b contract upgrade、production enablement、external executor design/validation、production backend-exit hook/audit channel 均未批准或未关闭。Z4 仍不修改 Z1b。

## 10. owner-approved P0 design direction 的强制义务清单

owner resolution 仅批准 backend-local epoch ticker 为 **P0 设计方向**。以下全是 P0/C1/C4 的硬义务，不是可选项；任一无法满足即不得启用 epoch。生产启用还必须通过补证 gate；本节不是生产实现、生产启用或合同升版批准。

### 10.1 backend-local persistent engine lifecycle

- 不得在 postmaster/`shared_preload_libraries` 初始化 engine、component cache 或 ticker；engine 必须在 postmaster fork 后的 backend 内首次 wasm use 时 lazy 创建。
- Engine/component cache 只可在创建它的 backend 内复用；engine identity 必须绑定 backend pid/boot/creation nonce，禁止跨 backend 共享或迁移。
- Component cache 必须只读、不可变；编译/反序列化信任链归 C1/C4 fingerprint 与 artifact 治理。
- backend exit 前必须 invalidate/destroy runtime guard；ERROR 后是否继续复用必须经过 L5 等价验证；cleanup failure 一律 fail closed 并禁用该 backend runtime。
- FATAL/crash 后不得假设进程内 cleanup 已发生；postmaster/fresh backend recovery 是新链，不是旧 engine 的恢复。

### 10.2 ticker ownership/create/destroy/join/error recovery

- ticker 由 backend-local engine guard 拥有；每个 backend runtime 至多一个 ticker；不得共享给 postmaster 或其他 backend。
- ticker 只在 epoch enabled 且 runtime lazy initialization 成功后创建；创建失败、signal-mask 安装失败、线程 spawn 失败均 fail closed，不得静默退化为无 epoch。
- 线程启动时必须屏蔽所有可屏蔽 signals（`SIGKILL`/`SIGSTOP` 等不可屏蔽 signal 不存在可依赖的 blocking 语义）。probe 在 ticker closure 内第一时间调用 `pthread_sigmask` 并记录 `signal_mask_rc=0`；这只证明调用成功，不证明 spawn 后到 mask 安装前无信号窗口。生产若声称从创建即受保护，必须采用 spawning-thread pre-mask/inherited-mask 或等效设计并恢复 caller mask，且用专门 matrix 验证；本矩阵不关闭该窗口。
- ticker 只执行 `Engine::increment_epoch` 和 Rust-owned mutex/condvar/time/atomic 操作。**禁止** pgrx、pg_sys、SPI、memory context、ereport/log、PostgreSQL evidence writing、shared memory、网络/文件 IO 或任何 PostgreSQL API。
- 正常退出必须由 backend main thread 请求 stop 并执行真实 Rust `join`；禁止 detach，禁止把进程消失推定为 join 成功。生产必须使用 owner-approved PostgreSQL backend-exit hook/审计通道；Z4 的 `before_shmem_exit` + pre-opened JSONL 只是 probe-only evidence channel，不是生产 hook 批准。stop/join 必须幂等：exit hook 看到 `no_ticker` 只有在同一 backend 已有可审计的先前 join/stop receipt 时才合法，否则按 lifecycle failure 处理。join error、join latency、tick count、mask rc 必须可审计。
- join 不能用「超时后放弃」变成安全；join 超时/死锁即 lifecycle failure。若 join error、ticker panic、ticker heartbeat 停滞或 guard poison，必须禁止该 backend 后续 wasm execution 并 fail closed。
- ERROR 后 runtime 可复用的前提是按 L5 类矩阵验证；FATAL/crash/postmaster restart 后只允许在新 backend 中重建，不做跨进程恢复。
- ticker interval 是执行 profile/engine policy 的一部分；变更 interval 或调度方案必须重跑相关 matrix，不得当作无语义调参。

### 10.3 process-wide exact trap policy

- P0 若采用本证据链，process-wide policy 必须固定为 `macos_use_mach_ports=false`、`signals_based_traps=false`。
- 同一进程禁止混合不同 trap-policy engine configuration。mixed rows 的非崩溃结果不构成许可，`M0S0→M1S1` 已捕获 backend connection/signal loss。
- 其他三个精确 bool 组合只有单行 control pass，不是 lifecycle-proven alternatives；若要改选任一组合，必须先为该组合新增并执行完整预注册 L1–L9/S/P matrix。
- 在 owner-approved P0 design direction 下采用 §9.1 的 epoch+fuel branch 时，production evidence-transfer shape 是 `epoch_interruption=true` 与 `consume_fuel=true` 同时启用；实验矩阵中 `consume_fuel=false` 的 L8/S2/S3/no-fuel-baseline 等行是隔离归因控制，不是省略 fuel 的生产许可。PostgreSQL-side evidence shape additionally has `compiler=cranelift`、`component_model=true`、effective async `false`、effective parallel compilation `false`、`max_wasm_stack_bytes=524288`、panic profile `unwind`。Z4 不授权把这些当成可自由调参项；任何改变都必须重跑相应承重矩阵。
- `panic=abort` 永远禁止；Rust profile 必须保持 `panic="unwind"`。spike 的 dev/release profile 差异、优化级别和 offline vendor patch 不得自动转成生产 profile/supply-chain design。

### 10.4 Store/Instance/resource model

- 每个 step/attempt/cancelable fiber：fresh Store + fresh Instance；任何成功、trap、ERROR、cancel、abort 后均不得复用。
- Store 不跨线程迁移/共享；不在 backend 内实现多线程 worker fiber 模型，除非未来另有 PostgreSQL in-backend threaded evidence。
- nested/reentry 保持关闭。未来若开放，inner/outer 必须 distinct fresh Store/Instance，先补 nested/reentry matrix。
- fuel 必须保持启用并按 fresh Store 安装预算；epoch 不替代 fuel。普通调用必须按 §10.5 安装正 tick epoch deadline 与 finite fuel budget；不得因 epoch enabled 而省略 fuel。
- ResourceLimiter、memory/table/instance caps、栈上限、serialization/input/output caps 仍按上游 P0 义务执行；epoch 不覆盖 embedder/native heap。

### 10.5 timestamptz → tick budget conversion

- `wall_clock_deadline` 必须是 finite timestamptz instant；`infinity`/`-infinity`、缺失或已过期值在 v0 evidence-transfer 下 fail closed/调用无效，除非 owner 在合同升版中显式赋予其他语义。不得用本地时区解释。
- `now` 必须是武装 Store 当刻的实际 wall clock（`clock_timestamp` 等价语义），不得使用 transaction/statement start timestamp；取样、`set_epoch_deadline` 与 typed-call entry 必须相邻，并记录 conversion/arming gap。system wall-clock step after arming 不被 monotonic tick loop 跟踪，不能补偿。
- tick budget 必须取 `floor(remaining / nominal_tick_interval)`，可按实现另减明确 safety margin；**禁止 ceil**，因为 ceil 会有意把名义中断点推到 deadline 之后。floor 只消除取整方向误差，不消除 sleep/scheduler drift，因此不得称为严格保守时钟保证。
- 若 floor 结果为 0，必须在 guest entry 前按 budget exhausted/调用无效 fail closed；生产不得依赖 `set_epoch_deadline(0)` 的 immediate-trap 行为作为正常控制流。
- deadline 是 child meet 后的较早 UTC instant；跨 Engine 只能继承该 UTC deadline。`set_epoch_deadline` 是调用时相对当前 Engine epoch 的 tick 数，延迟取样/重复武装会移动 tick-space expiry。nested/reentry 当前关闭；若未来在同一 Engine 上重武装且要求 non-widening tick ceiling，必须另行设计并证明 absolute epoch ceiling/shadow-tick 机制，不得声称本矩阵已覆盖。
- 记录 conversion inputs（deadline、now、interval、tick budget、arming gap、engine epoch/tick state、later trap epoch）作为审计/预算 receipt 的内部证据；这些字段是否进 `budget_usage` 归 C4/Z1b 升版。
- 即使严格按上述转换，仍然只能宣称 coarse/best-effort，不得宣称 hard upper bound；ticker sleep/调度漂移不可消除。

### 10.6 error taxonomy / propagation

- probe 的 SQLSTATE `53000` + `budget_exhausted_epoch`/`budget_exhausted_fuel` 是 probe-local 对照，不是生产合同。C4/Z1b 升版必须把 epoch/fuel 映射到 closed typed error `budget_exhausted` 及可审计 subtype/receipt metadata，或显式批准另一 SQLSTATE 映射。
- ordinary guest trap 映射 `guest_trap`；实例不得复用。
- `QUERY_CANCELED`/statement timeout/FATAL/backend exit 不是 typed-error enum；`57014` 必须按 F5 保真传播，不得被 guest 或父步作为普通 outcome 吞噬。
- prior cancel 与 epoch/fuel trap 同时出现时，cancel precedence 必须高于 budget classification；outer SQL boundary 在返回/抛出任何 `budget_exhausted` 前必须检查 backend-visible pending-cancel state。joint receipt 必须区分 observer/sender cancel request timestamp（仅在该来源可提供时记录，不得伪造）、backend cancel observation、trap type/observation、ordering source、fuel/epoch facts。
- cleanup failure、ticker lifecycle failure、engine poisoning、未知 trap/error class 一律 fail closed，不得归为 business error，不得同 attempt 重试。
- typed call 返回 error 后不得出现 guest continuation/output；出现即证据失败。

## 11. Z1b `wall_clock_deadline` 合同影响评估

当前 Z1b v0-draft 的准确姿态（`v26/contracts/schema/logical-schemas-v0.md` §4）是：

- `wall_clock_deadline` 类型为 timestamptz instant，含义为 UTC 可比较墙钟截止点；
- 字段必填，缺失=调用无效；
- 子步 meet 合并函数为取较早 deadline；
- §4 明确说「`wall_clock_deadline` 的强制强度（尤其 guest 连续执行期间能否硬中断）留待 Z4 epoch 裁决，本节只规定数据形状与 meet 代数」。

因此：

1. **本裁决不改变数据形状**：字段仍为 timestamptz instant、必填、meet=earlier。
2. **本裁决不改变 meet 代数**：子步仍取较早 deadline，实际用量计入父级余额。`earlier-deadline` meet 只收窄输入，不会把 coarse tick enforcement 变成 hard enforcement。
3. **本裁决与 owner resolution 都没有修改合同。** owner resolution 是 semantic/direction approval，不是 Z1b contract upgrade；enforcement-strength 文字仍必须按 roadmap §9 走 Z1b 合同升版。
4. owner resolution 已选择普通库内 **coarse/best-effort epoch + mandatory fuel** 方向；合同升版必须明确写入 §9.2 类「coarse/nondeterministic/no hard upper bound」语义，否则实现会隐性夸大保证，生产启用也不得开始。
5. 对要求 hard wall-clock 的调用，routing policy 已确定：库内执行不得承接，必须拒绝或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。该 external executor 的设计/验收尚未完成。
6. C4 不得仅因 Z4 矩阵全绿或 owner direction 就把 `wall_clock_deadline` 写成「可强制/硬中断」。合同升版前不能声称合同已改；升版后普通库内最多也只能写 §9.2 的粗粒度语义，且必须保留 fuel mandatory。
7. Z4 原先三选一的 enforcement-strength 问题在 direction 层面已由 owner 收敛：ordinary in-library = coarse/best-effort epoch + mandatory fuel；**hard enforceable** 不是库内承接项；external route 只适用于要求 hard wall-clock 的调用，且必须经独立验收。§9.3 的 degraded/no-epoch fallback 保留为证据输入与 traceability，不是 owner 为普通库内执行选择的语义。

## 12. Harness process deviations 与证据可信度

WI3 的干净最终运行不是从头到尾无污染的一次性证据。`v26/z4/wi3-rerun-disposition-ledger.md` 明确承认下列 deviations。另有一个文档考古事实：WI5 前 README 曾保留 WI1 pre-registration 时期的「no experiment has run」表述；该表述已被 WI5 closeout README supersede，当前 README 又加入了 2026-12-05 owner-resolution addendum。执行状态仍以最终 matrix/evidence artifacts 为准。

- 初版 formal runner 复用固定 case directories 且未归档，导致 first failing L4/L8/L9 的完整 raw `result.json`、harness logs、PostgreSQL logs、exit JSONL、artifact hash sets **不可恢复地丢失**；first L6 attempts、first manual/ticker incidents、early artifact-control harness failures 同样不可完整重建。
- 这些失败被分类为 harness/probe defects，而不是 candidate-valid failure：例如 armed idle Store 未安装 fuel、manual increment 发生在 deadline installation 前、followup hello 在无 fuel engine 上错误安装 fuel、SIGSEGV injection 因 harness pid/connection defect 未真正发生、classification 读取错误字段。
- clean rerun 前 `matrix_runner.py` 已修正为把 pre-existing case evidence 与 top-level command artifacts 归档到 `v26/z4/evidence/archive/matrix-20261204T150944Z/`；最终 case directories 只含本 run id 产物。run identity、command、exit code、archive root 见 `v26/z4/evidence/matrix-command-log.json` 与 `v26/z4/evidence/wi3-final-summary.json`。
- `v26/z4/evidence/ctrl-persistent-baseline-pre-manual-order-fix-result.json` 保留了一例 pre-fix result；`v26/z4/wi3-progress.md` 保留了 manual stall incident 的 checkpoint 叙述。

**可信度裁决**：最终证据足以支持「在修正后 harness 下、在 macOS arm64 锁定环境中，backend-local epoch ticker 可以存在并实现粗粒度 selective interruption」这一窄结论。它不足以支持高保证生产生命周期断言，更不能 retroactively 证明丢失的首次失败不含 candidate 缺陷。若独立 review 对任一 root-cause harness/candidate 分类有异议，相关行必须视为 suspect 并重跑，不得默认接受。

仍开放的重要缺口：无 Linux/生产平台证据；无长期 soak/高负载调度饥饿矩阵；无 ticker panic/heartbeat loss/join pathological latency 专项；无 ticker spawn-to-mask signal-window 专项；无 overlapping concurrent backends 同时启用 epoch+fuel 的专门重复矩阵；无 wasmtime/native malloc heap 审计；无 release production profile 矩阵；无 in-backend threaded multi-fiber 或真正 nested concurrent shape；无 tight-loop statement_timeout、pg_terminate_backend、SIGTERM/fast-shutdown 覆盖；无硬墙钟上界；多数 destructive/hazard rows 样本量很小。

## 13. Z3 继承负证据边界

本裁决不突破 `v26/z3/z4-handoff.md` 与 `v26/designs/engine-language-decision-v1.md` 的边界：

- mixed trap-config ordering 的 signal/connection-loss 是 hazard control，不是根因证明；任何 mixed configuration 都禁止。
- raw `siglongjmp` observed no-crash 不是 ABI proof；`SELECT 1` liveness 不证明后续 wasm call 安全。
- `panic=abort` forbidden；Z3 signal-6 destructive evidence 已足够排除它。
- direct SQL cancel/statement_timeout 只证明 SQL-entry control，不证明 host callback 或 guest tight-loop cancel。Z4 补充的是 host-import 的 `pg_cancel_backend`/`statement_timeout`、tight-loop 的 `pg_cancel_backend` 与 epoch/fuel/no-interrupt 交互；它没有覆盖 tight-loop `statement_timeout`、`pg_terminate_backend`、SIGTERM/fast-shutdown。结论仍限本环境。
- PostgreSQL memory-context residue 不覆盖 wasmtime/native malloc heap。
- 所有证据均为 macOS arm64 only；不得外推 Linux、其他 PostgreSQL/wasmtime/pgrx/Rust 版本或生产部署。

## 14. 停止条件核对

| stopping condition | result |
|---|---|
| 三候选全部不可接受？ | **否。** epoch 对 coarse interruption 有正面证据；degraded/external 是诚实 fallback。 |
| 是否需要 owner-level decision？ | **语义/direction 层面已于 2026-12-05 解决。** 普通库内执行为 coarse/nondeterministic/best-effort epoch interruption 且 fuel mandatory；hard wall-clock 调用必须库内拒绝或路由到经独立验收的 external executor。production enablement、Z1b contract upgrade、external executor validation 与生产 exit-hook/audit gate 仍开放。 |
| per-Store selective interruption 是否失败？ | **否，但范围有限。** host-external same-Engine primitive 证据通过；PostgreSQL in-backend threaded/nested shape 未证明。 |
| 是否仍有 gate red？ | **最终修正后 clean matrix 无 red。** L2/L4/L6/L8/L9 全 pass；唯一 N/A 是允许的 S1 nested-shape。该结论受 §12 首次失败原始证据损失与 harness-defect 分类限制。execution matrix 无 red 不等于生产启用批准；补证、合同、external executor 与生产 hook/audit gates 仍开放。 |

## 15. 下游义务

### C4 预算实施

- 不得把 P3 calibration 写成 SLA/性能承诺；它只能作为 degraded semantics 输入与 fuel budget tuning 的 empirical evidence。
- 必须同时执行 fuel、memory/table、input/output、serialization、host SQL time/rows/bytes、compile/instantiation budgets；epoch 只是 continuous guest 的粗粒度兜底。
- `wall_clock_deadline` conversion、tick budget、trap epoch、cancel ordering、fuel consumed/remaining 必须进入可审计 receipt/usage 设计；精确字段归合同升版。
- 无 prior cancel 的 epoch/fuel exhaustion 映射 `budget_exhausted` 的生产语义仍待 C4/Z1b 批准；prior cancel 永远优先 `57014` propagation。

### P0 引擎内核

- owner resolution 仅批准 backend-local epoch ticker 为 P0 设计方向；P0 若沿该方向设计，必须实现 §10 全部义务。生产启用仍被禁止，直到补证 gate 关闭。P0 transfer 前还必须补齐 overlapping concurrent backends 同时启用 epoch+fuel 的承重矩阵，或由 owner 显式接受该残余风险。
- zero-import baseline、fresh Store/Instance、fixed trap policy、lazy backend-local engine、no-postmaster-init、ticker-no-PG-API 是硬前置。
- nested/reentry、多线程 in-backend fibers 保持关闭。
- epoch 不覆盖 host call blocking、编译/实例化/serialization、native heap 或 RSS；这些必须另行预算与审计。

### P1 host import

- host import 必须有自己的 interrupt-safe checkpoint 与 F2/F5 boundary；epoch/fuel 不会唤醒 blocking host call。
- `57014` 只能在最窄 cleanup 边界暂时捕获，随后由 outer SQL boundary 保真传播；不得转 guest outcome。
- nested guest→host→guest 不得借 `S1-FUTURE-REENTRY` serialized simulation 开放。

### supply-chain/profile transfers

- Z4 使用 wasmtime crate exactly 44.0.0、pgrx exactly 0.19.1、Rust 1.96.0、离线 candidate-local vendor patch；这些是 spike reproducibility facts，不是生产供应链批准。
- `panic="unwind"` 是硬 invariant；`panic=abort` 禁止。dev spike profile 的 lifecycle/pass 证据不得自动等同于 release opt-level/production build；任何 release profile 转移必须重跑至少 lifecycle/epoch/cancel 承重矩阵。
- wasmtime/pgrx/Rust/PostgreSQL 任一版本升级都必须重跑 Z4 等价矩阵并更新 engine fingerprint/compiler-options/trap-policy facts。macOS arm64 结果不得转移到 Linux；Linux 需要独立 matrix。

## 16. 最终状态声明

本文冻结两层状态：**（1）2026-12-04 Z4 evidence verdict 是 `conditional owner decision`：backend-local epoch ticker 在窄证据范围内可作为 coarse continuous-guest interruption layer，other watchdog 作为独立库内候选被拒，fuel-only/degraded/external executor 是诚实 fallback；（2）2026-12-05 owner resolution 已在 semantic/direction 层批准普通库内 `wall_clock_deadline` 为 coarse、nondeterministic、best-effort epoch interruption 且 fuel mandatory，批准 backend-local epoch ticker 仅为 P0 设计方向，并确定 hard wall-clock 调用必须库内拒绝或路由到经独立验收的 external executor。** owner resolution 没有执行 Z1b 合同升版、没有批准生产实现或生产启用、没有完成 external executor design/validation、没有批准生产 backend-exit hook/audit channel、没有关闭补证 gates、没有消除 WI3 原始证据损失，也没有把 macOS arm64 结果外推到任何其他平台。nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。
