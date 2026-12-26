---
id: v29-deferred-and-rejected
type: deferred-note
status: DRAFT / technical proposal only / no separate owner authorization required
target_design:
  - "docs/designs/v29-multilang-cordis-agent-2026-12-09.md §1.2, §7.2, §9.1, §10.2, §11.1, §13-§15"
  - "docs/designs/v29-threat-model.md §1-§6"
oracle_ids: [NW-03, NW-12, W11, W12]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-nonwasm-adjudication-2026-12-14.md
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-nonwasm-deep-research-2026-12-14.md
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - "nonwasm deep-research §1.1/§1.2: pg_agent_gate audit records are caller-transactional and rollback/disconnect can remove them"
    - "wasm deep-research §6: cursor/resource streaming, composition/flattening, ACT streaming, and full OCI/sigstore supply chain are defer items"
depends_on: []
blocks: []
owner_decisions: [OD-1]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 deferred / rejected note（草案）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件只记录 defer/reject 边界与 no-go coverage，不授权代码修改，不创建 addendum 正文。  
上游：Oracle rollup 的 defer/reject 裁决；主设计 §1.2、§7.2、§9.1、§10.2、§11.1、§13-§15。

## 1. Deferred items

### NW-03 `db.write.*` — DEFER

v29 v1 **不提供数据库写 capability**。预注册只读 query 是唯一 DB 访问面；arbitrary SQL/DDL、写 CTE 执行能力、agent-managed write role 和 caller-transaction audit 均不得进入 v1 core。

未来若要重开 `db.write` addendum，至少需要先证明：

1. owner 明确提出数据库写 Agent 的产品目标；
2. audit/receipt 在 rollback、savepoint、disconnect 之后仍能在 PostgreSQL 内权威重建，不依赖 caller transaction 或 server log 补偿；
3. dry_run before/after evidence 与 retention/redaction/公开报告规则兼容；
4. write amplification、trigger/cascade/rule、approval、budget 与 single-kept-commit 语义有独立 vectors。

在这些证明完成前，`db.write` 不是 v1 范围，也不是实现 ticket。

### W11/W12 cursor / composition / ACT streaming — DEFER to v1.5/v2

- W11 query result cursor/resource streaming：defer。v1 bounded bytes/rows/time cap 已足够闭环；streaming 会引入 resource lifetime、redaction、backpressure 与 crash-window 新问题。
- W12 component composition / wasmcp-style flattening：defer。composition 产物是新的 artifact，不能自动继承源组件 approval；未来若支持，必须只批准 final bytes，或另行设计 provenance 与 re-approval。
- ACT full session/tool streaming model：defer。v1 最多借鉴 cancellation/bounded-buffer 思路，不把完整 streaming 语义纳入核心。

### OCI/sigstore full supply chain — DEFER

完整 OCI registry/cosign/in-toto 端到端供应链 defer 到 v1 之后。静态 admission 与 cryptographic re-verify 合同归 `v29-wasm-admission-v1` sibling package；本文不重复定义该合同。此 defer 只表示 v1 不承诺完整 registry/provenance supply chain，**不得**被解读为放宽 admission 的 cryptographic verification 要求。

## 2. Rejected items

### NW-12 ACP — REJECT as dependency or adapter

ACP 不进入 v29 dependency、adapter、G4 合同或 authority boundary。它最多作为非规范旁证：cancel notification/request 本身不是权威 terminal，权威结果由后续 response/update 或 v29 自身 terminal publication 表达。不得用 ACP 语义决定 v29 run/session 是否合法。

### Cross-reference: AG-UI core modification — REJECT

NW-11 的 primary skeleton 是 `docs/plans/v29-agui-adapter-skeleton-2026-12-15.md`。本节仅重复 rollup no-go：不得为 AG-UI interrupt/resume 改写 v29 waiting interaction、run boundary、driving generation、successor、respond 或 cancel。未来 AG-UI 只能是 L4 adapter；方案 B（改核心状态机）已拒绝。

### pg_agent_gate production critical path — REJECT for v1

pg_agent_gate extension 不进入 v1 生产关键路径；不得默认假设 shared_preload/hook 与 pgagent_wasm 可共存。共存顺序、hook interaction、PostgreSQL 18.4 verification 与性能问题若未来需要，只能另立 spike。v1 只吸收其 hostile-SQL vector 思想到预注册 query admission/session hygiene，不引入 extension 本体。

## 3. No-go coverage table

下表是按协调计划做的 package-level coverage mapping。`planned-in-sibling` 表示该覆盖责任已分配给并发 sibling package；最终合并/评审时必须对照 sibling 成稿确认，不由本文代替 sibling 定义合同。

| Rollup no-go | Coverage | Status |
|---|---|---|
| 池化/复用可变 Store、Instance、ResourceTable | `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md`（P1）：W2 fresh runtime layer exclusion/vector responsibility per rollup | planned-in-sibling |
| raw SQL、prefix-only SPI、pool、独立 transaction/connection、guest 持 DB 能力 | P1 W6 query import boundary responsibility；`v29-core-tightening-v1-g4` INV-NW-02 限定 admission/session-hygiene vectors | covered-in-P2 + planned-in-sibling |
| arbitrary SQL/DDL 或 v1 数据库写 capability | 本文 NW-03 DEFER；`v29-core-tightening-v1-g4` exclusions + OD-1 | covered-as-defer |
| caller-transaction audit + server log 作为权威证据 | 本文 NW-03 reopen precondition；未满足前不得写 addendum 正文 | covered-as-defer |
| GUC 或 agent-mutable runtime policy 作为权威；runtime grant append | `docs/plans/v29-capability-policy-v1-draft-2026-12-15.md`（P5）：W5 positive-only/versioned policy responsibility per rollup | planned-in-sibling |
| OCI 自报 imports/exports/target、mtime+size 或 digest stub 替代 cryptographic re-verify | `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md`（P4）：static admission/digest responsibility per rollup；本文仅 defer 完整供应链，不 defer re-verify | planned-in-sibling |
| MCP/agent-facing API 暴露 install/load/approve/grant/attach-policy | `docs/plans/v29-mcp-adapter-v1-skeleton-2026-12-15.md`（S1）：transport-only/no-go boundary responsibility per rollup | planned-in-sibling |
| guest-imported consent API 或 component-defined semantic registry 替代 host enforcement | `docs/plans/v29-capability-policy-v1-draft-2026-12-15.md`（P5）：W9 semantic capability boundary responsibility per rollup | planned-in-sibling |
| 未 host canonicalize 的 guest bytes 直接进入 receipt/evidence digest | `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md`（P1）：W10 host-canonicalized CBOR responsibility per rollup | planned-in-sibling |
| resource index 进入 evidence/digest | P1 resource/digest exclusion responsibility；`v29-core-tightening-v1-g4` INV-NW-01 禁止 runtime handle/index 进入 query context digest | covered-in-P2 + planned-in-sibling |
| `provider_prompt_written` 映射 accepted；自动释放 spent key；cancel 同步等待 terminalPublished | `docs/plans/v29-core-tightening-v1-g4-draft-2026-12-15.md` INV-NW-05/INV-NW-06 + G4-CXL/G4-STEER vectors | covered-in-P2 |
| projection/runtime 表决定命令合法性 | `v29-core-tightening-v1-g4` INV-NW-08/INV-NW-10 + authority matrix delta；既有 `v29_obs` 注释也声明 projection 非权威 | covered-in-P2 |
| 为 AG-UI interrupt/resume 改写 v29 waiting/run-boundary；把 `ag-ui:tool-execution=server` 当 credential | `docs/plans/v29-agui-adapter-skeleton-2026-12-15.md` hard boundary/no-go；本文再次 reject core modification | covered-in-S2 |
| pg_agent_gate extension 进入生产关键路径，或默认假设 shared_preload/hook 与 pgagent_wasm 可共存 | 本文 pg_agent_gate production critical path REJECT；`v29-core-tightening-v1-g4` INV-NW-02 只吸收 vectors，不引入 extension；共存问题留独立 spike | covered-as-reject |

## 4. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | Initial defer/reject note and no-go coverage table created. |
| 2026-12-15 | Repair frontmatter status/provenance and add this change log; no defer/reject scope change. P4 sibling owns the existing deferred `0006_wasm` candidate amendment context for admission/OCI rows. |
