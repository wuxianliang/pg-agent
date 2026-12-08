# V27 Conformance Matrix — 2026-12-08

Scope: **N0 only**. This matrix records executable contract coverage for `v27/` as of milestone N0. It does not claim N1+ runtime, adapter, UI, provider, or production integration conformance.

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
