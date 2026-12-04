# Z5 新增未决问题清单 `transaction-boundary-v1-q-new`

日期：2026-12-03 · 2026-12-05 owner-delegated Oracle adjudication 已登记 · 对应合同：`v26/contracts/transaction-boundary-v1.md` + 精确 addendum `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` · 状态：8 项 `owner-decided`，等待完整合同合并/roadmap §9 级联；编号连续。这里只列**设计稿空白或设计稿之间无法凭原文唯一裁决**的问题；合同已经能凭证据作出的保守选择列入 N-Z5，不在这里重复伪装成问题。


## Owner 裁决台账（本文件是唯一 canonical 登记处）

使用纪律：

1. Z5 的 Q-new 只在本文件登记和推进；其他文档只能引用编号，不得复制一份会漂移的问题清单。
2. 状态迁移：`open → owner-decided → merged-in-design → contract-updated → retired`；若 owner 判定问题无效，用 `rejected` 并写明理由。
3. owner 每次裁决都必须填写「owner 裁决摘要 / 日期 / 落盘位置」；只有口头结论不算解决。
4. `contract-updated` 表示已按 roadmap §9 完成合同升版和受影响 plan 标注；`retired` 表示不再有任何下游跟踪义务。
5. 「不阻塞 Z1a/Z1b」只表示可以开工；不表示对应 A 线语义点可以绕过裁决。

### 2026-12-05 owner-delegated Oracle adjudication provenance

2026-12-05 owner 明确授权 Oracle 为完成 Z 线裁决疑义；因此下列裁决按 **owner-delegated Oracle technical adjudication** 登记，而不是 Oracle 自行越权。证据导出：`prompt-exports/oracle-chat-2026-12-05-021933-new-chat-59f5ad-6b2c.md`（Oracle group `C19FB880-9594-4123-A74A-056455E3ABAB`，已读至 `End of Oracle group: 2 lanes above.`）。任务交接上下文还记录：最初一条详细 lane 已失败；本导出中的 `claude-opus-5-5` compact lane（chat `new-chat-59F5AD`）虽标记 completed，但正文明确说缺少 Q-new-Z5-1..8 题目与上下文、无法独立补齐，因此也不是实质裁决。证据限制必须随裁决一起继承：只有 `gpt-6.2-sol` lane（chat `new-chat-oracle-2-388BA7`）给出逐项裁决与三条风险提醒。换言之，这是**单详细 lane 的 partial Oracle evidence**，不是双 lane 一致共识。下表只按该详细 lane 的保守文意登记；若后续发现它与上游合同/设计冲突，必须停下回 owner，不得用 lane 完整性包装冲突。

当前状态边界：8 项均已到 `owner-decided`，但**不是** `merged-in-design`、`contract-updated` 或 `retired`。落盘位置是精确 addendum `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md`；冻结的 `transaction-boundary-v1.md` v0-draft 未原地改写。完整 v1 合同合并、roadmap §9 升版登记和受影响 plan 标注仍属后续债务。

| 编号 | 状态 | 建议优先级 | 裁决前不解决时的边界 | owner 裁决摘要 | 裁决日期 | 落盘位置 |
|---|---|---|---|---|---|---|
| `Q-new-Z5-1` | owner-decided | P1 | 不阻塞 Z1a/Z1b；A4a 全量规则表前必须裁决 | 确定且未处理的 activation 失败先 failure-commit 诊断；锁内发现 target 漂移则 L-Divert 优先，否则 L-Raise；关闭时写终态；失败关闭后的后继新 episode 仅 owner 可授权 | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-1 |
| `Q-new-Z5-2` | owner-decided | P1 | 不阻塞 Z1a/Z1b；A2b/A4c 前必须裁决 | 禁止静默跳过；owner 授权沿原逆身份修复并保留 receipt；证明精确逆则 `consumed`，仅证明安全清偿或隔离则 `compensated_unknown`，证据不足继续阻塞 | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-2 |
| `Q-new-Z5-3` | owner-decided | P0 | 不阻塞 Z1a/Z1b；建议在进入 A2a/A4a 前优先确认 refinement | 有条件接受逐逆 `RetirementTx` 加最终 L-Unload；普通观察只见 `Unloading`，观测域隔离门槛下隐藏部分回放；每次消费和关闭均在锁内重查 guard；失败 episode 最终 outcome 随关闭提交 | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-3 |
| `Q-new-Z5-4` | owner-decided | P2 | 不阻塞 Z1a/Z1b；A5/入口开放面前裁决即可 | v1 组合写入口仅向受信 host/pump 开放；每个顶层事务至多一个逻辑根入口；产品明确要求普通 SQL caller 直接写入时重开 | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-4 |
| `Q-new-Z5-5` | owner-decided | P1 | 不阻塞 Z1a/Z1b；A4b/A4c process 接缝前必须裁决 | 在飞 iteration 先持久结算，未决则延后 L-Divert；独立 lifecycle 事务锁后按最新 target 和已提交落点裁决；target 翻回时复用落点 | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-5 |
| `Q-new-Z5-6` | owner-decided | P2 | 不阻塞 Z1a/Z1b；schema 先按保守保留设计，长期 retention/GC 仍待裁决 | 默认保留完整证据；窗口内或债务未决时禁止 GC；窗口外须在权威锁下先留可核验归档或墓碑；查无记录且缺乏完整负证据时保持 `unknown` | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-6 |
| `Q-new-Z5-7` | owner-decided | P1 | 不阻塞 Z1a/Z1b；A6 acquisition/seal 实施前必须裁决 | 仅 owner 可在权威锁下凭可靠负证据或无残余效果的隔离证据核销失联 intent，同时保留 receipt 并封堵迟到结算；仅超时继续 defer | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-7 |
| `Q-new-Z5-8` | owner-decided | P1 | 不阻塞 Z1a/Z1b；provider/process 外部逆实施前必须裁决 | 外部逆须复核 PG ownership，并取得对端条件执行的可验证证据；失败或 `unknown` 阻塞后续逆和关闭；owner 授权修复或有证据的隔离可解阻，降级随关闭落写 | 2026-12-05 | `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` §OD-Z5-8 |

下表保留 2026-12-03 的原始问题、当时倾向与证据张力，作为裁决对象与审计背景；其中「倾向答案（非裁决）」不再作为当前裁决引用。当前 operative 摘要以本文件上表和 `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` 的 OD-Z5 条款为准。

| 编号 | 精确问题 | 倾向答案（非裁决） | 理由与证据张力 |
|---|---|---|---|
| Q-new-Z5-1 | `L-Raise` 的完整状态机是什么：哪些普通失败必然触发它；它与同步边界发现的 `L-Divert` 谁优先；失败 outcome 在逆回放前、回放中、最终关闭后分别何时可见；失败后是否允许 owner 显式重置并再次 L-Begin？ | 倾向：`attempt_failed` 在 activation/Reloading 中先 failure-commit 诊断，再以独立短 lifecycle 事务进入 Unloading(error)；同优先满足 target 漂移时 L-Divert 优先于业务失败重试语义，失败 outcome 只在最终 L-Unload 关闭后对外视为已清偿；不自动在同一环境重试。 | arXiv v1 §4.3.4 只给出 raise 规则形；r2 §9.2–§9.4 提到 L-Raise/body-loss/失败分类，但没有完整优先级、终态和复位协议。Oracle lane 2 也指出 L-Raise 触发、失败 episode 终态及与 L-Divert 优先关系不完整。 |
| Q-new-Z5-2 | `inverse_failed` 的退出语义是什么：是否允许重试同一 inverse、人工确认 compensation、替换描述符、owner 批准跳过；解除 episode 账本后缀/L-Unload 阻塞需要哪些证据与审计字段？ | 倾向：禁止静默跳过；允许 owner 授权的显式 repair/reconcile 迁移，在同一 inverse identity 上追加证据，成功后把补偿结局分为 `consumed`（数学逆仍成立）或 `compensated_unknown`（recovery exactness 降级），两者都必须保留原失败 receipt。 | r2 §5.3 第4/5条只说 inverse_error 进入 `inverse_failed` 并阻塞 teardown 完成；r2 §13 只要求故障可观测/可对账。没有任何退出或修复协议。Oracle lane 1 明确认为该退出语义必须回设计层。 |
| Q-new-Z5-3 | 把论文 L-Unload 的 accumulator 物理拆成「每条逆一个 RetirementTx + 最终关闭 L-Unload」是否被正式接受为 refinement？若接受，分段期间哪些中间态可对观察者可见、guard/relied 必须每次重查哪些前提、失败 episode 的最终 outcome 何时落写？ | 倾向：接受该 refinement，因为整 episode 单事务无法提供任意两条逆之间的持久续跑点；中间态只对权威锁内恢复算法可见为 pending/consumed/inverse_failed，外部只可见 episode 仍 Unloading；每次消费与最终关闭前都重查 guard。 | Z5 W2 的 n+1 崩溃点、r2 §12 第5条状态机续跑与 r2 §13 红线共同强约束物理分段；但论文规则文本把 accumulator 应用表述为一次 L-Unload。合同按 N-Z5-05 作出 v1 保守实现裁决，仍需上游确认这不是改变数学语义。 |
| Q-new-Z5-4 | 产品是否要求普通任意 SQL caller 也能直接调用组合写入口，同时仍由扩展强制「一个根步/规则步一个顶层事务」？若要求，选择何种接口形态（顶层 CALL procedure、pump-only API、显式 session contract、还是拒绝该需求）？ | 倾向：v1 维持受信 host/pump 会话独占写入口；若未来开放，只能定义顶层调用协议或 procedure 驱动，不应承诺普通函数能替任意 caller 控制 BEGIN/COMMIT。 | PG 函数运行在调用者事务内，不能替 caller 提交；pgwasm §9 只允许机制层 execute_step，pgwasm §15.2 又要求 pg_cordis 纯 SQL。设计稿没有给出任意 SQL caller 的强制事务边界方案。 |
| Q-new-Z5-5 | 异步 in-flight iteration 的 landing L-Divert 在 process 路径中如何归属事务：landing settle 与 divert 控制转移是否同事务；若 settle 需要多轮 reconcile，divert 何时可写；目标再次翻转时是否按最后已提交 settle 重新评估？ | 倾向：process in-flight iteration 先按 acquisition/unknown 协议结算到持久边界，再用独立 lifecycle 事务写 L-Divert；不把外部执行、settle、divert 控制写入伪装成单 PG 事务。 | arXiv v1 §4.3.3 只抽象说 in-flight iteration lands；r2 §7 把 process 拆成 intent/dispatch/receipt/reconcile；r2 §9.2 只说从最后已提交 step 续跑或收回。两者的精确接缝没有写。 |
| Q-new-Z5-6 | step/retirement 结果证据、idempotency key/input_hash、receipt 的合法保留窗口与清理权限是什么？超过窗口后，调用方再遇 COMMIT unknown 时应永远保留债务、进入人工对账，还是允许按额外证据证明重放？ | 倾向：至少在策略定义的 reconciliation window 内禁止清理；清理只能在 authority 锁内记录 tombstone/archival proof 后进行；窗口外不得把「查不到」当未提交，默认保持 unknown 或人工/策略 reconciliation。 | TB4.5/TB4.6 的库内「无证据即未提交」推断依赖证据完整保留；r2 §7.5 只说要 inspect/对账，未规定证据 retention/GC。没有这个裁决，W2 的重试边界在长跑系统中有残留空洞。 |
| Q-new-Z5-7 | planned/claimed/dispatched/unknown 的 process intent 失联后，谁有权把它核销或显式隔离记账以允许 inverse intake seal？需要哪些取消/fencing/inspect 证据、超时与审计字段；核销后原外部结果又返回时如何防止二次生效？ | 倾向：只有受信 owner 在 authority 锁内、拿到 fencing token 失效或 inspect 证明不可能/不再生效的证据后才能写 `isolated_lost_intent`；该核销本身必须保留 receipt 并阻塞同 idempotency identity 的 late settle。若只能证明失联而不能证明未生效，则永久 defer/人工对账，不自动 seal。 | TB4.8 需要一条退出无限 defer 的合法路径；r2 §6.3 只提出失联依赖隔离出口，r2 §7.4–§7.6 只定义 unknown/inspect/对账原则，没有给 seal 前的核销权限、时限和 late-result 防护。 |
| Q-new-Z5-8 | provider/process/外部逆 compensation/unknown 台账的精确状态机是什么：PG 可判定的 ownership 校验在 intent 前做哪些，外部资源 ownership 如何用 inspect/evidence 判定；`compensation_failed`、unknown debt、修复/重派/隔离分别由谁写；它们阻塞 final L-Unload 到何种程度，Recovery exactness 降级如何对外呈现？ | 倾向：v1 保持最保守形状——外部逆只有成功证据才 consumed；明确失败写 compensation_failed 台账并保持 inverse pending/blocked；unknown 永不自动重派。final close 默认阻塞，除非 owner 显式隔离/降级迁移并保留审计；该迁移语义必须回设计层。 | r2 §5.3 第4条只说 provider/外部逆失败进入 compensation/unknown 台账，§7.6 只说外部补偿是 compensation/saga、不伪装数学逆；没有给台账状态机、外部 ownership 校验时点或 final close 解除规则。TB1.16/TB4.15 只能给 v1 保守事务形状，不能替上游发明恢复语义。 |

## 设计矛盾/停止条件记录

2026-12-05 owner-delegated Oracle adjudication 后，本台账没有发现需要立即停止 Z5 的硬设计矛盾；但以下两点仍是**继承到下游的张力/债务**，不是已消失的设计空白：

1. 论文 L-Unload 的规则粒度与逐逆物理提交点之间的 refinement 已获得**有条件** owner-delegated 裁决（OD-Z5-3）：观测域隔离是启用门槛。若普通 SQL 或其他 episode 能读到并依赖补偿前缀，实施者不得宣称精确 refinement，必须停下回设计/owner。
2. 失联 intent、landing L-Divert、外部逆 compensation/unknown 的恢复语义已由 OD-Z5-5/7/8 给出保守 overlay；它们尚未合并进完整 v1 合同正文与 walkthrough，也未完成 roadmap §9 受影响 plan 标注。下游只能引用「v0-draft + 2026-12-05 owner-decision addendum」的组合，不得把 v0 单独当作已含这些裁决。
