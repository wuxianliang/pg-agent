# V29 G2 先天缺陷审计：G1 数据结构与 V24–V27 既有成果适配

日期：2026-12-13  
状态：Phase 0 延伸审计；只读源码，不含 G2 实现，不构成 owner 授权。  
Goal：`v29-g2-cordis-kernel`  
输入：V24/V25/V26/V27 四个只读子代理审计、协调者复核、跨层综合、G0/G1 合同与签认记录。

## 1. 结论

**G1 的数据结构不能直接固定后向上叠加。** G1 的总体分层方向正确，但已有若干结构性缺口会在 G2/G3/G4/G5 形成不可逆适配成本，尤其体现在：

- G2：reconcile 单槽约束、inverse descriptor、事件逻辑身份、Cordis 端口；
- G3：canonical codec、身份 JSON 字节、obligation 幂等回执、envelope 语义、compensation/settle/expiry；
- G4：session/operator envelope、cursor 权威级别、request receipt 历史、runtime 测试锁死；
- G5：wasm install admission、step/execution/effect 映射、output commitment、approval/fingerprint/CAS/budget/role；
- G7：capability handle、callback/reentry、同 snapshot 因果链。

但**不能因此推翻 G1 重做**。以下方向应保留：

1. 唯一 migration orchestrator 与唯一 version ledger；
2. `v29_cordis / v29_exec / pgagent_wasm / v29_obs / v29_migrations` 分 schema；
3. Cordis 权威表与 runtime projection 分离；
4. Request 保存 canonical request bytes，以 principal+request_key 做幂等；
5. append-only events + 单行 allocator；
6. V25 execution/boundary/outcome/settle 分阶段；
7. compensation 使用独立 execution/attempt 身份；
8. 单一 Cordis debt ledger；
9. `successor_readiness` 分阶段 barrier；
10. G0 `0006_wasm` 的 descriptor canonical bytes 与复合 FK 信任链骨架。

**建议：保留 G1 已签证据不动，启动一次受控 G1-R 内核修订；在对应 gate 前补齐下列合同与结构，而不是让后续阶段静默适配。**

## 2. 方法与纠错

四路子代理分别审计：

- V24：Cordis 表、单写口、scanner、inverse、event、upgrade/dispose；
- V25：core/process/owner、LedgerPort、obligation、compensation、evidence；
- V26：W2–W9 trust/fresh-instance/budget/lock/crash/host-mediated；
- V27：六动词、cursor、binding/run/successor、terminal barrier。

协调者对以下过度结论作了修正：

- V24 exact event unique tuple 不应照搬；真问题是缺统一事件逻辑身份。
- `prev_contribution_id` 不是必需项；V24 DP6 生产路径不使用 `restore_prev`。
- V25 `owner_incarnations` admission 字段已存在；缺的是 per-fence authorization expiry 来源。
- `settle_receipts` 已有 `outcome_receipt_id` FK；缺的是复合一致性约束。
- permit 是 native/wire 边界澄清，不是把 DispatchPermit JSON 化。
- V27 cursor 不是简单给 `runs` 加三列；先分裂权威字段与 projection-local cookie。
- V29 wasm receipt writer 角色名义上独立，但实际继承给 executor；不能称角色模型已正确闭合。

本审计是静态证据，不是 live gate，不关闭 D2/D4–D10。

## 3. 跨版本资产价值

| 版本 | 最高价值 | 正确处置 | 拒绝项 |
|---|---|---|---|
| V24 | G2 生命周期、scanner、inverse、event、故障反例 | 语义/测试复用；改造 DP6 driver | 物理表、角色、advance envelope、旧 SQL 文本 |
| V25 | G3 执行内核、permit/fence、process profile | D4 后 vendor core/process；owner 参考改造 | FakeLedger 生产化、reference owner 当 PG owner |
| V26 | G5 trust/fresh instance/budget；G7 反例 | W2 可改造；W3/W4 参考；W7/W8/W9 反例 | spike green 当生产、host-mediated 当 host import |
| V27 | G4 六动词、cursor、barrier、fake provider | 改造纯函数与 barrier；持久权威归 Cordis | offline translator 当生产 bridge、进程内 barrier 当持久权威 |

## 4. 最终先天缺陷清单

### 4.1 G2 前必须处理

#### G2-01 · P0 · 缺少 per-fiber 单 inflight reconcile 约束

- **来源**：V24 `v24/cordis/sql/17_effects.sql:26-27`；`42_teardown.sql:410-414,540-557`；`dp6/test_scanner.py:599-640`。
- **V29**：`v29/cordis/schema_v1.sql:541,557-559` 只有 model call 唯一 inflight 索引。
- **影响**：并发 ensure/scanner 可创建重复 ready/claimed `command_reconcile` effect，违反 G2 并发硬门槛。
- **建议**：在 `schema_v2.sql` 新增 partial unique index：`effects(fiber_id) WHERE kind='command_reconcile' AND status IN ('ready','claimed')`；补 `command_reconcile ⇒ fiber_id NOT NULL` shape。
- **阻塞**：是，G2。

#### G2-02 · P0 · inverse descriptor 合同缺失

- **来源**：V24 `14_contributions.sql:10-13`、`42_teardown.sql:821-828`；V29 主设计 `:255,265,271,274`。
- **V29**：`schema_v1.sql:423-441` 只检查 inverse 是 object。
- **影响**：seq DESC、原 effect 所有权、observation domain、unknown debt、外部 inverse attempt 均无统一可执行合同。
- **建议**：新增 `v29-cordis-inverse/v1`：version、kind、original_effect_id、owner fiber/episode/epoch、observation domain、target/resource、unknown/debt、compensation linkage；关系化绑定 inverse attempt；冻结 `episodes.iterator` cursor 字段。
- **阻塞**：是，G2。

#### G2-03 · P1 · 缺统一事件逻辑身份/dedupe 合同

- **来源**：V24 `18_events.sql:9-10`；`42_teardown.sql:1067-1115` 证明 exact tuple 不能直接外推。
- **V29**：`schema_v1.sql:563-585` 只有 event_id/global_seq/entity_seq；主设计 `:771` 仅要求 barrier stable event id。
- **影响**：同一逻辑事件若生成新 UUID，可重复插入；但照搬 V24 tuple 会阻塞合法 progress 事件。
- **建议**：新增 event taxonomy 与 deterministic `event_id` 或 `event_dedupe_digest`；one-shot、progress、per-child/resource 分型；allocator 顺序独立验证。
- **阻塞**：是，G2 合同裁决；实现随 G2。

#### G2-04 · P0 · Cordis Command/Query/Driver/SessionCommand 端口缺失

- **来源**：V24 `v24/kernel/contracts.py:26-127`；V29 主设计 §3.1。
- **V29**：`v29/cordis/ports.py:1-671` 只有 artifact path 与 EvidenceStore。
- **影响**：G2 单写口与 G4 runtime 没有类型化接缝，容易形成第二写口或直连表。
- **建议**：新增四个 Protocol，只放类型与 native capability，不持连接、不做 I/O；保留现有 EvidenceStore。
- **阻塞**：是，G2。

#### G2-05 · P0 · migration/G1-R 范围仍是交付阻塞

- **来源**：G1 计划 OG-ORDER/OG-STUB；Phase 0 盘点。
- **V29**：`migrations.py:510-528,575-615,1490-1523,5025-5093`；`test_contracts.py:607-725`；`g1_vector_runner.py:443-510`。
- **影响**：`schema_v2.sql` 无法注册；G1 历史 profile 与当前 profile 未分离。
- **建议**：改造 data-driven registry、sparse ledger、STUB_POLICY、receipt 分支；G1 runner 固定历史 profile；批准 sparse version 6=wasm、7=Cordis G2。
- **阻塞**：是，G2。

### 4.2 G3 前必须处理

#### G3-01 · P0 · V25/V29 canonical codec 分叉

- **来源**：V25 `v25/core/src/strict_json.rs:629-654` 对控制字符使用短转义。
- **V29**：`v29/contracts/envelope.py:93-105` 统一使用 `\u00xx`。
- **影响**：同一逻辑值产生不同 digest 输入；process descriptor、ticket、outcome、evidence 跨实现不一致。
- **建议**：保留 V29 已签 bytes；明确 domain codec profile，或由 owner 批准新 envelope version；补 V25/V29 跨实现 golden vectors。不得静默改写 G1 canonical 规则。
- **阻塞**：是，G3。

#### G3-02 · P0 · 身份相关 JSON 只存 jsonb

- **来源**：V25 strict JSON 拒绝重复键/浮点/指数并保存 exact bytes。
- **V29**：`v29/exec/schema_v1.sql:48-50,69-76,127,244,253,271,285,310,331`。
- **影响**：无法从库中权威重算 ticket/outcome/policy digest。
- **建议**：新增 `*_canonical bytea` 或等价 canonical-text 校验；jsonb 仅作投影。
- **阻塞**：是，G3。

#### G3-03 · P0 · 缺通用 obligation 写回执/幂等表

- **来源**：V29 exec seam `:71-76` 要求所有写方法 replay/conflict。
- **V29**：`schema_v1.sql:259-332` 只有 compensation admission 有 replay unique。
- **影响**：`create/mark_*` ACK loss 后无法保证零重写或返回原 receipt。
- **建议**：新增 `obligation_request_receipts(principal, request_key, method, payload_digest, receipt_bytes)`。
- **阻塞**：是，G3。

#### G3-04 · P0 · obligation envelope 合同自相矛盾

- **来源**：`v29-obligation-api-v1.md:57-70` 使用 seam v1；`:94-101` 要求 `disposition=invalid`。
- **V29**：`v29-exec-seam-v1.md:26-41` 闭集无 `invalid`。
- **影响**：G3 无法同时满足两条合同。
- **建议**：新增独立 obligation envelope 或 owner-approved errata/v2；不要改 seam v1，不要把 invalid 映射为 stale/unknown。
- **阻塞**：是，G3。

#### G3-05 · P1 · permit native/wire 边界需澄清

- **来源**：V25 `types.rs:425-488` DispatchPermit 不可 Clone/序列化；G0 SQL `security_definer_api.sql:11-14` 排除 claim/commit_boundary SQL entrypoint。
- **V29**：`v29-exec-seam-v1.md:46-56` 将 permit 列为 payload。
- **影响**：实现者可能误将 permit JSON 化或绕过 native custody。
- **建议**：区分 owner 进程内 native 方法与跨 SQL 方法；wire 只允许不透明 handle 语义。
- **阻塞**：是，G3 合同裁决。

#### G3-06 · P1 · compensation 与 V25 执行链缺结构连接

- **来源**：主设计 §8.7 要求独立 compensation execution/attempt/boundary/evidence。
- **V29**：`schema_v1.sql:299-340` 无 execution/boundary/evidence FK，也无 approval 消费绑定。
- **影响**：补偿恢复、审计、`compensation_not_sent` 负证据无法定位。
- **建议**：新增 FK/关联表与 approval_id/consumed_by 字段。
- **阻塞**：是，G3。

#### G3-07 · P1 · settle 缺复合一致性约束

- **来源**：V25 settle 只消费同 attempt、outcome 匹配的 visible receipt。
- **V29**：`schema_v1.sql:147-171` 已有 `outcome_receipt_id` FK，但无 execution/attempt/outcome/digest/visible 复合约束。
- **影响**：可 settle 不匹配或不可见 receipt。
- **建议**：新增复合 FK/触发器；保留现有单列 FK。
- **阻塞**：是，G3。

#### G3-08 · P1 · immutable 字段与 blanket UPDATE 冲突

- **来源**：`schema_v1.sql:290` 声明 identity/origin/policy immutable。
- **V29**：`:384-387` 对 service 授予全列 UPDATE。
- **影响**：幂等身份与 admission key 可被改写。
- **建议**：改为列级 UPDATE GRANT 或触发器白名单。
- **阻塞**：是，G3。

#### G3-09 · P1 · per-fence authorization expiry 无持久来源

- **来源**：V25 claim 持久化 authorization expiry；failover 依赖前任 expiry 上界。
- **V29**：expiry 仅在 `dispatch_boundaries`；`owner_incarnations:12-27` admission 字段已存在。
- **影响**：无 boundary 的 claim 丢失 expiry，successor 无法安全计算 admit_after。
- **建议**：新增 per-fence expiry 表或 execution claim 列；不要重复添加已有 owner 字段。
- **阻塞**：是，G3。

#### G3-10 · P1 · 逐方法 payload schema 未落进 seam

- **来源**：主设计 `:554` 要求 payload 字段按方法封闭；obligation API 有逐方法字段表。
- **V29**：`v29/exec/seam.py:292-297` 只校验 envelope 顶层键，没有 per-method payload schema。
- **影响**：未知/多余 payload 字段可穿透；每个 SQL 函数将重复实现 schema 并漂移。
- **建议**：在 seam 工件中冻结逐方法 JSON Schema/常量表与 golden vectors，并统一在解析层强制。
- **阻塞**：是，G3。

#### G3-11 · P2 · parser/error 联合不变量不足

- **V29**：`envelope.py` 无 depth/key/byte 上限；`parse_response` 未强制 ok/error/disposition 一致性。
- **建议**：新增资源上限、错误码形状与联合不变量；fixture 补 per-obligation generation/conflict error。
- **阻塞**：否，但应在 G3 冻结前完成。

### 4.3 G4 前必须处理

#### G4-01 · P0 · session/operator envelope 缺失

- **来源**：主设计 `:706-729,886-895` 明确 session/operator disposition 含 `invalid`。
- **V29**：`contracts/envelope.py:19-23` 仅 exec seam 五态。
- **影响**：参数/权限/策略 admission 失败无法正确表示。
- **建议**：新增独立 `v29-session-api/v1` envelope；exec seam v1 保持不变。
- **阻塞**：是，G4。

#### G4-02 · P1 · cursor 权威级别未分裂

- **来源**：V27 `session/models.py:270-316`；V29 主设计 `:733-751`。
- **V29**：`runs` 只有 driving_generation；registration/epoch/revision 仅在 `v29_obs.run_projection`。
- **影响**：实现可能让 projection 决定命令合法性，或把 runtime 代次污染进 run 权威。
- **建议**：Cordis 权威字段与 projection-local reset cookie 分离；定义 `epoch_no` owner；authority-first 同 snapshot 读。
- **阻塞**：是，G4。

#### G4-03 · P1 · request receipt 缺追加历史

- **来源**：主设计 `:704` 要求 pending 不改写，终局追加 linked terminal receipt。
- **V29**：`schema_v1.sql:593-620` 只有单行 `response_envelope/request_state/resolved_at`。
- **影响**：无法保留 pending→terminal 的 append-only 历史。
- **建议**：新增 `request_receipts` 子表，requests 保留当前索引；同键 replay 读原 receipt。
- **阻塞**：是，G4。

#### G4-04 · P1 · runtime skeleton 与 inert 测试锁死

- **V29**：`runtime/{session,worker,gateway}.py` 为空；`test_session.py:229-254` 精确强制空 `__all__`、无 imports/calls。
- **影响**：G4 不能只改 runtime，必须同步改测试或 profile。
- **建议**：改造测试为端口/无直连 DB 断言；归档 G1 inert case。
- **阻塞**：是，G4。

### 4.4 G5 前必须处理

#### G5-01 · P0 · wasm install admission 不要求 exact trust chain

- **来源**：V26 `contracts/schema/logical-schemas-v2.md:60-75` 要求 artifact/build/approval/attestation/receipt 坐标一致。
- **V29**：`installs:256-294` 对 wasm_component 允许 build_id/approval_id/attestation_id 为空；loader 可直接 INSERT installs。
- **影响**：不完整或错绑坐标可进入 lifecycle，只能靠 executor prepare 失败/unknown 收尾。
- **建议**：loader/SECURITY DEFINER admission 必须一次验证 exact build/approval/attestation chain；跨 schema FK 可选，验证不可选。
- **阻塞**：是，G5。

#### G5-02 · P0 · Cordis↔V25↔wasm attempt 映射缺失

- **来源**：V26 `0002_pgagent_wasm_catalog.sql:155-164` 使用 execution_id+attempt；V29 主设计 `:169,176-181` 要求显式映射。
- **V29**：`0006_wasm.sql:181-198` 只有 step_execution_id 主键；Cordis effects 只有组合面 attempt/fence。
- **影响**：无法权威回答某 effect attempt 对应哪个 external/wasm attempt/receipt，重试分组与对账含糊。
- **建议**：新增不可变 adapter mapping：`effect_id/effect_attempt/external_execution_id/external_attempt/step_execution_id/step_attempt`。
- **阻塞**：是，G5。

#### G5-03 · P0 · output commitment profile 未冻结

- **来源**：V26 `0002_pgagent_wasm_catalog.sql:213-214` 使用 closed enum；V29 主设计 `:225,385` 要求 deterministic CBOR profile。
- **V29**：`0006_wasm.sql:193,215,224` 只要求非空，并明言不冻结 profile bytes。
- **影响**：历史 output hash 缺 pinned domain/profile，跨语言 golden 无法稳定复算。
- **建议**：冻结版本化 CBOR/output commitment bytes、schema、golden vectors 与 closed enum。
- **阻塞**：是，G5/G6。

#### G5-04 · P0 · approval/fingerprint/attestation 生产语义未闭合

- **来源**：V26 W2 README `:205-218` 明列 production missing；`logical-schemas-v2.md:48,77`。
- **V29**：`0006_wasm.sql:58-142` 只有坐标 FK 与 evidence digest/ref。
- **影响**：无法判断当前有效 approval、builder 信任、fingerprint preimage、cache invalidation。
- **建议**：定义 approval 状态机/选择/撤销/审计；冻结 engine/compiler canonical manifest；至少裁决 single-trusted-builder 与 build evidence schema。
- **阻塞**：是，G5。

#### G5-05 · P1 · CAS reference 与 retention/restore 未接通

- **来源**：V29 `ports.py:231-245` checked-read primitive；`v29-retention-restore.md:15,25-35,56`。
- **V29**：`0006_wasm.sql:33-35,64-65` source/cwasm CAS ref 只是可空自由文本。
- **影响**：无法证明引用指向哪段不可变字节，也无法 restore/GC/高水位对账。
- **建议**：closed CAS ref：store_id/manifest_digest/object_digest/offset/length/visibility/retention；loader 消费 checked bytes。
- **阻塞**：是，G5。

#### G5-06 · P0 · step receipt 缺失败/预算/证据闭集

- **来源**：V26 W2 `pgrx/src/lib.rs:2662-2726`；`logical-schemas-v2.md:146-166` 13 字段 budget。
- **V29**：`0006_wasm.sql:181-253` 只有 input/output hash、fuel_consumed、任意 budget_usage object。
- **影响**：G5 trap/ERROR/cancel/OOM、hard/coarse/observed 预算与 cleanup debt 缺结构化证据。
- **建议**：新增 step outcome/error class、cancel/OOM、limits/actual usage、cleanup/debt、evidence_ref；冻结 versioned budget_usage schema。
- **阻塞**：是，G5。

#### G5-07 · P0 · receipt writer 角色边界名不副实

- **来源**：V26 `logical-schemas-v2.md:114-119`；V29 主设计 `:969-970` 列独立 receipt writer。
- **V29**：`schema_v1.sql:19-22` 将 receipt_writer 授给 executor；authority matrix 也把 executor 当写者。
- **影响**：独立角色没有安全意义。
- **建议**：owner 二选一：真正分离且无继承、走窄 API；或显式合并并修改 threat model/authority matrix。
- **阻塞**：是，G5。

### 4.5 G7 前必须处理

#### G7-01 · P1 · capability handle/reentry 模型缺失

- **来源**：V26 W7 `README.md:31-40` host-mediated ≠ host import；V29 主设计 §7。
- **V29**：`0006_wasm.sql:144-179` query_registrations 明确不是 capability handle；Cordis 无 handle/callback/reentry 表。
- **影响**：G7 无法证明 guest→host→guest、权限传播与 reentry fencing。
- **建议**：新增 capability handle、callback registration、reentry context/fence、query log 关联模型。
- **阻塞**：是，G7。

#### G7-02 · P1 · 同 snapshot/reentry 证据链未闭合

- **V29**：`step_query_logs` 有 snapshot_evidence_digest，但无 host call/reentry parent/child 关系。
- **影响**：无法审计回调重入、capability transfer、查询日志因果链。
- **建议**：新增 host_call_id、parent_step/query、reentry_depth、capability_digest。
- **阻塞**：是，G7。

## 5. 分阶段修复顺序

1. **R0 / owner 裁决**：版本策略、G1-R scope、canonical codec、session/operator envelope、obligation envelope、inverse descriptor、event identity、cursor authority、wasm mapping/role/trust。
2. **R1 / G1-R**：data-driven registry、sparse ledger、profile、STUB_POLICY、receipt 分支；G1 runner 固定历史 profile。
3. **R2 / G2**：reconcile unique、inverse v1、event identity、Cordis ports/API、schema_v2 live。
4. **R3 / G3**：codec profile、canonical bytea、obligation receipts/envelope、permit 边界、compensation/settle/expiry/GRANT/payload schema。
5. **R4 / G4**：session envelope、cursor authority split、request receipt history、runtime/test 改造。
6. **R5 / G5**：install exact-chain、身份映射、CBOR profile、approval/fingerprint/CAS、step failure/budget、role boundary。
7. **R6 / G7**：capability handle、callback/reentry、同 snapshot 因果链。

每个阶段先冻结合同，再写代码，再跑真实 scratch；不得用后续 schema 修补已签历史字节。

## 6. Owner 决策包

| ID | 需裁决内容 | 推荐 |
|---|---|---|
| OG-ORDER-G2 | 6=wasm、7=Cordis G2、sparse ledger | 批准 |
| OG-G1R-SCOPE | migrations、registrars、tests、runner、ports、G2 新文件 | 批准一次性范围 |
| OG-CANONICAL-CODEC | V29 已签 bytes 与 V25 codec 分叉 | 保留 V29；定义 domain codec/新版本 |
| OG-SESSION-ENVELOPE | session/operator 含 invalid | 独立 envelope |
| OG-OBLIGATION-ENVELOPE | seam v1 与 invalid 矛盾 | 独立 envelope/errata/v2 |
| OG-INVERSE-V1 | descriptor、ownership、seq DESC、attempt 绑定 | 新增合同 |
| OG-EVENT-IDENTITY | taxonomy 与 deterministic dedupe | 新增合同，不照搬 V24 tuple |
| OG-CURSOR-AUTHORITY | projection-local vs Cordis authority、epoch_no | 分裂字段 |
| OG-WASM-TRUST | install exact-chain、approval/fingerprint/CAS/output profile | G5 前冻结 |
| OG-WASM-MAPPING | effect/external/step identity 与失败证据 | 新增映射与 receipt schema |
| OG-WASM-ROLE | receipt writer 是否真分离 | 明确分离或显式合并 |
| OG-G1-HISTORY | 已签 G1 证据不改写 | 保留；新 candidate 重新签认 |

## 7. 非承诺

- 未修改任何 V29 实现、冻结件或 V24–V28。
- 未运行数据库、provider、live gate。
- 不把 V24 物理表/角色/SQL 搬入 V29。
- 不把 V25 FakeLedger/reference owner、V26 spike、V27 translator 当生产实现。
- 不把静态审计当作 G2/G3/G4/G5/G7 gate pass。
- D2/D4–D10 仍按原边界开放。

## 8. 证据索引

- Phase 0：`v29/.scratch/g2/phase0-conflict-inventory-20261213.json`，SHA-256 `a79c7428bc46957a89378a04a3bb819ca6edd241011e16af85a8ced5b97b7a3a`
- 基础适配报告：`docs/plans/v29-g2-foundation-adaptation-2026-12-13.md`，SHA-256 `b3c4daef3af932978c5bf55a370cf2046a526bd7a41643644f420f68c8d7cbd1`
- 版本策略草案：`docs/plans/v29-g2-version-policy-addendum-draft-2026-12-13.md`，SHA-256 `a0f8092001eb485ac9977faee29af4a98564b59b4e9a6cc93b235c25ef20eb86`
- G1-R pin 清单：`v29/.scratch/g2/g1r-pin-inventory-20261213.json`，SHA-256 `bc76c9abb3a64cd4605fc8b28a4367c91d181935f4ca77d4b77f84c42936359c`
- Canonical 分叉实测：`v29/.scratch/g2/v25-canonical-divergence-20261213.json`，SHA-256 `0520a364abe93604cbd0ff7d20f89cc9f6d14262753323881d309bb8498a9463`
- 跨版本工作登记表：`v29/.scratch/g2/cross-version-findings-working.json`，SHA-256 `8fb457f8e2fd5eaad1c63a5856f3e2ddf7572f3a5fad34045da0c126d3104b2a`
