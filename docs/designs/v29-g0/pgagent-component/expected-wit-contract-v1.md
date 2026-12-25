# V29 `pgagent:component` — Expected WIT Contract v1

| 项 | 值 |
|---|---|
| 状态 | `declaration-carrier-frozen-v1`（scope-limited，2026-12-26）；production admission 仍冻结未启用 |
| parent contract | `docs/designs/v29-g5-pgagent-component-declaration-v1.md` |
| profile | `docs/designs/v29-g0/pgagent-component/profile-v29-wasm-admission-profile-v1.md` |
| limits | `docs/designs/v29-g0/pgagent-component/limits-v29-wasm-admission-profile-v1.md` |
| scoped freeze index | `docs/reviews/v29-g0-pgagent-component-declaration-freeze.md` |
| 适用 profile | `v29-wasm-admission-profile-v1`（`surface_model_version` 1） |

本文件定义一个 **independent expected WIT contract** 的输入形状、identity 三元组、
内容承诺（digest）与 admission 绑定规则。它是 parent contract §5 的形式化，不新增
语义。本文件**不写出任何具体 expected WIT 实例**：实例在 admission 时按 digest
绑定（`expected_wit_source_digest` + `expected_surface_digest`），而不是随合同固定。

## 1. Expected WIT input shape

一个 expected WIT contract 由两项输入构成：

1. `expected_wit_source`：一份 WIT 源文档的**原始字节**（raw bytes），UTF-8 编码，
   不要求、也不执行 canonical 重编码；它以 `expected_wit_source_digest` 承诺。
2. `expected_resolved_surface`：由该源文档在同一 frozen parser coordinate
   （`wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`）下解析得到的
   resolved semantic graph，按 `V29SURF` / `surface_model_version` 1 编码为
   `expected_resolved_surface_canonical_payload`，以 `expected_surface_digest` 承诺。

要求：

- expected WIT 必须声明且只声明一个 `package`、一个 `version` 和一个 `world`；
  多 package/world、缺字段或不可解析一律 fail closed（`binding_unresolved` 或
  `expected_contract_mismatch`），不得部分解析。
- expected 解析使用的 parser coordinate 必须与 admission context 的
  `parser_coordinate` 逐字节相等；否则 `unsupported_parser_coordinate`。
- expected 的 resolved surface 必须使用与 actual `surface_digest` 相同的 domain
  （`v29-wasm-admission-profile-v1/surface`）与相同的 canonical payload 编码，
  见 profile §3.4。
- expected 输入不包含声明式 `imports` / `exports` 名称清单的独立字段；顶层名称
  由 resolved surface 提供，declaration 的 `imports` / `exports` 与之比较。

## 2. identity 三元组

expected WIT 的 identity 三元组为：

| 字段 | 规则 |
|---|---|
| `package` | `namespace:name`；两段均匹配 `[a-z][a-z0-9]*(?:-[a-z0-9]+)*`；与 declaration `component.package` 完全相等 |
| `version` | 严格 `x.y.z`；每段为 `0` 或无 leading zero 的十进制 `u32`；无 pre-release/build/no-version；与 `component.version` 完全相等 |
| `world` | WIT world identifier，匹配上述 identifier 规则；与 `component.world` 完全相等 |

派生 ABI 坐标：

```text
abi_coordinate = component.package + "@" + component.version + "#" + component.world
```

expected 与 declaration 的三元组必须逐字节相等，否则 `binding_conflict`；
`abi_coordinate` 不单独作为 identity 输入被接受，它由三元组派生。`root:component`、
文件名、manifest、OCI annotation 或 publisher string 均不参与 identity。

## 3. Digest 计算与绑定

沿用 profile §3 的统一 framing：`ASCII(domain) || 0x00 || length-prefixed payload`。

### 3.1 Source commitment

```text
expected_wit_source_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/expected-wit") || 0x00 || raw_expected_wit_bytes
))
```

domain 为 `v29-wasm-admission-profile-v1/expected-wit`，payload 为**原始 WIT 字节**，
不做 trim、换行归一化、canonical 重编码或大小写折叠。

### 3.2 Surface commitment

```text
expected_surface_digest = lowercase_hex(SHA-256(
    ASCII("v29-wasm-admission-profile-v1/surface")
    || 0x00 || expected_resolved_surface_canonical_payload
))
```

domain 与 actual `surface_digest` 相同，payload 编码相同（`V29SURF` /
`surface_model_version` 1）。比较规则：先比较 canonical payload bytes，再比较
digest；二者都必须相等。

### 3.3 Binding shape

一个 admission fact 必须同时绑定：

```text
(admission_context_digest,
 artifact_digest,
 expected_wit_source_digest,
 abi_coordinate,
 section_digests{pgagent_component, imports, exports, capabilities},
 surface_digest)
```

其中 `admission_context_digest` 按 profile §3.5 计算，覆盖 `profile_id`、`schema_id`、
`schema_version`、`parser_coordinate`、`surface_model_version`。`expected_wit_source_digest`
与 `expected_surface_digest` 不进 `admission_context_digest`，而是与 context digest
并列绑定；context 变化（尤其 parser coordinate 变化）使整个 fact 失效，规则见
profile §6 R1–R10。

## 4. 决策：`expected_contract_mismatch`

expected 与 actual 比较按以下顺序进行，任一步先失败即停止：

1. identity 三元组：declaration 与 expected 逐字节相等，否则 `binding_conflict`；
2. 名称集合：declaration `imports`/`exports` 与 actual resolved surface 顶层完整
   名称集合（各按 raw UTF-8 排序后逐项比较）分别相等，否则 `imports_mismatch` /
   `exports_mismatch`；
3. 完整 surface：actual resolved surface 的 canonical payload 与
   expected resolved surface 的 canonical payload 逐字节相等于
   `expected_contract_mismatch`；包括函数签名、类型、resource identity、
   own/borrow、alias、interface 等全部语义，不得仅比较名称；
4. 在 1–3 全部通过后仍做 digest 复核：`expected_surface_digest == surface_digest`，
   不相等则 `expected_contract_mismatch`。

`expected_contract_mismatch` 的拒绝语义：不产生 binding success，`section_digests`
与 `surface_digest` 在拒绝路径上 MUST 为 null（依据 profile §4）；`artifact_digest`
可作为拒绝证据存在但不得被消耗。

## 5. `binding_sufficient_for_admission`

| binding source | 能否满足 `admit-core` | `binding_sufficient_for_admission` |
|---|---|---|
| embedded + expected | 可以（还须满足下列全部 core 约束） | 仅当 core 约束全部满足时为 `true` |
| embedded only | 不可以 | `false`（缺 expected 侧，`binding_unresolved`） |
| expected only | 不可以；可生成诊断 surface digest | `false` |
| 无 declaration（如仅旧 `component-type`） | 不可以 | `false`（`missing_component_declaration`） |

`admit-core` 下 `binding_sufficient_for_admission=true` 的充要条件：

1. 载体是唯一顶层 `pgagent:component` custom section；
2. declaration 通过 canonical admission（§4）且 schema/profile/坐标四元组全匹配；
3. binding source 同时为 **embedded + expected** 两侧；
4. `imports` 为空、`capabilities` 为空；
5. world 与 core ABI 为冻结的 core ABI/world；
6. identity 三元组一致、名称集合一致、完整 surface canonical payload 一致、
   digest 复核一致。

任何一项不满足即 `binding_sufficient_for_admission=false`。expected-contract-only
允许计算诊断 surface digest，但 MUST NOT 被当作 admission 依据。

## 6. 非声明

本合同冻结不启用 production admission 或 approval trust chain；不修改 migration
version 6；不授权 G5/G6/G7 生产实现；不声称跨 parser 版本稳定。Declaration 与
expected WIT 均不证明作者或 provenance；生产 approval 必须把 `artifact_digest`、
完整 profile revision/parser coordinate、declaration identity、expected WIT
contract 的独立内容承诺及 `surface_digest` 绑定在同一批准事实中，manifest 或
surface digest 均不能替代该信任链。本 spike 没有实现生产 approval。
