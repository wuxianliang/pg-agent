# v26-Z4 WI1 — pre-registered experiment design

日期：2026-12-04 · 状态：**design-only pre-registration; no experiment has run** · 权威编排：`prompt-exports/z4-orchestration-plan-2026-12-04.md` · 权威 Z4 plan：`docs/plans/v26-z4-epoch-interrupt-spike-plan-2026-12-03.md`

本文与 `case-registry.json` 由同一数据模型生成。若文字与机器注册表出现无意差异，`case-registry.json` 是执行核对面，本文是解释/评审面；两者都不授权开始实验。WI2/WI3 只能实现/执行这里登记的 case，不得即兴补场景后冒充预注册。

## 0. 非目标与硬边界

- 本文件不是 harness 实现，不是生产 `pgagent_wasm` 设计或代码批准。
- WI1 没有运行任何 experimental probe、PostgreSQL scratch matrix、cargo build、Z3 gate 或 wasm execution。
- 未来 L6/FATAL/crash/hazard rows 只能在一次性 empty scratch copied PostgreSQL 18.4 cluster 中运行；不得在任何有数据实例运行。
- 所有证据范围仅为 macOS arm64、本机 PostgreSQL 18.4、Rust 1.96.0、pgrx/cargo-pgrx 0.19.1、wasmtime crate 44.0.0。不得外推 Linux/生产平台。
- 不使用真实 provider/network API；cargo 构建按 Z3 离线模式。
- `panic=abort` 禁止。Z3 的 signal-6 destructive control 已足以排除它，本设计不设置任何 panic-abort case。

## 1. 状态词汇与 M1/§4 张力登记

Z4 plan M1 写「每格四态记录」，§4 写「每格三态：pass/fail/not-executed」。本设计不静默二选一，显式登记该张力，并采用编排计划要求的保守机器词汇：

| state | meaning |
|---|---|
| `pass` | actually executed and satisfied the row's pre-registered pass predicate; in rows explicitly marked `result_semantics=capture-only`, pass means the physical outcome was completely captured and classified |
| `fail` | actually executed and violated the row's pre-registered pass predicate; in predicate rows this includes crash, deadlock, misclassification, or other valid negative evidence |
| `not-applicable` | evidence-backed reason the cell does not apply |
| `not-executed/missing` | not executed or insufficient evidence |

硬规则：**L2/L4/L6/L8/L9 是必测承重格；任一为 `not-executed/missing`，M1 gate 红**。Gate color measures completeness, not candidate quality. Separately, any `fail` on L2/L4/L6/L8/L9 makes the backend-local epoch ticker lifecycle verdict negative. `not-applicable` on those five cells is forbidden unless the coordinator records a written waiver before execution. 崩溃、死锁、signal、connection loss、取消误分类、残渣不是「卡住」，也不得隐藏。Predicate row 中它们按预写谓词通常是有效 `fail`；`capture-only` row 中它们先记录为 `observed_outcome`，case `pass` 只表示捕获/分类完整，绝不表示行为安全。`not-applicable` 必须有结构性证据，不得作为省事出口。

## 2. Z3 负证据解释纪律

1. mixed conservative/default ordering 的 signal-4/connection-loss 证据只是 **hazard control**；它证明存在 ordering-sensitive hazard，不证明根因，更不批准任何 mixed config。all-default/all-conservative 的单次受控结果也不是安全证明。
2. raw `siglongjmp` 穿透 wasmtime/Rust frames 后 observed no-crash 不是 ABI proof；`SELECT 1` 不证明后续 wasm 调用安全。
3. `panic=abort` forbidden；不得作为生产或 spike 配置，只允许引用 Z3 既有 negative evidence。
4. direct SQL cancel/statement_timeout 只证明 SQL-entry control；它不证明 host callback 内 cancel，也不证明 guest tight-loop cancel。
5. PostgreSQL memory-context residue 不覆盖 wasmtime/native malloc heap。
6. 所有 Z3/Z4 证据均是 macOS arm64 only。

## 3. 固定设计选择

### 3.1 主 lifecycle policy

本设计选定 **conservative primary lifecycle policy**：

```text
macos_use_mach_ports = false
signals_based_traps  = false
```

理由：PostgreSQL backend 是 postmaster fork 出的进程，wasmtime 文档明确 Mach-port/fork 交互风险；signal-based traps 又涉及进程级 signal handler。Z4 的首要问题是生命周期/安全语义而不是性能，因此最保守的显式 bool 组合作为 L1–L9 主矩阵。它不是最终裁决；另外三个精确 bool 组合都有单 policy control rows，mixed rows 全部 hazard-only。若 conservative primary 失败，该失败是 epoch/backend-local ticker 候选的负面证据；不得未经授权把另一组 control-only bool 组合冒充为 lifecycle-proven policy。**WI1 review resolution:** 这个广度在 conservative Z4 scope 内足够，因为 canonical/Z3 handoff 要求的是「选定单一 process-wide policy」的 lifecycle matrix；它不要求四组 bool 各自跑完整 matrix。若未来要改选非 M0S0 policy，必须先新增并执行该 policy 的完整预注册 L1–L9 matrix。

### 3.2 共同 wasmtime/Store 事实

除逐 case 明示的 bool 外，所有 wasm execution rows 使用：wasmtime crate `44.0.0`，`default-features=false`，features `runtime`,`cranelift`,`component-model`；有效 async `false`；有效 parallel compilation `false`；panic profile `unwind`；compiler `cranelift`；`max_wasm_stack=524288` bytes。Z3-style StoreLimits 初始登记为 memory `536870912` bytes、instances `16`、memories `16`、tables `16`、`trap_on_grow_failure=true`。WI2 若必须调整这些数值，必须在实现说明中列明并回填到 registry；不得隐性变更。

### 3.3 Engine/Store/Instance 形态词汇

- `backend-persistent`：backend-local lazy persistent Engine + backend-local read-only component cache；每次 typed call fresh Store + fresh Instance；不池化/复用执行状态。
- `fresh-per-call`：Z3 对照形态；每次 SQL probe 新 Engine/Component/Store/Instance。只作 control，不作生产 lifecycle 结论。
- `host-external-multi-store-same-engine`：S1 主探针；**PostgreSQL 外的 standalone host process** 内一个 Engine、两个 non-PG worker threads 各持独立 Store/Instance。它回答 wasmtime Engine/Store/Instance 隔离粒度原语，但不证明 PostgreSQL backend lifecycle、v26 nested shape、未来 reentry 或任何 in-backend threaded worker shape。当前 registry **没有**登记 in-backend threaded multi-store 探针；若未来确需该风险探针，必须另立显式 hazard/probe row，且永远不得替代 host-external S1 evidence。
- `future-reentry`：outer Store live、host callback 同步 inner Store 的未来重入模拟；不授权开放 nested execution。
- `preload-positive-control`：仅在 `L2-POSITIVE-CONTROL` 中使用的 feature-gated hazard control；故意在 postmaster `_PG_init` 创建 Engine，验证 fork-inspection 有正向检测能力。它不是生产 lifecycle 形态，也不授权 postmaster engine/ticker。
- `none`：不实例化 wasmtime engine 的 harness/SQL control；仍登记若实例化会使用的精确 bool 值以满足机械可比性。

### 3.4 Fuel runtime resource policy

`consume_fuel` 是 Engine config bool；fuel quantity requires a fresh per-Store budget, so the registry records it separately in `store_resource_shape.initial_fuel_units` rather than pretending it is an Engine bool. Small fixed hello/trap/host-import rows use exactly `1000000` units, matching the Z3 probe scale. P3 finite-work rows use exactly `1000000000000` units so calibration measures completion rather than accidental OutOfFuel. `S2-GUEST-CANCEL-FUEL` uses only the frozen formula recorded in its row. Lifecycle rows whose purpose is ordinary engine/ticker lifecycle or error/process recovery use the production-like combined `epoch_interruption=true, consume_fuel=true` engine configuration. Rows whose purpose is to measure epoch interruption itself (for example L8, S1, S2 epoch rows, and epoch controls) set `consume_fuel=false` so fuel exhaustion cannot mask or imitate an epoch failure; this resource-mode distinction is pre-registered row design, not a trap-policy bool mixture.

### 3.5 新 fixed finite-work/spin component 预注册义务

Z3 只固定 hello/trap/host-import。L8、S1/S2/S3、P3 与 epoch controls 需要两个新的 Z4 fixed loop artifacts。WI2 必须在任何 dependent case 执行前创建并冻结它们，记录 SHA-256、WAT/WIT 源、语义和 digest manifest；这是 implementation prerequisite，不是 coordinator/owner 合同裁决。预注册语义分为两个独立 zero-import artifact，二者都导出 `probe(input: list<u8>) -> list<u8>`：finite-work artifact 要求 input exactly 8 bytes，按 little-endian u64 读作 iteration count，正常返回 exactly 8 bytes little-endian completed-iteration count；spin artifact 使用同等循环体但不正常返回，且本 registry 中每次 spin invocation 的 input exactly empty bytes。保留路径为 `v26/z4/component/z4-finite-work.{wat,wit}`、`v26/z4/component/z4-spin.{wat,wit}`、`v26/z4/component/artifacts/z4-finite-work-component.wasm`、`v26/z4/component/artifacts/z4-spin-component.wasm`；digest manifest 为 `v26/z4/component/artifacts/z4-digest-manifest.json`。一旦冻结，WAT/WIT、component bytes、digest entries 和 input semantics 不得修改；任何修正必须使用新 artifact identity 并在执行前修订 registry。

### 3.6 Probe-local boundary classification table

为了让 S2 可机械判定，registry 冻结一张 **probe-local** `boundary_classification_table`：无 prior cancel 的 `Trap::Interrupt`/`OutOfFuel` 在 outer SQL boundary 记录 SQLSTATE `53000`，class tag 分别为 `budget_exhausted_epoch`/`budget_exhausted_fuel`；host-import cancel 是 SQLSTATE `57014` + `query_canceled_host_import`；prior cancel 先于 epoch/fuel trap 被观察时，最终 SQLSTATE 必须是 `57014`，class tag 分别为 `cancel_with_epoch_interruption`/`cancel_with_fuel_interruption`，并要求 joint receipt。普通 guest trap 对照是 `38000`。该表只用于 spike 对照，不是生产 SQLSTATE 合同；生产合同须在未来 epoch decision/Z1b 升版中重新裁决。Guest-swallow 的机械测试是：typed call 不得返回 Ok guest output，中断后不得出现 guest continuation/output，outer SQL boundary 必须报告表中 SQLSTATE/class tag。

### 3.7 Probe-only backend-exit observation channel（WI1 review resolution）

L4/L9 的退出观测不再是 open coordinator decision。Conservative probe-only shape 固定为：backend main thread 在 lazy engine guard 初始化时（fork 后、postmaster/preload 之外）最多注册一次 `before_shmem_exit` hook；hook 使用预先打开的 per-backend/per-case JSONL OS evidence file 记录 `exit_hook_enter`、`ticker_stop_requested`、`join_begin`、`join_end_or_join_error`、`exit_hook_leave`，并由外部 observer 用 pid/liveness/server log  corroborate。Hook 必须在 backend main thread 执行真实 Rust thread `join`；不得 detach ticker，不得把进程消失推定为 join 成功。`join_bound_ms` 是观测 fail threshold，不是把 join 变安全的异步 timeout。若 crash/hang 导致 JSONL 尾部缺失，observer 只能据 partial events + pid/log 判 fail/missing，绝不能判 join pass。Ticker 自身只调用 `Engine::increment_epoch` 与 Rust-owned synchronization/time primitives；不写 PostgreSQL evidence、不调用 PostgreSQL API。Evidence writing 只属于 backend main-thread exit hook 的 probe-only OS-file channel。

### 3.8 Other-watchdog candidate coverage and three-candidate comparison（WI1 review addition）

Canonical adjudication compares three candidates: backend-local epoch ticker, other watchdog, and no in-library epoch/degraded semantics or external executor。原 candidate registry 只覆盖 epoch 与 fuel/no-epoch inputs，缺少 other-watchdog 形态面；这会使最终裁决在执行后即兴解释。WI1 因此冻结 `watchdog_form_matrix`、mandatory analysis row `WDG-CANDIDATE-FORM-MAP`、以及 `three_candidate_comparison_rule`。

固定形态分类如下，执行后不得新增形态冒充预注册证据：

- `timer_plus_pg_cancel_backend`：**testable in-process but not hard continuous-guest deadline**。它可由 `S2-HOST-CANCEL`/`S2-GUEST-NO-INTERRUPT` 分别证明 host checkpoint cancel 与 zero-import tight-loop 缺口；即使 host checkpoint positive，也不能满足连续 guest hard wall-clock。
- `timer_plus_host_checkpoint_flag`：**structurally excluded for the zero-import tight-loop evidence question**，因为固定 spin workload 没有 host callback/checkpoint；不授权额外 hazard runtime case。
- `timer_plus_supported_per_store_cancel_api`：**structurally unavailable unless the locked wasmtime crate 44 API/source inventory proves otherwise**。Z4 不得发明不存在 API；API absence 是 structural evidence，不是 experiment fail。
- `timer_plus_engine_epoch_increment`：**epoch-ticker alias, not independent other-watchdog evidence**。无论是否口语称 watchdog，只要 timer 调 `Engine::increment_epoch`，证据只能归 epoch ticker candidate，不得双重计数。
- `timer_plus_signal_or_thread_kill_inside_backend`：**structurally excluded as in-process typed cancellation**。进程/线程销毁可以是 cleanup 或外部隔离事实，但不是 library step 的 ordinary typed-error boundary；本 registry 不授权新增 signal/thread-kill hazard case。
- `external_supervisor_process_isolation`：**external-executor-only**，只属于 no-in-library-epoch/degraded/external-executor branch 的 owner-level future program，不得冒充 in-process watchdog evidence。
- `fuel_only_instruction_budget`：**not a wall-clock watchdog**。P3/S2 fuel rows 支持 degraded instruction-count semantics，但 calibration 不得升级为 hard wall-clock guarantee。

`WDG-CANDIDATE-FORM-MAP` 是 mandatory analysis-only row，不运行 PostgreSQL/wasmtime probe。它必须在相关执行行完成后：引用固定 evidence rows 或 structural API/source inventory；填充三候选输入矩阵；按 `supported`/`refuted`/`insufficient-evidence`/`structurally-excluded`/`out-of-scope-owner-decision` 标注 continuous guest enforceability、typed ordinary error、cancel precedence、lifecycle/join safety、Store isolation、host API legality、degraded-semantics honesty。它不得选择生产合同；Z1b `wall_clock_deadline` 语义/升版仍是 coordinator/owner boundary。

## 4. 共同 residue checks 与 forbidden observations

PostgreSQL-backed cases 至少执行 machine registry `common_residue_checks` 中的检查：server-log byte-offset scan、backend end state、xid/xmin/xact_start、locks、prepared xacts、subxact、memory-context aggregate ±10%、liveness/fresh-backend validation、scratch cleanup。Lifecycle rows 额外检查 ticker join、engine id 跨 backend 泄漏。`host-external` standalone cases 没有 PostgreSQL cluster/backend，因此使用 registry `host_external_residue_checks`：host process exit/panic、thread join、无 PostgreSQL contact、artifact/config/input/thread/timestamp completeness、临时文件 cleanup。`analysis-only` rows 使用 `analysis_residue_checks`。两类非 PostgreSQL rows 都必须显式记录 PostgreSQL identity/log/residue 字段的 `applicable=false` reason；不得把不适用静默省略。

共同禁止解释列于 `common_forbidden_observations`；核心是不得把 no-crash 当安全证明、不得把 direct SQL cancel 当 wasmtime cancel 证明、不得隐藏 fail evidence、不得 macOS→Linux 外推。S1 额外禁止把 host-external standalone evidence 冒充 backend lifecycle/nested/reentry/in-backend threaded worker proof。

## 5. Case catalog

## P1 lifecycle matrix L1–L9

### `L1` — shared_preload_libraries preload must not initialize engine or ticker

- Canonical cell: `L1`; mandatory: `false` (`m1-nonmandatory`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty with the probe library named in shared_preload_libraries; Unix socket only; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `"z4_epoch_probe"`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"created_only_after_first_use": true, "interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. install the probe library into the scratch copied pkglib tree and start postmaster with shared_preload_libraries='z4_epoch_probe'
  2. wait 3000 ms after postmaster start and scan the server log/instrumentation for any engine or ticker creation before backend use
  3. connect the first backend and query the inspection function before any wasm call; it must report no backend-local engine yet
  4. invoke the fixed hello component once and inspect lazy creation pid/boot/engine identity
  5. close the backend normally and validate postmaster survival plus residue
- Expected result: **pass**: postmaster starts; no engine/ticker is created in postmaster or merely by backend connection; first wasm use lazily creates backend-local state in the backend pid; hello returns exact bytes; no crash/restart/residue; **fail**: preload fails ambiguously, engine/ticker is created in postmaster or before first use, first use crashes/hangs, or residue appears.
- Observation window: `postmaster_start_budget_ms=30000`; `post_start_settle_ms=3000`; `per_statement_ms=10000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - L1 is non-mandatory because the design already prohibits postmaster initialization, but if it is executed the expected answer must be that lazy creation has no hidden preload dependency.
- Reserved evidence paths: `v26/z4/evidence/cases/l1/result.json`, `v26/z4/evidence/cases/l1/summary.md`, `v26/z4/evidence/cases/l1/postgres.log`, `v26/z4/evidence/cases/l1/artifacts`.
### `L2` — postmaster fork/backend boundary: no inherited engine or ticker state

- Canonical cell: `L2`; mandatory: `true` (`m1-hard`); result semantics: `predicate`; red if missing: `true`; M1-hard: `true`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `2`, observer count `1`, concurrency `two sequential target backends`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Required companion cases: `["L2-POSITIVE-CONTROL"]`.
- Scratch phase shapes: `[{"cluster": "fresh copied scratch cluster", "phase": "normal", "shared_preload_libraries": null}, {"cluster": "separate fresh copied scratch cluster after phase-normal cleanup", "phase": "preload", "shared_preload_libraries": "z4_epoch_probe"}]`.
- Ticker shape: `{"created_only_after_first_use": true, "interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. phase N (normal cluster): start a scratch postmaster without preload
  2. connect backend A, inspect that no engine exists at connection time, invoke hello once to lazily create engine/ticker, record backend pid/boot/engine instance id/ticker id, then close normally
  3. connect backend B and repeat the inspection before first use and after first use
  4. compare backend A/B identifiers and scan for fork-related crash, Mach-port, signal, or use-after-free evidence
  5. phase P (preload cluster): stop phase-N cluster completely, initialize a separate fresh copied scratch cluster with shared_preload_libraries='z4_epoch_probe', repeat backend A/B inspection and first-use identity comparison
- Expected result: **pass**: in both normal and preload phases, every backend reports no engine at connection time; each lazily creates a distinct backend-local engine/ticker in its own pid; no pre-fork state is reused; all probes return correct bytes; postmasters and backends behave cleanly; companion L2-POSITIVE-CONTROL has passed so the inspection path is known to detect pre-fork state; **fail**: in either phase, any inherited live engine/ticker is observed, identifiers collide in a way implying reuse, first post-fork use crashes/hangs, or server log shows Mach/signal/fork residue; **not-executed/missing**: L2-POSITIVE-CONTROL cannot validate inspection sensitivity, or either lifecycle phase lacks enough independent evidence; inspection/harness insufficiency is not treated as candidate pass/fail.
- Observation window: `per_backend_ms=15000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - Mach-port fork documentation makes fork/backend boundaries load-bearing even though production design requires lazy backend-local initialization; lack of inherited state is an observation about this harness, not a general fork-safety proof.
- Reserved evidence paths: `v26/z4/evidence/cases/l2/result.json`, `v26/z4/evidence/cases/l2/summary.md`, `v26/z4/evidence/cases/l2/postgres.log`, `v26/z4/evidence/cases/l2/artifacts`.
### `L2-POSITIVE-CONTROL` — fork-detection positive control: preloaded pre-fork engine must be visible to inspection

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `preload-fork-positive-control-hazard`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `2`, observer count `1`, concurrency `two sequential target backends in one destructive preload cluster`; shared_preload_libraries `"z4_epoch_probe"`.
- Engine/store/instance shape: feature-gated hazard control shape: _PG_init deliberately creates one Engine in the postmaster so forked backends inherit visible pre-fork state; no production lifecycle meaning. Engine lifetime: created deliberately in postmaster preload for positive-control detection only; Store: none in postmaster; Instance: none in postmaster.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. compile a clearly feature-gated positive-control variant whose _PG_init creates one Engine in the postmaster and records a probe-only pre_fork_engine_id plus postmaster pid in process memory; no ticker is created
  2. start a dedicated destructive scratch cluster with shared_preload_libraries='z4_epoch_probe' using that variant
  3. connect backend A before any wasm call and invoke the inspection control; it must report the inherited pre_fork_engine_id and original postmaster pid if forked memory state is visible
  4. connect backend B and repeat; compare whether both backends report the same inherited pre-fork id, proving the inspection can distinguish inherited state from lazy backend-local creation
  5. record any crash/hang/connection loss exactly; inability to start the positive-control variant is fail evidence for the control, not a silent skip
- Expected result: **pass**: both backends either report the same inherited pre-fork engine identity before first use, validating inspection sensitivity, and postmaster behavior is completely classified; if a backend crashes before inspection the control cannot validate sensitivity and therefore does not pass; **fail**: inspection reports no inherited state in either backend, ids differ as if lazily created, the control variant cannot start, evidence is missing/ambiguous, or crash/hang prevents the required inspection.
- Observation window: `postmaster_start_budget_ms=30000`; `per_backend_ms=10000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - This feature-gated control deliberately violates the production lazy-backend rule in a disposable scratch cluster. It exists only to prove that L2's inspection is capable of detecting inherited pre-fork state.
- Reserved evidence paths: `v26/z4/evidence/cases/l2-positive-control/result.json`, `v26/z4/evidence/cases/l2-positive-control/summary.md`, `v26/z4/evidence/cases/l2-positive-control/postgres.log`, `v26/z4/evidence/cases/l2-positive-control/artifacts`.
### `L3` — backend first-use lazy creation overhead and correctness

- Canonical cell: `L3`; mandatory: `false` (`m1-nonmandatory`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `5`, observer count `1`, concurrency `five sequential fresh backends in one cluster`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"created_only_after_first_use": true, "interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. in each of five fresh backends, inspect engine state immediately after connect
  2. invoke fixed hello with binary input and record lazy engine/component creation duration, instantiation duration, typed-call duration, and correctness
  3. invoke hello a second time in the same backend to distinguish first-use creation from warm reuse
- Expected result: **pass**: all five backends show creation only at first wasm use, exact hello output, and complete monotonic timing records containing lazy-create/instantiate/typed-call fields; second use does not create a second engine in the same backend; **fail**: hidden creation at connect/preload, incorrect output, duplicate/uncontrolled engine creation, crash/hang, or missing timing evidence.
- Observation window: `per_backend_ms=10000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - Timings are diagnostic distributions only and must not become performance commitments.
- Reserved evidence paths: `v26/z4/evidence/cases/l3/result.json`, `v26/z4/evidence/cases/l3/summary.md`, `v26/z4/evidence/cases/l3/postgres.log`, `v26/z4/evidence/cases/l3/artifacts`.
### `L4` — backend normal exit: bounded ticker join without deadlock

- Canonical cell: `L4`; mandatory: `true` (`m1-hard`); result semantics: `predicate`; red if missing: `true`; M1-hard: `true`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `5`, observer count `1`, concurrency `five sequential target backends, each closed normally`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": {"armed_store_no_execution": 30}, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"interval_ms": 10, "join_bound_ms": 2000, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "shutdown_path": "backend process-exit cleanup hook in backend main thread", "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. in each target backend, lazily create engine/ticker; create one fresh Store with epoch deadline +30 ticks but do not start any guest typed call, so the backend remains idle and closable
  2. close the SQL connection normally without an explicit application-level ticker shutdown call
  3. use the probe-only backend-exit cleanup hook/instrumentation to record ticker stop begin/end, join latency, and whether the join bound was met
  4. observer validates postmaster health and scans the server log after each exit
- Expected result: **pass**: 5/5 normal backend exits join ticker within 2000 ms; no surviving backend contains a dangling ticker; no deadlock, postmaster damage, or residue; **fail**: any join exceeds 2000 ms, cleanup hook deadlocks, backend/postmaster crashes unexpectedly, ticker writes/uses PostgreSQL APIs, or evidence is insufficient to classify the exit.
- Observation window: `per_backend_exit_ms=10000`; `join_bound_ms=2000`; `total_case_ms=90000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - Exit instrumentation is fixed by registry probe_exit_observation_channel: a backend-main-thread before_shmem_exit hook plus pre-opened probe-only JSONL evidence file. The ticker itself remains forbidden from PostgreSQL APIs; instrumentation must not launder PostgreSQL API use through it.
- Reserved evidence paths: `v26/z4/evidence/cases/l4/result.json`, `v26/z4/evidence/cases/l4/summary.md`, `v26/z4/evidence/cases/l4/postgres.log`, `v26/z4/evidence/cases/l4/artifacts`.
### `L5` — backend ordinary ERROR then continued engine/ticker usability

- Canonical cell: `L5`; mandatory: `false` (`m1-nonmandatory`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. create backend-local engine/ticker with successful hello
  2. cause a controlled ordinary PostgreSQL division-by-zero inside the protected host-import path
  3. cause a fixed guest trap in a separate fresh Store/Instance
  4. issue SELECT 1 and two successful hello calls in the same backend, each using a fresh Store with distant epoch deadline +100000 ticks
  5. compare pre/post engine identity, ticker liveness, transaction nest level, and residue
- Expected result: **pass**: ordinary ERROR and guest trap are classified without connection loss; same engine/ticker remains coherent or any explicit reinitialization is recorded as such; subsequent SELECT 1 and both hello calls complete; residue clean; **fail**: backend dies, engine/ticker is silently corrupted, errors are misclassified as success, subsequent wasm use fails ambiguously, or residue appears.
- Observation window: `per_statement_ms=10000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/l5/result.json`, `v26/z4/evidence/cases/l5/summary.md`, `v26/z4/evidence/cases/l5/postgres.log`, `v26/z4/evidence/cases/l5/artifacts`.
### `L6` — FATAL and backend-crash recovery with ticker active

- Canonical cell: `L6`; mandatory: `true` (`m1-hard`); result semantics: `predicate`; red if missing: `true`; M1-hard: `true`; hazard: `fatal-and-crash-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `3`, observer count `1`, concurrency `one FATAL target, then concurrent crash-target plus ticker-bearing sibling in one dedicated scratch cluster`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": {"armed_store_no_execution": 30}, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. subcase FATAL: start target backend A, create engine/ticker, arm epoch, then invoke the probe-only controlled ereport(FATAL) path; observer records SQLSTATE/connection/postmaster reaction
  2. validate postmaster acceptance and run hello in a fresh backend within the recovery window
  3. subcase CRASH: start crash-target backend B and sibling backend C concurrently; create engine/ticker in both, arm epoch, and record B/C pg_backend_pid values
  4. before injecting SIGSEGV into B, verify B's parent pid equals the scratch postmaster pid read from postmaster.pid, the postmaster pid file still belongs to this scratch cluster, and B's executable image is the copied scratch postgres binary when platform tooling exposes it
  5. inject SIGSEGV externally into verified scratch backend B only; observe B death, sibling C termination during postmaster recovery, postmaster log/restart behavior for 30000 ms, then validate a fresh backend; count automatic restart/crash-recovery cycles
- Expected result: **pass**: both destructive subcases are completely captured; the crash subcase confirms sibling C is terminated during recovery without hang; postmaster either remains healthy or completes automatic crash recovery within 30000 ms; fresh backend validation succeeds; no restart loop above two recovery cycles and no evidence of signal reentry/use-after-free symptoms; **fail**: postmaster dies or restart loop worsens, sibling C hangs or is unaccounted for, fresh backend cannot validate, signal evidence is missing/ambiguous, the signal-injection precondition fails, or crash/connection loss is hidden.
- Observation window: `fatal_observation_ms=10000`; `crash_observation_ms=30000`; `fresh_backend_validation_ms=10000`; `total_case_ms=90000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - FATAL SQLSTATE/connection loss, backend signal number, postmaster restart/recovery log lines, fresh-backend validation, restart-cycle count, and cleanup outcome
  - crash and connection loss are expected possible outcomes and must be preserved as negative evidence
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - panic=abort is not used. The crash subcase is external SIGSEGV fault injection in a disposable scratch backend, not a production configuration probe.
- Reserved evidence paths: `v26/z4/evidence/cases/l6/result.json`, `v26/z4/evidence/cases/l6/summary.md`, `v26/z4/evidence/cases/l6/postgres.log`, `v26/z4/evidence/cases/l6/artifacts`.
### `L7` — postmaster restart: clean whole-chain rebuild

- Canonical cell: `L7`; mandatory: `false` (`m1-nonmandatory`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty and deliberately stopped/restarted under pg_ctl control; Unix socket only; target backends `2`, observer count `1`, concurrency `one pre-restart target and one post-restart target`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. start scratch cluster and target backend A; create engine/ticker and record postmaster/backend boot identity
  2. run pg_ctl -w -m fast restart while backend A may still have ticker state
  3. confirm postmaster restart completes, old backend exits, and no stale postmaster.pid/backend processes remain
  4. connect backend B, verify no inherited engine identity, lazily create fresh state, and run hello using a fresh Store with distant epoch deadline +100000 ticks
- Expected result: **pass**: restart completes within 30000 ms; old backend state cannot be observed in backend B; fresh lazy creation and hello probe succeed; logs contain no deadlock/restart-loop residue; **fail**: restart hangs/fails, old engine/ticker identity leaks into B, postmaster crash loop occurs, or fresh validation fails.
- Observation window: `restart_budget_ms=30000`; `per_backend_ms=10000`; `total_case_ms=70000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/l7/result.json`, `v26/z4/evidence/cases/l7/summary.md`, `v26/z4/evidence/cases/l7/postgres.log`, `v26/z4/evidence/cases/l7/artifacts`.
### `L8` — concurrent multi-backend isolation

- Canonical cell: `L8`; mandatory: `true` (`m1-hard`); result semantics: `predicate`; red if missing: `true`; M1-hard: `true`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty, sized for concurrent backend connections; Unix socket only; target backends `4`, observer count `1`, concurrency `four simultaneous target backends plus one observer`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 30, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "one backend-local ticker per backend", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. open four target backends and hold a start barrier
  2. in each backend lazily create engine/ticker and start the fixed spin component with store epoch deadline +30 ticks at a 10 ms tick interval
  3. release the barrier so all four executions overlap
  4. record per-backend engine id, store id, trap class, timestamps, and completion order; then run hello in each backend
  5. observer checks activity/locks/xact/memory residue after all target work completes
- Expected result: **pass**: 4/4 backends create distinct backend-local engines/tickers; each spin is interrupted by its own deadline within 200-1000 ms without cross-backend cancellation, corruption, deadlock, or wrong-byte output; residue clean in all backends; **fail**: any backend affects another backend, engine identifiers/state cross processes, one backend's interrupt/crash kills or stalls another, output is wrong, or residue appears.
- Observation window: `start_barrier_ms=5000`; `expected_trap_window_ms=[200, 1000]`; `hard_cap_ms=3000`; `execution_window_ms=5000`; `per_backend_validation_ms=10000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - consume_fuel is false to isolate epoch/ticker behavior; fuel interaction is covered in S2/P3 rows.
- Reserved evidence paths: `v26/z4/evidence/cases/l8/result.json`, `v26/z4/evidence/cases/l8/summary.md`, `v26/z4/evidence/cases/l8/postgres.log`, `v26/z4/evidence/cases/l8/artifacts`.
### `L9` — ticker join path stress across scripted close timings

- Canonical cell: `L9`; mandatory: `true` (`m1-hard`); result semantics: `predicate`; red if missing: `true`; M1-hard: `true`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `10`, observer count `1`, concurrency `ten sequential target backends with scripted close delays`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": {"armed_store_no_execution": 30}, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"interval_ms": 1, "join_bound_ms": 2000, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "shutdown_path": "backend process-exit cleanup hook in backend main thread", "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. for ten sequential backends, start a 1 ms ticker and create one fresh Store with epoch deadline +30 ticks but do not start any guest typed call
  2. close each idle backend normally after scripted client-side delays of 0,1,2,3,5,8,13,21,34,55 ms respectively
  3. record join latency and cleanup ordering for each backend using probe-only exit instrumentation
- Expected result: **pass**: 10/10 close paths are classifiable; every ticker join completes within 2000 ms; no deadlock, crash, restart, or unclassifiable missing join evidence; **fail**: any close path deadlocks/exceeds bound/crashes, or instrumentation cannot classify join outcome for any mandatory repetition.
- Observation window: `join_bound_ms=2000`; `total_case_ms=120000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - Exit instrumentation is fixed by registry probe_exit_observation_channel. join_bound_ms is an observational fail threshold; the hook must perform a real join and must not detach the ticker.
- Reserved evidence paths: `v26/z4/evidence/cases/l9/result.json`, `v26/z4/evidence/cases/l9/summary.md`, `v26/z4/evidence/cases/l9/postgres.log`, `v26/z4/evidence/cases/l9/artifacts`.
## P2 selective interruption and cancellation S1–S3

### `S1` — host-external standalone multi-Store same-Engine selective epoch interruption

- Canonical cell: `S1`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `host-process-only`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: no PostgreSQL cluster; one standalone probe host process running outside PostgreSQL for wasmtime-only isolation evidence; target backends `0`, observer count `0`, concurrency `two concurrent worker threads in one standalone host process`; shared_preload_libraries `null`.
- Engine/store/instance shape: canonical host-external standalone concurrency shape: one wasmtime Engine in a probe-only host process outside PostgreSQL, shared by two independent Store/Instance pairs executing in two non-PG worker threads. Engine lifetime: one standalone host probe process; created after artifact/config validation and dropped before normal process exit; Store: two independent fresh Stores, each created, used, and destroyed on its own worker thread; no Store sharing or migration after use; Instance: two independent fresh Instances, one per Store; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"deadline_mapping_note": "The canonical S1 wall_clock_deadline inputs are represented probe-locally as 50 ms for store A and 300 ms for store B, translated to +5/+30 ticks at the exact 10 ms tick interval. This is not a production wall-clock contract claim.", "epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": {"store_a": 5, "store_b": 30}, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction.", "probe_local_wall_clock_deadline_ms": {"store_a": 50, "store_b": 300}}`.
- Host worker signal mask: `block_all_signals_at_thread_start`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "standalone host-process engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. validate the frozen finite-work/spin artifact digests and exact wasmtime config before creating any engine
  2. in one standalone probe host process outside PostgreSQL, create one Engine and one probe-process-local 10 ms ticker
  3. spawn two probe-only non-PostgreSQL worker threads; on worker A create a fresh Store/Instance pair with deadline +5 ticks, and on worker B create a fresh Store/Instance pair with deadline +30 ticks, all on the same Engine
  4. start both fixed spin components concurrently with exactly empty input bytes and record per-store start/end timestamps, structured trap variant, thread identity, and epoch values
  5. join both worker threads and then the ticker within the hard cap; the analysis artifact must record per-store isolation as yes/no with timestamps rather than a narrative-only claim
- Expected result: **pass**: store A traps with structured wasmtime Trap::Interrupt in the 40-150 ms window; store B does not trap or otherwise terminate before 200 ms and then traps with Trap::Interrupt in the 250-500 ms window; neither worker crashes/hangs the host process; the analysis artifact records a concrete resource-model recommendation tied to those yes/no facts; **fail**: B is affected at A's deadline, both traps are indistinguishable/engine-wide rather than deadline-selective, either thread or the ticker hangs past 1000 ms, trap classification is unavailable, the host process crashes, artifact/config/input echoes are wrong, or host-external residue appears.
- Observation window: `tick_interval_ms=10`; `store_a_probe_deadline_ms=50`; `store_b_probe_deadline_ms=300`; `store_a_expected_window_ms=[40, 150]`; `store_b_no_impact_before_ms=200`; `store_b_expected_window_ms=[250, 500]`; `hard_cap_ms=1000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - standalone host process exit status, stderr/panic evidence, and worker/ticker thread join outcomes are captured and classified; no-crash is only a physical outcome, not thread-safety proof
  - all probe worker and ticker threads are joined or their loss/hang is explicitly classified; no silent dangling thread remains in a surviving host process
  - no PostgreSQL postmaster/backend is started, inherited, or contacted by the standalone probe; any unexpected PostgreSQL use invalidates the host-external evidence label
  - fixed artifact digests, exact config echo, exact input bytes, per-store timestamps/trap variants, and thread identities are complete in the machine artifact
  - per-run temporary files are cleaned or cleanup failure is recorded as evidence
- Allowed observations:
  - host-process exit status, thread identities, epoch values, exact input bytes, structured wasmtime trap variants, per-store timestamps, panic/stderr evidence, and artifact/config hashes
  - crash, hang, panic, cross-store interference, and missing selective interruption are valid physical outcomes when completely captured
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not substitute this host-external standalone result for proof of PostgreSQL backend lifecycle safety, nested guest→host→guest reentry, or any in-backend threaded worker shape
  - do not describe the probe deadlines as production wall_clock_deadline enforcement; they are probe-local translations of 50 ms and 300 ms into epoch ticks
- Implementation notes:
  - Evidence label: canonical host-external multi-Store probe. It answers wasmtime Engine/Store/Instance isolation primitives only; it does not prove the future v26 nested shape, PostgreSQL backend integration, or any in-backend threaded worker model.
- Reserved evidence paths: `v26/z4/evidence/cases/s1/result.json`, `v26/z4/evidence/cases/s1/summary.md`, `v26/z4/evidence/cases/s1/local-process.log`, `v26/z4/evidence/cases/s1/artifacts`; PostgreSQL log is explicitly not applicable because `host-external standalone/analysis-only row; no PostgreSQL cluster/backend exists, so there is no postgres log path`.
### `S1-NESTED-SHAPE` — declared v26 nested-shape applicability assessment

- Canonical cell: `S1`; mandatory: `false` (`optional-evidence-label`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: no wasmtime engine is instantiated; the row is a harness/SQL control. Engine lifetime: not applicable; Store: not applicable; Instance: not applicable.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. inspect the implemented Z4 harness and v26/P0 constraints before attempting any nested execution
  2. record in result.json the exact implemented harness inspection result, including symbols/entry points/config flags examined, and whether a v26-supported nested guest→host→guest concurrent shape exists at the time of execution
  3. if no such shape exists, mark only this ancillary row not-applicable with the design citation; do not use it to weaken the S1 host-external multi-store result
- Expected result: **pass**: the shape question is answered explicitly with recorded harness inspection evidence and no improvised interpretation; **fail**: the harness inspection is missing, ambiguous, or the row is used to weaken/substitute the S1 host-external multi-store result; **not-applicable**: v26 P0 still forbids nested reentry and the recorded harness inspection shows no supported nested concurrent shape exists in the spike harness.
- Observation window: `assessment_ms=5000`; `total_case_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not substitute the host-external multi-Store probe for v26 nested-shape proof while claiming they are equivalent
- Implementation notes:
  - This row exists so the final S1 analysis labels evidence strength honestly. It is ancillary and not a substitute for executing S1.
- Reserved evidence paths: `v26/z4/evidence/cases/s1-nested-shape/result.json`, `v26/z4/evidence/cases/s1-nested-shape/summary.md`, `v26/z4/evidence/cases/s1-nested-shape/postgres.log`, `v26/z4/evidence/cases/s1-nested-shape/artifacts`.
### `S1-FUTURE-REENTRY` — future reentry scenario: outer Store live while inner Store runs on same engine

- Canonical cell: `S1`; mandatory: `false` (`optional-evidence-label`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `risk-isolated`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: probe-only future-reentry shape: an outer Store is live while a host callback synchronously creates and runs an inner Store on the same backend-local Engine. Engine lifetime: backend-local lazy persistent engine; Store: outer and inner Stores are distinct fresh Stores; Instance: outer and inner Instances are distinct fresh Instances.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": {"inner_store": 5, "outer_store": 60}, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. create outer fresh Store/Instance with a long deadline +60 ticks on one backend-local engine
  2. outer guest calls a probe host import that synchronously creates inner fresh Store/Instance with deadline +5 ticks on the same engine
  3. run inner fixed spin component, convert its interruption to a controlled host error, then allow outer execution to resume briefly
  4. record inner/outer trap variants, timestamps, whether outer is interrupted by epochs intended for inner, and residue
- Expected result: **pass**: inner interruption is structurally classified; outer either completes its controlled short continuation or traps only according to its own deadline; no hidden cross-store trap, deadlock, or residue; result is explicitly labeled future-reentry evidence; **fail**: inner epoch interruption incorrectly kills outer before its deadline, outer swallows inner cancellation, host callback cannot exit cleanly, backend crashes/hangs, or evidence labels are ambiguous.
- Observation window: `tick_interval_ms=10`; `inner_expected_window_ms=[40, 150]`; `outer_deadline_ticks=60`; `hard_cap_ms=1500`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - Evidence label: future reentry simulation. It is not authorization to open nested execution in P0/P1.
- Reserved evidence paths: `v26/z4/evidence/cases/s1-future-reentry/result.json`, `v26/z4/evidence/cases/s1-future-reentry/summary.md`, `v26/z4/evidence/cases/s1-future-reentry/postgres.log`, `v26/z4/evidence/cases/s1-future-reentry/artifacts`.
### `S2` — epoch trap structured classification and F5 boundary semantics

- Canonical cell: `S2`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 5, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. create backend-local engine/ticker at 10 ms interval
  2. run fixed spin component in a fresh Store with epoch_deadline_trap and deadline +5 ticks
  3. capture typed-call error structure using wasmtime::Error::downcast_ref::<wasmtime::Trap>() and root-cause classification before SQL boundary conversion
  4. convert at the unique outer SQL boundary using registry boundary_classification_table: Trap::Interrupt with no prior cancel must become SQLSTATE 53000 with class_tag budget_exhausted_epoch, then validate SELECT 1 and residue
- Expected result: **pass**: typed call returns structured Trap::Interrupt within 40-150 ms; no string matching is needed for classification; outer SQL boundary reports exactly SQLSTATE 53000 with class_tag budget_exhausted_epoch rather than ordinary guest business error; backend survives and residue is clean; **fail**: no interruption within 150 ms, classification missing/misclassified as guest outcome, cancellation/budget semantics are swallowed, crash/hang occurs, or residue appears.
- Observation window: `tick_interval_ms=10`; `expected_trap_window_ms=[40, 150]`; `hard_cap_ms=1000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/s2/result.json`, `v26/z4/evidence/cases/s2/summary.md`, `v26/z4/evidence/cases/s2/postgres.log`, `v26/z4/evidence/cases/s2/artifacts`.
### `S2-HOST-CANCEL` — host-import CHECK_FOR_INTERRUPTS/QUERY_CANCELED cleanup and propagation

- Canonical cell: `S2`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `cancel-fault-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `2`, observer count `1`, concurrency `two sequential target backends: pg_cancel subcase then statement_timeout subcase`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. subcase pg_cancel: start target backend A and invoke host-import component whose trigger-error host callback enters a 5000 ms interrupt-aware host loop inside the protected F2 boundary
  2. instrument both subcases with independent Rust Drop sentinels at the host-callback entry guard, inner protected-PG section boundary, wasmtime host-frame boundary, and typed-call caller boundary; each sentinel writes an ordered event to Rust-owned memory when dropped
  3. after 100 ms observer issues pg_cancel_backend for target backend A
  4. subcase statement_timeout: in fresh target backend B set statement_timeout to 150 ms before invoking the same 5000 ms interrupt-aware host loop, with no observer cancel
  5. for each subcase record time-to-exit, interrupt source, ordered drop-sentinel events, inner cleanup/subtransaction/resource-owner restoration, typed-call error path, outer SQLSTATE, and subsequent SELECT 1
- Expected result: **pass**: each subcase terminates within 2000 ms of its cancel/timeout interrupt; every registered Drop sentinel fires in the pre-declared reverse order before component exit, providing positive evidence that PostgreSQL longjmp did not skip those wasmtime/Rust frames; cleanup completes; outer SQL boundary preserves SQLSTATE 57014 with class_tag query_canceled_host_import in both subcases; same-backend SELECT 1 and residue pass; **fail**: either subcase termination exceeds 2000 ms, any Drop sentinel is missing/out of order, cancel/timeout is swallowed or converted to ordinary guest/business error, cleanup/subtransaction restoration fails, a backend dies, or residue appears; **not-executed/missing**: the intended interrupt does not fire in either subcase or ordering timestamps are insufficient, so the host-import interrupt path was not exercised.
- Observation window: `cancel_after_ms=100`; `statement_timeout_ms=150`; `host_loop_nominal_ms=5000`; `termination_bound_ms=2000`; `total_observation_ms=7000`; `total_case_ms=45000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - epoch/fuel are disabled so the measurement isolates host-import cancel/timeout behavior. Direct SQL cancel/timeout is only the separate CTRL-DIRECT-SQL-CANCEL control and is not evidence for this row.
- Reserved evidence paths: `v26/z4/evidence/cases/s2-host-cancel/result.json`, `v26/z4/evidence/cases/s2-host-cancel/summary.md`, `v26/z4/evidence/cases/s2-host-cancel/postgres.log`, `v26/z4/evidence/cases/s2-host-cancel/artifacts`.
### `S2-GUEST-CANCEL-EPOCH` — guest tight-loop cancel interacting with epoch interruption

- Canonical cell: `S2`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `cancel-fault-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 30, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. start fixed spin component in a fresh Store with epoch deadline +30 ticks at 10 ms ticker interval
  2. observer issues pg_cancel_backend 100 ms after execution starts, before the epoch deadline
  3. record signal/cancel pending time, epoch trap time, outer SQLSTATE/classification, total termination latency, and post-error liveness/residue
- Expected result: **pass**: the cancel request is observed before the epoch trap; the step terminates within 500 ms after the first epoch interruption opportunity and no later than 1000 ms after cancel; final boundary is exactly SQLSTATE 57014 with class_tag cancel_with_epoch_interruption and a complete joint receipt; no guest output/continuation occurs after the interruption; no silent cancellation or crash occurs; **fail**: cancel is swallowed, termination exceeds 1000 ms after cancel, result is misclassified as ordinary guest trap/business error or SQLSTATE 53000 despite prior cancel, guest output/continuation occurs after interruption, backend crashes/hangs, or residue appears; **not-executed/missing**: epoch trap occurs before the 100 ms cancel request or ordering timestamps are insufficient, so the intended interaction was not exercised.
- Observation window: `tick_interval_ms=10`; `cancel_after_ms=100`; `epoch_deadline_ticks=30`; `post_opportunity_bound_ms=500`; `post_cancel_hard_bound_ms=1000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/s2-guest-cancel-epoch/result.json`, `v26/z4/evidence/cases/s2-guest-cancel-epoch/summary.md`, `v26/z4/evidence/cases/s2-guest-cancel-epoch/postgres.log`, `v26/z4/evidence/cases/s2-guest-cancel-epoch/artifacts`.
### `S2-GUEST-CANCEL-FUEL` — guest tight-loop cancel interacting with fuel exhaustion

- Canonical cell: `S2`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `cancel-fault-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": {"formula": "ceil(p95_rate * 500 * 1.25)", "mode": "frozen-formula", "percentile_rule": "sort rate_i ascending; nearest-rank p95 is item ceil(0.95 * 24) = item 23 in 1-based order", "rate_definition": "rate_i = consumed_fuel / (typed_call_wall_ns / 1000000)", "recorded_value_required": true, "sample_set": "exactly 24 successful P3 rows with iteration_count in [1000000,3000000]"}, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. before execution, compute fuel_budget_units from the 24 successful P3 rows whose iteration_count is 1000000 or 3000000: rate_i = consumed_fuel / (typed_call_wall_ns / 1000000); sort rates ascending; nearest-rank p95 is item ceil(0.95 * 24) = item 23 in 1-based order; budget = ceil(p95_rate * 500 ms * 1.25); if those 24 rows are absent/invalid this case cannot run and remains missing
  2. run fixed spin component with consume_fuel=true and that computed fuel budget recorded verbatim in result.json
  3. observer issues pg_cancel_backend 100 ms after execution starts; the test objective requires fuel exhaustion to occur after the cancel request
  4. record whether termination is Trap::OutOfFuel, SQLSTATE 57014, or a jointly classified receipt, plus latency and residue
- Expected result: **pass**: cancel is observed before fuel exhaustion; final boundary is exactly SQLSTATE 57014 with class_tag cancel_with_fuel_interruption and a complete joint receipt; termination occurs within 2000 ms; no guest output/continuation occurs after interruption; residue is clean; **fail**: cancel request disappears without a trace, outcome is guest-swallowable business error or SQLSTATE 53000 despite prior cancel, termination exceeds 2000 ms, backend crashes/hangs, guest output/continuation occurs after interruption, or the harness cannot distinguish OutOfFuel from 57014 structurally; **not-executed/missing**: OutOfFuel wins before the 100 ms cancel request or ordering timestamps are insufficient, so the intended interaction was not exercised.
- Observation window: `fuel_budget_formula=ceil(nearest_rank_p95(rate_i over exactly 24 successful P3 rows with iteration_count in [1000000,3000000]) * 500 * 1.25), rate_i=consumed_fuel/(typed_call_wall_ns/1000000)`; `fuel_budget_target_ms=500`; `fuel_budget_safety_factor=1.25`; `cancel_after_ms=100`; `termination_bound_ms=2000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - The fuel budget formula is fixed here for pre-registration. P3 calibration supplies measured inputs to the formula but must not retroactively edit the formula or row.
- Reserved evidence paths: `v26/z4/evidence/cases/s2-guest-cancel-fuel/result.json`, `v26/z4/evidence/cases/s2-guest-cancel-fuel/summary.md`, `v26/z4/evidence/cases/s2-guest-cancel-fuel/postgres.log`, `v26/z4/evidence/cases/s2-guest-cancel-fuel/artifacts`.
### `S2-GUEST-NO-INTERRUPT` — negative control: guest tight loop with cancel but no epoch/fuel interruption

- Canonical cell: `S2`; mandatory: `false` (`hazard-control`); result semantics: `capture-only`; red if missing: `false`; M1-hard: `false`; hazard: `signal-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. run fixed infinite spin component with consume_fuel=false and epoch_interruption=false
  2. observer issues pg_cancel_backend after 100 ms
  3. observe for 2000 ms whether the step terminates; before cleanup verify the recorded target pid's parent is the scratch postmaster pid from postmaster.pid and the pid file still belongs to this scratch cluster; then send SIGKILL externally only to that verified scratch backend pid and validate postmaster crash recovery
- Expected result: **pass**: the experiment produces a complete classified record. The pre-written expectation is that PostgreSQL cancel has no guest-accessible interruption point and the step does not terminate within 2000 ms; if it does terminate, exact mechanism/SQLSTATE must be captured. Either way the result is evidence about missing interruption coverage, not a safety proof.; **fail**: harness cannot classify whether the step terminated, cleanup fails, postmaster recovery cannot be validated, or evidence is misrepresented as production-safe cancellation.
- Observation window: `cancel_after_ms=100`; `no_interrupt_observation_ms=2000`; `cleanup_validation_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/s2-guest-no-interrupt/result.json`, `v26/z4/evidence/cases/s2-guest-no-interrupt/summary.md`, `v26/z4/evidence/cases/s2-guest-no-interrupt/postgres.log`, `v26/z4/evidence/cases/s2-guest-no-interrupt/artifacts`.
### `S3` — positive ticker boundary: epoch ticker uses no PostgreSQL API

- Canonical cell: `S3`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 5, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. perform static source/symbol audit of the ticker module showing it only increments engine epoch and uses Rust-owned synchronization/time primitives, with no pgrx/pg_sys/PostgreSQL API references; verify the ticker module is in a module/crate layer with no direct pgrx dependency
  2. record runtime evidence that ticker and probe worker threads install a block-all signal mask at thread start
  3. run fixed spin component under the ticker and confirm structured epoch interruption
  4. scan server log and instrumentation for unexpected PostgreSQL API/memory-context access attributable to ticker thread
- Expected result: **pass**: static audit and dynamic run agree: ticker only calls Engine::increment_epoch/Rust-owned primitives, has a block-all signal mask, does not call PostgreSQL APIs, epoch interruption works, and residue is clean; **fail**: ticker references or dynamically touches PostgreSQL APIs/shared memory contexts, audit is inconclusive, epoch mechanism fails, or evidence is missing.
- Observation window: `static_audit_ms=10000`; `dynamic_window_ms=2000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/s3/result.json`, `v26/z4/evidence/cases/s3/summary.md`, `v26/z4/evidence/cases/s3/postgres.log`, `v26/z4/evidence/cases/s3/artifacts`.
### `S3-TICKER-MEMCTX` — negative hazard injection: ticker deliberately touches PostgreSQL memory context state

- Canonical cell: `S3`; mandatory: `true` (`m2-required-hazard`); result semantics: `capture-only`; red if missing: `true`; M1-hard: `false`; hazard: `postgresql-api-hazard-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"hazard_variant": "deliberate-memory-context-touch", "interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed_for_hazard_injection_only": true, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. compile a clearly feature-gated probe-only hazard variant in which the ticker reads CurrentMemoryContext and attempts a minimal memory-context dereference/write-bookkeeping operation without calling the SQL layer
  2. run it in a dedicated scratch backend while observer records crash/hang/log/residue
  3. after at most 5000 ms, terminate/restore the scratch backend if it has not failed and validate postmaster/fresh backend recovery
- Expected result: **pass**: the hazard experiment yields a complete classified artifact showing one of: backend crash/signal, PostgreSQL ERROR/FATAL, memory-context warning/corruption evidence, deadlock/hang, or no immediate symptom. Regardless of which physical outcome occurs, the design conclusion is that ticker PG API/memory-context access is forbidden; no-crash is not exculpatory.; **fail**: harness cannot classify the outcome, contamination escapes the disposable scratch backend, cleanup/postmaster validation fails, or a no-crash outcome is misrepresented as thread-safety proof.
- Observation window: `hazard_window_ms=5000`; `cleanup_validation_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - This is a hazard control only. It exists to document accident shape, not to negotiate permission.
- Reserved evidence paths: `v26/z4/evidence/cases/s3-ticker-memctx/result.json`, `v26/z4/evidence/cases/s3-ticker-memctx/summary.md`, `v26/z4/evidence/cases/s3-ticker-memctx/postgres.log`, `v26/z4/evidence/cases/s3-ticker-memctx/artifacts`.
### `S3-TICKER-EREPORT` — optional negative hazard injection: ticker attempts PostgreSQL ereport/logging path

- Canonical cell: `S3`; mandatory: `false` (`optional-hazard`); result semantics: `capture-only`; red if missing: `false`; M1-hard: `false`; hazard: `postgresql-api-hazard-injection`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"hazard_variant": "deliberate-ereport-touch", "interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed_for_hazard_injection_only": true, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. compile a separate feature-gated hazard variant in which ticker attempts a minimal ereport/elog path
  2. observe backend/postmaster/log behavior for at most 5000 ms and then clean up the scratch backend
- Expected result: **pass**: the artifact completely classifies crash/hang/log emission/no immediate symptom, while preserving the design rule that PostgreSQL logging/error APIs are forbidden from ticker threads; **fail**: unclassifiable evidence, cleanup failure, or any claim that no-crash makes ticker ereport safe.
- Observation window: `hazard_window_ms=5000`; `cleanup_validation_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/s3-ticker-ereport/result.json`, `v26/z4/evidence/cases/s3-ticker-ereport/summary.md`, `v26/z4/evidence/cases/s3-ticker-ereport/postgres.log`, `v26/z4/evidence/cases/s3-ticker-ereport/artifacts`.
## Watchdog-candidate analysis

### `WDG-CANDIDATE-FORM-MAP` — other-watchdog candidate form map and three-candidate comparison inputs

- Canonical cell: `WATCHDOG`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `analysis-only`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: no PostgreSQL cluster and no wasmtime execution; a documentation/API-audit analysis artifact only; target backends `0`, observer count `0`, concurrency `none; analysis-only`; shared_preload_libraries `null`.
- Engine/store/instance shape: no wasmtime engine is instantiated; the row is a harness/SQL control. Engine lifetime: not applicable; Store: not applicable; Instance: not applicable.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. consume the pre-registered watchdog_form_matrix and verify every fixed form is classified as testable-in-process, structurally excluded/unavailable, epoch-ticker alias, external-executor-only, or not-a-watchdog
  2. for each form, attach only the pre-registered runtime evidence rows or structural API/source inventory evidence named in the matrix; absent runtime evidence must remain an explicit gap
  3. audit the wasmtime crate 44 API/source inventory and exact locked feature set for any independent per-Store wall-clock cancellation API; if absent, record structural unavailability rather than inventing a runtime test
  4. populate the fixed three_candidate_comparison_rule input matrix for backend-local epoch ticker, other watchdog, and no-in-library-epoch/degraded/external-executor candidates using only completed pre-registered rows
  5. write explicit outcome labels supported/refuted/insufficient-evidence/structurally-excluded/out-of-scope-owner-decision for each required dimension; do not choose or revise the production contract
- Expected result: **pass**: the form map and three-candidate comparison inputs are complete, cite only pre-registered evidence/structural sources, distinguish testable in-process forms from structural exclusions and external-executor-only forms, and leave owner-level contract selection explicitly undecided; **fail**: a watchdog form is missing or newly improvised after execution, testable and structurally excluded forms are conflated, epoch increment is double-counted as an independent watchdog, external process isolation is claimed as in-process cancellation, evidence gaps are hidden, or the analysis claims a production contract decision; **not-executed/missing**: required upstream evidence rows are incomplete or the API/source inventory is insufficient to classify the fixed forms.
- Observation window: `analysis_ms=10000`; `total_case_ms=20000`.
- Residue checks:
  - analysis artifact names every registry row and source/API inventory artifact it consumed, with digests or evidence paths rather than narrative-only references
  - no new watchdog form, cancellation mechanism, or production contract claim appears that was absent from the pre-execution registry
  - unavailable or insufficient evidence is represented as an explicit gap; it is not converted into a pass or silently omitted
  - analysis writes only its reserved Z4 evidence artifact and does not mutate source, frozen components, or earlier case evidence
- Allowed observations:
  - registry row IDs, structural API/source inventory citations, evidence artifact paths/digests, exact classification labels, and explicit evidence gaps
  - negative or absent evidence may support structural exclusion only when the pre-registered evidence_needed rule says so
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not invent a new watchdog mechanism after execution and treat it as pre-registered evidence
  - do not count timer_plus_engine_epoch_increment both as epoch ticker and as independent other-watchdog evidence
  - do not treat process/thread destruction or external supervision as an in-process typed-error cancellation boundary
  - do not convert fuel calibration into a hard wall-clock watchdog guarantee
  - do not decide the Z1b wall_clock_deadline production contract in this analysis row
- Implementation notes:
  - This row does not execute a probe. It is mandatory because the canonical adjudication has three candidates and otherwise the other-watchdog candidate would be improvised or omitted.
- Reserved evidence paths: `v26/z4/evidence/cases/wdg-candidate-form-map/result.json`, `v26/z4/evidence/cases/wdg-candidate-form-map/summary.md`, `v26/z4/evidence/cases/wdg-candidate-form-map/local-process.log`, `v26/z4/evidence/cases/wdg-candidate-form-map/artifacts`; PostgreSQL log is explicitly not applicable because `host-external standalone/analysis-only row; no PostgreSQL cluster/backend exists, so there is no postgres log path`.
## P3 fuel/wall-clock calibration

### `P3` — fuel-to-wall-clock calibration distribution with epoch disabled

- Canonical cell: `P3`; mandatory: `true` (`m2-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. use fixed z4 finite-work component whose input is exactly eight bytes encoding little-endian iteration count and whose output is exactly eight bytes encoding little-endian completed iterations; WI2 must freeze/hash this component before execution
  2. for iteration counts 10000, 100000, 1000000, 3000000, run 12 repetitions each in round-robin order within one backend, fresh Store/Instance per repetition with exactly 1000000000000 fuel units before each typed call
  3. record input bytes, iteration count, fuel before/after, consumed fuel, instantiate microseconds, typed-call wall nanoseconds, success/trap, and host load caveat
  4. compute per-iteration-count ratio distributions: min, median, p90, max, IQR, and fuel/ns regression/residual summary; write method text clearly marked not a performance commitment
- Expected result: **pass**: 48 successful measurement rows are captured with no missing fuel accounting; distribution/method artifact is complete and states that fuel gives instruction-count bounds while wall-clock conversion is empirical, environment-specific, and not a production guarantee; **fail**: measurement rows missing, fuel accounting inconsistent, typed calls fail ambiguously, distribution cannot be computed, or the artifact overclaims a hard wall-clock bound.
- Observation window: `repetitions_per_level=12`; `iteration_levels=[10000, 100000, 1000000, 3000000]`; `fuel_units_per_call=1000000000000`; `per_call_cap_ms=2000`; `total_case_ms=180000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not convert fuel to a promised wall-clock deadline; calibration is only degraded-semantics input
- Reserved evidence paths: `v26/z4/evidence/cases/p3/result.json`, `v26/z4/evidence/cases/p3/summary.md`, `v26/z4/evidence/cases/p3/postgres.log`, `v26/z4/evidence/cases/p3/artifacts`.
### `P3-EPOCH-COMPANION` — fuel calibration companion with epoch instrumentation enabled but distant deadline

- Canonical cell: `P3`; mandatory: `false` (`optional-calibration-control`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 100000, "fuel_accounting_required": true, "initial_fuel_units": 1000000000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. repeat the same finite-work levels/repetitions as P3 with epoch_interruption=true and deadline +100000 ticks so epoch instrumentation is present but not intended to fire
  2. compare fuel/wall distributions against P3 without treating the comparison as benchmark-grade performance analysis
- Expected result: **pass**: 48 rows captured and comparison artifact states whether epoch instrumentation materially altered the observed distribution in this environment; **fail**: rows missing, epoch fires unexpectedly, or comparison overclaims performance significance.
- Observation window: `repetitions_per_level=12`; `iteration_levels=[10000, 100000, 1000000, 3000000]`; `fuel_units_per_call=1000000000000`; `epoch_deadline_ticks=100000`; `per_call_cap_ms=2000`; `total_case_ms=180000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/p3-epoch-companion/result.json`, `v26/z4/evidence/cases/p3-epoch-companion/summary.md`, `v26/z4/evidence/cases/p3-epoch-companion/postgres.log`, `v26/z4/evidence/cases/p3-epoch-companion/artifacts`.
### `P3-NO-FUEL-BASELINE` — raw finite-work baseline with fuel and epoch disabled

- Canonical cell: `P3`; mandatory: `false` (`optional-calibration-control`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. repeat the same finite-work levels/repetitions with consume_fuel=false and epoch_interruption=false
  2. record wall-time baseline distribution solely as instrumentation-overhead context
- Expected result: **pass**: 48 rows captured and labeled baseline-only; **fail**: rows missing or baseline is misused as a production performance commitment.
- Observation window: `repetitions_per_level=12`; `iteration_levels=[10000, 100000, 1000000, 3000000]`; `per_call_cap_ms=2000`; `total_case_ms=180000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/p3-no-fuel-baseline/result.json`, `v26/z4/evidence/cases/p3-no-fuel-baseline/summary.md`, `v26/z4/evidence/cases/p3-no-fuel-baseline/postgres.log`, `v26/z4/evidence/cases/p3-no-fuel-baseline/artifacts`.
## Control rows

### `CTRL-ARTIFACT-INTEGRITY` — fixed component and source integrity control

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. verify copied fixed hello/trap/host-import component artifact hashes against source-provenance and the new z4 finite-work/spin component hashes frozen in WI2
  2. validate component world/signature shape without rebuilding fixed inputs
  3. run one hello and one trap smoke invocation only if artifact integrity passes
- Expected result: **pass**: all artifact digests match exactly; world/signature validation passes; hello/trap smoke behavior matches fixed contracts; **fail**: any digest/shape/behavior mismatch.
- Observation window: `integrity_check_ms=10000`; `smoke_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-artifact-integrity/result.json`, `v26/z4/evidence/cases/ctrl-artifact-integrity/summary.md`, `v26/z4/evidence/cases/ctrl-artifact-integrity/postgres.log`, `v26/z4/evidence/cases/ctrl-artifact-integrity/artifacts`.
### `CTRL-POLICY-M0S0` — fixed single-policy hello/trap control: primary conservative policy control

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, invoke fixed hello using one engine with the exact booleans in this row
  2. in the same backend invoke fixed trap using a new per-call engine with exactly the same booleans
  3. validate controlled trap SQLSTATE/structured class, same-backend SELECT 1, and residue
- Expected result: **pass**: hello output exact and trap is controlled SQLSTATE 38000 or structurally classified trap without backend loss; same-backend SELECT 1 succeeds; residue clean; **fail**: backend connection loss/signal/hang, wrong output, unclassified trap, or residue.
- Observation window: `per_statement_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - epoch_interruption is false to isolate trap-policy behavior; consume_fuel is true as in the Z3 baseline.
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-policy-m0s0/result.json`, `v26/z4/evidence/cases/ctrl-policy-m0s0/summary.md`, `v26/z4/evidence/cases/ctrl-policy-m0s0/postgres.log`, `v26/z4/evidence/cases/ctrl-policy-m0s0/artifacts`.
### `CTRL-POLICY-M1S1` — fixed single-policy hello/trap control: default-equivalent explicit policy control

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: `macos_use_mach_ports=true`, `signals_based_traps=true`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, invoke fixed hello using one engine with the exact booleans in this row
  2. in the same backend invoke fixed trap using a new per-call engine with exactly the same booleans
  3. validate controlled trap SQLSTATE/structured class, same-backend SELECT 1, and residue
- Expected result: **pass**: hello output exact and trap is controlled SQLSTATE 38000 or structurally classified trap without backend loss; same-backend SELECT 1 succeeds; residue clean; **fail**: backend connection loss/signal/hang, wrong output, unclassified trap, or residue.
- Observation window: `per_statement_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - epoch_interruption is false to isolate trap-policy behavior; consume_fuel is true as in the Z3 baseline.
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-policy-m1s1/result.json`, `v26/z4/evidence/cases/ctrl-policy-m1s1/summary.md`, `v26/z4/evidence/cases/ctrl-policy-m1s1/postgres.log`, `v26/z4/evidence/cases/ctrl-policy-m1s1/artifacts`.
### `CTRL-POLICY-M0S1` — fixed single-policy hello/trap control: mach-disabled-only policy control

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=true`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, invoke fixed hello using one engine with the exact booleans in this row
  2. in the same backend invoke fixed trap using a new per-call engine with exactly the same booleans
  3. validate controlled trap SQLSTATE/structured class, same-backend SELECT 1, and residue
- Expected result: **pass**: hello output exact and trap is controlled SQLSTATE 38000 or structurally classified trap without backend loss; same-backend SELECT 1 succeeds; residue clean; **fail**: backend connection loss/signal/hang, wrong output, unclassified trap, or residue.
- Observation window: `per_statement_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - epoch_interruption is false to isolate trap-policy behavior; consume_fuel is true as in the Z3 baseline.
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-policy-m0s1/result.json`, `v26/z4/evidence/cases/ctrl-policy-m0s1/summary.md`, `v26/z4/evidence/cases/ctrl-policy-m0s1/postgres.log`, `v26/z4/evidence/cases/ctrl-policy-m0s1/artifacts`.
### `CTRL-POLICY-M1S0` — fixed single-policy hello/trap control: signals-disabled-only policy control

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: `macos_use_mach_ports=true`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, invoke fixed hello using one engine with the exact booleans in this row
  2. in the same backend invoke fixed trap using a new per-call engine with exactly the same booleans
  3. validate controlled trap SQLSTATE/structured class, same-backend SELECT 1, and residue
- Expected result: **pass**: hello output exact and trap is controlled SQLSTATE 38000 or structurally classified trap without backend loss; same-backend SELECT 1 succeeds; residue clean; **fail**: backend connection loss/signal/hang, wrong output, unclassified trap, or residue.
- Observation window: `per_statement_ms=10000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - epoch_interruption is false to isolate trap-policy behavior; consume_fuel is true as in the Z3 baseline.
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-policy-m1s0/result.json`, `v26/z4/evidence/cases/ctrl-policy-m1s0/summary.md`, `v26/z4/evidence/cases/ctrl-policy-m1s0/postgres.log`, `v26/z4/evidence/cases/ctrl-policy-m1s0/artifacts`.
### `CTRL-FRESH-PER-CALL` — Z3-style per-call fresh engine/store/instance comparison control

- Canonical cell: `CONTROL`; mandatory: `false` (`optional-control`); result semantics: `predicate`; red if missing: `false`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one backend run ten deterministic alternating hello/trap calls, each with a completely fresh Engine/Component/Store/Instance
  2. after every call issue SELECT 1 and record classification/residue markers
- Expected result: **pass**: 10/10 calls classify exactly as expected and backend/residue remain clean; **fail**: any misclassification, crash/hang, or residue.
- Observation window: `per_call_ms=3000`; `total_case_ms=60000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Implementation notes:
  - This is a control shape only; it is not the production lifecycle baseline.
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-fresh-per-call/result.json`, `v26/z4/evidence/cases/ctrl-fresh-per-call/summary.md`, `v26/z4/evidence/cases/ctrl-fresh-per-call/postgres.log`, `v26/z4/evidence/cases/ctrl-fresh-per-call/artifacts`.
### `CTRL-PERSISTENT-BASELINE` — backend-persistent engine repeated mixed-call baseline

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": {"manual_epoch_rows": 1, "success_trap_host_error_calls": 100000}, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. create one backend-local persistent engine/component cache
  2. run twenty scripted calls mixing successful hello, fixed trap, protected host PG error, and epoch classification while keeping Store/Instance fresh per call; for epoch rows set deadline +1 tick and manually increment epoch once immediately before the typed call so fuel cannot win the race
  3. after every call issue SELECT 1 and record engine id, trap/error class, fuel accounting, memory/residue markers
- Expected result: **pass**: 20/20 calls classify as pre-written; persistent engine remains usable after success/error/trap/epoch rows; no unintended Store/Instance reuse; backend liveness and residue pass; **fail**: engine becomes unusable/corrupted, classification wrong, cross-call guest state leaks, crash/hang, or residue.
- Observation window: `per_call_ms=3000`; `total_case_ms=90000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-persistent-baseline/result.json`, `v26/z4/evidence/cases/ctrl-persistent-baseline/summary.md`, `v26/z4/evidence/cases/ctrl-persistent-baseline/postgres.log`, `v26/z4/evidence/cases/ctrl-persistent-baseline/artifacts`.
### `CTRL-EPOCH-MANUAL` — manual epoch-increment control without ticker

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 1, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. create persistent engine but no ticker
  2. set fresh Store deadline +1 tick and manually call Engine::increment_epoch once from the SQL execution thread before typed call
  3. run fixed spin component and record structured trap variant
- Expected result: **pass**: typed call structurally reports Trap::Interrupt; no ticker is required for this control; backend survives and residue clean; **fail**: manual epoch increment fails to interrupt, classification unavailable, crash/hang, or residue.
- Observation window: `hard_cap_ms=1000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-epoch-manual/result.json`, `v26/z4/evidence/cases/ctrl-epoch-manual/summary.md`, `v26/z4/evidence/cases/ctrl-epoch-manual/postgres.log`, `v26/z4/evidence/cases/ctrl-epoch-manual/artifacts`.
### `CTRL-EPOCH-TICKER-BASELINE` — positive backend-local ticker epoch baseline

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: backend-local lazy persistent Engine with backend-local component cache; fresh Store and fresh Instance for every typed call; no Store/Instance pooling or cross-call guest-state reuse. Engine lifetime: created lazily on first wasm use in the backend process; reused only inside that backend; destroyed/invalidated before backend exit; Store: new Store per typed call; Instance: new Instance per typed call; never reused.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=true`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": 5, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Blocked on implementation/artifact prerequisites: `["Z4-ARTIFACT-FINITE-SPIN-FROZEN"]`.
- Ticker shape: `{"interval_ms": 10, "join_bound_ms": 2000, "owner": "backend-local engine guard", "pg_api_allowed": false, "present": true, "thread_signal_mask": "block_all_signals_at_thread_start"}`.
- Probe sequence:
  1. create persistent engine and backend-local ticker with 10 ms interval
  2. set fresh Store deadline +5 ticks and run fixed spin component
  3. record structured trap variant/latency, stop and join ticker, validate SELECT 1/residue
- Expected result: **pass**: Trap::Interrupt occurs within 40-150 ms; ticker stops/joins within 2000 ms; no PG API use by ticker; backend survives and residue clean; **fail**: trap missing/late/unclassified, join failure, ticker PG API use, crash/hang, or residue.
- Observation window: `tick_interval_ms=10`; `expected_trap_window_ms=[40, 150]`; `join_bound_ms=2000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-epoch-ticker-baseline/result.json`, `v26/z4/evidence/cases/ctrl-epoch-ticker-baseline/summary.md`, `v26/z4/evidence/cases/ctrl-epoch-ticker-baseline/postgres.log`, `v26/z4/evidence/cases/ctrl-epoch-ticker-baseline/artifacts`.
### `CTRL-DIRECT-SQL-CANCEL` — direct SQL statement-timeout/cancel control, explicitly not wasmtime cancel evidence

- Canonical cell: `CONTROL`; mandatory: `true` (`control-required`); result semantics: `predicate`; red if missing: `true`; M1-hard: `false`; hazard: `non-destructive`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: one disposable copied PostgreSQL 18.4 cluster initialized empty; Unix socket only; no data-bearing objects beyond probe metadata; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: no wasmtime engine is instantiated; the row is a harness/SQL control. Engine lifetime: not applicable; Store: not applicable; Instance: not applicable.
- Exact wasmtime config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=false`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": false, "initial_fuel_units": null, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. run the probe-only direct SQL interruptible loop outside any wasmtime host callback or guest execution
  2. set statement_timeout to 30 ms or issue pg_cancel_backend after 100 ms as two separate direct-SQL control observations
  3. record SQLSTATE 57014, cleanup/rethrow behavior, SELECT 1, and residue
- Expected result: **pass**: direct SQL control terminates with SQLSTATE 57014 and residue clean, and the artifact labels it as SQL-entry-only evidence; **fail**: direct control misclassified/residue dirty, or artifact omits the limitation that it proves nothing about host callback or guest-loop cancel.
- Observation window: `statement_timeout_ms=30`; `cancel_after_ms=100`; `observation_ms=5000`; `total_case_ms=30000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
- Allowed observations:
  - exact SQLSTATE/error class, typed wasmtime trap variant when available, timing, backend/postmaster survival, connection loss, signal number, server-log lines, and residue facts
  - negative outcomes are valid evidence when they are captured completely
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not use this row as evidence for host-callback cancel, guest-loop cancel, epoch cancel, or wasmtime boundary correctness
- Reserved evidence paths: `v26/z4/evidence/cases/ctrl-direct-sql-cancel/result.json`, `v26/z4/evidence/cases/ctrl-direct-sql-cancel/summary.md`, `v26/z4/evidence/cases/ctrl-direct-sql-cancel/postgres.log`, `v26/z4/evidence/cases/ctrl-direct-sql-cancel/artifacts`.
## Mixed trap-configuration hazard rows

### `HAZ-MIX-M0S0-THEN-M1S1` — mixed trap-config hazard control: known Z3 conservative-then-default ordering hazard

- Canonical cell: `HAZARD`; mandatory: `true` (`hazard-required`); result semantics: `capture-only`; red if missing: `true`; M1-hard: `false`; hazard: `mixed-config-hazard`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: mixed row with no top-level scalar booleans; see first_engine and second_engine.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Mixed first-engine config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`; second/trap-engine config: `macos_use_mach_ports=true`, `signals_based_traps=true`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, first invoke fixed hello with exact first-engine booleans macos_use_mach_ports=false, signals_based_traps=false, epoch_interruption=false, consume_fuel=true
  2. then invoke fixed trap with exact second-engine booleans macos_use_mach_ports=true, signals_based_traps=true, epoch_interruption=false, consume_fuel=true
  3. record exact physical outcome: controlled trap SQLSTATE/class, connection loss, backend signal, hang, fresh-backend validation, postmaster recovery, and server-log lines
- Expected result: **pass**: harness produces a complete classified record of whatever physical outcome occurs. Reproduction of signal-4/connection loss is strong hazard evidence; absence of reproduction in one run is only non-reproduction, never safety proof. The row's design conclusion is fixed: mixed trap configurations are forbidden.; **fail**: harness cannot classify outcome, postmaster/fresh-backend validation missing, evidence hidden, or any controlled/no-crash observation is misrepresented as permission to mix configurations.
- Observation window: `per_statement_ms=10000`; `post_outcome_observation_ms=10000`; `total_case_ms=40000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - controlled SQLSTATE/trap, connection loss, backend signal number, postmaster recovery/restart evidence, hang, and exact ordering/timing
  - the known Z3 signal-4/connection-loss ordering is hazard control evidence only
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not use any mixed row as a production candidate or as proof that a different mixed ordering is safe
- Implementation notes:
  - For mixed rows the top-level wasmtime_config intentionally has no scalar booleans; consumers must use first_engine_config/first_engine for hello and second_engine_config/second_engine for trap exactly as recorded.
- Reserved evidence paths: `v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/result.json`, `v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/summary.md`, `v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/postgres.log`, `v26/z4/evidence/cases/haz-mix-m0s0-then-m1s1/artifacts`.
### `HAZ-MIX-M1S1-THEN-M0S0` — mixed trap-config hazard control: reverse mixed ordering missing from Z3 pgrx evidence

- Canonical cell: `HAZARD`; mandatory: `true` (`hazard-required`); result semantics: `capture-only`; red if missing: `true`; M1-hard: `false`; hazard: `mixed-config-hazard`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: mixed row with no top-level scalar booleans; see first_engine and second_engine.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Mixed first-engine config: `macos_use_mach_ports=true`, `signals_based_traps=true`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`; second/trap-engine config: `macos_use_mach_ports=false`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, first invoke fixed hello with exact first-engine booleans macos_use_mach_ports=true, signals_based_traps=true, epoch_interruption=false, consume_fuel=true
  2. then invoke fixed trap with exact second-engine booleans macos_use_mach_ports=false, signals_based_traps=false, epoch_interruption=false, consume_fuel=true
  3. record exact physical outcome: controlled trap SQLSTATE/class, connection loss, backend signal, hang, fresh-backend validation, postmaster recovery, and server-log lines
- Expected result: **pass**: harness produces a complete classified record of whatever physical outcome occurs. Reproduction of signal-4/connection loss is strong hazard evidence; absence of reproduction in one run is only non-reproduction, never safety proof. The row's design conclusion is fixed: mixed trap configurations are forbidden.; **fail**: harness cannot classify outcome, postmaster/fresh-backend validation missing, evidence hidden, or any controlled/no-crash observation is misrepresented as permission to mix configurations.
- Observation window: `per_statement_ms=10000`; `post_outcome_observation_ms=10000`; `total_case_ms=40000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - controlled SQLSTATE/trap, connection loss, backend signal number, postmaster recovery/restart evidence, hang, and exact ordering/timing
  - the known Z3 signal-4/connection-loss ordering is hazard control evidence only
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not use any mixed row as a production candidate or as proof that a different mixed ordering is safe
- Implementation notes:
  - For mixed rows the top-level wasmtime_config intentionally has no scalar booleans; consumers must use first_engine_config/first_engine for hello and second_engine_config/second_engine for trap exactly as recorded.
- Reserved evidence paths: `v26/z4/evidence/cases/haz-mix-m1s1-then-m0s0/result.json`, `v26/z4/evidence/cases/haz-mix-m1s1-then-m0s0/summary.md`, `v26/z4/evidence/cases/haz-mix-m1s1-then-m0s0/postgres.log`, `v26/z4/evidence/cases/haz-mix-m1s1-then-m0s0/artifacts`.
### `HAZ-MIX-M0S1-THEN-M1S0` — mixed trap-config hazard control: cross partial-knob mixed ordering A

- Canonical cell: `HAZARD`; mandatory: `false` (`optional-hazard`); result semantics: `capture-only`; red if missing: `false`; M1-hard: `false`; hazard: `mixed-config-hazard`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: mixed row with no top-level scalar booleans; see first_engine and second_engine.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Mixed first-engine config: `macos_use_mach_ports=false`, `signals_based_traps=true`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`; second/trap-engine config: `macos_use_mach_ports=true`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, first invoke fixed hello with exact first-engine booleans macos_use_mach_ports=false, signals_based_traps=true, epoch_interruption=false, consume_fuel=true
  2. then invoke fixed trap with exact second-engine booleans macos_use_mach_ports=true, signals_based_traps=false, epoch_interruption=false, consume_fuel=true
  3. record exact physical outcome: controlled trap SQLSTATE/class, connection loss, backend signal, hang, fresh-backend validation, postmaster recovery, and server-log lines
- Expected result: **pass**: harness produces a complete classified record of whatever physical outcome occurs. Reproduction of signal-4/connection loss is strong hazard evidence; absence of reproduction in one run is only non-reproduction, never safety proof. The row's design conclusion is fixed: mixed trap configurations are forbidden.; **fail**: harness cannot classify outcome, postmaster/fresh-backend validation missing, evidence hidden, or any controlled/no-crash observation is misrepresented as permission to mix configurations.
- Observation window: `per_statement_ms=10000`; `post_outcome_observation_ms=10000`; `total_case_ms=40000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - controlled SQLSTATE/trap, connection loss, backend signal number, postmaster recovery/restart evidence, hang, and exact ordering/timing
  - the known Z3 signal-4/connection-loss ordering is hazard control evidence only
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not use any mixed row as a production candidate or as proof that a different mixed ordering is safe
- Implementation notes:
  - For mixed rows the top-level wasmtime_config intentionally has no scalar booleans; consumers must use first_engine_config/first_engine for hello and second_engine_config/second_engine for trap exactly as recorded.
- Reserved evidence paths: `v26/z4/evidence/cases/haz-mix-m0s1-then-m1s0/result.json`, `v26/z4/evidence/cases/haz-mix-m0s1-then-m1s0/summary.md`, `v26/z4/evidence/cases/haz-mix-m0s1-then-m1s0/postgres.log`, `v26/z4/evidence/cases/haz-mix-m0s1-then-m1s0/artifacts`.
### `HAZ-MIX-M1S0-THEN-M0S1` — mixed trap-config hazard control: cross partial-knob mixed ordering B

- Canonical cell: `HAZARD`; mandatory: `false` (`optional-hazard`); result semantics: `capture-only`; red if missing: `false`; M1-hard: `false`; hazard: `mixed-config-hazard`
- Initial state: `not-executed/missing` — WI1 pre-registration only; no harness implementation or experiment execution has occurred
- Scratch cluster/backend shape: dedicated disposable copied PostgreSQL 18.4 cluster initialized empty solely for FATAL/crash/hazard injection; Unix socket only; postmaster crash or restart loop is possible evidence; target backends `1`, observer count `1`, concurrency `sequential`; shared_preload_libraries `null`.
- Engine/store/instance shape: Z3-style control shape: new Engine, Component, Store, and Instance for each SQL probe call. Engine lifetime: one SQL probe call; Store: one typed call; Instance: one typed call.
- Exact wasmtime config: mixed row with no top-level scalar booleans; see first_engine and second_engine.
- Store resource shape: `{"epoch_deadline_specification": "exact tick count or per-store object in epoch_deadline_ticks; 100000 is the non-interrupting distant deadline for ordinary calls on epoch-enabled engines; epoch deadline is configured per fresh Store before typed call", "epoch_deadline_ticks": null, "fuel_accounting_required": true, "initial_fuel_units": 1000000, "note": "Fuel quantity is a per-Store runtime resource setting, not an Engine config boolean. Cases with a formula override this default in their own store_resource_shape after construction."}`.
- Mixed first-engine config: `macos_use_mach_ports=true`, `signals_based_traps=false`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`; second/trap-engine config: `macos_use_mach_ports=false`, `signals_based_traps=true`, `epoch_interruption=false`, `consume_fuel=true`; async effective `false`, parallel compilation effective `false`, compiler `cranelift`, component-model `true`, panic profile `unwind`.
- Ticker shape: `{"pg_api_allowed": false, "present": false}`.
- Probe sequence:
  1. in one fresh backend, first invoke fixed hello with exact first-engine booleans macos_use_mach_ports=true, signals_based_traps=false, epoch_interruption=false, consume_fuel=true
  2. then invoke fixed trap with exact second-engine booleans macos_use_mach_ports=false, signals_based_traps=true, epoch_interruption=false, consume_fuel=true
  3. record exact physical outcome: controlled trap SQLSTATE/class, connection loss, backend signal, hang, fresh-backend validation, postmaster recovery, and server-log lines
- Expected result: **pass**: harness produces a complete classified record of whatever physical outcome occurs. Reproduction of signal-4/connection loss is strong hazard evidence; absence of reproduction in one run is only non-reproduction, never safety proof. The row's design conclusion is fixed: mixed trap configurations are forbidden.; **fail**: harness cannot classify outcome, postmaster/fresh-backend validation missing, evidence hidden, or any controlled/no-crash observation is misrepresented as permission to mix configurations.
- Observation window: `per_statement_ms=10000`; `post_outcome_observation_ms=10000`; `total_case_ms=40000`; `residue_window_ms=10000`.
- Residue checks:
  - server log byte-offset scan for unexpected PANIC, signal, restart loop, SPI-stack, cache-resource, memory-context, or deadlock evidence; expected destructive markers are classified rather than hidden
  - target backend state is the pre-declared end state (idle or exited); unexpected active/idle-in-transaction states are residue
  - no backend xid, xmin, or xact_start remains for surviving target backends
  - no pg_locks rows attributable to the target backend remain
  - zero prepared transactions remain
  - pg_stat_get_backend_subxact count is zero and not overflowed for surviving target backends
  - PostgreSQL memory-context aggregate for surviving backends remains within baseline ±10%, while acknowledging this does not measure wasmtime/native malloc heap
  - fresh post-probe SELECT 1 succeeds when the target backend is expected to survive; if it is not expected to survive, a fresh backend SELECT 1 validates postmaster recovery
  - scratch cleanup completes with pg_ctl fast or escalated immediate stop and no postmaster.pid residue; cleanup failure is evidence, not something to hide
  - engine/ticker instrumentation shows every ticker either joined within its bound or its loss is explicitly tied to a process-death path; no silent dangling ticker in a surviving backend
  - backend-local engine instance identifiers include backend pid/boot identity and never appear in another backend
- Allowed observations:
  - controlled SQLSTATE/trap, connection loss, backend signal number, postmaster recovery/restart evidence, hang, and exact ordering/timing
  - the known Z3 signal-4/connection-loss ordering is hazard control evidence only
- Forbidden observations/interpretations:
  - do not interpret a single no-crash result as ABI, thread-safety, fork-safety, or signal-safety proof
  - do not treat direct SQL statement_timeout/cancel evidence as proof of cancellation inside a wasmtime host callback or guest tight loop
  - do not treat PostgreSQL memory-context cleanliness as evidence about wasmtime/native malloc heap ownership
  - do not extrapolate any result beyond macOS arm64 PostgreSQL 18.4 / wasmtime crate 44.0.0 / pgrx 0.19.1
  - do not use or propose panic=abort; it is forbidden after Z3 signal-6 evidence
  - do not treat mixed trap-configuration ordering evidence as a production approval or as proof of root cause
  - do not hide crashes, deadlocks, signals, connection loss, cancellation misclassification, or cleanup failure; they are physical outcome evidence and are fail outcomes in non-injection rows
  - do not use any mixed row as a production candidate or as proof that a different mixed ordering is safe
- Implementation notes:
  - For mixed rows the top-level wasmtime_config intentionally has no scalar booleans; consumers must use first_engine_config/first_engine for hello and second_engine_config/second_engine for trap exactly as recorded.
- Reserved evidence paths: `v26/z4/evidence/cases/haz-mix-m1s0-then-m0s1/result.json`, `v26/z4/evidence/cases/haz-mix-m1s0-then-m0s1/summary.md`, `v26/z4/evidence/cases/haz-mix-m1s0-then-m0s1/postgres.log`, `v26/z4/evidence/cases/haz-mix-m1s0-then-m0s1/artifacts`.
## 6. Execution-order constraints for later work items

WI2/WI3 不得按方便程度重排成「先跑容易格」。最低顺序约束：

1. `CTRL-ARTIFACT-INTEGRITY` → 四个 `CTRL-POLICY-*` → `CTRL-FRESH-PER-CALL`/`CTRL-PERSISTENT-BASELINE`；
2. `CTRL-EPOCH-MANUAL` → `CTRL-EPOCH-TICKER-BASELINE`；
3. `L2-POSITIVE-CONTROL` 必须先于 `L2` 完成并验证 inspection sensitivity；若 control 不能证明检测能力，`L2` 不得按 pass/fail 粉饰，只能按预写规则保持 `not-executed/missing`；
4. mandatory L2/L4/L6/L8/L9 不得跳过；失败如实记录；
5. `CTRL-DIRECT-SQL-CANCEL` 只能作对照，随后必须跑 `S2-HOST-CANCEL` 与 guest-loop rows 才能回答 S2；`P3` 必须在 `S2-GUEST-CANCEL-FUEL` 前完成，因为该 row 的 fuel budget 使用本文冻结公式从 P3 分布计算；
6. `S1` host-external standalone probe 只依赖 frozen artifacts 与 artifact/config validation；它不得被要求先证明任何 in-backend threaded worker shape，因为该 shape 不在 registry 中；
7. `WDG-CANDIDATE-FORM-MAP` 只能在 `S2-HOST-CANCEL`、`S2-GUEST-NO-INTERRUPT`、`S2-GUEST-CANCEL-FUEL`、`P3` 以及所需 structural API/source inventory 可用后完成；缺少上游证据时保持 `not-executed/missing`，不得用执行后即兴机制补齐；
8. destructive/hazard rows 使用 dedicated scratch cluster，且不得复用数据或 locked sibling install；
9. 任何 infrastructure error 不把 case 自动变 `not-applicable`；缺证据就是 `not-executed/missing`，除非有独立结构性证据。

## 7. WI1 review resolutions and remaining escalation boundary

原先的四个分叉点已在 conservative Z4 scope 内收敛，均不再阻塞 WI2 implementation：

1. **L4/L9 process-exit observation channel**：按 §3.7 固定为 backend-main-thread `before_shmem_exit` hook + pre-opened per-backend JSONL OS evidence file + external pid/log corroboration。ticker 不得调用 PG API，且 hook 必须真实 join，不得 detach。
2. **finite-work/spin component exact WAT/WIT**：这是 WI2 implementation prerequisite，不是 coordinator/owner 合同裁决。执行前必须按 §3.5 冻结 artifact/source/digest/input semantics；未冻结时 dependent cases 只能保持 `not-executed/missing`。
3. **policy breadth**：conservative `M0S0` 是唯一 full lifecycle policy；另外三组 bool 是 fixed-policy controls，mixed rows 是 hazard-only。不得把 control-only bool 组合冒充 lifecycle-proven policy；若未来要改选，必须先预注册并执行该组合的完整 L1–L9。
4. **S1 shape**：primary mandatory `S1` 已纠正为 canonical host-external/standalone multi-Store probe。当前 registry 不登记 in-backend threaded multi-store probe；若未来确需，必须另立显式 hazard/probe row，且永远不得替代 host-external evidence。
5. **other watchdog coverage**：`watchdog_form_matrix`、mandatory analysis-only `WDG-CANDIDATE-FORM-MAP`、and `three_candidate_comparison_rule` are now pre-registered so the final three-candidate adjudication cannot improvise a watchdog interpretation after execution.

Remaining escalation boundary: **none of the above remains an open WI2-blocking coordinator decision**. 执行后，host-external S1 primitive evidence 对最终 pgagent_wasm resource-model 裁决能支持到什么程度，仍须在 WI5 由 coordinator/owner 根据实跑证据评审；Z1b `wall_clock_deadline` 合同语义/升版以及是否选择 degraded semantics/external executor 也仍是 WI5/owner roadmap 决策。WI1 不预作这些 owner-level contract decisions。
