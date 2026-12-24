# V29 G2 closure — M5a review

日期：2026-12-25
结论：**M5a COMPLETE as the scoped advance-reply contract prerequisite**。这不是 M5 durable upgrade、G2 Core closure 或 integrated closure 结论；本轮没有开始 M5 implementation。

Base：`rp/v29-g2-closure` at `c9f1b1ad283f6a88c2f324ade941a4e79781b125`。Authority: [deep plan §3a](../plans/v29-g2-closure-deep-plan-2026-12-25.md#3a-m5aadvance-reply-合同-prerequisite) and [Command Reply v2](../designs/v29-g2-command-reply-v2.md)。运行目录为 worktree root，解释器为 `.venv/bin/python`（Python 3.12.11）。Live 使用 disposable PostgreSQL scratch clusters、真实 G2 migration chain `(1,2,3,4,5,7)`、实际 LOGIN 角色和 fake/fault-injection 边界；无真实 provider/network IO。实现内容随后进入已推送提交 `32ef10304fc9809127b013eb449ee79067c893d2`；本 review 记录同一源码内容的实际证据。

M5a-owned paths under test:

| Path | SHA256 before commit |
|---|---|
| `docs/designs/v29-g2-command-reply-v2.md` | `af8f6ad3bf3ffad8ac5ddfcd9eab03570655d703ceac2cfaa4b75ec5d9a912da` |
| `v29/cordis/sql_command_port.py` | `d0e455a12892e147b4f4fb43297a5050075adacd17cec64c454fce7b1f8c5dca` |
| `v29/tests/test_m2_command_port.py` | `62b4d6042a67a5b3f85371f683c4a1bdbd5f4626266728b0a586283f563ffd5f` |

Pre-existing uncommitted paths were not used as M5a evidence and were not edited or staged in this run: `uv.lock`, `docs/reviews/v29-g2-closure-m5.md`, `v29/cordis/upgrade_switch.py`, `v29/tests/test_g2_upgrade_switch.py`. No SQL/DDL, schema migration, `_LockedCommandExecution` API, M3 dispose production module, M4 runtime driver, or M5 implementation file was changed.

## 1. Contract conflict resolution

The conflict recorded in `docs/reviews/v29-g2-closure-m5.md` was real: the schema can return `ready_effects` on success replies, while the original M2 closed-union validator rejected that key unconditionally. M5a chooses the schema-faithful alternative: extend the versioned validator for exactly the schema-defined field rather than removing the SQL field or admitting arbitrary keys.

Published contract: `docs/designs/v29-g2-command-reply-v2.md`.

The v2 success-reply union remains the original required fields `v/disposition/effect_id/emitted/revision/claim`, with optional `reason` and now optional `ready_effects`. When present, `ready_effects` must be an array; each element must be exactly `{effect_id: canonical UUID, kind: "listener_call"}`; IDs are unique and every ID must belong to `emitted`. Empty arrays are valid because the schema produces them. Error replies remain the exact original `{v,error}` union and cannot carry `ready_effects`.

## 2. Production validator change

`v29/cordis/sql_command_port.py::validate_command_response` now:

1. admits `ready_effects` only as an optional top-level success-reply key;
2. validates `emitted` first as canonical UUID text and uses it as the membership set;
3. requires `ready_effects` to be a list;
4. requires every element to have exactly the keys `effect_id` and `kind`;
5. requires lowercase hyphenated canonical UUID text through the existing port rule;
6. requires `kind == "listener_call"`; and
7. rejects duplicate IDs and IDs outside `emitted` as `invalid_reply`.

The function still performs no rewriting and returns the original validated object. Invalid replies use the existing precommit failure path: rollback before commit, no retry, no success publication. There is no change to disposition, replay, claim, error-code, effect-identity, request-byte, or authorization semantics.

## 3. M2 vector replacement

The incorrect static negative `ready_effects is outside the closed receipt union` was removed.

Positive static vectors now cover:

- optional absence through the pre-existing base success dispositions;
- empty `ready_effects` array;
- one schema-shaped host listener entry; and
- multiple unique listener entries, with array order not treated as significant.

Fine-grained negative vectors now cover:

- `ready_effects: null` and non-array object;
- non-object element;
- missing `effect_id`;
- missing `kind`;
- extra element key;
- wrong kind;
- non-canonical UUID text;
- duplicate ID;
- ID outside `emitted`; and
- `ready_effects` on an error reply.

Every negative is asserted to raise `invalid_reply`, roll back before commit, and perform no retry. Every valid positive is asserted to be published byte-for-byte and committed once.

## 4. M2 live listener evidence

The M2 live suite now installs a host listener declaration through `SqlCommandPort` and drives the real activation continuation chain through the same port. The listener lane is deliberately placed after the ordinary activation-dependent lanes because activation listeners are scope-visible; this avoids changing the meaning of the pre-existing deferred/dispose/ACK lanes.

Observed final live evidence line:

```text
[evidence] m2-command-live profile=g2 applied=1,2,3,4,5,7 deferred=true blocked_unknown=true ack_commit_unknown=true locked_g=true locked_zero_write=true locked_ack_commit_unknown=true ordinary_command_v1_union=true listener_ready_effect=true live_cases=265
```

This evidence line is printed before the scratch-cleanup assertion; the final pass marker's `live_cases=266` includes that cleanup assertion. The listener lane independently asserted all of the following:

- ordinary root install and exact replay replies keep the original base key union with no `ready_effects`;
- the listener install command itself also keeps the ordinary base union;
- activation reaches a real dispatch continuation through production `SqlCommandPort` calls;
- the parent activation continuation reply contains exactly one `ready_effects` item;
- that item has exactly `{effect_id,kind}`, `kind == "listener_call"`, canonical UUID text, and its ID belongs to the reply's `emitted` set;
- the dispatch successor ID also belongs to `emitted`; and
- an independent database read finds the referenced row as a ready host `listener_call` effect whose input descriptor has `exec.type == "host"` and `exec.capability == "listener_call"`.

Because `parse_canonical_json` requires byte-canonical input, the live parsed replies are canonical reply bytes, not reserialized approximations.

## 5. Gate and regression evidence actually run

All commands were run from the worktree root and exited 0.

| Command | Final output |
|---|---|
| `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m2_command_port.py` | `[passed] v29 m2 command port checks; cases=311; live_cases=0; live=no` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m2_command_port.py --live` | `[passed] v29 m2 command port checks; cases=581; live_cases=266; live=yes` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m3_dispose_driver.py --live` | `[passed] v29 m3 dispose driver checks; static_cases=187; live_cases=77; live=yes; cleanup_proof=true,true,true; exit_code=0` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m3_dispose_scanner.py --live` | `[passed] v29 m3 dispose scanner checks; static_cases=224; live_cases=97; live=yes; cleanup_proof=true,true; exit_code=0` |
| `PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 .venv/bin/python v29/tests/test_m2_port_boundary.py --live` | `[passed] v29 m2 port boundary checks; cases=445; live_cases=20; live=yes` |

Additional lane evidence actually printed:

```text
[evidence] m3-driver-live lane=core profile=g2 applied=1,2,3,4,5,7 live_cases=45 cleanup_proof=true
[evidence] m3-driver-live lane=pin profile=g2 applied=1,2,3,4,5,7 live_cases=18 cleanup_proof=true
[evidence] m3-driver-live lane=debt profile=g2 applied=1,2,3,4,5,7 live_cases=14 cleanup_proof=true
[evidence] m3-recovery-live lane=crash_restart profile=g2 applied=1,2,3,4,5,7 crash_before=true crash_after=true same_key_replay=true restart_continuation=true live_cases=84 cleanup_proof=true
[evidence] m3-recovery-live lane=lost_ack profile=g2 applied=1,2,3,4,5,7 uncommitted=true committed=true new_observer=true pending_unknown=true dead_writer_refused=true live_cases=97 cleanup_proof=true
[evidence] m3-recovery-live lane=competition profile=g2 applied=1,2,3,4,5,7 same_key=true different_key=true continuation=true lock_barrier=pg_locks live_cases=89 cleanup_proof=true
[evidence] m3-recovery-live lane=lock_order profile=g2 applied=1,2,3,4,5,7 advisory_g=true row_wait=true canonical_order=scopes_runs_effects_installs_fibers_episodes_contributions_pins live_cases=23 cleanup_proof=true
[evidence] m3-scanner-live lane=core profile=g2 applied=1,2,3,4,5,7 installed_excluded=true dispose_pending=true root_actor_visible=true continuation=true restart_rescan=true readonly_acl=true zero_write=true live_cases=55
[evidence] m3-scanner-live lane=keyset profile=g2 applied=1,2,3,4,5,7 multipage_no_duplicates=true concurrent_add_visible=true live_cases=40
[evidence] m2-boundary-live profile=g2 applied=1,2,3,4,5,7 locked_g=true txid_proof=true zero_write=true ownership_fail_closed=true live_cases=19
```

`git diff --check` for the tracked Python modifications produced no whitespace errors. A separate scan over all four M5a-owned files printed `trailing_whitespace_errors=0`.

## 6. Boundary of the result

M5a removes only the reply-contract blocker. It does not prove or claim M5 U01–U18, durable upgrade recovery, listener generation migration, retirement closure, G2 Core closure, or integrated closure. `ready_effects` remains reply metadata only; validating it is not authorization to execute a listener and does not create a second reducer or execution path.

The uncommitted M5 implementation files were not run as acceptance evidence in this milestone. They remain outside the M5a-owned write set and must be evaluated separately after M5a lands.
