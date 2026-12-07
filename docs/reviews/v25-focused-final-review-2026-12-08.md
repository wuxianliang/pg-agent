# V25 focused final review — B1–B3 / M1–M4 closure

日期：2026-12-08
审查对象：已提交 V25 修复链，HEAD=`55de3e4`（`v25: bind settlement facts, propagate process metadata, enforce dispa...`）
审查性质：focused final review；只读审查；不授权或实施 E4b/生产接线

## 结论

**Verdict：reject。**

不是因为 M1–M4 大面积失败；相反，M1、M2、M3、M4 在 reference/fake 语义上的主要缺陷已经闭合，B1/B2 也已闭合。拒绝的原因是 **B3 仍未完全关闭**：E2 fault-injection report 仍把若干并未真实发生在命名 runtime stage 的语义/前置校验覆盖记为 `kind="injection"`。因此 `20/20 required injection points injection_covered` 仍是局部结构性假绿。唯一验收标准要求 B1–B3 与 M1–M4 全部关闭；只要 B3 仍 open，整体不能 accept。

即使后续修复完成，**E4b 仍 blocked**：本链不授权 production seam、PostgreSQL adapter、daemon/session、真实 provider/network/database、V24/V26 物理复用、parity/shadow/UI compatibility 或生产批准。

## 审查范围与方法

### 范围

纳入：`v25/**`、`docs/designs/v25-*`、`docs/plans/v25-*`、`docs/reviews/v25-*`。

排除：interleaved V26/W6 提交与当前未提交 V26 dirty 文件。审查时 `v25` 与相关 V25 review 路径无未提交改动。

重点链：

`343f0fc` 设计冻结 → `1a88554` 计划 → `d79e616` E1 → `565b321` E2 → `2b3da2e`/`1e68bc8` E3 → `9456865` E4a → `25f0baa` final review(reject) → `8ee92c8` B1 → `4820f71` B2+B3 → `3274e48` M1–M4 计划 → `55de3e4` M1–M4 修复。

### 审查方法与工具降级

本 review 使用了直接代码/文档/artifact 核验。按要求曾尝试 RepoPrompt `context_builder` 深审，但工具两次返回：

`Context Builder discovery finished without its MCP route`

因此本文**不声称**完成了一次成功的 RepoPrompt Context Builder review。后续 Oracle 调用也未能获得工作区内容，不能作为独立代码审查证据。本文结论基于对 frozen review、repair plan、repair evidence、`3274e48..55de3e4` diff artifact、当前 committed source、committed conformance artifacts 的直接抽查。

为避免改写 gate artifacts，本轮没有就地重跑三个 conformance gate；本轮核验了 committed artifact 的 schema/count/run id/hash、关键 fault consumption rows，以及 owner/core/process 源码中的决定性路径。协调者给出的 fmt/clippy/test 与 gate exit 0 事实与 committed artifacts 的高层状态一致，但本文的结论主要依赖语义审查而不是简单复述这些绿色信号。

## 逐项 disposition

| Item | Disposition | 结论 |
|---|---|---|
| B1 successor reconcile/recovery 不结算 terminal state | **closed** | successor recovery 现在会 reconcile、settle，且 send_uncertain/missing/uncertain evidence 进入 `Settled(SendUncertain)`/UNKNOWN_DEBT；late evidence annotation-only。 |
| B2 artifact replacement window | **closed** | script 模式执行 verify 时核验过的 bytes，经私有 0700/0600 execution file 与 `/dev/fd/N` 传入 child；替换 artifact path 不再改变被执行 bytes。 |
| B3 E2 fault consumption 声明派生 | **open** | 已有真实 runtime fault controller 和若干真实消费，但 `argv.build`、`env.build`、`frame.encode` 至少仍存在 stage/action 语义错配；fault report 的 `injection_covered` 结论不能被接受。 |
| M1 settlement facts binding/recovery | **closed** | settle digest 现在绑定 outcome、response digest、manual debt、residual debt fact；evidence durable 后 crash/recovery 可重建同一份 facts，且不重复外呼。 |
| M2 process metadata hard-coded false/None | **closed** | process executor 传播 exit/signal/timeout/stderr truncation/cleanup metadata；unknown 进入 fail-closed/debt；未发现 owner 中硬编码 `timed_out:false`/`stderr_truncated:false`。 |
| M3 authorization expiry pre-validation | **closed** | `conservative_now + action_deadline <= authorization_expiry` 在 executor 前 fail-closed；lease 的 action+cleanup margin 独立；failover `max(expiry)+cleanup_margin` 未改成 double count。 |
| M4 fsync stage fault consumption | **closed** | fake evidence append 的两个 crash point 位于真实 write/fsync/receipt 序列内部；consumption 依赖 exact stage trace，不再是 append 返回后补记。 |

## B1 — closed

前次问题不是缺少 crash/restart 处理，而是 successor recovery 只分类、不把原 attempt 推进到 terminal ledger settlement，且 `"RECONCILED"` 被错误当作 terminal state。

当前实现中：

- `v25/core/src/fake/ledger.rs:565-622`：successor reconcile 对 `Dispatched`、缺失/不确定/冲突 evidence 分派 `successor_adopted_unknown_debt` 或 `successor_evidence_missing_debt`，并把状态推进到 `Receipted`/`Dispatched` 后续可结算路径；`Receipted(SendUncertain)` 不被 evidence-missing 简单升级成正向结果。
- `v25/owner/src/recovery.rs:429-492`：owner 在 reconcile 后重读 core state，选择 `settle_outcome`，并以 evidence-derived facts 调用 `settle_idempotent`；不会把 reconcile 中间态当 terminal。
- `v25/owner/tests/state_machine.rs:1203-1305`：successor uncertain evidence、positive evidence with debt、conflicting response facts 均覆盖 successor settle/digest/no-redispatch 语义。
- `v25/owner/src/bin/v25_owner_conformance.rs` 的 `E3-REC-011` 断言 late evidence after settle 为 annotation-only，且 recovery replay 原 settle receipt。

未发现 B1 修复在 reference/fake 语义上引入 terminal-state regression。

## B2 — closed

前次问题是实现能检测 verify 后 artifact 被替换，但没有闭合窗口。

当前实现中：

- `v25/process/src/profile.rs:254-299`：script artifact bytes 经 artifact/runtime/descriptor binding 验证后作为 `verified_artifact_bytes` 继续传递；executable mode 在无法用 verified-fd closure 时明确 unsupported/fail-closed。
- `v25/process/src/execution_fd.rs`：verified bytes 写入私有 0700 目录下 0600 文件，并打开私有 fd。
- `v25/process/src/spawn_unix.rs:92-115`：child 使用 `/dev/fd/<fd>`，而不是原 artifact path；fd 只在受控 spawn window 解除 CLOEXEC，`pre_exec` 关闭其他继承 fd。
- `v25/process/src/profile.rs:760-792` 附近测试覆盖 post-verify rename replacement 与 in-place modification，断言执行的是 verified bytes。

这闭合了 script-mode replacement window。它不是 sandbox，也不防御同 UID 攻击者或平台级 `/dev/fd` 语义差异；这些是显式边界外限制，不构成 B2 reopen。

## B3 — open（blocker）

### 已有改进

B3 修复确实引入了 strict runtime fault controller：

- closed injection-point/action sets；
- exact ordered one-shot consumption；
- 未消费 declaration、wrong-order、wrong-action、unknown point 均 fail；
- 多个 pipe/lifecycle/runtime 点有真实 instrumentation，例如 stdin/stdout/stderr corruption、exec error pipe、deadline/reap/process-group kill、cleanup verification。

因此，原 final review 所述“只是遍历 JSON declaration 填 vector id”已不再是对整个 E2 harness 的准确描述。但这不等于所有 20 个 required points 都被真实 runtime effect 消费。

### 仍未关闭的结构性 false-green

1. **`argv.build` / `env.build` 的消费证据没有证明 argv/env 构建阶段发生。**

   `v25/process/src/bin/v25_process_conformance.rs:1327-1354`：

   - harness 构造 `tampered_descriptor(&layout, "argv0")` / `tampered_descriptor(&layout, "env")`；
   - 但随后用原 fixture 的 `ArtifactRef` 绑定该 descriptor；
   - 观察到的拒绝是 descriptor digest/binding mismatch；
   - 在确认 refusal 后即 `consume_injection("argv.build", "tamper_argv")` / `consume_injection("env.build", "tamper_env")`。

   这证明了 artifact-ref binding 能拒绝不一致 descriptor；它没有证明执行器进入了 `argv.build` 或 `env.build` 阶段，也没有证明该阶段对 tampered argv/env 的 runtime handling 被触发。把这记为 injection consumption，是 semantic/input-validation coverage 对 runtime injection coverage 的替代。

2. **`frame.encode` 的 action 语义明显错配。**

   `v25/process/src/bin/v25_process_conformance.rs:727-741` 构造 1MiB oversized input，断言 `ProcessInvokeExecutor::new(...)` pre-spawn 拒绝，然后消费：

   `controller.consume_injection("frame.encode", "exceed_stdout")`

   这里被触发的是 request/input frame 大小约束，不是 stdout。同一 vector 后半段才通过 `inject_stdout_over_cap_for_conformance()` 真实触发 stdout cap，并正确消费 `stdout.read/exceed_stdout`。因此 `frame.encode/exceed_stdout` 至少存在 action-name/semantic mismatch；它不能作为 frame-encode stage 的诚实 injection evidence。

3. **修复 review 已承认这些点不是 executor runtime 内部 hook。**

   `docs/reviews/v25-b2-b3-repair-2026-12-07.md:67-72` 明确写道：

   - `descriptor.load` / `descriptor.validate` 是 parser refusal assertion，executor 本身不运行；
   - `argv.build` / `env.build` / `artifact.resolve` 是 descriptor binding 校验处被拒；
   - `frame.encode` 是 constructor input-size refusal；
   - 若审阅者要求“仅 runtime hook 算 injection”，这 6 点应重分类为 `scenario_coverage`。

   前次 final review 的 B3 修复标准正是要求区分真实 runtime/instrumented consumption 与语义覆盖；不能在保留原计划 required set 的名义下继续把语义覆盖标记成 injection。

4. **committed report 仍把这些点算作 injection。**

   `v25/process/conformance/e2_fault_injection_report.json` 声明 `consumption_mode="observed_runtime_effect_only"`、`20/20` required points `injection_covered`。在当前实现语义下，这个高层结论至少对 `argv.build`、`env.build`、`frame.encode` 不成立。由于 final acceptance 要求全部 required points 被诚实消费，B3 保持 **open**。

### B3 最小修复建议

不能只改 report 文案。最小实质修复二选一：

1. **保留 §5.5 的 20-point required set**：为 `argv.build`、`env.build`、`frame.encode` 增加 conformance-only、实际位于相应构建/编码阶段的 instrumentation；fault declaration 触发该 hook，runner 在观察到 exact runtime effect 后才 consume。`descriptor.load` / `descriptor.validate` / `artifact.resolve` 也应按同一标准逐项重新证明，而不是依赖“输入级 negative 足够接近”的默认假设。
2. **若项目决定接受输入驱动/validator refusal 作为这些 pre-spawn points 的合法 fault model**：必须先修改 authoritative plan/final-review 的 injection 语义定义，明确这类 stage 允许 input-driven injection，并说明每点的 exact stage boundary；然后把 runtime-hook 类与 validator-input 类在 report schema 中显式区分。不能在当前冻结标准下继续把它们混同为 `observed_runtime_effect_only`。

无论选择哪条路径，当前 `argv.build/env.build/frame.encode` rows 应先降级为 `scenario_coverage` 或标记 incomplete；E2 gate 在修复前不应声称 20/20 injection consumption complete。

## M1 — closed

### 关键证据

- `v25/core/src/types.rs:545-594`：`OutcomeRecord::with_facts` 把 outcome、response digest、manual debt、residual debt fact canonicalize 进 `v25-outcome-record-v1`；tests 断言改变任一 fact 会改变 digest。
- `v25/owner/src/owner.rs:289-364`：`FinalObservation::from_executor` 从 executor observation 提取 outcome/response digest/debt fact；`zero_facts` 只用于尚未到达 executor、无 response 的明确 refused 路径。
- `v25/owner/src/owner.rs:905-928`：owner evidence record 持久化 `response_digest`、`manual_debt`、`residual_debt` 以及 process metadata。
- `v25/owner/src/recovery.rs:68-240`：recovery 从 correlating evidence 重建 response/debt facts；digest/debt 冲突会降级为 `SendUncertain` + debt。
- `v25/owner/tests/state_machine.rs:890-1029`：wire mismatch 与 crash-before-settle recovery 重用既有 evidence，恢复后的 settle digest 与 reconstructed response/debt facts 一致，且不重复外呼。
- `v25/owner/tests/state_machine.rs:1240-1305`：successor positive evidence with debt 及 conflicting response facts 均覆盖 digest/debt 绑定。

因此，owner 在 evidence durable 后、settle 前 crash 的场景中，original/successor recovery 可以从 durable evidence 重建同一份 settlement facts；settlement digest 不再只是 outcome-only。

### 非阻塞合同缺口

`v25/core/src/fake/ledger.rs:526-553` 的 `reconcile_original` 本身仍主要按扁平 `observation` 字符串分类；digest/manual/residual debt 的事实冲突由 owner recovery 在进入/围绕 ledger 调用时补偿。当前 reference-owner 路径下不变量成立，所以 M1 判 closed。但这与 repair plan §4.5 中“`reconcile_original` 不得再只看扁平 observation 字符串”的强表述不完全同形。建议后续把 debt/digest conflict 语义下沉到 ledger port，或把 reconcile 输入改成已验证/已分类的 closed evidence-facts 类型，避免未来绕过 owner 的 direct caller 误 adopt 正向 outcome。此项不单独 reopen M1，但应作为合同 hygiene 修复。

## M2 — closed

### 关键证据

- `v25/process/src/profile.rs:540-609`：pre-spawn failure 的 process metadata 为 `NotApplicable`；runtime IO failure 为 `Unknown`；真实进程观察值按 exit/signal/timeout/stderr truncation 填充。
- `v25/process/src/profile.rs:469-477`：cleanup 结果映射为 `verified_clean` / `failed` / `unproven`。
- `v25/process/src/profile.rs:432-438`：response decode failure 不伪造 exit/signal metadata。
- `v25/owner/src/owner.rs:101-175`：owner 把 unknown/contradiction metadata matrix fail-closed 为 `SendUncertain` + debt；`external_io_count` 与 outcome contradiction 也降级为 uncertain。
- `v25/owner/src/owner.rs:968-999`：evidence null metadata 序列化保留 `null`，不是静默省略。
- static scan：`v25/owner/src` 未发现 `timed_out: false` / `stderr_truncated: false` 硬编码；`OutcomeRecord::new(outcome)` 的 outcome-only digest 构造在 owner production path 0 命中。
- `v25/owner/src/bin/v25_owner_conformance.rs` 的 `E3-ORC-006` 覆盖 unknown metadata、contradictory signal metadata、timeout metadata，并断言 evidence projection 与 settle digest。

未发现仍把 unknown metadata 静默写成 false/None 的 owner 路径。`null` 在 evidence 中是 nullable metadata 的显式编码，配合 `residual_debt` reason 不构成 silent false。

## M3 — closed

### 关键证据

- `v25/core/src/types.rs` / `v25/core/src/fake/ledger.rs`：`DispatchPermit` 与 `BoundaryReceipt` 携带 `authorization_expiry_ms`；commit/replay/reread/revalidate 保留同一 expiry。
- `v25/owner/src/owner.rs:464-473`：`authorization_expiry_allows_action` 使用 fresh ledger-time upper bound 与 RTT upper bound 计算 conservative now，并用 checked arithmetic 判断 `conservative_now + action_deadline <= expiry`；overflow、missing RTT、stale clock fail-closed。
- `v25/owner/src/owner.rs:822-859`：lease 检查仍要求 `action_deadline + cleanup_margin <= lease_until - ledger_time_upper`，然后独立检查 expiry mismatch 与 authorization expiry；不满足时 executor 前拒绝并记录 uncertain evidence。
- `v25/owner/src/failover.rs:55-64`：successor `admit_after` 仍取 `max(lease_until, authorization_expiry_upper_bound) + cleanup_margin`；cleanup margin 没有被加进 authorization expiry，也没有从 lease 要求中移除。
- `v25/owner/src/bin/v25_owner_conformance.rs:1579-1593` 断言 happy-path equality boundary 与 cleanup margin independence；`:1706-1759` 覆盖 insufficient expiry 和 revalidate expiry mismatch，均要求 `external_io_count=0`。
- `v25/owner/src/owner.rs:1112-1120` 单测覆盖 equality allowed、超过 1ms 拒绝、overflow fail-closed。

语义上，authorization expiry 是“external action completion 必须不晚于”的上界；cleanup margin 只属于 lease/incarnation safety window。没有发现 double-count 或公式破坏。

## M4 — closed

### 关键证据

- `v25/core/src/fake/evidence.rs:215-225`：`append` 的真实顺序是 `write_all` → consume `after_write_before_fsync` → `sync_all` → consume `after_fsync_before_ack` → 建 receipt。hook 位于 fake store 内部对应 stage。
- `v25/core/src/fake/evidence.rs:163-171`：stage consumption 是一-shot，stage trace 在消费时记录。
- `v25/owner/src/faults.rs:206-228`：`consume_fake_evidence_append_crash` 只有在 `last_append_stage_trace()` 等于 declaration 的 exact stage 时才计 consumption；否则报 infrastructure/verification error。
- `v25/owner/src/bin/v25_owner_conformance.rs:966-979`：`crash_original_at_evidence_stage` arm injection、运行 dispatch、要求 `OwnerError::Evidence(AppendFailed)`，再用 fake-store exact stage trace consume。
- committed `v25/owner/conformance/e3_fault_injection_report.json` 中两个 fsync-stage rows 的 consumption evidence kind 均为 `fake_store_append_stage_trace`，并记录 exact stage。
- `v25/owner/README.md:145` 明确该模型是 owner crash window exact，不声称 host power-loss、kernel crash、PostgreSQL durability。

因此 M4 已消除原先“24/24 covered 与 approximation caveat 并存”的矛盾；剩余 limitation 是明确 scope limitation，而不是隐藏 false-green。

## Gate/artifact 核验结果

committed artifacts 的高层状态为：

- E1 receipt：`E1-20261207T131146Z-local`，`pass_green`，46/46 pass。
- E2 receipt：`E2-20261207T131147Z-local`，`pass_green`，39/39 pass。
- E3 receipt：`E3-20261207T131151Z-local`，`pass_green`，27/27 pass。
- E2 fault report：`complete`，`consumption_mode="observed_runtime_effect_only"`，`declaration_use="install_and_validation_only; declarations never imply coverage"`。
- E3 fault report：`complete`，`consumption_mode="observed_runtime_effect_with_fake_store_stage_trace"`。

这些绿色结论不能推翻 B3 的 stage-semantics 问题：E2 report 自身正是被质疑对象，不能用 report 的 `complete` 字段证明 report 的 consumption 语义正确。

## 新发现

### F1（blocker）— E2 fault report 仍混同 validator/input semantic coverage 与 runtime injection consumption

同上文 B3。最小证据：

- `v25/process/src/bin/v25_process_conformance.rs:1327-1354`：argv/env tamper 在 descriptor-binding refusal 后计 consumption。
- `v25/process/src/bin/v25_process_conformance.rs:727-741`：oversized input constructor refusal 被计作 `frame.encode/exceed_stdout`。
- `docs/reviews/v25-b2-b3-repair-2026-12-07.md:67-72`：修复 review 明确承认这些点不是 executor runtime 内部 hook。
- `v25/process/conformance/e2_fault_injection_report.json`：仍声称 `observed_runtime_effect_only` 与 20/20 injection coverage。

这足以使 B3 保持 open，并阻塞整体 accept。

### F2（major）— repair evidence 的 commit/run/digest provenance 已 stale

`docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` 存在两处事实性不一致：

- `:9-10`、`:224` 称证据对应 uncommitted working tree、base/HEAD 为 `3274e48`；但最终实现已经作为 `55de3e4` 提交。
- `:152-175` 的 artifact digest/run id 表与当前 committed artifacts 不匹配。例如当前 committed receipts 为：
  - E1 `E1-20261207T131146Z-local`，receipt sha256 `896d97b0d7eaf17ae3c334347c41f034dfba4568aa85f2584a6bc84bffeb1775`；
  - E2 `E2-20261207T131147Z-local`，receipt sha256 `fe63bd59565205b90e377ef6edfa473567a3587fadb62fd3be90061d01e6ed51`；
  - E3 `E3-20261207T131151Z-local`，receipt sha256 `b72c3f0759061f79487c43bf2d5369eadced42b2a518f02f1de620e390e4ba00`。

  这些与 repair evidence 中列出的 run id/hash 均不同；owner README 也仍引用旧 E3 run id。

这不证明 gate 结果造假，但使 repair evidence 不能作为最终提交状态的准确 provenance，也不满足 repair plan §12 要求“包含实施 commit”的精神。修复时应刷新 evidence/README 中 implementation commit、run id、artifact digests，或明确把旧表标成 superseded intermediate run 并新增 final committed-run 表。

### F3（minor）— `reconcile_original` port primitive 尚未内建 facts-aware adoption

如 M1 所述，owner recovery 已补偿事实冲突，因此当前 reference-owner 不变量成立；但 `v25/core/src/fake/ledger.rs:526-553` 仍直接按 evidence `observation` 字符串做 adopted/uncertain/debt 分类，未内建 response digest/manual/residual debt conflict 语义。建议后续将该逻辑下沉或收窄 port 输入类型，避免未来非-owner caller 绕过补偿逻辑。此项不阻塞本次 M1 判定，但应列入合同清理。

## E1/E2/E3 Done-when 重新评估

- **E1：满足（限 fake/reference core scope）。** ledger state machine、boundary replay、authorization-expiry carry、successor reconcile 与 canonical serialization/conformance artifacts 在当前范围内闭合；E1 pass 仍不证明 PostgreSQL durability。
- **E2：不满足。** B2 与 M2 已闭合，但 B3 仍 open；E2 退出判据明确要求 §5.5 injection points 被对应 negative/fault vectors 覆盖且不存在 unused/incorrect consumption。当前 20/20 injection claim 不可信。
- **E3：owner-local 修复基本闭合；正式 Done-when 仍不能最终记满足。** owner 编排、crash/recovery/failover、facts binding、metadata propagation、expiry、fsync stage evidence 在 reference/fake scope 下已经满足其关键技术不变量。但 E3 计划依赖 `E1+E2 pass_green`；由于 E2 的 pass_green 仍建立在 B3 false-green 上，E3 里程碑形式化验收应暂缓记录为最终满足。
- **E4a：静态 neutral/fixture seam 未发现新增物理绑定或越权；最终状态依赖 E2/E3 重新验收。** 未在本轮发现 E4a 自身把 V24 物理表或生产 seam 接进来的证据。
- **E4b：仍 blocked。** 不接受任何 production seam/adapter/daemon/real provider/network/database/V24-V26 physical reuse/parity-shadow-UI compatibility claim。

## 越界检查

未发现本修复链声称以下内容：

- 生产批准或 production owner；
- PostgreSQL-backed owner 或 PostgreSQL durability proof；
- host power-loss/kernel-crash durability proof；
- V24/V26 path/physical dependency；
- 真实 provider、真实网络、真实数据库；
- daemon/session/multi-owner/multi-host/scheduler；
- parity、shadow 或 UI compatibility 复活。

相反，README 与 repair evidence 多处显式保留这些限制。

## 最小修复路径（解除 reject）

1. 按上文 B3 修复 `argv.build`、`env.build`、`frame.encode` 的真实 stage consumption；同步复核 `descriptor.load`、`descriptor.validate`、`artifact.resolve` 是否满足明确定义的 input-driven fault model。
2. 在真实修复前，将相关 rows 降级为 `scenario_coverage` 或 incomplete，使 E2 fault report 不再声称 20/20 runtime injection complete；修复后重新生成 E2 vectors/report/coverage/receipt，并至少重跑 E2 gate。若 E2 输入摘要或 owner replay 映射受影响，重跑 E3 gate。
3. 更新 `v25-m1-m4-repair-evidence-2026-12-08.md` 与相关 README 的 implementation commit、final run id、artifact digests；旧 run 信息要么移除，要么明确标记 superseded。
4. 建议同步处理 F3，把 facts-aware reconcile 下沉到 ledger port 或收窄输入类型；即便不作为本轮 blocker，也应避免后续 port misuse。

完成以上后，可以再进行一次小范围 focused review；若 B3 被诚实关闭且 provenance 修正，当前证据显示 M1–M4 与 B1/B2 不需要重新大改。
