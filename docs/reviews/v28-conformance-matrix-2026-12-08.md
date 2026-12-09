# V28 Conformance Matrix

Status: **M1 complete after review fixes (2026-12-09)**. M2/M3 production behavior
is deferred and must not be inferred from the M1 evidence below.

## Validation evidence

All commands ran from `/Users/wxl/Projects/pg-agent-v28` and exited **0**.

| Command | Exit | Evidence |
|---|---:|---|
| `uv run python v28/tests/test_inventory.py` | 0 | 17 inventory files, 9 production files; 4670 cases |
| `uv run python v28/tests/test_contracts.py` | 0 | 582 cases |
| `uv run python v28/tests/test_state_machine.py` | 0 | 483 cases |
| `uv run python v28/tests/test_storage.py` | 0 | 175 migration/drift/ACL/rollback cases + 263 M1 storage/command cases |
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
| A4–A6 Dispatch/N1/usage | No M2 production module or positive dispatch/proof fixture; deferred | M2 |
| A7–A8 Gates/quiescence proof | GateDefinition registration only; production proof source unavailable; all release paths fail closed | M3 |
| A9 validation | Four M1 entry points and root unittest exit 0; vertical-slice entry point not authorized in M1 | M1 pass |
| A10 scope | No V24/V27, uv.lock, or .loopx edits by this work; D-001 is an in-scope contracts correction; D-006 records phase-transition closeout | M1 pass |

## Deferred vectors

M2 owns dispatch create/submit/start/drive/observe/cancel/recovery, quota hold and
settlement, deterministic N1 identity, single-flight permits, and their crash
vectors. M3 owns positive submit/reject/reclaim-begin, public Evidence attachment,
Gate evaluation/waiver, trusted proof production/consumption, positive reclaim
finish, acceptance, drop/move, usage settlement, and export. M1 tests seed
storage-only nonterminal intent and review-projection fixtures solely to prove
fail-closed behavior; they do not implement those production paths.
