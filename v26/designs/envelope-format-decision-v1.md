# v26-Z2 envelope 序列化格式裁决：`envelope-format-decision-v1`

日期：2026-12-04  
状态：**Z2 spike 裁决文档与证据冻结；不是 Z1b 合同升版，不是 owner 最终签认**  
裁决候选：`pgagent-envelope-cbor-v1` / deterministic CBOR  
落选候选：`pgagent-envelope-json-v1` / 受限 RFC 8785 canonical JSON  
混合候选：**not-applicable / 未进入对照**（不是 missing）

## 1. 裁决

选择 **CBOR candidate `pgagent-envelope-cbor-v1`** 作为 envelope/outcome 物理编码方向的 Z2 spike 裁决。

裁决理由是基于 M1/M2 证据，而非格式偏好：

1. CBOR major type 0 原生覆盖完整非负 uint64；canonical JSON 的 number token 在本 profile 中只覆盖精确普通整数域，完整 uint64 必须依赖 schema 显式十进制字符串投影。
2. CBOR major type 2 原生承载 bytes；canonical JSON 只能在 schema 显式声明路径使用 base64url no-padding 投影，未声明路径不得猜测。
3. RFC 8949 preferred serialization + core deterministic encoding 提供了可字节级证伪的 canonical 规则；M1/M2 中 Rust 与 Swift 对同一输入 bit-wise 一致。
4. M2 bit-consistency 矩阵 `pass=147 / fail=0 / not-applicable=83 / missing=0`；spec-conformance 矩阵 `pass=294 / fail=0 / not-applicable=166 / missing=0`。
5. M3 golden vector 首版 4/4 由 Rust 与 Swift 两个 host 进程按同一 profile 分别 encode，得到相同 canonical bytes 与 SHA-256 digest，并 decode 回相同逻辑值；这证明双语言移植一致，不宣称两个独立设计实现。

canonical JSON **不是实现失败**：它的 Rust/Swift host 实现在同一 corpus 下也通过了 bit/spec conformance。它落选是因为 envelope 场景原生需要完整 uint64 与 bytes，而 JSON 只能在 schema 投影点承载它们；这增加了 schema/编码耦合、演进成本与误投影风险。JSON 的可调试性、文本 inspectability、浏览器/JS 生态亲和性是真实优势，本文不得把它写成“JSON 不可用”。

混合候选未进入对照：profile 阶段没有提出既必要又有收益、且精确定义逻辑模型/物理编码/canonical 化规则来源的混合候选；因此它是 **not-applicable/未进入**，不是 missing，也不是被隐藏的反例。

## 2. 证据边界

本裁决只覆盖 Z2 spike 的证据范围：

- profile：`v26/z2/profiles/cbor-profile-v1.md`、`v26/z2/profiles/json-profile-v1.md`；
- fixture schema：`z2-envelope-fixture-v1`，保留 Z1b §7 六个根字段形状，但 `input_ref.locator` 拼写/缺省解释与 outcome payload 内部形状是 **fixture-local**，不是 Z1b 逻辑合同重裁；部分样本省略 `locator` 时只在 fixture 内表示空 opaque locator，是否允许空/缺省 locator 仍待合同升版裁决；
- 实现：Rust 1.96.0 单文件 stdlib-only codec、Apple Swift 6.3.2 stdlib-only codec core + host CLI；
- 环境：host macOS；没有联网、安装、外部 codec crate 或真实 provider；
- golden 数据：`v26/contracts/envelope/golden-vectors-v0.json`；
- 未覆盖：生产路径、合同升版、owner 签认、JS-TS/Python 实跑、Embedded/wasm 可编译性证明、性能 benchmark。

## 3. 维度矩阵

| 维度 | CBOR `pgagent-envelope-cbor-v1` | canonical JSON `pgagent-envelope-json-v1` | 证据/结论 |
|---|---|---|---|
| canonical 唯一性 | RFC 8949 shortest width + core deterministic encoding；map key 按完整 deterministic key encoding 排序；M1/M2 固定字节全过 | RFC 8785/JCS UTF-16 key order + restricted profile；M1/M2 固定字节也全过 | 两者都可 canonical；CBOR 规则更直接落在二进制值域 |
| 完整 uint64 | major type 0 原生覆盖 `0..2^64-1` | number token 只到精确普通整数域；完整 uint64 仅能经 `/generation` 十进制字符串投影 | CBOR 优势；M2 `generation` 与 undeclared path 对照实测 |
| bytes | major type 2 原生承载 | 仅能经 `/outcome/result` base64url no-padding 投影；未声明路径拒绝 | CBOR 优势；M2 bytes/tail-bit/projection 反例实测 |
| 多语言可实现性 | Rust/Swift 实测 bit/spec 一致。Python/JS-TS 的原则性能力与风险见 §3.2；均未实跑，不能宣称已验证 | Rust/Swift 实测 bit/spec 一致。Python/JS-TS 的原则性能力与风险见 §3.2；均未实跑，不能宣称已验证 | host 双语证据两者均 pass；CBOR 少一层投影语义 |
| 确定性可证伪性 | strict decode 后 canonical re-encode byte compare；非最短宽度、key order、尾随字节、tag/float/indefinite 都可反例攻击 | strict parse 后 canonical re-encode byte compare；空白、转义、key order、BOM、浮点 token 都可反例攻击 | 两者可证伪；CBOR 攻击面更集中，JSON 文本等价形式更多 |
| 体积参考 | 固定 fixture 样本见下表；只作样本事实 | 同样本通常更长，主要因十进制字符串/base64url/JSON 标点 | 不是普遍压缩率结论；禁止外推 |
| 编解码成本 | **not-applicable**：未做隔离 benchmark，CLI/process overhead 未隔离 | 同左 | 不是 missing；本里程碑明确不测性能 |
| schema 演进 | 封闭 schema + 显式版本；新增字段/改投影/改 canonical 规则必须升版 | 同样封闭 schema，但投影路径本身是额外耦合点 | CBOR 演进负担较小；JSON 投影变化更易影响物理语义 |
| 可调试性 | 二进制不如文本直观，需要工具解码/hex  inspect | 文本可读、浏览器/JS 生态友好，是明确优势 | JSON 优势如实保留；不足以抵消 envelope uint64/bytes 投影成本 |
| Swift Embedded/wasm 风险 | codec core 无 Foundation；host pass 不代表 Embedded/wasm。当前 compile attempt 被 locked Apple/OSS swiftmodule mismatch 环境阻断，兼容性未证明 | 同一 codec core 风险相同 | 两者都未证明 Embedded/wasm；不是 CBOR 额外优势 |

### 3.1 固定样本体积事实（禁止外推）

样本形状均为 fixture envelope 六根字段、digest hex text/64、最小 `input_ref` 或 fixture-local locator、单一 outcome variant；数值来自 M2 固定 expected bytes：

| 样本形状 | CBOR bytes | canonical JSON bytes |
|---|---:|---:|
| `generation=2^64-1` | 230 | 271 |
| `generation=2^53` | 230 | 267 |
| `outcome.result=ff1041`（3 bytes） | 227 | 256 |
| `outcome.result=empty bytes` | 224 | 252 |
| `step_index=2^32-1` | 226 | 261 |

这些数字只描述上述 fixture 样本。它们不是压缩率、吞吐或编解码 latency 结论。

### 3.2 Python 与 JS/TS 可实现性边界（未实跑）

以下只是原则性可实现性判断，不是已验证结论：本 spike 没有实跑 Python、JavaScript 或 TypeScript codec，也没有把它们纳入矩阵。

- **Python**：arbitrary-precision `int`、原生 `bytes`、Unicode scalar string 在原则上适合承载本受限 CBOR 子集的完整 uint64、bytes 与精确 scalar sequence；但 Python stdlib 没有 CBOR codec，因此未来实现必须新增受控实现/依赖与固定 vectors gate，不能由本 spike 推断完成。
- **JS/TS**：保完整 uint64 必须使用 `BigInt` 或等价显式表示，普通 JSON `number` 不够；bytes 需要 `Uint8Array` 或等价显式字节编码，不能用 JSON 字符串随意猜测；canonical JSON 的 UTF-16 code-unit key ordering、拒绝孤立 surrogate、以及 JS 字符串内部表示与 Unicode scalar sequence 的边界都必须专门实现和反例测试。
- 两者在本里程碑均为 **not-applicable/未实跑**。任何未来“多语言已实现”的结论都必须来自新增真实 codec、固定 vectors 与拒绝矩阵证据，而不得引用本 spike 作为完成证明。
- Swift Embedded/wasm 仍按 §3 的环境证据处理：兼容性未证明，host pass 不升级该结论。

## 4. `pgagent-envelope-cbor-v1` canonical 化规则全集

1. 使用 RFC 8949 preferred serialization：所有 integer/length 采用最短宽度。
2. 使用 definite length；indefinite-length bytes/text/array/map 全部禁止。
3. map key 必须是 text；重复 key 拒绝。
4. map key 按该 key 的**完整 deterministic CBOR encoding** 的 unsigned byte lexicographic order 排序；排序键包含 major-type/length 头，不是裸 UTF-8 memcmp。
5. text 必须是严格 UTF-8 编码的 Unicode scalar sequence；拒绝 overlong、非法 continuation、surrogate、非 scalar；不做 NFC/NFD 或兼容性规范化，NFC/NFD 是不同逻辑字符串。
6. 容器深度帽为 32；根容器计第 1 层，33 拒绝；标量自身不增加容器深度。
7. decoder 必须完整消费输入；截断与尾随字节拒绝。
8. strict decode 可 parse 后 canonical re-encode 并与输入全字节比较；任何非 canonical bytes 拒绝。
9. digest/hash/fingerprint 字段仍保持 Z1b v0-draft 的 lowercase hex SHA-256 text/64，不得擅自改为 binary。
10. schema-aware validation 与格式层分离；未知字段不是 CBOR 语法错误，而是封闭 schema validation 错误。

## 5. 明确禁止值域

以下都不是合法 envelope 输入域；不得静默规范化：

- 全部浮点：half/single/double，含 `-0.0`、NaN、±Inf、次正规值以及恰好为整数的浮点项；
- 所有 CBOR tags，包括 bignum/date/time 等；
- `undefined` 与除 false/true/null 外的 simple value；
- indefinite-length item；
- 非文本 map key；
- 深度 33+；
- 负整数低于 `-(2^53-1)`；这是本 spike profile 的保守禁止值域，**不是 CBOR major type 1 无能力**；
- 超出 schema 语义的整数，例如 `step_index > 2^32-1`；
- schema 未声明/未知字段；
- digest 非 lowercase hex SHA-256 text/64；
- outcome 零个、多个或未知 variant。

浮点禁止与上游 pgwasm “canonical 化必填：无浮点模糊、NaN 规范化”的关系必须按层次理解：本裁决是在 **envelope 结构化值域** 中排除浮点，因此不存在需要 canonical 化的 envelope NaN 值；这解决的是序列化域的浮点歧义。它不取代引擎/guest 执行层的 NaN 规范化，也不保证 `result` opaque bytes 内部若含浮点位模式时已经规范化。`next`/`done`/result payload 的真实业务形状仍待后续合同；若未来 structured payload 必须承载浮点、NaN、`-0.0` 或十进制/二进制浮点语义，本裁决必须重开，而不是把浮点静默加入本 profile。

## 6. 封闭 schema、未知字段与版本演进

1. envelope root 是封闭 schema：只承认当前合同版本声明的字段；未知字段必须拒绝，禁止静默忽略。
2. 每个 artifact 必须显式选择 profile/schema 版本；禁止格式猜测、sniffing 或“兼容模式”暗中改变解释。当前 Z1b 六字段 envelope 没有 in-band profile id 承载位，因此本 spike 的样本只能依赖带外 artifact/合同上下文关联 `pgagent-envelope-cbor-v1`；后续合同升版必须明确版本绑定机制（带外 metadata、receipt/artifact 坐标，或显式版本化 wrapper），否则不得把该规则视为已经在生产路径闭合。
3. 新增字段、删除字段、改变 null 语义、改变投影路径、改变 canonical 规则、改变 digest 物理表示，都必须合同升版。
4. 若未来需要 extensibility，必须设计成显式版本化扩展点，而不是依赖未知字段透传。
5. `input_ref.locator` 与 outcome payload 的内部业务形状不得由本裁决冻结；当前只冻结 Z2 fixture 的物理编码证据。

## 7. Golden vector 首版

合同数据：`v26/contracts/envelope/golden-vectors-v0.json`  
文件 SHA-256：`48e40ca10d6322ade8564228e84e5494998c1668aab4b8f978584a4683fabe66`（2026-12-04 Oracle review 后元数据修订版）  
digest 算法：SHA-256 over canonical physical CBOR bytes，输出 lowercase hex text/64。这里的输入是**完整六字段 fixture envelope** 的 canonical bytes；这些 digest 不是 outcome-only digest，也不是 Z1b `output_hash` golden vector。

| id | byte length | SHA-256 |
|---|---:|---|
| `gv-null-generation-done` | 222 | `fd06576df3194746e9b0822e93d3890298315756ecffaa33b3a8d3a3b036c880` |
| `gv-uint64-max-generation-done` | 272 | `688826a558376ea26f8932f5ab1bdb47f3855f6d2d4565a821369e7c59f21038` |
| `gv-bytes-result` | 265 | `7362673cda6512bd6e1a731b0db3e9e29f60c53e7f9cc1cb8573b408a1b67f21` |
| `gv-step-index-u32max-manifest-null` | 161 | `bfca7796ab167be94ad31ca549125088be23cf3798342559d72febb4935f7487` |

M3 runner 已用 Rust 与 Swift 两个 host 进程按同一 profile 分别 encode 每个 logical model：二者 bytes/digest 一致且等于合同数据，并 decode 回相同逻辑值。该证据说明双语言移植一致；它不是第三方 RFC oracle，也不宣称两个独立设计实现。证据：`v26/z2/evidence/m3-golden-vector-checks.json`。

证据冻结口径需要精确理解：除已登记的 CBOR 整数域协调者修正与 `m2-json-schema-generation-negative` corpus annotation erratum 外，M2 expected bytes/rejections 在最终矩阵执行前固定，implementation output 未回写 corpus。上述两处都是事后披露并归档的 correction/erratum；因此任何“写 codec 前全部冻结”的简化说法都不准确。golden vector 也未使用 RFC 8949 Appendix A 或 RFC 8785 完整外部样本作为第三方 oracle；这些是后续可加强的证据，不是本 spike 已完成的证据。

## 8. Downstream 边界：`output_hash` 与 C6

Z2 裁决为 Z1b `output_hash` 提供了候选 canonical physical bytes/digest 规则：后续合同升版可以承诺 `output_hash` 是 canonical CBOR outcome/typed-error bytes 的 SHA-256，并保持 lowercase hex text/64 的现有物理表示。这里说的是**可引用的候选规则**，不是已完成合同。

本 spike 只冻结 envelope/golden fixture 的物理 bytes 与 digest；它没有裁决 typed-error schema，也没有冻结 outcome payload 业务语义。因此不得声称 Z1b `output_hash` 合同已经完成，也不得把 fixture-local locator/payload 解释为业务合同。特别是：golden vector 文件中的 `sha256` 覆盖完整六字段 fixture envelope，不是 outcome-only bytes 的 digest，也不是 typed-error bytes 的 digest；C6 不得把它们直接当作 `output_hash` 测试向量。

golden vectors 可供 C6 引用固定物理 bytes/digest 作为序列化证据；C6 引用时必须保留上述 fixture-local 边界，不能把 `input_ref.locator` 拼写、省略 `locator` 的 fixture-local 空 locator 解释，或 outcome payload 内部形状当作已冻结的 Z1b 业务语义。

`output_hash` 的合同升版还必须同时定义 hash domain 与 profile/schema 版本绑定方式。当前六字段 envelope 无 in-band profile id，Z1b receipt 字段也没有独立 envelope profile id 承载位；是把版本绑定放在带外 artifact/contract metadata、receipt 坐标，还是引入显式版本化 wrapper，属于后续合同升版必须裁决的事项。owner 签认完成前，roadmap 中“golden vector 冻结解除 C6 前置”只能理解为已有候选证据，不能理解成最终合同前置已经完全闭合。

## 9. 失败重审条款

出现任一情况时，本裁决必须重审，不得继续沿用：

1. Swift Embedded/wasm 被证据证不可行，或工具链证据变化使当前 environmental-fail 结论失效；
2. D1 语言路线证据反转，导致 Swift/wasm 对 CBOR codec 的部署前提改变；
3. 未来 payload 必须承载浮点、NaN/-0.0 语义、超出保守域的更大负整数，或 Unicode 语义等价规范化；
4. CBOR 规范解释、RFC 8949 deterministic encoding 或双语实现之间发现漂移；
5. owner 不接受 digest/hash/fingerprint 继续保持 lowercase hex SHA-256 text/64；
6. 封闭 schema 的未知字段演进需求出现，且需要显式扩展点而非拒绝；
7. fixture-local payload 需要上升为业务合同，导致当前 golden vector 的语义边界不足；
8. 合同升版评审或 owner 签认拒绝本 spike 裁决；
9. 合同升版无法定义清楚的 profile/schema 版本绑定或 `output_hash` hash domain；
10. owner 判定 `input_ref` 必须具备非空 opaque locator，使当前省略 `locator` 的 fixture 样本不再代表合法逻辑形状。

## 10. 状态声明

本文是 Z2 spike 的裁决文档与证据冻结，已按 2026-12-04 Oracle review 修正文档边界与过度措辞。按 roadmap §9，后续仍需合同升版 PR、roadmap 受影响 plan 标注与 owner 签认。本文**没有**修改 Z1b `logical-schemas-v0.md`、没有修改既有 `v26/contracts/schema/`、没有冻结 payload 业务语义、没有把 spike harness 变成生产实现。Oracle review 暴露的 runner 静态校验与 rejection-class 结构化/双语一致性问题属于 harness hardening，已在 deviation ledger 登记为 OPEN；本文不把它们伪装成已修复。
