# r18g private schema/supplemental reader forward rebind

Date: 2026-11-19. Disposition: **affected private rebind and bounded controls complete; not runtime, seven-domain, independent or root acceptance**. B1 remains UNVERIFIED; M1 remains INCOMPLETE.

The task changed no candidate source, frozen regression, old private evidence, lane or production configuration. It created one fresh private revision and this report. No FULL execution, PG, provider, build, archive, sub-agent or Oracle was run. The filename containing `full-reader` denotes the static schema reader, not a FULL driver.

## Identity and exact deliverables

`ROOT = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

`REV = ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`

`NEW = REV/r18g-schema-supplemental-rebind-01`

`QG = REV/r18g-e11-rss4-source-refresh-01/qualification`

Qualified candidate input: **753 rows**, aggregate **`d8174f998addceece053cdbefca918dba662c633372c875e5d766ed2830da8b8`**. QG's actual capture/check and original bounded R4 receipt are reused as current qualification inputs, not represented as executions performed here. `QUALIFICATION-RESULT-R18G.json` explicitly has `seven_domains_complete=false`.

| Role | Exact path relative to NEW | SHA256 |
| --- | --- | --- |
| Current static reader | `full/full-reader-r18g.py` | `1ccf2c66af82c21a1acbbc93844b4bd071ce7c4f570d6a4bb4ce81abe4cc5436` |
| Final delivery schema | `full/DELIVERY-SCHEMA-R18G-FINAL.json` | `80fe62618a98944cbec807df1f727d118c504646ca91ac7b8ef6e683ae54dea0` |
| Final bounded control receipt | `CONTROL-RECEIPT-FINAL.json` | `32ceb3ad7734d5b2ca7e65baf72a92c49a569ab4da5926ddd09e61521c133a4c` |
| Domain handoff | `SCHEMA-SUPPLEMENTAL-HANDOFF.json` | `62d375afc0c74b111d94c274887e0e79eaad8e057e3f47b95bb14ba976fe151c` |
| Static schedule/schema controls | `SCHEDULE-SCHEMA-CONTROL-RECEIPT.json` | `7a0cb4b1467c227676270dc514569f69f9d29bf5ac02c6d0205ce2afc5e13b6c` |

Additional current inputs, explicitly pinned by the final schema/handoff:

- `FORWARD-ACCEPTANCE-INPUTS-FINAL.json` — scoped replacement subset for coordinator integration, not a rewritten historical acceptance list.
- `READER-REBIND-DELTA-FINAL.json` — exact source-pin changes and schedule disposition.
- `INPUT-IDENTITY-REFERENCE-R18G.json`, `RESOURCE-PROFILE.json`.
- `full/ORIGINAL-PRODUCTION-SHAPE-R18G.json`.
- `full/CONSUME-SCHEDULE-R18G.json`, `full/STATIC-SCHEDULE-DERIVATION-R18G.json`.
- `recipes/FULL-INDEPENDENT-AUDIT-R18G-FINAL.json` — unrun mandatory future audit recipe.
- `readers/resource-profile-v2.py`, `readers/supplemental-reader-v3.py` — byte-exact copies of the r17 resource reader and r5 supplemental reader respectively.
- `READSET-AND-BUDGET.json`, `FINAL-INPUT-READSET.json`, `FINAL-INTEGRITY.json` — declared input/readset scope, final pins and bounded output accounting.

Non-final rendering attempts and original copied metadata remain retained. In particular, `full/DELIVERY-SCHEMA-R18G.json`, `FORWARD-ACCEPTANCE-INPUTS.json`, `full/CONSUME-SCHEDULE.json`, and `full/STATIC-SCHEDULE-DERIVATION.json` are **not the current forward bindings**. Consumers must select the final paths above. Original r17 reader/schema/profile/reference/shape/recipe bytes are additionally preserved under `NEW/historical/`; their original paths were not modified.

## Minimal forward changes and source-derived facts

The r17 reader's 15-member `SOURCE_PINS` map had exactly three byte mismatches. All other 12 pins remain unchanged:

| Path | Forward SHA256 | Disposition |
| --- | --- | --- |
| `v25/harness/m1_a4_suite.py` | `342368ca8eb23dd73e63072ed3c2c3d1128bcb3d303287196f4752f250e211d3` | Qualified E11 lifetime-RSS source |
| `v25/harness/m1_b1_outer.py` | `add9111815564ed98861c8683baf6f6f7f9c1c33cea04d04f9bde8af52258179` | Accepted r17d historical change, **not** a new r18g edit |
| `v25/harness/m1_b1_resolutions.py` | `08116ca6e867cb97c866e36aaaac0acf433b5e48a04c0a9529597be4d9a71a08` | Qualified strict four-path projection |

The reader changes only its version, those three pins, and its fixed identity-reference/production-shape pins. Every top-level function/class byte slice is equal to the r17 reader. No runtime validator, exception policy or schema predicate was widened.

The new identity reference binds QG's actual formal capture and qualification result, with the existing checked Python profile and closure. The production-shape document was rederived from the current immutable registry, current overlay and actual `PROOF_IDS`: 6,679 registry IDs, 13 additional proof IDs, 6,692 physical receipt slots and six resolution envelopes remain equal. Its resolutions-module pin and candidate aggregate are fresh. This private reader checks receipt/envelope shape; it does **not** execute or validate the complete new REBASE facts payload. That obligation remains bound to `prompt-exports/v25-r18g-e11-rss4-build-20261119-01/REBASE-CONTROLS-03.json` (PASS136) and the actual production verifier.

A secondary stale binding was found in the copied historical consume schedule: its resolutions pin predates even r17. The current schedule was therefore separately reissued, not silently left current or broadly repinned. Current registry/overlay rows and source call sites establish the unchanged static mapping: **61 boundaries, six consume rounds, 18 consume calls**, seal prefix 278 and final 284 commands. The reader's `EXPECTED_BOUNDARIES` equals this schedule. Static derivation now replaces the obsolete “688 exact plus design” statement with **685 current literal rows + three exact byte inverses + one accepted old-identity projection**, with the qualified REBASE policy/control binding. No current claim of 689 literal byte equality is made.

The sampled owned/inner resource budgets remain r17's 4 GiB contract; no resource-reader code or threshold changed. The distinct E11 lifetime amendment is recorded as `M1-ADJ-E11-LIFETIME-RSS-4GIB-20261118` in the forward recipe, without conflating lifetime RSS with sampled owned/inner RSS. Original recipes and authority references remain historical where explicitly retained.

## Executed affected controls

All processes used `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B` and a clean environment. Records contain only the seven capture environment keys; macOS's automatic encoding key is allowed but not recorded. New files use O_EXCL and private permissions. Historical build/seal/lane helpers were read but their main routines were not executed. The fixture base's original ancestor-chmod writer was replaced only within a newly loaded private module namespace, before fixture construction; the replacement writes exclusively inside NEW. Production globals and source files were not patched.

| Control group | Evidence | Actual result / interpretation |
| --- | --- | --- |
| FULL-schema positive | `controls-01/full-positive-EXECUTION.json` | Actual exit **3**, `SYNTHETIC_SCHEMA_VALIDATED_NOT_RUNTIME_PASS`; no runtime PASS |
| Seven FULL-schema negatives | `controls-01/*-EXECUTION.json` | Actual exit **2** for each stale suite/outer/resolutions pin, forged identity pin, forged shape pin, stale inner resolutions shape pin, and candidate-source mismatch |
| Supplemental structural positive | `controls-02/supplemental-missing-original-timing-EXECUTION.json` | Actual exit **2**, `UNKNOWN_ORIGINAL_EXECUTION_TIMING`; completed supplemental qualification false |
| Three supplemental negatives | `controls-02/supplemental-{wrong-regression-pin,false-qualified-source,forged-timing}-EXECUTION.json` | Actual exit **1** from the reader's ContractError for invalid recipe/source/timing; deliberately expected negative exits |
| Seven numeric timing predicates | `controls-03/SUPPLEMENTAL-NUMERIC-CONTROLS.json` | One synthetic accepted envelope and six exact rejection reasons against the unchanged reader function; not observed timing |
| Eight static schema/pin controls | `SCHEDULE-SCHEMA-CONTROL-RECEIPT.json` | Current pin graph accepted; six forged pins and a valid-byte-pinned historical schedule rejected as current mapping |

Only **one** synthetic FULL-schema fixture was materialized and shared read-only by the eight reader invocations. Its generated PG/command JSON consists of fake data; no PG, command payload, producer, compilation or FULL lane ran. The supplemental fixture uses the existing `small_run` fake collaborators: two A2 cases and 762 small A3 specifications. Its binding is explicitly `small-control-source`, not the formally captured B1 candidate. Its new evidence is source-scoped through current code pins and the outer control receipt; it is not mislabeled as a real candidate execution.

Two parent-controller failures are retained and accurately scoped:

1. `CONTROLS-EXECUTION.json` / `CONTROLS.stderr`, exit 1: after eight successful reader subprocesses, the new private audit hook mishandled `os.fchmod`'s integer fd. The continuation checks the fd's Darwin `F_GETPATH` before allowing the chmod; no production correction was required.
2. `CONTROLS-02-EXECUTION.json` / `CONTROLS-02.stderr`, exit 1: after four successful supplemental subprocesses, the inherited numeric fixture's literal timestamps did not fit the current reader's timing-label sequence. Only that synthetic numeric fixture was regenerated from the actual label set.

`COMPLETE-EXECUTION.json` has actual exit **0**. It rechecks the saved successful command/result pins and the retained fixture captures, runs the corrected numeric controls, and joins them into `CONTROL-RECEIPT-FINAL.json`. It does not claim to have rerun the prior 12 subprocesses. `SCHEDULE-EXECUTION.json` and `RENDER-EXECUTION.json` also have actual exit 0. Failed parents are never relabeled successful.

## Readset, budget and all284 disposition

The pre-execution output estimate was below 30,000,000 B with a hard limit of **80,000,000 B**, below the requested 100 MB. Completed control generation reported **18,398,226 B** before the final small execution/readset/report accounting; `FINAL-INTEGRITY.json` records final payload and allocated-byte accounting. No tree copy, large output corpus or multi-GiB read was performed. The largest explicit reference read was the existing ~9.6 MB registry. Metadata for the 753 source rows was checked for stability; consulted source/module bytes were checked against the qualified manifest. This task did not repeat a fresh B1Inputs capture/check or whole-source qualification.

The explicit derivation readset is in `READSET-AND-BUDGET.json`; final input pins and the read-only import inventory are in `FINAL-INPUT-READSET.json`. Inputs comprise QG capture/source/qualification/R4 and their small pinned wrappers; selected historical reader/schema/fixture definitions; current reader and schedule source dependencies; the current registry/overlay/catalog; approved dependency-context metadata; and the Python profile/external-declaration/closure JSON referenced by QG. The Python closure **document** is checked; this task does not reopen all external package files or rerun provider/PG qualification. Generated fixture captures are pinned separately. The import inventory is an explicit read-only inventory, not a claim to be a complete OS-level trace of every child-process read.

**all284 historical timing is not reused.** No `v25-m1-all284-diagnostic-20261113-01` raw command/intent/terminal file was opened for these new controls. The old supplemental helper contains a historical-original-interval probe, but that helper was only inspected; the probe was not executed. Fresh numeric predicates are synthetic and the new real-artifact structural audit deliberately remains UNKNOWN without original timing. Historical CONTROL-EXITS and old timing findings are not transferred to r18g as new evidence.

This is **not an archive eligibility finding**. Historical helper text, old qualification documents and retained audit graphs may still contain all284 references. The archive reviewer must independently adjudicate transitive references and active owners; lack of direct consumption here does not authorize deletion or archival.

## Coordinator handoff

Use `SCHEMA-SUPPLEMENTAL-HANDOFF.json` and `FORWARD-ACCEPTANCE-INPUTS-FINAL.json` to bind this domain into the final seven-domain qualification and successor package. No historical acceptance list, sealed lane or consumed r18f execution was modified. The final reader pin and final schema/recipe/schedule pins must replace their precise forward consumers when the coordinator renders that package. This delivery grants neither independent/root acceptance nor runtime release; the previously required fresh-prefix route remains in force.
