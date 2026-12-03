# v26-Z1b：核心 schema 合同 —— pgagent_wasm catalog 纯 DDL 与逻辑 schema

日期：2026-12-03（同日按 Oracle 审查修订：receipt 写入权责合同、typed_error 措辞、query-log 归属唯一化、负例枚举） · 状态：**未开工** · 前置：Z0（版本统一引用 `v26/toolchain-lock.toml`；与 Z1a 并行） · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §5（budget_context）、§8（receipt/query-log）、§9（catalog 形状与信任链） · 路线索引：`docs/plans/v26-roadmap-index-2026-12-03.md`

## §1 范围与产出

**范围**：把机制合同的数据面物化为纯 DDL + 逻辑 schema 文档。**无业务逻辑、无触发器、无函数**——这些是 C 线/A 线实施 plan 的事。

**产出物**：

```
v26/contracts/schema/
├── 0001_pgagent_wasm_catalog.sql   # 五表 + receipt 纯 DDL
├── logical-schemas-v0.md           # budget/capability/typed_error/envelope 逻辑形状
v26/z1b/
├── run_checks.py                   # 安装 + 约束负例机检
└── README.md
```

**非目标**：**不含 fiber registry / 逆账本 / pin 表**——它们是 pg_cordis 组合面内部 schema，归 A1/A2a（本路线对 Oracle lane 1 的修正，见索引 §8.1）。不含任何策略函数、不加 RLS 策略实施（角色的存在性只作注释登记，权限实施在 C1）。

## §2 合同内容要求

### 2.1 catalog DDL（忠实于 pgwasm §9，逐项对照）

1. `artifact(artifact_digest, source_digest, source_blob|ref, descriptor jsonb, descriptor_digest, status)`——`artifact_digest` 是**逻辑制品身份**，只承诺 source/descriptor 等不随本机引擎升级变化的事实；编译绑定不得混入该身份；
2. `artifact_build(artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, cwasm|ref, build_status, PK(artifact_digest, engine_fingerprint, compiler_options_digest))`；
3. `artifact_approval(approval_id, artifact_digest, approved_by, approved_at, policy_version, build_policy_digest, ...)`；
4. `artifact_build_attestation(attestation_id, artifact_digest, engine_fingerprint, compiler_options_digest, cwasm_digest, artifact_approval_id, builder_identity, created_at, ...)`——必须能把 cwasm digest 显式绑回有效 approval 与 builder 身份；
5. `step_receipt(...)`——按 §8 字段全集：`(artifact_digest, source_digest, cwasm_digest, engine_fingerprint, compiler_options_digest, approval_id, build_attestation_id, abi_version, execution_id, attempt, input_hash, output_hash, fuel_consumed, budget_usage)`，主键 `(execution_id, attempt)`；query-log 序列的存放形式（内联 jsonb vs 子表）在本 plan 裁决并写明理由；
6. 全部 digest 列类型、长度约束、NOT NULL 形状成文；`descriptor jsonb` 的封闭 schema 校验属于引擎装载层，本 DDL 只做形状约束。

### 2.2 逻辑 schema 文档（logical-schemas-v0.md）

1. **budget_context** 十二字段全集（pgwasm §5：wall_clock_deadline/fuel_limit/guest_memory_limit/table_limit/host_sql_time/row/bytes_limit/input/output_bytes_limit/compile/instantiation_time_limit/serialization_bytes_limit/max_nesting_depth），每字段类型、单位、缺省语义；
2. **meet 收窄代数**的机器可读定义：capability 集合交、deadline 取早、帽取小、子用量计父额——逐字段写明合并函数（pgwasm §5 收窄代数，Oracle 裁决承重项）；
3. **capability_context** 逻辑形状：不透明句柄 + 授权能力集 + 执行身份 + 审计归属的字段清单；明确「SQL 函数名本身不是授权凭据」；
4. **typed_error 分类表**：预算耗尽 / guest trap / 业务错误 / host SQL 普通错误 / 装载拒绝 / 授权拒绝 / 容量拒绝——每类注明是否可被父步吞噬。QUERY_CANCELED/FATAL/外层 abort **不属于枚举值**（它们按 F5 重抛，不是 typed error 域成员）；正文文档可以且必须说明取消/致命错误的传播规则，但枚举机检针对的是枚举值本身——枚举中不得出现 cancel/fatal/abort 类。
5. **envelope/outcome 逻辑形状**：格式中立（CBOR/JSON 待 Z2 裁决），只定义必填逻辑字段：step_index、输入引用、generation/content_hash 锚（底座 D2）、结果或 next/done 指示。

### 2.3 receipt 写入权责合同（Oracle 审查新增，承重）

receipt 是机制层工件，但其写入者是组合面——这个倒置接缝必须写成显式合同，回答四个问题：

1. **发起方**：pg_cordis（host 驱动）在步结算点发起 receipt 写入；引擎本身不主动记账（pgwasm §9「由 host 驱动」）。
2. **执行方与权限**：写入经 pgagent_wasm schema 内专用写入函数或直接 INSERT 的哪种形态、授予哪个角色，在本合同裁决成文——`execute_step` 直调的管理角色（pgwasm §15.4 P0 关闭项）与 receipt 写入角色是否同一，必须显式回答。
3. **事务所有者**：receipt 写入发生在调用者（组合事务）的事务内；失败 attempt 的诊断 receipt 写在其错误边界之外、外层事务之内（r2 §5.2）——确切位置由 Z5 §2.1 的 BNF 定义，本合同引用不重复裁决。
4. **无组合面外键（倒置的正面表述）**：`step_receipt` **不得**有引用 fiber/episode/pin 等组合面表的外键——execution_id 是 host 派发前生成的执行身份，不是 fiber 主键；receipt 与 fiber/episode 的关联责任在**组合面一侧**（pg_cordis 的表引用 execution_id），不在机制层。机检：DDL 中 receipt 的外键仅允许指向同 schema 的 artifact 链表。
5. **query-log 存放形态的归属**：内联 jsonb vs 子表的裁决**由本 plan 唯一所有**（合同面决策）；C5 只按本裁决实施与验证持久化行为，不重新裁决。

## §3 里程碑与 gate

### M1：DDL 安装与形状

| Gate | 内容 | 通过条件 |
|---|---|---|
| `v26/z1b/run_checks.py` | scratch PG 实例建库安装 DDL，重复安装幂等或显式版本化 | 退出码 0 |
| 形状机检 | 五表 + receipt 的列集/主键/NOT NULL 与 logical-schemas-v0.md 逐字段一致——**比对依据是 logical-schemas-v0.md 内的独立字段清单**（机读取权威字段列表，DDL 是被测对象；不是两边随手同步） | 机检断言 |

### M2：约束负例

| Gate | 内容 | 通过条件 |
|---|---|---|
| 信任链 FK 负例（枚举清单） | 逐条枚举并各配一个 INSERT 必败断言：attestation 引用不存在的 approval；attestation 引用不存在的 build；build 引用不存在的 artifact；approval 引用不存在的 artifact；digest 长度/字符集错误；builder 身份与 attestation 错绑 | 清单无空格，逐条断言 |
| receipt 身份与倒置负例 | 同 `(execution_id, attempt)` 重复插入必败；receipt 表 DDL 含组合面外键（fiber/episode/pin）→ 机检红（§2.3.4 倒置纪律） | 断言 |
| typed_error 枚举负例 | 枚举值中含 cancel/fatal/abort 类 → 机检红（正文文档允许且必须说明取消/致命错误的传播规则，但枚举值不允许出现） | 断言 |

### M3：草案签章

| Gate | 内容 | 通过条件 |
|---|---|---|
| 草案签章（非冻结） | 与 Z1a 同款 v0-draft 签章；声明 Z2 裁决后 envelope 物理编码落入本合同升版（roadmap §9 归口流程）；签章列出 digest 输入文件全集 | 标记与清单存在 |

## §4 关键纪律

1. 本 DDL 的物理家是 **pgagent_wasm 扩展 schema**；安装进扩展的迁移脚本形态（pgxs 版本化）在 C1 实施，本 plan 只交付裸 SQL 合同文本。
2. receipt 由 host（组合面）驱动写入，但 schema 权威在机制层——这是倒置的记账接缝，logical-schemas-v0.md 必须写明「写者无schema定义权」。
3. 任何字段在设计稿中找不到出处时，停下登记偏差，不得发明。

## §5 停止条件

- §8 receipt 字段与 §9 catalog 在设计稿内出现相互矛盾（如字段归属冲突）→ 停止，回设计稿修订，不在 plan 层面调和。
- query-log 存放形式无法在不违反 output bytes 帽语义的前提下决定 → 登记为偏差，选最保守（子表 + 独立帽）并具名。
