# v26 W6 · 多语言 body / P4 Deep Plan

日期：2026-12-06 · 状态：**Deep Plan final，待 owner review 后按授权进入 Orchestrate** · 性质：纯文档计划；本文本身不新增实施授权、不写代码、不运行 W6 gate
权威授权：`docs/reviews/v26-w6-implementation-authorization-2026-12-06.md`
Deep Plan 执行上下文：RepoPrompt ACP embedded session；workspace `/Users/wxl/Projects/pg-agent`；逻辑 root checkout（未创建或切换 worktree）；本文件路径即唯一计划交付物。两次先前工作流中断后，本计划以 `prompt-exports/oracle-plan-2026-12-06-151602-new-chat-851431-4992.md` 为恢复 baseline，并整合两项语义裁决导出 `prompt-exports/oracle-plan-2026-12-06-150131-new-chat-920593-754e.md`、`prompt-exports/oracle-plan-2026-12-06-150705-new-chat-f40203-3b4c.md`；这些导出是证据输入，不是凌驾于仓库代码的权威。

---

## 1. 冻结结论

1. **第二 source language 选择：C17 + C++20。** 两个正例 body 分别为独立编写的 C17 与 C++20 source，使用本机 Homebrew LLVM `clang`/`clang++` 23.1.6、`wasm-ld` 23.1.6、`wasm-tools` 1.263.0 离线构建。它们共享同一 LLVM/Clang toolchain family；因此 W6 只能声称 *spike-grade source-language heterogeneity within one LLVM/Clang family*。`P4-toolchain-independence` 是预授权 `missing`，不得被 green 隐去。
2. **Swift 不作为正例，Rust 不作为正例。** Rust 1.96.0 仅安装 host target；Swift Embedded/wasm 因 Apple/OSS swiftmodule 不匹配且所需 OSS `swiftc` 缺席而不可用。禁止安装、下载、升级或绕过 lockfile。历史 Swift artifact 是 legacy-name 反例参照，不是第二语言证据。
3. **exact world / ABI：** `pgagent:fiber@0.1.0`，world `fiber`，zero imports，唯一 export `step: func(input: list<u8>) -> result<list<u8>, string>`；canonical ABI profile 为 synchronous Component Model、32-bit linear memory、standard32/`cm32p2` core naming、UTF-8 strings。`0.1.0` 是 WIT package version，不是独立 canonical ABI version。W6 spike-local descriptor 使用 `abi_version = "w6-pgagent-fiber-step-result-v1"` 作为证据坐标；这不升版合同。
4. **同一 Engine 是主判定。** 同一 Rust host 进程内的同一个 wasmtime crate 44.0.0 `Engine` 必须加载并调用 C17 与 C++20 components；二者共用 `engine_id`、pid/start token、`config_source_sha256`、`engine_fingerprint` 与 `compiler_options_digest`。每次调用 fresh `Store` + fresh `Instance`。两个不同 engine、WAT-only body 或“配置看起来相同”都不能满足 P4 主格。
5. **loader 必须做 byte-level embedded-core inspection。** legacy/standard32 不得由 build-time descriptor 或 wasmtime surface type 单独放行。每次 load 在 component decode/precompile/deserialize 前解析原始 component bytes，递归定位 embedded core module，并精确检查 canonical core export allowlist、kind 与 signature；拒绝发生在 instantiation 和 guest entry 前。
6. **唯一可接受 green：`pass_green_spike_only`。** 它只表示本计划冻结矩阵在本机锁定/offline 环境中通过；绝不授权 production implementation/enablement、Q2/C1 批准、合同升版、W7 放行、host import/WASI、Rust/Swift readiness 或独立 compiler ecosystem diversity。

---

## 2. 范围、写域与禁止事项

### 2.1 范围内

- 新增 spike-only `v26/w6/**`：两个 source bodies、build driver、Rust host、offline ABI validator、独立 Python oracle/corpus、结构负例、identity/evidence harness、窄测试、一次 authoritative gate、README/handoff。
- 收尾文档：`docs/reviews/v26-w6-conformance-matrix-2026-12-06.md`、`docs/reviews/v26-w6-deviation-ledger-2026-12-06.md`，以及必要的 W6 Oracle adjudication 记录。
- 只读使用 W1/W2/W3/Z1a/Z3/D1/contracts/designs 证据模式。

### 2.2 明确禁止

- 不修改 `v26/contracts/**`、`v26/designs/**`、`v26/w2/**`、`v26/w3/**`、`v26/w4/**`、`v26/w5/**`、`v26/z*/**`、`v26/spikes/**`。
- 不读取、重跑或引用 `v26/w5/**` 作为 W6 前置或证据依赖；本计划未使用它。
- 不启动 W7，不引入 DuckDB/B-line，不访问网络/provider，不安装/下载/升级工具，不用 `--allow-undefined` 掩盖链接错误。
- 不把 WAT 生成物当作任一正例 source language；WAT 仅可作为 validator control/mutant harness，不计入语言多样性。
- 不降低冻结 case/cell 数量，不跳过负例，不把 required `missing` 改写成 pass，不在 full gate red 后自动重跑完整 gate。
- 不触碰启动时无关 dirty/untracked 文件；实施提交按路径逐项 add，禁止 `git add -A` / `git add .`。

---

## 3. 已核验背景与证据基线

### 3.1 合同与 ABI 事实

- `v26/contracts/wit/fiber.wit:1-6` 直接定义 `package pgagent:fiber@0.1.0`、world `fiber`、唯一 export `step(input: list<u8>) -> result<list<u8>, string>`；注释中的 `invoke/query` 只是未来候选，不是 active import（同文件 `:8-15`）。
- `v26/contracts/wit/README.md:17-26` 确认 P0 是 zero-import closed world，无 WASI/host import、无第二个 export；版本演进必须走合同升版。
- `v26/contracts/abi-lock-v0.md:44-53` 锁定 standard32/`cm32p2`、UTF-8、`cm32p2||step`、`cm32p2||step_post`、`cm32p2_memory`、`cm32p2_realloc`、`cm32p2_initialize`、`step` core shape `(param i32 i32) (result i32)`、callee 自分配 return area 并返回单 i32 pointer、result variant 12-byte layout、zero import/export 计数与 closed-schema 义务。
- `v26/contracts/abi-lock-v0.md:53` 与 `v26/z1a/run_checks.py:416-453` 证明 `wasm-tools component targets` 对 extra export 仍可 conformance pass，因此它不能替代 closed-schema equality；W6 loader 必须精确枚举 imports/exports。
- `v26/z1a/probes/artifacts/dummy-core.wat:1-18` 给出 core export signature： `cm32p2||step: (i32,i32)->i32`，`cm32p2||step_post: (i32)->()`，`cm32p2_realloc: (i32,i32,i32,i32)->i32`，`cm32p2_initialize: ()->()`，`cm32p2_memory` 为 memory。
- `v26/z1a/run_checks.py:318-340` 的既有 probe 使用 `wasm-tools component new --reject-legacy-names`；`v26/z1a/README.md:31-34` 明确 modern standard32/`cm32p2` 与 legacy glue 的边界。

### 3.2 W1/P4 与 owner scope

- `docs/plans/v26-exploratory-validation-plan-2026-12-05.md:30` 将 P4 写成可证伪命题：至少两种不同语言的 body 共享同一 ABI 并被同一引擎装载执行；`:174-178` 要求 W6 两语言正例与交叉负例。
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:127-137` 要求同一 engine/abi_version/world/standard32 profile、独立 oracle、空/非空/长度边界/对调输入、结构负例自洽信任链、semantic-only control；`:207-215` 冻结 W6-01/W6-02 的职责；`:293-297` 是 W6 四个必答题。
- `docs/reviews/v26-w6-implementation-authorization-2026-12-06.md` 明确：W6 不依赖 W5；必须同一 ABI/version/export shape 下两种不同源语言，同一 pgwasm engine instance 或同一明确 engine configuration 装载执行；结构负例必须具备自洽制品身份并证明无 guest 执行；green 只能是 `pass_green_spike_only`。

### 3.3 W2/W3 可复用纪律

- `v26/w2/pgrx/src/runtime_config.rs:1-23` 是唯一 Engine config 参照：Cranelift、fuel on、epoch off、Mach ports off、signal traps off、max wasm stack 524288。W6 选择**只读 `#[path]` include** 该源文件（相对路径在实现时由 compiler 验证），并逐字节记录 `config_source_sha256`；**不修改、不复制 W2**。若 Rust module path 机制无法接受该路径，L3 记 required missing 并停止/请求裁决，不得静默复制后声称 exact reuse。
- `v26/w2/pgrx/src/lib.rs:1631-1754` 的 `validate_abi` 只接受 `list<u8> -> list<u8>`；它不能复用为 Z1a result-shaped validator。可复用 zero-import、精确 export inventory、digest 和 failure-class 风格。
- `v26/w2/pgrx/src/lib.rs:2139-2169` 起体现正确 ownership：Engine/immutable Component 可复用，Store/Instance 每次 fresh；`get_typed_func::<(Vec<u8>,),(Vec<u8>,)>` 仍是 W2 shape，W6 必须改为 `(Result<Vec<u8>, String>,)` 且只能在 exact validator 通过后绑定。
- `v26/w2/pgrx/src/runtime_manifest.rs:36-132` 与 `runtime-manifest.json` 证明 runtime manifest 可自校验 `engine_fingerprint` / `compiler_options_digest` 且标为 non-production；W6 采用同 pattern，但 ABI block 改为 Z1a result shape、domain label 改为 W6。
- `v26/w2/harness/comparator.py:23-27` 冻结四态 vocabulary 和 boundary_text 风格；`v26/w3/harness/evidence.py:72-85,252-307` 提供 O_EXCL evidence write、schema validation、transaction-idle guard 模式。W6 不启动 PostgreSQL，因此交易 guard 简化为“无 DB connection”静态事实。
- `v25/harness/common.py` 的 canonical/sha256/scan_secrets/clean_env 可概念性复用；其 `private_dir` 禁止 source-tree evidence 且 import 私有 `v24.host.journal`，因此不得原样作为 W6 evidence store。W6 自己实现最小 O_EXCL writer 与 secret scan。

### 3.4 Z3/D1 与 toolchain 事实

- `v26/designs/engine-language-decision-v1.md` 选择 Rust + wasmtime crate、pgrx 暂定，但不是生产批准。W6 host 只需要 Rust + wasmtime crate，**不需要 pgrx/PostgreSQL**。
- `v26/z3/pgrx/src/lib.rs` 的 `describe_wasmtime_error` / `classify_component_invocation` 证明结构化 stage/trap classification 可复用为 evidence vocabulary；Z3 C API 51.0.0 与 crate 44.0.0 错配不得混入 W6，W6 只用 crate 44.0.0。
- `v26/spikes/swift-embedded-component/README.md:42-63` 是手写 canonical glue、zero-import build、16 MiB arena、fresh-instance 合理化及 Swift toolchain hard constraint 的 D1 证据。现有 `component-swift.wasm` 经 `wasm-tools print` 观察导出 legacy `memory`/`cabi_realloc`/`step` core names，缺 modern `cm32p2` names，且 build script 未使用 `--reject-legacy-names`；因此它只能作为 legacy negative reference。
- `v26/toolchain-lock.toml:49-61` 确认 Rust 1.96.0 host target only、wasm32 target absent；`:77-98` 确认 wasmtime crate 44.0.0 cache/c-api 51.0.0 并存；`:100-109` wit-bindgen CLI unavailable；`:111-127` Swift partial、required OSS swiftc absent、Embedded/wasm unavailable。
- 本机非变异 inspection（2026-12-06）确认 `/opt/homebrew/opt/llvm/bin/clang` 与 `clang++` 为 Homebrew clang 23.1.6，`wasm-ld` 为 Homebrew LLD 23.1.6，`wasm-tools` 为 1.263.0；wasmtime 44.0.0 offline resolution 实际使用 `wasmparser/wasm-encoder/wit-parser 0.246.2`（不是 baseline 草稿中的 0.246.1），本地 cache 有这些版本。clang/wasm-ld 在 lockfile 中只作为 Swift supporting tools 出现于 `:125`，不是 W6 独立 lock entries；W6 preflight 必须实测并记录它们，不得声称 lockfile 已为 W6 锁定。
- 当前 PATH 中 `uv` 可能解析到 0.8.24，而 lockfile记录 Homebrew uv 0.11.26（`v26/toolchain-lock.toml:152-166`）。所有 uv 命令前先执行进程局部 `export PATH="/opt/homebrew/bin:$PATH"` 或证明 `command -v uv` 已为 `/opt/homebrew/bin/uv` 且版本精确匹配；否则 preflight cell 为 `missing`/red，不得安装或切换用户环境。

---

## 4. 语言选择与证据边界裁决

### 4.1 候选裁决

| 候选 | 裁决 | 证据 |
|---|---|---|
| C17/clang + C++20/clang++ | **选中** | 两个真实 source languages/frontends；本机工具已安装；无需网络/安装；可满足 freestanding zero-import + handwritten canonical glue；Oracle 两轮均裁决为唯一可执行路径。 |
| Rust → wasm | 排除 | host-only Rust；wasm32 target absent；owner 禁止安装。不得使用 nightly/`RUSTC_BOOTSTRAP`/build-std 绕过。 |
| Swift Embedded → wasm | 排除为 positive | Apple/OSS swiftmodule mismatch，OSS swiftc absent；现有 artifact legacy names 且不可重建。保留为 D1/legacy evidence。 |
| Zig/TinyGo/wit-bindgen 路线 | 排除 | 工具或 CLI absent；禁止安装。 |
| WAT/WAT 变体 | 排除为 source-language positive | owner 明确“不是 merely WAT generation”。WAT 只作 validator control/mutation harness。 |

### 4.2 共享与独立的精确边界

- 两个正例共享**同一个 WIT/ABI contract、同一 canonical ABI layout、同一 engine/config、同一 corpus oracle**。
- 两个正例不得共享 body source、glue implementation source、object file、component bytes、artifact digest 或 frontend identity。C 使用 `bodies/c17/{glue.c,body.c}`；C++ 使用 `bodies/cpp20/{glue.cc,body.cc}`。
- `extern "C"` 只允许用于防止 C++ symbol mangling；最终 export names 必须仍是 exact cm32p2 names。
- 两项 glue 在算法上必然相似；这是承重限制，写入 deviation ledger。选择独立 glue 的理由是防止共享 ABI 实现把“distinct source body”测试退化为同一实现链接两次；该选择采纳多数 Oracle lanes 的保守裁决。拒绝“共享 glue 更能隔离变量”的少数方案，因为本 P4 的风险主要是伪语言多样性，不是 glue 差异噪声。
- C/C++ 均属 LLVM/Clang family 的事实不可掩盖；`P4-toolchain-independence` 永远不是 pass。

### 4.3 frontend non-interchangeability controls

- `body.c` 必须包含一个 C-only construct（例如 implicit `void*` conversion），使 `clang++ -x c++ -std=c++20` 编译它失败；第一诊断必须归因到指定 construct line。
- `body.cc` 必须包含 C++-only constructs（至少 `namespace`、`enum class`、`constexpr` 或 destructor/template 之一），使 `clang -x c -std=c17` 编译它失败；第一诊断必须归因到指定 construct line。
- `body.cc` 还必须在 `-std=c++17` 下失败，证明使用的是 C++20 而不是泛化的 C++ 子集。
- 以上交叉编译失败是 build-layer narrow checks，不是“语言 shape 在 ABI 层可见”的证据；component ABI 正确擦除 source language identity。

---

## 5. 冻结 ABI、loader 与 same-Engine 设计

### 5.1 ABI descriptor

`v26/w6/abi/expected_abi.json` 是唯一机器可读 expected ABI，schema `w6-expected-abi-v1`：

```json
{
  "schema_version": "w6-expected-abi-v1",
  "package": "pgagent:fiber@0.1.0",
  "world": "fiber",
  "abi_version": "w6-pgagent-fiber-step-result-v1",
  "profile": "standard32/cm32p2",
  "string_encoding": "utf8",
  "imports": [],
  "exports": [{
    "name": "step",
    "kind": "component-func",
    "async": false,
    "params": [{"name": "input", "type": "list<u8>"}],
    "results": [{"type": "result<list<u8>,string>"}]
  }],
  "core_exports": {
    "memory": [{"name": "cm32p2_memory"}],
    "functions": [
      {"name": "cm32p2||step", "params": ["i32", "i32"], "results": ["i32"]},
      {"name": "cm32p2_realloc", "params": ["i32", "i32", "i32", "i32"], "results": ["i32"]},
      {"name": "cm32p2||step_post", "params": ["i32"], "results": []},
      {"name": "cm32p2_initialize", "params": [], "results": []}
    ],
    "legacy_names": ["memory", "cabi_realloc", "step"]
  },
  "contract_wit_path": "v26/contracts/wit/fiber.wit"
}
```

`contract_wit_sha256` 不硬编码在本文，而由 build preflight 实测写入 `build/toolchain.json` 与 evidence；若合同 bytes 与当前读到的 `fiber.wit` 不一致， gate red。ABI descriptor 是 corroboration，不是放行依据。

### 5.2 Loader/preflight pipeline（所有 W6 artifact 唯一入口）

`v26/w6/host/src/main.rs` 调用 `preflight_component`；任何 W6 component bytes 不得绕过它直接进入 instantiate/call。顺序固定，首个失败即停：

1. `identity_verify`：lookup approved fixture identity；校验 source/descriptor/artifact/cwasm digests、frontend、approval/attestation coordinate 与 record 自洽性；此步不比较 abi_version/profile 语义，避免抢占 step 6。负例也必须显式 approved，保证不会被早期 trust chain 抢先拒绝。
2. `component_byte_parse`：用 `wasmparser 0.246.2`（`component-model` feature）解析原始 component bytes；递归处理 `Payload::ModuleSection` / `ComponentSection` 的原始字节，枚举 embedded core modules。wit-component 会同时生成 canonical-ABI `$main` 与 auxiliary fixup/shim modules（Z1a print 已有实证），因此不得把“模块数大于一”误判为 ambiguous，也不得仅凭 export names 选择一个看似 conforming 的 decoy module。inspector 必须构造保守 index-space/lift graph：core module index → core `Instance::Instantiate` → `ComponentAlias::CoreInstanceExport` → exported component `step` 对应的 `CanonicalFunction::Lift`，并解析 `CanonicalOption::Memory/Realloc/PostReturn` 实际引用的 memory/function；同时记录完整 canonical options。positive/frozen expectation 要求 resolved string encoding 恰为 UTF-8：显式 `CanonicalOption::UTF8`，或完全不含 UTF8/UTF16/CompactUTF16 encoding option 时使用 Canonical ABI 规定的隐式 UTF-8，二者等价；Memory、Realloc、PostReturn 仍必须分别显式存在，缺失任一项拒绝。UTF16、CompactUTF16、重复 option 或允许集合之外的 option 均为 `canonical_option_mismatch`；此修正仅把 encoding 的字面 token 比较改成规范 resolved-value 比较，不删除任何负例。async 必须在本步做 parser-level exact comparison：W6 固定 wasmtime crate features 不含 `component-model-async`，因此 async artifact 不可能活到 wasmtime `component_type` surface validation；wasmparser 的非验证 `ComponentFuncType.async_` 与 `CanonicalOption::Async/Callback` 解析 API 已存在于 0.246.2。inspector 在 decode 前提取 exported/lifted `step` 的 async encoding：用 `CanonicalFunction::Lift.type_index` 在 component type index space 中解析对应 `ComponentType::Func`，读取 `ComponentFuncType.async_`；component export 上的 ascribed type 只作 corroboration，不替代 lift type resolution。exact formula 为 `actual_async = (resolved lifted step ComponentFuncType.async_ = true) OR (its lift canonical options contain Async or Callback)`。若 `actual_async=true`，或 actual/expected async 位不一致，一律报 closed class `step_async`，优先级高于 generic `canonical_option_mismatch`；即使 H→G 把 expectation 改成 async=true，也绝不把 actual async artifact 当作可接受 ABI。这不启用、验证或执行 async，只是把 async shape negative 固定在 byte/load boundary。legacy/cm32p2 名称是否正确的分类统一留给 step 3。wasmparser 0.246.2 已提供 `InstanceSectionReader`、`ComponentAliasSectionReader`、`ComponentCanonicalSectionReader`、`ComponentExportSectionReader`、`ComponentFuncType.async_` 与这些 enum，API 层面可行。若 nested/topology/index-space shape 超出该保守 recognizer，拒绝 `unsupported_lift_graph`，不得猜。解析失败：`malformed_component` / `not_a_component`。
3. `core_abi_inspect`：只对 lift graph 实际指向的 main target module 精确检查 core export set 与 core import set。允许且要求上表四类 function + memory；legacy `memory`/`cabi_realloc`/`step` 或 main target 中任何额外 core export 均拒绝。函数 kind/type 必须精确匹配；memory kind 必须正确；main target 必须 zero imports（auxiliary fixup import 不算 main import，但必须被记录为 non-main evidence）。失败类：`missing_canonical_export`、`legacy_export`、`unknown_export`、`core_export_kind_or_type_mismatch`、`ambiguous_embedded_core`、`unsupported_lift_graph`、`lift_graph_mismatch`、`canonical_option_mismatch`、`core_import_present`。`ambiguous_embedded_core` 只在 zero/multiple valid lift targets 时触发；未被 lift graph 引用的 conforming-looking decoy module 不能使 artifact 通过。
4. `component_decode_or_deserialize`：positive reusable path 必须先在同一 Engine 上对**刚刚受检的原始 component bytes** 执行 `precompile_component`，计算产物 digest 并要求等于 identity 中待 deserialize 的 cwasm digest；只有绑定成立才可 deserialize cwasm。绑定失败：`cwasm_component_binding_mismatch`。test-only raw negative path 可停在 decode error，但不得 instantiation。
5. `component_surface_validate`：wasmtime `component_type` 在同一 Engine 上检查 zero imports、exact `{step}`、sync func、param/result exact shape。裸 `list<u8>` result 必须报 `result_shape` 且 `legacy_w2_shape=true`。
6. `descriptor_check`：比较 evidence descriptor 的 `abi_version/profile`；不一致拒绝 `abi_version_mismatch` 或 `profile_mismatch`。此检查永远不能替代步骤 2–5。
7. 只有全部通过后：`store_create` → `instance_create` → `step_export_bind` → `guest_call`。

负例 pass 的定义是“在预期 stage 以预期 class 拒绝，且无 Store/Instance/guest entry/effect”；不是仅仅“某处报错”。若被更早 trust chain 拒绝，ABI cell 记 `missing` 而不是 pass。

### 5.3 Exact validator

`host/src/abi.rs` 实现 closed `Ty` enum：`U8,S8,U32,String,List,Result{ok,err},Other`；wasmtime 44.0.0 `ResultType::ok()/err()` 已在 cached source 中确认存在（`wasmtime-44.0.0/src/runtime/component/types.rs:511-534`）。validator 按序输出首个 failure class：

`not_a_component`、`nonzero_imports`、`missing_step_export`、`unknown_export`、`step_not_func`、`step_async`、`param_count`、`param_name`、`param_type`、`result_count`、`result_shape`、`result_ok_type`、`result_err_type`、`abi_version_mismatch`、`profile_mismatch`。

`unknown_export` 与 `unexpected_export_set` 不得混用：额外无法识别 export 是 `unknown_export`；额外但已识别的合同候选 export（例如未来 `invoke/query` 名出现在 artifact）是 `unexpected_export_set`。W6 当前没有合法额外 export。

typed binding 只允许在 validator pass 后进行，shape 为：

```rust
get_typed_func::<(Vec<u8>,), (Result<Vec<u8>, String>,)>(store, "step")
```

wasmtime 44.0.0 typed component mapping 已确认 `result<T,E>` 对应 Rust `Result<T,E>`（cached crate `typed.rs`）。

### 5.4 Same-Engine runtime

- 新 crate `v26/w6/host` 不是 pgrx crate，不启动 PostgreSQL，不修改 W2 crate。`Cargo.toml` pin `wasmtime = "=44.0.0"`、default-features false、features exactly `runtime,cranelift,component-model`；直接 pin `wasmparser = "=0.246.2"`。`CARGO_NET_OFFLINE=true`、`RUSTUP_TOOLCHAIN=1.96.0`、`RUSTUP_AUTO_INSTALL=0`。
- 两个 binaries：`w6_cwasm_compile` 与 `w6_host` 都通过同一只读 `#[path]` include 的 W2 `runtime_config` source 构造 Engine。manifest/evidence 记录 `config_source_sha256`，并设 cell `runtime_config_exact_match` 比较 W2 source bytes；不存在 fallback copy 路径。
- `w6_host` 单进程单线程运行 primary matrix；`engine_id = w6eng-p<pid>-b<boot-or-monotonic-start-token>`。同组全部记录同一 pid/start token/engine_id/config hash；host  wrapper 必须记录 `engine_new_count` 并在 primary matrix 结束时硬断言恰好为 1。不得跨 body 创建第二个 Engine。
- 每次调用创建 fresh Store，设置 frozen finite fuel 与 `StoreLimits`（memory 64 MiB、tables 1024；与 W2 control 值一致）。fuel limit 初值冻结为 `500_000_000`；L5 corpus 若最大非 deliberately-trapping case 使用超过其 1/10，这是有效观察推翻冻结阈值，`fuel_calibration` cell 必须为 `fail` 并停止；只有测试未能执行/观察未能产生才可为 `missing`，不得静默调大。每个 case 记录 fuel consumed，但不同语言 fuel/latency equality 不是断言。
- wasmtime crate 44.0.0 是唯一 runtime。wasmtime C API 51.0.0 不参与 W6 host；版本 skew 写入 boundary。

---

## 6. Body semantics、独立 oracle 与 corpus

### 6.1 W6-defined deterministic body semantics

这不是合同语义，只是 W6 spike fixture：

- 输入为空：`err("empty input")`，精确字符串。
- 非空输入：按 byte `0x0A` 分段；若输入以 `0x0A` 结尾，丢弃且只丢弃一个最终空 segment；内部空 segment 计数。
- `lines` 为 segment 数，`total` 为 segment byte length 总和，`max` 为最长 segment byte length。len 统计按 bytes，不按 Unicode scalar。
- 输出 bytes layout：
  - offset 0..4：frontend marker，C17 为 ASCII `C17\0`，C++20 为 ASCII `CPP\0`；
  - offset 4..16：`lines,total,max` 三个 little-endian u32；
  - offset 16..：每个输入 byte `+1 mod 256`。
- 输出长度恒为 `16 + input.len()`。marker 必须由 guest body 产生，host 不得补写。
- oracle sanity vector：`hello\nworld wide\nx` → `(lines=3,total=16,max=10)`。D1 的 UTF-8 历史数字只作背景，不是 W6 expected-output source。

### 6.2 Independent oracle

`v26/w6/oracle/oracle.py` 从上述 prose 独立实现，不 import/read `host/`、`bodies/`、`harness/` 的执行产物，也不调用 Rust validator。它输出每个 case 的 expected `ok/err/trap`、expected bytes 或 trap class expectation。`corpus/gen_corpus.py` 使用 SHA-256 counter-mode deterministic stream，不依赖 Python `random` 版本。

### 6.3 Frozen corpus inventory

`stream(seed,n)` 精确定义为 SHA-256 counter-mode：seed 按 ASCII/UTF-8 原文编码、无 NUL/分隔符，counter 为 u32 big-endian 且从 0 开始逐项递增，连接 `SHA256(seed || u32be(counter))` 输出块并截断到 `n` bytes。下表 input 全部精确冻结；oracle 只负责按 §6.1 推导 expected，不得在执行期读取 guest output。Phase 0 coordinator 必须按这些 constructors 机械计算并把每例 input sha256、C17-marker expected sha256、CPP-marker expected sha256、lines/total/max、expected kind 嵌入 `registry.json`；任何值缺失即 Phase 0 incomplete，不得进入 lanes。

| case | exact input construction | expected |
|---|---|---|
| C00 | empty byte string | `err("empty input")` |
| C01 | `[0x00]` | ok；wrap byte `0x01` |
| C02 | ASCII `\n` | lines=1,total=0,max=0 |
| C03 | ASCII `\n\n` | lines=2,total=0,max=0 |
| C04 | ASCII `abc` | oracle exact |
| C05 | ASCII `abc\n` | oracle exact |
| C06 | ASCII `a\r\nb\r\n` | oracle exact |
| C07 | ASCII `\na\n\nb\n\n` | oracle exact |
| C08 | bytes `[00 ff 41 0a ff 00]` | wraparound exact |
| C09 | UTF-8 `你好\n世界\nx` | byte-length stats exact |
| C10 | ASCII `x` repeated 4096 | max=4096 |
| C11 | `stream("w6-c11",65535)` | boundary exact |
| C12 | `stream("w6-c12",65536)` | boundary exact |
| C13 | `stream("w6-c13",65537)` | boundary exact |
| C14 | concatenate `line-%06d\n` with zero-based ASCII line numbers until length ≥ `220*1024`, then truncate to exactly `220*1024` bytes | oracle exact |
| C15 | `stream("w6-c15",2*1024*1024)` | oracle exact |
| C16a/C16b | C16a=ASCII `alpha\nbeta\n`；C16b=ASCII `beta\nalpha\n` | 两输出必须不同；语义敏感性控制 |
| C17 | `0x00` repeated `16*1024*1024+1` bytes | typed ABI 不返回；冻结机制为 canonical lowering 调用 `cm32p2_realloc` 分配输入时超过 16 MiB arena，glue 执行 explicit `unreachable`/`__builtin_trap`，expected `trap_variant=unreachable`、`canonical_realloc_entered=true`、`step_entered=false`，不得当作 `err` |

`corpus/expected/*.bin` 与 `corpus/manifest.json` 在 L1 生成后冻结；gate 重新生成并 byte-compare，防止 oracle drift。每个非空 case 同时比较 C17 vs oracle、C++20 vs oracle、以及规范化 marker 后的 C17 vs C++ semantic payload；marker 本身必须分别等于 `C17\0`/`CPP\0`。

`W6-SEM-01` 是 semantic-negative control：构造一个 ABI 完全正确但故意把 `+1` 变换或统计规则改错的 body。它必须通过 identity 与 ABI validation、允许 guest call；oracle comparator 必须检出 exact bytes mismatch。若它与 oracle 完全相同，则 corpus/oracle 区分力 cell `fail`。该 case 证明“类型正确但语义错误”不会被结构 pass 吞掉。

---

## 7. 构建与 artifact identity

### 7.1 Offline build pipeline

`v26/w6/build/build_components.py` 对每个 frontend 独立执行：

```text
clang/clang++ --target=wasm32-unknown-unknown \
  -x c|c++ -std=c17|c++20 -O2 -ffreestanding -nostdlib \
  -fno-stack-protector -g0 -ffile-prefix-map=<root>=. -Wall -Wextra -Werror \
  [C++: -fno-exceptions -fno-rtti -fno-threadsafe-statics -nostdinc++ -Wglobal-constructors] \
  -c glue + body
wasm-ld --no-entry --export-memory=cm32p2_memory --strip-all [objects] -o <frontend>.core.wasm
wasm-tools validate <frontend>.core.wasm
wasm-tools component embed v26/contracts/wit/fiber.wit <frontend>.core.wasm -o <frontend>.embedded.wasm
wasm-tools component new --reject-legacy-names <frontend>.embedded.wasm -o <frontend>.component.wasm
wasm-tools validate <frontend>.component.wasm
```

精确 argv、cwd、env allowlist、absolute tool paths、version output sha256、input/output sha256 都进 `fixtures/build-manifest.json`。禁止 `--allow-undefined`；`memcpy/memmove/memset/memcmp` 必须由各自 glue 定义，C++ 若产生 `__cxa_*` 或 constructor dependency 则 build fail。componentization 必须带 `--reject-legacy-names`；该 build-time control 是 corroboration，不替代 runtime byte parser。

每个 component 在两个不同 temp dirs 各 build 一次并要求 byte-identical；cwasm 也 compile 两次并要求 byte-identical。Build 记录含 core/embedded/component/cwasm digest、`wasm-tools print` import audit、`wasm-tools component wit` 输出及其 sha256。所有结果都是实施阶段实测；本计划不虚构已完成 build。

### 7.2 Identity schema

`v26/w6/fixtures/identities.json` schema `w6-identities-v1`。每条 record：

```json
{
  "fixture_id": "c17-positive",
  "artifact_role": "positive|negative|control",
  "frontend": {"lang": "c17|cpp20|wat-control|mutant", "driver": "clang|clang++|wasm-tools", "driver_version": "...", "flags_sha256": "..."},
  "source_digest": "sha256|null",
  "descriptor_digest": "sha256",
  "artifact_digest": "sha256",
  "component_sha256": "sha256",
  "cwasm_digest": "sha256|null",
  "abi_version": "w6-pgagent-fiber-step-result-v1",
  "profile": "standard32/cm32p2",
  "presentation_lane": "c17|cpp20|neutral",
  "source_lane": "c17|cpp20|wat-control|mutant",
  "approval_id": "uuid",
  "attestation_id": "uuid",
  "expected_runtime_result": "accept|reject_at_<stage>|semantic_mismatch_detected"
}
```

digest 派生沿用 W2 canonical JSON/SHA-256 discipline，但 domain tag 必须换成 `v26-w6-spike-artifact-digest-v1\0…` 与 deterministic UUID namespace，避免与 W2 撞域。`cwasm_digest=null` 只允许两类 negative：(i) `not_a_component`/malformed precompile negative；或 (ii) G→H artifact-negative 自身 bytes 被冻结为在 decode/precompile 前的 `component_byte_parse` 拒绝，包括 V11 `step_async`。positive、H→G expectation mutation 使用的 baseline/control artifact（包括 V11 H→G 的 sync baseline）、以及所有其他可 precompile 的 ABI negatives 必须有实际 cwasm digest。identity verifier 必须执行该 null-eligibility rule 并继续校验 digest 与坐标；loader 不得 precompile/deserialize null-cwasm artifact，raw negative 绝不得 instantiate。identity verifier 不声称 catalog/PG trust-chain executor。

### 7.3 Runtime manifest

`v26/w6/host/runtime-manifest.json` schema `w6-spike-runtime-manifest-v1`，`non_production=true`，`production_canonical_fingerprint_status="missing"`。inputs 至少含 rust_toolchain、wasmtime、engine_config、compiler_config、serialization、abi、config_source_sha256。W6 formulas 使用 domain `w6-spike-engine-fingerprint-v1` 与 `w6-spike-compiler-options-v1`。若 engine/compiler config serialization inputs 与 W2完全一致，`compiler_options_digest` 可对照 W2 的 `1f1eb8de…`；但 W6 domain/abi block 不同，不得硬抄 W2 engine fingerprint。Host 启动 self-verify，Python harness independent recompute，二者不一致即 fail。

---

## 8. ABI/交叉负例矩阵

### 8.1 单变量 validator mutants

`v26/w6/abi_negatives/gen_negatives.py` 生成 baseline WAT control 与 mutant components；每个 mutant 只改变一个 ABI 维度，bodies 可以 `unreachable`，因为正确 validator 必须在 call 前拒绝。baseline WAT control 是 validator control，**不是语言 positive**。Gate re-derives mutants 并证明只有命名变量不同。

| ID | mutated variable | G→H expected | H→G expected |
|---|---|---|---|
| V01 | export name `STEP`（合法 kebab-case 全大写单词；core module 与 baseline 逐字节相同，仅 component export 名变化） | `missing_step_export` at `component_surface_validate` | same class |
| V02 | extra component export `step2` | `unknown_export` at surface validate | `not-applicable`：baseline artifact 无 extra export，单纯 host expectation mutation 不能产生 actual unknown export |
| V03 | param name `data` | `param_name` | same class |
| V04 | param element `list<s8>` | `param_type` | same class |
| V05 | second param `extra: u8`（G→H 制品的 core `cm32p2||step` 必然随 canonical lowering 变为 `(i32,i32,i32)->(i32)`，此为命名变量的一部分；其余 core exports/imports、canonical options、lift graph 与 baseline 相同） | `core_export_kind_or_type_mismatch` at `core_abi_inspect`（无 deserialize/Store/Instance/guest） | `param_count` at `component_surface_validate`（baseline 制品 + 变异 ExpectedAbi） |
| V06 | ok type `list<u32>` | `result_ok_type` | same class |
| V07 | err type `list<u8>` | `result_err_type` | same class |
| V08 | ok omitted | `result_ok_type` | same class |
| V09 | err omitted | `result_err_type` | same class |
| V10 | bare `list<u8>` result | `result_shape` + `legacy_w2_shape=true` | same class |
| V11 | async export | 若 wasm-tools 1.263 可构造 async mutant，`step_async` at `component_byte_parse`（wasmtime decode 前）；若不可构造，仅 G→H 为 preauthorized bounded missing `W6-MISS-01` | H→G 将 expected async 置 true；sync baseline 与 expected 的 async 位在 `component_byte_parse` 比较，必须报 `step_async`。此方向不依赖 async artifact 构造能力，始终是 required realizable cell |
| V12 | one WASI-profile import | `nonzero_imports` at surface validate | `not-applicable`：baseline artifact 是 zero imports，host expectation mutation 不能产生 actual import |
| V13 | descriptor `abi_version=w2-pgagent-fiber-step-v1` | `abi_version_mismatch` | same class |
| V14 | core module instead of component | `not_a_component` at `component_byte_parse`（早于 decode/precompile） | `not-applicable`（无 host expectation 可 mutate） |

G→H 表示 guest/artifact mutant + frozen host expectation；H→G 表示 baseline artifact + mutated `ExpectedAbi`。在两个方向都可表示时，两类必须命中同一 closed class，证明拒绝不依赖 artifact 标签；方向性不可能的 cell 不得被强行解释为同 class。`registry.json` 必须静态冻结每个 V/XP 方向的 requiredness、allowed state、expected stage/class 与 rationale，尤其包括 `W6-NA-V02-HG`、`W6-NA-V12-HG`、`W6-NA-V14-HG` 三个 `not-applicable` ID，以及 `W6-MISS-01` 仅覆盖 V11 G→H construction inability 的 bounded missing。任何未登记 NA/missing 都是 unexpected，不得临时解释。

2026-12-06 final independent review correction（`docs/reviews/v26-w6-final-plan-review-2026-12-06.md`）：V11 不再假设 async artifact 可进入 wasmtime surface validator；`step_async` 被冻结为 decode 前 parser-level async-bit/canonical-option comparison。V02/V12 H→G 的方向性不可能不是删除 coverage，而是显式 reference-only NA；unknown-export 双向实际 coverage 由 V02 G→H + XP03/XP04 承担，type-mismatch 双向实际 coverage 由 V06 G→H/H→G + XP05/XP06 承担，wrong-language/legacy 双向实际 coverage 由 XP01/XP02 承担。

2026-12-06 V01 semantic correction（`docs/reviews/v26-w6-oracle-adjudication-2026-12-06.md` §4）：原 `Step` 不是合法 component extern name，会在 `component_decode_or_deserialize` 被拒，无法到达冻结 stage。V01 改为 `STEP`，期望不变；同时检验 export 名精确大小写匹配。V01 G→H mutant 的 core module 必须与 baseline 逐字节相同；按既有 `missing_step_export_stage_rule`，`core_abi_inspect` 无 lift target 时 defer，由 `component_surface_validate` 报 `missing_step_export`。

2026-12-06 V05 semantic correction（`docs/reviews/v26-w6-oracle-adjudication-2026-12-06.md` §5）：Canonical ABI 将 component 参数与 core 签名耦合；不存在零 flat 宽度的 component 参数类型，任何真实的第二参数都会改变 `cm32p2||step` core 签名，因此 G→H 制品必然先在 `core_abi_inspect` 以 `core_export_kind_or_type_mismatch` 被拒，无法到达 `param_count`。V05 G→H 期望改为该实际首个失败；H→G 保持 `param_count` at `component_surface_validate` 且为 required。这是“两方向必须同 class”规则唯一的登记例外，原因是两方向制品字节不同，不是标签依赖；不新增 deferral 规则，不改变 stage 顺序或 core 精确检查。V05 的单变量证明须同时确认 component 参数变化与 core `cm32p2||step` 签名变化恰为上述 canonical 对应，其余全部与 baseline 相同。

2026-12-06 V11 cwasm null correction（`docs/reviews/v26-w6-oracle-adjudication-2026-12-06.md` §6）：§7.2 的 null-cwasm allowance 被窄化扩展为覆盖自身 bytes 在 `component_byte_parse` 冻结拒绝的 G→H artifact-negative（含 V11 `step_async`）。这不改变 V11 H→G sync baseline 的 cwasm 要求，不扩展到 V05/V01–V10/V12/V13，不授权 precompile/deserialize/instantiate null-cwasm artifact。

### 8.2 Bidirectional wrong-language shape（provenance/presentation pairs）

正确 component ABI 会擦除 source-language identity；因此“wrong-language”不是、也不能是 loader 读取语言标签。冻结两层含义：

- construction/approval：由某一 frontend provenance 产生的 ABI-defective artifact，经显式 digest/provenance approval 后，presented through 相反 language lane；这样早期 trust chain 不会抢先拒绝。
- rejection：loader 只根据 actual byte/core/component ABI shape 拒绝，绝不读取 `source_lane`/`presentation_lane` 作为 rejection 输入。

冻结 cases：

| case | construction → presentation | defect | expected |
|---|---|---|---|
| XP01 | C17-produced → C++20 lane | legacy core names | `legacy_export` at `core_abi_inspect`，无 instantiation/guest |
| XP02 | C++20-produced → C17 lane | legacy core names | `legacy_export` at `core_abi_inspect`，无 instantiation/guest |
| XP03 | C17-produced → C++20 lane | unexpected extra core export | `unknown_export` at `core_abi_inspect`，无 instantiation/guest |
| XP04 | C++20-produced → C17 lane | unexpected extra core export | `unknown_export` at `core_abi_inspect`，无 instantiation/guest |
| XP05 | C17-produced → C++20 lane | ok type `list<u32>` | `result_ok_type` at `component_surface_validate`，无 guest |
| XP06 | C++20-produced → C17 lane | ok type `list<u32>` | `result_ok_type` at `component_surface_validate`，无 guest |
| XP07 | valid C17 → C++20 lane | no ABI defect | ABI/load accepts；但 comparator 不得给予 C++20 language credit |
| XP08 | valid C++20 → C17 lane | no ABI defect | ABI/load accepts；但 comparator 不得给予 C17 language credit |

XP07/XP08 是关键控制：若 loader 因 lane label 拒绝 valid artifact，则它在测试 label plumbing 而非 ABI independence，对应 cell fail。真正 P4 language credit 只来自 `source_lane`、`frontend`、source digest、build provenance 与artifact digest 全部自洽的两个 positives。

`W6-CTL-SAME-LANG`（C17+C17 或 C++20+C++20）与 `W6-CTL-WAT`（C17+WAT control）必须在 pair comparator 中被拒绝为 P4 evidence；它们不需要进入 guest。

---

## 9. Evidence schema、四态与 handoff

### 9.1 Run/evidence layout

每次运行使用新 `run_id`，格式 `w6-<UTCYYYYMMDDTHHMMSSZ>-<pid>x<ns>`。路径：

```text
v26/w6/evidence/<run-id>/<case-id>.json
v26/w6/evidence/<run-id>/summary.json
v26/w6/evidence/<run-id>/harness-log.json
v26/w6/handoff/w6-to-w7.json   # 仅 authoritative gate 写
```

所有 evidence JSON 用 O_EXCL 创建，文件 0600、目录 0700，禁止覆盖；每次 repair/narrow rerun 都使用新 run_id 或清晰 `attempt_kind=repair_rerun` 且不覆盖旧证据。错误文本只保留 sha256 与 bounded preview，绝对路径 scrub；所有 records 运行 secret scan。W6 无 DB connection，因此“无打开数据库事务”是静态事实；若未来引入 DB，必须先恢复 W3 transaction-idle guard。

### 9.2 Per-case evidence schema

```json
{
  "schema_version": "w6-evidence-v1",
  "run_id": "...",
  "case_id": "W6-ABI-V06-GH",
  "attempt_kind": "valid|invalid|repair_rerun",
  "supersedes_run_id": null,
  "frontend": {"lang": "c17", "driver": "clang", "driver_version": "...", "flags_sha256": "..."},
  "identity": {"artifact_digest": "...", "source_digest": "...", "descriptor_digest": "...", "component_sha256": "...", "cwasm_digest": "..."},
  "stage": {"name": "abi_validate", "outcome": "rejected", "class": "result_ok_type", "observed_abi_sha256": "..."},
  "byte_inspection": {"target_core_count": 1, "lift_graph_sha256": "...", "module_index": 0, "instance_index": 0, "core_func_index": 0, "canonical_options": ["utf8", "memory", "realloc", "post_return"], "main_imports_sha256": "...", "nonmain_modules_sha256": "...", "exports_sha256": "...", "legacy_names_found": [], "unknown_exports_found": []},
  "engine": {"engine_id": "...", "pid": 0, "start_token": "...", "config_source_sha256": "...", "wasmtime": "44.0.0", "engine_fingerprint": "...", "compiler_options_digest": "...", "same_engine_group": "primary-1", "engine_new_count": 1},
  "lifecycle": {"store_id": null, "instance_id": null, "deserialize_attempted": false, "guest_entered": false},
  "call": {"kind": "ok|guest_err|trap|not_called", "output_sha256": null, "output_bytes_ref": null, "error_sha256": null, "trap_variant": null, "fuel_consumed": null},
  "oracle": {"case_id": "C04", "expected_sha256": "...", "observed_sha256": "...", "comparison": "exact|mismatch|not-run"},
  "cells": [{"cell_id": "...", "state": "pass|fail|not-applicable|missing", "expected": "...", "observed": "...", "reason": "..."}],
  "raw_refs": {"name": "sha256"},
  "authorization_boundary": "spike_only_not_production",
  "boundary_text": "本证据仅支持 v26 W6/P4 在本计划冻结版本、夹具、工具链、调度及故障窗口下的对应四态判断。证据等级为闸门级，执行状态以 run evidence 为准，未覆盖项以 deviation ledger 与 preauthorized missing registry 为准。对应总计划 §6 的停止映射已在 summary 中列明。本证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。"
}
```

### 9.3 四态 semantics

- `pass`：预期观察被实际作出；负例中“预期 stage + 预期 class + 无 guest entry”才是 pass。
- `fail`：实际观察与冻结 expected 相矛盾，包括 comparator 未检出 semantic-negative、valid artifact 因语言 lane label 被拒、两个 positive 使用不同 engine。
- `missing`：所需观察无法作出（tool absent、offline dependency resolution fail、API absent、artifact 未构建、必要 evidence 未写）。required missing 使 gate red；只有 `registry.json` 预授权 ID 可保留为 bounded missing。
- `not-applicable`：只允许 registry 静态列出的方向性不可能，exact IDs 为 `W6-NA-V02-HG`、`W6-NA-V12-HG`、`W6-NA-V14-HG`。不得替代任何 required positive/negative；这些 NA 是 reference-only rationale records，不计作实际 negative execution coverage。

`summary.json` schema `w6-summary-v1` 包含 result、case_states、cell_counts、required_missing、preauthorized_missing、unexpected_missing、evidence_sha256、run lineage、red_cases、authorization_boundary。summary 与 handoff 的 `preauthorized_missing` 必须由同一 `registry.json` 生成并逐字相等，避免 W3 曾出现的 registry/handoff 漂移。

### 9.4 Run-scoped handoff shape

`v26/w6/handoff/w6-to-w7.json` schema `w6-to-w7-v1`，keys exactly：

```json
{
  "schema_version": "w6-to-w7-v1",
  "run_id": "...",
  "gate_result": "pass_green_spike_only",
  "summary_sha256": "...",
  "authorization_boundary": "spike_only_not_production",
  "supported_spike_invariants": [],
  "preauthorized_missing": [],
  "forbidden_dependencies": [
    "production_enablement",
    "q2_c1_implementation_approval",
    "contract_version_upgrade",
    "w7_release",
    "host_imports_or_wasi",
    "rust_or_swift_wasm_readiness",
    "independent_compiler_ecosystem_diversity",
    "postgresql_catalog_or_trust_chain_executor",
    "performance_or_latency_guarantee"
  ],
  "positive_artifacts": [],
  "engine_coordinates": {},
  "corpus_coordinates": {},
  "open_spike_gaps": []
}
```

`gate_result` 只能填 `pass_green_spike_only`；该文件只在 green gate 后由 `run_checks.py` 唯一写入。red 不写 handoff。

### 9.5 Preauthorized missing registry

初始 registry only：

| ID | dimension |
|---|---|
| W6-MISS-01 | wasm-tools 1.263 async-lift mutant G→H 构造能力（若不可构造）；不覆盖、也不豁免 V11 H→G realizable cell |
| W6-MISS-02 | clang `producers` custom section 是否区分 C17/C++20（只作 corroborating signal） |
| W6-MISS-03 | PostgreSQL catalog/executor integration |
| W6-MISS-04 | host imports / handwritten glue with host imports |
| W6-MISS-05 | other frontends / independent compiler ecosystems |
| W6-MISS-06 | performance/latency |
| W6-MISS-07 | C++ runtime features（exceptions/RTTI/libc++/threads/static constructors） |
| W6-MISS-08 | production canonical engine fingerprint inputs |
| W6-MISS-09 | **P4 toolchain independence**（C/C++ 同属 LLVM/Clang family） |

这些 ID 是 bounded gaps，不是 pass。green closeout 必须逐项复制到 deviation ledger 与 handoff。

### 9.6 Static not-applicable / requiredness registry

`registry.json` 除 missing registry 外，还必须包含 machine-readable `static_not_applicable` 与 `cell_requiredness` maps。初始 static NA registry exactly：

| ID | cell | rationale | allowed state |
|---|---|---|---|
| `W6-NA-V02-HG` | V02 H→G | baseline artifact has no extra component export; mutating only host expectation cannot manufacture an actual unknown export | `not-applicable` only |
| `W6-NA-V12-HG` | V12 H→G | baseline artifact has zero imports; mutating only host expectation cannot manufacture an actual nonzero import | `not-applicable` only |
| `W6-NA-V14-HG` | V14 H→G | a non-component input has no valid host expectation counterpart to mutate | `not-applicable` only |

All other V01–V14 and XP01–XP08 directions are required realizable cells unless `W6-MISS-01` is explicitly triggered for V11 G→H construction. `cell_requiredness` must say whether each cell is `required-pass`, `required-negative-rejection`, `bounded-missing-if-triggered`, or `reference-only-not-applicable`; absent/unknown entries are harness schema errors, not implicit NA.

---

## 10. Orchestrate lanes（路径独占）

**Phase 0 coordinator freeze**（先于并行 lanes）：创建 `v26/w6/registry.json`、`v26/w6/abi/expected_abi.json`、空目录骨架与接口 schema；创建后这些文件对 lanes 只读。不得创建或修改本计划以外的代码。

| Lane | 独占写路径 | 责任 | 不得写 |
|---|---|---|---|
| A frontend/build | `v26/w6/bodies/**`、`v26/w6/build/**`、`v26/w6/artifacts/positive/**`、`v26/w6/fixtures/build-manifest.json` | C17/C++20 positive source+glue、offline build、reproducibility、frontend xbuild failures、positive artifact digests | host/oracle/harness/registry/negative artifacts |
| B host/runtime | `v26/w6/host/**` | Rust host crate、byte parser、surface validator、same-Engine executor、cwasm compiler、runtime manifest self-check | bodies/oracle/harness/registry |
| C oracle/corpus/negatives | `v26/w6/oracle/**`、`v26/w6/corpus/**`、`v26/w6/abi_negatives/**`（含 `abi_negatives/artifacts/**`） | independent oracle、deterministic corpus、semantic negative、WAT baseline/mutants、XP negative artifact source/recipes/build outputs | bodies/host/harness/registry/positive artifacts |
| D harness/identity/evidence | `v26/w6/harness/**`、`v26/w6/fixtures/identities.json`、`v26/w6/fixtures/manifest.json`（不含 Lane A 的 `fixtures/build-manifest.json`） | identity deriver/verifier driver、four-state comparator、O_EXCL evidence writer、secret scan、host client | bodies/host/oracle/registry |
| Coordinator serial integration | `v26/w6/run_checks.py`、`v26/w6/README.md`、`v26/w6/evidence/**`、`v26/w6/handoff/**`、`docs/reviews/v26-w6-*.md`、git add/commit | 接口集成、窄测试、唯一 full gate、closeout、审计与提交 | 不与 lanes 并发写同一路径 |

Lanes 通过已冻结 schemas/artifacts 交互；任何接口变更必须停止并由 coordinator 更新计划或请求 Oracle 裁决，不得并行协商改文件。

---

## 11. Narrow tests 与唯一 authoritative gate

### 11.1 Narrow layers（都不是 gate）

所有 Python layer 命令在仓库根执行；先确保 uv PATH 规则。每层输出 `LAYER PASS <name>` 或 `LAYER FAIL <name>`，不得写 `summary.json` 或 handoff，不得打印 `RESULT PASS`。

| Layer | Command | 必要断言 |
|---|---|---|
| L0 preflight | `uv run --frozen python v26/w6/run_checks.py --layer preflight` | clang/clang++/wasm-ld/wasm-tools/uv/python/rustup exact facts；no network env；wasm32 Rust absent 记录；Swift blocker 记录；wasmparser 0.246.2 cache/API inspection；未安装不修复 |
| L1 oracle | `uv run --frozen python v26/w6/run_checks.py --layer oracle` | oracle self-test、corpus deterministic regeneration byte equality、semantic-negative expectation、mutation table only-one-variable、identity derivation roundtrip |
| L2 build | `uv run --frozen python v26/w6/run_checks.py --layer build` | C/C++ compile/link/componentize、zero imports、modern cm32p2 names、double-build byte equality、xbuild failures attributed to designated construct lines、`--reject-legacy-names` build control |
| L3 host unit | `cd v26/w6/host && RUSTUP_TOOLCHAIN=1.96.0 CARGO_NET_OFFLINE=true cargo test --offline` | closed Ty mapping、ResultType ok/err、export inventory、byte parser recursion、legacy/unknown/missing signatures、runtime manifest self-verify |
| L4 abi matrix | `uv run --frozen python v26/w6/run_checks.py --layer abi` | positives + V01–V14 G→H/H→G + XP01–XP08；exact stage/class；无 guest entry |
| L5 corpus | `uv run --frozen python v26/w6/run_checks.py --layer corpus` | same Engine positive invocation、C/C++ vs oracle、C16 sensitivity、err/trap classification、fresh Store/Instance、fuel under threshold except deliberate trap |
| L6 dry integration | `uv run --frozen python v26/w6/run_checks.py --layer integrate` | registry/schema consistency、identity manifests、summary/handoff dry validation、no evidence write |

### 11.2 Authoritative gate（只跑一次）

窄测试全绿后，协调者串行执行且只执行一次：

```bash
export PATH="/opt/homebrew/bin:$PATH"  # 仅当 command -v uv 不是锁定 Homebrew uv；进程局部，不安装工具
uv run --frozen python v26/w6/run_checks.py
```

Gate 必须 fresh 执行 L0–L6 的全部 declared checks、使用新 run_id、写 append-only evidence/summary/handoff。stdout 末行只允许 `RESULT PASS` 或 `RESULT FAIL`；exit 0 且 summary `gate_result=pass_green_spike_only` 才是 green。owner 明确不授权 red 后自动重跑完整 W6 gate；历史上的一次 repair-rerun budget 只作为未消耗预算记录，任何例外需 owner 新授权。窄 layer 在实施阶段可修复重跑，但必须保留无效/修复证据，不得把 full gate 当作调试循环。

### 11.3 Closeout

只有 green 后，coordinator 才串行执行 closeout；red 只保留 append-only evidence/summary/harness-log 并停止，不写 handoff、不生成收尾 reviews、不提交、不推送。green closeout：

1. 更新 `v26/w6/README.md`：命题、运行方式、矩阵、evidence index、边界。
2. 生成/更新 `docs/reviews/v26-w6-conformance-matrix-2026-12-06.md`：W6-01/W6-02 × case × cell 四态映射。
3. 生成/更新 `docs/reviews/v26-w6-deviation-ledger-2026-12-06.md`：C/C++ same LLVM family、toolchain independence missing、草案 ABI status、手写 glue、平台/toolchain限制、未验证生产引擎集成、性能/host imports/Rust/Swift 等全部 gaps。
4. 写 run-scoped `v26/w6/handoff/w6-to-w7.json`；red 不写 green handoff。
5. `git status` 审查；按路径逐项 add；逐路径审计无 secrets；提交并推送仅在 owner 授权链仍有效且 closeout 完成后进行。本文档的 Deep Plan 阶段不提交。

---

## 12. Implementation order

1. Coordinator 冻结 registry、expected ABI、schemas、case inventory 与 lane接口。
2. Lane C 先实现 oracle/corpus/L1；oracle 不读 body 实现。
3. Lane A 实现 bodies/build/L2，包括 cross-frontend failure evidence 与 reproducibility。
4. Lane B 实现 host crate、byte parser、surface validator、runtime manifest、L3；offline resolution 失败则 required missing，不改用网络。
5. Lane C 实现 baseline/mutants/XP recipes；Lane B 配合 validator tests，但写路径仍分离。
6. Lane D 实现 identity/evidence/comparator；fixture identities 与 actual artifact digests 由 build output 重新派生。
7. Coordinator 集成 L4/L5/L6 narrow layers；逐层修复，禁止跑 full gate 调试。
8. 全部窄层 green 后运行唯一 full gate。
9. Closeout、review、按路径提交/推送；red 则保留 evidence 停止。

---

## 13. Execution index

| Work item | Goal | Done when | Key files | Dependencies | Size |
|---|---|---|---|---|---|
| WI-0 freeze interfaces | 冻结 ABI/registry/schema/case inventory | lanes 只读接口；无语义 TBD | `v26/w6/registry.json`、`v26/w6/abi/expected_abi.json` | 本计划 | S |
| WI-A frontend/build | C17/C++20 components + provenance | L2 green；digest/reproducibility/xbuild evidence齐全 | `v26/w6/bodies/**`、`v26/w6/build/**` | Z1a ABI、clang/wasm-ld/wasm-tools present | L |
| WI-B host/runtime | exact parser/validator + same Engine executor | L3 green；same engine enforcement；typed result binding only post-validation | `v26/w6/host/**` | wasmtime 44.0.0、wasmparser 0.246.2 offline cache、W2 config pattern | L |
| WI-C oracle/corpus/negatives | independent corpus + mutation matrix | L1/L4 narrow expectations frozen；semantic negative detectable | `v26/w6/oracle/**`、`v26/w6/corpus/**`、`v26/w6/abi_negatives/**` | none runtime; ABI interface | L |
| WI-D harness/identity/evidence | digest identities + four-state append-only evidence | L6 dry validation green；registry summary/handoff same source | `v26/w6/harness/**`、`v26/w6/fixtures/identities.json`、`v26/w6/fixtures/manifest.json` | W2/W3 harness discipline | M |
| WI-E gate/closeout | one full gate + reviews/handoff | 唯一 run 完成；green `pass_green_spike_only` 或 red stop | `v26/w6/run_checks.py`、`README`、reviews、handoff | WI-0/A/B/C/D | M |

---

## 14. Risks、未决与停止规则

1. **Build feasibility 未实测。** clang/wasm-ld/wasm-tools 在场不等于成功产出 conforming components；L2 是 narrow implementation-stage check。若 `--export-memory`/cm32p2 scheme 或 componentization 失败，有效执行但失败为 `fail`；工具缺席/依赖不可解析导致无法执行为 `missing`，不得改 Swift/Rust/WAT 或 descriptor-only。
2. **Offline Rust dependency resolution 未实测。** cache 观察不是 build result；L0/L3 必须验证。缺 crate/API 时 red/missing，不联网。
3. **`cm32p2_initialize`/post-return exactness 是 W6 spike-local closed profile。** 它由 Z1a dummy/template 与本次 Oracle 裁决支持；若 canon/wit-component 语义后来发现过度约束，必须记录 semantic conflict 并交 Oracle，不得静默放宽。
4. **uv PATH drift** 是环境偏差；只允许进程局部 PATH 矫正到已装 Homebrew uv，禁止安装。
5. **语义冲突处理：** 若执行证据与 Oracle 裁决冲突，以实测为事实并停止相关格；需要语义取舍时调用 Oracle 并写 `docs/reviews/v26-w6-oracle-adjudication-2026-12-06.md`。不得静默选择。
6. **Reference-only limitations preserved:** async execution/validation is outside the frozen wasmtime feature set; V11 evidence is limited to parser-level rejection/classification and never claims async runtime support. V02/V12 H→G remain reference-only directional impossibilities rather than executed negatives; actual bidirectional wrong-language/unknown-export/type-mismatch coverage is preserved through the XP matrix and the realizable V cells. If wasm-tools cannot construct the V11 async mutant, only V11 G→H is bounded missing under `W6-MISS-01`; V11 H→G remains required.
7. **停止条件：** P4 被对抗向量证伪、无法构建任一 positive、same-engine 无法证明、loader 无法在 load boundary 拒绝 legacy/unknown/type mismatch、或 required missing 出现，full gate red 并停止。不得自动第二次 full gate。

---

## 15. 参考输入

- `docs/reviews/v26-w6-implementation-authorization-2026-12-06.md`
- `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` §1、§4、§5 W6、§6
- `docs/plans/v26-w3-w9-autonomous-schedule-2026-12-05.md` §0–§4、2026-12-06 addendum
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` §3.5、§3.7 W6、§3.9 W6、§3.10
- `v26/contracts/wit/fiber.wit`、`v26/contracts/wit/README.md`、`v26/contracts/abi-lock-v0.md`
- `v26/designs/engine-language-decision-v1.md`、`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §6.1–§6.2、§7–§10
- `v26/z1a/**`、`v26/z3/c/**`、`v26/z3/pgrx/**`、`v26/spikes/swift-embedded-component/**`（均只读）
- `v26/w2/**`、`v26/w3/**`（仅 harness/evidence/fresh-instance/closeout patterns）
- `v26/toolchain-lock.toml`
- Oracle adjudication/builder exports listed in the header
