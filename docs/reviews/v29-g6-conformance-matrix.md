# V29 G6 conformance matrix（2026-12-28）

**状态：** **G6-1 ENTRY GATE PASS（G6-1 entry closure，2026-12-28）**；**G6-2 STAGE GATE PASS（2026-12-28）**。G6-1-05 按 [deep plan §4.3](../plans/v29-g6-deep-plan-2026-12-28.md) 复核 `G6_1_PASS` 的全部 11 项谓词并通过（逐项见 §5）；G6-2 按 [deep plan §5.3](../plans/v29-g6-deep-plan-2026-12-28.md) 复核 `G6_2_PASS` 的全部 14 项谓词并通过（逐项见 §5.1）。上述结论**各自只覆盖本 stage gate**：不是 **G6-S1 PASS**，不是 **G6 PASS**，也不是原始 A 口径（C17+Rust+JS/TS）闭合。**G6-3 / G6-4 仍为 DEFERRED**：G6-2 PASS 使 G6-3 的重新准入条件成立，但本阶段没有启动 G6-3。仓库仍有一处与本谓词无关的 pre-existing 红灯（`test_contracts.py` 静态 preflight，D-G6-09），因此本文件不声明“全部仓库测试 green”。
**G6-2 实际基线：** `3b4b07830414a3081010eca122b67cb9f9236503`（G6-1 entry closure commit，即 G6-2 milestone commit 的 parent）
**G6-1 基线（历史）：** `b1f63b71109324407304b884832416cab2990860`（G6-1 入口时的 `main` / `origin/main`）
**G6-1 已提交代码：** `da4ca258c780f2bb89fdd85eb6a2a46afc8cd639`（G6-1-02 parser-v2）、`d7061ed918caa3c72eaef71440be1e0b51af70d7`（G6-1-03 packaging）
**G6-1-05 工作区（历史）：** 四个 post-commit gate 测试修复 + 本文件、deviation ledger、contract addendum，由 **G6-1-05 doc/test-fix commit（parent `d7061ed9`）** 一并提交
**G6-2 工作区：** C17/Rust 正式树、`v29/tests/test_multilang.py` 增量与 `v29/tests/test_multilang_live.py` 位于工作区，由 **G6-2 milestone commit（parent `3b4b0783`）** 一并提交（该 commit 哈希在写入时尚未生成，本文不引用）。本文件只追加 G6-2 状态、谓词与证据，不改写 G6-1 历史行。
**Scope：** **G6-S1 = C17 + Rust + MoonBit（MoonBit 条件准入）**；JS/TS 走 S3/deferred，**JS/TS S1 verdict = NO-GO**；原始主设计 **C17 + Rust + JS/TS 最小集未满足**。
**G6-1-01 冻结时文档哈希（历史证据，不是当前哈希）：** contract `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`、matrix `92dce5ad06a88eda0e822645a5b019b25ff92ba240458fe1c5d12602b063ced5`、ledger `ea00bbed4afc7321cc2646dcf918e27f790d2bda38288342a08ba9e5d893341b`。G6-1-05 只追加状态与证据，因此三份文件当前哈希已不同；不得用旧哈希校验当前文件，也不得据此声称 G6-1-01 的历史行被改写。
**合同：** [G6 guest contract](../designs/v29-g6-guest-contract-2026-12-28.md)
**计划：** [G6 deep plan §4–§7](../plans/v29-g6-deep-plan-2026-12-28.md)
**审计：** [G6 baseline audit](../reviews/v29-g6-baseline-audit.md)
**Ledger：** [G6 deviation ledger](v29-g6-deviation-ledger.md)

> Gate 纪律（G6-1-05 起，G6-2 扩展）：G6-1 入口行与其 `E-G6-1-*` 证据行可以标 `VERIFIED` / `PASS（G6-1 entry closure）`；G6-2 行与其 §4 的 `E-G6-2-*` 证据行可以标 `VERIFIED` / `PASS（G6-2 stage gate）`。G6-3/G6-4 行与 G6-S1/G6 总体仍不得出现 PASS。任何行只有在该阶段 gate 谓词与机器证据同时满足后才能变更状态；prose、Oracle review、旧 GO/PASS、fixture gate 都不能把行改成 PASS。

---

## 1. 使用规则

1. 状态词限定为：`CONTRACT FROZEN（仅文档）`、`COMPLETE / VERIFIED`、`PASS（G6-1 entry closure）`、`PASS（G6-2 stage gate）`、`PENDING`、`DEFERRED`、`BLOCKED`、`NO-GO`。G6-3/G6-4 行不得出现 PASS；G6-S1 与 G6 总体不得出现 PASS。
2. **G6-1-01 骨架期规则的保留与 stage-gate 例外：** G6-1-01 建立本文件时规定“G6-4 之前不得出现 PASS”，那是 **skeleton 阶段约束**，目的是阻止在没有任何机器证据时预填 PASS。G6-1-05 已完成 `G6_1_PASS` 谓词的全部机器复核，因此本文件按 deep plan §4.3 **显式记录一次 entry-gate 结果**：`G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）`。G6-2 同样已完成 `G6_2_PASS` 谓词的全部机器复核，因此按 deep plan §5.3 **显式记录一次 stage-gate 结果**：`G6-2 stage gate = PASS（2026-12-28）`。这些例外只适用于 G6-1 入口行、G6-2 行与 §4 中列明证据的 `E-G6-1-*` / `E-G6-2-*` 行；G6-3/G6-4 与 G6-S1/G6 总体仍不得出现 PASS。
3. “planned evidence” 只描述将来必须产出的证据，不代表已经执行；实际执行结果统一登记在 §4，未执行的行写 `PENDING`。
4. 语言 × case 的完整矩阵、全语言跨语言 digest、T1/T2 全覆盖计数与失败/unknown 分类由 G6-4 填写；G6-2 的 build/live 证据已登记在 §4/§5.1，但本文件不预填 G6-3/G6-4 数值。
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
| **G6-1-04** | 正式化 `v29/wasm/vectors/**`：envelope-v1 golden/ABI-negative，两轮生成/验证 digest 一致 | `G6Vectors_Locked ∧ TwoRoundGenVerify_Identical` | `e2022c4e`；golden `1346d86b…`；abi-negative `f49a971b…`；manifest `a1093b12…`；`test_multilang.py` 47 cases / golden 9 / dispositions 4 / abi-negative 34 / 1760 checks / `two_round=identical`（G6-1 时点；G6-2 后为 1870） | `COMPLETE / VERIFIED` |
| **G6-1-05** | 完成 G6 文档/gate 骨架（含 `v29/tests/test_multilang.py` 骨架）；补全 matrix/ledger 行 | `G6DocsComplete` 的 G6-1 部分 | G6-1-05 doc/test-fix commit（parent `d7061ed9`）：本文件 + ledger 完整行 + contract addendum；`test_multilang.py` 已随 `e2022c4e` 落地并复核；四个 post-commit gate 测试修复后重跑 129/260/211/109；谓词 §5 全过 | `COMPLETE / VERIFIED` |

### 2.1 G6-1 entry gate 结论

| 项 | 结果 |
|---|---|
| Gate | **PASS（G6-1 entry closure，2026-12-28）** |
| 谓词 | deep plan §4.3 `G6_1_PASS` 全部 11 项，逐项见 §5 |
| 证据 | §4 的 `E-G6-1-01-DOC`、`E-G6-1-ACCEPT-A/B`、`E-G6-1-PARSER`、`E-G6-1-PACKAGING`、`E-G6-1-VECTORS`、`E-G6-1-GATE` |
| 不覆盖 | G6-2/G6-3/G6-4（G6-2 另有 §3.1 的 stage gate 结论）；G6-S1 PASS；G6 PASS；原始 A 口径；production activation |
| 仍 OPEN 的偏差 | D-G6-01（A/B 用户选择未取得）、D-G6-04/05/06/07（G6-2/G6-3 工作项；D-G6-04/05 的 C17/Rust 部分已由 G6-2 推进，行仍 OPEN）、D-G6-09（pre-existing `test_contracts` 静态红灯） |

G6-1 共同证据（G6-1-05 实测）：两轮 `g5h` accept 的 exit 0、精确 `applied`、`probe=26`、`cleanup=pass`；`git status --short`；`git diff --check` exit 0；冻结面 diff 为空；`v29/wasm/languages` diff 为空；无 production activation。

---

## 3. G6-2 / G6-3 / G6-4 行

所有行都必须使用“Required live path”；没有 live 路径的阶段证据不能进入本矩阵的 G6 行。G6-2 的 PASS 只按 §3.1 的 14 项谓词证据边界成立。

| ID | 要求 | Gate 谓词引用 | Resume condition | Required live path | 证据 | 状态 |
|---|---|---|---|---|---|---|
| **G6-2** | 新建 C17/Rust 正式语言树，实现 envelope-v1 request 解析/response；两轮 clean build；跨语言 parity | [deep plan §5.3](../plans/v29-g6-deep-plan-2026-12-28.md) `G6_2_PASS` 14 项 | **已满足**：G6-1 entry gate PASS；本阶段已执行 G6-2 | `RuntimeWorker(harness_opt_in=True)` + T1/T2；`g5h`；真实 PG 18.4；真实 G5；每 attempt 1 次 `execute_step`、receipt +1、无二次 settlement | E-G6-2-TREES / E-G6-2-BUILD / E-G6-2-LIVE；C17 declared 11,453 B（`1b54f4b4…`）、Rust declared 9,131 B（`0c3dbe93…`）；normal response digest `8633c226…`；§5.1 14/14 | `PASS（G6-2 stage gate，2026-12-28）` |
| **G6-3** | MoonBit 正式 envelope guest（保留 H5c 字节）；JS/TS GO/NO-GO/INCONCLUSIVE 正式 verdict | [deep plan §6.3](../plans/v29-g6-deep-plan-2026-12-28.md) | **G6-2 PASS 已满足**；MoonBit H5c 条件仍有效；JS/TS verdict 已记录。**本阶段未启动** | 同 G6-2；MoonBit 额外保留 `cabi_post_step`/patch markers；JS verdict 不能替代 live gate | `PENDING（未启动）` | `DEFERRED` |
| **G6-4** | G6 live 全矩阵、R2 核心回归、scope 结算、docs/review closeout | [deep plan §7.3](../plans/v29-g6-deep-plan-2026-12-28.md) | **G6-3 PASS**；JS/TS verdict ∈ `{GO, NO-GO}` 且与 scope 一致；独立 review ACCEPT | 同 G6-2；三语言全覆盖；`disable opt-in` 零 Harness 事件；duplicate/replay 零执行；direct `execute_step` 不在成功路径 | `PENDING（未启动）` | `DEFERRED` |

### 3.1 G6-2 stage gate 结论

| 项 | 结果 |
|---|---|
| Gate | **PASS（G6-2 stage gate，2026-12-28）** |
| 谓词 | deep plan §5.3 `G6_2_PASS` 全部 14 项，逐项见 §5.1 |
| 证据 | §4 的 `E-G6-2-TREES`、`E-G6-2-BUILD`、`E-G6-2-LIVE`；§4.1 回归清单；§4.2 树/构建 digest |
| 组件 | C17 declared 11,453 B（`1b54f4b4…`）、Rust declared 9,131 B（`0c3dbe93…`）；均 ≤65,536 B、0 imports、1 outer export `step`、frozen `pgagent:fiber-core@1.0.0#fiber` target、0 WASI |
| 静态 gate | `uv run --frozen python v29/tests/test_multilang.py` exit 0：`cases=47; golden=9; dispositions=4; abi_negative=34; negative_layers=7; not_live=15; checks=1870; two_round=identical`；C17 与 Rust 各 golden 9 / guest-negative 4 |
| Live gate | `uv run --frozen python v29/tests/test_multilang_live.py` exit 0：`languages=2; checks=127`；normal N=42 response `8633c226…`（78 B）/ output `84ec1b15…`；failure N=2^53 response `b67bf277…` |
| 不覆盖 | G6-3/G6-4；G6-S1 PASS；G6 PASS；原始 A 口径；JS/TS verdict；production activation |
| 仍 OPEN 的偏差 | D-G6-01、D-G6-04/05/06/07、D-G6-09（D-G6-04/05 的 C17/Rust 部分已完成，整行仍 OPEN） |

G6-2 共同证据（主会话实测）：`g5h` 两轮 accept 均 exit 0，`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`、`probe=26`、`cleanup=pass`，时间戳 `2026-12-28T04:52:32Z` 与 `2026-12-28T04:52:44Z`；冻结 SQL/control/manifest 无变更；无新增 migration；`git diff --check` exit 0；无 production activation。

---

## 4. 机器证据台账

本表只登记实际执行过的命令、exit code、计数与 digest；没有执行的行保持 `PENDING`。G6-1 行所依据的代码状态是 `d7061ed9` + 工作区中的四个 gate 测试修复；G6-2 行所依据的代码状态是 `3b4b0783` + 工作区中的 C17/Rust 正式树与测试。

| Evidence ID | 阶段 | 证据 | 当前状态 |
|---|---|---|---|
| E-G6-1-01-DOC | G6-1-01 | 三份文档 SHA-256；scope/合同章节检查；写域检查 | `VERIFIED (document-only, 历史)`：46 checks / 0 failed；contract `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`；matrix `92dce5ad06a88eda0e822645a5b019b25ff92ba240458fe1c5d12602b063ced5`；ledger `ea00bbed4afc7321cc2646dcf918e27f790d2bda38288342a08ba9e5d893341b`；HEAD `b1f63b71`。G6-1-05 后三份文件哈希已变，本行保留为 G6-1-01 历史证据 |
| E-G6-1-ACCEPT-A/B | G6-1 | `g5h` 两轮 accept：exit code、applied、probe、cleanup | `VERIFIED`：`uv run python -m v29.migrations accept --profile g5h`，两轮 clean scratch exit 0，输出 `g5h_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25 probe=26 cleanup=pass`；时间戳 `2026-12-28T04:06:29Z` 与 `2026-12-28T04:06:45Z` |
| E-G6-1-PARSER | G6-1-02 | resolver/engine 同代表；`wasm-tools` 版本/digest；migration/profile/probe | `VERIFIED (da4ca258)`：resolver manifest binary sha256 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`（build_1 = build_2）；parser coordinate `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`；`wasm-tools` 1.264.0 binary sha256 `57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518`；migration 25 = `0025_wasm_parser_v2`；`MIGRATION_CATALOG` max 25、无 26；`parser_ddl_manifest.json` sha256 `5971d391641f4f444164fcb322fcffabb37fc80589242a939996d6bcf2229a11`；`schema_v4_parser.sql` sha256 `8250b23ee089de58aec1e03f50ee3a1c060ae7301bb5a256feb08219cee047e1`；`test_g5_resolver_pin.py` 122 cases pass，`test_g5_expected_contract.py` 20 cases pass |
| E-G6-1-PACKAGING | G6-1-03 | pinned SQL/control、fresh library、clean-clone install/replay/restart | `VERIFIED (d7061ed9)`：pinned install SQL sha256 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`；pinned control sha256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5`；G6-1-03 实测 fresh library digest `4049d3d7af63cfb684e107a96219e2ba83e0e90752fca466f9fb62f936c0eacb`、source digest `cbd919e4e112b01333733ff00245f32d388a8348a93779f044660bc0269c6dea`；`test_g5_packaging_staging.py` 56 cases live pass；absence-based package staging succeeded；shared `pgembed` prefix `pgagent_wasm*` count 0；applied includes 25；replay `[]`；`extversion=1.0.0`；restart smoke pass |
| E-G6-1-VECTORS | G6-1-04 | vectors SHA-256、case 数、两轮一致、负例层归属 | `VERIFIED (e2022c4e)`：`golden.json` `1346d86b1526aaf72df3c6ed87dd3a7eb972bcd34c6ad942074ea454229469b8`（9 cases）；`abi-negative.json` `f49a971bf3bdc8fe99b21acef57a23ac9e05763cfc3724116c1da68f90f5c622`（34 cases）；`manifest.json` `a1093b1225d05302728de7d20fafb6795bb493a8a80804b233aed34611da638c`；`uv run python v29/tests/test_multilang.py` exit 0：`cases=47; golden=9; dispositions=4; abi_negative=34; negative_layers=7; not_live=15; checks=1760; two_round=identical`（G6-1 时点；G6-2 后为 1870） |
| E-G6-1-GATE | G6-1-05 | docs/gate 谓词、post-commit 测试修复、冻结面/无语言树检查 | `VERIFIED`：谓词 checklist §5 全过；四个 post-commit 测试改为比较 `b1f63b71..HEAD` 与 `HEAD..worktree`，重跑 129/260/211/109；冻结面 `schema.sql`/`schema_v2_executor.sql`/`schema_v3_association_reads.sql`/`pgagent_wasm--1.0.0.sql`/`pgagent_wasm.control`/`ddl_manifest.json`/`executor_ddl_manifest.json` diff 为空；SQL 侧仅 `A v29/wasm/pgagent_wasm/sql/schema_v4_parser.sql`；`v29/wasm/languages` diff 为空；R2/H5 证据未改；`git diff --check` exit 0；回归清单见 §4.1 |
| E-G6-2-TREES | G6-2 | C17/Rust 正式树文件清单与 SHA-256、WIT 一致性、zero import/WASI off、toolchain lock | `VERIFIED`：C17 树 5 文件、Rust 树 6 文件全部存在，逐文件 SHA-256 见 §4.2；`wit/expected.wit` sha256 `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90`，与 G5 合同 WIT 字节一致；0 imports、1 outer export `step`、frozen `fiber` world、0 WASI；toolchain lock 精确：Homebrew clang 23.1.6 `868307cf…`、Rust `1.100.0 (0ef1bc386 2026-11-09)` `574f8ce1…` + cargo 1.100.0 `ad0566b5…` + `wasm32-unknown-unknown`、wasm-tools 1.264.0 `57c89a57…`；离线 probe wasmtime 51.0.0 **不是** G5 live 引擎 |
| E-G6-2-BUILD | G6-2 | C17/Rust 两轮 clean build、component bytes、zero import、声明 surface | `VERIFIED`：两轮独立 clean build 的四个输出全部 byte-identical——C17 core `0e6e4c3173dfeef9d15ab9b136a8574ed44a59ec303f28d109ec853433e929c7` 10,926 B、component `889fafae89e22f86d1268a770c7393cdc213eadcc10a41c54a4f65ac4787c044` 11,196 B、declared `1b54f4b4fb5f7742c697b0ae48465973a0b857439c25215f3240017e125d1b5b` 11,453 B、build.json `cc1d37c5100e37d1a43223c4f5bc94c54d6d1d513667f35ce8bc49a11618fd81`；Rust core `256572c755a72365f429fafd26a1617b816e11f76fff80301eeace6a81b721c5` 8,577 B、component `7f712e2897cabfc2ca0bbbe2c00cc8b148127d01aa9bb070bd9da46b180cbc14` 8,874 B、declared `0c3dbe93fdec39d2adad702527a1961390919a99864898f079b2d7e7da73a91b` 9,131 B、build.json `6da08e40585743f0ab2e4eab30efea7e1df645b946be8cbe66db981fb160cd22`；两树 declared 均 ≤65,536 B；`test_multilang.py` 在测试内各构建两轮并比较四个输出 |
| E-G6-2-LIVE | G6-2 | RuntimeWorker opt-in + T1/T2、execute/receipt/settlement 计数、跨语言 digest | `VERIFIED`：`uv run --frozen python v29/tests/test_multilang_live.py` exit 0，`[passed] v29 g6-2 live; languages=2; checks=127`；真实 disposable PostgreSQL 18.4 + G5 + `g5h` + `RuntimeWorker(harness_opt_in=True)` + T1/T2（prepared/dispatched/settled，event seq 1/2/3），真实 `CordisSqlDriver` claim 与 G5 `execute_step`；normal N=42 每语言 guest response CBOR sha256 `8633c2268759426f1474183aa740f82de33ebe004c1fa2ba1be6056f9a5e6246`（78 B）、output digest `84ec1b1552e858c1c91345e3590e4fe8888ab44c359b099cd0f19097b5b48b23`，C17/Rust 相同且等于 locked N=42 vector；每 normal attempt 恰 1 次 `execute_step`、T2 commit 1、receipt 增量 +1；terminal 后 duplicate replay 新增 0 次 execute/receipt/event，re-drive steps 0；failure N=2^53 guest response sha256 `b67bf2773366081d781c9559c45c360a6961d7b350eefd0d2fce9e6015921569`（frozen `invalid_input`），effect failed、恰 1 次 `execute_step`、T2 commit 1、receipt +1；`harness_opt_in=False` 路径写 0 Harness 事件；未把 direct `execute_step` 用作 gate 证据，T1/T2 路径是真实 `RuntimeWorker`/`HarnessGateway`；`g5h` 精确 `1,2,3,4,5,7..25`，25 applied |
| E-G6-3-MOONBIT | G6-3 | MoonBit envelope guest、H5c 文件未变、两轮 digest、live 计数 | `PENDING` |
| E-G6-3-JS-VERDICT | G6-3 | `docs/reviews/v29-g6-js-ts-verdict.md` 的 verdict/工具链/尺寸/确定性 | `PENDING` |
| E-G6-4-MATRIX | G6-4 | 语言 × case × 状态全矩阵；R2 回归；独立 review | `PENDING` |

### 4.1 gate 回归清单（G6-1-05 / G6-2）

命令为 `uv run python v29/tests/<file>`；标 live 的项由 G6-1-05 / G6-2 主会话实测。表中计数是观察值，不是估算。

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
| `test_multilang.py` | 47 cases / 1870 checks | G6-1-04 vectors gate；G6-2 追加正式树断言（每树 golden 9 / guest-negative 4，两轮构建） |
| `test_multilang_live.py` | 2 languages / 127 checks | live；G6-2 `RuntimeWorker` opt-in + T1/T2 与跨语言 parity |

补充：`uv run python v29/tests/test_contracts.py` 会先打印 `[passed] v29 contract schema static checks; cases=400; coverage_rows=48; partition=5/8/35; vectors_pass=0`，但随后 `static_preflight=fail reason=StaticCheckFailure`、exit 1：`v29/migrations.py` 的 single-loader 检查命中 `v29/tests/_crash_child.py`。该红灯 pre-existing、不属于 G6 谓词，登记为 **D-G6-09 OPEN**，并阻断“全部仓库测试 green”或更大范围 R2/final G6 回归声明。

### 4.2 G6-2 语言树与构建 digest

树文件 SHA-256（G6-2 工作区实测；公共仓库路径，不含本机绝对路径）：

| 语言 | 文件 | SHA-256 |
|---|---|---|
| C17 | `v29/wasm/languages/c17/README.md` | `16e733079c9a523404e59d6e45ac1cdc468cf272d89ede7e81d814b1928ee872` |
| C17 | `v29/wasm/languages/c17/build.sh` | `0c72cd289a39c791b3668725c7e2d838d7149bc9d089bb7f25e6ccfdc1b29830` |
| C17 | `v29/wasm/languages/c17/toolchain.lock` | `01150f453e26fa7a4cf8cb03bd528c8405d9297cc93de1b2143924cd0b1580c1` |
| C17 | `v29/wasm/languages/c17/src/guest.c` | `155c76715b384a3fb8675703e02c0ca66b4ec694108f6175378405ade2334dc3` |
| C17 | `v29/wasm/languages/c17/wit/expected.wit` | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| Rust | `v29/wasm/languages/rust/Cargo.lock` | `c824f6d56b927428ee9b6328186999919bcd9cf4e55d51f8181903811800f6f1` |
| Rust | `v29/wasm/languages/rust/Cargo.toml` | `424054e1220183789e49e555ba39d5b87fd9ba6f49311005df63f10100b13c04` |
| Rust | `v29/wasm/languages/rust/README.md` | `668bd2b75a730b9572847066b991a83fe232835aa4305c03df58e22c50ef8bfa` |
| Rust | `v29/wasm/languages/rust/build.sh` | `155abdba808468f434f4229d9832897d97c13a86fe4230d43de5de2afebd9ccb` |
| Rust | `v29/wasm/languages/rust/toolchain.lock` | `21062f947293180dae339340f167c2087047260911427004ad98a1e18ec2c8f1` |
| Rust | `v29/wasm/languages/rust/src/lib.rs` | `ec5e183d217905848bd0b12075b93666a53714055cfd77463bb6bb1101e2faee` |

C17 `wit/expected.wit` 与 G5 合同 WIT `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-core-1.0.0-fiber/expected.wit` 字节一致（同一 sha256）。

两轮独立 clean build 产物（C17/Rust 各自两次构建，四个输出逐字节相同）：

| 语言 | 产物 | SHA-256 | Bytes | 两轮 |
|---|---|---|---|---|
| C17 | `core.wasm` | `0e6e4c3173dfeef9d15ab9b136a8574ed44a59ec303f28d109ec853433e929c7` | 10,926 | byte-identical |
| C17 | `component.wasm` | `889fafae89e22f86d1268a770c7393cdc213eadcc10a41c54a4f65ac4787c044` | 11,196 | byte-identical |
| C17 | `declared.wasm` | `1b54f4b4fb5f7742c697b0ae48465973a0b857439c25215f3240017e125d1b5b` | 11,453 | byte-identical |
| C17 | `build.json` | `cc1d37c5100e37d1a43223c4f5bc94c54d6d1d513667f35ce8bc49a11618fd81` | — | byte-identical |
| Rust | `core.wasm` | `256572c755a72365f429fafd26a1617b816e11f76fff80301eeace6a81b721c5` | 8,577 | byte-identical |
| Rust | `component.wasm` | `7f712e2897cabfc2ca0bbbe2c00cc8b148127d01aa9bb070bd9da46b180cbc14` | 8,874 | byte-identical |
| Rust | `declared.wasm` | `0c3dbe93fdec39d2adad702527a1961390919a99864898f079b2d7e7da73a91b` | 9,131 | byte-identical |
| Rust | `build.json` | `6da08e40585743f0ab2e4eab30efea7e1df645b946be8cbe66db981fb160cd22` | — | byte-identical |

`declared.wasm` 是 G5 admission 使用的组件；两树均 ≤65,536 B。离线 probe 使用的 wasmtime 51.0.0 只验证 golden/negative 响应，**不是** G5 live 引擎（52.0.1）；live 证据见 E-G6-2-LIVE。

---

## 5. G6-1 谓词 checklist

谓词原文见 [deep plan §4.3](../plans/v29-g6-deep-plan-2026-12-28.md)。

| # | 谓词项 | 证据指针 | 结果 |
|---|---|---|---|
| 1 | `ParserV2_PASS` | E-G6-1-PARSER；§4.1 `test_g5_resolver_pin` 122 | PASS |
| 2 | `PackagingStaging_CleanClone_PASS` | E-G6-1-PACKAGING；`test_g5_packaging_staging` 56 | PASS |
| 3 | `G6ScopeDecision_Recorded` | 合同 §2：B 口径已记录、A 未满足、JS/TS S1 NO-GO；D-G6-01 仍 OPEN（用户 A/B 选择未取得） | PASS（记录项；不等于 D-G6-01 关闭） |
| 4 | `G6GuestContract_v1_Frozen` | 合同冻结哈希 `1b8b0ce1dade…`；§9 addendum 只改状态不改语义 | PASS |
| 5 | `G6Vectors_Locked ∧ TwoRoundGenVerify_Identical` | E-G6-1-VECTORS；47 cases、`two_round=identical` | PASS |
| 6 | `G5H_AcceptTwice_Exact` | E-G6-1-ACCEPT-A/B；两轮 `applied` 精确、exit 0 | PASS |
| 7 | `ProbeRejectsNextUnknownVersion` | probe 26；catalog max 25；无 26 注册；accept 输出 `probe=26` | PASS |
| 8 | `FrozenSQL_Unchanged` | E-G6-1-GATE：七个冻结面 diff 为空 | PASS |
| 9 | `AdditiveMigrationOnly` | SQL 侧仅新增 `schema_v4_parser.sql`，migration 25 additive、依赖 14 | PASS |
| 10 | `NoProductionActivation` | 无 activation 入口；packaging 只写 scratch staging；无 shared prefix 写入 | PASS |
| 11 | `NoG6LanguageTreeImplementedYet` | `v29/wasm/languages` diff 为空；仍只有 `moonbit/`（raw preflight） | PASS |

结论：11/11 满足 → **G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）**。该结论不改变 D-G6-01 的 OPEN 状态，也不产生 G6-S1/G6 PASS。

### 5.1 G6-2 谓词 checklist

谓词原文见 [deep plan §5.3](../plans/v29-g6-deep-plan-2026-12-28.md)。

| # | 谓词项 | 证据指针 | 结果 |
|---|---|---|---|
| 1 | `C17FormalTree_PASS` | E-G6-2-TREES；§4.2 C17 五文件；C17 golden 9 / guest-negative 4；zero import、frozen `fiber` target | PASS |
| 2 | `RustFormalTree_PASS` | E-G6-2-TREES；§4.2 Rust 六文件；Rust golden 9 / guest-negative 4；zero import、frozen `fiber` target | PASS |
| 3 | `Each_OfflineTwoRoundBuild_ByteIdentical` | E-G6-2-BUILD；§4.2：C17/Rust 的 core/component/declared/build.json 两轮均 byte-identical | PASS |
| 4 | `Each_ComponentZeroImport ∧ WASIOff ∧ Ceilings_PASS` | E-G6-2-TREES：两树 0 imports、0 WASI；declared C17 11,453 B / Rust 9,131 B，均 ≤65,536 B | PASS |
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

结论：14/14 满足 → **G6-2 stage gate = PASS（2026-12-28）**。该结论不关闭 D-G6-04/D-G6-05（MoonBit envelope guest 与 JS/TS verdict 仍需 G6-3），也不关闭 D-G6-01/06/07/09，不产生 G6-S1/G6 PASS。

---

## 6. 不声明（not claimed）

| 既有结论 | 它实际覆盖什么 | 为什么不是 G6-S1 / G6 PASS |
|---|---|---|
| **G6-1 entry gate PASS**（本文件 §2.1） | G6-1 入口谓词的 11 项机器/文档复核，在 B 口径下 | 只闭合入口；截至 G6-1 闭合时没有 C17/Rust 正式树、没有 MoonBit envelope guest、没有 JS/TS verdict、没有 G6 live 矩阵；原始 A 最小集未满足 |
| **G6-2 stage gate PASS**（本文件 §3.1） | G6-2 的 14 项谓词：C17/Rust 正式树、两轮 clean build、envelope 正负例、跨语言 parity、`RuntimeWorker` opt-in live | 只是 G6-2 stage gate；没有 MoonBit envelope guest、没有 JS/TS verdict、没有 G6 live 全矩阵、没有 `G6ScopeResolution`；不是 G6-S1 / G6 PASS |
| **R2 PASS**（`2c565132`） | G5H-R2 范围内的 runtime/route/故障回归；F01–F18、T1/T2、单 settlement | R2 未验证 envelope-v1 正式 guest、未建立 C17/Rust/MoonBit 正式树、未处理 G6-1 的 parser-v2/packaging/vectors |
| **G5H GO / G6-1-02..05 完成** | G5H 阶段自身完成；G6-1 的入口阻塞（parser-v2、packaging staging、vectors、文档/gate）已闭合 | 入口闭合不是语言实现：`g5h` 的 guest 仍是 fixture/raw preflight |
| **H5b GO（S1 重新准入建议）/ H5c 落地报告（待验收）** | H5b 的 GO 是 S1 重新准入建议；H5c 语言目录落地、`build.sh` 退出 0、两轮 digest 一致，报告标注待验收 | H5c guest 是 `preflight-step-v1` 的 `input` 直接拼接 `":g6"`，不是 envelope-v1 guest；未走 G6 live 矩阵 |
| **旧 preflight GO**（C17/Rust/vectors/packaging） | 方法可行性、构建配方、尺寸/边界数据、packaging 差异分析 | 证据基于旧引擎（部分 44.0.0）/raw step/旧 G5 profile；不是 52.0.1 + envelope-v1 + `g5h` + RuntimeWorker opt-in 的 G6 live 结果 |
| **fixture gate 246** | `harness_dispatch` 静态资产/边界检查（8 lane、digest、拒绝路径） | 8 lane 是固定响应 test fixtures，guest 忽略 `call.input`；不解析真实 Harness request，不能证明 envelope guest。G6-2 的 envelope/live 证据来自正式 C17/Rust 树，fixture 仍未进入 G6 证据列 |
| **C17/Rust 离线 probe（wasmtime 51.0.0）** | 两树 golden 9 / guest-negative 4 的字节正确性与构建可复现性 | wasmtime 51.0.0 是离线 probe，**不是** G5 live 引擎 52.0.1；它不替代 E-G6-2-LIVE 的 `RuntimeWorker`/T1/T2 证据 |

补充：本表不否定上述结论在其自身范围内的有效性；它只否定把它们直接改写为 G6-S1/G6 PASS。

---

## 7. 阻塞风险

| # | 风险 | 证据 | 对 G6 的影响 | 当前状态 |
|---|---|---|---|---|
| 1 | ~~parser-v2 未关闭：resolver 0.263 代 vs engine 内部 0.264 代~~ | E-G6-1-PARSER；`da4ca258`；`runtime_manifest.json:28` | ~~混合代际证据只能标候选；G6-1 不能 PASS~~ | `RESOLVED (G6-1-02, da4ca258)` |
| 2 | ~~packaging staging 未闭合：clean-clone 缺 supported “pinned SQL/control + fresh library” 路径~~ | E-G6-1-PACKAGING；`d7061ed9`；`test_g5_packaging_staging.py` 56 | ~~clean-clone 安装/重放可能失败~~ | `RESOLVED (G6-1-03, d7061ed9)` |
| 3 | **JS 正式语言树仍缺失（C17/Rust 已建立）** | E-G6-2-TREES：C17/Rust 正式树、两轮 build 与 live 已完成；`v29/wasm/languages/js/` 未创建；[audit §4.1](v29-g6-baseline-audit.md) 的 “仅 moonbit/” 描述只对 G6-1 基线成立 | C17/Rust 不再阻塞 G6-2；JS 仍阻塞原始 A 口径与 G6-3 verdict | `OPEN`（C17/Rust 已建立；JS 仍 OPEN） |
| 4 | **MoonBit 现有树是 raw preflight**：`guest/impl/impl.mbt` 将 `input` 直接拼接 `":g6"` 后返回 | `v29/wasm/languages/moonbit/guest/impl/impl.mbt`；[audit §4.1](v29-g6-baseline-audit.md)；[H5c report](v29-h5c-moonbit-landing-report.md) | MoonBit 不能直接作为 envelope guest；G6-3 必须新增模式且保留 H5c 字节 | `OPEN`（G6-3） |
| 5 | **fixtures 固定响应**：8 lane 忽略输入，不解析 envelope | `v29/tests/fixtures/harness_dispatch/README.md` §1；`manifest.json` business_output；[audit §4.2](v29-g6-baseline-audit.md) | fixture 只证明 Host/G5 路径与故障分支，不证明语言能消费 canonical request；G6-2 已用正式 C17/Rust 树产生独立 live 证据，但 fixture 仍不得上调为 G6 证据 | `OPEN`（MoonBit/G6-4 全覆盖仍待正式树；fixture 不升级为证据） |
| 6 | **JS/TS S1 NO-GO**：component 973,588 B（14.856×）、envelope 1,298,753 B（1.239×）、6/6 两轮构建不一致 | [JS preflight](v29-g6-preflight-js-report.md)；[preflight summary](v29-g6-preflight-summary.md)；[audit §6](v29-g6-baseline-audit.md) | 原始 A 口径直接不可 PASS；B 口径必须标 G6-S1 并写明原最小集未满足；不得用 C/C++ 替代；C17/Rust 的 G6-2 PASS 不改变 JS 结论 | `OPEN`（G6-3 verdict） |
| 7 | **文档漂移**：R2 conformance 第 51 行仍写 “no R2 PASS”；G5H matrix 仍写 S1=C17+Rust/MoonBit NO-GO；engine policy 仍称 parser-v2 为 migration 17 | `docs/reviews/v29-g5h-r2-conformance.md:51`；`docs/reviews/v29-g5h-conformance-matrix.md:12,811`；`docs/designs/v29-engine-version-policy-2026-12-27.md:26,171` | 直接引用旧行会误报 R2/G6 结论；只能追加更正，不能改写历史 | `OPEN`（G6 文档已追加更正；旧文件未改） |
| 8 | **A/B scope 冲突**：原始 C17+Rust+JS/TS vs 当前 S1 C17+Rust+MoonBit | [主设计 §6.5/§13/§16](../designs/v29-multilang-cordis-agent-2026-12-09.md)；[HC §13.2](../designs/v29-cordis-harness-contract-2026-12-26.md)；[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md) | 决定 G6 PASS 的标签与可行性；A 口径下 JS/TS NO-GO 使 G6 NO-GO/BLOCKED | `OPEN`（B 已记录为实施口径；A 未满足；D-G6-01 未关闭） |
| 9 | **`test_contracts.py` 静态 preflight 红灯（pre-existing）** | `uv run python v29/tests/test_contracts.py` → `cases=400` 通过后 `static_preflight=fail reason=StaticCheckFailure`，exit 1；`uv run python -c "from v29 import migrations; migrations._check_static()"` → `StaticCheckFailure: single psycopg2 loader violation: ['v29/migrations.py', 'v29/tests/_crash_child.py']`；检查点 `v29/migrations.py:1699-1707`；`v29/tests/_crash_child.py:17`（tracked R2 crash helper） | 不是 G6-1 谓词项，也不是 G6 引入；但它是 general repository contract 红灯，阻断“全部仓库测试 green”以及更大的 R2/final G6 回归声明 | `OPEN`（D-G6-09；G6-2 未改变） |
| 10 | **direct `execute_step` 误用为 gate 路径** | E-G6-2-LIVE：gate 证据由真实 `RuntimeWorker(harness_opt_in=True)` + `HarnessGateway` + T1/T2 产生；每次 attempt 的 `execute_step` 是 G5 内部执行计数，不是测试入口 | 若用直接 `execute_step` 调用替代 worker 路径，会绕过 opt-in、T1/T2 与 settlement 语义，不能作为 G6-2/G6-4 证据 | `OPEN`（G6-2 未发生；G6-3/G6-4 须保持同一纪律） |

---

## 8. 变更记录

| 日期 | 变更 | 作者/阶段 |
|---|---|---|
| 2026-12-28 | 创建 G6 conformance matrix 骨架；G6-1-01 文档冻结；document-only static gate 46/46 verified；无 stage PASS | G6-1-01 |
| 2026-12-28 | G6-1-05 复核：G6-1-01..05 全部完成/验证；记录 G6-1 entry gate **PASS（entry closure）**；E-G6-1-ACCEPT-A/B、PARSER、PACKAGING、VECTORS 标 VERIFIED；新增 E-G6-1-GATE 与 §4.1 回归清单；新增 §5 谓词 checklist；风险 1/2 标 RESOLVED；新增 D-G6-09 对应的 `test_contracts` 残留；G6-2/3/4 保持 DEFERRED | G6-1-05 |
| 2026-12-28 | G6-2：C17/Rust 正式树与 envelope-v1 guest 落地；两轮 clean build byte-identical；`test_multilang.py` 1870 checks、`test_multilang_live.py` 127 checks 均 exit 0；`g5h` 两轮 accept exact；记录 **G6-2 stage gate PASS（2026-12-28）**，谓词 14/14（§5.1）；新增 §3.1 结论、E-G6-2-TREES/BUILD/LIVE、§4.2 digest 表与风险 10；风险 3 改为 C17/Rust 已建/JS 仍 OPEN；G6-3/G6-4 保持 DEFERRED | G6-2 |

**结束状态：G6-1 entry gate PASS（G6-1 entry closure，2026-12-28）；G6-2 stage gate PASS（2026-12-28），谓词 14/14；G6-1-01 CONTRACT FROZEN（doc only），G6-1-02..05 COMPLETE / VERIFIED；G6-3/G6-4 DEFERRED；G6-S1 / G6 非 PASS；D-G6-01/04/05/06/07/09 OPEN；无 production activation。**
