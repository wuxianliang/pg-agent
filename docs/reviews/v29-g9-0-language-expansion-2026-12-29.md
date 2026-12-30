# V29 G9-0 语言扩展可行性：Go / TypeScript / Python / Swift / Erlang / SBCL / ECL

**日期：** 2026-12-29
**状态：** 只读调查 + 一个 Go 真实构建；不是 Gate，不改变 G9 范围，不改生产代码。
**上游：** [G9-0 spike 报告](v29-g9-0-toolchain-spike-report-2026-12-29.md)、[G9 Gate 定义](../plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md)、[WASI 0.3 研究](../investigations/v29-wasi03-multilang-harness-research-2026-12-26.md)。

---

## 0. 结论矩阵

| 语言 | 本机工具链 | async component | async export | async import | 与 G9 的结论 |
|---|---|---|---|---|---|
| **Go** | Go 1.24.5 + componentize-go 0.5.4（自动装 patched Go 1.27.1） | **能，已构建 2.57 MB 并执行** | 能 | **能，`run(5)=11`** | **GO，但必须走 WASI profile**（18 个 WASI 0.2 imports + 2.57 MB） |
| **TypeScript** | Node 24；jco/ComponentizeJS 未装 | 能，但仅 async export | 能 | **不能**（imports 必须 sync） | **只能做半套**，不能做插件间 async 调用 |
| **Python** | 3.14.6；componentize-py 未装 | 能产 WASI 0.2 component | 无 async 证据 | 无 | **不能做 G9 异步**；同步 component 可以 |
| **Swift** | Swift 6.3.2 + wasm SDK | 无 component-model async 绑定 | 无 | 无 | **不能**（至少当前工具链） |
| **Erlang** | 未装；OTP 无 wasm target | 不能 | — | — | **不能**；Kettlecorn 是 BEAM 沙箱，不是插件编译器 |
| **SBCL** | 2.6.9 / ARM64 | 无 wasm 后端 | — | — | **不能** |
| **ECL** | 未装；无 component-model 工具链 | 不能（无证据） | — | — | **不能** |

> “Evergreen Common Lisp” 若指 ECL/SBCL 之外的实现：同样没有可用的 WASI 0.3 component-model async 工具链，结论一致。

---

## 1. Go（唯一接近“同一实验”的语言）

**实测：**

- 用 `componentize-go v0.5.4` 对 `g9:async-call`（`import host.ping: async func`，`export guest.run: async func`）生成 Go bindings；
- 生成的 import 绑定是 `witAsync.SubtaskWait(...)`，export 是 `[async-lift]` + `[callback]` + `[task-return]`；
- `go mod tidy` 要求 Go ≥ 1.27.1，componentize-go 自动下载 patched Go `go1.27.1-wasi-on-idle` 到 `~/Library/Caches/componentize-go/v2`；
- `componentize-go build` 成功：`main.wasm` **2,570,302 B**，SHA-256 `481d67be405a9ff5f2aaf73b4c65e9e87023f5512d8a116ca9356345976050af`；
- `wasm-tools component wit` 显示 **18 个 WASI 0.2 imports**（environment/exit/io/streams/clocks/filesystem/random/terminal 等）。

**执行：** 用纯 host 会失败（缺 WASI）：

```text
component imports instance `wasi:cli/environment@0.2.12`, but a matching implementation was not found
```

这不是 Go 的 async 问题，而是 **Go runtime 自带 WASI 依赖**。补一个 wasmtime 51 + `wasmtime-wasi` p2 的 scratch host 后执行成功：

```text
run(5) = 11
```

即 Go 的 async import（`ping(5)=10`）与 async export（`run` 返回 11）都真实跑通。

**结论：**

- Go 的 **async 工具链成立**（生成器 + patched Go + 真实 component + 真实执行 `run(5)=11`）；
- 但它把 G9 的“无 WASI imports、纯 wasm-body”前提打破了：18 个 WASI imports、2.57 MB 组件、需要 WASI host；
- 若 G9 要 Go，必须单开一个 **WASI-capable profile**（或 V25 process body 路线），不能和 C17/Rust/MoonBit 的纯 profile 混在一起；本次执行的 host 是 wasmtime 51 + wasmtime-wasi p2，G9 的 52 引擎需要对应的 wasmtime-wasi 52（未测）；
- 目前用的是 **非上游 patched Go**，可复现性是额外风险。

---

## 2. TypeScript

ComponentizeJS README 明确写：

> “This asynchrony is only supported for exported functions - imported functions can only be synchronous pending component-model-level async support.”

即：

- async **export** 可以（host 调插件）；
- async **import** 不行（插件调 host/调别的插件）——这正是 Cordis 插件间协作需要的方向；
- SpiderMonkey embedding 约 **8 MB**，远超 G5 的 64 KiB；可以 `disableFeatures` 做“纯 component”，但引擎体积不变。

**结论：** 只能做“host 调 TS 插件”的半套；不能做 G9 要求的插件间 async 调用。若 G9 只需要 async export，可作为后续 profile。

---

## 3. Python

- `componentize-py` 的 README 没有 async/WASI 0.3 支持；示例仍是 `wasi:cli/command@0.2.0` 风格；
- 本机 Python 3.14.6，未安装 `componentize-py`；
- 既有研究结论：Python 的 WASI 0.3/async 可行性未证明，runtime 体积远大于 64 KiB。

**结论：** 同步 Python component 可以做；**G9 的 async 插件不能做**。

---

## 4. Swift

- 本机 `swift sdk list` 有 `swift-6.3.2-RELEASE_wasm` / `wasm-embedded`；
- `swiftc -print-target-info -target wasm32-unknown-wasip1` 可用；
- 但 `wit-bindgen 0.64.1` 没有 Swift generator；也没有证据表明 Swift 的 `async/await` 会 lower 到 Component Model 的 `task`/`waitable` canonical async ABI；
- Swift 的 concurrency runtime 是自己的 cooperative executor，不是 component-model async。

**结论：** 有 wasm 目标，但没有 component-model async 绑定/ABI 路径；**不能按 G9 方式做**。

---

## 5. Erlang

- OTP 没有官方 `wasm32-wasi` / component 目标；
- Kettlecorn 是“把 BEAM 跑在 WASI 沙箱里”的实验，不是“把 Erlang 编译成 WASI 0.3 async component”的工具链；
- 本机未安装 Erlang。

**结论：** **不能**作为 G9 插件语言；只能是 host-side 语言。

---

## 6. SBCL / ECL / Evergreen Common Lisp

- SBCL 2.6.9（ARM64）：没有 WebAssembly 后端/目标；
- ECL：本机未安装；ECL 的常规路线是编译到 C，没有 component-model/async 工具链；
- “Evergreen Common Lisp”若指其他实现，同样没有 WASI 0.3 component async 证据。

**结论：** **不能**。

---

## 7. 对 G9 的设计含义

1. **G9 v1 应保持 C17 + Rust + MoonBit**：三者都能产出纯 wasm async component（无 WASI imports），组件 4 KB / 51 KB / 32 KB，符合“库内、无 I/O、L3 才出网”的边界。
2. **Go/TS/Python 不是“加一门语言”，而是“加一个 profile”**：它们带 WASI runtime、MB 级组件、不同的安全边界。若要做，应单开 `G9-WASI`（或走 V25 process body），不要污染纯 profile 的 admission/预算/防火墙。
3. **TypeScript 的 async import 缺口**意味着它即使进了 G9，也只能做“被调用方”，不能做“调用方”；这不能算完整的 Cordis 插件协作。
4. **Go 是这六个里唯一值得做 spike 的**：async 工具链已成立，但需要 WASI host 和非上游 patched Go；建议等上游 Go/componentize-go 稳定后再评估。

**一句话：** 这六个里，**Go 能做，但会把 G9 变成 WASI profile**；**TypeScript 只能做半套**；**Python 只能同步**；**Swift/Erlang/SBCL/ECL 目前不能做**。

---

## 8. 补充：Swift 作为 V25 进程工具（不是插件）

**问题：** Swift 不能做 G9 async 插件，那能不能做 V29 的工具？

**结论：能，走 V25 process 的 script mode；不能走 wasm/G9。**

V25 的 process profile 当前是 `artifact_mode="script"`：`argv0` 是绝对路径的解释器，artifact 是脚本字节，解释器通过 `/dev/fd/N` 执行。Swift 有 `/usr/bin/swift` 解释器，且能读 `/dev/fd/N`：

```sh
exec 3</tmp/v25.swift
env -i LANG=C PATH=/usr/bin:/bin TMPDIR=/tmp swift /dev/fd/3 < /tmp/req.json
# {"exit_code":0,"output_b64":"aGVsbG8tc3dpZnQtdjI1","status":"ok","stderr_b64":"","v":1}
```

该测试实现了完整的 `v25-process-invoke-v1` 帧（读 stdin request、解 `frame_b64`、回 stdout 一行 response），并验证：

- `env -i` + 固定 PATH 可运行；
- `/dev/fd/N` 脚本路径可运行；
- 单行 JSON 响应，stdout 无编译噪声；
- 小脚本启动约 **0.22s**（`/usr/bin/time`）。

**限制：**

1. 这是 **script mode**，每次调用都会编译/解释 Swift 源码；0.22s 对默认 350ms timeout 很紧，真实工具要调大 `timeout_ms`，不适合 hot path。
2. V25 runtime identity 只哈希 `/usr/bin/swift` 的字节；真正的编译器在 Xcode toolchain 里，必须固定 `DEVELOPER_DIR`/toolchain，否则 runtime drift。
3. Swift 编译器会起子进程、写临时文件；V25 的 process group/cleanup 与 fd 纪律必须验证；需要给 `TMPDIR`。
4. **executable mode 仍不支持**：编译后的 Swift Mach-O 不能作为 V25 artifact；要做原生二进制工具，必须先给 V25 增加 executable-mode profile（私有 0700 拷贝 + digest + spawn；macOS 无 fexecve，需处理 TOCTOU）。
5. 这仍然不是 G9 的 wasm/async 插件；它只是“进程工具”。

**建议：** 低频、工具型、可接受 0.2s+ 启动的 Swift 工具可以用 V25 script mode；高频/生产工具不适合。原生 Swift 二进制工具需要单独的 V25 executable-mode 设计，不是 Swift 本身的问题。
