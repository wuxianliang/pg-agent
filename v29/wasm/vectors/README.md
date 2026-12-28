# V29 G6 正式向量 / G6 vectors (G6-1-04)

本目录是 **G6-1-04** 的正式 `v29/wasm/vectors/**` corpus 与确定性生成器。它把
G6 guest 合同（`docs/designs/v29-g6-guest-contract-2026-12-28.md` §4.6）冻结成
可机器校验的 `v29-harness-envelope-v1` request/response 字节与负例分类。

> **定位：vector contract lock。**
> not G6 PASS / 不是 G6 PASS，不是 live G5 证据，不是 C17/Rust/MoonBit 语言树证据，不激活
> production。生成与校验过程不连接数据库、不访问网络、不调用 Wasmtime、不读取
> 任何私有路径或原始日志。

## 1. 文件

| 文件 | 作用 |
|---|---|
| `build.py` | 确定性生成器；只写 `--out-dir`，默认本目录 |
| `golden.json` | 9 个 dispatch 正例（8 个必需 N + 1 个重复调用）+ 4 个 closed disposition 响应样例 |
| `abi-negative.json` | 34 个负例/声明：Host request codec+schema、guest、Host response codec+schema、G5 ABI/resource 边界 |
| `probes.json` | **revision 2**：3 个 formal-tree probe 定义（`g6.unknown` / `g6.trap` / `g6.denied`）及其 expected Host/effect 语义 |
| `manifest.json` | baseline、schema/protocol/ABI 标识、文件 SHA-256、分类计数、required case IDs、limits、非声明清单、revision 2 probe baseline |

`manifest.json` 对 `golden.json`、`abi-negative.json` 与 `probes.json` 计算 SHA-256；
manifest 自身不进入任何 digest（无自引用、无不可能的 digest）。`build.py` 的 SHA-256
记录在 `manifest.generator.sha256`，corpus 因此与生成器版本绑定。

**Revision 2 说明（2026-12-28）：** `golden.json` 与 `abi-negative.json` 的 revision 1
baseline 字节保持不变；`probes.json` 追加 formal-tree probe ops。`golden.json` 中
`DISP-UNKNOWN-01` 的 `baseline_producible=false` 仍是 revision 1 历史事实；revision 2
在 `probes.json` / contract §4.6.1 定义 `g6.unknown` 等 test-only probe ops，二者不互相
覆盖。probe ops 仅用于 G6 测试语义，不是 production handler 操作。

## 2. 冻结语义（§4.6）

- `kind=dispatch`，`call.op="invoke"`，`call.key="slot:tools:main"`；
- `call.input` 恰为 **8 字节 big-endian 无符号整数 N**，`0 <= N <= 9,007,199,254,740,991`；
- 成功时 business output 固定为 canonical S1 JSON（UTF-8、compact、键排序、无尾随 LF）：

  ```json
  {"output":{"value":N},"status":"ok","usage":null}
  ```

- 成功时 L2 response 为 canonical CBOR：`v=1`、`disposition="ok"`、`output` 为上述
  business bytes，`usage` 省略；
- 非法 `call.input` 长度/越界 N → guest `error/invalid_input`；不支持的 op →
  guest `refused/unsupported_operation`。Guest 只返回闭集错误码，不得返回 Host/
  authority 错误码。
- **Revision 2 probe ops**（`probes.json`；contract §4.6.1）：`g6.unknown` 返回 canonical
  envelope `unknown/outcome_unknown`；`g6.trap` 返回 canonical ABI trap；`g6.denied`
  返回 canonical ABI `Err("guest step denied")`。完整请求校验仍先执行；Host/effect 期望
  在 `probes.json` 中逐项记录。它们是 test-semantics only，不属于 production handler。

golden 覆盖 N = 0、1、42、255、256、65535、4294967295、9007199254740991；重复调用
case（N=7）`repeat_count=3`；8 字节二进制输入里显式包含 `0x00` 与 `0xff`
（N=255/65535/4294967295/9007199254740991）。不同 N 必须产生不同 business output
与不同 response digest。

> **Baseline 字段说明：** 本目录 `golden.json`、`abi-negative.json`、`probes.json` 与
> `manifest.json` 的 `baseline` 是 **revision-1 corpus baseline**（`g5h` 1–5,7–24、probe 25；
> source head `b1f63b71…`、contract head `ffc4eb47…`），为保持原文件历史字节。revision-2 的
> `probes.json` 与 `manifest.json` 另带 `revision2_baseline`：`g5h` 1–5,7–25、probe 26、
> contract revision 2。当前 live 证据使用后者；不要用 `baseline` 误判 revision-2 的 profile。

## 3. JSON schema 摘要

### 3.1 `golden.json`

顶层：`schema`、`schema_version`、`corpus_id`、`baseline`、`protocol`、`abi`、
`semantics`、`limits`、`cases`、`disposition_examples`、`counts`、`required_n`、
`required_tags`、`required_dispositions`。

每个 golden case：

| 字段 | 含义 |
|---|---|
| `id` | 稳定 ID（`GOLD-DISPATCH-N-<16 位补零>` / `GOLD-REPEAT-N-<...>`） |
| `category` / `semantics` / `tags` | `dispatch_ok` / `g6-dispatch-u53-v1` / tag 集合 |
| `n` | 十进制 N |
| `repeat_count` | 该 request 必须重复执行的次数（≥3 表示重复调用 case） |
| `input` | `input` bytes：`encoding=base64`、`length`、`sha256`、`hex` |
| `request` / `response` | canonical CBOR 的 base64/length/sha256 |
| `digests` | `request`/`response`/`input`/`output` 的域分隔 SHA-256 |
| `expected` | `layer=guest`、`disposition`、`response_keys`（闭集字段）、`usage=omitted`、`business_output`、`v25_label` |

`disposition_examples` 覆盖全部 closed disposition `ok`/`error`/`refused`/`unknown`，
每条带 `layer=guest`、`v25_label` 与 `baseline_producible`。`unknown` 是 revision 1
闭集编码样例（`baseline_producible=false`）：revision 1 的确定性 dispatch 语义没有
unknown 路径，所以它只锁定 canonical 编码与 V25 标签；revision 2 的 `g6.unknown`
probe 定义在 `probes.json`。

### 3.2 `probes.json`（revision 2）

顶层含 `schema`、`revision=2`、`semantics_id`、`guest_languages`、`cases`、
`required_case_ids` 与 `revision2_baseline`。三条 case：

- `PROBE-GUEST-UNKNOWN-01`：`call.op="g6.unknown"`，expected guest response 为
  canonical `unknown/outcome_unknown`；Host 期望 `send_uncertain`、withheld、
  `stop_recovery`、effect `unknown`、terminal `harness.unknown`。
- `PROBE-GUEST-TRAP-01`：`call.op="g6.trap"`，expected ABI trap；Host 期望
  `responded_error/guest_trap`、withheld、`continue`、effect `failed`、terminal
  `harness.settled`。
- `PROBE-GUEST-DENIED-01`：`call.op="g6.denied"`，expected ABI Err
  (`guest step denied`)；Host 期望 `responded_error/guest_denied`、withheld、
  `continue`、effect `failed`、terminal `harness.settled`。

每条还记录 `execute_calls=1`、`receipts_delta=1`、`t2_commits=1` 与 duplicate/replay
期望。`verification_state=defined_not_live`；真实 live 结果由 `test_multilang_live.py`
采集，不能把本文件当作 live 证据。

### 3.3 `abi-negative.json`

顶层：`schema`、`schema_version`、`corpus_id`、`baseline`、`protocol`、`abi`、
`limits`、`layers`、`g5_reject_classes`、`required_layers`、
`required_boundary_dimensions`、`cases`、`counts`。

`layer` 闭集与期望结果：

| layer | case 数 | 形态 | `verification_state` |
|---|---|---|---|
| `host_request_codec` | 4 | malformed / noncanonical / duplicate key / trailing bytes | `verified_offline` |
| `host_request_schema` | 6 | unknown field、missing field、invalid type、invalid value、unsupported version、input budget | `verified_offline` |
| `guest` | 4 | 7 字节、9 字节、N=2^53、unsupported op | `declared_not_live` |
| `host_response_codec` | 1 | response trailing bytes | `verified_offline` |
| `host_response_schema` | 8 | invalid/missing disposition、unknown field、ok 无 output、error 无 error、error 带 output、错 error code、错 error kind | `verified_offline` |
| `g5_admission` | 4 | component >65,536、host/WASI import、缺 step export | `declared_not_live` |
| `g5_executor` | 7 | memory、table、fuel、input、output、serialization、depth | `declared_not_live` |

- `verified_offline`：在本机用真实 `v29.runtime.harness_protocol` 复现同一个
  `HarnessProtocolError.code`，不含 live 引擎。
- `declared_not_live`：只声明 expected layer 与 reject class，**未做 live 执行**。
  ABI/resource 边界不存放任何 component 二进制，只记录 boundary 要求与期望结果；
  `evidence_refs` 指向当前 G5 源码，gate 会核对 reject class 字面量确实出现在这些
  文件中，避免凭空造声明。

`g5_admission` 的 reject class 来自 admission（`binary_size_limit`、
`imports_mismatch`、`exports_mismatch`）；`g5_executor` 的 reject class 来自 executor/
firewall（`memory_exceeded`、`table_exceeded`、`fuel_exhausted`、`input_too_large`、
`output_too_large`、`depth_exceeded`）。memory/table/fuel 声明在 `notes` 里明确记录了
“预算超限先被 clamp 到 ceiling、真实拒绝发生在 guest 资源增长/燃料耗尽”的事实；depth
声明记录了 L2 层会先以 `invalid_value` 拒绝 `depth != 1`。

## 4. 复现

```bash
# 生成到默认目录（本目录）
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -B v29/wasm/vectors/build.py

# 两轮独立生成并逐字节比较
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -B v29/wasm/vectors/build.py --out-dir /tmp/g6-vectors-r1
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -B v29/wasm/vectors/build.py --out-dir /tmp/g6-vectors-r2
diff -ru /tmp/g6-vectors-r1 /tmp/g6-vectors-r2

# 独立 gate（校验 schema、digest、codec round-trip、负例错误码、两轮生成一致性）
uv run --frozen python v29/tests/test_multilang.py
```

`build.py` 不使用时间戳、随机数、网络或数据库；两轮生成必须字节一致。gate 只在
`TemporaryDirectory` 中生成，不改写本目录已提交的 corpus。

## 5. 明确不声明

- 不声明 G6 PASS、G6-1 PASS 或任何 live gate 通过；
- 不声明 `probes.json` 的 `defined_not_live` 记录是 live 证据；
- 不声明 live G5 executor / Wasmtime 执行证据（`live_g5_execution=false`）；
- 不声明 C17/Rust/MoonBit 语言树已存在或其 guest 行为已实测；
- 不声明 production activation 或 shared prefix 写入；
- 不把旧 preflight 的 `preflight-step-v1` / 裸 `step(bytes)` / `input || ":g6"` 语义
  当作 G6 语义：旧 corpus 只作为 schema 与分类方法的 seed，本目录的 request/response
  字节、business JSON 与 digest 全部重新生成，未复制任何旧 component 二进制。
