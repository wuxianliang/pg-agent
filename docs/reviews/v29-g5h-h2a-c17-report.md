# V29 G5H H2a-03b C17 Harness Guest 实施报告（2026-12-27）

**状态：** H2a-03b C17 单语实施证据；**不是** H2a 总验收，不是 G5H/H2/H3/H4 gate PASS，不是 production activation，也不是 Rust/MoonBit parity。
**工作树：** `main` / `2ee26b36f4411ed4213232a4dcf9c298f1a0ce93`（未 commit/push）。
**范围：** 用真实 G5 `pgagent_wasm.execute_step(bytea)` 执行 zero-import C17 guest，固定返回 37 字节 Harness response；disposable PostgreSQL 18.4，`g5h` profile（版本 `1–5, 7–18`）。
**写域：** 仅 `v29/.scratch/h2a-harness-guests/c17/**`（ignored）与本报告；无 tracked 修改。

---

## 1. 结论

| 项 | 结果 |
|---|---|
| C17 component | **1112 bytes**，SHA-256 `7849c3170ce4b6b9cda4db4e1b70007f3822fabe22ce227dc52305db9036bfc3` |
| 两轮独立 clean build | `clean-1` / `clean-2` 的 core、embedded、wrapped、component、cwasm、declaration 全部逐字节一致；`compare.json` **GO 41/41** |
| `execute_step` 输出 | 恰好 **37 bytes**，SHA-256 `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6` |
| 输出 hex | `a3617601666f75747075744a6861726e6573732d6f6b6b646973706f736974696f6e626f6b` |
| 语义 | canonical CBOR `{"v":1,"output":b"harness-ok","disposition":"ok"}`，key 顺序 `v → output → disposition` |
| G5 admission | `b8631100-af3b-5435-997d-b69e975360ae` |
| G5 approval | `9cb74429-c0a9-5ff4-9ee0-dd50f3086e53` |
| G5 build | `dbd4e3bb-5608-516e-bd39-dff924f587b4` |
| G5 attestation | `5099bb25-f591-59fe-aed2-aecc2f1e85bf` |
| scratch cluster cleanup | `destroyed=true`, `pg_ctl_returncode=0`, `postmaster_pid_absent=true`, `root_removed=true`, `socket_removed=true` |

两轮均完成真实 G5 路径：admission → approval → build/attestation → CAS → public `execute_step` → `step_receipts`。最终轮无 G5 安装/运行失败点。

---

## 2. 输入与 provenance

### 2.1 复用的 preflight 资产

- Guest 源：`v29/.scratch/h2a-harness-guests/c17/guest/harness_guest.c`（参考 `v29/.scratch/g6-preflight/c17/guest/preflight_guest.c`，step 改为返回固定 37 字节）。
- Driver：`v29/.scratch/h2a-harness-guests/c17/run.py`（由 `v29/.scratch/g6-preflight/c17/run.py` 适配；profile 改为 `g5h`，guest/declaration/输出断言改为本任务）。
- `pgagent:component` declaration 与 preflight 相同：schema `v29-wasm-admission-declaration-v1`、profile `v29-wasm-admission-profile-v1`、exports `["step"]`、imports `[]`；236 bytes，SHA-256 `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c`。
- G5 package SQL/control：`v29/.scratch/g5-executor-wp1/package/...`，SQL SHA-256 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`，control SHA-256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`。
- 当前 main 的 `runtime_manifest.json` 坐标为 wasmtime `52.0.1`，engine fingerprint `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5`，compiler options digest `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`。

### 2.2 wasmtime-52 host library 与 cwasm helper

旧 preflight 引用的 `v29/.scratch/g5-executor-wp4/...`（wasmtime 44.0.0）在主工作树已不存在；main 的 `v29/wasm/pgagent_wasm` 已升级到 wasmtime `52.0.1`（commit `597dd54f`）。本任务复用现成的 wasmtime-52 构建产物：

| 项 | 路径 | 大小 | SHA-256 |
|---|---|---|---|
| host library | 从 `/Users/wxl/Projects/pg-agent-engine-v2/v29/.scratch/g5-executor-wp1/package/pgagent_wasm.dylib` 复制到本 lane `bin/libpgagent_wasm.dylib` | 11,891,472 bytes | `808fb002fb5d687a7f3f0cb25062da27deaa63defc3d6d441d0889413fbe23b9` |
| cwasm helper | 从 engine-v2 candidate worktree `v29/.scratch/g5-executor-wp4/cwasm-helper/target/release/wp4_cwasm` 复制到本 lane `bin/wp4_cwasm` | 11,129,216 bytes | `713dd3034e06a6984794bc1e058df92bc40a69dc1e71fe094e3b287376c4731e` |
| resolver | 复制到本 lane `bin/v29-dig-surface-resolver` | 2,610,848 bytes | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |

**兼容性证据：**

1. engine-v2 candidate worktree（`v29/engine-v2` HEAD `3e27342c7fa707cefe1a2d0906892353a00380dd`）的 `v29/wasm/pgagent_wasm` 与 main 的同一目录逐文件 SHA-256 相同：两边均 42 个文件，tree digest 均为 `2977cadbfe788d295982b42e59ed5797ce8d210650abc20f74070df1091fa748`（排除 `target/`、`__pycache__/`、`.DS_Store`）。
2. `runtime_manifest.json` 的 engine fingerprint 为 `92f0f5dc…`（wasmtime 52.0.1），cwasm 由 helper 预编译后成功被 G5 host deserialize 并执行，engine fingerprint 与 build row 一致。
3. 未重建 host library / helper；选择的是与 main 同源、wasmtime 52.0.1 的既有构建产物。此项是 provenance 选择，不是字节复现声明。

---

## 3. 构建与静态检查

每轮构建命令（`runs/clean-{1,2}/logs/build-*.log`）：

```bash
/opt/homebrew/opt/llvm/bin/clang \
  --target=wasm32 -O2 -nostdlib -fno-builtin \
  -Wl,--no-entry -Wl,--export-memory \
  -Wl,--export=cabi_realloc -Wl,--export=step \
  guest/harness_guest.c -o build/harness.core.wasm

/opt/homebrew/bin/wasm-tools validate build/harness.core.wasm
/opt/homebrew/bin/wasm-tools component embed <expected.wit> --world fiber \
  build/harness.core.wasm -o build/harness.embedded.wasm
/opt/homebrew/bin/wasm-tools component new build/harness.embedded.wasm \
  -o build/harness.wrapped.wasm
# 追加 canonical pgagent:component custom section 后：
/opt/homebrew/bin/wasm-tools validate build/harness.component.wasm
/opt/homebrew/bin/wasm-tools component targets <expected.wit> --world fiber build/harness.component.wasm
/opt/homebrew/bin/wasm-tools component wit build/harness.component.wasm
/opt/homebrew/bin/wasm-tools print build/harness.component.wasm
```

工具版本：clang 23.1.6、wasm-tools 1.263.0、PostgreSQL 18.4。

| artifact | bytes | SHA-256（两轮相同） |
|---|---:|---|
| core | 585 | `31c6c434bee1acd113e09bd2119e254bc6d1af5e9a2bb87a2b1ea53c86fae015` |
| embedded | 773 | `4387b4580fa8398d4a26445f27c5e2803c76540267380447b3ea31582e12bb0c` |
| wrapped | 855 | `73d6dac7231dd286d27369f12b9956539956354c7284a65f2fd1fcbf9c4d4756` |
| component | **1112** | **`7849c3170ce4b6b9cda4db4e1b70007f3822fabe22ce227dc52305db9036bfc3`** |
| declaration | 236 | `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c` |
| cwasm | 67,848 | `db680349c11005ab0de2e6182a339b118517a9a0dc45db2523220bddfe74ac20` |

静态检查（`component-checks.json`，全部 true）：

- resolver surface：`import_count=0`、`export_count=1`、唯一 export 为 `step`（freestanding func，`list<u8> -> result<list<u8>, string>`）；`wasi_off=true`。
- 声明的 custom section：`present=true`、`canonical=true`、`section_count=1`、`embedded_surface_match=true`、`expected_surface_match=true`、`coordinates_agree=true`、`binding.source=embedded+expected`。
- surface digest：`b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`（与 preflight 相同）。
- component 1112 bytes ≤ 65,536；初始 linear memory 34 pages = 2,228,224 bytes ≤ 16 MiB；table elements 0；无 WASI/import。
- 注意：`wasm-tools print` 的 import 行为空，且 resolver 独立确认 `import_count=0`。

---

## 4. 两轮独立 clean build 与一致性

- `runs/clean-1` 与 `runs/clean-2` 各自创建独立 run 目录、独立 build 目录、独立 `tmp` 与独立 disposable PostgreSQL cluster；未复用上一轮产物。
- `compare.json`：**GO 41/41**；`component_sha256_equal=true`、`artifact_digest_equal=true`、`cwasm_sha256_equal=true`。
- 两轮 component/core/embedded/wrapped/declaration/cwasm 的字节数与 SHA-256 全部相同（见 §3）。
- 两轮 admission/approval/build/attestation ID、CAS digest、receipt 总数一致（ID 为确定性 uuid5，见 §5）。
- 两轮实际 G5 `execute_step` 输出均为 37 bytes / `b3b1f52e…`。

---

## 5. G5 执行

环境：disposable PostgreSQL **18.4**（`server_version_num=180004`），安装 `pgagent_wasm` extension（version `1.0.0`，smoke 通过），加载 migration profile `g5h`。

| 项 | 值 |
|---|---|
| applied steps | `[1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18]` |
| logical_artifact_id | `9f9015b3-4c90-5620-99c4-e57b90a85a23` |
| admission_id | `b8631100-af3b-5435-997d-b69e975360ae` |
| approval_id | `9cb74429-c0a9-5ff4-9ee0-dd50f3086e53`（grant_seq=1，state=active） |
| build_id | `dbd4e3bb-5608-516e-bd39-dff924f587b4`（sealed） |
| attestation_id | `5099bb25-f591-59fe-aed2-aecc2f1e85bf`（builder `builder.c17-harness.v1`） |
| component digest | `7849c3170ce4b6b9cda4db4e1b70007f3822fabe22ce227dc52305db9036bfc3` |
| cwasm digest | `db680349c11005ab0de2e6182a339b118517a9a0dc45db2523220bddfe74ac20` |
| CAS | component `cas/78/7849c317…`；cwasm `cas/db/db680349…`（每轮各自 CAS 根） |
| receipts | clean-1：`308ee66f-dcb4-411f-be3c-a1c0d850f722`、`b0a3db51-3cc2-4b1b-8cb4-9523daebfdbc`；clean-2：`3029c0cb-fa89-4f6a-a5aa-4217b5fafb2d`、`774ca0fc-e8e1-402d-9420-b7a5730a860b` |
| receipt total | 2 / run |
| approval/request 边界 | approvals before=after=1；`v29_cordis.requests` before=after=0 |

`pgagent_wasm.execute_step(bytea)` 实测向量（两轮均相同）：

| label | input bytes | step_execution_id（clean-1 / clean-2） | outcome | output len | output SHA-256 |
|---|---:|---|---|---:|---|
| `harness-fixed-response` | 24（`v29-h2a-h03b-c17-request`） | `308ee66f-…` / `3029c0cb-…` | ok | 37 | `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6` |
| `harness-empty-input` | 0 | `b0a3db51-…` / `774ca0fc-…` | ok | 37 | `b3b1f52e93e3d8dada2ccfeaec46734ec442b76580df73bbc117c859197f06c6` |

- 两向量输出 hex 均为 `a3617601666f75747075744a6861726e6573732d6f6b6b646973706f736974696f6e626f6b`。
- receipt 断言全部通过：outcome `ok`、approval/build/attestation 匹配、input/output commitment 与 SHA-256 匹配、fuel_consumed=16,849 ≤ fuel_limit=1,000,000,000、budget 各字段不超过 ceiling。
- guest 忽略输入，固定返回相同 37 字节；空输入与非空输入结果一致。
- 未调用真实 provider，未进行 Rust/MoonBit parity。

---

## 6. 清理与写域

- 每轮 cluster 在 `finally` 中 destroy，cleanup proof 为 `destroyed=true / pg_ctl_returncode=0 / postmaster_pid_absent=true / root_removed=true / socket_removed=true`，`cleanup_ok=true`。
- 未修改 `v29/wasm/**`、`v29/runtime/**`、SQL、migrations、HC/HA/HM/HL、计划；`git status --short -- v29/wasm v29/tests v29/.scratch/g5-executor-wp1/package v29/migrations.py v26 uv.lock` 为空，`git diff --stat HEAD -- <同路径>` 为空。
- 未 commit/push。
- 除本 lane 与报告外，`resolver_pin` 在首次解析时把其标准 ignored 构建缓存落到 `v29/.scratch/g5-resolver-pin/gate-build/target/release/v29-dig-surface-resolver`（SHA-256 `d8e1fdac…`）；最终运行通过 `V29_G5_RESOLVER` 指向本 lane 内的 `c17/bin/v29-dig-surface-resolver`，不依赖该缓存。无 tracked 文件变化。

---

## 7. 过程偏差 / 失败点

- **最终 G5 安装与运行无失败点。**
- 首轮 driver 在 `verify` 阶段因错误读取 `pre["inputs"]["pinned_resolver"]` 抛出 `KeyError: 'pinned_resolver'`；该轮 G5 执行本身已 `status=pass`、`cleanup_ok=true`。修正 key 路径后重新执行 `clean-1`/`clean-2`。原始轮归档在 `runs/attempt-1-driver-keyerror/`，不计入最终 `compare.json`。
- 未出现 G5 安装失败、extension 加载失败、cwasm deserialize 失败或 `execute_step` 拒绝。

---

## 8. 证据索引

| 证据 | 路径 |
|---|---|
| Driver | `v29/.scratch/h2a-harness-guests/c17/run.py` |
| Guest 源 | `v29/.scratch/h2a-harness-guests/c17/guest/harness_guest.c` |
| 两轮 preflight | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/preflight.json` |
| 两轮 artifacts provenance | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/artifacts.json` |
| 两轮 build | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/build.json` |
| 两轮静态检查 | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/component-checks.json` |
| 两轮 precompile | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/precompile.json` |
| 两轮 G5 evidence | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/g5-evidence.json` |
| 两轮 summary | `v29/.scratch/h2a-harness-guests/c17/runs/clean-{1,2}/summary.json` |
| 两轮比较 | `v29/.scratch/h2a-harness-guests/c17/compare.json` |
| 首轮 driver 失败归档 | `v29/.scratch/h2a-harness-guests/c17/runs/attempt-1-driver-keyerror/` |

**本报告只声明 C17 单语实施证据；不声明 H2a 总验收、Rust/MoonBit parity 或任何 gate PASS。**
