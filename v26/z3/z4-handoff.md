# v26-Z3 → Z4 handoff：Rust/pgrx 探针载具

日期：2026-12-04  
状态：Z3 spike 移交产物（Oracle review 后修订）；**不是生产 C1 代码**  
选定载具：`v26/z3/pgrx/`  
裁决文档：`v26/designs/engine-language-decision-v1.md`

## 1. 可复用入口

在仓库根运行：

```bash
uv run --frozen python v26/z3/verify_scaffold.py
uv run --frozen python v26/z3/pgrx/run_checks.py
```

当前协调者复跑结果：两者 exit 0，末行 `RESULT PASS`。该结果只表示 spike 证据矩阵完整/自洽。

关键文件：

- `v26/z3/pgrx/src/lib.rs` — pgrx extension、wasmtime embedding、F2/E2/E3/P3 probes；
- `v26/z3/pgrx/run_checks.py` — candidate gate；
- `v26/z3/pgrx/Cargo.toml` / `Cargo.lock` / `.cargo/config.toml` — spike build facts；
- `v26/z3/component/artifacts/` — fixed hello/trap/host-import components；
- `v26/z3/shared/pg_scratch.py` — copied-installation scratch PostgreSQL harness；
- `v26/z3/pgrx/evidence/p3-api-inventory.json` — fuel/epoch/limiter/linkage/signal facts；
- `v26/z3/pgrx/evidence/z3-pgrx-evidence.json` — detailed probe evidence；
- `v26/z3/pgrx/evidence/repeat-diagnosis.json` / `repeat-diagnosis-postgres.log` — pgrx mixed-ordering isolated signal-4 evidence。

## 2. Z4 可复用的机制

1. fresh scratch copied PostgreSQL installation，不写 locked sibling install；
2. private Unix socket、exact copied libpq observation、server-log byte-offset scanning；
3. fixed trap/host-import components 作为 fault injection 输入；
4. residue checks：activity/xid/xmin/xact_start/locks/prepared xacts/subxact cache/debug xact state/PostgreSQL memory-context aggregate；
5. conservative/default wasmtime config probe shape；
6. per-SQL-call fresh engine/store/instance **只作为对照形态**，用于隔离问题；它不是 Z4 要裁决的 backend-local persistent-engine 基线。

## 3. Z4 必须重新裁决，不得从 Z3 继承结论

Z3 没有完成以下任一生产前提：

- backend-local persistent engine 的创建、复用、销毁与错误后禁用策略；
- epoch ticker 是否允许存在、归谁所有、如何 join、异常退出后如何回收；
- backend-local engine/trap handler 在 preload/fork/首载/正常退出/ERROR/FATAL/backend crash/postmaster restart/并发 backend 下是否安全；
- `macos_use_mach_ports` 与 `signals_based_traps` 两个独立 knob 的固定 process-wide policy；
- 是否可以混合不同 trap config（Z3 已有 mixed-ordering 负证据，生产应默认禁止混合）；
- epoch callback 与 PostgreSQL cancel/deadline 的准确关系；
- host import 内 `57014` 的捕获、cleanup、经 wasmtime error path 退出、outer SQL boundary 保真传播；
- guest 紧循环被 fuel/epoch 中断时 PostgreSQL cancel 的来源、延迟与语义；
- engine fingerprint/cwasm compatibility/upgrade policy；
- dev spike profile 到 release 生产 profile 的转移；
- offline vendor patch 到正式供应链 lock/vendoring 的转移；
- Linux/生产平台行为。Z3 全是 macOS arm64 本机证据，平台外推必须由 owner/Z4 明确。

## 4. 已知负证据必须先读

1. `conservative hello → default trap`：pure C 四格 ordering matrix 记录 backend signal 4 / connection loss / cluster recovery；pgrx 主 matrix 记录 connection loss，isolated repeat log 记录 signal 4。pgrx 没有 reverse-mixed row。两侧症状相似但版本/feature/build 不同，不能断言根因相同。
2. all-default/all-conservative 单次受控：不是安全证明，只是筛选线索。
3. raw siglongjmp through wasmtime：单次 observed no-crash，不是 ABI safety proof；`SELECT 1` 不证明后续 wasm 调用安全。
4. uncaught host panic：可成 SQLSTATE `XX000` 且 backend 存活，但不是 controlled typed error channel；普通 Rust panic 与 PG-error payload 必须分类。
5. raw `pg_sys` SPI bypass：产生 cache/resource 与 SPI-stack warnings。
6. panic=abort：signal 6 backend death；禁止作为生产配置。
7. custom `ResourceLimiter`：Rust 侧 API 可用且 fixed hello 中 callback 至少触发一次，但 adversarial growth rejection/memory/table explosion 未证明。
8. direct `z3_cancel_probe`：只证明 SQL-entry direct cancel 对照，不证明 host callback 或 guest 内 cancel。

## 5. Z4 最小启动矩阵建议

每个 case 使用独立 scratch cluster/fresh backend；除 explicitly persistent-engine case 外，不得跨 case 复用状态。所有 config 记录实际 bool 值，不只写 default/conservative 标签。

| case | engine/store 形态 | first use | second use / disturbance | 必须观察 |
|---|---|---|---|---|
| fresh-control-default | per-call fresh | default hello | default trap | controlled trap or exact failure |
| fresh-control-conservative | per-call fresh | both knobs false hello | both knobs false trap | controlled trap or exact failure |
| persistent-baseline | same backend persistent | repeated hello/trap mix | 10+ calls incl. error/trap | engine reuse policy、memory/residue、same-backend wasm liveness |
| knob-mach-only | per-call/persistent 对照 | `macos_use_mach_ports=false`, signals default | trap | exact behavior |
| knob-signals-only | per-call/persistent 对照 | mach default, `signals_based_traps=false` | trap | exact behavior |
| forbidden mixed | per-call fresh | conservative hello | default trap | record signal-4 hazard；不得用于生产 |
| reverse mixed | per-call fresh | default hello | conservative trap | exact behavior；pgrx Z3 未覆盖 |
| epoch baseline | chosen fixed policy | hello | deadline/callback probe | structured trap classification、cancel relation、backend survival |
| host-cancel | chosen fixed policy | host import reaches interrupt-safe point | statement_timeout/cancel | no longjmp through wasmtime、cleanup、outer 57014、residue |
| guest-loop-cancel | chosen fixed policy | guest tight loop | fuel/epoch interrupt + PG cancel | cancel source/latency、budget receipt、no swallowed cancel |
| ticker-normal-exit | backend-local ticker | start/stop backend | normal exit | bounded join、no deadlock、no PG API from ticker |
| ticker-abnormal | backend-local ticker | ERROR/FATAL/crash | postmaster/backend recovery | process cleanup、log、no cross-backend interference |
| lifecycle matrix | chosen policy | preload/fork/backend start/stop/crash/restart/concurrent backends | probe after each event | postmaster/backend/log/join/residue/isolation |

## 6. Z4 go/no-go 判据

候选策略只有在以下条件全部满足时才能进入 C1 设计：

1. 选定单一 process-wide trap policy 后，all-consistent hello/trap/epoch 路径无意外 crash/hang；
2. persistent engine 在同一 backend 多次成功/error/trap 后仍能继续执行 wasm 调用，且 residue clean；
3. ticker 正常退出有界 join；backend ERROR/FATAL/crash/postmaster restart 后无跨 backend 干扰；
4. host import 内 cancel 不穿透 wasmtime/Rust frames，cleanup 后由 outer SQL boundary 保真传播 `57014`；
5. guest tight-loop 的 cancel/epoch/fuel 语义可区分预算耗尽、外部取消与普通 guest trap；
6. 并发 backend 不共享可腐败的 engine/store/instance 状态；
7. 所有 destructive case 只发生在 scratch cluster，且 log/residue 证据完整。

任一意外崩溃、挂死、取消被吞、跨 backend 干扰、ticker join 超时、PostgreSQL resource residue，均判该策略失败并触发 `engine-language-decision-v1` §9 重审。仅切换到 pure C 不能自动消除 mixed trap-config 风险；C 回退也必须通过同一生命周期矩阵。
