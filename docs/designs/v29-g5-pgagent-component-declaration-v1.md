# V29 G5 `pgagent:component` Declaration v1 — Candidate Contract

**Status（双态）：**
- root G0 body：`candidate / not signed（未冻结）`；root G0 freeze 不因本文档变更。
- declaration carrier：`declaration-carrier-frozen-v1（scope-limited，2026-12-26）`
  —— 本合同及其 profile / limits / expected WIT contract 四文件按 scope-limited
  形态冻结，见 `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md`。

**Date:** 2026-12-25（carrier scope-limited freeze：2026-12-26）
**Candidate schema:** `v29-wasm-admission-declaration-v1`
**Candidate profile:** `v29-wasm-admission-profile-v1`
**Locked experimental parser coordinate:**
`wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`

**Formal carrier artifacts:**
- profile: `docs/designs/v29-g0/pgagent-component/profile-v29-wasm-admission-profile-v1.md`
- limits: `docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md`
- expected WIT contract: `docs/designs/v29-g0/pgagent-component/expected-wit-contract-v1.md`
- scoped freeze index: `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md`

本合同统一 DIG-SECTION 与 DIG-SURFACE 的 embedded declaration 载体、编码、
identity、名称声明、limits、错误和 digest framing。它只描述本轮离线 spike
实测的候选，不授权 G5/G6/G7 生产实现，不修改 migration version 6，也不声称
跨 parser 版本稳定。

## 1. 载体与适用范围

1. declaration 必须位于**唯一一个顶层** custom section，section name 精确为
   `pgagent:component`。
2. 缺失或有多个该 section 必须拒绝。nested core module / nested component 内
   的同名 section 不算顶层 declaration。
3. 旧 `component-type` custom section 不是本候选的别名；只有旧载体的 artifact
   在 `admit-core` 下以 `missing_component_declaration` 拒绝。
4. payload 是本文件定义的严格 canonical UTF-8 JSON。没有 BOM、压缩、CBOR、
   WIT-metadata 或 manifest 分支。
5. declaration 携带 identity、顶层 import/export **名称**和 capabilities 名称；
   它不是完整 WIT graph。函数签名、类型、resource、ownership、alias 等完整语义
   由 actual resolved surface 与独立 expected WIT contract 的全量比较保证。

## 2. 闭合 schema

根 object 恰好包含以下七个字段，全部必填，不接受未知字段或重复 key：

```json
{
  "capabilities": [],
  "component": {
    "package": "pgagent:fiber-core",
    "version": "1.0.0",
    "world": "fiber"
  },
  "exports": ["step"],
  "imports": [],
  "profile": "v29-wasm-admission-profile-v1",
  "schema": "v29-wasm-admission-declaration-v1",
  "schema_version": 1
}
```

| 字段 | 规则 |
|---|---|
| `schema` | string，精确等于 `v29-wasm-admission-declaration-v1` |
| `schema_version` | JSON integer `1`；不接受 `1.0`、string 或其他版本 |
| `profile` | string，必须等于调用方支持的完整 candidate profile |
| `component` | 闭合 object，恰好含 `package`、`version`、`world` |
| `component.package` | `namespace:name`；两段均匹配 `[a-z][a-z0-9]*(?:-[a-z0-9]+)*` |
| `component.version` | 严格 `x.y.z`；每段为 `0` 或无leading zero 的十进制 `u32`；本版不接受 pre-release/build/no-version |
| `component.world` | WIT world identifier，匹配上述 identifier 规则 |
| `imports` | 顶层 actual resolved import 完整名称的 string array |
| `exports` | 顶层 actual resolved export 完整名称的 string array |
| `capabilities` | 声明的 capability 名称 string array；G5 Core 必须为空 |

三个 array 均要求：entry 非空、无 control character、每个 entry 不超过 256
UTF-8 bytes、无重复、按 raw UTF-8 bytes 严格递增。Array 顺序不是可自由变化
的语义等价输入；乱序以 `noncanonical_array_order` 拒绝。

派生 ABI 坐标定义为：

```text
abi_coordinate = component.package + "@" + component.version + "#" + component.world
```

它是诊断/绑定表示，不是另一个可篡改的冗余 JSON 字段。`root:component`、
`root`、文件名、manifest、OCI annotation、publisher string 都不是 identity 输入。

## 3. Canonical JSON：只接受唯一表示，不做隐式改写

### 3.1 规范规则

- 全 payload 必须是合法 UTF-8 JSON，root 为 object；不允许 BOM、前导/尾随
  whitespace 或 trailing data。
- object key 按 decoded key 的 raw UTF-8 bytes 字典序排列；本 schema 的固定
  顺序即示例所示。重复 key 拒绝。
- 不插入任何空格、tab 或换行；使用 `,`、`:` 的最短表示。
- array 保留声明顺序，且顺序必须满足第 2 节的 UTF-8 排序要求。
- string 使用双引号；仅 escape `"`、`\` 和 control character。`"`、`\` 分别
  为 `\"`、`\\`；U+0008/0009/000A/000C/000D 使用 `\b`/`\t`/`\n`/`\f`/`\r`；
  其他 U+0000..001F 使用小写 hex 的 `\u00xx`。`/` 不 escape；非 ASCII
  Unicode scalar 直接以 UTF-8 输出。不得使用可有可无的 `\uXXXX`、surrogate
  pair 或 `\/` 替代形式。不做 NFC/NFD、case folding 或 trim。
- 本 schema 唯一 number 是 integer `1`，编码必须为 `1`。

### 3.2 Raw commitment 与 canonical re-encoding 的裁决

采用 **canonical-by-admission + raw-byte commitment**：

1. parser 先按闭合 schema 解码；
2. 按上述规则重新编码；
3. re-encoded bytes 与原 payload 不完全相等时，以
   `noncanonical_encoding` 拒绝；
4. 不会把非 canonical 输入改写后放行。

因此 `[]` 是唯一合法空 array；`[ ]` 必须拒绝，不产生 section/surface digest。
`"step"` 与 `"st\u0065p"` 虽语义相等，后者也必须拒绝。key order、array order、
escape 和 whitespace 均没有未定义分支。

`artifact_digest` 和 `section_digests` 始终从 artifact 中的**实际原始 bytes**
计算，不从 re-encoded declaration 计算。canonical JSON 是 admission 表示约束，
不是把 raw digest 替换为 semantic JSON digest。

## 4. Limits 与版本规则

共同 candidate limits 的**唯一规范表**已移出至
`docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md`；
数值与错误名与该处完全一致，本合同不再重复该表。limits 以该规范文件为准。

DIG-SECTION 的实验 scanner 另有 top-level section 64、custom section 32、
nesting depth 8；DIG-SURFACE 另有 semantic node/type/depth/field/interface
caps。这些是各自 profile 的防御性 candidate limits，不是本 declaration schema
的隐式扩展，也都尚未 G0 freeze。

`schema`、`schema_version`、`profile`、surface model version 和 parser coordinate
均精确匹配。未知字段不是 forward-compatible 扩展点。parser coordinate 不匹配
必须为 `unsupported_parser_coordinate` 并 fail closed；旧 admission fact 不得
在新坐标下直接复用。

## 5. Declaration、actual surface 与 expected WIT 的绑定

有 embedded declaration 时，必须同时通过以下检查才可进入绑定评估：

1. declaration package/version/world 与 independent expected WIT contract 的
   package/version/world 完全相等；冲突为 `binding_conflict`。
2. declaration imports/exports 与 actual resolved surface 的完整顶层名称集合
   完全相等；两侧均按 raw UTF-8 排序后逐项比较，错误分别为
   `imports_mismatch` / `exports_mismatch`。
3. actual resolved surface 的完整 canonical payload 必须与 expected WIT 的
   resolved surface 相等；包括函数签名、类型、resource identity、own/borrow、
   alias、interface 等，不能仅比较名称。失败为 `expected_contract_mismatch`。
4. `admit-core` 还要求空 imports、空 capabilities、冻结的 core ABI/world，以及
   binding source 同时为 embedded + expected。Expected-contract-only 可以生成
   诊断 surface digest，但 `binding_sufficient_for_admission=false`。

Declaration 本身不证明作者或 provenance。生产 approval 必须把
`artifact_digest`、完整 profile revision/parser coordinate、declaration identity、
expected WIT contract 的独立内容承诺及 `surface_digest` 绑定在同一批准事实中；
manifest 或 surface digest 均不能替代该信任链。本 spike 没有实现生产 approval。

## 6. 三种 digest 的独立职责与统一 framing

### 6.1 Artifact raw digest

```text
artifact_digest = lowercase_hex(SHA-256(exact raw component bytes))
```

覆盖所有 bytes，包括 declaration、body、metadata、section framing。它不承担
ABI provenance，也不与 semantic surface 等价。

### 6.2 Section raw digests

`section_digests` 恰好四键：

- `pgagent_component`：唯一顶层 declaration section 的完整 raw record；
- `imports`：全部顶层 import section raw records，保持物理顺序；
- `exports`：全部顶层 export section raw records，保持物理顺序；
- `capabilities`：declaration 中 `capabilities` value 的精确 raw span。

物理 record 为 `section_id || original_length_LEB128 || payload`。保留非最短
但合法的 LEB128；零 records 仍有确定 commitment。没有 capabilities section ID。

统一后的 framing 为：

```text
key_payload =
    u64_be(len(key_utf8)) || key_utf8
 || u32_be(record_count)
 || (u64_be(len(record_i)) || record_i) ...

section_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/section") || 0x00 || key_payload
))
```

这取代早期 SECTION 的 `domain + length-prefix`（无 NUL）framing，并与
SURFACE 的 domain 分隔方式一致。`canonical_candidate_section_digests` 仅是
SECTION 的诊断字段，不是本候选的正式 identity 字段。

### 6.3 Surface semantic digest

```text
surface_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/surface") || 0x00 || canonical_surface_payload
))
```

canonical payload 仍以 `V29SURF` / model version 1 开头，使用 DIG-SURFACE 的
resolved semantic graph 编码。它不包含 declaration raw JSON、函数 body 或无关
metadata。SECTION 与 SURFACE domain 和 payload 均不同；统一 NUL framing 不
意味着两种 digest 可以互换。

Approval/load 候选必须同时绑定 artifact、section、surface 三类事实；任何一个
都不能单独替代其余两个。

## 7. 错误分类与拒绝结果

共同的 declaration/schema 错误包括：

- 载体：`missing_component_declaration`、`duplicate_component_declaration`；
- UTF-8/JSON：`bom_not_allowed`、`empty_declaration`、`invalid_utf8`、
  `leading_whitespace`、`trailing_data`、`unexpected_end`、`unexpected_token`、
  `unterminated_string`、`unterminated_escape`、`invalid_escape`、
  `invalid_unicode_escape`、`invalid_surrogate`、`invalid_unicode`、
  `invalid_string_control`、`invalid_number`、`expected_*`、`json_depth_limit`；
- schema：`invalid_type`、`unknown_field`、`missing_field`、`duplicate_key`、
  `duplicate_entry`、`schema_mismatch`、`schema_version_unsupported`、
  `unsupported_profile`、`invalid_component_identity`、`invalid_string`；
- canonical/limits：`noncanonical_encoding`、`noncanonical_array_order`、
  `declaration_size_limit`、`string_size_limit`、各 count limit；
- binding/surface：`component_identity_mismatch`、`binding_conflict`、
  `binding_unresolved`、`imports_mismatch`、`exports_mismatch`、
  `expected_contract_mismatch`、`capabilities_not_empty`、
  `core_host_import_forbidden`；
- 坐标：`unsupported_parser_coordinate`、`unsupported_surface_model_version`。

共享 parser 的顺序为：declaration size → strict JSON → root fields → schema →
schema version → profile → component identity → imports → exports →
capabilities → canonical byte equality。Array 先检查 count，再检查 item type /
string、duplicate、排序。调用方不得依赖拒绝后的 `section_digests` 或
`surface_digest`；这些值必须为 null。`artifact_digest` 可作为拒绝证据存在，
但不表示 admission。

## 8. 实验验证与未关闭事项

最终证据（Source HEAD `7be919d9183cae066bb1eb67a0158b01eebf6c3a`）：

- DIG-SECTION：两轮 `carrier-final-{1,2}`，各 63/63；独立 oracle 63/63；
  130 个 case JSON 文件与 extractor binary 两轮一致。
- DIG-SURFACE：两轮 `carrier-final-{1,2}`，各 84/84；独立 oracle 38/38；
  78 个非 special case 的 clean reproduction 一致，84 个语义 summary 一致。
- `_integration`：两轮 `joint-carrier-final-{1,2}`，各 23/23；同一 actual bytes、
  同一 parser coordinate，23/23 语义投影一致。

已解决的 spike 分歧：唯一载体、闭合 schema、canonical JSON、raw commitment、
NUL framing、identity/expected-WIT 绑定和名称/完整 surface 一致性检查。

仍阻塞 production admission：

1. contract/profile/limits 已按 scope-limited 冻结；production admission 仍冻结未启用；
2. expected WIT contract 的内容承诺与 approval/trust chain 尚未生产实现；
3. parser 升级、旧 admission fact 失效/重算和跨平台策略未冻结；
4. capabilities 的正式词汇、授权语义和 G7 host world 未冻结；
5. SECTION 之外的 nested body/metadata 覆盖必须依赖 artifact digest，不能误读
   四键 map；surface Python oracle 对 top-level function alias 和 cross-interface
   outer alias 仍有已记录的覆盖限制；
6. 本候选没有打开 migration version 6，也没有实现 G5 executor、DDL 或生产
   approval/admission。

**结论：候选合同及对齐实验 GO；declaration carrier 已按 scope-limited 冻结
（`declaration-carrier-frozen-v1`，2026-12-26）；production admission 仍
INCONCLUSIVE / 不得启用。**

## 9. Scope-limited carrier 形式化（2026-12-26）

本节的冻结不是 root G0 freeze，也不启用 production admission。三份正式载体文件
把本合同已有语义形式化，不新增语义：

- `docs/designs/v29-g0/pgagent-component/profile-v29-wasm-admission-profile-v1.md`：
  profile identity 四元组、唯一 frozen parser coordinate（逐字节相等，
  `unsupported_parser_coordinate` fail closed）、四类 digest domain（section /
  surface / expected-wit / admission-context）的统一
  `ASCII(domain) || 0x00 || length-prefixed payload` framing、
  `admission_context_digest` 公式、canonical admission 与拒绝语义、expected WIT
  commitment 绑定、以及旧 admission fact 的重算与失效规则 R1–R10；
- `docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md`：
  第 4 节 limits 表的唯一规范版本（数值与错误名不变）；
- `docs/designs/v29-g0/pgagent-component/expected-wit-contract-v1.md`：expected WIT
  输入形状、`package`/`version`/`world` identity 三元组、
  `expected_wit_source_digest` 与 `expected_surface_digest` 的计算与绑定、
  `expected_contract_mismatch` 决策与 `binding_sufficient_for_admission` 规则。

冻结只覆盖上述四个 carrier 文件的字节（见 scoped freeze index）；root G0 body 仍为
`candidate / not signed`，`docs/reviews/v29-g0-reference-freeze.md` 不被修改。
