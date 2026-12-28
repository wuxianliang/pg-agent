# V29 G6-3 JS/TS 正式 verdict（2026-12-28）

**状态：** G6-3 的 JS/TS verdict 记录（对应 [deep plan §6.2](../plans/v29-g6-deep-plan-2026-12-28.md) 工作项 2 与 §6.5 的 JS/TS 证据要求）。**本文件不是 G6-3 PASS，不是 G6-S1 PASS，不是 G6 PASS**；不是 production activation，不是 G5 ceilings 放宽，不是正式 JS 语言树落地，也不是 S3 评估。
**S1 verdict：** **NO-GO**（当前 G6-S1 合同与 G5 ceilings 保持不变）。
**S3/deferred verdict：** **INCONCLUSIVE / 未评估**。
**正式 JS/TS 语言树：** 不存在；`v29/wasm/languages/js/**` 未创建，本文件不创建。
**替代证据：** 无。未用 C/C++/C++20、WAT、预构建 wasm component 或 host-side 调用替代 JS/TS guest。
**实际基线：** `30b3c0ede2665b736e16f7bd4b4d0015374ce433`（`main`；G6-2 milestone commit）
**写域：** 仅本文件（新建）。未修改代码、测试、语言树、其他文档、`.loopx` 或 G5H/R2/H5 历史证据；未 commit/push。

> 一句话结论：在已记录的 B 口径（G6-S1 = C17 + Rust + MoonBit）下，JS/TS 的 S1 判定是 **NO-GO**。本文件只固定该判定、复用证据与边界，**不能被用来宣称任何 G6 层面的 PASS**。

---

## 0. 结论摘要

| 项 | 结论 |
|---|---|
| S1 verdict | **NO-GO**（当前合同下 JS/TS 不能作为 S1 语言进入 G6） |
| S3/deferred | **INCONCLUSIVE / 未评估**；本文件不评估 S3 合同、工具链或 gate |
| 正式 JS/TS 树 | 不存在；未创建假树，也未把旧 preflight 产物升级为正式树 |
| C/C++/WAT/host-side 替代 | 无；任何替代都不构成本 verdict 的证据 |
| 本文件性质 | 记录型 verdict；只覆盖 `JS_TS_VerdictRecorded` 的 JS/TS 事实，不结算 G6-3 gate |
| 原始 A 口径 | **仍未满足**（C17 + Rust + JS/TS 最小集无 JS） |
| G6-S1 无 JS | 仅在已记录的 **B 口径**下成立，且不能由本文件单独宣称 |

决定性证据（全部复用 G6-P0-A preflight；数值与口径见 §3）：

| 证据 | 实测 | 当前合同上限 | 结果 |
|---|---:|---:|---|
| 最小真实 JS/TS component（含 declaration） | **973,588 B** | 65,536 B | **超限 14.856×** |
| 最小 admission envelope（base64 artifact JSON） | **1,298,753 B** | 1,048,576 B | **超限 1.239×** |
| jco 默认 StarlingMonkey 初始 table | **7,712 elements** | 1,024 elements | **超限 7.53×** |
| 两轮 clean build 一致性 | **6/6 变体不一致** | 必须 byte-identical | **不满足** |
| 同目录重复构建 | **2/2 不一致** | 确定性构建 | **不满足** |
| preflight 时的 G5 同版本引擎（Wasmtime 44.0.0）兼容性 probe | QuickJS 4/4 编译或解析失败；StarlingMonkey 实例化失败、放宽 table 后 `cabi_realloc` trap | 可编译、可实例化、可调用 | **不满足** |
| 真实 G5 admission | **12/12 拒绝；0 JS/TS receipt** | 可 admission 并产生 receipt | **无有效 G5 live path** |

---

## 1. 本文件的性质与边界

1. **只记录，不新跑。** 本文件不实现、不构建、不运行任何新的 JS/TS 组件；全部 JS/TS 数值、命令与计数复用 [G6-P0-A preflight 报告](v29-g6-preflight-js-report.md)，并用当前 [G5 runtime manifest](../../v29/wasm/pgagent_wasm/runtime_manifest.json) 的 ceilings 复核超限比例。本文件不产生新的机器证据。
2. **不结算 G6-3 gate。** `G6_3_PASS` 还要求 MoonBit envelope guest、RuntimeWorker opt-in + T1/T2、跨语言 parity、`g5h` 两轮 exact 等谓词；本文件只覆盖其中与 JS/TS 判定有关的事实，不能替代其余谓词，也不代表 G6-3 已启动或完成。
3. **不修改 matrix / ledger。** `E-G6-3-JS-VERDICT` 行与 `D-G6-06` 的状态变更由 G6-3 集成者按写入纪律在 [conformance matrix](v29-g6-conformance-matrix.md) 与 [deviation ledger](v29-g6-deviation-ledger.md) 中记录；本文件不属于这些文件的写域。
4. **不做 S3。** S3 的合同、语言树、工具链、资源模型与 gate 均未在本文件评估；`INCONCLUSIVE / 未评估` 是状态记录，不是负面判定，也不是 GO 的前置背书。

---

## 2. 判定口径

仓库存在两条 G6 scope 口径（[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md)、[guest contract §2](../designs/v29-g6-guest-contract-2026-12-28.md)）：

| 口径 | 语言集 | 本 verdict 的影响 |
|---|---|---|
| **A. 原始主设计最小集** | **C17 + Rust + JS/TS**（JS/TS 必须是非 LLVM 独立生态前端） | JS/TS S1 NO-GO 直接使 A 口径 **不能 PASS**；G6 只能 **NO-GO / BLOCKED** |
| **B. 当前 S1 实施口径（2026-12-27 裁决后）** | **C17 + Rust + MoonBit（MoonBit 条件准入）**，JS/TS 走 S3/deferred | 允许 S1 无 JS，但必须标 **G6-S1**、写明 A 未满足、且不得静默缩减语言集 |

本文件采用 **B 作为当前 S1 实施口径** 来记录 verdict，理由与合同一致：G5 ceilings 不放宽、不用 C/C++ 冒充 JS/TS、不创建假 JS 树。**这与“A 口径已满足”无关**——A 仍未满足，且不会因为本文件而改变。

`NO-GO` 的范围需要精确理解：它指 **在当前 G5 ceilings（component 65,536 B、memory 16 MiB、table 1,024、fuel 1e9、I/O 与 serialization 各 1 MiB、depth 1）、zero-import、WASI-off、fresh Store/Instance 与当前 engine 合同下，真实 JS/TS guest 不能通过 admission 与 live gate**。它不是对 JS/TS 语言、生态或工具链的一般性否定，也不是对 S3 的结论。

---

## 3. 复用的 preflight 证据

来源：[G6-P0-A preflight 报告](v29-g6-preflight-js-report.md)（2026-12-26）与 [preflight 汇总](v29-g6-preflight-summary.md)。该 spike 用真实 Node/npm/jco/componentizer/TypeScript 工具链，从 JS 与 TS 源码构建 `pgagent:fiber-core@1.0.0#fiber` 的 `step(input) = Ok(input || b":g6")` guest，并检查 zero-import、WASI-off、resolved surface、embedded declaration、资源上限、两轮 clean build 与真实 G5 admission 路径。其 `fiber.wit` 的 SHA-256 为 `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90`，与 G6-2 正式树使用的 expected WIT 字节一致，因此两者对 ABI surface 的比较是同字节口径。

### 3.1 工具链与 integrity

| 工具 | 版本 | integrity / SHA-256 |
|---|---|---|
| Node | **v24.23.0** | `894ae01870116658d6b7e55b0af48100b27f2929cd42a9da3b75be23efa7197e` |
| npm | **11.21.3** | `8e5f6f3429f8cdbe693cdc29904e9d5a7b127a494bd15c804bd54c7403bfcbe7` |
| `@bytecodealliance/jco` | **1.44.0** | `sha512-dp3q3fETI0a8+DDcMozUCRtIQHgIkSrxXgAj6X4gTAEb9+H60K+BX/oOmVtXWeLcIt6DVXrCVqT8aFePinJ7pA==` |
| `@bytecodealliance/componentize-js` | **0.25.1** | `sha512-844PTjG1JK1iIanDOI5fa5MsHtmGwDTlF947Z3M0Z1Tg+VDd+BRa5vveUT6gi+oUuklCKjo3q5pSz8UrEOLE6g==` |
| `componentize-qjs` | **0.6.2** | `sha512-i00NX8QbASz0TLU1Ph6OnTzPqpLlubUVHcKsHH/JURBRzVqVR6eEkKL3CYBglJZYc5Ofrg23od01Ge4jfUz38Q==` |
| `typescript` | **7.0.2** | `sha512-8FYau96o3NKOhbjKi/qNvG/W5jhzxkbdm5sj9AbZ/5T5sWqn3hJgLfGx27sRKZWTvyzCP8dLRBTf5tBTSRVUNA==` |

- npm 全量锁定文件 SHA-256 `246d20a953b947b082e9da3dd96ef92b2e791f98102a737c7ea3219c304dc476`（131,136 B）；所有安装均为 spike-local，未做全局安装。
- 引擎/适配层工件：StarlingMonkey embedding（componentize-js 0.25.1 自带）9,864,607 B，`241ba628850a3885b10996b359b454cbda580346a896086f53420b6b69069d66`；QuickJS native binding（componentize-qjs 0.6.2）33,862,720 B，`e59915bea5044ff78870eacaac9435947453a55b93cfb0766a9eb5070dc452a3`；jco CLI 28,675 B，`653a0bb7418cdf50eaae156a410151151219b37a0b30997c067f21ace410a79a`。
- 这组工件说明尺寸下限的结构性来源：**每个 component 都内嵌 JS 引擎**，引擎不能跨 component 共享，所以最小体积不是“构建参数没调好”，而是路线本身的成本。

### 3.2 构建变体与 WASI-off 配方

每个 clean round 构建 6 个变体（两轮共 12 base + 12 declared）：

1. `js-starlingmonkey` / 2. `ts-starlingmonkey`：`jco componentize ... --disable all`；
3. `js-quickjs-stub` / 4. `ts-quickjs-stub`：`jco componentize ... --backend qjs --backend-qjs-stub-wasi`；
5. `js-quickjs-opt-sync` / 6. `ts-quickjs-opt-sync`：`componentize-qjs ... --stub-wasi --opt-size --sync`。

TS 路线先用 `tsc 7.0.2` 把 `guest.ts` 编译为 `out/ts-out/guest.js`，再交给同一 componentizer。所有构建命令两轮均 exit 0。两轮 `npm ci --ignore-scripts` 均 exit 0。

### 3.3 ABI surface、zero imports 与 declaration

全部 12 个 declared component 一致：

- `wasm-tools validate` exit 0（base 与 declared 共 24 次）；
- `wasm-tools component wit` 的 outer world 为单一导出 `export step: func(input: list<u8>) -> result<list<u8>, string>`，**imports 为空**，WASI 未出现在 outer component imports 中；
- 追加唯一的 `pgagent:component` custom section（canonical declaration JSON，257 B，含 section header/name/data），`validate` 与 `component wit` 不受影响。

也就是说，**ABI 形式与 zero-import/WASI-off 语义本身是可构建的**；NO-GO 不是“JS 写不出正确的 guest 形状”，而是资源/引擎/确定性合同不兼容。

### 3.4 尺寸与 ceilings

当前 manifest（[`runtime_manifest.json` L3–L12](../../v29/wasm/pgagent_wasm/runtime_manifest.json)）的 ceilings 与 preflight 时一致：component 65,536 B、memory 16,777,216 B、table 1,024、fuel 1,000,000,000、input/output/serialization 各 1,048,576 B、depth 1。

| 变体（build-1 declared） | component B | 相对 65,536 | admission envelope B | 相对 1,048,576 |
|---|---:|---:|---:|---:|
| `js-starlingmonkey` | 11,315,915 | 172.667× | 15,088,521 | 14.390× |
| `ts-starlingmonkey` | 11,315,968 | 172.668× | 15,088,593 | 14.390× |
| `js-quickjs-stub` | 1,483,322 | 22.634× | 1,978,397 | 1.887× |
| `ts-quickjs-stub` | 1,483,070 | 22.630× | 1,978,061 | 1.886× |
| `js-quickjs-opt-sync` | 973,663 | 14.857× | 1,298,853 | 1.239× |
| `ts-quickjs-opt-sync` | **973,588（最小）** | **14.856×** | **1,298,753（最小）** | **1.239×** |

最小真实 component 的 SHA-256 为 `071b519cd38ca7fd6af0d899101753d709a5a6f612815bb9245ea82a9dc9f3bf`；build-2 同样全部超限。静态内存：StarlingMonkey 初始 9,502,720 B（145 pages）、QuickJS 1,441,792 B（22 pages），均低于 16 MiB；**table**：StarlingMonkey 7,712（超 1,024 的 7.53×），QuickJS `--opt-size --sync` 760（静态满足）。运行时 memory/table growth 因无法在 G5 上进入调用而未测得（见 §3.6、§4）。

### 3.5 确定性

| 比较 | 结果 |
|---|---|
| 两轮独立 clean build（不同 round 目录、不同 npm cache / `node_modules`） | **6/6 变体**的 base bytes、base SHA-256、declared bytes、artifact_digest 全部不一致 |
| 同目录、同 `node_modules`、同源码、同命令连续两次（仅改输出文件名） | **2/2 不一致**：`js-starlingmonkey` 11,315,699（`ef742099…`）vs 11,315,673（`b1c2431a…`）；`js-quickjs-opt-sync` 973,607（`10bcdf7b…`）vs 973,299（`b3d27408…`） |
| `tsc` 输出 | **两轮一致**：322 B，`8f8c47b823b6042b76fb7ae2d7de9eedc8b14b4cdb3f169fab65e4a443d94fa8` |

差异不只出现在末尾 custom section：例如 `js-quickjs-opt-sync` 两轮仅相差 5 B，但公共前缀内有 764,166 个差异字节、46,190 个差异区间，说明 component 内部（Wizer snapshot / engine 初始化状态）已不同。`tsc` 输出一致，所以非确定性发生在 **jco / componentize-js / componentize-qjs 的 componentization 阶段**，不是 TypeScript 编译。这直接使“两轮 clean build 字节/digest 一致”这一 G6 退出条件不成立。

### 3.6 真实 G5 admission 与 live path

G5 正例控制（既有 1,177 B echo component）在 disposable PostgreSQL 18.4 scratch 上完整跑通 admission → approval → build/attestation → CAS → 公开 `execute_step` → receipt（receipt `outcome=ok`、`fuel_consumed=383`、`fuel_limit=1,000,000,000`），证明该 spike 的 harness 有效。**但正例走的是 direct `execute_step`，不是 `RuntimeWorker(harness_opt_in=True)` + T1/T2**，因此它只是诊断控制，不构成 G6 live 证据（[guest contract §4.5](../designs/v29-g6-guest-contract-2026-12-28.md)）。

JS/TS 负例（两轮 × 6 变体 = 12 个 declared component）：

| 阶段 | 结果（12/12） |
|---|---|
| Python `inspect()` | `AdmissionReject(reason="binary_size_limit")` |
| G5 pinned resolver `admit-core` | `status=rejected, reason_code=input_too_large`，rc=2，`detail="input exceeds cap 65536; artifact digest omitted"` |
| SQL `artifact_admit`（含 replay，共 24 次） | `disposition=refused, reason_code=malformed_envelope` |
| SQL `wasm_artifact_approve_for_execution` | `disposition=refused, reason_code=malformed_envelope` |
| native `_execute_step_native` | `disposition=refused, reason_code=catalog_conflict`，`entered=0` |
| 公开 `pgagent_wasm.execute_step(bytea)` | `disposition=refused, reason_code=executor_unwired` |
| JS/TS 新增 receipt | **0**（最终 DB：`artifact_admissions=1` 仅 echo、`artifact_admission_rejections=0`、`step_receipts=1` 仅 echo） |

**层归属要点：** SQL admission 报 `malformed_envelope` 而不是 `binary_size_limit`，是因为 envelope 总长上限 1,048,576 B 在解码 artifact 之前就被超过；SQL 的 `octet_length(raw) > 65536` 分支没有执行到。同一 65,536 B 上限由 `inspect()` 与 pinned resolver 独立执行并已分别返回 `binary_size_limit` / `input_too_large`。**因此只提高 envelope 上限不够**：component 仍会在 65,536 B 检查处被拒绝，两个上限必须同时变更（或把 admission API 改为 CAS digest/引用式）。

**结论：JS/TS 没有有效 G5 live path。** 12/12 在 envelope/component 层被拒，公开入口 fail-closed 为 `executor_unwired`，未产生 admission/approval/build/attestation/receipt；没有任何 attempt 到达 `RuntimeWorker`、T1/T2、fuel 预算或跨语言 parity。

### 3.7 引擎兼容性（preflight 的 G5 合同 probe）

preflight 用与 G5 `runtime.rs` 相同的配置（component-model、fuel、epoch、Cranelift、`signals_based_traps(false)`、`macos_use_mach_ports(false)`、`max_wasm_stack=524,288`），但引擎版本是 **Wasmtime 44.0.0**，而不是当前 manifest 的 52.0.1（§4）。G5 的 Cargo feature 集为 `default-features=false, features=["runtime","cranelift","component-model"]`，**不含** `component-model-async`。

| 变体 | Wasmtime 44.0.0 结果 |
|---|---|
| `js/ts-starlingmonkey` | 编译成功；默认 table 1,024 下实例化失败：`table minimum size of 7712 elements exceeds table limits`（`max_table_desired=7,712`、`max_memory_desired=9,502,720`）。probe 把 table 上限临时提到 8,192（**仅诊断，不是 G5 放宽**）后可实例化，但调用 `step` 在 `cabi_realloc`（wasm function 3800）trap，`fuel_consumed=0` |
| `js/ts-quickjs-stub`（非 opt、async） | `compile_error: waitable.join requires the component model async feature` |
| `js/ts-quickjs-opt-sync` | `compile_error: wasm[11]::function[27]: ... type mismatch: expected i32 but nothing on stack`（offset 883） |
| 探索性 QuickJS 变体（async/sync × opt/non-opt） | 4/4 编译或解析失败：async 变体需要 `component-model-async`；sync 变体在同一旧 validator 处报类型验证错误 |

作为对照（**不是 G5 执行**）：相同字节在 wasm-tools 1.263.0 下 `validate` exit 0；用 Wasmtime **51.0.0** CLI 执行 `step`，6 个变体 × 3 种输入（空、`hello`、二进制 `[0,255,65]`）= **18/18** 正确返回 `input || ":g6"`（例如 `ok([104,101,108,108,111,58,103,54])`）。这证明 guest 源码语义正确，失败点在 G5 host 的引擎兼容性/资源上限，而不是 guest 逻辑。

**fuel：** JS/TS 在 G5 上未能进入实例化或调用，G5 口径的 fuel 消耗**未测得**；StarlingMonkey 在临时放宽 table 后于 `cabi_realloc` trap，`fuel_consumed=0`，不能作为有效 fuel 测量。这是残余未知项（§4 R-3）。

### 3.8 复用边界（必须与 GO/NO-GO 一起读）

1. **测得的不是 G6 envelope guest。** preflight guest 是 raw `preflight-step-v1`（`step(input) = input || ":g6"`），不是 `v29-harness-envelope-v1` 的 canonical CBOR request/response guest。正式 envelope guest 还要增加 CBOR 解析/校验与 response 构造，**只会在同一引擎与同一构建路线下更大**，不会更小。
2. **因此 973,588 B / 1,298,753 B 是下界，不是正式 G6 guest 的实测值。** 本 verdict 的 NO-GO 是一个下界论证：在 ceilings 不变的前提下，正式 envelope guest 至少同样超限。反过来说，本文件**不声称**已构建过 JS/TS envelope guest，也不声称测过它的 envelope 或 live 行为。
3. **正例控制不是 G6 live。** echo 1,177 B 的 direct `execute_step` 只证明 spike harness 可用，不能替代 `RuntimeWorker(harness_opt_in=True)` + T1/T2。

---

## 4. 引擎版本漂移与残余未知

**事实：** 当前 G5 engine 是 **Wasmtime 52.0.1**，`engine_fingerprint=92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5`（[manifest L23、L26](../../v29/wasm/pgagent_wasm/runtime_manifest.json)）；preflight 的 G5 合同兼容性 probe 用的是 **Wasmtime 44.0.0**，`engine_fingerprint=36389dc8…`；preflight 的语义对照用的是 **51.0.0**。三者不是同一坐标。

**关键点：preflight 记录的 `compiler_options_digest` 为 `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`，与当前 manifest 的 `compiler_options_digest` 相同；但 engine fingerprint 不同。** 这说明编译选项口径未变、引擎坐标变了，不能把 44.0.0 的 probe 结果直接当作 52.0.1 的结果。

**本文件不声称任何 Wasmtime 52.0.1 上的 JS/TS 执行结果。** 仓库中不存在这样的测量：G6-2 的离线 probe 只覆盖 C17/Rust golden/negative（且使用 wasmtime 51.0.0），JS/TS 从未在 52.0.1 上运行过。任何“52 上可行/不可行”的断言都需要新的、真实 engine 52 + 真实 G5 executor 的测量。[deep plan §6.2/§6.5](../plans/v29-g6-deep-plan-2026-12-28.md) 期望复用“Wasmtime 52 引擎层结果”，但该结果在仓库中不存在；本文件不伪造它，按残余未知 R-1 记录。

**为什么 NO-GO 不依赖该漂移：** 决定性理由是 **component 上限、envelope 上限、table 上限与构建非确定性**——它们由当前 manifest 的 ceilings（未变）与 componentizer 的构建行为（与引擎版本无关）决定。即使假设 52.0.1 能正确执行这些字节，尺寸仍超 component 上限 14.856×、envelope 仍超 1 MiB 上限 1.239×、两轮 clean build 仍不一致，**GO 仍不成立**。引擎不兼容是**第四个独立阻塞**，在 44.0.0 上已实测，在 52.0.1 上未测，属于残余未知，而不是对本 verdict 有利的证据。

残余未知/观察清单：

| # | 残余项 | 当前状态 | 对 verdict 的影响 |
|---|---|---|---|
| R-1 | Wasmtime 52.0.1 上的 JS/TS 编译/实例化/调用 | 未测；无测量存在 | 不改变 NO-GO（尺寸/确定性已独立阻断）；若未来放宽 ceilings，必须在真实 G5 52 上重测 |
| R-2 | JS/TS 的 G5 口径 fuel 与运行时 memory/table growth | 未测（未能进入调用） | 不改变 NO-GO；未来 GO 路径必须先测 |
| R-3 | 正式 envelope-v1 JS guest 的尺寸/envelope | 未构建；preflight 值只是下界 | 只会更大，不会使 NO-GO 转 GO |
| R-4 | parser 代际：preflight 的 `wasm-tools` 1.263.0 vs 当前 `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`（[manifest L28](../../v29/wasm/pgagent_wasm/runtime_manifest.json)） | preflight 在 parser-v2 关闭前完成 | 只影响字节级复验口径；65,536 B / 1 MiB 上限与代际无关，NO-GO 不变 |

---

## 5. 判定理由

按决定性从强到弱：

1. **D1 — component 字节上限（决定性，独立于引擎）。** 最小真实 JS/TS component 973,588 B，是 65,536 B 的 **14.856×**；jco 默认路线 11,315,915 B（172.667×）。由于每个 component 内嵌 JS 引擎且不能共享引擎，这不是调参问题。`inspect()` 与 pinned resolver 各自独立执行了 65,536 B 检查并拒绝。
2. **D2 — admission envelope 上限（决定性，独立于引擎）。** 最小 canonical envelope 1,298,753 B，是 1,048,576 B 的 **1.239×**；SQL admission/approval 在解码前即 `malformed_envelope`。只提高 envelope 上限不够，D1 仍会拒绝（§3.6）。
3. **D3 — table 上限（路线相关，对 StarlingMonkey 决定性）。** 默认 jco StarlingMonkey 初始 table 7,712，是 1,024 的 **7.53×**；QuickJS `--opt-size --sync` 静态 760 满足该上限，所以 D3 不是对所有路线的独立阻断，但对“jco 默认路线”是硬阻断。
4. **D4 — 构建非确定性（决定性，独立于引擎与 ceilings）。** 6/6 变体两轮 clean build 不一致，同目录重复 2/2 不一致，`tsc` 输出一致。G6 要求两轮 clean build 字节/digest 一致；当前 jco/componentize 路线无法满足。
5. **D5 — G5 同版本引擎不兼容（佐证性，受 §4 版本漂移限制）。** 在 44.0.0 上 QuickJS 4/4 编译或解析失败、StarlingMonkey 放宽 table 后仍 trap；在 52.0.1 上未测。该条支持“即使尺寸问题解决也还不能 GO”，但不单独承担 verdict。

**D1 + D2 + D4 已足以得出 NO-GO，且都不依赖 Wasmtime 版本。** D3 与 D5 进一步说明：即使只放宽某一项上限，路线仍不可行。

---

## 6. 任何未来 GO 所需的最小架构/scope 变更

GO 不是“再调一次构建参数”能得到的。最小必要变更分两层：架构变更（§6.1）与 scope/正式树变更（§6.2），缺一不可。

### 6.1 架构变更（G5 冻结面）

| # | 变更 | 最小量级 | 说明 |
|---|---|---|---|
| 1 | 提高 component bytes 上限 | QuickJS `--opt-size --sync` 路线 ≥ ~1,000,000 B；jco QuickJS stub 路线 ≥ ~1,600,000 B；StarlingMonkey 路线 ≥ ~12,000,000 B | 涉及 manifest/DDL/冻结 SQL 的 ceilings；属于 G5 冻结面变更 |
| 2 | 提高 admission/approval envelope 上限，或改为 CAS digest/引用式 admission | ≥ ~1,400,000 B（若保留 base64 artifact JSON） | 只改 envelope 不改 component 上限无效（§3.6） |
| 3 | 提高 table 上限（仅 StarlingMonkey 路线需要） | ≥ 7,712 elements | QuickJS 路线可保持 1,024 |
| 4 | 解决引擎兼容性 | 在**真实 G5 引擎（当前 52.0.1）**上完成 JS/TS 编译/实例化/调用，或升级/启用所需 feature，或改用面向该引擎的 componentizer | 不能再用 44.0.0 或 51.0.0 的 probe 代替；必须重测 fuel 与运行时 memory/table |
| 5 | 确定性 componentization | 两轮独立 clean build + 同目录重复均 byte-identical | 需定位 jco/componentize-js/componentize-qjs 中 Wizer snapshot / engine 初始化的非确定性来源，或换可复现路线 |

这些都是**架构/scope 决策**，需要用户或架构层明确接受；本文件不申请、不预授权、也不执行其中任何一项。当前 G5 ceilings、冻结 SQL、manifest 与 engine 坐标均未改变。

### 6.2 scope 变更与正式树

即使 6.1 全部完成，GO 仍需：

1. **新的 architecture/scope 决策记录**：明确 JS/TS 回到 S1（或明确按 A 口径完成），并更新 scope 文档与 deviation ledger；该决策不能由 verdict 文档自行给出。
2. **新建正式 JS 语言树** `v29/wasm/languages/js/**`，从源码构建（不得使用预构建 guest component），并具备 toolchain lock + integrity、build script、两轮 clean build digest、zero imports、WASI off、component/envelope 尺寸记录。
3. **通过与 G6-2 等价的 gate**：同一 `v29-harness-envelope-v1` 语义；`v29/wasm/vectors/**` 的 golden（9）与 ABI-negative（34）全覆盖；`RuntimeWorker(harness_opt_in=True)` + T1/T2 在真实 PostgreSQL 18.4 + 真实 G5 executor + `g5h` 上 live；每 attempt 恰 1 次 `execute_step`、receipt +1、无重复执行、无第二次 settlement；与 C17/Rust/MoonBit 的 response/output digest 跨语言一致；direct `execute_step` 不得作为 gate 证据；不得用 C/C++/C++20/WAT/host-side 调用替代。
4. **重新出具 verdict**：由新的证据与本文件之外的记录把 S1 改为 GO；在此之前，任何“JS 已可用/已通过”的表述都不成立。

**GO 不会静默发生：** 本文件不创建 `v29/wasm/languages/js/**`、不放宽任何 ceiling、不改 engine/manifest/冻结 SQL、不写 migration、不激活 production。任何 GO 都必须以一次显式的架构/scope 决策 + 一份通过 G6-2 等价 gate 的正式树为前提。

---

## 7. 与 A/B scope、`G6_3_PASS` 的关系

[deep plan §6.3](../plans/v29-g6-deep-plan-2026-12-28.md) 的 `G6_3_PASS` 中与 JS 有关的合取项，在本文件范围内的取值：

| 谓词 | 本文件提供的事实 | 是否满足 |
|---|---|---|
| `JS_TS_VerdictRecorded` | 本文件记录 S1 NO-GO 与 S3/deferred 状态 | 就 JS/TS 记录而言满足 |
| `JS_TS_Verdict ∈ {GO, NO-GO}` | `NO-GO` | 满足（取值为 NO-GO） |
| `ScopeAllowsS1WithoutJS` | 仅在 **B 口径**下为 true；A 口径下为 false | 条件满足（仅 B） |
| `NoJSTreeClaimed` | 未创建、未声称 JS 正式树 | 满足 |

但 `G6_3_PASS` 还包括 MoonBit envelope guest、`MoonBitRuntimeWorker_OptIn_T1_T2_PASS`、H5b/H5c 条件保留、C17/Rust/MoonBit 跨语言 parity、`G5H_AcceptTwice_Exact`、冻结 SQL 不变、无 production activation 等谓词。**这些不在本文件范围，本文件不结算 G6-3 gate，也不声称其已启动或完成。** 本文件只覆盖 JS/TS 事实；G6-3 的聚合状态（含 `E-G6-3-*` 行）由 [conformance matrix](v29-g6-conformance-matrix.md) 与 [deviation ledger](v29-g6-deviation-ledger.md) 记录，不由本文件结算。

由此得到两条硬结论：

- **A 口径：** 原始主设计 C17 + Rust + JS/TS 最小集**仍未满足**（`D-G6-01` 未关闭），G6 只能 **NO-GO / BLOCKED**，不能用 C17 + Rust + MoonBit 或 C/C++ 结果替代。
- **B 口径：** S1 允许无 JS 仅在已记录的 B 口径下成立；即便如此，G6-S1 也只能在 G6-3、G6-4 其余 gate 全部通过后才能声明，且必须同时写明 A 未满足。**本文件不能被用来宣称 G6 PASS 或 G6-S1 PASS。**

---

## 8. 非声明

- 不声明 **G6-3 PASS**、**G6-S1 PASS** 或 **G6 PASS**；本文件只是记录型 verdict。
- 不声明 JS/TS **production-ready**、可用于 S1、或已在任何 G6 live 路径上运行。
- 不声明 **S3/deferred 已评估**或已关闭；S3 状态是 **INCONCLUSIVE / 未评估**。
- 不声明已创建正式 JS 树或 JS/TS envelope-v1 guest。
- 不声明任何 **Wasmtime 52.0.1 上的 JS/TS 执行结果**；该测量不存在。
- 不声明 G5 ceilings、冻结 SQL、manifest 或 engine 坐标已变更或放宽。
- 不声明原始 **A 口径（C17 + Rust + JS/TS）** 已满足；它仍未满足。
- 不声明用 C/C++、C++20、WAT、预构建 wasm 或 host-side 调用替代 JS/TS 的结果可作为证据。
- 不声明“全部仓库测试 green”：`test_contracts.py` 的静态 preflight 仍有 pre-existing 的 single-loader 红灯（`D-G6-09`，见 [deviation ledger](v29-g6-deviation-ledger.md)），与本 verdict 无关但阻断更大范围的回归声明。
- 不声明 preflight 的正例控制（echo `execute_step`）是 G6 live 证据；它只是 spike harness 的诊断控制。
- 不声明本文件可替代 G6-2 等价 gate、正式 vectors、`g5h` 两轮 accept 或独立 review。

---

## 9. 引用

- [V29 G6 deep plan（2026-12-28）](../plans/v29-g6-deep-plan-2026-12-28.md)：§0 scope、§2 guest 合同、§6 G6-3 目标/工作项/gate/写域/证据、§9 最终声明纪律。
- [V29 G6 guest 合同冻结（2026-12-28）](../designs/v29-g6-guest-contract-2026-12-28.md)：§2 scope 裁决、§4.4 G5 ceilings 与隔离、§4.5 live 路径、§6 阶段状态、§7 不声明。
- [V29 G6 preflight JS/TS 报告（2026-12-26）](v29-g6-preflight-js-report.md)：工具链/integrity、构建变体、两轮 clean build、尺寸/envelope、admission 计数、Wasmtime 44/51 结果、替代路线与残余阻塞。
- [V29 G6 preflight 汇总](v29-g6-preflight-summary.md)：五路 preflight 结论与共同阻塞。
- [V29 G6 conformance matrix](v29-g6-conformance-matrix.md)：G6 行状态、`E-G6-3-JS-VERDICT` 行、风险 6。
- [V29 G6 deviation ledger](v29-g6-deviation-ledger.md)：`D-G6-01`（A/B scope）、`D-G6-06`（JS/TS NO-GO 与 verdict 要求）、`D-G6-09`。
- [V29 G6 baseline audit](v29-g6-baseline-audit.md)：§4 语言树、§6 JS/TS、§8 阻塞。
- [G5 runtime manifest](../../v29/wasm/pgagent_wasm/runtime_manifest.json)：ceilings（L3–L12）、engine 52.0.1（L23）、engine fingerprint（L26）、parser coordinate（L28）。
- [V29 主设计（2026-12-09）](../designs/v29-multilang-cordis-agent-2026-12-09.md)：§6.5 多语言矩阵、§13 G6 硬门槛、§13.4 写域、§16 完成定义。
- [Cordis Harness v1（2026-12-26）](../designs/v29-cordis-harness-contract-2026-12-26.md)：§5 envelope、§13 S1–S4 与 §13.2 scope。
- [Engine version policy（2026-12-27）](../designs/v29-engine-version-policy-2026-12-27.md)：parser-v2 与 G6 排序。
- [G6 preflight 任务书（2026-12-26）](../plans/v29-g6-preflight-subagent-tasks-2026-12-26.md)：G6-P0-A 任务卡与写集。

---

## 10. 本文件校验

- **链接：** 本文件全部相对链接在写入后逐项解析，目标文件均存在（G6 文档、plans/designs、`v29/wasm/pgagent_wasm/runtime_manifest.json`）。
- **空白字符：** `git diff --check` 对工作区 exit 0；本文件为新增未跟踪文件，另以无索引 diff 的 `--check` 与行尾空白扫描校验，无 trailing whitespace / space-before-tab。
- **公共安全：** 无本机绝对路径、临时目录或私有 scratch 路径，无凭据/令牌，无私有证据内容；只引用仓库内公开文档、版本号、大小、SHA-256/integrity 与计数。
- **写域：** 仅新增本文件；未修改代码、测试、语言树、其他文档、`.loopx` 或 G5H/R2/H5 证据；未 commit/push。
