# R18G domain 7 — independent reader/schema/supplemental review

2026-11-19. **Affected bounded domain7 controls are supported for historical candidate `d8174f998addceece053cdbefca918dba662c633372c875e5d766ed2830da8b8`; runtime/package acceptance is not granted.** A subsequent test-fixture-only correction changes source identity and requires an exact forward wrapper rebind (§6); this report does not qualify that successor candidate. Two separately promised inventory/integrity artifacts were absent at the inspection checkpoint below and must not be represented as verified. B1 remains **UNVERIFIED**; seven-domain adjudication and successor package integration remain coordinator work.

This review reads existing files, compares source text and hashes explicit pins. It ran no tests, old helpers, PG/provider, build, archive, PREPARE or launch and edited no source. The previously pinned `v25-m1-b1-r18g-source-qualification-independent-review-2026-11-19.md` was **not modified during this resumed review**. Source qualification domains1–3 and the E11 seal/impact analysis were not repeated.

`REV = prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`; `RG = REV/r18g-schema-supplemental-rebind-01`; `QG = REV/r18g-e11-rss4-source-refresh-01/qualification`, relative to the same bound worktree `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.

## 1. Final evidence and pin joins

| RG artifact | Bytes / independently checked SHA256 |
| --- | --- |
| `CONTROL-RECEIPT-FINAL.json` | 12078 / `32ceb3ad7734d5b2ca7e65baf72a92c49a569ab4da5926ddd09e61521c133a4c` |
| `SCHEMA-SUPPLEMENTAL-HANDOFF.json` | 5624 / `62d375afc0c74b111d94c274887e0e79eaad8e057e3f47b95bb14ba976fe151c` |
| `COMPLETE-EXECUTION.json` | 684 / `b1162fb047b7ea98a3fa50d831fd270d2256726e2f449d9646b26e93a9670165` |
| `FORWARD-ACCEPTANCE-INPUTS-FINAL.json` | 4992 / `4e6422d845421483bf99dd1688665893e4eec496e0f6e4dc014e987ccedd6244` |
| `READER-REBIND-DELTA-FINAL.json` | 4627 / `7834c16f239d571385bb9957c340f69750f664d62bfa9e791a74193e0e6187a8` |
| `full/full-reader-r18g.py` | 78502 / `1ccf2c66af82c21a1acbbc93844b4bd071ce7c4f570d6a4bb4ce81abe4cc5436` |
| `full/DELIVERY-SCHEMA-R18G-FINAL.json` | 2960 / `80fe62618a98944cbec807df1f727d118c504646ca91ac7b8ef6e683ae54dea0` |
| `SCHEDULE-SCHEMA-CONTROL-RECEIPT.json` | 5030 / `7a0cb4b1467c227676270dc514569f69f9d29bf5ac02c6d0205ce2afc5e13b6c` |
| `controls-03/SUPPLEMENTAL-NUMERIC-CONTROLS.json` | 2444 / `2455b1bfb653cfc85326bc9ff76edc432e8aa9f693d6a6e44961d6e01c4b974e` |

Checked 58 distinct tuples appearing in final controls/handoff/forward/schema/schedule/derivation records. All current tuples match; one deliberately historical tuple at `full/STATIC-SCHEDULE-DERIVATION-R18G.json#/source_pin_changes/0/old` describes the old resolutions bytes and correctly differs from the live file. It is not an active current pin or a defect. All 12 subprocess records and their script/stdout/stderr pins match. Both failed parent scripts and the completion/schedule scripts match the hashes recorded in their execution records.

Final records consistently bind QG source753 / `d8174f998addceece053cdbefca918dba662c633372c875e5d766ed2830da8b8`, rather than claiming a fresh capture performed by this domain. The implementation report is `docs/reviews/v25-m1-b1-r18g-reader-rebind-2026-11-19.md`.

## 2. Exact reader and schema change

Direct old/new text comparison finds only VERSION, three of the 15 `SOURCE_PINS`, and fixed identity-reference/production-shape pin replacements. The three changes are suite `342368ca…`, accepted historical outer `add91118…`, and resolutions `08116ca6…`; outer is not a new R18G source edit. All 48 top-level function/class source bodies are unchanged. The 12 other source pins and byte-exact supplemental/resource readers are preserved. This supports **no widening of this private reader's predicates**, not a claim that the separately approved production REBASE policy never changed.

The current production-shape/reference joins point to the fresh candidate and QG capture. The reader checks shape/envelopes, not the full new REBASE facts; final REBASE136 plus the production verifier retain that responsibility. No REBASE or full-source qualification was rerun here.

The final consume schedule uses current resolutions instead of its stale historical tuple. `CONSUME-SCHEDULE-R18G.json` is 4018 / `a6db65a6c54e5acc091ee74b8463ddd80be26e82af1869facf8bbf80755b8f7b`; `STATIC-SCHEDULE-DERIVATION-R18G.json` is 29492 / `a69eea1c8a3c7abe54453e23e9cdfedaaaa1ffda1053074c6749b3a3583ba97f`. Read-only inspection of `FINALIZE-SCHEDULE-REBIND.py` shows source-bound registry/overlay/callsite checks, exact six rounds and 18 consume calls, and comparison to reader `EXPECTED_BOUNDARIES` (61 boundaries; command counts278/284). The current derivation correctly says **685 literal +3 byte inverses +1 old-identity projection**, not689 current-byte equality. The eight recorded static controls include rejection of a valid-byte-pinned but stale schedule.

The final schema retains expected synthetic positive exit3, negative exit2, and `runtime_acceptance=false`. Its mandatory future original audit recipe is `recipes/FULL-INDEPENDENT-AUDIT-R18G-FINAL.json`, 9971 / `bbafe737933fd5072e7c028c1d33ccb666e4fe4a527467684a4ef0e0a60b2ad9`; this recipe has not run. Sampled owned/inner 4GiB policy is unchanged and remains distinct from E11 lifetime RSS.

## 3. Actual execution accounting

| Evidence | Verified interpretation |
| --- | --- |
| `CONTROLS-EXECUTION.json` | Parent exit1, preserved. Eight reader subprocess results already existed; parent audit hook then mishandled integer fd from `fchmod`. |
| `CONTROLS-02-EXECUTION.json` | Parent exit1, preserved. Four supplemental subprocess results already existed; the numeric fixture's old literal markers then violated the current timing-label envelope. |
| `COMPLETE-EXECUTION.json` | **Actual exit0**. `COMPLETE-CONTROLS.py` hash `784ac158f19e5f56ba7d387cdbff577c059ec82744386832fcb2256dafe947b2` matches. It validates retained records/captures and runs corrected synthetic numeric predicates; it does **not** rerun the prior12 subprocesses. |
| FULL-schema positive | Actual/expected **exit3**, no failures, `SYNTHETIC_SCHEMA_VALIDATED_NOT_RUNTIME_PASS`; acceptance/runtime false. |
| Seven FULL-schema negatives | Actual/expected exit2 with the intended reasons: three stale source pins, identity pin, shape pin, stale inner resolution shape and candidate-source join. |
| Supplemental structural positive | Actual/expected **exit2**, `UNKNOWN_ORIGINAL_EXECUTION_TIMING`; completed supplemental qualification false. |
| Three supplemental negatives | Actual/expected exit1, the intended `ContractError` reasons `audit_source_pin`, `audit_writer_completion`, `audit_original_timing_scope`. These are successful negative controls, not runtime failure observations. |
| Numeric timing | Seven `PASS_CONTROL` cases: one synthetic envelope and six exact rejection reasons; `historical_timing_observed=false`. |
| Static schedule/schema | Eight `PASS_CONTROL` cases; separate schedule parent exit0. Static mapping/pin checks, not a production execution. |

`COMPLETE-CONTROLS.py:65–90` verifies each saved command's expected/actual exit and reason, script/stdout/stderr bytes, synthetic/no-acceptance status and retained fixture captures. Lines93–101 check the schedule result, final schema pins and unchanged source-row metadata. This is a valid continuation of retained successful substeps; neither failed parent is rewritten as successful. The final control receipt's **8+4+7+8** accounting is supported. No test was rerun by this reviewer.

## 4. All284 finite read closure

The all284 dependency block is closed in archive review **Appendix C.1**. `READSET-AND-BUDGET.json` (13992 / `898ea4cb6124ffbe7945c5bdb0ee41096668a049787e6c934a2444bbd70e81f5`) declares46 fixed derivation inputs; the final forward list supplies the selected current reader/schema/recipe/reference/profile/shape/schedule files. Neither list declares raw all284 timing files. The final controls/handoff explicitly reject an all284 timing dependency.

Inspection of the final completion script confirms: check explicit input pins, load the unchanged supplemental reader with a non-main `run_name`, call its numeric predicate on new synthetic intervals, then validate retained **new RG** fixture captures. The old supplemental/adapter helper mains are not called. Initial controller audit hooks also forbid all284 opens; this supports the fixed consumer analysis without claiming an OS-level trace for every child. The only recursive output accounting is rooted inside RG, not all exports.

Historical timing findings can remain result-only/provenance; they are not transferred as fresh R18G timing. Fresh synthetic structural audit remains UNKNOWN when original timing is absent. Under the user's fixed closure, there is no active expanded all284 consumer. A later old-helper invocation or added raw input withdraws eligibility and requires restore/review. This is independent of pack-time owner checks and capacity; neither was repeated here.

## 5. Delivery check and coordinator integration

**At 07:03–07:05 CST the exact RG paths `FINAL-INPUT-READSET.json` and `FINAL-INTEGRITY.json` were absent**, despite the implementation report referring to them. This is the sole observed delivery-verification gap, not evidence that the bounded controls failed or that all284 is actively read. The implementer/coordinator must provide the actual paths or publish the promised artifacts; verify their final pins, bounded input inventory and output accounting before declaring that complete metadata handoff verified. No hashes or budget measurements for absent files are invented. Existing completion stdout reports18,398,226 output bytes before subsequent small metadata; that is not a final inventory hash.

For integration, select `SCHEMA-SUPPLEMENTAL-HANDOFF.json` → `FORWARD-ACCEPTANCE-INPUTS-FINAL.json` and the **FINAL** schema/recipe plus R18G schedule/derivation. Do not substitute retained draft `DELIVERY-SCHEMA-R18G.json`, `FORWARD-ACCEPTANCE-INPUTS.json`, `CONSUME-SCHEDULE.json` or `STATIC-SCHEDULE-DERIVATION.json`. Keep the two failure records and synthetic labels.

**Independent disposition:** the affected reader/schema/supplemental control work is sufficient for the bounded domain7 qualification contribution, with the separately named final inventory/integrity deliverables still unverified at this checkpoint. No production-source correction is requested. This supersedes only the earlier domain7-pending checkpoint, without modifying its pinned report bytes. It does not complete all seven domains, validate a successor lane package, authorize launch, or establish B1 acceptance. **B1 UNVERIFIED.**

## 6. Test-fixture follow-up — necessary dependency, successor not yet qualified

The coordinator reports fresh W1 A4 passed while B1 failed at import because the private fixture omitted `m1_b1_e11_preflight`. Independently inspected the dependency: `v25/harness/m1_b1_a4_source_controls.py:12` directly imports `e11_entry_preflight`, and line51 calls it; `test_b1_a4_copy_adapter.py:287–316` constructs its private source tree solely from `FIXTURE_MODULES` plus explicit test/host/Rust inputs. The B1 adapter cannot import that existing production module from the isolated fixture without copying this dependency. The preflight module itself imports only stdlib plus the already listed `m1_a1_identity`.

The correction at test line39 adds only `'m1_b1_e11_preflight'` to that tuple. Current test is **20998 / `664e6beb4907849f316218b25e22af72cdeb1139618479cbb2bcff546edd472b`**. Independently removing that one unique insertion reproduces the exact old QG test tuple (**20975 / `8416c57e0fd03938be8b42c003121a044b719421537e3fa5d8e6ddd0fa85e1f1`**). Checked production adapter, preflight module and frozen regression remain equal to their old QG tuples. This is a necessary, narrowly scoped fixture-closure repair; no production predicate, test expectation or resource threshold is relaxed. No test was run by this reviewer and no new Oracle is needed for this isolated correction.

Because the test belongs to the B1 source manifest, the correction necessarily invalidates the old aggregate as a description of the current full tree. The domain7 evidence above remains valid evidence **executed/bound under the old d817 candidate**. It must not be relabelled as an execution under the successor aggregate. Fresh W1 results and new source capture/check/R4 are pending coordinator evidence at this addendum; no successor qualification is asserted here.

For the eventual precise domain7 wrapper rebind: preserve the old controls and failed attempts; bind old/new candidate records and the exact test-only delta, fresh capture/qualification/R4, and unchanged actual reader/business-function dependency tuples. Reissue the forward identity reference, production-shape/source wrapper, dependent fixed reader reference pins, schema/recipe/schedule/derivation/handoff pins as required by their actual joins. The old reader's 15-member production `SOURCE_PINS` does not include this fixture test, so no production pin change follows merely from this edit; the whole-candidate/reference joins still must change. Clearly distinguish reused old executions from any fresh wrapper checks. Unchanged reader/synthetic behavior supports bounded reuse after those joins; it does not allow skipping source identity qualification or declaring the old bundle current.

The coordinator also reports all284 g0001 verified pack complete and about10.7GB free. That execution report does not change this review's no-pack scope or the archive report's restore/review condition for any later old-helper/raw read. The already pinned source qualification report remains untouched. **Successor source wrapper pending; B1 UNVERIFIED.**
