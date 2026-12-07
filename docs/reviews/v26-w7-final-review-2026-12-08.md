# v26 W7 Final Implementation Independent Review

日期：2026-12-08

## Exact source and authoritative run reviewed

- Plan: `docs/plans/v26-w7-e2e-fiber-chain-plan-2026-12-08.md` — 318 lines; SHA-256 `9cd2e3a4cbb2820ad99eda055dac0b1a412e2c9f74cd804bdc0e05237b22b597`, unchanged from the amended plan-review baseline.
- Plan review: `docs/reviews/v26-w7-amended-deep-plan-review-2026-12-08.md`.
- Prior FAIL reviews: `docs/reviews/v26-w7-implementation-review-2026-12-08.md` and `docs/reviews/v26-w7-remediation-review-2026-12-08.md`.
- Authoritative run: `w7-20261207T190913Z-92515x722662`.
- Evidence: `v26/w7/evidence/w7-20261207T190913Z-92515x722662/`.
- Summary SHA-256 independently recomputed: `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249`; it matches both the supplied digest and the handoff.
- Handoff: `v26/w7/handoff/w7-20261207T190913Z-92515x722662.json`.
- Observed result: `PASS`, 44/44, `engine_new_count=1`, `protected_inputs_stable=true`, `invalid_budget_preflight.status=pass`, `production_authorized=false`, `w7_release_created=false`.

This was a source/evidence review only. I did not implement W7 and did not run the authoritative gate, Cargo commands, PostgreSQL operations, or any evidence-producing command. I modified no source, plan, evidence, or handoff. This review file is the only file written.

## Verdict

**PASS**

Closeout may proceed for this exact source and run only. All five prior blockers are closed. This PASS remains spike-only and does not authorize production implementation or enablement, C1/C4 approval, P0 production PostgreSQL integration, P1 host imports/WASI, contract upgrade, a W7 release, or any of the carried-open performance/RSS/platform/compiler/crash claims.

## Prior blocker disposition

### B1 — CLOSED: output oracles/mapping and byte comparisons

- `v26/w7/run_checks.py:194-205` resolves every declared intermediate/final oracle and compares actual output bytes, not hashes alone.
- `v26/w7/run_checks.py:245-258` resolves fixture base64/hex references.
- The P06/P08 fixture mapping is corrected: P06 selects boundary16 and P08 selects simd32. Independent byte comparisons matched every declared positive intermediate/final oracle in this run:

| Case | Actual/declared output SHA-256 |
|---|---|
| W7-P01 | `30f965a891b506caa8b91bcda6702009a4d09eb2588bc71b710e2f0fa836885e` |
| W7-P02 | `6d43d77b6e830a6341fc30980bb314efaca25e2ea499e75fb04b48c9763beed8` |
| W7-P05 | `2189b0f98ff7db6eb7b3a98f95a27d9748d68e89bb18202b249305db8871d295` |
| W7-P06 | `4380809b5dfc2dbbed6e979488dfc65b1325006465a9d2190981cb7577650f9a` |
| W7-P08 | `61e468846c992b3068a9b6161d7c43c03d65265a8beadf6ed423eccb4abee158` |

The declared basic intermediate oracle also matches immutable W6 `v26/w6/corpus/expected/C16a.c17.bin` byte-for-byte (`04e0d9b128cad9a3f80036059de820b1b078d41929e273afae6c64b227133c2e`). The previous P06/P08 exchange and P01/P02/P05 disagreements are gone.

### B2 — CLOSED: W3 invalid-budget pre-guest dependency

- `v26/w7/run_checks.py:419-438` records W3 handoff/summary/source hashes, labels historical W3 result non-authoritative, and now maps `invalid_budget_before_guest` to internal probe `W7-INVALID-BUDGET-PREFLIGHT`.
- `v26/w7/run_checks.py:476-491` injects malformed `budget_context.fuel_limit="invalid"`, requires exit 2 plus exact `invalid_budget_context` / `request_validation`, persists the observation, and fails closed otherwise.
- The rejection occurs in `ChainRequest::parse` during batch parsing (`v26/w7/src/main.rs:83-95`, `v26/w7/src/model.rs:322-343`) before `execute_chain_batch` can create the Engine (`v26/w7/src/main.rs:203-205`; `v26/w7/src/chain.rs:610-613`). Thus no Store, Instance, or guest call can occur on this path.
- Fresh `invalid-budget-preflight.json` records `guest_calls=0`, `store_created=false`, `instance_created=false`, the exact code/stage, and the actual command/error bytes. Its independently recomputed SHA-256 `d82b6a54cbb354aa8d2c66cc386ee2da39fe533519830bcbd79f323d7fe6ce5c` matches the summary link at `v26/w7/run_checks.py:851`.
- `w3-preflight.json` is also summary-linked at `v26/w7/run_checks.py:850`; its hash `96f335b85fda2b8e863aba662bb9e2fcbf15fb7298d28f8d510d659b323f988e` matches the summary.

### B3 — CLOSED: explicit post-commit unknown/reconciliation

- `v26/w7/run_checks.py:691-722` explicitly models loss of the transport response after SQL commit, discards that response, queries the original execution ID, reconciles the committed receipt/envelope identity, checks exactly one effect and one receipt, and evaluates all W7-L08 assertions without re-executing the guest.
- Fresh W7-L08 evidence persists `fault=transport_unknown_after_commit`, `response_discarded=true`, original execution ID, reconciled receipt ID/envelope SHA-256, `auto_retry_count=0`, `guest_calls=2`, and effect/receipt counts `1/1`.
- As in the remediation review, the separate boolean `reconcile_original_execution_id` is constructed for evaluation at `v26/w7/run_checks.py:718` but not copied into the case's top-level observation object. The underlying original-ID query, exact-one receipt, reconciled identities, and 1/1 counts are persisted. This remains a non-blocking evidence-shape limitation, not a missing reconciliation or retry.

### B4 — CLOSED: exact IDs, assertions, CLI observations, and named controls

- `v26/w7/run_checks.py:820-828` enforces 44 results, unique IDs, and exact equality between result IDs and matrix IDs.
- Independent reconciliation found exactly 44 matrix cases, 44 case files, and 44 harness-log results; all IDs match exactly and all recorded statuses are `pass`.
- `v26/w7/run_checks.py:769-784` now queries effect/receipt totals before and after each CLI control, constructs all six declared observations, calls `evaluate_assertions`, and persists those observations. The four CLI cases contain all 24 assertions with zero DB deltas.
- The named controls remain real and persisted:
  - W7-W02: relative-parent, absolute, and symlink-child probes (`v26/w7/run_checks.py:371-391`).
  - W7-L07: replay under `sandbox-exec` with registry/W6 artifact/cwasm read denial (`:317-331`, `:644-685`); projection equals W7-L05.
  - W7-F04: per-fault backend survival and residual observations, followed by a final positive 1/1 commit (`:734-767`).
  - W7-CLI02: duplicate `$.attempt`, confirmed by the parser diagnostic (`:338-343`).
  - W7-CLI04: exact `raw_mode_rejected` class (`:346-358`, `:777-781`).
  - W7-F03: trap response plus fresh committed retry, three guest attempts, and disjoint Store/Instance identities (`:497-554`, `:597-623`).
- The matrix declares 303 assertions. Independent evaluation against persisted observations reproduced the gate's pass results, including all CLI assertions; W7-L08's derived reconciliation boolean is the evidence-shape note described under B3.

### B5 — CLOSED: persisted protected maps, SQL rollback observations, protected output contract

- `v26/w7/run_checks.py:812-815` persists canonical `before`, `after`, `path_set`, and `equal` records and fails closed on inequality.
- Fresh `protected-inputs.json` contains 49 paths with identical before/after path sets and matching `length_bytes`/`sha256` records; every entry is equal. All 49 summary `source_hashes` independently match current bytes and equal the protected `after` map.
- The prior non-blocking omission is fixed: `v26/w7/fixtures/output-commitment-v1.json` is now in the protected path set (`v26/w7/run_checks.py:403-416`), so W7-W04's `contract_hash_stable` observation is non-vacuous.
- W7-L02/L03 persist the injected SQL fault and both post-rollback row counts (`v26/w7/run_checks.py:555-565`); fresh evidence records zero effects and zero receipts for both injections.

## Other required checks

| Area | Result | Evidence |
|---|---|---|
| Host-mediated invoke / no host imports | PASS | `v26/w7/src/chain.rs:448-515` performs sequential host A→B execution; `:277-301` delegates each step to the zero-import integration adapter. The only W7 `Linker`/reuse construction is inside the explicitly unsafe negative-control test (`:758-833`), not execution authorization. Lifecycle and runtime evidence report `host_imports=false`; nonzero nesting and host-SQL budgets are rejected (`v26/w7/src/model.rs:283-297`). |
| Self-contained replay | PASS | `v26/w7/src/ledger.rs:306-405` consumes only Receipt + Envelope and rederives commitments/identity without registry, current pin, filesystem, clock, guest, or ledger access. `v26/w7/sql/w7.sql:58-81` is a non-updatable receipt/envelope-only projection. Fresh L05/L06/L07 projections are valid and add zero effects/receipts/guest calls. |
| Pin authority / ordered chain-set digest | PASS | Authority is separate from request bytes (`v26/w7/src/main.rs:83-95`). `v26/w7/src/pin.rs:6-44` fails closed on identity mismatch, epoch zero, inactive status, and ordered A/B digest mismatch. Independent recomputation matched all fixture pin digests to canonical `artifact_digests:[A,B]` plus `v26-w7-chain-artifact-set-v1`. |
| One Engine / fresh instances / duplicate semantics | PASS | `v26/w7/src/chain.rs:610-658` creates one HostRuntime per batch and rejects a committed duplicate before guest execution. Fresh committed response records share one engine ID/PID/start token and `engine_new_count=1`; their 28 Store IDs and 28 Instance IDs are unique. W7-F03's retry adds fresh identities disjoint from the trapped attempt. Failed attempts do not enter the committed-execution set. |
| Atomic SQL / inverse exclusion | PASS | `v26/w7/run_checks.py:132-168` wraps effect+receipt inserts in one transaction with rollback. `v26/w7/sql/w7.sql:23-52` enforces identity uniqueness/FKs; `:83` explicitly excludes inverse ledger/replay. Fresh L02/L03 rollback and L04 bypass observations are persisted. |
| Open gaps | PASS | Summary and handoff retain all 13 gaps (`V26-INT-MISS-01..05`, `W6-MISS-02..09`) without promoting them to pass. Production catalog/executor, host imports, performance/RSS, fingerprint, toolchain independence, crash evidence, and related gaps remain open. |
| Handoff truthfulness | PASS | Handoff status is `gate_green_pending_independent_review`; its summary hash matches. Summary and handoff both state `production_authorized=false` and `w7_release_created=false`. No production/C1/C4/P0/P1/W7-release authority is claimed. |
| Evidence writer | PASS | O_EXCL, mode 0600, symlink/path confinement, and secret scanning remain implemented (`v26/w7/harness/evidence.py:45-104`). Fresh run directory is 0700; summary and handoff are 0600. |
| Prior run preservation | PASS | Both prior run directories still contain 44 case files. Their preserved handoffs still match their own summary hashes: `b8b7c3acb9ff707f30a51f3f0fc373ce61974829c5ba677ef65f09c7266d37b3` and `be9f7d14a4551132633800723df8a7f6b2032b2f86f28c77a4e372ff64a4f5ad`. Neither prior run nor handoff was rewritten. |
| Unrelated dirty files | PASS for this review | Existing dirty/untracked paths outside W7 remain outside the fresh summary/handoff and were not modified. Nothing is staged. No closeout, commit, or push was performed. |

## Closeout disposition

Closeout may proceed for `w7-20261207T190913Z-92515x722662` under summary SHA-256 `094440ed5c4cad5f59cd69c98531569194b45ce84dec8fe0faa5a0a5c9204249` only. Preserve all three runs and all three handoffs unchanged. Any source change requires a fresh authoritative run and a fresh exact-source/run review.

**Final verdict: PASS**

Review file: `docs/reviews/v26-w7-final-review-2026-12-08.md`
