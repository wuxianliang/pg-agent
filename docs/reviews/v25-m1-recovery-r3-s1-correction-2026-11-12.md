# v25 R3-S1 source correction — 2026-11-12

**SOURCE_READY / HOLD AT JOINT SOURCE BARRIER. All controls UNRUN. R3 NOT RELEASED; B1 UNVERIFIED; M1 INCOMPLETE; PG NONE.** Source writes have stopped. Root owns the tiny-diff inspection, source acceptance, replacement joint source pin and subsequent execution release. The prior joint742 aggregate is invalidated by this correction; no replacement aggregate/freeze/readset is claimed here.

## Finding and authorized correction

Root accepted R3-S1 from `docs/reviews/v25-m1-recovery-r3-scope-review-2026-11-12.md`, verified SHA256 `ff28bd353a439940ffd33f72ea17a75e2dd6869a3460438661167692c371e15a`. The reviewed stack comparison could accept equal allowed-path `stat=None` or `stat=[]`, while the original normalizer's unconditional `.pop('st_ctime_ns')` raises AttributeError or TypeError. That was an acceptance widening; the prior unqualified exact-predicate claim was not established.

Only `_same_readset` in phase-facts and `readset_controls` in test-seams changed relative to the reviewed source pins. Five inserted production lines perform the original pop operation for a non-dict JSON stat value when the allowed-stat skip flag is set, before ordinary type/list/scalar dispatch can accept it. For None/list JSON values this rejects without mutation. Dictionary handling, including missing-ctime KeyError and the sole allowed successful-reader ctime omission, remains unchanged. No new ignore, schema policy, large copy or business/fact/evaluator change was added.

Three focused controls were added. A local helper catches only the explicitly supplied expected exception class, demands its exact type, compares exception arguments against the unchanged original reference, and checks both inputs remain canonically unchanged after each call, including rejection. It does not broaden the main `case()` handler: that handler and all code outside `readset_controls` remain byte-identical. No RuntimeError/Exception catch was added.

| New control | Exact expected original exception | Status |
|---|---|---|
| `readset-allowed-stat-none-original-exception` | AttributeError for equal allowed `stat=None` | UNRUN |
| `readset-allowed-stat-list-original-exception` | TypeError for equal allowed `stat=[]` | UNRUN |
| `readset-allowed-stat-missing-ctime-original-keyerror` | KeyError for equal allowed stat dictionaries missing `st_ctime_ns` | UNRUN |

The original ordinary equality, allowed-ctime positive and disallowed field/bytes/xattr/ancestry/tree/type negatives remain unchanged. Planned source-derived part counts are now **prefix25 + readset54 + observations14 =93**; the original R1/R2 exact62 file remains untouched and UNRUN here. These are control definitions, not observed counts or runtime equivalence proof.

## Exact corrected review pins and static checks

| File | Bytes | SHA256 |
|---|---:|---|
| `v25/harness/m1_b1_phase_facts.py` | 59800 | `2ffa437d4f0fd6a39017538aa19231bc01b8cae43aeb11fefb0d9b6a2cea4813` |
| `v25/tests/test_b1_recovery_seams.py` | 24331 | `162e0f85959500debc54dd872136e25e828a9ec4714bdc21814c62b9be32d6ac` |

Approved interpreter used for stdlib-only source preparation, AST parsing, byte comparison, diff and hashes: `/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12 -I -S -B`, with explicit worktree root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`. No project import, control invocation or readset/qualification capture occurred.

Both corrected files AST-parse. Replacing only their named changed function spans with a common marker yields byte-identical before/after files, proving preservation outside those functions. `_original_same_readset` remains AST-identical apart from its name to the SHA-verified retained original phase-facts source:50188 bytes/SHA256 `ef53dee3f06de4082c10e11b16cd13eea00709989f8addd0fd7bd3752e3b14da`. These static checks do not execute either implementation.

The following reviewed pins were independently rehashed by the static command and remain unchanged:

| Preserved file | SHA256 |
|---|---|
| `v25/harness/m1_b1_suite.py` | `a4af9ddafb23ddfcaefcd902932291081f2cb4471f5e31434906655a68fff0fe` |
| `v25/harness/m1_b1_regression.py` | `76997cc28daf366d8adaa35aa580a5bc4be0dd582e0278ea490687a56aa8fdcc` |
| `v25/harness/m1_b1_resolutions.py` | `5660e44304f7dc28d6e685c2fd8b8b670042b0f341c2759d9e0c6545b4118056` |
| `v25/tests/test_b1_recovery_controls.py` | `523007e6c70227e9f652e8b4e85ccee57c7eaecc5cce3e42cc5558c965453d15` |
| Original R3 producer map | `2026186e592423c018f34887a0eb946c614aec7ef4e43107098f600122fe6bba` |
| Original R3 result/handoff | `6b2b1e7b4a2b9db15c9d3e3fa5d8cd6628bdd4a2bfca073d4f435e27ec7fdafd` |
| R3 scope review | `ff28bd353a439940ffd33f72ea17a75e2dd6869a3460438661167692c371e15a` |

This note supersedes only the old handoff/map's unqualified exact-predicate claim, their now-stale phase-facts/test-seams review pins, and their90/51 planned total/readset counts. It does not rewrite those immutable reports, relabel source controls as PASS, reopen the other seven accepted static claims or close any dynamic obligation.

## Private correction preparation evidence

A new separately authorized root `prompt-exports/v25-m1-recovery-r3-20261112-02/` was created with umask0077 before first mkdir. Root and `source-before/` were created0700; retained pre-correction phase-facts/test-seams files and static evidence were created0600 via O_EXCL. Mode checks confirmed creation modes; no retroactive chmod was used. Pre-correction source copies match the review's `310b131a…` and `fbfb646c…` pins.

| New private artifact | Bytes | SHA256 |
|---|---:|---|
| `S1-exact.diff` | 2529 | `86c73e298f37cea5c849603f2ae558bf11d13f61f73533e40017bd8a16687c2c` |
| `S1-static-proof.json` | 1557 | `1f6b884dab40d0fd01bad321f6d45967e9ab37a78a3a7c6887881ab85ba9ccf3` |

These are static source artifacts, not a qualified execution root, runtime manifest or self-audit. Old private01 evidence is preserved. Its0644 `STATIC-MAP.py` was not chmod-repaired, deleted or executed; new02 provides no compliance backfill for that preparation defect.

## Barrier and outstanding proof

No suite, identity, build, outer, PG, contracts, original controls or other business source was changed by this correction. No general review/Oracle retry, tests, actual freeze, capture, compiler/Cargo, PG, provider/network, archive, Git write, runtime/audit/seal machinery or automatic execution rerun occurred. Sibling source ownership and its independent review disposition remain with root.

All prior dynamic/R5 obligations remain: actual23 compile prefix and real-tree/identity qualification, same-batch final284, original A3/A4 producer and seal evidence, current metadata/xattr/row measurements and future produced representability, sampler/resource qualification and independent guarded read-only/no-spawn audit. Source-level S1 repair is not execution proof. Await root's joint source pin and explicit release before any frozen focused part runs.
