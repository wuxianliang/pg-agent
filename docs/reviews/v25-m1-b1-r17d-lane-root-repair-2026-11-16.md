# V25 M1 B1 r17d lane-root repair — 2026-11-16

**Status: STATIC REPAIR COMPLETE; FINAL STATIC VERIFICATION PASS.** Independent review and root acceptance remain required. This memo is not self-acceptance, production authorization, B1 release, or M1 completion.

All commands ran from `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` with `PYTHONDONTWRITEBYTECODE=1`.

## Defect and minimal repair

`r17d-release-01/PRODUCTION-CONSUMER.py` used `(HERE / 'lanes' / lane).resolve()` for FULL lane templates. Since `r17d-release-01/lanes` does not exist, FULL1/FULL2 `PREPARE -> assert_production_reserve -> assert_lane_templates` would fail `lane_dir:full1`. Prefix is unaffected.

Only `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/PRODUCTION-CONSUMER.py` was edited. The patch added:

```python
LIVE = HERE.parent / 'r17-wi3-rss4gib-01'
# Live lane files are rebound in place under the upstream live package.
require(LIVE.is_dir(), 'live_lane_root')
```

and changed only the lane-template base to:

```python
base = (LIVE / 'lanes' / lane).resolve()
```

All existing checks, pins, support-file `HERE` uses, `R14`, and `HERE.parents[4]` behavior remain unchanged. No live lane file or any of the six forward-repaired lane files was edited. `SEAL-R17D.py`, `VERIFY-R17D.py`, and `WRITE-R17D-RECEIPT.py` were not edited; the latter two were only moved out for reseal and restored byte-for-byte afterward.

Active consumer path: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/PRODUCTION-CONSUMER.py`

- Old: 11379 bytes, SHA-256 `b6a7de500f282ad9eb9b1796a680ced38f10a8a1c3950d6351212eaa2fdd1ac9`, mode 0600.
- New: 11534 bytes, SHA-256 `62be8d55c255be66ef0ce84133dbca348972088daa8ddd44bccfb2615bd161a5`, mode 0600.

## Preservation

All preservation directories are mode 0700 and files mode 0600. All moves used `os.rename`; new copies and manifests used exclusive creation. No new regular file was created inside `r17d-release-01/` before either reseal.

### Original consumer and original outputs

Old consumer copy:

`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-superseded-lane-root-01/PRODUCTION-CONSUMER.py`

- 11379 bytes, SHA-256 `b6a7de500f282ad9eb9b1796a680ced38f10a8a1c3950d6351212eaa2fdd1ac9`, mode 0600.

The old and prospective new active-path pins and reason were manifested before the patch:

`r17d-superseded-lane-root-01/MANIFEST.json` — 1513 bytes, SHA-256 `3e7e2bd1a6076e0eb9bbc3c0c1d8de2cc5e655d5f98a1e0de52357450ab6ff83`, mode 0600.

The ten original generated outputs were moved to `r17d-superseded-lane-root-01/pre-reseal/`. Its manifest is 6071 bytes, SHA-256 `e20d50f22bf4ebd95e6ead079b988288f0b73f454cca7ca65fb0607bfb5f4c78`, mode 0600, and contains old/new paths plus size/hash/mode for every row:

| File | Size | SHA-256 |
|---|---:|---|
| REVIEWABLE-STATIC-INDEX.json | 12649924 | `208657fab350138d7976d24db33f4d62037a27beb4b3c0e14156b09a74189fe3` |
| FINAL-CAPACITY-SEAL.json | 9071 | `2535ecced463dafefeda16d37df8c251260235d89b3da46e5e58cba8aaba8b39` |
| STAGE-RESULT.json | 16970 | `14539cc384fd6741f8c216231f4e56914c078336f69e03366b28ff7b8af8dafe` |
| FINAL-VERIFY-RECEIPT.json | 5574 | `0d35bf41c76866d3dee1e226ea556b1afa0f3157682aaeeb183496d1c2b0a74f` |
| HANDOFF-R17.json | 12625843 | `82d0f36ed336156507049fdb35c9ed96631712e8b8175b98efd68aeb1236a791` |
| HANDOFF-R17.md | 5892 | `fc35dbdc19d321964063ee8a398ce0a6c21ed4b4f1ec16029399ff12d4532bcb` |
| FREE-SPACE-FINAL.json | 310 | `22c8484345eacbdfcc0f9c78c5824c2d39c4b12a0271f0fae49870819ec910a4` |
| R17D-STATIC-VERIFICATION.json | 12087 | `ef6adff35dbb61b6ccb06014689d694e408bb28a02fd0e0ac17875d4980dacac` |
| R17D-RERENDER-RECEIPT.json | 930335 | `4dd2c4e761afde929f81f6ac9e292bfd8c692f3aba652df1a2e646e9c61486d7` |
| R17D-RERENDER-RECEIPT.md | 14593 | `60962dc5091e6b036cf7a195a698dc564b69c6387999a94516d8ab98e73ce043` |

`RUNTIME-DELTA.json`, `R17D-FORWARD-NOTE.md`, `R17D-CONSUMER-PATH-REPAIR-*.json`, and all other inputs remained in place.

### First reseal outputs and audit-tool staging

The first reseal exited 0 but unexpectedly wrote 33594 rows, so verification and receipt writing were not run. Read-only old/new index comparison found no removed rows and exactly two added rows: `VERIFY-R17D.py` and `WRITE-R17D-RECEIPT.py`. They were post-seal audit tools absent when the original 33592-row index was produced.

The seven outputs from that attempt were preserved under `r17d-superseded-lane-root-01/pre-reseal-02/`; the two tools were temporarily moved to the sibling root. All nine names were confirmed absent from `r17d-release-01/` before the second reseal.

`pre-reseal-02/MANIFEST.json` — 6624 bytes, SHA-256 `4bb8e487cb6f0e682264c46e1ae27eece644033028b95ae4bd7865db10d8da74`, mode 0600 — records the first command/exit/counts, all seven output pins, and both tool pins:

| File | Size | SHA-256 |
|---|---:|---|
| REVIEWABLE-STATIC-INDEX.json | 12650535 | `c4ea0e852652b46178d25f36973021ac627a61a82e94a054b60435d9862b2f62` |
| FINAL-CAPACITY-SEAL.json | 9071 | `9f9364170f81752f92a90cd18e4c3cb520c4235bec31de09a180f4aeccdc2ede` |
| STAGE-RESULT.json | 16970 | `bb4b016b21cb5bee442447f13dd78ef9df38008e8ac5292d0e2f749c360557f6` |
| FINAL-VERIFY-RECEIPT.json | 5574 | `f9c2d3507f0d8e31d410c403c3315fee3437e27ee744e79e58d036af0186a1c1` |
| HANDOFF-R17.json | 12626454 | `953504119dddace478de4dba04bc6b60bebdc0835cf78b17102bd5b811ce7bc9` |
| HANDOFF-R17.md | 5892 | `4683e4a1246690f9c268b4422c74eb3ad032c85cde31f7bd3a46954d2c4a7446` |
| FREE-SPACE-FINAL.json | 310 | `e9304b9a158f7d515d0f3754f66feeac32f4eb61530221d2c5fc43105a9b3f2d` |
| VERIFY-R17D.py | 11050 | `8502762a1d5c7624158ac9641f90b95bd0a45dc2d9f7fd407c951c5bc9af589d` |
| WRITE-R17D-RECEIPT.py | 15031 | `f9d8cf6ed7b89185f44e3fcd1bdc1fa65124b147e390e7aab994bb0da0e69021` |

After the successful second reseal, both tools were restored to `r17d-release-01/` at mode 0600 with exactly the sizes/hashes above. Neither is in the final sealed index.

## Required dry runs

Positive dry-run, exit 0 (read-only; no PREPARE called):

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -c 'import hashlib, json, runpy, stat
from pathlib import Path
p = Path("prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/PRODUCTION-CONSUMER.py").resolve()
manifest = json.loads((p.parent.parent / "r17d-superseded-lane-root-01/MANIFEST.json").read_bytes())
raw = p.read_bytes()
actual = {"path": str(p), "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "mode": stat.S_IMODE(p.stat().st_mode)}
assert actual == manifest["new"], (actual, manifest["new"])
ns = runpy.run_path(str(p))
ns["assert_lane_templates"]()
lanes = {}
for lane in ("full1", "full2"):
    base = (ns["LIVE"] / "lanes" / lane).resolve()
    expected = (p.parent.parent / "r17-wi3-rss4gib-01" / "lanes" / lane).resolve()
    assert base == expected and base.is_dir()
    template = json.loads((base / "CARRIER-TEMPLATE.json").read_bytes())
    assert template["lane_directory"] == str(base)
    lanes[lane] = str(base)
print(json.dumps({"status": "PASS_ASSERT_LANE_TEMPLATES", "consumer": actual, "lanes": lanes, "writes": False}, sort_keys=True))'
```

Output:

```json
{"consumer": {"mode": 384, "path": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/PRODUCTION-CONSUMER.py", "sha256": "62be8d55c255be66ef0ce84133dbca348972088daa8ddd44bccfb2615bd161a5", "size": 11534}, "lanes": {"full1": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/full1", "full2": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/full2"}, "status": "PASS_ASSERT_LANE_TEMPLATES", "writes": false}
```

Negative-fact command, exit 0:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -c 'import json
from pathlib import Path
revisions = Path("prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions").resolve()
release_lanes = revisions / "r17d-release-01/lanes"
live_full1 = revisions / "r17-wi3-rss4gib-01/lanes/full1"
facts = {"r17d_release_lanes_is_dir": release_lanes.is_dir(), "live_full1_is_dir": live_full1.is_dir(), "r17d_release_lanes": str(release_lanes), "live_full1": str(live_full1)}
assert facts["r17d_release_lanes_is_dir"] is False and facts["live_full1_is_dir"] is True
print(json.dumps(facts, sort_keys=True))'
```

Output:

```json
{"live_full1": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17-wi3-rss4gib-01/lanes/full1", "live_full1_is_dir": true, "r17d_release_lanes": "/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/lanes", "r17d_release_lanes_is_dir": false}
```

## Reseal, verification, and receipt commands

First reseal attempt — exit 0, but unexpected `file_count=33594`, `index_rows_rechecked=33594`, `index_mismatch=0`, `index_missing=0`; sequence stopped before verifier/receipt:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/SEAL-R17D.py
```

The preservation/staging and restoration operations were inline `PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY'` commands, each exit 0. Their exact old/new paths and byte pins are in the two `pre-reseal*` manifests above. The staging command confirmed all seven first-attempt outputs and both audit tools absent before the second reseal.

Second reseal attempt, after staging the two audit tools — exit 0, `file_count=33592`, `index_rows_rechecked=33592`, `index_mismatch=0`, `index_missing=0`:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/SEAL-R17D.py
```

After byte-identical tool restoration, verifier — exit 0, `PASS_R17D_TASK1_STATIC_VERIFICATION`, 33592 rows rechecked, mismatch 0, missing 0:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/VERIFY-R17D.py
```

Receipt writer — exit 0:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r17d-release-01/WRITE-R17D-RECEIPT.py
```

A final read-only recheck using `SEAL-R17D.py`'s unmodified `verify_index_rows` also exited 0 after receipt creation: 33592 rows, mismatch 0, missing 0. The final index row for the consumer exactly matches 11534 bytes / `62be8d55c255be66ef0ce84133dbca348972088daa8ddd44bccfb2615bd161a5` / 0600.

## Final artifact pins

All paths below are under `r17d-release-01/`; all modes are 0600.

| File | Size | SHA-256 |
|---|---:|---|
| REVIEWABLE-STATIC-INDEX.json | 12649924 | `da8e3cd9958ba5efefc1206987b6c36f4d5a1abb14b36de3bf81fe60190e24a3` |
| FINAL-CAPACITY-SEAL.json | 9071 | `260b93d07fd450bd0a3ec1a2753b6ab012beed94cf08a19a95d933dadddfdf49` |
| STAGE-RESULT.json | 16970 | `880edcab0cd0977060b0d7f9961b0e706ea6ce0e6a36b8549bc80d1145e261c1` |
| FINAL-VERIFY-RECEIPT.json | 5574 | `a4f1b270f35ecdc84948ceac24393455ce6441c2c6c2325584270581966817a5` |
| HANDOFF-R17.json | 12625843 | `a49b3d7e51c6407fc6bcb9d5a6b062203785adee6af4ea3f375f4c68f95726e7` |
| HANDOFF-R17.md | 5892 | `419ef0d1cd6126e6cbfb18095144d0d3df5d41a151ce4fff13e30860d777087d` |
| FREE-SPACE-FINAL.json | 310 | `d16b58ed7e894801ca8e6817bccb1d4b21ee0ede283e4366365852e5d3b59892` |
| R17D-STATIC-VERIFICATION.json | 12087 | `84d01a1155e7ada83570e16a76d86d5f7b8bde63cd0cfbcb20e7f0282e2665c9` |
| R17D-RERENDER-RECEIPT.json | 930335 | `d0cdf8dbecd9898c270d083d7e91f20ffd2df0943aaf6cb609446786ec6b7d2c` |
| R17D-RERENDER-RECEIPT.md | 14593 | `62fa16c145b25642b2ecc9e6121a5814b5564618457eebde9a132d5ecb570b67` |

Verifier chain checks also passed: 33419 unchanged r17b rows, 33 direct and 7 via-r17c original superseded rows, six forward-repair rows, zero stale active documents, and zero mode errors.

## Lane and prohibition checks

- In prefix/full1/full2 there is no `FROZEN.json`, `run-01`, `preflight-02`, `carrier-01`, `I12-CALLER.lock`, `ROOT-RELEASE.json`, or `LAUNCH-INTENT.json`.
- `r17-wi3-rss4gib-01/lanes/prefix/preflight-01` remains a directory. No `preflight-02` was created.
- No `__pycache__` exists in the release, preservation sibling, or live lane trees inspected.
- No PREPARE (prefix/full1/full2), launch, PG, provider, carrier, or launchd action occurred.
- No Git mutation occurred: no add, commit, push, reset, rebase, or other write-side Git operation. The unmodified verifier made only its permitted read-only HEAD/branch queries.
- No pgembed action occurred; `/Users/wxl/Projects/pgembed` and `.venv` were not touched.
- No assertion was weakened and no acceptance was self-issued. `production_authorized=false`, independent/root acceptance remain false, and the implementation blocker list is empty. Outstanding independent/root review and task-3 release-delta requirements remain outside this repair's scope.
