# V29 H5b — MoonBit 重新准入：canonical ABI 内存回收修复（2026-12-27）

**状态：** 实验计划 / 待实施。不是 gate PASS，不授权 production activation。  
**基线：** `main` / `da64d629`。  
**前序：** H5 `NO-GO`（`docs/reviews/v29-h5-moonbit-report.md`），偏差 `D-G5H-01`。  
**目标：** 修复 MoonBit guest 的 canonical ABI 内存回收/复用，使同实例重复调用不再 OOB；通过则重新准入 S1，失败则维持移出。

---

## 0. 根因假设（先验证，不先修）

H5 的决定性失败：

- 同实例重复调用 20 次，仅 8 次完成；
- 大输入第二次调用 `MemoryOutOfBounds`；
- 触发时内存 9,961,472 B（< 16 MiB）；
- `limiter_denied_seen=false`、`resource_ceiling_stop=false`；
- 报告记录 `cabi_post_step_present=false`。

**假设：**

1. guest 没有导出 `cabi_post_step`，host 无法在调用后释放返回区；
2. `cabi_realloc(ptr, old, align, 0)` 没有实现 free，只是返回旧指针；
3. 每次调用分配的新 buffer 只增不减，2×~5 MB 输入后越过 16 MiB。

**验证顺序：** 先证明是 1/2/3 中的哪一个（或组合），再决定修法。不得先改代码再看结果。

---

## 1. 边界与非目标

- 只修 guest 侧 canonical ABI shim 与导出，不改 G5、不改 Wasmtime、不放宽限额。
- 不改变 `preflight-step-v1` 语义（`input || b":g6"`）。
- 不使用 Wasm GC / JS / C 后端。
- 不以“fresh instance 通过”替代同实例证明。
- 不修改 H5 已提交的证据；H5b 使用新 lane。

---

## 2. 工作区

| 用途 | 路径 |
|---|---|
| 新 lane | `v29/.scratch/h5b-moonbit/**` |
| 复制 guest 源 | `v29/.scratch/h5b-moonbit/guest/**`（从 H5 `route-a/generated` 复制，保留原目录不动） |
| 工具链 | 复用 `v29/.scratch/h5-moonbit/toolchain/moon-home`（只读） |
| Wasmtime 44 host | 复制 `v29/.scratch/h5-moonbit/runs/t3/host`，扩展 repeat 模式 |
| G5 runner | 复制 `v29/.scratch/h5-moonbit/runner/run.py`，指向 H5b guest |
| 报告 | `docs/reviews/v29-h5b-moonbit-report.md` |

---

## 3. 步骤

### H5b.1 最小复现

1. 用现有 component，在同一 Store/Instance 内连续调用 `step` 20 次，输入 1 MiB；
2. 记录每次调用后的内存大小、是否 trap、第几次失败；
3. 保存 `runs/repro/repeat.json`。

**退出：** 能稳定复现 OOB 或内存单调增长。

### H5b.2 根因定位

检查：

- `wasm-tools print` 是否有 `cabi_post_step` 导出；
- `cabi_realloc` 在 `new_size=0` 时的行为（返回旧指针 / 真 free）；
- MoonBit 侧 `cabi_buffers` 是否只 add 不 remove；
- `component new` 是否把 post-return 接上（component 层 `canon lift ... post-return`）。

**退出：** 明确是「缺 post-return」「realloc 不 free」「buffer 只增不减」中的哪一项，附证据。

### H5b.3 修复（按根因选择，优先级从低风险到高风险）

| 方案 | 内容 | 风险 |
|---|---|---|
| A | 导出 `cabi_post_step`，释放返回区；必要时在 `component new` 后确认 post-return 已接线 | 低 |
| B | `cabi_realloc` 实现真正 free（`new_size=0`），并在每次调用后释放输入副本 | 中 |
| C | 单缓冲复用：固定一块输出缓冲，按调用重置；避免每次分配 | 中 |
| D | 组合 A+B | 中 |

**约束：** 不得改变返回字节；不得改变 zero-import；不得引入 host import。

### H5b.4 验证矩阵

| 编号 | 检查 |
|---|---|
| **M4b-1** | 同实例 20 次 1 MiB 调用全部成功，无 OOB |
| **M4b-2** | 峰值内存 ≤ 16 MiB，且不随调用次数单调增长 |
| **M4b-3** | `preflight-step-v1` 输出与 H5 基线一致（digest 相同） |
| M5 | Wasmtime 44 向量仍通过 |
| M6 | 两轮 clean build digest 一致 |
| M7 | 真实 G5 admission/execute_step/receipt 仍通过 |
| M8 | 与 C17/Rust 向量仍一致 |

### H5b.5 判定

- 全部通过 → `GO`，提交重新准入建议，`D-G5H-01` 标记 resolved；
- 任一失败 → `NO-GO`，维持移出；记录根因与不可维护点。

---

## 4. 时间盒与并行

- **1–2 天**；与 H0/H1 并行，不阻塞主线。
- 若 H5b.2 发现需要改 MoonBit 编译器或长期 fork 社区包，**立即停止**并判 `NO-GO`（不可维护）。

---

## 5. 风险

1. `cabi_post_step` 需要 `component new` 的 post-return 支持，可能不被当前 wasm-tools 接线；
2. MoonBit 的 `Array`/`Bytes` 没有显式 free，fix 可能只是“少漏一点”；
3. 修好后仍可能有其他同实例状态问题（全局变量、引用计数）；
4. 社区包 `mizchi/moon_component 0.5.7` 的生成代码与 MoonBit 版本耦合。

---

## 6. 引用

- H5 报告：`docs/reviews/v29-h5-moonbit-report.md`
- H5 计划：`docs/plans/v29-h5-moonbit-plan-2026-12-26.md`
- 偏差台账：`docs/reviews/v29-g5h-deviation-ledger.md`
- guest 源：`v29/.scratch/h5-moonbit/route-a/generated/**`
- Wasmtime 44 host：`v29/.scratch/h5-moonbit/runs/t3/host/**`
- G5 runner：`v29/.scratch/h5-moonbit/runner/run.py`
