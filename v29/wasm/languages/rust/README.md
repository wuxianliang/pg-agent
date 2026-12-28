# V29 G6-2 Rust 正式语言树（envelope-v1 guest）

本目录把 Rust 正式落地为 G6-S1 语言集的第二种语言（**C17 + Rust + MoonBit**），
实现冻结的 `v29-harness-envelope-v1` guest 合同
（[`docs/designs/v29-g6-guest-contract-2026-12-28.md`](../../../../docs/designs/v29-g6-guest-contract-2026-12-28.md) §4、§4.6）。

- 状态：**G6-2 实现目录**；本身不是 G6 PASS、不是 G6-S1 PASS、不是 live G5 证据，
  不授权 production activation。
- 合同：`step(input: list<u8>) -> result<list<u8>, string>`；`input` 是**完整 canonical
  `v29-harness-envelope-v1` request CBOR**，不是裸业务 bytes。
- 语料：`v29/wasm/vectors/{golden.json,abi-negative.json,manifest.json}`（9 个 dispatch
  正例 + 4 个 `layer=="guest"` 负例）。
- 硬边界：`#![no_std]`、零依赖、零 import、无 WASI、无 host import、无 sidecar、
  构建与验证全程离线。

---

## 1. 目录结构

```text
v29/wasm/languages/rust/
  Cargo.toml      # cdylib, edition 2021, zero dependencies, size-oriented release profile
  Cargo.lock      # version 4, 只有根 package（零依赖）
  toolchain.lock  # rustc/cargo/wasm-tools 版本与二进制 SHA-256、target、component 上限
  build.sh        # fail-closed 离线构建：core -> component -> declared + build.json
  src/lib.rs      # no_std 严格 CBOR request 解析 + canonical CBOR response 编码
  README.md
```

不提交任何生成物：core/component/declared wasm 与 `build.json` 只写入 `OUT_DIR`。

## 2. Guest 合同

### 2.1 入口与 canonical ABI

```wit
package pgagent:fiber-core@1.0.0;
world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

core module 导出恰好 `memory`、`cabi_realloc`、`step`；component 外层只导出 `step`，
零 import。`step` 的返回 tuple 固定为 `(discriminant, ptr, len)`：
`+0` discriminant（`0 = ok`）、`+4` payload 指针、`+8` payload 长度，由静态 `RESULT`
区域给出。guest 永远返回 canonical ABI `ok`；**guest 层错误也编码在 canonical CBOR
response bytes 里**（不是 ABI `err`）。

内存：`cabi_realloc` 是带硬上限的 bump allocator（`HEAP_CAP = 2 MiB + 4 KiB`，远低于
G5 16 MiB ceiling）。request 在回收 bump pointer 之前已完整解析，解析后不保留任何指向
caller input buffer 的引用。

### 2.2 成功响应（`kind=dispatch`、`call.op="invoke"`）

`call.input` 必须恰为 8 字节 big-endian unsigned `N`，且 `N <= 9,007,199,254,740,991`
（Uint53）。成功时：

- business output（`output` bstr 的内容）逐字节等于 canonical S1 JSON（UTF-8、compact、
  键序 `output/status/usage`、无尾随 LF、十进制 `N` 无符号无前导零）：

  ```json
  {"output":{"value":N},"status":"ok","usage":null}
  ```

- L2 response 为 canonical CBOR，键序 `v`(1) / `output`(6) / `disposition`(11)：

  ```text
  {v: 1, output: <business JSON 的 bstr>, disposition: "ok"}
  ```

  `usage` 与 `state` 均省略（S1 guest 不假定时钟、fuel introspection 或快照）。

### 2.3 错误/拒绝响应

所有非 `ok` 响应同样是 canonical CBOR，键序 `v`(1) / `error`(5, 内含 `code`(4) /
`detail`(6)) / `disposition`(11)。`error` 只使用 guest 闭集码，detail 是固定、有界的
public 字符串（不含路径、字节内容、身份或 authority 信息）。

| 条件 | `disposition` | `code` | `detail`（精确） |
|---|---|---|---|
| `call.op != "invoke"` | `refused` | `unsupported_operation` | `operation is not supported by the G6 baseline guest` |
| `kind` 属于闭集但不是 `dispatch`（`inverse`/`teardown`/`observe`） | `refused` | `unsupported_operation` | 同上 |
| `call.input` 长度 ≠ 8 | `error` | `invalid_input` | `call.input must be exactly 8 bytes` |
| `N > Uint53`（如 2^53） | `error` | `invalid_input` | `call.input exceeds Uint53` |
| 非 canonical CBOR（indefinite、非最短编码、重复键、map key 顺序错误、尾随字节、非法 UTF-8、负数/float/tag/null/array） | `error` | `invalid_input` | `request is not canonical CBOR` |
| 不合合同结构（未知/缺失字段、类型错误、非 UTF-8 之外的语义错误、未知 `kind`、`abi_version` 不符、`expect.output_schema_version != 1`） | `error` | `invalid_input` | `request does not match the v29-harness-envelope-v1 contract` |
| request 文档 > 1,048,576 B | `error` | `invalid_input` | `request exceeds the 1 MiB document limit` |
| `call.budget` 超出 G5 ceilings，或 `depth != 1` | `error` | `invalid_input` | `request exceeds the G6 budget ceilings` |

`call.op` 的拒绝发生在整份 envelope 结构/预算校验通过之后：**结构非法优先按
`invalid_input` 处理**，不会被 `unsupported_operation` 掩盖。

### 2.4 request 解析拒绝面（fail-closed）

| 维度 | 规则 |
|---|---|
| 顶层 | 非空、definite-length map，条目数 6（无 `state`）或 7（有 `state`） |
| 长度编码 | 只接受 definite-length；`28..=31`（保留/indefinite）一律拒绝 |
| 整数 | 只允许 unsigned integer，且必须最短形式（shortest-form / preferred serialization） |
| 类型 | 本协议只出现 uint / text / bstr / map；negative int、float、tag、null、bool、array 全部拒绝 |
| map key | UTF-8 text；按 encoded text-key 长度再按字节序**严格递增**，因此重复键与乱序键都在 codec 层被拒绝 |
| 未知字段 | 每个层级都拒绝（无“未来字段静默接受”路径） |
| 末尾 | map 之后不允许任何 trailing bytes |
| 文本 | 严格 UTF-8；key ≤ 64 B，一般 value ≤ 256 B，ID ≤ 128 B |
| 资源 | depth ≤ 32、节点 ≤ 65,536、单文档 ≤ 1,048,576 B |
| state（可选） | 只允许 `bytes`(5) + `revision`(8) 两键；`bytes` ≤ 65,536 B；内容对本 baseline 语义不生效 |

request 字段（全部必填，除 `state`）：

- `v`：uint，精确为 `1`；
- `kind`：闭集 `dispatch` / `inverse` / `teardown` / `observe`；
- `harness`：`build_id`、`abi_version`（精确 `pgagent:fiber-core@1.0.0#fiber`）、
  `logical_artifact_id`；
- `assoc`：`harness_attempt_id`、`effect_id`、`episode_id`、`fiber_id`、`attempt`、`fence`，
  以及**成对出现**的可选 `run_id`/`generation`（host 的 run-scoped attempt 会带上）；
- `call`：`op`、`key`、`input`、`budget`；`budget` 固定六项
  `depth`/`fuel`/`input_bytes`/`memory_bytes`/`output_bytes`/`table_elements`；
- `state`（可选）：`bytes` + `revision`；
- `expect`：`output_schema_version` 精确为 `1`。

G5 ceilings（guest 侧复核，超限即 `invalid_input`）：`depth = 1`、`fuel ≤ 1e9`、
`input_bytes ≤ 1,048,576`、`memory_bytes ≤ 16,777,216`、`output_bytes ≤ 1,048,576`、
`table_elements ≤ 1,024`。

`call.key` 只要求非空文本：baseline 语义只消费 `call.op` 与 `call.input`，不把 `key`
当作路由权威，也不据此自报身份。

## 3. 工具链 pin

`toolchain.lock` 由 `build.sh` 逐项校验；任一不匹配即失败：

| pin | 值 | 校验方式 |
|---|---|---|
| `rust_toolchain` / `rust_release` | `1.100.0` | `rustup which --toolchain 1.100.0` 解析真实二进制 |
| `rustc_version` / `rustc_sha256` | `1.100.0 (0ef1bc386 2026-11-09)` / `574f8ce1…` | `rustc -vV` 首行精确匹配 + 二进制 SHA-256 |
| `cargo_version` / `cargo_sha256` | `1.100.0 (3acc79c0c 2026-11-05)` / `ad0566b5…` | `cargo -V` 精确匹配 + 二进制 SHA-256 |
| `wasm_target` | `wasm32-unknown-unknown` | sysroot 中存在 `libcore-*.rlib` |
| `wasm_tools_version` / `wasm_tools_sha256` | `1.264.0` / `57c89a57…` | `wasm-tools --version` 精确匹配 + 二进制 SHA-256 |
| `component_bytes_limit` | `65536` | declared component 大小 gate |
| `probe_wasmtime_version` / `probe_wasmtime_sha256` | `51.0.0` / `eb3dfa56…` | 仅记录：`build.sh` **不**调用 wasmtime |

`RUSTC_BIN` / `CARGO_BIN` / `WASM_TOOLS_BIN` 可覆盖路径（例如非 rustup 安装），但覆盖后
仍然必须通过同一版本与 SHA-256 pin。注意必须指向真实工具链二进制，rustup shim 的
SHA-256 与 pin 不同，会被拒绝。

`Cargo.lock` 只有根 package；`build.sh` 额外校验 `[[package]]` 条目数恰为 1，防止依赖
静默混入。`src/lib.rs` 必须仍声明 `#![no_std]`。

## 4. 构建

```bash
# 默认 OUT_DIR = v29/.scratch/g6-2-rust/build
bash v29/wasm/languages/rust/build.sh

# 显式输出目录（唯一的输出位置；相对路径按仓库根解析）
OUT_DIR=/tmp/g6-2-rust bash v29/wasm/languages/rust/build.sh
```

环境变量：`OUT_DIR`、`RUSTC_BIN`、`CARGO_BIN`、`WASM_TOOLS_BIN`、`KEEP_WORK=1`（保留
临时工作目录）。

构建步骤（任何一步失败即非零退出，**失败时不留下任何 artifact**）：

1. 校验 `toolchain.lock` 的版本/SHA-256/target、`Cargo.lock` 零依赖、`#![no_std]`、
   contract WIT 的 `world fiber` 与 `export step` 签名；
2. 两轮**独立 clean round**：各自私有 `CARGO_TARGET_DIR` 与 `CARGO_HOME`，
   `env -u RUSTFLAGS -u CARGO_ENCODED_RUSTFLAGS -u CARGO_BUILD_RUSTFLAGS`，
   `CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0`，
   `cargo build --release --locked --offline --target wasm32-unknown-unknown`；
   macOS 上可用时叠加 `sandbox-exec … (deny network*)`（否则退化为仅 `--offline` 并告警）；
3. core：`wasm-tools validate` + `print`，零 import，导出恰为
   `cabi_realloc memory step`；
4. `wasm-tools component embed <contract WIT> --world fiber` →
   `wasm-tools component new` → `validate` → `component targets`；
   component 零 import、外层恰好一个 `step` export、WIT surface 与冻结签名逐字相等、
   大小 ≤ 65,536 B；
5. 追加 `pgagent:component` admission declaration custom section（payload 236 B，
   section body 254 B，LEB128 为两字节）得到 declared component；
6. declared：`wasm-tools validate`、`component targets <WIT> --world fiber`、
   `component wit`/`print` 复核（零 import、唯一 `step`、含 `pgagent:component`）、
   大小 ≤ 65,536 B；
7. 两轮 core/component/declared 的 SHA-256、大小、import/export 完全一致后才发布。

`build.sh` 会先删除 `OUT_DIR` 中自己的四个输出，因此失败构建不会残留上一次的成功
artifact。`OUT_DIR` 不允许等于本目录或仓库根。

### 4.1 输出（给 `test_multilang.py` 的稳定名字）

| 文件 | 内容 |
|---|---|
| `core.wasm` | `wasm32-unknown-unknown` core module（未 component 化） |
| `component.wasm` | component 化后、**追加 declaration 之前**的 component |
| `declared.wasm` | 最终 declared component（含 `pgagent:component` custom section） |
| `build.json` | 构建元数据：路径、SHA-256、字节数、工具链版本、gate 结果 |

`build.json`（schema `v29-g6-rust-build-v1`）不含时间戳与绝对路径，因此同一输入的两个
独立 `OUT_DIR` 会得到**逐字节相同**的 `build.json`。字段：

```json
{
  "schema": "v29-g6-rust-build-v1",
  "language": "rust",
  "guest": "v29-harness-envelope-v1",
  "contract": {"abi": "...", "wit": "v29/wasm/.../expected.wit", "wit_sha256": "...", "world": "fiber"},
  "sources": {"Cargo.lock": "...", "Cargo.toml": "...", "build.sh": "...", "src/lib.rs": "...", "toolchain.lock": "..."},
  "artifacts": {
    "core":     {"path": "core.wasm",     "bytes": 8577, "sha256": "..."},
    "component":{"path": "component.wasm","bytes": 8874, "sha256": "..."},
    "declared": {"path": "declared.wasm", "bytes": 9131, "sha256": "...",
                 "declaration": {"bytes": 236, "sha256": "..."}}
  },
  "toolchain": {"cargo": "...", "rust_release": "1.100.0", "rustc": "...", "wasm_target": "...", "wasm_tools": "..."},
  "gates": {"component_bytes_limit": 65536, "core_imports": 0, "component_imports": 0,
            "declared_imports": 0, "core_exports": ["cabi_realloc", "memory", "step"],
            "declared_exports": ["step"], "declared_within_limit": true,
            "network_sandbox": "sandbox-exec:deny-network", "offline": true,
            "two_round_digest_match": true}
}
```

（上面的字节数是当前参考构建的实测值；digest 以每次构建产出的 `build.json` 为准。）

### 4.2 Admission declaration

custom section 名字 `pgagent:component`，payload 与 G5 fixture lane 使用的声明逐字节
相同（sorted keys + compact separators，236 B）：

```json
{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}
```

## 5. 离线运行 / 验证

`build.sh` 本身只做构建期 gate；行为验证用本机 wasmtime CLI（无网络、无数据库）：

```bash
# 1) 取 golden vector 的 canonical request 字节，生成 wasmtime 的 WAVE 参数（示例 N=42）
uv run --frozen python -B -c '
import base64, json
case = next(c for c in json.load(open("v29/wasm/vectors/golden.json"))["cases"] if c["n"] == 42)
print("step([%s])" % ",".join(str(b) for b in base64.b64decode(case["request"]["data"])))
' > /tmp/g6-2-invoke.txt

# 2) 运行 declared component；输出的 ok([...]) 就是 canonical ABI ok + guest response 字节
wasmtime run --invoke "$(cat /tmp/g6-2-invoke.txt)" /tmp/g6-2-rust/declared.wasm

# 3) 结构/import/export 复核
wasm-tools validate /tmp/g6-2-rust/declared.wasm
wasm-tools component targets \
  v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit \
  --world fiber /tmp/g6-2-rust/declared.wasm
wasm-tools component wit /tmp/g6-2-rust/declared.wasm
wasm-tools print /tmp/g6-2-rust/declared.wasm | grep -c '(import'   # 期望 0
```

G6-2 的离线探针矩阵（2026-12-28，wasmtime 51.0.0）：

| 组 | 数量 | 判据 |
|---|---|---|
| `golden.json` 全部 case | 9 case / 11 次执行（repeat case ×3） | guest 输出 CBOR **逐字节等于** vector `response.data`；`output` bstr 等于 `expected.business_output.data`；键集等于 `response_keys` |
| `abi-negative.json` `layer=="guest"` | 4 | 逐字节等于 vector `expected.response.data`（含 `invalid_input` / `unsupported_operation` 的精确 detail） |
| mutated request | 18 | 错 `v`、负 `v`、尾随字节、重复键、非 canonical key 顺序、未知字段、非最短 uint、budget 超限/缺键、`depth=2`、负数、float、`run_id` 无 `generation`、未知 `kind`、已知未实现 `kind`、未实现 op、空 input、空文档 —— 全部 fail-closed |
| positive variant | 3 | 带成对 `run_id`/`generation` 的 run-scoped assoc、可选 `state`、两者同时出现 —— 成功响应与基线**逐字节相同** |

这些是**离线 component 探针**证据：不是 G5 `execute_step`、不是 `RuntimeWorker`
T1/T2、不是 PostgreSQL/live gate 证据，也不能替代 G6-2 的 live 验证。

## 6. 资源与限制

| 项 | 实测 / 上限 |
|---|---|
| core wasm | 8,577 B |
| component（无 declaration） | 8,874 B |
| declared component | 9,131 B ≤ 65,536 B |
| declaration payload | 236 B |
| imports（core / component / declared） | 0 / 0 / 0 |
| core exports | `cabi_realloc`、`memory`、`step` |
| component 外层 exports | `step` |
| linear memory（初始） | 49 pages = 3,211,264 B（3.06 MiB）≤ 16,777,216 B |
| static heap | 2 MiB + 4 KiB，bump-only，硬上限 trap |
| table | 无 table（0 elements） |
| WASI / host import / sidecar | 无 |
| 依赖 | 0（`Cargo.lock` 只有根 package） |
| 网络 | 构建 `--offline` + `sandbox-exec` 拒绝网络；验证只用本机 CLI |

## 7. 参考构建证据（informational）

2026-12-28 参考构建（`rustc/cargo 1.100.0`、`wasm-tools 1.264.0`、两轮独立 clean build
逐字节一致；两次独立 `OUT_DIR` 的四个输出文件也逐字节一致）：

| 产物 | SHA-256 | bytes |
|---|---|---|
| `core.wasm` | `256572c755a72365f429fafd26a1617b816e11f76fff80301eeace6a81b721c5` | 8577 |
| `component.wasm` | `7f712e2897cabfc2ca0bbbe2c00cc8b148127d01aa9bb070bd9da46b180cbc14` | 8874 |
| `declared.wasm` | `0c3dbe93fdec39d2adad702527a1961390919a99864898f079b2d7e7da73a91b` | 9131 |
| declaration payload | `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c` | 236 |

任何源码/工具链变化都会改变这些值；以新构建的 `build.json` 为准，本表只是该次
G6-2 证据运行的快照。

## 8. 不声明 / 边界

- 不声明 **G6 PASS**、**G6-S1 PASS**、G5 live 通过或 production readiness；
- 不声明本目录的证据是 `RuntimeWorker(harness_opt_in=True)` T1/T2 或真实 PostgreSQL /
  G5 executor 证据；本目录不含 live 运行；
- 不修改冻结 SQL/migration、控制面、Host/executor、C17/MoonBit 或任何其它语言树；
- 不引入 WASI、host import、Node/Python sidecar，不联网、不使用 production；
- 本地探针 wasmtime 51.0.0 不是 G5 host engine（Wasmtime 52.0.1）；direct
  `execute_step`/CLI 探针永远不是 G6 live gate 证据；
- 不提交任何生成的 wasm 或构建缓存。

## 9. 参考

- [G6 guest 合同](../../../../docs/designs/v29-g6-guest-contract-2026-12-28.md) §4、§4.6
- [G6 vectors README](../../vectors/README.md)、`golden.json`、`abi-negative.json`、`manifest.json`
- [Cordis Harness v1](../../../../docs/designs/v29-cordis-harness-contract-2026-12-26.md) §5/§6
- `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit`
- `v29/wasm/pgagent_wasm/runtime_manifest.json`（G5 ceilings / engine）
- `v29/tests/fixtures/harness_dispatch/`（G6-1 阶段 fixture 配方；本树不复用其固定响应）
