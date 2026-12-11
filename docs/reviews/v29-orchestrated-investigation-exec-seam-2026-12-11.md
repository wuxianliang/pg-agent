# V29 W2 调查：Request / approval / compensation / exec seam

日期：2026-12-11
范围：编排计划 W2。只读调查，不修改 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`，不提交。

判词只用三档：**confirmed** 合同文本自身推得出缺口或歧义；**refuted** 该说法与现文冲突，或所描述的交错被现文已有机制排除；**unresolved** 现有设计与对照文档还不足以分出。每条都单独标出修正应写进当前设计，还是只进入 G0 冻结项。

行号取自本次阅读时的源文件。阅读时 §8.7 仍保留 W1 要改的“过期先于 COMMIT 则零 boundary”原句，因此下面的 §8.7 与 §9 行号与编排前备份一致。W1 若随后改动更前的段落，行号可能下移；句子内容以路径为准。

## Context / Scope

问题来自编排计划 W2。第一轮把 Request unknown 的持久化承诺和补偿批准到期当成 P0，把跨层结局映射当成 P1。第二轮 GPT lane 维持并加强这几条，并新增补偿 admission 回执与 retry wire 绑定。Claude lane 用另一套编号，把 `approval_revoke` 写成与到期并列的竞态，并把 `found`、`settled`、`run_cancel` 分开裁决。W1 已经负责三件共识项：首次 claim 与 `resolved_not_sent` 的共同线性化点、批准到期的两段检查点、`compensating → resolved_not_sent` 的拆名。本记录不重裁这三件。

本轮回读了 V29 主设计的相应条款，并用原文核对 V24 Kernel、V24 会话、V25 Core、V26 r2、V27 Runtime。证据包里的行号只当索引；下文行号都是源文件当前内容。

对照文件：

| 简称 | 路径 |
|---|---|
| V29 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` |
| V24 Kernel | `docs/designs/v24-kernel-boundary-refactor-2026-12-08.md` |
| V24 会话 | `docs/designs/v24-session-control-design-verified-2026-11-05.md` |
| V25 Core | `docs/designs/v25-external-execution-core-design-2026-12-06.md` |
| V26 r2 | `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md` |
| V27 | `docs/designs/v27-session-control-runtime-2026-12-08.md` |

Oracle 立场，供 W5 对照，不代替下文判词：

- 第一轮 Request unknown 与批准到期：`prompt-exports/oracle-review-2026-12-11-203806-new-chat-bb2d7a-72c8.md` L15–L25。第一轮已经写明行锁能排序撤销事务，排不了的是到期。同文 L31 把 `found` / `UNKNOWN_DEBT` 放进“映射不完整”，没有单独说 §9.4 表格与策略段互相矛盾。
- 第二轮 GPT lane：`prompt-exports/oracle-review-2026-12-11-205607-new-chat-0c9f1b-7777.md` L56–L57、L63、L82–L83。短稿同一判断在 `prompt-exports/oracle-chat-2026-12-11-205943-new-chat-a4cb7a-5647.md` 的 GPT lane。
- 第二轮 Claude lane：`prompt-exports/oracle-chat-2026-12-11-205943-new-chat-a4cb7a-5647.md` L91–L97、L110、L119–L122。Claude 把撤销成功后 boundary 仍提交写成独立反例，并把 `settled` 从前置条件里删掉作为修正。

V29 §17.2 L1138–L1140 写明：G0 冻结项“不是设计缺口”。两种合法读法会导致不同公共行为时，必须先改设计正文；行为已经唯一时，schema、锁模式和 golden vector 留给 G0。

## Findings

### Q1. Request unknown 不能承诺总是写下不可变 pending receipt

**confirmed.** §9.1 把“调用方看不到提交结果”和“PostgreSQL 里已经有一张不可变 pending receipt”写成了同一句话。这两件事不能同时成立。

现文同时要求：

- 写命令同键同 payload 返回原 receipt，异 payload conflict；结果 unknown 时保留原 key 对账。V29 §9.1 L667。
- `committed`、确定性 durable failure 和 `unknown` 都写 Request receipt。`unknown` 写为不可变 pending receipt；未解决时同键重试返回 `disposition=unknown`，不得重新执行。`invalid`、pre-identity refusal、`teardown_pending/teardown_uncertain`、临时 `stale` 不写 receipt。V29 §9.1 L685。
- start 把 SessionBinding 插入、run 创建与 Request receipt 放进同一事务。V29 §9.1 L736。
- receipt 与领域写在同一事务。V29 §10.2 L876。
- `request_resolve` 的参数就是 `principal、request_key、request_verb、resolution_ref`，行为是给 pending/unknown Request 追加终局。V29 §9.5 L845。operator verb 共用六动词的 replay/conflict。V29 §9.5 L855。

由此可以直接推出三个不能同时兑现的承诺：

1. `start` 的事务已经提交成功回执，随后 COMMIT ACK 丢失。调用方看到的是 unknown。库里那张回执是成功回执，不是 pending。调用方此时也不能再写一张 pending：成功回执按 L685 不可改写，同键异 payload 则是 conflict。
2. 同一事务回滚，并且数据库暂时不可读。调用方同样看到 unknown，但 pending receipt 并不存在，也写不进去。L685 却要求未解决的同键重试“不得重新执行”。没有行可重放时，这句话会把一次回滚变成永久卡键。
3. 调用方为了兑现“unknown 即已有 pending”而在恢复后补写 pending。若前序事务其实已提交成功回执，补写与“唯一回执、成功回执不改写”冲突。

历史合同没有给这个无条件落账承诺提供依据：

- V24 Kernel L119：`unknown` 表示调用结果不可判定，不表示未提交；重试必须沿用原 request key。同键同 payload 返回原 receipt，异 payload conflict。L118。它没有说 unknown 本身已经是一张 pending receipt。
- V24 Kernel L121：`(principal, session)` 上的事务级 advisory lock 把首次创建串行化。这是准入点，不是“未知即已落账”。
- V27 L58 与 L197：结果未知时保留原 key 对账，禁止自动生成新 key。持久证据列是“原 request key、canonical digest”，允许动作是同键查询或重试对账。
- V24 会话 L430–L432、L631–L632 是更早的 S0 门面：`intent` 在调用内核之前写入；恢复按 `run_request_key` 查 `host_request`，命中则补完，未命中才允许同键重试；`deferred` 不得第二次变成 committed。这是“先有持久 intent，再调用”的另一套相位。V29 的 start 没有这个先写 intent 的相位，不能借用它来证明 pending 已经存在。S0 只说明旧合同把“已持久”和“调用结果未知”分开了。

公共合同应改 §9.1，而不是把两种观察继续交给 G0 各选一种。

1. **提交未确认。** 调用方得到 `disposition=unknown`，只表示这一次提交结果不可见。不承诺 pending receipt 已存在，也不承诺成功回执不存在。客户端保留原 `(principal, request_key)` 与原 canonical payload。服务端在该键的串行化点上先读已提交回执：有则 replay，回执可以是成功、确定性失败或已确认 pending；没有回执，并且该锁下已经没有仍能提交的前序事务，才允许同键准入一次。不得为了补写 pending 而覆盖已存在的成功回执。串行化点沿用与 V24 Kernel L121 同形的事务锁或等价唯一约束：前序事务未结束时，后到者等待，不得并行准入。调用方不必在重试前自行证明回滚。
2. **已确认 pending。** 只有权威读读到已提交的 pending receipt 时，同键重试才固定返回该 pending 的当前对账状态，并且不得重新执行。终局只追加 linked terminal receipt，原 pending 不改写。未确认且权威读没有回执时，`request` 对象缺省；已确认 pending 时才填写 `request.state=pending`。这是 L707 现有 `pending|resolved` 的使用条件，不是新的业务状态机。
3. **`request_resolve` 拆键。** operator 自己的幂等键与目标请求分开。建议字段为 operator 的 `request_key`，加上 `target_principal`、`target_request_key`、`target_verb`。它只给已经确认的 pending 追加终局，不重新执行原命令。现在的 L845 把同一个 `request_key` 同时当作 operator 幂等键和目标命令键；同键异 payload 按 L685 会 conflict，resolution 自己会被原命令的 payload 规则挡住。

零写的 `invalid`、pre-identity、`teardown_*` 和临时 `stale` 继续不写 receipt。这条保留，Q3 只把“已经扣了预算的拒绝”从其中划出去。

**归属：** 上面三句是当前设计修正，落在 §9.1 与 §9.5。G0 冻结回执状态的列、`(principal, request_key)` 唯一约束，以及 ACK 丢失的三条向量：已提交成功、已提交 pending、已回滚且无行。在设计句子落下之前，不能把“unknown 一律有 pending 行”写成 §17.2 的实现细化。

### Q2. `approval_revoke` 有没有独立于行锁的竞态

**refuted** 作为独立竞态。**confirmed** 的只是撤销侧少了一句：必须占用 boundary 已经在锁的那一行，并且把两种已提交结果分开返回。到期仍是 W1 的问题，行锁确实排不了时钟。

Claude 的反例是：`approval_revoke` 先返回成功，随后一个已经持有 approval 锁的 boundary 事务提交，补偿照样执行（`a4cb7a` L91、L110）。第一轮 L24 和 GPT 第二轮 L57 的说法相反：行锁可以排序撤销事务和 boundary 事务；排不了的是“校验时未过期、COMMIT 时已过期”。

现文已经要求 boundary 一侧持锁直到它自己的提交点：

- compensation boundary 事务同时锁定 obligation、approval 与 policy，重验绑定、未撤销、未过期，并在同一事务写 boundary、消费 approval。V29 §8.7 L637。
- `approval_revoke` 撤销尚未跨 boundary 的补偿批准；已跨 boundary 的 attempt 继续按 unknown debt 对账。V29 §9.5 L840。

“消费 approval”是对 approval 行的写。撤销也是对同一批准的写。两者若落在同一行，写锁保持到事务结束：撤销事务在 boundary 释放锁之前不能提交，也就不能先返回成功。Claude 的先后顺序在这把锁上不成立。先提交的是 boundary 时，撤销随后只能观察到“已经消费”；先提交的是撤销时，尚未取锁的 boundary 重验会看到未撤销条件失败，L637 要求零 boundary。

现文没有把这把锁写到 `approval_revoke` 上。实现若把撤销写到另一张表，或只插入一条不与消费冲突的事件，L840 的“尚未跨 boundary”就没有线性化点。返回值也没有区分两种已提交结果。L849 的 `result.state` 可以承载这个区别，但动词行没有规定用它。

这不是第二套批准机制。到期不经过这把锁：事务可以在有效期内通过“未过期”检查，停到到期之后再 COMMIT。该过强承诺留在 L637 后半句，由 W1 改成两段检查点。本条不重写到期。

最小设计修正，加在 §8.7 L637 的锁定句和 §9.5 L840：

1. `approval_revoke` 与 boundary 消费同一 approval 行，冲突写锁保持到各自事务结束。撤销调用在观察到该锁释放之前不得返回。
2. 返回时只有两种已提交结果，disposition 都是 `committed`，因为两者都是 operator 命令的持久结果。`result.state=revoked`：批准尚未被消费，此后未持有该锁的 boundary 不得再消费它。`result.state=already_crossed`：boundary 已提交；本调用不撤回已跨 boundary 的 attempt，后续仍按 L840 的 unknown debt 对账。不要把第二种返回成 `invalid`，否则会掉进 L685 的“invalid 不写 receipt”，并和 Q3 的预算回执规则缠在一起。
3. 行锁不约束批准到期。到期检查点以 W1 的两段式文字为准，本条不另立机制。

**归属：** 第 1–3 句是当前设计的收窄，不是新的 P0 机制。G0 冻结锁模式（与 `UPDATE` 冲突的行锁即可）、`result.state` 这两个值，以及 revoke-first、boundary-first 两条向量。L638 已经点名 boundary-first 与撤销后到，G0 把它们接到上述返回值上。

### Q3. 补偿 admission 拒绝扣预算，但 `invalid` 不写 receipt

**confirmed.** 同一次拒绝被要求留下预算副作用，又被放进明确不写 Request receipt 的 disposition。拒绝响应丢失后，合同没有同键重放，预算可能扣第二次。

三句合在一起就是缺口：

- approval 缺失、撤销或过期时，只在 `compensation_attempts` 记下该 admission attempt 为 `known_not_sent`，不改写原 obligation 的 unknown/settled，不清除原 debt；不消耗 execute attempt，但计入 3 次 admission / 5min 总预算。V29 §8.7 L636。
- 每个 obligation 最多 3 次 compensation attempt、总墙钟 5min；新 `request_key` 不重置预算。V29 §8.7 L634。
- 无效、过期或撤销返回 `disposition=invalid, error.code=approval_invalid`。V29 §9.5 L852。
- `invalid` 不写 Request receipt。V29 §9.1 L685。operator verb 却声明使用同一套 replay/conflict。V29 §9.5 L855。

L685 的前半句又说“确定性 durable failure”要写 receipt。这次拒绝若已经插入 `compensation_attempts`，它就是一次确定性的持久失败；后半句又因为 disposition 是 `invalid` 而禁止写 receipt。实现可以选任何一边。选不写回执时，客户端丢失响应后用同一 `request_key` 重入，服务端没有 receipt 可 replay。L612 只说 obligation API 的同键重放不重复状态迁移，没有说 `compensation_attempts` 以 `(obligation, request_key)` 唯一。于是第二次插入会再占 3 次预算中的一次。新 key 不重置预算（L634）只阻止换键刷预算，不阻止同一键因丢 ACK 被算两次。

V24 Kernel L118–L119 和 V27 L58 只有同键回执纪律，没有这种“无回执但扣预算”的副作用。它们证明不了 V29 可以省略这张回执。

最小设计修正，改 §8.7 L636 与 §9.1 L685 的交界，不改 3 次 / 5min 这个额度：

1. 零写拒绝保持今天的无回执规则：参数非法、`policy_mismatch`、obligation 或 run 状态不允许。这些路径不插入 `compensation_attempts`，不扣 admission 预算，disposition 仍是 `invalid`。
2. 批准缺失、撤销或过期继续按 L636 计入 admission 预算。这次拒绝与 `compensation_attempts` 行在同一事务提交，并写入可重放的确定性失败回执：`ok=false`，`error.code=approval_invalid`，disposition 用 `committed` 而不是 `invalid`。L698 已经允许 replay 保留首次持久化的非 ok 错误。原 obligation 与原 debt 仍不改写。
3. 同一 `(obligation, request_key)` 重放返回这张回执，不插入第二行，不第二次扣预算。这张事务自己的 ACK 丢失沿用 Q1 的未确认语义：同键重入先查回执，不得假定预算行已经存在，也不得在查到回执后再扣一次。

**归属：** 三句都是当前设计。G0 冻结该回执与 admission 行的链接、唯一键，以及“拒绝 ACK 丢失后同键只扣一次”的向量。额度数字、`known_not_sent` 只落在 compensation attempt 上、不消耗 execute attempt，都保持不变。

### Q4. provider retry 的稳定 key 是否缺 wire 绑定

**confirmed** 稳定 key 没有出现在 v1 帧上，因而不能单独证明对端按它去重。**refuted** 一条更宽的读法：v1 process profile 已经允许“靠对端去重所以可以新开 attempt”。那条读法和 V25 的 base profile 相反。

账本侧和帧上的字段不是同一个：

- 同一 execution 的策略批准重试保持 `external_execution_id` 与 `idempotency_key` 不变，物理 attempt 递增。V29 §4.3 L181。
- 只有账本批准的版本化策略可以创建新 attempt；adapter 不得自行推断自动重试。V29 §8.4 L530。adapter 不得在 V29 里另写一套 retry 规则。V29 §8.2 L492。
- process 帧的 reservation 必须是 `v25:<external_execution_id>:<attempt>`。V29 §8.6 L578–L589。attempt 变了，reservation 就变。
- V25 同样规定 `idempotency_key` 跨 attempt 稳定（V25 Core L87），而 invoke 帧的 reservation 是 `v25:<execution_id>:<attempt>`（V25 Core L305–L308）。evidence 记录里虽有 `idempotency_key`（V25 Core L258），那是 host 证据，不是请求帧。
- base profile 不提供对端幂等或 inspect；`idempotency_key` 只用于 host 关联，不能假设 backend 去重。V25 Core L299–L300。
- `send_uncertain` 用原 dispatch identity 对账，不自动重发。V29 §9.3 L789；V25 Core L139 把 `send_uncertain` 结算为 `UNKNOWN_DEBT` 并禁止自动重试。

因此：账本里有稳定 key，只说明 host 能把多次 attempt 关联到同一次 execution。v1 帧把 attempt 编进了对端看得见的 reservation，稳定 key 本身不在帧上。对端即使想去重，也看不到这个 key。

V26 r2 L232 是另一条历史义务：provider 收到的 acquire 携带 `idempotency_key`，同 key 必须返回相同结果并且不得重复获取；不能承诺幂等或可查询的操作不得自动重试。V29 §8.6 L573 把 daemon、prepare/release/inspect 和多 host 排除出首版，所以不能把 r2 的 acquire/inspect 整段搬进 v1 process 帧。r2 只支持“没有对端义务就不准靠去重重试”这一条。

GPT 的条件句“若首发允许依赖 provider 去重的策略”在 process base profile 上不成立：V25 L300 已经禁止这种假设，V29 L492 禁止 adapter 另写 retry 规则。缺口是 V29 自己的 L181 和 L530 没有复述这条禁止。只读 V29 的人可以把“策略批准重试，且 idempotency_key 不变”理解成对端会去重。Gateway 的 provider 路径更开：§9.3 L773–L789 没有规定 `send` 携带哪个稳定字段。§8.1 又要求 provider 外部 IO 经过 V25。

最小设计修正，写在 §4.3 L181 与 §8.4 L530 旁边，不改帧形状：

1. v1 process profile 继承 V25 L300：不得假设 backend 按 `idempotency_key` 去重。reservation 含 attempt，它不是跨 attempt 的去重键。
2. 版本化 retry policy 可以创建新 attempt 的前提，仍是账本已有的安全类，至少包括有可信负证据的 `known_not_sent`。依赖对端去重才安全的策略，必须在获批 descriptor 里写明稳定 wire 字段、该字段跨 attempt 的字节是否相同，以及对端同键不重复执行的义务。建立不了这个绑定，就拒绝该策略。
3. 本条不放宽 `send_uncertain` / `UNKNOWN_DEBT` 的禁止自动重发。不把 r2 的 acquire/inspect 纳进 v1 必选帧。

**归属：** 三句是当前设计。G0 在 `v29-exec-seam/v1` 的 retry policy 翻译里冻结这条拒绝的 schema 和一条负向量：只有账本 key、没有 wire 字段的去重策略不得创建新 attempt。process 帧的字段闭集保持 L578。

### Q5. Claude 三条主张

#### Q5a. `found` 与 `UNKNOWN_DEBT` 是否直接冲突

**confirmed.** 同一次“`blocked_unknown` 上 reconcile 得到 `found`，且 V25 原 attempt 已经是 `UNKNOWN_DEBT`”事件，§9.4 的表和策略段给出了不同的 run 后继。

- 表的退出条件：reconcile `found` → `running` 或 `terminal_cancelled`。V29 §9.4 L814。
- 策略段：`found` 只在 V25 原 attempt 尚未 terminal settle 时允许原身份 settle 并进入 settled；若 V25 已为 `UNKNOWN_DEBT`，只能 annotate/resolved，run 保持 `blocked_unknown` 或进入 `terminal_blocked`，不得覆盖未知结局。V29 §9.4 L825。
- obligation 边上有同一限制的另一处写法：`unknown → settled` 仅当原 attempt 尚未 terminal settle，`unknown → resolved` 仅用于 annotate。V29 §8.7 L607。

`found` 不是成功。Gateway status 的闭集是 `found | known_not_sent | pending | unknown`。V29 §9.3 L781。V27 L189 的用法是：`found` 才可以继续 settle，`known_not_sent` 才允许策略性重试，`pending/unknown` 保留债务。V25 Core L139：`send_uncertain` 结算成 `UNKNOWN_DEBT` 之后，后续证据只能 annotate/reconcile，不能覆盖为成功。

因此 `found → running` 在一种情况下是合法的：原 attempt 还没有 terminal settle，证据 settle 出一个可以继续的 tool 结果，并且没有 cancel intent。表把这个后继写成了无条件退出。策略段禁止的是另一种情况：账本已经是 `UNKNOWN_DEBT`。同一事件不能既进入 `running`/`terminal_cancelled`，又保持 `blocked_unknown` 或只进 `terminal_blocked`。`blocked_unknown` 恰恰是对账预算耗尽或对账不可用之后的状态（L805、L820），也是最可能已经留下 `UNKNOWN_DEBT` 的状态。`awaiting_reconciliation` 那一行（L813）并没有写 `found → running`，所以冲突集中在 L814。

这和 W1 要拆开的 `compensating → resolved_not_sent` 不是同一条边。W1 改名不能代替本条。

最小设计修正，改 L814 的单元格，让 L825 成为这一格的唯一读法：

1. `found` 只表示对端找到了这次 dispatch，然后按证据 settle。
2. 原 attempt 尚未 terminal settle：原身份 settle。可继续的 tool 结果且没有 cancel intent → `running`；已有 cancel intent → `terminal_cancelled`；结算为失败则不回到 `running`。
3. V25 已是 `UNKNOWN_DEBT`：只 annotate，不覆盖结局。run 保持 `blocked_unknown`，或经 `debt_resolve` 进入 `terminal_blocked`。这一格不得写 `found → running`。

**归属：** 三句是当前设计。完整的跨层迁移表（V25 attempt、原 obligation、补偿 attempt、Cordis effect/run/debt 的写者与提交点，以及 boundary 前 `known_not_sent`）在这三句落下之后属于 G0，对应 §17.2 第 1–2 条。四标签映射（L520）保留。

#### Q5b. `settled` 作为 compensation 前置是否错误

**refuted** Claude 的改法：从允许集合里删掉 `settled`。**confirmed** 同一条总括前置写错了范围：它不看 settle 结局，并且绑到了每一个 operator verb 上。

Claude 的原文是：允许 obligation 处于 `settled` 时执行 `run_compensate` / `run_reconcile`，与“只补偿已提交 child”不一致；修正是去掉 `settled`，或限定为“settled 且结果是已提交”（`a4cb7a` L96、L122）。

删掉 `settled` 会拆掉现文已经写明的边：

- `evidence_ready → settled | compensating`，`settled → resolved | compensating`。V29 §8.7 L605–L606。
- evidence ready 且父已失败：原身份 settle，obligation → `settled`，再按 policy 进入 compensating 或 resolved。L626。
- 已经 `settled` 且父已失败：不重复执行原 child，obligation → resolved 或 compensating。L627。
- `run_compensate` 的行为就是对指定已提交外部 child 执行补偿，并把 run 改为 compensating。L842。
- compensating 的定义是已提交外部 child 需要补偿。L806。

这条路径是“child 已经 settle，补偿还没开始”。operator 要能从 `settled` 进入 compensating。`unknown → compensating` 另有 `unknown_safe=true` 的限制（L633），不能用来代替 `settled` 这条边。

总括句本身仍是缺口。V29 §9.5 L853：obligation 不在 `unknown/settled/compensating`，或 run 不在 `blocked_unknown/compensating`，就返回 `invalid_state`。它没有写明只约束 `run_compensate`。后果有两边：

- 过宽：任何 `settled` 都可通过。adapter 的正常顺序是 settle 之后 `mark_settled`（L614）。V25 允许 `DISPATCHED` 在可信负证据下 receipt `known_not_sent`（V25 Core L130），也允许 `CLAIMED` 在无 boundary 时直接 settle `known_not_sent`（V25 Core L128）。后者在 V29 里进入 `resolved_not_sent` 而不是 `settled`（L622）。前者没有单独的 obligation 行。若 `mark_settled` 也用于 boundary 之后的 `known_not_sent`，L853 会允许补偿一个并未发出的 child，这和 L806 的“已提交外部 child”不一致。文本没有把这个 outcome 映射写死，所以“`settled` 一定包含 `known_not_sent`”本身是 **unresolved**；不分辨 outcome 就已经足以让前置条件失真。
- 过窄：`obligation_reconcile` 在 L624 与 L836 上必须处理 `planned` / `visibility_unknown`。L853 会把这些状态挡成 `invalid_state`。这和补偿前置是同一句误伤，应一起拆开。

最小设计修正，用分动词前置替换 L853，保留 `settled → compensating`：

1. `run_compensate`：obligation 为 `unknown` 且 policy `unknown_safe=true`；或 obligation 为 `settled`，且其 V25 outcome 是冻结 policy 明确要补偿的已提交外部效果（`responded_ok` / `responded_error`，或 policy 允许的 `UNKNOWN_DEBT`，后者继续沿用 L633 的 no-op/幂等条件，不新设旗标）；或 obligation 已是 `compensating` 且仍在 L634 的预算内。`known_not_sent` 与 `resolved_not_sent` 返回 `invalid_state`，不写 admission，不扣预算。
2. `run_reconcile`：run 为 `blocked_unknown`。它打开对账窗口，不因为 obligation 已是 `settled` 就创建新的外部 attempt。
3. `obligation_reconcile` 继续接受 L624 的 `planned` / `visibility_unknown`。L853 不再覆盖它。

**归属：** 三句是当前设计。G0 冻结按 outcome 拒绝的向量。不新增 compensation policy 字段。

#### Q5c. `run_cancel` 对 `blocked_unknown` 的 intent 是否不足

**confirmed.** 对账之后要进入哪个终态，句子写了；让这个选择在崩溃或更晚的 `found` 之后仍然有效的持久 intent，只写在 compensating 上。Claude 标成 `still_uncertain`（`a4cb7a` L97）。两段现文已经会导出不同的公共行为，不必再等一份实现。

- compensating：`run_cancel` 记录 intent，不停止 compensation。V29 §9.4 L818。动词行写的是记录 `cancel_requested`、抑制 successor、继续 compensation。V29 §9.5 L843。
- `blocked_unknown`：同一动词行说取消后续推进、不撤回在途 child，并在 child 对账之后进入 `terminal_cancelled` 或 `terminal_blocked`。L843。它没有说 `Run.cancel_intent` 写在哪里。
- 表的退出条件仍是 reconcile `found` → `running` 或 `terminal_cancelled`。L814。这一格不读 cancel intent。
- `control.cancel_requested` 是响应字段，在 blocked_unknown 响应里必填。L703。它不是崩溃后还能读到的 run 记录。
- `awaiting_reconciliation` 明确写了 session cancel 记录 intent，对账终态之后按该 intent 选择终态。L813。`blocked_unknown` 没有对应的一句。

两种读法都会宣称自己符合正文。读法 A：L843 的“取消后续推进”已经足够，`found` 之后不得回到 `running`，intent 与 compensating 共用 `Run.cancel_intent`。读法 B：持久字段只在 L818 对 compensating 写明，L814 仍允许 `found → running`；`run_cancel` 返回之后若进程崩溃，恢复只看见 `blocked_unknown`。读法 B 会把一次已经接受的取消变成继续执行。这和 L843 的“不撤回在途 child，但对账后进入终态”不是同一个结果。

最小设计修正，与 Q5a 一起改 L814，并在 L818 把字段扩到两个状态：

1. `blocked_unknown` 上的 `run_cancel` 与 compensating 一样，在 operator 回执同一事务里写入 `Run.cancel_intent`。不撤回在途 child，不因此启动 compensation。
2. 只要该 intent 已提交，后续 `found` 或 reconcile 不得把 run 送回 `running`。child 对账到没有阻塞性 debt 的终态 → `terminal_cancelled`；仍有未解决 debt，或原 attempt 已是 `UNKNOWN_DEBT` → `terminal_blocked`。
3. compensating 的原句保持不变：记录同一字段，抑制 successor，补偿继续。

**归属：** 三句是当前设计。G0 增加一条崩溃向量：`run_cancel` 已提交、进程重启、之后的 `found` 不恢复 `running`。不新造第二套 cancel 字段。

## Recommendations

W5 只吸收下表“当前设计”列。G0 列在对应句子落下之前不冻结通过条件。W1 的三处共识修订保持独立，不由本表替换。

| 问题 | 判词 | 当前设计 | G0 冻结项 |
|---|---|---|---|
| Q1 Request unknown 与 pending receipt | confirmed | 拆开提交未确认与已确认 pending；同键先读后准入；`request_resolve` 拆出 operator 幂等键与目标键 | 回执列、唯一约束、ACK 丢失三条向量 |
| Q2 `approval_revoke` 独立竞态 | 独立竞态 refuted；撤销侧缺句子 confirmed | 与 boundary 消费同一行；返回 `revoked` 或 `already_crossed`；到期仍交给 W1 | 锁模式与 revoke-first / boundary-first 向量 |
| Q3 admission 扣预算而无回执 | confirmed | 扣预算的拒绝与失败回执同事务；零写拒绝不扣预算；同键只扣一次 | 回执链接、唯一键、丢 ACK 向量 |
| Q4 retry 稳定 key 的 wire 绑定 | 缺绑定 confirmed；v1 已允许对端去重 refuted | 复述不得假设 backend 去重；去重型策略必须声明 wire 字段，否则拒绝；不放宽 `send_uncertain` | policy 拒绝 schema 与一条负向量 |
| Q5a `found` 与 `UNKNOWN_DEBT` | confirmed | L814 按“尚未 settle”和“已是 UNKNOWN_DEBT”分成两支 | 跨层迁移表与向量 |
| Q5b `settled` 作补偿前置 | 删掉 settled refuted；总括句 confirmed | 保留 `settled → compensating`，按 outcome 收窄；拆开 reconcile 动词 | outcome 拒绝向量 |
| Q5c `blocked_unknown` 的 cancel intent | confirmed | 与 compensating 共用 `Run.cancel_intent`；已提交的 intent 禁止 `found → running` | 崩溃后 found 不恢复 running 的向量 |

建议的落点保持局部：Q1 改 §9.1 与 §9.5 `request_resolve`；Q2 改 §8.7 锁定句与 §9.5 `approval_revoke`；Q3 改 §8.7 admission 句与 §9.1 对 `invalid` 的适用范围；Q4 改 §4.3 与 §8.4 retry policy 句；Q5 改 §9.4 的表和策略段，以及 §9.5 L853。不要为这五条重写六动词封套、V25 三态或 process 帧。

## 不应改动的已有合同

这些句子已经闭合了对应关心，W5 不应把它们当成未决项重写：

- 已提交回执的同键同 payload replay、异 payload conflict，以及未知时禁止换新 key。Q1 改的是“未知是否等于 pending 已落账”，不是这三条。
- 零写的 `invalid`、pre-identity、`teardown_pending/teardown_uncertain`、临时 `stale` 继续不写 receipt。
- `send_uncertain` 不自动重发；`UNKNOWN_DEBT` 之后只追加证据。Q4、Q5a 都不放宽。
- v1 process 帧继续是 `v25:<external_execution_id>:<attempt>`。不把 V26 r2 的 acquire/inspect 纳进首版必选帧。
- boundary 事务继续在同一事务里锁 approval、重验并消费。Q2 只补撤销侧和返回值。
- 批准到期的两段检查点、首次 claim 与 `resolved_not_sent` 的共同线性化点、`compensating → resolved_not_sent` 的拆名，都属于 W1。本记录不另写一套。
- `settled → compensating` 继续是已结算 child 的补偿入口。`unknown_safe=true` 继续是 unknown 补偿的现有条件。
- compensating 上的 `Run.cancel_intent` 继续表示抑制 successor 并且不中止补偿。
- 四标签 outcome 映射保留：`responded_ok / responded_error / known_not_sent / send_uncertain`。

## 证据边界

本记录只核对设计合同与上表里的历史设计原文。没有跑实现、测试向量或数据库。PostgreSQL 行锁的结论只用在 Q2：冲突的行写锁保持到事务结束，因此“撤销已返回成功，而对方仍持有同一行锁并随后提交”这一交错不成立；它不证明到期检查可以被同一把锁兑现。

Claude 第二轮把 Q2 写成与到期同级的 P0，把 Q5b 的修正写成删掉 `settled`，把 Q5c 留在 `still_uncertain`。这三处按上文收窄或升级。GPT 第二轮对 Q1、Q3、Q4 的方向与本记录一致；Q4 多收窄了“v1 process 已经允许对端去重”这一前提。
