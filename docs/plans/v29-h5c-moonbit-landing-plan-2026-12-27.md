# V29 H5c — MoonBit S1 落地计划（2026-12-27）

**状态：** 落地计划 / 待实施。不是 gate PASS，不授权 production activation。  
**基线：** `main` / `5c2542d3`。  
**前序：** H5 `NO-GO` → H5b 修复后**条件 GO**（`docs/reviews/v29-h5b-moonbit-report.md`）。  
**目标：** 把 MoonBit 正式加入项目，落实四个准入条件，使 S1 语言集为 **C17 + Rust + MoonBit**。

---

## 0. 四个条件（必须全部落地）

| # | 条件 | 落地方式 |
|---|---|---|
| C1 | allocator 补丁固化到语言目录模板 | `v29/wasm/languages/moonbit/` 保存已打补丁的 guest 模板 + `patches/` 记录；`build.sh` 校验补丁标记，缺标记即失败；禁止手工改 `gen/cabi/cabi.mbt` |
| C2 | `cabi_post_step` 为 S1 必需导出 | `build.sh` 在 core 与 component 两层检查；缺失即失败；README 写明 |
| C3 | 向 `mizchi/moon_component` 报告缺陷 | `docs/reviews/v29-moonbit-upstream-issue-2026-12-27.md`：最小复现、根因、补丁、影响；附可执行命令 |
| C4 | 升级后必须重跑 M4b/M5/M7 | `recheck.sh` 一键跑同实例 20×1 MiB、向量、真实 G5；失败即非零退出；`toolchain.lock` 记录版本 |

---

## 1. 目录结构

```text
v29/wasm/languages/moonbit/
  README.md                 # 语言准入、构建、复核、限制
  toolchain.lock            # moon/moonc/wasm-tools/wasmtime/moon_component 版本与哈希
  build.sh                  # 离线构建 + 补丁校验 + post-return 校验 + component 化
  recheck.sh                # M4b/M5/M7 复核，fail-closed
  patches/
    0001-cabi-allocator.patch
    0002-cabi-post-step.patch
  guest/
    moon.mod
    impl/{impl.mbt,bindings.mbt,moon.pkg}
    gen/cabi/{cabi.mbt,moon.pkg}   # 已打补丁的模板
  wit/expected.wit          # 指向 G5 期望 WIT 的副本（只读）
```

**模板原则：** `guest/` 是“已修复的起点”，不是每次从上游重新生成再手改。`build.sh` 必须验证两个补丁标记存在，否则拒绝构建：

- `i32.const 8 i32.add call $moonbit.gc.malloc`
- `local.get 0 call $moonbit.init_array8`
- `#export_name("cabi_post_step")`

---

## 2. 构建与校验

`build.sh` 步骤：

1. 校验 `toolchain.lock` 版本与二进制哈希；
2. 校验补丁标记（C1）；
3. `moon build --target wasm --release --strip`（lane-local `MOON_HOME`，离线）；
4. `wasm-tools validate` + `print`：零 import；导出含 `step`、`cabi_realloc`、`memory`、`cabi_post_step`（C2）；
5. `wasm-tools component embed/new` + `validate` + `component wit` + `component targets`；
6. 检查 component ≤ 65,536 B、外层只导出 `step`、零 import；
7. 输出 component 与 `artifact_digest = SHA-256(raw bytes)`；
8. 两轮 clean build 比较 digest；
9. 失败即非零退出，不产出“可用”标记。

`recheck.sh` 步骤（C4）：

1. 同实例 20×1 MiB（复用 H5b repeat host 或重建）：必须 20/20、内存不增长；
2. Wasmtime 44 向量：16/16 cases；
3. 真实 G5：admission → approval → build/attestation → CAS → `execute_step` → receipt（复用 H5b runner）；
4. 任一失败 → 非零退出，并打印“MoonBit 需再次移出 S1”。

---

## 3. 上游报告（C3）

内容：

- 版本：`mizchi/moon_component 0.5.7`；
- 现象：同实例第二次 1 MiB 调用 `MemoryOutOfBounds`，内存 9,961,472 B < 16 MiB；
- 根因：`wasm_alloc` 分配 `size+4`、按 `ptr-8` 释放；`init_array8(ptr,0)` 长度置 0；
- 复现：最小 MoonBit guest + repeat host，含命令；
- 补丁：两行 diff + `cabi_post_step`；
- 影响：所有使用 linear-memory canonical ABI 的调用方在重复调用下会堆损坏。

报告只准备文本与可执行复现；**公开发布需用户确认**（涉及账号与外部写操作）。

---

## 4. 验收

| 项 | 条件 |
|---|---|
| 目录落地 | `v29/wasm/languages/moonbit/**` 完整 |
| C1 | 删除补丁标记后 `build.sh` 必须失败 |
| C2 | 删除 `cabi_post_step` 后 `build.sh` 必须失败 |
| C3 | 报告含最小复现、根因、补丁、命令 |
| C4 | `recheck.sh` 在三项全绿时退出 0，任一失败退出非零 |
| 证据 | 两轮 digest、component 大小、G5 IDs、repeat 内存曲线 |
| 不回归 | 不改 G5/G6/G7 合同；不 commit；不建 signoff |

---

## 5. 风险

1. 模板与上游生成器漂移：升级时必须重新生成并重打补丁，`recheck.sh` 只验证行为，不验证生成器；
2. `cabi_post_step` 签名随 wasm-tools 版本变化；
3. repeat/G5 runner 依赖 H5b 的 lane 路径，正式化时需改为语言目录内脚本；
4. 上游若修复，补丁可能冲突，需要重新对齐并更新 `toolchain.lock`。

---

## 6. 引用

- H5b 报告：`docs/reviews/v29-h5b-moonbit-report.md`
- H5b 计划：`docs/plans/v29-h5b-moonbit-plan-2026-12-27.md`
- H5 证据：`v29/.scratch/h5-moonbit/**`
- H5b 证据：`v29/.scratch/h5b-moonbit/**`
