# V29 G6 deviation ledger（骨架，2026-12-28）

**状态：** **SKELETON / ALL ROWS OPEN**。本文件只新增 G6 偏差台账骨架；**没有任何行已关闭或 resolved**，没有 G6 PASS，没有机器证据。
**实际基线：** `b1f63b71109324407304b884832416cab2990860`（`main` / `origin/main`）
**R2 接受候选：** `2c56513238eede2561b0c08015cf149c56fcdf2e`
**当前 profile / engine：** `g5h` = `1–5, 7–24`，probe **25**；Wasmtime **52.0.1**；parser-v2 未关闭（resolver 0.263 vs engine 0.264）。
**合同：** [G6 guest contract](../designs/v29-g6-guest-contract-2026-12-28.md)
**Matrix：** [G6 conformance matrix](v29-g6-conformance-matrix.md)
**计划/审计：** [G6 deep plan](../plans/v29-g6-deep-plan-2026-12-28.md)、[G6 baseline audit](v29-g6-baseline-audit.md)

> 本台账不修改旧 G5H/HL 文件，也不覆盖任何历史证据。新偏差按 `D-G6-NN` 追加；关闭必须同时满足机器证据与文档同步，prose、Oracle review 或用户口头确认都不能单独关闭一行。

---

## 1. 证据纪律

1. **Append-only。** 只追加 G6 行；不修改 `docs/reviews/v29-g5h-deviation-ledger.md`、`docs/reviews/v29-h5-*`、R2 已发布证据、G5 冻结 SQL/control/manifest。
2. **状态词：** `OPEN`、`BLOCKED`、`NO-GO`、`RESOLVED`。本骨架全部为 `OPEN`；不得预填 `RESOLVED`。
3. **关闭条件必须可机器复核：** 每行至少绑定一个证据路径/命令/exit code/digest；只有文档修改而无机器证据的行不得关闭。
4. **引用保留原口径：** 旧文档中的 “no R2 PASS” 等残留按历史事实引用，并在 G6 文档中追加更正说明，不改写旧行。
5. **scope 标签：** 任何 G6 PASS 必须是 **G6-S1**；原始 C17+Rust+JS/TS 最小集未满足的事实必须与 PASS 同时出现。

---

## 2. 偏差台账

| ID | 偏差 | 证据 | 影响 | 关闭条件 | 状态 |
|---|---|---|---|---|---|
| **D-G6-01** | G6 scope 双口径：原始主设计最小集 **C17+Rust+JS/TS**（JS/TS 非 LLVM）vs 当前 S1 **C17+Rust+MoonBit**（条件）；用户级 A/B 选择未闭合 | [主设计 §6.5](../designs/v29-multilang-cordis-agent-2026-12-09.md)、§13（G6 行）、§13.4（G6 写域含 `js/**`）、§16（完成定义第 3 条）；[HC §13.2](../designs/v29-cordis-harness-contract-2026-12-26.md)；[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md)；[audit §8.2](v29-g6-baseline-audit.md) | 决定 G6 能否 PASS 及 PASS 标签；A 口径下 JS/TS S1 NO-GO 使 G6 只能 NO-GO/BLOCKED；B 口径下必须标 G6-S1 并写明原最小集未满足 | G6-1-01 记录 B 为当前实施口径，并取得用户对 A/B 的明确选择（或明确接受 G6-S1 标签）；文档同时写明 A 未满足；若选 A，先做架构/范围变更决策，不得用 C/C++ 替代 JS/TS | `OPEN` |
| **D-G6-02** | parser-v2 未关闭：admission resolver 0.263 代 vs Wasmtime 52.0.1 内部 0.264 代；engine policy 要求 G6 正式证据前关闭 | `v29/wasm/pgagent_wasm/runtime_manifest.json:28`（`parser_coordinate`）；[audit §3.2](v29-g6-baseline-audit.md)；[engine policy](../designs/v29-engine-version-policy-2026-12-27.md)（parser-v2 与 G6 排序）；[D-ENG2-03/04](v29-g5-deviation-ledger.md) | 混合代际不能作为 G6-1/G6 PASS；0.263 对 import-only component 有 panic 风险；parser-v2 未闭合时 G6-1 gate 必须 PENDING | resolver 升 0.264 同代；锁定 matching `wasm-tools` 版本与 binary digest；additive migration 注册（当前下一可用版本 25；engine policy 文中 “migration 17” 为写作时口径，17 已被 stream 占用）；manifest/digest/profile/probe/guard 同步；`g5h` 两轮 exact accept；旧 G5 回归不变 | `OPEN` |
| **D-G6-03** | packaging staging 未闭合：clean-clone 缺 supported “pinned SQL/control + fresh library” 路径；`_package_ready()` 仍要求 generated SQL 与 pinned SQL digest 相同 | [packaging preflight](v29-g6-preflight-packaging-report.md)；`v29/tests/test_g5_executor_registry.py:61-80`；[audit §8.6](v29-g6-baseline-audit.md) | clean-clone 安装/重放可能因 package 缺失后重建 generated SQL 而失败；若靠放宽 digest 或改 pinned SQL 绕过，属于越界 | 建立 pinned SQL/control + fresh library 的受控 staging（或等价脚本）；clean-clone install/replay/restart 全部通过；shared `pgembed` prefix 无写入；generated SQL 仅作兼容性检查，不作为唯一路径；`test_g5_executor_registry` 走 supported staging | `OPEN` |
| **D-G6-04** | C17/Rust/JS 正式语言树缺失；MoonBit 现有树是 raw preflight guest（`input` 拼接 `":g6"`），不是 envelope-v1 guest | `v29/wasm/languages/` 仅 `moonbit/`；`v29/wasm/languages/moonbit/guest/impl/impl.mbt`；[audit §4.1](v29-g6-baseline-audit.md)；[H5c report](v29-h5c-moonbit-landing-report.md) | G6-2/G6-3 无法进入；fixture 或 MoonBit raw preflight 不能替代正式 envelope guest；G6 不能产生正式 live 证据 | G6-2 新建 C17/Rust 正式树并实现 envelope guest；G6-3 新增 MoonBit envelope 模式且保留 H5c 文件/字节；JS 树仅在 verdict GO 且 scope decision 后创建；每树具备 toolchain lock、build script、两轮 digest、zero import、live gate | `OPEN` |
| **D-G6-05** | `harness_dispatch` 8 lane 是 fixed-response test fixtures：guest 忽略 `input`，不解析真实 Harness request；fixture gate 246 不是 envelope guest 证据 | `v29/tests/fixtures/harness_dispatch/README.md` §1、§1.1；`manifest.json`（`business_output.canonical_json` 固定 `value:1`）；[audit §4.2](v29-g6-baseline-audit.md)、[audit §1.1](v29-g6-baseline-audit.md)（246 cases） | 能证明 Host/G5 路径、replay 与故障分支；不能证明 C17/Rust/MoonBit 能消费 canonical request；G6 live 证据不得引用 fixture normal lane | 正式树必须解析真实 request 并消费 `call.input`；fixture 仅保留 R1/R2 回归；matrix 明确区分 fixture evidence 与 formal-tree evidence；live gate 使用正式树与 `v29/wasm/vectors/**` | `OPEN` |
| **D-G6-06** | JS/TS jco 在当前 S1 合同下 **NO-GO**；S3/deferred 为 **INCONCLUSIVE / 未评估**；不得用 C/C++ 替代 | [JS preflight](v29-g6-preflight-js-report.md)：component 973,588 B（14.856×）、envelope 1,298,753 B（1.239×）、StarlingMonkey table 7,712（7.53×）、6/6 两轮构建不一致；[preflight summary](v29-g6-preflight-summary.md)；[audit §6](v29-g6-baseline-audit.md) | 原始 A 口径直接不可 PASS；B 口径需 G6-S1 标签；不得创建假 JS 树或静默删除 JS 语言 | G6-3 形成正式 `docs/reviews/v29-g6-js-ts-verdict.md`，记录 S1 verdict、S3 状态、工具链/尺寸/确定性证据；若 GO，先有新架构决策并按 G6-2 同等 gate 建正式 JS 树；若 NO-GO，scope 必须明确允许 S1 无 JS 且文档写明原最小集未满足 | `OPEN` |
| **D-G6-07** | 文档漂移：R2 conformance 第 51 行仍写 “no R2 PASS”，与第 3 行 “R2 PASS ACCEPTED” 冲突；G5H conformance matrix 仍写 S1=C17+Rust、MoonBit NO-GO；engine policy 仍称 parser-v2 为 migration 17 | `docs/reviews/v29-g5h-r2-conformance.md:3,51`；`docs/reviews/v29-g5h-conformance-matrix.md:12,811`；`docs/designs/v29-engine-version-policy-2026-12-27.md:26,171`；[audit §1.3](v29-g6-baseline-audit.md) | 直接引用旧行会误报 R2/G6 结论；若用旧 matrix 语言集会与当前 S1 冲突；若按 “migration 17” 规划会与当前 catalog（17 已占用）冲突 | 在 G6 文档/ledger 中追加更正并链接原始文件；G6-4 文档一致性检查通过；不修改 G5H/R2/HL 历史行；engine policy 的 parser-v2 版本号以当前 catalog 口径重新记录 | `OPEN` |
| **D-G6-08** | `g5h` 当前精确 `1–5,7–24`、probe 25；G6-1 若新增 additive migration（如 parser-v2 25），必须同步 profile/probe/guard/tests 并两轮 accept | `v29/migrations.py:252`（`G5H_REQUIRED_VERSIONS`）、`:10780`（expected）、`:10821`（`probe=25`）；[audit §2.1](v29-g6-baseline-audit.md)；[deep plan §2.1](../plans/v29-g6-deep-plan-2026-12-28.md) | 只加 SQL 不改 profile/probe 会产生假注册；profile 不精确会掩盖缺失版本；G6 证据必须使用 `g5h`，不得用 `g5`/`g8s` 冒充 | 若新增 migration：catalog/profile/probe 更新（25 → profile 含 25、probe 26），guard/manifest/ACL/owner 同步，两轮 `g5h` accept 的 applied/probe/cleanup 精确；旧 G5 证据不变；若不新增，保持 `1–5,7–24`/probe 25 并在证据中记录 | `OPEN` |

---

## 3. 不声明（not claimed）

- 不声明 G6 PASS、G6-S1 PASS、G6-1 PASS 或原始 G6 完成；
- 不声明 R2 PASS（`2c565132`）覆盖 G6；它只覆盖 G5H-R2 范围；
- 不声明 G5H 最终验收等于 G6 GO；它只覆盖 G5H 阶段范围（含 scoped 项）；
- 不声明 H5c 落地等于 envelope guest；MoonBit 当前仍是 raw preflight guest；
- 不声明旧 preflight GO、fixture gate 246、direct `execute_step` 或 fixture lane 是 G6 机器证据；
- 不声明 parser-v2、packaging staging、vectors、C17/Rust/JS 正式树或 JS/TS verdict 已闭合；
- 不声明 production activation、冻结 SQL 修改、G5 ceilings 放宽、WASI/host import 启用；
- 本台账**没有任何一行**是 `RESOLVED` 或等价的关闭状态。

---

## 4. 关闭所需证据

| ID | 关闭工件 | 机器证据（最低） | 文档同步 |
|---|---|---|---|
| D-G6-01 | G6-1-01 scope 记录 + 用户 A/B 选择记录 | 无（决策类）；需引用 G6-1-01 文档 SHA-256 | 本台账、matrix、guest contract 的 scope 段一致；写明原最小集未满足 |
| D-G6-02 | parser-v2 报告/证据 | resolver/engine 同代表；`wasm-tools` 版本+digest；additive migration 注册；`g5h` 两轮 exact accept；旧 G5 回归 exit 0 | migration/profile/probe 行更新；engine policy 版本号更正 |
| D-G6-03 | packaging staging 记录 | pinned SQL/control digest；fresh library digest；clean-clone install/replay/restart exit 0；shared prefix 检查 | test 路径说明；G6-1-03 行关闭 |
| D-G6-04 | 语言树构建/运行证据 | 每树 toolchain lock、两轮 clean build digest、component bytes、zero import、导出 surface、live gate 计数 | G6-2/G6-3 行；H5c 字节未变证明 |
| D-G6-05 | formal-tree live 证据 | 真实 request decode、`call.input` 消费、跨语言 digest、RuntimeWorker opt-in/T1/T2 计数 | matrix 证据边界；fixture 仅回归 |
| D-G6-06 | `v29-g6-js-ts-verdict.md` | 工具链版本/integrity、component/envelope bytes、两轮构建比较、engine 52 结果 | scope 结算；若 NO-GO 写明 A 未满足；若 GO 写架构变更 |
| D-G6-07 | 追加更正记录 | 无（文档类）；一致性检查 exit 0 | 本台账 + matrix + G6 closeout；不改历史行 |
| D-G6-08 | migration/profile 证据 | 两轮 `g5h` accept：applied 精确、probe 正确、cleanup=pass；新增 migration 时 probe 26 | migration 行、matrix、README 同步 |

---

## 5. 变更记录

| 日期 | 变更 | 作者/阶段 |
|---|---|---|
| 2026-12-28 | 创建 G6 deviation ledger 骨架；D-G6-01..08 全部 OPEN | G6-1-01 |

**结束状态：SKELETON；全部行 OPEN；无已关闭偏差；无 G6 PASS。**
