# V29 G5H H0 验收矩阵（HM）

**状态：H0 matrix / NOT A GATE PASS。**

| 项 | 值 |
|---|---|
| 文件 | `docs/reviews/v29-g5h-conformance-matrix.md` |
| 角色 | H0 四份文档之一；合同追踪、负例、状态与未来机器验证矩阵 |
| H0 计划基线 | `main / da64d629c78c8dda5c31a82f06eca342e10b44c4` |
| HC/HA 写作时观察 HEAD | `5c2542d3eec2314b4a1a1c8e4ea28727309e6ffe`；本文件不把该后续提交当作 H0 证据、S1 准入依据或合同状态依据 |
| 合同输入 | HC、HA、PLAN（本次 H0 文档输入，当前工作区未跟踪；只作合同/计划依据，不作已提交机器证据） |
| 语言准入（H0 口径） | **S1 = C17 + Rust；MoonBit NO-GO**；H5b 条件 GO 为待裁决输入，不作为 H0 S1 准入依据 |
| 机器状态 | 所有矩阵行 **PENDING**；H0 没有运行数据库、gate、测试、provider 或网络 |
| 写域 | 只新增 HM；不修改 HC/HA/PLAN/HL/G0/`v29/**`；不 commit/push；不制造 evidence |
| 结论边界 | 不是 gate PASS，不是 H0 `DOCUMENTATION FROZEN`，不是 G0 freeze，不是 production activation，不是 owner signoff |

> 本矩阵不声称任何 H1/H2/H3/H4 目标已通过。`PENDING` 不是 PASS；`FROZEN` 只表示文档合同逐字段/逐行为定界，不表示实现或机器验证。历史输入区的 G5 旧证据与 H5 历史结论只作历史事实，不进入 G5H 当前 gate 状态。

## 1. 双状态、证据等级与图例

### 1.1 文档状态（Doc Status）

| 值 | 定义 | 本文件用法 |
|---|---|---|
| `FROZEN` | 本阶段已完成逐字段/逐行为定界，跨文档无冲突，后续不需要再选择设计 | 合同字段、迁移边界、错误闭集、状态机等已定界的行 |
| `DOCUMENTED` | 已明确记录边界、事实、非目标或指定未来阶段的验证项，但尚未形成完整实施许可 | S2/S3/S4 边界、后续路径登记、历史边界、非目标行 |
| `INCOMPLETE` | 仍有实质冲突、缺必需接口、缺写域登记、缺负例或缺来源 | WP0 前置、retention、锁图、legacy 注入证明、§13.4 路径、H5/H5b 冲突等 |

### 1.2 机器状态（Machine Status）

| 值 | 定义 | 本文件约束 |
|---|---|---|
| `PENDING` | 尚无对应实施版本的合格执行证据 | **本文件所有矩阵行必须为 PENDING** |
| `PASS` | 对应 gate 实际执行且完整证据满足门槛 | 不得由 H0 文档、G5 旧证据、H5 fresh-instance 成功或 H5b 并行记录推导 |
| `FAIL` | 对应 gate 实际执行并观察到违反要求 | 只允许出现在历史输入区；不得污染当前矩阵行 |

### 1.3 证据性质（Class）

| 值 | 含义 | 使用限制 |
|---|---|---|
| `hard` | 可由确定性检查或硬门槛直接证明 | `hard + PENDING` 是合法状态，不是失败 |
| `coarse` | 有界/近似保证，例如 epoch interruption、编译中断 | 不得写成 hard wall-clock deadline |
| `observed` | 仅记录，例如 RSS/native heap、跨主机 resolver 一致性 | 不得作为 guest memory 上限或跨环境保证 |

`hard`/`coarse`/`observed` 表示证据性质，不代表结果；不得把 `coarse`/`observed` 升级为 `hard`，也不得把 `hard + PENDING` 读成 PASS。

## 2. 列定义

| 列 | 要求 |
|---|---|
| `ID` | 唯一、稳定、可从合同引用；行族前缀见各节 |
| `Requirement` | 单一可验证要求；不复制整段合同，只写可检查的断言与边界 |
| `Contract` | HC/HA 精确章节及行号；本文件用 `HC:start-end` / `HA:start-end` 缩写 |
| `Basis` | 既有来源 `path:start-end`；研究、计划或既有报告只作依据，不作本次执行结果 |
| `Class` | `hard / coarse / observed` |
| `Doc Status` | `FROZEN / DOCUMENTED / INCOMPLETE` |
| `Machine Status` | `PENDING / PASS / FAIL`；本文件矩阵行全部 `PENDING` |
| `Owner Phase` | H1/H2/H3/H4、G8-S WP0/WP1/WP2、H0 文档边界或独立 gate |
| `Positive` | 正例输入与期望结果；资源行配套 limit-1/limit/limit+1 控制 |
| `Negative` | 负例及预期拒绝；多个独立拒绝原因拆行，不写“覆盖异常情况” |
| `Invariant` | 失败后的必须保持状态：零写、零执行、零 allocator 消耗、无重试等 |
| `Target` | 未来测试入口或审计方法；全部为未运行目标 |
| `Evidence` | 机器证据路径；H0 未执行，统一写“未运行” |
| `Deviation` | 对应 HL 的 `D-G5H-*`；无则写“无” |

## 3. 引用缩写、证据纪律与阅读规则

| 缩写 | 绝对路径 |
|---|---|
| `HC` | `docs/designs/v29-cordis-harness-contract-2026-12-26.md` |
| `HA` | `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md` |
| `PLAN` | `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md` |
| `T1` | `docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md` |
| `T6` | `docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md` |
| `G5M` | `docs/reviews/v29-g5-conformance-matrix.md` |
| `H5` | `docs/reviews/v29-h5-moonbit-report.md`（HEAD；见历史输入区） |
| `H5B` | `docs/reviews/v29-h5b-moonbit-report.md`（并行记录） |
| `HL` | `docs/reviews/v29-g5h-deviation-ledger.md` |

- 本文件所有 `HC:148-160` 形式均指上表绝对路径的对应行；`HC §5.1` 为章节定位，行号以本文件写作时读取为准。
- **证据纪律：** HC/HA/PLAN 是本次 H0 合同/计划输入，当前工作区未跟踪；本文件只把它们作为合同与计划依据，不作为已提交机器证据。`Evidence` 列只写“未运行”；历史输入区只引用已跟踪报告与提交。
- **H5 纪律：** H5 已提交结论 NO-GO（`git show HEAD:docs/reviews/v29-h5-moonbit-report.md`），另有未提交改写待用户裁决；本文件不读取、不引用、不修改该未提交改写。H5b 条件 GO 是并行记录，不作为 H0 S1 准入依据。
- 每个 MUST 类规则至少一行；多个独立拒绝原因拆行；不得用“解析失败”泛化所有拒绝。
- 不得把预期值写成 observed result；不得从 G5 旧结果推导新的 G5H PASS；不得把 H5 fresh-instance 成功外推为 S1 准入。
- 所有 `Machine Status` 为 `PENDING`；H0 未运行任何目标命令。

## 4. AUTH — 认证、授权、请求身份与冻结依赖

> 覆盖 principal、request replay/conflict、跨身份拼接、冻结 pin、stale、Host 派生身份与 claim token 上下文。Owner：H1/H2。对应 T1 H-01/H-02/H-03/H-04/H-11/H-14。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| AUTH-01 | principal 必须来自已认证连接/Host 上下文；guest 自报的 principal、owner、permit 或 claim_owner 一律拒绝。 | HC §3 / HC:73-98；HC §5.1 / HC:160 | T1:42；T6:88-96 | hard | FROZEN | PENDING | H2 | authenticated session_user 派生 principal，请求不含 principal 字段 → 接受 | guest 注入 `principal="operator"`、`claim_owner`、`permit` → `unknown_field` 或 `unauthorized` | 不提权、不生成 receipt、零权威写 | H2:test_cordis_harness.py | 未运行 | 无 |
| AUTH-02 | 同 principal、同 request_key、同 canonical payload 的请求必须 exact replay；不同 canonical payload 必须 request_conflict。 | HC §9.2 / HC:664-673；HC §7.3 / HC:427 | T1:42 | hard | FROZEN | PENDING | H1/H2 | 同 key 同 bytes → replay，返回原 receipt | 同 key 异 payload → `request_conflict` | 零新写、零 allocator 消耗、不重新执行 | H1:test_g5h_registry.py；H2:test_cordis_harness.py | 未运行 | 无 |
| AUTH-03 | effect、run、external execution 的关联必须联合验证；三个独立合法 ID 不得被拼接成同一执行链。 | HC §3 / HC:98；HC §5.3 / HC:185 | T6:118-126 | hard | FROZEN | PENDING | H2 | 真实 effect/run/external 联合绑定 → 接受 | 三个独立合法 ID 交叉拼接 → `association_unverified` | 零执行、零 settlement、零候选 state 写回 | H2:test_cordis_harness.py | 未运行 | D-G5H-04 |
| AUTH-04 | 调用必须沿冻结 pin 的 provider fiber/episode/epoch/contract/descriptor；不得重新解析 latest provider。 | HC §3 / HC:79；HC §11.2 / HC:769-770 | T1:45；T6:48-56 | hard | FROZEN | PENDING | H2/H3 | 沿冻结 pin 调用 → 接受 | provider 换代后解析 latest → `pin_mismatch` 或 `association_unverified` | 不在新 pin 下执行、不替换冻结依赖 | H2:test_cordis_harness.py；H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| AUTH-05 | 原 claim、generation 或 revision 过期时必须零写拒绝，不得自行递增或自动重试。 | HC §9.2 / HC:673；HC §5.3 / HC:181-183 | T1:52；T6:128-136 | hard | FROZEN | PENDING | H1/H3 | 当前 expected generation/claim → 接受 | stale claim/generation/revision → `stale_claim` / `stale_generation` / `state_conflict` | 零权威写、不自动重试、不新建 attempt | H1:test_g5h_registry.py；H3:test_cordis_harness.py | 未运行 | 无 |
| AUTH-06 | Host admission 在 claim 前拒绝时不得产生 ExecutionResult 或伪造结局。 | HC §7.4 / HC:446；HC §9.2 / HC:673 | HC:446-447 | hard | FROZEN | PENDING | H2 | 合法 admission → 进入执行 | 无效 claim/pin/approval → 拒绝，零执行 | 零执行、零伪造结局、零权威写 | H2:test_cordis_harness.py | 未运行 | 无 |
| AUTH-07 | assoc 字段对 guest 只是摘要；Host 不得从 guest 回传值重新获取 claim/permit/authority token。 | HC §3 / HC:94-98；HC §5.3 / HC:172-185 | HC:94-98；T6:88-96 | hard | FROZEN | PENDING | H2 | Host 构造 assoc，guest 只收到摘要 → 接受 | guest 提交 claim_owner/permit/authority token → `unknown_field` / `unauthorized` | 不从 guest bytes 取凭据、零提权 | H2:test_cordis_harness.py | 未运行 | D-G5H-08 |
| AUTH-08 | stream_id、producer_id、identity_kind、identity_id 必须由 Host 派生；guest/客户端 DTO/业务 output 自报一律拒绝。 | HA §5.1 / HA:170-184；HA §12.2 / HA:480 | HA:182；HA:480 | hard | FROZEN | PENDING | H2/G8-S | Host 派生 `control:<run_id>` / `harness:<attempt_id>` → 接受 | guest 自报 producer_id/stream_id → 拒绝 | 零 stream 写、零身份创建 | H2:test_cordis_harness.py；G8-S:test_stream_append.py | 未运行 | 无 |
| AUTH-09 | append/audit 模式必须由权威事实决定；guest 不得选择 append/audit 或提交可信 event_id/global_seq/producer。 | HC §9.1 / HC:641-660；HC §12.3 / HC:852 | HC:641-660；HC:862 | hard | FROZEN | PENDING | H1 | Host 上下文决定 append/audit → 接受 | guest 选择 audit/append、提交 global_seq/event_id/producer → `refused` / `unknown_field` | 零写入、零 allocator 消耗 | H1:test_g5h_registry.py | 未运行 | 无 |
| AUTH-10 | GatewayDispatch 未显式携带完整 claim token；H2 必须证明 Host 从可信调用上下文绑定原 claim，不能把现有 Protocol 形状当作已接通。 | HC §3 / HC:110；HC §5.3 / HC:185 | T6:78-86；T1:46 | hard | INCOMPLETE | PENDING | H2 | Host 从可信上下文绑定原 token → 接受 | 仅凭 GatewayDispatch 无完整 token 尝试结算 → `refused` / `stale_claim` | 无 token 不结算、不复制 permit、不新建 attempt | H2:test_cordis_harness.py；H2 composition audit | 未运行 | D-G5H-08 |
| AUTH-11 | Harness 的写只能经授权端口提交 command/claim/outcome/evidence/CAS expectation；不得直接 DML Cordis 表或代替其他 authority 写权威状态。 | HC §3 / HC:75-88；HC §16.3 / HC:1106 | T1:55；T6:142-156 | hard | FROZEN | PENDING | H1/H2 | 经端口写入 → 接受 | guest/插件直接 INSERT/UPDATE events/effects/debt/receipt → `unauthorized` | 零直接写、零越权 grant | H1:test_g5h_registry.py；H2:test_cordis_harness.py | 未运行 | 无 |
| AUTH-12 | `call.key` 不是 command idempotency key；request replay 仍由已认证 principal、request key 与 exact canonical command 决定。 | HC §5.4 / HC:203 | HC:203；T1:42 | hard | FROZEN | PENDING | H2 | call.key 与 request_key 分离，正常重放 → replay | 用 call.key 冒充 request key，或同 request key 异 payload → `request_conflict` | 不绕过 replay/conflict 判定 | H2:test_cordis_harness.py | 未运行 | 无 |

## 5. ENV — ENV-01–ENV-30 协议与负例

> 覆盖 HC §15.1 全部 30 条；每条一行，含预期错误码。资源负例配套 limit-1/limit/limit+1 控制；若外层限制先触发，必须记录触发层，不得把不可达 case 记作 PASS。Owner：H2。Target 以 `H2:test_cordis_harness.py` 为主；资源/外层行加 `H2:test_g5_executor_budget.py` 或 `H2:test_wasm_executor.py`。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ENV-01 | 空文档或截断 CBOR 必须以 `malformed_cbor` 拒绝。 | HC §15.1 / HC:962 | HC:958-993 | hard | FROZEN | PENDING | H2 | 合法非空 CBOR map → 解析通过 | 空文档、截断 CBOR → `malformed_cbor` | 零 guest 调用、零权威写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-02 | 顶层或嵌套重复键必须以 `duplicate_key` 拒绝。 | HC §15.1 / HC:963 | HC:958-993 | hard | FROZEN | PENDING | H2 | 唯一键 canonical map → 通过 | 顶层/嵌套重复键 → `duplicate_key` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-03 | 非最短整数或长度编码必须以 `noncanonical_cbor` 拒绝。 | HC §15.1 / HC:964 | HC:958-993 | hard | FROZEN | PENDING | H2 | 最短形式编码 → 通过 | 非最短 int/长度 → `noncanonical_cbor` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-04 | 非 canonical key order 必须以 `noncanonical_cbor` 拒绝。 | HC §15.1 / HC:965 | HC:958-993 | hard | FROZEN | PENDING | H2 | encoded-key ordering 正确 → 通过 | key order 错误 → `noncanonical_cbor` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-05 | indefinite-length item 必须以 `noncanonical_cbor` 拒绝。 | HC §15.1 / HC:966 | HC:958-993 | hard | FROZEN | PENDING | H2 | definite-length → 通过 | indefinite-length → `noncanonical_cbor` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-06 | trailing bytes 必须以 `trailing_bytes` 拒绝。 | HC §15.1 / HC:967 | HC:958-993 | hard | FROZEN | PENDING | H2 | 单文档、无尾随字节 → 通过 | 末尾多余字节 → `trailing_bytes` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-07 | 非法 UTF-8 或非法 CBOR item 必须以 `malformed_cbor` 拒绝。 | HC §15.1 / HC:968 | HC:958-993 | hard | FROZEN | PENDING | H2 | 严格 UTF-8、合法 item → 通过 | 非法 UTF-8 / 非法 item → `malformed_cbor` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-08 | 顶层或嵌套未知字段必须以 `unknown_field` 拒绝。 | HC §15.1 / HC:969 | HC:958-993 | hard | FROZEN | PENDING | H2 | 闭集内键集 → 通过 | 顶层/嵌套额外键 → `unknown_field` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-09 | 缺少必需字段必须以 `missing_field` 拒绝。 | HC §15.1 / HC:970 | HC:958-993 | hard | FROZEN | PENDING | H2 | 全部必需字段存在 → 通过 | 缺少任一必需字段 → `missing_field` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-10 | uint 被 bool、string 或 negative 替代必须以 `invalid_type` 拒绝。 | HC §15.1 / HC:971 | HC:958-993 | hard | FROZEN | PENDING | H2 | 正确 uint 类型 → 通过 | bool/string/negative 替代 → `invalid_type` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-11 | `v=0/2` 或不支持的 output schema 必须以 `unsupported_version` 拒绝。 | HC §15.1 / HC:972 | HC:958-993 | hard | FROZEN | PENDING | H2 | v=1、output schema version=1 → 通过 | v=0/2、其他 output schema → `unsupported_version` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-12 | 未知 kind 或 kind 大小写变化必须以 `invalid_kind` 拒绝。 | HC §15.1 / HC:973 | HC:958-993 | hard | FROZEN | PENDING | H2 | 四个闭集 kind 精确匹配 → 通过 | 未知 kind、大小写变化 → `invalid_kind` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-13 | op 与 kind/descriptor 不匹配必须以 `operation_not_allowed` 拒绝。 | HC §15.1 / HC:974 | HC:958-993 | hard | FROZEN | PENDING | H2 | 冻结 handler op 与 kind/descriptor 一致 → 通过 | op 不匹配/未冻结 → `operation_not_allowed` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-14 | 错误 UUID、错误 digest 或非规范文本必须以 `invalid_value` 拒绝。 | HC §15.1 / HC:975 | HC:958-993 | hard | FROZEN | PENDING | H2 | 小写标准 UUID、64 位小写 hex → 通过 | 大写/URN/短长 hex/非规范文本 → `invalid_value` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-15 | `run_id` 与 `generation` 单独存在必须以 `invalid_value` 拒绝。 | HC §15.1 / HC:976 | HC:958-993 | hard | FROZEN | PENDING | H2 | 两者成对出现或同时省略 → 通过 | 只出现其一 → `invalid_value` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-16 | `fence > attempt` 或 attempt=0 必须以 `invalid_value` 拒绝。 | HC §15.1 / HC:977 | HC:958-993 | hard | FROZEN | PENDING | H2 | fence≤attempt 且 attempt≥1 → 通过 | fence>attempt、attempt=0 → `invalid_value` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-17 | 文档 1 MiB+1、深度 33、节点 65,537 必须按对应资源错误拒绝。 | HC §15.1 / HC:978 | HC:958-993 | hard | FROZEN | PENDING | H2 | limit-1/limit 控制 → 通过 | 1 MiB+1 → `document_too_large`；深度 33 → `depth_exceeded`；节点 65,537 → `node_limit_exceeded` | 资源检查先于无界解析、零执行 | H2:test_cordis_harness.py；H2:test_g5_executor_budget.py | 未运行 | 无 |
| ENV-18 | 内层合法但 G5 native 外层超限时 Host 必须拒绝，零 guest 调用。 | HC §15.1 / HC:979 | HC:958-993 | hard | FROZEN | PENDING | H2 | 外层 limit-1 → 通过 | 外层超限 → Host 拒绝、零 guest 调用；预期 `document_too_large`（记录触发层） | 零 guest 调用、零写 | H2:test_g5_executor_budget.py | 未运行 | 无 |
| ENV-19 | state 65,537 B 或超过冻结预算必须以 `state_too_large` 或预算拒绝。 | HC §15.1 / HC:980 | HC:958-993 | hard | FROZEN | PENDING | H2 | 65,536 B 且预算内 → 通过 | 65,537 B → `state_too_large`；超冻结预算 → `budget_exceeded` | 零候选 state 写回 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-20 | budget 未知键、字段缺失或超上限必须以 schema/预算错误拒绝。 | HC §15.1 / HC:981 | HC:958-993 | hard | FROZEN | PENDING | H2 | 六项合法预算 → 通过 | 未知键 → `unknown_field`；缺字段 → `missing_field`；超上限 → `budget_exceeded` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-21 | `ok` 缺 output 或 `error` 携带 output 必须以 `invalid_response` 拒绝。 | HC §15.1 / HC:982 | HC:958-993 | hard | FROZEN | PENDING | H2 | 合法 ok/error 响应 → 通过 | ok 缺 output、error 携带 output → `invalid_response` | 零候选 state 写回 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-22 | 非成功响应携带 state 必须以 `invalid_response` 拒绝。 | HC §15.1 / HC:983 | HC:958-993 | hard | FROZEN | PENDING | H2 | 非成功响应无 state → 通过 | error/unknown/refused 携带 state → `invalid_response` | 零 state 写回 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-23 | observe 返回 state 或 inverse_hint 必须以 `invalid_response` 拒绝。 | HC §15.1 / HC:984 | HC:958-993 | hard | FROZEN | PENDING | H2 | observe 仅返回允许字段 → 通过 | observe 携带 state/inverse_hint → `invalid_response` | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-24 | 未知 guest error.code 必须以 `invalid_response` 拒绝。 | HC §15.1 / HC:985 | HC:958-993 | hard | FROZEN | PENDING | H2 | 闭集内 guest error.code → 通过 | 未知 code → `invalid_response` | 零映射、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-25 | 非法 inverse_hint 或额外目标参数必须以 `invalid_inverse_hint` 拒绝。 | HC §15.1 / HC:986 | HC:958-993 | hard | FROZEN | PENDING | H2 | 单键 `delete_row`/`dispose_child` 且与冻结 contribution 一致 → 通过 | 额外键/资源地址/错误 op → `invalid_inverse_hint` | 不创建 obligation、不替代 contribution.inverse | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-26 | guest 注入 principal、permit、producer 或 offset 必须以 `unknown_field` 拒绝。 | HC §15.1 / HC:987 | HC:958-993 | hard | FROZEN | PENDING | H2 | 请求不含权威字段 → 通过 | 注入 principal/permit/producer/offset → `unknown_field` | 零提权、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-27 | G5 native envelope 误送 Harness decoder 必须拒绝。 | HC §15.1 / HC:988 | HC:958-993 | hard | FROZEN | PENDING | H2 | Harness v1 envelope → 通过 | G5 native envelope 误送 → `unknown_field`（顶层额外键）；编码不符则 `malformed_cbor` | 零执行、零写 | H2:test_wasm_executor.py | 未运行 | 无 |
| ENV-28 | Harness envelope 误送 G5 native decoder 必须保留原 G5 拒绝。 | HC §15.1 / HC:989 | HC:958-993 | hard | FROZEN | PENDING | H2 | G5 native envelope → 通过 | Harness envelope 误送 → native `malformed_envelope` / public `executor_unwired` | 零执行、不虚构 native 精确原因 | H2:test_wasm_executor.py | 未运行 | 无 |
| ENV-29 | 伪造但格式正确的 effect/run/pin 组合必须以 `association_unverified` 拒绝。 | HC §15.1 / HC:990 | HC:958-993 | hard | FROZEN | PENDING | H2 | 真实联合关联 → 通过 | 伪造关联 → `association_unverified` | 零执行、零 settle | H2:test_cordis_harness.py | 未运行 | 无 |
| ENV-30 | 业务 output 无法满足冻结 tool/listener schema 必须以 `output_schema_mismatch` 拒绝。 | HC §15.1 / HC:991 | HC:958-993 | hard | FROZEN | PENDING | H2 | schema-valid output → 通过 | 不满足冻结 schema → `output_schema_mismatch` | 零候选 state 写回 | H2:test_cordis_harness.py | 未运行 | 无 |

## 6. DIG — CBOR、canonical bytes 与 digest domain

> 覆盖 request/response/input/output/state/binding/budget/snapshot-binding/payload 九个域，以及异域替换、canonical JSON、exact replay 与 guest 提交可信 digest 的拒绝。Owner：H1/H2。对应 T1 H-02。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DIG-01 | `request_digest` 必须使用域前缀 `v29.harness.request.v1\0` 与完整 canonical Harness request CBOR。 | HC §6.3 / HC:332 | HC:326-342 | hard | FROZEN | PENDING | H2 | 同 canonical request → 稳定 digest | 无域/错域/错 bytes → mismatch | 拒绝后再执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-02 | `response_digest` 必须使用域前缀 `v29.harness.response.v1\0` 与完整 canonical Harness response CBOR；无合法 response 时不得合成。 | HC §6.3 / HC:333 | HC:326-342 | hard | FROZEN | PENDING | H2 | 合法 response → 稳定 digest | 无 response 合成 digest、错域 → mismatch | 零伪造 response、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-03 | `input_digest` 必须使用域前缀 `v29.harness.input.v1\0` 与 `call.input` 原始字节。 | HC §6.3 / HC:334 | HC:326-342 | hard | FROZEN | PENDING | H2 | 原始 input bytes → 稳定 digest | 与 Cordis effect input_digest 混用 → reject | 零混淆、零执行 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-04 | `output_digest` 必须使用域前缀 `v29.harness.output.v1\0` 与成功 `output` 原始字节；零长度也要计算。 | HC §6.3 / HC:335 | HC:326-342 | hard | FROZEN | PENDING | H2 | 成功 output（含零长度）→ 稳定 digest | 失败时伪造成功 output → reject | 零伪造成功、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-05 | `state_digest` 必须使用域前缀 `v29.harness.state.v1\0` 与 snapshot 原始字节。 | HC §6.3 / HC:336 | HC:326-342 | hard | FROZEN | PENDING | H3 | 有 snapshot → 稳定 digest | 把 revision 当 digest → reject | 零错误 state 写回 | H3:test_cordis_harness.py | 未运行 | 无 |
| DIG-06 | `binding_digest` 必须使用域前缀 `v29.harness.binding.v1\0`，输入为 Host 冻结归因对象；guest 不得提交。 | HC §6.3 / HC:337；HC §6.4 / HC:344-384 | HC:344-384 | hard | FROZEN | PENDING | H2 | Host 完整对象 → 稳定 digest | 缺字段、guest 提交、attempt/fence 不匹配 → reject | 零执行、零伪造归因 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-07 | `budget_digest` 必须使用域前缀 `v29.harness.budget.v1\0` 与实际生效 profile budget 的 canonical JSON。 | HC §6.3 / HC:338 | HC:326-342 | hard | FROZEN | PENDING | H2 | 生效 budget → 稳定 digest | 用 guest 自报 budget → reject | 零预算升级、零执行 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-08 | `snapshot_binding_digest` 必须使用域前缀 `v29.harness.snapshot-binding.v1\0` 与稳定 fiber/episode/epoch/artifact/ABI/contract/descriptor 身份。 | HC §6.3 / HC:339 | HC:326-342 | hard | FROZEN | PENDING | H3 | 稳定身份 → 稳定 digest | 用 attempt binding_digest 替代 → reject | 零 snapshot 身份混淆 | H3:test_cordis_harness.py | 未运行 | 无 |
| DIG-09 | `payload_digest` 沿用 Cordis canonical JSON（UTF-8、键排序、紧凑、安全整数、拒绝浮点/指数/重复键），不得用 response_digest 替代。 | HC §6.3 / HC:340；HC §6.2 / HC:320-324 | HC:320-324 | hard | FROZEN | PENDING | H1 | 合法 event payload → 稳定 digest | 浮点/指数/重复键/response_digest 替代 → reject | 零 event 写、零 digest 伪造 | H1:test_g5h_registry.py | 未运行 | 无 |
| DIG-10 | 不同 digest 域不得互相替代：G5 raw commitment、Harness digest、Cordis effect input_digest、process descriptor digest、event payload_digest 各自独立。 | HC §6.3 / HC:342；HC §6.5 / HC:388 | HC:342；HC:388 | hard | FROZEN | PENDING | H1/H2 | 各域各自计算 → 通过 | 跨域替换 → reject | 零跨域接受、零写 | H2:test_cordis_harness.py；H1:test_g5h_registry.py | 未运行 | 无 |
| DIG-11 | CBOR 必须满足 `v29-cbor-profile-v1`：非空 map、text key、definite-length、shortest-form、无重复/未知键、无浮点/tag/null/负整数、≤1 MiB、深度≤32、节点≤65,536、无 trailing bytes、严格 UTF-8。 | HC §6.1 / HC:299-318 | HC:299-318 | hard | FROZEN | PENDING | H2 | canonical v1 文档 → 通过 | 非 canonical/indefinite/trailing/duplicate/unknown/float → 对应 code | 零执行、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-12 | Harness event payload 必须使用 Cordis canonical JSON，而不是 CBOR；不得把 JSON 规则套到 CBOR，也不得把 CBOR 套到 event payload。 | HC §6.2 / HC:320-324 | HC:320-324 | hard | FROZEN | PENDING | H1/H2 | canonical JSON event → 通过 | CBOR event payload、非 canonical JSON → reject | 零 event 写 | H1:test_g5h_registry.py | 未运行 | 无 |
| DIG-13 | exact replay 必须比较冻结身份与相应 canonical 数据，不能只比较一个跨域 digest；原 bytes 不可恢复时不得合成回复。 | HC §6.5 / HC:388；HC §9.2 / HC:664 | HC:388；HC:664 | hard | FROZEN | PENDING | H1/H2 | 同身份同 canonical 数据 → replay | 同 digest 异 canonical bytes → conflict | 零新写、零合成回复 | H1:test_g5h_registry.py | 未运行 | 无 |
| DIG-14 | guest 提交可信 `event_id`、`global_seq`、`payload_digest`、`producer_id` 或 snapshot revision 必须拒绝。 | HC §6.3 / HC:337-340；HC §8.3 / HC:493 | HC:288；HC:493 | hard | FROZEN | PENDING | H1/H2 | 权威字段由 Host/写者产生 → 通过 | guest 提交可信 digest/序号/revision → `unknown_field` / `refused` | 零伪造权威字段、零写 | H2:test_cordis_harness.py | 未运行 | 无 |
| DIG-15 | `binding_digest` 对象的条件字段（run/pin/S1/S3/inverse/teardown）必须成对或按条件出现，不得 S1/S3 混用。 | HC §6.4 / HC:366-382 | HC:344-384 | hard | FROZEN | PENDING | H2/H4 | 按 profile/操作提供条件字段 → 通过 | 缺条件字段、S1 出现 S3 字段、S3 缺字段 → `invalid_value` | 零执行、零错误归因 | H2:test_cordis_harness.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| DIG-16 | S1 的 `logical_artifact_id` 使用实际 G5 catalog UUID，不得冒充设计中的 SHA-256 digest，也不得从 UUID 推导虚构 digest；H2 必须证明真实 catalog ID、descriptor identity 与 digest 的绑定。 | HC §5.2 / HC:166-170；HC §6.3 / HC:342 | HC:166-170 | hard | INCOMPLETE | PENDING | H2 | 实际 catalog UUID + 真实 descriptor/digest 绑定 → 通过 | 把 UUID 当 digest、虚构 digest、catalog ID 与 descriptor 不一致 → reject | 零虚构 digest、零身份混淆 | H2:test_cordis_harness.py | 未运行 | D-G5H-09 |

## 7. ATT — 七事件、四迁移图、late audit 与 fold

> 覆盖七个 event kind、P1–P7 阶段目录、四个合法迁移图（dispatch/inverse/teardown/observe）、audit-only 终态与显式 fold。Owner：H1/H3；H2 负责 S1 真实 G5 关联。对应 T1 H-02/H-06/H-07。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ATT-01 | attempt event kind 闭集精确为七种；observe 不得注册为第八个 attempt event。 | HC §8.2 / HC:476；HA §3.1 / HA:97 | HC:471-489；HA:92-100 | hard | FROZEN | PENDING | H1 | 七种 kind 均被 validator 接受 | 第八种/observe event/未知 kind → `invalid_value` / `refused` | 零 event 写 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-02 | `entity_seq` 是同一 attempt 已接受事件的连续序号，从 1 开始；阶段编号 P1–P7 不等于 entity_seq。 | HC §8.2 / HC:479-489；HA §5.2 / HA:186-198 | HC:479-489 | hard | FROZEN | PENDING | H1 | 连续 1..n 事件 → 通过 | 跳号、从 0 开始、用阶段号当 seq → `sequence_gap` / `invalid_transition` | 零跳号写、零 allocator 消耗 | H1:test_g5h_registry.py | 未运行 | D-G5H-02 |
| ATT-03 | `prepared` 必须携带 profile、logical_artifact_id、abi_version、contract_digest、descriptor_digest、budget_digest、state_revision；有 snapshot 时带 state_digest。 | HC §8.4 / HC:525；HC §8.3 / HC:495-519 | HC:495-525 | hard | FROZEN | PENDING | H1 | 完整 prepared payload → 接受 | 缺必需字段、有 snapshot 缺 state_digest → `missing_field` / `invalid_value` | 零 event 写 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-04 | `dispatched` 必须携带 execution_lane（g5/v25）；仅 V25 可带 boundary_digest。 | HC §8.4 / HC:526 | HC:526-536 | hard | FROZEN | PENDING | H1 | lane 与 profile 一致 → 接受 | 缺 lane、S1 带 boundary_digest、lane 与 profile 不一致 → `invalid_value` | 零 event 写 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-05 | `settled` 必须携带 outcome 与 audit_only；成功 outcome 必须有 output_digest；audit_only 不得携带 state 写回。 | HC §8.4 / HC:527；HC §8.5 / HC:555 | HC:527；HC:555 | hard | FROZEN | PENDING | H1 | 合法 settled（含 audit_only）→ 接受 | 缺 outcome/audit_only、succeeded 无 output_digest、audit_only 带 state 写回 → `invalid_value` | 零 event 写、零第二份 settlement | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-06 | `unknown` 必须携带 reason_code、debt_id、debt_kind；不得伪造确定成功。 | HC §8.4 / HC:528 | HC:528；HC:546-551 | hard | FROZEN | PENDING | H1 | 合法 unknown + debt → 接受 | 缺 debt 引用、伪造成功 → `missing_field` / `invalid_value` | 零 unknown 改写、零 debt 漏建 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-07 | `inverse_started` 必须携带 inverse_op 与 inverse_digest；不得重复追加 dispatched。 | HC §8.4 / HC:529 | HC:529-541 | hard | FROZEN | PENDING | H3 | inverse_started + 匹配 digest → 接受 | 缺字段、digest 与 contribution 不一致、重复 dispatched → `invalid_value` / `invalid_transition` | 零 event 写、零重复执行 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| ATT-08 | `inverse_done` 必须携带 inverse_op、result、audit_only；failed 必须有 reason_code/debt_id，不得写成 released。 | HC §8.4 / HC:530 | HC:530-544 | hard | FROZEN | PENDING | H3 | applied 或 failed+debt → 接受 | failed 缺 reason/debt、failed 当 released、缺 audit_only → `invalid_value` | 零虚假 released、零 debt 漏建 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| ATT-09 | `torn_down` 必须携带 result 与 audit_only；failed 必须有 reason_code/debt_id，不得写成 applied。 | HC §8.4 / HC:531 | HC:531-544 | hard | FROZEN | PENDING | H3 | applied 或 failed+debt → 接受 | failed 缺 reason/debt、failed 当 applied → `invalid_value` | 零虚假 applied、零 debt 漏建 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| ATT-10 | 正常 dispatch 迁移图：prepared → dispatched → settled；不得跳过 dispatched 伪造成功。 | HC §8.6 / HC:559-571 | HC:557-571 | hard | FROZEN | PENDING | H1 | 三事件合法链 → 接受 | prepared → settled 成功、跳号 → `invalid_transition` | 零非法链、零 event 写 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-11 | dispatch 允许 prepared → unknown；prepared 后崩溃不得伪造成功。 | HC §8.6 / HC:562-568 | HC:557-571 | hard | FROZEN | PENDING | H1 | prepared → unknown + debt → 接受 | prepared 后直接 settled 成功 → `invalid_transition` | 零伪造成功、零自动重发 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-12 | dispatch 允许 prepared → dispatched → unknown；unknown 后不得追加普通 settled。 | HC §8.6 / HC:564-568 | HC:557-571 | hard | FROZEN | PENDING | H1 | prepared → dispatched → unknown → 接受 | unknown 后普通 settled → `terminal_immutable` | 零覆盖 unknown、零第二份结局 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-13 | `prepared → settled` 仅允许可信 pre-dispatch 非执行/取消事实；不得伪造“未记录 dispatched 的成功”，也不得冒充 V25 known_not_sent。 | HC §8.6 / HC:568-571 | HC:568-571 | hard | FROZEN | PENDING | H1/H2 | 可信 pre-dispatch 非执行/取消 + 证据 → 接受 | 无证据成功、伪造 known_not_sent → `invalid_transition` / `refused` | 零伪造执行事实、零错误标签 | H1:test_g5h_registry.py；H2:test_cordis_harness.py | 未运行 | 无 |
| ATT-14 | inverse 迁移图：prepared → inverse_started → inverse_done(applied 或 failed+debt) 或 unknown；inverse_started 不再追加 dispatched。 | HC §8.6 / HC:573-583 | HC:573-583 | hard | FROZEN | PENDING | H3 | 合法 inverse 链 → 接受 | inverse_done 无 started、重复 apply、非法转移 → `invalid_transition` | 零重复 inverse、零虚假 released | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| ATT-15 | teardown 迁移图：prepared → dispatched → torn_down(applied 或 failed+debt) 或 unknown；torn_down 必须经 dispatched。 | HC §8.6 / HC:585-595 | HC:585-595 | hard | FROZEN | PENDING | H3 | 合法 teardown 链 → 接受 | torn_down 无 dispatched、failed 当 applied → `invalid_transition` | 零虚假清理成功 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| ATT-16 | observe 只读观察已有权威快照/attempt；不创建执行 attempt、不改变业务状态、claim、delivery、debt、producer 或 stream。 | HC §8.6 / HC:597-605；HC §8.1 / HC:467 | HC:597-605 | hard | FROZEN | PENDING | H3 | 观察已有快照/attempt → 返回观察或拒绝 | observe 创建 attempt event、permit 或写状态 → `refused` | 零执行授权、零写 | H3:test_cordis_harness.py | 未运行 | 无 |
| ATT-17 | 唯一额外 terminal 后事件是对应操作的 audit-only completion：dispatch unknown → settled(audit_only=true)，inverse unknown → inverse_done(audit_only=true)，teardown unknown → torn_down(audit_only=true)。 | HC §8.7 / HC:607-617 | HC:607-617 | hard | FROZEN | PENDING | H1/H3 | unknown + 可信迟到证据 → audit-only 接受 | 普通 settled 覆盖 unknown、非 unknown 追加 audit-only → `terminal_immutable` / `invalid_transition` | 零 unknown 覆盖、零第二份 settlement | H1:test_g5h_registry.py；H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| ATT-18 | 每个 attempt 最多一条对应 terminal late-audit annotation；相同证据重复 exact replay，不同证据同槽 conflict；不得创建新 claim/permit/outcome。 | HC §8.7 / HC:617 | HC:617 | hard | FROZEN | PENDING | H1/H3 | 重复同证据 → replay；不同证据 → `event_conflict` | 两条 late audit、伪造新执行 → `event_conflict` / `refused` | 零新 claim、零覆盖 unknown | H1:test_g5h_registry.py | 未运行 | D-G5H-03 |
| ATT-19 | fold 必须显式按 entity_seq ASC；第一条为 prepared 且 seq=1；后续连续；公共身份逐条匹配；每条通过合法迁移表。 | HC §8.8 / HC:619-635 | HC:619-635 | hard | FROZEN | PENDING | H1 | 合法链 fold → 正确状态 | 缺首条/跳号/重复/跨身份/非法转移 → `integrity_error` | 停止自动执行、零猜测 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-20 | fold 必须派生 operation、identity、execution_state、outcome、cleanup_result、debt_ids、last_entity_seq、late_audit、projection_state；不得用最大 seq 猜状态。 | HC §8.8 / HC:623-633 | HC:623-633 | hard | FROZEN | PENDING | H1 | 合法链 → 各派生字段正确 | max(entity_seq) 所在行 kind 当状态 → 错误 fold | 零状态猜测 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-21 | 缺事件、跳号、重复语义槽、跨身份引用或非法转移必须返回 `integrity_error`，停止自动执行。 | HC §8.8 / HC:635 | HC:635 | hard | FROZEN | PENDING | H1 | 合法链 → 无 integrity_error | 缺事件/跳号/重复槽/跨身份/非法转移 → `integrity_error` | 停止自动执行、零自动修复 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-22 | 合法链在已列分支与至多一条 late audit 下最多四条事件；fold 单 attempt O(n)、额外状态 O(1)。 | HC §8.8 / HC:635 | HC:635 | hard | FROZEN | PENDING | H1 | 四事件合法链 → 接受 | 超过一条 late audit、五事件链 → `integrity_error` | 零超长链、零第二份状态表 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-23 | 公共字段（harness_attempt_id、effect_id、request_kind、fiber/episode/epoch、attempt、fence、binding_digest、request_digest、input_digest）在 attempt 生命周期内不可变化。 | HC §8.3 / HC:519 | HC:491-519 | hard | FROZEN | PENDING | H1 | 逐事件身份一致 → 接受 | 后续事件改变公共身份 → `invalid_value` / `integrity_error` | 零身份漂移、零写 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-24 | state 写回字段只允许成功且实际 CAS 已提交的 dispatch；audit_only、observe、inverse、teardown、失败结局禁止 state 写回。 | HC §8.4 / HC:527；HC §8.5 / HC:555 | HC:527；HC:555 | hard | FROZEN | PENDING | H1/H3 | 成功 dispatch + CAS 提交 → state 字段成对 | 失败/observe/inverse/teardown/audit_only 携带 state 字段 → `invalid_value` | 零错误 state 写回 | H1:test_g5h_registry.py；H3:test_cordis_harness.py | 未运行 | 无 |
| ATT-25 | unknown 必须带 debt；inverse_done/torn_down 的 result=failed 必须带 reason_code/debt_id；debt 引用不等于已解决。 | HC §8.4 / HC:528-531；HC §8.5 / HC:555 | HC:528-555 | hard | FROZEN | PENDING | H1/H3 | 合法失败/unknown + debt → 接受 | 缺 reason/debt、把 debt 引用当 resolved → `missing_field` / `invalid_value` | 零虚假成功、零漏建 debt | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-26 | succeeded 必须有通过业务校验的 output_digest；零长度 output 也要计算摘要。 | HC §8.4 / HC:527；HC §8.5 / HC:555 | HC:527；HC:555 | hard | FROZEN | PENDING | H1/H2 | 零长度/非零 output 均有 digest → 接受 | succeeded 无 output_digest、零长度缺 digest → `invalid_value` | 零伪造成功 output | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-27 | 有合法 guest response 时保存 response_digest；没有合法 response 时不得合成。 | HC §8.5 / HC:555 | HC:555 | hard | FROZEN | PENDING | H1/H2 | 合法 response → 对应 digest | 无 response 合成 digest → `invalid_value` | 零合成回复 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-28 | S1 有真实 G5 receipt 时必须保存 step_execution_id；pre-guest refusal 不得伪造 step ID。 | HC §8.5 / HC:555 | HC:555 | hard | FROZEN | PENDING | H1/H2 | 真实 G5 receipt → step_execution_id 匹配 | 伪造 step ID、pre-guest refusal 带 step ID → `invalid_value` | 零伪造 receipt 关联 | H2:test_cordis_harness.py | 未运行 | 无 |
| ATT-29 | 条件字段必须按 run/S1/S3/inverse/teardown/pin 出现：run_id+driving_generation、build_id、external_execution_id+external_obligation_id、origin_effect_id+contribution_id+contribution_seq、pin_id。 | HC §8.3 / HC:510-517 | HC:510-519 | hard | FROZEN | PENDING | H1 | 条件满足时字段齐全 → 接受 | 条件字段缺失/单独出现/错误 profile 出现 → `missing_field` / `invalid_value` | 零错误归因、零写 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-30 | profile 与 execution_lane 必须一致（s1_wasm/g5、s3_process/v25）；S3 仅 H4 获准后启用。 | HC §8.4 / HC:535-536 | HC:535-536 | hard | FROZEN | PENDING | H1/H2/H4 | 一致 profile/lane → 接受 | s1_wasm+v25、s3_process+g5、未获准 S3 → `invalid_value` / `profile_not_admitted` | 零错误 lane 执行 | H1:test_g5h_registry.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| ATT-31 | 恢复原因必须属于闭集：prepared_interrupted、dispatch_interrupted、receipt_unavailable、settlement_interrupted、late_evidence、inverse_failed、teardown_failed、restore_ambiguous。 | HC §8.4 / HC:551 | HC:551 | hard | FROZEN | PENDING | H1 | 闭集内 reason → 接受 | 任意字符串/未知 reason → `invalid_value` | 零任意扩展 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-32 | state_revision_after 与 state_digest_after 必须成对出现，且仅用于成功、实际 CAS 已提交的 dispatch。 | HC §8.5 / HC:555 | HC:555 | hard | FROZEN | PENDING | H1/H3 | 成功 CAS 后成对 → 接受 | 只出现其一、失败/audit_only 出现 → `invalid_value` | 零半份 state 事实 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-33 | settled/inverse_done/torn_down 必须携带 JSON boolean audit_only；缺失或非 bool 拒绝。 | HC §8.4 / HC:545 | HC:545 | hard | FROZEN | PENDING | H1 | audit_only=true/false → 接受 | 缺失、字符串、整数 → `invalid_value` | 零歧义终态 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-34 | outcome 闭集为 succeeded/failed/not_sent/cancelled；result 闭集为 applied/failed。 | HC §8.4 / HC:543-544 | HC:543-544 | hard | FROZEN | PENDING | H1 | 闭集值 → 接受 | 其他值 → `invalid_value` | 零任意结局 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-35 | debt_kind 闭集为 execution/dispatch/inverse/cleanup/settlement。 | HC §8.4 / HC:546 | HC:546 | hard | FROZEN | PENDING | H1/H3 | 闭集值 → 接受 | 其他值 → `invalid_value` | 零错误 debt 分类 | H1:test_g5h_registry.py | 未运行 | 无 |
| ATT-36 | inverse 的 prepared 必须携带 inverse_op/inverse_digest；inverse_digest 必须等于原 contribution 已验证 digest。 | HC §8.4 / HC:525；HC §8.5 / HC:555 | HC:525；HC:555 | hard | FROZEN | PENDING | H3 | 与 contribution 一致 → 接受 | 缺字段、digest 不一致 → `missing_field` / `invalid_value` | 零错误 inverse 执行 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |

## 8. IDEM — 幂等、重复、冲突、跳号与过期 token

> 覆盖同授权不同 UUID、重复事件、不同 payload、跳号、过期 token、ACK loss、并发 prepare、新 attempt 授权与 late-audit/inverse 重放。Owner：H1；H4 负责 S3 重试边界。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| IDEM-01 | 同一授权身份（effect+attempt+fence+request_kind+target identity）只能创建一个 attempt；不同 UUID 不得绕过。 | HC §8.1 / HC:469；HC §9.2 / HC:673 | HC:469；HC:673 | hard | FROZEN | PENDING | H1 | 同授权 → 返回既有 harness_attempt_id | 新 UUID 重用同授权 → 返回既有 identity 或 `attempt_conflict` | 只有一个 attempt、零重复执行 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-02 | 重复事件（同身份、同槽位、同 canonical payload）必须 exact replay，零新写。 | HC §9.2 / HC:664-673；HA §6.1 / HA:206-216 | HC:664-673；HA:206-216 | hard | FROZEN | PENDING | H1 | 重复 prepared/settled → replay | 同槽同 payload 生成新事件 → fail | 零新 event/entry、零 allocator 消耗 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-03 | 同槽位不同 payload 必须 `event_conflict`，不得覆盖既有事实。 | HC §9.2 / HC:673 | HC:673 | hard | FROZEN | PENDING | H1 | 不同槽位合法事件 → 接受 | 同槽异 payload → `event_conflict` | 零覆盖、零新写 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-04 | expected seq 超过下一位置必须 `sequence_gap` 拒绝，不得预占。 | HC §9.2 / HC:673；HA §6.1 / HA:211 | HC:673；HA:211 | hard | FROZEN | PENDING | H1 | 下一合法 seq → 接受 | 跳号 → `sequence_gap` | 零 offset 预占、零 allocator 消耗 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-05 | 过期/失效 claim 的追加必须 `stale_claim` 零写；不得恢复旧 claim 继续执行。 | HC §9.2 / HC:673 | HC:673 | hard | FROZEN | PENDING | H1/H2 | 当前 claim → 接受 | 过期 token/stale claim → `stale_claim` | 零权威写、零重试 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-06 | 终态后再次要求普通 settlement 必须 `terminal_immutable`；不得创建第二份结局。 | HC §9.2 / HC:673 | HC:673 | hard | FROZEN | PENDING | H1 | 首次普通终态 → 接受 | 终态后普通 settlement → `terminal_immutable` | 零第二份结局、零写 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-07 | ACK loss 只允许重读既有事实；不得重新执行 guest/process。 | HC §9.2 / HC:664；HA §6.2 / HA:220 | HC:664；HA:220 | hard | FROZEN | PENDING | H1/H4 | 提交后 ACK 丢失 → 重读已提交链 | ACK loss 触发重新执行 → fail | 零重复执行、零新 identity | H1:test_g5h_registry.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| IDEM-08 | 同一授权的并发 prepare 必须在同一权威锁上串行化，只产生一个 prepared。 | HC §8.1 / HC:469 | HC:469 | hard | FROZEN | PENDING | H1 | 串行 prepare → 一个 prepared | 两个并发 prepare → 一个成功、一个 replay/attempt_conflict | 只有一个 attempt、零双执行 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-09 | request key 与 call.key 分离；不得把 call.key 当 command idempotency key。 | HC §5.4 / HC:203；HC §9.2 / HC:673 | HC:203；HC:673 | hard | FROZEN | PENDING | H2 | 两者独立 → 正常 replay | 用 call.key 冒充 request key、同 key 异 payload → `request_conflict` | 不绕过 replay/conflict | H2:test_cordis_harness.py | 未运行 | 无 |
| IDEM-10 | 新 attempt 必须新 UUID、新 producer、seq=1、引用 supersedes_attempt_id 且满足独立授权；send_uncertain 不得自动新 attempt。 | HA §6.3 / HA:226；HC §8.4 / HC:539 | HA:226；HC:539 | hard | FROZEN | PENDING | H1/H4 | 独立授权新 attempt → 接受 | 同授权新 UUID、send_uncertain 自动重试 → `refused` / `attempt_conflict` | 零自动重试、零重复执行 | H1:test_g5h_registry.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| IDEM-11 | 相同 late-audit 证据重复必须 replay；不同证据同槽必须 conflict。 | HC §8.7 / HC:617 | HC:617 | hard | FROZEN | PENDING | H1/H3 | 同证据重复 → replay | 不同证据 → `event_conflict` | 零覆盖 unknown、零第二份审计 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-12 | 已处理 contribution seq 的 inverse 只能 replay，不得重复 apply；空 contribution 不伪造 inverse。 | HC §11.1 / HC:763 | HC:763 | hard | FROZEN | PENDING | H3 | 同 seq 重复 → replay | 重复 apply、空集合伪造 inverse → fail | 零重复 apply、零伪造事件 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| IDEM-13 | 非 committed（replay/conflict/stale/refused）不得消耗新 event allocator 序号或推进 producer。 | HC §9.2 / HC:673；HA §6.4 / HA:230 | HC:673；HA:230 | hard | FROZEN | PENDING | H1 | 合法 committed → 一个 allocator 序号 | replay/conflict/stale/refused 消耗序号 → fail | 零 allocator 消耗、零 producer 推进 | H1:test_g5h_registry.py | 未运行 | 无 |
| IDEM-14 | exact replay 可在原 claim 失效后返回历史事实，但不恢复旧 claim、不获得继续追加权限。 | HC §9.2 / HC:664 | HC:664 | hard | FROZEN | PENDING | H1 | 已授权只读历史身份 → replay | stale claim 借 replay 继续追加 → `stale_claim` | 零恢复旧 claim、零追加权限 | H1:test_g5h_registry.py | 未运行 | 无 |

## 9. CR — 崩溃窗口 CR-01–CR-14

> 覆盖 HC §9.4 全部崩溃窗口。H1 必须覆盖全部窗口并证明非 committed 不消耗 allocator、不推进 producer；H2/H3/H4 负责各自事务/执行链。Positive 为无崩溃控制路径，Negative 为崩溃注入。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CR-01 | prepared 提交前崩溃：重读 authority 确认是否已有 prepared，不得把 ACK 丢失当不存在。 | HC §9.4 / HC:700 | HC:696-715 | hard | FROZEN | PENDING | H1 | 正常 prepared 提交 | 提交前崩溃 + 重读 → 无 prepared 或 replay | 不重复执行、不新建 attempt | H1:test_g5h_registry.py | 未运行 | 无 |
| CR-02 | prepared 已提交、无后续事实：等 owner 停止或 lease expiry+grace；无确定结局则 unknown+debt，禁止自动重发。 | HC §9.4 / HC:701 | HC:696-715 | hard | FROZEN | PENDING | H1 | 正常后续事件 | prepared 后崩溃、lease 过期 → unknown+debt | 零自动重发、零假成功 | H1:test_g5h_registry.py | 未运行 | 无 |
| CR-03 | G5 已返回、T2 未提交：重读事务结果；回滚后无法确认按未决 attempt 恢复；不得用进程内返回值冒充持久 receipt。 | HC §9.4 / HC:702 | HC:696-715 | hard | FROZEN | PENDING | H2 | 正常 T2 提交 | G5 返回后崩溃、回滚 → 未决恢复 | 零假 receipt、零重复执行 | H2:test_cordis_harness.py | 未运行 | 无 |
| CR-04 | G5 receipt 与 terminal 同事务提交、ACK 丢失：读取已提交链并 replay；不得再次 execute_step。 | HC §9.4 / HC:703 | HC:696-715 | hard | FROZEN | PENDING | H2 | 同事务提交 | ACK 丢失 → 读取已提交链 replay | 零二次 execute_step | H2:test_cordis_harness.py | 未运行 | 无 |
| CR-05 | 存在孤立 G5 receipt、缺可信关联：quarantine/debt；只能使用可证明的历史关联，不得按 PID/时间/相同 input 猜测。 | HC §9.4 / HC:704 | HC:696-715 | hard | FROZEN | PENDING | H2 | 可信关联 receipt | 孤立 receipt → quarantine/debt | 零猜测、零错误 settle | H2:test_cordis_harness.py | 未运行 | 无 |
| CR-06 | 外部 obligation planned、无已确认 claim：由既有 service/reconciler 依 CAS 分类；Harness 不得自行推断未发送。 | HC §9.4 / HC:705 | HC:696-715 | hard | FROZEN | PENDING | H4 | 正常 obligation claim | planned 无 claim → service 分类 | 零 Harness 推断 not_sent | H4:test_cordis_harness_process.py | 未运行 | 无 |
| CR-07 | V25 boundary 已提交、动作结局未知：reconcile original；未知则 unknown+debt；不得自动重启进程。 | HC §9.4 / HC:706 | HC:696-715 | hard | FROZEN | PENDING | H4 | 正常 boundary/outcome | boundary 后崩溃 → reconcile/unknown+debt | 零自动重启、零重复动作 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| CR-08 | V25 settled、Cordis 未投影：优先 SettlementProjectionWriter，零外部动作；不得重新执行。 | HC §9.4 / HC:707 | HC:696-715 | hard | FROZEN | PENDING | H4 | 正常投影 | settled 后投影崩溃 → 补投影 | 零外部动作、零重执行 | H4:test_cordis_harness_process.py；H2:test_settlement_projection.py | 未运行 | 无 |
| CR-09 | V25 responded、ToolResultRecord 缺失：停止 projection，追加 settlement debt/quarantine；不得伪造 response 或改原 outcome。 | HC §9.4 / HC:708 | HC:696-715 | hard | FROZEN | PENDING | H4 | 正常 response/record | record 缺失 → debt/quarantine | 零伪造 response、零改 outcome | H4:test_cordis_harness_process.py | 未运行 | 无 |
| CR-10 | unknown 后迟到可信 completion：events-only late audit；不得覆盖 unknown。 | HC §9.4 / HC:709 | HC:696-715 | hard | FROZEN | PENDING | H1/H3 | 正常 unknown 结局 | 迟到 completion → audit_only 追加 | 零 unknown 覆盖、零第二份 settlement | H1:test_g5h_registry.py；H3:test_cordis_harness_inverse.py | 未运行 | D-G5H-03 |
| CR-11 | inverse_started 后崩溃：检查权威后置条件、receipt 与原 attempt；无法确认则 inverse debt；不得自动重复 inverse。 | HC §9.4 / HC:710 | HC:696-715 | hard | FROZEN | PENDING | H3 | 正常 inverse 完成 | inverse_started 后崩溃 → 后置条件/债务 | 零自动重复 inverse、零假 released | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| CR-12 | teardown 失败或取消：cleanup debt，保持 barrier 限制；不得伪造 torn_down(applied)。 | HC §9.4 / HC:711 | HC:696-715 | hard | FROZEN | PENDING | H3 | 正常 teardown 完成 | teardown 失败/取消 → cleanup debt | 零假 applied、barrier 保持 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| CR-13 | PG restore 或 owner generation 不连续：默认关闭 dispatch，在恢复世代完成对账；不得以缺行推断 not_sent。 | HC §9.4 / HC:712 | HC:696-715 | hard | FROZEN | PENDING | H4 | 正常 restore 对账 | restore/owner generation 跳变 → 关闭 dispatch、对账 | 零缺行推断 not_sent、零重复动作 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| CR-14 | allocator/entry/event 任一步失败：全事务 rollback；不得保留半份投影。 | HC §9.4 / HC:713 | HC:696-715 | hard | FROZEN | PENDING | H1/H2 | 正常同事务提交 | allocator/entry/event 失败 → 全回滚 | 零半份投影、零 allocator 消耗 | H1:test_g5h_registry.py；H2:test_cordis_harness.py | 未运行 | 无 |

## 10. MIG — 17→18→19、profile 闭包与 legacy 不变

> 覆盖当前基线 16/17、WP1 注册 17、H1 注册 18、19 为 unknown probe、6 deferred、legacy profile 不变、17 独立安装、18 显式依赖 17、两轮 accept 与共享文件串行。Owner：H1/G8-S WP1。对应 D-G5H-07。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| MIG-01 | 当前基线必须是 catalog max 16、unknown probe 17、`g5` 精确 `1–5,7–16`、版本 6 deferred。 | HC §12.1 / HC:800-826；HA §10.1 / HA:349-351 | HC:800-826；HA:349-351 | hard | FROZEN | PENDING | H1 | 当前基线只读核对 → 一致 | 6 被加载、probe 不是 17、g5 多版本 → fail | 不修改已发布 1–16 | H1:test_g5_registry.py | 未运行 | 无 |
| MIG-02 | G8-S WP1 注册 17 后：catalog max 17、unknown probe 18、既有 profile+g8s。 | HC §12.1 / HC:803；HA §10.2 / HA:358 | HC:803；HA:358 | hard | FROZEN | PASS | G8-S WP1 | 17 真实注册、probe=18 → 通过 | 17 未注册、probe 仍 17、g8s 缺失 → fail | 17 可独立安装 | v29/tests/test_stream_registry.py | 172 cases + accept g8s ×2（27c93c5f） | 无 |
| MIG-03 | G5H H1 注册 18 后：catalog max 18、unknown probe 19、g5h 精确 `1–5,7–18`（含完整 g8s）。 | HC §12.1 / HC:804；HA §10.2 / HA:359 | HC:804；HA:359 | hard | FROZEN | PASS | H1 | 18 真实注册、probe=19、g5h 精确 → 通过 | g5h 缺 17/18、probe 仍 18、g5h 多余版本 → fail | 不污染 g5/g8s | H1:test_g5h_registry.py | v29/tests/test_harness_registry.py | 204 cases + g5h accept ×2（450234ef） | 无 |
| MIG-04 | 17 必须能独立安装，不依赖尚不存在的 18；18 显式依赖 17；两者不得循环依赖。 | HC §12.1 / HC:818；HA §10.3 / HA:383 | HC:818；HA:383 | hard | FROZEN | PENDING | H1/G8-S | 17 单独安装 → 通过；18 依赖 17 → 通过 | 17 依赖 18、18 无 17 安装、循环依赖 → fail closed | 零循环、零提前依赖 | H1:test_g5h_registry.py；G8-S:test_stream_contract.py | 未运行 | 无 |
| MIG-05 | 19 是最终联合基线的 unknown probe，不是预注册空 migration；6 始终 deferred，不得作为替代编号。 | HC §12.1 / HC:806；HA §10.2 / HA:361 | HC:806；HA:361 | hard | FROZEN | PENDING | H1 | probe=19、6 deferred → 通过 | 预注册 19、复用 6、抢占 17/18 → fail | 零抢号、零覆盖 | H1:test_g5h_registry.py | 未运行 | 无 |
| MIG-06 | 既有 G1/G2/G3/G4 及版本化 profile 保持原集合；不得把 H1 新增版本反向加入 G5。 | HC §12.1 / HC:826 | HC:826 | hard | FROZEN | PENDING | H1 | g5 仍 `1–5,7–16` → 通过 | g5 加入 17/18、旧 profile 变化 → fail | 不破坏既有 gate | H1:test_g5_registry.py；H1:test_contracts.py | 未运行 | 无 |
| MIG-07 | 17/18 已发布字节、旧 SQL、旧 manifest digest 不可修改；implementation defect 使用新的 additive 修复步骤。 | HC §12.4 / HC:878 | HC:878 | hard | FROZEN | PENDING | H1/G8-S | 发布后只读核对 → digest 一致 | 修改 17/18 字节/manifest → fail | 零改写、零破坏性 down migration | H1:test_contracts.py | 未运行 | 无 |
| MIG-08 | Step 18 必须为 `0018_cordis_harness_attempts`、domain `cordis`、SQL `schema_v4_harness.sql`、depends_on `(7,12,13,16,17)`、sparse true、deferred false、g1_required false。 | HC §12.1 / HC:808-816；HA §10.3 / HA:371-375 | HC:808-816；HA:371-375 | hard | FROZEN | PENDING | H1 | 元数据精确匹配 → 通过 | 任一字段错误 → fail | 零错误注册 | H1:test_g5h_registry.py | 未运行 | 无 |
| MIG-09 | 18 缺少已声明的 17 时必须 fail closed；不得静默安装或降级。 | HC §12.4 / HC:878；HA §10.3 / HA:383 | HC:878；HA:383 | hard | FROZEN | PENDING | H1 | 17 已安装 → 18 安装通过 | 18 在无 17 环境安装 → fail closed | 零半安装、零静默降级 | H1:test_g5h_registry.py | 未运行 | 无 |
| MIG-10 | 两轮 clean scratch fresh apply、replay、cleanup；17 与 18 分别两轮 accept，probe 随 catalog max 迁移。 | HC §12.4 / HC:878；PLAN §6.2 / PLAN:3254-3268 | HC:878；PLAN:3254-3268 | hard | FROZEN | PASS | H1 | 两轮独立 clean 记录 → 一致 | 单轮、dirty scratch、无 cleanup、probe 未迁移 → fail | 两轮可复现、失败证据保留 | H1:accept --profile g5h | 17/18 均两轮 accept pass | D-G5H-07 |
| MIG-11 | 不得 destructive down migration；禁用新功能时保留已提交 events/receipt/stream/debt，不自动重派未判明工作。 | HC §12.4 / HC:878 | HC:878 | hard | FROZEN | PENDING | H1 | 禁用功能 → 保留事实、无自动重派 | destructive down、丢事实、自动重派 → fail | 零事实丢失、零自动重派 | H1:test_g5h_registry.py | 未运行 | 无 |
| MIG-12 | 17+18 联合 profile 跨阶段向量必须由 H1 在联合 profile 中完成；WP2 不得在 17-only 环境声称通过。 | HC §12.4 / HC:878；HA §11.3 / HA:454 | HC:878；HA:454 | hard | INCOMPLETE | PENDING | H1 | 17+18 联合 profile → 跨阶段向量通过 | 17-only 声称 18 业务语义 → fail | 零跨阶段虚假证据 | H1:test_g5h_registry.py | 未运行 | D-G5H-07 |
| MIG-13 | 17/18/probe 的三个时间点必须严格串行：当前 16/17 → 17 后 17/18 → 18 后 18/19。 | HC §12.1 / HC:800-806；HA §10.2 / HA:353-361 | HC:800-806；HA:353-361 | hard | INCOMPLETE | PENDING | H1/G8-S | 三时间点逐一核对 → 一致 | 固定阶段序号与连续序号混用、抢号、probe 错位 → fail | 零时序漂移 | H1:test_g5h_registry.py | 未运行 | D-G5H-07 |
| MIG-14 | 未来路径登记不等于 §13.4 授权；H1 生产写入仍需逐路径裁决。 | HC §16.1 / HC:1051-1073；HA §11.1 / HA:420 | HC:1051-1073；HA:420 | hard | DOCUMENTED | PENDING | H0/H1 | 登记路径 + 正式裁决 → 才实施 | 把登记当授权 → fail | 零越权写入 | H0 文档审计 | 未运行 | D-G5H-06 |

## 11. GRD — 18 专属 guard、manifest、ACL 与 legacy 注入

> 覆盖 manifest 字段、guard 无条件分派、owner/search_path、PUBLIC revoke、loader/readonly/guest 限制、validator replacement、legacy advance 注入拒绝、函数 inventory 与角色审计。Owner：H1；WP0 负责锁图/归属交叉审计。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| GRD-01 | 18 专属 manifest 必须包含 schema ID、version 18、step name、完整 depends_on、exact SQL byte count、exact SQL SHA-256、predecessor validator 身份与 definition digest、函数 inventory、owner、固定 search_path、SECURITY DEFINER、EXECUTE grants、PUBLIC revoke、禁止直接表写与 replacement allowlist。 | HC §12.4 / HC:866；HA §10.4 / HA:387 | HC:866；HA:387 | hard | FROZEN | PENDING | H1 | 字段完整且 digest 匹配 → 通过 | 缺任一字段/digest 不匹配 → fail | 零缺失、零模糊 allowlist | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-02 | guard 必须对 18 无条件分派；即使恶意/错误版本删除全部函数，也不能落入 non-function exemption 或 G2 fallback。 | HC §12.4 / HC:866 | HC:866 | hard | FROZEN | PENDING | H1 | 18 正常 guard → 通过 | 删除函数后走 fallback/exemption → fail | 零绕过、零静默接受 | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-03 | 18 writer owner 必须为 `v29_cordis_executor`，search_path 固定 `pg_catalog, v29_cordis, pg_temp`。 | HC §12.3 / HC:838-839；HA §10.4 / HA:387 | HC:838-839 | hard | FROZEN | PENDING | H1 | owner/search_path 精确 → 通过 | 错误 owner/search_path → fail | 零权限漂移 | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-04 | PUBLIC 无 EXECUTE；业务写入口只限已有授权 runtime writer 范围；loader/readonly/guest 不因新增入口获得 Harness append 权。 | HC §12.3 / HC:842-844；HA §4.3 / HA:162 | HC:842-844；HA:162 | hard | FROZEN | PENDING | H1 | 授权 runtime writer 可调用 → 通过 | PUBLIC/loader/readonly/guest 可调用 → fail | 零越权 grant | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-05 | 调用者不得因新增入口获得 events/stream/effect/debt 表直接写权限；DML 仅经窄 writer。 | HC §12.3 / HC:844-845 | HC:844-845 | hard | FROZEN | PENDING | H1 | 经窄 writer 写入 → 通过 | 直接 INSERT/UPDATE/DELETE/TRUNCATE → fail | 零直接 DML | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-06 | `CREATE OR REPLACE event_payload_valid` 必须保留既有所有 kind 语义与 receipt 行为，仅新增七种 Harness event 的严密形状校验。 | HC §12.2 / HC:832；HA §4.3 / HA:158 | HC:832；HA:158 | hard | FROZEN | PENDING | H1 | 旧 kind/receipt 回归通过 | 旧语义改变、receipt 行为改变 → fail | 不扩大 legacy 权限 | H1:test_g5h_registry.py；H1:test_contracts.py | 未运行 | 无 |
| GRD-07 | 未知 kind 必须保持 `ELSE false`；只新增七种 Harness event；不得静默放宽。 | HC §12.2 / HC:832；HA §4.3 / HA:158 | HC:832；HA:158 | hard | FROZEN | PENDING | H1 | 未知 kind → false；七种新 kind → 合法形状 | 未知 kind 被接受、额外 kind → fail | 零未知 kind 注入 | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-08 | H1 必须证明 replacement 不会让 legacy `advance` 路径接受调用方构造的 Harness event；若存在绕过，立即停止 H1。 | HC §12.2 / HC:832；HA §4.3 / HA:160 | HC:832；HA:160 | hard | FROZEN | PENDING | H1 | legacy advance 构造 Harness event → 拒绝 | legacy advance 接受 Harness event → STOP | 零 legacy 注入 | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-09 | 18 replacement 必须验证正确的 predecessor validator 身份与 definition digest。 | HC §12.4 / HC:866 | HC:866 | hard | FROZEN | PENDING | H1 | predecessor 匹配 → 通过 | 错误 predecessor → fail | 零错误替换 | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-10 | 不得创建独立 attempt authoritative table、新 event allocator/offset authority、任意 event INSERT、通用 debt/effect/pin/readiness DML 或任意 inverse descriptor 扩展。 | HC §12.2 / HC:830；HC §12.3 / HC:862 | HC:830；HC:862 | hard | FROZEN | PENDING | H1 | 仅允许的窄 writer + validator → 通过 | 任一禁止对象/权限出现 → fail | 零第二 authority、零越权 DML | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-11 | H1 必须核验角色继承、执行权与 SECURITY DEFINER 实际归属；无法闭合时提交权限前置需求，不隐式扩大 grant。 | HC §12.4 / HC:880；HA §4.3 / HA:162 | HC:880；HA:162 | hard | FROZEN | PENDING | H1 | 角色/权限审计闭合 → 通过 | 意外继承/提权/无法闭合 → STOP 或前置需求 | 零隐式扩权 | H1:test_g5h_registry.py；H1:test_g3_registry_catalog.py | 未运行 | 无 |
| GRD-12 | 18 guard 必须能处理恶意或错误版本删除全部函数的场景，不得落入 non-function exemption。 | HC §12.4 / HC:866 | HC:866 | hard | FROZEN | PENDING | H1 | 正常函数 inventory → 通过 | 全部函数被删除 → guard 仍拒绝 | 零 fallback 绕过 | H1:test_g5h_registry.py | 未运行 | 无 |
| GRD-13 | 17 自有 manifest、guard、完整 profile 与 ACL 证据由 WP1-09 提供；17 不修改 G2 validator。 | HA §11.2 / HA:434；HA §10.4 / HA:387 | HA:434；HA:387 | hard | DOCUMENTED | PENDING | G8-S WP1 | 17 manifest/guard/ACL 完整 → 通过 | 17 缺证据或修改 G2 validator → fail | 零越权、零循环 | G8-S:test_stream_contract.py | 未运行 | 无 |
| GRD-14 | 窄 writer 内部 request 必须为闭集，禁止调用者提供新 global_seq、event_id、任意 entity_type、自选 producer、任意 SQL/schema/table、绕过 terminal 标志或可信自报 principal。 | HC §12.3 / HC:847-862 | HC:847-862 | hard | FROZEN | PENDING | H1 | 合法闭集 request → 通过 | 任一禁止字段/绕过 → `refused` | 零伪造序号/身份/绕过 | H1:test_g5h_registry.py | 未运行 | 无 |

## 12. STR — 七→六映射、producer、dedupe、terminal、seal、late audit 与 cursor

> 覆盖 HA 第 3–9 章联合接口：七 event 到六 stream kind、producer 身份、dedupe/gap/ACK loss、单 allocator、run terminal/seal、受控 late audit、cursor/historical run 与 retention。Owner：G8-S WP0/WP1/WP2、H1。对应 T1 H-08；D-G5H-03 行标 INCOMPLETE。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| STR-01 | 七 event 到六 stream kind 的映射必须精确：prepared/dispatched/settled/unknown 同名；inverse_started 与 inverse_done 均映射 `harness.inverse`；torn_down 映射 `harness.teardown`。 | HA §3.2 / HA:104-114；HC §8.2 / HC:477 | HA:102-114 | hard | FROZEN | PENDING | G8-S/H1 | 七个 event 各自映射到规定 stream kind | 映射到错误 kind、额外 kind、inverse 拆成两种 stream kind → fail | 一个事实一个展示 kind | G8-S:test_stream_contract.py | 未运行 | 无 |
| STR-02 | 六种 stream kind 必须各绑定一个 schema_id（version 1），validator_version 均为 1。 | HA §4.2 / HA:152 | HA:150-154 | hard | FROZEN | PENDING | G8-S | 六种 schema_id 与 version=1 精确匹配 | 缺失/错误 schema_id/version → fail | 零重解释既有行 | G8-S:test_stream_contract.py | 未运行 | 无 |
| STR-03 | `harness.inverse` 的 started/done 必须由来源 event_kind 精确区分；phase 仅为展示 projection，不改变 payload/digest。 | HA §3.2 / HA:114 | HA:114 | hard | FROZEN | PENDING | G8-S/H1 | 来源 event_kind 区分 started/done | phase 改写 payload/digest、来源不明 → fail | 零 digest 漂移 | G8-S:test_stream_contract.py | 未运行 | 无 |
| STR-04 | `harness.teardown` 的来源固定为 `harness.torn_down`，不另造 teardown 开始事件。 | HA §3.2 / HA:112 | HA:112 | hard | FROZEN | PENDING | G8-S | torn_down → harness.teardown | 造 teardown 开始事件/错误来源 → fail | 零额外事件 | G8-S:test_stream_contract.py | 未运行 | 无 |
| STR-05 | 冻结身份：stream_id=`control:<run_id>`、producer_id=`harness:<attempt_id>`、identity_kind=`harness_attempt`、identity_id=attempt UUID。 | HA §5.1 / HA:174-177 | HA:170-184 | hard | FROZEN | PENDING | H2/G8-S | Host 派生精确身份 → 通过 | guest/客户端自报/错误格式 → 拒绝 | 零伪造身份 | H2:test_cordis_harness.py；G8-S:test_stream_append.py | 未运行 | 无 |
| STR-06 | `producer_seq` 表示当前 producer 已接受的可投影事件数+1；与 `entity_seq` 独立，不得冻结恒等。 | HA §5.2 / HA:188-198 | HA:186-198 | hard | FROZEN | PENDING | G8-S/H1 | 正常 dispatch 两者可同值但非恒等 | 强制 producer_seq=entity_seq、用 entity_seq 计算 producer → fail | 零错误水位 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-07 | audit_only、sealed 后仅审计事实、无 run attempt、未形成合法 Harness 事件的 observe 不推进 producer 水位。 | HA §5.2 / HA:198；HA §3.4 / HA:124-133 | HA:124-133；HA:198 | hard | FROZEN | PENDING | G8-S/H1 | 排除项不推进 producer → 通过 | 任一排除项推进 producer → fail | 零虚假 gap、零水位漂移 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-08 | G8-S 去重键必须是 `(run_id, stream_id, producer_id, producer_seq)`。 | HA §6.1 / HA:204 | HA:202-216 | hard | FROZEN | PENDING | G8-S | 用规定键去重 → 通过 | 用 entity_seq/global_seq/request_key 代替 → fail | 零错误去重 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-09 | 同 key、同冻结身份、同 payload digest 与同源事件绑定必须 replay；异 digest 或不同源事件绑定必须 `producer_payload_conflict`。 | HA §6.1 / HA:208-209 | HA:208-209 | hard | FROZEN | PENDING | G8-S | 同 key 同 digest/源 → replay | 异 digest/源 → `producer_payload_conflict` | 零新写、零水位推进 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-10 | 超过 next_seq 的跳号必须拒绝；非 committed 不得预占 offset。 | HA §6.1 / HA:211；HA §6.1 / HA:216 | HA:211；HA:216 | hard | FROZEN | PENDING | G8-S | next_seq 接受 | 跳号 → gap 拒绝；预占 offset → fail | 零 offset 预占 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-11 | ACK loss 必须用原 producer、原 seq 重读；不得重新执行 guest/process、生成新 identity 或自动重发 send_uncertain。 | HA §6.2 / HA:220 | HA:218-222 | hard | FROZEN | PENDING | G8-S/H4 | ACK loss → 重读原 entry | 重执行/新 identity/自动重发 → fail | 零重复执行 | G8-S:test_stream_append.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| STR-12 | 新授权 attempt 必须新 UUID、新 producer、seq 从 1、引用 supersedes_attempt_id，并满足独立授权；并发同授权只产生一个 attempt identity。 | HA §6.3 / HA:226 | HA:224-226 | hard | FROZEN | PENDING | H1/H4 | 独立授权新 attempt → 通过 | 同授权新 UUID、自动新 attempt、并发双 attempt → fail | 零重复执行 | H1:test_g5h_registry.py | 未运行 | 无 |
| STR-13 | 单一 allocator：不为 entry 再分配第二个 global_seq；event 与 entry 必须同事务写入。 | HA §7.1 / HA:236-238；HA §7.2 / HA:257 | HA:236-238；HA:257 | hard | FROZEN | PENDING | G8-S/H1 | event+entry 同 global_seq 同事务 → 通过 | 第二 allocator、entry 另分配、异步补 entry → fail | 零半份投影、零双序号 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-14 | 必须 dedupe 先于 allocator；非 committed 不消耗 `global_seq`，不得在 Python 缓存未来 offset。 | HA §7.2 / HA:251-257；HA §6.4 / HA:230 | HA:251-257；HA:230 | hard | FROZEN | PENDING | G8-S | dedupe 后分配 → 通过 | 先预留 offset、replay 消耗序号、缓存 offset → fail | 零 allocator 消耗 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-15 | 正常 append 逻辑顺序必须为：认证/闭集 → run 锁 → effect/episode/contribution 锁重验 → 槽位/replay → terminal/sealed 检查 → producer CAS → allocator → event → entry → 提交业务事实 → 提交后 wake。 | HA §7.2 / HA:242-257 | HA:240-257 | hard | FROZEN | PENDING | G8-S/H1 | 按序执行 → 通过 | event 先于 entry、持锁外部 IO、先提交后补 entry → fail | 零乱序、零持锁 IO | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-16 | WP0 必须联合审计 G2 advance、G4 barrier、G4R readiness/debt、G8-S terminal trigger、G5H writer 的完整锁图；发现死锁环即停止。 | HA §7.3 / HA:261 | HA:259-265 | hard | FROZEN | PENDING | WP0 | 锁图无环且顺序一致 → 通过 | 死锁环/锁序冲突 → STOP | 零死锁风险后移 | WP0 lock-graph audit | 未运行 | 无 |
| STR-17 | run terminal 集合冻结为 terminal_success、terminal_failure、terminal_cancelled、terminal_blocked；seal 只由 run terminal 触发。 | HA §8.1 / HA:271-273；HA §8.2 / HA:279 | HA:269-281 | hard | FROZEN | PENDING | G8-S | 四个 terminal 触发 seal → 通过 | 其他状态触发 seal、terminal 集合错误 → fail | 零误 seal | G8-S:test_stream_terminal.py | 未运行 | 无 |
| STR-18 | Harness attempt `unknown`、run `blocked_unknown`、pending cleanup、待确认 cancel、waiting interaction、compensating、单 tool/listener 已结算、guest refused/error 均不自动 seal。 | HA §8.1 / HA:273；HA §8.2 / HA:279 | HA:273-279 | hard | FROZEN | PENDING | G8-S | 上述状态不 seal → 通过 | 任一状态 seal → fail | 零 attempt 结局当 run seal | G8-S:test_stream_terminal.py | 未运行 | 无 |
| STR-19 | seal marker 同一 stream incarnation 只生成一次；`terminal_global_seq` 是该 incarnation 最终 stream 高水位；不新增/修改六阶段 barrier。 | HA §8.2 / HA:277-281 | HA:277-281 | hard | FROZEN | PENDING | G8-S | 首次 terminal 写一次 marker → 通过 | 多 marker、改 barrier、无 stream 虚构 seal → fail | 零重复 marker、零 barrier 漂移 | G8-S:test_stream_terminal.py | 未运行 | 无 |
| STR-20 | seal 后普通新 append 必须拒绝，零写；普通 append 看到 closed 后不得写 entry。 | HA §8.3 / HA:285-295 | HA:283-297 | hard | FROZEN | PENDING | G8-S | seal 前 append → 通过 | seal 后普通 append 写 entry → fail | 零 post-seal entry | G8-S:test_stream_terminal.py | 未运行 | 无 |
| STR-21 | 受控 late audit 必须满足：存在 prepared、可证明历史 binding、原始结局或权威历史终态、新证据精确关联、历史审计权限、无冲突槽位、不改变 outcome/pin/snapshot/readiness/successor/seal；只写 events。 | HA §8.3 / HA:299-311；HC §8.7 / HC:617 | HA:299-311 | hard | INCOMPLETE | PENDING | H1/G8-S | 满足七条件 → events-only 审计 | 缺任一条件、写 entry、推进 producer、覆盖 outcome → fail | 零 entry、零水位、零结局覆盖 | H1:test_g5h_registry.py；G8-S:test_stream_terminal.py | 未运行 | D-G5H-03 |
| STR-22 | late audit 即使 stream 尚未 seal 也必须走 events-only；可产生大于 marker 的 global_seq，但不得改变 marker/incarnation。 | HA §8.3 / HA:297；HA §8.3 / HA:309 | HA:297-311 | hard | FROZEN | PENDING | H1/G8-S | 未 seal unknown + audit_only → events-only | audit_only 写 entry/改 marker → fail | 零展示流误读 | G8-S:test_stream_terminal.py | 未运行 | D-G5H-03 |
| STR-23 | 两种并发顺序：append-first 后 terminal marker 覆盖此前 entry；terminal-first 后普通 append 拒绝，只有独立满足审计条件的请求可走 events-only。 | HA §8.3 / HA:313-319 | HA:313-319 | hard | FROZEN | PENDING | WP0/H1 | 两种顺序各自结果正确 | terminal-first 普通 append 未拒绝、append-first 丢 entry → fail | 零顺序竞争错误 | G8-S:test_stream_terminal.py | 未运行 | 无 |
| STR-24 | 同一业务事务既产生最后可投影 Harness 结局又导致 run terminal 时，必须先完成 event+entry，再执行 terminal seal。 | HA §8.3 / HA:319 | HA:319 | hard | FROZEN | PENDING | WP0/H1 | 先结局 event+entry 后 seal → 通过 | seal 先于最后 entry → fail | 零丢失最后 entry | WP0/H1 integration audit | 未运行 | 无 |
| STR-25 | G8-S cursor 为 `v29-stream-cursor/v1`、位置 `after_global_seq`；G4 session v1 保持 `after_event_seq`；不得混用，不得自报 principal。 | HA §9.1 / HA:325 | HA:321-325 | hard | FROZEN | PENDING | G8-S | 两种 cursor 各自使用 → 通过 | 混用、principal 自报、payload 塞入 v1 descriptor → fail | 零 cursor 混淆 | G8-S:test_stream_cursor.py | 未运行 | 无 |
| STR-26 | 历史 run 按 stream 固化身份授权，不跟随 successor；cursor 身份不匹配返回 redirected/cursor_stale。 | HA §9.2 / HA:329 | HA:327-331 | hard | FROZEN | PENDING | G8-S | 旧 run 只读旧 stream → 通过 | 跟随 successor、依赖 current_run_id → fail | 零越权读取 | G8-S:test_stream_cursor.py | 未运行 | 无 |
| STR-27 | reader 追平 `terminal_global_seq` 后结束；late audit 不走 sealed stream；过期返回 `cursor_expired + window_start` 或明确 gap；空页只推进到同快照 watermark；不用时间戳作 cursor。 | HA §9.2 / HA:331 | HA:331 | hard | FROZEN | PENDING | G8-S | 正常追平/过期/空页 → 规定结果 | 越过 terminal、从 sealed stream 读 late audit、时间戳 cursor → fail | 零越界、零重执行补数据 | G8-S:test_stream_cursor.py | 未运行 | 无 |
| STR-28 | retention class 未确认；WP0-08 未闭合前禁止 Harness stream retention 删除；7 天只是展示目标，不得升级为权威删除策略。 | HA §9.3 / HA:333-339 | HA:333-339 | hard | FROZEN | PENDING | WP0 | WP0 明确 class/窗口/恢复引用 → 才能启用删除 | 未确认 class 即删除、7 天当权威 → fail | 零提前删除、零事实丢失 | WP0 retention audit | 未运行 | 无 |
| STR-29 | 无 run 的合法 lifecycle 操作允许写 Cordis events，但不创建虚构 run、stream entry、producer 水位或 cursor。 | HA §5.1 / HA:184；HA §3.4 / HA:131 | HA:131；HA:184 | hard | FROZEN | PENDING | G8-S/H1 | 无 run closing → events-only | 伪造 run/entry/producer/cursor → fail | 零虚构 run/stream | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-30 | stream projection descriptor 至少包含原 global_seq、原 event kind、harness_attempt_id、entity_seq、映射 stream kind、授权 payload 摘要、原 payload_digest。 | HA §3.3 / HA:118 | HA:116-120 | hard | FROZEN | PENDING | G8-S | 字段完整 → 通过 | 缺源 event kind/global_seq/entity_seq/digest → fail | 零投影歧义 | G8-S:test_stream_contract.py | 未运行 | 无 |
| STR-31 | 每个可投影 Harness 事实只能有一个 allocator 序号、一个 authoritative event、一条 entry；不得同时写 `harness.*` event 与 `run_stream_chunk` 包装 event。 | HA §3.3 / HA:120；HC §14 / HC:950 | HA:120；HC:950 | hard | FROZEN | PENDING | G8-S | 单事实单 event/entry → 通过 | 双写包装 event、双 entry、双 allocator → fail | 零重复投影 | G8-S:test_stream_append.py | 未运行 | 无 |
| STR-32 | 消费者责任：G5H/H1 不直接写 stream 表、不新增 allocator、不把 audit-only 投影成 entry；G8-S 不重新解释 Harness settlement；G2/G4 不新增第七 barrier、不改 v1 信封。 | HA §12.3 / HA:496-507 | HA:496-507 | hard | FROZEN | PENDING | H1/G8-S | 各自守边界 → 通过 | 任一越界 → fail | 零越权、零第二权威 | H1:test_g5h_registry.py；G8-S:test_stream_contract.py | 未运行 | 无 |
| STR-33 | G5H 只写 events；G8-S 独占 stream 表/cursor/seal；migration 18 窄 writer 验证后委托 17 内部 append，不直接 DML `run_stream_entries`。 | HC §3 / HC:88；HC §14 / HC:950；HA §1.2 / HA:43 | HC:88；HC:950；HA:43 | hard | FROZEN | PENDING | H1/G8-S | 经 17 内部能力投影 → 通过 | G5H 直接 DML stream 表/guest 接触 writer → fail | 零直接 stream 写 | H1:test_g5h_registry.py | 未运行 | 无 |
| STR-34 | HC/HA 必须完成最终交叉校对；在闭合前不得宣称四文件一致或 H0 完整冻结。 | HA §1.1 / HA:25；HA 状态 / HA:604 | HC:929-954；HA:604 | hard | INCOMPLETE | PENDING | H0-50 | 交叉校对无冲突 → 通过 | event/terminal/allocator 互斥定义 → INCOMPLETE | 零宣称完整冻结 | H0-50 cross-check | 未运行 | 无 |

## 13. G5 — 两层 envelope、zero-import、receipt、错误掩码与 rollback

> 覆盖 S1 真实 G5 执行链、两层 codec、zero-import、fresh Store/Instance、receipt 关联、错误掩码、预算/大小与 rollback。Owner：H2。G5 旧证据只在历史输入区；不得从 G5 旧结果推导 G5H PASS。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| G5-01 | Harness L2 envelope 与 G5 L3-W native envelope 必须分别验证；不得互相误送、不得把 G5 public result 当 Harness response。 | HC §4 / HC:138-144；HC §5.10 / HC:284 | HC:138-144 | hard | FROZEN | PENDING | H2 | 两层各自 canonical 编解码 → 通过 | L2 送 L3-W、L3-W 送 L2、public result 当 response → fail | 零跨层接受 | H2:test_cordis_harness.py | 未运行 | 无 |
| G5-02 | G5 native envelope 必须为闭集：必需键 admission_id/budget/build_id/input/logical_artifact_id/v，仅允许额外 effect_id/external_execution_id/run_id；budget 六项固定。 | HC §4 / HC:138 | HC:138 | hard | FROZEN | PENDING | H2 | 合法 native envelope → 通过 | 额外/缺失键、预算键错误、禁止身份字段 → 拒绝 | 零越权字段 | H2:test_wasm_executor.py | 未运行 | 无 |
| G5-03 | guest 只收到 Prepared.input；看不到 Harness/G5 envelope、Host 生成的身份或凭据。 | HC §4 / HC:138 | HC:138 | hard | FROZEN | PENDING | H2 | guest 仅见业务 input → 通过 | guest 见 envelope/identity/claim token → fail | 零凭据泄露 | H2:test_wasm_executor.py | 未运行 | 无 |
| G5-04 | S1 必须是 zero-import、WASI off、同步 wasm in-backend；不得开放 host import。 | HC §13.1 / HC:903；G5M:100 | HC:903；G5M:100 | hard | FROZEN | PENDING | H2 | 零 import、WASI off → 通过 | import >0、WASI 启用 → fail | 零 host import | H2:test_wasm_executor.py | 未运行 | 无 |
| G5-05 | 每次调用必须 fresh Store/Instance；重复输入得到新 step_execution_id，不重用 guest instance。 | HC §13.1 / HC:905；G5M:78 | HC:905；G5M:78 | hard | FROZEN | PENDING | H2 | 每次 fresh instance → 通过 | 重用 instance/Store → fail | 零跨调用状态残留 | H2:test_wasm_executor.py | 未运行 | 无 |
| G5-06 | G5 public result 是 JSON bytea（backend_pid、step_execution_id、entered、base64 output 或 trap/denied）；Harness response 必须从 guest output 提取后重新解码。 | HC §4 / HC:130-138 | HC:130-138 | hard | FROZEN | PENDING | H2 | 正确提取/解码 → 通过 | 原始 guest bytes 当 response、忽略 public result 结构 → fail | 零错误解码 | H2:test_cordis_harness.py | 未运行 | 无 |
| G5-07 | G5 step receipt 不携带 effect/run/attempt/principal 列；不能把 G5 receipt 当作 Cordis settlement 或联合归因证明。 | HC §3 / HC:100；HC §13.3 / HC:927 | HC:100；T6:118-126 | hard | INCOMPLETE | PENDING | H2 | Host 联合验证并建立 receipt↔attempt 关联 → 通过 | 用 G5 receipt 证明 effect/run 归因或 Cordis 结算 → fail | 零伪造结算 | H2:test_cordis_harness.py | 未运行 | D-G5H-04 |
| G5-08 | G5 receipt 不能证明请求幂等、跨语言归因或 Cordis outcome；不得以 receipt 存在推断成功/未发送。 | HC §13.3 / HC:927 | HC:927；T6:118-126 | hard | INCOMPLETE | PENDING | H2 | 只把 receipt 当 execution-only evidence → 通过 | 从 receipt 推导幂等/结算/跨语言归因 → fail | 零错误结论 | H2:test_cordis_harness.py | 未运行 | D-G5H-04 |
| G5-09 | budget 每项取 approved profile、冻结 pin、调用剩余额度与 G5 ceiling 的最小值；guest 不能升级预算；输入/输出按完整 Harness 文档字节计。 | HC §5.5 / HC:205-216；HC §5.10 / HC:284-286 | HC:205-216；HC:284-286 | hard | FROZEN | PENDING | H2 | 最小有效预算 → 通过 | guest 提交预算升级、按未编码/局部字节计算 → fail | 零预算放宽 | H2:test_g5_executor_budget.py | 未运行 | 无 |
| G5-10 | S1 资源硬门槛：component ≤65,536 B、memory ≤16,777,216 B、table ≤1,024、input/output/serialization 各层 ≤1,048,576 B、fuel ≤1,000,000,000、depth=1、imports=0、guest async/WASI off、fresh Store/Instance、两轮 clean build。 | HC §13.1 / HC:895-911 | HC:895-911；G5M:74-103 | hard | FROZEN | PENDING | H2 | limit-1/limit 控制 → 通过 | 任一超限/禁用项启用 → 对应拒绝 | 零放宽上限 | H2:test_g5_executor_budget.py；H2:test_wasm_executor.py | 未运行 | 无 |
| G5-11 | 两轮独立 clean build 的关键 digest 必须一致；不宣称字节级 release dylib 一致（除非证据支持）。 | HC §13.1 / HC:906；G5M:31-40 | HC:906；G5M:31-40 | hard | FROZEN | PENDING | H2 | 两轮 clean build 关键 digest 一致 | 单轮、digest 不一致、把 observed 当 hard → fail | 零单轮结论 | H2:test_g5_executor_trust_chain.py | 未运行 | 无 |
| G5-12 | G5 public `executor_unwired` 必须保留公开语义，不虚构 native 精确拒绝原因，也不得自动解释为 `known_not_sent`。 | HC §7.3 / HC:427；HC §7.4 / HC:452 | HC:427；HC:452 | hard | FROZEN | PENDING | H2 | 保留公开 code 与受限 evidence → 通过 | 将 executor_unwired 当 not_sent/自动重试 → fail | 零错误重试 | H2:test_wasm_executor.py | 未运行 | 无 |
| G5-13 | G5 执行失败、trap、denied 或 rollback 不得留下半份 receipt/state/event；T2 全部提交或整笔回滚。 | HC §9.3 / HC:677；G5M:100 | HC:677；G5M:100 | hard | FROZEN | PENDING | H2 | 正常提交 | 失败/rollback 后残留 receipt/CAS/event → fail | 零半份投影 | H2:test_cordis_harness.py | 未运行 | 无 |
| G5-14 | S1 使用两个持久化边界：T1 prepare（claim/pin/artifact/budget/episode，创建或恢复唯一 prepared）与 T2 execute+finalize（重验、G5 execute、receipt、CAS、settlement、terminal event 原子提交）。 | HC §9.3 / HC:677 | HC:675-694 | hard | FROZEN | PENDING | H2 | 两边界分别提交且不分裂 | 合并边界、T2 部分提交、G5 receipt 与 settlement 分裂 → fail | 零原子性破坏 | H2:test_cordis_harness.py | 未运行 | 无 |
| G5-15 | 必须验证真实 G5 admission、approval、build、attestation、CAS、execute、receipt 链；不得用 mock/旧证据替代。 | HC §13.1 / HC:888；PLAN §6.2 / PLAN:3281-3283 | HC:888；PLAN:3281-3283 | hard | FROZEN | PENDING | H2 | 真实 G5 链 → 通过 | mock、旧 round、缺 approval/attestation → fail | 零虚假执行 | H2:test_cordis_harness.py；H2:test_g5_executor_trust_chain.py | 未运行 | 无 |
| G5-16 | G5 旧执行证据不得作为 G5H 当前 gate 通过；不得从 G5 旧结果推导新 G5H gate 状态。 | HC §15.4 / HC:1043 | HC:1043；G5M:1-122 | hard | FROZEN | PENDING | H0/H2 | 历史区单独引用 → 通过 | 把旧 G5 120/120 当 G5H 通过 → fail | 零证据污染 | H0 文档审计 | 未运行 | 无 |
| G5-17 | 若现有 DriverPort 或 gateway 无法提供 S1 T1/T2 事务组合，H2 必须停止并登记 additive authority/composition 接口，不得用多个独立提交冒充原子性。 | HC §9.3 / HC:677 | HC:677 | hard | FROZEN | PENDING | H2 | 组合接口可证明 → 继续 | 无法组合仍宣称原子 → STOP | 零虚假原子性 | H2 composition audit | 未运行 | 无 |
| G5-18 | G5 association 读取版本 16 已存在；H2 必须验证真实 catalog ID、descriptor identity 与 digest 绑定，不得虚构 digest。 | HC §1 / HC:21；HC §5.2 / HC:166-170 | HC:21；HC:166-170 | hard | INCOMPLETE | PENDING | H2 | 真实 version 16 关联读取 + catalog 绑定 → 通过 | 缺 version 16、UUID 当 digest、绑定不一致 → fail | 零虚构身份 | H2:test_cordis_harness.py | 未运行 | D-G5H-09 |
| G5-19 | 不得修改 G5 executor、trust chain、native SQL、receipt、budget、association grant 或 G5 world；S1 不得要求放宽 G5 上限或开放 host import。 | HC §12.2 / HC:830；HC §13.2 / HC:917 | HC:830；HC:917 | hard | FROZEN | PENDING | H2 | 只消费既有 G5 → 通过 | 修改 G5 文件/放宽上限/开放 import → STOP | 零冻结面修改 | H2:test_g5_executor_trust_chain.py | 未运行 | 无 |
| G5-20 | G5/V25 原始 reason code 只作受限诊断；非白名单异常对外统一 `internal_error`；`internal_error` 不得自动解释为 `known_not_sent`。 | HC §7.3 / HC:427 | HC:427 | hard | FROZEN | PENDING | H2/H4 | 正确掩码与诊断隔离 → 通过 | 泄漏原始 reason、把 internal_error 当 not_sent → fail | 零信息泄漏、零错误重试 | H2:test_wasm_executor.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| G5-21 | S1 的 Harness request/response 单文档上限 1,048,576 B；G5 native envelope whole-document ceiling 另行检查；不得用 guest 自报 usage 扣费或证明 deadline。 | HC §5.10 / HC:286；HC §5.8 / HC:261 | HC:286；HC:261 | hard | FROZEN | PENDING | H2 | 各层大小/预算内 → 通过 | 只看内层/只看外层、用 guest usage 结算 → fail | 零预算/证据错误 | H2:test_g5_executor_budget.py | 未运行 | 无 |

## 14. LANG — S1–S4 语言准入与资源等级

> 覆盖 S1=C17+Rust、MoonBit NO-GO、S2/S3/S4 边界、C17/Rust 双语言一致性、hard/coarse/observed 资源等级与 G6/G7 非目标。**H0 口径：S1 当前 C17+Rust；MoonBit 条件 GO 属待裁决输入，Machine Status 仍 PENDING。** Owner：H2/H3/H4、H0 文档边界。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| LANG-01 | S1 语言集为 C17 + Rust + MoonBit；MoonBit 为条件准入（H5b GO + H5c 落地），条件为补丁固化、post-return、升级后重跑 M4b/M5/M7。 | HC §13.1 / HC:888；HC §13.2 / HC:915；HA §1.1 / HA:12 | HC:915；H5B:1-6；H5C:1-10；HL:8；HL:34 | hard | FROZEN | PENDING | H0/H2 | C17、Rust、MoonBit 三语均通过同一 Harness 正负例 | 未满足 H5b/H5c 条件的 MoonBit 进入 S1，或用 fresh-instance 成功替代同实例证明 → fail | 零未满足条件准入 | H0/H2 文档审计；H2:test_cordis_harness.py | 未运行 | D-G5H-01（resolved 条件）；D-G5H-10（resolved） |
| LANG-02 | C17 与 Rust 必须都能解析相同 Harness v1 request，并产生相同规范化结果。 | HC §13.3 / HC:925；PLAN §6.2 / PLAN:3281 | HC:925；PLAN:3281 | hard | FROZEN | PENDING | H2 | 双语言同一 request → 同解析 | 任一语言拒绝/不同结果 → fail | 零语言分歧 | H2:test_cordis_harness.py | 未运行 | 无 |
| LANG-03 | 同一业务向量在 C17/Rust 必须产生相同规范化结果；不得用 tool 证据替代 listener 证据。 | PLAN §6.2 / PLAN:3281 | PLAN:3281-3282 | hard | FROZEN | PENDING | H2 | 同向量同结果；tool/listener 分别验证 | 结果不一致、listener 缺证据 → fail | 零跨语言漂移 | H2:test_cordis_harness.py | 未运行 | 无 |
| LANG-04 | C17/Rust 必须满足 S1 两轮独立 clean build 与关键 digest 一致。 | HC §13.1 / HC:906 | HC:906 | hard | FROZEN | PENDING | H2 | 两轮 clean build 一致 | 单轮、digest 不一致 → fail | 零单轮结论 | H2:test_g5_executor_trust_chain.py | 未运行 | 无 |
| LANG-05 | S1 hard 资源：component size、linear memory、table、input/output/serialization、fuel、depth、imports、guest async/WASI、fresh Store/Instance、build reproducibility。 | HC §13.1 / HC:895-906 | HC:895-906 | hard | FROZEN | PENDING | H2 | limit-1/limit 控制 → 通过 | 任一 hard 门槛违反 → fail | 零 hard 放宽 | H2:test_g5_executor_budget.py | 未运行 | 无 |
| LANG-06 | epoch interruption 与 mid-compile interruption 是 coarse；不得宣称 hard wall-clock deadline。 | HC §13.1 / HC:907-908 | HC:907-908 | coarse | FROZEN | PENDING | H2 | epoch/compile 中断可用 | 把 coarse 写成 hard deadline → fail | 零 hard 保证误称 | H2:test_g5_executor_budget.py | 未运行 | 无 |
| LANG-07 | RSS/native heap 是 observed；只记录，不作为 guest memory 上限证据。 | HC §13.1 / HC:909 | HC:909 | observed | FROZEN | PENDING | H2 | 记录 RSS/heap | 用 RSS 证明 16 MiB 上限 → fail | 零 observed 升级 | H2:test_g5_executor_budget.py | 未运行 | 无 |
| LANG-08 | S2（大 wasm in-backend）未启用，不改 S1 ceiling；需单独设计与准入 gate。 | HC §13.1 / HC:889 | HC:889 | hard | DOCUMENTED | PENDING | H0 | 明确 S2 deferred | 宣称 S2 可用/改 S1 ceiling → fail | 零 S2 启用 | H0 文档审计 | 未运行 | 无 |
| LANG-13 | MoonBit 必须通过 `v29/wasm/languages/moonbit/build.sh` 构建：补丁标记 C1/C2 存在、零 import、component ≤64 KiB、两轮独立 build digest 一致；缺标记或手工改 `gen/cabi/cabi.mbt` 必须 fail-closed。 | HC §13.2 / HC:915；H5C:1-10 | H5C:17-61、H5C:109-123 | hard | FROZEN | PENDING | H2 | `bash build.sh` 退出 0；两轮 core/component SHA-256 相同 | 缺补丁标记仍构建、digest 不一致 → fail | 零手工绕过 | H2:test_cordis_harness.py + build.sh | 未运行 | 无 |
| LANG-14 | MoonBit 同实例重复调用内存必须稳定（M4b）：20×1 MiB 输入 20/20 完成、内存不越 16 MiB、无 `MemoryOutOfBounds`；该证明不得被 fresh Store/Instance 结果替代。 | HC §13.2 / HC:915；H5B:1-6 | H5B 报告 M4b 段；`runs/repeat-final.json` | hard | FROZEN | PENDING | H2 | 20×1 MiB 同实例 20/20、内存恒定 | 任一 OOB、未测、以 fresh-instance 代替 → fail | 零复用缺陷 | H2:test_cordis_harness.py | 未运行 | D-G5H-01 |
| LANG-09 | S3（V25 one-shot process）仅在 H4 获准后启用；不新增 V25 顶层字段、不把 Harness CBOR 裸字节帧交给 process、不把 reservation 当跨 attempt 去重键、不把任意 stdout 当 response。 | HC §13.3 / HC:923；HC §4 / HC:142 | HC:923；HC:142 | hard | DOCUMENTED | PENDING | H4 | H4 获准后按 descriptor 映射 → 通过 | 未获准启用、改 V25 顶层、裸 CBOR、reservation 当 key、stdout 当 response → fail | 零越权启用 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| LANG-10 | S4（外部认证 Host）另立项目、独立威胁模型与端口合同；不宣称 Erlang 已成为 S1 wasm guest。 | HC §13.1 / HC:891；HC §13.3 / HC:923 | HC:891；HC:923 | hard | DOCUMENTED | PENDING | H0 | S4 边界清晰 | 宣称 S4 已启用/Erlang 是 S1 → fail | 零 S4 启用 | H0 文档审计 | 未运行 | 无 |
| LANG-11 | G6 zero-import core 语言矩阵与 G7 host import 不是 H0 完成项；G5 receipt/guest 不能替代 Cordis 结算。 | HC §13.3 / HC:927 | HC:927；T6:212-218 | hard | DOCUMENTED | PENDING | H0 | 明确 G6/G7 非目标 | 宣称 G6/G7 完成 → fail | 零越权宣称 | H0 文档审计 | 未运行 | 无 |
| LANG-12 | S3 证据责任：真实 V25 owner、one-shot、timeout/cancel/crash、unknown/reconcile、cleanup、零自动重试、无事务内外部 IO。 | HC §13.1 / HC:890；HC §13.3 / HC:925 | HC:890；HC:925 | hard | DOCUMENTED | PENDING | H4 | H4 真实 owner 证据 → 通过 | mock owner、自动重试、事务内 IO → fail | 零虚假闭环 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| LANG-13 | S1 guest 工件/构建脚本路径需单独获批；不得自行扩展生产语言目录。 | HC §13.1 / HC:888；HC §16.1 / HC:1051 | HC:888；HC:1051 | hard | DOCUMENTED | PENDING | H0/H2 | 单独获批的 fixture 路径 → 通过 | 未获批创建 guest 工件/语言目录 → fail | 零越权写路径 | H0/H2 path audit | 未运行 | 无 |
| LANG-14 | H5 报告（HEAD NO-GO）与 H5b 报告/台账（条件 GO）并存的证据链冲突必须显式登记；H0 按 NO-GO 冻结 S1；若用户接受 H5b，只需修订 HC §13、HM LANG-* 与 HL 本条，不需要重开 H0。 | HC §13.2 / HC:913-919；HL / HL:8 | HC:915-919；H5B:1-6；commit 5c2542d3 | hard | INCOMPLETE | PENDING | H0 | H0 按 NO-GO 冻结 → 通过 | 未裁决即采用 H5b 条件 GO → fail | 零静默改语言集 | H0 文档审计 | 未运行 | D-G5H-10 |
| LANG-15 | H5 已提交结论 NO-GO；另有未提交改写待用户裁决；不得读取、引用或修改未提交改写作为已提交证据。 | HC §13.2 / HC:917 | HC:917 | hard | INCOMPLETE | PENDING | H0 | 只引用 HEAD 提交结论 → 通过 | 引用未提交改写/作为已提交证据 → fail | 零未提交证据污染 | H0 文档审计 | 未运行 | D-G5H-10 |

## 15. CAS — Episode snapshot、revision CAS 与并发

> 覆盖首写 revision 0、空 bytes 与无 snapshot 区分、精确递增、并发单成功、stale 不覆盖、snapshot_binding_digest、溢出 fail closed、CAS+settlement+event 原子组合与 H3 持久化承载。Owner：H3。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| CAS-01 | 首次写入 snapshot 的旧 revision 必须为 0。 | HC §10.1 / HC:729；HC §10.1 / HC:733 | HC:719-733 | hard | FROZEN | PENDING | H3 | 首次 state + revision 0 → 通过 | 首次写入 revision≠0 → `state_conflict` | 零错误首写 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-02 | 空 bytes 与不存在 snapshot 不同；state 缺失不得解释为删除已有状态。 | HC §10.1 / HC:730；HC §5.6 / HC:226 | HC:730；HC:226 | hard | FROZEN | PENDING | H3 | 空 bytes 显式存在 → 通过 | 把缺失当删除/把空 bytes 当不存在 → fail | 零状态误删 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-03 | 每次 CAS 成功 revision 必须精确递增 1；不得回退、跳号或 wraparound。 | HC §10.1 / HC:729 | HC:729 | hard | FROZEN | PENDING | H3 | 连续 revision 0,1,2 → 通过 | 回退/跳号/wraparound → `state_conflict` | 零 revision 漂移 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-04 | 多 writer 并发、相同期望 revision 只能有一个成功。 | HC §10.1 / HC:733 | HC:733 | hard | FROZEN | PENDING | H3 | 单 writer 成功 | 两个同期望 revision 都成功 → fail | 只有一个 CAS 成功 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-05 | stale revision 必须冲突，不覆盖较新状态，不自动重新执行 guest，不以“读最新后重复 send”修复。 | HC §10.1 / HC:733 | HC:733 | hard | FROZEN | PENDING | H3 | 当前 revision → 通过 | stale 覆盖、自动重执行、读最新重发 → fail | 零覆盖、零自动重试 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-06 | snapshot 身份必须用稳定的 `snapshot_binding_digest`，不得用随 attempt/fence 变化的 `binding_digest` 替代。 | HC §10.1 / HC:728 | HC:728；HC:339 | hard | FROZEN | PENDING | H3 | 稳定身份 digest → 通过 | attempt binding_digest 替代 → fail | 零 snapshot 身份混淆 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-07 | CAS 锁内必须重新核验 fiber、episode、epoch 与 snapshot_binding_digest。 | HC §10.1 / HC:733 | HC:733 | hard | FROZEN | PENDING | H3 | 锁内重验一致 → 通过 | stale fiber/episode/epoch/digest 被接受 → fail | 零错误归属 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-08 | revision 溢出必须 fail closed，不 wraparound。 | HC §10.1 / HC:733 | HC:733 | hard | FROZEN | PENDING | H3 | 正常范围 → 通过 | 溢出后回绕 → fail | 零回绕 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-09 | CAS、业务 settlement 与对应 terminal event 必须一起提交，不得部分提交。 | HC §10.1 / HC:733；HC §9.3 / HC:677 | HC:733；HC:677 | hard | FROZEN | PENDING | H3 | 三者同事务 → 通过 | 部分提交/分裂 → fail | 零部分状态 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-10 | 失败、observe、inverse、teardown、audit_only 不得写回 state。 | HC §5.7 / HC:240-247；HC §10.1 / HC:733 | HC:240-247 | hard | FROZEN | PENDING | H3 | 仅成功 dispatch 写 state | 任一非成功操作写 state → fail | 零错误 state 写回 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-11 | state_digest 必须由 Host 从新 bytes 计算，不得信任 guest 提交的 digest。 | HC §10.1 / HC:731 | HC:731 | hard | FROZEN | PENDING | H3 | Host 计算 → 通过 | guest digest 被信任 → fail | 零伪造 digest | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-12 | response.state.revision 是候选状态所依据的旧 revision，不是 guest 建议的新 revision；首次写回为 0，随后等于 request revision。 | HC §5.8 / HC:253；HC §10.1 / HC:733 | HC:253；HC:733 | hard | FROZEN | PENDING | H3 | 旧 revision 匹配 → 通过 | guest 返回新 revision/不一致 → `invalid_response` | 零 guest 递增 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-13 | H3 必须先验证既有 episode 持久化模型能否无损承载该逻辑状态；如不具备，需要独立 additive migration、guard、profile 协调与写域裁决，不得回改 migration 18。 | HC §10.2 / HC:748 | HC:748 | hard | INCOMPLETE | PENDING | H3 | 持久化承载验证通过 | 无 schema 仍宣称闭环、回改 18 → fail | 零未裁决 schema | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-14 | `committed_view`、`iterator`、`episode_epoch` 与 snapshot revision 语义不同，不得借用现有字段隐藏新状态机。 | HC §10.1 / HC:733 | HC:733 | hard | FROZEN | PENDING | H3 | 字段语义分离 → 通过 | 借用字段混淆状态机 → fail | 零语义借用 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-15 | CAS 冲突后不得以“读取最新 snapshot 后重复 send”修复；若已发生外部执行，保持外部不可变结局并进入 settlement debt/reconcile。 | HC §10.1 / HC:733 | HC:733 | hard | FROZEN | PENDING | H3 | 冲突后按债务/对账处理 | 自动重发、覆盖外部结局 → fail | 零自动重发、零外部结局改写 | H3:test_cordis_harness.py | 未运行 | 无 |
| CAS-16 | state_revision_after 与 state_digest_after 必须成对出现，且仅用于成功、实际 CAS 已提交的 dispatch。 | HC §8.5 / HC:555 | HC:555 | hard | FROZEN | PENDING | H3 | 成功 CAS 后成对 → 通过 | 单个出现、失败时出现 → fail | 零半份 state 事实 | H3:test_cordis_harness.py | 未运行 | 无 |

## 16. OBS — 只读观察、无 SQL 与观察不产生 permit

> 覆盖 observe 的只读授权、无任意 SQL、无 permit/claim、无业务状态变化、响应无 state/inverse_hint、不推进 producer/cursor，以及 H3 持久化验证。Owner：H3；H2 负责响应校验。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| OBS-01 | observe 只读；不得创建 claim、execution permit 或执行授权。 | HC §10.2 / HC:737-744；HC §8.6 / HC:605 | HC:737-744；HC:605 | hard | FROZEN | PENDING | H3 | 授权观察已有上下文 → 返回观察 | observe 创建 permit/claim → fail | 零执行授权 | H3:test_cordis_harness.py | 未运行 | 无 |
| OBS-02 | observe 不得变成任意 SQL、通用 query handle 或写 CTE/危险函数入口。 | HC §10.2 / HC:739 | HC:739；T6:158-166 | hard | FROZEN | PENDING | H3 | 仅授权观察面 → 通过 | 任意 SQL/多语句/写 CTE → fail | 零 SQL 后门 | H3:test_cordis_harness.py | 未运行 | 无 |
| OBS-03 | observe 只能读取已授权的 frozen invocation context、episode snapshot、attempt 摘要、允许的 debt/terminal 观察结果。 | HC §10.2 / HC:737-743 | HC:737-743 | hard | FROZEN | PENDING | H3 | 授权字段 → 通过 | 未授权字段/跨 principal 读取 → fail | 零越权读取 | H3:test_cordis_harness.py | 未运行 | 无 |
| OBS-04 | observe 不创建 attempt event，不改变业务状态、claim、delivery、debt、producer 或 stream。 | HC §8.1 / HC:467；HC §8.6 / HC:605 | HC:467；HC:605 | hard | FROZEN | PENDING | H3 | observe 无事件/无状态变化 | observe 写事件/状态 → fail | 零写 | H3:test_cordis_harness.py | 未运行 | 无 |
| OBS-05 | observe 不得触发 process、provider、inverse 或 teardown。 | HC §10.2 / HC:744 | HC:744 | hard | FROZEN | PENDING | H3 | 纯读取 → 通过 | 触发外部动作/清理 → fail | 零副作用 | H3:test_cordis_harness.py | 未运行 | 无 |
| OBS-06 | observe 响应不得携带 state 或 inverse_hint；违规以 `invalid_response` 拒绝。 | HC §5.7 / HC:235；HC §5.8 / HC:247 | HC:235；HC:247 | hard | FROZEN | PENDING | H2 | observe 仅 output/error → 通过 | observe 返回 state/inverse_hint → `invalid_response` | 零错误写回 | H2:test_cordis_harness.py | 未运行 | 无 |
| OBS-07 | 权威 observer 读取不要求调用 guest；若经 G5 执行纯观察 guest，其 execution evidence 不得解释成业务写入权限。 | HC §8.6 / HC:605 | HC:605 | hard | FROZEN | PENDING | H3 | 权威 observer 读取 → 通过 | G5 观察 evidence 当写权限 → fail | 零权限提升 | H3:test_cordis_harness.py | 未运行 | 无 |
| OBS-08 | observe 不推进 producer 水位，不创建 stream entry 或 cursor。 | HA §3.4 / HA:132；HA §5.2 / HA:196 | HA:132；HA:196 | hard | FROZEN | PENDING | G8-S/H3 | observe 零 producer/entry | observe 推进 producer/写 entry → fail | 零水位漂移 | G8-S:test_stream_append.py | 未运行 | 无 |
| OBS-09 | observe 请求的额外字段、未授权 query 或非闭集 op 必须拒绝。 | HC §5.1 / HC:160；HC §10.2 / HC:737-744 | HC:160；HC:737-744 | hard | FROZEN | PENDING | H2/H3 | 闭集 observe 请求 → 通过 | 额外字段/任意 query → `unknown_field` / `refused` | 零越权 | H2:test_cordis_harness.py | 未运行 | 无 |
| OBS-10 | H3 必须验证既有 episode 持久化模型可承载 observe 所需逻辑状态；不足时先做 additive migration 与写域裁决。 | HC §10.2 / HC:748 | HC:748 | hard | INCOMPLETE | PENDING | H3 | 持久化验证通过 | 无承载仍宣称闭环 → fail | 零未裁决 schema | H3:test_cordis_harness.py | 未运行 | 无 |

## 17. INV — Closed-op inverse、顺序、pin 与失败入债

> 覆盖 service/listener/child 三种 contribution 的 closed-op inverse、非法 descriptor 拒绝、seq DESC、原身份核验、live pin、child tombstone、失败入债、重复 inverse 与 descriptor 收窄。Owner：H3；对应 T1 H-05/H-09、D-G5H-05。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| INV-01 | service/listener 的 inverse 精确形状为 `{op: delete_row}`，不得附加额外字段。 | HC §11.1 / HC:756-757 | HC:752-763 | hard | FROZEN | PENDING | H3 | delete_row → 通过 | 其他 op/额外字段 → `refused` | 零错误逆操作 | H3:test_cordis_harness_inverse.py | 未运行 | D-G5H-05 |
| INV-02 | child 的 inverse 精确形状为 `{op: dispose_child}`，descriptor 必须精确 `{child_fiber_id}`。 | HC §11.1 / HC:758 | HC:752-763 | hard | FROZEN | PENDING | H3 | dispose_child + child_fiber_id → 通过 | 缺/多字段、错误 op → `refused` | 零错误子资源清理 | H3:test_cordis_harness_inverse.py | 未运行 | D-G5H-05 |
| INV-03 | 非法 descriptor（非闭集 kind/op/字段）必须拒绝，不进入首版。 | HC §11.1 / HC:759；HC §11.1 / HC:763 | HC:759；HC:763 | hard | FROZEN | PENDING | H3 | 闭集内 descriptor → 通过 | 任意 descriptor/补偿参数 → `refused` | 零通用 inverse 执行 | H3:test_cordis_harness_inverse.py | 未运行 | D-G5H-05 |
| INV-04 | closing 必须按 contribution.seq DESC 处理。 | HC §11.1 / HC:763 | HC:763；T1:50 | hard | FROZEN | PENDING | H3 | seq 3→2→1 → 通过 | 升序/乱序 → fail | 零错误收尾顺序 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-05 | 每个 contribution seq 只能有一个 inverse attempt；不得重复使用 inverse_started/done 或一个 attempt 覆盖多个 seq。 | HC §8.1 / HC:465；HC §11.1 / HC:763 | HC:465；HC:763 | hard | FROZEN | PENDING | H3 | 每 seq 一个 attempt → 通过 | 复用 attempt、多个 seq 共用一个 → fail | 零重复/漏 seq | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-06 | 处理前必须锁定 contribution 并核验原 ownership、epoch、descriptor、contract 与 inverse digest。 | HC §11.1 / HC:763 | HC:763 | hard | FROZEN | PENDING | H3 | 原身份匹配 → 通过 | stale/mismatch → `refused` | 零错误释放 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-07 | 存在阻塞 release 的 live pin 时不得释放 contribution。 | HC §11.1 / HC:763；HC §11.2 / HC:772 | HC:763；HC:772 | hard | FROZEN | PENDING | H3 | 无 live pin → 通过 | 有 live pin 仍 release → fail | 零提前释放 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-08 | child inverse 必须验证 child disposal/tombstone 后置条件。 | HC §11.1 / HC:758；HC §11.1 / HC:763 | HC:758；HC:763 | hard | FROZEN | PENDING | H3 | tombstone 成立 → 通过 | 无 tombstone 仍 applied → fail | 零虚假 child 清理 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-09 | inverse 失败或无法证明必须登记 inverse debt，不得写虚假 released/applied。 | HC §11.1 / HC:763；HC §11.2 / HC:782-786 | HC:763；HC:782-786 | hard | FROZEN | PENDING | H3 | 失败 + debt → 通过 | 失败写 applied/released → fail | 零虚假成功、debt 必建 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-10 | 已处理相同 seq 的 inverse 只能 replay，不得重复 apply。 | HC §11.1 / HC:763 | HC:763 | hard | FROZEN | PENDING | H3 | 同 seq 重复 → replay | 重复 apply → fail | 零重复副作用 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-11 | 空 contribution 集合不要求伪造 inverse 事件。 | HC §11.1 / HC:763 | HC:763 | hard | FROZEN | PENDING | H3 | 空集合 → 无 inverse 事件 | 伪造 inverse_started/done → fail | 零虚假事件 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-12 | 只有所有 seq 都已应用、已结算或按设计合法入债后，才允许推进 close 判定。 | HC §11.1 / HC:763 | HC:763 | hard | FROZEN | PENDING | H3 | 全部完成/入债 → close | 有 pending seq 仍 close → fail | 零提前 close | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-13 | 外部 inverse 不得持有 DB transaction 等 IO；DB 事务内不做外部 IO。 | HC §11.1 / HC:763；T1:50 | HC:763；T1:50 | hard | FROZEN | PENDING | H3 | 外部 inverse 在事务外执行 | 事务内外部 IO → fail | 零长事务/锁等待 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-14 | 首版不得扩展 arbitrary inverse descriptor；migration 18 不提供通用 descriptor DML。 | HC §11.1 / HC:763；HC §12.2 / HC:830 | HC:763；HC:830 | hard | FROZEN | PENDING | H3 | 仅 closed-op → 通过 | 通用 descriptor/新迁移夹带 → fail | 零越权扩展 | H3:test_cordis_harness_inverse.py | 未运行 | D-G5H-05 |
| INV-15 | teardown 必须沿原始冻结 pin，不得重新解析 latest provider。 | HC §11.1 / HC:763；HC §11.2 / HC:770 | HC:763；HC:770 | hard | FROZEN | PENDING | H3 | 沿冻结 pin → 通过 | latest 替换 → fail | 零错误 provider 收尾 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-16 | `inverse_hint` 不创建新的 execution obligation，不替代 `contribution.inverse`。 | HC §5.8 / HC:259 | HC:259 | hard | FROZEN | PENDING | H2/H3 | 提示仅作候选 → 通过 | 用 hint 当授权/替代 inverse → fail | 零伪造 obligation | H2:test_cordis_harness.py | 未运行 | 无 |
| INV-17 | unknown inverse 必须进入 debt/blocked_unknown，不得当 applied/released。 | HC §11.2 / HC:786 | HC:786；T6:58-66 | hard | FROZEN | PENDING | H3 | unknown + debt → 通过 | unknown 当 applied → fail | 零虚假释放 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-18 | inverse 失败使用 `inverse` debt kind；teardown/cleanup 失败使用 `cleanup` debt kind。 | HC §11.2 / HC:782-784 | HC:782-784 | hard | FROZEN | PENDING | H3 | 正确 debt kind → 通过 | 错误 debt kind → fail | 零错误债务分类 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| INV-19 | 完整 inverse descriptor 的扩展属于 H3 单独前置变更申请，不属于 migration 18；当前仅记录收窄范围。 | HC §11.1 / HC:763 | HC:763；T1:92-96 | hard | DOCUMENTED | PENDING | H3 | 首版 closed-op 记录在案 | 未获准扩展 → fail | 零未裁决扩展 | H3 design audit | 未运行 | D-G5H-05 |

## 18. TD — Pin-aware teardown、cleanup debt 与重复清理

> 覆盖 teardown-safe、冻结 pin、cleanup debt、重复清理、pin release 独立、teardown 不改 snapshot 与 unknown/late audit。Owner：H3。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TD-01 | provider retiring 后，非 teardown-safe 调用必须拒绝；teardown-safe 才可继续。 | HC §11.2 / HC:771 | HC:769-774 | hard | FROZEN | PENDING | H3 | teardown-safe 调用 → 通过 | retiring 后普通调用 → `refused` | 零 retiring 后执行 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-02 | teardown invocation 必须沿已冻结 pin 解析；不得用 latest 替换。 | HC §11.2 / HC:770 | HC:770 | hard | FROZEN | PENDING | H3 | 冻结 pin → 通过 | latest 替换 → fail | 零错误 provider 清理 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-03 | teardown 失败或取消必须登记 cleanup debt，并保持 barrier 限制；不得伪造 torn_down(applied)。 | HC §11.2 / HC:783；HC §11.3 / HC:792 | HC:783；HC:792 | hard | FROZEN | PENDING | H3 | 失败 + cleanup debt → 通过 | 失败写 applied、无 debt → fail | 零虚假清理成功、barrier 保持 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-04 | `torn_down(result=failed)` 必须携带 reason_code 与 debt_id；不得把 failed 当 applied。 | HC §8.6 / HC:585-595；HC §8.5 / HC:555 | HC:585-595；HC:555 | hard | FROZEN | PENDING | H3 | failed + reason/debt → 通过 | failed 无 reason/debt、当 applied → fail | 零虚假成功 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-05 | 重复 cleanup 不得重复 apply；已处理目标只能 replay。 | HC §11.1 / HC:763 | HC:763 | hard | FROZEN | PENDING | H3 | 重复清理 → replay | 重复 apply → fail | 零重复清理副作用 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-06 | teardown request kind 固定 op `teardown`，迁移图为 prepared→dispatched→torn_down；不得另造开始事件。 | HC §5.4 / HC:200；HC §8.6 / HC:585-595 | HC:200；HC:585-595 | hard | FROZEN | PENDING | H3 | 合法 teardown 请求 → 通过 | 错误 op/缺 dispatched → fail | 零非法 teardown 链 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-07 | live pin 阻止 contribution release；pin release 与 episode close 是独立操作，不得以 close 替代 release。 | HC §11.2 / HC:772-773 | HC:772-773 | hard | FROZEN | PENDING | H3 | 分别 release/close → 通过 | close 代替 release、live pin 下 release → fail | 零错误释放/关闭 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-08 | teardown/cleanup 失败必须使用 `cleanup` debt kind。 | HC §11.2 / HC:783 | HC:782-784 | hard | FROZEN | PENDING | H3 | cleanup debt → 通过 | 错误 kind → fail | 零错误债务分类 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-09 | teardown 不得改变通用 episode snapshot；成功 output 为零长度 bstr。 | HC §5.7 / HC:247 | HC:247 | hard | FROZEN | PENDING | H3 | teardown 成功零长度 output | teardown 写 state/非零 output → fail | 零 snapshot 污染 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-10 | teardown 不得重新解析 latest provider；冻结对象与预算随 pin 固定。 | HC §11.2 / HC:770-774 | HC:769-774 | hard | FROZEN | PENDING | H3 | 冻结范围 → 通过 | 调用时放宽/替换 → fail | 零冻结范围漂移 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| TD-11 | teardown unknown 后只允许 torn_down(audit_only=true) 的受控迟到审计；不得普通 torn_down 覆盖 unknown。 | HC §8.7 / HC:615 | HC:607-617 | hard | FROZEN | PENDING | H3 | unknown + 迟到证据 → audit-only | 普通 torn_down 覆盖 → fail | 零 unknown 覆盖 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |

## 19. DEBT — unknown、accepted_unknown、resolution 与终态不可改写

> 覆盖 unknown 建债、debt 引用不等于 resolved、accepted_unknown 仅 operator、阻塞 dispose/successor、resolution append-only、迟到审计不结债、失败分类与自动重试禁止。Owner：H1/H3/H4。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| DEBT-01 | unknown 必须形成 debt（execution/dispatch/inverse/cleanup/settlement 之一），并 surfaced；不得伪造 success/not_sent。 | HC §11.2 / HC:778-784；HC §7.4 / HC:440 | HC:778-784；HC:440 | hard | FROZEN | PENDING | H1/H3 | unknown + 正确 debt kind → 通过 | unknown 无 debt、伪造 success/not_sent → fail | debt 必建、结局不可伪造 | H1:test_g5h_registry.py | 未运行 | 无 |
| DEBT-02 | debt 引用不等于 debt 已解决；当前状态必须从 Cordis debt authority 读取。 | HC §8.8 / HC:630；HC §8.8 / HC:635 | HC:630；HC:635 | hard | FROZEN | PENDING | H1 | 从 authority 读取 → 通过 | 把引用当 resolved → fail | 零错误 ready | H1:test_g5h_registry.py | 未运行 | 无 |
| DEBT-03 | accepted_unknown 只能由 operator `debt_resolve` 写入，表示风险被接受但仍不是 success。 | HC §11.2 / HC:786 | HC:786 | hard | FROZEN | PENDING | H3 | operator debt_resolve → accepted_unknown | Harness/runtime 自行 resolve、accepted 当 success → fail | 零越权 resolve、零成功伪造 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| DEBT-04 | accepted_unknown 仍阻塞 dispose，并在 resolved 前阻止 successor。 | HC §11.2 / HC:786 | HC:786；T1:51 | hard | FROZEN | PENDING | H3 | resolved 后才继续 → 通过 | accepted_unknown 时 dispose/successor → fail | 零提前清理/后继 | H3:test_terminal_barrier.py | 未运行 | 无 |
| DEBT-05 | resolution history 必须 append-only；不得改写原 outcome 或 terminal receipt。 | HC §11.2 / HC:786；T1:51 | HC:786；T1:51 | hard | FROZEN | PENDING | H3 | 追加 resolution → 通过 | 改写 outcome/receipt → fail | 零终态改写 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| DEBT-06 | late audit 不得 resolve debt，也不得改变 debt 状态。 | HC §8.7 / HC:617 | HC:617 | hard | FROZEN | PENDING | H1/H3 | late audit 只更新审计注释 | late audit 清债 → fail | 零债务误清 | H1:test_g5h_registry.py | 未运行 | 无 |
| DEBT-07 | 失败 debt kind 映射：tool dispatch unknown→execution；listener dispatch unknown→dispatch；inverse unknown/failure→inverse；teardown/cleanup failure→cleanup；projection unavailable→settlement。 | HC §11.2 / HC:778-784 | HC:778-784 | hard | FROZEN | PENDING | H3 | 正确分类 → 通过 | 错误分类 → fail | 零错误债务语义 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |
| DEBT-08 | unknown 不得被 Host 改写为 success/failure，也不得自动重发。 | HC §8.7 / HC:617；HC §11.2 / HC:786 | HC:617；HC:786 | hard | FROZEN | PENDING | H1/H4 | 保持 unknown + debt | 改写/自动重发 → fail | 零结局改写、零自动重试 | H1:test_g5h_registry.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| DEBT-09 | 自动 retry 禁止；新 physical attempt 需独立授权与 durable policy/evidence/wire-key 准入。 | HC §11.2 / HC:786；HC §9.4 / HC:706 | HC:786；HC:706 | hard | FROZEN | PENDING | H1/H4 | 独立授权新 attempt → 通过 | send_uncertain 自动 retry、同 input 自动重发 → fail | 零自动重试 | H1:test_g5h_registry.py；H4:test_cordis_harness_process.py | 未运行 | 无 |
| DEBT-10 | V25 settled 但精确响应/ToolResultRecord 缺失时必须停止 projection，追加 settlement debt/quarantine；不得伪造 response。 | HC §7.4 / HC:448；HC §9.4 / HC:708 | HC:448；HC:708 | hard | FROZEN | PENDING | H4 | 缺响应 → debt/quarantine | 伪造 response/改原 outcome → fail | 零伪造响应 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| DEBT-11 | 已有 Cordis writer 创建同一债务时必须复用，不重复插入；新 debt 由合法 writer 创建。 | HC §11.2 / HC:786 | HC:786 | hard | FROZEN | PENDING | H1/H3 | 复用既有 debt → 通过 | 重复插入 → fail | 零重复债务 | H1:test_g5h_registry.py | 未运行 | 无 |
| DEBT-12 | migration 18 不获得任意 debt DML 权限；若 writer 未覆盖新失败类别，必须先提出 additive authority 扩展需求。 | HC §12.2 / HC:830；HC §11.2 / HC:786 | HC:830；HC:786 | hard | FROZEN | PENDING | H1 | 走现有 writer → 通过 | 18 直接改写 debt/通用 DML → fail | 零越权 DML | H1:test_g5h_registry.py | 未运行 | 无 |
| DEBT-13 | operator 只能经 SECURITY DEFINER `debt_resolve` 提交 resolved/accepted_unknown；普通 runtime 不能 resolve。 | HC §11.2 / HC:786；T1:51 | HC:786；T1:51 | hard | FROZEN | PENDING | H3 | operator 经受控入口 → 通过 | runtime 直接 resolve → fail | 零越权解决 | H3:test_cordis_harness_inverse.py | 未运行 | 无 |

## 20. BAR — 六阶段 terminal barrier、ready 与 successor

> 覆盖六阶段不变、无第七阶段、未决债务阻止 ready、cleanup/resolution 阻止 successor、accepted_unknown 限制、terminal digest 不因迟到证据改写、seal 不等于 ready、delivery debt 例外、Cordis 独占 successor 与锁内重验。Owner：H3；WP0 负责 terminal trigger 原子性。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BAR-01 | terminal barrier 六阶段必须保持：drain → recheck → assemble → publish → teardown → ready_for_successor。 | HC §11.3 / HC:790 | HC:788-792；T1:53 | hard | FROZEN | PENDING | H3 | 六阶段完整 → 通过 | 缺/改阶段 → fail | 零 barrier 变更 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-02 | 不得增加第七阶段；Harness unknown 是 attempt 结局，不是 run terminal。 | HC §11.3 / HC:792 | HC:792 | hard | FROZEN | PENDING | H3 | 六阶段、unknown 不触发 run terminal | 第七阶段/unknown 当 run terminal → fail | 零第七阶段 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-03 | 未解决的 execution/dispatch/inverse/compensation/settlement debt 必须阻止 ready。 | HC §11.3 / HC:792 | HC:792 | hard | FROZEN | PENDING | H3 | debt 清零 → ready | 有未决 debt 仍 ready → fail | 零提前 ready | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-04 | 未完成 cleanup 与待处理追加 resolution 必须阻止 successor。 | HC §11.3 / HC:792 | HC:792 | hard | FROZEN | PENDING | H3 | cleanup/resolution 完成 → successor | 未完成仍 successor → fail | 零提前 successor | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-05 | accepted_unknown 不是 success，仍受原 dispose/successor 限制。 | HC §11.3 / HC:792 | HC:792；T1:51 | hard | FROZEN | PENDING | H3 | resolved 后才继续 | accepted_unknown 当成功/允许 successor → fail | 零风险接受误读 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-06 | terminal 与 published barrier digest 不得因迟到 evidence 重写。 | HC §11.3 / HC:792 | HC:792 | hard | FROZEN | PENDING | H3 | 迟到证据只更新审计 | 重写 terminal/barrier digest → fail | 零 digest 改写 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-07 | stream 已封口不得推断 readiness 已满足。 | HC §11.3 / HC:792；HA §8.2 / HA:279 | HC:792；HA:279 | hard | FROZEN | PENDING | G8-S/H3 | seal 与 readiness 分别判定 | seal 即 ready → fail | 零错误推断 | G8-S:test_stream_terminal.py；H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-08 | delivery debt 不得被误用为阻止所有 successor 的统一条件。 | HC §11.3 / HC:792 | HC:792 | hard | FROZEN | PENDING | H3 | 按 debt 类型判定 | delivery debt 阻止所有 successor → fail | 零过度阻塞 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-09 | successor 由 Cordis 创建并切换 binding；不得重开旧 run、重放原 attempt 或直接写 readiness/binding。 | HC §11.3 / HC:792；T1:53 | HC:792；T1:53 | hard | FROZEN | PENDING | H3 | Cordis 创建 successor → 通过 | Harness 直接创建/切 binding → fail | 零越权 successor | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-10 | successor 创建前必须同锁重验 run/generation/ready/terminal digest、live pin 与 blocking debt。 | HC §11.3 / HC:792；T1:53 | HC:792；T1:53 | hard | FROZEN | PENDING | H3 | 锁内重验一致 → 通过 | stale digest/live pin/debt 未清 → fail | 零提前/错误 successor | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-11 | 不得直接写 readiness/binding 或由 guest 提交 readiness 判定。 | HC §3 / HC:86；T1:53 | HC:86；T1:53 | hard | FROZEN | PENDING | H3 | 经 Cordis writer → 通过 | 直接写 readiness/binding → fail | 零越权写 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-12 | run `blocked_unknown` 不触发 stream seal。 | HC §11.3 / HC:792；HA §8.1 / HA:273 | HC:792；HA:273 | hard | FROZEN | PENDING | G8-S | blocked_unknown 不 seal | blocked_unknown 触发 seal → fail | 零误 seal | G8-S:test_stream_terminal.py | 未运行 | 无 |
| BAR-13 | WP0/H1 必须证明 terminal trigger 与六阶段 barrier 原子性；trigger 不得破坏 barrier witness。 | HA §13.1 / HA:518 | HA:511-528 | hard | INCOMPLETE | PENDING | WP0/H1 | 联合审计与原子性证明 → 通过 | trigger 破坏 witness/无法证明 → STOP | 零 barrier 破坏 | WP0/H1 audit | 未运行 | D-G5H-03 |
| BAR-14 | successor/debt/pin 的最终重验必须覆盖 accepted_unknown、cleanup 与 pending resolution；不得只检查 run terminal。 | T1:53；HC §11.3 / HC:792 | T1:53；HC:792 | hard | FROZEN | PENDING | H3 | 完整重验 → 通过 | 只检查 terminal → fail | 零遗漏阻塞条件 | H3:test_terminal_barrier.py | 未运行 | 无 |
| BAR-15 | run terminal 之后不得重开旧 run 或重放原 attempt；binding 切换只能由 Cordis 权威事务完成。 | T1:53；HC §11.3 / HC:792 | T1:53；HC:792 | hard | FROZEN | PENDING | H3 | 新 run + 切换 binding → 通过 | 重开旧 run/重放 attempt → fail | 零旧 run 重开 | H3:test_terminal_barrier.py | 未运行 | 无 |

## 21. PROC — S3 V25 process 边界、framing、一次动作与恢复

> 覆盖 V25 framing、strict JSON、one-shot、ACK loss、外部 IO 事务边界、descriptor mapping、timeout/cancel/crash、restore、cleanup、真实 owner 与四标签映射。**S3 仅 H4 获准后启用；所有行 DOCUMENTED，Machine Status 仍 PENDING。** Owner：H4。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| PROC-01 | V25 process framing 上限：request ≤1 MiB（含 LF）、response ≤64 KiB（含 LF）、stderr ≤16 KiB 或 descriptor 更小值。 | HC §4 / HC:142 | HC:142 | hard | DOCUMENTED | PENDING | H4 | limit-1/limit 控制 → 通过 | 超限 → 拒绝 | 零超限帧 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-02 | S3 response 必须是 strict JSON，不保证是 canonical JSON；不得假设 canonical 才能解析。 | HC §4 / HC:142 | HC:142 | hard | DOCUMENTED | PENDING | H4 | strict JSON → 通过 | 非 JSON、只接受 canonical → fail | 零错误拒绝合法 JSON | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-03 | S3 首发只支持 one-shot process；不得把 reservation 当跨 attempt 去重键，不得自动 retry。 | HC §13.3 / HC:923；HC §9.3 / HC:679-694 | HC:923；HC:679-694 | hard | DOCUMENTED | PENDING | H4 | one-shot + 独立授权 → 通过 | 自动 retry、reservation 当 key → fail | 零重复副作用 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-04 | ACK loss 只重读原 producer/seq 与已提交事实；不重新执行 guest/process，不生成新 identity。 | HA §6.2 / HA:220；HC §9.2 / HC:664 | HA:220；HC:664 | hard | DOCUMENTED | PENDING | H4 | ACK loss → 重读 | 重执行/新 identity → fail | 零重复执行 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-05 | DB transaction 内不做外部 IO；外部 target 结束当前 step，父回滚不得撤销已发生外部动作，归因不得依赖父事务 receipt。 | HC §9.3 / HC:679-694；T6:108-116 | HC:679-694；T6:108-116 | hard | DOCUMENTED | PENDING | H4 | 事务外执行 + 独立 obligation → 通过 | 事务内外部 IO、依赖父 receipt → fail | 零事务内 IO、零归因丢失 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-06 | S3 顺序必须为 claim/prepared commit → obligation 独立提交 → V25 intent/claim → committed boundary → revalidate/IdleGuard → 单次 process 动作 → evidence → settle → Cordis projection → terminal event。 | HC §9.3 / HC:679-694 | HC:679-694；T6:108-116 | hard | DOCUMENTED | PENDING | H4 | 完整顺序 → 通过 | 缺 boundary/evidence、动作先于提交 → fail | 零未授权动作、零半链 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-07 | S3 通过 descriptor 批准的 `args.input` 业务映射传递操作/输入；不把 Harness CBOR 裸字节帧交给 process，不新增 V25 顶层字段。 | HC §4 / HC:142；HC §13.3 / HC:923 | HC:142；HC:923 | hard | DOCUMENTED | PENDING | H4 | 批准 mapping → 通过 | 裸 CBOR、新增顶层字段、未批准 mapping → fail | 零 wire 扩张 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-08 | timeout/cancel/crash 必须按 unknown/reconcile 处理；不得把 timeout 当确定 failure 自动重试。 | HC §9.4 / HC:706-707；HC §13.3 / HC:923 | HC:706-707；HC:923 | hard | DOCUMENTED | PENDING | H4 | timeout → unknown/debt | timeout 当 failure 自动 retry → fail | 零错误重试、零伪造失败 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-09 | PG restore 或 owner generation 不连续时必须默认关闭 dispatch，并在恢复世代完成对账；不得以缺行推断 not_sent。 | HC §9.4 / HC:712 | HC:712 | hard | DOCUMENTED | PENDING | H4 | restore 对账 → 通过 | 缺行推断 not_sent、继续 dispatch → fail | 零重复动作 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-10 | 没有获准 descriptor mapping 的 process profile 必须拒绝；S3 仅在 H4 获准后启用。 | HC §13.3 / HC:923 | HC:923 | hard | DOCUMENTED | PENDING | H4 | 已批准 profile → 通过 | 未批准 profile 启用 → fail | 零未批准启用 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-11 | process 执行后必须完成 cleanup/obligation 收尾；不得留下 orphan 进程或未结算责任。 | HC §13.1 / HC:890；HA §13.3 / HA:562 | HC:890；HA:562 | hard | DOCUMENTED | PENDING | H4 | 正常 cleanup → 通过 | orphan/未结算 → fail | 零 orphan | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-12 | 必须使用真实 native owner 与 V25 evidence；不得以 fake owner、mock 或旧 process 证据替代。 | HC §13.1 / HC:890；HC §13.3 / HC:925 | HC:890；HC:925 | hard | DOCUMENTED | PENDING | H4 | 真实 owner→process round trip → 通过 | fake/mock/旧证据 → fail | 零虚假闭环 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-13 | V25 四标签到 Cordis 映射必须正确：responded_ok→succeeded、responded_error→failed、known_not_sent→not_sent、send_uncertain→unknown；不得把 send_uncertain 当 failure。 | HC §7.4 / HC:435-452 | HC:435-452 | hard | DOCUMENTED | PENDING | H4/H2 | 四标签映射 → 通过 | 错误映射/自动重试 → fail | 零标签混淆 | H4:test_cordis_harness_process.py；H2:test_settlement_projection.py | 未运行 | 无 |
| PROC-14 | 不得把 V25 `reservation` 当作业务 request key 或跨 attempt 去重键。 | HC §4 / HC:142 | HC:142 | hard | DOCUMENTED | PENDING | H4 | 独立 request key → 通过 | reservation 当 key → fail | 零去重绕过 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-15 | 任意 stdout 不得当作可投影的 Harness response；response 必须按批准 mapping 归一化。 | HC §4 / HC:142 | HC:142 | hard | DOCUMENTED | PENDING | H4 | 批准 response mapping → 通过 | stdout 当 response → fail | 零错误投影 | H4:test_cordis_harness_process.py | 未运行 | 无 |
| PROC-16 | S3 二进制 state 表示、结果归一化与真实 owner→process round trip 必须由 H4 冻结；无批准映射不得准入。 | HC §13.3 / HC:923 | HC:923 | hard | DOCUMENTED | PENDING | H4 | 映射冻结并验证 → 通过 | 无映射/有损表示 → fail | 零未批准准入 | H4:test_cordis_harness_process.py | 未运行 | 无 |

## 22. BOUND — 文档边界、非目标、写域与不授权声明

> 覆盖 H0 四文档范围、无代码/SQL/测试、无 activation/signoff、§13.4 路径缺口、S2/S4 deferred、G6/G7 非目标、未来路径登记不等于授权、冻结面不可改、retention INCOMPLETE、H5/H5b 边界与未跟踪文件证据纪律。Owner：H0 文档边界。

| ID | Requirement | Contract | Basis | Class | Doc Status | Machine Status | Owner Phase | Positive | Negative | Invariant | Target | Evidence | Deviation |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| BOUND-01 | H0 只交付 HC、HA、HM、HL 四份文档；不实现代码、SQL、migration、stream、测试或 guest fixture。 | HC §1 / HC:27；PLAN §4.1 / PLAN:25-30 | HC:27；PLAN:25-30 | hard | DOCUMENTED | PENDING | H0 | 四文档交付 → 通过 | 新增代码/SQL/测试/migration → fail | 零越界实现 | H0 文档审计 | 未运行 | 无 |
| BOUND-02 | 不得声称 gate 通过、H0 `DOCUMENTATION FROZEN`、G0 freeze、production activation 或 owner signoff。 | HC §1 / HC:17；HC §13.3 / HC:927 | HC:17；HC:927 | hard | DOCUMENTED | PENDING | H0 | 明确非 gate 通过/非 activation → 通过 | 宣称 gate 通过/activation/signoff → fail | 零虚假状态 | H0 文档审计 | 未运行 | 无 |
| BOUND-03 | 主设计 §13.4 尚无 G5H/G8-S 联合路径；H0 只登记后续 Create/Modify 需求，不越权修改；H1 前必须正式裁决。 | HC §16.1 / HC:1051；HC §16.3 / HC:1106；主设计 §13.4 / docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118 | HC:1051；HC:1106 | hard | INCOMPLETE | PENDING | H0/H1 | 登记需求 + 正式路径裁决 → 通过 | 把登记当授权、直接写生产路径 → fail | 零越权写入 | H0/H1 path audit | 未运行 | D-G5H-06 |
| BOUND-04 | S2 与 S4 未启用；G6 zero-import 语言矩阵与 G7 host import 不是 H0 完成项；S3 仅 H4 获准后启用。 | HC §13.3 / HC:921-927；HC §1 / HC:27 | HC:921-927 | hard | DOCUMENTED | PENDING | H0 | 边界清晰 → 通过 | 宣称 S2/S4/G6/G7 完成或 S3 已启用 → fail | 零未授权启用 | H0 文档审计 | 未运行 | 无 |
| BOUND-05 | §16 路径登记只是后续 Create/Modify 登记，不是 §13.4 授权、不是 G0 freeze 调整、不是 H0 写域扩张。 | HC §16.1 / HC:1051 | HC:1051；HC:1106 | hard | DOCUMENTED | PENDING | H0 | 仅登记 → 通过 | 视为实施许可 → fail | 零自动扩权 | H0 文档审计 | 未运行 | 无 |
| BOUND-06 | 不得修改 G5 native、trust chain、receipt、G0 freeze 工件、G8-S 已发布 SQL、17/18 已发布字节或主设计 §13.4。 | HC §1 / HC:29；HC §16.3 / HC:1106 | HC:29；HC:1106 | hard | DOCUMENTED | PENDING | H0 | 只读核对 → 通过 | 修改冻结面 → STOP/fail | 零冻结面修改 | H0 文档审计 | 未运行 | 无 |
| BOUND-07 | G5H 只写 events；G8-S 独占 stream 表/cursor/seal；不得直接 DML `run_stream_entries`。 | HC §14 / HC:950；HA §1.2 / HA:43 | HC:950；HA:43 | hard | DOCUMENTED | PENDING | H0/H1 | 经 17 内部能力 → 通过 | 直接 stream DML → fail | 零直接写 | H0/H1 audit | 未运行 | 无 |
| BOUND-08 | 不新增第二套 execution/event/settlement/debt/allocator/offset/receipt authority。 | HC §1 / HC:27；HA §7.1 / HA:238 | HC:27；HA:238 | hard | DOCUMENTED | PENDING | H0 | 复用既有 authority → 通过 | 第二 authority → fail | 零双权威 | H0 文档审计 | 未运行 | 无 |
| BOUND-09 | H0 不运行测试、不连接数据库、不运行 migration、不调用 provider/网络、不制造 evidence、不 commit/push/stage。 | PLAN §6.4 / PLAN:3438-3439 | PLAN:3438-3439 | hard | DOCUMENTED | PENDING | H0 | 只写文档 → 通过 | 运行测试/制造 evidence/commit/push → fail | 零执行副作用 | H0 文档审计 | 未运行 | 无 |
| BOUND-10 | retention class 未确认；在 WP0-08 闭合前禁止 Harness stream retention 删除；retention 条款保持 INCOMPLETE。 | HA §9.3 / HA:337-339 | HA:337-339 | hard | INCOMPLETE | PENDING | WP0 | WP0-08 闭合 → 才启用删除 | 未确认删除、标 FROZEN → fail | 零提前删除 | WP0 retention audit | 未运行 | 无 |
| BOUND-11 | H5 历史结论 NO-GO；MoonBit 不在 S1；H5b 条件 GO 为并行记录，待用户裁决；不得以 H5b 关闭 D-G5H-01。 | HC §13.2 / HC:915-919 | HC:915-919；HL:8 | hard | DOCUMENTED | PENDING | H0 | 按 H0 口径 NO-GO → 通过 | 未裁决纳入 MoonBit、以 H5b 关闭 D-G5H-01 → fail | 零未裁决准入 | H0 文档审计 | 未运行 | D-G5H-01；D-G5H-10 |
| BOUND-12 | WP0/WP1/WP2 必须明确接受 HA 三张同步表；未接受前联合合同不闭合。 | HA §11 / HA:403；HA §13.1 / HA:523 | HA:403；HA:523 | hard | INCOMPLETE | PENDING | WP0/WP1/WP2 | 三表接受 → 通过 | 未接受仍宣称闭合 → fail | 零虚假闭合 | WP0/WP1/WP2 audit | 未运行 | 无 |
| BOUND-13 | HC/HA 最终交叉校对未完成；不得宣称四文件一致或 H0 完整冻结。 | HA §1.1 / HA:25；HA 状态 / HA:604 | HA:25；HA:604 | hard | INCOMPLETE | PENDING | H0-50 | 交叉校对无冲突 → 通过 | 未校对宣称一致 → fail | 零虚假一致 | H0-50 audit | 未运行 | 无 |
| BOUND-14 | 不得引用工作区未跟踪文件作为已提交机器证据；未跟踪输入只作只读设计依据。 | PLAN §6.4 / PLAN:3442-3448 | PLAN:3442-3448 | hard | DOCUMENTED | PENDING | H0 | 只引用已跟踪报告/提交 → 通过 | 引用未跟踪 scratch/草稿当已提交证据 → fail | 零证据污染 | H0 文档审计 | 未运行 | 无 |
| BOUND-15 | H5 未提交改写不得被读取、引用或修改；需要引用时只写“H5 已提交结论 NO-GO，另有未提交改写待用户裁决”。 | HC §13.2 / HC:917 | HC:917 | hard | DOCUMENTED | PENDING | H0 | 使用规定表述 → 通过 | 读取/引用/修改未提交改写 → fail | 零未提交内容进入证据 | H0 文档审计 | 未运行 | D-G5H-10 |

## 23. 追踪表：T1 H-01–H-14 与 T6 S1–S9

### 23.1 T1 H-01–H-14 → 行族与具体行

| T1 ID | 最小语义 | 行族 | 具体行 | 主要 Target | Machine Status |
|---|---|---|---|---|---|
| H-01 认证身份与幂等 | principal 来自认证、request replay/conflict、不得自提权 | AUTH、IDEM | AUTH-01、AUTH-02、AUTH-09、AUTH-12、IDEM-01、IDEM-09 | H2:test_cordis_harness.py | PENDING |
| H-02 持久归因 | fiber/episode/epoch/run/effect/attempt/fence 分域绑定与 receipt 关联 | AUTH、ATT、DIG、G5 | AUTH-03、AUTH-07、DIG-06、DIG-15、ATT-03、ATT-29、G5-07 | H2:test_cordis_harness.py | PENDING |
| H-03 只读发现与写时重验 | scanner/cursor 只发现，写时锁内重验 | OBS、AUTH | AUTH-05、AUTH-06、OBS-01、OBS-03、OBS-04 | H3:test_cordis_harness.py | PENDING |
| H-04 冻结依赖与能力 | 只沿 pin-scoped contract/descriptor/epoch，query 非 SQL | AUTH、G5、LANG | AUTH-04、G5-02、G5-18、LANG-01、OBS-02 | H2:test_cordis_harness.py | PENDING |
| H-05 Contribution/inverse | descriptor/contract/inverse 可校验，闭集 kind/op | INV | INV-01、INV-02、INV-03、INV-06、INV-14 | H3:test_cordis_harness_inverse.py | PENDING |
| H-06 Claim 与一次性 attempt | 只执行已 claim input，精确 attempt/fence/owner，stale 零写 | ATT、IDEM | ATT-01、ATT-02、ATT-14、ATT-16、IDEM-01、IDEM-05、IDEM-08 | H1:test_g5h_registry.py | PENDING |
| H-07 Terminal/unknown | 区分 succeeded/failed/not_sent/unknown/cancelled，receipt 不可改写 | ATT、DEBT | ATT-17、ATT-18、ATT-25、DEBT-01、DEBT-08 | H1:test_g5h_registry.py | PENDING |
| H-08 Event/cursor | global_seq/entity_seq/cursor 分域，不自行分配序号 | STR | STR-01、STR-06、STR-25、STR-27、ATT-02 | G8-S:test_stream_append.py | PENDING |
| H-09 Pin-aware teardown/inverse | seq DESC、每 contribution 一次、live pin、无事务内 IO | TD、INV | TD-01、TD-02、TD-03、INV-04、INV-07、INV-12 | H3:test_cordis_harness_inverse.py | PENDING |
| H-10 Debt 不改结局 | unknown/accepted_unknown 不改 outcome，仍阻塞 dispose/successor | DEBT、BAR | DEBT-03、DEBT-04、DEBT-05、BAR-03、BAR-05 | H3:test_cordis_harness_inverse.py | PENDING |
| H-11 分域 generation/CAS | expected generation/CAS 分域，stale 后重读 | CAS、AUTH | AUTH-05、CAS-01、CAS-04、CAS-05、CAS-06 | H3:test_cordis_harness.py | PENDING |
| H-12 Terminal barrier/successor | terminal 不等于 ready，六阶段 witness 与 Cordis successor | BAR | BAR-01、BAR-09、BAR-10、BAR-14、BAR-15 | H3:test_terminal_barrier.py | PENDING |
| H-13 外部 IO 位置 | DB 事务内无外部 IO，create-before-claim、post-commit | PROC、CR | PROC-05、PROC-06、PROC-08、CR-07、CR-13 | H4:test_cordis_harness_process.py | PENDING |
| H-14 权威写者分离 | 只经端口提交，不直接 DML 权威表 | GRD、MIG、AUTH | GRD-01、GRD-02、GRD-05、GRD-14、MIG-04、AUTH-11 | H1:test_g5h_registry.py | PENDING |

### 23.2 T6 S1–S9 → 具体负例行

| T6 ID | 反例 | 必须观察到的正确行为 | 具体负例行 | 正例控制 | Owner | Machine Status |
|---|---|---|---|---|---|---|
| S1 | provider 换代后重新解析 latest | 拒绝替换冻结 pin | AUTH-04、ENV-29 | 沿冻结 pin 调用 → 接受 | H2 | PENDING |
| S2 | 缺 inverse 账本 | 不允许伪造 close | INV-09、INV-12、INV-17、TD-03 | 完整 seq DESC + debt → close | H3 | PENDING |
| S3 | timeout 被当 failure 自动 retry | unknown/debt，零重新执行 | IDEM-10、DEBT-09、PROC-08、ATT-18 | 独立授权新 attempt | H1/H4 | PENDING |
| S4 | 旧 worker 用 effect_id 结算新 attempt | stale 零写 | AUTH-05、IDEM-05、AUTH-10 | 当前 claim/fence/owner 结算 | H1/H2 | PENDING |
| S5 | guest 伪造 principal | 权限拒绝 | AUTH-01、AUTH-07、ENV-26 | 认证连接派生 principal | H2 | PENDING |
| S6 | 两个 query reader 同时执行 | 只有一次合法 claim | OBS-01、OBS-04、IDEM-08 | 单次原子 claim | H3/H1 | PENDING |
| S7 | 外部 IO 与父事务 rollback | 独立 obligation 可恢复 | PROC-05、PROC-06、CR-07、CR-13 | 事务外执行 + 独立 settle | H4 | PENDING |
| S8 | 合法独立 ID 被拼接 | 联合身份验证拒绝 | AUTH-03、ENV-29、DIG-16 | 真实 effect/run/external 联合绑定 | H2 | PENDING |
| S9 | 缺 generation 或提前 successor | stale 或 barrier blocked | AUTH-05、CAS-04、BAR-09、BAR-10、BAR-14 | 当前 generation + 锁内重验 | H3 | PENDING |

### 23.3 反向索引：行族 → T1/T6

| 行族 | 对应 T1 H | 对应 T6 S | 说明 |
|---|---|---|---|
| AUTH | H-01、H-02、H-03、H-04、H-11、H-14 | S1、S4、S5、S8、S9 | 认证、冻结 pin、联合归因、stale |
| ENV | H-01–H-14 | S1–S9 | 协议/资源/响应负例的公共入口 |
| DIG | H-02、H-04、H-11 | S8 | digest 域、canonical bytes、身份绑定 |
| ATT | H-02、H-06、H-07 | S3、S4、S6 | 七事件、迁移图、fold、late audit |
| IDEM | H-01、H-06 | S3、S4、S6 | 幂等、一次性 attempt、ACK loss |
| CR | H-07、H-13 | S3、S7、S9 | 崩溃窗口与恢复 |
| MIG | H-14 | S9 | 17→18→19、profile、legacy |
| GRD | H-14 | S5、S6 | guard/ACL/legacy 注入 |
| STR | H-08 | S3、S9 | 七→六、producer、seal、cursor |
| G5 | H-02、H-04 | S4、S7、S8 | 两层 envelope、receipt、zero-import |
| LANG | H-04 | S5 | 语言准入与资源等级 |
| CAS | H-11 | S9 | snapshot revision CAS |
| OBS | H-03 | S6 | 只读观察、无 permit |
| INV | H-05、H-09 | S2 | closed-op inverse、seq DESC、pin |
| TD | H-09 | S2 | pin-aware teardown、cleanup debt |
| DEBT | H-07、H-10 | S2、S3 | unknown、accepted_unknown、resolution |
| BAR | H-10、H-12 | S9 | 六阶段 barrier、successor |
| PROC | H-13 | S3、S7 | S3 process、一次动作、外部 IO |
| BOUND | H-14 | S1–S9 | 文档边界、写域与不授权声明 |

## 24. H1/H2/H3/H4 阶段退出矩阵（全部 PENDING）

> 本表只列未来阶段的退出目标，不声称任何目标已通过。所有 `Machine Status` 为 `PENDING`；目标命令全部未运行。依据：PLAN §6.2 / PLAN:3240-3345；HC §15.4 / HC:1045。

| Stage | Exit ID | Exit target | Contract/Basis | Matrix rows | Target command | Machine Status |
|---|---|---|---|---|---|---|
| H1 | H1-EXIT-01 | `g5h` 精确安装 `1–5,7–21` | PLAN:3254-3255；HC:824 | MIG-03、MIG-06、MIG-08 | H1:accept --profile g5h | PENDING |
| H1 | H1-EXIT-02 | G5/G8-S profile 保持历史边界 | PLAN:3256；HC:826 | MIG-02、MIG-06 | H1:test_g5_registry.py | PENDING |
| H1 | H1-EXIT-03 | version 6 未加载 | PLAN:3257；HC:806 | MIG-01、MIG-05 | H1:test_contracts.py | PENDING |
| H1 | H1-EXIT-04 | unknown 19 正确拒绝 | PLAN:3258；HC:806 | MIG-05、MIG-09 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-05 | 两轮 clean scratch fresh apply、replay、cleanup | PLAN:3259-3260；HC:878 | MIG-10、MIG-11 | H1:accept --profile g5h | PENDING |
| H1 | H1-EXIT-06 | migration 18 manifest 与函数 inventory 通过 | PLAN:3261；HC:866 | GRD-01、GRD-02、GRD-09 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-07 | legacy event validation 行为未被放宽 | PLAN:3262；HC:832 | GRD-06、GRD-07、GRD-08 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-08 | 非 Harness kind 不能经窄 writer 写入 | PLAN:3263；HC:862 | GRD-14、AUTH-09 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-09 | 所有合法迁移与非法跳转有独立证据 | PLAN:3264；HC:635 | ATT-10–ATT-15、ATT-19–ATT-22 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-10 | 同授权并发 prepared 只有一个 attempt | PLAN:3265；HC:469 | IDEM-01、IDEM-08 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-11 | exact replay 不产生新 event/entry/allocator 消耗 | PLAN:3266；HC:673 | IDEM-02、IDEM-13 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-12 | prepared 崩溃在具备 recovery 条件时形成 unknown+debt | PLAN:3267；HC:701 | CR-01、CR-02 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-13 | 重复、跳号、冲突、迟到、sealed audit 全部可判定 | PLAN:3268；HC:673 | IDEM-03、IDEM-04、IDEM-11、STR-20、STR-21 | H1:test_g5h_registry.py | PENDING |
| H1 | H1-EXIT-14 | event/entry 正常路径原子提交与回滚 | PLAN:3269；HA:489 | STR-13、STR-15、CR-14 | G8-S:test_stream_append.py | PENDING |
| H1 | H1-EXIT-15 | authority role 审计无新增越权 | PLAN:3270；HC:880 | GRD-04、GRD-05、GRD-11 | H1:test_g5h_registry.py | PENDING |
| H2 | H2-EXIT-01 | C17、Rust 均能解析相同 Harness v1 request | PLAN:3281；HC:925 | LANG-02、LANG-03 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-02 | 同一业务向量产生相同规范化结果 | PLAN:3282；HC:925 | LANG-03 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-03 | 两轮 clean build 符合 S1 要求 | PLAN:3283；HC:906 | LANG-04、G5-11 | H2:test_g5_executor_trust_chain.py | PENDING |
| H2 | H2-EXIT-04 | 真实 G5 admission/approval/build/attestation/CAS/execute/receipt | PLAN:3284；HC:888 | G5-15、G5-18 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-05 | guest input 与 native 外层 envelope 严格分层 | PLAN:3285；HC:138-144 | G5-01、G5-02、G5-03、ENV-27、ENV-28 | H2:test_wasm_executor.py | PENDING |
| H2 | H2-EXIT-06 | ENV 系列全部正负向量通过 | PLAN:3286；HC:958-993 | ENV-01–ENV-30 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-07 | Host 验证 effect/run/pin/episode/artifact 联合身份 | PLAN:3287；HC:98 | AUTH-03、AUTH-04、ENV-29 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-08 | 证明 step receipt ↔ Harness attempt 的真实关联 | PLAN:3288；HC:100 | G5-07、G5-08、ATT-28 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-09 | execution disposition 与 Cordis outcome 正确映射 | PLAN:3289；HC:435-452 | PROC-13、G5-12 | H2:test_settlement_projection.py | PENDING |
| H2 | H2-EXIT-10 | 无第二次 settlement，无自动重发 uncertain | PLAN:3290；HC:786 | DEBT-08、DEBT-09、IDEM-10 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-11 | stale、ACL、rollback 和崩溃窗口有故障注入证据 | PLAN:3291；HC:696-715 | CR-03–CR-05、AUTH-05、G5-13 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-12 | tool_call 与 host listener_call 分别验证 | PLAN:3292 | ATT-30、G5-15 | H2:test_cordis_harness.py | PENDING |
| H2 | H2-EXIT-13 | G5、G3、G4 回归不变 | PLAN:3293 | G5-19、MIG-06 | H2:test_g5_g3_g4_integration.py | PENDING |
| H3 | H3-EXIT-01 | 四种 request kind 均有正式正负控制 | PLAN:3301；HC:475 | ATT-01、ATT-14、ATT-15、ATT-16 | H3:test_cordis_harness.py | PENDING |
| H3 | H3-EXIT-02 | snapshot 首写、空 bytes、连续 revision、CAS conflict | PLAN:3302；HC:733 | CAS-01–CAS-05 | H3:test_cordis_harness.py | PENDING |
| H3 | H3-EXIT-03 | 多 writer 并发只允许一个相同期望 revision 成功 | PLAN:3303；HC:733 | CAS-04 | H3:test_cordis_harness.py | PENDING |
| H3 | H3-EXIT-04 | CAS、settlement、权威事件不存在部分提交 | PLAN:3304；HC:733 | CAS-09、G5-14 | H3:test_cordis_harness.py | PENDING |
| H3 | H3-EXIT-05 | observe 不创建 claim、不推进业务状态 | PLAN:3305；HC:605 | OBS-01、OBS-04、OBS-08 | H3:test_cordis_harness.py | PENDING |
| H3 | H3-EXIT-06 | service/listener inverse 使用 delete_row | PLAN:3306；HC:756-757 | INV-01 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-07 | child inverse 使用 dispose_child 并验证 tombstone | PLAN:3307；HC:758 | INV-02、INV-08 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-08 | closing 顺序为 seq DESC | PLAN:3308；HC:763 | INV-04 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-09 | 原 pin 与 ownership 不能被 latest 替换 | PLAN:3309；HC:770 | INV-06、INV-15、TD-02 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-10 | inverse 重放不重复 apply | PLAN:3310；HC:763 | INV-10、IDEM-12 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-11 | inverse/teardown failure 有可恢复 debt | PLAN:3311；HC:782-786 | INV-09、INV-18、TD-03 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-12 | unknown 迟到证据不覆盖原结局 | PLAN:3312；HC:617 | ATT-17、ATT-18、TD-11 | H3:test_cordis_harness_inverse.py | PENDING |
| H3 | H3-EXIT-13 | accepted_unknown、cleanup debt、readiness 保持原合同 | PLAN:3313；HC:786 | DEBT-03–DEBT-05、BAR-03–BAR-05 | H3:test_terminal_barrier.py | PENDING |
| H3 | H3-EXIT-14 | 六阶段 terminal barrier 不变 | PLAN:3314；HC:790 | BAR-01、BAR-02 | H3:test_terminal_barrier.py | PENDING |
| H3 | H3-EXIT-15 | 没有使用未经授权的外部 inverse 或补偿扩展 | PLAN:3315；HC:763 | INV-03、INV-14、INV-19 | H3:test_cordis_harness_inverse.py | PENDING |
| H4 | H4-EXIT-01 | S3 one-shot process profile 与批准 descriptor mapping | HC:890、HC:923 | PROC-07、PROC-10、PROC-16 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-02 | 真实 V25 owner→process round trip | HC:890、HC:925 | PROC-12 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-03 | 身份、exact wire、可信启动 | HC:923 | AUTH-08、PROC-07、PROC-14 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-04 | timeout 处理 | HC:923 | PROC-08 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-05 | cancel 处理 | HC:923 | PROC-08、PROC-11 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-06 | crash 处理 | HC:923 | PROC-08、CR-07 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-07 | unknown/reconcile | HC:923 | PROC-08、DEBT-10 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-08 | cleanup 收尾 | HC:890、HC:923 | PROC-11、TD-03 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-09 | 零自动重试 | HC:923 | DEBT-09、IDEM-10、PROC-03 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-10 | 无 DB 事务内外部 IO | HC:679-694 | PROC-05、PROC-06 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-11 | 二进制 state 表示与结果归一化 | HC:923 | PROC-16 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-12 | 不新增 V25 顶层字段、不把裸 CBOR 交给 process | HC:142 | PROC-07、PROC-15 | H4:test_cordis_harness_process.py | PENDING |
| H4 | H4-EXIT-13 | 真实 native owner evidence 与 process gate | HC:890、HC:925 | PROC-12、G5-15 | H4:test_cordis_harness_process.py | PENDING |

## 25. 历史输入区（不进入 G5H 当前 gate 状态）

> 本区只记录已发生的历史事实，不是本次 H0 执行结果，也不是 G5H PASS/FAIL。历史输入不得用于推导当前矩阵行状态；当前矩阵行全部 `PENDING`。依据：HC §15.4 / HC:1043；PLAN §3.8.2 / PLAN:2332-2352。

| 历史输入 | 来源 | 历史结论 | 与 G5H 的关系 | 使用限制 |
|---|---|---|---|---|
| G5 executor closeout（2026-12-26） | G5M:1-122 | 两轮 closeout 覆盖版本至 15、probe 16；post-closeout 记录版本 16、probe 17；G5 120/120、18/18 ABI-negative、45/45 component negatives、11/11 runtime backfill（见 H5 报告历史区） | 仅证明 G5 既有执行面 | 不得作为 G5H PASS；不得推导 Harness attempt/Cordis 结算 |
| G5 admission closeout | G5M:5 | 覆盖版本至 14、未执行 guest；admission counts 20/122/61/354/339/71/92 | 仅证明 G5 admission 历史 | 不得作为 S1 Harness 执行或 G5H 证据 |
| G5 x G3/G4 association gate | G5M:105-122 | 版本 16 增加 SELECT-only association read；两个 live run 238 cases；wrong actor/missing row → association_unverified；生产未启用 | 说明 G5 联合读取存在，但不证明 Harness 归因 | 不得作为 G5H 联合身份/结算 PASS |
| H5 MoonBit T4（已提交 HEAD） | H5（`git show HEAD:docs/reviews/v29-h5-moonbit-report.md`）；HC §13.2 / HC:913-919 | **NO-GO**；M4 同实例重复调用在 9,961,472 B（低于 16 MiB）发生非预期 `MemoryOutOfBounds`；M1/M2/M3/M5/M6/M7/M8 通过但总体 NO-GO | 证明 MoonBit 未通过 H5 准入；H0 据此保持 S1=C17+Rust | 不得用 fresh-instance 成功外推；不得以 H5b 覆盖；不得引用未提交改写 |
| H5b MoonBit 重新准入（并行记录） | H5B:1-115；HL:8；commit `5c2542d3` | 条件 GO：allocator 补丁 + `cabi_post_step`；同实例 20×1 MiB 20/20、内存恒定 4,980,736 B；两轮 digest 一致；G5 120/120 | 并行 lane 的历史记录；**不是 H0 S1 准入依据**；不关闭 D-G5H-01 | H0 不复用其结论；若用户接受，只修订 HC §13、HM LANG-*、HL 本条，不重开 H0 |
| D-G5H-01（HL） | HL:8 | 现有行保留 `resolved（条件）`（H5b 并行记录）；H0 按更保守口径仍将 MoonBit 视为 NO-GO | 证据链冲突由 D-G5H-10 登记 | 不得改写该行证据；不得据此把 MoonBit 纳入 S1 |
| 未提交 H5 改写 | 工作区文件（未提交） | 用户已知存在 GO 改写；本文件不读取、不引用、不修改 | 待用户裁决 | 不得作为已提交证据；不得写入本矩阵 |

**H5 M4 历史失败摘要：** H5 已提交结论 NO-GO；M4 同实例重复调用在 9,961,472 B 发生非预期 `MemoryOutOfBounds`，不是 limiter 正常拒绝。该失败只作为历史输入，不是当前 G5H gate FAIL，也不进入当前矩阵行。H5 未提交改写待用户裁决；需要引用时只使用“H5 已提交结论 NO-GO（`git show HEAD:docs/reviews/v29-h5-moonbit-report.md`），另有未提交改写待用户裁决”。

**G5 旧证据边界：** G5M 记录的是 G5 executor/admission 的历史 closeout；它不证明 Harness 七事件、Cordis 结算、inverse、teardown 或跨语言归因。G5 receipt 不携带 effect/run/attempt/principal 列，不能作为联合归因证明（HC §3 / HC:100；HC §13.3 / HC:927）。

## 26. 未来命令区（全部未运行）

> 以下命令全部来自 PLAN §6.3 / PLAN:3348-3400，**未运行**；不代表当前文件或 CLI 已存在，不代表通过。执行前应核验真实测试文件、CLI 参数、fixture、版本与环境。Live evidence 最低要求见本区末尾。

| Phase | 命令 | 状态 |
|---|---|---|
| H1 | `uv run --frozen python -m v29.migrations accept --profile g8s` | 未运行 |
| H1 | `uv run --frozen python -m v29.migrations accept --profile g5h` | 未运行 |
| H1 | `uv run --frozen python v29/tests/test_g5h_registry.py` | 未运行 |
| H1 | `uv run --frozen python v29/tests/test_contracts.py` | 未运行 |
| H1 | `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | 未运行 |
| H1 | `uv run --frozen python v29/tests/test_g5_registry.py` | 未运行 |
| H1 | `uv run --frozen python v29/tests/test_g5_executor_registry.py` | 未运行 |
| G8-S | `uv run --frozen python v29/tests/test_stream_contract.py` | 未运行 |
| G8-S | `uv run --frozen python v29/tests/test_stream_append.py` | 未运行 |
| G8-S | `uv run --frozen python v29/tests/test_stream_terminal.py` | 未运行 |
| G8-S | `uv run --frozen python v29/tests/test_stream_cursor.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_cordis_harness.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_wasm_executor.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_g5_executor_budget.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_g5_executor_trust_chain.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_g5_g3_g4_integration.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_agent_loop.py` | 未运行 |
| H2 | `uv run --frozen python v29/tests/test_settlement_projection.py` | 未运行 |
| H3 | `uv run --frozen python v29/tests/test_cordis_harness.py` | 未运行 |
| H3 | `uv run --frozen python v29/tests/test_cordis_harness_inverse.py` | 未运行 |
| H3 | `uv run --frozen python v29/tests/test_cordis_inverse.py` | 未运行 |
| H3 | `uv run --frozen python v29/tests/test_terminal_barrier.py` | 未运行 |
| H4 | `uv run --frozen python v29/tests/test_cordis_harness_process.py` | 未运行 |

**Live evidence 最低要求（未来，未执行）：** disposable PostgreSQL 18.4、`server_version_num=180004`；独立 scratch 与 scrubbed child environment；有限 timeout；无真实 provider；不覆盖共享 PostgreSQL 安装目录；保留精确命令、版本、exit code、运行 ID、输入摘要与输出证据；每轮 cleanup proof；两轮 clean reproduction 独立记录；失败尝试保留证据，不能覆盖后只展示成功结果。依据：PLAN §6.3 / PLAN:3370-3400。

## 27. 外部依赖与 INCOMPLETE 列表

### 27.1 HA 的 INCOMPLETE 项

| HA ID | 未闭合项 | Owner | 影响的 HM 行 | 当前状态 |
|---|---|---|---|---|
| I-01 | retention class 逐类映射（WP0-08） | WP0 | STR-28、BOUND-10 | INCOMPLETE |
| I-02 | mixed writer 锁图审计（WP0-07） | WP0 | STR-16 | INCOMPLETE |
| I-03 | validator/ACL/legacy 注入证明（WP0-06/WP1-09/H1） | WP0/H1 | GRD-08、GRD-11 | INCOMPLETE |
| I-04 | terminal trigger 与 barrier 原子性（WP0/H1） | WP0/H1 | BAR-13、STR-24 | INCOMPLETE |
| I-05 | 17/18 实际注册、probe 迁移、两轮 accept（WP1/H1） | WP1/H1 | MIG-10、MIG-13 | INCOMPLETE |
| I-06 | 17+18 联合 profile 跨阶段向量（WP2/H1） | WP2/H1 | MIG-12 | INCOMPLETE |
| I-07 | HC/HA 最终交叉校对（H0-50） | H0-50 | STR-34、BOUND-13 | INCOMPLETE |
| I-08 | §13.4 未来路径登记与 G0 路径裁决（H0/H1） | H0/H1 | BOUND-03、MIG-14 | INCOMPLETE |

### 27.2 HA 的 WP0 待验证项（P-01–P-14）

| HA ID | 待验证项 | Owner | 影响的 HM 行 | 状态 |
|---|---|---|---|---|
| P-01 | retention class 逐类映射、最短窗口、恢复引用 | WP0 | STR-28、BOUND-10 | INCOMPLETE |
| P-02 | mixed writer 锁图无死锁环 | WP0 | STR-16 | INCOMPLETE |
| P-03 | validator 归属与 legacy 注入拒绝 | WP0/H1 | GRD-06–GRD-08 | INCOMPLETE |
| P-04 | terminal trigger 与六阶段 barrier 原子性 | WP0/H1 | BAR-13、STR-24 | INCOMPLETE |
| P-05 | 17 独立安装、18 无循环依赖 | WP1/H1 | MIG-04、MIG-09 | INCOMPLETE |
| P-06 | late audit 历史绑定与权限 | H1/H3 | STR-21、STR-22 | INCOMPLETE |
| P-07 | historical run cursor 授权 | G8-S WP3 | STR-26、STR-27 | INCOMPLETE |
| P-08 | 17+18 联合 profile 跨阶段向量 | H1 | MIG-12 | INCOMPLETE |
| P-09 | G8-S WP0 接受 HA 修订 | WP0 | STR-01–STR-34、BOUND-12 | INCOMPLETE |
| P-10 | feature disabled 与既有恢复事实 | WP0/WP1 | MIG-11、PROC-09 | INCOMPLETE |
| P-11 | producer dedupe 覆盖 replay 窗口 | WP0/WP1 | STR-08–STR-11 | INCOMPLETE |
| P-12 | §13.4 联合路径登记 | H0/H1 | BOUND-03 | INCOMPLETE |
| P-13 | 17/18 实际注册、probe 迁移、两轮 accept | WP1/H1 | MIG-02、MIG-03、MIG-10 | INCOMPLETE |
| P-14 | HC/HA 最终一致性 | H0-50 | STR-34、BOUND-13 | INCOMPLETE |

### 27.3 其他外部依赖

| 依赖 | 影响 | Owner | 状态 |
|---|---|---|---|
| WP0-01–WP0-12 三张同步表被 G8-S 明确接受 | 联合合同闭合 | G8-S WP0 | 未闭合（PENDING） |
| §13.4 正式路径裁决 | H1 生产写入许可 | H0/H1 | 未闭合（INCOMPLETE） |
| migration 17 真实注册与两轮 accept | H1 前置 | WP1 | 未闭合（INCOMPLETE） |
| episode snapshot 持久化承载验证 | H3 前置 | H3 | 未验证（PENDING） |
| H4 process adapter 与真实 V25 owner | S3 准入 | H4 | 未验证（PENDING） |
| H5/H5b 用户裁决 | S1 语言集合 | 用户/H0 | open（D-G5H-10） |

## 28. 统计

| 统计项 | 数值 |
|---|---:|
| HM 文件总行数 | 818 |
| 矩阵行总数 | 337 |
| 行族数 | 19 |
| ENV 行数 | 30（ENV-01–ENV-30） |
| CR 行数 | 14（CR-01–CR-14） |
| ATT 行数 | 36 |
| STR 行数 | 34 |
| AUTH / DIG / IDEM / MIG / GRD | 12 / 16 / 14 / 14 / 14 |
| G5 / LANG / CAS / OBS / INV | 21 / 17 / 16 / 10 / 19 |
| TD / DEBT / BAR / PROC / BOUND | 11 / 13 / 15 / 16 / 15 |
| Doc Status：FROZEN | 282 |
| Doc Status：DOCUMENTED | 36 |
| Doc Status：INCOMPLETE | 19 |
| Machine Status：PENDING | 334 |
| Machine Status：PASS | 3 |
| Machine Status：FAIL | 0 |
| 历史输入区历史失败条目 | 1（仅历史区，不计入矩阵行） |
| T1 H-01–H-14 追踪行 | 14 |
| T6 S1–S9 追踪行 | 9 |
| 阶段退出矩阵行 | 56（H1 15 / H2 13 / H3 15 / H4 13），全部 PENDING |
| 未来命令 | 23，全部未运行 |
| HL 新增偏差 ID | 9（D-G5H-02–D-G5H-10） |

**Doc 状态口径：** FROZEN 表示合同逐字段/逐行为已定界；DOCUMENTED 表示已记录边界、非目标或未来阶段验证项；INCOMPLETE 表示仍有 WP0 前置、retention、锁图、late audit、§13.4 路径、17/18 注册等未闭合项；H1 机器证明仍为 PENDING；MoonBit 条件准入已由 2026-12-27 用户裁决关闭（H5b/H5c）。**Machine 状态口径：** 本文件所有矩阵行均为 PENDING；`PASS` 与 `FAIL` 在矩阵行中均为 0，历史失败条目只出现在历史输入区。

## 29. 变更记录、STOP 条件与结束声明

| 项 | 内容 |
|---|---|
| 本文件状态 | `H0 matrix / NOT A GATE PASS`；不是 H0 `DOCUMENTATION FROZEN` 的证明 |
| 基线 | H0 计划基线 `da64d629`；HC/HA 写作时观察 HEAD `5c2542d3`；本文件不把后续提交当作 H0 证据 |
| 引用纪律 | HC/HA/PLAN 为未跟踪 H0 输入，只作合同/计划依据；Evidence 列全部“未运行”；历史输入只用已跟踪报告与提交 |
| H5 纪律 | H5 已提交结论 NO-GO；未提交改写待用户裁决；本文件未读取/引用/修改该改写 |
| 语言准入 | S1 = C17 + Rust；MoonBit NO-GO；H5b 条件 GO 为待裁决输入，不作为 H0 S1 准入依据 |
| STOP 条件 | 若四文档之外必须修改文件、HC/HA 出现互斥定义、同字段双权威、同一错误映射冲突、关键负例无 owner、retention/validator/锁图/17-18 注册无法闭合、需要修改 G0 freeze 或 §13.4、或与 H5b 并行记录发生不可安全合并冲突，则停止完整冻结声明 |
| 结束状态 | HM 文档完成；无 machine PASS；无 activation；无 owner signoff；H0 整体状态仍待 HC/HA/HM/HL 一致性、WP0 前置项与后续机器验证 |

**结束声明：** 本矩阵是 H0 文档追踪工件，不是 gate PASS、不是 H0 `DOCUMENTATION FROZEN`、不是 G0 freeze、不是 production activation、不是 owner signoff。所有矩阵行 Machine Status 为 `PENDING`；历史 G5 证据与 H5 历史结论不进入 G5H 当前 gate 状态。

**END OF HM**


---

## H2a 实施证据（2026-12-27，非 H0 gate）

本节记录 H2a 已取得的机器证据，不改变上表 H0 行的 Machine Status 口径；这些行仍为 `PENDING`，其“H2a 已完成”的判断见 `docs/reviews/v29-g5h-h2a-closeout.md`。

| 证据 | 结果 |
|---|---|
| `test_harness_protocol.py` | 759 cases |
| `test_harness_gateway.py` | 1028 cases |
| `test_harness_composition.py` | 620 cases |
| `test_harness_idempotency.py` | 406 cases |
| `test_harness_negative.py` | 118 cases |
| C17 harness guest | 1,112 B；live G5 输出 37 B `b3b1f52e…` |
| Rust harness guest | 4,230 B；同一 37 B 输出 |
| MoonBit harness guest | 11,303 B；同一 37 B 输出 |
| live 负例 | invalid_response、guest_trap 各 35/35 checks |
| 三语 parity | `parity.json` GO 37/37 |

**边界：** `D-G5H-14`（claim-first replay）与 `D-G5H-16`（context adapter）、`D-G5H-17`（引擎 52.x）见 HL。

---

## H3 实施证据（2026-12-27，非 H0 gate）

| 证据 | 结果 |
|---|---|
| `test_episode_snapshot.py` | 1162 cases（真实 19 CAS） |
| `test_episode_registry.py` | 104 cases |
| `test_harness_inverse.py` | 827 cases |
| `test_harness_teardown.py` | 1624 cases |
| `test_harness_lifecycle.py` | 136 live cases（真实 CAS/行 + fake 端口） |
| `g5h` accept | 两轮到 19 / probe 20 |

**边界：** cleanup debt writer 与持久事件绑定仍缺（`D-G5H-18`/`D-G5H-19`）。

---

## H4 实施证据（2026-12-27，非 H0 gate）

| 证据 | 结果 |
|---|---|
| `harness_process.py` 单测 | 51 cases |
| subprocess 端到端 | 17 cases（ok/error/timeout/crash/badframe/big/stderr） |
| process session | 25 cases（幂等、unknown 不重试、reconcile、cancel） |
| `g5h` accept | 两轮到 20 / probe 21 |
| live V25 owner | 2 cases：harness frame 经 NativeOwnerExecute，payload 往返 |

**边界：** 本地 subprocess transport 仍在，但 V25 路径已有 live 证据（`D-G5H-20` resolved）。

---

## H2b 实施证据（2026-12-27，非 H0 gate）

| 证据 | 结果 |
|---|---|
| `test_harness_listener.py` | 22 cases（claim/settle envelope） |
| `test_harness_listener_coordinator.py` | 26 cases（五模式） |
| live claim/settle | 本段成文时**未做**（D-G5H-22）；后由 WP1 `test_harness_listener_live.py` 的 28 live cases（五模式 + error/unknown）关闭，见下文 WP1/WP2 段 |

**边界：** writer 为 `advance_v2`，不新增 migration；live 五模式由 WP1 补足，见下文。

---

## WP1/WP2 实施证据（2026-12-27，非 H0 gate）

| 证据 | 结果 |
|---|---|
| `test_harness_listener_live.py` | 28 live cases：五模式 + error/unknown |
| `test_harness_binding.py` | 17 live cases（含 runtime 消费） |
| `test_harness_binding_unit.py` | 16 cases |
| migration 21 | `harness_event_bindings` + bind/read，probe 22 |
| `g5h` accept | 两轮到 21 / probe 22 |

**关闭：** `D-G5H-22`、`D-G5H-19`。

---

## R1 实施证据（首轮 2026-12-27，历史快照：17 PASS + R1-18 BLOCKED）

> 本段保留首轮（FIX 前）记录：`dispatch_live` exit 2、17 PASS + R1-18 BLOCKED。**最终验收见文末“R1 最终验收（R1-FIX-04，18/18 PASS）”**；本段状态不再代表终态。

> 本段只记录 `v29-g5h-r1` 里程碑（durable S1 tool dispatch idempotency）的机器状态。**它不改变 §24 的 H1–H4 退出表**：该表所有行仍为 `PENDING`，R1 不关闭任何 H 阶段，也不构成 production activation。依据：R1 PLAN §1.4/§6/§8.2；review `docs/reviews/v29-g5h-r1-review.md`；closeout `docs/reviews/v29-g5h-r1-closeout.md`。

**命令（真实 scratch PostgreSQL 18.4 + 真实 `pgagent_wasm.execute_step`）：**

```
uv run --frozen python v29/tests/test_harness_dispatch_live.py     # exit 2: pass=17 fail=0 blocked=1
```

证据：`v29/.scratch/r1-03/run-20261227T094557Z-7780/evidence.json`（ignored；`case_count=18`，`exit_code=2`）。

| ID | 场景 | Lane | exec（T2/invoker） | Machine Status | 证据（同一次 run 的 metrics） |
|---|---|---|---|---|---|
| R1-01 | 首次 prepared | Live PG+G5 | 1 / 1 | **PASS** | seq `[1,2,3]`；receipt 4→5；stream 3；`step_execution_id` 命中 receipt |
| R1-02 | 顺序重复 | Live PG+G5 | 1 / 1（第二次 0） | **PASS** | 第二次 `replay`+`withheld`；receipt 不变 |
| R1-03 | 2/8 进程并发 | Live PG+G5 | 合计 1 / 1 | **PASS** | fresh=1；barrier 0.014/0.254 ms；单 step id；receipt +1 |
| R1-04 | 伪造 attempt id / 改 request_digest | Live PG | 0 / 0 | **PASS** | `refused(attempt_conflict)`；`conflict(event_conflict)`；伪造 id events=0 |
| R1-05 | re-claim 后旧 token | Live PG | 0 / 0 | **PASS** | `stale(stale_claim)`；无新事件、无 receipt |
| R1-06 | 缺 target / 非 dispatch / 非 s1 | Unit | 0 / 0 | **PASS** | `missing_target_field` / `operation_not_allowed` / `profile_not_admitted` |
| R1-07 | fold 损坏 / 跨 identity | Unit+Live PG | 0 / 0 | **PASS** | 4 类 fold → `integrity_error`；live 跨身份 `refused:state_conflict` + rollback |
| R1-08 | prepared-only / dispatched-only | Live PG | 0 / 0 | **PASS** | `pending`（fold prepared）/ `unknown`（fold dispatched） |
| R1-09 | terminal succeeded 重复 | Live G5 | 1 / 1 | **PASS** | `effects.outcome` 原样；`output_digest` 重算一致；`receipt_digest=outcome_digest` |
| R1-10 | terminal failed / not_sent 重复 | Live G5 | 1/1、0/0 | **PASS** | `responded_error(invalid_response)` / `known_not_sent` |
| R1-11 | reader 无 effects SELECT | Live PG | 0 / 0 | **PASS** | `replay_unavailable`；无合成 |
| R1-12 | 同 kind 同 payload 重复 append | Live PG | — | **PASS** | `replay`；events 1→1；stream 1→1 |
| R1-13 | 同 slot 不同 payload | Live PG | — | **PASS** | `conflict(event_conflict)`；events 1→1 |
| R1-14 | T2 成功全链 | Live G5 | 1 / 1 | **PASS** | `commits=1`；+1 receipt；seq `[1,2,3]`；stream 3、next_seq=4 |
| R1-15 | T2 各阶段故障注入 | Live G5 | 1 / 1 | **PASS** | 5 阶段：`commits=0`、无 receipt/terminal/stream 残留、prepared 保留 |
| R1-16 | ACK loss 重试 | Live G5 | 1/1、0/0 | **PASS** | commit 后抛错 → 重试 `replay`，值来自 `effects.outcome`，receipt 不变 |
| R1-17 | commit 前 crash | Live G5 | 1（reclaim）/ 0（重试） | **PASS** | 子进程 exit 17；receipts 不变、events=1；重试 `pending`；re-claim 新 attempt 执行 1 次 |
| R1-18 | C17 全故障 + Rust/MoonBit | Live G5 | 每 lane 1 / 1 | **BLOCKED** | 5 lane READY 且各执行 1 次 + 重复 replay；**缺 C17 denied/timeout/unknown fixture 与 committed lane 资产**（`v29/tests/fixtures/**` 无 component；lane 来自 ignored `.scratch`） |

**R1 核心 gate（本轮实跑，全部 exit 0，除 dispatch_live 预期 exit 2）：**

| 命令 | 退出码 | 计数 |
|---|---|---|
| `python -m v29.migrations accept --profile g5h` | 0 | `applied=1,2,3,4,5,7..21`；`probe=22`；`cleanup=pass` |
| `python v29/tests/test_harness_protocol.py` | 0 | 759 |
| `python v29/tests/test_harness_gateway.py` | 0 | 1089（基线 1028） |
| `python v29/tests/test_harness_composition.py` | 0 | 620 |
| `python v29/tests/test_harness_idempotency.py` | 0 | 433（基线 406） |
| `python v29/tests/test_harness_negative.py` | 0 | 185（`not_implemented=0`） |
| `python v29/tests/test_harness_attempts.py` | 0 | 306 |
| `python v29/tests/test_harness_attempts_live.py` | 0 | 127 live，`receipts=0` |
| `python v29/tests/test_harness_dispatch.py` | 0 | 209 |
| `python v29/tests/test_harness_dispatch_repro.py --expect=fixed` | 0 | 43（A1–A9 PASS） |
| `python v29/tests/test_harness_dispatch_live.py` | **2** | 17 PASS / 1 BLOCKED（R1-18） |

**Stage 回归（计划 §5.5）：** binding 17 / registry 250 / crash 115 / attempt 3242 / debt 139 / listener 22、28、26 / process 51、17、25、11 / binding_unit 16 / inverse 827 / teardown 1624 全部 exit 0；`test_harness_lifecycle.py`（预存过期迁移断言 19→21）与 `test_harness_process_v25_live.py`（离线 cargo）为红，二者均非 R1 改动所致，已登记为后续 todo（R1-FIX-01/03）。

**边界：**

- H1–H4 退出表仍 `PENDING`；R1 不关闭任何 H 阶段。
- `D-G5H-06` 仍 open、`D-G5H-14` 仍 documented（见 HL）。
- R1-18 为 BLOCKED，不是 PASS；因此 R1 的“18 行全 PASS”完成判据未达成。
- 本里程碑**未提交**：提交因 stage 回归红灯与 R1-18 BLOCKED 而 withdrawn（见 R1 review §7 / closeout §7）。

---

## R1 最终验收（R1-FIX-04，2026-12-27，18/18 PASS）

**状态：R1-18 PASS；R1-01..R1-18 全 PASS。** 上段首轮 BLOCKED 记录保留为历史。

- **命令：** `uv run --frozen python v29/tests/test_harness_dispatch_live.py` → **exit 0**，`pass=18 fail=0 blocked=0`，`case_count=18`。
- **证据：** `v29/.scratch/r1-fix-02/run-20261227T111638Z-18674/evidence.json`（ignored；`summary={"PASS":18,"FAIL":0,"BLOCKED":0}`）；gate 日志 `v29/.scratch/r1-fix-04/run-20261227T111611Z/logs/`。
- **R1-18 口径：** 8 条 lane（`c17-normal`、`c17-invalid_response`、`c17-trap`、`c17-denied`、`c17-timeout`、`c17-unknown`、`rust-normal`、`moonbit-normal`）全部由 **committed** `v29/tests/fixtures/harness_dispatch/build.py` + `manifest.json` 构建（`digest_match=True`），无任何 lane component 来自 `.scratch`；每 lane 真实执行 1 次、重复请求零二次执行。normal 三语言真实 `succeeded` 且 `output_digest` 相同；denied/timeout(57014)/unknown 为真实 authority 分支；未放宽 Host decoder、未把失败改名成功。
- **fixtures gate：** `test_harness_dispatch_fixtures.py` exit 0，`PASS: 246 cases`（manifest/digest/business output/build refusals/树卫生/无 scratch lane 引用）。
- **R1 全部门禁：** 核心 16 条 + stage 13 条全部 exit 0；`lifecycle` 138 live、`process_v25_live` exit 0、`negative` `not_implemented=0`。明细见 `docs/reviews/v29-g5h-r1-review.md` §8.4 与 `docs/reviews/v29-g5h-r1-closeout.md` §9。
- **边界（不变）：** H1–H4 退出表仍 `PENDING`；`D-G5H-06` 仍 open、`D-G5H-14` 仍 documented；R1 不是 production activation。剩余风险（host library provisioning、`run_stream_state` 无生产 writer、A5-P grant、全局锁吞吐、worker 未接线）见 closeout §9.5。

---

## A4 对账段（2026-12-28，非 H0 gate，不改任何行状态）

> 本段由 A4（`docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 A4）追加。**它不改变 §24 的 56 行 `Machine Status`（全部仍为 `PENDING`）**，也不改变 §4–§23 的 3 条历史 `PASS`（MIG-02/03/10）。完整对账见 `docs/reviews/v29-a4-g5h-hm-exit-recon-delivery-2026-12-28.md`。

### A4-1 当前坐标（静态实跑，exit 0；非 live gate）

| 项 | 值 |
|---|---|
| `G5H_REQUIRED_VERSIONS` | `1,2,3,4,5,7,…,25`（hole **6**） |
| `max(MIGRATION_CATALOG)` | `25` |
| `g5h` probe | **26**（`VALUES (26, '0026_unknown')`，打印 `probe=26`） |
| `_accept_g5h_registry.__doc__` | 仍写 “check probe 21”（**与实现不符**；`v29/migrations.py` 为共享写集，未改，patch proposal 见交付记录 §9.3 P-1） |

### A4-2 §24 目标命令的字面存在性（`test -f`，exit 0）

以下 7 个 `Target command` 文件在 `5fd13885` 树上**不存在**。其中 4 个承载 §24 的行，导致 **45 行**（H1 10 / H2 9 / H3 13 / H4 13）无法按字面执行；另 3 个（stream 系）只出现在 §26 未来命令区：

`test_g5h_registry.py`、`test_cordis_harness.py`、`test_cordis_harness_inverse.py`、`test_cordis_harness_process.py`、`test_stream_contract.py`、`test_stream_terminal.py`、`test_stream_cursor.py`。

映射建议（逐行细节见交付记录 §2.2）：

| 目标文件 | 实际承担入口 |
|---|---|
| `test_g5h_registry.py` | `test_harness_registry.py` |
| `test_cordis_harness.py` | `test_harness_protocol/gateway/composition/idempotency/negative.py` + `test_harness_dispatch_live.py` |
| `test_cordis_harness_inverse.py` | `test_harness_inverse.py` |
| `test_cordis_harness_process.py` | `test_harness_process.py` / `_live` / `_session` / `_v25` / `_v25_live` |
| `test_stream_contract.py` | `test_stream_registry.py` |
| `test_stream_terminal.py` / `test_stream_cursor.py` | 无独立入口（由 `test_stream_registry.py`、`test_stream_append.py`、`test_harness_lifecycle.py` 覆盖） |

### A4-3 版本演进标注（防止单串被读成当前坐标）

`1–5,7–18` (H1, probe 19) → `1–5,7–19` (H3, probe 20) → `1–5,7–20` (H4, probe 21) → `1–5,7–21` (WP1/WP2, probe 22) → `1–5,7–24` (R2 `2c565132`，probe INSERT 25／打印 24) → **`1–5,7–25`（当前，probe 26）**。

因此 §24 `H1-EXIT-01` 的 `1–5,7–21` 与 `H1-EXIT-04` 的 “unknown 19” 均为**时点文本**；`MIG-03` 的 `1–5,7–18` 同理。回写时须带时点，不得替换为当前坐标而不标注。

### A4-4 WP1/WP2 后继指针（H2b / H3）

| 行 | 后继证据 | 计数 |
|---|---|---|
| `H2-EXIT-12`（`ATT-30`、`G5-15`） | WP1 `test_harness_listener_live.py`（`advance_v2` 正式 claim→settle，`v29_runtime` 登录） | 28 live（五模式 + error/unknown） |
| `H3-EXIT-11`（`INV-09`、`TD-03`） | WP2 migration 21 `harness_event_bindings` + `HarnessBindingReader.inverse_event_binding` | 17 live + 16 unit |
| `H3-EXIT-12`（`ATT-17/18`、`TD-11`） | 同上 + 18 的 `audit_only` 字段 | 仍受 `D-G5H-03`/`STR-21` 阻塞 |

### A4-5 本矩阵自身的登记缺陷

1. **ID 冲突：** §14 中 `LANG-13` 与 `LANG-14` **各出现两次**（`LANG-13` 一次 `FROZEN` 一次 `DOCUMENTED`；`LANG-14` 一次 `FROZEN` 一次 `INCOMPLETE`）。需重编号并同步 §28 的 `LANG 17` 计数。
2. **§29 语言准入行过期：** 仍写 “S1 = C17 + Rust；MoonBit NO-GO”，与 §14 `LANG-01`（`C17 + Rust + MoonBit` 条件准入）及 §28 注记（MoonBit 由 2026-12-27 用户裁决关闭）冲突。
3. **§28 计数过期：** “HM 文件总行数 818” 与当前文件长度不符；“矩阵行总数 337” 的口径需与 §24 的 56 行分开重述。
4. **§24 目标命令：** 见 A4-2。

以上四项与 `D-G5H-06`、`D-G5H-14` 的 open/documented 状态无关，属文档登记层，**不改变任何行状态**。

**A4 段结束。**
