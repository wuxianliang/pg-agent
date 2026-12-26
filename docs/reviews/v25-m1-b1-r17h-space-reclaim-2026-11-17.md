# v25 M1/B1 — r17h space reclaim (B1), 2026-11-17

Status: **COMPLETE — bounded cache reclaim only.** One round, evidence-preserving.
Task: checklist `prompt-exports/v25-r17h-static-acceptance-and-space-reclaim-2026-11-17.md`, item **B1**.
HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, branch `v25/m1-b1-closeout-2026-11-15` — unchanged, no Git write.
Manifest: `prompt-exports/v25-r17h-space-reclaim-20261117-01/SPACE-RECLAIM-R17H.json`.

## Result

| | before (07:44Z) | after (07:49Z) | delta |
|---|---|---|---|
| `df -k` available | 14,493,844 KB | 14,516,256 KB | +22,412 KB |
| `du -sk .` | 63,227,420 KB | 63,227,380 KB | −40 KB |
| `du -sk prompt-exports` | 53,762,576 KB | 53,762,560 KB | −16 KB |
| `du -sk prompt-exports-archives` | 9,170,864 KB | 9,170,828 KB | −36 KB |

**Reclaimed: 58,139 bytes (56.8 KiB) across 5 deleted items**; block-rounded `du` delta 52 KB.

The `df` delta is **not** attributable to this work: the filesystem is shared and a sibling agent
was creating files under `docs/reviews/` and the r17h revision root throughout. The `du` deltas
bound the actual reclaim. The whole-tree `du` total is likewise non-additive for the same reason
(it moved −40 KB while the two roots moved −52 KB).

## Deleted (all resolved paths printed and verified inside an approved root before removal)

| Path (relative to worktree) | Bytes | Kind |
|---|---:|---|
| `prompt-exports/v25-m1-a2-20261109-01/.DS_Store` | 6,148 | Finder metadata |
| `prompt-exports/v25-m1-a2-20261109-01/candidate-01/.DS_Store` | 6,148 | Finder metadata |
| `prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home/.DS_Store` | 6,148 | Finder metadata |
| `prompt-exports/v25-m1-a2-20261109-01/candidate-01/cargo-home/registry/.DS_Store` | 6,148 | Finder metadata |
| `prompt-exports-archives/__pycache__` | 33,547 | Bytecode cache (1 file) |

Every target was `realpath`-resolved, confirmed to sit under `prompt-exports/` or
`prompt-exports-archives/`, and confirmed not to be a symlink. Removal used one `rm -rf` with a
`${ROOT:?}`-guarded literal absolute path plus the four `rm -f` calls. No `.tar.zst`, revision,
lane, `attempts/`, `signed/`, `run-01`, preflight, receipt, or `docs/` file was touched, and the two
sibling-owned paths were not read for write or modified.

## NO-GO table

| Candidate | Size | Why it was not deleted |
|---|---:|---|
| `prompt-exports/v25-m1-b2-process-api-probe-20261111-02/target/` | 32,219,895 B (30.7 MiB; `du` 31,772 KB) | **Pinned by its own receipt.** The scoped greps were clean — 0 hits in `docs/reviews/*.json`, 0 in any `docs/**/*.json`, 0 in the r17h revision root — but `…/v25-m1-b2-process-api-probe-20261111-02/MANIFEST.json` enumerates **127 `target/` entries**, and `MANIFEST.sha256` seals that manifest. Deleting would break an existing closeout receipt. |
| `…/dp2-v6/__pycache__` | 8,118 B | Listed in `dp2-v6/PRIVATE-MODES-v6.json` under `cache_modes_fixed`. Immaterial size; skipping keeps the mode receipt internally consistent. |
| `prompt-exports-archives/*.tar.zst` | 8,996,251,993 B logical (8.38 GiB; `du` 8.75 GiB), 301 files | Sealed snapshot archives — never-delete class. Sole copy. |
| `prompt-exports/**/*.tar.zst` | 568,721,695 B (542 MiB), 145 files | Same class. Includes `intermediate-archives-20261113-01/intermediates-20261113-01.tar.zst` (568,715,359 B). |
| Revision store `…/dp2-v6/revisions` | 21,570,272 KB (20.57 GiB) | Sealed revisions including r17h; needs root policy, and r17h is not yet root-accepted. |
| Historical `prompt-exports/*` lane dirs | ≈31,408,164 KB (29.95 GiB) after the 3gib tree | Evidence-bearing provenance. Largest: `v25-m1-b1-3gib-c01-20261114-01` 21.3 GiB, `v25-m1-recovery-r5-current-entry-preparation-20261113-01` 4.23 GiB, `v25-m1-b1-wp1-dp2-20261114-01` 2.85 GiB, `v25-m1-b1-validation-preparation-20261113-01` 2.63 GiB, `v25-m1-p0-repair-20261109-final` 2.63 GiB, `v25-m1-recovery-r5-current744-preparation-20261113-02` 2.61 GiB, `v25-m1-a4-full-archive-resume-20261111-04` 2.38 GiB. |

### Note on the "15 byte-identical `.tar.zst` archives (~140 MB)" figure

That figure **could not be reproduced from the current tree** and is not asserted here:

- 446 `.tar.zst` files total, 9,564,973,688 B (8.91 GiB logical).
- SHA-256 over all 47 archives ≥10 MB (9,453,278,643 B) found **0 duplicate groups, 0 extra copies**.
- No 15-member equal-size group exists at any size band.
- The only byte-identical archive population is **144 × 44 B empty control fixtures** (6,336 B)
  under `v25-m1-recovery-external-binding-20261112-01/runtime-03/controls-01/`, which are
  intentional test fixtures and are preserved.

The 8.5 GB and 20.9 GB figures in the checklist do reconcile: 8.75 GiB of archives and
20.57 GiB of revisions on disk.

## Policy options (sizes are measured; none was executed)

| Option | Potential reclaim | Consequence |
|---|---:|---|
| P1 — keep everything | 0 B | No change; caches already reclaimed. |
| P2 — retire or deduplicate sole-copy snapshot archives | up to 8.75 GiB | Destroys the only copy; requires an explicit root decision and proof of an independent second copy. |
| P3 — seal a successor revision, then prune superseded revision trees | up to 20.57 GiB | Blocked on r17h root static acceptance (A2) and a sealed r17i/successor; cannot be done by a reclaim task. |
| P4 — retire large historical `prompt-exports/*` lane dirs | up to ≈29.95 GiB | Destroys lane provenance for r5/a3/a4/b1-preparation runs. |

**Material reclaim (~8.4 GiB archives, ~20.6 GiB revisions, ~30 GiB historical lanes) was NOT
performed.** It requires an explicit root policy decision; this round reclaimed only provably
disposable cache artifacts (56.8 KiB) and produced this decision table.
