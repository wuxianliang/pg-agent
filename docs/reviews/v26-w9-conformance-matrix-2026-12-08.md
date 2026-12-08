# v26 W9 Conformance Matrix — 2026-12-08

## Scope and result

Governing plan: `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md`, SHA-256 `32634962d913a80afc88cefbaed3ce0d1cea5effeebebff8b17c2aa42e1ad0f2`, 729 lines.

Final authoritative run: `w9-20261208T101528Z-repair3`. Result: **PASS**, 19/19 checks, token `pass_w9_feasibility_handoff_consistency_spike_only_not_production`. Independent implementation Review: **PASS** (`docs/reviews/v26-w9-implementation-review-2026-12-08.md`, SHA-256 `ed31ba97e65107bb9226f05777b32645b0f197ebee0039ced2f887f6bf549179`).

This matrix records implementation/evidence consistency at spike scope. It is not production readiness, release approval, or formal-version design authorization.

## Requirement-to-evidence matrix

| Plan requirement | Implementation / evidence | Verification | Status |
|---|---|---|---|
| §0 objective and spike-only posture | `v26/designs/feasibility-verdict-2026-12-08.md`; `v26/w9/evidence/w9-20261208T101528Z-repair3/verdict.json`; handoff flags | Human and machine verdicts explicitly deny production/release/C1/C4/P0/P1 authority; handoff has `production_authorized=false`, `w9_release_created=false`. | PASS |
| §1 scope and path authority | New `v26/w9/**`; one new `v26/designs/feasibility-verdict-2026-12-08.md`; append-only `v26/integration-debt.md` | Review found no W2-W8/contracts/existing-design/root mutation by W9; unrelated dirty files remain unstaged. | PASS |
| §2 source hierarchy and contradiction handling | Lane A `inventory/generated/baseline-source-pins.json`; Lane B `mapping/generated/contradiction-annotations.json` | 6,259 protected Lane A entries; 11 contradictions preserved open; exact source hashes recomputed. | PASS |
| §3 evidence inventory baseline | Lane A `baseline-inventory.json`, `baseline-source-pins.json` | 6,259 entries: 6,255 files plus three non-file directories and one missing W2 handoff root; no fabricated hashes. | PASS |
| §4 controlled verdict method | Lane B `evidence-map.json`; Lane D `verdict/generated/lane-d-verdict-input.json`; final `verdict.json` | Exactly P1-P5; categories assigned only after machine map; controlled vocabularies enforced by checks 2-4. | PASS |
| §5 P1-P5 evidence matrix | Final `verdict.json` and human verdict §Proposition adjudications | P1 `feasible_spike_only`; P2-P5 `conditionally_feasible_spike_only`; each has positive/adversarial/counterevidence refs and proof limits. | PASS |
| §6 failure/contradiction register | Final `failure-register.json`, `contradiction-annotations.json` | 81 failure entries; all 69 Lane A runs represented; W3/W4/W6/W7/W8 limitations preserved. | PASS |
| §7 open-gap registry | Final `open-gap-registry.json` | 22 non-closed gaps: carried W6/V26-INT/W8 gaps plus W9-MISS-01..05; no pass-by-citation. | PASS |
| §8 D1-D5 finalization | `v26/w9/debt/generated/integration-debt-delta.json`; final run copy; `v26/integration-debt.md` addendum | D1-D5 original questions preserved; 28 formal-version decisions deferred; W7/W8 implications recorded; append prefix/hash/bytes verified. | PASS |
| §9 handoff package contract | Final `index.json`, `verdict.json`, `decisions.json`, `next-steps.json`, `summary.json`, handoff, human verdict, README | All required files present; machine/human/index parity verified across 40 decisions and 47 recommendations. | PASS |
| §9.3.1 actual decision log | Final `decisions.json`; human `## W9 Decision Log` | 40 stable-ID decisions; actual verdict/evidence/gap/debt/scope judgments, not planning log; source refs and non-authorizations present. | PASS |
| §9.3.2 recommended next steps | Final `next-steps.json`; human `## Recommended Next Steps` | 47 recommendations: 42 formal-version prerequisites + 5 optional follow-ups; 28/28 debt decisions and 14/14 verdict conditions covered. | PASS |
| §10 path-exclusive lanes | `inventory/`, `mapping/`, `debt/`, `handoff/`, `verdict/`, `validate/`, `run_checks.py` | Lane ownership preserved; coordinator directly completed Lane D after two stalled delegations; no cross-lane historical writes. | PASS |
| §11 validator/gate | `v26/w9/run_checks.py`; `v26/w9/validate/**` | 19 checks wired; positive fixture 19/19; 19 negative mutations + missing-Lane-D preflight fail closed. | PASS |
| §11 dry-run containment | `v26/w9/.build/w9-dry-evidence/**` | Dry runs write only diagnostic subtree; no authoritative token; excluded from evidence/summary/handoff/source pins/audit/staging. | PASS |
| §11 hash/source-pin integrity | Final `source-pins.json`; `validate/materialize.py`; `validate/checks.py` | 6,302 final pins; 6,298 present files rehashed; missing/non-file entries truthful; 996 artifact refs resolved with zero unexpected mismatches. | PASS |
| §11 integration-debt append integrity | `debtlib.py` append-result; final `source-pins.json` | Original 7,900-byte prefix hash `614524…babf`; final 29,666-byte hash `a1ca24…4612`; exact suffix and single marker verified. | PASS |
| §12 independent Review | `docs/reviews/v26-w9-implementation-review-2026-12-08.md` | Fresh independent Review PASS on exact final source/run; all 19 check implementations inspected. | PASS |
| §12 closeout | `v26/w9/README.md`; this matrix; `docs/reviews/v26-w9-deviation-ledger-2026-12-08.md` | Written only after gate green + Review PASS; README post-review metadata delta disclosed. | PASS |
| §12 per-path audit and commit discipline | Final staged path audit and milestone commit | 62 milestone paths audited: W9 plan/reviews/source/final evidence/handoff plus the authorized new verdict and debt addendum; dry diagnostics, pycache, prior red runs, and unrelated dirty files excluded. | PASS |
| §1/§12 non-authorizations | README, verdict, decisions, next steps, handoff, review | No production readiness, W9 release, C1/C4/P0/P1 approval, upstream rerun, network/provider/DuckDB/dependency-install authority. | PASS |

## Final counts

| Object | Count / result |
|---|---:|
| Validator checks | 19 pass / 0 fail |
| Lane A baseline entries | 6,259 |
| Final source pins | 6,302 |
| Present final files rehashed | 6,298 |
| Failure entries | 81 |
| Open gaps | 22 |
| Contradiction annotations | 11 |
| Decisions | 40 |
| Recommendations | 47 |
| Formal-version debt decisions | 28 |
| Prerequisite coverage | 28/28 debt; 14/14 verdict conditions |
| Prior W9 red runs preserved | 3 |
| Final W9 handoffs | 1 |

## Residual limits

All upstream and W9-specific gaps remain open as recorded in the final gap registry. The summary stores aggregate check counts rather than per-check rows; the independent Review compensated by inspecting all 19 implementations. Stable-ID references require the supplied normalizers. Dedicated placeholder/circular fixture IDs are absent, but fail-closed behavior was verified by code inspection and in-memory probes. These are disclosed limitations, not closed gaps.
