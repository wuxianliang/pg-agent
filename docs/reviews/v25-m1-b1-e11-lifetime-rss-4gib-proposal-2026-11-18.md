# v25 M1/B1 E11 lifetime RSS 4 GiB — concrete amendment proposal

Status: **USER_APPROVED / APPLIED / TARGETED_E11_PASS / SEVEN_DOMAIN_REBIND_PENDING**. User explicitly approved “批准这项 2→4 GiB 资源修约，然后继续推进B1 的收尾”. The two-line source patch and normative §10 are applied; B1 remains UNVERIFIED and M1 INCOMPLETE. Full qualification, independent review and lane admission remain required.

## Decision supported by diagnostics

Recommend one explicit resource-contract amendment: E11 SQL evidence uses a **4,294,967,296-byte whole-worker lifetime peak RSS ceiling**. Retain its existing `>` rejection, existing periodic and unconditional checks, 180-second wall bound, 512 MiB file bound, recursion and native/origin/restoration rules. B1's separately sampled current group/owned RSS limit stays 4 GiB. Equal numeric ceilings do not make these metrics interchangeable: a brief unsampled >4 GiB peak can still correctly cause a later E11 rejection.

Reason: unchanged-source formal-bootstrap diagnostics now reproduce the original failure signature. With a recorded peak of 2,343,911,424 B, explicit anonymous unmap reduces current sampled RSS to 62,210,048 B, but the original E11 writer fails at `m1_a4_suite.py:204`, guard_calls=2048, `ResourceError('e11_evidence_budget')`. It is masked as `a4_witness_control_reason:parameters-lf-True`, and no observation/witness file exists. Low/below-threshold controls pass all 15 checks. The budget is process lifetime, not the cost of the small evidence operation.

Detailed evidence: `docs/investigations/v25-m1-b1-r18f-bootstrap-budget-diagnostic-2026-11-18.md`. This confirms sufficiency under the exact bootstrap and closure, not recovery of the original r18f exception. No FULL1 rerun is needed to diagnose the mechanism.

## Approved source patch, applied

File: `v25/harness/m1_a4_suite.py`, actual current lines 36 and 49:

```diff
-SQL_EVIDENCE_RESOURCES = dict(recursionlimit=32768, operation_seconds=180, rss_bytes=2147483648,
+SQL_EVIDENCE_RESOURCES = dict(recursionlimit=32768, operation_seconds=180, rss_bytes=4294967296,
-LIMIT=32768;WALL=180.;RSS=2*1024**3;MAX_FILE_BYTES=512*1024**2
+LIMIT=32768;WALL=180.;RSS=4*1024**3;MAX_FILE_BYTES=512*1024**2
```

Exact unified patch: `prompt-exports/v25-m1-b1-r18f-bootstrap-budget-diag-20261118-02/PROPOSED-e11-rss-4gib.patch`.

- Pre-amendment file SHA-256: `7c4a3959791c211907e32a30649ca0d2c1b7ea41ab436b7beca8f45514c4c2bc`.
- Applied candidate file SHA-256: `342368ca8eb23dd73e63072ed3c2c3d1128bcb3d303287196f4752f250e211d3` (87,594 B, unchanged size).
- Patch SHA-256: `767c9d1abd2f5478a5ecdc74505404a36c9ce6d3c8e01144f590388e12b70e32`.
- `m1_b1_regression.py` stays byte-exact at `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. No changes to run_prior/run_a4/_request_bytes_equal, phase topology, schema semantics, parsing, provider/PG behavior or B1 sampled guards are proposed.

The declaration must change atomically with enforcement; changing only one is invalid. Do not supply an environment knob or per-caller override. Do not edit existing sealed lanes or manifests in place.

## Explicit frozen-boundary disposition — user approved

The prior user instruction froze source and requested evidence/a plan before source repair. `docs/reviews/v25-m1-b1-rss-3gib-amendment-2026-11-14.md:83` and `:110` explicitly keep A4 `rss_bytes=2147483648` unchanged; `docs/plans/v25-m1-b1-3gib-closeout-execution-plan-2026-11-14.md:34` likewise preserves non-B1 2147483648 fields. The diagnostic request was followed by explicit user approval of this exact A4 resource-contract exception. That approval supplies the named forward exception; no renewed permission request is needed for the agreed implementation and closeout workflow.

A narrowly named superseding §10 has been appended to the normative design, and conformance/deviation/README status updated with **B1 still UNVERIFIED**. Approved normative content:

> E11 SQL evidence RSS is the executing worker's process-lifetime ru_maxrss, in bytes on the approved macOS CPython runtime. Its ceiling is 4,294,967,296 bytes; values above the ceiling are rejected. This supersedes only the prior A4 2 GiB RSS declaration and constant. Wall/file/recursion/native/origin/restoration and B1 sampled group guards retain their existing semantics. This resource amendment does not award A4/B1/M1 acceptance or permit reuse of consumed runs.

Any frozen manifest containing this source/design gets a named byte-delta disposition, not a false claim of complete byte equality. Preserve the 752-file old aggregate as historical input. Recompute the new source set/aggregate and affected pins after accepted edits; do not predict the file count or reuse the old aggregate.

## Qualification before successor admission

The targeted matrix must include:

1. Changed two fields are equal to 4 GiB; fixed names/checkpoints/comparison direction and all other resource semantics remain unchanged. Review actual production code objects for below/exact/above boundary behavior without allocating >4 GiB on this host or replacing the guard with a new comparator; keep any synthetic branch evidence distinct from real-process evidence.
2. Repeat the formal-bootstrap low and 2.125 GiB touched/unmapped controls on the accepted source: both must pass all 15 SQL-witness checks; actual peak and current RSS, bootstrap fidelity, no unexpected origin calls and full restoration must be recorded. A successful expected-positive run at >2 GiB is required; current diagnostics are pre-fix negatives only.
3. Run the original `evidence_namespace_controls` including deep scan, both scanning passes, secret rejection, native-profile rejection, file-budget rejection, O_EXCL/poisoning, wrong-origin rejection, interrupt/restoration and actual finish/validator-outside boundaries. Keep PG/provider off in these controls.
4. New source/closure inputs, old pinned artifacts unchanged, actual affected dependency qualifications and independent review. A source repair cannot inherit the r18f full prefix by assertion. Review invalidation rules and run the required fresh prefix before release where applicable.

Preserve the seven original domain IDs from `r5-static-v3/QUALIFICATION-DOMAINS.json` and adjudicate each actual input set:

| Domain ID | Required disposition for this candidate |
| --- | --- |
| source/frozen689/insert-only/three-functions | New source/delta; explicit E11 resource and normative-document exception; regression/three functions exact |
| B1Inputs/external/Python | New B1Inputs/source capture; exact reuse only for unchanged external/Python inputs; recompute storage identities if packing later |
| R4-original-named-predicate | Original bounded named predicate on the new candidate; new receipt; do not substitute a new detector |
| W1R/lifetime/glue | Compare actual dependencies; rebind/requalify all affected E11/lifetime inputs, not aggregate-only reuse |
| W2/W3 | Preserve existing B1 RSS/cleanup semantics; targeted formal-bootstrap E11 regression and input comparison; unchanged cases reusable only by evidence |
| W1 copy/equivalence | New candidate copy/equivalence proof and hash wrappers |
| schema/supplemental | New source/resource metadata/read pins, affected private mappings and independent review |

This table is a work specification, not seven passing results.

## Archive and new-lane order

The user requested archival and a new lane after the diagnostic/repair decision. Prepare them against the accepted successor dependency graph:

1. Re-measure free bytes and disposable host caches. There is no new permission here to silently terminate Chrome or delete user-managed cache; cache refill also limits usefulness.
2. Audit exact top-level `v25-m1-recovery-r5-current744-preparation-20261113-02` (2,801,917,952 allocated B at prior inventory) against the successor's transitive read pins and active owners/writers/PG. If eligible under the existing conditional pack grant, use `manage_archives.py pack` new generation and validate its receipts; no subtree deletion. If any live dependency remains, retain it. Validation-preparation is already positively referenced and is not a fallback deletion target. Current-entry needs its own eligibility/scope disposition.
3. Retain expanded consumed r18 evidence, all archive generations/restore maps and prepared tools. Account for new diagnostics as retained evidence, not accepted qualification. Rebind storage identities changed by any approved pack/restore before the candidate is sealed.
4. Suggested successor name: `r18g-e11-rss4-full1-release-01` (not created or reserved). Record `campaign_retry_of=r18f-full1-release-01/run-01` and the actual failure reason/evidence; do not call r18f a no-gate-failure hosting abort. The successor has a **new qualified source aggregate**.
5. Publish new seal/delta, original ROOT owner/validator pins, independent review, recomputed outstanding reserve and fresh free-space admission; PREPARE once. Only then use the detached owner launch and ordinary complete B1 validation/independent acceptance.

No old immutable package has been modified, no archive has yet been packed, and no successor lane is PREPAREd at the current checkpoint.

## Applied candidate and targeted results

Source remains 752 files; new aggregate `336d6fa75979441b4e3f0277a45be05f9ce7627c23e3bf9a6fda5aa6508a60e0`. 750 files are byte-identical. The two changes are suite constants and a 1,283-byte normative §10 append; exact inverse operations reproduce both old hashes. Regression remains byte-exact.

Evidence: `prompt-exports/v25-m1-b1-r18g-e11-qualification-20261118-01/LOCAL-E11-QUALIFICATION.json` seals 137 files. Actual FULL-bootstrap low and >2 GiB mmap/unmap arms each pass all 15 SQL-witness checks. The high arm records lifetime peak 2,350,645,248 B and successful observation publication. Original E11 namespace controls pass all 14 checks in 19.21 s, including deep scan, origin/secret/native/file-budget negatives, O_EXCL and restoration. Every child exited 0, bootstrap/closure/source checks passed and all owned process groups are gone; no PG/provider/build ran.

Isolated actual production `_native` and nested `guard` code objects pass 12 resource/wall boundary cases and detect four old-limit/exact-boundary mutants without large allocation or production-global modification. All four RSS predicates statically remain strict `>` comparisons; post-write predicates are statically checked, not claimed dynamically exercised at synthetic >4 GiB. These are targeted results only, not seven-domain or full B1 acceptance.

## Runtime integration checkpoint — 2026-11-19

Independent route review: `docs/reviews/v25-m1-b1-r18g-qualification-route-review-2026-11-18.md`, including signed historical-authority addendum §7. A direct no-PG execution of original `rebase_facts` against the new source fails at `b1_rebase_rss3gib_design_inverse`; evidence `prompt-exports/v25-r18g-e11-rss4-build-20261119-01/REBASE-FORWARD-CONFLICT.json`. No additional source patch has yet been applied for this integration issue.

The runtime still expects the old normative append and literal frozen689 bytes. Current exact partition is 685 literal rows plus design, E11 suite, already accepted r17d reference-OS provenance and already accepted r17h numeric-freeze transitions. The independent review verified signed historical acceptance, 12 pin joins, a three-hunk exact reference-OS inverse, and exact numeric G1/G2 endpoints/semantic comparison. Their acceptance must be represented explicitly in the successor's preservation proof, not hidden by an “all current bytes exact” flag.

Next implementation design: a source-bound compact named projection contract for those four exact paths; three exact byte inverses (design/suite/reference OS), one explicitly labelled numeric old-identity projection from the signed exact G1/G2 transition. Check original-row and approved-live tuples, keep all unrelated rows on the original size/SHA predicate, retain exact-set/duplicate and insert-only checks, and expose projection facts honestly. Private historical receipts are not currently B1Inputs-bound runtime reads; do not silently open them from production. The fixed compact contract may carry verified authority pins, with actual joins rechecked during source qualification. Any resulting source/metadata change must get a fresh aggregate, relevant controls/readers and seven-domain rebind; regression stays byte-frozen.

Historical source changes are already accepted; this checkpoint is not a request to approve the E11 amendment again. The projector implementation and successor are still pending. Fresh-prefix acceptance is mandatory after changed source; the old r18d generator's relabelled r17h prefix PASS cannot be reused. Archive eligibility remains unresolved: a bounded 2,500-file probe was capped and is not absence-of-dependency proof. Validation-preparation is positively referenced and retained. No archives or lanes have been mutated.

## Alternatives not selected

- Increasing only B1's sampled limit leaves E11 unchanged and does not address the failure.
- Per-write current RSS or allocation attribution is a new measurement contract with more guard code; subtracting high-water marks is not a valid substitute.
- Isolating A4/writes in another process changes topology, source/provenance and restoration boundaries; larger than the demonstrated resource amendment.
- Keeping the entire B1 worker below 2 GiB contradicts the currently accepted higher sampled budget and requires broader memory work.

A 4 GiB amendment is the smallest proposed candidate; it remains a budget relaxation requiring the above qualification, not proof that FULL1 will pass.
