# D-G3-01a seven-round investigation (2026-12-21)

**Status: investigation report, not an acceptance review.** Baseline `45e6b8a`.
Method: RepoPrompt investigation session with an Oracle consultation. The built-in
Investigate workflow could not be launched by that session, so the investigator read the
record directly and obtained the Oracle ruling; no gates or proposed probes were run by the
investigator. The orchestrator independently ran the candidate's gates before this report.

## 1. Correction to the premise

The repository contains **six formal independent rejections and one pending seventh
candidate**, not seven rejections:

| round | candidate / outcome |
|---|---|
| 1 | `5b23a9c` / closure `c4bae2c` → reopened `3f04df8` |
| 2 | `382a768` / `4b84311` → rejected `45f9bbb` |
| 3 | `12ee487` / `d826f71` → rejected `c8c746f` |
| 4 | typed-export series through `74eb20e`; wording `731cd6e` → rejected `b1995d3` |
| 5 | `b4071aa` / `9465c07` → rejected `6157b2d` |
| 6 | `9f25c33` + `dd1b5a2`, reviewed at `a3b3cfa` → rejected `308b8c4` |
| 7 | `45e6b8a` — implemented and green, **not yet independently reviewed** |

## 2. Convergence judgment

**The work is converging.** The rejection basis moved from missing authority semantics
(rounds 1–2), to a raw-ACK export inversion (3), to a missed export surface (4), to output
locality (5), to evidence/documentation completeness (6). Round 6 found **no new ABI
counterexample** and confirmed A0–A7 met.

The mutation census also tightened: `35/11 → 43/10 → 56/10 → 60/7 → 64/4` registered/residual.
That is not an acceptance score, but it shows named evidence gaps shrinking.

## 3. Root cause

| cause |  status at `45e6b8a` |
|---|---|
| Real ABI/authority defects | The original authority and ACK paths are materially repaired. **One local stale-output path remains** (§4). R2/F7 remains separately parked. |
| False mutation exemptions | The round-six witnesses are registered. Four residuals remain and need independent adjudication; anchors prove source identity, not control-flow dominance. |
| Documentation contradictions | The specific 56/10 versus 60/7 contradiction was fixed. Smaller active-state drift remains and is corrected alongside this report. |
| Closure ahead of proof | Improved: independent matrix, explicit non-closure language, and review-before-writeback. Final residual ownership and verdict still belong to an independent reviewer. |
| Unachievable standard | **No.** The fixed matrix is achievable without rescoping. It requires finite falsifiable witnesses, not a proof that no conceivable mutant exists. |

## 4. One concrete blocker remains

`v29_owner_permit_round_trip_owned` can reject a **valid ABI invocation** with an empty
execution id or idempotency key before writing output. `ExecutionRecord::new` rejects the
empty identity; the export returns `1` directly. If the caller reused a buffer containing a
previous successful boundary ID, that old ID remains visible.

This is the same output-locality class fixed for post-claim boundary rejections in round 5,
but on the earlier record-construction branch. It is a **source-level counterexample** from
the investigation, not an executed probe. It does not show fresh dispatch or a durable write.

Minimum repair: route that early refusal through the existing output-delivery convention
(empty or invocation-local diagnostic, never stale success), and add initialized-buffer lanes
for empty execution id and empty idempotency key with zero callbacks.

## 5. Four residuals

| residual | investigation adjudication |
|---|---|
| `B5-rust-missing-permit-custody` | Structural **for fresh custody fabrication**, not for the refusal behavior. The lower SQL bypass is already witnessed. Keep only the narrow claim. |
| `owner-boundary-ack-no-action` | Structural for continuing into the existing receipt-dependent action on `Unknown`: `Unknown` carries no validated receipt. A new recovery route would be a redesign, not a removed guard. |
| `owner-unprivileged-role` | Defensible frozen-boundary exclusion, not literal impossibility. The SQL/ACL fabric and registry/role-audit gates own it; no ACL kill is credited to this lane. Reviewer must confirm that ownership. |
| `owner-repeat-intent-no-action`, physical half | Current control-flow dominance is sound, but the file-count observation is weaker than it looks because `create_new(true)` can leave the count unchanged after a failed duplicate append. Credit the bounded observation and reviewed dominance, not an independent no-attempt kill. |

## 6. Oracle ruling

> Stop rewriting the implementation. Reconcile the remaining evidence claims, correct
> current documentation contradictions, and obtain one independent adjudication against a
> bounded acceptance standard. Reopen engineering only against a concrete counterexample.

After the constructor-rejection trace was supplied:

> One concrete ABI defect justifies one targeted engineering correction. Stop when the
> stale-output class is closed across the applicable rejection paths and the outstanding
> evidence and documentation obligations are independently adjudicated.

## 7. Recommended path and stopping conditions

1. Make the one bounded output-locality repair and add the two initialized-buffer lanes.
2. Demonstrate red on `45e6b8a` and green on repaired bytes; keep positive and existing
   first/second-presentation controls.
3. Submit the repaired candidate to the **seventh independent review**. Give the reviewer
   ownership of all four residual dispositions and require separate A and B verdicts.
4. Stop on a bounded verdict. Reopen only the named production path or evidence row. Do not
   restart for a larger mutant-count target, a hypothetical outside the contract, or
   documentation drift that does not invalidate engineering evidence.

**Not established:** D-G3-01a acceptance, R2/F7, overall G3 closure, or G4 readiness.
