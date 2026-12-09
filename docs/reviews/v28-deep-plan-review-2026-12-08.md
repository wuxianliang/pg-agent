# Review report — V28 Native EOS Deep Plan task specification

- Verdict: accept
- Target spec sha256: 243d0754d51ea9b2bb9239310eaffdbb7457b919fd1387473e9a6211084a66f9
- Reviewer: lead (independent pre-handoff review)
- Date: 2026-12-08
- Scope: `docs/specs/v28-deep-plan-spec.md` only; no V28 implementation exists yet.

## Summary

The specification is a plan-only task with a narrow write scope, an allowlisted offline validation command, and readiness acceptance criteria that are verifiable before execution. Task completion is measured later by the generated Deep Plan and its separate semantic review, not by pretending future artifacts already exist.

## Checks performed

- Phase clarity: the objective, non-goals, write scope, and acceptance criteria all prohibit `v28/**` implementation.
- Scope safety: only `docs/plans/v28-*.md`, one named review, and one contract test are writable.
- Validation realism: `python3 -m unittest discover -s tests` is offline, standard-library-only, and currently passes 4 tests.
- Network safety: the task prohibits network, dependency installation, commit, push, and PR.
- Architecture traceability: the plan must cite actual V24/V27 files and stop on contradictions.
- Reclaim/export coverage: the plan must define the durable `quiescing` fence and isolate export tests to temporary targets.

## Validation evidence

Command: `python3 -m unittest discover -s tests -v`

```text
test_handoff_is_plan_only ... ok
test_no_v28_implementation_directory ... ok
test_spec_has_required_sections ... ok
test_write_scope_is_narrow ... ok
Ran 4 tests in 0.000s
OK
```

## Residual notes

- The Deep Plan must still freeze full DDL, DTOs, transaction protocols, fixture lifecycle, and exact assertions.
- Implementation requires a separate review and authorization after the Deep Plan is accepted.

No unresolved findings remain. The specification is ready for Deep Plan handoff.

---

# Deep Plan Review Findings — 2026-12-09

Target plan sha256: `18361c58e0dfd4ef5b816de7d2b504a2a329bbe3661a80d3baadced01ba3f43c`
Reviewers: independent implementation-readiness and codebase-details agents
Verdict: **needs-revision**

## Blockers

1. `spec_revisions` has an append-only no-UPDATE trigger, but `spec_approve` must transition `reviewing → approved`; no command moves `draft → reviewing`. Freeze an approval projection or narrowly guarded transition.
2. The claimed complete DDL baseline omits role creation, grants/revokes, trigger function bodies, and `CREATE TRIGGER`; bootstrap order and ACL details are left to the implementer.
3. `dispatch_create` is described as multiple short transactions plus external V27 start, while the command contract says every write command is one atomic domain/event/receipt transaction. Public phase verbs, receipts, and crash recovery entry points are undefined.

## Major findings

4. `position(E'\\\\' in normalized_path)` matches two backslashes, not one; use `chr(92)` and add a single-backslash negative test.
5. Receipt idempotency is checked before locking without a post-lock recheck or unique-conflict reread; true concurrent same-key requests may return stale/unique violation instead of replay/conflict.
6. Nested DTOs and per-verb result schemas are not frozen; binary fields lack canonical wire encoding.
7. State transitions are incomplete: two-phase reclaim fence, `card_move` vs immutable `epic_id`, local known-not-sent cancel with NULL V27 fences.
8. Catalog fingerprint lacks exact introspection SQL/projection/ACL encoding and vectors.
9. Fixture/composition omits root scope creation, principal source, V28 role bootstrap, correct teardown, and double-loads V24 SQL after `setup_db()`.
10. Production inventory forbids HostDB/psycopg imports while `v28/composition.py` is required to construct HostDB/HostJournal; freeze a narrow trusted composition exception or separate test support and production repository port.
11. M1 depends on M3 quiescence/evidence and M2 dispatch/quota tests; redistribute modules/tests so each milestone is independently stable.
12. `config_unknown` is required by a cold-recovery test but absent from the frozen error table.
13. `gate_definitions` lacks append-only or identity guard, allowing existing GateResult bindings to be rewritten.
14. `dispatch_observe(after_revision)` does not map to V27 `Cursor`-based poll/wait; cursor persistence/rebuild and wait timeout are undefined.
15. V27 start may return `waiting`; the plan omits this mapping while V28 does not adapt steer/respond.
16. Binary DTO fields (`brief_bytes`, `bytes`, `content_bytes`, `request_blob`) cannot be passed to V27 `freeze_json`; define base64/encoding and digest input.

## Required revision

Produce a revised plan that closes all findings above without changing the approved architecture or broadening the plan-only scope. The revised plan must remain implementation-ready and preserve the three-path write scope.

---

## Second review — revised plan hash `266979b54ece936077fe1eb0ef6afd8454bd56ccd088d759c61e65d8041f0512`

Verdict: **needs-revision**

### Blockers

1. `card_accept` and `card_reject` are missing from the command contract although M3 and the approved architecture require them.

### Major findings

2. `dispatch_observe` is marked read-only but also persists cursor/run/generation/receipt. Split pure observation from observe-and-record or freeze the write contract.
3. `dispatch_start_result` is caller-supplied and cannot prove provenance. Make it a trusted adapter-internal phase, not a public agent verb.
4. `card_reclaim_begin` accepts caller-supplied `new_owner_principal`; actor must come from authenticated context and target ownership must be authorized.
5. Quiescence payload still lacks a closed nested DTO and canonical digest contract.
6. M1 `test_storage.py` still includes M2/M3 success vectors for dispatch, move, and quiescence. Move them to later milestones or keep only fail-closed M1 assertions.
7. `dispatch_drive` lacks a durable drive permit/single-flight contract and post-drive fresh poll/resolve. `recover_session` returns the pre-drive binding.
8. The V27 cancel request key is not frozen. Restore `v28:cancel:<dispatch_id>` and persist it for exact replay.

---

## Third review — revised plan hash `2b5cc1883e4247895e2a2090cb6b270a37a088fadd2e579c755607247e0e7f7b`

Verdict: **needs-revision**

### Major findings

1. Principal identity is inconsistent: application actors are not required to be UUIDs, but `QuiescencePayload.producer_principal` is typed `U` while EvidenceRef and transfer actor are `text`. Unify all application principals as canonical UUIDs or introduce one `Principal` type and mapping.
2. `DebtProof.proof_digest` lacks a canonical preimage and trusted proof-record DTO/storage/producer capability. Define trusted proof ingestion or restrict M3 positive proof to a designated test capability while production remains blocked.
3. Permanent unique start/cancel attempt indexes do not define closure for definitive `not_sent` or `stale_run_fence`. Freeze intent/quota terminal states and whether a new attempt is allowed.
4. Several source line anchors have drifted. Correct the cited line numbers for canonical JSON, `recover_session`, Cursor, driver close, and `setup_db`.

---

## Final review — plan hash `864fdd37731ef693ee59521a9ca1bdb44819650629d11475b6efe87930485de4`

- Verdict: accept
- Reviewers: independent implementation-readiness and codebase-details agents
- Scope: final revised Deep Plan only
- Implementation authorization: **not granted**

Both reviewers confirmed that all Blocker and Major findings are closed. The plan now freezes principal identity, trusted debt proof, no-send/stale-cancel closure, command contracts, transaction phases, V27 adapter behavior, fixture lifecycle, exact assertions, and milestone dependencies.

Residual Nits are limited to a few source line anchors and do not affect implementation decisions. The final plan remains planning-only; implementation requires separate authorization after this accepted review.

---

## Byte-normalization addendum

The accepted plan was subsequently normalized to remove trailing whitespace and a blank line at EOF before commit. No semantic content changed. The final raw-byte SHA-256 is `af1bfd21daee8f7c5a3c7e8a5f91410c763336a2f09fc1fac8f4b9c5b1803467`; the acceptance verdict applies to these normalized bytes.

Implementation authorization: granted by the user on 2026-12-09 after this accepted review.
