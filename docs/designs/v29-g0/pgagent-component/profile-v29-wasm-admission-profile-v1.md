# V29 `pgagent:component` — WASM Admission Profile v1

| 项 | 值 |
|---|---|
| profile id | `v29-wasm-admission-profile-v1` |
| schema id | `v29-wasm-admission-declaration-v1` |
| `schema_version` | `1` |
| `surface_model_version` | `1` |
| 状态 | `declaration-carrier-frozen-v1`（scope-limited，2026-12-26）；production admission 仍冻结未启用 |
| parent contract | `docs/designs/v29-g5-pgagent-component-declaration-v1.md` |
| limits | `docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md` |
| expected WIT contract | `docs/designs/v29-g0/pgagent-component/expected-wit-contract-v1.md` |
| scoped freeze index | `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md` |

本文件把 parent contract 的 candidate 语义形式化为单一 frozen profile：identity
四元组、唯一 parser coordinate、四类 digest domain 的精确 framing、canonical
admission 规则、以及旧 admission fact 失效与重算规则 R1–R10。它不新增语义，不
启用 production admission，不修改 migration version 6，不声称跨 parser 版本稳定。

## 1. Profile identity 四元组

一个 admission 事实的 profile identity 由以下五项（四元组 + schema_version）精确
确定，MUST 全部逐字节相等匹配：

```text
profile_id             = "v29-wasm-admission-profile-v1"
schema_id              = "v29-wasm-admission-declaration-v1"
schema_version         = 1
parser_coordinate      = "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0"
surface_model_version  = 1
```

任何一项不匹配即 fail closed：未知 profile 为 `unsupported_profile`，未知 schema
为 `schema_mismatch`，未知 `schema_version` 为 `schema_version_unsupported`，未知
parser coordinate 为 `unsupported_parser_coordinate`，未知 surface model version 为
`unsupported_surface_model_version`。不存在 semver 兼容、range 接受、case folding
或 Unicode normalization 分支。未知 declaration 字段不是 forward-compatible 扩展点。

## 2. 唯一 frozen parser coordinate

本 profile 的 frozen parser coordinate 集合是**单元素集**（singleton）：

```text
{ "wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0" }
```

- 匹配规则：与上述 UTF-8 字节串**逐字节精确相等**；无 semver 区间、无前缀/后缀
  容忍、无大小写折叠、无空白或格式归一化；
- 除该坐标之外的任何坐标（含 same-major 的其它 patch、其它工具链组合、缺失坐标、
  空串、超集字符串）一律以 `unsupported_parser_coordinate` fail closed；不存在
  fallback 坐标或 best-effort 解析；
- 新增一个坐标 MUST 走 new profile version + 新路径 + 新 freeze segment；MUST NOT
  通过在现有文件内追加一行或刷新既有 digest 来完成。

## 3. Digest domain 与 framing

统一 framing：

```text
digest_input = ASCII(domain) || 0x00 || length-prefixed payload
digest       = lowercase_hex(SHA-256(digest_input))
```

`0x00` 是 domain 与 payload 之间唯一的分隔符。四个 domain 相互独立、**不可互换**：

| 名称 | domain 字符串 | payload |
|---|---|---|
| section | `v29-wasm-admission-profile-v1/section` | `key_payload`（parent contract §6.2） |
| surface | `v29-wasm-admission-profile-v1/surface` | `canonical_surface_payload` / `expected_resolved_surface_canonical_payload` |
| expected-wit | `v29-wasm-admission-profile-v1/expected-wit` | `raw_expected_wit_bytes` |
| admission-context | `v29-wasm-admission-profile-v1/admission-context` | 见 §3.5 |

统一 framing 不意味着两种 digest 可以互换：section 与 surface 的 domain **不同**，
payload 编码也完全不同。跨 domain 借用 digest（把 section digest 当 surface digest
使用，或反之）MUST 视为不匹配。

### 3.1 Section digest

```text
section_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/section") || 0x00 || key_payload
))
```

`key_payload` 定义与 parent contract §6.2 完全一致：

```text
key_payload =
    u64_be(len(key_utf8)) || key_utf8
 || u32_be(record_count)
 || (u64_be(len(record_i)) || record_i) ...

record = section_id || original_length_LEB128 || payload
```

`section_digests` 恰好四键：`pgagent_component`、`imports`、`exports`、
`capabilities`。非最短但合法的 LEB128 原样保留；零 records 仍有确定 commitment。
没有 capabilities section ID。

### 3.2 Surface digest

```text
surface_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/surface") || 0x00 || canonical_surface_payload
))
```

`canonical_surface_payload` 以 `V29SURF` / surface model version 1 开头，使用
DIG-SURFACE 的 resolved semantic graph 编码。它不包含 declaration raw JSON、函数
body 或无关 metadata。

### 3.3 Expected WIT source digest

```text
expected_wit_source_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/expected-wit") || 0x00 || raw_expected_wit_bytes
))
```

覆盖 expected WIT 文档的**原始字节**，不做 canonical 重编码、不做 trim/归一化。
expected WIT 输入形状与绑定规则见 `expected-wit-contract-v1.md`。

### 3.4 Expected surface digest

```text
expected_surface_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/surface")
    || 0x00 || expected_resolved_surface_canonical_payload
))
```

expected surface MUST 使用与 actual `surface_digest` **同一个 domain**
（`.../surface`）和**同一个 canonical payload 编码**（`V29SURF` / model version 1）。
比较时先比较 canonical payload bytes，再比较 digest：canonical payload bytes 不
相等即 `expected_contract_mismatch`，不得仅因 digest 相等而放行，也不得仅因
digest 不相等而跳过 payload 差异诊断。digest 相等且 payload bytes 相等才算匹配。

### 3.5 Admission context digest

```text
admission_context_key =
    ASCII("v29-wasm-admission-profile-v1/admission-context") || 0x00
 || u64_be(len(profile_id))            || profile_id
 || u64_be(len(schema_id))             || schema_id
 || u32_be(schema_version)
 || u64_be(len(parser_coordinate))     || parser_coordinate
 || u32_be(surface_model_version)

admission_context_digest = lowercase_hex(SHA-256(admission_context_key))
```

各分量编码：`profile_id`、`schema_id`、`parser_coordinate` 为 UTF-8 字节串，长度
前缀为 `u64_be`；`schema_version` 与 `surface_model_version` 为 `u32_be`。所有分量
按上列固定顺序拼接，无分隔符、无 padding。任何分量变化（包括 parser coordinate
变化）都会改变 `admission_context_digest`。

### 3.6 Artifact raw digest

```text
artifact_digest = lowercase_hex(SHA-256(exact raw component bytes))
```

覆盖全部原始 bytes：declaration、body、metadata、section framing。它不承担 ABI
provenance，不与 semantic surface 等价，也**不随 parser coordinate 变化**（见 R1）。

## 4. Canonical admission 与拒绝结果

采用 **canonical-by-admission + raw-byte commitment**（parent contract §3.2）：

1. parser 先按闭合 schema 解码；
2. 按 canonical JSON 规则重新编码；
3. re-encoded bytes 与原 payload 不完全相等时，以 `noncanonical_encoding` 拒绝；
4. 不改写非 canonical 输入后放行。

因此 `[]` 是唯一合法空 array，`[ ]` MUST 拒绝；非 canonical key 顺序、非 canonical
escape（含 `"st\u0065p"`、`\/`）、非 canonical array 顺序（乱序 →
`noncanonical_array_order`）全部拒绝。`artifact_digest`、`section_digests`、
`surface_digest` 只从 **raw bytes** 与实际 surface 计算，不从 re-encoded
declaration 计算。

错误检查顺序与 parent contract §7 一致：declaration size → strict JSON → root
fields → schema → schema version → profile → component identity → imports →
exports → capabilities → canonical byte equality；array 先 count，再 item
type/string、duplicate、排序。错误集合（载体、UTF-8/JSON、schema、canonical/limits、
binding/surface、坐标）以 parent contract §7 为准，本文件不新增、不删除。

拒绝语义：

- 任一拒绝时 `section_digests` MUST 为 null，`surface_digest` MUST 为 null；
- `artifact_digest` MAY 保留作为拒绝证据，但 MUST NOT 被消耗、不得写入 admission
  fact、不得用于 approval 绑定；
- `artifact_digest` 存在不表示 admission，不表示拒绝以外的任何状态。

## 5. Expected WIT commitment 与 admission 绑定

expected WIT 输入与摘要计算见 `expected-wit-contract-v1.md`。本 profile 的绑定要求：

1. `expected_wit_source_digest` 与 `expected_surface_digest` 必须与
   `admission_context_digest`、`artifact_digest`、`abi_coordinate`（`component.package
   + "@" + component.version + "#" + component.world`）绑定在同一 admission fact 中；
2. declaration package/version/world 与 expected WIT 的
   package/version/world 完全相等，否则 `binding_conflict`；
3. declaration imports/exports 与 actual resolved surface 顶层名称集合完全相等，
   错误分别为 `imports_mismatch` / `exports_mismatch`；
4. actual resolved surface canonical payload 与 expected resolved surface canonical
   payload 相等，否则 `expected_contract_mismatch`；
5. `admit-core` 要求空 imports、空 capabilities、冻结 core ABI/world，且 binding
   source 同时为 embedded + expected；expected-contract-only 可生成诊断 surface
   digest，但 `binding_sufficient_for_admission=false`。

`binding_sufficient_for_admission` 以 `expected-wit-contract-v1.md` 的规则为准。

## 6. 旧 admission fact 的失效与重算规则 R1–R10

- **R1** `artifact_digest` 不随 parser coordinate 变化：它只是 exact raw bytes 的
  SHA-256，coordinate 不进入其输入。
- **R2** `section_digests` 与 `surface_digest` 是 `(raw bytes, parser coordinate,
  profile_id, surface_model_version)` 的函数；任一输入变化都可能改变结果。
- **R3** 上述任何不匹配一律 fail closed（`unsupported_parser_coordinate` 等），无
  「沿用旧值」或「降级解析」分支。
- **R4** frozen parser coordinate 集合是 singleton（§2），不存在多坐标兼容集。
- **R5** 一个 admission fact 绑定：`(admission_context_digest, artifact_digest,
  expected_wit_source_digest, abi_coordinate, section_digests{4}, surface_digest)`。
  六项缺一不可；任一缺失或类型不符即 fact 无效。
- **R6** context 不一致（含 `admission_context_digest` 不同，即 profile identity /
  parser coordinate / schema_version / surface_model_version 任一不同）判定为
  `invalidated_by_parser_coordinate`；即使新旧 digest 恰好完全相同，旧 fact 也
  MUST NOT 被复用。
- **R7** 重算 MUST 在同一份**原始 raw bytes** 上重新执行完整链（admission context →
  section → surface → expected WIT 绑定）；MUST NOT 做部分重算，MUST NOT 修改原始
  bytes，也 MUST NOT 基于旧 fact 的中间结果拼装新 fact。
- **R8** 本 profile 不定义任何持久化表、migration 或自动重写流程；旧 fact 的处理
  不在本文件范围内被自动执行。
- **R9** 新 fact 一旦生成即不可变；旧 fact MUST NOT 被原地改写；新旧差异比较仅为
  诊断信息，不构成改写许可。
- **R10** 旧 fact 与其原 context 仍各自有效；context 不一致时两者均保留，互不
  覆盖、互不 supersede（两者都在各自 context 内成立）。

## 7. 非声明

本 profile 的 scope-limited 冻结不启用 production admission / approval trust
chain，不修改 migration version 6，不授权 G5/G6/G7 生产实现，不声称跨 parser 版本
稳定性，不打开或改变 D1、D2、D4–D10 偏差项，也不把任何 `executable: false` vector
或 closed vectors 变为执行证据。
