# R18G envelope signer — independent bounded review

2026-11-19. Disposition: **static interface/DAG review PASS, conditionally reusable for V5; signing readiness remains BLOCKED pending the actual current-device final package and its review.** No implementation correction identified within this scope. This is not a successful signing test, device qualification, reserve adoption, package acceptance or runtime/B1 acceptance. B1 remains UNVERIFIED.

Read-only review of the signer, handoff, READONLY-01 and the concrete preview04 PREPARE authority consumer. No signer command, snapshot, test, PREPARE, launch or device diagnostic was executed in this review. Only this report was written; earlier pinned reports remain unchanged.

## 1. Exact evidence

B = `prompt-exports/v25-r18g-e11-rss4-build-20261119-01`. The following size/SHA256 tuples were independently read and hashed:

| B-relative artifact | Bytes | SHA256 |
| --- | ---: | --- |
| `PREFIX-ENVELOPE-SIGNER-R18G-V1.py` | 20482 | `0d145c0cb93fb6c880dbbe62a135cab77d84bee945f988ae50b90be0a1f4ff3f` |
| `PREFIX-ENVELOPE-SIGNER-HANDOFF-R18G-V1.md` | 10932 | `ec76a1b26d9cc5ad5ccbbc40d31f40240b08ef925b0b75249b840760423f8e82` |
| `PREFIX-ENVELOPE-SIGNER-READONLY-01.json` | 1367 | `96239012e82dfc351bef8e1ee096ba426ebc8c79640f6c22f020a3df09996fcf` |
| `PREFIX-RENDER-REVIEW-04/lanes/prefix/PREPARE.py` | 27678 | `c44ce2fe8b1f348ca27eaab1a2101c7462d308534aee11c24e81671a201869d0` |

READONLY-01 records syntax PASS and actual `verify --package .../PREFIX-RENDER-REVIEW-04`, exit 2, empty stderr, unsigned/24 manifest members/current device 16777229. Its three blockers are `current_device_differs_from_reviewed_inputs`, `accepted_reserve_not_rendered`, `reserve_disposition_missing`. Snapshot, sign and final-input dry-run were not executed. This is valid negative readiness evidence, not positive mutation-path coverage.

## 2. PREPARE fields and acyclic repinning

Concrete PREPARE lines 210–280 require the supplied upstream SHA, upstream final-candidate/run authority, candidate final release/source-finalization authority, lane run authority and exact candidate tuple, predecessor/R4/reserve joins, manifest digest/member pins, and exactly `control_verification` plus `R4_rebind`. It fixes the control handoff to `9009842ad15534ee217b40429605ed5bac9296b70d0c1e47169efdf391253317`. Prefix predecessor independent acceptance is not required by the non-prefix branch. PREPARE creates its own later runtime release; this signer does not create that release.

Signer lines 28–31 and 208–219 match the needed transition: candidate authority fields first; lane candidate tuple and authority fields second; manifest candidate/lane tuples third; upstream candidate/lane tuples, manifest SHA and authority fields last. Manifest membership/order and other metadata are retained. Candidate/lane independent/root technical-authority booleans are distinct from runtime result acceptance. Manifest render-time metadata is not falsely rewritten as an observed runtime result.

The manifest excludes itself/upstream. `Package` lines 102–140 verifies member tuples and rejects recognized JSON/Python-literal pin backedges from technical members into the four mutable envelopes. Snapshot/review/approval live outside the package; approval pins the review, snapshot, intent, signer and final envelopes, with no backlink from those envelopes. RENDER-RESULT/RENDER-INPUTS retain unsigned-render provenance and are frozen by the snapshot readset, not regenerated as signed-state receipts. This is a bounded review of the concrete package convention, not proof about arbitrary dynamically constructed future consumers.

External review adoption is the root's explicit signing invocation with exact review/snapshot hashes. The helper does not parse Markdown PASS or authenticate a reviewer cryptographically. External approval is not a PREPARE input or a new automatic policy gate. Later dispatch must use the final upstream digest, not the unsigned one.

## 3. Frozen bytes, snapshot and interruption

`Package`/`reviewed_plan` (lines 91–169, 221–241) check the exact static package file set, source753/9b068 identity, current device/readiness, original-or-deterministically-signed envelope bytes, snapshot readset membership and unchanged nonmutable pins. `snapshot_value`/`load_snapshot` (189–206) preserve exact original four envelope byte streams and pins, technical membership, device and transition. The snapshot is a new exclusive external file.

Only the declared authority fields and dependent envelope pins are changed. Four envelopes explicitly require `production_authorized=false`; all other fields are preserved by the deterministic transform and all technical bytes remain pinned. The final approval explicitly reports production/runtime/prefix/B1 acceptance and PREPARE/launch/seal flags false. Preservation does not independently establish that every incoming field was truthful: the final package review must establish the unsigned baseline before root adopts it.

`sign` (243–270) writes an exclusive intent/staging directory, fsyncs outputs, rechecks the package/review/snapshot, then replaces candidate → lane → manifest → upstream, fsyncing each step. It validates signed closure before writing external approval. This is **not an atomic four-file transaction**. An interruption can leave a mixed package, or a fully signed package without approval. Mixed authority/pin joins fail closed; the existing work directory prevents blind retry. Snapshot plus intent support exact manual root reconciliation; there is no automatic resume/rollback command. Do not launch or describe the interrupted operation as complete before reconciliation. Exclusive root ownership is the stated operating condition, not an implemented cross-process lock.

## 4. V5 reuse boundary and remaining blockers

There is no hardcoded device 16777231, V4 renderer/helper digest or preview04 selector in the signer. Lines 20–25 intentionally bind this ROOT/B/TARGET, source aggregate `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15` and the accepted QG2 source handoff above. Device is read at line 144 and joined to wrapper/policy/disposition/snapshot. Thus device-only V5 can reuse this signer unchanged **if it retains those identities and the reviewed envelope contract**, while supplying newly qualified current-device inputs through the technical wrapper and its pins.

Do not replace source `control_verification` with a device-only receipt. That would conflict with both signer lines 25/122–123 and PREPARE's fixed source handoff. Keep source authority and new device/input qualification distinct. A deliberate TARGET/source/handoff change would require explicit updates to signer lines 20–25 and corresponding consumer bindings; it is not authorized by this review.

Signer lines 155–160 also retain concrete reserve policy arithmetic: new allowance >=548864 B, payload >=168787968 B, metadata >=14512128 B plus allowance, delta relative to183300096 B, and both-F accounting. These are policy assumptions, not V4 byte pins. Reuse requires the final V5 accepted disposition/accounting to justify the same policy or a separately reviewed change; device-ID equality alone is insufficient.

The concrete V4 PREPARE still binds old wrapper bytes and device16777231 at its guard (lines 293–297); **V5 renderer must regenerate those technical bindings**, not modify them through the signer. Final V5 review must cover the actual new declaration/capture/device-forward wrapper and reserve inputs. This review does not extend V4 device acceptance to16777229.

Remaining hold points: actual qualified V5 unsigned final package; accepted current-device reserve/accounting; frozen external snapshot; exact final package review; then actual final-input dry-run/closure evidence. No successful sign path is claimed from READONLY-01. No further device investigation or tests were requested or performed here.
