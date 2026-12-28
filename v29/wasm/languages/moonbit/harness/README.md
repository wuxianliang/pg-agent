# V29 G6-3 MoonBit envelope-v1 harness guest

本目录是 G6-3 的 **MoonBit 正式 envelope-v1 guest 模式**：在
`v29/wasm/languages/moonbit/**` 下新增一个**隔离模块** `pgagent/g6_harness`，
实现冻结的 `pgagent:fiber-core@1.0.0#fiber` world，并按
`docs/designs/v29-g6-guest-contract-2026-12-28.md` §4 / §4.6 的
`v29-harness-envelope-v1` 合同解析**完整 canonical CBOR request**、返回
**完整 canonical CBOR response**。

- 状态：G6-3 的 MoonBit envelope guest 落地（构建 + 离线向量/变异验证）。
  **不是 G6-S1 PASS / G6 PASS**，不是 live G5 证据，不授权 production
  activation。
- 语义 id：`g6-dispatch-u53-v1`（合同 §4.6 冻结的确定性 dispatch 测试语义）。
- H5c raw preflight 树（`../guest/**`、`../patches/**`、`../build.sh`、
  `../toolchain.lock`、`../README.md`、`../recheck.sh`、`../wit/expected.wit`）
  **保持逐字节不变**，本目录只新增文件。
- 相邻实现：`v29/wasm/languages/c17/`、`v29/wasm/languages/rust/`（G6-2 正式树）。

---

## 1. 目录结构

```text
v29/wasm/languages/moonbit/
  build_harness.sh                 # 新增：fail-closed、离线、确定性的两轮构建入口
  harness/
    README.md                      # 本文件
    toolchain.lock                 # 新增：moon/moonc + wasm-tools 1.264.0（+ 离线探针 wasmtime 51.0.0）
    guest/
      moon.mod                     # 模块名 pgagent/g6_harness
      gen/cabi/cabi.mbt            # 与 H5c 模板逐字节相同（含 H5b allocator 修复）
      gen/cabi/moon.pkg            # 与 H5c 生成包逐字节相同
      impl/bindings.mbt            # 与 H5c 生成 bindings 逐字节相同
      impl/impl.mbt                # 新增：envelope-v1 parser + response encoder + cabi_post_step
      impl/moon.pkg                # 只更新 import 路径为 pgagent/g6_harness/gen/cabi
```

`gen/cabi/cabi.mbt`、`gen/cabi/moon.pkg`、`impl/bindings.mbt` 是 H5c 模板的
**逐字节副本**（`build_harness.sh` 每次用 `cmp` 校验），因此 H5b 的两处修复继续生效：

1. `wasm_alloc` 分配 `size + 8`（匹配 8 字节头）并 `init_array8(ptr, size)`；
2. `cabi_post_step(retptr : Int)` 导出（post-return 释放 ABI buffer）。

本目录**不包含**任何生成二进制；`*.wasm`/`build.json` 只写入 `OUT_DIR`
（默认 `v29/.scratch/g63-moonbit/build`，已 gitignore）。

## 2. 构建

```bash
# 默认 OUT_DIR=v29/.scratch/g63-moonbit/build
v29/wasm/languages/moonbit/build_harness.sh

# 显式 OUT_DIR（四种写法等价）
OUT_DIR=/tmp/g63-out v29/wasm/languages/moonbit/build_harness.sh
v29/wasm/languages/moonbit/build_harness.sh /tmp/g63-out
v29/wasm/languages/moonbit/build_harness.sh --out-dir /tmp/g63-out
v29/wasm/languages/moonbit/build_harness.sh --out-dir=/tmp/g63-out
```

`OUT_DIR` 内**恰好**发布四个文件：

| 文件 | 内容 |
|---|---|
| `core.wasm` | moonc 产出的 core module（componentization 之前） |
| `component.wasm` | `wasm-tools component new` 产出、**尚未**追加 `pgagent:component` |
| `declared.wasm` | 最终 component，含 canonical `pgagent:component` declaration section |
| `build.json` | 确定性元数据：artifacts/toolchain/patch markers/declaration/gates |

构建行为：

1. 校验 `harness/toolchain.lock` 的版本字符串与二进制 SHA-256（moon、moonc、
   wasm-tools），任何 drift 直接失败；
2. `cmp` 校验 `wit/expected.wit` 与 G5 contract `expected.wit` 一致；
3. 校验 canonical declaration 的字节数（236）与 SHA-256（锁定值）；
4. 校验 C1/C2 patch markers（5 处）与 H5c 模板逐字节一致（`cmp` 3 个文件）；
5. 做**两轮互相独立的 clean build**（各自独立 work dir、`HOME`/`XDG_*`/`TMPDIR`、
   `--target-dir`），比较 `core/component/declared` 的 SHA-256、declared 字节数与
   core memory type；不一致即失败；
6. 只有全部 gate 通过后才把 round-1 的产物发布到 `OUT_DIR`，`build.json` 最后落盘；
7. 失败时不发布任何产物（临时文件与 work dir 在 trap 中清理）。

构建是**离线**的：`moon build --frozen`，可用时套 `sandbox-exec` 拒绝网络；执行的
工具只有锁定的 moon/moonc、wasm-tools，以及仅用于验证 `build.json` 可解析的
`python3`（不影响产物字节）。

退出码：`0` 全部 gate 通过；`1` FAIL（fail-closed）。

## 3. 工具链

`harness/toolchain.lock`（`schema = "v29-moonbit-g6-harness-toolchain-lock-v1"`）锁定：

| 工具 | 版本 | SHA-256（本机二进制） |
|---|---|---|
| moon | `0.1.20261218 (6ec65ea)` | `b9c71abae789c31d9695b2ae7ccf6bf8e0e1a2469ac5edbe889b18268d4f654f` |
| moonc | `v1.0.0-rc3+59b6157b9` | `153a10bf6f8c45f17b539d3ae830e2dcd487c429d787854280e3c31fbcf08bf3` |
| wasm-tools | `wasm-tools 1.264.0` | `57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518` |
| wasmtime（**仅离线探针**，build 不调用） | `wasmtime 51.0.0` | `eb3dfa564000cfea3cf6829b6c0834f2cc4bc3d90c240303ccfff0ab0868d896` |

`MOON_HOME` 默认沿用 H5c 的 `v29/.scratch/h5-moonbit/toolchain/moon-home`，可用同名
环境变量覆盖；覆盖后仍必须与锁定的版本与 SHA-256 完全一致。

**版本口径：** 离线探针用的 wasmtime 51.0.0 **不是** G5 live engine。G5 live engine
固定为 wasmtime **52.0.1**（`v29/wasm/pgagent_wasm/runtime_manifest.json`），不得把
51.0.0 写成 G5 live 证据。

## 4. 合同映射

### 4.1 入口

```text
step(input: list<u8>) -> result<list<u8>, string>
```

`input` 是**完整 canonical `v29-harness-envelope-v1` request CBOR**（合同 §4.1/§4.2），
不是裸 step bytes；返回的 list 是**完整 canonical response CBOR**（§4.3）。
canonical ABI tuple 沿用 H5c `bindings.mbt`（`+0` discriminant、`+4` ptr、`+8` len）。

core module 导出 `memory` / `step` / `cabi_realloc` / `cabi_post_step`；component 只导出
`step`，imports 为 0，`(post-return $cabi_post_step)` 已接线。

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
| 文档上限 | ≤1,048,576 B，且 ≤`budget.input_bytes`；depth ≤32、nodes ≤65,536 |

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

字段约束（与 C17 正式 guest 同口径）：

- `v == 1`；`expect.output_schema_version == 1`；
- `kind` ∈ 闭集 `dispatch / inverse / teardown / observe`；未知 kind 是
  `error/invalid_input`；
- `harness.abi_version == "pgagent:fiber-core@1.0.0#fiber"`；`build_id`/`logical_artifact_id`
  为 lowercase canonical UUID；
- `assoc`：`harness_attempt_id`/`effect_id`/`episode_id`/`fiber_id` 为 UUID，
  `effect_id != 零 UUID`，`attempt` 为 1..Uint53，`fence` 为 0..Uint53 且 `fence <= attempt`，
  `run_id`/`generation` 条件成对；
- `call.key`：1..256 UTF-8 bytes，无控制字符（含 C1），无首尾 ASCII 空白；
- `call.op`：1..128 UTF-8 bytes；
- `call.input`：bstr，≤1 MiB；
- `budget`：`depth == 1`、`1 <= fuel <= 1,000,000,000`、`1 <= input_bytes <= 1,048,576`、
  `1 <= memory_bytes <= 16,777,216`、`1 <= output_bytes <= 1,048,576`、
  `0 <= table_elements <= 1,024`；
- `state`（可选）：`revision` 为 Uint53，`bytes` ≤65,536 B（baseline dispatch 只做结构
  校验，不产出也不回显 state）。

任何不符合上述规则的数据都返回 disposition `error` / `error.code = "invalid_input"`，
`detail` 为固定的公开安全字符串（与 C17 正式 guest 的 detail 表一致）。

### 4.3 response 构造

- 成功：`{v:1, output:<bstr>, disposition:"ok"}`，key 顺序 `v, output, disposition`，
  **不带** `state` / `usage` / `inverse_hint`。
- 拒绝/错误：`{v:1, error:{code, detail}, disposition:"error"|"refused"}`，
  key 顺序 `v, error, disposition`，error 内为 `code, detail`。

guest 层错误也通过**成功的 canonical ABI `result`** 返回（discriminant `0`）。ABI `err`
（discriminant `1`）只为“连 response 文档都编码不出来”的内部不一致保留，正常路径不可达。

## 5. 冻结语义（§4.6，`g6-dispatch-u53-v1`）

| 条件 | disposition | error.code | error.detail |
|---|---|---|---|
| `kind == "dispatch"`、`call.op == "invoke"`、`call.input` 恰为 8 字节 big-endian N 且 `N <= 9,007,199,254,740,991` | `ok` | — | business JSON `{"output":{"value":N},"status":"ok","usage":null}` 放进 `output` bstr |
| `kind` 属闭集但非 `dispatch`，或 `call.op != "invoke"` | `refused` | `unsupported_operation` | `operation is not supported by the G6 baseline guest` |
| `call.input` 长度 ≠ 8 | `error` | `invalid_input` | `call.input must be exactly 8 bytes` |
| `N > Uint53` | `error` | `invalid_input` | `call.input exceeds Uint53` |
| 其它 malformed/invalid request | `error` | `invalid_input` | §4.2 的固定 detail |

成功 response 的 CBOR 字节形如：

```text
a3 61 76 01 66 "output" 58 <len> <business JSON> 6b "disposition" 62 "ok"
```

## 6. 离线验证（self-test）

`build_harness.sh` 不调用 wasmtime。下面的 recipe 用锁定的 wasmtime CLI 直接跑最终
component（**离线探针**，不是 G5 live）：

```bash
OUT=/tmp/g63-out
wasm-tools validate "$OUT/declared.wasm"
wasm-tools component targets wit/expected.wit --world fiber "$OUT/declared.wasm"

python3 - <<'PY'
import base64, json, subprocess
case = json.load(open("v29/wasm/vectors/golden.json"))["cases"][7]
req = base64.b64decode(case["request"]["data"])
arg = "step([" + ",".join(str(b) for b in req) + "])"
out = subprocess.run(
    ["/opt/homebrew/bin/wasmtime", "run", "--invoke", arg, "/tmp/g63-out/declared.wasm"],
    capture_output=True, text=True, check=True).stdout
produced = bytes(int(v) for v in out[out.index("[")+1:out.rindex("]")].split(",") if v.strip())
print("matches vector response:", produced == base64.b64decode(case["response"]["data"]))
PY
```

G6-3 本机离线实测（wasmtime 51.0.0 CLI 探针；**不是** G5 live gate）：

| 组 | 结果 |
|---|---|
| `golden.json` dispatch cases（含 `repeat_count=3`） | 9/9 字节相等（11 次执行） |
| `abi-negative.json` `layer=="guest"` | 4/4 字节相等 |
| positive variants（N 边界 0..2^53-1、run-scoped assoc、可选 state） | 15/15 与 C17/Rust 三语言字节相等 |
| curated mutations（40 项，byte/structural/negative schema） | MoonBit==C17 39/40（唯一例外是 `kind=observe`，本树按 G6-3 任务要求判 `refused`）；MoonBit==Rust 6/40；C17==Rust 5/40 |
| randomized differential fuzz（210 项：字节翻转/插入/截断/结构字段变异） | MoonBit==C17 210/210 |
| 大文档 | 66,142 B（`state.bytes`=65,536）成功并与 C17 一致；100 KB / 200 KB 文档一致（>1 MiB 的 CLI argv 探针受 OS 参数长度限制，未在 CLI 路径覆盖） |
| 两轮独立 clean build（脚本内）+ 两个独立 OUT_DIR（外部） | `core`/`component`/`declared`/`build.json` 逐字节相同 |
| 仓库静态 gate `v29/tests/test_multilang.py` | `[passed] ... c17=9/4; moonbit=9/4; rust=9/4; checks=1926` |

本机坐标（两轮一致）：

```text
core.wasm       74314d83a15de46748c9ed76061f11080b09666d8b484a462a4a6dc755b72bc7  25,211 B
component.wasm  5eb0753beaf3f8d79c2b0b8b2d2d159a8fb8567e6b8c36ece20b9f2d02a006eb  25,519 B
declared.wasm   9e77a9cd246b1be0acc8750cd2b1e3060865ddc58d10884883d2aeccd8086888  25,776 B
build.json      3c5868257ae2f444a9f8be9428b377a46f7fc4618bb259e15460b5ecfcfc4831   6,645 B
declaration     f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c     236 B
```

## 7. 资源与实现边界

| 项 | 值 |
|---|---|
| component bytes（含 declaration） | 25,776 B（ceiling 65,536；见 `build.json`） |
| linear memory | min 1 page；MoonBit 不写显式 max，G5 Store limiter 执行 16 MiB 上限 |
| imports | 0 |
| exports | component：`step`；core：`memory`/`step`/`cabi_realloc`/`cabi_post_step` |
| 文档上限 | 1,048,576 B |
| 递归 | 无 WASI / host import / sidecar / Node / Python |

实现注记：

- **严格 canonical CBOR**：所有检查在 guest 内完成，不做“尽力解析”，不静默接受未来字段。
- **ABI buffer 生命周期**：沿用 H5c `cabi_realloc` / `cabi_reset`，`cabi_post_step` 每次调用后
  释放 ABI buffer。
- **无时钟/无 fuel introspection**：response 省略 `usage`。
- **`unknown` disposition 不可产出**：冻结语义没有 unknown 路径。

## 8. 已知跨语言差异（G6-2 遗留，非本树引入）

C17 与 Rust 正式 guest 对 **malformed request** 的 `error.detail` 使用了不同分类：
C17 是细粒度 detail 表（如 `non-canonical CBOR encoding`、`budget.depth must be exactly 1`），
Rust 是 6 类粗粒度 detail（如 `request is not canonical CBOR`、
`request exceeds the G6 budget ceilings`）。因此同一 malformed request 下 C17 与 Rust 的
response 字节本来就不相同；两者的行为也有差异（Rust 不检查 `fence <= attempt` 与
`budget.input_bytes`，且把 known-but-unimplemented `kind` 先判 refused）。

实测差异（210 项 randomized fuzz）：

| 比较 | 结果 |
|---|---|
| MoonBit vs C17（response 字节） | **210/210 相同** |
| MoonBit vs Rust（response 字节） | 44/210 相同；166/210 不同 |
| MoonBit vs Rust（disposition + error.code 类） | 185/210 相同；25/210 不同 |
| C17 vs Rust（disposition + error.code 类） | 与上一行同一组 25 项 |

25 项类差异全部是 **Rust 判 `ok`、C17/MoonBit 判 `error/invalid_input`**，根因是 Rust 的
schema 校验比冻结合同/C17 宽松：

| 根因 | 命中数 |
|---|---|
| `harness.*` / `assoc.*` 标识符只要求“非空 text”，不校验 canonical UUID 形状（随机改一个 UUID 字符即被接受） | 12 |
| `assoc.fence <= assoc.attempt` 未校验 | 4 |
| `call.budget.input_bytes` 下界/文档长度未校验（文档可超过声明的 `input_bytes`） | 3 |
| `assoc.attempt` 允许 0（C17 要求 1..Uint53） | 2 |
| `assoc.fence/attempt/generation` 与 `state.revision` 不做 Uint53 上限校验（接受 2^53..2^64-1） | 3 |
| `call.key` 不拒绝控制字符（0x7f 等） | 1 |

（`call.op` 长度、`call.key` 长度/空白、`state.bytes` 上限在 Rust 侧同样会报 `error`，只是 detail 分类不同，
因此不产生 disposition 类差异。）

本 MoonBit 树采用 **C17 的细粒度 detail 与 schema/budget 检查**，并按 G6-3 任务要求把
“kind 属闭集但非 dispatch”判为 `refused/unsupported_operation`。冻结向量（9 golden +
4 guest negative）与 15 个 positive variant 在三语言间逐字节一致；malformed 变异上
MoonBit 与 C17 210/210 逐字节一致，与 Rust 的差异属于上述遗留分类差异，不是本树新增语义。

## 9. 明确不声明

- 不声明 G6-S1 PASS、G6 PASS 或任何 gate PASS；
- 不声明 live G5 / RuntimeWorker(opt-in) / T1/T2 证据（本目录只做构建与离线 CLI 自测）；
- 不声明 ws 51.0.0 是 G5 live engine（live engine 是 52.0.1）；
- 不声明 production activation、冻结 SQL 变更、G5 ceilings 放宽；
- 不把旧 H5c raw preflight 语义（`input || ":g6"`）当作 envelope-v1 语义。
