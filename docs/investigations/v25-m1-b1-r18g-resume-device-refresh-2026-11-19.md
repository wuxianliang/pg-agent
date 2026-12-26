# r18g resume device refresh — independent diagnostic handoff

2026-11-19. **Device-only forward rebind is supported by the checked evidence. Old QG2 inputs fail on current16777229; new declaration and actual capture/check are required before V5.** No observed non-device change in the declared rows. Old16777231 V4 PASS remains unchanged and is not current-device acceptance. B1 UNVERIFIED.

`ROOT = /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

`B = ROOT/prompt-exports/v25-r18g-e11-rss4-build-20261119-01`

`REV = ROOT/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`

`QG2 = REV/r18g-e11-rss4-source-refresh-02/qualification`

`D = B/RESUME-DEVICE-DIAGNOSTIC-01`

## Exact evidence

| Artifact | Bytes | SHA256 |
| --- | ---: | --- |
| B/RESUME-DEVICE-OBSERVATION-01.json (root supplied) | 1023 | `575368caa3314e747df72a689b5d4fccdf807094d9429a02d906ed1131b349f0` |
| D/OLD-INPUT-CAPTURE-EXECUTION.json | 3771 | `d06ac1acb5e72cab9e0204c045d0d7de74adf5c744350111312d52d2ac94d72e` |
| D/DECLARED-READSET-COMPARISON.json | 2509 | `316a74ce1d4af6fc98900426e65c962ab3584a5b272cc02099b9493cd41bcf67` |

One authorized diagnostic ran the unchanged B/CAPTURE-R18G.py using QG2/CAPTURE-INPUTS.json, approved Python -I -B and the saved seven-key capture environment. Actual exit1: `ContractError: b1_binding_current_metadata`. D/OLD-INPUT-CAPTURE.json was **not created**. No tests, old qualification mains, PG/provider, PREPARE/launch or archive work ran. Only the two new O_EXCL/0600 diagnostic records and this report were written; no declarations/old receipts/source/renderers were modified. No diskutil query was repeated.

The current root/Data/venv device is16777229, replacing recorded16777231. Supplied volume observation: APFS disk3s1,4096-byte device block/fragment, UUID D2FF7F10-4765-4C24-9445-3CB06D3D45C3, group F90BDAB1-0793-490C-95BA-928747A1E732. Old prefix observation has no UUID: **UUID continuity is unproven**. Returning to an earlier device number is not restoration of an earlier accepted epoch. F15056883712 is an observation, not admission.

## Metadata stability result

Checked only explicit declaration/capture/closure lists, not an arbitrary graph or disk scan:

- 4341 declared row occurrences,3175 unique paths (2538 files/637 directories), all now16777229. Production `_binding_observe` with only device replaced matched bytes, inode, size, times, mode, uid/gid, xattrs and read stability for every unique row; zero errors. Unique declared file bytes hashed3183903645, including archive/package records.
- 1456 QG2 formal external file records each differ in exactly device; no other file-record differences.
- 112 Python closure path/size/SHA tuples all match; all currently on16777229. The closure does not record historical inode/time/device, so no unsupported venv metadata continuity claim is made.
- ROOT device stayed stable throughout. **Package exact sets were not re-enumerated**; the new actual capture/check must do that. Comparison JSON's empty `formal_external_nondeveloper_errors` is its literal key for unexpected non-device file-record differences.

## Concrete minimal implementation

1. **Create a fresh device qualification directory and new external declaration.** The reusable precedent is `ROOT/prompt-exports/v25-r18f-build-20261118-01/QUALIFY-R18F.py:41–61,99–115`; it is not located under QF. Adapt it, do not execute unchanged old752/6c7f/device31/FULL1 logic. Copy the exact QF/EXTERNAL-R18F-DECLARATION.json selected by QG2; change only document.current_device and each current.device31→29. **Keep schema previous_device16777226, transition and all previous rows unchanged.** Assert canonical inverse equality and retain a separate observed31→29 receipt. `m1_b1_identity._binding_rows:132–141` requires that fixed baseline; setting schema previous_device31 is wrong.
2. **New CAPTURE-INPUTS and actual capture/check.** Keep source753/9b068. Reuse QF/PYTHON-CLOSURE-R18F.json at its existing path and tuple (21916 B/SHA `6b6ffa824d29d405893db612c33dd883e87ea7986e3ff6f57756992005ab5a03`); its bytes remain valid. B/CAPTURE-R18G.py needs no edit: pass new absolute input/output paths. Save execution and capture O_EXCL. This invokes the original exact-set, external and runtime-Python predicates; the failed old-input capture is retained.
3. **Emit typed capture delta/current-input qualification.** Source rows/aggregate must equal accepted QG2; Python should remain exactly equal if closure path is retained. Permit external device changes and the specifically named new declaration record/reference only (new document path/hash/inode/time necessarily change); check all other rows and restore pins. Recheck required installed tools/prepared-cache records as in old QUALIFY-R18F:71–91, without forcing system-volume tools onto the Data device. Bind accepted QG2 source qualification, new capture/check, observation and no-source-change-relative-to-QG2. Do not relabel old executions current.
4. **Forward current capture into reader/reference wrappers.** Adapt fresh versions of `REV/r18g-schema-supplemental-rebind-02/REBIND.py`, `WRAPPER.py` (`qualification`, `render`, mapping25–42), and completion metadata. Old logic expects a fixture source delta and equal non-source capture; replace that with same-source plus bounded device/declaration delta. New INPUT-IDENTITY-REFERENCE must pin the new capture. Preserve47 prefix bodies; preserve48 FULL bodies/15 production pins when forwarding that route. Old payload/controls remain historical. Do not rerun ASSEMBLE-QG2-SEVEN-DOMAINS.py in place; retain its accepted handoff plus an explicit authenticated current-device/current-input handoff, or emit a new assembly only at fresh paths.
5. **Generate V5 after those records exist.** In B/PREFIX-RENDERER-R18G-V4.py, current Q/RG/qualification selection is at24–25/185–209; device31 is enforced/emitted at232,246,285,294,394,407,426,505,516. New V5 must consume the authenticated current-input handoff/capture, declaration and reader reference (selection at449), then regenerate wrapper/spec/argv and dependent pins. Updating device constants alone is insufficient. Preserve helperV2 and the accepted terminal-order correction. Keep old E11 source lineage; a device-forward no_source_change=true means relative to QG2, not that E11 never changed source.

A new current-device policy/writer evidence and independent/root reserve disposition must precede final render. Same caps/delta548864/R183848960 may be proposed with current applicability/floors; old31 acceptance does not automatically authorize29. No1MiB allocation floor follows from f_bsize. No account/disposition/TARGET was created by this review.

## Reuse and remaining blocker

Source qualification and source-bound E11/REBASE136/W1/domain45/R4 behavior can be explicitly reused with unchanged source and honest historical-input labels; no fresh seven-domain execution is indicated. The r18f precedent already reuses original R4 by exact source/function identity without inventing another execution. New domain2 capture and domain7/current-reference joins remain necessary. The current blocker is stale external/capture/reference/device bindings, **not source behavior or terminal logger correctness**.

This handoff supports implementing new declaration → actual capture/check → typed forward qualification/reference → V5. It is diagnostic/planning evidence, not current-device qualification, reserve adoption, package/runtime acceptance or launch authority. No further broad investigation or repeat production tests is requested.
