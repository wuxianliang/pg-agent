# v26 W9 Deep Plan Independent Review — 2026-12-08

## Verdict

**FAIL**

The exact 648-line W9 Deep Plan is substantially sound on evidentiary method, failure/gap preservation, integration-debt boundaries, and the single authoritative gate. Two contract defects prevent an unconditional PASS: the required decision log and recommended-next-step deliverables are not bound into the handoff package or validator, and the optional dry-run output path contradicts the plan's exclusive path authority. Both have minimal in-plan corrections; neither requires a production design decision or upstream evidence repair.

## Exact object and review boundary

- Reviewed file: `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md`
- Independently recomputed SHA-256: `1920d6d0df63539d8891fbc2ab5350c29ec334b07a7970cec4d0817b9691fa7f`
- Independently counted lines: 648
- Review type: independent source/evidence review of a plan; the reviewer did not author the plan.
- Operations performed: read-only file inspection, path discovery, target/source hash recomputation, and line counting.
- Operations not performed: no plan/source edits, no `v26/w9` creation, no gate, no PostgreSQL operation, no evidence-producing command, no network/provider/DuckDB/dependency operation, no commit or push.
- This review file is the only file written by this review.

## Sources inspected

Primary governing and baseline sources:

- `docs/plans/v26-exploratory-validation-plan-2026-12-05.md` — especially P1–P5, minimum positive/adversarial evidence, W9 deliverables, four-state vocabulary, and stop rules.
- `docs/plans/v26-w1-feasibility-design-plan-2026-12-05.md` — evidence classes, case/run/cell requirements, P1–P5 observation designs, adversarial vectors, and missing/NA rules.
- `v26/designs/feasibility-verdict-2026-12-05.md` — historical rejection-path verdict and its W5-startup supersession addendum.
- `v26/integration-debt.md` — D1–D5 questions, W4 history, W5 addendum questions, and append-only/question-only discipline.
- W2–W8 and integration lane READMEs.
- W3 gate-defect review and final handoff.
- W6 and W8 deviation ledgers and integration deviation ledger.
- W7 final independent implementation review and W8 independent implementation review.
- Final W4/W5/W6/integration/W7/W8 summaries and handoffs, plus the W8W-02 COMMIT-window case evidence.

The four planning-time source pins in W9 §2.2 were independently recomputed and matched exactly. The final W4/W5/W6/integration/W7/W8 summary/handoff/review hashes quoted in W9 §3 were also independently recomputed and matched. This confirms the plan's baseline identity data; it does not substitute for W9's required implementation-time inventory and case-level mapping.

## Blocking findings

### B1 — Decision log and recommended next steps are required outputs but absent from the binding handoff/validator contract

**Plan references**

- W9 §1.1 item 7, `docs/plans/v26-w9-feasibility-verdict-plan-2026-12-08.md:31`, explicitly requires the formal-version handoff to include a “decision log, recommended next steps, and non-authorizations.”
- W9 §9.2, lines 458–474, defines the final package as a closed list of files. None is a decision log or next-step artifact, and the human verdict's required description at line 462 covers P1–P5 and supersession only.
- W9 §9.5, lines 505–507, constrains what recommended next steps may say but does not require a deliverable location, schema, or machine index reference.
- W9 §11.3, lines 548–563, enumerates validator checks; none checks that the decision log or recommended next steps exist, are complete, are referenced by the index, or remain non-authorizing.
- W9 §15, lines 627–640, is a log of planning decisions D1–D12. It is not the implementation's final adjudication/handoff decision log.

**Why this blocks PASS**

The formal-version owner/designer can receive an otherwise green package with no durable record of the judgments made during P1–P5 adjudication and no required, controlled next-step recommendations. `integration-debt-delta.json` records formal-version questions still to be decided, not decisions made by W9. The plan promises these deliverables in scope but provides no enforceable handoff contract for them, so the required consistency gate can pass without them. This directly fails the requested handoff-sufficiency check.

**Minimal correction**

Either:

1. add `decisions.json` and `next-steps.json` to §9.2, define their minimum schemas and index/document references, and add validator checks requiring decision IDs/rationales/evidence refs/non-authorizations and recommendation-only next steps with unresolved-gap/debt links; or
2. explicitly designate mandatory sections of the human verdict and machine-readable equivalents for both, and add the corresponding §11.3 presence/schema/reference/non-authorization checks.

Do not use the planning log in §15 or `formal_version_decisions_required` in the debt delta as substitutes.

### B2 — Dry-run write authority contradicts exclusive path authority and the per-path audit

**Plan references**

- W9 §1.3, lines 47–59, limits writable paths to new `v26/w9/**`, the named verdict/debt/review/plan paths, and states: “Everything else is read-only.”
- W9 §11.2, lines 534–542, says `W9_DRY_RUN=1` may write `.build/w9-dry-evidence` diagnostics. That path is not in the §1.3 allowlist.
- W9 §11.3 checks 14–15, lines 561–562, require run-scoped evidence and fail-closed per-path write auditing against authorized paths.
- W9 §12.4, line 588, repeats that closeout may change exactly authorized paths.

**Why this blocks PASS**

Executing the plan's documented optional dry-run mode necessarily writes outside its own exclusive path allowlist. An implementation that honors §11.3/§12 would reject the documented dry run; an implementation that permits it would violate the protected-path contract and closeout audit. This is an internal authority contradiction, not merely a stylistic issue. Although the authoritative gate need not use dry-run mode, the plan presents a diagnostic mode that cannot be compliantly implemented as written.

**Minimal correction**

Change the dry-run destination to a non-authoritative path inside `v26/w9/**` (for example `v26/w9/.dry-evidence/`), or add the exact `.build/w9-dry-evidence/**` diagnostic path to the §1.3 allowlist with explicit non-authoritative/non-closeout status. Keep it excluded from handoff, summary, and commit staging. The first option best preserves the requested new-`v26/w9` confinement.

## Ten-point assessment

| # | Area | Assessment | Evidence / reason |
|---|---|---|---|
| 1 | Verdict method | PASS | §4.1–§4.6, lines 117–199, defines four controlled categories, A–F evidence weights, mandatory actually executed positive/adversarial evidence, exact case mapping, substitutions/missing vectors, evidence-map-first ordering, and mandatory proves/does-not-prove/residual-risk/formal-condition fields. No verdict is preselected; spike evidence cannot become production readiness. |
| 2 | P1–P5 evidence map | PASS | §3 and §5, lines 98–245, pin exact authoritative and historical run IDs and available hashes/artifacts and state proof limits. §4.3 and §11.3 require case-level positive/adversarial references and implementation-time hash verification. Independent hash spot-checks matched the baseline. |
| 3 | Failure register | PASS | §6, lines 249–357, requires exact source/case refs and closed-by-repair versus open dispositions; enumerates W2/W3/W4 red sequences and later failed/incomplete runs; preserves W3 R01–R05 and handoff mismatch, W4 overlap substitution, and W8 COMMIT-branch uncertainty. W8 source review/ledger confirms the final run hit the rolled-back branch, not the committed branch, so the plan correctly forbids inferring a pass. |
| 4 | Open-gap registry | PASS | §7, lines 361–393, carries W6-MISS-02..09, V26-INT-MISS-01..05, and W8-MISS-01..04 with non-closed statuses and adds W9-MISS-01..05. §11.3 checks 7–8 prohibit pass-by-citation. Canonical meanings agree with the inspected W6/integration/W8 ledgers. |
| 5 | Integration debt D1–D5 | PASS | §8, lines 397–448, requires append-only preservation and per-debt W7/W8 implications, formal-version decisions, and explicit non-decisions. It preserves the W5 registry/evidence-typing questions and does not answer production design inside W9. |
| 6 | Handoff package contract | **FAIL — B1** | Documents, index, evidence pins, machine verdict, debt delta, consumer workflow, and non-authorizations are well specified, but the promised decision log and recommended next steps lack a required artifact/section and validator enforcement. |
| 7 | Path-exclusive lanes | **FAIL — B2** | Lane ownership and upstream read-only protection are otherwise explicit, but §11.2's `.build/w9-dry-evidence` write path is outside the §1.3 allowlist. |
| 8 | Validation/gate contract | PASS except B2 path conflict | §11–§13 define exactly one command/token, run-scoped evidence, green-only handoff, independent Review before closeout, per-path audit, one non-amend/non-force milestone commit/push, and red/crash stop. The dry-run path is the sole authority inconsistency. |
| 9 | Non-authorizations | PASS | §1.2, §9.3, §11.3–§11.4, and §12 expressly deny production, C1/C4/P0/P1, W9 release, network/provider/DuckDB/dependency-install, and production-readiness authority. The proposed B1 correction must preserve these denials. |
| 10 | Remaining scope/authority blocker | FAIL | B1 and B2 are genuine contract blockers until minimally corrected. They do not require upstream reruns, production design, owner scope expansion, or new runtime evidence. |

## Required corrections before Orchestrate

1. Bind the decision log and recommended-next-step deliverables into §9 and enforce them in §11, without treating unresolved formal-version decisions as decided.
2. Make the dry-run output path compliant with §1.3 and the per-path audit, preferably under `v26/w9/**`.
3. Recompute the plan SHA/line count and obtain independent review of the corrected exact plan before relying on its automatic-Orchestrate authorization.

No other blocking issue was found in the ten requested areas. The evidence map must still be built before verdict assignment during implementation; this review does not pre-assign P1–P5 categories.

**Final verdict: FAIL**

Review file: `docs/reviews/v26-w9-deep-plan-review-2026-12-08.md`
