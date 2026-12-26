# R18G current-device inputs — independent review

2026-11-19. **PASS within current-device/input qualification scope; no blocking finding.** The concrete handoff supports a separate root current-device-input acceptance for V5. This review does not accept reserve policy, capacity, package, prefix/runtime or B1 results. B1 remains UNVERIFIED. Old QG2 controls are not represented as executions on device16777229.

Read-only evidence review: inspected the qualification producer and unchanged capture script, actual execution receipts, delivery inventory, declaration/capture endpoints, tool/cache records and prefix reference. Independently hashed delivery/direct input pins and compared recorded JSON using canonical, type-sensitive serialization. No capture, tests, cache verification functions, PG/provider, renderer, signing, PREPARE or launch were run. Only this new report was written.

## Evidence and exact pins

B = `prompt-exports/v25-r18g-e11-rss4-build-20261119-01`.
REV = `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`.
QD = REV/`r18g-resume-device-refresh-01/qualification`; QG2 = REV/`r18g-e11-rss4-source-refresh-02/qualification`.

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
| QD/CURRENT-DEVICE-INPUTS-HANDOFF.json | 5178 | `2d718aebe41133c22e3317e07d158e0da2f153a7db16210b750b087e5ad72375` |
| QD/FORMAL-B1INPUTS-CAPTURE-RESUME.json | 1215051 | `90d9ebecf9b82e10fd174b09685a4c76d34c2d44643cc0f2a9d743cb01a831aa` |
| QD/QUALIFICATION-DELIVERY.json | 13618 | `81b5a1565e3db78c9aef61ac90b658c42b66bc50df27cea36a9d6125faa51213` |
| QD/CURRENT-DEVICE-INPUT-QUALIFICATION.json | 5536 | `eb4dec5a8fcc532ac25485940f17a6c543aec3a11e1cbe9e6a2fd011f675fee9` |
| QD/EXTERNAL-RESUME-DECLARATION.json | 4670303 | `19098b9b9530972483ff03bf5a2d19454c9416ca983b6147a6957a298209b347` |
| QD/CAPTURE-DEVICE-DELTA.json | 3436 | `3dc328e07a1de83dcee97253746542ca2e40848851c3c76d4ca1a4f0d37fe370` |
| QD/PREFIX-INPUT-IDENTITY-REFERENCE.json | 2190 | `2851475dddf63bbf459c94a0322c1097b4a471acbba4f80970c8c91455ad15c2` |
| QD/CAPTURE-EXECUTION.json | 1955 | `fb36f5ccc31dc38c6d45c6fed6630ebae9f11a4aada01b4e347df23918129ae8` |
| B/QUALIFY-RESUME-DEVICE-R18G-V1.py | 16198 | `0361a72b49ab19fbb83348fc64b0290900feeb52fb4725d64d770a840a2bd381` |
| B/QUALIFY-RESUME-DEVICE-EXECUTION-01.json | 3083 | `e501eecd4007e36a32fc4508bc511a3e50789dc2a9f86d432fc3ec7512182008` |
| B/RESUME-DEVICE-QUALIFICATION-HANDOFF-01.md | 5998 | `04c1600667012770b1eef538526974b8d61558517411a91fd6710e30ab63dee2` |

All26 distinct delivery file/input/producer tuples (including12 produced files) matched bytes/SHA/mode. The17 direct pins in handoff/qualification/prefix reference also matched, including the Python closure and source Python profile. Delivery is an inventory, not a seal. Further subordinate exact tuples remain reproducibly available in the pinned delivery and handoff.

## Findings

1. **Actual execution is distinguished from review.** Outer qualifier and child capture receipts both record exit0/empty stderr. Child used the installed Python with `-I -B` and the documented seven-key environment; it emitted source753, external1456 and Python112. The pinned unchanged `CAPTURE-R18G.py` calls original `B1Inputs.capture()` then `inputs.check()` before writing `check_completed=true`. The producer only emits its completed handoff after capture and read-only tool/cache predicates succeed. No historical failed capture was relabelled.

2. **Exact declaration transition.** Schema `previous_device=16777226` remains intact. Only document `current_device` and4341 current-row device integers change16777231→16777229, across8 packages/3175 unique declared paths. Independently reversing those fields reproduces the old declaration's exact original canonical bytes, not merely Python `==` equality. Previous rows, transition authority, package/archive/restore endpoints remain unchanged. Historical31→29 context is separate from schema baseline26→29. UUID continuity remains explicitly unproven.

3. **Typed capture delta is narrow and honest.** New/old capture key sets match exactly. Source, Python, root and `check_completed` are type-sensitive equal; source is753/`9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`, Python has112 full-entry files. Of1456 external records,1455 change only device31→29. Exactly one declaration path/record is replaced, with its new size/hash/inode/times; `external_binding` follows that record and `binding_scope.current_device` changes. Constructing this exact projection reproduces the complete new external JSON, including unchanged restore mappings. Capture inputs differ only in the declaration pin. `whole_capture_equal=false` and `whole_live_equivalence=false` are correct.

4. **Tool/cache claims are appropriately bounded.** All9 tool previous/current records independently compare equal except device; recorded devices are31→29 and changed-key lists are `[device]`. The producer re-observed each through `file_record`, rather than substituting the device field. Prepared-cache logical record and dependency verification exactly equal the retained old record:125 packages/7997 dependency files. The actual successful producer invokes original inventory/exact-set/byte predicates. Its separate current metadata artifact records12432 scoped rows on device29. This establishes current observations plus retained logical identity; it does not establish previously unrecorded inode/time continuity. This review compared these records and producer logic without re-running those predicates.

5. **Prefix/source authority joins hold.** Prefix reference pins the new capture and typed qualification, unchanged candidate source and Python profile, plus unchanged QG2 root source acceptance `bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c` (4834 B). Its `qualified_reference=true` describes actual capture/check, while current-device acceptance and independent/root/static flags remain false. Handoff source equals the actual capture source; Python closure retains its original path/size/SHA. No FULL-reader widening or historical control replay is implied.

## Root/V5 handoff

Root may now issue its separate, exact-pinned current-device-input adoption referencing this review, the handoff SHA above and the unchanged QG2 source acceptance. Keep QG2 and this handoff's false creation-time acceptance flags byte-frozen; the new root receipt carries the later adoption. Keep reserve/package/runtime/launch/prefix/B1 acceptance false in that receipt.

V5 must consume the authenticated current-input handoff/new capture/declaration and current device16777229 while retaining QG2 source authority. This review establishes compatibility of the supplied current-input evidence; it neither reviews forthcoming V5 guard implementation nor transfers old device16777231 reserve acceptance. No remaining blocker was found for creating the scoped root device-input receipt.
