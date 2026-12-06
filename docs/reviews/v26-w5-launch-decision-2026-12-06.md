# v26 W5 launch decision — startup conditions only

日期：2026-12-06 · 状态：**W5 startup conditions closed for a later Deep Plan workflow only** · 性质：owner 授权执行记录与启动裁定；不是 W5 实施计划、不是生产批准、不是合同升版

## 1. Owner authorization

Owner 授权原文见 `docs/reviews/v26-w5-startup-authorization-2026-12-06.md`：

> 我授权你启动 orchestrate 工作流实现W5 的启动条件，但是W5 的 deep plan 必须用 deep plan 工作流。

本文记录对该授权的执行结果。授权覆盖 W5 startup-condition deliverables；W5 的下一步只能是 RepoPrompt **Deep Plan** 工作流。**本 decision 不授权 W5 implementation / Orchestrate 实施 / SQL / gate / evidence generation。**

## 2. Decision

在满足本文第 6 节所列边界的前提下，W5 startup conditions 现在闭合到**只允许启动后续 W5 Deep Plan**的程度：

- 可以启动：一次独立的 RepoPrompt Deep Plan 工作流，用 `docs/plans/v26-w5-deep-plan-input-2026-12-06.md` 作为 curated input，产出未来的 W5 实施计划文档；
- 不可以启动：W5 implementation、Orchestrate 实施 lane、SQL、harness、`run_checks.py`、fixture、gate、evidence run；
- 不可以推断：生产 schema/API/roles/scope/GRANT/RLS、生产语义、生产启用、完整 P3、合同合并或 owner 生产 sign-off；
- 不可以修改：W4 authoritative evidence、summary、handoff、历史 run、`v26/contracts/**`、既有设计语义；
- 不可以重跑 W4 gate 来“补齐”handoff 字段。

## 3. W4 provenance pinned by this decision

权威输入是 final infra-repair run，不是任何历史 red/RED-INFRA run：

| item | pinned fact |
|---|---|
| authoritative run id | `w4-20261205T203321Z-59514x324000` |
| evidence dir | `v26/w4/evidence/w4-20261205T203321Z-59514x324000` |
| summary path | `v26/w4/evidence/w4-20261205T203321Z-59514x324000/summary.json` |
| summary SHA-256 | `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f` |
| handoff path | `v26/w4/handoff/w4-to-w5.json` |
| handoff SHA-256 | `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9` |
| gate result | `pass_green_spike_only` |
| summary result / counts | `pass`; `pass=1093, fail=0, missing=9, not_applicable=0` |
| unexpected/schema/evidence/infra errors | unexpected missing `0`; schema errors `[]`; evidence write errors `[]`; top-level infrastructure errors `[]` |
| emitted missing cells | `W4-MISS-04/06/08/09/10/15/16/17/18` |
| handoff `preauthorized_missing` | complete W4-MISS registry 01–18, **not** the emitted-cell list |
| sealed rosters | nonempty; current instance count `2`, seq-desc roster lengths `[3,2]` |
| authorization boundary | `spike_only_not_production` |

`v26/w5/input-manifest.json` 是这些事实的机器可读 pin。由于 W4 handoff 是 singleton overwritten path（DEV-W4-35 仍开放），W5 必须按 run id 与 hash 使用输入，不得把 mutable path 当成长期不可变 provenance。

## 4. Handoff §14 fidelity disposition

结论分两层：

1. **implemented weak green shape 已满足**：`gate_result=pass_green_spike_only`、sealed rosters 非空、`adjudication_notes` 存在，summary hash 对齐。
2. **计划 §14 字面嵌套 schema fidelity 仍未裁决**：实际 handoff 的 `lock_tier_evidence.status/evidence_ref` 形状与计划示例不同；sealed roster 缺 `fixture_id/prefix_points/corrupt_variants`；roster row 缺 `effect_version`。这不是已被证明的 contract defect，也不是已被接受的严格符合；它是 W5 Deep Plan 必须携带的 fidelity limit。

四个缺字段的本次处置如下；完整机器可读细节在 `v26/w5/input-manifest.json`：

| field | disposition | precise basis |
|---|---|---|
| `effect_version` | **evidence-derived** | 每个 handoff roster row 可按 `fiber_id/episode_id/seq/effect_id/target_key/input_hash/descriptor_digest` 精确 join 到 immutable iteration document 的 independent post-commit `inverse_ledger.rows`，且每行唯一匹配；全部 derived value 为 `"1"`。这补的是 evidence-derived mapping，不冒充 handoff 原字段。 |
| `prefix_points` | **evidence-derived projection** | 对已物化的 seq-DESC roster 按 position 推导 `k=position-1,next_position=position,next_seq=seq`；首个 `k=0` 点同时被 lifecycle progress 的 `observed_prefix` 直接观测，后续点是同一 roster ordering 的投影。未发明 exhausted terminal sentinel；是否满足 §14 示例语义仍属 unadjudicated fidelity question。 |
| `fixture_id` | **missing/unadjudicated** | 两个 sealed rosters 都是 actual runtime post-commit append-vs-seal evidence，iteration documents 明确 `fixture_ids=[]`；不存在可复制的 evidence-backed fixture id。不得编造 fixture catalog id。 |
| `corrupt_variants` | **missing/unadjudicated** | W4-03 corruption evidence 是独立 deterministic constructs，使用 `w4-inv-*` 等不同 episode；没有证据把它们归因到这两个 sealed append runtime rosters。不得把独立 corruption fixtures 拷贝成 roster 字段。 |

`lock_tier_evidence` 的实际 `status="observed"` 与 object-shaped `evidence_ref` 只能按实际机器事实消费；不得在未经裁决时改写成计划示例的 `pass|missing|not-applicable` 或 string ref。W5 Deep Plan 必须明确这个限制，不能把 weak shape check 当成 §14 字面 schema validation。

另一个已编目的 §14 shape difference 是 roster row `position` 的 JSON 类型：计划示例使用 numeric JSON number，而 actual handoff rows 使用 `"1"`、`"2"`、`"3"` 这类 canonical decimal strings。`position-type-difference: section14-example=numeric; actual-handoff=decimal-string`。checker 只能把它作为 additional unadjudicated shape difference 记录；不得把字符串静默改写为 number 后声称严格符合。

## 5. Stale document supersession

以下三份文档仍包含 W4 red / W5 blocked / W9 rejection path 的历史状态。本 decision 对它们的当前状态效力作如下 supersession；历史正文不改写，只在文末追加 addendum：

- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md`
- `v26/designs/feasibility-verdict-2026-12-05.md`
- `v26/integration-debt.md`

Supersession 含义仅限于：这些历史状态不再描述当前 W4 gate；当前机器事实是 `w4-20261205T203321Z-59514x324000` 的 **green spike-only**。它**不**恢复原宽授权的自动实施效力，不关闭 W4 missing，不撤销 W9 历史 rejection 的过程真相，不授权 W5 implementation，也不构成新的 P1–P5 综合裁决。

## 6. Continuing limits for the later Deep Plan

后续 W5 Deep Plan 必须：

1. 回答 W1 的四个 W5 必答问题；
2. 对 9 个 final-run emitted missing 与 registry 中未 emitted 的缺口逐项给出 disposition，禁止让 green 静默关闭任何 missing；
3. 使用 pinned run id/hash 与 sealed rosters，不依赖 mutable singleton path 的长期稳定性；
4. 保留 forbidden dependencies 的信任边界：这些主题可以作为 W5 工作对象，但不能当作 W4 已经证明的可依赖前提；
5. 明确 handoff §14 fidelity limits，使用 `v26/w5/input-manifest.json` 中标注的 derived/missing disposition，不得伪造缺失字段；
6. 保持 `spike_only_not_production` 边界；任何 productionization 都需要正式版设计、合同/物理绑定与 owner 显式批准；
7. 不写 W5 implementation code、SQL 或 gate；Deep Plan 本身必须先完成并按当时授权再行放行。

## 7. Machine-checkable decision facts

- owner-authorization: `docs/reviews/v26-w5-startup-authorization-2026-12-06.md`
- w4-run-id: `w4-20261205T203321Z-59514x324000`
- summary-sha256: `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`
- handoff-sha256: `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`
- handoff-fidelity-disposition: `effect_version=evidence-derived; prefix_points=evidence-derived-projection; fixture_id=missing-unadjudicated; corrupt_variants=missing-unadjudicated`
- stale-docs-supersession: `append-only-addenda-required`
- authorized-next-workflow: `Deep Plan only`
- implementation-authorized: `false`
- production-approval: `false`
