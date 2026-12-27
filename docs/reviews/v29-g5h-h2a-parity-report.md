# V29 G5H H2a-03c Rust / MoonBit Harness Guest Parity 实施报告（2026-12-27）

**状态：** H2a-03c 的 Rust / MoonBit 双语 parity 实施证据；**不是** H2a 总验收，不是 G5H/H2/H3/H4 gate PASS，不是 production activation，也不是 Rust/MoonBit 的完整 S1 复验（M4b/M5/M7）。
**工作树：** `main` / `c2a438192ec61a511bc6b5313bc48eae4130c246`（未 commit/push）。
**范围：** 用真实 G5 `pgagent_wasm.execute_step(bytea)` 执行 zero-import Rust 与 MoonBit guest，两者都固定返回 37 字节 Harness response；disposable PostgreSQL 18.4，`g5h` profile（版本 `1–5, 7–18`），与 C17 输出逐字节对照。
**写域：** 仅 `v29/.scratch/h2a-harness-guests/**`（ignored）与本报告（新增 untracked）；无 tracked 修改（`git status --short -- v29/wasm v29/tests v29/.scratch/g5-executor-wp1/package v29/migrations.py v26 uv.lock` 为空，`git diff --stat HEAD -- <同路径>` 为空）。

---

## 1. 结论

| 语言 | component 字节数 | component SHA-256 | 两轮独立 clean build | `execute_step` 输出 |
|---|---:|---|---|---|
| C17（对照） | 1,112 | `7849c3170ce4b6b9cda4db4e1b70007f3822fabe22ce227dc52305db9036bfc3` | GO（C17 报告） | 37 B / `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6` |
| **Rust** | **4,230** | **`0d3c7436c6bb3588b10164707d1195fb86df754cf6f9a732ad9e61fc5a9e7f7d`** | **两轮 core/embedded/wrapped/component/raw 全部一致** | **37 B / `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6`** |
| **MoonBit** | **11,303** | **`92646b25c37f69f684ef17514f3d1830326ae052bb1438a2dbded745221444e0`** | **两轮 core/embedded/wrapped/component 全部一致** | **37 B / `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6`** |

- 三语（C17 / Rust / MoonBit）`execute_step` 输出 hex 均为 `a3617601666f75747075744a6861726e6573732d6f6b6b646973706f736974696f6e626f6b`，即 canonical CBOR `{"v":1,"output":b"harness-ok","disposition":"ok"}`，key 顺序 `v → output → disposition`。
- 两个语言各做两轮独立 clean build（独立 target 目录，构建后立即删除中间 target），最终 component SHA-256 两轮一致。
- 两个语言各完成一次真实 G5 路径：admission → approval → build/attestation → CAS → public `execute_step` → `step_receipts`；每语言两向量（固定输入、空输入），输出均 37 B / `b3b1f52e…`。
- 跨语言 parity：`v29/.scratch/h2a-harness-guests/parity.json` **GO 37/37**，`output_sha256_equal=true`。
- 每语言 G5 `cleanup_ok=true`，scratch cluster 已销毁；无最终失败点。

---

## 2. 输入与 provenance

### 2.1 复用资产

- C17 lane：`v29/.scratch/h2a-harness-guests/c17/`（`run.py`、`bin/`、`guest/`、`runs/`）保持只读复用。
- C17 报告：`docs/reviews/v29-g5h-h2a-c17-report.md`，SHA-256 `64a938e1600470fabd00e9bc8a63e00fcfa0ea710e94ca88fb3e15e8b1ad318d`。
- Rust guest 源：`v29/.scratch/g6-preflight/rust/guest` 复制到 `v29/.scratch/h2a-harness-guests/rust/guest`；保持 `wasm32-wasip2` + `wit-bindgen =0.64.1`、`no_std + alloc`、crate-local `Cargo.lock` 与离线 vendor。
- MoonBit guest 模板：`v29/wasm/languages/moonbit` 复制到 `v29/.scratch/h2a-harness-guests/moonbit/`（语言目录未改）；只改 lane 内 `guest/impl/impl.mbt`。
- 共享二进制：直接复用 C17 lane `bin/`，SHA-256 与 C17 报告一致：

| 项 | 路径 | 大小 | SHA-256 |
|---|---|---:|---|
| host library | `v29/.scratch/h2a-harness-guests/c17/bin/libpgagent_wasm.dylib` | 11,891,472 | `808fb002fb5d687a7f3f0cb25062da27deaa63defc3d6d441d0889413fbe23b9` |
| cwasm helper | `v29/.scratch/h2a-harness-guests/c17/bin/wp4_cwasm` | 11,129,216 | `713dd3034e06a6984794bc1e058df92bc40a69dc1e71fe094e3b287376c4731e` |
| resolver | `v29/.scratch/h2a-harness-guests/c17/bin/v29-dig-surface-resolver` | 2,610,848 | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |

本次**未重建** host library / cwasm helper / resolver；main 的 `runtime_manifest.json` 坐标保持 wasmtime `52.0.1`、engine fingerprint `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5`、compiler options digest `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`、resolver digest `d8e1fdac…`。

### 2.2 声明与 WIT

- `pgagent:component` declaration 与 C17 相同：236 bytes，SHA-256 `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c`；schema `v29-wasm-admission-declaration-v1`、profile `v29-wasm-admission-profile-v1`、exports `["step"]`、imports `[]`。
- Rust `rust/wit/fiber-core.wit` 与 MoonBit `moonbit/wit/expected.wit` 均与 G5 `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 字节相同（SHA-256 `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90`）。
- 两语言 surface digest 均为 `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`，与 C17 一致。

---

## 3. 构建

### 3.1 Rust

- 源码：`v29/.scratch/h2a-harness-guests/rust/guest`（SHA-256 `src/lib.rs` = `9c4be37e4d5cfcd4cc79cc9bbe5a3f5d6a617dbeaa91e23819155cdd763faf72`）。`step` 忽略输入，返回固定 37 字节。与 `v29/.scratch/g6-preflight/rust/guest` 相比仅 `step` 实现改变；`Cargo.toml`、`Cargo.lock`、`.cargo/config.toml`、`vendor/`、WIT 均未改。
- 工具链：rustc/cargo `1.96.0`（`wasm32-wasip2` 已安装，未执行 `rustup target add`，未联网）；wasm-tools `1.263.0`。
- 每轮命令（两轮各自独立 `CARGO_TARGET_DIR`，cwd = `rust/guest`）：
  ```bash
  CARGO_NET_OFFLINE=true CARGO_INCREMENTAL=0 RUSTUP_TOOLCHAIN=1.96.0 \
  CARGO_TARGET_DIR=<run>/tmp/rust-target-round-<n> \
    cargo +1.96.0 build --target wasm32-wasip2 --release --offline --locked
  ```
- `wasm32-wasip2` + wit-bindgen 直接产出 component。为保持 C17 式 `component embed/new` 路径，先用 `wasm-tools component unbundle --threshold 0` 提取 core module，再执行：
  ```bash
  wasm-tools component embed <G5 expected.wit> --world fiber harness.core.wasm -o harness.embedded.wasm
  wasm-tools component new harness.embedded.wasm -o harness.wrapped.wasm
  # 追加 canonical pgagent:component custom section 后：
  wasm-tools validate harness.component.wasm
  wasm-tools component targets <G5 expected.wit> --world fiber harness.component.wasm
  wasm-tools component wit harness.component.wasm
  ```
- 每轮 cargo target 在提取 raw component 后立即删除；未复制大 target 目录。

| Rust artifact | bytes | SHA-256（两轮相同） |
|---|---:|---|
| raw component（cargo 直接产出） | 3,973 | `b2af72675075c1644d5e0c1791c39531aa1a0b9e7062736db853ab88e84289e4` |
| core（unbundle 提取） | 3,688 | `da877a05f135841cfc767143719df853e235ae14272262e723fc91338c548163` |
| embedded | 3,876 | `09f91face6b6a21fbbb59d370609cc63a6733ee77003628fdd5ecbce10c6a2d6` |
| wrapped | 3,973 | `52a2bdc6cfe1ebbbf78872aed66ef49044f0d3eb7516531547dc85f6cfb3a37c` |
| **component（含 declaration）** | **4,230** | **`0d3c7436c6bb3588b10164707d1195fb86df754cf6f9a732ad9e61fc5a9e7f7d`** |
| declaration | 236 | `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c` |

### 3.2 MoonBit

- 源码：`v29/.scratch/h2a-harness-guests/moonbit/`（由语言目录复制）；`guest/impl/impl.mbt` 的 `step` 改为忽略输入、返回固定 37 字节；保留 `cabi_post_step` 导出与 `@cabi.cabi_reset()`。与 `v29/wasm/languages/moonbit` 相比仅 `guest/impl/impl.mbt` 改变；`build.sh`、`patches/`、`toolchain.lock`、WIT、其余 guest 文件均未改。
- 工具链：moon `0.1.20261218 (6ec65ea)`、moonc `v1.0.0-rc3+59b6157b9`、wasm-tools `1.263.0`、moon_component `mizchi/moon_component 0.5.7`；`MOON_HOME=v29/.scratch/h5-moonbit/toolchain/moon-home`。
- 构建命令（lane 内 `build.sh` 未改；保留 fail-closed patch marker 校验）：
  ```bash
  MOON_HOME=<...> OUT_DIR=<run>/tmp/moonbit-out TMPDIR=<run>/tmp/moonbit-work KEEP_WORK=1 \
    bash v29/.scratch/h2a-harness-guests/moonbit/build.sh
  ```
- `build.sh` 内部完成两轮独立 target-dir 构建、core/component 校验与两轮 digest 比较；补丁标记检查输出 `patch markers: OK (C1 allocator x2, C2 cabi_post_step x3)`，`two_round_digest_match=true`。两轮结束后由 lane driver 追加 canonical `pgagent:component` declaration，再对最终 component 执行 validate/targets/wit/print。
- 构建后删除 MoonBit 的 `target/`、`home/` 与临时 work dir。

| MoonBit artifact | bytes | SHA-256（两轮相同） |
|---|---:|---|
| core | 10,739 | `f5807ff049e2e4aab66854a518793ec63c7f04da9caac2f220556b3b7e1f0d66` |
| embedded | 10,927 | `5762323c7dd276bc77c4daa82f7fcb945858867638148e00d87b3288e42c3e06` |
| wrapped（build.sh 产出，未含 declaration） | 11,046 | `5535611f55d6cb7b94833c87774e0a222bbd5debbc1197e542c2ed53230ba2e5` |
| **component（含 declaration）** | **11,303** | **`92646b25c37f69f684ef17514f3d1830326ae052bb1438a2dbded745221444e0`** |
| declaration | 236 | `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c` |

---

## 4. 静态检查（两语言均通过）

`component-checks.json` 中布尔检查全部 true：

- resolver 与 `wasm-tools print` 均确认 component **零 import**；core module 也零 import；无 WASI surface（`wasi_off=true`）。
- 外层唯一导出 `step`（freestanding func，`list<u8> -> result<list<u8>, string>`）；`component wit` 与 G5 expected WIT 匹配。
- component 尺寸：Rust 4,230 B、MoonBit 11,303 B，均 ≤ 65,536 B。
- `pgagent:component` declaration：`present=true`、`canonical=true`、`section_count=1`、`embedded_surface_match=true`、`expected_surface_match=true`、`coordinates_agree=true`、`binding.source=embedded+expected`。
- surface digest 均为 `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`。
- 资源（均在 G5 ceiling 内）：Rust memory 17 pages = 1,114,112 B、table 2 elements；MoonBit memory 1 page = 65,536 B、table 8 elements。
- core 导出：Rust `memory, cabi_post_step, cabi_realloc, memcmp, step`；MoonBit `memory, step, cabi_realloc, cabi_post_step`。

---

## 5. G5 执行

环境：disposable PostgreSQL **18.4**（`server_version_num=180004`），安装 `pgagent_wasm` extension，加载 migration profile `g5h`；applied steps 两语言均为 `[1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]`。每语言独立 scratch cluster，`finally` 中 destroy。

### 5.1 Rust

| 项 | 值 |
|---|---|
| logical_artifact_id | `ed8f5b5a-fff1-5fcf-8698-91a83ac83663` |
| admission_id | `f82e9a7b-0adc-5c1e-bdad-fb5ab3742721` |
| approval_id | `aa86d0d2-9b3d-5ab9-adb9-f8ec2250d99e`（grant_seq=1，state=active） |
| build_id | `c6bb17b1-f911-5f46-aabb-075472a55e39`（sealed） |
| attestation_id | `378091c7-4dbf-57cf-a2ae-01f46aab713f`（builder `builder.h2a-h03c-rust.v1`） |
| component digest | `0d3c7436c6bb3588b10164707d1195fb86df754cf6f9a732ad9e61fc5a9e7f7d` |
| cwasm digest / bytes | `a7f0a4669b67628cd60012df3a745e1367767865afc5a3cb52f45795753168f6` / 86,384 |
| CAS | component `cas/0d/0d3c7436…`；cwasm `cas/a7/a7f0a466…` |
| receipts | `1900d3cf-5f3a-4f82-ad6d-d539c04cd086`、`c25775e6-f3c7-44b5-a0eb-f09be723ed1e`（2 条） |
| approval/request 边界 | approvals before=after=1；`v29_cordis.requests` before=after=0 |
| cleanup | `destroyed=true` / `pg_ctl_returncode=0` / `postmaster_pid_absent=true` / `root_removed=true` / `socket_removed=true`，`cleanup_ok=true` |

`execute_step` 向量：`harness-fixed-response`（25 B 输入）与 `harness-empty-input`（0 B）均为 `outcome=ok`、输出 37 B / `b3b1f52e…`；fuel_consumed 16,589 / 16,528（limit 1,000,000,000）。

### 5.2 MoonBit

| 项 | 值 |
|---|---|
| logical_artifact_id | `dbcab4b6-35af-5b37-89d2-bb0af6b8a9be` |
| admission_id | `f57e3d1e-bc65-5fa1-884a-eeabbd0b4069` |
| approval_id | `c5acc884-1895-5e45-bcd4-959f05b11721`（grant_seq=1，state=active） |
| build_id | `f8003e6c-640c-56a2-8576-ddb44d899054`（sealed） |
| attestation_id | `941076e3-ebd0-5d56-80b0-62b33b5b0528`（builder `builder.h2a-h03c-moonbit.v1`） |
| component digest | `92646b25c37f69f684ef17514f3d1830326ae052bb1438a2dbded745221444e0` |
| cwasm digest / bytes | `a5e92aae36bac167028c5f9845dfd8ace59fafd7b7a3739e6aec2bdc88effbe3` / 158,800 |
| CAS | component `cas/92/92646b25…`；cwasm `cas/a5/a5e92aae…` |
| receipts | `7b8b1360-d0a0-4fd3-b1b2-bec7311901a9`、`b58780f7-5346-4986-b15e-bd14e8c2b679`（2 条） |
| approval/request 边界 | approvals before=after=1；`v29_cordis.requests` before=after=0 |
| cleanup | `destroyed=true` / `pg_ctl_returncode=0` / `postmaster_pid_absent=true` / `root_removed=true` / `socket_removed=true`，`cleanup_ok=true` |

`execute_step` 向量：`harness-fixed-response`（28 B 输入）与 `harness-empty-input`（0 B）均为 `outcome=ok`、输出 37 B / `b3b1f52e…`；fuel_consumed 39,849 / 35,756（limit 1,000,000,000）。

### 5.3 与 C17 的 parity

- `parity.json`：**GO 37/37**；两语言 `output_sha256`、`output_len`、`output_hex` 相等，且等于 C17 的 `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6`。
- 两语言 `surface_digest`、`profile=g5h`、`applied_steps` 相等；均使用同一 C17 host library/helper/resolver。
- Rust 与 MoonBit 的 component 字节不同（语言/编译产物不同），但 G5 观测输出逐字节相同。

---

## 6. 清理与写域

- 每语言 scratch cluster 在 `finally` 中 destroy，cleanup proof 均五项为真；无 postmaster 残留、无 socket 残留。
- 两轮构建的 Cargo target / MoonBit target/home / 临时 work dir 均已删除；lane 内每语言只保留最终 run：`runs/rust/final/`、`runs/moonbit/final/`。
- 未修改 `v29/wasm/languages/**`、`v29/wasm/pgagent_wasm/**`、`v29/runtime/**`、SQL、migrations、HC/HA/HM/HL、计划。
- 未 commit/push；未调用真实 provider；未重建或替换 host library/helper/resolver。
- 本次未运行 Rust/MoonBit 的 M4b/M5/M7 S1 recheck；本报告只覆盖 H2a-03c 固定响应 guest 的构建、静态检查与 G5 `execute_step` parity。

---

## 7. 过程偏差 / 失败点

- **最终 Rust 构建、MoonBit 构建与两次 G5 执行均无失败点；无 blocked 语言。**
- 过程说明：`wasm32-wasip2` + wit-bindgen 直接产出 component，`component embed` 只接受 core wasm；因此 Rust 先 `component unbundle --threshold 0` 提取 core module，再执行 `component embed` / `component new`，以满足 C17 式 embed/new 路径。提取出的 core module 与最终 component 均通过 validate/targets/wit/zero-import 检查。
- 过程说明：C17 报告记录的工作树为 `2ee26b36`；本次运行在 `c2a43819`（期间已有 C17 提交与 engine drift 记录），复用 C17 `bin/` 产物，不依赖已不存在的旧 preflight host 构建目录。

---

## 8. 证据索引

| 证据 | 路径 |
|---|---|
| Driver | `v29/.scratch/h2a-harness-guests/runner/run.py` |
| Rust guest 源 | `v29/.scratch/h2a-harness-guests/rust/guest/src/lib.rs` |
| MoonBit guest 源 | `v29/.scratch/h2a-harness-guests/moonbit/guest/impl/impl.mbt` |
| MoonBit 构建脚本（未改） | `v29/.scratch/h2a-harness-guests/moonbit/build.sh` |
| Rust 两轮构建 | `v29/.scratch/h2a-harness-guests/runs/rust/final/build.json` |
| Rust 静态检查 | `v29/.scratch/h2a-harness-guests/runs/rust/final/component-checks.json` |
| Rust precompile | `v29/.scratch/h2a-harness-guests/runs/rust/final/precompile.json` |
| Rust G5 evidence | `v29/.scratch/h2a-harness-guests/runs/rust/final/g5-evidence.json` |
| Rust summary | `v29/.scratch/h2a-harness-guests/runs/rust/final/summary.json` |
| Rust 两轮产物 | `v29/.scratch/h2a-harness-guests/runs/rust/final/build/round-{1,2}/` |
| Rust 日志 | `v29/.scratch/h2a-harness-guests/runs/rust/final/logs/` |
| MoonBit 两轮构建 | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/build.json` |
| MoonBit 构建日志 | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/logs/moonbit-build.log` |
| MoonBit 静态检查 | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/component-checks.json` |
| MoonBit precompile | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/precompile.json` |
| MoonBit G5 evidence | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/g5-evidence.json` |
| MoonBit summary | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/summary.json` |
| MoonBit 两轮产物 | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/build/round-{1,2}/` |
| MoonBit manifest | `v29/.scratch/h2a-harness-guests/runs/moonbit/final/build/moonbit-manifest.txt` |
| 跨语言 parity | `v29/.scratch/h2a-harness-guests/parity.json` |
| C17 对照报告 | `docs/reviews/v29-g5h-h2a-c17-report.md` |

**本报告只声明 H2a-03c Rust / MoonBit 固定响应 guest 的 parity 实施证据；不声明 H2a 总验收、完整 S1 语言验收或任何 gate PASS。**
