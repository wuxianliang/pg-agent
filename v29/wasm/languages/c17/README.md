# V29 G6-2 C17 正式语言树

本目录是 G6-2 的 **C17 正式语言树**：一个零 import、无 WASI、无 libc 的 freestanding
C17 guest，实现冻结的 `pgagent:fiber-core@1.0.0#fiber` world，并按
`docs/designs/v29-g6-guest-contract-2026-12-28.md` §4 / §4.6 的
`v29-harness-envelope-v1` 合同返回 **完整 canonical CBOR response**。

- 状态：G6-2 的 C17 语言树落地（build + 离线向量验证）；**不是 G6 PASS**，不是
  G6-S1 PASS，不是 live G5 证据，不授权 production activation。
- 基线：`main` / `b1f63b71…`（G6 基线），G6-1 已闭合，G6 vectors 为
  `v29/wasm/vectors/**`（`v29-g6-vectors-v1`）。
- 语义 id：`g6-dispatch-u53-v1`（合同 §4.6 冻结的确定性 dispatch 测试语义）。
- 相邻语言树：`v29/wasm/languages/rust/`（G6-2）、`v29/wasm/languages/moonbit/`（G6-3）。

---

## 1. 目录结构

```text
v29/wasm/languages/c17/
  README.md
  build.sh              # fail-closed、离线、确定性的两轮构建入口
  toolchain.lock        # clang / wasm-tools（+ self-test wasmtime）版本与二进制 SHA-256
  src/guest.c           # 唯一 guest 源文件（parser + response encoder + canonical ABI）
  wit/expected.wit      # 与 G5 contract expected.wit 逐字节相同（构建时 cmp 校验）
```

本目录**不包含**任何生成二进制；`*.wasm` 只写入 `OUT_DIR`（默认 `v29/.scratch/`，
已 gitignore）。

## 2. 构建

```bash
# 默认 OUT_DIR=v29/.scratch/g62-c17/build
v29/wasm/languages/c17/build.sh

# 显式 OUT_DIR（四种写法等价）
OUT_DIR=/tmp/c17-build v29/wasm/languages/c17/build.sh
v29/wasm/languages/c17/build.sh /tmp/c17-build
v29/wasm/languages/c17/build.sh --out-dir /tmp/c17-build
v29/wasm/languages/c17/build.sh --out-dir=/tmp/c17-build
```

`OUT_DIR` 内恰好发布四个文件：

| 文件 | 内容 |
|---|---|
| `core.wasm` | clang 产出的 core module（componentization 之前） |
| `component.wasm` | `wasm-tools component new` 产出、**尚未**追加 `pgagent:component` 的 component |
| `declared.wasm` | 最终 component，含 canonical `pgagent:component` declaration section |
| `build.json` | 确定性元数据：路径、字节数、SHA-256、toolchain、gates |

构建行为：

1. 校验 `toolchain.lock` 的版本字符串与二进制 SHA-256（clang、wasm-tools），任何 drift 直接失败；
2. `cmp` 校验 `wit/expected.wit` 与 G5 contract `expected.wit` 一致；
3. 校验 canonical declaration 的字节数（236）与 SHA-256（锁定值）；
4. 做**两轮互相独立的 clean build**（各自独立 work dir），比较 `core/component/declared`
   的 SHA-256、declared 字节数与 core memory type；不一致即失败；
5. 只有全部 gate 通过后才把 round-1 的产物发布到 `OUT_DIR`，`build.json` 最后落盘；
6. 失败时不发布任何产物（临时文件与 work dir 在 trap 中清理）。

构建是**离线**的：不访问网络、不调用包管理器/数据库/host runtime。执行的工具只有锁定的
clang、wasm-tools，以及仅用于验证 `build.json` 可被解析的 `python3`（不影响产物字节）。
构建产生的临时目录位于 `OUT_DIR/.c17-build-work.<pid>`，退出前删除，因此脚本只写 `OUT_DIR`。

退出码：`0` 全部 gate 通过；`1` FAIL（fail-closed）。

## 3. 工具链

`toolchain.lock`（`schema = "v29-c17-toolchain-lock-v1"`）锁定：

| 工具 | 版本 | SHA-256（本机二进制） |
|---|---|---|
| clang | `Homebrew clang version 23.1.6` | `868307cf1f26e59a9c18a278a71fb43d4704fc157b982f30345958baa4a43f78` |
| wasm-tools | `wasm-tools 1.264.0` | `57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518` |
| wasmtime（**仅离线 self-test**，build.sh 不调用） | `wasmtime 51.0.0` | `eb3dfa564000cfea3cf6829b6c0834f2cc4bc3d90c240303ccfff0ab0868d896` |

工具路径可通过 `CLANG` / `WASM_TOOLS` 覆盖，但覆盖后仍必须与锁定版本和 SHA-256 完全一致，
否则构建失败。除这两个工具（以及仅做 `build.json` 解析校验的 `python3`）之外，任何其它工具
（node/python sidecar、WASI runtime、包管理器）都不参与构建。

## 4. 合同映射

### 4.1 入口

```text
step(input: list<u8>) -> result<list<u8>, string>
```

`input` 是**完整 canonical `v29-harness-envelope-v1` request CBOR**（合同 §4.1/§4.2），
不是裸 step bytes；返回的 list 是**完整 canonical response CBOR**（§4.3）。

canonical ABI tuple（与
`v29/tests/fixtures/harness_dispatch/c17/src/normal.c` 的已证 recipe 相同）：

```text
+0 i32 discriminant (0 = ok, 1 = err)
+4 i32 payload pointer
+8 i32 payload length
```

core module 导出 `memory` / `cabi_realloc` / `step`；component 层面只导出 `step`，
imports 为 0。

### 4.2 request 解析（严格，不做“尽力解析”）

| 规则 | 实现 |
|---|---|
| 顶层 | 非空 definite-length CBOR map，key 必须是 UTF-8 text |
| 长度 | 只接受 definite length；indefinite 直接拒绝 |
| 整数 | 只接受 unsigned（major 0）；shortest form；拒绝负整数/float/tag/null/bool |
| key 顺序 | 按 encoded-key order（先 text-key 编码长度，再字典序）严格递增 |
| 重复 key | 同一 map 内重复即拒绝（顺序检查的下界相同） |
| 未知 key | 所有层级拒绝（closed schema） |
| 末尾 | 拒绝 trailing bytes |
| 文本 | 严格 UTF-8（拒绝 overlong、surrogate、>U+10FFFF） |
| 文档上限 | ≤1,048,576 B，且 ≤`budget.input_bytes` |

closed schema（key 必须按下列顺序出现；`state` 可选，位置固定）：

```text
v, call, kind, assoc, [state], expect, harness
  call:   op, key, input, budget
  budget: fuel, depth, input_bytes, memory_bytes, output_bytes, table_elements
  assoc:  fence, [run_id], attempt, fiber_id, effect_id, episode_id, [generation], harness_attempt_id
  state:  bytes, revision
  expect: output_schema_version
  harness: build_id, abi_version, logical_artifact_id
```

字段约束（与 `v29.runtime.harness_protocol` 的 Host 侧校验口径一致，但 guest 只返回闭集
guest 错误码）：

- `v == 1`；`kind == "dispatch"`；`expect.output_schema_version == 1`；
- `harness.abi_version == "pgagent:fiber-core@1.0.0#fiber"`；`build_id`/`logical_artifact_id`
  为 lowercase canonical UUID（S1 必填 `build_id`）；
- `assoc`：`harness_attempt_id`/`effect_id`/`episode_id`/`fiber_id` 为 UUID，
  `effect_id != 零 UUID`，`attempt` 为 1..Uint53，`fence` 为 0..Uint53 且 `fence <= attempt`，
  `run_id`/`generation` 条件成对（Host 生成的 run-scoped request 会带这两个键）；
- `call.key`：1..256 UTF-8 bytes，无控制字符（含 C1），无首尾 ASCII 空白；
- `call.op`：1..128 UTF-8 bytes；
- `call.input`：bstr，≤1 MiB；
- `budget`：`depth == 1`、`1 <= fuel <= 1,000,000,000`、`1 <= input_bytes <= 1,048,576`、
  `1 <= memory_bytes <= 16,777,216`、`1 <= output_bytes <= 1,048,576`、
  `0 <= table_elements <= 1,024`；
- `state`（可选）：`revision` 为 Uint53，`bytes` ≤65,536 B（baseline dispatch 只做结构校验，
  不产出也不回显 state）。

任何不符合上述规则的数据都返回 disposition `error` / `error.code = "invalid_input"`，
`detail` 为固定的公开安全字符串（见 §5.3）。

### 4.3 response 构造

- 成功：`{v:1, output:<bstr>, disposition:"ok"}`，key 顺序 `v, output, disposition`，
  **不带** `state` / `usage` / `inverse_hint`（baseline guest 无时钟，不假定 fuel introspection）。
- 拒绝/错误：`{v:1, error:{code, detail}, disposition:"error"|"refused"}`，
  key 顺序 `v, error, disposition`，error 内为 `code, detail`。

guest 层错误也通过**成功的 canonical ABI `result`** 返回（discriminant `0`，payload 是
canonical CBOR response）。ABI `err`（discriminant `1`）只为“连 response 文档都编码不出来”
的内部不一致保留，正常路径不可达。

## 5. 冻结语义（§4.6，`g6-dispatch-u53-v1`）

### 5.1 成功路径

`kind == "dispatch"`、`call.op == "invoke"`、`call.input` 恰为 **8 字节 big-endian 无符号
N**，且 `N <= 9,007,199,254,740,991`（Uint53）时：

- business output bytes（UTF-8、compact、无尾随 LF、十进制无前导零）：

  ```json
  {"output":{"value":N},"status":"ok","usage":null}
  ```

- L2 response（canonical CBOR，`usage` 省略）：

  ```text
  a3 61 76 01 66 "output" 58 <len> <business JSON> 6b "disposition" 62 "ok"
  ```

### 5.2 拒绝路径

| 条件 | disposition | error.code | error.detail |
|---|---|---|---|
| `call.op != "invoke"` | `refused` | `unsupported_operation` | `operation is not supported by the G6 baseline guest` |
| `call.input` 长度 ≠ 8（7/9 等） | `error` | `invalid_input` | `call.input must be exactly 8 bytes` |
| `N > Uint53`（如 2^53） | `error` | `invalid_input` | `call.input exceeds Uint53` |
| 其它 malformed/invalid request | `error` | `invalid_input` | §5.3 的固定 detail |

前三条 detail 与 `v29/wasm/vectors/{golden,abi-negative}.json` 的 response 字节**逐字节一致**。

### 5.3 `invalid_input` detail 常量

guest 只使用下列固定字符串（公开安全、无 Host/authority 错误码、无路径/凭据/堆信息）：

```text
request document must not be empty
request document exceeds the 1 MiB document limit
malformed CBOR item
non-canonical CBOR encoding
trailing bytes after request document
request must be a definite-length CBOR map
CBOR map has too many entries
field must be a CBOR text value
field must be a CBOR byte string value
text value is not valid UTF-8
unexpected, duplicate, or out-of-order map key
request is missing a required field
field has the wrong CBOR type
v must be exactly 1
kind must be dispatch
harness.abi_version is not pgagent:fiber-core@1.0.0#fiber
identifier is not a lowercase canonical UUID
assoc.attempt is not a positive Uint53
assoc.fence must not exceed assoc.attempt
assoc.generation is not a Uint53
assoc.run_id and assoc.generation must appear together
call.key must be 1..256 UTF-8 bytes without control characters or surrounding whitespace
call.op must be 1..128 UTF-8 bytes
budget.depth must be exactly 1
budget.fuel is outside the frozen ceiling
budget.input_bytes is outside the frozen ceiling
budget.memory_bytes is outside the frozen ceiling
budget.output_bytes is outside the frozen ceiling
budget.table_elements is outside the frozen ceiling
state.bytes is outside the frozen state limit
state.revision is not a Uint53
expect.output_schema_version must be exactly 1
request document exceeds budget.input_bytes
call.input must be exactly 8 bytes
call.input exceeds Uint53
```

## 6. 资源与实现边界

| 项 | 值 |
|---|---|
| component bytes（含 declaration） | **11,453**（ceiling 65,536） |
| core module bytes | 10,926 |
| linear memory | min 19 pages (1,245,184 B)，max **256 pages = 16,777,216 B**（`-Wl,--max-memory` 写进 memory type） |
| table | 无（0 elements） |
| imports | 0（无 WASI / host / 其它 component import） |
| exports | component：`step`；core：`memory`/`cabi_realloc`/`step` |
| 静态堆 | 1,088 KiB bump allocator（1 MiB request + response slack） |
| 文档上限 | 1,048,576 B |
| 位数/除法 | 无 libc、无 64-bit 除法 libcall（十进制转换用 shift-subtract） |

实现注记：

- **零依赖**：`--target=wasm32 -O2 -nostdlib -fno-builtin -Wall -Wextra -Werror`；无 `memcpy`/
  `memset`/`malloc`/WASI/stdio，64-bit 运算只用 wasm 原生指令。
- **静态堆是单调的**：`cabi_realloc` 只做 bump 分配。G5 每次调用创建 fresh Store/Instance
  （合同 §4.4），因此正常路径每次从 0 开始；同实例内重复调用会累计消耗堆，超出 1,088 KiB
  会 trap（fail-closed）。需要重复执行时（如 vector 的 `repeat_count`）应使用新实例/新进程。
- **`cabi_realloc` 防御**：非 2 的幂 align、超过 `HEAP_CAP` 的请求、越界指针都 `unreachable`，
  不做静默截断。

## 7. 离线验证（self-test）

`build.sh` 不调用 wasmtime。下面的 recipe 用锁定版本的 wasmtime CLI 直接跑最终 component：

```bash
OUT=/tmp/c17-build
wasm-tools validate "$OUT/declared.wasm"
wasm-tools component targets v29/wasm/languages/c17/wit/expected.wit \
  --world fiber "$OUT/declared.wasm"

# 把 vector 的 request bytes 变成 wasmtime 的参数并取回 guest output bytes
python3 - <<'PY'
import base64, json, subprocess
case = json.load(open("v29/wasm/vectors/golden.json"))["cases"][7]
req = base64.b64decode(case["request"]["data"])
arg = "step([" + ",".join(str(b) for b in req) + "])"
out = subprocess.run(
    ["/opt/homebrew/bin/wasmtime", "run", "--invoke", arg, "/tmp/c17-build/declared.wasm"],
    capture_output=True, text=True, check=True).stdout
produced = bytes(int(v) for v in out[out.index("[")+1:out.rindex("]")].split(",") if v.strip())
print("matches vector response:", produced == base64.b64decode(case["response"]["data"]))
PY
```

G6-2 本机实测（`declared.wasm` = `1b54f4b4…`）：

| 组 | 结果 |
|---|---|
| `golden.json` dispatch cases（含 `repeat_count=3` 的 repeat case） | **9/9** response 字节逐字节相等；repeat 三次调用字节稳定 |
| `golden.json` disposition examples | 3/3 producible（`ok`/`error`/`refused`）一致；`unknown` 是闭集编码样例（`baseline_producible=false`），baseline guest 不产出 |
| `abi-negative.json` `layer=="guest"` | **4/4** response 字节逐字节相等（7 字节、9 字节、2^53、unsupported op） |
| mutated requests（错 v、trailing、duplicate、非 canonical 顺序、非 shortest uint、负整数、float、null、tag、数组、非 text map key、非法 UTF-8、truncated、empty、indefinite、未知字段、budget 越界、run_id/generation 不配对、fence>attempt、错 ABI、大写 UUID、key 首尾空白、`state` 位置错误 等） | **31/31** 全部 fail-closed（`error/invalid_input`；`unsupported_operation` 为 `refused`），另有 2 项额外检查（冻结 detail 字节、三次运行确定性）通过；其中 30/31 同时被 Host `harness_protocol` codec 拒绝，`unsupported_operation` 是唯一 Host 接受、guest 拒绝的层归属样例 |
| 两轮独立 clean build | `core`/`component`/`declared`/`build.json` **逐字节相同** |
| declaration（`pgagent:component`） | 1 个 section，236 B，`sha256=f5b67b6a…`；`v29.wasm.pgagent_wasm.admission.parse_declaration` 通过，imports `[]`，exports `["step"]` |
| `wasm-tools validate` / `component targets` | OK / OK |

digest 坐标（两轮一致）：

```text
core.wasm       0e6e4c3173dfeef9d15ab9b136a8574ed44a59ec303f28d109ec853433e929c7  10,926 B
component.wasm  889fafae89e22f86d1268a770c7393cdc213eadcc10a41c54a4f65ac4787c044  11,196 B
declared.wasm   1b54f4b4fb5f7742c697b0ae48465973a0b857439c25215f3240017e125d1b5b  11,453 B
declaration     f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c     236 B
src/guest.c     155c76715b384a3fb8675703e02c0ca66b4ec694108f6175378405ade2334dc3  29,237 B
wit/expected.wit 03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90    117 B
```

> `src/guest.c` 的 digest 以当前提交内容为准；若后续修改源码，重新跑 build.sh 并更新本节。

## 8. 限制与设计决定

1. **只实现 §4.6 的 baseline dispatch 语义**：`kind != "dispatch"` 与其它 kind 的 op 不是
   本 guest 的合同；按 §4.6.2，`kind != "dispatch"` 返回 `error/invalid_input`，而
   `kind="dispatch"` 下的非 `invoke` op 返回 `refused/unsupported_operation`。生产 handler
   的 op/schema 选择不在本树范围。
2. **`state` 只做结构校验**：baseline dispatch 不读也不写 state，因此 response 省略 `state`。
3. **`usage` 省略**：S1 guest 不假定有时钟或 fuel introspection；自报 usage 只作诊断，
   不进入响应。
4. **`unknown` disposition 不可产出**：冻结语义没有 unknown 路径；`v29/wasm/vectors` 中的
   `DISP-UNKNOWN-01` 只是闭集编码样例。
5. **堆单调 + 每实例 fresh**：见 §6。不要在同一实例上反复调用后期待堆被回收。
6. **只有 guest 层错误码**：不会返回 `stale_claim`、`approval_invalid`、`executor_unwired`
   等 Host/authority 错误码；Host 更早层的拒绝不属于本 guest 的证据。
7. **不引入 WASI/host import/sidecar**：组件类型里没有 import，构建也不链接 WASI。

## 9. 明确不声明

- 不声明 G6 PASS、G6-S1 PASS 或任何 gate PASS；
- 不声明 live G5 / Wasmtime host / PostgreSQL 执行证据（本目录只做构建与离线 CLI 自测）；
- 不声明 C17/Rust/JS-TS 语言最小集已完成（JS/TS 仍为 S1 NO-GO，见 G6 baseline audit）；
- 不声明 production activation、shared prefix 写入或冻结 SQL 变更；
- 不把 `preflight-step-v1` / 裸 `step(bytes)` / `input || ":g6"` 当作 G6 语义。
