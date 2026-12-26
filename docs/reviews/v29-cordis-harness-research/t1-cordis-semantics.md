# T1 — Cordis 语义面：多语言 harness 的最小参与者合同

- 日期：2026-12-26；基线：`d8348ead0097`
- 性质：只读研究，不是 GO/NO-GO、G0 freeze 或新 API 批准。
- 证据分离：**事实**分为设计（D）、当前代码（C）、测试源（T，未执行）；**推断**（I）是 harness 最低要求；**待验证**（U）不作事实宣称。
- 详细证据：`v29/.scratch/harness-research/t1/evidence.md`。

## 1. 结论摘要

**I：** harness 作为 Cordis participant 的最小语义面不是单纯 `invoke/query + closed types`。它至少要保留：

1. principal/request 幂等与 exact canonical bytes；
2. fiber/episode/run/effect/attempt 的持久归因；
3. contribution/inverse 与 frozen pin/contract/digest/budget；
4. claim→execute→settle/reconcile、terminal outcome 与 unknown debt；
5. append-only event 顺序、lifecycle scanner 的非权威读；
6. generation/CAS、terminal barrier 与 successor/binding 切换；
7. Cordis 单写者，以及外部 IO post-commit/V25 边界。

这是由下列事实推导出的最低语义集合，不预设这些语义应放进一个 ABI、一个服务或一个语言库。

## 2. 必须统一定义的对象

| 对象 | 定义与不可省略的不变量 | 事实证据 |
|---|---|---|
| **Fiber** | 插件实例的终身逻辑身份；install/owner/scope 固定，dispose 不可逆。`want_on/control_seq/current_episode_id` 是控制坐标，不是 episode 本身。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:143-146`；C: `v29/cordis/schema_v1.sql:304-334`、`v29/cordis/schema_v2.sql:1111-1127` |
| **Episode** | 一次 activation 的持久状态；每 fiber 至多一个 open episode，`epoch` 单调，状态为 reloading/active/closing/closed。`inverse_failed` 属于 debt metadata，不是 episode state。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:231-249`；C: `v29/cordis/schema_v1.sql:337-365` |
| **Contribution** | 归属 fiber+episode+seq 的 service/listener/cell/reservation/child 注册，含 descriptor、inverse、contract/digest；active→withdrawn→released。当前 append path 仅接受 service/listener/child，不能从表 CHECK 推断全部类型均可注册。 | C: `v29/cordis/schema_v1.sql:413-453`、`v29/cordis/schema_v2.sql:3344-3386` |
| **Pin** | activation 或 run consumer 对 provider contribution 的冻结引用；冻结 provider fiber/episode/epoch、contract_digest、descriptor。teardown 沿 pin，而非 latest；live pin 阻止 contribution release。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:262-269`；C: `v29/cordis/schema_v1.sql:461-497`、`v29/cordis/schema_v2.sql:1583-1594` |
| **Effect** | 组合面可 claim/settle/reconcile 的执行义务；identity/input 固定，claim 有 attempt/fence/owner/lease，terminal receipt 不可重开。它不同于 V25 external_execution_id 和 wasm step_execution_id。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:148-153`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:161-168`；C: `v29/cordis/schema_v1.sql:508-556`、`v29/cordis/schema_v2.sql:1179-1197` |
| **Event** | Cordis append-only 组合事实；global_seq 是全序，entity_seq 是实体内顺序，projection 不拥有序号。事件顺序不是 listener 结果聚合的 ordinal 顺序。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:283-286`；C: `v29/cordis/schema_v2.sql:6329-6343`；T: `v29/tests/test_cordis_events.py:1085-1106` |
| **Request** | principal-scoped 幂等命令入口和唯一 command receipt；同 key+exact canonical payload replay，异 payload conflict，principal 来自认证身份。 | C: `v29/cordis/schema_v1.sql:593-625`、`v29/cordis/schema_v2.sql:284-302` |
| **Inverse** | 由 contribution.inverse 按 fiber/episode/seq 派生的逆账本，不是第二张权威表。设计要求版本化 descriptor、原 effect/observation-domain 约束；closing 按 seq DESC，host 与外部 inverse 路径不同，compensation 不是数学逆。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:249-259`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:271-281`；C: `v29/cordis/schema_v2.sql:6197-6212` |
| **Debt** | 未决 delivery/dispatch/inverse/compensation/execution/cleanup/settlement 责任；open/reconciling/resolved/accepted_unknown。unknown/accepted_unknown 不得改写 outcome；resolution history 另存且 append-only。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:337-351`；C: `v29/cordis/schema_v1.sql:694-756` |
| **Successor** | 至少有两类：① parent+ordinal+kind 派生的下一 **effect successor**；② 旧 run terminal barrier 后创建并切换 binding 的 **terminal run successor**。SuccessorReadiness 是 durable witness，不是 successor 本体。 | C: `v29/cordis/schema_v2.sql:2494-2499`、`v29/cordis/schema_v2.sql:6345-6381`；D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:326-334`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:755-774`；C: `v29/cordis/schema_v1.sql:655-692` |
| **Generation** | 不是单一计数器。run `driving_generation` 随被接受的 run 级 cancel/steer/respond 推进；`binding_generation` 仅在 terminal successor 切换时推进；obligation generation 是 CAS version；owner generation 用于恢复；fiber control_seq、episode epoch、effect attempt/fence、registration_generation/epoch_no 也不能互换。 | D: `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:698-704`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:737-750`；C: `v29/runtime/schema_v1.sql:785-865`、`v29/exec/schema_v1.sql:259-293` |

## 3. Harness 最小语义清单（推断，逐条有事实基础）

| ID | 候选 harness 必须保留的行为 | 类型与依据 |
|---|---|---|
| **H-01 认证身份与幂等** | 从 authenticated subject 获得 principal；所有写命令使用 closed canonical envelope 与稳定 request_key；同键只 exact replay，异 payload conflict；不得由 payload 自提权或伪造 receipt。 | **I，基于 C**：`v29/cordis/sql_command_port.py:337-366`、`v29/cordis/schema_v2.sql:284-302` |
| **H-02 持久归因** | 每个工作项保留 fiber_id、episode_id/epoch、run_id、effect_id、request_actor；执行时再绑定 attempt/fence/owner。外部执行另保存 external_execution_id/obligation，不合并三种 execution identity。 | **I，基于 D/C**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:161-168`、`v29/exec/schema_v1.sql:259-293` |
| **H-03 只读发现与写时重验** | scanner/cursor/projection 只用于发现；不得把扫描行当成 lease、完成或授权。实际 advance 必须在 Cordis lock/authority transaction 内重读并匹配当前事实。 | **I，基于 C**：`v29/cordis/lifecycle_scanner.py:1-9`、`v29/cordis/lifecycle_driver.py:812-850` |
| **H-04 冻结依赖与 capability** | 只沿 pin-scoped contract/descriptor/epoch 调用；不得重新解析 latest provider。handle 必须限 principal/run/effect/attempt/fiber/episode/op/scope/expiry/budget；query 不得变成任意 SQL。 | **I，基于 D/C**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:262-269`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:456-471`、`v29/cordis/schema_v2.sql:1583-1594` |
| **H-05 Contribution 与 inverse 声明** | 注册候选必须携带可 canonical/digest 校验的 descriptor、contract 和 inverse；接受当前 kind/op 闭集，而非自定义任意 inverse。权威 seq/digest/state 由 Cordis 验证并写入。 | **I，基于 C**：`v29/cordis/schema_v2.sql:3344-3386`、`v29/cordis/schema_v2.sql:4976-4987` |
| **H-06 Claim 与一次性 attempt** | 只能执行已 claim 的 input，持久化并回传精确 attempt/fence/owner；stale claim 零写。不得自行增加 attempt、复制 permit 或将 retry 当成新执行授权。 | **I，基于 C**：`v29/cordis/schema_v2.sql:394-417` |
| **H-07 Terminal/unknown** | 保持 succeeded/failed/not_sent/unknown/cancelled 的区别；terminal receipt 不可改写。unknown 必须 surfaced 并进入 debt/reconcile，不得伪造 success/not_sent，也不得自动重发。 | **I，基于 D/C**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:148-153`、`v29/cordis/schema_v2.sql:6257-6275` |
| **H-08 Event/cursor** | 读事件时分别保存 global_seq、entity_seq、run/binding cursor；global event order 不替代 frozen listener ordinal。不得自行分配 global_seq 或把通知/cursor 当 durable progress。 | **I，基于 D/C/T**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:283-303`、`v29/cordis/lifecycle_driver.py:856-876`、`v29/tests/test_cordis_events.py:1085-1106` |
| **H-09 Pin-aware teardown/inverse** | closing 必须按 seq DESC、每 contribution 恰好一次；live pin 未释放不得 release provider。外部 inverse 不得持有 DB transaction 等 IO；每 seq 未应用/结算/入债前不得 close。 | **I，基于 D/T**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:249-259`、`v29/tests/test_cordis_inverse.py:130-236` |
| **H-10 Debt 而非结局重写** | harness 可提交 unknown/failure/evidence，但不能自行 resolve debt 或 accepted_unknown。accepted_unknown 是 operator 风险接受，仍不是成功，且按设计仍阻塞 dispose/successor。 | **I，基于 D/C**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:337-351`、`v29/cordis/schema_v2.sql:6519-6557` |
| **H-11 分域 generation/CAS** | 写请求只携带 expected_run_id/expected_generation、expected_control_seq 或 expected_version；接受 stale 后重读，不自行递增。严格区分 driving/binding/obligation/owner generation 与 attempt/fence/epoch。 | **I，基于 D/C**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:698-704`、`v29/runtime/schema_v1.sql:785-799`、`v29/tests/test_g3_obligation.py:137-151`（T） |
| **H-12 Terminal barrier/successor** | terminal 不等于 ready；必须等六阶段 witness 和债务条件。successor 由 Cordis 创建并切换 binding，不能重开旧 run、重放原 attempt 或直接写 readiness/binding。 | **I，基于 D/C**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:755-774`、`v29/runtime/schema_v1.sql:801-839` |
| **H-13 外部 IO 位置** | DB transaction 内不做外部 IO；外部 target 结束当前 step，create-before-claim obligation，boundary 后才 execute，post-commit 新 step/attempt 继续。父回滚不撤销已发生外部动作。 | **I，基于 D**：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:472-480`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:507-524` |
| **H-14 权威写者分离** | harness 的“写”仅限端口提交 command/claim/outcome/evidence/CAS expectation；不得 DML Cordis 表、自写 event/request/debt/receipt，或代替 ExternalObligationService/V25 owner 写其权威状态。 | **I，基于 C/D**：`v29/cordis/schema_v1.sql:25-31`、`v29/cordis/schema_v2.sql:216-222`、`v29/exec/schema_v1.sql:290-293` |

## 4. 逐对象读/写/权威写矩阵

### 4.1 读面的限定

- **事实：** 物理 SELECT grant 与公共查询合同不同。`v29_runtime/v29_readonly` 有 Cordis 表 SELECT，但 L3 设计只允许公共端口；当前 closed QueryPort 只有 `command_receipt/current_run`。`v29/cordis/schema_v1.sql:792-795`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:128-136`、`v29/cordis/sql_query_port.py:579-601`
- **矩阵中的“可读”** 指候选 harness 为完成语义必须能经授权 observer/scanner/projection/执行输入读取；不表示当前已经存在统一公共读 API。统一读面仍是 U-2。
- **矩阵中的“可写”** 全部指经端口的候选输入，不是直接表写。核心表权威 DML 只能由 Cordis executor 的 SECURITY DEFINER 路径完成。G2 `advance` 的最终 EXECUTE grant 与 SqlCommandPort writer group 只含 loader/runtime；`role_allowed` 中 operator 的 command 分支本身不构成 `advance` 执行授权。`v29/cordis/schema_v2.sql:216-222`、`v29/cordis/schema_v2.sql:6916-6917`、`v29/cordis/sql_port_boundary.py:88-90`

| 对象 | Harness 可读 | Harness 可写（仅经授权端口） | 只能 Cordis / 指定权威写 |
|---|---|---|---|
| **Fiber** | identity、want_on、control_seq、current_episode、retire/dispose/failure；lifecycle scanner 已投影其中一部分。`v29/cordis/lifecycle_scanner.py:150-177` | `command_reconcile(on/advance/off/retry/ensure, expected_control_seq)`；不能 update fiber。`v29/cordis/sql_command_port.py:78-96`、`v29/cordis/schema_v2.sql:173-178` | install 时身份创建、current_episode、control_seq 应用、retire/failure/dispose tombstone。`v29/cordis/schema_v2.sql:1111-1127`、`v29/cordis/schema_v2.sql:6098-6110`、`v29/cordis/schema_v2.sql:6182-6192` |
| **Episode** | episode_id/fiber/epoch/state/outcome/iterator/committed_view（授权 observer）；open 状态由权威行判定。`v29/cordis/schema_v1.sql:337-365` | 经 command/合法 activation outcome 提供 progress/close intent；不直接写 state/epoch。 | open/epoch、committed_view、iterator 应用、closing/closed/outcome 及 current_episode 清除。`v29/cordis/schema_v2.sql:1128-1146`、`v29/cordis/schema_v2.sql:6105-6110`、`v29/cordis/schema_v2.sql:6178-6192`、`v29/cordis/schema_v2.sql:6230-6240` |
| **Contribution** | descriptor、inverse、contract/digest、seq/state；当前无通用 QueryPort 点查询。`v29/cordis/schema_v1.sql:413-453` | 在合法 activation outcome 中提交候选 descriptor/inverse/contract；当前只接受约定 kind/op。`v29/cordis/schema_v2.sql:3344-3386` | contribution insert、seq/digest 校验、withdraw/release、inverse postcondition 和 tombstone。`v29/cordis/schema_v2.sql:6164-6177`、`v29/cordis/schema_v2.sql:6193-6212` |
| **Pin** | pin-scoped provider contribution/episode/epoch/contract_digest/frozen_descriptor；执行必须消费这份冻结视图。`v29/cordis/schema_v1.sql:461-497` | 可提交导致 bind/release 的 run/activation/teardown intent；不能直接 INSERT pin 或写 released_at。 | pin 创建、provider freeze 校验、run/activation bind、release 及 live-pin barrier。`v29/runtime/schema_v1.sql:321-333`、`v29/cordis/schema_v2.sql:6213-6227` |
| **Effect** | ready work/input/digest 与 claim 返回的 attempt/fence/owner；settled outcome/receipt。`v29/cordis/schema_v2.sql:394-417` | runtime 可经 advance 对获准 kind 执行 claim/success/failure/unknown；dispatch、非 host listener、inverse/compensation/barrier 不得一概走此入口。`v29/cordis/schema_v2.sql:173-178`、`v29/cordis/schema_v2.sql:340-348` | effect identity/input/parent/ordinal、successor insert、status/outcome/digest/settled_at；设计要求 terminal 不可重开，当前 trigger 对 succeeded/failed/unknown/cancelled receipt 强制不可变。`v29/cordis/schema_v2.sql:1179-1197`、`v29/cordis/schema_v2.sql:6312-6327` |
| **Event** | 按 global_seq/entity_seq 读权威事件或有界 projection 页；不能将 outbox 当权威序号源。`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:283-286` | 无直接写；合法 outcome 可使 Cordis 派生事件，但 harness 不指定 global_seq。 | event id、global/entity seq、effect linkage、payload/digest append；UPDATE/DELETE/TRUNCATE 禁止。`v29/cordis/schema_v2.sql:6329-6343`、`v29/cordis/schema_v2.sql:6478-6480` |
| **Request** | `command_receipt(kind,effect_id,request_state)` 与 exact replay response。`v29/cordis/sql_query_port.py:44-49`、`v29/cordis/sql_query_port.py:579-594` | 提交 request_key/canonical payload；不能自写 receipt、response、pending/resolved 或 reconcile metadata。 | principal 派生、request row/digest/response/state、replay/conflict 判定；request UPDATE/DELETE 被拒绝。`v29/cordis/schema_v2.sql:284-302`、`v29/cordis/schema_v2.sql:1209-1213`、`v29/cordis/schema_v2.sql:6481` |
| **Inverse** | contribution 中的 inverse descriptor/digest、inverse debt 与 closing progress；不是独立表。`v29/cordis/schema_v1.sql:421-445` | 注册时提交受限 inverse descriptor；外部 inverse 只提交 attempt/evidence/reconcile 输入，不直接 apply/release/resolve。`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:271-281` | 逆序计划/持久游标、所有权与 observation-domain 校验（设计要求）、release、unknown debt 和 close gate。`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:249-259`、`v29/cordis/schema_v2.sql:6197-6212` |
| **Debt** | debt id/kind/state/attribution/evidence/reason/resolution；scanner 只发现 dispatch/execution/inverse 工作。`v29/cordis/lifecycle_scanner.py:99-126` | 通过 unknown/failure/evidence/reconcile 提供事实；不能 UPDATE debt，普通 runtime 不能 debt_resolve。`v29/tests/test_g2_lifecycle_recovery.py:1552-1562`（T） | Cordis 创建/更新 debt 与 append resolution；operator 只能经 SECURITY DEFINER `debt_resolve` 提交 resolved/accepted_unknown。`v29/cordis/schema_v2.sql:6257-6293`、`v29/cordis/schema_v2.sql:6519-6557` |
| **Successor / Readiness** | effect receipt 中 emitted/ready effects；current_run/binding_generation；readiness stage/digests/ready/debt_ids（授权 observer）。`v29/cordis/sql_query_port.py:49-51`、`v29/cordis/schema_v1.sql:655-692` | active/terminal steer 可携带 expected ids、successor_input/budget；effect outcome 可携带 successor intent。不能直接创建 successor、写 ready 或切换 binding。`v29/runtime/schema_v1.sql:742-764` | Cordis 派生 effect successor；提交六阶段 witness；重验 barrier 后创建 new run、写 request、递增 binding_generation 并切换 current run。`v29/cordis/schema_v2.sql:6345-6381`、`v29/runtime/schema_v1.sql:801-839` |
| **Generation / CAS** | snapshot 的 driving_generation、current_run 的 binding_generation、obligation get 的 generation，以及各自 attempt/fence/epoch。`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:698-704`、`v29/tests/test_g3_obligation.py:146-151`（T） | 只提供 expected_generation/control_seq/version；stale 后重读，不能自行赋值或递增。`v29/runtime/schema_v1.sql:785-799` | Cordis 推进 driving/binding generation；ExternalObligationService 推进 obligation generation；V25 owner 管理 owner generation。`v29/runtime/schema_v1.sql:827-865`、`v29/exec/schema_v1.sql:290-293`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:565-571` |

## 5. 事实差异与不能越过的推断边界

1. **事实：inverse 设计范围大于当前 descriptor 形状。** 主设计要求版本化、原 effect 身份与 observation-domain 约束；当前 G2 append 只验证单键 `{op}`。所以 H-05/H-09 是最低语义需求，不是宣称当前 descriptor 已完备。`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:271-281` vs `v29/cordis/schema_v2.sql:3358-3384`
2. **事实：contribution 表类型与 append 能力不同。** cell/reservation 在表 CHECK 中，但当前 append 只接受 service/listener/child。`v29/cordis/schema_v1.sql:413-445`、`v29/cordis/schema_v2.sql:3344-3354`
3. **事实：effect 表 kind 全集不等于 runtime 通用执行权限。** inverse/compensation/barrier/dispatch 需要各自受控路径，不能从同一 schema 推断同一 harness entrypoint。`v29/cordis/schema_v1.sql:508-556`、`v29/cordis/schema_v2.sql:173-178`
4. **事实：successor 与 generation 都是多义词。** 任何 harness field 若只叫 `successor` 或 `generation` 而无 object/domain 前缀，都会丢失必要区分。此句为基于上述 schema/design 的**推断**。

## 6. 待验证（不作已缺失/已批准变更结论）

- **U-1 身份与组合根：** 新 harness 使用哪个 principal/group、是否复用 runtime writer、如何配置独立 readonly observer，尚未定义。
- **U-2 统一读面：** 当前 QueryPort 只有 command_receipt/current_run；其余对象需要哪些 closed query、scanner 或 run projection，尚未形成跨语言公共合同。
- **U-3 Inverse/compensation parity：** 主设计完整外部 inverse 与当前 G2/G3 路径的逐字段/逐状态对应，本次未闭合；应另行验证，不由 generic advance 推断。
- **U-4 Successor debt 重验：** 设计要求 successor 创建时同锁重验全部阻塞条件；terminal steer 片段显式检查 run/generation/ready/terminal digest，但本研究未证明所有 migration 与 debt writer 的组合已等价覆盖设计全集。`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:326-334`、`v29/runtime/schema_v1.sql:785-839`
- **U-5 机器证据：** 本次遵循只读约束，没有运行 G2/G3 tests；所有 T 引用只是测试源证据，不是新 PASS。

## 7. Done-when 对照

- [x] 最小语义清单：§3 H-01–H-14。
- [x] 定义 fiber/episode/contribution/pin/effect/event/request/inverse/debt/successor/generation：§2。
- [x] 逐项区分 harness 可读、可写、只能 Cordis/指定权威写：§4，含外部 obligation/owner 的例外写者。
- [x] 精确文件行号、事实/推断/待验证分离：全文与 scratch evidence。
