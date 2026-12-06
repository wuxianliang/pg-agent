# v26 W5 Deep Plan input package

日期：2026-12-06 · 状态：**curated input for a future RepoPrompt Deep Plan workflow** · 性质：输入包，不是 W5 Deep Plan 本身，不是实施授权，不是生产批准

## 0. Use boundary

本文件只整理未来 W5 Deep Plan 必须消费的输入、必答题、缺口处置要求与 handoff fidelity 限制。它**不**回答这些设计问题，不冻结实施入口，不授权编写 W5 implementation code/SQL/gate，也不授权重跑 W4。

未来 Deep Plan 必须先作为独立 RepoPrompt Deep Plan 工作流运行；只有该计划完成并按当时 owner/授权链放行后，才可能进入 W5 Orchestrate。

## 1. Frozen W4 provenance

| item | pinned input |
|---|---|
| authoritative run id | `w4-20261205T203321Z-59514x324000` |
| summary | `v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json` |
| summary SHA-256 | `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f` |
| handoff | `v26/w4/handoff/w4-to-w5.json` |
| handoff SHA-256 | `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9` |
| gate result | `pass_green_spike_only` |
| counts | `pass=1093, fail=0, missing=9, not_applicable=0` |
| error channels | unexpected missing `0`; schema/evidence/top-level infrastructure errors empty |
| sealed rosters | count `2`; lengths `[3,2]`; append-vs-seal COMMIT/ROLLBACK iteration 0 |
| machine pin | `v26/w5/input-manifest.json` |
| boundary | `spike_only_not_production` |

W4 handoff 是 singleton overwritten path；Deep Plan 必须引用 run id/hash 与 `v26/w5/input-manifest.json` 中的 pin，不得把 mutable path 当作长期不可变输入。

## 2. Mandatory reading set

未来 Deep Plan 至少只读消费以下输入；发现冲突时停下升级，不得擅自改 contracts/designs/W4 evidence：

1. `v26/w5/input-manifest.json` — pinned machine input 与 handoff fidelity disposition；
2. `docs/reviews/v26-w5-launch-decision-2026-12-06.md` — startup decision 与授权边界；
3. `v26/w4/handoff/w4-to-w5.json` — 原始 weak green handoff；
4. `v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json` — final summary；
5. `docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md` §13/§14 — registry missing 与 W5 handoff 原意；
6. `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` §3.4.2、§3.7 W5、§3.9 W5、§3.8/§3.10；
7. `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §3/§5 W5/§6；
8. `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md` W5 row 与 2026-12-06 supersession addendum；
9. `v26/contracts/transaction-boundary-v1.md` TB4.7–TB4.14、TB5.4–TB5.5 及 `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md` OD-Z5-2/OD-Z5-3/OD-Z5-8；
10. `docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`、`docs/reviews/v26-w4-conformance-matrix-2026-12-05.md`、`docs/reviews/v26-w4-deviation-ledger-2026-12-05.md` — final green spike-only 范围与开放 limitations；
11. `docs/investigations/v26-w4-production-approval-w5-start-2026-12-06.md` — 生产批准矩阵、W5 启动风险与控制。

## 3. W5 objective and adversarial vectors to plan for

总计划中的 W5 范围是：teardown 经保护路径调逆回放、所有权校验、A→B→C 反例；gate 是 A→B→C 反例全部拦截、退役不损毁新版本效果、只回收自己的贡献。

W1 已给出的向量骨架，Deep Plan 必须逐项映射为可执行证据设计或显式 `missing`：

| vector | planning requirement |
|---|---|
| `W5-01` | A→B→C 三代已提交所有权；落后两代与一代的旧逆均须在锁后 owner/version/observed-domain 不匹配时写 `inverse_failed` 并阻塞，C 效果完整。原反例完整输入与覆盖对照当前仍是 `missing`，不得用自制弱反例冒充。 |
| `W5-02` | 目标缺失、同 ID 异版本、观测域内部分目标不匹配分别成格；正对照只回收自己的贡献，补偿/consumed/progress 同提交。 |
| `W5-03` | 退役期间竞争普通读者、在飞 step、pin、`teardown_safe` 读与关闭尝试；普通读面不得看到可依赖的部分补偿前缀，`relied` 未清不得关闭。 |

## 4. W1 four mandatory questions

未来 W5 Deep Plan 必须逐条回答以下四问，并落到合同定位、实际入口、SQL 谓词、探针事件或矩阵列；物理绑定未决时列 `missing` 并说明受影响闸门格：

1. 权威 A→B→C 反例有哪些，怎样映射为可核对的 effect ID、目标版本、观测域和 pin/episode？
2. 哪些目标在同一 `RetirementTx` 中按什么顺序锁定，所有权不匹配、目标缺失和普通逆失败各留下什么行？
3. 每次消费和最终关闭如何重读 seal、guard、relied 与账本，普通读面如何证明看不到可依赖的部分补偿前缀？
4. 如何证明失败逆未被自动跳过、重试或伪装成 consumed，并让降级证据与精确逆分开可审计？

## 5. Missing-disposition requirements

`preauthorized_missing` 有两种语义，不得混用：

- final-run **emitted 9**：`W4-MISS-04/06/08/09/10/15/16/17/18`，来自 summary `.preauthorized_missing`；
- handoff **registry 18**：`W4-MISS-01` through `W4-MISS-18`，是完整注册表拷贝，不是 18 个 emitted missing cells。

Deep Plan 必须输出一张 disposition matrix。每一行至少含：missing ID、是否 final-run emitted、W5 是否直接验证/部分验证/保持 missing/升级 owner 或正式版、所需新证据、不能援引 W4 pass 关闭的原因、失败时 fail-closed 行为。最低要求如下：

| ID | final emitted | minimum disposition requirement |
|---|---|---|
| W4-MISS-01 production physical schema/列/命名/migration | no | 保持 production/formal gap；W5 spike 不得把 spike schema 晋升或关闭它。 |
| W4-MISS-02 production `CordisTxOwner` roles/GRANT/RLS/authorization carrier | no | 保持 production/formal + owner gap；W5 不得把 scratch roles 当生产授权载体。 |
| W4-MISS-03 production authority scope/domain/multi-scope | no | 保持 formal gap；W5 若仍 singleton scope 必须写明不能外推。 |
| W4-MISS-04 PostgreSQL row-lock holder/mode general visibility | yes | 不作为 W5 启动 blocker；若 W5 只用 controlled waiting-edge 方法，保持 general visibility missing/方法债务。 |
| W4-MISS-05 PL/pgSQL exception subboundary general equivalence | no | 不得从已测 lock-retention case 外推；若 W5 依赖该机制则新增证据或保持 missing。 |
| W4-MISS-06 `compensated_unknown` owner authorization/safe settlement/degraded terminal | yes | W5 必须验证不自动跳过/重试/伪装 consumed、降级证据分开审计；owner repair/unlock 本身保持 forbidden/formal 缺口。 |
| W4-MISS-07 `isolated_lost_intent` owner authorization/late-settle fence | no | 不得实现 seal 解阻或声称已核销；若涉及则升级 owner/formal。 |
| W4-MISS-08 external/provider/process CompensationSpan control/settle/reconcile | yes | Deep Plan 必须定义 W5 最小 spike 切片；真实外部结算/对端条件执行仍不得当作已证依赖。 |
| W4-MISS-09 complete RetirementTx/A→B→C/final L-Unload/close | yes | W5 核心目标；必须用新证据关闭、部分验证或保持 missing，不得引用 W4 pass。 |
| W4-MISS-10 production observation isolation across ordinary readers/components | yes | W5 lane C 必须做普通/权威读者对抗；完整 production isolation 仍归正式版。 |
| W4-MISS-11 retention/archive/tombstone/GC | no | 不做清理、不做窗口外推断；保持 owner/formal gap。 |
| W4-MISS-12 StepCheckpoint/AdmissionState/PinC/CAD lease/release/publish control plane | no | Deep Plan 必须判断 W5 最小绑定是否需要；需要则绑定或标 missing，不得静默略过。 |
| W4-MISS-13 complete lifecycle inverse/effect/progress shape and PinC/relied guard | no | W4 surrogate 不可当 lifecycle 全形状；W5 必须明确 retire 准入所需 guard 或保持 missing。 |
| W4-MISS-14 multi fiber/episode/authority concurrency matrix | no | 不由 W4 singleton evidence 关闭；若 W5 仍单 scope，外推保持 missing。 |
| W4-MISS-15 `effect_target` partial recovery visibility isolation | yes | W5 观察隔离核心验证项；普通读者若能依赖部分前缀，对应 gate fail/missing，不得改名通关。 |
| W4-MISS-16 compensation cross-attempt retry/settle-unknown reconcile/owner repair identity chain | yes | 定义跨 attempt identity/reconcile 证据或保持 missing；unknown 不得自动重试/跳过。 |
| W4-MISS-17 append direct successful-holder × seal-scanner overlap | yes | 保持 direct-overlap 证据边界；W4 pass 只代表 adjudicated drain-chain。需要 direct overlap 时先 owner/Oracle 裁决语义。 |
| W4-MISS-18 intent direct successful-holder × seal-scanner overlap | yes | 同 MISS-17，且 fixture-injected acquisition rows 不得冒充 runtime lifecycle writes。 |

## 6. Handoff fidelity limits that the Deep Plan must preserve

Handoff 可消费，但只能作为 pinned weak green handoff：

- weak shape satisfied：`pass_green_spike_only`、nonempty sealed rosters、adjudication notes、summary hash aligned；
- literal §14 nested schema fidelity remains `missing-unadjudicated`；
- `lock_tier_evidence.status="observed"` 与 object-shaped `evidence_ref` 不得无裁决翻译成计划示例的 enum/string；
- roster row `position` 在 §14 示例中是 numeric JSON number，而 actual handoff rows 是 canonical decimal strings；`position-type-difference: section14-example=numeric; actual-handoff=decimal-string`；
- derived values 是 manifest augmentation，不是 handoff 原字段。

四个 handoff-missing fields 的 curated disposition：

| field | disposition | Deep Plan use rule |
|---|---|---|
| `effect_version` | evidence-derived | 可使用 `v26/w5/input-manifest.json` 的 exact join mapping；commit roster rows seq `3/2/1` 与 rollback rows seq `2/1` 的 derived `effect_version` 全为 `"1"`。必须注明来源是 independent post-commit inverse ledger projection。 |
| `prefix_points` | evidence-derived projection | 可使用 manifest 中按 seq-DESC position 推导的 points：COMMIT `(0→1/3),(1→2/2),(2→3/1)`；ROLLBACK `(0→1/2),(1→2/1)`。必须注明首个 `k=0` 有直接 observed_prefix，后续是 roster ordering projection，不是额外执行序列。 |
| `fixture_id` | missing/unadjudicated | 不得赋 fixture catalog id；two rosters 的 iteration documents 均为 `fixture_ids=[]`，因为它们是 runtime post-commit evidence。 |
| `corrupt_variants` | missing/unadjudicated | 不得把 W4-03 independent `w4-inv-*` corruption constructs 归因到 sealed append rosters；可引用它们作为独立 corruption evidence，但不能填充 roster field。 |

Sealed roster facts themselves are pinned in the manifest; if future evidence or hash differs, stop rather than silently updating the input.

## 7. Forbidden dependencies interpretation

Handoff forbidden dependencies are input trust boundaries, not prohibitions on making them W5 work objects:

- `production_schema`
- `external_compensation_settlement`
- `compensation_retry_reconcile`
- `owner_repair`
- `retention_gc`
- `complete_observation_isolation`
- `pinc_relied_guard`

Deep Plan may design W5 evidence about some of these topics, but must not treat any as already proven by W4. In particular, W5 may study CompensationSpan, cross-attempt reconcile, observation isolation, and PinC/relied guard because W4 plan §14 requires review; it may not rely on their production or complete semantics as established inputs.

## 8. Required future Deep Plan output

The future Deep Plan document, not this input, must at minimum produce:

1. W5 proposition/falsification vectors/non-authorization boundary in the W1 format;
2. exact answers to the four W1 questions in §4;
3. authoritative A→B→C inverse example inventory and coverage mapping, with any unmapped original counterexample left `missing`;
4. RetirementTx lock ordering, failure-row shapes, ownership comparison rules and final close rules;
5. CompensationSpan minimal spike slice, including what is database-internal versus outside-transaction external execution;
6. ordinary-reader versus authority-reader observation-isolation adversarial design;
7. zero-new-dispatch/zero-new-effect evidence for unknown/failed inverse handling;
8. missing-disposition matrix required by §5;
9. handoff consumer rules implementing §6 without fabrication;
10. lane split, path ownership, evidence schema, gate criteria, stop conditions, and explicit statements of what the evidence will not authorize;
11. a list of owner/Oracle adjudication questions, only where evidence or contract conflict requires them.

## 9. Explicit non-goals for the future Deep Plan session

- no W5 implementation code, SQL, harness, fixture, gate, evidence run or `run_checks.py`;
- no modification of `v26/w4/**`, contracts, existing designs or historical verdict/schedule text;
- no W4 rerun;
- no network or database operation as part of planning;
- no production schema/roles/scope/RLS/enablement approval;
- no closure of W4 missing by virtue of W4 green;
- no treatment of drain-chain evidence as literal direct overlap;
- no use of fixture-injected acquisition rows as runtime lifecycle writes.

## 10. Machine-checkable input facts

- input-package-status: `curated-input-not-deep-plan`
- authorized-next-workflow: `Deep Plan only`
- implementation-authorized: `false`
- w4-run-id: `w4-20261205T203321Z-59514x324000`
- summary-sha256: `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`
- handoff-sha256: `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`
- handoff-fidelity-disposition: `effect_version=evidence-derived; prefix_points=evidence-derived-projection; fixture_id=missing-unadjudicated; corrupt_variants=missing-unadjudicated`
