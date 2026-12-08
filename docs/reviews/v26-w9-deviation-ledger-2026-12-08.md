# v26 W9 Deviation Ledger — 2026-12-08

## Boundary

This ledger records W9 implementation deviations, red-run history, accepted interpretations, and residual limits. It does not close upstream gaps, authorize production implementation, approve C1/C4/P0/P1, or create a W9 release.

Governing plan: `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md`, SHA-256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2`.

Final accepted run: `w9-20261208T101528Z-repair3`, consistency gate PASS, independent implementation Review PASS.

## Red-run history and repairs

| Run | Result | Blocking defect | Repair | Disposition |
|---|---|---|---|---|
| `w9-20261208T180000Z-laned7x9a1f2` | RED, exit 1 | Lane E final source pins dropped protected non-file/missing entries; W9 generated inventory/pin artifacts were absent from the hash catalog. | Lane E now emits every Lane A entry with truthful `present`/`missing`/`non_file` availability and null hashes where appropriate, and catalogs current W9 source/generated artifacts while excluding evidence/handoff/dry/pycache. | Preserved unchanged; not acceptance evidence; no handoff. |
| `w9-20261208T101250Z-repair1` | RED, exit 1 | Lane C `lane_a_baselines` refs for `baseline-inventory.json` and `baseline-source-pins.json` had hashes but no byte counts. | Lane C debt delta now includes exact `bytes` for both baseline refs. | Preserved unchanged; not acceptance evidence; no handoff. |
| `w9-20261208T101412Z-repair2` | RED, exit 1 | Re-running the idempotent debt builder returned `already_present` with before==after, losing the true pre-addendum baseline hash/bytes. | `append_addendum_once` now verifies the exact addendum suffix, reconstructs the pre-addendum prefix, and reports original before hash/bytes plus final after hash/bytes even when already present. | Preserved unchanged; not acceptance evidence; no handoff. |
| `w9-20261208T101528Z-repair3` | PASS, exit 0 | None. | Final source/run independently reviewed. | Sole accepted W9 authoritative run; handoff present. |

All three red evidence directories remain byte-preserved. No red run was overwritten, recycled, or cited as final acceptance evidence.

## Accepted implementation interpretations

| ID | Interpretation | Rationale / bound | Status |
|---|---|---|---|
| W9-DEV-01 | Lane D was completed directly by the coordinator after two delegated Lane D sessions stalled without substantive files. | The coordinator remained within Lane D-owned paths and used Lane B/C machine contracts plus executable validation. No cross-lane or historical writes. | Accepted; disclosed in implementation Review. |
| W9-DEV-02 | A pre-gate README scaffold was created so validator check 15 could enforce mandatory decision/next-step links; Lane F updated it after Review. | The plan requires README links before gate and final run/status metadata after Review. The two-step lifecycle satisfies both without placeholder PASS claims. | Accepted with closeout-only hash delta below. |
| W9-DEV-03 | Protected directory and missing-root entries are represented as non-hashable source-pin entries with truthful availability and null hash/bytes. | Fabricating hashes would be false evidence. The validator checks path type/existence and protected-manifest status instead. | Accepted; independently reviewed. |
| W9-DEV-04 | W9 source/generated artifacts are added to the gate-time hash catalog, excluding evidence, handoff, dry diagnostics, and bytecode caches. | Required so package artifact refs resolve to exact current bytes without making the run self-referential. | Accepted; independently reviewed. |
| W9-DEV-05 | Stable-ID references such as `verdict.json#/P1` and gap/debt IDs are normalized by supplied validators. | This is the plan's machine-index convention; naive RFC 6901 consumers need the supplied normalizers. | Accepted interoperability caveat. |
| W9-DEV-06 | Summary persists aggregate check counts rather than 19 per-check rows. | All 19 check implementations and the complete package were independently inspected; the review did not rely on the token alone. | Accepted non-blocking limitation. |
| W9-DEV-07 | Placeholder and circular-reference fail-closed behavior has no dedicated named fixture ID. | Actual checks reject `TBD`, self/two-node dependency cycles, and authorization-bearing text; behavior was verified by code inspection and in-memory probes. | Accepted non-blocking coverage observation. |

## Closeout-only README delta

The authoritative gate and independent Review pinned the pre-gate README scaffold at SHA-256 `ac3b5cee1b1c1cd865a1fc681e95c5cd41d546e0b5fae7fad397558b01a29a39`.

After Review PASS, `v26/w9/README.md` was updated with final run ID, result, hashes, counts, links, and closeout status as required by plan §12.1. Its closeout SHA-256 is `4e4d5477669bf5622477bb35ca5bfc62f9581d71863908e2cab3f1648fba0d66`.

This is a disclosed closeout-only metadata delta. The old gate-time hash validates the reviewed scaffold, not the newly edited README bytes. Reviewed evidence, verdict, decisions, next steps, source pins, and handoff were not altered. No authoritative gate rerun was performed after this documentation-only update.

## Residual deviations and open gaps

| ID | Residual item | Status |
|---|---|---|
| W9-RES-01 | W3 R01-R05 comparator defects and the 065150/065602 provenance mismatch remain open/contested. | Open; P2 remains conditional/low confidence. |
| W9-RES-02 | W4-MISS-17/18 literal successful-holder × seal-scanner overlap remains unproven; only the adjudicated drain-chain substitution supports spike P3. | Open; P3 remains conditional. |
| W9-RES-03 | W6-MISS-02..09 remain open, including host imports/WASI, PostgreSQL integration, performance/runtime/fingerprint restrictions, other frontends, and independent toolchains. | Open; P4 remains conditional. |
| W9-RES-04 | V26-INT-MISS-01..05 remain open/partial; V26-INT-MISS-04 is only partially advanced. | Open. |
| W9-RES-05 | W8-MISS-01..04 remain open; W8-MISS-02 is a confirmed missing probe because the COMMIT-in-flight committed branch was not hit. | Open; P5 remains conditional. |
| W9-RES-06 | W9-MISS-01..05 remain open: no upstream runtime rerun, incomplete W2/W3 process history, uneven independent-review coverage, contested W3, and no production conversion. | Open. |
| W9-RES-07 | Five generic `*-FVC-PRODUCTION-BOUNDARY` recommendations cite lane-specific red/defect artifacts rather than a dedicated production-design source. | Non-blocking rationale-specificity limitation; actions remain bounded and source-traceable. |
| W9-RES-08 | Integration debt D1-D5 and all 28 formal-version decisions remain unanswered. | Deliberately deferred to formal version. |
| W9-RES-09 | The generated human verdict contains trailing spaces on empty-list rendering lines (`gap_refs:`, `debt_refs:`, `verdict_refs:`, `proposition_refs:`). | Non-semantic documentation whitespace; reviewed verdict bytes were not altered after Review, and the authoritative gate/review remain bound to the recorded hash. |

## Non-authorizations

No production readiness, production implementation authority, W9 release, C1/C4/P0/P1 approval, upstream W2-W8 rerun, network/provider use, DuckDB use, dependency installation, migration, or deployment is authorized by this ledger or the W9 handoff.
