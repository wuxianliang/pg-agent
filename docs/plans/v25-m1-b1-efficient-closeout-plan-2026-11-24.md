# v25 M1 B1 资源高效收尾（方案 1）实施计划

日期：2026-11-24  
状态：**深规划；OQ1–OQ4 已于 2026-11-24 经两轮双路 Oracle 批量裁决（本文 §3.6）；待 owner 按裁决修订 S/D 草案并签署 S。未实施、未运行 gate、未执行 Git 写入。**  
交付路径：`docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md`

## §1 摘要

先由 owner 签署 B1 验收合同 supersede（S），再按资源高效测试设计（D）§11，用一个独立 Python gate 驱动现有 Rust libtest driver，复用冻结语料、原 Python reference 和 typed comparator，跑通薄回放、五类历史负控和同一 Git tree 双 seed 的 L2 冻结验收。**旧验收机器先按逐文件清单退役、新 gate 冻结候选后，同 tree 双 seed 的两次完整执行与最终 receipt 均成立，才能在 S 标注新合同 B1 PASS。**（退役前置为 R2-Q2 双路裁决，见 §3.6；草案 D §11 原「PASS 后退役」顺序在签署前修订） 这次替换的是验收组织方式，不是五模块语义，不重跑旧 PREFIX→FULL1→FULL2，也不把新 PASS 追溯写进历史。B1 不启动 PG、不进 L3、不调用真实 provider；M0 与 A1–A4 冻结证据保持，M1 仍为 INCOMPLETE。

## §2 当前状态分析

### 2.1 授权链、证据口径与工作树边界

**授权链。** 2026-11-24 owner 在主 checkout 会话中选定「方案 1：签署 B1 验收合同 supersede、按资源高效测试设计 §11 实施 B1 收尾」，并明确指示「遇到分歧用 Oracle 来介入裁决」。据此：本文 §3.6 的 OQ1–OQ4 分歧点已按该指示于 2026-11-24 完成两轮双路 Oracle 批量裁决（Opus `claude-opus-5-5` + GPT `gpt-6.2-sol`，export 见参考索引），不再另设 owner 逐项检查点；S:3 的签署动作在 E0 执行时以本授权链为依据记录。AGENTS.md 的里程碑提交规则不授权任何非里程碑 commit；本文涉及的四个本地提交（签署、历史、WIP、closeout）在 E0 一次性取得 owner 的明确批准清单，push 任何分支都仍需届时单独授权。

本文的 W 侧事实均来自 2026-11-24 只读探针实测（下文【探针实测】标记），**不是实施时的现场状态**；本窗口可读主 checkout，S、D 和 v25 运行时代码经探针读取。W 相对路径均从以下目录展开：

```text
/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
```

- **【探针实测】**主 checkout 无 v25 运行时；所有实施、验前准备、实际运行和未来 Git 写入都在 W 的 `v25/m1-b1-closeout-2026-11-15` 上完成。W 探针时 HEAD 为 `9f39dcd`（2026-11-23 13:06，WIP preservation），前有 M0 冻结提交 `324ca73`；无 upstream、未 push。11/21 调查中的 `324ca73` 是历史快照，不是此次启动锚点。〔冻结任务上下文；探针实测〕
- **【探针实测】**W 唯一 tracked 修改是 `v25/tests/test_b1_helper_identity.py`，+56/−9，SHA-256 `636235…e66d`，mtime 11/23 18:38。11/23 execution 记录为静态检查、fresh 运行 **0 runs／0 cases／exit=null**（BLOCKED_FREE_FLOOR）。**【未知／执行时核对】**S:47 另称该 A 窗修改「已 fresh 复验 exit0、59/59」，与 11/23 记录冲突——可能指不同尝试或不同字节；OQ2 提交前须以 diff SHA 对上所称 59/59 运行的 receipt：同为当前字节则保留该成功观察，S:47 过期则以证据记更正，不得静默抹掉任一说法。探针时 free 为 **20GiB**，11/23 曾低至 6.2GB，均不可作为未来开跑时的磁盘值。〔探针实测〕
- **【探针实测】**retained PG 目录在探针时点未见，但探针核的是 11/21 计划中的拼写 `/private/tmp/v25-m0-pg-9vt2qfhf`；S:44/D:113 具名对象为 `/private/tmp/v25-m0-pg-9vt2fhf`（无 `q`，两代文档拼写不一致）。E0 须对**两个精确拼写**同时点复核（目录/postmaster/socket/lease，`ps`/`lsof`/`test -e` 输出哈希入台账）。不能证明是谁清理、何时清理，也不能证明历史 cleanup 成功。`PID369 UNKNOWN`、`PID926 birth reuse`、qid1907/r18f 历史未知仍各自保留。〔探针实测；`docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md` §3.5、§6.4〕
- **【探针实测】**当前状态是 **FULL1 FAILED（历史）／B1 UNVERIFIED／M1 INCOMPLETE**。`W/v25/README.md`（约 33KB）的状态行停在 11/18，不能替代 11/23 INCOMPLETE 记录或新 receipt。`b1_execution_plan.json` 仍为 `b1_acceptance=false`。〔探针实测〕

实施开始时复核 W 物理路径、分支、完整 HEAD、暂存区、tracked/untracked 和实际 free，并读取 S/D 原件（签署前按 §3.6 裁决完成 S/D 文本修订）。**【未知／执行时核对】**若现场已前进，先区分已合法消费的步骤、当前未决责任和本计划不再适用的差分；不得切回旧 SHA、覆盖现有内容或借主 checkout 结果给 W 背书。

### 2.2 合同谱系：终止、保留与不进入本计划的工作

下表是 scaffold 对 S/D 的直接记录，不是对 W 原件的新核查。〔探针实测〕

| 权威 | 生效后的处理 |
|---|---|
| **S**：`W/docs/reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md`，6 节、6,278B | **签署只改 S:3 状态行**，无独立签名字段。S:51：签署 → D 生效 → 按 D §11 实施。S:8 依据 11/21 根因计划 §3.6 的“用户明确扩大范围”条件；本文不替 owner 行使该条件，不把草案当作已生效。 |
| S §2 终止面 | 终止旧 284 命令／607 义务／6,679 断言的逐批合取；终止 fresh PREFIX→FULL1→FULL2、每批闭包复制及 capture/check（9,890 cache + 2,155 tracked + 103 drafts + 434 external）、每批 fresh cargo home、PTY→READY→issuer02→receipt-pin 资格链，以及旧 18GiB 启动门／13GiB Guardian／8GiB floor／6GiB scratch／4GiB sampled RSS／14,400s outer。11/23 P2–P6 未达，历史仍为 INCOMPLETE。签署后，其“继续所需条件”不再是新路线的执行依据。 |
| S §3 保留面、S:22、S:28–29 | M0 COMPLETE 冻结基线一字节不动；A1–A4 PASS 只引用原 receipts，不重跑、不迁移；保留 6,634 语料、30 golden、3 mutants、6 overlays、typed comparator 实质语义、五类历史负控和 D §3.13 case-family 表，遵守 AGENTS。新合同通过前不改状态；通过后也不改判旧 FULL1。 |
| S §5 挂账 | retained PG；PID369/PID926；qid1907/r18f 历史未知；helper-identity A 窗 tracked 修改。OQ1/OQ2 只决定各自处置，不以 B1 PASS 批量销账。 |
| **D**：`W/docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md`，12 节、10,122B | §3 用 Git tree、共享 offline build/cache、同 tree 双 seed 替代旧批次机制；§4 私有、限额 receipt；§5 单文件 B1 gate；§10 退役与保护；§11 实施顺序；§12 开放问题。 |

**【直接观察】**D 的金字塔为 L0 合同单测 **<10s/family、<100MB**；L1 语料回放 **<10min、<2GiB**（PGNUM 24,672 经 `m1_pgnum_gate --replay`、B1 6,634+30、journal 762）；L2 每 stage 一次冻结活动、同 tree 双 seed、**≤30min、evidence ≤512MB**；L3 **≤1h、RSS ≤1GiB**，仅后续涉及 DB/进程触点的 stage。全局 pre-start free **<4GiB 拒绝启动**。B1 只执行自己的 L0/L1/L2；引用 A 段证明，不新增 PGNUM、journal 全量或 L3 批次。`pgnum_as_helper` 使用冻结 PGNUM_CONTROL 单点，不等于重跑 A4。〔探针实测〕

**【推论】**应做定点替换，不做通用 runner 重构。11/21 调查确认昂贵验收反复发现本应在轻量真实 consumer 路径发现的接线缺口；11/21 critique 又确认，重写多层资格摘要就可能引入新的顺序或循环错误。本方案保留真实 consumer 和负例，删除不再授权的资格编排，不翻译或仿造旧 FULL。总计划 §3.6 的继承回归闭集保留在其适用里程碑，不作为这个纯 B1 子关卡的附加 PG 批次。适用范围在签署核对时明确；如签署原件与此不符，停止，不自行宣告豁免。〔`docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md:7-26`；`docs/reviews/v25-b1-closeout-root-cause-plan-critique-2026-11-21.md:19-68`；`docs/plans/v25-rust-control-pump-2026-11-06.md` §3.6、§4.4；探针实测〕

### 2.3 代码、语料与现有执行面

| 冻结事实【直接观察】 | 设计后果 |
|---|---|
| W 的 `v25/rust/` 约 524K，workspace 为 `crates/pump` + `crates/backend-launcher`，edition 2024、rust-version 1.96；`v25/rust/target` 不存在，无预构建 pump binary。五模块是 `crates/pump/src/{descriptor,schema,tool_results,tool_pages,renderers}.rs`，依赖 A2 codec；无逐模块 Cargo 测试文件，有 9 个 integration test。〔探针实测〕 | 必须有显式离线构建前置；不改五生产模块、不造产品 CLI。descriptor v1/v2 与 digest、封闭 schema、result envelope/content/budget、page、approved renderer/digest 按原合同检验。 |
| `v25/rust/crates/pump/src/main.rs:1-4` 只打印 `SKELETON_STATUS` 并 exit 2。`v25/rust/crates/pump/tests/b1_contract_driver.rs:388-415` 是 `#[ignore]` 的 `b1_contract_stream`，`:139-377` 按 `op` 进五模块。`v25/rust/crates/pump/tests/a2_contract_driver.rs:140-171` 的非 ignored `replay()` 是文件驱动先例。〔探针实测〕 | 用真实 libtest executable；不能把 skeleton 的 exit 2 当作回放结果，也不能靠裸 `cargo test` 的绿灯证明 ignored stream 被执行。 |
| `v25/run_checks.py:269-270` 非 M0 → `milestone_not_implemented`；W 无 v25 级 B1 runner。现有 22 个 `test_b1_*.py` 为独立脚本，`v25/harness` 有 26 个 `m1_b1_*`。〔探针实测〕 | 新入口只有 `v25/tests/test_b1_contract.py`；不改 M0 runner，不在退役前把旧 22 个脚本当作新合同的命令闭集。 |
| `v25/gate/` 约 31MB；`scenarios_m1.json` 28,729 行；`b1_input_catalog.json`：unique=6,634、golden=30、concrete=903（832+71）、leaf=5,731、obligations=607、assertions=6,679；`v25/vectors/` 131MB，其中 v6 109MB。〔探针实测〕 | 6,634 + 30 是新验收的语料执行口径；607/6,679 保留为历史索引，不复活旧逐批合取。31MB 是候选清查范围，不是批量删除目标。 |
| `b1_resolution_overlay.json` 精确六项：`RESOURCE.004`、`RESOURCE.009`、`ORDER.DUPLICATE_FIRST_POSITION_LAST_VALUE`、`ORDER.DUPLICATE_VALID_OVERWRITES_INVALID`、`ORDER.NO_DUPLICATE_REVERSED`、`ORDER.CODEC_INVARIANCE`，原状态均 `EXECUTION_REQUIRED_NOT_CLOSED`。〔探针实测〕 | 必须有六个实际执行见证；保留原状态作为历史，不用改 JSON 状态替代执行。 |
| `v25/harness/m1_b1_catalog.py:15-54` 从索引和六个固定 casefiles 装载，要求恰好 6,634 unique。六文件在 `prompt-exports/v25-m1-b1-*` 下，包括 `source-draft-20261110-01/final/cases/concrete-cases-02.json`（7.5MB）和 `requests-increment.json`（14MB）。`v25/harness/m1_b1_suite.py:75-129` 的 `replay_chunk/run_cases` 使用 64-case 分块、integer profile 0/4300。〔探针实测〕 | 复用装载和分块语义，不扫描目录碰运气、不从旧输出重建缺失输入。装载闭包不止六 casefiles：authority/coverage/matrix/page_bases/leaf_mutations/leaf_original_expected 及 RESOURCE.004 的 authority/provenance 件同为 pinned 输入，manifest 逐项绑定，未提供的文件名不猜。 |
| `v25/harness/m1_b1_contracts.py:33` `strict_json` 拒重复键，`:45-57` `typed_equal` 精确类型/键集/长度/序，`:96` `original_fields` 要求冻结期望 ⊆ 完整 reference，`:139-150` `compare_one`，`:152-165` `read_responses`。`v25/harness/common.py:86-89` 的 canonical 参数为 `ensure_ascii=False, sort_keys=True, separators=(',',':'), allow_nan=False`。`v25/harness/m1_b1_reference.py` 是独立字节观察子进程，使用不变的 Python 实现。〔探针实测〕 | Rust/Python 对同一请求字节独立产生结果，再比较。禁止用 Python 的宽松 `==`、重新序列化后才验原始字节或用 Rust 输出作 oracle。 |
| S:28/D:45 写 “`normalize.py` typed comparators”，但 `v25/harness/normalize.py:549-560` 只收 `v25-normalized-capture`；其入口为 `verify_raw_capture`、`normalize_capture`、`apply_deltas`、`compare_captures`，有 `broad_ignore_forbidden`，W 无公开泛型 `same()`。〔探针实测；`docs/plans/v25-m0-baseline-2026-11-07.md` §4.6〕 | 这是草案命名偏差，不是改 M0 normalize 的理由。偏差台账具名登记；OQ4 决定保留还是经裁决迁移真实比较资产。 |
| `v25/harness/m1_b1_mutants.py:13-26` 三个 SITES（`target_mutation` 在 `:23-26`）：`strictJ_global` → `tests/b1_contract_driver.rs`；`pgnum_as_helper`、`schema_sort` → `src/schema.rs`。补丁点唯一（`b1_mutant_single_rebased_site`）；通用检出判据在 `:29-36`：只有 `compare_one` 报语义 `ContractError` 才算检出，资源 `Unverified` 不算；`:168-171`、`:197+`、`:414`、`:488` 指向 `pgnum_as_helper` 的冻结 PGNUM_CONTROL 路径，该控制是**两角色**：正控 `EQUIVALENCE_POSITIVE_NOT_DETECTION`（正常与 mutant comparator 双 exit 0，mutant parity 须过 `compare_one`）+ 负控 zero-case（正常 0、mutant comparator 1，经 `pgnum_semantic_mismatch` 要求 mutant 仍 `ok=True`、字节完好、语义不同）。〔探针实测；critique 实证〕 | 不能把编译失败、跑错 test、空输出、解析错误、超时当作杀死 mutant；必须在约定差异点证实 comparator 有区分力。单 case 检出规则只适用 `strictJ_global`/`schema_sort`；`pgnum_as_helper` 按两角色控制执行，不得简化成单 case 规则。 |
| pump 全仓 35 个 `#[test]`、11 个 `#[ignore]`、24 个非 ignore；B1 系为 20/8/12。`v25/gate/b1_build_profile.json` 的 `native_tests` 为 5 targets、19 个具名 + 3 个 normalization unit tests；`v25/harness/m1_b1_suite.py:136-152` 经 `--include-ignored/--ignored` 执行。〔探针实测〕 | “16 个非 ignore”已被推翻。正式集合取 profile 中的具名测试，不从源码计数推断覆盖，也不把 stream 的运行次数并入 native 计数。 |

### 2.4 离线缓存、未跟踪工件与现场假设

**【直接观察】**A1 指定的 `prompt-exports/v25-m1-a1-20261109-01/cargo-home` 已不存在。探针看到四份存活副本，125 crate 集合 aggregate SHA-256 为 `ab9104f7be8d3295efd4aa9da9c5aa6e61afad29edafe16d3ff2258fc2b2f188`：

| W 相对路径（共同前缀 `prompt-exports/`） | 快照 |
|---|---|
| `v25-m1-a2-20261109-01/candidate-01/cargo-home` | **首选**；298M，125 个 Cargo.toml 全解包，`registry/src` 约 185M |
| `v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home` | 298M，保留，不自动切换 |
| `v25-m1-b2-process-api-probe-20261111-01/cargo-home` | 36M，部分解包 |
| `v25-m1-b2-process-api-probe-20261111-02/cargo-home` | 89M，部分解包 |

验证语义为 `v25/harness/m1_build.py:56-82` 的 `cache_inventory`（逐包 archive SHA 对 `Cargo.lock` checksum，并核 sparse-index cksum），`:295` `a1_cache_drift`。A2 receipt 有 `cache.packages[]`、`dependency_manifest_sha256=00724671…`、`archive_manifest_sha256`、`packages:125, files:7997`。旧接入面为 `v25/harness/m1_b1_outer.py:1508-1517 --prepared-cargo-home` → `v25/harness/m1_b1_build.py:51-64`，用于定位绑定语义，不是新 gate 的调用依赖。〔探针实测〕

**【直接观察】**未跟踪文档中具名者是两份 S/D、三份 11/23 review、一份 11/23 plan、两个 11/16 JSON candidate；scaffold 的 OQ3 简写漏列了那一份 plan。另有根目录 `declared=_declared_negative_link(p,RUN,metadata);need(...)`，11,091B，mtime 11/20 17:47，为 Python 脚本，docstring 为 “Postterminal full delivery membership/capture; no runtime predicates, no acceptance”，S §5/D §12 均未列。`prompt-exports` 21G（scaffold 记录 1,279 顶层条目），`prompt-exports-archives` 13G；分类、压缩、迁移与清理全部另案。〔探针实测〕

## §3 设计

### 3.1 授权、状态和冻结身份

**制度边界。** 签署前只核对材料、权限和待决项；不实施 gate、不借“验前”执行旧合同。S/D 是未跟踪草案：签署前先按 §3.6「签署前修订清单」改正其文本（比较器名称、§5 两行、身份条款、退役顺序等），修订审定与 S:3 签署动作分开；不发明 S 签名字段，但签署的 S/D 字节身份（路径 + SHA-256 + 授权引用 + 签署时间 + 签署 commit 关联）入 receipt 与台账，明确所签是哪一份修订后文本。OQ1–OQ4 已于 2026-11-24 经两轮双路 Oracle 裁决完毕（§3.6），其不可逆分支按本文顺序与授权执行。凡涉及 WIP、签署提交、删除或 push，明确区分授权，不从“同意新合同”推导其他权限。

| 状态 | 进入条件 | 可写状态 |
|---|---|---|
| `UNSIGNED` | S:3 未签 | 保持 `FULL1 FAILED / B1 UNVERIFIED / M1 INCOMPLETE` |
| `SIGNED / PREPARING` | S:3 已由 owner 签署，核对 S:51；相关裁决已落文 | 记录签署和实现进度；不得写 PASS |
| `CANDIDATE / L2_RUNNING` | 退役已完成、identity manifest 冻结、入口/输入/负控/预算预检闭合 | 两个 seed 串行执行；中间结果不是验收 |
| `B1_PASS_NEW_CONTRACT` | 两 seed 必需项均绿、身份不漂移、证据封印和唯一 receipt 成功 | 在 S 以独立结果条目引用 receipt；不改 S:3 的签署事实，不回写旧结果 |
| `RETIRED / CLOSEOUT` | 上述 PASS 已证，保护集合与清理/文档核对完成 | 发布新合同结果并逐路径本地提交；M1 仍 INCOMPLETE |
| `INCOMPLETE` | 任一步不满足或中断 | 保留原错误、未执行集合和责任；不能跳到 PASS 或退役 |

**身份 = 逐路径 manifest（R2-Q1 裁决，Opus 路线）。** 不做候选快照 commit：AGENTS 无非里程碑提交条款；候选 commit 也无法闭合「最终 HEAD 子树 ≠ 候选子树」（closeout 必改 `v25/README.md`、退役也改子树），L2 失败后不能 amend（总计划 §5 禁止），只会堆叠多个 NOT ACCEPTED 提交。身份载体为**新增** `v25/gate/b1_identity_manifest.json`（合并吸收原基线的输入清单职责）：

- 有序 `(path, size, sha256)` 列表覆盖全部 identity 路径：新 gate、比较器三件套与 `common.py`、五模块源码与测试、`Cargo.lock`、消费的 gate JSON 与 profile；外加 `Cargo.lock` 摘要与**私有输入**＝装载器实际 `load_ref()`/`pinned()` 的全部外部件（6 casefile、authority/coverage/matrix/page_bases/leaf_mutations/leaf_original_expected、RESOURCE.004 的 authority 与 PROVENANCE 件、`b1_mutant_control_overlay_20261112.json`、cache/工具链身份），不把私有输入等同于六 casefile；完备性规则同样适用于这批树外输入。tracked 源依赖（v24 reference 闭包 7 文件：`v24/host/{__init__,canonical,descriptor,tool_schema,renderers,tool_results,tool_pages}.py`）按批准 commit/tree/blob + SHA-256 绑定，忽略目录私有证据按既有权威摘要 + 授权 receipt 绑定——哈希当前碰巧在场的字节不等于绑定批准修订。
- 完备性检查：`v25/` 下每个文件必须属于 include 或显式 exclude（`README.md`、receipt/构建产物、报告类文档），未归类即 FAIL——等价于整棵子树覆盖，同时不受 README 收尾编辑影响；复用 M0 `source_manifest.json` 的 `exclude_parts/exclude_names` 与 M0 §4.7「闭包外导入即 FAIL」机制。
- 输入角色映射：6,634/903/5,731 成员与 golden 30、overlay 6、mutant 3、native 19+3 的精确 ID/绑定从原冻结文件解析，不能根据计数自动生成；未提供的 golden ID、mutant 样本、overlay 角色及 native 选择器一律拒绝。
- 反自引用：manifest 内不写自身摘要，receipt 记 manifest 文件自身的 SHA-256；测试输出、共享 target 和私有证据目录不作为 payload 输入。
- 身份核验：gate 在每个 seed 前后各计算一次，四次必须相等——这就是「同 tree 双 seed」；运行期间无 Git 写操作、不创建 per-seed 树副本。不能仅以 manifest 相同证明执行面无漂移：各 seed 前后同时核 HEAD、index 与实际消费字节。
- closeout 提交后核验：每个 include 路径 `git cat-file blob HEAD:<path>` 的 SHA-256 必须等于 receipt 记录值；M0 段资产以 `324ca73`、A 段以 `9f39dcd`（或 E0 从各段 receipt 复核的精确 SHA）执行 `git diff --exit-code` 核验。
- 身份绑定原则：使用原 catalog 和原 receipts 的身份；确已冻结但原索引未承诺摘要的输入，须由原 accepted 工件或 owner 具名确认的映射绑定，不能哈希当前任意文件宣布它是冻结语料；禁止符号链接/越界或来自未声明模块的替代；两 seed 共享同一组身份，只校验输入绑定，不恢复 per-run source capture/check。
- D:23 签署前修订措辞：身份 = manifest 所列全部路径的有序 `(path,size,sha256)` + `Cargo.lock` sha256 + 私有输入摘要；receipt 记 manifest 自身 sha256；include/exclude 完备性；四次数值相等为「同 tree 双 seed」；closeout 后逐路径 blob 核验。

上述 Git 子树之外的输入（`prompt-exports/` 六 casefile、消费的 `v24` Python/reference 闭包、解释器与工具链、cache/构建产物）全部入 manifest 的私有输入条目，按上节的绑定原则核验。

**提交顺序（四个本地提交，全部需 E0 批准；无候选 commit）。** ①签署 commit：修订并签署后的 S + D（S:3 唯一签署编辑）；②历史 commit：4 份 11/23 记录（内容/秘密审查后）；③WIP commit：OQ2 裁定的 helper-identity 保史提交；④closeout commit：唯一完成提交，含退役删除、新 gate、manifest、README/matrix/ledger/Result 与 S 的 B1 PASS 注记。退役在 L2 **之前**执行（R2-Q2 裁决，见 §6.1），用非递归 `rm -- <file>`（owner 签字精确路径；不用 `git rm`——它会把删除立即暂存，与未暂存到 closeout 及 `git diff --cached` 清洁核验冲突；tracked 文件可自 git 恢复），退役删除保持未暂存直到 closeout commit；候选 seal 前清除的是执行面中的**歧义**，不是他人的文件；helper-identity 保史按 OQ2 先行。未获授权的提交一律不做；push 届时单独授权。

**具名回退（GPT 路线，原样保留）。** 若 owner 或审阅方要求 receipt 带 commit SHA 以便 checkout 复跑，或 manifest 完备性分类在 W 无法实现，改回候选快照 commit：owner 明确授权后在 W 指定分支按路径落一个标 `CANDIDATE / NOT ACCEPTED` 的本地 commit（纳入退役后闭包与规范输入；非里程碑、不含 PASS、不 push），receipt 记候选 commit、根 tree 与 `HEAD:v25` 子树两种 OID；最终提交除预列报告差分（README/matrix/ledger/S 注记，且须确认其非 gate 实际输入）外须与候选一致，仍保留逐路径 blob 绑定核验。D:23 若按此回退，修订措辞照第二轮 GPT 建议原文：「L2 绑定由基准 HEAD 与显式候选路径集（含删除）在隔离 index 中生成的候选 v25/ 子树 OID、Cargo.lock 摘要及树外规范输入摘要；候选子树不要求为当次 HEAD 的子树。两 seed 执行字节须与候选一致，最终提交除预列报告差分外须与候选一致。」receipt 在该路线下始终绑定退役后实际跑过的候选；不将旧证书移绑到新 tree，不伪称最终树 OID 与受验 OID 相等。

### 3.2 单文件 gate：入口、所有权、阶段

**组件。** `v25/tests/test_b1_contract.py` 是同步、独立、exit-code 脚本。唯一父进程拥有 deadline、证据目录、子进程组、构建产物引用和最终 receipt 写权；Rust driver、Python reference、Cargo/native tests 均是有界子进程。一次只运行一个消费者或构建任务，避免并发污染 RSS、磁盘和顺序。没有后台守护、PTY 或第二套 M0 runner。`__init__`、import 阶段不启动测试、不建目录、不打开数据库。以下 CLI 是**拟实现接口**：

| 模式 | 输入及行为 | 成功语义 |
|---|---|---|
| `--phase replay --seed 0` 或 `--seed 25` | W 根、fresh evidence-dir、预构建 driver/经校验构建记录；完整 6,634 + 30 回放及指定 overlays 的基准输出；可在封候选前迭代 | exit 0 只表示该次 L1；`b1_acceptance=false` |
| `--phase controls` | 同一真实入口、合成输入、五类负控及每类正控，**外加 native 19+3 与三 mutant 预检**（须 `--build-record`，使 E4 退役前可执行 E3 全集）；不依赖旧资格链 | exit 0 只表示五类按约拒绝、正控通过、native/mutant 预检全绿；`b1_acceptance=false` |
| `--phase l2 --seeds 0,25` | 只接受固定顺序和两个完整 seed；预构建基准 driver；父进程执行完整具名集合，不支持 `--only` | exit 0 才可能签发 `b1_acceptance=true`，并须经 receipt 验证；子阶段 exit 0 不可替代 |

**Gate 内部分块。**

1. **准入。** 核对模式/参数、W/分支、free、owner 授权及新合同身份；L2 核对已冻结 HEAD。明确解析 Python/uv、稳定 rustc/cargo、共享 `CARGO_HOME` 与 target 目录。剥离 provider、`PG*`、未批准 `V24_*`/`V25_*` 及 ambient Cargo/Rust/Python 注入，关闭 uv 环境文件和联网解析；只重新注入具名紧需配置。沿用已验证的离线/网络拒绝能力，不把 `--offline` 单独当成子进程无网络证明；缺能力判未验证。无 PG DSN、PG socket 例外、真实 provider、L3。
2. **冻结输入装载。** 按 §3.4 的 loader 顺序先通过语料 loader，再做主 source/候选校验；W/授权、路径安全、预算和禁止联网属于更早的独立准入，不与这个历史顺序冲突。装载后按稳定 ID 建索引；核对 6,634 unique、903 concrete（832+71）及 5,731 leaf、独立 30 golden、3 mutants、6 overlays 和 D §3.13 case-family 精确成员。各 case 必须有来源和比较职责；缺、重复、错分族、未声明覆盖全部拒绝。未提供的 golden ID、mutant 样本 ID、overlay 角色及 native 选择器从原冻结文件解析，不能根据计数自动生成。
3. **驱动绑定。** 基准 executable 从指定 Cargo 构建的实际 target 产物识别，记录 executable SHA、workspace tree、Cargo.lock、features、工具链、缓存身份；要求唯一对应 `b1_contract_driver` 的 libtest executable，不能 glob 取“最新 target”或回退 skeleton。L2 只消费与自身冻结输入匹配的构建记录。native 与 mutant 需要的其他构建均离线、同锁、纳入预算和执行清单。
4. **Seed 经理。** 建议固定 `0,25`（取自总计划既有种子空间；不是声称 D 已规定这两个值）。每个 seed 完整执行同样的 L0、语料/golden、六 overlays、三 mutants、五类负控义务。`PYTHONHASHSEED` 在子进程启动前设置；用种子只改变**相互独立执行单元**的调度顺序，不改变语义数组顺序、原场景内部事件、case 归属、profile 或依赖。保留原 64-case 分组及 0/4300 profile，按 profile 分别运行独立 chunk 的 seed 顺序；不得为追求 seed 差异拆改一个顺序敏感用例。L2 对比基于原 case ID 的稳定结果集合，而不是把顺序错误归一化掉。
5. **汇总及封印。** 每个 seed 由父进程对比实际成员与预期成员，核查 stdout/libtest 具名结果而非只看 exit 0。最后比较两 seed 的语义结果和判定摘要；运行 PID、日志路径、耗时各自记录，不进语义等价。成员缺失、seed 未实际启动、或重用另一 seed 的 response 文件，均不能出具 PASS。

### 3.3 回放、原生测试、overlays 与 mutants

**回放数据流【设计，依据 探针实测】**

```text
m1_b1_catalog.py → b1_input_catalog.json + 六个固定 casefiles
→ 精确成员/角色核对
→ 沿用 m1_b1_suite.py:75-129 的 64-case / 0、4300 profile 机械
→ common.py canonical JSON+LF 请求
   ├─ Rust：b1_contract_driver::b1_contract_stream
   └─ Python：m1_b1_reference.py --requests-file --responses-file
→ 原始响应帧验证 → read_responses → compare_one
→ per-case 结果/角色/短摘要 → seed 结果 → 双 seed receipt
```

- Rust 使用原 env `V25_B1_REQUEST_FILE`／`V25_B1_RESPONSE_FILE`；响应通过 `create_new` 0600，单行紧凑 JSON+LF、≤16MiB/frame、≤512MiB total。父进程用 fresh 私有文件保存 canonical 请求，两个消费者读取同一请求字节，响应落不同的新路径。不把 driver 的“紧凑”擅自解释为另一套键排序要求：先按各自冻结字节合同验帧和边界，再用 `read_responses` 与 typed comparator；有明确 golden 字节期望的再精确比原 bytes。拒绝重复 ID/键、非法帧、缺 LF、缺帧或多帧、错误关联及超量，不为兼容先转码或删除字段。
- Python child 使用真实不变的 reference；原 profile 行为沿用 `m1_b1_suite.py:75-129`。`compare_one` 逐 case 核 Rust 行为和 Python 原观察，并按 `original_fields` 检查冻结期望对完整 reference 的约束；布尔不能抵整数、顺序不能被全局 sort、字段不能宽松投影。历史调查记录的 6,633 公共比较与 **RESOURCE.004 的原诊断角色**说明不能把所有 6,634 条强行塞进同一公共比较分支。每条仍有实际执行见证，按冻结角色断言，不能把诊断样本计为 skip。〔探针实测；`docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md` §2.3〕
- 30 golden 按冻结清单逐一执行并断言自己的原期望，分别报告 `corpus=6634`、`golden=30`，不能拿重叠的请求内容冒充缺失角色。六 overlays 用原绑定定位并执行六个具名义务；如引用基准 case，必须记录对应执行 ID、额外断言及实际证据，不能只数六行配置。不能根据案名猜 RESOURCE.009 或 ORDER 的比较字段；按原 resolution/case-family 输入确定，无法解析则候选不准入。
- L0 从 `b1_build_profile.json` 选择五 targets、19 个具名 + 3 个 normalization tests，保持原 `--include-ignored/--ignored` 选择语义。按实际列举的 test ID 对照 profile，防止 `--exact` 匹配 0 tests 仍 exit 0；按 family 核 D 的 L0 上限，不用总仓非 ignore 数量代替。
- **Mutants**：在私有、可回收的 scratch 中逐个构建最小 Rust workspace 副本。唯一文本匹配后应用冻结 SITES 中的一处补丁；每个 mutant 使用独立 `CARGO_TARGET_DIR`，与基准产物隔离，但共享同一已核 `CARGO_HOME`。保留复制前基准身份、目标文件前后摘要、唯一替换计数、三个 mutant build/driver identity。基准单 case 先通过；每个 seed 再在相同样本上运行对应 mutant，由 `compare_one` 在已冻结差异点抛**语义** `ContractError` 才记 `detected`。`pgnum_as_helper` 必用冻结 PGNUM_CONTROL 的**两角色**语义（`b1_mutant_control_overlay_20261112.json`：正控 `B1.DRAFT03.HELPER.float_1` 为 `EQUIVALENCE_POSITIVE_NOT_DETECTION`，正常与 mutant comparator 双 exit 0、mutant parity 须过 `compare_one`；另有负控 zero-case：正常 0、mutant comparator 1，经 `pgnum_semantic_mismatch` 要求 mutant 仍 `ok=True`、字节完好、语义不同）——单 case 检出规则只适用 `strictJ_global` 与 `schema_sort`；该 overlay 及其 legacy 引用列为受保护输入（§3.6 修订清单⑦），不落入 gate/ 退役面，不得以其它容易失败的样本替代。三个 mutant 可在同一次 L2 内各构建一次供两个 seed 使用，两个 seed 各实际执行，不复用判定。不得在 W 的候选源文件原地打补丁。**这是 mutant 专有的最小隔离，不是 per-layer/per-seed 验收闭包复制**；签署核对如发现 D 明令禁止该隔离，则先具名解决与原 mutant 机制的冲突，不能偷偷免掉 mutant。〔探针实测〕
- **资源形状**：载入一次冻结 catalog/index；回放按 chunk 顺序处理，完成一块才进入下一块，内存和原始临时输出不随总 case 数堆积。保留核验摘要、每组精确成员证明、首错和必要原始证据；正常临时帧按原读完/校验后回收。禁止先超预算再删文件“补合规”。冻结输入原件不搬、不改，缓存不用每批复制。

**共享 cache 选择。** 首次绑定首选 A2 存活副本及可追溯的原 receipt，确认实际 Lock 与已核 Lock 对应、必要完整摘要可读、路径可用；冻结只认完整值，不把 `00724671…` 当可比较摘要。已核且 Lock 未变化，不为每个 seed、build 或 gate重扫 125 包。**仅 `Cargo.lock` 改变才进入重新核验流程**：在候选冻结前用 `m1_build.py:56-82` 规则逐包核对并记录新依赖 manifest；未获批准的依赖差异、checksum/index 不一致、已知缓存漂移均 fail-closed。路径失踪或缺离线依赖为未验证；不联网补齐、不逐个试剩下副本直到跑绿。若首选不可用，须先记录并以原证据重新确认具名替代的对应关系，不能宣称沿用同一实际 cache。lock 不变≠cache 不变：L2 窗口内将 cache 目录置只读，或逐 seed 边界核 manifest 的 cache 身份条目/实际消费字节，四次数值相等的身份检查才有意义。〔探针实测〕

### 3.4 五类历史负控：原样保留故障类别，验证实际 consumer

以下五类名称和故障注入保留 S:29 原意。**“原样”要求保留故障输入、拒绝原因或顺序断言，不要求让已经终止的 PTY、accepted adoption 或旧 FULL 回来。** 实施前从已记录的历史原件解析原 fixture 和预期拒绝，表中是它们在新 gate 的接口落点；原入口在 W 已消失或实际语义不符时，须用具名兼容说明获得确认，不能把一个自写“总是失败”的函数称为历史负控。〔探针实测；`docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md` §3.4、E10/E12/E16〕

| 必保类别 | 负控与通过证据 | 正控及边界 |
|---|---|---|
| **pretty JSON→canonical+LF reader** | 同一个合法对象，给实际 canonical reader 喂 pretty JSON+LF；必须在原始字节边界拒绝，不能在比较前把它重编码成 canonical。 | 同对象的 canonical+LF 原帧通过；拒绝原因不是语义字段缺失。 |
| **pin dict→path 接口** | 在真实文件 reader 的 path 入口把合法 pin 描述 dict 当路径传入；必须在打开前类型拒绝，不得 `str()` 强转后靠找不到文件来通过负控。 | 用该 pin 对应的实际受控路径读取同一内容，绑定摘要通过。 |
| **bytes→JSON `same()`** | 保留这个历史类别名。将原 bytes 送到 JSON 值比较边界，要求明确拒绝类型域错误；不能让“两个 bytes 恰好相等”变成 typed JSON 相等。W 没有 `same()`，不得新增同名公共 API 或改 `normalize.py`。新 gate 的 JSON 输入边界调用真实 typed comparator，先验证 JSON 值域；控件通过这个与正路径共用的边界。 | 原 bytes 经严格 parse 后，把合法 JSON 值交同一比较边界；另断言不同 JSON 类型不被合并。 |
| **accepted=false 自锁** | 从冻结输入资格负例传入原形状的 `accepted=false`，在实际接受状态的消费边拒绝；无 child 启动、无 PASS；不得翻转原 pin 或借口头批准放行。这里只检验冻结输入资格，不恢复旧 per-run adoption。 | 使用经批准、字节合法的正控输入，走同一消费边；验证未绕过资格检查。 |
| **loader 前置顺序先于主 source 检查** | 对同次合成调用同时布置可辨识的 loader 错误和主 source 错误，首错必须来自 loader，并观察主 source 检查未被调用；不能靠特制 exit 码模拟顺序。 | loader 正常后，同一被损坏 source 必须被实检并拒绝；两端正常时通过。W/路径/容量的初始准入不在这里的“主 source 检查”之内。 |

每类证据记录输入 ID/摘要、真实消费边、期望/实际拒绝分类、子进程启动事实及正控结论。预期拒绝由父 gate 判定成功；任意未预期拒绝、正控失败、控件未触达目标均为 FAIL。五类控件不得依赖将被退役的旧脚本作为唯一执行入口。

### 3.5 预算、证据、错误与停止纪律

**预算口径。** 原样保留 D 的 `<10s/family、scratch <100MB`、`<10min、scratch <2GiB`、`≤30min、evidence ≤512MB` 和 `<4GiB` 拒绝条件。D:14-15 已把 L0/L1 非时间量明确为 **scratch 用量**，不是待定指标；B1 不设 RSS 门（D 的 fixture RSS ≤1GiB 属 L3，B1 不跑）。唯一待定项是字节单位换算：封候选前按 owner 明确（MB 十进制/GiB 二进制）写入固定预算配置及 receipt；未明确不签发 PASS。

- L2 用单调时钟，**两 seed 合计 ≤30min**，不仅各自 ≤30min；从父 gate 准入计到最终封印，包含 native、必要 mutant 构建与执行、比较、清理/结算和 receipt 写入。基准 driver 是 D §5 的已构建输入，单独记录其准备时间和身份；不得把本应在 L2 内执行的检查转去准备阶段后计成当次通过。每个 L1 replay 严格 **<10min**，等于不通过；预留父进程可完成停止、必要清理和出具 incomplete 的时间。
- 启动前在实际证据/共享 target/scratch 所在文件系统核 free；任一相关卷 **<4GiB** 拒绝，不用 11/24 的 20GiB 快照替代。运行中接近或跌破 floor 停新子任务并收尾，不依赖删历史归档保通行。累计私有证据写入和峰值占用都受 **512MB** 约束，预留 receipt 空间；当前 chunk 临时帧、诊断、日志与保留副本均计入写入管控，不用轮转绕过上限。现有冻结语料与共享 cache 不计作新证据；新增构建/scratch 占用单报并纳入实际磁盘 floor，不冒称 evidence。driver 512MiB 协议天花板与 L2 512MB 证据政策是两回事；两者同时适用，较紧一侧先停。
- 证据根 `prompt-exports/v25-b1-<fresh-id>/`，目录 0700、文件 0600、O_EXCL/create_new，不允许已存在路径、symlink 逃逸或覆盖。逐块预写扫描，包含原 bytes、环境值、stdout/stderr 和异常片段；公开文档只放状态/数值/摘要。`first_error ≤1MB`，含稳定分类、阶段、原异常类型/cause/context 的可公开安全引用、真实 exit/signal、输出是否缺失/空/截断、相关 input 和有限诊断；仅剩一枚分类标签不算保全原链。参考 M0 的预写与中断纪律，不重用捕获层。〔探针实测；`docs/plans/v25-m0-baseline-2026-11-07.md` §4.2–4.3、§4.10–4.11；`AGENTS.md:65-71`〕
- **唯一最终 receipt**：单行 JSON+LF，`format`、`v`、`stage=B1`、`contract=new`、`identity_variant=manifest|candidate_commit`、manifest SHA-256 及有序输入身份（manifest 路线的验收身份；base HEAD/root tree 仅溯源可选项；候选 commit/root/子树 OID 只在 §3.1 具名回退路线出现，混合或歧义身份记录直接拒绝）、`outcome=pass|fail|incomplete|unverified`（pass→`b1_acceptance=true`/exit 0；语义 fail→false/1；中断/资源 incomplete→false/1；前置未验→false/2，含无法写 receipt 的已记情形）、签署记录（S/D 路径+SHA-256+授权引用+签署时间+签署 commit 关联）、W/branch、lock、外部冻结输入/构建/cache/工具身份、两个 seed 的实际项集合与摘要、精确 counts、执行 argv 的安全记录及退出、budget/high-water、日志 SHA、首错/未验项、前后身份检查。没有另造旧 receipt-pin。父进程出具后做严格单行读回核对；未知版本、缺字段、重复 receipt、或证据写失败均不得据此标 PASS。磁盘拒绝如发生在安全分配证据目录之前，只输出受限诊断及非零退出，不承诺硬写 receipt。

| 失败类 | 处理与停止规则 |
|---|---|
| free 不足、缺 toolchain/cache/离线强制证明 | `2 / UNVERIFIED`，记录阶段；不启动或停子任务，不补装、不进入下一阶段。 |
| 超时、scratch/证据预算超、运行中跌破 floor、证据写失败 | `1 / INCOMPLETE`，封锁新任务；仅保留有界证据。SIGINT/SIGTERM/timeout 停整个拥有的进程组并 reap；只清理本次建且身份已核的 scratch，不动历史和 retained 责任。 |
| cache checksum/index 漂移、source/build/input 身份变动 | `1 / INCOMPLETE`，冻结失败；不换缓存或重取摘要把差异变成成功。确为批准的 lock 变化先回准备，复核后开新候选。 |
| corpus/role/count/ID 集合不符、解析/帧/类型错误 | `1 / FAIL`；给出首个具名差异及 missing/extra 集合摘要。缺冻结工件是未验证，已读到不匹配工件是失败；都不能降为部分回放。 |
| mutant 未检出 | 若 mutant 合法返回且比较通过，`1 / FAIL`。编译/产物/协议问题按实际失败记录；资源未验证仍未验证。任何非语义差异均不算检出。 |
| 负控没被正确拒绝或正控没通过 | `1 / FAIL`；标出预期边、实际边、是否越过拒绝边，绝不把任意 exit 1/2 当成功负例。 |
| dual-seed 发散、缺 seed、混树、只跑子集 | 实质发散/混树 `1`；未执行全量 `2`，并存则失败优先。记录首个语义差异；不挑 seed、不忽略字段、不拼证。 |
| 退役后 L2 因缺失被退役文件而失败 | 该文件转为保留资产并重修 §10 逐文件清单，不得静默恢复、不得以退役前结果补证；修复后重跑完整 L2。 |
| L2 通过后的标注/收尾/提交失败 | 已签 receipt 绑定退役后候选的适用范围不变；交付仍 INCOMPLETE，停止提交。不得补写最终树已验收，也不恢复已终止的旧合同。 |

**新 harness 自身的失败与崩溃行为**须在退役/L2 前以小规模表驱动 fake-child 测试覆盖：manifest 未归类条目、seed 响应丢失/重复、证据写失败、超时升级、进程组 reap、cache 漂移、receipt 读回失败，及 FAIL/INCOMPLETE/UNVERIFIED 的映射；无 PG/provider；子进程 PID/PGID 与启动身份入私有证据。父进程不可处理死亡（SIGKILL/OOM/父崩溃）时，以下次运行的记录身份做有界孤儿核对，或显式 manual-INCOMPLETE 恢复合同；绝不杀复用/未知 PID。父 gate 保持薄同步进程，不复活旧 Guardian/PTY。

同一次 L2 不自动重试。失败后只有具名根因、有边界的修订、新候选及原授权才开下一次完整冻结活动；不是换 fresh-id 就续跑。该纪律取自已知返工机制，而非将旧资格链移植到新 gate。〔`docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md` §3.5–3.6〕

### 3.6 裁决记录 OQ1–OQ4（Oracle 批量裁决，2026-11-24 两轮双路）

两轮均为 Opus（`claude-opus-5-5`）+ GPT（`gpt-6.2-sol`）双路：第一轮 2/2 完成，OQ1/OQ4 收敛、OQ2/OQ3 分裂；第二轮聚焦 OQ3 两个子设计，2/2 完成且 R2-Q2（退役时序）双路收敛一致，R2-Q1（身份载体）仍 1:1——因「D 必须修订已成共识 + 免除未授权提交 + 避免候选 commit 堆叠/amend 诱惑」取 Opus manifest 路线，GPT 候选 commit 原样保留为具名回退（§3.1）。裁决记录沿用 11/21 根因计划 §3.6 表式，export 见参考索引；不再循环投票，推翻条件命中时按具名回退执行。

| 项 | 两轮裁决 | 最终裁决与理由 | 置信度／假设 | 推翻条件 |
|---|---|---|---|---|
| **OQ1 retained PG** | 两 lane 均 A | **A + 双行拆分**：运行时责任行记 `observed absent / cleanup provenance unknown` 可关闭；证据责任行记 `referenced directory absent, not reproducible`（PG 日志与 lease 历史不可取回，属损失记录不属关闭）。签署前同时点复核 S:44/D:113 具名对象 `/private/tmp/v25-m0-pg-9vt2fhf` 及 11/21 计划拼写变体 `/private/tmp/v25-m0-pg-9vt2qfhf`（两代文档不一致，两个精确拼写均须实测）的目录/postmaster/socket/lease，保存 `ps`/`lsof`/`test -e` 输出哈希；候选解释（重启/系统临时清理）须与启动时间比对后才写结论；不写 cleanup PASS，不动另一 retained runtime、PID369/PID926 与 qid1907/r18f | 高，限于具名对象与核验时点；不假设删除者 | 复核发现任何 postgres 进程/socket/lease/持有者 → 恢复为活资源责任并停止签署；删除系未授权操作且承载未归档证据 → 另立事件记录 |
| **OQ2 helper-identity A 窗修改** | Opus A / GPT B（1:1） | **A 无条件保史 + 可选观察实跑**：先按路径做 `v25:` WIP-preservation commit（diff 私有副本 + SHA-256；提交信息先 reconcile S:47 与 11/23 记录的矛盾——以 diff SHA 对上所称「fresh exit0、59/59」的 receipt，同为当前字节则保留该成功观察，S:47 过期/有误则以证据记更正后仍按 A 保史）；随后可做一次独立观察实跑（独立脚本、无 PG/provider），exit 0 与否都只入台账、不阻塞、不构成 B1 义务、不反过来 gate 提交。合并依据：保史无条件（Opus 论点：B 的失败分支会令保史被运行结果 gate）＋低成本实证以 Opus 明确允许的「独立观察」形式吸收 GPT 意图 | 中高；diff 内容未审阅，执行时核对 | diff 含凭据或超出该文件 → 只留私有副本不提交；新 gate 闭包需要该文件 → 不退役、先 fresh 全绿；owner 不接受 WIP 提交 → 改仅私有副本 |
| **OQ3 未跟踪文件分区** | 分区 A 双 lane 一致；R2-Q1 身份载体 1:1（Opus manifest / GPT 候选 commit）；R2-Q2 退役时序双 lane 一致=前置 | **A 分区提交 + manifest 身份 + 退役前置 L2**：四提交 = 签署/历史/WIP/closeout（E0 批准清单）；无候选 commit（§3.1，GPT 候选 commit 为具名回退）；逐项分区见下表。拒绝「都捆入 PASS」：PASS 提交不应成为历史候选与垃圾的清理手段 | 中高；manifest 完备性分类须在 W 实测可用，不可用即触发 §3.1 回退 | owner/审阅方要求 receipt 带 commit SHA → 回退候选 commit；内容审查发现某工件为新 gate 必要规范输入 → 重定归属，不把历史或垃圾并入 PASS commit |
| **OQ4 比较资产与退役** | 两 lane 均 A；Opus 补正三处 | **A + 三处文本修正**：保留 `m1_b1_contracts.py`／`m1_b1_catalog.py`／`m1_b1_reference.py` + `common.py`（不在 26 内；`m1_a1_identity.py` 为 A 段保护件、keep-set 既有依赖）；keep-set 修正（critique 实证）：`m1_b1_catalog.py` 依赖 `m1_b1_identity.py` 的 ROOT/CATALOG/pinned——把该 pin 行为（m1_b1_identity.py:14-17,44-58）迁入新 gate/新小模块并单行改 catalog import，等价性以负控证（路径拒绝/symlink 拒绝/size-SHA 不符/stat 漂移）；退役清单逐文件列名不用 `m1_b1_*` 通配；比较器名称在 S §3/D §3/§5 签署前改正（normalize.py 为草案笔误，代码实证无公开 same()）；**从「gate/ b1 专项 ~31MB」退役面剔除 `b1_input_catalog.json` 与 `b1_resolution_overlay.json`（新 gate 自身消费），「~31MB」数字作废**；6 个私有 casefile 身份入 manifest；mutant SITES 锚点与检出判据在退役 `m1_b1_mutants.py` 前转录进 gate 清单并用旧文件在场先验证。实际导入闭包在 PASS 前查清，不预承诺「恰删 23」 | 高；normalize.py 不能做 B1 语料比较为代码实证；导入闭包未核实为最大不确定项（E2 前完成） | 闭包证明比较器依赖 `m1_build`/`m1_b1_suite`/`m1_b1_outer` 且不可切断 → 转 B（须冻结前完成逐函数等价证明）；比较器自身语义缺陷 → 在保留资产中修正并登记偏差，不先转录再修 |

**OQ3 分区明细（八份未跟踪文档逐项核对，不推断第九份）：**

| W 文件 | 推荐归属 |
|---|---|
| `docs/reviews/v25-m1-b1-acceptance-contract-supersede-2026-11-24.md`、`docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md` | 签署提交；D 是所签采用的配套文字，S:3 是唯一签署编辑。S 的新合同 PASS 注记随后进 closeout commit。 |
| `docs/reviews/v25-m1-b1-closeout-execution-2026-11-23.md`、`…closeout-investigation-2026-11-23.md`、`…closeout-plan-oracle-reconciliation-2026-11-23.md`、`docs/plans/v25-m1-b1-evidence-driven-closeout-plan-2026-11-23.md` | 不进 PASS；推荐经内容/秘密审查和专项授权后，放独立 history/WIP-preservation 提交，保留原结论。授权不足则原位未跟踪，不影响新合同所需的安全引用。 |
| 11/16 `R17-DURABLE-ADDENDUM-ACCEPTANCE.CANDIDATE.json`（16,242B）、`ROOT-RELEASE-ACCEPTANCE.R17D.CANDIDATE.json`（44,453B） | 不提交；保留私有原件/摘要、责任和 locating reference。文件 basename 不授予搬迁权限。 |
| W 根 `declared=_declared_negative_link(p,RUN,metadata);need(...)` | 不提交、不运行；记录 SHA-256 后移入私有证据目录保留，删除另行授权。若查明系某历史消费者输入则原样保留。 |
| helper tracked diff | 仅按 OQ2 处置；不得顺手 stage。本文在 W 的实施副本作为规划/规范输入在候选冻结前定稿，公开结果另写，不将主 checkout 的其余文档混入。 |

**明确拒绝的替代方案：**沿用通用旧 runner 或 M0 `run_checks.py` 入口；调用 skeleton；用 `normalize.py` 接受 corpus；从计数恢复冻结成员；使用 `HEAD` 哈希掩盖 dirty 执行；两 seed 分享响应；为节省磁盘删除受保护证据；未获 owner 授权先行落地候选 commit。它们分别会降低实际路径证明、比较权威、语料完整性或收尾可追溯性。裁决后方案额外保留的成本只有真实回放、负控和最小 mutant 隔离。

**签署前 S/D 文本修订清单（OQ3/OQ4 裁决产生；修订审定与 S:3 签署动作分开）：** ① S §3 比较器名称改正（normalize.py → `m1_b1_contracts.py` 的 `strict_json`/`typed_equal`/`compare_one` 语义）；② S §5 两行按 OQ1 双行拆分与 OQ2 处置改写；③ D §3/D:23 身份条款按 §3.1 manifest 措辞（或回退时按 GPT 措辞）；④ D §10 逐文件清单化：剔除比较器三件套 + `common.py` + `b1_input_catalog.json` + `b1_resolution_overlay.json`，「~31MB」作废；新增退役前置检查（清单内每个文件 tracked 且 `git diff --exit-code` 无修改，含 helper 已先 WIP commit）；⑤ D §11 顺序改为：薄 runner 回放 → 五类负控 → 逐路径退役 → 同 tree 双 seed L2 → receipt → S 注记与文档收尾；⑥ 核对 S 是否另有「PASS 后才退役」条款及其交叉引用，有则一并修订（S:22 不改）；⑦ `b1_mutant_control_overlay_20261112.json` 及其 legacy 引用列为受保护输入，不落入 gate/ 退役面（pgnum 两角色控制的冻结权威，含正控 `EQUIVALENCE_POSITIVE_NOT_DETECTION` 与负控 zero-case）。

**独立 critique 处置（2026-11-24）：** [有界审查](../reviews/v25-m1-b1-efficient-closeout-plan-critique-2026-11-24.md)（W 只读实证）提出 3 blocker + 5 high + 2 medium，均已核对并纳入：keep-set 补 `m1_b1_identity.py` 的 pin 行为迁移与闭包实测（§2.3/§3.6/§4）；私有输入闭包扩至 `load_ref()`/`pinned()` 全外部件并区分 tracked blob 绑定与私有摘要绑定（§3.1/§4）；退役改非递归 `rm`（`git rm` 会立即暂存）；身份核验改三段（工作区/暂存 blob/`HEAD`，新增文件提交前不在 `HEAD`）；PGNUM 两角色控制保留、overlay 列保护（§2.3/§3.3/修订清单⑦）；controls 相扩为五控+native+mutant 预检（`--build-record`，§3.2/§6.2）；receipt 增 `identity_variant`/`outcome` 四元组并恢复签署身份记录（§3.1/§3.5）；retained PG 改按 S/D 具名拼写与 11/21 变体双复核（§2.1/§3.6）；S:47「fresh exit0 59/59」与 11/23 记录的对账列为 OQ2 前置（§2.1/§3.6）；L0/L1 预算锚定 D:14-15 scratch（§3.5）；新增 parent harness fake-child 自检与 SIGKILL/OOM 孤儿处置（§3.5）；mutants 行号修正（SITES `:13-26`、target_mutation `:23-26`、mismatch `:29-36`）。审查确认成立的假设（无 gate 名冲突、六 casefile 在场、125 包 cache 与 digest、三 mutant 锚点唯一、325 文件完备性可行）保留不动；无内容因审查建议被削弱。

## §4 逐文件影响

以下均为**未来 W 落点**，除本计划文本外，本次不写文件。旧文件名来自冻结探针；未提供的逐项路径须执行时从实际 inventory、导入闭包及原依赖索引定位。

| 文件／精确文件群 | 变化 | 原因与依赖 |
|---|---|---|
| `docs/plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md` | 本文作为实现规程；W 实施副本在封候选前固定裁决和正本引用 | 不覆盖主 checkout 的其它文档；结果若属于源身份，另写结果段/外部 closeout，不在运行中改输入。 |
| S / D（§2.2 的完整路径） | 签署前按 §3.6 修订清单改正文本；S:3 owner 签署；receipt 后 S 增具名 B1 PASS 注记；D 修订后随签署 commit 落史 | 修订审定与签署动作分开；S:51 顺序；OQ4 语义澄清不修改 M0。 |
| **新增** `v25/tests/test_b1_contract.py` | §3.2–3.5 的 CLI、预检、构建产物联接、回放、native/mutant、五控、预算及 receipt | 依冻结 catalog/profile、A2 codec、现存 driver 和 OQ4 资产；不导入旧 outer。 |
| **新增** `v25/gate/b1_identity_manifest.json` | 有序 `(path,size,sha256)` identity 路径 + `Cargo.lock` 摘要 + 私有输入（装载器实际 `load_ref()`/`pinned()` 全外部件：6 casefile、authority/coverage/matrix/page_bases/leaf_mutations/leaf_original_expected、RESOURCE.004 authority/PROVENANCE、`b1_mutant_control_overlay_20261112.json`、cache/工具链身份）+ 输入角色映射（golden/overlay/mutant/native 精确 ID 与绑定）；include/exclude 完备性分类；明确格式版本 | §3.1 的身份载体，合并吸收输入清单职责；不是第二套 catalog 或资格协议，原件作权威；tracked 源依赖按批准 blob 绑定、私有证据按既有权威摘要+授权 receipt 绑定；manifest 内不写自身摘要、receipt 记其 SHA-256；未知版本、未声明输入拒绝。 |
| `v25/rust/crates/pump/tests/b1_contract_driver.rs`、`tests/a2_contract_driver.rs`；五个 `src/*.rs`；`src/main.rs`；`v25/rust/Cargo.lock` | 只读。变更只发生于 mutant scratch 中指定站点；不改真实工作树或 Cargo.lock | 保持五模块和 A2 行为；业务差异是真失败，另立候选，不能在收尾中默改期望。 |
| `v25/harness/{m1_b1_contracts,m1_b1_catalog,m1_b1_reference}.py` + `common.py` + `m1_a1_identity.py`（A 段件）+ **新增**小 pin 模块 | 前三件套 + `common.py` 原地保留（catalog 的 pin import 单行改为新模块，等价性负控证明：路径/symlink/size-SHA/stat 漂移拒绝）；`normalize.py` 原样不写 M0；若选迁移分支须冻结前证明等价 | keep-set 实际闭包（critique 实证）：catalog→`m1_b1_identity.py` 的 ROOT/CATALOG/pinned 行为迁入新模块后 identity 方可退役；reference 的 v24 闭包=7 文件（`v24/host/{__init__,canonical,descriptor,tool_schema,renderers,tool_results,tool_pages}.py`）按批准 blob 绑定。 |
| `v25/harness/m1_build.py`、旧 `m1_b1_build.py`／`m1_b1_outer.py`／`m1_b1_suite.py`／`m1_b1_mutants.py` | `m1_build.py` 用于 cache 核验权威；其余先作只读机械依据，退役前查 consumer | 将所需机械收敛入单文件 gate；已声明原始数据如还由旧模块拥有，先确定其稳定记录方式，不能删后才发现缺依赖。 |
| `v25/gate/b1_input_catalog.json`、`b1_build_profile.json`、`b1_resolution_overlay.json`、六个固定 casefiles、消费的 vectors 及原 profile/映射 | 原件只读，按输入闭包保留；未入执行闭包但有历史/恢复价值的工件也保留 | 内容身份需要可追溯；不能因为路径在约 31MB 的 B1 区域便删除。 |
| `v25/gate/b1_execution_plan.json`、`scenarios_m1.json` | `b1_execution_plan.json` 保持旧 `b1_acceptance=false`，不新增新 gate 状态字段；`scenarios_m1.json` 核是否共享/被消费，不整文件重写 | README/Result 明示旧字段与新 receipt 的不同合同域。新 receipt 是新结果唯一机读权威。 |
| 原 22 个 `test_b1_*.py`；26 个 `m1_b1_*` 中裁决后不再使用者 | **L2 前逐文件列名退役**（R2-Q2）：owner 签字清单 + 非递归 `rm -- <file>`（不用 `git rm`——其删除立即暂存，与未暂存到 closeout 及 `git diff --cached` 清洁核验冲突；tracked 可自 git 恢复），不用通配；新 `test_b1_contract.py` 落在 `test_b1_*` 通配内**必须逐文件排除**；删除保持未暂存直到 closeout commit | 以探针的 22/26 为旧 inventory 起点、不是 purge 命令；执行前先比对旧候选集合与当前 W，不明文件保留并停查；`b1_input_catalog.json`/`b1_resolution_overlay.json`/`b1_build_profile.json` 等新 gate 消费件按 OQ4 剔除出退役面。 |
| `v25/run_checks.py`、M0/A 段源与 receipts、FULL1 FAILED 原始现场、E1–E3、`FINAL-INDEX`／`RESTORE-MAP`、retained PG 记录 | 不改、不删、不迁移；特别防止旧文件删除破坏保护工件的解析引用 | 若有不可退役的历史恢复依赖，作为显式保留例外登记，不改历史证据消除引用。 |
| `v25/README.md`；`docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md`；`docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`；`docs/plans/v25-rust-control-pump-2026-11-06.md` Result | README 更新实际入口/范围/状态；matrix 写真实运行和覆盖；ledger 记偏差、裁决、保护及未闭责任；Result 写候选/两 seed/预算/receipt/退役树关系与 **SQL=N/A** | 依实际 receipt 与文件清查；只追加日期化结果，不修改过去里程碑计数或证书。 |
| 11/23 与 11/16 未跟踪工件、helper-identity、根目录额外脚本 | 只按 OQ2/OQ3 落地；无授权不暂存、不删 | 不将并行工作或私有证据带入 milestone。 |

matrix 使用 `Gate | Command | Exit | Seconds | Evidence / scope`，每项同时关联 seed、成员集合/摘要、合同时段；未跑记 `not_run/unverified`。ledger 使用 `Date | Item | Baseline / spec | Treatment | Rationale and evidence`。至少具名登记 **`normalize.py` 草案误称、native 非 ignore 计数纠正、26 对“约 25”、共享 cache 切换、旧 `b1_acceptance=false` 的历史语义、retained PG 双拼写对账、OQ2/OQ3 保史决定、S:47 与 11/23 记录对账、pin 行为迁移与新模块等价性、PGNUM 两角色 overlay 保护、退役保留例外和 history 未知**。示例格式见 `docs/reviews/cordis-v2-dp1-conformance-matrix-2026-10-25.md:1-21`、`docs/reviews/cordis-v2-dp1-deviation-ledger-2026-10-25.md:1-11`。

## §5 风险、兼容与回退

| 风险 | 预防与退出条件 |
|---|---|
| S/D 原件与 scaffold 有实质出入 | W 执行者先读 S/D 原件核签署、终止/保留、预算单位、seed 和 mutant 例外。具名冲突未决即停止；不引用本文替代 owner 签署。 |
| 忽略目录承载冻结语料，退役误删可执行资产 | 先封真实 read/导入闭包和恢复引用；保留六文件及实际工具链资产，不自动启用 21G/13G 分类包。缺失 fail-closed，不从其它候选拼回历史。 |
| 容量再次被构建或原帧放大 | 一份基准构建，mutant 一次一份隔离；限额前置、原帧滚动验证并回收。预算不达标修机械或提出具名合同问题，不能减样本、复用上一 seed 或保留 30 分钟外的无界工作。 |
| 删除改变新 gate 的输入或历史恢复路径 | 退役前先做闭包/manifest 完备性比对（import 来源不得指向待退役文件）；L2 在已退役树上实跑，误依赖直接 fail-closed。误退役按精确文件和原 SHA（`9f39dcd`）恢复，不 `reset --hard`、不覆写证据、不改变旧合同已终止的事实。 |
| 历史 PG 缺席被错认成清理成功 | OQ1 局部闭账；未获 PG 处置授权不启动或关闭任何 PG，不对 PID369/PID926 发信号，不闭 qid1907/r18f 未知。 |
| 将新 B1 PASS 扩大成产品验收 | 明示无 PG/L3/provider/SQL 变化，M1 仍 INCOMPLETE。B2/B3/C1–C5/G **仅**是 D §8 后续路线，不在本计划分工、验证或提交中。 |

无生产 DB、SQL、journal 或产品配置迁移。兼容是保留旧 receipt 与旧 execution-plan 字段含义，并追加新合同结果；未知新 receipt 版本不得默读为通过。若新 gate 无法形成可审计的 PASS，停在 **B1 UNVERIFIED／M1 INCOMPLETE**；若已 PASS 但退役未完成，分别报告证书及未完成的收尾。二者都不回到旧 FULL 自动重跑。

## §6 实施顺序、验证与执行索引

### 6.1 实施顺序

1. **核对、修订并签署 supersede。** 在 W 只读复核 S/D、现场、授权边界；按 §3.6「签署前 S/D 文本修订清单」改正草案文本并审定（修订审定与签署动作分开）；E0 取得四个本地提交的 owner 批准清单；OQ1 的 retained PG 缺席复核（ps/lsof/test -e 输出哈希入台账）。owner 仅签 S:3；按 S:51 确认 D 已生效。不制造预先 PASS，也不复跑 11/23 旧资格。
2. **薄 runner 与真实语料回放。** 定位冻结 catalog、六 filepaths、profile、30 golden/6 overlays/3 mutants、原 consumer 及缓存凭据；identity manifest 初版落地并从第一步启用完备性/闭包检查（import 来源不得出现在 manifest 之外）。明确 offline 构建与 Python 解释器，接通实际 Rust/Python 回放。先以极小真实输入核端到端，再用同一入口跑完整 L1，核时间/资源及精确集合。不用旧 FULL 验接线。
3. **接入五类负控。** 依 §3.4 每类正负路径一并完工；完成 native 精确测试和 mutant 定点检出——mutant 机制先用旧文件在场验证一次（SITES 锚点与检出判据已转录进 gate 清单）。OQ2 的可选观察实跑在此窗口完成，结果无论如何只入台账。把正确 reader/comparator 接线与相关负控视为原子变更。
4. **逐文件退役（R2-Q2 裁决，先于 L2）。** 按 §10 修订后的逐文件清单与 OQ4 keep-set：owner 签字清单 + 非递归 `rm -- <file>`（不用 `git rm`——其删除立即暂存；tracked 可自 git 恢复），不用通配；退役删除保持未暂存直到 closeout commit；退役后复验闭包/manifest 完备性，任何 import 指向已退役文件即 FAIL。
5. **冻结身份，执行一次完整 L2。** manifest 四次身份计算绑定（每 seed 前后各一，四次相等）；验证共享基准 build 来源。一次父 gate 依次执行 seed 0 和 25；完整检查预算、身份、成员、语义结果和错误链。失败保留 incomplete，不默认重试、不换 tree 拼批；因缺失被退役文件而失败按 §3.5 转保留资产并重修 §10。
6. **签发 receipt，标注新合同 B1 PASS。** 验证唯一 receipt 文件身份、单行 JSON、PASS 谓词与 manifest 候选身份后才在 S 标注。保留 `FULL1 FAILED`，M1 仍 INCOMPLETE。
7. **收尾与唯一完成提交。** 更新 README/matrix/ledger/Result，SQL=N/A；身份核验分三段：closeout 暂存前逐 include 路径比**工作区字节**与 receipt；逐路径暂存后比**暂存 blob**（`git cat-file blob :<path>` 管道 SHA-256）与 receipt；提交后比 `HEAD:<path>` 同法（新增文件提交前不在 HEAD，不能用 `HEAD:<path>` 预核）；M0/A 段冻结基线 `git diff --exit-code` 为零。然后 `git status` → 逐路径 `git add` → 再核 `git status` 与暂存 diff/秘密 → `git commit -m "v25: <imperative>"`（closeout commit 含退役删除、新 gate、manifest、收尾工件、S 注记）。默认只本地，不把 v24/ui-chainlit 例外借给 v25；**仅有 owner 明确授权实际目标分支和提交范围才 push**。不得 `git add -A`、`git add .`、`--no-verify`、amend 历史、force-push 或 `reset --hard`。任何步骤失败，停在该步。〔`AGENTS.md:9-63`；`docs/plans/v25-rust-control-pump-2026-11-06.md` §4.4、§5〕

### 6.2 验证命令（未来接口，本次未运行）

**W 根，只读定位；用完整 SHA、实际 free 和当次工件。** 这四条只作现场核对；验收身份以 §3.1 的 identity manifest 为准，不能只看这四条输出。

```bash
git status --porcelain=v1 --untracked-files=all
git rev-parse HEAD^{tree}
git ls-tree HEAD^{tree} -- v25
git diff --cached --exit-code
```

**现有 Rust 构建／执行机械，逐字保留。** Cargo 命令在 `W/v25/rust`，使用已验证的共享 `CARGO_HOME`、稳定工具链和已登记 target；绝对 executable 取自真实构建结果。正式 gate 绑定下列 env，确保两个响应路径不存在，不从 shell history 或旧 receipt 取值。

```bash
cargo test -p pg-agent-pump --test b1_contract_driver --no-run --no-default-features --features gate-fake --locked --offline
```

```bash
V25_B1_REQUEST_FILE=<request-file> V25_B1_RESPONSE_FILE=<fresh-rust-response-file> \
  <binary> --ignored --exact b1_contract_stream --nocapture --test-threads=1
uv run python v25/harness/m1_b1_reference.py \
  --requests-file <request-file> --responses-file <fresh-python-response-file>
```

**拟实现的新独立入口，W 根执行。** 基准构建身份和 executable 路径来自当次明确准备的构建记录；CLI 的 `<fresh-id>` 是占位，不复用现有目录。以下命令须在 §3.2 的已清洗、强制离线环境中运行，不能通过 shell 示例绕过 preflight。

```bash
uv run python v25/tests/test_b1_contract.py --phase replay --seed 0 \
  --build-record <verified-build-record> \
  --evidence-dir prompt-exports/v25-b1-<fresh-replay-id>
uv run python v25/tests/test_b1_contract.py --phase controls \
  --build-record <verified-build-record> \
  --evidence-dir prompt-exports/v25-b1-<fresh-controls-id>
uv run python v25/tests/test_b1_contract.py --phase l2 --seeds 0,25 \
  --build-record <verified-build-record> \
  --evidence-dir prompt-exports/v25-b1-<fresh-l2-id>
```

**身份 manifest 与 closeout 核验。** manifest 计算与 include/exclude 完备性检查由 gate 内置（§3.1）；closeout 提交后逐 include 路径核验：

```bash
git cat-file blob :<identity-path> | shasum -a 256   # 暂存后、提交前：须等于 receipt 记录值
git cat-file blob HEAD:<identity-path> | shasum -a 256   # 提交后复核（新增文件提交前不在 HEAD，不能预核）
git diff --exit-code <M0/A 段冻结基线 SHA> -- <对应保留路径>   # M0=324ca73，A 段以 E0 复核的各段 SHA 为准
```

**最终人工核证**：S（含 §3.6 修订清单的文本修订）签署先于任何新合同执行；原 comparator 和冻结 ID 集合可定位；退役先于 L2 且新 gate 无任何 import 指向已退役文件；同次两 seed 各有真实 native/语料/golden/overlay/mutant/五控见证；两 seed 的 manifest 身份四次相等且 lock/输入/构建相同；卷容量、L1/L2 和 evidence 预算均有实测；receipt 无秘密、只写一次、可读回；全部保护类留存（含 `b1_input_catalog.json`/`b1_resolution_overlay.json`）；closeout 三段（工作区/暂存/HEAD）blob 核验与冻结基线 diff 全数通过；最终 diff 仅授权范围；无 PG/L3/provider 证据是有意的阶段边界，不写成 N/A 之外的“已测通过”。

### 6.3 执行索引

| 项 | 目标 | 完成条件 | 关键文件 | 依赖 | 规模 |
|---|---|---|---|---|---|
| E0 授权、修订与签署 | 以具名新合同启动 | W/真实 S/D、签署前修订清单完成并审定、四提交批准清单、OQ1 缺席复核记录；未越权处置任何历史文件 | S、D、本文 §3.6、OQ 裁决记录 | 无 | 小 |
| E1 冻结资产、manifest 与构建准备 | 证明实际输入和 executable 的来源 | 6 文件/ID 家族/profile/外部 authority 闭合；identity manifest 初版含完备性分类；共享离线 cache/lock/toolchain 匹配；真实 libtest executable 有身份，skeleton 未调用 | `b1_identity_manifest.json`、catalog/profile/overlay、driver、A2 receipt、`m1_build.py` | E0 | 中 |
| E2 薄 gate、回放及比较 | 以最小路径跑全语料 | 原二进制与 Python reference 真实闭合；6,634 + 30 和六 overlays 对上；L1 `<10min` 与所核实的 `<2GiB` 口径有证据 | `test_b1_contract.py`、三比较资产、`common.py` | E1 | 中 |
| E3 五类控件、native、mutants | 先证正确失败，再验候选 | 五类原义负控及正控全部成立；profile 中 19+3 精确被执行；三 mutant 先用旧文件在场验证、SITES 已转录；OQ2 观察实跑完成；parent harness 自身失败路径 fake-child 测试全绿（§3.5） | 新 gate、原 `b1_build_profile.json`、`m1_b1_mutants.py` 冻结依据 | E2 | 中 |
| E4 逐文件退役 | 移除旧机器且不损闭包 | owner 签字逐文件清单 + 非递归 `rm --`（不用 `git rm`，删除未暂存到 closeout）；闭包/manifest 复验通过，无 import 指向已退役文件 | §10 修订清单、keep-set、保护索引 | E3、OQ2/OQ4 已处置 | 小 |
| E5 同 tree 双 seed 冻结与标注 | 签发新合同唯一证据并在 S 注记 | manifest 四次身份相等（L2 窗口 cache 只读或逐 seed 核消费字节）；两 seed 全集合绿，预算/身份/语义一致；单行 receipt 成功且 `b1_acceptance=true`；S 注记可回查，无旧证书迁绑 | 新 gate、manifest、基准 build、私有 receipt | E4 | 一次有界 L2，≤30min（两 seed 合计） |
| E6 收尾与唯一完成提交 | 交付一次本地完成提交 | README/matrix/ledger/Result 只写真实结论，SQL=N/A；closeout blob 核验与冻结基线 diff 全数通过；逐路径提交；无未授权 push；M1 INCOMPLETE | 四份收尾工件、AGENTS | E5 | 小 |

### 执行进度（orchestrator，2026-11-25）

- [x] **工作项 1／E0**：S/D 修订与签署、OQ1–OQ3 核对及私有证据完成；owner 批准四个本地提交清单，并确定所有新合同预算单位均按二进制（MB/MiB=`2^20`，GiB=`2^30`）。
- [x] **签署提交**：`dc73fdfe2558ac0c4a629ac46bf9152f5049bc3f`。
- [x] **历史提交**：`c2363f2fc9e370f5980de1b47ea2aaa0835aa029`。
- [x] **helper WIP 保史提交**：`6f01f0c81bf3809f9a568677645212e34d12e889`。
- [x] **工作项 2／E1–E2（L1）**：gate/manifest/catalog 单 import 已实现；最终 prepare、最小接线和完整 seed 0 L1 均 exit 0。L1 receipt=`prompt-exports/v25-b1-e2-full-seed0-20261125-02/receipt.json`，SHA-256=`e153b4d1c16047c251ce1cc8a04026f22b5e3b9ca2deaa42104627183725049a`；6,634 corpus、30 golden、42 H、9 double-H，115.7149s，`b1_acceptance=false`。五个 corpus-bound overlays 已执行；CODEC 无 corpus binding，按 Oracle 窄裁决留 `PENDING_E3_NATIVE`，不得据此外推六 overlay 全闭合。初次 rustup 探测自动安装 nightly 的离线边界偏差已保留，未参与最终 pinned 1.96.0 离线构建/回放，收尾必须登记。
- [x] **工作项 3／E3**：最终 prepare/L1/controls 全绿（35.8069s／115.3888s／110.0674s）；5 负控+5 正控、native 19+3、3 mutants（含 PGNUM 两角色与 legacy 交叉核验）、23 个 harness 自测全部实际通过。OQ2 观察实跑 59/59，非 B1 gate。CODEC native witness 已闭合，corpus binding 保持空，完整 overlay 待 L2 才关闭。最终 controls receipt=`prompt-exports/v25-b1-e3-final-controls-20261125-22/receipt.json`，SHA-256=`402a7b077bd75a333ff573f7c212a034eeda9369390a9dd94b3b336f35167e1a`；所有执行 receipt 均 `b1_acceptance=false`。
- [ ] **工作项 4／E4–E5（PART A 已完成，待 owner 修订批准）**：L2 已实现，33/33 自测通过，真实 L2 未运行。E4 闭包证明 `commands_m1.json`、`contract_inventory_m1.json`、`scenarios_m1.json` 仍是 retained M1-P0 必需输入，必须保留；其余 47 路径可退役。证据=`prompt-exports/v25-b1-e4-closure-prep-20261125-02/owner-reapproval.json`，SHA-256=`7d4d7444a17bbb1ce38dbf7cfff314689fcff168f8cf35125a5b4fdbf75a2fff`。owner 已明确批准「保留三份、退役 47、closeout 55 路径」并继续 fresh prepare → 精确删除 → 双 seed L2；PART B 已执行 47 个精确未暂存删除并保留三份例外；首次正式 L2 receipt=`prompt-exports/v25-b1-e5-l2-20261125-01/receipt.json` 为 `fail/exit1/b1_acceptance=false`，在两个 seed 启动前因 `cache_inventory()` 重复传 `size` 触发 TypeError，0 seeds completed。连接恢复后不得自动重试；原 L2 子代理已完成具名根因 `CACHE_INVENTORY_ENRICHED_ROW_DUPLICATE_SIZE`、最小修复、35/35 自测与真实正负回归，原失败 cache 路径通过。新 candidate build=`prompt-exports/v25-b1-cache-fix-candidate-prepare-20261125-01/build-record.json`，SHA-256=`457ccdb911cf0953c90a4aae27c2bbca2c835322d29598e3f5703025865b6585`；47 删除与三份保护例外保持不变。第二次完整 L2 receipt=`prompt-exports/v25-b1-cache-fix-l2-20261125-01/receipt.json` 为 `fail/exit1`，0 seeds；根因是 orchestrator 在 candidate prepare 后更新了本计划这一 pinned 私有输入，触发 `b1_actual_pin_closure_drift`，不是 Rust/cache/语料语义失败。现最后登记该协调偏差并冻结本计划字节：由原 L2 子代理重新 prepare 新 candidate 后只执行一次完整双 seed，orchestrator 在活动结束前不再编辑本计划或任何 pinned 输入。禁止重复删除、子集或自动重试；push 仍未授权。
- [ ] **工作项 5／E6**：四份收尾工件、三段 blob/冻结基线核验与唯一 closeout 本地提交；push 未授权。

## §6.4 Result（当前）

| 项 | 状态 |
|---|---|
| 本次交付 | **仅计划文档。**没有直接读 W 原件、没有改 S:3、没有运行验证、没有 Git 写入。 |
| S/D | 待 owner 按 §3.6 修订清单修订并签署；OQ1–OQ4 已于 2026-11-24 经两轮双路裁决完毕。 |
| B1 | **UNVERIFIED**；新 gate、双 seed 和 receipt 均 `not_run`。 |
| 历史／上游 | FULL1 FAILED 和 11/23 INCOMPLETE 保留；M0 COMPLETE、A1–A4 PASS 只作冻结引用；**M1 INCOMPLETE**。 |
| SQL／外部执行 | 新 SQL 不在范围，收尾记 **N/A**；无 PG、L3、真实 provider。 |

参考索引：W 中 S/D、11/23 `v25-m1-b1-closeout-execution-2026-11-23.md` 与 `v25-m1-b1-evidence-driven-closeout-plan-2026-11-23.md`；主 checkout [11/21 根因计划](v25-b1-closeout-root-cause-and-convergence-2026-11-21.md)及[有界 critique](../reviews/v25-b1-closeout-root-cause-plan-critique-2026-11-21.md)；[v25 设计](../designs/v25-rust-control-pump-2026-11-06.md)、[总计划](v25-rust-control-pump-2026-11-06.md)、[M0 基线计划](v25-m0-baseline-2026-11-07.md)及[M0 critique](../reviews/v25-m0-baseline-plan-critique-2026-11-07.md)。这些文档用于追溯合同和历史，不代替本次实际运行证据。OQ 裁决 export（保留作 provenance）：`prompt-exports/oracle-chat-2026-11-24-222015-new-chat-8e6258-f64b.md`（第一轮）、`prompt-exports/oracle-chat-2026-11-24-222443-new-chat-8e6258-0ea1.md`（第二轮聚焦轮）。本文的有界审查：`docs/reviews/v25-m1-b1-efficient-closeout-plan-critique-2026-11-24.md`。
