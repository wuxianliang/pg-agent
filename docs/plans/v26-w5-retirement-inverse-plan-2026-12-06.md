# v26 W5 · 退役与逆回放 Deep Plan（Retirement Inverse）

日期：2026-12-06 · 状态：**FINAL Deep Plan** · 性质：未来实施计划，不是实施授权、不是生产批准、不是合同升版、不是 W4 重跑或改判

## 0. 命题、授权边界与 pinned provenance

### 0.1 命题（W1 format）

**命题**：在严格 spike 边界内，可以用逐逆 `RetirementTx`、外部逆 `CompensationSpan`、最终独立 `LifecycleTx(L-Unload)` 的组合，证明 teardown 经保护路径调逆回放时：所有权校验能拦截 A→B→C 旧逆误回收；退役不损毁新版本效果；成功路径只回收自己的贡献；失败/unknown 不被跳过、重试或伪装 consumed；普通读面不能依赖部分补偿前缀。

**证伪向量**：

- `W5-01`：同一 stable key 依次提交 A→B→C 三代可辨别贡献；分别尝试落后两代与一代的旧逆。期望锁后 owner/version/观测域不匹配，写 `inverse_failed` 并阻塞，C 完整（W1 `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md:197-205`）。
- `W5-02`：目标缺失、同 ID 异版本、观测域内部分目标不匹配分别成格；正对照只回收自己的贡献，补偿/consumed/progress 同提交（同前）。
- `W5-03`：退役期间竞争普通读者、在飞 step、pin、`teardown_safe` 读与关闭尝试；普通读面不得看到可依赖的部分补偿前缀，`relied` 未清不得关闭（同前）。

### 0.2 非授权边界

本计划只描述未来分开授权后的 W5 spike 实施。当前仍禁止：写 W5 implementation/SQL/harness/fixture/gate/evidence run；修改 W4/contracts/designs/历史 verdict/schedule；重跑 W4；联网或访问数据库；推断生产 schema/API/roles/scope/GRANT/RLS/enablement；把 drain-chain 当 direct overlap；把 fixture-injected acquisition rows 当 runtime lifecycle writes（input package `docs/plans/v26-w5-deep-plan-input-2026-12-06.md:147-156`）。`implementation_authorized=false`、`orchestrate_authorized=false`、`sql_gate_or_evidence_generation_authorized=false` 仍是本计划完成时的机器事实。

### 0.3 pinned W4 provenance

唯一权威 W4 run：`w4-20261205T203321Z-59514x324000`；summary SHA-256 `db0664aefd4224915489a5ba633f103940da19987566fd134204bc21dfef586f`；handoff SHA-256 `f961e60c791afeb0a8fabe8e2e9d0ed80e43163988cd6ede8ef890ff75b078a9`；gate `pass_green_spike_only`；counts `pass=1093, fail=0, missing=9, not_applicable=0`；emitted missing exactly `W4-MISS-04/06/08/09/10/15/16/17/18`；handoff `preauthorized_missing` 是 complete registry 01–18 而非 emitted list；sealed rosters count `2`、lengths `[3,2]`、append-vs-seal COMMIT/ROLLBACK iteration `0`；boundary `spike_only_not_production`（input package `docs/plans/v26-w5-deep-plan-input-2026-12-06.md:11-27`）。handoff path 是 mutable singleton overwritten path，W5 只能消费 run id/hash 与 `v26/w5/input-manifest.json` pin；hash mismatch 或 input conflict 是 stop condition，不得静默更新输入。

## 1. 四个 W1 必答题的 exact answers

W1 四问原文在 input package `docs/plans/v26-w5-deep-plan-input-2026-12-06.md:57-64`。以下逐题回答；`missing` 均指出受影响 gate cell。

### Q1：权威 A→B→C 反例有哪些，怎样映射为可核对的 effect ID、目标版本、观测域和 pin/episode？

**答案分三层：**

1. **原始权威反例**：r2 §5.3 第 5 条——旧 episode 将 A 改到 B，新 episode 又改到 C；退役旧 episode 若静默写回 A，就损毁 C。该层没有完整输入清单、effect id 枚举或覆盖矩阵；**完整原始输入 inventory/coverage mapping 保持 `missing`**。受影响：不能把 W5-01 宣称为“完整原反例覆盖”，只能宣称覆盖 W1 minimum vector。
2. **合同 walkthrough concrete instance**：`v26/contracts/transaction-boundary-v1-walkthrough.md:121-170` 将反例具体化为 stable key `K`、旧 episode `E1` effect `eB`、逆 `rB` 想恢复 A、新 episode `E2` effect `eC`、当前 `owner_effect_id=eC`。这是**落后一代**的权威实例；它不是两代落后实例。SQL binding：`SQL-W3-AUTHORITY`、`SQL-W3-INVERSE`、`SQL-W3-TARGET`、`SQL-W3-OWNER-COMPARE`（walkthrough `:133-161`）。
3. **W5 minimum spike instantiation**：为满足 W1 的“两代与一代”要求，未来 fixture 在同一 stable key `K` 上使用 deterministic scratch identities：`epA/eA/rA`（最老 generation，逆想恢复 pre-A）、`epB/eB/rB`（中间 generation，逆想恢复 A）、`epC/eC/rC`（当前 owner，值 C；`rC` 是 positive control，期望只恢复到 B）。退役 `epA` 的 `rA` 是落后两代；退役 `epB` 的 `rB` 是落后一代。每个 fixture row 记录 `(fiber,episode,seq)`、owner episode、target key `K`、target version、observed-domain key set、input hash/descriptor digest。core lane A 不依赖 active `PinC`；pin binding 只属于 lane C adversarial fixture。上述 identities 是 **W1 test-vector-derived scratch identities**，不是对原始完整 inventory 的发现或补齐，也不能引用为 prior art。

**矩阵列**：`case_depth ∈ {two_generations_stale, one_generation_stale}`、`expected_owner_effect_id/version`、`actual_owner_effect_id/version`、`observed_domain_match`、`pin/episode seed hash`、`resulting inverse row`。

### Q2：哪些目标在同一 `RetirementTx` 中按什么顺序锁定，所有权不匹配、目标缺失和普通逆失败各留下什么行？

**锁序**：authority `FOR UPDATE` → episode `FOR UPDATE` → inverse ledger row `FOR UPDATE` → observed-domain stable target keys ascending逐行 `FOR UPDATE`。依据 TB4.12 (`v26/contracts/transaction-boundary-v1.md:401-403`) 与 `consume_one_inverse` (`v26/contracts/transaction-boundary-v1.md:419-443`)。首个 `RetirementTx` 还在 authority+episode `FOR UPDATE` 内 scan active acquisition/compensation intents 并写入或确认 `inverse_intake_sealed`；只有发现 active intent 时才 defer，不得先验假设 seal 已存在（TB4.8 `v26/contracts/transaction-boundary-v1.md:337-340`；walkthrough W2 `:94`）。retirement 消费既有 `seq`；TB4.14 的“锁后分配 seq”约束的是正向写入插入逆，不是退役消费阶段。

**失败行形状**：

| case | compensation boundary? | committed rows / visibility | suffix/close |
|---|---|---|---|
| owner/version/observed-domain mismatch | **不打开** | 外层同一 `RetirementTx` commit：`inverse_failed` + diagnostic + ledger suffix blocked + lifecycle no-advance receipt；target 不变 | suffix 与 final close blocked |
| target missing | **不打开** | 同上；missing target 是 ownership failure，**不得**发明 `absent_ok`（TB4.11） | 同上 |
| ordinary inverse error after ownership pass | 打开后 rollback | 部分补偿写入随 boundary rollback 消失；外层 commit `inverse_failed` + diagnostic + blocked suffix + no-advance receipt | 同上 |
| cancel/FATAL/backend/outer error | 不定；整 tx abort | 零权威残留；inverse 仍 pending；不得补写确定失败 | 新事务同 identity 锁后重查 |

walkthrough W3 rows `:129-131` 是 binding matrix；probe events：`owner_compare_after_lock`、`compensation_boundary_opened`、`compensation_boundary_rolled_back`、`inverse_failed_committed`、`retirement_tx_aborted`。

### Q3：每次消费和最终关闭如何重读 seal、guard、relied 与账本，普通读面如何证明看不到可依赖的部分补偿前缀？

**权威路径**：每次 inverse consumption、external settle/reconcile、final close 都必须在相应 authority lock 与 episode lock 内重新读取并验证 guard、relied、target/episode state、seal、inverse ledger prefix、compensation debt；不得沿用上一事务或取锁前快照（OD-Z5-3.3，owner decisions `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:78-80`）。final close 另需 inverse ledger 全部 exact consumed、无 `inverse_failed`、无 unresolved compensation debt、`relied` 清空、episode/seal 状态一致；否则 blocked。空账本也只有先在 authority+episode locks 内完成同一 seal-or-defer scan、guard/debt/relied reread 后才可 close/confirm L-Unload（TB4.8/TB4.10）。

**普通读面设计决策**：W5 spike 采用 **scratch-only SQL ordinary/auditor roles + approved ordinary read projection**（可命名为 `w5_ordinary`/`w5_auditor`/`w5public`）；这些只用于对抗验证，不推断或批准生产 roles/GRANT/RLS。authority/auditor 可见逐逆中间事实；ordinary read face 只能看到 episode `Unloading` 或最终关闭后的 committed view，不能把中间已提交前缀当作可依赖新事实。probe 在 P1/P2（至少两条逆之间）采样 ordinary admission、普通 target read、pin read、teardown_safe read、close attempt。通过条件不是“数据库里不存在中间行”（逐逆 commit 本来会提交前缀），而是“普通读面不能把这些前缀作为可靠普通观察结果返回或用于 admission/close，且 ordinary role 不能绕过 approved projection 直读 base rows”。

**MISS-12/13 binding decision**：W5 需要最小 scratch-only bindings，否则 W5-03 无法执行。未来 implementation 的 proposed unauthorized carrier names/fields 是：`w5_fixture_pinc_rely(consumer_fiber,consumer_episode,key,provider_fiber,provider_episode,pin_id,contract_digest,relied,status)`、`w5_fixture_admission_snapshot(consumer_fiber,consumer_episode,key,provider_fiber,provider_episode,contract_digest,caller_target_equals_committed_view,caller_omega_digest,captured_pin_valid,captured_pin_digest,provider_lifecycle,retire_requested,inverse_intake_sealed,op_class,snapshot_id)`、`w5_fixture_step_checkpoint(step_id,consumer_fiber,consumer_episode,pin_id,state)`、`w5_fixture_lifecycle_progress(fiber,episode,last_consumed_seq,close_state)`。这些只作为 spike fixture carriers，**不是 production schema**；若实现者无法绑定，W5-03 与正对照 progress cell 记 `missing`，不得省略。

### Q4：如何证明失败逆未被自动跳过、重试或伪装成 consumed，并让降级证据与精确逆分开可审计？

**证明形状**：

1. 对每个 `inverse_failed` identity `(fiber,episode,seq)`，断言同 identity 不存在 `consumed`；ledger suffix 未继续；final close blocked。
2. 跨 attempt retry 以同 `(fiber,episode,seq)+input_hash` 锁后读取：已有 `inverse_failed` 只 adopt/block，不重新解释补偿、不新增 effect、不新增 dispatch。
3. `compensated_unknown` 只在 owner-authorized repair/reconcile 语义下作为 degraded terminal；W5 spike **不实现 owner repair/unlock**。为验证审计分离，Lane B 可构造 fixture-controlled degraded audit projection rows，必须标 `evidence_origin=fixture_injected` / `projection_only=true`，不得解除 suffix/close block、不得写 consumed、不得计 exact prefix；runtime path 若证据不足只能继续 blocked（OD-Z5-2.1–2.5 `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:62-70`）。
4. evidence matrix columns：`failed_identity`、`retry_attempt_count`、`new_effect_count=0`、`new_dispatch_count=0`、`degraded_evidence_chain_ref`、`exact_prefix_count`、`degraded_count`、`suffix_blocked`、`close_blocked`。

## 2. A→B→C inventory 与 coverage mapping

| inventory item | authority | effect/version/domain/pin-episode mapping | W5 coverage |
|---|---|---|---|
| abstract original | r2 §5.3 item 5 | effect IDs absent；pin/episode only conceptual | conceptual source only；完整原始 input/coverage **missing** |
| concrete one-generation stale | walkthrough W3 `:121-170` | `K`; old `E1/eB/rB` wants A；new `E2/eC` owns C；observed domain contains K；no pin required for ownership compare | maps to W5-01 one-generation-stale and failure-row matrix |
| three-generation minimum vector | W1 `:197-205` | requires A/B/C ownership generations and both stale depths; exact scratch identities are fixture-derived, not prior-art | maps to W5-01 both depths; two-generation stale has no separate walkthrough instance and must be newly evidenced |
| ownership SQL | walkthrough `:133-161`; contract `SQL-TB4-*` | target key + owner_effect_id + owner_effect_version | covers owner/version compare |
| observed-domain partial mismatch | TB4.11 text requires observed-domain compare, but SQL pseudo only shows owner id/version predicate | authoritative physical encoding absent；W5 uses the scratch canonical digest binding below | W5-02 partial-domain cell covers spike predicate evidence；production/general descriptor encoding remains missing |

未映射的原反例覆盖不做猜测；尤其不得把 N>3、多 key、多 authority、多 episode 组合声称为已覆盖。

**Spike observed-domain binding decision**：为使 W5-02 可执行，future fixture 使用 canonical JSON array of sorted stable target keys 的 UTF-8 bytes，并以 lowercase hex SHA-256 作为 `observed_domain_digest`；multi-key inverse 必须先按 stable key ascending 锁定并比较全部 keys，任一键 missing/mismatch 即 inverse-level ownership failure。该 encoding 只是 scratch operationalization，不是 production descriptor language/schema。

## 3. `RetirementTx` 与 final close 设计

0. Lifecycle-state guard：`RetirementTx`、`CompensationIntentTx` 与 final close 只能在锁后确认 episode 已处于 `Unloading`/closing path 时继续；Active 或仅 retire-requested 但 transition 尚未 committed 的 episode 不得 seal/consume/close，只能写 defer/blocked evidence 或由独立 lifecycle transition 先推进。
1. 首个 `RetirementTx`：lock authority → episode `FOR UPDATE` → scan active acquisition/compensation intents → 无 active 时 write/confirm `inverse_intake_sealed` 并继续首逆；有 active 时写 defer evidence 并 stop。scan 与 episode 排空锁不得分离。
2. 每条逆一个 `RetirementTx`；按 seq-DESC positional prefix resume。gap/out-of-order/duplicate → `CORRUPT_STOP`；存在 `inverse_failed` → `BLOCKED_INVERSE_FAILED`；存在 unresolved compensation debt → `BLOCKED_COMPENSATION_DEBT`（TB4.9/4.10 与 resume pseudocode）。
3. ownership pass + PG-native success：compensation write + consumed marker + lifecycle progress 同一 commit。
4. final close 是独立 `LifecycleTx(L-Unload)`，在 authority+episode locks 内重读 seal/guard/relied/target/episode/ledger/debt；只有 exact prefix complete、无 failure/debt、relied clear 才 close。分段 refinement 的合法性完全依赖 §5 的普通观察隔离（OD-Z5-3.1–3.4）。

## 4. `CompensationSpan` minimal spike slice

**范围**：只覆盖 provider/process/external inverse。PG-native inverse 不创建 span；它走 `RetirementTx` 内 CompensationBoundary。外部动作本身永不在 DB transaction 内（TB1.16/TB1.17，contract `:179`、`:211-213`）。

**事务链与 identity/fence 纪律**：

Span row minimum identity/state fields：`(fiber,episode,seq,execution_id,attempt,idempotency_key,input_hash,fencing_token,status,evidence_ref)`。每个 `CompensationIntentTx`/`CompensationControlTx`/`CompensationSettleTx`/`ReconcileTx` 都必须在 authority/episode/inverse/intent locks 内重新验证：episode 已在 `Unloading`/closing path、seal 状态、inverse `(fiber,episode,seq)` 仍 pending、`input_hash`/descriptor digest 相同、`fencing_token` 仍是当前 fence。只有当前 fence 可写 dispatch/receipt/settle；stale fence、identity mismatch 或 inverse 已非 pending 时 reject/block，不写 control transition。

1. `CompensationIntentTx`：lock authority → episode `FOR UPDATE`；先执行与首个 `RetirementTx` 相同的 seal-or-defer scan。若尚未 `inverse_intake_sealed` 且仍有 committed active acquisition/compensation intent，写 defer evidence 并 stop；若无 active intent，write/confirm seal 后才继续。随后 lock inverse row，再按 stable key ascending lock PG-decidable ownership target rows，验证 inverse pending identity/fence/input_hash 与 ownership，commit PLANNED intent。重复/重试创建时按完整 inverse identity 查询既有 intent：same `(execution_id,attempt,idempotency_key,input_hash,fencing_token)` 只 adopt/report existing intent、不写 duplicate；same inverse key but mismatched input hash/digest or stale fence rejects/blocks；已有 active PLANNED/CLAIMED/DISPATCHED row 时不得并发写第二个 PLANNED。W5 spike 不在 failure/unknown 后自动创建新 attempt；owner repair/new-attempt policy remains out of scope。
2. `CompensationControlTx` PLANNED→CLAIMED：independent short control tx；lock original intent identity and inverse/episode locks，重验 inverse pending、same input_hash、current fence；合格才 commit CLAIMED，无外部 IO。
3. `CompensationControlTx` CLAIMED→DISPATCHED：independent short control tx；lock original intent identity and inverse/episode locks，重验 inverse pending、same input_hash、current fence；合格才写 outbound digest/control receipt 并 commit DISPATCHED。**必须在实际 fake executor invocation 前 commit**；它只证明越过 dispatch boundary，不证明对端收到或执行。
4. 外部执行：W5 只用 deterministic in-process fake executor/stub，无网络、无真实 provider；stub-side send/invocation counter 是证据的一部分，且 stub 只能在 committed DISPATCHED row 存在后发送。外部动作不得被数据库事务包裹。
5. `CompensationSettleTx`：在 authority/episode/inverse/intent locks 内复核 ownership、identity/input_hash/fence。success evidence 合格才原子写 peer evidence/local projection/consumed/progress。explicit failure 写 `compensation_failed` fact、inverse remains pending/blocked、no consumed；unknown 写 compensation/unknown debt。failure/unknown 均阻塞 suffix/close，且不得自动 retry/skip/degrade（OD-Z5-8.1–8.4 `v26/contracts/transaction-boundary-v1-owner-decisions-2026-12-05.md:122-128`）。
6. `ReconcileTx`：只按原 inverse/execution/attempt/idempotency/fence identity reconcile original；若 original settle evidence committed 则 adopt prior settlement，否则保持 debt/unknown；never new dispatch、never consume next inverse。

**Fake executor receipt schema（spike-local synthetic evidence）**：每个 deterministic receipt 必须绑定 inverse identity `(fiber,episode,seq)`、完整 execution identity `(execution_id,attempt,idempotency_key,input_hash,fencing_token)`、canonical condition digest（PG-decidable ownership snapshot descriptor + external condition id）、scripted outcome（`conditional_success` / `conditional_rejected` / `explicit_failure` / `unknown` / `stale_fence_rejected`）、monotonic fake invocation index、no-new-effect log position、`evidence_origin=fake_executor_spike`。`conditional_success` 才可进入 success settle；`conditional_rejected`/`stale_fence_rejected`/`explicit_failure` 不得写 consumed；`unknown` 表示无可采信终态 receipt。该 receipt 只证明 W5 control logic 能检查“证据必须绑定身份与条件”的形状，**不**证明真实对端条件执行。

**Crash windows / probes**：(a) DISPATCHED commit 前 crash：无授权发送，也没有外部效果；恢复只能重验并继续同一 control attempt；若重验失败则 blocked，不得删除或改写历史 intent row、不得自动新建 attempt；(b) DISPATCHED commit 后 receipt 前 crash：只能 reconcile original，不得二次 dispatch；(c) settle commit 成功但应答丢失：同 identity/input_hash adopt prior settlement，不重派、不消费下一逆（`v26/contracts/transaction-boundary-v1-walkthrough.md:95-97`）。

**zero-new-dispatch / zero-new-effect**：每个 unknown/failed case 必须记录 `send_counter_delta=0`、无新 `(execution_id,attempt)`、target value 不变、next seq 未 consumed、无新 target/external effect。`zero_new_effect` 的语义是**没有新的外部或目标效果**，不是禁止持久化审计/control facts。允许的 committed delta 白名单只有 `compensation_failed`/unknown debt receipt、`ReconcileTx` receipt；若 reconcile 找到 original settle evidence 已 committed，则允许作为 original settlement adoption 写 local projection+consumed+progress，但必须单列 `adopted_original_settlement=true`，不得计作 new effect。禁止新 DISPATCHED row、新 control transition、新外部 invocation、新 target effect、跳过 suffix 或 close progress。fixture/stub counter 只证明 spike harness 行为，不证明真实外部系统。

## 5. Ordinary-vs-authority observation isolation adversarial design

### 5.1 Physical binding, admission snapshot and drain coordinates

- authority reader/auditor：read-only，可见 ledger、compensation debt、逐逆中间态与 diagnostics；用于恢复/审计，不得作为 runtime write authority。
- ordinary reader：只能经 scratch-only approved ordinary read projection（`w5public`/`w5_ordinary`）观察 `Unloading` 或 final-close outcome；不得接收“部分补偿前缀已可靠生效”的普通事实。scratch roles 只用于对抗验证，不推断生产 roles/GRANT/RLS。
- root/new-step admission：库内稳态根步先对 consumer/retiring `Episode` 取 transaction-scoped `FOR SHARE`，然后用单条 statement-level snapshot（或必要时 REPEATABLE READ）读取 caller target equality/ω、pin digest/validity、provider lifecycle、retire-requested/sealed、contract digest、op_class；不得拆成多个独立普通快照。committed retire request 或 target flip 已发生但 lifecycle transition 尚未 commit 的 root/new-step gap fail closed；Unloading/closed/absent 拒绝 ordinary non-teardown admission。
- in-flight drain probe：holder connection 在 episode `E` 根步边界取得 `Episode(E) FOR SHARE` 并保持；lifecycle transition/seal connection 在 authority 后尝试同一 `Episode(E) FOR UPDATE`，必须等待。holder COMMIT 时 already-admitted inverse/effect rows 随其事务原子落地，post-drain seal scan 必须包含它们；holder ROLLBACK 时不得留下这些 rows。证据必须记录 holder/_waiter session/backend coordinates、lock mode、wait edge、release outcome、seal scan rows。
- nested-lazy boundary：嵌套 provider 首次使用若纳入实现，只能在 already-admitted parent step 内沿 captured pin/digest lazy admission，不重解析 latest、不重判 caller target/ω；provider Active 的 retire-requested gap 可按父步惯性继续，Unloading/closed/absent 必须拒绝。该 boundary 是 TB5.4 reference requirement；若 spike 不实现 nested surrogate，必须显式标记 reference/not-applicable 或 missing，不得用它放宽 root/new-step rejection。
- seal 后任何 ordinary/teardown_safe/read-side operation 不得追加新的 forward inverse/effect。

### 5.2 Ordinary probe expected results

| probe | during P1/P2 partial inverse prefix expected ordinary result | forbidden signal |
|---|---|---|
| approved episode/status projection | allowed；只返回 `Unloading` 或 final-close-compatible public outcome | inverse seq/position/status/count、frontier、debt diagnostic、target partial value、receipt chain |
| ordinary non-teardown target read/admission | reject `provider_retiring`/`provider_unavailable`/drift class as applicable；不返回 current target value | 把部分回收后的 target 当作新 stable generation |
| ordinary pin read through approved face | 只允许 captured-pin validity/existence 这类 pin-scoped fact；若无 approved pin operation则 reject | provider inverse ledger/progress/partial prefix metadata |
| valid teardown_safe read along captured pin | allowed；沿 captured pin 返回 pinned pre-retirement committed-view-scoped result，不检查 target equality | current partially compensated base row、post-seal new forward inverse/effect |
| invalid/absent-pin teardown_safe | reject | fallback 到 latest/current target read |
| direct base-table SELECT as `w5_ordinary` | permission denied | ledger/target/progress/receipt/compensation base rows |
| close attempt with active relied/failure/debt/pending inverse | blocked receipt | final close outcome |

Authority positive control：authority/auditor probe 能在 P1/P2 精确读到 consumed prefix、pending suffix、progress、failure/debt，证明隔离不是因为事实不存在。

### 5.3 Inference and reliance adversary

每次 inverse commit 后采样 ordinary approved projection；连续样本不得暴露 consumed count、next seq、frontier、debt diagnostic 或足以重建 partial prefix 的单调字段。Lane C 必须执行 reliance probe：若普通读面信息足以作为下游决策输入或构造 partial-prefix dependency，结果 `fail`；若信息不足，记录 `cannot_rely`。**observed violation = fail**；只有探针因物理绑定缺失无法构造时才 `missing`。不得把泄露改名成 missing 通关（OD-Z5-3.2）。

## 6. Handoff §14 consumer rules

- `effect_version`：evidence-derived manifest augmentation，不是 handoff 原字段；只能用 manifest exact join mapping。commit rows seq `3/2/1` 与 rollback rows seq `2/1` derived values 全 `"1"`；来源是 independent post-commit inverse ledger projection。
- `prefix_points`：evidence-derived projection；COMMIT `(0→1/3),(1→2/2),(2→3/1)`，ROLLBACK `(0→1/2),(1→2/1)`。首个 `k=0` 直接 observed；后续是 roster ordering projection，不是额外执行序列。
- `fixture_id`：`missing/unadjudicated`；runtime rosters `fixture_ids=[]` 是事实，不得赋 catalog id，也不得说 absence 已裁决为正确语义。
- `corrupt_variants`：`missing/unadjudicated`；`w4-inv-*` 可作为独立 corruption evidence 引用，不得归因/填充到 sealed append roster rows。
- `position` 与 `lock_tier_evidence` shape differences 均 `missing-unadjudicated`：携带 observed value verbatim，不 coercion、不 normalization、不把 actual decimal-string/object shape 翻译成 §14 example numeric/enum-string。

## 7. W4-MISS disposition matrix

`emitted` 表示 final-run emitted 9；registry-only 表示未 emitted 但仍在 18 registry。W4 pass 永远不能单独关闭任一行。

| ID | emitted | W5 disposition | required new evidence | cannot cite W4 pass because | fail-closed behavior |
|---|---|---|---|---|---|
| W4-MISS-01 production physical schema | no | 保持 production/formal gap | 无；W5 spike schema stays scratch-only | W4/W5 spike schema 都不是 production schema/migration | spike schema 被晋升或当 production schema → fail/stop |
| W4-MISS-02 production roles/GRANT/RLS | no | owner/formal gap | 无；scratch roles/read face only | scratch roles 不能建立 production `CordisTxOwner`/GRANT/RLS/authorization carrier | 越权 production auth claim → fail；需要 owner carrier → stop |
| W4-MISS-03 authority multi-scope | no | formal gap | singleton `w5-spike-cordis` scope evidence only | singleton scope 不能外推 multi-scope/domain semantics | multi-scope需求或 claim → missing/formal，不外推 |
| W4-MISS-04 row-lock general visibility | yes | 保持方法债务 | 如需只使用 controlled waiting-edge evidence | W4 只证 controlled edge，不证 PostgreSQL general holder/mode introspection | 无法归因等待边则相关 concurrency cell missing |
| W4-MISS-05 PL/pgSQL subboundary equivalence | no | 保持 missing unless dependency | 仅验证 W5 ordinary inverse error 的特定 rollback shape | W4 只测 lock-retention case，不证 general exception/subboundary equivalence | boundary shape 不成立则核心 cell fail；一般化 claim missing |
| W4-MISS-06 compensated_unknown degraded terminal | yes | **部分验证** | no skip/retry/fake consumed、degraded separate audit、exact prefix excludes unknown | W4 只证证据不足时阻塞，未证 owner-authorized safe settlement/degraded terminal | 自动解锁/伪装 consumed → fail；正向 repair/unlock → owner/formal |
| W4-MISS-07 isolated_lost_intent | no | owner/formal escalation | 无；W5不实现 seal解阻或 late-settle fence | W4 未实现 owner authorization/late-settle fence | 场景出现无法结算 intent → defer/blocked/escalate，不核销 |
| W4-MISS-08 external CompensationSpan | yes | **直接验证最小 spike control/evidence slice** | intent/control/dispatch/settle/reconcile + fake executor + zero-new-dispatch/effect | W4只有 PLANNED/intake subset，不覆盖完整 control/settle/reconcile chain；W5 fake slice也不覆盖真实 peer conditional execution或 complete acquisition-intent lifecycle | 需要真实外部执行 → stop；fake receipt 不得冒充真实对端证据；真实 settlement/lifecycle 仍 missing |
| W4-MISS-09 complete RetirementTx/A→B→C/final close | yes | **直接验证核心目标** | W5-01/02/03 + final close gate evidence | W4只证 inverse primitive/minimal transition，未证完整退役/final close | 任一核心 stale inverse未拦截或 close提前 → fail/red |
| W4-MISS-10 production observation isolation | yes | **部分验证** | lane C ordinary/auditor adversarial evidence | W4只证 spike status-view projection，不证 production all-reader/component isolation | ordinary可依赖 partial prefix → fail；物理不可实现则 required missing/red |
| W4-MISS-11 retention/GC | no | owner/formal gap | 无；no cleanup/no window外推断 | W4/W5都不实现 retention/archive/tombstone/GC | 需要清理或窗口外推断 → stop/owner |
| W4-MISS-12 StepCheckpoint/AdmissionState/PinC/CAD lease | no | **最小绑定决策已做：scratch-only required** | PinC/AdmissionState/progress minimal carriers；Lane B implements fixture rows under Lane C probe contract, Lane A exposes only required read/control surface | W4未绑定 StepCheckpoint/AdmissionState/PinC/CAD control plane；W5也不实现 CAD lease/release/publish | 最小绑定无法实现 → W5-03 affected cells missing/red；StepCheckpoint full/CAD release/publish remain formal missing |
| W4-MISS-13 lifecycle inverse/effect/progress + PinC/relied guard | no | **部分验证** | positive control progress same commit + relied close guard | W4 surrogate 不是 complete lifecycle inverse/effect/progress shape | guard不足则 close cells missing/red；完整 lifecycle shape remains missing |
| W4-MISS-14 multi fiber/episode/authority | no | 保持 missing/formal | singleton authority scope；controlled episodes only | W4/W5 singleton evidence不能外推 multi fiber/episode/authority matrix | 需要 multi-scope matrix → missing/formal |
| W4-MISS-15 effect_target partial recovery visibility | yes | **直接验证核心项** | ordinary read-face reliance probes at P1/P2 after inverse commits | W4只 episode_status projection，未证 effect_target partial recovery exposure | ordinary可见/可依赖部分恢复 → fail，不改名通关 |
| W4-MISS-16 cross-attempt retry/settle-unknown/reconcile identity | yes | **部分验证最小 identity/reconcile slice** | persisted execution identity、control-transition fence revalidation、duplicate adopt/conflict、reconcile_original、zero redispatch、debt blocks | W4只单 inverse单 PLANNED subset，不证 cross-attempt identity chain；owner repair/new-attempt policy仍不在 W5 | auto retry/new dispatch → fail；positive owner repair/new attempt → owner/formal |
| W4-MISS-17 append direct overlap | yes | 保持 direct-overlap missing | 只引用 adjudicated drain-chain label；不新增 literal overlap claim | W4 pass只代表 adjudicated drain-chain，不是 literal successful-holder × seal-scanner proof | 若要求 literal overlap → owner/Oracle先裁决；否则 cell不实施/保持 missing |
| W4-MISS-18 intent direct overlap | yes | 保持 direct-overlap missing | fixture-injected rows只作 scan-matrix facts | 同 17；fixture rows不是 runtime lifecycle writes | 同 17；把 fixture row 当 runtime fact → fail/red |

## 8. Lane split、path ownership 与 execution index

以下路径全部是 **proposed, unauthorized**；本计划不创建它们。现有 `v26/w5/check_startup_conditions.py` 是 pre-implementation startup validator，不是 W5 gate；未来 implementation authorization 后不得把它当长期 gate，也无需在本计划修改它。

| WI | Goal | Done when | Key files (future) | Dependencies | Size |
|---|---|---|---|---|---|
| WI-0 freeze/preflight | coordinator revalidates W4 run/hash/manifest、authorization flags、reading set and forbidden dependencies before any implementation lane starts | exact pin validation recorded; mismatch/stale authorization stops before code or SQL | `v26/w5/input-manifest.json`; future preflight note/evidence input only | separate implementation authorization | S |
| WI-A retirement transactions | implement spike SQL/control entrypoints for `RetirementTx`、final close、admission/read-face、`CompensationSpan` control/settle/reconcile | transaction semantics ready for W5-01/02 and external-control chain in scratch DB | `v26/w5/sql/**`; `v26/w5/lane_a/**` | separate implementation authorization; scratch DB | L |
| WI-B A→B→C fixtures and adversarial scenarios | implement generation/mismatch fixtures、fake executor scripts、in-flight/reader race drivers、compensation crash-window inputs | W5-01/02 vectors and compensation crash windows executable without changing SQL semantics | `v26/w5/fixtures/**`; `v26/w5/lane_b/**` | WI-A stable entrypoint/interface contract | L |
| WI-C observation isolation, comparator and gate | implement W5-03 probes、ordinary/auditor read-face adversary、independent comparator、evidence matrix、authoritative gate candidate | ordinary reliance impossible or gate red/missing honestly; one gate command emits pinned evidence/summary | `v26/w5/lane_c/**`; `v26/w5/run_checks.py`; `v26/w5/evidence/` | scratch-only bindings from Q3; WI-A/B fixtures | L |
| WI-G closeout/coordinator | README、conformance matrix、deviation ledger、machine handoff hash/pin closeout | green-only closeout artifacts complete and hash-aligned | `v26/w5/README.md`; `docs/reviews/v26-w5-*`; `v26/w5/handoff/` | WI-A/B/C complete; full gate result | M |

Lane ownership follows the frozen schedule: **A = 退役事务**，owns W5-01/W5-02 transaction semantics/core MISS-09 plus the SQL/control part of MISS-08/16；**B = A→B→C 反例夹具**，owns fixtures、fake executor scripts、concurrency schedules、crash-window inputs and fixture-origin labels for MISS-08/16；**C = 观察隔离**，owns W5-03、MISS-10/12/13/15、ordinary/auditor probes、independent comparator、evidence schema and gate。Coordinator owns handoff fidelity, matrix accounting, direct-overlap provenance, README/conformance/deviation closeout. Lane A must not edit harness/comparator; Lane B must not edit SQL semantics or comparator; Lane C must not edit SQL/fixture/concurrency drivers. Cross-lane changes require coordinator review and deviation-ledger recording.

## 9. Narrow tests、gate 与 evidence schema

未来唯一 authoritative gate candidate（当前不运行）：`uv run --frozen python v26/w5/run_checks.py`。

### 9.1 Authoritative gate-cell inventory

`required` cells must pass for green；`reference` cells record contract boundaries but are not gate-required unless implementation chooses to bind the relevant surrogate。每个 cell 都必须有 input schedule、expected outcome、evidence keys、boundary_text 与 provenance label。

| cell | input / schedule | required outcome and minimum evidence keys | class |
|---|---|---|---|
| `W5-01a-two-generation-stale` | commit epA/epB/epC generations；seal/retire epA；attempt `rA` while owner is epC | owner/version/domain mismatch after locks；no compensation boundary；`inverse_failed` commits；C intact；suffix/close blocked。keys `case_depth,lock_order,owner_compare,boundary_opened,failure_row,c_digest,suffix_blocked,close_blocked` | required |
| `W5-01b-one-generation-stale` | same generations；seal/retire epB；attempt `rB` while owner is epC | same required shape with independent one-generation classification | required |
| `W5-01c-positive-current-owner` | independent fixture；retire epC current owner | `rC` reverts only epC contribution to B；compensation+consumed+progress same commit；unrelated/newer rows unchanged。keys `target_diff_whitelist,atomic_triple,progress_receipt` | required |
| `W5-02a-missing-target` | observed domain contains absent stable key | ownership failure；no `absent_ok`；no boundary/target write。keys `missing_target_key,before_after_projection,failure_kind` | required |
| `W5-02b-same-id-different-version` | owner id matches but owner version differs | `inverse_failed`；no boundary。keys `expected_owner,actual_owner,version_compare` | required |
| `W5-02c-partial-domain-mismatch` | multi-key inverse；one key matches and another missing/mismatched | all keys locked ascending before interpretation；one inverse-level failure；zero partial compensation。keys `target_key_order,per_key_compare,all_or_nothing_digest` | required |
| `W5-02d-positive-exact-reclaim` | all target ownership/version/domain match | only own contribution reverted；atomic triple same commit。keys `exact_write_set,atomic_triple,xid_order` | required |
| `W5-02e-ordinary-inverse-error` | ownership passes；interpreter performs partial write then ordinary error | compensation boundary rollback；outer failure+diagnostic+no-advance progress commit；no half compensation。keys `boundary_opened,boundary_rolled_back,outer_failure_commit,target_digest_before_after` | required |
| `W5-02f-outer-abort-control` | controlled cancel/FATAL/outer error after ownership pass | whole tx aborts；inverse remains pending；no invented failure/progress/compensation。keys `backend_error_class,post_abort_projection,zero_residue` | required |
| `W5-02g-consumed-retry-adopt` | after positive success retry same `(fiber,episode,seq)+input_hash` | adopt prior settlement；interpreter invocation delta 0；no duplicate effect/consumed/progress。keys `retry_count,interpreter_invocation_delta,write_delta` | required |
| `W5-02h-identity-mismatch-rejected` | same inverse key with different input hash/descriptor digest | reject/block；no execution；old request not applied to next inverse。keys `identity_compare,rejection,zero_write_delta` | required |
| `W5-02i-failed-resume-no-auto-retry` | after `inverse_failed`, repeatedly resume same identity | blocked/adopt failure；interpreter delta 0；suffix not consumed；close blocked。keys `retry_attempt_count,interpreter_invocation_delta,suffix_blocked,close_blocked` | required |
| `W5-02j-corrupt-stop-regression` | deterministic positional gap/out-of-order/duplicate consumption constructs | `CORRUPT_STOP`；no auto fill/skip/reorder。keys `construct_id,provenance,selector_output,ledger_snapshot` | required |
| `W5-02k-first-seal-scan-defer-and-seal` | first RetirementTx with active intent variant and clean variant | active intent variant writes defer and consumes nothing；clean variant seals then may consume first inverse。keys `episode_state_guard,scan_rows,defer_receipt,seal_write` | required |
| `W5-CS-01-intent-seal-defer` | first CompensationIntentTx in active-intent and clean variants；also Active/not-yet-Unloading lifecycle guard variant | same seal-or-defer scan；non-Unloading episode cannot create span；clean variant can write PLANNED。keys `episode_state_guard,seal_scan,defer_or_planned` | required |
| `W5-CS-02-planned-duplicate-adopt-conflict` | duplicate PLANNED creation with same full identity；paired mismatched input_hash/stale fence variant | same full identity adopts existing row without duplicate；mismatch/stale fence rejects/blocks。keys `execution_identity,adopt_or_conflict,intent_row_count` | required |
| `W5-CS-03-control-fence-revalidation` | PLANNED→CLAIMED→DISPATCHED with valid current fence；paired stale fence/input_hash mutation probe | each control tx revalidates inverse pending/input_hash/current fence；invalid variant writes no transition。keys `control_tx_boundaries,fence_validation,transition_count` | required |
| `W5-CS-04-success-settle-atomic` | committed DISPATCHED then fake `conditional_success` receipt | receipt schema validates；settle revalidates ownership/identity/fence；peer evidence+local projection+consumed+progress same commit。keys `receipt_schema,condition_digest,settle_revalidation,atomic_triple` | required |
| `W5-CS-05-conditional-rejected-no-consume` | fake `conditional_rejected` or `stale_fence_rejected` receipt | no consumed/target effect；failure/debt/blocked fact as applicable；suffix/close blocked。keys `scripted_outcome,no_consumed,blocked_receipt` | required |
| `W5-CS-06-explicit-failure-zero-new` | fake explicit failure after dispatch | `compensation_failed` persisted；inverse pending/blocked；zero new dispatch/effect；suffix/close blocked。keys `failure_receipt,send_counter_delta,fake_effect_log_delta,debt_block` | required |
| `W5-CS-07-unknown-reconcile-original` | post-dispatch unknown/no reliable receipt then reconcile | unknown debt blocks；reconcile only original identity；no redispatch/new attempt/next consumption。keys `unknown_debt,reconcile_identity,dispatch_count_delta,zero_new_effect` | required |
| `W5-CS-08-settle-response-lost-adopt` | settle commit succeeds but response lost; retry/reconcile same identity | adopt prior settlement；no new dispatch/effect/duplicate consumed。keys `prior_settlement_evidence,adopt_receipt,invocation_delta` | required |
| `W5-CS-09-degraded-audit-separated` | fixture-controlled `compensated_unknown`/degraded audit projection only | exact prefix excludes it；degraded audit chain separate；no consumed/unlock/close。keys `projection_only,evidence_origin,exact_prefix_excluded,degraded_audit_ref,close_blocked` | required |
| `W5-CS-10-pre-dispatch-crash-same-attempt` | crash after PLANNED/CLAIMED but before DISPATCHED commit | no send occurred；resume revalidates and continues the same control attempt；if revalidation fails it blocks without deleting history/creating a new attempt。keys `crash_window,intent_identity,no_send_counter_delta,attempt_count` | required |
| `W5-03a-inflight-share-drain` | consumer/retiring episode root holder `FOR SHARE`; lifecycle/seal `FOR UPDATE` waits; paired COMMIT/ROLLBACK holders | wait edge exact；commit lands inverse/effect rows included in post-drain seal scan；rollback leaves none。keys `lock_holder_coordinates,wait_edge,release_outcome,landed_rows,seal_scan_rows` | required |
| `W5-03b1-retire-requested-root-gap-rejected` | retire request/target-flip committed but lifecycle transition not committed；new root ordinary call | single-snapshot admission fails closed with drift/retiring class；no new forward inverse/effect。keys `snapshot_fields,reject_receipt,zero_write_delta` | required |
| `W5-03b2-unloading-closed-absent-rejected` | ordinary non-teardown admission in Unloading/closed/absent variants | correct rejection class；no new forward inverse/effect。keys `provider_state,rejection_class,zero_write_delta` | required |
| `W5-03b3-nested-lazy-inertia-boundary` | optional nested first-use surrogate in Active retire-requested gap and Unloading paired variants | if implemented, Active gap may continue only under captured pin/digest；Unloading/closed/absent rejects。keys `captured_pin_digest,provider_state,admission_decision` | reference |
| `W5-03c-teardown-safe-along-pin` | valid captured pin; target may have flipped; teardown_safe read during retirement | follows pin/committed-view scoped result；does not check target equality；does not append post-seal forward inverse。keys `pin_id,contract_digest,op_class,result_scope,no_forward_append` | required |
| `W5-03d-close-blocked-by-relied` | active relied consumer exists; final close attempted | independent close rereads relied under locks and blocks。keys `relied_projection,close_blocked_receipt` | required |
| `W5-03e-close-after-relied-clear` | relied clear; exact consumed ledger; no failure/debt | independent final `LifecycleTx(L-Unload)` closes exactly once。keys `final_close_tx,reread_digest,final_outcome` | required |
| `W5-03f-ordinary-prefix-adversary` | after every inverse commit, sample approved projection and run direct/indirect/reliance probes | ordinary cannot infer/rely on partial prefix；base probes denied；auditor control exact。keys `ordinary_samples,denied_sqlstates,can_infer,can_rely,auditor_digest` | required |
| `W5-03g-close-blocked-by-failure-or-debt` | final close attempted with pending inverse,inverse_failed,compensation_failed/unknown debt variants | each variant blocks close；no final outcome。keys `blocking_position,debt_kind,close_blocked` | required |
| `W5-03h-empty-ledger-close-seal-scan` | empty inverse ledger final close with active intent variant and clean variant | active intent defers; clean variant seals/rereads guards then closes。keys `empty_roster,seal_scan,guard_reread,close_decision` | required |

Minimum narrow tests（全部 **non-authoritative**，输出必须含 `NON_AUTHORITATIVE_NARROW_TEST`，不得写 authoritative evidence/handoff 或声明 gate pass）：A≥10（两代/一代 mismatch、missing target、same-id-different-version、partial-domain、ordinary inverse error、positive control、cancel/FATAL、首次 seal-scan/defer、final close success、final close blocked）；B≥5（pre-dispatch crash、post-dispatch unknown、settle-response-lost adopt、stale-fence/control revalidation、degraded audit separation）；C≥5（ordinary new read/request、in-flight step、pin、teardown_safe、close attempt）。

Evidence schema minimum：

```json
{
  "run_id":"w5-...",
  "boundary":"spike_only_not_production",
  "w4_pins":{"run_id":"...","summary_sha256":"...","handoff_sha256":"..."},
  "summary":{"pass":0,"fail":0,"missing":0,"not_applicable":0},
  "errors":{"unexpected":[],"schema":[],"evidence":[],"infrastructure":[]},
  "cells":[{"id":"W5-01a-two-generation-stale","status":"pass|fail|missing|not_applicable","lane":"A","obligation_class":"required|reference","provenance":"runtime|fixture_injected","overlap_semantics":"direct|drain_chain|not_applicable","boundary_text":"string","evidence_ref":{}}],
  "miss_dispositions":[{"id":"W4-MISS-01","emitted":false,"disposition":"...","evidence_ref":null}],
  "compensation_checks":[{"identity":"fiber/episode/seq","send_counter_delta":0,"new_effect_count":0,"zero_new_dispatch":true}]
}
```

`boundary_text` per-case template（不得缩写成 only `spike_only_not_production`；方括号内容必须按 cell 填实）：

> 本证据仅支持【cell id 对应的命题与断言】在【v26 W5 spike schema、PostgreSQL scratch version、命名 scratch roles、固定 fixtures/schedules/fake executor、明确 fault/crash window】下的【pass／fail／not-applicable／missing】判断。证据等级为【闸门级／参考级】，执行状态为【待实测／实际状态】，未覆盖项为【逐项列举／已核对为空】。对应总计划 §6【条目／不适用及理由】。本证据不授权生产实现或启用、Q2 的 C1 实现批准、组合面生产验收、合同升版、范围扩张或停止条件豁免。

Gate hard assertions minimum（全部必须为 true/empty-as-applicable；名称可在实现时固定但语义不得降低）：

- `w4_input_provenance_pin_exact`、`authorized_write_surfaces_closed_in_spike`、`unexplained_committed_rows_empty`；
- `inverse_intake_seal_exact`、`retirement_lock_order_exact`、`abc_stale_inverse_all_blocked`、`new_version_effect_preserved`、`positive_inverse_reclaims_only_own_contribution`、`inverse_success_atomic`；
- `ownership_failure_rows_exact`、`ordinary_inverse_error_boundary_exact`、`outer_abort_zero_residue`、`retirement_retry_identity_exact`、`inverse_failed_not_auto_retried_or_skipped`、`corrupt_stop_regression_exact`；
- `inflight_landed_before_seal_exact`、`ordinary_admission_fail_closed_exact`、`teardown_safe_along_pin_exact`、`post_seal_no_forward_inverse_append_empty`；
- `compensation_control_tx_boundaries_exact`、`compensation_identity_fence_revalidation_exact`、`external_settle_revalidation_exact`、`degraded_evidence_separate_and_not_exact_prefix`、`zero_new_dispatch_after_failure_or_unknown`、`zero_new_effect_after_failure_or_unknown`、`compensation_debt_blocks_suffix_and_close`；
- `close_guard_relied_exact`、`final_close_independent_tx_exact`、`ordinary_readers_cannot_rely_on_partial_prefix`、`authority_auditor_projection_exact`、`post_commit_observer_exact`、`evidence_write_outside_transaction`、`unexpected_missing_empty`。

Green closeout must also emit a **run-scoped immutable** W5→W7 machine handoff at `v26/w5/handoff/<run-id>/w5-to-w7.json`（schema `w5-to-w7-v1` minimum）：`run_id/result/boundary`、W4 input pins、write-surface closure、retirement/inverse/compensation/observation/admission hard-assertion summaries、missing dispositions、forbidden dependencies、direct-overlap labels、evidence/index hashes。Run index records the handoff SHA-256 after the handoff is written；handoff itself does not contain its own hash。不得使用会被 repair/full rerun 覆盖的 singleton handoff path 作为权威 provenance；下游必须消费 run id + handoff hash pin。

Evidence-write discipline：all evidence/handoff files are run-scoped `O_EXCL` new files（files 0600, run dirs 0700），never overwrite red or prior evidence；writers may write files only after registered DB connections are `PQTRANS_IDLE` and broken backends have exited；`index.json` is written last。Evidence files record boundary text and provenance labels but no secrets, provider keys, prompts, or unrelated environment。

Green closeout：`pass_green_spike_only` only if all in-scope W5-01/02/03 core cells、CompensationSpan minimal-slice cells、observation/admission/close cells and Q4/zero-new-dispatch cells pass; all hard assertions above pass; `fail=0`; error channels empty; every MISS row has an explicit disposition; any remaining missing entries are exactly the formal/owner/unadjudicated rows named in this plan. Observed violation is `fail`; unbuildable probe is `missing`; never rename a leak as pass. Green does **not** authorize production implementation/enablement, production schema/roles/scope/RLS, contract upgrade, complete P3, production observation isolation, real external compensation settlement, owner repair/unlock, retention/GC, multi-scope concurrency, or literal direct-overlap closure.

Red/stop conditions：hash mismatch; reading-set conflict; target C changed by stale inverse; missing target not `inverse_failed`; ordinary read reliance observed; close with relied true; unresolved failure/debt skipped; unknown auto-redispatch; fixture rows counted as runtime facts; drain-chain labeled direct overlap; real network/provider use; production schema/roles/RLS claim. At most one repair-rerun, and only if the then-current owner/authorization chain explicitly permits it: repair may fix implementation defect but must not alter expected values, pinned inputs, dispositions, or evidence history; second red stops for owner escalation.

## 10. Risks、tradeoffs、verification、open adjudications

**Tradeoff accepted**：scratch-only SQL ordinary/auditor roles plus approved projection avoid implying production RLS/roles but are weaker than production all-reader/component isolation; therefore MISS-10 remains only partially validated. Scratch-only PinC/AdmissionState bindings make W5 executable but do not close MISS-12/13 production/control-plane gaps.

**Integration debt remains open**：D1–D5（账本/组合面身份、receipt 映射、host import 回调、L3 职责、运行时迁移）均不由 W5 回答或关闭；W4 green spike-only 也不关闭它们（`v26/integration-debt.md` 2026-12-06 addendum）。W5 evidence 不得被引用为 production schema/roles/scope/RLS/enablement、完整 integration seam 或 migration-path proof。

**Verification of this plan**：all mandatory input facts are pinned; direct contract bindings use TB4.8–TB4.15, TB5.4/5.5/5.8/5.9 and OD-Z5-2/3/8; no implementation or gate was run. Future implementation verification must use scratch DB only and preserve evidence provenance labels.

**Owner/Oracle questions kept open only where material**：

1. Default for this plan: the W1 minimum three-generation fixture is sufficient for a **minimum-vector spike gate**, but it cannot claim complete original-counterexample coverage because that inventory remains `missing`. Owner/Oracle input is required only if the gate is expected to make the broader original-inventory claim.
2. If W5 ever needs literal append/intent successful-holder × seal-scanner direct overlap, owner/Oracle must first adjudicate semantics because the retained state machine makes literal overlap unreachable; otherwise MISS-17/18 stay missing and drain-chain remains only drain-chain.
3. OD-Z5-2 / OD-Z5-8 already constrain repair, isolation, unblock and exit semantics, but owner-authorized repair/unlock is outside W5. W5 must not implement it; if close after failure is desired, escalate before implementation rather than inferring permission.

## 11. Workflow fidelity note

RepoPrompt native `context_builder` was attempted first but unavailable in this environment (`claudeCode` route error; `devin` headless approval error; `codexExec` subscription 403). To preserve the Deep Plan intent without asking the user mid-run, this plan used a bounded Oracle plan pass plus an independent adversarial Oracle review against the authoritative input package and walkthrough. The first Oracle draft was **not** merged wholesale; verified critique findings were applied, especially exact W1 questions, MISS matrix, compensation transaction chain, failure-row shapes, fail-closed gate semantics, and handoff unadjudicated shapes. No Oracle export or `prompt-exports/` artifact is a deliverable or evidence input; this plan file is the only Deep Plan deliverable.
