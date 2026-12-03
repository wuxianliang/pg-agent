# pg-agent 多语言 Cordis 与 pgwasm 设计合理性独立审查

**审查日期：2026-12-03**  
**审查对象：用户提供的《pg-agent 多语言 Cordis 插件系统 + pgwasm 执行底座——设计验证说明文档》及其列出的公开一手来源**  
**审查性质：设计审查、公开事实核验与静态源码审查；不是实现验收、形式化证明或生产安全认证**

## 执行摘要

**裁决：有条件立项，但现稿不能被视为已经验证的生产设计。** 架构方向具有研究价值：以 PostgreSQL 保存权威状态、以 Cordis 的 episode／committed view／witnessed inverse 组织插件组合、以 fresh Store＋Instance 隔离纯计算步骤、以独立 native 扩展提供通用 Wasm 机制，再把策略留在 `pg_cordis`，这些方向彼此可以兼容。尤其是把 `target = ω` 校验从 teardown 路径撤回、让 provider 等依赖者退出后再执行最终撤销，以及在 `L-Unload` 最后才丢弃 committed view，均与论文原文的动机和规则相符（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。

但当前汇总稿存在四类不能带入实施的缺口。第一，**论文引用有实质性错号与错认**：生命周期规则是九条而非十条，`relied upon` 是 Definition 54 而非 Lemma 54，Progress 是 Theorem 73 而非 Theorem 66，Algorithm 6 是 proxy-mediated context access 而非 teardown（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。第二，**论文中的单进程、数学状态语义不能直接外推为跨进程恢复、外部 IO、崩溃重试或跨库一致性的保证**。第三，固定的 pgwasm 提交确实保留了 Store＋Instance 池，且所示 AOT 校验路径没有建立“预编译制品—原始 WASM—批准 digest”的信任链，因此 0.1.0 不能直接充当 1.0 的运行时底座（[pgwasm 固定提交](https://github.com/jnicholls/pgwasm/tree/535b53363f8208af139e757e508e66c46309ee29)）。第四，**CAD 的“逐行 hash 回验”不能证明完整性、同快照性或最新性，“永不孤儿”也不成立**；必须改成 as-of generation、完整 manifest、发布门控、失败关闭与 GC 的协议（[DuckDB postgres scanner](https://duckdb.org/2022/09/30/postgres-scanner)）。

因此，建议把立项条件写成四句可验收的话：**数学扩展另证；每次尝试全新实例；外部副作用永远不盲目重试；检索只读取完整发布的代次。** Swift 的 10KB、约 102µs，以及 Foundation 的约 44%、95% 等数字因原始 spike、审计脚本和数据未提供，均只能标为“未验证”，不得用作工期、性能或迁移覆盖率承诺。最小可行范围应先限定为**零 import、纯计算、单步、无外部副作用的 WASM fiber**，待错误边界、资源帽、query import、恢复和 CAD 各验证门逐一通过后，再逐步开放能力。

## 1. 证据边界与总体判定

### 1.1 本次实际核验了什么

本次直接读取了用户上传的汇总稿，下载并提取了 Cordis 论文 v1 全文，核验了 §3–§5 的定义、规则、定理和算法；同时下载并静态阅读了 `jnicholls/pgwasm` 固定提交 `535b53363f8208af139e757e508e66c46309ee29` 中的实例池、trampoline、AOT 装载、linker、SPI query 和 epoch ticker 代码。论文中的 witness 条件确实是在 effect 的应用点要求 `e(γ) = (δ, g)` 且 `g(δ) = γ`，后文再把相等关系推广到观测等价；Definition 33 还明确说明，未被 key 绑定的表示细节会被关系遗忘，所以它不是物理内存逐字节复原的承诺（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。

公开资料还用于核对 PostgreSQL SPI 与子事务、Wasmtime ResourceLimiter 和中断机制、DuckDB postgres scanner 的快照与隔离级别、Swift 的两条 Wasm 路线、WASI 版本状态，以及 sitting_duck 和 cordiverse/database 的公开实现。PostgreSQL 官方文档明确指出，SPI 的 SQL 执行错误通常不会让 C 函数正常恢复控制，若需要继续处理错误，应在可能失败的 SPI 调用周围建立自己的子事务；这支持“内部子事务＋C 层错误防火墙”的方向，但不证明任何具体 Rust 实现已经安全（[PostgreSQL SPI](https://www.postgresql.org/docs/current/spi.html), [PostgreSQL 子事务](https://www.postgresql.org/docs/current/subxacts.html)）。

### 1.2 没有核验、因而不能宣称成立的内容

当前环境没有汇总稿列出的 `/Users/wxl/Projects/pg-agent/` 本地仓库，因而没有 r2 主设计、初稿、15 条审查报告、pgwasm 1.0 主设计、agent 底座主稿、Swift spike、Foundation 审计器和 CSV。报告只能审查汇总稿对这些材料的转述，不能确认 r2 是否真正覆盖 15 条发现，也不能复跑 Swift 或 Foundation 数字。对这些内容使用“未验证”而不是“错误”；同样，静态阅读固定提交能证明某些代码路径的结构，却不等同于完成构建、故障注入、并发压测或安全渗透。

这一区分影响最终裁决的强度。若把本报告误读为“整个系统已被证明”，就会重蹈汇总稿把论文前提、工程不变量和实测结果混在一起的错误；若把它误读为“方向错误”，也不准确，因为若干关键修正确有论文依据，且 fresh-instance、能力封闭、PG 权威状态和派生层可重建都是合理的工程原则。正确的状态是：**研究假设清楚，部分外部事实成立，核心安全性质尚待实现与测试。**

### 1.3 关键主张事实核验表

| 汇总稿主张 | 判定 | 独立核验结论 |
|---|---|---|
| Cordis 生命周期“十规则” | **错误** | §4.2 明写 “nine rules”；应改为九条（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| `relied upon` 为 Lemma 54 | **错误** | 它是 Definition 54；Lemma 66 是 pairwise independence（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Theorem 66 证明无死锁 | **错误** | Progress 是 Theorem 73，且依赖 precedence 无环、episode 迭代长度有界、名字集合有限等前提（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Algorithm 6 描述 teardown | **错误** | Algorithm 5 是 Component lifecycle；Algorithm 6 是 Proxy-mediated context access（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| teardown 期间仍可读旧 committed view | **属实** | L-Leave 保留 committed view，L-Unload 在逆回放后才丢弃；provider 的 `¬relied` guard 支持该顺序（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| `target = ω` 不应扩展到 teardown | **属实** | 该校验出现在 L-Iter、L-Finish 等激活相关路径；L-Leave 与 L-Unload 不带这个前提（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| 逆可跨语言序列化后仍自动满足论文保证 | **不成立** | 数据化只解决表示与持久化；描述符解释器仍须证明或测试 witness、观测等价、顺序和失败语义。 |
| fresh-instance 结构性消除外部 IO 原子性问题 | **错误** | 它只消除 guest 实例内存跨步污染；外部执行与 PG commit 之间仍无单一事务。 |
| pgwasm 固定提交跨调用保留 Store＋Instance | **属实** | `PooledSlot` 同时含二者，正常 release 和 Drop 都回池，`return_slot` 只入队（[pool.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/pool.rs#L25-L99)）。 |
| 所示 AOT 校验缺少原始 WASM／批准 digest 绑定 | **属实** | 调用侧计算当前 engine 指纹并传入，装载侧再计算当前指纹比较；这不是制品身份校验（[trampoline.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/trampoline.rs#L319-L322), [component.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/component.rs#L89-L116)）。 |
| 固定提交始终注册完整 WASI p2 linker | **属实** | `build_linker` 无条件调用 `wasmtime_wasi::p2::add_to_linker_sync`；但接口注册不等于已证明文件或网络逃逸（[component.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/component.rs#L119-L140)）。 |
| CAD 分歧只有派生滞后且永不孤儿 | **错误** | 已发布可见性可设计为单向滞后；DuckDB 已提交、PG watermark 未发布的崩溃窗口仍可产生物理无引用对象。 |
| DuckDB 并行扫描可共享 PG 快照 | **属实** | 官方方案使用 `pg_export_snapshot()` 与 `SET TRANSACTION SNAPSHOT`；这只覆盖一次扫描的 PG 快照一致性（[DuckDB](https://duckdb.org/2022/09/30/postgres-scanner)）。 |
| Swift spike 的 10KB、约 102µs | **未验证** | 缺少 spike 源码、工具链锁文件、原始日志和本机复跑；不得外推到真实代码库。 |
| Foundation 覆盖率约 44%、shim 命中 95% | **未验证** | 缺少审计脚本、分类规则、原始 commit 和 CSV；公开仓库现状不能替代当时快照。 |
| WASI 0.2 可继续钉住 | **有条件属实** | 可作为同步 ABI 冻结决策，但 WASI 0.3.0 已于 2026-06-11 发布，需写明兼容和升级策略（[WASI roadmap](https://wasi.dev/roadmap)）。 |

![保证边界与验证责任](图1-保证边界与验证责任.png)

## 2. Cordis 数学地基：可用，但必须纠正引用并重新划定保证边界

### 2.1 论文引用勘误不是编辑瑕疵，而是审查可重复性的基础

汇总稿把多个精确定位写错，导致读者无法按原引用复现论证。尤其把 Theorem 73 的 Progress 归给 Theorem 66，不只是编号问题：后者所在论证处理的是 pairwise independence，而 Progress 的证明显式使用无环、迭代长度上界和有限名字集合。若工程文档把错误编号当成“无条件无死锁”的依据，就会遗漏依赖环、无限迭代和名字无限增长这些可执行反例。正式设计应建立一张“规则—定义—定理—前提—系统映射—偏差”的台账，并由自动化测试或模型检查逐项链接到实现。

建议至少作如下替换，并同步检查 r2 主稿和评审稿，而不是只修汇总页。下表中的“可保留含义”表示修正后哪些架构直觉仍有原文支持；它不表示跨语言版本已经继承定理。

| 汇总稿写法 | 论文原文 | 修正后可保留的含义 |
|---|---|---|
| 生命周期十规则 | §4.2：九条规则，含 orchestration 与 lifecycle 两类关系 | 状态机设计可参照九条规则，不应虚构第十条（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Lemma 54：relied upon | Definition 54 | provider 只有在无其他已安装 fiber 的 committed view 指向它时才可最终 unload（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Theorem 64：与 pin 有关的所有保证 | Theorem 64 是 Preservation | 保持 well-formed registry；episode 固定和 coeffect 顺序需引用相应定义与其他定理（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Lemma 66：无死锁 | Lemma 66 是 pairwise independence | 可交换性有前提，不能拿它证明终止（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Theorem 66：退役无死锁 | Theorem 73 是 Progress | 只有前提满足时才能推导进展；系统中要显式维护前提（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |
| Algorithm 6：teardown | Algorithm 5 才是 Component lifecycle；Algorithm 6 是 Proxy-mediated context access | teardown 应引 Algorithm 5 的 unload／refresh 及 §4 规则（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。 |

### 2.2 witnessed inverse 的真正承诺与“逆是数据”的额外证明责任

Definition 8 的强点在于逆不是事后猜测，而是 effect 应用时连同新状态一起返回，并在那个应用点满足 `g(δ) = γ`。这意味着逆可以依赖当时的 γ、δ 和上下文，不必存在一个对所有状态都适用的全局逆函数。将其写入跨语言系统时，把闭包替换为可序列化描述符是合理具体化：描述符可以包含逆操作类型、参数、原 effect digest、合同版本、租户与授权上下文，并与 effect journal 在同一 PG 事务中持久化。论文原文并不要求工程表示必须是某种语言的闭包，但它要求的是**语义 witness**，不是“字段可序列化”这一语法性质（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。

因此，r2 至少需要新增四个定义：描述符的合法语言、确定性的解释函数、描述符对应的观测域、解释失败时的恢复状态。设描述符为 `r`，解释器为 `interp`，则目标不是笼统的“可逆”，而是对适用状态证明或约束测试 `interp(r)(δ) ≃ γ`。对于 host 原生操作，可以用类型化逆构造器加模型检查；对于插件回调逆，只能把它列为合同义务，并用超时、资源帽、沙箱和审计限制破坏范围。对于退款、删除远端对象、发送消息等外部行为，应改称 compensation／saga 语义，不能伪装成数学上的状态逆。

### 2.3 观测等价不是物理状态完全相同

Definition 33 通过 key 集合约束 coeffect context 的比较，并明确会遗忘没有 key 绑定的 heap layout、生成名等表示细节。由此，恢复测试不应比较整个进程的内存字节、句柄编号或对象地址，而应比较合同声明的可观测操作和结果。这个方向反而有利于多语言系统：Swift、Rust、外部进程可以有不同表示，只要通过规定接口的观测等价即可。不过，这也要求 capability record 所引用的 descriptor、provider episode 和 contract version 必须真正覆盖所有对调用者可观测的行为，而不能只比较一个返回值字段（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。

推荐的 capability record `(provider_fiber, provider_episode, descriptor_digest, contract_version)` 是良好的最小路由身份，但还不足以独立承担安全和语义保证。它应与 tenant、realm、principal、授权策略版本和 schema 指纹关联，或者由受信 registry 在查找时补齐这些上下文；否则同一个四元组可能在不同安全域中被错误解释。provider episode 必须不可复用，descriptor digest 必须指向已批准且不可变的制品，contract version 必须决定编码、错误和生命周期语义，而不能只是展示性版本号。

### 2.4 teardown 修正成立，但必须保持三个顺序不变量

论文明确解释，consumer 的 teardown 可能仍需使用正在撤销的 coeffect，例如把连接归还 provider，因此不能在同一步骤中先撤销 provision 再运行全部逆。L-Leave 只记录退出决定并停止其进入 active coeffect 集合；consumer 的 committed view 仍可读取旧 provider；L-Unload 在 `¬relied` 满足后才应用累积逆并最后丢弃 committed view。汇总稿撤回 teardown 中的 `target = ω` 校验是正确修正，否则 consumer 可能因为目标已变化而无法完成释放，形成设计初稿所担心的循环等待（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。

工程实现应把这段顺序写成不可绕过的协议，而不是依赖各插件“自觉”。第一，退役开始后不再接受新的普通稳态调用；第二，已经接纳的 teardown 调用只能读取其固定 episode 的 committed view，并带独立超时和预算；第三，provider 只有在所有相关 consumer 已到达终态或已被故障隔离后才能执行最终撤销。崩溃恢复时还要能区分“consumer 正常 drain”“consumer 永久失联”“provider 被管理员强制隔离”，否则等待依赖者可能无限持续。强制隔离不是论文 guard 的静默绕过，而应是显式运维操作，留下 broken-dependency 记录并对后续访问失败关闭。

### 2.5 论文之外的扩展必须单独命名

Active 后的稳态 invocation、跨进程调用、进程崩溃、网络分区、host 重启、外部 IO 和 DuckDB 跨库发布，都不是九条生命周期规则自动涵盖的内容。把它们称为“r2 扩展演算”是对的，但每条扩展都应给出状态、迁移、前提、失败语义和可证伪测试。尤其不能从 Theorem 73 直接推出分布式系统无死锁，因为真实系统还包含锁、队列、RPC、磁盘、时钟和人工运维，而论文的 Progress 定理有明确数学前提（[Cordis 论文](https://arxiv.org/pdf/2608.25512v1)）。

建议把证明责任拆成三层：**C0** 复现论文模型，验证规则编号、guard 和 episode；**C1** 为描述符逆、capability record、稳态 invocation 建立扩展模型，并用 Coq／Isabelle／TLA+ 或至少可执行的参考模型检查；**C2** 用故障注入验证 PostgreSQL 实现与模型一致。形式化不是唯一可选工具，但“有论文”不能替代 C1 和 C2。cordiverse/database 的 async generator `yield` 逆注册和 tracker 关联可作为参考实现证据，却不能证明新的跨语言协议满足原定理（[cordiverse/database](https://github.com/cordiverse/database/blob/main/packages/core/src/driver.ts#L85-L99)）。

## 3. pgwasm 0.1.0 固定提交：核心缺陷有直接代码依据，但“不可 fork”应精确化

### 3.1 Store＋Instance 池确实破坏 fresh-step 语义

固定提交的 `PooledSlot` 同时保存 `instance: Instance` 和 `store: Store<StoreCtx>`。正常调用后，`PooledInstance::release` 把原 slot 交回池；即使调用方没有显式 release，`Drop` 也会回池。`return_slot` 的关键操作只是把 slot `push_back` 到 idle 队列，没有重建 instance，也没有清空线性内存。这与文档 §6.4 所写的每次调用创建 fresh `Store<HostState>` 不一致，因为实际池化单位是 Store 与 Instance 的组合，而不是仅复用 Instance 并配一个新 Store（[pool.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/pool.rs#L25-L99), [architecture.md](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/docs/architecture.md#L441-L465)）。

trampoline 进一步显示，调用报错时 slot 被 poison，成功时 release；丢弃依据是本次调用结果，而不是 PostgreSQL 事务是否最终 commit。于是一个 guest 可以在成功调用中修改内存，随后数据库事务 abort，而该实例仍可能服务后续调用；反过来，成功提交也不是清理实例的条件。静态代码足以支持“跨调用 guest 状态保留”“DB abort 不回滚 WASM 内存”“成功调用的污染可能进入后续调用”这三项风险，但最终可观测影响仍应由行为测试固定下来，例如 guest 全局计数器在 commit、rollback、trap 三种路径后的值（[trampoline.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/trampoline.rs#L334-L381)）。

### 3.2 AOT 路径的当前指纹比较不是制品信任链

调用侧在 `invoke_component_export` 中从当前 `wasm_engine` 计算 `expected_hash`，随后把它传给 `load_precompiled`；装载侧又从同一个 engine 计算 `current` 并与 `expected_hash` 比较。该比较可以形成某种引擎兼容性检查的结构，但所示路径没有把 `.cwasm` 的字节 digest、原始 `module.wasm` digest、数据库 catalog 中的批准 digest 或不可变 sidecar 连接起来。`Engine::detect_precompiled_file` 识别制品类型／格式，也不能替代内容寻址和授权验证（[trampoline.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/trampoline.rs#L319-L322), [component.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/component.rs#L89-L116)）。

1.0 必须把两个性质分开：**兼容性**回答“当前 Wasmtime 能否安全反序列化这个制品”，**真实性与批准性**回答“这个制品是否由已批准的原始 WASM 和配置产生”。建议保存 `source_digest`、`cwasm_digest`、`engine_fingerprint`、`compiler_options_digest` 和 `approval_id`，加载时同时验证；反序列化仍应放在最小权限、可失败关闭的路径上。不能把 hash 字段存在可随缓存一起改写的文件里后就声称完成信任链，批准记录应位于受保护的 PG catalog 或等价权威存储。

### 3.3 WASI linker 与只读 SQL 都不能只看表面开关

`build_linker` 在固定提交中无条件注册完整 WASI p2 linker，然后按策略增加 HTTP 和 host import。这与文档“能力关闭时跳过相应 linker 注册”的描述不完全一致。不过，安全结论必须精确：**接口被注册不等于 guest 已获得有效文件描述符、preopen、socket 或网络授权**，因此仅凭这一段不能宣称已证实网络逃逸。正确做法是同时审查 linker 接口面、`WasiCtx` 实际资源和行为测试，并把 zero-import 组件的默认路径设计成完全不注册任何非必要接口（[component.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/component.rs#L119-L140), [architecture.md](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/docs/architecture.md#L410-L433)）。

host query 的只读闸门只是检查去除前导空白并转大写后的 SQL 是否以 `SELECT`、`WITH`、`VALUES` 或 `TABLE` 开头，然后进入 `Spi::connect` 和 `client.select`。前缀白名单不足以证明只读：`WITH` 可包含数据改写语义，SELECT 可调用有副作用或高成本的函数，序列和行级安全也需要明确策略。该段还没有体现设计所要求的独立内部子事务与 C 层 `PG_TRY` 防火墙，更没有体现 host SQL 行数、字节数、执行时间和结果序列化预算（[host.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/host.rs#L87-L145)）。

### 3.4 epoch OS 线程是前置 spike，不是可以延后的实现细节

固定提交在 `_PG_init` 路径创建名为 `pgwasm-epoch-ticker` 的 OS 线程，注册 `on_proc_exit`，退出时 stop／join，并在线程循环中调用 `engine.increment_epoch()`。这并不自动证明“无法运行”，但它改变了 PostgreSQL 扩展与 postmaster／backend fork、信号处理、预加载和进程退出的共存假设。若在 postmaster 中初始化，子进程不会简单继承一个仍运行的线程和一致的锁状态；若在 backend 中初始化，则要处理每 backend 生命周期、异常退出和线程资源回收（[runtime/mod.rs](https://github.com/jnicholls/pgwasm/blob/535b53363f8208af139e757e508e66c46309ee29/pgwasm/src/runtime/mod.rs#L25-L115)）。

因此，“preload/fork 悖论”不宜写成未经条件限定的绝对结论，而应改写为：**该运行时的线程、共享 engine、pool 和 AOT 状态具有明确的进程局部生命周期，不能假定跨 fork 继承。** 第一组 spike 就应覆盖 `shared_preload_libraries`、backend 首次加载、正常退出、ERROR、FATAL、backend crash、postmaster restart、并发 backend 和 epoch 超时，确认没有死锁、use-after-free、信号重入或无法 join。若无法建立安全模型，可改用外部 watchdog 或其他不依赖 postmaster 线程的中断设计。

### 3.5 “不可 fork”的合理版本

综合代码证据，不建议从 0.1.0 继承其运行时状态模型、安全边界和 AOT 信任链，这一裁决有依据；但“不可 fork”不应扩大成“所有代码都不可复用”。WIT 定义、PostgreSQL 类型映射、部分测试 fixture 和构建配置可能有选择性复用价值，前提是不把池化 Store、开放 linker、前缀 SQL 闸门和当前 AOT 校验一并带入。最稳妥的项目治理方式是以新 crate／新扩展边界实现 1.0，把可复用片段逐项移植并建立测试，而不是在原运行时上连续打补丁。

这也能避免一个常见的架构误判：把“0.1.0 证明 Wasmtime 能嵌入 PG”误当成“0.1.0 的并发、事务和安全模型可用”。前者只是可行性线索，后者才是数月级工程风险。立项书应把 0.1.0 定位为**反例库和参考代码**，把 1.0 定位为需要独立验收的安全运行时。

## 4. pgwasm 1.0：方向正确，但必须把不变量写成可测试合同

### 4.1 fresh-instance 的精确作用域

推荐把不变量定义为：**同一 `execution_id` 的不同 `attempt`，以及同一 fiber 的不同 step，绝不共享可变 guest Store／Instance；允许共享的只有不可变 Engine、Component 和经过验证的编译缓存。** 即对任意 `a ≠ a'`，有 `MutableGuestState(e,a) ∩ MutableGuestState(e,a') = ∅`。每次尝试都重新实例化，重试也不能复用上一次失败实例；只有编译制品可缓存。成功、trap、host error、SQL ERROR、QUERY_CANCELED、事务 abort 和进程崩溃都必须进入同一套清理测试矩阵。

fresh-instance 能消除的是跨步骤线性内存、全局变量和 guest 资源句柄的意外污染；它不能自动清理 host 分配、数据库子事务、外部进程、已发送网络请求或已写入对象存储。对于纯计算 step，如果输入来自固定 PG 快照、结果与 effect journal 在同一 PG 事务提交，则可以缩小“guest 已执行而 DB 未记录”的窗口。对于外部 IO，这个窗口仍存在：调用可能已到达对端而本地在 receipt commit 前崩溃，恢复者只能看到 unknown，而不能把未知当失败并直接重放。

### 4.2 外部执行需要独立的获取协议

外部进程 fiber 至少需要 `execution_id`、`attempt`、`idempotency_key`、`owner_epoch`／fencing token、claim、receipt、预算和 unknown 状态。建议的状态迁移是 `PLANNED → CLAIMED → DISPATCHED → RECEIPTED`，任何无法确定对端是否执行的中断都进入 `UNKNOWN`，而不是 `FAILED`。只有对端明确保证幂等，或提供可查询的执行记录，才允许自动重试；否则进入人工或策略驱动的 reconciliation。新 owner 必须能通过 fencing token 使旧 owner 的迟到写入失效，避免崩溃重启后出现双写。

逆账本与 effect 同事务提交是必要条件，却仍不是跨系统原子性。一个外部退款可能已经执行，PG 尚未提交补偿描述符；也可能 PG 提交了执行意图，而外部请求从未发出。工程上要分别记录**意图、派发、对端回执、对账结论**，不要把四种事实压成一个 `success` 布尔值。query-log 重放只能证明在既定日志与版本下可重放纯计算，不可把不可撤销 IO 纳入“确定性重放”的承诺。

### 4.3 siglongjmp 防火墙是 P0，而不是普通异常处理

PostgreSQL SPI 文档说明，若 SQL 执行失败，控制通常不会正常返回调用 C 函数，而会回滚事务或子事务；若希望恢复控制，需要在可能失败的 SPI 调用周围建立自己的子事务。这意味着不能让 PostgreSQL 的 `siglongjmp` 跨过含 Rust 析构、锁、Wasmtime 栈帧或 guest 调用的路径。合理结构是：最窄的 C shim 内建立子事务与 `PG_TRY/PG_CATCH`，把错误复制到稳定内存并转成普通返回值；Rust 只接收普通结果；最外层受控边界才决定是否 `ereport`（[PostgreSQL SPI](https://www.postgresql.org/docs/current/spi.html), [PostgreSQL 子事务](https://www.postgresql.org/docs/current/subxacts.html)）。

但“采用 plpython／plv8 模式”不是测试替代品。必须用真实扩展验证 ERROR 是否跨帧、子事务是否正确回滚、Rust 锁是否释放、Wasmtime Store 是否可安全丢弃、错误消息是否保留 SQLSTATE，以及连续错误后 backend 是否仍可服务。还应覆盖 `QUERY_CANCELED`、`statement_timeout`、OOM、SPI 连接失败、host callback panic、guest trap 和事务 abort。任何出现堆栈跨越不确定析构、锁残留或 backend 崩溃的结果都应阻断后续能力开放。

### 4.4 fuel＋epoch＋ResourceLimiter 必要但不充分

Wasmtime 的 ResourceLimiter 用于限制 Store 相关资源增长，但官方 API 文档明确提醒，它不代表 Store 的全部内存，也不跟踪 embedder 自己的分配；epoch 中断则需要外部推进 epoch，store 配合 deadline 使用。因而三件套主要约束 guest 的执行步数、时间和部分资源，不能自动覆盖编译、实例化、host SQL、参数／结果序列化、WIT 分配、日志和 PG 内存上下文（[ResourceLimiter](https://docs.wasmtime.dev/api/wasmtime/trait.ResourceLimiter.html), [Wasmtime 中断](https://docs.wasmtime.dev/examples-interrupting-wasm.html)）。

1.0 应另设端到端预算对象，至少含 `wall_clock_deadline`、`fuel_limit`、`guest_memory_limit`、`table_limit`、`host_sql_time_limit`、`host_sql_row_limit`、`host_sql_bytes_limit`、`input_bytes_limit`、`output_bytes_limit`、`compile_time_limit` 和 `instantiation_time_limit`。预算需要由 pg_cordis 下发但由 pgwasm 强制执行，且超出任何一种都形成标准错误码和审计事件。进程级 RSS、并发实例总数和编译队列也应有帽，否则每个调用都“合规”仍可能让 backend 整体失控。

### 4.5 query import 应从“SQL 字符串前缀”升级为封闭、可授权的查询机制

最安全的 MVP 是不开 query import；第二阶段也不要直接允许任意 SQL 文本，而是优先考虑预注册、参数化的查询句柄。每个句柄绑定批准 digest、SQL 解析结果、返回 schema、行／字节帽、执行身份和隔离要求，guest 只能提供类型化参数。若确需动态 SQL，则必须使用真正的 SQL 语义限制和只读事务约束，拒绝数据改写 CTE、危险函数、序列写入、非预期 volatile 函数和多语句，并对返回行数与字节数设硬限制。

“同事务”也要说明是哪一个事务和哪一个快照。若 host query 在调用者 PG 事务中运行，它可以继承该事务的可见性和锁语义；若为了隔离错误另开连接，就不能再声称天然同事务。内部子事务用于错误边界，不等于另起独立数据库事务。设计文档应画出调用栈、事务栈、快照和锁的所有权，避免把“内部子事务”误读为“独立连接”。

### 4.6 pgwasm／pg_cordis 的机制—策略倒置基本正确

把 `invoke(fiber_ref)` 改为 `execute_step(artifact_digest, input)` 能去除引擎对 Cordis registry 的直接依赖，但生产 API 还应显式包含 `abi_version`、`execution_id`、`attempt`、预算上下文和受控的幂等／授权句柄。pgwasm 只负责制品校验、实例化、调用、trap、资源预算、通用有界 query 和错误隔离；pg_cordis 负责 fiber registry、episode、依赖图、target、生命周期、claim、逆账本、合同版本和授权策略。这样，执行引擎可独立测试，组合语义也不会渗入 Wasmtime host。

回调注册本身必须是特权安装操作，不能让普通数据库用户注册任意 SQL 函数后取得 host 能力。建议区分安装期回调、会话期执行上下文和单次调用 capability，并用 backend-local、不可伪造的上下文令牌绑定三者；SQL 函数名本身不是授权凭据。所有 callback 都要定义重入规则、搜索路径、执行身份、row security、错误码和审计归属。只要这一权限链未完成威胁建模，`execute_step` 的参数简化就只能算形状正确，不能算安全边界已经恢复。

## 5. CAD 双真源审查：单一权威成立，现有闭环不成立

### 5.1 “PG 唯一权威”与“派生层永不出错”是两件事

把可变权威的“路径→content_hash”映射、代次和删除事实全部放入 PG，而把 AST 等派生物定义为不可变、可重建内容，是一个合理的权威边界。内容寻址可以证明某段字节对应某个 hash，PG 事务可以保证映射自身的原子更新；但这两者不能推出 DuckDB 中总有完整派生集，也不能推出 PG 与 DuckDB 的写入原子提交。设计应明确追求的不是“跨库无故障”，而是**任何故障下都不把不完整或不匹配的派生代次发布为可信结果**。

汇总稿的“分歧方向唯一”只在可见性层面有可能成立：PG 先提交，派生层后发布，则已发布派生数据最多滞后于 PG。物理层面并不唯一，因为 DuckDB 可能已写入不可变对象而 PG 尚未发布 watermark，形成暂时无引用的物理对象。可重建性使这类对象不成为权威灾难，却不使其不存在；因此必须用 GC 回收，而不是承诺“永不孤儿”。

### 5.2 逐行 hash 回验的三个反例

**反例一：漏行。** 设 PG 代次 g 包含 A、B 两个路径，DuckDB 的旧索引只含 A。检索只命中 A，返回行的 hash 与 A 的权威内容一致，逐行回验通过；但 B 本应命中却被遗漏。这个结果表明，返回集合的每一行正确，不等于应当返回的集合完整。

**反例二：混合时刻。** 查询期间 PG 从 g 推进到 g+1，检索结果可能一部分来自旧派生集、一部分来自新派生集；如果逐行回验分别读取不同 PG 时刻，每一行都可能“曾经正确”，整个结果却从未对应任何一个一致代次。只有固定 as-of 快照和代次，才能避免这种逐行正确、整体不一致的情况。

**反例三：删除与重命名。** 如果派生清单没有删除 tombstone，旧路径可能残留；如果重命名被实现为新增新路径而没有完整覆盖声明，旧路径和新路径可能同时命中。逐行检查新路径的 hash 仍会通过，无法证明旧路径已失效。失败关闭也不能只针对“hash 不匹配”，还要针对 manifest 缺失、代次不符、覆盖集合不全和工具语义版本不一致。

### 5.3 派生键必须包含所有影响输出的语义输入

建议将派生键定义为：

```text
K = H(domain
      || schema_version
      || source_digest
      || tool_artifact_digest
      || tool_config_digest
      || grammar_digest
      || runtime_semantics_version)
```

其中 `domain` 防止不同类型派生物碰撞，`source_digest` 是内容字节 hash，`tool_artifact_digest` 不只是人类可读版本号，`tool_config_digest` 包括会改变 AST 或索引结果的选项，`grammar_digest` 固定 Tree-sitter grammar，`schema_version` 固定输出编码，`runtime_semantics_version` 处理依赖库或解释规则的语义变化。只写 `f(内容字节, 工具版本)` 会漏掉配置、grammar 和 schema，导致同一逻辑键对应不同输出。

内容寻址并不自动证明确定性。同一个输入在不同平台、线程数或字典顺序下若产生不同字节，需要定义规范化编码和确定性测试；如果工具本身不确定，应把输出视为某次构建制品并记录完整构建身份，而不能声称可由任意环境逐字节重建。对“可重建”的合理要求是：给定固定输入和工具链，可生成语义等价的产物；若要求字节级复现，还需额外 reproducible-build 验证。

### 5.4 修订后的 as-of 代次发布协议

![CAD 代次发布与故障边界](图2-CAD代次发布与故障边界.png)

推荐协议如下，核心变化是**发布完整代次，而不是逐条放行正确行**：

1. **PG 权威提交。** 同一 PG 事务写入路径、content hash、generation 和删除 tombstone；generation 单调递增，映射在固定快照下可完整读取。
2. **固定输入代次。** 派生 worker 在一个 PG 快照中读取代次 g 的完整输入映射 `I_g`，记录映射摘要、覆盖集合和输入数量，不在派生过程中追逐最新行。
3. **构造不可变产物。** 每个输出以完整派生键 K 寻址，重复构建可复用已验证产物；错误也进入代次记录，不能简单跳过。
4. **DuckDB 原子提交完整代次。** 产物与 `COMPLETE manifest M_g` 在同一 DuckDB 事务中对查询可见；manifest 记录 as-of g、输入映射摘要、覆盖集合、派生键域、错误集合、产物摘要和完成标记。
5. **PG 发布 watermark。** 只有确认 `M_g` 已完整提交后，PG 才发布指向 `manifest_digest` 的 watermark。PG 不拥有 DuckDB 内容，但拥有“哪个代次可被系统信任”的发布记录。
6. **查询绑定代次。** 查询指定或解析到一个 as-of g，读取同一 PG 快照下的权威映射和对应已发布 manifest；先验证整代覆盖，再执行检索。必要时可逐行复核 digest，但它只是纵深防御。
7. **失败关闭或显式 STALE。** 缺 manifest、manifest digest 不符、覆盖不全、代次不符或删除未处理时，不得静默混读；可以拒绝，或在 API 明确返回 `STALE` 且调用方接受时使用旧的完整代次。
8. **GC。** 对已超过保留窗口、未被任何已发布 manifest 或活跃查询引用的物理产物进行回收；回收前重新检查 PG 发布记录和 DuckDB manifest，防止竞态删除。

可用下面的判定式表达可见性门控：

```text
Visible(g) ⇔ PublishedInPG(g, digest(M_g))
             ∧ CompleteInDuckDB(M_g)
             ∧ Coverage(M_g, I_g) = complete
             ∧ AllDeclaredArtifactsVerifiable(M_g)
```

该式不要求 PG 与 DuckDB 原子提交。它把安全依赖于“发布前验证完整提交”和“读取时只使用已发布完整代次”，把可用性依赖于后台重试和滞后，把物理清理依赖于 GC。三者分离后，CAD 才真正闭环。

### 5.5 崩溃与故障矩阵

| 故障点 | 可能出现的物理状态 | 查询必须看到什么 | 恢复动作 |
|---|---|---|---|
| PG 提交前崩溃 | 权威映射与代次均未提交 | 旧完整代次 | 重试整个 ingestion，不产生新可见代次。 |
| PG 已提交，worker 未启动 | 有新权威映射，无新派生物 | 旧代次；若要求最新则明确 STALE | worker 从 g 重建。 |
| 派生到一半崩溃 | 可能有部分不可变对象，无 COMPLETE manifest | 不得看到新代次 | 删除或保留待 GC；重新构建。 |
| DuckDB 已提交 M_g，PG 未发布 | DuckDB 有完整代次，PG watermark 仍旧 | 不得把 M_g 当已发布代次 | 重放发布；若不再使用则 GC。 |
| PG 已发布，随后 DuckDB 丢失 | PG 指向 manifest，但派生存储不可用 | 失败关闭，不得混用其他代次 | 从 I_g 重建同代次并验证 digest。 |
| 查询期间 PG 推进到 g+1 | 新权威已存在 | 查询仍固定在 g，或明确重新绑定 | 下一查询选择新完整代次。 |
| 删除／重命名 | 新映射含 tombstone | 只返回 g 的完整覆盖结果 | 旧代次按保留策略存活，最终 GC。 |
| manifest 与覆盖集合不符 | 可能漏行或混代 | 拒绝结果 | 标记代次无效并重建。 |

### 5.6 DuckDB postgres scanner 能解决什么、不能解决什么

DuckDB 官方 postgres scanner 方案使用 `pg_export_snapshot()` 导出快照，并让并行扫描连接通过 `SET TRANSACTION SNAPSHOT` 导入，从而使一次并行表扫描看到相同 PG 快照。当前 PostgreSQL 扩展文档还提供 ATTACH 的隔离级别设置，默认 REPEATABLE READ，并支持 READ COMMITTED、REPEATABLE READ、SERIALIZABLE。PostgreSQL 自身文档则明确，导入快照只影响可见性，不会把两个数据库变成同一个事务协调者（[DuckDB scanner](https://duckdb.org/2022/09/30/postgres-scanner), [DuckDB PostgreSQL 扩展](https://duckdb.org/docs/stable/core_extensions/postgres), [PostgreSQL SET TRANSACTION](https://www.postgresql.org/docs/current/sql-set-transaction.html)）。

所以，`postgres_scanner` 可以为“读取固定 I_g”提供基础设施，但不能证明 DuckDB 派生提交与 PG watermark 原子，也不能证明 PG 映射和 DuckDB 结果在没有 manifest 的情况下一致。历史上的 issue 讨论不能替代当前版本实测，尤其不能把旧版“视图支持”讨论或关于隔离级别传播的提问写成当前已确认缺陷。验证门应使用当前锁定版本，实测快照导出、并行连接、ATTACH 隔离级别、取消、重连和大型结果集。

## 6. Swift、WASI、sitting_duck 与 RepoPrompt：可行性证据不能替代覆盖率证据

### 6.1 Swift 必须分成两条路线评估

官方 Swift Wasm 入门文档描述的是完整 Swift Wasm SDK 路线，而 Embedded Swift 是独立的、实验性的语言子集路线，并有专门的条件编译和可用特性约束。手写 canonical ABI glue 让一个小型 zero-import 组件运行，只能证明“某个精心约束的 Swift 子集可以生成并被 host 调用”；它不能外推 Codable、Foundation、完整标准库、Tree-sitter／PCRE2 interop 或数十万行代码可以原样迁移（[Swift Wasm](https://www.swift.org/documentation/articles/wasm-getting-started.html), [Embedded Swift](https://docs.swift.org/latest/documentation/embeddedswift/conditionalcompilation/)）。

建议把证据分为五级：**S0** 文档与工具链可下载；**S1** 最小 zero-import 示例可重复构建和调用；**S2** 真实目标模块的子集通过编译，覆盖泛型、Codable、错误、并发和 C interop；**S3** 目标测试套件在 Wasmtime 与 PG 内行为一致；**S4** 资源、性能、二进制体积和崩溃恢复满足生产预算。当前公开证据最多支持路线存在和 S1 的可复现实验设计，汇总稿声称的本地 S1 结果尚未由本次审查复跑，不能宣称 S2–S4。

### 6.2 10KB 与约 102µs 即使复现，也只能回答窄问题

10KB 若来自最小组件，需要同时记录 Swift 和 SDK 的精确版本、target、优化选项、strip 设置、glue 代码、component 包装工具版本以及是否动态依赖 host 功能；否则体积不可比较。约 102µs 若来自 Python 绑定的 fresh 实例化＋调用，则它是包含特定 host 开销的观测值，不能直接预测 PostgreSQL C／Rust 扩展中的延迟，也不能外推大型组件的实例化、冷编译和内存成本。应分别测量编译、AOT 反序列化、实例化、首次调用和稳态调用，并报告分布而非单个均值。

这些数字不是架构成立的前置条件。即使最小 Swift 组件非常轻量，真正风险仍在真实代码的语言特性覆盖和 host 能力边界；即使最小示例较慢，也可能通过预编译或语言梯队解决。建议把它们从“证明路线可行”改为“最小样例的待复现实测”，并设立独立性能门，不让其影响数学和恢复语义审查。

### 6.3 WASI 0.2 冻结需要版本政策，而不是静态断言

WASI 官方路线图记录 0.3.0 于 2026-06-11 发布，Wasmtime 46 的发布说明也把 WASI 0.3 支持作为该版本的重要变化。因而“钉 0.2”可以作为控制同步 ABI 和 host import 复杂度的工程选择，但设计应写成“本阶段只实现并认证 0.2 的指定接口”，而不是把 0.2 描述为唯一或最新生态层。升级政策至少要覆盖 WIT world、工具链版本、canonical ABI、组件适配器、测试向量和回滚策略（[WASI roadmap](https://wasi.dev/roadmap), [Wasmtime 46](https://github.com/bytecodealliance/wasmtime/releases/tag/v46.0.0)）。

zero-import confinement 与 WASI 版本选择应解耦。默认纯计算 fiber 不需要 WASI，也就无需因为生态出现 0.3 就扩大攻击面；将来开放特定能力时，再针对单个接口做兼容和授权。这比在引擎里一次性注册完整 WASI 再依赖策略关闭更容易验证，也更符合最小权限原则。

### 6.4 Foundation 审计数字与 RepoPrompt 规模均未验证

汇总稿声称 316k LOC、约 44% embedded 覆盖率、6 类型 shim 覆盖 95% 命中，以及某 Swift 文件约 25k 行。本次没有原始仓库 commit、审计脚本、分类规则和 CSV，不能确认分子分母、是否排除测试与生成代码、import 级覆盖如何映射到可迁移模块，也不能确认公开 main 的当前布局与当时本地快照一致。公开仓库可以支持“native macOS 项目、存在多个 target 和第三方依赖”等一般事实，但不能反向证明这些精确数字（[RepoPrompt CE](https://github.com/repoprompt/repoprompt-ce)）。

审计报告应补充：固定 commit、文件集合规则、语言特性分类、每个 Foundation 符号的定义与使用位置、不可迁移项清单、shim 语义测试和抽样人工复核。尤其是“6 类型覆盖 95% 命中”若按调用次数加权，并不等于 95% 的模块可迁移；少量高频类型可能集中在少数文件，而低频能力可能阻塞核心路径。覆盖率必须同时给出按 LOC、文件、模块、调用点和功能路径的多种口径。

### 6.5 sitting_duck 可减少自研解析工作，但不是 CAD 完整性证明

sitting_duck 的公开接口支持对内存字符串执行 `parse_ast`，这符合“ingestion 后不必再次触碰文件”的方向。其公开文档还描述了单线程、逐文件处理、语法级分析和 Tree-sitter grammar 依赖等边界；`peek` 控制展示内容，`max_depth`／`prune` 控制 AST 形状，它们不是完整的输入字节、执行时间、输出大小和总内存预算。流式路径降低单文件常驻，也不能据此推断 batch 路径峰值内存恒定（[sitting_duck](https://github.com/teaguesterling/sitting_duck)）。

其 staleness 警告主要可用于说明 AST 位置与源文件可能漂移，不能代替本报告要求的整代 manifest。集成时应把 grammar digest、parser 版本、配置、源 digest 和输出 schema 纳入派生键，并增加畸形输入、超大文件、深层 AST、未知语言和解析错误测试。若增量解析仍是规划功能，就不能把当前设计建立在它之上；即使未来提供增量解析，也仍需验证删除、重命名和跨文件索引的完整性。

## 7. 设计内部自洽性审查

### 7.1 可以保留的架构骨架

经过上述修正，五层结构仍可保留：L4 的 DuckDB＋sitting_duck 只保存派生扫描数据；L3 Rust host／pump 保持无状态并负责 model loop、组合协调和 ingestion；L2 负责 Cordis registry、episode、生命周期和扩展演算；L1 负责 effect journal、claim／receipt、预算和 unknown；L0 的 PostgreSQL 保存权威状态，独立 pgwasm 提供通用执行机制。fiber body 双形态也可保留，但必须把库内 WASM 定位为受信纯计算，把外部进程定位为边缘 IO、低信任或过渡路径，而不是声称两者天然具有相同原子性。

“所有权威可变状态在 PG 行里”是正确目标，但需补充三项限定：外部服务本身可能拥有不可纳入 PG 的权威状态；PG 中的 claim 和 receipt 是对外部事实的记录，不保证记录与对端瞬时一致；DuckDB 的发布 manifest 虽非权威业务状态，却是派生完整性证据，不能因为“可重建”就省略。L3 崩溃可无状态重启也只在其没有未持久化决策时成立，所有 intent、lease、attempt 和结果都必须先落账或可从持久化记录重建。

### 7.2 需要修正的绝对化措辞

| 现有措辞 | 问题 | 建议替换 |
|---|---|---|
| “fresh-instance 结构性消除 L2/L5/L7” | 把内存隔离扩大到外部 IO、进程可观测性和 spawn 生命周期 | “消除跨尝试 guest 内存污染；外部执行与进程语义由独立协议处理。” |
| “可逆性保证恢复精确性” | 容易读成物理逐字节恢复 | “在声明的观测域内，满足 witness 的逆恢复到观测等价状态。” |
| “Theorem 66 无死锁” | 定理编号和前提均错误 | “Theorem 73 在无环、有界迭代等前提下给出 Progress；实现需维护这些前提。” |
| “host 是 context 本身” | 跨进程后 host 只是中介实现，可能引入故障与权限 | “host 实现 context 的中介语义，其故障和授权属于扩展模型。” |
| “不可变字节 hash 自证，无真源问题” | hash 只绑定字节，不绑定批准、语义和可见性 | “hash 绑定内容；批准链、派生键和发布代次另由权威记录绑定。” |
| “分歧方向唯一，永不孤儿” | 忽略 DuckDB 已提交而 PG 未发布的窗口 | “已发布可见性只允许派生滞后；物理无引用对象由 GC 回收。” |
| “staleness 凭逐行 hash 可验证” | 无法发现漏行、混合时刻和删除 | “staleness 由 as-of 代次、完整 manifest 和固定快照共同验证。” |
| “pgwasm 对 Cordis 零知识” | 若注册回调可任意影响组合面，仍可能形成隐式耦合 | “引擎不认识 fiber 类型；通过受控通用回调和权限上下文提供机制。” |

### 7.3 建议补充的权威状态机

为避免实现时把多个概念压缩成一张 `fiber` 表，建议至少区分以下状态实体。它们可以物理共表，但逻辑字段和迁移必须分开：

| 实体 | 关键字段 | 不允许的简化 |
|---|---|---|
| Fiber registry | fiber、parent、realm、lifecycle、target、owner_epoch | 不用单个 status 同时表示生命周期与执行状态。 |
| Episode | provider_fiber、provider_episode、opened_at、closed_at | 不重用 episode；不用 provider 当前值替代历史绑定。 |
| Capability binding | consumer、provider episode、descriptor digest、contract、授权上下文 | 不只保存裸函数名或 URL。 |
| Effect／inverse | effect_id、应用点、输入状态引用、逆描述符、解释器版本、顺序号 | 不把“描述符存在”当作“逆已成功”。 |
| External execution | execution、attempt、claim、dispatch、receipt、unknown、fencing token | 不把 unknown 自动转 failed 并重试。 |
| Artifact approval | source digest、cwasm digest、engine fingerprint、approval、策略版本 | 不只比较当前 engine 与自身指纹。 |
| CAD generation | generation、PG snapshot、input digest、tombstones、manifest digest、published_at | 不只保存最后更新时间或单行 hash。 |

### 7.4 组合面与执行面的接口合同

建议的 `execute_step` 逻辑签名如下。它展示职责边界，不要求所有字段都作为普通 SQL 参数暴露；安全上下文更适合由受信会话状态传入。

```text
execute_step(
  artifact_digest,       -- 已批准、不可变制品
  abi_version,           -- 编码、错误与结果合同
  input,                 -- 有字节上限的规范化输入
  execution_id,
  attempt,               -- 每次 attempt 必须新实例
  budget_context,        -- 时间、fuel、内存、SQL、输出等总预算
  capability_context     -- 不可伪造、最小权限、会话绑定
) -> step_result | typed_error
```

pgwasm 不应接收 `fiber_ref`，也不应查询 target 或决定 episode 是否有效；这些由 pg_cordis 在调用前决定。反过来，pg_cordis 不应直接构造 Wasmtime Store、解释 trap 或绕过引擎资源帽。host query 若要回查 Cordis 表，也只是经批准的通用查询能力，不应赋予引擎隐式的 Cordis 语义。这样分层后，纯计算引擎可以脱离组合面测试，组合面也可以用外部进程作为替代 executor 做一致性测试。

## 8. 风险登记册

### 8.1 P0：未通过即不得进入真实数据或多插件联调

| P0 风险 | 触发后果 | 必须提供的反证／测试 | 当前状态 |
|---|---|---|---|
| PostgreSQL ERROR／`siglongjmp` 跨 Rust／Wasmtime 帧 | backend 崩溃、析构跳过、锁或运行时状态损坏 | C shim＋子事务故障矩阵；ERROR、FATAL、cancel、panic、trap 后 backend 存活 | **未验证** |
| 外部 IO 与 PG commit 无原子性 | 重复扣款、重复消息、状态分叉 | execution／attempt／receipt／unknown 协议；崩溃点对端可查询或幂等 | **设计未闭环** |
| query import 伪只读 | 数据改写、危险函数、越权读取、资源耗尽 | 语义白名单或预注册查询；RLS、身份、行／字节／时间帽测试 | **固定实现不足，1.0 未实现** |
| CAD 只验返回行 | 漏行、混合代次、删除残留被静默接受 | as-of g＋完整 manifest＋覆盖证明＋故障注入 | **现方案不通过** |
| 跨 attempt 实例复用 | guest 状态污染、事务 abort 后状态“复活” | 成功、回滚、trap、重试后的全局变量和内存测试 | **0.1.0 存在风险，1.0 未实现** |
| AOT 制品未绑定批准源 | 未批准或错配制品被加载 | source／cwasm／engine／approval 四链校验和篡改测试 | **固定实现不足，1.0 未实现** |

### 8.2 P1：可以原型研究，但不得作为生产承诺

| P1 风险 | 为什么重要 | 验证重点 |
|---|---|---|
| epoch OS 线程与 PG preload／fork／signal 共存 | 影响 backend 生命周期和中断可靠性 | preload、fork、restart、crash、join、并发 backend 测试。 |
| ResourceLimiter 覆盖不完整 | 每个 guest 合规仍可能耗尽 host 资源 | host SQL、序列化、编译、实例化、RSS 和并发总帽。 |
| r2 稳态 invocation 与描述符逆未形式化 | 论文定理无法直接覆盖新增迁移 | 可执行模型、状态机模型检查、偏差台账。 |
| teardown 等依赖者可能无限等待 | 失联 consumer 使 provider 永不 unload | lease、故障隔离、强制撤销和 broken dependency 语义。 |
| Swift Embedded 子集与真实代码不咬合 | 最小示例无法预测迁移成本 | 固定 commit 的真实模块编译与测试覆盖。 |
| Foundation 审计口径不明 | 高调用覆盖率可能掩盖关键路径阻塞 | 多口径覆盖、不可迁移清单、人工抽样。 |
| WASI 0.2／0.3 版本漂移 | 工具链和 WIT world 不兼容 | 锁定版本、兼容矩阵、升级与回滚向量。 |
| sitting_duck 资源和语法边界 | 超大或畸形输入影响检索层可用性 | 字节、时间、内存、深度、输出大小和 grammar 固定。 |

### 8.3 P2：不阻断数学与运行时验证，但影响交付质量

P2 包括 API 易用性、开发者诊断、跨语言错误消息质量、编译缓存布局、性能回归报表、文档编号自动校验和运维可视化。它们不应反过来污染 P0：例如不能为了降低实例化延迟而提前引入可变实例池，也不能为了让检索“总有结果”而允许 manifest 不完整时静默降级。优化必须建立在已验证的不变量之上。

建议建立持续 conformance 套件，而不是一次性验收文档。任何优化若改变 fresh-attempt、固定 episode、LIFO、unknown 或完整代次发布语义，都应触发 P0 测试；任何工具链升级若改变 WIT、canonical ABI、grammar 或输出编码，都应生成新派生键并重新认证。这样可避免设计稿正确、实现演化后保证悄然消失。

## 9. 分阶段验证门与最小可行范围

### 9.1 Gate 0：文档与证据可重复性

**入口条件：** 所有本地主稿、r2、初稿、15 条审查、Swift spike、Foundation 审计脚本与数据进入可访问且固定 commit 的仓库。  
**通过条件：** 九条规则、Definition 54、Theorem 64／73、Algorithm 5／6 等引用全部修正；每个外部数字附工具链、环境、原始日志和复现命令；建立“主张—来源—前提—实现—测试”台账。  
**阻断条件：** 仍以错误定理编号论证无死锁，或仍以未提供的 44%／95%／102µs 作为排期和迁移承诺。

这一阶段还应明确哪些结论是“论文事实”“公开源码事实”“本地未复现实测”“本报告推理”。只要把四种标签混用，后续审查就无法区分证明、静态证据和性能观察。Gate 0 成本很低，却能防止后续所有验证建立在不可复现的材料上。

### 9.2 Gate 1：Cordis 扩展模型

**范围：** 描述符逆、capability record、稳态 invocation、teardown drain、崩溃恢复和 owner fencing。  
**最小测试：** provider 退役时 consumer teardown 可读旧 episode；新稳态调用被拒绝；依赖环被拒绝或有确定处理；迭代上界被强制执行；consumer 失联进入显式隔离而非无限静默等待；描述符非法、解释失败和逆失败均有终态。

**通过条件：** 一个可执行参考模型与 PG 状态机共享测试向量，所有偏差有书面说明；不能把“插件合同义务”误标为“host 已证明”。若采用 TLA+ 等模型检查，应检查有限实例下的安全性与进展性质，并清楚说明有限模型不是任意规模证明。若暂不做形式化，也至少需要属性测试和穷举小状态空间。

### 9.3 Gate 2：最小 pgwasm 纯计算内核

**范围：** 只允许 zero-import、纯计算、fresh Store＋Instance per attempt；不开放 WASI、HTTP、SPI query、外部 IO 和可变实例池。  
**通过条件：** 原始 WASM、AOT 制品、engine 指纹和批准记录形成完整校验链；成功、业务错误、guest trap、fuel 耗尽、epoch 超时、事务 rollback 和重试均不留下可观测 guest 状态；连续错误后 backend 正常；输入、输出、内存、编译和实例化均有硬帽。

这一阶段可先用普通计算函数验证固定 episode 的输入输出，不必一次实现全部 Cordis 语义。其目标是证明执行底座的最小安全核，而不是展示多语言数量。Rust 或 WAT 测试组件已足够，Swift 不应成为 P0 关键路径。

### 9.4 Gate 3：PostgreSQL 错误边界与 query import

**顺序：** 先在没有 guest host call 的情况下验证 C shim 和子事务，再开放一个固定、参数化、只读查询句柄，最后才评估是否允许动态 SQL。  
**通过条件：** 所有 SPI ERROR 都在最窄 C 边界内转为普通值；Rust／Wasmtime 不被 longjmp 跨越；子事务回滚不撤销不该撤销的外层 effect journal；查询身份、RLS、快照、行数、字节数、超时和错误码均符合合同；数据改写 CTE、危险函数、多语句和超大结果被拒绝。

“最外层才 `ereport`”必须配合日志与错误分类，避免把可恢复 guest 错误、用户取消和系统级故障混成一种结果。任何需要 panic 跨 FFI、抑制 PG 错误或手工恢复不一致 Rust 状态的做法都应视为失败，而不是通过增加 `catch_unwind` 草率掩盖。

### 9.5 Gate 4：外部执行与恢复

**范围：** one-shot 外部进程、claim、receipt、unknown、fencing token、幂等键和对账。  
**故障点：** dispatch 前崩溃、对端已执行但 receipt 未提交、receipt 已提交但 host 未返回、旧 owner 迟到写入、对端不可达、对端结果可查询与不可查询两类情况。

**通过条件：** 系统从不把 unknown 自动当失败；只有声明并验证幂等性的操作自动重试；非幂等操作通过对端执行记录或人工策略解决；fencing 能拒绝旧 owner；每个外部执行都能重建完整时间线。外部 compensation 必须与 Cordis 数学逆分开标识，并记录补偿失败和不可逆残留。

### 9.6 Gate 5：CAD 完整代次

**范围：** 固定 PG 快照、派生键、不可变产物、COMPLETE manifest、PG 发布、as-of 查询、tombstone、STALE 和 GC。  
**通过条件：** 本报告第 5.5 节的故障矩阵全部通过；专门构造“应命中但漏行”“返回行都正确但跨代混合”“删除后旧路径残留”“DuckDB 已提交而 PG 未发布”四个反例，系统分别拒绝、固定旧代次或显式 STALE，绝不静默返回貌似正常的结果。

性能优化只能在整代协议之上进行。未来若引入增量派生，manifest 必须证明增量输入集与基代之间的关系，并给出等价于全量重建的覆盖检查；不能因为派生器增量就跳过完整性语义。GC 还需与长查询 lease 配合，防止查询仍读某代时物理对象被删除。

### 9.7 Gate 6：Swift 与真实 RepoPrompt 子集

**范围：** 先复跑最小 spike，再选择一个边界清楚的真实模块；同时保留 full Swift Wasm 和 Embedded Swift 两条路线，不预先押注其中之一。  
**通过条件：** 工具链和 SDK 固定；最小体积、延迟有原始分布；真实模块的语言特性、Codable、Foundation、C interop、测试行为和资源使用均有清单；Foundation 审计可多口径复算；不能迁移的部分有明确 host 或外部进程替代，而不是隐藏 shim 语义差异。

即使 Gate 6 失败，也不应推翻 Gate 2–5 已验证的 Rust／其他语言执行底座。语言梯队的意义正是把单语言工具链风险从核心组合数学和 PostgreSQL 安全边界中隔离出来。

## 10. 最终裁决与建议立项文本

### 10.1 建议批准的范围

建议批准一个**受限研究和原型项目**：先实现 zero-import、纯计算、fresh-attempt 的 pgwasm 最小核；用可执行模型验证 episode、teardown 和逆描述符；为外部执行建立 claim／receipt／unknown 协议；把 CAD 改为完整代次发布；Swift 仅作为并行可行性 spike，不进入核心路径。这个范围能验证架构最有价值、也最危险的假设，同时避免一开始承担完整 WASI、任意 SQL、完整 Foundation 和大规模代码迁移的联合风险。

不建议当前直接批准“生产版多语言 Cordis 插件系统”或承诺具体迁移覆盖率。只有在 Gate 0–5 通过后，才可以把设计称为“实现候选”；只有真实负载、并发、故障恢复、安全测试和运维演练通过后，才可以称为“生产可用”。论文正确性、公开原型存在和最小语言 spike 都是必要线索，但没有一项能单独替代这些门。

### 10.2 一票否决条件

出现以下任一情况，应暂停对应能力而不是用措辞降级风险：PostgreSQL 错误能跨过未保护的 Rust／Wasmtime 帧；重试复用可变 guest 实例；未知外部执行被自动当失败并重放；query import 能借前缀白名单执行非只读或越权操作；AOT 制品无法绑定批准源；CAD 在 manifest 缺失或覆盖不全时静默返回；provider teardown 依赖无条件等待且无失联处理；设计继续引用错误定理号作为保证依据。

相反，若这些条件均通过，架构的关键优势才真实成立：PG 权威状态提供审计与恢复支点，Cordis 提供依赖和 episode 的组合语义，fresh Wasm 提供可重建的纯计算隔离，外部协议处理不可撤销世界，CAD 提供可验证的派生可见性。那时它才是一套完整系统，而不是若干各自合理但拼接后互相越界的机制。

### 10.3 明确的未验证清单

以下内容在本次审查中均**未验证**，后续不得省略这一标签：r2 主稿是否完整吸收 15 条发现；v25 非目标的精确原文；pgwasm 1.0 主设计的全部防火墙规则；Swift spike 的 10KB、约 102µs 和 canonical ABI glue 正确性；Foundation 的 316k LOC、44%、95% 与单文件约 25k 行；full Swift Wasm 的 Foundation 运行时覆盖率；Tree-sitter／PCRE2 C interop；固定 pgwasm 提交的动态行为与渗透结果；DuckDB 当前锁定版本的视图、下推和隔离级别细节；sitting_duck 的未来增量解析；真实负载下的资源与性能。

这些未验证项并不都同等危险。文档覆盖率和性能数字可在原型后补，错误边界、外部 unknown、query 权限和 CAD 完整性则必须在相应能力开放前解决。最终建议因此不是“否定设计”，而是**保留方向、纠正事实、缩小首版、把每个绝对化保证改写成可证伪的验证门**。
