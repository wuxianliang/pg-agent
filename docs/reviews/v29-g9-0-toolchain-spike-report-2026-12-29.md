# V29 G9-0 工具链 spike 报告（WASI 0.3 异步多语言插件）

**日期：** 2026-12-29
**状态：** **spike 已执行；GO/NO-GO 如下；未改生产代码、未 commit、非生产批准。**
**计划：** [G9-0 计划](../plans/v29-g9-0-toolchain-spike-plan-2026-12-29.md)
**上游：** [G9 Gate 定义](v29-g9-async-multilang-plugins-gate-2026-12-29.md)、[WASI 0.3 研究](../investigations/v29-wasi03-multilang-harness-research-2026-12-26.md)
**基线：** `main` / `95678b93`；工作区无 tracked 修改（`git status` 无 modified）。

---

## 0. 结论

| ID | 假设 | 判定 | 一句话证据 |
|---|---|---|---|
| H1 | wasmtime 52.0.1 可执行 async component | **GO** | 真实 async fixture 的 async import/export 均跑通，含 suspension |
| H2 | core resolver 与 async feature 解耦 | **GO（静态+字节）** | resolver 独立 crate、无 wasmtime 依赖；source tree digest 与 manifest 一致；冻结二进制 `b9cb58e0…` 存在 |
| H3 | Rust 可产出 async component | **GO（export + import）** | `echo`/`halve` 往返成功；async import `run(5)=11` |
| H4 | C17 可产出 async component | **GO（export）/ CONDITIONAL（import）** | async `echo` 往返成功；async import 只生成 raw `[async-lower]`，未执行 |
| H5 | MoonBit 可产出 async component | **GO（bytes export + import）/ CONDITIONAL（string ABI）** | 已装 `moon 0.1.20261218`；bytes 逐字节一致；async import `run(5)=11`；`string` 有 UTF-16/UTF-8 缺陷 |
| H6 | in-PG async executor 可行 | **CONDITIONAL** | host 侧单线程 `block_on` 可行；PG backend 内未测，外部 I/O 必须走 L3 |

**对 G9 的直接影响：** 引擎、C17、Rust、MoonBit 都能产出并执行 async component；**Rust 与 MoonBit 的 async import 已实跑，C17 的 async import 只到生成器层**。MoonBit 的 `string` ABI 有确定性缺陷，G9 的异步 world 必须改用 `list<u8>` 错误载荷，或先修生成器，否则不能声称三语言 string 级 parity。

---

## 1. 环境

| 项 | 值 |
|---|---|
| rustc | `1.102.0-nightly (c82ce1563 2026-11-27)`；另有 1.100.0 / 1.99.1 |
| target | `wasm32-unknown-unknown` 已安装；`wasm32-wasip3` **未安装**（本次未用） |
| clang | Homebrew clang 23.1.6 |
| wasm-tools | 1.264.0 |
| wasmtime crate | 本地 vendor `52.0.1`，features `runtime,cranelift,component-model,component-model-async` |
| wit-bindgen | 本地源码 `references/wit-bindgen-v0.64.1`（guest-rust + C + MoonBit generator） |
| MoonBit | `moon 0.1.20261218 (6ec65ea 2026-12-18)`，`~/.moon` |
| 其他 | `async-trait 0.1.89`、`futures-executor 0.3.34`、`futures-macro 0.3.34`、`macro-string 0.3.0`、`prettyplease 0.3.0` 只在 registry src，**不在 188-crate vendor** |

所有实验在 `v29/.scratch/g9-0/**`；未编辑 `v29/**` 生产源码、测试、SQL、manifest。

---

## 2. H1：wasmtime 52 async（GO）

**做法：** scratch crate `engine-host`，`wasmtime 52.0.1` + `component-model-async`；用 `futures::executor::block_on` 驱动，不引入 tokio。

**fixture → 结果：**

```text
runtime.component.wasm (无 import，async export)
  immediate(7) = 8
  yielding(9)  = 33          # 发生 suspension 后恢复
  engine-ok

wi3.component.wasm (async imports + async exports)
  immediate(5)     = 14
  suspended(5)     = 122
  twice(5)         = 19
  flat-imports(5)  = 130
  echo("wi3-echo") = "wi3-echo"
  wi3-ok
```

**关键 API 事实（会写进 G9 native 设计）：**

1. `Config::async_support(true)` 在 52 已 **deprecated / no effect**；实际开关是 `wasm_component_model_async(true)`。
2. async **imports** 必须用 `LinkerInstance::func_wrap_concurrent` + `Config::concurrency_support(true)`；用 `func_wrap_async` 会得到 `wrong type / function implementation is missing`。
3. 组件 export 的接口名可能需要带版本（`rattle:dp4/wi3-host@0.1.0`）；`get_export_index(None, iface)` + `get_export_index(Some(&iface), func)` 比字符串 `iface#func` 稳。
4. `call_async` 在 concurrency support 下可直接由 `block_on` 驱动；取消/背压本次**未测**（fixture 有 `cancel-echo`，未实现 host 取消路径）。

---

## 3. H2：core resolver 字节稳定（GO）

**事实：**

- `v29/wasm/pgagent_wasm/resolver/` 是 **独立 crate**，`Cargo.toml` 依赖只有 `anyhow / serde_json / sha2 / wasmparser / wit-parser`；**没有 wasmtime**，自带 `[workspace]` 与 `Cargo.lock`。
- 用 `resolver_pin.source_tree_sha256()` 重算：`e1939c5d464baee71b3688a6a1ba9f139383823fffaea91f1ae4007a70b4d608`，与 `resolver_manifest.json` **完全一致**。
- 冻结二进制存在于 `v29/.scratch/g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver`，SHA-256 = `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`，与 manifest 一致。

**结论：** 在扩展 crate 打开 `component-model-async` **不可能**改变 core resolver 的字节——两者没有依赖边。G9-P2 的「resolver 字节不变」可以作为结构性事实，而不是靠一次构建碰运气。

**未完成项：** 从源码重新构建 resolver 的对照构建被离线 vendor 版本偏斜挡住（vendor 有 `anyhow 1.0.105`/`serde_json 1.0.157`，lock 要 `1.0.103`/`1.0.140`，且缺 `ryu`）。这是**环境问题，与 async 无关**；本报告不把它写成构建通过。

---

## 4. H3：Rust async guest（GO）

**做法：**

- scratch crate `rust-guest`：`wit-bindgen = { path = .../crates/guest-rust }`，WIT 含 `halve: async func`、`echo: async func`，`generate!` + 异步 impl + `export!`。
- `cargo +nightly build --target wasm32-unknown-unknown --release` → 48,852 B core wasm。
- `wasm-tools component new` → 51,172 B component，SHA-256 `46a206d7118531682e333402681dab81dbc9d598a47645d2f025b36a60f7bfa0`。
- `wasm-tools validate --features component-model` exit 0。
- 用 H1 host 调用：`echo("hello-wasi-03") = "hello-wasi-03"`。

**结论：** Rust 侧工具链成立；**不需要** `wasm32-wasip3`，`wasm32-unknown-unknown` + wit-bindgen 0.64.1 已足够做 async export 的最小证明。

---

## 5. H4：C17 async guest（GO）

**做法：**

- 不构建 CLI（缺 clap），直接写 scratch `c-gen` driver，用 `wit-bindgen-c` 的库 API：`Opts { generate_async_helpers: true }` + `WorldGenerator::generate`。
- 生成 `test.c` / `test.h` / `test_component_type.o`；头文件包含 async canonical ABI 完整形状：
  - `exports_..._halve` / `_halve_callback`、`exports_..._echo` / `_echo_callback`；
  - `TEST_CALLBACK_CODE_EXIT/YIELD/WAIT`、`test_waitable_set_*`、`test_subtask_*`、`[task-return]` 导入。
- 手写 `impl.c`（echo/halve 直接 `*_return` 并返回 `EXIT`）+ 最小 `runtime.c`（bump `realloc`、`free`、`memcpy`、`strlen`、`abort`）。
- `clang --target=wasm32 -nostdlib -Wl,--no-entry -Wl,--export-dynamic` → 3,007 B core；`wasm-tools component embed/new` → 4,428 B component，SHA-256 `30e2461d238ab303ec7310c9b828842f3022ecce2c81c6faf5e2898cdf388c9c`。
- `wasm-tools validate` exit 0；host 调用：`echo("c17-async-ok") = "c17-async-ok"`。

**结论：** C17 可以产出真实 async component。**代价**是生成器 + 手写 async glue；`cabi_realloc` 在 spike 用了 bump arena，生产必须换成受控 allocator（并计入内存上限）。

---

## 6. H5：MoonBit（GO for bytes / CONDITIONAL for string ABI）

**安装：** 官方 unix installer，`moon 0.1.20261218 (6ec65ea 2026-12-18)`，`~/.moon`。

**做法：**

- 用 `wit-bindgen-moonbit` 库直接生成（同 C 的 driver 方式），`Opts { project_name: "g9", gen_dir: "gen" }`；
- 生成 `moon.mod`、`gen/moon.pkg`（`pkgtype(kind: "foreign_library")`、`preferred_target = "wasm"`）、`gen/interface/g9/async-test/i/top.mbt`（`pub async fn ... background_group : @async-core.TaskGroup[Unit]`）；
- 同包加 `impl.mbt` 实现 `echo` / `halve`；
- `moon build --target wasm --release` → `_build/wasm/release/build/gen/gen.wasm`（29,928 B）；
- `wasm-tools component embed/new` → `moon-release.component.wasm`（32,508 B，validate 0）。

**三语言 parity 矩阵：**

| 用例 | Rust | C17 | MoonBit |
|---|---|---|---|
| `echo("abc")` | `"abc"` | `"abc"` | `"abc"` |
| `echo("é")` | `"é"` | `"é"` | `"é"` |
| `halve(8)` | `Ok(4)` | `Ok(4)` | `Ok(4)` |
| `halve(7)` | `Err("odd")` | `Err("odd")` | **`Err("o\0d")`** |
| 无条件字面量返回 | — | — | **`"literal-ok"` → `l\0i\0t\0e\0r\0`** |
| `echo-bytes(list<u8>)` | — | — | **equal=true**（30,428 B component） |

**根因（确定）：** 生成器把 MoonBit `String`（UTF-16）的指针与码元长度直接当 canonical ABI 的 UTF-8 字符串：

- `mbt_ffi_str2ptr` 只 `local.get 0`（返回 UTF-16 数据指针）；
- `mbt_ffi_ptr2str` 用 `$moonbit.init_array16`（按 UTF-16 读取）；
- 调用点用 `payload.length()`（UTF-16 码元数）当字节长度。

因此 `echo` 因指针原样返回而“看似正确”；任何字面量、拼接、错误字符串都会输出 UTF-16 字节 + UTF-8 长度，跨语言不一致。

**结论：**

- **bytes 载荷（`list<u8>`）GO**：这正是 Harness `step` 的实际载荷，MoonBit 往返逐字节一致。
- **string 类型 CONDITIONAL/BUG**：G9 v1 若保留 `result<_, string>` 或任何 `string` 参数，必须先修生成器（UTF-16↔UTF-8 转码）或把异步 world 的错误载荷改成 `list<u8>`。
- 缺陷在生成器/ABI 层，不是 MoonBit 编译器不可用；修复路径明确。

### 6.1 async import（插件 → host）补充

为验证「插件 A 通过 async host import 调插件 B」这条真实链路，另做 `g9:async-call` world：

```wit
interface host { ping: async func(x: u32) -> u32; }
interface guest { run: async func(x: u32) -> u32; }
world test { import host; export guest; }
```

host 实现 `ping(x)=2x`，期望 `run(5)=11`。

| 语言 | async import | 证据 |
|---|---|---|
| Rust | **GO** | component `3d223ae8…`（56,462 B）；`run(5)=11` |
| MoonBit | **GO** | component `b9eeb16c…`（38,067 B）；`run(5)=11` |
| C17 | **CONDITIONAL** | 生成器输出 `g9_async_call_host_ping(x, &result)` 的 raw `[async-lower]+[waitable-*]`；没有高层 await 包装，需手写 waitable/task 循环，本次未执行 |

C17 的这一条不是“不能做”，而是“低层 ABI 已生成，运行时 glue 要手写”；它与 C17 export 的 callback glue 是同一类工作量。

## 7. H6：in-PG 可行性（CONDITIONAL）

- host 侧 `block_on` + `func_wrap_concurrent` + `call_async` 全部单线程完成；`yielding` fixture 证明 suspension/resume 不需要外部 reactor。
- 由此可推断：**只要所有 host import 在 backend 线程内同步完成**，PG backend 内驱动 async component 是可行的；不需要 tokio/后台线程。
- 但本次**没有**在 PostgreSQL backend 内实测；以下边界必须在 G9-4/G9-5 前确认：
  1. 任何真实 I/O / timer / 阻塞等待必须走 L3/V25，不能在 guest 内 await；
  2. `PG_TRY/PG_CATCH` 必须在 async 执行栈之外收口，禁止 `siglongjmp` 穿 Wasmtime/Rust 帧；
  3. async executor 的 fiber 不得跨 transaction/attempt 保存；
  4. 取消路径要区分 guest 协作取消、host hard cancel、PG `QUERY_CANCELED` 三层。
- 判定：**CONDITIONAL**；host 侧机制成立，in-PG 实现未验证。

---

## 8. 对 G9 Gate 的影响

1. **引擎**：52.0.1 的 `component-model-async` 已够用；不需要 53+。G9-P2 可以按 52 写。
2. **Vendor 缺口**：生产 crate 打开 async feature 需要把 `async-trait`、`futures-executor`、`futures-macro` 纳入 vendor（本次用 path patch 绕过）。这是 G9-1 的前置，不是代码问题。
3. **World**：继续保持自定义 `pgagent:fiber-async@1.0.0`，不启用 `wasi:io`/`wasi:cli`；本次证明不需要 WASI imports 也能跑 async。
4. **C17 成本**：C17 的 async 需要生成器 + 手写 callback glue + 受控 allocator；G9-2 要把这三项列进工作量，不能按「加一门语言」估。
5. **MoonBit**：工具链已装；bytes export/import 均 GO；`string` ABI 有确定性缺陷。G9 的异步 world 应把错误载荷改为 `list<u8>`（或先修生成器），否则 G9 只能标 string 级 `CONDITIONAL`。
6. **C17 import**：async import 只到 raw ABI，需补 waitable/task glue；G9-2 要把这项列进工作量。
6. **取消/背压**：本次未测；G9-1 的测试矩阵必须补 A05/A06，不能因为 H1 GO 就跳过。

**建议下一步：**

- 先补 vendor（async-trait/futures-executor/futures-macro），或决定 G9 的 async executor 拆独立 crate；
- 再开 G9-1（world/admission/registry/default-closed）；
- MoonBit 工具链已装；G9-1 先定「异步 world 错误载荷用 `list<u8>`」还是「先修生成器」，不要带着 `string` 缺陷进实现；
- in-PG async 最小探针放到 G9-4，先做「无 I/O、单 backend、block_on」的 native 原型。

---

## 9. 复现入口

```bash
# H1 engine host
cd v29/.scratch/g9-0/engine-host
cargo run --offline --bin g9-engine-host -- ../fixtures/runtime.component.wasm
cargo run --offline --bin call_wi3 -- ../fixtures/wi3.component.wasm

# H3 Rust guest
cd v29/.scratch/g9-0/rust-guest
cargo +nightly build --target wasm32-unknown-unknown --release --offline
wasm-tools component new target/wasm32-unknown-unknown/release/g9_rust_async_guest.wasm -o g9-rust.component.wasm
cd ../engine-host
cargo run --offline --bin call_str -- ../rust-guest/g9-rust.component.wasm g9:async-test/i echo hello

# H4 C guest
cd v29/.scratch/g9-0/c-gen
cargo run --offline -- ../rust-guest/wit out
cd out
clang --target=wasm32 -nostdlib -Wl,--no-entry -Wl,--export-dynamic -I. -isystem shim test.c impl.c runtime.c test_component_type.o -o guest.core.wasm
wasm-tools component embed ../../rust-guest/wit -w test guest.core.wasm -o guest.embedded.wasm
wasm-tools component new guest.embedded.wasm -o guest.component.wasm
cd ../../engine-host
cargo run --offline --bin call_str -- ../c-gen/out/guest.component.wasm g9:async-test/i echo c17
```

---

## 10. 明确未声明

- 未改生产代码，未 commit，未开 G9-1。
- 未在 PostgreSQL backend 内执行 async component。
- 未验证取消、背压、stream/future 的完整矩阵（只验证了 async export/import 与 suspension）。
- MoonBit 已装并验证 bytes export/import；`string` 级 parity 已确认有缺陷；stream/future 完整矩阵未验证。
- C17 async import 未执行，只确认生成器输出 raw waitable ABI。
- 未把 G9-0 的结果写成 G9 PASS 或 production activation。
