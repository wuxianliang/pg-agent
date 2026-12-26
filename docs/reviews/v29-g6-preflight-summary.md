# V29 G6 preflight summary（2026-12-26）

**状态：** 五个 G6 preflight 子任务已执行并回报；主代理整合完成。**G6 正式实施尚未开启，G6 目前不是 ready。**  
**任务书：** `docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md`  
**基线：** 任务书页眉写 `2e1b2da1`；实际 lane 开始 HEAD 为 `3b819815`（提交任务书后）；执行期间 HEAD 因外部文档提交前进到 `d8348ead`。子任务均未修改受保护路径。  
**写集：** 子任务只写 `v29/.scratch/g6-preflight/<task-id>/**` 与各自报告；主代理只新增本汇总。未 commit/push，未调用真实 provider，未连接真实/共享数据库，未写 shared `pgembed` prefix。

## 1. 结果总表

| Task | Verdict | 核心结果 | 主要阻塞 |
|---|---|---|---|
| **G6-P0-A JS/TS** | **NO-GO** | 工具齐全，JS/TS 均从源码构建出真实 component；但最小 QuickJS `--opt-size --sync` component 973,588 bytes（65,536 上限的 14.856×），admission envelope 1,298,753 bytes（1 MiB 上限的 1.239×）；Wasmtime 44.0.0 不能正确编译/运行这些 component；6/6 变体两轮 clean build 字节/digest 不一致 | 当前 G5 合同下 JS/TS 不可行；需要架构决策 |
| **G6-P0-B G5 packaging** | **GO（有边界）** | pinned SQL `9373352b...` 与 generated SQL `9c9be868...` 差异只有源码行号注释和 `_payload` → `payload` 参数名；不是 ABI/安装语义变化；pinned SQL/control + fresh library 两轮 fresh install 到 16、replay、restart、15→16 upgrade、全部 G5 gates 通过 | clean-clone 的 `ensure_g5_executor_package()` 仍会因 generated SQL ≠ pinned 失败；需要 supported staging 路径 |
| **G6-P0-C C17** | **GO** | component 1,194 bytes，`artifact_digest=28f6cf56...`；两轮 clean build 一致；真实 G5 admission/approval/build/attestation/CAS/execute_step/receipt 通过；E golden 15/16 | 1 个 golden 被 G5 1 MiB CBOR envelope 阻塞；1 个 G5 UTF-16 gap；11 个 runtime-unverified；legacy core export 名问题 |
| **G6-P0-D Rust** | **GO** | component 4,735 bytes，`artifact_digest=af3c031d...`；Rust 1.96.0 + `wasm32-wasip2` + `wit-bindgen 0.64.1` 离线构建；两轮 clean build 字节一致；真实 G5 路径通过；E golden 19/20 | 1 个 golden 被 1 MiB envelope 阻塞；1 个 ABI-negative 的 trap reason 分类差异；11 个 runtime 负例、1 个 G5 UTF-16 gap；无公开 build/attestation producer API |
| **G6-P0-E vectors** | **GO（仅 corpus 交付）** | golden 16 cases；ABI-negative 54 cases + 2 controls；31 个必需类别全覆盖；validation 1,129/1,129；两轮一致 | 11 个 runtime-unverified；1 个 G5 UTF-16 gap；1 MiB envelope 边界；正式 `v29/wasm/vectors/**` 尚未落地 |

**综合判定：** C17、Rust、vectors、packaging 的 preflight 已给出可用结果；**JS/TS 是硬 NO-GO**。G6 正式实施前必须解决 JS/TS 路线和下列共同阻塞，不能把五个 preflight 的 GO 当成 G6 gate pass。

## 2. 关键发现

### 2.1 JS/TS 是当前最大阻塞

报告：[v29-g6-preflight-js-report.md](v29-g6-preflight-js-report.md)

- 真实 JS/TS 工具链：Node v24.23.0、npm 11.21.3、jco 1.44.0、componentize-js 0.25.1、componentize-qjs 0.6.2、TypeScript 7.0.2；全部 lane-local 安装并记录 integrity。
- 所有 6 个变体 outer world 都是 `step: func(input: list<u8>) -> result<list<u8>, string>`，imports 为空、WASI 未进入 outer imports、`pgagent:component` declaration 唯一且 canonical、`wasm-tools validate` 通过；说明 **JS/TS 语义和 ABI 形式本身可构建**。
- 失败是实测合同不兼容：
  1. 最小真实 JS/TS component（QuickJS `--opt-size --sync`，含 declaration）973,588 bytes，超过 65,536 上限 14.856×；最小 admission envelope 1,298,753 bytes，超过 1 MiB 上限 1.239×。
  2. jco StarlingMonkey component 约 11.3 MB；jco QuickJS stub 约 1.48 MB；都无法通过当前 component 上限。
  3. Wasmtime 44.0.0（G5 同版本）对 QuickJS sync/async 变体有 validator/feature 问题；StarlingMonkey 在放宽 table 后调用 `step` 于 `cabi_realloc` trap。相同字节在 wasm-tools 1.263.0 和 Wasmtime 51.0.0 上正常，但不是 G5 执行。
  4. 6/6 变体两轮 clean build 的 base/declared bytes 和 `artifact_digest` 全部不一致；`tsc` 输出一致，非确定性来自 jco/componentize 阶段（Wizer/engine 初始化）。
  5. 真实 G5 正例控制 echo 可完整通过 admission → approval → build/attestation → CAS → execute_step → receipt；JS/TS 负例 12/12 在 component/envelope 层被拒，未产生 admission/approval/build/receipt。
- 结论：**当前 G5 core ABI / WASI-off / zero-import / 资源上限 / Wasmtime 44.0.0 合同下，JS/TS 不可行，且不是工具缺失。** 若产品上必须保留 JS/TS，必须先拍板：提高 component/envelope/table 上限、解决 Wasmtime 44 兼容性、建立确定性 componentization 路线。若这些变更不被接受，G6 三语言最小集必须显式重裁，不能静默缩减。

### 2.2 G5 packaging

报告：[v29-g6-preflight-packaging-report.md](v29-g6-preflight-packaging-report.md)

- pinned install SQL `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`；`cargo pgrx schema` / `cargo pgrx package` 生成 SQL `9c9be86883041122b5bbf4203384e363a2d5c05718b80e8a1bed4180d1937126`。
- 完整 diff 只有源码行号注释（`src/lib.rs:15`→`:42`、`:21`→`:48`）和 `_payload`→`payload` 参数名。
- wrapper symbol、`MODULE_PATHNAME`、`probin`/`prosrc`、extension member 集合、control、owner/ACL/search_path、step 15 的 GRANT/REVOKE 均一致；**不是 ABI/安装语义变化**。
- 差异是 SQL 元数据/named-argument API 变化：pinned 安装后 `_execute_step_native(_payload => ...)` 可用，generated 安装后 `payload =>` 可用；位置参数两者都可用；当前 G5 代码/测试没有 named-argument 调用。
- generated SQL 会被 step 15 guard 拒绝（`guard_artifact_invalid` / `extension install script digest drifted`）；保留 pinned 1.0.0 SQL/control 作为 canonical，generated 输出只作兼容性检查；不需要为 1.0.0 新开 extension version。
- 两轮 fresh install 到 16、replay、restart、15→16 upgrade、G5 registry/admission/role audit/approval/executor gates 均通过；shared `pgembed` prefix 未写入。
- 主要剩余问题：`test_g5_executor_registry.py` 的 `ensure_g5_executor_package()` 在 package 缺失时会重建 generated SQL 并因 digest 不符失败；G6 正式实施前应提供“pinned SQL/control + fresh library”的 supported staging 路径（或独立 packaging 脚本）。
- release dylib 字节不一致（Mach-O `LC_UUID` 和私有 target 路径）仍是 observed，不是行为/catalog 不一致。

### 2.3 C17 / Rust / vectors

- **C17**：component 1,194 bytes；artifact_digest `28f6cf56a5f72eb531744920e51cd366e3a048a86802d397ba3bab07fb1569d6`；真实 G5 路径成功；两轮 clean build 一致。E golden 15/16，1 个边界输入（1,048,573 bytes）被 G5 CBOR envelope 1 MiB 总限制拒绝；ABI-negative 54+2 中 1 个 UTF-16 gap、11 个 runtime-unverified。legacy core export 名与 `component new --reject-legacy-names` 的冲突需要 G6 决定。
- **Rust**：component 4,735 bytes；artifact_digest `af3c031d8fb16f3798c44fa8d3a57d0434c10d90131ac988639454cd484c734f`；Rust 1.96.0 + `wasm32-wasip2` + `wit-bindgen 0.64.1` 离线构建；两轮 clean build 一致；真实 G5 路径成功；E golden 19/20（1 个 1 MiB envelope 阻塞）；ABI-negative 45/45 component cases 三层匹配；11 个 runtime cases 中 10 个 reason/entered 匹配，1 个分类差异 `NEG-RETURN-AREA-POINTER-01`（G5 返回 `memory_exceeded`，E 期望 `trap`）。
- **Vectors**：golden 16；ABI-negative 54 + 2 controls；31 个必需类别 0 missing；validation 1,129/1,129；两轮一致；11 个 runtime-unverified、1 个 G5 UTF-16 gap；需要迁移到正式 `v29/wasm/vectors/**` 并补 live executor gate。

### 2.4 共同阻塞（G6 正式实施前）

1. **JS/TS 路线未决**：当前合同下 NO-GO；必须决定是调整 G5 component/envelope/table 上限、Wasmtime 44 兼容性和确定性构建，还是显式重裁 G6 语言集。
2. **G5 UTF-16 string-encoding gap**：当前 G5 resolver 接受 UTF-16 string encoding，并给出与 UTF-8 相同的 surface digest；G6 必须绑定 canonical string encoding 或在 admission 前拒绝。
3. **1 MiB CBOR envelope vs 1 MiB input/output ceiling**：E golden 的最大输入（1,048,573 bytes）无法通过公开 `execute_step`；G6 必须决定 envelope framing、direct component harness 或明确收窄正式边界。
4. **公开拒绝 reason surface**：G5 公开 `execute_step` 把 trust-chain 拒绝（`input_too_large` / `malformed_envelope` / `depth_exceeded` 等）掩盖为 `executor_unwired`；G6/G7 需要公开 reason surface 或 gate 层区分。
5. **G5 无公开 build/attestation producer API**：preflight 按 G5 测试方式直接插入 `artifact_build` / `artifact_build_attestation`；G6 正式 pipeline 需要真实 producer 合同。
6. **Packaging staging**：clean-clone 需要 supported “pinned SQL/control + fresh library” staging 路径；raw `cargo pgrx package` 不能直接通过 step 15 guard。
7. **trap reason taxonomy**：`NEG-RETURN-AREA-POINTER-01` 的 G5 `memory_exceeded` vs E `trap` 需要定案。
8. **C17 legacy core export 名**：若 G6 要求 standard32/reject-legacy-names，需要显式 rename/构建步骤。
9. **named-argument 兼容策略** 和 **release dylib 字节复现**：当前位置参数调用正常；未来若开放 named-argument 或要求字节级可复现，需要单独决策。
10. **G6 正式 vectors 尚未落地**；preflight scratch 不能直接当作 G6 gate 证据。

## 3. 结论与下一步

**结论：G6 正式实施尚未 ready。** C17、Rust、vectors、packaging 的 preflight 结果可用；JS/TS 是硬 NO-GO；此外还有 UTF-16 gap、1 MiB envelope 边界、公开拒绝 reason、build/attestation producer、packaging staging 等共同阻塞。

**建议下一步：**

1. **先做架构/用户决策**：
   - JS/TS：接受提高 G5 上限并解决 Wasmtime 44/确定性构建，还是显式重裁 G6 语言集（不能静默缩减）；
   - UTF-16 string encoding：在 resolver/surface model 绑定 canonical encoding，还是 expected contract 显式 encoding-aware；
   - 1 MiB envelope 边界：调整 envelope、增加 direct component harness，或明确收窄正式边界；
   - public `execute_step` reason surface；
   - build/attestation producer API；
   - packaging staging 路径；
   - trap reason taxonomy / C17 legacy export / named-argument / dylib reproducibility。
2. **在决策前不要进入 G6 正式 JS/TS 实现。** 可以先推进不依赖 JS/TS 的 G6 公共工作：UTF-16 gap 修复、vectors 正式化、build/attestation producer、packaging staging、public reason surface。
3. **G7 仍未开始。** G7 正式 native/SQL 实施建议在 G6 最小语言集通过后；host import 在 reentry 矩阵通过前保持关闭；G7 还需先修 §13.4 写边界（G5 native/linker/firewall/budget/resolver/trust chain/migration/ACL）。
4. **Production activation 仍未启用**；不是 G6/G7 前置；当前不写 shared `pgembed` prefix。

## 4. 报告索引

- [JS/TS preflight](v29-g6-preflight-js-report.md)
- [G5 packaging preflight](v29-g6-preflight-packaging-report.md)
- [C17 preflight](v29-g6-preflight-c17-report.md)
- [Rust preflight](v29-g6-preflight-rust-report.md)
- [Vectors preflight](v29-g6-preflight-vectors-report.md)

原始证据位于 `v29/.scratch/g6-preflight/{js,packaging,c17,rust,vectors}/`（ignored）。本汇总和五份报告目前未 commit/push；子任务均未触碰受保护路径。
