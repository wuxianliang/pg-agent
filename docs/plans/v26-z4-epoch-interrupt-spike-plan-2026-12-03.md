# v26-Z4：E4 epoch 中断机制 spike —— 生命周期矩阵与选择性中断裁决

日期：2026-12-03（同日按 Oracle 审查修订：S1 开放化、必测格规则、观测窗口钉死） · 状态：**未开工** · 前置：**Z3**（借用其选定骨架作探针载具）+ Z0（工具链版本统一引用 `v26/toolchain-lock.toml`） · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §5「epoch 推进的显式裁决」、§10 生命周期矩阵行、§14 E4 · 路线索引：`docs/plans/v26-roadmap-index-2026-12-03.md`

**这是 spike：产出是裁决 + 证据。pgwasm 设计明示「不得用纸面线程方案带过」——本 spike 是这句话的执行形态。**

## §1 裁决问题

guest 连续执行期间，`wall_clock_deadline` 靠什么强制生效？zero-import 组件没有 host 调用点可检查 deadline；fuel 只限指令工作量不限墙钟时间。候选：

1. **backend-local epoch ticker**：受控线程推进 engine epoch，Store 配 `epoch_deadline`；
2. **其他 watchdog**（如 host 侧计时 + 异步取消）；
3. **不用 epoch**：接受降级语义——「取消/超时延迟上界 = fuel_limit 的标定执行时间」，或把硬墙钟需求降级到外部 executor。

pgwasm §5 已写明：若启用 epoch，ticker 只能 backend-local、生命周期明确、**不调用 PG API**；未通过矩阵则 P0 不得暗地依赖 epoch，也不得声称 wall_clock_deadline 在 guest 连续执行中可强制生效。本 spike 为三个候选取证。

## §2 探针矩阵

### P1 生命周期矩阵（设计 §10 末行 + §5 裁决要求的逐项）

| # | 场景 | 观测问题 |
|---|---|---|
| L1 | shared_preload_libraries preload | engine/ticker 是否在 postmaster 初始化（答案必须是否——设计已禁 preload 初始化，验证 lazy 路径无隐藏依赖） |
| L2 | postmaster fork backend | 线程/engine 状态不跨 fork 继承的实证；fork 后首个 backend 行为 |
| L3 | backend 首载 lazy 创建 | engine/ticker 首次使用创建的开销与正确性 |
| L4 | backend 正常退出 | ticker 可 join、无死锁、无僵尸线程 |
| L5 | backend ERROR 后 | ticker/engine 状态无损，后续查询可用 |
| L6 | FATAL / backend crash | 无信号重入、无 use-after-free；postmaster 重启循环不恶化 |
| L7 | postmaster restart | 全链干净重建 |
| L8 | 并发多 backend | 各自 ticker 独立、无共享状态串扰 |
| L9 | ticker join 路径 | 退出时序无死锁（设计 §10「ticker join/退出无死锁」） |

### P2 选择性中断探针（Oracle 裁决新增承重项）

| # | 探针 | 观测问题 |
|---|---|---|
| S1 | 并发执行隔离探针（**开放式，不预设 wasmtime 实现细节**）：单 backend 内两个并发步（形态须先声明：v26 支持的嵌套形态 / host 外多 Store 探针 / 未来重入情形——三者证据效力不同，分别标注），各自携带 wall_clock_deadline | 超期一方被中断时另一方是否受影响？epoch 中断的隔离粒度到底在 Engine/Store/Instance 哪一层（**这是探针要回答的问题，不是前提**）？pgagent_wasm 应采取的资源模型（每 fiber 一 Store vs 共享 Engine）建议作为产出成文 |
| S2 | epoch trap 与 PG `CHECK_FOR_INTERRUPTS` / QUERY_CANCELED 交互 | guest 被 epoch trap 中断的错误能否按 F5 纪律正确分类？cancel 进入时 guest 正在连续执行会发生什么？**可判定结果与观测窗口钉死**：每个场景预先写明期望结果（如「cancel 后 T 秒内步终止且错误分类为 X」）与观测窗口时长，实测只对照不即兴诠释 |
| S3 | ticker 不调用 PG API 的边界实证 | ticker 线程触碰 PG 共享状态/内存上下文的最小事故形态——证实「不调用 PG API」是必须而非谨慎 |

### P3 降级语义标定（候选 3 的取证）

- 固定硬件/编译选项下，标定 fuel 与墙钟的经验比率分布；回答「fuel_limit X 对应最坏墙钟多少」能否给出有界答案；
- 该标定只作语义声明的输入，不进性能承诺。

## §3 里程碑与 gate

### M1：生命周期矩阵

| Gate | 内容 | 通过条件 |
|---|---|---|
| L1–L9 全矩阵 | 在 Z3 移交骨架上实跑，每格四态记录。**必测格清单**（L2/L4/L6/L8/L9）不得以 not-executed 交付——这五格是 ticker 生命周期的承重场景；其余格 not-executed 须附理由 | 必测格全部执行且有结论；崩溃/死锁如实记录即有效数据（fail 是否决证据不是卡住） |

### M2：中断语义矩阵

| Gate | 内容 | 通过条件 |
|---|---|---|
| S1–S3 全矩阵 | 同上 | 填满 |
| P3 标定 | fuel-墙钟比率分布数据 + 方法说明 | 成文 |

### M3：裁决成文

| Gate | 内容 | 通过条件 |
|---|---|---|
| `v26/designs/epoch-interrupt-decision-v1.md` | 三候选之一裁决 + 证据 + 选定路径的 P0 义务清单；若选「不用 epoch」，写明降级语义原话与外部 executor 降级的触发条件 | 文档冻结 |
| 合同影响评估 | wall_clock_deadline 字段在 budget_context 中的语义声明（可强制/尽力/仅外层兜底）据裁决更新 Z1b logical-schemas 并升版 | Z1b 合同升版记录 |

## §4 关键纪律

1. L6/FATAL/crash 类探针在一次性 scratch PG 实例运行，postmaster 崩溃循环是预期可能结果；不得在任何有数据实例运行。
2. 矩阵空格不算过——「没跑到」与「通过」必须严格区分，每格三态：pass/fail/not-executed。
3. 本 spike 结论直接决定 C4（预算强制）中 wall_clock_deadline 的语义强度；C4 开工前本裁决必须冻结。
4. PostgreSQL/wasmtime/pgrx/Rust 等工具链版本不在本 plan 自封；矩阵证据统一引用 `v26/toolchain-lock.toml` 的键，并附该键验证命令的实测输出摘要。

## §5 停止条件

- 三候选全部不可接受（ticker 不安全 + watchdog 无效 + 降级语义不满足产品需求）→ 停止上报：这是库内执行路线的前提级问题，回 r2 §18 Q2 评审。
- 裁决结果若变更 wall_clock_deadline 的调用方保证或执行位置（如降级到外部 executor）→ 该变更属 owner 级裁决，写明由谁批准；C4 按批准后语义验收，Z1b 合同字段注释经 roadmap §9 归口升版，不得由本 spike 直接改合同。
- S1 证实 epoch deadline 无法 per-Store 选择性中断且 wasmtime 无替代机制 → epoch 候选降权，不得隐瞒后继续。
