# V29 A6 同步 G7 Deep Plan：输入坐标与核实记录（2026-12-28）

**性质：计划输入/独立 design critique 记录，不是 conformance matrix、deviation ledger 或验收报告。**
**状态：uncommitted；只读核实完成，未实现、未跑 gate、未启用 Host Import。**
**主计划：** `docs/plans/v29-g7-sync-host-import-deep-plan-2026-12-28.md`

## 1. 候选与方法

- worktree 分支：`rp/agent/a6-g7-sync-host-import-plan`
- HEAD/核实基线：`5fd13885defa162725f06c2e1886dae2591e70c9`
- 初始 `git status --porcelain`：空。
- 指定 Deep Plan 因 capability/not-found 无法启动；降级为 Oracle plan + A6 独立源码核实与落笔。没有把这个降级隐藏为 Deep Plan 完成。
- Oracle export：`/Users/wxl/Projects/pg-agent/prompt-exports/oracle-plan-2026-12-28-232252-new-chat-bbef31-bf57.md`
- Oracle export SHA-256：`650a413f250e17ad1ca468801d6f5cb0d3142b8573619ad6387071fff51ed2dc`
- 本次没有调用真实 provider/网络，没有运行测试、构建、SQL、migration 或生产代码，没有修改主工作区或既有 evidence。

## 2. 主要事实坐标

| 主题 | 已核实的真实坐标 | 结论 |
|---|---|---|
| native crate | `v29/wasm/pgagent_wasm/src/lib.rs:6-13` | 八个 Oracle 点名模块存在，另有 `cbor.rs`；无 host 模块。 |
| Engine/linker | `src/runtime.rs:1-70`；`src/executor.rs:72-113,151-247` | Engine/cache 与 linker 分离；linker 真身在 executor。 |
| core 合同 | `contracts/pgagent-fiber-core-1.0.0-fiber/{expected.wit,contract.json,provenance.md}` | 目录正确；无 `P/wit/`；core 三文件冻结。 |
| core manifest | `expected_contract_manifest.json:2-16`；`runtime_manifest.json:2-30` | 单 core 合同、52.0.1、depth=1；host 应使用独立新 manifest。 |
| resolver | `src/resolver.rs:880-882,3794-3955`；`resolver/src/main.rs:25-27,2577-2588` | core package/world/mode 硬编码；需共享算法的 host 参数化，不复制实现。 |
| Python admission | `admission.py:15-45,226-301,324-374` | helper 真名 `inspect/build_envelope`；core profile/capability 固定。 |
| Python approval | `approval.py:16-66` | 通用 envelope helper，可复用；SQL 才是 authority。 |
| resolver pin | `resolver/resolver_pin.py:22-28,42-65,176-244` | 真实位置在 resolver 子工程；`resolve()` 已接受 expected_wit/world/mode 参数。 |
| core trust envelope | `src/trust_chain.rs:35-47,70-90,298-323` | core manifest 固定，effect/run optional 且不进入 Prepared；host 必须独立全身份 envelope。 |
| budget | `src/budget.rs:10-25`；`runtime/harness_protocol.py:773-809` | native 与 Harness 都固定 core depth=1，不能直接用于嵌套 host。 |
| G5 registry | `v29/migrations.py:171-285,908-997`；`tests/test_g5_registry.py:100-145` | `g5h=1–5,7–25`，hole 6，26 未注册，当前 unknown probe=26。 |
| accept probe | `v29/migrations.py:10171,11434,11464-11520` | g5/g8s/g5h 均有 26 硬编码；`_accept_g5h_registry` 输出 probe 26。 |
| Harness 真链 | `runtime/harness_runtime_compose.py:62-91,192-278`；`harness_dispatch.py:454-489,720-801`；`harness_gateway.py:343-568` | G7 应扩展此链，不新建 worker/executor。 |
| Harness S1 闭集 | `harness_attempts.py:270-313`；`harness_composition.py:67,521-553`；`harness_runtime_identity.py:19-34,142-176` | 仅 `s1_wasm` + core ABI；不能直接携带 host 身份。 |
| G6 B | `tests/test_multilang.py:1-40`；`test_multilang_live.py:1-30,77-89,781-825`；`docs/reviews/v29-g6-scope-decision-2026-12-28.md:9-25` | 正式入口是 multilang，不是 test_g6；C17/Rust/MoonBit core，原始 A 未满足。 |
| M8-R debt writer | `runtime/schema_v2_ready.sql:319-424`，尤其 `:337-339` | `g4_report_execution_debt` 非 RC 抛 `25000`。 |
| M8-R 首次 ready/replay | 同文件 `:169-180,227-230` | 首次 ready 要 RC；已发布 replay 是窄例外。 |
| M8-C successor | `runtime/schema_v1.sql:726-871`，尤其 `:817-838` | 真 writer 是 `session_steer`→`g4_run_create`；不是 `barrier.py`。 |
| Wasmtime/parser | `Cargo.toml:19-25`；`runtime_manifest.json:19-28`；`v29/migrations.py:217-221` | 52.0.1、0.264、migration 25 为当前候选输入，仍需 A3 对修改后 native 再资格化。 |

## 3. E01–E10 纠错计数与处置索引

主计划 §2 有完整“Oracle 拟定 vs 实际”表。共计 **10 项**需要纠错或必要补全；单纯“拟新增文件当前不存在”不计错误。

| ID | 最重要的差异 | 主计划处置 |
|---|---|---|
| E01 | linker 被拟归 `runtime.rs`，实际在 `executor.rs` | runtime.rs 不改；executor + host_import 负责。 |
| E02 | host 合同 manifest 漏项，现有又是 core 单合同 | 新增 host_expected_contract_manifest，core manifest 不动。 |
| E03 | resolver 实际硬编码 core/admit-core | 参数化共享算法，新增 admit-host，保留 core wrapper。 |
| E04 | 当前 envelope/Prepared 不足以携带 host 全身份 | 新 host envelope + prepare_host，core prepare 不动。 |
| E05 | native/Harness depth=1，Oracle 未给可共存 runtime 形态 | 新 host_runtime_manifest 与树预算，core depth=1 不动。 |
| E06 | 只新增 W 下三个 Python 文件不能完成生产接线 | 修改七个真实 Harness identity/composition 文件。 |
| E07 | Harness profile/ABI/execution lane 全部限 S1/core | 新增 g7_host_wasm/fiber-host/g7 闭集，S1 不变。 |
| E08 | M8-C writer 不是 barrier.py | 引用真实 session_steer SQL；同步 G7 不调用。 |
| E09 | 当前没有 C shim/build.rs，Rust callback 不能直接 SPI | G7-2 新增 C guard 和 build 接线，独立 review。 |
| E10 | registry 变更不止 g7/probe；且 registry 测试属共享禁写 | 所有 accept probe 推 27，全部走串行 SHARED 变更单。 |

## 4. 待绑定项与“非前置”结论

| 工作线 | 定稿/实施时需要什么 | 是否同步 G7 功能前置 |
|---|---|---|
| A1 | 对实际消费的 G2 principal/pin/effect/attempt/fence 做 current-candidate rebinding；若使用 ready 才另绑 successor-ready。 | **部分是：** G7-3 的身份证据必需；完整 successor binding 非前置。 |
| A2 | 独立 7/7 live（checks=868、cleanup=pass）已交付；正式 A1/M9 binding 仍 pending，四 deferred parks 仍 open；M8-C 七格只在 terminal successor continuation 使用。 | **非前置：** 同步 G7 不创建 successor，不写 session_steer；G7-X 须消费 A2 证据并完成所需正式 binding。 |
| A3 | 修改后 native 的 Wasmtime 52/parser-v2 live 再资格化与 G5 回归；当前 PARTIAL，cargo 缓存缺失的 5 项不得算通过。隔离 worktree 必须显式使用 `.v29-uvshim` PATH 与主 `.venv` 解释器。 | **是，G7-5 硬前置：** 历史 52 证据或 PARTIAL 不能覆盖新 native diff，必须补跑并全绿。 |
| A4 | 实际选用的 Harness identity/claim/attempt/composition 与 host artifact 行。 | **是，G7-3/5 前置：** H1–H4 全退出本身不是前置。 |
| B7 | 外部 V25 dispatch/settlement/recovery authority。 | **同步 G7 非前置：** 仅 G7-X 需要；同步路径零外呼。 |
| G6 B | C17/Rust core callee 与构建方法；MoonBit core 回归。 | **构建输入：** MoonBit/JS host 资格化不是本切片依赖，也不得宣称覆盖。 |

## 5. RR/RC 与写域结论备查

- G7 T2 在 IDLE 上显式 RR，native 再验 RR；root/child/query 同 backend 同 snapshot。
- M8-R dispute writer 和首次 ready 仅 RC；published replay 例外不扩大。
- 同步 G7 没有 RR/RC 组合路径：capability 闭集排除 writer、RC 外层拒绝、RR writer 反例必须得到 `25000`。
- 外部目标只返回 `external_target_requires_commit` 并强制结束；post-commit 新 attempt/continuation 属 G7-X。
- §13.4 的功能冲突通过“先修订 G7 Create/Modify，再实施”解决；不是以 A6 文档暗自扩权。
- 独立 `P/wit/fiber-host.wit` 不创建；host 唯一 WIT 位于 `contracts/**/expected.wit`。这是对 §13.4 的变更，不是同时保留两套方案。

## 6. 本次未做事项

- 未创建/修改任何 `.rs`、`.py` 生产文件、`.sql`、migration、registrar、registry 测试、runtime/registry manifest 或 `v29/README.md`。
- 未修改主设计或任何既有 review 台账；主计划所列 Modify 均为后续变更单。
- 未运行 PostgreSQL、cargo、wasm-tools、pytest 或任何 `v29/tests/test_*.py`。
- 未创建 policy、callback/query registration、host artifact、ExternalObligation 或生产 activation。
- 未 commit、未 push；最终交付只含主计划和本输入文档。
