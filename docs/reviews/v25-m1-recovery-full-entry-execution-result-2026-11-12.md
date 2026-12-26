# FULL entry runtime-01 — failed launcher delivery

2026-11-12. **Private launcher FAIL; 21 controls UNRUN / 0 executed.** No driver/test result, B1 acceptance or M1 completion. PG owner NONE. First unexpected runtime failure stopped the only attempt; no repair/retry/source change followed. Root directed direct inspection, so no failed-delivery audit was constructed or run. R4 remains preparation only.

Runtime: `prompt-exports/v25-m1-recovery-full-entry-20261112-01/runtime-01/`. Formal source743 remains `bec0191fd3b1715d53e7d27a0468dc6eda599dae67718eae3a654f10cdc3e559`; branch `v25/m0-baseline`, HEAD `324ca7396b7f72ce5de8555766162bed618a630f`. Frozen plan, coordination log, static delivery/review and earlier private artifacts were preserved. No PG, Cargo, provider, real B1 capture, full, archive or Git writes.

The single planned part was `focused-21`, retaining the original formal test/IDs/bodies and FULL bootstrap. A root-authorized private record-only Popen controller was prepared; it never ran. Private preparation statically supplied the missing `sha256=sha` alias for the copied source collector and removed the private default SIGALRM, leaving the original finite owner's 240s driver timeout/cleanup. Earlier preparation versions remain immutable and UNRUN. None of these preparations constitutes a control result.

## Actual failure

The only launch attempt used the explicit sanitized UID501/CF environment, approved base Python `-I -S -B -c` root/payload hash bootstrap and pinned `LAUNCH-v3.py`; complete submitted argv/cwd/environment are in `execution/EXECUTE-COMMAND.json`. Tool session37459 terminated with actual exit1. The private wrapper's PID/PGID/birth and group observation were NOT_CAPTURED; no cleanup PASS is claimed from later absence.

| Raw artifact | Bytes | SHA256 |
|---|---:|---|
| `execution/WRAPPER.stdout` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `execution/WRAPPER.stderr` | 880 | `c03ccc835db7ffb825e6c22035a14b8bce74889915c1e1e1ed4d226036a8b19e` |
| `FROZEN.json` | See manifest | `81164b6fe34a0504ea4664976401fd410d56694f0972434da6d2eb567a4c0ab6` |
| `LAUNCH-v3.py` | 2863 | `69adcc25d5f8113963a25853e9a2987230157291f4af39b60e1e0d2ec5fca3e1` |

Original stderr ends `TypeError: dict() got multiple values for keyword argument 'owner'` and identifies `LAUNCH-v3.py:14`. That line builds `dict(**spec, ..., owner=outer.process_identity(...), ...)`, while the frozen `CONTROL-COMMAND-v2.json` already has `owner="original finite owner outside child OS guard; driver guards its minimal children"`. This exact duplicate-key construction is the static localization of the observed TypeError.

The exception precedes the `store.write('COMMAND.json',...)` and `owner.owned_b1_command(...)` calls. Current direct observations: `execution/owner/` exists and is empty; `execution/controls/`, its result.json and `execution/popen-trace/` are absent. No owner intent, spawn evidence, driver terminal or child terminal exists. These facts and source order establish that this path did not reach driver Popen; they are not an exhaustive native-process observation or a fabricated zero-child cleanup terminal. All21 controls, dependency import ability, two-stage identity observations and minimal-child environment observations remain UNRUN.

## Frozen and after observations

`seal/AFTER-FAILURE.json` retains the full current after-state. `seal/FAILURE-OBSERVATION.json` records the exact failure, uncaptured fields and absence observations. The typed metadata/xattrs/bytes and exact-set checks matched:

- Source743 and aggregate before=after.
- All930 meaningful readset records and9 prior static artifact records before=after; explicit static exact set, dependency exact set135 and executable symlink identity unchanged.
- Own static parent metadata unchanged after the explicitly recorded runtime-01 mkdir transition.

The readset covers current source, explicit plan/log/static report/review, approved135-file dependency closure/manifest, and actual private wrapper/test inputs. It excludes R4's private preparation and historical p0/catalog/external evidence trees. It does not claim those excluded trees were reverified.

Freeze-time free space28019183616 bytes; post-failure observation28067508224 bytes. Private allocated bytes at the post-failure observation1277952, below128MiB. These are separate observations, not driver resource qualification. No driver RSS/sample/cleanup evidence exists.

`seal/DELIVERY-MANIFEST.json` binds this report, frozen/after observations, original raw streams, actual command and all existing runtime files. Its own bytes and its containing seal directory's self-mutating metadata are explicitly excluded from self-inventory; the manifest's SHA is supplied separately. Files/directories were created0600/0700/O_EXCL; no old evidence was chmodded. Source writes and execution remain stopped. Root will inspect this failed delivery and separately authorize any new private candidate.
