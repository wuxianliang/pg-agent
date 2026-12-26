---
id: v29-wasm-admission-v1
type: addendum-draft
status: DRAFT / technical proposal only / no separate owner authorization required
target_design: >-
  docs/designs/v29-multilang-cordis-agent-2026-12-09.md
  §5.1–§5.2、§6.3、§10.1/§10.4、§11.1、§13 G5–G7；
  docs/designs/v29-authority-matrix.md §2/§3/§5/§6；只读引用，不修改
oracle_ids: [W4]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - repository-design-sections-and-current-migration-schema-checked
    - external-reference-code-and-parser-stability-unverified
depends_on: []
blocks: [future-surface-dependent-artifact-approval]
owner_decisions: [OD-P4-1, OD-P4-2, OD-P4-3, OD-P4-4]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 Wasm artifact admission v1（addendum 草案）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件不授权代码、SQL、测试或设计文件修改。  
上游：主设计 §5.1/§5.2、§6.3、§10、§11、§13，authority matrix §2/§3/§5/§6，threat model §2/§3/§5。  
关联：`docs/plans/v29-capability-policy-v1-draft-2026-12-15.md`。两份草案共同使用 `artifact_digest`、`section_digests`、`surface_digest`、`policy_digest`，但本 addendum 不拥有 approval 或 `policy_digest` 权威。

## 1. Scope / Non-scope

本 addendum 只定义静态 artifact admission：在任何 approval 或 guest 执行之前，从实际 component bytes 解码并验证声明、import/export/type/resource surface，记录可重验的 admission 事实。

不包含：

- artifact approval、policy 签发、grant、revocation 或 install 生命周期权威；
- W1 resource ABI 定稿或 WIT 文本修改；
- OCI registry、cosign、sigstore、in-toto 完整供应链；
- runtime discovery 代替静态 surface；
- composition/flattening、query cursor、MCP/agent-facing 管理方法。

仓库核对结果：`docs/designs/v29-g0/sql/0006_wasm.sql` 已存在并列入 G0 candidate freeze index；version 6 `0006_wasm` 已在 `v29/migrations.py` 注册，但 `deferred=True`、`g1_required=False`，未作为可执行 migration 应用。该 candidate 已定义 `pgagent_wasm` schema、catalog/artifact/build/approval/attestation/query/step/log 对象与相关 roles。本文件因此是对该 candidate contract 的拟修订：`artifact_admissions` 仍是 **proposed-new** 表，但 `0006_wasm`、`pgagent_wasm` 及既有对象不得再描述为不存在。

## 2. Normative delta

### INV-W4-1 Static admission precedes approval and execution

- **目标章节**：主设计 §5.1（拟增补 manifest 与实际 bytes 一致性）、§5.2（拟增补 wasm descriptor 的 admission 引用）、§6.3（拟在 trust chain 前增加独立阶段）、§13 G5（静态 admission/trust chain 主门槛）与 G7（仅 host-import surface 联动）。
- **拟文本**：
  1. 静态 admission MUST 是独立阶段，顺序为 `artifact bytes received → static admission → approval → load/execution`；未完成合格 admission 的 artifact 不得进入 approval，也不得 instantiate 或进入 guest。
  2. admission MUST 以实际 component bytes 为唯一解码输入，先计算 raw-byte `artifact_digest`，再用锁定 `wasm-tools`/`wit-component` 解析 Component Model binary、world、imports、exports、完整 function/type/resource surface。
  3. `pgagent:component` custom section MUST 存在并带明确 schema/version；缺失、格式错误、未知字段、超限或与外部 manifest/contracts 不一致均 hard reject。
  4. import closure MUST 与批准候选闭集精确匹配，未知 import/export、版本不匹配、未声明 resource/type、type depth/size/export count 超限均 fail-closed。core artifact 不得借 admission 静默取得 host import。
  5. OCI config、registry metadata、文件名、manifest 自报 imports/exports/target、runtime discovery 或 publisher policy 只能作辅助证据，MUST NOT 替代实际 bytes 解码和一致性检查。
  6. admission 过程不得执行 guest 代码；reject 只产生 admission 失败事实，不产生完整 step receipt。
- **理由**：当前 trust chain 缺少从实际 bytes 得到静态 surface 的独立权威步骤。来源：W4。

### INV-W4-2 Shared digest fields and cryptographic re-verification

- **目标章节**：主设计 §5.2 digest 段（拟增补 wasm 字段交叉引用）、§6.3 执行前验证（拟收紧）、§10.2 不可变 bytes/digest 规则（拟增补）；具体编码规则为 **proposed-new `v29-wasm-admission-profile-v1`**。
- **拟文本**：
  1. 所有 Wasm admission/approval 文档和对象 MUST 使用统一字段名 `artifact_digest`、`section_digests`、`surface_digest`；P5 approval 另使用 `policy_digest`。不得另造同义字段形成第二套绑定。
  2. `artifact_digest` 的候选定义为 `SHA-256(exact_raw_component_bytes)`，覆盖未经解码、重编码或规格化的完整字节。每次 load MUST 从实际读取的 bytes 重算并与 admission 记录匹配；mtime+size、文件路径、digest stub、缓存成功标记均不能替代。
  3. `section_digests` 是带版本的闭合 digest map，至少包含 `pgagent_component`、`imports`、`exports`、`capabilities` 四项。各项输入是原始 section bytes 还是 canonical re-encoding，以及 imports/exports/capabilities 的精确结构化表示，均为 **PENDING-SPIKE**，本草案不冻结。
  4. `surface_digest` MUST 覆盖完整 resolved world、imports、exports、function signatures、resource/type 定义和版本坐标，而非仅 interface 名称。规范化输入、domain 和跨工具版本规则均为 **PENDING-SPIKE**；`wasm-tools component wit` 文本只能作审计显示，不能默认可作为 digest 输入。
  5. 每次 load MUST 在实际 bytes 上重验 `artifact_digest` 以及与当前 admission profile 相应的 `section_digests`/`surface_digest`；任何不匹配、profile 不支持或无法重算均 fail-closed。不得只复用安装时结果。
  6. 在 PENDING-SPIKE 规则定稿前，可以实验和比较候选编码，但不得声称 surface 跨 `wasm-tools` 版本稳定，也不得让依赖 `surface_digest` 的 approval/load 路径生效。
  7. cwasm digest、engine fingerprint 和 compiler options 继续按主设计 §5.2/§6.3 独立绑定；不得把 raw component 的 `artifact_digest` 改名为 `cwasm_digest`，也不得在 execution path 静默重编译并沿用原 approval。
- **理由**：raw bytes 完整性、嵌入声明和 resolved surface 是不同事实，且 section/surface 的稳定性尚未证实。来源：W4。

### INV-W4-3 Admission facts are not approval authority

- **目标章节**：主设计 §10.1 schema 分组（拟收紧）、§11.2 loader/admin 与 receipt writer 分工（拟澄清）；authority matrix §2/§3/§5（拟增补特定写者行）、§6（拟新增 `AM-WASM-ADMIT-001`）。
- **拟文本**：
  1. `pgagent_wasm.artifact_admissions` 及其他 admission 事实记录 MUST 只保存 admission 输入、结果和解释坐标，不保存 `approved`、approval 状态、有效 policy、grant、revocation 或 operator 决策，也不新增 `approval_id` 作为 admission 字段。
  2. `policy_digest` MUST NOT 作为 Wasm admission/catalog 的批准字段写入；它由 P5 的版本化 policy/approval 权威拥有。approval 只能通过逻辑引用绑定 `artifact_digest + surface_digest + policy_digest`，不得从 admission 记录反推批准。
  3. admission 记录 MUST append-only；同一 artifact/profile 重放返回原结果，profile 或 parser 坐标变化创建新记录，不覆盖历史。
  4. `pgagent_wasm` 与 `v29_cordis` 之间只使用逻辑 digest/approval correlation 引用，不建立跨 schema FK。approval/load 必须在各自权威事务或明确检查点重验 digest 和 admission 结果。
  5. catalog 写入 MUST 仅经窄 SECURITY DEFINER admission API；executor、receipt writer、runtime、operator 和 agent 不得直写 admission 记录。
  6. **既有 candidate 矛盾与必需 amendment**：authority matrix §2 把 policy/approval 归入 `v29_cordis`，但现有 `0006_wasm.sql` candidate 已把 `pgagent_wasm.artifact_approval` 放在 Wasm schema，并由 `artifact_build_attestation_exact_approval_fk` 与 `step_receipts_exact_approval_fk` 引用。采纳本条和 P5 的放置方案，必须先由 owner 通过 P5 OD-P5-5 明确批准 0006 candidate amendment：移除 `artifact_approval` 及其 GRANT，并同时删除或重指上述两个 approval FK。按本条第 4 项的默认方案，应删除两个 FK，仅把 attestation/step receipt 上的 `approval_id` 保留为向 `v29_cordis` 权威重验的逻辑 correlation id，而不是本地批准事实或 `artifact_admissions` 字段；若 owner 改选物理跨 schema FK，必须在同一决策中修订第 4 项并把两个 FK 一并重指。不得留下指向已删除表的 FK，也不得静默忽略既有 candidate 对象。
- **理由**：把 approval 放入 Wasm admission/catalog 会形成第二权威，放宽写者会让 executor 自证可执行；既有 candidate 的矛盾必须显式裁决而非隐式覆盖。来源：W4 与 Oracle 权威分层裁决。

## 3. Schema / authority-matrix delta

### 3.1 Proposed-new admission table in an existing candidate contract

目标是对现有 G0 candidate `docs/designs/v29-g0/sql/0006_wasm.sql` 的显式拟修订；version 6 已注册但 deferred/not applied，不是再虚构一个 `0006_wasm`。建议在该 candidate amendment 中新增逻辑表 `pgagent_wasm.artifact_admissions`，最终物理 DDL 与既有对象/GRANT 的联动须在后续实施授权中评审。既有 `artifact`、`artifact_build`、`artifact_approval`、`artifact_build_attestation`、`query_registrations`、`step_receipts`、`step_query_logs` 均为 candidate 已有对象；其中 approval 对象及两个 FK 的处置必须按 INV-W4-3 第 6 项和 P5 OD-P5-5 一并裁决。

| 字段 | 候选类型/约束 | 含义 |
|---|---|---|
| `artifact_digest` | `text NOT NULL`；64 位小写 SHA-256 hex | 实际 raw component bytes 的内容身份 |
| `admission_profile_version` | `text NOT NULL` | section/surface profile 与封闭 schema 的版本 |
| `parser_toolchain_digest` | `text NOT NULL` | 锁定 parser/decoder/toolchain 坐标；不是 approval builder 身份 |
| `section_digests` | `jsonb NOT NULL`；闭合 object；合格行至少含四个规定键 | embedded section/import/export/capability digest 集合；早期 reject 可为空 object |
| `surface_digest` | `text NULL`；合格行 `NOT NULL` | 完整 resolved surface 的规范化 digest；规则 PENDING-SPIKE |
| `admission_result` | `jsonb NOT NULL`；闭合 object | 仅 `state`、`reason_code`、`checked_at`、`checker_principal` 及 profile 诊断，不含 approval/policy/grant |

候选键与约束：

```text
PRIMARY KEY (artifact_digest, admission_profile_version)
admission_result.state ∈ {admitted, rejected}
state=admitted ⇒ surface_digest IS NOT NULL
                  AND section_digests 含 pgagent_component/imports/exports/capabilities
所有 digest 值满足各自 profile；未知 admission_result 字段 reject
禁止列：approval_id / approved / approval_state / policy_digest /
        effective_policy / grants / revoked_at / operator_decision
```

`artifact_digest` 相同但 admission profile 不同的记录可以并存；同键重放必须返回相同结果，不得 UPDATE 覆盖。失败记录不授权执行，合格记录也不表示已批准。

### 3.2 Authority matrix before/after 行

| 位置 | Before（当前文本） | After（拟文本） |
|---|---|---|
| §2 `pgagent_wasm` 行 | schema owner 为 wasm extension owner；内容 WASM catalog/artifact/step/query log；写者 pgagent_wasm executor | 拆明：`artifact_admissions` 由 `v29_wasm_extension_owner` 持有 DDL，唯一逻辑写者为经窄 admission API 的 `v29_loader_admin`；executor 仅保留其 step/query log 写域，不能写 admission |
| §3 跨层写者 | 无 artifact admission 专行 | 新增：`artifact admission 事实 → v29_loader_admin（窄 admission API）`；同事务写 digest 与 admission result；禁止 executor 自写、自检、自批及 catalog 保存 approval |
| §5 `pgagent_wasm catalog` / loader_admin | `管理写限定` | 收紧为 `artifact_admissions` 的指定 SECURITY DEFINER INSERT/重放入口；无通用 table RW、无 UPDATE/DELETE、无 approval/policy 写权限由此派生 |
| §6 G0 vectors | 无 `AM-WASM-ADMIT-001` | 新增 `AM-WASM-ADMIT-001`：catalog 写者不能写 approval；approval 不能引用未合格 admission 的 digest；executor/receipt writer 不能改 admission |

`v29_loader_admin` 是否同时成为 artifact approval 写者由 P5 单独裁决；本表的 admission 写权限不自动授予任何 `v29_cordis` 表权限。SECURITY DEFINER 函数继续固定 `search_path`，只暴露窄方法。

## 4. Conformance vectors

以下均为拟新增 vector，不是已运行结果。

| Vector ID | Gate | Setup | Action | Expected | Covers INV |
|---|---|---|---|---|---|
| P4-G5-ADMIT-001 | G5 | 同一 artifact、同一 lock/profile，两次独立 clean admission | 从相同 bytes 重算全部字段 | `artifact_digest`、`section_digests`、`surface_digest` 和合格结果稳定；重放不新增/覆盖矛盾记录 | W4-1/W4-2 |
| P4-G5-SECTION-002 | G5 | 合格 artifact 及其 section 变体 | 分别缺失 `pgagent:component`、加入未知字段、篡改 section bytes、改变 schema version | 全部 hard reject；零 instantiate/guest；失败 reason 可区分 | W4-1/W4-2 |
| P4-G5-SURFACE-003 | G5 | import/export/resource/type surface 变体 | 伪造 import、增加未知 export、改变函数签名/resource/type、超过 depth/size/count cap | 全部 fail-closed；surface 变化不能沿用旧 digest | W4-1/W4-2 |
| P4-G5-MANIFEST-004 | G5 | bytes、embedded declaration、manifest/contracts 不一致的样本 | 尝试 admission | 不一致 hard reject；不得以 runtime discovery 或 manifest 覆盖 bytes | W4-1 |
| P4-G5-OCI-005 | G5 | OCI 自报 imports/exports/target 与 bytes 冲突；仅 mtime+size 相同或 digest stub 的样本 | 尝试 admission/load | 全部 reject；实际 bytes 重算优先于自报和缓存标记 | W4-1/W4-2 |
| P4-G5-REVERIFY-006 | G5 | 初次合格 admission 后替换同路径 bytes 或 section | 再次 load，不改变文件 mtime+size | raw/section/surface 重验失败；不得进入 guest或沿用旧 approval | W4-2 |
| P4-G6-PROFILE-007 | G6 | 同一 bytes 在不同 parser/profile 版本下解码 | 比较规范化结果与文本显示 | 只声称已证明的版本内稳定性；未证明跨版本重算时 fail-closed | W4-2 |
| P4-G0-WRITER-008 | G0 | 各 V29 role 的 disposable PG scratch | executor/receipt writer/runtime/operator 写 admission；loader 写超范围字段或 approval | 非授权写全拒；admission 记录无 approval 字段；candidate amendment 不遗留本地 approval authority；`AM-WASM-ADMIT-001` 通过 | W4-3 |
| P4-G5-APPROVAL-009 | G5 | 未 admission、rejected admission、digest 不匹配及合格但未 approval 的 artifact | 分别尝试 approval/load | 未合格 admission 不可 approval/load；合格但未 approval 仍不可执行 | W4-1/W4-3 |

## 5. Exclusions / no-go

- 禁止信任 OCI 自报 imports/exports/target、文件名或 publisher 声明作为 admission 事实。
- 禁止用 mtime+size、validation stamp、digest stub 或安装时缓存代替每次 cryptographic re-verify。
- 禁止在 `pgagent_wasm` catalog 保存 approval 状态、effective policy、grant/revoke 或 `policy_digest` 权威。
- 禁止 executor/receipt writer 自写 admission，禁止 runtime discovery 覆盖静态 bytes surface。
- 禁止把 `wasm-tools component wit` 的人类可读文本默认定为稳定 digest 输入。
- 禁止在 PENDING-SPIKE 解决前宣称自定义 section canonical bytes 或 surface digest 跨工具版本稳定。
- 不在本 addendum 引入 W1 ABI、runtime grant append、guest consent、MCP 管理面、composition、完整 OCI/sigstore 或任何 `db.write`。

## 6. Open decisions & unknowns

| ID | 问题 | 选项 | 默认建议 | 验证方式 | 阻塞？ |
|---|---|---|---|---|---|
| OD-P4-1 | `section_digests` 使用原始 bytes 还是 canonical re-encoding | 原始 bytes；规范化重编码；两者分字段记录 | **PENDING-SPIKE**；先比较篡改检测和跨工具稳定性，不预选算法 | custom-section round-trip/rewrite spike | 阻塞 profile 定稿 |
| OD-P4-2 | `surface_digest` 的完整结构化 normalized representation 与版本承诺 | 锁定版本内稳定；承诺跨版本；不支持则 fail-closed | **PENDING-SPIKE**；只承诺已实测的锁定版本，文本 WIT 仅显示 | resolved type/resource corpus、版本矩阵 | 阻塞 surface-dependent approval/load |
| OD-P4-3 | digest spike 放在哪里 | 扩展 P3；独立小 spike | 独立小 spike，保持 P3 仅 W1 | owner 选择并授权实验范围 | 阻塞 OD-P4-1/2 |
| OD-P4-4 | `artifact_digest` 是否采用 raw SHA-256 候选定义 | 采用；加独立 domain；另选并版本化 | 采用 raw SHA-256，与主设计现有 raw digest 习惯一致；变更须新 profile | golden bytes vectors | 阻塞物理 DDL，不阻塞静态阶段原则 |

## 7. Definition of done

- 静态 admission 明确先于 approval/load，实际 bytes 解码、嵌入 section、import/export/surface 和 hard-reject 规则均有拟文本与 vector。
- catalog 字段表完整，且只含 `artifact_digest`、`section_digests`、`surface_digest` 与 admission 结果/解释坐标；没有任何批准字段。
- `policy_digest` 只作为 P5 外部绑定名出现，不进入 Wasm catalog 权威。
- section/surface canonical digest 规则均明确标为 `PENDING-SPIKE`，没有伪装成已验证或已冻结。
- authority matrix before/after 行覆盖唯一写者、窄 GRANT 和 `AM-WASM-ADMIT-001`。
- `0006_wasm` 已存在且为已注册、deferred/not applied 的 G0 candidate contract；仅 `artifact_admissions` 标为 proposed-new，既有 approval 对象与两个 FK 的 amendment 已显式交给 P5 OD-P5-5，没有声明 gate 已运行或通过。

## 8. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | 初稿：W4 静态 admission、共享 digest 字段、proposed-new catalog、权威分层与 PENDING-SPIKE 规则。 |
| 2026-12-15 | 修订：纠正 0006 candidate 对象状态，显式声明 approval/FK amendment，将静态 admission 主向量归还 G5，并补齐 owner IDs。 |
