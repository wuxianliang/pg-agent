---
id: v29-principal-boundary-decision
type: skeleton
status: DRAFT / technical proposal only / no separate owner authorization required
target_design:
  - "docs/designs/v29-multilang-cordis-agent-2026-12-09.md §9.1, §9.5, §10.2, §11.2, §12"
  - "docs/designs/v29-authority-matrix.md §1, §3, §5"
  - "docs/designs/v29-threat-model.md §1-§3"
oracle_ids: [NW-09]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-nonwasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-nonwasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - "nonwasm adjudication §1/§2: NW-09 accepted only conditionally; owner must first decide operator/end-user principal boundary"
    - "nonwasm deep-research §2.1/§2.2: evidence comes from RepoPrompt architecture documentation, not a PG authority implementation"
    - "docs/designs/v29-authority-matrix.md §1/§5: v29_operator is an API-only operator role and does not imply loader/admin authority"
depends_on: []
blocks:
  - future-nw09-principal-capability-delta
owner_decisions: [OD-2a, OD-2b, OD-2c, OD-2d, OD-2e]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 principal boundary owner decision memo skeleton（仅骨架）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件只是 owner decision memo 骨架，不授权代码修改，不写 NW-09 normative delta，不修改 authority matrix。  
上游：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §9.1、§9.5、§10.2、§11.2；`docs/designs/v29-authority-matrix.md`；Oracle NW-09 conditional accept。

## 1. Purpose

NW-09 提议把 session 访问拆成 `observe` / `read_sensitive` / `control` 三档 capability，并默认 redaction。Oracle 接受方向，但附带硬前提：**owner 必须先裁定 operator 与 end-user principal 的边界**。在该裁决前，`v29-core-tightening-v1-g4` 不写 NW-09 normative delta。

本 memo 只列出 owner 需要回答的问题、候选边界和决策记录空格。

## 2. Facts and constraints already fixed by existing design

- principal 来自已验证身份，不能由 payload 自提权（主设计 §9.1）。
- `operator` 是独立受认证角色，不属于 agent，也不隐含 loader/admin 权限（主设计 §9.5）。
- 角色不能由插件自选；SQL 从登录身份重推 principal（主设计 §11.2）。
- `v29_operator` 只经 API 执行 L4 operator verbs，不得绕过 API 直写表（authority matrix §1、§5）。
- 公开日志不含 prompt/content/reasoning/key/Authorization/DSN（主设计 §12）。
- RepoPrompt redaction 证据只来自架构文档与 in-memory authority，不可作为 PG 权威实现先例。

## 3. Owner questions

### Q1. operator 与 end-user principal 的边界

Owner 需要裁定：

1. end-user principal 与 operator principal 是否属于互斥 namespace；
2. 一个 operator 是否能对 end-user session 执行 `poll/wait`，还是只能使用 operator verbs；
3. operator 是否能 read sensitive content；若能，是否需要额外 approval/audit；
4. end-user 是否可以拥有任何 operator verb；默认应为否；
5. principal 字符串是否需要 scheme/version，例如 `user:<id>`、`operator:<id>`、 future `service:<id>`。

### Q2. 三档 session capability 是否属于 v1

候选能力族仅作决策输入，**不是 normative delta**：

| candidate capability | 含义草案 | v1 候选处理 |
|---|---|---|
| `session.observe` | 读非 sensitive snapshot/metadata/event digest | 可能默认授予已认证 session participant |
| `session.read_sensitive` | 读 prompt body、含敏感输入的 payload 或完整 content | 需要 owner 明确；可能需要逐 fence 重验与 byte budget |
| `session.control` | start/cancel/steer/respond 等写动词 | 需要 owner 明确与 end-user/operator boundary 的关系 |

Owner 需要裁定：三档是否全部进入 v1、部分进入 v1，或整体推迟到 v1.5。

### Q3. 默认 redaction 策略

Owner 需要裁定：

1. `poll/wait` 默认是否只返回 redacted snapshot/metadata；
2. prompt body、tool input/output、user response、secret-bearing fields 的默认归类；
3. 单 prompt byte budget、aggregate byte budget 是否需要进入 v1 合同；
4. redaction 是 envelope 层规则、projection 层规则，还是 authoritative read policy；
5. revocation/expiry 后旧 cursor/fence 是否必须立即失去 sensitive-read 能力。

### Q4. 与 authority matrix 的关系

Owner 需要裁定未来 delta 是应该：

- 只扩展 principal/capability 解释，不新增 DB role；或
- 新增/细化 DB role 与 SECURITY DEFINER API 的 execute 权限；或
- 仅定义 application-level capability，由 runtime 在调用 PG API 前 enforcement。

本骨架不推荐在未回答 Q1-Q3 前选择。

## 4. Decision options matrix（待 owner 填写）

| ID | 问题 | 选项 | 默认建议（非裁决） | owner decision |
|---|---|---|---|---|
| OD-2a | principal namespace | 互斥 / 可重叠但 capability 区分 / 暂缓 | 互斥，降低 confusion | `<pending>` |
| OD-2b | operator 对 end-user session 的读权限 | 无 / observe only / observe+read_sensitive with audit | observe only；sensitive 需显式批准 | `<pending>` |
| OD-2c | 三档 capability 是否进 v1 | 全部 / observe+control only / 全部 defer | 待 owner 根据产品目标裁决；草案不预设 | `<pending>` |
| OD-2d | 默认 redaction | redacted by default / sensitive by default with audit / 暂缓 | redacted by default | `<pending>` |
| OD-2e | byte budget | v1 强制 / v1 只设硬上限 / defer | v1 至少设硬上限 | `<pending>` |

## 5. Required inputs before drafting NW-09 delta

在 owner 回答前，不得展开以下内容：

- authority matrix before/after rows；
- `observe/read_sensitive/control` 的 normative text；
- prompt/content redaction 的字段级合同；
- sensitive-read byte budget；
- revocation/fence revalidation vectors；
- AG-UI/MCP adapter 对 sensitive content 的投影规则。

## 6. Owner 决策记录（待填写）

```text
decision: <pending>
approved_at: <pending>
approved_scope: <pending>
conditions: <pending>
```

## 7. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | Initial owner-decision memo skeleton created; no NW-09 normative delta drafted. |
| 2026-12-15 | Repair frontmatter status/provenance and enumerate `OD-2a`…`OD-2e`; no NW-09 normative delta added. |
