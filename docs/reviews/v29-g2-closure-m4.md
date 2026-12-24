# V29 G2 closure — M4 INCOMPLETE

Source under test: `rp/v29-g2-closure` at `1e96db774ef3da16496981a33d7435daf8d70364`, clean before the probe. Run from the worktree root with `/Users/wxl/Projects/pg-agent/.venv/bin/python`. PostgreSQL `18.4` from `/Users/wxl/Projects/pgembed/src/pgembed/pginstall`. Authority: [deep plan §3](../plans/v29-g2-closure-deep-plan-2026-12-25.md#3-m4driver-精确版本化收窄).

## Stop condition: `driver_v2.finish_legacy`

§3 requires the written result and frozen snapshot to be reread and validated before commit. [`SqlCordisDriverPort.finish`](../../v29/runtime/cordis_sql_driver.py#L821-L890) rechecks the **claimed** target under G, then calls `_advance`. The latter checks the returned bytea shape, parsed reply, and effect ID. `finish` then accepts `committed`/`replay` and commits without rereading the written result and the frozen snapshot. Validation inside the frozen reducer does not cross-check the reply received by the adapter against that state.

The live probe below starts a real session, takes a real M2 claim, and calls the existing fake gateway once (the fixture asserts both DB connections are IDLE during the callback). The only fault is on the writer cursor's returned bytes, **after** real `advance_v2` executes: replace the emitted list with a syntactically valid UUID. A separate connection reads the committed state. The probe checks that `finish` did not report a settled reply with a nonexistent successor. No production code, SQL, ACL, or provider is replaced.

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="v29/tests:." /Users/wxl/Projects/pg-agent/.venv/bin/python - <<'PY'
import uuid
import test_m2_driver_port as m2
from v29.contracts.envelope import canonical_json_bytes, parse_canonical_json

advance = "SELECT v29_cordis.advance_v2(%s::uuid, %s::bytea)"
invented = str(uuid.uuid4())
world = m2.open_world()

class ReplyFault(m2.gc08.migrations.psycopg2.extensions.cursor):
    def execute(self, sql, params=None):
        self.replace_reply = sql == advance
        return super().execute(sql, params)

    def fetchone(self):
        row = super().fetchone()
        if row is None or not self.replace_reply:
            return row
        reply = parse_canonical_json(bytes(row[0]))
        assert reply["disposition"] == "committed"
        reply["emitted"] = [invented]
        return (memoryview(canonical_json_bytes(reply)),)

try:
    run, _ = m2.start(world)
    port = m2.new_port(world, legacy=True)
    prepared = port.prepare({"run_id": run})
    result = m2.fake_gateway(world, run, prepared)
    world.runtime.cursor_factory = ReplyFault
    try:
        reply = port.finish({"handle": prepared["handle"], "result": result})
    finally:
        world.runtime.cursor_factory = None
    effect = m2.effect(world, prepared["handle"].effect_id)
    exists = m2.row(world, "SELECT EXISTS (SELECT 1 FROM v29_cordis.effects WHERE effect_id=%s::uuid)", (invented,))[0]
    print(f"finish={reply['disposition']}; returned_invented_successor={invented in reply['receipt']['emitted']}; successor_exists={exists}; effect_status={effect[0]}")
finally:
    m2.close_world(world)
    print(f"cleanup_proof={world.cluster.cleanup_proof}")
assert not (reply["disposition"] == "settled" and invented in reply["receipt"]["emitted"] and not exists), "M4 finish committed a reply inconsistent with persisted state"
PY
```

Exit **1**; one live fault scenario, one failing M4 assertion, zero M4 lane passes:

```text
finish=settled; returned_invented_successor=True; successor_exists=False; effect_status=succeeded
cleanup_proof={'pg_ctl_returncode': 0, 'postmaster_pid_absent': True, 'root_removed': True, 'socket_removed': True, 'destroyed': True}
AssertionError: M4 finish committed a reply inconsistent with persisted state
```

A postcommit assertion cannot supply the missing precommit check. Adding the check in a test-only adapter would not test the production path. A successor change needs transaction-local reread and comparison against the persisted result, frozen snapshot, and reply, with rollback on mismatch before any success is published. That is outside M4's write set.

## Protective regressions

Run from repo root (`PYTHONDONTWRITEBYTECODE=1`), each exited **0**:

| Command | Final output |
|---|---|
| `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_m2_driver_port.py --live` | `PASS static_cases=128 live_cases=74 mode=live` |
| `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_settlement_projection.py` | `[passed] v29 settlement projection; cases=130` (combined static/live count) |
| `/Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_m3_dispose_recovery.py --live` | `[passed] v29 m3 dispose recovery checks; static_cases=37; live_cases=293; live=yes; cleanup_proof=true,true,true,true; exit_code=0` |

The M2 and settlement-projection commands assert scratch cleanup in their fixtures; their final markers do not separately print cleanup. M3 emitted `crash_restart` (84), `lost_ack` (97), `competition` (89), and `lock_order` (23), each with `cleanup_proof=true`. These markers belong to the protective regressions, not M4.

## M4 status

- `driver_v2.finish_legacy`: unmet (above). The probe exercised explicit legacy opt-in with no V25 owner in the fixture; it does not establish the full legacy/V25 exclusion matrix.
- `driver_v2.prepare_claim`, `driver_v2.prepare_recovery`, `driver_v2.boundary`: no M4 verdict. The probe's successful claim and callback IDLE check do not establish those lanes. GC-08 `project_effect` remains the production projection authority, not evidence for `finish`.
- `v29-g2-driver-core-v2` spec and new static/`--live` gate were not published or run. No `[lane]` or M4 `[passed]` marker was emitted. The v1 criterion, evidence, outstanding obligations, and D-M2-01/02 remain unchanged. Neither Core nor integrated closure follows from this probe or from the protective regressions.
