# v26-Z3：E1 引擎实现语言 spike —— pgrx(Rust) vs 纯 C 裁决

日期：2026-12-03（同日按 Oracle 审查修订：四态单元格、骨架建不起来是否决证据不是卡住、阈值钉死） · 状态：**未开工** · 前置：Z0（工具链版本统一引用 `v26/toolchain-lock.toml`） · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §1 C1/C2（siglongjmp 约束）、§4（防火墙五规则）、§14 E1 · 路线索引：`docs/plans/v26-roadmap-index-2026-12-03.md`

**这是 spike：产出是裁决 + 证据，不是生产代码。spike 骨架不自动转正；转正须 C1 plan 显式批准。**

## §1 裁决问题

pgwasm 引擎用 pgrx（Rust）还是纯 C 扩展实现？设计稿倾向 pgrx（wasmtime 是 Rust，FFI 层最少），但**倾向不是裁决**——pgwasm §4 的防火墙纪律成本在两语言下分布完全不同：

- pgrx：wasmtime crate 原生可用；但 Rust panic 与 PG siglongjmp 的交互是双重非本地控制流叠加，pgrx 自身的 panic 处理、pg_guard 机制与我们的 F1–F5 是否兼容需要实测；
- 纯 C：错误控制流完全显式（无隐藏 unwinding）；但 wasmtime 只能经 C API（wasmtime-c）使用，API 覆盖度（ResourceLimiter/epoch/fuel 配置是否完整暴露）是未知数，且所有 Rust 侧安全保障归零。

**Oracle 裁决纪律**（路线索引 §6）：C3 错误防火墙的实施形态取决于本裁决——不得一边保留本 spike 一边把 siglongjmp 防火墙写成已选架构。

## §2 探针设计（两候选必须同题同测）

### P1 最小骨架

两个候选各自实现**最小可加载扩展**：一个 SQL 函数 `z3_probe(input bytea) returns bytea`，内部实例化一个固定 hello-world zero-import wasm 组件并调用。目的是建立「编译→加载→实例化→返回」全链路存在性，不是性能。

### P2 错误边界矩阵（本 spike 的承重部分）

| # | 探针 | 观测问题 |
|---|---|---|
| E1 | host 侧（扩展代码内）触发普通 PG ERROR（如 SPI 调非法 SQL）后 ereport | 错误能否被内层 PG_TRY/PG_CATCH 捕获转值？Rust/C 帧是否被跳过、跳过什么 |
| E2 | Rust panic（pgrx 侧）在 PG 回调内发生 | pgrx 的 panic 转 ERROR 机制是否与 wasmtime 帧共存；`panic=abort` 与 `catch_unwind` 两配置的行为差异 |
| E3 | siglongjmp 穿透 wasmtime 栈帧的构造性实验 | 复现并记录破坏形态（析构跳过/锁残留/UAF）——**预期是破坏性的，目的是证实 C1 约束的真实形状而非侥幸** |
| E4 | 连续 **N=100** 轮 ERROR/trap/cancel 后 | backend 是否存活——判定阈值钉死：每轮后执行一次校验查询成功；残留判定：`pg_stat_activity` 无悬挂子事务/锁，会话内存上下文大小回到基线 ±10%（基线与观测方法写入 plan 附录，不允许「看着没问题」） |
| E5 | F2 模式实现原型：内部子事务 + PG_TRY/CATCH + 错误转值 | 两候选各自实现该模式的最小可行形状，比较代码复杂度与可评审性 |

### P3 wasmtime 接入面取证

- pgrx 侧：wasmtime crate 的 fuel/ResourceLimiter/epoch/Store 配置完整可用性清单；
- 纯 C 侧：wasmtime-c-api 对上述每项的覆盖情况，缺失项列表；
- 两侧：`dlopen` 依赖、加载路径、PG 扩展二进制分发形态差异。

## §3 里程碑与 gate

### M1：骨架存在性

| Gate | 内容 | 通过条件 |
|---|---|---|
| pgrx 骨架 | scratch PG 内 CREATE EXTENSION + z3_probe 调用返回正确字节 | pass/fail 四态记录 |
| 纯 C 骨架 | 同上 | pass/fail 四态记录 |

**四态纪律（Oracle 审查承重修复）**：单元格四态 pass / fail / not-applicable（有证据）/ missing。**骨架建不起来是 fail——有效的否决证据，不是 spike 卡住**：若 wasmtime-c-api 覆盖缺失或 pgrx 构建链断裂导致候选连 M1 都无法完成，如实记录 fail + 阻断证据（错误日志、缺失 API 清单），该候选以可复现证据被否决，M2 对应行标 not-applicable 并引用 M1 的阻断证据。只有 missing（没跑、没记录）才算 gate 未过。

### M2：错误矩阵

| Gate | 内容 | 通过条件 |
|---|---|---|
| E1–E5 全矩阵两候选 | 每格四态记录（命令、输出、结论），破坏性行为如实记录不得粉饰；被 M1 否决候选的行标 not-applicable 并引用阻断证据 | **无 missing 格**；fail 格可进 M3 作否决依据 |

### M3：裁决成文

| Gate | 内容 | 通过条件 |
|---|---|---|
| `v26/designs/engine-language-decision-v1.md` | 裁决 + 证据矩阵 + 选定语言下 F1–F5 的实现义务清单 + 未选语言的否决理由 | 文档冻结 |
| Z4 载具移交 | 选定骨架作为 Z4 epoch spike 的探针载具移交（含构建脚本） | Z4 可复用 |

## §4 关键纪律

1. **E3 是破坏性实验**：在一次性 scratch PG 实例中运行，崩溃是预期结果之一；不得在有任何数据的实例上跑。
2. 两候选的探针代码放 `v26/z3/`，目录自包含；选定方的骨架**不自动成为 C1 的基础**——C1 按 pgwasm §15.5 仓中仓纪律重建，spike 代码只作参考。
3. 任何「文档说应该可以」在实测失败面前不算数；反过来，实测通过也只在本机本版本成立——数字与结论都必须附 PG 版本、pgrx 版本、wasmtime 版本、编译选项（一律引用 `v26/toolchain-lock.toml`，不在本 plan 自封版本）。
4. 若两候选都在 E2/E4 暴露不可接受行为，**停止并上报**——这可能推翻整个库内执行路线（r2 §18 Q2 的前置证据），不得硬选一个继续。

## §5 停止条件

- wasmtime-c-api 对 fuel/ResourceLimiter/epoch 的覆盖缺失导致纯 C 路线必须自制 FFI 补丁 → 该路线成本如实登记，不得隐瞒后比较。
- pgrx 的 panic 机制与 F4「唯一 outer boundary」结构性冲突（无法保证内部层级不直接 ereport）→ 如实登记，这可以是决定性证据。
