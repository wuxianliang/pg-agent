# V27 Conformance Matrix — 2026-12-08

Scope: **N0+N1+N2+N3+N4**. This matrix records executable contract coverage for `v27/` through milestone N4. It does not claim cross-process runtime, production integration, durable/authoritative projection or grant storage, production V25/V26 wiring, automatic provider-backed compaction/decision, or V24-owned SQL/lease semantics.

## Acceptance run

Exact command:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
```

Result: **exit 0**. Final output line:

```text
[passed] v27 N0 session control contracts; cases=246
```

## N0 requirement coverage

| Requirement | Status | Evidence |
|---|---|---|
| Six verb transport-neutral immutable/frozen value types (`start/poll/wait/cancel/steer/respond`) | PASS | `v27/session/models.py`; frozen/deepcopy/nested immutability checks in `v27/tests/test_contracts.py` |
| Response envelope with closed dispositions, delivery states, wake reasons, and error codes | PASS | `DISPOSITIONS`, `DELIVERY_STATES`, `WAKE_REASONS`, `ERROR_CODES`; exact closed-set golden vectors |
| Canonical JSON digest | PASS | UTF-8, sorted keys, no insignificant whitespace; key-order and Unicode golden digests |
| Deterministic session id from exact Unicode client key without normalization | PASS | `uuid5(NAMESPACE_URL, "pg-agent/v27/session/client/"+client_session_key)`; precomposed/decomposed Unicode vectors differ |
| Request-key exact replay/conflict shapes | PASS | `FakeSessionCommandPort` golden behavior: same key/payload `replay`; same key/different payload `conflict+request_conflict`; existing client session `conflict+session_exists` |
| Pure InputRouter closed outputs | PASS | Outputs exactly `start/follow_up/steer/waiting_respond/refuse`; vectors for missing start, active follow-up, active steer, waiting respond, waiting steer refusal, blocked unknown, terminal successor steer, missing successor template, interaction mismatch |
| Composite fence in write types | PASS | `cancel/steer/respond` require `(expected_run_id, expected_generation)` |
| Explicit successor candidates in core steer | PASS | `SteerRequest` requires `successor_input/successor_budget`; InputRouter active/terminal steer golden payloads carry them |
| Cursor construction and strict shape validation | PASS | `Cursor.from_mapping`, exact key-set validation, nonnegative integer validation, UUID-shaped id validation |
| Cursor `redirected` semantics | PASS | run-id and binding-generation mismatch vectors return `stale+redirected` and reset to the current run window |
| Cursor `cursor_stale` semantics | PASS | registration/epoch/incarnation mismatch vectors return `stale+cursor_stale` |
| Cursor `cursor_expired` future branch | PASS, fake contract only | explicit `window_start` vector returns `stale+cursor_expired`; current append-only V24 must not manufacture expiration |
| Wait timeout semantics | PASS | timeout vector returns `ok=true`, `disposition=committed`, `wake={ready:false,reason:none}`, current snapshot/cursor |
| Notifications do not advance cursor | PASS | empty event evidence keeps `after_event_seq`; authoritative event suffix advances it |
| Event window bound | PASS | helper rejects more than 64 event entries |
| Fake Command/Query port contract | PASS | `v27/adapters/contracts.py` exposes only transport-neutral methods/values; executable in-memory fixture |
| No connection/cursor/raw SQL leakage in fake ports | PASS | signature/instance surface checks plus static source scan for HostDB, `connect`, `.execute`, SQL verbs, psycopg/DB imports |
| No DB import/use | PASS | runtime import tripwire blocks `psycopg`, `psycopg2`, `pgembed`, `duckdb`; static scan passes |
| No real network | PASS | socket constructor/connect and urllib opener tripwires active during checks; no production network imports |
| No pytest | PASS | standalone script; static scan rejects pytest imports in production contracts |
| Security/log leakage constraints | PASS | `Error` exactly `{code,retryable}`; no message/details/prompt/content/reasoning/key/Authorization/DSN fields; production scan rejects logging/print and secret/DSN literals |
| README/matrix/ledger established | PASS | this file, `v27/README.md`, `docs/reviews/v27-deviation-ledger-2026-12-08.md` |

## N1 acceptance runs

Exact commands:

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_contracts.py
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_vertical_slice.py
```

Results: **both exit 0**. Final output lines:

```text
[passed] v27 N0 session control contracts; cases=246
[passed] v27 N1 same-process vertical slice; cases=109
```

## N1 requirement coverage

| Requirement | Status | Evidence |
|---|---|---|
| Six verbs use V24 session-aware typed ports | PASS | `SessionControlAPI` consumes `V24SessionCommandAdapter`, `V24SessionQueryAdapter`, `V24DriverPortAdapter`; no SQL/HostDB object in V27 |
| start→poll/wait→steer/respond/cancel→terminal vertical path | PASS | `happy_path_replay_cursor_and_terminal_successor`, `active_steer_cancel_respond_and_wait_timeout` |
| active steer does not switch binding | PASS | active steer assertion: same run id and binding generation 1 |
| terminal steer successor is atomic in V24 | PASS | completed run terminal steer switches to new run and binding generation 2; replay creates no third provider send |
| terminal barrier order and publication retry | PASS | ordered barrier implementation plus identical-delta publication retry assertions in happy path |
| teardown once | PASS | first terminal owner cleanup exactly once; successor terminal cleanup is independent |
| waiting respond exactly once/exact replay | PASS | controlled interaction fixture, mismatch failure, same-key same-payload replay without duplicate interpretation |
| composite fence | PASS | wrong run id returns durable stale surface; active/terminal writes use `(expected_run_id, expected_generation)` |
| cursor redirection/stale incarnation | PASS | old run cursor returns `stale+redirected`; foreign incarnation returns `stale+cursor_stale` |
| timeout is successful committed read | PASS | active no-wake fixture returns `ok=true`, `wake={ready:false,reason:none}` |
| SessionIncarnationIndex rejects stale endpoint/callback | PASS | `incarnation_fence_and_waiter_units` replacement and foreign-incarnation vectors |
| start/stop fence invalidation; follow-up does not refresh old fence | PASS | same unit vectors; stop invalidates both captured tokens |
| send_uncertain no auto-resend; unknown/debt preserved | PASS | exactly one send, status queried, missing typed original-reconcile capability becomes blocked debt |
| crash after prepared before dispatch | PASS | zero original sends; cold reattach resumes same effect once; one prepared/started journal record each |
| crash after finished before settlement | PASS | one original send; recovery settles saved outcome with zero additional sends |
| crash after started before finished | PASS with stated boundary | live uncertainty is isolated, zero resend, journal debt retained; lease-expiry transition remains V24-owned |
| cold reattach lazy/no fabricated active/no session scan | PASS | explicit `recover_session` on known session only; recovery sends occur only when original effect is provably resumable |
| external IO outside DB transactions / idle connections | PASS | V24 `HostWorker.prepare/finish` asserts control/service idle around prepare/external execution/settlement; N1 uses that typed worker path |
| fake executor no network | PASS | runtime TCP/urllib tripwires plus static production scan |
| no SQL/psycopg in V27 production seam | PASS | static scan over runtime/provider/adapter files |
| missing catalog/config fails closed | PASS (contract surface) | `ScopeResolutionError(config_unknown)`; no provisioning or guessing in resolver |
| N1 commit boundary | PASS | no V24 file modified; new files confined to V27 runtime/provider fake/narrow adapters/tests plus V27 docs |


## N2 acceptance runs

Exact commands:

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

Results: **all exit 0** (`cases=246`, `cases=109`, `cases=23`, `cases=37`). Impacted V24 gates `test_ui_gate.py`, `test_session_api.py`, `test_session_backend.py`, and `test_real_entry.py` also exited 0.

## N2 requirement coverage

| Requirement | Status | Evidence |
|---|---|---|
| truthful `v24_model` capabilities | PASS | model send/cleanup only; interrupt/status/reconcile/subscribe false or unknown-only in `test_v24_model_provider.py` |
| provider uncertainty becomes unknown/debt, no retry | PASS | `send_uncertain` outcome and direct `OSError` preserve unknown cleanup/residual debt; no automatic resend |
| UI/CLI adapter exposes same six verbs | PASS | `start/poll/wait/cancel/steer/respond` callable surface and golden vector inventory |
| adapters do not directly access SQL/HostDB/network | PASS | static inventory scans `v27/ui_adapter.py` and `v27/providers/v24_model.py` for SQL, psycopg, HostDB, network imports, and secret surfaces |
| deterministic endpoint/catalog resolver/provisioning seam | PASS | endpoint prefix/catalog golden vector; missing catalog, catalog mismatch, and malformed endpoint fail as `config_unknown` |
| no second mutating authority for a V27 session | PASS | facade backend has no legacy `start/cancel/steer/respond`; writes go through V24 session-aware typed commands |
| waiting respond exact once/replay | PASS | controlled interaction fixture; mismatch rejected; same-key exact retry is replay and provider send count unchanged |
| terminal steer successor | PASS | completed terminal steer advances binding generation to 2 and drives successor exactly once |
| cold start lazy reattach | PASS | explicit known-session `recover_session`; no scan; un-dispatched authoritative effect resumes once in a new runtime composition |
| CLI public control path cutover | PASS | offline real-entry CLI stop/length and measurement workflows pass through V27 facade with zero sockets in tests |
| Chainlit session UI compatibility | PASS | `test_session_api.py` full lifecycle, detached running, legacy resume, close-during-inflight, construction cleanup all pass |
| no real provider acceptance/smoke added | PASS | tests use fake/local scripted transports and block sockets; no V27 real-network smoke exists |

## N2 implementation notes

| Item | Disposition |
|---|---|
| Additive runtime seam | `RuntimeWorker.prepare_dispatch/finish_dispatch` separates owner-thread V24 prepare/settlement from captured external IO. This is required for nonblocking same-process UI operation and does not move authority into V27. |
| Command-generation compatibility mirror | The facade persists the admitted generation per request key in disposable UI metadata so exact UI retries reconstruct the same V24 canonical payload after driving generations advance. V24 remains the receipt/idempotency authority. |
| Legacy migration service | `v24/ui/app.py` still constructs/recovers the legacy metadata service for migration compatibility, then leaves it inert for V27 sessions. Its random-UUID legacy sessions cannot be the same deterministic V27 session identity, so it is not a second authority for a V27 session. |
| `v24/ui/session_app.py` | Unchanged: it already consumed only the service-shaped public interface now satisfied by the V27 facade. |


## N3 acceptance runs

Exact commands:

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

Results: **all exit 0**. Final output lines:

```text
[passed] v27 N0 session control contracts; cases=246
[passed] v27 N1 same-process vertical slice; cases=109
[passed] v27 N2 v24 model provider gateway; cases=23
[passed] v27 N2 UI/CLI compatibility adapter; cases=37
[passed] v27 N3 runtime liveness and recovery; cases=121
[passed] v27 N3 event publisher; cases=44
[passed] v27 N3 delegation authority; cases=33
```

Impacted V24 regression gates `v24/ui/test_ui_gate.py`, `v24/ui/test_session_api.py`, `v24/ui/test_session_backend.py`, and `v24/ui/test_real_entry.py` also exited 0 with final lines:

```text
[passed] v24 UI gate; steps=10; effects=5; artifacts=2; families=2
[passed] v24 session UI API gate
[passed] v24 session backend adapter
[passed] M5 real entry offline contracts; WI2=workflows/probes/receipts; sockets=0; capacity=measured:128
```

## N3 requirement coverage

| Requirement | Status | Evidence |
|---|---|---|
| liveness sequence monotonic; stale/out-of-order input rejected | PASS | `LivenessMonitor.observe` sequence fence; stale sequence 2 and skipped sequence 4 rejected in `test_runtime_recovery.py` |
| clock regression cannot fabricate progress/liveness | PASS | regression vector returns `clock_regression`; rejected signals leave monitor state unchanged |
| heartbeat is not progress | PASS | heartbeat-only snapshots are live but `progressing=false`; heartbeat does not advance `progress_sequence` |
| worker emits evidence-bearing progress | PASS | prepared/dispatching/execution/settled worker wiring vector reaches progress sequence 4; subsequent heartbeat does not advance it |
| `pending_work=None` or `recovery_has_more=None` never collapses to false | PASS | all five golden tri-state rows in `recovery_golden.json`; only explicit `(False, False)` is clear |
| prepared/started/finished/settled crash windows use original identity | PASS | four golden crash-window rows map to `resume_original`, `reconcile_original`, `settle_saved`, and `replay_settlement` with `new_effect_allowed=false` and `automatic_resend_allowed=false` |
| ACK loss uses exact settlement replay, not resend | PASS | `settled_ack_loss` vector and `uncertain_status_actions` mapping |
| late/pending/unknown provider status never auto-resends | PASS | `found/known_not_sent` map to original-identity reconcile; `pending/unknown` map to retained debt |
| partial append and corrupt journal tail fail closed | PASS | partial-tail evidence is explicit and yields no recoverable effects; corrupt tail, inconsistent indexes, and malformed recognized journal records fail closed in `test_runtime_recovery.py` |
| cold recovery lazy/no-scan/no fabricated active | PASS | `RecoveryAssessment.scan_performed=false`, `active_fabricated=false`; explicit known-scope assessment only |
| recovery candidates expose minimal projection | PASS | sanitizer keeps only effect identity/kind/replay policy/attempt/fence and drops request/payload-shaped content |
| publication single writer and stale writer rejection | PASS | conflicting owner is `writer_conflict`; released/foreign-incarnation tokens are `stale_writer` in `test_event_publisher.py` |
| concurrent publication writers/staging are serialized | PASS | simultaneous conflicting claims yield exactly one writer; same-owner concurrent staging preserves authoritative sequence `[1,2,3]` |
| publication coalescing preserves authoritative order | PASS | pre-attempt `[1,2]` and overlapping `[2,3]` stages coalesce into one sink batch `[1,2,3]` without loss/reordering |
| write failure retries identical staged delta | PASS | post-attempt rewrite is `staged_delta_conflict`; scripted sink sees byte-identical canonical mappings on both terminal attempts; terminal barrier integration uses the same staged delta |
| teardown exception/uncertainty blocks successor | PASS | teardown exception returns `teardown_uncertain`, does not complete, does not retry implicitly, and keeps `successor_allowed=false` |
| publication restart rebuild uses QueryPort evidence only | PASS | `rebuild_from_query` publishes exact evidence sequence `[1,2,3]`; out-of-order evidence rejected; no local durable outbox exists |
| publication event order/conflict guards | PASS | descending input, same-sequence payload conflict, regressive fabricated event, and invalid scalar coercions fail closed; exact post-success retry is replay dedupe |
| delegation cold start empty/fail closed | PASS | new `DelegationAuthority` has no active grants, denies implicit authorization, exposes no restore/import surface, and exposes no caller-controlled `now_ms` expiry bypass |
| revoked grant does not revive | PASS | revocation tombstone denies authorization; caller-selected grant identities are invalid; post-restart recovery exports no permissions and explicit regrant receives a new incarnation-scoped id |
| delegation cross-session/run/binding rejection | PASS | exact grant authorization returns `session_mismatch`, `run_mismatch`, and `binding_mismatch` in `test_delegation.py` |
| attenuated delegation cannot widen scope and cascades revocation | PASS | capability widening and expiry extension are `attenuation_invalid`; parent revocation revokes child/helper grants |
| no durable grant ledger/recovery permission import | PASS | authority is memory-only; `recovery_description()` always has empty grants and `restored=false`; static scan finds no SQL/network/file-ledger surface |
| N1/N2 behavior preserved | PASS | N0/N1/N2 V27 gates and four impacted V24 UI gates rerun green after worker/barrier wiring |
| no SQL/network/real provider/time.sleep added | PASS | static scans in all three N3 gates plus runtime socket/urllib tripwires; fake clocks/local in-memory sinks only |

## N3 implementation notes

| Item | Disposition |
|---|---|
| Worker wiring | Optional `liveness_clock`, `event_publisher`, and `recovery_sanitizer` constructor inputs only. Existing synchronous driver behavior and plain callable terminal publishers remain compatible. |
| Terminal barrier wiring | If the injected publisher exposes `publish_terminal_delta`, the barrier uses that single-writer method; otherwise it preserves the N1/N2 callable publisher shape. Retries still use the identical staged delta. |
| Publication authority | `EventPublisher` coordinates discardable projection publication only. It is not terminal authority, an event store, or a durable outbox. |
| Recovery journal scope | V24 journal files remain V24-owned. N3 classifies minimal evidence indexes supplied by typed recovery composition; it does not open or mutate HostDB/SQL state. |
| Delegation principal input | The authority indexes already-authenticated principal labels supplied by composition. It does not authenticate users or persist grants; both are outside N3 scope. |
| Oracle review | Initial Oracle invocation hit an upstream stream error; a retry succeeded. Its findings were corrected before acceptance: authorization time overrides removed, post-attempt publication deltas frozen, teardown exceptions treated as uncertain rather than complete, and malformed recognized journal records rejected. Direct review additionally corrected partial-tail fail-closed handling and caller-selected delegation identities. |


## N4 acceptance runs

Exact commands: the seven N0-N3 commands above plus

```bash
env -u DEEPSEEK_API_KEY -u OPENAI_API_KEY -u OPENAI_API_URI -u OPENAI_MODEL \
  UV_NO_ENV_FILE=1 uv run python v27/tests/test_advanced_contracts.py
```

All eight V27 commands were rerun after the N4 change and exited 0. Final output lines:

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

## N4 requirement coverage

| Requirement | Status | Evidence |
|---|---|---|
| active tool prevents compaction start | PASS | tracker-captured `tool_call` and DriverPort-observed `ready/claimed` tool rows both yield `deferred_active_tool`; no task is created |
| active-tool evidence limited to tracker/DriverPort.observe/journal-debt tri-state | PASS | `CompactionEvidence.from_driver_observation` minimally projects effect identity/kind/status/run/ordinal; no grant/tool/readiness query port is required |
| unknown debt/unknown drain never collapses false | PASS | `(None,False)`, `(False,None)`, explicit debt, `pending=true`, and `pending=None` all defer scheduling |
| terminal + barrier + successor arbitration ordering | PASS | nonterminal, publication-pending, teardown-uncertain, and non-arbitrated cases defer in `test_advanced_contracts.py` |
| bounded compaction scheduling/no inline provider | PASS | successful schedule has deterministic fence/window id, `attempt_budget=1`, deadline, schedule cap, duplicate suppression, and no provider/executor constructor input |
| decision request/replay/conflict/cancel | PASS | exact same-generation request replay, different payload conflict, cancel exactly once/replay, completed cancellation conflict in `test_advanced_contracts.py` |
| decision readiness generation is composition-local monotonic | PASS | internal counter advances 1→2; no setter/restore/caller-selected generation; wrong-generation results are not canonical for a new request |
| old decision result not usable for new configuration | PASS | generation-1 result becomes `stale_generation` after advance; renewed generation-2 request remains pending after old evidence and completes only with generation-2 evidence |
| V25 capability truthfulness and conformance-only typing | PASS | `process/cleanup/status/reconcile` contract surface plus `conformance_only=true`; interrupt/subscribe false; no production daemon/ledger/cross-process claim |
| V25 permit identity/fence/single-use boundaries | PASS | permit is non-serializable/same-process; serialized recovery always raises; owner fence mismatch, cross-owner migration, identity mismatch, missing committed boundary, boundary mismatch, and permit reuse fail closed without fixture execution |
| V25 outcome/cleanup/debt translation | PASS | `responded_ok/responded_error` require valid original-identity receipts before `responded`; explicit negative evidence plus valid negative receipt→`known_not_sent`; absent evidence/receipt or uncertain→`send_uncertain`; cleanup pending/unknown preserves residual debt |
| V25 status/reconcile negative vectors | PASS | valid receipt yields `found`; explicit negative evidence yields `known_not_sent`; in-flight record yields `pending`; uncertain/tampered/mismatched receipt/evidence yields unknown/debt; adapter emits no receipt-shaped result |
| V26 capability truthfulness and conformance-only typing | PASS | process/wasm contract translation marked `conformance_only=true`; interrupt/subscribe false; no production wiring/receipt-writer/cross-process DriverPort claim |
| V26 five-outcome translation | PASS | valid `succeeded/attempt_failed` receipts→interpretable `responded`; valid negative-evidence `not_sent`→`known_not_sent`; missing negative evidence, `aborted`, and `unknown`→`send_uncertain` debt without retry |
| V26 identity/fence/receipt validation | PASS | owner fence run/epoch mismatch blocks before operation; receipt digest/input hash/attempt/effect/run must match exactly; forged or tampered receipts remain unknown/debt |
| V26 status/reconcile negative vectors | PASS | valid terminal receipt `found`, valid negative evidence `known_not_sent`, intent-without-outcome `pending`, explicit unknown/tamper/mismatch `unknown`; exact original evidence reconciles without resend |
| public six-verb/cursor golden unchanged | PASS | N4 gate pins `api_cursor_golden.json` SHA-256 `739f1b0f...d2c3d8` and existing disposition/delivery/wake closed sets |
| no production V25/V26/SQL/network/real provider added | PASS | static scans reject production `v25`/`v26` imports, socket/DB imports, SQL execution, sleep/log/print, and provider secret surfaces; runtime socket/urllib tripwire active |

## N4 implementation notes

| Item | Disposition |
|---|---|
| Capability typing | `ProviderCapabilities.conformance_only` is additive with default `false`. It marks offline contract translators and does not alter six-verb public API shape or existing adapter behavior. |
| Compaction scope | N4 implements only scheduling intent coordination. It does not implement context compaction, create V24 effects, mutate projection/events, or choose a provider. A separate design is required before execution. |
| Decision scope | N4 implements readiness coordination only. Configuration generation is process-local monotonic composition state, not durable V24 authority or grant/readiness state. |
| Wrong-generation decision evidence | Evidence whose generation does not match the request generation is rejected as stale and is not stored as the canonical result, so it cannot poison or satisfy a new configuration. Evidence valid for an older request may be retained as stale immutable evidence for that old request. |
| V25 permit model | Because production LedgerPort wiring is excluded, permits are fixture-issued transient objects. They are still single-owner/single-use, boundary-bound, non-serializable, and unrecoverable after restart. |
| Outcome wording | `ExecutionResult.responded` means an interpretable executor outcome, not business success. V25 `responded_error` and V26 `attempt_failed` therefore map to `responded` with their original outcome preserved in the value. |
| V26 abort/unknown | Transaction abort or explicit unknown does not prove the external action was not sent; both remain uncertainty/debt and never become `attempt_failed` or `not_sent` by inference. |

## Section 0.3 correction coverage

| # | Correction | N0 status |
|---|---|---|
| 1 | Session-aware writes use composite fence `(expected_run_id, expected_generation)` | Frozen in request types and goldens |
| 2 | Internal `session_steer` carries successor candidates | Frozen as contract requirement; no V24 call exists in N0 |
| 3 | Core public steer requires explicit successor candidates | Frozen in `SteerRequest` and InputRouter steer vectors |
| 4 | Deterministic session id uses exact Unicode key, no normalization | Implemented and golden-tested |
| 5 | Read response does not extend disposition closed set | Implemented; cursor failures are `stale` plus precise error code |
| 6 | First projection store is memory-only/discardable | Recorded; N0 has no persistent projection store |
| 7 | Cold recovery is lazy reattach, not full-session scan | Recorded; N0 implements no recovery worker |
| 8 | Endpoint/catalog are transient config, not authority | Recorded; N0 only carries them as optional start input shape |
| 9 | N4 V25/V26 adapters are conformance fixtures only | Recorded; not implemented in N0 |
| 10 | V24 file ownership serialized | Honored; N0 modifies no V24 file |
| 11 | Endpoint/catalog resolve to scope/owner outside V24 canonical payload | Recorded; N0 does not implement resolution or V24 command construction |

The authoritative detailed wording of all eleven corrections is preserved in `docs/reviews/v27-deviation-ledger-2026-12-08.md`.

## Explicit non-conformance / not yet implemented

The following remain **not claimed** after N4: V24 M3 legacy import/freeze, cross-process driver/runtime, production provider/network acceptance, durable or authoritative projection/event storage, persistent cross-restart delegation grants, production V25/V26 wiring, executable/provider-backed compaction or decision, SQL/schema behavior, or ownership of V24 lease-expiry/recovery semantics. Process-local liveness, lazy recovery sanitization, transient publication, in-memory delegation, bounded compaction scheduling, composition-local decision readiness, and offline V25/V26 translation are implemented only within the bounded semantics evidenced above.


---

## N5 addendum — Supabase-inspired provider contract elevation (2026-12-14)

Scope: N5 same-process provider contract, context, lifecycle, capability/secret/budget boundaries, and PC-N01–PC-N42. Historical N0–N4 sections above are unchanged.

| Requirement | Status | Evidence |
|---|---|---|
| Explicit provider contract version/capability/lifecycle/secret/budget/conformance negotiation | PASS | `v27/providers/base.py`, `v27/providers/gateway.py`; `test_provider_contracts.py` |
| Immutable same-process GatewayContext and DispatchAdmission | PASS | `base.py`, `runtime/provider_context.py`; context/digest/pickle negatives |
| Owner-thread admission/tracker/claim/finish; IO-thread immutable send | PASS | `runtime/worker.py`, `ui_adapter.py`; thread and zero-send assertions |
| No second mutable lifecycle state machine | PASS | AttemptLifecycleTracker/TerminalCommitBarrier ownership tests |
| ProviderBudget advisory only; hard enforcement rejected | PASS | `test_runtime_recovery.py` budget/claim tests |
| Cleanup→close→evict; idempotent close; debt preservation; bounded shutdown | PASS | lifecycle tests in `test_runtime_recovery.py` and `test_vertical_slice.py` |
| Capability/secret handle binding, audience, expiry, widening, reconstruction | PASS | `test_provider_contracts.py`; deterministic injected clock |
| Catalog direct-secret denylist | PASS | nested mapping/list negative cases; zero start/send |
| Internal-to-public error mapping uses existing closed set | PASS | mapping table and `api_cursor_golden` freeze |
| PC-N01–PC-N42 executable matrix | PASS | `provider_contract_golden.json`; provider/advanced/vertical/recovery gates |
| Full V27 + M3 + impacted V24 UI regression | PASS | contracts 246, vertical 125, model 32, UI 62, recovery 281, event 44, delegation 33, advanced 202, provider 629; M3 and four V24 UI gates exit 0 |

Final N5 review: `docs/reviews/v27-supabase-design-elevation-2026-12-13.md`. Public cursor golden SHA-256 remains `739f1b0fd940c386d56c870d99040355c447580bb01efb1848e3acb690d2c3d8`.


### N5.1 Independent-review repair addendum — 2026-12-14

| Review finding | Repair | Status |
|---|---|---|
| Catalog denylist bypass via hand-built admission | Worker final admission revalidates catalog denylist; zero claim/start/send negative | PASS |
| UI shutdown did not call worker close | UI close finishes completed flights, calls bounded worker close, retains debt | PASS |
| PC-N37 budget widening false positive | Previous-admission lineage plus equal/narrow/widen comparison | PASS |
| Principal/closed-owner gaps | Expected-principal checks and owner-open validation before send | PASS |
| Partial PC matrix evidence | Added manual-admission, principal, closed-owner, owner-mutation, singleton, cleanup pending/unknown, recovery-widening negatives | PASS |

Post-repair counts: UI 59, runtime recovery 279, provider contracts 629; all other gates unchanged and green. Full V27 + M3 + four V24 UI gates rerun exit 0.


### N5.2 Re-review repair addendum — 2026-12-14

| Re-review finding | Repair | Status |
|---|---|---|
| UI completed-exception close called missing method | Added `RuntimeWorker.result_from_send_exception`; executable completed-exception close test | PASS |
| Late finish after close could call status | `finish_dispatch` rejects closed owner before provider verbs; direct late-finish negative | PASS |
| PC-N12/N41 partial | Direct post-successor stale owner/context/handle/debt test | PASS |
| PC-N40 partial | Missing-context/wrong-binding context negatives plus truthful no-callback boundary | PASS |
| Documentation count drift | README/matrix updated to UI 62, recovery 281, provider 629 | PASS |

Full V27 + M3 + four V24 UI gates rerun exit 0 after these repairs.


### N5.3 Final-acceptance repair addendum — 2026-12-14

| Final-acceptance finding | Repair | Status |
|---|---|---|
| UI close could skip worker/backend close on settlement failure | Per-flight finish exception debt recording plus unconditional worker/backend close; settlement-failure test | PASS |
| PC-N40 indirect only | Direct v1 interrupt/subscribe missing/wrong-context negatives and valid positives | PASS |
| PC-N12/N41 synthetic successor only | Real successor binding/dispatch plus stale owner/context/handle reuse negatives | PASS |

Final counts: UI 62, runtime recovery 281, provider contracts 629.


### N5.4 Non-blocking final-review fixes — 2026-12-14

| Item | Resolution | Status |
|---|---|---|
| Debt reason overwrite | `failure_history` preserves prior reason/cleanup/residual | PASS |
| PC-N22/N40 gate metadata | Added direct `runtime_recovery` gate | PASS |
| Close/successor assertion strength | Added backend-close, one-send, tracker-eviction, zero-extra-send assertions | PASS |

Final counts: UI 62, runtime recovery 281, provider contracts 629.
