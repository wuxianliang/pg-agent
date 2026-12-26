# B1 RSS 3 GiB 具名修约与历史 supersession 索引 — 2026-11-14

**修约 ID**：`M1-ADJ-B1-RSS-3GIB-20261114`（deviation ledger 条目：`DEV-M1-B1-RSS-3GIB`）。

**状态**：`DOC_REVISION_ONLY / IMPLEMENTATION_OPEN / NO_NEW_OPPORTUNITY`。产品状态不变：`B1 UNVERIFIED`、原 P 链 `STOP`、`Q NOT_TRIGGERED`、FULL1/FULL2 仍 `LOCKED`、`M1 INCOMPLETE`。

**授权与本轮边界**：用户 2026-11-14 明确授权把当前 B1 内存上限提高到 3 GiB，要求先完成全项目文档一致修订，再由 Oracle 制定收尾计划并执行。本文件是 WP1 的文档交付：不改实现、不运行生产/finite/测试、不 Git 写、不调用 Oracle、不改私有包/冻结文档/pins。用户“修订后计划并执行”的授权已记录；本文件不自行启动执行，新的执行批次/机会范围由下一份 Oracle 具名计划界定。

## 1. 新预算的精确语义

当前 B1 的两项 sampled RSS 上限统一为 **3221225472 B（3 GiB = 3 × 1024³）**：

| 域 | 新上限 | 判定 | 说明 |
|---|---:|---|---|
| `owned`（包括 live foreground parent；Guardian/worker/已登记后代） | 3221225472 B | `<=` | 原 owned 域、采样与覆盖不变；worker RSS 仍只是 owned 子集 |
| `inner group`（owner 采样的命令组） | 3221225472 B | `<=` | 原 inner 域、采样与覆盖不变 |

判定仍是 **sampled RSS threshold, not a hard allocation limit**；不声称 `RLIMIT`、OOM 防护或任意 allocator 保证。0.5 s 采样目标、连续 Guardian 采样、owned 含 live parent、inner/worker/native maxrss 分列、所有终态分类与清理责任均不变。

**明确不变的其他预算/控制**：command 240 s；output 33554432 B（32 MiB）；start 13958643712 B（13 GiB）；run free 8589934592 B（8 GiB）；scratch 6442450944 B（6 GiB）/ aborted at 5905580032 B（5.5 GiB）；Guardian 14400 s / owner 14430 s；offline 125 packages / 7997 files / jobs1；唯一 `B1_COORDINATOR_SOLE_PG_OWNER`；全部 coverage、comparators、normalizers、expected sets、finite remaining0、Q 条件与失败语义。**不自动重试、不无限重试、不删除或放宽任何旧 Q 条件。**

本修约仅适用于当前 B1。A4、v24、v15、M0 及其他版本/阶段的 `2147483648` 预算保持原值（见 §2.6 非 B1 清单）。

## 2. 历史 supersession 索引

以下文档的旧 2 GiB 文字、字节、SHA、mode 与 pins **全部保持原样**；本修约只在 B1 预算边界上前向 supersede，不替换历史数字，不追溯改判。行号为本次核对的快照。

### 2.1 冻结/当前合同（原 bytes 保留）

| 路径 | 旧 2 GiB 位置 | 处置 |
|---|---|---|
| `docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md` | §7.3 第 252 行 `owned.../inner各2147483648 B`；§4.4/§7/§8/§9 | DP2 后冻结；原 bytes 保留。本修约是其预算条款所需的具名修订；§4.4/§7/§8/§9 的其他义务、Q 条件与机会边界不变 |
| `docs/plans/v25-m1-completion-recovery-2026-11-12.md` | 第 831、839、904、1085 行（`RSS2GiB`/`不抬2GiB`） | 当前总合同（本轮未修改）；原 bytes 保留。仅 B1 owned/inner 预算条款前向 supersede；总体验收顺序、双 fresh 要求及其他门槛不变 |

### 2.2 历史修复计划、critique 与 follow-up（原字节保留，不适用追溯改写）

| 路径 | 旧 2 GiB 位置 |
|---|---|
| `docs/plans/v25-m1-b1-joint-repair-2026-11-13.md` | 第 17、76、108、112 行 |
| `docs/plans/v25-m1-b1-joint-repair-r2-2026-11-13.md` | 第 36、70、84、88、286、318、327 行 |
| `docs/plans/v25-m1-b1-joint-repair-r3-2026-11-13.md` | 第 35、143、177 行 |
| `docs/plans/v25-m1-b1-prefix03-memory-followup-2026-11-13.md` | 第 9、41 行 |
| `docs/reviews/v25-m1-b1-joint-repair-r2-design-critique-2026-11-13.md` | 旧预算/2 GiB 论述 |
| `docs/reviews/v25-m1-b1-joint-repair-r3-design-critique-2026-11-13.md` | 旧预算/2 GiB 论述 |

### 2.3 已签收的失败、裁决、receipt 与旧 reconciliation（原意保留）

| 路径 | 旧 2 GiB 位置/含义 | 处置 |
|---|---|---|
| `docs/reviews/v25-m1-b1-prefix-failure-and-consume-mapping-ruling-2026-11-14.md` | 第 31、76 行；§6 第 138 行“提高 RSS 等预算分别改变原机会/预算边界” | 原失败与 Q 裁决不变；本文件正是其 §6 所要求的具名修约，但不产生新 P 机会、不触发 Q、不授予 FULL/release |
| `docs/reviews/v25-m1-b1-prefix-resource-failure-oracle-case-2026-11-14.md` | 第 31 行 `owned2407383040 B >2147483648 B` | 原失败原证保留；不追溯改判 |
| `docs/reviews/v25-m1-all284-diagnostic-result-2026-11-13.md` | 第 17 行 `max owned RSS 2346778624B` 超 2 GiB | 原诊断结果保留 |
| `docs/reviews/v25-m1-all284-oracle-reconciliation-2026-11-13.md` | 第 45、60、63 行 | 原 reconciliation 保留 |
| `docs/reviews/v25-m1-b1-i2-resource-block-oracle-reconciliation-2026-11-13.md` | 第 20、39 行 | 原 reconciliation 保留 |
| `docs/reviews/v25-m1-b1-verify-block-oracle-reconciliation-2026-11-13.md` | 第 16、45 行 | 原 reconciliation 保留 |
| `docs/reviews/v25-m1-b1-w3-diagnostic-plumbing-receipt-2026-11-13.md` | 第 60 行 `owned...≤2 GiB, inner ≤2 GiB` | 原 receipt 保留 |
| `docs/reviews/v25-m1-b1-w2c-cleanup-receipt-2026-11-13.md` | 旧资源/清理 receipt | 原 receipt 保留 |
| `docs/reviews/v25-m1-b1-w1-release-result-2026-11-14.md` | 第 29 行 `sampled owned峰1833107456 B <2147483648` | 原 release result 保留；该值仍是对当时 2 GiB 合同的记录 |
| `docs/reviews/v25-m1-resume-prompt-2026-11-13-r3.md` | 第 41、75 行 | 原 handoff 保留 |
| `docs/reviews/v25-m1-b1-execution-progress-2026-11-14.md` | 既有 R02 段（`owned2407383040 >2147483648`） | 旧段原样保留；仅在文件顶部新增 2026-11-14 修约段 |
| `docs/reviews/v25-m1-b1-closeout-deep-plan-reconciliation-2026-11-13.md` | 已签收 reconciliation | 原 bytes 保留 |
| `docs/reviews/v25-m1-b1-full-reader-mapping-reconciliation-2026-11-14.md` | 已签收 reconciliation | 原 bytes 保留 |

### 2.4 私有包（原 pins 保留，禁止原地替换）

`prompt-exports/**` 下的 B1 私有 recipes、reader/schema、profiles、seals、packages 与 failure evidence 继续按原 2 GiB 合同解释；**不修改、不重签、不覆盖 pins**。若未来实施需要新 reader/schema/profile，必须由下一份 Oracle 具名计划创建新版本/新目录，旧包只作历史输入。

### 2.5 其余同批历史回执（未逐行展开，原 bytes/pins 保留）

| 路径 | 处置 |
|---|---|
| `docs/reviews/v25-m1-b1-pause-and-failure-analysis-2026-11-12.md` | 原暂停/失败分析保留；其中 2 GiB 仅为当时门槛 |
| `docs/reviews/v25-m1-b1-review-reconciliation-2026-11-11.md` | 原 review 对账保留 |
| `docs/reviews/v25-m1-b1-source-checkpoint-2026-11-10.md` | 原 source checkpoint 保留 |
| `docs/reviews/v25-m1-b1-w1-implementation-receipt-2026-11-13.md` | 原 implementation receipt 保留 |
| `docs/reviews/v25-m1-b1-w1-release-amendment-proposal-2026-11-13.md` | 原 proposal 保留 |
| `docs/reviews/v25-m1-completion-recovery-plan-critique-2026-11-12.md` | 原 critique 保留 |

### 2.6 非 B1 的 `2147483648`（本修约不适用，保持原值）

| 路径 | 含义 |
|---|---|
| `v25/harness/m1_a4_suite.py:36` | A4 SQL evidence `rss_bytes=2147483648`，非 B1 owned/inner |
| `v25/harness/m1_a4_cases.py:50,146` | INT4 overflow 测试值，非 RSS |
| `v25/tests/fixtures/m1_a4_cases.json:1255,2745` | INT4/长度 fixture，非 B1 RSS |
| `v24/cordis/sql/41_lifecycle.sql:78,103,262`；`v24/cordis/dp2/test_install.py:395`；`v24/cordis/dp5/test_listeners.py:456` | priority/int32 边界，非 B1 RSS |
| `docs/designs/phase0-mineru-unblock.md:606`；`docs/plans/v15-real-provider-deepseek-plan-2026-09-29.md` | 其他版本/阶段预算，非 B1 |

## 3. 历史原证的原意（不追溯通过）

- 原 prefix 的 `owned2407383040 B > 2147483648 B` 与 `worker2366685184 B > 2147483648 B` 仍是对当时 2 GiB 合同的真实记录，仍是 `REJECTED_INCOMPLETE_ORIGINAL_PREFIX` 的依据之一。
- 2026-11-12 首次 full 的 `RSS2747531264 B > 2 GiB`、runtime02 的 `2215182336/2179678208 B`、prefix-03 的 `2306867200/2265481216 B`、diagnostic 的 `2346778624 B`、verify 的 `2183168000 B`、finite 的 `2328985600 B` 等历史测量，均保留原合同下的失败/未决含义。
- 这些数值低于 3 GiB 只是“在新阈值下的反事实”，**不是 PASS、不是新机会、不是对旧失败的追认**。任何未来批次都必须产生 fresh 采样、fresh 证据和独立审计。
- 原 72 义务的 `32 PROVED / 14 FAIL / 26 UNKNOWN`、Q 条件、P 唯一机会已耗、FULL1/FULL2 LOCKED、B1 UNVERIFIED / M1 INCOMPLETE 均不变。
- 本修约不授权无限重试，不删除旧 Q 条件，不把 `writer/evidence/resource-only UNKNOWN` 改成可触发 Q，不授予 FULL 或 release。

## 4. 需同步实现的实际预算来源（本轮 NOT_IMPLEMENTED）

以下为实际代码/测试来源，待 Oracle 具名计划批准后实施；本轮只登记，不修改。

| 层 | 路径:行 | 现内容 | 需同步的具名变更 |
|---|---|---|---|
| owner/guard | `v25/harness/m1_b1_process.py:18-20`（`LIMITS`）；执行点 `:674` | `group_rss_bytes=2 * GIB`；`row['group_rss_bytes'] > limits['group_rss_bytes']` | 改为 3221225472 B（3 GiB）的具名常量；保留 0.5 s 采样、`<=`/`>` 语义与 `memory_limit_kind` |
| guardian profile | `v25/harness/m1_b1_outer.py:633` | `limits=dict(..., owned_rss=2*GIB, ...)` | `owned_rss=3*GIB`，写入 `guardian-capability.json` |
| guardian check | `v25/harness/m1_b1_outer.py:752` | `resource_required(rss <= 2 * GIB, 'b1_guardian_rss_resource')` | `rss <= 3 * GIB`；owned 域仍含 live parent |
| reader/facts | `v25/harness/m1_b1_phase_facts.py:292,311` | 读取并转存 `owned_rss_bytes` / `group_rss_bytes`；本身无阈值 | 保留 reader 语义；新 acceptance/schema 必须能接受 3 GiB profile，旧 evidence 仍按旧 profile 解释 |
| test/control | `v25/tests/test_b1_recovery_controls.py:475` | `group_rss_bytes=2*GIB` 的 PLAN fixture | 改为 3 GiB，并同步任何 expected/profile pin；不得以新测试追溯旧失败 |
| gate profile | `v25/gate/b1_build_profile.json` | 已核：无 RSS 预算字段 | 预计无需改；若实施引入新 profile，须另具名 |
| 私有 reader/schema/package | `prompt-exports/**` B1 私有包 | 旧 2 GiB reader/profile/pins | 禁止原地改；由新 Oracle 计划创建新版本并重新签收 |
| 非 B1 | `v25/harness/m1_a4_suite.py:36` | A4 `rss_bytes=2147483648` | 不变 |

## 5. 新计划需落实的执行设计（授权边界内）

§1–§3 已固定 3 GiB 数值、owned/inner 范围、旧 2 GiB 历史原证与冻结合同的保留；本文件对 closeout deep plan / completion recovery plan 的前向 supersession 也已成立，§4 登记了对应的待实现预算来源。这些是执行输入，不再向 Oracle 或用户申请确认，也不得重新打开为决策门。新计划只需把以下执行设计写成可执行、可审计的具名条目：

1. **新 campaign**：定义新的 B1 prefix/finite campaign ID 与机会次数/边界；明确 fresh278 是否仍为唯一 prefix，候选、source、closure、pins 如何在新 campaign 内重建。旧 P 唯一机会已耗、Q NOT_TRIGGERED、FULL1/FULL2 LOCKED 不因新 campaign 自动改变。路径：`docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md` §4.4/§7/§9；`docs/reviews/v25-m1-b1-prefix-failure-and-consume-mapping-ruling-2026-11-14.md` §6。
2. **受影响资格**：逐项列出因 3 GiB 修订而需要重新资格化的对象（guard/profile/reader/test、acceptance schema、candidate/source/test profile、私有 reader/schema/profile/pins），并标明哪些旧资格与旧 evidence 仅前向 supersede、原样保留。新 acceptance 必须能接受 3 GiB profile；不得把旧 2 GiB 证据重判为 PASS，也不得对未受影响的历史资格重复签收。
3. **包**：给出新的私有 reader/schema/profile/package 版本、目录与 seal/签收方式；必要时同时定义新的 closure/execution package。禁止原地修改或重签 `prompt-exports/**` 旧包，旧包只作历史输入。
4. **序列**：按“实现 guard/profile/reader/test → 冻结新 source SHA/test profile/candidate → 新 campaign preflight → fresh prefix → fresh FULL1/FULL2 → 独立审计/验收”的顺序解锁；每步的入口、退出条件与停止点由新计划明确。Q 条件、其他预算（240 s/32 MiB/13 GiB/8 GiB/6 GiB/5.5 GiB/14400 s/14430 s/125/7997/jobs1/PG owner）与失败语义保持不变，不得用 UNKNOWN 触发 Q。
5. **失败取证**：新 campaign 的每次运行必须产生 fresh 采样与 fresh evidence，失败时保留 0.5 s 采样、owned/inner/worker/native maxrss 分列、终态分类、清理责任、原始 journal 与 artifacts；不得以重试覆盖失败、不得追溯旧失败为 PASS、不得删除或放宽任何 Q 条件。独立审计只在 fresh evidence 上出具 receipt。

## 6. 交付边界

本文件只完成文档修约与索引。实现、profile/test/reader 修改、生产/finite/测试运行、Git 暂存/提交/推送、Oracle 调用均未发生。`AGENTS.md` 的里程碑提交规则未触发：本轮是 `DOC_REVISION_ONLY` 文档工作包，不是里程碑实现，不产生里程碑测试/验收；按本工作包边界不进行 Git 写。
