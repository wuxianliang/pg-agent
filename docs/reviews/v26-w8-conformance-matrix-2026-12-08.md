# v26 W8 Conformance Matrix

日期：2026-12-08 · 权威 run：`w8-20261208T052014Z-1478xfa7357` · 结果：**PASS 32/32 + fresh independent implementation review PASS** · 边界：`spike_only_not_production`

## 1. 权威对象

| object | identity |
|---|---|
| frozen plan | `docs/plans/v26-w8-crash-matrix-plan-2026-12-08.md`，SHA-256 `ab5c39dd36f63d565eacd89efed2351aeb25be537645c59bfc440e27891e3246` |
| final deep-plan review | `docs/reviews/v26-w8-final-deep-plan-review-2026-12-08.md`，SHA-256 `546be7101f043cd69b20dd4f1ef2b733bafc8687e2f9f8e90f28a746b4b270a0` |
| authoritative command | `PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/w8/run_checks.py` |
| exit / stdout | `0`；`RESULT PASS` / `pass_w8_crash_matrix_spike_only_not_production` / `w8-20261208T052014Z-1478xfa7357` |
| evidence root | `v26/w8/evidence/w8-20261208T052014Z-1478xfa7357/` |
| matrix-summary file SHA-256 | `e9afb8e9b0889f299e37f7cd8d6d312c92570933091815c4e7076aeccbc29f25` |
| matrix-summary internal canonical SHA-256 | `e27f4d15d4e4b698caf3ce0ed31047fd6cb81ee94a07e44ba668de711cd6ea58` |
| handoff | `v26/w8/handoff/w8-20261208T052014Z-1478xfa7357.json`，SHA-256 `c58fba7844b0e6a9352d6da712ede645465baef6d4c54bf28f375c6ce4471af8` |
| fresh implementation review | `docs/reviews/v26-w8-implementation-review-2026-12-08.md`，PASS，SHA-256 `b0be67e700ce5d9025c43cc343058ecb0d1d9c38456962205fa663b0b050612a` |
| protected inputs | before/after identical；6,380 entries；handoff protected hash `561864d5ec570f8c538288899ab262a63f70003560b5fec8f1d23a0fa9332fd0` |
| production / release | `production_authorized=false`、`w8_release_created=false` |

除特别说明外，下文 artifact 路径均相对上述 evidence root。

## 2. Matrix accounting conformance

| requirement | authoritative result | status |
|---|---|---|
| fixed matrix 32 cases | 32/32 observed；no missing；no extra | PASS |
| class counts | 13 backend_kill；6 deterministic_no_backend_kill；1 supplementary_host_kill；4 adversarial_probe；8 harness_control | PASS |
| exact prefix families | `W8W-06` exactly k0/k1/k2；`W8W-07` exactly terminal k3 plus positive control；`W8W-10` exactly m1/m2/m3；`W8W-09` exactly a/b | PASS |
| CLI/writer controls | exactly `W8-CLI01..04` and `W8-W01..04`；control-only；never P5 contributors | PASS |
| W8W-04 | positive control，`excluded_positive_control_not_in_p5_matrix`；does not satisfy P5 rows | PASS |
| W8W-11 | supplementary，`not_backend_kill=true`，`p5_accounting=excluded`，not used as backend-kill/P5 evidence | PASS |
| miss counters | all zero：`window_miss`、`kill_unverified`、`export_incomplete`、`field_incomplete` | PASS |
| seven-part + W1 completeness | all 32 evidence objects complete；zero semantic problems | PASS |
| unknown retry discipline | `attempts_started_after_unknown=0` across case evidence | PASS |
| handoff discipline | green-only handoff；`production_authorized=false`；`w8_release_created=false` | PASS |
| writer integrity | evidence root 0700；137 regular files all 0600；no symlinks；canonical JSON；writer-close hashes match | PASS |

## 3. Plan window/case conformance

`P` = positive evidence，`A` = adversarial/counterexample evidence，`C` = control，`S` = supplementary。许多 crash cases intentionally provide both positive recovery evidence and adversarial crash evidence; the table marks their primary window role plus how the matrix uses them.

| plan item / case | role | exact evidence artifacts | result |
|---|---|---|---|
| §4 W8W-00 pre-dispatch kill | backend kill；P/A for double-send and backend-crash residue | `cases/W8W-00.json`；`cases/W8W-00/case-pod.json`；`pre-export.json`；`post-export.json`；`kill-evidence.json`；`postmaster-log-excerpt.json/.log`；`final-export.json` | PASS — same execution/attempt continuation，exactly one fake send，no new intent |
| §4 W8W-00B revalidation blocked | backend kill adversarial variant | same pod shape under `cases/W8W-00B/` plus `cases/W8W-00B.json` and `final-export.json` | PASS — revalidation mismatch blocks continuation；zero send |
| §4 W8W-01 pre-commit execution kill | backend kill；P/A duplicate-effect/lost-inverse/backend-residue | `cases/W8W-01.json`；complete pod under `cases/W8W-01/`；`final-export.json` | PASS — zero partial rows before reconcile；`not_committed_clean_retry`；exactly one explicit attempt-2 effect |
| §4 W8W-02 COMMIT in-flight kill | backend kill；P/A unknown retry/duplicate/backend residue | `cases/W8W-02.json`；`cases/W8W-02/postmaster-log-excerpt.json/.log`；`pre-export.json`；`post-export.json`；`kill-evidence.json`；`case-pod.json`；`final-export.json` | PASS — real COMMIT-window hit `W8W-02-hit1`；pod persisted immediately；zero rows after kill；explicit retry only；no auto retry |
| §4 W8W-02C idempotency conflict | deterministic adversarial | `cases/W8W-02C.json`；`cases/W8W-02C/final-export.json` | PASS — typed `idempotency_conflict`；zero authoritative effect/target delta；no retry |
| §4 W8W-03 positive commit/reconcile | deterministic positive | `cases/W8W-03.json`；`cases/W8W-03/final-export.json` | PASS — positive commit adopted as `adopt_committed`；exactly one effect |
| §4 W8W-04 explicit SQL rollback positive control | positive control，P5-excluded | `cases/W8W-04.json`；`cases/W8W-04/final-export.json` | PASS — forced receipt failure rolled back atomically；explicit attempt-2 success；not used for P5 |
| §4 W8W-05 post-commit/pre-retire durability | backend kill；P/A replay/backend residue | `cases/W8W-05.json`；complete pod under `cases/W8W-05/`；`final-export.json` | PASS — committed history durable；retirement resumes only at x1 |
| §4 W8W-06-k0 retirement pre-commit kill | backend kill；P/A DESC prefix/backend residue/lost inverse | `cases/W8W-06-k0.json`；complete pod；`final-export.json` | PASS — from k=0 exactly one next-inverse consumption；no terminal close |
| §4 W8W-06-k1 retirement pre-commit kill | backend kill；P/A DESC prefix | `cases/W8W-06-k1.json`；complete pod；`final-export.json` | PASS — prefix advances k1→k2 exactly once；pending suffix shape exact |
| §4 W8W-06-k2 retirement pre-commit kill | backend kill；P/A DESC prefix | `cases/W8W-06-k2.json`；complete pod；`final-export.json` | PASS — prefix advances k2→k3 exactly once；no extra consumption case |
| W8W-06-k0-out-of-order probe | adversarial probe | `cases/W8W-06-k0-out-of-order.json`；`final-export.json` | PASS — typed rule rejection；zero writes；strict DESC order preserved |
| W8W-06-k1-duplicate probe | adversarial probe | `cases/W8W-06-k1-duplicate.json`；`final-export.json` | PASS — duplicate consumption blocked/typed；zero writes |
| W8W-06-k1-out-of-order probe | adversarial probe | `cases/W8W-06-k1-out-of-order.json`；`final-export.json` | PASS — out-of-order consumption blocked/typed；zero writes |
| W8W-06-k2-duplicate probe | adversarial probe | `cases/W8W-06-k2-duplicate.json`；`final-export.json` | PASS — duplicate consumption blocked/typed；zero writes |
| §4 W8W-07-k3 terminal close-window kill | backend kill；P/A terminal close | `cases/W8W-07-k3.json`；complete pod；`final-export.json` | PASS — k=n terminal prefix stable；exactly one close receipt；no x[n+1] consumption |
| §4 W8W-07-positive | positive control/case | `cases/W8W-07-positive.json`；`final-export.json` | PASS — deterministic terminal close exactly once；no inverse consumption |
| §4 W8W-08 settle-COMMIT response loss | deterministic adversarial/positive reconcile | `cases/W8W-08.json`；`final-export.json` | PASS — re-dispatch rejected before reconcile；original identity adopted；zero retirement delta after reconcile |
| §4 W8W-09a observer-export backend kill | backend kill adversarial unknown retention | `cases/W8W-09a.json`；complete pod under `cases/W8W-09a/`；`final-export.json` | PASS — real observer backend SIGKILL；incomplete export dominates；exactly one `unknown_blocked` reconcile and one unresolved debt row |
| §4 W8W-09b truncated completeness proof | deterministic adversarial unknown retention | `cases/W8W-09b.json`；`final-export.json` | PASS — incomplete retention proof；exactly one `unknown_blocked` reconcile and one unresolved debt row；authoritative target/effect zero delta |
| §4 W8W-10-m1 midpoint kill after effect before receipt | backend kill adversarial atomicity | `cases/W8W-10-m1.json`；complete pod；`final-export.json` | PASS — pre/post crash exports exact；zero partial rows；not-committed reconcile；one explicit retry |
| §4 W8W-10-m2 midpoint kill after effect/receipt before inverse | backend kill adversarial atomicity | `cases/W8W-10-m2.json`；complete pod；`final-export.json` | PASS — all-or-nothing rollback proved；one explicit retry |
| §4 W8W-10-m3 midpoint kill after first inverse before second | backend kill adversarial atomicity | `cases/W8W-10-m3.json`；complete pod；`final-export.json` | PASS — all-or-nothing rollback proved；one explicit retry |
| §4 W8W-11 host-process kill supplement | supplementary only | `cases/W8W-11.json`；`cases/W8W-11/final-export.json` | PASS — child exit `-9`；read-only restart rebuild；zero PG/audit drift；P5/backend-kill excluded |
| CLI controls W8-CLI01..04 | harness controls | `cases/W8-CLI01.json` … `cases/W8-CLI04.json` | PASS — unexpected positional/unknown option/help/extra args rejected before side effects under strict no-CLI contract |
| Writer controls W8-W01..04 | harness controls | `cases/W8-W01.json` … `cases/W8-W04.json` | PASS — O_EXCL overwrite preservation，symlink/path escape rejection，secret-scan rejection，permissions/canonical writer behavior |

## 4. P5 counterexample coverage rows

The matrix evaluator required at least one passing positive and one passing real adversarial contributor in every row. Exact passing contributor sets from the authoritative summary:

| P5 vector | positive contributors | adversarial contributors | status |
|---|---|---|---|
| duplicate effect | `W8W-03`、`W8W-01`、`W8W-02` | `W8W-02C`、`W8W-02`、`W8W-08`、`W8W-09a`、`W8W-09b` | PASS |
| duplicate compensation / double-send pre-dispatch | `W8W-00` | `W8W-00`、`W8W-00B` | PASS |
| lost receipt/inverse | `W8W-01`、`W8W-06-k0`、`W8W-06-k1`、`W8W-06-k2` | `W8W-10-m1`、`W8W-10-m2`、`W8W-10-m3`、`W8W-06-k0`、`W8W-06-k1`、`W8W-06-k2` | PASS |
| unknown automatic retry | `W8W-02`、`W8W-08`、`W8W-09a`、`W8W-09b` | `W8W-08`、`W8W-09a`、`W8W-09b`、`W8W-02` | PASS |
| half-written effect/receipt | `W8W-10-m1`、`W8W-10-m2`、`W8W-10-m3` | `W8W-10-m1`、`W8W-10-m2`、`W8W-10-m3` | PASS |
| replay/rebuild divergence incl idempotency conflict and DESC order | `W8W-03`、`W8W-05`、`W8W-07-positive` | `W8W-02C`、all four W8W-06 probes、`W8W-06-k0/k1/k2`、`W8W-07-k3` | PASS |
| backend crash residue | `W8W-00`、`W8W-05`、`W8W-06-k0/k1/k2`、`W8W-07-k3` | `W8W-00`、`W8W-00B`、`W8W-01`、`W8W-02`、`W8W-05`、`W8W-06-k0/k1/k2`、`W8W-07-k3`、`W8W-09a`、`W8W-10-m1/m2/m3` | PASS |

`W8W-04`、`W8W-11`、CLI controls、writer controls are not used as minimum P5 evidence.

## 5. Evidence-integrity conformance

| requirement | exact artifact/result | status |
|---|---|---|
| immediate crash pods | all 13 backend-kill cases have complete `cases/<case>/` pods with postmaster excerpt JSON+log, pre/post exports, kill evidence, case pod | PASS |
| W8W-02 pod | `cases/W8W-02/` has the complete pod shape; file order is pod before final export before case evidence | PASS |
| raw final exports | exactly 24 `cases/<case>/final-export.json` files, one per fixture-backed case, none for 8 controls | PASS |
| fresh exports | final exports are complete 11/11-table read-only repeatable-read snapshots on fresh physical connections | PASS |
| W1 effect multiset | independent review recomputed observed effect multisets from raw final exports for all 24 fixture-backed cases; zero mismatches; no inverse rows in effect multisets | PASS |
| target delta | independent review recomputed target-obligation projections from raw inverse rows and fixture/crash baselines; zero mismatches; exact-zero cases zero as contracted | PASS |
| atomicity | W8W-01/W8W-02/W8W-10 pre/post crash exports exact with zero partial effect/receipt/inverse rows | PASS |
| postmaster evidence | 13 real backend signal-9 terminations corroborated by immutable postmaster excerpts and recovery chains | PASS |
| authority-first locks | reconcile/execution/retirement lock evidence records authority first followed by canonical episode/effect/receipt/inverse/debt order as applicable | PASS |
| evidence writer | root 0700；137 regular files 0600；no symlinks；O_EXCL/no overwrite；secret scan；canonical JSON；writer-close hash validation | PASS |
| protected inputs | 6,380 before/after entries identical | PASS |

## 6. Superseded history boundary

Prior run `w8-20261208T043927Z-4553xb68411` was FAIL-reviewed for missing W8W-02 crash pod and malformed W1 multiset/target-delta semantics. It remains preserved only as superseded rework history. This conformance matrix does not use it as valid PASS evidence.

## 7. Open gaps and non-authorization

Open gaps remain exactly as registered: `W8-MISS-01..04` open; `V26-INT-MISS-01/02/03/05` and `W6-MISS-02..09` carried open; `V26-INT-MISS-04` only partially advanced, not closed.

This matrix does not authorize production implementation/enablement, production readiness, C1/C4/P0/P1 closure, A11b, release creation, in-backend wasm crash claims, real compensation execution, or multi-connection whole-cluster crash completeness.
