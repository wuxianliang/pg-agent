# V29 MoonBit S1 语言目录

本目录把 MoonBit 正式落地为 S1 语言集的第三门语言（**C17 + Rust + MoonBit**）。
`guest/` 是已应用 H5b 修复的 canonical ABI guest 模板，`build.sh` 以 fail-closed 方式离线构建 core wasm 与 component，并检查 ABI/导出/补丁标记/两轮可复现性。

- 状态：H5b 条件 GO 后的落地目录；不是 gate PASS，不授权 production activation。
- 基线：`main` / `5c2542d3`（H5c 计划基线）。
- 前序：`docs/plans/v29-h5c-moonbit-landing-plan-2026-12-27.md`、`docs/reviews/v29-h5b-moonbit-report.md`。

---

## 1. 语言定位

MoonBit guest 实现 S1 的 `pgagent:fiber-core@1.0.0#fiber` 世界：

- 单一导出 `step: func(input: list<u8>) -> result<list<u8>, string>`；
- `preflight-step-v1` 语义：返回 `input || b":g6"`；
- zero-import component，不依赖 WASI、JS、C 后端或 Wasm GC；
- 以 canonical ABI 的 `cabi_realloc` + `cabi_post_step` 与 Wasmtime 44 host 对接。

`guest/` 的来源是 H5b 已修复的 `v29/.scratch/h5b-moonbit/guest/`（上游生成器为 `mizchi/moon_component 0.5.7`）。

## 2. 目录结构

```text
v29/wasm/languages/moonbit/
  README.md
  toolchain.lock              # moon/moonc/wasm-tools/wasmtime/moon_component 版本与本机哈希
  build.sh                    # 离线构建 + 补丁标记 + core/component 校验 + 两轮 digest
  patches/
    0001-cabi-allocator.patch # wasm_alloc size+8；init_array8 长度用 local.get 0
    0002-cabi-post-step.patch # 导出 cabi_post_step(retptr: Int) 并调用 @cabi.cabi_reset()
  guest/
    moon.mod
    impl/{impl.mbt,bindings.mbt,moon.pkg}
    gen/cabi/{cabi.mbt,moon.pkg}   # 已打补丁的模板
  wit/expected.wit            # 复制自 G5 contract expected.wit（只读）
```

## 3. 构建

```bash
bash v29/wasm/languages/moonbit/build.sh
```

可选环境变量：

- `MOON_HOME`：默认 `v29/.scratch/h5-moonbit/toolchain/moon-home`；必须与 `toolchain.lock` 的 moon/moonc 版本及 SHA-256 一致。
- `OUT_DIR`：默认 `v29/.scratch/h5c-moonbit/build`；相对路径按仓库根解析。
- `KEEP_WORK=1`：失败/成功时保留临时工作目录，便于排查。

构建步骤（任何一步失败即非零退出）：

1. 校验 `toolchain.lock` 中的 moon/moonc/wasm-tools 版本与二进制 SHA-256；
2. 校验补丁标记：
   - `guest/gen/cabi/cabi.mbt` 含 `i32.const 8 i32.add call $moonbit.gc.malloc`；
   - `guest/gen/cabi/cabi.mbt` 含 `local.get 0 call $moonbit.init_array8`；
   - `guest/impl/impl.mbt` 含 `cabi_post_step`、`#export_name("cabi_post_step")`、`@cabi.cabi_reset()`；
3. 在独立 `MOON_HOME`/`HOME`/`target-dir` 下执行 `moon build --target wasm --release --strip --frozen --target-dir <tmp>`（macOS 可用时叠加 `sandbox-exec` 禁止网络）；
4. `wasm-tools validate` + `print` core：零 import；导出恰为 `memory`、`step`、`cabi_realloc`、`cabi_post_step`；
5. `wasm-tools component embed <wit> --world fiber` → `component new` → `validate` → `component wit` → `component targets`；
6. component ≤ 65,536 B；外层只导出 `step`；零 import；`component wit` 仅含 `export step`；component 内 `(post-return $cabi_post_step)` 已接线；
7. 两轮独立 target-dir 构建，core 与 component 的 SHA-256 必须一致；
8. 全部通过后才写出 `core.wasm`、`component.wasm`、`manifest.txt`，并打印 SHA-256 与大小。

当前锁定工具链下的基线产物（2026-12-27）：

| 产物 | 大小 | SHA-256 |
|---|---:|---|
| core | 10,521 B | `e1ad76dc2450e04a0de11aae798c532492c332fc25d7728f7cde117783152ac2` |
| component | 10,828 B | `91534e1da5f5fcefe25be06aa7ff9666e1002187a6ca6a9eee352b96d9f10cd8` |

core 导出：`memory`、`step`、`cabi_realloc`、`cabi_post_step`；component 外层导出：`step`；import 均为 0。

## 3.1 升级复核（C4）

```bash
# 全量：repeat + vectors + 真实 G5
v29/wasm/languages/moonbit/recheck.sh

# 只跑前两步（诊断用，不是 GO 信号）
STEPS=repeat,vectors v29/wasm/languages/moonbit/recheck.sh

# 指定 component / run id / 输出目录
COMPONENT=v29/.scratch/h5c-moonbit/build/component.wasm \
RUN_ID=recheck-$(date -u +%Y%m%dT%H%M%SZ) \
OUT_DIR=v29/.scratch/h5c-moonbit/recheck \
  v29/wasm/languages/moonbit/recheck.sh
```

退出码：`0` = 全量 GO；`1` = 某步失败（打印 `MoonBit recheck failed; remove it from S1 until fixed.`）；`2` = 用法/前置错误；`3` = 只跑了子集（诊断态）。

判定：M4b 同实例 20×1 MiB 必须 20/20 且内存不增长；M5 向量必须 16/16 cases、20/20 runs；M7 真实 G5 必须 `verdict=GO`。向量 host 当前仍钉死修复前的 T2 digest，`recheck.sh` 仅在“16/16 + 20/20 + 零 import 且 stale pin 是唯一差异”时接受；刷新该 pin 后会自动退化为严格判定。

## 4. 四个准入条件

| # | 条件 | 本目录落地 |
|---|---|---|
| C1 | allocator 补丁固化到语言目录模板 | `guest/gen/cabi/cabi.mbt` 保存已修复模板，`patches/0001-cabi-allocator.patch` 记录两行修复；`build.sh` 校验两个标记，缺一即失败；禁止手工改 `gen/cabi` |
| C2 | `cabi_post_step` 为 S1 必需导出 | `guest/impl/impl.mbt` 提供 `#export_name("cabi_post_step")` 的 `cabi_post_step(retptr: Int)`；`build.sh` 在 core 导出与 component post-return 两层检查，缺失即失败 |
| C3 | 向 `mizchi/moon_component` 报告缺陷 | 需要报告 `0.5.7` 的 `size+4`/`init_array8(ptr,0)` 与缺失 post-return；拟发布文本见 `docs/reviews/v29-moonbit-upstream-issue-2026-12-27.md`（**未发布**）。公开发布涉及外部账号/写操作，须先经用户确认；`build.sh` 不执行外部上报 |
| C4 | 升级后必须重跑 M4b/M5/M7 | 任何 moon/moonc/wasm-tools/wasmtime/moon_component 升级后，更新 `toolchain.lock`，并重跑：M4b 同实例 20×1 MiB、M5 Wasmtime 44 16/16 向量、M7 真实 G5。`build.sh` 只验证构建与 ABI，不能替代这三项 |

H5b 已通过的 M4b/M5/M7 证据见 `docs/reviews/v29-h5b-moonbit-report.md` 与 `v29/.scratch/h5b-moonbit/runs/**`；升级后必须重新取证。

## 5. 限制与维护约束

1. **模板会随上游漂移。** `guest/` 是“已修复的起点”，不是每次从上游重新生成再手改。上游 `mizchi/moon_component` 升级后，重新生成会覆盖 `gen/cabi/cabi.mbt` 与 `impl/impl.mbt`，必须重新应用 `patches/0001`、`patches/0002`，更新 `toolchain.lock`，并重跑 M4b/M5/M7。若上游已修复，补丁可能冲突，需要重新对齐（不要直接丢弃补丁标记）。
2. **升级必须重跑 M4b/M5/M7。** 构建通过只证明 core/component ABI 与可复现性；重复调用内存、向量与真实 G5 需要各自 host 证据。任一失败则 MoonBit 应再次移出 S1。
3. **禁止手工改 `gen/cabi`。** `gen/cabi/cabi.mbt` 是生成代码。修复必须同时更新模板与 `patches/`，否则下次重新生成或模板审计会丢失修复；`build.sh` 的标记校验是最后一道 fail-closed 防线。
4. **`cabi_post_step` 签名随 wasm-tools 版本变化。** 当前要求 canonical ABI post-return 签名 `[i32] -> []`（MoonBit 侧 `retptr : Int`），由 `wasm-tools 1.263.0` 的 `component new` 接线为 `(post-return $cabi_post_step)`。升级 wasm-tools 时需重新验证。
5. **toolchain.lock 是本机二进制 pin。** 覆盖 `MOON_HOME` 指向不同构建的 moon/moonc 会因哈希不一致而失败；这是预期行为，升级时先更新 lock 并重跑复核。`wasmtime 44.0.0` 记录的是 H5b repeat/vector host 的 Cargo pin，`build.sh` 不调用 wasmtime（本机 CLI 为 51.0.0，不属于本构建 gate）。
6. **离线约束。** 构建使用 `--frozen` 与干净环境；macOS 上额外用 `sandbox-exec` 拒绝网络。非 macOS 环境缺少 `sandbox-exec` 时仅依赖 `--frozen`（脚本会打印 warning）。
7. **模板 WIT 与 G5 同步。** `wit/expected.wit` 是 `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 的只读副本；存在 G5 合同时 `build.sh` 会做字节比较，漂移即失败。
8. **不产出生产激活。** 本目录及 `build.sh` 不修改 G5/G6/G7 合同，不写数据库，不做 commit/push，不构成生产 activation 授权。
