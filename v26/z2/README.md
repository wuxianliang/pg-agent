# v26-Z2 — envelope 序列化格式 spike（M1+M2+M3）

日期：2026-12-04 · 计划：`docs/plans/v26-z2-envelope-format-spike-plan-2026-12-03.md` · 当前范围：**M1 候选实现矩阵 + M2 确定性反例攻击 + M3 裁决/golden vector/closeout**。本目录不是生产代码；M3 裁决是 Z2 spike 证据冻结，仍不是 Z1b 合同升版或 owner 签认。

## 正式 gate

从仓库根运行：

```bash
uv run --frozen python v26/z2/run_checks.py
```

退出码 0 且 stdout 末行 `RESULT PASS` 为通过。必须使用 `--frozen`，避免外层 uv project sync 改写 `uv.lock`。本 harness 不访问网络、不安装或升级工具链、不调用真实 provider。

口径：M1 仍要求四组合严格通过；M2 的退出码 0 表示反例矩阵结构完整、格子已填满、每个 fail/not-applicable 都有非空根因、证据采集规程完整；M3 的退出码 0 表示 golden vector 由 Rust/Swift 两个 host 进程按同一 profile 分别 encode/decode 验证通过。**M2 的 RESULT PASS 不由 runner 定义候选通过标准，而是记录完整证据事实**；若未来出现 fail，必须以矩阵和 drift register 中的根因为准，而不是由 runner 压掉。当前最终实跑的 fail 统计为 0，即本 corpus 下未观察到实现 bug。

## M3 裁决与交付

裁决文档：`../designs/envelope-format-decision-v1.md`（仓库路径 `v26/designs/envelope-format-decision-v1.md`）。

- 裁决：**选择 CBOR candidate / `pgagent-envelope-cbor-v1`**；
- canonical JSON 不是实现失败：host Rust/Swift 四组合在相同 corpus 下也通过；它因 envelope 场景对完整 uint64/bytes 的原生需求而需要 schema 投影，投影成本和演进耦合导致落选；
- JSON 的文本可调试性、浏览器/JS 生态亲和性如实保留为优势；
- 混合候选是 **not-applicable/未进入对照**，不是 missing；
- 合同升版、owner 签认、roadmap §9 受影响 plan 标注仍未做。

golden vector 首版合同数据：`../contracts/envelope/golden-vectors-v0.json`（仓库路径 `v26/contracts/envelope/golden-vectors-v0.json`）。该文件自描述版本、状态、profile id、fixture 边界、provenance、digest 算法、logical model、canonical CBOR hex、byte length 与 SHA-256。它明确引用 `z2-envelope-fixture-v1` 的物理 fixture 边界；`input_ref.locator` 拼写/缺省解释与 outcome payload 内部形状仍是 fixture-local，不是 Z1b 业务语义冻结。2026-12-04 Oracle review 后元数据修订版文件 SHA-256 为 `48e40ca10d6322ade8564228e84e5494998c1668aab4b8f978584a4683fabe66`。

digest 算法：SHA-256 over canonical physical CBOR bytes，输出 lowercase hex text/64。digest 输入是完整六字段 fixture envelope；这些 digest 不是 outcome-only digest，也不是 Z1b `output_hash` golden vector。

| id | byte length | SHA-256 |
|---|---:|---|
| `gv-null-generation-done` | 222 | `fd06576df3194746e9b0822e93d3890298315756ecffaa33b3a8d3a3b036c880` |
| `gv-uint64-max-generation-done` | 272 | `688826a558376ea26f8932f5ab1bdb47f3855f6d2d4565a821369e7c59f21038` |
| `gv-bytes-result` | 265 | `7362673cda6512bd6e1a731b0db3e9e29f60c53e7f9cc1cb8573b408a1b67f21` |
| `gv-step-index-u32max-manifest-null` | 161 | `bfca7796ab167be94ad31ca549125088be23cf3798342559d72febb4935f7487` |

M3 runner 证据：`evidence/m3-golden-vector-checks.json`。每个向量都由 Rust 与 Swift 两个 host 进程按同一 profile 分别 encode；二者 bytes/digest 一致且等于合同数据，并 decode 回相同逻辑值。该证据说明双语言移植一致，不宣称两个独立设计实现或第三方 RFC oracle。

多语言边界与 downstream 指针集中在裁决文档：Python/JS-TS 只有原则性可实现性判断且未实跑；Z2 只给 Z1b `output_hash` 提供候选 canonical physical bytes/digest 规则，C6 可引用 golden bytes/digest 作序列化证据，但不得把完整 envelope digest 当 `output_hash` 向量，也不得把 fixture-local locator/payload 当业务合同。

closeout：

- `../../docs/reviews/v26-z2-envelope-format-spike-conformance-matrix-2026-12-04.md`（仓库路径 `docs/reviews/...`）
- `../../docs/reviews/v26-z2-envelope-format-spike-deviation-ledger-2026-12-04.md`（仓库路径 `docs/reviews/...`）

## 候选与 profile

只允许两个候选，初始 profile 均在写 codec 前成文；后续发生的整数域协调者修正与 M2 corpus erratum 已显式归档，不得简化表述为“所有规则从未事后修正”：

| 候选 | profile | 核心规则来源 |
|---|---|---|
| CBOR | `profiles/cbor-profile-v1.md` | RFC 8949 preferred serialization + §4.2.1 core deterministic encoding；封闭输入域禁止 float/tags/undefined/indefinite-length |
| canonical JSON | `profiles/json-profile-v1.md` | RFC 8785 JCS + 显式受限输入域 + schema 声明的 uint64/base64url 字段级投影 |

`profiles/fixture-schema-v1.md` 定义 harness 的 `z2-envelope-fixture-v1`：它保留 Z1b §7 六个 envelope 根字段，但 `input_ref.locator` 拼写/缺省解释与 `outcome.result` bytes-only 用途是 **fixture-local**，不是 Z1b 合同重裁。省略 `locator` 的样本只表示 fixture 内空 opaque locator；owner 若要求 locator 存在且非空，相关样本必须重开或重生成。根对象封闭；未知根字段由 schema validation 拒绝。格式层 canonical decode、schema-aware projection、schema validation 在实现中分开。

## M1 后协调者抽验修正（2026-12-04）

协调者抽验发现 M1 初版 CBOR profile 把普通正整数也写成 `2^53-1` 上限，而 Rust/Swift CBOR format-layer 实际按 major type 0 接受并 roundtrip 完整 uint64。现按事实修正：

- CBOR format-layer 非负整数原生覆盖完整 uint64；
- JSON format-layer number token 只覆盖精确普通整数域 `[-(2^53-1), 2^53-1]`（含端点）；
- 完整 uint64 只能出现在 schema 显式声明的 uint64 投影路径（当前 envelope fixture 的 `/generation`）；
- 负整数超出 `-(2^53-1)` 仍是本 spike profile 的显式禁止值域，**不是 CBOR 无能力**；
- 该差异是候选能力/输入域证据维度，不是实现漂移；实现不被人为降级。

## 语料与证据文件

M1、M2、M3 数据相互独立；M2 不覆盖、不回写 M1 corpus；golden vector 不由实现输出回写：

| 文件 | 用途 |
|---|---|
| `vectors/m1-corpus.json` | M1 固定语料；positive expected bytes 是预固定输入，runner 只读、不回写 |
| `vectors/m2-corpus.json` | M2 固定反例语料；除已归档 erratum 外，expected bytes/expected rejection 在最终矩阵执行前固定且未由实现回写，每条带 RFC/profile/手工推导来源 |
| `../contracts/envelope/golden-vectors-v0.json` | M3 固定 golden vector 首版合同数据 |
| `evidence/m1-matrix.json` | M1 四组合实现矩阵与 hex/SHA-256 导出 |
| `evidence/m2-bit-consistency-matrix.md` / `.json` | 同一逻辑/wire 输入下 Rust 与 Swift 是否 bit-wise 同意，或是否同类受控拒绝 |
| `evidence/m2-spec-conformance-matrix.md` / `.json` | 每个实现是否匹配预固定 expected bytes/expected rejection |
| `evidence/m2-drift-register.md` | 跨语言漂移、规范符合性漂移、候选能力/显式值域差异与 erratum 登记 |
| `evidence/m2-run1-corpus-erratum-evidence.json` | M2 首轮 corpus erratum 的修复前事实存档 |
| `evidence/m3-golden-vector-checks.json` | M3 Rust/Swift golden encode/digest/decode 检查证据 |
| `evidence/swift-embedded-compile.txt` | Swift codec core Embedded/wasm 编译 attempt 原始证据 |

## M2/M3 状态与四态统计

当前最终实跑关键行：

```text
Z2 M2: running 32 logical and 83 wire adversarial cases
Z2 M2: bit matrix fail=0/missing=0/not-applicable=83/pass=147; spec matrix fail=0/missing=0/not-applicable=166/pass=294
Z2 M3: 4 golden vectors pass; evidence written to v26/z2/evidence/m3-golden-vector-checks.json
RESULT PASS
```

解释：

- bit-consistency 矩阵总计 230 格：`pass=147`、`fail=0`、`not-applicable=83`、`missing=0`；
- spec-conformance 矩阵总计 460 格：`pass=294`、`fail=0`、`not-applicable=166`、`missing=0`；
- `not-applicable` 不是空洞：83 个 wire case 各自只针对一种 codec，因此另一 codec 的 bit/spec 格不适用；每个此类格子都带非空原因；
- fail=0 是本次证据结果，不是 runner 的通过定义；
- 首轮 M2 曾出现一个 corpus annotation erratum：`m2-json-schema-generation-negative` 的 JSON expected rejection 误写为 `schema-generation-shape`。两实现一致给出 `schema-projection-generation`。按 profile 分层，number at `/generation` 先违反 projection shape，再轮到 schema validation，因此修正的是语料标注而非实现；修复前事实保留在 `evidence/m2-run1-corpus-erratum-evidence.json` 与 `vectors/m2-corpus.json` 的 `errata` 中。

M2 覆盖：CBOR half/single/double `-0.0`、NaN、±Inf、次正规；JSON 小数/指数/`-0`/NaN/Infinity/非 JSON token；整数宽度 `0/23/24/255/256/65535/65536/2^32-1/2^32/2^53-1/2^53/2^64-1`；`/generation` 与未声明路径差异；负整数边界与显式禁止；NFC/NFD 保真；non-BMP key 的 JCS UTF-16 ordering 与 CBOR full-key-encoding ordering；RFC 8785 §3.2.3 排序样本精确子集；重复 key；混合 array/object 深度 32/33；base64url 空/1/2/3 字节尾位、padding、非 alphabet、非零 tail bits；CBOR native bytes；未知/缺失 envelope 字段、错误 null 语义、outcome 零/多 variant、digest 大写/长度错误；六个必填根字段缺失样本；`/step_index` uint32 上限/越界；未声明路径 bytes 不得被 JSON 猜测投影。

## 体积与成本数字纪律

只允许引用 M2 固定样本 byte length，并必须附样本形状；不得外推。固定样本均为六根字段 envelope、digest hex text/64、最小 `input_ref` 或 fixture-local locator、单一 outcome variant：

| 样本形状 | CBOR bytes | canonical JSON bytes |
|---|---:|---:|
| `generation=2^64-1` | 230 | 271 |
| `generation=2^53` | 230 | 267 |
| `outcome.result=ff1041`（3 bytes） | 227 | 256 |
| `outcome.result=empty bytes` | 224 | 252 |
| `step_index=2^32-1` | 226 | 261 |

编解码成本是 **not-applicable**：本 spike 未做隔离 benchmark，CLI/process overhead 未隔离；这不是 missing，不得外推吞吐或 latency。

## harness 形态

```text
v26/z2/
├── profiles/                       # 两个候选 profile + fixture schema
├── vectors/m1-corpus.json          # M1 固定语料
├── vectors/m2-corpus.json          # M2 固定反例语料（独立文件）
├── rust/main.rs                    # 单文件 Rust stdlib-only codec CLI
├── swift/CodecCore.swift           # Swift codec core：仅标准库，无 import Foundation
├── swift/main.swift                # Swift host CLI：仅用 Foundation 做 argv/file IO
├── run_checks.py                   # 正式 M1+M2+M3 runner
├── evidence/                       # 实跑导出的矩阵、drift register、golden 与 Swift 编译证据
└── build/                          # 本目录构建缓存（gitignore）
```

golden 合同数据在 `v26/contracts/envelope/golden-vectors-v0.json`；裁决文档在 `v26/designs/envelope-format-decision-v1.md`；closeout 在 `docs/reviews/`。

Rust 与 Swift CLI 都支持：

```text
<binary> encode  <cbor|json> <format|envelope> <input.z2m> <output.bin>
<binary> decode  <cbor|json> <format|envelope> <input.bin>  <output.z2m>
```

受控拒绝退出码为 2 且 stderr 以 `REJECT ` 开头；参数/IO/实现错误不得被算作候选拒绝证据。`Z2M1` 是 harness-internal typed model transport，只用于 Python runner 与两个 CLI 传递逻辑值；**它不是 envelope wire format，也不是第三候选格式**。

实现边界：strict decode 可以先做语法/结构解析，再通过 canonical re-encode 与输入全字节比较来统一拒绝非 canonical key 序、非最短宽度、多余空白或等价转义；重复 key 可在解析期间提前拒绝。拒绝发生的具体时机与诊断字符串不是合同，M2 比较的是语料预固定的语义 rejection class。JSON 投影路径在本里程碑硬编码为 `z2-envelope-fixture-v1` 的 `/generation` 与 `/outcome/result` 两条，不能外推为通用 schema 语言。

## runner 实际检查

1. 核对 `v26/toolchain-lock.toml` 的 Rust/Swift/python_uv 键：Rust 1.96.0、Apple Swift 6.3.2、wasm SDK 行、OSS swiftc 缺席事实、Python/uv 输出；
2. 静态检查 M1/M2 corpus 版本、case id 唯一性、逐条 source annotation、固定 expected bytes/expected rejection class，以及 profile 文档关键规则；当前 fixed-wire hex 与 baseline pinning 校验存在 Oracle review 登记的空转/缺口，见下文 OPEN_HARNESS；
3. 检查 Rust 未使用外部 codec crate、`CodecCore.swift` 无 `import Foundation`、Foundation 隔离在 host CLI；
4. 用 `rustup run 1.96.0 rustc --edition=2021 -O` 编译 Rust，用 `swiftc -O` 编译 Swift host codec；
5. M1 positive cases：四组合 encode 字节必须等于固定 expected bytes，decode 后逻辑值必须 roundtrip，Rust/Swift 同 codec 字节必须一致；
6. M1 negative wire/model cases：两语言必须受控拒绝；
7. M2 logical cases：按每个 codec 的预固定 expected outcome 执行 encode；accept 时比对固定 bytes 并做 decode 逻辑 roundtrip，reject 时比对语义 rejection class；rejection class 提取方式仍有 OPEN_HARNESS 限制；
8. M2 wire cases：对原始 wire bytes 执行 strict decode，逐实现比对预固定 rejection class；rejection class 提取方式仍有 OPEN_HARNESS 限制；
9. 分别生成 bit-consistency 与 spec-conformance 的 Markdown + JSON 矩阵；四态为 `pass` / `fail` / `not-applicable` / `missing`，出现行列结构错误、missing 或 fail/not-applicable 空根因时 runner 非零；
10. 生成 `evidence/m2-drift-register.md`，登记跨语言漂移、spec-conformance 漂移、候选能力/显式值域差异、corpus erratum 与修复记录；
11. 加载 `v26/contracts/envelope/golden-vectors-v0.json`：Rust 与 Swift 两个 host 进程按同一 profile 分别 encode 每个 logical model，字节与 SHA-256 必须等于合同数据，且 decode 回相同逻辑值；证据写入 `evidence/m3-golden-vector-checks.json`；
12. 用同一份 `swift/CodecCore.swift` 按 Z0 锁定命令形态尝试 Embedded wasm `-c` 编译，并把命令、退出码、stdout/stderr、OSS swiftc 缺席与解释写入 `evidence/swift-embedded-compile.txt`；
13. 结束前核对 `uv.lock` digest 未变化。

## Oracle review 后登记的 harness hardening 缺口（2026-12-04）

2026-12-04 Oracle 审核结论为 `accept-with-required-changes`、无 blocker。文档层问题已在本次修订中处理；以下 runner/codec 问题仍是 **OPEN_HARNESS**，本节记录为未修复事实，不得把它们当作已通过项：

1. `run_checks.py` 的 fixed-wire 静态检查使用 `bytes.fromhex(... ) is not None` 形态，空字符串可被误当作合法 hex；语料条数、matrix 统计数、corpus/golden digest 也未作为冻结 baseline 断言。
2. `RESULT PASS` 按 Z2 spike 口径只表示 evidence protocol 完整、矩阵填满且根因非空；它不表示未来任何运行必然 `fail=0`。本次最终事实确实为 `fail=0`，但消费者必须读取四态统计。后续 runner 应改成更明确的 `PASS_EVIDENCE_CLEAN` / `PASS_WITH_FAIL_CELLS` 类输出，而不是把有效 drift 证据强行变成 gate failure。
3. rejection class 目前从完整 stderr 做有序子串分类，且部分 Rust 错误 detail 会回显输入 key/text。已确认未知根字段 `duplicate-key` 可使 Rust 被误分类为 `duplicate-key`，而 Swift 为 `schema-unknown-root-field`。
4. 已确认若干未入 corpus 的双语 rejection-class 顺序差异：`"0a"` generation、超长 decimal+alpha、40 位 JSON integer、孤立 surrogate 后 EOF。两侧都是受控拒绝，未发现 accept/bytes 分叉，但 rejection class 不一致；需要统一校验顺序、结构化 stderr class，并把这些案例补入 corpus。
5. 尚未加入 RFC 8949 Appendix A 或完整 RFC 8785 §3.2.3 外部样本；当前双语一致性是同设计双语言移植证据，不是第三方 oracle 证据。runner stdout 仍沿用 `independent Rust/Swift encode-decode` 措辞，后续修 runner 时应改成双进程/同设计表述。

这些缺口不推翻本次已观测的 canonical bytes、golden digest 或 CBOR 裁决方向，但在修复前不得把 harness 描述为已完成 contract-grade hardening。对应 deviation ledger 条目为 DEV-Z2-16 及以后。

## Swift 证据口径（喂给 D1）

- Swift codec core 只使用 Swift 标准库类型与值语义数组；**没有** `import Foundation`。
- host CLI `swift/main.swift` 使用 Foundation 的 `Data`/`URL`/`FileHandle` 做文件与 stderr IO；这部分与 codec core 分文件隔离，不参与 Embedded 编译探针。
- 当前 `v26/toolchain-lock.toml` 记录的是 Apple Swift 6.3.2 + swift-6.3.2-RELEASE wasm SDK 0.0.1 + `/tmp/swift-oss-6.3.2/usr/bin/swiftc` 缺席。Z0 已登记 Apple fork swiftc 不能读取 OSS swiftmodule。
- 本 spike 对实际 `CodecCore.swift` 执行 Embedded/wasm compile attempt。当前结果是 **environmental fail evidence**：locked Apple/OSS swiftmodule 版本错配阻止编译，因此 codec core 的 Embedded/wasm 兼容性未获证明（也未证伪）。runner 会先落盘本次 attempt 再核对锁定失败形态，避免工具链变化时留下 stale evidence。历史 `v26/spikes/swift-embedded-component/component-swift.wasm` 不是本 codec 的证据，本 harness 不使用它填充该格。
- host macOS 四组合、M2 host 矩阵与 M3 golden vector pass 只证明 host 侧参考实现可实现，不证明 Embedded/wasm 可编译；M3 不升级该结论。

## 明确非目标

- 不把 Z2 spike 裁决当作 Z1b 合同升版或 owner 签认；
- 不冻结 `input_ref.locator` 与 outcome payload 的业务语义；
- 不测量/外推性能；体积只允许引用上述固定样本事实；
- 不修改 Z0/Z1a/Z1b/Z5 合同、`v26/contracts/schema/`、roadmap、上游设计稿、`pyproject.toml`、`uv.lock` 或生产路径；
- 不提交、不暂存、不推送。
