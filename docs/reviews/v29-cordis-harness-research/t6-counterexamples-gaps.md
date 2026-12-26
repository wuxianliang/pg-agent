# T6 — `invoke/query + closed types` 的反例与 Cordis 语义缺口

- 日期：2026-12-26；基线：HEAD `d8348ead009755a6846e793f8f506ab2717720f9`。
- Scope：共享计划 T6，任务定义见 `v29/.scratch/harness-research/plan.md:45-48`。
- 性质：只读反例研究，不是现网事故报告、架构裁决、实施计划、GO/NO-GO 或 gate PASS。
- Detailed evidence：`v29/.scratch/harness-research/t6/evidence.md`。
- 方法：以 T1–T4 review 为输入并回查内部源码；未运行数据库、网络、provider、build 或 gate，未修改生产文件。
- 标记：**事实**为源码/设计直接陈述；**推断**为对假设最小合同的失败链与补齐条件；**未验证**单列于 §7。

## 0. 结论摘要

**推断：语言中立的 `invoke/query + closed types` 可以是传输层，却不足以成为 Cordis participant 合同。** Closed types 能证明字段闭集、局部形状和部分值域；它不能单独证明：

1. principal 来自认证连接，而不是插件自报；
2. 调用沿原 episode/pin/contract/descriptor，而不是 latest provider；
3. 执行持有当前 attempt/fence/owner 和 committed V25 boundary；
4. timeout 是 unknown 还是确定 failure，以及是否允许新 physical attempt；
5. contribution inverse 已按 seq DESC 应用、结算或入债；
6. query snapshot 不是 claim，外部 IO 不在 PG 事务内；
7. generation、terminal barrier、debt 与 successor 的权威顺序；
8. effect/run/external execution/step receipt 是同一归因链，而非若干独立合法 ID。

这些能力可由 closed types **携带**，但必须再由 host、Cordis writer 与 V25 ledger **执行和持久化**。把所有必要字段塞进 DTO 而不改变权威路径，仍会失败；反过来，也不必预设所有语义必须塞进同一个 ABI。它们可以分属 participant port、execution adapter 与 outer runtime。

当前 G5 是 zero-import synchronous `step`，不是已开放但设计错误的 invoke/query host world；以下场景均是**省略必要语义时的反事实推演**，不是声称当前 G5 guest 已能执行这些动作。当前 zero-import/linker/fresh-instance 约束见 `docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:9-30`。

## 1. 反例的精确对象

本文所称“只做最小合同”是下列逻辑形状，不是建议的新 WIT：

```text
invoke(op, closed_request) -> closed_result | closed_error
query(op, closed_request)  -> closed_result | closed_error
```

即使 `op` 也是闭集、request/result 拒绝未知字段，仍要追问：

- 谁认证 principal、capability 与 resource scope？
- 哪个 fiber/episode/epoch/run/effect/attempt/fence 被调用？
- 哪个 pin/contract/descriptor/artifact/budget 被冻结？
- 结果是本地 return、外部已发送、V25 已 settle，还是 Cordis 已 projection？
- crash/timeout/stale claim/rollback 后，哪个 durable fact 决定 recovery？

若这些问题没有合同和权威实现上的答案，以下失败均可发生。若它们都被补齐，则结论不是“invoke/query 永远不够”，而是“**仅** invoke/query 名称与 closed types 不够”。

## 2. 九个具体失败场景（推断，逐条有内部事实证据）

### S1 — Pin 后 provider 换代，invoke 重新解析 latest

**场景。** Run R 创建时固定使用 provider contribution C、episode E1/epoch7、contract D1。之后 provider 正常前进到 E2/epoch8/D2。插件只调用 `invoke("tool", args)`，host 按 tool key 重新解析 latest，于是实际执行 E2/D2。

**失败。** 外部动作可能使用未冻结的 code/capability/budget；即使动作本身成功，结果也无法合法投影回 R 的原 pin。teardown 若也按 latest 解析，还可能收尾 E2 而遗留 E1。这里不是“UUID 类型不够严格”，而是**解析对象已经错了**。

**事实依据。** Pin 持久冻结 provider fiber/episode/epoch、contract digest 与 descriptor，设计明确禁止 teardown 重解析 latest（`v29/cordis/schema_v1.sql:461-497`；`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:262-269`）。run 创建实际复制这些冻结值（`v29/runtime/schema_v1.sql:321-333`），settlement 再按原 pin/descriptor digest 检查（`v29/cordis/schema_v2.sql:3039-3057`）。

**缺失语义。** pin-scoped invocation，以及 provider episode/epoch/contract/descriptor/artifact/budget 的 host 重验；不能只传一个可解析的 op/key。

### S2 — Activation 没有 inverse 账本，closing 不能安全完成

**场景。** 插件 activation 依次注册 service seq0、listener seq1、child seq2，但 invoke 只返回业务 bytes，不返回 contribution descriptor、inverse、contract/digest。随后 consumer 收到 off/dispose。

**失败。** 若极简 host 直接把 episode 标为 closed，service/listener/child 的外部或持久资源没有按 seq2→seq1→seq0 收尾，形成泄漏。若它复用当前 Cordis closing，却因缺少可验证 inverse 而把未知操作当成功，同样错误；保守结果只能是 unsupported、blocked_unknown 或 open debt，episode 不能合法宣布 cleanup 完成。若 contribution 仍有 live pin，强行 release 还会触碰 postcondition 错误。

**事实依据。** Contribution 的权威字段包括 `(fiber,episode,seq)`、inverse 与 contract/digest（`v29/cordis/schema_v1.sql:413-453`）。设计要求 closing 用持久游标按 seq DESC，外部 inverse 走 V25，并且每 seq 已应用、已结算或已入债后才可 close（`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:253-260,271-279`）。当前 planner 实际按 seq DESC 选择，unknown inverse 进入 blocked_unknown（`v29/cordis/schema_v2.sql:2311-2346`）；release 还检查 postcondition/live pin（同文 `:6197-6212`），unknown inverse 形成 open debt（同文 `:6277-6292`）。

**缺失语义。** contribution/inverse 声明、持久 teardown 游标、pin-aware release、inverse debt 与 close barrier；“函数返回成功”不能替代逆账本。

### S3 — Response 丢失被当成 failure，timeout 后自动 retry

**场景。** 外部 process 已启动并完成一次有副作用的操作，但 response 在回传途中丢失。极简 invoke 只能返回 `closed_error(timeout)`；adapter 将它映射为 Cordis failure，随后用相同 input 自动 retry。

**失败。** 第一，把“已发送但结果不明”伪写成确定 failure，run 可能沿失败分支继续而没有 unknown debt。第二，第二次 invoke 可重复真实外部副作用。第三，相同 idempotency key 或相同 request bytes 并不自动构成新 physical attempt 的授权；默认 reservation 还含 attempt，不能充当跨 attempt 去重键。

**事实依据。** V25 区分 `known_not_sent/responded_ok/responded_error/send_uncertain`（`v29/exec/native/v25-core/src/types.rs:514-541`）。projection 将 `send_uncertain` 映射成 Cordis unknown，`known_not_sent` 映射成 not_sent（`v29/runtime/settlement_projection.py:266-309`），unknown 在同事务创建 execution debt（`v29/cordis/schema_v2.sql:6253-6275`）。RetryPolicy 明确禁止 automatic retry（`v29/exec/native/v25-core/src/types.rs:164-207`）；新 attempt 要求前一 attempt 为 SETTLED known_not_sent、零 boundary、可信一致的 not-sent evidence，并保持 identity/artifact/policy/wire-key bytes（`v29/exec/schema_v3_retry_base.sql:653-750`）。

**缺失语义。** 四态 external outcome、Cordis 五类 terminal 的映射、unknown/debt、recovery-first 和显式 new-attempt authorization。`result<T,E>` 中一个未分层 error 不足以承载这些事实。

### S4 — 旧 worker 只凭 effect_id 结算新 attempt

**场景。** Worker W1 取得 effect E 的 attempt1/fence1/ownerA 后停顿。Recovery 后来让 W2 取得 attempt2/fence2/ownerB。W1 醒来，只调用 `invoke("complete", {effect_id:E, outcome:old_success})`，没有原 claim token。

**失败。** 若 host 按 effect_id 当前行写入，W1 的旧结果会误归属 attempt2；若随后再覆盖终态，还破坏 receipt 不可变性。若复用当前 writer，W1 应得到 `stale_claim`，但这也意味着一个不带 token/等价绑定上下文的极简 completion 合同无法表达合法 settlement。

**事实依据。** Cordis claim 原子推进 attempt/fence、以 session_user 为 owner 并返回 `{attempt,fence,owner}`（`v29/cordis/schema_v2.sql:394-408`）；settlement 对三者做精确比较，不符即 `stale_claim`（同文 `:409-417`）。effect identity/input 与 terminal receipt 的 status/outcome/attempt/fence/owner 等字段均受不可变保护（同文 `:1178-1197`）。

**缺失语义。** server-minted claim token 或不可伪造、绑定当前执行上下文的 capability handle；stale 必须是零写结果，不能由语言 handler 自行递增 attempt/fence。

### S5 — Closed principal 字段被 host 当作认证身份

**场景。** 低权限插件构造类型完全合法的 request：`principal="operator"`、`request_key="k"`、合法 method/payload。极简 host 看到 schema 校验通过，就以该 principal 调用高权限端口。

**失败。** host 成为 confused deputy：插件可冒用 operator/runtime 身份，操作其他 principal 的 command/receipt namespace，甚至利用同 request_key 的 replay/conflict 污染归属。反之，如果 host 正确忽略该字段，则它仍只是不可信输入，closed type 从未提供认证。

**事实依据。** 现有 G3 translator 明确从连接取得 session_user，绝不信任 envelope principal，并不匹配时仅记录 declared_principal、随后重写权威 principal（`v29/exec/seam.py:381-386,416-427`）。Cordis 同样从 session_user 派生 principal，并以 role_allowed 检查 class/kind/action（`v29/cordis/schema_v2.sql:278-294`）；runtime 的 claim/settle 权限与 admin/operator command 权限并不等价（同文 `:160-183`）。

**缺失语义。** host-derived authenticated subject、端口级 role/capability/scope 检查、principal-scoped canonical replay。可序列化 string/token 不是能力凭据。

### S6 — 两个 worker 把同一 query row 当作执行 permit

**场景。** W1、W2 并发调用 `query("ready_effects")`，两者都读到 effect E=ready。极简合同没有原子 claim step，两个 worker 都认为自己获得工作并各自 invoke 外部 tool。

**失败。** 两次外部动作都可能发生；后续一个 success 覆盖另一个，或一个收到 stale/unique error 时，副作用已无法撤回。closed query result 准确描述了各自 snapshot，却仍不是执行授权。

**事实依据。** lifecycle scanner 明确只是 discovery projection，cursor 不是 completion 或 authorization，writer 必须在 Cordis lock 下重验（`v29/cordis/lifecycle_scanner.py:1-8`）。真正的 claim 在 writer 内检查 barrier/dependency 后原子更新 attempt/fence/owner（`v29/cordis/schema_v2.sql:394-408`）。

**缺失语义。** observe/query 与 claim 的角色分离、写时重验、单次 permit 和 stale zero-write。任何 ready/claimed/status 字段都不能由 query 结果自证授权。

### S7 — Guest 等待外部 IO，随后父事务 rollback

**场景。** 未来 host import 允许 guest 在 `step` 内同步 invoke process。process 已产生外部副作用，guest 随后返回 Err，或外层 SQL 因后续错误 rollback。

**失败。** 外部副作用不可被 PostgreSQL rollback 撤销，但父 step 的 Cordis intent/receipt 可以消失。系统失去“为什么发生这次外部动作”的 durable 归因；重启后若只看父记录，就可能重发。即使 DB 与 process 各自正确，组合结果仍错误。

**事实依据。** 设计要求 external target 返回 `external_target_requires_commit`，当前 step 先结束并提交，再 post-commit V25 dispatch、以新 step/attempt 继续（`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:472-479`）。外部 child 的 obligation/boundary/evidence/settlement 是独立 durable facts，父事务回滚不能撤销它，归因不得依赖父事务内 receipt（同文 `:474-477`）。正式顺序还要求 create-before-claim、committed boundary、IDLE/revalidate、唯一 action、本地 evidence，再开短事务 record/settle（同文 `:507-524`）；native owner 实际执行 IDLE gate 与单次 action（`v29/exec/native/src/lib.rs:997-1002,1052-1061`）。

**缺失语义。** intent 与 action 分离、独立提交的 ExternalObligation、post-commit dispatch、V25 evidence/outcome/settle、crash recovery。同步语言 facade 不能隐藏这个事务边界。

### S8 — 三个独立合法 ID 被误认为同一执行链

**场景。** 调用方在同一 session_user 名下已有 effect E1、run R2、external execution X3，三者彼此无关。它把三者同时放入 closed G5 envelope，并在 opaque input 中复制“E1/R2/X3”文本。三个独立 association EXISTS 均成功。极简桥随后信任 input 中的三元组，把 guest output 归到 R2/E1/X3。

**失败。** 关联被交叉拼接；更关键的是 ID 没进入 Prepared 或 step receipt，outer adapter 不能从该 receipt 恢复并证明这条归因链。若据此直接 settle，可能污染错误 run/effect；正确做法只能 fail closed，说明当前 G5 evidence 不是 Cordis settlement receipt。

**事实依据。** optional association keys 与 Prepared 字段不同，Prepared 不含 effect/run/external IDs（`v29/wasm/pgagent_wasm/src/trust_chain.rs:38-54,67-87`）。三个检查分别验证 session_user 所有权，并不在源码中互相验证 E↔R↔X 关系（同文 `:297-323`）。guest 只收到 prepared.input（`v29/wasm/pgagent_wasm/src/executor.rs:151-205`）；step receipt 没有 effect/run/external/principal/attempt/fence 列（`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:157-205`）。

**缺失语义。** host-verified 的联合身份绑定与 receipt correlation，而不是把 ID 复制进不可信 bytes；Cordis effect、V25 execution、G5 step 三种 identity 也必须保持分域。

### S9 — 无 generation 的迟到 command，或 terminal 直接创建 successor

**场景。** 插件缓存 run R/generation4，用户 cancel 已被接受并推进到 generation5。插件随后只发送 `invoke("steer", {run_id:R, instruction:...})`。另一个路径中，run 一出现 terminal，插件就直接 invoke 创建 successor，而 live run pin 或 unknown debt 尚未清。

**失败。** 迟到指令可能作用于新 generation/current run，推翻用户较新的控制意图。提前 successor 则产生与旧 run teardown 并行的新 run，遗漏 debt/pin barrier。closed request 形状合法，却缺乏拒绝 stale 的坐标。

**事实依据。** cancel/steer 都要求 expected_run_id/expected_generation，不匹配返回 stale_generation（`v29/runtime/schema_v1.sql:635-681,742-799`）。cancel 接受时推进 driving_generation，claimed child 不会被同事务撤回（同文 `:695-716`）。teardown 要求 live run pins 为零，ready_for_successor 重验 blocking debts（同文 `:1165-1179`）；只有 ready/digest 匹配时才创建 new run，并在同一权威事务写 receipt、推进 binding_generation、切换 current_run（同文 `:800-838`）。

**缺失语义。** 分域 expected generation/CAS、driving 与 binding generation 的区别、terminal barrier/debt/pin 重验，以及只能由 Cordis 执行的 successor/binding switch。

## 3. `invoke/query + closed types` 语义缺口矩阵

| 维度 | Closed types 实际能提供 | Cordis/V25 还要求 | 反例/事实 |
|---|---|---|---|
| **认证与幂等** | request_key、principal、payload 字段及闭集 | principal 必须来自认证连接；exact canonical bytes 同键 replay、异 payload conflict；端口 role/capability 重验 | S5；`v29/exec/seam.py:381-427`、`v29/cordis/schema_v2.sql:265-294` |
| **持久归因** | UUID/string 字段 | fiber/episode/epoch/run/effect/request_actor 与 execution/attempt/fence/owner 分域绑定；step/V25/Cordis receipts 不互相冒充 | S4/S8；`v29/cordis/schema_v1.sql:508-556` |
| **Pin 与 capability** | op/key、descriptor 类型 | 沿 pin 冻结 provider episode/epoch/contract/descriptor/path/budget；host 签发不可伪造 handle，SQL 函数名不是 capability | S1；`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:456-470`、`v29/cordis/schema_v1.sql:461-497` |
| **Claim 与 stale** | effect_id、outcome 字段 | 原子 claim、精确 attempt/fence/owner、lease/recovery、stale 零写、terminal immutable | S4/S6；`v29/cordis/schema_v2.sql:394-417,1178-1197` |
| **Outcome** | `Ok/Err` 或 closed enum 标签 | known_not_sent/responded_ok/responded_error/send_uncertain 与 not_sent/succeeded/failed/unknown 的显式映射；exact response/digest；terminal 不可改写 | S3；`v29/exec/native/v25-core/src/types.rs:514-541`、`v29/runtime/settlement_projection.py:221-309` |
| **Debt 与 retry** | error code、retryable bool | unknown 必须形成 debt；accepted_unknown 不改 outcome；automatic retry 禁止，新 attempt 需要 durable policy/evidence/wire-key 准入 | S3；`v29/exec/schema_v3_retry_base.sql:653-750`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:337-352` |
| **Recovery** | 相同 request 可再次发送 | 新 send 前先读 committed V25 facts；缺 settle/exact ToolResultRecord 时停止；post-action error 不自动 replay | S3/S7；`v29/runtime/worker.py:157-250`、`v29/exec/native/src/lib.rs:1179-1180` |
| **Inverse 与 episode close** | cleanup 函数名、成功 bool | contribution inverse/digest、seq DESC 持久游标、外部 inverse V25、pin release、每 seq 完成或入债后才 close | S2；`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:253-279`、`v29/cordis/schema_v2.sql:2311-2346` |
| **Generation 与 successor** | generation integer | driving/binding/obligation/owner generation 分域；expected CAS；terminal digest、live pin、debt、六阶段 barrier 与同锁 successor | S9；`v29/runtime/schema_v1.sql:742-838,1150-1238` |
| **Query 读语义** | 参数/result schema | 预注册只读 handle、SQL digest/search_path/RLS/caps/snapshot/query log；query/cursor 只供观察，不是 permit | S6；`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:463-470`、`v29/cordis/lifecycle_scanner.py:1-8` |
| **外部 IO 与事务** | 同步 invoke 签名 | external intent 先提交父 step；独立 obligation；post-commit boundary/action/evidence/settle；父 rollback 不撤销外部动作 | S7；`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:472-524` |
| **Event 与 successor 顺序** | list/array、ordinal 字段 | global_seq 由权威 allocator 分配，entity_seq 另存；projection 不拥有序号；frozen listener ordinal 不由完成顺序替代 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:283-304`、`v29/cordis/schema_v2.sql:6328-6344` |
| **G5 step evidence** | input/output commitment、budget/outcome | 联合 association 认证、guest-visible verified context、Cordis/V25 correlation；fresh step ID 不是 request replay，rollback receipt 不是外部 durable evidence | S7/S8；`v29/wasm/pgagent_wasm/src/trust_chain.rs:67-87,297-323`、`v29/tests/test_wasm_executor.py:33-58,83-100`（测试源） |

**核心区分：** 上表右栏多数不是“类型表达能力”问题，而是**权威、时序、原子性、持久性和恢复**问题。类型可以描述一个 claim token，却不能自己完成 `FOR UPDATE`、检查 fence 并拒绝 stale；类型可以描述 unknown，却不能自己插入 debt 并阻止 successor；类型可以描述 post-commit intent，却不能自己保证 host 不在事务里外呼。

## 4. Invoke 与 query 分别需要怎样解释

### 4.1 Invoke 不能只有一个“调用成功”含义

**推断：至少需要区分两类目标，而不是用一个同步 error 通道抹平：**

1. **纯库内 wasm-body provider：** 在设计允许的 reentry/depth/budget/lock 规则内，可以同步调用；局部 typed error 与整树 rollback 有特定语义（`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:472-479`）。
2. **process/external provider：** invoke 的当前步结果应是 external intent，不是已经执行成功；父 step 先提交，V25 才 claim/boundary/action/evidence/settle，后续新 step/attempt 消费 durable facts（同文 `:474-476,507-524`）。

因此下列事件不能共用一个 `Ok(bytes)`：

```text
guest returned bytes
≠ external intent committed
≠ dispatch boundary committed
≠ external action attempted
≠ external response observed
≠ V25 outcome settled
≠ Cordis effect projected / successors emitted
```

T2 已还原这两段权威链（`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:17-62`）。极简合同若省略阶段，就会在 crash window 把“未发生”与“发生但不可见”混为一谈。

### 4.2 Query 应是受限观察面，不是 SQL/授权后门

**推断：一个合格 query handle 至少要冻结：** 预注册 SQL/digest、参数与结果 schema、search_path、RLS/identity、snapshot 规则、time/row/byte cap 和 query log；设计还明确禁止任意 SQL、多语句、写 CTE、volatile/危险函数与未声明身份切换（`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:463-470`）。

这带来两条边界：

- `query(sql_text)` 即使参数类型封闭，也不等于只读；写 CTE/危险函数必须由注册与执行权限排除。
- `query("ready_effects")` 即使结果完全准确，也不是 claim；写时仍必须在 Cordis authority transaction 中重验（S6）。

当前公共 QueryPort 仅有两种固定投影，可作为“窄读面”事实参考，但不能据此声称 T1 所需的全部 observer/scanner 读面已有统一 API（`v29/cordis/sql_query_port.py:35-53,579-602`；`docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:59-63,86-92`）。

## 5. 最小语义闭环条件（推断，不是新 API 批准）

一个候选多语言 harness 只有在下列问题都有可执行、可恢复的实现时，才可被称为 Cordis participant；它们不必全在一个函数里：

| # | 必须闭合的问题 | 最低可观察结果 |
|---|---|---|
| 1 | 谁认证调用者？ | principal 来自连接/host，不由 guest 自报；command replay/conflict 按 principal+exact bytes |
| 2 | 调用哪个冻结依赖？ | effect/input 绑定 pin、provider episode/epoch、contract/descriptor、artifact/budget；latest 不可替换 |
| 3 | 谁拥有本次执行？ | 原子 claim 返回精确 attempt/fence/owner；stale 零写；query row 不能执行 |
| 4 | 外部动作在哪发生？ | 父事务提交后，经独立 obligation + V25 boundary 执行；DB 事务内无外部 IO |
| 5 | 返回的是哪一层事实？ | local return/intent/boundary/response/V25 settle/Cordis projection 可区分，exact body/digest 可恢复 |
| 6 | timeout/crash 怎么办？ | send_uncertain→unknown+debt；recovery-first；无自动重发，新 attempt 有独立授权 |
| 7 | activation 如何逆向收尾？ | contribution/inverse/seq 持久化，seq DESC teardown，live pin/debt 未清不能 close/dispose |
| 8 | 新旧 run 如何防串写？ | expected generation/CAS 分域；terminal barrier 后由 Cordis 创建 successor、切换 binding |
| 9 | 读与事件如何解释？ | query 是受限 snapshot；cursor 非授权；global/entity event seq 与 listener ordinal 不混用 |
| 10 | receipt 如何归因？ | G5 step、V25 execution、Cordis effect 的 ID 不互换；关联由 host 联合验证并能在 durable receipt 链恢复 |
| 11 | 谁有最终写权？ | handler 只提交意图/事实；Cordis writer、ExternalObligationService、V25 LedgerPort 各守权威，不能另造 DML/result writer |

这些条件对应 T1 的 H-01–H-14，而不是另起一套语义清单（`docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:38-55`）。T2 的 NativeOwnerExecute 与 SettlementProjectionWriter 是可复用执行/投影 seam，但通用多语言生产桥仍未被证明（`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:126-159`）。

## 6. 对 G5/G6/G7 与迁移面的限制

- **当前 G5 可复用的是 pure step admission/execution/budget/firewall/evidence，不是 Cordis settlement。** fresh Store/Instance、identical-input reexecution、无 host import、association context 不传播，都意味着 outer participant protocol 仍不可省略（`docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:20-30,64-83`）。
- **G6 的语言产出/golden vectors 不能覆盖上述运行语义。** 能生成 admitted core component 不等于能做 pin-aware invoke、V25 recovery 或 inverse teardown。
- **G7 的 D 面 host import/capability/query/reentry 也不能自动视为 A/B/C 已完成。** 共享计划正是把 dispatch/settlement、inverse、lifecycle 与 capability 分成 A/B/C/D，并指出 A/B/C 可能另需 contract gate（`v29/.scratch/harness-research/plan.md:10-16`）。
- **本文不分配写路径或 migration。** T4 已区分 max=16、next-free=17、unknown-probe=17，并把新 gate/profile/SQL/manifest 留作未裁决事项；任何 future implementation 都必须重新读取当时 catalog 和适用写边界（`docs/reviews/v29-cordis-harness-research/t4-write-migration-surface.md:11-23,38-82,136-151`）。主设计也禁止后续阶段自行扩张 Create/Modify 路径（`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`）。

## 7. 未验证与不得声称

1. **未执行反例。** S1–S9 是 source-grounded counterfactuals，不是新发现的已复现生产漏洞，也不是 gate failure。
2. **未冻结合同。** 本文没有决定 ABI、WIT、 envelope 版本、函数数量、同步/async facade 或 host library 形态。
3. **未证明通用桥接。** 当前 G4 fake loop、真实 process projection lane 与 G5 step executor 不能被拼接描述为已完成的多语言生产 harness。
4. **未证明 host reentry/async 安全。** 当前 G5 zero-import 是阻断事实；未来 host world 需要自己的 reentry/transaction/error-firewall 证据。
5. **未分配 migration/path，未作 GO/NO-GO。** T4 的条件式写面与版本竞争仍然有效。
6. **没有新机器 PASS。** 所有测试文件引用均为静态测试源证据；本次未运行任何测试。

## 8. Done-when 对照

- [x] 解释只做语言中立 `invoke/query + closed types` 会缺失哪些 Cordis 语义：§0、§3–§5。
- [x] 至少 5 个具体失败场景：§2 给出 S1–S9 共 9 个，均含触发、后果与内部行号。
- [x] 覆盖反演：S2；episode/pin：S1；unknown/retry：S3；authority：S4–S6，另补外部事务、G5 归因、generation/successor。
- [x] invoke/query 专门分析：§4；closed types 与 host 执行的边界：§1、§3。
- [x] 事实、推断、未验证分离：全文标记与 §7；详细原始事实见 scratch evidence。
