# B1 3GiB 文档修约公开报告 — 2026-11-14

**状态**：`DOC_ONLY / NO_IMPLEMENTATION / NO_TEST / NO_GIT_WRITE`。修约 ID：`M1-ADJ-B1-RSS-3GIB-20261114`；权威文本：[B1 RSS 3 GiB 具名修约与历史 supersession 索引](v25-m1-b1-rss-3gib-amendment-2026-11-14.md)。

用户已授权把当前 B1 owned（含 live foreground parent）与 inner RSS 上限统一为 **3221225472 B（3 GiB）**，并要求先完成全项目文档一致修订，再由 Oracle 制定收尾计划并执行。本报告只记录本轮文档交付；未改实现、未运行生产/finite/测试、未 Git 写、未调用 Oracle。R02 的 `P STOP / Q NOT_TRIGGERED / FULL1/FULL2 LOCKED / B1 UNVERIFIED / M1 INCOMPLETE` 不变；新执行批次/机会范围由下一份 Oracle 具名计划界定。

## 1. 全项目搜查范围

- 仓库根 `rg` 检索 `2147483648|3221225472|2GiB|3GiB`，排除 `.git/**` 与 `prompt-exports/**` 私有包；随后对 `docs/**`、`v25/**`、`AGENTS.md` 做定向复核。
- 逐项读取当前 B1 规范/入口/进度：`docs/designs/v25-rust-control-pump-2026-11-06.md`、`docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md`、`docs/plans/v25-m1-completion-recovery-2026-11-12.md`、`docs/reviews/v25-m1-b1-prefix-failure-and-consume-mapping-ruling-2026-11-14.md`、`docs/reviews/v25-m1-b1-execution-progress-2026-11-14.md`、`v25/README.md`、conformance matrix、deviation ledger。
- 实际预算源码核对：`v25/harness/m1_b1_process.py`、`v25/harness/m1_b1_outer.py`、`v25/harness/m1_b1_phase_facts.py`、`v25/tests/test_b1_recovery_controls.py`、`v25/gate/b1_build_profile.json`。
- `prompt-exports/**` 私有 recipes/reader/schema/packages 未读取全文、未修改；按冻结输入处理。已知大 fixture（`v25/tests/fixtures/m1_a4_cases.json` 等）只做语义分类，不逐条展开。
- 非 B1 的 `2147483648` 仅做排除核对，未改值：A4 `m1_a4_suite.py:36`、A4 INT4 cases/fixture、v24 priority/int32 SQL 与测试、v15/M0/phase0 文档。

## 2. 修改文件

| 文件 | 变更 |
|---|---|
| `docs/designs/v25-rust-control-pump-2026-11-06.md` | 新增 §9 B1 RSS 3GiB 规范修约（3221225472 B；历史原证/冻结合同保留；实现来源指向修约 §4） |
| `v25/README.md` | 顶部新增 2026-11-14 B1 预算修约 banner，指向权威修约与公开报告 |
| `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md` | 顶部新增修约 banner 与 `B1-RSS-3GIB` 行（`AMENDED_DOC_ONLY / IMPLEMENTATION_OPEN / NO_NEW_OPPORTUNITY`） |
| `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md` | 顶部新增 `DEV-M1-B1-RSS-3GIB`：具名资源预算修约，非第七 runtime delta |
| `docs/reviews/v25-m1-b1-execution-progress-2026-11-14.md` | 顶部新增 2026-11-14 文档修约段；R02 旧段原样保留 |
| `docs/reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md` | **新增**权威修约、历史 supersession 索引、实现同步清单、新计划执行设计 |
| `docs/reviews/v25-m1-b1-3gib-document-revision-report-2026-11-14.md` | **新增**本公开报告 |

说明：上述前四个 tracked 文件在本轮开始前已有历史进展追加（M1/A1–A4 等）。本轮未回退或改写这些既有内容，只在顶部/文末插入 2026-11-14 修约文字；`git status` 中的四文件 modified 同时包含旧追加与本轮新增。

## 3. 保留历史的原因与准确路径

| 保留对象 | 准确路径/位置 | 原因 |
|---|---|---|
| 冻结的 B1 收尾合同 | `docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md:252`（`2147483648`）；§4.4/§7/§8/§9 | DP2 后冻结；只前向 supersede 预算条款，其他义务/Q/机会边界不变 |
| 当前总合同 | `docs/plans/v25-m1-completion-recovery-2026-11-12.md:831,839,904,1085` | 原 bytes 保留；仅 owned/inner B1 预算前向修订 |
| 历史修复计划 | `docs/plans/v25-m1-b1-joint-repair-2026-11-13.md:17,76,108,112`；`...-r2...:36,70,84,88,286,318,327`；`...-r3...:35,143,177`；`...prefix03-memory-followup...:9,41` | 历史合同/失败分析；不替换数字、不改 pins |
| 已签收失败/裁决 | `docs/reviews/v25-m1-b1-prefix-failure-and-consume-mapping-ruling-2026-11-14.md:31,76,138`；`docs/reviews/v25-m1-b1-prefix-resource-failure-oracle-case-2026-11-14.md:31` | 原 failure `REJECTED_INCOMPLETE_ORIGINAL_PREFIX`、Q 裁决不追溯改写 |
| 旧 reconciliation/receipt | `docs/reviews/v25-m1-all284-diagnostic-result-2026-11-13.md:17`；`docs/reviews/v25-m1-all284-oracle-reconciliation-2026-11-13.md:45,60,63`；`docs/reviews/v25-m1-b1-i2-resource-block-oracle-reconciliation-2026-11-13.md:20,39`；`docs/reviews/v25-m1-b1-verify-block-oracle-reconciliation-2026-11-13.md:16,45`；`docs/reviews/v25-m1-b1-w3-diagnostic-plumbing-receipt-2026-11-13.md:60`；`docs/reviews/v25-m1-b1-w1-release-result-2026-11-14.md:29` | 原证据/原 measurement 保留其当时 2 GiB 合同含义 |
| 旧 handoff | `docs/reviews/v25-m1-resume-prompt-2026-11-13-r3.md:41,75` | 历史派工约束；不当作当前预算 |
| 私有包 | `prompt-exports/**` B1 recipes/reader/schema/profiles/seals | 原 pins 冻结；未来只能新建版本，不能原地替换 |
| 非 B1 `2147483648` | `v25/harness/m1_a4_suite.py:36`；`v25/harness/m1_a4_cases.py:50,146`；`v25/tests/fixtures/m1_a4_cases.json`；`v24/cordis/sql/41_lifecycle.sql:78,103,262` 等 | A4/v24/v15/M0 预算不属于本修约 |

原失败的具体数值（如 `owned2407383040 B`、`worker2366685184 B`、`RSS2747531264 B`）仍按当时 2 GiB 合同解释；低于 3 GiB 只是新阈值下的反事实，不是 PASS、不是新机会、不是对旧失败的追认。

## 4. 新计划需落实的执行设计（准确路径）

3 GiB 数值、owned/inner 范围、旧 2 GiB 历史原证保留及本修约的前向 supersession 已固定，不再作为 Oracle/用户确认项。新计划只落实：

1. **新 campaign**：campaign ID、机会次数/边界、fresh278 是否唯一 prefix、候选/source/closure/pins 重建。路径：`docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md` §4.4/§7/§9；`docs/reviews/v25-m1-b1-prefix-failure-and-consume-mapping-ruling-2026-11-14.md` §6。
2. **受影响资格**：需重新资格化的 guard/profile/reader/test、acceptance schema、candidate/source/test profile、私有 reader/schema/profile/pins；旧资格/旧 evidence 仅前向 supersede，不追溯改判。路径：修约 §4；`v25/harness/m1_b1_process.py:18-20,674`；`v25/harness/m1_b1_outer.py:633,752`；`v25/harness/m1_b1_phase_facts.py:292,311`；`v25/tests/test_b1_recovery_controls.py:475`。
3. **包**：新私有 reader/schema/profile/package 版本、目录与 seal；禁止原地改旧包；必要时新建 closure/execution package。路径：修约 §2.4/§4。
4. **序列**：实现 → 冻结 source/profile/candidate → preflight → fresh prefix → fresh FULL1/FULL2 → 独立审计；Q 条件与其他预算不变，UNKNOWN 不触发 Q。路径：closeout deep plan §7/§8；修约 §5。
5. **失败取证**：fresh 采样/evidence、失败 journal/artifacts/终态分类/清理责任保留；不重试成 PASS、不追溯旧失败、不放宽 Q；独立审计在 fresh evidence 上出 receipt。路径：ruling §6；`docs/reviews/v25-m1-b1-execution-progress-2026-11-14.md` 顶部修约段。

## 5. 验证与交付边界

- 已核：新增/修改文档中的 `3221225472 B` 与 `3 GiB` 指向一致；历史 `2147483648`/`2GiB` 均保留在冻结/历史/非 B1 语境。
- 已核：`v25/gate/b1_build_profile.json` 不含 RSS 预算字段；实际 RSS 来源为 `m1_b1_process.py` 与 `m1_b1_outer.py`，reader/test 为 `m1_b1_phase_facts.py` 与 `test_b1_recovery_controls.py`。
- 已核：`git diff --check` 无 whitespace 错误；未运行任何测试或生产/finite 命令。
- 未发生：实现修改、生产/finite/测试运行、Git 暂存/提交/推送、Oracle 调用、私有包修改。`AGENTS.md` 的里程碑提交规则未触发：本轮是 `DOC_REVISION_ONLY` 文档工作包，不是里程碑实现，不产生里程碑测试/验收；按本工作包边界不进行 Git 写。
