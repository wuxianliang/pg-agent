# v26 W3 · 错误防火墙与预算 Deep Plan（RepoPrompt 本地版）

日期：2026-12-05 · 状态：**Deep Plan / 待 Orchestrate** · 性质：spike-grade 验证计划，**不是生产实现或生产启用批准**

权威输入限于：`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`；`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` §3.3/§3.7 W3/§3.9 W3；`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §4/§5/§10；`v26/designs/epoch-interrupt-decision-v1.md` §0.1；`v26/contracts/schema/logical-schemas-v2.md` §4.1/§6；以及 `v26/w2/README.md` 与 DEV-W2-9 的交接缺口。本文不修改这些权威输入。

---

## 0. 执行摘要

W3 要在 scratch PostgreSQL/pgrx 环境中证明或否定：guest trap、受保护普通 PG ERROR、cancel/statement timeout、fuel 耗尽与预算超帽不会穿透 wasmtime/Rust 栈帧、不会被误分类为可吞噬 outcome、不会在 backend 中留下锁/xid/xmin/子事务/活跃调用资源，并且失败后的同一进程与同一连接可以执行下一请求。

本计划把两类事实严格分开：

1. **W3 可以构造的 spike 事实**：test-only fault surface、受控 zero-import/最小 host-boundary 探针、backend-local 观测事件、四维存活探针、预算 fail-closed 矩阵。
2. **W3 不能关闭的生产事实**：普通 PG ERROR 的生产实际入口、PG memory context/RSS 的生产阈值、hard wall-clock、生产 epoch enablement、host import/capability 生产语义、nested/reentry、in-backend threaded worker fibers、FATAL/崩溃矩阵。它们必须显式记 `missing` 或 `待实测`，不得用 spike green 冒充。

**Done when**：`uv run --frozen python v26/w3/run_checks.py` exit 0，stdout 末尾 `RESULT PASS`；trap、受保护普通 PG ERROR、显式 cancel、statement timeout 四类循环各有 `N=30` 个 valid iterations；所有超帽构造要么在正确阶段 fail-closed，要么按本计划预登记为 `missing`/`待实测`；证据逐 iteration 落盘；README、conformance matrix、deviation ledger 与 W7 handoff 均已更新。

---

## 1. 范围与不授权边界

### 1.1 范围内

1. 错误防火墙：
   - guest trap；
   - 在 W3 spike-only 受保护边界内构造的普通 PG ERROR；
   - 外层 SQL ERROR / 外层 abort 的分离对照；
   - 显式 cancel 与 statement timeout 的 F5 传播；
   - prior cancel 与 epoch/fuel trap 的分类优先级。
2. 资源与预算：
   - mandatory fuel、fuel 耗尽；
   - `wall_clock_deadline` 的 coarse/nondeterministic/best-effort epoch 语义；
   - 输入、输出、序列化、guest memory/table、compile/instantiation、host SQL、嵌套深度等预算帽的适用性判定与 fail-closed 测试；
   - 进程 RSS 与 PG memory context 的观测性采样。
3. 存活四维：进程、连接、残留、下一请求。
4. scratch-only pgrx executor、harness、fault catalog、证据比较器与 W7 机器可读交接。

### 1.2 明确不授权

本目录、证据与 gate green **不授权**以下任何事项：

1. 生产实现、生产启用、合同升版或修改 `v26/contracts/**` / `v26/designs/**`。
2. 声称 `wall_clock_deadline` 是 hard wall-clock guarantee；库内机制只允许 coarse、nondeterministic、best-effort epoch interruption。
3. 声称 backend-local epoch ticker 已获生产启用批准；它只是 P0 设计方向，生产补证 gate 仍开放。
4. 开放生产 host import/capability、resource transfer、host handle、跨 instance handle；W3 如使用 test-only host-boundary 探针，仅用于错误防火墙，不外推生产语义。
5. 开放或验证 nested/reentry、in-backend threaded worker fibers；两者 P0 保持关闭。
6. 覆盖 FATAL、postmaster/backend crash、postmaster restart、SIGTERM/fast-shutdown、`pg_terminate_backend`、多 backend epoch+fuel 承重矩阵、target-platform/release matrix；这些属于后续补证或 W8，不由 W3 green 关闭。
7. 把 Z4 probe-local SQLSTATE `53000` 或 probe class `budget_exhausted_epoch`/`budget_exhausted_fuel` 当作生产合同。
8. 把 W2 spike-local runtime manifest、store-owned teardown、zero-import freshness、fixture approval 或 external-ref resolver 结论继承为生产事实。
9. 修改 `v26/z*/**`、根 `pyproject.toml`/`uv.lock`、既有 plan 文档；禁止联网安装依赖；Python 一律 `uv run --frozen`。
10. 在有打开数据库事务时写证据文件或做其他外部 IO。证据文件只由 harness 在相应数据库事务外写入。

---

## 2. 权威语义冻结

### 2.1 防火墙规则

以下来自 pgwasm 引擎 §4，是 W3 验收语义：

- **F1**：PostgreSQL `longjmp` 永远不得穿透 wasmtime/Rust 栈帧；所有可能 PG-errexit 的操作只能在受控边界内。
- **F2**：host import/宿主侧受保护操作采用内部子事务 + `PG_TRY`/`PG_CATCH`；错误复制到稳定内存并转普通返回值或陷阱码穿过 WASM 边界；只有引擎最外层 SQL 可见入口允许 `ereport`。
- **F3**：禁止依赖 Rust 析构做 PG 资源清理；快照、子事务、pin 等 PG 侧资源必须由显式状态机在 `PG_CATCH` 路径回收。
- **F4**：引擎入口全路径有唯一 outer boundary；内部层级不得直接 `ereport`。
- **F5**：`QUERY_CANCELED`、statement timeout、FATAL、postmaster/backend 退出信号和外层事务 abort 不是普通 guest 业务错误；只能在最窄 C 边界内暂时捕获以清理，随后必须由最外层重抛或使外层事务失败，不得包装成 guest/父步可吞噬 outcome error。

### 2.2 预算与 epoch

以下来自 pgwasm §5、epoch owner resolution §0.1 与 logical schema §4.1：

- `fuel_limit` 强制必填，是库内唯一 deterministic in-guest operator-cost/work bound；epoch 不替代 fuel。
- 普通库内执行中的 `wall_clock_deadline` 仅表示 continuous zero-import guest execution 的 coarse、nondeterministic、best-effort epoch interruption。
- deadline 必须是 finite timestamptz instant；按 floor 方向换算为 epoch tick budget，禁止 ceil；`infinity`/`-infinity` 在库内执行下 fail closed/调用无效，除非未来合同升版明确其他语义。
- epoch 不覆盖 host import/host call 阻塞、编译、实例化、序列化、embedder/native heap；这些资源必须另有预算与 interrupt-safe 设计。
- 要求 hard wall-clock 的调用不得由库内执行承接；当前不存在经独立验收的 external executor，因此唯一合规行为是拒绝。
- PostgreSQL cancellation 只能在 wasmtime interruption point 或 host boundary 后被 backend 观察；prior cancel 与 epoch/fuel trap 同时出现时，`57014` 优先于 budget classification。

### 2.3 `typed_error` 闭集

机器检查只允许以下枚举值：`budget_exhausted`、`guest_trap`、`business_error`、`host_sql_error`、`load_rejected`、`authorization_denied`、`capacity_denied`。

`QUERY_CANCELED`、statement timeout、FATAL、postmaster/backend 退出信号、外层 PG ERROR 与外层 abort **不是** typed error 枚举值。`parent_may_swallow=true` 不表示自动隐藏失败、自动重试或免除诊断 receipt/失败标记义务。

---

## 3. 目标、非目标与执行索引

### 3.1 目标

1. 构造可重复、可审计的 W3 spike fault surface。
2. 用机器证据回答 W1 §3.9 W3 四问：注入点、轮数与采样点、适用预算帽、cancel 可见性和优先级。
3. 产出 W7 可消费的最小交接：哪些错误/预算语义已被 spike 证据支撑，哪些仍禁止依赖。

### 3.2 非目标

不实现生产 runtime，不关闭生产 memory/RSS 阈值，不设计 external executor，不做崩溃矩阵，不做多 backend 并发 epoch 承重矩阵，不开放嵌套或线程化 fiber。

### 3.3 Work items

| WI | 目标 | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| WI1 | harness/evidence 骨架 | 可启动 scratch PG、target/observer 双连接、写空 schema-valid evidence、gate 能以红态运行 | `v26/w3/harness/**`、`v26/w3/run_checks.py` | 无 | M |
| WI2 | executor 观测与预算边界 | test-only SQL surface、事件环、预算验证、fresh Store/Instance 观测可用；不声称生产语义 | `v26/w3/pgrx/**` | WI1 接口冻结 | L |
| WI3 | fault artifacts/catalog | trap/fuel/budget probes、fault catalog、test-only host-boundary 探针源码与 digest 固定 | `v26/w3/injectors/**` | WI1 fault schema | M |
| WI4 | deterministic fault matrix | trap、protected PG ERROR、fuel exhaustion、非竞态预算帽矩阵可机器比较 | `v26/w3/harness/**`、`v26/w3/pgrx/**`、`v26/w3/injectors/**` | WI2+WI3 | L |
| WI5 | cancel/timeout matrix | 显式 cancel、statement timeout、overlap/priority 证据或显式 missing | 同上 | WI4 + 事件环 | L |
| WI6 | gate、收尾与 W7 handoff | `run_checks.py` 绿或按停止条件红；README/matrix/ledger/handoff 更新 | `v26/w3/README.md`、`docs/reviews/v26-w3-*`、`v26/w3/handoff/**` | WI1–WI5 | M |

---

## 4. 三条 lane 与路径所有权

所有权在 Orchestrate 开始前冻结。任何 cross-lane 修改必须经过协调者确认并写入 deviation ledger。

| 物理路径 | lane | 内容 | 所有权 |
|---|---|---|---|
| `v26/w3/injectors/**` | A | fault catalog、fault spec schema、trap/fuel/budget probe component source/artifacts、cancel/timeout 注入参数 | Lane A 独占 |
| `v26/w3/pgrx/**` | B | spike pgrx executor、test-only protected boundary、预算验证/计量、事件环、backend-local observability SQL | Lane B 独占 |
| `v26/w3/harness/**` | C | scratch PostgreSQL driver、target/observer、采样器、comparator、evidence writer、summary | Lane C 独占 |
| `v26/w3/run_checks.py` | C | 唯一 authoritative gate 入口 | Lane C 独占 |
| `v26/w3/evidence/**` | 运行产物 | 逐 case/iteration JSON 与 summary | 只能由 gate 运行写入 |
| `v26/w3/handoff/**` | 运行产物 | W7 机器可读交接 | 只能由 gate 运行写入 |
| `v26/w3/README.md` | 协调者 | 运行方式、证据索引、missing 清单、lane 小节 | 协调者主干；lane 只追加各自小节 |

接口纪律：

1. Lane A 不直接写 executor Rust 或 harness comparator。
2. Lane B 不修改 probe artifact bytes 或 fault catalog；只能按 catalog digest 装载。
3. Lane C 不修改 executor/probe，只消费冻结接口并独立比较。
4. 协调者拥有 README 主干、conformance matrix、deviation ledger 和最终 handoff 判定。
5. 不复用或改写 `v26/w2/evidence/**`；W2 只作语义与接口先例。

---

## 5. Spike-only 执行面与必须先实现的观测接口

以下接口是**本计划冻结的设计目标，尚不声称为既有事实**。Orchestrate 若无法实现任一项，对应 evidence cell 记 `missing`，不得伪造。

### 5.1 执行入口

Lane B 提供 spike-only SQL 入口，形状可在 W2 `w2_execute_step` 基础上扩展：

```sql
w3_execute_step(
  artifact_digest text,
  execution_id text,
  attempt integer,
  step_label text,
  abi_version text,
  input bytea,
  budget_context jsonb,
  fault_spec jsonb
) returns jsonb
```

约束：

1. `fault_spec` 必须是 closed schema；未识别字段、多个同时启用的 fault、未知 fault kind 均在 admission 阶段拒绝。
2. 成功控制路径必须使用 zero-import probe。错误防火墙需要的 host-boundary 探针若实现为 test-only import/callback，必须在 catalog 中显式标记 `spike_only=true`、不得登记为生产 capability。
3. 每次执行使用 fresh Store/Instance；返回或事件必须含可比较的 `store_id`/`instance_id` 或明确说明 wasmtime 44 无独立 instance deallocation API 的 spike-local 映射。
4. `budget_context` 必须包含 pgwasm §5 列出的 13 个字段；缺 fuel 或非 finite fuel 在 admission 阶段关闭执行。
5. 返回通道在 outer SQL ERROR/cancel 时不可用，因此不能作为唯一证据通道。

### 5.2 backend-local 证据事件环

Lane B 必须尝试实现 bounded backend-local event ring，用同一连接在错误恢复后通过 test-only SQL 读取并清除，例如 `w3_debug_take_events()`。它用于解决 outer SQL ERROR/cancel 发生时 `w3_execute_step` 无返回值的证据缺口。

要求：

1. 事件只能来自当前 backend；ring 有明确容量、序列号、ownership 与显式清理；不得依赖 Rust 析构释放 PG 资源。
2. 若使用 PG memory context、静态 Rust 内存或其他机制，必须在 README/deviation ledger 写明内存所有权、清理路径与失败风险；无法证明安全时对应 causal-event cells 记 `missing`。
3. 事件 ring 是 spike 观测面，不是 production audit channel；不得外推为生产后端退出 hook 或审计设计。
4. 成功路径也必须通过同一事件通道记录，以证明事件环本身不会在无错误时残留。

最低事件集：

```text
admission_begin, admission_end, budget_validated,
artifact_validated, compile_begin, compile_end,
instantiate_begin, instantiate_end,
fuel_armed, epoch_deadline_armed,
guest_entered, fault_armed, fault_hit,
host_boundary_enter, pg_try_enter, subxact_begin,
sqlstate_captured, pg_catch_enter, subxact_rollback_begin,
subxact_rollback_end, stable_error_copy_end,
trap_observed, cancel_pending_observed, classification,
instance_drop_begin, store_drop_begin, instance_drop_end, store_drop_end
```

若某事件在特定 case 不适用，必须显式 `not-applicable` 并给出合同/设计依据；不得静默缺席。

### 5.3 存活观测 SQL/外部探针

Lane B/C 共同实现但分别拥有：

- Lane B test-only executor 内部观测：子事务深度、活跃 Store/调用资源、事件环长度、可选 PG memory context inventory。
- Lane C harness 外部观测：`pg_backend_pid()`、`pg_stat_activity`、`pg_locks`、进程存在性、RSS、target/observer 时间戳。
- 若 PG memory context inventory 无法用安全 pinned 接口实现，只记录外部 RSS 与 executor 资源；memory-context assertion 记 `missing`。

---

## 6. 故障注入点绑定表

下表是 W3 的核心合同。`注入点`列描述 spike 可构造面；若该面对应的生产入口未关闭，在 `生产外推`列显式标 `missing`。

| ID | 故障 | 注入点（W3 spike binding） | 命中确认 | 期望外层分类 | 生产外推 |
|---|---|---|---|---|---|
| INJ-TRAP | guest trap | Lane A `trap` probe 在已建立测试资源/写入私有 marker 后执行 trap 指令；由 `w3_execute_step` 调用，`fault_spec.kind='guest_trap'` | 事件因果序含 `guest_entered → fault_armed → fault_hit → trap_observed`；无 output bytes；teardown 事件完整 | typed `guest_trap`；不得变成 raw PG ERROR；实例不得复用 | zero-import guest trap 分类可支撑；生产全 ABI 外推不适用 |
| INJ-PGERR-PROTECTED | 受保护普通 PG ERROR | Lane B spike-only protected host boundary：guest 触发或 executor 在 engine active 框架内调用 test-only host boundary；内部子事务 + `PG_TRY`/`PG_CATCH` 中执行确定性 SPI 错误（如唯一冲突/类型错误） | 事件含 `guest_entered`（若使用 guest-triggered probe）、`host_boundary_enter → pg_try_enter → subxact_begin → sqlstate_captured → pg_catch_enter → subxact_rollback_end → stable_error_copy_end`；源 SQLSTATE 保留 | typed `host_sql_error`；普通失败可回滚局部状态并写允许的诊断事实；不得成为 `57014` 或 budget 类 | **生产实际入口 missing**；本行只证明 spike 受控边界 |
| INJ-PGERR-OUTER | 外层 SQL ERROR / abort | test-only fault 在唯一 outer boundary 完成清理后触发 raw outer error；另可用显式事务中的普通 SQL error 做对照 | target 客户端收到 raw SQLSTATE；事件/资源清理只取错误前已稳定复制部分；显式事务进入 failed transaction 后先 `ROLLBACK` | raw PG ERROR / outer abort；不是 typed outcome；零授权事实残留 | 生产入口与诊断 receipt 形状 missing |
| INJ-CANCEL | 显式 cancel | 独立 observer/canceler 连接对 target `pg_backend_pid()` 调用 `pg_cancel_backend`；仅在 target 已进入执行窗口后发送 | 发送方记录请求/返回值；backend 侧必须有 `cancel_pending_observed` 或等价可见事件；post-hoc 因果序证明 cancel 在 `guest_entered` 后、final classification 前被观察；target SQLSTATE `57014` | F5 raw `QUERY_CANCELED`/SQLSTATE `57014`；不得包装为 typed outcome 或 `budget_exhausted`；不得出现取消后的 guest output | backend-visible pending-cancel 观测机制未实现前为 `missing` |
| INJ-STMT-TIMEOUT | statement timeout | target session 设置受控 `statement_timeout` 后调用长运行 probe；无显式 canceler | 证据记录 timeout 设置、target 活跃窗口、无外部 cancel 请求、SQLSTATE `57014`；若错误文本可用于区分来源，只作辅助不作唯一证明 | 同 F5 raw `57014`；不得成为可吞噬 typed outcome | PostgreSQL 是否暴露机器可分辨 interrupt source `待实测`；不能区分时 source-specific cell missing |
| INJ-FUEL | fuel 耗尽 | zero-import loop probe，`fuel_limit` 设为有限小值，no prior cancel | `fuel_armed` 记录 exact limit；`trap_observed`/metering metadata 表明 fuel exhaustion；`fuel_consumed` 与实际计量落盘；精确等值语义 `待实测` | typed `budget_exhausted`；若有 prior cancel 则必须改为 raw `57014` 优先 | 生产 SQLSTATE/错误映射仍待 C4/后续升版 |
| INJ-BUDGET-CAP | 预算超帽 | 对每个适用帽用合法输入但把对应帽设为低于确定性所需量；分别在 admission、compile、instantiation、guest execution、host SQL、output/serialization 阶段触发 | evidence 记录 declared cap、actual measurement、measurement unit、first failing stage、`guest_entered` 状态与 fail-closed 结果 | 超帽执行为 typed `budget_exhausted` 并 fail-closed；admission 形状非法时只要求关闭执行，精确 typed/receipt 资格若合同未明则 `missing` | host SQL 生产适用性、compile/instantiation 超时确定性与 memory/RSS 阈值均不得外推 |

### 6.1 cancel/timeout overlap 构造

1. **cancel-before-budget**：长运行 probe 的 fuel/deadline 预算足以保持执行窗口；确认 active/guest-entered 后 cancel。期望永远是 `57014`。
2. **cancel-overlap-fuel/epoch**：Lane B 可尝试实现 test-only classification barrier，使 trap 后、classification 前有受控窗口供 cancel 到达；barrier 机制必须 interrupt-safe 并在 README 说明。若不能安全构造，`overlap_priority` cell 记 `missing`，不得用普通竞速成功一次冒充证明。
3. **statement-timeout-overlap**：timeout 与 fuel/epoch trap 近似同时发生时同样要求 `57014` 优先；无法制造可验证重叠则记 `missing`。
4. 只记录 `pg_cancel_backend` 发送成功不算 backend 已观察 cancel。

---

## 7. 预算帽适用性矩阵

`budget_context` 13 字段来自 pgwasm §5： `wall_clock_deadline`、`fuel_limit`、`guest_memory_limit`、`table_limit`、`host_sql_time_limit`、`host_sql_row_limit`、`host_sql_bytes_limit`、`input_bytes_limit`、`output_bytes_limit`、`compile_time_limit`、`instantiation_time_limit`、`serialization_bytes_limit`、`max_nesting_depth`。

| 字段 | W3 适用性 | 构造方式 | 期望 | 状态约束 |
|---|---|---|---|---|
| `wall_clock_deadline` | 适用，受 epoch 启用状态影响 | finite deadline + floor tick budget + armed fuel；无效/infinity 输入单独构造 | coarse/best-effort；无效输入 fail closed；不得称 hard upper bound | tick 换算、drift 与迟到分布 `待实测` |
| `fuel_limit` | 强制适用 | 缺失、非 finite、过小正值三类 | 缺失/非 finite admission fail-closed；过小导致 typed `budget_exhausted` | exact consumed 等值 `待实测` |
| `guest_memory_limit` | 适用 | memory-growing probe 超过正值帽 | ResourceLimiter/实例硬顶拒绝，typed `budget_exhausted` | native heap 不被 ResourceLimiter 覆盖，另记 |
| `table_limit` | 适用 | table-growing probe 超过正值帽 | 同上 | 若 component ABI 构造失败则 `missing` |
| `host_sql_time_limit` | 仅 test-only host boundary 适用 | spike host boundary 执行受控耗时 SPI | 超限 fail-closed/typed `budget_exhausted` | 生产 host SQL 语义 missing |
| `host_sql_row_limit` | 仅 test-only host boundary 适用 | 受控 `generate_series` 行数超过帽 | 同上 | 同上 |
| `host_sql_bytes_limit` | 仅 test-only host boundary 适用 | 受控返回字节超过帽 | 同上 | 同上 |
| `input_bytes_limit` | 适用 | input bytea 比帽多 1 byte | admission/deserialization fail-closed，无 guest entry | 精确 typed 若合同未明记 missing |
| `output_bytes_limit` | 适用 | probe 输出比帽多 1 byte | output encode fail-closed；不得借 receipt/query log 绕过 | receipt 资格按实际阶段记录 |
| `compile_time_limit` | 适用但难以 deterministic | 正值极小帽 +固定 artifact；如不可稳定命中则尝试受控编译器垫片 | compile 阶段 fail-closed，不阻塞 backend | 确定性构造 `待实测` |
| `instantiation_time_limit` | 适用但难以 deterministic | 正值极小帽 + 固定 component；或受控 instantiation 垫片 | instantiation 阶段 fail-closed | 确定性构造 `待实测` |
| `serialization_bytes_limit` | 适用 | canonical serialization 尺寸超过帽 | serialization 阶段 fail-closed | 编码 preimage 属后续生产 vectors，不在 W3 关闭 |
| `max_nesting_depth` | 生产 nested/reentry P0 关闭 | 不构造真实嵌套；只验证 admission/能力面拒绝嵌套请求（若请求形状存在） | 嵌套能力关闭 | 若无机器可表达嵌套请求，`not-applicable` 并引用 P0 关闭 |

进程总量/backend RSS/活跃实例/排队调用帽在 pgwasm §5 中被列为治理项，但当前没有生产阈值。W3 只采集 RSS 与活跃调用资源，不得发明生产 cap。

---

## 8. 存活四维探针

每一 valid iteration 都必须有以下四维证据。任一硬性 cell 不能观测时按 `missing` 记录；不得用其他维度替代。

### 8.1 进程

- target 调用前读 `pg_backend_pid()`。
- observer 记录 `pg_stat_activity.backend_start`、state 与 query 快照。
- 外部观察器记录 PID 存在性与进程退出/替换迹象。
- 期望：注入后仍为同一活进程，PID 与 backend_start 匹配，无异常退出。

### 8.2 连接

- target 固定客户端会话，禁用自动重连。
- 记录连接错误、事务状态、恢复操作，再在恢复后读 `pg_backend_pid()`。
- 显式事务若进入 failed transaction，先按协议 `ROLLBACK`，再验证原连接。
- 期望：原物理连接保持并仍映射原 backend。若驱动重连成功，可另记恢复事实，但原连接断言仍失败。

### 8.3 残留

observer 比对：

- `pg_stat_activity.state`、`xact_start`、`backend_xid`、`backend_xmin`；
- 目标 PID 在 `pg_locks` 中本轮新增且应释放的锁。

target/内部探针在等价采样点记录：

- 子事务深度；
- 活跃 Store、instance/call resource、事件环占用；
- PG memory context inventory（若可实现）；
- PG 写集/receipt/effect 差量。

外部观察器记录 RSS。

硬性期望：无本轮新增且应释放的锁、xid/xmin、子事务或活跃调用资源；PG 行符合 failure-commit 或 abort。memory/RSS 生产阈值为 `missing`；W3 只能报告 warm baseline、差值与跨轮趋势，不得把无增长叙述成生产内存安全证明。

### 8.4 下一请求

在原连接依次执行：

1. `SELECT 1`，期望返回 `1`；
2. 固定已知成功 zero-import `execute_step`，期望输出匹配；
3. 比较新执行的 `store_id`/`instance_id` 与失败 attempt，不得复用；
4. 比较允许的 receipt/effect 差量准确；不得出现失败 attempt 的未授权效果。

---

## 9. N、valid iteration 与采样点

### 9.1 N 冻结

- warmup：`W=3` 次成功控制执行，不计入 N，用于预热编译/实例化和建立 warm baseline。
- valid iterations：`N=30`，分别适用于：
  - trap 循环；
  - 受保护普通 PG ERROR 循环；
  - 显式 cancel 循环；
  - statement timeout 循环。
- fuel exhaustion 与非竞态预算超帽：每个构造至少 `M=3` 次 valid repetition；若某预算构造是 deterministic admission rejection，1 次 valid hit 加 2 次重复确认即可。
- cancel/timeout overlap：最多 `R=10` 次有记录尝试；只有命中预定义重叠条件的 attempt 可计入 pass。若 10 次仍无法构造可验证重叠，`overlap_priority` 记 `missing`，不得继续无限重试。

选择 `N=30` 的理由：足以暴露跨轮残留趋势和偶发清理遗漏，同时保持本地 scratch gate 可运行；它不是统计生产可信度证明。

### 9.2 valid/invalid 规则

1. valid iteration 必须满足 `injection.hit_confirmed=true` 或 hit confirmation cell 已按本计划显式 `missing`。
2. trap/PG ERROR/fuel 这类 deterministic fault 未命中不是可重试 noise；按实现失败处理。
3. cancel/timeout 若因发送早于 guest entry 而未命中，可作为 invalid timing attempt；每类最多 5 次 invalid timing attempt，超过后相关 hit-confirmation cell 记 `missing` 或 fail，取决于是观测缺失还是语义失败。
4. invalid attempt 的原始 JSON 仍保留，不得覆盖或删除。
5. 不允许通过修改 fault 参数追逐单次绿；参数变更必须写入 deviation ledger 并重跑完整 gate。

### 9.3 采样点

所有时间同时记录 harness monotonic ns 与数据库可见时间（若可获得）。采样点命名固定：

| 采样点 | 位置 | 内容 |
|---|---|---|
| `S_WARM` | warmup 完成后、首轮前 | 进程/连接/锁/xid/xmin/内存/RSS/活跃资源 warm baseline |
| `S_PRE` | 每 iteration 调用前 | 同 warm baseline，另存前一轮 next-request 清理状态 |
| `S_ARMED` | admission/budget/fault arming 后 | 由事件环 post-hoc 提供；budget declared values |
| `S_DURING` | cancel/timeout 窗口 | observer 对 active state、PID、RSS 的轮询序列；记录 cancel send/timeout deadline |
| `S_POST_ERROR` | target 调用返回/报错后、恢复前 | observer/target 可读状态、事件环 snapshot、SQLSTATE/typed classification |
| `S_POST_RECOVERY` | 必要 `ROLLBACK` 或清理后 | 锁/xid/xmin/子事务/活跃资源/事件环清理状态 |
| `S_NEXT` | `SELECT 1` 与成功 execute_step 后 | 下一请求输出、fresh identity、receipt/effect delta |
| `S_FINAL` | N 轮完成后 | 汇总趋势、最大 RSS delta、memory context inventory 差、事件环泄漏 |

cancel/timeout observer 轮询建议 20ms 间隔、单轮最长 2s；该值是 spike 调度参数，不是 wall-clock guarantee。

---

## 10. Case 矩阵

| case | 向量 | 循环/次数 | 必需 cells | 可接受 missing |
|---|---|---:|---|---|
| W3-01 | guest trap | N=30 | hit、`guest_trap`、四维、fresh instance、无未授权效果 | 无 |
| W3-02A | protected ordinary PG ERROR | N=30 | hit、`host_sql_error`、SQLSTATE 保留、子事务回滚、四维 | 生产实际入口另行 missing，不阻塞 spike cell |
| W3-02B | outer SQL ERROR / abort | N=30 | raw error、非 typed outcome、清理后重抛/abort、零授权事实残留 | 诊断 receipt 生产形状 missing |
| W3-03A | explicit cancel | N=30 | backend-visible cancel、`57014`、非 swallowable、四维 | pending-cancel 观测若无法实现则预登记 missing |
| W3-03B | statement timeout | N=30 | timeout-controlled hit、`57014`、非 swallowable、四维 | interrupt source 机器区分待实测 |
| W3-03C | cancel overlap fuel/epoch | 最多 R=10 | 可验证重叠、`57014` 优先、无 budget misclassification | 无法构造重叠则 overlap cell missing |
| W3-04A | fuel missing/nonfinite | 3 | admission fail-closed、无 guest entry | 精确 typed/receipt 资格若合同未明 |
| W3-04B | fuel exhaustion | 3 | hit、`budget_exhausted`、四维、fresh instance | exact consumed equality 待实测 |
| W3-04C | deadline invalid/hard-wall-clock request | 3 per construct | invalid finite/infinity reject；hard request reject | hard-wall-clock 请求编码若不存在则 missing |
| W3-04D | memory/table/input/output/serialization caps | 每帽 3 | correct failing stage、`budget_exhausted`、无未授权效果 | table probe 若 ABI 构造失败 |
| W3-04E | compile/instantiation caps | 每帽 3 | correct failing stage、backend 不阻塞 | deterministic 构造待实测/缺则 missing |
| W3-04F | host SQL time/rows/bytes caps | 每帽 3 | correct failing stage、test-only boundary、`budget_exhausted` | 生产 host SQL 适用性 missing |
| W3-04G | max nesting depth | 若可表达则 3 | nested/reentry closed | 无机器请求形状则 not-applicable |
| W3-05 | memory/RSS observation | 贯穿全部循环 | warm baseline、逐轮 RSS/context 数据、趋势报告 | 数值阈值与生产断言 missing |

`pass/fail/not-applicable/missing` 四态必须逐 cell 机器记录。`not-applicable` 必须引用本计划或权威输入的明确关闭依据；不能用 `not-applicable` 顶替必跑项。

---

## 11. 证据 schema

每次运行写：

```text
v26/w3/evidence/<run-id>/<case-id>/<iteration-or-attempt>.json
v26/w3/evidence/<run-id>/summary.json
v26/w3/handoff/w3-to-w7.json
```

逐 iteration JSON 的必填逻辑形状如下（字段可扩展，不得省略必填键）：

```json
{
  "schema_version": "w3-evidence-v1",
  "run_id": "string",
  "case_id": "string",
  "iteration": 0,
  "attempt_kind": "valid|invalid_timing|repair_rerun",
  "vector": "trap|protected_pg_error|outer_pg_error|cancel|statement_timeout|fuel_exhaustion|budget_cap|observation",
  "artifact": {
    "artifact_digest": "string",
    "component_sha256": "string",
    "abi_version": "string",
    "spike_only": true
  },
  "fault_spec_digest": "string",
  "injection": {
    "kind": "string",
    "binding": "string",
    "armed_at_event_seq": 0,
    "hit_confirmed": false,
    "hit_evidence_event_seq": [],
    "invalid_reason": null
  },
  "classification": {
    "outer_sqlstate": null,
    "typed_error": null,
    "parent_swallowable": null,
    "f5_rethrown_or_transaction_failed": null,
    "cancel_precedence_applied": null,
    "guest_output_after_cancel_observed": false
  },
  "budget": {
    "declared_context": {},
    "finite_deadline": null,
    "floor_tick_budget": null,
    "armed_fuel": null,
    "actual_measurements": {},
    "first_failing_stage": null,
    "fail_closed": null
  },
  "four_dimensional_survival": {
    "process": {},
    "connection": {},
    "residue": {},
    "next_request": {}
  },
  "samples": {
    "S_WARM": {},
    "S_PRE": {},
    "S_ARMED": {},
    "S_DURING": [],
    "S_POST_ERROR": {},
    "S_POST_RECOVERY": {},
    "S_NEXT": {},
    "S_FINAL": {}
  },
  "events": [],
  "pg_deltas": {
    "receipt_delta": [],
    "effect_delta": [],
    "unexpected_rows": []
  },
  "cells": [
    {
      "cell_id": "string",
      "state": "pass|fail|not-applicable|missing",
      "expected": "string",
      "observed": "string",
      "reason": "string"
    }
  ],
  "environment": {
    "os": "string",
    "arch": "string",
    "postgres_version": "string",
    "wasmtime_version": "string",
    "epoch_enabled": false
  },
  "authorization_boundary": "spike_only_not_production"
}
```

summary 必填：

```json
{
  "schema_version": "w3-summary-v1",
  "run_id": "string",
  "result": "pass|fail",
  "case_states": {},
  "cell_counts": {"pass": 0, "fail": 0, "not_applicable": 0, "missing": 0},
  "valid_iteration_counts": {},
  "invalid_attempt_counts": {},
  "preauthorized_missing": [],
  "unexpected_missing": [],
  "evidence_sha256": {},
  "authorization_boundary": "spike_only_not_production"
}
```

证据纪律：

1. 每次运行使用新 `run_id`，不得覆盖旧 evidence。
2. stdout 末尾输出 `RESULT PASS` 或 `RESULT FAIL`；exit 0 仅表示本次声明的 W3 gate 检查全绿。
3. 必需硬 cell 的 `fail` 使 gate 红。预授权 `missing` 必须列在 summary `preauthorized_missing`；任何未预授权 missing 使 gate 红。
4. 证据不得包含 secrets、provider keys、用户私钥或无关环境 dump。

---

## 12. Gate 命令、停止条件与收尾

唯一 authoritative gate：

```bash
uv run --frozen python v26/w3/run_checks.py
```

执行纪律：

1. gate 红后只允许一次修复性重跑；第二次仍红即停止后续 W 步，进入 W9 否决路径。
2. 不得用局部 smoke、单 case green 或手工观察替代 authoritative gate。
3. 不得修改权威 contracts/designs 来迁就实现；语义冲突按排程的 Oracle 裁决协议处理。
4. 若 Oracle 裁决与实测冲突，以实测为准并写 deviation ledger。
5. 收尾顺序：测试全绿或明确停止 → README → conformance matrix → deviation ledger → W7 handoff → 按仓库规则逐路径提交/推送（若 owner 当时另有本地例外则从其例外）。

建议 conformance matrix 至少逐 case/cell 覆盖 §10；deviation ledger 必须登记所有 spike-only binding、生产 missing、无效 attempt、修复次数与重跑次数。

---

## 13. Missing / 待实测登记（预授权，不得冒充关闭）

以下项即使在 W3 gate green 后也不得被引用为生产事实：

| ID | 项 | 状态 | 影响的 gate/cell |
|---|---|---|---|
| W3-MISS-01 | 普通 PG ERROR 的生产实际入口 | `missing` | W3-02A 只证明 spike-only protected boundary |
| W3-MISS-02 | PG memory context/RSS 生产阈值与容许区间 | `missing` | W3-05 只能观测，不做生产内存安全断言 |
| W3-MISS-03 | backend-visible pending cancel 的安全观测机制 | `待实测` | W3-03A/B/C 的 hit confirmation |
| W3-MISS-04 | statement timeout 与显式 cancel 的机器可分辨 interrupt source | `待实测` | W3-03B source-specific cell |
| W3-MISS-05 | hard-wall-clock 请求的机器编码/入口 | `missing` | W3-04C hard-request rejection |
| W3-MISS-06 | compile/instantiation timeout 的 deterministic 构造 | `待实测` | W3-04E |
| W3-MISS-07 | host SQL time/rows/bytes 的生产适用性与生产入口 | `missing` | W3-04F 只证明 test-only boundary |
| W3-MISS-08 | epoch ticker 生产启用与补证矩阵 | `missing` | 所有 epoch 相关证据只能是 spike/best-effort |
| W3-MISS-09 | nested/reentry、in-backend threaded worker fibers | P0 closed / 不构造 | W3-04G 仅验证关闭 |
| W3-MISS-10 | FATAL、backend crash、postmaster restart、SIGTERM/fast-shutdown、`pg_terminate_backend` | 本步 out-of-scope | 不由 W3 关闭，移交后续/补证 |
| W3-MISS-11 | native heap/OOM killer/真实内存耗尽 | `missing` | 不用 RSS 趋势外推 |
| W3-MISS-12 | 生产 SQLSTATE/typed-error metadata 精确映射（含 probe `53000` 禁用） | `missing` | typed outcome 只按 §6 闭集检查 |
| W3-MISS-13 | host import/capability/resource transfer/handle 生命周期 | `missing` | W2 freshness 不得外推到开放 import |
| W3-MISS-14 | 多 backend overlapping epoch+fuel、signal/mask hardening、ticker failure/heartbeat/join pathology/soak/load、target-platform matrix | `missing` | 不影响本 spike，但阻止生产启用叙述 |
| W3-MISS-15 | cancel 在 host import/host call 阻塞路径中的完整行为 | `待实测` | epoch 不覆盖 host；若未构造 host-blocking probe 则对应 cell missing |

---

## 14. W7 交接

W7 串行等待 W3/W5/W6。W3 给 W7 的唯一机器入口是 `v26/w3/handoff/w3-to-w7.json`，由 gate 生成，至少包含：

```json
{
  "schema_version": "w3-to-w7-v1",
  "run_id": "string",
  "summary_sha256": "string",
  "usable_zero_import_success_control": {
    "artifact_digest": "string",
    "abi_version": "string",
    "input_hash_or_spike_preimage_ref": "string"
  },
  "supported_spike_invariants": [],
  "forbidden_dependencies": [],
  "preauthorized_missing": [],
  "fresh_instance_required_after": ["guest_trap", "budget_exhausted", "outer_abort"],
  "cancel_contract": {
    "sqlstate": "57014",
    "never_swallowable_as_typed_outcome": true,
    "priority_over_budget_classification": true
  },
  "wall_clock_contract": {
    "strength": "coarse_nondeterministic_best_effort_epoch_interruption",
    "hard_wall_clock_guarantee": false,
    "fuel_mandatory": true,
    "production_epoch_enablement_approved": false
  }
}
```

W7 可以依赖的仅限：

1. 在 W3 green run 中实际 pass 的 spike invariants；
2. `57014` 不可吞噬与 cancel 优先规则；
3. fresh Store/Instance after failure 的 spike 证据；
4. 已知成功 zero-import control artifact 的坐标，用作端到端链路的健康探针。

W7 不得依赖：

1. hard wall-clock、生产 epoch enablement 或 external executor；
2. 生产 host import/capability/resource transfer；
3. 生产 memory/RSS 阈值；
4. nested/reentry 或 threaded fibers；
5. FATAL/崩溃恢复，后者属于 W8/补证范围。

---

## 15. 实施顺序与评审点

1. **冻结接口**：先写 fault spec、event schema、evidence schema；协调者确认后再并行 lane。
2. **Lane C 骨架优先**：没有 scratch target/observer、采样器与 evidence writer 时，不开始 executor 细节。
3. **Lane B/W2 借鉴但隔离**：可参考 W2 spike executor 的接口形状与 wasmtime 44 store-owned teardown 限制，但不得改写 W2 evidence，不得继承其生产结论。
4. **Lane A artifacts 固定 digest**：probe bytes、WAT/WIT source digest、构建命令、工具版本进入 fault catalog；任何变化触发全量重跑。
5. **先 deterministic，后竞态**：先让 trap/PG ERROR/fuel/预算帽稳定红绿，再进入 cancel/timeout overlap。
6. **最后校准 RSS/memory 报告**：只校准观测呈现，不把 spike-local 数字写成生产阈值。

评审点：

- Orchestrate 开始前：接口冻结评审。
- WI4 完成后：deterministic matrix 中期评审。
- gate 前：cancel 观测机制与 missing 登记表评审。
- 收尾前：逐条核对本文 §13，确认没有 missing 被写成 pass。

---

## 16. 引用定位

- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:9-21`：固定执行纪律与禁止修改面。
- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:59-67`：W3 lane、gate 要点与 W7 依赖。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:88-101`：P2 四维共同判定、budget 格与 cancel/epoch/fuel 要求。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:174-183`：W3-01..04 adversarial vectors。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:270-275`：W3 Deep Plan 必答四问。
- `v26/designs/pgwasm-1.0-engine-2026-12-03.md:68-80`：F1–F5。
- `v26/designs/pgwasm-1.0-engine-2026-12-03.md:82-119`：budget_context、资源治理、meet 与 epoch 限制。
- `v26/designs/pgwasm-1.0-engine-2026-12-03.md:239-260`：验证矩阵。
- `v26/designs/epoch-interrupt-decision-v1.md:20-47`：owner resolution、未批准项与补证 gates。
- `v26/contracts/schema/logical-schemas-v2.md:193-250`：`wall_clock_deadline` v1 强制语义。
- `v26/contracts/schema/logical-schemas-v2.md:278-310`：`typed_error` 闭集与 F5 非枚举项。
- `v26/w2/README.md:9-30`：W2 不授权边界、目录/依赖纪律。
- `v26/w2/README.md:205-218`、`v26/w2/README.md:244-252`：W2 missing 与 W3 风险交接。
- `docs/reviews/v26-w2-deviation-ledger-2026-12-05.md:19`：DEV-W2-9，cancel/timeout/FATAL/reentry/threaded fibers 未构造且不得外推。
