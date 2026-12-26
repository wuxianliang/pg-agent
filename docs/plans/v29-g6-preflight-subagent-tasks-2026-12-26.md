# V29 G6 开启前子代理任务书（2026-12-26）

**状态：** G6 preflight 任务书，不是 G6 实施计划，不授权 G6/G7 通过，也不授权 production activation。  
**基线：** `main` / `2e1b2da1`（2026-12-26）  
**依据：** `docs/reviews/v29-g5-conformance-matrix.md`、`docs/reviews/v29-g5-deviation-ledger.md`、`docs/designs/v29-g5-executor-architecture-migration-decision-2026-12-26.md`、`docs/plans/v29-g5-executor-2026-12-26.md`、主设计 §6/§7/§13/§13.4，以及 2026-12-26 的 RepoPrompt Oracle 双 lane 规划。

本文件把 G6 开启前的独立调查拆成 5 个可以并行执行的子代理任务，另列主代理整合任务。每个任务只写自己的 scratch lane 和报告，**不直接改受保护的生产文件，不 commit/push**。主代理负责复核、决定是否推进 G6 正式 deep plan，并在需要时把候选文件提升到 `v29/wasm/languages/**` 等正式路径。

---

## 1. 当前共同基线

### 1.1 已有事实

- G5 executor 已到 WP6 closeout；`g5` profile 应用到 `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16`；version 6 保持 deferred；unknown probe 17。
- G5 架构为 PostgreSQL 18.4 库内 pgrx extension `pgagent_wasm`；host 使用 Rust 1.99.1、cargo-pgrx/pgrx 0.20.1、Wasmtime 44.0.0。
- 唯一生产执行入口为 `pgagent_wasm.execute_step(bytea)`；G5 只覆盖 zero-import core world `pgagent:fiber-core@1.0.0#fiber`。
- G5×G3/G4 live gate `test_g5_g3_g4_integration.py` 两轮 238 cases pass；G5 全套 live gates、G3 regression（26 gates / 1318 cases）、G0 validators 均通过。
- G5 production activation 未启用：无 production target；shared `pgembed` prefix 当前无 `pgagent_wasm*` 文件；`v29.migrations` 公开入口只有 scratch `accept`。
- G6/G7 尚未实现：当前没有 `v29/wasm/languages/**`、`v29/wasm/vectors/**`、`v29/wasm/host_import.py`、`v29/wasm/capability.py`、`v29/wasm/query_log.py`、`v29/wasm/pgagent_wasm/wit/fiber-host.wit`、`v29/tests/test_multilang.py`、`v29/tests/test_host_import.py`、`v29/tests/test_reentry.py`，也没有 G6/G7 conformance matrix/deviation ledger。
- G0 candidate freeze 未签认，D6 JS/TS zero-import 仍是 G6 风险；G1 skeleton 不是 gate pass；G2-Core closed 但 integrated incomplete；G3 accepted；G4 S0–S3 green，D-G4-03…08 open。这些历史债务不整体阻塞 G6 preflight，但 G6/G7 不能借机声称它们已关闭。

### 1.2 所有子代理必须遵守

1. **工作目录：** `/Users/wxl/Projects/pg-agent`，基线 HEAD `2e1b2da1`。开始前记录实际 `git rev-parse HEAD`。
2. **只写自己的 lane 和报告：**
   - scratch：`v29/.scratch/g6-preflight/<task-id>/**`
   - 报告：`docs/reviews/v29-g6-preflight-<task-id>-report.md`
   - 不得写 `_shared/`、其他 task 的 lane/报告、`v29/wasm/**`、`v29/migrations.py`、`v29/wasm/pgagent_wasm/**`、`v29/tests/**`、`v26/**`、G0/G1/G2/G3/G4/G5 冻结文件、`uv.lock` 或共享 `pgembed` prefix。
3. **不 commit、不 push。** 需要改 tracked 文件时，只在报告中给 proposed path/diff，不直接应用。
4. **不创建 owner signoff、activation record、authorization digest 或类似审批层。** 直接用户指令就是当前本地实验许可；production write 仍不在本任务范围。
5. **不联网调用真实 provider；不连接真实/共享数据库。** 使用 disposable scratch PostgreSQL 18.4；优先使用本机缓存和离线构建。JS/TS 若必须下载 Node/jco 依赖，只允许 lane-local 安装并记录 registry/版本/integrity；不得全局安装，不得调用真实 provider。
6. **不覆盖旧证据。** 每次实验使用新 run 目录；失败、NO-GO、INCONCLUSIVE 都保留。
7. **结论只能是 `GO` / `NO-GO` / `INCONCLUSIVE`。** 缺失工具、版本漂移、无法复现或无法证明时写 `INCONCLUSIVE`，不得写成 GO。
8. **不把 v26、W1、W4、core-tightening 草案直接当 V29 合同或 gate 证据。** 可以引用方法/反例，但必须明确标注“reference only”。

### 1.3 共同 preflight core 语义

为了五个任务能独立比较，G6 preflight 统一使用以下 test-only 语义；它不是 G6/G7 的生产 step 合同：

```wit
package pgagent:fiber-core@1.0.0;

world fiber {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

`preflight-step-v1`：

```text
step(input) = Ok(input || b":g6")
```

- 空输入返回 `b":g6"`。
- 输入和输出均为确定性的原始字节；不使用 JSON 序列化、不使用语言运行时随机性。
- 只允许 zero-import / WASI-off；不得引入 `invoke`、`query`、capability 或 host world。
- 该语义只用于 G6 preflight 的跨语言比较；G6 正式 golden corpus 由 `G6-P0-E` 产出，正式 G6 实施再决定是否沿用。

### 1.4 G5 当前资源上限（preflight 必须实测，不得放宽）

| 项 | 上限 |
|---|---:|
| component bytes | 65,536 |
| guest memory | 16 MiB |
| table elements | 1,024 |
| fuel | 1,000,000,000 |
| input/output | 1 MiB |
| depth | 1 |

超出上限时，任务必须报告真实拒绝结果；不得为了通过而放宽 G5 限制。若需要放宽，作为“需用户/架构拍板”项记录，不在 preflight 中修改。

---

## 2. 任务矩阵

| Task | 名称 | 依赖 | 写入 lane | 报告 |
|---|---|---|---|---|
| **G6-P0-A** | JS/TS jco feasibility spike | 无 | `v29/.scratch/g6-preflight/js/` | `docs/reviews/v29-g6-preflight-js-report.md` |
| **G6-P0-B** | G5 packaging reconciliation | 无 | `v29/.scratch/g6-preflight/packaging/` | `docs/reviews/v29-g6-preflight-packaging-report.md` |
| **G6-P0-C** | C17 guest preflight | 无 | `v29/.scratch/g6-preflight/c17/` | `docs/reviews/v29-g6-preflight-c17-report.md` |
| **G6-P0-D** | Rust guest preflight | 无 | `v29/.scratch/g6-preflight/rust/` | `docs/reviews/v29-g6-preflight-rust-report.md` |
| **G6-P0-E** | Shared golden / ABI-negative corpus | 无 | `v29/.scratch/g6-preflight/vectors/` | `docs/reviews/v29-g6-preflight-vectors-report.md` |
| **G6-INT** | 主代理整合与 G6 决策 | A–E 完成后 | 不写子任务 lane | `docs/reviews/v29-g6-preflight-summary.md` |

A–E 可以并行。A/C/D 如果暂时没有 E 的 corpus，先用本文件 §1.3 的 `preflight-step-v1`；E 完成后主代理可要求 A/C/D 用 E 的 corpus 补跑。B 独立，不依赖语言任务。

**如果只能先做两件：** 先做 **G6-P0-A（JS/TS）** 和 **G6-P0-B（G5 packaging）**，与 Oracle 的优先级一致。

---

## 3. 子代理任务卡

### G6-P0-A — JS/TS jco feasibility spike

**目标：** 判断在 G5 当前 core ABI、WASI-off、zero-import 和资源上限下，真实 JS/TS guest 是否能被构建、复现并通过 PostgreSQL 18.4 的 G5 executor 执行。

**必须完成：**

1. 记录并锁定 Node、npm、jco、componentizer、JS engine、adapter、TypeScript 的精确版本和 integrity hash；优先使用本机缓存/离线安装。
2. 用 JS 和 TS 各实现 `preflight-step-v1`，产出真实 component；不得用预构建 wasm 或 C/C++ 代替 JS/TS。
3. 检查 component：
   - zero imports、WASI off；
   - 完整 resolved surface、embedded `pgagent:component` declaration、custom section；
   - component bytes ≤ 65,536；实测 guest memory、table、fuel 是否满足 §1.4；
   - 如出现 WASI/CLI imports、Node sidecar 或超出当前上限，记录真实 NO-GO/INCONCLUSIVE，不绕过。
4. 通过真实 G5 路径验证：admission、approval、build/attestation、CAS、公开 `pgagent_wasm.execute_step(bytea)`、receipt；不要只验证 `wasm-tools` 或 host-side 调用。
5. 两套独立 clean build（不同 target/cache 目录），比较最终 component bytes 和 `artifact_digest`；记录两次构建命令、退出码、digest。
6. 如果 jco 路线失败，记录精确失败原因；可以在同一 lane 内评估一个合格的替代非 LLVM JS/TS 路线，但不得把 C/C++ 或 C++20 当作 JS/TS 的替代。
7. 评估 jco 路线对 G6 正式三语言方案的影响：工具链复杂度、component 尺寸、初始化预算、CI 复现性。

**禁止：**

- 开启 WASI、增加 Node sidecar、增加 G7 host import；
- 放宽 component/memory/table/fuel/input/output/depth 上限；
- 修改 core expected WIT、G5 resolver、G5 SQL/control/install SQL；
- 把合成 WAT 或 host-side 调用成功当成 JS/TS guest 成功；
- 使用 C++20 或其它 LLVM 语言冒充 JS/TS 独立生态。

**退出条件：**

- `GO`：JS 和 TS 均从源码构建、zero-import、真实 G5 admission/execute_step 通过、两轮 clean build 字节/digest 一致、资源上限满足。
- `NO-GO`：明确证明在当前合同/资源上限/工具链下不可行；记录最小必要变更（例如尺寸上限、工具链路线）供用户/架构决策。
- `INCONCLUSIVE`：工具链、依赖或验证条件不完整；列出缺失项和下一步。

**报告：** `docs/reviews/v29-g6-preflight-js-report.md`。必须包含工具链表、精确命令/退出码、component/admission/receipt 证据、两轮构建结果、资源计数、最终 verdict、剩余阻塞、是否建议进入 G6 正式 JS/TS pipeline。

---

### G6-P0-B — G5 packaging reconciliation

**目标：** 解决 G5 的 canonical install SQL/control 与当前 `cargo pgrx package` 生成结果之间的差异，确认 G5 executor package 是否可稳定重建、安装、升级和复验；为 G6/G7 和未来 production activation 提供可信 packaging 结论。

**已知事实：**

- step 15 固定的 `pgagent_wasm--1.0.0.sql` digest 为 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`。
- 从当前 `v29/wasm/pgagent_wasm/src/lib.rs` 重新运行 `cargo pgrx package` 会生成不同的 SQL（当前实测 digest `9c9be86883041122b5bbf4203384e363a2d5c05718b80e8a1bed4180d1937126`），差异包括源码行号和参数名（例如 `_payload` vs `payload`）。
- 当前 G5 测试使用 pinned SQL/control + 新构建 library；step 15 validator 检查 pinned SQL/control digest。

**必须完成：**

1. 复制/使用自己的 lane 中的 package 构建输出，**不修改** `v29/.scratch/g5-executor-wp1/package`、`v29/wasm/pgagent_wasm/sql/pgagent_wasm--1.0.0.sql`、`pgagent_wasm.control` 或 step 15 文件。
2. 对比：
   - `cargo pgrx schema` / `cargo pgrx package` 输出；
   - pinned `pgagent_wasm--1.0.0.sql` 和 control；
   - `executor_ddl_manifest.json`、`runtime_manifest.json`；
   - 源码行号、参数名、注释、wrapper symbol、`probin`/`prosrc`、extension member、owner、ACL、`search_path`、GRANT/REVOKE。
3. 判断差异是 **metadata-only** 还是 **ABI/安装语义变化**；检查 named-argument 调用是否兼容；不要只看 SQL 文本 diff。
4. 在 disposable PG 18.4 上做两轮验证：
   - fresh install 到 16、replay、restart；
   - 14→15→16 或 15→16 的 upgrade（按当前迁移能力）；
   - G5 registry/role audit/trust chain/budget/firewall；
   - extension member/owner/ACL/probin/prosrc/search_path 与 manifest 一致；
   - pinned SQL 与生成 SQL 分别作为候选时的兼容性结果（如生成 SQL 不能直接通过，记录原因）。
5. 给出 canonical artifact 建议：
   - 保留 pinned 1.0.0 SQL/control，生成器输出作为兼容性检查；或
   - 若确有 ABI/安装语义变化，提出新的 extension version + upgrade script + additive migration 方案（只在报告中提出，不实施）。
6. 记录两轮 library/control/SQL 的 SHA-256、构建命令、工具链版本、环境变量（`CLANG_NO_DEFAULT_CONFIG=1` 等）。

**禁止：**

- 修改 step 14/15/16 的 SQL、control、manifest 或历史 migration；
- 回写 pinned digest 以“让它通过”；
- 修改 shared `pgembed` prefix；
- 把生成 SQL 的差异直接当成可忽略的 cosmetic 差异；必须有 named-argument/extension member/ACL 证据。

**退出条件：**

- 给出 `GO`/`NO-GO`/`INCONCLUSIVE`，明确“当前 pinned package 是否可稳定复现/安装/升级”；
- 明确 canonical artifact 建议和任何需要用户/架构决定的 packaging 变更；
- 两轮 fresh install/replay/restart/trust/firewall 证据齐全，或如实记录失败。

**报告：** `docs/reviews/v29-g6-preflight-packaging-report.md`。

---

### G6-P0-C — C17 guest preflight

**目标：** 锁定 C17 guest 工具链和构建配方，产出真实 zero-import core component，证明它能通过 G5 admission/approval/execute_step，并为 G6 C17 正式 pipeline 提供最小构建合同。

**必须完成：**

1. 记录 C17 工具链：clang 路径/版本、wasm target、linker、`wasm-tools 1.263.0`、component embed/new 用法、flags、环境变量、integrity hash。
2. 在 lane 内实现 `preflight-step-v1` 的 C17 guest；参考 W1 S4 的 C17 构建配方，但不得直接复制旧 gate 结果。
3. 构建 core component：
   - `clang --target=wasm32 -O2 -nostdlib -fno-builtin -Wl,--no-entry -Wl,--export-memory ...`（按实际工具链调整并记录）；
   - `wasm-tools component embed` + `component new`（若该配方需要）；
   - `wasm-tools validate` / `component targets`。
4. 检查 zero imports、WASI off、resolved surface、embedded declaration/custom section；资源上限 §1.4。
5. 通过真实 G5 admission、approval、build/attestation、CAS、公开 `execute_step` 和 receipt；验证 `preflight-step-v1` 的输入输出。
6. 两轮独立 clean build，比较 component bytes 和 `artifact_digest`；记录命令、退出码、digest、工具链。
7. 对 E 的 golden/ABI-negative corpus（若已存在）补跑；若 E 尚未完成，使用 §1.3 语义并明确标注。

**禁止：**

- 使用 WASI、host import、Node/Python sidecar；
- 使用预生成 wasm 或旧 W1 组件冒充新构建；
- 修改 G5 core WIT/resolver/SQL/control；
- 把 C17 成功外推为 Rust/JS/TS 成功。

**退出条件：**

- `GO`：从源码构建、zero-import、真实 G5 路径通过、两轮 clean build 字节/digest 一致、资源上限满足；
- `NO-GO`/`INCONCLUSIVE`：记录精确工具链/构建/执行失败和缺失项。

**报告：** `docs/reviews/v29-g6-preflight-c17-report.md`。

---

### G6-P0-D — Rust guest preflight

**目标：** 锁定 Rust guest 工具链和离线构建配方，产出真实 zero-import core component，证明它能通过 G5 admission/approval/execute_step，并为 G6 Rust 正式 pipeline 提供最小构建合同。

**必须完成：**

1. 使用独立于 G5 host 的 guest 工具链：
   - 先复验 Rust `1.96.0`；
   - `wasm32-wasip2` target；
   - `wit-bindgen 0.64.1`（或明确记录实际锁定版本）；
   - `wasm-tools 1.263.0`；
   - 独立 `Cargo.toml`、`Cargo.lock`、`toolchain.lock`、vendor/target 目录。
2. 在 lane 内实现 `preflight-step-v1` 的 Rust guest；按 W1 S4 经验使用 `no_std + alloc + core` 或等价方式，确保没有 WASI imports、没有 std runtime 依赖。
3. 记录构建命令（如 `cargo +1.96.0 build --target wasm32-wasip2 --offline --locked`）、`CARGO_TARGET_DIR`、vendor 来源、network 使用（应尽量为零）、`wasm-tools validate`/`component targets`。
4. 检查 zero imports、WASI off、resolved surface、embedded declaration/custom section；资源上限 §1.4。
5. 通过真实 G5 admission、approval、build/attestation、CAS、公开 `execute_step` 和 receipt；验证 `preflight-step-v1` 输入输出。
6. 两轮独立 clean build，比较 component bytes 和 `artifact_digest`；记录命令/退出码/digest。
7. 对 E 的 golden/ABI-negative corpus（若已存在）补跑；若 E 尚未完成，使用 §1.3 语义并明确标注。

**禁止：**

- 修改 G5 host 的 Rust 1.99.1/pgrx 0.20.1/Wasmtime 44.0.0；
- 使用默认 nightly 或 `wasm32-unknown-unknown` 代替 `wasm32-wasip2`；
- 使用 `cargo-component` 作为未经实测的必需路线；
- 修改全局 cargo config、仓库根 `Cargo.lock`/`uv.lock`；
- 使用预构建 wasm、WASI、host import 或 G7 capability。

**退出条件：**

- `GO`：从源码构建、zero-import、真实 G5 路径通过、两轮 clean build 字节/digest 一致、资源上限满足；
- `NO-GO`/`INCONCLUSIVE`：记录精确工具链/构建/执行失败和缺失项。

**报告：** `docs/reviews/v29-g6-preflight-rust-report.md`。

---

### G6-P0-E — Shared golden / ABI-negative corpus

**目标：** 为 G6 preflight 建立独立、机器可读、可复用的 core-world golden corpus 和 ABI-negative 向量，供 C17/Rust/JS/TS 任务和 G6 正式实施使用；不要复制 v26 向量作为 V29 gate。

**必须完成：**

1. 以 G5 当前 core expected WIT（`pgagent:fiber-core@1.0.0#fiber`）为唯一 ABI 输入，定义 `preflight-step-v1` 的 golden 向量：
   - 正例：空输入、ASCII、二进制/非 UTF-8 bytes、单字节、边界长度、重复运行；
   - 每个 case 记录 input bytes、expected output bytes、预期 digest/语义；
   - 期望 `step(input) = input || b":g6"`。
2. 定义 ABI-negative 向量，至少覆盖：
   - 错误 package/version/world；
   - 缺失 `step` export；
   - 额外 import / WASI import / host import；
   - 错误函数签名、参数/返回类型、返回区域/string encoding；
   - malformed component、缺失/重复 `pgagent:component` declaration、非 canonical declaration、未知字段、错误 schema/version；
   - 资源上限超限（component bytes、memory、table、fuel、input/output、depth）。
3. 产出 machine-readable `golden.json` 和 `abi-negative.json` 到 `v29/.scratch/g6-preflight/vectors/`；每个 case 有稳定 ID、输入 digest、预期结果/拒绝原因，便于跨语言比较。
4. 用 G5 现有 resolver/admission/expected-contract 逻辑验证负例分类；对无法用现有 API 验证的负例，明确记录原因和未来 G6 gate 需要的能力。
5. 运行两轮生成/验证，确认 corpus 字节和 digest 一致；不要用语言实现生成 expected 后再反向定义 expected。
6. 给出 corpus 对 G6 正式 `v29/wasm/vectors/golden.json` / `abi-negative.json` 的迁移建议和未覆盖项。

**禁止：**

- 使用 v26 `golden-vectors`/旧 `pgagent:fiber@0.1.0` 作为 V29 gate；
- 修改 core expected WIT、G5 resolver/admission/SQL、G0 freeze；
- 把 language-specific 运行时细节写进通用 corpus；
- 把不可执行/未验证的 case 标成 GO。

**退出条件：**

- corpus 覆盖正例和所有要求的 ABI-negative 类别；
- 两轮生成/验证一致；
- 每个 case 有稳定 ID、digest、预期和来源；
- 明确列出仍需 G6 正式 gate 才能验证的项。

**报告：** `docs/reviews/v29-g6-preflight-vectors-report.md`。

---

## 4. 主代理整合任务（G6-INT）

A–E 完成后，主代理：

1. 阅读五份报告，核对是否只写各自 lane、是否触碰保护路径、是否真的跑过证据。
2. 对互相依赖的结果做一致性检查：
   - JS/TS、C17、Rust 是否都实现同一 `preflight-step-v1`；
   - 三种语言是否都通过真实 G5 admission/approval/execute_step；
   - E 的 golden/ABI-negative 是否覆盖三语言；
   - B 的 canonical package 结论是否影响 G6/G7。
3. 产出 `docs/reviews/v29-g6-preflight-summary.md`：
   - 每个任务的 verdict；
   - 已关闭/未关闭的 G6 前置；
   - 仍需用户/架构拍板的项；
   - 是否建议进入 G6 正式 deep plan；
   - 建议的 G6 正式 WP 分解和写边界。
4. 不直接 commit/push，除非用户明确要求；不修改冻结文件；不执行 production activation。
5. 如果所有 P0 通过，再准备 G6 正式 deep plan；如果 JS/TS 是 NO-GO，先按技术重裁流程处理，不得静默缩减语言集。

---

## 5. 报告格式（所有子代理统一）

每份报告至少包含：

```markdown
# V29 G6 preflight <TASK-ID> report

- Task:
- Baseline HEAD:
- Verdict: GO / NO-GO / INCONCLUSIVE
- Scope / non-scope:
- Toolchain (exact versions + integrity):
- Commands and exit codes:
- Evidence counts / digests:
- Real G5 admission/approval/execute_step/receipt results:
- Two clean build results:
- Resource limits observed:
- Remaining blockers / decisions:
- Protected paths touched: none (or exact list)
- Recommendation for G6 formal implementation:
```

**Verdict 规则：**

- 缺失工具、缺失证据、无法复现、无法证明 → `INCONCLUSIVE`；
- 当前合同/资源上限/工具链下明确不可行 → `NO-GO`，并记录最小必要变更；
- 全部退出条件满足才可 `GO`。

---

## 6. 子代理启动模板

```text
你在 /Users/wxl/Projects/pg-agent 执行 V29 G6 preflight 任务 <TASK-ID>。
先读 docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md 的 §1 和对应任务卡。
只写 v29/.scratch/g6-preflight/<task-id>/** 和 docs/reviews/v29-g6-preflight-<task-id>-report.md。
不要改 tracked 生产文件、不要 commit/push、不要连接真实 provider、不要写 shared pgembed prefix。
使用 disposable PostgreSQL 18.4 和现有 G5 scratch harness；结论只能是 GO / NO-GO / INCONCLUSIVE。
完成后用中文汇报：实际命令/退出码、工具链、证据 digest、verdict、阻塞项、是否触碰保护路径。
```

---

## 7. 明确不在本任务书范围

- G6 正式 `v29/wasm/languages/**`、`v29/wasm/vectors/**` 的生产文件落地；
- G7 host world、capability、query、query log、reentry、PG error firewall 的实现；
- G5 production activation、shared `pgembed` prefix 安装、production migration apply；
- G0/G1/G2/G3/G4 历史债务关闭；
- 任何 owner signoff、activation record 或额外审批层。
