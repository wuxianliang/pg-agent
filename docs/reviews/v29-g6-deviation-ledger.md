# V29 G6 deviation ledger（2026-12-28）

**状态：** **G6-1 入口闭合已记录；台账部分关闭（3 RESOLVED / 6 OPEN）**。G6-1-05 在机器证据下关闭 **D-G6-02、D-G6-03、D-G6-08**；**D-G6-01、D-G6-04、D-G6-05、D-G6-06、D-G6-07、D-G6-09** 仍为 **OPEN**。**G6-1 entry gate = PASS（G6-1 entry closure，2026-12-28）**，但 **G6-S1 / G6 非 PASS**，**D-G6-01 未关闭**：B 口径已记录为当前实施口径，原始 A 口径（C17+Rust+JS/TS）未满足，用户级 A/B 选择尚未取得。
**实际基线：** `b1f63b71109324407304b884832416cab2990860`（`main` / `origin/main`）
**R2 接受候选：** `2c56513238eede2561b0c08015cf149c56fcdf2e`
**G6-1 已提交代码：** `da4ca258c780f2bb89fdd85eb6a2a46afc8cd639`（parser-v2）、`d7061ed918caa3c72eaef71440be1e0b51af70d7`（packaging）；G6-1-05 的四个 post-commit 测试修复与 docs 更新在 **G6-1-05 doc/test-fix commit（parent `d7061ed9`）**，该 commit 哈希写入时尚未生成
**当前 profile / engine：** `g5h` = `1–5, 7–25`（version 6 deferred），probe **26**；Wasmtime **52.0.1**；parser-v2 已关闭（`wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`）。
**G6-1-01 骨架哈希（历史证据，不是当前哈希）：** contract `1b8b0ce1dadeab9cf4cdcefa419958cde50e7ab5afd2667276983747a68d5654`、matrix `92dce5ad06a88eda0e822645a5b019b25ff92ba240458fe1c5d12602b063ced5`、ledger `ea00bbed4afc7321cc2646dcf918e27f790d2bda38288342a08ba9e5d893341b`。G6-1-05 只追加关闭记录与状态，不改写历史行；三份文件当前哈希已不同。
**合同：** [G6 guest contract](../designs/v29-g6-guest-contract-2026-12-28.md)
**Matrix：** [G6 conformance matrix](v29-g6-conformance-matrix.md)
**计划/审计：** [G6 deep plan](../plans/v29-g6-deep-plan-2026-12-28.md)、[G6 baseline audit](v29-g6-baseline-audit.md)

> 本台账不修改旧 G5H/HL 文件，也不覆盖任何历史证据。新偏差按 `D-G6-NN` 追加；关闭必须同时满足机器证据与文档同步，prose、Oracle review 或用户口头确认都不能单独关闭一行。

---

## 1. 证据纪律

1. **Append-only。** 只追加 G6 行；不修改 `docs/reviews/v29-g5h-deviation-ledger.md`、`docs/reviews/v29-h5-*`、R2 已发布证据、G5 冻结 SQL/control/manifest。
2. **状态词：** `OPEN`、`BLOCKED`、`NO-GO`、`RESOLVED`。G6-1-01 建立骨架时全部为 `OPEN` 且禁止预填 `RESOLVED`；那是 skeleton 阶段约束。G6-1-05 在机器证据齐备后按 §2.1 的关闭记录追加 `RESOLVED`，原行文本保留为历史快照，不改写。
3. **关闭条件必须可机器复核：** 每行至少绑定一个证据路径/命令/exit code/digest；只有文档修改而无机器证据的行不得关闭。
4. **引用保留原口径：** 旧文档中的 “no R2 PASS” 等残留按历史事实引用，并在 G6 文档中追加更正说明，不改写旧行。
5. **scope 标签：** 任何 G6 PASS 必须是 **G6-S1**；原始 C17+Rust+JS/TS 最小集未满足的事实必须与 PASS 同时出现；**G6-1 entry gate PASS 不解除本条**。
6. **关闭记录独立成节：** 状态列只写 `RESOLVED（R-NN）` 指针，实际证据、命令与计数写在 §2.1；未关闭项在 §2.2 记录当前状态与下一阶段，避免把“未关闭”误读成“没有进展”。

---

## 2. 偏差台账

| ID | 偏差 | 证据 | 影响 | 关闭条件 | 状态 |
|---|---|---|---|---|---|
| **D-G6-01** | G6 scope 双口径：原始主设计最小集 **C17+Rust+JS/TS**（JS/TS 非 LLVM）vs 当前 S1 **C17+Rust+MoonBit**（条件）；用户级 A/B 选择未闭合 | [主设计 §6.5](../designs/v29-multilang-cordis-agent-2026-12-09.md)、§13（G6 行）、§13.4（G6 写域含 `js/**`）、§16（完成定义第 3 条）；[HC §13.2](../designs/v29-cordis-harness-contract-2026-12-26.md)；[deep plan §0](../plans/v29-g6-deep-plan-2026-12-28.md)；[audit §8.2](v29-g6-baseline-audit.md) | 决定 G6 能否 PASS 及 PASS 标签；A 口径下 JS/TS S1 NO-GO 使 G6 只能 NO-GO/BLOCKED；B 口径下必须标 G6-S1 并写明原最小集未满足 | G6-1-01 记录 B 为当前实施口径，并取得用户对 A/B 的明确选择（或明确接受 G6-S1 标签）；文档同时写明 A 未满足；若选 A，先做架构/范围变更决策，不得用 C/C++ 替代 JS/TS | `OPEN`（B 已记录；A 未满足；用户 A/B 选择未取得，见 §2.2 O-01） |
| **D-G6-02** | parser-v2 未关闭：admission resolver 0.263 代 vs Wasmtime 52.0.1 内部 0.264 代；engine policy 要求 G6 正式证据前关闭 | `v29/wasm/pgagent_wasm/runtime_manifest.json:28`（`parser_coordinate`）；[audit §3.2](v29-g6-baseline-audit.md)；[engine policy](../designs/v29-engine-version-policy-2026-12-27.md)（parser-v2 与 G6 排序）；[D-ENG2-03/04](v29-g5-deviation-ledger.md) | 混合代际不能作为 G6-1/G6 PASS；0.263 对 import-only component 有 panic 风险；parser-v2 未闭合时 G6-1 gate 必须 PENDING | resolver 升 0.264 同代；锁定 matching `wasm-tools` 版本与 binary digest；additive migration 注册（当前下一可用版本 25；engine policy 文中 “migration 17” 为写作时口径，17 已被 stream 占用）；manifest/digest/profile/probe/guard 同步；`g5h` 两轮 exact accept；旧 G5 回归不变 | `RESOLVED`（R-02） |
| **D-G6-03** | packaging staging 未闭合：clean-clone 缺 supported “pinned SQL/control + fresh library” 路径；`_package_ready()` 仍要求 generated SQL 与 pinned SQL digest 相同 | [packaging preflight](v29-g6-preflight-packaging-report.md)；`v29/tests/test_g5_executor_registry.py:61-80`；[audit §8.6](v29-g6-baseline-audit.md) | clean-clone 安装/重放可能因 package 缺失后重建 generated SQL 而失败；若靠放宽 digest 或改 pinned SQL 绕过，属于越界 | 建立 pinned SQL/control + fresh library 的受控 staging（或等价脚本）；clean-clone install/replay/restart 全部通过；shared `pgembed` prefix 无写入；generated SQL 仅作兼容性检查，不作为唯一路径；`test_g5_executor_registry` 走 supported staging | `RESOLVED`（R-03） |
| **D-G6-04** | C17/Rust/JS 正式语言树缺失；MoonBit 现有树是 raw preflight guest（`input` 拼接 `":g6"`），不是 envelope-v1 guest | `v29/wasm/languages/` 仅 `moonbit/`；`v29/wasm/languages/moonbit/guest/impl/impl.mbt`；[audit §4.1](v29-g6-baseline-audit.md)；[H5c report](v29-h5c-moonbit-landing-report.md) | G6-2/G6-3 无法进入；fixture 或 MoonBit raw preflight 不能替代正式 envelope guest；G6 不能产生正式 live 证据 | G6-2 新建 C17/Rust 正式树并实现 envelope guest；G6-3 新增 MoonBit envelope 模式且保留 H5c 文件/字节；JS 树仅在 verdict GO 且 scope decision 后创建；每树具备 toolchain lock、build script、两轮 digest、zero import、live gate | `OPEN`（O-04） |
| **D-G6-05** | `harness_dispatch` 8 lane 是 fixed-response test fixtures：guest 忽略 `input`，不解析真实 Harness request；fixture gate 246 不是 envelope guest 证据 | `v29/tests/fixtures/harness_dispatch/README.md` §1、§1.1；`manifest.json`（`business_output.canonical_json` 固定 `value:1`）；[audit §4.2](v29-g6-baseline-audit.md)、[audit §1.1](v29-g6-baseline-audit.md)（246 cases） | 能证明 Host/G5 路径、replay 与故障分支；不能证明 C17/Rust/MoonBit 能消费 canonical request；G6 live 证据不得引用 fixture normal lane | 正式树必须解析真实 request 并消费 `call.input`；fixture 仅保留 R1/R2 回归；matrix 明确区分 fixture evidence 与 formal-tree evidence；live gate 使用正式树与 `v29/wasm/vectors/**` | `OPEN`（O-05） |
| **D-G6-06** | JS/TS jco 在当前 S1 合同下 **NO-GO**；S3/deferred 为 **INCONCLUSIVE / 未评估**；不得用 C/C++ 替代 | [JS preflight](v29-g6-preflight-js-report.md)：component 973,588 B（14.856×）、envelope 1,298,753 B（1.239×）、StarlingMonkey table 7,712（7.53×）、6/6 两轮构建不一致；[preflight summary](v29-g6-preflight-summary.md)；[audit §6](v29-g6-baseline-audit.md) | 原始 A 口径直接不可 PASS；B 口径需 G6-S1 标签；不得创建假 JS 树或静默删除 JS 语言 | G6-3 形成正式 `docs/reviews/v29-g6-js-ts-verdict.md`，记录 S1 verdict、S3 状态、工具链/尺寸/确定性证据；若 GO，先有新架构决策并按 G6-2 同等 gate 建正式 JS 树；若 NO-GO，scope 必须明确允许 S1 无 JS 且文档写明原最小集未满足 | `OPEN`（O-06） |
| **D-G6-07** | 文档漂移：R2 conformance 第 51 行仍写 “no R2 PASS”，与第 3 行 “R2 PASS ACCEPTED” 冲突；G5H conformance matrix 仍写 S1=C17+Rust、MoonBit NO-GO；engine policy 仍称 parser-v2 为 migration 17 | `docs/reviews/v29-g5h-r2-conformance.md:3,51`；`docs/reviews/v29-g5h-conformance-matrix.md:12,811`；`docs/designs/v29-engine-version-policy-2026-12-27.md:26,171`；[audit §1.3](v29-g6-baseline-audit.md) | 直接引用旧行会误报 R2/G6 结论；若用旧 matrix 语言集会与当前 S1 冲突；若按 “migration 17” 规划会与当前 catalog（17 已占用）冲突 | 在 G6 文档/ledger 中追加更正并链接原始文件；G6-4 文档一致性检查通过；不修改 G5H/R2/HL 历史行；engine policy 的 parser-v2 版本号以当前 catalog 口径重新记录 | `OPEN`（O-07） |
| **D-G6-08** | `g5h` 当前精确 `1–5,7–24`、probe 25；G6-1 若新增 additive migration（如 parser-v2 25），必须同步 profile/probe/guard/tests 并两轮 accept | `v29/migrations.py:252`（`G5H_REQUIRED_VERSIONS`）、`:10780`（expected）、`:10821`（`probe=25`）；[audit §2.1](v29-g6-baseline-audit.md)；[deep plan §2.1](../plans/v29-g6-deep-plan-2026-12-28.md) | 只加 SQL 不改 profile/probe 会产生假注册；profile 不精确会掩盖缺失版本；G6 证据必须使用 `g5h`，不得用 `g5`/`g8s` 冒充 | 若新增 migration：catalog/profile/probe 更新（25 → profile 含 25、probe 26），guard/manifest/ACL/owner 同步，两轮 `g5h` accept 的 applied/probe/cleanup 精确；旧 G5 证据不变；若不新增，保持 `1–5,7–24`/probe 25 并在证据中记录 | `RESOLVED`（R-08） |
| **D-G6-09** | **pre-existing** general repository contract 红灯：`test_contracts.py` 的 400 个 schema case 通过，但其静态 preflight 在 single psycopg2 loader 检查处失败；`v29/tests/_crash_child.py` 是已跟踪的 R2 crash helper，也 `import psycopg2` | 复现 1：`uv run python v29/tests/test_contracts.py` → 先打印 `[passed] v29 contract schema static checks; cases=400; coverage_rows=48; partition=5/8/35; vectors_pass=0`，随后 `static_preflight=fail reason=StaticCheckFailure`，exit 1。复现 2：`uv run python -c "from v29 import migrations; migrations._check_static()"` → `StaticCheckFailure: single psycopg2 loader violation: ['v29/migrations.py', 'v29/tests/_crash_child.py']`；检查点 `v29/migrations.py:1699-1707`；命中 `v29/tests/_crash_child.py:17` | 不是 G6-1 谓词项，不是 G6 引入，也不影响 G6-1 entry gate PASS；但它是 general repository contract 红灯，阻断“全部仓库测试 green”、更大范围 R2/final G6 回归声明，以及任何“无残留”措辞 | 在保持 single-loader 意图的前提下消除重复 loader 命中（例如把 crash helper 的 psycopg2 import 收敛到受控入口/契约允许的位置），然后 `test_contracts.py` 静态 preflight + `v29.migrations` 静态检查 exit 0；需要机器证据与文档同步，不能只用 prose 或豁免单 | `OPEN`（O-09） |

---

## 2.1 关闭记录（G6-1-05 追加）

关闭记录只追加，不改写 §2 的原行文本。每条都绑定 commit、命令、exit code 与 digest。

### R-02 — D-G6-02 parser-v2 关闭

| 项 | 值 |
|---|---|
| Commit | `da4ca258c780f2bb89fdd85eb6a2a46afc8cd639` |
| Parser coordinate | `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0`（与 engine 52.0.1 内部 0.264 同代） |
| Resolver binary | sha256 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`，`build_1_sha256 == build_2_sha256`（两轮相同） |
| `wasm-tools` | 1.264.0；binary sha256 `57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518` |
| Migration | 25 = `0025_wasm_parser_v2`，additive，依赖 step 14；`MIGRATION_CATALOG` max = 25，无 26 注册 |
| Guard manifest | `v29/wasm/pgagent_wasm/parser_ddl_manifest.json` sha256 `5971d391641f4f444164fcb322fcffabb37fc80589242a939996d6bcf2229a11` |
| Additive SQL | `v29/wasm/pgagent_wasm/sql/schema_v4_parser.sql` sha256 `8250b23ee089de58aec1e03f50ee3a1c060ae7301bb5a256feb08219cee047e1` |
| 回归 | `test_g5_resolver_pin.py` 122 cases pass（resolver sha256 与 expected surface digest 同 manifest）；`test_g5_expected_contract.py` 20 cases pass；`g5h` accept 两轮 exact（见 R-08） |

**附带 gate 证据修正（不是 parser-v2 新特性）：** `test_g5_executor_budget/firewall/role_audit/trust_chain` 原先把 `git diff HEAD` 当作“审查过的 parser-v2 重钉变更集”。parser-v2 提交后该 diff 为空，四个测试随即误报。G6-1-05 把它们改为同时比较 G6 基线提交范围 `b1f63b71109324407304b884832416cab2990860..HEAD` 与 `HEAD..worktree`，冻结路径含义不变。修复后重跑：trust_chain 129、budget 260、firewall 211、role_audit 109，全部 pass。该修复在 G6-1-05 doc/test-fix commit（parent `d7061ed9`）内，不改变 parser-v2 的实现或 digest。

### R-03 — D-G6-03 packaging staging 关闭

| 项 | 值 |
|---|---|
| Commit | `d7061ed918caa3c72eaef71440be1e0b51af70d7` |
| Pinned install SQL | sha256 `9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`（`v29/migrations.py` 常量与文件实测一致） |
| Pinned control | sha256 `32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` |
| Fresh library（实测） | digest `4049d3d7af63cfb684e107a96219e2ba83e0e90752fca466f9fb62f936c0eacb` |
| Source digest（实测） | `cbd919e4e112b01333733ff00245f32d388a8348a93779f044660bc0269c6dea` |
| Gate | `uv run python v29/tests/test_g5_packaging_staging.py`，56 cases live pass |
| Staging 方式 | absence-based package staging succeeded：pinned SQL/control + fresh library 组合，不要求 generated SQL 与 pinned digest 相等 |
| 隔离 | shared `pgembed` prefix `pgagent_wasm*` count 0；无 shared prefix 写入 |
| 安装结果 | applied includes 25；replay `[]`；`extversion=1.0.0`；restart smoke pass |
| 回归 | `test_g5_executor_registry.py` 154 live pass，走 supported staging |

### R-08 — D-G6-08 profile/probe 关闭

| 项 | 值 |
|---|---|
| `g5h` 精确集合 | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`（version 6 仍 deferred；25 由 parser-v2 加入） |
| Unknown probe | **26**；accept 期间以 26 作为未知更高版本探测并被拒绝，catalog 无 26 |
| Accept 两轮 | `uv run python -m v29.migrations accept --profile g5h`，两轮 clean scratch，exit 0，输出 `g5h_accept=pass applied=<上述精确集合> probe=26 cleanup=pass` |
| 时间戳 | `2026-12-28T04:06:29Z`、`2026-12-28T04:06:45Z` |
| 旧 G5 证据 | 未改写；旧 G5 回归计数见 matrix §4.1 |

---

## 2.2 未关闭项的当前状态与下一阶段

| ID | 当前状态 | 下一阶段 / 触发条件 |
|---|---|---|
| **D-G6-01**（O-01） | B 口径（C17+Rust+MoonBit 条件准入）已作为当前实施口径记录在合同 §2 与 matrix §2；原始 A 口径未满足；JS/TS S1 NO-GO；用户 A/B 选择未取得。G6-1 entry gate PASS **不关闭本行** | 用户明确选择 A 或 B（或明确接受 G6-S1 标签）。若选 A：先做架构/范围变更决策，不得用 C/C++ 替代 JS/TS；若选 B：在 G6-4 closeout 写明 A 未满足 |
| **D-G6-04**（O-04） | C17/Rust/JS 正式树仍不存在；`v29/wasm/languages` diff 自基线起为空；MoonBit 仍是 raw preflight | G6-2（C17/Rust 正式树）；G6-3（MoonBit envelope 模式，保留 H5c 字节）；JS 树仅在 verdict GO + scope decision 后 |
| **D-G6-05**（O-05） | fixture 246 仍是 fixed-response；matrix 已把它限定为 R1/R2 回归，不进入 G6 证据列 | G6-2/G6-3 的正式树 live 证据必须消费 `call.input` 并使用 `v29/wasm/vectors/**` |
| **D-G6-06**（O-06） | JS/TS S1 = NO-GO（尺寸/确定性证据已记录）；S3/deferred = INCONCLUSIVE；无正式 verdict 文件 | G6-3 形成 `docs/reviews/v29-g6-js-ts-verdict.md`；若 NO-GO，scope 必须明确允许 S1 无 JS |
| **D-G6-07**（O-07） | G6 文档已追加更正（matrix/ledger 与本合同 §9），旧 R2/G5H/engine-policy 行未改写 | G6-4 文档一致性检查；engine policy 版本号按当前 catalog 口径重新记录 |
| **D-G6-09**（O-09） | `test_contracts.py` 400 schema cases 通过，但静态 preflight 因 `_crash_child.py` 的 psycopg2 import 命中 single-loader 规则而红；pre-existing | 在保持 single-loader 意图下消除重复命中，使静态 preflight exit 0；在此之前不得声明全部仓库测试 green |

---

## 3. 不声明（not claimed）

- 不声明 **G6-S1 PASS** 或 **G6 PASS**，也不声明原始 G6 完成；
- 不声明原始主设计 C17+Rust+JS/TS 最小集已满足（A 口径未满足）；
- 不声明 D-G6-01 已关闭或用户已完成 A/B 选择；
- 不声明 G6-2/G6-3/G6-4 已启动或完成；它们仍 DEFERRED（G6-2 已具备重新准入条件）；
- 不声明 C17/Rust/JS 正式语言树已建立、MoonBit 已是 envelope-v1 guest、JS/TS verdict 已形成；
- 不声明“全部仓库测试 green”：`test_contracts.py` 静态 preflight 因 pre-existing 的 `_crash_child.py` psycopg2 loader 命中而红（D-G6-09）；
- 不声明 R2 PASS（`2c565132`）或 G5H 完成覆盖 G6；它们只覆盖各自范围；
- 不声明 H5c 落地等于 envelope guest；MoonBit 当前仍是 raw preflight guest；
- 不声明旧 preflight GO、fixture gate 246、direct `execute_step` 或 fixture lane 是 G6 机器证据；
- 不声明 production activation、冻结 SQL 修改、G5 ceilings 放宽、WASI/host import 启用、shared `pgembed` prefix 写入。

本台账允许声明的是：**G6-1 entry gate PASS（G6-1 entry closure，2026-12-28）**，其证据在 matrix §4/§5；`D-G6-02/03/08` 在 R-02/R-03/R-08 的机器证据下 RESOLVED。

---

## 4. 关闭所需证据

### 4.1 工件与最低证据要求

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
| D-G6-09 | single-loader 收敛补丁 + 静态 preflight 结果 | `uv run python -c "from v29 import migrations; migrations._check_static()"` exit 0；`test_contracts.py` 静态段 exit 0；400 schema cases 仍通过 | 本台账、matrix 风险 9、必要时的 test 说明 |

### 4.2 G6-1-05 实际取得的关闭证据

| ID | 结果 | 证据位置 |
|---|---|---|
| D-G6-02 | `RESOLVED` | §2.1 R-02；matrix E-G6-1-PARSER |
| D-G6-03 | `RESOLVED` | §2.1 R-03；matrix E-G6-1-PACKAGING |
| D-G6-08 | `RESOLVED` | §2.1 R-08；matrix E-G6-1-ACCEPT-A/B |
| D-G6-01 | 仍 `OPEN`（B 已记录，A 未满足） | §2.2 O-01 |
| D-G6-04/05/06/07 | 仍 `OPEN` | §2.2 O-04..O-07 |
| D-G6-09 | 新登记，`OPEN` | §2 D-G6-09 行；§2.2 O-09；matrix 风险 9 |

---

## 5. 变更记录

| 日期 | 变更 | 作者/阶段 |
|---|---|---|
| 2026-12-28 | 创建 G6 deviation ledger 骨架；D-G6-01..08 全部 OPEN | G6-1-01 |
| 2026-12-28 | G6-1-05：D-G6-02/03/08 在机器证据下 RESOLVED（R-02/R-03/R-08）；D-G6-01/04/05/06/07 保持 OPEN 并记录当前状态/下一阶段；新增 D-G6-09（pre-existing `test_contracts` 静态 loader 红灯，OPEN）；更新 not-claimed、关闭证据与结束状态 | G6-1-05 |

**结束状态：G6-1 entry gate PASS（G6-1 entry closure，2026-12-28）；3 RESOLVED（D-G6-02/03/08），6 OPEN（D-G6-01/04/05/06/07/09）；G6-2/3/4 DEFERRED；G6-S1 / G6 非 PASS；无 production activation。**
