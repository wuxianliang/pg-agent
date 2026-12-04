# Z5 Q-new owner-decision addendum `transaction-boundary-v1-owner-decisions-2026-12-05`

日期：2026-12-05 · 版本签章：**v1-owner-decision-addendum**（精确 overlay；不是完整 merged v1 contract，也不是 roadmap §9 已完成的最终冻结） · 升版原因：owner-delegated Oracle adjudication of `Q-new-Z5-1..8` · 基线合同：`v26/contracts/transaction-boundary-v1.md` **v0-draft**，canonical digest `7ea431c660fbf898eb740483579085bcd4d918be8cc9178e237d1bbdf32ecc02` · canonical 台账：`v26/contracts/transaction-boundary-v1-q-new.md` · 地位：合同升版路径中的 owner-decision 版本 artifact；不定义物理 schema。

> 本 addendum 只使用逻辑符号。它不把 `CamelCase` 名称变成物理表，不授权新增 SQL/网络 IO，不改变仓库「外部 IO 一律不进数据库事务」不变量。完整合同合并前，下游引用必须写成 **“transaction-boundary-v1 v0-draft + 2026-12-05 owner-decision addendum”**；只引用 v0-draft 等于没有继承 Q-new owner decisions。

## 0. 授权、证据来源与证据边界

1. 2026-12-05 owner 明确授权 Oracle 为完成 Z 线裁决疑义。因此本文件登记的是 **owner-delegated Oracle technical adjudication**；Oracle 是受托技术裁决载体，不是绕过 owner 的独立权威。
2. 证据导出为 `prompt-exports/oracle-chat-2026-12-05-021933-new-chat-59f5ad-6b2c.md`，Oracle group `C19FB880-9594-4123-A74A-056455E3ABAB`。本文件编写时已读至 `End of Oracle group: 2 lanes above.`。
3. lane 证据是**partial**：任务交接上下文记录最初一条详细 lane 已失败；本导出中的 `claude-opus-5-5` compact lane（chat `new-chat-59F5AD`）虽为 completed，但正文明确说明缺少 Q-new-Z5-1..8 题目和上下文、无法独立补齐，因此也不是实质裁决；`gpt-6.2-sol` lane（chat `new-chat-oracle-2-388BA7`）给出了逐项裁决和三条风险提醒。本文只采用该详细 lane 的保守文意；这不是双 lane unanimous consensus，也不得被下游转述成双 lane unanimous consensus。
4. Oracle 详细 lane 的三条风险提醒被纳入本文而不是留在口头层：观测域隔离是逐逆提交 refinement 的启用门槛；墓碑的证明力取决于实际保留证据；本地 fence 只能封堵迟到结算，若对端仍可能落效，seal/close 仍须等待对端证据。
5. 若本文某条与上游设计、冻结 v0 基线或更晚 owner 裁决发生实质冲突，实施必须停下回 owner/design；不得利用 partial-lane 证据把冲突解释掉。

## 1. 版本与 supersession 规则

**OD-VER-1** `transaction-boundary-v1.md` 的 v0-draft 快照保持原样；本 addendum 不回写、不替换、不重新计算该冻结快照。v0 的 walkthrough 也保持为 v0 证据，不自动升格为 OD 条款的语义验证。

**OD-VER-2** 对本文件枚举的 Q-new 主题，若 v0 文本与本 addendum 不一致，以本 addendum 的 OD 条款为准；未枚举或不冲突的 v0 条款继续有效。这里的 supersede 是**精确 overlay**，不是整份 v1 合并。

**OD-VER-3** `owner-decided` 不等于 `merged-in-design`/`contract-updated`/`retired`。最终归口形态仍应是完整版本化合同快照，而不是永久 addendum registry；本文件只是为降低一次性伪合并风险而设置的过渡精确 overlay。仍欠：把 OD 条款完整合并进新的合同正文与 walkthrough、重算并登记新版本 digest、按 roadmap §9 标注受影响 plan、让下游按新版本号引用。该债务未清前，任何下游不得声称 Q-new 已 `contract-updated`。

**OD-VER-4** 本文中的 “owner 授权” 指产品/运维 owner 的显式、可审计授权事实；执行入口只能是受信 host/pump 的 `CordisTxOwner` 控制路径，不是普通 SQL caller。授权事实、证据引用与 receipt 必须在相应 authority 锁内持久化。

**OD-VER-5** owner repair/reconcile/isolation 的控制与证据写入使用 v0 已有 `ReconcileTx` 的保守形状或未来完整合并时的等价 owner-control transaction：先锁相关 authority，再锁 episode/inverse/intent 行，验证 owner 授权与证据，写 receipt 和迁移事实后 COMMIT。外部 IO、process 执行和外部补偿仍必须发生在数据库事务外；本 addendum 不授权把 repair 的外部执行塞进该控制事务。

## 2. Supersession map

| Q-new | operative clauses | superseded/refined v0 位置 | 合并债务摘要 |
|---|---|---|---|
| Q-new-Z5-1 | OD-Z5-1.* | 第 2 章 `L-Raise` 行中“记录失败 outcome”的时点、`L-Begin` 行对失败后再次开启的准入空白、TB1.12/TB3 与失败重试/终态相关表述、§6.2 的 open 索引 | 需把 L-Raise/L-Divert 优先级、关闭时终态、关闭后 owner 授权新 episode 合并进规则表和五结局表 |
| Q-new-Z5-2 | OD-Z5-2.* | TB4.7/TB4.8/TB4.9/TB4.13 中 `inverse_failed` 只能阻塞或只有 pending/consumed 可 resumed 的形状、`InverseLedger` 状态集合、§6.2 的 open 索引 | 需定义 repair 状态迁移、receipt 链、`compensated_unknown` 对 suffix/close 的精确解锁条件 |
| Q-new-Z5-3 | OD-Z5-3.* | TB1.2/TB2.3/TB4.8–TB4.10/`L-Unload` 行/N-Z5-05/N-Z5-11 的无条件分段实现语气 | 需把“观测域隔离是 refinement 启用门槛”并入 W2/W3 走查与普通观察语义 |
| Q-new-Z5-4 | OD-Z5-4.* | TB1.4–TB1.6/N-Z5-01 被确认而非推翻；§6.2 的 open 索引 | 基本无语义冲突；需在完整合并时把 Q-new 引用改成已裁决条款 |
| Q-new-Z5-5 | OD-Z5-5.* | TB1.12/TB1.15/TB1.17、`L-Divert` 行、TB4.8 seal 逻辑中 process in-flight 接缝；并窄化澄清 TB5.4/TB5.9/N-Z5-15 的 drift-pending 不得仅凭历史 flip 吞掉已持久落点 | 需补 process landing→divert 的交错表和 target 翻回复用落点证明 |
| Q-new-Z5-6 | OD-Z5-6.* | TB4.5/TB4.6 对“无 row 即未提交”的保留期前提、SD-Z5-04/05/08 的证据需求 | 需定义 retention window、archive/tombstone 内容、GC authority 与未知债务扫描的完整合同条款 |
| Q-new-Z5-7 | OD-Z5-7.* | TB4.8 中 active acquisition 一律 defer 的封闭形状、TB1.15/TB1.17 late settle 语义 | 需把 `isolated_lost_intent`、owner 证据、late-result fence 与 seal 解锁条件合并 |
| Q-new-Z5-8 | OD-Z5-8.* | TB1.16/TB4.11/TB4.13/TB4.15/N-Z5-18 中“修复/隔离归 Q-new”的开放结尾 | 需定义外部逆 ownership 复核、对端条件执行证据、repair/isolation 解阻和降级 outcome 的完整状态机 |

## 3. 全局保守不变量

**OD-GEN-1** `unknown` 永不自动重试、永不自动重放副作用、永不因时间流逝自动变成 `not_sent` 或 `attempt_failed`。只有已提交同身份结果、可靠负证据、owner 授权的显式 repair/isolation，或有证据的人工/owner reconciliation，才能结算或隔离 unknown；这些路径必须保留审计链。新的独立逻辑执行身份本身绝不结算旧 unknown，只能在旧身份已被采信、证明未生效或合法隔离之后发起。

**OD-GEN-2** 缺失证据本身永远不证明“未提交/未执行/无效果”。只有在证据保留窗口仍有效、保留完整性可证明、且该路径的成功提交必然产生对应 row 时，库内原子路径才可按 v0 TB4.6 作负推断；窗口外、证据被清理、保留完整性不明或外部域不可判定时保持 `unknown` 债务。

**OD-GEN-3** 任何 repair/isolation/degraded close 都不得擦除原失败 receipt、dispatch/receipt 证据或 owner 授权链。审计记录是 append-only 逻辑证据；物理 GC 只允许在 OD-Z5-6 的条件下移除被归档副本，不得移除证明债务处置本身所需的 tombstone/archive 引用。

**OD-GEN-4** 关闭 episode 是终态写入点。只要 inverse/compensation/unknown debt 未按本文解除，最终 L-Unload 不得通过“查不到”“已超时”或“本地 fence 已存在”关闭；降级关闭只能在相应 OD 条款的证据条件满足时发生，且降级必须在关闭 outcome/receipt 中可见。

## 4. OD-Z5-1：activation failure、L-Divert/L-Raise 与失败 episode 终态

**OD-Z5-1.1** 确定且未处理的 activation 普通失败仍先按 v0 failure-commit 形状提交诊断：失败 attempt/错误边界回滚，诊断 receipt 与失败计数在边界外、外层事务内提交。该失败不得在同一调用树内自动重试；取消/FATAL/外层 PG ERROR 仍按外层 abort，不包装成普通 failure。

**OD-Z5-1.2** lifecycle 控制 adjudication 必须在独立 `LifecycleTx` 中先取 `CordisAuthority`，再取该 `Episode` FOR UPDATE，并在锁内重读最新 target、episode、guard、失败证据和已提交落点。若锁内发现 target 漂移同时成立，L-Divert 优先于 L-Raise；否则，且失败证据属于当前已提交 attempt/step、episode 处于可 raise 的 Reloading/activation 位置时，才允许 L-Raise。证据不足不得转移。

**OD-Z5-1.3** L-Raise 控制转移可以记录失败分类、诊断引用和 no-advance/progress 事实，但**最终失败 outcome 只在最终关闭 episode 的 L-Unload COMMIT 时落写并对普通观察者成立**。这精确 supersede v0 `L-Raise` 行中可能被读成 raise 时即写 episode 终态的表述；raise/retirement 中间的诊断不是最终 outcome。它不撤销 v0 五结局中 `attempt_failed` 作为单个 step/attempt 分类的 failure-commit 记录；被推迟到 close 的是 episode 级终态/清偿结论。

**OD-Z5-1.4** 失败 episode 关闭后不得自动 reset、原地 reopen 或复用其终端身份。针对同一 fiber 的失败后继 episode，只有显式 owner 授权可允许受信 host/pump 发起新的 L-Begin；新 episode 必须有新 episode/execution 身份，不能改写已关闭 episode 的 outcome 或 receipt。

## 5. OD-Z5-2：`inverse_failed` 退出、repair 与降级清偿

**OD-Z5-2.1** `inverse_failed` 禁止静默跳过、禁止删除或替换原 inverse descriptor、禁止把失败逆当作 consumed、禁止自动重试同一 inverse。它默认继续阻塞该 episode 的逆账本后缀与最终关闭，直到满足本条 owner-authorized repair/reconcile 条件。

**OD-Z5-2.2** 合法 repair 必须沿原 inverse identity `(fiber,episode,seq)`、原 `input_hash` 与 descriptor digest 追加证据；不得另起身份把原失败藏起来。owner 授权、失败 receipt、repair receipt、inspect/ownership 证据都以 append-only 逻辑链保留。执行 repair 的事务形状按 inverse 种类仍受 v0 事务树约束：库内逆不夹带外部 IO，外部逆另受 OD-Z5-8 约束。

**OD-Z5-2.3** 只有在 authority/episode/inverse 锁内重新验证 ownership、观测域与原 effect 身份，并有可核验证据证明数学逆精确成立且无非授权残余效果时，repair 结局才可写 `consumed`。`consumed` 写入仍必须与补偿/修复结果证据和 lifecycle progress 在同一顶层事务提交。

**OD-Z5-2.4** 若证据只能证明安全清偿、等效补偿或隔离，而不能证明数学逆精确成立，结局必须写 `compensated_unknown`，不得伪装成 `consumed`。`compensated_unknown` 只有在同时具备 owner 授权、可核验安全清偿/隔离证据、原失败 receipt 保留、以及“无残余效果或残余效果被明确隔离”的证明时，才可解除逆后缀/关闭阻塞；最终 close 必须把 Recovery exactness 降级及该逆身份写入 outcome/receipt。证据不足则继续阻塞。续跑/LIFO 前缀计算不得把它计入精确 `consumed` 前缀；只有在同一逆身份的这些解锁证据已经持久化后，选择器才可把它当作该逆的 degraded terminal 并继续后缀。

**OD-Z5-2.5** `compensated_unknown` 不是“unknown 可自动重试”的许可。它是对已有失败/补偿事实的降级结算分类；任何进一步执行只能由 owner 显式授权、沿可审计身份进行。

## 6. OD-Z5-3：逐逆 `RetirementTx` + 最终 L-Unload 的有条件 refinement

**OD-Z5-3.1** owner-delegated 裁决有条件接受把论文 L-Unload 的 accumulator 物理拆成“每条逆一个 `RetirementTx`（外部逆为 `CompensationSpan` 的最终 settle）+ 最终独立 `LifecycleTx(L-Unload)`”。该接受的条件是观测域隔离：普通观察者只能看到 episode 仍处于 `Unloading` 或最终关闭结果，不能读到并依赖部分补偿前缀；pending/consumed/inverse_failed/compensated_unknown 等分段中间态只对权威恢复/审计路径可见。

**OD-Z5-3.2** 若普通 SQL、其他 episode 或不受约束的读者能读到并依赖补偿前缀，则观测域隔离条件不成立，该路径不得宣称是论文 L-Unload 的精确 refinement。实施者不得靠把分段事实改名来通过；必须停下回设计/owner。该限制不授权改成“整 episode 一个长事务”或把外部 IO 放进事务。

**OD-Z5-3.3** 每次逆消费、外部补偿 settle/reconcile、以及最终关闭前，都必须在相应 authority 锁和 episode 锁内重新读取并验证 guard、relied、target/episode 状态、seal、inverse ledger 前缀与 compensation debt。不得沿用上一 `RetirementTx` 或取锁前快照。

**OD-Z5-3.4** 失败 episode 的最终 outcome 随最终关闭提交。分段期间的 failure diagnostic、repair receipt、compensation debt 或 degraded evidence 可持久存在，但在最终 close 前不构成对普通观察者可见的最终 outcome。

## 7. OD-Z5-4：v1 组合写入口开放面

**OD-Z5-4.1** v1 的组合写入口仅向受信 host/pump 的 `CordisTxOwner` 会话开放。每个顶层事务至多一个逻辑根入口；该会话负责 BEGIN/COMMIT/ABORT，并按 v0 的 fail-closed 校验证明首锁/上下文/隔离级正确。

**OD-Z5-4.2** v1 不向普通任意 SQL caller 开放直接组合写入口，也不承诺库内函数能替 caller 控制顶层事务边界。只有产品明确提出该需求时，才重开接口形态设计与合同升版；实施者不得通过隐藏 procedure、session 状态或后台 pump 旁路该裁决。

## 8. OD-Z5-5：process in-flight landing 与 L-Divert 接缝

**OD-Z5-5.1** process 路径的在飞 iteration 必须先到达持久结算边界：`ProcessSettleTx` 或足够证明结局的 `ReconcileTx` COMMIT。仅有 PLANNED/CLAIMED/DISPATCHED、宿主内存状态或外部 IO 未完成都不是落点。未决或 `unknown` 时，L-Divert 延后，不得把失联 iteration 当作未提交。

**OD-Z5-5.2** landing settle/reconcile 与 L-Divert 控制转移不是同一事务；外部执行本身不在任何数据库事务内。L-Divert 只能在独立 `LifecycleTx` 中、取得 authority 与 episode 锁后，根据最新 target 和已经提交的落点裁决。

**OD-Z5-5.3** 若锁内最新 target 仍使原 episode resolution 漂移，按已提交 landing 写 L-Divert，不重复执行、不改写该落点。若 target 已翻回并使 resolution 重新相干，则不写 divert；后续恢复复用该已提交落点作为最后已提交步。无论是哪种分支，缺失证据都不能被当成 landing 未提交。

**OD-Z5-5.4** 已提交 landing 若是失败结局，后续 lifecycle adjudication 按 OD-Z5-1 的 failure/L-Divert/L-Raise 优先级处理；若是 acquisition/process unknown 债务，仍按 OD-GEN-1/OD-GEN-2 阻塞或 reconcile，不自动重派。

**OD-Z5-5.5** “target 翻回时复用落点”只适用于已经发射并已有持久落点的 in-flight iteration 的 lifecycle adjudication：若锁内最新 target 与该 episode 的 committed view/ω 重新相干、pin/generation 前提仍成立、且无其他未决 drift/debt，则不得仅因历史上发生过一次 target flip 而继续把该已落地 iteration 当作 `resolution_drift_pending`。这不开放 transition 空隙内的新普通步准入；新步仍按 v0 TB5.4/TB5.9 fail-closed。若最新 target、pin、generation 或债务证据有任何不一致，继续 defer/drift，不复用落点。

## 9. OD-Z5-6：证据 retention、archive/tombstone 与 GC

**OD-Z5-6.1** v1 默认完整保留 step/retirement 结果证据、`step_key`、idempotency key/input_hash、dispatch/receipt/reconcile 证据、owner intervention receipt 与 inverse/compensation 债务证据。策略定义的 reconciliation window 内、或任何相关 unknown/debt/未关闭 episode/未清偿 inverse 仍存时，禁止 GC。

**OD-Z5-6.2** 窗口外的物理清理也只能在相应 domain authority 锁内先写入并提交可核验 archive 或 tombstone 后进行。archive/tombstone 至少必须能按原稳定身份回答：原 execution/attempt/step/inverse 身份、不可变 input_hash、已观察到的 outcome/证据引用、清理时间与 authority 证据；对稳态步还必须能按原身份证明原执行已结束。只证明“记录已清理”的 tombstone 不具备对账证明力。

**OD-Z5-6.3** 清理动作本身必须留下可审计 receipt，并把 archive/tombstone 的保留身份纳入后续 `resolve_commit_unknown`/inspect 路径。窗口外查无 row、archive 不完整、negative evidence 不完整或无法证明原执行已结束时，结果保持 `unknown` 或人工/owner reconciliation；不得按“没有记录”重放。

**OD-Z5-6.4** 对纯 PG 原子路径，v0 TB4.6 的“无 row 可证未提交”仅在窗口内且证据完整保留的前提仍成立时可用；一旦进入 archive/tombstone 世界，该负推断必须由 archive 的完整性与原身份负证据重新支撑。

## 10. OD-Z5-7：失联 process intent 的 owner 核销/隔离

**OD-Z5-7.1** planned/claimed/dispatched/unknown 的 process intent 失联后，只有显式 owner 授权可在 `CordisAuthority` 与相关 episode/intent 锁内写 `isolated_lost_intent` 或等价的隔离事实。写入时必须附 owner 授权身份、inspect/fence/evidence 引用、audit receipt 与同 idempotency identity 的 late-settle fence。

**OD-Z5-7.2** 合法证据只有两类：(a) 可靠负证据，能证明该 intent 未执行、不可能再执行或不可能再产生效果；(b) 无残余效果的隔离证据，能证明即使对端曾执行，其效果已被排除在相关观测域之外。仅超时、仅本地无响应、仅“进程看起来死了”都不是充分证据；缺少上述证据时继续 defer/unknown，不 seal、不 close。

**OD-Z5-7.3** late settlement/late response 必须被同 idempotency identity 的 durable fence 封堵或降为只读证据，不得二次生效、不得改写已隔离事实。若本地 fence 只能封堵 PG 内迟到结算、而对端仍可能落效，则风险未解除；seal 或关闭必须继续等待对端证据或满足 OD-Z5-7.2(b) 的隔离证明。

**OD-Z5-7.4** 满足本条证据条件后，`isolated_lost_intent` 可不再阻塞 inverse intake seal；该事实、证据和 owner 授权仍必须保留到最终 close 及其审计 retention 窗口之后，并受 OD-Z5-6 的 GC 限制。

## 11. OD-Z5-8：provider/process/外部逆 compensation/unknown 台账

**OD-Z5-8.1** 外部逆在 `CompensationIntentTx` 前/内必须完成所有可由 PG 事实判定的 ownership 校验；在最终 `CompensationSettleTx` 或 `ReconcileTx` 使逆 consumed、compensated/degraded 或解除阻塞前，必须在 authority/episode/inverse 锁内复核 PG ownership 与 inverse identity/input_hash/fence。任何一步失败或证据不足都不得写 consumed。

**OD-Z5-8.2** 对外部资源本身，本地行锁不能证明跨系统所有权或条件执行。写 `consumed` 需要取得对端条件执行的可验证证据：证据必须绑定原 inverse identity、execution/attempt/idempotency/fencing 身份、input_hash/摘要与“只在 ownership/条件仍成立时生效”的执行结果。普通 ACK、裸日志或本地 dispatch 事实不足时保持 debt/unknown。

**OD-Z5-8.3** 明确失败写 `compensation_failed`；unknown 写 compensation/unknown debt。两者都阻塞该逆后续逆和最终 close，且不得自动新派、自动重试、自动跳过或自动降级。`unknown` 只有在原 settle/reconcile 已提交证据被采信、对端可靠负证据成立、或 owner 授权 repair/isolation 满足本条的可靠负证据/无残余效果隔离与审计条件时才退出。

**OD-Z5-8.4** owner 授权 repair 或 evidence-backed isolation 可解除阻塞，但必须保留原 failure/unknown receipt 与新证据链。若只能证明安全清偿/隔离而不能证明精确逆，关闭时按降级 Recovery exactness 写 outcome/receipt；若证据不足则继续阻塞。本地 fence 只封堵迟到 settle，不证明对端不会落效；对端仍可能落效时不得 seal/close。

## 12. Source-decision concordance

下表是本文对 Oracle 详细 lane 的逐项压缩对照，用于审计“有没有偷偷扩大裁决”。它不是第二份 canonical 台账；canonical 状态仍在 `transaction-boundary-v1-q-new.md`。

| Q-new | Oracle 详细 lane 裁决要点 | 本文落点 |
|---|---|---|
| Q-new-Z5-1 | activation 失败先提交诊断；锁内 target 漂移优先 L-Divert，否则 L-Raise；关闭写终态；关闭后仅 owner 授权新 episode | OD-Z5-1.* |
| Q-new-Z5-2 | owner 授权沿原逆身份修复并保留 receipt；精确逆 `consumed`，安全清偿/隔离 `compensated_unknown`，证据不足阻塞 | OD-Z5-2.* |
| Q-new-Z5-3 | 有条件接受逐逆 + 最终 L-Unload；普通观察只见 Unloading；每次消费/关闭锁内重查；失败 outcome 随关闭 | OD-Z5-3.* |
| Q-new-Z5-4 | v1 仅受信 host/pump；每顶层事务至多一个逻辑根入口；普通 SQL caller 需求重开 | OD-Z5-4.* |
| Q-new-Z5-5 | 在飞 iteration 先持久结算，未决延后 L-Divert；锁后按最新 target/已提交落点；target 翻回复用落点 | OD-Z5-5.* |
| Q-new-Z5-6 | 默认完整证据；窗口内/债务未决禁 GC；窗口外权威锁下 archive/tombstone；缺完整负证据保持 unknown | OD-Z5-6.* |
| Q-new-Z5-7 | owner 在权威锁下凭可靠负证据/无残余隔离核销；保留 receipt、封堵 late settle；仅超时 defer | OD-Z5-7.* |
| Q-new-Z5-8 | 复核 PG ownership；对端条件执行可验证证据；失败/unknown 阻塞后续逆和 close；owner repair/有证据隔离解阻，降级随关闭 | OD-Z5-8.* |

## 13. 明确未合并/未证明事项

1. 本 addendum 没有把 OD 条款逐字合并进 v0 的五章合同、BNF、规则表、W1–W4 走查或 SQL 伪码；这是一项刻意保留的合并债务，因为该合并会触碰 46 条 TB 条款、分段退役可观察性、process landing、retention/GC 与外部逆状态机，直接伪合并风险高于精确 overlay。
2. 本 addendum 不证明观测域隔离在物理 schema/执行器中可实施；OD-Z5-3.2 明确把它作为 refinement 启用门槛。特别是，若 receipt/补偿目标行/普通 SQL 读面本身会暴露逐逆前缀，完整合并必须划分普通观察面与权威恢复/审计读面；本 addendum 不假装该物理隔离已经存在。
3. 本 addendum 不定义 retention window 的具体时长、archive 字节格式、owner 授权的物理载体或外部对端证据格式；这些必须在完整合同合并/A 线实施 plan 中补齐。
4. 本 addendum 不改变 Z1b schema、Z2 envelope、roadmap 或 risk register；这些归其他工作线/后续级联处理。
5. structural checker 只能检查本文与 canonical ledger 的结构、引用和保守关键词，不是语义证明。
