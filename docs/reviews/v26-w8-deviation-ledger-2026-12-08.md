# v26 W8 Deviation Ledger

日期：2026-12-08 · 最终权威 run：`w8-20261208T052014Z-1478xfa7357` · 结果：**PASS 32/32 + fresh independent implementation review PASS** · 边界：`spike_only_not_production`

本 ledger 记录 W8 spike 的实现解释、必要偏差、已修复缺陷、残余限制与开放缺口。它不改变 frozen plan，不授予生产权限，也不把任何 spike-local interpretation 提升为生产语义。

## 1. 权威对象

| object | identity |
|---|---|
| frozen plan | `docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md`，SHA-256 `ab5c39dd36f63d565eacd89efed2351aeb25be537645c59bfc440e27891e3246` |
| authoritative evidence | `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/` |
| matrix-summary file SHA-256 | `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` |
| handoff SHA-256 | `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8` |
| fresh implementation review | `docs/reviews/v26-w8-implementation-review-2026-12-08.md`，PASS，SHA-256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` |
| result token | `pass_w8_crash_matrix_spike_only_not_production` |
| protected inputs | 6,380 entries before/after unchanged；handoff protected hash `561864d5ec570f8c538288899ab262a63f70003560b5fec8f1d23a0fa9332fd0` |

## 2. Prior FAIL → rework history

| id | item | status | note |
|---|---|---|---|
| DEV-W8-01 | Prior authoritative run `w8-20261208T043927Z-4553xb68411` FAIL-reviewed | SUPERSEDED_BY_REWORK; NOT VALID PASS EVIDENCE | Prior summary SHA-256 `5778f041d0c15f4d1357dcbbb1b8a9d2ec2985a35c83707b70e5a8a50d7a9fc2`; prior handoff SHA-256 `9900e6e53a994ac4bae1dfde118a4b14bc88832a6946600ba079d0674e2438cb`. It failed because W8W-02 lacked an immediate crash pod and W1 effect multiset/`target_delta` semantics were malformed. |
| DEV-W8-02 | W8W-02 crash-pod blocker | CLOSED_BY_REWORK; ACCEPTED BY INDEPENDENT REVIEW | `cases/W8W-02/` now has postmaster excerpt JSON/log, pre/post exports, kill evidence and case pod persisted before final export/case evidence/summary. |
| DEV-W8-03 | W1 multiset/target-delta blocker | CLOSED_BY_REWORK; ACCEPTED BY INDEPENDENT REVIEW | Effect multisets are exact `w8_effect`-only identity projections. Target delta is explicit PG-resident target-obligation net delta. Independent recomputation found zero mismatches across 24 fixture-backed cases. |
| DEV-W8-04 | evaluator accepted malformed semantic evidence by presence only | CLOSED_BY_REWORK; ACCEPTED BY INDEPENDENT REVIEW | Evaluator now validates exact effect/target entry shapes, recomputes multiset comparisons and per-target delta arithmetic, and treats semantic problems as incomplete. |
| DEV-W8-05 | deterministic/final raw export visibility | CLOSED_BY_REWORK; ACCEPTED BY INDEPENDENT REVIEW | Exactly 24 first-class `cases/<case>/final-export.json` artifacts exist, one per fixture-backed case and none for the 8 harness controls. This improves deterministic-case visibility beyond compacted case JSON. |

## 3. Accepted implementation interpretations / deviations

| id | item | status | precise disposition |
|---|---|---|---|
| DEV-W8-06 | inverse table dual-primary-key impossibility | ACCEPTED BY INDEPENDENT REVIEW | Frozen plan text requested both `inverse_id text PRIMARY KEY` and composite `PRIMARY KEY(fiber_id,episode_id,seq)`, impossible in PostgreSQL. Schema uses composite primary key plus `inverse_id NOT NULL UNIQUE`, preserving both uniqueness dimensions and the compensation-intent FK target. Not repaired further in W8. |
| DEV-W8-07 | exactly 4 CLI + 4 writer controls | ACCEPTED BY INDEPENDENT REVIEW | Plan anticipated harness controls but did not freeze exact ids. `W8-CLI01..04` and `W8-W01..04` are additive coordinator registrations, control-only, required for gate health, and never positive/adversarial P5 evidence. |
| DEV-W8-08 | W8W-02 bounded hit-clone identities | ACCEPTED AND DOCUMENTED BY INDEPENDENT REVIEW | `W8W-02-hit1..hit5` are explicitly registered implementation identities derived from the frozen fixture. They avoid collisions across bounded physical COMMIT-window attempts. W8W-02 remains the sole matrix cell/P5 row; clones are not extra cases. |
| DEV-W8-09 | PostgreSQL `commit_delay` COMMIT-window widening | ACCEPTED BY INDEPENDENT REVIEW | Victim session uses real PostgreSQL `synchronous_commit=on`, `commit_delay=100ms`, `commit_siblings=0` to widen the physical COMMIT window. It is not a mocked response; postmaster evidence shows backend killed while running `COMMIT`. |
| DEV-W8-10 | W8W-09a client pacing proxy | ACCEPTED WITH CAVEAT / RESIDUAL LIMITATION | Pacing proxy delays client-side export pacing only; SQL and row content are not modified, and a real observer backend is SIGKILLed. Caveat: target-process authentication metadata is thinner than the standard `kill.py` path, though immutable postmaster evidence independently corroborates signal 9 and recovery. |
| DEV-W8-11 | incomplete observer snapshot dominates positive rows in reconcile | ACCEPTED AS SPIKE-LOCAL SEMANTICS | Lane D narrow repair makes supplied incomplete observer retention plus `unknown_reason`/`unknown_debt_rows` produce `unknown_blocked` before positive-row adoption branches. Transparently recorded in reconcile basis. Does not define production reconciliation semantics. |
| DEV-W8-12 | protected-input hashing excludes cache-like/large binary payloads | ACCEPTED WITH RESIDUAL LIMITATION | Stable text/source/evidence-like files up to 4 MiB are hashed; 6,380 entries before/after unchanged. Very large binary/cache payloads are outside byte-identity protection. This is pragmatic spike scope, not whole-filesystem tamper proofing. |
| DEV-W8-13 | `target_delta` uses PG-resident inverse target obligations | ACCEPTED AND DOCUMENTED; RESIDUAL SPIKE LIMITATION | W8 fake external targets have no real external target table or production compensation execution. Therefore `target_delta` is defined exactly as the net delta of PostgreSQL-resident inverse target-obligation projections grouped by inverse `target_key`. It is like-for-like and independently recomputed, but it is not evidence of real external target mutation. |
| DEV-W8-14 | evaluator circularity limitation | RESIDUAL LIMITATION | Evaluator no longer trusts mere key presence or `case_pass`: it validates semantic shapes and recomputes internal multiset/delta consistency. Nevertheless it is not a complete independent semantic oracle over every raw artifact. Fresh independent review used raw final exports/crash pods directly. Future hardening can make the evaluator read and recompute more first-class artifacts itself. |
| DEV-W8-15 | scoped single-cluster exports | ACCEPTED SPIKE BOUNDARY / RESIDUAL LIMITATION | Exports are scoped to disjoint fixture identities in one scratch cluster. This is sufficient for the fixed matrix but is not unrestricted whole-cluster negative-inference evidence. |
| DEV-W8-16 | compacted runtime transcripts | RESIDUAL LIMITATION | Some verbose driver/post-lock-reread transcripts remain compacted in case JSON. Durable journal rows, raw crash-pod exports, and raw final exports preserve material row/lock/outcome evidence; full verbose transcript persistence is future hardening. |
| DEV-W8-17 | scratch/fake executor semantics | ACCEPTED SPIKE BOUNDARY | Fake executor send is counter-only, no network/provider IO. Intent/inverse/settlement content is fixture-constructed input while row lifecycle/counters are runtime-produced. This supports spike evidence but not production compensation execution. |

## 4. Gate/evidence discipline conformance

| item | result |
|---|---|
| authoritative gate | exit 0；token emitted；32/32 cases；no missing/extra cases |
| miss counters | `window_miss=0`、`kill_unverified=0`、`export_incomplete=0`、`field_incomplete=0` |
| semantic evaluator | zero semantic-problem cases |
| crash pods | complete for all 13 backend-kill cases, including W8W-02 |
| raw final exports | exactly 24, one per fixture-backed case |
| evidence writer | root 0700；137 regular files 0600；no symlinks；canonical JSON；O_EXCL/no overwrite；writer-close hashes match |
| protected inputs | unchanged before/after |
| handoff | green-only；`production_authorized=false`；`w8_release_created=false` |

## 5. Open gaps carried forward

| id | status | meaning |
|---|---|---|
| `W8-MISS-01` | OPEN | no in-backend wasm executor exists; W8 proves PostgreSQL transaction-boundary crash recovery only |
| `W8-MISS-02` | OPEN | COMMIT-in-flight committed-vs-rolled-back branch is not controllable; this run observed rolled-back/zero-row branch followed by explicit retry |
| `W8-MISS-03` | OPEN | inverse/settlement/intent/fake-send semantics are fixture-constructed, not production compensation execution |
| `W8-MISS-04` | OPEN | single backend/single postmaster scratch matrix, not concurrent multi-connection crash matrix |
| `V26-INT-MISS-01` | CARRIED OPEN | global/table freshness remains uncovered |
| `V26-INT-MISS-02` | CARRIED OPEN | deallocation/RSS evidence remains missing |
| `V26-INT-MISS-03` | CARRIED OPEN | diagnostic serialization accounting remains incomplete |
| `V26-INT-MISS-04` | PARTIALLY ADVANCED, NOT CLOSED | per-case crash pods and postmaster excerpts are a limited advance; transactional multi-file complete-summary and harness-self-crash evidence remain open |
| `V26-INT-MISS-05` | CARRIED OPEN | wasmtime post-trap/KR semantic deviation remains open |
| `W6-MISS-02` … `W6-MISS-09` | CARRIED OPEN | upstream gaps carried unchanged; W8 does not close them |

## 6. Non-authorization

This ledger and the PASSed spike do not authorize production implementation/enablement, production readiness, release creation, C1/C4/P0/P1 closure, A11b, in-backend wasm crash claims, real compensation execution, provider/network sends, multi-connection whole-cluster crash completeness, performance/RSS claims, or use of W8 scratch schema as production schema.

Any source, fixture, schema, harness, evaluator, evidence-writer, or matrix change after the reviewed run requires a fresh authoritative gate and fresh independent implementation review of the new exact hash set.
