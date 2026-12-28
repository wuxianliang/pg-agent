# V29 G6 conformance matrix（骨架，2026-12-28）

**状态：** **SKELETON / STAGE EVIDENCE PENDING**。本文件只建立 G6 矩阵骨架与 gate 纪律；**没有任何 stage PASS 行**；G6-1-01 仅有 document-only static gate evidence；其余机器证据待填，没有虚构 case 数或 digest。
**实际基线：** `b1f63b71109324407304b884832416cab2990860`（`main` / `origin/main`）
**R2 接受候选：** `2c56513238eede2561b0c08015cf149c56fcdf2e`
**Scope：** **G6-S1 = C17 + Rust + MoonBit（MoonBit 条件准入）**；JS/TS 走 S3/deferred，**JS/TS S1 verdict = NO-GO**；原始主设计 **C17 + Rust + JS/TS 最小集未满足**。
**合同：** [G6 guest contract](../designs/v29-g6-guest-contract-2026-12-28.md)
**计划：** [G6 deep plan §4–§7](../plans/v29-g6-deep-plan-2026-12-28.md)
**审计：** [G6 baseline audit](../reviews/v29-g6-baseline-audit.md)

> Gate 纪律：G6-1-01 只是文档冻结，**不是 PASS**；G6-1 gate 仍 PENDING，因为 G6-1-02..05 未完成。G6-2/G6-3/G6-4 全部 DEFERRED。任何行只有在该阶段 gate 谓词与机器证据同时满足后才能变更状态；prose、Oracle review、旧 GO/PASS、fixture gate 都不能把行改成 PASS。

---

## 1. 使用规则

1. 状态词限定为：`CONTRACT FROZEN（仅文档）`、`PENDING`、`DEFERRED`、`BLOCKED`、`NO-GO`；**G6-4 之前不得出现 PASS**。
2. “planned evidence” 只描述将来必须产出的证据，不代表已经执行；实际执行结果统一登记在 §4，未执行的行写 `PENDING`。
3. 语言 × case 的完整矩阵、跨语言 digest、T1/T2 计数、失败/unknown 分类由 G6-4 填写；本骨架不预填任何数值。
4. 旧 `harness_dispatch` fixture gate（246 cases）只作为 R1/R2 回归，不进入 G6 正式证据列。
5. 任何 scope 变化（A/B 口径、JS/TS verdict、MoonBit 条件失效）必须先更新 [deviation ledger](v29-g6-deviation-ledger.md)，再改本矩阵。

---

## 2. G6-1 gate 行（Entry Closure）

Gate 谓词引用：[deep plan §4.3](../plans/v29-g6-deep-plan-2026-12-28.md)。共同前置：`g5h`、真实 PG 18.4、真实 G5；G6-1 不得创建正式语言树。

| ID | 要求 | Gate 谓词引用 | 写域 | Planned evidence | 状态 |
|---|---|---|---|---|---|
| **G6-1-01** | 记录 G6 scope A/B 裁决；冻结 `v29-harness-envelope-v1` guest 合同；建立 matrix/ledger 骨架 | `G6ScopeDecision_Recorded ∧ G6GuestContract_v1_Frozen` | 仅 `docs/designs/v29-g6-guest-contract-2026-12-28.md`、本文件、`docs/reviews/v29-g6-deviation-ledger.md` | 三份文档 SHA-256；scope A/B 与 JS/TS verdict 记录；合同章节完整性；三文件外无 diff | `CONTRACT FROZEN（仅文档，非 PASS）` |
| **G6-1-02** | 关闭 parser-v2：resolver 升 0.264 同代、matching `wasm-tools` 版本/digest；必要时 additive migration 25；更新 profile/probe/guard | `ParserV2_PASS` | `v29/wasm/pgagent_wasm/resolver/**`、`resolver_manifest.json`、additive SQL（路径 G6-1 冻结）、`v29/migrations.py`、registry/profile/probe 测试 | resolver/engine 同代表；`wasm-tools` 版本与 binary digest；migration 注册行；`g5h` 两轮 exact accept；旧 G5 回归不变 | `PENDING` |
| **G6-1-03** | 建立 clean-clone 可用的 packaging staging：pinned SQL/control + fresh library；不写 shared prefix | `PackagingStaging_CleanClone_PASS` | packaging staging 测试/辅助文件（G6-1 冻结路径）、`v29/tests/test_g5_executor_registry.py` 所需断言 | pinned SQL/control digest；fresh library digest；clean-clone install/replay/restart；shared prefix 无泄漏；generated SQL 仅兼容性检查 | `PENDING` |
| **G6-1-04** | 正式化 `v29/wasm/vectors/**`：envelope-v1 golden/ABI-negative，两轮生成/验证 digest 一致 | `G6Vectors_Locked ∧ TwoRoundGenVerify_Identical` | `v29/wasm/vectors/golden.json`、`abi-negative.json`（或 G6-1 冻结等价文件） | 文件 SHA-256；case 计数；两轮一致；负例层归属（Host codec vs guest）；validation 计数 | `PENDING` |
| **G6-1-05** | 完成 G6 文档/gate 骨架（含 `v29/tests/test_multilang.py` 骨架）；补全 matrix/ledger 行 | `G6DocsComplete` 的 G6-1 部分 | `v29/tests/test_multilang.py`（骨架）、本文件、`docs/reviews/v29-g6-deviation-ledger.md` | 静态 gate exit code；matrix/ledger 行完整；无正式语言树；文档一致性检查 | `PENDING`（matrix/ledger 骨架已由 G6-1-01 提前建立；`test_multilang.py` 与完整 gate 未产出） |

G6-1 共同证据（每项都待产出）：两轮 `g5h` accept 的 exit code、精确 `applied`、`probe`、`cleanup=pass`；`git status --short`；`git diff --check`；冻结面 diff 为空；无 production activation。

---

## 3. G6-2 / G6-3 / G6-4 行（DEFERRED）

所有行都必须使用第 5 列“Required live path”；没有 live 路径的阶段证据不能进入本矩阵的 G6 行。

| ID | 要求 | Gate 谓词引用 | Resume condition | Required live path | 状态 |
|---|---|---|---|---|---|
| **G6-2** | 新建 C17/Rust 正式语言树，实现 envelope-v1 request 解析/response；两轮 clean build；跨语言 parity | [deep plan §5.3](../plans/v29-g6-deep-plan-2026-12-28.md) | G6-1-05 完成且 **G6-1 PASS**；parser-v2 与 packaging 已闭合 | `RuntimeWorker(harness_opt_in=True)` + T1/T2；`g5h`；真实 PG 18.4；真实 G5；每 attempt 1 次 `execute_step`、receipt +1、无二次 settlement | `DEFERRED` |
| **G6-3** | MoonBit 正式 envelope guest（保留 H5c 字节）；JS/TS GO/NO-GO/INCONCLUSIVE 正式 verdict | [deep plan §6.3](../plans/v29-g6-deep-plan-2026-12-28.md) | **G6-2 PASS**；MoonBit H5c 条件仍有效；JS/TS verdict 已记录 | 同 G6-2；MoonBit 额外保留 `cabi_post_step`/patch markers；JS verdict 不能替代 live gate | `DEFERRED` |
| **G6-4** | G6 live 全矩阵、R2 核心回归、scope 结算、docs/review closeout | [deep plan §7.3](../plans/v29-g6-deep-plan-2026-12-28.md) | **G6-3 PASS**；JS/TS verdict ∈ `{GO, NO-GO}` 且与 scope 一致；独立 review ACCEPT | 同 G6-2；三语言全覆盖；`disable opt-in` 零 Harness 事件；duplicate/replay 零执行；direct `execute_step` 不在成功路径 | `DEFERRED` |

---

## 4. 机器证据台账（全部待填）

本表是证据占位，不是结果。执行后只能追加实际命令、exit code、计数与 digest；不得回填估计值。

| Evidence ID | 阶段 | 证据 | 当前状态 |
|---|---|---|---|
| E-G6-1-01-DOC | G6-1-01 | 三份文档 SHA-256；scope/合同章节检查；写域检查 | `VERIFIED (document-only)`：46 checks / 0 failed；contract `1b8b0ce1dade`，matrix 本次版本，ledger `ea00bbed4afc`；HEAD `b1f63b71` |
| E-G6-1-ACCEPT-A/B | G6-1 | `g5h` 两轮 accept：exit code、applied、probe、cleanup | `PENDING` |
| E-G6-1-PARSER | G6-1-02 | resolver/engine 同代表；`wasm-tools` 版本/digest；migration/profile/probe | `PENDING` |
| E-G6-1-PACKAGING | G6-1-03 | pinned SQL/control、fresh library、clean-clone install/replay/restart | `PENDING` |
| E-G6-1-VECTORS | G6-1-04 | vectors SHA-256、case 数、两轮一致、负例层归属 | `PENDING` |
| E-G6-2-BUILD | G6-2 | C17/Rust 两轮 clean build、component bytes、zero import、声明 surface | `PENDING` |
| E-G6-2-LIVE | G6-2 | RuntimeWorker opt-in + T1/T2、execute/receipt/settlement 计数、跨语言 digest | `PENDING` |
| E-G6-3-MOONBIT | G6-3 | MoonBit envelope guest、H5c 文件未变、两轮 digest、live 计数 | `PENDING` |
| E-G6-3-JS-VERDICT | G6-3 | `docs/reviews/v29-g6-js-ts-verdict.md` 的 verdict/工具链/尺寸/确定性 | `PENDING` |
| E-G6-4-MATRIX | G6-4 | 语言 × case × 状态全矩阵；R2 回归；独立 review | `PENDING` |

---

## 5. 不声明（not claimed）

| 既有结论 | 它实际覆盖什么 | 为什么不是 G6 PASS |
|---|---|---|
| **R2 PASS**（`2c565132`） | G5H-R2 范围内的 runtime/route/故障回归；F01–F18、T1/T2、单 settlement | R2 未验证 envelope-v1 正式 guest、未建立 C17/Rust/MoonBit 正式树、未处理 parser-v2/packaging staging/vectors |
| **G5H GO**（G5H 最终验收） | G5H 阶段自身完成（H1–H4 范围内，含 scoped 项） | G5H 的 guest 仍是 fixture/raw preflight；没有 G6 语言树与 envelope 合同证据 |
| **H5b GO（S1 重新准入建议）/ H5c 落地报告（待验收）** | H5b 的 GO 是 S1 重新准入建议（条件：allocator 补丁 + `cabi_post_step`；其报告自身也不是 gate PASS）；H5c 语言目录落地、`build.sh` 退出 0、两轮 digest 一致，报告标注待验收 | H5c guest 是 `preflight-step-v1` 的 `input` 直接拼接 `":g6"`，不是 envelope-v1 guest；未走 G6 live 矩阵 |
| **旧 preflight GO**（C17/Rust/vectors/packaging） | 方法可行性、构建配方、尺寸/边界数据、packaging 差异分析 | 证据基于旧引擎（部分 44.0.0）/raw step/旧 G5 profile；不是 52.0.1 + envelope-v1 + `g5h` + RuntimeWorker opt-in |
| **fixture gate 246** | `harness_dispatch` 静态资产/边界检查（8 lane、digest、拒绝路径） | 8 lane 是固定响应 test fixtures，guest 忽略 `call.input`；不解析真实 Harness request，不能证明 envelope guest |

补充：本表不否定上述结论在其自身范围内的有效性；它只否定把它们直接改写为 G6 PASS。

---

## 6. 阻塞风险

| # | 风险 | 证据 | 对 G6 的影响 | 当前状态 |
|---|---|---|---|---|
| 1 | **parser-v2 未关闭**：resolver 0.263 代 vs engine 52 内部 0.264 代 | `runtime_manifest.json:28`；[audit §3.2](v29-g6-baseline-audit.md)；[engine policy](../designs/v29-engine-version-policy-2026-12-27.md) | 混合代际证据只能标候选/INCOMPLETE；G6-1 不能 PASS；0.263 对 import-only component 有 panic 风险 | `OPEN` |
| 2 | **packaging staging 未闭合**：clean-clone 缺 supported “pinned SQL/control + fresh library” 路径 | [packaging preflight](v29-g6-preflight-packaging-report.md)；`v29/tests/test_g5_executor_registry.py:61-80`；[audit §8.6](v29-g6-baseline-audit.md) | clean-clone 安装/重放可能因 generated SQL 与 pinned digest 不等而失败；不能用放宽 digest 绕过 | `OPEN` |
| 3 | **C17/Rust/JS 正式语言树缺失** | `v29/wasm/languages/` 当前仅有 `moonbit/`；[audit §4.1](v29-g6-baseline-audit.md) | G6-2/G6-3 无法进入；fixture 不能代替正式树 | `OPEN` |
| 4 | **MoonBit 现有树是 raw preflight**：`guest/impl/impl.mbt` 将 `input` 直接拼接 `":g6"` 后返回 | `v29/wasm/languages/moonbit/guest/impl/impl.mbt`；[audit §4.1](v29-g6-baseline-audit.md)；[H5c report](v29-h5c-moonbit-landing-report.md) | MoonBit 不能直接作为 envelope guest；G6-3 必须新增模式且保留 H5c 字节 | `OPEN` |
| 5 | **fixtures 固定响应**：8 lane 忽略输入，不解析 envelope | `v29/tests/fixtures/harness_dispatch/README.md` §1；`manifest.json` business_output；[audit §4.2](v29-g6-baseline-audit.md) | fixture 只证明 Host/G5 路径与故障分支，不证明语言能消费 canonical request | `OPEN` |
| 6 | **JS/TS S1 NO-GO**：component 973,588 B（14.856×）、envelope 1,298,753 B（1.239×）、6/6 两轮构建不一致 | [JS preflight](v29-g6-preflight-js-report.md)；[preflight summary](v29-g6-preflight-summary.md)；[audit §6](v29-g6-baseline-audit.md) | 原始 A 口径直接不可 PASS；B 口径必须标 G6-S1 并写明原最小集未满足；不得用 C/C++ 替代 | `OPEN` |
| 7 | **文档漂移**：R2 conformance 第 51 行仍写 “no R2 PASS”；G5H matrix 仍写 S1=C17+Rust/MoonBit NO-GO；engine policy 仍称 parser-v2 为 migration 17 | `docs/reviews/v29-g5h-r2-conformance.md:51`；`docs/reviews/v29-g5h-conformance-matrix.md:12,811`；`docs/designs/v29-engine-version-policy-2026-12-27.md:26,171` | 直接引用旧行会误报 R2/G6 结论；只能追加更正，不能改写历史 | `OPEN` |
| 8 | **A/B scope 冲突**：原始 C17+Rust+JS/TS vs 当前 S1 C17+Rust+MoonBit | [主设计 §6.5/§13/§16](../designs/v29-multilang-cordis-agent-2026-12-09.md)；[HC §13.2](../designs/v29-cordis-harness-contract-2026-12-26.md)；[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md) | 决定 G6 PASS 的标签与可行性；A 口径下 JS/TS NO-GO 使 G6 NO-GO/BLOCKED | `OPEN` |

---

## 7. 变更记录

| 日期 | 变更 | 作者/阶段 |
|---|---|---|
| 2026-12-28 | 创建 G6 conformance matrix 骨架；G6-1-01 文档冻结；document-only static gate 46/46 verified；无 stage PASS | G6-1-01 |

**结束状态：SKELETON；全部机器证据 PENDING；G6-1 PENDING；G6-2/3/4 DEFERRED；无 PASS。**
