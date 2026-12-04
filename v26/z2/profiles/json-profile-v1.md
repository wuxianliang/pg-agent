# Z2 候选 profile：`pgagent-envelope-json-v1`

日期：2026-12-04 · 状态：M1 spike profile，不是合同升版 · 规范来源：RFC 8785 JSON Canonicalization Scheme (JCS)，并显式限制输入域与 schema 声明的字段级物理投影 · 适用范围：只裁决 envelope/outcome 的物理编码，不重裁 Z1b §7 的六个逻辑字段。

> 本 profile 选择 JCS 作为 canonicalization 规则来源，不发明新的通用 JSON canonicalization 算法。JCS 的 number 路径不能覆盖完整 uint64，也不能表示 bytes；因此本 profile 只允许 **schema 显式声明** 的字段级投影。投影不是第三种格式，而是类型系统到 JSON 值域的显式映射。若证据证明这些投影超出候选规范可接受范围，必须按 Z2 §5 记录 JSON 候选 fail，不得继续打补丁。

## 1. 分层口径

1. **格式层 decode/encode**：把 wire bytes 解释为 JSON 值并检查 JCS canonical byte form；重复 key、孤立 surrogate、非法 UTF-8、BOM、尾随内容、浮点 token、深度与完整消费在此层拒绝。
2. **schema-aware projection**：只在版本化 schema 声明的路径上，把逻辑 `uint64` 映射为十进制 JSON string，把逻辑 bytes 映射为 RFC 4648 §5 base64url no-padding JSON string。无 schema 的 JSON 解码器不得猜测一个 string 是文本、uint64 还是 bytes。
3. **schema validation**：在格式层和投影后检查封闭字段全集、类型、null 语义、digest 形状、oneof 与未知字段。未知字段不是 JSON 语法错误；它是封闭 schema validation 错误。

## 2. 合法输入域

逻辑值域与 CBOR profile 对齐：`null`、boolean、文本、bytes、array、文本 key object、整数。

限制与投影：

- 文本是严格 UTF-8 编码的 Unicode scalar sequence；不得包含 surrogate；不做 NFC/NFD 或任何兼容性规范化；NFC 与 NFD 是不同逻辑字符串。noncharacter 属于 Unicode scalar，本 profile 不额外禁止。
- **M1 后协调者抽验修正（2026-12-04）**：JSON format-layer 的 number token 只覆盖精确普通整数域 `[-(2^53-1), 2^53-1]`（含端点，即 `-9007199254740991..9007199254740991`）；完整非负 uint64 不作为 number token 进入本 profile。`uint32` 另按 schema 限制在 `0..4294967295`。这与 CBOR format-layer 原生覆盖完整 uint64 是候选输入域差异，不是实现漂移。
- schema 声明为 `uint64` 的字段覆盖完整 `0..18446744073709551615`，在 JSON 中必须使用 ASCII 十进制字符串投影：`"0"` 或 `"[1-9][0-9]*"`（正则语义，不含引号字符以外的空白/符号/前导零）。若 schema 声明为 `uint64 or null`，null 是值域之外的显式缺失语义并被允许；`generation` 是 Z1b §7 已声明的 uint64-or-null 例子。
- schema 声明为 bytes 的字段使用 RFC 4648 §5 base64url、无 `=` padding、无空白；末尾未使用位必须为 0。空 bytes 投影为 `""`。
- digest/hash/fingerprint 字段保持 Z1b v0-draft 逻辑类型：lowercase hex SHA-256 text/64。它们不是 bytes 投影，也不得改成 base64 或 binary。
- 浮点全面禁止：小数点、指数、`-0`、NaN、±Inf、次正规值以及恰好为整数的浮点 token 都拒绝。JSON 文本本身不定义 NaN/Inf；若输入出现这些字面量也不是合法 JSON canonical 输入。

## 3. Canonical encode 规则

1. 输出是 UTF-8；不含 BOM；不含任何 insignificant whitespace；一条消息恰好一个完整 JSON value，根类型由 schema 决定。
2. object key 按**未转义 key 的 UTF-16 code unit sequence** 字典序排序，遵循 JCS。它不是 UTF-8 byte order，也不是 CBOR 的完整 key encoding order。
3. 重复 key 在 decode 原始输入进入普通字典前检测并拒绝；encode 输入中重复 key 同样拒绝，不得静默去重。
4. string canonical escaping 遵循 JCS：必须转义 `"`、`\` 与 U+0000..U+001F；其中 backspace/tab/LF/formfeed/CR 使用短转义 `\b \t \n \f \r`，其他控制字符使用小写 hex 的 `\u00xx`；非 ASCII Unicode scalar 直接输出 UTF-8，不使用冗余 `\uXXXX` 转义；`/` 不转义。
5. integer token 只允许多个 ASCII 数字的十进制整数：`0`、`-?[1-9][0-9]*`；禁止前导零、`+`、小数点、指数与 `-0`。
6. 每个容器（array/object）计深度 1；根容器也是第 1 层；最大合法深度为 32，深度达到 33 即拒绝。标量自身不增加容器深度。
7. encode 前先完成 schema validation 与投影；不存在 schema 声明的 bytes/uint64 不得编码为字符串投影。普通文本 `"42"` 仍是文本，不会因形状相同而变成整数。

## 4. Strict decode 规则

strict decoder 可以先接受一个包含空白、等价转义、任意 key 序的 JSON 语法超集以便诊断，但必须满足：

1. 原始输入不得有 UTF-8 BOM；全部 raw text 必须是严格 UTF-8。
2. 解析时保留 key 的精确 Unicode scalar sequence，在放入字典前检测重复 key。
3. number token 若含小数点、指数、`-0` 或超出普通整数精确域，格式层立即拒绝。
4. `\uXXXX` 转义若产生孤立 high/low surrogate 则拒绝；合法 surrogate pair 合并为对应 scalar。
5. 解析完成后按本 profile canonical re-encode，并与输入字节做全字节比较；不一致即拒绝。这统一拒绝多余空白、非规范转义、非规范 key 序、尾随 whitespace 等非 canonical 形式。
6. trailing non-whitespace 直接拒绝；trailing whitespace 也会因 canonical byte mismatch 拒绝。
7. schema-aware decode 只在声明路径上执行 uint64/base64url 投影；投影字符串形态非法则拒绝。

## 5. Canonical 样本字节

### 5.1 key order 样本

逻辑 object（展示顺序无关）：

```json
{"b":0,"aa":0}
```

JCS 按 UTF-16 code unit 排序，`"aa"` 在 `"b"` 前，canonical UTF-8 bytes 为：

```text
7b 22 61 61 22 3a 30 2c 22 62 22 3a 30 7d
```

hex：

```text
7b226161223a302c2262223a307d
```

对应文本恰好是：

```json
{"aa":0,"b":0}
```

### 5.2 uint64 投影样本

schema 声明的 uint64 值 `18446744073709551615` 在 JSON wire 中是字符串：

```json
"18446744073709551615"
```

普通文本字段中的相同字符序列仍按文本处理；只有 schema 路径决定它是 uint64 投影。

### 5.3 bytes 投影样本

逻辑 bytes `00 ff 10 41` 的 base64url no-padding 投影为：

```json
"AP8QQQ"
```

digest 字段不使用该投影：`content_hash`/`manifest_digest` 仍是 64 字符 lowercase hex text。

更多 envelope-shaped M1 样本的固定字节在 `v26/z2/vectors/m1-corpus.json`；这些字节是 profile 导出的预期输入，运行时不得由任一实现回写。

## 6. 拒绝语料（格式层必拒）

`v26/z2/vectors/m1-corpus.json` 的 `negative_wire_cases` 至少覆盖并必须拒绝：

| 类别 | 示例 wire |
|---|---|
| 重复 key | `{"a":0,"a":0}` |
| 多余空白 | 前后空白、缩进、键值间空格 |
| 非规范 key 序 | `{"b":0,"aa":0}` |
| 非规范/冗余转义 | `\/`、`\u0061`、uppercase `\u000A` 等非 canonical 输出 |
| 孤立 surrogate | `"\ud800"` 或未配对 low surrogate |
| BOM | UTF-8 BOM 前缀 |
| 尾随内容 | 完整 value 后任意额外字节 |
| 浮点/指数 | `1.0`、`1e2`、`-0` |
| 非普通整数精确域 | 大于 `2^53-1` 或小于 `-(2^53-1)` 的 number token |
| 前导零/非法 number | `01`、`+1`、裸 `.` |
| 非法 UTF-8 | raw text 中无效 continuation/overlong/surrogate |
| 深度 33 | 第 33 层 array/object |

## 7. 拒绝语料（projection/schema validation 必拒）

- `generation` 用 JSON number 而不是 schema 声明的十进制字符串投影；
- `generation` 字符串有前导零、非 ASCII 数字、空白、符号或超出 uint64；
- bytes 投影含 `=` padding、空白、非 base64url 字符、长度 `mod 4 == 1` 或非零末尾填充位；
- 缺少六个必填根字段之一，或出现六个根字段之外的未知字段；
- `step_index` 超出 uint32、为负或非整数；
- `content_hash` 非 lowercase hex SHA-256 text/64；
- `manifest_digest` 非 null 且非 lowercase hex SHA-256 text/64；
- `outcome` 不含或同时含有多个 `result`/`next`/`done` 分支，或含未知分支。

## 8. 与 Oracle 建议的差异登记

- 采纳 lane 2 的 JCS + schema 投影方向；不采纳 lane 1 的“自定义 key UTF-8 排序”建议，因为那不再是 JCS，且协调者明确指定 UTF-16 code-unit key order。
- 不把浮点纳入输入域后规范化 NaN/-0.0：协调者预裁决是两个候选 envelope 域均禁止浮点。
- 不把 digest hex text 改成 bytes/base64url：Z1b v0-draft 已把 digest/hash/fingerprint 物理表示固定为 lowercase hex SHA-256 text/64。
