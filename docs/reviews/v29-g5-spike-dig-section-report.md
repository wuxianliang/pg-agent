# V29 G5 DIG-SECTION spike 报告 — declaration carrier 对齐轮

**日期:** 2026-12-25
**任务起始 Source HEAD:** `2a794e13b93495448d90bbba7a07dc9fc6a4ed1b`
**最终实测 Source HEAD:** `7be919d9183cae066bb1eb67a0158b01eebf6c3a`
**Profile:** `v29-wasm-admission-profile-v1`（candidate）
**Parser coordinate:** `wasmparser-0.263.0+wit-parser-0.263.0+wasm-tools-1.263.0`
**最终判定:** **GO（仅 DIG-SECTION / 联合候选实验）**；不是 G0 freeze，不是生产 admission GO。

> 会话期间 main 被外部提交从 `2a794e1` 前进到 `7be919d`。本任务没有 commit/push；
> 首个 `align-dev-1` 因 source HEAD pin 不一致停在 preflight，证据保留。后续 runner
> 固定并实测最终 HEAD。未创建 owner signoff/activation record，未联网、未使用真实
> provider、未连接 PostgreSQL。

## 1. 本轮解决的问题

旧报告的 56-case 实验仍保留在 `runs/final-*`，但当时有三项未决：declaration raw vs
canonical、`[]` vs `[ ]`、以及与 SURFACE 不同的 digest framing。本轮新增独立候选合同：

- `docs/designs/v29-g5-pgagent-component-declaration-v1.md`

并落地为两侧逐字相同的实现：

- `dig-section/extractor/src/pgagent_component.rs`
- `dig-section/extractor/src/strict_json.rs`
- `dig-surface/resolver/src/pgagent_component.rs`（SHA-256 与 SECTION 相同）

统一结果：

1. 唯一顶层 `pgagent:component` custom section；旧 `component-type` 不是别名。
2. 闭合七字段 canonical UTF-8 JSON；`component` 是包含 package/version/world 的
   闭合 object，ABI 坐标派生为 `package@version#world`。
3. **canonical-by-admission + raw-byte commitment**：非 canonical 输入拒绝，不隐式
   改写；digest 仍从 artifact 原始 bytes 计算。
4. `[]` 合法，`[ ]` 以 `noncanonical_encoding` 拒绝；非 canonical key order、
   escape、array order 也拒绝。
5. imports/exports/capabilities 是唯一、UTF-8 排序 string arrays；declared 名称与
   actual surface 比较，完整语义仍由 SURFACE + expected WIT 负责。
6. `section_digests` 改用 `domain || 0x00 || payload`，与 SURFACE 统一分隔方式，
   但 domain/payload/职责保持独立。

## 2. 候选 declaration 与 limits

正例形状：

```json
{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}
```

共同 candidate limits：component 65,536 bytes；declaration 4,096 bytes；JSON depth 8；
imports/exports/capabilities 各 64；每个 declaration string 256 UTF-8 bytes。
SECTION 另有 top-level section 64、custom section 32、nesting depth 8。全部仍是
实验值，不是 G0 冻结 limits。

未知/缺失/重复字段、错误类型/schema/version/profile、无效 identity、重复 entry、
非 canonical 编码和超限均 fail closed。`unsupported_parser_coordinate` 不支持跨
parser 坐标复用结果。

## 3. Raw section digest 合同

四键保持不变：

| key | raw records |
|---|---|
| `pgagent_component` | 唯一 declaration custom-section 的完整物理 record |
| `imports` | 全部顶层 import-section records，物理顺序 |
| `exports` | 全部顶层 export-section records，物理顺序 |
| `capabilities` | strict parser 选中的 capabilities value raw span |

物理 record 为 `section_id || original_length_LEB128 || payload`；零 records 仍有
commitment；nested core import/export 不进入顶层 map；没有 capabilities section ID。

统一 framing：

```text
payload = u64_be(len(key)) || key || u32_be(record_count)
       || (u64_be(len(record)) || record) ...
section_digest = SHA-256(domain || 0x00 || payload)
domain = ASCII("v29-wasm-admission-profile-v1/section")
artifact_digest = SHA-256(exact raw component bytes)
```

`canonical_candidate_section_digests` 仍只是诊断字段。合法非最短 LEB 可以改变 raw
artifact/section digest，同时保持该诊断值和 surface 不变。body/metadata 不在四键
覆盖范围内，必须与 artifact digest 一起绑定。

## 4. Corpus 与实测结果

`generate.py` 重新生成 **57 fixtures / 63 cases**。新增 DS-05l…DS-05r 覆盖非排序数组、
非 canonical root key order、非 shortest escape、nested unknown/missing field 和
string limit；DS-07b 从“`[ ]` admitted 且 digest 不同”改为明确拒绝。

最终两轮 `carrier-final-{1,2}` 各自：

| 分类 | 数量 |
|---|---:|
| admitted | 15 |
| admission_rejected | 9 |
| parse_rejected | 36 |
| unsupported_coordinate | 3 |
| **total / pass** | **63 / 63** |
| fail / not_run / inconclusive | 0 / 0 / 0 |

独立 Python oracle 63/63：artifact digest 63/63；24 个 parse-ok case 的四键 map、
raw ranges、declaration、actual surface、canonical candidate 和 admission 分类一致，
即 96/96 个 raw section-digest values 与 96/96 个 diagnostic-canonical values 一致。
没有 oracle false check。`parse_rejected/binary_size_limit` 的 `artifact_digest` 为 null
（拒绝发生在计算 digest 之前），verify 不再要求该拒绝路径必须产出 digest；admitted /
admission_rejected 仍强制要求 artifact digest 等于输入 SHA-256。

关键关系仍成立：

- 无关 metadata 或 nested function body 改变 artifact digest，不改变四键或 surface；
- 多物理 import/export sections 全部进入 commitment；
- declaration export/import 与 actual 不一致分别得到 `exports_mismatch` /
  `imports_mismatch`；
- capabilities 来自 JSON value span，不来自名为 `capabilities` 的 custom section；
- 非 canonical JSON 在 digest 生成前拒绝。

## 5. 两轮 clean reproduction

从仓库根实际执行：

| 命令 | exit | 结果 |
|---|---:|---|
| `python3 -I v29/.scratch/g5-spikes/dig-section/generate.py` | 0 | 57 fixtures / 63 cases |
| `python3 -I v29/.scratch/g5-spikes/dig-section/run.py all --run-id carrier-final-1` | 0 | preflight/build/run/verify 全绿，63/63 |
| `python3 -I v29/.scratch/g5-spikes/dig-section/run.py all --run-id carrier-final-2` | 0 | 同上 |
| `python3 -I v29/.scratch/g5-spikes/dig-section/run.py verify --run-id carrier-final-1 --compare-run-id carrier-final-2 --output verify-compare.json` | 0 | `ok=true` |

`verify-compare.json`：130 个 case JSON 文件一致，mismatches 为空；两轮 extractor
binary SHA-256 均为
`e9a9414c4cc50e3a4c73c61c5464d4b93c4a0f3d0a518edfdcd8f2633a60fe92`。
每轮使用独立 `CARGO_TARGET_DIR`、`cargo +1.96.0 build --locked --offline`、
`CARGO_NET_OFFLINE=true` 和 `RUSTFLAGS=-C debuginfo=0`；没有复用上一轮 build target。

开发轮保留：`align-dev-2` 61/62、`align-dev-3` 62/62、`align-dev-5` 63/63；
review 后新增的 case 与 verify 修复只在 `carrier-final-{1,2}` 上作为最终证据，
旧失败/开发证据未覆盖或删除。

## 6. 联合矩阵

`_integration` 对同一批 SURFACE 实际 component bytes 同时调用最终 SECTION/SURFACE
二进制，并从 raw ranges 独立重算 section digests、从 canonical surface payload 独立
重算 surface digest。两轮均 **23/23**，23-case semantic projection 完全一致。

联合基线 J01：

```text
artifact_digest = 1cf86272d0cf288484015051cd95b9a10c8655e4080b98bc1397cdd953d6fd01
section_digests.pgagent_component = 4d46c3babbfe6e6f67a127ed042f43d6464aa2ff669a6ff0071d3524647ef2bd
section_digests.imports = ba55afd2af153480f2dfecace19783ed2bb7396b9ae8d24d08be93698ce8a409
section_digests.exports = fc525ab56b6d91ca051d7e5054516a12750bd4f470f3c97dc01ebfb468e10a9c
section_digests.capabilities = 71222b17c9d7c1ba8b572b189dfd098a428883370f5b0eeeec0b6c6cb5edcc05
surface_digest = b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334
```

J02/J03/J04 验证 body/metadata/type-index 变化时 artifact 与 section/surface 的关系；
J05–J08 验证旧/新 ABI 同 raw bytes、expected-only 不足和 relabel；J09–J23 覆盖
surface 不一致、canonical/schema/limits、旧载体、capabilities、parser 坐标拒绝和
signature-only/non-core identity 边界。

证据：`_integration/runs/joint-carrier-final-{1,2}/` 及
`joint-carrier-final-2/verify-compare.json`。

## 7. 结论与剩余阻塞

**已解决（候选实验范围）：** declaration 载体/schema/版本/canonical 编码、raw
commitment 选择、共同 limits/错误、SECTION/SURFACE framing、identity 与名称声明、
两轮 reproduction 和联合矩阵。

**仍未解决：**

1. 候选合同、profile 和 limits 尚未 G0 freeze；
2. expected WIT 内容承诺、approval/trust chain 和生产 admission 尚未实现；
3. parser 升级/跨平台/旧 admission fact 重算策略未冻结；
4. capabilities 正式词汇与 G7 授权语义未冻结；
5. 四键不覆盖 body/metadata/完整 resolved surface，不能单独作为 artifact identity；
6. 未打开 migration version 6，未实现 G5 executor/DDL，未证明 PG backend/runtime 行为。

因此 **production admission 仍 INCONCLUSIVE / 不得启用**。本轮没有修改
`_shared/**`、`w1-abi/**`、`cbor-golden/**`、`v29/wasm/**`、migrations、G0 freeze
文件或其他保护路径。
