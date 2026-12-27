# Investigation: V29 G5H-R2 F17 projection-only recovery gap

## Summary

F17 is already implemented and proven at the V25/G2 settlement-projection layer. The "gap" was a layer mistake in R2-07: F17 was treated as a Harness T1/T2 recovery state, when the durable recovery authority is V25 settlement facts plus `SettlementProjectionWriter`, consumed by `RuntimeWorker` before any external dispatch. `v29/tests/test_settlement_projection.py` already contains the exact crash-after-V25-settle recovery fixture and it passes (130 cases).

## Root cause

1. F17's recovery window is **cross-authority**: V25 settlement facts are durable, Cordis effect is still claimed, no Cordis projection yet.
2. The repo has a production writer/reader pair for exactly that window:
   - `seed_v25_settlement` seeds durable V25 facts in the fixture (`v29/tests/test_settlement_projection.py:154`);
   - `SettlementProjectionWriter.project_effect` projects those facts into Cordis (`v29/runtime/settlement_projection.py:266`);
   - `RuntimeWorker` checks `settlement_projection` and `projection_recovery_only` before gateway send (`v29/runtime/worker.py:145`, `:208`, `:259`);
   - `CordisSqlDriver` marks the exact claim as projection-only recovery (`v29/runtime/cordis_sql_driver.py:185`).
3. The existing test simulates crash by abandoning the first driver after V25 facts are durable, then uses a fresh connection/driver, a `CountingGateway` that raises on any send, and asserts `projection_recovery`, `steps=1`, zero sends, and terminal `not_sent` (`v29/tests/test_settlement_projection.py:588-620`).
4. R2-07 tried to construct "stream settled / effect unsettled" through Harness T1/T2, which is the wrong authority and is constrained by `effects_terminal_outcome_shape` (`v29/cordis/schema_v1.sql:549`). That is why it looked blocked.

## Evidence

| Claim | File:line |
|---|---|
| V25 facts seed helper | `v29/tests/test_settlement_projection.py:154` |
| Projection writer entry | `v29/runtime/settlement_projection.py:266` |
| Worker projection-recovery branch | `v29/runtime/worker.py:145,208,259` |
| Driver marks exact claim projection-only | `v29/runtime/cordis_sql_driver.py:185` |
| Crash recovery fixture + CountingGateway | `v29/tests/test_settlement_projection.py:588-620` |
| Recovery asserts zero gateway sends | `v29/tests/test_settlement_projection.py:615` |
| Harness terminal-shape constraint | `v29/cordis/schema_v1.sql:549` |
| Passing suite | `[passed] v29 settlement projection; cases=130` |

## Eliminated hypotheses

- "Schema blocks the recovery window": rejected. The window is V25 facts + claimed Cordis effect; no Cordis terminal outcome is needed.
- "No production projection writer": rejected. `SettlementProjectionWriter` exists and is exercised.
- "Worker cannot recover without resend": rejected. `CountingGateway` raises on send and recovery still passes.

## Recommended fixture/composition

For R2 acceptance, cite or promote the existing recovery block:

1. start run, claim an effect (`claim_step`);
2. seed durable V25 settlement facts (`seed_v25_settlement`);
3. abandon the first driver/connection;
4. open a fresh runtime connection and build `CordisSqlDriver` + `SettlementProjectionWriter`;
5. `RuntimeWorker(recovery_driver, CountingGateway(), settlement_projection=recovery_writer).drive(run)`;
6. assert `gateway.sends == 0`, `steps == 1`, `disposition == projection_recovery`, effect `not_sent`, exactly one projection.

This satisfies F17's "no Harness send / no T1/T2 / no G5 execute / no second settlement" because recovery returns before gateway dispatch. No new Harness fixture is required.

## Recommendation

- Reclassify R2-07 F17 from `NOT VERIFIED` to `COVERED-BY-EXISTING-TEST`, citing `test_settlement_projection.py` crash-recovery block and its 130-case pass.
- If strict R2 evidence requires the opt-in Harness worker object, compose this fixture with `harness_opt_in=True`; recovery still short-circuits before any Harness send, and the same zero-sends assertion applies.
