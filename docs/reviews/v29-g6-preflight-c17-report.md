# V29 G6 preflight C17 报告（G6-P0-C）

**日期：** 2026-12-26  
**任务：** G6-P0-C — C17 guest preflight  
**任务书：** `docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md` §1 与 G6-P0-C 任务卡  
**写集：** `v29/.scratch/g6-preflight/c17/**`、`docs/reviews/v29-g6-preflight-c17-report.md`  
**Verdict：** **GO**（C17 guest preflight；G6-P0-E golden 补跑 15/16，1 例受 G5 envelope 限制，见 §7）

---

## 0. 结论摘要

C17 guest 从源码构建成功，产出真实 zero-import core component
`pgagent:fiber-core@1.0.0#fiber`，实现 `preflight-step-v1`：
`step(input) = Ok(input || b":g6")`。component 大小 **1,194 bytes**，
SHA-256 / `artifact_digest` **`28f6cf56a5f72eb531744920e51cd366e3a048a86802d397ba3bab07fb1569d6`**，
G5 resolved surface digest 与冻结的 expected surface
**`b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`** 一致，
`import_count = 0`，WASI off，embedded `pgagent:component` declaration 唯一且 canonical。

两轮最终独立 clean build（`clean-3`、`clean-4`）均通过全部 44 项检查（GO），
component bytes / `artifact_digest` / cwasm digest / admission ID / approval ID /
build ID / attestation ID / 各向量输出与 fuel 全部一致；两轮比较 28/28 通过（GO）。
更早的 `clean-1` / `clean-2` 也是 GO 且产物 digest 完全相同，保留作附加证据；
它们之后只修正了 depth probe 的 receipt 计数字段（见 §3.5），因此最终两轮以
`clean-3` / `clean-4` 为准。真实 G5 路径（admission → approval →
build/attestation → CAS → 公开 `execute_step` → receipt）在 disposable
PostgreSQL 18.4 scratch 上跑通，G5 资源上限全部满足，scratch cleanup proof 完整。

G6-P0-E golden corpus 落地后已补跑：16 个 golden case 中 **15 个**通过真实 G5
路径，**1 个**（`GOLD-BOUNDARY-1048573-01`，input 1,048,573）因 G5 CBOR envelope
1 MiB 总限制在 guest 前被拒绝；E golden 补跑为 INCONCLUSIVE（见 §7），但
C17 preflight 本身（构建、zero-import、G5 路径、两轮 clean build、资源上限）
仍为 **GO**。

---

## 1. 基线 HEAD 与工作区状态

| 项 | 值 |
|---|---|
| 任务书页眉基线 | `2e1b2da1` |
| 共享 `_shared/baseline.json` 的 `source_head` | `3b81981520a0caef444114a231864ca18797c013` |
| 本 lane 开始时实际 `git rev-parse HEAD` | `3b81981520a0caef444114a231864ca18797c013` |
| 最终 clean runs 实际 HEAD | `d8348ead009755a6846e793f8f506ab2717720f9`（`v29: research WASI 0.3 multilingual plugin harness`） |

**HEAD 漂移说明：** lane 开始后，并行工作（非本 lane）在 19:13–19:14 左右
新增/amend 了 `d8348ead` 提交。该提交不在本 lane 写集内，也没有修改本 lane 的
受保护路径。`clean-1`、`clean-2`、`clean-3`、`clean-4` 的 `preflight.json` 记录的
实际 HEAD 均为 `d8348ead009755a6846e793f8f506ab2717720f9`，四次运行一致。
本 lane 未 commit、未 push。

保护路径检查（`clean-1`–`clean-4` 的 `preflight.json`）：

```text
git status --short -- <protected paths>   -> 空
git diff --stat HEAD -- <protected paths> -> 空
```

受保护路径包括 `v29/wasm`、`v29/tests`、W1 lane、G5 package、
`_shared/`、其他 G6 lane、`v29/migrations.py`、`v26`、`uv.lock`。

---

## 2. 工具链与 integrity

### 2.1 工具链

| 项 | 路径 | 版本 | SHA-256 |
|---|---|---|---|
| C compiler | `/opt/homebrew/opt/llvm/bin/clang` | Homebrew clang **23.1.6** | `868307cf1f26e59a9c18a278a71fb43d4704fc157b982f30345958baa4a43f78` |
| wasm target | `clang --target=wasm32` | `wasm32` | — |
| linker | `/opt/homebrew/bin/wasm-ld` | Homebrew LLD **23.1.6** | `18f2dbb319bd35c0f70455b2fff80a492a9a47d3159a286464537dc34d3d50fa` |
| wasm-tools | `/opt/homebrew/bin/wasm-tools` | **1.263.0** | `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| PostgreSQL | disposable scratch | **18.4**（server_version_num `180004`） | — |
| Rust (G5 host) | `/Users/wxl/.rustup/toolchains/1.99.1-aarch64-apple-darwin` | `rustc 1.99.1 (58cf8f9c3 2026-10-13)` / `cargo 1.99.1 (5f94df478 2026-08-27)` | — |
| cargo-pgrx | `/Users/wxl/.cargo/bin/cargo-pgrx` | 输出 `cargo 0.20.1` | — |
| Python | `uv run --frozen python` | Python 3.12.11 | — |
| G5 host | Wasmtime **44.0.0**，pgrx 0.20.1 | runtime manifest `engine_fingerprint` `36389dc8...`，`compiler_options_digest` `2cef3cf6...` | — |

工具链命令全部退出码 0：`clang --version`、`clang --target=wasm32
-print-target-triple`、`wasm-ld --version`、`wasm-tools --version`、
`pg_config --version`、`rustc +1.99.1 --version`、`cargo +1.99.1 --version`、
`cargo-pgrx --version`、`python --version`。

### 2.2 构建输入 integrity

| 输入 | Bytes | SHA-256 |
|---|---:|---|
| `guest/preflight_guest.c` | 2,169 | `0ecd6f2433f159a323b4d1acd0ac0f335c19fd7ecdde46948abb3fb41c6fc657` |
| core WIT `expected.wit` | 117 | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| `contract.json` | 639 | `fa9624e702404e3dda2e613ec8ec5f6029f1b7c5769a70277d4a6e7e2cbaf048` |
| `runtime_manifest.json` | 1,008 | `8867317ae937cf4101e380ff234476d7fad66a59755bb8b991a57ab66d3218ea` |
| `resolver_manifest.json` | 7,149 | `d52594aa63828f339033c73710e9cb6ac0bdf202992b3cb47520f16285664ff9` |
| pinned resolver binary | 2,610,848 | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` |
| G5 runtime.rs（cwasm helper 使用） | 2,722 | `01e739e50a7f378f60e08543738e1488ec5836fc3900fd9a3ca659f1c2550144` |
| G5 host library（WP4） | 13,347,632 | `08e4568562476e5fdc00262eb7e83f3f8a8a12cba9318acfb38c6f7143e88fec` |
| G5 cwasm helper（WP4） | 12,531,312 | `9929c226a84be7f290c4c6fcd95bb7fe876fe35340c1223fd10c5d6fd6b50626` |
| G5 package install SQL | 758 | `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`（与 pinned digest 一致） |
| G5 package control | 215 | `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` |
| G5 package library（未被覆盖） | 13,347,632 | `c1c36d611ecc97771dc423d94c916290e08dcd2a6facb0587bfa0bfd24a2d0ee` |

`preflight.json` 检查 `g5_host_library_fresh = true`、`g5_cwasm_helper_fresh = true`
（host library/helper 的 mtime 晚于当前 G5 source / runtime.rs）。G5 host
library 与 cwasm helper 是 **只读复用** 的 G5 WP4 构建产物，未在本 lane 重编译；
它们被记录为 G5 host 输入，不是 C17 guest 的“从源码构建”声明的一部分。
G5 package library 在每个 run 结束时复核未变化（`package_library_unchanged = true`）。

**未复用旧 W1 组件：** W1 S4 的 `fiber-core.component.wasm` SHA-256 为
`0cc5db976d804caca762e4d61f810a7aa97b64d6a9b02669cd33212b94e82bed`
（不含 `pgagent:component` declaration）；本 lane 每次 run 都从
`guest/preflight_guest.c` 重新编译，最终 component SHA-256 为
`28f6cf56...`，且由 `build.json` 中的 clang/embed/new 命令链直接产生。

### 2.3 环境变量与 flags

构建/包装命令使用最小化、无 provider key 的环境：

```text
PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin
HOME=<user home>
TMPDIR=<run-dir>/tmp
LC_ALL=C
LANG=C
TZ=UTC
```

Guest 编译 flags（与 W1 S4 配方一致）：

```sh
/opt/homebrew/opt/llvm/bin/clang \
  --target=wasm32 -O2 -nostdlib -fno-builtin \
  -Wl,--no-entry -Wl,--export-memory \
  -Wl,--export=cabi_realloc -Wl,--export=step \
  guest/preflight_guest.c -o preflight.core.wasm
```

`wasm-tools` 用法：

```sh
wasm-tools validate preflight.core.wasm
wasm-tools component embed <WIT> --world fiber preflight.core.wasm -o preflight.embedded.wasm
wasm-tools component new preflight.embedded.wasm -o preflight.wrapped.wasm
wasm-tools validate preflight.wrapped.wasm
wasm-tools component targets <WIT> --world fiber preflight.wrapped.wasm
wasm-tools component wit preflight.wrapped.wasm
# append exactly one canonical pgagent:component custom section
wasm-tools validate preflight.component.wasm
wasm-tools component targets <WIT> --world fiber preflight.component.wasm
wasm-tools component wit preflight.component.wasm
wasm-tools print preflight.component.wasm
```

不使用 `--adapt`、不使用 WASI adapter、不使用 `--reject-legacy-names`。
`--reject-legacy-names` 对 clang 默认核心导出名（`step` / `cabi_realloc` /
`memory`）会失败：`failed to find export of function step`。默认 `component
new` 产生的 component 被 G5 admission/resolver/executor 接受（见 §4、§5）。
G5 的 synthetic test 使用 `cm32p2||step` 命名，本 C17 配方走 legacy-name
路径；是否在 G6 强制 standard32 命名需要单独拍板（见 §9）。

---

## 3. 最小构建合同与两轮 clean build

### 3.1 构建产物

| 产物 | Bytes | SHA-256 |
|---|---:|---|
| `preflight.core.wasm`（clang 输出） | 667 | `536eaf1cf19cfd4276bc5ff84807f559b631d902102e4c9df46dd9661d973e26` |
| `preflight.embedded.wasm`（component embed） | 855 | `f74bf610085f5fae4d8185032efda81928c7271842f9225762ebd38a35feacbe` |
| `preflight.wrapped.wasm`（component new） | 937 | `c8a9931db735c484777492c8ce2a5bba3c34c842e7d6a859e97b47e45b5428b5` |
| **`preflight.component.wasm`（最终 artifact）** | **1,194** | **`28f6cf56a5f72eb531744920e51cd366e3a048a86802d397ba3bab07fb1569d6`** |
| `preflight.cwasm`（G5 helper 预编译） | 51,160 | `4b6d3a0017a2eaa407c86203c5a1384f008077d656854e59d8b7c6e1a6edfb95` |

### 3.2 构建命令与退出码

`clean-3` / `clean-4` 的 `build.json` 记录以下命令全部 `exit_code = 0`：

| Step | Command（摘要） | Exit |
|---|---|---:|
| clang-core | `clang --target=wasm32 -O2 -nostdlib -fno-builtin -Wl,--no-entry -Wl,--export-memory -Wl,--export=cabi_realloc -Wl,--export=step guest/preflight_guest.c -o .../preflight.core.wasm` | 0 |
| validate-core | `wasm-tools validate .../preflight.core.wasm` | 0 |
| component-embed | `wasm-tools component embed <WIT> --world fiber .../preflight.core.wasm -o .../preflight.embedded.wasm` | 0 |
| component-new | `wasm-tools component new .../preflight.embedded.wasm -o .../preflight.wrapped.wasm` | 0 |
| validate-wrapped | `wasm-tools validate .../preflight.wrapped.wasm` | 0 |
| component-targets-wrapped | `wasm-tools component targets <WIT> --world fiber .../preflight.wrapped.wasm` | 0 |
| component-wit-wrapped | `wasm-tools component wit .../preflight.wrapped.wasm` | 0 |
| validate-component | `wasm-tools validate .../preflight.component.wasm` | 0 |
| component-targets-component | `wasm-tools component targets <WIT> --world fiber .../preflight.component.wasm` | 0 |
| component-wit-component | `wasm-tools component wit .../preflight.component.wasm` | 0 |
| print-component | `wasm-tools print .../preflight.component.wasm` | 0 |
| cwasm precompile | `wp4_cwasm .../preflight.component.wasm .../preflight.cwasm` | 0 |

### 3.3 `pgagent:component` declaration

`wasm-tools component embed/new` 之后，由
`v29.wasm.pgagent_wasm.admission.append_custom_section` 追加唯一一个
`pgagent:component` custom section。declaration 为 236 bytes canonical JSON：

```json
{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}
```

SHA-256：
`f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c`。

### 3.4 Freestanding wasm 关键发现（必须写入正式构建合同）

第一次构建 probe 中，普通 `static u8 heap[]` 只被 C 代码写入、没有 C 代码读取，
LLVM 在 freestanding wasm 下把整个 heap 和输出 copy 当作 dead store 消除：
heap symbol 消失，module 仍可 validate/wrap，但 `step` 返回的内存没有输出字节。
本 lane 的修复是：

- `static volatile u8 heap[HEAP_CAP]`；
- `step` 对 source/destination 使用 `volatile` 访问；
- `cabi_realloc` 返回绝对指针 `heap + p`（不是 offset）；
- `HEAP_CAP = 2 * 1024 * 1024 + 4096`，支持 1 MiB 输入 + 3 字节后缀，
  initial memory 为 34 pages（2,228,224 bytes）。

正式 G6 C17 pipeline 必须保留一个非空输出 roundtrip 测试；否则死存储消除
可能让“构建成功”掩盖“输出未写入”。

### 3.5 两轮独立 clean build 结果

| Run | 目的 | Driver exit | Verdict | Checks | Component bytes | Component SHA-256 | artifact_digest | cwasm SHA-256 | Admission ID | Receipts |
|---|---|---:|---|---:|---:|---|---|---|---|---:|
| `run-1` | 失败开发 run（保留） | 1 | — | — | 1,194 | `28f6cf56...` | `28f6cf56...` | `4b6d3a00...` | `3936594e...` | — |
| `dev-1` | GO 开发 run（保留） | 0 | GO | 44/44 | 1,194 | `28f6cf56...` | `28f6cf56...` | `4b6d3a00...` | `3936594e...` | 8 |
| `clean-1` | 先前 clean build（保留） | 0 | GO | 44/44 | 1,194 | `28f6cf56...` | `28f6cf56...` | `4b6d3a00...` | `3936594e...` | 8 |
| `clean-2` | 先前 clean build（保留） | 0 | GO | 44/44 | 1,194 | `28f6cf56...` | `28f6cf56...` | `4b6d3a00...` | `3936594e...` | 8 |
| **`clean-3`** | **最终 clean build #1** | **0** | **GO** | **44/44** | **1,194** | **`28f6cf56...`** | **`28f6cf56...`** | **`4b6d3a00...`** | **`3936594e...`** | **8** |
| **`clean-4`** | **最终 clean build #2** | **0** | **GO** | **44/44** | **1,194** | **`28f6cf56...`** | **`28f6cf56...`** | **`4b6d3a00...`** | **`3936594e...`** | **8** |

`run-1` 失败原因：1 MiB 输入向量（`b"A" * (1048576 - 3)`）使 G5 CBOR envelope
总长度超过 1 MiB；`execute_step` 按设计把 `malformed_envelope` 掩码为
`executor_unwired`。这是 G5 envelope 的 1 MiB 总字节限制，不是 C17 guest
语义失败。`run-1` 保留，不作为最终证据。修正后的 boundary probe 见 §5.3。

**Receipt 计数字段修正说明：** `clean-1` / `clean-2` 的
`g5-evidence.json` 中，depth probe 的 `receipts_before` 复用了 exact-memory
调用之前的 `exact_before=7`，而实际 DB count 在 depth probe 前后都是 8
（depth=2 不写 receipt）。功能结果和 `receipt_total=8` 正确，只是该记录字段
有歧义。harness 已改为在 depth probe 前后重新读取 receipt count；
`clean-3` / `clean-4` 记录为 `8 -> 8`，作为最终两轮 clean build。

`clean-3` / `clean-4` 的完整命令：

```sh
uv run --frozen python v29/.scratch/g6-preflight/c17/run.py run --run-id clean-3   # exit 0
uv run --frozen python v29/.scratch/g6-preflight/c17/run.py run --run-id clean-4   # exit 0
uv run --frozen python v29/.scratch/g6-preflight/c17/run.py compare --runs clean-3 clean-4  # exit 0
```

### 3.6 两轮比较

`v29/.scratch/g6-preflight/c17/compare.json`：**GO，28/28 checks pass**。

相等项包括：

- component bytes（1194 = 1194）、component SHA-256、`artifact_digest`；
- core / embedded / wrapped / declaration SHA-256；
- surface digest、admission ID、approval ID、build ID、attestation ID；
- cwasm SHA-256；
- 6 个 execute_step 向量的输出/outcome 与 fuel；
- receipt total（8）与最大 fuel（10,745,292）；
- preflight HEAD（两次均为 `d8348ead...`）。

---

## 4. Component / G5 admission surface 证据

`component-checks.json` 与 `resolver` 输出（`clean-3` / `clean-4` 相同）：

| 项 | 值 |
|---|---|
| artifact bytes | 1,194 |
| artifact_digest | `28f6cf56a5f72eb531744920e51cd366e3a048a86802d397ba3bab07fb1569d6` |
| ABI coordinate | `pgagent:fiber-core@1.0.0#fiber` |
| resolved surface digest | `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`（= expected） |
| resolver status | `ok` |
| import_count | **0** |
| exports | `step`（`kind=func`），无其它 export |
| embedded declaration | present=true, canonical=true, section_count=1, section_name=`pgagent:component` |
| embedded_surface_match | true |
| expected_surface_match | true |
| coordinates_agree | true |
| binding.source | `embedded+expected` |
| binding_note | `embedded declaration and expected contract agree` |
| canonical payload | 182 bytes，SHA-256 `6f98b7404a875509c79b35393cd8211d6eb7dddf8db74b0ae11f9944bc05b7a4` |
| `wasm-tools validate` | exit 0（core / wrapped / final component） |
| `wasm-tools component targets` | exit 0（wrapped / final component） |
| `wasm-tools component wit` | 仅 `export step: func(input: list<u8>) -> result<list<u8>, string>`，无 import |
| `wasm-tools print` 中 `(import` | 无 |
| WASI string (`wasi:`) | 不存在 |

Admission section digests：

| Section | SHA-256 |
|---|---|
| `capabilities` | `71222b17c9d7c1ba8b572b189dfd098a428883370f5b0eeeec0b6c6cb5edcc05` |
| `exports` | `fc525ab56b6d91ca051d7e5054516a12750bd4f470f3c97dc01ebfb468e10a9c` |
| `imports` | `ba55afd2af153480f2dfecace19783ed2bb7396b9ae8d24d08be93698ce8a409` |
| `pgagent_component` | `4d46c3babbfe6e6f67a127ed042f43d6464aa2ff669a6ff0071d3524647ef2bd` |

admission context digest：
`3fdd25bf1a224773603176c93c6ed80693a3fe5a6b6bcc6150a8ff08988b0700`（与 G5 pin 一致）。

---

## 5. 真实 G5 路径证据

### 5.1 G5 环境与 trust chain 输入

`clean-3` / `clean-4` 各自创建独立 disposable PostgreSQL 18.4 scratch cluster
（`runs/<run>/pg-scratch/`），server version：
`PostgreSQL 18.4 on aarch64-apple-darwin25.6.0 ... 180004`。

| 项 | 值 |
|---|---|
| applied G5 steps | `[1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]` |
| extension smoke | `pgagent_wasm 1.0.0`（`_assert_g5_executor_extension_loaded` 通过） |
| contract register | `disposition=committed` |
| admission | `disposition=committed`，admission_id `3936594e-a9c5-518b-a6ac-cbda8a260f31` |
| approval | `disposition=committed`，approval_id `d11f3d7a-50ac-551f-8fbb-107542cb93ad`，grant_seq=1 |
| artifact row | logical `aad153f8-3f99-5279-b2b4-bfc4ed2f3776`；admission `3936594e...`；artifact_digest `28f6cf56...`；abi `pgagent:fiber-core@1.0.0#fiber`；world `fiber`；language `c17`；policy `abab...`；version `v1`；cas_digest `28f6cf56...` |
| build row | build_id `abc79064-ef7a-541d-b2b6-6e9ebac664ae`；engine_fingerprint `36389dc81e7130f04b67baee5af0e83d62a995d524347f9c468727ee33c1f602`；compiler_options_digest `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`；cwasm_digest `4b6d3a00...`；build_status `sealed` |
| attestation row | attestation_id `9486f548-a035-5d31-8a65-f6300563e58c`；build_id `abc79064...`；cwasm_digest `4b6d3a00...`；approval_id `d11f3d7a...`；builder `builder.c17-preflight.v1`；evidence_digest `cf2e8014...` |

> build/attestation 行按 G5 WP4/WP5 gate harness 的同一方式写入
> `pgagent_wasm.artifact_build` / `artifact_build_attestation`（G5 当前没有独立
> builder SQL API）；admission 与 approval 走真实 G5 SQL 函数
> `pgagent_wasm.artifact_admit` / `v29_cordis.wasm_artifact_approve_for_execution`。

| CAS | component 位于 `<run>/cas/28/28f6cf56...`；cwasm 位于 `<run>/cas/4b/4b6d3a00...` |
| selected host library | `08e45685...`（覆盖 scratch 中的 staged package library；package library 本身保持 `c1c36d61...` 不变） |
| package library unchanged | true |

### 5.2 公开 `execute_step` 向量与 receipt

入口：`pgagent_wasm.execute_step(bytea)`，executor login（`v29_wasm_executor`
组成员），budget 为 G5 上限（depth=1、fuel=1,000,000,000、memory=16 MiB、
table=1,024、input/output=1 MiB）。所有响应均为 canonical JSON。

| Label | Input bytes | Output bytes | Outcome | fuel_consumed | 证据 |
|---|---:|---:|---|---:|---|
| `empty` | 0 | 3 | ok | 93 | `:g6` |
| `preflight-step-v1` | 17 | 20 | ok | 299 | `preflight-step-v1:g6` |
| `raw-bytes` | 4 | 7 | ok | 149 | `000102ff3a6736`（`\x00\x01\x02\xff:g6`） |
| `suffix-idempotent` | 3 | 6 | ok | 162 | `:g6:g6` |
| `max-envelope-input` | 1,048,309 | 1,048,312 | ok | 10,745,292 | CBOR envelope 恰好 1 MiB；输出仍 ≤ 1 MiB |
| `output-over-limit` | 4 | — | denied | 149 | output budget=6，guest 输出 7；`reason_code=output_too_large`；无 output_b64；receipt output_commitment=sha256(empty) |

每条 success/denied receipt 均验证：

- `outcome` = `ok` / `denied`；
- `approval_id` = `d11f3d7a...`，`build_id` = `abc79064...`，
  `attestation_id` = `9486f548...`，`abi_coordinate` = `pgagent:fiber-core@1.0.0#fiber`；
- `input_commitment = sha256(input)`，`output_commitment = sha256(output)`
  （denied 时为 sha256(empty)）；
- `fuel_limit = 1,000,000,000`，`fuel_consumed ≤ fuel_limit`；
- `budget` 字段与 envelope 一致，且各项不超过 G5 ceiling。

额外 resource/limit probes：

| Probe | 结果 |
|---|---|
| exact memory success | memory budget = `2,228,224`（= guest 34 pages），table_elements=0；公开 `execute_step` 成功，输出 `memory-exact:g6`，fuel 231，写 ok receipt |
| memory one byte less | memory budget = `2,228,223`；`_execute_step_native` 返回 `entered=0`, `reason_code=memory_exceeded`, `outcome=trap`；写 trap receipt（receipts 7→8） |
| depth=2 | 公开 `execute_step` 返回 `executor_unwired`（掩码）；`_execute_step_native` 返回 `entered=0`, `reason_code=depth_exceeded`；无 receipt（receipts 8→8） |
| envelope over limit | input=1,048,310，envelope 长度 1 MiB+1；公开 `execute_step` 返回 `executor_unwired`；native 返回 `entered=0`, `reason_code=malformed_envelope`；无 receipt（receipts 6→6） |
| approval state | `active`；执行前后 approval 行数不变；`v29_cordis.requests` 行数不变 |

`receipt_total = 8` 的组成：5 个 success 向量 + 1 个 denied 向量 + 1 个 exact-memory
success + 1 个 memory refusal trap receipt。depth / malformed-envelope refusal
不写 receipt。这个区别是 G5 firewall 语义，不是 C17 guest 行为。

### 5.3 关于 G5 envelope 1 MiB 总限制

G5 CBOR envelope 总长度限制为 1 MiB（`cbor.rs` 的 `MAX_INPUT = 1_048_576`），
而 input budget 也是 1 MiB。对本次 identity 形状（UUID 字段 + budget map），
最大可交付 input 为 **1,048,309 bytes**；1,048,310 bytes 的 envelope 会触发
`malformed_envelope`。因此：

- 成功路径覆盖到 input 1,048,309 / output 1,048,312；
- `output_too_large` 用 output budget=6 + input 4 bytes 触发，而不是用 1 MiB
  input（后者无法装入 envelope）；
- 没有放宽任何 G5 限制。

### 5.4 清理

每个 run 的 `g5-evidence.json` 记录：

```json
{"destroyed": true, "pg_ctl_returncode": 0, "postmaster_pid_absent": true,
 "root_removed": true, "socket_removed": true}
```

`clean-3` / `clean-4` 均 `cleanup_ok = true`。scratch PG data/install 位于
`runs/<run>/pg-scratch/`，运行后销毁；`/tmp` 下的短 socket 目录也由
`ScratchCluster` 清理。

---

## 6. 资源实测

| 资源 | 实测 | G5 上限 | 结果 |
|---|---:|---:|---|
| component bytes | 1,194 | 65,536 | 满足 |
| guest memory（initial） | 34 pages = 2,228,224 bytes | 16,777,216 bytes | 满足 |
| guest memory max | 未设置（由 G5 limiter 限制） | 16,777,216 bytes | 满足 |
| table elements | 0（无 table） | 1,024 | 满足 |
| fuel consumed（最大，max-envelope-input） | 10,745,292 | 1,000,000,000 | 满足 |
| fuel limit（receipt） | 1,000,000,000 | 1,000,000,000 | 满足 |
| input（最大成功） | 1,048,309 | 1,048,576 | 满足 |
| output（最大成功） | 1,048,312 | 1,048,576 | 满足 |
| depth | 1 | 1 | 满足；depth=2 被拒绝 |
| exact memory budget | 2,228,224 成功；2,228,223 拒绝 | — | 已实测 |
| CBOR envelope total | 1,048,576 | G5 envelope 限制 | max input 1,048,309；1,048,310 `malformed_envelope` |

> 说明：component 的 `memory_pages=34` 来自 core module 的 `(memory 34)`；
> 没有 max 页数，增长由 G5 `GuestLimiter` 的 memory budget 限制。
> 没有 table declaration；`table_elements=0`。

---

## 7. G6-P0-E golden / ABI-negative corpus 补跑

最终 clean build 完成后，G6-P0-E corpus 已落地：
`v29/.scratch/g6-preflight/vectors/manifest.json`、`golden.json`、
`abi-negative.json`、`validation.json`。本 lane 只读读取，并用最终 C17
component（`28f6cf56...`，`clean-3` / `clean-4` 同一 artifact）通过真实 G5
路径补跑 golden corpus：脚本 `run_golden.py`，run dir `runs/e-golden-1/`。

### 7.1 Golden corpus

| 项 | 结果 |
|---|---|
| corpus_id | `v29-g6-preflight-vectors-v1` |
| manifest / golden / abi-negative SHA-256 | 已按 manifest 复核 |
| golden cases | 16 |
| 通过公开 `execute_step` | **15** |
| 被 G5 envelope 在 guest 前拒绝 | **1**：`GOLD-BOUNDARY-1048573-01` |
| blocked 输入 / envelope | 1,048,573 bytes / 1,048,840 bytes（> 1,048,576） |
| blocked 响应 | public `executor_unwired`；native `malformed_envelope`, entered 0；无 receipt |
| 通过用例覆盖 | empty、single NUL/FF、ASCII hello/control/suffix、binary mixed/invalid UTF-8、boundary 255/256/4096/65535/65536、repeat ASCII/binary（各 3 runs，`run_digests` 一致） |
| 通过用例最大 input / output | 65,536 / 65,539 bytes |
| 通过用例最大 fuel | 671,872 |
| receipts | 19（2 个 repeat case × 3 + 13 个单次 case） |
| cleanup | `cleanup_ok = true`（destroyed / pg_ctl 0 / pid absent / root removed / socket removed） |

Golden 补跑结论：**INCONCLUSIVE**（完整 16-case corpus 中有 1 个 case 无法在当前
G5 CBOR envelope 下交付）。这不是 C17 guest 构建/执行失败：该 case 在到达 guest
之前就被 `malformed_envelope` 拒绝。C17 preflight 本身的 verdict 仍是 **GO**
（§0 的 C17 合同与 G5 路径全部满足）；envelope gap 是 G5/G6 边界决策项。

> 交叉引用：G6-P0-E 报告 §3 已预判 1,048,573-byte case 可能受 G5 public
> `execute_step` 的 1 MiB CBOR envelope 限制，需要 direct component harness 或
> G6 envelope decision。本 lane 的 live G5 结果确认了该限制。E 报告同时记录其
> lane 未做 live G5 执行；本 lane 补跑了 golden 正例（15/16），ABI-negative 的
> 11 个 `runtime_unverified` 仍未执行。

### 7.2 ABI-negative corpus

- 54 cases + 2 controls；E 的 `validation.json`：**1129/1129 checks pass**；
  status counts：35 `verified_rejected`、7 `verified_rejected_by_resolver_only`、
  11 `runtime_unverified`、1 `g5_gap`。
- 1 个 G5 gap：`NEG-STRING-ENCODING-UTF16-01`（G5 resolver 接受 UTF-16
  canonical string-encoding component 且 surface digest 与 UTF-8 expected
  contract 相同；G6 需要绑定 canonical UTF-8 encoding 或拒绝非 UTF-8 encoding）。
- ABI-negative cases 是 G5 admission/resolver 的负向 artifact（identity、
  declaration、imports、signature、return area、resource ceilings 等），不是
  C17 guest 语义。本 lane 读取并记录了 E 的 validation 摘要，**没有**把
  negative artifact 当作 C17 guest 来执行；11 个 `runtime_unverified` 需要
  live G5/E executor harness 或 G6 正式 gate 补跑。
- C17 guest 本身不是 ABI-negative artifact；上述 15/16 golden 是 C17 语义
  与 E golden 的交叉验证。

---

## 8. 剩余阻塞 / 风险

1. **G6-P0-E golden `GOLD-BOUNDARY-1048573-01` 被 G5 envelope 阻塞。**
   输入 1,048,573 bytes，G5 CBOR envelope 总长 1,048,840 > 1,048,576；
   15/16 golden 通过。若要 16/16，需要 G5 envelope 限制决策或 E corpus 调整，
   不能通过放宽 C17 guest 解决。ABI-negative 另有 1 个 G5 gap
   （`NEG-STRING-ENCODING-UTF16-01`）与 11 个 `runtime_unverified`。
2. **命名合同未定。** clang 输出 legacy core export names（`step` /
   `cabi_realloc` / `memory`）；`component new --reject-legacy-names` 会失败。
   当前 G5 admission/resolver/executor 接受默认 legacy 输出；如果 G6 要强制
   standard32 命名，需要显式 rename/export 步骤并重新验证。
3. **G5 host 未在本 lane 重编译。** G5 host library 与 cwasm helper 复用
   WP4 只读产物（已记录 SHA-256 与 source freshness）。正式 pipeline 应通过
   G6-P0-B 的 packaging 结论锁定/重建 host，并记录 digest。
4. **G5 envelope 1 MiB 总限制 vs input 1 MiB ceiling。** 对本次 identity
   形状，最大可交付 input 为 1,048,309；E golden 的 max_safe_io_boundary
   case（1,048,573）被 envelope 阻塞。若 G6 需要 1 MiB input 的完整
   boundary 测试，需要单独的 G5 envelope 限制决策，不能在 C17 preflight
   里放宽。
5. **`output_too_large` 通过 output budget 触发。** 由于 envelope 限制，未用
   1 MiB input 触发 output 超限；用 output budget=6 + input 4 bytes 验证了
   G5 output ceiling 的真实拒绝和 receipt。
6. **receipt 语义差异。** memory instantiation failure 产生 `outcome=trap`
   receipt（entered=0）；depth / malformed_envelope 是 refusal（无 receipt），
   公开 `execute_step` 会把它们掩码为 `executor_unwired`。G6 pipeline 的
   receipt/期望需按此区分。
7. **C17 guest 是 test-only。** 静态 volatile heap 为 2 MiB+4 KiB；如果 G6
   希望更小的 memory budget，需要调整 guest heap 并重新测量。
8. **G5 production activation 仍未启用。** 本 lane 不写共享 `pgembed`
   prefix，不创建 production target。
9. **C17 成功不外推 Rust / JS/TS。** 其他语言 lane 的结论独立。

---

## 9. 对 G6 C17 正式 pipeline 的建议

1. **工具链锁定**：pin clang 23.1.6、wasm-ld 23.1.6、wasm-tools 1.263.0、
   WIT / contract / resolver manifest / G5 runtime manifest 的 SHA-256；
   构建环境使用无 provider key 的最小 env，记录 `LC_ALL=C` 等。
2. **最小构建配方**：
   - `clang --target=wasm32 -O2 -nostdlib -fno-builtin -Wl,--no-entry
     -Wl,--export-memory -Wl,--export=cabi_realloc -Wl,--export=step`；
   - `wasm-tools validate` → `component embed --world fiber` →
     `component new` → `validate` → `component targets`；
   - 追加唯一 canonical `pgagent:component` declaration（236 bytes，SHA
     `f5b67b6a...`），再 `validate` + `component targets`；
   - 每次构建使用独立 clean 目录；拒绝预生成 wasm；记录全部命令/退出码/digest。
3. **构建期硬 gate**：component ≤ 65,536 bytes；`import_count=0`；WASI off；
   exports 只有 `step`；embedded declaration 唯一/canonical；surface digest
   等于 expected；`component targets` exit 0。
4. **保留 freestanding roundtrip 测试**：非空输出必须实际写入内存；heap 必须
   `volatile` 或等价外部可观察；`cabi_realloc` 返回绝对指针。CI 用
   `step(b"x") == b"x:g6"` 防死存储消除回归。
5. **真实 G5 验收**：contract register → admission → approval →
   build/attestation（engine/compiler digest 对齐 runtime manifest）→ CAS →
   公开 `execute_step` → receipt；验证 receipt 的 approval/build/attestation/
   input/output commitment/fuel/budget，以及无 approval/request 副作用。
6. **资源 ceiling probes**：保留 memory exact / one-less、depth=2、output
   budget < output、envelope-over-limit；不放宽 G5 上限。若需 1 MiB input
   完整覆盖，另行决定 G5 envelope 限制；E golden 的
   `GOLD-BOUNDARY-1048573-01` 当前即被该限制阻塞。
7. **命名决策**：记录当前 legacy-name 路径被 G5 接受；若 G6 要求
   standard32 / `--reject-legacy-names`，增加显式 rename/export 步骤并重新
   生成 section/surface digest。
8. **E corpus 结果**：golden 已补跑，15/16 pass，1 个被 G5 envelope 阻塞；
   ABI-negative 有 1 个 G5 gap（`NEG-STRING-ENCODING-UTF16-01`）与 11 个
   `runtime_unverified`。主代理/架构应决定 envelope 限制与 ABI-negative gap
   的处理；不要把“15/16”写成“16/16”，也不要用放宽 G5 上限来换 16/16。
   不要从 C17 单独外推跨语言 parity。
9. **Host packaging**：通过 G6-P0-B 锁定/重建 G5 host extension 与 cwasm
   helper 的 canonical artifact；正式 pipeline 不应依赖未记录的 scratch
   二进制。

---

## 10. 保护路径与写集

**本 lane 实际写入：**

- `v29/.scratch/g6-preflight/c17/guest/preflight_guest.c`
- `v29/.scratch/g6-preflight/c17/run.py`
- `v29/.scratch/g6-preflight/c17/run_golden.py`
- `v29/.scratch/g6-preflight/c17/README.md`
- `v29/.scratch/g6-preflight/c17/runs/**`（`run-1`、`dev-1`、`clean-1`、`clean-2`、`clean-3`、`clean-4`、`e-golden-1`）
- `v29/.scratch/g6-preflight/c17/runs-*.stdout` / `runs-*.stderr`
- `v29/.scratch/g6-preflight/c17/compare.json`、
  `v29/.scratch/g6-preflight/c17/compare-clean-1-clean-2.json`
- `docs/reviews/v29-g6-preflight-c17-report.md`

**未触碰：**

- `v29/.scratch/g6-preflight/_shared/`
- 其他 G6 lane（`js/`、`packaging/`、`rust/`、`vectors/`）
- tracked 生产文件、`v29/wasm/**`、`v29/tests/**`
- W1 lane `v29/.scratch/g5-spikes/w1-abi/`
- G5 package `v29/.scratch/g5-executor-wp1/package/`
- G0/G5 冻结文件、`v26/**`、`uv.lock`
- shared `pgembed` prefix `/Users/wxl/Projects/pgembed/...`

**未 commit、未 push。** 未调用真实 provider。scratch PostgreSQL 18.4 的
socket 在 `/tmp` 下由 `ScratchCluster` 创建并清理；data/install 位于本 lane
`runs/<run>/pg-scratch/`，cleanup proof 完整。`.scratch/` 本身在 `.gitignore`
内；报告文件是唯一非 scratch 写集。

---

## 11. 证据索引

- 最终 clean build #1：`v29/.scratch/g6-preflight/c17/runs/clean-3/`
  - `preflight.json`、`build.json`、`component-checks.json`、`precompile.json`、
    `g5-evidence.json`、`summary.json`、`logs/`
- 最终 clean build #2：`v29/.scratch/g6-preflight/c17/runs/clean-4/`
- 两轮比较：`v29/.scratch/g6-preflight/c17/compare.json`（`clean-3` vs `clean-4`）
- 先前 clean builds（保留）：`runs/clean-1/`、`runs/clean-2/`；
  先前比较：`compare-clean-1-clean-2.json`
- G6-P0-E golden 补跑：`v29/.scratch/g6-preflight/c17/runs/e-golden-1/golden-results.json`
  - 脚本：`v29/.scratch/g6-preflight/c17/run_golden.py`
  - 只读 corpus：`v29/.scratch/g6-preflight/vectors/{manifest,golden,abi-negative,validation}.json`
- 失败开发 run（保留）：`v29/.scratch/g6-preflight/c17/runs/run-1/failure.json`
- GO 开发 run（保留）：`v29/.scratch/g6-preflight/c17/runs/dev-1/summary.json`
- 构建合同与复现说明：`v29/.scratch/g6-preflight/c17/README.md`
- 本报告：`docs/reviews/v29-g6-preflight-c17-report.md`
