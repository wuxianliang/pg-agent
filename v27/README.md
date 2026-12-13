# V27 Session Control Runtime

## Status

- Date: 2026-12-14
- Milestone: **N5 — Supabase-inspired provider contract elevation**
- Status: **PASS**
- Scope: N0/N1/N2/N3/N4 plus explicit provider contract versioning, typed gateway context, owner/IO/owner lifecycle integration, cleanup/close/eviction closure, capability/secret hardening, and executable PC-N01–PC-N42 contract negatives.

N4 is still not a production cross-process runtime. It does **not** implement V24 M3 legacy import/freeze, durable/authoritative projection or outbox state, cross-process dispatch, persistent delegation grants, production V25/V26 wiring, schema changes, or any V24-owned SQL behavior. Compaction and decision do not call a provider inline. It adds no real-provider network gate.

## Authority boundaries

V27 code in this milestone:

- does not connect to HostDB or hold a psycopg connection/cursor;
- does not import psycopg/HostDB, execute SQL, or write V24 tables/journal;
- does not implement authoritative idempotency, run transitions, persistent session binding, receipt ledgers, or settlement ledgers;
- does not treat projection/cache/wait-loop state as terminal authority;
- does not use a real provider or real network in tests.

The fake ports in `v27/adapters/contracts.py` are executable contract fixtures only. They demonstrate envelope/replay/conflict surface shape for tests; they are not authority and must not be used as a second V24 implementation.

## N0 files

- `v27/session/models.py` — frozen six-verb value types, response envelope, closed sets, canonical JSON digest, deterministic session id.
- `v27/session/api.py` — pure canonical payload and cursor construction/validation/evaluation helpers.
- `v27/session/input_router.py` — pure InputRouter with closed outputs `start/follow_up/steer/waiting_respond/refuse`.
- `v27/adapters/contracts.py` — fake Command/Query port contracts and in-memory fixtures without DB/network surface.
- `v27/tests/test_contracts.py` — standalone N0 gate.
- `v27/tests/vectors/api_cursor_golden.json` — golden vectors for closed sets, canonicalization, session ids, request-key shapes, InputRouter, cursor, timeout, and security constraints.
- `docs/reviews/v27-conformance-matrix-2026-12-08.md` — N0 conformance matrix.
- `docs/reviews/v27-deviation-ledger-2026-12-08.md` — all section 0.3 plan-level corrections and N0 deviations.

## N1 files

- `v27/runtime/incarnation.py` — process-local session incarnation index; stale endpoint/waiter/worker callbacks fail closed.
- `v27/runtime/attempt.py` — monotonic transient attempt lifecycle view; durable attempts/effects remain V24 authority.
- `v27/runtime/start_stop_fence.py` — transient start/stop fence capture and invalidation.
- `v27/runtime/delivery.py` — delivery evidence (`accepted`, `not_dispatched`, `delivery_uncertain`) separated from V24 command receipts.
- `v27/runtime/terminal_barrier.py` — ordered drain/recheck/stage/publish/teardown barrier with identical-delta publication retry and transient teardown dedupe.
- `v27/runtime/worker.py` — same-process `RuntimeWorker` and six-verb `SessionControlAPI` composition.
- `v27/providers/base.py` — transport-neutral provider/executor gateway types and immutable dispatch identity.
- `v27/providers/fake.py` — programmable fake model/executor, fully local and socket-free.
- `v27/adapters/v24_commands.py` — narrow adapter over `HostCommandAdapter`; includes deterministic static scope-resolution fixture input.
- `v27/adapters/v24_queries.py` — narrow adapter over `HostQueryAdapter`/`HostSessionBindingPort`.
- `v27/adapters/v24_driver.py` — narrow adapter over `KernelDriverAdapter`; captured dispatch stays same-process-only.
- `v27/tests/test_vertical_slice.py` and `v27/tests/vectors/vertical_slice_golden.json` — N1 standalone gate and vectors.

## N1 acceptance commands and results

Exact commands run from repository root:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
```

Results: both exit 0. Final output lines:

```text
[passed] v27 N0 session control contracts; cases=246
[passed] v27 N1 same-process vertical slice; cases=109
```

The vertical gate uses the V24 ephemeral pgembed/OID-verified fixture and typed ports. It covers start/poll/wait/cancel/active-steer/respond/terminal-successor, exact replay/conflict, redirected and stale cursors, publication retry with the same staged delta, teardown dedupe, send-uncertain no-resend/blocked debt, prepared/finished/started crash windows, lazy cold reattach, incarnation/fence rejection, DB-idle behavior inherited through the V24 worker boundary, and static SQL/network/secret scans. The fake executor opens no socket and all provider behavior is scripted locally.

## N1 boundary notes

- V27 modifies no V24 file and has no SQL/psycopg/HostDB object. V24 remains authoritative for idempotency, session bindings, run transitions, receipts, journal recovery, and settlement.
- `ScopeResolver` input in N1 is explicit static test composition only; it does not provision scopes or infer catalogs. Missing/alias-mismatched configuration is `config_unknown`.
- `send_uncertain` is never retried as a new effect. Because V24's typed DriverPort currently exposes no original-identity reconcile method, proven/late evidence is retained as blocked recovery debt rather than rewritten or resubmitted by V27.
- The prepared-crash fixture proves no external IO occurred and cold reattach resumes the original claimed effect once. The finished-crash fixture proves the saved outcome is settled with zero additional sends. The started-crash fixture proves live uncertainty is isolated without resend and retains journal debt; lease-expiry transition to `blocked_unknown` remains V24-owned behavior already covered by V24 gates because V27 must not manipulate leases through SQL.
- V24 exact replay returns the original committed response byte-for-byte. N1 labels a write envelope `replay` only when the authoritative binding/run fingerprint is unchanged by a committed call; this is presentation over V24 evidence, not a second idempotency authority.

## N2 files

- `v27/providers/v24_model.py` — truthful V24 model executor gateway. It reports model execution and no-handle cleanup only; interrupt/status/reconcile/subscribe are false or unknown-only. Exceptions and transport uncertainty are preserved as `send_uncertain` plus residual debt, never retried.
- `v27/ui_adapter.py` — UI/CLI compatibility facade over the six verbs. The facade owns only local composition, deterministic successor templates, UI-local metadata mirrors, and same-process async handoff. V24 typed ports remain authoritative for commands, bindings, run transitions, journal recovery, and settlement.
- `v27/tests/test_v24_model_provider.py` — standalone provider truthfulness/uncertainty/static gate.
- `v27/tests/test_ui_adapter.py` and `v27/tests/vectors/ui_adapter_golden.json` — lifecycle, waiting-respond, terminal-successor, six-verb read/write surface, deterministic resolver/config failure, cold reattach, and no-shadow inventory gate.
- `v24/ui/control.py` — narrow product composition seam (`UiScopeProvisioner`/typed-port bundle). Scope/install/fiber mutations remain inside the existing V24 product runtime; V27 never calls those SQL verbs.
- `v24/ui/app.py` and `v24/ui/real.py` — public UI/CLI composition cutover. `v24/ui/session_app.py` needed no edit because it already consumes only the service-shaped facade interface.
- `v27/runtime/worker.py` and `v27/adapters/v24_driver.py` — additive owner-thread prepare/finish and read-only observation seams needed by the same-process async UI handoff; no authority moved into V27.

## N2 acceptance commands and results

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
```

Results: all exit 0. Final output lines:

```text
[passed] v27 N0 session control contracts; cases=246
[passed] v27 N1 same-process vertical slice; cases=109
[passed] v27 N2 v24 model provider gateway; cases=23
[passed] v27 N2 UI/CLI compatibility adapter; cases=37
```

Impacted V24 UI regression gates were also run with the same env sanitation:

```bash
uv run python v24/ui/test_ui_gate.py
uv run python v24/ui/test_session_api.py
uv run python v24/ui/test_session_backend.py
uv run python v24/ui/test_real_entry.py
```

Results: all exit 0. Notable final lines:

```text
[passed] v24 UI gate; steps=10; effects=5; artifacts=2; families=2
[passed] v24 session UI API gate
[passed] v24 session backend adapter
[passed] M5 real entry offline contracts; WI2=workflows/probes/receipts; sockets=0; capacity=measured:128
```

## N3 files

- `v27/runtime/liveness.py` — process-local monotonic liveness monitor. Heartbeats refresh presence only; progress requires evidence and a strictly ordered sequence/clock.
- `v27/runtime/recovery.py` — lazy cold-recovery sanitizer, tri-state debt assessment, minimal journal crash-window classification, and fail-closed partial/corrupt journal evidence handling.
- `v27/runtime/event_publisher.py` — process-local single-writer publication coordinator with authoritative-order coalescing, immutable staged retry, exact replay dedupe, and restart rebuild from QueryPort-shaped evidence only.
- `v27/runtime/delegation.py` — process-local fail-closed grant/revocation authority. Cold recovery is empty; grant identities are generated per incarnation; revocation does not revive permissions.
- `v27/tests/test_runtime_recovery.py` and `v27/tests/vectors/recovery_golden.json` — standalone N3 liveness/recovery gate and vectors.
- `v27/tests/test_event_publisher.py` — standalone N3 publication gate.
- `v27/tests/test_delegation.py` — standalone N3 delegation gate.
- `v27/runtime/worker.py` and `v27/runtime/terminal_barrier.py` — narrow wiring-only integration points; no authority moved into V27.

## N3 acceptance commands and results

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

Impacted V24 UI regression gates were also run with the same env sanitation:

```bash
uv run python v24/ui/test_ui_gate.py
uv run python v24/ui/test_session_api.py
uv run python v24/ui/test_session_backend.py
uv run python v24/ui/test_real_entry.py
```

Results: all exit 0. Final output lines:

```text
[passed] v24 UI gate; steps=10; effects=5; artifacts=2; families=2
[passed] v24 session UI API gate
[passed] v24 session backend adapter
[passed] M5 real entry offline contracts; WI2=workflows/probes/receipts; sockets=0; capacity=measured:128
```

## N3 boundary notes

- Liveness is transient coordination evidence only. It is not a durable owner fence, does not prove provider progress, and is discarded with the process incarnation.
- `pending_work=None` or `recovery_has_more=None` remains unknown debt; only explicit `False` values can clear debt. Missing catalog/configuration is `config_unknown` only after tri-state debt is known.
- Recovery remains lazy reattach for an explicitly known session/scope. N3 performs no session scan, fabricates no active worker, creates no new effect for uncertainty, and never automatically replays side effects.
- Journal evidence classification uses only minimal effect/event indexes. Explicit partial-tail and corrupt-tail evidence fail closed; inconsistent event indexes fail closed. V24 remains the journal authority.
- Publication state is discardable process-local projection state. There is no durable outbox or second event authority. Restart rebuild consumes QueryPort-shaped authoritative event windows and cannot manufacture missing history.
- Terminal publication retries preserve the identical staged delta. Event-only pending batches may coalesce by authoritative sequence, but identical sequence conflicts and regressive/conflicting events fail closed.
- Delegation grants and revocations exist only in memory for one process incarnation. Cold recovery starts empty and never restores permissions; an authenticated owner must explicitly regrant. Grant identities are generated by the authority and include the incarnation, so caller-selected identities cannot revive a revoked grant.
- N3 wiring is additive and optional: existing N1/N2 publisher callables and synchronous worker operation remain supported. No V24 file was edited.


## N4 files

- `v27/runtime/compaction.py` — process-local bounded compaction scheduling contracts. Active-tool evidence is limited to AttemptLifecycleTracker snapshots, minimal DriverPort.observe effect projections, and tri-state journal/debt evidence. The scheduler emits deadline/attempt-bounded intents only and has no provider/executor input.
- `v27/runtime/decision.py` — composition-local monotonic decision configuration generations, exact request replay/conflict shape, cancellation, and readiness classification. Generations are not V24 durable authority; old-generation results cannot satisfy a new configuration.
- `v27/providers/v25_executor.py` — offline V25 boundary/owner/permit/outcome/cleanup/debt conformance translator. Permits are transient single-use objects, cannot be recovered from serialized data, validate owner fence/identity and committed-boundary evidence, and never produce a second external operation.
- `v27/providers/v26_executor.py` — offline V26 five-outcome contract translator. It validates fence, exact identity/input hash, receipt digests, negative evidence, cleanup, and debt without production V26 wiring or receipt writing.
- `v27/providers/base.py` — adds the `conformance_only` capability fact so fixture translators cannot be mistaken for production executor bindings.
- `v27/tests/test_advanced_contracts.py` and `v27/tests/vectors/provider_gateway_golden.json` — N4 standalone gate and vectors, including public API/cursor freeze verification and negative permit/receipt/unknown/fence fixtures.

## N4 acceptance commands and results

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

## N4 boundary notes

- Compaction is a scheduling contract only. It does not compact state, mutate events, create effects, or invoke a provider inline. A terminal run, complete terminal barrier, provably clear debt, completed observation drain, inactive tool set, and successor arbitration are all required before a bounded intent is scheduled.
- Compaction effect evidence is minimally projected to effect identity/kind/status/run/ordinal. Unknown debt or unknown observation pending state blocks scheduling instead of being collapsed to false.
- Decision readiness generation is process/composition-local and monotonic. It is not durable V24 authority, a grant generation, or a cross-incarnation version. Exact same-generation requests replay; same-generation different payloads conflict; a later configuration generation requires a new decision scope. Wrong-generation results are not stored as the canonical result for a new request.
- V25/V26 gateways are conformance translators over scripted offline fixtures. They do not import production V25/V26 modules, open sockets/processes, access SQL/HostDB, write receipts, provide a session daemon, or implement a cross-process DriverPort.
- V25 `responded_ok/responded_error` are both interpretable execution results; `responded` does not mean business success. `known_not_sent` requires explicit negative evidence plus a valid negative receipt. Without that evidence the outcome remains `send_uncertain` plus debt.
- V26 `succeeded/attempt_failed` with valid original-identity receipts are interpretable results; `not_sent` requires both a valid receipt and trusted negative evidence. `aborted/unknown` never prove the external action was not sent and remain uncertainty/debt.
- Public six-verb/cursor contracts are unchanged. The N4 gate pins the N0/N1 cursor golden SHA-256 and closed sets.
- No V24 file, V27 N0-N3 contract file, W9 file, V26 production file, SQL/schema file, or real-provider smoke was edited or added.

## N2 boundary notes

- The UI facade exposes service-shaped `start/poll/wait/cancel/steer/respond`; it does not expose legacy run-level mutating backend methods.
- Endpoint plus catalog deterministically resolve through the V24 product seam to an already provisioned scope/owner. Missing, mismatched, or malformed catalog/endpoint input fails closed as `config_unknown`; V27 does not guess and does not call scope/install/fiber SQL.
- UI-local `sessions.json` rows are disposable presentation/reattach metadata. They are not binding, idempotency, receipt, run-state, or settlement authority.
- The facade records the admitted command generation for a request key so exact user retries can reproduce the same V24 canonical payload after driving generations advance. This is compatibility input reconstruction, not a second receipt ledger.
- External model IO is the captured V24 dispatch only. Owner-thread preparation/completion and external send are separated; while IO is in flight the facade performs no owner-thread database work for that session. Completion does not cascade into another dispatch in the same owner activation, preserving the caller's opportunity to observe/cancel legal states.
- `v24_model` does not claim interrupt/status/reconcile/subscribe. `send_uncertain` becomes unknown/residual debt and is never automatically resent.
- No V24 SQL/schema/load file, `v24/host/db.py`, kernel port implementation, `v24/session/service.py`, `v24/session/driver.py`, `v24/session/store.py`, or V26/W9 file was edited.

## N0 acceptance command and result

Exact command run from repository root:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
```

Result: exit 0. Final output line:

```text
[passed] v27 N0 session control contracts; cases=246
```

The gate includes socket/urllib tripwires, database-import tripwires, static no-DB/no-network import scans, no `pytest`, no real provider access, and security/log-leakage checks for stable error envelopes.

## Frozen N0 contract notes

- Session id derivation is exactly `uuid5(NAMESPACE_URL, "pg-agent/v27/session/client/" + client_session_key)` using the exact Unicode string as UTF-8 input, without Unicode normalization.
- Canonical JSON is UTF-8, sorted object keys, and no insignificant whitespace; digests are SHA-256 over those bytes.
- `cancel/steer/respond` types carry the composite fence `(expected_run_id, expected_generation)`.
- Core `steer` types require explicit `successor_input` and `successor_budget`, including active-run steering.
- Read responses do not extend the disposition closed set; cursor mismatch is `stale` plus `redirected`, `cursor_stale`, or `cursor_expired` in `error.code`.
- `wait` timeout is `ok=true`, `disposition=committed`, `wake={ready:false,reason:none}` with current authoritative snapshot/cursor; timeout is not failure.
- Current V24 append-only events must not manufacture `cursor_expired`; the `window_start` expired branch in N0 is explicitly a future-contract fake vector only.
- Notifications never advance cursors. Only authoritative query evidence can advance `after_event_seq`/`after_revision`.

## N5 — Supabase-inspired provider contract elevation

N5 absorbs the interface discipline of Supabase Wasm FDW—explicit versioned contracts, typed invocation context, staged lifecycle, fresh-instance/teardown thinking, and executable negative matrices—without importing FDW, WIT, Wasm, SQL, synchronous HTTP, automatic retry, or direct secret access into V27.

### N5 files

- `v27/providers/base.py` — frozen `ProviderContract`, advisory `ProviderBudget`, `GatewayContext`, `DispatchAdmission`, narrow `CapabilityHandle`, reserved opaque `SecretHandle`, and pure validation/digest helpers.
- `v27/providers/gateway.py` — stateless provider negotiation/admission, explicit legacy profile shim, `CloseReceipt`, internal-to-public error mapping, and production/conformance guards.
- `v27/runtime/provider_context.py` — pure composition helpers for admission/context construction, catalog direct-secret denylist, deterministic injected-clock handle validation, and advisory budget policy.
- `v27/runtime/worker.py` — owner-thread admission/tracker/claim/finish, IO-thread immutable send, post-claim rejection settlement, cleanup→close→evict, debt-preserving shutdown, and owner-key based lifecycle caching.
- `v27/runtime/recovery.py` — fresh advisory/none recovery admission validation; no serialized context/handle/owner recovery and no budget widening.
- `v27/ui_adapter.py` — principal-aware admission at the UI boundary while preserving owner/IO/owner handoff.
- `v27/providers/{fake,v24_model,v25_executor,v26_executor}.py` — truthful v1 contract declarations; V24 model remains `legacy_external`; V25/V26 remain `conformance_only`.
- `v27/tests/test_provider_contracts.py` and `v27/tests/vectors/provider_contract_golden.json` — frozen types, negotiation, handles, catalog denylist, error mapping, public API freeze, and PC-N01–PC-N42 matrix.
- Existing vertical/UI/recovery/advanced/provider tests — executable integration and lifecycle negatives.

### N5 invariants

- `ProviderContract` version is separate from public `CONTRACT_VERSION=1`; the six-verb API, cursor, disposition and error closed sets are unchanged.
- `GatewayContext` is immutable, same-process-only, non-serializable, and contains identity/digests/budget/handles only—never payload, prompt, messages, provider response, or secret material.
- `DispatchAdmission` is constructed explicitly at SessionControlAPI/UI/recovery boundaries; the worker never guesses principal or catalog.
- `ProviderBudget` is advisory only. It does not replace V24 budget authority, cannot authorize extra work, and cannot block a V24 claim by itself. `hard_budget_enforcement=True` fails closed.
- Attempt state remains solely owned by `AttemptLifecycleTracker`; terminal state solely by `TerminalCommitBarrier`. N5 adds no second mutable lifecycle state machine.
- The IO thread only calls `gateway.send(owner, captured)` with immutable context. Admission, tracker transitions, claim, finish, debt, cleanup, close, and eviction stay on the owner thread.
- Terminal teardown is `cleanup → close → evict`. Close is idempotent, close failure retains debt, cleanup pending/unknown blocks successor, and unresolved debt is never cleared by close/eviction.
- `CapabilityHandle.kind` is closed to `model/tool/process/wasm`; audience binds to the negotiated contract digest, widening is checked against the contract capability surface, and expiry requires an explicitly injected deterministic clock.
- `SecretHandle` is a reserved opaque reference with no reveal/get/value/key/token surface. N5 does not implement a broker and does not migrate the existing V24 model key ownership.
- Internal contract rejections map only to existing public error codes; no new public code or vector ID is introduced.

### N5 acceptance commands and results

Run from repository root with provider environment variables unset and `UV_NO_ENV_FILE=1`:

```bash
uv run python v27/tests/test_contracts.py
uv run python v27/tests/test_vertical_slice.py
uv run python v27/tests/test_v24_model_provider.py
uv run python v27/tests/test_ui_adapter.py
uv run python v27/tests/test_runtime_recovery.py
uv run python v27/tests/test_event_publisher.py
uv run python v27/tests/test_delegation.py
uv run python v27/tests/test_advanced_contracts.py
uv run python v27/tests/test_provider_contracts.py
uv run python v24/kernel/test_m3_v27_contract.py
uv run python v24/ui/test_ui_gate.py
uv run python v24/ui/test_session_api.py
uv run python v24/ui/test_session_backend.py
uv run python v24/ui/test_real_entry.py
```

All commands exited 0. Final V27 counts: contracts 246, vertical slice 125, V24 model 32, UI adapter 62, runtime recovery 281, event publisher 44, delegation 33, advanced contracts 202, provider contracts 629. M3/V27 joint contract and all four impacted V24 UI gates also exited 0.

The public cursor golden remained byte-identical:

```text
739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8
```

### N5 boundaries

- No FDW/WIT/Wasm runtime, SQL/schema/migration, V24 production file, or V29 implementation file was modified.
- No real provider, network socket, or production database was used.
- V25/V26 remain offline conformance translators; N5 does not provide production wiring, receipt writing, or a cross-process DriverPort.
- N5 does not implement hard provider budget enforcement, a secret broker, HTTP/JWT capabilities, host import, or cross-process handle serialization.
- The full design, evidence, and PC-N01–PC-N42 results are recorded in `docs/reviews/v27-supabase-design-elevation-2026-12-13.md`.

## Explicit non-claims

N0–N5 do not claim V24 M3 legacy import/freeze, real-provider acceptance, cross-process dispatch, durable/authoritative projection or event storage, persistent cross-restart delegation, production V25/V26 binding, automatic provider-backed compaction, SQL/schema behavior, ownership of V24 lease expiry/recovery semantics, hard provider-budget enforcement, or a production secret broker. Compaction/decision are bounded local coordination contracts; V25/V26 support is fixture conformance only; N5 provider contracts are same-process interface and lifecycle hardening. Those remain separate designs or V24-owned behavior.
