# v25 M1/B1 — r17h capacity unblock (host-level), 2026-11-17

Status: **COMPLETE — host capacity only.** This act does not authorize PREPARE,
FULL1/FULL2 execution, lane/prefix acceptance, B1 acceptance, or M1 completion.
HEAD `324ca7396b7f72ce5de8555766162bed618a630f`, branch
`v25/m1-b1-closeout-2026-11-15` — unchanged, no Git write.

## Why this act was required

`lanes/full1/PREPARE.py:139` asserts

```python
assert free - reserve['R_unmaterialized'] >= 13958643712, 'reserve_adjusted_start_13GiB'
```

with `R_unmaterialized = 2,478,190,592` (Q05 total). The gate therefore requires
`free >= 16,436,834,304` bytes before PREPARE may start.

| | bytes | GiB |
|---|---:|---:|
| Free measured at 08:20Z (before) | 14,832,926,720 | 13.814 |
| Required (`13 GiB + R_unmaterialized`) | 16,436,834,304 | 15.308 |
| **Shortfall before this act** | **1,603,907,584** | **1.494** |

Line 98's first assertion (`free >= 13,958,643,712`) already passed; only the
post-reserve floor failed. The 13 GiB floor and the Q05 reserve were **not**
changed, and `PREPARE.py` was **not** edited.

## What was reclaimed

No repository evidence was touched. Every target is outside
`prompt-exports/`, `prompt-exports-archives/`, `docs/`, and `v25/`.

| Item | Before | After | Disposition |
|---|---:|---:|---|
| `/Users/wxl/Projects/pg-agent/.pgdata/log` (PostgreSQL 18.4 server log, 2026-08-22 → 2026-11-06 clean shutdown) | 1,802,754,021 B, sha256 `d161b7c6305df49a9ec10cfcc7ee22c6d1568e80460a86e487413f03e90fc893` | 0 B (removed) | Compressed losslessly; content preserved below |
| `/Users/wxl/Projects/pg-agent/.pgdata/log.2026-11-17.zst` (replacement) | — | 35,136,428 B, sha256 `1bbac69ed0a7e57d65bdc02d4214b26b7a39b4550611047f165765be71c3ef6b` | `zstd -t` OK; decoded length `1,802,754,021`; decoded sha256 equals the original content hash |
| `~/Library/Caches/Homebrew`, `~/Library/Caches/GeoServices`, `~/Library/Caches/com.apple.helpd` contents | — | cleared | 127,056 KB reclaim; disposable system caches, no repository content |

The server-log replacement is byte-recoverable:
`zstd -dc log.2026-11-17.zst > log` restores the exact original bytes.
No PostgreSQL process was running (`pgrep postgres|postmaster|pg_ctl` → empty),
which PREPARE also requires (`PREPARE.py:96–97`).

## Result

| | bytes | GiB |
|---|---:|---:|
| Free after (measured 16:40 local) | 16,734,306,304 | 15.582 |
| Required | 16,436,834,304 | 15.308 |
| **Margin** | **297,472,000** | **0.277** |

`PREPARE.py:139` now evaluates true with ~283 MiB headroom. The margin is thin and
belongs to a shared volume (sibling agents write under `docs/reviews/`); PREPARE
re-measures `free` itself at start, so a later dip fails the gate safely rather
than corrupting anything.

## What this does not do

- It does **not** flip any FULL1 release field. `root_final_candidate_release`,
  `root_run_release`, `source_finalization_authorized`,
  `predecessor_independently_accepted`, `production_authorized` remain `false`.
- It does **not** resolve `PREDECESSOR-ACCEPTANCE.json` (`verdict=PENDING`) or
  move `RESERVE-ADMISSION.stage` off `prelaunch_pending_independent_and_root`.
- It does **not** create a sealed successor revision and does **not** authorize one.
- It does **not** accept the prefix run, B1, or M1. B1 remains UNVERIFIED;
  M1 remains INCOMPLETE; production remains unauthorized.

## Read-only findings recorded for the successor act

1. **No stale full1 pins.** A read-only replay of `PREPARE.py`'s verification
   rows found **142 verified, 0 mismatched** across `UPSTREAM-INPUTS`,
   `original_campaign_history.pins`, `payload`/`worker_payload`/`python_closure`/
   `external_declaration`, all 20 `PACKAGE-MANIFEST.files`, the acceptance
   `authorities` + `source_and_validators`, and `STATIC-READ-PINS` (excluding the
   named coordination-log exemption at `PREPARE.py:74`). The prefix-side stale
   coordination pin does not affect full1.
2. **`production_authorized` is not a PREPARE gate.** `PREPARE.py:47–49,53,78`
   assert `root_final_candidate_release`, `root_run_release`,
   `source_finalization_authorized`, `current_controls_independently_accepted`,
   and `R4_named_function_rebind_independently_accepted`. It never asserts
   `production_authorized`, so a successor need not claim production authority
   to become PREPARE-eligible.
3. **The successor cannot be a blind path rewrite.** The old lane path occurs
   66 times across 7 files (`INDEPENDENT-ACCEPTANCE-INPUTS` 33,
   `LITERAL-SPEC` 13, `PACKAGE-MANIFEST` 6, `UPSTREAM-INPUTS` 5,
   `LANE-RELEASE-FIELD-CONTRACT` 4, `ROOT-OWNER-LAUNCH` 1,
   `ROOT-OWNED-VALIDATION.py` 1). Several of those occurrences must keep
   pointing at r17h evidence (predecessor/historical pins), so each needs
   individual adjudication.
4. **`PACKAGE-MANIFEST.json` covers 6 lane-local files** (`PREPARE.py`,
   `LITERAL-SPEC.json`, `INDEPENDENT-ACCEPTANCE-INPUTS.json`,
   `ROOT-OWNED-VALIDATION.py`, `ROOT-OWNER-LAUNCH.json`, `STATIC-READ-PINS.json`);
   any rebind changes their hashes and therefore the manifest and
   `UPSTREAM-INPUTS.package_manifest_sha256`.
5. **No large directory examined was free of surviving references.**
   `r5-static-v3` is pinned by `PACKAGE-MANIFEST.files`; the
   `v25-m1-recovery-r5-current-entry-preparation-20261113-01` tree appears in
   13 JSON receipts. Repository-side reclaim therefore remains a root policy
   decision, not a maintenance action.
