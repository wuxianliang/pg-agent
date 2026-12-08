# V27 Session Control Runtime

## Status

- Date: 2026-12-08
- Milestone: **N1 — same-process vertical slice: attempt/fence/delivery/terminal**
- Status: **PASS**
- Scope: N0 contracts plus a same-process runtime coordinator consuming V24 typed Command/Query/Binding/Driver ports, a programmable socket-free fake executor gateway, cursorized poll/wait, terminal barrier ordering, and lazy crash-recovery reattach fixtures.

N1 is still not a production runtime cutover. It does **not** implement N2 UI/CLI migration, a real provider adapter, cross-process drivers, complete liveness/recovery publication, compaction, delegation, decision, V25/V26 adapters, or any V24-owned SQL/schema behavior.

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

## Explicit non-claims

N1 does not claim production UI/CLI cutover, real provider operation, cross-process dispatch, complete recovery publication/liveness, compaction, delegation, decision, V25/V26 production binding, or ownership of V24 lease expiry/recovery semantics. Those are later milestones or V24-owned behavior.
