# V29 G5H H0 主合同：Cordis Harness v1

| 项 | 值 |
|---|---|
| 文件 | `docs/designs/v29-cordis-harness-contract-2026-12-26.md` |
| 角色 | G5H H0 主合同（HC） |
| 日期 | 2026-12-27（文件名沿用 H0 计划指定的 2026-12-26） |
| 计划基线 | `da64d629c78c8dda5c31a82f06eca342e10b44c4`；见 `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:5` |
| 编写时只读观察 | 工作区 `HEAD` 为 `5c2542d3eec2314b4a1a1c8e4ea28727309e6ffe`（H0 计划基线之后的独立提交）；本文件不把该后续提交当作 H0 证据、S1 准入依据或合同状态依据 |
| 文档状态 | `DOCUMENTED`（章节级 FROZEN/DOCUMENTED/INCOMPLETE 见文末“本文件状态”） |
| 2026-12-27 裁决 | MoonBit 作为 S1 第三语言条件接入（H5b GO + H5c 落地）；见 §13.2 |
| 上位计划 | `docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md` |
| 联合接口 | `docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`（HA；本文件只引用，不重复其完整 producer/cursor/terminal 规范） |
| 写域 | 本文件只新增 HC；不修改 HA、HM、HL、G0 工件、`v29/**`、README、migration、manifest 或语言目录 |
| 语言准入 | S1 = C17 + Rust + MoonBit（MoonBit 条件准入，H5b/H5c）；S3 仅在 H4 获准后启用；S2/S4 未启用 |
| 证据标记 | `[直接观察]` / `[推断]` / `[设计裁决]` / `[待验证]` |

> 本文是 H0 的合同文档，不是 H0 完成证据，不是 H0 `DOCUMENTATION FROZEN` 的证明，不是 gate PASS，不是 G0 freeze，不是 production activation，不是 owner signoff。本文没有运行数据库、gate、测试、provider 或网络；没有创建 activation/signoff；没有 commit、push 或 stage。文中的机器状态一律为 `PENDING`；不得将合同文本当作已执行证据。

## 1. Status、基线、适用范围、非目标

[直接观察] H0 计划声明基线为 `main / da64d629c78c8dda5c31a82f06eca342e10b44c4`，并声明 H0 只交付四份文档，不实现生产行为。当前已提交基线为：catalog 最大版本 16；unknown probe 17；version 6 为 deferred；`g5` profile 精确包含 `1–5, 7–16`；G5 association 读取版本 16 已存在。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1-17`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:21-34`、`v29/migrations.py:167-185`、`v29/migrations.py:213-233`、`v29/migrations.py:6801-6812`、`v29/tests/test_g5_registry.py:72-101`。

[直接观察] G8-S deep plan 与 Hatchet research 是 H0 计划列出的只读输入，本文件不把其未跟踪状态当作已冻结权威；其协调规则由 HA 表达。H5 处置见 §13.2。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:351-409`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`。

[设计裁决] 适用范围：冻结 `v29-harness-envelope-v1` 协议、七事件 attempt 状态机、append/replay/conflict/stale 语义、episode snapshot 逻辑合同、closed-op inverse/teardown、migration 18 范围与 profile 闭包、S1–S4 语言准入、G8-S 接口引用、正负例索引及后续写域登记。消费者为 H1、H2、H3、H4、G8-S WP0、HM 与 HL。S1 的实际执行路径是 PostgreSQL 后端内的 G5 pure-step；S3 是 V25 one-shot process；两者共享业务 kind、关联、replay、结果和取消语义，但不共享事务模型、wire 格式或资源保证。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2499-2527`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1023-1046`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2225-2245`。

[设计裁决] 非目标：不实现 Harness runtime、codec、gateway、attempt coordinator、SQL、migration、manifest、测试、WIT 或 guest fixture；不新增第二套执行/事件/结算/debt/allocator/offset 权威；不修改 G5 world、native SQL、trust chain、receipt、budget、G6 语言矩阵或 G7 host import；不创建 stream 表、episode snapshot 表、attempt 权威表或关联表；不直接写 `run_stream_entries`；不修改 G0 freeze 工件或主设计 §13.4；不把 §16 的路径登记解释为已获准；不把 MoonBit 的无条件准入写成已完成；不启用 S2/S4，不宣称 S3 已完成，不宣称 production、activation、signoff 或任何 machine PASS；不在 H0 中运行数据库、gate、测试、provider 或网络；不 commit/push/stage。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:36-55`。

[设计裁决] 权威优先级：已冻结且已发布的 G0/G1–G5 合同、SQL、manifest、receipt 与历史 gate 证据保持原权威，HC 不追溯修改；HC 冻结 Harness v1 新增语义，HA 冻结 G5H/G8-S 联合接口，两者冲突由 H0-50 收敛；HM/HL 只做追踪与偏差台账，不是规范来源；主设计 §13.4 与 G0 freeze 仍是写域权威；任何需要修改既有冻结合同、SQL、manifest 或写域的规则必须停止并进入逐路径裁决。依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2637-2711`。

| 标记 | 含义 | 能否作为 machine PASS |
|---|---|---|
| `[直接观察]` | 已提交源码、设计、报告或本次只读观察直接陈述的事实 | 仅能证明相应既有事实；不能证明 H0 新合同已实现 |
| `[推断]` | 由直接观察推导出的约束、缺口或失败链 | 否 |
| `[设计裁决]` | H0 为消除歧义而冻结的新合同规则 | 否 |
| `[待验证]` | 需要后续实现、测试、权限审计或跨阶段确认的结论 | 否 |

[设计裁决] 重要事实必须附 `path:start-end`；研究报告属于静态研究或既有机器结果，不得写成新执行结果；历史 H5 M4 FAIL 与 G5 旧证据只能放在历史输入区，不得污染 G5H 当前 gate 状态。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:62-73`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2332-2352`。

## 2. 术语、证据等级与规范词

| 术语 | 含义 | 不得混同 |
|---|---|---|
| Cordis | 组合面权威：fiber/episode/contribution/pin/effect/event/debt/successor | 不是执行内核，也不是 V25 ledger |
| Fiber | 插件实例的终身逻辑身份 | 不是 episode，不是 attempt |
| Episode | 一次 activation 的持久生命周期 | 不是 guest 实例，不是 snapshot revision |
| Contribution | fiber+episode+seq 上的注册、descriptor、inverse、contract/digest | 不是任意资源句柄 |
| Pin | 冻结 provider fiber/episode/epoch/contract/descriptor 的引用 | 不是 latest provider 解析结果 |
| Effect | Cordis 可 claim/settle 的执行义务 | 不是 V25 external_execution_id，不是 G5 step_execution_id |
| Event | `v29_cordis.events` 中的 append-only 组合事实 | 不是 stream entry，不是 outbox |
| Debt | `v29_cordis.debts` 中的未决责任 | 不是 effect outcome，不是 resolution |
| Harness attempt | 一次由 Host 授权的业务操作尝试 | 不是 run、不是 episode、不是全部 cleanup 工作 |
| Harness request kind | `dispatch / inverse / teardown / observe` 四种 | 不是七种 attempt event，不是六种 stream kind |
| Harness event kind | `harness.prepared / dispatched / settled / unknown / inverse_started / inverse_done / torn_down` 七种 | 不是 request kind，不是 stream kind |
| Stream kind | `harness.prepared / dispatched / settled / unknown / inverse / teardown` 六种 | 规范归属 HA；不是 event kind |
| `entity_seq` | 同一 attempt 已接受事件的连续序号，从 1 开始 | 不是阶段目录编号 P1–P7 |
| 语义槽位 | prepare/start/terminal/late_audit 四类 | 不是数据库唯一约束的替代 |
| exact replay | 相同身份、事件类型与 canonical payload 的既有事实返回 | 不是重新执行，不是恢复旧 claim |
| conflict | 相同身份/槽位存在不同事实 | 不是 stale |
| stale | 原 claim、generation、revision 或期望前序失效 | 不是 conflict |
| disposition | `ok / error / unknown / refused` 或 append 的六种结果 | 不是 V25 四标签 |
| 四标签 | `responded_ok / responded_error / known_not_sent / send_uncertain` | 不是 Cordis 五类 effect 终态 |
| S1 | 小 wasm in-backend，经 G5 执行 | 不是 S2 大 wasm，不是 S3 process |
| S3 | V25 one-shot process | 不是 S1，不是 S4 |
| closed-op | 首版仅允许的 inverse 操作闭集 `delete_row / dispose_child` | 不是任意 descriptor |
| `audit_only` | 对已 unknown 的 attempt 追加的迟到终局注释 | 不是普通终局，不是第二次结算 |
| `snapshot_binding_digest` | 稳定 episode/body 身份摘要 | 不是随 attempt/fence 变化的 `binding_digest` |

[设计裁决] 规范词：MUST/MUST NOT 为强制要求/禁止；SHOULD/SHOULD NOT 为强烈建议，偏离须在 HM/HL 记录；MAY 为允许，不得据此扩张授权；闭集只允许列出值，未知值一律拒绝，新增值必须版本化或修订合同；精确键集要求表内列出的键全部出现（除非标为条件/可选），且不得出现额外键；条件必填表示条件成立时必填、不成立时禁止；禁止表示该层/该字段不得出现或该操作不得执行；`PENDING` 表示尚无合格执行证据，不是 PASS。

[设计裁决] 标识符与摘要规则：UUID 使用小写标准形态的 `UuidText`；SHA-256 摘要使用 64 位小写十六进制的 `DigestHex`；Harness 参与 JSON 事件投影的整数使用 `Uint53`，不得截断或取模；CBOR 数值不接受 bool、字符串数字或隐式类型转换。本文件中的闭集同时约束 request kind、event kind、stream kind、disposition、错误码、字段键集、op、profile、lane、outcome、result、debt kind 与恢复原因；未列出的值不得通过，也不得通过“未来兼容”静默接受。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:547-595`。

## 3. Authority matrix 与 Host 信任边界

| 事实 | 唯一权威 | Harness 的合法职责 | 禁止事项 |
|---|---|---|---|
| principal、request replay | Cordis command/session writer | 提交规范化请求、读取 receipt | 接受 guest 自报 principal |
| effect、attempt、fence、owner | Cordis claim/settlement writer | 绑定并呈现原 token | 自增 attempt、复制 permit |
| provider pin、episode、epoch | Cordis lifecycle/pin writer | 按冻结对象调用 | 解析 latest 替换旧 pin |
| artifact approval、step 执行 | G5 | 构造 native envelope、核验执行结果 | 绕过 trust chain |
| `step_execution_id` | G5 executor | 录入验证后的关联事实 | 自行生成可信 step ID |
| 外部 execution、boundary、outcome | V25 | 调用现有端口并消费证据 | 自行模拟 settle |
| obligation 状态 | ExternalObligationService | 调用版本化 service | 直接改 obligation 表 |
| Harness attempt 组合事实 | Cordis events | 经窄 writer 追加、折叠恢复 | 新建平行 authority |
| episode snapshot | Cordis | 提交候选 bytes 和期望 revision | guest 自行提交 revision |
| debt、resolution、readiness | Cordis | 提交事实、读取结果 | 自行 resolve 或置 ready |
| `global_seq` | Cordis event allocator | 请求受控 append | 本地计数、预分配 |
| entry、producer、水位、cursor、seal | G8-S | 消费联合接口 | 自建 offset 或直接写 stream 表 |

[直接观察] 上表各权威的现有边界分别由 Cordis 内核、G4 gateway/worker、V25 seam、G5 executor、G8-S 草稿与主设计定义。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:467-492`、`docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:65-77`、`v29/cordis/schema_v1.sql:563-591`、`v29/runtime/gateway.py:14-89`。

| 数据类别 | 示例 | 处理方式 |
|---|---|---|
| 权威凭据 | principal、owner、claim token、permit、approval | 只在 Host/授权端口持有；guest 不可见、不可提交 |
| guest 可见摘要 | effect_id、run_id、attempt、fence、generation | Host 构造，只用于关联和确定性业务输入 |
| guest 候选输出 | output、state bytes、inverse_hint | 先验证，再由 Host 请求 authority 写入 |

[设计裁决] 所有 assoc 字段对 guest 都只是摘要，不是授权；Host 不能通过读取 guest 回传的关联值完成授权，不得从 guest bytes 中重新获取 claim 凭据。每次执行前必须联合验证：authenticated principal 与授权范围；effect 当前状态与原 attempt/fence/owner；effect 与 run 的真实关联；consumer 与 provider 的冻结 pin；provider fiber、episode、epoch；contribution、contract 与 descriptor digest；artifact、build、attestation、approval；operation 与 budget；lifecycle 状态、cancel 和 generation；对 S3，external execution 与 obligation 的联合身份绑定。不得用三个独立 EXISTS 查询替代联合验证。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:632-657`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:817-849`。

[直接观察] 当前 G5 `check_associations()` 对 effect、run、external execution 分别检查；`Prepared` 不携带这些 association；`step_receipts` 没有 effect/run/attempt/principal 列。因此“三个独立合法 ID”不证明同一业务执行链。依据：`v29/wasm/pgagent_wasm/src/trust_chain.rs:38-87`、`v29/wasm/pgagent_wasm/src/trust_chain.rs:282-323`、`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:157-205`、`docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md:118-129`。

| 组件 | 未来路径 | 类型与职责 |
|---|---|---|
| HarnessProtocol | `v29/runtime/harness_protocol.py` | 无状态 codec、closed schema、错误分类、digest |
| HarnessGateway | `v29/runtime/harness_gateway.py` | 既有 `ProviderGateway` 的同步 Host adapter |
| HarnessAttempts | `v29/runtime/harness_attempts.py` | 受控 append、事件折叠、replay 判定、恢复协调 |
| Harness SQL contract | `v29/cordis/schema_v4_harness.sql` | migration 18 的 validator replacement 与窄 writer |
| Harness process adapter | `v29/runtime/harness_process.py` | H4 的 V25 process profile 接缝 |

[设计裁决] 上述组件 H0 不创建。不得假设实现一个 `HarnessGateway.send()` 就自然获得所有 claim、pin、episode 与结算上下文：当前 `GatewayDispatch` 不显式携带 `DriverStep.token`；`settlement_envelope()` 只处理 model/tool；现有 G4→V25 通用生产 composition root 未证明。H2/H3 必须把“可信 claim context 的传递”和“writer 接线”作为硬验证项；不得以现有 Protocol 形状作为已接通证据。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:493-507`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:155-178`、`v29/runtime/worker.py:18-49`、`v29/runtime/worker.py:72-105`、`docs/reviews/v29-cordis-harness-research/t2-dispatch-seam.md:126-159`。

## 4. 四层协议与 S1 数据流

| 层 | 协议 | 编码 | 目的 |
|---|---|---|---|
| L1 | Cordis command / DriverPort | 既有 canonical JSON 及内部类型 | 身份、claim、effect settlement |
| L2 | `v29-harness-envelope-v1` | deterministic CBOR | Host 与 Harness body 的业务调用 |
| L3-W | `v29-wasm-exec-envelope-v1` | G5 deterministic CBOR | Host 调用 G5 executor |
| L3-P | `v25-process-invoke-v1` | V25 JSON frame + LF | 外部 process 执行 |

[设计裁决] 四层协议不得合并。L2 是业务调用；L3-W 是 G5 执行入口；L3-P 是 V25 外部执行入口；L1 的 claim/effect 语义不得被 L2 的 assoc 摘要替代。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:513-537`。

S1 数据流：

```text
Cordis claim + frozen invocation context
  → Host 构造 Harness request CBOR
  → 作为 G5 native envelope.input 的 bytes
  → pgagent_wasm.execute_step
  → G5 public result JSON bytea
  → 提取并解码 guest output bytes
  → Harness response CBOR
  → Host 业务/身份/预算验证
  → ExecutionResult
  → Cordis authority settlement + Harness event
```

[直接观察] G5 的 native envelope 具有独立闭集，公开结果不是原始 guest bytes：G5 public result 是 JSON bytea，包含 `backend_pid`、`step_execution_id`、`entered` 与 base64 output（或 trap/denied 结果）。G5 native envelope 的必需键为 `admission_id / budget / build_id / input / logical_artifact_id / v`，仅允许额外三个 association 字段 `effect_id / external_execution_id / run_id`，budget 键固定为六项；Harness request 只能作为其 `input` 的 bytes，guest 只收到 `Prepared.input`，看不到 envelope 或 Host 生成的身份。依据：`v29/wasm/pgagent_wasm/src/trust_chain.rs:38-54`、`v29/wasm/pgagent_wasm/src/trust_chain.rs:235-294`、`v29/wasm/pgagent_wasm/src/executor.rs:185-200`、`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:253-301`、`docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:31-46`。

[设计裁决] 不得把 G5 native envelope 当作 Harness wire；不得把 Harness envelope 直接交给 G5 native decoder；不得把 G5 public result 当作 Harness response；不得从 G5 receipt 推导 Cordis settlement。两层 codec 必须分别验证，负例见 ENV-27/ENV-28。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1048-1085`。

[设计裁决] S3 仍遵循同一业务 kind、关联、replay、结果和取消合同，但不复用 G5 native envelope，也不修改 V25 v1 wire schema。首版由 Host 维护逻辑 Harness 调用对象；S3 通过 descriptor 明确批准的 `args.input` 业务映射传递操作和业务输入；不把 Harness CBOR 裸字节帧直接交给 process；不新增 V25 顶层字段；不以 `reservation` 替代业务 request key；不把任意 stdout 当作可投影的 Harness response。V25 process framing 上限为 request ≤1 MiB（含 LF）、response ≤64 KiB（含 LF）、stderr ≤16 KiB 或 descriptor 更小值；response 是 strict JSON，不保证是 canonical JSON。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1023-1046`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:590-608`。

[设计裁决] 层间不变量：L2 的 request/response 永不作为 L3-W 的顶层文档；L3-W 的文档永不进入 L2 decoder；L2 的 assoc 只是摘要；L1 的 claim token 只在 Host/authority 上下文持有；S1 的 Harness response 必须从 G5 public result 中提取 guest output 后重新解码；S3 的 Harness response 必须由 V25 process adapter 按批准 mapping 归一化；版本变化必须显式：L2 新增字段/改变闭集需要新 envelope 版本，L3-W 与 L3-P 的既有版本不因 Harness v1 改变。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:547-572`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1023-1046`。

## 5. `v29-harness-envelope-v1` 逐字段闭集

### 5.1 Request 顶层

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `v` | uint | 是 | 精确为 unsigned integer 1 | 0、2、缺省、bool、字符串、负整数 |
| `kind` | text | 是 | 闭集 `dispatch / inverse / teardown / observe` | 未知 kind、大小写变化、额外值 |
| `harness` | map | 是 | 见 §5.2 | 缺省、null、额外键 |
| `assoc` | map | 是 | 见 §5.3 | 缺省、null、额外键 |
| `call` | map | 是 | 见 §5.4 | 缺省、null、额外键 |
| `state` | map | 否 | 仅已有快照时提供；首次无快照必须省略 | 无快照时出现、显式 null、缺 revision/bytes、额外键 |
| `expect` | map | 是 | 见 §5.6 | 缺省、额外键 |

[设计裁决] 顶层不得加入 `principal`、`request_key`、`claim_owner`、`permit`、`global_seq`、`producer_id` 或任意 authority token。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:597-610`。

### 5.2 `harness`

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `logical_artifact_id` | `UuidText` 或 `DigestHex` | 是 | S1 使用实际 G5 catalog UUID；S3 使用已冻结 process descriptor 的逻辑身份表示 | 缺失、类型错误、与 Host 冻结身份不一致 |
| `build_id` | `UuidText` | 条件 | S1 必填；S3 禁止 | S1 缺失；S3 出现；与 attestation 绑定不一致 |
| `abi_version` | `AbiText` | 是 | S1 固定 `pgagent:fiber-core@1.0.0#fiber`；S3 固定 `v25-process-invoke-v1` | 其他 ABI、缺失、混合 profile |

[设计裁决] profile 由 Host 的已批准 `BodyDescriptor` 决定，不由 guest 提交或选择。S1 直接使用实际 catalog UUID，不将其冒充设计中的 SHA-256 digest，也不从 UUID 推导虚构 digest。H2 必须证明真实 catalog ID、descriptor identity 与 digest 的绑定；S3 逻辑身份的实际持久化表示由 H4 对照批准 descriptor 验证，无法无损表达时不准入。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:611-630`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:204-229`。

### 5.3 `assoc`

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `harness_attempt_id` | `UuidText` | 是 | Host 签发或从已有 attempt 恢复 | guest 自造、缺省、复用未授权身份 |
| `effect_id` | `UuidText` | 是 | 当前执行或观察所绑定的 Cordis effect | 缺省、借用别的 effect、零 UUID |
| `run_id` | `UuidText` | 条件 | 有 run 时必填；无 run 时禁止 | 无 run 时出现、与 effect 无权威关联 |
| `episode_id` | `UuidText` | 是 | 调用所绑定的 provider 或 closing episode | 缺省、与 fiber 不配对 |
| `fiber_id` | `UuidText` | 是 | 与上述 episode 配对的 fiber | 缺省、与 episode 不配对 |
| `attempt` | `Positive53` | 是 | 原有效 claim 的 attempt | 0、缺省、非 uint、与 claim 不一致 |
| `fence` | `Uint53` | 是 | 原 claim fence，且不大于 attempt | 大于 attempt、缺省、与 claim 不一致 |
| `generation` | `Uint53` | 条件 | 仅表示 `run.driving_generation`；与 `run_id` 同时存在或同时省略 | 无 run 时出现、承载 binding/obligation/owner generation、缺省于有 run 场景 |

[设计裁决] assoc 约束：`tool_call` 必须有 run；`listener_call` 依据实际权威归因决定是否存在 run；closing 操作绑定负责该操作的合法 Cordis effect 和原 pin，不伪造 run；observe 只针对已有合法执行上下文，引用已有 attempt 进行观察，不自行创建执行许可；缺少可信 effect 或 claim 上下文时拒绝，不能填零 UUID、借用别的 effect 或虚构 token；`episode_id/fiber_id` 标识操作目标，当 consumer effect 和 provider episode 不同时，必须通过冻结 pin 证明关联，不能要求两者无条件相等；`binding_generation`、`owner_generation`、`obligation.generation`、episode epoch、fiber `control_seq` 在 Host 权威上下文中分别保存，不复用 `generation`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:632-657`。

### 5.4 `call`

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `key` | `KeyText` | 是 | 来自冻结 contribution/handler 标识 | 任意新 key、guest 自选 handler、空值 |
| `op` | `OpText` | 是 | 与 kind、冻结 descriptor 和授权目标一致 | 不在闭集、与 kind 不匹配、动态 selector |
| `input` | `PayloadBytes` | 是 | 对应业务 schema 的精确输入 bytes | 任意 guest SQL、路径、外呼凭据、角色切换、动态指令 |
| `budget` | map | 是 | 见 §5.5 | 缺省、额外键、guest 升级请求 |

| kind | 允许的 op |
|---|---|
| `dispatch` | 已冻结贡献合同中明确批准的 handler 操作 |
| `inverse` | `delete_row / dispose_child` |
| `teardown` | 固定 `teardown` |
| `observe` | 固定 `observe` |

[设计裁决] `call.key` 不是 command idempotency key；真正的 request replay 仍由已认证 principal、request key 与 exact canonical command 决定。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:659-679`。

### 5.5 `budget`

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `depth` | uint | 是 | 固定 1 | 0、2、缺省、非 uint |
| `fuel` | uint | 是 | 1–1,000,000,000 | 0、超上限、缺省 |
| `input_bytes` | uint | 是 | 1–1,048,576 | 0、超上限、缺省 |
| `memory_bytes` | uint | 是 | 1–16,777,216 | 0、超上限、缺省 |
| `output_bytes` | uint | 是 | 1–1,048,576 | 0、超上限、缺省 |
| `table_elements` | uint | 是 | 0–1,024 | 超上限、缺省、负数 |

[设计裁决] 预算计算规则：Host 对每项取 approved profile、冻结 pin、调用剩余额度和 G5 ceiling 中的最小允许值；guest 不能提交预算升级请求；零剩余预算在 Host admission 阶段拒绝，不靠执行后失败模拟预算拒绝；`input_bytes` 针对完整 Harness request bytes，`output_bytes` 针对完整 Harness response bytes；内层通过后还必须检查整个 G5 native envelope 的 serialized size；最终传给 G5 的预算不得宽于已验证的有效预算。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:681-710`、`v29/wasm/pgagent_wasm/src/trust_chain.rs:262-280`、`v29/wasm/pgagent_wasm/sql/schema_v2_executor.sql:10-39`。

### 5.6 `state` 与 `expect`

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `state.revision` | `Uint53` | 条件 | 出现 `state` 时必填；首次无快照时逻辑期望为 0 | 与权威 revision 不一致、缺省 |
| `state.bytes` | `StateBytes` | 条件 | 出现 `state` 时必填；可为空 bstr | 超 65,536 B、缺省、显式 null |
| `expect.output_schema_version` | uint | 是 | 固定 1 | 其他值、缺省、额外键 |

[设计裁决] `state` 规则：首次调用且无快照时省略 `state`，逻辑期望 revision 为 0；已存在快照时必须传入完整 `state`；空 bytes 与不存在快照不同；`state` 缺失不得解释为删除已有状态；不允许显式 null；state 属于 Host/episode，不属于 guest instance。`expect` 精确单键，guest 不得自行协商另一 output schema。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:712-735`。

### 5.7 Response 顶层

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `v` | uint | 是 | 固定 1 | 其他值、缺省 |
| `disposition` | text | 是 | 闭集 `ok / error / unknown / refused` | 其他值、大小写变化 |
| `output` | bstr | 条件 | 仅 `ok`；inverse/teardown 成功时零长度 bstr | 非 `ok`、`ok` 缺失、inverse/teardown 成功非零长度 |
| `state` | map | 条件 | 仅允许符合条件的成功 dispatch | 非成功、observe、inverse/teardown、额外键 |
| `error` | map | 条件 | 所有非 `ok` 必填 | `ok` 携带、缺省于非 `ok` |
| `usage` | map | 否 | 可选；两项必须同时提供或整个省略 | 只提供一项、额外键 |
| `inverse_hint` | map | 条件 | 仅允许成功 dispatch | 非成功、observe、inverse/teardown、额外键 |

| disposition | output | state | error | usage | inverse_hint |
|---|---|---|---|---|---|
| `ok` | 必填 | 条件允许 | 禁止 | 可选 | 条件允许 |
| `error` | 禁止 | 禁止 | 必填 | 可选 | 禁止 |
| `unknown` | 禁止 | 禁止 | 必填 | 可选 | 禁止 |
| `refused` | 禁止 | 禁止 | 必填 | 可选 | 禁止 |

[设计裁决] 进一步限制：observe 不允许返回 state 或 inverse_hint；inverse、teardown 不允许改变通用 episode snapshot；inverse、teardown 成功时 output 为零长度 bstr，实际后置条件由 Cordis writer 核验；dispatch 成功的 output 必须通过对应冻结业务 schema；S1 tool 首版将 output 解码为既有 Cordis tool result 所需的 canonical JSON object，不能把任意 bytes 直接作为 `ExecutionResult.value`；listener 使用其独立冻结结果 schema，不能复用 model/tool settlement 形状冒充成功；不允许在 output 中返回可被 Host 自动执行的动态指令。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:736-767`、`v29/runtime/worker.py:72-105`。

### 5.8 `response.state`、`response.error`、`response.usage`、`response.inverse_hint`

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `state.revision` | `Uint53` | 是 | 候选状态所依据的旧 revision，不是 guest 建议的新 revision；首次写回必须为 0；随后必须等于 request 的 revision | 新 revision、与 request 不一致、缺省 |
| `state.bytes` | `StateBytes` | 是 | 候选快照 bytes；可为空 bstr | 超 65,536 B、缺省、显式 null |
| `error.code` | text | 是 | 对应 disposition 的允许错误码闭集（§7） | 未知 code、Host 权威 code、空值 |
| `error.detail` | `DetailText` | 是 | 0–1,024 UTF-8 字节，已脱敏，可为空 | secret、环境变量、认证头、原始 prompt/reasoning、SQL、stack trace、未授权路径、原始输入/输出正文 |
| `usage.fuel_consumed` | `Uint53` | 条件 | 与 `wall_ms` 同时提供；guest 声明的非权威诊断值 | 单独出现、超范围、缺省于已提供的 usage |
| `usage.wall_ms` | `Uint53` | 条件 | 与 `fuel_consumed` 同时提供；guest 声明的非权威诊断值 | 单独出现、超范围、缺省于已提供的 usage |
| `inverse_hint.op` | text | 是 | 精确单键，闭集 `delete_row / dispose_child`；只允许提示已冻结 contribution 的同一 op | 额外键、资源地址、原 effect、compensation policy、与冻结 contribution 不一致的 op |

[设计裁决] 新 revision 由 Cordis CAS 成功后递增；guest 只能返回候选状态所依据的旧 revision。detail 仅作已脱敏诊断，Host 不得将 detail 解析为授权、重试或状态迁移指令。S1 不要求 guest 具备时钟或 fuel introspection，无测量能力时省略整个 `usage`；Host 的结算预算只采信 G5 receipt、V25 evidence 和 Host 观测，不采用 guest 自报值扣费、退费或证明 deadline。inverse_hint 不创建新的 execution obligation，不替代 `contribution.inverse`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:771-815`。

### 5.9 共享标量

下表是类型范围定义，不是字段存在性表；具体字段的必填/条件/禁止见 §5.1–§5.8。

| 标量 | CBOR 类型 | 允许范围 | 条件 | 禁止 |
|---|---|---|---|---|
| `UuidText` | text | 36 字节，小写标准 UUID 形态 | 作为 UUID 字段 | 大写、括号/URN、非规范形态 |
| `DigestHex` | text | 64 位小写十六进制 | 作为摘要字段 | 大写、短/长、非 hex |
| `Uint53` | uint | 0–9,007,199,254,740,991 | 作为非负计数器/整数 | 负数、bool、字符串、浮点、超范围 |
| `Positive53` | uint | 1–9,007,199,254,740,991 | 作为 attempt 等正数 | 0、负数、超范围 |
| `KeyText` | text | 1–256 UTF-8 字节，非空白，无控制字符 | 作为 call.key | 空、超长、控制字符、首尾空白 |
| `OpText` | text | 1–128 UTF-8 字节，必须属于冻结 handler 操作集 | 作为 call.op | 未冻结 op、超长 |
| `AbiText` | text | 1–256 UTF-8 字节，精确匹配所选 profile | 作为 abi_version | 其他 ABI |
| `DetailText` | text | 0–1,024 UTF-8 字节，已脱敏 | 作为 error.detail | 未脱敏敏感内容 |
| `PayloadBytes` | bstr | 可为空；受 envelope 总大小及冻结业务预算共同约束 | 作为 call.input | 超限、被解释为 SQL/路径/凭据 |
| `StateBytes` | bstr | 0–65,536 B；还必须满足外层总大小 | 作为 state bytes | 超限、缺省 |

[设计裁决] 使用 `Uint53` 是为了使 Harness 参与 JSON 事件投影时不引入跨语言整数精度歧义；数据库中超过该范围的真实计数器不得截断或取模，必须拒绝当前 v1 调用并登记版本扩展需求。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:574-595`。

### 5.10 验证顺序、大小边界与禁止字段

[设计裁决] Host 校验顺序固定为：1) 实际传输文档长度；2) CBOR 结构限制、重复键与 canonical encoding；3) 顶层版本和字段闭集；4) 嵌套类型、条件字段与数值范围；5) operation 与业务 schema；6) 权威上下文、claim、generation、pin、approval；7) 实际有效预算和重编码后的文档长度；8) S1 外层 G5 native envelope 总长度；9) 执行；10) G5/V25 执行证据与响应完整性；11) Harness response、业务输出、候选 state；12) 最终 authority transaction。资源检查优先于无界解析；任何失败不得继续执行后续授权动作。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:994-1021`。

[设计裁决] 不冻结一个对所有 Harness 请求通用的“最大业务 input 字节数”；必须以实际 canonical 编码长度逐层检查，因为 optional association、state 和 artifact 字段会影响可用空间。S1 的 Harness request/response 单文档上限为 1,048,576 B；G5 native envelope 的 whole-document ceiling 另行检查；S3 的 V25 framing 上限保持原样。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1013-1021`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1037-1044`。

[设计裁决] 禁止：顶层额外键；guest 提交 principal、request_key、claim_owner、permit、global_seq、producer_id、offset、authority token；guest 选择 profile 或 handler；guest 提交可信 event_id/global_seq/payload_digest；guest 自行提交 snapshot revision；guest 返回 Host 权威错误码。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:609`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:817-849`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1395-1464`。

| Profile | harness 条件 | abi_version | budget | 备注 |
|---|---|---|---|---|
| S1 | `build_id` 必填；`logical_artifact_id` 为 G5 catalog UUID | `pgagent:fiber-core@1.0.0#fiber` | 六项 S1 budget | S1 在 H2/H3 验证 |
| S3 | `build_id` 禁止；逻辑身份按批准 descriptor | `v25-process-invoke-v1` | 不复用虚假的 Wasmtime fuel/memory 保障；由 V25 ProcessDescriptor 与 owner 负责 | 仅 H4 获准后启用 |

[待验证] H2 必须证明 S1 真实 catalog ID、descriptor identity 与 digest 的绑定；H4 必须证明 S3 逐字段 adapter mapping、二进制 state 表示、结果归一化及真实 owner→process round trip。没有获准映射的 process profile 必须拒绝。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:630`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1046`。

## 6. CBOR、canonical bytes 与 digest domain

### 6.1 `v29-cbor-profile-v1`

| 属性 | 规则 | 禁止 |
|---|---|---|
| 顶层 | 非空 CBOR map | 非 map、空 map |
| Map key | UTF-8 text，按既有 encoded-key ordering | 非 text key、错误顺序 |
| 长度 | definite-length only | indefinite-length |
| 整数 | shortest-form；字段限定 unsigned integer | 非最短编码、未声明的负整数 |
| 重复键 | 所有层级拒绝 | 重复 key |
| 未知键 | 所有层级拒绝 | 额外键 |
| 不允许类型 | 本协议未显式声明的类型，包括浮点、tag、null、负整数 | 任意未声明类型 |
| 文档上限 | 单个 Harness request/response ≤1,048,576 B | 超限 |
| 深度 | ≤32 | 33 及以上 |
| 节点 | ≤65,536 | 65,537 及以上 |
| 末尾 | 禁止 trailing bytes | 末尾多余字节 |
| 文本 | 严格 UTF-8，不允许非法编码 | 非法 UTF-8 |
| 版本 | `v` 精确为 unsigned integer 1 | 0、2、缺省、错误类型 |
| 数值 | 不接受 bool、字符串数字或隐式类型转换 | 隐式转换 |

[设计裁决] `v=2`、缺少版本、错误类型、版本降级都必须拒绝；不得忽略未来字段以实现所谓 forward compatibility。后续新增字段、修改字段含义或改变闭集时必须定义新版本，不能静默放宽 v1。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:547-572`、`v29/wasm/pgagent_wasm/src/cbor.rs:1-45`。

### 6.2 事件 canonical JSON

[直接观察] Cordis canonical JSON 固定为 UTF-8、对象键按 UTF-8 字节排序、紧凑分隔符、只允许安全整数、拒绝浮点/指数/重复键；字符串只转义引号、反斜杠和 U+0000–U+001F；canonical bytes 不追加 LF。Cordis event `payload_digest` 使用 SHA-256(canonical JSON event payload)。依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:227`、`v29/cordis/schema_v2.sql:6324-6350`。

[设计裁决] Harness event payload 使用 Cordis canonical JSON，而非 CBOR。不得把 JSON canonical 规则套到 CBOR，也不得把 CBOR 编码套到 event payload。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1173-1186`。

### 6.3 Digest domain 闭集

所有 SHA-256 输出均为小写 hex；以下域前缀按 ASCII/UTF-8 编码，`\0` 表示单个 NUL 字节。

| Digest | 域前缀 | 输入 | 使用条件 | 禁止 |
|---|---|---|---|---|
| `request_digest` | `v29.harness.request.v1\0` | 完整 canonical Harness request CBOR | 每次 Harness 调用与 attempt 事件 | 与 G5 raw commitment 混用 |
| `response_digest` | `v29.harness.response.v1\0` | 完整 canonical Harness response CBOR | 有合法 guest response 时 | 与 event payload_digest 混用；无 response 时合成 |
| `input_digest` | `v29.harness.input.v1\0` | `call.input` 原始字节 | 每次调用与事件 | 与 Cordis effect input_digest 混用 |
| `output_digest` | `v29.harness.output.v1\0` | 成功 `output` 原始字节 | 成功输出（含零长度） | 失败时伪造成功 output |
| `state_digest` | `v29.harness.state.v1\0` | snapshot 原始字节 | 有 snapshot 时 | 把 revision 当 digest |
| `binding_digest` | `v29.harness.binding.v1\0` | Host 冻结归因对象的 canonical JSON | 每次 attempt | guest 提交；随 attempt 伪造 |
| `budget_digest` | `v29.harness.budget.v1\0` | 实际生效 profile budget 的 canonical JSON | 每次 attempt | 用 guest 自报 budget |
| `snapshot_binding_digest` | `v29.harness.snapshot-binding.v1\0` | 稳定 fiber/episode/epoch/artifact/ABI/contract/descriptor 身份 | snapshot 身份 | 用 attempt `binding_digest` 替代 |
| `payload_digest` | 沿用 Cordis，无新域 | SHA-256(canonical JSON event payload) | 每个 event | 用 response_digest 替代 |

[设计裁决] 不能混用：G5 raw byte commitment 与 Harness domain-separated digest；Cordis effect `input_digest` 与 Harness `call.input` digest；process descriptor digest 与 artifact raw bytes digest；event `payload_digest` 与 guest `response_digest`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:850-911`。

### 6.4 `binding_digest` 对象

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `v` | uint | 是 | 固定 1 | 其他值 |
| `request_actor` | text | 是 | 已认证 principal | guest 自报 |
| `effect_id` | UUID | 是 | 当前 Cordis effect | 缺省 |
| `effect_kind` | text | 是 | 当前 effect kind | 缺省 |
| `attempt` | positive int | 是 | 原 claim attempt | 缺省 |
| `fence` | nonnegative int | 是 | 原 claim fence | 缺省 |
| `claim_owner` | text | 是 | 原 claim owner | guest 可见/可改 |
| `fiber_id` | UUID | 是 | 冻结 fiber | 缺省 |
| `episode_id` | UUID | 是 | 冻结 episode | 缺省 |
| `episode_epoch` | positive int | 是 | 冻结 epoch | 缺省 |
| `request_kind` | text | 是 | `dispatch / inverse / teardown` | `observe` 伪造 |
| `logical_artifact_id` | UUID 或 digest | 是 | 冻结 artifact 身份 | 缺省 |
| `abi_version` | text | 是 | 冻结 ABI | 缺省 |
| `handler_key` | text | 是 | 冻结 handler key | guest 自选 |
| `operation` | text | 是 | 冻结 op | 缺省 |
| `contract_digest` | DigestHex | 是 | 冻结 contract digest | 缺省 |
| `descriptor_digest` | DigestHex | 是 | 冻结 descriptor digest | 缺省 |
| `budget_digest` | DigestHex | 是 | 生效 budget digest | 缺省 |
| `run_id` | UUID | 条件 | 与 `driving_generation` 成对出现 | 单独出现 |
| `driving_generation` | Uint53 | 条件 | 与 `run_id` 成对出现 | 单独出现 |
| `pin_id` | UUID | 条件 | 有 pin 时必填 | 有 pin 时缺失 |
| `build_id` | UUID | 条件 | S1 必填 | S1 缺失、S3 出现 |
| `admission_id` | UUID | 条件 | S1 必填 | S1 缺失 |
| `approval_id` | UUID | 条件 | S1 必填 | S1 缺失 |
| `attestation_id` | UUID | 条件 | S1 必填 | S1 缺失 |
| `artifact_digest` | DigestHex | 条件 | S1 必填 | S1 缺失 |
| `external_execution_id` | text | 条件 | S3 必填 | S3 缺失、S1 出现 |
| `external_obligation_id` | UUID | 条件 | S3 必填 | S3 缺失、S1 出现 |
| 原 V25 execution attempt | positive int | 条件 | S3 必填 | S3 缺失 |
| 原 V25 fence | nonnegative int | 条件 | S3 必填 | S3 缺失 |
| 已批准 process profile digest | DigestHex | 条件 | S3 必填 | S3 缺失 |
| `origin_effect_id` | UUID | 条件 | inverse/teardown 必填 | 缺失 |
| `contribution_id` | UUID | 条件 | 针对 contribution 的 inverse 必填 | 缺失 |
| `contribution_seq` | nonnegative int | 条件 | 针对 contribution 的 inverse 必填 | 缺失 |
| `inverse_digest` | DigestHex | 条件 | 针对 contribution 的 inverse 必填 | 缺失或与 contribution 不一致 |

[设计裁决] 该完整对象仅在 Host 权威上下文中构造；事件只保存其 digest 与恢复所需的非敏感字段，不复制完整凭据。`binding_digest` 是随 attempt/fence 变化的归因摘要，不能与 snapshot 的稳定身份摘要混用。snapshot 的稳定身份字段必须明确命名为 `snapshot_binding_digest`，域为 `v29.harness.snapshot-binding.v1\0`，输入为稳定的 fiber、episode、epoch、artifact、ABI、contract 和 descriptor 身份；不得使用随 attempt/fence 变化的 attempt `binding_digest`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:864-894`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1600-1606`。

### 6.5 exact replay 与 [待验证]

[设计裁决] exact replay 不能只比较一个跨域 digest；必须比较冻结身份与相应 canonical 数据；原 bytes 无法恢复时不得合成回复。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:911`。

[待验证] H1/H2 必须证明每个 digest 域的正例、负例、异域替换拒绝与 canonical bytes 重编码一致性；H2 必须证明 G5 raw commitment、Cordis effect input_digest、Harness digest、process descriptor digest 四者互不替代。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:896-911`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2354-2360`。

## 7. 错误码闭集与 disposition → 四标签映射

### 7.1 Disposition 闭集

| 值 | 含义 | 允许来源 | 禁止 |
|---|---|---|---|
| `ok` | guest 业务成功 | guest response | 携带 error；无 output |
| `error` | guest 确定业务失败 | guest response | 携带 output/state |
| `unknown` | guest 执行后尚无确定结局 | guest response | 被 Host 改写为 success/failure |
| `refused` | guest 已执行并明确拒绝 | guest response | 被当作 known_not_sent |
| `known_not_sent` | V25 pre-boundary 负证据 | Host/V25，不是 guest response | 由 guest 返回 |
| `send_uncertain` | 外部动作可能发生但结果不可判定 | Host/V25 | 自动重试 |

[设计裁决] disposition 是 guest response 的闭集；`known_not_sent` 与 `send_uncertain` 是 Host/V25 结果标签，不是 guest 可提交的 disposition。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:736-767`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:913-958`。

### 7.2 Guest response 错误码

| disposition | 允许 code | 产生层 | 处理层 |
|---|---|---|---|
| `error` | `invalid_input`、`invalid_state`、`handler_failed`、`inverse_failed`、`teardown_failed` | guest | Host response 校验；Host 映射为执行事实 |
| `refused` | `unsupported_operation`、`unsupported_schema`、`state_required`、`operation_refused` | guest | Host response 校验；Host 映射为确定拒绝 |
| `unknown` | `outcome_unknown`、`result_unavailable` | guest | Host response 校验；Host 映射为 uncertain |

[设计裁决] 附加约束：`inverse_failed` 仅适用于 inverse；`teardown_failed` 仅适用于 teardown；`ok` 禁止携带 error；guest 不得返回 `known_not_sent`、`stale_claim`、`approval_invalid` 等需要 Host 权威证明的状态。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:917-930`。

### 7.3 Host codec / admission 错误码

| 类别 | 允许 code | 产生层 | 处理层 |
|---|---|---|---|
| 编码 | `malformed_cbor`、`noncanonical_cbor`、`duplicate_key`、`trailing_bytes` | codec | Host 拒绝，零执行 |
| Schema | `unknown_field`、`missing_field`、`invalid_type`、`invalid_value`、`unsupported_version`、`invalid_kind` | codec/admission | Host 拒绝，零执行 |
| 资源 | `document_too_large`、`depth_exceeded`、`node_limit_exceeded`、`input_too_large`、`output_too_large`、`state_too_large`、`budget_exceeded` | codec/admission | Host 拒绝，零执行 |
| Admission | `association_unverified`、`pin_mismatch`、`artifact_mismatch`、`operation_not_allowed`、`profile_not_admitted` | Host admission | Host 拒绝，零权威写 |
| 输出 | `invalid_response`、`output_schema_mismatch`、`invalid_inverse_hint` | Host response validation | Host 拒绝，零候选 state 写回 |

[设计裁决] Authority/append 错误闭集为：`unauthorized`、`stale_claim`、`stale_generation`、`state_conflict`、`request_conflict`、`attempt_conflict`、`event_conflict`、`sequence_gap`、`invalid_transition`、`terminal_immutable`、`evidence_missing`、`evidence_mismatch`、`stream_sealed`、`projection_unavailable`、`integrity_error`。G8-S 原有 `producer_payload_conflict` 等错误在联合接口层保留原名，Host 可以将其归类为 `event_conflict`，不得抹去底层原因。Execution adapter 错误闭集为：`executor_unwired`、`guest_trap`、`guest_denied`、`guest_error`、`execution_interrupted`、`execution_uncertain`、`settlement_unavailable`、`reconcile_required`、`internal_error`。规则：公共 G5 返回 `executor_unwired` 时保留其公开语义，不虚构 native 精确拒绝原因；G5/V25 原始 reason code 只作为受控诊断证据，不自动进入新的 guest enum；非白名单异常对外统一为 `internal_error`，具体内部诊断进入受限 evidence；`internal_error` 不能自动被解释成 `known_not_sent`；所有新增 code 需通过将来的版本变化或显式合同修订，不允许任意字符串扩容。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:932-958`。

[设计裁决] 错误至少分成 guest 业务层、Host admission/codec 层、authority 层、execution 层；不得将不同层的错误码直接混成同一个 guest 错误字段。每个错误必须能定位到产生层和处理层；处理层不得用更低层的原因覆盖更高层的拒绝。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:913-958`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:996-1011`。

### 7.4 Disposition 与 V25 四标签映射

[设计裁决] 核心规则：按可信执行事实分类，不能只看 guest disposition。

| 来源与条件 | Host / Gateway 结果 | Cordis 处理 |
|---|---|---|
| 有效 `ok`，业务结果完整 | `responded_ok` | `succeeded` |
| 有效 `error`，确定业务失败 | `responded_error` | `failed` |
| 有效 `refused`，guest 已执行并明确拒绝 | `responded_error` | `failed` |
| 有效 `unknown`，尚无确定结局 | `send_uncertain` | `unknown` + debt |
| 可信、完整的 V25 pre-boundary 负证据 | `known_not_sent` | v2 `not_sent` |
| 外部动作可能发生但结果不可判定 | `send_uncertain` | `unknown` + debt |
| S1 有确定 G5 trap/denied evidence | `responded_error` | 已授权执行的确定失败 |
| S1 G5 已确定执行，但 Harness output 不合法 | `responded_error` | 协议失败，不接受候选状态 |
| S1 执行事务结果不可见，不能证明结局 | `send_uncertain` | 保守恢复；必要时 unknown + debt |
| Host admission 在 claim 前拒绝 | 不生成 `ExecutionResult` 结局 | 拒绝请求，零执行 |
| stale/unauthorized authority 操作 | 不生成伪造结局 | 零权威写 |
| V25 已有不可变 settle，但精确响应缺失 | 不生成替代结局 | projection 停止，debt/quarantine |

[直接观察] V25 四标签到 Cordis 的既有映射为 `responded_ok → succeeded`、`responded_error → failed`、`known_not_sent → not_sent`、`send_uncertain → unknown`；写入顺序为 `intent → boundary → execute → evidence → v25_settle → cordis_settlement_projection`。依据：`v29/exec/seam.py:61-75`。

[设计裁决] 特殊情况：G5 public `executor_unwired` 本身不产生可信的 V25 pre-boundary 负证据；纯 S1 已经有合法 claim、且 Host 能确定 G5 拒绝的情况，按宿主执行失败处理，不伪造 V25 execution record；`known_not_sent` 不进入 legacy `settlement_envelope()`；S3 中 guest 的业务 `unknown/error/refused` 不能覆盖 V25 已提交的 physical execution outcome，两层不一致时必须保留 V25 结局，停止正常成功投影并进入对账；`cancelled` 是 Cordis 生命周期结局，不是新增的第五个 V25 disposition。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:979-992`、`v29/runtime/worker.py:72-105`、`v29/runtime/worker.py:217-260`、`v29/runtime/settlement_projection.py:250-310`。

[待验证] H2 必须证明 guest/Host/execution 错误码的归属、ENV 系列负例与四标签映射；H2/H4 必须证明 S3 中 guest outcome 与 V25 committed outcome 的冲突处理。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2354-2368`。

## 8. Attempt 身份、七事件 payload、状态迁移图与 fold

### 8.1 Attempt 身份与一次性授权

[设计裁决] 一个 `harness_attempt_id` 表示一次由 Host 授权的业务操作尝试，不表示整个 run、整个 episode 或所有 cleanup 工作。

| 操作 | Attempt 归属 | 是否创建新 attempt | 说明 |
|---|---|---|---|
| `dispatch` | 一个合法 Cordis 执行 claim | 是 | 一次业务操作尝试 |
| `inverse` | 一个 closing 操作中一个确定的 contribution seq | 是 | 一个 seq 一个 attempt；不重复使用 inverse_started/done |
| `teardown` | 一个合法 closing 目标及其冻结 pin 上的一次清理调用 | 是 | 沿冻结 pin，不重新解析 latest |
| `observe` | 只读观察已有 attempt | 否 | 不创建执行许可，不产生 attempt event |

[设计裁决] 防止同一授权创建多个 attempt：Host 必须在同一 authority transaction 内锁定权威 effect 以及适用的 run、closing/target 行；根据冻结授权身份读取已有 `prepared`；若相同授权已存在，返回其原 `harness_attempt_id`；若相同授权出现不同 binding/input，则 conflict；只有不存在合法旧 attempt 并且当前 claim 仍有效时，才可创建新 UUID 和 prepared；两个并发准备者必须在同一锁上串行化。授权身份至少包括 `effect_id + attempt + fence + request_kind + target identity`；inverse 的 target identity 是 `contribution_id + contribution_seq`；teardown 是 `episode_id + pin_id/冻结目标`。不能仅凭不同 UUID 绕过一次性授权。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1091-1121`。

### 8.2 三层枚举与 `entity_seq`

| 层 | 枚举 | 说明 |
|---|---|---|
| Guest request kind | `dispatch / inverse / teardown / observe`（4 种） | observe 只读，不创建执行 attempt |
| Cordis attempt event kind | `harness.prepared / harness.dispatched / harness.settled / harness.unknown / harness.inverse_started / harness.inverse_done / harness.torn_down`（7 种） | observe 不得注册为第八个 attempt event；inverse 开始和完成不得合并 |
| G8-S stream kind | `harness.prepared / harness.dispatched / harness.settled / harness.unknown / harness.inverse / harness.teardown`（6 种） | 规范归属 HA；本文件只登记数量与名称 |

[设计裁决] 阶段目录 P1–P7 为：P1 `harness.prepared`、P2 `harness.dispatched`、P3 `harness.settled`、P4 `harness.unknown`、P5 `harness.inverse_started`、P6 `harness.inverse_done`、P7 `harness.torn_down`。数据库字段固定为：`entity_type = harness_attempt`；`entity_id = harness_attempt_id`；`entity_seq = 该 attempt 已接受事件的连续序号，从 1 开始`；`effect_id = 当前操作绑定的 Cordis effect`；`event_kind = 上述七种之一`。阶段编号不等于 `entity_seq`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1123-1171`。

| 分支 | 实际 `entity_seq` |
|---|---|
| 正常 dispatch | 1 prepared → 2 dispatched → 3 settled |
| prepared 后崩溃 | 1 prepared → 2 unknown |
| 正常 inverse | 1 prepared → 2 inverse_started → 3 inverse_done |
| 正常 teardown | 1 prepared → 2 dispatched → 3 torn_down |
| unknown 后收到可信迟到结果 | 1 prepared → 2 dispatched → 3 unknown → 4 settled(audit-only) |

[设计裁决] 这一调整是对上位计划候选模型的显式细化，必须在 HC 和 HL 登记，不得静默保留固定编号与连续序号两种互斥规则。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1157-1171`。

### 8.3 Event payload 公共字段 `B`

[设计裁决] 事件 payload 使用 Cordis canonical JSON，而非 CBOR。所有事件必须满足：禁止未知字段；所有必需字段必须存在；可选字段缺失与显式 null 不等价，v1 不接受 null；UUID、digest 和整数规则与 §5.9 一致；所有事件摘要 canonical JSON UTF-8 长度 ≤65,536 B；不保存业务 input/output 原始 bytes、完整 snapshot、token、secret、raw error detail；`payload_digest` 由写者重算，不能接受调用者提交的可信 digest；`event_id/global_seq/entity_seq/created_at` 属于 event 行元数据，不重复作为 payload 的 authority 字段。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1173-1186`。

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `v` | integer | 是 | 固定 1 | 其他值、缺省 |
| `harness_attempt_id` | UUID string | 是 | 必须等于 entity_id | 不一致、缺省 |
| `effect_id` | UUID string | 是 | 必须等于 event 行 effect_id | 不一致、缺省 |
| `request_kind` | string | 是 | `dispatch / inverse / teardown` | observe、未知值 |
| `fiber_id` | UUID string | 是 | 冻结目标 fiber | 缺省、错误类型 |
| `episode_id` | UUID string | 是 | 冻结目标 episode | 缺省、错误类型 |
| `episode_epoch` | positive integer | 是 | 冻结 epoch | 0、负数、缺省 |
| `attempt` | positive integer | 是 | 原 claim attempt | 0、缺省 |
| `fence` | nonnegative integer | 是 | 原 claim fence | 负数、缺省 |
| `binding_digest` | `DigestHex` | 是 | 冻结 Host 归因摘要 | 缺省、guest 提交 |
| `request_digest` | `DigestHex` | 是 | Harness request commitment | 缺省 |
| `input_digest` | `DigestHex` | 是 | 业务输入 commitment | 缺省 |

| 条件 | 必须出现 | 禁止 |
|---|---|---|
| 有 run | `run_id`、`driving_generation` | 只出现其一；无 run 时出现 |
| S1 | `build_id` | S1 缺失；S3 出现 |
| S3 | `external_execution_id`、`external_obligation_id` | S3 缺失；S1 出现 |
| inverse | `origin_effect_id`、`contribution_id`、`contribution_seq` | 缺失；与 contribution 不一致 |
| teardown | `origin_effect_id` | 缺失 |
| 有冻结 pin | `pin_id` | 有 pin 时缺失 |

[设计裁决] 公共字段与条件字段在 attempt 生命周期内不可变化。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1188-1218`。

### 8.4 阶段专属字段

| Event | 必填附加字段 | 条件附加字段 | 禁止 |
|---|---|---|---|
| `prepared` | `profile`、`logical_artifact_id`、`abi_version`、`contract_digest`、`descriptor_digest`、`budget_digest`、`state_revision` | `state_digest?`、`supersedes_attempt_id?`、`inverse_digest?`、`inverse_op?` | 未知字段；`state_revision` 缺失；inverse 缺 inverse_op/inverse_digest |
| `dispatched` | `execution_lane` | `boundary_digest?` | 非 V25 携带 boundary_digest；伪造开始事实 |
| `settled` | `outcome`、`audit_only` | `step_execution_id?`、`response_digest?`、`output_digest?`、`reason_code?`、`receipt_digest?`、`state_revision_after?`、`state_digest_after?` | audit_only 携带 state 写回；失败伪造成功 output；无 output_digest 的 succeeded |
| `unknown` | `reason_code`、`debt_id`、`debt_kind` | `step_execution_id?`、`evidence_digest?` | 伪造确定成功；缺 debt 引用 |
| `inverse_started` | `inverse_op`、`inverse_digest` | 无 | 重复追加 dispatched；inverse_digest 与 contribution 不一致 |
| `inverse_done` | `inverse_op`、`result`、`audit_only` | `step_execution_id?`、`receipt_digest?`、`response_digest?`、`reason_code?`、`debt_id?` | result=failed 缺 reason/debt；把 failed 当 released |
| `torn_down` | `result`、`audit_only` | `step_execution_id?`、`receipt_digest?`、`response_digest?`、`reason_code?`、`debt_id?` | result=failed 缺 reason/debt；把 failed 当 applied |

| 字段 | 规则 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `profile` | `s1_wasm / s3_process` | `prepared` 必填 | S3 仅 H4 获准后启用 | 其他值、S3 未获准启用 |
| `execution_lane` | `g5 / v25` | `dispatched` 必填 | 与 profile 对应 | 其他值、与 profile 不一致 |
| `state_revision` | 无初始快照时为 0 | `prepared` 必填 | 与 request 旧 revision 一致 | 与权威 revision 不一致 |
| `state_digest` | 有快照时由 Host 从 bytes 计算 | 有快照时必填 | 与 snapshot 一致 | 有快照时缺失 |
| `supersedes_attempt_id` | 独立授权的新 attempt | 否 | 仅新 attempt | send_uncertain 自动新 attempt；伪造授权 |
| `inverse_op` | `delete_row / dispose_child` | inverse 事件必填 | 与 contribution 一致 | 其他 op、与 contribution 不一致 |
| `inverse_digest` | 必须等于原 contribution 的已验证 digest | inverse 事件必填 | 与 contribution 一致 | 不一致、缺省 |
| `boundary_digest` | 仅 V25，引用已 committed boundary | 否 | 仅 V25 | S1 使用、引用未提交 boundary |
| `outcome` | `succeeded / failed / not_sent / cancelled` | `settled` 必填 | — | 其他值 |
| `result` | `applied / failed` | `inverse_done/torn_down` 必填 | — | 其他值、failed 伪装 applied |
| `audit_only` | JSON boolean | `settled/inverse_done/torn_down` 必填 | — | 非 bool、缺失于上述事件 |
| `debt_kind` | `execution / dispatch / inverse / cleanup / settlement` | `unknown` 必填 | — | 其他值 |
| `reason_code` | HC 错误闭集或已明确映射的恢复原因 | 按事件 | `unknown` 必填；failed 时必填 | 任意字符串 |
| `receipt_digest` | 对既有权威 receipt 所定义的 digest 引用，不编造新 receipt | 否 | 有 receipt 时 | 伪造 receipt |
| `evidence_digest` | 经核验的既有证据摘要 | 否 | 有证据时 | 未核验证据、伪造 digest |

[设计裁决] 恢复原因补充闭集为：`prepared_interrupted / dispatch_interrupted / receipt_unavailable / settlement_interrupted / late_evidence / inverse_failed / teardown_failed / restore_ambiguous`。这些是事件恢复原因，不是 guest response error code，不得任意扩展。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1220-1256`。

### 8.5 条件要求

[设计裁决] 1) `prepared` 的 `inverse_op/inverse_digest` 仅 inverse 必填；2) S1 有真实 G5 receipt 时必须保存其 `step_execution_id`，pre-guest refusal 不伪造 step ID；3) 有合法 guest response 时保存 `response_digest`，没有合法 response 时不得合成；4) `succeeded` 必须有通过业务校验的输出摘要，成功的零长度 output 也要计算摘要；5) `failed/not_sent/cancelled` 必须有原因，不得携带伪造成功 output；6) `not_sent` 必须能核验相应负证据；7) `state_revision_after` 与 `state_digest_after` 成对出现，且只能用于成功、实际 CAS 已提交的 dispatch；8) `inverse_done/torn_down` 的 `result=failed` 必须有 `reason_code/debt_id`，不表示资源已释放；9) `audit_only=true` 禁止 state 写回字段，禁止创建第二份 settlement；10) V25 外部效果的 terminal 摘要需要能够通过 authority 引用恢复其已提交事实。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1258-1271`。

### 8.6 合法状态迁移图

Dispatch：

```text
初始
  → prepared
      → dispatched
          → settled
          → unknown
      → unknown
      → settled〔仅可信 pre-dispatch 非执行／取消事实〕
```

[设计裁决] 正常 `succeeded` 必须有 dispatched；有已验证执行失败也必须保留相应执行事实；`prepared → settled` 不允许用于伪造“未记录 dispatched 的成功”；对于明确的 Host admission failure，在 authority 已接受 claim 且能够证明没有执行时，可保留确定性失败结局，但不得将其冒充 V25 `known_not_sent`。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1275-1290`。

Inverse：

```text
初始
  → prepared
      → inverse_started
          → inverse_done(applied)
          → inverse_done(failed + debt)
          → unknown
      → unknown
```

Teardown：

```text
初始
  → prepared
      → dispatched
          → torn_down(applied)
          → torn_down(failed + debt)
          → unknown
      → unknown
```

Observe：

```text
已有权威快照 / attempt
  → 只读观察
  → 返回观察结果或拒绝
```

[设计裁决] `inverse_started` 是该分支的执行开始事件，不再重复追加 `dispatched`。observe 不创建执行 attempt，不改变业务状态、claim、delivery、debt、producer 或 stream。若经 G5 执行纯观察 guest，G5 自身的 execution evidence 仍适用；不得将这种执行证据解释成业务写入权限。H3 的权威 observer 读取不要求调用 guest。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1292-1326`。

### 8.7 终态与迟到审计

[设计裁决] 每个 attempt 只有一个逻辑执行结局：dispatch 为普通 settled 或 unknown；inverse 为普通 inverse_done 或 unknown；teardown 为普通 torn_down 或 unknown。允许的唯一额外 terminal 后事件是：

| 已有结局 | 新证据 | 允许的事件 |
|---|---|---|
| dispatch unknown | 可信确定结局 | `settled(audit_only=true)` |
| inverse unknown | 可信确定结局 | `inverse_done(audit_only=true)` |
| teardown unknown | 可信确定结局 | `torn_down(audit_only=true)` |

[设计裁决] 每个 attempt 最多一条对应的 terminal late-audit annotation。约束：晚到证据不得覆盖 unknown；已有确定结局后到达 unknown 通知不创建新的业务事件；相同晚到证据重复时 exact replay；相同审计槽位出现不同证据时 conflict，转入人工/权威对账；不创建新的 claim、新的执行 permit 或新的 effect outcome；即使 stream 尚未 seal，`audit_only=true` 也走 events-only，避免让展示流将 unknown 误读为恢复成功；已有普通 `settled` 后产生的其他异常证据，使用现有 debt/resolution/annotation 路径，不重复插入第二条 Harness settled。冻结 episode 或 run 的当前状态不能作为拒绝所有历史审计的唯一依据；审计必须单独鉴权并证明其与历史 attempt 的绑定。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1328-1356`。

### 8.8 从事件恢复状态（fold）

[设计裁决] 禁止使用“`max(entity_seq)` 所在行的 kind = 当前逻辑状态”。必须使用显式 fold。输入为同一实体按 `entity_seq ASC` 排列的事件。

| 派生字段 | 语义 | 禁止 |
|---|---|---|
| `operation` | 原始 dispatch/inverse/teardown | 由最大 seq 猜 |
| `identity` | 冻结 binding 与 claim 身份 | 逐条改变身份 |
| `execution_state` | `prepared / dispatched / inverse_started / completed / unknown` | 跳过非法迁移 |
| `outcome` | 原始不可变执行结局或未确定 | 被 late audit 覆盖 |
| `cleanup_result` | `not_applicable / pending / applied / failed / unknown` | 把 failed 当 applied |
| `debt_ids` | 已关联债务引用 | 把引用当已解决 |
| `last_entity_seq` | 最新已接受实体事件位置 | 用最大 seq 直接判状态 |
| `late_audit` | 无或一条已验证迟到审计摘要 | 多条、伪造 |
| `projection_state` | 由 G8-S 事实验证，不从最大序号猜测 | 由 event 行自证 |

[设计裁决] 折叠规则：1) 第一条必须为 `prepared` 且 `entity_seq=1`；2) 后续序号必须连续；3) 公共身份字段逐条匹配 prepared；4) 每一条事件都必须通过合法状态迁移表；5) 普通终态一旦产生不可替换；6) late audit 只更新 `late_audit`，不更新 `outcome`；7) debt 引用不等于 debt 已解决，当前 debt 状态必须从 Cordis debt authority 读取；8) 缺事件、跳号、重复语义槽、跨身份引用或非法转移时返回 `integrity_error`，停止自动执行。时间复杂度为单 attempt `O(n)`，额外状态 `O(1)`；在已列出的合法分支与至多一条 late audit 下，v1 一条合法链最多四条事件。无需建立第二份权威状态表。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1358-1393`。

## 9. Append、replay、conflict、stale 与恢复

### 9.1 逻辑 append 输入与结果

| 输入 | 类型/来源 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| 已认证的 Host 调用上下文 | Host authority | 是 | 每次 append | guest 自报 principal/claim |
| 目标 effect/attempt identity | UUID | 是 | 每次 append | guest 提交 |
| 期望的上一实体序号 | `Uint53` | 条件 | 新写入必填；replay 可只读历史 | 预占/跳号 |
| 期望阶段与 event kind | 闭集 | 条件 | 新写入必填 | 任意字符串 |
| 已规范化的阶段 payload | canonical JSON object | 是 | 每次 append | 原始 input/output/snapshot/secret |
| 适用的 claim、generation、pin、receipt/evidence 引用 | authority refs | 条件 | 普通追加或受控审计按需 | 伪造引用 |
| 普通追加或受控审计操作 | 闭集 `append / audit` | 是 | 操作模式由权威事实决定 | guest 任意选择 |

| disposition | 含义 | 写入 |
|---|---|---|
| `committed` | 新事件和要求的投影已经在同一事务提交 | 新 event（+ entry） |
| `replay` | 返回既有相同事实，不产生新写入 | 零新写 |
| `conflict` | 相同 identity/槽位存在不同事实 | 零新写 |
| `stale` | 原 claim、generation、revision 或期望前序失效 | 零新写 |
| `refused` | 非法权限、形状、状态迁移或证据 | 零新写 |
| `unknown` | 提交结果不可见，必须重读 | 未知；不得重新执行 |

[设计裁决] Host 不得提交可信的 `event_id`、`global_seq` 或 producer identity。该 append disposition 与 Guest disposition、V25 四标签相互独立。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1397-1420`。

### 9.2 判定顺序、语义槽位与特殊输入

[设计裁决] 判定顺序：1) 认证调用者及历史记录读取权限；2) 校验输入形状、canonical bytes 和目标范围；3) 锁定相应权威对象；4) 对请求的语义槽位查询已有事件；5) 已存在且完整身份、事件类型与 canonical payload 一致，返回 replay；6) 同槽位不同事实，返回 conflict；7) 对需要新写入的操作重新核验 claim、generation、pin、lease 或审计授权；8) 检查 expected predecessor 与状态迁移；9) 预检所需 authority settlement、CAS 和投影条件；10) 仅在全部接受后分配 `global_seq`；11) 原子提交所有必需事实；12) 提交 ACK 丢失时只重读，不重新执行 guest/process。Replay 可以在原 claim 已失效后返回历史事实，但只能通过已授权的只读历史身份核验；它不恢复旧 claim，不获得继续追加权限。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1422-1437`。

| 槽位 | 可接受事件 |
|---|---|
| `prepare` | `prepared` |
| `start` | `dispatched` 或 `inverse_started`，依操作类型而定 |
| `terminal` | `settled / unknown / inverse_done / torn_down` 中的一个普通结局 |
| `late_audit` | 对应操作的一条 audit-only completion |

[设计裁决] `UNIQUE(entity_type,entity_id,entity_seq)` 是最后一道存储保护，不是语义槽位检查的替代。特殊输入：首条不是 prepared → `refused / invalid_transition`；expected seq 超过下一位置 → `refused / sequence_gap`；已有槽位且内容完全相同 → `replay`；已有槽位且内容不同 → `conflict / event_conflict`；预期前序过期且不存在 exact replay → `stale`；stale worker 尝试追加新结果 → `stale / stale_claim`；终态后再次要求普通 settlement → `refused / terminal_immutable`；拿新 attempt UUID 重用同一授权 → 返回既有 identity 或 `attempt_conflict`；相同 request key 但不同 canonical request → `request_conflict`。以上所有非 committed 情况不得消耗新的 event allocator 序号，不得推进 producer 水位。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1439-1464`。

### 9.3 S1/S3 事务边界

[设计裁决] S1 使用两个明确的持久化边界。事务 T1（prepare）：核验 claim、冻结 pin、artifact、budget、目标 episode；创建或恢复唯一 prepared；在适用情况下由 G8-S 同事务投影；提交后才允许进入执行阶段。事务 T2（execute and finalize）：重验原 claim、generation 和 episode revision；记录开始事件；调用真实 G5 `execute_step`；解析并验证结果及对应 receipt；对成功候选状态执行 CAS；通过原 Cordis authority 完成 effect 结算；追加对应 terminal attempt event；对仍开放的 stream 执行同事务投影；全部提交，或整笔回滚。G5 的 receipt、业务 settlement、episode CAS 和 terminal event 不得在相互无证明关联的提交中分裂。若现有 DriverPort 或 gateway 无法提供这一事务组合，H2 必须停止并登记所需的 additive authority/composition 接口，不能以多个独立提交冒充原子性。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1468-1493`。

[设计裁决] S3 必须保持独立事务与外部执行边界：

```text
Cordis claim / prepared commit
  → ExternalObligation 独立提交
  → V25 intent / claim
  → committed boundary
  → reread / revalidate / IdleGuard
  → 单次 process 动作
  → 本地 evidence
  → V25 record_outcome / settle
  → Cordis settlement projection
  → Harness terminal event
```

[设计裁决] `dispatched` 只能引用已经验证的 V25 boundary。若 owner 单次调用内部没有安全的中途事件回调，就在恢复/投影时依据已提交 boundary 补记缺失的 started fact；不能为了事件实时性拆开 permit custody 或在 IdleGuard 中插入 SQL。在缺少不可变 V25 事实时不得绕过 owner 人为完成 chain。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1495-1519`。

### 9.4 崩溃窗口矩阵

| ID | 窗口 | 恢复行为 | 禁止 |
|---|---|---|---|
| CR-01 | prepared 提交前崩溃 | 重读 authority，确认是否有 prepared | 把 ACK 丢失当成不存在 |
| CR-02 | prepared 已提交，无后续事实 | 等 owner 停止或 lease expiry + grace；无确定结局则 unknown + debt | 自动重发 |
| CR-03 | G5 已返回，T2 未提交 | 重读 transaction 结果；回滚后无法确认则按未决 attempt 恢复 | 使用进程内返回值冒充持久 receipt |
| CR-04 | G5 receipt 与 terminal 同事务提交，ACK 丢失 | 读取已提交链并 replay | 再次 `execute_step` |
| CR-05 | 存在孤立 G5 receipt，缺可信关联 | quarantine/debt；只能使用可证明的历史关联 | 按 PID、时间或相同 input 猜测 |
| CR-06 | 外部 obligation planned，无已确认 claim | 由既有 service/reconciler 依据 CAS 分类 | Harness 自行推断未发送 |
| CR-07 | V25 boundary 已提交，动作结局未知 | reconcile original，未知则 unknown + debt | 自动重新启动进程 |
| CR-08 | V25 settled，Cordis 未投影 | 优先 `SettlementProjectionWriter`，零外部动作 | 重新执行 |
| CR-09 | V25 responded，ToolResultRecord 缺失 | 停止 projection，追加 settlement debt/quarantine | 伪造 response 或改原 outcome |
| CR-10 | unknown 后迟到可信 completion | events-only late audit | 覆盖 unknown |
| CR-11 | inverse_started 后崩溃 | 检查权威后置条件、receipt 与原 attempt；无法确认则 inverse debt | 自动重复 inverse |
| CR-12 | teardown 失败或取消 | cleanup debt，保持 barrier 限制 | 伪造 torn_down(applied) |
| CR-13 | PG restore 或 owner generation 不连续 | 默认关闭 dispatch，在恢复世代完成对账 | 以缺行推断 not_sent |
| CR-14 | allocator/entry/event 任一步失败 | 全事务 rollback | 保留半份投影 |

[设计裁决] `prepared` 后无 settled 进入 unknown 是保守兜底，不覆盖已经能够证明的确定结局或已提交的 V25 权威事实。H1 必须覆盖 CR-01–CR-14 的全部窗口，并证明非 committed 不消耗 allocator、不推进 producer；H2/H3 必须证明 S1 事务 T2 的 G5 receipt、settlement、CAS 与 terminal event 原子组合；H4 必须证明 S3 的独立 obligation/boundary/evidence/settle 链与恢复。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1521-1546`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2354-2376`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3402-3432`。

## 10. Episode snapshot 逻辑合同、revision CAS 与 observe

### 10.1 逻辑状态与 CAS

[设计裁决] Episode 拥有 Harness snapshot；一个 episode 在一个冻结 body binding 下只有一个当前 snapshot。

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `episode_id` | UUID | 是 | 已有 episode | 新建虚假 episode |
| `fiber_id` | UUID | 是 | 该 episode 所属 fiber | 与 episode 不配对 |
| `episode_epoch` | positive integer | 是 | 原 episode epoch | 复用其他 generation |
| `snapshot_binding_digest` | `DigestHex` | 是 | 绑定 body、contract、descriptor 的稳定状态身份 | 用 attempt `binding_digest` 替代 |
| `revision` | nonnegative integer | 是 | 初始 0；每次 CAS 成功精确递增 1 | 回退、跳号、wraparound |
| `state_bytes` | bytes | 条件 | 有快照时存在；可为空 bytes | 与不存在快照混同 |
| `state_digest` | `DigestHex` | 条件 | 有快照时由 Host 从 bytes 计算 | 由 guest 提交可信 digest |

[设计裁决] `committed_view`、`iterator`、`episode_epoch` 与 snapshot revision 具有不同语义，不允许直接借用现有字段隐藏新的状态机。CAS 规则：1) 读取 response.state；2) 没有 `state` 时保持原 snapshot，不递增 revision；3) 有 `state` 时校验旧 revision 与 request 同值；4) 锁内重新核验 fiber、episode、epoch 与 `snapshot_binding_digest`；5) 确认 operation 允许写回且 episode 尚未失效；6) 仅当权威 revision 等于请求旧 revision 时写入；7) Host 将 revision 精确递增 1；8) 由 Host 从新 bytes 计算 digest；9) 与对应 Harness terminal event 和业务 settlement 一起提交。CAS 冲突：不覆盖较新状态；不自动重新执行 guest；不以“读取最新 snapshot 后重复 send”修复；不提交带有错误 state 的成功结局；若已经发生外部执行，保持外部不可变结局并进入 settlement debt/reconcile；revision 溢出时 fail closed，不 wraparound。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1586-1629`。

### 10.2 Observe 边界

| 允许 | 禁止 |
|---|---|
| 读取已授权的 frozen invocation context | 任意 SQL、通用 query handle |
| 读取已授权的 episode snapshot | 将 observe 结果当作 claim |
| 读取已有 attempt 事实摘要 | 修改 snapshot |
| 读取明确允许的 debt/terminal 观察结果 | 创建 execution permit |
| 返回观察结果或拒绝 | 调整 control sequence、lease 或 generation |
| — | 通过 observe 触发 process、provider、inverse 或 teardown |

[直接观察] 当前 G5 不提供 host import，主设计将 query handle、invoke 和 reentry 分配给 G7；因此首版 observe 不得变成通用查询后门。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1631-1647`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:454-479`、`docs/reviews/v29-cordis-harness-research/t3-g5-execution-constraints.md:9-30`。

[待验证] H3 必须先验证既有 episode 持久化模型能否无损承载这组逻辑状态。如不具备，需要独立 additive migration、guard、profile 协调和写域裁决，不得回改已发布的 migration 18。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1606`。

## 11. Inverse、teardown、pin、debt 与 barrier

### 11.1 Closed-op inverse

| Contribution kind | inverse 精确形状 | 必需 descriptor | 后置条件 | 首版允许 |
|---|---|---|---|---|
| `service` | `{op: delete_row}` | 无额外 inverse 字段 | released/withdrawn；无 live pin | 是 |
| `listener` | `{op: delete_row}` | 无额外 inverse 字段 | released/withdrawn；无 live pin | 是 |
| `child` | `{op: dispose_child}` | 精确 `{child_fiber_id}` | child tombstone；无 live pin | 是 |
| 其他 kind | 不在闭集 | — | — | 否 |

[直接观察] 当前 contribution append 只支持 service/listener/child；service/listener inverse 必须精确 `{op: delete_row}`；child inverse 必须精确 `{op: dispose_child}` 且 descriptor 必须精确 `{child_fiber_id}`。依据：`v29/cordis/schema_v2.sql:3340-3400`。

[设计裁决] 首版只支持能从既有权威记录恢复全部上下文的 closed-op；任何需要 guest 提供任意资源目标、补偿参数或新 descriptor 的操作均不进入首版。不支持的 descriptor 扩展进入 H3 的单独前置变更申请，不属于 migration 18。H3 顺序：1) 读取 closing episode 和持久化逆序游标；2) 按 `contribution.seq DESC` 获取待处理项；3) 锁定 contribution，核验原 ownership、epoch、descriptor、contract 与 inverse digest；4) 验证不存在阻塞 release 的 live pin；5) `child` 必须满足现有 child disposal/tombstone 后置条件；6) 为这一 seq 创建或恢复唯一 inverse attempt；7) 在 Host 内验证 closed-op，guest 只能返回候选判断，实际资源变更由 Cordis 合法 writer 执行；8) 只有权威后置条件成立才追加 `inverse_done(applied)`；9) 失败或无法证明时登记对应 debt，不写虚假 released 状态；10) teardown 必须沿原始冻结 pin，不得重新解析 latest；11) 只有所有 seq 都已应用、已结算或按设计合法入债后，才允许推进原有 close 判定；12) dispose、successor 另按现有 debt 和 barrier 条件重验。空 contribution 集合不要求伪造 inverse 事件；已处理的相同 seq 只能 replay，不重复执行。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1656-1675`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2080-2103`。

### 11.2 Pin 与 Debt

| 规则 | 内容 | 禁止 |
|---|---|---|
| 冻结对象 | pin 绑定 provider fiber/episode/epoch/contract digest/descriptor | 重新解析 latest provider |
| teardown | teardown invocation 沿已冻结 pin 解析 | 用 latest 替换冻结 pin |
| 非 teardown_safe | provider retiring 后拒绝 | 在 retiring 后继续调用 |
| live pin | live pin 阻止 contribution release | 在 live pin 存在时释放 |
| pin release | pin release 与 episode close 是独立操作 | 以 close 替代 pin release |
| 冻结范围 | 路径、能力、预算随 pin 一起冻结 | 调用时放宽 |

[直接观察] 主设计要求 inverse 按 contribution `seq DESC` 处理，并要求验证原 effect、ownership 和 observation domain；`accepted_unknown` 不是成功，不能改写原 outcome。依据：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:249-281`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:326-351`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1656-1675`。

| 操作/事实 | 未决责任 |
|---|---|
| tool dispatch unknown | `execution` |
| listener dispatch unknown | `dispatch` |
| inverse unknown 或失败 | `inverse` |
| teardown/cleanup 失败 | `cleanup` |
| 已有执行事实但无法安全投影 | `settlement` |

[设计裁决] 已有 Cordis writer 已创建同一债务时必须复用，不重复插入；新的 debt 必须由合法的 Cordis writer 创建。若对应 writer 未覆盖某种新增失败类别，H1/H3 必须先提出明确 additive authority 扩展需求；migration 18 不因本计划而获得直接改写任意 debt 的权限。`inverse_done(failed)` / `torn_down(failed)` 必须携带 `reason_code` 与 `debt_id`，不得写成 applied/released；`accepted_unknown` 只由 operator `debt_resolve` 写入，表示风险被显式接受但 outcome 不改写，仍阻塞 dispose 并在 resolved 前阻止 successor。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1548-1560`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1258-1269`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:337-352`。

### 11.3 六阶段 terminal barrier

[直接观察] 当前 barrier 六阶段为：`drain → recheck → assemble → publish → teardown → ready_for_successor`。依据：`v29/runtime/barrier.py:1-38`。

[设计裁决] 不增加第七阶段；Harness `unknown` 是 attempt 结局，不是 run terminal；`blocked_unknown` 不触发 stream seal；未解决的 execution/dispatch/inverse/compensation/settlement debt 阻止 ready；未完成 cleanup 及待处理的追加 resolution 阻止 successor；`accepted_unknown` 不变成 success，仍受原设计的 dispose/successor 限制；terminal 与 published barrier digest 不因迟到 evidence 重写；不以 stream 已封口推断 readiness 已满足；delivery debt 不得被误用为阻止所有 successor 的统一条件。H3 必须证明两种 closed-op、非法 descriptor 拒绝、seq DESC、pin 不被 latest 替换、child tombstone、失败入债、重复 inverse 不重复 apply，以及 inverse/teardown 与 snapshot CAS、settlement、terminal event 的原子组合。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1562-1580`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:318-351`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3301-3327`。

## 12. Migration 18、profile 闭包与 guard

### 12.1 版本、profile 与依赖

[设计裁决]

| 时间点 | catalog max | 真正未注册的 unknown probe | 可用 profile |
|---|---:|---:|---|
| 当前基线 | 16 | 17 | 既有 g1–g5 |
| G8-S WP1 注册完成后 | 17 | 18 | 既有 profile + g8s |
| G5H H1 注册完成后 | 18 | 19 | 既有 profile + g8s + g5h |

[设计裁决] H4/WP2 已注册 20（cleanup debt）与 21（`0021_cordis_harness_event_bindings`），因此 unknown probe 为 **22**；19 为 episode snapshot，20 为 cleanup debt writer，21 为 durable Harness event binding；6 始终 deferred；不允许抢占、覆盖或重新解释已发布的 17–21。

| 项目 | 值 |
|---|---|
| Step 18 | `0018_cordis_harness_attempts` |
| domain | `cordis` |
| SQL | `schema_v4_harness.sql` |
| depends_on | `(7, 12, 13, 16, 17)` |
| sparse | true |
| deferred | false |
| g1_required | false |

[设计裁决] Step 17 为 `0017_cordis_durable_run_streams`、domain `cordis`、depends_on `(7, 9, 13)`；Step 18 显式依赖 17。显式依赖理由：7 为 Cordis event/validator/allocator/authority；12 为 V25 settlement projection 接口；13 为 readiness/debt 串行化基础；16 为 G5 association read contract；17 为 G8-S 事务内 writer 与 terminal fence 合同。

| Profile | 精确 required/allowed |
|---|---|
| `g5` | `1–5, 7–16` |
| `g8s` | `1–5, 7–17` |
| `g5h` | `1–5, 7–21` |

[设计裁决] 既有 G1、G2、G3、G4 及其版本化 profile 保持原集合，不能把 H1 的新增版本反向加入 G5。这不是要求 H1 等待 G8-S WP7；H1 的实施前置是 WP0 联合合同闭合，以及 17 的 SQL 契约和 profile 已经稳定安装。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2017-2078`。

[事实] 引擎版本漂移（D-G5H-17）：H0 编制时假设 Wasmtime 44.0.0；当前 `main` 的 `v29/wasm/pgagent_wasm/runtime_manifest.json` 为 **52.0.1**，H2a 的 live C17/Rust/MoonBit 证据均在当前 52.x 上取得。HC 不再把 44 当作现行合同；任何回退必须另开偏差。

### 12.2 Migration 18 允许与禁止

[设计裁决] 允许：1) Additive `CREATE OR REPLACE`：`v29_cordis.event_payload_valid(text,jsonb) → boolean`；2) 新增一个窄 SECURITY DEFINER Harness append 入口：`v29_cordis.harness_event_append(bytea) → bytea`；3) 对上述对象必要且最小的 owner、REVOKE、EXECUTE 权限声明；4) 专属 manifest 和 migration guard 分派。不允许：修改冻结 step 7 SQL 文件及其旧 manifest；修改已发布 step 17 的字节与 digest；修改 G5 executor、trust chain、receipt 或 association grant；创建独立 attempt authoritative table；创建新 event allocator 或 stream offset authority；向 Harness 开放任意 event INSERT；创建通用 debt、effect、pin 或 readiness DML API；扩展 arbitrary inverse descriptor；在 18 中夹带未裁决的 episode snapshot schema。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2080-2103`。

[设计裁决] Validator replacement 的强制后置条件：函数名、参数、返回类型与既有接口一致；保留既有所有 event kind 的语义；保留既有 `receipt` 行为，不借此扩大 Harness 权限；新增且仅新增七种 Harness event 的严密形状校验；保持未知 kind `ELSE false`；兼容 WP1 之后的有效 predecessor definition；不改变 legacy `advance` 能接受的业务 outcome 或新增对调用者可控的任意 Harness event 注入面。`event_payload_valid` 只是 payload 形状验证，不应承担 principal、claim、状态迁移和历史关联授权。因为现有 `validate_delta` 会调用该函数，H1 必须验证 replacement 不会意外让 legacy `advance` 路径接受调用方构造的 Harness event；若存在绕过窄 writer 的路径，立即停止 H1，不得继续扩大 validator 接受面。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2105-2121`、`v29/cordis/schema_v2.sql:852-953`、`v29/cordis/schema_v2.sql:3170-3190`。

[设计裁决] H1 实施扩展（D-G5H-15）：除 `event_payload_valid` replacement 与 `harness_event_append(bytea)` 外，18 还包含只读 `harness_attempt_fold(uuid) → jsonb`；17 增加受控 `run_stream_project_entry(bytea) → bytea`，供 18 以同一 `global_seq` 投影 entry（D-G5H-13 方案 2）。两者都必须进入各自 guard manifest；17 的 advisory 白名单不因该函数放宽，18 的 advisory 仅允许 `harness_event_append` 内一次且在行锁前。

**H1 实际函数清单：**

| Step | 函数 | 类型 |
|---|---|---|
| 17 | `run_stream_closed_payload_valid(jsonb)`、`run_stream_is_sealed(uuid)`、`seal_run_stream(uuid)`、`run_stream_append(bytea)`、`run_stream_project_entry(bytea)` | 5 个 |
| 18 | `event_payload_valid(text,jsonb)` replacement、`harness_event_append(bytea)`、`harness_attempt_fold(uuid)` | 3 个 |

依据：`v29/cordis/stream_ddl_manifest.json`、`v29/cordis/harness_ddl_manifest.json`、commit `b7b138b6`。

### 12.3 窄 SECURITY DEFINER writer

| 属性 | 目标 |
|---|---|
| owner | `v29_cordis_executor` |
| search_path | 固定 `pg_catalog, v29_cordis, pg_temp` |
| 参数 | 一个版本化、规范化的 closed request bytea |
| 返回 | 规范化 append disposition 和事实引用 |
| PUBLIC | 无 EXECUTE |
| 业务写入口 | 限已有授权 runtime writer 范围 |
| loader/readonly/guest | 不因新增入口获得 Harness append 权 |
| DML | 调用者不获得 events、stream、effect、debt 表直接写权限 |

[设计裁决] 内部 append request 与 Harness guest envelope 是不同合同。其逻辑闭集包括：

| 字段 | 类型 | 必填 | 条件 | 禁止 |
|---|---|---|---|---|
| `v` | uint | 是 | 固定版本 | 其他值 |
| `operation` | text | 是 | 闭集 `append / audit`；writer 必须自行判定调用者与事实是否允许对应操作 | guest 任意选择、绕过权限 |
| `effect_id` | UUID | 是 | 目标 effect | 缺省 |
| `harness_attempt_id` | UUID | 是 | 目标 attempt | 缺省 |
| `expected_entity_seq` | `Uint53` | 是 | 新写入的前序期望 | 预占、跳号 |
| `event_kind` | text | 是 | 七种之一 | 其他 kind |
| `payload` | canonical JSON object | 是 | 阶段 payload | 原始 input/output/snapshot/secret |
| `binding_digest` | `DigestHex` | 是 | Host 冻结归因摘要 | 缺省 |
| 原 claim 引用 | authority ref | 条件 | 普通 append 必填 | 审计操作使用伪造 claim |
| 历史证据引用 | authority ref | 条件 | 审计操作必填 | 普通 append 使用 |

[设计裁决] 禁止调用者提供：新 `global_seq`；`event_id`；任意 `entity_type`；自选 producer；任意 SQL、目标 schema/table；绕过 terminal 的标志；可信的自报 principal。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2123-2164`。

### 12.4 专属 guard、共享文件与兼容

[设计裁决] 未来路径为 `v29/cordis/harness_ddl_manifest.json`，必须包含：schema ID `v29-g5h-harness-ddl-manifest-v1`；version 18；step name；完整 depends_on；exact SQL byte count；exact SQL SHA-256；predecessor validator 身份与预期 definition digest；新增/替换函数完整 signature inventory；owner；固定 search_path；SECURITY DEFINER 属性；EXECUTE grants 与 PUBLIC revoke；禁止的直接表写与未声明对象；明确的 replacement allowlist。guard 必须针对 18 无条件分派；即使恶意或错误版本删除全部函数，也不能落入 non-function exemption。当前 `_apply_one_step()` 对 13、14、15 已有专属无条件 guard；未特判的后续 function-bearing step 可能进入 G2 fallback。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2166-2197`、`v29/migrations.py:2074-2135`。

| 路径 | WP1 责任 | H1 责任 |
|---|---|---|
| `v29/migrations.py` | 注册 17、g8s、guard、probe 18 | 注册 18、g5h、guard、probe 19 |
| `v29/cordis/migrations.py` | Cordis registrar 17 | Cordis registrar 18 |
| `v29/tests/test_contracts.py` | current/probe 更新至 17/18 | 更新至 18/19 |
| `v29/tests/test_g5_registry.py` | 17 真实、18 未注册 | 18 真实、19 未注册 |
| `v29/tests/test_g5_executor_registry.py` | 静态/live probe 协调 | 同步至 19 |
| `v29/tests/test_g3_registry_catalog.py` | 验证无错误 unknown token | 复验，必要改动须另获路径许可 |
| `v29/README.md` | g8s 入口与历史边界 | g5h 入口与历史边界 |

[设计裁决] WP1 与 H1 不得同时编辑上述共享文件，必须串行协调；`fv2_final_migration_revalidation_harness.py` 的动态 max+1 逻辑应先验证，无需预设修改。迁移兼容要求：在干净 scratch 中从 frozen profile 安装；现有 G5 profile 的版本、旧 SQL 与 manifest digest 保持不变；17 单独安装不得依赖 18；18 缺少已声明的 17 时必须 fail closed；18 replacement 必须验证正确的 predecessor；新 reader/writer 必须保留既有 event kind 的解释；未支持 Harness 的旧 reader 不得将新 kind 解释为其他业务事实；不通过旧 profile 对更高版本数据库实施强制降级；不做 destructive down migration；禁用新功能时保留已提交事件、receipt、stream 与 debt；禁止自动重新派发未判明的工作；重新启用前必须校验 schema/profile、producer 水位、terminal fence 与恢复世代。发生 implementation defect 时采用新的 additive 修复步骤，不修改已发布的 17/18 字节。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2199-2221`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2637-2653`。

[待验证] H1 必须核验现有角色继承、执行权与 security-definer 实际归属，特别是 event writer 是否能通过受控接口核验 receipt，而无需获得 G5 表的额外写权；无法闭合时提交权限前置需求，不隐式扩大 grant。H1 必须证明 18 专属 guard 无条件分派、legacy 注入拒绝、ACL、owner、search_path 与函数 inventory。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2164`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2191`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2354-2368`。

## 13. S1–S4 准入与 MoonBit 处置

### 13.1 语言等级与 S1 资源

| 等级 | 执行形态 | 首版语言 | 必须证明 | 后续写域与证据 |
|---|---|---|---|---|
| S1 | 小 wasm in-backend | C17、Rust、MoonBit（条件） | zero-import、同步、G5 全限额、fresh Store/Instance、两轮 clean build、Wasmtime 44、真实 G5、同一 Harness 正负例与 crash 语义 | H2/H3 runtime 与独立测试；guest 工件路径需单独获批；build/receipt/vector/crash evidence |
| S2 | 大 wasm in-backend | 无 | 新 resource class、内存、冷启动、超时、恢复、权限、成本边界 | 单独设计与准入 gate；不改 S1 ceiling |
| S3 | V25 one-shot process | Python 或 Node 作为 H4 单一候选；JS/TS、Erlang 后续逐个准入 | 身份、exact wire、可信启动、timeout、cancel、crash、unknown/reconcile、cleanup、零自动重试 | `harness_process.py`、process gate、真实 native owner evidence |
| S4 | 外部认证 Host | 例如 Erlang/OTP + erlang_wasm | 认证、授权、身份来源、幂等、断连恢复、历史读取隔离 | 单独项目、独立威胁模型与端口合同 |

[设计裁决] S4 是 Cordis 客户端/外部 Host，不是声明 Erlang 已经成为 S1 wasm guest。S3 不宣称对子进程执行后的网络、文件和后续 exec 实现了逐项隔离；若部署要求这些保障，必须另行证明，否则该 profile 禁止启用。

| 检查 | 等级 | 门槛 |
|---|---|---|
| component size | hard | ≤65,536 B |
| linear memory | hard | ≤16,777,216 B |
| table | hard | ≤1,024 |
| input/output/serialization | hard | 各层适用上限 ≤1,048,576 B |
| fuel | hard | ≤1,000,000,000 |
| depth | hard | 1 |
| imports | hard | 0 |
| guest async / WASI | hard | 不启用 |
| fresh Store/Instance | hard | 每次调用隔离 |
| build reproducibility | hard | 两轮独立 clean build，关键 digest 一致 |
| epoch interruption | coarse | 不宣称 hard wall-clock deadline |
| mid-compile interruption | coarse | 不承诺硬中断 |
| RSS / native heap | observed | 仅记录，不能作为 guest memory 上限证据 |

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2225-2264`、`docs/reviews/v29-g5-conformance-matrix.md:76-103`。

### 13.2 MoonBit 处置

[设计裁决] 2026-12-27 用户裁决：**S1 = C17 + Rust + MoonBit**，MoonBit 为**条件准入**的第三门语言。依据：H5 历史 NO-GO（同实例 OOB）→ H5b 修复 allocator 与 `cabi_post_step` 后条件 GO（`docs/reviews/v29-h5b-moonbit-report.md`）→ H5c 落地 `v29/wasm/languages/moonbit/**`，`build.sh` 退出 0、两轮 digest 一致、C1/C2 破坏性校验均 fail-closed（`docs/reviews/v29-h5c-moonbit-landing-report.md`）。条件：补丁模板与 `patches/0001-cabi-allocator.patch` 必须随语言目录固化；MoonBit 或上游升级后必须重跑 M4b/M5/M7；无条件 fresh-instance 成功不得替代同实例证明。`D-G5H-01` 按用户裁决记为 resolved（条件），`D-G5H-10` 关闭。

[直接观察] H5 报告（HEAD）结论为 NO-GO，作为历史记录保留；H5b 修复 allocator 与 `cabi_post_step` 后条件 GO（`D-G5H-01`），H5c 已落地语言目录；2026-12-27 用户裁决接受该证据链，`D-G5H-10` 关闭。必须保留：H5 M4 的失败位置与性质；M1/M2/M3/M5/M6/M7/M8 的历史结果与总体 NO-GO 的区别；不修改 H5 既有 evidence；不通过 JS 后端或提高限额绕过失败；MoonBit 或上游升级后必须重跑 M4b/M5/M7。依据：`docs/reviews/v29-h5-moonbit-report.md:3-11`、`docs/reviews/v29-h5b-moonbit-report.md:1-115`、`docs/reviews/v29-h5c-moonbit-landing-report.md:1-10`、`docs/reviews/v29-g5h-deviation-ledger.md:20,34`。

[设计裁决] 重新准入的最低条件：1) 独立 lane 复现并定位问题；2) 修复 canonical ABI 内存回收/复用；3) 重跑 H5 M4、M5、M7；4) 满足 H5b 追加的 repeat、clean build 和跨语言一致性要求；5) 在独立报告中形成重新准入建议；6) 经独立裁决后再修改 HC 语言集合与 HL 状态。若使用 1 MiB 原始输入进行同实例 memory stress，必须将其与可通过 G5 外层 envelope 和 output cap 的正式向量分开；诊断用超输出 case 不能充当 S1 端到端成功证据。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2272-2300`。

### 13.3 S3/S4 边界与证据责任

[设计裁决] S3 首发只支持 `v25-process-invoke-v1` one-shot；不新增 V25 顶层字段；不把 Harness CBOR 裸字节帧交给 process；不把 reservation 当跨 attempt 去重键；不把任意 stdout 当 response。S3 的 `args.input` 映射、二进制 state 表示、结果归一化与真实 owner→process round trip 由 H4 冻结；没有获准映射的 profile 必须拒绝。S4 作为外部认证 Host 另立项目、独立威胁模型与端口合同，不在本 H0 实施。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1023-1046`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:575-608`。

[设计裁决] 证据责任：H1 负责 migration 18、profile、guard、allocator、validator、attempt gate、legacy 注入拒绝；H2 负责 C17/Rust 双语言 codec、真实 G5、业务 settlement、ENV 系列、crash 语义；H3 负责四 kind 完整验证、snapshot CAS、observe、inverse/teardown、debt/barrier；H4 负责 S3 process profile、真实 V25 owner、timeout/cancel/crash/unknown/reconcile、零自动重试；G8-S WP0/WP1/WP2 负责联合接口、migration 17、stream append/terminal/cursor/retention；H0 文档只负责合同与追踪，不运行机器验证。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3240-3383`。

[设计裁决] 不得声称 G5H 是 gate PASS，不得声称多语言 harness 已实现或等价；不得声称 MoonBit 已无条件准入或已完成 H2/H3 机器验证；不得声称 G6/G7 完成，不得声称 production activation 已启用，不得声称 S2/S4 可用；不得声称 G5 receipt 能证明幂等、Cordis 结算或跨语言归因。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2225-2300`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3424-3432`。

## 14. 与 G8-S 的接口引用与版本治理

[设计裁决] 联合接口的完整 producer、cursor、terminal、seal、retention 规范由 HA 维护：`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md`。HC 只引用 HA，不重复维护第二份完整规范。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1679-1707`。

| 主题 | 规范来源 | HC 的处理 | HA/G8-S 的处理 |
|---|---|---|---|
| 4 request kind / 7 event kind / 6 stream kind | HC + HA | 冻结数量、名称、七事件状态机 | HA 冻结映射、schema ID、validator 归属 |
| `entity_seq` 连续语义 | HC | 冻结连续序号、阶段目录、fold | HA 只消费 event 事实 |
| `producer_seq` 与 `entity_seq` | HA | 不冻结二者恒等；只登记边界 | HA 冻结独立 producer 水位与排除项 |
| stream_id / producer identity | HA | 不接受 guest 自报 | HA 冻结 `control:<run_id>`、`harness:<attempt_id>` |
| dedupe / gap / ACK loss / new attempt | HA | 只保留 attempt 身份与授权约束 | HA 冻结去重键、重读、new attempt 关联 |
| 单 allocator / 事务组合 / 锁序 | HA + WP0 | 只禁止 G5H 直接写 stream 表 | HA 冻结内部 append、锁序与 WP0 审计 |
| terminal 集合 / seal | HA | 只冻结“unknown 不是 run terminal” | HA 冻结四个 terminal 与 seal marker |
| events-only late audit | HC + HA | 冻结 audit_only 语义与不覆盖 unknown | HA 冻结普通 append 拒绝与受控审计路径 |
| cursor / historical run / retention | HA | 不另建 cursor；不混用 G4 session cursor | HA 冻结 `v29-stream-cursor/v1`、历史 run、retention（retention INCOMPLETE） |
| migration 17/18/19 与 profile | HC + HA | 冻结 17→18→19→20→21 与 `g5h = 1–5, 7–21` | HA 冻结 WP1/WP2 同步条款 |
| 无 run 的合法 closing | HC + HA | 冻结 events-only、不伪造 run | HA 冻结不创建 entry/producer/cursor |
| 联合正负例与消费者责任 | HA/HM | 只索引 ENV 与状态机负例 | HA 冻结 STR 联合向量 |

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1681-1807`、`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md:29-44`。

[设计裁决] HC 对联合接口的固定边界：G5H 定义七个 Harness event 的业务语义、关联身份及阶段 validator；G8-S 定义六个 stream kind 的 registry binding、producer CAS、entry、cursor 与 seal；正常写入通过 migration 17 提供的内部事务型 stream append 能力完成，migration 18 的窄 Harness writer 负责验证 Harness 调用合法性，再委托该内部能力完成有投影的 append；G8-S 不重新解释业务 settlement，G5H 不直接写 `run_stream_entries`，guest 不直接接触 stream writer；有投影的 Harness 事件只使用一个 allocator 序号、一个 authoritative event 和一条对应 entry，不得同时写 `harness.*` event 与 `run_stream_chunk` 包装 event；无 run 的合法 lifecycle 操作允许写 Cordis events，但不创建虚构 run、stream entry 或 producer 水位，不进入 run cursor；`unknown` 不触发 run seal，`blocked_unknown` 不触发 seal，`audit_only=true` 即使 stream 尚未 seal 也走 events-only；`producer_seq` 与 `entity_seq` 不冻结恒等，`audit_only`、sealed 后审计、无 run attempt、未形成合法 Harness 事件的 observe 不推进 producer 水位。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1687-1922`。

[设计裁决] 版本治理：Envelope 版本为 `v29-harness-envelope-v1`，新增字段、改变闭集或改变语义必须定义新版本；Event kind 的扩展必须通过新的 validator 版本与 migration，不得静默放宽 `event_payload_valid` 的未知 kind `ELSE false`；Stream kind / schema_id / validator_version 的扩展由 HA 的 registry 版本治理，G8-S WP0/WP1/WP2 必须同步；Migration 18 依赖 17，17 可独立安装，18 缺少 17 必须 fail closed，17/18 已发布字节不可修改，implementation defect 使用新的 additive 修复步骤；19 已注册为 episode snapshot；unknown probe 为 20；任何联合接口变更都必须同时更新 HC/HA/HM/HL 的交叉引用与版本说明，不得只改一侧。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1956-2013`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2017-2078`。

[待验证] 当前提供的上下文没有完整 R1–R5 的逐类定义。HA 必须将其标为 WP0 的明确前置项：按正式 retention 文档确定真实 class ID、最短保留窗口及恢复引用规则；无法确认时禁止启用 Harness stream retention 删除；联合 retention 条款不得标记为 FROZEN。WP0 必须对 G2 `advance`、G4 barrier、G4R readiness/debt、G8-S terminal trigger 和 G5H writer 的完整锁图进行交叉审计；无法证明 seal 与 append 串行化时必须停止。HA 自述 retention、锁图、validator/ACL/legacy 注入、terminal trigger 与 barrier 原子性、17/18 实际注册、联合 profile 跨阶段向量、HC/HA 最终交叉校对、§13.4 路径裁决为 INCOMPLETE。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1948-1952`、`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md:577-607`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1839-1841`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2676-2713`。

## 15. 正负例索引与后续阶段责任

### 15.1 ENV-01–ENV-30

| ID | 负例 | 预期 | Owner |
|---|---|---|---|
| ENV-01 | 空文档、截断 CBOR | `malformed_cbor` | H2 |
| ENV-02 | 顶层或嵌套重复键 | `duplicate_key` | H2 |
| ENV-03 | 非最短整数或长度编码 | `noncanonical_cbor` | H2 |
| ENV-04 | 非 canonical key order | `noncanonical_cbor` | H2 |
| ENV-05 | indefinite-length item | `noncanonical_cbor` | H2 |
| ENV-06 | trailing bytes | `trailing_bytes` | H2 |
| ENV-07 | 非法 UTF-8、非法 CBOR item | `malformed_cbor` | H2 |
| ENV-08 | 顶层或嵌套未知字段 | `unknown_field` | H2 |
| ENV-09 | 缺少必需字段 | `missing_field` | H2 |
| ENV-10 | uint 被 bool、string、negative 替代 | `invalid_type` | H2 |
| ENV-11 | `v=0/2`，或 output schema 不支持 | `unsupported_version` | H2 |
| ENV-12 | 未知 kind、kind 大小写变化 | `invalid_kind` | H2 |
| ENV-13 | op 与 kind/descriptor 不匹配 | `operation_not_allowed` | H2 |
| ENV-14 | 错误 UUID、错误 digest、非规范文本 | `invalid_value` | H2 |
| ENV-15 | `run_id/generation` 单独存在 | `invalid_value` | H2 |
| ENV-16 | `fence > attempt`、attempt=0 | `invalid_value` | H2 |
| ENV-17 | 文档 1 MiB+1、深度 33、节点 65,537 | 对应资源拒绝 | H2 |
| ENV-18 | 内层合法但 native 外层超限 | Host 拒绝，零 guest 调用 | H2 |
| ENV-19 | state 65,537 B 或超过冻结预算 | `state_too_large` 或预算拒绝 | H2 |
| ENV-20 | budget 未知键、字段缺失、超过上限 | schema 或预算拒绝 | H2 |
| ENV-21 | `ok` 缺 output，或 `error` 携带 output | `invalid_response` | H2 |
| ENV-22 | 非成功响应携带 state | `invalid_response` | H2 |
| ENV-23 | observe 返回 state 或 inverse_hint | `invalid_response` | H2 |
| ENV-24 | 未知 guest error.code | `invalid_response` | H2 |
| ENV-25 | 非法 inverse_hint、额外目标参数 | `invalid_inverse_hint` | H2 |
| ENV-26 | guest 注入 principal、permit、producer 或 offset | `unknown_field` | H2 |
| ENV-27 | G5 native envelope 被误送给 Harness decoder | 拒绝 | H2 |
| ENV-28 | Harness envelope 被误送给 G5 native decoder | 保留原 G5 拒绝 | H2 |
| ENV-29 | 伪造但格式正确的 effect/run/pin 组合 | `association_unverified` | H2 |
| ENV-30 | 业务 output 无法满足冻结 tool/listener schema | `output_schema_mismatch` | H2 |

[设计裁决] 每个资源负例配套 `limit-1 / limit / limit+1` 正负控制；若其他外层限制先触发，必须单独记录触发层，不能把 unreachable case 记作 PASS。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:1048-1085`。

### 15.2 其他矩阵行族

| 行族 | 至少覆盖 | Owner |
|---|---|---|
| `AUTH-*` | principal、request replay/conflict、跨身份拼接、冻结 pin 和 stale | H1/H2 |
| `DIG-*` | 各 digest 域、canonical bytes、异域替换拒绝 | H1/H2 |
| `ATT-*` | 七阶段、三个执行分支、observe 零执行授权 | H1/H3 |
| `IDEM-*` | 同授权不同 UUID、重复事件、不同 payload、跳号、过期 token | H1 |
| `CR-*` | CR-01–CR-14 全部崩溃窗口 | H1–H4 |
| `MIG-*` | 17→18→19、profile 闭包、legacy 不变 | H1 |
| `GRD-*` | digest、函数 inventory、owner、ACL、search_path、legacy 注入拒绝 | H1 |
| `STR-*` | 七对六、producer、dedupe、terminal、late audit、cursor | H1/G8-S |
| `G5-*` | 两层 envelope、zero-import、receipt、错误掩码、rollback | H2 |
| `LANG-*` | C17/Rust 双语言一致性及资源等级 | H2/H3 |
| `CAS-*` | 首写、空 bytes、并发、stale、rollback、revision 溢出 | H3 |
| `OBS-*` | 只读授权、无 SQL、观察不产生 permit | H3 |
| `INV-*` | 两种 closed-op、非法 descriptor、逆序、pin、child tombstone、失败入债 | H3 |
| `TD-*` | teardown-safe、冻结 pin、cleanup debt 和重复清理 | H3 |
| `DEBT-*` | unknown、accepted_unknown、resolution、终态不可改写 | H1/H3 |
| `BAR-*` | 六阶段不变、ready 与 successor 的锁内重验 | H3 |
| `PROC-*` | V25 framing、一次动作、ACK loss、restore、cleanup | H4 |
| `BOUND-*` | G0 路径登记、S2/S4 deferred、G6/G7 非目标、无 activation | H0 文档边界 |

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2354-2376`。

### 15.3 T1 H-01–H-14 与 T6 S1–S9 追踪

| T1 最小语义 | 矩阵行族 | T6 反例 | 必须观察到的正确行为 |
|---|---|---|---|
| H-01 认证与幂等 | AUTH、IDEM | S1 provider 换代后重新解析 latest | 拒绝替换冻结 pin |
| H-02 持久归因 | AUTH、ATT、DIG | S2 缺 inverse 账本 | 不允许伪造 close |
| H-03 只读发现与写时重验 | OBS、AUTH | S3 timeout 被当作 failure 自动 retry | unknown/debt，零重新执行 |
| H-04 冻结依赖与能力 | AUTH、G5 | S4 旧 worker 用 effect_id 结算新 attempt | stale 零写 |
| H-05 Contribution/inverse | INV | S5 guest 伪造 principal | 权限拒绝 |
| H-06 Claim 与一次性 attempt | ATT、IDEM | S6 两个 query reader 同时执行 | 只有一次合法 claim |
| H-07 Terminal/unknown | ATT、DEBT | S7 外部 IO 与父事务 rollback | 独立 obligation 可恢复 |
| H-08 Event/cursor | STR | S8 合法独立 ID 被拼接 | 联合身份验证拒绝 |
| H-09 Pin-aware teardown/inverse | TD、INV | S9 缺 generation 或提前 successor | stale 或 barrier blocked |
| H-10 Debt 不改结局 | DEBT、BAR | — | — |
| H-11 分域 generation/CAS | CAS、AUTH | — | — |
| H-12 Terminal barrier/successor | BAR | — | — |
| H-13 外部 IO 边界 | PROC、CR | — | — |
| H-14 权威写者分离 | GRD、MIG、AUTH | — | — |

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2378-2411`、`docs/reviews/v29-cordis-harness-research/t1-cordis-semantics.md:38-55`、`docs/reviews/v29-cordis-harness-research/t6-counterexamples-gaps.md:27-159`。

### 15.4 状态纪律与责任

[设计裁决] H0 的所有新增机器行必须为 `PENDING`；不得把预期值当 observed result；不得从 G5 旧结果推导新的 G5H PASS。H5 的历史 M4 FAIL、G5 的历史执行证据只能放在独立历史输入区，不能污染 G5H 当前 gate 状态。HM 必须为每个 MUST 类规则至少提供一行追踪；多个独立拒绝原因应拆行，不能只写“覆盖异常情况”。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2332-2352`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2305-2330`。

[设计裁决] 后续责任：H1 负责 migration 18、profile、guard、allocator、attempt gate，退出条件为 `g5h` 精确安装 1–5、7–21、17/18/19/20/21 串行、legacy 不变；H2 负责 C17/Rust HarnessGateway over G5，退出条件为双语言 codec、真实 G5、联合身份、receipt 关联、ENV 全量、无第二次 settlement；H3 负责 snapshot CAS、observe、inverse、teardown，退出条件为四 kind 正负例、CAS、closed-op、pin、debt、barrier；H4 负责 S3 process，退出条件为真实 V25 owner、one-shot、timeout/cancel/crash、unknown/reconcile、cleanup、零自动重试；G8-S WP0/WP1/WP2 负责联合接口、migration 17、append writer、映射、producer、dedupe、terminal、late audit、cursor、retention。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3240-3383`。

## 16. Future write-boundary appendix 与 STOP 条件

### 16.1 后续路径登记

[设计裁决] 以下只是后续 Create/Modify 路径登记，不是 §13.4 授权，不是 G0 freeze 修订，不是 H0 写域扩张。H0 不编辑这些路径；H1/H2/H3/H4 必须先取得逐路径裁决。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2590-2629`。

| 阶段 | 路径 | 类型 | 登记理由 |
|---|---|---|---|
| H1 | `v29/cordis/schema_v4_harness.sql` | New | migration 18 |
| H1 | `v29/cordis/harness_ddl_manifest.json` | New | 专属 guard |
| H1 | `v29/runtime/harness_attempts.py` | New | attempt 协调与恢复 |
| H1 | `v29/tests/test_g5h_registry.py` | New | profile、allocator、guard、权限与 attempt gate |
| H1 | `v29/cordis/migrations.py` | Modify | Cordis registrar |
| H1 | `v29/migrations.py` | Modify | catalog、profile、guard、accept、probe |
| H1 | `v29/tests/test_contracts.py` | Modify | current/probe |
| H1 | `v29/tests/test_g5_registry.py` | Modify | 既有 profile 与新 probe |
| H1 | `v29/tests/test_g5_executor_registry.py` | Modify | static/live probe |
| H2 | `v29/runtime/harness_protocol.py` | New | codec 与 closed schemas |
| H2 | `v29/runtime/harness_gateway.py` | New | ProviderGateway adapter |
| H2 | `v29/tests/test_cordis_harness.py` | New | 双语言、真实 G5、业务 settlement |
| H3 | `v29/runtime/harness_attempts.py` | Modify | CAS 与 closing recovery |
| H3 | `v29/runtime/harness_protocol.py` | Modify | 四 kind 完整验证 |
| H3 | `v29/runtime/harness_gateway.py` | Modify | observe/inverse/teardown |
| H3 | `v29/tests/test_cordis_harness_inverse.py` | New | inverse、pin、debt、teardown |
| H4 | `v29/runtime/harness_process.py` | New | V25 process bridge |
| H4 | `v29/tests/test_cordis_harness_process.py` | New | process conformance |
| 后续 | `v29/README.md` | Modify | 通过实际验证后的使用与历史说明 |

[设计裁决] 以下情况不得预先猜测路径并自动扩权：需要新增正式 guest fixture 或构建脚本；需要修改 `RuntimeWorker`、DriverPort 或现有 SQL writer；需要新增 episode snapshot migration；需要新增 inverse descriptor migration；需要新增 G5 receipt 受控读取端口；需要修改 G8-S 已发布 SQL。必须先进入后续变更申请，完成逐路径裁决。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2616-2625`。

### 16.2 关键风险

| ID | 风险 | 后果 | 处置 |
|---|---|---|---|
| R01 | 误把 G5 receipt 当结算 | 重复动作或错误归因 | Host 联合绑定、execution-only evidence |
| R02 | 同一 claim 创建两个 attempt | 双重执行 | 权威锁内查找 prepared |
| R03 | `entity_seq` 被当成阶段号 | 非法跳号或晚到覆盖 | 连续序号、显式 fold |
| R04 | replacement 扩大 legacy 写权 | 绕过窄 append | H1 legacy injection negatives |
| R05 | stream 与 event 分开提交 | 控制事实断裂 | 同事务写入 |
| R06 | terminal 与 append 锁序错误 | post-seal entry 或死锁 | WP0 锁图审计与双顺序并发测试 |
| R07 | `executor_unwired` 被过度解释 | 错误 not_sent 或错误重试 | 保留公开拒绝分类 |
| R08 | 依赖不存在的 G4→V25 通用桥 | 虚假 process 闭环 | H4 真实 native owner 验证 |
| R09 | CAS 结果与 settlement 不原子 | 丢状态、错误成功 | H2/H3 共事务门槛 |
| R10 | inverse 缺原身份 | 新 episode 资源被错误释放 | closed-op + authority postcondition |
| R11 | restore 后缺行当作未发送 | 重复外部动作 | restore epoch quarantine |
| R12 | producer 去重过早过期 | ACK loss 生成新事件 | retention 覆盖允许的 replay 窗口 |
| R13 | 17、18 并行改 registry | catalog 冲突 | 串行写共享文件 |
| R14 | H5b 工作覆盖现有 ledger | 历史 NO-GO 丢失 | HL 单写者，重新读取后合并 |
| R15 | 文档冻结被宣传为 gate PASS | 证据失真 | 独立 Doc/Machine 状态 |
| R16 | §13.4 写域未登记 | 后续实施越权 | 停止相关生产写入，先走路径裁决 |

依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2655-2675`。

### 16.3 STOP 条件与非授权声明

[设计裁决] H0 必须停止完整冻结声明的情况：基线与已提供证据无法对应且无法说明偏移来源；四份文档之外出现必须修改的文件才能完成当前文档任务；HC 与 HA 对 event、terminal 或 allocator 产生互斥定义；同一字段仍有两个不同权威来源；同一个错误既被映射为 `known_not_sent` 又被映射为普通 failure；事件合法转移图无法覆盖某个必须支持的 operation；需要使用无法验证的伪造 claim、principal、step ID 或 producer；G8-S WP0 未能明确 retention class、validator 归属或必要的内部 append 接口；仍有关键负例没有后续 owner 或验证路径；需要修改 G0 freeze 才能继续当前实际写入；发生与 H5b 并行修改同一 ledger 的不可安全合并冲突。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2676-2694`。

[设计裁决] 后续实施必须停止的情况：需要编辑任何已发布的 frozen SQL 或 manifest；17/18 已被其他工作流占用；无法通过同一 run 锁证明 seal 与 append 串行化；需要第二套 event/offset/receipt authority；无法保证普通 event 与 entry 的原子提交；无法证明重复授权只产生一次新执行；新增 validator 使 legacy 调用者可以注入 Harness event；无法建立可信的 claim、pin、artifact 和 receipt 联合身份；S1 正常实现要求放宽 G5 上限或开放 host import；外部执行要求持有打开的 PG 事务；需要自动重发 `send_uncertain`；H3 snapshot CAS 或 inverse 后置条件无法与 writer 原子组合；需要把未满足 H5b/H5c 条件的 MoonBit 版本当作已准入 S1 才能完成首版。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2696-2711`。

[设计裁决] §16 的路径登记不等于主设计 §13.4 的 Create/Modify 授权，也不等于 G0 freeze 调整。任何未来生产写入仍需按主设计 §13.4 逐路径登记和裁决；H1/H2/H3/H4 不得以本文件为据直接修改共享文件、G5 native、G8-S 已发布 SQL 或 episode/inverse 扩展 schema。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2627-2629`、`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`。

## 本文件状态

[设计裁决] 下表为 HC 章节级文档状态；`FROZEN` 只表示本文件内逐字段/逐行为定界完成，不表示实现、migration、gate、生产或跨文档一致性已经完成。跨文档一致性待 H0-50/H0-80；若 HA、HM 或 HL 发现冲突，相关章节降级为 `INCOMPLETE`，不以本表覆盖审查结果。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:2332-2352`、`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3449-3495`。

| 章节 | 状态 | 原因 |
|---|---|---|
| §1 Status、基线、范围、非目标 | FROZEN | 范围、非目标、权威优先级与禁止项已定界；基线观察按计划基线与编写时 HEAD 分列 |
| §2 术语、证据等级、规范词 | FROZEN | 术语、四类证据、规范词与闭集规则已定界 |
| §3 Authority matrix 与信任边界 | FROZEN | 权威、Host 边界、联合验证与组件职责已定界 |
| §4 四层协议与 S1 数据流 | FROZEN | 四层协议、嵌套关系、S1/S3 数据流与层间不变量已定界 |
| §5 Envelope 逐字段闭集 | FROZEN | request/response 全字段、条件、标量、验证顺序已定界 |
| §6 CBOR/canonical/digest | FROZEN | CBOR profile、canonical JSON、digest 域与 binding 对象已定界 |
| §7 错误码与四标签映射 | FROZEN | 四层错误码闭集、disposition 映射与特殊情况已定界 |
| §8 Attempt/七事件/迁移/fold | FROZEN | attempt 身份、payload 闭集、四图、终态、迟到审计与 fold 已定界 |
| §9 Append/replay/conflict/stale/CR | FROZEN | append 结果、判定顺序、语义槽位、事务边界与 CR-01–CR-14 已定界 |
| §10 Episode snapshot/CAS/observe | FROZEN | 逻辑状态、CAS、observe 边界已定界；既有持久化承载由 H3 验证（不改变逻辑合同） |
| §11 Inverse/teardown/pin/debt/barrier | FROZEN | closed-op 首版范围、顺序、pin、debt 与六阶段 barrier 已定界 |
| §12 Migration 18/profile/guard | FROZEN | 18 范围、17→18→19、profile 闭包、validator/writer/guard 已定界；机器证据 PENDING |
| §13 S1–S4 准入与 MoonBit | FROZEN | S1=C17+Rust+MoonBit（MoonBit 条件准入）；S3/S4 边界已定界，证据 PENDING |
| §14 G8-S 接口引用与版本治理 | INCOMPLETE | 规范引用边界已写明，但 HA 的 retention class、mixed writer 锁图、validator/ACL/legacy 注入、terminal trigger/barrier 原子性、17/18 实际注册、联合 profile 跨阶段向量与 HC/HA 最终校对仍未闭合；见 HA 文末 INCOMPLETE 项 |
| §15 正负例索引与责任 | FROZEN | ENV-01–ENV-30、行族、T1/T6 追踪与 owner 已定界；全部机器状态 PENDING |
| §16 Future write-boundary appendix 与 STOP | DOCUMENTED | 只登记后续 Create/Modify 路径与 STOP 条件，不构成 §13.4 授权、G0 freeze 调整或实施许可 |

[设计裁决] 统计：FROZEN 14 章；DOCUMENTED 1 章（§16）；INCOMPLETE 1 章（§14）。本文件自身状态为 `DOCUMENTED`，不是 H0 整体 `DOCUMENTATION FROZEN`；H0 整体状态取决于 HC/HA/HM/HL 四文件一致性、WP0 前置项闭合与后续机器验证。依据：`docs/plans/v29-g5h-h0-contract-plan-2026-12-27.md:3449-3495`、`docs/designs/v29-g5h-g8s-interface-addendum-2026-12-27.md:577-607`。

[设计裁决] 进入 H1 前仍需完成：HA 的 WP0 前置项闭合；HM/HL 与 HC 的交叉校对；H1 生产路径逐路径裁决；migration 17 已真实注册；H3 snapshot 持久化承载验证；H4 process adapter 与真实 V25 owner 验证。上述均为后续阶段责任，不在本文件内执行。

**结束状态：HC `DOCUMENTED`；无 machine PASS；无 activation；无 owner signoff。**

### 12.4.1 H2b listener 路径（2026-12-27）

[裁决] listener 不新增 writer/migration：claim/settle 走既有 `advance_v2` 的 `listener_call` 语义；`HarnessListenerDriver` 只构造冻结 envelope，`ListenerCoordinator` 只决定五模式的执行顺序。当前有 22 + 26 单元 cases；live claim/settle 仍未构造 fixture（D-G5H-22），H2b 记为 scoped。

### 12.5 H4 进程 transport 边界（2026-12-27）

[裁决] `harness_process.py` 与 `HarnessProcessSession` 实现 frame 协议、timeout、cancel、unknown 与 reconcile；`harness_process_v25.py` 已把 V25 owner outcome 映射回 frame，且 H4-06 已在真实 `NativeOwnerExecute`（disposable PG g3）上跑通 harness frame（2 live cases）。本地 subprocess transport 仍存在，但**只有在显式使用它时才不构成 V25 证据**；V25 路径本身已可复核（D-G5H-20 resolved）。
