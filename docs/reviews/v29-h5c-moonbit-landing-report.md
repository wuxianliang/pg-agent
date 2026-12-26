# V29 H5c — MoonBit S1 落地执行报告

**状态：** 落地执行记录 / 待验收。不是 gate PASS，不授权 production activation。  
**执行日期：** 2026-12-27（Asia/Shanghai）。  
**基线：** `main` / `6782b5df591c86b6600e7daced20638cc29bdbb4`。  
**前序：** H5 `NO-GO` → H5b 修复后条件 GO（`docs/reviews/v29-h5b-moonbit-report.md`）；落地计划 `docs/plans/v29-h5c-moonbit-landing-plan-2026-12-27.md`。  
**结论：** MoonBit 语言目录已落地；`build.sh` 退出 0；两轮独立构建 core/component SHA-256 一致；C1 allocator 与 C2 `cabi_post_step` 的破坏性校验均以非零退出拦截，恢复后再次通过。未 commit / push，未改 G5/G6/G7 合同。

---

## 1. 创建的文件

仅写入任务指定的路径：

| 路径 | 说明 | SHA-256 |
|---|---|---|
| `v29/wasm/languages/moonbit/build.sh` | fail-closed 离线构建/校验脚本 | `c741260faf21374e7d68bf592742a80c596f64457b36acf8e99181ea71686c3b` |
| `v29/wasm/languages/moonbit/toolchain.lock` | 工具链版本与本机二进制哈希 | `759c2922c09c4d09f871ec45cab7adc907e556bcdf8761fb52e4b8fe72cdc2f5` |
| `v29/wasm/languages/moonbit/README.md` | 定位、构建、四个准入条件、限制 | `310da125a7fe787c9dd8b6f5a3d4bbfdbab8e08f9807f12f1d02d393c57f2155` |
| `v29/wasm/languages/moonbit/patches/0001-cabi-allocator.patch` | allocator 两行修复（来源 `mizchi/moon_component 0.5.7`） | `3a4dabcbb3ba70ef0455143c6ebd89db9db3c9371bd39d5318369e1bcf745700` |
| `v29/wasm/languages/moonbit/patches/0002-cabi-post-step.patch` | `cabi_post_step` 新增（来源 `mizchi/moon_component 0.5.7`） | `7304a71e433560b2cc502ea9605108f2ad89b3a7418feeba63999dc6b1c423db` |
| `v29/wasm/languages/moonbit/wit/expected.wit` | 复制自 G5 contract `expected.wit` | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| `v29/wasm/languages/moonbit/guest/**` | 从 `v29/.scratch/h5b-moonbit/guest/` 复制，不含 `_build` | 见下 |
| `docs/reviews/v29-h5c-moonbit-landing-report.md` | 本报告 | — |

`guest/` 与 H5b 模板（排除 `_build`）逐字节一致：

```text
moon.mod                    f14e5d222f669d6b2e21e1d2e25878764d8edcbcb1a09f2b2c9667de194fd926
impl/impl.mbt               56b1492d89f6b41ad53f1067bac8cce1fd42373120672dfd0d9b5efbd9c7d145
impl/bindings.mbt           3327fad1bcd5f440b4cad312e322a63a1c9d6da90a6b1b622beedddfee31b576
impl/moon.pkg               eeec1c5d76938e4aa1c8a36e449262225c14fdabe35387d22120a2623b329fd0
gen/cabi/cabi.mbt           274ff31c3c001dde42ecd4feb8ca77c506166db6293fb9cf0b235fb846b5adf4
gen/cabi/moon.pkg           df846f78d1152b2296c4031db57f30dbab86c14cd1a4d514611c10e4be423a1b
```

`wit/expected.wit` 与 `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 哈希相同（`03ee295b…`）；`build.sh` 在 G5 合同存在时执行 `cmp`，漂移即失败。

## 2. 执行记录（命令与退出码）

| # | 命令 | 退出码 | 结果 |
|---|---|---|---|
| 1 | `bash -n v29/wasm/languages/moonbit/build.sh` | 0 | 语法检查通过 |
| 2 | `bash v29/wasm/languages/moonbit/build.sh` | 0 | 两轮构建通过，产物写出 |
| 3 | 破坏性校验 1：把 `guest/gen/cabi/cabi.mbt:118` 的 `i32.const 8` 临时改为 `i32.const 4`，再运行 `build.sh` | **1** | 在补丁标记校验处拒绝，未进入构建 |
| 4 | 破坏性校验 2：临时用 H5 修复前 `impl/impl.mbt`（无 `cabi_post_step`），再运行 `build.sh` | **1** | 在补丁标记校验处拒绝，未进入构建 |
| 5 | 恢复模板后再次运行 `build.sh` | 0 | 两轮 digest 与首次一致 |

破坏性校验 1 的 stderr：

```text
[moonbit-build] ERROR: patch marker missing (C1 wasm_alloc header size 8): 'i32.const 8 i32.add call $moonbit.gc.malloc' not found in v29/wasm/languages/moonbit/guest/gen/cabi/cabi.mbt
```

破坏性校验 2 的 stderr：

```text
[moonbit-build] ERROR: patch marker missing (C2 cabi_post_step export): 'cabi_post_step' not found in v29/wasm/languages/moonbit/guest/impl/impl.mbt
```

恢复后 `guest/gen/cabi/cabi.mbt` SHA-256 回到 `274ff31c…`，`guest/impl/impl.mbt` 回到 `56b1492d…`；最终 `build.sh` 退出 0。

## 3. 构建与校验结果

### 3.1 工具链 pin

`build.sh` 已校验并记录：

| 工具 | 版本 | SHA-256 |
|---|---|---|
| moon | `0.1.20261218 (6ec65ea)` | `b9c71abae789c31d9695b2ae7ccf6bf8e0e1a2469ac5edbe889b18268d4f654f` |
| moonc | `v1.0.0-rc3+59b6157b9` | `153a10bf6f8c45f17b539d3ae830e2dcd487c429d787854280e3c31fbcf08bf3` |
| wasm-tools | `1.263.0` | `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| wasmtime（H5b host pin，`build.sh` 不调用） | `44.0.0` | —（本机 CLI 为 51.0.0，不参与本 gate） |
| `mizchi/moon_component` | `0.5.7` | — |

### 3.2 补丁标记校验

`build.sh` 输出：

```text
[moonbit-build] patch markers: OK (C1 allocator x2, C2 cabi_post_step x3)
```

实际 grep 命中：

```text
guest/gen/cabi/cabi.mbt:118:  #|  local.get 0 i32.const 8 i32.add call $moonbit.gc.malloc
guest/gen/cabi/cabi.mbt:119:  #|  local.tee 1 local.get 0 call $moonbit.init_array8
guest/impl/impl.mbt:18:#export_name("cabi_post_step")
guest/impl/impl.mbt:19:pub fn cabi_post_step(retptr : Int) -> Unit {
```

### 3.3 core 与 component 表面

- core：`wasm-tools validate` 退出 0；零 import；导出恰为 `memory`、`step`、`cabi_realloc`、`cabi_post_step`。
- component：`embed` → `new` → `validate` → `component wit` → `component targets` 全部退出 0。
- component 外层：只导出 `step`；零 import；`(post-return $cabi_post_step)` 已接线。
- component `wit` 输出：

```wit
package root:component;

world root {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

### 3.4 两轮 digest、大小与导出

| 轮次 | core SHA-256 | core 大小 | component SHA-256 | component 大小 |
|---|---|---:|---|---:|
| round 1 | `e1ad76dc2450e04a0de11aae798c532492c332fc25d7728f7cde117783152ac2` | 10,521 B | `91534e1da5f5fcefe25be06aa7ff9666e1002187a6ca6a9eee352b96d9f10cd8` | 10,828 B |
| round 2 | `e1ad76dc2450e04a0de11aae798c532492c332fc25d7728f7cde117783152ac2` | 10,521 B | `91534e1da5f5fcefe25be06aa7ff9666e1002187a6ca6a9eee352b96d9f10cd8` | 10,828 B |

- 两轮独立 `--target-dir`（各自独立 `HOME`/`XDG_*`/`TMPDIR`）digest 一致；与 H5b 报告中的 core/component digest 一致。
- component 大小 10,828 B ≤ 65,536 B。
- 最终产物：
  - `v29/.scratch/h5c-moonbit/build/core.wasm`（10,521 B，`e1ad76dc…`）
  - `v29/.scratch/h5c-moonbit/build/component.wasm`（10,828 B，`91534e1d…`）
  - `v29/.scratch/h5c-moonbit/build/manifest.txt`（记录工具链、补丁标记、digest、大小与导出）

`build.sh` 的最终 stdout 摘要：

```text
core_sha256=e1ad76dc2450e04a0de11aae798c532492c332fc25d7728f7cde117783152ac2
core_size_bytes=10521
core_exports=cabi_post_step cabi_realloc memory step
core_imports=0
component_sha256=91534e1da5f5fcefe25be06aa7ff9666e1002187a6ca6a9eee352b96d9f10cd8
component_size_bytes=10828
component_exports=step
component_imports=0
component_size_limit=65536
round_1_core_sha256=e1ad76dc2450e04a0de11aae798c532492c332fc25d7728f7cde117783152ac2
round_2_core_sha256=e1ad76dc2450e04a0de11aae798c532492c332fc25d7728f7cde117783152ac2
round_1_component_sha256=91534e1da5f5fcefe25be06aa7ff9666e1002187a6ca6a9eee352b96d9f10cd8
round_2_component_sha256=91534e1da5f5fcefe25be06aa7ff9666e1002187a6ca6a9eee352b96d9f10cd8
patch_markers=ok
two_round_digest_match=true
output_dir=/Users/wxl/Projects/pg-agent/v29/.scratch/h5c-moonbit/build
```

## 4. README 摘要

`v29/wasm/languages/moonbit/README.md` 记录了：

- **语言定位：** MoonBit 为 S1 第三门语言（C17 + Rust + MoonBit），实现 `pgagent:fiber-core@1.0.0#fiber`，`preflight-step-v1` 返回 `input || b":g6"`，zero-import，不依赖 WASI/JS/C 后端/Wasm GC。
- **构建命令：** `bash v29/wasm/languages/moonbit/build.sh`；支持 `MOON_HOME`（默认 `v29/.scratch/h5-moonbit/toolchain/moon-home`）、`OUT_DIR`（默认 `v29/.scratch/h5c-moonbit/build`）、`KEEP_WORK=1`。
- **四个准入条件：**
  - **C1：** allocator 补丁固化在 `guest/gen/cabi/cabi.mbt` + `patches/0001`，`build.sh` 校验两个标记，禁止手工改 `gen/cabi`；
  - **C2：** `cabi_post_step` 为 S1 必需导出，`build.sh` 在 core 导出与 component post-return 两层检查；
  - **C3：** 上游缺陷报告（拟发布文本见 `docs/reviews/v29-moonbit-upstream-issue-2026-12-27.md`，未发布；公开发布需用户确认）；
  - **C4：** 任何工具链升级后必须更新 `toolchain.lock` 并重跑 M4b（同实例 20×1 MiB）、M5（Wasmtime 44 16/16 向量）、M7（真实 G5）；`build.sh` 不能替代这三项。
- **限制：** 模板随上游 `mizchi/moon_component` 漂移，重新生成需重打补丁；`cabi_post_step` 签名随 wasm-tools 版本变化；toolchain.lock 是本机二进制 pin；`wasmtime 44.0.0` 只是 H5b host pin，`build.sh` 不调用 wasmtime；非 macOS 无 `sandbox-exec` 时仅依赖 `--frozen`；不修改 G5/G6/G7 合同。

## 5. 边界

- 未 commit / push；未修改 `v29/wasm/pgagent_wasm/**`、`v29/tests/**`、`v29/migrations.py`、`v29/cordis/**`、`v29/runtime/**`、`v26/**`、`uv.lock`。
- `guest/` 未产生 `_build`（构建使用临时 `--target-dir`）。
- 构建产物位于被 `.gitignore` 忽略的 `v29/.scratch/h5c-moonbit/build/`。
- 本任务未写入或验证 `recheck.sh`（不在指定写入路径内）；执行期间该文件由并行工作出现在本目录（默认使用 `build.sh` 产出的 `v29/.scratch/h5c-moonbit/build/component.wasm`），本任务未修改它。`docs/reviews/v29-moonbit-upstream-issue-2026-12-27.md` 同理为并行工作的 C3 报告草案，本任务未修改。C4 的复核结果需另行取证。
- 未执行 M4b/M5/M7；本轮只做 H5c 落地构建与 ABI 校验，H5b 的 M4b/M5/M7 证据仍是升级前基线。

## 6. 遗留风险

1. **模板漂移：** 上游 `mizchi/moon_component` 升级会覆盖已打补丁的 `gen/cabi` 与 `impl`，必须重放 `patches/0001`、`0002` 并重跑 M4b/M5/M7；若上游已修复，补丁可能冲突。
2. **`cabi_post_step` 签名依赖 wasm-tools：** 当前 `[i32] -> []` 在 wasm-tools 1.263.0 下通过；升级 wasm-tools 需重新验证 `component new` 的 post-return 接线与签名。
3. **C4 未由本任务自动化：** `build.sh` 只覆盖构建/ABI/可复现性，不运行 repeat/vector/G5 host；并行工作提供的 `recheck.sh` 本任务未验证执行。升级后若未重跑 M4b/M5/M7，不能视为重新准入。
4. **C3 未发布：** 上游缺陷报告仅为草案；发布涉及外部账号，需用户确认。
5. **wasmtime 版本差：** `toolchain.lock` 记录 H5b host pin 为 44.0.0，本机 CLI 为 51.0.0；`build.sh` 不调用 wasmtime，但后续 M4b/M5/M7 复核必须使用 pinned 44.0.0 host，不能以本机 CLI 替代。
6. **二进制 pin 严格性：** 覆盖 `MOON_HOME` 指向不同构建的 moon/moonc/wasm-tools 会因 SHA-256 不匹配失败；这是有意 fail-closed，升级时需更新 `toolchain.lock` 并重新取证。
