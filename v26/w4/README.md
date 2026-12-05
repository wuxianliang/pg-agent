# v26 W4 · 权威行锁与逆账本 spike checkpoint

日期：2026-12-05（final addendum 2026-12-06） · 状态：**CURRENT FINAL GREEN spike-only / authoritative gate pass** · 性质：spike-grade 验证，不是生产实现、生产启用批准或合同升版。

权威计划：`docs/plans/v26-w4-registry-inverse-plan-repoprompt-2026-12-05.md`。iterate-until-green 授权：`docs/reviews/v26-w4-iterate-to-green-authorization-2026-12-06.md`；infra-repair 计划：`docs/plans/v26-w4-infra-repair-plan-2026-12-06.md`；final closeout：`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`。跨 lane 冻结接口：`v26/w4/INTERFACE-FROZEN.md`；协调者授权写面闭集：`v26/w4/manifest/authorized_write_surfaces.json`。

## 不授权边界

本目录全部证据仅适用于 v26 W4 spike schema、scratch PostgreSQL 18.4、命名角色和受控调度。即使当前 gate 已为 green spike-only，也不授权生产 schema/API、生产 `CordisTxOwner` 角色/GRANT/RLS、完整 RetirementTx/CompensationSpan、外部补偿、owner repair/isolation/degraded close、retention/GC、完整普通观察隔离、PinC/relied guard 或生产启用。green-only 结论同样不得外推。

## Authoritative gate

```bash
uv run --frozen python v26/w4/run_checks.py
```

当前 authoritative run（2026-12-06 infra-repair final）：

- run id：`w4-20261205T203321Z-59514x324000`
- command：`uv run --frozen python v26/w4/run_checks.py`
- exit code：`0`，stdout `RESULT PASS`
- evidence dir：`v26/w4/evidence/w4-20261205T203321Z-59514x324000`
- summary SHA-256：`db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`
- 四态：`pass=1093, fail=0, missing=9, not_applicable=0`
- unexpected missing：`0`
- emitted preauthorized missing：`W4-MISS-04/06/08/09/10/15/16/17/18`（9 个；仍不关闭）
- evidence write errors：`0`；schema errors：`[]`；top-level `infrastructure_errors=[]`
- `inverse-error-lock-retention:COMMIT` 10/10 valid、0 invalid、0 infra、complete；`ROLLBACK` 同样 10/10/0/0 complete
- handoff：`v26/w4/handoff/w4-to-w5.json`，SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`，`gate_result=pass_green_spike_only` 且 summary hash match；`sealed_rosters` count=2、seq-desc roster lengths `[3,2]`
- harness-log SHA-256：`3a19404375eaa5c4ccfc3dcbe66816638256a72f50a7a0271db2a372b48c01aa`；index SHA-256 `2b6878b5651c2cc3af68c2b57c6a9fabe96c142078708bd90dbdc0e8e1c4c13d`，index 记录 summary/handoff/harness-log/index written 且 `result=pass`
- evidence tree：237 files、275,034,702 bytes；case docs W4-00=1、W4-01=1、W4-02=183、W4-03=45、W4-04=1
- full gate log：`prompt-exports/v26-w4-full-gate-20261205T203321Z.log`；preflight：`prompt-exports/v26-w4-full-gate-preflight-20261205T203321Z.txt`
- final closeout：`docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`

当前结论为 **green spike-only**：不是生产批准、不证明生产语义、不授权 W5 之外的范围扩张。W5 是否可启动须按 handoff/owner 后续授权裁定；本 README 不声称 W5 已启动。

---

## 历史 red checkpoint run（2026-12-05，superseded）

注意：由于 singleton handoff 设计（DEV-W4-35），以下历史 handoff hash 是当时记录，不是当前 `v26/w4/handoff/w4-to-w5.json` 的文件 hash；当前 hash 见上方 final run。

历史冻结树 checkpoint run：

- run id：`w4-20261205T125932Z-2603x136000`
- exit code：`1`，stdout 末尾 `RESULT FAIL`
- evidence：`v26/w4/evidence/w4-20261205T125932Z-2603x136000/summary.json`
- summary SHA-256：`072a19041a4eeb9af7e98b86a59fafcb2d641e6a105c3b889669342bc3e1de2e`
- 四态：`pass=910, fail=122, missing=7, not-applicable=0`
- unexpected missing：`0`
- emitted preauthorized missing：`W4-MISS-04/06/08/09/10/15/16`（7 个；仍不关闭）
- evidence write errors：`0`；schema errors：`0`；infrastructure errors：`0`
- handoff：`v26/w4/handoff/w4-to-w5.json`，SHA-256 `b363bcf16ffcbd366e11669ca24544e0c1388e8ce3b444eb8e5801bdc6c34dca`，`gate_result=fail`
- evidence case documents：W4-00 1、W4-01 1、W4-02 163、W4-03 45、W4-04 1

历史 provenance 注记：先前补救 run `w4-20261205T125151Z-81757x152000` 在 hard-assertion worker 尚未完全冻结 `checks.py` 时启动，只作为过程证据保留，不作为最终权威结论。当时最终 run 是在取消剩余 worker、冻结源码后重跑的；这次为获得可信 provenance 而超出本轮 45 分钟修复时间盒数分钟，已记入 deviation ledger DEV-W4-15。

## 已实测通过的核心面

1. **写面封闭/旁路写机检（W4-01 pass）**：`uncovered_write_surfaces=pass`、`absent_approved_write_surfaces=pass`、`manifest_mismatch=pass`、`unauthorized_accepted=pass`、`unauthorized_committed_delta=pass`、DDL probe closure 与 detector positive controls 均 pass。
2. **逆账本确定性矩阵（W4-03 pass）**：23/23 deterministic constructs 已真实执行并通过；`inverse_prefix_exact`、`inverse_identity_exact`、`inverse_success_atomic`、`inverse_failed_not_auto_retried`、`corrupt_stop_exact`、`seal_active_intent_bypass`、`compensation_intent_seal_shape_exact`、`post_seal_forward_inverse_append`、`expected_write_sets_exact`、`unexplained_committed_rows` 全部 pass。inverse race COMMIT/ROLLBACK 各 10 valid iterations 也通过 schedule semantics。
3. **原三条 substantive blocker 已消除**：Lane A exact-retry precedence 修复后 inverse-consumers COMMIT/ROLLBACK semantics pass；canonical-key-order fixture ownership 修后 COMMIT/ROLLBACK semantics pass；consumer-episode-share ROLLBACK baseline/delta comparator 修后 semantics pass。
4. **锁/并发执行覆盖在 final green run 中闭合到 spike 边界**：所有 required lock/concurrency schedules complete；`authority-reread`、`consumer-episode-share`、`canonical-key-order`、`lower-tier-lock-probes`、`inverse-consumers`、`inverse-error-lock-retention`、`append-vs-seal`、`intent-vs-seal`、`valid-concurrent-roots` 的 COMMIT/ROLLBACK 均各 10 valid iterations，invalid=0、infrastructure=0。`required_lock_tier_edges_bound=pass`、`lock_after_reread_exact=pass`。
5. **普通观察面 spike projection（W4-04 pass）**：`w4_observer` 只能读 `w4public.episode_status`，base-table SELECT 关闭；auditor projection 可读。生产适用性仍 missing。
6. **证据纪律**：scratch copied PostgreSQL 18.4、private socket、copied libpq 180004；所有 evidence `O_EXCL` 写入且 transaction-idle 检查 pass。

## 历史 red 的确切原因（2026-12-05 checkpoint/repair cycles，superseded）

本节保留历史 red 过程真相；其中“现在/仍/应修”等措辞均应理解为当时 evidence 语境，不是当前状态。

在历史 checkpoint `w4-20261205T125932Z-2603x136000` 中，gate 曾只剩两个 hard assertion fail：`writes_without_required_lock` 与 `post_commit_observer_exact`。当时 122 个 fail cells 的构成是：

- 2 个 aggregate hard-assertion cells；
- 120 个 append/intent per-iteration cells：两个 schedule × COMMIT/ROLLBACK × 10 iterations × 每轮 3 个失败 cells（`construct_schedule_semantics_exact`、`construct_runtime_roles_exact`、`construct_independent_post_commit_projection`）。

### 1. 历史：append-vs-seal / intent-vs-seal 的字面竞态语义当时未闭合（2026-12-05 substantive blocker，superseded）

两个 schedule 当时已有真实执行证据且 COMMIT/ROLLBACK 各 10 valid iterations，不再是 structured missing。机器证据显示许多子事实为真：reverse-order episode wait edge exact、fixture-probe exact-row binding、release causality、post-seal reject zero-delta、active acquisition scan matrix、post-seal compensation PLANNED shape 等。

但 evaluator 诚实保留 `literal_overlap_evidence_complete=false` 与 machine-readable `sql_semantic_blockers`：

1. `w4ep_invoke_inverse_write` / `w4ep_process_intent_planned` 只接纳 Active/unsealed episode；`w4ep_consume_inverse` / `w4ep_compensation_intent_planned` 又要求 locked Unloading episode，因此不存在可同时满足“成功 append/intent holder”与“真实 seal scanner”两边的已提交 episode 状态。
2. 每个 runtime root entrypoint 在首个行锁后取同一 transaction-scoped exclusive advisory root marker；成功的 append/intent holder 会阻止后续 runtime seal caller 到达 episode row，无法形成计划要求的字面成功竞态。
3. `claimed`/`dispatched`/`unknown` acquisition intent 没有 runtime transition writer，只能经 W4 fixture injector 构造；这可以证明 scan semantics，但不能冒充 runtime-produced active intent overlap。

因此现有证据是分离的 best-available real evidence，不是计划 §7.3 row 7 要求的完整字面 overlap proof；gate 按合同判 fail，没有把它伪装成 pass。

### 2. 历史：Lane C append comparator 当时仍有一个 key-shape artifact（2026-12-05 harness defect，superseded）

`append-vs-seal` 原始 Lane B evidence 中 nested fact `write_order_branch.append_release_causality.append_release_before_consume_scan=true`，但 Lane C evaluator 读取顶层 `write_order_branch.append_release_before_consume_scan`，导致 flag `append_release_before_scan=false`。这不是额外业务写违规；即便修正该 comparator，上述 SQL semantic blockers 仍会使 append/intent 合同 fail。

### 3. 历史：Lane C runtime-role expectation 当时尚未覆盖两个新 schedule（2026-12-05 harness coverage defect，superseded）

append/intent 每轮 `construct_runtime_roles_exact` fail 的直接原因是 `EXPECTED_RUNTIME_ROLE_COUNTS` 没有这两个 schedule 的期望角色 multiset（expected `{}`）。观测到的 actor 仍只有授权 spike roles：append 为 `w4_owner×3 + w4_fixture×1`，intent 为 `w4_owner×2 + w4_fixture×1`；没有观察到 unauthorized role。该项应修 Lane C expectation/边界映射后重跑，而不能把当前 fail 解读为角色越权。

## Lane 状态

当前 final green spike-only 中五个 case 均 pass；R1/R2 infra repair、Lane C persistence/truthful-location 链与 narrow/full gate evidence 详见 `docs/reviews/v26-w4-infra-repair-closeout-2026-12-06.md`。以下保留 2026-12-05 red checkpoint 的 lane 过程叙述，不作为当前 blocker 列表：

- Lane A SQL/fixtures：exact consumed retry precedence 已修复并由 inverse race/deterministic gate evidence 验证；不得外推为生产 SQL 完成。
- Lane B libpq/concurrency：canonical setup conflict 与 consumer-share rollback comparator 已修；append/intent runners 已实现并产出真实分离证据，但当时字面 overlap 被 SQL admission/root-marker/intent-status blockers 阻止。
- Lane C scanner/checks/evidence/gate：dynamic inverse coverage 已接入，23/23 deterministic hard coverage pass；post-commit observer evidence 已覆盖所有 schedules。历史 red checkpoint 当时仍缺 append/intent runtime-role expectations，且 append comparator 有 nested-key artifact；这些 harness defects 经后续 repair cycle 处理，最终状态以 final green run 为准。
- 历史 red checkpoint 证据结果曾为：W4-00/W4-01/W4-03/W4-04 pass，W4-02 fail，整体 red；当前 final green spike-only 中五个 case 均 pass。

## W5 交接要点

当前 handoff：`v26/w4/handoff/w4-to-w5.json`，SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`，`gate_result=pass_green_spike_only`，`summary_sha256=db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`，与 authoritative summary hash 一致。

该 handoff 是 green spike-only machine handoff，不是生产批准，也不由本 README 自行启动 W5。W5 是否可启动、何时启动、以什么范围启动，只能由 handoff 消费方与 owner 后续书面授权决定。

### 历史 red handoff 叙述（superseded）

2026-12-05 red checkpoint 的 handoff 曾为 `gate_result=fail` 且 `sealed_rosters=[]`，当时只能作为缺口清单与部分方法参照。当时列出的优先交接/修复项包括：

1. adjudicate/修复 append-vs-seal 与 intent-vs-seal 的 SQL admission state 与 root-marker serialization 冲突；明确计划 §7.3 row 7 在无法形成字面 overlap 时应判 fail、missing，还是需要 SQL/合同修正。
2. 为 `claimed`/`dispatched`/`unknown` acquisition intent 设计真实 runtime transition 路径，或将 fixture-only scan evidence 明确降级为 partial/missing。
3. 修 Lane C append comparator nested key（`append_release_causality.append_release_before_consume_scan`）并补 append/intent runtime-role expectations，然后重跑 authoritative gate。
4. 在完整 RetirementTx/CompensationSpan、A→B→C、最终 L-Unload、PinC/relied guard 进入 W5 前，不得用 W4 surrogate 结果冒充关闭。

这些历史缺口解释了后续 adjudication/repair 的来源；当前 green spike-only 不关闭 9 个 remaining preauthorized missing，也不把 surrogate 结果生产化。

## 本地纪律

按用户本轮要求：未 commit、未 push；本 checkpoint 未写入 `v26/contracts/**`、`v26/designs/**`、既有 plan、`v26/w2/**`、根 `pyproject.toml`/`uv.lock`。会话期间检测到 `v26/w3/README.md` 已成为 modified（一行 W3 gate-defects 链接）；该文件不属于 W4 产物，未被本 checkpoint 使用，且因无法区分用户/并行外部编辑与误改而未擅自回滚，需 owner 确认。工作区存在与本任务无关的既有 dirty/untracked 文件，未纳入本 checkpoint。

## 后续 authorized repair RED-INFRA（2026-12-06 earlier，superseded）

`docs/reviews/v26-w4-authorized-repair-closeout-2026-12-05.md` 保留完整 RW6 记录；按本 closeout writer 约束该文件未被修改。其唯一 RW6 authoritative gate `w4-20261205T165849Z-78643x235000` exit 1 / `RESULT FAIL`，`pass=1060, fail=0, missing=12, not_applicable=0`，unexpected missing 3；semantic fail 已清零，但 `inverse-error-lock-retention:COMMIT` iteration 4 发生 `timed out waiting for B.B-consume`，仅 4/10 valid，分类为 RED-INFRA。该历史结果解释了后续 infra-repair cycle 的直接起点；当前状态仍以 `w4-20261205T203321Z-59514x324000` 的 green spike-only 为准。

## 历史 Oracle-mandated repair rerun — 2026-12-05 red frozen-tree outcome（superseded）

按 `docs/reviews/v26-w4-oracle-adjudication-2026-12-05.md` 实施并冻结了裁决修复：backend-scoped transaction root marker 与同事务第二根检测、append/intent → `w4ep_transition_unloading` drain → seal 因果链、fixture-injected scan matrix 边界、`W4-MISS-17/18`、valid-concurrent-roots hard assertion、Lane C nested comparator/role expectation、handoff machine-readable notes。

过程 provenance：run `w4-20261205T135323Z-41196x239000` 启动后 Lane B worker 仍写入 `concurrency.py`，只保留为污染诊断证据，不计入 authorized rerun。Lane B 完成后源码稳定，随后执行了首次合格 frozen-tree repair rerun：

- run id：`w4-20261205T140531Z-72855x495000`
- command：`uv run --frozen python v26/w4/run_checks.py`
- exit code：`1`，stdout 末尾 `RESULT FAIL`
- evidence：`v26/w4/evidence/w4-20261205T140531Z-72855x495000/summary.json`
- summary SHA-256：`fd44c63e675d08734518b343d1676c4e52ef14ebab5699f1ca0ed5f01e151f11`
- 四态：`pass=1035, fail=40, missing=12, not-applicable=0`
- unexpected missing：`3`
- emitted preauthorized missing：`W4-MISS-04/06/08/09/10/15/16/17/18`（9 个；仍不关闭）
- evidence write errors：`0`；schema errors：`0`
- handoff：`v26/w4/handoff/w4-to-w5.json`，SHA-256 `fbd2a3117e5db182a8da605848b3a8d29c1d7aa27f674b9cb5e738316fb054cb`，`gate_result=fail`，`sealed_rosters=[]`，但 adjudication notes 已机器可读

 frozen source SHA-256：

- `harness/concurrency.py` `43cf22507a3f844bf1fe1a1c190b43e205dbc762f930e634be17078758756482`
- `harness/checks.py` `69ef11bcd2b39085a4c4848211ed952648683bcfcd732dd1a343ae204ac54074`
- `harness/matrix.py` `4c2026c13a42cf3d721c422db02465e0ea60538d2d4a895128b70cc1c57316de`
- `run_checks.py` `ca2136683ae97615c081387f761030850f43310417ab3f87992ded7ef3a3d8ca`
- 两份 write-surface manifest byte-identical，SHA-256 `af81699e50022b454d103ac50970dac7ed9eac515af96d108c4137eb47bb6fe5`

### 历史最终 red 的精确构成（2026-12-05）

40 个 fail cells 全部集中在 `intent-vs-seal`：20 个 `construct_schedule_semantics_exact` + 20 个由其传导的 `construct_independent_post_commit_projection`。append-vs-seal 的 drain-chain、release/roster/selection、reverse edge 与 post-seal reject 已全部 pass；valid-concurrent-roots COMMIT/ROLLBACK 各 10 valid 且 hard assertion pass；invalid-root 与 unloading matrix pass。

`intent-vs-seal` 的失败不是 scan defer 事实本身为假：四个 active status 的 `defer_exact=true`、`scan_counts_complete=true`、`episode_remains_unsealed=true`，drain chain 也为 true。红色直接原因是 Lane B evaluation 的 `active_status_scan_matrix` 只汇总上述语义键，未把 envelope scan entries 中的 `evidence_origin="fixture_injected"` / `fixture_injected=true` 传播到 evaluation，而 Lane C 按裁决要求检查该机器边界，故 `active_status_matrix_exact=false`。这是 frozen implementation 的 Lane B/C evidence-shape mismatch；gate 仍按合同判红，不再修复。

3 个 unexpected missing 是：

1. `authority_lock_retained_through_failure_commit` — `inverse-error-lock-retention:ROLLBACK` 只有 7/10 valid；iteration 7 因 infrastructure timeout `timed out waiting for B.B-consume` 停止，无 deterministic retry。
2. `writes_without_required_lock` — 因上述 inverse-error 系列不完整而 missing。
3. `post_commit_observer_exact` — 同一完整性前提缺失而 missing。

因此 missing=12 = 9 个 preauthorized missing + 3 个 unexpected missing。inverse-error COMMIT 10/10 与已完成的 ROLLBACK 7/7 iterations 的语义均 pass，但 N=10 完整性未达成。

### 历史收尾判定（2026-12-05，superseded）

那是当时唯一合格 Oracle-mandated frozen-tree repair rerun，结果仍红。按当时裁决 **停止 W4 修复，不启动 W5，进入 W9 rejection path**。不得再开第三轮修复，不得用 append/valid-concurrent-roots 的局部 pass 或 intent scan 子事实冒充 W4 green。该历史判定保持真实；当前状态以 2026-12-06 infra-repair final authoritative run 的 green spike-only 为准。W4 的全部证据仍仅限 spike schema、scratch PostgreSQL 18.4、命名角色与显式调度，不授权生产实现或启用。

## 历史 Investigate + Oracle root-cause addendum（2026-12-05，superseded）

只读调查与最终 Oracle 复核已完成，见 `docs/investigations/v26-w4-root-cause-2026-12-05.md` 与 `docs/reviews/v26-w4-root-cause-oracle-confirmation-2026-12-05.md`。该次历史调查确认的 `intent-vs-seal` 失败原因为 Lane B `run_intent_vs_seal` 在 `concurrency.py:5032-5039` 构造 `evaluation.active_status_scan_matrix` 时丢弃 raw 已携带的 `evidence_origin`/`fixture_injected`；Lane C 在 `checks.py:2724-2745` 按现行机器边界 fail-closed。`141521` 的 42 个 fail cells 是一个聚合缺陷的 42 个证据单元表现，不是 42 个独立缺陷。`141521` 正式分类为 diagnostic / infrastructure confirmation，不是 authoritative。该 addendum 当时的 W4 停止、W5 blocked、W9 rejection path 判定是历史状态；后续 owner-authorized infra-repair cycle 已产生新的 authoritative green spike-only run，当前状态以本 README 顶部与 final closeout 为准。
