# V25 E4a — V24 neutral/fixture seam report

日期：2026-12-07
状态：**E4a fixture seam PASS_GREEN（逻辑接缝only）**
权威计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §9

## 0. 判定与硬边界

E4a 已完成： offline fixture checker、10 个 `E4A-SEAM-001`..`E4A-SEAM-010` 向量、manifest/receipt/coverage/negative evidence 均已生成并通过 checker。结果是：

```text
E4A seam pass_green vectors=10/10 negative_mutations=10/10 coverage=R-SEAM-V24 external_io=0 retries=0
```

本报告只证明 **V24 ↔ neutral seam vocabulary ↔ V25 logical outcome/frame 概念** 的静态映射与差异。它明确**不授权**：

- 复用或绑定 V24 物理表、effect queue、claim RPC、host journal、生产 worker 或真实 plugin；
- 实现 V25→V24 物理 adapter；
- 改接 V24 worker 或把 V24 worker 接入 V25 owner；
- 宣称 byte parity、shadow compatibility、UI compatibility 或 provider compatibility；
- 把 `known_not_sent` 静默折叠为 V24 `success`/`failure`/`unknown` 中任何一个；
- 打开网络、provider、数据库或真实外部进程 backend。

本轮没有读取/写入 V24 数据库、effect 表、journal 文件或生产 worker；所有 V24 事实均来自下列 source file 的只读文本与 ABI 文档。

## 1. 输入 digest pins

下列 file:line 仅在同一行 digest 所 pin 的 bytes 上有效。digest 是文件原始 bytes 的 SHA-256。

### 1.1 V24 输入

| file | sha256 |
|---|---|
| `docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md` | `778b13a4df78f47987626bbe466b70ebada95fe939565253749b7e6105991a2d` |
| `v24/host/line_json.py` | `c0647de7db6a7b043eaf1da3fd0d336cf1399bed4988ced3c753771b8849b6cb` |
| `v24/host/canonical.py` | `7d089b0a1e031e8367feb1cb5d37a55a241b652d502d2f1a583c3c29a794fdbd` |
| `v24/host/process_io.py` | `47f1b0d0c821710eec5b97784b23e08f6d7a4c23aba40c9a4456eebc6c1a95df` |
| `v24/host/descriptor.py` | `8847af103560fc4fcd2679db25e94718c371b11da23c85beb739eccb1a9725fe` |
| `v24/host/worker.py` | `48ad6933360f100615fbb95cd257996dd901f934c93c0dbd4aa5b1534f46a161` |
| `v24/host/plugins.py` | `49c55e94c8b77b00e43795ef439758bc5ea56c89748b6ae6cb8fba0d7dd8af8a` |
| `v24/host/tool_results.py` | `57cf4c20b3ecbd6f95d33e0871c53b11d771ebfaa147f8c036d504aaae490bf5` |
| `v24/host/journal.py` | `fd359802212da0ac8217aa262f4c5af5f0a10dc5126afc31074d5a950ce6599d` |

### 1.2 V25 / plan 输入

| file | sha256 |
|---|---|
| `docs/designs/v25-external-execution-core-design-2026-12-06.md` | `09ed2db55bd410372b103a8ec8ec04779858c42d648e5f876e93bc02d4d48870` |
| `docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` | `06d3ae971f3c2ba1ef2d5c3e047f36b5c96cacf96b4b80966e280bb518d89419` |
| `v25/core/src/types.rs` | `d123c7364c241a15abaf74df212e18877cb1c7412757048e19faa94458147b15` |
| `v25/core/src/state.rs` | `e93bc15dfdc07a96cc4cf9fa17026c127d84516a6ebff1d9ce173aa6844f0b89` |
| `v25/core/src/ports.rs` | `5fe133cabe15de0dffd4bcc7ddbd988992ec0b6d5c8f1f73702a3300329384aa` |
| `v25/process/src/frame.rs` | `e79891dd5a87fdf9b1abaea1065184db2c1c2f1ad078a3dd34aded616f23fc3e` |
| `v25/process/src/classify.rs` | `8dc5902740017ca38ce77d42cfc0ab4f89e0d944546f3a1c5fb7f38beefbc0bd` |
| `v25/process/src/descriptor.rs` | `8c2eaad786cd82777b1f0b068f59c87464f5766975213c383c8bf85046372ede` |
| `v25/process/src/profile.rs` | `e15267a46e76aa920e9df60480517f21f3d2f78192f6ec374c6cb625d75c0df3` |
| `v25/process/src/spawn_unix.rs` | `f2d77eb2eb5a003a178b455d179263a27faaf039424229f5d38ca597d1d61aec` |

依赖门禁复核：E1 receipt `pass_green` 46/46，E2 receipt `pass_green` 29/29，E3 receipt `pass_green` 22/22。E4a 报告依赖这些已提交结果，不重跑 E1/E2/E3。

## 2. E4a checker 与 conformance 证据

### 2.1 实际执行命令

从仓库根执行：

```bash
python3 v25/seam-v24/check_seam.py \
  --vectors v25/seam-v24/fixtures/v24_neutral_vectors.json \
  --manifest v25/seam-v24/conformance/e4a_manifest.json \
  --receipt-out v25/seam-v24/conformance/e4a_receipt.json \
  --coverage-out v25/seam-v24/conformance/e4a_coverage.json \
  --negative-out v25/seam-v24/conformance/e4a_negative_evidence.json
```

结果：exit 0，stdout：

```text
E4A seam pass_green vectors=10/10 negative_mutations=10/10 coverage=R-SEAM-V24 external_io=0 retries=0
```

### 2.2 保留 artifact

| artifact | 内容 | 权限 |
|---|---|---|
| `v25/seam-v24/fixtures/v24_neutral_vectors.json` | 10 个 static seam vectors，含 embedded `vector_digest` | 0600 |
| `v25/seam-v24/conformance/e4a_manifest.json` | pin 设计文件与 vector file bytes；manifest/vector digest 交叉引用 | 0600 |
| `v25/seam-v24/conformance/e4a_receipt.json` | `pass_green`，`counts={total:10,pass:10,fail:0,missing:0,not_applicable:0}` | 0600 |
| `v25/seam-v24/conformance/e4a_coverage.json` | `R-SEAM-V24` covered，`verdict=complete` | 0600 |
| `v25/seam-v24/conformance/e4a_negative_evidence.json` | 10 个 mutation/negative case 全部被拒绝；只含 bounded safe classification | 0600 |

`v25/seam-v24/conformance/` 目录权限为 0700。checker 手工强制 strict JSON、键闭集、类型、排序、唯一性、digest、manifest/vector/receipt/coverage 交叉引用；不是单纯 `json.load`。另外用同一 Python canonical/digest 实现复核了 E1/E2/E3 既有 vectors，embedded vector digest 全部匹配，说明本 checker 的 canonical digest 规则与既有 conformance 向量一致。

### 2.3 negative/mutation evidence

`e4a_negative_evidence.json` 中 10/10 mutation 均被拒绝：

| mutation | 拒绝分类 |
|---|---|
| `wrong_outcome_mapping` | `E4A-SEAM-001.outcome_mapping.neutral_outcome` |
| `known_not_sent_mapped_to_success` | `E4A-SEAM-004.outcome_mapping.v24_logical_class` |
| `debt_treated_as_outcome` | `E4A-SEAM-005.debt_orthogonal.neutral_outcome` |
| `stderr_truncation_forces_unknown` | `E4A-SEAM-006.stderr_difference.v25_classification` |
| `v24_object_meta_widening_accepted` | `E4A-SEAM-007.meta_cases.cases[2].v25_profile_accepts` |
| `prepare_implicitly_downgraded` | `E4A-SEAM-008.operation_support.operations[0].downgraded_to` |
| `v25_args_input_optional` | `E4A-SEAM-009.frame_args.v25_args_rule` |
| `physical_adapter_one_to_one` | `E4A-SEAM-010.adapter_gap.one_to_one_physical_mapping` |
| `vector_digest_tampered` | `negative vector[0].vector_digest` |
| `closed_vector_set_broken` | `vector closed set` |

这些 negative case 在同一 checker 进程内对内存 mutation 实际执行；没有把 raw stderr、secret、provider content 或 prompt 写入证据。

## 3. 映射分类总表

本报告使用保守三分类：

- **exact**：只在显式窄子集上无语义损失；绝不扩展成 byte/runtime/physical compatibility；
- **neutral**：可以经 neutral vocabulary 表达，但必须携带前提、annotation 或 semantic loss；
- **unsupported**：不得映射、不得隐式降级、不得假设一一物理对应。

对 static seam vectors，`expected.final_outcome` 表示该向量主要断言的 seam outcome/classification；`terminal_state` 固定为 `SEAM_EVALUATED`，并且全部 `external_io_count=0`、`retry_count=0`。它不是物理外部执行结果。

| vector | 主题 | 分类 | 结论 |
|---|---|---|---|
| `E4A-SEAM-001` | V25 `responded_ok` → neutral `responded_ok` → V24 logical `success` | **neutral** | 只在完整合法 exit-0 success frame、meta 属于 V25 子集、保留 stderr/debt annotation、且不暗示物理 effect/表复用时成立。 |
| `E4A-SEAM-002` | V25 `responded_error` → neutral `responded_error` → V24 logical `failure` | **neutral** | 只在 exit-3 typed error、code/message 合法、同 attempt 不重试、且不暗示物理 effect/表复用时成立。 |
| `E4A-SEAM-003` | V25 `send_uncertain` → neutral `uncertain` → V24 logical `unknown` | **neutral** | 可保守对应 logical unknown，但不得反推外部动作未发生，不得自动重试或二次外呼。 |
| `E4A-SEAM-004` | V25 `known_not_sent` → neutral `not_sent` | **neutral** | V24 没有统一精确 `not_sent` 终态；必须记录 semantic loss，禁止静默映射 success/failure/unknown。 |
| `E4A-SEAM-005` | manual/residual debt | **neutral** | debt 是正交 annotation，不占 outcome，也不改 `responded_ok` neutral outcome。 |
| `E4A-SEAM-006` | stderr truncation | **unsupported as equivalence** | 同一 stderr 超限观察在 V24 是 `unknown`，在 V25 是截断 annotation；不能把 V25 truncated valid response 映射成 V24 unknown 分类。 |
| `E4A-SEAM-007` | meta | **unsupported for widening；exact one-way subset only** | V25 `meta` 缺失/空对象/仅非负整数 `wall_ms` 是 V24 transport object-meta 的子集；反向 V24 arbitrary object-meta 对 V25 incompatible。 |
| `E4A-SEAM-008` | V24 `prepare`/`release`/`inspect` | **unsupported** | V25 profile 是 invoke-only；不得把三操作降级为 invoke 或假装支持。 |
| `E4A-SEAM-009` | frame/args | **exact key closure + neutral args/digest semantics** | invoke 顶层 key closure相同；args schema、保留 `input`、canonical/digest 输入不同。 |
| `E4A-SEAM-010` | claim/permit/effect adapter | **unsupported** | V24 physical effect status/claim token 与 V25 `ExecutionRecord`/`DispatchPermit` 没有一一物理映射；这是 adapter gap。 |

## 4. exact mappings（仅限窄子集）

### 4.1 invoke 顶层 frame key closure exact

V24 ABI §5.1 规定 invoke 请求键集恰为 `{v,operation,reservation,tool,args}`，`v=2`，`tool` 必填，`args` 是 object：`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:535-541`。V24 实现 `build_frame_v2` 对 invoke 追加 `tool`、非 invoke 禁止 `tool`，并用 compact JSON 编码：`v24/host/line_json.py:164-188`。

V25 `InvokeRequest::canonical_value` 固定同一逻辑键集、`operation="invoke"`、`v=2`：`v25/process/src/frame.rs:83-97`；decode 要求 exact keys、`operation="invoke"`、tool 匹配 descriptor、args 通过 descriptor 校验：`v25/process/src/frame.rs:117-142`。

结论：**顶层 key closure exact** 仅指 invoke 形状集合 `{v,operation,reservation,tool,args}`。它不意味着 byte parity：V25 还要求 canonical exact wire、profile reservation、descriptor-closed args 和 input digest；V24 的 args/reservation/descriptor 语义不同。

### 4.2 V25 meta 子集对 V24 transport 单向 exact

V24 transport 对 invoke success `meta` 只检查存在时为 dict：`v24/host/line_json.py:221-226`。V25 更严格：`meta` 缺省或 `{}` 视为无 wall clock metadata；否则键集必须恰为 `wall_ms`，且值是非负 safe integer：`v25/process/src/frame.rs:230-247`。

因此：V25 合法的缺省/`{}`/`{"wall_ms":non_negative_safe_integer}` 一定是 V24 transport 可接受的 object-meta。这是**单向 exact subset**。反向不成立：V24 transport 可接受含额外键或错误类型值的 object；这些输入在 V25 incompatible。还要注意 V24 后续 envelope/built-in plugin 层可能更严格：`_assert_meta` 要求可 canonical 序列化 dict（`v24/host/tool_results.py:119-125`），内建插件甚至只允许 `None`/`{}`（`v24/host/tool_results.py:228-234`）。所以该 exact 只限 transport 子集，不是端到端 tool compatibility。

## 5. neutral outcome mappings 与 semantic loss

### 5.1 V25 outcome 闭集

V25 设计的三态闭集是 `known_not_sent`、`responded{ok|error}`、`send_uncertain`，`manual_debt` 不是第四态：`docs/designs/v25-external-execution-core-design-2026-12-06.md:113-123`。实现把 `responded` 分成 `RespondedOk`/`RespondedError`，闭集为四个 enum variant，并显式说明 manual/residual debt 是正交 annotation：`v25/core/src/types.rs:474-500`。

V24 line-json invocation 的 class 是 `success`/`failure`/`unknown`：`v24/host/line_json.py:56-64`；tool result外层也固定这三类：`v24/host/tool_results.py:34`、`v24/host/tool_results.py:51-88`。V24 effect outcome 形状是 `{"v":1,"class":class_name,"claim":token,"body":{"kind":kind,"result":result}}`：`v24/host/worker.py:1273-1274`。

### 5.2 `responded_ok` / `responded_error`

V25 classification：exit 0 + valid success → `RespondedOk`；exit 3 + valid error → `RespondedError`；其他完成态通常 `SendUncertain`：`v25/process/src/classify.rs:83-133`。V25 response frame 只有 `Success{value,wall_ms?}` 与 `TypedError{code,message}` 两种合法变体：`v25/process/src/frame.rs:144-154`；success/error frame key closure 与 error message bound 在 `v25/process/src/frame.rs:156-195`。

V24 对应逻辑：`known_error` 映射 `failure`，`success` 映射 `success`：`v24/host/line_json.py:292-298`；错误帧键集和 `{code,message}` 形状由 ABI 固定在 `docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:565-571`。

结论：这两个映射在 **logical outcome class** 上可用 neutral `responded_ok`/`responded_error` 表达，但不是端到端 exact。原因：

1. V25 exact-wire input digest、artifact/descriptor approval 与 V24 semantic canonical request digest/adapter manifest 不是同一对象（见 §7）；
2. stderr truncation 与 cleanup/residual debt 在两侧语义不同；
3. V24 effect outcome 还带 physical claim token 与 DB effect state，而 V25 outcome 不带这些物理状态；
4. meta 只有单向子集，不是一般兼容。

### 5.3 `send_uncertain`

V24 ABI 明确 `unknown` 不是 failure，覆盖 EOF、坏 JSON、额外帧、stdout/stderr 超限、timeout、非 0/3 exit 等：`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:581`。V24 实现把 timeout/stdout/stderr limit/abnormal exit/坏帧全部构造为 `unknown`：`v24/host/line_json.py:284-298`。

V25 `send_uncertain` 同样表示不能证明未发生且无完整有效响应；unknown 零自动重试是设计硬 invariant。逻辑上可经 neutral `uncertain` 对应 V24 `unknown`，但这不是“外部未发生”的证明，也不是两个运行时分类策略等价（尤其 stderr，见 §6.1）。

### 5.4 `known_not_sent`

V25 pre-spawn invalid 与 spawn-not-started 都分类为 `KnownNotSent`：`v25/process/src/classify.rs:67-82`；core 状态机也允许 `CLAIMED` 在外呼前失败且无动作证据时 settle 为 `KnownNotSent`：`v25/core/src/state.rs:81-111`。

V24 没有统一精确 `not_sent` 终态。`line_json.run` 对 pre-spawn rejection 是抛 `LineJsonPreflight`，而不是返回一个独立 outcome class：`v24/host/line_json.py:301-307`。tool v2 把 `AdapterNotFound`/`LineJsonPreflight` 转成 failure：`v24/host/plugins.py:232-235`；resource prepare/release preflight 也转 failure：`v24/host/plugins.py:297-314`；inspect preflight 也转 failure/observed unknown：`v24/host/plugins.py:326-338`。同时 ABI 记录 pre-spawn 窗口已有 `dispatch_started` 时，崩溃恢复可能把“从未 spawn”的只读调用判成 unknown：`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:1028-1030`、`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:1370-1372`。

结论：`known_not_sent` 只能进入 neutral `not_sent`，并显式记录 semantic loss。不得静默折叠到 V24 `success`/`failure`/`unknown`；尤其不能因为某些 tool preflight 现在表现为 failure，就把它当统一 V24 终态。

### 5.5 manual/residual debt 正交性

V25 classification 在完整响应已取得但 cleanup 有 debt 时仍保留 `responded`，并把 cleanup debt 作为 annotation：`v25/process/src/classify.rs:90-130`。`ExternalOutcome` 注释也明确 manual/residual debt 不是额外 outcome：`v25/core/src/types.rs:474-475`。

V24 outcome class 没有同构的 manual/residual debt 正交字段；相关物理状态分散在 effect status、journal、worker settlement。seam 中 debt 只能作为 neutral annotation 随 outcome 一起保存，不得成为第四态，不得把 `responded_ok` 改成 debt outcome。

## 6. 具名不兼容差异

### 6.1 stderr 超限：V24 unknown vs V25 truncation annotation

V24 ABI：`stderr` 上限 16384 bytes，并把 stdout/stderr 超限列入 unknown：`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:578-581`。V24 process IO 在读取超过 limit 时置 `limited`、kill process group：`v24/host/process_io.py:140-158`；v2 classifier 把 `stderr_limited` 直接映射为 `_unknown("stderr_limit")`：`v24/host/line_json.py:284-289`。

V25 profile 相反：`stderr` 最多保留 16 KiB，`read_stream` 超 cap 后只置 `over_cap`、保留 cap 字节并继续读，不在这个函数中 kill：`v25/process/src/spawn_unix.rs:454-486`；分类器把 `stderr_truncated` 作为字段透传，合法 success 仍是 `RespondedOk`：`v25/process/src/classify.rs:83-133`，测试意图也固定在 `v25/process/src/classify.rs:223-232` 与 `v25/process/src/spawn_unix.rs:690-707`。V25 设计把这列为与 V24 的具名差异：`docs/designs/v25-external-execution-core-design-2026-12-06.md:277-284`、`docs/designs/v25-external-execution-core-design-2026-12-06.md:340-351`。

结论：stderr truncation 的“同观察等价”是 **unsupported**。若一个 V25 valid response 带 `stderr_truncated`，它可以 neutral 映射为 `responded_ok`，但必须保留 `stderr_truncated` annotation；不得映射为 V24 `unknown` 分类，也不得声称两侧运行时分类策略相同。

### 6.2 meta：V24 object-meta 宽松输入 vs V25 wall_ms-only

见 §4.2。V24 transport 层接受任意 object meta；V25 只接受缺失/空对象/恰 `wall_ms` 非负 safe integer。fixture `E4A-SEAM-007` 同时包含 positive subset 与 negative widening cases：空对象、`wall_ms_only` 两侧皆接受；`extra_key`、`negative_wall_ms`、`wall_ms_wrong_type` V24 transport 接受但 V25 拒绝；非 object 两侧都拒绝。结论是 arbitrary object-meta widening **unsupported**，只存在 §4.2 的单向 exact subset。

### 6.3 invoke-only：prepare/release/inspect unsupported

V24 ABI 定义 prepare/release 请求键集为 `{v,operation,reservation,args}` 且不得带 `tool`，inspect 使用 `install_id,target`：`docs/designs/v24-tool-plugin-abi-v1-2026-10-30.md:543-555`；实现中 `OPERATIONS`/`V2_OPERATIONS` 都是 `prepare/invoke/release/inspect`：`v24/host/line_json.py:42-43`，resource lifecycle 使用这些操作并产生资源 receipt：`v24/host/worker.py:36-38`、`v24/host/worker.py:1295-1348`。

V25 profile id 是 `v25-process-invoke-v1`：`v25/process/src/descriptor.rs:14-18`；request decode 强制 `operation="invoke"`：`v25/process/src/frame.rs:127-130`。base profile 不提供对端幂等/inspect，设计也明示 profile 是 invoke 子集而非 V24 别名：`docs/designs/v25-external-execution-core-design-2026-12-06.md:277-284`、`docs/designs/v25-external-execution-core-design-2026-12-06.md:299-301`。

结论：V24 `prepare`/`release`/`inspect` 在 V25 invoke-only profile 中 **unsupported**。不得隐式降级成 invoke；不得用 resource receipt 模拟 V25 ExecutionRecord/Permit。

## 7. frame/args/digest 差异

### 7.1 args closure

V24 `build_frame_v2` 只要求 `args` 是 dict：`v24/host/line_json.py:164-171`，然后每次由 `canonical.compact_json` 重序列化：`v24/host/line_json.py:178-185`。V24 descriptor 是 tool/plugin ABI descriptor：顶层 `{v,tool}`，tool 内包含 parameters/output_schema/render/limits/concurrency/replay_class/annotations：`v24/host/descriptor.py:40-65`，并在固定顺序下校验闭集、schema、renderer、limits 等：`v24/host/descriptor.py:217-311`。

V25 args 规则更窄：descriptor 的 `args_schema.properties` 必须含 `input`，`required` 必须含 `input`：`v25/process/src/descriptor.rs:143-160`；`validate_args` 拒绝未声明键、缺 required key 或类型不匹配：`v25/process/src/descriptor.rs:177-198`。V25 frame decode 对 args 调 descriptor 校验：`v25/process/src/frame.rs:137-140`。

结论：顶层 frame key closure exact，但 args mapping 只能 neutral。V24 arbitrary object args 不是 V25 compatible；V25 `input` 是保留必需键；descriptor 对象也不是同一层级的合同。

### 7.2 digest 输入不同

V24 canonical helper用 sorted compact JSON，`compact_json` 是 canonical `J` bytes：`v24/host/canonical.py:200-205`；strict decode 拒绝 duplicate key、`-0`、float、非法常量和 unsafe integer：`v24/host/canonical.py:215-250`。journal 的 `request_digest` 是对语义 JSON canonical text 的 SHA-256：`v24/host/journal.py:64-73`，worker 对 `effect["request"]` 计算该 digest：`v24/host/worker.py:1066`。

V25 executor constructor 先编码 exact request wire，再对 exact wire bytes 计算 `input_bytes_sha256`：`v25/process/src/profile.rs:66-78`；preflight 要求 record digest 等于 exact invoke wire digest：`v25/process/src/profile.rs:156-157`。V25 设计要求 exact wire bytes，语义 JSON 重新规范化不能替代 exact bytes：`docs/designs/v25-external-execution-core-design-2026-12-06.md:246-251`。

结论：即使两侧都使用 canonical JSON，digest 输入域也不同。V24 的 semantic request digest 不能当作 V25 exact wire/input digest；byte parity 不成立。

## 8. claim/permit/ExecutionRecord adapter gap

V24 external effect status 闭集是 `ready/claimed/succeeded/failed/unknown/cancelled`：`v24/host/worker.py:337-343`。claimed effect 必须有合法 claim token 和带时区 lease：`v24/host/worker.py:353-361`。claim token 形状恰为 `{attempt,fence,owner}`，且 attempt/fence 为整数、fence ≤ attempt、owner 非空：`v24/host/worker.py:363-375`。claim path 先 RPC，再要求 disposition committed、重读 effect 并比对 token：`v24/host/worker.py:526-559`、`v24/host/worker.py:1046-1077`。settle 使用同一 token：`v24/host/worker.py:1491-1509`。

V25 `ExecutionRecord` 是可持久重读身份对象，字段包括 execution/attempt/idempotency/original fence-owner/artifact/input digest/budget/deadline/retry policy：`v25/core/src/types.rs:215-270`；ticket digest 从 canonical ExecutionRecord bytes 派生，而 ExecutionRecord 本身不含 ticket_digest：`v25/core/src/types.rs:321-348`。`DispatchPermit` 是临时 single-use capability，非 Clone、非 serde、无 public constructor，字段包括 record digest、captured fence、authorization expiry、consumed boundary id、permit id：`v25/core/src/types.rs:386-450`；只有 `LedgerPort::claim` 返回 permit，`commit_boundary` 原子消费：`v25/core/src/ports.rs:14-19`、`v25/core/src/ports.rs:58-62`。

结论：二者只有概念相似词（attempt/fence/owner/boundary），没有一一物理映射：

- V24 token 是数据库 effect claim state 的三元组；
- V25 permit 是进程内 single-use capability，不可序列化、不可跨重启恢复；
- V24 effect status 不是 V25 core ledger state；
- V24 `claim` outcome envelope不是 V25 `DispatchPermit`；
- V25 `ExecutionRecord` 不携带 V24 physical effect id/claim token。

因此 `E4A-SEAM-010` 将其列为 **unsupported adapter gap**。任何未来物理 adapter 都需要新的 owner 授权、新的设计和单独实施计划。

## 9. 旧 V25 stale reference 复核

按计划 §5.6，从仓库根重跑：

```bash
rg -n "v25-(execution-host-core|process-backend-contract-v1|rust-control-pump)" -S .
```

本次复核：exit 0，60 个匹配行、24 个文件。`docs/reviews/v25-e1-closed-tasks-2026-12-07.md` 自身贡献 11 个 self-hit；扣除该 review 后与 E1 登记一致，为 49 行/23 文件。未修改任何命中文件。

### 9.1 仍为 stale 的 V26 下游引用

| 位置 | 状态 | 事实 |
|---|---|---|
| `v26/README.md:14-15` | **STALE** | 仍写 v26 只依赖旧 `v25-execution-host-core-2026-12-03.md` 与 `v25-process-backend-contract-v1-2026-12-03.md` 两份合同。 |
| `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:177` | **STALE** | 仍写 process body 使用旧 `v25-execution-host-core` 三态/fencing/deadline/恢复纪律和旧 `v25-process-backend-contract-v1` profile。 |
| `v26/designs/agent-foundation-postgres-pgwasm-2026-12-03.md:229` | **STALE** | 仍写事务外执行遵守候选 `v25-execution-host-core`、process backend 遵守候选 `v25-process-backend-contract-v1`。 |
| `v26/integration-debt.md:62` | **STALE** | 仍以旧 `v25-execution-host-core` 的非目标条文描述当前集成债务边界。 |

这些命中构成 5 个匹配行、4 个逻辑 stale sites（README 两行是同一个合同引用）。本报告只登记，不擅自修改；如需清理，需要单独 owner/文档线授权。

### 9.2 允许的当前/历史引用

- `docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md:122` 已把 process body wire 纪律指向新 `v25-external-execution-core-design-2026-12-06.md`；`:392` 明示旧 `v25-execution-host-core` / `v25-process-backend-contract-v1` 已降为历史参考。这是允许的当前下游引用。
- 其余命中位于新设计自身导航、archive index、已归档旧设计/计划/review、旧 `v25/gate` 资产、历史分析/investigation 或 E1 review 的扫描登记；只要保持 `ARCHIVED`/`SUPERSEDED`/`REFERENCE`/扫描证据语义，不构成本 E4a 的阻塞。
- 本轮没有 silently rewrite 任何历史文档。

## 10. 最终结论

E4a 可以记为 **complete/pass_green**，含义仅限：

1. `v25/seam-v24` checker、fixtures、README、conformance artifacts 均已落盘；
2. 10/10 seam vectors pass；
3. 10/10 negative mutations 被拒绝；
4. `R-SEAM-V24` coverage complete；
5. exact/neutral/unsupported 映射已按上文冻结；
6. stderr 超限与 meta 两个具名差异均有 positive/negative fixture 证据；
7. 旧 V25 stale references 已复核，V26 下游 stale references 仍存在且未修改。

这不是 V24 生产接缝批准，不是 V26 production seam 启动批准，也不是物理 adapter 设计。E4b 仍必须等待计划和 owner 明确的 V26 Fiber/启动门槛。
