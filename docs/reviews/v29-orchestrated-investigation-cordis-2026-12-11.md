# V29 W3 调查：Cordis lifecycle / inverse / terminal / cursor / canonical

日期：2026-12-11
范围：编排计划 W3。只读调查，不修改 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`，不提交。

判词只用三档：**confirmed** 合同文本自身推得出缺口或歧义；**refuted** 该说法与现文冲突；**unresolved** 现有设计与对照文档还不足以分出。每条都单独标出修正应写进当前设计，还是只进入 G0 冻结项。

## Context / Scope

问题来自编排计划 W3，对应第一轮 Oracle 的两条 P1 与两条 P2，第二轮两条 lane 没有就这四条形成同一判词：

1. 外部 inverse 是否缺少合法的分阶段提交路径，最小设计修正是什么。
2. terminal 之后，emit/listener、pin、debt、successor 边界是否真有缺口。
3. event cursor 的空页与分页是否真是 P2 缺口。
4. canonical JSON 转义，以及 `principal + ":" + client_session_key`，是否确有歧义。
5. 上述哪些必须改当前设计正文，哪些只能列为 G0 冻结项。

本轮回读了 V29 主设计的相应条款，并用原文核对第一轮与第二轮引用的 V24 Cordis、V26 r2、V24 Kernel、V25 Core、V27 Runtime。证据包里的行号只当索引；下文行号都是源文件当前内容。

对照文件：

| 简称 | 路径 |
|---|---|
| V29 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` |
| V24 Cordis | `docs/designs/cordis-plugin-system-2026-10-25.md` |
| V26 r2 | `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md` |
| V24 Kernel | `docs/designs/v24-kernel-boundary-refactor-2026-12-08.md` |
| V25 Core | `docs/designs/v25-external-execution-core-design-2026-12-06.md` |
| V27 | `docs/designs/v27-session-control-runtime-2026-12-08.md` |

Oracle 立场，供 W5 对照，不代替下文判词：

- 第一轮把四条都列为设计缺口：`prompt-exports/oracle-review-2026-12-11-203806-new-chat-bb2d7a-72c8.md` L32–L33、L40–L41。
- 第二轮 GPT lane 维持并加强 inverse：`prompt-exports/oracle-review-2026-12-11-205607-new-chat-0c9f1b-7777.md` L64–L65、L74–L75；同一判断的短稿在 `prompt-exports/oracle-chat-2026-12-11-205943-new-chat-a4cb7a-5647.md` L44–L45、L52–L53。
- 第二轮 Claude lane 用了另一套编号，没有裁这四条：`prompt-exports/oracle-chat-2026-12-11-205943-new-chat-a4cb7a-5647.md` L89–L105。`0c9f1b` 里的 Claude lane 只留下读取计划，没有技术结论。这是“未裁决”，不是反证。

V29 §17.2 L1138–L1140 写明：G0 冻结项“不是设计缺口”。因此两种合法读法会导致不同公共行为时，必须先改设计正文；只有行为已经唯一时，才把 schema、锁序和 golden vector 留给 G0。

## Findings

### Q1. 外部 inverse 的分阶段路径

**confirmed.** V29 没有一条能同时满足现有句子的外部 inverse 执行迹。缺的不是“外部 inverse”这个词，而是 `closing` 期间的持久进度，以及 `closed` 只消费结局、不发起外部 IO 这条规则。

现文把三件事写在一起：

- 每阶段一次权威事务；`deferred` 零写，不持锁等外部 IO。`L-Unload` 是 `closing → closed` 的提交阶段，只有该阶段按 seq DESC 执行 inverse。V29 §5.3 L253–L255。
- host 原生 inverse 在事务内可验证；provider/external inverse 是“合同义务 + receipt/inspect”。V29 §5.5 L273–L276。
- effect 与 inverse 同事务；外部 IO 不在事务内；越过 committed boundary 的外部动作不属于父事务回滚域。V29 §10.2 L875–L880。

若把外部 inverse 放进唯一的 `L-Unload` 事务，就违反“外部 IO 不在事务内”。若事务失败后整段重跑，已跨 boundary 的撤销会再次发出。§5.5 的 receipt/inspect 没有写明它相对 `closing` 与 `closed` 的提交点。§10.3 的崩溃窗口覆盖 obligation 与 compensation，没有 unload 期间的 inverse 进度。

已经存在、不应被这条缺口否掉的路径：

- 普通外部 invoke 已有分阶段路径：同步 invoke 遇到 process/provider 目标时返回 `external_target_requires_commit`，结束并提交父事务，再做 post-commit V25 dispatch。V29 §7.3 L461。这条约束的是 step 期间的调用，不是 `L-Unload` 的 accumulator。
- teardown 沿已冻结 pin 解析，并在应用 inverse 前校验原 effect 所有权与观测域。V29 §5.4 L265、§5.5 L271。这是解析规则，不是提交规则。
- 失败进入 `inverse_failed` 或 compensation/unknown 台账，并阻塞 dispose。V29 §5.3 L257、§5.5 L275。这是失败出口，不是可验证外部撤销的成功路径。

历史合同各给了一半，V29 没有选完：

- V24 的合法路径是不在事务内执行外部撤销。`L-Divert`/`L-Raise` 不应用 inverse，accumulator 留到 `L-Unload`；`L-Unload` 在屏障满足后于一次 `command_reconcile` 里按 seq DESC 应用。V24 Cordis L327–L330、L336–L350。闭集 inverse 的后置条件必须能在同一事务里用 SQL 验证；无法验证的外部资源标成 `inverse='unknown'`，advance 仍可提交，但必须写入显式 debt，且 Recovery Exactness 不覆盖这类 contribution。V24 Cordis L387–L405。
- V26 r2 把外部逆列为合同义务而非结构性 witness，并要求逆条目状态机续跑、回调逆使用幂等键、exactly-once claim 与 unknown 对账。V26 r2 L164–L176、L346–L350。body-loss 时 host 原生逆继续，回调逆转为 unknown debt。V26 r2 L286–L294。teardown pin 在逆回放期间保留；停摆的依赖者走 `isolate_dependency`，不得假装精确完成。V26 r2 L202–L206。

V24 的 `withdrawn_at` 只阻新解析，`released_at` 等活 pin 归零，旧 pin 在 teardown 期间仍可读。V24 Cordis L413。V29 没有把 withdraw、新 pin 获取与 release 放到同一把 contribution 锁上，也没有写明已发出的 teardown pin 在 inverse attempt 终局前仍然有效。

最小设计修正（写进当前设计，不是重写生命周期）：

1. `episode.state=closing` 时，inverse 按 seq DESC 使用持久游标，不是 `closing → closed` 那一次事务里的循环。
2. host 原生、事务内可验证的 inverse：一次权威事务应用该 seq、检查后置条件、写该 contribution 的 `released_at`。“effect 与 inverse 同事务”只覆盖这一类。
3. 外部 inverse：同一类短事务只插入或链接一条绑定原 effect 身份与观测域的 inverse attempt / ExternalObligation，不做 IO。之后走现有 V25 `claim → boundary → execute → evidence → settle`。后续事务只消费已验证 receipt，或登记 inverse/compensation debt。重试对账同一 attempt，不另开外部身份。
4. `L-Unload` 的 `closing → closed` 只有在每一 seq 已应用、已按 receipt 结算或已显式入债时合法。它消费结局，不发起外部 IO。
5. withdraw、新 pin 获取与 release 持同一 contribution 行锁。已发出的 teardown pin 保持有效，直到对应 inverse attempt 终局，或按 r2 的 `isolate_dependency` 降级为 debt。提供者不能原子地把资源代次绑到执行上时，拒绝该 inverse 并入债，不得应用。

**归属：** 上述五句是当前设计修正。inverse attempt 的列、锁顺序、代次校验向量，以及“计划已提交、boundary 尚未提交”的崩溃窗口，属于 G0。在设计句子落下之前，不能把这些 schema 当成 §17.2 已经授权的实现细化。

### Q2. terminal 后的 emit/listener、pin、debt、successor

**confirmed.** 四处边界里有两处是正文冲突或缺少线性化，两处是缺一句结算规则。第一轮把它们写成同一个“工作集合与资源释放冲突”（`bb2d7a` L33）。下面两个过强子句单独 **refuted**，避免 W5 按该强度改写。

#### Q2a. emit child 与 drain/seal

**confirmed.**

- in-flight 集合包含 ready/claimed 的 `listener_call`。V29 §5.7 L319。
- terminal drain 等待该集合清空或显式 `blocked_unknown`；同一段又写 emit-style listener 只等待 child 生成，不等待 host 执行。V29 §5.7 L321。
- terminal seal 释放 run pins，保留 provider activation pins。V29 §5.7 L307。
- pin 上冻结路径、能力与预算；teardown 沿已冻结 pin 解析。V29 §5.4 L265–L267。

这三句不能同时成立。若 drain 不等 claimed emit child，seal 仍释放它仍在使用的 run pin，则执行资格、资源保留和后续 debt 归属都没有合同。若 child 仍属于该 run 的 in-flight，则 L321 的豁免与 L319 冲突。

V24 的 emit 是：dispatch 生成全部 `listener_call` 后自身结算，子 effect 独立 advance；幂等锚点是 `UNIQUE(parent_id, ordinal)`。V24 Cordis L432–L439。run 未空时 unload `deferred` 零写；run 结束才删 run pin。V24 Cordis L371–L375。V29 把“父 emit effect 不等待”写成了“run drain 也不等待”，同时又没有给子调用独立 pin。

最小修正取较小的一支，写进当前设计：L321 的“不等待 host 执行”只描述 emit effect 自身的结算。ready/claimed `listener_call` 仍在 run drain 内；seal 不得释放仍被这些调用使用的 run pin。若产品要脱离的 emit，必须在生成事务里为每个 child 写下独立执行身份、pin 和 debt principal，并明确它不再占用父 run pin。当前正文没有这第二支，不得按已经选定来读。

barrier 顺序是 drain → recheck → assemble → publish → teardown → ready_for_successor。V29 §9.1 L745。seal 写在 §5.7，没有放进这个顺序。teardown 仍可能需要 run pin，而 activation pin 的保留（L307）不能替代这个定位。同一句设计修正应写明：seal 不早于仍持有该 pin 的 teardown 与 emit child 终局。

**归属：** 选择与收窄句子属于当前设计。独立 child 的表结构与向量属于 G0，且只有在设计选了脱离支之后才冻结。

#### Q2b. serial/bail 未派生项

过强说法（短路后必须为剩余项写 terminal 行，否则计数永远到不了）**refuted**。缺少结算句本身 **confirmed**。

`terminal_child_count == planned_listener_count` 只约束 parallel/join。V29 §5.6 L295。serial/bail 的正文是按冻结顺序执行，failed 短路，unknown 立即进入 `blocked_unknown`。V29 §5.6 L288–L298。L294 冻结的是“本次 dispatch 的 listener 集合不因新注册而改变”，不是“所有 ordinal 在首次提交时都插成行”。emit 才写了“生成全部 planned child”（L286），serial 没有。

V24 把缺的那句写明了：serial 只生成下一个未调用 ordinal；bail 时结算 dispatch，不再派生 `next_ordinal`。V24 Cordis L441–L443。V29 §2 L74 把事件五模式列为可借鉴而非原文继承，因此这句必须出现在 V29 自己的 §5.6。

最小修正，写进当前设计：serial/bail 只派生下一个未调用 ordinal；短路或 unknown 时结算该 dispatch，不再派生剩余项；未创建的 ordinal 不是 `not_sent` 行；L295 的相等式不用于 serial/bail。

**归属：** 这一句是设计正文。对应向量是 G0。

#### Q2c. 不产生成功 continuation 的 tool batch

**confirmed，** 范围只到 tool batch，不到 event dispatch。

tool batch 在全部 sibling terminal 之后才生成 continuation；unknown/not_sent 计入 terminal，但不产生成功 continuation。V29 §5.7 L306、L320。“成功”二字使失败出口仍然开放：失败结果可以回到 model，也可以让 run 进入 `terminal_failure` 或 `blocked_unknown`。显式 terminal 路径只点了 budget exhaustion、model failure 和 final。V29 §5.7 L308。

event fan-out 已有出口，不属于本缺口：aggregate 回调用方 fiber，必须包装成单一 pin-scoped tool envelope；`blocked_unknown` 不得伪造 tool success。V29 §5.6 L297–L300。

最小修正，写进当前设计：任一 sibling 为 unknown 时，run 进入 `blocked_unknown`；没有 unknown 但存在 failed/not_sent/cancelled 时，生成一条失败 tool envelope 回到 model，run 保持 `running`，除非同时命中 L308 的显式 terminal 路径。

**归属：** 映射句是设计正文。向量是 G0。

#### Q2d. debt 与 successor

“完全没有哪些 debt 只阻 successor、不阻终态”这一说法 **refuted**。锁协议与其余 kind 的闭集矩阵 **confirmed**。

已经写明的规则：

- cleanup pending/unknown 不阻止进入 terminal，但阻止 successor 和最终资源完成声明。V29 §9.4 L827。
- `accepted_unknown` 仍阻塞 dispose/successor，直到单独 resolved。V29 §5.8 L338。
- `terminal_blocked` 必须带未解决 debt ids，它本身是终态。V29 §9.4 L807。
- ready 时冻结 `debt_ids`；之后的 debt 不改写 `barrier_digest`，而是另起 readiness 校验。V29 §9.1 L747。
- terminal steer 在同一事务里复核 `SuccessorReadiness.ready` 与 teardown/debt evidence，然后才创建 successor。V29 §9.1 L737–L738。
- terminal publication 之后只追加 debt/compensation 证据，不撤销 terminal，也不改已创建的 successor。V29 §9.5 L856。

缺的是执行这些句子的锁。§5.7 L322 的 run lock 只覆盖 continuation 与 drain，没有覆盖 debt 插入、seal、pin 释放、readiness 翻转和 successor 插入。在 READ COMMITTED 下，steer 事务可以读到 `ready=true`，并发 debt 随后提交，successor 仍然创建。L747 的“另起校验”没有写明它会在同一把锁下把 `ready` 置回 false。

也缺闭集矩阵。§5.8 L334 的 kind 是 `delivery | dispatch | inverse | compensation | execution | cleanup | settlement`。其中只有 cleanup 与 `accepted_unknown` 写了“阻 successor / 是否阻终态”。

最小修正，写进当前设计：

- debt 插入、seal、pin 释放、readiness 的 `ready` 翻转、successor 创建使用同一 run 锁。新的阻塞性 debt 必须在这把锁下把 `ready` 置为 false，然后才可见。steer 的复查持同一把锁。
- 补一张 kind 矩阵。建议与现文已有例外对齐：`cleanup` 与已发布终态上的追加性 resolution 不阻终态、阻 successor；`accepted_unknown` 阻 successor 直到 resolved；`dispatch`/`inverse`/`compensation`/`execution`/`settlement` 的 open 或 reconciling 记录阻止 `ready=true`；`delivery` 的未交付不改写已发布 terminal，但阻止把该交付声称为完成。若产品要不同矩阵，仍须在设计里写死，不能留给 G0 各写一套。

**归属：** 锁协议与 kind 矩阵是设计正文。锁顺序向量与 stage receipt golden 是 G0；barrier digest 的字节形状已经在 V29 §9.1 L746–L748 写出，不必重开。

### Q3. event cursor 空页与分页

**confirmed.** 这是 P2，不是派发或终态那一级的竞争。它仍是公共 cursor 合同的缺口，不是纯向量工作。

已经写明、不应重开的部分：

- `global_seq` 由单行 allocator 在事务内 `FOR UPDATE` 递增并持锁到 COMMIT，分配顺序等于提交顺序，cursor 不会越过未提交低位。V29 §5.6 L282。
- 成功 poll/wait 的 `events` 按 `global_seq` 升序，最多 64 条；`cursor_expired` 时 `window_start` 是当前可读起点。V29 §9.1 L702、L728。
- `after_event_seq` 是权威事件偏移；通知不推进 cursor；窗口不跨 run；`redirected` / `cursor_stale` / `cursor_expired` 已分开。V29 §9.1 L714–L730。
- wait 是“检查→订阅→权威重读”。V29 §9.1 L672。这与 V24 Kernel “通知只唤醒”一致：V24 Kernel L36、L223。

没有写明的部分：

- 过滤后本 run 一条也没有时，下一 cursor 的 `after_event_seq` 是否前进，前进到哪一个已提交水位。
- 满 64 条时，下一偏移是最后一条已交付事件的 `global_seq`，还是另一次读到的全局水位。
- binding、可读起点、提交水位与事件页是否来自同一次权威快照。

两种实现都与现文兼容，但客户端持久化的 cursor 不同。只推进到本 run 最后一条已交付序号、空页不前进，不会跳过事件，但过滤空页加上未过滤的通知会让 wait 空转。把 cursor 推进到另一次读到的全局水位，则可以跳过两次读之间提交的本 run 事件。

不能靠借鉴补上这条。V29 §2 L74 把 V27 cursor 列为可借鉴；V27 L74–L91 有重定向、stale、expired 和“通知不是游标”，没有空页水位，也没有 64 条上限下的下一偏移。V24 Kernel L50 反而写明 `poll` 的 64 条是“最早 64 条”，“不伪装为 event cursor 分页”。V29 的 `after_event_seq` 加最多 64 条已经是分页，必须自己定义推进规则。V24 Cordis L810 只保证事件与领域写同事务、游标重放不重复可见事件，不解决过滤空页。

最小修正，写进当前设计的 §9.1：一次 poll/wait 的权威读同时取 binding、可读起点、已提交水位和事件页。本页交付了该 binding 的可见事件时，下一 `after_event_seq` 等于最后一条已交付事件的 `global_seq`，不得跳到水位。该快照的水位之内已经没有未交付的本 binding 可见事件时，包括过滤后的空页，可以把 `after_event_seq` 推进到该水位。不得推进越过仍未交付的可见事件。满 64 条不得因此改成推进到水位。

**归属：** 这一段是当前设计修正。跨 run 穿插、过滤空页、刚好 64 条，以及 wait 的检查—订阅—重读竞争，是 G0 向量。第一轮把向量放在 G0（`bb2d7a` L40）是对的；把推进规则本身也只留给 G0 则不够，因为两种不跳事件的实现仍会给客户端不同的 cursor。

### Q4. canonical JSON 与 session 身份拼接

**confirmed.** 两个子问题都成立，而且相互独立。

#### Q4a. 字符串转义

V29 的 `canonical_json` 要求 UTF-8、键按 UTF-8 字节排序、紧凑分隔符、只允许安全整数，拒绝浮点、指数、重复键、孤立代理项和“非 canonical 转义”，且不追加 LF。V29 §5.2 L225。这一句没有给出唯一的转义生产式。

因此下列字节都可以被两种实现各自称为 canonical，从而让 manifest、inverse descriptor、adapter envelope、session request 和 snapshot digest 分歧：

- `/` 与 `\/`；
- 可直接写出的 scalar 与 `\u0041` 这类非必要转义；
- `\n` 与 `\u000a`；
- `\u00e9` 与 `\u00E9`；
- 补充平面字符的原始 UTF-8 与 surrogate pair。

“拒绝孤立代理项”只排除了非法 surrogate，没有选择合法非 BMP 字符的写法。V25 Core L249–L251 的 canonical JSON 同样没有转义生产式，不能拿来补洞。V24 工具 ABI 里有更细的转义拼写，但 V29 §2 没有把那份文件列为本设计的编码权威，§5.2 也没有引用它。

最小修正，写进当前设计：字符串以 Unicode scalar 的 UTF-8 原样写出；只转义引号、反斜杠和 U+0000–U+001F；这三类分别用 `\"`、`\\` 与小写 `\u00xx`；禁止 `\/`，禁止对非控制字符使用 `\u`，禁止用 surrogate pair 代替原始 UTF-8；孤立代理项拒绝。若要换一套等价规则，也必须在 §5.2 写成闭集生产式，而不是只写“拒绝非 canonical”。

**归属：** 生产式是设计正文。跨语言 golden bytes 是 G0。wasm outcome 继续使用独立 CBOR profile（V29 §5.2 L225 末句），不把这套 JSON 规则套过去。

#### Q4b. `principal + ":" + client_session_key`

**confirmed.** 这是 session 身份碰撞，不只是不可逆的展示问题。

`session_id = UUIDv5(固定 namespace, principal + ":" + client_session_key)`，且不做 Unicode normalization。V29 §9.1 L680。principal 来自已验证身份，不能由 payload 自提权；SQL 从登录身份重推 principal。V29 §9.1 L666、§11.2 L938。`client_session_key` 是客户端输入。V29 §9.1 L681。

正文没有限制任一段的字符集。因此 `("a:b", "c")` 与 `("a", "b:c")` 产生同一名称字节，从而产生同一 `session_id`。第二次 `start` 会撞上已有 binding，返回 `session_exists` 或附着到另一个主体的会话。“不做 Unicode normalization”只排除了 NFC/NFD 这一类碰撞，不排除分隔符碰撞。

V27 L51 有 `client_session_key`，没有 UUIDv5 公式，也没有字符域。登录身份重推出来的 principal 常带冒号（例如 issuer 与 subject 的拼接），所以不能默认 principal 不含 `:`。

最小修正，写进当前设计：用无歧义的名称编码替换拼接。建议为长度前缀或两字段的 canonical JSON 元组，例如 `canonical_json([principal, client_session_key])`，并仍不做 Unicode normalization。只禁止其中一段含冒号也能消除碰撞，但它依赖身份源永久不含冒号，弱于无歧义编码。无论选哪一种，都要写明名称字节如何由两段唯一恢复，以便审计与冲突诊断。

**归属：** 编码选择是设计正文。碰撞向量与跨语言重算向量是 G0。

## Recommendations

W5 只吸收下表里“当前设计”列。G0 列在对应句子落下之前不冻结字段和通过条件。

| 问题 | 判词 | 当前设计 | G0 冻结项 |
|---|---|---|---|
| Q1 外部 inverse 分阶段 | confirmed | `closing` 期持久 seq 游标；外部项只提交计划；`closed` 只消费结局；贡献行锁与 teardown pin 寿命 | attempt 列、锁序、代次校验与崩溃窗口向量 |
| Q2a emit 与 seal | confirmed | “不等待”只指 emit effect；drain 仍等待 claimed child；seal 不提前释放仍在使用的 run pin | 仅当设计另选脱离 child 时，才冻结其表与向量 |
| Q2b serial/bail | 死锁说法 refuted；缺句子 confirmed | 懒派生下一 ordinal；短路结算且不再派生；L295 不用于 serial/bail | 短路向量 |
| Q2c tool batch | confirmed | unknown 进 `blocked_unknown`；其余失败回失败 envelope 且 run 保持 `running` | batch 出口向量 |
| Q2d debt 与 successor | “完全没规则” refuted；锁与其余 kind confirmed | 共享 run 锁；补齐 kind 矩阵 | 锁序向量；已有 digest 形状不重开 |
| Q3 cursor | confirmed（P2） | 同一快照下的空页与满页推进规则 | 穿插、空页、满 64、wait 竞争向量 |
| Q4a JSON 转义 | confirmed | §5.2 写出唯一转义生产式 | 跨语言 golden bytes |
| Q4b session 名称 | confirmed | 用无歧义元组编码替换冒号拼接 | 碰撞与重算向量 |

建议的落点保持局部：Q1 改 §5.3、§5.5 与 §10.2 的“同事务”适用范围；Q2 改 §5.6、§5.7、§5.8 与 §9.1；Q3 改 §9.1 的 cursor 段；Q4a 改 §5.2；Q4b 改 §9.1 L680。不要为这四条重写生命周期总表或六动词封套。

## 不应改动的已有合同

这些句子已经闭合了对应关心，W5 不应把它们当成未决项重写：

- host 原生 inverse 仍在权威事务内验证并与该步释放同事务提交。
- §7.3 的 `external_target_requires_commit` 继续约束普通外部 invoke，不被拿去充当 unload 规则。
- 未知 inverse/effect debt 阻塞 dispose；外部补偿不得伪装成数学逆。
- listener 集合在 dispatch commit 时冻结；parallel/join 以 terminal 计数相等为完成条件；`unknown` 计入终止数但不进入成功聚合。
- cleanup debt 不阻终态、阻 successor；`accepted_unknown` 阻 successor 直到单独解决；发布后的 terminal digest 不因后续 debt resolution 改写。
- `global_seq` 的提交顺序，以及通知只唤醒、不推进 cursor。
- 不做 Unicode normalization。换掉冒号拼接时保留这一句。
- wasm outcome 继续使用独立 deterministic CBOR，不套用 JSON canonical 规则。

## 证据边界

本记录只核对设计合同与被引用的历史设计原文。没有跑实现、测试向量或数据库。Claude 第二轮 lane 没有对这四条给出可核对的反证；若后续出现一份完整的 Claude 裁决，应就其新证据复查，而不是把“未裁决”读成 refuted。
