# v26-Z3 引擎实现语言裁决：`engine-language-decision-v1`

日期：2026-12-04  
状态：**Z3 spike 裁决文档（Oracle review 后修订）；owner-delegated Oracle 方向签认已于 2026-12-05 登记；不是 C1 生产实现批准，不是 production enablement**  
裁决候选：**Rust + wasmtime crate**；PostgreSQL binding/skeleton **暂定 pgrx**  
落选候选：**纯 C + wasmtime-c-api**（未失败；作为可回退证据保留）  
未裁决形态：**Rust 驱动 + 极小 C PostgreSQL boundary shim**（Z3 未评估；只可作为重审时的候选形态）  
权威上游：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §1 C1/C2、§4 F1–F5、§5、§10、§14 E1  
spike plan：`docs/plans/v26-z3-impl-language-spike-plan-2026-12-03.md`

## 0. Owner-delegated signoff addendum（2026-12-05）

2026-12-05 owner 为推进 Z 系列收尾，明确授权 Oracle 裁决疑问。Oracle group `76320041-1BA5-4C33-8CBE-B8800FFEE2B4` 两条 lane（`claude-opus-5-5`、`gpt-6.2-sol`）一致签认本 Z3 方向裁决。可引用签认摘要：

> 据 owner 2026-12-05 授权，Oracle 签认 Z3 主方向为 Rust + wasmtime crate，pgrx 暂定为 PG binding/skeleton。C1 生产实施与生产启用须另批。保留纯 C 回退及 Rust + 极小 C shim 重审，沿用证据边界与重审条款。

签认范围严格限于方向裁决：**Rust + wasmtime crate** 是引擎主实施方向，**pgrx** 是 PostgreSQL binding/skeleton 的暂定方向。该签认：

- 不是 C1 生产实现批准；
- 不是 production enablement；
- 不关闭 `DEV-Z3-*` 中任何 `OPEN_CRITICAL`/`OPEN_SUPPLY_CHAIN`/`OPEN_INVARIANT` 条目；
- 不排除纯 C + wasmtime-c-api 作为有证据的可行回退；
- 不排除 Rust 驱动 + 极小 C PostgreSQL boundary shim 在未来按 §9 重审；
- 不替代 r2 §18 Q2 引擎立项 owner gate。

`## 9. 失败重审条款` 全部原样保留并作为本签认的可逆触发条件；尤其 F2 helper、host-callback cancel、persistent engine/epoch/ticker、生产平台证据、供应链/版本策略与 unwind 残留问题仍未关闭。Oracle 证据导出：`prompt-exports/oracle-chat-2026-12-05-025826-new-chat-8b17a2-2735.md`（该目录按仓库规则不入 Git）。


## 1. 裁决

选择 **Rust + wasmtime crate** 作为 pgwasm 引擎实现语言方向，并把 `v26/z3/pgrx/` 作为 Z4 epoch/生命周期 spike 的探针载具。**pgrx 是当前选定的 PostgreSQL binding/skeleton，但其 guard/panic 层并未被证明优于“Rust 驱动 + 极小 C boundary shim”的混合形态；该混合形态 Z3 未评估。**

这不是“pgrx 错误处理天然安全”的裁决。Z3 证明的是更窄的事实：在本机锁定环境下，pgrx 的 PostgreSQL ERROR/Rust panic 双向转换在有限 probe 中可以被关进受控 host boundary；在此前提下，wasmtime Rust crate 的原生 API 覆盖优势成为主要裁决因素。纯 C 的错误控制流更显式、更接近 PostgreSQL canonical 样式，但 wasmtime-c-api 对结构化 component 错误语义与精细资源治理的覆盖缺口是长期结构性成本。

裁决的承重理由按优先级排列：

1. **结构化错误分类与组件 ABI 是引擎核心，不是边角功能。** wasmtime crate 44 实跑证明 `wasmtime::Error::downcast_ref::<wasmtime::Trap>()` 能结构化区分 `UnreachableCodeReached`、`OutOfFuel`、`Interrupt`。纯 C `wasmtime_component_func_call` 只返回 `wasmtime_error_t` 文本；虽然 core header 中存在面向 `wasm_trap_t` 的 `wasmtime_trap_code`，component error 没有暴露对应的 trap-kind accessor。精细分类只能靠文本/间接信号或上游 FFI 补丁。
2. **custom `ResourceLimiter` 是优势，但 Z3 证据强度有限。** Rust 侧 custom limiter 已编译、安装到 Store，并在 fixed hello 路径观察到 memory-growth callback 至少触发一次；这证明 API 可用，不证明 adversarial growth rejection、memory/table explosion 或审计语义已经正确。纯 C 只有 fixed numeric `wasmtime_store_limiter`；它能表达静态 per-store cap，但没有 custom growth/audit callback。上游 pgwasm §5 明确要求 ResourceLimiter 与端到端预算，§10 要求 memory/table 爆炸被拒；是否必须逐次 growth 回调取决于后续预算实现，本文不得把它写成已被 Z3 证明的硬性必要性。
3. **组件 ABI 与 ownership 复杂度会持续上升；这是架构判断，不是复杂 ABI 实测。** P0/P1 不只是 `list<u8>` hello；还要处理 result/typed error/record/capability 上下文。Rust typed component API 与 ownership 语义预计能降低手写递归 `wasmtime_component_val_t` 的误差面。Z3 只实测 hello/list 形状，没有把复杂 ABI 维护成本量化为实验结论。
4. **pgrx host boundary 只在单一受控用例中观察到可封闭。** host-import callback 内的 protected F2 原型实测：内部子事务 + catch + rollback/release + context/owner restoration 后，PostgreSQL division-by-zero 被转成受控 wasmtime host error 返回 extension code，SQLSTATE/message/nest level 保留，backend liveness/residue pass。host callback 内 local `catch_unwind` 也能把普通 Rust panic 转成受控 wasmtime host error。**这不是取消路径证明，也不是 F2 helper 生产正确性证明。**
5. **纯 C 的错误边界优势真实存在，但不足以抵消 API 缺口。** canonical C `PG_TRY/PG_CATCH` + internal subtransaction 更可审、没有扩展作者写的 Rust panic 层；这是保留为回退路线的理由，却不是最终选择，因为 pgwasm 的中心工作不是手写 PostgreSQL error macro，而是安全地驱动 wasmtime component/runtime。
6. **macOS wasmtime trap-handler 风险不是 pgrx 独有，但两侧证据粒度不同。** 两侧都观察到 `conservative hello → default trap` 后 backend connection loss；纯 C 在四格 ordering matrix 中记录 signal 4 / cluster recovery，pgrx 的 isolated repeat log 也记录 signal 4，但主 matrix 只记录 connection loss，且 pgrx 没有 `default hello → conservative trap` 反向对照。all-default/all-conservative 的有限受控观察不是安全证明。两侧版本、feature set、优化级别不同，只能说**症状相似**，不能断言根因相同；进程级 trap-policy 解释仍是待 Z4 验证的假说。

## 2. 证据范围与版本边界

本裁决只覆盖以下实跑环境，不得外推：

- PostgreSQL 18.4 scratch copied installation，Unix socket only；
- rustc/cargo 1.96.0，cargo-pgrx 0.19.1，pgrx crate exactly 0.19.1；
- wasmtime Rust crate exactly 44.0.0（pgrx candidate，`default-features=false` + runtime/cranelift/component-model，dev/unwind spike profile）；
- wasmtime C API/CLI 51.0.0（pure-C candidate，Homebrew full-feature binary，PGXS 默认编译形态）；
- macOS arm64 本机、Homebrew wasmtime 51.0.0；
- fixed WI1 components：hello/trap/host-import，digest 见 `v26/z3/component/artifacts/digest-manifest.json`。

版本错配来源是 toolchain lock 的现实约束：crate 44.0.0 来自既有 cargo registry cache，C API/CLI 51.0.0 来自既有 Homebrew 安装。它不是 pgrx 兼容性上限证明，也不是生产版本选择。crate 44 的正证据不得直接外推到未来生产版本；C API 51 的缺口结论也只适用于已审查的 51.0.0 安装面。

协调者复跑命令均为 exit 0：

```bash
uv run --frozen python v26/z3/verify_scaffold.py   # RESULT PASS
uv run --frozen python v26/z3/pgrx/run_checks.py   # RESULT PASS
uv run --frozen python v26/z3/c/run_checks.py      # RESULT PASS
```

`RESULT PASS` 的语义是证据矩阵完整且 harness 自洽，不是生产安全证明。E3/E4/E5 与 macOS ordering probe 都使用 **per-SQL-call fresh engine/store/instance**；它们不对 backend-persistent engine、epoch ticker 或长生命周期 reuse 外推。

## 3. 四态证据矩阵

`pass` 在这里表示该 probe 完整执行并记录了预期证据；对 destructive probe，它不表示被观察行为安全。

| 单元格 | Rust/pgrx candidate | 纯 C + wasmtime-c-api | 裁决含义 |
|---|---|---|---|
| P1 最小骨架 | **pass**：scratch PG18.4 `CREATE EXTENSION`；shared `probe_cases.sql` 精确匹配；trap 转 SQLSTATE `38000` | **pass**：同一 shared probe 精确匹配；dynamic/static build/load 均有证据 | 两候选都存在性可行；骨架不是区分点 |
| E1 普通 PG ERROR 捕获 | **pass**：`PgTryBuilder` 捕获 pgrx `Spi` division error 并保留 SQLSTATE/message；raw `pg_sys` 负例产生 SPI/cache warning | **pass**：direct `PG_TRY/PG_CATCH` 捕获 `42P01`；故意无内部子事务的最小构造产生 SPI warning | 两者都能捕获；负例都证明跳过清理会留残渣 |
| E2 Rust panic | **pass as probe**：`panic=unwind` 下普通/host panic 成 SQLSTATE `XX000` 且 backend 存活；局部 `catch_unwind` 可转受控 wasmtime host error；`panic=abort` destructive control signal 6 | **not-applicable**：扩展代码无 Rust panic 层；libwasmtime 底层仍是 Rust | pgrx 多一层双重非本地控制流；locally-caught 证据只覆盖普通 Rust panic，不覆盖 PG-error payload 分类 |
| E3 siglongjmp 穿透 wasmtime | **pass as destructive probe**：自然 pgrx 路径观察到 PostgreSQL error 在 SQL 边界出现；raw bypass 单次 `observed_no_crash` | **pass as destructive probe**：raw bypass 单次 `observed_no_crash`；protected host boundary 对照受控 | 单次未崩不构成对 C1 的反证；`SELECT 1` liveness 不证明同 backend 再次 wasm 调用安全 |
| E4 100 轮 ERROR/trap/cancel | **pass**：34 error + 33 trap + 33 cancel；每轮 `SELECT 1` pass；PostgreSQL memory-context total delta 0；锁/xact/subxact/prepared-xact residue clean | **pass**：同样 34/33/33；PostgreSQL memory-context total delta 0；residue clean | cancel 轮是直接 SQL `z3_cancel_probe` 的 statement-timeout 形状，不在 wasmtime host callback 或 guest 紧循环内；memory 指标不含 wasmtime/native malloc heap |
| E5 F2 error-to-value | **pass**：direct SQL-entry 内部子事务 error-to-value pass；direct `57014` cleanup 后 rethrow；补充 host-import protected F2 仅覆盖 division-by-zero | **pass**：canonical direct SQL-entry internal-subtransaction `PG_TRY/CATCH` 原型 pass；direct cancel probe rethrow；protected host boundary 用 deliberate `ereport` 对照 | 两者都能实现 direct F2 原型；host-callback 内 `57014` 未证明，pgrx helper 生产语义仍待 C1 审计 |
| P3 wasmtime 接入面 | **pass**：component typed call、fuel、epoch、store data、custom `ResourceLimiter`、macOS config knobs、结构化 trap downcast 有 compile/runtime 证据；limiter 无 adversarial rejection 证据 | **pass but limited**：component/fuel/epoch/fixed `wasmtime_store_limiter`/list ownership/static-dynamic linking 有证据；无 custom limiter、无 component trap-kind accessor | P3 是主要分歧；纯 C 的 pass 不等于覆盖完整需求 |

矩阵无 `missing`。纯 C 的 E2 `not-applicable` 有明确结构性证据，不是未跑。

## 4. 维度比较

| 维度 | Rust + wasmtime crate（pgrx binding） | 纯 C + wasmtime-c-api | 结论 |
|---|---|---|---|
| PostgreSQL 错误控制流 | 隐藏层多：PG ERROR → pgrx guard → Rust panic/unwind → boundary；必须 `panic="unwind"`；有限 probe 可捕获/转换 | 显式 `PG_TRY/PG_CATCH`、直接 siglongjmp 语义；canonical 范本最清晰 | **C 优势** |
| host F2 可封装性 | 需要小而严的 audited helper；spike 原型复杂但单一 division 用例可行 | canonical C 原型直接可读 | **C 优势，但 Rust 侧可封装；混合 shim 未裁决** |
| Rust panic 风险 | 作者代码引入 panic/unwind；abort 配置不可用；payload 分类义务未闭合 | 扩展作者无 Rust panic；底层 wasmtime 仍 Rust | **C 优势** |
| component typed ABI | typed func、Rust ownership、Vec/List 转换自然；复杂 ABI 优势是设计判断 | 手写 recursive `wasmtime_component_val_t`、ownership/delete 全靠纪律 | **Rust 预期优势；非量化实测** |
| ResourceLimiter | custom trait 可编译/安装，fixed hello 中 callback 至少触发一次；无增长拒止实验证明 | fixed numeric `wasmtime_store_limiter` 可表达静态 cap；无 custom growth/audit callback | **Rust API 优势；必要性强度待预算实现确认** |
| trap/fuel/epoch 分类 | `downcast_ref::<Trap>()` 结构化区分 unreachable/out-of-fuel/interrupt | component error 仅文本；core trap-code API 不从 component error 暴露 | **Rust 决定性优势** |
| 分发形态 | 扩展内嵌 wasmtime；primary dylib 约 18.6MB；构建依赖 cargo/pgrx 生态 | dynamic 扩展小但依赖 machine-local libwasmtime；static 约 21.3MB 且 linker warning | 接近；都不是生产分发结论 |
| 构建/reproducibility | 依赖树大；本机离线 cache 缺 `.crate` 导致 candidate-local vendor patch deviation | PGXS + wasmtime headers/libs 直接；但 static/dynamic 分发仍复杂 | **C 小优势** |
| macOS trap handler 风险 | mixed conservative/default ordering connection loss；isolated repeat log 有 signal 4；无 reverse row | 四格 ordering matrix；mixed conservative/default 有 signal 4/cluster recovery | **症状相似的共同风险；根因同一性未证明** |
| 长期维护中心 | 风险集中在 PG boundary helper；wasmtime 主路径原生 | PG boundary 简单，wasmtime/FFI/ownership 风险遍布主路径 | **Rust 架构判断；非 Z3 计量结论** |

## 5. 纯 C 落选理由（不是失败结论）

纯 C candidate 没有被 P1/E1/E3/E4/E5 否决。相反，它证明了：

- scratch PostgreSQL 18.4 中可加载、可运行 fixed component；
- canonical internal-subtransaction error-to-value 可实现且易审；
- 100 mixed rounds 无 PostgreSQL memory-context/residue 问题；
- dynamic 与 static linking 都有本机实证；
- protected host callback 内 deliberate `ereport` 可被 PG_TRY 捕获并转成 wasmtime error。

它落选是因为以下缺口会在真实引擎中反复出现，而不是一次性 spike 成本：

1. **无 custom growth/audit limiter callback**：fixed `wasmtime_store_limiter` 可表达静态 per-store cap；若 pgwasm 预算实现只需要静态硬顶，这不是单独否决项。但嵌套 meet 预算、精细 accounting、增长审计与动态拒止策略会缺少原生钩子，需要额外side channel、FFI patch/fork 或降级治理语义。
2. **component trap 无结构化分类**：fuel exhaustion、epoch interrupt、普通 guest trap 在 component call 中只是 `wasmtime_error_t` 文本。靠 string matching 不符合 receipt/预算语义的 robustness；靠 remaining fuel/epoch flag 是间接 workaround，覆盖面不完整。修复需要 wasmtime-c-api patch/fork，正是 Z3 plan §5 要求如实登记的成本。
3. **复杂 component value ABI 的 ownership 审计面随嵌套形状扩大**：这是架构判断而非 Z3 量化结论。当前 `list<u8>` 已需手工构造/销毁；未来 result/record/typed-error/capability 数据会增加错误面。
4. **async/高级 component 能力未闭合但不作为否决理由**：installed C headers 有 async/component-model-async feature 与 async call symbols，但未找到 `wasmtime_config_async_support_set` setter，async execution path 未验证。P0 不依赖 async，因此此项只是低优先级扩展风险。

因此纯 C 是**可行回退路线**，不是首选路线。若 Rust/pgrx 在 Z4 生命周期/epoch/preload/fork 矩阵中被证不可接受，或 F2 helper 在 C1 评审中无法封闭，纯 C 证据可以重新启用；届时必须同时接受上述 FFI patch/workaround 成本，不得只引用其 E4 pass。`Rust 驱动 + 极小 C boundary shim` 也可在那时作为重审候选，但它不是 Z3 已验证路线。

## 6. 保留风险与不得外推事项

1. **E3 no-crash 不是安全证明。** raw siglongjmp 穿透 wasmtime/Rust frames 会跳过 Drop/unwind；即使观察到 backend 存活，也只能记为 `observed_no_crash`。`SELECT 1` 不证明后续 wasm 调用安全。
2. **`panic=abort` 不是可选生产配置。** destructive control 已导致 backend signal 6；Rust 路线必须 `panic="unwind"`。
3. **uncaught host panic 不是 controlled error channel。** 它虽在观察中成为 SQLSTATE `XX000` 且 backend 存活，但会绕过 typed-call error return；这是 wasmtime crate 44/pgrx 0.19.1 下的版本相关观察，不得外推。
4. **普通 Rust panic 与 PG ERROR 转换 payload 必须分类。** 现有 locally-caught 证据只覆盖普通 `panic!`；把 PG-error payload 当普通 panic 吞掉会绕过 subtransaction/resource-owner cleanup。
5. **pgrx F2 helper 仍有评审成本。** spike 使用 raw `BeginInternalSubTransaction`/`RollbackAndReleaseCurrentSubTransaction`/memory-context/resource-owner API + `PgTryBuilder`，顺序和 ownership 必须集中封装并审计；不得在各 host import 中复制散落。当前 host protected probe 只覆盖 division-by-zero；host 内 cancel 路径未证明。
6. **raw `pg_sys` SPI bypass 会留下真实残渣。** warnings 包括 cache resource 未关闭与 `transaction left non-empty SPI stack`；这不是抽象风险。
7. **离线 vendor patch 是环境 deviation。** spike 为离线 cache 缺失使用了 candidate-local vendor copies；C1 不能把该偶然状态当生产供应链设计。
8. **wasmtime crate 44 与 C API/CLI 51 错配。** 本裁决选择 Rust crate 路线，但版本/engine fingerprint/upgrade policy 仍须 C1/Z4 明确。
9. **macOS mixed trap-config ordering crash 未根因闭环。** all-default/all-conservative 单次受控不等于安全；pgrx 无 reverse-mixed row；生产前必须完成 Z4 生命周期矩阵。
10. **证据全部是 macOS arm64 本机结果。** Linux/生产平台的 signal、 Mach port、linker、distribution 行为不得外推。
11. **ResourceLimiter 尚无 adversarial growth rejection 证据。** fixed hello 的 callback count 不是 memory/table explosion 测试。
12. **E4 cancel 不是 wasmtime 内取消。** 它只证明 direct SQL cancel probe 的 statement-timeout 形状下 backend 存活/residue clean。

## 7. 选定方向下 F1–F5 的实现义务

选择 Rust + wasmtime crate 后，C1/后续实现必须履行以下义务；这些不是可选项。pgrx binding 暂定并不降低这些义务。

### F1：PostgreSQL longjmp 不得穿透 wasmtime/Rust frames

- 所有可能 `errexit` 的 PostgreSQL 操作必须发生在受控 host boundary 内。
- 禁止在 host callback 中直接调用未审查的 raw `pg_sys` 错误路径；如需 raw API，必须在同一个 audited helper 内捕获/转换。
- 回调类型清单必须覆盖 host imports、ResourceLimiter hooks、epoch deadline callbacks以及任何未来可能接触 PG API 的 wasmtime callback；默认这些 callback 不得调用 PG API，除非显式纳入 F2 helper。
- C1 必须有可执行 enforcement：模块可见性、`clippy::disallowed_methods`/等价 lint、grep gate 或 review checklist 至少一种，不能只靠口头纪律。
- E3 raw bypass 只能作为 destructive fault-injection test 存在，不得成为生产机制。

### F2：host import 统一内部子事务 + catch + error-to-value/trap

- 建立唯一 audited F2 helper，封装：`BeginInternalSubTransaction`、执行、`ReleaseCurrentSubTransaction`、catch 后复制错误信息、`RollbackAndReleaseCurrentSubTransaction`、memory context/resource owner restoration。
- helper 必须显式区分子事务尚未建立、已建立、release/rollback 失败、memory-context/resource-owner restoration 失败；任何 cleanup 失败都 fail closed，不得继续 guest 执行。
- host callback 不得让 PostgreSQL error 或 Rust panic 未经转换地穿出 wasmtime host boundary。
- 普通 domain error 转 typed outcome/host error；诊断 payload 至少保留 SQLSTATE、message、必要 context/detail 的受控摘要。
- 该 helper 的 pgrx/raw-pg_sys 语义必须在 C1 单独 review；必要时允许用极小 C shim 实现 canonical PG_TRY，但这属于显式架构决策，不得隐蔽引入。

### F3：不得依赖 Rust Drop 做 PG 资源清理；panic 必须边界内捕获并分类

- PG 侧资源（SPI、snapshot、subtransaction、pin、lock 等）用显式状态机回收；Rust Drop 只管理 Rust/wasmtime ownership。
- 每个 host callback 外层必须有 local panic containment；panic 转 host error/typed outcome，不得依赖 pgrx SQL-boundary guard 作为正常错误通道。
- `catch_unwind` 必须区分原生 Rust panic payload 与 pgrx/PostgreSQL ERROR 转换 payload。PG-error payload 只允许在已建立内部子事务/资源恢复状态的 F2 helper 内处理；其他位置不得当作普通 host error 吞掉。
- `panic="unwind"` 是强制构建 invariant；`panic=abort` 禁止进入生产 profile。

### F4：唯一 outer boundary

- SQL entry point 是唯一允许把内部结果最终转成 `ereport` 的层级。
- host import、resource governor、component call、serialization 层不得直接 `ereport`/`error!`；它们必须返回结构化错误。
- 注错矩阵必须覆盖“回调类型 × {普通 PG ERROR, Rust panic, 57014, FATAL/cleanup failure}”以及 outer boundary，不允许只测 happy path。

### F5：cancel/FATAL/外层 abort 不是 guest 业务错误

- SQLSTATE `57014` 在 host boundary 内只允许作为 cleanup transient error 被最窄边界暂时捕获；**不得在该 wasmtime host frame 内直接 rethrow**。
- cleanup 完成后，必须经非 guest 可吞噬的 host error/trap 路径退出 component call；原始 `ErrorData` 的 SQLSTATE/message 必需部分保存在 engine-controlled 稳定状态中，不得作为 guest outcome。
- typed call 返回后，唯一 outer SQL boundary 按 PostgreSQL 语义重新传播/重抛该取消，或使外层事务失败；若无法保真传播，必须 fail closed，不得降级为普通业务 error。
- FATAL/PANIC 不进入 error-to-value 域。
- Z3 没有证明上述 host-callback cancel 路径。Z4/C1 必须新增 host import 内 cancel、guest 紧循环被 fuel/epoch 中断时的 cancel、cleanup 失败三类注错实验；direct `z3_cancel_probe` 只能作为 SQL-entry 对照。

## 8. 对 Z4 的载具移交

选定探针载具：`v26/z3/pgrx/`。  
移交说明：`v26/z3/z4-handoff.md`。  
候选 gate：`uv run --frozen python v26/z3/pgrx/run_checks.py`。

Z4 可以复用：

- scratch copied PostgreSQL 18.4 harness；
- fixed hello/trap/host-import components；
- pgrx extension skeleton、fuel/epoch/ResourceLimiter probe、conservative/default config probes；
- E4 mixed-round/residue observation method；
- per-call fresh engine/store/instance 作为**对照形态**。

Z4 不得直接继承为生产设计的内容：

- candidate-local offline vendor patch 状态；
- dev/unwind spike profile；
- 未根因闭环的 macOS trap-handler 行为；
- spike SQL 函数名/测试 API；
- 手写 F2 helper 的当前代码形状；
- per-call fresh engine 形态作为生产生命周期结论。

Z4 的首要任务不是继续证明 hello 可运行，而是裁决 epoch/trap-handler/backend 生命周期：backend lazy persistent engine、epoch ticker 是否可存在、preload/fork/backend 首载/ERROR/FATAL/crash/postmaster restart/并发 backend/join 的全矩阵，以及固定 process-wide `macos_use_mach_ports`/`signals_based_traps` 政策。host-callback cancel 与 guest tight-loop cancel 也必须进入 Z4/C1 注错矩阵。

## 9. 失败重审条款

出现任一情况，本裁决必须重审，不得硬撑 Rust/pgrx：

1. Z4 证明 backend-local persistent engine/epoch/ticker 或 wasmtime trap-handler 在 PostgreSQL 生命周期下不可接受；
2. fixed process-wide trap 配置无法在 preload/fork/backend crash/restart 矩阵中闭合；
3. F2 helper 在 C1 review 中无法证明 PostgreSQL subtransaction/resource-owner/error-state 语义，或必须复制大面积危险 raw FFI 才能工作；
4. host-callback cancel 无法在不穿透 wasmtime/Rust frames 的前提下按 F5 保真传播；
5. pgrx 升级/供应链/PostgreSQL 版本适配成本超过纯 C + wasmtime-c-api patch 成本，或 `Rust + 极小 C boundary shim` 明显更可审；
6. wasmtime crate 版本策略无法与 engine fingerprint/cwasm immutable artifact 纪律闭合；
7. 新证据证明 uncaught panic/unwind 会绕过 wasmtime 关键 cleanup 或留下不可接受 residue；
8. Linux/生产平台证据与 macOS 结果发生实质性冲突；
9. wasmtime-c-api 后续版本补齐 custom limiter/component trap-kind accessor，使纯 C 落选前提失效；
10. owner 拒绝 `panic="unwind"` 作为强制 runtime invariant，或拒绝 pgrx 作为暂定 binding。

## 10. 状态声明

本文冻结的是 Z3 的语言方向裁决：**Rust + wasmtime crate 优先，pgrx binding/skeleton 暂定，纯 C + wasmtime-c-api 作为有证据的可行回退**。本文没有批准生产实现、没有修改 pgwasm 上游设计、没有完成 Z4 生命周期/epoch/cancel 裁决、没有消除 wasmtime 版本错配或 macOS trap-handler 风险，也没有把 spike 代码自动转正。
