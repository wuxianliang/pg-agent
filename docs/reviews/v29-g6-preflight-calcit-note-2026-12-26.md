# V29 G6 preflight — Calcit 技术实现调查（2026-12-26）

**性质：** 为 G6/G5 决策收集的 Calcit 技术实现与最小产物事实；不是正式 G6 preflight 任务报告，不是 G6 gate，不授权 G6/G7 或 production activation。  
**Calcit 来源：** `https://github.com/calcit-lang/calcit`，clone HEAD `89213aceecab604e0e00b91f1601529fe9563ebc`（release 0.80.5），MIT。  
**本地 clone：** `v29/.scratch/g6-preflight/calcit/repo/`（ignored）。  
**任务书基线：** `3b819815`；调查期间 HEAD 因外部文档提交到 `d8348ead`；本调查未修改受保护路径。

## 1. 语言与编译器架构

- Calcit 是基于 Cirru 缩进语法树的静态类型函数式语言，由 Rust 实现；支持 Native 运行时、JavaScript ES Modules、WebAssembly / WASI Components 三端。
- 仓库是 Rust workspace，`rust-toolchain.toml` 固定 **Rust 1.100.0**，目标含 `wasm32-unknown-unknown` / `wasm32-wasip1`；`Cargo.toml` 的 workspace 版本 **0.80.5**。
- 语言核心：名义类型系统（`defstruct`/`defenum`/`defunion`/Trait/`Option`/`Result`/泛型 `:where`/效应标注）、持久化不可变集合、Typed Core IR；Native/JS/WASM 共享 Typed Core。
- WASM 后端：**Perceus RC 线性内存后端**，不是 GC；有自带的线性内存布局、bump/arena allocator、引用计数和 runtime；`calcit wasm` 与 `calcit wasi` 共用同一后端。
- 代码生成使用 `wasm-encoder = 0.258.0`、`wasmparser = 0.258.0`、`wit-component = 0.258.0`、`wasm-compose = 0.258.0`；测试依赖 `wasmtime = 48.0.7`（`component-model` + `component-model-async`）。
- Calcit 的 WASM 输出有两种边界：
  - `calcit wasm` 默认 `--boundary native`：Calcit value ABI core module（参数/返回值用 WASM `f64` 承载指针，宿主需理解 Calcit heap）。
  - `calcit wasm --boundary component`：为 Component tooling 生成 Canonical ABI core module；Calcit 主仓库只生成 core module，**不生成 WIT 或包装 Component**；WIT/packaging 由独立的 `calcit-bindgen` 或外部 `wasm-tools` 完成。
  - `calcit wasi` 默认生成 WASI 0.3.1 `wasi:cli/command` Component（带 args/env/stdio/clock/random/fs 等 WASI imports）；`--world component` 可自动组装声明的 WIT Component；`--world http`/`realtime` 是其它 WIT world；`--emit-core` 输出 raw Canonical ABI core module。
- Calcit 的 Component boundary 已支持 `Buffer` → WIT `list<u8>`、`String` → `string`、`Result<T,E>`、`Option<T>`、闭合 Struct/Enum 等；`Buffer` 按 `(ptr,len)` 传输，保留原始字节和非 UTF-8 字节。

## 2. 最小 Calcit core component 实测

在 `v29/.scratch/g6-preflight/calcit/minimal/` 创建了一个最小 Calcit snapshot：

- core world：`pgagent:fiber-core@1.0.0#fiber`
- 导出：`defwasm-export step (input) (Result :ok input)`
- schema：`Fn Buffer (-> Result Buffer String)`
- 该最小探测使用 identity 语义（不是任务书的 `input || b":g6"`），用于测量工具链/运行时/component 体积；正式 Calcit step 语义尚未实现。

实际命令（均 exit 0）：

```bash
# 用 Rust 1.100.0 构建 Calcit 0.80.5 CLI
cargo +1.100.0 build --release --locked

# 生成 Canonical ABI core module
calcit wasm calcit.cirru --boundary component -o step-core.wasm

# 用 G6 core WIT 包装 Component
wasm-tools component embed <repo>/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit \
  --world fiber step-core.wasm -o step-embedded.wasm
wasm-tools component new step-embedded.wasm -o step-component.wasm
wasm-tools component targets <expected.wit> --world fiber step-component.wasm
```

实测结果：

| 项 | 结果 |
|---|---|
| core module | 9,810 bytes |
| Component（经 wasm-tools embed/new） | **10,144 bytes**（远小于 G5 65,536 上限） |
| imports | **0**（core module 无 import；component outer imports 为空） |
| exports | component outer 只暴露 `step`；core module 还导出 `memory`、`cabi_realloc`、`__perceus_*` 内省函数 |
| core world 匹配 | `wasm-tools component targets expected.wit --world fiber` exit 0；`component wit` 显示 `export step: func(input: list<u8>) -> result<list<u8>, string>` |
| 两轮构建 | 两次 `calcit wasm` 的 core module SHA-256 相同：`7e6cba4ca03e31b8f4453d7cde7d472ac9d8027f42d0fb7e02e0f3e7ecb313f1` |
| 两轮 Component | 两次 component SHA-256 相同：`9c4031f3907378bd6cefc4cd4e6b13d3e1164948f54869ef9817b063b5a1a0d6` |

**重要限制：** 以上只是构建/ABI/大小/确定性事实；尚未把该 component 送入 G5 admission/approval/build/attestation/CAS/`execute_step`，也尚未验证 G5 的 Wasmtime 44.0.0 是否能加载该 Calcit Component。Calcit 自身测试依赖 Wasmtime 48.0.7；G5 是 Wasmtime 44.0.0，这一兼容性必须单独实测。Calcit 的 minimal probe 也没有实现 `input || ":g6"` 的 append 语义。

## 3. 与 G6 现有语言路线的对比

| 项 | JS/TS（jco/QuickJS） | Calcit（本次最小 probe） |
|---|---|---|
| 最小 component | 973,588 bytes（65,536 的 14.856×） | **10,144 bytes** |
| admission envelope | 1,298,753 bytes（1 MiB 的 1.239×） | 远低于 1 MiB（component 很小；未构造完整 G5 envelope） |
| JS engine | 必须嵌入 QuickJS/StarlingMonkey | 无 JS engine；Calcit 自己的 Perceus WASM runtime |
| imports | 可做到 outer imports 空 | 最小 probe 0 imports |
| 两轮 clean build | 6/6 变体不一致 | 两轮 core/component SHA-256 相同 |
| Wasmtime 44 兼容 | 已实测失败（validator/feature/trap） | **未测**；Calcit 自身用 Wasmtime 48.0.7 |
| G6 语言身份 | 设计要求的 JS/TS（非 LLVM 独立生态前端） | Calcit 是另一门语言；编译器由 Rust 实现，但 guest 由 Calcit 自己的 Perceus codegen 生成，不经 LLVM。是否满足“非 LLVM 独立生态前端”要求需要设计/G0 裁决 |

## 4. 对 G5 修改问题的事实基础

- 当前 JS/TS NO-GO 的根因不是工具缺失，而是 G5 现有合同/资源上限/Wasmtime 44 与 JS 引擎产物的实测不兼容：
  - component 上限 65,536 vs JS/TS 最小 973,588；
  - 1 MiB admission envelope vs 最小 1,298,753；
  - Wasmtime 44 对 QuickJS/StarlingMonkey 的 validator/feature/table/trap 问题；
  - jco/componentize 阶段的两轮构建不确定。
- 若选择“G5 先修改”以保留 JS/TS，需要至少重新裁决：
  - component 上限（约 1 MB 或更高）、admission envelope 上限/引用式 API、table 上限（StarlingMonkey 7,712）；
  - Wasmtime 44 → 更高版本或替换 componentizer；
  - 确定性 componentization；
  - 这些修改会触碰 G5 已 closeout 的合同/迁移/resolver/limits/证据，需要新的 G5 additive migration/version 和重新两轮证据。
- 若选择 Calcit，当前最小 component 10,144 bytes、0 imports、两轮确定，可能不需要提高 G5 上限；但 Calcit 不是 JS/TS，必须显式决定：
  - 用 Calcit 替代 JS/TS，还是作为第四种语言；
  - 是否修改 G6 最小语言集/G0 设计（不能静默缩减 JS/TS）；
  - Calcit CLI 工具链（Rust 1.100.0、calcit 0.80.5、calcit-bindgen 0.1.12/wasm-tools 1.263.0）如何锁定；
  - 在 G5 Wasmtime 44 上完成真实 admission/approval/execute_step/receipt 验证；
  - 实现 `step(input) = input || ":g6"` 的 Buffer append 语义并复测大小/ABI。

## 5. 待 Oracle 裁决的问题

1. 当前情况下，是否应先修改 G5（提高 component/envelope/table 上限、升级/替换 Wasmtime、解决确定性构建）以保留 JS/TS？这样做合理吗？
2. 还是应把 Calcit 作为 G6 的非 LLVM 独立生态语言（替代或补充 JS/TS），从而避免先修改 G5？Calcit 的 Rust 编译器/Perceus codegen 是否满足 G6 的“非 LLVM 独立前端”要求？
3. 若 G5 先修改，最小必要修改集是什么，如何保持 G5 的 migration/version/trust-chain/limits/证据一致性？哪些修改会破坏 G5 已 closeout 的边界？
4. 若选择 Calcit，下一步最小验证是什么（G5 Wasmtime 44、admission/approval/execute_step、append 语义、工具链锁定、组件大小/确定性）？
5. G6 正式实施前是否需要先做设计/G0 变更（语言集、非 LLVM 定义、工具链、资源上限）？哪些决定必须由用户/架构拍板？

## 6. 证据位置

- Calcit clone：`v29/.scratch/g6-preflight/calcit/repo/`
- 最小 snapshot：`v29/.scratch/g6-preflight/calcit/minimal/calcit.cirru`
- core/component 产物：`v29/.scratch/g6-preflight/calcit/minimal/step-core.wasm`、`step-component.wasm`
- G6 preflight 结果：`docs/reviews/v29-g6-preflight-summary.md` 及五份报告
- G5 状态：`docs/reviews/v29-g5-conformance-matrix.md`、`docs/reviews/v29-g5-deviation-ledger.md`、`docs/designs/v29-g5-executor-architecture-migration-decision-2026-12-26.md`
