# v26 pgagent:fiber canonical ABI lock `abi-lock-v0`

日期：2026-12-04 · 版本签章：**v0-draft**（草案，不是冻结） · 适用计划：`docs/plans/v26-z1a-wit-contract-plan-2026-12-03.md` · 上游权威：`v26/designs/pgwasm-1.0-engine-2026-12-03.md` §6.1/§6.2

> 本文件把 `pgagent:fiber@0.1.0` world 的 canonical ABI 行为逐项分成「规范约束」与「锁定工具链实测观察」。实测列只覆盖 `v26/toolchain-lock.toml` 记录的本机工具链；它不是跨版本普遍承诺。Z2/Z3/Z4 裁决落地前本签章不冻结。

## 文件头：digest 输入全集

本草案的 digest 输入全集定义为下列文件的 canonical UTF-8/LF 文本字节流或二进制字节流。`v26/z1a/probes/artifacts/digest-manifest.json` 是每次机检生成的 digest 输出，不作为输入；`artifacts/host_probe` 是本地构建缓存二进制，也不作为语义证据输入。

<!-- z1a-digest-inputs:begin -->
- `v26/contracts/wit/fiber.wit`
- `v26/contracts/wit/README.md`
- `v26/contracts/wit/reserved-keywords.txt`
- `v26/contracts/abi-lock-v0.md`
- `v26/z1a/run_checks.py`
- `v26/z1a/probes/step_probe.wat`
- `v26/z1a/probes/host_probe.c`
- `v26/z1a/probes/extra-export.wit`
- `v26/z1a/probes/extra-import.wit`
- `v26/z1a/probes/artifacts/step-core.wasm`
- `v26/z1a/probes/artifacts/step-embedded.wasm`
- `v26/z1a/probes/artifacts/step-component.wasm`
- `v26/z1a/probes/artifacts/extra-export-embedded.wasm`
- `v26/z1a/probes/artifacts/extra-export-component.wasm`
- `v26/z1a/probes/artifacts/extra-import-embedded.wasm`
- `v26/z1a/probes/artifacts/extra-import-component.wasm`
- `v26/z1a/probes/artifacts/component-print.txt`
- `v26/z1a/probes/artifacts/fiber-wit-json.json`
- `v26/z1a/probes/artifacts/component-wit-json.json`
- `v26/z1a/probes/artifacts/dummy-core.wat`
- `v26/z1a/probes/artifacts/host-probe.json`
- `v26/z1a/probes/artifacts/closed-schema-probes.json`
- `v26/z1a/probes/artifacts/build-log.json`
- `v26/toolchain-lock.toml`
<!-- z1a-digest-inputs:end -->

规范出处约定：「Canonical ABI 文档」指 WebAssembly Component Model `design/mvp/CanonicalABI.md` 中的 `flatten_functype`、`flatten_type`、alignment/elem-size、store/load 与 lift/lower 定义；standard32/cm32p2 命名依据 Component Model 标准命名方案（wasm-tools/wit-parser 实现称其为 32-bit linear memory 的 standard mangling）。实测工具版本只引用 `v26/toolchain-lock.toml`：`[wasm_tools]` = wasm-tools 1.263.0，`[wasmtime.c_api]` = 51.0.0，`[wasm_tools.wit_bindgen]` = CLI unavailable。

## ABI 逐项锁定表

| 事项 | 规范约束 | 锁定工具链实测观察 |
|---|---|---|
| canonical ABI profile 与工具版本 | 本合同钉住 synchronous Component Model canonical ABI、32-bit linear memory profile、standard32/`cm32p2` core naming、UTF-8 string encoding。WIT package version `0.1.0` 不是 canonical ABI 版本号；ABI profile、命名方案或编码任一变化都必须按新版本向量处理。 | wasm-tools 1.263.0（lockfile `[wasm_tools]`）`component embed --dummy` 生成的模板 core module 导出 `cm32p2\|\|step`、`cm32p2\|\|step_post`、`cm32p2_memory`、`cm32p2_realloc`、`cm32p2_initialize`；探针 component 的 `component-print.txt` 含 `(canon lift ... (memory ...) (realloc ...) string-encoding=utf8 (post-return ...))`。wit-bindgen CLI 按 lockfile unavailable，本探针未使用。 |
| `step` core export 形状 | `step` 只有一个 `list<u8>` 参数。动态长度 list 的 flat 表示是 memory pointer + length 两个 core 值；wasm32 上二者均为 i32。参数 flat 数 2 不超过 Canonical ABI `MAX_FLAT_PARAMS=16`，因此不经间接参数区。 | wasm-tools 1.263.0 dummy core 与手写探针均校验为 `cm32p2\|\|step: (param i32 i32) (result i32)`；wasmtime C API 51.0.0 传入 typed list `[41 42 43 00 ff]` 后，guest 观察到 `in_ptr=128, in_len=5` 并逐字节 echo 成功（`host-probe.json`）。 |
| host 侧 lowering：`list<u8>` 参数 | Canonical ABI 文档的 `lower_flat_list`：变长 list 先经 canonical `realloc` 分配元素区并写入元素，然后把 `(ptr,len)` 作为 flat values 传给 callee；`u8` 元素大小与对齐均为 1。 | host typed-list 调用导致 guest `cm32p2_realloc` 被调用总数为 1；首次参数中本探针记录到 `align=1, new_len=5`，返回 `ptr=128`；随后 `step` 看到同一 `(128,5)`，输入 echo 为 `41424300ff`（`host-probe.json`）。这确认当前方向是 host lowering 到 guest export。 |
| `list<u8>` ok payload 的内存布局 | 变长 list 在线性内存中的引用布局是两个 pointer-sized 值：元素起始地址与元素数；wasm32 下各 4 字节。`u8` 元素按 1 字节连续存放。 | guest 在 return record 的 `+4/+8` 写入输出 ptr/len；host 正确 lift 出 37 字节，其中 offset 32 起精确 echo 输入（`host-probe.json`）。 |
| `result<list<u8>, string>` 的 variant 内存布局 | `result` 是二分支 variant；两分支 discriminant 类型为 `u8`。本例两个 payload 都是 `(ptr,len)` 形，最大对齐为 wasm32 pointer alignment 4，因此内存记录为 12 字节：offset 0 为 discriminant 字节，offset 1–3 为对齐 padding，offset 4 为 payload ptr（little-endian u32），offset 8 为 payload len/code units（little-endian u32）。 | 探针在 return record 使用上述 12 字节布局；ok 分支 host 得到 bytes，err 分支 host 得到精确字符串 `empty input`（`host-probe.json`）。padding 清零只是本探针实现方式，不作为 ABI 额外承诺。 |
| 扁平化多值返回与返回区责任 | Canonical ABI `MAX_FLAT_RESULTS=1`。`result<list<u8>, string>` flatten 后为 3 个 i32（disc + ptr + len），超过 1；对 **guest export / lift 方向**，core function result 变为单个 memory pointer，callee 返回该 pointer；对 guest import/lower 方向才会由调用方追加 return pointer 参数。不得把任一方向误写为另一方向。 | 用 lockfile wasm-tools 1.263.0 复测**确认**设计稿记录：dummy 与探针 core export 均为 `(param i32 i32) (result i32)`，没有 caller-supplied ret_area 参数；callee 自分配 return record，`ret_ptr=136`、4 字节对齐、与 input allocation `128` 分离，host 成功 lift（`host-probe.json`）。该结论只锁定本 export 方向和本工具链，不泛化为所有 ABI 方向。未发现影响内存布局/调用约定/返回区责任归属的结构性偏差。 |
| `cabi` realloc 与 post-return | canonical `realloc` 签名是 `(old_ptr, old_len, align, new_len) -> ptr`；OOM/无效内存按 Canonical ABI trap。`post-return` 是 lift 后清理 canonical option；是否存在与其语义属于 guest binding/adapter，不改变 `step` 的 component-level 类型。 | 探针 `cm32p2_realloc` 签名经 wasm-tools 校验为 `(param i32 i32 i32 i32) (result i32)`；host lowering 实录见上行。`component-print.txt` 显示 canonical lift 使用 `(realloc $cm32p2_realloc)` 与 `(post-return $cm32p2\|\|step_post)`。探针 post-return 为 no-op，因为每次调用都 fresh instantiate；这只是 spike 证据策略，不是生产 allocator 合同。 |
| 对齐、endianness、string encoding | Canonical ABI 整数字节序为 little-endian。`u8` alignment/elem size 为 1；wasm32 下变长 list/string 引用的 alignment 为 pointer size 4；本 result variant alignment 为 4、elem size 为 12。WIT `string` 是 Unicode 字符串；本合同锁定 canonical option `string-encoding=utf8`，UTF-8 下 code-unit 数等于字节数。 | host probe 观察：input allocation `align=1`；return record `ret_ptr=136` 可被 4 整除；guest 按 little-endian 写 ptr/len 后 host 正确解释。`component-print.txt` 的 canonical lift 明确 `string-encoding=utf8`；空输入 err 分支精确 lift 为 `empty input`。 |
| world export/import 计数 | pgwasm §6.1 的 P0 world 只有一个 export、零个 import；本计数是 Z1a 的 WIT 合同机检义务。实际组件制品装载时的封闭 schema 拒绝是 C1 引擎义务，二者不得混为一谈。 | `fiber-wit-json.json` 机检 `world fiber`：`exports={"step"}`、`imports={}`；`component-wit-json.json` 机检探针 component 同样一个 export、零个 import。 |
| 未知 export/import 封闭 schema 语义 | pgwasm §6.2 的合同义务是：实际装载 artifact 时未知 export/import 一律拒绝。Canonical ABI/component conformance 本身回答「是否可满足 world」，不等价于「表面完全相等」；因此 C1 必须另行枚举 artifact component type 并精确比对。 | wasm-tools 1.263.0 `component targets` 对含额外 export 的 dummy component 返回 exit 0（兼容性通过），对含额外 import 的 dummy component 返回 exit 1；详见 `closed-schema-probes.json`。这证明 `targets` 不能单独承担封闭 export schema 检查。Z1a harness 用 extracted component JSON 对本探针做精确计数；C1 仍必须对生产 artifact 实施装载层拒绝。 |
| 探针产物构建方式与 digest | 探针 component 必须能从合同 WIT 与手写 core WAT 用锁定 wasm-tools 重建；不需要 wit-bindgen CLI。构建路径和 digest 是 ABI 观察证据的一部分，不是生产制品。 | 构建命令序列见下节；`step-component.wasm` SHA-256 锁定为 `551df15ccaf970ab7626419be8a644f3680f932e3afbdb04d29ab3a6d495a3cf`。机检每次重建并比对 `<!-- z1a-component-sha256:551df15ccaf970ab7626419be8a644f3680f932e3afbdb04d29ab3a6d495a3cf -->` 中记录的 digest。 |

## 探针构建命令（证据复现路径）

以下命令均从仓库根执行；除 host probe 的本地 C 编译外，component 构建只使用 lockfile `[wasm_tools]` 的 wasm-tools 1.263.0。host probe 使用 lockfile `[wasmtime.c_api]` 的 include/lib 路径调用 wasmtime component API；C 编译器只是 harness 构建工具，不改变被测 component bytes。

```bash
wasm-tools parse v26/z1a/probes/step_probe.wat \
  -o v26/z1a/probes/artifacts/step-core.wasm
wasm-tools validate v26/z1a/probes/artifacts/step-core.wasm
wasm-tools component embed v26/contracts/wit/fiber.wit \
  v26/z1a/probes/artifacts/step-core.wasm \
  -o v26/z1a/probes/artifacts/step-embedded.wasm
wasm-tools component new --reject-legacy-names \
  v26/z1a/probes/artifacts/step-embedded.wasm \
  -o v26/z1a/probes/artifacts/step-component.wasm
wasm-tools validate v26/z1a/probes/artifacts/step-component.wasm
wasm-tools component targets v26/contracts/wit/fiber.wit \
  v26/z1a/probes/artifacts/step-component.wasm
clang -std=c11 -Wall -Wextra \
  -I/opt/homebrew/Cellar/wasmtime/51.0.0/include \
  v26/z1a/probes/host_probe.c \
  -L/opt/homebrew/Cellar/wasmtime/51.0.0/lib \
  -Wl,-rpath,/opt/homebrew/Cellar/wasmtime/51.0.0/lib \
  -lwasmtime \
  -o v26/z1a/probes/artifacts/host_probe
v26/z1a/probes/artifacts/host_probe \
  v26/z1a/probes/artifacts/step-component.wasm \
  v26/z1a/probes/artifacts/host-probe.json
```

`v26/z1a/run_checks.py` 从 lockfile 读取 wasmtime prefix，不把上述 prefix 当作可漂移事实；若 lockfile 升版，命令随 lockfile 改写。

## 实测结论与偏差处置

1. 锁定工具链复测**确认** pgwasm §6.2 关于本 export 方向的结论：`result<list<u8>, string>` 的 core export 形态是 callee 自分配返回区并返回单 i32 pointer；未发现 Z1a §5 的结构性 ABI 偏差停止条件。
2. 历史 spike glue 使用 legacy core export 名；本合同探针使用 wasm-tools 1.263.0 `--dummy` 生成的 standard32/`cm32p2` 命名并以 `--reject-legacy-names` 构建。该差异属于 binding surface 的现代化选择，不改变内存布局、调用约定或返回区责任归属；是否要求生产 glue 同样拒绝 legacy names，留给 C1 实施裁决。
3. `component targets` 对额外 export 的通过是 conformance 观察，不是 pgwasm 封闭 schema 义务的满足。C1 不得复用该结果宣称未知 export 已被拒绝。
