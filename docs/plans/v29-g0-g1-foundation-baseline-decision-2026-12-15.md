---
id: v29-g0-g1-foundation-baseline
type: decision-record
status: superseded_historical_note
revision: v2-owner-ready+batch1-preparation-record
date: 2026-12-15
target_design:
  - "docs/designs/v29-multilang-cordis-agent-2026-12-09.md §10.4, §13.3, §13.4"
  - "docs/designs/v29-authority-matrix.md §4"
  - "docs/designs/v29-g0/**"
provenance:
  workflow: RepoPrompt Orchestrate
  session_id: 94614E2D-5A82-4E37-84F2-0410B7D7B415
  revision_session_id: FB393D3C-5713-4744-9327-9CA1F019EDBB
  revision_scope: "v2 owner-ready revision limited to this document only"
  research_rollup: v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-adjudication-rollup-2026-12-14.md
oracle_review:
  original_verdict: "APPROVE WITH FIXES"
  original_chat: untitled-chat-8773E5
  original_chat_type: "in-app Oracle conversation; not a repository artifact"
  current_status: "original fixes absorbed into this preparation record; owner umbrella authorization recorded; no baseline owner signoff and no final Oracle approval"
  verification_note: "the referenced research rollup is not an independently verifiable source for the nine operational requirements"
  latest_technical_adjudication:
    chat: new-chat-A4514A
    export_path: prompt-exports/oracle-review-2026-12-15-190513-new-chat-a4514a-cc86.md
    export_sha256: 4293b424de23361525a44a524ad0cdaf48a72e18746a001cd75915bb8dcdfa42
    nature: "Oracle/AI technical adjudication; not human owner signoff"
    batch_1_verdict: "OD-FB-01/02/07 approved_with_conditions"
    batch_2_verdict: "OD-FB-03/04/05/06 insufficient_information"
    signing_note: "pre-correction text must not be signed; corrected exact text/input bundle still requires human owner confirmation"
  closing_review:
    chat: new-chat-B07F39
    export_path: prompt-exports/oracle-review-2026-12-15-192313-new-chat-b07f39-d44e.md
    result: "5 closed / 2 partial in the historical closing review; narrow preparation-record corrections applied later; no new final Oracle approval"
    nature: "Oracle/AI technical review; not final Oracle approval and not human owner signoff"
decision_clauses: [FB-01, FB-02, FB-03, FB-04, FB-05, FB-06, FB-07, FB-08, FB-09]
owner_decisions: [OD-FB-01, OD-FB-02, OD-FB-03, OD-FB-04, OD-FB-05, OD-FB-06, OD-FB-07]
owner_decision_batches:
  batch_1_now: [OD-FB-01, OD-FB-02, OD-FB-07]
  batch_2_after_target_audit_and_spikes: [OD-FB-03, OD-FB-04, OD-FB-05, OD-FB-06]
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 G0/G1 冻结治理与公共底座决策（batch-1 preparation record）

日期：2026-12-15  
状态：**`umbrella_authorized` / `not_activated` / `activation_pending_preconditions` / batch-2 `decision_evidence_pending` / NO GATE PASS**。owner umbrella authorization 已记录为准备级授权；它不表示验证证据已经存在；implementation 仍处 exact change-batch decision/evidence/activation pending；不表示全量生效、不构成任何 gate pass。  
方法：原只读调查与核对（RepoPrompt Orchestrate，session `94614E2D-5A82-4E37-84F2-0410B7D7B415`）+ 后续仅本文档修订（revision session `FB393D3C-5713-4744-9327-9CA1F019EDBB`）。  
上游：[G0 Reference Freeze](<../reviews/v29-g0-reference-freeze.md>)、[G1 owner signoff](<../reviews/v29-g0-signoff-package.md>)、[G1-R conformance](<../reviews/v29-g1-r-conformance.md>)、[G1 final modification review](<../reviews/v29-g1-final-modification-review-2026-12-13.md>)。

## 0. 修订记录与效力边界

| 修订 | 状态 | 说明 |
|---|---|---|
| v1 草案 | 已被本稿取代为工作草案；从未生效 | 经 Oracle `untitled-chat-8773E5` 审核，原 verdict 为 **APPROVE WITH FIXES** |
| v2 owner-ready + batch-1 preparation record | **umbrella_authorized / not_activated / activation_pending_preconditions / batch-2 decision_evidence_pending** | 已把原 Oracle 审核中转述的 9 条 required fixes 作为 operational requirements 吸收入正文结构，并按后续 technical adjudication 修正 F-01…F-07；owner umbrella authorization 已记录，但 **evidence activation 与 baseline owner signoff 仍 pending** |

### 0.1 Authorization / activation / evidence-gated decision 状态机

| 状态 | 精确含义 |
|---|---|
| `umbrella_authorized` | owner 已给出原则授权/授权意向；它不是 evidence、不是 activation、不是 gate pass |
| `not_activated` | 范围已被 umbrella 覆盖，但尚未开工 |
| `activation_pending_preconditions` | 仍等待 exact activation record、即时 owner confirmation、tool/input/harness/fixture digest 或 scratch/no-go preconditions |
| `decision_evidence_pending` | batch-2 或具体 change batch 仍等待 target audit/spike/verification evidence 与独立裁决；不得写成已批准 |
| `not_authorized` | 只用于真正越权或范围外动作；不得用它描述已被 umbrella 覆盖但尚未激活的事项 |

action-specific activation record 与即时 owner confirmation 是执行控制，不是否定 owner umbrella authorization。高风险 production write、destructive cleanup、live target、真实 provider/network 与 implementation 类事项即使处于 umbrella 原则覆盖范围内，也仍须先完成对应 exact change-batch decision/evidence，再在具体动作前完成 activation；batch-2 OD-FB-03/04/05/06 仍是 `decision_evidence_pending`，不得写成已批准。

原 Oracle chat `untitled-chat-8773E5` 是应用内会话，不是仓库 artifact；`v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-adjudication-rollup-2026-12-14.md` 也不是这 9 条要求的独立可核验来源。后续 technical adjudication chat `new-chat-A4514A` 的本地 export 为 `prompt-exports/oracle-review-2026-12-15-190513-new-chat-a4514a-cc86.md`（SHA256 `4293b424de23361525a44a524ad0cdaf48a72e18746a001cd75915bb8dcdfa42`）；它是技术裁决输入，不是 human owner signoff。本稿不把这些材料伪装成已生效批准。pre-fill exact bytes 的 digest 已作为历史输入记录，但填写后该 pre-fill 文件字节不能从当前路径回放，这是 input manifest 的 known limitation；activation 时读取 current post-decision artifact set 的 exact digests（由 detached digest artifact 固定），不是把 pre-fill row 当作可读输入。

本稿不修改任何既有冻结合同。第一批 OD-FB-01/02/07 已按 owner umbrella authorization 记录为 `umbrella_authorized` 的准备级范围，但仍 `not_activated`/`activation_pending_preconditions`；它只解锁 **L1（提交版本化合同变更申请）、受限 offline verification 与候选 baseline 准备**。其中唯一可能允许的非只读数据库验证动作是 OD-FB-07 在 §8.1 limited verification exception 下明确列明且经 action-specific activation 的 disposable PostgreSQL scratch 内 migration mechanism dry-run/negative tests。高风险 implementation、production write、destructive cleanup、live target、真实 provider/network、managed/persistent target migration apply、executable schema/migration implementation 与 P1/P2/P4/P5 实施处于 umbrella authorization 的原则覆盖范围内，但仍 `decision_evidence_pending` 和/或 `activation_pending_preconditions`；activation/即时确认是执行控制，不是否定 owner 授权。L2/L3/L4 仍需对应 change batch 的独立裁决、实跑证据、独立 review 与 owner signoff；真正越出该框架的动作才是 `not_authorized`。

## 1. 决策摘要

1. **G1 已签历史不可改写。** 不采用“解冻旧文件、允许原地演进”的路线；versions 1–5 的 executable bytes、G1 receipt/coverage/conformance/matrix/deviation/signoff 与 freeze inventory 均保持历史事实。
2. **采用分代 baseline。** 每代 baseline 由独立 immutable manifest、独立 receipt/coverage、独立 owner signoff 与外部 supersession index 组成；新一代生效不改写旧 manifest 或旧签认。
3. **foundation-v2 不继承 G1 授权。** 新 profile 必须使用新 evidence schema、domain separation 与 manifest；G1 五向量只作为 regression，不计入 foundation-v2 或后续 gate credit。
4. **G1-R 是过渡底座 candidate，不是 gate pass。** 默认不把 G1-R 单独签成 gate；foundation-v2 signoff 中必须包含独立的 `g1r_mechanism_acceptance` 小节/字段，绑定 exact input、scope matrix、负例/回归证据与 exclusions；它不给 G2 credit。
5. **0006 默认 copy-on-write。** 对 `0006_wasm.sql` 的默认策略是保留已签字节、新增明确 superseding reference artifact 与新 manifest。in-place amendment 只是 owner 逐路径批准且全部历史 snapshot、target audit、独立复验条件都满足时的例外。
6. **0006 目标范围未证明前 fail-closed。** 现有材料不能证明所有受管 target 均未应用 0006 或无残留对象；target audit 未完成或结论不是 `proven_not_applied` 时，不得选择 in-place amendment。
7. **migration 版本采用显式生命周期。** 版本状态区分 `reserved → registered → authorized-for-target → applied`；required versions 与 allowed holes 按 target profile 明确。废止 P2 草案中“owner 可宣布 0002 pre-release 后原地修改”的选项。
8. **spike 与 baseline 阶段解耦。** 只关闭当前 change batch 实际依赖且影响其拟冻结内容的 PENDING-SPIKE；foundation-v2 在 Phase 3 签署后，0006/Wasm batch 只能进入 v3 或后续代次，不再称为 v2 的 Phase 4 内容。
9. **owner 决策拆两批。** OD-FB-01/02/07 当前为 batch-1 `umbrella_authorized` preparation scope，仍 `not_activated`/`activation_pending_preconditions`；OD-FB-03/04/05/06 仍 `decision_evidence_pending`，待 target audit 与相关 spike 证据后裁决。任何批次都不自动激活 P1/P2/P4/P5 实施。

## 2. 已核实事实与未证明事实

### 2.1 已核实事实

- [G0 freeze index](<../reviews/v29-g0-reference-freeze.md>) 覆盖且仅覆盖 25 个 candidate artifacts：5 份合同、3 份评审、9 个 vector 文件、8 个 SQL 文件；主设计是架构说明，不在 digest inventory 内。
- freeze index 自身仍写 `candidate / not signed`，sign-off block 仍为 `<pending>`；但 [signoff package §8](<../reviews/v29-g0-signoff-package.md>) 记录 owner 已于 `2026-12-13T08:51:32+08:00` 批准 exact commit `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5` 为 **V29 G1 gate pass**，并绑定 freeze index、validation summary 与 receipt/coverage。当前实际权威是该 signoff 引用的 exact candidate bytes/digests。
- 冻结绑定为四层：25 个 artifact 的字节 digest；[validate_g0_artifacts.py](<../designs/v29-g0/validate_g0_artifacts.py>) 的静态与形状校验；validation summary；以及 [v29/migrations.py](<../../v29/migrations.py>) 与 [v29/tests/test_contracts.py](<../../v29/tests/test_contracts.py>) 中重复硬编码的 companion SHA256。G1 receipt 还绑定 versions 1–5 executable digest。
- [0006_wasm.sql](<../designs/v29-g0/sql/0006_wasm.sql>) 在 freeze index 内；migration 6 在中央 catalog 中为 `sparse=True, deferred=True, g1_required=False`，默认应用顺序过滤 deferred entry；G1 evidence 固定 `applied_versions=[1,2,3,4,5]`、`deferred_steps=["0006_wasm"]`。
- 0006 candidate 已定义 `pgagent_wasm` schema、`artifact`、`artifact_build`、`artifact_approval`、`artifact_build_attestation`、`query_registrations`、`step_receipts`、`step_query_logs` 及相关 GRANT；authority matrix 与 candidate 的 approval placement/FK 存在待裁矛盾。
- [G1-R conformance](<../reviews/v29-g1-r-conformance.md>) 已实现一部分承载机制：data-driven catalog、sparse ledger、versioned stub policy、v2/v3 evidence profile、frozen G1 runner profile、session test profile、contract/vector-runner regression tests、Cordis 四 Protocol、README/评审工件。G1-R 尚未 owner signoff，也不是 G2 gate pass。
- [G1 final modification review](<../reviews/v29-g1-final-modification-review-2026-12-13.md>) 的结论是：G1 gate pass 在其 exact signed 范围内继续有效，但 G1 工件不能按当前形状直接冻结为 G2–G7 的向上基础；应通过显式 owner-approved G1-R candidate 演进承载机制，不得静默并入已签历史。

### 2.2 当前未证明或不得推断的事实

- 未证明所有受管 target 均未应用 0006，未证明无手工/仓库外遗留 `pgagent_wasm` 对象或 approval/receipt 数据。
- 未证明旧 G1 evidence 可在脱离当前 checkout 的情况下独立复验；必须使用 exact commit/historical snapshot 另行确认。
- 未证明 G1-R candidate 已获 owner 采纳；其 v3 evidence 仍沿用 G1 5/8/35 分区，不是 foundation-v2 evidence schema。
- 未证明两个 non-file artifact key（`v29/migrations.py#0005_runtime_projection`、`docs/reviews/v29-g1-conformance.md#section10-schema-text`）已有足够独立的重算与负例闭环。
- 未关闭 `W1-ABI`、`DIG-SECTION`、`DIG-SURFACE` 或 `CBOR-GOLDEN`；这些仍是 PENDING-SPIKE/未决输入。
- 本文不证明任何测试、audit、spike 或 migration 已在本轮执行。

### 2.3 并行草案包命名

| 包 | 文件 | 与本决策的关系 |
|---|---|---|
| P1 | `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md` | Wasm executor/import/query/CBOR/build tightening 草案；本决策不激活实施；implementation 仍 exact change-batch decision/evidence/activation pending |
| P2 | `docs/plans/v29-core-tightening-v1-g4-draft-2026-12-15.md` | G4/session control tightening 草案；其 pre-release/原地修改 0002 选项在本文废止 |
| P3 | `docs/plans/v29-wasm-abi-spike-v1-draft-2026-12-15.md` | W1/`InstancePre` spike-only 草案；只能在 OD-FB-07 批准后按受限范围执行 |
| P4 | `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md` | Wasm admission 与 digest 草案；依赖 section/surface spike 与 0006 路径裁决 |
| P5 | `docs/plans/v29-capability-policy-v1-draft-2026-12-15.md` | capability policy/approval 草案；approval/FK 处置依赖 OD-FB-04 与原 OD-P5-5 输入 |

## 3. 决策条款（FB-01…FB-09）

### FB-01 采用分代 baseline，并分离生命周期工件

- baseline `v29-foundation-baseline-v1`：当前 G1 owner signoff 对应的 exact baseline。
- baseline `v29-foundation-baseline-v2`：第一次公共底座 re-baseline，只应纳入治理/版本语义与经签认的 G1-R 承载机制。
- baseline `v29-foundation-baseline-v3` 或后续代次：承接 0006/Wasm、CBOR、G2+ 等后续 owner-approved change batches。若 v2 已在 Phase 3 签署，Phase 4 之后产生的内容不得回填为 v2。

每代 baseline 的四类工件必须独立：

| 工件 | 内容 | 可变性 | 引用方向 |
|---|---|---|---|
| immutable manifest | baseline id、supersedes、exact commit/working-tree digest、artifact inventory、digest、artifact class、mutability class、introduced_in、gate_scope、validator/catalog 输入 digest | owner 签署后不可改；不写 `superseded` 生命周期状态，不嵌 receipt digest | 被 receipt/coverage 与 signoff 引用 |
| receipt/coverage | 特定 profile 的运行结果、run id、输入 commit、baseline_id、manifest digest、证据与 cleanup/negative 结果 | 每次运行产生新文件；历史文件不可改 | 引用 manifest digest；不被 manifest 反向引用 |
| owner signoff | owner、时间、exact commit/digest、manifest digest、receipt/coverage hashes、accepted deviations、条件 | 签署后不可改；只能用新 signoff 处理新 baseline | 引用 manifest 与 receipt/coverage |
| supersession status index | 外部 append-only 状态索引：baseline_id、current/superseded、superseded_by、effective_at、signoff digest | 只追加新状态行；不改写已签 manifest/signoff | 引用 signoff digest；由它推导当前 baseline |

摘要方向必须保持单向：`manifest → receipt/coverage → owner signoff → supersession index`。禁止 manifest 与 receipt 摘要循环。新 baseline 生效后，旧 baseline 由外部状态索引推导为 `superseded`；旧 manifest/receipt/signoff 不删除、不改写、不追加状态字段。

manifest 中的 `supersedes` 是创建时声明的 lineage；外部 supersession index 中的 `current/superseded/superseded_by` 是 operational status。二者语义正交：manifest 不宣告自己当前是否生效，index 不回写 manifest。若 manifest lineage 与 index operational status 不一致（例如 index 指向非声明 successor、遗漏 supersession、重复 current），必须 fail-closed 并提交 owner review；不得以修改 index 为名将矛盾回填进已签 manifest。

### FB-02 保留 G1 历史不可改写，并要求历史 evidence 独立复验

- 不改写已签 G1 receipt/coverage/conformance/matrix/deviation/signoff。
- 不改写 versions 1–5 executable bytes，不为了当前工作区或本地测试通过而重算 reference digest。
- 旧 signoff 只证明其 exact scope，不扩大解释；无法独立复验不会追溯推翻原 signoff，但会阻止把它用作 in-place amendment 或新 baseline credit 的充分依据。

历史 evidence 必须区分四类判断，不得混用：

| 判断 | 含义 | 可用证据 | 不得替代为 |
|---|---|---|---|
| historical schema validity | 旧 receipt/coverage 是否符合其历史 schema/version/profile | exact commit 或历史 snapshot 中的 schema/validator | 当前 checkout 的 validator 结果 |
| historical evidence authenticity | 私有 receipt/coverage bytes、hash、run id、artifact binding 是否与签署时身份一致 | exact commit、历史 artifact snapshot、原私有 evidence digest | 当前重新生成的 receipt 或 runner 输出 |
| current candidate regression | 当前候选代码是否仍能重放/回归历史行为 | 当前 candidate 的 regression profile | 新 gate credit 或旧 evidence authenticity |
| owner signoff | owner 对 exact commit/digest/scope 的人为授权 | 独立 signoff 工件 | validator pass、review pass 或 candidate evidence |

旧 receipt 不得依赖当前 checkout 的 validator/runner/vectors 重算来证明 authenticity。独立复验至少需要：exact commit 可解析、历史 validator/runner/vector bytes 可取得、相关 artifact snapshot 可重算、私有 evidence digest 可对照。任一缺失时，结论是 `not_independently_revalidated`；涉及 in-place amendment 的例外路径必须 fail-closed。

### FB-03 G1-R 作为过渡底座 candidate

- 将 G1-R 的 data-driven catalog、sparse ledger、依赖拓扑应用顺序、profile/evidence 分离、versioned stub policy、frozen runner registry、session test profile、contract/vector-runner regression tests 与 Cordis 四 Protocol 作为 foundation-v2 的候选承载机制。
- 默认机制：不把 G1-R 单独签成 gate pass；foundation-v2 owner signoff 中必须包含独立的 `g1r_mechanism_acceptance` 小节/字段，绑定 exact input commit/tree digest、§4 scope matrix digest、负例/回归证据 digest 与 exclusions。该 acceptance 只表示这些承载机制可作为 foundation-v2 的过渡底座，不是 G1-R gate pass，也不给 G2 或后续 gate credit。
- 若 owner 明确要求独立 G1-R signoff，可作为条件替代；该独立 signoff 仍必须包含同等 scope/evidence/exclusions，并被 foundation-v2 signoff 引用。缺少嵌入的 `g1r_mechanism_acceptance` 且没有合格独立 signoff 时，foundation-v2 不得签认。
- G1-R 不授权 G2 业务实现，不创建 `schema_v2.sql`，不把 v7 变成已授权物理 migration，不修改 G0/G1 已签历史。

### FB-04 foundation-v2 evidence/profile 独立

- foundation-v2 必须使用新 receipt/coverage schema、domain separation、profile id 与 manifest，不复用 G1 v2 或 G1-R v3 schema，也不沿用 5/8/35 分区作为新 gate credit。
- G1 五向量可作为 regression suite 重跑，但 receipt 中必须标为 `historical_regression`，`credit=none`；不得计入 foundation-v2、G2 或后续 gate 的 pass count。
- `v29/migrations.py#0005_runtime_projection` 与 `docs/reviews/v29-g1-conformance.md#section10-schema-text` 两个 non-file artifact key 必须由 validator 独立重算，并补缺失、篡改、顺序/重复 marker、digest mismatch、非文件键被当作普通路径读取等负例。现有 file-binding 集合一致性检查不能视为已完成该闭环。

### FB-05 0006 默认 copy-on-write；in-place amendment 是严格例外

**默认策略**：保留 `docs/designs/v29-g0/sql/0006_wasm.sql` 的已签字节不动，新增明确 superseding 的 successor reference artifact 与新 manifest；旧字节留在历史和 baseline v1 中，新 artifact 在新 baseline 中声明 `supersedes` 关系。新 artifact 的具体路径、版本号与 digest 必须进入逐路径授权矩阵，不得在本文预设为已批准。

**例外策略**：只有以下条件全部满足，owner 才可逐路径批准一次集中、原子的 in-place pre-application amendment：

1. §6 的 target audit 同时具备 inventory completeness、当前 marker/object/residue 检查及足以支持未曾应用结论的 lineage evidence，并对所有受管 live target 给出 `proven_not_applied` 且无残留对象/遗留数据；仅观察到当前对象不存在不足以证明历史上从未应用；
2. owner 对 exact path、exact input digest、approved_action 与 exclusions 逐项批准；
3. 旧 exact commit、旧 freeze manifest/index、旧 validator、旧 artifact snapshot、旧 receipt/coverage 都能独立解析和复验；
4. amendment 不冻结仍属 PENDING-SPIKE 的 section/surface/CBOR digest 算法；
5. freeze index/manifest、validation summary、companion pins、G1 evidence 关系说明与相关 tests 在同一 change batch 中一致更新；
6. amendment 与 approval/FK、admission、P1/P4/P5 相关矛盾在同一 owner-approved batch 中处理，不碎片化修改。

任一条件缺失、证据不完整或审计结论为 `not_proven` 时，必须 copy-on-write。`not_proven` 禁止 in-place exception，但不禁止准备 copy-on-write successor reference artifact；准备或批准 copy-on-write 本身也不授权任何 target apply 或 remediation。即使 target audit 证明未应用，owner 仍可选择 copy-on-write；audit 只是 in-place 例外的必要条件，不是授权。

### FB-06 migration 版本治理

本条拆成两个授权子范围。以下归属是本文提出的 owner 决策结构建议，**不表示已经获得 owner 批准**：

| 子范围 | 内容 | proposed decision owner |
|---|---|---|
| 通用 migration/version governance | 全局 lifecycle、immutable history、唯一 orchestrator/ledger、禁止原地修改 0002、dependency-closed 规则、required/allowed-hole 通用语义 | OD-FB-01；owner 也可要求独立 governance decision |
| 具体 migration/version allocation | version 7/8+ 的具体分配、dependency graph、target profile 定义及各 profile 的 required/allowed-hole 实例；**不含 target application authorization** | OD-FB-05，第二批 |

#### 通用治理（proposed OD-FB-01 / governance decision scope）

- versions 1–5：signed executable baseline artifacts，immutable；其 per-target applied 状态只能由唯一 ledger 证明。
- 物理 migration 必须走唯一 orchestrator 与唯一 ledger；已应用版本不得回写。未知版本、未知 hole、重复版本、digest mismatch、missing dependency、object without marker、marker without objects 均 fail-closed。
- 版本 lifecycle 与 artifact status 正交，采用全局与 target 两层语义：

| 状态 | 层级 | 含义 |
|---|---|---|
| `reserved` | 全局 | owner/central catalog 为某主题保留号码；可以没有 artifact；不得应用 |
| `registered` | 全局 | version number 与 artifact identity（可为 reference-only）及 dependencies/mutability/profile 元数据已进入 owner-signed baseline 或 owner-approved central catalog；candidate 中的登记只是 proposed registration；registration 不隐含 executable artifact 存在，也不代表可应用 |
| `authorized-for-target` | target class | owner 对 exact version、exact artifact digest、target class/profile 明确授权应用 |
| `applied` | concrete target | 唯一 ledger 中 marker、objects、digest、dependencies 均在指定 target 验证一致 |

- 每个 target profile 的通用语义必须显式声明：
  - `required_versions`：该 target class 必须存在且 dependency-closed 的版本集合；required version 不得缺席；
  - `allowed_holes`：已注册但允许缺席的版本；缺席不构成缺依赖，其存在仍须满足全部授权、dependency、ledger、object 与 digest 约束；
  - `required_versions` 与 `allowed_holes` 必须互斥；
  - `forbidden_or_unknown`：未注册、未获得对应 target authorization，或不属于 `required_versions ∪ allowed_holes` 的版本 marker/object 均 fail-closed。
- **废止选项**：P2 草案中“owner 可宣布当前 0002 仍是 pre-release 可更正对象，并把新 DDL 并入 0002 本体”的选项自本文治理模型起废止。0002 属于已签 versions 1–5 历史；无论某 target 是否已有 marker，都不得原地修改其 signed artifact。若发现 target 状态异常，只能审计并以新 additive migration/copy-on-write artifact/独立 remediation decision 处理。

#### 具体版本分配（proposed OD-FB-05 / second-batch scope）

- version 6：`0006_wasm` 的 signed reference identity 生命周期状态是 `registered`；catalog 中 sparse/deferred entry 是 candidate mechanism 事实。它当前 **not authorized-for-target**；executable implementation 与 target apply 仍属 umbrella 原则范围内的 `decision_evidence_pending`/`activation_pending_preconditions`，不构成任何 target 的现时 apply authorization。
- version 7：`0007_cordis_kernel` 号码保持 `reserved`；现有 catalog 认识只构成 proposed registration，尚非 owner-signed/owner-approved registration。当前无已授权 `schema_v2.sql` 或可执行 artifact。
- version 8+：须由 owner 在中央 catalog 统一分配；P2 的三张 `v29_cordis` 表、P5 的 policy/approval 表与 P4 的 admission 对象不得自行抢号。
- 具体 version 7/8+ 分配、dependency graph、fresh/upgrade target profile 定义及各 profile 的 required/allowed-hole 实例均属第二批 OD-FB-05；foundation-v2 不得提前冻结这些实例。OD-FB-05 的批准**不产生 `authorized-for-target` 状态**；具体 migration application authorization 必须由独立 owner decision 绑定 exact executable artifact digest、version、target class/profile 与适用条件后授予。

示例（仅解释通用语义，不授权具体分配）：G1 已签 receipt/coverage 所涉 scratch target 的 historical required versions 是 `{1,2,3,4,5}`，version 6 deferred 且未应用；未来若 owner 批准 fresh G2 target profile，才可能定义 required `{1,2,3,4,5,7}`、allowed hole `{6}`。该未来例子不是当前裁决。

### FB-07 G2–G8 合同版本化

- 稳定底座：owner approval/independent review/signoff 规则、exact bytes/digest/commit 绑定、历史 evidence 不可改写、candidate evidence 不得冒充 gate pass、唯一 migration orchestrator/ledger、单一权威、authority matrix、fail-closed 规则。
- 可演进层：exec seam、obligation API、CBOR profile、Wasm admission/capability、G4 interaction/delivery/terminal publication、host import/capability/reentry。
- 后续合同修订使用版本化 increment/errata 或新合同 artifact，不回写旧 G0/G1 签名文本，不以无限 overlay 形成双重真相。
- 每个 gate 按“合同增量 → migration/catalog → 实现 → evidence → independent review → owner signoff”的顺序推进。

### FB-08 Spike 与 change batch 解耦

- 只关闭当前 change batch 依赖且影响其拟冻结内容的 PENDING-SPIKE。不得因为一个 spike 完成就概括宣称全部 Wasm/CBOR/ABI 未知项关闭，也不得为了赶 baseline 冻结未验证算法。
- 本文使用明确 spike ID：`W1-ABI`、`DIG-SECTION`、`DIG-SURFACE`、`CBOR-GOLDEN`、`MIG-DRYRUN`；P3/P4 仅是并行草案包 ID，不作为 spike 关闭单位。
- 与 foundation-v2 治理/承载机制无关的 `W1-ABI`、`DIG-SECTION`、`DIG-SURFACE`、`CBOR-GOLDEN` 不阻塞 v2 本身；但任何依赖其输出的 0006/Wasm/admission/approval profile 不得进入 v2。`MIG-DRYRUN` 是 foundation-v2 candidate 的必需前置验证；即便 OD-FB-07 获批准，也仅允许 disposable PostgreSQL scratch 中的机制 dry-run/negative tests。
- 若 Phase 3 已签 foundation-v2，Phase 4 之后处理的 0006/Wasm batch 属于 foundation-v3 或后续代次；实施路线必须保持该边界。

### FB-09 公共 change flow 与逐路径授权

任何 frozen/baseline artifact 的修改必须走公共 change flow：

1. 变更包保持 owner decision pending draft，不直接改冻结件；
2. 标明影响 artifact、mutability class、是否 pre-application、是否影响已签 evidence、依赖哪些 target audit 或 PENDING-SPIKE；
3. owner 按批次和逐路径矩阵裁决；
4. 只关闭本 batch 需要的 spike；
5. 生成新 candidate baseline；
6. validator/static contracts 全绿；
7. 按各自经 owner 批准的 exact verification plan，对 final candidate 执行适用的 accept/profile verification；只有 migration mechanism verification 子集适用 §8.1 `MIG-DRYRUN` limited verification exception，其他验证须具备独立明确的 execution authority；
8. independent review；
9. owner 对 exact commit/digest signoff；
10. 外部 supersession index 追加新状态，旧 baseline 不删除、不改写。

每个 batch 必须填写 §9.2 的逐路径授权矩阵；缺 `decision_id`、exact input digest、preconditions 或 exclusions 的路径不得实施。

## 4. G1-R scope matrix

下表是采纳 G1-R 为过渡底座时必须逐项审查的范围。`包含` 只表示可作为 candidate mechanism 进入 foundation-v2 评估，不表示已经 owner-approved 或 gate pass。

| 项 | 具体对象/路径 | 包含/排除 | 处置与边界 |
|---|---|---|---|
| data-driven migration catalog/registry | `v29/migrations.py` 的 `MIGRATION_CATALOG`、`RegistrarBinding`；`v29/cordis/migrations.py`；`v29/exec/migrations.py` | **包含** | 作为过渡承载机制评估；catalog 认识 v6/v7 不等于授权应用 v6/v7 |
| sparse ledger 与依赖拓扑 | `_validate_ledger`、`_application_order`、dependency metadata | **包含** | 可评估 sparse hole/missing dependency/object-marker fail-closed；不授权任何新物理 migration |
| profile/evidence 分离 | 默认 v2 与 `--profile g1-r` v3 receipt/coverage | **包含但限过渡** | v3 仍沿用 G1 5/8/35 分区；foundation-v2 必须新建 schema/domain/profile |
| versioned stub policy | `G1_FAIL_CLOSED_STUB_POLICY`、34 个旧 stub body | **包含** | 旧 stub 逐字节不变；新 sparse step 不受旧 policy 误约束 |
| frozen runner registry | `_load_step_registry(profile="g1")`、`_g1_registry_view`、`v29/g1_vector_runner.py` | **包含** | 只固定 G1 closed-vector regression；live sparse registry 不得改变历史五向量 |
| session G1/G1-R test profile | `v29/tests/test_session.py` default inert profile 与 `--profile g1-r` structural profile | **包含** | 是测试/结构约束，不是 G4 runtime 实现或 gate pass |
| contract/companion validator regression tests | `v29/tests/test_contracts.py` | **包含为 candidate regression/validation tests** | 承载 companion pins、v2/v3 validator shape、sparse negatives 与 frozen registry assertions；只作回归/负例证据，不产生 gate credit |
| G1 vector runner regression gate | `v29/tests/test_g1_vector_runner.py` | **包含为 historical regression gate** | 承载 G1 五向量 runner regression 与 frozen runner behavior 断言；结果必须标为 `historical_regression`、`credit=none` |
| Cordis 四 Protocol | `CordisCommandPort`、`CordisQueryPort`、`CordisDriverPort`、`CordisSessionCommandPort` in `v29/cordis/ports.py` | **包含为类型骨架** | 纯 Protocol、无连接、无表写授权；不是 G2 command/business implementation |
| README | `v29/README.md` G1-R addendum 与命令说明 | **包含为 candidate 文档** | 明确非 signoff；不得改写为 gate pass |
| G1-R 评审工件 | `docs/reviews/v29-g1-r-conformance.md`、`-conformance-matrix.md`、`-deviation-ledger.md` | **包含为 candidate evidence/review** | 不回写 G1 signoff，不关闭 D2/D4–D10 |
| `schema_v2.sql` | 未来 Cordis G2 schema artifact | **排除** | 当前不存在已授权 artifact；不得借 G1-R 创建或注册实施 |
| G2 业务实现 | lifecycle/inverse/events/scanner、command 实现、reconcile/event/dedupe 等 | **排除** | 属 G2 change batch；G1-R 不得夹带 |
| 已签 schema/contract 业务语义 | `v29/cordis/schema_v1.sql`、`v29/exec/schema_v1.sql`、`v29/contracts/envelope.py`、`v29/exec/seam.py` | **排除修改** | 只作历史/回归输入；修补必须走新 artifact 或 errata/v2 |
| runtime 业务实现 | `v29/runtime/session.py`、`worker.py`、`gateway.py` 实质 G4 改造 | **排除** | 只允许 session test profile 的结构性检查演进 |
| Wasm artifact/executor | future/absent implementation tree `v29/wasm/**`（当前不存在；此处不是现存路径事实）、future executable version 6 implementation（当前缺席；implementation `decision_evidence_pending`/`activation_pending_preconditions`）、`0006` amendment | **排除** | 属 0006/Wasm v3+ batch 与独立 owner 裁决；G1-R 不得把该未来树或未来 executable 当作已有实现引用 |
| production/manual target 修改 | 任何持久数据库、生产库、手工数据库 | **排除** | 当前第一批不激活 live target connection；未来 live read-only audit 属 umbrella 原则范围但仍需独立 decision/evidence/activation；禁止写 |
## 5. foundation-v2 evidence 与历史复验要求

### 5.1 新 profile 最低要求

foundation-v2 candidate 的 profile 至少要定义：

- 新 `schema_id`、整数 schema version、domain separation constant、profile id、manifest id/digest；
- 新 vector partition/coverage domain，不复用 G1 `5/8/35` 作为 credit；
- `historical_regression` 与 `current_gate_credit` 两类结果的机器可区分字段；
- receipt/coverage 只单向引用 manifest digest，不让 manifest 嵌入 receipt digest；
- non-file artifact key 的独立重算规则、键类型与负例；
- validator runner identity、exact input snapshot/digest 与 current candidate regression 的区分。

### 5.2 Non-file artifact key 闭环

| key | 独立重算来源 | 必备负例 |
|---|---|---|
| `v29/migrations.py#0005_runtime_projection` | registry 中 version 5 embedded executable step digest；与 signed G1 executable digest pin 对照 | 缺失 key、digest mismatch、把普通文件 SHA256 冒充 embedded digest、registry step 缺失/替换、大小写/非 hex digest |
| `docs/reviews/v29-g1-conformance.md#section10-schema-text` | begin/end marker 间 exact bytes；marker 自带 digest 与重算 digest 对照 | begin/end 缺失、重复、顺序颠倒、空 body、marker digest mismatch、把整文件 digest 冒充 section digest、把该 key 当普通路径读 |

这些负例是 foundation-v2 candidate 的前置验证项；当前 G1-R v3 evidence 不自动满足。

### 5.3 历史 evidence 独立复验包

复验包最低内容：

1. exact commit `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5` 或 owner 指定历史 commit；
2. 该 commit 下的 validator、runner、vectors、freeze index、validation summary、companion pins；
3. 签署时 receipt/coverage 私有 bytes 的 digest 对照；
4. 历史 schema validity、historical evidence authenticity、current candidate regression、owner signoff 四项分离结论；
5. 无法复验项及原因；不得用“当前测试通过”补齐历史 authenticity。

### 5.4 `g1r_mechanism_acceptance` 与 foundation-v2 signoff 的默认关系

默认不单独签署“G1-R gate pass”。foundation-v2 owner signoff 必须包含独立的 `g1r_mechanism_acceptance` 小节/字段，至少绑定：

1. exact G1-R input commit/tree digest 与工作树 digest 规则；
2. §4 scope matrix 的版本/digest，逐项包含/排除结论；
3. `MIG-DRYRUN` disposable PostgreSQL scratch 机制 dry-run/negative evidence digest；
4. `v29/tests/test_contracts.py` 与 `v29/tests/test_g1_vector_runner.py` 的回归/负例 evidence digest；
5. non-file artifact key 独立重算与负例 evidence digest；
6. exclusions：不是 G1-R gate pass、不计 G2+ credit；`schema_v2.sql`、G2 业务实现、version 6/7 target apply 与 0006 amendment 不属于 G1-R acceptance scope，未来仍 exact change-batch `decision_evidence_pending`/`activation_pending_preconditions`；
7. accepted deviations 与未决项；任何未决项不得影响拟冻结机制。

若 owner 明确要求独立 G1-R signoff，它可替代嵌入小节，但必须含同等字段，并由 foundation-v2 signoff 以 digest 引用。无论是嵌入还是独立形式，acceptance 都只覆盖过渡承载机制，不扩张到 G2 业务语义或后续 gate credit。

## 6. 0006 路径策略与 target audit

### 6.1 决策树

```text
target audit 是否覆盖完整受管 target 清单？
  否/不确定 → fail-closed → copy-on-write；不得 in-place
  是 → 是否所有 target 均 proven_not_applied 且无残留对象/遗留数据？
    否/不确定 → fail-closed → copy-on-write；不得 in-place
    是 → owner 是否逐路径、exact digest 明确批准 in-place 例外？
      否 → copy-on-write
      是 → 仍需历史 snapshot 独立复验与 spike 边界满足；否则 copy-on-write
```

copy-on-write 不因“0006 在 G1 已签 receipt/coverage 所涉 scratch 中 deferred/not applied”而省略新 manifest。已签 receipt/coverage 只证明该 ephemeral scratch 数据库在 evidence 记录时的声明状态，不证明所有受管 target。`not_proven` 只禁止 in-place exception，不禁止在第二批证据齐备后准备 copy-on-write successor artifact；copy-on-write 也不授权 target apply/remediation。

### 6.2 当前可识别的 target 清单与完整性缺口

本文所称**受管 target**包括：任何计划由唯一 V29 migration orchestrator/ledger 管理的数据库、任何已经出现 `v29_migrations.schema_migrations` 或 V29 schema/object 的数据库、以及 owner/operator 声明可能手工或绕出 orchestrator 应用过 V29 migration/reference SQL 的数据库。scratch-historical target 只用于 evidence authenticity 复验；持久、手工和仓库外 target 必须进入 inventory 或有书面排除理由。

| target/class | 当前材料可确认状态 | 0006 证据 | 审计处置 |
|---|---|---|---|
| G1 已签 receipt/coverage 所涉 scratch target（run `fc6f655b-94d5-4af8-8e46-4c34313688e5`） | disposable PostgreSQL scratch；证据称已销毁 | receipt 绑定 applied versions 1–5、deferred 0006 | 只做历史 evidence authenticity 复验；不是 live target audit |
| G1-R default scratch target（run `0d57853b-e7b2-4577-ae77-4b1fec992042`） | disposable PostgreSQL scratch；证据称已销毁 | v2 evidence，applied versions 1–5、deferred 0006 | 同上 |
| G1-R profile scratch target（run `7b4f1fa1-f423-478e-919f-9e6ba1f4735a`） | disposable PostgreSQL scratch；证据称已销毁 | v3 candidate evidence，applied versions 1–5、deferred 0006 | 同上 |
| owner/operator 登记的持久受管 target（dev/staging/prod/shared） | **现有材料未给出完整清单** | 未知 | 必须补齐 inventory 后逐 target 只读 audit |
| 仓库外、手工、开发者本地或历史实验 target | **现有材料不能枚举** | 未知 | owner/operator 必须声明纳入或明确排除理由；无法证明完整性则 audit 不闭合 |
| 未来 target | 尚不存在 | 不适用 | 只能在版本 `authorized-for-target` 后应用；应用前也必须按 profile 验证 |

结论：现有材料只能证明特定已销毁 scratch 数据库在已签 receipt/coverage 中的声明，不能证明所有受管 target 未应用 0006。OD-FB-03 因此必须等第二批裁决。

### 6.3 只读 target audit 最低步骤

本节是 live target audit 的后续执行规范。当前第一批 OD-FB-07 范围只包括 offline target inventory assessment 与历史 evidence 复验；live managed/persistent/manual/production target connections 与网络访问不在该 offline scope 内，但它们属于 umbrella authorization 原则覆盖范围内的高风险事项，未来使用仍 `decision_evidence_pending`/`activation_pending_preconditions`，必须另有明确 owner decision 与 action-specific activation。无论何时，audit 本身都不是 migration、不修复数据、不删除残留对象。

1. **冻结 inventory**：记录审计开始时间、target inclusion criteria、owner/operator 提供的 target 清单、排除项及理由、审计人、exact audit tool/commit/digest、inventory revision identity/digest 与 completeness evidence。inventory 不完整或不能证明覆盖受管 target 时，overall 只能是 `not_proven`。
2. **只读连接约束**：使用只读 role 或显式 read-only transaction；设置短暂 `statement_timeout`；禁止 DDL/DML/migration/cleanup；外部 IO 前后不得持有打开的业务事务。
3. **ledger/lineage 核查**：读取 `v29_migrations.schema_migrations` 的 `(version,name,digest,applied_at)`；识别版本 6 marker、unknown higher version、duplicate/partial marker、legacy/current/mixed lineage、missing dependency；只输出状态、计数与 digest，不输出 DSN/secret。
4. **0006 残留对象审计**：检查 `pgagent_wasm` schema 及 `artifact`、`artifact_build`、`artifact_approval`、`artifact_build_attestation`、`query_registrations`、`step_receipts`、`step_query_logs` 是否存在；检查相关 constraint/FK/default privilege/GRANT 残留。roles 由 0001 创建，不能单独作为 0006 residue，但若对象/grants 存在必须记录。
5. **marker/object 双向核查**：有 version 6 marker 但对象缺失、无 marker 但对象存在、对象 digest/name 与 catalog 不匹配，均为异常。
6. **遗留数据审计**：如对象存在，只统计行数、关键 digest/null digest 计数和 constraint 状态；不得输出 artifact bytes、SQL text、prompt/content、secret 或业务数据。缺失任一 digest 的 approval 类记录只能标记 `needs_reapproval`，不得回填。
7. **时间点与 lineage**：记录 inventory freeze time、每个 target 的 audit start/finish、server version、snapshot/transaction isolation 说明、支持“未曾应用”结论的 lineage evidence 及其 digest；跨 target 结果不得混成同一时间断言。仅观察到当前 marker/object 不存在，不足以证明历史上从未应用。
8. **防控措施与有效期**：audit 期间冻结相关 target 的 migration 应用窗口，并记录 freeze scope、valid-until 与终止条件。若发现残留，target 标为 `quarantined_for_remediation`，不得在本 audit 中清理；后续修复必须另获 owner decision。
9. **失效与降级**：in-place exception 所依赖的 inventory、migration freeze 与 audit evidence 必须在 amendment 生效前保持有效。发生新增 target、相关状态变化、freeze 解除、inventory revision 变化或 evidence 失效时，必须重新审计；无法重新证明时结论降级为 `not_proven`。

### 6.4 Audit 输出最低内容/模板

```yaml
audit_id: <required>
audit_schema: v29-0006-target-audit-v1
audit_started_at: <rfc3339>
audit_finished_at: <rfc3339>
inventory_frozen_at: <rfc3339>
inventory_revision_digest: <sha256-or-signed-inventory-reference>
migration_freeze_scope: <targets-or-none>
migration_freeze_valid_until: <rfc3339-or-explicit-condition>
auditor: <required>
audit_tool:
  commit: <exact-commit>
  digest: <sha256>
inventory_completeness:
  declared_complete: <true|false>
  included_targets: <count>
  excluded_targets:
    - target_ref: <pseudonym-or-owner-label>
      reason: <required>
  completeness_evidence: <hash-or-reference>
targets:
  - target_ref: <owner-label-or-pseudonym>   # 不记录 DSN/host/port/secret
    target_class: <persistent|manual|scratch-historical|other>
    audit_started_at: <rfc3339>
    audit_finished_at: <rfc3339>
    server_version_num: <integer-or-unavailable>
    snapshot_isolation: <transaction/snapshot isolation statement-or-not_applicable>
    lineage_evidence_digest: <sha256-or-not_available>
    grant_fk_privilege_check_result: <pass|fail|not_applicable|error>
    evidence_validity_status: <valid|expired|superseded|invalidated|not_applicable>
    ledger:
      schema_migrations_present: <true|false>
      rows:
        - version: <int>
          name: <string>
          digest: <sha256>
      version_6_marker: <present|absent|unknown>
      lineage_class: <current|legacy|mixed|unknown|not_applicable>
      anomalies: <list>
    residue:
      pgagent_wasm_schema: <present|absent|unknown>
      objects:
        artifact: <present|absent|unknown>
        artifact_build: <present|absent|unknown>
        artifact_approval: <present|absent|unknown>
        artifact_build_attestation: <present|absent|unknown>
        query_registrations: <present|absent|unknown>
        step_receipts: <present|absent|unknown>
        step_query_logs: <present|absent|unknown>
      object_without_marker: <true|false|unknown>
      marker_without_objects: <true|false|unknown>
      rows_or_count_digests: <hash-or-summary-reference>
      anomalies: <list>
    result: <proven_not_applied|applied_or_residue|inconclusive|error|historical_evidence_only|not_applicable>
    evidence_digest: <sha256>
overall_conclusion: <proven_not_applied|not_proven>
fail_closed_reasons: <list>
public_report_digest: <sha256>
```

公开报告只含状态、计数、hash、pseudonym/owner label；不得包含 DSN、host、port、socket、password、provider key、Authorization、prompt/content/reasoning 或业务行内容。`scratch-historical` 条目只能作为历史 evidence 输入，结果必须标为 `historical_evidence_only` 或 `not_applicable`；不得把已销毁 scratch 冒充 live audit target，也不得用其代替 live target 的 `proven_not_applied`。若 `inventory_completeness.declared_complete` 不是 `true`，或任一受管 live target 不是 `proven_not_applied`，或任一所需 lineage/freeze/evidence validity 字段缺失/失效，overall 必须是 `not_proven` 并 fail-closed。

## 7. 版本治理矩阵

### 7.1 当前版本语义（描述，不授权新动作）

lifecycle 与 artifact status 正交：lifecycle 说明版本号/artifact identity 在治理与 target 维度走到哪里，artifact status 说明存在的是 signed executable、signed reference、proposed registration 还是缺失 artifact。二者不得互相隐含。

| version | step | lifecycle status | artifact status | target 状态 | 治理结论 |
|---:|---|---|---|---|---|
| 1–5 | `0001`–`0005` | `registered` in signed G1 baseline | signed executable baseline artifacts；immutable | G1 已签 receipt/coverage 所述 scratch 中 applied；持久 target 需逐 target 核查 | 不得原地修改；历史 digest 不重算 |
| 6 | `0006_wasm` | `registered` reference identity；**not authorized-for-target** | signed reference artifact 存在；executable implementation 缺席且仍 `decision_evidence_pending`/`activation_pending_preconditions`；catalog entry 是 sparse/deferred candidate mechanism | 当前未获 target apply authorization；future apply 仍 `decision_evidence_pending`/`activation_pending_preconditions`；G1 已签 receipt/coverage 所述 scratch 未应用 | 默认 copy-on-write；in-place 仅严格例外 |
| 7 | `0007_cordis_kernel` | `reserved` | catalog candidate 仅构成 proposed registration；无 owner-signed/owner-approved executable artifact 或 `schema_v2.sql` | 未获任何 target apply authorization | 不得抢用/复用；G2 artifact 需独立 batch |
| 8+ | 未分配 | not yet reserved/registered | 无中央 owner 分配的 artifact identity | 不适用 | P2/P4/P5/G2+ 不得自行抢号 |

### 7.2 required versions 与 allowed holes 规则

- `required_versions` 必须 dependency-closed；缺任一 required marker/object 即 fail。
- `required_versions` 与 `allowed_holes` 必须互斥；任何交集都是 profile definition error 并 fail-closed。
- `allowed_holes` 只允许 owner/central catalog 已注册的 hole；未知 hole 不允许。
- allowed hole 的“缺席”不 fail；allowed hole 的“存在”仍要求它已 `authorized-for-target` 且 marker/object/digest/dependencies 一致，否则 fail。
- 若 version `X` 依赖 version `Y`，`X` 成为 required 时 `Y` 也必须在 required closure 内。如需替代依赖，必须先在 owner-approved dependency graph 中正式声明等价依赖并重新验证 closure；不得通过临时 waiver 跳过已登记的 required dependency，也不得以版本号大小代替依赖。
- fresh install 与 upgrade target 可有不同 profile，但必须共用唯一 orchestrator/ledger，并在 receipt 中明确 target profile。具体 profile 实例属于 OD-FB-05 第二批。

## 8. Spike 关闭矩阵

| spike ID | 影响内容 | 哪个 batch 需要 | foundation-v2 是否需要 | 关闭标准 |
|---|---|---|---|---|
| `W1-ABI` | WIT/resource ABI、executor fresh/reentry、`InstancePre` 是否仍禁止共享 | 仅 0006/Wasm ABI 或 executor shape batch | **否**；v2 不冻结 ABI | S1–S6 均有 GO/NO-GO/INCONCLUSIVE、锁定工具链、abuse matrix、后续健康证明；有利结果也不自动解除共享禁令 |
| `DIG-SECTION` | `section_digests` 编码、admission profile、artifact admission DDL、依赖它的 approval/load | 0006/Wasm admission batch | **否**；v2 不冻结算法 | golden corpus、篡改检测、锁定版本内重算稳定；跨版本未证明则 fail-closed |
| `DIG-SURFACE` | `surface_digest` normalized representation、admission profile、approval/load 信任链 | 0006/Wasm admission batch | **否**；v2 不冻结算法 | resolved type/resource corpus、工具版本矩阵、不可重算负例 |
| `CBOR-GOLDEN` | `v29-cbor-profile-v1`、host canonicalize receipt/evidence digest | CBOR 落位 batch（OD-FB-06） | **否**；v2 不冻结 CBOR profile | integer/key order/indefinite/duplicate/UTF-8/float/NaN/-0/tag/bignum/unknown field 正负例 |
| `MIG-DRYRUN` | foundation-v2 的 catalog/ledger/profile 机制 | foundation-v2 candidate 准备 | **是** | 仅在 §8.1 limited verification exception 与 owner 批准的 exact scope 内执行 mechanism dry-run/negative tests：apply/replay/missing dependency/unknown version/digest mismatch/object without marker/marker without objects 全绿；scratch 不持久化、不得复用为 managed target |

### 8.1 `MIG-DRYRUN` limited verification exception

OD-FB-07 经 human owner 对 exact verification plan、输入 digest、test-only harness、fixture identities、scratch roots 与 report paths 明确批准后，仅允许在**本地、隔离、一次性、非持久化且不可复用为 managed target** 的 PostgreSQL scratch 中验证现有 migration orchestrator、catalog、dependency resolution、ledger 与 fail-closed 机制。

此范围内允许对已逐项列入验证输入清单的既有 executable migration bytes/inputs 或 synthetic test-only fixture migrations 进行 scratch-only apply、replay 及 negative tests。该例外不构成新 executable schema/migration implementation 授权，不允许执行 reference SQL，不允许修改 signed executable bytes，不允许将 fixture 注册到 central catalog，也不允许 version 6/7 target apply。

所有数据必须为 synthetic；不得访问真实 provider、外部网络、managed/persistent/manual/production target 或业务数据。允许按事先批准的 scratch lifecycle 自动释放或销毁本次验证独占创建的 disposable environment；该权限不包括任何已有数据库、managed target、历史 evidence 或外部对象的 destructive cleanup。

`MIG-DRYRUN` 输出仅为 mechanism verification evidence，不产生 migration deployment authorization、algorithm freeze、baseline signoff 或 gate credit。任何超出上述范围的数据库动作均须独立 owner decision。

Phase 1 `MIG-DRYRUN` 只能证明其 exact tested input 的机制行为。若 Phase 2 candidate 改变被验证的机制、输入或 profile，必须针对 final candidate 补充对应验证；不得把 Phase 1 结果自动当作 later exact foundation-v2 candidate 的完整运行证据。若 final candidate 的 exact input、fixture、harness、profile 或执行范围超出既有批准范围，必须先取得更新后的 verification authorization，再执行补验。

只有影响当前 batch 拟冻结内容的 spike 才能阻塞该 batch；反之，spike 未完成时不得把依赖其输出的内容塞进当前 baseline。

## 9. 公共 change flow 与逐路径授权矩阵

### 9.1 FB 条款与 OD-FB 映射

| FB 条款 | 主要内容 | 直接关联 owner decisions | 备注 |
|---|---|---|---|
| FB-01 | 分代 baseline、生命周期分离 | OD-FB-01 | 治理前提 |
| FB-02 | G1 历史不可改、evidence 独立复验 | OD-FB-01、OD-FB-07 | OD-FB-07 只授权复验/audit 等受限验证，不授权改写 |
| FB-03 | G1-R 过渡底座 | OD-FB-02 | 仍需 candidate 验证与 `g1r_mechanism_acceptance`；不是 G1-R gate pass |
| FB-04 | foundation-v2 evidence 独立 | OD-FB-01、OD-FB-02 | 无单独实施授权；进入 baseline 准备 |
| FB-05 | 0006 copy-on-write 默认/例外 | OD-FB-03、OD-FB-04、OD-FB-07 | OD-FB-07 先授权 audit/dry-run/spike；第二批裁路径 |
| FB-06 | migration 版本治理 | 通用治理归 OD-FB-01（或独立 governance decision）；具体分配归 OD-FB-05，间接 OD-FB-03/04 | 本文只提出归属；owner 未批准前不构成授权 |
| FB-07 | G2–G8 合同版本化 | OD-FB-01、OD-FB-05、OD-FB-06 | 具体 gate 另裁 |
| FB-08 | spike 与阶段解耦 | OD-FB-07，间接 OD-FB-03/04/06 | 防 Phase 4 回填 v2 |
| FB-09 | change flow/逐路径授权 | 全部 OD-FB | 矩阵未填满不得实施 |

### 9.2 逐路径授权矩阵（必填模板 + 当前待决行）

`approved_action` 使用 §0.1 状态机，不再把 owner umbrella authorization、activation 与 evidence-gated decision 混写成一个 `<pending>`。`exact input digest` 必须覆盖 change request、目标文件当前 bytes、相关 audit/spike report 与 contract inputs 的 digest 集合，不能只是一个含糊 commit-ish。摘要顺序必须分离三类对象：

1. `pre_decision_input_bundle_digest` 只绑定审批前已存在且固定的输入；当前 digest 为 `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`。pre-fill decision record exact bytes 在填写后不能从当前路径回放，这是 input manifest 登记的 known limitation。
2. decision output 是 owner umbrella authorization 记录后的决策记录、逐路径矩阵及对 pre-decision bundle 的引用；它不得反向成为 pre-decision input。activation 时读取 current post-decision artifact set 的 exact digests（由 detached digest artifact 固定）。
3. `decision_bundle_digest` 在 owner umbrella authorization record 与 preparation artifact set 固定后计算，绑定 decision record、approved path matrix、verification plan、scope-matrix snapshot 与 pre-decision bundle 引用；其自身 digest 字段必须排除于被摘要内容之外，或由独立 detached digest artifact 承载。

第一批决策的 input bundle 必须是 pre-decision bundle，不得包含或自引用 decision 输出文本。`<decision_evidence_pending>` 表示对应 batch/change decision 尚无足够证据且未批准；`<activation_pending_preconditions>` 表示 umbrella 已覆盖但 exact activation record/即时确认/fixture digest/no-go 前置未完成；只有真正越权或范围外动作才是 `not_authorized`。

| decision_id | approved_action | baseline_id | gate_scope | paths + Create/Modify/Delete | exact input digest | preconditions | exclusions |
|---|---|---|---|---|---|---|---|
| OD-FB-01 | `umbrella_authorized; not_activated`：接受 G1 不可改写 + 分代 baseline 治理 + 通用 migration/version governance | n/a（治理） | G0/G1 + generic migration governance | 无实施路径；本准备批次只覆盖决策记录、授权记录、input manifest、verification plan、prestart runbook、scope-matrix snapshot 与 detached digest artifacts；未来 L1 change application 的 exact C/M/D rows 仍为 `activation_pending_preconditions` | `pre_decision_input_bundle_digest=3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670` | owner umbrella authorization 已记录；G0/G1 signoff、freeze inventory、authority/design inputs 固定在 input bundle；通用/具体版本治理边界已明确；任何后续执行动作须先完成 activation | 具体 version 7/8+ 分配、target authorization、P1/P2/P4/P5/0006 实施、managed/persistent target migration apply、executable schema/migration implementation 与 gate pass 均为 `decision_evidence_pending`；真正越权动作 `not_authorized` |
| OD-FB-02 | `umbrella_authorized; not_activated`：采纳 G1-R 承载机制为过渡底座 candidate，并要求后续 `g1r_mechanism_acceptance` | candidate `v29-foundation-baseline-v2` | G1-R mechanism / foundation-v2 preparation | 当前 preparation artifacts only：M `docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md`；C `docs/reviews/v29-fb-batch1-owner-authorization-2026-12-15.md`、`docs/reviews/v29-fb-batch1-pre-decision-input-bundle-2026-12-15.md`、`docs/reviews/v29-fb-batch1-verification-plan-2026-12-15.md`、`docs/reviews/v29-fb-prestart-preparation-2026-12-15.md`、`docs/reviews/v29-fb-batch1-decision-bundle-digest-2026-12-15.txt`、`docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md`；future baseline-prep C/M/D rows remain `activation_pending_preconditions` | `g1r_commit=cb389bcf5e65ef74667bd8ee8599f8f584d60d60; scope_matrix_canonical_sha256=a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460; scope_matrix_snapshot_sha256=e9cb3f97c7cd0b7dce8b25e2c4a19dc9516f8729d9e9481c7551be84acc298eb; pre_decision_input_bundle_digest=3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670` | Candidate preparation 前只要求固定 exact G1-R input、§4 scope matrix canonical digest、授权路径与验证计划。§4/§5 工件、`MIG-DRYRUN`、§12.1 验证及 independent review 是 foundation-v2 acceptance/signoff 前置条件，不是批准 candidate preparation 的前置条件 | 不是 G1-R gate pass；不给 G2 credit；`schema_v2.sql`、G2 业务实现、P1/P2/P4/P5、0006 amendment、version 6/7 target apply 均为 `decision_evidence_pending`；真正越权动作 `not_authorized` |
| OD-FB-07 | `umbrella_authorized_but_not_activated; activation_pending_preconditions`：授权受限 verification subscopes：offline target inventory assessment、历史 evidence 独立复验、本地 disposable PostgreSQL `MIG-DRYRUN` mechanism verification、foundation-v2 offline static/profile/regression/non-file/G1-R scope/runner/session verification subscopes、offline synthetic `W1-ABI`/`DIG-SECTION`/`DIG-SURFACE`/`CBOR-GOLDEN` spikes | n/a（verification） | offline verification / disposable scratch only | exact rows are verification plan §2 canonical path matrix rows; `path_matrix_digest=74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3`；scratch-only harness/fixture bootstrap paths included; no managed-target migration implementation | `verification_plan_sha256=46ff21ed4489824109bd2d1d1d3bca9b16b8277958bed09e495d034e3d3abdda; pre_decision_input_bundle_digest=3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670; path_matrix_digest=74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3` | 每项子验证启动前必须具备 exact activation record、即时 owner confirmation、tool commit/digest、harness/fixture digest、clean scratch root/report path、文件操作矩阵、隔离与非持久化约束、测试输入 allowlist、失败退出与证据保留规则；未满足时状态为 `activation_pending_preconditions`，不是 `not_authorized` | live target connections、外部网络、真实 provider、managed/persistent target migration apply、executable schema/migration implementation、生产写、已有对象 destructive cleanup、算法冻结、P1/P2/P4/P5/0006 实施不在 OD-FB-07 offline scope 内；未来使用仍 `decision_evidence_pending`/`activation_pending_preconditions`；真正越权动作 `not_authorized` |
| OD-FB-03 | `<decision_evidence_pending>`；第二批裁决：copy-on-write 或严格例外 in-place | `v29-foundation-baseline-v3+` | G0/G5/0006 contract | 默认：C `<new 0006 reference artifact>`、C `<new manifest>`；例外才考虑 M `docs/designs/v29-g0/sql/0006_wasm.sql` | `<decision_evidence_pending: current 0006 bytes + audit + spike + batch digest>` | copy-on-write：audit report/完整性结论已记录、历史复验状态已记录、spike 边界明确、逐路径授权完整、不改旧签字节；in-place exception 另须满足 FB-05 全部六项条件，包括 `proven_not_applied`、无残留、历史独立复验成功 | 提前冻结 PENDING-SPIKE 属越权 `not_authorized`；managed/persistent target migration apply 仍 `decision_evidence_pending`/`activation_pending_preconditions` |
| OD-FB-04 | `<decision_evidence_pending>`；第二批裁决 approval placement/FK | `v29-foundation-baseline-v3+` | G0/G5 approval trust chain | `<decision_evidence_pending exact file paths>`；proposed object-level disposition 可包含 `D<object: candidate artifact_approval + two FK definitions>`，但仅在 owner 批准的 0006 artifact batch 内生效 | `<decision_evidence_pending: same batch input digests>` | OD-FB-03 同批一致；无 dangling FK；approval placement 唯一；含 object Delete 时必须同时列出所在 file path | 不把 admission 当 approval；不回填缺失 digest；P5 implementation 仍 `decision_evidence_pending`/`activation_pending_preconditions` |
| OD-FB-05 | `<decision_evidence_pending>`；第二批裁决具体 version 7/8+ 分配、dependency graph、target profile 定义、required/allowed-hole 实例 | `v29-foundation-baseline-v3+`（v2 至多已含通用治理规则，不回填具体分配） | concrete migration version allocation only | `<decision_evidence_pending: central catalog/manifest rows only>` | `<decision_evidence_pending: version allocation input digest>` | owner-reviewed central catalog proposal；dependency matrix；required/allowed-hole matrix；target profile 定义明确；`target_application_authority` 明确保留给独立 owner decision | 不复用 6/7；不抢 8+；不产生 `authorized-for-target`；物理 migration implementation/apply 仍 `decision_evidence_pending`/`activation_pending_preconditions`；不处理已由第一批治理决策覆盖的通用 lifecycle 规则 |
| OD-FB-06 | `<decision_evidence_pending>`；第二批裁决 `v29-cbor-profile-v1` G0 落位 | `v29-foundation-baseline-v3+` | G0/G5 evidence/profile | 默认：C `<independent G0 contract artifact>`、C `<new manifest>` | `<decision_evidence_pending: CBOR corpus + profile digest>` | `CBOR-GOLDEN` 与负例关闭；P1 只引用 host-canonicalization invariant | 在 P1 附录绕过 G0 freeze 属越权 `not_authorized`；不把 guest raw bytes 入 digest |

### 9.3 矩阵使用规则

1. 每行只能授权该行列出的 exact paths；未列 Delete，Delete 必须显式写成 approved action。`D<file:...>` 表示删除文件；`D<object:...>` 只表示删除合同/artifact 内的 exact object definition，且必须同时列出承载该 object 的 exact file path 与 Create/Modify 关系。
2. 若同一 batch 涉及多行，exact input digest 必须能重算到同一 input bundle；不得用后置结果反填前置审批。
3. `baseline_id` 必须与 Phase/代次一致；`v29-foundation-baseline-v2` 签署后不得把 v3+ 路径回填到 v2 行。
4. `<decision_evidence_pending>` 表示该 batch/change decision 未获证据支持且未批准，对应路径不得 Create/Modify/Delete。`<activation_pending_preconditions>` 表示 umbrella 已原则覆盖但 exact activation record、即时确认、fixture digest 或 no-go 前置未完成；此时同样不得执行。`not_authorized` 只用于真正越权/范围外动作。
5. 本决策记录已记录 batch-1 preparation-level umbrella authorization，因此不再把 OD-FB-01/02/07 写成“未批准”；同时它不把这些事项写成已激活或已有 evidence。OD-FB-02 的 candidate adoption 不独立激活 OD-FB-07 的 verification execution；后者仍须按 exact verification plan、输入、fixture、scratch/report path 与限制逐项 activation。

## 10. Owner 决策批次

### 10.1 第一批：umbrella authorized / not activated / activation pending preconditions

| ID | 决策问题 | 建议裁决 | 批准后只解锁 | 明确不解锁 |
|---|---|---|---|---|
| OD-FB-01 | 是否接受“G1 不可改写 + 分代 baseline + 生命周期分离 + 通用 migration/version governance”治理 | 当前记录为 `umbrella_authorized; not_activated`；具体 migration/version change batch 仍 `decision_evidence_pending`/`activation_pending_preconditions` | L1 合同变更申请、候选 baseline 治理准备 | 具体 version 7/8+ 分配、target authorization、P1/P2/P4/P5 实施、0006 amendment、managed/persistent target migration apply、executable schema/migration implementation、gate pass |
| OD-FB-02 | 是否采纳 G1-R 的 catalog/ledger/profile/stub/runner/session/tests/Protocol 机制为过渡底座 candidate | 当前记录为 `umbrella_authorized; not_activated` candidate adoption；candidate preparation 仍待 activation，后续 acceptance/signoff 仍要求 §4/§5、§12.1 验证及 `g1r_mechanism_acceptance` | 经逐路径授权的 candidate 输入固定、scope package 与 baseline 准备；不产生独立验证执行权 | G1-R gate pass、G2 credit、G2 业务实现、`schema_v2.sql`、version 6/7 target apply、OD-FB-07 之外的验证执行权 |
| OD-FB-07 | 是否授权受限 verification：offline target inventory assessment、historical evidence independent revalidation、本地 disposable PostgreSQL `MIG-DRYRUN` mechanism verification、foundation-v2 offline static/profile/regression/non-file/G1-R scope/runner/session verification 的独立逐项审批 subscopes、offline synthetic `W1-ABI`/`DIG-SECTION`/`DIG-SURFACE`/`CBOR-GOLDEN` spikes | 当前记录为 `umbrella_authorized_but_not_activated; activation_pending_preconditions`；仅在各子项 exact verification plan、tool/input/harness/fixture identities、scratch/report exact rows、文件操作矩阵与隔离条件完整并经即时 owner confirmation 后逐项激活执行 | 受限 offline verification；产生 v2 candidate 与第二批所需证据 | live target connections、外部网络、真实 provider、managed/persistent target migration apply、executable schema/migration implementation、生产写、已有对象残留清理、算法冻结、ABI sharing 解除、P1/P2/P4/P5/0006 实施 |

第一批的共同效果：只解锁 **L1 + 受限 offline verification + 候选 baseline 准备**。其中 `MIG-DRYRUN` 允许的唯一非只读数据库验证动作必须完全符合 §8.1 limited verification exception；它不是 managed/persistent target apply，不是 executable schema/migration implementation，不产生 production write、deployment authorization 或 gate credit。第一批不激活 P1/P2/P4/P5 实施，不裁决 `docs/designs/v29-g0/sql/0006_wasm.sql` 修改，不激活 executable schema/migration implementation，也不构成任何 gate pass；这些事项仍按 exact change-batch decision/evidence/activation pending 处理。
### 10.2 第二批：decision evidence pending

| ID | 决策问题 | 前置证据 | 建议裁决方向 | 阻塞 |
|---|---|---|---|---|
| OD-FB-03 | 0006 采用 copy-on-write supersede，还是严格例外 in-place pre-application amendment | target audit overall、历史复验包、`DIG-SECTION`/`DIG-SURFACE` 状态 | 默认 copy-on-write；只有全部例外条件满足才考虑 in-place | 阻塞 0006/Wasm admission 与 capability/approval 合同落位 |
| OD-FB-04 | approval placement 与两个 FK（attestation/step receipt 对 candidate approval）的处置 | OD-FB-03 同批路径、0006 静态 amendment 检查 | 默认删除 candidate approval 表及两个 FK，保留向 `v29_cordis` 重验的逻辑 correlation | 阻塞 approval placement 与物理 migration |
| OD-FB-05 | version 7/8+ 的正式分配、dependency graph、target profile 定义和 required/allowed-hole 实例 | central catalog proposal、dependency matrix、target profile definitions | 7 继续留给 G2 kernel；8+ owner 统一分配；批准 profile 定义但不授予 target application authority | 阻塞后续 migration 版本分配；具体 apply 另需独立 owner decision |
| OD-FB-06 | `v29-cbor-profile-v1` 的 G0 落位 | `CBOR-GOLDEN` report、profile digest、freeze path proposal | 优先独立 G0 合同 artifact 并纳入新 manifest | 阻塞 CBOR profile 冻结 |

第二批不得倒填为第一批已授权事项；第二批批准后仍只生成对应 change batch 的 L2/L3 许可边界，最终 gate pass 需要独立 evidence/review/signoff。

## 11. 实施路线（baseline 代次边界）

| Phase | 内容 | 允许输出 | 禁止/边界 | baseline 边界 |
|---|---|---|---|---|
| Phase 0 | batch-1 OD-FB-01/02/07 已记录为 `umbrella_authorized` preparation scope | batch-1 decision records；L1 change application preparation authority；execution 仍 `not_activated`/`activation_pending_preconditions` | P1/P2/P4/P5、0006、executable schema/migration implementation、managed/persistent target apply 仍 `decision_evidence_pending`/`activation_pending_preconditions` | 尚无新 baseline |
| Phase 1 | 受限 offline verification：offline target inventory assessment、历史 evidence snapshot 复验、§8.1 `MIG-DRYRUN` disposable scratch dry-run/negative tests、经授权的 offline `W1-ABI`/`DIG-SECTION`/`DIG-SURFACE`/`CBOR-GOLDEN` spikes | inventory assessment、historical revalidation report、dry-run/spike reports；全部 public-safe digest | 不连接 live target、不访问网络、不清理已有对象、不写生产、不冻结算法、不把 spike/dry-run 当 gate；scratch 不得成为 managed target | 尚无新 baseline |
| Phase 2 | 候选 baseline 准备：machine manifest、生命周期分离、foundation-v2 evidence profile 设计/验证输入、non-file artifact key 独立重算与负例、G1-R scope package、`g1r_mechanism_acceptance` input package | candidate artifacts、candidate evidence、independent review input | 不含 0006/Wasm amendment、CBOR 落位、G2 schema/business implementation | 形成 `foundation-v2` candidate |
| Phase 3 | independent review + owner 对 exact candidate commit/digest 签认 foundation-v2；signoff 必须包含或 digest-reference `g1r_mechanism_acceptance` | `v29-foundation-baseline-v2` signoff 或拒绝/返修 | 签署范围只含治理/版本语义/G1-R 承载机制；acceptance 不是 G1-R gate pass/G2 credit；签署后 v2 关闭 | **v2 边界封闭** |
| Phase 4 | owner 第二批裁决 OD-FB-03/04/05/06；组织 v3+ input bundle | batch-2 decision records、逐路径授权矩阵 | 这是决策/组织阶段，不是 v2 实施阶段；不得称“v2 Phase 4” | 输出给 **v3+** |
| Phase 5 | 0006/Wasm/CBOR v3+ change batch：默认 copy-on-write reference artifact + 新 manifest，或严格例外的 owner-approved amendment；随后静态/controlled scratch evidence、independent review、owner signoff | `v29-foundation-baseline-v3` candidate/signoff | 仍不自动授权 P1/P2/P4/P5 全部实现或 gate pass；每个实施包独立裁决 | **v3 或后续代次** |
| Phase 6 | G2/G4 additive migration batch 与 G3–G8 后续 gate 按同一机制逐代推进 | v4+ baselines/gate evidence | 不抢版本、不双权威、不回写旧 baseline | 后续代次 |

若 Phase 1/2 证据不足，Phase 3 不得签署 v2；若 v2 已签署而 0006/Wasm 输入尚不成熟，Phase 4/5 仍按 v3+ 推进，不得重开或修改 v2 manifest。

Phase 1 可分两条并行受限验证轨道：v2 prerequisite track 只包括 `MIG-DRYRUN`、G1-R scope/evidence 与 acceptance 输入；batch-2 input track 包括 offline target inventory assessment、历史 evidence 独立复验、`W1-ABI`、`DIG-SECTION`、`DIG-SURFACE`、`CBOR-GOLDEN`，以及在不连接 live target 的前提下整理未来 audit 证据缺口。batch-2 input track 不阻塞 Phase 2/3 的 foundation-v2 candidate；v2 signoff 只有在 v2 prerequisite track 与 §12.1 全项完成后才可进行。反过来，batch-2 input track 未完成时，Phase 4/5 不得裁决或实施依赖其结果的 v3+ 内容；若 offline 材料不足以证明 inventory completeness 或 `proven_not_applied`，结论必须保留 `not_proven`。

## 12. 前置验证项

以下均为未来 candidate/batch 的前置条件，不是本文已执行结果。为避免把 foundation-v2 与 v3+ 输入混为一谈，按代次拆分。

### 12.1 foundation-v2 candidate 前置项

1. baseline manifest/profile 静态验证：多 baseline manifest 可解析；manifest、receipt/coverage、signoff、supersession index 无摘要循环；manifest lineage 与外部 index 的不一致裁断规则可验证。
2. foundation-v2 profile：新 schema/domain/manifest 正例与 wrong-schema/wrong-domain/wrong-profile 负例；`historical_regression` 与 `current_gate_credit` 机器可区分。
3. non-file artifact key：§5.2 的独立重算与全部负例。
4. `MIG-DRYRUN`：仅在 §8.1 limited verification exception 与 owner 批准的 exact input/harness/fixture/scratch/report scope 内执行 mechanism verification，覆盖 apply/replay/missing dependency/unknown version/digest mismatch/object without marker/marker without objects；scratch 不持久化、不成为 managed target。Phase 1 结果只证明 exact tested input；若 final candidate 改变机制、输入或 profile，必须补充 final-candidate 验证。该项不得扩展为 managed/persistent target apply、reference SQL execution 或 executable schema/migration implementation；这些方向仍 `decision_evidence_pending`/`activation_pending_preconditions`。
5. G1-R scope matrix 全项回归：catalog/ledger/profile/stub/frozen runner/session/`v29/tests/test_contracts.py`/`v29/tests/test_g1_vector_runner.py`/Cordis Protocol/README/评审工件；包含 companion pins、v2/v3 validator shape、sparse negatives、frozen registry assertions 与 runner regression gate。
6. `g1r_mechanism_acceptance` input package：exact input digest、scope matrix digest、负例/回归 evidence digest、exclusions 与 accepted deviations 均可被 foundation-v2 signoff 引用。
7. independent review input completeness：上述 candidate artifacts/evidence 可按 exact commit/tree digest 重算。foundation-v2 offline static/profile/regression/non-file/G1-R scope/runner/session verification 选择纳入 OD-FB-07 的独立逐项审批 subscopes；每个子项仍需 exact verification plan、input digest、path matrix 与 preconditions，未填完保持 `activation_pending_preconditions`；真正超出既有批准范围的子项才是 `not_authorized`，扩大范围必须先取得更新后的 verification authorization。

### 12.2 v3+/第二批前置项

1. target audit：§6.4 最低内容齐全，inventory completeness 与 overall conclusion 明确；结论不是 `proven_not_applied` 时 in-place 例外 fail-closed。
2. 历史 evidence 独立复验：exact commit/historical snapshot 可解析，四类结论分离；凡把历史 evidence 用作第二批依据或考虑 in-place exception，必须先完成该项。
3. `W1-ABI`：仅当拟议 v3+ batch 会冻结 WIT/resource ABI、executor shape 或 `InstancePre` 共享语义时才必须关闭；尤其 `InstancePre` 是否有可变状态。有利结果也不自动解除共享禁令；与拟冻结内容无关时不得用未完成状态阻塞无关 decision。
4. `DIG-SECTION` 与 `DIG-SURFACE`：当拟冻结 admission/profile/artifact DDL 依赖相应 digest 算法时必须关闭；锁定版本内可重算性，未证明跨版本稳定则 fail-closed。
5. `CBOR-GOLDEN`：裁决 OD-FB-06 或冻结 `v29-cbor-profile-v1` 前必须完成 integer/key order/indefinite/duplicate/UTF-8/float/NaN/-0/tag/bignum/unknown field 正负例。
6. 0006 amendment/copy-on-write 静态检查：无 dangling FK、approval placement 唯一、admission 不含 approval/policy authority、digest 列无默认值/无猜测回填；拟 Delete 的 approval/FK 定义必须在逐路径矩阵中显式列出。

## 13. 明确禁止

- 禁止改写已签 G1 receipt/coverage/conformance/matrix/deviation/signoff。
- 禁止原地修改 versions 1–5 或 reference digest 以适配当前工作区；尤其禁止借“0002 pre-release”说法原地并入新 DDL。
- 禁止把 reference SQL 直接作为 executable migration 应用。
- OD-FB-07 虽已处于 `umbrella_authorized_but_not_activated`，仍禁止把其 `MIG-DRYRUN` 扩展为 managed/persistent target migration apply、executable schema/migration implementation、production write 或持久 scratch 复用；这些方向仍须独立 decision/evidence/activation。
- 禁止未经 owner 逐路径批准就编辑、重命名、删除或替代 0006；默认必须 copy-on-write。
- 禁止在 target audit 未证明所有受管 target 未应用 0006 且无残留时选择 in-place amendment。
- 禁止复用 version 6/7，禁止各包自行抢 8+。
- 禁止建立第二 migration orchestrator、第二 ledger、第二 session/run/receipt authority。
- 禁止把 candidate evidence、static-only 检查、spike 结果或独立 review PASS 写成 owner signoff 或 gate pass。
- 禁止在 PENDING-SPIKE 未关闭前冻结受其影响的 section/surface/CBOR digest 算法。
- 禁止真实 provider、生产库写、已有数据库/managed target/历史 evidence 的 destructive cleanup 或业务数据输出作为本轮验证；禁止外部网络调用与 live managed/persistent/manual/production target connections。仅按 owner 批准 lifecycle 释放本次验证独占创建的 disposable scratch 不属于该禁止项。
- 禁止把 G1 五向量或 G1-R v3 结果计入 foundation-v2/G2+ gate credit。
- 禁止把 foundation-v2 签署后的 0006/Wasm 工作回填称作 v2 的 Phase 4/5。
- 禁止以 audit 为名在任何 managed/persistent/manual target 执行 migration、修复、删除残留对象或回填缺失 digest；audit 本身保持只读。

## 14. Oracle 审核记录与 operational requirements 追踪

| 项 | 值 |
|---|---|
| 审核方式 | RepoPrompt Context Builder + Oracle |
| 原审核 chat | `untitled-chat-8773E5` |
| chat artifact status | 应用内会话；**不是仓库 artifact** |
| 原 verdict（按调查记录转述） | **APPROVE WITH FIXES** |
| rollup limitation | `v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-adjudication-rollup-2026-12-14.md` 是调查 provenance 的一部分，但**不是** OF-01…OF-09 的独立可核验来源 |
| 当前状态 | 本准备记录已吸收 9 条 operational requirements 与 F-01…F-07 修正，并记录 owner umbrella authorization；**baseline owner signoff 与 final Oracle approval 仍不存在** |
| latest adjudication chat | `new-chat-A4514A` |
| latest adjudication export | `prompt-exports/oracle-review-2026-12-15-190513-new-chat-a4514a-cc86.md` |
| latest adjudication export SHA256 | `4293b424de23361525a44a524ad0cdaf48a72e18746a001cd75915bb8dcdfa42` |
| adjudication input identity | export 记录其审查输入为 674 行修正前文本、SHA256 `cda8969d08852e47c8811f4fda5311442518502bdd74b3954ea45225beb1b26d`；该 digest 是用户提供且未独立重算，**不绑定修正后文本** |
| latest adjudication verdict | 第一批 OD-FB-01/02/07 为 **approved_with_conditions**；第二批 OD-FB-03/04/05/06 为 **insufficient_information** |
| adjudication nature | Oracle/AI technical adjudication；**不是 human owner signoff**，不产生实施权限 |
| closing review chat | `new-chat-B07F39` |
| closing review export | `prompt-exports/oracle-review-2026-12-15-192313-new-chat-b07f39-d44e.md` |
| closing review result | **5 CLOSED / 2 PARTIAL / 0 OPEN** 是历史 review 结果；本准备记录随后完成 P1-01/P1-02 与本轮 state-machine 窄修正 |
| closing review limitation | 不是最终 Oracle-approved，也不是 human owner signoff；当前 exact post-decision artifact set 已由 detached digest 固定，但尚未完成新的最终 Oracle closing review 或 baseline owner signoff |
| 生效状态 | **`umbrella_authorized`；`not_activated`；`activation_pending_preconditions`；batch-2 `decision_evidence_pending`；not a gate pass** |

本轮 adjudication 明确：修正前的文本不得正式签署。当前状态是：owner umbrella authorization 已由 human owner 直接记录，第一批 OD-FB-01/02/07 处于 `umbrella_authorized` 的准备级状态；但 Oracle 的 `approved_with_conditions` 仍只是技术裁决，不是 human signoff，pre-decision/preparation/activation 三条链不得混用。verification subscopes 是 `umbrella_authorized_but_not_activated` 且 `activation_pending_preconditions`；第二批四项仍为 `decision_evidence_pending` / `insufficient_information`，不得提前裁决。

| adjudication fix | 本稿落实位置 |
|---|---|
| F-01 candidate preparation 审批循环 | §9.2 OD-FB-02；§10.1；§14；§15.1 |
| F-02 通用/具体版本治理归属 | FB-06；§9.1–§9.2；§10.1；§15.1 |
| F-03 required/allowed-hole/forbidden 与 dependency equivalence | FB-06；§7.2 |
| F-04 copy-on-write/in-place 前置条件分离与 `C <new manifest>` | FB-05；§6.1；§9.2 OD-FB-03/06 |
| F-05 target audit 证明强度与有效期 | FB-05；§6.3–§6.4；§12.2 |
| F-06 input/output/execution authority 分离 | §9.2–§9.3；§10.1；§13；§15.1 |
| F-07 `MIG-DRYRUN` limited verification exception | §0；FB-09；§8.1；§10.1；§11；§12.1；§13；§15.1 |

为避免与 FB 决策条款编号混淆，9 条要求在此记为 OF-01…OF-09。OF-01…OF-09 的治理规则须已在 batch-1 preparation record 中明确；涉及运行结果的要求按对应 candidate、batch 或 signoff 阶段满足，不要求在验证授权之前预先取得运行证据。它们不是仓库内可独立重放的审查证据。若 owner 要求独立可核验审查，应对本 v2 稿的 exact text/digest 重新进行 Oracle/independent review；在此之前不得声称本稿已重新 Oracle-approved。

| requirement | 内容 | 本稿落实位置 |
|---|---|---|
| OF-01 | 0006 默认 copy-on-write；in-place 仅严格例外 | FB-05；§6.1；§9.2 OD-FB-03 |
| OF-02 | 0006 target 范围审计与 fail-closed | §6.2–§6.4；OD-FB-07/03；§12.2 |
| OF-03 | baseline 生命周期分离、外部 supersession、避免摘要循环 | FB-01；§5.1；§12.1 |
| OF-04 | 历史 evidence 独立复验、四类判断分离 | FB-02；§5.3；§12.2 |
| OF-05 | foundation-v2 不继承 G1 授权；non-file keys 独立重算负例 | FB-04；§5.1–§5.2 |
| OF-06 | G1-R scope matrix 完整化并排除 `schema_v2.sql`/G2 业务 | FB-03；§4；§5.4 |
| OF-07 | 版本治理；废止 0002 pre-release 原地修改选项；区分通用治理与具体分配 | FB-06；§7；§9.1–§9.2；§13 |
| OF-08 | Spike 与阶段解耦；Phase 4 后属 v3+ | FB-08；§8；§11 |
| OF-09 | 逐路径授权矩阵与 FB/OD 映射 | FB-09；§9.1–§9.3；§15 |

Gate-unlock 结论维持为：在 owner umbrella authorization 已记录但 evidence activation 仍 pending 的当前状态下，第一批原则上只解锁 **L1（提交版本化合同变更申请）、受限验证与候选 baseline 准备**；L2 合同/spike 扩大、L3 实施、L4 gate pass 仍需各包独立决策、实跑证据、独立 review 与 owner signoff。P1/P2/P4/P5 仍处于 exact change-batch decision/evidence/activation pending，不从本记录自动进入实施。

## 15. Owner 决策记录

### 15.1 第一批记录（owner umbrella authorization 下的准备级记录）

```text
batch: 1
owner: owner (umbrella authorization recorded in docs/reviews/v29-fb-batch1-owner-authorization-2026-12-15.md)
decision_recorded_at: 2026-12-15T20:40:24+08:00
pre_decision_input_bundle_digest: 3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670
decision_bundle_digest: detached:docs/reviews/v29-fb-batch1-decision-bundle-digest-2026-12-15.txt
human_owner_confirmation: owner_umbrella_authorization_recorded sha256=7cef288bef5b97aca3e5c29cf5b0e5259bb254577d9aada00181331914641e9c; action_specific_activation_and_immediate_confirmation_remain_pending
effective_status: UMBRELLA_AUTHORIZED; NOT_ACTIVATED; ACTIVATION_PENDING_PRECONDITIONS; BATCH-2_DECISION_EVIDENCE_PENDING; NOT_A_GATE_PASS

OD-FB-01:
  decision: approved_with_conditions_under_owner_umbrella_authorization
  activation_state: umbrella_authorized; not_activated; activation_pending_preconditions
  approved_scope: G1 immutable history + generational baseline + lifecycle separation + generic migration/version governance only
  unlocks: L1 + candidate baseline preparation only; no concrete version allocation or target authorization; execution activation pending
  conditions: pre-decision input bundle fixed at digest 3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670; no implementation, no target authorization, no gate pass; any filesystem/database/network/live-target/provider/destructive action requires action-specific activation record and immediate owner confirmation

OD-FB-02:
  decision: approved_with_conditions_under_owner_umbrella_authorization
  activation_state: umbrella_authorized; not_activated; activation_pending_preconditions
  approved_scope: G1-R as transitional candidate only
  exact_g1r_input_commit_or_digest: commit cb389bcf5e65ef74667bd8ee8599f8f584d60d60; scoped current_worktree_bytes rows in pre-decision input bundle digest 3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670
  g1r_mechanism_acceptance_required: true
  acceptance_mode: embedded_in_foundation_v2_signoff (default); not_yet_effective
  candidate_preparation_inputs: exact G1-R input commit cb389bcf5e65ef74667bd8ee8599f8f584d60d60; §4 scope_matrix_canonical_sha256 a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460; scope matrix snapshot docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md sha256 e9cb3f97c7cd0b7dce8b25e2c4a19dc9516f8729d9e9481c7551be84acc298eb; authorized paths remain limited to preparation/manifest/documentation rows; verification plan docs/reviews/v29-fb-batch1-verification-plan-2026-12-15.md sha256 46ff21ed4489824109bd2d1d1d3bca9b16b8277958bed09e495d034e3d3abdda
  acceptance_signoff_requirements: §4/§5 evidence + MIG-DRYRUN + §12.1 verification + independent review references; all remain prepared/not_executed until activated and actually run
  verification_execution_authority: activation_pending_under_OD-FB-07; none_executed
  conditions: candidate adoption only; no G1-R gate pass, no G2 credit, no schema_v2.sql, no G2 business implementation, no version 6/7 target apply, no 0006 amendment; any verification execution requires OD-FB-07 action-specific activation

OD-FB-07:
  decision: approved_with_conditions_under_owner_umbrella_authorization
  activation_state: umbrella_authorized_but_not_activated; activation_pending_preconditions
  approved_scope: offline target inventory assessment + historical evidence independent revalidation + local disposable PostgreSQL MIG-DRYRUN mechanism verification + independently itemized foundation-v2 offline static/profile/regression/non-file/G1-R scope/runner/session verification subscopes + offline synthetic W1-ABI/DIG-SECTION/DIG-SURFACE/CBOR-GOLDEN spikes only
  approved_path_matrix_digest: 74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3
  approved_verification_plan_digest: 46ff21ed4489824109bd2d1d1d3bca9b16b8277958bed09e495d034e3d3abdda
  authorized_verification_subscopes: INV-OFFLINE, HIST-REVAL, MIG-DRYRUN, FV2-STATIC, FV2-PROFILE, FV2-REGRESSION, FV2-NONFILE, G1R-SCOPE, G1R-RUNNER, G1R-SESSION, W1-ABI, DIG-SECTION, DIG-SURFACE, CBOR-GOLDEN; each umbrella_authorized_but_not_activated and activation_pending_preconditions; subscopes outside this exact list are outside OD-FB-07 and require separate decision/activation
  authorized_fixture_identities: existing input identities are those enumerated in docs/reviews/v29-fb-batch1-verification-plan-2026-12-15.md and pre-decision input bundle digest 3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670; scratch-only harness/fixture bootstrap paths are exact rows in the verification plan path matrix; fixture digests <pending-not-executed> until created in scratch, written to activation/run evidence and fixed before execution
  authorized_scratch_roots: v29/.scratch/fb-batch1-2026-12-15/<subscope>/ only after action-specific activation; common prefix is not created by this record
  authorized_report_paths: only the exact raw/public report C rows itemized in verification plan §2 canonical path matrix; no glob or pattern itself is an authorization; none exists now
  network_access: outside_OD-FB-07_offline_scope; future use is decision_evidence_pending and activation_pending_preconditions even if umbrella-covered in principle
  live_target_connections: outside_OD-FB-07_offline_scope; future use is decision_evidence_pending and activation_pending_preconditions even if umbrella-covered in principle
  disposable_scratch_migration_dry_run: umbrella_authorized_but_not_activated; allowed only within activated MIG-DRYRUN scope and authorized_scratch_roots under the §8.1 limited verification exception; no persistence; no managed target reuse
  forbidden_actions: under OD-FB-07 offline scope, managed/persistent/manual/production target connection or write / executable schema or migration implementation / production write / existing-object destructive cleanup / real provider / external network / P1-P2-P4-P5-or-0006 implementation are out-of-scope for execution; their future high-risk use remains exact change-batch decision/evidence/activation pending rather than a denial of umbrella authorization
  conditions: each subscope requires action-specific activation record, immediate owner confirmation, exact tool/input/harness/fixture identities and digests, clean scratch validation, failure-exit rules and evidence-retention rules before execution; no evidence currently exists

explicit_non_authorizations:
  interpretation: key name retained for compatibility; values use the §0.1 state machine. High-risk items below are umbrella-covered in principle but remain exact change-batch decision/evidence/activation pending; action-specific activation and immediate confirmation are execution controls, not a denial of owner authorization.
  p1_implementation: umbrella_authorized_in_principle; exact change-batch decision_evidence_pending; activation_pending_preconditions; execution not activated
  p2_implementation: umbrella_authorized_in_principle; exact change-batch decision_evidence_pending; activation_pending_preconditions; execution not activated
  p4_implementation: umbrella_authorized_in_principle; exact change-batch decision_evidence_pending; activation_pending_preconditions; execution not activated
  p5_implementation: umbrella_authorized_in_principle; exact change-batch decision_evidence_pending; activation_pending_preconditions; execution not activated
  0006_amendment: decision_evidence_pending; batch-2 evidence-gated decision pending; not approved by batch 1
  managed_or_persistent_target_migration_apply: umbrella_authorized_in_principle; exact target/application decision_evidence_pending; activation_pending_preconditions; execution not activated
  executable_schema_or_migration_implementation: umbrella_authorized_in_principle; exact implementation change-batch decision_evidence_pending; activation_pending_preconditions; execution not activated
  production_write: umbrella_authorized_in_principle; high-risk exact change-batch decision_evidence_pending; action-specific activation record and immediate confirmation pending
  network_access: umbrella_authorized_in_principle; high-risk exact change-batch decision_evidence_pending; action-specific activation record and immediate confirmation pending
  live_target_connections: umbrella_authorized_in_principle; high-risk exact target-audit/change-batch decision_evidence_pending; action-specific activation record and immediate confirmation pending
  destructive_cleanup_of_existing_objects_or_evidence: umbrella_authorized_in_principle; high-risk exact remediation/change-batch decision_evidence_pending; action-specific activation record and immediate confirmation pending
  gate_pass: decision_evidence_pending; no gate pass claimed
  bypassing_change_flow_or_falsifying_evidence: not_authorized
```

### 15.2 第二批记录（target audit 与 spike 后填写）

```text
batch: 2
owner: <pending>
decision_recorded_at: <pending>
pre_decision_input_bundle_digest: <pending>
decision_bundle_digest: <pending>
target_audit_id: <pending>
target_audit_overall_conclusion: <proven_not_applied|not_proven|pending>
historical_revalidation_id: <pending>
spike_report_ids:
  W1-ABI: <pending-or-not-required>
  DIG-SECTION: <pending>
  DIG-SURFACE: <pending>
  CBOR-GOLDEN: <pending>

OD-FB-03:
  decision: <copy_on_write|in_place_exception_approved|rejected|pending>
  approved_action: <pending>
  baseline_id: <v29-foundation-baseline-v3-or-later>
  paths_create_modify_delete: <pending exact rows>
  exact_input_digest: <pending>
  preconditions_verified: <pending>
  exclusions: <pending>

OD-FB-04:
  decision: <pending>
  approval_placement: <pending>
  fk_disposition: <pending>
  paths_create_modify_delete: <pending exact rows; any delete of candidate artifact_approval/two FK definitions must be explicit>
  candidate_delete_disposition: <delete candidate approval table and two FKs | retain with corrections | rejected | pending>
  exact_input_digest: <pending>
  conditions: <pending>

OD-FB-05:
  decision: <pending>
  version_assignments: <pending>
  dependency_graph_digest: <pending>
  target_profile_definitions_digest: <pending>
  required_versions_by_target_profile: <pending>
  allowed_holes_by_target_profile: <pending>
  target_application_authority: not_granted_by_OD-FB-05
  exact_input_digest: <pending>
  conditions: <pending>

OD-FB-06:
  decision: <pending>
  cbor_profile_artifact_path: <pending>
  manifest_placement: <pending>
  golden_corpus_digest: <pending>
  exact_input_digest: <pending>
  conditions: <pending>
```

### 15.3 Supersession index 待填块（仅新 baseline signoff 后追加）

```text
baseline_status_index_entry:
  baseline_id: <pending>
  status: <current|superseded>
  supersedes: <pending-or-none>
  superseded_by: <pending-or-none>
  signoff_digest: <pending>
  effective_at: <pending>
  appended_at: <pending>
```
