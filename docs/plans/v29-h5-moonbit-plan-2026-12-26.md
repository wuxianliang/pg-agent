# V29 H5 — MoonBit S1 准入计划（2026-12-26）

**状态：** 实验计划 / 待实施。不是 gate PASS，不是 G6 开启，不授权 production activation。  
**基线：** `main` / `5388d70a`。  
**目标：** 证明 MoonBit 能否作为 **S1（小 wasm in-backend）一等语言**接入 G5H；不达标则**立即从计划中移出**，C17/Rust 继续。

---

## 0. 判定规则（先写死）

**只有以下全部满足才是 `GO`；任何一项失败即 `NO-GO`，并把 MoonBit 移出 G5H 语言集。**

| 编号 | 必须满足 |
|---|---|
| M1 | MoonBit 工具链锁定版本、lane-local 安装、可离线重建 |
| M2 | core wasm 零 import；导出 `step`、`cabi_realloc`、`memory` |
| M3 | `wasm-tools component embed/new` 成功；component 外层只导出 `step`，零 import |
| M4 | component ≤ 65,536 B；memory ≤ 16 MiB；table ≤ 1,024；input/output ≤ 1 MiB；depth = 1 |
| M5 | Wasmtime **44.0.0** 可实例化并正确执行全部向量 |
| M6 | 两轮 clean build：core、component、`artifact_digest` 完全一致 |
| M7 | 真实 G5 路径：admission → approval → build/attestation → CAS → `execute_step` → receipt 全通过 |
| M8 | 与 C17/Rust 共用同一 conformance 向量与限额负例，结果一致 |

`INCONCLUSIVE` 只允许用于「工具链缺失且无法在 lane 内补齐」；不得用 `INCONCLUSIVE` 掩盖 M2–M7 的失败。

---

## 1. 背景与约束

### 1.1 为什么是 MoonBit

- MoonBit 有 **Wasm（线性内存）** 与 **Wasm GC** 两个后端；S1 只允许 **Wasm（线性内存）**，因为 G5 的 canonical ABI 基于线性内存。
- `pkgtype(kind: "foreign_library")` + `#export_name` 可导出 core 函数；Wasm 后端使用 post-MVP bulk-memory/multi-value/reference-types，引用计数。
- **未验证**：现行工具链是否提供 Component Model / canonical ABI / WIT 绑定。legacy `wasi-http` 示例有 WIT 生成绑定，但不是现行文档。

### 1.2 不可放宽

- 不放宽 G5 限额；不升级 Wasmtime；不改 core expected WIT；不改 G5 SQL/receipt/trust chain。
- 不使用 MoonBit GC 后端冒充 Wasm 后端；不使用 JS/C 后端冒充。
- 不用预构建 wasm 冒充 MoonBit 构建。

### 1.3 工具链策略

- **lane-local 安装**：`MOON_HOME=v29/.scratch/h5-moonbit/toolchain/moon-home`，不修改 shell profile、不写 `~/.moon`。
- 安装来源：官方 unix installer（`https://cli.moonbitlang.com/install/unix.sh`）；记录 URL、下载时间、安装版本、二进制 SHA-256。
- 安装后立即记录 `moon version`、`moonc`/`moonrun` 版本；之后构建使用绝对路径，不依赖 PATH 顺序。
- 依赖：`moon add`/`moon fetch` 只允许 lane-local 缓存；记录 lock 文件与 registry。
- 离线复验：第二次构建使用 `MOON_HOME` 缓存、断网或 `--offline`（若 MoonBit 支持）；不支持则记录为限制。

---

## 2. 目标语义

与 G6 preflight 共用 test-only 语义（不是 G6 正式合同）：

```wit
package pgagent:fiber-core@1.0.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

`preflight-step-v1`：

```text
step(input) = Ok(input || b":g6")
```

- 空输入 → `b":g6"`；
- 输入/输出为确定性原始字节；
- zero-import、WASI off；
- 不得引入 `invoke`/`query`/capability。

---

## 3. 实施步骤

### H5.1 工具链与最小导出

1. lane-local 安装 MoonBit；
2. 建 `moon.mod.json` / `moon.pkg.json`，`pkgtype` 为 `foreign_library`，目标 Wasm（非 Wasm GC）；
3. 导出：

```text
step(ptr: Int32, len: Int32) -> Int32
cabi_realloc(old: Int32, old_size: Int32, align: Int32, new_size: Int32) -> Int32
memory
```

4. `moon build --target wasm`（以实际 CLI 为准），产出 core `.wasm`；
5. `wasm-tools validate`、`wasm-tools print` 检查 imports/exports 与签名。

### H5.2 Canonical ABI shim

G5 只接受 canonical ABI 的 `step(list<u8>) -> result<list<u8>, string>`。两条路线，按可行性选择并记录：

- **路线 A（优先）：** 若 MoonBit/WIT 工具能生成 canonical ABI 绑定，直接用；
- **路线 B：** 手写 canonical ABI shim：`step` 接收 `(ptr,len)`，复制/借用输入，输出 result area（tag + ptr/len 或 string ptr/len），由 `cabi_realloc` 管理内存；必须写清所有权与释放规则。

无论哪条，最终 component 的外层签名必须是：

```text
step: func(input: list<u8>) -> result<list<u8>, string>
```

### H5.3 Component 化

1. `wasm-tools component embed <wit-dir> --world fiber <core.wasm> -o embedded.wasm`
2. `wasm-tools component new embedded.wasm -o component.wasm`
3. `wasm-tools validate`、`wasm-tools component wit`、`wasm-tools component targets expected.wit --world fiber`

### H5.4 Wasmtime 44 执行

- 用 lane-local Rust host（`wasmtime = "=44.0.0"`，features `runtime, cranelift, component-model`，无 async）加载 component，调用 `step`；
- 覆盖向量：empty、单字节 NUL、单字节 0xFF、ASCII、控制字符、二进制非 UTF-8、255/256 边界、1 MiB 边界；
- 记录 fuel/内存/实例化时间；trap 与错误分类。

### H5.5 真实 G5 路径

复用 G6 preflight 的 C17/Rust harness 模式：

1. `artifact_digest = SHA-256(raw component bytes)`；
2. 生成 `pgagent:component` declaration（与 C17/Rust 相同 schema）；
3. admission → approval → build/attestation → CAS；
4. 公共 `pgagent_wasm.execute_step(bytea)`；
5. 校验 receipt 与输出；
6. 负例：超尺寸、错误 declaration、错误 world、非零 import。

### H5.6 确定性与两轮构建

- 两轮独立 `MOON_HOME`/缓存或 clean build；
- 比较 core、embedded、component、`artifact_digest`；
- 若字节不同但语义相同，记录差异来源（时间戳、路径、编译器随机化），不得直接判 GO。

---

## 4. 验收矩阵

| 编号 | 检查 | 证据 |
|---|---|---|
| M1 | 工具链版本、安装路径、SHA-256、离线复验 | `runs/<id>/toolchain.json` |
| M2 | core wasm 零 import、导出签名 | `wasm-tools print` + `validate` 输出 |
| M3 | component 外层只导出 `step`、零 import、world 匹配 | `component wit` / `component targets` |
| M4 | 尺寸/内存/table/I/O | `runs/<id>/limits.json` |
| M5 | Wasmtime 44 向量 | `runs/<id>/vectors.json` |
| M6 | 两轮 digest 一致 | `runs/<id>/repro.json` |
| M7 | G5 admission/execute_step/receipt | `runs/<id>/g5.json` |
| M8 | 与 C17/Rust 共用向量一致 | `runs/<id>/cross.json` |

---

## 5. 交付物

| 路径 | 内容 |
|---|---|
| `v29/.scratch/h5-moonbit/**` | 工具链、源码、构建、runs、原始证据（ignored） |
| `v29/wasm/languages/moonbit/build.sh`（仅在 GO 后） | 构建脚本 |
| `v29/wasm/languages/moonbit/toolchain.lock`（仅在 GO 后） | 版本与哈希 |
| `v29/wasm/languages/moonbit/src/**`（仅在 GO 后） | 源码 |
| `docs/reviews/v29-h5-moonbit-report.md` | 公开报告 |

**NO-GO 时不落地 `v29/wasm/languages/moonbit/**`**，只保留报告与 scratch 证据。

---

## 6. 失败处理

| 失败点 | 处置 |
|---|---|
| 工具链装不上 / 无法离线 | `INCONCLUSIVE`，MoonBit 不进入 G5H；计划移除 |
| 无 WIT/canonical ABI 路径且手写 shim 不可维护 | `NO-GO`，移除 |
| component 超 64 KiB | `NO-GO`，移除；不放宽限额 |
| Wasmtime 44 不兼容 | `NO-GO`，移除；不升级 G5 |
| 两轮构建不一致 | `NO-GO`，移除；不以“语义一致”代替 |
| G5 路径失败 | `NO-GO`，移除 |

移除后计划文档同步更新：S1 首批回到 **C17 + Rust**，MoonBit 记入 deviation ledger（`D-G5H-01`）。

---

## 7. 风险

1. MoonBit 无现行 Component Model/canonical ABI 支持（最高概率）；
2. Wasm 后端 ABI 与 canonical ABI 不匹配，shim 复杂度超预期；
3. 组件尺寸或初始化超限；
4. 两轮构建不确定（编译器嵌入路径/时间戳）；
5. 工具链安装污染全局环境（已用 lane-local `MOON_HOME` 规避）。

---

## 8. 引用

- G6 preflight：`docs/reviews/v29-g6-preflight-summary.md`
- G5：`docs/reviews/v29-g5-conformance-matrix.md`
- C17/Rust preflight 报告（构建与 G5 路径范本）
- MoonBit FFI 文档：`moonbit-docs/next/language/ffi.md`（external）
- `wasm-tools 1.263.0`、Wasmtime `44.0.0`
