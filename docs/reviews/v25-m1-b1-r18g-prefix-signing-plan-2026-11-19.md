# r18g prefix authority/pin ordering — read-only planning note

2026-11-19. Planning only; no acceptance, signing, mutation, test or launch. Inspected the concrete V3 preview03 PREPARE and its candidate/lane/manifest/upstream files while V4 terminal correction is in progress. V4 must preserve or explicitly reconcile these consumer requirements; this note is not a review of unseen V4 bytes.

`BUILD = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-r18g-e11-rss4-build-20261119-01`

Below, names refer to the final package's `lanes/prefix/` unless stated otherwise. Preserve all preview03 bytes. Perform any eventual authorized signing against the separate final package/explicit signing output, not the evidence snapshot.

## What one-shot PREPARE actually requires

Preview03 `PREPARE.py:174–218,232–238` consumes the following; merely adding an external approval file will not satisfy the unsigned envelope checks.

| Document | Required authority/join |
| --- | --- |
| UPSTREAM-INPUTS.json | `root_final_candidate_release=true`, `root_run_release=true`; current controls/R4 independently accepted; source753/9b068, lane prefix; exact candidate and lane pins; final manifest SHA; exactly two receipts named `control_verification` and `R4_rebind`. |
| ROOT-CANDIDATE-RELEASE.json | `root_final_candidate_release=true`, `source_finalization_authorized=true`; current source/count; control_delivery SHA remains the accepted QG2 handoff `9009842a…`; its relative `source_rows_and_current_control_receipts_from` must resolve to that receipt's path. |
| LANE-RELEASE-FIELD-CONTRACT.json | `root_run_release=true`, lane prefix; exact signed candidate tuple equal to upstream's tuple; predecessor tuple equal to upstream's; R4 tuple equal to upstream.receipts.R4_rebind; reserve tuple equal to upstream.reserve_admission. |
| RESERVE-ADMISSION.json | Source/lane match; `independently_accepted=true`, `method_adopted_by_root=true`, `stage=prelaunch`, baseline6GiB excluded; exact filename under this lane. The embedded guard additionally checks the accepted source-qualified wrapper, current device, adopted output policy, both-F accounting and numerical floors. |
| PACKAGE-MANIFEST.json | Its SHA equals upstream.package_manifest_sha256; every member's current bytes/mode match. |

Candidate independent_acceptance/root_acceptance and lane root_final_candidate_release/root_runtime_authority_not_issued should truthfully agree with the eventual signed disposition, although PREPARE's decisive checks are the fields listed above. Do not bulk-flip every false field: production/B1/runtime-result acceptance stays false. Prefix predecessor acceptance remains NOT_APPLICABLE/false: PREPARE lines188–190 skip the non-prefix predecessor-acceptance requirement. No historical prefix PASS is required or transferred.

The current preview intentionally fails the first authority check at PREPARE line179. It is not a runnable authority envelope. An accepted reserve must be incorporated by final rendering before package signing; replacing null disposition and manually patching a handful of JSON pins is insufficient because the wrapper/spec hashes are embedded in PREPARE and validator and validator/spec hashes in the launcher.

## Minimal acyclic sequence after corrected technical review

1. **Finalize the reserve input before rendering final technical bytes.** Use the corrected immutable preview/helper/policy evidence for the bounded reserve review/root disposition. That disposition may pin an immutable preview review and policy/device/accounting records; it must not pin a final-package review that in turn pins a wrapper containing this same disposition. This separates the reserve-input decision from the downstream final-package decision without a new approval policy.
2. **Render and freeze the final technical set with that disposition.** Spec, wrapper, reserve recipe/admission, PREPARE, validator, launcher, readers, acceptance inputs and coordination record must already have their final technical bytes. The independent final package review can be external to the manifest and pin this frozen technical set plus the immutable unsigned envelope snapshot, with the exact authorized envelope-only transition described. An unsigned review snapshot must retain its own path/bytes; do not overwrite a file that the review pins as historical evidence.
3. **Root applies the authority transition, then repins in this order:** candidate → lane → manifest → upstream. Candidate authorization changes its SHA. Lane receives that new tuple and its own run-authority fields; its SHA then changes. Recompute manifest entries for both, keeping other frozen technical tuples unchanged. Finally set upstream's two authority flags, candidate/lane tuples and final manifest SHA; preserve exact receipt/reserve/predecessor joins. This is a DAG: the manifest contains candidate and lane, but contains neither itself nor upstream. No technical Python regeneration is needed for an envelope-only transition after technical bytes are frozen.
4. **External immutable root package approval records the closed result.** Keep it outside the manifest and pin the final package review, frozen technical bytes, signed candidate/lane, final manifest and upstream SHA. This receipt can be produced after the DAG closes and must not be inserted back into a manifest member that it pins. The current PREPARE has no dedicated consumer for this extra approval document: the coordinator's explicitly approved upstream SHA is the dispatch binding. Do not represent an unconsumed external file as an automatic runtime gate.
5. **Only subsequent authorized PREPARE uses the final upstream digest.** Its CLI shape is `python -I -B <final-lane>/PREPARE.py --root-inputs-sha256 <final-upstream-sha>`, cwd ROOT and exact14-key spec environment. PREPARE itself creates preflight-01 and ROOT-RELEASE.json after checks; do not pre-create either during signing. Launcher later receives the actual generated ROOT-RELEASE SHA, not the upstream SHA. No such command is executed or authorized by this note.

## Specific cycle/mismatch traps

- Do not add final upstream to PACKAGE-MANIFEST while upstream contains that manifest's digest.
- Do not set `upstream.updated_coordination_log` to a root approval that hashes that same upstream. Its existing PACKAGE-COORDINATION record is already a manifest member and is read/pinned into the fresh freeze and runtime envelope. Keep it a frozen input; any change belongs before the manifest/upstream recomputation. It may retain explicit render-time/unsigned provenance while effective later authority is carried separately.
- Do not make candidate/lane point back to an approval that pins their final hashes. External approval should be a downstream attestation. A review referenced from an authority envelope must instead bind only already-frozen upstream technical bytes/immutable snapshots.
- Preserve `receipts.control_verification` as the QG2 handoff and its fixed digest; substituting a new package-review file there fails the existing consumer. Likewise retain `R4_rebind` as the bounded original named-predicate receipt.
- The generated ROOT-RELEASE and preflight freeze are intentionally absent from the static manifest; making them signing prerequisites deadlocks one-shot PREPARE.
- Root signing is a deliberate envelope transition, not permission to edit technical helper/spec/reader bytes after review. If technical bytes change, regenerate their dependent pins and review that actual delta before the final authority step.

No new policy requirement is introduced here. This is the minimal ordering compatible with the inspected consumer checks and the existing separation of source qualification, reserve adoption, final package review/root authority and fresh runtime admission. B1 remains UNVERIFIED.
