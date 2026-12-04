# Z2 M1 fixture schema：`z2-envelope-fixture-v1`

日期：2026-12-04 · 状态：spike harness fixture，不是合同工件，不是 Z1b 升版。

## 1. 目的与边界

本 fixture schema 只用于让 M1 四组合 codec 能执行封闭 schema validation 与 JSON 字段级投影。它严格保留 Z1b §7 的六个 envelope 根字段及其逻辑类型：

| 根字段 | fixture 约束 |
|---|---|
| `step_index` | uint32 |
| `input_ref` | object；必须有文本 key `kind`，值属于 `feed` / `pg_reified` / `cad_generation` |
| `generation` | 字段必须存在；uint64 或 null |
| `content_hash` | lowercase hex SHA-256 text/64 |
| `manifest_digest` | lowercase hex SHA-256 text/64 或 null；字段必须存在 |
| `outcome` | object；`result` / `next` / `done` 三者恰一，未知分支拒绝 |

root object 是封闭 schema：缺失任一必填字段或出现六个字段之外的 key 均拒绝。重复 key 在格式层已经拒绝；schema validation 不静默去重。

## 2. 不重裁的部分

Z1b §7 只说明 `input_ref` 是 `kind` 加 opaque locator，`result/next/done` 的具体 payload schema 属组合面 contract。M1 不裁决这些内部 payload。为构造可重复语料，fixture 采用以下局部约定：

- `input_ref` 中除 `kind` 外的内容视为 opaque locator 数据；fixture 样本使用 key `locator`，但该拼写只对样本有效，不上升为合同；
- 若 fixture 样本的 `input_ref` 只有 `kind` 而没有 `locator`，本 harness 只把它当作 **fixture-local 的空 opaque locator** 来构造物理编码样本；这不是对 Z1b “kind 加 opaque locator” 是否允许缺省/空 locator 的合同裁决。若 owner 后续判定 locator 必须存在且非空，这些样本必须重开或重生成；
- `outcome.done` 与 `outcome.next` 的 payload 在 fixture 中允许任意合法 profile 值；
- `outcome.result` 在 fixture 中声明为 bytes payload 路径，仅用于测试 JSON base64url 投影。reference-shaped result 不在 M1 fixture 中表示；
- 以上四条都是 **fixture-local**，不得被引用为 Z1b envelope 合同变化。

## 3. JSON 投影路径

在 `z2-envelope-fixture-v1` 下，canonical JSON codec 只知道两个投影路径：

| 路径 | 逻辑类型 | JSON 物理投影 |
|---|---|---|
| `/generation` | uint64 或 null | uint64 为 ASCII 十进制字符串；null 保持 JSON null |
| `/outcome/result` | bytes | RFC 4648 §5 base64url no-padding 字符串 |

其他路径没有 bytes/uint64 投影义务。普通文本 `"42"` 仍是文本。CBOR 不使用这些字符串投影：`generation` 是 major type 0 uint64，bytes 是 major type 2 byte string。

## 4. Harness-internal typed model（非候选格式）

为了让 Rust/Swift 两个无外部依赖 CLI 接收完全相同的逻辑值，runner 使用一个私有二进制 fixture transport，magic 为 ASCII `Z2M1`。它只存在于 `v26/z2` harness 内部，用来在 Python runner 与 codec CLI 间传递 typed value；它不是 envelope wire format、不是第三候选、不得进入合同或生产路径。

tag 一览（多字节整数均为 big-endian）：

| tag | 含义 |
|---|---|
| `00` | null |
| `01` / `02` | false / true |
| `03` + u64be | 非负整数（含 schema uint64 值） |
| `04` + i64be | 负整数；解码器规范化后正值不得使用该 tag |
| `05` + u32be length + bytes | text（必须严格 UTF-8/Unicode scalar sequence） |
| `06` + u32be length + bytes | bytes |
| `07` + u32be count + values | array |
| `08` + u32be count + pairs | object；每个 pair 为 u32be key length + key bytes + value，保留输入顺序以测试 canonical sort/duplicate rejection |

## 5. M1 corpus 文件

`v26/z2/vectors/m1-corpus.json` 是机器可读 M1 语料：

- `positive_cases`：typed logical model、schema id、两候选固定 canonical bytes hex；
- `negative_wire_cases`：原始 wire bytes，四组合按 codec 必须拒绝；
- `negative_model_cases`：typed logical model，编码或 schema validation 必须拒绝。

runner 只读这些固定输入，不回写 expected bytes；它导出实际 hex/SHA-256 到 `v26/z2/evidence/m1-matrix.json` 供 M2 比对。
