# v26-Z3 引擎实现语言 spike — deviation ledger

更新：2026-12-04（Oracle review 后修订）。状态：正式 gate 当前 **PASS / exit 0**；语言方向裁决为 **Rust + wasmtime crate，pgrx binding/skeleton 暂定**，纯 C + wasmtime-c-api 保留为可行回退。本台账登记裁决边界、环境偏差与后续义务，不改变既有合同语义。

| ID | 偏差 / 边界 | 状态 | 关闭责任 / 门槛 |
|---|---|---|---|
| DEV-Z3-1 | pgrx candidate 使用 wasmtime Rust crate 44.0.0；pure-C candidate 使用 wasmtime C API/CLI 51.0.0；feature set/build profile 也不同 | RECORDED_LIMIT | C1/Z4：冻结生产 crate/version、feature set、engine fingerprint/cwasm upgrade policy 后关闭 |
| DEV-Z3-2 | macOS 上 `conservative hello → default trap` 两侧均观察到 connection loss；pure C 有完整四格 signal-4 证据，pgrx isolated repeat log 有 signal 4 但无 reverse-mixed row | OPEN_CRITICAL | Z4 coordinator：固定 process-wide trap policy、拆分两个 knob、persistent/preload/fork/crash/restart 矩阵通过或明确禁用能力 |
| DEV-Z3-3 | raw siglongjmp through wasmtime 单次 observed no-crash | RECORDED_LIMIT | 永不关闭为“安全”；只能作为 destructive negative evidence 保留 |
| DEV-Z3-4 | pgrx offline cache 缺 `.crate` archive，使用 candidate-local vendor copies 修补 bitflags/convert_case/pgrx crates/shlex/toml/toml_datetime/uuid | OPEN_SUPPLY_CHAIN | C1 owner：正式 vendor/lock/供应链 checksum 策略落地并复跑 clean build |
| DEV-Z3-5 | pgrx protected F2 helper 组合 `PgTryBuilder` 与 raw PostgreSQL subtransaction/memory-context/resource-owner API；只覆盖 division-by-zero，未覆盖 host 内 cancel/cleanup failure | OPEN_CRITICAL | C1 reviewer：helper 状态机、cleanup failure、payload 分类、host-cancel 注错矩阵全部通过；或改选显式小 C shim/混合形态 |
| DEV-Z3-6 | uncaught host Rust panic 可成 SQLSTATE `XX000` 且 backend 存活，但绕过 typed-call error return；这是 crate 44/pgrx 0.19.1 下观察 | OPEN_INVARIANT | C1 reviewer：host callback local catch/payload classification 成为强制 lint/review invariant 并有注错证据 |
| DEV-Z3-7 | `panic=abort` negative control 导致 backend signal 6 | RECORDED_NEGATIVE_CONTROL | C1 build owner：生产 profile 强制 `panic="unwind"` 并有构建检查 |
| DEV-Z3-8 | raw `pg_sys` SPI bypass 产生 cache-resource/SPI-stack warnings | RECORDED_NEGATIVE | C1 reviewer：禁止未经审查 raw `pg_sys` 错误路径的 enforcement gate 生效 |
| DEV-Z3-9 | pure C 无 custom growth/audit limiter callback；fixed numeric limiter 可表达静态 cap，但不能原生支持精细增长审计/动态拒止 | OPEN_COST | 若回退 C：C1 owner 明确接受降级治理、side-channel 设计或 wasmtime-c-api patch/fork；若 Rust 路线成立则无行动 |
| DEV-Z3-10 | pure C component trap/error 无结构化 kind；`wasmtime_trap_code` 只面向 `wasm_trap_t`，`wasmtime_component_func_call` 返回 `wasmtime_error_t` | OPEN_COST | 若回退 C：上游/FFI patch 或经 review 的替代分类机制闭合；不得用脆弱 string matching 充当预算收据分类 |
| DEV-Z3-11 | pure C dynamic extension 依赖 machine-local `/opt/homebrew/opt/wasmtime/lib/libwasmtime.dylib` 且无 rpath；static extension 约 21.3MB且有 deployment-target linker warnings | OPEN_DISTRIBUTION | C1/release owner：生产分发形态、动态库来源、静态链接 warning、安装矩阵决策完成 |
| DEV-Z3-12 | pgrx primary dylib 内嵌 wasmtime、体积约18.6MB；本机 spike 以 dev/unwind profile 构建 | RECORDED_LIMIT | C1/release owner：release profile、strip/symbol、体积/性能预算与分发形态决策完成 |
| DEV-Z3-13 | E4 memory metric 是 PostgreSQL memory-context aggregate，不是 RSS/allocator-level/wasmtime native heap 审计 | RECORDED_LIMIT | C1/Z4：如需 native heap/RSS 证据，新增 allocator/OS-level 观测实验 |
| DEV-Z3-14 | E3/E4/E5 与 macOS ordering 均是 per-SQL-call fresh engine/store/instance 形态；不覆盖 backend-persistent engine/epoch ticker/长生命周期 reuse | OPEN_CRITICAL | Z4 coordinator：persistent-baseline 与 lifecycle matrix 通过后关闭 |
| DEV-Z3-15 | wasmtime-c-api async feature/symbols 存在但未找到 `wasmtime_config_async_support_set` setter，async execution path 未验证 | OPEN_LOW_PRIORITY | 仅在未来需要 async/component-model-async 时复查；当前不作为否决证据 |
| DEV-Z3-16 | E4 cancel 是 direct SQL `z3_cancel_probe` 的 statement-timeout 形状；host import 内 cancel、guest tight-loop cancel、cancel 与 wasmtime frames 的交互均未证明 | OPEN_CRITICAL | Z4/C1：host-cancel、guest-loop-cancel、cleanup-failure 注错矩阵通过，outer `57014` 保真传播 |
| DEV-Z3-17 | Rust custom `ResourceLimiter` API 可安装且 fixed hello 中 callback 至少触发一次；无 adversarial memory/table growth rejection 证据 | OPEN_FUTURE | C1/Z4：新增 memory/table explosion probe，验证拒止、typed budget error、receipt/audit event |
| DEV-Z3-18 | `Rust 驱动 + 极小 C PostgreSQL boundary shim` 混合形态未进入 Z3 对照 | OPEN_FUTURE | 若 pgrx F2 review 失败或 owner 要求，作为重审候选重新 spike；当前不得当作已验证路线 |
| DEV-Z3-19 | typed component ABI/ownership 对复杂 result/record 的优势是架构判断，不是复杂 ABI 实测 | RECORDED_LIMIT | C1 设计评审：如需量化，新增复杂 ABI fault-injection/ownership 对照 |
| DEV-Z3-20 | 证据 hash 是 run-pinned working-tree fingerprint，不是 commit-level immutable freeze；用户要求本轮不提交 | RECORDED_PROCESS | owner/后续里程碑：允许提交时再形成 immutable milestone commit；当前不得伪装为已提交 freeze |
| ENV-Z3-1 | 运行环境为 macOS arm64 + Homebrew wasmtime + copied PostgreSQL 18.4 | RECORDED_ENV | Z4/owner：明确 Linux/生产平台是否纳入；未纳入前不得外推 |
| ENV-Z3-2 | scratch harness 使用 copied install/private socket；未写 locked sibling install | VERIFIED | 后续 spike 继续遵守同一隔离约束 |
| ENV-Z3-3 | `target/`、vendor source、scratch evidence均为 spike artifact，不是生产目录布局 | RECORDED | C1 owner：建立正式目录/构建边界后关闭 |
| ENV-Z3-4 | 用户本任务明确要求不暂存、不提交、不 push | COMPLIED | 当前会话持续遵守；最终 cached diff为空 |

补充：有效 Oracle group `3E362F63-5138-4EE4-9756-232A83025B77` 2/2 lanes completed，均为 ACCEPT with fixes。本轮已采纳其事实性/结构性意见并修订 decision、Z4 handoff、conformance matrix、README 边界说明与本台账；Oracle 关于“pure C protected host callback 没有真实 PG `ereport`”的单 lane 说法经源码核验不成立，未采纳。
