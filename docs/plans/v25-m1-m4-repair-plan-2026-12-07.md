# V25 M1–M4 修复实施计划

日期：2026-12-07 · 状态：implementation-ready repair plan

## 1. Goal

在不恢复旧 V25 大工程、不触碰 V26 production seam/PostgreSQL adapter/真实 provider-network-database 的前提下，修复 V25 final review 的四个 major findings（M1–M4），并用重跑的 E1/E2/E3 gate 与新 evidence 使旧 green 不再被误引用。

本计划只覆盖 M1–M4。它不把 B1/B2/B3 的既有修复当作本计划内容，也不要求重新设计 E4b；E4b 仍 blocked。完成本计划是重新申请 focused review 的必要条件，但单独不等于最终接受 E1–E4a。

## 2. 权威依据、基线与 provenance

### 2.1 权威输入

- 本轮唯一验收标准：`docs/reviews/v25-final-review-2026-12-07.md` 第 63–92 行的 M1–M4；同 review 的修复关系与顺序见第 119–131 行。
- frozen 设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md`，尤其 §4/§5/§6/§8/§9/§10。
- 原实施计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md`，尤其共享写域纪律、digest 规则、E2/E3 fault-injection 闭集和 E1/E2/E3 退出判据。
- 当前基线：用户已核实 `HEAD=4820f71`；B1/B2/B3 已修复并提交；E2 gate exit 0（39/39）、E1 gate exit 0（46/46）、E3 gate exit 0（27/27）。

### 2.2 通道降级记录（provenance，不是验收证据）

- 本轮 Oracle lanes 返回 provider error，未产生可用裁决。
- `context_builder` 两次返回 `Context Builder discovery finished without its MCP route`，包括一次按 workflow 降级为 context-only 的调用。
- 因此 M3/M4 与 metadata 形状不是由 Oracle 产出，而是由协调者基于 frozen 设计自身约束作出的裁决；本计划记录并落地该裁决。该 provenance 不构成任何 gate 证据。

## 3. 裁决结果（必须严格执行）

### 3.1 M3：`authorization_expiry` 是 dispatch/action authorization expiry

结论：`authorization_expiry` 是外部动作完成上界，不是 commit-boundary expiry。

理由：设计 §8 的 failover 公式 `admit_after = max(旧 fence 全部 authorization_expiry) + cleanup_margin` 只有在 expiry 上界「外部动作可能仍在飞」时才安全。若 expiry 只是 boundary 提交期限，boundary 提交后动作仍可运行任意时长，successor 可能在旧 owner 的外部动作仍在飞时接管。

实施语义：

1. `BoundaryReceipt` 必须携带不可变 `authorization_expiry_ms`，该值来自被消费的 permit；boundary replay 必须返回同一个值。
2. `commit_boundary` 现有 expiry 检查保留，但它只是更早的廉价闸门，不是 expiry 的唯一 enforcement。
3. executor 前 revalidation phase 必须检查：
   `conservative_now_ms + action_deadline_ms <= authorization_expiry_ms`。
   - equality 允许；
   - checked arithmetic 溢出按 fail-closed；
   - 缺 expiry、缺 RTT upper bound、stale sample、clock rewind 或无法计算 conservative now 均 fail-closed。
4. lease 检查保持独立语义：lease 必须覆盖 `action_deadline_ms + cleanup_margin_ms`。expiry 约束动作完成；lease 约束动作+清理的租约。**不得在 expiry 检查中再次加入 cleanup_margin，也不得从 lease 检查中删除 cleanup_margin。**
5. failover quarantine 公式保持 `max(authorization_expiry) + cleanup_margin` 不变；在以上语义下它才自洽。
6. fake ledger claim 时 `ledger_time + max_action_deadline_ms` 的 expiry 计算可保留：它表示从 authorization issue 时刻起动作最迟完成时间，而不是每次 executor 调用重新获得完整 action deadline。

设计条款影响：这不是改变设计语义，而是消除实现把 expiry 当 commit-only 的错误读法。实施时不得改写 frozen 设计版本；若协调者后续要求文字澄清，应另行升版。受解释约束的条款为 §4.2、§6 step 7–8、§8、§9.1、§12。

### 3.2 M4：优先实现真实 staged append injection；不允许 “24/24 covered + approximation”

结论：采用路线 (a)：在 `FakeEvidenceStore` 内把 append 拆成可控 write / fsync / ack 三阶段，并提供 fake-store-internal injection hook。路线 (b) 只是不可行时的回退。

理由：B3 的核心是不得声称未观察到的覆盖。当前 E3 report 一方面承认两个 fsync 点是 owner-level approximation，另一方面仍把它们计入 24/24 required injection points covered；这正是必须消除的模式。`FakeEvidenceStore::append_raw` 完全受我们控制， staged hook 是小而硬的改动。

实施语义：

1. `EvidenceStore` production/logical port 不变成 harness API；真实切口只加到 `FakeEvidenceStore` 的 fake/test surface。
2. `FakeEvidenceStore` 必须能 arm 单次 injection：
   - `after_write_before_fsync`：`write_all` 已成功返回、`sync_all` 尚未调用时注入；
   - `after_fsync_before_ack`：`sync_all` 已成功返回、append receipt/ack 尚未返回 owner 时注入。
3. injection 的消费证据必须来自 fake store 实际到达该 stage，不得再由 owner 在 `append` 返回后连续记录两个 point 来伪造成消费。
4. E3 crash harness 可把 injected error 作为模拟 owner crash；测试随后 drop owner 并从 durable fake ledger/evidence 重读。该模型证明 owner crash window 的处理，不声称证明 host power-loss/kernel crash。
5. 若实现时发现无法在 fake store 内精确切口，才允许回退路线 (b)：把两个点标为 approximation/not fully consumed，并从 required injection set 移出或使 report 非 green。**禁止保留 “24/24 covered” 与 approximation 并存的组合。**

### 3.3 M1/M2：settlement digest 与 evidence 必须绑定实际 observation/debt facts

结论：owner 不得再用 `OutcomeRecord::new(outcome)` 结算 executor-derived outcome。core 必须提供显式 facts constructor；`ExecutionObservation` 必须携带 observation metadata；process profile 逐项填入；owner evidence/settlement 逐项消费。

关键约束：

1. settlement digest 必须绑定最终 settle 的：`outcome`、`response_digest`、`manual_debt`、`residual_debt`。
2. digest inputs 必须是可恢复事实。若 owner 在 evidence durable 后、settle 前 crash，restart/successor 必须能从 durable evidence 重新构造同一份 facts；不得只凭扁平 outcome 猜测。
3. unknown metadata 必须 fail-closed 或显式标 debt，不得静默写 `false`/`None`。
4. evidence 仍是 audit/observational input，不替代 ledger outcome；但它是 reconstruction settlement annotations 的 durable input，必须包含足够字段。

## 4. 精确接口与数据形状

本节是三个 lane 的衔接合同。实现者可以调整 Rust 名称的表层风格，但不得改变语义；任何偏离必须先回到协调者。

### 4.1 Core observation metadata

在 `v25/core/src/types.rs` 增加小型、executor-agnostic 但 process-compatible 的 metadata 类型，并让 `ports::ExecutionObservation` 携带它：

```rust
pub enum ObservationField<T> {
    Value(T),
    NotApplicable,
    Unknown,
}

pub enum CleanupMetadata {
    VerifiedClean,
    Failed,
    Unproven,
}

pub struct ExecutionObservationMetadata {
    pub exit_code: ObservationField<i64>,
    pub signal: ObservationField<String>,
    pub timed_out: ObservationField<bool>,
    pub stderr_truncated: ObservationField<bool>,
    pub cleanup_status: ObservationField<CleanupMetadata>,
    pub manual_debt: ObservationField<bool>,
    pub residual_debt: ObservationField<Option<String>>,
}
```

语义：

- `Value` = executor 对事实有确定观察；`NotApplicable` = 该事实对未 spawn/未执行路径客观不适用；`Unknown` = 应该能观察但不能证明。
- `residual_debt = Value(None)` 是明确无 residual debt；`Value(Some(reason))` 是明确有 debt；`Unknown` 必须按 debt fail-closed。
- non-process/synthetic observation 可使用 `NotApplicable`，但 executor 已报告 `external_io_count > 0` 时不得用 `NotApplicable` 冒充进程事实。

`ExecutionObservation` 增加 `metadata: ExecutionObservationMetadata`。所有 constructors（fake executor、process executor、owner synthetic uncertain、recovery synthetic uncertain）必须显式选择 metadata，禁止 default 静默填 false/None。

### 4.2 Evidence schema v2（受控 schema amendment）

为满足 “digest inputs 可恢复” 与 “unknown 不静默写 false”，本计划授权一次受控 evidence schema upversion：`v25-evidence-record-v1` → `v25-evidence-record-v2`。

`EvidenceRecord` v2 在 v1 基础上：

1. 新增必填 `manual_debt: bool`；
2. `timed_out` 改为 `Option<bool>`；
3. `stderr_truncated` 改为 `Option<bool>`；
4. `exit_code`/`signal` 保持 optional；
5. `response_digest`、`residual_debt`、`cleanup_status` 保持原有含义；
6. strict exact-key set 与 canonical key order 同步更新；`EVIDENCE_SCHEMA_V2` 常量取代写入与验证。

映射规则：

- `Value(x)` → 写字段值；
- `NotApplicable` → 写 `None`/`null`，且不得加 unknown debt；
- `Unknown` → 写 `None`/`null`，同时必须把 final outcome 标为 debt（见 §4.4）；不得只写 `None` 而不标 debt；
- `manual_debt`/`residual_debt` 在 evidence 中写的是 owner final settlement facts，不是 executor raw hint。若任何 metadata unknown 或 contradiction，final `manual_debt=true` 且 `residual_debt=Some(<deterministic reason>)`。

兼容性：E1–E4a 都是 fake/reference artifacts，没有生产 evidence migration 义务。新 conformance artifacts 全部写/read v2；旧 v1 evidence 不作为新 green 的证据。是否接受 v1 读入不作兼容承诺；测试 fixtures 必须更新到 v2。

设计/计划同步影响：这是 schema amendment，不是 implementer shortcut。实施收尾必须在受影响 review evidence 中显式记录 v2 及理由；若协调者要求 frozen 设计同步，需单独升版设计 §9.1 与原实施计划共享 schema 条款。不得在实施中静默改 frozen 设计文本。

### 4.3 Outcome facts constructor 与 settlement flow

在 core 增加显式 constructor（建议名）：

```rust
OutcomeRecord::with_facts(
    outcome,
    response_digest,
    manual_debt,
    residual_debt,
)
```

其中 `response_digest: Option<String>`，两个 debt 是 bool。canonicalization/digest 规则不变。

owner 内部增加 `SettlementFacts` 或等价私有结构：

```rust
struct SettlementFacts {
    outcome: ExternalOutcome,
    response_digest: Option<String>,
    manual_debt: bool,
    residual_debt: bool,
}
```

必须满足：

1. `run/observe` 路径在 owner invariant 修正后生成 final facts；facts 随 `InsideGuardOutcome`/等价控制流传递到 `finish_after_evidence`，不得在 append evidence 后丢失 debt annotations。
2. `settle_idempotent` 签名改为接收 `&SettlementFacts` 或等价 facts，而不是只接收 `ExternalOutcome`。
3. 第一次 settle 与 ack-loss re-presentment 使用完全相同的 digest。
4. pre-boundary `KnownNotSent` 可以使用全 false/None facts，但必须显式构造。
5. recovery/successor 路径必须从 matching durable evidence v2 reconstruct facts；无 boundary 的 pre-dispatch recovery 例外，使用全 false/None facts。
6. owner conformance 不得再用 `OutcomeRecord::new(outcome).digest_hex()` 断言 executor-derived receipt。

### 4.4 Unknown/contradictory metadata 的 fail-closed 矩阵

owner 消费 executor metadata 时按确定性顺序处理：

1. structural contradiction（例如 `exit_code` 与 `signal` 同时为 `Value`、`timed_out=Value(true)` 与 `exit_code=Value(_)` 同时出现、external IO > 0 但全部 process facts 为 `NotApplicable`）→ final outcome `send_uncertain`，manual/residual debt true，reason 使用固定字符串 `executor_metadata_contradiction`。
2. 任一 debt-relevant field 为 `Unknown` → manual/residual debt true；reason 使用固定字符串 `executor_metadata_unknown:<field>`。多字段时按字段名固定排序并用 `+` 连接，保证 vectors 可精确断言。
3. `cleanup_status=Value(Failed|Unproven)` 或 `residual_debt=Value(Some(_))` 或 `manual_debt=Value(true)` → final manual/residual debt true，并保留最具体 reason；owner invariant（wire digest mismatch、io/retry count violation）优先级高于 executor reason。
4. unknown debt 不自动抹掉 already valid response 的 outcome 分类；但任何 contradiction 或 owner invariant violation 必须降为 `send_uncertain`。
5. evidence 写入的 `residual_debt` reason 必须非空且稳定；digest 只绑定 bool，但 evidence/reconcile 需要 reason 做 audit。

### 4.5 Reconcile 对 metadata 的消费

`reconcile_original` 不得再只看扁平 `observation` 字符串。对 correlating evidence：

1. 同一 boundary 的同一 outcome 且 response digest/debt facts 一致，可采用该 outcome；
2. 任一 matching evidence 带 manual/residual debt 时，状态可采用实际 outcome，但 result 必须是 `ReconcileResult::Debt(...)`，不得返回无债务 `Adopted`；
3. response digest 或 debt facts 对同一 outcome/boundary 冲突时，按 `send_uncertain` debt 处理；
4. late evidence 只 annotate，不覆盖已 settled outcome；
5. successor settle digest 使用从 evidence reconstruct 的 facts，而不是 `OutcomeRecord::new(outcome)`。

### 4.6 M3 expiry API 与 clock 检查

`BoundaryReceipt` 新增必填 `authorization_expiry_ms: u64`。所有 constructors/fixtures/conformance serializers 必须更新。

`RevalidateResult::Valid` 增加 `authorization_expiry_ms`（建议 shape）：

```rust
RevalidateResult::Valid {
    lease_observation,
    authorization_expiry_ms,
}
```

fake ledger revalidate 必须从 durable boundary re-read expiry，而不是从 ephemeral permit 或 caller input 猜测。owner 必须检查 revalidate 返回 expiry 与手中 boundary expiry 完全相同；不一致 fail-closed。

conservative now 使用与 lease 相同的 LedgerTimeSample 公式：

```text
conservative_now =
  ledger_time_upper_bound_ms + (monotonic_now - captured_at_mono_ms) + rtt_upper_bound_ms
```

并要求 sample 未 stale、无 rewind、有加法无溢出。可将该计算抽为 core helper，使 `FakeClock::remaining_lease_ms` 与 owner expiry check 共用；若抽 helper，`v25/core/src/fake/clock.rs` 归 Phase 1 core lane。

检查顺序：

1. `remaining_lease_ms(observation, action_deadline + cleanup_margin)` 必须通过；
2. `conservative_now + action_deadline <= authorization_expiry` 必须通过；
3. 任一失败不得调用 executor，且 evidence/settlement 按现有 fail-closed owner 路径处理。

### 4.7 M4 fake-store staged hook

建议 fake-only API：

```rust
pub enum EvidenceAppendInjection {
    CrashAfterWriteBeforeFsync,
    CrashAfterFsyncBeforeAck,
}

impl FakeEvidenceStore {
    pub fn inject_next_append_crash(&mut self, point: EvidenceAppendInjection);
    pub fn last_append_stage_trace(&self) -> Option<EvidenceAppendInjection>; // 或等价 consumed record
}
```

`EvidenceError` 可增加两个 closed variants 或一个 closed stage variant，用于区分真实 IO failure 与 injected crash。若不愿污染 port error enum，可用现有 error + fake-store consumed trace 证明 injection，但 conformance 不得仅凭“已 arm”记为 consumed。

`append` 内部顺序必须真实为：canonicalize → before-write → write_all → after_write_before_fsync hook → sync_all → after_fsync_before_ack hook → construct/return receipt。partial append 既有逻辑不得绕过该顺序。

## 5. 写域与 phase 划分（严格防并发语义翻转）

默认执行顺序严格串行：`Phase 1 → Phase 2a → Phase 2b → Phase 3`。即使协调者后来允许 2a/2b 并行，也不得改变下述路径独占；任一时刻每个 phase 只有一个 agent 写。

### Phase 1 — core lane（唯一写 core 的 agent）

独占路径：

- `v25/core/src/types.rs`
- `v25/core/src/ports.rs`
- `v25/core/src/digest.rs`（仅在需要 constructor/export glue 时）
- `v25/core/src/fake/ledger.rs`
- `v25/core/src/fake/evidence.rs`
- `v25/core/src/fake/executor.rs`
- `v25/core/src/fake/clock.rs`（仅在抽 shared conservative-now helper 时）
- `v25/core/src/bin/v25_core_conformance.rs` 的 compile-fix 只允许机械适配；语义 vector 更新归 Phase 3。

交付：metadata types、OutcomeRecord facts constructor、BoundaryReceipt expiry、RevalidateResult expiry、evidence v2、fake staged append hook、core unit tests compile/pass。

### Phase 2a — process lane（Phase 1 完成后）

独占路径：

- `v25/process/src/profile.rs`
- `v25/process/src/classify.rs`（仅在 mapping 需要时）
- process unit tests 内嵌模块
- `v25/process/src/bin/v25_process_conformance.rs` 与 `v25_process_build_vectors.rs` 的 compile-fix 只允许机械适配；语义 vector 更新归 Phase 3。

交付：ProcessInvokeExecutor 将 exit/signal/timeout/stderr truncation/cleanup/manual/residual 逐项映射到 core metadata；pre-spawn/spawn-not-started/io-after-spawn/completed 全部路径覆盖。

### Phase 2b — owner lane（Phase 1 完成后；不得写 process/core）

独占路径：

- `v25/owner/src/owner.rs`
- `v25/owner/src/recovery.rs`
- `v25/owner/src/failover.rs`（仅在公式/语义注释或编译适配需要时；公式数值不得变）
- `v25/owner/src/harness.rs`、`v25/owner/src/faults.rs`（仅 M4 harness 接线需要）
- owner unit tests 内嵌模块
- `v25/owner/src/bin/v25_owner_conformance.rs` 的 compile-fix 只允许机械适配；语义 vector/report 更新归 Phase 3。

交付：executor 前 expiry check、settlement facts flow、evidence v2 projection、unknown/debt matrix、reconcile metadata consumption、M4 harness rewiring。

### Phase 3 — conformance/vectors/docs lane（唯一写共享 artifacts 的 agent）

独占路径：

- `v25/core/vectors/e1_vectors.json`、`v25/core/conformance/*`
- `v25/process/vectors/e2_vectors.json`、`v25/process/conformance/*`、`v25/process/src/bin/v25_process_build_vectors.rs` 的 vector definitions
- `v25/owner/vectors/e3_vectors.json`、`v25/owner/conformance/*`
- 三个 crate README
- `docs/reviews/v25-e1-conformance-evidence-2026-12-07.md`
- `docs/reviews/v25-e2-process-profile-review-2026-12-07.md`
- `docs/reviews/v25-e3-reference-owner-review-2026-12-07.md`
- 新增 repair evidence review（建议 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`）

交付：全部 vectors/conformance artifacts 更新，gates 实跑绿，旧 green 明确 superseded。

## 6. M1 — settlement digest binds response/debt facts

### Goal

消除同 outcome/不同 response digest/debt annotations 却产生相同 settlement digest 的漏洞，并保证 crash/restart/successor reconciliation 能恢复同一 digest inputs。

### Done when

- `OutcomeRecord::with_facts` 或等价显式 constructor 存在，digest tests 分别覆盖 response digest、manual debt、residual debt 敏感性。
- owner 所有 executor-derived settle/replay/recovery settle 使用 final facts；没有路径调用 `OutcomeRecord::new(outcome)` 代表真实 executor outcome。
- evidence v2 记录 digest inputs 所需 durable fields（至少 response digest、manual debt、residual debt）。
- successor reconcile 能把 debt evidence 转为 debt result，并能把 reconstruction facts 传给 settle。
- conformance 不再用 zero-annotation digest 断言 executor-derived receipts。

### Key files

- Phase 1：`v25/core/src/types.rs`、`v25/core/src/fake/ledger.rs`
- Phase 2b：`v25/owner/src/owner.rs`、`v25/owner/src/recovery.rs`
- Phase 3：`v25/owner/src/bin/v25_owner_conformance.rs`、`v25/owner/vectors/e3_vectors.json`、相关 conformance artifacts

### Dependencies

- 依赖 Phase 1 metadata/evidence v2 先落地。
- 与 M2 强耦合；不得单独把 M1 标记完成而 evidence 仍无法恢复 facts。

### Size

Medium。类型改动小，但 ownership/recovery/conformance 影响面大。

### 独占路径

按 §5。M1 不允许 owner agent 同时修改 core types；core API 必须先在 Phase 1 完成。

### 测试向量

必须新增/更新：

- core unit digest：仅改 `response_digest` digest 改变；仅改 `manual_debt` digest 改变；仅改 `residual_debt` digest 改变。
- owner positive：`responded_ok`/`responded_error` settlement digest 与实际 response digest 匹配。
- owner debt：cleanup debt 的 response outcome digest 与无 debt 的同 outcome 不同。
- owner ack-loss：settle unknown 后 re-presentment replay digest 完全相同。
- recovery：crash after evidence before settle 后，restart 从 evidence v2 reconstruct facts 并 settle digest 相同。
- successor：带 residual/manual debt 的 evidence reconcile 返回 debt result，且后续 settle 不用 zero-annotation digest。
- negative：evidence digest/debt facts 冲突时不得采用 zero-debt success digest。

### 退出判据

- 相关 core/owner unit tests 通过；
- E1/E3 conformance 全部 exit 0 且 coverage complete；
- 搜索确认 `OutcomeRecord::new(outcome).digest_hex()` 不再用于 owner executor-derived settlement expectation；
- repair evidence 明确引用新 receipt/digest artifacts。

### 禁止事项

- 禁止把 response digest/debt facts 拼进 outcome enum 或增加第四态；
- 禁止为了兼容旧 digest 保留 dual settlement digest；
- 禁止只修 happy path，不修 recovery/successor；
- 禁止用 evidence 覆盖 ledger outcome；evidence 只作为 annotations/reconstruction input。

## 7. M2 — process metadata propagates through executor port to owner evidence

### Goal

把 process runtime/classification 已观察到的 exit/signal/timeout/stderr truncation/cleanup/manual/residual debt facts 穿过 `Executor` port 传给 owner，并写入 evidence/settlement inputs。

### Done when

- `ExecutionObservation.metadata` 存在且所有 executor implementations 显式填充。
- `ProcessInvokeExecutor` 的 pre-spawn/spawn-not-started/io-after-spawn/completed paths 都有 deterministic metadata mapping。
- owner evidence 不再 hard-code `exit_code=None`、`signal=None`、`timed_out=false`、`stderr_truncated=false`。
- cleanup_status 区分 `VerifiedClean`/`Failed`/`Unproven` 与 owner gate/pre-executor 状态。
- unknown/contradiction 按 §4.4 标 debt 或 fail-closed。

### Key files

- Phase 1：`v25/core/src/types.rs`、`v25/core/src/ports.rs`、`v25/core/src/fake/executor.rs`
- Phase 2a：`v25/process/src/profile.rs`、必要时 `v25/process/src/classify.rs`
- Phase 2b：`v25/owner/src/owner.rs`、`v25/owner/src/recovery.rs`
- Phase 3：E2/E3 vectors 与 conformance runners

### Dependencies

- 依赖 M1 的 evidence v2 与 settlement facts contract。
- process lane 不得修改 core API；若发现 metadata type 不足，停止并返回 Phase 1/coordinator，不得自行改 core。

### Size

Medium。mapping 本身小，但跨三 crate 与 vectors 广。

### 独占路径

按 §5。`profile.rs` 归 process lane；`owner.rs`/`recovery.rs` 归 owner lane；`types.rs`/`ports.rs` 归 core lane。

### 测试向量

必须新增/更新：

- exit code：非 zero/非 3 exit + bad/missing frame ⇒ evidence 写 exact `exit_code`。
- signal：signal termination ⇒ evidence 写 exact signal，`exit_code=None`，`timed_out=None or false` 按 v2 mapping 精确断言。
- timeout ⇒ `timed_out=Some(true)`，outcome `send_uncertain`。
- stderr truncation ⇒ `stderr_truncated=Some(true)`；不得把它归为 unknown。
- cleanup verified/failed/unproven 三类分别映射；response 完整但 cleanup debt 仍为 responded outcome + debt digest。
- pre-spawn invalid/spawn-not-started ⇒ external IO 0，process fields `NotApplicable`/null，不标 executor metadata unknown。
- io-after-spawn ⇒ external IO 1，cleanup unproven，manual/residual debt。
- metadata contradiction injection ⇒ owner 降 `send_uncertain` 并标 `executor_metadata_contradiction`。
- unknown metadata injection ⇒ evidence null + explicit debt；不得静默 false/None。

### 退出判据

- E2 unit/conformance 39/39 或更新后的全集 exit 0；
- E3 process-backed fixtures 断言 evidence metadata；
- `rg` 检查 owner evidence constructor 不再含硬编码 process metadata；
- E2 report 不借 process metadata 修改扩大/缩减已有 fault coverage 声称。

### 禁止事项

- 禁止 owner downcast 到 `ProcessInvokeExecutor` 或读取 `last_report` 绕过 port；
- 禁止把 stderr 超限归为 unknown；
- 禁止把 cleanup 成功当作未执行证明；
- 禁止把完整响应后的 cleanup failure 改成 uncertain；
- 禁止在 evidence 存 stdout/stderr/provider content/secrets。

## 8. M3 — enforce dispatch/action authorization expiry before external IO

### Goal

让 authorization expiry 真正成为外部动作完成上界，并使 failover quarantine 公式与 dispatch enforcement 自洽。

### Done when

- `BoundaryReceipt` durable/replay equality 包含 `authorization_expiry_ms`。
- fake ledger revalidate 从 durable boundary 返回 expiry；owner 校验与 boundary 一致。
- executor 只在 lease(action+cleanup) 与 expiry(action completion) 两个独立检查都通过后调用。
- `commit_boundary` expiry gate 保留。
- failover `max(expiry)+cleanup_margin` 公式不变且有测试证明语义不 double-count cleanup。

### Key files

- Phase 1：`v25/core/src/types.rs`、`v25/core/src/ports.rs`、`v25/core/src/fake/ledger.rs`、可选 `v25/core/src/fake/clock.rs`
- Phase 2b：`v25/owner/src/owner.rs`、可选 `v25/owner/src/failover.rs`
- Phase 3：E1/E3 vectors/conformance

### Dependencies

- 依赖 core helper/API；owner lane 不得改变 expiry 语义。
- 与 failover admission 既有 B-series 修复共存，不重开 B1/B2/B3。

### Size

Small-to-medium。核心逻辑小， constructors/fixtures 广泛。

### 独占路径

按 §5。BoundaryReceipt 类型与 fake ledger 只能 Phase 1 改；owner enforcement 只能 Phase 2b 改。

### 测试向量

必须新增/更新：

- boundary commit 复制 permit expiry；replay 返回同 expiry。
- executor 前 `conservative_now + action_deadline == expiry` 允许。
- `conservative_now + action_deadline > expiry` 禁止 executor，external_io_count=0。
- lease enough for action+cleanup 但 expiry insufficient ⇒ 禁止 executor。
- expiry sufficient for action、cleanup 加入后会超过 expiry ⇒ 仍允许 executor（证明 expiry check 不 double-count cleanup），但 lease 自身必须独立覆盖 action+cleanup。
- missing RTT/stale sample/clock rewind ⇒ fail-closed。
- boundary expiry 与 revalidate expiry mismatch ⇒ fail-closed。
- failover missing expiry 仍 fail-closed；max expiry + cleanup margin 不变。
- boundary commit 前已 expired ⇒ commit conflict，且不产生 boundary。

### 退出判据

- E1/E3 unit/conformance exit 0；
- process-backed owner vector 证明 executor 未在 expired authorization 后 spawn；
- failover tests/vectors 不要求 redesign quarantine；
- repair evidence 明确记录该语义裁决。

### 禁止事项

- 禁止把 cleanup margin 加进 expiry check（会 double-count）；
- 禁止删除 lease 中 cleanup margin；
- 禁止用 wall clock 直接替代 conservative ledger-time sample；
- 禁止把 permit expiry 存成 owner ephemeral state 后当作 durable truth；
- 禁止修改 failover 公式来掩盖 dispatch 未 enforcement 的问题。

## 9. M4 — real evidence append write/fsync/ack injection

### Goal

让 `evidence.append.after_write_before_fsync` 与 `evidence.append.after_fsync_before_ack` 的 required coverage 对应 fake store 内部真实阶段，而非 owner-level approximation。

### Done when

- `FakeEvidenceStore` append 内部真实按 write/fsync/ack 分阶段执行；
- fake-only injection hook 能 arm/consume 两个阶段；
- owner crash tests 的 injection 触发点位于 fake store 内部；
- E3 fault report 的 consumption evidence 来自实际 stage trace/error；
- report 文本不再把 approximation 当 full coverage。

### Key files

- Phase 1：`v25/core/src/fake/evidence.rs`、必要时 `v25/core/src/ports.rs`
- Phase 2b：`v25/owner/src/harness.rs`、`v25/owner/src/faults.rs`、必要时 `v25/owner/src/owner.rs`
- Phase 3：`v25/owner/src/bin/v25_owner_conformance.rs`、E3 vectors/report/README/review evidence

### Dependencies

- 依赖 core fake hook 先落地；owner lane 不得在 core 内加 hook。
- 与 evidence v2 同在 `fake/evidence.rs`，必须同 Phase 1 一次完成，避免两个 agent 写同文件。

### Size

Small-to-medium。fake 切口小，但 E3 fault harness/report semantics 需要谨慎。

### 独占路径

按 §5。`fake/evidence.rs` 完全归 Phase 1；owner harness rewiring 归 Phase 2b；report/vector wording 归 Phase 3。

### 测试向量

必须新增/更新：

- after-write-before-fsync injection：write 已发生、hook 在 sync 前触发；owner 被 drop；restart 按实际 durable evidence/integrity 分类，不得重复外呼。
- after-fsync-before-ack injection：sync 已发生、receipt 未返回；restart 能看到 evidence 并完成 receipt/settle，不得重复外呼。
- injection armed 但 append 未到达 stage ⇒ infrastructure error，coverage 不得记 consumed。
- wrong-order/unknown injection point 仍 fail。
- partial append 既有行为不回归。
- concurrent double-arm/重复 arm 或多次 append 的消费语义明确且 fail-closed。

### 退出判据

- E3 conformance exit 0，fault report `verdict=complete`；
- 两个 fsync points 的 consumed evidence 指向 fake-store stage trace/error；
- report 明确 scope：owner crash window exact；不声称 host power-loss/kernel crash proof；
- 若无法达到以上条件，E3 report 必须非 green 或把两点从 required set 移出并标 approximation；不得含糊。

### 禁止事项

- 禁止把 production `EvidenceStore` port 改成通用 harness callback API；
- 禁止在 append 返回后连续调用两个 owner point 并声称 internal coverage；
- 禁止用 `kill -9` 外部脚本或真实 power-loss 宣称测试；
- 禁止为保留 24/24 数字而降低 fault-controller strictness。

## 10. Conformance/vector 更新策略

1. 先让 Phase 1/2 compile-only adaptation 通过 unit tests；不要在实现 lane 中顺手重写 vector semantics。
2. Phase 3 统一更新 vector inputs/expectations，确保一套 facts 同时反映在 evidence、settle digest、receipt、coverage、fault report。
3. E2 vectors 必须由 `v25_process_build_vectors` 生成 canonical file；不得手写生成结果。
4. E1/E3 vectors 若无 generator，则按现有格式做最小受控编辑，并在 repair evidence 中列出修改原因；不得伪造 generator。
5. conformance manifest/receipt/coverage schema version 只有在自身 shape 变化时才 bump； evidence record v2 不自动意味着 conformance report schema bump。
6. 所有旧 artifacts 保留历史，但在 review/README 中标注 superseded，不得继续引用为当前 green。

## 11. 完整验收命令（全部从仓库根执行，全部必须 exit 0）

### 11.1 E1 core

```bash
cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml --check
cargo +1.96.0 clippy --manifest-path v25/core/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked
cargo +1.96.0 run \
  --manifest-path v25/core/Cargo.toml \
  --locked \
  --bin v25_core_conformance -- \
  --milestone E1 \
  --manifest v25/core/conformance/e1_manifest.json \
  --vectors v25/core/vectors/e1_vectors.json \
  --receipt-out v25/core/conformance/e1_receipt.json \
  --coverage-out v25/core/conformance/e1_coverage.json
```

预期 stdout：`E1 conformance verdict=pass_green coverage=complete`。

### 11.2 E2 process

```bash
cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml --check
cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked
cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_build_vectors
cargo +1.96.0 run \
  --manifest-path v25/process/Cargo.toml \
  --locked \
  --bin v25_process_conformance -- \
  --milestone E2 \
  --manifest v25/process/conformance/e2_manifest.json \
  --vectors v25/process/vectors/e2_vectors.json \
  --receipt-out v25/process/conformance/e2_receipt.json \
  --coverage-out v25/process/conformance/e2_coverage.json \
  --fault-report-out v25/process/conformance/e2_fault_injection_report.json
```

预期 stdout：`E2 conformance verdict=pass_green coverage=complete`。

### 11.3 E3 owner

```bash
cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml --check
cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked
cargo +1.96.0 run \
  --manifest-path v25/owner/Cargo.toml \
  --locked \
  --bin v25_owner_conformance -- \
  --milestone E3 \
  --manifest v25/owner/conformance/e3_manifest.json \
  --vectors v25/owner/vectors/e3_vectors.json \
  --receipt-out v25/owner/conformance/e3_receipt.json \
  --coverage-out v25/owner/conformance/e3_coverage.json \
  --fault-report-out v25/owner/conformance/e3_fault_injection_report.json
```

预期 stdout：`E3 conformance verdict=pass_green coverage=complete`。

### 11.4 静态/文本核验

还必须执行并记录：

```bash
rg -n "OutcomeRecord::new\(outcome\).*digest_hex|exit_code: None|timed_out: false|stderr_truncated: false" v25/owner/src
rg -n "after_write_before_fsync|after_fsync_before_ack" v25/core/src/fake/evidence.rs v25/owner/src v25/owner/conformance/e3_fault_injection_report.json
```

核验目的：第一组不得显示 owner 用 zero-facts digest 或硬编码 process metadata；第二组必须显示 injection 已移到/连接到 fake-store internal stage，而不是仅在 append 返回后记录。

## 12. README 与 review evidence 收尾

实施后必须更新：

1. `v25/core/README.md`：evidence schema v2、BoundaryReceipt expiry、E1 最新命令/结果。
2. `v25/process/README.md`：metadata propagation、E2 最新 vector count/结果；不得继续引用 B2/B3 green 作为 M1–M4 后状态。
3. `v25/owner/README.md`：M1/M2/M3/M4 修复语义、E3 最新 vector count/结果、fault report scope。
4. 三个旧 review evidence 文件顶部添加显式 superseded 警示：旧 green 是 pre-M1–M4-repair baseline，不得作为当前接受证据；保留原始运行记录，不改写历史。
5. 新增 repair evidence review，包含：实施 commit、每项 M 的 vector 映射、完整命令与 exit codes、conformance artifact digests、E3 fault report consumption evidence、remaining limitations。
6. final review 后续 focused review 只能引用 repair evidence 与新 artifacts；不得引用旧 E1/E2/E3 green 直接关闭 M1–M4。

## 13. 硬边界

- 不恢复旧 V25 95k 行工程、M0–M3、parity、shadow、UI/provider 兼容。
- E4b 仍 blocked。
- 不触碰 V26 production seam、PostgreSQL adapter、真实 provider/network/database。
- 不实现 daemon/session/multi-owner/multi-host/wasmtime/host import。
- 不把 fake ledger/evidence 的内存或本地文件行为表述为生产 PostgreSQL/kernel durability proof。
- 保持小而硬；不得借修复扩大 scope。

## 14. 未决项与升级条件

以下不是实施者可自由决定的开放项：

1. 若实现证明 evidence schema v2 并非必要，或需要与本计划不同的 schema shape，必须停止并回协调者；不得静默退回 v1 或引入 v3。
2. 若 staged append hook 在 fake store 内无法实现，必须按 §3.2 回退 (b) 并让 E3 report 非 green/标注 not fully consumed；不得伪装 coverage。
3. 若 frozen 设计需要文字升版，由协调者另行授权；实施者不得在本修复中直接改 frozen 设计。
4. Oracle/context_builder 通道修复不属于本实施范围；本计划仅记录 degradation provenance。

## 15. Fidelity check（实施完成后逐项核对）

- [ ] M1：digest 绑定 response digest/manual debt/residual debt，并且 recovery/successor 可 reconstruct。
- [ ] M2：process metadata 逐层传播；无 hard-coded false/None；unknown 显式 debt/fail-closed。
- [ ] M3：BoundaryReceipt/revalidate 携带 expiry；executor 前检查 action completion；lease 独立包含 cleanup；failover 公式不变。
- [ ] M4：两个 fsync injection points 在 fake store 内部真实消费，或 report 非 green/approximation；无 mixed claim。
- [ ] Phase/write-domain 纪律未被破坏；core API 先于 process/owner 落地。
- [ ] E1/E2/E3 fmt/clippy/test/build_vectors/conformance 全部实跑 exit 0。
- [ ] README/review evidence 已 supersede 旧 green。
- [ ] 未触碰硬边界。

## References

- `docs/reviews/v25-final-review-2026-12-07.md`
- `docs/designs/v25-external-execution-core-design-2026-12-06.md`
- `docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md`
- `v25/core/src/{ports.rs,types.rs,digest.rs,fake/ledger.rs,fake/evidence.rs,fake/executor.rs,fake/clock.rs}`
- `v25/process/src/{profile.rs,classify.rs,spawn_unix.rs}`
- `v25/owner/src/{owner.rs,recovery.rs,failover.rs,harness.rs,faults.rs}`
