# r18g current seven-domain qualification — independent review

2026-11-19. **Disposition: PASS for the bounded independent source-qualification evidence review of source753 `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`, at the exact final handoff bytes below.** No new corrective blocker was found in the reviewed joins. This closes the independent-review step for this evidence assembly; root source-qualification disposition remains separate. It grants no package, prefix, FULL, runtime or B1 acceptance and no launch authority. **B1 UNVERIFIED; M1 INCOMPLETE.**

Only this new report is written. No controls/tests, capture, PG/provider, build, archive, PREPARE or lane execution was performed by this reviewer. No production source or earlier pinned report was changed; no subagent or Oracle was used. Existing source-qualification, fixture-followup and domain7 reviews are immutable baselines, supplemented here by current receipts and exact final assembly joins.

## 1. Paths and exact reviewed delivery

`ROOT = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

`REV = ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`

`QG1 = REV/r18g-e11-rss4-source-refresh-01/qualification`

`QG2 = REV/r18g-e11-rss4-source-refresh-02/qualification`

`RG1 = REV/r18g-schema-supplemental-rebind-01`

`RG2 = REV/r18g-schema-supplemental-rebind-02`

`BUILD = ROOT/prompt-exports/v25-r18g-e11-rss4-build-20261119-01`

| Reviewed file | Bytes | SHA256 |
| --- | ---: | --- |
| QG2/QUALIFICATION-DOMAINS-R18G.json | 72418 | `73dce46710c27b59f66b882e5815ae337f7496c8627289be48361c84231d2ea6` |
| QG2/FULL-SOURCE-QUALIFICATION-HANDOFF-R18G.json | 14440 | `9009842ad15534ee217b40429605ed5bac9296b70d0c1e47169efdf391253317` |
| QG2/DOMAIN4-5-IMPACT-REBIND.json | 38946 | `65eb82673960d370bf8f47f378d6f60178c926b4c5e71268390b379f73bbe2f8` |
| QG2/E11-IMPACT-REBIND-R18G.json | 5154 | `1675bbf0cf632932e7c2a208a034faee8d6ef95379b7e6954ee8e56973898d9e` |
| RG2/SCHEMA-SUPPLEMENTAL-HANDOFF.json | 10598 | `1dd89e15a0c420bba2c87f91c7ef10a896f34baa08d3e0d542082f9e90bf0341` |
| RG2/FORWARD-ACCEPTANCE-INPUTS-FINAL-02.json | 7420 | `fe907ee84aa23a34ede3839afaa13fe646a2303e67cd8b67e982755c978e9016` |
| RG2/WRAPPER-CONTROLS.json | 13407 | `7c1387709686fe47d825464acf6b283b38a92a0dae2f6c49bc7bdd2c0df67120` |
| RG2/WRAPPER-CONTROLS-02-EXECUTION.json | 2329 | `7eacda3f00f0e0c6b36467b4a1a99ae642da2b8ef54d1443d78397bcfdefb816` |
| RG2/COMPLETE-WRAPPER-EXECUTION.json | 1982 | `5ea991cd7748c9eed86e69ae4c6a08275843b8703aff46822ad2e456b079a11b` |

The final two QG2 files were read and independently hashed. Every embedded file tuple in those serialized documents was checked for size/SHA256 and recorded mode: 129 distinct referenced tuples, no mismatch; including the handoff itself gives 130 file identities including the two final outputs. This is verification of explicit references, not recursive historical graph expansion. The domains document records128 assembly inputs; the handoff records32 direct pins, with overlap. Those counts are compatible, not additive independent populations.

The original IDs/order were compared directly with `REV/r5-static-v3/QUALIFICATION-DOMAINS.json`: all seven match exactly, orders1–7. Both outputs bind current source9b068 and753 rows, the current QG2 E11 receipt, domain45, fresh W1, REBASE04, RG2 FINAL-02, inventories/completion and POSTPACK10. Historical pins retain their original generation. `FULL` means complete evidence assembly, not FULL execution.

The assembly report `docs/reviews/v25-m1-b1-r18g-seven-domain-evidence-assembly-2026-11-19.md` was also read: 6732 B / `0b76732535a1b9b977dad632a80364e21f3206fb676945f26030a91cddb39b1b`. Its scope agrees with the JSON. The assembler is `BUILD/ASSEMBLE-QG2-SEVEN-DOMAINS.py`, 23319 B / `9c9030249904ff50f8edc8679da649acead984dd2e4fa1f66777c8b26974674c`; saved-evidence assembly is not a control execution.

## 2. Seven-domain disposition

All rows below are accepted as bounded source-qualification evidence contributions under the stated limits. They are not seven fresh executions or package/runtime PASS.

| Original domain ID | Independent disposition and retained boundary |
| --- | --- |
| source/frozen689/insert-only/three-functions | Current source, fixture inverse and REBASE04 join accepted. Preserve685 literal current rows,3 actual byte inverses and1 numeric old-identity projection, original691 unique manifest, canonical/lib302/5 insertions and three exact function pins. `no_old_validator_widening=false` is correctly explicit. Numeric old bytes are not reconstructed. Runtime authority is embedded/source-bound; qualification authenticates historical authority. |
| B1Inputs/external/Python | Actual QG2 capture/check and import closure join accepted:753 source,1456 external,112 Python rows. POSTPACK10 saved capture is byte-for-byte equal to the formal capture. Its49 qualification import modules are not an E11 execution trace. Equality is a recorded checkpoint, not future lane admission. |
| R4-original-named-predicate | Actual exit0 for the single `original_prior_A4_exact_function_bytes` predicate and13 input pins accepted. Frozen regression remains `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`. This is neither whole R4 nor the full-finite suite. |
| W1R/lifetime/glue | Explicit historical behavioral reuse and current E11 impact accepted. Whole suite differs; two exact constant inverses reproduce QF. The glue consumes the unchanged247-byte `file_identity` function. E11 execution remains under336d, not current source. Historical high-water memory and static-only post-write RSS coverage retain those labels. |
| W2/W3 | Relevant unchanged QF→QG2 behavior dependencies and bounded intervening authority joins support historical reuse. Five stale f07 input pins are adjudicated rather than relabelled current. Original failed full-entry and actual-zero retry remain distinct. No new whole-driver execution is claimed. Removed r18d scratch remains a disclosed traceability limit. |
| W1 copy/equivalence | Actual adapter02/equivalence03 under9b068 accepted:28 adapter facts, two live B1-explicit producer chains and three exact private assembly comparisons.56 live-repeat raw differences remain; `whole_live_equivalence=false`, no generic normalizer. QG1 storage location does not turn current9b068 results into old-candidate results. Prior failures remain preserved. |
| schema/supplemental | RG2 current wrapper and historical payload rebind accepted:12 fresh isolated actual-reader checks,48 unchanged function/class bodies and15 unchanged production pins. Old payload runs stay d817; synthetic FULL positive exit3 is not runtime PASS; missing original timing stays UNKNOWN. Late RG1 inventory delivery is now present and honestly labelled. |

## 3. Current source, E11, W1 and capture joins

This review uses the already independently reviewed fixture-only transition: QG1→QG2 has752 equal rows and one test-file change, adding `'m1_b1_e11_preflight'` to `FIXTURE_MODULES`. The unique inverse restores the old test tuple. No production or regression change follows from that fixture repair. The current REBASE04 receipt is304212 B / `181287ac43c8f2936883f67c11a681e8890411e846df5b86b00b32305567a1d3`, recording136 passing controls; these controls were not rerun here.

QG2 source manifest is96301 B / `ad1ed35d768a565cba5b2835a2268d841f6897ca666aa0a8718262a3fb63197c`. Formal capture is1215033 B / `02ad01e0f05dfa74b7340e9910557284ee05d7dba134a309222212bc7758f23b`. Qualification is1531 B / `9f130d272092b23f3e91df21a187149d389d96d743d6dddad7c4e37da901e604`. Its direct references and the R4 inputs were checked. R4 input manifest is4665 B / `1550706e59b64e605b82cd8e14bf2625c82e39d91c4241067d6b0578df3c7197`; receipt is1746 B / `b7bae565152224b592e402e7e833f1004d5e64124eb98a2d2ae176f59a62dd03`.

POSTPACK10 execution is1401 B / `8487d2b4d90d9f975dc806d5f4970b3506accef0db33a33294285be33d96b0c5`, actual exit0 and `all_capture_fields_equal=true`. The two saved capture byte streams were independently compared and are equal. No live753-file or external-tree rehash was repeated, and no equality after later filesystem changes is asserted.

Current E11 impact preserves the137-member old seal and its original execution source336d. The current delta is750 equal rows,2 changed rows (resolutions and copy fixture), plus the added rebase test. Suite/design are unchanged relative to the targeted E11 execution. The137 seal-member verification is inherited from the pinned independent baseline, not repeated here. `executed_under_final_source=false` and historical memory attribution are necessary and present; impact reuse does not manufacture a new large-memory run or dynamic post-write coverage.

The current W1 handoff (1726 B / `b335d43b76f60b71623eff7a5d64a55f11a48f84b57f7bad441ebc9462c3a2b0`) joins `QG1/W1-COPY-EQUIVALENCE-R18G-03.json` (1000 B / `12aa0ba5acb8bc4bf3830bf76225471d63fe9a27c88759d01a564ae6f3b0fdd0`) and actual current-source results. Adapter02 and equivalence03 exited0. Equivalence02 exited1 because its private PATH omitted uv; corrected03 used `/Users/wxl/.local/bin:/usr/bin:/bin`. This is retained failed-attempt history, not a production repair or retroactive PASS.

## 4. Domain4/5 historical reuse

The current domain45 receipt's20 source comparisons,19 intervening records and3 independent reviews were inspected. Actual current-file pins match; historical endpoints are explicitly old. The f07 discrepancies are five: process, outer, copy-adapter test, source-controls-equivalence test and A4 source-controls adapter. Selected r17/r17d/r18d/r18f authority records support their respective boundary changes; fresh W1 handles the current copy fixture. Historical root releases retain their original technical/candidate scope and do not authorize the present package.

The glue's unchanged `file_identity` is247 B / `8ba7caf632cf35edf57a0dff0f0efd50a584898df94a07cb643816fcaf4a7195`. Exact suite inverse supports the narrow glue claim despite changed whole-module identity. Domain5's diagnostic imports unchanged A2/A3 IDs and does not invoke the changed REBASE proof; unchanged relevant behavior inputs support reuse without claiming the complete import graph or memory is identical.

The r18d original equivalence scratch was removed. Retained independent review/JSON evidence is available and pinned; the raw control directory was not reverified and must not be represented as available. This disclosed historical evidence limit does not block the bounded reuse presented here. The final assembly additionally binds the current QG2 E11 receipt, resolving the domain45 receipt's historical QG1 E11 reference through the explicit fixture-only extension.

## 5. RG2 implementation and execution boundaries

`RG2/WRAPPER.py` and `COMPLETE-WRAPPER.py` were inspected. All48 top-level reader function/class line slices were independently compared RG1→RG2 and are byte-equal. The15-entry production SOURCE_PINS maps are equal and their live hashes match. New reader bytes are78505 B / `a7827c7c22cf21afbcaca48ac7e31ca06db7708fd1769685da7ce191c0cef15e`. Changes are VERSION and fixed identity-reference/production-shape pin assignments, with QG2-dependent wrapper metadata; schedule boundaries and production callsites remain unchanged.

The12 controls run actual `_source_pins`, `_check_source_external` and `_original_production_shape` code with isolated copied globals and synthetic state derived from the QG2 capture. Three positive predicates and nine expected rejection cases cover stale candidate, forged external/Python provenance, forged or stale fixed reference/shape hashes, and byte-authenticated references with false capture/Python-profile inner pins. The original globals remain unchanged. These are actual bounded function checks, not a full `run/main`, FULL payload or supplemental payload replay.

A material boundary is disclosed correctly: `_check_source_external` does not independently compare every source row to the qualified capture. It joins state aggregate to contract and qualified Python; renderer/QG2 qualification supplies the separate full source-identity join. The review does not attribute a nonexistent guard to production.

Initial `WRAPPER-CONTROLS-EXECUTION.json` exited1 during import because the local resource reader was absent; no control executed. The exact5101-byte `readers/resource-profile-v2.py`, SHA `4a48eb0dd2e0d401fabd69a91a82cc0be886fe3d0e813c41797717b9fc558c75`, was then supplied and pinned. Second controls execution and completion both exited0. `COMPLETE-WRAPPER.py` selects that second receipt and FINAL-02; the unused initial `WRAPPER.py finish()` path is not the delivered finalization route. Consumers must use **FORWARD-ACCEPTANCE-INPUTS-FINAL-02.json**, which includes the local import dependency.

RG2 FINAL-INPUT-READSET is48669 B / `df349fe889b9e0f1f03c99f6e73b14641d758af8dc139eeea8eb6895f92ef5fe`; FINAL-INTEGRITY is11544 B / `464e24dd35ec1c441dbab214fc1a58f3d75cf3f833014323ec0f944d26c81220`. Explicit readset references, all30 integrity members and the canonical entries digest match. Self/execution-tail exclusions are declared and completion pins its outputs. The inventory is a declared readset, not an OS trace.

## 6. Late RG1 delivery and preserved baseline

The formerly absent RG1 inventories now exist:

- FINAL-INPUT-READSET.json:24205 B / `9153a0ab57baae27cc295623c3c79956a09d3300ab91dab61bd1cd785acb8dee`.
- FINAL-INTEGRITY.json:717025 B / `d7eb321ae4d26a1de3d05144d3d0e4c87c8d8a419450f52416d35d756bf3ad31`.

They explicitly state late additive delivery, not execution or backdating. The readset's79 pin occurrences and all1448 integrity members were checked; canonical inventory digest and byte sums match. This closes the earlier delivery gap without rewriting the earlier review. RG1's two failed parent attempts and final complete/exit0 remain historical execution facts from the immutable domain7 baseline; completion exit0 does not turn synthetic FULL exit3 into PASS. Supplemental timing remains `UNKNOWN_ORIGINAL_EXECUTION_TIMING`. No old timing helper or all284 raw timing is replayed.

The baseline reports retain their exact pinned bytes:

| Report under docs/reviews | Bytes | SHA256 |
| --- | ---: | --- |
| v25-m1-b1-r18g-source-qualification-independent-review-2026-11-19.md | 19654 | `69161400b1e27a7237c1946193b72cc24c3804b3c87db357d19a94450cf0ece4` |
| v25-m1-b1-r18g-fixture-followup-review-2026-11-19.md | 7003 | `d539cafbf77867aba3fe2e44426a6888e5fc5fe6098b136a5741f67a50488ef5` |
| v25-m1-b1-r18g-domain7-independent-review-2026-11-19.md | 13977 | `a958827b8e9fa9120062e383f2273b8e4d0c5fc698e1d8bb2e6c8c4a269f90af` |

## 7. Handoff to root

The exact assembled evidence is suitable for root's bounded source-qualification disposition. No pending final evidence join or new corrective requirement remains within this review scope. The immutable assembly files correctly retain `seven_domains_evidence_assembled=true`, `seven_domains_complete=false`, and false independent/root/package/runtime/source-finalization/launch flags as their creation-time state. This separate review records only the scoped independent disposition; it does not mutate those receipts or assert root acceptance.

Root must separately record its source-qualification disposition and review the fresh successor prefix/package owner-validator, current inputs, device/control/reserve and admission joins. Fresh prefix execution and independent/root acceptance precede FULL1; no historical prefix PASS transfers. Runtime input stability and resource admission require their own current checkpoint. Existing WP1 expanded-file protection remains unchanged; this review performs no archive eligibility or storage work.
