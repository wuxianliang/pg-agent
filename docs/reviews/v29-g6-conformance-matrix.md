# V29 G6 conformance matrix（2026-12-28）

> **2026-12-28 scope decision:** 用户明确选择 B 口径（C17+Rust+MoonBit），D-G6-01 已由用户选择关闭（R-10）。历史段落中出现的 `D-G6-01 OPEN` 为当时证据，当前状态以本段、§10.6 与 [scope decision](v29-g6-scope-decision-2026-12-28.md) 为准。

**状态：** **G6-1 ENTRY GATE PASS（G6-1 entry closure，2026-12-28）+ revision-2 requalified（G6-1-R2）**；**G6-2 STAGE GATE PASS（2026-12-28）+ revision-2 requalified（G6-2-R2）**；**G6-3 STAGE GATE PASS（2026-12-28）+ revision-2 requalified（G6-3-R2）**。**G6-4 = PASS（revision-2 / G6-S1，2026-12-28）**；**G6-S1 = PASS under recorded B scope（C17+Rust+MoonBit）**；**原始 A 口径（C17+Rust+JS/TS）最小集未满足**。revision 2 按用户指令重开 G6-1 测试语义：[contract §4.6.1](../designs/v29-g6-guest-contract-2026-12-28.md) 定义 formal-tree probe ops，[deep plan §11](../plans/v29-g6-deep-plan-2026-12-28.md) 定义 ownership、`G6GuestDispositionMatrix_PASS` 与 requalification 公式，`v29/wasm/vectors/probes.json` 给出 3 个 deterministic probe 向量。三棵正式树实现 `g6.unknown`/`g6.trap`/`g6.denied` 后，G6-4 的 17 项 conjunct 为 **17 PASS**（`G6DocsComplete` 与 `IndependentReview_ACCEPT` 随 fresh review 转 PASS；`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 由 formal probe ops 满足）。revision-2 的 fresh independent review [v29-g6-final-review-r2.md](v29-g6-final-review-r2.md)（sha256 `938a298bf1f7b60c47ae4e43a4b8490e32bcbee10bae4d53cf8fa7d333358723`，verdict **ACCEPT**）已接受 revision-2 candidate 的 G6-4 与 B 口径下的 G6-S1，并明确原始 A 未满足、JS/TS S1 NO-GO、S3 INCONCLUSIVE、无 Wasmtime 52 JS 证据；review 时点 D-G6-01 OPEN，2026-12-28 用户明确选择 B 后 D-G6-01 RESOLVED（R-10，见 [scope decision](v29-g6-scope-decision-2026-12-28.md)）；本文件据此记录 17/17 与 G6-4/G6-S1 PASS。旧的独立 review [v29-g6-final-review.md](v29-g6-final-review.md)（sha256 `0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`）判定 **REJECT**，**保留为 revision-1 历史证据**；旧的 **14 PASS / 3 NOT MET**、**BLOCKED** 与 ACCEPT 前的 **15 PASS / 2 PENDING** 同样是历史，不再代表当前状态。G6-S1 标签仍是必需的：B 口径 = C17+Rust+MoonBit，原始 A 口径（C17+Rust+JS/TS）未满足；JS/TS S1 verdict = **NO-GO**（无 JS 树）；**D-G6-01 RESOLVED（R-10，用户明确选择 B；原始 A 未满足）**；**D-G6-07、D-G6-09 保持 RESOLVED**（见 [ledger](v29-g6-deviation-ledger.md) R-07/R-09/R-10；台账 9 RESOLVED / 0 OPEN）。本文件仍不作“全部仓库测试 green”这一无边界声明。
**G6-3 实际基线：** `30b3c0ede2665b736e16f7bd4b4d0015374ce433`（G6-2 stage gate commit，即 G6-3 milestone commit 的 parent）
**G6-2 实际基线（历史）：** `3b4b07830414a3081010eca122b67cb9f9236503`（G6-1 entry closure commit，即 G6-2 milestone commit 的 parent）
**G6-1 基线（历史）：** `b1f63b71109324407304b884832416cab2990860`（G6-1 入口时的 `main` / `origin/main`）
**G6-1 已提交代码：** `da4ca258c780f2bb89fdd85eb6a2a46afc8cd639`（G6-1-02 parser-v2）、`d7061ed918caa3c72eaef71440be1e0b51af70d7`（G6-1-03 packaging）
**G6-1-05 工作区（历史）：** 四个 post-commit gate 测试修复 + 本文件、deviation ledger、contract addendum，由 **G6-1-05 doc/test-fix commit（parent `d7061ed9`）** 一并提交
**G6-2 工作区（历史）：** C17/Rust 正式树、`v29/tests/test_multilang.py` 增量与 `v29/tests/test_multilang_live.py` 位于工作区，由 **G6-2 milestone commit（parent `3b4b0783`）** 一并提交；该 commit 即 `30b3c0ed`。本文件只追加 G6-2 状态、谓词与证据，不改写 G6-1 历史行。
**G6-3 工作区：** MoonBit `harness/**` envelope guest、`build_harness.sh`、`docs/reviews/v29-g6-js-ts-verdict.md`、`v29/tests/test_multilang.py` 与 `test_multilang_live.py` 的三语言增量位于工作区，由 **G6-3 milestone commit（parent `30b3c0ed`）** 一并提交（实际提交 `ba2ec452`）。本文件只追加 G6-3 状态、谓词与证据，不改写 G6-1/G6-2 历史行。
**G6-3 milestone commit（实际）：** `ba2ec45265ff5ba02bbc384ad295f6ce9432ed13`（"v29: add the MoonBit envelope guest and record the JS/TS verdict"，G6-3 stage gate 提交；G6-4 的实际基线/HEAD）
**G6-4 / revision-2 实现与证据已提交：** `v29/wasm/vectors/probes.json`（新，3 probe cases）、`v29/wasm/vectors/build.py` 与 `manifest.json`（revision 2 生成/登记）、`v29/wasm/languages/{c17,rust,moonbit}` 的 formal probe 实现、`v29/tests/test_multilang.py`（静态 2108 checks）与 `v29/tests/test_multilang_live.py`（live 456 checks）、`v29/tests/test_harness_lifecycle.py` 的 v25 对齐、`v29/migrations.py` single-loader 允许清单修复，以及三份 G6 closeout 文档，全部随 G6-4 closeout commit `04e1d6b905deaa4a2a687ea063e158883a3388b9` 提交并推送；review 文件也已跟踪。
**独立 review（current + 历史）：** revision-2 的 fresh review [v29-g6-final-review-r2.md](v29-g6-final-review-r2.md) sha256 `938a298bf1f7b60c47ae4e43a4b8490e32bcbee10bae4d53cf8fa7d333358723`，verdict **ACCEPT**，接受 G6-4 与 B 口径下的 G6-S1（原始 A 未满足；review 时点 D-G6-01 OPEN，2026-12-28 用户选择 B 后 RESOLVED），是当前权威 verdict；revision-1 的 [v29-g6-final-review.md](v29-g6-final-review.md) sha256 `0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`，verdict **REJECT**，只作为 revision-1 历史证据保留，本文件不改写它。
**Scope：** **G6-S1 = C17 + Rust + MoonBit（MoonBit 条件准入）**；JS/TS 走 S3/deferred，**JS/TS S1 verdict = NO-GO**；原始主设计 **C17 + Rust + JS/TS 最小集未满足**。
**G6-1-01 冻结时文档哈希（历史证据，不是当前哈希）：** contract `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`、matrix `92dce5ad06a88eda0e822645a5b019b25ff92ba240458fe1c5d12602b063ced5`、ledger `ea00bbed4afc7321cc2646dcf918e27f790d2bda38288342a08ba9e5d893341b`。G6-1-05 只追加状态与证据，因此三份文件当前哈希已不同；不得用旧哈希校验当前文件，也不得据此声称 G6-1-01 的历史行被改写。 revision 2 重开 G6-1 后 contract 与 vectors 已变，当前哈希见 §10；旧哈希只用于 revision-1 证据，不得用于校验当前文件。
**合同：** [G6 guest contract](../designs/v29-g6-guest-contract-2026-12-28.md)
**计划：** [G6 deep plan §4–§7](../plans/v29-g6-deep-plan-2026-12-28.md)
**审计：** [G6 baseline audit](../reviews/v29-g6-baseline-audit.md)
**Ledger：** [G6 deviation ledger](v29-g6-deviation-ledger.md)

> Gate 纪律（G6-1-05 起，G6-2/G6-3/revision 2 扩展）：G6-1 入口行与其 `E-G6-1-*` 证据行可以标 `VERIFIED` / `PASS（G6-1 entry closure）`；G6-2 行与其 §4 的 `E-G6-2-*` 证据行可以标 `VERIFIED` / `PASS（G6-2 stage gate）`；G6-3 行与其 §4 的 `E-G6-3-*` 证据行可以标 `VERIFIED` / `PASS（G6-3 stage gate）`。revision 2 的 requalification 只追加 `G6-1-R2`/`G6-2-R2`/`G6-3-R2` 与 `E-G6-R2-*` 行，不改写 revision-1 的 PASS 行。G6-4 行与 G6-S1 总体在 revision-2 fresh review ACCEPT 之前不得出现 PASS，那段时间只允许 `CANDIDATE-R2（fresh independent review pending）`；review-r2 ACCEPT 之后，G6-4 行记 `PASS（revision-2 / G6-S1，2026-12-28）`，G6-S1 记 `PASS under recorded B scope`，并必须同时写明原始 A 未满足；D-G6-01 于 2026-12-28 由用户选择 B 关闭（review-r2 时点为 OPEN）。任何行只有在该阶段 gate 谓词与机器证据同时满足后才能变更状态；prose、Oracle review、旧 GO/PASS、fixture gate 都不能把行改成 PASS。
>
> G6-4 补充（2026-12-28，revision 2）：revision-1 的独立 review **REJECT** 与 G6-4 `BLOCKED` 只保留为历史；revision 2 按用户指令重开 G6-1 测试语义并补齐 formal probe ops，revision-2 fresh review-r2 随后 **ACCEPT**，因此 G6-4 = `PASS（revision-2 / G6-S1，2026-12-28）`、17 项 conjunct = **17 PASS**、G6-S1 PASS under recorded B scope。`CANDIDATE-R2` 与 15 PASS / 2 PENDING 是 ACCEPT 之前的时点状态，只作历史；原始 A 未满足仍必须同时写明；D-G6-01 已由用户选择 B 关闭（R-10）。

---

## 1. 使用规则

1. 状态词限定为：`CONTRACT FROZEN（仅文档）`、`COMPLETE / VERIFIED`、`PASS（G6-1 entry closure）`、`PASS（G6-2 stage gate）`、`PASS（G6-3 stage gate）`、`R2 requalified（G6-1-R2 / G6-2-R2 / G6-3-R2）`、`PASS（G6-4 revision-2 / G6-S1，2026-12-28）`、`PASS under recorded B scope`、`PENDING`、`DEFERRED`、`BLOCKED`、`NO-GO`。`BLOCKED（G6-4：独立 review REJECT）`、`CANDIDATE` 与 `CANDIDATE-R2（fresh independent review pending）` 只允许出现在明确标注为 revision-1 / ACCEPT 前历史的证据中。G6-4 行与 G6-S1 总体的 PASS 只有在 revision-2 fresh review ACCEPT 后才允许，且必须同时写明 B 口径、原始 A 未满足；D-G6-01 于 2026-12-28 由用户选择 B 关闭。
2. **G6-1-01 骨架期规则的保留与 stage-gate 例外：** G6-1-01 建立本文件时规定“G6-4 之前不得出现 PASS”，那是 **skeleton 阶段约束**，目的是阻止在没有任何机器证据时预填 PASS。G6-1-05 已完成 `G6_1_PASS` 谓词的全部机器复核，因此本文件按 deep plan §4.3 **显式记录一次 entry-gate 结果**：`G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）`。G6-2 同样已完成 `G6_2_PASS` 谓词的全部机器复核，因此按 deep plan §5.3 **显式记录一次 stage-gate 结果**：`G6-2 stage gate = PASS（2026-12-28）`。G6-3 已完成 `G6_3_PASS` 谓词的全部机器复核，并按 deep plan §6.3 **显式记录一次 stage-gate 结果**：`G6-3 stage gate = PASS（2026-12-28）`。这些例外只适用于 G6-1 入口行、G6-2/G6-3 行与 §4 中列明证据的 `E-G6-1-*` / `E-G6-2-*` / `E-G6-3-*` 行；G6-4 在 revision 1 为 `BLOCKED（独立 review REJECT）`，revision 2 在 ACCEPT 前为 `CANDIDATE-R2`，review-r2 ACCEPT 后为 `PASS（revision-2 / G6-S1，2026-12-28）`。 revision 2 重开 G6-1 后，G6-1/G6-2/G6-3 的 PASS 通过 `G6-1-R2`/`G6-2-R2`/`G6-3-R2` 重新确认（§10），G6-4 由 review-r2 的 ACCEPT 结清（§10.5/§10.6）。
3. “planned evidence” 只描述将来必须产出的证据，不代表已经执行；实际执行结果统一登记在 §4，未执行的行写 `PENDING`。
4. 语言 × case 的完整矩阵、全语言跨语言 digest、T1/T2 全覆盖计数与失败/unknown 分类由 G6-4 填写（G6-4 已按 §4.4–§4.10 与 §5.3 填写；revision 1 的 `CANDIDATE`/`BLOCKED` 与 ACCEPT 前的 `CANDIDATE-R2` 都是历史，revision 2 当前状态为 `PASS（G6-4 revision-2 / G6-S1）`，见 §10）；G6-2 与 G6-3 的 build/live 证据已登记在 §4/§5.1/§5.2。
5. 旧 `harness_dispatch` fixture gate（246 cases）只作为 R1/R2 回归，不进入 G6 正式证据列。
6. 任何 scope 变化（A/B 口径、JS/TS verdict、MoonBit 条件失效）必须先更新 [deviation ledger](v29-g6-deviation-ledger.md)，再改本矩阵。

---

## 2. G6-1 gate 行（Entry Closure）

Gate 谓词引用：[deep plan §4.3](../plans/v29-g6-deep-plan-2026-12-28.md)。共同前置：`g5h`、真实 PG 18.4、真实 G5；G6-1 不得创建正式语言树。

下表的 digest 为前缀形式，完整值见 §4。状态列只反映 G6-1-05 复核结果。

| ID | 要求 | Gate 谓词引用 | 实际证据（commit / digest / 计数） | 状态 |
|---|---|---|---|---|
| **G6-1-01** | 记录 G6 scope A/B 裁决；冻结 `v29-harness-envelope-v1` guest 合同；建立 matrix/ledger 骨架 | `G6ScopeDecision_Recorded ∧ G6GuestContract_v1_Frozen` | `ffc4eb47`；合同 §2 记录 B 口径与 A 未满足、JS/TS S1 NO-GO；document-only static gate 46 checks / 0 failed；冻结哈希 contract `1b8b0ce1dade…`、matrix `92dce5ad06a8…`、ledger `ea00bbed4afc…` | `CONTRACT FROZEN（仅文档）` |
| **G6-1-02** | 关闭 parser-v2：resolver 升 0.264 同代、matching `wasm-tools` 版本/digest；additive migration 25；更新 profile/probe/guard | `ParserV2_PASS` | `da4ca258`；parser coordinate `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`；resolver binary `b9cb58e0…`；`wasm-tools` 1.264.0 `57c89a57…`；migration 25 `0025_wasm_parser_v2`；parser manifest `5971d391…`；`schema_v4_parser.sql` `8250b23e…`；`test_g5_resolver_pin` 122 / `test_g5_expected_contract` 20 | `COMPLETE / VERIFIED` |
| **G6-1-03** | 建立 clean-clone 可用的 packaging staging：pinned SQL/control + fresh library；不写 shared prefix | `PackagingStaging_CleanClone_PASS` | `d7061ed9`；pinned install SQL `9373352b…`；pinned control `32acf216…`；observed fresh library `4049d3d7…`；source digest `cbd919e4…`；`test_g5_packaging_staging.py` 56 cases live；absence-based staging；shared `pgembed` prefix `pgagent_wasm*` = 0；applied 含 25；replay `[]`；extversion `1.0.0`；restart smoke pass | `COMPLETE / VERIFIED` |
| **G6-1-04** | 正式化 `v29/wasm/vectors/**`：envelope-v1 golden/ABI-negative，两轮生成/验证 digest 一致 | `G6Vectors_Locked ∧ TwoRoundGenVerify_Identical` | `e2022c4e`；golden `1346d86b…`；abi-negative `f49a971b…`；manifest `a1093b12…`；`test_multilang.py` 47 cases / golden 9 / dispositions 4 / abi-negative 34 / 1760 checks / `two_round=identical`（G6-1 时点；G6-2 后为 1870、G6-3 后为 1957）；revision 2 追加 `probes.json` `95a6fbc4…`、manifest `6f0b6c29…`、`build.py` `e3746ddd…`，static `cases=50 / probes=3 / checks=2108`；`golden.json` 与 `abi-negative.json` 未变（§10） | `COMPLETE / VERIFIED` |
| **G6-1-05** | 完成 G6 文档/gate 骨架（含 `v29/tests/test_multilang.py` 骨架）；补全 matrix/ledger 行 | `G6DocsComplete` 的 G6-1 部分 | G6-1-05 doc/test-fix commit（parent `d7061ed9`）：本文件 + ledger 完整行 + contract addendum；`test_multilang.py` 已随 `e2022c4e` 落地并复核；四个 post-commit gate 测试修复后重跑 129/260/211/109；谓词 §5 全过 | `COMPLETE / VERIFIED` |

### 2.1 G6-1 entry gate 结论

| 项 | 结果 |
|---|---|
| Gate | **PASS（G6-1 entry closure，2026-12-28）** |
| 谓词 | deep plan §4.3 `G6_1_PASS` 全部 11 项，逐项见 §5；revision 2 追加 `G6_1_PASS_R2 := G6_1_PASS ∧ ProbeDefinitions_PASS`（deep plan §11.3），见 §10 |
| 证据 | §4 的 `E-G6-1-01-DOC`、`E-G6-1-ACCEPT-A/B`、`E-G6-1-PARSER`、`E-G6-1-PACKAGING`、`E-G6-1-VECTORS`、`E-G6-1-GATE`；revision 2 的 `E-G6-R2-CONTRACT`、`E-G6-R2-PROBES`、`E-G6-R2-STATIC` |
| 不覆盖 | G6-2/G6-3/G6-4（G6-2 另有 §3.1 的 stage gate 结论）；revision-1 的 G6-4 `BLOCKED` 已被 revision 2 的 G6-4 PASS（review-r2 ACCEPT）取代（§10）；原始 A 口径；production activation；“全部仓库测试 green” |
| Revision-2 | **G6-1-R2 = PASS**：contract §4.6.1 的 probe ops、`probes.json` 的 3 个 case、`test_multilang.py` 2108 checks 与两轮生成/验证；原始 G6-1 证据保留为 revision-1 history（§10） |
| 仍 OPEN 的偏差 | **G6-1 时点**有 D-G6-01、D-G6-04/05/06/07、D-G6-09；截至 revision 2 只剩 D-G6-01 OPEN；2026-12-28 用户明确选择 B 后 D-G6-01 RESOLVED（R-10；原始 A 未满足），D-G6-04/05/06 由 G6-3 关闭（R-04/R-05/R-06），D-G6-07/09 由 G6-4 关闭（R-07/R-09）。G6-2/G6-3 状态见 §3.1/§3.2，ledger 见 [deviation ledger](v29-g6-deviation-ledger.md) |

G6-1 共同证据（G6-1-05 实测）：两轮 `g5h` accept 的 exit 0、精确 `applied`、`probe=26`、`cleanup=pass`；`git status --short`；`git diff --check` exit 0；冻结面 diff 为空；`v29/wasm/languages` diff 为空；无 production activation。

---

## 3. G6-2 / G6-3 / G6-4 行

所有行都必须使用“Required live path”；没有 live 路径的阶段证据不能进入本矩阵的 G6 行。G6-2 的 PASS 只按 §3.1 的 14 项谓词证据边界成立；G6-3 的 PASS 只按 §3.2 的 12 项谓词证据边界成立；revision 2 的 `G6-1-R2`/`G6-2-R2`/`G6-3-R2` 在此之上追加 formal probe 证据（§10），不改写 revision-1 的 PASS 边界。

| ID | 要求 | Gate 谓词引用 | Resume condition | Required live path | 证据 | 状态 |
|---|---|---|---|---|---|---|
| **G6-2** | 新建 C17/Rust 正式语言树，实现 envelope-v1 request 解析/response；两轮 clean build；跨语言 parity；revision 2 实现 formal probe ops | [deep plan §5.3](../plans/v29-g6-deep-plan-2026-12-28.md) `G6_2_PASS` 14 项；revision 2 追加 `G6_2_PASS_R2`（[§11.3](../plans/v29-g6-deep-plan-2026-12-28.md)） | **已满足**：G6-1 entry gate PASS；本阶段已执行 G6-2；revision 2 已由 G6-2-R2 requalify | `RuntimeWorker(harness_opt_in=True)` + T1/T2；`g5h`；真实 PG 18.4；真实 G5；每 attempt 1 次 `execute_step`、receipt +1、无二次 settlement | E-G6-2-TREES / BUILD / LIVE / PROBES；revision 2：C17 declared 12,498 B（`2e519f29…`）、Rust 10,057 B（`2e476d43…`），各 golden 9 / guest-negative 4 / probes 3；normal `8633c226…`；§5.1 14/14；revision-1 declared 11,453 B / 9,131 B 为历史 | `PASS（G6-2 stage gate，2026-12-28）+ R2 requalified（G6-2-R2）` |
| **G6-3** | MoonBit 正式 envelope guest（保留 H5c 字节）；JS/TS GO/NO-GO/INCONCLUSIVE 正式 verdict；revision 2 实现 formal probe ops | [deep plan §6.3](../plans/v29-g6-deep-plan-2026-12-28.md) `G6_3_PASS` 12 项；revision 2 追加 `G6_3_PASS_R2`（[§11.3](../plans/v29-g6-deep-plan-2026-12-28.md)） | **已满足**：G6-2 stage gate PASS；MoonBit H5c 条件有效；JS/TS verdict 已记录；revision 2 已由 G6-3-R2 requalify | 同 G6-2；MoonBit 额外保留 `cabi_post_step`/patch markers；JS verdict 不能替代 live gate | E-G6-3-MOONBIT / JS-VERDICT / PARITY / PROBES；revision 2：MoonBit declared 26,532 B（`9315856a…`），H5c 13 文件仍 byte-identical，三树 live 456 checks；revision-1 declared 25,776 B（`9e77a9cd…`）为历史 | `PASS（G6-3 stage gate，2026-12-28）+ R2 requalified（G6-3-R2）` |
| **G6-4** | G6 live 全矩阵、R2 核心回归、scope 结算、docs/review closeout；revision 2 执行/验证 formal probe ops | [deep plan §7.3](../plans/v29-g6-deep-plan-2026-12-28.md)、[§11](../plans/v29-g6-deep-plan-2026-12-28.md) | G6-1-R2/G6-2-R2/G6-3-R2 已完成；JS/TS verdict `NO-GO` 且与 B 口径一致；**revision-2 fresh independent review 已 ACCEPT**（[review-r2](v29-g6-final-review-r2.md) sha256 `938a298b…`） | 同 G6-2；三语言全覆盖（`ok`/`error`/`refused`/`unknown`/`trap`/`denied`）；opt-in off 零 Harness 事件；duplicate/replay 零执行；direct `execute_step` 不在成功路径 | E-G6-4-MATRIX / PROBES / DIGEST / ONCE / R2 / R2-RUNTIME / R2-SMOKE / G5 / G5H / CONTRACTS / LIFECYCLE / DOCS / REVIEW；`test_multilang_live.py` 3 languages / 456 checks；三树各 golden 9 / guest-negative 4 / probes 3；R2/G5 47 条命令 exit 0（28 R2 core/stage harness + 8 runtime + 11 G5）；`g5h` 两轮 exact（`2026-12-28T10:05:33Z` / `10:05:44Z`）；§5.3 17 项 = **17 PASS**（`G6DocsComplete` PASS、`IndependentReview_ACCEPT` PASS）；revision-1 review `0351033c…` REJECT 与 `CANDIDATE-R2` 仅历史 | `PASS（revision-2 / G6-S1，2026-12-28）` |
| **G6-S1（总体）** | 以 G6-S1 标签结算 G6；必须写明原始 A 口径（C17+Rust+JS/TS）未满足 | [deep plan §7.3](../plans/v29-g6-deep-plan-2026-12-28.md) `G6_S1_PASS`（17 项 G6-4 谓词 + G6-1/2/3 stage gates） | G6-4 证据完整 ∧ revision-2 fresh independent review **已 ACCEPT** | 同 G6-2；三语言 parity；R2 核心回归；scope 结算 | §5.3：**17/17**；`G6DocsComplete`、`IndependentReview_ACCEPT` PASS；`G6LiveMatrix_PASS`、`G6GuestDispositionMatrix_PASS` PASS；D-G6-01 RESOLVED（R-10，用户选择 B）；原始 A 未满足 | `PASS under recorded B scope（C17+Rust+MoonBit；原始 A 未满足；D-G6-01 RESOLVED）` |

### 3.1 G6-2 stage gate 结论与 revision-2 requalification

| 项 | 结果 |
|---|---|
| Gate | **PASS（G6-2 stage gate，2026-12-28）**；**R2 requalified：G6-2-R2 PASS（§10）** |
| 谓词 | deep plan §5.3 `G6_2_PASS` 全部 14 项，逐项见 §5.1；revision 2 追加 `G6_2_PASS_R2 := G6_2_PASS ∧ FormalTreeProbeImplementation_PASS(C17, Rust)`（[§11.3](../plans/v29-g6-deep-plan-2026-12-28.md)） |
| 证据 | §4 的 `E-G6-2-TREES`、`E-G6-2-BUILD`、`E-G6-2-LIVE`、`E-G6-2-PROBES`；§4.1 回归清单；§4.2 树/构建 digest |
| 组件（current，revision 2） | C17 declared 12,498 B（`2e519f29…`；core 11,971 B `b08fcbd8…`、component 12,241 B `677523fb…`）、Rust declared 10,057 B（`2e476d43…`；core 9,503 B `82d116e5…`、component 9,800 B `cce07c2a…`）；均 ≤65,536 B、0 imports、1 outer export `step`、frozen `pgagent:fiber-core@1.0.0#fiber` target、0 WASI。revision-1 declared 11,453 B（`1b54f4b4…`）/ 9,131 B（`0c3dbe93…`）为历史（§4.2） |
| 静态 gate（current） | `uv run --frozen python v29/tests/test_multilang.py` exit 0：`cases=50; golden=9; dispositions=4; abi_negative=34; probes=3; negative_layers=7; not_live=15; checks=2108; two_round=identical`；C17/Rust/MoonBit 各 golden 9 / guest-negative 4 / probes 3（G6-2 时点 1870 checks，G6-3 时点 1957） |
| Live gate（current） | `uv run --frozen python v29/tests/test_multilang_live.py` exit 0：`languages=3; checks=456`（G6-2 时点 127、G6-3 时点 191、revision-1 G6-4 269）；normal N=42 response `8633c226…`（78 B）/ output `84ec1b15…`；failure N=2^53 `b67bf277…`；unknown `64408145…`（103 B）；trap/denied 无 response document |
| Revision-2 | **G6-2-R2 PASS**：C17/Rust 正式树实现 `g6.unknown`/`g6.trap`/`g6.denied`，current builds/static/live 如上；每 probe attempt 恰 1 次 `execute_step`、1 receipt、1 T2 commit；原始 G6-2 证据保留为 revision-1 history |
| 不覆盖 | G6-3/G6-4（G6-2 时点；G6-3 见 §3.2，G6-4 见 §3.3）；G6-S1 PASS；G6 PASS；原始 A 口径；JS/TS verdict；production activation |
| 仍 OPEN 的偏差 | G6-2 时点：D-G6-01 仍 OPEN（历史）；2026-12-28 用户明确选择 B 后 D-G6-01 RESOLVED（R-10）；D-G6-04/05/06 已在 G6-3 关闭，D-G6-07/09 已在 G6-4 关闭，见 [ledger](v29-g6-deviation-ledger.md) |

G6-2 共同证据（主会话实测）：`g5h` 两轮 accept 均 exit 0，`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`、`probe=26`、`cleanup=pass`，时间戳 `2026-12-28T04:52:32Z` 与 `2026-12-28T04:52:44Z`；冻结 SQL/control/manifest 无变更；无新增 migration；`git diff --check` exit 0；无 production activation。revision 2 的两轮 final accept 见 §4.7（`2026-12-28T10:05:33Z` / `10:05:44Z`）。

### 3.2 G6-3 stage gate 结论与 revision-2 requalification

| 项 | 结果 |
|---|---|
| Gate | **PASS（G6-3 stage gate，2026-12-28）**；**R2 requalified：G6-3-R2 PASS（§10）** |
| 谓词 | deep plan §6.3 `G6_3_PASS` 全部 12 项，逐项见 §5.2；revision 2 追加 `G6_3_PASS_R2 := G6_3_PASS ∧ FormalTreeProbeImplementation_PASS(MoonBit)`（[§11.3](../plans/v29-g6-deep-plan-2026-12-28.md)） |
| 证据 | §4 的 `E-G6-3-MOONBIT`、`E-G6-3-JS-VERDICT`、`E-G6-3-PARITY`、`E-G6-3-PROBES`；§4.1 回归清单；§4.3 MoonBit 树/H5c 保留/JS verdict |
| MoonBit 组件（current，revision 2） | declared 26,532 B（`9315856a…`）；core 25,967 B（`f4e87060…`）、component 26,275 B（`47a50b01…`）；0 imports、1 outer export `step`、frozen `pgagent:fiber-core@1.0.0#fiber` target、`(post-return $cabi_post_step)` 已接线、≤65,536 B。revision-1 declared 25,776 B（`9e77a9cd…`）为历史（§4.3） |
| H5c 保留 | H5c 原始 13 文件逐字节未变（§4.3）；新树 `cabi.mbt`/`cabi/moon.pkg`/`bindings.mbt` 与 H5c 模板 byte-identical；H5b C1/C2 markers（allocator `size + 8`、`init_array8`、`cabi_post_step`）保留 |
| 静态 gate（current） | `uv run --frozen python v29/tests/test_multilang.py` exit 0：`cases=50; golden=9; dispositions=4; abi_negative=34; probes=3; negative_layers=7; not_live=15; checks=2108; two_round=identical`；C17/MoonBit/Rust 各 golden 9 / guest-negative 4 / probes 3 |
| Live gate（current） | `uv run --frozen python v29/tests/test_multilang_live.py` exit 0：`languages=3; checks=456`；三语言在真实 disposable PostgreSQL 18.4 + G5 + `g5h` + `RuntimeWorker(harness_opt_in=True)` + T1/T2 上取得相同 response/output digest（含 unknown probe `64408145…`） |
| Revision-2 | **G6-3-R2 PASS**：MoonBit 正式树实现 `g6.unknown`/`g6.trap`/`g6.denied`，H5c 13 文件仍 byte-identical，JS/TS verdict 不变（S1 **NO-GO**）；原始 G6-3 证据保留为 revision-1 history |
| JS/TS verdict | [verdict 文件](v29-g6-js-ts-verdict.md) sha256 `4ed27198…`：S1 **NO-GO**、S3/deferred **INCONCLUSIVE**；无正式 JS 树、无 C/C++ 替代、**无 Wasmtime 52 JS 证据**；B 口径允许 S1 无 JS |
| 不覆盖 | G6-4；G6-S1 PASS；G6 PASS；原始 A 口径；production activation |
| 仍 OPEN 的偏差 | G6-3 时点：D-G6-01 仍 OPEN（历史）；2026-12-28 用户明确选择 B 后 D-G6-01 RESOLVED（R-10）；D-G6-04/05/06 已由本阶段关闭，D-G6-07/09 已在 G6-4 关闭，见 [ledger](v29-g6-deviation-ledger.md) R-04/R-05/R-06/R-07/R-09 |

G6-3 共同证据（主会话实测）：`g5h` 两轮 accept 均 exit 0，`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`、`probe=26`、`cleanup=pass`，时间戳 `2026-12-28T05:31:39Z` 与 `05:31:51Z`；冻结 SQL/control/manifest 无变更；无新增 migration；`git diff --check` exit 0；无 production activation；未产生 Wasmtime 52 JS 证据，也不以 wasmtime 51.0.0 离线 probe 冒充 G5 live 引擎。revision 2 的两轮 final accept 见 §4.7。

### 3.3 G6-4 结论（revision-2 PASS；G6-S1 PASS under B scope，2026-12-28）

| 项 | 结果 |
|---|---|
| 状态 | **`PASS（G6-4 revision-2 / G6-S1，2026-12-28）`**：17 项 G6-4 conjunct = **17 PASS**；G6-S1 **PASS under recorded B scope（C17+Rust+MoonBit）**，原始 A 口径（C17+Rust+JS/TS）**最小集未满足**；D-G6-01 RESOLVED（R-10，用户明确选择 B） |
| Revision-2 修复 | 按用户指令重开 G6-1 测试语义：contract §4.6.1 定义 3 个 formal-tree probe ops，`v29/wasm/vectors/probes.json` 给出 deterministic vectors，deep plan §11 定义 ownership 与 `G6GuestDispositionMatrix_PASS`；C17/Rust/MoonBit 实现后取得 static 2108 / live 456 证据。revision-1 被 review 阻断的 `G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 现为 **PASS** |
| 17 项谓词 | **17 PASS**：`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 由 formal probe ops 满足；`G6DocsComplete` 由三份文档的最终状态与 review-r2 文档满足；`IndependentReview_ACCEPT` 由 review-r2 的 ACCEPT 满足（§5.3） |
| 独立 review（历史） | revision-1 [v29-g6-final-review.md](v29-g6-final-review.md) sha256 `0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`，verdict **REJECT**，17 项 14 PASS / 3 NOT MET；该 review、14/3 与 `BLOCKED` 只作为 revision-1 历史证据保留，本 matrix 不改写它 |
| 独立 review（current） | revision-2 [v29-g6-final-review-r2.md](v29-g6-final-review-r2.md)，sha256 `938a298bf1f7b60c47ae4e43a4b8490e32bcbee10bae4d53cf8fa7d333358723`，verdict **ACCEPT**：接受 G6-4 与 B 口径下的 G6-S1，17 项 = 17 PASS；明确原始 A 未满足、JS/TS S1 NO-GO、S3 INCONCLUSIVE、无 Wasmtime 52 JS 证据；review 时点 D-G6-01 OPEN，2026-12-28 用户选择 B 后 RESOLVED |
| 已完成（机器证据） | 三语言 live 矩阵 456 checks（含 `ok`/`invalid_input`/`unsupported_operation` 与 3 个 formal probe case）；跨语言 response/output digest 一致；terminal 与 final model trail；at-most-one execute/receipt/settlement；duplicate/replay 零执行；opt-in off 零事件；R2/G5 47 条命令 exit 0（28 R2 core/stage harness + 8 R2 runtime + 11 G5）；smoke 11 变体 exit 0；`g5h` 两轮 accept exact（`10:05:33Z` / `10:05:44Z`）；`test_contracts.py` exit 0；docs 更正与三文件收尾 |
| 未完成 / 残余 | 无 blocking 项。非阻断残余见 §4.10：probe 级 duplicate/replay 在 `probes.json` 为 `defined_not_live`，live gate 不复跑 probe attempt，交给共享 settlement/replay 路径（baseline replay 与 R2 回归是 live）；trap/denied 的“无 response document”由正式 ABI trap/err 与 G5 public `trap`/`denied` 推出，live gate 不单独断言 `output_b64` 缺失 |
| 工作区 | G6-4/revision-2 代码、测试、vectors 与三份文档已随 commit `04e1d6b9` 提交并推送；“工作区”仅指当时证据产生状态 |
| 语言 × case 矩阵 | §4.4（含 formal probe ops） |
| digest | §4.5 |
| 回归 | §4.6（R2 + G5）、§4.7（`g5h` 两轮） |
| 文档 | §4.8（`test_contracts`/D-G6-09）、§4.9（更正/D-G6-07） |
| 边界 | §4.10：formal probe ops 提供正式树 live `unknown`/trap/denied；`timeout`/`crash` 仍只作 R2 fixture-lane 回归，且不在 deep plan §11.1 required inventory |
| 不覆盖 | 无标签的 G6 总体 PASS；原始 A 口径；production activation；“全部仓库测试 green” |
| 仍 OPEN 的偏差 | 无；D-G6-01 已由用户选择 B 关闭（R-10；原始 A 未满足） |

---

## 4. 机器证据台账

本表只登记实际执行过的命令、exit code、计数与 digest；没有执行的行保持 `PENDING`。G6-1 行所依据的代码状态是 `d7061ed9` + 工作区中的四个 gate 测试修复；G6-2 行所依据的代码状态是 `3b4b0783` + 工作区中的 C17/Rust 正式树与测试；G6-3 行所依据的代码状态是 `30b3c0ed` + 工作区中的 MoonBit harness 树、JS verdict 与三语言测试增量；revision-1 的 G6-4 行所依据的代码状态是 `ba2ec452` + 当时的 live 测试扩展、lifecycle v25 对齐与 `v29/migrations.py` 修复；revision-2 行所依据的代码状态同样是 `ba2ec452` + 工作区中的 revision-2 改动（contract §4.6.1、deep plan §11、`probes.json`/`build.py`/`manifest.json`、三棵正式树的 probe 实现、`test_multilang.py`/`test_multilang_live.py` 增量与三份文档）；这些改动已提交为 `04e1d6b905deaa4a2a687ea063e158883a3388b9`。

| Evidence ID | 阶段 | 证据 | 当前状态 |
|---|---|---|---|
| E-G6-1-01-DOC | G6-1-01 | 三份文档 SHA-256；scope/合同章节检查；写域检查 | `VERIFIED (document-only, 历史)`：46 checks / 0 failed；contract `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`；matrix `92dce5ad06a88eda0e822645a5b019b25ff92ba240458fe1c5d12602b063ced5`；ledger `ea00bbed4afc7321cc2646dcf918e27f790d2bda38288342a08ba9e5d893341b`；HEAD `b1f63b71`。G6-1-05 后三份文件哈希已变，本行保留为 G6-1-01 历史证据 |
| E-G6-1-ACCEPT-A/B | G6-1 | `g5h` 两轮 accept：exit code、applied、probe、cleanup | `VERIFIED`：`uv run python -m v29.migrations accept --profile g5h`，两轮 clean scratch exit 0，输出 `g5h_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25 probe=26 cleanup=pass`；时间戳 `2026-12-28T04:06:29Z` 与 `2026-12-28T04:06:45Z` |
| E-G6-1-PARSER | G6-1-02 | resolver/engine 同代表；`wasm-tools` 版本/digest；migration/profile/probe | `VERIFIED (da4ca258)`：resolver manifest binary sha256 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`（build_1 = build_2）；parser coordinate `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`；`wasm-tools` 1.264.0 binary sha256 `57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518`；migration 25 = `0025_wasm_parser_v2`；`MIGRATION_CATALOG` max 25、无 26；`parser_ddl_manifest.json` sha256 `5971d391641f4f444164fcb322fcffabb37fc80589242a939996d6bcf2229a11`；`schema_v4_parser.sql` sha256 `8250b23ee089de58aec1e03f50ee3a1c060ae7301bb5a256feb08219cee047e1`；`test_g5_resolver_pin.py` 122 cases pass，`test_g5_expected_contract.py` 20 cases pass |
| E-G6-1-PACKAGING | G6-1-03 | pinned SQL/control、fresh library、clean-clone install/replay/restart | `VERIFIED (d7061ed9)`：pinned install SQL sha256 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`；pinned control sha256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`；G6-1-03 实测 fresh library digest `4049d3d7af63cfb684e107a96219e2ba83e0e90752fca466f9fb62f936c0eacb`、source digest `cbd919e4e112b01333733ff00245f32d388a8348a93779f044660bc0269c6dea`；`test_g5_packaging_staging.py` 56 cases live pass；absence-based package staging succeeded；shared `pgembed` prefix `pgagent_wasm*` count 0；applied includes 25；replay `[]`；`extversion=1.0.0`；restart smoke pass |
| E-G6-1-VECTORS | G6-1-04 | vectors SHA-256、case 数、两轮一致、负例层归属 | `VERIFIED (revision 2 current)`：`golden.json` `1346d86b1526aaf72df3c6ed87dd3a7eb972bcd34c6ad942074ea454229469b8`（9 cases，未变）；`abi-negative.json` `f49a971bf3bdc8fe99b21acef57a23ac9e05763cfc3724116c1da68f90f5c622`（34 cases，未变）；`probes.json` `95a6fbc416d5b42081f00bd1949d3d56088d9058300807ff7e6b99154e50637a`（3 cases，revision 2 新增）；`manifest.json` `6f0b6c299f145b7548db22a16fcc5d86420688ebb85c49cff94340cd3697a67e`；`build.py` `e3746ddd9ca69df2c6a7228724cba5d9250059bd7dbd3a1cc8d891f36bbc2bf1`；`uv run --frozen python v29/tests/test_multilang.py` exit 0：`cases=50; golden=9; dispositions=4; abi_negative=34; probes=3; negative_layers=7; not_live=15; checks=2108; two_round=identical`。revision-1 历史：`manifest.json` `a1093b1225d05302728de7d20fafb6795bb493a8a80804b233aed34611da638c`、47 cases / 1760 checks（G6-2 后 1870、G6-3 后 1957） |
| E-G6-1-GATE | G6-1-05 | docs/gate 谓词、post-commit 测试修复、冻结面/无语言树检查 | `VERIFIED`：谓词 checklist §5 全过；四个 post-commit 测试改为比较 `b1f63b71..HEAD` 与 `HEAD..worktree`，重跑 129/260/211/109；冻结面 `schema.sql`/`schema_v2_executor.sql`/`schema_v3_association_reads.sql`/`pgagent_wasm--1.0.0.sql`/`pgagent_wasm.control`/`ddl_manifest.json`/`executor_ddl_manifest.json` diff 为空；SQL 侧仅 `A v29/wasm/pgagent_wasm/sql/schema_v4_parser.sql`；`v29/wasm/languages` diff 为空（G6-1 时点；G6-2/G6-3 后已新增正式树，见 §4.2/§4.3）；R2/H5 证据未改；`git diff --check` exit 0；回归清单见 §4.1 |
| E-G6-R2-CONTRACT | revision 2 | contract §4.6.1 probe ops 定义；deep plan §11 ownership/谓词/requalification | `VERIFIED`：[contract](../designs/v29-g6-guest-contract-2026-12-28.md) 当前 sha256 `ee726a3219afdcfd137fd25ed3e19e6aeaaedaaa46aadb491408772d0d0610eb` §4.6.1 定义 `invoke`/`g6.unknown`/`g6.trap`/`g6.denied`/其他 op 的 ABI 与 Host 分类、duplicate/replay 语义，并声明 test-semantics only；[deep plan](../plans/v29-g6-deep-plan-2026-12-28.md) 当前 sha256 `d09fc717e187949eb55b9435e8824a3c158bdcc06cb3f2b44f6cca5a1efbb2d3` §11 定义 per-language probe inventory、`G6GuestDispositionMatrix_PASS` 八项合取、R2 公式（`G6_1_PASS_R2`/`G6_2_PASS_R2`/`G6_3_PASS_R2`/`G6_4_R2`）与 closeout 纪律。原始 G6-1 冻结哈希只用于 revision-1 证据 |
| E-G6-R2-PROBES | revision 2 | `probes.json` 的 case 定义、语义与历史保留 | `VERIFIED`：`probes.json` sha256 `95a6fbc4…`，`corpus_id=v29-g6-vectors-v1`、`schema=v29-g6-vectors-probes-v1`、`revision=2`、`counts.cases=3`；`required_case_ids` = `PROBE-GUEST-DENIED-01`（`g6.denied`）、`PROBE-GUEST-TRAP-01`（`g6.trap`）、`PROBE-GUEST-UNKNOWN-01`（`g6.unknown`）；每 case 记录 `expected.abi`、`host_result`、`settlement`、`driver_decision`、`effect_status`、`terminal_event`、`terminal_reason_code`、`execute_calls=1`、`receipts_delta=1`、`t2_commits=1` 与 duplicate 期望；unknown 另记 response CBOR `64408145…`（103 B）与 `response_keys`。所有 case 标 `defined_not_live`（test-semantics definition，不是 live 运行结果）；`golden.json` 的 `DISP-UNKNOWN-01`（`baseline_producible=false`）保留为 revision-1 历史 |
| E-G6-R2-STATIC | revision 2 | 三棵正式树的 probe 静态验证与两轮构建 | `VERIFIED`（写作者独立复跑）：`uv run --frozen python v29/tests/test_multilang.py` exit 0，输出 `cases=50; golden=9; dispositions=4; abi_negative=34; probes=3; negative_layers=7; not_live=15; checks=2108; two_round=identical`，并逐树打印 `c17=golden/9/guest-negative/4/probes/3`、`moonbit=golden/9/guest-negative/4/probes/3`、`rust=golden/9/guest-negative/4/probes/3`；三树两轮构建 byte-identical；H5c 13 文件字节检查仍在 gate 内；静态 gate 另用 PATH-resolved wasmtime CLI (51.0.0 at authoring; offline probe only; G5 live engine is 52.0.1) 逐树验证三个 probe：unknown 返回锁定 response bytes，trap 产生 wasm trap，denied 返回 ABI `err`（UTF-8 `guest step denied`） |
| E-G6-2-TREES | G6-2 | C17/Rust 正式树文件清单与 SHA-256、WIT 一致性、zero import/WASI off、toolchain lock | `VERIFIED (revision 2 current)`：C17 树 5 文件、Rust 树 6 文件全部存在，逐文件 SHA-256 见 §4.2（revision-2 改动的源文件：`src/guest.c` `bedc6aa4…`、`src/lib.rs` `fbec65bb…`）；`wit/expected.wit` sha256 `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90`，与 G5 合同 WIT 字节一致；0 imports、1 outer export `step`、frozen `fiber` world、0 WASI；toolchain lock 精确：Homebrew clang 23.1.6 `868307cf…`、Rust `1.100.0 (0ef1bc386 2026-11-09)` `574f8ce1…` + cargo 1.100.0 `ad0566b5…` + `wasm32-unknown-unknown`、wasm-tools 1.264.0 `57c89a57…`；离线 probe wasmtime 51.0.0 **不是** G5 live 引擎 |
| E-G6-2-BUILD | G6-2 | C17/Rust 两轮 clean build、component bytes、zero import、声明 surface | `VERIFIED (revision 2 current)`：两轮独立 clean build 的四个输出全部 byte-identical——C17 core `b08fcbd8b8d9c92d667ae2e25a4f086c366d79aa027ca9ba71298a963138a906` 11,971 B、component `677523fbd9eed37a828a0f0cf42e8f5dd394d9703d09f81cbc3cf94b985d48b3` 12,241 B、declared `2e519f2927c4715f7b30bb370db29212d779ac6ffdc7d9f95ee59c5ca1bba818` 12,498 B；Rust core `82d116e518ea0ee773c9fbb3a3d5c57c0b26a27d3d0fe748c34d7a8438d5b267` 9,503 B、component `cce07c2a80cabf1cfeb4f27c598440a60bbaea31b63e4c675d582c920d9d435c` 9,800 B、declared `2e476d4332f2ccdc0c298ec744710e67b247aad487c23b87ea712d639ff8cbf3` 10,057 B；两树 declared 均 ≤65,536 B；`test_multilang.py` 在测试内各构建两轮并比较四个输出。revision-1 历史：C17 core `0e6e4c31…` 10,926 B / component `889fafae…` 11,196 B / declared `1b54f4b4…` 11,453 B；Rust core `256572c7…` 8,577 B / component `7f712e28…` 8,874 B / declared `0c3dbe93…` 9,131 B；两组 build.json `cc1d37c5…` / `6da08e40…` 亦为历史值 |
| E-G6-2-LIVE | G6-2 | RuntimeWorker opt-in + T1/T2、execute/receipt/settlement 计数、跨语言 digest | `VERIFIED (revision 2 current)`：`uv run --frozen python v29/tests/test_multilang_live.py` exit 0，`languages=3; checks=456`（G6-2 时点 `languages=2; checks=127`）；真实 disposable PostgreSQL 18.4 + G5 + `g5h` + `RuntimeWorker(harness_opt_in=True)` + T1/T2（prepared/dispatched/settled，event seq 1/2/3），真实 `CordisSqlDriver` claim 与 G5 `execute_step`；normal N=42 每语言 response `8633c226…`（78 B）、output `84ec1b15…`，C17/Rust/MoonBit 相同且等于 locked N=42 vector；failure 2^53 `b67bf277…`；unknown probe `64408145…`（103 B）三语言相同；trap/denied 无 guest response document；每 attempt 恰 1 次 `execute_step`、1 receipt、1 T2 commit；terminal 后 duplicate/re-drive 新增 0 次 execute/receipt/event；`harness_opt_in=False` 0 Harness 事件；`g5h` 精确 `1,2,3,4,5,7..25` |
| E-G6-3-MOONBIT | G6-3 | MoonBit envelope guest、H5c 文件未变、两轮 digest、live 计数 | `VERIFIED (revision 2 current)`：`build_harness.sh`（29,772 B、exec、sha256 `b8ce5e321793161a96f18238ef2b1708d2645d59902cfe9f6714d6376bd5434b`）与 `harness/**` 8 文件（revision-2 改动的 `guest/impl/impl.mbt` sha256 `fe58e84f…`；逐文件 SHA-256 见 §4.3）；H5c 原始 13 文件逐字节未变；H5b C1/C2 markers 保留且 `(post-return $cabi_post_step)` 已接线；两轮 clean build：core `f4e87060…` 25,967 B、component `47a50b01…` 26,275 B、declared `9315856a…` 26,532 B（revision-1 为 25,211 / 25,519 / 25,776 B）；`test_multilang.py` 2108 checks、`test_multilang_live.py` 456 checks 均 exit 0 |
| E-G6-3-JS-VERDICT | G6-3 | `docs/reviews/v29-g6-js-ts-verdict.md` 的 verdict/工具链/尺寸/确定性 | `VERIFIED`：文件 sha256 `4ed27198b5d135fb975b01bff8bec0a2b021be96d1d6b16bae57a2846ebfec52`（G6-3 更新其中的 matrix 状态句前为 `070df7be…`）；S1 verdict **NO-GO**（component 973,588 B = 14.856×、envelope 1,298,753 B = 1.239×、table 7,712 = 7.53×、6/6 两轮不一致）；S3/deferred **INCONCLUSIVE/未评估**；无 `v29/wasm/languages/js/**`、无 C/C++/WAT/host-side 替代、**无 Wasmtime 52 JS 证据**；B 口径允许 S1 无 JS |
| E-G6-3-PARITY | G6-3 | 三语言 live parity、计数与 opt-in 行为 | `VERIFIED (revision 2 current)`：`uv run --frozen python v29/tests/test_multilang_live.py` exit 0，`languages=3; checks=456`（G6-3 时点 191）；normal N=42 response `8633c226…`（78 B）、output `84ec1b15…` 三语言相同且等于 locked vector；failure `b67bf277…`、refused `e431e7d7…`、unknown `64408145…`（103 B）三语言相同；trap/denied 的 ABI 结果与 Host 分类三语言一致；每 attempt 恰 1 次 `execute_step`、T2 commit 1、receipt +1；terminal 后 duplicate 0 新 execute/receipt/event、re-drive 0；`harness_opt_in=False` 0 Harness 事件 |
| E-G6-4-MATRIX | G6-4 | 三语言 live 矩阵：语言 × case、计数与断言 | `VERIFIED（机器证据；gate PASS under B）`：`uv run --frozen python v29/tests/test_multilang_live.py` exit 0，`languages=3; checks=456`；每语言 `ok`、`invalid_input`、`refused`、`g6.unknown`、`g6.trap`、`g6.denied` 与 legacy opt-in off；断言见 §4.4；运行记录 `v29/.scratch/g6-live/run-20261228T100249Z-57806`（私有 scratch，未跟踪、不提交），公开文档只记录 digest/计数。revision 2 补齐 formal-tree probe 后，`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 为 PASS |
| E-G6-4-NEGATIVE | G6-4 | negative/probe case 的 worker trail 与事件断言 | `VERIFIED`：`invalid_input` 与 `unsupported_operation` 断言 `settlement == "withheld"`/`driver_decision == "continue"`（三语言共 +12 checks）；revision 2 的 probe rows 另断言 `host_result`、`settlement`、`driver_decision`、`effect_status`、terminal event/reason、`execute_step=1`、receipt +1、T2 commit 1；`test_multilang_live.py` exit 0 `languages=3; checks=456`。历史运行 `v29/.scratch/g6-live/run-20261228T063349Z-58390` 记 `checks=269`、`schema=v29-g6-live-evidence-v2`；当前运行 `run-20261228T100249Z-57806` 记 `checks=456`、`schema=v29-g6-live-evidence-v3` |
| E-G6-4-DIGEST | G6-4 | 跨语言 response/output digest 表 | `VERIFIED`：normal response `8633c226…`（78 B）、output `84ec1b15…`、failure `b67bf277…`、refused `e431e7d7…`、unknown `64408145…`（103 B），C17/Rust/MoonBit 完全相同；trap/denied 无 response document，Host 结果为 `responded_error` + `guest_trap`/`guest_denied`；§4.5 |
| E-G6-4-ONCE | G6-4 | at-most-one execute、receipt、settlement、duplicate/opt-in | `VERIFIED`：每 attempt `execute_calls=1`、T2 `commits=1`、receipt +1；terminal 后 duplicate/re-drive 0 新 execute/receipt/event；`harness_opt_in=False` 0 Harness 事件；§4.4 |
| E-G6-4-R2 | G6-4 | R2 core/stage + runtime 与 G5 回归（47 条命令） | `VERIFIED`：revision-2 retained sweep 共 47 条命令全部 exit 0 = 28 R2 core/stage harness + 8 R2 runtime + 11 G5；含 `test_harness_dispatch_live.py` 18/18、`test_harness_dispatch_fixtures.py` 246、`test_harness_lifecycle.py` 138（v25 对齐后）、`test_harness_attempt.py` 3242 live；§4.6 |
| E-G6-4-R2-RUNTIME | G6-4 | R2 runtime suite | `VERIFIED`：8 项全部 exit 0（preflight 30、identity 29、decision 8、worker 24、composition 16、install_binding 7 live、r2_prereq 12 live、f17_live 10 live）；§4.6 |
| E-G6-4-R2-SMOKE | G6-4 | R2 smoke 变体 | `VERIFIED`：11 个变体全部 exit 0（default 22；c17-normal/rust-normal/moonbit-normal 各 23；trap expect=fail 18；nostream 17；denied 18；crash 48；ACK2 36；ACK3 29；non-IDLE 24）；只作 R2 回归；§4.6 |
| E-G6-4-G5 | G6-4 | G5 回归 | `VERIFIED`：11 项全部 exit 0（executor_registry 154 live、trust_chain 129、budget 260、firewall 211、role_audit 109、g5_registry 130 live、g5_role_audit 542 live、admission 355 live、approval 74 live、trust_chain_matrix 92 live、packaging_staging 56 live）；§4.6 |
| E-G6-4-G5H | G6-4 | `g5h` 两轮 exact accept | `VERIFIED`：两轮 exit 0，`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25 probe=26 cleanup=pass`；revision-2 final 时间戳 `2026-12-28T10:05:33Z` / `10:05:44Z`（revision-1 `06:01:19Z` / `06:01:31Z` 为历史）；§4.7 |
| E-G6-4-CONTRACTS | G6-4 | `test_contracts.py` 转绿；D-G6-09 修复 | `VERIFIED`：exit 0，`[passed] v29 contract schema static checks; cases=400; coverage_rows=48; partition=5/8/35; vectors_pass=0`，`static_preflight=pass`，`hygiene=pass ... single_loader_hits=2`，`migration_accept=pass_green exit_code=0 vectors_pass=5`；`v29/migrations.py` 只额外允许 `v29/tests/_crash_child.py`（test-only crash subprocess）；文档整合时独立复跑 `_check_static()` 得 `single_loader_hits=2`；§4.8 |
| E-G6-4-LIFECYCLE | G6-4 | `test_harness_lifecycle.py` v25 对齐 | `VERIFIED`：R2 stale 期望 24→25（`applied[-1]==25`），重跑 `[passed] v29 g5h lifecycle live; cases=138; live=true`；§4.6 |
| E-G6-4-DOCS | G6-4 | docs 收尾与更正（D-G6-07）；revision-2 final status（17/17） | `VERIFIED`：matrix/ledger/README 三文件；相对链接全部解析到已存在文件；已链接 [review-r2](v29-g6-final-review-r2.md) 与其 sha256 `938a298b…`；旧 R2/G5H/engine-policy 文件未改；`git diff --check` exit 0；无 trailing whitespace/tab；revision-1 review 保持 byte-identical（`0351033c…`），与 `CANDIDATE-R2`/14-3/BLOCKED 一并只作历史；§4.9 |
| E-G6-4-REVIEW | G6-4 | 独立 review（revision-2 current ACCEPT + revision-1 历史） | **revision-2：`ACCEPT`（current）**：[v29-g6-final-review-r2.md](v29-g6-final-review-r2.md) sha256 `938a298bf1f7b60c47ae4e43a4b8490e32bcbee10bae4d53cf8fa7d333358723`；接受 G6-4 与 B 口径下的 G6-S1，17 项 = 17 PASS，明确原始 A 未满足、JS/TS S1 NO-GO、S3 INCONCLUSIVE、无 Wasmtime 52 JS 证据；review 时点 D-G6-01 OPEN，2026-12-28 用户选择 B 后 RESOLVED。**revision-1：`REJECT`（历史）**：`docs/reviews/v29-g6-final-review.md` sha256 `0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`，17 项 = 14 PASS / 3 NOT MET；该 verdict 保持历史，本文件不改写。ACCEPT 前的 `CANDIDATE-R2` / 15-2 PENDING 是时点状态，已被 review-r2 取代；见 §9/§10 |
| E-G6-4-PROBES | G6-4 | formal probe ops 的三语言 live 执行与 Host 分类 | `VERIFIED`：每语言 `g6.unknown` → response `64408145…`（103 B）、`send_uncertain`/`withheld`/`stop_recovery`/effect `unknown`/terminal `harness.unknown`（reason `execution_uncertain`）；`g6.trap` → ABI `trap`、无 response document、`responded_error`/`guest_trap`/`withheld`/`continue`/effect `failed`/terminal `harness.settled`（reason `guest_trap`）；`g6.denied` → ABI `err`（`guest step denied`）、无 response document、`responded_error`/`guest_denied`/`withheld`/`continue`/effect `failed`/terminal `harness.settled`（reason `guest_denied`）；每 attempt 恰 1 次 `execute_step`、1 receipt、1 T2 commit；`probes.json` 另记录 duplicate 期望（test-semantics，本 live gate 只验证首次 attempt，不执行 replay）；三语言 Host 分类集合均为单元素；运行 `v29/.scratch/g6-live/run-20261228T100249Z-57806`。边界：probe 级 duplicate/replay 在 `probes.json` 只记为 `defined_not_live`，live gate 不复跑 probe attempt，该能力交给共享 settlement/replay 路径（baseline replay 与 R2 回归是 live），属非阻断残余（§4.10）；trap/denied 的“无 response document”不是对 `output_b64` 缺失的单独 live 断言，而是由正式 ABI trap/err 与 G5 public outcome `trap`/`denied` 得出 |
| E-G6-R2-REQUAL | revision 2 | G6-1-R2 / G6-2-R2 / G6-3-R2 requalification | `VERIFIED`：**G6-1-R2** = contract §4.6.1 + `probes.json` 定义 + `test_multilang.py` 2108 checks + 两轮生成；**G6-2-R2** = C17/Rust formal probe 实现 + current builds/static/live（declared 12,498 B / 10,057 B）；**G6-3-R2** = MoonBit formal probe 实现 + H5c 13 文件保留 + JS/TS verdict 不变（declared 26,532 B）；原始 G6-1/G6-2/G6-3 证据保留为 revision-1 history；见 §10 |

### 4.1 gate 回归清单（G6-1-05 / G6-2 / G6-3 / revision 2；G6-4 增量见 §4.6）

命令为 `uv run python v29/tests/<file>`；标 live 的项由 G6-1-05 / G6-2 / G6-3 / revision 2 主会话实测。表中计数是观察值，不是估算。

| 测试 | Cases / 结果 | 备注 |
|---|---|---|
| `test_g5_expected_contract.py` | 20 | 静态；G6-1-05 复核重跑 |
| `test_g5_resolver_pin.py` | 122 | 静态；resolver sha256 `b9cb58e0…` |
| `test_g5_admission.py` | 355 | live |
| `test_g5_executor_trust_chain.py` | 129 | post-commit 修复后重跑 |
| `test_g5_executor_budget.py` | 260 | post-commit 修复后重跑 |
| `test_g5_executor_firewall.py` | 211 | post-commit 修复后重跑 |
| `test_g5_executor_role_audit.py` | 109 | post-commit 修复后重跑 |
| `test_g5_executor_registry.py` | 154 | live |
| `test_g5_packaging_staging.py` | 56 | live；G6-1-03 staging |
| `test_g5_registry.py` | 130 | live |
| `test_g5_role_audit.py` | 542 | live |
| `test_g5_trust_chain_matrix.py` | 92 | live |
| `test_g5_approval.py --live` | 74 | live |
| `test_harness_dispatch_fixtures.py` | 246 | 静态；R1/R2 回归，非 G6 证据 |
| `test_harness_dispatch_live.py` | 18/18 PASS | live |
| `test_multilang.py` | 50 cases / 2108 checks（revision 2 current；写作者独立复跑） | G6-1-04 vectors gate + revision-2 probe 定义校验；G6-2 时点 1870、G6-3 时点 1957；三树各 golden 9 / guest-negative 4 / probes 3，并两轮构建三树 |
| `test_multilang_live.py` | 3 languages / 456 checks（revision 2 current） | live；G6-2 时点 127、G6-3 时点 191、revision-1 G6-4 269；每语言 `ok`/`invalid_input`/`refused`/`g6.unknown`/`g6.trap`/`g6.denied`/legacy opt-in off（§4.4） |

补充：`uv run python v29/tests/test_contracts.py` 现已 exit 0（`cases=400`、`static_preflight=pass`、`migration_accept=pass_green exit_code=0 vectors_pass=5`），D-G6-09 在 G6-4 关闭（R-09；见 §4.8）；revision 2 期间由写作者独立复跑确认。该 gate 转绿不等于全仓 aggregate green，本文件仍不作无边界声明。

### 4.2 G6-2 语言树与构建 digest

树文件 SHA-256（revision 2 current；工作区实测，公共仓库路径，不含本机绝对路径）。revision 2 改动的源文件是 C17 `src/guest.c`（`155c7671…` → `bedc6aa4…`）与 Rust `src/lib.rs`（`ec5e183d…` → `fbec65bb…`）；其余文件未变：

| 语言 | 文件 | SHA-256 |
|---|---|---|
| C17 | `v29/wasm/languages/c17/README.md` | `16e733079c9a523404e59d6e45ac1cdc468cf272d89ede7e81d814b1928ee872` |
| C17 | `v29/wasm/languages/c17/build.sh` | `0c72cd289a39c791b3668725c7e2d838d7149bc9d089bb7f25e6ccfdc1b29830` |
| C17 | `v29/wasm/languages/c17/toolchain.lock` | `01150f453e26fa7a4cf8cb03bd528c8405d9297cc93de1b2143924cd0b1580c1` |
| C17 | `v29/wasm/languages/c17/src/guest.c` | `bedc6aa4b7ba745b7f11b3f2dc552bb3a7946a36bca5c783dbc5ac0cc7db4fda` |
| C17 | `v29/wasm/languages/c17/wit/expected.wit` | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| Rust | `v29/wasm/languages/rust/Cargo.lock` | `c824f6d56b927428ee9b6328186999919bcd9cf4e55d51f8181903811800f6f1` |
| Rust | `v29/wasm/languages/rust/Cargo.toml` | `424054e1220183789e49e555ba39d5b87fd9ba6f49311005df63f10100b13c04` |
| Rust | `v29/wasm/languages/rust/README.md` | `668bd2b75a730b9572847066b991a83fe232835aa4305c03df58e22c50ef8bfa` |
| Rust | `v29/wasm/languages/rust/build.sh` | `155abdba808468f434f4229d9832897d97c13a86fe4230d43de5de2afebd9ccb` |
| Rust | `v29/wasm/languages/rust/toolchain.lock` | `21062f947293180dae339340f167c2087047260911427004ad98a1e18ec2c8f1` |
| Rust | `v29/wasm/languages/rust/src/lib.rs` | `fbec65bb7c2a92a5ef4de8a35af85fda16e6e08f071893b1cbc7a23f0059f918` |

C17 `wit/expected.wit` 与 G5 合同 WIT `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 字节一致（同一 sha256）。

两轮独立 clean build 产物（revision 2 current；C17/Rust 各自两次构建，核心输出逐字节相同）：

| 语言 | 产物 | SHA-256 | Bytes | 两轮 |
|---|---|---|---|---|
| C17 | `core.wasm` | `b08fcbd8b8d9c92d667ae2e25a4f086c366d79aa027ca9ba71298a963138a906` | 11,971 | byte-identical |
| C17 | `component.wasm` | `677523fbd9eed37a828a0f0cf42e8f5dd394d9703d09f81cbc3cf94b985d48b3` | 12,241 | byte-identical |
| C17 | `declared.wasm` | `2e519f2927c4715f7b30bb370db29212d779ac6ffdc7d9f95ee59c5ca1bba818` | 12,498 | byte-identical |
| Rust | `core.wasm` | `82d116e518ea0ee773c9fbb3a3d5c57c0b26a27d3d0fe748c34d7a8438d5b267` | 9,503 | byte-identical |
| Rust | `component.wasm` | `cce07c2a80cabf1cfeb4f27c598440a60bbaea31b63e4c675d582c920d9d435c` | 9,800 | byte-identical |
| Rust | `declared.wasm` | `2e476d4332f2ccdc0c298ec744710e67b247aad487c23b87ea712d639ff8cbf3` | 10,057 | byte-identical |

`declared.wasm` 是 G5 admission 使用的组件；两树均 ≤65,536 B。离线 probe 使用的 wasmtime 51.0.0 只验证 golden/negative 响应，**不是** G5 live 引擎（52.0.1）；live 证据见 E-G6-2-LIVE。

revision-1 历史值（只在 revision-1 证据中有效）：C17 core `0e6e4c31…` 10,926 B、component `889fafae…` 11,196 B、declared `1b54f4b4…` 11,453 B、build.json `cc1d37c5…`；Rust core `256572c7…` 8,577 B、component `7f712e28…` 8,874 B、declared `0c3dbe93…` 9,131 B、build.json `6da08e40…`。revision 2 未单独记录 build.json digest，因此不把旧 build.json 值当作当前值。

### 4.3 G6-3 MoonBit 树、H5c 保留与 JS verdict

G6-3 在 `v29/wasm/languages/moonbit/**` 下只新增隔离的 `harness/**` envelope guest 与 `build_harness.sh`，不覆盖 H5c 原始文件。新增文件 SHA-256（工作区实测；公共仓库路径）：

| 文件 | SHA-256 | Bytes |
|---|---|---|
| `v29/wasm/languages/moonbit/build_harness.sh` | `b8ce5e321793161a96f18238ef2b1708d2645d59902cfe9f6714d6376bd5434b` | 29,772（exec） |
| `v29/wasm/languages/moonbit/harness/README.md` | `e3e27c86512c74b0813901e63a09efd317f6d8fb2f2295c26abf45885a2cdd81` | — |
| `v29/wasm/languages/moonbit/harness/toolchain.lock` | `62c0644c149336b618b97f635c4ed6a1ebb1eb527f292605693d6f52094e72f2` | — |
| `v29/wasm/languages/moonbit/harness/guest/moon.mod` | `8133e0af0af57b02fa63e9bff3e04176e2f0c08134a1283f6da11d0f1c77626e` | — |
| `v29/wasm/languages/moonbit/harness/guest/impl/impl.mbt` | `fe58e84f5eafeb12ae4d7c347578a46b244d6d5244bcdfa825a6165af6d4d51b`（revision 2；revision-1 为 `013ad67b…`） | — |
| `v29/wasm/languages/moonbit/harness/guest/impl/moon.pkg` | `cf42fe0357615ed280c6e0ae363023092b1d2eb41619d33c2d99903713d621d1` | — |
| `v29/wasm/languages/moonbit/harness/guest/impl/bindings.mbt` | `3327fad1bcd5f440b4cad312e322a63a1c9d6da90a6b1b622beedddfee31b576` | H5c 模板副本 |
| `v29/wasm/languages/moonbit/harness/guest/gen/cabi/cabi.mbt` | `274ff31c3c001dde42ecd4feb8ca77c506166db6293fb9cf0b235fb846b5adf4` | H5c 模板副本 |
| `v29/wasm/languages/moonbit/harness/guest/gen/cabi/moon.pkg` | `df846f78d1152b2296c4031db57f30dbab86c14cd1a4d514611c10e4be423a1b` | H5c 模板副本 |

后三个文件与 H5c 模板逐字节相同（`build_harness.sh` 以 `cmp` 校验），因此 H5b 的 C1/C2 修复在新树继续生效：allocator 分配 `size + 8` 并 `init_array8`、导出 `cabi_post_step`，declared component 的 `step` 含 `(post-return $cabi_post_step)`；lock 锁定 moon `0.1.20261218 (6ec65ea)`（`b9c71aba…`）、moonc `v1.0.0-rc3+59b6157b9`（`153a10bf…`）、wasm-tools 1.264.0（`57c89a57…`）。wasmtime 51.0.0 只是离线 probe，**不是** G5 live 引擎。 revision 2 只改 `guest/impl/impl.mbt` 以加入 probe ops，`cabi.mbt`/`cabi/moon.pkg`/`bindings.mbt` 仍与 H5c 模板逐字节相同，H5b 的 C1/C2 修复不受影响。

H5c 原始 13 文件（`git diff` 对既有树为空，静态测试另按 SHA-256 校验）：

| 文件 | SHA-256 |
|---|---|
| `guest/moon.mod` | `f14e5d222f669d6b2e21e1d2e25878764d8edcbcb1a09f2b2c9667de194fd926` |
| `guest/impl/impl.mbt` | `56b1492d89f6b41ad53f1067bac8cce1fd42373120672dfd0d9b5efbd9c7d145` |
| `guest/impl/bindings.mbt` | `3327fad1bcd5f440b4cad312e322a63a1c9d6da90a6b1b622beedddfee31b576` |
| `guest/impl/moon.pkg` | `eeec1c5d76938e4aa1c8a36e449262225c14fdabe35387d22120a2623b329fd0` |
| `guest/gen/cabi/cabi.mbt` | `274ff31c3c001dde42ecd4feb8ca77c506166db6293fb9cf0b235fb846b5adf4` |
| `guest/gen/cabi/moon.pkg` | `df846f78d1152b2296c4031db57f30dbab86c14cd1a4d514611c10e4be423a1b` |
| `patches/0001-cabi-allocator.patch` | `3a4dabcbb3ba70ef0455143c6ebd89db9db3c9371bd39d5318369e1bcf745700` |
| `patches/0002-cabi-post-step.patch` | `7304a71e433560b2cc502ea9605108f2ad89b3a7418feeba63999dc6b1c423db` |
| `build.sh` | `c741260faf21374e7d68bf592742a80c596f64457b36acf8e99181ea71686c3b` |
| `toolchain.lock` | `759c2922c09c4d09f871ec45cab7adc907e556bcdf8761fb52e4b8fe72cdc2f5` |
| `README.md` | `1c354ba2a497fa0a718e0311a279274723062df1a7b121feafa46f7621015f06` |
| `recheck.sh` | `f21350282c59e5d2733fcacab58dda69a3b84ad918d45417d96ba9eba63708cb` |
| `wit/expected.wit` | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |

MoonBit harness 两轮独立 clean build 产物（revision 2 current；两轮 byte-identical）：

| 产物 | SHA-256 | Bytes | 两轮 |
|---|---|---|---|
| `core.wasm` | `f4e87060f0eb49ce42a6c13ee3a4446555f55bef8d80573515797cbe4db42b30` | 25,967 | byte-identical |
| `component.wasm` | `47a50b0165465ad0aeb3bd7714c96ce9e6af1245fd99ee1c523160201d17df68` | 26,275 | byte-identical |
| `declared.wasm` | `9315856a74ab31af7699cc59c680c4d9dc8f244186949c1e430eca7babef617a` | 26,532 | byte-identical |

declared 组件 0 imports、1 outer export `step`、frozen `pgagent:fiber-core@1.0.0#fiber` target、≤65,536 B；live 响应见 E-G6-3-PARITY。

revision-1 历史值（只在 revision-1 证据中有效）：core `74314d83…` 25,211 B、component `5eb0753b…` 25,519 B、declared `9e77a9cd…` 25,776 B、build.json `3c586825…`；revision 2 未单独记录 build.json digest。

JS/TS 侧只新增 verdict 文件，不创建语言树：`docs/reviews/v29-g6-js-ts-verdict.md` sha256 `4ed27198b5d135fb975b01bff8bec0a2b021be96d1d6b16bae57a2846ebfec52`，S1 verdict **NO-GO**、S3/deferred **INCONCLUSIVE/未评估**；复用旧 preflight 证据（probe 为 Wasmtime 44.0.0/51.0.0），**不声称任何 Wasmtime 52 JS 证据**；未用 C/C++/WAT/host-side 调用替代，B 口径下 `v29/wasm/languages/js/**` 不存在。

### 4.4 G6-4 语言 × case 矩阵（三语言正式树 live）

`uv run --frozen python v29/tests/test_multilang_live.py` exit 0：`languages=3; checks=456`（revision 2 current；revision-1 post-review 为 269、review 时点 257）。每语言执行同一组 case；下表是 case 类、request、guest 响应与断言，不是每语言 456 项的逐项展开。

| Case | request（canonical） | guest 响应 | Host 结果 | 断言（每语言） | C17 | Rust | MoonBit |
|---|---|---|---|---|---|---|---|
| 正常 `ok` | `{"n":42}` | `ok`，response `8633c226…`（78 B） | `responded_ok`；effect `succeeded`；terminal `succeeded`；settlement `withheld`；decision `continue` | `execute_calls=1`；T2 `commits=1`；receipt +1；`harness.prepared/dispatched/settled` seq 1/2/3；`terminal=true`；model→tool→model→terminal（final model trail 存在）；duplicate 0 新 execute/receipt/event；re-drive `steps=0` | PASS | PASS | PASS |
| 失败 `invalid_input` | `{"raw_input_hex":"0020000000000000"}`（2^53） | `error`，`invalid_input`，response `b67bf277…` | `responded_error`；effect/terminal `failed`；settlement `withheld`；decision `continue` | `execute_calls=1`；T2 `commits=1`；receipt +1；seq 1/2/3；worker trail `settlement=withheld` 与 `driver_decision=continue`（post-review 补断言） | PASS | PASS | PASS |
| 拒绝 `unsupported_operation` | `{"n":42,"op":"g6.unsupported"}` | `refused`，`unsupported_operation`，response `e431e7d7…` | `responded_error`；effect/terminal `failed`；settlement `withheld`；decision `continue` | `execute_calls=1`；T2 `commits=1`；receipt +1；error code 精确；worker trail `settlement=withheld` 与 `driver_decision=continue`（post-review 补断言） | PASS | PASS | PASS |
| probe `g6.unknown` | `{"n":42,"op":"g6.unknown"}` | ABI `ok`；canonical response `disposition:"unknown"`、code `outcome_unknown`、detail `guest step outcome could not be determined`，response `64408145…`（103 B） | `send_uncertain`；settlement `withheld`；decision `stop_recovery`；effect `unknown`；terminal `harness.unknown`（reason `execution_uncertain`） | `execute_calls=1`；T2 `commits=1`；receipt +1；event seq 1/2/3（prepared/dispatched/unknown）；response bytes 等于 `probes.json` | PASS | PASS | PASS |
| probe `g6.trap` | `{"n":42,"op":"g6.trap"}` | canonical ABI `trap`；无 response document | `responded_error` / `guest_trap`；settlement `withheld`；decision `continue`；effect `failed`；terminal `harness.settled`（reason `guest_trap`） | `execute_calls=1`；T2 `commits=1`；receipt +1；`len(documents)==1`；G5 public outcome `trap` | PASS | PASS | PASS |
| probe `g6.denied` | `{"n":42,"op":"g6.denied"}` | canonical ABI `err`，UTF-8 `guest step denied`；无 response document | `responded_error` / `guest_denied`；settlement `withheld`；decision `continue`；effect `failed`；terminal `harness.settled`（reason `guest_denied`） | `execute_calls=1`；T2 `commits=1`；receipt +1；G5 public outcome `denied` | PASS | PASS | PASS |
| legacy opt-in off | `{"n":42}` | 不进入 Harness envelope | Host-legacy 路径 | `harness_opt_in=False` 时 Harness 事件数 0；`steps=2` | PASS | PASS | PASS |
| duplicate/replay | 同上（terminal 后重复） | 不产生第二次响应 | replay/withheld | 0 新 execute、0 新 receipt、0 新 event；`steps=0` | PASS | PASS | PASS |

补充：正式树 live case 覆盖 baseline `ok` / `invalid_input` / `unsupported_operation`，以及 revision 2 在 contract §4.6.1 定义的 `g6.unknown` / `g6.trap` / `g6.denied` 三个 formal probe ops。probe 请求仍满足完整 validation（8-byte Uint53 `call.input`、canonical CBOR、G5 ceilings）；每个 probe attempt 恰 1 次 `execute_step`、1 receipt、1 T2 commit。`timeout`/`crash` 仍只作 R2 fixture-lane 回归，且不在 deep plan §11.1 的 required inventory。revision-1 独立 review 的 blocking gap（缺 formal-tree live `unknown` 与 formal-tree trap/denied ABI）已由本表关闭，`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 现为 PASS；§4.10 记录该变化。

### 4.5 G6-4 跨语言 digest

| 用例 | response CBOR SHA-256 | Bytes | output digest | C17 | Rust | MoonBit |
|---|---|---|---|---|---|---|
| normal N=42 | `8633c2268759426f1474183aa740f82de33ebe004c1fa2ba1be6056f9a5e6246` | 78 | `84ec1b1552e858c1c91345e3590e4fe8888ab44c359b099cd0f19097b5b48b23` | 相同 | 相同 | 相同 |
| failure 2^53 | `b67bf2773366081d781c9559c45c360a6961d7b350eefd0d2fce9e6015921569` | — | — | 相同 | 相同 | 相同 |
| refused unsupported op | `e431e7d7b1c54a81acf601a88625cb29d71759552197d5a56c6e5c3d5976512c` | — | — | 相同 | 相同 | 相同 |
| unknown probe | `64408145a00085cf360c90b540a6ff7995908992a874679fcb7912ad40dfc531` | 103 | — | 相同 | 相同 | 相同 |
| trap probe | 无 response document（canonical ABI `trap`） | — | — | 相同 | 相同 | 相同 |
| denied probe | 无 response document（canonical ABI `err`，`guest step denied`） | — | — | 相同 | 相同 | 相同 |

normal response 与 output digest 同时等于 locked N=42 vector；failure/refused response 等于 `v29/wasm/vectors/abi-negative.json` 的 `NEG-GUEST-INPUT-OVER-UINT53-01` / `NEG-GUEST-UNSUPPORTED-OP-01`；unknown response 等于 `probes.json` 的 `PROBE-GUEST-UNKNOWN-01`；trap/denied 没有 guest response document，其 ABI 结果（`trap` / `err`）与 Host 分类（`guest_trap` / `guest_denied`）三语言一致。三语言 response digest 集合均为单元素。

### 4.6 G6-4 R2 / G5 回归清单

命令为 `uv run python v29/tests/<file>`，revision-2 retained sweep 共 **47 条命令全部 exit 0**：**28 项 R2 core/stage harness + 8 项 R2 runtime + 11 项 G5 = 47**。计数是 revision-2 主会话的观察值，不是估算；文档整合时另独立复跑了 `test_multilang.py`、`test_multilang_live.py` 的既有证据与 `test_contracts.py`。下表逐项列出这 47 条命令（28 条 core/stage harness + 8 条 runtime + 11 条 G5）。历史记号“R2 core 16 + stage 13”来自更早的 R2 分组，其中包含单独运行的 `uv run python -m v29.migrations accept --profile g5h` 命令，**不是**这 47 条 sweep 的分组，不再用于描述本 sweep。

| 测试 | Cases / 结果 | 备注 |
|---|---|---|
| `test_harness_dispatch_repro.py --expect=fixed` | 43 | A1–A9 PASS |
| `test_harness_protocol.py` | 759 | |
| `test_harness_gateway.py` | 1089 | |
| `test_harness_composition.py` | 620 | |
| `test_harness_idempotency.py` | 433 | |
| `test_harness_negative.py` | 185 | `not_implemented=0` |
| `test_harness_inverse.py` | 827 | |
| `test_harness_teardown.py` | 1624 | |
| `test_harness_process.py` | 51 | |
| `test_harness_binding_unit.py` | 16 | |
| `test_harness_attempts.py` | 306 | |
| `test_harness_attempts_live.py` | 127 | live |
| `test_harness_dispatch.py` | 209 | |
| `test_harness_dispatch_live.py` | 18/18 | live；fixture lanes 含 c17-trap/denied/timeout/unknown、rust-normal、moonbit-normal |
| `test_harness_dispatch_fixtures.py` | 246 | 静态；R1/R2 回归，不进入 G6 证据列 |
| `test_harness_binding.py` | 17 | live |
| `test_harness_registry.py` | 250 | live |
| `test_harness_lifecycle.py` | 138 | live；R2 stale 期望对齐 parser-v2 v25 后重跑 |
| `test_harness_crash.py` | 115 | live |
| `test_harness_attempt.py` | 3242 | live |
| `test_harness_debt_unit.py` | 139 | |
| `test_harness_listener.py` | 22 | |
| `test_harness_listener_live.py` | 28 | live |
| `test_harness_listener_coordinator.py` | 26 | |
| `test_harness_process_live.py` | 17 | |
| `test_harness_process_session.py` | 25 | |
| `test_harness_process_v25.py` | 11 | |
| `test_harness_process_v25_live.py` | 2 | live |
| `test_harness_runtime_preflight.py` | 30 | R2 runtime suite |
| `test_harness_runtime_identity.py` | 29 | R2 runtime suite |
| `test_harness_runtime_decision.py` | 8 | R2 runtime suite |
| `test_harness_runtime_worker.py` | 24 | R2 runtime suite |
| `test_harness_runtime_composition.py` | 16 | R2 runtime suite |
| `test_harness_install_binding.py` | 7 | live |
| `test_harness_r2_prereq.py` | 12 | live |
| `test_harness_runtime_f17_live.py` | 10 | live |
| `test_harness_runtime_smoke_live.py`（变体） | default 22；c17-normal 23；rust-normal 23；moonbit-normal 23；trap（expect=fail）18；nostream 17；denied 18；crash 48；ACK2 36；ACK3 29；non-IDLE 24 | 11 个变体全部 exit 0；只作 R2 回归，fixture normal lane 不是 G6 正式证据 |

G5 回归（全部 exit 0）：

| 测试 | Cases / 结果 |
|---|---|
| `test_g5_executor_registry.py` | 154 live |
| `test_g5_executor_trust_chain.py` | 129 |
| `test_g5_executor_budget.py` | 260 |
| `test_g5_executor_firewall.py` | 211 |
| `test_g5_executor_role_audit.py` | 109 |
| `test_g5_registry.py` | 130 live |
| `test_g5_role_audit.py --live` | 542 live |
| `test_g5_admission.py` | 355 live |
| `test_g5_approval.py --live` | 74 live |
| `test_g5_trust_chain_matrix.py --live` | 92 live |
| `test_g5_packaging_staging.py` | 56 live |

### 4.7 G6-4 `g5h` 两轮 accept

`uv run python -m v29.migrations accept --profile g5h` 两轮 clean scratch（revision-2 final），均 exit 0：

| 轮次 | 时间戳 | applied | probe | cleanup |
|---|---|---|---|---|
| 1 | `2026-12-28T10:05:33Z` | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25` | 26 | pass |
| 2 | `2026-12-28T10:05:44Z` | 同上 | 26 | pass |

catalog max 25，无 26 注册；version 6 仍 deferred。revision 2 未新增 migration，冻结 SQL/control/manifest 无变更；revision-1 的时间戳 `2026-12-28T06:01:19Z` / `06:01:31Z` 为历史。

### 4.8 `test_contracts.py` 转绿与 D-G6-09 修复

| 项 | 值 |
|---|---|
| 代码改动 | `v29/migrations.py::_check_secret_scan_and_single_loader` 的允许清单改为精确 `["v29/migrations.py", "v29/tests/_crash_child.py"]`，注释说明后者是 test-only crash subprocess |
| 生产意图 | 精确等值比较；新增第三个 `psycopg2` loader 仍失败；production loader 未变 |
| 静态检查 | `uv run python -c "from v29 import migrations; migrations._check_static()"` exit 0；`hygiene=pass ... single_loader_hits=2`（文档整合与 revision-2 期间均独立复跑） |
| 契约 gate | G6-4 主会话实测；revision 2 期间写作者独立复跑：`test_contracts.py` exit 0：`[passed] v29 contract schema static checks; cases=400; coverage_rows=48; partition=5/8/35; vectors_pass=0`；`static_preflight=pass`；`migration_accept=pass_green exit_code=0 vectors_pass=5` |
| 结论 | D-G6-09 RESOLVED（R-09）；仍不把该 gate 结果扩大为“全部仓库测试 green” |

### 4.9 文档更正与一致性检查（D-G6-07）

旧文档保持原样，只在本 matrix/ledger 追加更正。下表左侧是旧行的历史口径，右侧是当前口径。

| 旧文件/行 | 旧口径（历史） | 当前口径（以此为准） |
|---|---|---|
| `docs/reviews/v29-g5h-r2-conformance.md:51` | “no R2 PASS” | 同文件 `:3` 已记 **R2 PASS ACCEPTED at `2c565132`**；正式证据 `docs/reviews/v29-g5h-r2-pass-evidence.md`。旧句是写出时点历史 |
| `docs/reviews/v29-g5h-conformance-matrix.md:12,811` | “S1 = C17 + Rust；MoonBit NO-GO” | G6-3 已落地 MoonBit envelope guest（`v29/wasm/languages/moonbit/harness/**`，H5c 13 文件逐字节未变）并取得三语言 live parity；当前 S1 = **C17 + Rust + MoonBit（条件准入）**；JS/TS 另行 **NO-GO** |
| `docs/designs/v29-engine-version-policy-2026-12-27.md:26,171` | parser-v2 = “migration 17” | parser-v2 = migration **25** `0025_wasm_parser_v2`；`g5h` = `1–5,7–25`、probe **26**；catalog 无 26 |

一致性检查（revision-2 文档收尾时执行）：

| 检查 | 结果 |
|---|---|
| 三份文档相对链接 | 全部解析到已存在文件（matrix/ledger 的 `../plans/`、`../designs/`、`../reviews/`、同目录 `v29-g6-*.md`；README 的 `../docs/...`）；新增的 `[final review](v29-g6-final-review.md)` 解析到 reviewer 的 revision-1 文件；[review-r2](v29-g6-final-review-r2.md) 解析到 revision-2 fresh review 文件（两者都是 reviewer 写入、未由本文件改写） |
| 旧文档改动 | 无：revision-2 diff 限于三份目标文档 + revision-2 代码/测试/vectors（contract §4.6.1 与 deep plan §11 是用户指令下的 revision-2 修订，不在本任务写域内由本任务改写）；revision-1 与 revision-2 的 review 文件均为 reviewer 写入的未跟踪证据；R2/G5H/HL/H5/engine-policy 未改 |
| `git diff --check` | exit 0；无 trailing whitespace、无 tab |
| 结论 | D-G6-07 RESOLVED（R-07）；旧文件保留历史，引用时以本表右列为准；revision-1 review 的 REJECT 保持历史、revision-2 review-r2 的 ACCEPT 为当前 verdict，两者互不改写 |

### 4.10 formal probe coverage 与 R2 边界（unknown / trap / denied / timeout / crash）

| 项 | 事实 | 结论 |
|---|---|---|
| revision-2 formal triggers | contract §4.6.1 与 `probes.json` 定义 `g6.unknown`/`g6.trap`/`g6.denied` 三个 deterministic probe ops；三棵正式树实现并在 live gate 执行（E-G6-4-PROBES） | `unknown`/`trap`/`denied` 现在是 formal-tree live 证据，不再只由 fixture lane 覆盖；revision-1 的 blocking gap 关闭 |
| `unknown` | ABI `ok` + canonical response `disposition:"unknown"`；Host `send_uncertain`/`withheld`/`stop_recovery`；effect `unknown`；terminal `harness.unknown` | 正式树 live case；response 等于 `PROBE-GUEST-UNKNOWN-01`（`64408145…`，103 B） |
| `trap`/`denied` | canonical ABI `trap` / `err`（UTF-8 `guest step denied`），无 response document；Host `responded_error` + `guest_trap`/`guest_denied`，effect `failed`，terminal `harness.settled` | 正式树 live case；三语言 ABI 与 Host 分类一致 |
| `timeout`/`crash` | 不在 deep plan §11.1 的 required probe inventory；仍属 G5/R2 故障分支 | 只作 R2 fixture-lane / smoke 回归；不声称 formal-tree live 覆盖 |
| fixture lane | fixed-response fixtures，guest 忽略输入 | 仍不替代正式 tree live；不得上调为 G6 证据 |
| 历史（revision 1） | deep plan §7.2 要求 formal-tree live `unknown` 与 formal-tree trap/denied ABI；revision-1 candidate 只覆盖 `ok`/`error`/`refused`，frozen §4.6 无 deterministic trigger | revision-1 review 把它认定为 blocking gap 1；revision 2 通过重开 G6-1 测试语义修复，见 §10 |
| probe replay（残余，非阻断） | `probes.json` 为三个 probe case 记录 duplicate/replay 期望并标 `defined_not_live`；live gate 不复跑 probe attempt，实际 replay 证据来自 baseline `ok`/failed attempt 与 R2 回归 | probe 级 replay 交给共享 settlement/replay 路径；review-r2 §6 记为非阻断残余，不改变 §11.2 的 required dispositions |
| 无 response document 的证据边界 | trap/denied 的“无 response document”由正式树 canonical ABI `trap`/`err` 加 G5 public outcome `trap`/`denied` 推出；live gate 不单独断言 `output_b64` 字段缺失 | 证据成立但属推断式边界；文档不声称存在显式 live absence 断言 |

---


## 5. G6-1 谓词 checklist

谓词原文见 [deep plan §4.3](../plans/v29-g6-deep-plan-2026-12-28.md)。

| # | 谓词项 | 证据指针 | 结果 |
|---|---|---|---|
| 1 | `ParserV2_PASS` | E-G6-1-PARSER；§4.1 `test_g5_resolver_pin` 122 | PASS |
| 2 | `PackagingStaging_CleanClone_PASS` | E-G6-1-PACKAGING；`test_g5_packaging_staging` 56 | PASS |
| 3 | `G6ScopeDecision_Recorded` | 合同 §2：B 口径已记录、A 未满足、JS/TS S1 NO-GO；D-G6-01 当时 OPEN；2026-12-28 用户选择 B 后 RESOLVED（R-10） | PASS（记录项；后续由用户选择 B 关闭） |
| 4 | `G6GuestContract_v1_Frozen` | 合同冻结哈希 `1b8b0ce1dade…`；§9 addendum 只改状态不改语义 | PASS |
| 5 | `G6Vectors_Locked ∧ TwoRoundGenVerify_Identical` | E-G6-1-VECTORS；`cases=50`（golden 9 / abi-negative 34 / probes 3）、`two_round=identical`、2108 checks（revision 2；revision-1 为 47 cases / 1760 checks） | PASS |
| 6 | `G5H_AcceptTwice_Exact` | E-G6-1-ACCEPT-A/B；两轮 `applied` 精确、exit 0 | PASS |
| 7 | `ProbeRejectsNextUnknownVersion` | probe 26；catalog max 25；无 26 注册；accept 输出 `probe=26` | PASS |
| 8 | `FrozenSQL_Unchanged` | E-G6-1-GATE：七个冻结面 diff 为空 | PASS |
| 9 | `AdditiveMigrationOnly` | SQL 侧仅新增 `schema_v4_parser.sql`，migration 25 additive、依赖 14 | PASS |
| 10 | `NoProductionActivation` | 无 activation 入口；packaging 只写 scratch staging；无 shared prefix 写入 | PASS |
| 11 | `NoG6LanguageTreeImplementedYet` | `v29/wasm/languages` diff 为空；仍只有 `moonbit/`（raw preflight） | PASS |

结论：11/11 满足 → **G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）**。该结论当时不改变 D-G6-01 的 OPEN 状态；D-G6-01 后于 2026-12-28 由用户选择 B 关闭；本行不产生 G6-S1/G6 PASS。

### 5.1 G6-2 谓词 checklist

谓词原文见 [deep plan §5.3](../plans/v29-g6-deep-plan-2026-12-28.md)。

| # | 谓词项 | 证据指针 | 结果 |
|---|---|---|---|
| 1 | `C17FormalTree_PASS` | E-G6-2-TREES；§4.2 C17 五文件；C17 golden 9 / guest-negative 4；zero import、frozen `fiber` target | PASS |
| 2 | `RustFormalTree_PASS` | E-G6-2-TREES；§4.2 Rust 六文件；Rust golden 9 / guest-negative 4；zero import、frozen `fiber` target | PASS |
| 3 | `Each_OfflineTwoRoundBuild_ByteIdentical` | E-G6-2-BUILD；§4.2：C17/Rust 的 core/component/declared/build.json 两轮均 byte-identical | PASS |
| 4 | `Each_ComponentZeroImport ∧ WASIOff ∧ Ceilings_PASS` | E-G6-2-TREES：两树 0 imports、0 WASI；revision-2 declared C17 12,498 B / Rust 10,057 B，均 ≤65,536 B（revision-1 11,453 / 9,131 B 为历史） | PASS |
| 5 | `Each_EnvelopeV1RequestDecode_PASS` | 每树 golden 9 个 envelope-v1 正例请求解码通过；live N=42 使用真实 request | PASS |
| 6 | `Each_EnvelopeV1ResponseCanonical_PASS` | 每树 golden 9 + guest-negative 4 的响应字节精确匹配 `v29/wasm/vectors/**`；live 响应 digest 等于 locked vector | PASS |
| 7 | `Each_UsesCallInput_NotFixedResponse` | live N=42 响应由 request `{"n":42}` 导出；failure 由 `raw_input_hex`（2^53）导出 frozen `invalid_input`；未使用固定响应 fixture lane | PASS |
| 8 | `G5H_AcceptTwice_Exact` | §3.1 共同证据：两轮 accept exit 0，applied 精确、probe 26、cleanup pass；时间戳 `2026-12-28T04:52:32Z` / `04:52:44Z` | PASS |
| 9 | `RuntimeWorker_OptIn_T1_T2_Normal_PASS(C17, Rust)` | E-G6-2-LIVE：T1 prepared / T2 commit、event seq 1/2/3；每 normal attempt 1 次 `execute_step`、receipt +1；duplicate 0 执行/0 receipt/0 event | PASS |
| 10 | `CrossLanguage_ResponseParity(C17, Rust)` | E-G6-2-LIVE：normal response 与 output digest 在两语言间完全相同，且等于 locked vector | PASS |
| 11 | `NoDirectExecuteStep_AsGate` | E-G6-2-LIVE：gate 入口是真实 `RuntimeWorker`/`HarnessGateway`；`execute_step` 仅为 G5 内部执行计数，未作为 gate 路径或测试入口 | PASS |
| 12 | `FrozenSQL_Unchanged` | G6-2 工作区未改冻结 SQL/control/manifest（`schema.sql`、`schema_v2_executor.sql`、`schema_v3_association_reads.sql`、`pgagent_wasm--1.0.0.sql`、`pgagent_wasm.control`、`ddl_manifest.json`、`executor_ddl_manifest.json`）；`git diff --check` exit 0 | PASS |
| 13 | `AdditiveMigrationOnly` | G6-2 未新增 migration；`g5h` 仍精确 `1,2,3,4,5,7..25`（25 由 G6-1-02 的 parser-v2 加入） | PASS |
| 14 | `NoProductionActivation` | 无 production activation 入口或执行；G6-2 只写语言树、测试与文档，live 证据使用 disposable scratch PostgreSQL | PASS |

结论：14/14 满足 → **G6-2 stage gate = PASS（2026-12-28）**。该结论不关闭 D-G6-04/D-G6-05（MoonBit envelope guest 与 JS/TS verdict 仍需 G6-3），也不关闭 D-G6-01/06/07/09，不产生 G6-S1/G6 PASS。 revision 2 的 requalification 不改变 14 项逐项结果，追加 `G6_2_PASS_R2` 证据见 §10。

### 5.2 G6-3 谓词 checklist

谓词原文见 [deep plan §6.3](../plans/v29-g6-deep-plan-2026-12-28.md)。

| # | 谓词项 | 证据指针 | 结果 |
|---|---|---|---|
| 1 | `MoonBitEnvelopeGuest_PASS` | E-G6-3-MOONBIT；§4.3：新树 9 文件、revision-2 declared 26,532 B（revision-1 25,776 B 为历史）、0 imports、envelope-v1 request/response 与 3 probe ops；`test_multilang.py` MoonBit golden 9 / guest-negative 4 / probes 3 | PASS |
| 2 | `MoonBitRuntimeWorker_OptIn_T1_T2_PASS` | E-G6-3-PARITY：`RuntimeWorker(harness_opt_in=True)` + T1/T2（prepared/dispatched/settled，seq 1/2/3）；每 attempt 1 次 `execute_step`、T2 commit 1、receipt +1 | PASS |
| 3 | `MoonBitH5bH5cConditions_Retained` | H5c 原始 13 文件逐字节未变；新树 C1 allocator markers（`size + 8`、`init_array8`）与 C2 `cabi_post_step` markers 保留；declared `step` 含 `(post-return $cabi_post_step)` | PASS |
| 4 | `CrossLanguage_ResponseParity(C17, Rust, MoonBit)` | E-G6-3-PARITY：三语言 normal response `8633c226…`（78 B）、output `84ec1b15…`、failure response `b67bf277…` 完全相同 | PASS |
| 5 | `JS_TS_VerdictRecorded` | E-G6-3-JS-VERDICT：[verdict](v29-g6-js-ts-verdict.md) sha256 `4ed27198…`，S1/S3 状态与工具链/尺寸/确定性证据齐备 | PASS |
| 6 | `JS_TS_Verdict ∈ {GO, NO-GO}` | verdict 取值 **NO-GO** | PASS |
| 7 | `(NO-GO ∧ ScopeAllowsS1WithoutJS ∧ NoJSTreeClaimed) ∨ (GO ∧ JSFormalTree_PASS)` | NO-GO；合同 §2 的 B 口径允许 S1 无 JS；`v29/wasm/languages/js/**` 不存在且未声称；无 C/C++ 替代 | PASS（NO-GO 分支） |
| 8 | `NoC_CppSubstitution` | §4.3：C17 是既有正式树，MoonBit 走 MoonBit 工具链；JS/TS 未用 C/C++/WAT/host-side 替代 | PASS |
| 9 | `G5H_AcceptTwice_Exact` | §3.2 共同证据：两轮 accept exit 0，applied 精确、probe 26、cleanup pass；时间戳 `2026-12-28T05:31:39Z` / `05:31:51Z` | PASS |
| 10 | `FrozenSQL_Unchanged` | G6-3 工作区未改冻结 SQL/control/manifest；`git diff --check` exit 0 | PASS |
| 11 | `AdditiveMigrationOnly` | G6-3 未新增 migration；`g5h` 仍精确 `1,2,3,4,5,7..25` | PASS |
| 12 | `NoProductionActivation` | 无 production activation 入口或执行；MoonBit live 证据使用 disposable scratch PostgreSQL | PASS |

结论：12/12 满足 → **G6-3 stage gate = PASS（2026-12-28）**。该结论关闭 D-G6-04/D-G6-05/D-G6-06（见 ledger R-04/R-05/R-06），但不关闭 D-G6-01/D-G6-07/D-G6-09，不产生 G6-S1/G6 PASS，也不解除 G6-4 的 DEFERRED 状态（G6-3 时点）。 revision 2 的 requalification 不改变 12 项逐项结果，追加 `G6_3_PASS_R2` 证据见 §10。

### 5.3 G6-4 / G6-S1 谓词 checklist（17 项 G6-4 conjunct）

谓词原文见 [deep plan §7.3](../plans/v29-g6-deep-plan-2026-12-28.md)；revision 2 的 disposition-matrix 定义见 [§11](../plans/v29-g6-deep-plan-2026-12-28.md)。`G6_1_PASS ∧ G6_2_PASS ∧ G6_3_PASS`（并已由 `G6-1-R2`/`G6-2-R2`/`G6-3-R2` requalify）已在 §5/§5.1/§5.2 满足；本节只列其余 17 项。

| # | 谓词项 | 证据指针 | 结果 |
|---|---|---|---|
| 1 | `G6LiveMatrix_PASS(C17, Rust, MoonBit)` | E-G6-4-MATRIX / PROBES / NEGATIVE；§4.4：三语言 × 6 case 类（`ok`/`invalid_input`/`refused`/`unknown`/`trap`/`denied`）加 legacy opt-in off 与 duplicate/replay，456 checks | **PASS**：formal probe ops 补齐 revision-1 gap；每 case 的 response/ABI、Host 分类、effect/terminal 与计数断言均满足 deep plan §11.1 |
| 2 | `GuestEnvelopeV1_AllS1Languages_PASS` | E-G6-2-TREES / E-G6-3-MOONBIT / E-G6-4-MATRIX；三树 envelope-v1 request/response，静态 golden 9 / guest-negative 4 每树 | PASS |
| 3 | `G6GuestDispositionMatrix_PASS` | §4.4：`ok`、`invalid_input`、`unsupported_operation`、`g6.unknown`、`g6.trap`、`g6.denied` 均为正式 tree live case；`timeout`/`crash` 是 R2 回归行，不在 §11.1 required inventory | **PASS**：三 guests × required dispositions 均有 matching formal-tree evidence；未把 fixture lane 当作替代 |
| 4 | `RuntimeWorker_OptInOnly_PASS` | E-G6-4-ONCE：`RuntimeWorker(harness_opt_in=True)` 是唯一成功路径；`harness_opt_in=False` 写 0 Harness 事件 | PASS |
| 5 | `AtMostOnceExecutionPerAttempt` | E-G6-4-ONCE：每 attempt `execute_calls=1`，duplicate/replay 0 新执行 | PASS |
| 6 | `SingleSettlementAuthority` | E-G6-4-ONCE：每 attempt T2 `commits=1`、receipt +1、单 terminal event | PASS |
| 7 | `Duplicate_Replay_Stale_Concurrent_Guarded` | E-G6-4-ONCE + E-G6-4-R2：duplicate/re-drive 0；R2 idempotency/composition/attempts/attempt/teardown 回归 | PASS |
| 8 | `G5H_ProfileExactTwice` | E-G6-4-G5H；§4.7：两轮 `applied` 精确、exit 0 | PASS |
| 9 | `ProbeRejectsNext` | E-G6-4-G5H：probe 26 被拒绝，catalog max 25，无 26 注册 | PASS |
| 10 | `TwoRoundBuildsAllS1Languages` | E-G6-2-BUILD / E-G6-3-PARITY / `test_multilang.py` `two_round=identical`：三树两轮 byte-identical | PASS |
| 11 | `R2CoreRegression_PASS` | E-G6-4-R2 / R2-RUNTIME / R2-SMOKE；§4.6 | PASS |
| 12 | `FrozenSQL_Unchanged` | E-G6-4-G5H / E-G6-4-DOCS：冻结 SQL/control/manifest diff 为空 | PASS |
| 13 | `AdditiveMigrationOnly` | E-G6-4-G5H：未新增 migration；`g5h` 仍 `1,2,3,4,5,7..25` | PASS |
| 14 | `G6DocsComplete` | matrix/ledger/README 已更新到 G6-4 PASS / G6-S1 PASS（B）/ 17-of-17；fresh review-r2 文档已落地并链接 | **PASS** |
| 15 | `IndependentReview_ACCEPT` | revision-2 [v29-g6-final-review-r2.md](v29-g6-final-review-r2.md) sha256 `938a298b…`，verdict **ACCEPT**；revision-1 `0351033c…` REJECT 只作历史 | **PASS** |
| 16 | `NoProductionActivation` | 无 production activation 入口或执行；live 证据使用 disposable scratch PostgreSQL | PASS |
| 17 | `G6ScopeResolution_PASS` | 合同 §2 + §6 与 [scope decision](v29-g6-scope-decision-2026-12-28.md)：用户选择 B（C17+Rust+MoonBit）、JS/TS NO-GO、无 JS 树、文档写明原始 A 未满足、D-G6-01 RESOLVED | PASS |

结论：**17 PASS / 0 PENDING** → **17/17**，因此 **G6-4 = PASS（revision-2 / G6-S1，2026-12-28）**、**G6-S1 = PASS under recorded B scope（C17+Rust+MoonBit）**。`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 由 formal probe ops 满足；`G6DocsComplete` 由三份文档的最终状态与 review-r2 文档满足；`IndependentReview_ACCEPT` 由 review-r2 的 ACCEPT 满足；`G6ScopeResolution_PASS` 在用户选择的 B 口径下 PASS（D-G6-01 已由用户选择 B 关闭，原始 A 未满足）。历史读法：revision-1 review 后为 **14 PASS / 3 NOT MET**（`G6LiveMatrix_PASS`、`G6GuestDispositionMatrix_PASS`、`IndependentReview_ACCEPT`），review 前与 ACCEPT 前为 15/17；两者都只是历史，不再代表当前状态。本结论仍不声明无标签的 G6 总体 PASS、原始 A 满足或“全部仓库测试 green”。

---

## 6. 不声明（not claimed）

| 既有结论 | 它实际覆盖什么 | 为什么不能单独改写为原始 A 满足或无标签 G6 总体 PASS |
|---|---|---|
| **G6-1 entry gate PASS**（本文件 §2.1） | G6-1 入口谓词的 11 项机器/文档复核，在 B 口径下 | 只闭合入口；截至 G6-1 闭合时没有 C17/Rust 正式树、没有 MoonBit envelope guest、没有 JS/TS verdict、没有 G6 live 矩阵；原始 A 最小集未满足 |
| **G6-2 stage gate PASS**（本文件 §3.1） | G6-2 的 14 项谓词：C17/Rust 正式树、两轮 clean build、envelope 正负例、跨语言 parity、`RuntimeWorker` opt-in live | 只是 G6-2 stage gate；没有 MoonBit envelope guest、没有 JS/TS verdict、没有 G6 live 全矩阵、没有 `G6ScopeResolution`；不是 G6-S1 / G6 PASS |
| **G6-3 stage gate PASS**（本文件 §3.2） | G6-3 的 12 项谓词：MoonBit envelope guest、opt-in live、H5b/H5c 保留、三语言 parity、JS verdict、冻结面；revision 2 追加 MoonBit formal probe 实现 | 只是 G6-3 stage gate；revision 1 的 G6-4 review 为 REJECT、G6-4 为 BLOCKED，revision 2 已把 G6-4 推进到 PASS（review-r2 ACCEPT）；JS/TS 为 NO-GO 且无 JS 树；本行仍不是无标签的 G6 总体 PASS |
| **R2 PASS**（`2c565132`） | G5H-R2 范围内的 runtime/route/故障回归；F01–F18、T1/T2、单 settlement | R2 未验证 envelope-v1 正式 guest、未建立 C17/Rust/MoonBit 正式树、未处理 G6-1 的 parser-v2/packaging/vectors |
| **G5H GO / G6-1-02..05 完成** | G5H 阶段自身完成；G6-1 的入口阻塞（parser-v2、packaging staging、vectors、文档/gate）已闭合 | 入口闭合不是语言实现：`g5h` 的 guest 仍是 fixture/raw preflight |
| **H5b GO（S1 重新准入建议）/ H5c 落地报告（待验收）** | H5b 的 GO 是 S1 重新准入建议；H5c 语言目录落地、`build.sh` 退出 0、两轮 digest 一致，报告标注待验收 | H5c 原始 guest 仍是 `preflight-step-v1` 的 `input` 直接拼接 `":g6"`，不是 envelope-v1 guest；G6-3 只在隔离 `harness/**` 树新增 envelope 模式（§4.3），不改写 H5c 原始树，也不把 H5c 报告升级为 G6 live 证据 |
| **旧 preflight GO**（C17/Rust/vectors/packaging） | 方法可行性、构建配方、尺寸/边界数据、packaging 差异分析 | 证据基于旧引擎（部分 44.0.0）/raw step/旧 G5 profile；不是 52.0.1 + envelope-v1 + `g5h` + RuntimeWorker opt-in 的 G6 live 结果 |
| **fixture gate 246** | `harness_dispatch` 静态资产/边界检查（8 lane、digest、拒绝路径） | 8 lane 是固定响应 test fixtures，guest 忽略 `call.input`；不解析真实 Harness request，不能证明 envelope guest。G6-2/G6-3 的 envelope/live 证据来自正式 C17/Rust/MoonBit 树，fixture 仍未进入 G6 证据列 |
| **C17/Rust/MoonBit 离线 probe（wasmtime 51.0.0）** | 三树 golden 9 / guest-negative 4 的字节正确性与构建可复现性 | wasmtime 51.0.0 是离线 probe，**不是** G5 live 引擎 52.0.1；它不替代 E-G6-2-LIVE/E-G6-3-PARITY 的 `RuntimeWorker`/T1/T2 证据 |
| **G6-4 机器证据（live 456 / 回归 / docs / probes）**（本文件 §3.3、§4） | G6-4 的三语言 live 矩阵（含 3 个 formal probe ops）、negative 断言、R2/G5 47 条命令回归、`g5h` 两轮、`test_contracts` 转绿与 docs 收尾 | 这些证据本身可复现，且 `G6LiveMatrix_PASS`/`G6GuestDispositionMatrix_PASS` 已满足，且 revision-2 fresh independent review 已 **ACCEPT**（§5.3 = **17/17**，G6-4 = PASS under B） |
| **独立 review REJECT → ACCEPT** | 无 | revision-1 review `docs/reviews/v29-g6-final-review.md` 的 verdict 是 REJECT（sha256 `0351033c…`），只作历史；revision-2 fresh review [review-r2](v29-g6-final-review-r2.md)（sha256 `938a298b…`）verdict **ACCEPT**（current）。review prose 不能替代机器谓词，二者在本文件中同时登记；B 口径下的 G6-S1 PASS 以 17/17 与 review ACCEPT 为前提 |
| **`test_contracts.py` exit 0** | D-G6-09 关闭：400 schema cases、static preflight、migration accept | 只覆盖该 gate；没有全仓 aggregate 运行记录，不声明“全部仓库测试 green” |
| **正式 G6 tree live `unknown`/`trap`/`denied`** | contract §4.6.1 + `probes.json` + E-G6-4-PROBES：三语言均执行 `g6.unknown`/`g6.trap`/`g6.denied` 并取得要求的 ABI/Host/effect/terminal 结果 | 这三类已是 formal-tree live 证据；但 `timeout`/`crash` 仍不在 §11.1 required inventory、只作 R2 回归，；17/17 与 G6-S1 PASS（B）由 review-r2 ACCEPT 结清，本行只界定 formal-tree 覆盖范围 |

| **fresh independent review ACCEPT**（revision 2） | revision-2 [v29-g6-final-review-r2.md](v29-g6-final-review-r2.md) sha256 `938a298b…`，verdict **ACCEPT**；17 项 = 17 PASS | 该 ACCEPT 结清 `IndependentReview_ACCEPT` 与 `G6DocsComplete`，使 G6-4 = PASS、G6-S1 = PASS（B）；它不覆盖原始 A、无标签 G6 总体 PASS 或全仓 green |
补充：本表不否定上述结论在其自身范围内的有效性；它只否定把它们直接改写为原始 A 满足或无标签的 G6 总体 PASS。B 口径下的 G6-S1 PASS 由 §5.3 的 17/17 与 review-r2 的 ACCEPT 单独支撑，不由本表任何单行推出。

---

## 7. 阻塞风险

| # | 风险 | 证据 | 对 G6 的影响 | 当前状态 |
|---|---|---|---|---|
| 1 | ~~parser-v2 未关闭：resolver 0.263 代 vs engine 内部 0.264 代~~ | E-G6-1-PARSER；`da4ca258`；`runtime_manifest.json:28` | ~~混合代际证据只能标候选；G6-1 不能 PASS~~ | `RESOLVED (G6-1-02, da4ca258)` |
| 2 | ~~packaging staging 未闭合：clean-clone 缺 supported “pinned SQL/control + fresh library” 路径~~ | E-G6-1-PACKAGING；`d7061ed9`；`test_g5_packaging_staging.py` 56 | ~~clean-clone 安装/重放可能失败~~ | `RESOLVED (G6-1-03, d7061ed9)` |
| 3 | **JS/TS 无正式语言树（verdict NO-GO，B 口径允许）** | E-G6-3-JS-VERDICT：[verdict](v29-g6-js-ts-verdict.md) sha256 `4ed27198…`；`v29/wasm/languages/js/` 未创建；[audit §4.1](v29-g6-baseline-audit.md) 的 “仅 moonbit/” 描述只对 G6-1 基线成立 | B 口径下 JS 不阻塞 G6-3；原始 A 口径仍因此不可 PASS；不得创建假 JS 树 | `VERDICT RECORDED（NO-GO，G6-3；A 口径未满足，用户选择 B，D-G6-01 RESOLVED）` |
| 4 | ~~MoonBit 现有树是 raw preflight：`guest/impl/impl.mbt` 将 `input` 直接拼接 `":g6"` 后返回~~ | G6-3 在隔离 `harness/**` 新增 envelope-v1 guest；H5c 原始 13 文件逐字节未变（§4.3）；MoonBit golden 9 / guest-negative 4 与 live parity 通过 | ~~MoonBit 不能直接作为 envelope guest~~；G6-3 已新增模式且保留 H5c 字节 | `RESOLVED (G6-3)` |
| 5 | ~~fixtures 固定响应：8 lane 忽略输入，不解析 envelope~~ | `v29/tests/fixtures/harness_dispatch/README.md` §1；`manifest.json` business_output；G6-3 三语言正式树均消费 `call.input` 并取得 live parity（E-G6-3-PARITY） | ~~fixture 只证明 Host/G5 路径~~；fixture 继续只作 R1/R2 回归，不得上调为 G6 证据 | `RESOLVED (G6-3)`（fixture 仍不升级为证据） |
| 6 | **JS/TS S1 NO-GO**：component 973,588 B（14.856×）、envelope 1,298,753 B（1.239×）、6/6 两轮构建不一致 | [JS preflight](v29-g6-preflight-js-report.md)；[preflight summary](v29-g6-preflight-summary.md)；[audit §6](v29-g6-baseline-audit.md)；[verdict](v29-g6-js-ts-verdict.md) | 原始 A 口径直接不可 PASS；B 口径必须标 G6-S1 并写明原最小集未满足；不得用 C/C++ 替代；C17/Rust/MoonBit 的 G6-2/G6-3 PASS 不改变 JS 结论 | `VERDICT RECORDED（NO-GO，G6-3）` |
| 7 | **文档漂移**：R2 conformance 第 51 行仍写 “no R2 PASS”；G5H matrix 仍写 S1=C17+Rust、MoonBit NO-GO；engine policy 仍称 parser-v2 为 migration 17 | `docs/reviews/v29-g5h-r2-conformance.md:51`；`docs/reviews/v29-g5h-conformance-matrix.md:12,811`；`docs/designs/v29-engine-version-policy-2026-12-27.md:26,171` | 直接引用旧行会误报 R2/G6 结论；只能追加更正，不能改写历史 | `RESOLVED (G6-4, D-G6-07；R-07 追加更正表；旧文件未改)` |
| 8 | **A/B scope 冲突**：原始 C17+Rust+JS/TS vs 当前 S1 C17+Rust+MoonBit | [主设计 §6.5/§13/§16](../designs/v29-multilang-cordis-agent-2026-12-09.md)；[HC §13.2](../designs/v29-cordis-harness-contract-2026-12-26.md)；[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md)；[scope decision](v29-g6-scope-decision-2026-12-28.md) | 决定 G6 PASS 的标签与可行性；A 口径下 JS/TS NO-GO 使 G6 NO-GO/BLOCKED | `RESOLVED`（R-10；2026-12-28 用户明确选择 B；A 未满足） |
| 9 | ~~**`test_contracts.py` 静态 preflight 红灯（pre-existing）**~~ | E-G6-4-CONTRACTS / §4.8：`v29/migrations.py` 允许 `v29/tests/_crash_child.py`；`test_contracts.py` exit 0、`static_preflight=pass`、`migration_accept=pass_green exit_code=0`；文档整合时 `_check_static()` 复跑 `single_loader_hits=2` | ~~阻断“全部仓库测试 green”~~；仍不把该 gate 扩大为全仓 aggregate 结论 | `RESOLVED (G6-4, D-G6-09；R-09)` |
| 10 | **direct `execute_step` 误用为 gate 路径** | E-G6-2-LIVE：gate 证据由真实 `RuntimeWorker(harness_opt_in=True)` + `HarnessGateway` + T1/T2 产生；每次 attempt 的 `execute_step` 是 G5 内部执行计数，不是测试入口 | 若用直接 `execute_step` 调用替代 worker 路径，会绕过 opt-in、T1/T2 与 settlement 语义，不能作为 G6-2/G6-3/G6-4 证据 | `OPEN`（G6-2/G6-3 未发生；G6-4 须保持同一纪律） |
| 11 | ~~**G6-4 独立 review 为 REJECT（revision 1）**~~ | E-G6-4-REVIEW；[final review](v29-g6-final-review.md) sha256 `0351033c…`；revision-1 17 项 = 14 PASS / 3 NOT MET | ~~阻断 G6-4 stage gate PASS、G6-S1 PASS 与 G6 PASS~~；revision 2 按用户指令重开 G6-1 测试语义并补齐 formal probes，revision-1 verdict 只作历史 | `RESOLVED (revision 2；review-r2 ACCEPT；revision-1 REJECT 保留为历史)` |
| 12 | ~~**formal-tree live `unknown` 与 formal-tree trap/denied ABI 缺失（gap 1）**~~ | revision 2：contract §4.6.1 + `probes.json` 定义 deterministic probe ops；三棵正式树实现并在 live gate 执行（E-G6-4-PROBES，456 checks）；`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` 现为 PASS | ~~`G6LiveMatrix_PASS` 与 `G6GuestDispositionMatrix_PASS` NOT MET~~；修复方式为用户指令下重开 G6-1 contract/vectors（§10） | `RESOLVED (revision 2)` |
| 13 | ~~**fresh independent review 尚未创建/未 ACCEPT**~~ | E-G6-4-REVIEW；[v29-g6-final-review-r2.md](v29-g6-final-review-r2.md) sha256 `938a298b…`，verdict **ACCEPT**；§5.3 第 14/15 项 PASS | ~~阻断 G6-4 stage gate PASS、G6-S1 PASS 与 G6 PASS~~；review-r2 独立写入该 verdict 后结清，G6-4 = PASS、G6-S1 = PASS under B | `RESOLVED (revision 2 review-r2 ACCEPT)` |

---

## 8. 变更记录

| 日期 | 变更 | 作者/阶段 |
|---|---|---|
| 2026-12-28 | 创建 G6 conformance matrix 骨架；G6-1-01 文档冻结；document-only static gate 46/46 verified；无 stage PASS | G6-1-01 |
| 2026-12-28 | G6-1-05 复核：G6-1-01..05 全部完成/验证；记录 G6-1 entry gate **PASS（entry closure）**；E-G6-1-ACCEPT-A/B、PARSER、PACKAGING、VECTORS 标 VERIFIED；新增 E-G6-1-GATE 与 §4.1 回归清单；新增 §5 谓词 checklist；风险 1/2 标 RESOLVED；新增 D-G6-09 对应的 `test_contracts` 残留；G6-2/3/4 保持 DEFERRED | G6-1-05 |
| 2026-12-28 | G6-2：C17/Rust 正式树与 envelope-v1 guest 落地；两轮 clean build byte-identical；`test_multilang.py` 1870 checks、`test_multilang_live.py` 127 checks 均 exit 0；`g5h` 两轮 accept exact；记录 **G6-2 stage gate PASS（2026-12-28）**，谓词 14/14（§5.1）；新增 §3.1 结论、E-G6-2-TREES/BUILD/LIVE、§4.2 digest 表与风险 10；风险 3 改为 C17/Rust 已建/JS 仍 OPEN；G6-3/G6-4 保持 DEFERRED | G6-2 |
| 2026-12-28 | G6-3：MoonBit `harness/**` envelope guest 与 `build_harness.sh` 落地，H5c 13 文件逐字节保留；JS/TS verdict 记录为 S1 **NO-GO**（无 JS 树）；三语言两轮 build 与 live parity；`test_multilang.py` 1957 checks、`test_multilang_live.py` 3 languages / 191 checks 均 exit 0；`g5h` 两轮 accept exact；记录 **G6-3 stage gate PASS（2026-12-28）**，谓词 12/12（§5.2）；新增 §3.2 结论、E-G6-3-MOONBIT/JS-VERDICT/PARITY、§4.3 MoonBit/H5c/JS 证据；风险 3/6 改为 verdict recorded、风险 4/5 标 RESOLVED；G6-4 保持 DEFERRED | G6-3 |
| 2026-12-28 | G6-4：三语言 live 矩阵 257 checks、R2/G5 回归、`g5h` 两轮 accept、`test_contracts.py` 转绿（D-G6-09）、docs 更正（D-G6-07）；G6-4 记为 `CANDIDATE`（证据完整；独立 review 待定），§5.3 谓词 15/17；新增 G6-S1 总体行但保持 `PENDING（独立 review）`；D-G6-01 保持 OPEN | G6-4（pre-review，historical） |
| 2026-12-28 | **post-review**：独立 review 判定 **REJECT**（`0351033c…`）；17 项 G6-4 conjunct 更正为 **14 PASS / 3 NOT MET**（`G6LiveMatrix_PASS`、`G6GuestDispositionMatrix_PASS`、`IndependentReview_ACCEPT`）；补 `invalid_input`/`unsupported_operation` 的 `settlement=withheld`/`driver_decision=continue` 断言后 live 269（review 时点 257）；G6-4 改记 `BLOCKED（独立 review REJECT）`，G6-S1 非 PASS；§5.3/§6/§7/§9 同步；D-G6-01 仍 OPEN，D-G6-07/09 保持 RESOLVED；工作区未提交 | G6-4 post-review |
| 2026-12-28 | **revision 2（用户指令下的 Oracle 修复）**：重开 G6-1 测试语义，contract 追加 §4.6.1、deep plan 追加 §11；新增 `probes.json`（`95a6fbc4…`，3 probe cases）并更新 `manifest.json`/`build.py`；C17/Rust/MoonBit 正式树实现 `g6.unknown`/`g6.trap`/`g6.denied`；`test_multilang.py` 50 cases / 2108 checks、`test_multilang_live.py` 3 languages / 456 checks；三树新 digest（declared 12,498 / 10,057 / 26,532 B）；`g5h` 两轮 `10:05:33Z`/`10:05:44Z`；R2/G5 47 条命令与 smoke 11 变体 exit 0；**G6-1-R2/G6-2-R2/G6-3-R2 PASS**；G6-4 改记 `CANDIDATE-R2`，17 项 = **15 PASS / 2 PENDING**；D-G6-01 仍 OPEN，D-G6-07/09 保持 RESOLVED | revision 2 |
| 2026-12-28 | **revision-2 fresh review ACCEPT + 最终状态机械更新**：[review-r2](v29-g6-final-review-r2.md)（sha256 `938a298b…`）判定 **ACCEPT**，接受 G6-4 与 B 口径下的 G6-S1；17 项 = **17 PASS**；G6-4 改记 `PASS（revision-2 / G6-S1，2026-12-28）`，G6-S1 记 `PASS under recorded B scope`（原始 A 未满足、D-G6-01 OPEN）；修正回归算式为 47 = 28 + 8 + 11、wasmtime 措辞改为 PATH-resolved（51.0.0 offline probe），登记 probe replay 与无 response document 边界；D-G6-01 当时仍 OPEN，D-G6-07/09 保持 RESOLVED；review 时点未 commit、未 push（随后 commit `04e1d6b9`） | revision 2 final |
| 2026-12-28 | **G6-4 commit + 用户 B scope + 文档状态修正**：G6-4/revision-2 实现与证据 commit `04e1d6b905deaa4a2a687ea063e158883a3388b9`；用户明确选择 B 口径，D-G6-01 于 R-10 关闭（9 RESOLVED / 0 OPEN）；matrix/ledger/README 的 uncommitted/unpushed 残留改为已提交状态；原始 A 仍未满足 | user scope decision / docs |

## 9. revision-1 独立 review 后的历史状态（post-review，2026-12-28）

本节是 revision-1 review 之后的历史状态记录，**不再代表当前状态**；当前权威状态见 §10。§1–§8 中标为 pre-review/historical 的 `CANDIDATE`/15/17 与本节 14/3/BLOCKED 叙述都只保留为历史。

| 项 | 结果 |
|---|---|
| 独立 review | [v29-g6-final-review.md](v29-g6-final-review.md)，sha256 `0351033c7f203c454e1e0948a32d187000ff7736e571f5793440e577b8d2a0a7`，verdict **REJECT**。review 文件是 reviewer 的唯一写入，保持历史 REJECT；本 matrix/ledger/README 不改写它。 |
| gap 1（blocking，remains） | deep plan §7.2 要求正式树 live `unknown` 与正式树自身 trap/denied ABI 结果；candidate 的正式树只覆盖 `ok`/`error`/`refused`，`unknown`/`trap`/`denied`/`timeout`/`crash` 只在 R2 fixture 回归。frozen G6-1 contract §4.6 只定义 valid dispatch / `invalid_input` / `unsupported_operation`，没有 deterministic `unknown` 或 trap/denied trigger；G6-4 无权修改冻结 contract/vectors。fixture lane 按 §7.2 不替代正式树 live 证据。因此 `G6LiveMatrix_PASS`、`G6GuestDispositionMatrix_PASS` 与 `IndependentReview_ACCEPT` 均为 NOT MET。 |
| gap 1 所需决策（scope/plan-owner） | 二选一：**(1) reopen G6-1**——在 contract/vectors 中加入 deterministic `unknown` 与 trap/denied trigger，重跑受影响的 G6-1/G6-2/G6-3/G6-4 gates 并记录新 digest/count；**(2) amend plan**——由 plan owner 修改 deep plan §7.2/§7.3，把 `G6GuestDispositionMatrix_PASS` 定义为三个 frozen-trigger disposition + Host-only `unknown`/trap/denied 的 fixture-lane 覆盖，再按修订谓词重新 review。在决策与修复完成前，G6-4 保持 **BLOCKED**。revision 2 实际选择了路径 (1) 并保留 §7.2 要求（§10）。 |
| gap 2（review-time，已修） | reviewer 指出 `invalid_input` 与 `unsupported_operation` formal case 缺 worker trail 的 `settlement == "withheld"` 与 `driver_decision == "continue"` 断言。post-review 已在两例各加两条断言（三语言共 +12 checks）；`test_multilang_live.py` exit 0，`languages=3; checks=269`（review 时点 257）。运行记录 `v29/.scratch/g6-live/run-20261228T063349Z-58390`（私有 scratch，未跟踪、不提交）。该修复只补测试断言，不改变 gap 1。 |
| gap 3（bookkeeping，已更正） | review 前 matrix 记 `15/17 PASS、2 PENDING`，把 `G6GuestDispositionMatrix_PASS` 按“范围内”记为 PASS，并把 `G6DocsComplete` 的 final-review 子项记为 PENDING。review 按 plan 原文更正为 **14 PASS / 3 NOT MET**；`G6DocsComplete` 现为 **PASS**（final-review 文档已落地），`G6ScopeResolution_PASS` 为 **PASS under B**（D-G6-01 仍 OPEN）。 |
| revision-1 gate 状态 | G6-1 entry gate **PASS**；G6-2 stage gate **PASS**；G6-3 stage gate **PASS**；**G6-4 BLOCKED（独立 review REJECT）**；**G6-S1 / G6 NOT PASS**。revision-2 状态见 §10。 |
| 工作区 | review 时点 G6-4 代码/测试与三份文档改动未提交；review 文件未跟踪。后续已提交为 `04e1d6b9`，不再代表当前状态。 |
| 冻结面 / 生产 | 无 production activation；无 frozen SQL/control/manifest 变更；无新 migration；`g5h` 仍 `1–5,7–25`、probe 26。 |
| 偏差 | 当时 D-G6-01 **OPEN**（历史；“B 已记录、A 未满足、用户 A/B 选择未取得”）；D-G6-07、D-G6-09 **保持 RESOLVED**（R-07/R-09）。2026-12-28 用户选择 B 后 D-G6-01 RESOLVED（R-10）。 |
| 不得声明（revision-1 时点） | 不得声明 G6-4 PASS、G6-S1 PASS、G6 PASS、review ACCEPT、“所有 repo 测试 green”、正式树 live `unknown`/trap/denied 已覆盖，或把 fixture lane 当作正式树证据。revision 2 已用 formal probe ops 覆盖 `unknown`/trap/denied（§10），但 fresh review 未 ACCEPT，故不产生 17/17 或 G6-S1 PASS。 |

**§9 结束状态（revision-1 历史）：G6-1 entry gate PASS（G6-1 entry closure，2026-12-28）；G6-2 stage gate PASS（2026-12-28，14/14）；G6-3 stage gate PASS（2026-12-28，12/12）；G6-4 BLOCKED（独立 review REJECT，sha256 `0351033c…`；14/17）；G6-S1 / G6 NOT PASS；D-G6-01 OPEN；D-G6-07/09 RESOLVED。该段只描述 revision 1；revision 2 状态见 §10。**



## 10. Revision 2（2026-12-28，用户指令下的 Oracle 修复）

本节是 revision-2 的权威状态记录；§1–§9 中 revision-1 的 `BLOCKED`、14/17 与 review REJECT 保留为历史，当前状态以本节为准。

### 10.1 重开 G6-1 与法源

| 项 | 内容 |
|---|---|
| 触发 | revision-1 独立 review 判定 REJECT，blocking gap 1 = deep plan §7.2 要求 formal-tree live `unknown` 与 formal-tree trap/denied ABI，而 revision-1 candidate 只有 `ok`/`error`/`refused`，frozen contract §4.6 无 deterministic trigger |
| 用户决策 | 用户指令：**重开 G6-1、保留 §7.2 要求、实现 formal probes**；不采用“修订 §7.2/§7.3 降低要求”的路径 |
| 法源 | [contract §4.6.1](../designs/v29-g6-guest-contract-2026-12-28.md)（test-semantics probe ops）与 [deep plan §11](../plans/v29-g6-deep-plan-2026-12-28.md)（ownership、`G6GuestDispositionMatrix_PASS` 八项合取、R2 requalification 公式） |
| 边界 | 不改变 canonical envelope 编码、G5 ceilings、冻结 SQL、production 语义；probe ops 是 **test-semantics only**，不是 production handler operations |

### 10.2 Vectors

| 文件 | SHA-256 | 状态 |
|---|---|---|
| `golden.json` | `1346d86b1526aaf72df3c6ed87dd3a7eb972bcd34c6ad942074ea454229469b8` | revision 1 未变 |
| `abi-negative.json` | `f49a971bf3bdc8fe99b21acef57a23ac9e05763cfc3724116c1da68f90f5c622` | revision 1 未变 |
| `probes.json` | `95a6fbc416d5b42081f00bd1949d3d56088d9058300807ff7e6b99154e50637a` | revision 2 新增；`PROBE-GUEST-UNKNOWN-01`（`g6.unknown`）、`PROBE-GUEST-TRAP-01`（`g6.trap`）、`PROBE-GUEST-DENIED-01`（`g6.denied`），`defined_not_live` |
| `manifest.json` | `6f0b6c299f145b7548db22a16fcc5d86420688ebb85c49cff94340cd3697a67e` | revision 2；`contract_revision=2`、`counts.probes.cases=3`、`total_vectors=50` |
| `build.py` | `e3746ddd9ca69df2c6a7228724cba5d9250059bd7dbd3a1cc8d891f36bbc2bf1` | revision 2 |

`probes.json` 只定义 test-semantics 期望；原始 golden 的 `DISP-UNKNOWN-01`（`baseline_producible=false`）保留为 revision-1 历史，不因 revision 2 改写。

`probes.json.baseline` 与 `manifest.json.baseline` 是 **revision-1 corpus baseline**（`g5h` `1–5,7–24`、probe 25）；revision-2 的 current profile 记在 `revision2_baseline`（`g5h` `1–5,7–25`、probe 26）。不要把 `baseline` 当作 revision-2 的 profile 坐标。

### 10.3 三棵正式树（current digest / size）

| 语言 | core | component | declared |
|---|---|---|---|
| C17 | `b08fcbd8…` 11,971 B | `677523fb…` 12,241 B | `2e519f29…` 12,498 B |
| Rust | `82d116e5…` 9,503 B | `cce07c2a…` 9,800 B | `2e476d43…` 10,057 B |
| MoonBit | `f4e87060…` 25,967 B | `47a50b01…` 26,275 B | `9315856a…` 26,532 B |

完整哈希见 §4.2/§4.3。两轮 clean build byte-identical；H5c 13 文件逐字节未变；MoonBit H5b markers 保留。revision-1 的 declared 值（C17 11,453 B、Rust 9,131 B、MoonBit 25,776 B）是历史。

### 10.4 Gates

| Gate | 结果 |
|---|---|
| 静态 | `uv run --frozen python v29/tests/test_multilang.py` exit 0：`cases=50; golden=9; dispositions=4; abi_negative=34; probes=3; negative_layers=7; not_live=15; checks=2108; two_round=identical`；每树 golden 9 / guest-negative 4 / probes 3 |
| Live | `uv run --frozen python v29/tests/test_multilang_live.py` exit 0：`languages=3; checks=456`；normal `8633c226…`（78 B）、failure `b67bf277…`、refused `e431e7d7…`、unknown `64408145…`（103 B）；trap/denied 无 response document；每 probe attempt 恰 1 次 `execute_step`、1 receipt、1 T2 commit；运行 `v29/.scratch/g6-live/run-20261228T100249Z-57806`（私有 scratch，未提交） |
| `g5h` | 两轮 exit 0，`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`、`probe=26`、`cleanup=pass`；`2026-12-28T10:05:33Z` / `10:05:44Z` |
| `test_contracts` | exit 0；`static_preflight=pass`；`migration_accept=pass_green exit_code=0 vectors_pass=5`；D-G6-09 保持 RESOLVED |
| R2 / G5 | 47 条命令全部 exit 0（28 R2 core/stage harness + 8 R2 runtime + 11 G5）；smoke 11 变体 exit 0 |
| 冻结面 / 生产 | 无 production activation；无 frozen SQL/control/manifest 变更；无新 migration；profile `1–5,7–25`、probe 26；Wasmtime 52.0.1 |

### 10.5 Requalification

| 项 | 证据 | 结果 |
|---|---|---|
| G6-1-R2 | contract §4.6.1 + `probes.json` 定义 + `test_multilang.py` 2108 checks + 两轮生成/验证；原始 G6-1 证据保留 | **PASS** |
| G6-2-R2 | C17/Rust formal probe 实现 + current builds/static/live（declared 12,498 B / 10,057 B） | **PASS** |
| G6-3-R2 | MoonBit formal probe 实现 + H5c 13 文件保留 + JS/TS verdict 不变（declared 26,532 B） | **PASS** |
| G6-4-R2 | 17 项 G6-4 谓词：17 PASS（`G6DocsComplete` 与 `IndependentReview_ACCEPT` 由 review-r2 ACCEPT 结清） | **PASS** |

### 10.6 当前状态与不得声明

| 项 | 结果 |
|---|---|
| G6-1 / G6-2 / G6-3 | **PASS** + **R2 requalified** |
| G6-4 | **`PASS（revision-2 / G6-S1，2026-12-28）`**；17 PASS / 0 PENDING |
| G6-S1 | **PASS under recorded B scope（C17+Rust+MoonBit）**；17/17；原始 A（C17+Rust+JS/TS）**未满足**；D-G6-01 RESOLVED（R-10，用户明确选择 B） |
| 独立 review | revision-2 [v29-g6-final-review-r2.md](v29-g6-final-review-r2.md)（sha256 `938a298b…`）**ACCEPT**（current）；revision-1 REJECT（`0351033c…`，历史） |
| 偏差 | D-G6-01 **RESOLVED**（R-10，用户选择 B；原始 A 未满足）；D-G6-07、D-G6-09 **RESOLVED**；台账 **9 RESOLVED / 0 OPEN** |
| Scope | B = C17 + Rust + MoonBit；原始 A（C17 + Rust + JS/TS）**未满足**；JS/TS S1 **NO-GO**，S3 **INCONCLUSIVE**；无 JS 树、无 C/C++ 替代、**无 Wasmtime 52 JS 证据** |
| 不得声明 | 原始 A（C17+Rust+JS/TS）满足 / 无标签的 G6 总体 PASS / JS/TS GO 或 JS 树 / Wasmtime 52 JS 证据 / “所有 repo 测试 green” / 正式树 live `timeout`/`crash` 覆盖 / 把 fixture lane 当正式树证据 / 全仓 aggregate green；D-G6-01 RESOLVED（R-10，用户选择 B），不等于原始 A 满足 |
| 工作区 / 提交 | revision-2 改动与三份文档已提交为 `04e1d6b9`（G6-4 closeout）；G6-4 最终实现/证据 commit 已推送，工作区无 G6 未提交改动 |

**结束状态（authoritative，revision 2 + 用户 B scope decision，2026-12-28）：G6-1/2/3 PASS 且 R2 requalified（G6-1-R2 / G6-2-R2 / G6-3-R2）；G6-4 = PASS（revision-2 / G6-S1，2026-12-28），17 项 = 17 PASS；G6-S1 = PASS under recorded B scope（C17+Rust+MoonBit），原始 A（C17+Rust+JS/TS）最小集未满足；static 2108 checks、live 456 checks、probes 3、三树 declared 12,498 / 10,057 / 26,532 B；`g5h` 两轮 exact、probe 26；D-G6-01 RESOLVED（R-10，用户明确选择 B；原始 A 未满足）；D-G6-07/09 RESOLVED（台账 9 RESOLVED / 0 OPEN）；JS/TS S1 NO-GO、S3 INCONCLUSIVE（无 JS 树、无 Wasmtime 52 JS 证据）；review-r2 sha256 `938a298b…` ACCEPT（review 时点 D-G6-01 OPEN），revision-1 review `0351033c…` REJECT 仅历史；无 production activation；无 frozen SQL/control/manifest 变更；无新 migration；G6-4 实现与证据 commit `04e1d6b905deaa4a2a687ea063e158883a3388b9` 已提交并推送。**

## 11. A3 G5/52 requalification pointer（2026-12-28）

**性质：** 追加式指针，不改写 §1–§10 的任何行、分母或 verdict。§4.6 的 47 条 sweep 与 §4.7 的 `g5h` 两轮仍绑定 `04e1d6b9`（revision-2）。本节记录：这些结论在 `5fd13885defa162725f06c2e1886dae2591e70c9` 上能以什么条件引用，以及 A3 实际重跑了什么、没重跑什么。

**本文件 sha256 因本节而改变。** §4 各行中出现的文件哈希（含 `E-G6-1-01-DOC` 的 contract/matrix/ledger 快照）只对应其写出时点，不是本文件的当前值。

### 11.1 可引用条件：代码字节同一

`git diff 04e1d6b9 5fd13885 -- v29/wasm v29/tests v29/migrations.py` **为空**，`5fd13885` 只改文档。因此 §4.6 的 11 项 G5 回归与 §4.7 的 `g5h` 两轮 accept 的**代码条件**在 5fd13885 上成立；但**计数、UUID 与时间戳仍属 `04e1d6b9`**，引用时不得改写为 5fd13885 的实测值。

### 11.2 A3 在 5fd13885 上实际重跑（exit 0）

`test_g5_resolver_pin.py` `122`、`test_g5_expected_contract.py` `20`、`test_g5_cbor_profile.py` `6814`、`test_contracts.py` `cases=400`（`migration_accept=pass_green`）、`accept --profile g5` ×3（`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25 cleanup=pass`）、`test_g5_executor_role_audit.py` ×2 `109`、`test_g5_executor_trust_chain.py` 首轮 `129`、`test_g5_executor_budget.py` `260`、`test_g5_executor_firewall.py` `211`、`test_wasm_executor.py --live`（`211` + `260`）、`test_g5_admission.py --live` `355`、`test_g5_approval.py --live` `74`、`test_g5_role_audit.py --live` `542`、`test_g5_trust_chain_matrix.py --live` `92`、`test_g3_registry_catalog.py` `13`、两个 G0 校验器 pass。

### 11.3 A3 未重跑 / 未取得（不得引用为 5fd13885 实测）

| 项 | 状态 |
|---|---|
| `accept --profile g5h` 两轮 | **A3 未重跑**。当前最后一次仍是 §4.7 的 `04e1d6b9`（`2026-12-28T10:05:33Z` / `10:05:44Z`） |
| `test_g5_executor_registry.py`（§4.6 的 `154 live`） | 首轮 environmental 失败；离线 vendor 恢复后 **A3 实测 `cases=154; live=true` ×2 exit 0 → 双轮**（一次 teardown `Errno 66` 属 macOS `.DS_Store` 竞争，`cases=139` 不作 gate 结果） |
| `test_g5_registry.py`（`130 live`）、`test_g5_packaging_staging.py`（`56 live`） | vendor 恢复后 **A3 实测 `130 live` / `56 live` 均 exit 0** |
| `test_g5_executor_trust_chain.py` 第二轮 | 首轮失败（case 32，`cargo tree` 需被清空的 `addr2line`）；vendor 恢复后 **第二轮 `cases=129` exit 0 → 双轮成立** |
| `test_g5_g3_g4_integration.py`（`cases=238` addendum） | vendor 恢复后 **A3 实测 `cases=254; live=true` ×2 exit 0 → 双轮**（计数已演进） |
| `tools/check_g3_regression.py --through G3-S8 --full` | 先失败（`libc =0.2.186` 缺包）；补齐 188 包 vendor + 仓库外 `TMPDIR` + 临时 `.venv` 后 **exit 0**：`gates=26 cases=1318`、aggregate 19/19、frozen pass |
| `cargo +1.99.1 metadata --locked --offline`（gate 行） | vendor 恢复后 exit 0（cwd `v29/wasm/pgagent_wasm`，JSON `885,472` B） |

### 11.4 与 §4.2/§4.3 的两处口径说明

1. §4.2、§4.3 与 §4.10 中"离线 probe 用 PATH-resolved `wasmtime` CLI 51.0.0，**不是** G5 live 引擎（52.0.1）"的写法**仍然正确**，A3 复核通过：本机 CLI 仍为 `51.0.0`，live 引擎坐标见 `runtime_manifest.json:22-23`。
2. Harness 合同（`docs/designs/v29-cordis-harness-contract-2026-12-26.md` §13.1）的 S1 条目仍写 Wasmtime 44；那是合同文本的时点，不是 G6 的现行引擎坐标。该文件不在 A3 写域，已列入 delivery §9.2 待回写。

### 11.5 离线 vendor 恢复（2026-12-28/29）

协调者新增临时根 `.cargo/config.toml` 指向 `v29/.scratch/offline-cargo/vendor`，使 §11.3 的 5 项 environmental 失败中的 4 项转绿（另含 `cargo metadata`）。补跑条件：`CARGO_HOME=<worktree>/v29/.scratch/offline-cargo/cargo-home`、`CARGO_NET_OFFLINE=true`、`PATH=<uvshim>:$PATH`；临时 config 与 `.venv` 符号链接在运行后已删除，vendor 保留供复核。**G-22 随后转绿（188 包 vendor + 仓库外 `TMPDIR` + 临时 `.venv`），G5/52 侧在 `5fd13885` 上达到限定域 requalified；生产 activation 与 G6/G7 结论不变。**

完整证据见 [`v29-a3-g5-52-requal-delivery-2026-12-28.md`](v29-a3-g5-52-requal-delivery-2026-12-28.md)。
