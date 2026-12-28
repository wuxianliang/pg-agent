# R1-FIX-02 跨语言 dispatch fixtures（harness_dispatch）

本目录是 **R1-18** 唯一允许的 lane 资产来源：**已提交的 fixture 源码 + 锁定的
`manifest.json` + 测试专属受控构建入口 `build.py`**。生成的
`wasm`/`cwasm`/`dylib`/`target`/cargo cache **不入库**，只写进 ignored 证据目录
`v29/.scratch/r1-fix-02/<run-id>/`。

> 背景：R1-03 的 R1-18 用的是 历史 H2a/H5 scratch lane 目录下未提交的预构建
> component（被 `.gitignore` 的 `v29/.scratch/` 忽略），且 normal lane 的原始输出是
> Harness-response 包而不是 S1 业务 JSON，只能提交为 `failed(output_schema_mismatch)`。
> 本目录按 Oracle 裁决（2026-12-27）改为「committed source + locked manifest +
> controlled build entry」，normal lane 必须是真 `succeeded`，**不放宽 Host decoder、
> 不把失败包装成 success、不改名故障语义**。

---

## 1. Lane 清单（8 条）

| lane_id | language | scenario | 真实语义 | 期望 execute | 期望 effect | 期望 terminal | 重复请求 |
|---|---|---|---|---|---|---|---|
| `c17-normal` | c17 | normal | G5 ok receipt；Host decoder 接受 canonical S1 JSON | 1 | `succeeded` | `harness.settled/succeeded` seq 1/2/3 | `replay`（0 execute） |
| `c17-invalid_response` | c17 | invalid_response | G5 接受不透明字节（ok receipt），Host 判 `invalid_response` | 1 | `failed` | `harness.settled/failed` reason `invalid_response` | `replay` |
| `c17-trap` | c17 | trap | wasm trap → G5 `trap` receipt、`outcome=trap` | 1 | `failed` | reason `guest_trap` | `replay` |
| `c17-denied` | c17 | denied | canonical ABI `Err` → G5 `guest_error` → `denied` receipt、`outcome=denied` | 1 | `failed` | reason `guest_denied` | `replay` |
| `c17-timeout` | c17 | timeout | `statement_timeout` → epoch callback 观测 `QueryCancelPending` → `firewall::raise_interrupt` SQLSTATE 57014 | 1 | `claimed`（rollback） | 无 terminal（无 receipt） | `pending`（0 execute） |
| `c17-unknown` | c17 | unknown | guest 返回 harness-response-v1 `disposition=unknown` → Host 提交 `harness.unknown` | 1 | `unknown` | `harness.unknown` reason `execution_uncertain` | `unknown`（0 execute） |
| `rust-normal` | rust | normal | 与 `c17-normal` 相同的 canonical ok 字节（Rust guest） | 1 | `succeeded` | `harness.settled/succeeded` | `replay` |
| `moonbit-normal` | moonbit | normal | H5c MoonBit guest 模板 + fixture `impl.mbt`（同上 canonical ok 字节） | 1 | `succeeded` | `harness.settled/succeeded` | `replay` |

`expected_*` 的机器可读版本在 `manifest.json`；`expected_execution.execute_calls`
指 T2 `execute_calls`，live gate 同时用 `G5Invoker.execute_calls` 和
`pgagent_wasm.step_receipts` 交叉核对，所以「receipt 1 行但 execute 2 次」会被抓出来。

### 1.1 故障语义必须真实

- **denied ≠ trap ≠ invalid_response ≠ unknown**：四条 lane 走的是四个不同 authority 分支
  （`firewall::commit_denied` / `commit_trap` / Host CBOR decode 失败 / Host unknown 分支），
  manifest 与 live gate 分别锁定 `reason_code`，**不允许互相改名**。
- **G5 没有 timeout disposition**：G5 的 public result 只有 `ok` 与 `refused`
  （`v29/wasm/pgagent_wasm/src/firewall.rs`）。唯一的 timeout 原语是取消
  （`statement_timeout` → `QueryCancelPending` → epoch callback → `raise_interrupt` →
  SQLSTATE 57014），它在写 receipt 之前 `ereport` 退出，因此该 lane 的真实事实是
  **无 receipt、无 terminal、T2 rollback、prepared 保留、重试 `pending` 且零执行**。
  manifest 的 `expected_terminal.note` 逐字记录这一点。
- **G5 没有 unknown disposition**：`unknown` 是 S1 harness-response-v1 的
  uncertainty 通道（`GUEST_ERROR_CODES_BY_DISPOSITION["unknown"] =
  {outcome_unknown, result_unavailable}`）。该 lane 由真实 guest 返回
  `disposition=unknown`，真实 G5 执行并写 ok receipt，Host 提交
  `harness.unknown` / effect `unknown`；**不是把 failed 改名 unknown**。
- 任何一类若 authority 无法真实产生，`build.py` 返回 `BLOCKED`（带 `reason`/`detail`），
  live gate 记为 BLOCKED，**绝不用 fake executor 或别名顶替**。

---

## 2. 受控构建入口

```bash
# 只校验 manifest + 源码 digest（不需要编译器，CI/本地快速 gate 用）
uv run --frozen python v29/tests/fixtures/harness_dispatch/build.py --verify-only

# 列出 lane
uv run --frozen python v29/tests/fixtures/harness_dispatch/build.py --list

# 构建单条 / 全部（产物只写 v29/.scratch/r1-fix-02/<run-id>/）
uv run --frozen python v29/tests/fixtures/harness_dispatch/build.py --lane c17-normal
uv run --frozen python v29/tests/fixtures/harness_dispatch/build.py --lane all --run-id run-20261227T000000Z-1
```

退出码：`0` 全部 READY；`1` 构建失败（FAIL）；`2` 存在 BLOCKED（缺工具链 / digest
漂移 / 缺源码）。

每条 lane 的产物布局：

```text
v29/.scratch/r1-fix-02/<run-id>/<lane-id>/
  <lane>.core.wasm          # clang / cargo / moon 的 core module
  <lane>.embedded.wasm      # wasm-tools component embed（WIT metadata）
  <lane>.component.wasm     # wasm-tools component new
  <lane>.declared.wasm      # + pgagent:component 声明 custom section（admission 用）
  logs/                     # 每次工具调用的 argv/exit/stdout/stderr
  target/  round-*/         # cargo / moon 构建缓存（仅此目录内）
```

**写入边界**（`build.py` 内部硬校验）：

- `run_id` 必须匹配 `^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$`，不允许 `/`、`..`；
- 解析后的 lane 目录必须位于 `v29/.scratch/r1-fix-02/` 之下，且**不得**位于
  `v29/tests/fixtures/` 之下（`BuildRefused`）；
- `source_paths` 必须是仓库内相对路径，逃出仓库即 `BuildRefused`；
- 不读取、不复制任何历史 scratch lane 目录下的 component；
  lane provenance 只来自 manifest 的 `source_paths`。

---

## 3. 构建前提与工具链

| 语言 | 工具链 | 锁定值（`manifest.json` 的 `toolchain.locked`） |
|---|---|---|
| c17 | Homebrew LLVM `clang`（wasm32 freestanding）+ `wasm-tools` | `Homebrew clang version 23.1.6`、`wasm-tools 1.264.0` |
| rust | `cargo`/`rustc` nightly + `wasm32-unknown-unknown` target，**零依赖**（无 vendor、无网络） | `cargo 1.102.0-nightly (ae8f06eb4 2026-11-21)`、`rustc 1.102.0-nightly (c82ce1563 2026-11-27)`、`wasm-tools 1.264.0` |
| moonbit | `moon`/`moonc`（`MOON_HOME` 或 `v29/.scratch/h5-moonbit/toolchain/moon-home`）+ `wasm-tools` | `moon 0.1.20261218 (6ec65ea 2026-12-18)`、`moonc v1.0.0-rc3+59b6157b9`、pin 在 `v29/wasm/languages/moonbit/toolchain.lock` 的 `moon_sha256`/`moonc_sha256` |

共同前提：

- `wasm-tools`（`component embed/new/validate/targets`）必须在 PATH 或
  `/opt/homebrew/bin/wasm-tools`；
- 契约 WIT 是**已提交**的
  `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit`
  （`manifest.contract_wit.sha256` 锁定）；
- 工具链版本与 manifest 的 `toolchain.locked` 不一致 → **BLOCKED
  `toolchain_drift`**，不会静默重编。升级工具链必须：重跑构建 → 复核新的
  `component_digest` → 在同一提交里更新 manifest。
- parser-v2（2026-12-28）把 `wasm-tools` 从 1.263.0 升到 1.264.0 以关闭
  resolver/engine 的 0.263/0.264 混合代际；八个 lane 的 source/语义未变，
  `component_digest` 因 component 字节随 `wasm-tools` 改变而整体重锁。

### 3.1 Rust 为什么不是 H2a 的 wit-bindgen guest

H2a Rust lane 的 guest 需要 30 个 crate 的 vendor 树 + `wasm32-wasip2` target；
vendor 树不是可合法提交的 fixture（体量大、且与本 gate 无关），本机也没有
`wasm32-wasip2`。因此 Rust fixture 改成 **零依赖 `#![no_std]` cdylib**
（`rust/Cargo.toml` + `rust/Cargo.lock` + `rust/src/lib.rs`），用
`wasm32-unknown-unknown` 编译后与 C17 走**完全相同**的
`wasm-tools component embed/new` 流程，由同一个 committed WIT 校验 canonical ABI。
`Cargo.lock` 无第三方依赖，`cargo build --locked --offline` 不需要网络或 registry。

### 3.2 MoonBit 为什么复用 canonical 树 + fixture override

MoonBit 的 canonical ABI 修复（H5b patch 0001/0002）和工具链 pin 已在
`v29/wasm/languages/moonbit/**` 提交。本目录只提交**步骤实现**
`moonbit/impl.mbt`（返回固定的 canonical ok 响应），`build.py` 在 ignored 目录
里把 canonical `guest/` 逐字节 stage 出来、只替换 `impl/impl.mbt`，然后：

1. 校验 H5b patch markers（`build.sh` §2 的 5 个 marker）；
2. 校验 `toolchain.lock` 的 `moon_sha256`/`moonc_sha256`；
3. 跑 **两轮** `moon build --target wasm --release --strip --frozen`，要求 core
   digest 完全一致；
4. `wasm-tools component embed/new` + `pgagent:component` 声明 + `validate` +
   `component targets`。

MoonBit lane 的正式准入证据 = H5b patch markers + H5c toolchain lock + 两轮
reproducibility + 运行时 G5 `artifact_admit`/`wasm_artifact_approve_for_execution`。
缺任一前提 → BLOCKED，不用 fake。

---

## 4. digest 校验

三类 digest，全部在 manifest 里锁定：

1. **`source_digest`**（每 lane）：
   `sha256(canonical_json([{"path": <repo-relative>, "sha256": <hex>}, ...]))`，
   列表按 path 排序、无尾随换行。`build.py` 构建前重算，不等即
   `BLOCKED source_digest_mismatch`（不会拿改动过的源码去构建）。
2. **`component_digest`**（每 lane）：构建出的 `.declared.wasm`（含
   `pgagent:component` 声明 section）的 sha256。构建后重算，不等即
   `BLOCKED component_digest_drift`，并把 built/locked 两个 digest 都写进证据。
   2026-12-27 在本机对 8 条 lane 各构建两次验证确定性（两次 component digest 相同）。
3. **`contract_wit.sha256`** 与 **`business_output.sha256`**：契约 WIT 与
   canonical S1 业务输出的 lock；live gate 额外用真实 Host decoder 反解
   `business_output.canonical_json` 以证明 normal lane 不是被包装出来的 success。

`manifest.json` 的 `component_digest` 为 `null` 表示尚未锁定；`build.py` 会返回
`BLOCKED component_digest_missing`（当前 8 条 lane 均已锁定）。

---

## 5. 与 live gate 的契约

`v29/tests/test_harness_dispatch_live.py` 的 R1-18 **只允许**：

```python
import harness_dispatch_build as fixtures_build      # 本目录 build.py
manifest = fixtures_build.load_manifest()             # 本目录 manifest.json
built = fixtures_build.build_lane(lane_id, run_id=...)  # 唯一 lane 来源
```

禁止扫描任何历史 scratch lane 目录；禁止把 component
bytes 直接写进测试；normal lane 必须断言 `disposition == "responded_ok"`、
`effect.status == "succeeded"`、terminal `outcome == "succeeded"` 且
`value == business_output`，**不接受 `responded_error` 冒充 PASS**。

`v29/tests/test_harness_dispatch_fixtures.py` 是该目录的机器 gate：manifest
schema/8 lane/唯一 lane id、source digest 重算、业务输出 digest、构建入口的拒绝路径、
`v29/tests/fixtures/**` 内不得出现生成产物、不得依赖历史 scratch；默认不调用编译器。
