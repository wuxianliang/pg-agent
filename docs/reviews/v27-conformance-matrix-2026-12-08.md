# V27 Conformance Matrix — 2026-12-08

Scope: **N0+N1+N2**. This matrix records executable contract coverage for `v27/` through milestone N1. It does not claim N2+ UI/provider cutover, cross-process runtime, production integration, or V24-owned SQL/lease semantics.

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

The following are **not claimed** in N0: V24 CommandPort/QueryPort/DriverPort integration, RuntimeWorker, attempt/fence/delivery/terminal barrier, provider/executor gateway, real UI/CLI cutover, liveness, cold recovery, publication, delegation, compaction, decision, V25/V26 adapters, SQL/schema behavior, or production network/provider operation.
