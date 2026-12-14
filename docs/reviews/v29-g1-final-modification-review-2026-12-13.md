# V29 G1 最终修改意见独立重审

日期：2026-12-13  
状态：最终评审建议；只读源码核验；**不是 owner approval、不是 G1-R/G2+ gate pass、不是实现授权**。  
审查导引：`docs/plans/v29-g2-congenital-defect-audit-2026-12-13.md`  
权威边界：`docs/reviews/v29-g0-signoff-package.md` §8 已签 **V29 G1 gate pass**；本文不改写该历史签认、G1 conformance/matrix/deviation、reference freeze 或任何冻结件。
**2026-12-14 更新**：已纳入 V27 N5（`7e6aaaa`）与 Supabase Wasm FDW 教训（`a47b0bb`）。更新集中在 §10 补遗；§1–§9 保留为 2026-12-13 首次独立重审记录，凡与 §10 冲突处以 §10 为准。

---

## 1. 执行摘要与最终 verdict

**最终 verdict：G1 gate pass 在其 owner-signed 精确范围内继续有效，但 G1 工件不能按当前形状直接冻结为 G2–G7 的向上基础。** 应启动一次显式 owner-approved **G1-R candidate**：只修订 migration/registry/profile/receipt/test/runner 等承载机制，使后续 schema 与合同能够以可审计、可重签认的方式进入；G2/G3/G4/G5/G7 的结构修补必须在各自 gate 前作为新 candidate 冻结，**不得静默并入已签 G1 历史**。

本次重审没有把 congenital defect audit 当作结论，而是按五个证据域独立核验：migration/G1-R、Cordis G2、exec/obligation G3、session/runtime G4、wasm/capability G5/G7。结论如下：

- audit 列出的 **29 条发现无一被整体拒绝**；
- **24 条实质确认**（其中若干仅需修正行号、路径或措辞）；
- **3 条确认并升级优先级**：G3-05、G3-10、G3-11；
- **2 条须修正范围或证据后才能成立**：G5-02、G5-05；
- G5-03/G5-04/G5-06/G5-07 的严重性高于 audit 正文表述或其自身证据登记表所示，需 owner 显式裁决优先级与责任边界；
- 最重要的横向结论是：当前问题**不是推翻 G1 重做**，而是 G1 的承载机制把五步 registry、receipt、runner、stub policy 和测试 profile 焊死，导致后续合法修补无法注册、验证和签认。

必须保留的 G1 方向：唯一 migration orchestrator/version ledger、分 schema、Cordis 权威与 runtime projection 分离、canonical request bytes + principal/request_key 幂等、append-only events + allocator、execution/boundary/outcome/settle 分阶段、compensation 独立 execution/attempt、单一 Cordis debt ledger、successor_readiness 分阶段 barrier、0006 wasm descriptor canonical bytes 与复合 FK 信任链骨架。

---

## 2. 审计方法与证据边界

### 2.1 方法

1. 以 `docs/plans/v29-g2-congenital-defect-audit-2026-12-13.md` 为导引，逐条对照源码，不把其结论直接当作事实。
2. 独立检查 V29 G1 侧：`v29/migrations.py`、`v29/cordis/schema_v1.sql`、`v29/cordis/ports.py`、`v29/exec/schema_v1.sql`、`v29/exec/seam.py`、`v29/contracts/envelope.py`、`v29/runtime/{session,worker,gateway}.py`、`v29/tests/test_contracts.py`、`v29/tests/test_session.py`、`v29/g1_vector_runner.py`、`v29/tests/test_g1_vector_runner.py`。
3. 对照真实 V24/V25/V26/V27 代码与文档：V24 Cordis/kernel/scanner/teardown，V25 strict_json/types/owner/fake ledger，V26 W2/W7/schema 合同，V27 session/runtime/cursor。V26 spike 只作为反例或参考，不作为生产证明。
4. 抽查了承载结论的关键行号；对证据不足或行号错位之处在本文明确标记为修正或 residual。

### 2.2 证据边界

- 未连接数据库，未调用 provider，未运行 live gate，未执行 scratch 数据库修正。
- 本文所有行号基于 2026-12-13 当前工作区静态文本；后续改动可能使行号漂移，应以符号与内容共同定位。
- 未重新计算 `v29/.scratch/g2/*.json` 证据文件哈希；其内容只作 audit 来源线索。
- 本文不构成 owner approval，不授权实现，不关闭 D2/D4–D10，不把任何静态检查当作 live gate。
- G1 已签历史以 `docs/reviews/v29-g0-signoff-package.md:119-141` 为准：owner approved exact candidate commit `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5`，vector result 5 pass / 0 fail / 43 not_run。本文不重写、不扩展、不收缩该历史事实。

---

## 3. 对 congenital defect audit 各条发现的最终处置表

优先级含义：P0 = 对应 gate 前必须冻结/修复；P1 = 对应 gate 前必须完成但可在合同细节裁决后实施；P2 = 不单独阻塞 gate 但应在冻结前完成。

| ID | 处置 | 最终优先级 / gate | 核验结论与最终动作 |
|---|---|---|---|
| G2-01 reconcile 单 inflight | **确认**（行号/路径小修正） | P0 / G2 | `v29/cordis/schema_v1.sql:541` 的 kind 含 `command_reconcile`，但 `:557-559` 只有 `effects_one_model_inflight`。V24 硬约束实际在 `v24/cordis/sql/17_effects.sql:27`；测试路径应为 `v24/cordis/dp6/test_scanner.py:599-640`。动作：未来 schema artifact 新增 `(fiber_id) WHERE kind='command_reconcile' AND status IN ('ready','claimed')` partial unique，并补 `command_reconcile ⇒ fiber_id NOT NULL`。 |
| G2-02 inverse descriptor | **确认，证据强度升级** | P0 / G2 | V29 `schema_v1.sql:423-441` 仅要求 inverse 为 object；V24 `14_contributions.sql:11-13` 已有 op 闭集且 `unknown` 强制 debt，V29 相对 V24 是合同回退。动作：新增 `v29-cordis-inverse/v1`，冻结 version/kind/original_effect_id/owner/observation domain/debt/compensation linkage/attempt 绑定与 seq DESC cursor。 |
| G2-03 event identity/dedupe | **确认** | P1 合同、G2 实现 / G2 | V29 `schema_v1.sql:563-585` 只有 `event_id/global_seq/entity_seq` 约束；无逻辑 dedupe identity。audit 纠错正确：V24 exact tuple 以 effect 为粒度，不能照搬。动作：定义 event taxonomy + deterministic `event_id` 或 `event_dedupe_digest`，区分 one-shot/progress/per-child/resource。 |
| G2-04 Cordis 端口缺失 | **确认**（V24 引注修正） | P0 / G2 | `v29/cordis/ports.py` 只含 artifact path checked-read 与 EvidenceStore；无 Command/Query/Driver/SessionCommand Protocol。audit 引 `v24/kernel/contracts.py:26-127` 实为值类型，真正参考为 `v24/kernel/commands.py:86`、`queries.py:29`、`driver.py:21`、`bindings.py:39` 等。动作：在 ports.py 新增四个纯类型 Protocol，不持连接、不做 I/O。 |
| G2-05 migration/G1-R | **确认并精化** | P0 / G1-R→G2 | `v29/migrations.py:527` 硬钉 `schema_v1.sql`；`:594-596` 固定五步集合；`:1490-1523` 只接受 1–6；`:5025-5093` receipt 焊死五步；`v29/tests/test_contracts.py:607-725` validator 同步焊死；`v29/g1_vector_runner.py:443-528` 消费 live registry。精化：版本 6 defer 特例已是 sparse 雏形，不是从零建设；`STUB_POLICY` 不是单常量，而是散落不变量。动作：G1-R 做 data-driven registry、泛化 sparse ledger、versioned stub policy、receipt v3/分支、runner frozen profile。 |
| G3-01 canonical codec 分叉 | **确认** | P0 / G3 前裁决 | V25 `strict_json.rs:637-641` 对 `\b\t\n\f\r` 用短转义；V29 `envelope.py:96-103` 对所有控制字符统一 `\u00xx`。动作：保留 V29 已签字节；owner 裁决 domain codec profile 或 envelope v2；补跨实现 golden vectors。不得静默改写 G1 canonical bytes。 |
| G3-02 身份 JSON canonical bytes | **确认（细节修正）** | P0 / G3 | `v29/exec/schema_v1.sql:48-50,69-76,127,244,253,271,285,309-310,331` 多处身份/凭证仍为 jsonb/text digest，缺可重算 preimage。修正：`execution_input_snapshots.exact_request_bytes` 已保存输入原文，但不覆盖 ticket/outcome/policy/admission descriptor。动作：新增 `*_canonical bytea` 或等价 canonical-text 约束，jsonb 降为 projection。 |
| G3-03 obligation 通用写回执 | **确认** | P0 / G3 | `v29/exec/schema_v1.sql:319` 只有 compensation admission replay unique；`obligation_create/mark_*` 无通用 receipt 表。动作：新增 `obligation_request_receipts(principal,request_key,method,payload_digest,receipt_bytes)`，同键同 payload replay 原 receipt，异 payload conflict。 |
| G3-04 obligation envelope 矛盾 | **确认** | P0 / G3 前裁决 | `docs/designs/v29-obligation-api-v1.md:59` 使用 seam v1，但 `:96` 要求 `disposition=invalid`；`docs/designs/v29-exec-seam-v1.md:30` 与 `v29/contracts/envelope.py:23` 五态闭集无 `invalid`。动作：独立 obligation envelope 或 owner-approved errata/v2；不得把 invalid 映射成 stale/unknown。 |
| G3-05 permit native/wire 边界 | **确认并升级** | **P0** / G3 前裁决 | audit 原 P1。`v25/core/src/types.rs:425-489` DispatchPermit 非 Clone/serde；G0 `security_definer_api.sql:11-14` 排除 SQL entrypoint；但 `v29/exec/seam.py:56-64` 仍将 `commit_boundary` 的 `permit` 写入 wire payload keys，且测试锁死。动作：将 claim/commit_boundary 明确分裂为 native-only 或 errata/v2；wire 仅允许不透明 handle 语义。 |
| G3-06 compensation 执行链连接 | **确认** | P1 / G3 | `v29/exec/schema_v1.sql:299-334` 的 `boundary_ref/evidence_ref` 为无 FK 文本，无 execution/boundary/evidence 结构化关联，也无 approval 消费绑定。动作：新增 FK/关联表及 approval_id/consumed_by 字段。 |
| G3-07 settle 复合一致性 | **确认** | P1 / G3 | `settle_receipts` 已有单列 outcome receipt FK 与 execution FK（`schema_v1.sql:147-165`），audit 纠错正确；缺 outcome/digest/ticket/visible 一致性。动作：保留现有 FK，新增复合 FK/trigger/检查。 |
| G3-08 immutable 与 blanket UPDATE | **确认** | P1 / G3 | `schema_v1.sql:290` 注释声明 identity/origin/policy immutable；`:384-387` 对 external_obligations/compensation_attempts 授 blanket UPDATE。动作：改列级 UPDATE 白名单或触发器。 |
| G3-09 per-fence authorization expiry | **确认** | P1 / G3 | audit 纠错正确：`owner_incarnations` admission 字段已存在，不能重复添加；真正缺口是 claim 未 commit boundary 时 per-fence expiry 无持久来源。动作：新增 per-fence expiry 表或 execution claim 列，供 successor admit_after 重算。 |
| G3-10 逐方法 payload schema | **确认并升级** | **P0** / G3 | audit 原 P1。`v29/exec/seam.py:56-64` 的 payload key 常量未被 `parse_request`（`:292-294`）使用，且只覆盖 7 个 LedgerPort 方法，Owner/Obligation 方法无 schema。动作：逐方法 JSON Schema/常量表必须进入解析层并覆盖全部 seam 方法。 |
| G3-11 parser/error 联合不变量 | **确认并升级** | **P1** / G3 冻结前 | audit 原 P2。`v29/contracts/envelope.py` 无显式 byte/depth/key 上限；response 校验不强制 ok/disposition/error 联合不变量。动作：冻结 ParseLimits 等价物、错误码形状、ok/disposition/error 组合约束与负例。 |
| G4-01 session/operator envelope | **确认** | P0 / G4 | 主设计 `:716` 六态含 `invalid`、`:729` session/operator error codes、`:895` operator 复用；V29 `envelope.py:23` 只有五态。动作：新增独立 `v29-session-api/v1` envelope，exec seam v1 不变。 |
| G4-02 cursor authority 分裂 | **确认（范围精化）** | P1 / G4 | `runs` 只有 `driving_generation`（`schema_v1.sql:367-402`）；projection 的 registration/epoch/revision 在 `v29/migrations.py` step 5，不在 cordis schema。真正缺口是 `epoch_no`/incarnation 权威归属与 projection-local reset cookie 分裂，而不是简单给 runs 加三列。动作：authority-first cursor 合同，显式裁决 epoch owner。 |
| G4-03 request receipt 历史 | **确认** | P1 / G4 | 主设计 `:704` 要求 pending 不改写、terminal append linked receipt；`schema_v1.sql:593-620` 只有单行 `response_envelope/request_state/resolved_at`。动作：新增 append-only `request_receipts` 子表，requests 保留索引。 |
| G4-04 runtime skeleton 测试锁死 | **确认** | P1 / G4，测试改造需纳入 G1-R scope | `v29/runtime/{session,worker,gateway}.py` 为空 skeleton；`v29/tests/test_session.py:229-254` 精确强制空 `__all__`、无 imports/calls。动作：owner 批准后把 inert pin 改为端口/禁止直连 DB 的结构断言，归档 G1 inert case。 |
| G5-01 wasm install trust chain | **确认，边界需修正** | P0 / G5 | `schema_v1.sql:256-295` 对 wasm_component 不要求 build/approval/attestation；`:806` loader 可直插 installs。主设计要求“执行前”验证，未必然要求 install-time；因此 owner 需裁决 admission boundary。附加重症：0006 `:262-268` 使 approval 与 artifact catalog INSERT 同属 loader_admin，存在自证。动作：收窄直插或定义唯一 admission/prepare 入口，一次验证 exact chain，并分离 approve/install 主体。 |
| G5-02 attempt/wasm 映射 | **修正后确认；范围降级但优先级保留** | P0 / G5 | audit 称映射缺失过度：`v29/exec/schema_v1.sql:259-295` 已有 `effect_id`→`external_execution_id`。真正缺口是无 attempt 级、无 wasm `step_execution_id/step_attempt` 映射；0006 `:181-224` 也自述 step id 不是 V25 external execution id。动作：新增不可变 adapter mapping。 |
| G5-03 output commitment profile | **确认并升级合同缺口** | P0 / G0 补交付→G5 | 0006 `:193` 仅 text、`:215` 非空、`:224` 明言未冻结 profile bytes；主设计 `:225,:385` 要求 G0 冻结。动作：冻结 `pgagent-output-commitment-cbor-v1` 的 physical profile/envelope schema/output hash schema/golden vectors，并列改 closed enum。此是合同交付缺口，不回溯推翻 G1 signoff。 |
| G5-04 approval/fingerprint/attestation | **确认并升级严重性** | P0 / G5 | 0006 `:86-110` artifact_approval 无 status/revoked_at/expiry/consumed；`:99` 同 artifact 可多 approval 且无当前有效规则；attestation evidence 只有 digest/free-text ref；approval 与 attestation 均可由 loader_admin 自证。动作：定义状态机、选择/撤销/审计、builder trust root、engine/compiler canonical manifest、build evidence schema。可借鉴 `v29_cordis.operator_approvals` 形状但不得混同。 |
| G5-05 CAS reference/retention | **修正后确认** | P1 / G5 | audit 引 `ports.py:231-245` 作 CAS primitive 不准确；它是路径 checked-read。真正可复用形状在 `v29/exec/schema_v1.sql:202-206,225-229`。0006 `source_cas_ref/cwasm_cas_ref` 仍是可空自由文本。动作：闭集 CAS ref，补 store_id/manifest_digest/object_digest/offset/length/visibility/retention。 |
| G5-06 step failure/budget/evidence | **确认；独立升级** | P0 / G5 | 0006 `:181-224` 只有 input/output hash、fuel、任意 budget_usage object；缺 outcome/error class、cancel/OOM、limits-vs-actual、hard/coarse/observed、cleanup/debt、evidence_ref。修正：pre-guest admission 失败不得伪造 step receipt；应区分 in-step failure receipt 与 admission audit。动作：冻结 versioned budget/output_hash branch schema。 |
| G5-07 receipt writer 角色 | **确认；owner 决策 P0** | P0 决策 / G5 | `schema_v1.sql:21-22` receipt_writer 被授给 executor，独立角色名不副实；authority matrix `:30` 与 `:72` 还存在 catalog 写者矛盾。动作：owner 二选一：真分离窄 API，或显式合并并同步主设计/matrix/threat model。改已签 role grant 属 G1-R candidate。 |
| G7-01 capability/callback/reentry | **确认，附写路径前置** | P1 / G7 | 0006 `:144-179` query_registrations 明言不是 capability handle；V29 无 handle/callback/reentry 表。主设计 G7 授权写路径未包含 SQL/migration artifact。动作：先裁决写路径，再新增 capability handle、callback registration、reentry context/fence。 |
| G7-02 同 snapshot 因果链 | **确认** | P1 / G7 | `step_query_logs` 只有 `snapshot_evidence_digest` hex；无 host_call_id、parent/child、reentry_depth、capability_digest，也无 snapshot 身份域。动作：新增因果链字段/表与 snapshot profile；跨 snapshot 必须显式新 attempt。 |

---

## 4. V29 G1 最终修改意见总表（文件级）

以下全部是**建议**，本文未执行任何修改。动作“保留”表示不改已签 bytes；“修改/新增”必须进入新 candidate 并重新签认。

| 文件 / 符号 | 动作 | 优先级 / gate | 兼容策略 | 验收测试 | owner 裁决需求 |
|---|---|---|---|---|---|
| `docs/reviews/v29-g0-signoff-package.md` §8、G1 conformance/matrix/deviation、reference freeze | **保留** | P0 / 全部 | 已签历史只读；新工作以 addendum/candidate 另行签认 | 后续 candidate 必须引用原 digest/commit 且不宣称改写历史 | OG-G1-HISTORY |
| `v29/migrations.py` `_load_registrar_file_steps:510-542` | **修改** | P0 / G1-R | data-driven registry；versions 1–5 artifact bytes/digest 不变 | 新旧 registry 对 G1 五步输出 digest 完全相等 | OG-G1R-SCOPE |
| `v29/migrations.py` `_load_step_registry:575-615` | **修改** | P0 / G1-R | 用显式版本→registrar/artifact/profile 映射替代硬编码集合；保留 fail-closed | registry 正负矩阵；未批准版本仍拒绝 | OG-ORDER-G2 + OG-G1R-SCOPE |
| `v29/migrations.py` `_validate_ledger:1490-1523` | **修改** | P0 / G1-R | 将版本 6 defer 特例泛化为 per-version sparse policy；1–5 前缀兼容 | sparse version 7、缺失 registrar、unknown higher version 负例 | OG-ORDER-G2 |
| `v29/migrations.py` stub invariant `:1079-1114`、receipt policy `:5036` | **修改** | P0 / G1-R | 把散落 stub 规则收敛为 versioned policy；旧 stub body 逐字节不变 | 旧 34 函数 P0001 矩阵仍通过；新 step 不受旧 policy 误约束 | OG-G1R-SCOPE / OG-STUB |
| `v29/migrations.py` receipt producer `:5025-5093`；`v29/tests/test_contracts.py:607-725` | **新增/替换分支** | P0 / G1-R | v2 receipt/coverage 冻结可读；新增 v3 或显式 profile 分支，不回写 v2 | v2 fixture regression + v3 schema/replay/digest vectors | OG-G1-HISTORY |
| `v29/g1_vector_runner.py:443-528`、`v29/tests/test_g1_vector_runner.py` | **修改** | P0 / G1-R | runner 注入 frozen G1 registry profile，不消费 live mutable registry；runner identity 保持历史语义 | registry 含版本 7 时 G1 closed vectors 仍只 apply 1–5 | OG-G1R-SCOPE |
| `v29/cordis/migrations.py`、`v29/exec/migrations.py` | **修改** | P0 / G1-R/G2 | declarations 变为 data-driven 注册输入；不放宽已签 `schema_v1.sql` digest | schema_v2 可注册；未知 filename/version fail-closed | OG-ORDER-G2 |
| `v29/cordis/schema_v1.sql` | **保留；后续新增 schema artifact** | P0 / G2+ | 不原地改已签 SQL；reconcile/inverse/event/request/cursor/role 修补进入批准的新 schema candidate | 新 schema 静态 digest pin + scratch live migration 验收 | OG-G1-HISTORY + OG-ORDER-G2 |
| `v29/cordis/ports.py` | **新增** | P0 / G2 | 保留现有 artifact/EvidenceStore；新增 Command/Query/Driver/SessionCommand Protocol，纯类型无 I/O | Protocol shape、无 DB/network import、runtime 不得直连表 | 无需单独裁决，随 G2 合同 |
| `v29/contracts/envelope.py` | **保留；派生新合同** | P0 / G3/G4 | 不改写 G1 canonical bytes/disposition 闭集；domain codec、obligation/session envelope 走新 artifact 或 errata/v2 | V25↔V29 golden vectors；invalid/replay/conflict vectors | OG-CANONICAL-CODEC / OG-OBLIGATION-ENVELOPE / OG-SESSION-ENVELOPE |
| `v29/exec/seam.py` | **修改（新版本/分支）** | P0 / G3 | seam v1 不静默改；native-only 与 wire 方法集分裂；payload schema 在 parse 层强制；parser limits 作为新版本约束 | per-method unknown/extra field 负例、permit 跨 SQL 负例、ParseLimits 负例 | OG-PERMIT-BOUNDARY（建议新增） |
| `v29/exec/schema_v1.sql` | **保留；后续 additive schema** | P0/P1 / G3 | 不原地改；canonical bytea、obligation receipts、compensation FK、settle 复合、per-fence expiry、列级 grants 进入新 migration | digest 可由库内 canonical bytes 重算；ACK-loss replay；invisible/mismatched settle 拒绝 | OG-OBLIGATION-ENVELOPE 相关 |
| `docs/designs/v29-exec-seam-v1.md`、`docs/designs/v29-obligation-api-v1.md` | **保留 + 新增 errata/v2** | P0 / G3 | 不静默改 v1 文本；以 owner-approved errata/v2 解决 invalid/permit 边界 | 合同 golden vectors 与文本一致性检查 | OG-OBLIGATION-ENVELOPE / OG-PERMIT-BOUNDARY |
| `v29/runtime/session.py`、`worker.py`、`gateway.py`；`v29/tests/test_session.py` | **修改** | P1 / G4，测试 profile 属 G1-R | G1 inert 形状归档；G4 再实现端口骨架，测试改为端口/无直连 DB 断言 | inert 档案 regression + 新 runtime structural tests | OG-G1R-SCOPE / OG-CURSOR-AUTHORITY |
| `v29/cordis/schema_v1.sql` requests/runs/projection 相关 | **新增合同与表** | P1 / G4 | cursor authority 与 projection-local cookie 分离；append-only request_receipts，不改写 pending | cursor stale/redirected/expired vectors；pending→terminal append-only 链 | OG-CURSOR-AUTHORITY |
| `docs/designs/v29-g0/sql/0006_wasm.sql` | **保留 pinned candidate；不原地改** | P0 / G5 | 0006 digest 已 pin；修补须走新 candidate 或 G5 deployable schema | digest continuity + new candidate freeze validation | OG-WASM-TRUST |
| 未来 `v29/wasm/pgagent_wasm/sql/schema.sql` / `migrations.py` | **新增** | P0/P1 / G5/G7 | exact trust chain、attempt mapping、closed output enum、approval lifecycle、CAS ref、receipt schema、capability/reentry 表按 gate 引入 | G5 trust/mapping/budget vectors；G7 capability/reentry vectors | OG-WASM-TRUST / OG-WASM-MAPPING / OG-WASM-ROLE |
| `docs/designs/v29-authority-matrix.md`、主设计、threat model | **修改合同文本（新 candidate）** | P0 决策 / G5 | 解决 receipt writer/catalog writer 矛盾；文本与 ACL 同步重签 | matrix-vs-SQL 机检一致性 | OG-WASM-ROLE |

---

## 5. 分阶段实施顺序

### R0：owner 裁决先行

在任何实现前冻结：G1-R scope、版本顺序、canonical codec、obligation/session envelope、permit native/wire、inverse/event/cursor、wasm trust/mapping/role/write-path。R0 输出只需 owner decision 与合同 errata/candidate，不写实现。

### R1：G1-R candidate（承载机制，不是 G2 实现）

1. data-driven migration registry；
2. sparse ledger policy（泛化版本 6 特例；批准 6=wasm、7=Cordis G2）；
3. versioned stub policy；
4. receipt v3 或参数化分支，v2 冻结可读；
5. G1 vector runner frozen historical profile；
6. `test_session.py` inert pin 归档/拆 profile；
7. 新 candidate 全部重新签认。

**禁止**：把 G2+ schema 修复伪装成 G1 历史修正；原地改已签 SQL/test/receipt/coverage/freeze。

### R2：G2 Cordis kernel

1. per-fiber reconcile single-inflight；
2. `v29-cordis-inverse/v1`；
3. event taxonomy/dedupe；
4. Cordis Command/Query/Driver/SessionCommand ports；
5. 注册并执行批准的 Cordis schema_v2。

### R3：G3 exec/obligation

1. canonical codec profile / cross-language golden；
2. 身份 JSON canonical bytes；
3. obligation request receipts；
4. obligation envelope errata/v2；
5. permit native/wire split；
6. compensation linkage、settle composite constraint、列级 UPDATE、per-fence expiry；
7. 全方法 payload schema 与 parser limits。

### R4：G4 session/runtime

1. independent session/operator envelope；
2. cursor authority split，裁决 epoch owner/incarnation persistence；
3. append-only request receipt history；
4. runtime skeleton 实现与测试从 inert pin 切换到端口/结构断言。

### R5：G5 wasm

1. owner 裁决 install/prepare admission boundary 与 approve/install 分离；
2. exact artifact/build/approval/attestation chain；
3. effect/external/step attempt mapping；
4. output commitment CBOR profile；
5. approval/fingerprint/attestation/evidence schema；
6. closed CAS reference；
7. step outcome/failure/budget/evidence schema；
8. receipt writer role 真分离或显式合并。

### R6：G7 host/capability

1. 先补 G7 SQL/migration 写路径授权；
2. capability handle、callback registration、reentry context/fence；
3. host_call/parent/reentry/capability digest 与同 snapshot 因果链；
4. 回调错误防火墙与 reentry nesting 反例。

每阶段顺序必须是：**owner/合同冻结 → schema/实现 candidate → 静态验证 → controlled scratch/live gate → 独立 review → owner signoff**。

---

## 6. Owner 决策清单

| ID | 决策问题 | 本文建议 |
|---|---|---|
| OG-G1-HISTORY | 已签 G1 证据是否可改写 | **不可改写**；G1-R 新 candidate 重新签认 |
| OG-G1R-SCOPE | G1-R 是否覆盖 migrations、registrars、tests、runner、receipt/profile、必要 ports | 批准一次性受控范围；禁止夹带 G2+ 业务实现 |
| OG-ORDER-G2 | sparse ledger 与版本顺序 | 批准 6=wasm、7=Cordis G2；禁止复用/重排已签版本语义 |
| OG-CANONICAL-CODEC | V25/V29 canonical bytes 分叉 | 保留 V29 已签 bytes；定义 domain codec profile 或 envelope v2，并补 golden vectors |
| OG-OBLIGATION-ENVELOPE | obligation invalid 与 seam v1 矛盾 | 独立 obligation envelope 或 owner errata/v2；不得映射为 stale/unknown |
| OG-SESSION-ENVELOPE | session/operator invalid | 新增 `v29-session-api/v1`；exec seam v1 不变 |
| OG-PERMIT-BOUNDARY（建议新增） | claim/commit_boundary 是否 wire 方法 | 明确 native-only custody 或不透明 handle；修 seam/payload/test 锁定 |
| OG-INVERSE-V1 | inverse descriptor/ownership/seq DESC/attempt 绑定 | 新增合同并关系化绑定 inverse attempt |
| OG-EVENT-IDENTITY | event taxonomy 与 deterministic dedupe | 新增合同；不得照搬 V24 exact tuple |
| OG-CURSOR-AUTHORITY | cursor 权威字段/projection cookie、epoch owner、incarnation persistence | 分裂权威；显式指定 `epoch_no` owner 与 incarnation 冷恢复语义 |
| OG-WASM-TRUST | install vs pre-execution admission boundary、approve/install 分离、approval/fingerprint/CAS/output profile | G5 前冻结；收窄 loader 直插或定义唯一 admission/prepare API |
| OG-WASM-MAPPING | effect/external/step attempt identity | 新增不可变 adapter mapping 与 receipt schema |
| OG-WASM-ROLE | receipt writer 是否真分离 | 二选一：真分离窄 API；或显式合并并改主设计/matrix/threat model |
| OG-WASM-WRITE-PATH（建议并入 TRUST） | G5/G7 SQL/migration artifact 写路径 | 逐路径批准；否则结构性修复无法落地 |

---

## 7. 验收命令与测试矩阵

**以下是未来 candidate 的验收矩阵；本文未执行这些命令。** 所有命令应从仓库根运行，退出码 0 才计通过；涉及数据库的命令只能在受控 scratch、无打开业务事务、无真实 provider 的前提下运行。静态检查不等于 live gate。

### 7.1 G1-R 回归底线

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -c "from v29.migrations import _check_static; _check_static()"
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -c "from v29.tests.test_contracts import _check_static_contracts; _check_static_contracts()"
uv run python v29/tests/test_contracts.py
uv run python v29/tests/test_g1_vector_runner.py
uv run python v29/tests/test_artifact_paths.py
uv run python v29/tests/test_evidence_store.py
uv run python v29/tests/test_seam.py
uv run python v29/tests/test_session.py
uv run python v29/tests/test_v25_port_conformance.py
```

G1-R 额外要求：

| 测试 | 必须证明 |
|---|---|
| registry equivalence | 新 registry 对 versions 1–5 产出与已签 artifact digest 完全一致 |
| sparse ledger matrix | version 7 可按批准 sparse 注册；未知更高版本仍 fail-closed；缺失 registrar 可诊断 |
| receipt compatibility | v2 receipt/coverage 旧 fixture 仍由原 validator 验证；v3 digest/domain 不混淆 |
| runner frozen profile | live registry 含版本 7 时，G1 runner 仍只执行/报告历史五步 closed set |
| stub policy separation | versions 1–4 stub body 不变；新 step 不被旧 stub policy 误约束 |

### 7.2 Gate 后续测试矩阵

| gate | 必要验收 |
|---|---|
| G2 | reconcile 并发 ensure/scanner 单 inflight；inverse supported/unsupported/blocked_unknown/debt golden；event dedupe 与合法 progress 多事件；ports 为纯 Protocol 且无第二写口；schema_v2 scratch migration/replay |
| G3 | V25↔V29 canonical golden；库内 canonical bytea 可重算 digest；obligation ACK-loss replay/conflict/zero-write；invalid envelope；permit 不跨 SQL；settle mismatch/invisible 拒绝；identity 列 UPDATE 拒绝；payload unknown/extra field 拒绝；parser depth/byte/key 负例 |
| G4 | session/operator invalid/replay/conflict golden；cursor stale/redirected/expired；authority-first 同 snapshot；pending→terminal append-only receipt 链；runtime 无直连 DB/provider |
| G5 | 缺 build/approval/attestation、错绑坐标、撤销 approval、loader 直插均拒绝；有效 exact chain 通过；effect/external/step attempt 唯一映射；output commitment 跨语言 golden；budget hard/coarse/observed receipt 口径；executor 不能写 receipt（或 owner 明示合并） |
| G7 | forged/expired/revoked capability 拒绝；callback 未注册关闭；reentry depth/fence；同 snapshot parent/child 因果链可遍历；跨 snapshot 必须新 attempt |

---

## 8. 非承诺与残余风险

### 8.1 非承诺

- 本文未实现代码、未改 SQL、未改测试、未改冻结件、未提交。
- 未连接数据库、未调用 provider、未运行 live gate。
- 不授权 production database correction。
- 不关闭 D2/D4–D10。
- 不把 V24 物理表/角色/SQL 直接搬入 V29。
- 不把 V25 FakeLedger/reference owner、V26 spike green、V27 进程内 translator/barrier 当生产证明。
- 不把静态源码核验当作任何 gate pass。

### 8.2 残余风险 / unknown

1. **live 行为未知**：并发、crash recovery、事务可见性、ACL 实际效果必须由未来 controlled scratch gate 证明。
2. **合同交互风险**：canonical codec、permit boundary、payload schema、envelope errata 相互耦合，不能分头静默修改。
3. **G0/G1 历史解释风险**：本文指出 output commitment profile 是主设计意义上的合同交付缺口，但不 retroactively invalidate 已签 G1；owner 需决定如何在 deviation ledger 或新 candidate 中记录。
4. **wasm 写路径风险**：若 owner 不批准 G5/G7 SQL/migration 路径，修复会退化为 Python 层检查，缺乏 DDL 约束力。
5. **epoch/incarnation 冷恢复未定**：V27 的 incarnation 是进程内事实，V29 是否需持久登记仍未裁决。
6. **证据覆盖限制**：V26 W2–W9 与 V27 runtime 未逐行全量重读；本次只核验与 29 条发现直接相关的文件和段落。未被引用的实现细节仍可能产生额外偏差。
7. **行号漂移**：本文行号是静态评审快照，实施时必须以符号、digest 与合同文本共同定位。

---

## 9. 最终建议

立即进入 R0 owner decision package，而不是直接写 G2 实现。最小可行顺序是：

1. 签认 G1-R scope 与 G1 history 不可改；
2. 批准 sparse version 6=wasm、7=Cordis G2；
3. 裁决 canonical codec、obligation/session envelope、permit boundary；
4. 裁决 inverse/event/cursor 合同所有权；
5. 裁决 wasm trust/mapping/role/write-path；
6. 之后再启动 G1-R candidate。

在上述裁决完成前，任何把 G2/G3/G4/G5/G7 前置修改混入 G1 已签历史的行为都应视为 process violation。

---

## 10. 2026-12-14 更新补遗：V27 N5 与 PostgreSQL Wasm FDW 经验

### 10.1 新增事实与证据边界

首次重审后，仓库新增/升级了以下与 V29 直接相关的资产：

| commit | 内容 | 对 V29 的意义 |
|---|---|---|
| `5d0ed7a` | V27 Supabase-inspired provider contract elevation 计划 | 明确 V27 只借鉴接口/版本/上下文/生命周期纪律，不引入 FDW/WIT/Wasm runtime |
| `d27bcce` | provider 错误映射修正 | 内部 rejection 只映射到既有公共 error closed set |
| `7e6aaaa` | V27 N5 实现与 clean-pass 收尾 | 新增 `ProviderContract`、`ProviderBudget`、`GatewayContext`、`CapabilityHandle`、`SecretHandle`、`ProviderGateway`、`CloseReceipt`、owner/IO/owner 生命周期与 recovery budget lineage |
| `a47b0bb` | Supabase Wasm FDW 教训 | 固定 Supabase `wasm_fdw` 与 `postgres-wasm-fdw` commit，明确可借鉴 WIT/version/checksum，拒绝同步 HTTP、自动 retry、vault/JWT 直通、全局实例、内存 cursor、string error |

V27 N5 的最终 clean-pass 见 `docs/reviews/v27-supabase-design-elevation-clean-pass-2026-12-14.md`：**PASS**，但范围严格限定为 same-process provider-contract 与 lifecycle elevation。它明确不包含：

- 真实 provider/network wiring；
- PostgreSQL/Wasm/FDW/WIT runtime；
- hard provider budget enforcement；
- secret broker；
- cross-process execution；
- V24/V29 SQL/schema/migration 修改。

因此，本补遗把 V27 N5 作为**可改造的设计与测试参考**，不作为可直接 vendor 到 V29 的生产实现，也不把 Supabase public alpha 当安全证明。

### 10.2 V27 N5 对原结论的修正与强化

| 原项目 | 更新结论 | 最终动作 |
|---|---|---|
| G3-05 permit native/wire | **强化**。V27 `GatewayContext`、`CapabilityHandle`、`SecretHandle` 均显式 `same_process_only=True`、`serializable=False`，并用 provenance 拒绝序列化重建；这为 V29 permit/context 的 native custody 提供直接设计参考。 | V29 G3 保留 permit native-only；wire 只允许 opaque handle/引用。不得把 V27 Python 对象当跨 SQL token。 |
| G3-10 payload schema | **强化并确认 P0**。V27 `ProviderContract` 冻结 schema/context/budget/lifecycle/secret policy，并在 negotiation/admission 统一校验；比 V29 seam 仅声明 payload key 常量更完整。 | V29 seam 新增版本化 contract/profile 与逐方法 schema，解析层统一拒绝未知字段、版本不兼容、capability/lifecycle 不一致。 |
| G4-02 cursor authority | **范围精化**。V27 N5 未改公共 cursor；`GatewayContext` 使用 `incarnation_id/registration_seq/attempt_sequence` 作为瞬态 admission 证据，不支持把 projection-local 代次变成持久权威。 | V29 cursor 继续采用 Cordis 权威字段 + projection/runtime-local reset cookie；`epoch_no` 必须显式定义 owner。 |
| G4-04 runtime/test | **增加可复用架构**。V27 `RuntimeWorker` 已实现 owner-thread prepare/finish、IO-thread send、closed-owner fail-closed、cleanup/close/eviction、recovery budget 不扩大。 | V29 G4 可参考其端口与线程边界，但必须改为调用 V29 Cordis Command/Query/Driver/SessionCommand，持久权威仍归 Cordis；`test_session.py` 的 inert pin 必须同步退役。 |
| G5-02 attempt mapping | **仍成立**。V27 `DispatchIdentity` 已有 `attempt_id/effect_id/run_id/driver_epoch/task_id`，但没有 V25 `external_execution_id` 与 wasm `step_execution_id/step_attempt`。 | V29 仍需新增 effect↔external↔step 的不可变映射；可借用 V27 identity/context 的字段纪律。 |
| G5-07 receipt writer role | **未被 V27 解决**。V27 provider owner cleanup/close 是 runtime 生命周期，不是数据库 receipt writer 分离。 | V29 仍须 owner 裁决真分离或显式合并；不能借 V27 N5 宣称角色边界已闭合。 |
| G7-01/G7-02 capability/reentry | **提供形状，不提供持久权威**。V27 handles 绑定 principal/session/run/binding/effect/attempt/incarnation/audience/expiry/budget，且不可序列化；但仍是进程内对象能力，不是 SQL capability grant/invocation。 | V29 G7 复用其 binding/audience/expiry/provenance 语义，新增持久 capability grant、invocation、callback/reentry 与同 snapshot 因果表。 |
| G3-01 canonical codec | **未解决**。V27 仍使用自身 `canonical_digest`，没有消除 V25 短转义与 V29 `\u00xx` 的分叉。 | 继续按原建议：保留 V29 已签 bytes，定义 domain codec/profile 或新 envelope version，并补跨实现 golden。 |

### 10.3 应吸收到 V29 文件级修改意见中的新增条目

| V29 文件/合同 | 动作 | 来源参考 | 优先级/gate | 验收 |
|---|---|---|---|---|
| `v29/exec/seam.py` 或新 contract 模块 | **新增版本化 contract/profile** | V27 `providers/base.py:ProviderContract`、`providers/gateway.py:negotiate_provider_contract` | P0/G3 | 版本/schema/lifecycle/capability/secret policy 不一致时零写拒绝 |
| `v29/exec/seam.py` admission/context | **新增 typed invocation context** | V27 `GatewayContext`、`DispatchAdmission` | P0/G3 | identity/incarnation/attempt/fence/catalog/budget digest 任一不匹配即零写 |
| `v29/cordis/ports.py` | **扩展 Protocol 形状** | V27 `ProviderGateway`、`PreparedGatewayDispatch` | P0/G2 | 纯类型、无连接、无第二写口；owner/IO/owner 边界清晰 |
| `v29/runtime/**`（G4） | **改造 worker/cleanup/close/recovery** | V27 `RuntimeWorker`、`CloseReceipt`、`validate_recovery_admission` | P1/G4 | close 不清债；late finish fail-closed；recovery budget 不得扩大；无直连 DB |
| G7 capability 合同 | **复用 handle 绑定语义，新增持久表** | V27 `CapabilityHandle`/`SecretHandle` | P1/G7 | forged/expired/wrong-audience/wrong-attempt/wrong-incarnation 全拒；序列化重建拒绝 |
| G5/G7 WIT/ABI 合同 | **借鉴显式 world/version/checksum** | Supabase `world.wit`、`host_version_requirement`、checksum 校验 | P0/G5，P1/G7 | 不兼容 world 拒绝；checksum 不符零实例化；禁止宽 host imports |
| G5/G7 执行边界 | **保留 V25 post-commit 模型** | Supabase 同步 FDW/HTTP 反例 | P0/G5/G7 | backend 内无同步 HTTP；unknown 零自动重试；无 vault/JWT 明文直通 |

### 10.4 Supabase Wasm FDW 的具体采用/拒绝裁决

**采用或改造：**

1. Component Model/WIT 作为 G5/G7 ABI 方向，但使用 V29 自己的 `fiber-core`/`fiber-host` world。
2. 显式 host/guest 版本协商与 checksum 强制。
3. 分阶段 lifecycle 纪律，映射到 V29 step/attempt/cleanup/close。
4. typed invocation context 与 narrow capability 接口形状。

**拒绝：**

1. Postgres backend 内同步 `block_on` HTTP。
2. transient automatic retry。
3. 任意 URL/header/body、vault secret 直通、guest 传 private key。
4. `static mut + Box::leak` 全局实例、内存行集/cursor。
5. string error、`numeric(f64)`、JSON string 代替 canonical bytes。
6. 把 Supabase cache/file:// 分发直接当 V29 trust chain。
7. 把 public alpha 博客的安全表述当证明。

### 10.5 对 Owner 决策包的新增要求

在 §6 原有决策之外，新增：

| ID | 决策问题 | 建议 |
|---|---|---|
| `OG-V27-N5-REUSE` | 是否批准 V27 N5 作为 V29 G3/G4/G7 的设计与测试参考 | 批准“参考/改造”，不批准直接 vendor；持久权威仍归 V29 Cordis/Exec |
| `OG-WASM-ABI` | G5/G7 是否正式采用 Component Model/WIT 与 V29 自有 world | 批准方向；G5 zero-import，G7 再开 narrow capability imports |
| `OG-HOST-IO` | G7 HTTP/vault/JWT 是否一律走 V25 post-commit capability | 批准；禁止 backend 内同步外呼与自动 retry |

### 10.6 更新后的最终建议顺序

1. 保留 G1 已签历史，批准 G1-R scope 与 sparse version 6=wasm、7=Cordis G2。
2. 批准 V27 N5 作为 G3/G4/G7 参考，并明确非 production wiring。
3. G3 先冻结 V29 自己的 provider/adapter contract、typed context、permit native/wire、canonical codec 与 obligation/session envelope。
4. G4 复用 V27 owner/IO/owner、cleanup/close/eviction、recovery budget lineage 模式，但改为 V29 Cordis 端口与持久权威。
5. G5 冻结 V29 WIT world、output commitment、trust chain、attempt mapping、budget/evidence 与 receipt-writer role。
6. G7 复用 V27 handle binding 语义，但新增持久 capability grant/invocation/callback/reentry 与同 snapshot 因果链。

**本质变化：V27 N5 没有推翻原重审结论，而是把“V29 应自行设计”的若干建议升级为“已有可核验参考、可改造复用”的具体路径；同时明确这些参考不能替代 V29 的持久权威、live gate 或 owner 签认。**
