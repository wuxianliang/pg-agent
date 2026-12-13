# V27 Supabase Design Elevation Plan — Independent Design Review

日期：2026-12-14  
评审对象：`docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`  
性质：独立设计批评；只读源码，不修改计划、不实现代码、不提交、不连接数据库、不调用 provider。

## 1. 执行摘要与 verdict

**Verdict: ACCEPT_WITH_FIXES。**

计划方向基本正确：它没有把 Supabase FDW 同步执行模型搬进 V27，而是选择吸收合同版本化、typed context、显式生命周期、fresh instance/teardown 与负例测试纪律；V24 唯一权威、owner/IO/owner 分离、unknown 零重发、公共 API/cursor 冻结等不变量也基本识别正确。

但**当前计划不可按原文实施**。主要阻塞不是细节，而是：

1. `ProviderGatewayLifecycle` 与 `AttemptLifecycleTracker` 形成两套可写状态机，且 send 在 IO thread 执行，guard 可能在错误线程修改 owner 状态；
2. `close/cleanup/successor` 没有完整资源生命周期，现有 `_owners/_trackers` 也不会 evict；
3. principal/budget/catalog 的真实来源与冷恢复语义没有闭合，按原文会在所有现有 dispatch path fail closed，或被迫重置/扩大 budget；
4. 内部 contract rejection code 没有映射到公共 closed error set，可能破坏 N0 API；
5. slice 依赖与写域互相矛盾，S-03 依赖 S-04 才存在的 budget admission，S-01 又不包含 negotiation 所在文件；
6. 回归清单漏掉直接覆盖 V27/V24 冷恢复与 terminal successor 的 `v24/kernel/test_m3_v27_contract.py`。

因此应接受设计方向，但必须先完成下列 blocking fixes，再授权实施。

## 2. 逐项批评表

| ID | 严重度 | 计划位置 | 问题 | 建议 |
|---|---|---|---|---|
| R-01 | **P0 blocking** | §3.6 `ProviderGatewayLifecycle`；§3.7；§8.1.6 | guard 定义 `UNADMITTED/CONTRACT_ADMITTED/OWNER_ACTIVE/DISPATCHING/SETTLING/UNCERTAIN/CLEANED/CLOSED`，与 `AttemptLifecycleTracker` 的 `prepared/dispatching/responded/send_uncertain/settle_pending/settled/debt/blocked_unknown` 大幅重叠。计划称其“不是第二状态机”，但文本没有证明状态所有权与 transition owner。 | 删除独立 mutable lifecycle enum，或把 guard 降为纯 admission predicate；run/attempt 状态只由 `AttemptLifecycleTracker` 持有，terminal 状态只由 `TerminalCommitBarrier` 持有。若必须保留 guard 状态，明确唯一写者、锁、线程与 transition 表，并证明不与 tracker 分叉。 |
| R-02 | **P0 blocking** | §3.6；§3.7；§4.6；V27S-03 | 当前 `RuntimeWorker.prepare_dispatch` 在 owner thread 返回 `PreparedGatewayDispatch`，`gateway.send` 在 IO thread 调用。若 guard 在 send 内把 owner 状态改为 `DISPATCHING/SETTLING/UNCERTAIN`，就把 owner 状态写到了 IO thread，破坏单线程 owner 边界，并可与 cleanup/close/status 并发。 | 明确拆分：owner thread 完成 contract/catalog/budget/context admission 与 tracker transition；IO thread 只做不可变 context 校验和 operation 调用，不修改 guard/owner/tracker；owner thread 的 `finish_dispatch` 完成 settle/debt transition。 |
| R-03 | **P0 blocking** | §3.6 guard 6–7；§3.7；V27S-03/04 | 计划引入 `close`，但没有定义谁调用 close、何时调用、重复 close、close 失败、cleanup pending/unknown 后 close、worker/UI shutdown 时 close。当前 `RuntimeWorker.close()` 只调用 `driver.close()`，UI close 也不调用 gateway close；`_owners/_trackers/_reconcile_debt` 从不 evict。 | 增加完整 owner 生命周期：terminal barrier cleanup → close → fence successor → evict transient owner/tracker/handles；worker/UI close 必须幂等关闭所有 active owner；close 不清债；定义 close 异常为 residual debt 或显式 local cleanup failure。补重复 close、close-after-cleanup-unknown、send-raises、shutdown-with-inflight 测试。 |
| R-04 | **P0 blocking** | §3.3；§3.7；§4.9；§9.2/9.5 | `ProviderBudgetPolicy(principal_ref,binding,catalog)` 被要求必须在 `driver.step` 前求解，但当前 typed ports 不暴露 authoritative remaining budget。`StartRequest.budget` 只用于 V24 command，binding/catalog 不保留；冷恢复后若重新执行 policy，可能得到新的完整 budget，形成 reset/widening。 | 明确 N5 的 ProviderBudget 只能是 advisory invocation view：不得替代 V24 budget，也不得在冷恢复时重置全额。若 missing budget 要 block claim，必须定义可信 composition 来源与恢复语义；否则改为 shape validation 后放行 V24 authoritative step，provider-level cap 仅 advisory。 |
| R-05 | **P0 blocking** | §3.4 `principal_ref`；§3.7；§8.1.2；§9.5 | principal 在 `SessionControlAPI.start/steer/...` 与 UI `self.principal` 存在，但 `RuntimeWorker.prepare_dispatch/pump/recover_session` 当前都不接收 principal。计划只写“context-aware worker call”，没有精确内部 API；按原文无法无猜测构造 context。 | 在 SessionControlAPI/UI/recovery 边界创建不可变 `DispatchAdmission`，显式携带 principal_ref、catalog digest、budget policy result 与 contract profile，再传给 worker；不要让 worker 反查 principal，也不要从 binding 猜。补 core/UI/recovery 三路 principal mismatch 负例。 |
| R-06 | **P0 blocking** | §3.2 rejection codes；§4.1；§6.2 PC-N01–N30 | 计划新增 `contract_missing/context_missing/...` 等内部 rejection code，但公共 `v27.session.models.ERROR_CODES` 是 closed set，`Error.__post_init__` 会拒绝未知 code。没有定义内部错误到公共 `config_unknown/provider_unavailable/unknown/invalid_args` 的映射。 | 冻结 internal→public error mapping；内部 contract error 不得直接进入 `ResponseEnvelope`。增加测试证明所有 N5 rejection 都映射为既有 public code，`api_cursor_golden.json` SHA 不变。 |
| R-07 | **P0 blocking** | V27S-01、V27S-03、V27S-04 | slice 依赖错误：S-01 outcome 包含 negotiation，但写域没有 `v27/providers/gateway.py`；S-03 要求 missing/invalid budget 在 `driver.step` 前 fail closed，但 budget admission 到 S-04 才实现。 | 要么把 negotiation 移到 S-03 并把 gateway.py 加入 S-03；要么把 gateway.py 加入 S-01。将 budget policy/admission 移到 runtime integration 之前，或合并 S-03/S-04。 |
| R-08 | **P1 blocking** | §6.1 | 回归清单没有 `v24/kernel/test_m3_v27_contract.py`。该测试直接覆盖 V27 六动词、冷恢复、terminal barrier、successor 与 V24 SQL 权威，是本次改动最直接的跨版本 gate。 | 加入 M3 V27 contract gate，并保留现有 V24 UI gates。若不允许运行该 gate，N5 不能声称 public/cold-recovery 兼容。 |
| R-09 | **P1** | §1.1；§3.6；§6.2 | 计划多次称 status/reconcile，但当前 `_reconcile_uncertain` 只调用 `gateway.status`，随后调用 `driver.reconcile_original`，从不调用 `gateway.reconcile`。新 contract 又声明 gateway.reconcile，形成未接线 API。 | 明确 N5 使用哪条 reconcile 路径。若 gateway.reconcile 仅是 adapter 能力，应定义何时调用、evidence 来源、与 driver.reconcile_original 的先后关系；否则从 N5 lifecycle 移除。 |
| R-10 | **P1** | §3.3 `status_query_budget`；§6.2 PC-N23 | status query budget 没有接入 `_reconcile_uncertain` 的 `reconcile_limit/backoff`，也没有负例证明查询次数有界。 | 将 status/reconcile 查询计数接入 ProviderBudget 或明确使用 RuntimeWorker.reconcile_limit；增加查询预算耗尽后 blocked_unknown、零重发测试。 |
| R-11 | **P1** | §3.5 `CapabilityHandle/SecretHandle` | N5 不实现 broker、HTTP、JWT、host import，也没有任何生产消费者 reveal/使用 secret handle；完整 handle 类型主要用于负例，容易形成“已有安全机制”的错觉。HTTP/JWT capability kind 也超出 N5 范围。 | 收窄 N5 capability kind 到实际 model/tool/process/wasm；SecretHandle 降为 reserved opaque reference 或推迟到真实 broker milestone。完成定义不得声称 secret broker 已实现。 |
| R-12 | **P1** | §3.2；§4.2；PC-N01/N06/N30 | `runtime_profile` 没有定义来源或 closed values；“production composition”如何判定未说明。`LegacyProviderContractShim` 从布尔 `capabilities()` 推导 v0 contract，但布尔值无法安全推导 lifecycle、secret_policy、budget_enforcement。 | runtime_profile 必须由 composition root 显式注入，默认 deny；legacy shim 必须接收显式 legacy profile，不得从 capabilities 猜安全字段。 |
| R-13 | **P1** | §3.5；§8.1.3；§10 | catalog direct-secret denylist 不能证明“无 secret 直通”；计划自己也承认不是万能检测，但完成定义仍写“无 secret 直通”。 | 将完成定义改为“无新增已知 direct-secret 路径；V24 legacy key ownership 未迁移，残留风险明示”。根本保证靠 contract + broker 边界 + review，不靠 key-name denylist。 |
| R-14 | **P1** | V27S-05；V27S-06 | 新文件 `providers/gateway.py`、`runtime/provider_context.py` 需要静态边界扫描，但 S-05 只在“需要时”修改 `test_runtime_recovery.py`；S-06 允许修改历史 conformance matrix/deviation ledger，未要求保留 N0–N4 原始段落/hash。 | 静态扫描文件清单必须确定性包含所有新增源码；历史 review 文档只能 append N5 section，保留原 N0–N4 内容与 hash，不得重写历史证据。 |
| R-15 | **P1** | §6.2 PC-N01–PC-N30 | 负例矩阵缺若干关键风险：contract negotiation 失败时不得 `driver.step/claim`；send 抛异常；重复 start 同 owner key；重复 close；cleanup→close 顺序；close 失败；budget 冷恢复 reset；principal 三路一致性；status 查询预算；interrupt/subscribe context；contract mutation；successor 后 owner/tracker eviction。 | 扩充矩阵，至少增加 PC-N31–PC-N42，并把 M3 冷恢复/successor 纳入验收。 |
| R-16 | **P2** | §0.2；§1.1 | 行号小误差：`v27/README.md` 当前 315 行，不是 `:1-272`；`_reconcile_uncertain` 不是完整 gateway reconcile。 | 修正行号与措辞，避免实施者按错误边界定位。 |
| R-17 | **P2** | V27S-07 | independent review 没有指定只读 review 工件路径，也没有明确 review 是否可写文档。 | 指定 review 输出路径与写域；review 只读代码，不改实现。 |

## 3. 必须修改项

在授权实施前，计划至少需要完成以下修订：

1. **删除或重构 lifecycle guard 的独立 mutable 状态机**，证明 owner/IO/owner 边界不被破坏。
2. **补全 close/cleanup/successor/shutdown 资源生命周期**，包括 `_owners/_trackers/_reconcile_debt` evict、重复 close、close 不清债、send 异常收尾。
3. **明确 principal/budget/catalog 的真实来源**，特别是冷恢复不得重置或扩大 budget；若无法获得，则 ProviderBudget 只能 advisory，不能作为新的 V24 claim gate。
4. **冻结 internal contract error → public closed error 映射**，保证 N0 API/cursor golden 不变。
5. **修正 slice 依赖与写域**，保证每个 slice 可独立验收且不依赖后续 slice 才存在的符号。
6. **把 `v24/kernel/test_m3_v27_contract.py` 加入强制回归**。
7. **扩充 PC 负例矩阵**，覆盖 close、exception、recovery budget、principal、status budget、interrupt/subscribe、eviction。
8. **收窄 capability/secret handle 范围**，不要把未实现的 broker/HTTP/JWT 能力包装成 N5 安全成果。
9. **历史文档 append-only**，明确 N0–N4 证据不可重写。

## 4. 可保留项

以下设计方向可以保留：

- `ProviderContract` 显式版本与 capability/lifecycle 一致性校验；
- `GatewayContext` 不可变、same-process-only、不含 payload/secret；
- `DispatchIdentity` exact equality 校验；
- contract negotiation 在 adapter start/send 前完成；
- `conformance_only` 与 `ProviderCapabilities.conformance_only` 一致；
- V24ModelGateway `legacy_external` 的 truthful 表述；
- V25/V26 继续仅 conformance translator；
- public `CONTRACT_VERSION=1`、六动词、cursor、disposition/error closed set 冻结；
- unknown 零自动重发、known_not_sent 需要 negative evidence；
- owner/IO/owner 三阶段分离；
- terminal barrier 顺序与 cleanup unknown 阻塞 successor；
- socket-free 合同测试与 digest golden。

## 5. Slice 顺序修订

建议顺序：

1. **V27S-00** baseline：加入 M3 V27 contract gate。
2. **V27S-01** frozen value types：只放 types/digest/validation，不放 negotiation。
3. **V27S-02** adapter declaration：四 adapter 声明 v1 contract；不启用 runtime enforcement。
4. **V27S-03** admission primitives：`runtime_profile`、principal/budget/catalog source、error mapping、negotiation、legacy shim、context factory。验收必须证明 negotiation 失败时 `driver.step` 未被调用。
5. **V27S-04** runtime integration：owner-thread admission、IO-thread immutable send、owner-thread finish；复用 AttemptLifecycleTracker，不新增第二状态机。
6. **V27S-05** lifecycle closure：cleanup/close/successor/evict/shutdown、异常收尾、重复 close。
7. **V27S-06** capability/secret hardening：收窄 handles，catalog denylist，conformance-only production deny。
8. **V27S-07** full negative matrix + static scan。
9. **V27S-08** full regression/docs/review，append-only 更新 N0–N4 工件。
10. **V27S-09** independent review + authorized exact-path commit。

## 6. 未决问题与残余风险

- ProviderBudget 是 advisory 还是新的 pre-claim admission gate？二者只能选一，不能模糊。
- 冷恢复时 budget 从何处获得？若无法获得 remaining budget，必须 fail closed 或明确 advisory，不能重新生成全额。
- runtime_profile 与 production composition 的权威来源是什么？
- gateway.reconcile 与 driver.reconcile_original 的职责边界是什么？
- close 失败如何表达？`close() -> None` 是否足够？
- cleanup pending/unknown 后是否允许 close 本地资源，同时保留 debt 并阻塞 successor？
- SecretHandle 在 N5 是否真的有消费者？若没有，应推迟。
- 内部 contract errors 的公共映射表尚未冻结。
- V24 legacy key ownership 仍未迁移；N5 不能声称 secret broker 完成。
- 当前 `_owners/_trackers/_reconcile_debt` 的生命周期与内存增长没有现有测试。

## 7. 非承诺

- 本评审只读源码与计划，未修改计划或实现，未提交，未连接数据库，未调用 provider。
- 未运行 N0–N4 或 M3 gate；行号与行为结论基于当前静态源码。
- 本评审不授权实施，不关闭任何 deviation，不把 Supabase 设计当作 V27 权威。
- ACCEPT_WITH_FIXES 表示设计方向可继续，但 blocking findings 修复前不应进入实现。

---

## Re-review addendum — 2026-12-14

### A.1 Scope 与 verdict

本 addendum 只复核修订后的 `docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`，不重写上方原始评审，不修改计划或实现，不运行测试、数据库或 provider。

**Re-review verdict: ACCEPT_WITH_FIXES。**

原评审的 P0 blocking findings **R-01–R-08 已在计划层关闭**：mutable lifecycle 状态机已删除，tracker/barrier 单一状态所有权与 IO thread 只读已明确；close/cleanup/successor/evict/shutdown 已进入 slices 与 PC 矩阵；ProviderBudget 已改为 advisory；DispatchAdmission 与 principal 三路来源已定义；internal→public error mapping 成为 S-03 强制验收；slice 顺序已重排；M3 V27 contract 已加入强制回归。

但修订版仍有 **4 个 P1 一致性缺口**，应在实施前修正，否则实现者会在 advisory budget、capability 收窄、close 失败语义与 status budget 之间做出相互矛盾的选择。

### A.2 原 findings 关闭情况

| 原 ID | 状态 | 复核证据 |
|---|---|---|
| R-01 双状态机 | **closed** | 计划 §3.6:364 明确不引入 mutable lifecycle；attempt 只由 tracker，terminal 只由 barrier。 |
| R-02 IO thread 写 owner 状态 | **closed** | §3.6:366-370 明确 owner/IO/owner 线程与状态所有权；HC-9:424 固化。 |
| R-03 close/cleanup/successor 资源生命周期 | **closed at plan level** | §3.7:392；S-05:490-498；PC-N32–N36/N41。close 失败表达仍见 RR-03。 |
| R-04 ProviderBudget 与 V24 权威冲突 | **closed** | §3.3:252-263 明确 advisory，不得 pre-claim gate、不得二次扣减、不得冷恢复重置。 |
| R-05 principal 来源 | **closed** | §3.7:387 定义 DispatchAdmission；S-04:482-486 覆盖 core/UI/recovery 三路。 |
| R-06 public error closed set | **closed at plan level** | S-03:470-478 要求 internal→public mapping 与 public golden SHA 不变；具体映射应写入 S-03 golden。 |
| R-07 slice 依赖/写域 | **closed** | S-01 只放 types；S-03 包含 gateway.py/negotiation/error mapping；S-04 才做 runtime integration。 |
| R-08 M3 gate 缺失 | **closed** | §6.1:555,567 将 `v24/kernel/test_m3_v27_contract.py` 列为强制 gate。 |
| R-09 gateway.reconcile 未接线 | **closed** | §3.6:377 明确 N5 保留为 reserved adapter capability，不接线、不宣称实现。 |
| R-10 status query budget | **partially closed** | PC-N39 已增加，但 ProviderBudget.status_query_budget 与 `_reconcile_uncertain/reconcile_limit` 的接线仍未定义，见 RR-04。 |
| R-11 handles 过度工程 | **partially closed** | S-06 收窄到 model/tool/process/wasm，SecretHandle 改 reserved；但 §3.5:311 仍列出 http/jwt_signing/time/stats，见 RR-02。 |
| R-12 runtime_profile/legacy shim | **closed** | §4.2:400 要求显式 LegacyProviderProfile；S-03:476 production 默认 deny。 |
| R-13 secret 完成定义过强 | **closed** | §10:712 改为“无新增已知 direct-secret 路径”，并保留 V24 legacy key residual。 |
| R-14 静态扫描/历史文档 | **closed** | S-07:513 确定性加入新文件扫描；HC-10:425 与 S-08:526 要求历史 N0–N4 append-only。 |
| R-15 PC 矩阵不足 | **closed** | PC-N31–N42 已加入，覆盖 negotiation、send exception、duplicate start/close、close failure、recovery budget、principal、status budget、interrupt/subscribe、eviction、mutation。 |
| R-16 行号/措辞 | **open minor** | `v27/README.md:1-272` 仍未修正为当前 315 行；`_reconcile_uncertain` 描述仍可更精确。 |
| R-17 review 工件路径 | **closed** | S-09:532-533 指定 final review 路径与只读写域。 |

### A.3 剩余必须修改项

| ID | 严重度 | 计划位置 | 问题 | 建议 |
|---|---|---|---|---|
| RR-01 | **P1 must-fix** | §3.3:258-260；PC-N15/N16:589-590 | ProviderBudget 已明确 advisory，但 PC-N15/N16 仍写“不 step/claim”。这与“不得成为新的 pre-claim gate”直接冲突。 | 将 PC-N15/N16 预期改为“contract/admission invalid；不得调用 provider operation；V24 step 不得仅因 advisory budget 缺失/非法而被阻断”。若产品确实要 block claim，必须升级为新的显式 authorization policy，不能继续称 advisory。 |
| RR-02 | **P1 must-fix** | §3.5:306-319；S-06:500-507 | §3.5 的 `CapabilityHandle.kind` 仍包含 `http/jwt_signing/time/stats`，但 S-06 已收窄为 model/tool/process/wasm。类型冻结在 S-01，收窄在 S-06，导致 v1 golden 先宽后窄。 | 直接在 §3.5 将 kind 收窄为 model/tool/process/wasm；HTTP/JWT/time/stats 标记为 future contract，不进入 v1 enum。 |
| RR-03 | **P1 must-fix** | §3.6:359；S-05:496；PC-N35:609 | protocol 仍写 `close(owner, context?) -> None`，但 PC-N35 要求 close 失败保留 residual/local cleanup debt。`None` 无法表达 pending/unknown/debt，也没有定义异常转 debt 的 owner-thread 边界。 | 定义 `CloseReceipt(state=complete|pending|unknown, residual_debt?)`，或明确 close 异常必须由 owner thread 捕获并写入既有 debt；重复 close 必须返回同一终态。 |
| RR-04 | **P1 must-fix** | §3.3:237；§3.6:377；PC-N39:613 | `status_query_budget` 已存在，但计划没有说明它如何约束 `_reconcile_uncertain` 的 `reconcile_limit/backoff`，也没有说明 budget 耗尽后由谁写入 blocked_unknown/debt。 | 明确 N5 使用 `min(ProviderBudget.status_query_budget, RuntimeWorker.reconcile_limit)` 或单一来源；耗尽后由 owner thread 标记 blocked_unknown/debt，零副作用重发。 |

### A.4 非阻塞清理项

- 将 §0.1、§2.1、§3.4 中残留的 `ProviderGatewayLifecycle`/“lifecycle guard” 统一改为 `ProviderGatewayAdmission`/纯 admission，避免实现者误以为仍有状态机。
- 修正 `v27/README.md:1-272` 为当前实际范围 `:1-315`。
- 将 internal→public error mapping 的具体表放入 S-03 的 `provider_contract_golden.json`，而不只在验收文字中要求。

### A.5 结论

修订版已经关闭原评审的主要架构与执行阻塞，可以进入实施前的最后一致性修正。完成 RR-01–RR-04 后，计划的 design readiness 可视为 **ACCEPT**；当前仍应保持 **ACCEPT_WITH_FIXES**，因为 advisory budget 与 PC-N15/N16、capability enum 与 S-06、close 返回类型与 PC-N35、status budget 与 reconcile 接线之间仍存在可直接导致错误实现的矛盾。

---

## Final addendum — 2026-12-14

### F.1 Final verdict

**Final verdict: ACCEPT。**

RR-01–RR-04 已在修订版计划中关闭，原评审的 blocking findings 与 re-review must-fix 均已闭环。计划可以进入实施；本结论仍不代表实现、测试、live gate 或 milestone 验收通过。

### F.2 RR 关闭核验

| ID | 状态 | 修订证据 |
|---|---|---|
| RR-01 advisory budget 与 PC-N15/N16 | **closed** | PC-N15/N16 已改为“不调用 provider operation；V24 step 不得仅因 advisory budget 被阻断”；§3.3:269-271 明确不得 pre-claim gate。 |
| RR-02 capability enum | **closed** | §3.5:322 已收窄为 `model|tool|process|wasm`；HTTP/JWT/time/stats 不再进入 v1。 |
| RR-03 close 失败语义 | **closed** | §3.6:370-373 改为 `CloseReceipt`，定义 `closed|close_failed`、cleanup_state、residual_debt、重复 close 同一终态、owner-thread 异常转 debt。 |
| RR-04 status query budget | **closed** | §3.3:259 明确实际有界性由 `RuntimeWorker.reconcile_limit` 保证，owner thread 计数，耗尽转 blocked_unknown/debt，IO thread 不写。 |
| 非阻塞：error mapping | **closed** | §3.2:226-234 已冻结 internal→public `ERROR_CODES` 映射表，S-03 golden 逐行验证。 |
| 非阻塞：README 行号 | **closed** | §0.2:40 已改为 `v27/README.md:1-315`。 |

### F.3 剩余编辑性事项

计划 §0.1 与 §3.4 仍有两处 `lifecycle guard`/`ProviderGatewayLifecycle` 术语残留；§3.6 已明确不存在 mutable lifecycle 状态机，因此不构成设计阻塞。实施时建议统一改为 `ProviderGatewayAdmission`/纯 admission，避免读者误读。

### F.4 非承诺

- 本 addendum 只读复核计划，未修改计划或实现，未提交，未运行测试、数据库或 provider。
- ACCEPT 仅表示设计计划 readiness；N5 完成仍须按 S-00–S-09 实跑全部 gate、PC-N01–N42、M3 与 V24 UI regression，并取得 independent review PASS。

---

## Coordinator factual correction — 2026-12-14

Orchestrate 在 S-03 入口发现计划映射使用了不存在的公共错误码 `permission_denied`。当前 `v27/session/models.py::ERROR_CODES` 与 `api_cursor_golden.json` 的 closed set 只提供 `not_found_or_denied`，没有 `permission_denied`。

协调者核验后将计划中的 permission/capability/handle 类内部 rejection 统一映射到既有 `not_found_or_denied`，避免泄露权限细节，同时保持公共 API/cursor golden 不变。该修订是事实性纠错，不改变 ACCEPT 的设计方向；S-03 的 golden 必须逐行验证最终映射。


