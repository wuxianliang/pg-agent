# V29 G0–G4 遗留问题清单

日期：2026-12-21。基线：`9465c07`。2026-12-22 增补：同步当前工作树已实测的 R2/F7 clock repair、additive schema_v3 / migration 10+11 / `g3v2` profile、approval/expiry、compensation/not-sent/visibility、absent-record not-sent CAS、retry admission/redemption 生产语义与 op33 compensation action-edge approval checkpoint partial，以及 GC-08 additive migration 12 / `g4v2` / `advance_v2` settlement projection、runtime writer、worker recovery、vector-runner 结果与回归计数；再次增补 GC-06 vendored `ProcessInvokeExecutor` native owner wiring、GC-07 durable ToolResultRecord lifecycle、GC-07/GC-08 scoped production integration（`NativeOwnerExecute.recover`、两条 crash lanes、real-process responded projection）与 process/tool-result 扩展计数；再增补 GC-09 closeout receipt/coverage v2、`accept.py --closeout` implementation-pass mechanics、preliminary live-binding run `g3-closeout-prelim-20261222T1725`、GC-11 prior-run proof tests 与 pinned Rust environment correction；active focused counts 为 `27/77`，full regression active count 为 `24 gates / 1213 cases`。本文件仍不是新证据。
性质：**汇总文件**，不是新证据。每条都出自现有 deviation ledger / conformance matrix 的现行记录；§6 单列"记录可能已过期"的条目，并给出依据——那里只是标注，不做重新裁决。

## 最终冻结字节 closeout 证据记录（2026-12-22 18:00）

本节只是 **evidence record-only 的文档更新**：不修改代码，也不把本次文档增量本身计入已验证冻结字节。冻结 HEAD `47deacf` 上，连续两次完整 closeout 均通过：

- A run `g3-closeout-final-20261222T1800-a`：receipt digest `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`；coverage digest `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`；
- B run `g3-closeout-final-20261222T1800-b`：receipt digest `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`；coverage digest `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`。

两次运行绑定完全相同的 `final_head`、HEAD tree digest 与 tracked working-tree source digest；每次均通过 regression `24 gates / 1213 cases`、aggregate composition `19/19`、vector partition `pass=21 / not_run=0 / deferred=2`。B 的 coverage rows 为 GC-01..GC-11 全部 `pass`。因此 GC-09/GC-10/GC-11 的现行状态为 `pass`，overall G3 可记为 **frozen HEAD `47deacf` 上 full-scope closeout evidence complete**。

该证据状态不扩大技术声明：不推出 G4/G5 readiness，不声称 exactly-once external effect、multi-host/cross-host、universal clock agreement、独立 lease provenance、live provider/network IO、hostile-native-caller resistance 或 general-purpose PostgreSQL `LedgerPort`。由于本次 documentation-only delta 会改变 tracked bytes，新 HEAD `298279b` 已连续完成两次 verification closeout；post-documentation tree 的最终私有 receipt/coverage pair 已绑定 `298279b`；`47deacf` pair 为前一次记录。较早小节中的 `pending`、`not_run`、`implementation pass` 或 final-closeout `未关闭` 表述，凡描述最终 closeout 状态者均为 point-in-time 历史；现行 closeout 状态以本节和 closeout matrix 的 required rows 为准，production scope qualifiers 不受影响。

## 0. 一页概览

| gate | 现行结论 | 主要遗留 |
|---|---|---|
| G0 | candidate freeze，未签认 | D1、D2、D4–D10（D3 是 closed_artifact，不抵消 D1/D10） |
| G1 | skeleton 有证据，**不是 gate pass** | 继承 D2、D4–D10；G1-R 另有 4 条 open |
| G2 | **G2 is not closed**（2026-12-25 关闭确认） | base acceptance 8/2585 通过，但 coverage 仍 2 pass / 2 partial / 11 not_run / 7 not_applicable；M2/M3 focused gates 通过，但 M1 cross-coverage v1 不能绑定；upgrade switch 未实现，Driver prepare/finish partial；6 个 park 仍在 integrated 分母；D-G2-10/15/18 仍 open，D-G2-17 已关闭。见 `docs/reviews/v29-g2-closure-confirmation-2026-12-25.md` |
| G3 | frozen HEAD `47deacf` 上 full-scope closeout evidence complete；A/B 连续两次 closeout pass，regression 24 gates / 1213 例、aggregate 19/19、vector 21 pass/0 not_run/2 deferred；B coverage GC-01..GC-11 all pass；post-documentation 新 HEAD `298279b` verification 已完成 | GC-09/GC-10/GC-11 均 pass；GC-05..GC-08 的 scoped/partial 技术边界仍保留但不是缺失 closeout evidence；D-G3-01a/b accepted；R2/F7 仅在 private trusted-clock contract 内关闭；不推 G4/G5、不声称 exactly-once/multi-host/universal clock |
| G4 | S0–S3 绿，带明确 scope 限制 | D-G4-03…08 六条 open |

---

## 1. G0 遗留（`docs/reviews/v29-g0-deviation-ledger.md`）

| id | 状态 | 遗留问题 |
|---|---|---|
| D1 | open | 五份合同、artifact sets 与评审记录仍是 candidate，未经 owner 签认 → 不能声称 freeze 生效。注：`docs/plans/v29-personal-governance-reset-2026-12-16.md` 已把签认仪式从执行门槛降级，freeze index 仍是技术一致性的参照（见 G2 ledger §3） |
| D2 | open_partially_reduced | G0 vector corpus 自身仍 `executable: false`、无 full-corpus v29 runner、`ES-CANON-001` golden bytes 未 pin。G1-R coverage semantics 仍是 5 条 closed vector pass、其余 43 行 not_run；后续 GC-05 OA/ES runner 仍只是 partial evidence（pass=21 / required not_run=0 / deferred=2），不改写 G0 partition，也不关闭 D2 |
| D3 | closed_artifact | exact SQL 缺口已补（34 个 `CREATE FUNCTION` = 32 public + 2 helper）；**仍是 candidate**，不含 owner approval、PostgreSQL parse 或 migration 执行 |
| D4 | open | V25 vendored 源只有目录边界，逐文件 path/digest 清单未补 → 不能防止未审核源码进入 |
| D5 | open | 参考资产的 digest baseline 仍是 working-tree candidate，未在干净提交上重算 |
| D6 | open | JS/TS zero-import 未解决 → G6 风险 |
| D7 | open | W9 committed-branch 只是证据，不是定理 → G0/G8 还要收 COMMIT-in-flight 证据 |
| D8 | open | G3 的平台 / owner-child UID / trusted-root 方案未选定 → script/process profile 不能默认开放 |
| D9 | open | G0–G8 的 receipt/coverage 只有 v0 框架，逐 gate 的 JSON Schema 与示例未完全展开 |
| D10 | open_reduced | `validate_g0_artifacts.py` 只做了静态检查；G0 层没有 runtime vector / migration / live PG execution 的实跑 |

---

## 2. G1 遗留（`docs/reviews/v29-g1-deviation-ledger.md`、`v29-g1-r-deviation-ledger.md`）

### 2.1 继承 G0 的 open 条目（G1 明确**没有**关闭任何一条）

| id | 状态 | 对 G1 的意义 |
|---|---|---|
| D2 | open_partially_reduced | 阻塞任何 vector-pass 声明 |
| D4 | open | 阻塞 vendoring 或执行 V25 源码 |
| D5 | open | 字节匹配期间不阻塞；一旦漂移则阻塞 |
| D6 | open | G1 内不阻塞；G6 风险 |
| D7 | open | G1 内不阻塞；仍是证据不是定理 |
| D8 | open | G1 内不阻塞；平台/UID/trusted-root 未选 |
| D9 | open | 阻塞 G1 closeout，直到 §10 schema 在 `test_contracts.py` 内校验通过 |
| D10 | open_reduced | 阻塞 live G1 half；`0006` 与 G2–G8 未执行 |

另：`G1-DEFAULT-ACL-001` 在 candidate 层被 A+C 修复路径取代，属于历史接受项。
§5「Non-closure statement」：**本 ledger 没有任何一条被关闭**。

### 2.2 G1-R 特有遗留（`v29-g1-r-deviation-ledger.md` §2）

| id | 状态 | 遗留 |
|---|---|---|
| G1R-DEV-01 | open_owner_signoff | G1-R candidate 未 owner 签认 |
| G1R-DEV-04 | open | G1-R 未创建 `schema_v2.sql` / version 7 executable artifact（留给 G2） |
| G1R-DEV-05 | open | G1-R receipt v3 仍沿用 G1 的 5/8/35 vector partition |
| G1R-DEV-06 | open | Cordis 四个 Protocol 只有类型骨架，没有 G2 command 实现 |
| G1R-DEV-07 | open | session G1-R structural profile 仍在检查 inert runtime 文件（G4 实现时替换） |

RP-07R 补充：scratch-cluster 的路径硬化（`_write_private_json` 之外的广泛路径）仍是 residual hardening work。

---

## 3. G2 遗留（`docs/reviews/v29-g2-conformance-matrix.md`、`v29-g2-deviation-ledger.md`）

**G2 is not closed.**

### 3.1 覆盖行（22 行：2 pass / 2 partial / 11 not_run / 7 not_applicable）

| 行 | 结果 |
|---|---|
| G2-INVERSE-TEARDOWN | pass |
| G2-RECEIPT-COVERAGE | pass |
| G2-COMMAND-API | partial |
| G2-LIFECYCLE-DEBT | partial |
| G2-PIN-COEFFECT | not_run |
| G2-EVENT-MODES | not_run |
| G2-SCANNER-DRIVER | not_run |
| G2-CONCURRENCY-BYPASS | not_run |
| G2-PORT-PROTOCOLS | not_run |
| G2-PARK-SUCCESSOR-READY、-SUCCESSOR-CREATION、-DELIVERY-COMPLETION、-DEBT-MATRIX、-EXTERNAL-INVERSE、-FRESH-INSTALL（6 个 §4e.1 park） | not_run |
| G2-NC-01…07（§3 非承诺） | not_applicable |

> 六个 park 的归属：`successor_ready` / `successor_creation` 等属于 G4 权威；`delivery_completion` 缺 delivery declaration；`cleanup/compensation/settlement/delivery` 缺 producer；`external_inverse_link` 缺 trusted effect-observation 绑定；`execution_fresh_install_admission` 被 chat_tool 策略拒绝。

### 3.2 仍 open 的 G2 偏差

| id | 级别 | 遗留 |
|---|---|---|
| D-G2-10 | C | 已提交 `command_install` 的 replay 返回的是"由存储响应改写 disposition 后的规范字节"，不是原提交响应逐字节；需要在下一版 advance 合同里显式对账 |
| D-G2-15 | C | `events.global_seq` 仍由内联 singleton `event_allocator` 分配，未合并成统一 helper |

> **2026-12-21 更新**：D-G2-14 已于当日关闭（`v29-g2-deviation-ledger.md` §7）。它只是台账过期——
> 内核早已把 unknown-effect / inverse-unknown 诊断写入 `v29_cordis.debts`，operator `debt_resolve`
> 写 `debt_resolutions`，debt gate 136 例 + operator 23 例已覆盖关闭条件。
| D-G2-18 | C | `schema_v2_adaptations.sql` 的 replacement 逐条合同对账与未覆盖分支保真度仍是 review debt；现行调查统计为 23 个（含 `debt_resolve`），旧记录的 12 个已过期 |

历史 Stage-0 行（`D-G2-01`、`D-G2-03`）已被移植内核取代但仍作为历史记录保留；`D-G2-04` 是写边界修订（close 条件：§13.4 改写成 module-ownership 表）；`D-G2-08`/`D-G2-09` 已撤回/记录。
已关闭：D-G2-02、11、12、13、16、17、19、20、21。D-G2-17 于 2026-12-24 关闭：默认 body checking 下整链应用通过；三处动态 SQL 仍在该关闭范围之外。

### 3.3 继承的 open 项（G2 ledger §3）

- `D1` open（G0 freeze 未签认）
- `D2, D4–D10` open（承自 G0）
- `F4, F5, F9–F16` open（承自 `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md` §4）

---

## 4. G3 遗留

**判据：frozen HEAD `47deacf` 上 full-scope closeout evidence complete。A/B 连续两次完整 closeout 均通过，绑定同一 final_head/tree/source；regression 24 gates / 1213 例、aggregate composition 19/19、vector partition pass=21/not_run=0/deferred=2；B coverage GC-01..GC-11 all pass。G1 `execution_sha256=f931811e…` 未变，G2 `8/2585` 行为门禁通过。GC-09/GC-10/GC-11 均 pass；GC-05..GC-08 的 scoped/partial production qualifiers 仍保留，但不再是缺失的 final closeout evidence。post-documentation 新 HEAD `298279b` 已完成两次 verification closeout，最终私有 pair 以新 HEAD 为准。独立 gate `test_g3_schema_v3.py` 454 例尚未并入 regression，不计入 1213。**

### 4.1 D-G3-01（已拆分）

| 半 | 状态 | 历史与当前边界 |
|---|---|---|
| D-G3-01a | **accepted（A/B）** | 工程半：失败单调的导出合同。第 4 次独立复核判 **reject**；随后按复核方向修复（`b4071aa`：遗留 dispatch 不再把任意正数字节当成功、clock 拒绝超长回复、`v29_owner_execute` 绑定 obligation 事实、A6 负例补齐），attempt-4 报告 `9465c07` 已提交。**第 5 次复核（2026-12-21）仍判 reject**：round-trip 导出在整体拒绝时留下陈旧的 out 缓冲；B10/B16 两条变异豁免被指为不实。第六候选被第 6 次复核 reject（剩余豁免仍有可证伪项）；第七候选经复审：A / 工程面 **accept**（64/64 变异、4 条残余均被独立接受）；B / 文档面最初因四处状态矛盾 reject，`47d330b` 修正后由原复核者最终确认 **accept** |
| D-G3-01b | **accepted** | trusted-path custody 声明与九条非承诺通过复审；状态同步修正已由原复核者最终确认 |

当前计数：native owner `45`（原 33；op33 approval-checkpoint lanes +12）、permit `123`、export `74`、G3-S5 registry `139`（migration-11 wiring 后 134；op33 inventory/ACL checks +5）、PostgreSQL ledger `24`、mutation audit `171 cases / 80 registered mutants killed / 4 accepted residual`；上表第七候选中的 64/64 是该轮历史复核语境，当前 R2/F7 修复后 census 已扩大。

### 4.2 其他

- **R2/F7（closed within private trusted-clock contract）**：独立复核已限定接受 clock repair。op32 使用 millisecond ceiling；RTT/post-finish/rate margin 进入 checked upper bound；freshness 使用 rate-adjusted total age；equality、first-overdue/short-ms 与 overflow fail-closed 均有确定性证据。`1000 ppm` rate bound、bounded horizon 内 database clock no-forward-step、lease provenance 是合同 premises；这不是 universal clock agreement，也不是独立 lease-provenance claim。
- **变异审计**：当前为 `171 cases / 80 registered mutants killed / 4 accepted residual`。四条 accepted residual 是 B5-rust-missing-permit-custody、owner-boundary-ack-no-action、owner-unprivileged-role、owner-repeat-intent-no-action 的物理无动作半部；不得改写成“全部行为均有 witness”。
- **未做的实验**：无分阶段双跑（两次 `--full` 都在最终累积字节上）、无跨进程并发 claim 证据、lease 来源是私有入口契约（非独立传输证明）、无更广的生产调用方。
- **G3 自身非承诺**（`v29-g3-conformance-matrix.md` §3）：不声称 G4、不声称 wasm、不声称完整 PG `LedgerPort`、不声称 exactly-once、不声称 hostile native caller、不声称 universal clock 或独立 lease provenance——九条见 D-G3-01b。

### 4.3 GC-05 additive schema_v3 / contract v2（closeout pass / production qualifiers retained）

当前工作树已实测 additive schema_v3 / migration 10+11 / `g3v2` profile、approval/expiry、compensation/not-sent/visibility、absent-record not-sent CAS、retry admission/redemption 生产语义、op33 compensation action-edge approval checkpoint partial，以及 vector-runner required-lane complete evidence。schema_v3 SQL/profile/ledger 核心本身**不是**新增 OA/ES vector execution evidence；即使 21 条 required lanes 已 pass，GC-05 overall 仍只构成 partial evidence：

- version 10 为 `0010_exec_obligation_contract_v2`，`depends_on=(8,)`，绑定 composer-generated `v29/exec/schema_v3.sql`；version 11 为 `0011_exec_new_attempt_policy`，`depends_on=(10,)`，绑定 composer-generated `v29/exec/schema_v3_retry.sql`；`g3v2` chain 是 `1,2,3,4,5,7,8,10,11`，legacy `g3`/`g4` 和 version 6 wasm hole 不变。
- schema_v3 保留 step-0008 legacy 表/函数，新增 `obligation_receipts_v2`、strict canonical renderer/validator、v2 response/refusal helpers，并替换 18 个同签名入口；strict validation 在任何 `jsonb` cast/normalization 前拒绝 duplicate/out-of-order keys、insignificant whitespace、float/exponent、unsafe integer、alternate escape、lone surrogate、invalid UTF-8 等非 canonical bytes；payload digest 使用 strict canonical payload bytes。
- receipt-bearing write/operator/restore admission 的 replay identity 是 `(session_user, request_key, method, strict payload digest)`：exact replay zero-write，method/payload mismatch 为 zero-write conflict，stale generation/invalid state 为 zero-write stale，malformed/policy/not-found/permission failure 为 zero-write `{v,ok,error}` refusal；`obligation_get` 是 read-only authoritative reread，不写/不占 request receipt。
- operator/restore 在 SQL admission shape 层已不再返回 legacy v1 shape；这只是 core shape/replay 证据，不等于 operator/restore vector 语义关闭。
- 第四阶段已把 approval/expiry 生产语义纳入 schema_v3：`v29_cordis.approval_issue/approval_get/approval_revoke` 是生产入口；boundary admission 在持锁 admission checkpoint 验证/消费 live bound approval，并与 revoke 在同一 `operator_approvals` 行锁上串行（消费后 revoke 为 `already_crossed`）；expiry 在该 checkpoint 判决，检查通过后、COMMIT 前墙钟到期不重新判决；在 admission budget 仍可用时，`obligation_start_compensation` 对 invalid approval admission 在同一事务写 compensation attempt、消耗既有预算并写 committed `approval_invalid` receipt，exact replay 不二次扣预算。该事实是 focused SQL/gate evidence，不是 OA vector execution evidence。
- 第六阶段已把 compensation/not-sent/visibility 生产语义纳入 schema_v3 与 PostgreSQL ledger adapter：三个 compensation terminal entrypoints 在 obligation CAS 同事务定位唯一 open attempt 并原子写回 terminal state/`settled_at`；`start_compensation` 对 compensation identity reuse（等于原 execution id 或已存在 execution record）作 zero-write `invalid_args` refusal；`mark_not_sent` 同事务 durable reread `execution_records`/`dispatch_boundaries`/`evidence_index`，只在无 boundary 且证据兼容、非矛盾、可读的 claimed/known-not-sent shape 下允许 `resolved_not_sent`；`classify_visibility`/`reconcile_orphan` 依据 durable execution/boundary/evidence 分类为 `resolved_not_sent`、`boundary_committed` 或 honest `unknown` 并经闭矩阵校验；adapter 对 `known_not_sent` 不再推进 evidence-ready，`settle` 按 outcome 分派到 `mark_not_sent` 或 `mark_settled`。该事实仍只是 focused SQL/ledger evidence，不是 vector execution evidence。
- 第九阶段已把 absent-record not-sent CAS 生产语义纳入 schema_v3：仅在 obligation 仍为 `planned`、显式非空 `expected_version` 与持锁 reread 的 generation 精确一致、同一事务已持有 obligation row lock/CAS、`execution_count=0`、无 boundary、且无 restore/owner-generation ambiguity 时，`mark_not_sent` 与 `reconcile_orphan` 才能写入 `planned -> resolved_not_sent`。该 negative fact 与真实 `PermitSqlAdapter.claim` 的首次 claim 共用同一 obligation row linearization point；任一方向获胜后，败方零写且不生成 V25 claim/boundary。任何已记录 restore epoch 或 owner incarnation generation 链缺口都构成 ambiguity，结果是 zero-write `invalid_state` refusal。execution-present 分支的严格 evidence 校验不变：仍要求 claimed/known-not-sent shape、无 boundary、兼容的 visible pre-dispatch evidence，且无 contradictory/unreadable evidence 或 attempt-set ambiguity。该事实仍只是 focused SQL evidence，不是 vector execution evidence。
- 第十二阶段已把 retry admission/redemption 生产语义纳入 migration 11 与 PostgreSQL ledger adapter：新增 durable `v29_exec.new_attempt_authorizations` 与内部 closed `v29-new-attempt-policy/v1` commit API；成功 admission 持久保存 exact canonical next record、binding、input/wire-key digests、receipt 与派生 replay bytes，exact replay 返回 stored replay，key 重用异 payload 为 conflict，refusal 对 authorization/attempt/boundary 零写。`PeerDedupDescriptorBindingV1` 只接受 closed fields，digest 必须等于 exact approved `ProcessDescriptorV1` canonical digest，`wire_key_field` 只能是 `reservation` 或 descriptor args schema 的 required string；admission 对 prior/next wire 做 frozen v1 invoke frame closure、exact per-attempt reservation、args schema/type/required validation、canonical args byte equality，并对选定 peer-dedup wire-key decoded bytes 做跨 attempt exact byte check，差异为 zero-write `Invalid/wire_key_bytes_differ`。trusted positive admission 仅在 prior `SETTLED/known_not_sent`、visible artifact-bound compatible evidence、无 boundary/contradictory/unreadable evidence、无 restore epoch/owner-generation gap、identity/artifact/policy 不变且显式 `policy_commit=true` 时发出；`send_uncertain`、absent evidence、peer satisfied、boundary present、restore ambiguity 均不授权。ledger `claim` 的 attempt 1 路径不变；migration 11 是 additive，frozen legacy chain 没有 authorization table 时保持 frozen direct-insert path，`g3v2` chain 上 attempt>1 才在任何写前强制 `obligation_required=true` 与正整数 `expected_obligation_generation`，随后 Python 在 obligation row lock 下赢得 planned-state generation CAS，SQL `new_attempt_authorization_redeem` 在同一事务 `FOR UPDATE` 重读 obligation，校验 execution/obligation binding 与 exact post-CAS generation，并在 authorization row lock 下原子 revalidate、insert execution、把 authorization 从 `issued` 消费为 `consumed`；无 authorization、已消费、mismatch、CAS loser 均零新 attempt。该事实在落地时只是 focused SQL/ledger evidence；第十三阶段 `ES-RETRY-002`/`ES-RETRY-003` 已取得 vector pass evidence。
- 第十六阶段已把 compensation action-edge approval checkpoint 纳入 schema_v3 composition 与 owner path（production semantics partial）：`v29_exec.compensation_approval_checkpoint(bytea)` 的 strict closed request 含 `approval_ref/boundary_ref/obligation_id/run_id/compensation_policy_id`；函数锁定 exact approval row，校验 binding/revoked/expired，并要求 `consumed_boundary_ref` 等于本次 action boundary 的 exact `boundary_ref`（wrong/missing/other boundary 以 `approval_already_consumed` fail closed）。Python/Rust op33 仅在 create envelope 显式携带 `approval_ref` 时运行，位于 revalidate、首次 IDLE 检查与 action-edge clock 之后、fixture action/evidence write 之前，并在 checkpoint commit 后再次检查 IDLE；expired/revoked/wrong binding/wrong-or-missing consumed boundary/malformed/unknown 全部在 action 前 fail closed。该事实不是 `OA-EXPIRY-002` vector evidence。
- 独立 gate `v29/tests/test_g3_schema_v3.py` 为 454 cases，尚未加入主 regression；`v29/tests/test_g3_pg_ledger.py` 为 24 cases。主 regression 当前实测为 24 gates / 1213 cases（该实测不是 GC-09 最终冻结字节 closeout/double-run evidence）。历史构成中 G3-S5 registry 从 100 增至 139（migration-11 wiring 后为 134，op33 inventory/ACL checks +5）、pg ledger 从 13 增至 24、native owner 因 op33 从 33 增至 45；op33 native-owner +12 与 registry +5 合计为 +17，即 1051→1068。GC-06-only 中间 projection 曾是 1130 cases、process-wire 72 cases，该 point-in-time 计数保留。GC-07 pre-integration projection 曾是 1159 cases、process-wire 81 cases，该 point-in-time 计数同样保留。当前增量是 `test_g3_process_wire.py` 从 11 增至 92（+81）、`test_g3_tool_result.py` 从 11 增至 31（+20）以及 `test_g3_toolchain.py` 因新增 v25-process assertion 从 25 增至 26（+1），所以 pre-GC-09 projection 为 1068+81+1+20=1170；native owner 45、registry 139、schema_v3 454 不变。GC-09 implementation 后 `test_g3_evidence.py` 从 11 增至 27（+16）、`test_g3_accept.py` 从 50 增至 73（+23），S8 合计 +39，当时实测总数为 1209；`1209` 与 accept `73` 作为 implementation-partial point-in-time 历史保留。随后代码仅增加 GC-11 prior-run proof tests（accept `73→77`，+4）与 pinned Rust environment correction，active count 更新为 1213（相对 pre-GC-09 净增 +43）；`1068+81+1+20=1170` 作为 pre-GC-09 历史基线保留。

明确不扩大：vector execution 的 required lanes 已完整——`ES-CANON-001`、`ES-VERSION-001`、`ES-CONFLICT-001`、`ES-REPLAY-001`、`ES-STALE-001`、`OA-ADMIT-001`、`OA-ADMIT-REPLAY-001`、`OA-EXPIRY-001`、`OA-VISIBILITY-001`、`ES-BOUNDARY-001`、`ES-OUTCOME-001`、`OA-CLAIM-CAS-001`、`ES-CLAIM-CAS-001`、`ES-RETRY-001`、`ES-RETRY-002`、`ES-RETRY-003`、`ES-UNKNOWN-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-APPROVAL-001`、`OA-EXPIRY-002` 共 21 条 required lanes pass；`OA-CANCEL-001`/`OA-RESTORE-001` 两条仍为 deferred `not_applicable_for_g3`；runner partition 为 `pass=21` / `not_run=0` / `not_applicable=2`（independent runner gate 358 cases）。operator authoritative-reread/cancel-intent interaction、restore checklist row/dispatch reopen 等 required set 之外的 vector 语义仍未关闭。GC-05 在 frozen HEAD `47deacf` 的 closeout-evidence 意义上已 pass，但这不是关闭 required set 之外的 operator/restore 语义，也不是 general production readiness 声明。

GC-03 口径同步：G1 SHA `f931811e…` 与 G2 `g2_accept=pass` / `g2_evidence=pass` / `8 gates / 2585 cases` 行为证据保持。contract v2 明确允许 root `v29/migrations.py` 的 controlled catalog/profile exception；因此 fresh G2 evidence digest 可随该源码变化，不得再声称所有 bound source bytes 或 fresh evidence digest 完全不变。行为门禁必须通过，这一点没有放松。



### 4.4 GC-06 native real-process owner wiring（production partial）

当前工作树已把 vendored `ProcessInvokeExecutor` 接入 `v29_owner_execute` 的 optional
`process_invocation={descriptor,args}` 路径；未提供 invocation 时仍走 legacy deterministic
offline fixture fallback，legacy report shape 不主动扩展。native wrapper 在任何 ledger/action
side effect 前校验 typed descriptor/args、descriptor/input digest、approval/mode binding、
per-attempt reservation `v25:<execution_id>:<attempt>` 与 reconstructed domain-separated
invoke-frame digest；host-local `process_context.trusted_roots` 只在 action edge 构造 strict
trusted roots，不进入 durable invocation。

real child 在 create-before-claim、boundary visibility、revalidate、trusted clock、actual IDLE
与 optional op33 之后 exactly once spawn；interpreter/artifact/cwd 必须是 canonical no-symlink
且在 trusted roots 内，owner/mode 与 stat/open device+inode consistency 均通过；child env 是
exact scrubbed fixed-PATH、不用 shell。response validation 重解 strict frame、检查 cap、raw
stdout digest、observation digest/wire hash 与 external-io count；unknown 不重放，replay/recovery
不再 spawn。focused owner-entry gate `v29/tests/test_g3_process_wire.py` 为 **92 cases**
（原 11，GC-06-only 阶段为 72，GC-07 pre-integration 阶段为 81），当前贡献 +81；连同 `test_g3_tool_result.py` 11→31（+20）与 toolchain gate 新增 v25-process assertion 带来的 25→26（+1），pre-GC-09 regression projection 到 1170；GC-09 implementation-partial 时点实测计数为 1209，随后 GC-11 prior-run proof tests 使 active count 为 1213。

结论：GC-06 在 production scope 上仍是 **production partial**，不是 general production pass。
post-boundary `known_not_sent` 的完整 frozen-ledger settlement representation、interpreter/cwd 到
`exec` 的完整 replacement-window closure、GC-06 vector lanes 与 GC-07 剩余 lifecycle/recovery/vector
production scope 仍未关闭；frozen HEAD `47deacf` 的 closeout pass 不扩大这些 production claims。

### 4.5 GC-08 additive Cordis settlement projection（scoped production pass / production qualifiers retained）

当前工作树新增 additive migration version 12 `0012_cordis_settlement_projection_v2`（`depends_on=(7, 8)`）、composer-generated `v29/cordis/schema_v3_projection.sql`、exact-byte `v29/cordis/guarded_projection_manifest.json`，以及独立 `g4v2` profile `1,2,3,4,5,7,8,9,10,11,12`。legacy `g3`/`g4` profile、frozen `v29/cordis/schema_v1.sql`/`schema_v2.sql` 与 version 6 wasm hole 不变；unknown-version probe 现为未注册 version 13（`0013_unknown`）。

`v29_cordis.advance_v2` 是窄 versioned writer：`v=1` 委托 frozen `v29_cordis.advance`；`v=2/class=not_sent` 只接受 closed `{kind,request_key}` body、exact claimed token 与匹配 effect kind，并写 terminal `not_sent`（outcome/outcome_digest 为 NULL）。`not_sent` 因此是 versioned additive completion，不是 runtime 对 frozen `v29_cordis.effects`/`runs` 的直写；runtime driver/projection/worker 没有直接 INSERT/UPDATE 这些表的通道，settlement terminal mutation 只经 `advance`/`advance_v2`。receipt 使用既有 `v29_cordis.requests` exact replay/conflict；stale token、kind mismatch、closed-shape violation 与 payload conflict 均 fail closed。

runtime 侧新增 `v29/runtime/cordis_sql_driver.py` 与 `v29/runtime/settlement_projection.py`：只有 committed V25 settle receipt 存在后才投影，并重读校验 settle/outcome/execution/obligation/effect 的 identity、visibility、artifact/input digest、ticket/fence、settlement state 与 claim alignment。`send_uncertain` 走 frozen v1 `unknown`；`known_not_sent` 走 `advance_v2`；`responded_ok`/`responded_error` 在 exact settled ToolResultRecord 缺失、noncanonical、digest/shape mismatch 或 lifecycle 不精确对齐时仍为 `not_run`/refusal。GC-07 现在已能提供 real-process production-shape rows；§4.7 两条 scoped real-process lanes 已把 `responded_ok`/`responded_error` 投影为 terminal `succeeded`/`failed`，但 general provider/model shapes、vector lanes 与完整 lifecycle scope 未关闭；这两类仍不得伪造 success/failure。

worker recovery 在 dispatch 前优先 projection recovery：已 committed V25 settle fact 的 claimed effect 是 recovery-only，只从 durable facts 投影或 exact replay，绝不重发 external IO；fact chain 不能证明时 fail closed/留待 recovery；legacy non-projection path 也不再直接把 `known_not_sent` 改写成 model/tool failure。focused evidence 是 `v29/tests/test_settlement_projection.py` **130 cases**（pre-integration writer 阶段为 100，初始 GC-08-only 阶段为 92，历史计数保留）加 composer exact-byte check；其中包括手工 seeded exact-record narrow writer proof、GC-07 normalized production-shape positive，以及两条真实 `g4v2` process lanes 的 scoped production projection evidence。

结论：GC-08 scoped real-process projection lanes 是 evidence-backed production pass，但 GC-08 在 production scope 上仍是 **partial**，不是 general full production pass，也不关闭 GC-07 全量 production scope。主 regression 实测为 **24 gates / 1213 cases**、aggregate composition **19/19**（preliminary closeout 已 pass；冻结 HEAD `47deacf` 的同字节双跑已完成；post-documentation 新 HEAD `298279b` verification 已完成）；`test_g3_schema_v3.py` 为独立 **454 cases**；当前 vector partition 为 **pass=21 / not_run=0 / not_applicable=2**。GC-08 相关的 `ES-UNKNOWN-001`、`OA-CLAIMED-NO-BOUNDARY-001` 与 `OA-COMP-NOTSENT-001` 已有 OA/ES vector pass evidence；GC-08 closeout-evidence row 在 frozen HEAD `47deacf` 上 pass，但 general shapes、GC-08 vector lanes、GC-07 剩余 lifecycle scope 与 broader production scope 仍未关闭。

### 4.6 GC-07 durable ToolResultRecord lifecycle（scoped production pass / production qualifiers retained）

当前工作树已把 durable ToolResultRecord lifecycle 接入 real-process owner path。vendored decoder 接受 response 后，exact raw response-frame bytes 写入 execution/attempt/payload-digest-addressed 的 guard-local 私有文件；创建为 `O_EXCL`/0600，file fsync 先于 containing-directory fsync，且无 overwrite/truncate 路径。startup 在 ledger mutation/spawn 前探测同 key slot：有效已存在或 corrupt 都 fail closed into recovery，不重跑 child。

op31 只封闭新增 `tool_result={effect_id,path,local_buffer_digest,outcome,response_digest}` metadata。`record_outcome` 在任何 SQL 写前于事务外重读 exact bytes，强制 deterministic filename binding，校验 raw/semantic digest、outcome、v25 strict response depth/key/error profile；全部匹配才把 evidence、outcome receipt 与 deterministic pending ToolResultRecord 写入同一 op31 transaction。success 写 normalized canonical semantic JSON；typed error 写 exact canonical semantic bytes。raw transport frame 留在 guard-local exact evidence，由 `local_buffer_digest` 认证；public outcome digest 认证 settlement projection 消费的 semantic body。

settle callback 前 native 在数据库事务外重新认证 local exact bytes；腐败不能变成 settled success。settle transaction 把 pending row 原子翻成 settled；非 pending conflict/rollback。`recover_tool_result` 不重跑：PG missing + valid local bytes exactly-once promote，重复 recovery exact replay，post-outcome pending 可经普通 settle path 完成，local missing/corrupt、metadata/content digest mismatch 或 effect mismatch 则 quarantine/debt，绝不伪造成 success。focused evidence：`test_g3_tool_result.py` **31 cases** 与 `test_g3_process_wire.py` **92 cases**，覆盖 strict decoder parity、deterministic path binding、op31/settle-window corruption、startup no-respawn、restore/recovery-settle、production recovery entry、两条 crash windows 与 quarantine/debt。

结论：GC-07 的 production recovery entry / exactly-once pending promotion / pre-settle recovery-settle scoped lanes 是 evidence-backed production pass，但 GC-07 整体仍是 production scope 上的 **partial**，不是 general production pass。crash-before-op31 recovery 目前只 promote ToolResultRecord，不从 guard-local evidence 重建缺失的 outcome receipt/settle；完整 owner reconciler/worker loop、general provider/model shapes、GC-07 vector lanes 与 multi-host/cross-host durability 仍未关闭。frozen HEAD `47deacf` 的 closeout pass 不扩大这些 production claims；post-documentation 新 HEAD verification 是后续独立 evidence-binding 步骤。

### 4.7 GC-07/GC-08 scoped production integration evidence（scoped pass / production qualifiers retained）

当前工作树的最新联调证据只覆盖明确命名的 scoped lanes；它是 evidence-backed production pass，但不构成 GC-07/GC-08 的 broader production full pass：

- production recovery entry：`NativeOwnerExecute.recover` 现在是 restart/recovery 入口。它只做 digest-addressed guard-local response authentication 与 `ledger.recover_tool_result`，不进入 process preparation、不 spawn、不重跑 child。valid local bytes + missing PostgreSQL row exactly-once promote 为 pending；pending + `RECEIPTED` 走普通 settle path；corrupt/mismatch/missing authority 走 quarantine/debt 或 fail-closed refusal，绝不返回 success。入口本身在非 IDLE/closed/autocommit connection 上拒绝，commit 失败为 Unknown，不用缺失 ACK 重试外部动作。
- crash-after-child-before-op31 lane：`test_g3_process_wire.py` 注入 `OP_RECORD_OUTCOME` pre-commit rollback。实测 owner report 为 `stage=record_outcome/reason=outcome_handoff_unvalidated/action_attempted=true`，digest-addressed local file exactly one，`tool_result_records/outcome_receipts/evidence_index` 均为 0，spawn count 精确为 1。startup `execute` 先以 `tool_result_recovery/durable_tool_result_exists` fail closed；production `recover` 返回 `Promoted` 后 PostgreSQL exactly one pending row，重复 recovery 是 `Replay`、row count 不变、spawn count 仍为 1。相同窗口 corrupt bytes 返回 `Quarantined` 并写 deterministic `tool_result_local_missing_or_corrupt` residual debt，无 promotion、无 respawn。
- crash-after-op31-before-settle lane：注入 `OP_SETTLE` pre-commit rollback。实测 pending ToolResultRecord 与 visible outcome receipt 已 durable，execution 为 `RECEIPTED`，settle receipt 为 0，spawn count 精确为 1。production `recover` 不重跑 child，经普通 settle path 返回 `Settled`；ToolResultRecord 到 settled/settled_at，settle receipt exactly one，execution 到 `SETTLED`，spawn count 仍为 1。
- real-process responded lanes：`test_settlement_projection.py` 新增两条真实 `g4v2` lanes。每条 lane 由 production `SessionAPI` start run，frozen model→tool successor claim 真实 `tool_call` effect，随后 `NativeOwnerExecute(process_invocation)` 执行真实 private-fd Python child exactly once。`OP_RECORD_OUTCOME` 在 `OP_SETTLE` 前各 exactly once；execution input digest 与 `v25.input.v1` domain-separated invoke wire digest 精确一致；`responded_ok` 的 ToolResultRecord 是 normalized production shape，`responded_error` 是 exact canonical semantic bytes；二者均 settled 且 effect identity/digest 对齐。
- projection integration：`SettlementProjectionWriter` 对 committed V25 facts 重读 obligation/effect/execution/tool record。input digest alignment 接受 direct digest equality，或用 Cordis effect 的 `key/args` 加 execution/attempt deterministic rebuild `v25:<execution>:<attempt>` invoke frame 后重算 domain-separated digest；其他 mismatch 仍 fail closed。两条 real-process lanes 分别 projection 到 terminal `succeeded`/`failed`；projection 阶段 spawn count 不变（external IO observed count=0），重复 projection 是 exact replay，terminal effect byte-observed state 不双写、不二次 external action。
- 实测 focused evidence：`test_g3_tool_result.py` **31 cases**（不变）、`test_g3_process_wire.py` **92 cases**、`test_settlement_projection.py` **130 cases**、`test_g3_pg_ledger.py` **24 cases**、`test_g3_contract_v2.py` **100 cases**。

状态判定：GC-07 的 production recovery entry / exactly-once pending promotion / pre-settle recovery-settle scoped lanes 记 **production pass**；GC-08 的 real-process `responded_ok`/`responded_error` → ToolResultRecord settled → settlement projection scoped lanes 记 **production pass**。GC-07/GC-08 整体在 production scope 上仍为 **partial**：general model_call/provider body shapes、GC-07/GC-08 vector lanes、multi-host/cross-host durability 与完整 owner reconciler/worker loop 尚未关闭。该 production-partial verdict 与 frozen HEAD `47deacf` 上 closeout-evidence rows pass 并存；前者不被后者扩大。

### 4.8 GC-09 closeout receipt/coverage v2 与 `accept.py --closeout`（pass / final frozen-byte binding）

当前工作树新增 additive `v29-g3-closeout-receipt-v2` / `v29-g3-closeout-coverage-v2` 与
`v29/exec/accept.py --closeout`。v2 receipt 的 closed shape 绑定 run/verdict/start/finish、
最终 HEAD、HEAD tree digest、tracked working-tree source digest、Python/Rust/PostgreSQL/
platform environment、完整 `g4v2` applied chain `[1,2,3,4,5,7,8,9,10,11,12]` 与 reserved
hole `6`、S0–S8 stage counts、full regression gates/cases/aggregate result/terminal digest、
vector manifest SHA/summary digest/runner SHA 与 required/deferred/pass/not_run counts、
schema_v3/settlement_projection/tool_result/process_wire focused terminals、两个 composer
checks、关键 artifact hashes、cleanup proof 与 domain-separated receipt digest。v2 coverage
固定 GC-01..GC-11 行序，每行要求 closed status 与 non-empty evidence refs，并有独立
coverage digest。

`--closeout` 是 live binding path：执行 fresh full regression、23-vector runner、四个
focused gates、两个 composer `--check` 与独立 disposable `g4v2` chain apply/destroy cleanup
proof；只解析当次 terminal/JSON evidence，运行前后重算 HEAD/tree/tracked-source digest，
任一输入漂移、binding 缺失、required fail 或 vector `not_run` 都 fail closed 且不写 green
pair。evidence 写入是 append-only private `O_EXCL`/0600（directory 0700），写后按 bytes
重读并重新 validate；相同 run id rerun 被拒绝且原 evidence bytes 不变。公开 stdout 只含
status/count/digest，不暴露私有 evidence path。

focused tests 实测：`v29/tests/test_g3_evidence.py` **27 cases**，
`v29/tests/test_g3_accept.py` **77 cases**（implementation-partial 时点为 `50→73`；随后 GC-11 prior-run proof tests `73→77`，+4）；active full regression 为 **24 gates / 1213 cases**、aggregate composition **19/19**。

preliminary closeout live-binding run 已真实执行并 pass，保留为 point-in-time history：run id `g3-closeout-prelim-20261222T1725`；receipt digest `2d2f3055fa7fcc94f25a1f60a517a3db17d561fabfee0b3df5fd5a35bec0c5bd`；coverage digest `a5420b4c370a29ab34a6ecff1e419f7bdea0fac515682f5f49b839059888dadb`；当时 coverage rows 为 GC-01..GC-10 `pass`、GC-11 `not_run`。

最终冻结字节证据已在 HEAD `47deacf` 上连续两次通过：A `g3-closeout-final-20261222T1800-a`（receipt `c9c3353fb73ffcc6aff158bc9f0c71d229f3597f7ed2f7caa534cf313aa2f88d`，coverage `7c923f5c892f7b3df1469cb04367d6642db60bc489ead4d5c57efd6e3f3f9912`）与 B `g3-closeout-final-20261222T1800-b`（receipt `8ae173f5d5339429c954d06beb9310806f7c911464373cdc589d42540d335bbc`，coverage `9657a8c81f56e14f880943df9329fffadb85771dcfd824ff39629676efc85112`）。两次 final_head/tree/source 完全相同；每次 regression **24 gates / 1213 cases**、aggregate **19/19**、vector partition **pass=21 / not_run=0 / deferred=2**；B coverage rows 为 GC-01..GC-11 all `pass`。因此 GC-09/GC-10/GC-11 均为 **pass**，overall G3 为 frozen HEAD `47deacf` 上 **full-scope closeout evidence complete**。本次文档提交是 evidence record-only；post-documentation 新 HEAD `298279b` 已连续两次 verification closeout，最终私有 pair 以新 HEAD 为准。

---

## 5. G4 遗留（`docs/reviews/v29-g4-deviation-ledger.md`）

**判据：S0–S3 绿（`test_agent_loop.py` 21 static / 102 live；`test_terminal_barrier.py` 9 static / 43 live；`test_session.py` 44），带明确 scope 限制。**

### 5.1 open 偏差

| id | 级别 | 遗留 |
|---|---|---|
| D-G4-03 | C | 交互产出、active-steer 消费、cancel-aware seal 未交付：frozen G2 loop 不能产出 waiting interaction（`model_receipt_valid(success)` 要求 `result.interaction = null`）；G2 run writer 没有 pending-steer 消费/cancel-aware close。`steer` 只记录 V24 兼容的 `pending_steer` 值并推 generation；`cancel` 只记录 intent 并取消 ready children。operator `run_cancel/run_reconcile/run_compensate` 仍在 G4 之外 |
| D-G4-04 | C | pending/unknown request-receipt 历史未实现；pending → linked terminal 历史与 operator `request_resolve` 未做，也未声称 |
| D-G4-05 | C | `teardown_uncertain` 没有 operator `barrier_resolve`（emit 了 durable response，但不写 ready witness；恢复靠重查与释放原身份） |
| D-G4-06 | C | G4 直接起 run，不经过 G2 的 `run_start` successor（frozen activation 只为 `chat_tool` 建 run_start successor） |
| D-G4-07 | C | `wait` 用有界权威重读 + 时钟/睡眠循环，**没有** LISTEN/NOTIFY 订阅 |
| D-G4-08 | C | `respond` 存在，但 model-originated waiting interaction 不声称（G4 gate 先 seed 一个权威 waiting interaction 来证明 exact matching 与一次 model continuation） |

### 5.2 已记录的（非 open）

- D-G4-01：G4 的 DDL 放在单个 version-9 文件 `v29/runtime/schema_v1.sql` 下，由 `v29/runtime/guarded_ddl_manifest.json` 守护
- D-G4-02：G1 的 unknown-version 探针在 G4 closeout 时从 9 移到 10；additive migration 10/11/12 注册后，当前树使用未注册的 13（`0013_unknown`）

---

## 6. 跨 gate / 文档漂移（本次汇总发现的**记录过期**，未改判）

这些不是新发现的缺陷，而是"下游已经做了、上游 ledger/matrix 还写着旧状态"。

**2026-12-21 对齐提交**：本节的 #1–#8 已在同一天的文档对齐提交里修复（G0 侧因为 `v29-g0-deviation-ledger.md` 的摘要被冻结在 `validation-summary.json`，改为新增 `v29-g0-deviation-ledger-addendum-2026-12-21.md` 而不是直接改主台账）；#9（G4 gate 接入回归套件）在同日随后修复。下表保留为对齐当时的事实记录。

| # | 位置 | 现状 | 依据 |
|---|---|---|---|
| 1 | `v29-g0-deviation-ledger.md` D4 | 仍写 "逐文件 digest 清单未补"（该文件摘要被冻结，不可直接改） | G3 已为 `v25/core`、`v25/process`、`v25/owner` 生成 port ledger（每文件 `source_sha256`/`target_sha256`，`docs/plans/v29-g3-port-ledger.json`、`v29-g3-process-port-ledger.json`、`v29-g3-owner-port-ledger.json`）；已记入 addendum `v29-g0-deviation-ledger-addendum-2026-12-21.md` |
| 2 | `v29-g0-deviation-ledger.md` D8 | 仍写 "trusted-root 方案未选定" | G3-S7 已实现 trusted-root admission（`v29/exec/native/src/process_security.rs`，模式/属主/符号链接逃逸/竞态检查）；已记入 addendum |
| 3 | `v29-g0-deviation-ledger.md` D10 / `v29-g1-deviation-ledger.md` D10 | 仍写 "G2–G8 未执行" | 现在 `1,2,3,4,5,7,8,9` 已实跑（G1/G2/G3/G4 均有 live gate）；G5–G8 仍未执行，`0006`(wasm) 仍是保留洞；G0 侧记入 addendum，G1 侧已在 2026-12-21 更新 |
| 4 | `v29-g1-r-deviation-ledger.md` G1R-DEV-04/05/06/07 | 仍写 G1-R 未建 schema_v2、receipt 仍 v3、Cordis Protocol 只有骨架、session 仍查 inert runtime | G1R-DEV-04 已被 G2 的 version 7 覆盖；05 已被 G2/G3 各自的 receipt schema 绕过；06/07 **需要核实**（`v29/cordis/ports.py` 仍以类型/抽象为主，`test_session.py` 仍在跑 g1-r profile）——建议由对应 gate 的 owner 确认后再改 |
| 5 | `v29-g2-deviation-ledger.md` 末尾 | 仍写 "D-G2-16 is not closed by this inventory/ACL evidence" | §1i 已把 D-G2-16 记为 closed（两条轴）；该末尾句是 B7 之前的措辞 |
| 6 | `v29-g2-conformance-matrix.md` 开头 | 仍写 "records Stage 0 and ported-kernel slices B1–B4" | 实际已有 §4e（B5）、§4f（B6）、§4f.1（B7） |
| 7 | `v29-g3-conformance-matrix.md` 头部 | 写 "gate sequence G3-S0…S8 (9 stages, **20 gates**)", "accepted cases **591**" | 当前是 **24 gates / 968 cases**（已对齐，见上）；本条已不适用 |
| 8 | `v29-g4-conformance-matrix.md` 开头 / `v29-g4-deviation-ledger.md`「Inherited G3 qualifier」 | 已对齐为 24 gates / 968 cases 与 D-G3-01 拆分后的状态 | — |
| 9 | G4 gate 不在回归套件里 | **已修复（2026-12-21）**：`check_g3_regression.py --full` 的 aggregate 增加了四条——`g4_agent_loop`、`g4_agent_loop_live`、`g4_terminal_barrier`、`g4_terminal_barrier_live`（每条用 `lines` 分类器钉住 gate 名与 `live` 标志），aggregate 由 15 项变为 19 项；G3 侧的改动现在会触发 G4 gate。`test_session.py` 仍在 `session_g1`/`session_g1r` 里 |

> 说明：上表 #1–#8 属于"记录未同步"，#9 属于集成覆盖缺口（G4 gate 未被任一自动套件执行），两者都不是新的 gate 失败。

---

## 7. 出处与复现

一手来源（本文件不复制其细节）：

| gate | 文件 |
|---|---|
| G0 | `docs/reviews/v29-g0-deviation-ledger.md` |
| G1 | `docs/reviews/v29-g1-deviation-ledger.md`、`v29-g1-conformance-matrix.md`、`v29-g1-r-deviation-ledger.md`、`v29-g1-r-conformance-matrix.md` |
| G2 | `docs/reviews/v29-g2-deviation-ledger.md`、`v29-g2-conformance-matrix.md` |
| G3 | `docs/reviews/v29-g3-deviation-ledger.md`、`v29-g3-conformance-matrix.md`、`v29-g3-d-g3-01-conformance-attempt-4.md`、`v29-g3-d-g3-01-root-cause-2026-12-20.md` |
| G3s | `docs/reviews/v29-g3s-deviation-ledger.md`、`v29-g3s-conformance-matrix.md` |
| G4 | `docs/reviews/v29-g4-deviation-ledger.md`、`v29-g4-conformance-matrix.md`、`docs/designs/v29-g4-agent-run-deep-plan-2026-12-20.md` |

复现（仓库根，`export PATH="$HOME/.cargo/bin:$PATH"`）：

```bash
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full   # current measured 24 gates / 1213 cases + aggregate composition 19/19
.venv/bin/python v29/tests/test_g3_export_contract.py                   # 74
.venv/bin/python v29/tests/check_g3_d_g3_01_mutations.py                # 171 cases / 80 registered mutants killed / 4 accepted residual
.venv/bin/python v29/tests/test_g3_schema_v3.py                         # 454 cases; independent schema-v3/retry-admission gate, not in --full regression yet
.venv/bin/python v29/tests/test_g3_pg_ledger.py                          # 24 cases; focused PostgreSQL ledger gate, included in --full regression
.venv/bin/python v29/tests/test_g3_vector_runner.py                     # 358 cases; vector runner gate: pass=21 / not_run=0 / not_applicable=2
.venv/bin/python v29/tests/test_settlement_projection.py                 # 130 cases; independent GC-08 settlement-projection gate
.venv/bin/python v29/tests/test_g3_process_wire.py                         # 92 cases; focused GC-06/GC-07 owner-entry real-process/recovery gate
.venv/bin/python v29/tests/test_agent_loop.py --live                    # G4 live gate (focused rerun; already included in the --full aggregate)
.venv/bin/python v29/tests/test_terminal_barrier.py --live              # G4 live gate (focused rerun; already included in the --full aggregate)
```

## 8. 建议的处置顺序

1. **D-G3-01a**：已在 `47d330b` 完成最终确认，A/B 均为 accept；从 open 清单移除
2. **文档对齐**（§6 #1–#8）：一次提交把 G0/G1-R/G2/G3/G4 里过期的 gate 数与状态说明对齐，避免下游误读"已关闭"
3. ~~**把 G4 gate 接入自动套件**（§6 #9）~~ —— 已于 2026-12-21 完成（aggregate 19/19）
4. **G2**：M3 已交付 dispose scanner/driver/recovery 直接证据；下一步先决定 cross-coverage v2 的显式绑定方式，再实现 `G2-SCANNER-DRIVER` 剩余的 upgrade、补 `G2-PORT-PROTOCOLS`、pin/event/concurrency 残余与 D-G2-10/15/17/18。successor ready/creation 已转交 G4 证据绑定，delivery/external-inverse/fresh-install 继续 park（D-G2-14 已于 2026-12-21 关闭）
5. **G4**：D-G4-03…08 是 scope 限制，需要各自的设计决定（若要实现 interaction 产出 / pending-steer 消费 / LISTEN-NOTIFY 等，会触及 frozen G2 writer 的边界）
6. ~~**G3 post-documentation verification**~~：frozen HEAD `47deacf` 的 full-scope closeout evidence 已完成（GC-09/GC-10/GC-11 pass；B coverage GC-01..GC-11 all pass）；post-documentation HEAD `298279b` 的连续两次 verification closeout 也已完成，最终私有 receipt/coverage pair 以该 HEAD 为准。GC-05..GC-08 的 general-shape/vector/reconciler/multi-host 等 scope qualifiers 仍不得扩大；R2/F7 仅在 private trusted-clock contract 内关闭，`1000 ppm` / no-forward-step / lease provenance 是 premises，不是 universal guarantee
