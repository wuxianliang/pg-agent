# V27 Supabase Design Elevation — N5 Conformance Review

日期：2026-12-14
状态：**N5 implementation PASS for the scoped same-process contract/lifecycle elevation**；不是生产 provider、跨进程 runtime、hard budget 或 secret broker 验收。
计划：`docs/plans/v27-supabase-design-elevation-plan-2026-12-13.md`
设计评审：`docs/reviews/v27-supabase-design-elevation-plan-review-2026-12-13.md`（Final verdict ACCEPT）

## 1. 执行摘要

N5 将 Supabase Wasm FDW 的合同/上下文/生命周期纪律引入 V27，同时拒绝其 FDW 同步执行、事务内 HTTP、自动 retry、secret 直通、全局 guest 实例与内存 cursor 模型。

实现完成：

- `ProviderContract` 显式版本与 capability/lifecycle/secret/budget/conformance 一致性协商；
- `GatewayContext` 与 `DispatchAdmission` 不可变、same-process-only、不含 payload/secret；
- owner thread admission/tracker/claim/finish，IO thread 只做 immutable send；
- cleanup→close→evict、重复 close 幂等、close failure debt、cleanup unknown 阻塞 successor；
- capability audience/kind/expiry/duplicate/reconstruction 校验；
- catalog direct-secret denylist 与 deterministic injected-clock 校验；
- internal rejection 到既有 public `ERROR_CODES` 的冻结映射；
- PC-N01–PC-N42 executable negative matrix。

最终 verdict：**PASS（scoped N5）**。

## 2. 证据边界

- 未修改 `v29/**`、`v24/**`、SQL/schema/migration。
- 未调用真实 provider，未打开 network socket，未连接生产数据库。
- V24 仍为唯一持久权威；V27 不持有 HostDB/psycopg/cursor。
- 所有结论来自当前工作区静态代码、standalone gates、V24 ephemeral fixture 与 M3/V27 joint contract。
- 本 review 不把 N5 结果外推为 production V25/V26 wiring、cross-process runtime 或 secret broker。

## 3. 实施范围

### Provider contract and admission

- `v27/providers/base.py`：frozen value types、digest/validation、handle provenance。
- `v27/providers/gateway.py`：negotiation、legacy shim、`CloseReceipt`、stateless admission、error mapping。
- `v27/runtime/provider_context.py`：pure admission/context factory、catalog denylist、injected clock、advisory budget policy。

### Runtime lifecycle

- `v27/runtime/worker.py`：owner/IO/owner integration、post-claim negative settlement、cleanup/close/evict/shutdown、debt preservation。
- `v27/runtime/recovery.py`：fresh recovery admission、budget widening rejection。
- `v27/ui_adapter.py`：UI principal-aware admission，保持 owner/IO/owner handoff。

### Adapters and tests

- `v27/providers/fake.py`、`v24_model.py`、`v25_executor.py`、`v26_executor.py`：truthful v1 contracts。
- `v27/tests/test_provider_contracts.py`、`test_vertical_slice.py`、`test_ui_adapter.py`、`test_runtime_recovery.py`、`test_advanced_contracts.py`、`test_v24_model_provider.py`。
- `v27/tests/vectors/provider_contract_golden.json`、`provider_gateway_golden.json`。

## 4. 关键设计裁决

1. **不新增第二状态机**：attempt 状态只由 `AttemptLifecycleTracker`，terminal 状态只由 `TerminalCommitBarrier`。
2. **ProviderBudget advisory**：不替代 V24 budget，不二次扣减，不单独阻断 claim；hard enforcement 显式拒绝。
3. **SecretHandle reserved**：无 reveal surface；N5 不实现 broker，V24 legacy key ownership 保留为 residual。
4. **Capability audience = negotiated contract digest**：kind 对照 contract capability surface，不与 `DispatchIdentity.kind` 直接比较。
5. **Expiry 使用显式注入 clock**：factory 不读取真实时钟；handles 存在但无 clock 时 fail closed。
6. **Close 不清债**：cleanup pending/unknown、close failure、unresolved send/reconcile debt 均保留并阻塞 successor。
7. **Public API freeze**：`CONTRACT_VERSION=1`、六动词、cursor、disposition/error closed sets 不变；`api_cursor_golden.json` SHA 不变。
8. **历史文档 append-only**：N0–N4 review 原文不重写，只追加 N5 section。

## 5. 全量回归结果

以下命令均从仓库根运行，provider 环境变量 unset，`UV_NO_ENV_FILE=1`，全部 exit 0：

| Command | Final result |
|---|---|
| `v27/tests/test_contracts.py` | cases=246 |
| `v27/tests/test_vertical_slice.py` | cases=125 |
| `v27/tests/test_v24_model_provider.py` | cases=32 |
| `v27/tests/test_ui_adapter.py` | cases=62 |
| `v27/tests/test_runtime_recovery.py` | cases=281 |
| `v27/tests/test_event_publisher.py` | cases=44 |
| `v27/tests/test_delegation.py` | cases=33 |
| `v27/tests/test_advanced_contracts.py` | cases=202 |
| `v27/tests/test_provider_contracts.py` | cases=629 |
| `v24/kernel/test_m3_v27_contract.py` | PASS |
| `v24/ui/test_ui_gate.py` | PASS |
| `v24/ui/test_session_api.py` | PASS |
| `v24/ui/test_session_backend.py` | PASS |
| `v24/ui/test_real_entry.py` | PASS；sockets=0 |

`api_cursor_golden.json` SHA-256：

```text
739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8
```

## 6. PC-N01–PC-N42 结果

矩阵定义冻结在 `v27/tests/vectors/provider_contract_golden.json`。所有行均有 executable positive/negative evidence；无 unexplained not_run。

| ID | 负例 | 预期 | 结果 | 对应 gate |
|---|---|---|---|---|
| PC-N01 | production 无 contract gateway 未显式 legacy opt-in | legacy_contract_disabled/contract_missing，owner start/send=0 | PASS | provider_contracts, runtime_recovery |
| PC-N02 | contract version 0/2/负值/string/None | contract_version_incompatible，无 owner start | PASS | provider_contracts, runtime_recovery |
| PC-N03 | context/budget schema 不匹配 | 对应 schema incompatible code，无 dispatch | PASS | provider_contracts, runtime_recovery |
| PC-N04 | lifecycle 声明与 capability bit 不一致 | lifecycle_inconsistent，无 owner start | PASS | provider_contracts, runtime_recovery |
| PC-N05 | unknown capability 或未注册 kind | capability_unknown/构造拒绝，零 send | PASS | provider_contracts, runtime_recovery |
| PC-N06 | conformance_only adapter 进 production | conformance_in_production，无 owner start | PASS | provider_contracts, runtime_recovery |
| PC-N07 | hard budget enforcement 无证明 surface | budget_enforcement_overclaim，无 owner start | PASS | provider_contracts, runtime_recovery |
| PC-N08 | contract v1 dispatch 缺 context | context_missing，operation/send=0 | PASS | provider_contracts |
| PC-N09 | identity attempt/effect/run/scope/task/kind/epoch/digest 任一 mismatch | context_identity_mismatch，零 send | PASS | provider_contracts, runtime_recovery |
| PC-N10 | stale incarnation/registration_seq/binding_generation/fence digest | incarnation_mismatch 或 stale rejection，零 send | PASS | provider_contracts, runtime_recovery |
| PC-N11 | attempt sequence 回退/重用/跨 tracker 混用 | attempt_mismatch，零 send | PASS | provider_contracts, runtime_recovery |
| PC-N12 | successor 后旧 owner/context/handle reuse | owner state/stale rejection，零 send | PASS | runtime_recovery, vertical_slice |
| PC-N13 | close 后 send/status/reconcile/interrupt | owner_state_invalid，零 send；composition 不再调用 reserved verbs | PASS | runtime_recovery, vertical_slice |
| PC-N14 | cleanup pending/unknown 后 close 或 successor | residual debt 保留，successor blocked，不得清债 | PASS | runtime_recovery, vertical_slice |
| PC-N15 | budget negative/bool/type confusion/zero wall | construction/admission failure，不调用 operation；advisory 不阻断 V24 step | PASS | provider_contracts, runtime_recovery |
| PC-N16 | max_inflight !=1 或 side_effect_retries !=0 | budget_invalid/构造失败；不重发副作用 | PASS | provider_contracts, runtime_recovery |
| PC-N17 | send 前本地 budget 耗尽且 operation 未调用 | known_not_sent，零 external operation | PASS | runtime_recovery |
| PC-N18 | operation 调用后 timeout/结果不明 | send_uncertain+debt，不写 known_not_sent，不重发 | PASS | runtime_recovery, vertical_slice |
| PC-N19 | capability handle kind/audience/principal/run/effect/attempt/incarnation/expiry 错 | capability_handle_invalid，零 send | PASS | provider_contracts |
| PC-N20 | serialized data 重建 capability/secret handle | handle_not_recoverable，不恢复权限 | PASS | provider_contracts |
| PC-N21 | secret handle reveal/get/value/key/token surface 或明文 | secret_handle_invalid/static failure | PASS | provider_contracts |
| PC-N22 | catalog/context 含 direct-secret key path | catalog_secret_direct/admission failure，零 start/send | PASS | provider_contracts |
| PC-N23 | scripted uncertain 后再次成功 | 仍只一次 send；status/reconcile/debt；无 automatic retry | PASS | advanced_contracts, runtime_recovery, vertical_slice |
| PC-N24 | string error/abort/unknown exception | 不得 known_not_sent；保持 send_uncertain/debt | PASS | advanced_contracts, runtime_recovery |
| PC-N25 | status/reconcile late evidence identity mismatch | uncertainty/debt 保留，不 settle 错 attempt | PASS | advanced_contracts |
| PC-N26 | owner/catalog/config start 后 mutate 改 digest | frozen digest mismatch，拒绝后续 send | PASS | provider_contracts, runtime_recovery |
| PC-N27 | provider owner module/global singleton 跨 incarnation reuse | owner_state_invalid/stale incarnation；静态无 singleton | PASS | provider_contracts, runtime_recovery |
| PC-N28 | conformance translator 声称 production/receipt writer/cross-process driver | static/conformance failure | PASS | advanced_contracts |
| PC-N29 | context/to_mapping/golden 含 prompt/content/reasoning/key/Authorization/DSN | static security failure | PASS | provider_contracts, advanced_contracts, vertical_slice |
| PC-N30 | legacy shim 静默启用而非显式 fixture opt-in | legacy_contract_disabled | PASS | provider_contracts |
| PC-N31 | contract negotiation 失败 | driver.step/claim 未调用，send_count=0 | PASS | runtime_recovery |
| PC-N32 | gateway.send 抛异常 | owner thread 收尾 send_uncertain/debt，不重发 | PASS | runtime_recovery |
| PC-N33 | 同 owner key 重复 start | 返回同一 owner，不创建第二实例 | PASS | runtime_recovery |
| PC-N34 | 重复 close | 幂等成功，不重复 cleanup/evict | PASS | runtime_recovery |
| PC-N35 | close 失败 | 保留 residual/local cleanup debt，不宣称释放 | PASS | runtime_recovery |
| PC-N36 | cleanup pending/unknown 后 close | debt 保留，successor blocked | PASS | runtime_recovery, vertical_slice |
| PC-N37 | 冷恢复 advisory budget 被重置/扩大 | 拒绝 widening；V24 authoritative budget 不二次扣减 | PASS | runtime_recovery, vertical_slice |
| PC-N38 | core/UI/recovery principal 不一致 | admission/authoritative resolution 拒绝，零 send | PASS | runtime_recovery, vertical_slice |
| PC-N39 | status query budget 耗尽 | blocked_unknown/debt，零副作用重发 | PASS | runtime_recovery, vertical_slice |
| PC-N40 | interrupt/subscribe 缺 context 或 binding 错误 | 零 callback/subscription；公共错误码映射有效 | PASS | provider_contracts, vertical_slice |
| PC-N41 | successor 后 owner/tracker/debt/handle 未 evict | 资源生命周期失败；旧引用 stale | PASS | runtime_recovery, vertical_slice |
| PC-N42 | admission 后 contract/catalog 被 mutate | digest mismatch，拒绝后续 send | PASS | provider_contracts, runtime_recovery |

## 7. 兼容性评估

- Public six-verb/cursor contract：未变。
- Existing V27 N0–N4 tests：全部通过，断言未删除或降低。
- V24 M3/V27 joint contract：通过。
- Impacted V24 UI gates：全部通过。
- V25/V26 translators：仍为 `conformance_only`，未伪装生产接入。
- Legacy shim：仅显式 compatibility profile；production 默认拒绝。
- V24 model：truthful `legacy_external`，未声称 secret broker 或 hard budget。

## 8. 偏差与残余风险

| ID | 状态 | 说明 |
|---|---|---|
| N5-DEV-01 | open residual | ProviderBudget 仍是 advisory；hard enforcement 需要 V24/V27 联合预算合同。 |
| N5-DEV-02 | open residual | SecretHandle 仅 reserved opaque reference；未实现 broker，V24 legacy key ownership 未迁移。 |
| N5-DEV-03 | open residual | gateway.reconcile 为 reserved capability；N5 runtime 仍使用 status + driver reconcile 路径。 |
| N5-DEV-04 | open residual | Python object-capability provenance 是 same-process reconstruction guard，不声称完美不可伪造性。 |
| N5-DEV-05 | closed in N5 | S-07 静态扫描曾误报 denylist 字面量；已收窄为真实 Authorization/Bearer/DSN/provider-key 模式。 |
| N5-DEV-06 | closed in N5 | S-07 missing-contract fixture 建模错误；已改为真正缺少 contract 方法。 |
| N5-DEV-07 | closed in N5 | S-07 tracker stale-sequence 断言反向；已改为当前 sequence 作为 stale 输入。 |

## 9. 非承诺

N5 不声称：

- real-provider acceptance；
- production V25/V26 wiring 或 receipt writing；
- cross-process DriverPort 或 handle serialization；
- hard provider budget enforcement；
- secret broker / HTTP / JWT capability；
- FDW/WIT/Wasm runtime；
- SQL/schema/migration 或 V24/V29 实现修改；
- 自动 side-effect retry。

## 10. 最终结论

**V27 N5 scoped implementation PASS。** 合同版本化、typed context、owner/IO/owner lifecycle、cleanup/close/eviction、capability/secret/budget 边界与 PC-N01–PC-N42 均已有可执行证据。生产 provider、hard budget、secret broker 与跨进程执行仍是后续设计。

## 11. Independent review repair addendum — 2026-12-14

The first independent final review returned FAIL for four substantive gaps. The following repairs were applied and the full regression was rerun:

1. **Final catalog denylist boundary** — `RuntimeWorker._validate_admission()` now re-runs `validate_catalog_secret_denylist(catalog)` before claim/start/send. A digest-matching hand-built admission cannot bypass the denylist.
2. **UI shutdown lifecycle** — `V27UiSessionService.close()` now stops IO, finishes already-completed flights on the owner thread, calls `RuntimeWorker.close()` for bounded cleanup/close/debt handling, and only then closes the backend. Shutdown-with-inflight is covered by an executable test.
3. **Recovery budget lineage** — `validate_recovery_admission()` now requires `previous_admission` for budget-bearing recovery, shape-validates the previous admission without recursive lineage, and rejects reset/widened budgets while accepting equal/narrowed budgets.
4. **Principal and closed-owner boundaries** — dispatch paths accept `expected_principal`; core/UI/recovery pass it explicitly. `validate_owner_open()` is checked before worker/UI send, and closed owner keys cannot restart.
5. **PC matrix evidence strengthening** — added executable negatives for manual-admission catalog bypass, principal mismatch, closed-owner verb matrix, owner metadata mutation, shared-gateway singleton isolation, pending/unknown cleanup, and recovery budget widening. PC-N39 now uses unequal values (`reconcile_limit=1`, advisory `status_query_budget=8`) to prove the owner-thread limit is the enforceable bound.

Post-repair full regression: contracts 246, vertical 125, V24 model 32, UI 62, runtime recovery 281, event publisher 44, delegation 33, advanced 202, provider contracts 629; M3/V27 and all four impacted V24 UI gates exit 0. Public cursor golden remains `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`.

The original independent FAIL review remains preserved at `docs/reviews/v27-supabase-design-elevation-final-review-2026-12-14.md`; this addendum records repairs and does not rewrite that review.

## 12. Re-review repair addendum — 2026-12-14

The independent re-review confirmed the catalog denylist and recovery-budget repairs, but found two remaining UI/lifecycle blockers plus partial PC evidence. The following corrections were applied:

1. `RuntimeWorker.result_from_send_exception()` now exists, so UI close can normalize a completed exceptional flight without skipping `worker.close()`/`backend.close()`.
2. `finish_dispatch()` validates that the owner is still open before tracker transitions or `gateway.status/reconcile`; late finish after close fails with `owner_state_invalid` and invokes no provider verb.
3. Added direct post-successor stale owner/context/capability-handle/debt negatives for PC-N12/PC-N41.
4. Added missing-context/wrong-binding optional-verb context negatives for PC-N40, while preserving the truthful boundary that N5 does not wire interrupt/subscribe callbacks.
5. Corrected README and conformance counts to the final post-repair state.

Final post-re-review regression: contracts 246, vertical 125, V24 model 32, UI 62, runtime recovery 281, event publisher 44, delegation 33, advanced 202, provider contracts 629; M3/V27 and all four impacted V24 UI gates exit 0. Public cursor golden remains `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`.

The independent re-review FAIL is preserved at `docs/reviews/v27-supabase-design-elevation-final-rereview-2026-12-14.md`; this addendum records the subsequent repairs and does not rewrite that verdict.

## 13. Final-acceptance repair addendum — 2026-12-14

The final acceptance review found one remaining UI close control-flow bypass and insufficient direct PC-N12/N40/N41 evidence. Repairs:

- UI close now catches `finish_dispatch()`/settlement exceptions per completed flight, records `close_finish_failed` debt through `RuntimeWorker.record_shutdown_debt()`, and still reaches bounded `worker.close()` and `backend.close()`.
- `ProviderGatewayAdmission.validate_optional_verb_context()` validates v1 interrupt/subscribe context; `FakeExecutorGateway` enforces it for v1 owners while preserving legacy-owner compatibility.
- PC-N12/N41 now construct a real successor binding and dispatch, then prove old owner/context/capability-handle reuse is rejected and old owner/tracker state is evicted with the close tombstone preserved.
- PC-N40 now directly calls interrupt/subscribe with missing and wrong-binding context and proves zero negative callbacks plus valid-context positives.

Final counts after these repairs: UI 62, runtime recovery 281, provider contracts 629; all other V27 gates unchanged. The final acceptance FAIL is preserved at `docs/reviews/v27-supabase-design-elevation-final-acceptance-2026-12-14.md`.

## 14. Non-blocking final-review fixes — 2026-12-14

The final pass review returned PASS_WITH_FIXES with no blocking findings. Its three non-blocking items were addressed:

- Owner debt now preserves prior failure reason/cleanup/residual snapshots in `failure_history` before a later cleanup reason overwrites the current entry.
- PC-N22 and PC-N40 golden gate metadata now include `runtime_recovery`, where the direct executable negatives live.
- UI settlement-failure tests now directly assert one provider send, owner close, backend close, retained debt, and settlement-failure audit reason; successor tests directly assert old tracker eviction and zero extra send.

Final counts: UI 62, runtime recovery 281, provider contracts 629. The PASS_WITH_FIXES review is preserved at `docs/reviews/v27-supabase-design-elevation-final-pass-review-2026-12-14.md`.

## 15. Final clean-pass conclusion — 2026-12-14

The final independent clean-pass review returned **PASS** with no blocking or non-blocking findings. It verified the three prior non-blocking fixes, public API/cursor/error freeze, final counts (UI 62 / runtime recovery 281 / provider contracts 629), artifact hashes, and preservation of all historical FAIL/PASS_WITH_FIXES reviews.

Final review: `docs/reviews/v27-supabase-design-elevation-clean-pass-2026-12-14.md`.

V27 N5 is complete for the scoped same-process provider-contract and lifecycle elevation. Production provider wiring, hard budget enforcement, secret broker, and cross-process execution remain explicit non-claims.
