# Z2 候选 profile：`pgagent-envelope-cbor-v1`

日期：2026-12-04 · 状态：M1 spike profile，不是合同升版 · 规范来源：RFC 8949 preferred serialization 与 RFC 8949 §4.2.1 Core Deterministic Encoding Requirements · 适用范围：只裁决 envelope/outcome 的物理编码，不重裁 Z1b §7 的六个逻辑字段。

> 本 profile 只采用 RFC 8949 已定canonicalization义规则，外加显式输入域封闭。它不发明第三种格式。若后续证据要求 RFC/本 profile 之外的 canonical 规则才能承载 envelope，应按 Z2 §5 记录候选失败，而不是继续打补丁。

## 1. 分层口径

1. **格式层 decode/encode**：把 wire bytes 解释为本 profile 允许的 CBOR 值，或拒绝。格式层负责 canonical 字节规则、重复键、深度、UTF-8、整数宽度、禁用类型与完整消费。
2. **schema validation**：在格式层成功后，按版本化封闭 schema 检查字段全集、字段类型、null 语义、digest 形状、oneof 分支与未知字段。未知字段不是格式层 CBOR 错误；它是封闭 schema validation 错误。
3. spike harness 使用 `z2-envelope-fixture-v1`（见 `fixture-schema-v1.md`）只覆盖 Z1b §7 已给的六个根字段形状。`input_ref.locator` 与 outcome payload 的内部拼写是 fixture-local，不是 Z1b 合同变更。

## 2. 合法输入域

逻辑值域为：

- `null`；
- boolean；
- 文本：严格 UTF-8 编码的 Unicode scalar sequence；不得包含 surrogate；不做 NFC/NFD 或任何兼容性规范化；NFC 与 NFD 是不同逻辑字符串。noncharacter 属于 Unicode scalar，本 profile 不额外禁止；
- bytes：任意八位字节序列，包括空序列；
- array：有限长度、元素同属本域；
- map/object：有限长度，key 必须是文本，key 按精确 scalar sequence 判等，重复 key 拒绝；
- 整数：**M1 后协调者抽验修正（2026-12-04）**：CBOR format-layer 的非负整数原生覆盖完整 `uint64`：`0..18446744073709551615`，这不是 schema 投影，也不是实现漂移；schema 可另按字段语义收窄（例如 `step_index` 为 uint32）。若 schema 声明为 `uint64 or null`（例如 Z1b §7 `generation`），null 是值域之外的显式缺失语义并被允许。负整数在本 spike profile 中仍显式限制为 `[-(2^53-1), -1]`（含端点）；超出该域拒绝。这是本 profile 的保守禁止值域，**不是** CBOR major type 1 无能力表示更小负整数。

CBOR wire 域明确禁止：

- half/single/double 浮点项，包括 NaN、±Inf、`-0.0`、次正规值以及恰好为整数的浮点项；
- 所有 CBOR tags（包括 bignum/date/time 等）；
- `undefined` 与除 false/true/null 外的 simple value；
- indefinite-length byte/text string、array、map；
- 非文本 map key；
- bignum 语义。`uint64` 只使用 major type 0 的原生 uint64 值域，不用 tag 2。


## 2.1 候选输入域差异（协调者抽验修正）

CBOR 与 canonical JSON 的非负整数物理能力不同：CBOR format-layer major type 0 原生覆盖完整 uint64；canonical JSON 的 number token 在本 spike 中只承载精确普通整数域，完整 uint64 必须经 schema 显式声明的十进制字符串投影（当前 envelope fixture 只有 `/generation`）。这是候选能力/输入域差异，应作为 M2 证据维度记录；不得为了制造跨语言一致而禁止 CBOR 的原生 uint64，也不得把该差异归类为实现漂移。

## 3. Canonical encode 规则

1. 整数与所有长度均使用最短宽度编码：能用 0..23 直接编码就不用 uint8 扩展；能用 uint8 就不用 uint16/32/64。
2. 非负整数用 major type 0；负整数用 major type 1，编码参数为 `-1 - value`。
3. bytes/text/array/map 均使用 definite length。
4. map key 按该 key **完整 deterministic CBOR encoding** 的无符号字节字典序排序。排序键包含 major-type/length 头，不是裸 UTF-8 文本 memcmp。
5. 同一 map 不允许重复 key；编码输入中重复 key 必须拒绝，不得静默去重。
6. 每个容器（array/map）计深度 1；根容器也是第 1 层；最大合法深度为 32，深度达到 33 即拒绝。标量自身不增加容器深度。
7. digest/hash/fingerprint 字段保持 Z1b v0-draft 逻辑类型：lowercase hex SHA-256 text/64。不得把 `content_hash`、`manifest_digest` 等字段改投影成 binary bytes 后冒充同一逻辑字段。

## 4. Canonical 样本字节

### 4.1 key order 样本

逻辑 object（展示顺序无关）：

```json
{"b":0,"aa":0}
```

由于 CBOR 排序比较完整 key encoding，`"b"` 的 key encoding `61 62` 排在 `"aa"` 的 `62 61 61` 前，canonical bytes 为：

```text
a2 61 62 00 62 61 61 00
```

hex：

```text
a261620062616100
```

### 4.2 uint64 边界样本

schema 声明的 uint64 值 `18446744073709551615`（`2^64-1`）作为独立值时，canonical bytes 为：

```text
1b ff ff ff ff ff ff ff ff
```

hex：

```text
1bffffffffffffffff
```

### 4.3 文本/bytes 样本

- text `"a"`：`61 61`；
- bytes `00 ff`：`42 00 ff`；
- 空 bytes：`40`；
- `null`：`f6`；`false`：`f4`；`true`：`f5`。

更多 envelope-shaped M1 样本的固定字节在 `v26/z2/vectors/m1-corpus.json`；这些字节是 profile 导出的预期输入，运行时不得由任一实现回写。

## 5. 拒绝语料（格式层必拒）

`v26/z2/vectors/m1-corpus.json` 的 `negative_wire_cases` 至少覆盖并必须拒绝：

| 类别 | 示例 wire |
|---|---|
| 重复 key | map 中两个文本 key `a` |
| 非最短整数宽度 | 值 23 用 `18 17` 而不是 `17` |
| 非最短长度宽度 | 长度 1 用 uint8 扩展而非短头 |
| 截断 | map/text/array 声明长度后输入不足 |
| 尾随字节 | 一个完整值后还有非零或零字节 |
| indefinite length | `9f ... ff` 或 string/map 等价形式 |
| float | half/single/double 任意浮点，包括 NaN/Inf/-0.0 |
| tag | 任意 tag，包括 bignum/date/time |
| undefined/simple | `f7` 或非 false/true/null simple |
| 非法 UTF-8 | text 含无效 continuation、overlong、surrogate 或超出 U+10FFFF |
| 非文本 key | integer/bytes/array 等作为 map key |
| 非规范 key 序 | 未按完整 deterministic key encoding 排序 |
| 深度 33 | 第 33 层 array/map |

## 6. 拒绝语料（schema validation 必拒）

在格式层 canonical decode 成功后，封闭 envelope schema 还必须拒绝：

- 缺少 `step_index`、`input_ref`、`generation`、`content_hash`、`manifest_digest`、`outcome` 任一必填根字段；
- 出现六个根字段之外的未知字段；
- `generation` 缺失（它必须存在；只有无 PG/CAD 代次的 host-originated feed 可显式为 null）；
- `step_index` 超出 uint32、为负数或非整数；
- `generation` 为负、超出 uint64、浮点或使用非整数类型；
- `content_hash` 非 lowercase hex SHA-256 text/64；
- `manifest_digest` 非 null 且非 lowercase hex SHA-256 text/64；
- `outcome` 不含或同时含有多个 `result`/`next`/`done` 分支，或含未知分支；
- 任意层重复 key（这同时是格式层错误）。

## 7. 与 Oracle 建议的差异登记

- 不采纳把 `content_hash`/`manifest_digest` 从 hex text 改为 binary 的建议：这与 Z1b v0-draft §1.2/§7 的逻辑类型冲突，本 spike 无权重裁。
- 不采纳“text key 裸 UTF-8 memcmp”的表述：协调者预裁决与 RFC 8949 §4.2.1 均按键的完整 deterministic encoding 字节排序。
- 不把 NFC 规范化加入物理层：RFC 8949 不要求 normalization，NFC/NFD 必须在 M2 可作为不同逻辑字符串测试。
- pgwasm §6.2 的「NaN 规范化」在本候选下落实为更强的输入域排除：所有浮点（含 NaN）在进入 envelope 域前拒绝，而不是把 NaN 改成某个 canonical 浮点字节。若后续 owner 证实 envelope 必须承载浮点或保留 NaN/-0.0 语义，本 profile 必须重审，不得由库静默改值。
