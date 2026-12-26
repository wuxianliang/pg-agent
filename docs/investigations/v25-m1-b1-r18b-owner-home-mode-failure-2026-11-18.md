# r18b FULL1 launch — owner-home mode failure (2026-11-18)

## Observation

The one-shot `r18b` launch was invoked as:

```
ROOT-OWNED-VALIDATION.py --root-release-sha256 7925fbe6ecafd822cbf335d7829806dba4be17627a1fec63bbfb1137535c4dae FULL1_ONLY
```

The validator spawned the outer, and the outer exited **2 before starting any B1
command** (`commands_started: 0`). Its stderr was exactly:

```
b1_full_private_home
```

The validator then failed at `postflight.original_outer_terminal` while reading
the absent `run-01/guardian/batch/result.json` and wrote
`run-01/owner/launcher-failure.json` (FileNotFoundError). No PG server/client,
provider, carrier, or business command started. Runtime was seconds, not the
4,216 s of the r17j FULL1 attempt.

## Root cause

`m1_b1_outer`'s full-entry bootstrap requires the process `HOME` to be a
0700 directory inside `prompt-exports`. The lane's `owner-home` was created by:

```python
(L18 / 'owner-home' / sub).mkdir(parents=True, mode=0o700)
```

`pathlib.mkdir(parents=True, mode=0o700)` applies `mode` only to the final
component. The intermediate `owner-home` was created with the process umask
(0755 here), while `cache/config/data` were 0700. The bootstrap therefore failed
closed with `b1_full_private_home`. This is a lane-construction mode defect, not
a B1 business failure.

## Disposition

- `r18b` is consumed and preserved byte-for-byte, including the failed
  `run-01/owner/*` evidence. No in-lane retry, no hot-patch of the sealed lane.
- A new lane revision `r18c-full1-release-01` is built from the same accepted
  `r18b-source-refresh-01` qualification and the same source aggregate
  `db592937817e39bd133a3488b8ade0e7838efb488d39a6c4af7082e442b3d903`.
- The `r18c` builder sets `umask 077`, creates `owner-home` explicitly with
  mode 0700, and creates the three XDG subdirectories with mode 0700.
- `r18c` requires a fresh independent review, PREPARE, and the authorized FULL1
  launch. No production/B1/M1 acceptance is claimed by this document.
