# V29 W5 最终裁决

日期：2026-12-11
范围：把两条已完成的 Oracle lane 落到 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`。不改代码，不提交。

## Context / Scope

输入：

- 简报：`prompt-exports/v29-final-adjudication-input-2026-12-11.md`
- Claude lane（完成）：`prompt-exports/oracle-review-2026-12-11-222946-new-chat-538450-8c2d.md`。同文件里的 GPT lane 失败，不作证据。
- GPT lane（重试完成）：`prompt-exports/oracle-review-2026-12-11-223405-new-chat-fa2c4a-0db6.md`

两条 lane 等权。双方接受同一正文则写入。GPT 为 `accept_narrowed` 而 Claude 接受更宽简报时，只在收窄句是严格收窄或更精确、且不与 Claude 冲突时采用 GPT 句。没有需要因此整条不动的实质冲突。

W1 四条不重开：共同 CAS、批准两段检查点、`compensation_not_sent` 拆名、文首不可签认 G0。生命周期状态图、v1 process 帧字段闭集、session cursor 结构都没有整表重写。

## Findings

| id | Claude | GPT | 采用 | 设计落点 |
|---|---|---|---|---|
| E1 | accept | accept | accepted | §9.1 回执规则与 `request` 缺省；§9.5 `request_resolve` |
| E2 | accept | accept_narrowed | narrowed | §8.7 撤销与 boundary 同行串行化；§9.5 `approval_revoke` |
| E3 | accept | accept_narrowed | narrowed | §8.7 admission 回执；§9.5 批准失效与 `policy_mismatch`；§17.2 第 9 条 |
| E4 | accept | accept_narrowed | narrowed | §4.3、§8.4、§8.6 reservation 不是跨 attempt 去重键；§17.2 第 10 条 |
| E5 | accept | accept_narrowed | narrowed | §9.4 `blocked_unknown` 退出格与 `found` 段 |
| E6 | accept | accept | accepted | §9.5 总括句改为三条前置；`obligation_reconcile` / `run_reconcile` / `run_compensate` 行 |
| E7 | accept | accept_narrowed | narrowed | §9.4 取消规则；§9.5 `run_cancel` |
| C1 | accept | accept | accepted | §5.3、§5.5、§10.2 |
| C2a | accept | accept_narrowed | narrowed | §5.6 emit 行；§5.7 drain/seal |
| C2b | accept | accept | accepted | §5.6 |
| C2c | accept | accept | accepted | §5.7 tool batch |
| C2d | accept | accept_narrowed | narrowed | §5.7 debt/successor 矩阵；§5.8 指针；§9.1 successor 锁内重验 |
| C3 | accept | accept_narrowed | narrowed | §9.1 cursor 推进 |
| C4a | accept | accept | accepted | §5.2 字符串生产式 |
| C4b | accept | accept_narrowed | narrowed | §9.1 只替换 UUIDv5 名称字节 |
| P1 | accept | accept_narrowed | narrowed | §8.5、§8.7 表前指针、§10.3、§12 同一句 |
| P2a | accept | accept | accepted | §5.2 wasm 域前缀 |
| P2b | accept_narrowed | accept | accepted（共同句） | §5.2、§6.1：profile 字节由 G0 冻结；未冻结前不得从 JSON 推断 CBOR |
| P2c | accept | accept | accepted | §7.3；§13 G7 行 |
| P2d | unresolved | unresolved | unresolved | 无正文改动。G6、jco 候选、失败重裁保持开放 |
| P3 | accept | accept | accepted | §0 一句限定、§8.1、§9.3 九方法表、§11.1、§11.3、§13 G8 行 |
| X1 | accept，`design_text=none` | accept，`design_text=none` | accepted | 不新增正文映射表。§17.2 第 11 条把全表留在 G0 |

没有 `rejected` 项。

### 收窄句怎么用

- E2：不得在提交结果可确认前返回确定结果；提交不可见则按 §9.1 返回 `unknown`。`already_crossed` 不新造债、不改写已结算结局；已有 unknown debt 仍按原规则对账。到期仍走 W1 两段检查点。
- E3：失败回执只在仍有 admission 预算时与 attempt 同事务写入。重放按 §9.1 的 principal、同键、同 payload，不以裸 `(obligation, request_key)` 跨 principal 合并。异 payload 仍为 conflict。G0 唯一性按这个作用域更正（§17.2 第 9 条）。
- E4：去重依赖型策略必须指出现有 wire 字段，且该键字节跨 attempt 相同；满足条件也不新增重发许可。负向量只覆盖这条路径（§17.2 第 10 条）。帧字段不动。
- E5/E7：`found` 不再无条件进入 `running` 或 `terminal_cancelled`。取消 intent 已提交后不得回 `running`；阻塞取消终态的 debt 保留 `blocked_unknown`，直到既有债务终局规则。`UNKNOWN_DEBT` 只追加 annotation，经 `debt_resolve` 才可进入 `terminal_blocked`。段末保留双方都没有否掉的“不新造第二套字段”。compensating 的取消原句不动。
- C2a：删掉未选中的脱离 child 分支。seal 只等仍持有父 run pin 的工作，不取消 C1 的 `isolate_dependency` 入债路径。
- C2d：已完成的 resolution 记录本身不再阻塞 successor。`delivery` 未交付不阻终态、`ready` 或 successor。创建 successor 必须在同一 run 锁内重验。
- C3：只有同一快照确认的空页（含过滤空页）可以进到水位。交付了事件的页，包括满 64 条，下一偏移停在最后一条 `global_seq`。
- C4b：`session_id` 仍是既有 namespace 下的 UUIDv5；`canonical_json([principal, client_session_key])` 只作为名称字节。
- P1：同世代重读保留。`unknown` 只用于尚无不可变结局、且恢复后账本不能权威判明结局的 dispatch。已有不可变结局则保留，缺字节只追加 debt 或 quarantine。
- P2b：两条 lane 都要求写入“profile 字节由 G0 冻结；未冻结前不得从 JSON 推断 CBOR”。Claude 额外的“outcome bytes 不构成可实施合同”不升入正文；简报把这句放在 G0，GPT 的正文也停在共同句。

### 必须单独记下的三句

- E6 `mark_settled`：两条 lane 都是 accept exclusion。不定 `mark_settled` 能否承载 `known_not_sent`，不加禁止句。只按 outcome 排除对 `known_not_sent` / `resolved_not_sent` 的补偿。
- C2a 脱离 child：两条 lane 都是 not selected。正文写“本版不支持”，不写生成事务里的独立身份、pin 和 debt principal。
- P2d：两条 lane 都是 keep G6 open。不作设计级否定，不去掉 wasm 层，不把首发最小集改成只有 C/C++。

### 编码对齐

E3 只要求参数非法、`policy_mismatch`、状态不允许这三类零写拒绝为 `disposition=invalid`，不插入、不扣预算。它点名的 `error.code` 只有已扣预算的失败回执上的 `approval_invalid`，没有把三类零写拒绝并成 `invalid_state`。E6 的 `invalid_state` 只覆盖 `known_not_sent` / `resolved_not_sent`。设计保留已有的最具体 code：参数非法为 `invalid_args`，`policy_mismatch` 仍为 `policy_mismatch`，状态不允许为 `invalid_state`。`policy_mismatch` 的 disposition 从原来的 `conflict` 改为 `invalid`，因为 E3 写明这一类的 disposition 是 `invalid`；code 本身不改。§9.1 的同键异 payload conflict 不动。

### 复核

- `awaiting_reconciliation` 退出格原文写“对账终态后按 cancel intent 进入 `terminal_cancelled`/`terminal_blocked`”。这与已采用的 E7 冲突：阻塞性 debt 应留在 `blocked_unknown`，已是 `UNKNOWN_DEBT` 的 attempt 上的 `found` 不能自己发布 `terminal_blocked`。本状态是正在结算 `send_uncertain`，不是 `blocked_unknown` 里对已有 `UNKNOWN_DEBT` 做 `found`。退出格改为：无阻塞性 debt 且有 cancel intent → `terminal_cancelled`；新结算出 `UNKNOWN_DEBT` 或仍有阻塞性 debt → `blocked_unknown`，不在该行发布 `terminal_blocked`。已在 `blocked_unknown` 的 `found` 规则仍只在那一格和下方两段。
- `request_resolve` 的 `resolution_ref` 是终局证据引用，E1 只要求把 operator 自己的 `request_key` 与 `target_principal` / `target_request_key` / `target_verb` 分开，没有删该字段。已把 `resolution_ref` 放回请求列。

### G0 余项

GPT 把 E3、E4 的 `g0_remainder_ok` 标为 no；Claude 接受简报原样。正文已采用更窄的身份与 wire 条件，§17.2 第 9–10 条按这两句改了冻结提示，没有把列、锁序或 golden bytes 写成架构表。其余条目两条 lane 都是 `g0_remainder_ok=yes`。X1 的全表只出现在 §17.2 第 11 条。

## 原结论的归宿

两条 lane 的协调者摘要一致：

- 驳回“unknown 时无条件已有 pending”：E1。
- 驳回“`approval_revoke` 与到期同级”及其独立竞态：E2。到期仍由 W1 处理。
- 驳回“删掉 `settled`”：E6。`settled → compensating` 保留。
- 驳回“v1 已允许对端去重”：E4。
- 驳回“WASM 整体不可行”：P2。
- 驳回“废除同世代 absence 规则”：P1。同世代规则仍有效。
- 驳回“因 JS/TS 未验证而取消 wasm 层”：P2d。
- 同时驳回 serial/bail 计数死锁，以及 debt/successor “完全没规则”。

## 仍未验证

- P2d：jco / JS/TS。G6 保持开放，失败后重裁。
- W9 committed-branch（COMMIT-in-flight）。仍是证据项，不写成定理。§8.5、§10.3、§12 与 §17.2 第 8 条都写明了这一点。

## 没有改的已闭合合同

同键同 payload replay、异 payload conflict、未知禁止换 key。`send_uncertain` 不自动重发。帧仍含 attempt。boundary 仍同事务消费 approval。`settled → compensating` 与 `unknown_safe=true` 保留。compensating 上的 cancel 不中止补偿。`external_target_requires_commit` 仍只约束普通 invoke。parallel/join 仍用计数相等。cleanup 不阻终态。已发布 digest 不改写。通知不推进 cursor。不做 normalization。不补 namespace/cgroup/seccomp。不纳入 r2 `acquire`/`inspect`。
