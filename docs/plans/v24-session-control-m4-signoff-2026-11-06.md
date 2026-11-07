# v24 六动词会话控制 M4 签收与提交收口：计划（2026-11-06）

> **执行期修订（2026-11-07）**：W10 receipt 的临时副本已被系统清理，`6b32c4a7…e46f6` 当前不可复核。Oracle 裁定以 R0（SHA256 `49e62c21…`）替代为现存技术锚点；本计划中所有作为「当前证据」使用的 W10 引用均按 §3.1 读作 R0，W10 仅保留 historical/unverifiable 记录。
>
> 本文件是执行规格，不是执行结果。执行期只新增 `docs/**` 与 `v24/ui/README.md` 的说明性文字；既有的运行时/测试改动按入口字节原样暂存与提交，本计划不新增对其的修改，也不改 manifest 或历史证据字节。行号是计划时点快照，执行时以内容锚点复核。commit SHA 与 push 结果写入私有执行记录，不回写本文件。

## 1. 目标

把已技术验收的 v24 S0-M4 从「34/34 绿但 INCOMPLETE」推进到可审计的交付状态：

1. 把协调者的显式指令转写为八项逐条签收记录（每项写明状态、依据、接受什么、不声明什么）。
2. 清除当前态的 PENDING 表述，并修正 D1 键、W 编号、§0 状态三处不一致（另含 API `:774` 与 C-23 措辞）。
3. 离线复核 R0 receipt 的源码身份（W10 见 §3.1）。
4. 按选定强度完成提交前验证。
5. 逐路径暂存，提交一个代码 + 文档 + 签字快照的 M4 commit，推送 `main`。

任一签字为 `REJECTED` 时，整体转非 `main` 分支保存，`main` 保持 `994860d`；没有 `REJECTED`、但存在 `PENDING` 或授权不明时，停止在签字步骤，不暂存、不提交。

**不做**：不修运行时缺陷、不改 `store.py` docstring、不重建历史基线、不新增 M5 验收、不重写已完成里程碑。

## 2. 当前状态

### 2.1 基线

- `main` = `HEAD` = `994860d`（`v24: add session recovery and rollback groundwork`）；M1–M3 已分四次提交（`9965904`、`5dc0de9`、`c21198e`、`994860d`）。
- 工作树 = **22 个修改 + 13 个未跟踪**，共 35 条路径，全部未暂存。`uv.lock` 与 `.gitignore` 等于 HEAD，index 为空。
- 未跟踪输入：`docs/investigations/v24-session-control-m4-blocked-2026-11-06.md`、本计划、`docs/plans/v24-session-control-m4-closeout-2026-11-06.md`、`docs/reviews/v24-session-control-m4-plan-critique-2026-11-06.md`、`docs/reviews/v24-session-control-m4-signoff-critique-2026-11-06.md`，以及 8 个新增代码/测试文件（见 §5.2）。

### 2.2 技术验收

- 现存权威运行 R0：`/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json` → **34/34，exit 0，无 `[SKIP]`**；receipt `status=complete`、`milestone_acceptance=true`，整文件 SHA256 `49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`；`source_after` 的 32 个文件与当前树逐一相等。W10 receipt（`6b32c4a7…e46f6`）的临时副本已被系统清理，仅作 historical/unverifiable 记录。
- 独立只读保全：`uv run python v24/ui/test_m5_evidence_preserved.py` exit 0。
- 冻结证明（相对 `994860d`，两条均空）：`v24/sql v24/load.py v24/host/deepseek.py`；`v24/s1..s12`。
- `57e2c1e` 比较在本计划基线 `994860d` 上已为红：6 个既有文件（`v24/s1/test_g1.py`、`v24/s9/test_g8.py`、`v24/sql/50_permissions.sql`、`v24/s10/README.md`、`v24/s11/README.md`、`v24/s9/README.md`）。这是既有漂移，**不修**；冻结证明继续相对 `994860d`。

### 2.3 源码身份的覆盖边界（执行前必读）

`v24/ui/m4_source_manifest.json` 的 32 个文件：

- `v24/session/*.py`（**包含** `test_session_verbs.py`、`test_session_driver.py` 等 session 目录内测试）；
- `v24/host/worker.py`、`v24/host/plugins.py`；
- `v24/ui/{control,session_backend,session_app,app,run_m4_checks}.py`；
- `v24/sql/**`、`v24/load.py`、`v24/s1/setup_db.py`、manifest 自身。

**不包含**：`docs/**`、`v24/ui/test_*.py`（`test_session_api.py`、`test_m4_checks.py`、`test_real_entry.py`、`test_session_backend.py`、`test_m5_evidence_preserved.py`）、`v24/host/test_worker_phases.py`、`v24/s13/**`、Cordis 测试。

推论：

1. 只改 `docs/**` 或 `README.md` 不会使 R0 receipt 失效。
2. receipt 不能证明未纳入 manifest 的测试脚本在 R0 之后未被修改；完整重跑只能证明**当前**测试与实现通过，不能追溯补证历史身份。
3. 身份不一致时不能直接断言「运行时代码被改」——也可能是 session 测试增删改。必须逐文件输出差异再分类。

### 2.4 八项签字的性质

| # | 项目 | 性质与代码事实 |
|---|---|---|
| 1 | §5.3 重新解释：允许机械拆分 `worker.py`，结算与 journal 语义不变 | 合同解释；`split_equivalence` + s10–s12 证明 |
| 2 | 进程不变量重述：「至多一个已 offload dispatch 在飞；其间 owner 只可为**其他** scope 内联 host effect」 | **八项中唯一直接改写运行时 docstring 的合同变更**（`v24/host/worker.py:3-4`）；不签即推 `main` 等于未授权变更 |
| 3 | D3 + D6：34 条为 M4 权威；Cordis 三门属 M4；`test_audit_m5.py` 退出必跑清单 | 验收权威；不签则 34/34 不算被认可的 M4 门 |
| 4 | API owner：`max_waiters=256`、`session_busy` 可重试、driver 失败映射 `provider_unavailable` | API 参数/范围；错误码已在 `docs/designs/v24-session-control-api-2026-11-05.md:678`、`:762-774`，**不是**新增错误码 |
| 5 | 名称更正：`store_generation` → `session_revision` | 纯勘误；全仓库无前者 |
| 6 | 真实延迟口径：model offload 可响应 ≠ 任意 tool 执行可响应；`start` 上界是内联 host effect 之和 | 验收范围收窄 |
| 7 | C-5：接受「scope 已建、`command_start` 未提交」的孤儿 scope 不可恢复 | 风险接受；无代码影响 |
| 8 | C-23：接受 turns/sessions 两文件既有部分写窗口，修正「一次原子写」措辞 | 风险接受 + 文档勘误 |

第 4 项的授权不能从旧记录自动外推。`docs/reviews/v24-session-control-decision-record-2026-11-05.md:12` 已把用户 2026-11-05「按照决策继续推进」记为产品/API/数据/runtime 四类 owner 的统一实施授权；签字指令必须**明确援引该行**，或明确指定 API owner 身份，否则第 4 项只能记 `PENDING`。

### 2.5 PENDING 标记与文档不一致

当前 PENDING 位置（执行时以内容锚点复核）：

| 文件 | 位置 | 现状 |
|---|---|---|
| 收尾计划 | `:8`、`:685`、`:693`、`:846-857`、`:870` | 里程碑 INCOMPLETE；八项全部 PENDING |
| 原计划 | `:311`、`:313` | 「协调者签字仍待定」；S0-M4 状态 INCOMPLETE |
| 决策记录 | `:170`、`:191-197` | 「M4 仍 INCOMPLETE」「签字与验收边界」 |
| 偏差台账 | `:436-447` | `SC-M4-*` 八行，多处 pending |
| 覆盖矩阵 | `:565`、`:575-578` | INCOMPLETE；签字 pending |
| `v24/ui/README.md` | `:5`、`:15`、`:19` | INCOMPLETE；风险接受 pending |
| API 文档 | `:774` | 「API owner 签字仍待…」（此前简报遗漏） |

必须修正的不一致：

1. **D1 事件页去重键**：计划 D1 正文写 `(run_id, after_event_seq)`；代码 `v24/session/service.py:897-899` 的键是 `(run_id, registration, after)`，语义上即 `(run_id, registration_generation, after_event_seq)`，与 §11 C-1 一致。**改 D1 正文，不改代码。**
2. **§5 的 W 编号漂移**：不只是三行。规则：§5 每行的「顺序」列 = §6 中 Key files 含该文件的全部 W 编号，连续编号用区间写法；W9 的「两个 session gate」按 `test_session_verbs.py` + `test_session_driver.py` 解释。按此规则需要改的行：

   | 文件 | 当前 | 推导值 |
   |---|---|---|
   | `service.py` | W1→W5 | W1/W2/W4/W5/W7 |
   | `models.py` | W4 | W2/W4 |
   | `driver.py` | W4 | W4–W7 |
   | `session_backend.py` | W2/W6 | W2/W6/W7 |
   | `app.py`、`session_app.py`、`test_session_api.py`、`test_real_entry.py` | W7 | W8 |
   | `run_m4_checks.py`、`test_m4_checks.py`、`test_m5_evidence_preserved.py` | W8 | W10 |
   | `test_session_verbs.py` | W1/W4–W7 | W1/W2/W5/W9 |
   | `test_session_driver.py` | W4–W7 | W4–W7/W9 |
   | `test_session_backend.py` | W2/W6 | W2 |
   | `README.md` | W10 | W8/W11 |
   | 原计划 `v24-session-control-plan-2026-11-05.md` | W10 | W10/W11 |
   | 决策记录、API、matrix、ledger | W10 | W11 |

   其余行已与 §6 一致；执行时以 §6 当前内容复核，若 §6 自身有误，先修 §6 再按同一规则推导。
3. **§0 状态与 DoD**：§0 只有四条技术条件且均已满足，INCOMPLETE 依据只在 §6/§10。按 §3 的 O2 裁定改写为三轴状态 + 整体关闭条件；四条技术 DoD 原文保留。
4. **C-23 措辞**：文档统一为「逐文件原子替换」；`v24/session/store.py:623-629` 的 docstring 仍写 "one atomic write"，该文件冻结，不改，只在 ledger 记为已知文字残余。
5. **无自引用 SHA**：提交前写好的文档不能引用本次 commit 的 SHA；「提交」一轴只写「随本提交落盘；远程包含由 Git 与私有执行记录证明」，不预写「已推送」。
6. **未跟踪文件的空白检查**：`git diff --check` 不覆盖未跟踪文件；暂存后必须跑 `git diff --cached --check`。

### 2.6 仓库惯例

- 签字不是签名行，而是**逐项列举 + 状态词**（`PENDING / ACCEPT / REJECTED`）。现行格式见收尾计划 §10 与决策记录 `:192-196` 的签字边界段；机器可读 JSON 先例是 `docs/reviews/v24-ui-m5-evidence-abandonment-2026-11-04.json`（该 JSON 有实际消费者，本签字没有）。
- 里程碑收尾惯例是**一个 commit 同时包含代码与 docs**：`da293a9`（M5，21 文件）、`a41ce22`（Tool/Plugin M5，7 文件）；docs-only 验收提交先例是 `3a1be85`。
- 提交信息 `<版本>: <祈使句摘要>`；`AGENTS.md` 禁止 `git add -A`/`git add .`、禁止 `--no-verify`、禁止 force-push `main`；push 被拒先 `fetch`/`rebase`，无法安全合并则停下问用户。
- `prompt-exports/` 已被 `.gitignore` 忽略，且 `git ls-files -- prompt-exports/` 为空；Oracle 导出与 receipt 归档不提交。

## 3. 决策（Oracle 裁定）

> 本节由 Oracle 在 2026-11-06 一次性裁定；每项记录选择、理由与可推翻条件。Oracle 的裁定只解决计划选项，**不代替**八项签字。O1/O3/O6 属范围或授权偏好，取保守默认；O2/O4/O5 属工程判断。

| ID | 决策 | 选择 | 理由与推翻条件 |
|---|---|---|---|
| O1 | 签字载体 | **A**：决策记录 §9.1 为权威，其余镜像 | 本次签字没有代码消费者；M5 的 JSON 有实际读取者，不能直接类比。新增 JSON 只会多一份会漂移的平行记录，并再增加一条提交路径。推翻条件：出现必须消费机器可读签字的审计器。 |
| O2 | §0 状态结构 | **B**：三轴 + 整体关闭条件 | 四条技术 DoD 原文保留；另立「技术 complete / 治理 accepted / 已提交」的关闭判据，避免让已绿的 receipt 事后变成「不满足 DoD」。推翻条件：仓库强制要求所有关闭条件进入同一 DoD 列表。 |
| O3 | 未决签字的处理 | **A**：`PENDING`/授权不明即停止，不暂存不提交 | `PENDING` 不是决定，提交它等于制造「待签提交」；用户已明确要求未完成 checkpoint 不暂存、不提交，收尾计划 §10 也保持 INCOMPLETE。只有 `REJECTED` 转 fallback。推翻条件：用户明确授权保存未决 checkpoint 并定义其分支语义。 |
| O4 | 提交前验证强度 | **B**：完整 34 条重跑，放在文档改写之后 | manifest 覆盖不到 UI/host/S13/Cordis 测试脚本；`AGENTS.md` 要求测试实际跑过。重跑必须对应即将提交的最终字节，故在 S2 之后执行。推翻条件：能核验所有未纳入 manifest 的脚本自 W10 未变，并明确决定复用旧结果。 |
| O5 | §5 W 编号修正范围 | **B**：按 §6 Key files 全量机械对齐 | 只改三行会留下同类漂移；按 §2.5 的规则与表逐行推导。推翻条件：§6 本身已被新的正式索引取代。 |
| O6 | fallback 分支是否推送 | **A**：只留本地 | 未签收状态不是远程交付；`AGENTS.md` 只对 `main` 的里程碑规定 push，分支推送需要显式授权。推翻条件：签字指令明确授权推送该分支。 |

Oracle 同时确认：八项签字是用户/API owner 的输入，裁定不代替签字；实际 SHA 与 push 结果只进私有记录。

固定约束（不提交 Oracle 作为可选项）：单 commit；逐路径暂存；不跳 hook；不 force-push；不改运行时/manifest/历史基线；任一 `REJECTED` 整体转 fallback，无 `REJECTED` 时 `PENDING` 停止。

## 3.1 执行期修订（2026-11-07）

本节由 2026-11-07 执行时的 Oracle 裁决追加，修订本计划中依赖 W10 原件的操作规则；§1–§3 的裁定本身不变。协调者 2026-11-07 明确将八项决定权委托给 Oracle，故 §3 的「裁定不代替签字」按该委托执行；签收记录见决策记录 §9.1。

1. **W10 丢失。** W10 receipt 的 `/private/tmp` 副本已被系统清理，`6b32c4a7…e46f6` 当前无法复核。保留为 historical/unverifiable，不作完成判据。
2. **R0 替代。** 现存锚点为 `/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json`，SHA256 `49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`；`status=complete`、34/34、无 `[SKIP]`，`source_after` 的 32 个文件与当前树逐一相等，离线 12 项断言全过。
3. **R1。** 所有受跟踪文档定稿后完整重跑 34 条生成 R1；完成判据为 `R0.source_after == 当前 manifest map == R1.source_before == R1.source_after`，且 R1 `complete`、34/34。
4. **路径集合。** 工作树实际为 37 条 = 35 条任务路径 + 2 条与本任务无关的 v25 文档（`docs/designs/v25-rust-control-pump-2026-11-06.md`、`docs/plans/v25-rust-control-pump-2026-11-06.md`）。两条例外保持未暂存、未提交；暂存与提交仍恰为 35 条。
5. **归档。** §4.9 的 `w10/` 更名为 `r0/`；归档内容为 R0/R1、日志、入口快照、离线报告、签字来源与执行记录。

## 4. 设计

### 4.1 签字输入合同

有效签字必须同时满足：

1. 协调者对第 1–8 项**逐项**给出 `ACCEPT`、`REJECTED` 或 `PENDING`，不得只写「同意」。
2. 第 4 项附带授权来源：明确援引 `docs/reviews/v24-session-control-decision-record-2026-11-05.md:12` 的四类 owner 统一授权，或写出 API owner 身份/代理授权。
3. 主路径（八项全 ACCEPT）的同一指令必须明确授权「单个 M4 commit + push origin main」；fallback 分支默认只在本地保存，不需要推送授权，只有显式授权才推送。
4. 记录实际决定者、角色、时间（含时区）与原话出处；实施者不得代签，不得从「D1–D8 Adopted」推出签字。

判定顺序（先判拒绝，再判未决）：

1. 存在任何实际 `REJECTED` → 进入 fallback；其余未表态项如实记 `PENDING`，不得补造决定；fallback 是本地分支保全，不要求推送授权。
2. 否则，八项全 `ACCEPT` 且第 4 项授权有效 → 主路径；缺主路径的 commit+push 授权则停在 S1。
3. 否则（有 `PENDING` 或授权不明）→ 停在 S1，不暂存、不提交。

给协调者的签收请求模板：

```text
请对 v24 M4 收尾计划 §10 八项逐项给出 ACCEPT / REJECTED / PENDING：
1 §5.3 机械拆分解释
2 进程不变量重述
3 D3+D6 gate 治理
4 API owner（max_waiters=256 / retryable session_busy / provider_unavailable）
5 store_generation → session_revision
6 model-only 真实延迟口径
7 C-5 孤儿 scope 残余
8 C-23 两文件部分写窗口
第 4 项请明确援引决策记录 :12 的统一授权，或指定 API owner。
并授权：单个 M4 commit + push origin main。fallback 默认只在本地保存；如需推送分支请另行明说。
```

### 4.2 规范签收记录

权威记录放在决策记录 §9 新增小节「§9.1 协调者签收（2026-11-06）」。每项固定字段：

| 字段 | 约束 |
|---|---|
| `id` | `SC-M4-S1` … `SC-M4-S8`，恰好八项、不重复 |
| `title` | 固定项目名 |
| `status` | `PENDING / ACCEPT / REJECTED` |
| `basis` | 文件 + 章节/方法 + 行号；执行时核对 |
| `proposed_acceptance` | §4.3 的 ACCEPT 文本；即使 REJECTED 也保留为「提议文本」，不得读成已接受 |
| `limitations` | §4.3 的「不声明」；必填，不能空 |
| `reason` | `REJECTED` 必填；`PENDING` 写缺失输入；`ACCEPT` 可空 |
| `authority_basis` | 每项必填：谁授权、依据哪行/哪份指令 |
| `decision_source_ref` | 原话引用，或私有证据中的稳定引用；不得只写「用户同意」 |
| `decided_at` | 实际决定时间，ISO 8601 含时区；不得用计划日期代填 |
| `decided_by` / `acting_as` | 实际决定者与角色 |

状态词只有三个；不设「部分接受」「有条件接受」。条件未满足即 `PENDING`。聚合规则：任一 `REJECTED` → 整体 rejected；八项全 `ACCEPT` → accepted；其余 → pending。`abandoned` 只用于证据放弃，不等于签字。

§9.1 末尾另写一行 `overall: accepted|rejected|pending`，按聚合规则生成；该行不是第九项，也不改变八项逐条记录。

§9.1 定稿后计算该小节的 SHA256，写入私有入口/签收证据；暂存前重算。若与批准时不同，视为签收文本被改：实质性改动回到 S1 重新确认，仅镜像的编辑性修复不算。

### 4.3 八项接受文本

以下文本在签字时按实际决定填写状态；ACCEPT 段作为 `proposed_acceptance`、不声明段作为 `limitations` 原样落账（REJECTED 时也保留为提议文本）。未单列「依据」的项，按 §2.4/§2.6 的引用与 34 条结果填写，不得留空。

**SC-M4-S1 — §5.3 机械拆分解释**
- ACCEPT：原计划 §5.3「不改 worker 的 run/effect 结算」解释为不改 run/effect 结算与 journal 语义；允许把 `HostWorker` 机械拆分为 prepare/execute/finish，`run_once` 保留签名、行为等价。
- 依据：`test_worker_phases.py` 的 `split_equivalence`；s10–s12 在 34 条中全绿。
- 不声明：不批准第二套结算算法；不改 journal 格式或写路径；§5.3 原文不动。

**SC-M4-S2 — 进程不变量重述**
- ACCEPT：以 `v24/host/worker.py:3-4` 原文为准——「At most one offloaded dispatch is in flight; while it is, the owner may inline host-class effects only for other scopes.」它取代决策记录 §1 所引的「One process, at most one in-flight effect」。
- 不声明：不允许多于一个 offload；不开启 tool/resource offload；`journal.py` 单写者语义不变。**「journal.py 与新不变量冲突」经实测不成立**，不据此改任何文件。

**SC-M4-S3 — D3 + D6 治理调整**
- ACCEPT：`run_m4_checks.py` 的 34 条为 M4 唯一权威门；Cordis 三门属于 M4；`test_audit_m5.py` 退出必跑清单，历史证据由独立只读 `test_m5_evidence_preserved.py` 保全。
- 不声明：不批准修改历史基线、`audit_m5.py`、`test_audit_m5.py`、`resume-baseline.json`、`wi3-retained-manifest.json`；不表示 M5 完成；不声称历史快照重新通过。

**SC-M4-S4 — API owner**
- ACCEPT：`max_waiters` 默认 256；超额登记返回 `session_busy`（retryable=true），不淘汰既有 waiter；`/close` 在 dispatch 在飞时返回可重试 `session_busy`；driver 进入 FAILED 时在途 waiter 使用已有 `provider_unavailable`。
- 依据：`docs/designs/v24-session-control-api-2026-11-05.md:762-774`。
- 授权：援引 DR:12，或指定 API owner。
- 不声明：不新增动词，不新增错误码；六动词、cursor 与 wake 语义不变；也不表示同一个 FAILED driver 实例可以恢复。

**SC-M4-S5 — 名称更正**
- ACCEPT：决策记录 §2 中的 `store_generation` 更正为 `session_revision`。
- 依据：`grep -rn 'store_generation'` 无命中；决策记录 §2 使用旧名。
- 不声明：不声称 turns 新增了持久字段，也不声称发生了迁移。

**SC-M4-S6 — 真实延迟口径**
- ACCEPT：M4 的响应性只覆盖 model-only offload；`start` 的上界是内联 host effect 之和；0.25 s 是目标扫描间隔，不是响应上界。
- 不声明：不承诺任意 tool/resource（含 bash）执行期间的控制响应时间；fake 的 1 s barrier 不证明真实 DB setup 也有 1 s 上界。

**SC-M4-S7 — C-5 残余**
- ACCEPT：「scope 已建、`command_start` 未提交」窗口中的孤儿 scope 在崩溃后不可定位、不可恢复。
- 依据：`v24/ui/session_backend.py:252-261`（`create_scope`/`install_tools` 在 `start_run` 之前，尚无持久 session 记录）。
- 不声明：不声称具备完整 start-intent 恢复；不新增持久 setup 状态；也不授权任何自动清理/回收算法。

**SC-M4-S8 — C-23 残余**
- ACCEPT：turns 与 sessions 两个文件之间存在既有的部分写窗口（先 turns 后 sessions）；文档措辞统一为「逐文件原子替换」。
- 依据：`v24/session/store.py:669-670`。
- 附注残余：`v24/session/store.py:623-629` 的 docstring 仍写 "one atomic write"；该文件冻结，本次不改，只在 ledger 记录位置与原因。
- 不声明：flock 不把两次 `os.replace` 变成一次事务；不声称有数据修复。

### 4.4 镜像落账位置

权威记录是决策记录 §9.1；其余五处是当前态镜像：收尾计划 §0/§10、API `:774`、台账追加节、矩阵追加节、`v24/ui/README.md`。原计划 §3 S0-M4 末尾只加状态指针，属历史块，不参与元组比较。以内容锚点为准；改完后六处必须能机械对齐。

| 文件 | 改法 |
|---|---|
| 决策记录 `:170`、`:191-197` + 文末 §9.1 | 新增 §9.1 权威记录；旧「M4 仍 INCOMPLETE」状态句与「签字与验收边界」的 PENDING 列表改为指向 §9.1；R0/W10 receipt 证据段保留 |
| 收尾计划 `:7-8`、`:685`、`:693`、`:846-857`、`:870` | 三轴状态 + 整体关闭条件（技术 complete + 八项有效 ACCEPT + 一个 commit 被 `origin/main` 包含）；W11 Done-when 补「八项已落账」；§10 改为签收结果表 |
| 原计划 `:311-313` | §5.3 解释行末「签字仍待定」改为指向 §9.1；S0-M4 状态行按三轴/指针改写；§5.3 合同原文不动 |
| API `:774` | 「API owner 签字仍待…」改为签收状态 + §9.1 引用 |
| 偏差台账 `:436-447` | 主路径加「historical, superseded」横幅；fallback 保留当前态并改真实状态。文末追加签收节：八个 ID/状态、R0 receipt 路径/SHA（W10 标 historical/unverifiable）、离线复核结论、`SC-M4-C23-DOCSTRING` 残余 |
| 覆盖矩阵 `:565`、`:575-578` | 同横幅规则；文末追加签收节：八个 ID/状态、R0/离线证据与命令引用 |
| `v24/ui/README.md` `:5`、`:15`、`:19` | 状态驱动：主路径写 `accepted` + 日期；fallback 写 `rejected`/`pending` + 原因。不得在未签收时预写 accepted；保留 receipt 引用 |
| 本计划 | 补 §3 裁定与 §4 文本；实际 SHA/push 结果只进私有记录 |

当前态镜像按职责携带状态：决策记录 §9.1、收尾计划 §10、台账追加节、矩阵追加节必须含八个固定 ID 与各项实际状态；API `:774` 只承载第 4 项并引用 §9.1；`v24/ui/README.md` 只承载三轴总状态与 §9.1 引用。机械比较时，对含八项的四处比较 ID/状态元组；API/README 只比较对应项与引用是否存在。「historical, superseded」横幅只在主路径（八项全 ACCEPT）加；fallback 下不得标 superseded，保留当前态并写 `REJECTED`/`PENDING` 与原因。canonical 的 `reason` / `authority_basis` / `limitations` 单独核对。矩阵追加节还必须带 R0 或离线复核的命令与退出码。

**时序**：V-post 完整重跑之后，不得再把新结果编辑进受跟踪镜像；新 receipt 的 SHA 只进提交信息与私有执行记录。若确要改受跟踪文字，必须重跑完整 V-post。

**PENDING 判据**（可执行）：

```bash
grep -n -E 'PENDING|仍待|签字仍待|pending coordinator|signature pending' \
  docs/plans/v24-session-control-m4-closeout-2026-11-06.md \
  docs/plans/v24-session-control-plan-2026-11-05.md \
  docs/reviews/v24-session-control-decision-record-2026-11-05.md \
  docs/reviews/v24-ui-deviation-ledger-2026-11-01.md \
  docs/reviews/v24-ui-conformance-matrix-2026-11-01.md \
  docs/designs/v24-session-control-api-2026-11-05.md \
  v24/ui/README.md
```

每处命中必须满足之一：位于带 superseded 横幅的历史区段；位于 S0-M1 历史正文；或状态值本身是 `PENDING` 且当前已走 fallback/停止分支。

### 4.5 Receipt 离线复核

只读；不执行 receipt 中记录的命令；不打开数据库、不启动 provider。

**信任顺序**：先校验 receipt 整文件 SHA256，再把 receipt 记录的 runner/manifest 摘要与当前文件比较（不一致即停止），最后才用 `importlib` 加载 runner（写法同 `v24/ui/test_m4_checks.py:17-20`）。

**断言**（全部成立）：

1. `sha256(receipt_bytes) == 49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`（R0；W10 见 §3.1）。
2. `format == "v24-session-m4-acceptance-v1"`。
3. `status == "complete"`、`milestone_acceptance is True`、`checks_passed is True`、`only is None`。
4. `expected_checks == executed_checks == len(results) == 34`，顶层 `errors == []`。
5. `source_hashes(ROOT, manifest) == receipt.source_before == receipt.source_after`；无空摘要。
6. `receipt["source_manifest"] == runner.SOURCE_MANIFEST`；顶层 `receipt["source_unchanged"] is True`。
7. 每条 result：`exit == 0`、`passed is True`、`errors == []`、`source_unchanged is True`、前后 map 等于顶层 map。
8. 按顺序核对 `id/group/argv/expect_exit/expect_last_contains` 与 `runner.CHECKS`（含 S13 展开）。
9. 34 份日志路径唯一、存在；`sha256(log) == row.sha256`；末行等于 `last_line`；字节中无 `[SKIP]`。
10. receipt 内 `command` 的解释器绝对路径只作历史记录，不要求等于当前 `sys.executable`；其参数尾部必须等于 `argv`。
11. 复核过程中 receipt 字节不变；报告只输出状态、计数、路径与摘要。
12. 每项断言写入私有复核报告：断言号、通过/失败、失败对象；不得只给汇总。

**不一致处理**：停止 staging，输出增/删/改的具体文件或失败条目，保留原 receipt；不改 manifest、不改 receipt、不自动恢复调用方已有修改，交回实现/验收责任方分类。

### 4.6 提交前验证

**V-pre**（签字后、文档改写前；全部只读）：

```bash
git rev-parse HEAD main origin/main            # 三者均为 994860d
git status --porcelain=v1 -uall                # 与 §5.2 的 35 路径集合相等（解析后比较路径与 M/?? 类型）
git diff --cached --exit-code                  # index 为空
git diff --exit-code HEAD -- uv.lock .gitignore
git diff --exit-code 994860d -- v24/sql v24/load.py v24/host/deepseek.py
git diff --exit-code 994860d -- v24/s1 v24/s2 v24/s3 v24/s4 v24/s5 v24/s6 \
    v24/s7 v24/s8 v24/s9 v24/s10 v24/s11 v24/s12
git check-ignore prompt-exports/ && test -z "$(git ls-files -- prompt-exports/)"
UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1 \
  uv run python v24/ui/test_m5_evidence_preserved.py
```

**必做**：§4.5 的离线复核；记录复核脚本标准输出（只含状态/计数/摘要）。**V-pre 不重跑 34 条**：重跑必须对应文档改写后的最终字节，放在 V-post。

**V-post**（S2 文档改写完成后、暂存前）：

1. 重跑两条冻结 diff + 离线身份复核 + PENDING 判据；比较入口快照（路径/类型/模式/SHA256；允许 `docs/**` 与 `v24/ui/README.md` 的文字变化，排除 ignored evidence、`.pgdata`、`.venv`）。
2. 先设 `M4_FRESH_FULL_LOG_DIR=/private/tmp/v24-m4-fresh-<UTC>`（不得预先创建；不是归档目录），再用它跑完整 34 条：

   ```bash
   UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1 \
     uv run python v24/ui/run_m4_checks.py --log-dir "$M4_FRESH_FULL_LOG_DIR"
   ```

3. 新 receipt 必须 `complete`、34/34、无 `[SKIP]`；对其实施 §4.5 的同一套断言（SHA 用新值），并核对新 receipt 的 `source_before`/`source_after` 与 R0 的 `source_after` 完全相等；不等说明 manifest 内字节在 R0 后被改，STOP 并逐文件分类。
4. 重跑后立即比较入口快照（同上），并跑 `git diff --exit-code HEAD -- uv.lock`；任一不符即 STOP。
5. R0 receipt 与新 receipt 并存。受跟踪文档只引用 R0 receipt（W10 仅 historical/unverifiable）；新 receipt 的 SHA 只写进 commit message 的 `Tested:` 行与私有执行记录（不回写本文件）。
6. 对**入口快照中的每个非文档路径**重新计算 SHA256，与快照及（manifest 成员）R0/new receipt 的 `source_after` 比较；任何不一致 STOP。

**暂存后**：

```bash
git status                           # 按仓库约定复查暂存区
git diff --cached --name-only        # 等于 §5.2 的 35 条集合
git diff --cached --check
git diff --cached | grep -nE '(sk-[A-Za-z0-9]{16,}|API_KEY[[:space:]]*=[[:space:]]*[^[:space:]$"]|Authorization:[[:space:]]*Bearer[[:space:]]+[A-Za-z0-9])'
```

最后一条应无命中；有命中则逐文件确认，不得自动提交。`git diff --check` 不覆盖未跟踪文件，因此这一步必须用 `--cached`。**暂存 blob 复核**：对 `git diff --cached --name-only` 中每个非文档路径，用 `git show :<path>` 计算 SHA256，与入口快照及 receipt map 比较；不一致则 `git restore --staged <path>` 并 STOP。**提交后**：对 `git show --stat` 中的非文档 blob 再算一次 SHA256，与入口快照比较；确认 `git status` 无本任务残留；任何不符不得 push。

### 4.7 状态机与失败分支

```text
S0 前置：基线/路径/index/入口快照核对通过? ──否──► STOP，报告差异
  │是
S1 签字：存在 REJECTED? ──是──► F（fallback；其余未表态记 PENDING）
  │否
  ├─ 八项全 ACCEPT + 第4项授权 + 主路径 commit/push 授权? ──否──► STOP，不暂存
  │是
V-pre ──失败──► STOP
  │
S2 文档改写（§4.4 + §2.5/§5.1）──► V-post: 冻结/身份/PENDING → 重跑 34 条 → 新 receipt 断言 ──失败──► STOP
  │
S3 逐路径 git add ──► 暂存检查 ──失败──► git restore --staged <path>；STOP
  │
S4 git commit（不带 --no-verify）──非 hook 失败──► STOP；hook 产生 dirty ──► 不 push
  │
S5 fetch → 比较 origin/main 与 994860d
  ├─相同──► push origin main ──► DONE（再 fetch 验证包含）
  └─前移──► 逐路径检查 994860d..origin/main
           ├─触及受保护集合/冲突──► rebase --abort；STOP 问用户
           └─完全不触及──► rebase → 完整重跑 V-post（34 条 + 新 receipt 断言 + 镜像/PENDING + 快照）→ 绿则 push
```

受保护集合 = §5.2 的 35 条路径 + 冻结集合（`v24/sql`、`v24/load.py`、`v24/host/deepseek.py`、`v24/s1..s12`）+ 任何会改变已签收语义或文字的路径（含 `AGENTS.md`、manifest、runner）。

| 触发 | 处理 | 禁止 |
|---|---|---|
| 工作树与 35 路径不符 | STOP，报告多/少 | 把多余文件顺手加入 |
| R0 receipt/日志缺失 | 停止；不得用新 receipt 冒充旧 SHA | 改写 receipt |
| `now != source_after` | 逐文件输出差异并分类（运行时 vs session 测试） | 改 manifest 掩盖 |
| 冻结 diff 非空 | STOP | 修改 6 个既有漂移文件；改回 `57e2c1e` 口径 |
| 重跑红或 `[SKIP]` | STOP；M4 保持 INCOMPLETE | 放宽门；提交 main |
| 镜像元组不一致 | 回 S2；实质性签收文本改动回 S1 重新确认 | 只改镜像、不改 canonical |
| 复核/重跑被中断 | 保留并标记 partial output 为 incomplete；换新目录重试；从最后已记录结果续 | 复用 partial receipt；把期望当结果 |
| hook 失败并弄脏工作树 | 修根因；只清理 hook 产生的未暂存改动；不 push | `--no-verify`；带脏树 push |
| 非 hook 提交失败 | STOP，保留暂存区，记录错误 | 反复重试掩盖 |
| 网络/认证失败 | 保留本地 commit，记录错误，不声称交付 | 改历史/force |
| 上游变更触及受保护集合 | abort，问用户；需重新签收则回 S1 | 自行合并受保护字节 |
| 上游变更完全不触及 | rebase 后完整重跑 V-post，新 receipt | 复用 rebase 前结果 |
| 签字 `PENDING`/授权不明（无 `REJECTED`） | 停止，列缺失输入 | 代签；转 fallback 制造决定 |
| push 非快进 | fetch → 判断 → rebase → 完整重验 → 重推 | force / `--force-with-lease` / `reset --hard` |

### 4.8 Fallback 分支

触发：任一签字 `REJECTED`。在 staging 前：

```bash
git switch -c v24/session-control-m4-signoff-rejected-20261106
```

名称已存在则用最小未占用后缀 `-02`、`-03`，不覆盖。文档保留 M4 INCOMPLETE，逐项写真实状态、拒绝原因、重新进入主路径的条件。技术/冻结/保全检查仍须通过。提交信息：

```text
v24: preserve session-control M4 rejected sign-off state
```

是否推送：O6=A，只留本地，不推送；只有签字指令显式授权才 `git push -u origin <branch>`。分支文档写实际状态：被拒项写 `REJECTED` + `reason`，未表态项写 `PENDING`；不得写成全部 pending。`git rev-parse main` 必须仍为 `994860d`。不得 cherry-pick 回 `main`。

### 4.9 证据保留

归档是独立步骤，位于 V-post 之后、S3 暂存之前；失败即停止 staging。只创建在 `prompt-exports/` 下，**不写入** `prompt-exports/v24-m5-evidence/`，不递归复制历史 evidence 树，不纳入 Git。

```text
prompt-exports/v24-m4-acceptance-<UTC-stamp>/
├── r0/                       # R0 receipt + 34 份日志，字节原样（W10 副本已丢失）
├── fresh/                    # 从 `$M4_FRESH_FULL_LOG_DIR` 复制的新 receipt + 34 份日志
├── entry-snapshot.json       # 路径/类型/模式/SHA256 + 明确排除集
├── offline-report.md         # 逐断言通过/失败 + 失败对象
├── index.tsv                 # 原路径 → 归档路径 → SHA256
├── decision-source.md        # 签字来源引用 + §9.1 的 SHA256
└── execution-record.md       # commit SHA、push 返回、远程包含、验证摘要
```

- 归档根以 0700 独占创建；`w10/`、`fresh/` 为子目录，文件 0600。运行器只对叶子目录 `chmod 0700`，不依赖 `mkdir(parents=True)` 保证根权限。
- 运行器的 `--log-dir` 必须是**尚不存在**的目录；不能拿归档根或 R0 目录当 `--log-dir`（`run_m4_checks.py:85-99` 拒绝已存在目录）。
- 复制 R0 receipt 与 34 份日志后逐文件重算 SHA，必须与原值一致；receipt 内的绝对 `log` 路径不改，由 `index.tsv` 映射。
- 新 receipt 从 `$M4_FRESH_FULL_LOG_DIR` 复制到 `<archive>/fresh`；中断留下的 partial 目录标记为 `incomplete`，不复用、不暂存、不作为证据，重试换新目录。
- 归档内容补齐后再复核权限与哈希，通过才进入 S3；任何失败停止。

本归档位于本机 `prompt-exports/`，gitignored，不是远程备份，也不独立于本机；不声称 off-host 持久或独立审计。保留责任与期限由用户/协调者决定。

执行结果（commit SHA、push 返回、远程包含关系、验证摘要）写入 `execution-record.md`，不回写受跟踪文档。

## 5. 逐文件影响

### 5.1 本次编辑

| 文件 | 改什么 |
|---|---|
| 本计划 | 补齐 §3 裁定与 §4 文本；实际 SHA/push 结果只进私有记录 |
| 原计划 | §5.3 解释行与 S0-M4 状态行加指针；§5.3 合同原文不动 |
| 收尾计划 | §0 三轴 + 整体关闭条件；D1 三元键；§5 W 编号；§10 签收结果 |
| 决策记录 | 新增 §9.1 权威记录；旧 PENDING 段改为指针 |
| API 文档 | 仅 `:774` 的 API owner 签收状态 |
| 偏差台账 | W11 横幅 + 签收节 + receipt/残余行 |
| 覆盖矩阵 | W11 横幅 + 签收节（八项状态 + 证据引用） |
| `v24/ui/README.md` | 状态驱动的三轴表述、残余接受、证据引用 |
| `docs/reviews/v24-session-control-m4-signoff-critique-2026-11-06.md` | 加处置说明后作为评审输入提交 |

### 5.2 提交路径（35 条，逐路径 `git add`）

```bash
git add -- \
  docs/designs/v24-session-control-api-2026-11-05.md \
  docs/plans/v24-session-control-plan-2026-11-05.md \
  docs/reviews/v24-session-control-decision-record-2026-11-05.md \
  docs/reviews/v24-ui-conformance-matrix-2026-11-01.md \
  docs/reviews/v24-ui-deviation-ledger-2026-11-01.md \
  v24/host/worker.py \
  v24/session/__init__.py \
  v24/session/driver.py \
  v24/session/models.py \
  v24/session/rollback.py \
  v24/session/service.py \
  v24/session/store.py \
  v24/session/test_session_verbs.py \
  v24/session/wire.py \
  v24/ui/app.py \
  v24/ui/control.py \
  v24/ui/env.py \
  v24/ui/README.md \
  v24/ui/run_m4_checks.py \
  v24/ui/session_backend.py \
  v24/ui/test_real_entry.py \
  v24/ui/test_session_backend.py \
  docs/investigations/v24-session-control-m4-blocked-2026-11-06.md \
  docs/plans/v24-session-control-m4-closeout-2026-11-06.md \
  docs/plans/v24-session-control-m4-signoff-2026-11-06.md \
  docs/reviews/v24-session-control-m4-plan-critique-2026-11-06.md \
  docs/reviews/v24-session-control-m4-signoff-critique-2026-11-06.md \
  v24/host/test_worker_phases.py \
  v24/session/locking.py \
  v24/session/test_session_driver.py \
  v24/ui/m4_source_manifest.json \
  v24/ui/session_app.py \
  v24/ui/test_m4_checks.py \
  v24/ui/test_m5_evidence_preserved.py \
  v24/ui/test_session_api.py
```

不得加入 `prompt-exports/`、`uv.lock`、`plugins.py`、`.gitignore` 或无关路径。运行时文件按入口时字节原样暂存。

### 5.3 提交信息

```text
v24: close out six-verb session-control M4 with coordinator sign-off

- SessionDriver owner/exec split, detached model dispatch, off-owner wait,
  wait_check paging, V24_SESSION_API (default OFF), rollback lock guard
- run_m4_checks.py is the sole M4 gate (34); test_audit_m5.py is
  pre-commit snapshot only, preserved by test_m5_evidence_preserved.py
- Sign-off: items 1-8 ACCEPT (decision record §9.1); residuals C-5, C-23
Tested: run_m4_checks 34/34 (fresh receipt sha256 <new>; R0 49e62c21…b38b48),
  test_m5_evidence_preserved, freeze diffs vs 994860d empty
```

## 6. 实施顺序

1. **S0 前置**：核对基线/35 路径/空 index/`uv.lock`；建立入口快照并写入私有位置（所有 tracked 非文档文件 + 候选未跟踪非文档文件的路径、类型、模式、SHA256；允许 `docs/**` 与 `v24/ui/README.md` 变化；排除 ignored evidence、`.pgdata`、`.venv`）。任何不符先报告。
2. **S1 签字**：按 §4.1 的判定顺序取得逐项指令；按 §4.2/§4.3 落 §9.1。有 REJECTED → fallback（其余记 PENDING）；八项全 ACCEPT + 第 4 项授权 + 主路径推送授权 → 主路径；否则停止。
3. **V-pre**：§4.6 的只读命令 + 离线复核；不重跑 34 条。
4. **S2 文档**：先写 §9.1，再改镜像、D1、W 编号、§0、API、C-23 残余；同一工作单元完成，中途不暂存。
5. **V-post**：冻结 + 身份 + PENDING 判据 → 新目录完整重跑 34 条 → 新 receipt 离线断言 → 入口快照与 `uv.lock` 比较。
6. **S-archive**：按 §4.9 归档 R0/新 receipt、入口快照、离线报告、签字来源与索引；失败即停止。
7. **S3 暂存**：§5.2 逐路径 `git add`；跑 `--cached` 检查、`git status` 与凭据 grep；非文档 blob 对入口快照与 receipt map 比较。
8. **S4 提交**：§5.3 信息；记录 `git log -1`、`git show --stat`、`git status`；提交后再比较非文档 blob。
9. **S5 推送**：`git push origin main`；非快进按 §4.7 处理；成功后 `git fetch` 验证远程包含。

## 7. 风险

| 风险 | 控制 |
|---|---|
| 技术绿门冒充治理签收 | §4.1 输入合同；Adopted ≠ 签名；`PENDING` 不提交 |
| 第 2 项未签就进 `main` | 第 2 项 `REJECTED` 即 fallback；无 `REJECTED` 且第 2 项 `PENDING` 则停止 |
| manifest 不覆盖全部测试 | §2.3 明示边界；完整重跑提供当前执行证据，不追认历史身份 |
| 临时 receipt 被清理 | §4.9 归档 + SHA 复核 |
| 归档只在本机、gitignored | §4.9 记录路径/哈希，明确不声称 off-host 持久或独立审计；保留责任/期限待定；不得把本地归档说成远程证据 |
| 文档改写误触运行时 | V-post 冻结 + 身份 + 入口快照 |
| 提交后补写 SHA 造成第二提交 | §2.5 无自引用；实际 SHA 只进私有记录 |
| 上游 `main` 前移 | fetch/rebase 后完整重验；触及受保护集合则停止 |
| C-23 docstring 仍不准确 | ledger 记录位置与冻结原因，不越界修改 |

## 8. 完成判据

主路径全部满足才报告「M4 已签收并交付」：

1. 八项均为有效 `ACCEPT`，第 4 项授权可核验，主路径 commit+push 授权已给出；含八项的四处镜像元组一致，API/README 的第 4 项与总状态一致，§9.1 的 SHA256 等于批准时记录。
2. PENDING 判据通过；D1 三元键、W 编号、§0 三轴 + 整体关闭条件已修正；C-23 docstring 残余已披露。
3. R0 receipt 与新 receipt 均为 `complete`、34/34；`R0.source_after == 当前 manifest map == R1.source_before == R1.source_after`；SHA、源码 map、34 份日志、命令清单、逐断言报告全部通过。
4. 冻结、卫生、保全、入口快照检查全绿；除 `v24/ui/README.md` 的说明性改动外，本次执行未新增任何 `v24/**` 字节变化（既有 M4 改动按入口字节提交）。
5. 只有一个 commit，路径等于 §5.2 的 35 条；工作树、暂存、提交后三次非文档 blob 比较均与入口快照/receipt map 一致；`git log -1` 符合 `<版本>: <祈使句摘要>`。
6. `origin/main` 包含该提交（fetch 后验证）；工作树无本任务遗留修改。
7. 归档包含 R0/新 receipt、日志、入口快照、逐断言报告、签字来源与执行记录；权限/哈希复核通过。
8. fallback 时：`main` 仍为 `994860d`；分支保存真实 `REJECTED`/`PENDING` 状态；未推 `main`；分支默认只在本地，若用户显式授权推送则远程分支包含该提交。

## 9. 仍待用户输入

> **执行期状态（2026-11-07）**：八项签字已由协调者委托 Oracle 裁决，全部 `ACCEPT`（决策记录 §9.1）。主路径的 commit+push 授权按 §4.1 第 3 点处理；实际 push 结果只进私有执行记录。以下为签收前文本，保留。

计划的执行起点不是代码，而是两份授权：

1. **八项逐项签字**（§4.1）。这是协调者/API owner 的决定，Oracle 不能代签；缺第 4 项授权来源即 `PENDING`。
2. **主路径的提交与推送授权**：单个 M4 commit + `push origin main`。走 fallback 时不需要推送授权：分支默认只留本地，只有你明确授权才推送。

在这两份输入到位前，工作树保持现状，不暂存、不提交。

## 10. References

- 收尾计划：`docs/plans/v24-session-control-m4-closeout-2026-11-06.md`
- 决策记录：`docs/reviews/v24-session-control-decision-record-2026-11-05.md`（`:12` 四类 owner 授权；§9 收尾追加）
- API 合同：`docs/designs/v24-session-control-api-2026-11-05.md`
- 覆盖矩阵：`docs/reviews/v24-ui-conformance-matrix-2026-11-01.md`
- 偏差台账：`docs/reviews/v24-ui-deviation-ledger-2026-11-01.md`
- 验收 receipt：`/private/tmp/v24-session-m4-w10-rerun-20261106T064657Z/acceptance-receipt.json`
- 机器可读签字先例（本计划不采用）：`docs/reviews/v24-ui-m5-evidence-abandonment-2026-11-04.json`
- 单 commit 收尾先例：`da293a9`、`a41ce22`；docs-only 验收先例：`3a1be85`
- 仓库约定：`AGENTS.md`
