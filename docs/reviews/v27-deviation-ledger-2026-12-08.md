# V27 Deviation Ledger — 2026-12-08

Scope: **N0+N1+N2+N3+N4**. This ledger records the plan-level corrections required by `docs/plans/v27-session-control-runtime-2026-12-08.md` section 0.3, plus implementation deviations/boundaries found while executing N0 through N4.

## Acceptance result

Exact command:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
```

Result: **exit 0**. Final output line:

```text
[passed] v27 N0 session control contracts; cases=246
```

## Section 0.3 frozen corrections

| # | Frozen correction | N0 disposition |
|---|---|---|
| 1 | **session-aware 写命令使用 composite fence。** V24 M2 已证明仅有 `expected_generation` 不足：successor run 的 generation 会重置。因此 V27 公共 `cancel/steer/respond` 必须携带 `(expected_run_id, expected_generation)`；`binding_generation` 只用于游标/审计，不替代 run identity。 | Implemented in frozen `CancelRequest`, `SteerRequest`, and `RespondRequest`; golden/router steer payloads carry both fields. |
| 2 | **`session_steer` 内部必须携带 successor candidates。** V24 `start` 要求 object 形状的 `input/budget`。V27 调用 V24 `session_steer` 前必须确定 `successor_input/successor_budget`，即使当前 run 仍处于 active 分支；二者进入同一 canonical payload，保证 active/terminal 竞态下同 key replay 稳定。 | N0 makes no V24 call, but freezes the requirement in `SteerRequest` and InputRouter steer canonical request vectors. |
| 3 | **core public steer 必须显式携带 successor candidates。** `successor_input/successor_budget` 是 `steer` 的必填 canonical 字段；active 分支不使用它们，但它们仍进入 canonical payload。UI/CLI 或 SDK convenience adapter 可以在调用 core API 前用 deterministic policy 构造这两个字段，构造失败则本地返回 `successor_template_required`；core API 不接受隐式模板、不读取 composition 可变默认值，从而保证 response loss/cold reattach 后同 key 同 payload 仍可 exact replay。 | `SteerRequest` requires both fields. InputRouter may use immutable local policy to construct them before the core request; missing candidates produce `refuse+successor_template_required` in goldens. |
| 4 | **session id deterministic 派生，且不依赖 V27 事先知道 SQL principal UUID。** `session_id = uuid5(NAMESPACE_URL, "pg-agent/v27/session/client/" + client_session_key)`，其中 `client_session_key` 按 transport 收到的 exact Unicode string 参与 UUIDv5 UTF-8 编码，不做 Unicode normalization。session identity 的授权边界仍是 V24 `(principal_id, session_id)`；不同 principal 使用同一 client key 时只会在各自 principal partition 下解析，互不泄露。相同 request key/payload 由 V24 `session_commands` exact replay，异 payload 由 V24 conflict。V27 不另存 client key 权威表。 | Implemented exactly in `derive_session_id`; golden vectors show precomposed/decomposed Unicode are distinct. Fake replay behavior is test-shape only and not a client-key authority table. |
| 5 | **read response 不扩展 disposition 闭集。** 设计冻结 `committed/replay/conflict/stale/invalid/unknown`。`poll/wait` 成功形成权威读信封时使用 `committed`（表示本次读 envelope 完成，不表示写入）；run/binding/epoch/incarnation/window 不匹配使用 `stale`，具体原因只在 `error.code` 中为 `redirected/cursor_stale/cursor_expired`。`redirected` 不是 disposition。 | Implemented in closed sets and cursor envelopes. `redirected` is only an error code/evaluation, never a disposition. |
| 6 | **第一阶段 projection store 仅内存、可丢弃。** N0-N4 不实现本地持久 projection 文件。重启后通过 V24 binding/query/journal debt 重建；若 UI 需要长历史页，只能重新按 QueryPort 可读窗口构建，不能伪造已不可读历史。 | N0 creates no persistent projection store. Fake query data is in-memory test fixture only. |
| 7 | **cold recovery 是 lazy reattach，不做全 session 扫描。** V24 M2 没有 session binding 枚举公共合同；V27 启动后不伪造 active worker。客户端再次 `poll/wait/write` 或 composition root 明确 reattach 时，V27 用 `resolve_session` + DriverPort recovery 重建。若未来要求自主扫描所有 session，必须先扩展 V24 QueryPort 并重新评审。 | N0 implements no recovery worker and no session scan. Recorded as a boundary for N1+. |
| 8 | **endpoint/catalog 是 transient config，不是权威。** 冷恢复缺失时，读路径仍可工作；任何需要外部 dispatch 的操作必须标记 `config_unknown`/recovery debt 并等待 composition root 重新供给，不得用旧猜测 catalog 派发。core `steer` 不依赖 transient successor template。 | N0 only models optional start input shape. No dispatch, catalog authority, or core dependency on transient templates is implemented. |
| 9 | **N4 的 V25/V26 adapter 是 conformance adapter + fixture，不是生产接入承诺。** V26 当前 integration evidence 明确 offline/spike 性质；V25 也不是 session daemon。N4 只验证翻译合同、identity/fence/unknown 矩阵与 negative fixtures；生产物理绑定另立计划。 | Not implemented in N0; explicitly recorded as a non-claim. |
| 10 | **V24 文件 ownership 串行化。** `v24/host/db.py` 与 kernel ports 由 V24 M1/M2 独占修改；V27 N1 只消费，缺能力即 blocked。`v24/ui/control.py` 的底层 RPC 收窄也先归 V24 M1；V27 N2 只能在 M2 后、V24 M3 前做 narrow product composition/cutover 编辑。`v24/session/service.py/driver.py/store.py` 的 compatibility/read-only freeze 归 V24 M3，V27 N2 不编辑。两条里程碑线不得在同一文件上并行未提交修改。 | Honored. N0 modifies no V24 file and adds no V24 integration. |
| 11 | **endpoint/catalog 是 scope resolution 输入，不直接进入 V24 session command canonical payload。** V27 composition 的 `ScopeResolver` 必须把 `(principal, endpoint, catalog)` deterministic 解析为已 provisioning 的 `(scope_id, owner_fiber_id, catalog_digest)`；V24 canonical payload 只含解析后的 scope/owner/input/budget。不同 endpoint alias 若解析到同一 scope/owner/input/budget，exact replay 是语义等价；若解析结果不同，canonical payload 不同从而产生 conflict。N1 fixture 必须预先 provisioning scope/owner，不要求 V27 创建 scope；N2 才能使用 UI composition 的窄 provisioning seam。若该 seam 不存在，N2 blocked，不得让 V27 直接调用 scope/install/fiber SQL。 | N0 does not implement ScopeResolver or V24 command payload construction. The fake command port consumes already-canonical bytes only as a replay-shape fixture; no SQL or provisioning seam exists. |

## Implementation deviations found in N0

None. N0 required no SQL/schema change, no V24 verb semantic change, no persistent client/session binding in V27, no session enumeration, no cross-process dispatch token, and no real provider interrupt/reconcile capability. No section 8.2 hard stop condition was triggered.

## N1 implementation deviations and boundaries

| Item | Disposition |
|---|---|
| V24 exact replay shape | V24 returns the original committed response byte-for-byte; it does not relabel that response as `replay`. N1 derives the public `replay` label only when a committed call leaves the authoritative binding/run fingerprint unchanged. This is presentation over V24 evidence, not a V27 idempotency ledger. |
| Original-identity reconcile | V24's typed DriverPort currently has no `reconcile_original` capability. N1 therefore must not settle/reconstruct late provider evidence itself. `send_uncertain` is never resent; status evidence is queried and missing reconcile support becomes blocked recovery debt. |
| Started-crash lease expiry | N1 proves the live started-without-finished window is isolated without provider resend and retains journal debt. The lease-expiry transition to `blocked_unknown` is V24-owned and already covered by V24 recovery gates; V27 does not use SQL/psycopg to mutate leases. |
| Terminal publication | N1 uses an injected in-process publisher hook only to prove ordered staging and identical-delta retry. Complete liveness/recovery publication remains explicitly excluded until later milestones. |
| Wait wakeups | N1 implements the required initial check, subscribe, immediate second check, bounded wait, and successful timeout envelope. The same-process fake executor is synchronous, so no production asynchronous notifier is claimed. |
| Replay/cache state | Delivery/incarnation/fence/attempt state is transient coordination evidence only. A process restart discards it; V24 bindings, receipts, events, journal debt, and DriverPort recovery remain authoritative. |

No V24 file was modified. No SQL/schema/migration, real provider adapter, UI cutover, V25/V26 adapter, or cross-process driver was added.

## N2 implementation deviations and boundaries

| Item | Disposition |
|---|---|
| Additive owner-thread async seam | N2 adds `prepare_dispatch`/`finish_dispatch` to `v27/runtime/worker.py` and read-only observation forwarding to `v27/adapters/v24_driver.py`, although the plan's key-file sketch emphasized only the provider/UI files. This was necessary to keep V24 DB/journal ownership on the owner thread while executing the captured model call without blocking UI close/steer admission. It does not implement N3 liveness/recovery/publication and does not move authority into V27. |
| Exact-replay input reconstruction | V24 session command canonical payloads include expected generation, which may advance after the first commit. The UI facade stores the admitted generation per request key in disposable UI-local metadata so an exact user retry reconstructs the identical typed request. It does not decide replay/conflict; V24 `session_commands` remains the only receipt/idempotency authority. |
| UI-local metadata | `sessions.json` remains a presentation/reattach mirror for deterministic V27 session ids. It is not a binding/run/receipt/settlement authority. The facade updates rows directly rather than calling the legacy `SessionStore.bind` mutating conversation verb. |
| Legacy migration service | The app still constructs and invokes `SessionService.recover()` for pre-existing legacy metadata because the existing regression gate requires that migration hook. It is then inert for V27 sessions. Legacy random-UUID sessions and deterministic V27 UUIDv5 sessions cannot collide as the same public session identity; no V27 session has two mutating authorities. Full freeze/removal remains V24 M3. |
| CLI evidence store | The manual real CLI composes the same facade and uses the private evidence directory for disposable UI metadata. Public evidence remains redacted; the real CLI is not a new provider acceptance gate and tests use local transports only. |
| Terminal/IO pacing | The facade finishes at most one captured dispatch per owner activation and does not cascade into the next step immediately. This preserves a legal observation/cancel window and prevents owner-thread DB use while external IO may be starting; it is a UI scheduling choice, not a V24 semantic change. |
| `v24/ui/session_app.py` | No edit was needed. The file already depended only on the service-shaped interface; the implementation behind that interface was cut over in `app.py`/`real.py`. |
| Resolver/provisioning | `UiScopeProvisioner` is intentionally narrow and deterministic. It compares the exact catalog object, reuses a persisted scope hint when present, and otherwise performs product provisioning through `AgentRuntime`. V27 never calls scope/install/fiber SQL. Missing/mismatched configuration is `config_unknown`. |

N2 did not edit V24 SQL/schema/load files, `v24/host/db.py`, kernel port implementations, `v24/session/service.py`, `v24/session/driver.py`, `v24/session/store.py`, or V26/W9. No real-provider network gate or V27 smoke was added.

## N2 acceptance result

All four exact V27 acceptance commands exited 0 (`test_contracts.py` cases=246, `test_vertical_slice.py` cases=109, `test_v24_model_provider.py` cases=23, `test_ui_adapter.py` cases=37). Impacted V24 UI gates `test_ui_gate.py`, `test_session_api.py`, `test_session_backend.py`, and `test_real_entry.py` also exited 0.


## N3 implementation deviations and boundaries

| Item | Disposition |
|---|---|
| Process-local delegation identity | The plan requires process-local fail-closed authority and no durable grant ledger. N3 therefore rejects caller-selected grant ids; `DelegationAuthority` generates incarnation-scoped ids itself. This is stricter than a caller-supplied-id API and prevents a revoked identity from being re-created after restart. Explicit owner regrant is still required and allowed, but it is always a new grant identity. |
| Principal authentication | `DelegationAuthority` indexes principal labels supplied by trusted same-process composition. It does not authenticate users, because authentication and persistent authorization are outside N3. Composition must not pass unverified caller-controlled owner labels as authenticated principals. |
| Partial journal append interpretation | During direct review, the first implementation treated explicit partial-tail evidence as uncommitted but recoverable. The frozen wording says corrupt/partial append evidence must fail closed and not silently reset, so this was corrected before acceptance: explicit partial-tail evidence now yields `fail_closed=true` and no recoverable effects. Corrupt tails and inconsistent indexes also fail closed. |
| Publication durability | N3 implements only discardable process-local publication coordination. It deliberately does not add a durable outbox, projection store, event ledger, SQL table, or file-backed authority. Restart rebuild is possible only from QueryPort-shaped authoritative evidence and cannot manufacture unreadable history. |
| EventPublisher terminal coalescing | Event-only pending deltas may coalesce by authoritative sequence. A terminal staged delta cannot be rewritten while pending; retry must be the identical staged delta. This is stricter than generic coalescing because terminal projection shape is part of the barrier contract. |
| Worker/barrier wiring | N3 worker edits are additive optional seams. Existing construction without liveness/publisher/sanitizer arguments keeps prior behavior; plain callable terminal publishers remain supported. The barrier transition is process-serialized, and teardown exceptions/non-complete outcomes become `teardown_uncertain` rather than being inferred complete from an attempt count. No V24 file or SQL surface was edited. |
| Delegation attenuation ownership | Attenuated grants inherit session/run/binding scope from the parent and cannot widen capabilities or extend expiry. Parent revocation cascades to children. The recorded owner remains the root grant owner for fail-closed administration; broader delegated-admin policy is outside N3. |
| Liveness semantics | Liveness evidence is process-local coordination state only. It does not prove provider progress, ownership, or durable fencing. Heartbeats update presence fields only; progress requires non-empty evidence and a monotonic sequence/clock. |
| Oracle review availability | The first Oracle invocation failed with an upstream provider stream error; a retry succeeded. Its findings were fixed before final acceptance: caller-controlled authorization time was removed, post-attempt publication deltas were frozen, teardown exceptions were made fail-closed uncertain, and malformed recognized journal records were rejected. Direct review additionally led to the partial-tail and grant-id corrections above. |

No SQL/schema/migration, durable grant ledger, persistent projection authority, automatic side-effect replay, cross-process driver, compaction/decision implementation, V25/V26 adapter, real-provider gate, or V24-owned file change was added in N3.

## N3 acceptance result

Exact commands run from repository root:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_v24_model_provider.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_ui_adapter.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_runtime_recovery.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_event_publisher.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_delegation.py
```

Results: all exit 0. Final output lines:

```text
[passed] v27 N0 session control contracts; cases=246
[passed] v27 N1 same-process vertical slice; cases=109
[passed] v27 N2 v24 model provider gateway; cases=23
[passed] v27 N2 UI/CLI compatibility adapter; cases=37
[passed] v27 N3 runtime liveness and recovery; cases=121
[passed] v27 N3 event publisher; cases=44
[passed] v27 N3 delegation authority; cases=33
```

Impacted V24 regression gates run with the same env sanitation also exited 0:

```text
[passed] v24 UI gate; steps=10; effects=5; artifacts=2; families=2
[passed] v24 session UI API gate
[passed] v24 session backend adapter
[passed] M5 real entry offline contracts; WI2=workflows/probes/receipts; sockets=0; capacity=measured:128
```


## N4 implementation deviations and boundaries

| Item | Disposition |
|---|---|
| Compaction is scheduling-only | The plan requires bounded post-terminal scheduling and excludes automatic provider-backed compaction. N4 therefore implements a coordination contract that emits deadline/attempt-bounded intents only. It does not compact context, create a V24 effect, mutate projection/events, or choose/call a provider. Execution requires a separate design. |
| Compaction evidence minimality | Active-tool evidence is accepted only through AttemptLifecycleTracker snapshots, minimal DriverPort.observe effect projections, and the existing tri-state debt assessment. Unknown debt or unknown observation pending state blocks scheduling. No V24 grant/tool/readiness query port is assumed. |
| Decision generation authority | Readiness generation is a process/composition-local monotonic counter. It is not durable V24 authority, persistent grant state, or cross-incarnation readiness. Callers cannot set/restore generations. A configuration advance creates a new decision scope even when the payload digest is unchanged. |
| Wrong-generation decision results | A result whose generation differs from the request generation is rejected as stale and is not stored as the canonical result, preventing old evidence from poisoning a new configuration. A result valid for its own older request may be retained only as stale evidence for that old request. |
| Capability typing | `ProviderCapabilities.conformance_only` was added as additive typing with default `false`. It does not alter the public six-verb API/cursor contract or existing adapter behavior. |
| V25 fixture permit | Production LedgerPort wiring is excluded, so permits are fixture-issued transient objects. They remain same-process, non-serializable, single-owner, single-use, boundary-bound, and unrecoverable from serialized data. Permit/fence/identity/boundary mismatch or reuse fails closed before fixture execution. |
| V25 outcome translation | `responded_ok/responded_error` are interpretable outcomes (`responded` does not mean business success) only with valid original-identity receipts. `known_not_sent` requires explicit negative evidence plus a valid negative receipt; otherwise the outcome is `send_uncertain` plus debt. Cleanup pending/unknown remains residual debt. |
| V26 contract scope | The adapter is an offline five-outcome contract/negative-fixture translator only. It does not wire production V26, write receipts, spawn process/wasm executors, import V26 production modules, or act as a cross-process DriverPort. |
| V26 outcome translation | Valid original-identity `succeeded/attempt_failed` receipts are interpretable results. `not_sent` requires both valid receipt and trusted negative evidence. `aborted/unknown` do not prove the external action was not sent and remain uncertainty/debt; unknown is never converted into attempt failure. |
| Public API freeze | N4 did not change six-verb request/response/cursor types. The gate pins the existing `api_cursor_golden.json` SHA-256 and closed disposition/delivery/wake sets. |

No SQL/schema/migration, V24 production file, V27 N0-N3 contract file, W9 production file, V26 production file, durable projection/grant/outbox state, cross-process driver, real-provider gate, or automatic side-effect replay was added in N4.

## N4 acceptance result

Exact commands run from repository root:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_v24_model_provider.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_ui_adapter.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_runtime_recovery.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_event_publisher.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_delegation.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_advanced_contracts.py
```

Results: all exit 0. Final output lines:

```text
[passed] v27 N0 session control contracts; cases=246
[passed] v27 N1 same-process vertical slice; cases=109
[passed] v27 N2 v24 model provider gateway; cases=23
[passed] v27 N2 UI/CLI compatibility adapter; cases=37
[passed] v27 N3 runtime liveness and recovery; cases=121
[passed] v27 N3 event publisher; cases=44
[passed] v27 N3 delegation authority; cases=33
[passed] v27 N4 advanced coordination contracts; cases=156
```

## V24 M4 48-command regression

Exact command run from repository root:

```bash
uv run python v24/ui/run_m4_checks.py --log-dir /tmp/v24-kernel-m4-checks-v27n4-rerun-20261209T031531Z
```

Result: exit 0.

```text
[passed] M4 complete; commands=48; receipt=/private/tmp/v24-kernel-m4-checks-v27n4-rerun-20261209T031531Z/acceptance-receipt.json
```

Receipt facts: `status=complete`, `milestone_acceptance=true`, `expected_checks=48`, `executed_checks=48`, `checks_passed=true`, `source_unchanged=true`, `errors=[]`; receipt SHA-256 `6a7f2f797526157285e8b99fff96ffbe33ddb5a0f0098a2b19c7462c5f1eae28`.

## Boundary notes

- The `cursor_expired` test uses an explicit fake `window_start` solely to reserve the future contract branch. Current V24 append-only event behavior must not artificially manufacture `cursor_expired` in N1.
- Fake Command/Query ports are contract fixtures only. They are not authority and must not evolve into a duplicate idempotency, binding, receipt, run-state, or settlement implementation.
- Error envelopes deliberately expose only stable `code` and `retryable`; they do not carry prompt, content, reasoning, provider key, Authorization value, DSN, message text, or debug details.


---

## N5 implementation deviations and boundaries (2026-12-14)

Historical N0–N4 content above is unchanged. N5 records only additive consequences.

| Item | Disposition |
|---|---|
| ProviderBudget authority | N5 ProviderBudget is advisory only. It does not replace V24 budget, cannot authorize extra work, and does not block a V24 claim by itself. Hard enforcement requires a later joint V24/V27 design. |
| SecretHandle scope | SecretHandle is a reserved opaque reference with no reveal/get/value/key/token surface. N5 implements no broker and does not migrate V24 legacy key ownership. |
| Reconcile path | `gateway.reconcile` remains a reserved adapter capability. N5 runtime continues to use `gateway.status` plus the existing driver reconcile path; no new reconcile authority is added. |
| Object-capability limit | Handle issuance provenance is a same-process reconstruction guard, not a claim of perfect Python object-capability security. |
| Public API freeze | No change to `CONTRACT_VERSION=1`, six verbs, cursor, disposition/error closed sets, or `api_cursor_golden.json` bytes. |
| Historical review integrity | N0–N4 review/matrix/ledger sections are append-only; N5 does not rewrite prior evidence. |
| S-07 static-scan false positive | The first S-07 red stop matched the literal `authorization` inside the catalog secret denylist. The scan was narrowed to real Authorization/Bearer/DSN/provider-key patterns; denylist literals are allowed, real credential patterns remain rejected. |
| S-07 missing-contract fixture | A fixture defined `contract()` and raised `AttributeError`, which is not equivalent to a missing method. It was corrected to omit the method; production behavior was unchanged. |
| S-07 tracker sequence assertion | A stale-sequence negative used `snapshot.sequence + 1`, which is a valid future sequence. It was corrected to use the current sequence; future-sequence positive behavior remains covered. |

N5 acceptance: all V27 standalone gates, M3/V27 joint contract, and four impacted V24 UI gates exited 0. No V24/V29 implementation, SQL/schema/migration, real provider, network socket, or production database was modified or used.


### N5.1 Independent-review repair consequences — 2026-12-14

- The first independent final review returned FAIL for catalog denylist bypass, UI shutdown lifecycle, PC-N37 budget widening, and incomplete PC matrix evidence. The FAIL review is preserved, not rewritten.
- Repairs enforce the catalog denylist again at the final worker admission boundary, integrate UI shutdown with bounded worker close, require recovery budget lineage/narrowing, and add explicit principal/owner-open checks.
- PC-N39 is evidenced with unequal values to show that `RuntimeWorker.reconcile_limit` is the enforceable owner-thread query bound; advisory `status_query_budget` remains metadata, not a hard V24 claim gate.
- Post-repair full regression is green: UI 62, runtime recovery 281, provider contracts 629, all other V27 gates, M3/V27, and four V24 UI gates exit 0.


### N5.2 Re-review repair consequences — 2026-12-14

- The independent re-review FAIL is preserved. Repairs add completed-exception UI close normalization, closed-owner late-finish rejection, and direct PC-N12/N40/N41 evidence.
- `finish_dispatch()` now fails closed before tracker/provider activity when the owner has been closed; this is the authoritative same-process close boundary, not a claim of adapter-level sandboxing.
- Final counts are UI 62, runtime recovery 281, provider contracts 629. All V27 gates, M3/V27, and four V24 UI gates exit 0.


### N5.3 Final-acceptance repair consequences — 2026-12-14

- UI close now records per-flight settlement failure debt and guarantees bounded worker/backend close.
- Optional interrupt/subscribe context validation is enforced for v1 fake-gateway owners; legacy owners retain compatibility behavior.
- PC-N12/N41 use a real successor binding/dispatch; PC-N40 uses direct interrupt/subscribe calls.
- Final counts are UI 62, runtime recovery 281, provider contracts 629. Prior FAIL reviews remain preserved.


### N5.4 Non-blocking final-review consequences — 2026-12-14

- Debt entries preserve overwritten failure snapshots in `failure_history`.
- PC-N22/PC-N40 metadata names the direct runtime recovery gate.
- Final counts are UI 62, runtime recovery 281, provider contracts 629. PASS_WITH_FIXES review remains preserved.
