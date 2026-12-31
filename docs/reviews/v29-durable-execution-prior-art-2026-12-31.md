# V29 持久执行先例审查：durablegres / Absurd / DBOS / Restate / Hatchet

**日期：** 2026-12-31
**状态：** 只读研究与吸收建议；不是实现、不是 Gate、不引入依赖。
**上游：** [共同合同](../designs/v29-g8-g10-common-contract.md)、[统一路线图](../plans/v29-g8-g10-roadmap.md)、[G8 计划](../plans/v29-g8-agent-delivery.md)、[G8-S §16](../plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md#16-f73faab2-重审首版与完整矩阵)、[G10 §9](../plans/v29-native-tool-plane-2026-12-29.md)。

## 0. 结论

**没有替代品，只有分工。** 五个系统各自补一块，按"最值得参考什么"排序：

| 系统 | 最值得参考的部分 | 一句话理由 |
|---|---|---|
| **Absurd** | 执行语义：claim token、checkpoint replay、`beginStep/completeStep`、first-emit-wins 事件、停滞取消 | 与 pg-agent 的 effect 账本最同构：只要求步骤边界持久，不要求整段函数确定性 |
| **DBOS** | 并发与版本：ownership token、失去所有权后 **park 并交付已记录 outcome**、patch marker、app_version 蓝绿、恢复上限 | 直接回答"迟到的旧执行怎么办"，这是 pg-agent 目前最容易出错的地方 |
| **Restate** | 挂起与协调：无栈暂停、signal/awakeable/promise 三分、`select` 持久竞速 | G9-5"不保存 wasm 栈"和 G4 interaction 的语义参照 |
| **Hatchet** | 流与背压：topic poller、有界 listener 队列、wake + fallback；**offset 预留顺序是反例** | G8-S 已有研究，本次只补参数与负例 |
| **durablegres** | 最小参照：`tx_step` 单连接、记录时间/随机、guarantees 三列表 | 0.1 且 schema 可变，只当设计样例 |

**候选机制 11 条、只对照 3 条、明确拒绝 4 类。**

**当前裁决（2026-12-31，两轮 Oracle 复核后）：`defer-most-with-minimal-now`。** 这 11 条均**不是首版前置**：除 A5 复用、A9 部分保留、A11 只记范围外，全部后置到真实执行路径跑通、并按实际故障注入确认缺口之后。现在只做 3 项最小工作（0.5–1.5 天），见[路线图 §5](../plans/v29-g8-g10-roadmap.md#5-外部先例候选机制与持久执行增强的延期决定)。延迟的是**持久执行增强**，不是功能本身已依赖的持久事实（V25 boundary、Cordis fence/receipt、native 条件结算、G8-S 提交后读取、G9 L3 obligated lineage）。G8-A 的 `effect_lanes` 只是按 effect 的结算路由，不新增持久状态，不属延期项。B3-M（V25 父进程内 model action）是执行权威的窄扩展，也不属持久执行增强；它是新 gate，需单独裁决。这些都不改变现有 Gate 分母，也不新增第二权威。

## 1. 审查范围与证据边界

读过：

- durablegres：[README](https://github.com/Aditya-1304/durable-workflows-rs)、[design](https://github.com/Aditya-1304/durable-workflows-rs/blob/main/docs/design.md)、[guarantees](https://github.com/Aditya-1304/durable-workflows-rs/blob/main/docs/guarantees.md)、`Cargo.toml`、migrations 列表。
- Absurd：[README](https://github.com/earendil-works/absurd)、[concepts](https://github.com/earendil-works/absurd/blob/main/docs/concepts.md)、[生产复盘](https://lucumr.pocoo.org/2026/4/4/absurd-in-production/)。
- DBOS：workflow tutorial、[system tables](https://docs.dbos.dev/explanations/system-tables)、[concurrent executions](https://docs.dbos.dev/explanations/concurrent-executions)、[upgrading workflows](https://docs.dbos.dev/python/tutorials/upgrading-workflows)。
- Restate：[key concepts](https://docs.restate.dev/foundations/key-concepts)、[actions](https://docs.restate.dev/foundations/actions)。
- Hatchet：[durable tasks](https://docs.hatchet.run/v1/durable-tasks)、[durable streams](https://docs.hatchet.run/v1/durable-streams)，以及仓库既有 [Hatchet 流式研究](../plans/v29-hatchet-streaming-research-2026-12-26.md)。

**没读**：各项目源码全文、内部 DDL、benchmarks。因此下文只对"文档明确写出的语义"负责；凡是推断都写明。外部仓库未 clone，属于不可复验输入，不能当机器证据。

## 2. 执行模型对照

| 维度 | durablegres | Absurd | DBOS | Restate | Hatchet |
|---|---|---|---|---|---|
| 权威存储 | PG 表 | 单个 `absurd.sql`，每队列 `t_/r_/c_/e_/w_/i_` 表 | system DB 表 | 独立 server 的 journal + 内嵌 KV | PG + engine |
| 调度与所有权 | `SKIP LOCKED` + lease + epoch | pull + 每次 claim 新 token | 队列 + executor，`owner_xid` | invocation 由 server 代理 | 队列 + worker slots |
| 重放单元 | 函数从顶重放，step 日志命中即跳过 | checkpoint 重放，**步骤之间不要求确定性** | `operation_outputs.function_id` 顺序命中 | journal 重放 | 只在 wait/spawn 处 checkpoint |
| 幂等/围栏 | idempotency key；epoch 校验每次写 | 每 claim 新 token；token 写检查 | workflow ID + `owner_xid` + `creator_xid` | invocation idempotency key | 任务/步骤幂等键 |
| 暂停 | durable sleep、`recv` | sleep、`awaitEvent`（首 emit 胜） | sleep/recv；`suspend` 是 Enterprise | sleep、signal、awakeable、promise | sleep、event wait、evict |
| 流 | 无 | 无 | `dbos.streams`（offset + function_id） | 无内建流 | Durable Streams（Labs） |
| 版本 | `app_version` + `patched` | 无专门原语，靠迁移 | `app_version` + `patch`/蓝绿/latest 指针 | 部署版本需另查，本次未核实 | 有版本概念，细节未核实 |
| 许可 | MIT | Apache-2.0 | MIT | GitHub 标记 **NOASSERTION** | MIT |
| 成熟度 | 0.1.0，2026-12 创建，4 stars，schema 可变 | Earendil 生产使用，多语言 SDK | 1.8k stars，2024 起，企业扩展 | 4.9k stars，独立 server | 大规模使用，streams 为 Labs |

## 3. 为什么都不能替换 pg-agent

1. **第二权威。** 任何外部引擎一旦接管 run/step 生命周期，它的表就是执行真相，会和 `v29_cordis.runs/effects/attempts/events`、`v29_exec.execution_records/settle_receipts` 并行。
2. **重放模型不兼容。** Temporal/DBOS/Hatchet 要求"代码路径确定性"；pg-agent 是显式状态机 + effect 幂等，工具调用有副作用，不能靠重放整段函数。
3. **缺能力模型。** 五者都没有 install/pin/contribution、capability、RLS、WASM admission、native service——这些是 V29 的主体。
4. **运行时与语言。** durablegres 是 Rust/tokio/sqlx；pg-agent 控制面是 Python，Rust 只在 pgrx 扩展与 V25 native。
5. **关键能力在闭源层。** DBOS 的 suspend 与 auto-upgrade 属 Enterprise；Hatchet streams 是 Labs；Restate 是独立 server 且许可待确认；Absurd 没有原生版本原语。
6. **成熟度。** durablegres 处于"schema 可能变"的阶段，不能拿来做权威依赖。

## 4. 候选机制（按参考价值排序；当前均非首版前置）

| # | 来源 | 机制 | pg-agent 缺口 | 未来落点 | 验收要点 | 参考优先级 | 当前裁决 |
|---|---|---|---|---|---|---|---|
| A1 | DBOS | 写 checkpoint 的**同一事务**校验 `owner_xid`；失配则 park，等待并交付已记录 outcome | 迟到执行/ACK 丢失可能二次 settle 或直接失败 | G8-F F1；V25 late settle；G10 N3 | token 失配后零新写、零二次 receipt、只交付已提交 outcome | 高 | **拆分**：保留现有 fencing 与精确重读；新 token 与完整 park 后置 |
| A2 | Absurd | 每次 claim 发新 token；过期不等于撤销；陈旧 token 只停不重试 | 容易把"lease 过期"误当"未发送" | G8-F F1；G10 dispose | 过期未回收期间旧 token 可完成；回收后写入被拒且不重试 | 高 | **后置**；先核现有 fence 是否已足 |
| A3 | DBOS | 同一步骤记录不同结果即 nondeterminism；`patch` 插入历史标记 | 只有 pin/contract digest，没有 run 代码路径版本 | G8-F F2；G9-5 lineage | 改代码不加 patch → 明确报错而非静默错配 | 高 | **后置**（当前不要求跨版本恢复旧 run） |
| A4 | DBOS + durablegres | `app_version` + 只恢复同版本 + 蓝绿 drain + latest 指针回滚 | plugin 有 pin/upgrade，run 代码没有 | G8-F F1/F2 | 旧 run 不被新 worker 领取；升级失败可回滚 | 高 | **后置**（无蓝绿/旧 run drain 需求） |
| A5 | Absurd | `beginStep`/`completeStep` 两阶段外部调用 | "已发出但未知"缺少显式句柄 | G10 dispatch；G9-5 obligation；G8-A tool | before/after 崩溃各一向量：不重复外部写、unknown 不伪成功 | 高 | **复用 V25 既有阶段，不新建状态机** |
| A6 | DBOS + Absurd | `recovery_attempts` + 超限终态；无进展超时 | 有 debt，无 per-run 崩溃预算 | G8-F F1；operator 视图 | 连续无进展超限 → 终态；resume 才重置 | 高 | **后置**（不自动恢复则无需预算） |
| A7 | Restate | signal / awakeable / promise 三分；`select` 持久竞速 | interaction、外部回调、跨 run 结果混在一种 respond | G4 interaction；G9-5；G8-S reader | 三类各一正例；超时与结果同时到达只取一个 | 中 | **后置**（G9-5 前评估） |
| A8 | Absurd | 每队列 maintenance policy：分区 lookahead/lookback、cleanup TTL、detach | retention 只有类，没有分区/清理生命周期 | G8-S S7 | 分区不足时插入失败可复现；清理不越 marker | 中 | **后置**（S7） |
| A9 | Hatchet | 单 topic poller + 每 listener 有界队列 + 慢消费者断开 + wake/fallback | 已有设计，缺参数与负例 | G8-S S4/S7 | 丢 wake、队列满、慢客户端三向量 | 中 | **拆分**：S4-min 保留必要有界行为，完整策略后置 |
| A10 | Absurd + DBOS | operator verbs：`list/show/dump/fork/export`；JSONB attributes 过滤 | 只有 SQL，没有可复现调试动词 | G8-F；G8-S 测试夹具 | fork/export 产出可重放夹具；dump 不改状态 | 中 | **后置** |
| A11 | 全部 | guarantees 三列表：guaranteed / not guaranteed / verified by | matrix 只记覆盖面，不记失效条件 | G8-F F3 | 每条保证绑一个测试；未测项写 not_run | 中 | **现在只记范围；完整表后置 F3** |

**三个小项（均后置，并入未来切片）：** DBOS 的 `deduplication_id` 与 `workflow_id` 两级去重（对应 `request_key` 与 effect 幂等键）；Restate 的 virtual object 单写者 + 状态与进度同 journal（现有共同合同已含"同 run 单写者"，无需新增）；Hatchet 的 worker slot/eviction（G8-A 后）。

**当前真正保留的只有四个功能固有判据**（并入 A4/N3/A3，不新建矩阵）：模型已发送但结果未知 → 不自动重发、不伪成功；settle 已提交、ACK 丢失 → 原身份精确重读；native 已发送、随后撤销或崩溃 → 迟到结果不得产生新成功；UI 断线重连 → 只读已提交事实，零新增 attempt/start/外呼。

## 5. 只对照、不吸收

| 做法 | 为什么不吸收 |
|---|---|
| Temporal/DBOS/Hatchet 的整函数确定性重放 | pg-agent 的 agent loop 有工具副作用，重放整段不可行；只取"checkpoint 命中即跳过" |
| 以 durable promise 作为核心抽象 | Absurd 作者本人复盘说尝试过但没走通；pg-agent 已有 obligation + interaction，重构收益不明 |
| push 模型 / 独立 orchestrator server | 与"Postgres 唯一权威、无第二 server"直接冲突 |
| DBOS 的 PL/pgSQL `enqueue_workflow` 触发器入口 | 会新增第二条 run 创建入口；留作未来 operator 模式，不进首版 |

## 6. 明确拒绝

1. 引入任何外部 workflow schema/queue/ledger（含 `workflows`/`steps`/`operation_outputs`）。
2. 引入第二个 scheduler/server/daemon。
3. 把 `workflows/steps` 或外部 journal 当执行权威。
4. 照抄 Hatchet 的"先预留 offset 再 dedupe"；pg-agent 必须先去重、后分配 `global_seq`。

## 7. 未来落点与启用条件（不是当前排期）

下表只表示"如果将来启用，落在哪里、会影响什么"，**不表示现在要做**。当前除四个功能固有判据外，一律不排期。

| 现有切片 | 相关候选 | 未来启用时的影响 | 当前 |
|---|---|---|---|
| G8-F F1 崩溃/并发 | A1、A2、A4、A6 | 需新增持久状态（ownership/park 语义、兼容身份、恢复计数与终态），**会改变 F1 的状态机与分母** | 只保留 fail-closed、不自动重发、原身份重读 |
| G8-F F2 安全/恢复/升级 | A3、A4 | 新增 patch/兼容矩阵，改变升级与恢复向量 | 后置 |
| G8-F F3 冻结 | A11 | 只增收尾工件 | 现在只记范围 |
| G8-S S4/S7 | A8、A9 | S4-min 已有有界行为；完整策略改变 S7 | 部分保留 |
| G9-5 续接 | A5、A7 | 复用 obligation/lineage，不新增 step 实体；signal/promise 后置 | L3 前单独评审 |
| G10 N3 | A1、A2、A5 | 只补负例，不新增状态机 | 保留四判据 |
| G8-A A4 | A5 | 复用 V25 阶段 | 保留 boundary/unknown 判据 |

**因此不再声称"只增向量、不改范围"。** A1/A2/A4/A6 若真正实施，会引入新的持久状态或生命周期语义；A3/A4 会改变升级与恢复判据。它们必须先定界，再进 G8-F。

## 8. 风险与反例

- **分区生命周期比分区本身难。** Absurd 生产复盘指出：worker 可能插入一个月后才到期的行，分区不存在就失败；`DETACH PARTITION CONCURRENTLY` 不能在 `pg_cron` 的单事务里跑。G8-S 若做分区，必须先有前瞻维护循环。
- **DBOS 的 system 函数会被 drop/recreate。** 不要建依赖它们的视图或 `BEGIN ATOMIC` 函数；pg-agent 若引入类似维护函数，也要避开依赖登记。
- **许可。** Restate 在 GitHub 标为 NOASSERTION；只可参考语义，不可复制代码，采用前需单独确认。
- **成熟度。** durablegres 0.1、schema 可变；只能当样例。
- **"只比 name/kind"不够。** durablegres 明确不比较输入输出值；DBOS 用 `function_id` + 结果检测更严格。pg-agent 若做重放校验，应绑定完整输入摘要与结果摘要。
- **at-least-once 不能被话术抹平。** 五者都只保证"步骤至少一次 + 外部调用靠幂等键"；pg-agent 的 `send_uncertain`/debt 语义更保守，不能因为引入某个模式而退化。

## 9. 当前决定与下一步

1. **采用 `defer-most-with-minimal-now`**：不新增通用 durable execution 机制，不建独立 DE-0 设计阶段。
2. 现在只做 3 项（0.5–1.5 天）：范围声明、随 A4/N3 的接缝核验、4 条最小故障判据；见[路线图 §5](../plans/v29-g8-g10-roadmap.md#5-外部先例候选机制与持久执行增强的延期决定)。
3. 功能本身已承诺的持久事实不延：V25 boundary 后才外呼、未知不重发、原身份重读、Cordis fence/条件结算、native dispatch 身份与撤销、G8-S 提交后展示、cursor 不越未提交、G9 L3 committed intent/obligation/lineage。
4. A1–A11 在实现并实跑前一律 `not_run`；本文不产生任何 Gate 结论。
5. 首次引入自动接管、跨版本恢复或通用外部写之前，必须重新评审 A1–A6，并按实际声明范围绑定证据。

## 10. 三轮 Oracle 复核（2026-12-31）

三轮均为只读咨询，未读源码，属于建议而非证据；导出在 `prompt-exports/`，不随 Git 移交。

| 轮次 | 问题 | 裁决 | 导出 / SHA-256 |
|---|---|---|---|
| 1 | 六条 P0 是否权宜之计；现在加还是彻底重设 | sound substrate，但拒绝六条整体；建议 DE-0 合同（身份 / 崩溃窗口 / 恢复判定 / 负例） | `oracle-chat-2026-12-31-070922-untitled-chat-e0ab07-a5d8.md` / `1414999d76d288e78706c7cc59a0a91449a29dfe5107d665941631dcaab0a014` |
| 2 | 全部后置、G8/G9/G10 之后再做是否不晚 | `defer-most-with-minimal-now`；DE-0 作为独立前置是过度设计；只留 3 项最小工作与 4 条故障判据 | `oracle-chat-2026-12-31-071640-untitled-chat-df8232-f75a.md` / `da3edd80cc983ba2bf5687b9498dab801ffeb548025fb960a9d70fae6165101c` |
| 3 | 现有 V25 能否承载父进程内真实模型 HTTP | 不能；选 (a) 新增 B3-M（native owner custody 内的受信 Python callback），3–5 天；未通过前 A4 live/A3 real 记 `not_run` | `oracle-chat-2026-12-31-091020-untitled-chat-9f8b14-ea81.md` / `a8c3de3a2c165799741da13d313f9bb91b0bbdd6cd584164f0bce13a127d9d8d` |

前两轮一致处：**六条 P0 不应整体现在加入**。分歧处：第一轮主张先写合同；第二轮认为独立合同会重复共同合同、并把未验证假设写进 additive-only 迁移。**采用第二轮**。第一轮中仍有价值的两点——逻辑 step / attempt / continuation 是三种身份，以及恢复判定表——留到 G9-5 实施前再定。

第三轮针对 G8-A 的 V25 动作接缝：现有 `v29_owner_execute` 只有 `process_invoke`/fixture，`NativeOwnerSession` 无 `record_outcome`，子进程 env 禁 provider key，因此真实模型无法按原计划经 V25 执行。裁决是新增 B3-M，而不是用子进程传 key 或 Cordis-only 绕过。**B3-M 是 A4 live/A3 real 的硬前置；用户已于 2026-12-31 批准，未通过 B5 验收前两者只能 `not_run`。**

## 11. 引用

- durablegres：<https://github.com/Aditya-1304/durable-workflows-rs>
- Absurd：<https://github.com/earendil-works/absurd>；生产复盘：<https://lucumr.pocoo.org/2026/4/4/absurd-in-production/>
- DBOS：<https://docs.dbos.dev/explanations/system-tables>、<https://docs.dbos.dev/explanations/concurrent-executions>、<https://docs.dbos.dev/python/tutorials/upgrading-workflows>
- Restate：<https://docs.restate.dev/foundations/key-concepts>、<https://docs.restate.dev/foundations/actions>
- Hatchet：<https://docs.hatchet.run/v1/durable-tasks>、<https://docs.hatchet.run/v1/durable-streams>
