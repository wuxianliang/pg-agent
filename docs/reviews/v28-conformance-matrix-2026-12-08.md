# V28 Conformance Matrix

Status: **M1/M2 implementation complete; M2 review corrections applied (2026-12-09),
pending re-review.** M3 production behavior is deferred and must not be inferred
from the M1/M2 evidence below.

## Validation evidence

All commands ran from `/Users/wxl/Projects/pg-agent-v28` and exited **0**.

| Command | Exit | Evidence |
|---|---:|---|
| `uv run python v28/tests/test_inventory.py` | 0 | 22 inventory files, 13 production files; 6582 cases |
| `uv run python v28/tests/test_contracts.py` | 0 | 582 cases |
| `uv run python v28/tests/test_state_machine.py` | 0 | 483 cases |
| `uv run python v28/tests/test_storage.py` | 0 | 175 migration/drift/ACL/rollback cases + 263 M1 storage/command cases |
| `uv run python v28/tests/test_vertical_slice.py` | 0 | 485 M2 dispatch/quota/N1 cases |
| `uv run python v27/tests/test_vertical_slice.py` | 0 | 109 pinned N1 baseline cases |
| `python3 -m unittest discover -s tests` | 0 | 8 tests, 1 skipped |

The storage entry point executes all `test_migrations.py` cases, including fresh
OID-independent fingerprints, marker/DDL/catalog drift, immutable-table owner
UPDATE/DELETE/TRUNCATE `23514`, service ACL, direct single-backslash path checks,
and injected pre-marker rollback. Command vectors use only `scratch_pg` with the
harness TCP/provider tripwires; no real network/provider was used.

## M1 requirement coverage

| Requirement | Implementation / evidence | Status |
|---|---|---|
| A1 PG authority | Repository-only fixed parameterized SQL; current projections plus append-only events/receipts; pre-commit crash and post-commit ACK-loss recovery | M1 pass |
| A2 execution boundary | Inventory rejects psycopg/HostDB/V24 private/V27 runtime/test/network imports; composition injects ports only | M1 pass |
| Lock order | Card commands discover immutable paths, then lock repo → Epic → Card → Claim → Transfer; `card_create` locks repos before Epic | M1 pass |
| Event sequencing | Aggregate advisory xact lock precedes `max(seq)+1`; concurrent artifact imports serialize the principal aggregate and both commit | M1 pass |
| A3 Claim/path fencing | Competing claims leave one live Claim, one PathClaim, one successful event and one successful receipt; loser `card_claimed`; cross-Epic `src/a` prefix rejects `src/a/b` and permits `src/ab`; stale epoch fenced | M1 pass |
| Receipt protocol | Advisory lock and post-lock reread; same-key waiter replay; changed bytes conflict before stale CAS; forced no-advisory unique conflict rolls back losing domain/event writes and rereads winner | M1 pass |
| Provenance | Artifact import rejects provenance-hash mismatch; Spec approval rejects wrong artifact hash, requires nonempty existing evidence under review policy, and persists a real EvidenceRef ID through `uuid[]` | M1 pass |
| Epic/Spec/Decision/Card/Gate setup | Open/pause/resume/close, immutable Spec bytes and one approval, Decision append, Card create/ready, GateDefinition v1/v2 preservation | M1 pass |
| Claim lifecycle | Acquire/renew, retained block, defer/resume; stale epoch and unavailable M3 phases leave state intact | M1 pass |
| M3 phase boundary | `card_submit`, `card_reject`, and `card_reclaim_begin` return `milestone_unavailable` without Card/Claim/path mutation | M1 pass |
| Release/accept fail closed | Seeded nonterminal intent: release and releasing block return `quiescence_required` with Card/Claim/paths/revision/domain events unchanged; seeded review acceptance and reclaim finish also fail closed | M1 pass |
| Pure eligibility | Paused fast path reads only joined Epic status and skips verifier; missing quota is checked last by the pure predicate, with non-owner → `permission_denied` and quiescing → `stale_epoch`; verifier runs with DB transaction idle; empty ownership cannot be clear | M1 pass |
| Crash/replay | Pre-commit crash leaves no partial state; post-commit ACK loss returns `unknown`, then same-key replay preserves one domain row/event | M1 pass |
| Principal isolation | Registry rejects missing/ambiguous agent mappings with no exact-scope tie break; two application principals may use the same request key independently | M1 pass |
| Composition startup | Injected major/login allowlist is verified with `migrations.verify_baseline`; mismatch exposes no executor | M1 pass |
| Closed results | `validate_result` is invoked before successful read/write/replay `WireEnvelope` construction | M1 pass |
| A4–A6 Dispatch/N1/usage | Durable phases/permits, deterministic N1 identity, pure observation, explicit recovery, fixed cancel fencing, no-send release; full usage settlement remains M3 | M2 pass / M3 settlement deferred |
| A7–A8 Gates/quiescence proof | GateDefinition registration only; production proof source unavailable; all release paths fail closed | M3 |
| A9 validation | Five V28 entry points, pinned V27 N1 baseline, and root unittest exit 0 | M1/M2 pass |
| A10 scope | No V24/V27, uv.lock, or .loopx edits by this work; D-001 is an in-scope contracts correction; D-006 records phase-transition closeout | M1 pass |

## M2 requirement coverage

| Plan §7.2 vector | Exact evidence in `test_vertical_slice.py` | Status |
|---|---|---|
| Concurrent create | Two keys race under repo/Epic/Card/Claim/quota locks; one intent, one hold, loser `dispatch_active`; subsequent submit/start sends once | Pass |
| Create/submit crash | Post-commit ACK loss leaves `created/held`; submit ACK loss preserves ID as `submitting/held` without permit; scan sends nothing; same-key replay and explicit first start remain available | Pass |
| Start crash/internal provenance | Pre-call, post-call, pre-result-commit, generic invalid, timeout, and absent-binding vectors keep one attempt/held quota; same-key replay sends zero; wrong capability/attempt/session/dispatch/fence/incarnation and public internal route cannot write terminal state; normal terminal start has one receipt plus submitted/observed events | Pass |
| Definitive start no-send | Preflight config rejection has no intent; corrected request gets first permit; trusted scope rejection records `recorded/not_sent`, `cancelled`, null identity receipt, one release; replay/new key cannot resend; new intent has new session/hold | Pass |
| Drive single flight | Different-key race yields one permit/call; replay zero; pre-/post-pump faults retain unresolved permit and exclude another drive; wrong run/binding/driving-generation admission negatives make no call; real V27 control changes generation and only fresh post-drive generation persists; no `max_steps` kwarg | Pass |
| Pure observation | Poll/wait change no projection/cursor/receipt/event/attempt/send; timeout `Wake(false,none)`, same-incarnation reuse, redirected/stale reset; explicit reconcile records separately and never drives; cursor revision/event/registration/epoch/incarnation/driving-generation regressions and older/different terminal facts are rejected without changing projection/receipt | Pass |
| Waiting/configuration | Waiting maps `submitted` with references; drive acquires no permit; endpoint/catalog mismatch is `config_unknown` with no send/release; start-permit preflight failure leaves no attempt and a corrected request gets the first permit; terminal cancel makes no call/permit | Pass |
| Null fence/fixed cancel key | Local created cancel makes no V27 call and releases once; null remote fence creates no attempt/request and keeps hold; valid request uses fixed key and persisted tuple; replay/competing key add zero calls; terminal/blocked-unknown snapshot or receipt rejects before permit/call | Pass |
| Definitive stale remote cancel | Typed stale-generation response records `recorded/stale_run_fence`, clears unresolved index, preserves tuple/key; running→`submitted`, failed/changed fresh read→`unknown/execution`, held quota, no replacement receipt; later original terminal observation records one receipt | Pass |
| Paused/unknown | Paused eligibility/create write no intent/hold/domain event; ambiguous start remains unknown/held with no automatic attempt | Pass |
| PG-only recovery/N1 wiring | New V28 service reads request blob/keys from PG; only fixture reopens original journal after `composition.close()` proves prior owner stopped; active prior owner blocks reattach and a fresh process requires trusted stop attestation; unresolved resume is rejected and evidence-backed reconcile resolves the original attempt with zero sends; created+zero-attempt reconcile is rejected; unavailable proof retains paths; `max_steps != 16` rejected | Pass |

The production inventory permits only fixed parameterized SQL in storage and the
public V27 model import; the adapter consumes the injected `SessionControlAPI`.
No V24/V27 production file, schema, lockfile, design, or Deep Plan change is part
of M2.

## Deferred vectors

M2 owns dispatch create/submit/start/drive/observe/cancel/recovery, quota hold and
the atomic definitive no-send release, deterministic N1 identity, single-flight
permits, and their crash vectors. M3 owns positive submit/reject/reclaim-begin,
public Evidence attachment, Gate evaluation/waiver, trusted proof
production/consumption, positive reclaim finish, acceptance, drop/move, full usage
settlement (including no-send close), and export. M1 tests seed storage-only
nonterminal intent and review-projection fixtures solely to prove fail-closed
behavior; they do not implement those production paths.
