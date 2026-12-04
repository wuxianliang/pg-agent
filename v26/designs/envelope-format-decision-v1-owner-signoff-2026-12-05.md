# v26-Z2 owner/Oracle signoff addendum：envelope/output_hash 合同方向

日期：2026-12-05  
状态：**owner-delegated Oracle 方向级签认；用于 Z1b `logical-schemas-v2` 合同切片；不是生产实现批准**  
补充对象：`v26/designs/envelope-format-decision-v1.md`（原文不重写；本 addendum 只记录最终调和方向）

## 1. 最终签认方向

1. 采用 `pgagent-envelope-cbor-v1` 作为 production encoding contract direction。RFC 8949 preferred/core deterministic rules 与附加禁止值域按原裁决文档 §4/§5 执行。该签认**不是**把 Z2 spike harness 批准为 production codec。
2. production envelope bytes 外**不加** in-band versioned wrapper。v2 单 bundle 状态下，decode-time 绑定是宿主按本合同版本建立的单一 `pgagent-envelope-cbor-v1` 上下文；禁止 sniffing。既有 Z2 golden vectors 继续作为 unwrapped six-field fixture encoding 证据；production envelope vectors 与独立 `output_hash` vectors 仍是 C6 义务。
3. 不把 `artifact_digest` 或 descriptor 作为 host output-hash policy authority。`artifact_digest` 保持逻辑 artifact identity。descriptor 未来可声明 artifact-visible envelope wire compatibility，但封闭 descriptor schema/binding 是 C1 工作，本切片不完成。
4. `step_receipt` 增加 receipt-level closed-enum bundle 列 `output_commitment_contract`。初始且唯一值：`pgagent-output-commitment-cbor-v1`。该值不可变展开为 physical profile `pgagent-envelope-cbor-v1` + envelope schema `pgagent-envelope-schema-v1` + output hash schema `pgagent-output-hash-schema-v1` + SHA-256/lowercase hex text/64。
5. 该列是必要的 receipt-only audit metadata，不是 cryptographic proof by itself。receipt 不持久化 output bytes，列值不能靠数据库内重算自证；它使不可变历史 receipt 在多 bundle 未来并存时仍能自含地选择 hash-domain 解释规则。
6. `output_hash` preimage 是 canonical CBOR array `["pgagent-envelope-cbor-v1", "pgagent-output-hash-schema-v1", [branch, body]]`；SHA-256 覆盖完整 canonical bytes，输出 lowercase hex text/64。branch 0 = outcome，branch 1 = typed_error；全部 envelope input fields 排除在 preimage 外。
7. outcome body 是恰好一个 key（`result`/`next`/`done`）的 map，payload 在机制层为 opaque bytes；不发明 inline-vs-reference distinction，业务 payload/reference semantics 归 composition-layer contract。typed_error body 恰好 `{code, detail}`；`code` 是既有七个 closed typed_error enum values 之一，`detail` 是必填 opaque bytes 且可为零长度；诊断/internal structure 不在机制合同内。
8. production envelope 恰好六个既有 root fields，root unknown keys 拒绝。`input_ref` 恰好 `kind + locator`；kind closed enum 为 `feed`/`pg_reified`/`cad_generation`；`locator` 对包括 feed 在内的所有 production kinds 都是非空 opaque bytes。`generation=null` 仍正交于 locator，且只允许既有的 feed/no-generation 情形。fixture-local missing/empty locator 与 payload 样本不是 production shape。
9. Z4 §4.1 `wall_clock_deadline` 语义原样继承；本签认不改变 fuel mandatory、cancel precedence、hard wall-clock 路由或任何生产启用状态。

## 2. 范围排除

- 不批准生产 codec、独立 codec oracle、Embedded/wasm 可编译性、性能或部署形态。
- 不冻结 production envelope vectors 或 independent output_hash vectors；它们由 C6 另行产生并验收。
- 不定义 descriptor closed schema/binding，不改变 `artifact_digest` 派生或 artifact 身份规则。
- 不定义多 bundle 并存时的 decode-time 迁移协议；第二 bundle 出现前必须重新合同升版。
- 不修改 Z2 原裁决文档、roadmap、risk register、Z4/Z5 evidence 或其他非本切片文件。
- 不把 receipt bundle 列解释为 host 诚实性证明、output bytes 证明或首次 decode 的替代绑定。

## 3. Provenance 与冲突调和

Oracle group `FC30BEFE-1339-4B74-BF77-AE4712BBF700` 两条 lanes 均完成；lane order 不作为裁决权重。相关导出件：

- 首轮：`prompt-exports/oracle-chat-2026-12-05-022410-new-chat-6616a4-4509.md`（LF 字节 SHA-256 `3496d5bfb62a3ba17b4c72fb20d8522532b41edc2cd3dc80aabe5eb665c099fe`）
- 追问后：`prompt-exports/oracle-chat-2026-12-05-025404-new-chat-6616a4-384a.md`（LF 字节 SHA-256 `94e3711f77fb9c1e5ac8fea8b73701cd06260de841f2efa2550d15f600c6440e`）

诚实记录：Oracle lanes **最初并不一致**。首轮 primary lane 反对新增 receipt 列，认为其不可自证且可能违反 receipt 字段全集；也反对把 feed locator 全域非空建立在沉默推论上。首轮 additional lane 支持 receipt 列，并支持 production locator 全域非空。两轮均倾向 CBOR、无 wrapper、CBOR-array preimage 与 descriptor 边界，但首轮并非无冲突一致签认。

追问后，关键事实被显式纳入：receipt 不持久化 output bytes，历史 receipt 一旦写入便无法事后补标 hash domain；因此 bundle 列的用途不是重复证据，而是 receipt-only 审计在多 bundle 未来并存时选择解释规则的必要元数据。最终两条 lanes 收敛为：**receipt-level bundle + no wrapper + CBOR-array preimage**。本 addendum 不声称早先 disagreement 不存在，也不把首轮分歧改写为从一开始就一致。

## 4. 失败重审触发器

出现任一情况时，本签认方向必须重审，不得继续静默沿用：

1. 生产 codec、独立 oracle 或多语言 vectors 揭示 RFC 8949 deterministic/canonical 规则解释漂移或实现不一致。
2. C6 无法产生自洽的 production envelope vectors 或 independent output_hash vectors。
3. 需要第二 bundle/并存版本，但无法在 decode-time 版本绑定、迁移纪律与历史 receipt 解释之间闭合。
4. 业务 payload/reference semantics、浮点/NaN、扩展诊断结构或未知-key extensibility 需要进入机制层，导致当前 closed schema 不足。
5. typed_error closed enum 需要变化，或 `detail` opaque bytes 不足以支撑必需审计而不泄露机制层不应冻结的内部结构。
6. receipt writer 无法保证 bundle 列与 `output_hash` 来自同一结算上下文，或审计实践把该列误当作 cryptographic proof。
7. C1 descriptor closed schema/binding 与 artifact-visible wire compatibility 的边界无法保持 artifact identity 稳定。
8. 全域非空 locator 被证明排斥合法 feed 输入，或 opaque locator 无可审计解释规则。
9. owner 撤回/限定 delegation，或上述 prompt-export provenance 被证明不完整、不可追溯或与实际裁决过程不符。
