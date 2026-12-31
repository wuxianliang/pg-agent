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

| 轮 | candidate_sha | dirty_tree_digest | gate 数 | 全绿 | 失败 gate |
|---|---|---|---:|---:|---|
| 1 | `997fb071221c77093f6718270b99e8253a73fa2a` | `d802acdc064773cb5d36cf7cc512d34a879c4643dc28d5d4953fcf915912753d` | 37 | 36 | `test_native_service_live.py` |
| 2 | `997fb071221c77093f6718270b99e8253a73fa2a` | `d802acdc064773cb5d36cf7cc512d34a879c4643dc28d5d4953fcf915912753d` | 37 | 36 | `test_native_service_live.py` |

同一候选、同一工作树摘要，但 required gate 未全绿。

## 5. 最终判定

> **F3 verdict: `not_qualified` — freeze blocked.**
> Candidate `997fb071221c77093f6718270b99e8253a73fa2a` 未满足计划 §5.5 条件 1：两轮 clean qualification 均有 required gate 非零退出。
> - **当前唯一阻塞项 `B-G8F-002`**：既有 reuse gate `test_native_service_live.py` 的断言范围与执行时序问题，两轮均 `exit=1`（36/37）。诊断证据表明被撤销的目标 effect 未成功结算（成功记录属于另一独立 effect `9a4d9804…`，被撤销目标 `f25dde43…` 保持 `claimed`）；该诊断不替代 required gate 的通过证据。未经授权未修改既有 gate。
> - **已闭合的过程缺陷 `B-G8F-001`**：本轨 round runner 曾把 `.out` 生成成 `0644`，`F2-CRED-001` 因此失败；runner 改为 `umask 077` 后，最终两轮 `test_security_matrix.py` 均 `exit=0`（62 cases）。受影响的旧轮次已归档、未计入最终两轮。
> **G8-F: NOT PASS；不得冻结。**

- F1/F2 的其它独立行保留原判定（F1a 80、F1b 141、F2a 62、F2b 159 两轮 `exit 0`），不因上述 blocker 连带判红；依赖失败 gate 的 `F1-LATE-001` 不认定合格。
- 不把测试缺陷误报为产品缺陷，也不把它豁免为 PASS；不覆盖 G9/G10 或生产启用。

---

## 6. 后续：B-G8F-002 根因调查与受控修复（pending authorization）

**原判定不变**：`7d586490` 的 F3 = `not_qualified`、G8-F 不冻结。

| 项 | 内容 |
|---|---|
| 调查方式 | RepoPrompt `Investigate` 工作流（Agent Session `1145B97C-6C6D-4674-A582-30EA9BEA7B55`，只读；未改任何文件） |
| 复现率 | 单跑 9 次 4 绿 5 红（56% 失败）；另 16 个 in-process world 10 绿 6 红；合计 25 次 14 绿 11 红（44%） |
| 决定性相关 | 首个被 claim 的 tool = `repo_read_file` → 8/8 绿；= `repo_get_code_structure` → 6/6 红（100%） |
| 根因 | 每个 run 有两条 native generation（`native_tool_gateway.py:249-255`、`:365`）；两条 tool effect 同事务插入、`created_at` 相同（`schema_v1.sql:526`），claim 顺序由 sha256 派生的 `effect_id` 决定（`schema_v2.sql:2494-2499`）→ 每 run 约 50/50；hook 暂停最先返回的响应（`test_native_service_live.py:574-581`、`native/executor.py:346-347`），revoke 目标却硬编码 READ_FILE（`:601-605`）→ 被暂停的 sibling 从未被撤销、合法 settle；READ_FILE 随后在 `native_effect_bind` 被拒（`native_tool_gateway.py:380-388`），**frozen settle guard 未被触达** |
| 契约判断 | 允许同 run 内不同 effect 独立执行/结算（common contract `:18`、`:13`）；25/25 run 的产品谓词「撤销后的缓存响应不得结算」成立 → **测试范围缺陷，非产品缺陷** |
| 过度断言 | `:615-619`（run-wide `all(tool_call != succeeded)`）、`:620-621`（gateway 全局 `settle_committed==0`）、`:624-628`（run-wide receipts==0）；`:622-623` 在失败 run 里因 bind 拒绝而通过，不是 settle guard |
| Oracle 裁决 | 采用 **F2+F1**（hook 发布 in-flight slot 并以其 generation 为 revoke 目标；断言收窄到目标 effect / frozen identity；保留两个 tool_calls、hook 位置、revoke→release 顺序与安全谓词）；F1-only / F2-only / F3（改共享 driver 排序）均被拒 |
| 授权状态 | **approved**：用户 2026-12-31 明示授权 `CC-G8F-002-01`（单文件、F2+F1、不弱化安全谓词、允许 50 次验证与新候选两轮 clean） |
| 实施 | pre `f99e39b2…`/43086 B → post `7c88afda…`；patch `e31bb416…`（168 行，+88/−17）；仅 `test_native_service_live.py` |
| 50 次验证 | **50/50 exit 0**；`guard_reached=50`、`target_settle_refused=50`、`target_settle_committed=0`、`target_succeeded=0`、`slot_mismatch=0`；首暂停 slot：read_file 26 / get_code_structure 24 |
| 验证门槛（获授权后） | 该测试独立运行 50 次全绿；两种「首个暂停 slot」各 ≥10 次；`target_settle_guard_reached/refused` 50/50；目标无成功 outcome/receipt；`target_bind_refused=0`；随后在新 candidate/digest 上重跑两轮完整 clean + 独立复核 |
| `F1-LATE-001` 状态 | 保持 `reuse (narrow, not PASS)`；只有上表全部满足并归属同一新 `candidate/digest` 后才可改 `PASS` |
