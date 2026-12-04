# v26 pgagent_wasm 核心 schema 逻辑合同 `logical-schemas-v1`

日期：2026-12-05 · 版本签章：**v1-draft**（草案，不是冻结；下游引用按 roadmap §9.3 自动继承草案地位） · 适用计划：`docs/plans/v26-z1b-core-schema-contract-plan-2026-12-03.md` · 物理 DDL：`v26/contracts/schema/0001_pgagent_wasm_catalog.sql` · 地位：机制层最小数据面合同；不定义 fiber/episode/pin 等组合面 schema。

> 本文的机器可读字段清单是 DDL 形状机检的独立权威清单；DDL 是被测对象。任何实现不得因 DDL 与本文分离演进而隐式改变合同。

## 文件头：升版登记与 digest 输入全集

### 升版登记（roadmap §9.1 变更原因）

- **变更原因**：Z4 epoch spike 裁决文档 `v26/designs/epoch-interrupt-decision-v1.md`（含 2026-12-05 owner resolution addendum）落入合同。
- **升版范围**：**仅限 §4 `wall_clock_deadline` 的强制强度语义**（新增 §4.1）。数据形状、必填性、meet 代数、typed_error 闭枚举、capability/envelope 逻辑形状、receipt/catalog 全部条款、具名偏差登记与物理 DDL 均未变更。
- **工件形态裁决**：采用全量版本化快照而非增补件/补丁件，理由：(a) 本文的机器可读字段清单必须是单一文档自包含的独立权威（见上引文），增补件会把合同权威拆到多个文档；(b) roadmap §9.2/§9.3 要求下游按新版本号引用合同，全量快照给出无歧义的版本身份；(c) 仓内既有归口先例（Z5 冻结快照、本 v0 快照）均为全量版本化工件，引入 addendum+registry 机制属于发明新归口纪律。继承内容的逐块机检等价性由 `v26/z1b/check_v1_upgrade.py` 强制，消除复制漂移风险。
- **继承规则**：v0-draft 的全部裁决由本 v1 原样继承并继续构成合同内容；正文中「v0-draft」字样（如「Z1b v0-draft 裁决」「具名偏差登记（v0-draft）」「本 v0-draft」）是对裁决出处的事实指称，不表示本 v1 重新裁决这些条款，也不表示这些条款停留在 v0 而未被继承。
- **明确非授权/非变更**：本升版不是生产启用批准；不批准 probe-local SQLSTATE `53000` 进入生产合同；不开放 nested/reentry 或 in-backend threaded worker fibers；不包含 Z2 envelope 物理编码裁决（`physical_encoding` 仍为 `pending_z2_decision`）；不修改任何 DDL 物理形状；不解除裁决文档 §0.1 所列任何补证 gate。
- **v0 快照**：`logical-schemas-v0.md` 原地保留、不得改写；其五项 digest 输入全集的复合 SHA-256 为 `89f3582e3811aca2bbbaec791d9e6846e2d455de873158d683a6bc2690176cb2`（与 `docs/reviews/v26-z1b-core-schema-contract-conformance-matrix-2026-12-04.md` 登记一致），`v26/z1b/check_v1_upgrade.py` 每次实跑重算核对该值。

### digest 输入全集

本草案的 digest 输入全集**恰好**是以下四项的 canonical UTF-8/LF 字节流：

1. `v26/contracts/schema/0001_pgagent_wasm_catalog.sql`
2. `v26/contracts/schema/logical-schemas-v1.md`
3. `v26/z1b/check_v1_upgrade.py`
4. `v26/toolchain-lock.toml`

digest 算法：逐项计算文件字节的 SHA-256，再按上表顺序把 `相对路径 + NUL + 文件 digest 二进制 + LF` 输入复合 SHA-256。`v26/z1b/check_v1_upgrade.py` 每次实跑时重新计算并打印该草案 digest；因为输入包含本文自身，digest 不内嵌回本文，避免自引用伪冻结。任何后续裁决（包括 Z2 envelope 物理编码）落入合同时，必须按 roadmap §9 走合同升版 PR，不得原地改写本 `v1-draft` 快照，也不得原地改写 v0-draft 快照。

## 1. 范围、边界与表示裁决

### 1.1 范围

本合同只覆盖 pgagent_wasm 机制层 catalog 与 receipt 数据面：

- 核心五表：`artifact`、`artifact_build`、`artifact_approval`、`artifact_build_attestation`、`step_receipt`；
- query-log 物化辅助子表：`step_receipt_query_log`（见 §3；它是 receipt 证据的受控分解，不是组合面表，也不是第六类 catalog 根对象）。

非目标： fiber registry、逆账本、pin/episode/target 表、生命周期规则、路由策略、RLS/GRANT 实施、触发器、函数、生产迁移框架。`execute_step` 与 `register_callback` 是引擎接口，不是本 DDL 产物。

### 1.2 digest/hash/fingerprint 物理表示（Z1b v0-draft 裁决）

上游设计稿规定 digest 的身份语义但未规定 SQL 表示。本草案裁决：所有名字为 digest/hash/fingerprint 的 catalog 与 receipt 列均为 **lowercase hex SHA-256 `text`，恰 64 字符，字符集 `[0-9a-f]`**。选择文本形式的理由：receipt、合同文档、golden vector 与跨语言审计工具可以直接比较同一 canonical 字符串；长度与字符集都可由纯 CHECK 约束机检。二进制 `bytea` 转换归实施层边界，不是合同存储形式。

`engine_fingerprint` 在本草案中也采用同一表示：它必须是当前 engine 二进制、ABI 相关构建配置与反序列化兼容性事实的 SHA-256 指纹；它不是版本号字符串。指纹输入的精确 canonical 清单归 C1 实施合同升版。

### 1.3 身份、时间与计数类型

- `approval_id`、`attestation_id`、`execution_id`：`uuid`。`execution_id` 由受信 host 在首次 durable intent/effect 前生成；Z1b 不重复裁决其生成协议，引用 Z5 TB4.1。
- `attempt`：`integer`，从 1 开始的正整数。重试必须是新 attempt 与 fresh instance；引用 Z5 TB4.2。
- `approved_at`、`created_at`：`timestamp with time zone`。
- `fuel_consumed`：`numeric(20,0)`，值域覆盖无符号 64 位 fuel 计数 `0..18446744073709551615`。
- `row_count`、`bytes`、`query_seq`：SQL 整数类型，非负；`query_seq` 另受 §3 的 256 条结构帽约束。

### 1.4 artifact/build/approval/attestation 形状

`artifact_digest` 是逻辑制品身份，只承诺 source/descriptor 等不随本机 engine 升级变化的事实；编译绑定不得混入该身份。`artifact` 的 `source_blob` 与 `source_ref` 必须恰好一个非空；`artifact_build` 的 `cwasm_blob` 与 `cwasm_ref` 必须恰好一个非空。外部引用的不可变性、访问控制与垃圾回收不在纯 DDL 可证范围内，归 C1/运营合同。

`descriptor jsonb` 在本层只约束为 JSON object；封闭 schema、ABI/world 匹配与未知 import/export 拒绝归 engine 装载层。`status` 与 `build_status` 在本草案只做非空白形状约束，不发明状态枚举；状态机归后续实施合同。自由文本列没有上游出处支持统一长度帽，因此 v0-draft 不设置伪精确长度帽。

当 source/cwasm 字节内联存放时，DDL 用 PostgreSQL 内建 `sha256(bytea)` 强制 `source_digest`/`cwasm_digest` 等于原始字节 SHA-256；这只约束内联字节的原始字节 digest，不推断 descriptor canonicalization、外部引用字节或 artifact_digest 派生公式。外部引用路径的同等核验是装载/信任链实施义务。

纯 DDL 用复合外键落实以下信任链：

1. build 的 artifact 必须存在；
2. approval 的 artifact 必须存在；
3. attestation 必须引用完全相同的 `(artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest)` build 坐标；
4. attestation 必须引用同一 artifact 的 approval；
5. attestation 的 `builder_identity` 必须等于该 approval 的 `approved_builder_identity`；
6. receipt 的 artifact/source、build、approval、attestation 坐标必须全部相互一致。

`approved_builder_identity` 是本草案为闭合「builder 身份与 attestation 错绑必败」所做的保守物理裁决：一个 approval 在 v0-draft 中只授权一个 builder identity。它位于 pgwasm §9 `artifact_approval(...)` 省略号允许的形状空间内，但会比多 builder reproducible-build 见证模型更窄；该收窄是协调者复核点，不是上游原文要求。builder identity 的认证语义、key registry 或多 builder 模型不得在 Z1b 发明，须由后续信任链实施合同裁决。

### 1.5 receipt 字段语义

`step_receipt` 严格采用 pgwasm §8 字段全集，不增加 fiber/episode/pin 等组合字段：

`(artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest, approval_id, build_attestation_id, abi_version, execution_id, attempt, input_hash, output_hash, fuel_consumed, budget_usage)`，主键 `(execution_id, attempt)`。

`input_hash` 的跨 attempt 幂等身份语义引用 Z5 TB4.3/TB4.4：至少覆盖操作、目标身份、影响语义参数、制品/contract digest 与适用 generation/pin 身份；本合同不重复裁决。`output_hash` 是对该 attempt 的 canonical outcome 字节或 canonical typed error 字节的承诺；它不是成功标志。其精确字节编码受 Z2 envelope 物理编码裁决与后续合同升版约束。`budget_usage` 在本层只约束为 JSON object 且其 SQL 文本表示不超过 1024 字节；usage key 的封闭清单与计量语义归 C4 预算实施合同，Z1b 不发明。

receipt 资格边界：`step_receipt` 只描述已经完成 artifact/build/approval/attestation 坐标解析并进入步执行边界的 attempt。装载或授权在完整信任链形成前被拒绝时，`execute_step` 尚未产生可填入全部 NOT NULL/FK 坐标的步 attempt；该拒绝可作为 host/装载审计事件，不得伪造 receipt 坐标写入 `step_receipt`。步边界内发生的普通 typed error（包括执行后才发生的授权/容量拒绝）才适用 Z5 的失败诊断 receipt 位置规则。该区分是对 pgwasm §9「执行前必须验证信任链」的保守读出，不扩展 receipt 字段。


### 1.6 具名偏差登记（v0-draft）

以下条目是 Z1b 为闭合 plan 机检/安全要求而在上游空白处做的保守物理裁决；它们不是冻结事实，协调者复核后须按 roadmap §9 升版或撤销：

| 偏差 | 内容 | 理由与代价 |
|---|---|---|
| `D-Z1b-QUERYLOG-01` | query-log 采用 hash-only 子表、`query_seq < 256` 独立结构帽；不持久化 payload/物化外存引用 | 内联 jsonb 无法证明不绕过 output/serialization 帽；256 是 Z1b 选定的小整数草稿帽，无上游实测出处。代价是不能单独支持 pgwasm §8 快速重放虚拟数据源，且 host 必须在执行第 257 次 query 前 fail-closed |
| `D-Z1b-BUILDER-02` | `artifact_approval` 增加 `approved_builder_identity`，attestation builder 必须等于该 approval 授权 builder | 这是纯 DDL 闭合「builder 身份与 attestation 错绑必败」的最小事实；不新增第七张表。一个 approval 只能直接授权一个 builder，但同一 artifact/policy 可签发多个 approval 行来授权多个 builder |
| `D-Z1b-BUDGET-USAGE-03` | `budget_usage` SQL 文本表示结构帽为 1024 字节 | 上游只要求 `budget_usage` 字段，未给体积帽；无帽 jsonb 会破坏 receipt 体积有界目标。1024 是覆盖 13 项数值预算 usage 的保守草稿帽，精确 usage schema 与最终帽归 C4/升版 |

## 2. receipt 写入权责合同

### 2.1 发起方

receipt 写入由 pg_cordis 的受信 host/pump 在步结算点发起；pgagent_wasm 引擎不主动记账。pg_cordis 是写者，但**写者无 schema 定义权**：schema 权威在机制层，组合面只被授权写入符合本合同的行。

### 2.2 执行形态与角色裁决（Z1b v0-draft 裁决）

本合同裁决 v0-draft 的物理写入形态为**受控直接 INSERT**：host 在同一调用者事务内直接 INSERT `step_receipt`，随后同事务 INSERT 其 `step_receipt_query_log` 子行。Z1b 不创建专用写入函数，因为本 plan 明确不交付函数；信任链一致性由复合外键承担，预算/结果语义由 host 与 C 线实施共同承担。若 C1 之后证明需要写入函数做额外封闭校验，必须走合同升版，不得把函数偷渡进本 v0-draft。

逻辑角色登记（只登记，不实施 CREATE ROLE/GRANT）：

- `pgagent_wasm_loader`：`execute_step` 直调与装载管理面角色，对应 pgwasm §15.4 P0 关闭项；
- `pgagent_wasm_receipt_writer`：receipt/query-log 受控 INSERT 角色，由 pg_cordis host/pump 使用。

**显式回答：二者不是同一角色。** 管理 `execute_step` 直调不等于有权伪造或改写审计 receipt；receipt writer 也不因此获得装载、approve、callback 注册或 `execute_step` 管理直调权。角色边界与审计日志形状的权限实施是 C1 P0 关闭项，本 plan 不提前实施。SQL 层在本 v0-draft 不宣称 append-only/immutable 已实施；C1 必须通过角色权限撤销非授权 UPDATE/DELETE，并另行裁决审计保留与纠正流程。

### 2.3 事务所有者与失败 receipt 位置

receipt 写入发生在调用者（组合事务）的事务内；引擎、嵌套 caller 与 pg_cordis 函数体都不拥有 BEGIN/COMMIT/ROLLBACK 控制权。失败 attempt 的诊断 receipt 不写在其子错误边界内；它按 Z5 TB1.9 由根步上下文在最接近顶层事务的存活帧写入，普通可分类失败按 Z5 TB1.10 failure-commit，外层 abort 时连诊断 receipt 也随事务消失（Z5 TB3.2）。Z1b 只引用 Z5 `transaction-boundary-v1` 的这些条款，不重复裁决事务边界。

### 2.4 无组合面外键

`step_receipt` 不得有指向 fiber/episode/pin/target/route/inverse ledger 等组合面表的外键。`execution_id` 是 host 派发前生成的执行身份，不是 fiber 主键。receipt 与 fiber/episode 的关联责任在组合面一侧：pg_cordis 的表引用 execution_id；机制层不反向引用组合面。机检只允许 receipt 外键指向本 schema 的 artifact 信任链表。

## 3. query-log 存放形态裁决（Z1b 唯一裁决）

**裁决：采用 `step_receipt_query_log` 子表，不采用 `step_receipt` 内联 jsonb 序列。**

理由：

1. pgwasm §8 要求每次 query 的 `(query_handle_digest, params_hash, result_hash, row_count, bytes, snapshot_evidence_digest)` 序列是重放证据；它是固定形状关系数据，不是自由 JSON。
2. 内联 jsonb 的行宽随 query 数增长，合同层无法证明它在所有嵌套/预算组合下不会变成绕过 output/serialization bytes 帽的旁路；按 plan 停止条件，无法证明内联安全时必须选保守形态。
3. 子表行不存放查询结果字节，只存 hash 与计量；`bytes` 是观测计量，不是可用于重建输出的 payload。因此 receipt/query-log 不能成为 output bytes 的 payload 透传通道。诚实边界：hash、row_count、bytes 等固定宽度元数据可能受 guest 查询行为影响，构成至多 256 行的有界审计侧信道；本合同显式接受该有界审计面，而不是宣称信息泄露为零。
4. 子表可用普通 FK 与主键机检顺序、归属和重复；审计器无需解析 implementer-specific JSON 编码。

**独立结构帽**：每条 receipt 至多 256 条 query-log 行，`query_seq` 为从 0 开始连续序号的逻辑位置；DDL 只能约束单行范围 `0 <= query_seq < 256` 与 `(execution_id, attempt, query_seq)` 唯一性，连续性/无空洞是 host 写入义务并须由 C5 持久化校验复核，审计/重放器遇到空洞必须视为证据无效。256 没有上游实测出处，是 `D-Z1b-QUERYLOG-01` 的保守草稿帽。该帽是证据存储面的硬上界，独立于且绝不替代 `output_bytes_limit`、`serialization_bytes_limit`、`host_sql_row_limit` 或 `host_sql_bytes_limit`；`budget_context` 没有 query-count 字段，因此 host/query import 必须在发起第 257 次查询前自行计数并以 `capacity_denied` fail-closed，DDL CHECK 只是最后防线，不是执行前预算机制。C5 实施必须在写日志失败或预算不足时 fail-closed；它不得借「日志子表容量」放宽任何运行时帽，也不得把原始 output bytes 塞进 query-log。`row_count`/`bytes` 超预算的语义归 host_sql 预算执行；本 DDL 不存储原始查询结果。

本草案不引入物化外存引用列：外部引用生命周期、保留期与重放等价快照构造尚未有合同，贸然加入会把不可审计外存变成证据旁路。超出 256 次查询的步在 v0-draft 下不得借外存降级绕过；实施应缩小步、降低 query 预算或以容量拒绝收尾。该保守收窄是协调者复核点。

`D-Z1b-QUERYLOG-01` 的快速重放后果：pgwasm §8 的快速档表述是「以 query log 为虚拟数据源重算步逻辑」。本 v0-draft 的子表只持久化 hash 与计量，不持久化查询结果 payload，也没有物化外存引用；因此它**不能单独充当** query-using 步快速重放的虚拟数据源。它提供的是有界审计/比对证据，不是完整重放数据面。快速重放若成为首发需求，必须先升版本合同，显式裁决内容寻址/物化外存引用、保留期、访问控制、与 output/serialization bytes 帽的合并计量；C5 不得借本 v0-draft 宣称快速重放自包含。本偏差是 plan §5 所要求的保守子表 + 独立帽选择的明示代价。

## 4. `budget_context` 逻辑 schema 与 meet 收窄代数

pgwasm §5 原文展开的 `budget_context` 实际为 **13 个字段**；plan 文中称「十二字段」是计数不一致。本合同按上游设计稿全集实现，并把该不一致列为协调者复核风险。所有字段逻辑必填；缺省不是无限，而是调用无效。数值帽为 0 表示该类资源无可用量；wall-clock deadline 已过期表示无可用量。`wall_clock_deadline` 的强制强度（尤其 guest 连续执行期间能否硬中断）在 v0-draft 中留待 Z4 epoch 裁决；该 semantic/direction 问题已由 Z4 裁决文档 `v26/designs/epoch-interrupt-decision-v1.md` 与 2026-12-05 owner resolution 关闭，本 v1 在 §4.1 将其落入合同。本节其余部分只规定数据形状与 meet 代数；数据形状与 meet 代数相对 v0-draft 无任何变更。

| 字段 | 类型 | 单位/含义 | 缺省语义 | 子步 meet 合并函数 |
|---|---|---|---|---|
| `wall_clock_deadline` | timestamptz instant | UTC 可比较的墙钟截止点 | 必填；缺失=调用无效 | 取较早 deadline |
| `fuel_limit` | uint64 | wasm fuel 单位 | 必填；缺失=调用无效 | 取较小值 |
| `guest_memory_limit` | uint64 | guest linear memory 字节 | 必填；缺失=调用无效 | 取较小值 |
| `table_limit` | uint64 | wasm table entry 数 | 必填；缺失=调用无效 | 取较小值 |
| `host_sql_time_limit` | uint64 | host SQL 累计时间，微秒 | 必填；缺失=调用无效 | 取较小值 |
| `host_sql_row_limit` | uint64 | host SQL 累计行数 | 必填；缺失=调用无效 | 取较小值 |
| `host_sql_bytes_limit` | uint64 | host SQL 结果字节数 | 必填；缺失=调用无效 | 取较小值 |
| `input_bytes_limit` | uint64 | 步输入字节数 | 必填；缺失=调用无效 | 取较小值 |
| `output_bytes_limit` | uint64 | 步输出字节数 | 必填；缺失=调用无效 | 取较小值 |
| `compile_time_limit` | uint64 | 编译时间，微秒 | 必填；缺失=调用无效 | 取较小值 |
| `instantiation_time_limit` | uint64 | 实例化时间，微秒 | 必填；缺失=调用无效 | 取较小值 |
| `serialization_bytes_limit` | uint64 | host/envelope 序列化字节数 | 必填；缺失=调用无效 | 取较小值 |
| `max_nesting_depth` | uint32 | host import 嵌套深度计数 | 必填；缺失=调用无效 | 取较小值 |

除逐字段 meet 外，子调用实际用量必须计入父级余额；相等是上限，收窄是常态。capability 集合按交集收窄。禁止 right-biased 覆盖，因为多个各自合法但叠加后超额的子调用会耗穿父预算。子步不得借任何通道获得比父步更宽的预算或能力。

```json-z1b-budget-context
{
  "version": "v1-draft",
  "field_count": 13,
  "required_fields": true,
  "absent_field_semantics": "invalid_call_no_implicit_unlimited",
  "usage_accounting": "child_actual_usage_counts_against_parent_balance",
  "fields": [
    {"name":"wall_clock_deadline","type":"timestamptz","unit":"utc_instant","required":true,"meet":"earlier"},
    {"name":"fuel_limit","type":"uint64","unit":"fuel","required":true,"meet":"min"},
    {"name":"guest_memory_limit","type":"uint64","unit":"bytes","required":true,"meet":"min"},
    {"name":"table_limit","type":"uint64","unit":"table_entries","required":true,"meet":"min"},
    {"name":"host_sql_time_limit","type":"uint64","unit":"microseconds","required":true,"meet":"min"},
    {"name":"host_sql_row_limit","type":"uint64","unit":"rows","required":true,"meet":"min"},
    {"name":"host_sql_bytes_limit","type":"uint64","unit":"bytes","required":true,"meet":"min"},
    {"name":"input_bytes_limit","type":"uint64","unit":"bytes","required":true,"meet":"min"},
    {"name":"output_bytes_limit","type":"uint64","unit":"bytes","required":true,"meet":"min"},
    {"name":"compile_time_limit","type":"uint64","unit":"microseconds","required":true,"meet":"min"},
    {"name":"instantiation_time_limit","type":"uint64","unit":"microseconds","required":true,"meet":"min"},
    {"name":"serialization_bytes_limit","type":"uint64","unit":"bytes","required":true,"meet":"min"},
    {"name":"max_nesting_depth","type":"uint32","unit":"nested_calls","required":true,"meet":"min"}
  ]
}
```

### 4.1 `wall_clock_deadline` 强制语义（v1 升版：Z4/owner resolution 落合同）

本小节是 v1 相对 v0-draft 的唯一语义变更；它只规定 `wall_clock_deadline` 在普通库内执行中的强制强度，不改变该字段的数据形状、timestamptz 类型、必填性、UTC instant 单位或 meet 代数。语义权威来源：`v26/designs/epoch-interrupt-decision-v1.md` §0.1/§9.2/§10/§11。2026-12-05 owner resolution 原文逐字引用：

> 批准 wall_clock_deadline 在普通库内执行中表示 coarse、nondeterministic、best-effort epoch interruption，且必须保持 fuel mandatory；该语义不是 hard wall-clock guarantee。backend-local epoch ticker 仅批准为 P0 设计方向，生产启用须通过补证 gate。任何要求 hard wall-clock 的调用不得由库内执行承接，必须拒绝或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭。

合同化语义（机器可读断言见本节末 `json-z1b-wall-clock-enforcement`；本节正文、机器块与裁决文档三者出现任何冲突时必须停工上报，不得自行调和）：

1. **普通库内执行中的含义**：`wall_clock_deadline` 表示对 continuous zero-import guest 执行的 **coarse、nondeterministic、best-effort epoch interruption**。in-library engine 把 deadline 按 floor 方向换算为相对当前 Engine epoch 的 tick budget；**禁止 ceil**，因为 ceil 会有意把名义中断点推到 deadline 之后。deadline 必须是 finite timestamptz instant；`infinity`/`-infinity` 无法换算为 finite tick budget，在库内执行下 fail closed/调用无效，除非未来合同升版显式赋予其他语义；已过期 deadline 按 §4 形状条款表示无可用量。中断可能早于或晚于名义 deadline 发生；ticker/backend 调度延迟可以使迟到幅度任意大，**库内机制不提供 hard upper bound**。floor 只消除取整方向误差，不消除 sleep/scheduler drift，因此不得称为严格保守时钟保证。
2. **fuel mandatory**：`fuel_limit` 保持强制，是库内唯一 deterministic in-guest operator-cost/work bound；epoch 不得替代、放宽或成为省略 fuel 的理由。普通调用必须同时安装正 tick epoch deadline 与 finite fuel budget。
3. **不是 hard wall-clock guarantee**：本字段不得被表述、实现、审计或验收为库内硬墙钟上界。`earlier-deadline` meet 只收窄输入 instant，不把 coarse tick enforcement 变成 hard enforcement；子步经 meet 继承的是同一 coarse 语义。
4. **hard wall-clock 调用的路由**：任何要求 hard wall-clock 的调用**不得由库内执行承接**，必须拒绝，或路由到经独立验收、能提供 termination/fence evidence 与 unknown outcome 语义的 external executor。截至本升版，不存在经独立验收的 external executor，因此当前唯一合规行为是库内拒绝；不得借本合同宣称库内可承接硬墙钟调用，也不得把未经独立验收的外部执行路径当作已验收路由。
5. **覆盖范围排除**：epoch 检查点只在 wasmtime instrumented wasm code 中生效；host import/host call 阻塞、编译、实例化、序列化、embedder/native heap 均不在 epoch 覆盖范围内。这些资源必须另有独立预算与 interrupt-safe 设计，不得借 `wall_clock_deadline` 的 epoch 语义声称已被墙钟兜底。
6. **cancel 优先与传播**：PostgreSQL cancellation 不能自行打断 continuous zero-import guest，只能在 wasmtime interruption point 或 host boundary 之后被 backend 观察。prior cancel 与 epoch/fuel trap 同时出现时，cancel precedence 必须高于 budget classification；`QUERY_CANCELED`/SQLSTATE `57014` 必须按 pgwasm §4 F5 保真传播，永远不得成为 guest/父步可吞噬的普通 typed outcome，也不得被包装进 `budget_exhausted`。
7. **typed error 映射不变**：无 prior cancel 的 epoch/fuel 耗尽按既有闭枚举值 `budget_exhausted` 分类；可审计 subtype/receipt metadata 的精确形状归 C4。§6 typed_error 枚举本身未变更。Z4 probe-local SQLSTATE `53000` 与 probe class `budget_exhausted_epoch`/`budget_exhausted_fuel` 是 probe 对照，**不是生产合同**；本升版不批准其进入生产错误映射，生产 SQLSTATE/映射仍待 C4/后续升版显式裁决。
8. **P0 关闭项**：nested/reentry 与 in-backend threaded worker fibers 在 P0 保持关闭；本升版不开放其中任何一项。
9. **启用状态**：backend-local epoch ticker 仅批准为 **P0 设计方向**；**生产启用未被批准**。生产启用须通过补证 gate（至少包括 overlapping concurrent backends 同时启用 epoch+fuel 的承重矩阵、signal/mask hardening、ticker failure injection/heartbeat/join pathology/soak/load、cancel/termination paths、target-platform/release matrix，以及 independent review/repeatability；见裁决文档 §0.1/§10/§12）。本合同升版本身不启用任何机制，只固定语义，防止实现、审计或验收夸大保证。

```json-z1b-wall-clock-enforcement
{
  "version": "v1-draft",
  "field": "wall_clock_deadline",
  "upgrade_scope": "z4_epoch_semantics_only",
  "data_shape_changed_from_v0": false,
  "meet_algebra_changed_from_v0": false,
  "applies_to": "ordinary_in_library_execution",
  "enforcement_scope": "continuous_zero_import_guest_execution",
  "enforcement_strength": "coarse_nondeterministic_best_effort_epoch_interruption",
  "deadline_to_tick_conversion": "floor_rounded_epoch_tick_budget",
  "ceil_conversion_forbidden": true,
  "deadline_must_be_finite_timestamptz": true,
  "hard_wall_clock_guarantee": false,
  "hard_upper_bound_exists": false,
  "lateness_upper_bound": "unbounded_scheduling_dependent",
  "fuel_mandatory": true,
  "fuel_is_only_deterministic_in_guest_work_bound": true,
  "epoch_replaces_fuel": false,
  "epoch_coverage_exclusions": ["host_imports", "compile", "instantiation", "serialization", "native_heap"],
  "cancel_observation": "only_after_wasmtime_interruption_point_or_host_boundary",
  "cancel_precedence_over_budget_classification": true,
  "cancel_sqlstate": "57014",
  "cancel_swallowable_as_typed_outcome": false,
  "exhaustion_typed_error": "budget_exhausted",
  "typed_error_enum_changed_from_v0": false,
  "probe_sqlstate_53000_is_production_contract": false,
  "hard_wall_clock_caller_policy": "reject_or_route_to_independently_validated_external_executor",
  "in_library_hard_wall_clock_acceptance": "forbidden",
  "external_executor_requirements": ["independent_validation", "termination_evidence", "fence_evidence", "unknown_outcome_semantics"],
  "external_executor_independently_validated": false,
  "nested_reentry_p0": "closed",
  "in_backend_threaded_worker_fibers_p0": "closed",
  "backend_local_epoch_ticker_approval": "p0_design_direction_only",
  "production_enablement_approved": false,
  "owner_resolution_date": "2026-12-05",
  "source_decision_document": "v26/designs/epoch-interrupt-decision-v1.md",
  "v0_snapshot_composite_digest": "89f3582e3811aca2bbbaec791d9e6846e2d455de873158d683a6bc2690176cb2"
}
```

## 5. `capability_context` 逻辑 schema

`capability_context` 是 host 签发的授权上下文；实际可经受信会话状态传入，不要求普通 SQL caller 能伪造参数。逻辑字段：

| 字段 | 类型 | 必填 | 语义 |
|---|---|---|---|
| `opaque_handle` | opaque host token | 是 | 不可预测、不可伪造、不可由 guest 解释的不透明句柄 |
| `granted_capabilities` | finite set of opaque capability tokens | 是（可空集） | 本次执行可用的授权能力集；子步按集合交收窄 |
| `execution_identity` | object | 是 | `{execution_id uuid, attempt positive integer}`，与本步 receipt 身份一致 |
| `audit_attribution` | object | 是 | `{audit_principal text, approval_id uuid, artifact_digest digest}`，用于归因审计，不赋予额外权限 |

**SQL 函数名本身不是授权凭据。** 一个已注册 SQL 回调的名字、schema 名或 `regproc` 只能说明路由目标；是否可调用必须来自 `opaque_handle + granted_capabilities` 与批准链校验。guest 不得通过拼出函数名、猜测句柄或借用父步更宽上下文提权。

```json-z1b-capability-context
{
  "version": "v1-draft",
  "fields": [
    {"name":"opaque_handle","type":"opaque_host_token","required":true,"credential":true},
    {"name":"granted_capabilities","type":"finite_set<opaque_capability_token>","required":true,"empty_allowed":true,"meet":"set_intersection"},
    {"name":"execution_identity","type":"object","required":true,"fields":{"execution_id":"uuid","attempt":"positive_integer"}},
    {"name":"audit_attribution","type":"object","required":true,"fields":{"audit_principal":"text","approval_id":"uuid","artifact_digest":"sha256_hex"}}
  ],
  "sql_function_name_is_credential": false
}
```

## 6. `typed_error` 分类表

枚举域闭集如下。`parent_may_swallow=true` 只表示父步可以把该 typed error 当作显式控制流并选择替代路径；它不表示自动隐藏失败、不表示可同树自动重试，也不免除诊断 receipt/失败标记义务。

| 枚举值 | 分类 | 父步可否显式吞噬 | 边界说明 |
|---|---|---|---|
| `budget_exhausted` | 预算耗尽 | 可 | 标准预算耗尽错误；不得被子步借更宽预算掩盖 |
| `guest_trap` | guest trap | 可 | 实例私有失败；实例不得复用 |
| `business_error` | 业务错误 | 可 | guest/组合语义可分类业务失败 |
| `host_sql_error` | host SQL 普通错误 | 可 | 普通约束冲突、类型错误、常规 SQL 权限错误 |
| `load_rejected` | 装载拒绝 | 可 | 制品/ABI/descriptor/信任链校验拒绝 |
| `authorization_denied` | 授权拒绝 | 可 | capability/approval/回调授权边界拒绝 |
| `capacity_denied` | 容量拒绝 | 可 | 队列、实例、query-log 结构帽等容量边界拒绝 |

receipt 资格与分类正交：`load_rejected` 或授权拒绝若发生在完整信任链形成前，返回 typed error 但不产生 `step_receipt`；步边界内失败才按 §1.5 的 receipt 资格写入。

`QUERY_CANCELED`、statement timeout、FATAL、postmaster/backend 退出信号、外层 PG ERROR 与外层 abort **不是** typed error 枚举值。它们按 pgwasm §4 F5 与 Z5 TB1.10/TB3.2 传播：只允许在最窄边界内暂时捕获以完成清理，随后必须重抛或使外层事务失败；不得包装成 guest 或父步可吞噬的普通 outcome error。因此机检只检查枚举值本身；正文此处对传播规则的说明不构成枚举成员。

```json-z1b-typed-error
{
  "version": "v1-draft",
  "enum_closed": true,
  "enum_values": [
    {"value":"budget_exhausted","class":"budget exhaustion","parent_may_swallow":true},
    {"value":"guest_trap","class":"guest trap","parent_may_swallow":true},
    {"value":"business_error","class":"business error","parent_may_swallow":true},
    {"value":"host_sql_error","class":"ordinary host SQL error","parent_may_swallow":true},
    {"value":"load_rejected","class":"load rejection","parent_may_swallow":true},
    {"value":"authorization_denied","class":"authorization denial","parent_may_swallow":true},
    {"value":"capacity_denied","class":"capacity denial","parent_may_swallow":true}
  ]
}
```

## 7. envelope/outcome 逻辑形状

envelope/outcome 的内部物理编码不在本合同裁决：CBOR/canonical JSON/混合由 Z2 裁决，裁决后按 roadmap §9 落入本合同升版。v0-draft 只定义格式中立的必填逻辑字段；unknown key 的封闭性与 canonical 字节规则待 Z2/升版。

| 字段 | 类型 | 必填 | 逻辑语义 |
|---|---|---|---|
| `step_index` | uint32 | 是 | 组合面划定的步序号/观测检查点索引；不是每条 SQL 或每次嵌套调用 |
| `input_ref` | object | 是 | 输入引用：`kind ∈ {feed, pg_reified, cad_generation}` 加 opaque locator；不是裸 SQL 或文件路径授权 |
| `generation` | uint64 或 null | 字段必须存在 | PG/CAD 输入代次锚；仅对确实无 PG/CAD 代次的 host-originated feed 可为 null |
| `content_hash` | sha256 hex digest | 是 | 输入内容锚；与 receipt `input_hash` 的覆盖范围按 Z5 TB4.3 对验 |
| `manifest_digest` | sha256 hex digest 或 null | 字段必须存在 | 大范围派生扫描输入时必填；非派生扫描可为 null |
| `outcome` | oneof | 是 | `{result: bytes-or-reference}` 或 `{next: opaque continuation}` 或 `{done: terminal summary}` 三者恰一 |

`result/next/done` 的具体 payload schema 属组合面 contract；pgagent_wasm 只看到 bytes-in/bytes-out。`generation + content_hash` 锚体现底座 D2：fiber 不依赖「新鲜度」，只依赖可验证身份；大范围派生扫描还必须绑定已发布 manifest digest。

```json-z1b-envelope-outcome
{
  "version": "v1-draft",
  "physical_encoding": "pending_z2_decision",
  "required_logical_fields": [
    {"name":"step_index","type":"uint32","required":true},
    {"name":"input_ref","type":"object","required":true,"kind_enum":["feed","pg_reified","cad_generation"]},
    {"name":"generation","type":"uint64|null","required":true,"null_meaning":"host_originated_feed_without_pg_or_cad_generation"},
    {"name":"content_hash","type":"sha256_hex","required":true},
    {"name":"manifest_digest","type":"sha256_hex|null","required":true,"nonnull_condition":"wide_derived_scan_input"},
    {"name":"outcome","type":"oneof","required":true,"variants":["result","next","done"]}
  ]
}
```

## 8. 机器可读 DDL 字段清单（独立权威）

以下清单是 M1 形状机检的权威字段列表。`not_null` 以 SQL `information_schema.columns.is_nullable` 为准；类型名以 PostgreSQL `information_schema.columns.data_type` 为准；列顺序是合同的一部分。

```json-z1b-field-inventory
{
  "version": "v1-draft",
  "schema": "pgagent_wasm",
  "core_tables": ["artifact", "artifact_build", "artifact_approval", "artifact_build_attestation", "step_receipt"],
  "auxiliary_tables": ["step_receipt_query_log"],
  "tables": [
    {
      "name": "artifact",
      "primary_key": ["artifact_digest"],
      "columns": [
        {"name":"artifact_digest","type":"text","not_null":true},
        {"name":"source_digest","type":"text","not_null":true},
        {"name":"source_blob","type":"bytea","not_null":false},
        {"name":"source_ref","type":"text","not_null":false},
        {"name":"descriptor","type":"jsonb","not_null":true},
        {"name":"descriptor_digest","type":"text","not_null":true},
        {"name":"status","type":"text","not_null":true}
      ]
    },
    {
      "name": "artifact_build",
      "primary_key": ["artifact_digest", "engine_fingerprint", "compiler_options_digest"],
      "columns": [
        {"name":"artifact_digest","type":"text","not_null":true},
        {"name":"engine_fingerprint","type":"text","not_null":true},
        {"name":"compiler_options_digest","type":"text","not_null":true},
        {"name":"cwasm_digest","type":"text","not_null":true},
        {"name":"cwasm_blob","type":"bytea","not_null":false},
        {"name":"cwasm_ref","type":"text","not_null":false},
        {"name":"build_status","type":"text","not_null":true}
      ]
    },
    {
      "name": "artifact_approval",
      "primary_key": ["approval_id"],
      "columns": [
        {"name":"approval_id","type":"uuid","not_null":true},
        {"name":"artifact_digest","type":"text","not_null":true},
        {"name":"approved_by","type":"text","not_null":true},
        {"name":"approved_at","type":"timestamp with time zone","not_null":true},
        {"name":"policy_version","type":"text","not_null":true},
        {"name":"build_policy_digest","type":"text","not_null":true},
        {"name":"approved_builder_identity","type":"text","not_null":true}
      ]
    },
    {
      "name": "artifact_build_attestation",
      "primary_key": ["attestation_id"],
      "columns": [
        {"name":"attestation_id","type":"uuid","not_null":true},
        {"name":"artifact_digest","type":"text","not_null":true},
        {"name":"engine_fingerprint","type":"text","not_null":true},
        {"name":"compiler_options_digest","type":"text","not_null":true},
        {"name":"cwasm_digest","type":"text","not_null":true},
        {"name":"artifact_approval_id","type":"uuid","not_null":true},
        {"name":"builder_identity","type":"text","not_null":true},
        {"name":"created_at","type":"timestamp with time zone","not_null":true}
      ]
    },
    {
      "name": "step_receipt",
      "primary_key": ["execution_id", "attempt"],
      "columns": [
        {"name":"artifact_digest","type":"text","not_null":true},
        {"name":"source_digest","type":"text","not_null":true},
        {"name":"cwasm_digest","type":"text","not_null":true},
        {"name":"engine_fingerprint","type":"text","not_null":true},
        {"name":"compiler_options_digest","type":"text","not_null":true},
        {"name":"approval_id","type":"uuid","not_null":true},
        {"name":"build_attestation_id","type":"uuid","not_null":true},
        {"name":"abi_version","type":"text","not_null":true},
        {"name":"execution_id","type":"uuid","not_null":true},
        {"name":"attempt","type":"integer","not_null":true},
        {"name":"input_hash","type":"text","not_null":true},
        {"name":"output_hash","type":"text","not_null":true},
        {"name":"fuel_consumed","type":"numeric","not_null":true},
        {"name":"budget_usage","type":"jsonb","not_null":true}
      ]
    },
    {
      "name": "step_receipt_query_log",
      "primary_key": ["execution_id", "attempt", "query_seq"],
      "columns": [
        {"name":"execution_id","type":"uuid","not_null":true},
        {"name":"attempt","type":"integer","not_null":true},
        {"name":"query_seq","type":"integer","not_null":true},
        {"name":"query_handle_digest","type":"text","not_null":true},
        {"name":"params_hash","type":"text","not_null":true},
        {"name":"result_hash","type":"text","not_null":true},
        {"name":"row_count","type":"bigint","not_null":true},
        {"name":"bytes","type":"bigint","not_null":true},
        {"name":"snapshot_evidence_digest","type":"text","not_null":true}
      ]
    }
  ]
}
```
