# v26 W8 implementation review — 2026-12-08

## Verdict

**PASS**

This is a fresh independent implementation review of the reworked authoritative run `w8-20261208T052014Z-1478xfa7357`. The two blockers in the preceding FAIL review are cured in raw artifacts, and the broader frozen W8 contract is satisfied at spike scope. Residual spike limitations and documented implementation interpretations remain, but I found no remaining material noncompliance.

## Prior FAIL → rework history

The prior reviewed run `w8-20261208T043927Z-4553xb68411` remains preserved and is **not** treated as valid evidence for this verdict:

- prior matrix-summary file SHA-256 `5778f041d0c15f4d1357dcbbb1b8a9d2ec2985a35c83707b70e5a8a50d7a9fc2`;
- prior handoff SHA-256 `9900e6e53a994ac4bae1dfde118a4b14bc88832a6946600ba079d0674e2438cb`.

That run was rejected for two implementation/evidence blockers:

1. W8W-02 had no immediate crash-pod directory despite being a real COMMIT-in-flight backend-kill case.
2. Mandatory W1 common evidence was semantically malformed: effect multisets mixed inverse rows with effect rows and `target_delta` compared unlike structures rather than representing a meaningful target net delta.

The current review evaluates only the reworked source and the new authoritative run identified below. I did not rerun the gate, did not edit source/evidence/fixtures/handoff or any other document, and did not commit or push.

## Exact reviewed inputs, implementation, and run

Frozen governing artifacts, reverified byte-for-byte:

- Plan `docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md`:
  `ab5c39dd36f63d565eacd89efed2351aeb25be537645c59bfc440e27891e3246`
- Final deep-plan review `docs/reviews/v26-w8-final-deep-plan-review-2026-12-08.md`:
  `546be7101f043cd69b20dd4f1ef2b733bafc8687e2f9f8e90f28a746b4b270a0`

Reviewed implementation source hashes:

| File | SHA-256 |
|---|---|
| `v26/w8/sql/w8.sql` | `9000d2443077171f89bd80f6dafc30374a7ecdab1c859e4e97adbc3ad9ab4647` |
| `v26/w8/matrix.py` | `2b5eac734bea2636d37e1866577489fa2909ddcbd255e998c5b752a2bda3a790` |
| `v26/w8/run_checks.py` | `9878e3987ac52ef881d82afd5dc6338309df54218409422372cbdc99590a2a7c` |
| `v26/w8/harness/db.py` | `a633f7a6305db28591b5e90bf78fcd746bc2d3b8064924b2ebe65c39c81846a7` |
| `v26/w8/harness/evidence.py` | `27cda6216706e0348baecf5f420d531b73a2e5dafd6fc5b05e8f57a732174b1a` |
| `v26/w8/harness/executor.py` | `34c0cb9c33055233d50948286c75badc19c6e92aa5e0ef0a24984847647f4837` |
| `v26/w8/harness/fake_executor.py` | `11862d73ad3ce9afde1d28c33e49c2dcf4299dc35c43c17e8637b5fee0921f4c` |
| `v26/w8/harness/kill.py` | `708a6341dc36757005a9425a8998eff2419b31ea01c2bac41bbe1a64c3dca901` |
| `v26/w8/harness/observe.py` | `0989410b8784b94e4c605744195cc557f6d9067e05af4a52d63909fdfceb2e15` |
| `v26/w8/harness/pq.py` | `76fbf79d267cf133dda7e495f6357cb4dfcc810211f70162618c121994be0745` |
| `v26/w8/harness/reconcile.py` | `632eb1dd2ac46a872a1fc08469002ee57053fcade45b89021e19e5cc954fc7cd` |
| `v26/w8/harness/retire.py` | `fcabbb04226ff88d456d266bc6379931b9a37c148c1c9a0696694cb09cb344fc` |
| `v26/w8/fixtures/executions.json` | `ab9afa0dfef7b26668c050ec09a26ef31aae454d4fe0f453c1e8680538931dc4` |
| `v26/w8/fixtures/intents.json` | `9b2ab1bcddc0145ec429e83a0d5c84abe8059e36773ce1ab1c441c804a82b3b2` |
| `v26/w8/fixtures/inverses.json` | `27cb9438478b4de9bb71c85b1834d5e8c4221babd505da2f4470bb81f5f120f7` |
| `v26/w8/fixtures/pins.json` | `e7580a6a7713834336abafeb142a3b1e7bcf0870ddaa0daf258c17810c186f4d` |

The supplied `matrix.py`, `run_checks.py`, and unchanged `reconcile.py` hashes match exactly. The authoritative summary's protected-input entries also embed the same `matrix.py`/`run_checks.py` hashes, and protected-input before/after maps are identical.

Authoritative run under review:

- command: `PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w8/run_checks.py`
- exit/stdout as supplied: exit 0; `RESULT PASS` / `pass_w8_crash_matrix_spike_only_not_production` / `w8-20261208T052014Z-1478xfa7357`
- evidence root: `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/`
- matrix-summary file SHA-256: `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25`
- matrix-summary internal canonical hash, independently recomputed and matched: `e27f4d15d4e4b698caf3ce0ed31047fd6cb81ee94a07e44ba668de711cd6ea58`
- handoff `v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json` SHA-256:
  `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8`

## Inspection scope

I independently inspected the frozen plan, matrix registry/evaluator, coordinator, schema, fixtures, observer/reconcile/retire/kill/executor/evidence harness code, matrix summary, handoff, writer-close manifest, all 32 case evidence files, all crash-pod artifacts, postmaster excerpts, pre/post exports, and all raw final exports. I used the authoritative artifacts themselves rather than accepting `gate_green=true` or verdict booleans at face value.

## Verification that the prior blockers are cured

### 1. W8W-02 immediate crash-pod — cured

`cases/W8W-02/` now exists and contains exactly the required pod-shaped artifact set:

- `postmaster-log-excerpt.log` and `postmaster-log-excerpt.json`;
- `pre-export.json`;
- `post-export.json`;
- `kill-evidence.json`;
- `case-pod.json`;
- plus the later raw `final-export.json`.

The writer-close manifest records each pod artifact with `O_EXCL`, no symlink following, mode `0600`, distinct crash-pod step names, and matching SHA-256 values. File ordering is consistent with immediate persistence: postmaster/pre/post/kill/case-pod artifacts were written before the final export and before `cases/W8W-02.json`. Source inspection confirms `crash_pod(...)` is now called immediately after the successful hit and before reconcile/retry work.

The raw W8W-02 postmaster excerpt independently shows PID 2529 terminated by signal 9 while running `COMMIT`, followed by termination of other server processes, reinitialization, automatic recovery, redo, checkpoint, and readiness. The kill evidence verifies the scratch-postmaster process relationship, target window, victim/observer breakage, postmaster sequence, and fresh recovery connection. The commit-window widening is PostgreSQL `commit_delay` with synchronous commit on, explicitly not a mocked response.

The same complete pod shape and pod-before-final-before-case ordering were verified for all 13 backend-kill cases.

### 2. W1 effect multisets and target-delta semantics — cured

The reworked construction now uses exact like-for-like `w8_effect` identity projections only. I independently recomputed, for every one of the 24 fixture-backed cases:

- `observed_effect_multiset` from the raw `final-export.json` `w8_effect` rows;
- the observer export's own `multiset_projections.observed_effect_multiset` from the same raw rows;
- target-delta “after” entries from raw `w8_inverse` rows;
- expected effect multisets independently from fixture seed rows or declared runtime attempt templates, including the W8W-02 hit-clone template.

There were zero mismatches. No inverse row is laundered into an effect multiset. Expected and observed effect multisets match exactly in all 24 cases, with correct attempt selection (for example W8W-01/W8W-02 attempt 2 after `not_committed_clean_retry`, W8W-03 attempt 1 after `adopt_committed`, and seeded attempt-1 rows for W8W-09a/b).

`target_delta` is now a structured object with explicit semantics, an effect-multiset comparison, and a per-target net delta of target-obligation projections. I recomputed the final side of those target projections from raw final inverse rows for all 24 cases and the baseline side from fixture-seeded inverse rows for all 24 cases; for all 13 crash cases I also matched the baseline side against the raw pre-crash export. There were zero mismatches. Exact-zero cases such as W8W-02C, W8W-09a, W8W-09b, W8W-11, and the rejected retirement probes have zero target deltas; execution/retirement cases that genuinely add or consume inverse obligations have nonzero target deltas.

### 3. Evaluator semantic hardening — cured

`matrix.py` now contains semantic validation rather than mere key-presence checks. It requires exact effect-entry shapes, requires `table=w8_effect`, validates hashes and identity fields, recomputes the embedded effect-multiset comparison, validates per-target before/after/added/removed multiset arithmetic, status counts, multiset hashes, exact-zero consistency, and control-case not-applicable semantics. Semantic problems make a case incomplete and therefore not passing.

In the authoritative matrix evaluation, all 32 cases have zero semantic problems, zero field-incomplete cases, no missing or extra cases, and no blocking reasons. I did not rely solely on that result; the independent recomputation described above confirms the underlying raw artifacts.

### 4. W8W-02 clone identities — cured/documented

`matrix.py` now explicitly registers `w8w02_bounded_hit_clone_identities` with pattern `W8W-02-hit<index>`, indices 1–5, the exact substring-replacement derivation, and the rule that W8W-02 remains the single matrix cell and hit clones are implementation identities rather than extra cases or P5 rows. The W8W-02 case pod repeats that registration and identifies the evidence-bearing hit as `W8W-02-hit1`. The case evidence uses the clone scope openly rather than laundering it as the original fixture identity.

### 5. Twenty-four raw final exports — cured

Exactly 24 `cases/<case>/final-export.json` files exist, one for each non-control/fixture-backed case and none for the eight harness-control cases. Every final export:

- is canonical JSON, mode `0600`, hash-matched to the case evidence reference;
- has status `complete`, 11/11 tables exported, and consistent scope;
- records a fresh, enforced physical connection in a read-only repeatable-read transaction that was closed;
- independently supports the observed effect and target-delta recomputations described above.

## Broader frozen-contract verification

### Matrix registration and evaluator accounting

Verified in the authoritative registry/summary:

- exactly 32 cases, 15 families;
- class counts: 13 `backend_kill`, 6 `deterministic_no_backend_kill`, 1 `supplementary_host_kill`, 4 `adversarial_probe`, 8 `harness_control`;
- 32/32 cases observed, with no missing or extra ids;
- all seven P5 rows are satisfied with at least one positive and one adversarial passing contributor;
- no forbidden contributors are used;
- W8W-04 remains an excluded positive control outside P5 accounting;
- W8W-11 remains supplementary, `not_backend_kill=true`, P5-excluded, and unused for P5;
- all miss counters are zero;
- `dry_run=false`, `production_readiness_claimed=false`, `release_created=false`;
- 13 carried open gaps and 4 W8 open gaps remain explicit;
- handoff is `w8-green-handoff-v1`, `gate_green_pending_independent_review`, `production_authorized=false`, `w8_release_created=false`, with identical protected-input before/after hash `561864d5ec570f8c538288899ab262a63f70003560b5fec8f1d23a0fa9332fd0`.

### Evidence writer integrity

Independently verified:

- evidence root mode `0700`;
- 137 regular files, all mode `0600`;
- no symlinks;
- every `.json` file canonical byte-for-byte;
- all evidence-file hashes in writer-close match file bytes;
- writer-close records all 136 payload files plus the external handoff record; writer-close itself is the only unrecorded close artifact;
- `close_reason=matrix_green`, `write_errors=[]`, observations finalized append-only and hash-matched.

### Real SIGKILL/crash recovery evidence

The authoritative postmaster excerpts corroborate 13 real PostgreSQL backend SIGKILLs in sequence. Each of the 13 backend-kill cases has a complete pod. The 12 normal kill-path cases have verified target validation, scratch-postmaster parentage, pid disappearance, victim/observer breakage, ordered postmaster recovery evidence, and fresh recovery connections. W8W-09a's observer-backend kill is thinner but is independently corroborated by the raw postmaster excerpt: PID 2695 was terminated by signal 9 during the observer export transaction, followed by reinitialization and automatic recovery.

### Atomicity, reconciliation, and exactly-once behavior

Raw pre/post exports show exact table-hash equality and zero partial effect/receipt/inverse rows for W8W-01, W8W-02, and W8W-10-m1/m2/m3. This independently supports the midpoint atomicity contract.

Raw final exports and journal rows show:

- W8W-01/W8W-02/W8W-04/W8W-10: exactly one committed attempt-2 effect after explicit retry, exactly one reconcile row, no automatic unknown retry;
- W8W-02C: exactly one typed `idempotency_conflict` row and zero authoritative effect delta;
- W8W-03: `adopt_committed`, one effect only;
- reconcile lock order is authority first, then episode/effect/receipt/inverse/debt, with sequence and row-count evidence persisted in `w8_reconcile_journal.lock_order_json`;
- W8W-09a/b: exactly one `unknown_blocked` reconcile row and exactly one unresolved unknown debt row, with no retry/failure settlement and authoritative baseline rows preserved;
- `attempts_started_after_unknown` is zero in all case evidence.

### Retirement, DESC prefix, and close semantics

Raw final rows confirm strict descending retirement semantics:

- inverse seqs are program-order 1,2,3, while retirement consumes seq 3,2,1;
- W8W-06-k0/k1/k2 advance exactly one step from k=0/1/2 without terminal close;
- W8W-07-k3 reaches k=n=3 with empty pending suffix and exactly one terminal close receipt;
- W8W-07-positive closes without additional inverse consumption;
- adversarial duplicate/out-of-order probes are typed rejections with zero new writes;
- W8W-08 rejects redispatch before reconcile, adopts the original settle identity, and adds no retirement delta after reconcile.

### Compensation intent/send evidence

W8W-00 reaches exactly one same-attempt `dispatched` intent with exactly one fake executor send after committed dispatch. W8W-00B remains `claimed`, blocks continuation after revalidation mismatch, and has zero send. No provider/network IO is involved; the fake executor remains counter-only and is explicitly accounted as fixture semantics with runtime counter evidence.

### Host-process supplement

W8W-11 records host child return code `-9`, read-only restart rebuild, and zero PostgreSQL audit drift. It remains excluded from backend-kill and P5 accounting.

## Evaluation of the six known implementation interpretations/deviations

1. **Four CLI controls and four writer controls** — accepted. They are explicitly control-only, not P5 evidence, and all eight pass as harness controls.
2. **Composite inverse primary key plus `UNIQUE(inverse_id)`** — accepted. This necessarily resolves the frozen SQL text's impossible dual-primary-key formulation while preserving both uniqueness dimensions and the FK target.
3. **Lane D incomplete observer snapshot dominates positive rows** — accepted as spike-local semantics. W8W-09a/b transparently record positive rows under lock, incomplete/unknown observer input, `unknown_blocked`, and exactly one debt row.
4. **Protected-input hashing excludes cache-like/large binary payloads** — accepted with the known limitation. Source/evidence-like textual inputs are hashed; before/after maps are equal at 6,380 entries. Large binary/cache payloads remain outside byte identity protection.
5. **W8W-09a client pacing plus real observer-backend SIGKILL** — accepted with caveat. The proxy alters pacing only, while the postmaster log and fatal export demonstrate a real backend kill. Its process-validation metadata remains thinner than the standard kill path.
6. **W8W-02 PostgreSQL `commit_delay`** — accepted. It widens a real COMMIT window and is not a mocked response; raw evidence shows the backend died while running `COMMIT`.

Additional now-documented interpretations accepted:

- W8W-02 bounded hit clones are explicitly registered and honestly scoped.
- Because W8 uses fake external targets rather than real external target rows, `target_delta` represents the net delta of PostgreSQL-resident inverse target obligations grouped by inverse `target_key`. This is transparent in every target-delta object and appropriate to the spike's fake-target boundary; it is not evidence of production compensation execution.

## Residual limitations and open gaps

These do not block the spike verdict but must not be overclaimed:

- W8 proves PostgreSQL transaction-boundary crash recovery only; no in-backend wasm executor exists (`W8-MISS-01`).
- COMMIT-in-flight committed versus rolled-back branch is not controllable; this run observed the rolled-back/zero-row branch followed by explicit retry (`W8-MISS-02`).
- Inverse content, settlement content, intent semantics, and fake executor send semantics are fixture-constructed, not production compensation execution (`W8-MISS-03`).
- The matrix is single-backend/single-postmaster and scoped by disjoint case identities, not a concurrent multi-connection whole-cluster crash matrix (`W8-MISS-04`).
- Runtime driver transcripts in case JSON remain compacted/truncated. Durable journal rows and the new raw final exports preserve the material row/lock/outcome evidence, but not every verbose post-lock-reread comparison transcript is fully expanded in artifacts. This is an evidence-verbosity limitation, not a contradictory result; future hardening should persist complete reread transcripts or digests as first-class artifacts.
- W8W-09a's kill path has less target-process authentication metadata than the standard `kill.py` path, although the immutable postmaster chain independently corroborates the real SIGKILL and recovery.
- Carried gaps `V26-INT-MISS-01/02/03/05`, `W6-MISS-02..09`, and partial-only `V26-INT-MISS-04` remain open/carried as recorded.

No production enablement, production readiness, release creation, C1/C4/P0/P1 closure, or A11b authorization is implied.

## Fresh gate and review requirement

This PASS is bound only to the exact source hashes and authoritative run reviewed above. Any source, fixture, schema, harness, evaluator, evidence-writer, or matrix change after this review requires a fresh authoritative gate run and a fresh independent implementation review of the new exact run and hash set.
