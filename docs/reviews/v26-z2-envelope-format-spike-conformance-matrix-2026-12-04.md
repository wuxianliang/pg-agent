# v26-Z2 envelope 序列化格式 spike — conformance matrix

更新：2026-12-04。实施范围：`v26/z2/`、`v26/contracts/envelope/golden-vectors-v0.json`、`v26/designs/envelope-format-decision-v1.md`。状态：Z2 spike 证据冻结，文档边界已按 Oracle review 修订；**不是 Z1b 合同升版或 owner 签认**，runner/codec hardening 仍有 OPEN 项。

正式 gate：

```bash
uv run --frozen python v26/z2/run_checks.py
```

2026-12-04 Oracle review 后文档修订版复跑 **exit 0**；stdout 末行 `RESULT PASS`。同一入口一次性运行 M1、M2、M3 与 Swift Embedded/wasm compile evidence attempt。按 Z2 spike 口径，`RESULT PASS` 表示 evidence protocol 完整；是否 zero-drift 必须读四态统计，本次最终统计仍为 fail=0。

| 合同/协调者要求 | 实现与当次证据 | 结果 |
|---|---|---|
| M1 固定 profile + 四组合 host codec | `cbor-profile-v1.md`、`json-profile-v1.md`、`fixture-schema-v1.md`；Rust/Swift × CBOR/JSON 四组合编译并运行 | PASS |
| M1 positive fixed bytes / logical roundtrip / controlled reject | 8 positive、30 negative-wire、9 negative-model；expected bytes 不回写 | PASS |
| M1 整数域修正成文 | CBOR 非负整数原生完整 uint64；JSON number 仅精确普通整数域；完整 uint64 只能经 schema 投影 `/generation`；低负整数是保守禁止而非 CBOR 无能力 | PASS |
| M2 独立 corpus 冻结与 erratum 透明性 | `vectors/m2-corpus.json` 32 logical + 83 wire；除已归档 erratum 外，expected bytes/rejection 在最终矩阵执行前固定并带 RFC/profile/手工推导来源；SHA-256 `3022392ab8f509aa94b2e32d3bef6b7ab66e831f64c6df989aeb7e79242a4077`（仅 status 元数据澄清后） | PASS_WITH_DISCLOSED_ERRATUM |
| M2 浮点反例 | CBOR half/single/double `-0.0`、NaN、±Inf、次正规拒绝；JSON 小数、指数、`-0`、NaN/Infinity/非法 token 拒绝 | PASS |
| M2 整数边界 | 覆盖 `0/23/24/255/256/65535/65536/2^32-1/2^32/2^53-1/2^53/2^64-1`、负整数边界、uint64 溢出/bignum/tag、`/generation` 与 undeclared path 差异 | PASS |
| M2 Unicode/key order | NFC/NFD 不合并；非 BMP key 区分 JCS UTF-16 ordering 与 CBOR full-key-encoding ordering；RFC 8785 §3.2.3 精确子集；重复 key、孤立 surrogate、非法 UTF-8 拒绝 | PASS |
| M2 depth/bytes/schema | 混合深度 32 pass/33 reject；base64url 空、1/2/3 字节、padding、非 alphabet、非零 tail bits；未知/缺失字段、错误 null、outcome 零/多 variant、digest 形状、`step_index` 边界 | PASS |
| bit-consistency matrix 独立成文 | `v26/z2/evidence/m2-bit-consistency-matrix.md/json`；四态 `pass=147 / fail=0 / not-applicable=83 / missing=0` | PASS |
| spec-conformance matrix 独立成文 | `v26/z2/evidence/m2-spec-conformance-matrix.md/json`；四态 `pass=294 / fail=0 / not-applicable=166 / missing=0` | PASS |
| 矩阵填满且无空根因 | runner 严格矩形校验；`missing=0`；所有 `not-applicable` 均为单 codec wire case 的另一 codec 空格并有非空原因 | PASS |
| drift register | `v26/z2/evidence/m2-drift-register.md` 登记首轮 corpus erratum、review 后 harness 修复、值域禁止/候选能力差异；无未解释漂移 | PASS |
| M3 裁决成文 | `v26/designs/envelope-format-decision-v1.md`；选择 `pgagent-envelope-cbor-v1`，含证据边界、维度矩阵、canonical 全集、禁止值域、封闭 schema/演进、失败重审条款 | PASS |
| golden vector 首版合同数据 | `v26/contracts/envelope/golden-vectors-v0.json`；4 个固定样本覆盖 null generation/done、uint64 max、bytes result、`step_index=2^32-1`/`manifest_digest=null` 形状；Oracle review 后元数据修订版文件 SHA-256 `48e40ca10d6322ade8564228e84e5494998c1668aab4b8f978584a4683fabe66`；digest 覆盖完整 envelope，不是 `output_hash` 向量 | PASS_DRAFT_PENDING_OWNER |
| golden vector Rust/Swift 双进程验证 | `v26/z2/evidence/m3-golden-vector-checks.json`；4/4 双语言 host 进程按同一 profile encode bytes/digest 等于合同数据并 decode roundtrip；不宣称独立设计实现/第三方 oracle | PASS |
| Swift Embedded/wasm 证据诚实 | `v26/z2/evidence/swift-embedded-compile.txt`：真实 compile attempt exit 1，`fail-environmental`；locked Apple/OSS swiftmodule mismatch；兼容性未证明也未证伪 | RECORDED |
| 体积数字纪律 | 只引用 M2 固定样本 byte length 并附形状；`ff1041` 标签已按 3-byte 样本修正；未做计时外推；编解码成本标 `not-applicable`，CLI/process overhead 未隔离 | PASS |
| Oracle review 2026-12-04 | verdict `accept-with-required-changes`、无 blocker；文档层 digest/output_hash、NaN 张力、empty locator、provenance 与体积标签已修订 | RECORDED |
| runner/codec hardening | fixed-wire 空 hex 静态检查、未 pin counts/digests、stderr 子串分类/输入回显、若干双语 rejection-class 顺序差异仍未修复；详见 deviation ledger DEV-Z2-16..18 | OPEN_HARNESS |
| SQL_LOAD_ORDER | Z2 是 spike/合同向量，不注册进 v8 `SQL_LOAD_ORDER` | N/A |

## Golden vector digest 表

digest 均为 SHA-256 over canonical physical CBOR bytes，lowercase hex text/64；digest 输入是完整六字段 fixture envelope，不是 outcome-only bytes、typed-error bytes 或 Z1b `output_hash` 向量。

| id | byte length | SHA-256 |
|---|---:|---|
| `gv-null-generation-done` | 222 | `fd06576df3194746e9b0822e93d3890298315756ecffaa33b3a8d3a3b036c880` |
| `gv-uint64-max-generation-done` | 272 | `688826a558376ea26f8932f5ab1bdb47f3855f6d2d4565a821369e7c59f21038` |
| `gv-bytes-result` | 265 | `7362673cda6512bd6e1a731b0db3e9e29f60c53e7f9cc1cb8573b408a1b67f21` |
| `gv-step-index-u32max-manifest-null` | 161 | `bfca7796ab167be94ad31ca549125088be23cf3798342559d72febb4935f7487` |

## 停止条件

未触发。就已冻结 M2 corpus 而言，无跨语言 accept/bytes/spec-conformance fail、无 missing/空根因；唯一环境阻断是 Swift Embedded/wasm compile attempt 的 `fail-environmental`，已被设计为证据而非隐藏失败，且不构成 host codec gate fail。Oracle review 后确认的 rejection-class 顺序/分类缺口属于 corpus 外 harness hardening OPEN 项：两侧均受控拒绝，未观察到 canonical accept bytes 分叉，但必须在后续修复并补入 corpus，不能用本节的 corpus 内 zero-drift 结果覆盖。

## 非目标确认

未修改 Z0/Z1a/Z1b/Z5 既有合同、`v26/contracts/schema/`、roadmap、上游设计稿、`pyproject.toml`、`uv.lock` 或生产路径；未把 Z2 fixture-local payload 变成 Z1b 业务语义合同；未声明 JS-TS/Python 已实跑；未声明 Swift Embedded/wasm 可编译；未提交、未暂存、未 push。
