# V29 H5 MoonBit 最终报告

**报告整理日：** 2026-12-27
**实验执行 HEAD：** `a0590a51ccf60d28030191fb95f161c27b612958`
**用户原 baseline：** `5388d70a30b47bdc27a407a7419c0787642d86d2`
**最终技术结论：** **GO**
**G5H 建议：** **保留 MoonBit，作为 S1（小 wasm in-backend）候选语言，与 C17/Rust 共用既有合同、向量与限额**
**本轮落地状态：** **未落地**；未创建 `v29/wasm/languages/moonbit/**`，未 commit/push/signoff，未做 production activation

> **一句话原因：** 在 G5 既有 **fresh Store/Instance** 执行合同和不放宽任何限额的前提下，M1–M8 均有 PASS 机器证据；same-instance `MemoryOutOfBounds` 是真实但合同外的复用限制，必须公开且不得据此宣称复用安全，不能再作为 M4 hard-gate 失败。

---

## 1. 结论、HEAD 漂移与证据口径

### 1.1 三个必须区分的 HEAD，以及整理期间的新漂移

| 提交 | 角色 | 与本报告的关系 |
|---|---|---|
| `5388d70a30b47bdc27a407a7419c0787642d86d2` | 用户指定的原 baseline | H5 计划尚未加入；`runs/t4/repro-verified.json` 记录它到实验 HEAD 的 tracked diff 只有 `docs/plans/v29-h5-moonbit-plan-2026-12-26.md`。 |
| `a0590a51ccf60d28030191fb95f161c27b612958` | **T1–T4 实验执行 HEAD** | 新增 H5 计划；`repro-verified.json` 的 `actual_head` 与 run HEAD 均为它，T4 ABI baseline 也为它。本报告的 M1–M8 技术结论只归于这一执行上下文。 |
| `da64d629c78c8dda5c31a82f06eca342e10b44c4` | 外部并发提交，不是本任务所做 | 创建了本报告的 349 行 NO-GO 版本，并修改 `docs/plans/v29-cordis-harness-plan-2026-12-26.md`、新增 `docs/reviews/v29-g5h-deviation-ledger.md`，把 MoonBit 从 S1 移出。该 NO-GO 采用 same-instance 作为 M4 阻塞的旧口径。 |

整理期间的只读 `git log` 还观察到外部 HEAD 继续前进到 `08e9e5b8`（`v29: add the H5b MoonBit reclamation repair plan`）。它不是实验执行 HEAD，也没有被本报告当作 M1–M8 证据；本任务没有读取其结果来替代 H5 机器证据，更没有修改它。

本报告只在工作区重写 `docs/reviews/v29-h5-moonbit-report.md`。`da64d629` 同时修改的 harness plan 与 deviation ledger **未改、未回退、未提交**；因此当前文档之间存在需要后续明确同步的观点漂移，不能被本报告静默掩盖。本报告给出的是经核对后的 H5 技术结论和 G5H 建议，不是对那两个文档的隐形变更。

### 1.2 原始 NO-GO 与 addendum 的准确关系

1. `runs/t3/status.json` 原始记录确实是 `T3_NO_GO_T4_NOT_ENTERED`、`m4.overall_status=NO_GO`；`runs/t3/limits.json` 也保留 `M4_NO_GO`。这些原始观察没有被删除或改写。
2. `runs/t3/classification-addendum.json` 随后明确 supersede 的是**分类**，不是原始字节：same-instance 诊断不属于 fresh-instance 验收合同，修正为 `T3_PASS_T4_ALLOWED`，M4/M5 为 PASS；`raw_observations_superseded=false`、`original_files_modified=false`。
3. 该合同口径有直接源码与文档依据：
   - `v29/wasm/pgagent_wasm/src/executor.rs:151-210` 每次 invoke 都 `Store::new`、`linker.instantiate`，只调用一次后离开 Store/Instance 作用域；
   - `docs/reviews/v29-g5-conformance-matrix.md:85` 明确要求 fresh Store and Instance；
   - `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md:163` 禁止池化或复用可变 Store/Instance/ResourceTable。
4. `runs/t4/limits-verified.json` 与 `runs/t4/contract-verification.json` 进一步给出 `M4=PASS_FRESH_STORE_INSTANCE_CONTRACT`、`blockers=[]`，并明确 supersede `final-summary.json`、`final-summary-v2.json`、旧 `limits.json` 中把 same-instance 当 hard gate 的分类。
5. 因此，`da64d629` 的 NO-GO 报告所依据的是已被上述合同核验 supersede 的分类；本报告不会删掉旧观察，也不会用 fresh-instance 成功外推“同实例复用安全”。

### 1.3 本次整理的独立核对范围

本次只读核对了用户指定的 T1–T4 原始证据、现有 NO-GO 报告、H5 计划和 G5 fresh-instance 合同；没有重跑 gate，没有把单阶段结果冒充总体验收。另做了以下只读完整性复核：

- `runs/t4/verified-evidence-sha256.txt` 所列 **12/12** 文件 SHA-256 全部匹配；
- T3 addendum 所列 `vectors.json`、`limits.json`、`status.json`、`commands.log` **4/4** 原始 SHA-256 全部匹配；
- 两轮 `core.clean.wasm`、`embedded.clean.wasm`、`component.clean.wasm`、`declared-component.wasm` **8/8** 实际文件的大小和 SHA-256 与 verified 记录完全一致；
- `repro-verified.json` 43/43 checks、`g5-verified.json` 423/423 checks、`cross-verified.json` 188/188 checks，均无失败项。

以下所有 `runs/...` 路径均以 `v29/.scratch/h5-moonbit/` 为根。

---

## 2. 工具链、安装来源与 registry 完整性

### 2.1 官方 installer 与 lane-local 安装

| 项 | 实测值 |
|---|---|
| 官方 URL | `https://cli.moonbitlang.com/install/unix.sh` |
| 下载时间 | 2026-12-26T14:40:25Z 至 14:40:27Z；HTTP 200，curl exit 0 |
| installer 脚本 | 7,062 B；SHA-256 `06e20d976fc2e08ac439ad98fc576c014dd79b74a336fe8a32db67901bf13475`；原样执行 |
| 安装时间 | 2026-12-26T14:42:27Z 至 14:43:47Z；exit 0 |
| 安装位置 | `v29/.scratch/h5-moonbit/toolchain/moon-home`；process HOME 也在 lane；真实 `~/.moon` 未创建，shell profiles cmp exit 0 |
| 网络范围 | 仅官方 installer 及其 `binaries/latest`、`cores/core-latest` 下载；无 provider 调用 |
| named version 限制 | 请求 `0.1.20261218` 时，命名 archive URL 返回 **HTTP 403**、installer exit 1；恢复完整 latest toolchain。最终锁定采用精确观测版本 + 可执行文件 SHA-256 + retained lane-local `MOON_HOME`，不声称 named installer 可复现。 |
| 离线要求 | T1 `sandbox-exec '(deny network*)'` + `env -i` clean rebuild exit 0；T4 两轮均使用独立 home、clean target、`--frozen` 和 deny-network。 |

证据：`runs/t1/toolchain.json`、`runs/t1/commands.log`、`runs/t1/final-checks.txt`、`runs/t4/repro-verified.json`。

### 2.2 版本、路径与 SHA-256

| 工具/执行体 | 版本 | 路径或命令坐标 | SHA-256 / 完整性 | lane-local 与联网情况 |
|---|---|---|---|---|
| `moon` | `moon 0.1.20261218 (6ec65ea 2026-12-18)` | `v29/.scratch/h5-moonbit/toolchain/moon-home/bin/moon` | `b9c71abae789c31d9695b2ae7ccf6bf8e0e1a2469ac5edbe889b18268d4f654f` | lane-local；安装时官方网络，构建断网 |
| `moonc` | `v1.0.0-rc3+59b6157b9 (2026-12-22)` | 同 home 的 `bin/moonc`；版本 flag 为 `-v` | `153a10bf6f8c45f17b539d3ae830e2dcd487c429d787854280e3c31fbcf08bf3` | 同上 |
| `moonrun` | `0.1.20261218 (6ec65ea 2026-12-18)` | 同 home 的 `bin/moonrun` | `35af1c1f61136fd0b0c888391ded78004b48bb8bd68ec4b1bc5c42a469988d98` | 同上 |
| `wasm-tools` | `1.263.0` | `/opt/homebrew/bin/wasm-tools` | `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` | 宿主机工具，非 Moon home；只作本地 validate/print/component 操作 |
| Wasmtime（T3 direct host） | crate **`=44.0.0`**；features `runtime,cranelift,component-model`；async/WASI off | `runs/t3/target/debug/h5-t3-host` | host binary `3dedaec22862721787862560f777a924540b8038db8431ff8427add48af0feed` | lane-local `cargo-home`、vendored sources、`cargo +1.96.0 build --offline --locked` |
| Rust（T3） | `1.96.0` | `~/.rustup/toolchains/1.96.0-aarch64-apple-darwin/bin/rustc` | compiler `c5922366bfe3d6d028a65d626f4e629b3adad066995cf0b60c8a4b617bba5ffe` † | rustup host toolchain；Cargo 离线 |
| Wasmtime（G5） | engine `44.0.0`，Cranelift，fuel on，WASI off | `v29/.scratch/g6-preflight/rust/harness/host-target/release/libpgagent_wasm.dylib` | `bce8ad1156396a34b23c76647dd275f31549bb2552af926ff9853019228749f7` | T4 只读复用既有 offline build；未在 T4 重编译 |
| Rust（G5/cwasm） | `1.99.1 (58cf8f9c3 2026-10-13)`；Cargo `1.99.1 (5f94df478 2026-08-27)` | `~/.rustup/toolchains/1.99.1-aarch64-apple-darwin/bin/rustc` | compiler `1ba7bb8e273bd64125f4048d2ecce530e0a6470e565ab1b3aecf0b82b532f7b1` † | rustup host toolchain；原 host build 为 offline/locked |
| cwasm helper | Wasmtime `=44.0.0` | `v29/.scratch/g6-preflight/rust/harness/cwasm-helper-target/release/wp4_cwasm` | `ab4835df2af072ba5ae258fae2710d7c60e0d3f0127e5fb0546866da0847182d` | 只读复用；T4 precompile exit 0 |
| surface resolver | `wasmparser-0.263.0 + wit-parser-0.263.0 + wasm-tools-1.263.0` | `runs/t4/tools/v29-dig-surface-resolver` | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` | primary 缺失时使用 Rust retained run 副本，复制前后 digest 匹配 |

† Rust compiler 路径/SHA 是本次报告整理时的只读补核值，**不是新增 gate，也不替代原始证据**。原始 M5/M7 证据分别锁定 T3 host binary 和 G5 host library 的版本与 digest。

PostgreSQL 为 disposable scratch **18.4**（`server_version_num=180004`）；主链与 ABI 测试后均完成 cluster/socket/root cleanup。未调用真实 provider，未连接共享数据库。

### 2.3 Registry archive 与 dependency integrity

| 项 | 实测值 |
|---|---|
| Route-A generator | `mizchi/moon_component@0.5.7`，仅作 native host generator；guest 始终是 MoonBit linear `--target wasm` |
| registry archive | `toolchain/moon-home/registry/cache/mizchi/moon_component/0.5.7.zip` |
| archive 大小与 SHA-256 | **766,105 B**；`27c37509d69dd731f63fdf9720fc3a066af613e6f95694ab94ed7643ad29907b` |
| registry index | `toolchain/moon-home/registry/index/user/mizchi/moon_component.index`；SHA-256 `7dfad7c65b2ce260ed9a46aa66637e3eed736025fee3cbe0de93a293469fb893` |
| archive integrity | `archive_checksum_matches_index=true`；index version entry 的 checksum 与 archive SHA-256 完全相同 |
| T4 两轮 | 两轮记录的 registry archive SHA-256 均为 `27c37509…07b`；不重新运行 generator，不访问 registry |
| guest dependencies | `generated_guest_external_dependencies=[]`；无 `moon add/fetch` 需求；`--frozen` 构建；无新 backend、无预构建 wasm 输入 |

T1 没有 registry 网络；T2 仅使用受控 Moon registry 获取 generator 及依赖。T4 编译的是 retained、source-corrected 的 MoonBit 源文件，不是把已有 wasm 当作 MoonBit 构建结果。

---

## 3. M1–M8 逐项结果

| 里程碑 | 结果 | 核对结论 | 主要机器证据 |
|---|---|---|---|
| **M1** 工具链锁定、lane-local、离线重建 | **PASS** | 官方 installer、精确版本和二进制 digest 完整；T1 离线 rebuild 成功；T4 两轮独立 `moon-home-final`、clean target、deny-network/`env -i`/`--frozen` 全成功。named installer 403 是披露的限制，不是执行失败。 | `runs/t1/{toolchain.json,commands.log,final-checks.txt}`；`runs/t4/repro-verified.json` |
| **M2** core 零 import、导出与签名 | **PASS** | core/embedded core-level 均 0 import；精确导出 `memory`、`step`、`cabi_realloc`；`step(i32,i32)->i32`、`cabi_realloc(i32,i32,i32,i32)->i32`；validate/print exit 0。 | `runs/t2/{inspection.json,status.json,core-step-print.stdout}`；`runs/t4/{repro-verified.json,commands.log}` |
| **M3** embed/new、component surface | **PASS** | 修正导出名后 embed/new/validate/wit/targets 全 exit 0；raw/final component 外层 0 import、仅导出 `step`，精确 WIT 为 `list<u8> -> result<list<u8>,string>`，world `fiber`。 | `runs/t2/{status.json,inspection.json,commands.log}`；`runs/t4/repro-verified.json` |
| **M4** 尺寸、memory、table、I/O、depth | **PASS（fresh-instance 合同）** | raw 10,086 B、declared 10,343 B；16 MiB 和 1,024 table limiter 精确边界/越界拒绝通过；direct I/O、fuel、depth=1 通过。same-instance trap 为合同外限制，原始观察保留。 | `runs/t3/{limits.json,status.json,classification-addendum.json}`；`runs/t4/{limits-verified.json,contract-verification.json}` |
| **M5** Wasmtime 44 全部向量 | **PASS** | crate `44.0.0`；每次 fresh Store/Instance；共享 golden **16/16 cases、20/20 calls** 全部输出长度/bytes/SHA-256 匹配。 | `runs/t3/{vectors.json,build-info.json,commands.log,classification-addendum.json}` |
| **M6** 两轮 clean build digest | **PASS** | core、embedded、raw component、final declared component/`artifact_digest` 四个 digest 两轮完全一致；本轮又重算 8/8 文件确认。 | `runs/t4/{repro-verified.json,contract-verification.json,commands.log}` |
| **M7** 真实 G5 链 | **PASS** | PG 18.4 上 expected contract → admission → approval → build/attestation → CAS → public `execute_step` → receipt 全链通过；主链/golden **26 receipts**；预期负例也正确分类；requests 0→0，cleanup 完整。 | `runs/t4/{g5-verified.json,receipts.json,commands.log,contract-verification.json}` |
| **M8** C17/Rust 共享向量与限额负例 | **PASS** | golden 与 C17/Rust 分类一致；component/control **45/45**、runtime **11/11** 与 Rust 实跑对照；无语言特定 exclusion/N/A。C17 未实跑 ABI negatives，故 ABI per-case 对照只使用 Rust，未虚构 C17 ABI 结果。 | `runs/t4/{cross-verified.json,abi-summary.json,receipts.json,contract-verification.json}` |

**最终判定：M1–M8 全部 PASS，按 H5 判定规则为 GO。**

---

## 4. 核心命令与退出码

令 `<L>=v29/.scratch/h5-moonbit`，`N=1,2`。路径在表内缩写；完整 argv、cwd、stdout/stderr digest 见 `runs/t4/commands.log` 和 `runs/t4/repro-verified.json`。

### 4.1 最终 driver 与直接 host

| 命令 | 退出码 | 含义 |
|---|---:|---|
| `uv run --frozen python <L>/runner/run.py --run-id t4` | **0** | 最终 T4 main driver；原 runner 120/120 checks |
| `uv run --frozen python <L>/runner/run_e_abi.py --run-id t4-abi` | **0** | 最终 ABI driver；18/18 checks |
| `cargo +1.96.0 build --offline --locked`（T3 attempt-4） | **0** | lane-local vendored T3 host 构建成功 |
| `h5-t3-host vectors --component ... --golden ...` | **0** | M5 16 cases/20 calls |
| `h5-t3-host limits --component ... --golden ...` | **1** | 原始 same-instance 诊断触发非零；原始证据保留，addendum 仅重分类，未重跑或改写结果 |
| 官方 unix installer（latest） | **0** | lane-local 安装成功 |
| named installer `unix.sh 0.1.20261218` | **1 / HTTP 403** | named archive 不可用；见限制，不作为最终构建失败 |
| T1 deny-network `moon build --target wasm --frozen` | **0** | 离线 rebuild；artifact validate exit 0 |
| T2 初次 `wasm-tools component new` | **1** | 生成导出名不匹配；保留原始日志 |
| T2 修正后 embed/new/validate/wit/targets | **全部 0** | M3 最终通过 |

### 4.2 T4 两轮构建命令

| 阶段 | 命令（缩写） | round-1 | round-2 |
|---|---|---:|---:|
| 独立工具链 | `/bin/cp -R <L>/toolchain/moon-home <L>/runs/t4/round-N/moon-home-final` | 0 | 0 |
| 版本 | `round-N/moon-home-final/bin/moon version --all` | 0 | 0 |
| MoonBit core | `sandbox-exec -p '(version 1)(allow default)(deny network*)' env -i ... moon -C <L>/route-a/generated build --target wasm --release --strip --frozen --target-dir round-N/target` | 0 | 0 |
| core validate/print | `wasm-tools validate/print round-N/core.clean.wasm` | 0 / 0 | 0 / 0 |
| embed | `wasm-tools component embed <L>/wit --world fiber core.clean.wasm -o embedded.clean.wasm` | 0 | 0 |
| component new | `wasm-tools component new embedded.clean.wasm -o component.clean.wasm` | 0 | 0 |
| raw validate/targets | `wasm-tools validate component.clean.wasm`；`component targets expected.wit --world fiber ...` | 0 / 0 | 0 / 0 |
| declared validate/targets/wit/print | 对 `declared-component.wasm` 执行对应命令 | 全部 0 | 全部 0 |
| cwasm precompile | `wp4_cwasm round-1/declared-component.wasm component.cwasm` | 0 | 不重复 |
| public/native SQL | `SELECT pgagent_wasm.execute_step(%s)`；需要精确诊断时 `_execute_step_native(%s)` | 全部 SQL statement exit 0 | — |

注意：SQL statement exit 0 表示语句完成，不等于每次 guest 执行都 `ok`；`refused`、`denied`、`trap` 和 receipt/no-receipt 均按响应逐例核对。

---

## 5. 产物尺寸、digest、imports/exports 与精确签名

### 5.1 四阶段产物

| 产物 | Bytes | SHA-256 | imports / exports / 精确签名 |
|---|---:|---|---|
| **core** `core.clean.wasm` | **9,816** | `a7d9e3651d3ba558d1432f01843f950855a1dcb1d05d81591b7e7ed793ffac3a` | core imports=0；exports=`memory,step,cabi_realloc`；`step(ptr:i32,len:i32)->i32`，`cabi_realloc(old:i32,old_size:i32,align:i32,new_size:i32)->i32` |
| **embedded** `embedded.clean.wasm` | **10,004** | `b1e48e6df64c0bfde4cff471b6ff50e5cc2b7430eff4919f0b4340f9c8ad8eb0` | 仍是 core module + expected WIT metadata；core imports=0，三个导出及上述 core 签名不变 |
| **raw / undeclared component** `component.clean.wasm` | **10,086** | **`13034ca252eac2dce222ad84dd1ec13a695abda47a1fbde85dfba353ab5deba5`** | 外层 imports=0；仅 export `step`；`step: func(input:list<u8>)->result<list<u8>,string>` |
| **final declared component / artifact** `declared-component.wasm` | **10,343** | **`b82ee43d88e8c6d96f3903fdc1e995e719139af53875116228c37f5402e6d29c`** | 追加唯一 `pgagent:component` custom section；外层 imports/exports 与精确 WIT 签名不变 |

补充静态表面：memory initial=1 page（65,536 B），WAT 未声明 maximum；table initial=maximum=7 funcref；一个 core module、无 nested component、depth=1。cwasm 为 157,696 B，SHA-256 `938a19744a04a036b792cba190d4a01d31df41988d9846f67f68e1193e4868d8`，但它不是 `artifact_digest` 的输入。

### 5.2 Declaration 与 `artifact_digest` 口径

最终 component 内唯一 declaration payload 为 **236 B**，SHA-256 `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c`，`section_count=1`，内容精确为：

```json
{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}
```

**`artifact_digest = SHA-256(final declared component 的完整原始 bytes)` = `b82ee43d…6d29c`。** 它不是 undeclared component 的 `13034ca2…ba5`、不是 cwasm digest、不是 declaration JSON digest。resolved expected surface digest 为 `b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`，与 C17/Rust expected surface 相同。

最终 `component wit`：

```wit
package root:component;

world root {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

### 5.3 Canonical ABI 所有权

- 输入 core 参数为 `(input_ptr:i32,input_len:i32)`，glue 逐字节读取输入；用户语义为 `Ok(input || 3a 67 36)`，即追加 `:g6`。
- 返回指针指向由 `cabi_realloc(0,0,4,12)` 分配的 **12-byte result area**：offset 0 为 tag（Ok=0、Err=1），offset 4 为 little-endian payload ptr，offset 8 为 payload len，bytes 1..3 为 padding。
- Ok payload 是新分配 byte buffer；Err payload 是 UTF-8 string 的 ptr/len。
- `cabi_realloc` 在 MoonBit linear heap 分配并跟踪 buffer；realloc-free 有释放路径，但候选 core **没有导出 `cabi_post_step` 或 `cabi_reset`**，没有 post-return 全量回收 hook。fresh instance teardown 是本轮合同内的生命周期边界；same-instance 后果见 §9，不能宣称复用安全。

证据：`runs/t2/abi-ownership.md`、生成源文件、`runs/t3/limits.json`。

---

## 6. Wasmtime 44 全向量与 fuel/memory/table/depth/I/O

### 6.1 执行配置

- crate `wasmtime = "=44.0.0"`，`default-features=false`，features=`runtime,cranelift,component-model`；async=false、WASI=false、fuel on。
- golden corpus `v29-g6-preflight-vectors-v1`，SHA-256 `fc12881a78d246c962314d6038ea4b6b1960672f745206051b83994f2aea0096`。
- **每个 run 都新建 Store/Instance**；结果不是 same-instance 重放。
- 初版 11-vector diagnostic 保留在历史文件中，但 M5 最终依据是当前共享 golden **16 cases / 20 calls**，不是把初版或 same-instance 探针冒充 gate。

### 6.2 全部 16 cases / 20 calls

下表 fuel 为每次调用的 instantiate+call 总消耗；memory 为该 case 各 fresh run 的最大 limiter-allowed bytes。所有 run 均 `fresh_store_and_instance=true`、`full_output_byte_match=true`、`output_within_ceiling=true`。

| Case | Input B | Output B | Calls | Fuel consumed | Peak memory B | Table | Depth | 结果 |
|---|---:|---:|---:|---|---:|---:|---:|---|
| `GOLD-EMPTY-01` | 0 | 3 | 1 | 13480 | 65536 | 7 | 1 | PASS |
| `GOLD-SINGLE-NUL-01` | 1 | 4 | 1 | 15385 | 65536 | 7 | 1 | PASS |
| `GOLD-SINGLE-FF-01` | 1 | 4 | 1 | 15385 | 65536 | 7 | 1 | PASS |
| `GOLD-ASCII-HELLO-01` | 15 | 18 | 1 | 16971 | 65536 | 7 | 1 | PASS |
| `GOLD-ASCII-CONTROL-01` | 8 | 11 | 1 | 16096 | 65536 | 7 | 1 | PASS |
| `GOLD-ASCII-ALREADY-SUFFIX-01` | 6 | 9 | 1 | 15846 | 65536 | 7 | 1 | PASS |
| `GOLD-BINARY-MIXED-01` | 7 | 10 | 1 | 15971 | 65536 | 7 | 1 | PASS |
| `GOLD-BINARY-INVALID-UTF8-01` | 8 | 11 | 1 | 16096 | 65536 | 7 | 1 | PASS |
| `GOLD-BOUNDARY-255-01` | 255 | 258 | 1 | 47388 | 65536 | 7 | 1 | PASS |
| `GOLD-BOUNDARY-256-01` | 256 | 259 | 1 | 47513 | 65536 | 7 | 1 | PASS |
| `GOLD-BOUNDARY-4096-01` | 4096 | 4099 | 1 | 527535 | 65536 | 7 | 1 | PASS |
| `GOLD-BOUNDARY-65535-01` | 65535 | 65538 | 1 | 8208377 | 393216 | 7 | 1 | PASS |
| `GOLD-BOUNDARY-65536-01` | 65536 | 65539 | 1 | 8208502 | 393216 | 7 | 1 | PASS |
| `GOLD-BOUNDARY-1048573-01` | 1048573 | 1048576 | 1 | 131088513 | 4980736 | 7 | 1 | PASS |
| `GOLD-REPEAT-ASCII-01` | 9 | 12 | 3 | 16221, 16221, 16221 | 65536 | 7 | 1 | PASS |
| `GOLD-REPEAT-BINARY-01` | 9 | 12 | 3 | 16221, 16221, 16221 | 65536 | 7 | 1 | PASS |

汇总：**16/16 cases、20/20 calls PASS**；最大 fuel **131,088,513 / 1,000,000,000**；最大 fresh positive memory **4,980,736 B / 16,777,216 B**；table **7 / 1,024**；depth **1 / 1**。

### 6.3 限额与负例

| 项 | 实测结果 |
|---|---|
| component bytes | raw 10,086、declared 10,343，均 ≤65,536；共享 65,537-B negative 被 `binary_size_limit` 拒绝，65,536-B control 被接受 |
| memory | 初始 65,536 B；limiter selftest 从 1 page 增长 255 pages 至 **16,777,216 B** 精确允许；下一 page 请求 **16,842,752 B** 被拒绝，`memory_denied=1` |
| table | selftest 精确允许 **1,024**；增长到 **1,025** 被拒绝，`table_denied=1`；guest 正例 peak=7 |
| direct 最大 I/O | input **1,048,573 B** → output **1,048,576 B**，fresh direct 成功 |
| direct input 超限 | input **1,048,577 B** → `host_io_refused`，`guest_called=false`，negative PASS |
| direct output 超限 | input **1,048,574 B** → guest output **1,048,577 B**；host 在接受输出前拒绝，`output_accepted=false`，negative PASS |
| fuel | 正常 ceiling=1,000,000,000；`fuel=1` 在 instantiate 阶段 `trap:OutOfFuel`，negative PASS |
| depth | 静态/运行时均为 1；G5 depth=2 negative 为 `depth_exceeded`、entered=0、无 receipt |

**关键边界：direct 的 1 MiB output 成功不等于 public G5 execute 成功。** 共享 1,048,573-B input 经 public G5 包装后形成 **1,048,840-B CBOR envelope**，在 guest entry 前被拒绝：public `executor_unwired`、native `malformed_envelope`、entered=0、无 receipt；这与 C17/Rust 完全一致。public 可交付的最大主链正例是 input **1,048,309 B**、output **1,048,312 B**，对应 envelope **1,048,576 B**。

---

## 7. 两轮 clean build digest 对比

两轮使用不同的 `runs/t4/round-{1,2}/moon-home-final`，各自 clean target、`target_was_clean=true`，MoonBit build 均为 deny-network + `env -i` + `--frozen`。正式 M6 只使用 `*.clean.wasm`；更早共用 home 的 preliminary round 不作为 M6 证据。

| 阶段 | round-1 Bytes / SHA-256 | round-2 Bytes / SHA-256 | 比较 |
|---|---|---|---|
| core | 9,816 / `a7d9e3651d3ba558d1432f01843f950855a1dcb1d05d81591b7e7ed793ffac3a` | 9,816 / 同左 | **完全一致** |
| embedded | 10,004 / `b1e48e6df64c0bfde4cff471b6ff50e5cc2b7430eff4919f0b4340f9c8ad8eb0` | 10,004 / 同左 | **完全一致** |
| raw component | 10,086 / `13034ca252eac2dce222ad84dd1ec13a695abda47a1fbde85dfba353ab5deba5` | 10,086 / 同左 | **完全一致** |
| final declared component / `artifact_digest` | 10,343 / `b82ee43d88e8c6d96f3903fdc1e995e719139af53875116228c37f5402e6d29c` | 10,343 / 同左 | **完全一致** |

T4 使用 retained source-corrected MoonBit 源码，两轮都不是预构建 wasm 输入。两轮 registry archive SHA-256 也相同。M6=PASS 不依赖“语义相同但字节不同”的宽松解释。

---

## 8. 真实 G5 链、receipt 与全部负例

### 8.1 主链身份与 trust chain

环境：disposable PostgreSQL 18.4；G5 steps `[1,2,3,4,5,7,8,9,10,11,12,13,14,15,16]`；expected contract committed，surface pin 匹配。

| 阶段 | 实测身份与结果 |
|---|---|
| admission | `disposition=committed`；admission `b6957011-c2b0-525b-9d20-7cb7595b1002`；artifact `b82ee43d…6d29c` |
| approval | `disposition=committed`；approval `25fcf9fe-5675-5f93-98e2-3e06b61fc580`；grant_seq=1 |
| logical artifact | `e297247a-3b0e-514e-ad7f-98564d003d40`；language=`moonbit`；builder=`builder.moonbit-h5.v1` |
| build | build `3f996fff-5ec1-575d-a4d8-0ca36d6b0ae6`；engine fingerprint `36389dc81e7130f04b67baee5af0e83d62a995d524347f9c468727ee33c1f602`；compiler options `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f` |
| attestation | `dbdad63e-ca0c-5df1-84db-4edcc830e961`；关联同一 build/approval/cwasm |
| CAS | component digest `b82ee43d…6d29c`；cwasm digest `938a1974…d8`；实际 bytes/digest 检查通过 |
| public execute | `preflight-step-v1` → `preflight-step-v1:g6`；step `501501c9-46f2-430c-a457-dec213183113` |
| receipt | outcome=ok；approval/build/attestation/ABI/input/output commitment、budget、fuel 全匹配；fuel=17,221 / 1,000,000,000 |
| 总量与清理 | 主链+golden **26 receipts**；approval=1；requests 0→0；cluster destroyed，postmaster/root/socket 均清理 |

边界：G5 尚无独立 public build/attestation producer SQL API；这两行沿用 C17/Rust preflight 的 direct-SQL harness。**admission、approval、public `execute_step` 和 receipts 是实际 G5 路径**，但本报告不把 harness 说成已完成的生产 build pipeline 或独立签名/owner signoff。

### 8.2 主链正例、共享 golden 与 receipt 数量

| Case | Input B | Output B | Public outcome | Fuel | Receipt |
|---|---:|---:|---|---:|---|
| empty | 0 | 3 | ok | 13,480 | ok |
| v29 | 3 | 6 | ok | 15,712 | ok |
| preflight-step-v1 | 17 | 20 | ok | 17,221 | ok |
| binary-256 | 256 | 259 | ok | 47,513 | ok |
| max-envelope-input | 1,048,309 | 1,048,312 | ok | 131,055,474 | ok |

共享 golden 共 16 cases / 20 scheduled executions：**19 次 public ok**，1 次为上述 CBOR envelope 阻挡、无 receipt。主链 receipts 由 5 个正例 + output-budget denied + fuel trap + 19 个 golden ok 组成，合计 **26**（24 ok、1 denied、1 trap），不是“26 次全都 ok”。ABI runtime 另有 **8 receipts**，单独计数，不混入 26。

### 8.3 主链限额负例与 H5 四个必需负例

| Case | Public 结果 | Native/精确分类 | Receipt |
|---|---|---|---|
| over-envelope-input（1,048,310 B） | refused / `executor_unwired` | `malformed_envelope`，entered=0 | 无 |
| input-budget-4（输入 8 B） | refused / `executor_unwired` | `input_too_large`，entered=0 | 无 |
| depth-2 | refused / `executor_unwired` | `depth_exceeded`，entered=0 | 无 |
| output-budget-3（输入 4 B） | denied / `output_too_large`，entered=1 | — | denied |
| fuel-1 | trap / `fuel_exhausted`，entered=0 | instantiate 耗尽 | trap |

| H5 必需负例 | Python admission | Resolver | SQL admission（reason） | 结果 |
|---|---|---|---|---|
| 65,537 B / `NEG-RESOURCE-COMPONENT-BYTES-01` | `reject:binary_size_limit` | `reject:input_too_large` | `binary_size_limit` | PASS |
| 错误 declaration schema / `NEG-DECL-SCHEMA-MISMATCH-01` | `reject:schema_mismatch` | `reject:schema_mismatch` | `schema_mismatch` | PASS |
| 错误 world / `NEG-IDENTITY-WORLD-01` | `reject:invalid_component_identity` | `reject:binding_conflict` | `invalid_component_identity` | PASS |
| 非零 import / `NEG-IMPORT-HOST-01` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `imports_mismatch` | PASS |

这些 SQL rejection 的 transaction 可以是 `disposition=committed`，但 `admission_id=null` 且带 `reason_code/rejection_id`，不表示负例 artifact 被接纳入执行。

### 8.4 全量 component/control ABI：45/45 与 Rust 实跑一致

`43 negative cases + 2 controls` 全部执行，Python admission、resolver、SQL admission 各 **45/45** 与 Rust 实跑结果一致；`language_specific_exclusions=[]`、`language_specific_not_applicable=[]`。下表“SQL”保留实际 disposition；`accept` 表示该层按 corpus 预期接受，之后仍可由 resolver 拒绝，不能误读为所有负例必须在所有层都 reject。

| ID | Python | Resolver | SQL | Rust 对照 |
|---|---|---|---|---|
| `NEG-IDENTITY-PACKAGE-01` | `reject:invalid_component_identity` | `reject:binding_conflict` | `committed:invalid_component_identity` | match |
| `NEG-IDENTITY-VERSION-01` | `reject:invalid_component_identity` | `reject:binding_conflict` | `committed:invalid_component_identity` | match |
| `NEG-IDENTITY-WORLD-01` | `reject:invalid_component_identity` | `reject:binding_conflict` | `committed:invalid_component_identity` | match |
| `NEG-EXPORT-MISSING-STEP-01` | `reject:exports_mismatch` | `reject:expected_contract_mismatch` | `committed:exports_mismatch` | match |
| `NEG-EXPORT-EMPTY-01` | `reject:exports_mismatch` | `reject:expected_contract_mismatch` | `committed:exports_mismatch` | match |
| `NEG-IMPORT-INVOKE-01` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `committed:imports_mismatch` | match |
| `NEG-IMPORT-WASI-01` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `committed:imports_mismatch` | match |
| `NEG-IMPORT-HOST-01` | `reject:imports_mismatch` | `reject:core_host_import_forbidden` | `committed:imports_mismatch` | match |
| `NEG-SIGNATURE-INPUT-U16-01` | `accept` | `reject:expected_contract_mismatch` | `accept` | match |
| `NEG-SIGNATURE-EXTRA-PARAM-01` | `accept` | `reject:expected_contract_mismatch` | `accept` | match |
| `NEG-SIGNATURE-INPUT-STRING-01` | `accept` | `reject:expected_contract_mismatch` | `accept` | match |
| `NEG-SIGNATURE-RETURN-OK-U16-01` | `accept` | `reject:expected_contract_mismatch` | `accept` | match |
| `NEG-SIGNATURE-RETURN-OK-STRING-01` | `accept` | `reject:expected_contract_mismatch` | `accept` | match |
| `NEG-SIGNATURE-RETURN-ERR-U32-01` | `accept` | `reject:expected_contract_mismatch` | `accept` | match |
| `NEG-STRING-ENCODING-UTF16-01` | `accept` | `accept` | `accept` | match；保留既有 G5 UTF-16 gap 说明 |
| `NEG-COMPONENT-NOT-A-COMPONENT-01` | `reject:not_a_component` | `reject:malformed_component` | `refused:not_a_component` | match |
| `NEG-COMPONENT-WRONG-MAGIC-01` | `reject:not_a_component` | `reject:not_a_component` | `refused:not_a_component` | match |
| `NEG-COMPONENT-TRUNCATED-01` | `reject:malformed_component` | `reject:malformed_component` | `committed:malformed_component` | match |
| `NEG-COMPONENT-BAD-SECTION-SIZE-01` | `reject:malformed_component` | `reject:malformed_component` | `committed:malformed_component` | match |
| `NEG-COMPONENT-DECODE-ERROR-01` | `accept` | `reject:component_decode_error` | `accept` | match |
| `NEG-DECL-MISSING-01` | `reject:missing_component_declaration` | `reject:missing_component_declaration` | `committed:missing_component_declaration` | match |
| `NEG-DECL-DUPLICATE-01` | `reject:duplicate_component_declaration` | `reject:duplicate_component_declaration` | `committed:duplicate_component_declaration` | match |
| `NEG-DECL-NONCANONICAL-WHITESPACE-01` | `reject:noncanonical_encoding` | `reject:noncanonical_encoding` | `committed:noncanonical_encoding` | match |
| `NEG-DECL-NONCANONICAL-KEY-ORDER-01` | `reject:noncanonical_encoding` | `reject:noncanonical_encoding` | `committed:noncanonical_encoding` | match |
| `NEG-DECL-LEADING-WHITESPACE-01` | `reject:leading_whitespace` | `reject:leading_whitespace` | `committed:leading_whitespace` | match |
| `NEG-DECL-BOM-01` | `reject:bom_not_allowed` | `reject:bom_not_allowed` | `committed:bom_not_allowed` | match |
| `NEG-DECL-DUPLICATE-KEY-01` | `reject:duplicate_key` | `reject:duplicate_key` | `committed:duplicate_key` | match |
| `NEG-DECL-TRAILING-DATA-01` | `reject:noncanonical_encoding` | `reject:trailing_data` | `committed:noncanonical_encoding` | match |
| `NEG-DECL-INVALID-JSON-01` | `reject:noncanonical_encoding` | `reject:unexpected_end` | `committed:noncanonical_encoding` | match |
| `NEG-DECL-INVALID-UTF8-01` | `reject:invalid_utf8` | `reject:invalid_utf8` | `committed:invalid_utf8` | match |
| `NEG-DECL-UNKNOWN-FIELD-01` | `reject:unknown_field` | `reject:unknown_field` | `committed:unknown_field` | match |
| `NEG-DECL-MISSING-FIELD-01` | `reject:missing_field` | `reject:missing_field` | `committed:missing_field` | match |
| `NEG-DECL-SCHEMA-MISMATCH-01` | `reject:schema_mismatch` | `reject:schema_mismatch` | `committed:schema_mismatch` | match |
| `NEG-DECL-SCHEMA-VERSION-01` | `reject:schema_version_unsupported` | `reject:schema_version_unsupported` | `committed:schema_version_unsupported` | match |
| `NEG-DECL-PROFILE-MISMATCH-01` | `reject:unsupported_profile` | `reject:unsupported_profile` | `committed:unsupported_profile` | match |
| `NEG-DECL-ARRAY-ORDER-01` | `reject:noncanonical_array_order` | `reject:noncanonical_array_order` | `committed:noncanonical_array_order` | match |
| `NEG-DECL-DUPLICATE-ENTRY-01` | `reject:duplicate_entry` | `reject:duplicate_entry` | `committed:duplicate_entry` | match |
| `NEG-DECL-SIZE-LIMIT-01` | `reject:declaration_size_limit` | `reject:declaration_size_limit` | `committed:declaration_size_limit` | match |
| `NEG-DECL-CAPABILITIES-NONEMPTY-01` | `reject:capabilities_not_empty` | `reject:capabilities_not_empty` | `committed:capabilities_not_empty` | match |
| `NEG-DECL-IMPORTS-MISMATCH-01` | `reject:imports_mismatch` | `reject:imports_mismatch` | `committed:imports_mismatch` | match |
| `NEG-DECL-EXPORTS-MISMATCH-01` | `reject:exports_mismatch` | `reject:exports_mismatch` | `committed:exports_mismatch` | match |
| `NEG-DECL-INVALID-IDENTITY-01` | `reject:invalid_component_identity` | `reject:invalid_component_identity` | `committed:invalid_component_identity` | match |
| `NEG-RESOURCE-COMPONENT-BYTES-01` | `reject:binary_size_limit` | `reject:input_too_large` | `committed:binary_size_limit` | match |
| `CTRL-REFERENCE-STEP-01` | `accept` | `accept` | `accept` | control match |
| `CTRL-COMPONENT-BYTES-AT-LIMIT-01` | `accept` | `accept` | `accept` | control match |

### 8.5 全量 runtime ABI：11/11 与 Rust 实跑一致

| ID | entered | outcome | reason | receipt | Rust 对照 |
|---|---:|---|---|---|---|
| `NEG-RETURN-AREA-DISCRIMINANT-01` | 1 | `trap` | `trap` | yes | exact |
| `NEG-RETURN-AREA-POINTER-01` | 1 | `trap` | `memory_exceeded` | yes | 与 Rust 相同的既有分类说明：G5 `memory_exceeded` vs E 预期 `trap` |
| `NEG-RETURN-STRING-INVALID-UTF8-01` | 1 | `trap` | `trap` | yes | exact |
| `NEG-RESOURCE-MEMORY-01` | 0 | `trap` | `memory_exceeded` | yes | exact |
| `NEG-RESOURCE-TABLE-01` | 0 | `trap` | `table_exceeded` | yes | exact |
| `NEG-RESOURCE-FUEL-01` | 1 | `trap` | `fuel_exhausted` | yes | exact |
| `NEG-RESOURCE-MEMORY-BUDGET-01` | 0 | `trap` | `memory_exceeded` | yes | exact |
| `NEG-RESOURCE-INPUT-BUDGET-01` | 0 | — | `input_too_large` | no | exact；public masked |
| `NEG-RESOURCE-INPUT-ENVELOPE-01` | 0 | — | `malformed_envelope` | no | exact；public masked |
| `NEG-RESOURCE-OUTPUT-01` | 1 | `denied` | `output_too_large` | yes | exact |
| `NEG-RESOURCE-DEPTH-01` | 0 | — | `depth_exceeded` | no | exact；public masked |

汇总：11/11 `backfill_ok`、11/11 entered match，10/11 reason 精确匹配，1/11 为上述与 Rust 相同的已记录分类；8 张 receipts（7 trap、1 denied），3 个 pre-guest/no-receipt 案例，requests 0→0，cleanup 通过。

### 8.6 C17/Rust byte parity

`preflight-step-v1` 输入 17 B、输出 20 B；C17/G5、Rust/G5、MoonBit direct T3、MoonBit/G5 T4 均为：

- input SHA-256 `3cd63d077ad58220faaa4e3fdea45510f5108691d79dacb8d66e981c9bacac2a`；
- output SHA-256 `c54681e93c2266129aca74bb6e196dbb81241915f9399058e2f7deb2de492ad9`；
- 输出 bytes `preflight-step-v1:g6`。

C17 用于 live golden 的 **15 个 deliverable + 1 个 envelope-blocked** 分类对照；Rust 用于 live golden 和全量 ABI per-case 实跑对照。C17 报告没有 live ABI negatives，本报告不虚构这一部分。

---

## 9. 初始失败、最小必要变更与保留限制

### 9.1 初始失败及最小处置

| 阶段 | 原始失败/退出码 | 最小必要处置 | 最终影响 |
|---|---|---|---|
| named installer | HTTP 403 / exit 1 | 恢复完整 latest home，以精确版本 + binary SHA-256 + retained home 锁定 | 非阻塞限制；离线重建通过 |
| legacy manifest / T1 初期命令 | legacy `moon.mod.json`/`moon.pkg.json` 被现行工具链拒绝；初期 build/fmt 有 exit 255；`moonc --version` exit 2 | 使用工具链迁移后的 `moon.mod`/`moon.pkg`；`moonc -v`；保留 legacy 文件 | 不改 expected WIT 或 G5；最终 build/version exit 0 |
| T2 route-A export name | 初次 `component new` exit 1：找不到导出 `step` | **只改生成 MoonBit 源的 `#export_name` 为 `step`**；不改 WIT，不走 route B | 修正后 M2/M3 PASS |
| T2 build script 自检 | 首次 exit 1，第二次 exit 0 | 修正脚本自检；该自检从不冒充 M6 | 最终 M6 由 T4 独立两轮证明 |
| T3 host 构建 | attempt-1 缺 `src/main.rs`；attempt-2/3 因 `store.data()` 的 `&` reference 赋值编译错误，均 exit 101 | 只修 test host 源和可变访问；attempt-4 offline/locked exit 0 | 不改生产 executor/Wasmtime；M5 PASS |
| T3 limits | raw driver exit 1，same-instance 非预期 trap | 保留原始文件；addendum 按既有 fresh-instance 合同只重分类，不重跑、不放宽 limit | 合同内 M4 PASS；复用限制公开 |
| T4 drivers | `t4-driver`、`independent`、`resume`、`build`、`clean` 各有一次 exit 1：防覆盖、primary resolver 缺失、`core_copy` 顺序、部分 home 冲突、预存检查顺序 | 不覆盖旧证据；使用 digest 已验证 retained resolver；修 runner 顺序；使用全新 home | 最终 main/abi drivers 均 exit 0；生产文件未改 |
| T4 derived collector | argv list 成员判断错误造成 M1 false negative | 保留旧派生文件，新增 correction/v2；随后 verified 合同文件再次核验 | 原始 build logs 未改；不是通过 prose 改 PASS |

**GO 所需阻塞性生产变更：无。** 没有放宽 component/memory/table/I/O/depth/fuel 限额，没有升级 Wasmtime，没有修改 expected WIT、G5 SQL/receipt/trust chain，也没有引入新 backend。上述变更均为实验内的最小编译/适配/证据整理修正，不能与本报告建议但尚未执行的落地文件混为一谈。

### 9.2 必须永久保留的限制与边界

1. **same-instance 复用不安全、且不属于 G5 合同。** `cabi_post_step_present=false`，`cabi_reset` 也未导出：
   - same-instance golden sequence 计划 20 次，仅成功 8 次；在 `GOLD-BOUNDARY-255-01` 出现 `trap:MemoryOutOfBounds`，memory=65,536 B、`memory_denied=0`；
   - same-instance 大输入 repeat 第一次成功，第二次 trap，memory 从 4,980,736 增至 **9,961,472 B**，仍低于 16 MiB，且不是 limiter 正常拒绝。
   这些是有效原始诊断，不是虚构或已修复事实；addendum 只把它们归为 `OUT_OF_CONTRACT_OBSERVED_LIMITATION`。**不得宣称 mutable Store/Instance 复用安全；G5 必须继续每次 fresh Store/Instance。**
2. **named installer 403** 仍未解决；不能把 latest 安装写成 named-version installer 可复现。当前可复现性来自 retained home、精确版本和可执行文件 digest。
3. **无 `cabi_post_step`** 是生成绑定生命周期能力限制；本轮没有添加 shim、没有声称完成 reclamation 根因修复。后续 H5b 工作不属于本报告证据。
4. **public G5 CBOR envelope 1 MiB 上限未变。** direct 1 MiB output 成功不能写成 public execute 成功；共享 1,048,573-B input 在 public 被 `malformed_envelope` 阻挡，与 C17/Rust 相同。
5. **WAT 没有声明 memory maximum**；16 MiB 是 host limiter 执法结果，不能声称 core 自身声明了 16 MiB 上限。
6. **build/attestation 仍是 direct-SQL preflight harness 边界**；不是生产 build producer API、独立加密签名或 signoff。
7. public `execute_step` 对若干 pre-guest refusal 显示 `executor_unwired`；精确原因由 native diagnostic 核对，未把 masked response 当成另一种执行结果。
8. `NEG-RETURN-AREA-POINTER-01` 保留 G5 `memory_exceeded` vs E `trap` 的既有分类说明；`NEG-STRING-ENCODING-UTF16-01` 保留既有 G5 resolver UTF-16 gap，二者都实际执行且与 Rust 一致，未作 MoonBit 特定排除。
9. 自定义 main `fuel=1` 时 MoonBit 在 instantiate 阶段耗尽，`entered=0`；Rust 对应观测为 `entered=1`。outcome/reason/receipt 与限额语义一致，但不把 entered 差异写成“完全相同”。共享 ABI fuel negative 则 MoonBit/Rust 均 entered=1。
10. primary resolver 路径缺失，使用 retained Rust run 副本；digest `d8e1fdac…dbb` 校验一致，未在其他 lane 重建或覆盖。

---

## 10. G5H 建议与精确落地清单（本轮未执行）

### 10.1 建议

**建议 G5H 保留 MoonBit。** 依据不是单一 T3/T4 阶段，而是 M1–M8 全链证据：可锁定离线构建、zero-import canonical component、尺寸与限额、Wasmtime 44 全向量、双轮字节确定性、真实 G5 trust chain，以及与 C17/Rust 的共享 conformance/negative 对照。

保留时必须同时满足：

- 只使用 MoonBit **linear Wasm** backend，不以 Wasm GC/JS/C 替代；
- 继续使用 Wasmtime 44、现有 expected WIT、declaration schema 和全部冻结限额；
- 每次执行 fresh Store/Instance，禁止把 same-instance 复用当作优化或安全结论；
- 固定本报告列出的源码、生成 bindings、toolchain binary digest、registry archive integrity；
- 将 named installer 403、无 `cabi_post_step`、same-instance trap、public envelope 边界留在公开限制中；
- GO 只表示 H5 S1 准入技术结论，不自动开启 G6，不授权 production activation，也不表示本轮已落地。

`da64d629` 的 S1 移除与本建议存在文档级分歧；应在后续明确任务中同步 harness plan/deviation ledger，而不是由本轮越权修改。

### 10.2 拟新增的精确文件集合

建议后续落地时**只新增以下 8 个文件**，不提交 wasm/cwasm/binary、不引入 Cargo 项目、不复制 runner、不复制 toolchain/cache：

| 目标路径 | 来源/性质 |
|---|---|
| `v29/wasm/languages/moonbit/build.sh` | 按附录 B 的 repo-relative T4 构建建议新增 |
| `v29/wasm/languages/moonbit/toolchain.lock` | 按附录 C 的锁定信息新增 |
| `v29/wasm/languages/moonbit/src/moon.mod` | 从 scratch 同名文件逐字复制；74 B，SHA-256 `f14e5d222f669d6b2e21e1d2e25878764d8edcbcb1a09f2b2c9667de194fd926` |
| `v29/wasm/languages/moonbit/src/impl/moon.pkg` | 逐字复制；326 B，SHA-256 `eeec1c5d76938e4aa1c8a36e449262225c14fdabe35387d22120a2623b329fd0` |
| `v29/wasm/languages/moonbit/src/impl/impl.mbt` | 逐字复制；417 B，SHA-256 `6a8f4c5a8aab6b14bd51300e1e4b52dc953c299075ca09b0521ea02e919307bc` |
| `v29/wasm/languages/moonbit/src/impl/bindings.mbt` | 生成 binding，逐字复制；见下表 |
| `v29/wasm/languages/moonbit/src/gen/cabi/moon.pkg` | 逐字复制；82 B，SHA-256 `df846f78d1152b2296c4031db57f30dbab86c14cd1a4d514611c10e4be423a1b` |
| `v29/wasm/languages/moonbit/src/gen/cabi/cabi.mbt` | 生成 canonical ABI helper，逐字复制；见下表 |

生成 bindings 的精确复制表：

| scratch 来源（逐字复制） | 目标 | Bytes | SHA-256 |
|---|---|---:|---|
| `v29/.scratch/h5-moonbit/route-a/generated/impl/bindings.mbt` | `v29/wasm/languages/moonbit/src/impl/bindings.mbt` | 1,399 | `3327fad1bcd5f440b4cad312e322a63a1c9d6da90a6b1b622beedddfee31b576` |
| `v29/.scratch/h5-moonbit/route-a/generated/gen/cabi/cabi.mbt` | `v29/wasm/languages/moonbit/src/gen/cabi/cabi.mbt` | 6,649 | `796e9ee3b6d1094db3b3b149739cf8d29d4db407f19fd232c30ff6121db6bda2` |

不需要 `moon.mod.lock`：当前 generated guest 无外部 module dependencies，实际 T4 以 `--frozen` 成功构建。`toolchain.lock` 和 `route_a.registry` 记录 generator provenance；落地 build 不重新运行 generator、不 fetch registry。

**重要验证边界：** T4 证明的是 scratch 源路径下两轮可复现构建。以下 repo-relative `build.sh` 是去除 lane 绝对路径后的最小落地建议，尚未在新目标路径执行；新路径落地后必须重新执行 clean double-build、ABI 检查和真实 G5 preflight，不能把“建议”写成新的 PASS 证据。

---

## 附录 A：小手写/小清单文件的精确内容

### A.1 `src/moon.mod`

```toml
name = "pgagent/h5_route_a"

version = "0.1.0"

preferred_target = "wasm"
```

### A.2 `src/impl/moon.pkg`

```toml
import {
  "pgagent/h5_route_a/gen/cabi" @cabi,
}

pkgtype(kind: "foreign_library")

options(
  link: {
    "wasm": {
      "export-memory-name": "memory",
      "heap-start-address": 16,
      "memory-limits-min": 1,
      "memory-limits-max": 256,
    },
    "wasm-gc": {
      "export-memory-name": "memory",
    },
  },
)
```

### A.3 `src/gen/cabi/moon.pkg`

```toml
import {
  "moonbitlang/core/encoding/utf8",
}

warnings = "-invalid_inline_wasm"
```

### A.4 `src/impl/impl.mbt`

```moonbit
// User implementation for world fiber
// Generated canonical ABI glue remains in bindings.mbt.

///|
/// preflight-step-v1: return the exact input bytes followed by ":g6".
pub fn step(input : Array[Byte]) -> Result[Array[Byte], String] {
  let output = Array::new(capacity=input.length() + 3)
  for byte in input {
    output.push(byte)
  }
  output.push(b':')
  output.push(b'g')
  output.push(b'6')
  Ok(output)
}
```

---

## 附录 B：`build.sh` 完整建议（未创建、未执行）

该脚本保留 T4 的 `moon build --target wasm --release --strip --frozen`、deny-network、clean target、G5 expected WIT、`append_custom_section` 路径；只把 lane 路径改为脚本/仓库相对路径，并要求一个不存在的新输出目录，避免覆盖证据。

```zsh
#!/bin/zsh
# Rebuild the H5 MoonBit linear-Wasm component without network access.
# Usage: MOON_HOME=/path/to/locked/moon-home ./build.sh /path/to/new-output-dir
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
SRC="$SCRIPT_DIR/src"
EXPECTED_DIR="$REPO_ROOT/v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber"
EXPECTED_WIT="$EXPECTED_DIR/expected.wit"
: "${MOON_HOME:?set MOON_HOME to the digest-locked MoonBit toolchain}"
MOON="$MOON_HOME/bin/moon"
WASM_TOOLS="${WASM_TOOLS:-wasm-tools}"
PYTHON="${PYTHON:-/usr/bin/python3}"

if [[ $# -ne 1 ]]; then
  print -u2 "usage: $0 /path/to/new-output-dir"
  exit 2
fi
OUT="$1"
if [[ -e "$OUT" ]]; then
  print -u2 "refusing to overwrite existing output: $OUT"
  exit 2
fi
[[ -x "$MOON" ]] || { print -u2 "moon not executable: $MOON"; exit 2; }
[[ -f "$EXPECTED_WIT" ]] || { print -u2 "missing expected WIT: $EXPECTED_WIT"; exit 2; }

mkdir -p "$OUT"
OUT="$(cd "$OUT" && pwd)"
BUILD_HOME="$OUT/build-home"
TMP="$OUT/tmp"
TARGET="$OUT/target"
mkdir -p "$BUILD_HOME" "$TMP"

"$MOON" version --all > "$OUT/moon-version.txt"
"$WASM_TOOLS" --version > "$OUT/wasm-tools-version.txt"

/usr/bin/sandbox-exec -p '(version 1)(allow default)(deny network*)' \
  env -i \
  HOME="$BUILD_HOME" \
  MOON_HOME="$MOON_HOME" \
  XDG_CACHE_HOME="$BUILD_HOME/.cache" \
  XDG_CONFIG_HOME="$BUILD_HOME/.config" \
  XDG_DATA_HOME="$BUILD_HOME/.local/share" \
  TMPDIR="$TMP" \
  PATH="$MOON_HOME/bin:/usr/bin:/bin" \
  LC_ALL=C LANG=C TZ=UTC \
  "$MOON" -C "$SRC" build \
  --target wasm --release --strip --frozen --target-dir "$TARGET"

cp "$TARGET/wasm/release/build/impl/impl.wasm" "$OUT/core.wasm"
"$WASM_TOOLS" validate "$OUT/core.wasm"
"$WASM_TOOLS" print "$OUT/core.wasm" > "$OUT/core.print.wat"
"$WASM_TOOLS" component embed "$EXPECTED_DIR" --world fiber \
  "$OUT/core.wasm" -o "$OUT/embedded.wasm"
"$WASM_TOOLS" component new "$OUT/embedded.wasm" -o "$OUT/component.wasm"
"$WASM_TOOLS" validate "$OUT/component.wasm"
"$WASM_TOOLS" component targets "$EXPECTED_WIT" --world fiber "$OUT/component.wasm"
"$WASM_TOOLS" component wit "$OUT/component.wasm" > "$OUT/component.wit"

/usr/bin/printf '%s' '{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}' \
  > "$OUT/declaration.json"

PGAGENT_REPO_ROOT="$REPO_ROOT" "$PYTHON" -I -c '
import os
import sys
from pathlib import Path
sys.path.insert(0, os.environ["PGAGENT_REPO_ROOT"])
from v29.wasm.pgagent_wasm.admission import append_custom_section
source, declaration, destination = (Path(value) for value in sys.argv[1:])
destination.write_bytes(
    append_custom_section(source.read_bytes(), "pgagent:component", declaration.read_bytes())
)
' "$OUT/component.wasm" "$OUT/declaration.json" "$OUT/declared-component.wasm"

"$WASM_TOOLS" validate "$OUT/declared-component.wasm"
"$WASM_TOOLS" component targets "$EXPECTED_WIT" --world fiber "$OUT/declared-component.wasm"
"$WASM_TOOLS" component wit "$OUT/declared-component.wasm" > "$OUT/declared-component.wit"
"$WASM_TOOLS" print "$OUT/declared-component.wasm" > "$OUT/declared-component.print.wat"

[[ $(/usr/bin/stat -f %z "$OUT/component.wasm") -le 65536 ]]
[[ $(/usr/bin/stat -f %z "$OUT/declared-component.wasm") -le 65536 ]]
/usr/bin/shasum -a 256 \
  "$OUT/core.wasm" "$OUT/embedded.wasm" \
  "$OUT/component.wasm" "$OUT/declared-component.wasm" \
  > "$OUT/artifacts.sha256"
/usr/bin/stat -f '%N %z' \
  "$OUT/core.wasm" "$OUT/embedded.wasm" \
  "$OUT/component.wasm" "$OUT/declared-component.wasm" \
  > "$OUT/artifacts.sizes"
```

---

## 附录 C：`toolchain.lock` 完整建议（未创建）

```json
{
  "schema": "v29-h5-moonbit-toolchain-lock-v1",
  "source_evidence_head": "a0590a51ccf60d28030191fb95f161c27b612958",
  "installer": {
    "url": "https://cli.moonbitlang.com/install/unix.sh",
    "download_utc_start": "2026-12-26T14:40:25Z",
    "download_utc_end": "2026-12-26T14:40:27Z",
    "script_size_bytes": 7062,
    "script_sha256": "06e20d976fc2e08ac439ad98fc576c014dd79b74a336fe8a32db67901bf13475",
    "requested_channel": "latest",
    "named_version_request": "0.1.20261218",
    "named_version_archive_http_code": 403,
    "lock_strategy": "retain MOON_HOME and pin exact observed versions and executable SHA-256 values"
  },
  "moon_home_relative_to_h5_scratch": "toolchain/moon-home",
  "tools": {
    "moon": {
      "version": "moon 0.1.20261218 (6ec65ea 2026-12-18)",
      "sha256": "b9c71abae789c31d9695b2ae7ccf6bf8e0e1a2469ac5edbe889b18268d4f654f"
    },
    "moonc": {
      "version": "v1.0.0-rc3+59b6157b9 (2026-12-22)",
      "sha256": "153a10bf6f8c45f17b539d3ae830e2dcd487c429d787854280e3c31fbcf08bf3"
    },
    "moonrun": {
      "version": "moonrun 0.1.20261218 (6ec65ea 2026-12-18)",
      "sha256": "35af1c1f61136fd0b0c888391ded78004b48bb8bd68ec4b1bc5c42a469988d98"
    },
    "wasm_tools": {
      "version": "wasm-tools 1.263.0",
      "sha256": "74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6"
    },
    "wasmtime": {
      "crate": "=44.0.0",
      "default_features": false,
      "features": ["runtime", "cranelift", "component-model"],
      "async": false,
      "wasi": false,
      "t3_host_binary_sha256": "3dedaec22862721787862560f777a924540b8038db8431ff8427add48af0feed"
    },
    "rust": {
      "t3_toolchain": "1.96.0",
      "g5_toolchain": "1.99.1",
      "g5_host_library_sha256": "bce8ad1156396a34b23c76647dd275f31549bb2552af926ff9853019228749f7",
      "cwasm_helper_sha256": "ab4835df2af072ba5ae258fae2710d7c60e0d3f0127e5fb0546866da0847182d"
    }
  },
  "build": {
    "target": "wasm",
    "release": true,
    "strip": true,
    "frozen": true,
    "network": "deny",
    "guest_external_dependencies": [],
    "generator_rerun": false,
    "prebuilt_wasm_input": false
  },
  "generator_provenance": {
    "module": "mizchi/moon_component@0.5.7",
    "archive": "toolchain/moon-home/registry/cache/mizchi/moon_component/0.5.7.zip",
    "archive_bytes": 766105,
    "archive_sha256": "27c37509d69dd731f63fdf9720fc3a066af613e6f95694ab94ed7643ad29907b",
    "index": "toolchain/moon-home/registry/index/user/mizchi/moon_component.index",
    "index_sha256": "7dfad7c65b2ce260ed9a46aa66637e3eed736025fee3cbe0de93a293469fb893",
    "archive_checksum_matches_index": true
  },
  "expected_artifacts": {
    "core": {
      "bytes": 9816,
      "sha256": "a7d9e3651d3ba558d1432f01843f950855a1dcb1d05d81591b7e7ed793ffac3a"
    },
    "embedded": {
      "bytes": 10004,
      "sha256": "b1e48e6df64c0bfde4cff471b6ff50e5cc2b7430eff4919f0b4340f9c8ad8eb0"
    },
    "raw_component": {
      "bytes": 10086,
      "sha256": "13034ca252eac2dce222ad84dd1ec13a695abda47a1fbde85dfba353ab5deba5"
    },
    "declared_component": {
      "bytes": 10343,
      "sha256": "b82ee43d88e8c6d96f3903fdc1e995e719139af53875116228c37f5402e6d29c"
    },
    "declaration": {
      "bytes": 236,
      "sha256": "f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c"
    }
  },
  "unchanged_g5_limits": {
    "component_bytes": 65536,
    "memory_bytes": 16777216,
    "table_elements": 1024,
    "input_bytes": 1048576,
    "output_bytes": 1048576,
    "depth": 1,
    "fuel": 1000000000
  },
  "required_execution_contract": "fresh Store/Instance per invocation; mutable Store/Instance reuse is not claimed safe",
  "known_limitations": [
    "named installer archive returned HTTP 403",
    "generated core exports no cabi_post_step or cabi_reset",
    "same-instance diagnostics observed MemoryOutOfBounds",
    "public G5 CBOR envelope limit remains 1 MiB"
  ]
}
```

---

## 附录 D：证据索引

| 文件 | 用途 |
|---|---|
| `runs/t1/{toolchain.json,commands.log,final-checks.txt}` | 官方 installer、版本/路径/hash、lane-local、named 403、离线 rebuild |
| `runs/t2/{status.json,inspection.json,limits.json,abi-ownership.md,commands.log}` | route-A、core/component ABI、初次失败与最小修正、静态限额、所有权 |
| `runs/t3/{vectors.json,limits.json,status.json,build-info.json,commands.log}` | Wasmtime 44 全向量、动态限额、same-instance 原始诊断、Rust host build |
| `runs/t3/classification-addendum.json` | fresh-instance 合同重分类；supersede 旧 NO-GO 分类但保留原始证据 |
| `runs/t4/repro-verified.json` | M1/M6、执行 HEAD/baseline、registry integrity、两轮四阶段 digest |
| `runs/t4/limits-verified.json` | M4 fresh-instance 通过项、direct/G5 I/O 与限额、合同外限制 |
| `runs/t4/g5-verified.json` | M7 真实链、26 receipts、主链和必需负例、cleanup |
| `runs/t4/cross-verified.json` | M8 golden/C17/Rust、45/45 component/control、11/11 runtime、无排除 |
| `runs/t4/{receipts.json,abi-summary.json,commands.log}` | receipt 明细、ABI 18 checks 与汇总、最终 argv/exit codes |
| `runs/t4/contract-verification.json` | M4–M8/T4 PASS、blockers=[]、两轮 digest、分类 supersede 说明 |
| `runs/t4/verified-evidence-sha256.txt` | verified 证据完整性；本次只读重算 12/12 匹配 |
| `v29/.scratch/h5-moonbit/route-a/generated/**` | 实际参与 T4 构建的 6 个 MoonBit 源文件；落地复制来源 |
| `docs/plans/v29-h5-moonbit-plan-2026-12-26.md` | H5 M1–M8 原始判定规则与不可放宽约束 |
| `v29/wasm/pgagent_wasm/src/executor.rs`、`docs/reviews/v29-g5-conformance-matrix.md` | fresh Store/Instance 合同直接依据 |

**报告结束：技术结论 GO；建议 G5H 保留 MoonBit；本轮仅整理本报告，未落地、未提交、未推送、未 signoff。**
