---
id: v29-mcp-adapter-v1
type: skeleton
status: DRAFT / technical proposal only / no separate owner authorization required
target_design: >-
  docs/designs/v29-multilang-cordis-agent-2026-12-09.md
  §3、§9.1–§9.2、§10.2、§11.2、§12；
  docs/designs/v29-authority-matrix.md §1/§5；
  docs/designs/v29-threat-model.md §3；只读引用，不修改
oracle_ids: [W8]
provenance:
  rollup: v29-oracle-adjudication-rollup-2026-12-14
  oracle_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-wasm-adjudication-2026-12-14.md
  pair_reports:
    - v29/.scratch/reference-projects-2026-12-14/reports/v29-wasm-deep-research-2026-12-14.md
  evidence_spotchecked:
    - repository-design-and-authority-sections-checked
    - external-MCP-transport-reference-code-unverified
depends_on: [v29-core-tightening-v1-wasm, v29-core-tightening-v1-g4]
blocks: []
owner_decisions: [OD-S1-1, OD-S1-2, OD-S1-3]
---

> **NO SEPARATE OWNER AUTHORIZATION (2026-12-16):** `OWNER DECISION PENDING` in this draft means only that a technical design choice was not yet selected; it is not a permission gate. Direct user instructions in the current conversation may choose, amend, or override any option here. Do not create or require activation records, immediate confirmations, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`.

# V29 MCP adapter v1（skeleton only）

日期：2026-12-15  
状态：**DRAFT / NOT EFFECTIVE / OWNER DECISION PENDING**。本文件只是 addendum 骨架，不授权实现，不是完整 MCP 合同。  
上游：主设计 §3、§9.1–§9.2、§10.2、§11.2、§12，authority matrix §1/§5，threat model §3。  
关联：`docs/plans/v29-capability-policy-v1-draft-2026-12-15.md`；本骨架不获得其中的 install/approval/policy 权限。

## 1. Scope / Non-scope

未来 addendum 的唯一范围是 **L4 transport-only MCP adapter**：把 MCP 的只读 tool discovery 和受管 invocation 翻译到既有 V29 runtime/Cordis Request 路径，不建立第二控制面、第二权威或第二 receipt 体系。

canonical CBOR artifact 的统一名称是 `v29-cbor-profile-v1`，其 G0 冻结位置与 change flow 由 P1 INV-W10/OD-5 决定；本骨架不另造 profile 名称，也不在 freeze 前从 JSON 推断 CBOR。Request 路径衔接 P2 的 Cordis Request 语义，本骨架不创建新 API。

本 skeleton 不定稿 JSON Schema、MCP method 表、streaming/resume、error mapping、部署认证、transport listener 或 JSON↔CBOR 完整映射；这些均需后续 addendum/spike 和 owner 决策。

## 2. Boundary draft（不是完整 normative delta）

后续完整 addendum 必须保留以下边界：

1. adapter 只能调用已有 runtime/Request API，不得直接访问 Cordis/pgagent_wasm 表、executor、provider 或 V25 ledger，不得新增 DB role；权限不得超过 `v29_runtime`，不得继承 `v29_loader_admin` 或 `v29_operator`。
2. tool list 只能是已安装且已批准 contribution 的只读投影；runtime discovery、publisher metadata 或 component 自报不能扩大该集合。
3. 一次受管 invocation 只能映射为一个既有 Cordis Request，使用 principal 级 `request_key` 并关联原 Request/receipt；adapter 不另造 effect、grant、approval 或 outcome 权威。
4. MCP JSON arguments 必须由 host 做大小/schema/unknown-field 校验，再由 host 转换为版本化 canonical CBOR；不得信任 component/guest 的 JSON 序列化，也不得让 transport metadata 变成 capability。
5. cancel 只能映射到既有 Request cancel 语义；streaming/resume 若未来开放，必须有 bounded buffer 和既有 run/receipt 关联，不能改变 waiting/run boundary。

除上述边界外，本 skeleton **不提出主设计替换文本**。

## 3. Schema / authority-matrix delta

无。不新增表、migration、DB role、GRANT、SECURITY DEFINER 函数或 approval/policy 字段。

未来 authority matrix 只需描述 adapter 作为既有 runtime/Request API 的 L4 caller；不得出现 `v29_mcp` role、`v29_mcp` schema 或 MCP 对 `v29_cordis`/`pgagent_wasm` 的直写行。

## 4. Conformance vectors（仅为未来候选主题）

本 skeleton 不定义 gate，也不声明任何测试已运行。未来完整 addendum 至少应覆盖：

| 候选主题 | 未来预期 |
|---|---|
| management surface | install/load/approve/grant/attach-policy 等方法在 adapter surface 中不存在，而非“存在但返回拒绝” |
| discovery authority | tool list 只含已安装且已批准 contribution，未批准/撤销项目不出现 |
| Request correlation | invocation 经既有 principal/request_key/Request/receipt，重放与 conflict 不新建第二权威 |
| canonical input | JSON 由 host 校验并转 canonical CBOR；非法/超限/未知字段 fail-closed |
| privilege boundary | adapter 无 loader/operator 权限、无 PG/provider secret、无直接 DB/executor 路径 |
| cancel/buffer/redaction | cancel 不创造新语义；buffer 有界；公开 error/log 不含 secret、prompt/content/reasoning |

## 5. Exclusions / no-go

- **不得暴露 `install`、`load`、`approve`、`grant`、`attach-policy`；这些方法必须根本不存在。** 同样不得暴露 unload、revoke/reset grant、modify/attach policy 或 callback 注册。
- 不得把 Wassette 式 agent-facing component load/grant/attach-policy 控制面带入 V29。
- 不得新增 DB role/schema、直接 SQL、raw query、`db.write`、provider credential 或 executor 特权。
- 不得由 component 自持 OAuth/JWT/policy authority，也不得引入 wasmcp session/control framework 作为第二控制面。
- 不得让 tool list/runtime discovery 绕开 Cordis install+approval，或让 MCP `_meta`/JSON token 成为 capability。
- 不得引入 unbounded streaming/resume、component composition/flattening 或自动重试 unknown。
- 不阻塞或修改 G5/G7 ABI，不在本 skeleton 中定稿 W1/W4/W5/W9。

## 6. Open decisions & unknowns

| ID | 问题 | 选项 | 默认建议 | 验证方式 | 阻塞？ |
|---|---|---|---|---|---|
| OD-S1-1 | 是否在 v1 暴露 MCP adapter | 核心 gate 后另议；v1 开放；defer | 保持 skeleton，核心 gate 后由 owner 决定 | owner 决策记录 | 是，阻塞完整 addendum/实现 |
| OD-S1-2 | JSON Schema ↔ v29 canonical CBOR 的 lossless/redaction/cap 映射如何验证 | 独立 mapping spike；并入后续 CBOR spike | 独立 spike，不扩大 W1 P3 | 类型/默认值/unknown-field/大小/浮点等 corpus | 阻塞 JSON 映射定稿 |
| OD-S1-3 | v1 transport、deployment authn/authz、streaming/resume 是否开放 | stdio/其他；最小只读；全部 defer | 不在 skeleton 预选；默认关闭未证明路径 | 后续 threat model 与 transport vectors | 阻塞相应 surface |

## 7. Definition of done

### 7.1 当前 skeleton DoD

- frontmatter、真实设计章节引用、transport-only 边界、无 schema/role delta 和 no-go 方法清单齐全。
- 明确 JSON 只能由 host 校验并转 canonical CBOR，MCP 不形成第二权威。
- 没有把 skeleton 写成完整 addendum，没有声明 gate、实现或 owner 批准完成。

### 7.2 后续完整 addendum 待办

- method/error/metadata/cancel/streaming/resume 合同、JSON↔CBOR spike、部署 threat model、完整 vectors 与 owner 决策均待另行起草；当前均为 **PENDING**。

## 8. Change log

| 日期 | 变更 |
|---|---|
| 2026-12-15 | 初建 W8 skeleton：仅 transport 边界、权威限制、候选测试主题和 no-go；未展开完整 adapter 合同。 |
| 2026-12-15 | 修订：统一 `v29-cbor-profile-v1` 名称并引用 P1 G0 freeze 决策，改用可解析文档依赖，补齐 OD-S1-3。 |
