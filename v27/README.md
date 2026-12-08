# V27 Session Control Runtime

## Status

- Date: 2026-12-08
- Milestone: **N0 — 合同骨架与 golden vectors**
- Status: **PASS**
- Scope: transport-neutral contracts, canonicalization, deterministic session ids, pure InputRouter, cursor semantics, fake Command/Query port contracts, no-network/no-DB guards.

N0 is only a contract skeleton. It does **not** implement the N1 runtime coordinator, V24 adapters, UI/CLI migration, liveness, recovery, compaction, delegation, decision, provider gateways, or V25/V26 adapters.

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

## Acceptance command and result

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

N0 does not claim end-to-end runtime acceptance, real V24 integration, persistent recovery, provider dispatch, UI/CLI compatibility, or production V25/V26 binding. Those are later milestones and remain unimplemented here.
