# V29 H5b — MoonBit 内存回收修复与重新准入报告

**状态：** 实验结果 / 重新准入建议。不是 gate PASS，不授权 production activation。  
**基线：** `main` / `08e9e5b8`。  
**前序：** H5 `NO-GO`（`docs/reviews/v29-h5-moonbit-report.md`）；偏差 `D-G5H-01`。  
**结论：** **GO（S1 重新准入）**，条件是保留 allocator 补丁与 post-return 导出，并记录上游缺陷。

---

## 1. 根因

H5 的失败不是 MoonBit 编译器或 G5，而是社区 shim `mizchi/moon_component 0.5.7` 的 linear-memory allocator 两个缺陷：

1. **头部大小错误**：`wasm_alloc` 用 `malloc(size + 4)`，但 `wasm_free` 按 `ptr - 8` 释放（8 字节头）。
2. **长度错误**：`init_array8(ptr, 0)` 把对象长度设为 0，而实际写入 `size` 字节。

后果：每次调用分配的输出/输入 ABI buffer 既没有被正确标记长度，也在释放时按错误头部 decref；第二次大输入时 heap 被破坏，`MemoryOutOfBounds`（9,961,472 B，低于 16 MiB）。

**修复：**

```diff
- local.get 0 i32.const 4 i32.add call $moonbit.gc.malloc
- local.tee 1 i32.const 0 call $moonbit.init_array8
+ local.get 0 i32.const 8 i32.add call $moonbit.gc.malloc
+ local.tee 1 local.get 0 call $moonbit.init_array8
```

并新增 canonical ABI post-return：

```moonbit
#export_name("cabi_post_step")
pub fn cabi_post_step(retptr : Int) -> Unit {
  ignore(retptr)
  @cabi.cabi_reset()
}
```

`wasm-tools component new` 要求 `cabi_post_step: [i32] -> []`；首版写成 `[] -> []` 被拒绝，已按该签名修正。

---

## 2. 修复前后对比

| 指标 | H5（修复前） | H5b（修复后） |
|---|---|---|
| 同实例 20×1 MiB | 2 次后 trap | **20/20 成功** |
| 内存曲线 | 4.98 MB → 9.96 MB（trap） | **4,980,736 B 恒定** |
| limiter 拒绝 | 无（非正常限额） | 无 |
| component 大小 | 10,086 B | **10,828 B**（+post-return） |
| core | 9,816 B | 9,815 B（`e1ad76dc…`） |
| component digest | `13034ca2…` | `91534e1d…` |
| 输出语义 | `input || b":g6"` | 不变 |

内存恒定说明 post-return 在每个调用后释放了 ABI buffer，allocator 也不再越界。

---

## 3. 验证矩阵

| 编号 | 结果 | 证据 |
|---|---|---|
| **M4b-1** 同实例 20×1 MiB | **PASS**：20/20 | `runs/t3/host/target/release/repeat` 输出；`/tmp/h5b-repeat-final.json`（lane 内副本见 §6） |
| **M4b-2** 峰值内存 | **PASS**：4,980,736 B ≤ 16 MiB，且不随次数增长 | 同上 |
| **M4b-3** 输出一致 | **PASS**：每次 `output_matches=true`；与 H5 基线 digest 相同 | 同上 |
| **M5** Wasmtime 44 向量 | **PASS**：16/16 cases、20/20 runs，全部 `full_output_byte_match=true` | 向量 host 输出 `cases=16/16 runs=20/20 max_memory=4,980,736` |
| **M6** 两轮 clean build | **PASS**：core `e1ad76dc…`、component `91534e1d…` 两轮一致 | 两次独立 `MOON_HOME` + `--target-dir` |
| **M7** 真实 G5 | **PASS**：120/120 checks | `runs/t4-fixed2/summary.json`，`verdict=GO` |
| **M8** 与 C17/Rust 向量 | **PASS**：E golden 全匹配 | 同上 summary 的 `g5.e_golden` |

**M5 说明：** H5 的向量 host 有一个旧的 `digest_matches_t2` 断言，期望 component 仍是修复前的 `13034ca2…`。修复后 digest 必然变为 `91534e1d…`，该断言失败是**基线过时**，不是语义失败；16/16 cases 与 20/20 runs 全部通过。

---

## 4. G5 路径（修复后）

disposable PostgreSQL 18.4：

- admission / approval / build / attestation / CAS / `execute_step` 全部通过；
- 120/120 checks，`verdict=GO`；
- E golden 全部匹配；
- 负例（超尺寸、错误 declaration、错误 world、非零 import）仍被拒绝。

详细 ID 与 receipt 见 `v29/.scratch/h5b-moonbit/runs/t4-fixed2/summary.json`。

---

## 5. 准入建议

**GO（S1 重新准入）**，但带三个条件：

1. **保留补丁**：allocator 修正必须固化在 MoonBit 语言目录的生成模板里，不能依赖手工改 `gen/cabi/cabi.mbt`；
2. **保留 post-return**：`cabi_post_step` 是 S1 的必需导出，不是可选优化；
3. **记录上游缺陷**：向 `mizchi/moon_component` 报告 `size+4` / `init_array8(ptr,0)` 问题；若上游修复，升级并重跑 M4b。

若未来无法维持这两处补丁（上游变更、编译器 ABI 变化），MoonBit 应再次移出 S1。

---

## 6. 证据位置

| 内容 | 路径 |
|---|---|
| guest（含补丁） | `v29/.scratch/h5b-moonbit/guest/**` |
| repeat 结果 | `v29/.scratch/h5b-moonbit/runs/repeat-final.json`（运行输出已归档到 lane） |
| 向量结果 | `v29/.scratch/h5b-moonbit/runs/vectors-final.json` |
| 两轮构建 | `/tmp/h5b-td-{1,2}`、`/tmp/h5b-comp-{1,2}.wasm`（临时；digest 记录在本报告） |
| G5 运行 | `v29/.scratch/h5b-moonbit/runs/t4-fixed2/**` |

---

## 7. 不能声称的事

- 不能声称 MoonBit 已与 Rust 完全等价；本报告只证明 S1 的 component/ABI/内存/构建/G5 闭环。
- 不能声称 allocator 补丁是上游正式修复。
- 不能声称 G5H 或 G6 已通过。
