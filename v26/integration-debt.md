# v26 集成债登记

日期：2026-12-05 · 状态：**问题清单，不是设计** · 用途：v26 是探索性验证项目，不解决集成问题；本文把「正式版必须回答什么」逐条登记，避免正式版从零重新发现。
维持纪律：**本文只写问题与已知事实，不写答案。** 出现答案时，它属于正式版的设计文档。

---

## 为什么需要这份清单

v26 的五层（L0 执行 / L1 账本 / L2 组合面 / L3 host / L4 检索）分属三个版本血统：L1 来自 v24，L3 来自 v25，L0/L2/L4 是 v26 新设计。它们各自有合同，**但两两之间的接缝没有任何一份文档**。v26 按探索性范围不解决这些接缝，于是它们成为正式版的输入。

---

## D1 · L1 ↔ L2：账本与组合面

**已知事实**
- v24：10 张冻结表，`v24.advance(p_effect_id, p_outcome)` 是唯一领域写口（`v24/sql/30_advance.sql:85`）。
- v26：`fiber registry` / `pin` / `逆账本` 设计为 `pg_cordis` 纯 SQL 扩展（`v26-roadmap` §4 Phase A）。
- `v26/contracts/schema/` 对 `v24` 的引用数：**0**。

**正式版必须回答**
1. `pg_cordis` 的 fiber/episode 与 `v24.runs` 是同一身份还是两张表？
2. effect 的第一写入者是 `advance`，还是 `pg_cordis` 的逆账本写入函数？两者冲突时谁先？
3. `advance` 是否仍是唯一写口？若不是，新的单权威写入点如何机检（防止旁路）？
4. 组合事务与账本事务是同一个 PG 事务，还是嵌套？

---

## D2 · L1 ↔ L0：receipt 与 effect journal

**已知事实**
- v26 Z1b 定义了 `pgagent_wasm` 的 catalog 与 `step_receipt`（v0/v1/v2 draft）。
- v24 账本有 effect journal、claim、receipt（v24 血统）。
- 两套 receipt 的形状没有映射文档。

**正式版必须回答**
1. `step_receipt` 与 v24 effect receipt 是同一记录的两个视图，还是两条独立记录？
2. wasm 步在事务内成功、但外层 effect 最终 unknown/abort 时，receipt 如何标记？
3. 审计时以哪一套为准？另一套是派生还是并列？
4. `output_hash` / `output_commitment_contract`（Z2 裁决）如何与 v24 journal 的既有字段对齐？

---

## D3 · L2 ↔ L0：host import 回调

**已知事实**
- C7/C8 要求 `invoke`/`query` 只能转发到「经特权注册、带批准链和授权上下文的 SQL 函数」。
- 这些 SQL 函数应由 `pg_cordis` 提供，而 `pg_cordis` 尚未实施。
- v26 的探索性范围（W7）只用 wasm body，不用 host import 嵌套。

**正式版必须回答**
1. 回调注册的特权通道是什么（`SECURITY DEFINER`？独立扩展？安装期脚本？）；
2. 不可伪造上下文令牌（backend-local）如何传递，SQL 函数名为何不能作为授权凭据；
3. 嵌套调用的 capability 传播与预算收窄，在哪一层强制；
4. 回调失败/超时与 `pgwasm` 防火墙的交互（C3 的错误分类如何穿透回调边界）。

---

## D4 · L3 缺位：host/pump 的残余职责

**已知事实**
- `v25-execution-host-core` 明确**不**规定 Rust crate、provider adapter、fair scheduler（§9 非目标）。
- `v25/rust` 有 95,466 行在 `v25/m1-c2-2026-11-29`，C2 是未验收 WIP；M0 基线在 main。
- v26 的 10 步里没有任何一步实现 L3；W7 用测试驱动代替 host。

**正式版必须回答**
1. L3 是**薄驱动**（model loop + process body 派发 + scheduler）还是**保留硬核**（v25 的三态/fencing/恢复全套）？
2. 若是薄驱动，`owner_epoch` / `fencing` / `deadline` 归 L2 还是 L3？一个 fiber 同时有 wasm 步与 process 步时，谁持有 `owner_epoch`？
3. `v25/rust` 的复用边界：wire/launcher/registry 可复用，parity 机器不可复用——正式版是否还有 parity 需求？
4. 被 GitHub 大小限制卡住的 `m1-*` 分支与 bundle，正式版如何处置（历史保留 or 只留代码快照）？

---

## D5 · 运行时迁移：v24/v25 → 正式版

**已知事实**
- v24 是当前唯一可运行的 agent 运行时（`v24/host/worker.py` 1540 行 + UI + 账本）。
- v26 不写生产代码，不产生迁移路径。
- 正式版计划「V24+V25+V26 从零整合重写」。

**正式版必须回答**
1. 重写期间 v24 是否继续服务？双写/双读如何避免两套权威？
2. v24 的 10 张冻结表是沿用还是重设计？沿用时 schema 迁移策略是什么？
3. 验收标准：什么证据能证明正式版「不弱于 v24 + 不弱于 v26 的可行性结论」？
4. 迁移期数据（journal/历史 effect）如何保留可审计性？

---

## W4 探索结论（2026-12-05）

**状态**：W4 red / W9 rejection path；W5–W8 未启动。

- P3（组合面权威行锁与逆账本）未建立：写面封闭、23/23 deterministic inverse、append drain、backend-scoped marker、合法并发 root 已取得 spike 证据，但 `intent-vs-seal` 的 fixture/runtime 证据形状仍使 hard assertions fail。
- 对 D1 的新增输入：正式版必须先定义 append/intent Active 准入、Unloading drain、seal 扫描三者的权威边界，以及 fixture-injected 与 runtime-produced 证据的 schema 级区分。
- 对 D2 的新增输入：transaction-local root guard 不能变成跨 backend 全局锁；正式版需重新证明同事务第二根拒绝与跨 backend 并发可共存。
- W4 spike schema、角色、fixture identity、global marker 与 evidence evaluator 不得直接晋升为生产实现。

---

## 使用方式

- v26 的每个 W 步收尾时，若发现新的接缝问题，**追加到本文件**，不改答案。
- 正式版立项的第一份文档应逐条回应 D1–D5，回应即关闭。
- 本文件不参与 v26 的任何 gate；它是交接物，不是验收物。

---

## 2026-12-06 W5 startup supersession addendum

本节只追加，不改写上文 D1–D5 与 2026-12-05 W4 red / W9 rejection path 的历史登记。

1. **状态 supersession**：上文 “W4 red / W9 rejection path；W5–W8 未启动” 是历史状态。当前 W4 authoritative machine fact 是 infra-repair final run `w4-20261205T203321Z-59514x324000` 的 **green spike-only**；summary SHA-256 `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`，handoff SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`，边界仍为 `spike_only_not_production`。
2. **D1–D5 均未关闭**：W4 green spike-only 不回答账本/组合面身份、receipt 映射、host import 回调、L3 职责或运行时迁移问题；也不关闭 production schema/roles/scope、完整 RetirementTx/CompensationSpan、观察隔离、owner repair、retention/GC 或 integration debt。
3. **W5 startup 授权边界**：owner 2026-12-06 授权实现 W5 startup conditions，且 W5 Deep Plan 必须用 Deep Plan 工作流。`docs/reviews/v26-w5-launch-decision-2026-12-06.md` 只授权后续 Deep Plan；不授权 W5 implementation、Orchestrate 实施、SQL、gate 或 evidence generation。
4. **新增正式版问题（仍只登记问题，不写答案）**：W4 handoff 是 singleton overwritten path 且 §14 字面嵌套 fidelity 未裁决。正式版必须回答：handoff/evidence registry 是否 run-scoped immutable 或 append-only；W4 这种 runtime-produced roster 与 fixture-based corruption variants 在 schema 中如何显式分型；`effect_version` 等 identity fields 是否必须在 post-commit observer projection 中自包含；lock-tier evidence status/evidence_ref 的严格 machine schema 是什么。
5. **当前输入 pin**：`v26/w5/input-manifest.json` 记录 emitted 9 与 registry-18 语义、forbidden dependencies、sealed rosters 和四个 handoff 缺字段 disposition。`effect_version` evidence-derived；`prefix_points` evidence-derived projection；`fixture_id` 与 `corrupt_variants` missing/unadjudicated。任何后续 Deep Plan/implementation 都不得把这些缺口当作已关闭。

---

## 2026-12-08 W9 finalization addendum

本节只追加，不改写前文 D1–D5、W4 历史登记或 W5 startup supersession addendum。它仍只是正式版问题/决策登记，不是生产设计答案，不授权实现、生产启用、C1/C4/P0/P1、release、依赖安装或上游重跑。机器可读基线伴生物为 `v26/w9/debt/generated/integration-debt-delta.json`；后续权威 W9 run-scoped artifact 必须由 Lane D/E 按最终证据包重新物化与 pin。

### D1 · ledger/composition identity and single write authority

- `original_questions_preserved`: `true`
- Original questions preserved:
  1. `pg_cordis` 的 fiber/episode 与 `v24.runs` 是同一身份还是两张表？
  2. effect 的第一写入者是 `advance`，还是 `pg_cordis` 的逆账本写入函数？两者冲突时谁先？
  3. `advance` 是否仍是唯一写口？若不是，新的单权威写入点如何机检（防止旁路）？
  4. 组合事务与账本事务是同一个 PG 事务，还是嵌套？
- W7 implications:
  - W7 shows host-mediated composition can use pinned body-chain inputs/outputs under scratch authority; this informs, but does not decide, canonical chain/step/attempt identity or write authority.
- W8 implications:
  - W8 shows transaction-boundary authority-first locking, post-lock reread, recovery journaling, and idempotency conflict behavior in scratch PostgreSQL; these are implications for the authority model question, not an answer.
- Formal-version decisions required:
  - `D1-FVD-01` — canonical chain/step/attempt identity（仍 deferred to formal version）
  - `D1-FVD-02` — singleton versus run-scoped immutable or append-only evidence registries（仍 deferred to formal version）
  - `D1-FVD-03` — the single writer/authority model and its machine-checkable bypass prevention boundary（仍 deferred to formal version）
- Explicitly not decided in v26:
  - Whether pg_cordis fiber/episode identity and v24.runs identity are unified or separate.
  - Which component is the first writer of an effect and how conflicts are ordered.
  - Whether advance remains the only write port or a replacement single-authority write port exists.
  - Whether composition and ledger writes share one PostgreSQL transaction or use nested/separate transaction structure.
  - Any production schema, role, permission, artifact-policy, or registry implementation shape.
- Evidence refs:
  - `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md` · sha256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2` · role `question_or_boundary_source`
  - `v26/integration-debt.md` · sha256 `614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf` · role `question_or_boundary_source`
  - `docs/reviews/v26-w7-final-review-2026-12-08.md` · sha256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` · role `question_or_boundary_source`
  - `docs/reviews/v26-w8-implementation-review-2026-12-08.md` · sha256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` · role `question_or_boundary_source`
  - `v26/w7/README.md` · sha256 `5d7f281e6b2f515f66f5d546ed5e736945ed640bf3c3cfb5d355392d578a3fe9` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json` · sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-P01.json` · sha256 `c2e5d817af479597bdc4f51985453bc42dda48c42f106b22b759026b041c7770` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-P02.json` · sha256 `6043611af51af9a50fdf2f12e06e625487b3a62c98d0c191820acccd740c56c7` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-PIN01.json` · sha256 `210a235d60356df01784733fa71da6aa3f04a314b9c57fb744354b29fd78d8af` · role `w7_implication_evidence`
  - `v26/w8/README.md` · sha256 `3f2a54caaf9a359fd3b7f2a988e4b3d10811ebcc2672d6b18dae3dd594482e61` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json` · sha256 `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-06-k0.json` · sha256 `aa4ef281e74b814d0ccdf60df8414ea5c9a637a8c2d7d04ee69955003bba7996` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-07-k3.json` · sha256 `932a70a88cb1fb110ce37d50baacad22f8a53ab4f0fa208bbc8e3c497cbb1691` · role `w8_implication_evidence`

### D2 · receipt/effect-journal mapping

- `original_questions_preserved`: `true`
- Original questions preserved:
  1. `step_receipt` 与 v24 effect receipt 是同一记录的两个视图，还是两条独立记录？
  2. wasm 步在事务内成功、但外层 effect 最终 unknown/abort 时，receipt 如何标记？
  3. 审计时以哪一套为准？另一套是派生还是并列？
  4. `output_hash` / `output_commitment_contract`（Z2 裁决）如何与 v24 journal 的既有字段对齐？
- W7 implications:
  - W7 proves scratch effect/receipt atomicity for host-mediated chain steps, including exactly-one effect/receipt helper behavior and receipt/envelope replay inside the W7 boundary.
- W8 implications:
  - W8 proves atomic effect/receipt/inverse transaction-boundary behavior, unknown retention, reconcile journals, duplicate/out-of-order replay handling, and no automatic retry of unknown inside the scratch spike model.
- Formal-version decisions required:
  - `D2-FVD-01` — durable receipt schema（仍 deferred to formal version）
  - `D2-FVD-02` — observer projection ownership and derivation rules（仍 deferred to formal version）
  - `D2-FVD-03` — self-contained identity fields in observer projections（仍 deferred to formal version）
  - `D2-FVD-04` — idempotency-key ownership（仍 deferred to formal version）
  - `D2-FVD-05` — exact receipt/effect cardinality（仍 deferred to formal version）
- Explicitly not decided in v26:
  - Whether step_receipt and v24 effect receipt are two views of one record or independent records.
  - How receipts are marked when a wasm step succeeds transactionally but the outer effect becomes unknown or aborts.
  - Which receipt source is authoritative for audit and whether the other is derived or parallel.
  - How output_hash/output_commitment_contract align with v24 journal fields.
  - Durable production receipt schema, observer projection schema, idempotency ownership, or exact cardinality.
- Evidence refs:
  - `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md` · sha256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2` · role `question_or_boundary_source`
  - `v26/integration-debt.md` · sha256 `614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf` · role `question_or_boundary_source`
  - `docs/reviews/v26-w7-final-review-2026-12-08.md` · sha256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` · role `question_or_boundary_source`
  - `docs/reviews/v26-w8-implementation-review-2026-12-08.md` · sha256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` · role `question_or_boundary_source`
  - `v26/w7/README.md` · sha256 `5d7f281e6b2f515f66f5d546ed5e736945ed640bf3c3cfb5d355392d578a3fe9` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json` · sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-L01.json` · sha256 `85c724a21c9d6a2e26ada13a384f989fc7ca96f7ed8739409e6f1b259773c997` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-L02.json` · sha256 `e5f9bbe5214dee96d47f8cdc3686e0c21cd800362ffbd6aa57c7bc5bdc592a31` · role `w7_implication_evidence`
  - `v26/w8/README.md` · sha256 `3f2a54caaf9a359fd3b7f2a988e4b3d10811ebcc2672d6b18dae3dd594482e61` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json` · sha256 `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-10-m1.json` · sha256 `8fb1ff22d1e3dd6acc7c6e7c83e45f79f576d630c7a09646ce939321e76ab77b` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-06-k0.json` · sha256 `aa4ef281e74b814d0ccdf60df8414ea5c9a637a8c2d7d04ee69955003bba7996` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/cases/W8W-07-k3.json` · sha256 `932a70a88cb1fb110ce37d50baacad22f8a53ab4f0fa208bbc8e3c497cbb1691` · role `w8_implication_evidence`

### D3 · host-import callback registration/context/capability/budget boundary

- `original_questions_preserved`: `true`
- Original questions preserved:
  1. 回调注册的特权通道是什么（`SECURITY DEFINER`？独立扩展？安装期脚本？）；
  2. 不可伪造上下文令牌（backend-local）如何传递，SQL 函数名为何不能作为授权凭据；
  3. 嵌套调用的 capability 传播与预算收窄，在哪一层强制；
  4. 回调失败/超时与 `pgwasm` 防火墙的交互（C3 的错误分类如何穿透回调边界）。
- W7 implications:
  - W7 explicitly uses host-mediated invoke with an empty guest import table; it does not implement guest-visible host imports, callbacks, capability propagation, or guest-host-guest nesting.
- W8 implications:
  - W8 does not advance host-import semantics: it is not an in-backend wasm executor test and does not define guest-visible imports, callbacks, capabilities, or reentry/firewall behavior.
- Formal-version decisions required:
  - `D3-FVD-01` — whether host-mediated composition is sufficient or real guest-visible host imports/callbacks are required（仍 deferred to formal version）
  - `D3-FVD-02` — callback registration privilege/channel if real imports or callbacks are required（仍 deferred to formal version）
  - `D3-FVD-03` — unforgeable callback context propagation if real imports or callbacks are required（仍 deferred to formal version）
  - `D3-FVD-04` — capability propagation and narrowing if real imports or callbacks are required（仍 deferred to formal version）
  - `D3-FVD-05` — budget accounting and narrowing if real imports or callbacks are required（仍 deferred to formal version）
  - `D3-FVD-06` — reentry and firewall semantics if real imports or callbacks are required（仍 deferred to formal version）
- Explicitly not decided in v26:
  - Whether host-mediated composition is sufficient for the formal version.
  - Whether real guest-visible host imports or callbacks are required.
  - Any registration channel, context token format, capability rule, budget rule, reentry rule, or firewall semantics.
  - Any production host-import implementation or enablement.
- Evidence refs:
  - `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md` · sha256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2` · role `question_or_boundary_source`
  - `v26/integration-debt.md` · sha256 `614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf` · role `question_or_boundary_source`
  - `docs/reviews/v26-w7-final-review-2026-12-08.md` · sha256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` · role `question_or_boundary_source`
  - `docs/reviews/v26-w8-implementation-review-2026-12-08.md` · sha256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` · role `question_or_boundary_source`
  - `v26/w7/README.md` · sha256 `5d7f281e6b2f515f66f5d546ed5e736945ed640bf3c3cfb5d355392d578a3fe9` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json` · sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-P01.json` · sha256 `c2e5d817af479597bdc4f51985453bc42dda48c42f106b22b759026b041c7770` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/cases/W7-P02.json` · sha256 `6043611af51af9a50fdf2f12e06e625487b3a62c98d0c191820acccd740c56c7` · role `w7_implication_evidence`
  - `v26/w8/README.md` · sha256 `3f2a54caaf9a359fd3b7f2a988e4b3d10811ebcc2672d6b18dae3dd594482e61` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json` · sha256 `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` · role `w8_implication_evidence`

### D4 · L3 host responsibilities and v25 reuse boundary

- `original_questions_preserved`: `true`
- Original questions preserved:
  1. L3 是**薄驱动**（model loop + process body 派发 + scheduler）还是**保留硬核**（v25 的三态/fencing/恢复全套）？
  2. 若是薄驱动，`owner_epoch` / `fencing` / `deadline` 归 L2 还是 L3？一个 fiber 同时有 wasm 步与 process 步时，谁持有 `owner_epoch`？
  3. `v25/rust` 的复用边界：wire/launcher/registry 可复用，parity 机器不可复用——正式版是否还有 parity 需求？
  4. 被 GitHub 大小限制卡住的 `m1-*` 分支与 bundle，正式版如何处置（历史保留 or 只留代码快照）？
- W7 implications:
  - W7 clarifies that scratch host orchestration can mediate chain execution, pin validation, ledger writes, replay, freshness controls, and run-scoped evidence without settling production L3 ownership.
- W8 implications:
  - W8 clarifies scratch host/harness responsibilities for crash injection, read-only export, reconcile, evidence retention, and recovery observation, while leaving production L3 ownership and v25 reuse unresolved.
- Formal-version decisions required:
  - `D4-FVD-01` — ownership of admission（仍 deferred to formal version）
  - `D4-FVD-02` — ownership of catalog behavior（仍 deferred to formal version）
  - `D4-FVD-03` — ownership of executor lifecycle（仍 deferred to formal version）
  - `D4-FVD-04` — ownership of recovery（仍 deferred to formal version）
  - `D4-FVD-05` — ownership of evidence retention（仍 deferred to formal version）
  - `D4-FVD-06` — ownership of artifact trust（仍 deferred to formal version）
  - `D4-FVD-07` — ownership of migration boundaries（仍 deferred to formal version）
  - `D4-FVD-08` — the reuse boundary for v25 host/runtime components（仍 deferred to formal version）
- Explicitly not decided in v26:
  - Whether L3 is a thin driver or retains the v25 hard-core recovery/fencing model.
  - Which layer owns owner_epoch, fencing, deadlines, admission, catalog, executor lifecycle, recovery, evidence retention, artifact trust, or migration boundaries.
  - Which v25 host/runtime components, if any, are reused in a formal version.
  - How historical m1-* branches and bundles are dispositioned.
- Evidence refs:
  - `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md` · sha256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2` · role `question_or_boundary_source`
  - `v26/integration-debt.md` · sha256 `614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf` · role `question_or_boundary_source`
  - `docs/reviews/v26-w7-final-review-2026-12-08.md` · sha256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` · role `question_or_boundary_source`
  - `docs/reviews/v26-w8-implementation-review-2026-12-08.md` · sha256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` · role `question_or_boundary_source`
  - `v26/w7/README.md` · sha256 `5d7f281e6b2f515f66f5d546ed5e736945ed640bf3c3cfb5d355392d578a3fe9` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json` · sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` · role `w7_implication_evidence`
  - `v26/w7/handoff/w7-20261207T190913Z-92515x722662.json` · sha256 `fe9602a020725d5ca6a1802247308d1e65efbcaff9ce05e702b22f73f9d740bb` · role `w7_implication_evidence`
  - `v26/w8/README.md` · sha256 `3f2a54caaf9a359fd3b7f2a988e4b3d10811ebcc2672d6b18dae3dd594482e61` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json` · sha256 `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` · role `w8_implication_evidence`
  - `v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json` · sha256 `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8` · role `w8_implication_evidence`

### D5 · migration/coexistence path from v24/v25 to formal version

- `original_questions_preserved`: `true`
- Original questions preserved:
  1. 重写期间 v24 是否继续服务？双写/双读如何避免两套权威？
  2. v24 的 10 张冻结表是沿用还是重设计？沿用时 schema 迁移策略是什么？
  3. 验收标准：什么证据能证明正式版「不弱于 v24 + 不弱于 v26 的可行性结论」？
  4. 迁移期数据（journal/历史 effect）如何保留可审计性？
- W7 implications:
  - W7 provides risk evidence about host-mediated composition and evidence packaging only; it provides no migration implementation or operational cutover path.
- W8 implications:
  - W8 provides crash-recovery risk evidence and boundary knowledge but no schema migration, artifact migration, coexistence design, rollback procedure, or operational cutover implementation.
- Formal-version decisions required:
  - `D5-FVD-01` — coexistence of v24/v25 and the formal version（仍 deferred to formal version）
  - `D5-FVD-02` — schema migration（仍 deferred to formal version）
  - `D5-FVD-03` — artifact migration（仍 deferred to formal version）
  - `D5-FVD-04` — evidence compatibility（仍 deferred to formal version）
  - `D5-FVD-05` — rollback（仍 deferred to formal version）
  - `D5-FVD-06` — operational cutover（仍 deferred to formal version）
- Explicitly not decided in v26:
  - Whether v24 continues serving during rewrite and how dual authority is prevented.
  - Whether v24 frozen tables are retained or redesigned and what schema migration strategy applies.
  - What evidence would prove the formal version is not weaker than v24 plus the bounded v26 feasibility conclusions.
  - How migration-period journal/effect history remains auditable.
  - Coexistence, artifact migration, evidence compatibility, rollback, or operational cutover mechanics.
- Evidence refs:
  - `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md` · sha256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2` · role `question_or_boundary_source`
  - `v26/integration-debt.md` · sha256 `614524673e93b17cfad76748dd8f43f365ef187daa7557c02e4d945e9323babf` · role `question_or_boundary_source`
  - `docs/reviews/v26-w7-final-review-2026-12-08.md` · sha256 `1c3cb455a4cdf3e4468dcd8651f4f29fafa6cdc84cf6d98a519dc1dbf04179ba` · role `question_or_boundary_source`
  - `docs/reviews/v26-w8-implementation-review-2026-12-08.md` · sha256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` · role `question_or_boundary_source`
  - `v26/w7/README.md` · sha256 `5d7f281e6b2f515f66f5d546ed5e736945ed640bf3c3cfb5d355392d578a3fe9` · role `w7_implication_evidence`
  - `v26/w7/evidence/w7-20261207T190913Z-92515x722662/summary.json` · sha256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` · role `w7_implication_evidence`
  - `v26/w7/handoff/w7-20261207T190913Z-92515x722662.json` · sha256 `fe9602a020725d5ca6a1802247308d1e65efbcaff9ce05e702b22f73f9d740bb` · role `w7_implication_evidence`
  - `v26/w8/README.md` · sha256 `3f2a54caaf9a359fd3b7f2a988e4b3d10811ebcc2672d6b18dae3dd594482e61` · role `w8_implication_evidence`
  - `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/matrix-summary.json` · sha256 `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` · role `w8_implication_evidence`
  - `v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json` · sha256 `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8` · role `w8_implication_evidence`
  - `docs/reviews/v26-w8-deviation-ledger-2026-12-08.md` · sha256 `997bf29c2b2cb11b81d4ca45a976ba83d3dd761a6c69a82c8d83cd4e92e4be08` · role `w8_implication_evidence`

### W5 addendum questions preserved

- `W5-ADD-Q1` — handoff/evidence registry 是否 run-scoped immutable 或 append-only； normalized: run-scoped immutable versus singleton handoff/evidence registries. Informed by subsequent evidence shape, but **not answered in v26**.
- `W5-ADD-Q2` — W4 这种 runtime-produced roster 与 fixture-based corruption variants 在 schema 中如何显式分型； normalized: fixture-injected versus runtime-produced evidence typing. Informed by subsequent evidence shape, but **not answered in v26**.
- `W5-ADD-Q3` — `effect_version` 等 identity fields 是否必须在 post-commit observer projection 中自包含； normalized: self-contained identity fields in observer projections. Informed by subsequent evidence shape, but **not answered in v26**.
- `W5-ADD-Q4` — lock-tier evidence status/evidence_ref 的严格 machine schema 是什么。 normalized: strict lock-tier evidence status/evidence_ref machine schemas. Informed by subsequent evidence shape, but **not answered in v26**.

上述 W5 问题与 D1–D5 的全部 formal-version decisions required 均保持未裁决。W9 只记录 W7/W8 对问题边界的影响与证据引用；任何把它们当作已回答设计、生产实现依据或授权的行为都违反本节边界。
