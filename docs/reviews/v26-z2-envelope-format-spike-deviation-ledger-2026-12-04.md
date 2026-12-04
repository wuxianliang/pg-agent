# v26-Z2 envelope 序列化格式 spike — deviation ledger

更新：2026-12-04。状态：Oracle review 后文档修订版正式 gate 当前 **PASS / exit 0**。本台账登记 spike 裁决边界、显式值域禁止、OPEN harness/owner 事项与后续义务；不改变既有合同语义。

| ID | 偏差 / 边界 | 状态 / 处理 |
|---|---|---|
| DEV-Z2-1 | 全部浮点禁止，包括 `-0.0`、NaN、±Inf、次正规和整数等值浮点 | RECORDED_PROFILE；这是在 envelope 结构化值域排除浮点以消除序列化层 NaN/浮点歧义，不取代引擎层 NaN 规范化，也不保证 opaque result bytes 内部浮点位模式；未来 payload 若需要浮点必须触发格式/合同重审 |
| DEV-Z2-2 | 负整数低于 `-(2^53-1)` 被保守禁止；CBOR major type 1 本身并非无能力 | RECORDED_PROFILE；若业务需要更大负整数须重新评估跨语言域与合同升版 |
| DEV-Z2-3 | Unicode 严格 scalar sequence 保真，不做 NFC/NFD 或兼容规范化 | RECORDED_PROFILE；若未来要求语义等价规范化必须重审 canonical 规则 |
| DEV-Z2-4 | `input_ref.locator` 拼写/缺省解释与 outcome payload 内部形状是 `z2-envelope-fixture-v1` fixture-local；省略 `locator` 仅表示 fixture 内空 opaque locator | OPEN_OWNER；不是 Z1b 逻辑合同重裁，业务语义与 locator 是否可缺省/为空需后续合同处理；若 owner 要求非空 locator，相关 golden 样本须重开或重生成 |
| DEV-Z2-5 | digest/hash/fingerprint 继续 lowercase hex SHA-256 text/64，没有转 binary | OPEN_OWNER；与 Z1b v0-draft 保持一致，owner/合同评审仍需确认 |
| DEV-Z2-6 | JSON 因完整 uint64/bytes 需要 schema 投影而落选；不是实现失败 | RECORDED_DECISION；可调试性优势保留，若投影成本消失或 debug 需求升优先可重审 |
| DEV-Z2-7 | 混合编码候选未进入对照 | NOT_APPLICABLE；profile 阶段未提出必要且有收益的精确定义，不写成 missing |
| DEV-Z2-8 | Swift Embedded/wasm compile attempt exit 1，locked Apple/OSS swiftmodule mismatch；codec core 兼容性未证明也未证伪 | OPEN_ENVIRONMENT；需要统一工具链或 owner 环境准备后重跑 |
| DEV-Z2-9 | JS-TS/Python 可实现性未实跑，只作证据范围内判断 | OPEN_FUTURE；未来多语言实现必须新增真实 codec/vectors gate |
| DEV-Z2-10 | 体积只引用固定样本 byte length；编解码成本 not-applicable，CLI/process overhead 未隔离 | RECORDED_LIMIT；不是缺失，不得外推吞吐/latency/压缩率 |
| DEV-Z2-11 | M2 首轮 `m2-json-schema-generation-negative` rejection 标注为 corpus erratum，已保留修复前事实 | RECORDED_FIXED；非实现 bug；最终矩阵 fail=0 |
| DEV-Z2-12 | M2 最终矩阵前评审后的 harness 完整性修复：严格枚举/矩形校验、清理 stale M1 输出、probe 先写证据等 | RECORDED_FIXED；不改变 corpus expected bytes/rejection；不同于本文后段 Oracle review 新发现的 OPEN_HARNESS 项 |
| DEV-Z2-13 | Z2 spike 裁决不是合同升版，也未获 owner 签认 | OPEN_OWNER；按 roadmap §9 后续合同升版 PR、受影响 plan 标注与签认 |
| DEV-Z2-14 | 封闭 schema 拒绝未知字段；未来若需要扩展点必须显式版本化 | OPEN_FUTURE；不得通过静默忽略未知字段演进 |
| DEV-Z2-15 | golden 固定物理 bytes/digest 覆盖完整六字段 fixture envelope，可为 `output_hash` 规则提供候选证据，但不是 outcome-only/typed-error `output_hash` 向量，也不冻结 payload 业务语义 | OPEN_FUTURE；Z1b output hash 的 hash domain、typed-error schema、profile 版本绑定与合同升版仍需后续处理 |
| DEV-Z2-16 | runner fixed-wire 静态检查存在空 hex 空转风险，且未 pin 语料条数、矩阵统计数、corpus/golden digest baseline | OPEN_HARNESS；Oracle review 后确认，后续必须改为严格 hex/fullmatch 与冻结 baseline/派生文档一致性检查 |
| DEV-Z2-17 | rejection class 从完整 stderr 子串分类，Rust detail 可回显输入；已确认 `duplicate-key` unknown-field 注入及若干 Rust/Swift rejection-class 顺序差异 | OPEN_HARNESS；两侧均受控拒绝且未见 canonical accept bytes 分叉，但必须结构化 stderr class、统一检查顺序并补固定 corpus |
| DEV-Z2-18 | `RESULT PASS` 只表示 evidence protocol 完整，不表示未来任何运行必然 `fail=0`；有效 fail 按 Z2 口径可以是证据 | OPEN_HARNESS；后续 runner 应输出 `PASS_EVIDENCE_CLEAN` / `PASS_WITH_FAIL_CELLS` 类限定结果，不能把有效 drift 证据强行等同 harness failure |
| DEV-Z2-19 | Rust/Swift 是同设计双语言移植，且未使用 RFC 8949 Appendix A / 完整 RFC 8785 样本作第三方 oracle；runner stdout 仍沿用可被误读的 `independent Rust/Swift encode-decode` 措辞 | OPEN_EVIDENCE；不推翻本次结果，但合同级 hardening 应补外部固定样本/provenance，并在 runner 修复时改成双进程/同设计表述，不得宣称独立设计实现 |
| DEV-Z2-20 | 当前六字段 envelope 无 in-band profile id，Z1b receipt 也无独立 envelope profile 承载位 | OPEN_OWNER；合同升版必须明确带外 metadata、receipt/artifact 坐标或版本化 wrapper 的绑定机制 |
| DEV-Z2-21 | Oracle review 前体积表把 3-byte `ff1041` 样本误标为 `00ff1041` | RECORDED_FIXED；裁决文档与 README 已改为 `ff1041`（3 bytes），数字 227/256 不变 |
| DEV-Z2-22 | `m2-corpus.json` 顶层 `status` 原先未 qualified 首轮 erratum，易误读为所有 expected 都在首次 codec 执行前冻结 | RECORDED_FIXED；仅澄清 status 元数据，未改任何 case/expected bytes/rejection；corpus digest 变为 `3022392ab8f509aa94b2e32d3bef6b7ab66e831f64c6df989aeb7e79242a4077` |

补充：所有 spike 工件保持未暂存/未提交/未推送；`v26/z2/` 与新增 `v26/contracts/envelope/` 均不是生产路径。Swift host pass 不升级 Embedded/wasm 结论；runner 每次实际重新尝试 compile 并先写证据再核对锁定失败形态。
