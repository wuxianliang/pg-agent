# V29 G6 guest 合同冻结（2026-12-28）

> **Post-decision note (2026-12-28):** 用户已明确选择 B 口径（C17+Rust+MoonBit），D-G6-01 已关闭（R-10，[scope decision](../reviews/v29-g6-scope-decision-2026-12-28.md)）。本文件正文中的 `D-G6-01 OPEN` 等状态保留为冻结合同/G6-1 时点历史；原始 A 口径仍未满足。

**状态：** G6-1-01 设计与文档冻结（合同语义未改）；**G6-1-05 关闭附录（§9）**追加记录 **G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）**。该 PASS 只闭合 G6-1 入口，**不是 G6-S1 PASS**，**不是 G6 PASS**，不是 production activation，也不是冻结 SQL 修改；G6-2/G6-3/G6-4 仍 **DEFERRED**。
**实际基线：** `b1f63b71109324407304b884832416cab2990860`（`main` / `origin/main`）
**R2 接受候选：** `2c56513238eede2561b0c08015cf149c56fcdf2e`
**当前 profile：** `g5h` = `1–5, 7–25`（version 6 deferred），unknown probe **26**；engine Wasmtime **52.0.1**；parser-v2 已关闭（`wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`）。
**G6-1-01 冻结哈希：** 本文件在 G6-1-01 冻结时 sha256 = `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`；§9 只追加状态/证据，不改变合同语义与测试语义，因此当前文件哈希已不同，旧哈希不得用于校验当前文件。
**配套：** [G6 deep plan](../plans/v29-g6-deep-plan-2026-12-28.md)、[G6 baseline audit](../reviews/v29-g6-baseline-audit.md)、[G6 conformance matrix](../reviews/v29-g6-conformance-matrix.md)、[G6 deviation ledger](../reviews/v29-g6-deviation-ledger.md)
**上游合同：** [Cordis Harness v1](v29-cordis-harness-contract-2026-12-26.md)、[主设计](v29-multilang-cordis-agent-2026-12-09.md)、[engine version policy](v29-engine-version-policy-2026-12-27.md)

> 本文件冻结 G6 的 scope 与 `v29-harness-envelope-v1` guest 合同，并记录 G6-1-01 的写域和 gate 状态。它不实现语言树、不生成 vectors、不修改 migration，也不把任何历史 GO/PASS 改写成 G6 结论。G6-1-05 的入口闭合记录只追加在 §9，不重写 §0–§8 的合同语义。

**G6-1 revision 2（2026-12-28，Oracle 修复计划）：** 本文件在用户指令下重新打开 G6-1 的测试语义修订；§4.6 保留为 revision 1 baseline，§4.6.1 追加 revision 2 的 formal-tree probe ops。该修订不改变 canonical envelope 编码、G5 ceilings、冻结 SQL 或历史证据；当前 G6-1/2/3/4 的 gate 状态与 requalification 证据记录在 [G6 conformance matrix](../reviews/v29-g6-conformance-matrix.md) 与 [G6 deviation ledger](../reviews/v29-g6-deviation-ledger.md)。历史冻结哈希仍只用于 revision 1 证据，不得用于校验本 revision 2 文件。

---

## 0. 结论摘要

| 项 | 本文件冻结的结论 |
|---|---|
| G6-1-01 状态 | 文档冻结完成（历史）；G6-1-02..05 已由 G6-1-05 闭合，入口 gate 结果见下行 |
| G6-1 entry gate | **PASS（G6-1 entry closure，2026-12-28）**：deep plan §4.3 谓词 11/11 满足（证据见 §9 与 matrix §4–§5）；只闭合入口，不是 G6-S1/G6 PASS |
| G6-2 / G6-3 / G6-4 | 仍 **DEFERRED**；G6-2 已具备重新准入条件，但本任务未启动 |
| G6 scope | 采用当前 S1 口径 **G6-S1 = C17 + Rust + MoonBit（MoonBit 条件准入）**；JS/TS 走 S3/deferred；原始主设计 C17+Rust+JS/TS 最小集**未满足** |
| G6 PASS 标签 | 任何 G6 PASS 必须标为 **G6-S1**，并同时写明原始最小集未满足；若用户坚持原始最小集，G6 为 **NO-GO / BLOCKED** |
| guest 入口 | `step(input: list<u8>)` 的 `input` 是**完整 canonical `v29-harness-envelope-v1` request CBOR**，不是裸 step bytes |
| 合同分层 | L2 request 作为 L3-W G5 native envelope 的 `input`；guest 只见 `Prepared.input`；G5 public result 是 JSON，Host 先提取 guest output 再解码 L2 response |
| 测试语义 | 冻结一个确定性的 dispatch 推荐语义（消费 `call.input`、返回 canonical S1 业务 JSON）；实现留给 G6-2/G6-3；不把 `preflight-step-v1` 当 G6 语义 |
| live 路径 | 必须用 `RuntimeWorker(harness_opt_in=True)` + T1/T2、`g5h`、真实 PostgreSQL 18.4 与真实 G5；direct `execute_step` 只作辅助诊断 |
| 硬边界 | 不激活 production、不改冻结 SQL、只允许 additive migration、无 WASI/host import/Node/Python sidecar |
| 本任务写域 | 仅本文件、G6 conformance matrix 骨架、G6 deviation ledger 骨架；不写代码、测试、SQL 或 migration |

---

## 1. 基线事实与证据纪律

### 1.1 基线事实

| 项 | 当前值 | 来源 |
|---|---|---|
| G6 基线 HEAD | `b1f63b71109324407304b884832416cab2990860` | 任务基线；`main` / `origin/main` 同点 |
| G6-1 代码头 | `da4ca258`（parser-v2）+ `d7061ed9`（packaging）+ G6-1-05 doc/test-fix commit（parent `d7061ed9`，哈希写入时未生成） | `git log`；§9 |
| R2 接受候选 | `2c56513238eede2561b0c08015cf149c56fcdf2e` | [R2 conformance](../reviews/v29-g5h-r2-conformance.md)、[R2 pass evidence](../reviews/v29-g5h-r2-pass-evidence.md) |
| `g5h` profile | `1,2,3,4,5,7..25`（version 6 deferred；25 = parser-v2），probe **26** | `v29/migrations.py` 的 `G5H_REQUIRED_VERSIONS` / g5h accept 输出；§9 |
| engine | Wasmtime **52.0.1**，`engine_fingerprint=92f0f5dc…` | `v29/wasm/pgagent_wasm/runtime_manifest.json:26` |
| parser | `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`（已与 engine 52 内部 0.264 同代，parser-v2 已关闭） | `v29/wasm/pgagent_wasm/runtime_manifest.json:28`；[baseline audit §3.2](../reviews/v29-g6-baseline-audit.md)；§9 |
| G5 ceilings | component 65,536 B；memory 16 MiB；table 1,024；fuel 1e9；I/O/serialization 各 1 MiB；depth 1；zero imports；WASI off；fresh Store/Instance | `v29/wasm/pgagent_wasm/runtime_manifest.json:3-12`；[HC §13.1](v29-cordis-harness-contract-2026-12-26.md) |
| guest 合同 | `v29-harness-envelope-v1` canonical CBOR request/response | [HC §5/§6](v29-cordis-harness-contract-2026-12-26.md) |
| live 路径 | `RuntimeWorker(harness_opt_in=True)` + T1/T2 + 真实 G5 + `g5h` | [baseline audit §5.3](../reviews/v29-g6-baseline-audit.md) |
| production | 未启用 | 当前无 activation 入口；G6 不激活 |
| 冻结 SQL | 不得修改 | 仅允许 additive migration |

### 1.2 证据纪律

1. 本文件是**文档冻结**，不是机器 gate；G6-1-01 不运行 PostgreSQL、不构建语言树、不生成 vectors、不执行 migration。
2. G6-1-01 不产生任何 PASS；任何后续 G6 结论必须由 G6-1-02..05 与 G6-2..4 的机器证据逐项支撑。
3. 不覆盖、不改写 H5/H5b/H5c、G5、G5H、R2 历史证据；引用时保留其原始口径与日期。
4. 旧 preflight 的 GO、R2 PASS、fixture gate 246、H5c 落地报告都不能直接充当 G6 PASS；相关边界见 [baseline audit §7](../reviews/v29-g6-baseline-audit.md) 与 G6 deviation ledger。
5. 本文件的 scope 结论是“当前 S1 实施口径 + 原始最小集未满足”的记录，不是对原始主设计的静默缩减。

G6-1-05 的入口结果不违反上述纪律：它只依据 §9 列出的机器/文档证据，并且只标为 **G6-1 entry closure**；G6-1-01 自身仍不产生任何 PASS。

---

## 2. Scope 权威冲突与裁决

### 2.1 两条口径

| 口径 | 来源 | 语言集 | 当前结果 |
|---|---|---|---|
| **A. 原始主设计 G6 最小集** | [主设计 §6.5](v29-multilang-cordis-agent-2026-12-09.md)、§13、§13.4、§16 | **C17 + Rust + JS/TS**；JS/TS 必须提供非 LLVM 独立生态前端 | **不能 PASS**：JS/TS S1 为硬 NO-GO；C17/Rust/JS 正式语言树均未建立 |
| **B. 2026-12-27 用户裁决后的 S1 口径** | [HC §13.2](v29-cordis-harness-contract-2026-12-26.md)、`D-G5H-10`、[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md) | **C17 + Rust + MoonBit（MoonBit 条件准入）**；JS/TS 走 S3/deferred | 可作为当前 S1 实施口径；但**不满足**原始三语言最小集 |

原始主设计 §13 的 G6 行明确“最小通过集为 C17+Rust+JS/TS，且 JS/TS 非 LLVM 前端”；§16 完成定义第 3 条要求三种 body 共享同一 ABI 并通过 golden/negative 矩阵。当前 JS/TS 实测为 S1 NO-GO（component 973,588 B、admission envelope 1,298,753 B、6/6 变体两轮构建不一致），参见 [JS preflight](../reviews/v29-g6-preflight-js-report.md) 与 [baseline audit §6](../reviews/v29-g6-baseline-audit.md)。

### 2.2 本设计的裁决

1. **G6-S1 采用口径 B**：C17 + Rust + MoonBit（MoonBit 条件准入），JS/TS 的 S1 verdict 为 NO-GO，S3/deferred 为 INCONCLUSIVE/未评估。
2. 任何 G6 PASS 必须标为 **G6-S1 PASS**，并同时声明：
   - 原始主设计 C17+Rust+JS/TS 最小集未满足；
   - JS/TS 没有 GO，也没有正式 JS 树；
   - 未激活 production、未修改冻结 SQL、未放宽 G5 ceilings。
3. 若用户后续要求按口径 A 完成，则 G6 当前整体为 **NO-GO / BLOCKED**，必须先做架构变更决策（component/envelope/table 上限、Wasmtime feature、确定性 componentization），再重启 JS/TS 路线。
4. 不得用 C/C++、C++20、WAT 或 host-side 调用替代 JS/TS；不得创建假 JS 语言树。
5. “G6-S1 PASS”不得被扩展成“原始设计 G6 完成”，也不等于 G7、H1–H4 关闭或 production readiness。

---

## 3. 合同分层：L2 request 与 L3-W G5 native envelope

### 3.1 四层协议

| 层 | 协议 | 编码 | 作用 |
|---|---|---|---|
| L1 | Cordis command / DriverPort | 既有 canonical JSON 与内部类型 | 身份、claim、effect settlement |
| L2 | `v29-harness-envelope-v1` | deterministic CBOR | Host 与 Harness body 的业务调用 |
| L3-W | `v29-wasm-exec-envelope-v1` | G5 deterministic CBOR | Host 调用 G5 executor |
| L3-P | `v25-process-invoke-v1` | V25 JSON frame + LF | 外部 process 执行（G6 不启用） |

四层不得合并。L2 是业务合同；L3-W 是 G5 执行入口；G6 guest 只接触 L2 request 与 L2 response，不接触 G5 native envelope 的身份字段。

### 3.2 S1 数据流

```text
Cordis claim + frozen invocation context
  → Host 构造 Harness request CBOR（L2）
  → 作为 G5 native envelope.input 的 bytes（L3-W）
  → pgagent_wasm.execute_step
  → G5 public result JSON bytea
  → 提取 guest output bytes
  → 解码 Harness response CBOR（L2）
  → Host 业务/身份/预算校验
  → ExecutionResult
  → Cordis authority settlement + Harness event
```

### 3.3 层间不变量

1. **guest 输入是完整 L2 request CBOR**，不是裸业务 bytes，也不是 G5 native envelope 顶层文档。
2. L2 request 只能作为 G5 native envelope 的 `input` 字段；guest 只收到 `Prepared.input`，看不到 G5 native envelope 的 `admission_id`、G5 `budget`、G5 `build_id`、G5 `logical_artifact_id`、G5 `v` 等字段（L2 request 自带的 `harness.build_id`、`harness.logical_artifact_id` 与 L2 `v` 不在此列）。
3. G5 native envelope 的必需键为 `admission_id / budget / build_id / input / logical_artifact_id / v`，仅允许额外 `effect_id / external_execution_id / run_id` 关联字段；budget 固定六项。
4. G5 public result 是 JSON bytea（含 `backend_pid`、`step_execution_id`、`entered` 与 base64 output 或 trap/denied 结果），不是 Harness response；Host 必须提取 guest output 后重新按 L2 解码。
5. L2 的 `assoc` 只是 Host 生成的摘要，不构成授权；guest 不接触 claim token、principal、producer、stream identity。
6. 不得从 G5 receipt 推导 Cordis settlement；不得把 G5 public result 当作 L2 response；不得把 L2 request 直接交给 G5 native decoder。

---

## 4. `v29-harness-envelope-v1` guest 合同

### 4.1 入口与 canonical CBOR

正式 guest 入口固定为：

```text
step(input: list<u8>) -> result<list<u8>, string>
```

`input` 是**完整 canonical `v29-harness-envelope-v1` request CBOR**。guest 必须按 `v29-cbor-profile-v1` 解码；任何不符合下表的数据都必须被拒绝，不得“尽力解析”。

| 属性 | 要求 | 禁止 |
|---|---|---|
| 顶层 | 非空 CBOR map | 非 map、空 map |
| 长度 | definite-length only | indefinite-length |
| 整数 | shortest-form；字段限定 unsigned integer | 非最短编码、未声明的负整数 |
| 重复键 | 所有层级拒绝 | 重复 key |
| 未知字段 | 所有层级拒绝 | 额外键、未来字段静默接受 |
| 末尾 | 禁止 trailing bytes | 末尾多余字节 |
| 文本 | 严格 UTF-8 | 非法 UTF-8、UTF-16 等非 canonical 编码 |
| Map key | UTF-8 text，按 encoded-key ordering | 非 text key、错误顺序 |
| 版本 | `v` 精确为 unsigned integer 1 | 0、2、缺省、bool、字符串、降级 |
| 不允许类型 | 本协议未声明的类型 | float、tag、null、负整数 |
| 文档上限 | 单个 request/response ≤1,048,576 B | 超限 |
| 深度/节点 | depth ≤32；节点 ≤65,536 | 超限 |

### 4.2 Request 解析

| 字段 | 类型 | 必填 | guest 必须检查 |
|---|---|---|---|
| `v` | uint | 是 | 精确为 1；否则拒绝 |
| `kind` | text | 是 | 闭集 `dispatch / inverse / teardown / observe`；未知 kind 拒绝 |
| `harness` | map | 是 | 含 `logical_artifact_id`、S1 必填 `build_id`、`abi_version=pgagent:fiber-core@1.0.0#fiber`；额外键拒绝 |
| `assoc` | map | 是 | 含 `harness_attempt_id / effect_id / episode_id / fiber_id / attempt / fence`；`run_id`/`generation` 条件成对；guest 只读，不据此自报权威 |
| `call` | map | 是 | 含 `key / op / input / budget`；`budget` 六项（`depth / fuel / input_bytes / memory_bytes / output_bytes / table_elements`）必须在 G5 ceilings 内 |
| `state` | map | 否 | 仅在已有快照时出现；含 `revision` 与 `bytes`；首次无快照必须省略；不得显式 null |
| `expect` | map | 是 | 精确 `output_schema_version=1`；不得自行协商其他 schema |

最低要求：**G6 baseline `dispatch` 必须真实使用 `call.input`**，不得像现有 fixture 一样忽略输入，也不得返回与输入无关的固定响应。

### 4.3 Response 合同

guest 必须返回 canonical `v29-harness-envelope-v1` response：

| 字段 | 类型 | 条件 | 约束 |
|---|---|---|---|
| `v` | uint | 必填 | 固定 1 |
| `disposition` | text | 必填 | 闭集 `ok / error / refused / unknown` |
| `output` | bstr | 仅 `ok` 必填 | 必须是 Host 业务 decoder 可接受的 canonical S1 JSON；inverse/teardown 成功时为零长度 bstr |
| `state` | map | 条件 | 仅允许符合条件的成功 dispatch；含候选 `revision` 与 `bytes` |
| `error` | map | 所有非 `ok` 必填 | 含 `code` 与已脱敏 `detail`；`ok` 禁止携带 |
| `usage` | map | 可选 | `fuel_consumed` 与 `wall_ms` 必须同时提供或整个省略；guest 自报值仅作诊断，不作结算依据 |
| `inverse_hint` | map | 条件 | 仅允许成功 dispatch；精确单键 `op`，闭集 `delete_row / dispose_child` |

Guest 错误码闭集（不得返回 Host/authority 错误码）：

| disposition | 允许 code |
|---|---|
| `error` | `invalid_input`、`invalid_state`、`handler_failed`、`inverse_failed`、`teardown_failed` |
| `refused` | `unsupported_operation`、`unsupported_schema`、`state_required`、`operation_refused` |
| `unknown` | `outcome_unknown`、`result_unavailable` |

禁止字段：`principal`、`request_key`、`claim_owner`、`permit`、`global_seq`、`producer_id`、`offset`、authority token、可信 `event_id`、guest 自选 profile/handler、Host 权威错误码（如 `stale_claim`、`approval_invalid`、`executor_unwired`）。`known_not_sent` 与 `send_uncertain` 是 Host/V25 结果标签，不是 guest disposition。

### 4.4 G5 ceilings 与隔离

| 项 | 上限/要求 |
|---|---|
| component bytes | ≤65,536 |
| linear memory | ≤16,777,216 B（16 MiB） |
| table | ≤1,024 elements |
| fuel | ≤1,000,000,000 |
| input/output/serialization | 各层适用上限 ≤1,048,576 B（1 MiB） |
| depth | 1 |
| imports | 0（zero imports） |
| WASI / guest async | 关闭 |
| Store/Instance | 每次调用 fresh，不跨调用复用 |
| 构建 | 两轮独立 clean build，关键 digest 一致 |

G6 guest 不得通过放宽这些上限、开启 WASI、增加 host import、改用 Node/Python sidecar 或共享 `pgembed` prefix 来绕过问题。L2 文档 1 MiB 与 G5 native envelope 1 MiB 必须逐层检查；direct G5 通过不等于 public G5 通过。

### 4.5 live 路径

G6 live 证据**必须**满足：

- 使用 `RuntimeWorker(harness_opt_in=True)` 实际驱动；
- 真实发生 T1（prepared）与 T2（execute + settle + terminal）；
- 使用 `g5h` profile（当前 `1–5,7–25`，probe 26；25 为 parser-v2，version 6 仍 deferred）；
- 真实 PostgreSQL 18.4、真实 G5 executor、真实 `CordisSqlDriver`；
- 每 attempt 恰好 1 次 `execute_step`、receipt 增量 1、无重复执行、无第二次 settlement；
- `harness_opt_in=False` 路径不写 Harness 事件（回归，不作为 G6 成功路径）。

direct `execute_step` 只能作为组件探针/负例诊断，**永远不是 G6 live gate 证据**；也不得绕过 T1/T2 直接写 receipt 或事件。

### 4.6 G6-1-01 测试语义冻结（确定性 dispatch 推荐语义；实施留给 G6-2/G6-3）

为使 C17/Rust/MoonBit 在同一 request 下可比较，G6-1-01 冻结以下**测试用**确定性 dispatch 语义：

1. request 为 `kind=dispatch`，`call.input` 恰为 8 字节 big-endian 无符号整数 `N`，`0 ≤ N ≤ 9,007,199,254,740,991`（Uint53）。
2. guest 校验：`v=1`、`kind=dispatch`、必需字段齐全、budget 在 ceilings 内、`call.input` 长度为 8、`N` 在范围内；不满足时返回 guest 层 `error` + `invalid_input`（不是 Host 错误码）。
3. 成功时 business output bytes 固定为紧凑 canonical S1 JSON：`{"output":{"value":N},"status":"ok","usage":null}`；其中 `N` 以十进制、无前导零、无正号写入（`0` 写作 `0`），整体为 UTF-8、无尾随 LF、键序按 UTF-8 字节排序。
4. 成功时 L2 response 为 canonical CBOR：`v=1`、`disposition=ok`、`output` = 上述 business JSON 的 bstr；envelope 的 `usage` 省略（S1 guest 不假定有时钟或 fuel introspection）。
5. 跨语言一致性：同一 request 下，C17/Rust/MoonBit 的 response CBOR digest 与 business output digest 必须一致；不同 `N` 必须产生不同 output。
6. 负例：错误长度或超范围 `call.input` 返回 guest `error/invalid_input`；不支持的 op 返回 guest `refused/unsupported_operation`；是否由 Host 在更早层拒绝的负例必须单独标注层归属，不得把 Host 拒绝伪装成 guest 已执行。

边界声明：

- 该语义是 **G6 baseline 测试语义建议**，不是生产 handler 合同；生产 handler 仍按冻结 contribution descriptor 选择 op/schema。
- 不把 `preflight-step-v1` 的 `input || ":g6"` 当作 G6 正式语义；也不把 `harness_dispatch` fixture 的固定 `{"output":{"value":1},...}` 响应当作 G6 证据。
- 实际实现、构建与 live 验证由 G6-2（C17/Rust）与 G6-3（MoonBit）完成；vectors 由 G6-1-04 锁定。若需改变本语义，必须显式修订本文件并重跑受影响证据，不得静默漂移。

### 4.6.1 G6 revision 2 — formal-tree probe ops（test semantics only）

Revision 2 adds three deterministic probe operations for the formal C17/Rust/MoonBit test guests. They are **test-semantics probes only** and must not be exposed as production handler operations. A request using one of these ops must still satisfy all §4.1/§4.2 validation (including `kind=dispatch`, closed schema, canonical CBOR, G5 budget ceilings, `call.input` exactly 8 bytes, and `N <= Uint53`); validation failures still return guest `error/invalid_input` before any probe observation.

| `call.op` | Guest ABI / response | Required observation | Host / effect classification |
|---|---|---|---|
| `invoke` | ABI `ok`; canonical envelope response `ok` (baseline §4.6) | same as baseline | `responded_ok` / `succeeded` |
| `g6.unknown` | ABI `ok`; canonical envelope response `{v:1, error:{code:"outcome_unknown", detail:"guest step outcome could not be determined"}, disposition:"unknown"}` | response CBOR bytes equal the locked probe vector | Host `send_uncertain`; `settlement=withheld`; `driver_decision=stop_recovery`; effect `unknown`; terminal event `harness.unknown` (reason `execution_uncertain`); exactly one `execute_step`, one receipt, one T2 commit |
| `g6.trap` | canonical ABI `trap` before a response document exists | G5 public result `trap`; no guest response document | Host `responded_error` / `guest_trap`; `settlement=withheld`; `driver_decision=continue`; effect `failed`; terminal `harness.settled`; exactly one `execute_step`, one receipt, one T2 commit |
| `g6.denied` | canonical ABI `err` with UTF-8 text `guest step denied` | G5 public result `denied`; no guest response document | Host `responded_error` / `guest_denied`; `settlement=withheld`; `driver_decision=continue`; effect `failed`; terminal `harness.settled`; exactly one `execute_step`, one receipt, one T2 commit |
| any other op | ABI `ok`; envelope `refused/unsupported_operation` | baseline negative response | Host `responded_error` / `unsupported_operation` |

The expected duplicate/replay semantics follow the existing stream/settlement contract: terminal replay of `ok` returns the committed outcome; terminal replay of `trap`/`denied` returns the recorded `responded_error` without a second `execute_step`; `unknown` replay remains uncertain (`send_uncertain`, no new execution) and must never be converted into success or failure. The `probes.json` corpus in `v29/wasm/vectors/**` is the machine-readable definition of these three probe cases; it preserves the historical `golden.json` `DISP-UNKNOWN-01` (`baseline_producible=false`) as revision 1 evidence.

The `G6GuestDispositionMatrix_PASS` predicate is defined in [G6 deep plan §11](../plans/v29-g6-deep-plan-2026-12-28.md#11-revision-2-2026-12-28--formal-probe-semantics-and-disposition-matrix). G6-1 owns these semantics/vector definitions; G6-2/G6-3 own the formal-tree implementations; G6-4 owns execution, verification, and evidence reconciliation. G6-4 may not waive a missing required probe or synthesize a substitute.

### 4.7 边界

| 边界 | 要求 |
|---|---|
| production | 不激活；不写 production/shared prefix |
| 冻结 SQL | 不修改 step 14/15/16 等已冻结 SQL、control、manifest |
| migration | 仅允许 additive；新增版本必须进入 profile/probe 并两轮 accept |
| WASI / host import | 关闭；G6 不引入 |
| sidecar | 不使用 Node/Python sidecar 或外部 Host 替代 S1 |
| 替代语言 | 不用 C/C++/C++20/WAT 冒充 JS/TS |
| 历史证据 | 不覆盖 H5/H5b/H5c、G5、G5H、R2、旧 preflight 证据 |
| 共享 prefix | 不写共享 `pgembed` prefix |

---

## 5. G6-1-01 验收与写域

### 5.1 写域（严格）

下表是 G6-1-01 的写域快照（历史）。G6-1-05 在同一三份文档内追加状态/证据（§9），没有扩大写域，也没有写代码、SQL 或 migration。

| 文件 | 内容 | 不包含 |
|---|---|---|
| `docs/designs/v29-g6-guest-contract-2026-12-28.md` | G6 scope、guest 合同、测试语义、live 路径、边界、stage 依赖 | 代码、SQL、migration、vectors |
| `docs/reviews/v29-g6-conformance-matrix.md` | G6 matrix；G6-1-01 时是骨架，G6-1-05 填入证据（§9） | 不虚构 case 数或未执行的证据 |
| `docs/reviews/v29-g6-deviation-ledger.md` | G6 deviation ledger；G6-1-01 时 D-G6-01..08 全 OPEN，G6-1-05 追加关闭记录 | 修改旧 G5H/HL ledger |

不写：`v29/**`、任何测试/构建脚本、SQL/migration、LoopX 文件、`.egm/**`；不运行 `git add`/`commit`/`push`；不连接 PostgreSQL、网络或 production。

### 5.2 G6-1-01 验收

以下是 G6-1-01 时点的验收快照（历史）；G6-1-05 的 PASS/关闭记录见 §9。

- 合同文档包含 scope A/B、canonical CBOR、request/response、ceilings、live 路径、测试语义、边界、stage 表；
- matrix/ledger 骨架存在，且没有任何 PASS 或已关闭行；
- 三份文档之外无改动；
- 文档中的历史结论均保留原口径，并明确“不是 G6 PASS”。

### 5.3 Gate 状态

- **G6-1-01：文档冻结完成（document freeze only）**；本身不是 G6-1 PASS。
- **G6-1-02..05：已由 G6-1-05 闭合**（parser-v2 `da4ca258`、packaging `d7061ed9`、vectors `e2022c4e`、docs/gate 在 G6-1-05 doc/test-fix commit）。
- **G6-1 entry gate：PASS（G6-1 entry closure，2026-12-28）**，deep plan §4.3 谓词 11/11；证据与边界见 §9、[matrix §4–§5](../reviews/v29-g6-conformance-matrix.md)。该 PASS **不是 G6-S1 PASS**，**不是 G6 PASS**。
- **G6-2 / G6-3 / G6-4：DEFERRED**；G6-2 的重新准入条件已满足，但本任务未启动，也未创建任何正式语言树。
- D-G6-01（A/B scope）仍 **OPEN**：G6-1 entry closure 不解除用户 A/B 选择，也不把原始 A 口径改写成已满足。

---

## 6. 阶段意图与依赖规则

| 阶段 | 意图 | 启动/恢复条件 | 当前状态 |
|---|---|---|---|
| **G6-1-01** | 冻结 G6 scope 与 `v29-harness-envelope-v1` guest 合同；建立 matrix/ledger 骨架 | 本任务 | 文档冻结完成；本身非 PASS |
| **G6-1-02** | 关闭 parser-v2：resolver 升 0.264 同代、matching wasm-tools、additive migration + profile/probe | 可与 G6-1-03/04 并行准备；G6-1 gate 前合并验证 | COMPLETE / VERIFIED（`da4ca258`） |
| **G6-1-03** | 建立 clean-clone packaging staging：pinned SQL/control + fresh library | G6-1 入口 | COMPLETE / VERIFIED（`d7061ed9`） |
| **G6-1-04** | 正式化 `v29/wasm/vectors/**` 的 envelope-v1 golden/ABI-negative，两轮 digest 一致 | G6-1-02/03 可并行准备，gate 前合并验证 | COMPLETE / VERIFIED（`e2022c4e`） |
| **G6-1-05** | 完成 G6 文档/gate 骨架（含 `test_multilang.py` 骨架与 matrix/ledger 完整行） | G6-1-02..04 与骨架 | COMPLETE / VERIFIED（G6-1-05 doc/test-fix commit） |
| **G6-2** | 新建 C17/Rust 正式语言树 + envelope guest + RuntimeWorker/T1/T2 live | G6-1 entry gate PASS（已满足，2026-12-28） | DEFERRED（可准入，未启动） |
| **G6-3** | MoonBit envelope guest + JS/TS GO/NO-GO/INCONCLUSIVE verdict | G6-2 PASS | DEFERRED |
| **G6-4** | G6 全矩阵、R2 回归、scope 结算、closeout | G6-3 PASS | DEFERRED |

硬规则：

1. **G6-1 gate 未 PASS → 不启动 G6-2**；G6-1 entry gate 已 PASS（2026-12-28），因此 G6-2 可重新准入，但启动仍需要独立任务。
2. **G6-2 未 PASS → 不启动 G6-3**；G6-3 未 PASS → 不进入 G6-4。
3. **R2 PASS（`2c565132`）与 G5H 完成不等于 G6 PASS**；它们只覆盖各自范围。
4. 任何阶段都不得用 fixture、旧 preflight、direct `execute_step` 或 prose review 替代机器 gate。
5. **G6-1 entry gate PASS 不是 G6-S1 PASS**；在 G6-4 结算前，不得把入口闭合写成整体 G6 结论。

---

## 7. 不声明

- 不声明 **G6 PASS** 或 **G6-S1 PASS**；G6-1 entry gate PASS 只是入口闭合，不是整体 G6 结论；
- 不声明原始主设计 C17+Rust+JS/TS 最小集已满足（A 口径未满足，D-G6-01 未关闭）；
- 不声明任何正式语言树已建立、MoonBit 已是 envelope-v1 guest、JS/TS verdict 已形成；G6-2/G6-3/G6-4 仍 DEFERRED；
- 不声明 JS/TS 可用，也不声明 S3/deferred 已评估完成；
- 不声明“全部仓库测试 green”：`test_contracts.py` 静态 preflight 因 pre-existing 的 psycopg2 single-loader 命中而红（D-G6-09），阻断更大范围 R2/final G6 回归声明；
- 不声明 production activation、冻结 SQL 修改、G5 ceilings 放宽、WASI/host import 启用、shared `pgembed` prefix 写入；
- 不声明 R2、G5H、H5c、旧 preflight 或 fixture gate 是 G6 证据。

可以声明的历史事实：parser-v2（`da4ca258`）、packaging staging（`d7061ed9`）、vectors（`e2022c4e`）已在 G6-1-05 复核通过，`g5h` = `1–5,7–25` / probe 26 两轮 exact accept；这些是 G6-1 入口证据，不是 G6 live 证据。

**结束状态（G6-1-01 段）：G6-1-01 文档冻结；本身无 machine PASS；无 activation。G6-1-05 追加段见 §9。**

---

## 8. 参考

- [G6 deep plan（2026-12-28）](../plans/v29-g6-deep-plan-2026-12-28.md)：§0 scope、§2 guest 合同、§4 G6-1、§7 G6-4。
- [G6 baseline audit（2026-12-28）](../reviews/v29-g6-baseline-audit.md)：§1 基线、§3 parser、§4 语言树/fixture、§5 live 路径、§6 JS/TS、§8 阻塞。
- [Cordis Harness v1](v29-cordis-harness-contract-2026-12-26.md)：§4 四层、§5 envelope、§6 CBOR、§7 错误码、§13 S1–S4。
- [主设计](v29-multilang-cordis-agent-2026-12-09.md)：§6.5 多语言矩阵、§13 G6 硬门槛、§13.4 写域、§16 完成定义。
- [Engine version policy](v29-engine-version-policy-2026-12-27.md)：parser-v2 与 G6 排序。
- [R2 conformance](../reviews/v29-g5h-r2-conformance.md) 与 [R2 pass evidence](../reviews/v29-g5h-r2-pass-evidence.md)：R2 范围与残留。
- [G5H deviation ledger](../reviews/v29-g5h-deviation-ledger.md)：`D-G5H-01` / `D-G5H-10` MoonBit 口径。
- `v29/migrations.py`：`G5H_REQUIRED_VERSIONS`（L252）、`_accept_g5h_registry`（L10771–10826）。
- `v29/wasm/pgagent_wasm/runtime_manifest.json`：engine、parser、ceilings。
- `v29/tests/fixtures/harness_dispatch/README.md` 与 `manifest.json`：fixture lane 语义与业务输出形状。

---

## 9. G6-1-05 关闭附录（2026-12-28，追加）

### 9.0 附录性质

本附录**只追加状态与证据元数据**。§2–§4 的合同语义（scope A/B、canonical CBOR、request/response、错误码闭集）、§4.4 的 G5 ceilings、§4.6 的确定性 dispatch 测试语义、§4.5 的 live 路径要求都**没有修改**；本附录也不改写任何历史 GO/PASS 或旧 evidence。

G6-1-01 冻结时本文件 sha256 = `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`。该哈希描述的是冻结时点，不是当前文件；当前哈希因本附录而不同。

### 9.1 当前状态

| 项 | 当前值 |
|---|---|
| `g5h` profile | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`（version 6 deferred；25 = parser-v2） |
| Unknown probe | **26**；catalog max 25，无 26 注册；accept 期间 26 被拒绝 |
| parser-v2 | **已关闭**：`wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`，与 engine 52.0.1 内部 0.264 同代 |
| G6-1 entry gate | **PASS（G6-1 entry closure，2026-12-28）**；deep plan §4.3 谓词 11/11 |
| G6-2 / G6-3 / G6-4 | **DEFERRED**；G6-2 满足重新准入条件，但本任务未启动、未创建任何正式语言树 |
| D-G6-01（A/B scope） | 仍 **OPEN**；B 口径为当前实施口径，原始 A（C17+Rust+JS/TS）未满足，用户选择未取得 |

### 9.2 证据摘要

| 项 | 证据 |
|---|---|
| Parser-v2 | commit `da4ca258c780f2bb89fdd85eb6a2a46afc8cd639`；resolver binary sha256 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`（两轮 build 相同）；`wasm-tools` 1.264.0 binary sha256 `57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518`；migration 25 `0025_wasm_parser_v2`；`parser_ddl_manifest.json` sha256 `5971d391641f4f444164fcb322fcffabb37fc80589242a939996d6bcf2229a11`；`schema_v4_parser.sql` sha256 `8250b23ee089de58aec1e03f50ee3a1c060ae7301bb5a256feb08219cee047e1` |
| Packaging staging | commit `d7061ed918caa3c72eaef71440be1e0b51af70d7`；pinned install SQL sha256 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`；pinned control sha256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`；fresh library digest `4049d3d7af63cfb684e107a96219e2ba83e0e90752fca466f9fb62f936c0eacb`；source digest `cbd919e4e112b01333733ff00245f32d388a8348a93779f044660bc0269c6dea`；`test_g5_packaging_staging.py` 56 cases live；shared `pgembed` prefix `pgagent_wasm*` = 0；replay `[]`；`extversion=1.0.0`；restart smoke pass |
| Vectors | commit `e2022c4e`；`golden.json` `1346d86b1526aaf72df3c6ed87dd3a7eb972bcd34c6ad942074ea454229469b8`（9 cases）；`abi-negative.json` `f49a971bf3bdc8fe99b21acef57a23ac9e05763cfc3724116c1da68f90f5c622`（34 cases）；`manifest.json` `a1093b1225d05302728de7d20fafb6795bb493a8a80804b233aed34611da638c`；`test_multilang.py` 47 cases / dispositions 4 / 1760 checks / `two_round=identical` |
| `g5h` accept ×2 | `uv run python -m v29.migrations accept --profile g5h`；两轮 clean scratch exit 0；`g5h_accept=pass applied=1,2,3,4,5,7,...,25 probe=26 cleanup=pass`；时间戳 `2026-12-28T04:06:29Z` 与 `2026-12-28T04:06:45Z` |
| 冻结面 / 无语言树 | `git diff b1f63b71..HEAD` 对 `schema.sql`、`schema_v2_executor.sql`、`schema_v3_association_reads.sql`、`pgagent_wasm--1.0.0.sql`、`pgagent_wasm.control`、`ddl_manifest.json`、`executor_ddl_manifest.json`、R2/H5 证据为空；SQL 侧仅新增 `schema_v4_parser.sql`；`v29/wasm/languages` diff 为空 |
| Docs / gate | 本附录 + [matrix](../reviews/v29-g6-conformance-matrix.md) + [ledger](../reviews/v29-g6-deviation-ledger.md)；matrix §5 逐步列出 11 项谓词；`git diff --check` exit 0 |

**G6-1 入口阶段的 gate 证据修正（不是合同或 parser-v2 的新特性）：** `test_g5_executor_budget/firewall/role_audit/trust_chain` 原先把 `git diff HEAD` 当作 parser-v2 重钉的受审变更集；提交后该 diff 为空，测试误报。G6-1-05 改为同时比较 `b1f63b71109324407304b884832416cab2990860..HEAD` 与 `HEAD..worktree`，冻结路径含义不变；重跑 129/260/211/109 全部通过。该修复不改变本文件的合同或 ceilings。

### 9.3 谓词结果

deep plan §4.3 的 `G6_1_PASS` 11 项全部满足：`ParserV2_PASS`、`PackagingStaging_CleanClone_PASS`、`G6ScopeDecision_Recorded`、`G6GuestContract_v1_Frozen`、`G6Vectors_Locked ∧ TwoRoundGenVerify_Identical`、`G5H_AcceptTwice_Exact`、`ProbeRejectsNextUnknownVersion`、`FrozenSQL_Unchanged`、`AdditiveMigrationOnly`、`NoProductionActivation`、`NoG6LanguageTreeImplementedYet`。逐项证据指针见 [matrix §5](../reviews/v29-g6-conformance-matrix.md)。

结论：**G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）**。该结论是入口闭合，不是 G6-S1/G6 PASS，也不是原始 A 口径闭合；D-G6-01 保持 OPEN。

### 9.4 附录的非声明

- 不声明 G6-S1 PASS、G6 PASS 或原始 G6 完成；
- 不声明 C17/Rust 正式树、MoonBit envelope guest 或 JS/TS verdict 已存在；
- 不声明 G6-2/G6-3/G6-4 已启动（G6-2 仅“可准入”）；
- 不声明原始 C17+Rust+JS/TS 最小集已满足，也不声明用户已完成 A/B 选择；
- 不声明“全部仓库测试 green”：`test_contracts.py` 的 400 schema cases 通过，但静态 preflight 因 pre-existing 的 `single psycopg2 loader violation: ['v29/migrations.py', 'v29/tests/_crash_child.py']` 而红（exit 1，D-G6-09），须在更大范围 R2/final G6 回归声明前解决；
- 不声明 production activation、冻结 SQL 修改、G5 ceilings 放宽、WASI/host import 启用、shared `pgembed` prefix 写入。

**§9 结束状态：G6-1 entry gate PASS（entry closure）；G6-2/3/4 DEFERRED；G6-S1/G6 非 PASS；合同语义与 ceilings 未改；无 activation。**
