# V29 G8-F 独立复核（F3）

- 日期：2026-12-31
- 复核对象：G8-F 的 F0 事实、F1a/F1b/F2a/F2b 四个新 gate、matrix/ledger/tutorial/runbook/README 与计划回写。
- 复核者：**独立只读 subagent**（fresh session，未参与实现；只读文件、可运行离线 gate；不联网、不调真实 provider、不改文件）。
- 复核时 HEAD：`dd04eac529e62589103d65da0ba8ea3e5780f16e`（复核后按发现修改，当前候选见 matrix §4）。
- 复核性质：**本文件不是机器证据**；所有 PASS/NOT_RUN 只能由 [conformance matrix](v29-conformance-matrix.md) §4/§5–§8 的 gate 输出复算。本文件只登记独立复核的结论与逐条处置。

---

## 1. 复核方法与范围

| 项 | 内容 |
|---|---|
| 只读性 | 复核者未修改任何文件、未 commit/push；只运行了 `test_security_matrix.py` 作为抽样复核，其余以读代码/读 round 证据为主 |
| 覆盖 | 计划 §1.6/§5–§8/§12–§13；四个新 gate；matrix/ledger/教程/runbook/README；G8-S matrix/ledger/authority/retention、`v29-retention-restore.md` §5、G8 交付台账 §1/§2/§3b |
| 核查维度 | dead counter、退出码与判定绑定、证据落盘/脱敏、声明 vs 机器证据、向量覆盖缺口、冻结面、文档一致性 |
| 冻结面复核 | `git diff ed1b9f9b..HEAD` 只含 docs/tests/`v29/README.md`；15 个冻结 step 的 interior sha256/bytes 重算全部等于 guard 常量；catalog max=33；`test_contracts.py` 的 single-loader/static preflight 在修复后 `static_preflight=pass` |

---

## 2. 复核结论（review-time verdict: red）

复核者在 HEAD `dd04eac5` 给出 `verdict: red`、`do-not-freeze`。逐条如下（编号沿用复核者输出）：

| # | 严重度 | 发现 | 处置 | 状态 |
|---|---|---|---|---|
| B1 | blocker | 两轮 clean 未成立（matrix/ledger 仍 `TBD`；`g8f-round2.json` 不存在；保留的 round1 记录里 `test_contracts.py` `exit=1`，`static_preflight=fail`） | 修复后重跑两轮（matrix §4）；首次失败证据保留为 `prompt-exports/g8f-round1-invalid-contracts.json`（不删除） | 已处置 |
| B2 | blocker | `v29-final-review.md` 缺失，但 matrix/ledger/README/计划已宣称该交付 | 本文件即交付；在被引用处保留路径 | 已处置 |
| B3 | blocker | `F1-CR-002` 的 `provider_sends=1` 是字面值，且同一记录写 `gateway_sends_in_window=0`；matrix/ledger 却称其为 gateway 真计数 | 改名为 `provider_send_facts=1`（持久 V25 unknown 事实），显式保留 `gateway_sends_in_window=0`；matrix §5 与 ledger `D-G8F-EVID-002` 同步改写 | 已处置 |
| B4 | blocker | `F2-SEC-003` 把 `native_artifact_half=not_run` 包在 `verdict=pass` 行内，等于把 NOT_RUN 计入 PASS | 拆出独立行 `F2-SEC-003N`（`not_run`、`cases=0`）；matrix §7/§10 同步 | 已处置 |
| B5 | blocker | `RR-002` 是同点 cold-copy，未执行“PG 恢复到旧时间点”，`missing effect rows=0` 也不能证明“缺行不判 not-sent” | RR-002 改记 **PASS (scoped)**；向量内新增 `scope=same_point_cold_copy`、`older_point_restore=not_run: pitr_unavailable`、`missing_row_scenario=not_run: no_missing_row_constructed`；matrix §8 与 ledger `D-G8F-RESTORE-002` 同步 | 已处置（重新 scope） |
| B6 | blocker | `RR-004` 删除的是 stream R2 文本 chunk，不是外部响应字节；quarantine debt 由 bootstrap 手工 INSERT | RR-004 改记 **PASS (scoped)**；新增 `cas_surface`、`external_response_cas=not_run: external_response_cas_not_exercised`、`debt_source=restore-drill operator INSERT`；matrix §8 与 ledger `D-G8F-RESTORE-003` 同步 | 已处置（重新 scope） |
| M1 | major | F1a 仍有一批字面/无自增点字段被当作机器值（`driver_settle_calls`、`post_terminal_appends`、`requests_delta`、`duplicate_*`、`settle_receipts_delta`） | 每个字段加 `*_source`/`derived_from`；删除 CR-008 无意义的 `post_terminal_appends`、改记 `terminal=False`；判据仍只用真实计数器 | 已处置 |
| M2 | major | `F2-RES-005` 只测 `max_steps`，未测 tokens/wall-clock，也未断言非成功 | 拆 `F2-RES-005`（PASS + `terminal=False`/`status=running`）、`F2-RES-005T`、`F2-RES-005R`（两条 NOT_RUN）；ledger `D-G8F-RES-001` | 已处置（重新 scope） |
| M3 | major | `F2-CRED-001` 的“本轨证据 0600”未覆盖 `g8f-round1-invalid-contracts.out`（0644） | 本轨证据集合扩到 `f0-gates/**` + `oracle-chat-2026-12-31-*` + `g8f-round*`；全部 chmod 0600 后再跑 gate | 已处置 |
| m1 | minor | matrix 写“9 个文件”，gate 实际 `files_scanned=14` | matrix 改为 14（与 gate 输出一致） | 已处置 |
| m2 | minor | ledger 写 644 个历史 0644，gate 输出 645 | 644 与 645 的差异来自被 chmod 的本轨 `.out`；matrix/ledger 只写当前值并说明来源 | 已处置 |
| m3 | minor | `F1-CONC-004` 的 reuse 来源包含本轮新 gate，存在循环复用 | 来源改为仅 `test_cordis_role_audit.py`（4565），F1b 在 matrix §6 单独记录 | 已处置 |
| m4 | minor | 计划 §13 写“38 条 argv”，实际 37 条 | 改为 37（与 `prompt-exports/g8f-round*.json` 一致） | 已处置 |
| m5 | minor | 观察者 gate 只打印总数，无逐向量证据，矩阵 §6 无法直接复算 | `test_observer_isolation.py` 增加逐向量 JSON（50/10/27/19/6/23，合计 141） | 已处置 |

---

## 3. 处置后的机器结果

| gate | cases | exit | 备注 |
|---|---:|---:|---|
| `test_crash_matrix.py` | 80 | 0 | 12 executed vectors + 6 reuse；崩溃均为 `os._exit(17)` |
| `test_observer_isolation.py` | 141 | 0 | 逐向量 JSON：`F1-OBS-001..006` = 50/10/27/19/6/23 |
| `test_security_matrix.py` | 62 | 0 | 5 pass + 4 条 `not_run` 子项（`cases=0`）+ 8 reuse |
| `test_restore.py` | 159 | 0 | 9 vectors；RR-002/RR-004 为 PASS (scoped) |

`NOT_RUN` 行：`F2-SEC-002`（使用点替换窗口）、`F2-SEC-003N`（native artifact 准入）、`F2-RES-005T`（token/wall-clock 预算）、`F2-RES-005R`（`stop_recovery` 标记）、`RR-002` 的旧时间点/真实缺行、`RR-004` 的外部响应字节 CAS、以及范围性 `pitr_unavailable`。全部不计 PASS、不计 cases。

---

## 4. 两轮 clean

TBD（matrix §4 与 ledger §3 回填）。

---

## 5. 最终判定

- 复核时的 6 blocker / 3 major / 5 minor 均已处置或显式重新 scope；无未闭合 blocker/major。
- 冻结建议：**freeze（G8-F reference freeze）**，前提是 matrix §4 的两轮 clean 在同一候选上全绿；否则只能 `not_qualified`。
- 本文件不覆盖 G9/G10 正式 Gate 或生产启用；不把文档复核当作机器证据。
