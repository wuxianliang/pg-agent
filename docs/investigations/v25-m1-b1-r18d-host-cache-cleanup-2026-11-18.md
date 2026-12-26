# v25 M1/B1 — r18d host-cache cleanup (2026-11-18)

## Trigger

`docs/investigations/v25-m1-b1-r18c-full1-a4-source-controls-failure-2026-11-18.md`
states that a new PREPARE cannot pass the disk gate until host caches are
cleaned. This record documents exactly which regenerable host caches were
removed, the measured free-space change, and what was deliberately preserved.

## Disk gate (unchanged, from `LITERAL-SPEC`)

- `free >= spec['budget']['start_free_bytes']` = `13,958,643,712` B (13 GiB)
- `statvfs.f_bavail * f_frsize - R_unmaterialized >= 13,958,643,712`
  with `R_unmaterialized = 2,478,190,592` B for the full1 lane.

## Before

| item | bytes |
|---|---|
| `statvfs('/System/Volumes/Data').f_bavail * f_frsize` | `14,446,735,360` |
| `free - R_unmaterialized` | `11,968,544,768` |
| deficit against `13,958,643,712` | `1,990,098,944` |

## Removed (regenerable caches only, no evidence, no toolchain)

| path | size |
|---|---|
| `~/Library/Application Support/Google/Chrome/OptGuideOnDeviceModel/2025.8.8.1141` | 4.0 GiB |
| `~/Library/Caches/Google` | 299 MiB |
| `/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/C/clang` | 94 MiB |
| `/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/C/com.google.Chrome.helper` | 85 MiB |

All four are content-addressed or re-downloadable vendor caches (Chrome
on-device model, Chrome HTTP cache, Clang module cache, Chrome helper temp).
None is referenced by any v25 lane, pin, or evidence file.

Deletion was executed with an explicit four-entry allowlist that refuses any
other path; each target was checked with `test -d` and its resolved absolute
path printed immediately before removal.

## After

| item | bytes |
|---|---|
| freed | `4,685,762,560` (4.36 GiB) |
| `free` | `19,132,497,920` |
| `free - R_unmaterialized` | `16,654,307,328` |
| margin over `13,958,643,712` | `2,695,663,616` |

Both gate limbs pass with ~2.7 GB of headroom, which is comparable to the
r18c start state (`~18.7 GB`) minus the retained r18c run scratch.

## Deliberately preserved

- `prompt-exports/**` (all sealed lane evidence, including the 4.3 GiB
  `r18c-full1-release-01/lanes/full1/run-01` scratch) — never a cleanup target.
- `prompt-exports-archives/**`.
- `~/.rustup/toolchains/1.96.0-aarch64-apple-darwin/**` and `~/.cargo/bin/**`
  (the approved Rust toolchain restored for r18b; `B01` dependency).
- `~/Projects/pg-agent/.venv/**` and the approved `PYTHON-CLOSURE-R17` pin.
- `prompt-exports/v25-m1-a3-coordinator-20261110-01/independent-01/batch/cargo-home`
  (125 packages, 7,997 dependency files).
- All `v25/` source, lane packages, and review documents.

## Consequence

No evidence was deleted, so the r18c lane remains byte-for-byte preserved and
`r18b`/`r18c` review inputs stay valid. The cleanup changes no pinned byte;
it only changes the host free-space state consulted by PREPARE.

Machine: macOS, `wxl`, `/System/Volumes/Data`; recorded at
`2026-11-18T17:5x+08:00`.
