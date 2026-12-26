---
id: v29-capability-policy-v1
type: addendum-draft-with-proposed-core-hook
status: DRAFT / technical proposal only / no separate owner authorization required
target_design: >-
  docs/designs/v29-multilang-cordis-agent-2026-12-09.md
  §4.2、§5.1–§5.2、§6.3、§7.1–§7.3、§10.4、§11–§13；
  docs/designs/v29-authority-matrix.md §1–§3/§5/§6；
  docs/designs/v29-threat-model.md §1–§3/§5；只读引用，不修改
oracle_ids: [W5, W9]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - repository-design-sections-and-current-approval-schema-checked
    - external-policy-and-consent-reference-code-unverified
depends_on: [v29-wasm-admission-v1]
blocks: []
owner_decisions: [OD-6, OD-P5-1, OD-P5-2, OD-P5-3, OD-P5-4, OD-P5-5]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 Wasm capability policy v1（addendum + proposed core hook 草案）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件不授权代码、SQL、测试或设计文件修改。  
上游：主设计 §4.2、§5、§6.3、§7、§10.4、§11–§13，authority matrix §1–§3/§5/§6，threat model §1–§3/§5。  
关联：`docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md`。两者统一使用 `artifact_digest`、`section_digests`、`surface_digest`、`policy_digest`；本文件只依赖 P4 的命名与 admission 事实，不依赖其 PENDING-SPIKE 算法已经定稿。

## 1. Scope / Non-scope

本 addendum 提出两类规范内容：

- W5：positive-only、版本化 capability ceiling/policy，approval evidence 绑定 `policy_digest`，禁止 runtime grant append 和 GUC 权威；
- W9：physical capability 与 host-enforced semantic capability 分层，使用可枚举、版本化的 semantic 闭集。

另附一个可单独裁决的 `proposed-core-hook`，只让主设计 approval 绑定三个 digest。owner 可以只接受 hook 而暂缓本 addendum 其余内容；也可以否决 hook 而保留本文件作讨论，均不构成实施授权。

不包含 W1 ABI、W4 section/surface digest 算法定稿、MCP/ACP/AG-UI、guest consent API、component-defined registry、runtime policy attach/grant、数据库写 capability、composition 或完整 OCI/sigstore 供应链。

## 2. Proposed core hook（可独立裁决）

- **目标章节**：主设计 §4.2 `Approval` 行与 §6.3 trust chain 第 4 项（拟增补）；不改变 §5.2 既有 process/compensation digest 公式。

> `v29_cordis` 的 Wasm artifact approval MUST 绑定 `artifact_digest + surface_digest + policy_digest`，三者任一变化或不匹配均使该 approval 对后续 load/execution 失效并要求新的 approval。digest 的编码和计算由 P4 与本 addendum 的后续 profile 决定，本 hook 不定义算法。

## 3. Normative delta（addendum 部分）

### INV-W5-1 Positive-only, versioned capability meet

- **目标章节**：主设计 §5.1 `capabilities/policy`（拟收紧）、§6.3 approval 校验（拟增补 policy 绑定）、§7.1 capability handle（拟增补每次重验）、§11.1 默认拒绝（拟收紧）。
- **拟文本**：
  1. 每个 artifact 的有效能力 MUST 按 `effective = artifact_ceiling ∩ loader_approval ∩ operator_policy` 计算；任一层未显式授予即为 deny，任何一层都不能扩大另一层。
  2. policy MUST positive-only、不可变、带 `policy_version` 和 `semantic_registry_version`；只允许闭合字段和显式 grant，不支持 deny 规则、wildcard、隐式继承或未知字段。缺少必要 op/resource/scope 维度等同于无效 grant，不得当作“未限制”。
  3. artifact declaration 只是 ceiling；publisher 随包 policy 只是 evidence，未经 loader/approval 不得生效。operator policy 只能在已批准范围内进一步收窄。
  4. 新 policy 内容 MUST 创建新版本和新 `policy_digest`，不得原地 UPDATE 后沿用旧 approval/evidence。旧 approval 保留历史，但对新 digest 的 load/execution fail-closed。
  5. `policy_digest` 的 addendum 候选公式为：
     ```text
     SHA-256("v29.wasm-capability-policy.v1\0" ||
             canonical_json(WasmCapabilityPolicyV1))
     ```
     其中 `canonical_json` 使用主设计 §5.2 既有规则，policy 文档包含 `policy_version`、semantic registry 版本和全部 positive grants。该公式属于本 addendum 草案，不属于第 2 节 core hook。
  6. host MUST 在 admission、approval、load 和每次 capability 使用的规定检查点重验当前 digest、attempt/epoch、revocation generation、expiry 和 budget；handle 存在不代表授权仍有效。
- **理由**：只有版本化正向交集才能同时保持 least privilege、可审计 approval 和默认拒绝。来源：W5。

### INV-W5-2 PostgreSQL approval is the only runtime authority

- **目标章节**：主设计 §6.3 第 4 项（拟收紧）、§10.2 唯一权威入口（拟增补）、§11.2 loader/admin、agent 与 approval issuer 分工（拟澄清）、§12 receipt 字段（拟增补）。
- **拟文本**：
  1. 按 authority matrix §2 的归属，artifact approval 与生效 policy 的权威事实拟位于 `v29_cordis`；`pgagent_wasm` 只提供 P4 admission 事实及 receipt/attestation 上非权威的 approval correlation id，不保存本地批准状态。该放置是对现有 candidate 的拟修订，完成第 7 项所述 amendment 前不得视为已协调的合同。
  2. approval row 与其 canonical approval evidence MUST 同时绑定 `artifact_digest`、`surface_digest`、`policy_digest`，并继续绑定主设计 §4.2 的 `logical_artifact_id`、approved builder identity 和 build policy。`section_digests` 通过对应 admission 记录校验，不在 approval 中复制第二份权威。
  3. runtime grant append、agent/operator 直接 attach-policy、guest 自选 grant、执行中修改 effective set MUST 全部禁止。需要扩大或改变能力时，只能创建新版本 policy 并取得新 approval。
  4. GUC、环境变量、agent-mutable runtime config、projection 和缓存 MUST NOT 创建、扩大、恢复或替代权威 grant/policy；绕过 PG approval 的本地 allowlist 同样无效。
  5. approval revoke/expiry 与 digest 不匹配必须在 action 前 fail-closed；已经发生的既有外部动作继续按主设计 V25 unknown/compensation 规则处理，不因 policy 变化伪称回滚。
  6. step/query/capability receipt 和 approval evidence 必须能关联 `approval_id` 与三个 digest；不得记录 Store-local resource index 作为身份。receipt/attestation 上的 correlation id 不构成第二 approval authority。
  7. **既有 candidate 矛盾与必需 amendment**：现有 G0 candidate `0006_wasm.sql` 已定义 `pgagent_wasm.artifact_approval`，且 `artifact_build_attestation_exact_approval_fk` 与 `step_receipts_exact_approval_fk` 均引用它，与 authority matrix §2 的 `v29_cordis` policy/approval 归属冲突。采纳本条必须以 OD-P5-5 显式批准 0006 candidate amendment：移除 `pgagent_wasm.artifact_approval` 及其 GRANT，并在同一 amendment 中删除或重指两个 approval FK、协调相关约束和 correlation id 类型。默认采用 P4 的无跨 schema FK 方案：删除两个 approval FK，保留 receipt/attestation 的逻辑 correlation id 并在 trust chain 中向 `v29_cordis.wasm_artifact_approvals` 重验；若 owner 选择物理 FK，则必须同步修订 P4 并明确重指两个 FK。任何选项都不得静默忽略或遗留指向已删除对象的 FK。
- **理由**：运行时追加授权或 GUC 权威会绕开 PG 审批和 evidence chain。来源：W5。

### INV-W9-1 Physical and semantic capabilities are separate host checks

- **目标章节**：主设计 §7.1（拟增补两层模型）、§7.2/§7.3（拟在 query/invoke/reentry 检查点应用）、§11.3 sandbox 基线（拟澄清 semantic 不替代 sandbox）、§13 G7/G8（拟增补矩阵）；威胁模型 §3 host import 行（拟增补）。
- **拟文本**：
  1. **physical capability** 指实际可调用的机制，例如预注册 `host.query`、`host.invoke`、WASI interface 或 V25 execution entry；WASI 默认全关不变。**semantic capability** 指 host 对该动作业务含义的分类与约束，两者必须分别通过检查。
  2. physical grant 不隐含 semantic grant，semantic grant 也不创建物理接口、网络、文件、DB 或 provider 权限；有效动作必须同时满足两层及 INV-W5-1 的 meet。
  3. semantic registry MUST 由 host 维护、可枚举、带版本并采用闭集。artifact/component 只能引用已存在 class 并提供进一步收窄参数，不能注册新 class、覆盖定义或使用 wildcard。
  4. 本草案建议的初始 semantic class 闭集为：
     | class | host 强制含义 | 不隐含的能力 |
     |---|---|---|
     | `query.read` | 仅调用预注册只读 query，受冻结 query context/schema/snapshot/cap 约束 | raw SQL、DB 写、独立连接/事务 |
     | `contribution.invoke` | 仅调用已批准 contribution 的指定 op，受 pin/contract/budget/reentry 约束 | 任意 callback、未批准目标、外部进程 |
     | `provider.action` | 仅把显式批准的 provider 动作交给既有 V25 intent/boundary/evidence 路径 | guest 直连网络/provider、自动重试 unknown |
     | `compensation.action` | 仅执行原 obligation 已绑定且获批准的补偿动作 | 任意 inverse、改写原 outcome、绕过 approval |
  5. 未声明 class、未知 registry version、wildcard、缺失必要 scope/op 维度均 MUST deny。`provider.action` 与 `compensation.action` 不开放任何新的直接外部 IO；外部 IO 仍不得在 PG 事务内发生。
  6. semantic check MUST 只由 host 在 invoke/query/provider-action/compensation 边界执行；不得用注释、WIT 类型名或 component 自报代替。
- **理由**：物理接口可用不等于业务动作已批准，host 闭集才能使 PG 审计可判读。来源：W9。

### INV-W9-2 No guest consent or component-defined authority

- **目标章节**：主设计 §7.1（拟禁止 guest 权威）、§11.1/§11.2（拟收紧 agent/component 非权威）、§13 G7（拟增补负例）；威胁模型 §5 `TM-HOST-001`（拟扩展）。
- **拟文本**：
  1. v1 MUST NOT 提供 guest-imported consent/ask API，也不得把用户确认对话框当作 sandbox 或持久授权。
  2. component-defined semantic registry、guest 提供 policy schema、guest 选择 registry version 或 guest 声明“已 consent” MUST NOT 影响 host 决策。
  3. undeclared/denied/no-channel 等 guest 可见结果 MUST 统一为无权限错误，不泄漏可用于探测策略的差异；host 私有审计保留结构化 reason、registry version 和 `policy_digest`。
  4. 需要人工决定但没有既有受管通道时 MUST deny，不得在 guest 内降级等待或重试扩大权限。
- **理由**：合作组件自愿调用 consent 不能约束恶意或错误组件，授权必须由 host 独立执行。来源：W9。

## 4. Schema / authority-matrix delta

### 4.1 仓库现状与迁移边界

当前 `v29_cordis.operator_approvals` 是 `run_id + obligation_id + compensation_policy_id` 的补偿批准表，由 0001 schema 建立；它不是主设计 §4.2 的 Wasm artifact approval。`v29_cordis` 当前没有 Wasm capability policy/artifact approval 表，0002 也没有新增这些对象。

但这不表示 artifact approval 在仓库中不存在：`docs/designs/v29-g0/sql/0006_wasm.sql` 已是 digest 入 freeze index 的 G0 candidate reference contract，并已定义 `pgagent_wasm.artifact_approval` 及完整 Wasm catalog/build/attestation/query/step/log 对象；version 6 已注册但 `deferred=True`、`g1_required=False`，未作为可执行 migration 应用。authority matrix §2 与该 candidate 的 approval placement 相互矛盾，本草案选择 matrix 的 `v29_cordis` 归属，同时要求 OD-P5-5 显式批准上述 candidate amendment 和两个 FK 的处置。

因此本草案 **不修改 `operator_approvals`**，在 `v29_cordis` 提出两个 **proposed-new** 对象及一个 additive migration，并对现有 0006 candidate 提出配套 amendment；不得回写已发布 0001/0002，也不得把 0006 或 `pgagent_wasm` 说成 greenfield。物理 migration version 由 owner 按 §10.4 和稀疏版本 addendum 另行决定，当前不占用号码。

### 4.2 Proposed-new policy/approval objects

建议逻辑表名 `v29_cordis.wasm_capability_policies`：

| 字段 | 候选约束 | 含义 |
|---|---|---|
| `policy_digest` | `text PRIMARY KEY`；无默认值 | 版本化 canonical policy 的内容身份 |
| `policy_version` | `text NOT NULL` | 人类/合同版本；内容变化不得复用同一版本指向不同 digest |
| `semantic_registry_version` | `text NOT NULL` | host semantic 闭集版本 |
| `policy_document` | `jsonb NOT NULL`；闭合 positive-only schema | PG 中的权威 policy 语义；写前重算 `policy_digest` |
| `created_by` / `created_at` | 非空审计字段 | 创建主体与时间；不表示 runtime 生效 |

该表 append-only，不允许 UPDATE/DELETE；policy 是否对某 artifact 生效只由 approval 决定。

建议逻辑表名 `v29_cordis.wasm_artifact_approvals`：

| 字段 | 候选约束 | 含义 |
|---|---|---|
| `approval_id` | `uuid PRIMARY KEY` | artifact approval 稳定身份，不复用补偿 `approval_ref` 语义；类型与 0006 candidate 既有 correlation 列一致 |
| `logical_artifact_id` | `text NOT NULL` | 主设计 §4.2 逻辑 artifact 身份 |
| `approved_builder_identity` | `text NOT NULL` | 批准 builder |
| `build_policy_digest` | `text NOT NULL` | 既有 build policy 绑定 |
| `artifact_digest` | `text NOT NULL`，无默认值 | 绑定 P4 raw artifact admission 事实 |
| `surface_digest` | `text NOT NULL`，无默认值 | 绑定同一 admission profile 的 resolved surface |
| `policy_digest` | `text NOT NULL`，无默认值 | 逻辑引用 `wasm_capability_policies`；同事务重验 |
| `policy_version` | `text NOT NULL` | 审计显示，必须与被引用 policy 一致 |
| `issued_by` / `created_at` / `expires_at` / `revoked_at` | 非空适用审计/有效期字段 | 批准生命周期；撤销不改写历史 evidence |

`artifact_digest` 与 `surface_digest` 对 `pgagent_wasm.artifact_admissions` 只作逻辑引用，不建跨 schema FK；`policy_digest` 可在 `v29_cordis` 内建立 FK。approval 写入必须在同一 PG 事务重验 policy、合格 admission、三个 digest 和 builder/build-policy 坐标，不能引用 rejected/missing admission。`approval_id` 采用 `uuid`，因此 0006 candidate 的 receipt/attestation correlation 列在删除本地 approval FK 时保持类型不变；amendment 不得靠隐式 uuid/text cast 或静默 retype 建立关联。

migration 6 deferred/not applied 意味着该 candidate 未通过唯一 orchestrator 建立已应用 approval 行，但不能据此断言所有仓库外或手工 candidate 环境均无遗留数据。若 owner 确认存在此类旧 artifact approval 数据，所有缺失任一 digest 的记录一律视为 `needs_reapproval` 并重新签发，禁止以空字符串、零 digest、默认值或猜测值回填；`needs_reapproval` 不写入 P4 Wasm admission/catalog。既有 candidate 表/FK 本身的移除或重指仍由 OD-P5-5 裁决，不能用数据回填代替合同 amendment。

### 4.3 Authority matrix before/after 行

| 位置 | Before（当前文本） | After（拟文本） |
|---|---|---|
| §1 `v29_loader_admin` | install/approval/policy 管理；禁止运行时代理权限 | 保持同一 role；明确只能通过不同窄 API 管理 artifact admission（P4）与 Wasm policy/artifact approval，不获得 runtime/agent 权限 |
| §2 `v29_cordis` 行 | 内容含 policy/approval；写者为对应唯一权威入口 | 增补 `wasm_capability_policies`/`wasm_artifact_approvals`：object owner 为 `v29_cordis_executor`，唯一逻辑写者为经窄 SECURITY DEFINER API 的 `v29_loader_admin` |
| §3 跨层写者 | 无 Wasm artifact policy/approval 专行 | 新增：`Wasm policy/artifact approval → v29_loader_admin 窄 API`；同事务重验 admission 与三个 digest；禁止 executor/runtime/operator/agent 直写或从 catalog 派生批准 |
| §5 `v29_cordis` / loader_admin | `管理写限定` | 对两张 proposed-new 表收紧为指定 SECURITY DEFINER INSERT/revoke 入口；无通用 table RW、无 UPDATE/DELETE policy、无 runtime grant append |
| §6 G0 vectors | `AM-WRITER-001` 等，无 Wasm approval 专例 | 新增 `AM-WASM-APPROVAL-001`：唯一 approval/policy 写者、digest NOT NULL、未 admission/伪 digest/第二写者全拒；与 P4 `AM-WASM-ADMIT-001` 联跑 |

不新增 DB role，不扩大 `OperatorApprovalService` 的补偿批准职责，不给 `v29_operator` 新增 agent-facing artifact attach-policy 方法。所有 SECURITY DEFINER 函数固定 `search_path`，撤销与使用按明确行锁/检查点串行化。

## 5. Conformance vectors

以下均为拟新增 vector，不是已运行结果。

| Vector ID | Gate | Setup | Action | Expected | Covers INV |
|---|---|---|---|---|---|
| P5-G5-DIGEST-001 | G5 | 合格 approval 与三个 digest | 分别改变 artifact、surface、policy 内容并重放旧 approval | 三种变化均 fail-closed；必须新 approval；`section_digests` 无第二权威副本 | W5-2 / core hook |
| P5-G5-DIGEST-002 | G5 | proposed-new schema 与缺 digest 的遗留样本 | 插入 NULL/默认/零 digest；尝试迁移回填 | DDL/入口全拒；遗留样本只走 needs_reapproval，不回填 | W5-2 |
| P5-G5-MEET-003 | G5 | artifact ceiling、loader approval、operator policy 不同组合 | 分别请求交集内、仅某一层允许、operator 收窄/扩大 | 只有三者交集生效；扩大拒绝；未声明即 deny | W5-1 |
| P5-G5-POLICY-004 | G5 | publisher policy、wildcard、未知字段、缺 scope/op、原地 policy 修改样本 | admission/approval/load | publisher 未批准不生效；非法 policy 全拒；修改产生新 digest 且旧 approval 失效 | W5-1 |
| P5-G5-NOAPPEND-005 | G5 | 已批准运行中 artifact | 尝试 runtime grant append、agent attach-policy、guest 自选 grant | 方法不存在或权威入口拒绝；effective set 不变 | W5-2 |
| P5-G5-GUC-006 | G5 | 无有效 PG approval 或较窄 policy | 改写 GUC/env/agent-mutable config/projection 后重试 | 权威结果不变；不得创建、扩大或恢复 grant | W5-2 |
| P5-G5-REVOKE-007 | G5/G7 | 已签发 handle/approval | revoke/expire/提升 generation 后在 load/execution 及 query/invoke/provider/compensation 边界重试 | action 前拒绝；已发生外部动作按既有 V25 规则记账 | W5-1/W5-2 |
| P5-G7-SEMANTIC-008 | G7 | physical 与 semantic grant 独立组合 | 仅 physical、仅 semantic、两者兼具、未知 class/version/wildcard | 只有两层兼具且 meet 通过；其余统一 deny | W9-1 |
| P5-G7-CONSENT-009 | G7 | guest 尝试 import consent、注册新 semantic class、伪造 consent/registry version | 执行 guest→host 调用 | import/注册不可用或拒绝；host 决策不变；guest 错误不泄露策略维度 | W9-2 |
| P5-G7-BOUNDARY-010 | G7/G8 | 四类初始 semantic class 的合法/越权样本 | 在 query/invoke/provider/compensation 边界调用 | 合法样本仍受原物理/预算/V25 约束；raw SQL、直连 provider、任意 inverse 等均拒 | W9-1 |
| P5-G0-WRITER-011 | G0/G5 | 各 V29 role 与 disposable PG scratch | 非 loader 写 policy/approval；loader 直写表或绕过 admission API；第二写者并发 | 仅窄 API 可写；越权/第二写者/未合格 admission 全拒；`AM-WASM-APPROVAL-001` 通过 | W5-2 |
| P5-G0-POLICY-012 | G0 | 同一 canonical policy 与未知/重复键/浮点等非法变体 | 重算候选 `policy_digest` | 合法重算稳定；非法 canonical_json/policy 输入 reject；approval evidence 绑定同一 digest | W5-1 |

## 6. Exclusions / no-go

- 禁止 runtime grant append、agent/operator attach-policy、guest 自选 grant 或以执行中配置扩大 effective set。
- 禁止 GUC、环境变量、projection、cache 或 agent-mutable policy 作为运行时权威。
- 禁止 guest-imported consent API、component-defined semantic registry、wildcard 或未知 class 替代 host enforcement。
- 禁止把 physical handle、SQL 函数名、普通 JSON token 或 resource index 当作完整 capability。
- 禁止在 `pgagent_wasm` catalog 保存 approval/policy 权威，禁止为三个 approval digest 设置默认值或回填猜测值。
- 禁止借 `provider.action`/`compensation.action` 开通 guest 直接外部 IO、自动重试 unknown 或 `db.write`。
- 不在 core hook 中定义 digest 算法，不把 W4 的 PENDING-SPIKE 规则当作已解决。
- 不引入 MCP 管理面、wasmcp OAuth/JWT 控制面、composition、cursor/streaming 或完整 OCI/sigstore。

## 7. Open decisions & unknowns

| ID | 问题 | 选项 | 默认建议 | 验证方式 | 阻塞？ |
|---|---|---|---|---|---|
| OD-6 | 是否只接受第 2 节 hook、暂缓 addendum 其余部分 | 只接受 hook；整包接受；全部暂缓 | 可只接受 hook，但 surface/policy 相关 load 在配套 profile 就绪前保持关闭 | owner 分项记录 | 决定后续拆分，不改变当前非生效状态 |
| OD-P5-1 | 初始 semantic 闭集采用四项还是空集 | 四项；空集全 deny；其他最小子集 | 四项仅作候选；owner 未接受时按空集全 deny，不阻塞 G5 | P5-G7-SEMANTIC/BOUNDARY | 阻塞 semantic addendum 生效 |
| OD-P5-2 | 是否采用 §3 的 `policy_digest` canonical_json/SHA-256 候选公式 | 采用；改 domain/profile；另立 digest spike | 采用既有 §5.2 canonical_json 加独立 domain；core hook 始终不写算法 | golden policy corpus 与非法编码矩阵 | 阻塞 policy profile/DDL |
| OD-P5-3 | proposed-new policy/approval 的唯一写者与 additive migration 号码 | `v29_loader_admin` 窄 API；另选 role；拆 migration | 不新增 role，选 `v29_loader_admin` 窄 API；号码另按迁移合同分配 | authority matrix + AM-WASM-APPROVAL-001 | 阻塞物理 migration |
| OD-P5-4 | 若存在旧 artifact approval 数据如何迁移 | 全部重新批准；人工证明后迁移 | 全部 needs_reapproval，不回填 digest | 遗留数据审计 | 仅在存在遗留数据时阻塞 |
| OD-P5-5 | 如何消除 authority matrix 与 0006 candidate 的 approval placement/FK 冲突 | 删除 candidate approval 表及两个 FK、保留逻辑 correlation；删除表并重指跨 schema FK；另选布局并重裁 P4/P5/matrix | 默认删除 `artifact_approval` 及两个 approval FK，receipt/attestation 仅保留向 `v29_cordis` 重验的逻辑 correlation id；跨 schema FK 选项须同步修订 P4 | 0006 candidate amendment 静态检查 + P4/P5 G5 trust-chain vectors | 是，阻塞 approval placement 与物理 migration |

## 8. Definition of done

- W5 的 positive-only/versioned meet、approval evidence、runtime no-append 和 GUC 非权威均有拟文本与 vectors。
- W9 的 physical/semantic 分层、host 闭集、四个候选初始 class、无 guest consent/component registry 均有拟文本与 vectors。
- `proposed-core-hook` 只有三 digest 绑定与失效语义，不超过三句且不定义算法，可独立裁决。
- P4/P5 统一使用 `artifact_digest`、`section_digests`、`surface_digest`、`policy_digest`；approval 不复制 `section_digests` 权威。
- 明确当前 `operator_approvals` 仅用于补偿；`v29_cordis` 两张新表为 proposed-new，同时承认 0006 candidate 已有 `pgagent_wasm.artifact_approval` 与两个 FK，并以 OD-P5-5 显式裁决 amendment；三个 digest 列 NOT NULL、无默认、无猜测回填。
- authority matrix before/after 行覆盖唯一写者、窄 GRANT 与 G0 vector；没有声明任何 gate 已运行或通过。

## 9. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | 初稿：W5/W9 addendum、三 digest proposed-core-hook、proposed-new policy/approval schema 与权威矩阵。 |
| 2026-12-15 | 修订：承认 0006 candidate approval/FK 现状并新增 OD-P5-5，将 approval trust-chain 主向量移至 G5，修复 dependency/owner IDs；将 `approval_id` 统一为 uuid correlation identity。 |
