# v26 事务边界合同 `transaction-boundary-v1`

日期：2026-12-03 · 版本签章：**v0-draft**（草案内容快照已冻结；下游引用按 roadmap §9.3 自动继承草案地位） · 适用计划：`docs/plans/v26-z5-transaction-boundary-contract-plan-2026-12-03.md` · 地位：组合面数学到 SQL 事务形状的**逻辑映射合同**；不定义物理 schema。

> 本合同只使用逻辑符号。`CamelCase` 名称是逻辑关系、锁角色或状态集合，不是 DDL 表名；物理映射归 Z1b/A 线/B 线各 plan。任何实现不得把本文的逻辑名称当作物理 schema 已经存在的证据。

## 文件头：digest 输入全集

本草案的 digest 输入全集定义为以下七项的 canonical UTF-8/LF 字节流；`sha256` 只固定本草案编写时读取的上游输入，不声称这些上游文件已冻结：

| 输入 | 身份 | 本草案读取到的 SHA-256 |
|---|---|---|
| 本合同正文 | `v26/contracts/transaction-boundary-v1.md`（canonical UTF-8/LF，最终 digest 计算时排除本行自身） | `7ea431c660fbf898eb740483579085bcd4d918be8cc9178e237d1bbdf32ecc02` |
| 组合面设计 | `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md` | `8edf6ae85318e4d2b4dc3e5c39a1d5ea8251143a954c83cb662bfdb5d51839b5` |
| 执行引擎设计 | `v26/designs/pgwasm-1.0-engine-2026-12-03.md` | `6f73d86c203f6861712990af78bcd1453cac03686784a549b4a7379fa6169efa` |
| 底座设计 | `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md` | `ac2e0b020b47415bad6045d11fb24337f27622a2ffd5352b626aa7a41c81a4c3` |
| Z5 plan | `docs/plans/v26-z5-transaction-boundary-contract-plan-2026-12-03.md` | `2a202520f92b5ae5b414c8845b85721a92d8e1e17cdc276751a536807cd44111` |
| arXiv 论文权威版本 | arXiv:2608.25512v1 §4.2–§4.3；本地转换快照仅作检索参考 | 快照 `d6e25814d79149e056028cd4edfb157b27a3a216efb8fa6701da224c4b9ad86c` |
| Oracle 双 lane 前置裁决导出 | `prompt-exports/oracle-plan-2026-12-03-231601-new-chat-514bd0-0546.md`；**建议性证据，不是权威来源** | `e27ff180c96415f02ab375fbcacb8d3037e4ba7e78707623d5974fc400355fec` |

出处标注约定：

- `【来源：…】`：断言可由设计稿/论文/plan 直接支撑；
- `【新增裁决：N-Z5-n；依据：…】`：设计稿空白，本合同为 v1 做出的保守裁决；这些条目汇总在第 6 章；
- `【Q-new：Q-new-Z5-n】`：不能凭现有设计稿无歧义裁决，禁止实施者单方面解释；问题正文见 `transaction-boundary-v1-q-new.md`。

## 逻辑符号与固定术语

| 逻辑符号 | 含义 | 主要出处 |
|---|---|---|
| `CordisAuthority` | Cordis 域 singleton 权威行/锁角色；串行化目标变更、规则推进、逆消费、发布切换 | r2 §13 红线 2 |
| `CadAuthority` | CAD 域 singleton 权威行/锁角色；串行化代次分配、发布、lease 封存/GC 裁决 | 底座 §3.3 |
| `FiberRegistry` | fiber 声明、parent、retired、lifecycle 控制字段的逻辑集合 | r2 §3 L-Facts |
| `Episode` | fiber episode、committed view、outcome、开闭状态、`inverse_intake_sealed` 状态 | r2 §3、§9；seal 精确化 N-Z5-12 |
| `PinC` | Cordis pin：`(consumer_fiber, consumer_episode, key, provider_fiber, provider_episode, contract_digest)` | r2 M3 |
| `InverseLedger` | `(fiber, episode, seq)` 逆账本及 pending/consumed/inverse_failed 状态 | r2 M1/M2、§5.3 |
| `EffectJournal` | effect 事实、所有权身份、观测域声明 | r2 §5.1、§5.3 |
| `ReceiptJournal` | 步/attempt/逆/对账 receipt 与诊断证据 | r2 §5.2、§7、pgwasm §8 |
| `AcquireIntent` | process 路径 acquisition intent/claim/dispatch/receipt/reconciliation 事实 | r2 §7 |
| `CompensationIntent` | provider/外部逆补偿的 intent/claim/dispatch/receipt/reconciliation 事实 | r2 §5.3/§7；精确化 N-Z5-18 |
| `EffectTarget` | 逆观测域内 DB 行、cell、reservation 等目标的逻辑抽象 | r2 §5.3 |
| `KeyRegistry` | contract key、mutability 分类、provision 路由的逻辑集合 | r2 §8、§10 |
| `LifecycleProgress` | rule/step/progress 计数与最近已提交步身份 | r2 §9.2、§13 |
| `StepCheckpoint` | 按 `step_key+input_hash` 查得的原提交结局/幂等证据 | r2 §7.5；精确化 N-Z5-08 |
| `AdmissionState` | 步边界准入投影：caller target/ω、pin digest、provider lifecycle、retire-requested 输入 | 本合同逻辑投影；N-Z5-15 |
| `GenerationAllocator` / `CadRelease` / `CadLease` | CAD 输入代次分配、发布 watermark、查询 lease | 底座 §3.3 |

固定术语：

- **组合事务**：一棵库内嵌套调用树共享的顶层 PG 事务；逻辑类型为 `InvokeRootTx` 或承载该根步的 `LifecycleTx`。【来源：r2 §5.2、§6.2 A3；pgwasm §3.3】
- **错误边界**：PG 内部子事务。它不是独立连接、不是独立顶层事务、没有独立 COMMIT；只提供局部回滚与错误捕获边界。【来源：pgwasm §3.3、§4 F2】
- **失败提交（failure-commit）**：普通可分类失败使对应错误边界回滚，但诊断 receipt/失败标记写在该边界之外、同一外层事务内，并由外层事务提交。【来源：r2 §5.2、§9.4；pgwasm §3.3；精确落点为新增裁决 N-Z5-04】
- **外层 abort**：顶层事务整体 ROLLBACK 或因取消/FATAL/未捕获 PG ERROR 等价失败；该事务内全部权威写入消失。【来源：r2 §9.4、§12；pgwasm §4 F5】
- **三态**：失败、回滚、退役三个事务行为类。**五结局**：`succeeded/not_sent/attempt_failed/aborted/unknown` 闭集。【来源：Z5 §2.3；r2 §9.4】

---

# 第 1 章 事务树 BNF

## 1.1 形式层级

```text
TopTx            ::= LifecycleTx | InvokeRootTx | ProcessIntentTx
                   | ProcessControlTx | ProcessSettleTx
                   | CompensationIntentTx | CompensationControlTx | CompensationSettleTx
                   | RetirementTx | PublishTx | ReconcileTx

LifecycleTx      ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     RulePrecondRead
                     [ StepBoundary(root) ]
                     RuleControlWrite
                     ( COMMIT_TOP | ABORT_TOP )

InvokeRootTx     ::= BEGIN_TX(Isolation=RootIsolation)
                     LockConsumerEpisodeAdmission(FOR_SHARE)
                     CaptureStepContext
                     [ LockSharedMutableKeys(canonical_order) ]
                     StepBoundary(root)
                     RootFinalReceiptWrite
                     ( COMMIT_TOP | ABORT_TOP )

ProcessIntentTx  ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockConsumerEpisodeAdmission(FOR_SHARE)
                     ValidateNotRetiringOrSealed
                     WriteAcquireIntentPLANNED
                     COMMIT_TOP
                     ;; dispatch 发生后不持数据库事务；
                     ;; PLANNED 身份由逻辑唯一性约束保护，不靠 sequence 最大值

ProcessControlTx ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     ValidateOwnerFenceAndIdentity
                     WriteProcessControlFact(CLAIMED | DISPATCHED)
                     COMMIT_TOP

ProcessSettleTx  ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     ValidateFenceAndIdentity
                     WriteReceiptAndSettlement
                     ( COMMIT_TOP | ABORT_TOP )

ProcessStepSpan  ::= ProcessIntentTx
                     ProcessControlTx+
                     ExternalExecWithoutDbTx
                     ( ProcessSettleTx | ReconcileTx+ )
                     ;; 不是单个事务；DISPATCHED 是发送前持久边界；
                     ;; 逻辑步的持久边界在 settle/reconcile COMMIT

CompensationIntentTx ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     ( WriteDeferReceipt
                     | EnsureInverseIntakeSealed
                       LockInverseRow
                       ValidateInversePendingAndFence
                       WriteCompensationIntentPLANNED )
                     ( COMMIT_TOP | ABORT_TOP )
                     ;; external compensation 派发后不持数据库事务

CompensationControlTx ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     ValidateOwnerFenceAndIdentity
                     WriteCompensationControlFact(CLAIMED | DISPATCHED)
                     COMMIT_TOP

CompensationSettleTx ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     LockInverseAndCompensationIntentRows
                     ValidateFenceAndIdentity
                     WriteCompensationEvidenceAndLocalProjection
                     InverseOutcomeWrite
                     LifecycleProgressWrite
                     ( COMMIT_TOP | ABORT_TOP )

CompensationSpan ::= CompensationIntentTx
                     CompensationControlTx+
                     ExternalExecWithoutDbTx
                     ( CompensationSettleTx | ReconcileTx+ )
                     ;; 不是单个事务；DISPATCHED 是发送前持久边界；
                     ;; 逆消费只在 settle/reconcile COMMIT 生效

RetirementTx     ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockCordisAuthority
                     ( WriteDeferReceipt
                     | EnsureInverseIntakeSealed
                       SelectOneInverse
                       [ OwnershipValidate ]
                       [ CompensationBoundary ]
                       InverseOutcomeWrite
                       LifecycleProgressWrite )
                     ( COMMIT_TOP | ABORT_TOP )

PublishTx        ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockDomainAuthority(CordisAuthority | CadAuthority)
                     ValidateCandidate
                     SwitchPublishOrTarget
                     COMMIT_TOP

ReconcileTx      ::= BEGIN_TX(Isolation=READ_COMMITTED)
                     LockRelevantAuthority
                     InspectDurableIdentity
                     WriteReconciliationEvidence
                     ( COMMIT_TOP | ABORT_TOP )

StepBoundary(a)  ::= SUBXACT_BEGIN
                     StepExec(a)
                     { HostCallback ; StepBoundary(child) }
                     ( SUBXACT_RELEASE | SUBXACT_ROLLBACK )

CompensationBoundary ::= SUBXACT_BEGIN
                     InterpretOneInverse
                     ( SUBXACT_RELEASE | SUBXACT_ROLLBACK )
```

**TB1.1** 十一类 `TopTx` 彼此并列；lifecycle/retirement/publish/reconcile 不嵌套在组合事务内。它们可以包含一棵调用树，但该调用树只通过 `StepBoundary` 嵌套，不产生第二个顶层事务。【来源：Z5 §2.1；r2 §5.2；pgwasm §3.3】

**TB1.2** `LifecycleTx` 覆盖九规则及 L-Raise 的控制转移本身；`RetirementTx` 只覆盖一条 **host-native/wasm 库内可执行逆** 的所有权校验、解释、结果标记与该步 lifecycle progress。provider/process/外部逆不走这个单事务执行形状，而走 `CompensationSpan`；其最终 `CompensationSettleTx` 只把本地补偿投影、消费标记与 progress 原子落定，不声称外部动作与 PG 原子。逆清零后的最终关闭是另一次 `LifecycleTx(L-Unload)`。【新增裁决：N-Z5-05；依据：r2 §12 第 5 条要求逆条目状态机续跑，r2 §13 要求逆消费/补偿/progress 同事务，Z5 W2 预设 n+1 崩溃点；外部逆切分为 N-Z5-18】

**TB1.3** `InvokeRootTx` 是稳态根步或受信入口调用树的组合事务；嵌套调用共享同一顶层事务。`ProcessIntentTx`/`ProcessControlTx`/`ProcessSettleTx` 适用于 process body/外部 IO acquisition；`CompensationIntentTx`/`CompensationControlTx`/`CompensationSettleTx` 适用于 provider/process/外部逆补偿；外部执行本身不处于数据库事务内。【来源：r2 §5.2、§7.1、§7.4；底座 §5.3】

## 1.2 owner 与纯 SQL 可行性边界

**TB1.4** 所有顶层事务由受信 host/pump SQL 会话（逻辑角色 `CordisTxOwner`）开启、提交或回滚。嵌套 caller、pg_cordis 函数体、pgagent_wasm 引擎都不拥有 BEGIN/COMMIT/ROLLBACK 控制权；它们只能校验调用上下文、使用错误边界、写入被授权事实并返回错误值。【新增裁决：N-Z5-01；依据：r2 §3「调用方事务就是执行帧」、pgwasm §3.3「步在调用者事务内」、pgwasm §9 `execute_step` 直调限管理角色、pgwasm §15.2 组合面纯 SQL】

**TB1.5** v1 首发只开放受信入口：`CordisTxOwner` 每个顶层事务至多调用一个逻辑根入口，然后 COMMIT 或 ABORT。普通任意 SQL caller 若可直接调用写入口，纯 SQL 扩展无法替其强制事务边界；该需求不属于 v1 开放面，若产品要求开放则进入 Q-new-Z5-4。【新增裁决：N-Z5-01；Q-new：Q-new-Z5-4】

**TB1.6** pg_cordis/pgagent_wasm 入口必须 fail-closed 校验：调用者角色可信、隔离级符合事务类型、首语句已按本合同取相应权威锁或捕获步上下文、同一顶层事务不存在前序根步。校验失败只拒绝调用，不尝试替调用者控制事务。【新增裁决：N-Z5-01；依据：pgwasm §9 机制/策略倒置与直调角色边界】

## 1.3 错误边界、锁与 receipt 位置

**TB1.7** 错误边界是内部子事务，不是独立事务：它没有独立连接或独立提交；按 PostgreSQL 子事务机制，子边界回滚只撤销该边界内的写入与该边界内新取得的锁，成功释放后其写入与锁由父事务承接；外部可见性仍等待顶层 COMMIT。锁所有权细节是实现必须按锁定 PostgreSQL 版本复核的机制事实，不是本合同新发明的语义。【来源：pgwasm §4 F2；pgwasm §6.3「内部子事务只作错误边界，不是独立连接或独立事务语义」；PostgreSQL 子事务/锁机制事实】

**TB1.8** 权威锁必须在任何可回滚 attempt/补偿边界之前取得。若权威锁在错误边界内取得，该边界回滚会释放锁，违反「失败提交仍持权威锁写失败标记」的形状。【新增裁决：N-Z5-07；依据：r2 §13 红线 2 与 pgwasm §4 F2 的锁所有权落地要求】

**TB1.9** 子 attempt 的诊断 receipt 不写入子错误边界；它在子边界回滚后先作为不透明诊断字节保留在宿主执行帧内存中，由根步上下文在最接近顶层事务的存活帧统一写入 `ReceiptJournal`。因此祖先边界随后回滚不会造成「部分祖先内可见、部分不可见」的半 receipt 形状；外层 abort 时 receipt 仍随外层事务消失。【新增裁决：N-Z5-04；依据：r2 §5.2 要求 receipt 在错误边界之外、外层事务之内，且 r2 §5.2 要求失败 attempt 的诊断 receipt 保留】

**TB1.10** 普通可分类失败走 failure-commit：回滚失败 attempt/补偿边界，外层事务提交诊断 receipt、失败标记与必要的 attempt 计数。`QUERY_CANCELED`、statement timeout、FATAL、postmaster/backend 退出信号、外层 PG ERROR 与外层 abort 不得被包装成可吞噬的普通 failure-commit；清理后必须重抛或使外层事务失败。【来源：r2 §5.2、§9.4；pgwasm §4 F5；失败提交精确结构为新增裁决 N-Z5-04】

**TB1.11** v1 禁止同树自动重试同一失败 op。父步可以按合同处理 typed error、选择另一个显式声明的操作或传播错误；若要重试同一逻辑步/op，必须由受信宿主在新的步边界开启新顶层事务、新 attempt、新 fresh instance，并按当时 resolution 重新解析。【新增裁决：N-Z5-03；依据：底座 §5.7「重试是新 attempt、新实例、按当时 resolution 重新解析」与「嵌套调用继承父步上下文，不重查 latest」；r2 §7.1「重试必须产生新 attempt」；pgwasm §3.1 fresh instance per attempt】

## 1.4 步/事务粒度

**TB1.12** 对 wasm/库内纯计算路径，lifecycle 规则步的每次推进（含 O-* 控制写入、L-Begin、一次 L-Iter、L-Finish、L-Divert、L-Leave、L-Raise 转移、最终 L-Unload 关闭）各占一个 `LifecycleTx`；一个 `LifecycleTx` 至多推进一个规则步，不批处理。process body 规则步是 `ProcessStepSpan`：intent 先独立提交，外部执行不持事务，settle/reconcile 事务提交时才形成该逻辑步的最后已提交边界；进度、effect/逆与 receipt 在 settle/reconcile 事务内落定，不在 intent 事务内提前前进。【新增裁决：N-Z5-02；依据：r2 §7.1 intent 先提交再派发、r2 §7.4 状态迁移、r2 §9.2 崩溃后从最后已提交 step 续跑、r2 §13 红线 2、底座 §5.7 步边界语义】

**TB1.13** 稳态库内根步各占一个 `InvokeRootTx`；同一根步内的嵌套调用不是新顶层事务，只是子错误边界。process 步不适用该等式：intent、事务外执行、settle/reconcile 分别是不同事务/非事务区间；因此对 process 步，「一步一事务」应读作「一步一个最终 settle/reconcile 提交点」，而不是否认 intent 事务的存在。【来源：r2 §5.2、§7.1、§7.4；pgwasm §3.3；一根步一事务的受信入口规约为新增裁决 N-Z5-02】

**TB1.14** 步边界与事务嵌套层数解耦：嵌套调用、单条 SQL、host import 不自动形成新步边界；只有顶层 COMMIT 成功才使该步成为崩溃恢复意义上的最后已提交步。【来源：底座 §5.7；r2 §9.2】

**TB1.15** `ProcessIntentTx` 虽短，也必须先对 consumer `Episode` 取 `FOR SHARE` 并验证未 retiring/sealed，再插入 PLANNED intent；该锁在 intent COMMIT 后释放，跨外部 IO 的在飞性由已提交 intent 本身表达。若该入场验证失败，拒绝发生在逻辑 process step 实例化之前：不写 PLANNED/intent、不占 `not_sent` 五结局、也不产生 unknown 债务；只有 PLANNED 已提交后在 dispatch boundary 前取得可信负证据，才进入 `not_sent`。v1 中凡写权威逆/effect/progress 的 `ProcessSettleTx`/`ReconcileTx` 都先取 `CordisAuthority`；这比最小必要锁更保守，但换来首发可判定的单权威写序。【新增裁决：N-Z5-13/N-Z5-14；依据：r2 §7.1 intent 先提交、r2 M5 inertia、r2 §13 单权威写入纪律】

**TB1.16** provider/process/外部逆补偿不得在外层 `RetirementTx` 内执行外部 IO。v1 对它使用与 acquisition 相同的持久化形状：`CompensationIntentTx` 先提交 intent/fence/idempotency 身份，外部补偿不持数据库事务，`CompensationSettleTx` 或 `ReconcileTx` 才把 receipt、本地补偿投影、inverse outcome 与 lifecycle progress 原子写入。外部补偿成功只是证据使然的结算；若证据缺失或 inspect 不可判定，inverse 保持 pending 并挂 compensation/unknown 债务，不得自动重放。【新增裁决：N-Z5-18；依据：r2 §5.3 第4条 provider/外部逆进 compensation/unknown 台账、r2 §7.5–§7.6 不声称跨系统原子性、AGENTS 外部 IO 不进数据库事务】

**TB1.17** `CLAIMED` 与 `DISPATCHED` 在 v1 中各占独立短 `ProcessControlTx`/`CompensationControlTx`，且 `DISPATCHED` 必须在实际外部发送前 COMMIT；它只是「已越过派发边界」的持久事实，不证明对端已收到或执行。crash 若发生在 DISPATCHED COMMIT 前，则外部发送尚未被授权，可按协议收敛到 `not_sent`/未执行分支；crash 发生在 DISPATCHED COMMIT 后，即使宿主本地认为“可能还没来得及 send”，恢复者也不得凭内存猜测，只能按 inspect/负证据判 `not_sent`、按合法 response settle，否则保持 `unknown` 债务。任何发送、进程 IO、网络 IO 都不得发生在这些事务内。v1 把合法 response 的 durable receipt 与后续 settle/acquired 账本结论合并在同一个 settle tx 原子写入；不开放一个可长期停留的 `RECEIPTED` 但未 settle 中间态。控制面 `not_sent` 只描述该次 dispatch attempt，不 retroactively 改写原 process 步或原逆的身份。【新增裁决：N-Z5-19；依据：r2 §7.1/§7.4 的状态迁移、r2 §7.4 `DISPATCHED` 只表示 committed dispatch boundary、AGENTS 外部 IO 不进数据库事务】

---

# 第 2 章 九规则事务包络表

规则 ID 采用 arXiv v1 §4.2/§4.3 的九个基础/生命周期规则：`O-Insert/O-Retire/O-Remove/L-Begin/L-Iter/L-Finish/L-Divert/L-Leave/L-Unload`；`L-Raise` 按 Z5 要求单列扩展。表中「写集」全部是逻辑符号。

| 规则 | 启用时事务与隔离级 | 首锁/后续锁与读取 | 成功写集 | 失败/回滚形状 | 成功提交边界 | 出处 |
|---|---|---|---|---|---|---|
| O-Insert | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority` FOR UPDATE；读 `FiberRegistry` 检查 fresh name、parent、provision disjoint | 新增 fiber 控制项 Inactive(⊥)、空 provision 状态、必要 admission receipt；若注册发生在 effect 内，同 tx 写 O-Retire 逆描述符 | 任一前提失败不写权威事实，仅可在同 tx failure-commit receipt；外层 abort 零残留 | 单次插入控制写入完整 COMMIT 后才可见 | arXiv v1 §4.2 O-Insert/Definition 47；r2 M11；N-Z5-02 |
| O-Retire | `LifecycleTx`; READ COMMITTED; pump/编排驱动 | 首锁 `CordisAuthority` FOR UPDATE；读 `FiberRegistry` 确认 fiber 存在 | 设置 retired 目标事实；写 lifecycle progress/receipt；不直接删除账本 | 失败只提交诊断或整体 abort；不允许部分 retired 可见 | retired 事实与 progress 同 tx COMMIT | arXiv v1 §4.2 O-Retire；r2 §13 红线 2 |
| O-Remove | `LifecycleTx`; READ COMMITTED; pump/编排驱动 | 首锁 `CordisAuthority` FOR UPDATE；读 retired、Inactive、无 child pointer | 移除在线 fiber 控制项/vestigial 入口；历史 receipt/effect 事实不伪装成被擦除 | 前提不满足拒绝；外层 abort 零变更 | 只有全部前提核验与移除同 tx COMMIT | arXiv v1 §4.2 O-Remove |
| L-Begin | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority` FOR UPDATE；读 target、Inactive(⊥)、依赖满足 | 开 `Episode`、冻结 committed view、建立 `PinC`/relied 事实、写 progress；wasm 路径无 spawn | 失败不写 episode；receipt 可 failure-commit；abort 零残留 | episode/pin/progress 同 tx COMMIT | arXiv v1 §4.3.2 L-Begin；r2 §9.1；M3 |
| L-Iter | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority` FOR UPDATE；再锁该 `Episode` FOR UPDATE；步边界重校验 target=ω 与 pin；随后执行一个 activation iteration | 成功：effect+逆描述符+步 receipt+progress+下一迭代状态同 tx；失败：该 attempt 边界回滚，诊断 receipt/attempt 计数 failure-commit，并按 L-Raise 转移 | attempt 局部 effect/逆/progress 回滚；取消/FATAL/外层错误走 abort，不得吞噬 | 一个 iteration 的全部成功事实与控制进度恰好同 tx COMMIT | arXiv v1 §4.3.2 L-Iter；r2 §9.2、§13；底座 §5.7；N-Z5-02 |
| L-Finish | `LifecycleTx`; READ COMMITTED; pump 驱动 | 同 L-Iter（含 episode FOR UPDATE）；另核验 totality `dom(σ)=p` | 最后一 iteration effect+逆+receipt+progress 同 tx，并把 episode 置 Active | 普通失败按 L-Raise；totality 缺 key 是确定失败；abort 零残留 | totality 核验与 Active 转移同 tx COMMIT | arXiv v1 §4.3.2 L-Finish；r2 M10、§9.1 |
| L-Divert | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority`；再锁该 `Episode` FOR UPDATE，以此排空已入场库内步；在已提交步边界重读 target≠ω 与当前 episode/ledger | 置 Reloading→Unloading、保留已累积 inverse ledger/committed view、记录 divert reason/progress/receipt；不写新 iteration 的 effect/逆 | 前提不成立不得转移；已提交步保持已提交；取消/FATAL/外层错误走 abort；逆消费留待后续逐条 RetirementTx | 转移控制事实与 progress 同 tx COMMIT；不夹带任何逆消费 | arXiv v1 §4.3.2 L-Divert；底座 §5.7；精确切分 N-Z5-05 |
| L-Leave | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority`；再锁该 `Episode` FOR UPDATE，以此排空已入场库内步；读 Active、target≠ω | 置 Unloading、撤出新 provision 可见性、保留 committed view/pin、写 progress/receipt | 失败不部分撤可见性；abort 零残留 | Unloading 转移同 tx COMMIT；逆消费不在此 tx | arXiv v1 §4.3.1 L-Leave；r2 M3/M4；N-Z5-05 |
| L-Unload | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority`；再锁该 `Episode` FOR UPDATE；重读 Unloading、建立或确认 inverse_intake_sealed、¬relied、inverse ledger 全部 consumed 且无 inverse_failed、关闭前提 | 关闭 episode、丢弃 committed view/`PinC`、写最终 outcome/progress/receipt；本 tx 不消费任何逆 | 任一前提失败不关闭；若 ledger 有 pending 则输出下一 RetirementTx 而非跳过；abort 零残留 | 最终关闭单独 COMMIT；发生在最后一条逆成功消费之后 | arXiv v1 §4.3.1 L-Unload；r2 M4、§12 第5条；分段语义 N-Z5-05/N-Z5-11 |
| L-Raise（扩展） | `LifecycleTx`; READ COMMITTED; pump 驱动 | 首锁 `CordisAuthority`；再锁该 `Episode` FOR UPDATE；确认 Reloading、失败证据属于当前 attempt/step | 记录失败 outcome、置 Unloading、保留 accumulator/ledger、写诊断 receipt/progress；不消费逆 | 证据不足不得转移；顶层 abort 时失败证据也消失，恢复后只能按最后已提交事实重建 | 失败转移单独 COMMIT；后续逐逆退役 | arXiv v1 §4.3.4 L-Raise；r2 §9.2–§9.4；完整出口 Q-new-Z5-1 |

**TB2.1** 上表每条规则的 effect、逆描述符、receipt、lifecycle progress 若属于成功路径，必须在同一个顶层事务提交；不得把 effect 与逆描述符拆到两个事务。【来源：r2 M1、§5.1、§13】

**TB2.2** 上表「读 target/guard/episode/ledger」均发生在取得 `CordisAuthority` 之后；READ COMMITTED 下锁后重新读取，不得把取锁前普通快照当作准入或关闭依据。凡 lifecycle 事务要改变既有 episode 状态/进度或关闭 episode，还必须按 TB5.8 在 authority 后取该 `Episode` FOR UPDATE。【新增裁决：N-Z5-07/N-Z5-13；依据：r2 §13 红线 2、底座 §3.3 锁内分配纪律、r2 M5 inertia】

**TB2.3** 退役逆消费不并入 L-Leave/L-Divert/L-Raise 的控制转移事务；控制转移只改变状态机位置，后续每个 `RetirementTx` 恰好消费或失败标记一条逆。【新增裁决：N-Z5-05；依据：r2 §12 第 5 条状态机续跑、Z5 W2】

---

# 第 3 章 三态行为表

## 3.1 三态 × 事实矩阵

| 三态 \ 事实 | effect 行 | 逆条目 | 逆消费标记 | receipt | intent | pin | generation/progress 推进 |
|---|---|---|---|---|---|---|---|
| 失败（普通可分类 failure） | 失败 attempt/补偿边界内的局部 effect 全部回滚；边界外已成功事实仍属外层事务 | 与该 effect 同事务诞生的逆一同回滚；已存在逆不消失；退役失败时目标逆写 `inverse_failed` | 成功补偿才写 consumed；失败不得写 consumed；`inverse_failed` 在补偿边界外同 outer tx 持久化 | 诊断 receipt 在错误边界外、外层事务内；failure-commit 后保留；外层随后 abort 则消失 | process 明确失败可结算 intent 为 failed，无新逆；wasm intent 与执行同生死 | 不新建/不销毁；step 内继续固定，下一步边界才重校验 | 成功进度不前移；attempt/失败计数可随 failure-commit 持久化 |
| 回滚（子边界或外层 abort） | 回滚作用域内 effect 全部消失；外层 abort 时整树 effect 消失 | 与 effect 同 scope 同消失；外层 abort 后无半边逆 | 同一回滚 scope 内 consumed 标记消失；先前已提交标记不受影响 | 同一回滚 scope 内 receipt 消失；特别是外层 abort 时诊断 receipt 也消失 | 尚未独立提交的 intent 消失；process 已独立提交 intent 不受后续外层 abort 影响 | 未提交 pin 变更消失；已提交 pin/relied 事实保留 | 未提交进度消失；崩溃恢复点回退到最后已提交步 |
| 退役（提交后逆回放） | 原已提交 effect 作为历史事实不删除；补偿只恢复其观测域且须经所有权校验 | 每次 RetirementTx 处理恰好一条 pending inverse；结果只许 consumed 或 inverse_failed | consumed 与补偿写入、lifecycle progress 同 tx 提交；inverse_failed 不写 consumed | 退役 receipt/failure receipt 写入同一 RetirementTx；外层 abort 则该次退役无残留 | provider/外部回调逆按 acquire intent/inspect/unknown 协议；不伪装跨系统原子 | committed view/`PinC` 保留到最终 L-Unload；relied guard 阻止提前关闭 | 每消费一条逆推进一次进度；最终 episode 关闭是独立 L-Unload tx |

【来源：矩阵基础为 r2 §5.1–§5.3、§7、§9.2、§9.4、§12–§13；底座 §5.7；failure-commit 与 `inverse_failed` 精确落点为 N-Z5-04/N-Z5-06。】

## 3.2 五结局终态映射

| 五结局 | 事务终态 | 权威事实终态 | 后续身份/重试纪律 | 出处 |
|---|---|---|---|---|
| succeeded | 所在顶层 COMMIT 成功后才 durable；COMMIT 前只是事务内成功 | effect/逆/receipt/progress 同 tx 全部存在 | 同 `step_key`/input_hash 的重试必须采信原结果，不得重放 | r2 §9.4；r2 M1 |
| not_sent | process intent/负证据所在的 control/settle tx COMMIT；无该次获取的逆 | intent 与可信未发送证据存在；无 effect/逆 | 是否新 attempt 执行由账本策略决定；不得把 not_sent 当 unknown | r2 §9.4；r2 §7.4 |
| attempt_failed | 失败 attempt 边界回滚；外层 failure-commit COMMIT 诊断（除非外层随后 abort） | 该 attempt effect/逆/progress 无残留；诊断 receipt/失败计数可存在 | v1 不同树自动重试；新步边界新顶层 tx、新 attempt、新实例 | r2 §9.4；pgwasm §3.1；N-Z5-03/N-Z5-04 |
| aborted | 顶层 ROLLBACK 或等价失败 | 该顶层 tx 零权威残留；先前独立提交的 process intent/证据仍可存在 | 必须新顶层 tx；先按稳定身份读最后已提交状态 | r2 §9.4、§12；pgwasm §4 F5 |
| unknown | 两类：(a) process/外部 IO 执行结果未知；(b) 顶层 COMMIT 应答丢失。后者不是库内步的第六结局，只是调用方认知状态 | 可能存在也可能不存在已提交结果；只能以持久身份对账，不得凭断线断言 | 新 tx 先查 `step_key`/idempotency 证据；查到同摘要结果采信，查不到且不能证明未提交则保持 unknown | r2 §7.4–§7.6、§9.4；COMMIT 应答扩展为 N-Z5-08 |

**TB3.1** `unknown` 不得自动转化为 `attempt_failed`，也不得自动重放副作用；不能承诺幂等或可查询执行记录的外部操作不得自动重试。【来源：r2 §7.3、§7.6、§9.4】

**TB3.2** 外层 abort 的审计边界是：连失败诊断 receipt 也不存在。宿主可在确认外层 abort 后用新事务写非权威 `host_observed_abort` 证据，但该证据不得伪装成原事务 receipt；宿主同时崩溃时无记录。【新增裁决：N-Z5-04；依据：PG 事务原子性与 r2 §5.2 receipt 位置约束】

---

# 第 4 章 UNKNOWN 重试身份

## 4.1 三类身份与生成/持久化时机

**TB4.1** `execution_id` 是一个逻辑执行单元的身份，由受信宿主在首次 durable intent/effect 之前生成，并随首条持久事实同 tx 写入；process 路径不得先派发后补写 intent。【来源：r2 §7.1】

**TB4.2** `attempt` 是同一 `execution_id` 下唯一一次执行的序号/身份，在每次执行或派发前生成并持久化；重试必须是新 attempt 且 wasm 必须新 fresh instance。`(execution_id, attempt)` 唯一性只能防同一 attempt 重复插入，不能防跨 attempt 重复生效。【来源：r2 §7.1；pgwasm §3.1；跨 attempt 幂等机制为 N-Z5-08】

**TB4.3** `idempotency_key` 是跨 attempt 稳定的去重身份，在首次 attempt 前生成并持久化；它绑定不可变 `input_hash`。`input_hash` 至少覆盖操作、目标身份、影响语义的全部参数、制品/contract digest 与适用的 generation/pin 身份。同 key 异参数必须拒绝 `idempotency_conflict`，不写入新效果。若重试在步边界按当时 resolution 重新解析得到不同 generation/pin，宿主不得把它当作同一 idempotency identity 重放；必须先按旧 `step_key+input_hash` 完成对账，再以新逻辑执行身份发起新操作。【来源：r2 §7.1、§7.3；精确摘要范围与换解析身份纪律为 N-Z5-08】

**TB4.4** v1 使用逻辑 `step_key` 作为跨 attempt 幂等检查点：retirement 取 `inverse_id=(fiber,episode,seq)`；lifecycle 取 `(fiber,episode,rule_id,progress_index)`；稳态库内根步取受信宿主分配的 root step 身份；process 取 `AcquireIntent` 中持久化的 `(execution_id,idempotency_key)`。`step_key` 与 `input_hash` 一旦写入不得原地改写。【新增裁决：N-Z5-08；依据：r2 §7.1 id/attempt 预生成与 §7.5 inspect(idempotency_key)】

## 4.2 COMMIT 应答丢失后的查验算法

```text
resolve_commit_unknown(step_key, input_hash):
  BEGIN READ COMMITTED
  lock relevant domain authority in canonical order
  row := read durable result/checkpoint by step_key
  if row exists and row.input_hash = input_hash:
      return adopt(row.committed_outcome)          -- 不重放
  if row exists and row.input_hash != input_hash:
      return reject(idempotency_conflict)          -- 不写新事实
  if row absent:
      if evidence_retention_missing_or_authority_unavailable:
          return keep_unknown_debt()
      if domain is wasm/library-local:
          -- PG 事务原子性：成功提交必有 row；row absent 证明原 tx 未提交，
          -- 前提是该 step_key 的合法重试窗口内结果证据保留完整
          return emit_decision(retry_as_new_attempt)   -- 实际执行在另一新顶层 tx
      if domain is process/external:
          inspect_outcome := inspect(idempotency_key)
          if inspect_outcome = executed: settle_original_attempt()
          else if inspect_outcome = absent_guaranteed_not_executed: mark_not_sent_or_retry_by_policy()
          else: keep_unknown_debt()
  COMMIT or ABORT according to the branch above
```

**TB4.5** 上算法的第一步是新事务内锁后读取；不得沿用断线前事务快照或调用方内存猜测。查到同 `step_key` 且同 `input_hash` 的已提交结果时，重试只返回原结果，不重新执行补偿、effect 或外部派发。`retry_as_new_attempt` 只是对账事务提交后的决策输出；真正 retry 必须另开符合第 1 章形状的新顶层事务/新 attempt，不得在同一 ReconcileTx 内夹带执行。【新增裁决：N-Z5-08；依据：r2 §7.5 崩溃对账、§7.6 不声称跨系统原子性】

**TB4.6** 对 wasm/库内纯 PG 路径，`step_key` 结果证据不存在且保留期未过期时，可断定原顶层事务未提交；这是因为 effect/逆/receipt/progress 原子同事务。若证据已超出保留期、被清理或无法证明保留完整，禁止据此重放，必须保持 unknown 或走管理对账。【新增裁决：N-Z5-08；依据：r2 §5.1 同事务与 §12 第 1/7 条】

## 4.3 retirement 幂等 SQL 伪码

<SQL id="SQL-TB4-RETIRE-LOCK">
table: CordisAuthority
lock: FOR UPDATE
isolation: READ COMMITTED
where: authority_scope = :cordis_scope
</SQL>

<SQL id="SQL-TB4-RETIRE-READ">
table: InverseLedger
lock: FOR UPDATE
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode AND inverse_seq = :seq
</SQL>

<SQL id="SQL-TB4-RETIRE-CAS">
table: InverseLedger
lock: implicit row write lock after SQL-TB4-RETIRE-READ
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode AND inverse_seq = :seq AND status = 'pending' AND input_hash = :input_hash
</SQL>

**TB4.7** retirement 重试以 `(fiber,episode,seq)` 为稳定 `step_key`：若读取到 `consumed` 且同 `input_hash`，返回先前结算；若 `pending` 且同摘要，才允许当前 owner 继续解释；若状态/摘要不匹配则拒绝或阻塞，不把旧请求套用到下一条逆。【新增裁决：N-Z5-08；依据：r2 §7.2 fencing、§7.5 对账、§13 退役原子性】

## 4.4 逆账本封存、LIFO 前缀与续跑算法

**TB4.8** episode 进入退役回放前必须先达到 `inverse_intake_sealed`：不存在仍未结算的正向步/claim/unknown intent，且此后拒绝向该 episode 追加新的正向逆条目。seal 不是无主的背景假设：首个 `RetirementTx` 或 `CompensationIntentTx`（空账本时为最终 `LifecycleTx(L-Unload)`）必须在 `CordisAuthority` 后对该 episode 取 `FOR UPDATE`，以此排空已入场库内步，再在锁内扫描已提交 `AcquireIntent`；若仍有 planned/claimed/dispatched/unknown 的 acquisition 或 compensation intent，则只写 defer receipt/证据并结束，不得消费逆。若可 seal，写入 `inverse_intake_sealed` 后可继续同一条逆的消费；由于 episode 已处于 Unloading/关闭路径，新普通正向步在 TB1.15/TB5.8 入场校验处拒绝，teardown_safe 收尾不得追加新的正向逆条目。未 seal 时退役选择器输出 `DEFER_UNTIL_SEALED`。【新增裁决：N-Z5-12/N-Z5-13/N-Z5-14；依据：r2 M5 已发射步必然落地、r2 §6.3 失联依赖隔离出口、r2 §7.5 崩溃对账、r2 §13 退役原子性】

**TB4.9** seal 后逆执行顺序为该 episode 内 `seq DESC` 的固定序列 `x₁…xₙ`（`x₁` 是最大 seq）。合法已消费集只能是该序列的长度 `k` 前缀 `{x₁…x_k}`；`pending` 是剩余后缀。检测到外逆序 consumed、跳过、重复 consumption 或前缀缺口时输出 `CORRUPT_STOP`，不得自动补洞。这里的前缀由持锁维护的账本状态判定，禁止从 sequence/自增 id 最大值推断已提交前缀。【新增裁决：N-Z5-05/N-Z5-08；依据：r2 M2 LIFO、r2 §12 第5条状态机续跑、r2 §13 红线1】

```text
resume_retirement(fiber, episode):
  BEGIN READ COMMITTED
  lock CordisAuthority FOR UPDATE
  lock Episode(fiber, episode) FOR UPDATE
  if exists inverse_failed(fiber, episode): return BLOCKED_INVERSE_FAILED
  if not inverse_intake_sealed(fiber, episode):
      if exists active AcquireIntent(fiber, episode) or active CompensationIntent(fiber, episode):
          write defer evidence; COMMIT; return DEFER_UNTIL_SEALED
      write inverse_intake_sealed := true
  xs := read inverse entries(fiber, episode) ORDER BY seq DESC
  n := length(xs)
  consumed := positions of xs whose status = consumed
  k := length(consumed)
  if consumed != {1..k}: return CORRUPT_STOP
  if k = n: return CLOSE_OR_CONFIRM_L_UNLOAD
  next := xs[k+1]
  if exists active CompensationIntent(next): return RECONCILE_COMPENSATION(next)
  if exists unresolved_compensation_debt(next): return BLOCKED_COMPENSATION_DEBT(next)
  if inverse_kind(next) = external_or_process: return START_COMPENSATION_SPAN(next)
  return CONSUME_PG_NATIVE(next)
```

<INVERSE-RESUME-COVERAGE n="symbolic">

```text
point: P0 (k=0, before x1) -> CONSUME(x1)
point: Pk (1<=k<n, after xk commit and before x[k+1]) -> CONSUME(x[k+1])
point: Pn (k=n, after xn commit and before close) -> CLOSE_OR_CONFIRM_L_UNLOAD
```

</INVERSE-RESUME-COVERAGE>

**TB4.10** 对任意 `n` 条逆，崩溃点恰可按已消费数 `k=0…n` 归为 `n+1` 类；上表逐类给出唯一输出。空账本 `n=0` 直接走 `CLOSE_OR_CONFIRM_L_UNLOAD`。外部逆在两条逆之间的恢复点仍由该前缀判定；其 intent/dispatch/receipt 内部窗口是 `CompensationSpan` 的子状态机，恢复输出是 `RECONCILE_COMPENSATION(next)`，不得越过该逆消费后续逆。【新增裁决：N-Z5-05；依据：Z5 W2 第3条的覆盖要求与 r2 §12 第5条】

<SQL id="SQL-TB4-RESUME-SCAN">
table: InverseLedger
lock: 无锁（该扫描在 SQL-TB4-RETIRE-LOCK 的 CordisAuthority FOR UPDATE 之后执行）
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode
</SQL>

<SQL id="SQL-TB4-INVERSE-SEAL-CHECK">
table: AcquireIntent
lock: 无锁（该检查在 CordisAuthority FOR UPDATE 之后执行）
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode AND settlement_status IN ('planned','claimed','dispatched','unknown')
</SQL>

<SQL id="SQL-TB4-COMPENSATION-SEAL-CHECK">
table: CompensationIntent
lock: 无锁（该检查在 CordisAuthority FOR UPDATE 之后执行）
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode AND compensation_status IN ('planned','claimed','dispatched','unknown')
</SQL>

## 4.5 W3 所有权校验与 compensation failure-commit

**TB4.11** 每条 host-native/wasm 库内逆解释前必须在同一 `RetirementTx` 中完成所有权校验：目标定位使用稳定 target key；读取并锁定 `EffectTarget` 后比较当前 `owner_effect_id`/版本与逆描述符携带的原 effect 身份及观测域。目标不存在不得与「已被覆盖」混为一谈，也不得发明 `absent_ok` 之类默认豁免；v1 一律按所有权失败进入 `inverse_failed`。provider/process/外部逆必须在 `CompensationIntentTx` 中先做可由 PG 事实判定的同一校验；外部资源本身无法跨事务锁定，settle 时只能按 receipt/inspect 证据结算，不得声称该外部目标被 PG 行锁连续保护。【来源：r2 §5.3 第5条；保守失败落点 N-Z5-06；外部补偿切分 N-Z5-18】

**TB4.12** 同一观测域内的正向写入与退役校验必须遵守同一 canonical key 锁序；否则 W3 的无死锁/不覆盖论证不成立。首发锁序固定为 `CordisAuthority`（若该事务需要）→ episode/ledger → `EffectTarget` 按 stable key 升序。嵌套多 key 调用不能预取全部 key 时失败关闭，不得边执行边扩张锁集合。【来源：r2 §10.2 第2条、§10.3；authority 细节 N-Z5-07】

<SQL id="SQL-TB4-TARGET-LOCK">
table: EffectTarget
lock: FOR UPDATE
isolation: READ COMMITTED
where: target_key = :target_key
</SQL>

<SQL id="SQL-TB4-OWNER-COMPARE">
table: EffectTarget
lock: 无锁（同一行已由 SQL-TB4-TARGET-LOCK 锁定）
isolation: READ COMMITTED
where: target_key = :target_key AND owner_effect_id = :original_effect_id AND owner_effect_version = :original_effect_version
</SQL>

```text
consume_one_inverse(fiber, episode, seq):
  lock CordisAuthority
  lock Episode(fiber, episode) FOR UPDATE
  ensure_inverse_intake_sealed_or_write_defer_and_stop()
  lock inverse row WHERE (fiber,episode,seq)
  if status != pending: return adopt_or_conflict_by_identity()
  targets := inverse.observed_domain stable keys sorted ascending
  lock each EffectTarget(target_key) in sorted order
  if ownership_validation_failed():
      write inverse_failed + diagnostic + block episode ledger suffix   -- 外层 RetirementTx 内，补偿边界外
      write lifecycle progress/no-advance receipt
      COMMIT                                                            -- failure 持久化
  open CompensationBoundary
  result := interpret_inverse()
  if result = success:
      release CompensationBoundary
      write compensation result + consumed marker + lifecycle progress  -- 同一 RetirementTx
      COMMIT
  else if result = ordinary_inverse_error:
      rollback CompensationBoundary                                     -- 撤销部分补偿写入
      write inverse_failed + diagnostic + block episode ledger suffix   -- 边界外，不被回滚
      write lifecycle progress/no-advance receipt
      COMMIT
  else:                                                                 -- cancel/FATAL/outer error
      ABORT whole RetirementTx                                          -- 不补写确定失败
```

**TB4.13** 对 host-native/wasm 库内逆，compensation 成功路径的原子三元组是补偿写入、consumed 标记、lifecycle progress 同一顶层事务提交；普通失败路径不写 consumed，`inverse_failed` 在同一顶层事务提交。取消/FATAL/外层错误导致整个 RetirementTx abort 时不得补写 `inverse_failed`，恢复后只能在同身份复查后重现可判定失败。对 provider/process/外部逆，原子三元组是**本地补偿投影/证据**、consumed 标记、lifecycle progress 在同一 `CompensationSettleTx` 提交，外部动作本身不在该原子性内；外部补偿失败不伪装成 host-native `inverse_failed`，而写 compensation/unknown 台账事实并保持该逆未消费、阻塞后缀。【来源：r2 §13 提交后退役、§5.3 第4/5条；pgwasm §4 F5；边界内外精确结构 N-Z5-06；外部逆台账 N-Z5-18】

**TB4.14** `InverseLedger.seq` 是同一 `(fiber,episode)` 内逆条目的逻辑 LIFO 序号，不是已提交时间线。对 shared-mutable write/mixed op，逆序号必须在该 op 所需 canonical key 锁已经取得之后分配/插入；同一事务内多个逆按程序序递增。跨事务 independent key 上的序号相对次序不要求与 COMMIT  wall-clock 相同，因为 A5 的 independence discharge 是这些逆可交换的前提；不能 discharge independence 又不能按 key 锁序证明次序的 inverse-bearing op 不得注册/执行。seal 后扫描全账本再按 seq DESC，因此 sequence 空洞或提前领号不构成已提交前缀推断。【新增裁决：N-Z5-16；依据：r2 M2 seq DESC、r2 §10.2–§10.3 key 串行化、r2 §13 红线1】

**TB4.15** 外部逆补偿的跨 attempt 身份以 `(fiber,episode,seq)` 为 inverse `step_key`，以 `CompensationIntent` 中持久化的 `(execution_id,attempt,idempotency_key,input_hash,fencing_token)` 为执行身份。`CompensationIntentTx` 只能在 inverse 仍 pending、摘要相同且 fence 有效时写 PLANNED；只有当前 fence 可写 dispatch/receipt/settle。settle COMMIT unknown 时必须先 `reconcile_original`；查到已提交 settle 则采信，查不到且 inspect 不能证明未执行则保持 compensation/unknown 债务，不得二次 dispatch。明确失败写 `compensation_failed` 台账事实并保持逆 pending/blocked；未解决的 compensation_failed/unknown debt 使续跑输出 `BLOCKED_COMPENSATION_DEBT`，不得自动新派或跳过后缀，修复/隔离语义归 Q-new-Z5-8。成功证据才允许本地投影+consumed+progress 同 tx 落定。【新增裁决：N-Z5-18；依据：r2 §7.1–§7.6 acquisition/fencing/unknown 协议在补偿场景的保守复用】

---

# 第 5 章 MVCC-pin 语义映射表

## 5.1 两套机制分离

**TB5.1** Cordis pin 与 CAD lease 是两套机制，不得因共用「代次/pin」词语而合并：`PinC` 是 lifecycle/relied 事实，绑定 provider episode 与 contract digest；`CadLease` 是查询保留事实，绑定 `(generation,manifest_digest)`。二者可出现在同一根步上下文中，但身份、建立事务、释放条件、回收责任不同。【新增裁决：N-Z5-10；依据：r2 M3/§6.3 与底座 §3.3/§5.7 描述的是不同机制】

**TB5.2** `PinC` 在 L-Begin 冻结 committed view 时建立，随 episode 存在；它只在步边界重校验，步内按固定 resolution 执行到底；最终 L-Unload 关闭 episode 时失效。`PinC` 的保留义务优先于 provider retirement 的开始：退役可以开始并拒绝新普通调用，但已获准的 teardown_safe 收尾沿 pin 完成。【来源：r2 M3/M4、§6.3、§6.4；底座 §5.7】

**TB5.3** `CadLease` 在独立短 PG 事务中建立并先 COMMIT，然后才开始 DuckDB 查询；lease 续期、结束、封存与 GC 裁决都在 `CadAuthority` 下完成。PG 不为整个外部查询持有写锁或开放事务。【新增裁决：N-Z5-10；依据：底座 §3.3 发布/GC 纪律与 AGENTS 外部 IO 不进数据库事务的仓库不变量】

## 5.2 读取点、锁与隔离级

| 读取/变更点 | 隔离级 | 锁类型与顺序 | WHERE/谓词逻辑 | 行为裁决 | 出处 |
|---|---|---|---|---|---|
| Cordis 权威变更首读 | READ COMMITTED | 先 `CordisAuthority` FOR UPDATE，再按 fiber/episode/inverse/target stable key 顺序锁后续行 | `authority_scope=:cordis`；后续按显式 fiber/episode/key | 锁后重读 target/guard/ledger；不得用取锁前快照准入 | r2 §13；N-Z5-07 |
| L-Begin 建 pin | READ COMMITTED | `CordisAuthority` FOR UPDATE（consumer episode 尚不存在；provider 状态变更由 authority 串行化） | `fiber_id IN (:consumer,:provider)` | 同 tx 建 episode/pin；未提交前不可见 | r2 M3；r2 §9.1 |
| 步边界 pin 重校验（lifecycle） | READ COMMITTED | 已持 `CordisAuthority` 与 episode FOR UPDATE；读 pin/episode，无需额外 FOR SHARE | `consumer_episode=:episode` | 只在步边界比较 target/ω/pin digest；步内不重查 latest | 底座 §5.7；r2 M3；N-Z5-13 |
| 稳态根步开始解析 | READ COMMITTED（feed/zero-import）或 REPEATABLE READ（query-enabled） | 先对 consumer `Episode` FOR SHARE；provider lifecycle 只在 `AdmissionState` 单快照读取、不持 transaction-scoped row lock；shared-mutable write/mixed op 再按 canonical key FOR UPDATE | `consumer_episode=:episode` 且 `provider_fiber/provider_episode/contract_digest` 匹配 pin | consumer 锁后/同快照读取即根步准入线性化点；provider 已 Unloading 则普通 op 拒 `provider_retiring`，teardown_safe 沿有效 pin | r2 §6.4、§10.2；底座 §5.7；N-Z5-09/N-Z5-13/N-Z5-17 |
| 嵌套调用 | 继承父事务隔离级 | 不重查 latest；仅校验授权/op/budget；shared-mutable key 仍按 canonical order | `parent_step_context_id=:ctx` | 继承父步 resolution/generation/pin；不得形成新步边界 | 底座 §5.7；r2 §5.2 |
| P1 query import | REPEATABLE READ | 事务首语句前设置；预注册 query handle 无任意 SQL | `query_handle_digest=:approved_digest` | 多次 query 属于同一 PG 快照语义；本 tx 先前写入按 PG 规则可见；序列化失败外层 abort 后新 tx 重试 | pgwasm §6.3；N-Z5-09 |
| CAD lease 建立 | READ COMMITTED | `CadAuthority` FOR UPDATE → `CadRelease` row read under same authority | `generation=:candidate AND manifest_digest=:manifest` | lease insert 先 COMMIT，再开始 DuckDB 查询 | 底座 §3.3；N-Z5-10 |
| CAD GC/封存 | READ COMMITTED | `CadAuthority` FOR UPDATE → lease/release rows canonical order | `generation=:candidate` | 先封存并提交，再物理删除；无法确认读者结束则保留 | 底座 §3.3；N-Z5-10 |

## 5.3 并发退役下的 pin 解析

**TB5.8** 库内稳态根步在步边界必须先对 consumer `Episode` 取 transaction-scoped `FOR SHARE`，再在锁后进行准入读取。该锁不创建 pin、不改变 provider 准入语义，只把「已入场但未提交、可能向该 consumer episode 追加逆的库内步」表达给 lifecycle/seal：lifecycle 改变或关闭该 consumer episode 时必须在 `CordisAuthority` 后对同一 `Episode` 行取 `FOR UPDATE`。provider `Episode` 不被整个调用事务锁定；provider 准入状态由 TB5.9 的单快照 `AdmissionState` 读取，退役 transition 可与之并发，已准入调用按 inertia 落地，未准入的后续普通首次调用按 TB5.4 拒绝。provider 存活性不由调用方锁保证，而由 `PinC`/relied guard 保证。process 步不持数据库事务等待外部 IO；其短 `ProcessIntentTx` 仍按 TB1.15 先取 consumer 入场锁并验证未 retiring/sealed，intent COMMIT 后由持久化 intent 表达在飞性。【新增裁决：N-Z5-13/N-Z5-14/N-Z5-17；依据：r2 M5 inertia、r2 M4 relied guard、底座 §5.7 步边界；r2 §7.1 process intent 先提交；r2 §6.3 teardown-release guard】

<SQL id="SQL-TB5-EPISODE-SHARE">
table: Episode
lock: FOR SHARE
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode
</SQL>

<SQL id="SQL-TB5-EPISODE-LIFECYCLE-LOCK">
table: Episode
lock: FOR UPDATE
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode
</SQL>

**TB5.4** 普通稳态调用的准入线性化点是该 invocation 的单快照 pin/provider/caller-resolution 状态读取；根步首个 invocation 通常在 TB5.8 的 consumer 入场锁后完成，根步/新步边界准入要求 provider Active、无已提交 retirement/target-flip 待 transition、且 caller 的 target/ω/pin digest 仍相干；否则普通步不得开始，输出 `provider_retiring`/`provider_unavailable`/`resolution_drift_pending` 中相应拒绝。嵌套 provider 的首次使用可在父步内 lazily 准入，但它不重解析 latest、不重判 caller target/ω：只校验 captured pin/digest 与 provider 当前 episode 状态；provider 仍 Active 时即使在 retire-requested 空隙也按父步惯性继续，provider 已 Unloading 则非 teardown_safe 拒绝 `provider_retiring`，closed/absent 则拒绝 `provider_unavailable`。teardown_safe 收尾沿已捕获 pin 且不查 target。若 retirement request/target-flip 或 provider lifecycle transition 在该次准入读取后、步提交前并发提交，已准入调用被视为已在 retirement 前发射，按 inertia 落地；其 effect 仍随本事务原子提交或回滚。尚未完成准入的后续嵌套首次普通调用若在自身准入快照中读到 Unloading/closed/absent，必须拒绝并收敛为可落地的 attempt failure/父步显式替代路径，不得借父步上下文免检；仅 retire-requested 而 provider 仍 Active 不足以拒绝该父步内首次调用。【来源：r2 §6.4、M5；底座 §5.7；锁化入场 N-Z5-13；retire-requested 空隙的保守关闭 N-Z5-15；lazy admission 边界 N-Z5-17】

**TB5.5** 已发 `PinC` 不是「显式拒绝即可替代」的缓存：provider 的 `relied` guard 必须在所有活跃 consumer episode 结束前阻止最终 L-Unload；teardown_safe op 沿 pin 解析且不校验 target 相等。【来源：r2 M3/M4、§6.3】

**TB5.6** 两条工程红线合同化如下：任何充当已提交时间线的 progress/generation/watermark 都必须在相应 authority 锁内推进；禁止用 sequence/自增 id 最大值推断已提交前缀。首发所有目标变更、lifecycle 推进、逆消费、Cordis/CAD 发布切换分别经 `CordisAuthority` 或 `CadAuthority` 单权威写入点串行化；两域不得在同一组合根事务中同时持锁。【来源：r2 §13；底座 §3.3；分域裁决 N-Z5-07/N-Z5-10】

## 5.4 关键 SQL 伪码

<SQL id="SQL-TB5-CORDIS-AUTH">
table: CordisAuthority
lock: FOR UPDATE
isolation: READ COMMITTED
where: authority_scope = :cordis_scope
</SQL>

<SQL id="SQL-TB5-PIN-REVALIDATE">
table: PinC
lock: none (already protected by CordisAuthority for lifecycle transactions)
isolation: READ COMMITTED
where: consumer_fiber = :fiber AND consumer_episode = :episode AND key = :key
</SQL>

<SQL id="SQL-TB5-ORDINARY-ADMIT">
table: AdmissionState
lock: FOR SHARE on underlying consumer Episode row; provider lifecycle fields are read without row lock
isolation: READ COMMITTED
where: consumer_episode = :consumer_episode AND key = :key AND provider_fiber = :provider AND provider_episode = :episode AND contract_digest = :digest AND retire_requested = false AND target_equals_committed_view = true
</SQL>

<SQL id="SQL-TB5-NESTED-ADMIT">
table: AdmissionState
lock: none additional (consumer Episode already locked by the root step; provider lifecycle fields are read without row lock)
isolation: READ COMMITTED
where: consumer_episode = :consumer_episode AND key = :key AND provider_fiber = :provider AND provider_episode = :episode AND contract_digest = :digest AND captured_pin_valid = true AND provider_episode_state = 'Active'
</SQL>

<SQL id="SQL-TB5-TEARDOWN-ADMIT">
table: AdmissionState
lock: FOR SHARE on underlying consumer Episode row; provider lifecycle fields are read without row lock
isolation: READ COMMITTED
where: consumer_episode = :consumer_episode AND key = :key AND provider_fiber = :provider AND provider_episode = :episode AND contract_digest = :digest AND op_class = 'teardown_safe' AND captured_pin_valid = true
</SQL>

**TB5.9** READ COMMITTED 的 feed/zero-import 根步与 `ProcessIntentTx` 不得把 caller target、pin digest、provider lifecycle/retire-requested/sealed 状态拆成多个相互独立的普通快照语句来准入；准入输入必须来自同一语句级快照，或使用 REPEATABLE READ。任何锁等待中断、死锁、序列化或快照失败都是外层 abort，不得用半边准入结果继续执行。【新增裁决：N-Z5-15；依据：底座 §5.7 只在步边界重校验、r2 §13 禁止旁路已提交时间线；这是对 r2 §6.4 未列出 transition 申请空隙的保守补齐】

<SQL id="SQL-TB5-CAD-AUTH">
table: CadAuthority
lock: FOR UPDATE
isolation: READ COMMITTED
where: authority_scope = :cad_scope
</SQL>

<SQL id="SQL-TB5-CAD-LEASE">
table: CadLease
lock: FOR UPDATE
isolation: READ COMMITTED
where: generation = :generation AND manifest_digest = :manifest_digest AND lease_status = 'active'
</SQL>

## 5.5 W4 决策树（规范部分）

ReaderType 全集：`old-pinned`, `new-step-boundary`, `nested-inherited`, `gc-reclaimer`。
CordisGenerationState 全集：`active-current`, `retire-requested-active`, `unloading-retained`, `closed`, `inactive-absent`。其中 `retire-requested-active` 表示使该 binding 不再 resolution-coherent 的 retirement 或 target-flip 已提交、但相应 lifecycle transition 尚未提交的空隙；它不是新 lifecycle 状态，只是准入决策必须显式处理的输入。
CadGenerationState 全集：`unpublished`, `current-complete`, `old-complete-retained`, `missing-or-corrupt`, `retired-pending-gc`。

<W4-CORDIS-COVERAGE readers="old-pinned,new-step-boundary,nested-inherited,gc-reclaimer" states="active-current,retire-requested-active,unloading-retained,closed,inactive-absent">
leaf: old-pinned × active-current -> BIND_EXISTING_PIN
leaf: old-pinned × retire-requested-active -> COMPLETE_ALREADY_CAPTURED_PIN_ONLY; NO_FRESH_ORDINARY_ADMISSION
leaf: old-pinned × unloading-retained -> ORDINARY_REJECT_PROVIDER_RETIRING; TEARDOWN_SAFE_BIND_PIN
leaf: old-pinned × closed -> REJECT_PROVIDER_UNAVAILABLE; NO_NEW_USE
leaf: old-pinned × inactive-absent -> REJECT_PROVIDER_UNAVAILABLE; NO_NEW_USE
leaf: new-step-boundary × active-current -> BIND_CURRENT_AT_STEP_BOUNDARY
leaf: new-step-boundary × retire-requested-active -> DEFER_OR_REJECT_RESOLUTION_DRIFT; NO_NEW_ACQUISITION
leaf: new-step-boundary × unloading-retained -> REJECT_PROVIDER_RETIRING_FOR_ORDINARY; NO_NEW_ACQUISITION
leaf: new-step-boundary × closed -> REJECT_PROVIDER_UNAVAILABLE
leaf: new-step-boundary × inactive-absent -> REJECT_PROVIDER_UNAVAILABLE
leaf: nested-inherited × active-current -> INHERIT_PARENT_CONTEXT
leaf: nested-inherited × retire-requested-active -> INHERIT_PARENT_CONTEXT_IF_ALREADY_CAPTURED; NO_LATEST_RECHECK
leaf: nested-inherited × unloading-retained -> INHERIT_PARENT_CONTEXT_IF_ALREADY_CAPTURED; NO_LATEST_RECHECK
leaf: nested-inherited × closed -> INHERIT_ONLY_IF_PARENT_CONTEXT_CAPTURED_BEFORE_CLOSE; OTHERWISE_REJECT
leaf: nested-inherited × inactive-absent -> REJECT_PROVIDER_UNAVAILABLE
leaf: gc-reclaimer × active-current -> RETAIN_PROVIDER_AND_PIN
leaf: gc-reclaimer × retire-requested-active -> RETAIN_PROVIDER_AND_PIN
leaf: gc-reclaimer × unloading-retained -> RETAIN_UNTIL_RELIED_CLEAR
leaf: gc-reclaimer × closed -> ALLOW_CLOSE_CLEANUP_IF_NO_ACTIVE_PIN
leaf: gc-reclaimer × inactive-absent -> ALLOW_CLEANUP_AFTER_AUTHORITY_RECHECK
</W4-CORDIS-COVERAGE>

<W4-CAD-COVERAGE readers="old-pinned,new-step-boundary,nested-inherited,gc-reclaimer" states="unpublished,current-complete,old-complete-retained,missing-or-corrupt,retired-pending-gc">
leaf: old-pinned × unpublished -> FAIL_CLOSED_NO_PUBLISHED_GENERATION
leaf: old-pinned × current-complete -> CONTINUE_EXISTING_LEASE_IF_SAME_GENERATION
leaf: old-pinned × old-complete-retained -> CONTINUE_EXISTING_LEASE
leaf: old-pinned × missing-or-corrupt -> FAIL_CLOSED_AND_PRESERVE_EVIDENCE
leaf: old-pinned × retired-pending-gc -> CONTINUE_ONLY_IF_LEASE_ACTIVE; OTHERWISE_REJECT
leaf: new-step-boundary × unpublished -> REJECT_OR_EXPLICIT_STALE_ONLY_IF_CALLER_ACCEPTS
leaf: new-step-boundary × current-complete -> BIND_CURRENT_COMPLETE
leaf: new-step-boundary × old-complete-retained -> BIND_STALE_ONLY_WITH_EXPLICIT_ACCEPT_STALE
leaf: new-step-boundary × missing-or-corrupt -> FAIL_CLOSED
leaf: new-step-boundary × retired-pending-gc -> REJECT_NO_NEW_BIND
leaf: nested-inherited × unpublished -> INHERIT_PARENT_GENERATION_OR_FAIL_BEFORE_OUTPUT
leaf: nested-inherited × current-complete -> INHERIT_PARENT_GENERATION
leaf: nested-inherited × old-complete-retained -> INHERIT_PARENT_GENERATION
leaf: nested-inherited × missing-or-corrupt -> FAIL_CLOSED_AND_PRESERVE_EVIDENCE
leaf: nested-inherited × retired-pending-gc -> INHERIT_ONLY_WITH_ACTIVE_PARENT_LEASE; OTHERWISE_FAIL
leaf: gc-reclaimer × unpublished -> ALLOW_SCRATCH_GC_AFTER_AUTHORITY_RECHECK
leaf: gc-reclaimer × current-complete -> RETAIN_PUBLISHED_GENERATION
leaf: gc-reclaimer × old-complete-retained -> RETAIN_WHILE_ACTIVE_LEASE_OR_RETENTION_REFERENCE
leaf: gc-reclaimer × missing-or-corrupt -> RETAIN_EVIDENCE_OR_QUARANTINE; NO_SILENT_DELETE
leaf: gc-reclaimer × retired-pending-gc -> ALLOW_PHYSICAL_DELETE_ONLY_AFTER_SEAL_COMMIT_AND_NO_ACTIVE_LEASE
</W4-CAD-COVERAGE>

**TB5.7** W4 的验收断言不是「全系统同一时刻只有一个代次」，而是：每次绑定恰好一个完整代次；旧读者可按已发 pin/lease 继续读旧完整代次；新读者只在步/查询边界绑定；嵌套调用继承父上下文；回收不得在活跃 pin/lease 或保留引用存在时删除。【来源：r2 §13 并发发布/读取；底座 §3.3、§5.7、§10 北星 7；机制分离 N-Z5-10】

---

# 第 6 章 新增裁决与未决项索引

## 6.1 新增裁决清单

| 编号 | 裁决 | 设计依据 | 影响 |
|---|---|---|---|
| N-Z5-01 | 顶层事务 owner 是受信 host/pump SQL 会话；v1 不向任意 SQL caller 开放写入口 | r2 §3；pgwasm §3.3/§9/§15.2 | 纯 SQL 可行性边界、入口权限 |
| N-Z5-02 | 一个 lifecycle 规则步/稳态根步一个顶层事务；一个顶层事务至多一个逻辑步 | r2 §9.2；底座 §5.7；r2 §13 | 恢复点、锁持有时长、重试边界 |
| N-Z5-03 | v1 禁止同树自动重试同一失败 op；重试在新步边界新顶层事务 | 底座 §5.7；r2 §7.1；pgwasm §3.1 | 防止混代与锁持有放大 |
| N-Z5-04 | 诊断 receipt 根帧集中落账；普通失败 failure-commit；外层 abort 连诊断也消失 | r2 §5.2/§9.4；pgwasm §3.3/§4 | receipt 写入权责与审计边界 |
| N-Z5-05 | 每条 host-native/wasm 库内逆一个 `RetirementTx`；外部逆的最终消费一个 `CompensationSettleTx`；最终 L-Unload 关闭单独事务 | r2 §12.5/§13；Z5 W2；r2 §7.6 | n+1 崩溃点续跑可行且不伪装跨系统原子 |
| N-Z5-06 | `inverse_failed` 写在补偿错误边界之外、同一 RetirementTx 内并提交 | r2 §5.3 第4/5条、§13 | 失败不可被补偿回滚擦除 |
| N-Z5-07 | Cordis 首发 singleton `CordisAuthority`；权威锁先于可回滚边界；锁序 authority→episode/ledger→target canonical | r2 §13 红线；r2 §10.2–§10.3 | 防旁路与死锁论证输入 |
| N-Z5-08 | `step_key + input_hash` 是跨 attempt 幂等身份；同 key 异参拒绝 | r2 §7 | COMMIT UNKNOWN 不重放 |
| N-Z5-09 | query-enabled `InvokeRootTx` 使用 REPEATABLE READ；feed/zero-import 可 READ COMMITTED | pgwasm §6.3 | 多语句快照一致性 |
| N-Z5-10 | Cordis pin 与 CAD lease 分机制；CAD lease 独立短事务先提交 | r2 M3；底座 §3.3/§5.7 | W4 不混代与 GC 保留 |
| N-Z5-11 | 分段 L-Unload 中，每个 RetirementTx 与最终关闭前都在 authority 锁内重查 guard/ledger 前提 | r2 M4/§12/§13 | 防分段期间前提漂移 |
| N-Z5-12 | 退役回放前必须 seal episode 的逆条目入口；在飞步全部结算/核销/隔离前 defer | r2 M5/§6.3/§7/§13 | 防退役期间逆集合漂移 |
| N-Z5-13 | 库内步以 episode `FOR SHARE` 入场锁表达在飞性；lifecycle/seal 用对应 `FOR UPDATE` 排空 | r2 M4/M5；底座 §5.7；r2 §7.1 | seal 可判定、退役/准入线性化 |
| N-Z5-14 | `ProcessIntentTx` 先取 episode 入场锁再写 PLANNED；权威 process settle/reconcile 统一先取 `CordisAuthority` | r2 §7.1/§7.4；r2 §13 | process 在飞性可被 seal 判定；首发牺牲部分并发换单权威写序 |
| N-Z5-15 | retirement/target-flip 已提交但 lifecycle transition 未提交的空隙中，新普通步失败关闭为 `resolution_drift_pending`；准入输入必须同快照 | 底座 §5.7；r2 §6.4 未列该空隙 | 防止 transition 空隙内新增普通正向工作 |
| N-Z5-16 | inverse seq 在所需 key 锁后分配/插入；独立 key 的跨事务相对次序不靠 COMMIT wall-clock 证明 | r2 M2；r2 §10.2–§10.3；r2 §13 红线1 | LIFO 顺序可实施且不误用 sequence 提交前缀 |
| N-Z5-17 | transaction-scoped episode 入场锁只加在 consumer episode；provider episode 不随调用事务持锁；嵌套首次使用可 lazy 做 provider lifecycle admission，但不重解析 latest、不重判 caller target/ω | r2 M4/M5；r2 §6.3/§6.4；底座 §5.7 | 避免跨 provider 锁扩张/死锁；区分根步边界准入与父步惯性内的嵌套首次调用 |
| N-Z5-18 | provider/process/外部逆补偿走 CompensationSpan；最终 settle 只原子落定本地投影/证据、consumed、progress，不伪装跨系统原子 | r2 §5.3/§7.6；AGENTS 外部 IO 不入库事务 | 外部逆可对账且不占库内长事务；unknown 不自动重放 |
| N-Z5-19 | CLAIMED/DISPATCHED 各占独立短 control tx，DISPATCHED 在外部发送前提交且不代表已发送/已执行 | r2 §7.1/§7.4；AGENTS 外部 IO 不入库事务 | known_not_sent 与 send_uncertain 的切点可判定 |

## 6.2 未决项索引

Q-new 正文见 `v26/contracts/transaction-boundary-v1-q-new.md`。本合同不把 Q-new 当作已裁决语义；凡涉及 Q-new 的实现分支在 owner 归并前不得扩展开放面。

| 编号 | 主题 |
|---|---|
| Q-new-Z5-1 | L-Raise 完整状态机/与 L-Divert 优先关系/最终失败语义 |
| Q-new-Z5-2 | `inverse_failed` 的退出、修复、人工处置与解除阻塞语义 |
| Q-new-Z5-3 | L-Unload 分段物理提交对论文规则 refinement 的正式确认 |
| Q-new-Z5-4 | 是否要求向任意 SQL caller 开放组合写入口；若要求，选何种调用接口 |
| Q-new-Z5-5 | 异步 in-flight iteration 的 landing L-Divert 在 process 路径的精确事务归属 |
| Q-new-Z5-6 | step/retirement 结果证据与 idempotency 证据的合法保留窗口、清理权限与超时后处置 |
| Q-new-Z5-7 | 失联 process intent 的核销/隔离权限、证据、超时与 late-result 防护 |
| Q-new-Z5-8 | provider/外部逆 compensation/unknown 台账的精确状态机、ownership 外部校验、退出与 final close 阻塞语义 |

## 6.3 新增 schema 需求（逻辑层，不是 DDL）

以下条目是 Z1b/A 线物理映射必须能表达的最小逻辑载体。它们不是本合同擅自定义的物理表；若上游 schema plan 拒绝其中某项，本合同相应条款必须回设计层重裁。

| 编号 | 逻辑载体/字段 | 最小需求 | 合同使用点 |
|---|---|---|---|
| SD-Z5-01 | `CordisAuthority` / `CadAuthority` | 每域一个 singleton 权威锁行及稳定 `authority_scope` 谓词；不得用 sequence 最大值替代 | TB1.8/TB5.6、全部 authority SQL |
| SD-Z5-02 | `Episode` lifecycle/seal 字段 | episode 状态、committed view 身份、outcome、`inverse_intake_sealed`；支持 `FOR SHARE/FOR UPDATE` 行锁语义 | TB1.15/TB4.8/TB5.8 |
| SD-Z5-03 | `InverseLedger` | `(fiber,episode,seq)` 唯一、descriptor digest/version、`input_hash`、`pending/consumed/inverse_failed` 状态、失败诊断引用 | TB4.4/TB4.7–TB4.14 |
| SD-Z5-04 | `StepCheckpoint` | 按 `step_key` 唯一查原提交结局，保留不可变 `input_hash` 与结果/outcome 证据 | TB4.3–TB4.6 |
| SD-Z5-05 | `AcquireIntent` | execution/attempt/idempotency/fencing 身份、`input_hash`、`settlement_status`（含 planned/claimed/dispatched/unknown 与终态）、dispatch/receipt/reconciliation 证据引用 | TB1.15/TB4.1–TB4.8 |
| SD-Z5-06 | `EffectTarget` ownership 元数据 | stable `target_key`、`owner_effect_id`、`owner_effect_version`、观测域可比较身份 | TB4.11/TB4.12/W3 |
| SD-Z5-07 | `AdmissionState` 投影 | 在单一准入快照中暴露 caller target/ω、pin digest、provider lifecycle、retire-requested/sealed | TB5.4/TB5.8/TB5.9 |
| SD-Z5-08 | `ReceiptJournal` | 根帧诊断 receipt、defer/no-advance receipt、非权威 `host_observed_abort` 的类型区分与保留身份 | TB1.9/TB3.2/TB4.8 |
| SD-Z5-09 | `PinC` / relied guard | `(consumer_fiber,consumer_episode,key,provider_fiber,provider_episode,contract_digest)` 与活跃 relied 判定的可读投影 | TB5.1–TB5.5 |
| SD-Z5-10 | `CadLease` / `CadRelease` | generation、manifest_digest、lease_status/active 引用、封存/GC 证据 | TB5.1/TB5.3/W4 |
| SD-Z5-11 | `CompensationIntent` | inverse identity、execution/attempt/idempotency/fencing、input_hash、span 状态、inspect/receipt 证据引用 | TB1.16/TB4.8–TB4.13/W2 |
