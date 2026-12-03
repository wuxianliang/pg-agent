# `transaction-boundary-v1` 四场景压力走查证据

日期：2026-12-03 · 对应合同：`v26/contracts/transaction-boundary-v1.md` · 合同签章：**v0-draft** · 状态：走查证据草案，未冻结。

本文件不是散文论证；每个场景给出可复审交错表。列名固定为：初始已提交状态、两个事务/调用方的动作交错、故障切点、允许的观察结果、禁止的观察结果、重试身份、合同条款引用。所有 `禁止` 观察均回指合同条款号；空洞即合同修订后重走。

## 修订日志（诚实记录）

### 第 1 轮：合同初稿 → 压力映射后发现并修订

| 发现 | 为什么初稿不能通过 | 修订 |
|---|---|---|
| F1：process body 与「一步一个 LifecycleTx」冲突 | r2 §7.1 要求 process intent 先提交再派发，外部执行不能留在数据库事务内；若仍把 process 规则步写成一个事务，W2/W3 的外部逆无法翻译为 SQL | 修订 BNF/TB1.12/TB1.13：引入 `ProcessStepSpan`，逻辑步持久边界在 settle/reconcile COMMIT |
| F2：逆集合可能在退役期间漂移 | 初稿只说逐逆续跑，未说明在飞步落地后追加逆条目怎么办；n+1 崩溃点算法会失效 | 新增 TB4.8/N-Z5-12 `inverse_intake_sealed`；新增 TB5.8/N-Z5-13 episode 入场锁 |
| F3：LIFO 前缀与缺口处理缺失 | 初稿只写 seq DESC，没有定义合法 consumed 集合、外逆序/跳洞如何处理 | 新增 TB4.9/TB4.10 与符号化 `P0/Pk/Pn` 覆盖 |
| F4：W3 所有权校验无 SQL 四要素 | 初稿只有原则，没有表名/锁类型/隔离级/WHERE，A 线无法直接翻译 | 新增 SQL-TB4-TARGET-LOCK、SQL-TB4-OWNER-COMPARE 与 consume_one_inverse 算法 |
| F5：L-Divert 行初稿成功写集含草稿残片 | 表格残留 `Cancel changes: none`，不是可实施写集 | 改为明确的 Reloading→Unloading、reason/progress/receipt 写集与失败形状 |

第 1 轮修订后重新走查得到初版 W1–W4 表。后续机检或复审若发现新空洞，将继续追加轮次，不覆盖本记录。

### 第 2 轮：机检转绿后人工语义加压发现并修订

| 发现 | 为什么第 1 轮仍不够 | 修订 |
|---|---|---|
| F6：process intent 可在 seal 临界点漏入 | 第 1 轮只让库内根步取 episode 入场锁；process intent 也是正向步入口，若不取同一短锁，可能与 lifecycle/seal 交错成“扫描时不可见、随后才提交”的逆集合漂移 | BNF/TB1.15/TB5.8 修订：`ProcessIntentTx` 先取 episode `FOR SHARE` 并验证未 retiring/sealed；新增 N-Z5-14 |
| F7：seal 的写入 owner 不明确 | 第 1 轮只说“必须先达到 sealed”，没有说明谁写、何时写、与首条逆是否原子；恢复算法会直接 `DEFER` 而永远无人推进 seal | TB4.8 与 `resume_retirement` 修订：首个 RetirementTx（空账本时最终 L-Unload）在 authority+episode FOR UPDATE 内扫描、写 seal，然后可同 tx 消费第一条逆 |
| F8：`absent_ok` 是未授权脑补 | r2 §5.3 只给所有权校验与失败纪律，没有给目标缺失的豁免描述符；保留该词会把合同扩展到设计之外 | TB4.11 删除 `absent_ok`；v1 目标缺失一律 `inverse_failed` |
| F9：retirement 已请求但 transition 未提交的空隙未入决策树 | r2 §6.4 只按 Active/Unloading/closed 列表格；底座 §5.7 又要求步边界重校验 resolution/pin。空隙内若继续新普通步，会扩大退役期间正向逆集合 | 新增 N-Z5-15/TB5.4/TB5.9；W4 Cordis 输入增补 `retire-requested-active` 并扩展到 4×5 叶 |
| F10：L-Begin 锁行在逻辑上不可能 | consumer episode 在 L-Begin 前不存在，不能先对其取 FOR UPDATE | 第 5.2 表改为 authority 串行化下的建 pin 读取；existing episode 的排空锁只用于后续 lifecycle 改变/关闭 |
| F11：READ COMMITTED 多语句准入可能混快照 | caller target、pin、provider state 若分多条普通 SELECT，各自可看到不同已提交时刻 | TB5.9 要求准入输入同语句级快照或使用 REPEATABLE READ；失败一律外层 abort |

### 第 3 轮：按 plan §4“SQL 可映射/新增 schema 需求”复核后修订

| 发现 | 为什么第 2 轮仍不够 | 修订 |
|---|---|---|
| F12：新增逻辑字段没有集中登记 | plan §4 要求写不出映射时登记新增 schema 需求；第 2 轮新增的 seal、ownership、AdmissionState、StepCheckpoint 等散在正文，Z1b 无法逐项验收 | 合同新增 §6.3 SD-Z5-01…10 逻辑 schema 需求表；`StepCheckpoint` 补入逻辑符号表 |
| F13：逆 seq 与 COMMIT 顺序的关系含糊 | r2 红线禁止用 sequence 最大值推断已提交前缀，但 M2 又要求 seq DESC；若不说明序号分配与 key 锁/独立性关系，实施者可能把物理 sequence 当恢复顺序证明 | 新增 TB4.14/N-Z5-16：seq 是账本内逻辑 LIFO 序号，shared-mutable inverse 在 key 锁后分配/插入；independent key 的交换性来自 A5 discharge |
| F14：多 provider 嵌套调用可能动态扩张 episode 锁集合 | 第 2 轮只说 consumer/provider 入场锁；若步内按需锁不同 provider，两个事务仍可能以相反顺序扩张而 deadlock | TB5.8/N-Z5-17 改为步边界预取静态可达 requires/pin 闭包；不能预取完整闭包即失败关闭，嵌套不得动态扩张 |
| F15：COMMIT-unknown 伪码的 retention guard 位置不可达 | 原伪码在 domain 分支已经 return 后才检查证据缺失；且 `retry_as_new_attempt` 容易被误读为在 ReconcileTx 内夹带执行 | 重写 TB4.2 伪码并扩展 TB4.5：先检查证据保留/authority 可用性；retry 只是决策输出，实际执行另开新顶层事务 |
| F16：步前准入拒绝与 process `not_sent` 边界不清 | 五结局是步/attempt 结局闭集；未实例化的 admission rejection 若无说明，会被误当成第六结局或 unknown | TB1.15 明确：未写 PLANNED 的 retiring/sealed 拒判是步前拒绝，不占五结局；PLANNED 后 dispatch 前可信负证据才是 `not_sent` |
| F17：teardown_safe 准入伪码误带普通 target 相干条件 | 第 2 轮 AdmissionState 伪码把 `target_equals_committed_view=true` 写在通用 admission 中，可能与 r2 §6.3 teardown_safe 不查 target 冲突 | 拆分为 SQL-TB5-ORDINARY-ADMIT 与 SQL-TB5-TEARDOWN-ADMIT；后者只要求 captured pin 有效与 op_class teardown_safe |
| F18：W4 初行走查与 episode 入场锁自相矛盾 | 第 2 轮表格让 L-Leave 在 S 仍持 provider Episode `FOR SHARE` 时并发 COMMIT；按 TB5.8 的 transaction-scoped 锁这不可能 | TB5.4 与 W4 初行改为 retirement request/target-flip 可并发提交，但 episode transition 必须等 S 释放锁；禁止观察项显式写出该不可能交错 |

### 第 4 轮：复审 N-Z5-17 的并发代价后反向修订

| 发现 | 为什么第 3 轮仍不够 | 修订 |
|---|---|---|
| F19：provider 闭包锁是过度约束且会锁掉 W4 的核心交错 | provider episode 若被整个调用事务 `FOR SHARE` 持锁，L-Leave/L-Divert 就必须等待所有可能的 consumer 调用，W4 要验证的“退役 transition 与在飞调用交错”被机制上消除；同时静态闭包锁会阻塞未实际使用 provider 的退役，放大 lifecycle 停顿。r2 实际上用 relied guard 保证 provider 存活，用 inertia 只要求已发射步落地，不要求其必然成功 | N-Z5-17/TB5.8 反向修订：transaction-scoped 入场锁只加 consumer episode，作为 inverse-intake seal 的在飞信号；provider 准入用单快照 `AdmissionState`，退役 transition 可并发。已准入调用按 inertia 落地，未准入嵌套首次普通调用读到 Unloading 仍必须拒绝。W4 初行改回真正并发 transition 走查 |
| F20：嵌套首次调用的准入时点表述不清 | 只说“步边界准入”会把父步内第一次使用某 provider 的合法检查误禁掉；但 r2 §6.4 admission 是 per-invocation，底座禁止的是重查 latest/resolution，不是禁止生命周期可用性检查 | TB5.4/N-Z5-17 精确化：provider 首次使用可 lazy admission，使用单快照状态检查；resolution/pin 仍继承父步上下文，不重查 latest |
| F21：lazy admission 不能重判 caller target/ω | 若父步内嵌套首次调用重新检查 caller target/ω 或 retire-requested，就把底座 §5.7“步内固定 resolution”误实现成步内重校验；另一方面 provider Unloading/closed 是 r2 §6.4 的 per-invocation 可用性输入 | TB5.4 再拆分三类：根步边界做完整 resolution/retire-requested 准入；嵌套首次调用只查 captured pin + provider lifecycle；teardown_safe 沿 pin 不查 target。新增 SQL-TB5-NESTED-ADMIT |

### 第 5 轮：外部逆与 process 状态机完整性复核后修订

| 发现 | 为什么第 4 轮仍不够 | 修订 |
|---|---|---|
| F22：外部逆被误塞进单条库内 RetirementTx | r2 §5.3/§7.6 明确 provider/外部逆是 compensation/saga，AGENTS 又禁止外部 IO 进数据库事务；原合同把 `InterpretOneInverse` 统一放在 CompensationBoundary 内，无法翻译 process/provider release/kill_reap | 新增 `CompensationIntentTx/CompensationControlTx/CompensationSettleTx` 与 `CompensationSpan`；TB1.16/TB4.15/N-Z5-18 明确外部动作不原子，settle 只原子落定证据/本地投影/consumed/progress；Q-new-Z5-8 登记台账恢复语义空白 |
| F23：CLAIMED/DISPATCHED 持久边界缺失 | r2 §7.4 的状态迁移和 “DISPATCHED 只是 committed dispatch boundary” 是 crash 三分的关键；原 BNF 从 PLANNED 直接跳到外部执行/settle，无法区分 boundary 前后 | 新增 `ProcessControlTx` 与 `CompensationControlTx`；TB1.17/N-Z5-19 规定 DISPATCHED 必须在发送前 COMMIT，boundary 后无 response 即 unknown/inspect，不凭内存猜 not_sent |
| F24：seal/resume 未考虑 compensation span | 第 4 轮 seal 只扫描 acquisition intent，retirement resume 只会 CONSUME；外部逆在飞时会误判为可继续下一条或重派 | TB4.8 扫描扩到 CompensationIntent；resume 增加 `RECONCILE_COMPENSATION(next)` 与 `START_COMPENSATION_SPAN(next)`；新增 SQL-TB4-COMPENSATION-SEAL-CHECK |
| F25：外部补偿失败不能等同 host-native inverse_failed | r2 §5.3 第4条把 provider/外部逆失败归入 compensation/unknown 台账，而 host 原生逆失败才直接 inverse_failed | TB4.13 分两类：库内逆失败写 inverse_failed；外部逆写 compensation/unknown 台账事实、逆保持未消费并阻塞后缀；退出/final close 语义不脑补，列入 Q-new-Z5-8 |
| F26：compensation_failed/unknown 后 resume 仍可能自动重派 | 若 inverse 仍 pending 而失败台账只作为事实存在，原 `START_COMPENSATION_SPAN` 分支会把失败当首次执行重放，违反 unknown 不重放纪律 | TB4.15 与 resume 增加 `BLOCKED_COMPENSATION_DEBT`；未解决 debt 只能 owner 修复/隔离（Q-new-Z5-8），不得自动新派或跳过 |

---

## W1：步执行中回滚

合同承重条款：TB1.7/TB1.9/TB1.10/TB3.2；三态矩阵第 3.1 节；五结局表第 3.2 节。

| 初始已提交状态 | 两个事务/调用方的动作交错 | 故障切点 | 允许的观察结果 | 禁止的观察结果 | 重试身份 | 合同条款引用 |
|---|---|---|---|---|---|---|
| 父根步 R 未提交；无 child C 的已提交 effect；外层事务 T 由 `CordisTxOwner` 开启 | T BEGIN → CaptureStepContext → Boundary(R) → Boundary(C) → C 写局部 effect+逆 → C typed error → Boundary(C) ROLLBACK → 诊断字节上送根帧 → R 显式处理错误并成功 → Boundary(R) RELEASE → 根帧统一写 receipts → T COMMIT | C 在 Boundary(C) 内、局部 effect/逆已写但尚未释放子边界时失败 | C 的 effect/逆/局部进度无残留；C 诊断 receipt 保留；R 与成功兄弟的事实/progress 随 T 提交；外层其余事实正常提交 | 禁止观察到 C effect 存在而逆不存在或逆存在而 effect 不存在（TB2.1）；禁止诊断 receipt 位于已回滚 Boundary(C) 内（TB1.9）；禁止把 C 的普通 typed error 放大成整树无 receipt 的 abort（TB1.10） | v1 不同树自动重试同一 op；若宿主之后重试根步，使用同 `step_key`+`input_hash` 查重，新顶层事务、新 attempt、新实例 | TB1.7, TB1.9, TB1.10, TB1.11, TB2.1, TB3.2 |
| 同上 | T BEGIN → Boundary(R) → Boundary(C) → C 写局部 effect+逆 → C typed error → Boundary(C) ROLLBACK → 诊断尚未/已经根帧落账 → 随后 R 或宿主决定/触发外层 abort → T ROLLBACK | C 错误已局部回滚之后、T COMMIT 之前，外层 abort | effect、逆条目、生命周期进度、诊断 receipt 全部消失；T 之外先前已提交事实不受影响 | 禁止把 failure-commit receipt 说成能穿透外层 abort（TB3.2）；禁止观察到任何来自 T 的半边 effect/逆/progress（TB1.7/TB2.1）；禁止用子边界回滚记录替代外层审计（TB1.9） | 重试必须新顶层事务，先按 `step_key` 读最后已提交状态；宿主可选另起事务写非权威 `host_observed_abort` | TB1.9, TB1.10, TB3.2, TB4.5 |
| 同上 | T BEGIN → CaptureStepContext → Boundary(R)/锁/步执行中 → `QUERY_CANCELED`/FATAL/未捕获外层 PG ERROR → 无普通错误处理机会 → T ROLLBACK 或等价失败 | 外层错误发生在任何受控 failure-commit 写 receipt 之前或之后；只要 T 未 COMMIT 即同一终态 | 该顶层事务零权威残留：effect/逆/progress/receipt 均为无；guest 实例内存随步消失；仅先前独立提交的 process intent 可存在 | 禁止把取消/FATAL 包装成 guest/父步可吞噬 typed error（TB1.10）；禁止出现权威 effect 或 receipt 残留（TB3.2）；禁止依据该 abort 直接补写确定业务失败（TB4.13） | 新顶层事务新 attempt；先读 `step_key`；若证据缺失且无法证明未提交，保持 unknown 债务 | TB1.10, TB3.1, TB3.2, TB4.5, TB4.13 |

### W1 逐表终态矩阵

| 子情形 | effect 行 | 逆条目 | 生命周期进度 | receipt |
|---|---|---|---|---|
| 1. 错误边界内回滚 + 外层提交 | C 局部 effect 消失；R/兄弟成功 effect 保留 | C 局部逆消失；成功事实的逆保留 | C 局部进度消失；R/外层成功进度保留 | C 诊断 receipt 保留（根帧统一落账） |
| 2. 错误边界内回滚 + 外层也回滚 | 全部消失 | 全部消失 | 全部消失 | **诊断 receipt 也消失**；这是外层 abort 的审计盲区边界 |
| 3. 直接外层 abort | 全部消失 | 全部消失 | 全部消失 | 全部消失；可另起新事务写非权威 host 观察，但不是原 receipt |

W1 结论：合同可回答三种情形；第 2 种情形的「诊断 receipt 也消失」已在 TB3.2 显式化，不是隐含后果。

---

## W2：提交后退役与 UNKNOWN

合同承重条款：TB1.2/TB1.15–TB1.17/TB4.4–TB4.15/N-Z5-05/N-Z5-08/N-Z5-12/N-Z5-14/N-Z5-18/N-Z5-19。以下用 `n=3` 具体化：效果产生顺序为 seq1,seq2,seq3；LIFO 消费顺序为 `x1=seq3`, `x2=seq2`, `x3=seq1`。

| 初始已提交状态 | 两个事务/调用方的动作交错 | 故障切点 | 允许的观察结果 | 禁止的观察结果 | 重试身份 | 合同条款引用 |
|---|---|---|---|---|---|---|
| episode E Active；无 active intent；L-Leave 请求已排队但尚未取得 episode FOR UPDATE | I BEGIN → lock Episode FOR SHARE → validate Active/not-sealed → write PLANNED intent → I COMMIT；L BEGIN → lock authority → wait/acquire Episode FOR UPDATE → 写 Unloading；不做 seal scan，seal/defer 判定留待首个 RetirementTx → L COMMIT | process intent 的短锁先于 lifecycle 排空锁取得；外部执行尚未开始或已 dispatch | 已提交 intent 必须之后 settle/reconcile/隔离；L-Leave 可完成状态转移；首个 RetirementTx 扫描到该 active intent 后不得 seal，退役不得开始消费 | 禁止 seal 扫描漏掉在 lifecycle 锁前已提交的 intent（TB4.8）；禁止 process intent 不经 episode 入场锁直接写入（TB1.15）；禁止 lifecycle 未持 episode FOR UPDATE 就宣称排空（TB2.2） | `(execution_id,idempotency_key)` 已持久化；后续 settle 新事务按 fence/身份采信，不重派 | TB1.15, TB2.2, TB4.8, TB5.8 |
| 同上，但 L-Leave 先取得 episode FOR UPDATE | L lock authority+episode → 写 Unloading → COMMIT；I 的 FOR SHARE 等待后在锁后读取 Unloading/retire-requested → 拒绝且不写 PLANNED | lifecycle 转移先于 intent 入场读提交 | intent 事务无 PLANNED/权威执行写入；这是步前准入拒绝，不占五结局；退役 seal 扫描无该 intent；调用方可在新逻辑身份下选择 teardown_safe/替代路径 | 禁止 I 用取锁前 Active 快照补写 intent（TB2.2/TB1.15）；禁止在 Unloading 后追加正向逆条目（TB4.8）；禁止把该步前拒判当成 unknown 外部执行或 process `not_sent`（TB1.15/TB3.1） | intent 未发送；如需新操作必须是新 execution/idempotency 身份，不能沿用被拒输入冒名重试 | TB1.15, TB2.2, TB3.1, TB4.8 |
| episode E 已 Unloading；未 sealed；无 active process intent；seq3/seq2/seq1 pending | R1 BEGIN → lock authority → lock Episode FOR UPDATE → scan 无 active intent → write `inverse_intake_sealed` → 继续 ownership/compensation seq3 → write consumed+progress → COMMIT | 首个 RetirementTx 同时承担 seal；崩溃若发生在 COMMIT 前，seal 与 seq3 consumption 都消失；COMMIT 后二者同见 | seal 与首条逆消费不构成两个可交错提交点；恢复只需按逆前缀 P0/Pk/Pn 判定，不存在“seal 已提交但逆半消费”的额外状态 | 禁止先提交 seal 再在无身份保护下另起无幂等消费（TB4.8/TB4.13）；禁止 scan 与 episode 排空锁分离（TB4.8）；禁止因 seal 成功就跳过 seq3（TB4.9） | 仍按 seq3 的 `(fiber,episode,seq)+input_hash`；seal 不是独立可重放副作用 | TB4.8, TB4.9, TB4.13 |
| episode E 已 Unloading/sealed；seq3 是 provider/process 外部逆；seq2/seq1 pending | CI BEGIN → lock authority → validate seq3 pending/fence/input_hash → write CompensationIntent PLANNED → COMMIT → CC write CLAIMED → COMMIT → CD 准备写 DISPATCHED 但在 COMMIT 前 host/backend crash | crash 在 DISPATCHED COMMIT 前；外部发送尚未被授权 | 整个 CD 回滚；无外部补偿被授权发送；seq3 仍 pending；恢复者可按同一 inverse 身份清理/关闭该 attempt 并在策略允许时以新 attempt 重新走 control boundary | 禁止把未提交的 DISPATCHED 当作已越过发送边界（TB1.17）；禁止在 control tx 内执行外部发送（TB1.16/TB1.17）；禁止跳过 seq3 消费 seq2（TB4.9） | inverse `step_key=(fiber,episode,seq3)`；执行身份 `(execution_id,attempt,idempotency_key)`；新派发必须新 attempt/fence | TB1.16, TB1.17, TB4.9, TB4.15 |
| 同上，但 DISPATCHED 已 COMMIT | CD COMMIT → host 开始/尚未开始或正在执行外部补偿时 crash；无合法 response evidence 归账 | crash 在 committed dispatch boundary 后、receipt 前 | seq3 仍 pending；存在 compensation/unknown 债务；恢复者用当前 fence+idempotency_key inspect：executed 则 settle 原 attempt，absent_guaranteed 则按协议记 not_sent/未执行分支，otherwise 保持 unknown；不得二次 dispatch | 禁止凭宿主内存“可能没 send”改写成 not_sent（TB1.17）；禁止无法证明幂等/未执行时自动重放外部补偿（TB3.1/TB4.15）；禁止把外部动作说成与 PG commit 原子（TB1.16） | 原 attempt 只能通过 `reconcile_original` 幂等补证据；重派若策略允许也必须新 attempt，不得复用旧执行上下文 | TB1.16, TB1.17, TB3.1, TB4.15 |
| 外部补偿已返回成功 receipt，但 settle 未归账 | S BEGIN → lock authority → validate fence/identity → write compensation evidence+local projection+consumed(seq3)+progress → COMMIT 成功但 caller 应答丢失 → R BEGIN → lock authority → 按 seq3/input_hash 读取 | compensation settle 提交成功但应答丢失 | R 发现 consumed 与同摘要证据，返回原结算；不重派外部补偿、不消费 seq2；若证据保留缺失则保持 unknown 债务 | 禁止因 `(execution_id,attempt)` 唯一而重放外部动作（TB4.2/TB4.15）；禁止 settle unknown 时绕过 reconcile_original（TB4.5/TB4.15）；禁止把 consumed 与 progress 拆到两个事务（TB4.13） | `(fiber,episode,seq3)+input_hash` 采信原 settle；外部执行身份只用于对账，不再是执行许可 | TB4.5, TB4.7, TB4.13, TB4.15 |
| episode E 已 Unloading；`inverse_intake_sealed`；seq3/seq2/seq1 全 pending（对照分支：本行起具体化为 host-native/wasm 库内逆，不与上一外部逆分支混同）；无 inverse_failed | R1 BEGIN → lock `CordisAuthority` → lock seq3 → ownership 通过 → compensation 成功 → 写补偿+consumed+progress → R1 COMMIT 前 host/backend 中断 | R1 尚未 COMMIT；调用方不知后续 | 整批回滚；seq3 仍 pending；续跑者重新选择 seq3；无补偿半残留 | 禁止出现补偿写入存在但 consumed 不存在、consumed 存在但 progress 不存在、或跳过 seq3 先消费 seq2（TB4.9/TB4.13）；禁止从 sequence 最大值或 COMMIT wall-clock 推断 LIFO/已提交前缀（TB4.14/TB5.6） | 稳定 `step_key=(fiber,episode,seq3)`+`input_hash`；新 attempt 先锁后读 | TB4.7, TB4.8, TB4.9, TB4.13, TB4.14 |
| 同上 | R1 同上但 COMMIT 已在 PG 内成功；应答在返回 caller 前丢失 → caller 视为 unknown → R2 BEGIN → lock authority → 以 seq3/input_hash 读取 → 发现 consumed 与同摘要结果 → 返回原结算 | **retirement 事务提交成功但应答丢失**；R2 是跨 attempt 重试 | R2 不重放补偿、不消费 seq2、不新增效果；返回 R1 的原结算；若没有证据或证据超窗/不可证完整，则保持 unknown 债务 | 禁止依赖 `(execution_id,attempt)` 唯一性后就重跑（TB4.2）；禁止同 key 异参继续（TB4.3）；禁止把旧请求自动套用到 seq2（TB4.7） | `(fiber,episode,seq3)` 是 retirement stable `step_key`；R2 新 attempt；同摘要采信，异摘要 `idempotency_conflict` | TB4.2, TB4.3, TB4.5, TB4.7 |
| seq3 已 consumed；seq2/seq1 pending；episode 未关闭 | R1(seq3) COMMIT → host 崩溃 → R2 BEGIN → lock authority → 扫 ledger  ORDER BY seq DESC → 验证 consumed 集合恰好是 LIFO 前缀 `{seq3}` → 输出 CONSUME(seq2) | 崩溃在两条逆之间：seq3 commit 后、seq2 begin 前 | seq3 保持 consumed；seq2/seq1 pending；下一步唯一为 seq2；progress 指向 seq3 的已提交消费 | 禁止把 seq3 与 seq2 合并重放；禁止因 seq3 consumed 就直接关闭 episode（TB4.10）；禁止出现 consumed `{seq2}` 而 seq3 pending 的外逆序还继续（TB4.9） | 每个逆自己的 `(fiber,episode,seq)`；不涉及重放 seq3，除非重启者先发现 commit unknown | TB4.8, TB4.9, TB4.10, TB4.13 |

### W2 n+1 崩溃点续跑覆盖（n=3 实例 + 符号全集）

| 崩溃点 | 已提交 consumed 前缀 | 恢复输入 | 唯一输出 |
|---|---|---|---|
| P0 | 空集 | seq3/seq2/seq1 pending | CONSUME(seq3) |
| P1 | `{seq3}` | seq2/seq1 pending | CONSUME(seq2) |
| P2 | `{seq3,seq2}` | seq1 pending | CONSUME(seq1) |
| P3 | `{seq3,seq2,seq1}` | 无 pending；无 inverse_failed | CLOSE_OR_CONFIRM_L_UNLOAD |

<INVERSE-RESUME-COVERAGE n="symbolic">
point: P0 (k=0, before x1) -> CONSUME(x1)
point: Pk (1<=k<n, after xk commit and before x[k+1]) -> CONSUME(x[k+1])
point: Pn (k=n, after xn commit and before close) -> CLOSE_OR_CONFIRM_L_UNLOAD
</INVERSE-RESUME-COVERAGE>

W2 结论：跨 attempt 幂等不靠 `(execution_id,attempt)` 唯一性，而靠稳定 `step_key+input_hash` 锁后查验；每条逆一个提交点使任意两条逆之间的恢复点可判定。seq 只是 seal 后全账本的逻辑 LIFO 序号，shared-mutable 逆在 key 锁后分配/插入，不能反用为已提交前缀证明（TB4.14）。

---

## W3：新版本覆盖后退役旧版（A→B→C）

合同承重条款：TB4.11/TB4.12/TB4.13；N-Z5-06；r2 §5.3 第 5 条不得静默回写。本场景具体化为 host-native/DB 观测域逆；provider/外部逆的 compensation/unknown 分支见 W2 与 Q-new-Z5-8。

初始事实：旧 episode E1 的 host-native effect `eB` 把目标 K 从 A 改成 B 并已提交，逆 `rB` 的 PG 观测域含 K、所有者身份为 `eB`；新 episode E2 的 effect `eC` 随后把 K 从 B 改成 C 并已提交。当前权威值是 C。

| 初始已提交状态 | 两个事务/调用方的动作交错 | 故障切点 | 允许的观察结果 | 禁止的观察结果 | 重试身份 | 合同条款引用 |
|---|---|---|---|---|---|---|
| K.current=C；`owner_effect_id=eC`；`rB` pending 且要求恢复 A；E1 sealed/Unloading | R1 BEGIN → lock authority → lock `rB` → 按 stable key 排序 lock K → 读 `owner_effect_id=eC` ≠ `eB` → 不打开补偿边界执行写回 → 在外层写 `inverse_failed`+诊断+ledger suffix blocked → COMMIT | 所有权校验发现覆盖，尚未解释逆 | K 仍为 C；`rB=inverse_failed` 持久化；成功进度不前移；该 episode 后续逆与最终 release/teardown close 被阻塞 | 禁止把 K 静默写回 A 或 B（TB4.11）；禁止把 inverse_failed 写在补偿子边界内导致随回滚消失（TB4.13）；禁止跳过该逆继续更老逆或最终关闭（TB4.9） | 若重试同 inverse，stable key `(E1,seq(rB))` 查到 inverse_failed 后采信/阻塞，不重跑 | TB4.9, TB4.11, TB4.12, TB4.13 |
| 同上但所有权校验通过（对照分支：owner 仍是 eB） | R1 lock authority/inverse/K → ownership pass → open CompensationBoundary → 解释器部分写入后返回 ordinary inverse error → rollback boundary → 外层写 `inverse_failed` → COMMIT | 补偿边界内已做部分库内写入，随后出现可分类 inverse_error | 部分补偿写入随 boundary rollback 消失；`inverse_failed` 在边界外持久化；K 不处于半补偿状态；episode 阻塞 | 禁止补偿半写入与失败标记同时可见（TB4.13）；禁止失败标记随补偿回滚消失（TB4.13）；禁止把 cancel/FATAL 也写成确定 inverse_failed（TB4.13） | 同 inverse 重试读到 inverse_failed；若整个 R1 abort 则不得补写，需新事务同身份复查 | TB4.11, TB4.12, TB4.13 |
| 同上但 cancel/FATAL/backend crash | R1 lock authority/inverse/K → ownership pass → compensation 中取消/FATAL → 整个 R1 abort | 取消/FATAL/外层错误 | 该 RetirementTx 零残留；`rB` 仍 pending；恢复后重新校验所有权并可重现可判定失败 | 禁止在无法确定失败分类时补写 inverse_failed（TB4.13）；禁止补偿或 consumed 半残留（TB4.13） | `(fiber,episode,seq)`；新事务锁后重读，不凭断线记忆 | TB4.5, TB4.7, TB4.13 |

### W3 所有权校验 SQL 伪码（四要素）

<SQL id="SQL-W3-AUTHORITY">
table: CordisAuthority
lock: FOR UPDATE
isolation: READ COMMITTED
where: authority_scope = :cordis_scope
</SQL>

<SQL id="SQL-W3-INVERSE">
table: InverseLedger
lock: FOR UPDATE
isolation: READ COMMITTED
where: fiber_id = :fiber AND episode_id = :episode AND inverse_seq = :seq
</SQL>

<SQL id="SQL-W3-TARGET">
table: EffectTarget
lock: FOR UPDATE
isolation: READ COMMITTED
where: target_key = :target_key
</SQL>

<SQL id="SQL-W3-OWNER-COMPARE">
table: EffectTarget
lock: 无锁（同一行已由 SQL-W3-TARGET 锁定）
isolation: READ COMMITTED
where: target_key = :target_key AND owner_effect_id = :original_effect_id AND owner_effect_version = :original_effect_version
</SQL>

### W3 四个终态问题回答

1. **退役完成后值仍是 C**：所有权校验在写回前拦截；正向写入与退役遵守同一 canonical key 锁序，且首发 authority/episode/ledger/target 顺序固定（TB4.12）。
2. **旧逆状态**：`inverse_failed`，不是 consumed；它在外层 RetirementTx 写并提交，补偿 boundary rollback 不会擦除它（TB4.13）。
3. **校验事务/锁**：同上四个 SQL 块；READ COMMITTED、authority FOR UPDATE、inverse FOR UPDATE、target FOR UPDATE、WHERE 先稳定定位 target 再比较 owner/version。
4. **阻塞形状**：该 episode 的逆后缀、最终 release/teardown close/L-Unload 完成被阻塞；已成功消费的逆不回滚。解除/修复语义属于 Q-new-Z5-2，不由实施者脑补。

W3 结论：当前未发现「单权威写入点纪律下必然死锁」的证明；前提是正向写入也遵守 TB4.12 的 canonical key 锁序。若物理映射证明该前提无法满足，应触发 Z5 §5 停止条件回设计层。

---

## W4：并发发布/读取不混代

合同承重条款：TB5.1–TB5.9；N-Z5-10/N-Z5-13/N-Z5-15。这里同时覆盖 Cordis pin 与 CAD lease，二者只共享「不混代」验收断言，不共享状态机。

| 初始已提交状态 | 两个事务/调用方的动作交错 | 故障切点 | 允许的观察结果 | 禁止的观察结果 | 重试身份 | 合同条款引用 |
|---|---|---|---|---|---|---|
| provider P 的 retirement/target-flip 已 COMMIT，但对应 L-Leave/L-Divert transition 尚未 COMMIT；P episode 仍 Active | 新根步 N 到达并取 admission snapshot；与此同时 transition pump 等待/推进；旧已捕获 pin 的 in-flight 步 S 继续 | retirement 请求与 lifecycle transition 之间的空隙 | N 若在同快照看到 retire-requested，输出 `resolution_drift_pending`/拒绝且不新增 acquisition；S 作为已捕获上下文可完成或按 teardown_safe 收尾；transition 后按 Unloading 行处理 | 禁止把 provider 仍 Active 当作 retirement 请求不存在并开新普通步（TB5.4）；禁止把 caller target/pin/provider 状态拆到多个 RC 快照混读（TB5.9）；禁止旧 pin 在空隙内开新 acquisition（TB5.4/TB5.7） | N 未发送，不产生重试债务；若之后重试是新步边界新解析，resolution 变化则新逻辑身份（TB4.3） | TB4.3, TB5.4, TB5.7, TB5.9 |
| Cordis consumer C 持有效 `PinC` 指向 provider P episode p；P Active | C step S 锁 consumer Episode FOR SHARE、在同一 admission snapshot 看到 P Active 后开始 → P retirement L-Leave 并发 COMMIT → 已准入 invocation 不因 cancel/transition 被撤回；若 S 内某 provider 的首次普通嵌套调用尚未准入，它在自身快照读到 Unloading 时必须拒绝并使父步按 typed error/替代路径落地 | retirement transition 在 S 的准入读取后、S COMMIT 前或后发生 | 已准入调用按 inertia 落地；S 的最终结局可以是 succeeded 或 attempt_failed，但 effect/逆/receipt 原子落定；下一普通调用若读到 Unloading 拒 `provider_retiring`；新根步读到 retire-requested 则拒 `resolution_drift_pending`；teardown_safe 收尾沿 pin | 禁止把已准入在飞调用撤回成从未发射（TB5.4/TB5.8）；禁止 retirement 一开始就把已获准在飞 teardown_safe 收尾拒死（TB5.5）；禁止未准入嵌套首次普通调用借父上下文免做 provider lifecycle admission（TB5.4）；禁止新普通调用借旧 pin 开新 acquisition（TB5.4/TB5.7） | S 不重试则已；若 abort，重试是新步边界重新解析 | TB5.2, TB5.4, TB5.5, TB5.8 |
| 无在读旧步；新读者在 P 发布/退役交错后到达 | Tpub COMMIT 前后，新步 boundary 锁 consumer episode 并在同 AdmissionState 准入快照读 caller/pin/provider 状态 | publish/retirement COMMIT 与读者锁后读取的相对顺序 | 读者绑定恰好一个 committed view；读 Active 才开普通 op；读 Unloading/closed 即拒绝相应错误 | 禁止在同一根步中先按旧 P 再按新 P 重查 latest（TB5.7）；禁止把取锁前快照作为准入依据（TB2.2/TB5.4） | 新步边界重新解析即新身份；失败重试不继承旧事务 | TB2.2, TB5.4, TB5.7, TB5.8 |
| 父步已捕获 resolution/generation/pin；嵌套 child 在父步内运行 | 父步开始 → publish/retire 并发 COMMIT → child invoke/query | 并发发布发生在父步捕获后、child 调用前 | child 继承父步 resolution/generation/pin；仍逐调用校验授权/op/budget，首次使用某 provider 时做单快照 lifecycle admission；不重查 latest | 禁止 child 在父步内改绑新代次（TB5.7）；禁止借嵌套获得比父更宽 budget/capability（pgwasm §5 收窄代数，经 TB5.7 引用） | child 不是独立步边界；整根重试才新解析 | TB5.7, TB1.14 |
| CAD generation gOld 完整已发布且有 active lease；gNew 随后发布 | lease(gOld) 已 COMMIT → 查询开始 → publish(gNew) COMMIT → 查询继续 → 新查询到达 → GC 评估 gOld | publish/GC 与活跃 lease 交错 | 旧查询继续绑定 gOld；新查询绑定 gNew 或显式 STALE；GC 在 active lease/保留引用存在时保留 gOld | 禁止同一查询跨 gOld/gNew 混读（TB5.7）；禁止先物理删除再封存（TB5.3）；禁止用时间戳到期单独证明读者已停止（TB5.3） | lease id+generation+manifest_digest；查询失败不自动改绑，另起查询才重新绑定 | TB5.1, TB5.3, TB5.7 |

### W4 决策树输入解释

`generation state` 指**该读者正在考虑或已绑定的那个 provider generation/CAD generation 的状态**，不是全系统最新代次的同义词。`old-pinned` 输入本身意味着 pin/lease 已经在当前或父步上下文中捕获且仍有效；digest 不符或 lease 已失效的输入不占用额外维度，必须先失败关闭或按新读者重新进入步边界。`new-step-boundary` 是任何正在做新根步准入的读者，不因 acquisition 对象早就存在而免做准入。`retire-requested-active` 表示使该 binding 不再 resolution-coherent 的 retirement 或 target-flip 已提交但 transition 未提交的空隙，不是第九规则之外的新 lifecycle 状态。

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

W4 结论：每个读者类型 × 代次状态组合都有叶节点；决策树不承诺全系统单一代次，而承诺每次绑定单一完整代次，且旧 pin/lease 的保留义务不能被普通拒绝语义覆盖。
