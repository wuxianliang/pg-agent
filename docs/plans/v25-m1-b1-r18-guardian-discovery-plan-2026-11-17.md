# Plan: r18 guardian discovery-race fix (2026-11-17)

Source: `docs/investigations/v25-m1-b1-r17j-guardian-identity-failure-2026-11-17.md`.
Status: implemented; no Git write, no pin/seal update (coordinator-owned).

## Problem

`Guardian.tick()` registered an observed owned descendant group with two strict
`process_identity()` calls (arg-0 `proc_pidinfo`). A short-lived A4 repair-control
child visible in one `ps` row can already be terminal (zombie/exited) when the query
runs, so the strict require raised `b1_guardian_process_identity` and consumed the
r17j attempt even though all `278/278` nested terminals were valid.

A process visible in `ps` can be unqueryable by arg 0 (`0/ESRCH`) while arg 1 still
returns the full 136-byte BSD info with native status 5. That is the discovery
window; it is not a candidate failure.

## Scope

Source-only, discovery-only:

* `v25/harness/m1_b1_outer.py` (guardian harness)
* `v25/tests/test_b1_discovery_controls.py` (new finite controls)
* this plan document

Explicitly not changed: request admission, parent identity, worker startup identity,
`require_outer()`, `process_identity()` itself, shared cleanup UNKNOWN/REAP_PENDING
semantics, gate pins, sealed `prompt-exports/` evidence, Git state.

## Change

### 1. Discovery classifier

`DISCOVERY_TERMINAL_STATUS = 5`, `DISCOVERY_ABSENCE_SECONDS = 0.5`,
`discovery_identity(pid)` (arg-1 probe + `discovery_state()`):

| state | evidence |
|---|---|
| `IDENTIFIED` | complete matching identity, status != 5, errno 0 |
| `TERMINAL` | complete matching identity, status == 5, errno 0 |
| `ABSENT` | `returned_size == 0` **and** immediate errno `ESRCH` |
| `UNKNOWN` | short read, zero errno without identity, pid mismatch, EPERM, malformed |

Only `ABSENT` is absence. `UNKNOWN` still fails closed, now with the distinct reason
`b1_guardian_observed_identity_unknown` and an evidence file naming the pid, PGID,
row, returned/expected size, errno and native status.

### 2. `Guardian.observe_owned_group(pid, row)` replaces only the tick block

The block at the old `:709-724` now calls the helper. Behaviour:

* one native observation when `pid == row[2]`; the leader is queried only when
  different (no second race on the same PID);
* member/leader PGID drift check preserved and extended to the leader
  (`b1_guardian_observed_group_drift`, evidence written before raising);
* live or terminal leader → register the real birth/UID in `self.groups`
  (`OBSERVED_OWNED_DESCENDANT`), seed `cleanup_owned_members` with any already-proved
  live member birth;
* terminal leader → register **and** record a
  `terminal_leader_unproved_members` obligation;
* absent leader → bounded native absence proof (`cleanup_group_enumeration` EMPTY
  **and** `killpg(pgid, 0)` → ESRCH, `DISCOVERY_ABSENCE_SECONDS`):
  * proved → skip, `observed-group-<pgid>-skipped.json`, no registration;
  * unproved → obligation `leader_absent` / `group_absence_unproved` /
    `protected_group_unresolved`, no registration, no signal.

Evidence names kept/added: `observed-group-<pgid>.json` (registered; old keys kept,
plus `origin` and full `observation`), `observed-group-<pgid>-skipped.json`,
`observed-group-<pgid>-unknown.json`, `unresolved-discovery-<pgid>-<reason>.json`.
All writes stay `O_EXCL`; obligations are deduped per PGID and reason.

### 3. Obligations and the cleanup verdict

`self.unresolved_groups` sits beside `self.groups`. `Guardian.cleanup()` now builds
`states` keyed by group and calls `reconcile_unresolved()`: an obligation is
discharged only when its registered target settled GONE or a fresh native absence
proof passes. Otherwise a `cleanup.unresolved_discovery` error is appended, the
cleanup result carries `unresolved_discovery`, `all_registered_gone` is false, and
`classify()` returns 1. Obligations are never signalled — only probed with signal 0.

`getattr(self, 'unresolved_groups', {})` keeps existing `object.__new__` controls
working unchanged.

## Tests

`v25/tests/test_b1_discovery_controls.py` (18 checks, exit 0):

1. live leader, `pid == pgid`, single observation, real registration, no debt
2. live member + separate leader: leader identity owned
3. terminal leader: real birth/uid kept, `terminal_leader_unproved_members` debt
4. terminal member + live leader: group owned, no debt
5. live member + terminal leader: birth proof seeded for cleanup
6. absent + EMPTY enumeration + ESRCH: skipped, no registration, no signal
7. absent + remaining group: `group_absence_unproved`, no signal
8. absent + EPERM: not absence, probe only
9. live member + absent leader: `leader_absent` debt, member proof retained
10. short read / zero errno / pid mismatch / PGID reuse: fail closed
11. cleanup: settled registered group discharges without probing
12. cleanup: unreached absence fails the verdict, `classify() == 1`, no signal
13. cleanup: EPERM during the late probe still fails closed
14. cleanup: late native absence discharges
15. native: arg-0 strict rejects the zombie that arg-1 reports as `TERMINAL`

## Verification (this worktree, 2026-11-17)

```
python3 -B v25/tests/test_b1_discovery_controls.py --evidence-dir prompt-exports/v25-r18-final-discovery
  exit 0, 18/18, result.json: B1_R18_DISCOVERY_CONTROLS_CHECKED

python3 -B v25/tests/test_b1_joint_repair_controls.py --evidence-dir prompt-exports/v25-r18-final-joint
  exit 0

test_b1_nested_owner_controls.py: nested-clean-resource, nested-EPERM, terminal-missing,
  final-receipt-boundary: exit 0
test_b1_owner_fault_controls.py: exit 0 (one earlier run failed on a 5s parent-group
  liveness wait; reproduced as flaky, baseline and repeated fixed runs pass)
test_b1_outer_controls.py: pre-existing `b1_guardian_batch_failed`
  (inner-owner-admitted, `b1_terminal_candidate_or_source`) — reproduces on the
  pre-fix source
test_b1_review_owner_controls.py: pre-existing `KeyError 'identity_before_signal'`
  (no such key in the current signal-event schema) — reproduces on the pre-fix source

`python3 -m py_compile` clean; `v25/` is untracked in this worktree so no git diff
baseline exists; the pre-fix comparison used a synthesized copy of the old tick
block with identical results.
```

Note: `uv run` cannot resolve `duckdb==1.6.0.dev366+...` in this worktree (the sibling
`duckdb-python-pgagent` wheel path is absent), so system `python3` (3.14) was used;
the harness and these controls are stdlib-only.

## Pin impact (coordinator action required)

`v25/harness/m1_b1_outer.py` changed, so the r17j package is stale:

* old: 59,615 bytes / `743be9d2e9ecb2ec3518dfa78ec4b91cb4d3267df97ae438c45b6eac57d45e94`
* new: 68,879 bytes / `c829f2923394e0a864eee3c8f573e1594a52278148ad8da81dcf26118f156a4d`
* new test: 19,362 bytes /
  `dbaba925304e09266e1521c02a0bac87383fcc9f74a91e4e21cc4c275492d859`

Refresh `LITERAL-SPEC.json:payload`, `STATIC-READ-PINS.json:pins[17]`,
`INDEPENDENT-ACCEPTANCE-INPUTS.json:source_and_validators[0]` and the
`ROOT-OWNED-VALIDATION.py:54` payload/worker/closure/binding pins, the package
manifest/seal, and the release review. Do not edit the consumed r17j package and do
not retry r17j under it.

## Known limitations (deliberate)

* An unproved live group is never signalled; if it survives to the end of cleanup the
  attempt fails closed with `cleanup.unresolved_discovery` and the PGID is recorded.
* A member first seen only as a zombie is not adopted as owned; the group fails closed
  with the existing `b1_cleanup_owned_members_unknown`.
* An absent leader has no birth/UID, so the group cannot be authorized from a
  member-only proof. This needs a separate member-anchored target review, not this
  patch.
* The discovery helper still relies on ancestry-linked ps rows; escaped descendants
  outside that set remain out of scope (unchanged).
