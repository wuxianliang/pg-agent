# R18G WP1-DP2 archive eligibility — independent narrow review

2026-11-19, observation **07:25:34 CST**. **RETAIN EXPANDED / NOT ELIGIBLE for whole-top-level pack with expansion removal under the current successor closure.** Exact candidate: `prompt-exports/v25-m1-b1-wp1-dp2-20261114-01`.

A current RG2 consumer directly opens a file inside this root. The investigation stopped at that positive dependency, as requested; no arbitrary historical graph, recursive disk inventory, owner scan or compression estimate was performed. No source or prior pinned report was modified; no tests, archive, deletion or launch was executed. This is not the separate final qualification/RG2 review.

## Decisive live dependency

Let `REV = prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions` and `RG2 = REV/r18g-schema-supplemental-rebind-02`, within the existing bound worktree `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`.

`RG2/full/full-reader-r18g.py` is **78505 bytes / `a7827c7c22cf21afbcaca48ac7e31ca06db7708fd1769685da7ce191c0cef15e`**. Its actual source contains:

- **Line159:** `APPROVED_CONTEXT_PIN` points to the absolute WP1-DP2 path `APPROVED-DEPENDENCY-CONTEXT-v4.json`.
- **Lines160–164**, `approved_dependency_context()`: `Path(APPROVED_CONTEXT_PIN['path']).read_bytes()`, verifies exact size/SHA, parses the document and returns `archive_manifest_sha256`, `packages`, `files` and `names`.
- **Line483:** the command-row validation path calls `dependency_transition(row.get('dependency_before'), row.get('dependency_after'), approved_dependency_context())`.

The target currently exists and independently hashes to **54641 bytes / `8677a620f5262dbc9bcf5df7b25f1393fc6f10e902810ab1036861d9cc899d23`**, exactly the fixed reader pin. This is executable input consumption, not a historical citation. Removing the expansion would make this read fail, even if all other WP1 outputs were historical or replaced.

The reader is selected by the current RG2 handoff and final forward inputs:

| Current selecting record | Bytes / SHA256 |
| --- | --- |
| `RG2/SCHEMA-SUPPLEMENTAL-HANDOFF.json` (`/reader`) | 10598 / `1dd89e15a0c420bba2c87f91c7ef10a896f34baa08d3e0d542082f9e90bf0341` |
| `RG2/FORWARD-ACCEPTANCE-INPUTS-FINAL-02.json` (`/inputs/0`) | 7420 / `fe907ee84aa23a34ede3839afaa13fe646a2303e67cd8b67e982755c978e9016` |

Both records bind the exact reader tuple above. A zero literal match in the321 visible `v25` files does not override this active private-reader dependency.

There is a second, inherited preparation dependency: `REV/r18f-full1-release-01/lanes/full1/STATIC-READ-PINS.json#/pins/15` names the same WP1 file. That PREPARE implementation at lines72–74 iterates the explicit static rows and calls `verify`; lines28–30 directly read and hash each path. The old lane is consumed/stale, so this is a constraint on inherited successor preparation, not permission to rerun it. The current RG2 reader alone already proves retention is necessary.

## Archive mechanism and limits

The decisive current reader uses a fixed absolute `Path.read_bytes()`; there is no archive lookup, restore mapping or alternate-location parameter on that read. A verified archive preserves bytes for later restoration, but the archive file itself does not satisfy this expanded-path read. No already-existing transparent archive substitution is selected by this consumer. Normal restoration would have to recreate the required expanded path before the read; this review does not invent an on-demand restore scheme, a copied replacement, symlink, subtree carve-out or pin rewrite.

The coordinator reports the previous seven eligible roots successfully packed, A2 retained, QG2 postpack capture/check exit0 with exact equality, and about15.09GB free. Those facts do not remove this WP1 dependency; the current free-space shortfall is not grounds to reinterpret it as historical-only. The reported WP1 size (2,983,868 KiB) was not remeasured and does not establish reclaimable capacity under this disposition.

**Actionable conclusion:** exclude this exact WP1-DP2 root from the current whole-top-level pack/remove set. Any future relocation/rebind or restore-aware consumer change needs its own concrete implementation and review before eligibility can change; none was performed here. This report identifies a sufficient blocker, not an exhaustive list of every WP1 dependency. **B1 remains UNVERIFIED; no package or runtime acceptance is implied.**
