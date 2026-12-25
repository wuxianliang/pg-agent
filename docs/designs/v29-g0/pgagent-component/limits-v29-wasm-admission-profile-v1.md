# V29 `pgagent:component` — WASM Admission Profile v1 Limits

**Profile id:** `v29-wasm-admission-profile-v1`
**Schema id:** `v29-wasm-admission-declaration-v1`
**Status:** `declaration-carrier-frozen-v1`（scope-limited，2026-12-26）；production admission 仍冻结未启用。
**Parent contract:** `docs/designs/v29-g5-pgagent-component-declaration-v1.md`
**Profile:** `docs/designs/v29-g0/pgagent-component/profile-v29-wasm-admission-profile-v1.md`
**Expected WIT contract:** `docs/designs/v29-g0/pgagent-component/expected-wit-contract-v1.md`
**Scoped freeze index:** `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md`

本文档是 declaration carrier 的**唯一规范 limits 表**。它把 parent contract 原先
的 §4 表格原样移出，数值、错误名与适用对象均未改变；它不新增、不放宽、不收紧
任何上限。任何其它文档（含 parent contract 的历史正文）中出现同类数值，均以本
文件为准。

## 1. 规范 limits 表

| 项 | 上限 | 超限错误 |
|---|---:|---|
| exact component bytes | 65,536 bytes | `binary_size_limit` / `input_too_large` |
| declaration payload | 4,096 bytes | `declaration_size_limit` |
| JSON nesting depth | 8 | `json_depth_limit` |
| declared imports | 64 | `import_count_limit` |
| declared exports | 64 | `export_count_limit` |
| declared capabilities | 64 | `capability_count_limit` |
| 每个 declaration string | 256 UTF-8 bytes | `string_size_limit` |

计量口径：

1. `exact component bytes` 指送入 admission 的完整 component artifact 原始字节数，
   不是解码后的字段字节数；
2. `declaration payload` 指 `pgagent:component` custom section payload 的原始字节
   数（canonical JSON 表示本身，不含 section framing）；
3. `JSON nesting depth` 仅计 object/array 嵌套；本 schema 的固定结构本身深度为 3，
   上限 8 用于在解码阶段拒绝异常构造；
4. `declared imports` / `declared exports` / `declared capabilities` 计各自 array 的
   entry 数量；先检查 count，再检查 item type/string、duplicate 与排序（顺序同
   parent contract §7）；
5. `每个 declaration string` 指 JSON string 解码后的 UTF-8 字节数，覆盖三个 array
   的每个 entry 以及 identity/`schema`/`profile` 等 string 字段。

## 2. 与其它 cap 的边界（非隐式扩展）

DIG-SECTION 的实验 scanner 另有：

- top-level section 64；
- custom section 32；
- nesting depth 8。

DIG-SURFACE 另有 semantic node / type / depth / field / interface caps。

这些是各自 profile 的**防御性 candidate limits**，**不是本 declaration schema 的
隐式扩展**，也不因本文件冻结而冻结或获得规范地位。它们属于各自 profile，仍按
各自冻结流程处理。本文件只冻结第 1 节七项。

## 3. 拒绝语义

任一 limit 超限均按对应错误名 fail closed：不产生 `section_digests` 或
`surface_digest`（两者 MUST 为 null），不进入 binding 评估，`artifact_digest`
可作为拒绝证据存在但 MUST NOT 被消耗为 admission 依据。

## 4. 非声明

本文件冻结不启用 production admission，不修改 migration version 6，不授权 G5/G6/G7
实现，不声称跨 parser 版本稳定，也不改变 root G0 freeze 的 candidate / not signed
状态。
