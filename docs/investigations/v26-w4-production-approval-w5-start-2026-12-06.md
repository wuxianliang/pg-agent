# Investigation: v26 W4 生产批准条件与 W5 启动路径

## Summary

结论：W4 的 `pass_green_spike_only` 是真实、可审计的 spike gate green，但证明范围严格限于 W4 spike schema、scratch PostgreSQL、命名角色、受控 fixture 与显式调度；它不证明生产实现、生产语义、生产启用批准、完整 P3，也不自动授权 W5。当前已满足文档明确提到的核心机器输入事实（green handoff 与非空 sealed rosters），但不存在完整的 `w5-start` 机器谓词，且 handoff 与计划 §14 嵌套示例的差异仍是 `missing-unadjudicated`。W5 不能在 W4 green 后立即 Orchestrate；是否连 W5 Deep Plan 已获授权也不能由现有文档证明，必须先有 owner 的书面 launch decision。生产批准的最关键可推进根依赖是正式版合同/物理绑定（含合并后的合同、schema/roles/scope/授权载体）；最高风险的技术 refinement 门槛是普通观察域隔离。

## Scope / Inputs

仓库：`/Users/wxl/Projects/pg-agent`，分支 `main`，HEAD `5a4be03e4b1f52b9f60a66b685d2aef40a5e200a`。

当前 W4 状态（用户提供）：run `w4-20261205T203321Z-59514x324000`，`pass=1093/fail=0/missing=9/unexpected=0/infra=0`，handoff `pass_green_spike_only`，`sealed_rosters=2`。

必读输入：

- `v26/w4/README.md`
- `docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`
- `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md`
- `docs/reviews/v26-w4-deviation-ledger-2026-12-05.md`
- `v26/w4/handoff/w4-to-w5.json`
- `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md` §13
- `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` W5
- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`
- `v26/designs/feasibility-verdict-2026-12-05.md`
- `v26/contracts/transaction-boundary-v1.md` 与 owner decisions
- `v26/integration-debt.md`

约束：只读调查；唯一允许写入本报告；不改代码、不提交；不确定处标记 `missing`。

## Investigation Questions

1. W4 green 实际证明什么、不能证明什么？
2. 生产批准条件矩阵：条件、当前证据、缺口、达到方式、责任层（spike/正式版/owner）是什么？
3. 哪些 open missing 是生产阻塞，哪些只是 spike 限制？
4. W5 启动的精确机器条件与文档条件是什么？
5. W5 是否可以在 W4 green 后立即开始，还是需要新授权/Deep Plan？
6. 最小启动路径是什么；哪些生产项不应等待？
7. 若带 open items 启动 W5，风险与控制是什么？

## Background / Prior Research

本任务证据均在仓库内；未先进行外部研究。若调查发现需要 git 考古或外部资料，将在此补充。

## Investigator Findings

### 0. 证据读法与状态分层

1. **当前机器状态以 2026-12-06 infra-repair final 为准。** `w4-20261205T203321Z-59514x324000` 是唯一 infra-repair authoritative full gate，exit 0 / `RESULT PASS`；README、closeout、matrix、ledger 都把结论限定为 **green spike-only**，不是生产批准或 W5 启动授权（`v26/w4/README.md:17-35`；`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md:7-17`；`docs/reviews/v26-w4-conformance-matrix-2026-12-05.md:75-77`；`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:68-72`）。
2. **`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`、`v26/designs/feasibility-verdict-2026-12-05.md`、`v26/integration-debt.md` 中的 “W4 red / W5 blocked / W9 rejection path” 是过时状态描述，不是当前机器事实。** 它们仍真实记录当时 stop/rejection 过程（schedule `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:62-67`；verdict `v26/designs/feasibility-verdict-2026-12-05.md:3-11,51-56,78-87`；integration debt `v26/integration-debt.md:89-96`），但后续 owner 明确授权了 iterate-until-green cycle（`docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md:5-19`），closeout/matrix/ledger/README 已将当前状态后续修正为 green spike-only。**关键限制是：这些后续文档没有 retroactively 把 W5 启动权恢复原状。**
3. **handoff 的 `preauthorized_missing` 字段不是“本 run emitted missing cells”列表。** `run_checks.py` 把完整 `PREAUTHORIZED_MISSING` 注册表排序写入 handoff（`v26/w4/run_checks.py:208`；注册表在 `v26/w4/harness/matrix.py:53-72`），所以 handoff lines 628-647 含 18 个 ID。实际 emitted missing 由 summary 汇总产生：`.preauthorized_missing` 恰好 9 个、`.preauthorized_missing_count=9`（`v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json:35284-35299`；聚合逻辑 `v26/w4/harness/matrix.py:638-747`）。因此“9 个 open missing”应理解为 final run emitted missing cells；未 emitted 的 W4-MISS-01/02/03/05/07/11/12/13/14 仍是计划/生产缺口，但不能算进这 9 个 cell。
4. **仓库中未发现 W5 Deep Plan、W5 review 或 `v26/w5/` 目录。** 这是负向文件系统观察；不是没有行号可引用的内容证据。相对照，排程要求每步先产出 `docs/plans/v26-w<n>-*-plan-2026-12-05.md`（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:11-17`），W5 行仍列出其 Deep Plan 输入与 lanes（同文件 `:63`）。
5. **handoff 的 weak green shape 与计划 §14 的字面嵌套 schema 不是同一回事。** 计划要求 handoff “至少包含”指定结构，示例中的 `lock_tier_evidence.status` 词汇是 `pass|missing|not-applicable`、`evidence_ref` 是 string，`sealed_rosters[]` 含 `fixture_id`、`prefix_points`、`corrupt_variants`，且 roster row 含 `effect_version`（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:518-542`）。当前 handoff 顶层字段齐全，但实际 `.lock_tier_evidence[0].status="observed"` 且 `.evidence_ref` 是 object（`v26/w4/handoff/w4-to-w5.json:57-73`）；两个 `.sealed_rosters[]` 只有 `episode_id/evidence_origin/fiber_id/iteration/observer/release/schedule/seq_desc_roster`，没有 `fixture_id/prefix_points/corrupt_variants`，roster row 也没有 `effect_version`（同文件 `:650-723`；jq 检查路径 `.sealed_rosters[0] | keys`、`.sealed_rosters[0].seq_desc_roster[0] | keys`、`.lock_tier_evidence[0].status`）。`run_checks.py` 只检查 `gate_result`、非空 rosters 与 adjudication notes（`v26/w4/run_checks.py:413-419`），不验证这些嵌套字段；summary 的 `schema_errors=[]` 也不是 handoff §14 schema validation。仓库中未找到对该差异的 Oracle/owner 裁决或 deviation 登记，因此其严重性是 `missing`：可能是不严格示例，也可能是未闭合 handoff contract defect。

### 1. W4 green 实际证明什么、不能证明什么

#### 1.1 在 spike 边界内实际证明

- **authoritative gate 机器闭合**：summary `.cell_counts` 为 `pass=1093/fail=0/missing=9/not_applicable=0`（`v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json:156-160`）；`.result="pass"`、`.preauthorized_missing_count=9`（同文件 `:35284-35299`）；`.evidence_write_errors=[]`、`.infrastructure_errors=[]`、`.schema_errors=[]`、`.unexpected_missing=[]`（同文件 `:34685-34691,34927,35689,35811-35819`）。index 记录 summary/handoff/harness-log/index written、`result="pass"`（`.../index.json:242-251`）。
- **五个 case 在各自 spike 合同中 pass**：W4-00 fixture/source/environment、W4-01 write-surface bypass、W4-02 authority row locks/concurrency、W4-03 inverse deterministic matrix、W4-04 preliminary observation isolation 的 case state 都是 `pass`（`summary.json:3-160`；人类矩阵 `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md:34-43`）。
- **写面封闭仅在 spike catalog/manifest 内成立**：catalog `uncovered_write_surfaces=[]`、`absent_approved_write_surfaces=[]`、`manifest_mismatch=[]`、positive controls detected 且 rollback restored（`v26/w4/evidence/w4-20261205T203321Z-59514x324000/catalog.json:2-3,2147,2810-2812,6623,6637`）。
- **并发/锁/逆账本 spike 证据完整到本次 gate 要求的调度**：W4-02 各 required schedule 达 COMMIT/ROLLBACK 10 valid 或指定 one-shot；W4-03 覆盖 23 个 deterministic constructs 加 inverse race（`summary.json:28-141`；matrix `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md:57-73`）。inverse-error COMMIT/ROLLBACK 均 10/10 valid、0 invalid、0 infra、complete（`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md:144-153`）。
- **handoff 声明的 supported spike invariants 只有四项**：`write_surface_closed_in_spike`、`authority_row_lock_controlled_wait_edges`、`seq_desc_positional_inverse_prefix`、`exact_consumed_retry_and_corrupt_stop`（`v26/w4/handoff/w4-to-w5.json:725-730`；生成逻辑 `v26/w4/run_checks.py:175-180`）。
- **green handoff shape 作为机器交接物存在**：`gate_result="pass_green_spike_only"`、`run_id`、summary hash、authorization boundary、 forbidden dependencies、2 个 sealed rosters（roster lengths `[3,2]`）均已写出（`v26/w4/handoff/w4-to-w5.json:26,38-47,628-650,724-734`；index hash `:243-245`）。`run_checks.py` 对 green shape 的硬检查只是 `gate_result` 正确、`sealed_rosters` 非空且有 adjudication notes（`v26/w4/run_checks.py:413-419`）；因此 **2 是当前实例事实，不是合同要求的通用魔法数**。

#### 1.2 不能证明 / 不授权

- **不能证明生产实现、生产启用、生产 schema/API、生产角色/GRANT/RLS、生产 authority scope 或合同升版。** W4 计划事前明确不授权这些（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:34-44`），README/closeout 在 green 后重复同样边界（`v26/w4/README.md:3,7-9,35`；`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md:15-17`）。
- **不能证明完整 P3。** 总计划把 P3 分给 W4+W5、W7 联合复核（`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:24-28`）；W5 是“teardown 调逆回放 + 所有权校验 + A→B→C 反例”（`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:169-173`）。W4 green 只是 P3 前半的 spike 证据，不是逆回放/退役后半。
- **不能证明完整 `RetirementTx`、`CompensationSpan` control/settle/reconcile、A→B→C、最终 L-Unload/close、owner repair/isolation/degraded close、retention/GC、完整普通观察隔离、PinC/relied guard、多 scope 矩阵或跨 attempt reconcile。** 这些在计划 §13 和 closeout missing 表中保持开放（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:493-512`；`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md:130-142`；ledger 汇总 `docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:58-60`）。
- **不能证明字面“成功 runtime holder × seal scanner 直接重叠”。** append/intent 的 pass 是 Oracle-adjudicated drain-chain 替代合同下的 pass：runtime holder → `w4ep_transition_unloading` drain → seal；`W4-MISS-17/18` 仍开放（`docs/reviews/v26-w4-conformance-matrix-2026-12-05.md:44-55`；handoff rationale `v26/w4/handoff/w4-to-w5.json:2-17`）。
- **不能把 fixture-injected intent scan rows 当成 runtime lifecycle writes。** handoff 明确 fixture evidence boundary；claimed/dispatched/unknown acquisition states 是 fixture-injected scan-matrix facts，因为 spike 没有对应 runtime lifecycle transition writer（`v26/w4/handoff/w4-to-w5.json:2-8`）。
- **不能证明 PostgreSQL row-lock holder/mode 的一般可见性**；本 spike 只证 controlled waiting edge（`v26/w4/evidence/w4-20261205T203321Z-59514x324000/W4-02/000001.json:27485-27492`）。
- **不能把 `post_commit_observer_exact` 当作独立逐项投影比较证据。** 它只证明 projection shape 存在且 schedule semantics pass；expected/unexpected rows、owner、status、identity、roster、seal flag 的独立比较未实现（DEV-W4-33，`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:43`；matrix scope note `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md:55`）。
- **不能证明完整 lifecycle 形状。** handoff surrogate coverage 明确 `authority_free_invoke_inverse_write` 不是 lifecycle/progress coverage，`transition_unloading` 只是 minimal Active→Unloading（`v26/w4/handoff/w4-to-w5.json:731-734`；计划 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:158-166`）。
- **不能证明 handoff 已按计划 §14 的字面嵌套 schema 完整自检。** 当前 green shape check 是弱检查；`fixture_id/prefix_points/corrupt_variants/effect_version` 等差异未被验证或裁决（计划 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:518-542`；实现检查 `v26/w4/run_checks.py:413-419`；实际 roster `v26/w4/handoff/w4-to-w5.json:650-723`）。
- **不自动授权 W5。** final closeout 明说“不启动 W5”，W5 是否可启动只能按 handoff 与 owner 后续书面授权裁定（`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md:17,214-216`；ledger DEV-W4-45 `docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:55`）。

### 2. 生产批准条件矩阵（调查综合；仓库无单一现成矩阵）

| 条件 | 当前证据 | 缺口 | 达到方式 | 责任层 |
|---|---|---|---|---|
| C1. spike 可行性证据链完整且诚实 | W4 当前 green spike-only，但 W4→W5 handoff 的字面嵌套 schema fidelity 仍有未裁决缺口（见 §4.1） | W5/W6/W7/W8 未完成；W4 只是 P3 前半；当前 handoff 是否完全满足计划 §14 仍 `missing` | 先裁定/修补或正式补充 W4→W5 handoff 再启动 W5；W6 可按排程独立并行，W7/W8 再等依赖链 | spike |
| C2. 交易合同语义权威完成版本化 | Q-new 8 项已 `owner-decided`，但明确不是 `merged-in-design`/`contract-updated`/`retired`（`v26/contracts/transaction-boundary-v1-q-new.md:20-31`）；addendum 是精确 overlay、不定义物理 schema（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:3-5,21-25`） | 完整 v1 合并、digest、roadmap §9 级联、受影响 plan 标注未完成 | owner/design 完成合同合并；下游引用 v0+addendum 组合直到合并 | owner + 正式版设计 |
| C3. 生产 composition-plane physical schema / migration | 无生产证据；spike schema 明确不可继承（W4-MISS-01，`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:497`） | 物理表/列/命名/migration 全缺 | 正式版重新设计并机检 | 正式版 |
| C4. 生产 `CordisTxOwner` 角色、GRANT/RLS、owner authorization carrier | W4 仅有 scratch roles；v1 开放面逻辑上仅受信 host/pump（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:82-87`） | 物理角色、授权载体、RLS/GRANT 证据缺（W4-MISS-02） | 正式版实现+负例/旁路机检；owner 批准授权模型 | 正式版 + owner |
| C5. 生产 authority scope / multi-scope 模型 | W4 固定 `w4-spike-cordis` singleton scope（`v26/w4/handoff/w4-to-w5.json:18-25`） | 生产取值域、多 scope 模型缺（W4-MISS-03） | 正式版设计并在多 scope 矩阵实测 | 正式版 |
| C6. 生产写面封闭、权威行锁与失败子边界机制 | spike catalog/manifest 闭合、controlled wait edges pass；本条只证明特定 lock-retention case | 只适用 spike schema/roles/schedules；一般 row-lock visibility 未证，PL/pgSQL exception/compensation boundary 的一般等价也未证（W4-MISS-04/05，计划 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:500-501`） | 正式版生产 schema 上重建 scanner、negative probes、并发矩阵和失败边界矩阵 | 正式版；spike 提供方法 |
| C7. 完整退役与逆回放 | W4 只有 inverse-consumption primitive，完整 RetirementTx/A→B→C/final L-Unload 是 W4-MISS-09（`v26/w4/evidence/w4-20261205T203321Z-59514x324000/W4-03/000001.json:3538-3545`） | W5 核心证据未产生 | W5 spike 先验证；正式版再生产化 | spike W5 → 正式版 |
| C8. 外部/provider/process CompensationSpan control/settle/reconcile 与跨 attempt identity | W4-MISS-08/16 emitted（`W4-03/000001.json:3529-3536,3547-3554`）；TB4.15/OD-Z5-8 有保守语义（`v26/contracts/transaction-boundary-v1.md:451`；`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:120-128`） | 物理实现、对端条件执行证据、reconcile、owner repair 链全缺 | W5/W8 spike 状态机与证据；正式版接入真实外部域；owner 裁决 repair/isolation 证据格式 | spike + 正式版 + owner |
| C9. `inverse_failed` repair、`compensated_unknown`、degraded close、`isolated_lost_intent` | 语义已 owner-decided：禁跳过/自动重试，沿原身份 repair，降级须可审计；失联 intent 只能在 owner 授权和可靠负证据/隔离证据下核销（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:60-70,110-118`） | W4-MISS-06/07；物理授权载体、late-settle fence、证据格式、degraded terminal 未实现（计划 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:502-503`） | owner 明确授权载体；正式版实现 append-only receipt/fence 链；W5/W8 spike 可先测阻塞与不自动恢复 | owner + 正式版，spike 辅助 |
| C10. 观测域隔离 / 普通读者不可依赖部分补偿前缀 | W4 只证 `w4public.episode_status` spike projection；W4-MISS-10/15 emitted（`v26/w4/evidence/w4-20261205T203321Z-59514x324000/W4-04/000001.json:60-77`） | 所有普通 SQL/组件读者、`effect_target` 部分恢复状态的生产隔离缺 | W5 lane C 对抗验证；正式版物理读面隔离。若普通读者能依赖前缀，按 OD-Z5-3.2 停下回设计/owner（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:72-80`） | spike W5 + 正式版 + owner（冲突时） |
| C11. PinC/relied guard、AdmissionState、StepCheckpoint、CAD lease/release | W4 未物理绑定，明确归 W5/W7（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:146-147`）；handoff 禁止把 `pinc_relied_guard` 当已证依赖（`v26/w4/handoff/w4-to-w5.json:38-46`） | W5/W7 所需最小绑定与生产完整控制面均缺 | W5/W7 spike 绑定最小证据；正式版完整设计 | spike + 正式版 |
| C12. retention/archive/tombstone/GC | owner decisions 给出原则：窗口内/债务未决禁 GC，窗口外需权威锁下可核验 archive/tombstone（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:100-108`） | 具体窗口、字节格式、GC authority、扫描合同未定（同文件 `:145-149`） | owner/design 补齐；正式版实现并验证 | owner + 正式版 |
| C13. 多 fiber/episode/authority 并发矩阵 | W4 单 scope/受控 episode；W4-MISS-14 在计划登记（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:510`） | 生产规模并发证据缺 | W7/W8 或正式版扩展矩阵 | spike 后续 + 正式版 |
| C14. L0/L1/L2/L3/L4 集成接缝与迁移 | integration debt D1–D5 全部仍是“正式版必须回答”的问题（`v26/integration-debt.md:14-85`）；W4 追加状态仍写 red，需后续修正/增补 | 无一关闭；正式版立项第一份文档应逐条回应（同文件 `:100-104`） | 正式版设计文档逐条回应并关闭 | 正式版 + owner |
| C15. 生产启用批准 | 没有任何文档把 spike green 等同生产批准；exploratory 代码身份明确不是生产代码/不构成 C1 实现批准（`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:57-63`） | 生产验收标准、实现、迁移、owner sign-off 全缺 | 正式版完成设计/实现/gates 后由 owner 批准 | owner |

### 3. 9 个 emitted open missing 的 identity、语义与阻塞属性

结论先行：**没有一个 emitted missing 本身是 W5 的机器启动前置 blocker；其中若干正是 W5 要回答的对象。按生产批准看，06/08/09/10/15/16 是明确生产阻塞；04 是生产保证/观测能力债务而非已知功能 blocker；17/18 是 spike 证据边界加上 owner/design 条件性语义问题，不能简单说“只是 spike 限制”。** 注意：§4.1 的 handoff 嵌套 schema fidelity 差异是另一个非 cell 形机器输入问题，不在此处的 9 个 emitted missing 内。

本节表中 `W4-02/000001.json`、`W4-03/000001.json`、`W4-04/000001.json` 均指 `v26/w4/evidence/w4-20261205T203321Z-59514x324000/` 下对应文件；`owner decisions` 指 `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md`。

| ID / cell identity | 机器证据 | 语义 | 阻塞分类与理由 |
|---|---|---|---|
| W4-MISS-04 / `postgresql_row_lock_holder_mode_general_visibility` | `W4-02/000001.json:27485-27492`，jq path `.cells[] \| select(.preauthorized_missing_id=="W4-MISS-04")` | PostgreSQL 18.4 row-lock holder/mode 的一般可见性未证；只证 controlled waiting edge。计划原文 `:500` | **生产保证债务 / 条件性生产阻塞**。不阻塞 W5；正式版若依赖通用 lock introspection 必须补测或重新设计证据标准。不能说生产锁机制失效。 |
| W4-MISS-06 / `compensated_unknown_degraded_terminal_unlock` | `W4-03/000001.json:3520-3527` | `compensated_unknown` owner 授权、安全清偿/隔离证据格式、degraded terminal 解锁未实现。OD-Z5-2 只给语义，不给物理载体（owner decisions `:62-70`） | **生产阻塞**。final close/degraded recovery 不能批准；W5 可启动并验证“不自动跳过/重试/伪装 consumed”和审计分离，但不能假装 owner repair 已有。 |
| W4-MISS-08 / `external_compensation_span` | `W4-03/000001.json:3529-3536`；handoff rationale `v26/w4/handoff/w4-to-w5.json:5` | 外部/provider/process inverse CompensationSpan control/settle/reconcile、对端条件执行证据、完整 acquisition intent lifecycle 未实现；claimed/dispatched/unknown 只能 fixture-inject | **生产阻塞；W5/W8 scope**。不是 W5 启动 blocker，因为 W5 正应新增/复核该状态机；但生产批准必须有真实控制/settle/reconcile 与证据。 |
| W4-MISS-09 / `complete_retirement_tx` | `W4-03/000001.json:3538-3545` | 完整 RetirementTx、A→B→C stale-inverse 反例、最终 L-Unload/close 未实现；计划说“W5 必答”（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:505`） | **生产阻塞；W5 核心目标**。不阻塞 W5 启动，反而是启动 W5 的主要理由。 |
| W4-MISS-10 / `production_observation_isolation_applicability` | `W4-04/000001.json:60-68` | production observation isolation across all ordinary readers/components 未关闭；W4 只测 spike projection | **生产阻塞；W5 部分 scope**。W5 lane C 必须对抗普通/权威读者；完整生产隔离仍归正式版。 |
| W4-MISS-15 / `production_effect_target_visibility_isolation` | `W4-04/000001.json:69-77` | `effect_target` 部分恢复状态对所有普通 SQL/组件读者的生产可见性隔离未关闭；计划说 W5 必须复核（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:511`） | **生产阻塞且直接卡在 OD-Z5-3 refinement 门槛**。若普通读者能依赖部分前缀，逐逆 RetirementTx refinement 不得宣称精确（owner decisions `:72-80`）。 |
| W4-MISS-16 / `compensation_cross_attempt_reconcile` | `W4-03/000001.json:3547-3554` | compensation intent 跨 attempt retry、settle unknown reconcile、owner repair/reconcile 完整身份链未关闭 | **生产阻塞；W5/W8 scope**。TB4.15 与 OD-GEN/OD-Z5-8 禁止 unknown 自动重试/跳过后缀（`v26/contracts/transaction-boundary-v1.md:451`；owner decisions `:42-48,120-128`）。 |
| W4-MISS-17 / `append_successful_holder_seal_scan_direct_overlap` | `W4-02/000001.json:27494-27501`；handoff rationale `v26/w4/handoff/w4-to-w5.json:6` | append 方向字面“成功 runtime holder × seal scanner 直接重叠”在 Active-only append admission 与 locked-Unloading seal admission 下不可形成；spike 用真实 append→drain→seal 链替代 | **spike 证据边界 + owner/design 条件性生产阻塞**。若正式合同接受 drain/admission 语义，这不是实现 blocker；若字面 direct overlap 仍是需求，则是生产语义 blocker。当前不能声称已证 direct overlap。 |
| W4-MISS-18 / `intent_successful_holder_seal_scan_direct_overlap` | `W4-02/000001.json:27503-27510`；handoff rationale `:7` | intent 方向同类字面直接重叠未闭合；fixture-injected scan evidence 不冒充 runtime-produced overlap | 同 MISS-17，但额外叠加 acquisition runtime writer 缺失。**条件性语义 blocker + spike fixture 边界**；完整 acquisition lifecycle 已由 MISS-08 构成生产阻塞。 |

### 4. W5 启动的精确机器条件与文档条件

#### 4.1 机器条件

仓库中**没有独立的 `w5-start` machine predicate**。直接写明的依赖只有两类：W5 blocked 的原因是缺 W4 green handoff 与 sealed rosters（`v26/designs/feasibility-verdict-2026-12-05.md:53-56`），以及 W5 Deep Plan 要消费 W4 证据/语义输入（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:63`）。因此下表是从 W4 green 定义、handoff schema 与 final run facts 重构的启动输入检查，不应误称为仓库已冻结的完整 W5 启动机。

**明确写在修复计划中的 green 条件**是：exit code 0、stdout `RESULT PASS`、summary pass、无 evidence-write errors、summary/handoff/log/index 全部写出、green handoff shape 成立（`docs/plans/v26-w4-infra-repair-plan-2026-12-06.md:278-292`）。handoff shape 的机器检查为 `gate_result=="pass_green_spike_only"`、`sealed_rosters` 非空、有 adjudication notes（`v26/w4/run_checks.py:413-419`）。计划 §14 还要求 handoff schema 包含 run id、summary hash、authority model、write-surface/entrypoint digests、outcome write sets、lock-tier evidence、obligation classes、surrogate coverage、supported invariants、sealed rosters、identity fields、forbidden dependencies、preauthorized missing、authorization boundary（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:516-555`）。

这里必须拆成两层：**implemented weak green shape** 已满足；**计划 §14 字面嵌套 schema fidelity** 未裁决。逐字段 diff 见 §0.5：roster 缺 `fixture_id/prefix_points/corrupt_variants`，roster row 缺 `effect_version`，lock status/evidence_ref 词汇和类型也与示例不一致。该差异不否定 W4 semantic cells 的实测结果，但意味着“handoff 可作为 W5 自包含机器输入”的强度不能只看 `gate_result`；在 owner/Oracle 或 W5 Deep Plan 明确解释前记 `missing`。

以下表中 `summary.json`、`index.json`、`harness-log.json` 均指 `v26/w4/evidence/w4-20261205T203321Z-59514x324000/` 下同名文件；`handoff` 指 `v26/w4/handoff/w4-to-w5.json`。对当前候选输入，机器条件状态为：

| 条件 | 当前状态 | 证据 |
|---|---|---|
| 指定 authoritative run 存在且 result pass | satisfied | `summary.json:35296-35299`；`index.json:248-249` |
| exit 0 / stdout `RESULT PASS` | satisfied（文档链记录；本调查未重跑） | `v26/w4/README.md:19-24`；closeout `:97-108` |
| fail/unexpected/schema/evidence/infra 错误为零 | satisfied | `summary.json:156-160,34690,34927,35689,35818-35819` |
| summary/handoff/harness-log/index written | satisfied | `index.json:243-251`；closeout `:155-180` |
| handoff summary hash 与 authoritative summary 一致 | satisfied | `v26/w4/handoff/w4-to-w5.json:724`；README `:105-109` |
| `gate_result=pass_green_spike_only` | satisfied | handoff `:47`；harness-log `.../harness-log.json:679-684` |
| implemented weak green handoff shape | satisfied | `run_checks.py` 实际只检查 gate_result、非空 rosters、adjudication notes（`v26/w4/run_checks.py:413-419`） |
| sealed rosters 非空 | satisfied；当前实例 count=2、lengths `[3,2]` | handoff `:650-723`；closeout `:164-170` |
| documented §14 nested handoff fidelity | **missing / unadjudicated** | 计划字面字段 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:531,535-542`；实际 lock row `v26/w4/handoff/w4-to-w5.json:57-73` 与 rosters `:650-723`；jq paths `.lock_tier_evidence[0].status`、`.sealed_rosters[0] \| keys`、`.sealed_rosters[0].seq_desc_roster[0] \| keys` |
| spike-only boundary / forbidden dependencies 机器可读 | satisfied，且必须保留为限制 | handoff `:26,38-46` |
| run-scoped immutable handoff provenance | **limitation** | 当前 handoff 是 singleton overwritten path；DEV-W4-35 仍开放（`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:45`）。W5 必须 pin hash/run id，不能把 mutable path 当长期不可变输入。 |

`forbidden_dependencies` 的正确读法是**输入信任边界**，不是“W5 不得研究这些主题”。同一计划明确说 W5 必须新增/复核完整 `RetirementTx`、`CompensationSpan` control/settle/reconcile、跨 attempt retry/reconcile、PinC/relied guard、观察隔离与 owner repair/isolation/degraded close（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:552-554`）。因此 W5 可以把这些作为自己的工作对象，但不得把它们当作 W4 已经证明的可依赖前提。

#### 4.2 文档条件

1. **先有 Deep Plan，后有代码。** 总计划规定每步固定为 Deep Plan → Orchestrate → Gate → Commit，Deep Plan 必须先回答命题/反证向量/不授权边界（`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:69-83`）。schedule 同样固定该顺序（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:9-21`）。
2. **W5 Deep Plan 输入已指定**：W4 证据 + transaction-boundary TB4.7–TB4.14 + OD-Z5-2/3 + W1 §3.4.2/§3.7 W5；lanes 为 A 退役事务、B A→B→C 反例夹具、C 观察隔离；gate 要点是 A→B→C 全拦截、退役不损毁新版本、部分补偿前缀不可被普通读者依赖（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:63`）。
3. **W5 Deep Plan 必须回答 W1 的四个问题**：权威 A→B→C 反例及 effect/version/domain/pin/episode 映射；目标锁序和失败行；每次消费/最终关闭如何重读 seal/guard/relied/ledger 以及普通读面如何证明看不到可依赖部分前缀；如何证明失败逆未自动跳过/重试/伪装 consumed 且降级证据分开可审计（`docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:284-289`）。W5-01 与原反例的完整输入/覆盖对照当前仍是 `missing`（同文件 `:195-205`）。
4. **当前没有 post-green 的 affirmative W5 启动授权；原宽授权是否仍足够是 `missing`。** 最新 W4 iterate 授权明确“不允许启动 W5”（`docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md:21-29`）；infra plan 明确 green 后“不得启动 W5”（`docs/plans/v26-w4-infra-repair-plan-2026-12-06.md:286`）；final closeout 与 ledger 要求 owner 后续书面授权裁定（closeout `:17,214-216`；ledger `:55`）。另一方面，原 schedule 的宽授权是否只被这些文本暂时 suspend、还是 green 后自动恢复，仓库没有 owner 解释；这正是必须书面澄清的授权问题。
5. **是否需要 owner 再批准 W5 Deep Plan 本身：仓库文档没有独立明说。** 原 schedule 记载 owner 已授权自主执行且 Oracle 替代 owner 裁决（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:3,23-37`），但该授权经历 W9 rejection 与后续窄化 repair authorization 后是否自动恢复，是当前 `missing` 的授权解释问题，必须由 owner 书面澄清。不能由 investigator 或 Oracle 越权补齐。
6. **收尾文档条件**（若 W5 真正实施）：README、conformance matrix、deviation ledger、machine handoff/evidence 更新；每条证据带不授权边界（`docs/plans/v26-exploratory-validation-plan-2026-12-05.md:85-100`）。

### 5. W5 能否在 W4 green 后立即开始

**不能立即开始 Orchestrate/代码。W5 Deep Plan 是否可立即开始也不是单纯机器推论：当前文档链不能证明存在 post-green affirmative authority；因此 investigator 结论不是“owner definitively 禁止 W5”，而是“未被可核验地授权，agent 不应自行启动，需 owner 书面澄清”。** 精确分层如下：

- **机器依赖层面：核心 green 事实已满足，但完整机器输入未完全闭合。** W4 green handoff 与 sealed rosters 存在，正是旧 rejection verdict 所说的缺失条件（`v26/designs/feasibility-verdict-2026-12-05.md:51-56`），这一点已改变；但计划 §14 字面嵌套 schema fidelity 仍 `missing/unadjudicated`，所以不能无修饰地宣称全部机器条件已满足。
- **文档/授权层面：未决。** 最新修复授权与计划把 W5 排除在 repair cycle 外，closeout 明确要求 owner 后续书面授权；旧 schedule 的“owner 已授权自主执行”是否足以在 W4 green 后自动恢复，是 `missing` 的授权解释。若 owner 确认原授权仍有效，则不需要一份新的 scope approval；若 owner 认为 repair-cycle 禁令已取代/中断原授权，则需要新授权。agent 不能自行选择前者。
- **即便 owner 书面确认原自主授权仍有效，下一步也只能是 W5 Deep Plan，不是 Orchestrate。** 这是总计划和 schedule 的硬顺序。
- **不需要等待生产缺口全部关闭。** W5 本身就是为了补 P3 后半 spike 证据；把生产 schema、正式版 integration debt、retention/GC 等全关闭作为 W5 前置会把探索顺序倒置。

### 6. 最小启动路径与不应等待的生产项

#### 6.1 最小启动路径

1. **owner 书面 launch decision**：明确是否恢复/重申原 W3–W9 自主授权，或发出新的 W5 授权；至少写明 W5 是 spike-grade、允许先 Deep Plan、禁止生产范围扩张、是否要求 Deep Plan 后再获 owner 放行。该文件应显式 supersede stale “W4 red/W5 blocked/W9 rejection path” 状态描述，并裁定当前 handoff 嵌套 schema 差异是可接受示例偏差、可由 W5 Deep Plan 补充派生，还是必须先授权修复/重跑 W4 handoff。
2. **冻结输入 provenance**：在 W5 launch/plan 中记录 authoritative run id、summary hash、handoff hash、handoff sealed roster facts；承认 singleton handoff limitation，后续不得因重跑覆盖而丢失输入含义。若 §14 字段被裁定必需，则先补 handoff contract；若被裁定可选/可派生，则在 Deep Plan 中给出从 run evidence 派生 `effect_version/prefix/corrupt` 信息的精确映射，不把缺失字段当作已存在于 handoff。
3. **编写 W5 Deep Plan（只读输入，不写代码）**：使用 schedule 指定输入；回答 W1 四问；逐项映射 W5-01/02/03 向量；列出 W4 handoff 可复用项与 forbidden dependencies；对 9 个 emitted missing 给出“关闭/部分验证/保持 missing/升级 owner”的处置矩阵；明确 direct-overlap 语义是否需 Oracle/owner 裁决。
4. **必要时按 schedule Oracle 裁决**：仅在计划约束冲突、两种生产语义取舍、连续两轮语义红或总计划需修订时调用；Oracle 不替代实测（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:23-37`）。
5. **Deep Plan 完成后再 Orchestrate**：lanes A/B/C 按 schedule 分工，路径独占；不得修改 contracts/designs 迁就实现。
6. **W5 gate 与收尾**：run_checks exit 0、conformance matrix、deviation ledger、README、机器证据；再按仓库纪律提交/推送（若 owner 当时规则允许）。

#### 6.2 不应等待的生产项

- 生产 physical schema/migration、生产 `CordisTxOwner`/GRANT/RLS、生产 authority scope 域（W4-MISS-01/02/03）——正式版任务。
- 完整合同合并/digest/roadmap §9 级联——需要推进，但 W5 spike 可继续引用“v0-draft + owner-decision addendum”组合，不能等合并才探索。
- retention window、archive/tombstone 字节格式、GC authority——owner/formal backlog；W5 只需不伪造清理语义。
- 完整 owner repair/isolation/degraded close 生产载体——W5 可验证阻塞/审计边界，不能要求先生产化。
- 真实 provider/process 外部结算与外部 IO 集成——W5/W8 可先做 spike 状态机/证据形状；真实外部域与生产集成归正式版。
- 多 fiber/episode/authority scope 全矩阵、所有生产读者/组件隔离、D1–D5 integration debt 回答——后续 W7/W8/正式版。
- 字面 direct overlap 的“证明”本身——W5 不应把 MISS-17/18 当成必须先修复的代码 bug；正确动作是保持语义边界并按需要裁决。
- W6 不必等待 W5；schedule 明确 W6 可与 W5 并行（`docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:50`）。

### 7. 带 open items 启动 W5 的风险与控制

| 风险 | 为什么真实 | 控制 |
|---|---|---|
| 把 green spike-only 洗钱成生产批准 | 文档反复警告不是生产批准 | 每个 W5 artifact 延续 `spike_only_not_production`；boundary_text 逐项写“不授权什么”；closeout 单独列生产缺口。 |
| missing 被 green 静默关闭 | final green 仍有 9 emitted missing，ledger 明确不关闭/不收窄（`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:54,58-60`） | W5 Deep Plan 建 missing disposition 表；任何关闭必须对应新证据，不能引用 W4 pass。 |
| handoff 18 项注册表被误读为 18 个 emitted failures | handoff 写完整 registry，summary 才是 emitted 9 | W5 输入说明字段语义；机器 consumer 若需要 emitted list，应读 summary `.preauthorized_missing` 或固定注册表语义。 |
| mutable singleton handoff 被后续重跑覆盖 | DEV-W4-35 仍开放 | launch 时 pin hash/run id；W5 使用 run-scoped copy/引用；正式版改 immutable/append-only。 |
| handoff 字面 schema 与实际嵌套内容不一致 | 计划 §14 示例要求/暗示的 `fixture_id/prefix_points/corrupt_variants/effect_version` 等未出现在实际 rosters，且无 deviation/裁决 | launch decision 先裁定是示例偏差、可派生补充还是 contract defect；W5 consumer 校验完整字段或显式派生映射，不得只检查 `gate_result`。 |
| 双 inverse deterministic producer 漂移 | DEV-W4-19 开放（`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md:29`） | W5 前指定单一权威 producer 或显式复用关系；跨实现差异即 missing/fail，不挑选有利输出。 |
| post-commit observer 被误认为独立完整 comparator | DEV-W4-33 开放 | W5 实做 expected/unexpected rows、owner/status/identity/roster/seal 独立比较，或把该维度保持 missing。 |
| drain-chain 替代证据被当成 direct overlap | MISS-17/18 explicitly open | 证据措辞固定为 adjudicated drain-chain；若 W5 需要 direct overlap，先 owner/Oracle 裁决合同语义。 |
| fixture-injected acquisition rows 被当成 runtime lifecycle | handoff 明确 evidence boundary | 保持 `evidence_origin` schema 级区分；runtime-produced 与 fixture-injected 不合并计数。 |
| 观测域隔离假阳性使逐逆 refinement 无效 | OD-Z5-3.2 要求普通读者不能读到并依赖部分前缀，否则停下回设计/owner | W5 lane C 做普通读者对抗采样；任何泄漏直接 fail，不改名通关。 |
| unknown/compensation 被自动重试或跳过 | OD-GEN/TB4.15/OD-Z5-8 均禁止 | W5 gate 必须有 zero new dispatch/zero new effect 证据；unknown 只能 reconcile/owner repair/可靠负证据/隔离。 |
| 外部 IO 被放进数据库事务 | TB 与仓库不变量禁止 | CompensationSpan 的外部执行只能事务外；settle/reconcile 仅在锁内投影已提交证据。 |
| owner-decision addendum 未合并且证据 partial | addendum 自己声明单详细 lane、未合并（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:7-25,145-149`） | W5 引用组合合同；发现冲突即停，不修 contracts；launch decision 可要求 owner 确认语义优先级。 |
| A→B→C 原反例覆盖不足 | W1 明确完整输入与覆盖对照当前 missing | Deep Plan 必须先映射权威反例；无法映射则对应 gate missing，不得用自制弱反例冒充。 |
| 授权状态混乱导致返工或越权 | 旧 schedule 宽授权、新 repair 授权窄、closeout 要求后续书面授权 | owner 书面 launch decision 是第一交付物；investigator/Oracle 不得自行解释恢复。 |

### 8. 仍需 owner/Oracle 综合的问题

1. **授权解释（owner）**：原 W3–W9 自主授权在 W4 red→W9 rejection→owner narrow repair authorization→green spike-only 后是否自动恢复？若恢复，是否覆盖 W5 Deep Plan 和后续 Orchestrate，还是只覆盖 Deep Plan？当前标记 `missing`。
2. **语义裁决（owner 或 owner-delegated Oracle）**：正式合同是否接受 Active/unsealed admission + drain-chain 作为正确退役/seal 语义，还是仍要求字面 direct successful holder × seal scanner overlap？这决定 MISS-17/18 是永久证据边界还是生产 blocker。
3. **观测域隔离的物理设计门槛（正式版/owner）**：W5 spike 可测普通/权威读面，但若物理 schema 无法隔离 `effect_target` 部分恢复状态，OD-Z5-3 refinement 不能宣称精确；是否需要在 W5 Deep Plan 中强制最小生产形状建议，还是只记录 spike evidence，需 owner/正式版裁定。
4. **W5 对 CompensationSpan 的最小范围**：W5 是否必须覆盖外部/provider/process settle/reconcile 的 spike 状态机，还是只做数据库内 control/projection 并把真实外部证据留 W8/正式版？现有文档说 W5“必须新增/复核完整 CompensationSpan control/settle/reconcile”（`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:552-555`），但精确切片尚需 Deep Plan。
5. **handoff schema fidelity（owner/Oracle + spike harness owner）**：计划 §14 的嵌套示例到底是严格 schema 还是说明性 shape？若严格，当前 handoff 是否构成需要 authorized repair/rerun 的 contract defect；若可派生，W5 Deep Plan 应以哪些 evidence jq paths 补出 `effect_version/prefix_points/corrupt_variants`？当前标记 `missing`。


## Oracle Reconciliation

**Oracle reconciliation**：两条 Oracle lane（`claude-opus-5-5`、`gpt-6.2-sol`）均完成；无失败 lane。下表只登记会影响结论的 material claims；行号证据已由 investigator 或本调查抽查。

| Material claim | 来源 lane | 核验证据 | disposition |
|---|---|---|---|
| W4 green 是真实 final gate，但只证明 spike 边界内的 harness/evidence 闭合，不证明生产实现、生产语义、生产启用或 W5 授权 | 两 lane | closeout `docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md:7-17`；README `v26/w4/README.md:3,7-9,35` | accepted |
| handoff 的 18 项 `preauthorized_missing` 是完整 registry；summary 的 9 项才是 final run emitted missing | 两 lane | `v26/w4/run_checks.py:208`；`v26/w4/harness/matrix.py:53-72`；`summary.json:35284-35299` | accepted |
| handoff §14 嵌套字段差异不是已证严格 contract defect，也不是已获接受的弱实现；应标 `missing-unadjudicated` | 两 lane | 计划示例 `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md:518-542`；弱检查 `v26/w4/run_checks.py:413-419`；ledger 无对应 deviation | accepted |
| 已文档化的核心机器输入事实（green handoff、非空 sealed rosters）已存在，但没有完整 `w5-start` machine predicate，不能宣称全部机器条件闭合 | 两 lane | verdict `v26/designs/feasibility-verdict-2026-12-05.md:53-56`；schedule `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:63`；handoff/summary/index | accepted |
| 原 W3–W9 宽授权不能因 green 自动恢复；也不能反证 owner 永久禁止 W5。授权状态是 owner 必须回答的 `missing` | 两 lane | schedule 授权原文 `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md:3`；iterate 授权边界 `docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md:21-29`；closeout `:17,214-216`；ledger DEV-W4-45 | accepted |
| “不允许启动 W5”在 iterate 授权文档中属于记录者整理的边界，而非 owner 引号原话；但作为最新书面边界仍不能被 agent 越过 | lane 1 明确提出；lane 2 实质一致 | `docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md:7,21-29` | accepted |
| 9 个 emitted missing 中 06/08/09/10/15/16 是生产启用前缺口；04 主要是证据方法限制；17/18 主要是 spike direct-overlap 证据边界加条件性语义问题 | 两 lane | conformance matrix `docs/reviews/v26-w4-conformance-matrix-2026-12-05.md:154-166`；owner decisions OD-Z5-2/3/8；pair findings §3 | accepted |
| “最关键单项 blocker”应如何选：lane 1 强调合同/物理绑定，lane 2 强调 observation isolation 是 refinement 技术门槛 | lane 分歧 | OD §13 明确物理载体/隔离/retention 未合并未证明（`v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:145-149`）；OD-Z5-3.2 明确隔离为 refinement 启用门槛（同文件 `:72-80`） | unresolved as a single-item formulation；本报告按层拆分接受两者：根依赖是合同/物理绑定，最高风险技术门槛是 observation isolation |
| 最小路径必须始于 owner 书面 launch decision，然后冻结 W4 provenance、写 W5 Deep Plan，获授权后才 Orchestrate | 两 lane | exploratory plan 两步法 `docs/plans/v26-exploratory-validation-plan-2026-12-05.md:69-83`；closeout/ledger owner-authorization 要求 | accepted |
| integration debt 的 W4 red 状态是历史文字；D1–D5 接缝仍开放且不因 W4 green 关闭 | 两 lane | `v26/integration-debt.md:14-85,89-104` | accepted |


## Investigation Log

### Phase 1 - 仓库状态与边界确认

**Hypothesis:** 本调查可以完全基于仓库内权威文档与机器可读 handoff/evidence 完成。

**Findings:** 已确认当前分支 `main`、HEAD `5a4be03e4b1f52b9f60a66b685d2aef40a5e200a`。工作区存在与本调查无关的未提交改动；本调查未触碰这些文件。唯一写入对象为本报告。

**Evidence:** `git rev-parse HEAD` 输出 `5a4be03e4b1f52b9f60a66b685d2aef40a5e200a`；`git branch --show-current` 输出 `main`。

**Conclusion:** Confirmed。

### Phase 2 - context_builder 路由阻塞与替代取证

**Hypothesis:** `context_builder` 可用于自动扩展相关文件上下文。

**Findings:** `context_builder` 两次调用均在 discovery 结束后返回 `Context Builder discovery finished without its MCP route`；`workspace_context` 在当前 independent Agent session route 下也不受支持。该失败是工具路由/绑定阻塞，不是仓库内容证据。已改为手工将用户指定的权威文档与 pair 新发现的证据切片加入 selection，并派 pair investigator 直接取证。

**Evidence:** RepoPrompt MCP 工具返回错误文本；最终 selection 包含必读文档、W4 evidence slices、run/check/matrix 相关 slices、iterate authorization、infra-repair plan、q-new 与 W1 slices。

**Conclusion:** 工具路径 Eliminated；内容调查继续，不将工具阻塞解释为实质缺口。

### Phase 3 - pair investigator 取证

**Hypothesis:** W4 green 的机器事实、9 个 emitted missing、handoff schema 形状和 W5 授权链可以从仓库文档与 evidence 精确还原。

**Findings:** pair 确认 final run、counts、hash、write chain、handoff green shape、五 case pass；区分 handoff 18 项 registry 与 summary 9 项 emitted missing；发现计划 §14 嵌套 handoff 字段与实际 handoff 不一致且无 deviation/裁决；确认不存在 `docs/plans/v26-w5*`、`docs/reviews/v26-w5*` 或 `v26/w5/`。

**Evidence:** pair findings 已写入本报告 `## Investigator Findings`；本调查抽查了 closeout、iterate authorization、infra plan、W4 plan §14、`run_checks.py`、`matrix.py`、schedule、exploratory plan、W1、OD-Z5-3 与 handoff/summary JSON 关键行。

**Conclusion:** Confirmed，但 handoff schema fidelity 与 W5 授权状态均必须标 `missing/unadjudicated`，不能补写结论。

### Phase 4 - Oracle synthesis 与修正

**Hypothesis:** Oracle 可在显式附件证据上审计 pair findings 的强弱与分歧。

**Findings:** 两条 Oracle lane 完成并实质一致。主要修正：handoff 差异应定 `missing-unadjudicated` 而不是已证 contract defect；`不允许启动 W5` 是最新书面边界但不是 owner 引号原话；“最关键 blocker”不能只选一个，需按层级拆为合同/物理绑定根依赖与 observation isolation 技术 refinement 门槛。

**Evidence:** 见 `## Oracle Reconciliation`。

**Conclusion:** Confirmed；最终报告采用修正后的分层表述。

## Root Cause / Determination

### 1. W4 green 实际证明什么

W4 green 证明的是**这一次 authoritative spike gate 在其显式边界内闭合**：

- run `w4-20261205T203321Z-59514x324000` exit 0 / `RESULT PASS`；`pass=1093/fail=0/missing=9/not_applicable=0`；unexpected missing、schema errors、evidence write errors、top-level infrastructure errors 均为 0；summary/handoff/harness-log/index 写入链闭合（pair findings §1.1；`summary.json:156-160,35284-35299`；`index.json:242-251`）。
- 五个 W4 case 均在各自 spike 合同中 pass；写面封闭、受控行锁/并发调度、23 个 deterministic inverse constructs、exact retry、corrupt stop、初步 spike observation projection 等有实测证据。
- handoff 已生成，`gate_result=pass_green_spike_only`，`summary_sha256` 与 authoritative summary 一致，`sealed_rosters` 非空且当前实例 count=2；它可作为带边界的 W5 候选机器输入。
- 这些结论只覆盖 scratch PostgreSQL 18.4、`w4spike` schema、命名 spike roles、受控 fixture、显式 schedule 与 W4 adjudicated evidence contract。

### 2. W4 green 不能证明什么

它**不能**证明或授权：

- 生产实现、生产启用、生产 schema/API、生产 `CordisTxOwner` 角色/GRANT/RLS、生产 authority scope、合同升版或生产语义验收。
- 完整 P3、完整 RetirementTx、A→B→C、最终 L-Unload/close、完整 CompensationSpan control/settle/reconcile、跨 attempt reconcile、owner repair/isolation/degraded close、retention/GC、PinC/relied guard、多 scope 矩阵、完整普通观察隔离。
- 字面“成功 runtime holder × seal scanner direct overlap”；append/intent 的通过是 adjudicated drain-chain 替代证据，W4-MISS-17/18 仍开放。
- fixture-injected acquisition rows 不是 runtime lifecycle writes；`claimed/dispatched/unknown` 不能冒充 runtime-produced evidence。
- PostgreSQL row-lock holder/mode 的一般可见性、`post_commit_observer_exact` 的独立逐项 comparator、完整 lifecycle shape。
- handoff 已按计划 §14 的字面嵌套 schema 完整自检；该差异仍为 `missing-unadjudicated`。
- W5 自动启动。closeout 明确“不启动 W5”，并要求 handoff 消费方与 owner 后续书面授权裁定。

### 3. 当前最重要判定

1. **W4 当前 gate 状态是 green spike-only。** schedule、feasibility verdict、integration debt 中的 “W4 red / W5 blocked / W9 rejection path” 是历史状态，不再描述当前 W4 gate；但它们并未被正式补写 superseded，文档 hygiene 是 open item。
2. **W5 的机器输入“核心事实已存在”，但“完整机器条件闭合”是 `missing`。** 已文档化的核心依赖是 green handoff 与非空 sealed rosters；当前满足。但没有独立 `w5-start` predicate，且 §14 嵌套 handoff fidelity 未裁决。
3. **W5 启动授权是 owner-level `missing`。** 原 W3–W9 宽授权是否在 W9 rejection 与 narrow repair authorization 后恢复，文档没有说；最新书面边界要求 owner 后续授权。agent 不能自行推断恢复，也不能说 owner 明确永久禁止。
4. **生产批准与 W5 启动是两个层级。** W5 是继续探索/补证的 spike 工作；生产批准需要正式版物理实现、合同归并、所有生产前置证据与 owner sign-off。W5 green 即使未来取得，也仍不是生产批准。


## Production Approval Matrix

仓库没有一份现成的生产批准条件矩阵；以下是对 TB v0-draft + owner-decision addendum、W4 plan/evidence、integration debt 与 exploratory plan 的调查综合。`生产阻塞` 的含义是“在现有合同/语义下生产启用前必须关闭，或经正式合同/owner 显式改变语义与验收口径”，**不表示它阻止 W5 Deep Plan/Orchestrate**。

| 条件 | 当前证据 | 缺口 | 达到方式 | 责任层 |
|---|---|---|---|---|
| 合同语义归并与版本化 | TB v0-draft + 2026-12-05 owner-decision addendum；Q-new 8 项 `owner-decided` | 未 `merged-in-design` / `contract-updated` / `retired`；digest、roadmap §9 级联、受影响 plan 标注未做；addendum 仍是 partial-lane evidence 的精确 overlay | owner/design 完成完整合同合并、digest 与下游引用更新；冲突停下回 owner | owner + 正式版设计 |
| 生产 physical schema / migration | 无；W4 spike schema 明确不可晋升；W4-MISS-01 未 emitted 但仍开放 | 生产表/列/命名/migration、physical lifecycle/inverse/compensation shape 全缺 | 正式版设计并实现，再用 scanner/gate 验证 | 正式版 |
| 生产 `CordisTxOwner` 角色、GRANT/RLS、owner authorization carrier | W4 只有 scratch roles；OD 要求 owner 授权事实可审计持久化 | W4-MISS-02；物理角色、授权载体、权限边界、普通 SQL caller 排除证据缺 | 正式版实现 + 负例/旁路机检；owner 批准授权模型 | 正式版 + owner |
| 生产 authority scope / multi-scope 模型 | W4 singleton scope `w4-spike-cordis` | W4-MISS-03；生产取值域、多 scope 并发矩阵缺 | 正式版设计并实测多 scope | 正式版 |
| 生产写面封闭与权威行锁机制 | W4 spike catalog/manifest 闭合；controlled wait edges pass | 只限 spike schema/roles/schedules；W4-MISS-04 一般 row-lock visibility 未证；W4-MISS-05 PL/pgSQL 边界一般等价未证 | 在生产 schema/roles 上重建 scanner、negative probes、锁/失败边界矩阵；必要时重定义证据标准 | 正式版；spike 提供方法 |
| direct-overlap / drain-chain 验收语义 | W4 采用 Oracle-adjudicated drain-chain；MISS-17/18 仍开放 | owner/正式合同是否接受 drain/admission 语义而非字面 direct overlap：`missing` | owner/delegated Oracle 明确验收口径；W5 Deep Plan 不得擅自当成已证 direct overlap | owner + 正式版设计；spike 提供证据 |
| 完整 RetirementTx、A→B→C、最终 L-Unload/close | W4 只有 inverse primitive 与 minimal transition surrogate；W4-MISS-09 emitted | W5 核心证据未产生；生产实现更未产生 | W5 spike 验证退役/逆回放；正式版再生产化 | spike W5 → 正式版 |
| 普通观察域隔离 / `effect_target` 部分恢复状态隔离 | W4 只证 `w4public.episode_status` spike projection；W4-MISS-10/15 emitted | 所有普通 SQL/组件读者的生产隔离缺；OD-Z5-3.2 将其设为逐逆 refinement 启用门槛 | W5 lane C 对抗验证；正式版物理读面隔离。若不成立，不得宣称 L-Unload 精确 refinement | spike W5 + 正式版 + owner |
| 外部/provider/process CompensationSpan 与跨 attempt reconcile | W4 只覆盖 PLANNED/intake subset；W4-MISS-08/16 emitted | control/settle/reconcile、对端条件执行证据、跨 attempt identity/retry/reconcile、owner repair 链缺；W5 最小切片本身 `missing` | W5 Deep Plan 先裁定 spike 子集；W8/正式版完成真实外部域与 recovery | spike W5/W8 + 正式版 + owner |
| `compensated_unknown`、`inverse_failed` repair、degraded close、`isolated_lost_intent` | OD 给出保守语义；W4 只证缺证据时阻塞/不自动重试 | W4-MISS-06/07；owner 授权载体、safe settlement/isolation 证据格式、late-settle fence、degraded terminal 物理实现缺 | owner 定义授权载体/证据格式；正式版实现 append-only receipt/fence；W5/W8 spike 可先验证阻塞与审计分离 | owner + 正式版，spike 辅助 |
| PinC/relied guard、AdmissionState、StepCheckpoint、CAD lease/release | W4 forbidden dependency；未物理绑定 | W4-MISS-12/13 等计划缺口仍开放 | W5/W7 spike 最小绑定；正式版完整控制面 | spike W5/W7 + 正式版 |
| retention/archive/tombstone/GC | OD 有原则性约束 | 窗口时长、archive 字节格式、GC authority、扫描合同未定（OD §13） | owner/design 补齐；正式版实现并验证 | owner + 正式版 |
| crash/recovery matrix、多 fiber/episode/scope 并发 | W3/W4 不覆盖完整 W8；W4 singleton scope | W8 未执行；生产规模并发证据缺 | W8 spike + 正式版扩展矩阵 | spike W8 + 正式版 |
| L0/L1/L2/L3/L4 integration seams 与迁移 | integration debt D1–D5 全是“正式版必须回答” | 无一关闭；W4 green 不关闭它们 | 正式版立项第一份文档逐条回应；必要时设计迁移双写/双读与审计策略 | 正式版 + owner |
| 生产启用批准 | 无任何文档授予；spike 明确不构成 C1 实现批准或 A 线生产验收 | 生产验收标准、正式实现、迁移、owner sign-off 全缺；批准人/判据本身 `missing` | 正式版完成设计/实现/gates 后，owner 根据完整证据作显式、可审计批准 | owner |

**最关键条件的分层结论：**

- 若问“最关键的可推进根依赖”：**正式版合同/物理绑定**（合同合并 + schema/roles/scope/授权载体）。大多数技术证据只有在该绑定存在后才有意义。
- 若问“最高风险的单一技术 refinement 门槛”：**普通观察域隔离**。OD-Z5-3.2 明确普通读者若能读到并依赖部分补偿前缀，逐逆 RetirementTx 不得宣称精确 refinement。
- 若问“最终批准条件”：**owner 的显式生产启用批准**。这是终点决策，不是 W4/W5 spike 可替代的技术项。


## W5 Launch Conditions and Minimal Path

### 1. 精确机器条件

仓库中**没有冻结的完整 `w5-start` machine predicate**。能核实的机器条件应分成三层：

| 层级 | 条件 | 当前状态 |
|---|---|---|
| 文档明确提到的核心输入 | W4 green handoff 与 sealed rosters | **satisfied**：`gate_result=pass_green_spike_only`，`sealed_rosters` 非空（当前实例 count=2，不是通用阈值） |
| final run 健康性 | exit 0 / `RESULT PASS`；summary result pass；fail/unexpected/schema/evidence/infra 错误为 0；summary/handoff/harness-log/index written；summary hash 对齐 | **satisfied**，但本调查未重跑 gate，只核验文档与 JSON |
| handoff 自包含保真度 | 计划 §14 字面嵌套字段完整或可派生 | **missing-unadjudicated**：实际 rosters 缺 `fixture_id/prefix_points/corrupt_variants`，roster row 缺 `effect_version`，lock status/evidence_ref 形状不同；无裁决 |
| immutable provenance | W5 可长期引用同一 run/handoff 输入 | **limitation**：handoff 是 singleton overwritten path（DEV-W4-35），必须用 run id/hash pin 住 |
| 完整 `w5-start` 机器谓词 | 仓库中存在独立 predicate 或 schema validator | **missing** |

注意：`pass=1093`、`missing=9`、`sealed_rosters=2` 是本次 run 的事实；文档没有把这三个数值本身写死为 W5 启动阈值。可核验的是 green handoff、非空 rosters、hash/write-chain 与无 unexpected/fail/infra/evidence errors。

### 2. 精确文档条件

1. **owner 书面 launch decision。** 现有文档不能证明 post-green affirmative W5 authorization。该 decision 至少要回答：原 W3–W9 授权是否恢复/重申；授权范围是仅 W5 Deep Plan 还是也包含后续 Orchestrate；W5 仍是 spike/validation；是否允许更新/标注 stale schedule、verdict、integration debt；如何处置 handoff §14 差异；W4 产物是否提交/归档。
2. **W5 Deep Plan 先于 Orchestrate。** 总计划与 schedule 固定 Deep Plan → Orchestrate → Gate → 收尾。W5 Deep Plan 当前不存在。
3. **Deep Plan 输入与必答题。** 输入包括 W4 证据、TB4.7–TB4.14、OD-Z5-2/3、W1 §3.4.2/§3.7 W5；必须回答 W1 的四个 W5 问题，覆盖 A 退役事务、B A→B→C 反例、C 观察隔离，并处理 W5-01 与原反例覆盖对照的 `missing`。
4. **missing disposition。** Deep Plan 必须逐项处理 9 个 emitted missing 与未 emitted 的计划 missing，不得让 green 静默关闭它们。
5. **收尾工件。** 若进入实施，必须有 W5 gate、conformance matrix、deviation ledger、README、机器 evidence/handoff，并按仓库纪律逐路径提交。

### 3. W5 能否在 W4 green 后立即开始

- **不能立即开始 Orchestrate/代码/SQL/gate。** 这既违反 Deep Plan 先行，也没有可核验的 post-green Orchestrate 授权。
- **也不能从现有文档证明 W5 Deep Plan 已可自行开始。** 原宽授权是否仍有效是 `missing`；最新 repair-cycle 书面边界排除 W5，closeout/ledger 要求 owner 后续书面授权。审慎结论是：先取得 owner 的短 launch decision。
- **一旦 owner 书面确认授权（哪怕只授权 Deep Plan），W5 Deep Plan 可以立即开始。** 不需要先关闭生产 schema、正式版 integration debt、retention/GC 或外部 provider/process 集成；也不需要一个“Deep Plan 之前的 Deep Plan”。

### 4. 最小启动路径

1. **owner launch decision（第一交付物，短文即可）**：恢复/重申或新授 W5；明确 Deep Plan/Orchestrate 是否分别授权；确认 spike-only 边界；处理 stale docs；裁定 handoff §14 差异是可在 Deep Plan 派生、可接受偏差，还是需授权修复；决定是否提交/归档 W4 产物。
2. **冻结 W4 provenance**：记录 run id、summary hash、handoff hash、sealed roster facts、9 个 emitted missing、18 项 registry 语义、forbidden dependencies；承认 singleton handoff limitation。不得为补字段擅自重跑 W4 gate。
3. **编写 W5 Deep Plan（只读输入，不写代码）**：回答 W1 四问；映射 A→B→C 权威反例；列出 W5-01/02/03 向量；给出 9 个 emitted missing 与未 emitted 计划 missing 的 disposition；定义 CompensationSpan 的最小 spike 切片；写明 direct-overlap/drain-chain 语义是已接受、需 owner/Oracle 裁决，还是保持 missing；给出 handoff 缺字段的 evidence-derived 映射或保持 missing。
4. **只在语义冲突或授权要求时调用 Oracle/owner**；Oracle 不替代实测，也不裁决授权范围。
5. **Deep Plan 完成且满足 launch decision 后，才可 Orchestrate lanes A/B/C**。未经授权不写 W5 代码、不改 W4 evidence/contracts/designs/schedule/verdict。
6. **W5 gate 与收尾**：独立 run_checks、matrix、ledger、README、machine handoff/evidence；每条证据附“不授权什么”。

### 5. “不应等待”的两个方向

**W5 不应等待以下生产项先完成**（它们不是 W5 Deep Plan 前置）：

- 生产 physical schema/migration、生产 `CordisTxOwner`/GRANT/RLS、生产 authority scope 域；
- 完整合同合并/digest/roadmap §9 级联（W5 可引用 v0-draft + owner-decision addendum，但必须写组合名）；
- retention window、archive/tombstone 字节格式、GC authority；
- 完整 owner repair/isolation/degraded close 生产载体；
- 真实 provider/process 外部结算与外部 IO 集成；
- 多 fiber/episode/authority scope 全矩阵、所有生产读者/组件隔离、D1–D5 integration debt 回答；
- 字面 direct overlap 的所谓“证明”本身；
- W6（schedule 明确可与 W5 并行）。

**生产线上不应等待 W5、可由 owner 另行授权并行推进的项**：

- 完整合同合并/digest/roadmap §9 级联；
- 正式版 physical schema/roles/scope/authorization carrier 设计；
- integration debt D1–D5 的第一份正式版回应文档；
- observation isolation 的物理读面设计；
- owner repair/retention/GC 的授权载体与证据格式定义。

后者是生产批准根依赖，不应因 v26 spike 排队而被隐式搁置；但它们不属于本调查授权范围。


## Risks and Controls

| 风险 | 为什么真实 | 控制 |
|---|---|---|
| 把 green spike-only 洗钱成生产批准 | 文档反复警告 spike 不是生产代码/批准 | 每个 W5 artifact 延续 `spike_only_not_production`；逐条写“不授权什么”；生产批准单列 owner sign-off |
| 9 个 missing 被 green 静默关闭 | ledger 明确 final green 不关闭/不收窄 | W5 Deep Plan 建 missing disposition 表；关闭只能引用新证据 |
| handoff 18 项 registry 被误读为 18 个 emitted missing | handoff 拷贝完整 registry，summary 才是 emitted 9 | W5 输入文档明确字段语义；机器 consumer 读 summary `.preauthorized_missing` 获取 emitted list |
| handoff §14 字段差异被忽略或过度判为 contract defect | 现状是 `missing-unadjudicated` | launch decision/Deep Plan 明确处置；能派生则给 jq/evidence 映射，不能派生则保持 missing；不得擅自重跑 W4 |
| singleton handoff 被后续重跑覆盖 | DEV-W4-35 开放 | pin run id/hash；如需长期保存，owner 授权 immutable archive；正式版改 append-only/run-scoped handoff |
| 授权状态混乱导致越权或返工 | 旧宽授权、W9 rejection、窄 repair 授权并存 | owner 书面 launch decision 是第一步；agent/Oracle 不自行解释恢复 |
| stale schedule/verdict/integration debt 被误读为当前状态 | 它们仍写 W4 red/W5 blocked | launch decision 或补遗明确 supersession；历史文字不改写，当前状态以 closeout/handoff 为准 |
| drain-chain 替代证据被当成 direct overlap | MISS-17/18 仍开放 | 固定措辞为 adjudicated drain-chain；若正式语义要求 direct overlap，先 owner/Oracle 裁决 |
| fixture-injected rows 被当成 runtime lifecycle | handoff 明确 evidence boundary | `evidence_origin` schema 级区分；runtime-produced 与 fixture-injected 不合并计数 |
| observation isolation 假阳性破坏 refinement 前提 | OD-Z5-3.2 是启用门槛 | W5 lane C 做普通读者对抗验证；任何可依赖部分前缀的读取路径直接 fail/missing，不改名通关 |
| unknown/compensation 被自动重试或跳过 | TB/OD 禁止 | gate 必须有 zero new dispatch/zero new effect 证据；unknown 只能 reconcile/owner repair/可靠负证据/隔离 |
| 外部 IO 被放入数据库事务 | TB 与仓库不变量禁止 | 外部执行只在事务外；锁内只投影已提交 evidence 并做 settle/reconcile |
| post-commit observer 被误认为完整 comparator | DEV-W4-33 开放 | W5 实做独立 rows/owner/status/identity/roster/seal 比较，或保持 missing |
| 双 inverse deterministic producer 漂移 | DEV-W4-19 开放 | W5 前指定单一权威 producer 或显式复用关系；跨实现差异即 missing/fail |
| owner-decision addendum 未合并且证据 partial | OD-VER-3 与 provenance 明确 | 引用“v0-draft + owner-decision addendum”组合；发现冲突停下回 owner |
| A→B→C 原反例覆盖不足 | W1 自己标 `missing` | Deep Plan 逐项映射；无法映射的 gate cell 保持 missing，不用弱反例冒充 |

带 open items 启动 W5 的总原则：可以“带缺口进入下一阶段验证/设计”，不能“带缺口进入生产”。每个 open item 必须有 ID、责任层、目标阶段、关闭条件、证据引用、失败时 fail-closed 行为、是否可降级及降级批准人。


## Recommendations

1. **请先向 owner 请求一份短 W5 launch decision。** 最小内容：是否恢复/重申或新授 W5；授权是否至少覆盖 W5 Deep Plan、是否另批 Orchestrate；W5 仍是 spike/validation；handoff §14 差异处置；stale schedule/verdict/integration debt 的 supersession 方式；W4 产物提交/归档决定。
2. **在拿到该 decision 前，不启动 W5 Orchestrate，也不应自行宣称 W5 Deep Plan 已获授权。** 可以做的只有只读准备与问题清单；本调查本身即属此类。
3. **launch decision 中优先裁定 handoff schema fidelity。** 推荐处理为 Deep Plan 输入保真度开放项：若 `effect_version/prefix_points/corrupt_variants` 能从原始 evidence 精确派生，W5 Deep Plan 写明映射；若不能，保持 `missing` 或请求显式补正授权。不要为重跑 W4 gate 而覆盖 singleton handoff。
4. **一旦获准，先做 W5 Deep Plan，不做代码。** Deep Plan 必须含 missing disposition 表、CompensationSpan 最小切片、direct-overlap 语义处置、观察隔离对抗设计、A→B→C 权威反例映射与 W1 四问答案。
5. **生产工作应与 W5 解耦并行推进，但需另行授权。** 优先推进合同合并/digest/物理绑定设计、production roles/GRANT/RLS/authorization carrier、integration debt D1–D5 回应与 observation isolation 物理读面设计；它们不应等 W5 spike 完成才开始，也不能由 W5 代为关闭。
6. **所有后续表述使用精确口径。** 推荐写法：“W4 authoritative spike gate is green spike-only; W5 machine inputs partially exist; W5 launch authority and handoff §14 fidelity are open; production approval is not evidenced and cannot be inferred while formal implementation prerequisites and owner sign-off remain unresolved.”

## Final Answers to Investigation Questions

1. **W4 green 证明什么：** 授权 spike harness 在显式边界内的 final gate 闭合，含写面/锁/逆账本/初步 spike projection 的可审计证据。**不能证明：** 生产实现、生产启用、完整 P3、完整退役/补偿/观察隔离、direct overlap、完整 handoff §14 fidelity 或 W5 授权。
2. **生产批准矩阵：** 见 `## Production Approval Matrix`；最关键可推进根依赖是合同/物理绑定，最高风险技术门槛是 observation isolation，最终批准必须是 owner 显式 sign-off。
3. **open missing 分类：** 06/08/09/10/15/16 是生产启用前缺口；04 是证据方法/重证债务；17/18 是 spike direct-overlap 证据边界加条件性语义问题。未 emitted 的 01/02/03/05/07/11/12/13/14 仍是计划/生产缺口，尤其 01/02/03 是生产物理绑定阻塞。
4. **W5 机器/文档条件：** 核心机器输入已存在，但完整 `w5-start` predicate 与 handoff §14 fidelity 为 `missing`；文档上需要 owner 书面 launch decision（ledger DEV-W4-45 为 `OWNER_AUTHORIZATION_REQUIRED`）+ W5 Deep Plan，之后才可 Orchestrate。
5. **能否 green 后立即开始：** 不能立即 Orchestrate；Deep Plan 是否已授权也为 `missing`。owner 短 launch decision 后，Deep Plan 可立即开始。
6. **最小路径：** owner launch decision → pin W4 provenance → W5 Deep Plan → 必要裁决 → 授权 Orchestrate → W5 gate/收尾。W5 不应等生产项完成；生产根依赖也不应等 W5 才并行设计。
7. **带 open items 启动：** 可以作为授权后的验证/设计工作携带，但必须逐项 disposition、fail-closed、禁止静默关闭/生产化；不能携带这些缺口获得生产批准。
