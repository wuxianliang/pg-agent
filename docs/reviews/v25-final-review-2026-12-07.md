# V25 final review — E1–E4a external execution core

日期：2026-12-07
审查性质：RepoPrompt final review；只读审查已提交 V25 链。本文是新增 review，不修改代码、合同、计划或其他 review。

## 审查范围与方法

纳入范围的提交链：`343f0fc`（设计冻结）、`1a88554`（实施计划）、`d79e616`（E1）、`565b321`（E2）、`2b3da2e` + `1e68bc8`（E3）、`9456865`（E4a）。明确排除 interleaved `4d42297` V26/W6 提交以及当前全部 dirty/untracked V26/W6 文件。

实际审查路径限于：`v25/core/**`、`v25/process/**`、`v25/owner/**`、`v25/seam-v24/**`、权威设计/计划、`docs/reviews/v25-e1-*`、`v25-e2-*`、`v25-e3-*`、`v25-v24-neutral-seam-*`。本 review 复核了设计/计划 Done-when、核心 Rust 实现、conformance runner/vector/receipt/coverage、fault-injection 报告和 seam 报告。RepoPrompt `context_builder` 的 review 路由本轮返回 `Context Builder discovery finished without its MCP route`，因此深审以直接文件审查实现；未运行会重写 conformance artifacts 的 gate 命令。

## Verdict

**reject**

理由不是 V25 方向错误，也不是发现了生产接线；相反，交付总体保持了小范围和 fake/reference 边界。拒绝接受 E1–E4a 为最终完成，是因为至少三个**显式 Done-when/硬 invariant 未真正闭合**：successor recovery 不把 unknown/adopted outcome 结算到账本终态、E2 artifact replacement-window 证据把竞态检测误当闭合、E2 fault-injection report 由声明而不是实际消费生成。这些问题会直接影响三态/recovery 正确性与 conformance 可信度。

即使后续修复这些 blocker，**E4b 仍保持 blocked**：本 review 没有发现也不授权 V26 production seam、PostgreSQL LedgerPort adapter、V24/V26 物理表复用、生产 owner、daemon、真实 provider/network/database 接线。当前也不存在 `docs/reviews/v25-v26-production-seam-*` pass 报告。

## Blocker findings

### B1. Successor reconcile/recovery 不把原 attempt 结算到 `SETTLED{send_uncertain}` / `UNKNOWN_DEBT`

权威设计要求 `DISPATCHED` 在证据不足时进入 `RECEIPTED{send_uncertain}`，随后以原身份 settle 为 `SETTLED{outcome}`；并明确 `send_uncertain` 结算为 `UNKNOWN_DEBT` 账本终态，禁止自动重试（`docs/designs/v25-external-execution-core-design-2026-12-06.md:129-139`）。

实现断裂在两处：

1. `FakeLedger::reconcile_original` 看到 `send_uncertain` 时只追加 `successor_adopted_unknown_debt` annotation 并返回 `Debt`，不把状态迁移到 `RECEIPTED` 或 `SETTLED`；看到 responded evidence 时最多把 `DISPATCHED` 改成 `RECEIPTED`，也不 settle（`v25/core/src/fake/ledger.rs:535-549`）。
2. successor 路径在 `recover_execution` 中只调用 `reconcile_original` 并生成 `ReconcileAdopted/ReconcileDebt` report；只有 original identity 分支才调用 `settle_idempotent`（`v25/owner/src/recovery.rs:203-245`）。`reconcile_report` 又把 report 的 `terminal_settlement` 标成 outcome 对应的终态，尽管账本并未 settle（`v25/owner/src/recovery.rs:257-274`）。

E3 conformance 不仅没有发现这个问题，还把非 core-state 的 `"RECONCILED"` 当作 terminal_state 接受：`E3-FAIL-003` 在确认 `ReconcileDebt` 和 invocation count 后直接返回 `send_uncertain/RECONCILED`（`v25/owner/src/bin/v25_owner_conformance.rs:925-940`）。这使一个仍停在 `DISPATCHED` 或 `RECEIPTED` 的 attempt 被证据表述成已接管终局，违反三态/恢复硬 invariant。由于旧 owner 已终止，reference recovery 不结算就意味着没有可靠路径把 `UNKNOWN_DEBT` 变成账本终态。

最小修复建议：

- 明确并实现 reconcile 的原子/两段语义：要么 `reconcile_original` 在 ledger 内完成 receipt+settle/CAS；要么它返回 adopted outcome，而 `recover_execution` 必须以 successor current auth 立即对 `original_identity` 幂等 settle。`Debt(send_uncertain)` 必须 settle 为 `ExternalOutcome::SendUncertain`；`Adopted(responded_*)` 必须 settle 为对应 outcome；已 settled 的 late evidence 只 annotation，不覆盖。
- E3 vectors 必须断言真实 `CoreState::Settled(outcome)` 和 settle receipt，不接受 `"RECONCILED"` 作为 terminal ledger state。
- 增补回归向量：successor evidence missing、successor evidence uncertain、successor late responded before/after settle 都验证最终账本状态和 no-redispatch。

### B2. E2 artifact replacement-window 没有闭合，却被当作 fail-closed 证据

E2-ART-004 要求核验后替换 artifact 时必须有 replacement-window defense 或 fail-closed，且不得执行替换后 bytes。当前实现只是在 spawn 前再次按路径重读并重算 digest：注释也承认它只“keeps the residual window minimal”，不能证明 replacement 没有已经发生（`v25/process/src/profile.rs:184-192`）。随后 spawn 仍然把**路径**传给解释器，而不是使用第一次核验过的 fd/bytes（`v25/process/src/spawn_unix.rs:67-70`）。`verify_artifact` 虽然返回持有 `File` 的 `VerifiedArtifact`（`v25/process/src/artifact.rs:88-112`），该 fd 没有参与执行。

因此确定性 hook 只能证明“如果替换发生在第一次 verify 和第二次 verify 之间，实现能检测”；它不能证明“第二次 verify 到 interpreter open path 之间不会发生替换”。local backend 与 owner 通常同 UID，approval-directory invariant 也没有由实现强制，故这不是理论外的攻击面。

最小修复建议：

- 真正的修复是采用 verified-fd/verified-bytes 执行语义，或把 script mode 也像 executable mode 一样声明 unsupported/fail-closed，直到能闭合窗口；不能只靠第二次 path digest check 宣称防御完成。
- 如果选择依赖 approval-directory invariant，就必须把该 invariant 变成可验证的 profile admission 条件，并明确 reference profile 的 trust boundary；即便如此也不能声称完全消除 post-verify race。
- 修正 E2-ART-004 evidence/README/review 表述：当前实现最多是 race-shrink/detection，不是 replacement-window closure；在未修复前该 vector 不得 pass。

### B3. E2 fault-injection report 是 declaration coverage，不是实际 consumption coverage

计划 §5.5 要求注入点 unknown、required 未消费、顺序错误都使 vector fail/infrastructure error；E2 退出判据也要求 fault-injection report 显示注入点被对应 negative/fault vectors 覆盖，unused required injection point 不得存在。

当前 `fault_report` 只是遍历 vector JSON 中声明的 `faults[].at`，把对应 vector id 填进每个 injection point；没有 runtime fault controller、没有 consumption ordering、没有证明自己真的触发（`v25/process/src/bin/v25_process_conformance.rs:1111-1157`）。换言之，只要 vector 声明了某个 injection point，即使 scenario 从未在对应点注入，也会报告 `covered`。这与 E3 的 observed-consumption 模型不同，属于结构性假绿风险。

最小修复建议：

- 为 E2 引入与 E3 类似的 `FaultController`：validated declaration、wrong-order/action mismatch/unconsumed fail、每条至多消费一次。
- 只有观察到 runtime effect 后才 consume；fault report 聚合 consumption，而不是复制 declaration。
- 对 deterministic fixture cases，如果注入点只是语义覆盖而非真实插桩，应降格为 scenario coverage，不能标记为 injection-point consumed。

## Major findings

### M1. Owner settlement digest 不绑定 response digest 或 debt annotations

`settle_idempotent` 固定用 `OutcomeRecord::new(outcome).digest_hex()`，该构造函数把 `manual_debt=false`、`residual_debt=false`、`response_digest=None`（`v25/owner/src/owner.rs:705-735`）。但 executor observation 已携带 `response_digest`，且 core 的 `OutcomeRecord`/digest 明确设计成对 response digest 与 debt annotation 敏感。结果是两个同一 outcome 但响应 digest 不同的外部执行会得到相同 settlement digest，cleanup/manual debt 也不进入 outcome digest，削弱可对账性与 replay 绑定力。

最小修复建议：扩展/明确 `ExecutionObservation` 与 owner settlement pipeline，至少把 `response_digest` 写入 `OutcomeRecord`；cleanup/manual/residual debt 若能由 executor 观察，也必须进入同一 canonical outcome record。若设计只想 digest outcome enum，则应反向修改设计/计划并解释为什么 `OutcomeRecordV1` 含 response/debt 字段；当前实现与 frozen digest 规则更一致的解释是 owner 遗漏。

### M2. Owner evidence 丢失 process cleanup/classification metadata

设计 EvidenceRecord 包含 `exit_code?`、`signal?`、`timed_out?`、`stderr_truncated`、`cleanup_status`、`residual_debt?` 等字段。reference owner 在 append evidence 时却硬编码 `exit_code=None`、`signal=None`、`timed_out=false`、`stderr_truncated=false`，cleanup_status 也只有粗粒度字符串（`v25/owner/src/owner.rs:644-664`）。E2 `ProcessInvokeExecutor` 内部已经观察 timeout、signal、stderr truncation、cleanup debt，但这些事实没有穿过 Executor port 到 owner evidence/settlement。successor reconcile 因此只能看到被扁平化的 outcome，不能审计关键 cleanup/residual debt 事实。

最小修复建议：扩展 core `ExecutionObservation` 或新增 narrow observation metadata port，传播 exit/signal/timed_out/stderr_truncated/cleanup/residual_debt；owner evidence 必须逐项填写，unknown metadata 要 fail-closed 或标 debt，不能静默写 false/None。

### M3. dispatch authorization expiry 只在 boundary commit 前检查，post-boundary/pre-exec 窗口没有执行期约束

fake ledger 在 claim 时计算 `authorization_expiry`，并只在 `commit_boundary` 中检查 `permit.authorization_expiry_ms() < ledger_time_ms`（`v25/core/src/fake/ledger.rs:317-367`）。boundary committed 后，`BoundaryReceipt` 不携带该 expiry，owner revalidate 只检查 current auth lease + action deadline + cleanup margin（`v25/owner/src/owner.rs:543-577`）。如果 owner 在 boundary 后、executor 前停顿超过原 dispatch authorization expiry，当前实现没有任何机制拒绝外呼；但 failover quarantine 又依赖“旧 fence 全部 authorization_expiry + cleanup_margin”作为安全接管界限。

这可能是设计语义缺口，也可能只是实现遗漏，但两者不能继续含糊。最小修复建议：权威设计先明确 expiry 是“commit boundary expiry”还是“dispatch/action authorization expiry”。若是后者，boundary/revalidate 必须携带并检查 expiry，且 executor 前 conservative now + action deadline + cleanup margin 不得超过 authorization expiry；若是前者，则 failover 公式不能用 permit commit expiry 代替 external action 完成上界，需重新设计 quarantine bound。

### M4. E3 evidence fsync injection points 是 owner-level approximation，不能证明计划要求的 crash 窗口

E3 review 已诚实披露：`evidence.append.after_write_before_fsync` / `after_fsync_before_ack` 不是 kernel/fsync interleaving fidelity，因为 `FakeEvidenceStore::append` 不暴露内部 write/fsync 切口（`docs/reviews/v25-e3-reference-owner-review-2026-12-07.md:420-425`；实现上 append 返回后才记录两个 point，见 `v25/owner/src/owner.rs:667-672`）。披露本身正确，但这意味着“24/24 required injection points covered”不能被解释为计划 §5.5 精确注入点已全部真实消费。

最小修复建议：拆分 EvidenceStore append 为可控 write/fsync/ack 阶段，或在 fake store 内提供真正的 injection hooks；在此之前 E3 report 应把这两个点标为 approximation/not fully consumed，而不是 full observed coverage。

## Minor findings

- E2 多个 negative suite vector 在一个 vector 内实际运行多次 fixture process（例如 meta/frame/strict JSON suite），但最终用 `observed_static(..., external_io_count=1)` 汇总（如 `v25/process/src/bin/v25_process_conformance.rs:386-488` 一带）。如果 `external_io_count` 定义为“每个 logical attempt 的外呼次数”，需要在 evidence 中显式说明；如果定义为 vector 实际 process spawn 总数，则当前 receipt 明显少计。建议拆成独立 vectors 或报告 `attempts/external_io_total` 两个字段。
- E1/E2/E3 review 文件总体都正确声明 fake/reference 边界；但未把本 review 的 B1–B3 作为 open risk 披露。修复时不应只 patch code，还要同步修订 evidence 文档，避免旧 green 被继续引用。

## Done-when 评估

### E1 — 部分满足，但受 B1 设计/实现断裂影响

E1 的 strict JSON、digest、permit 内存形态、显式 state transition、fake IdleGuard/Clock/EvidenceStore 与 dependency isolation 在 fake-core 范围内总体符合计划。`DispatchPermit` 不 Clone/不序列化，executor 无 boundary 拒绝，ack-loss  vectors 比单纯 happy path 强。

但 `reconcile_original` 的 semantics 本身就是不完整的 recovery 状态机的一部分：它能 adopt/annotation，却不能形成账本终态。若把 E1 孤立看成“port primitive-only”，它可算局部实现；若按权威设计的三态/ledger terminal invariant 验收，B1 使 E1 不能作为最终 correct fake ledger 接受。

### E2 — 不满足 Done-when

除 B2/B3 外，E2 的 strict frame、meta/stderr 差异、bounded stdout/stderr、process-group/pipe pump、env/fd closure、offline fixture 覆盖面都比较扎实。问题是一个 artifact/security required vector 和 fault-injection exit criterion 都没有真实闭合，因此 E2 pass_green 不能按当前证据接受。

### E3 — 不满足 Done-when

owner ordering、no-boundary-no-executor、same-owner/restart second-IO blocking、ack-loss reread、offline process replay、隔离扫描均有价值；review 也明确不声称 PostgreSQL-backed owner 或生产 durability。可是 successor recovery 不 settle terminal outcome 是核心恢复语义错误；再加上 outcome/evidence metadata 丢失与 fsync injection approximation，E3 不能算 reference owner 最终合格。

### E4a — 在静态 seam 范围内基本满足，但依赖上游修复后才能最终接受

E4a checker/report 对 ten seam vectors、negative mutations、digest pins、stderr/meta 差异、prepare/release/inspect unsupported、physical adapter gap 都有清晰约束。报告明确禁止 V24 物理表/effect queue/host journal/worker 复用，禁止 byte parity/shadow/UI/provider compatibility，并正确指出 `known_not_sent` 不能静默映射到 V24 outcome（`docs/reviews/v25-v24-neutral-seam-2026-12-07.md:15-24`）。未发现 E4a 意外绑定 V24 物理表。

E4a 的问题主要是依赖性：它引用 E1/E2/E3 pass_green 作为前置事实（同 report 第 59 行附近），而本 review 认为 E2/E3 green 不能成立。因此 E4a 可在“静态 fixture seam”窄范围内视为基本正确，但不能作为最终交付链的一部分接受。

## 范围、生产声明与旧 V25 复活检查

- 未发现把 reference owner 称为生产批准或 PostgreSQL-backed owner 的正当化声明；既有 review 反而反复声明 fake/reference 边界。
- 未发现 PostgreSQL durability 被声称完成。E3 review 明确 ledger file fixture 只是 verification artifact，不是 file-backed ledger/PostgreSQL adapter。
- 未发现 E1–E3 对 V24/V26 代码、SQL、物理表、函数、角色的 runtime dependency；E4a 只做静态 seam。
- 未发现 parity/shadow/daemon 复活。实现仍是 core/process/owner/seam 的小范围交付，没有恢复旧 V25 M0–M3、byte parity、shadow tape、UI/provider 兼容或 daemon/session。
- E4b 未启动也未完成；按计划和本 review 结论，它仍 **blocked**。即使 B1–B3 修复，也只能重新评审 E1–E4a，不能自动打开 E4b。

## 最小修复顺序建议

1. 先修 B1：定义并实现 successor reconcile→terminal settlement 的账本状态机；更新 fake ledger、owner recovery、E1/E3 vectors。没有这个修复，三态/recovery 核心承诺不成立。
2. 再修 B2：真实闭合 artifact replacement window，或明确 script mode unsupported/limited 并撤销对应 green。
3. 同步修 B3：让 E2 fault coverage 基于 runtime consumption，而非 declaration。
4. 然后修 M1/M2：把 response/debt/cleanup metadata 贯穿 Executor observation、evidence 与 outcome digest。
5. 澄清并修 M3 authorization expiry 语义；最后重跑 E1/E2/E3 全部 gates，生成新的 evidence，再做一次 focused final review。

完成上述修复前，V25 E1–E4a 不应被视为最终交付；E4b 仍 blocked。
