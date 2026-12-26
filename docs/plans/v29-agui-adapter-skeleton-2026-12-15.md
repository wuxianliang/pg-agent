---
id: v29-agui-adapter
type: skeleton
status: DRAFT / technical proposal only / no separate owner authorization required
target_design:
  - "docs/designs/v29-multilang-cordis-agent-2026-12-09.md §9.1, §9.4, §10.2, §13.1, §15"
  - "docs/designs/v29-threat-model.md §3, §5"
oracle_ids: [NW-11]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-nonwasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-nonwasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - "nonwasm deep-research §3: AG-UI interrupt/resume conflicts with v29 waiting interaction unless confined to an L4 projection"
depends_on:
  - v29-core-tightening-v1-g4
blocks: []
owner_decisions: [AGUI-OD-1, AGUI-OD-2, OD-2c, OD-2d, OD-2e]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 AG-UI adapter skeleton（仅骨架）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件只是 addendum 骨架，不授权代码修改，不定义 normative delta，不替代 owner 裁决。  
上游：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §9、§10、§13、§15；Oracle NW-11。

## 1. Scope / Non-scope

### 1.1 Skeleton scope

本骨架仅登记未来 `AG-UI adapter` addendum 的边界、裁决前提与 no-go。它不设计 transport、消息映射、状态投影 schema、UI 事件映射或实现计划。

未来 addendum 若被 owner 允许展开，只能把 AG-UI 定义为 **L4 presentation/interoperability adapter**：消费 v29 authoritative snapshot/event/receipt 投影，生成 UI stream；不得成为第二个 session/run authority。

### 1.2 Non-scope

- 不修改 v29 六动词、SessionBinding、Request、terminal barrier、waiting interaction、run boundary、generation、cancel 或 respond 语义。
- 不把 AG-UI 或 ACP 变成依赖、权威控制面或审批来源。
- 不复用 AG-UI 标准 interrupt/resume 去改写核心状态机。
- 不在本骨架中冻结 API、schema、消息格式、transport 或 security contract。

## 2. Reserved decision direction（非 normative）

Oracle 裁决方向仅作为未来 addendum 的起草约束：

| 方案 | 骨架状态 | 理由 |
|---|---|---|
| 方案 A：v29 waiting interaction 保持不终态；AG-UI adapter 用 custom/activity/passthrough event 表达 waiting | **默认方向** | 核心语义不被 UI 协议绑架；不能复用标准 interrupt UI 是可接受代价 |
| 方案 B：为对齐 AG-UI interrupt/resume，把 waiting interaction 改成 run/epoch boundary | **REJECT** | 会重写 driving_generation、successor、respond、cancel、waiting 状态机，破坏 frozen 核心语义 |
| 方案 C：仅在外部副作用审批场景，把 UI-visible run 投影为 AG-UI interrupt + next UI run，内部映射回同一 v29 exact respond | **NEEDS-SPIKE** | 只有在证明映射、resume coverage、幂等和 redaction 后才可展开 |

## 3. Hard boundary / no-go

未来 addendum 必须逐条继承以下 no-go：

1. AG-UI adapter MUST 仅限 L4 projection，不得成为权威 session/run/interaction/receipt store。
2. 不得为 AG-UI interrupt/resume 改写 v29 waiting/run-boundary 核心语义；方案 B rejected。
3. `ag-ui:tool-execution=server` 只是 UI metadata，不是 credential、approval、capability 或 server authorization。
4. client/consumer 不得合成 server-owned tool result、approval result 或 interaction consumption。
5. adapter 不得绕过 exact respond、principal verification、generation/fence revalidation 或 Request replay/conflict 规则。
6. ACP 不是依赖，也不是 adapter authority；最多作为“cancel notification 不等于 terminal”的非规范旁证。
7. AG-UI full messages/state/resume 投影不得泄露 prompt/content/reasoning/key；redaction 与 byte budget 必须等 NW-09 owner 决策后定义。
8. streaming/resume/cancel 不得以 UI stream 状态覆盖 PostgreSQL/Cordis authoritative state。

## 4. Spike prerequisites for option C

方案 C 在展开前必须证明：

- UI-runId 到 v29 `run_id` / `interaction_id` 的映射无歧义，且崩溃恢复后仍可核对；
- resume 能覆盖全部 open interrupt，不会漏答或重复消费；
- idempotency key、redaction、authority boundary 不会让 adapter 成为第二权威；
- server-owned tool/approval outcome 必须有独立权威来源；exact respond/Request receipt 只能证明 response consumption 与 request fact，不得被当作 server-side tool execution outcome。

未证明前，骨架默认只允许方案 A。

## 5. Open decisions & unknowns

| ID | 问题 | 状态 | 阻塞? |
|---|---|---|---|
| AGUI-OD-1 | 是否需要 AG-UI adapter 进入 v1，还是 v1.5 后再评估 | owner 未裁 | 阻塞任何实施 |
| AGUI-OD-2 | 方案 C 是否允许 spike | owner 未裁 | 只阻塞方案 C，不阻塞方案 A 骨架 |
| OD-2c/OD-2d/OD-2e | 三档 capability、默认 redaction 与 byte budget 对 adapter 消息内容的约束 | 等待 `docs/plans/v29-principal-boundary-decision-skeleton-2026-12-15.md` 中对应 NW-09 owner decisions | 是，阻塞消息内容设计 |

## 6. Definition of done for this skeleton

本骨架完成的唯一标准是：明确 L4-only 边界、方案 A 默认、方案 C spike 前提、方案 B reject，以及上述 no-go。它不要求、也不授权进一步设计。

## 7. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | Initial skeleton created; no normative adapter contract drafted. |
| 2026-12-15 | Repair frontmatter status/provenance and replace dangling `OD-2` with `OD-2c`/`OD-2d`/`OD-2e`; no adapter scope or contract change. |

## 8. Owner 决策记录（待填写）

```text
decision: <pending>
approved_at: <pending>
approved_scope: <pending>
conditions: <pending>
```
