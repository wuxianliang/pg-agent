# V29 G5H-R2 PASS evidence (2026-12-28, candidate `2c565132`)

This document records the full-R2 regression used for the final R2 PASS review. Production activation remains out of scope.

## Migration

- `uv run --frozen python -m v29.migrations accept --profile g5h` → `exit 0`
- `g5h_accept=pass applied=1,2,3,4,5,7..24 probe=24 cleanup=pass`
  - **Note (2026-12-28, A4):** `applied=…7..24` matches this candidate; the `probe=24` token is a stale print label. At `2c565132` the probe INSERT literal was already `VALUES (25, '0025_unknown')` (commit `6d32dabd` moved the INSERT, not the print string), and at the current baseline `5fd13885` it is `VALUES (26, '0026_unknown')` with `g5h = 1–5,7–25`. Re-derive this line on the next bound candidate; see `docs/reviews/v29-a4-g5h-hm-exit-recon-delivery-2026-12-28.md` §6.1 C-5.
- Step 24: `effects.last_claim_owner` + `capture_last_claim_owner` trigger; verified terminal replay uses it.

## Core 16 + stage 13 (R1 reviewer list)

All 29 commands exit 0 after the R2 alignment fixes:

| Command | Result |
|---|---|
| `accept --profile g5h` | 0 |
| `test_harness_dispatch_repro.py --expect=fixed` | 0, 43 cases, A1–A9 PASS |
| `test_harness_protocol.py` | 0 |
| `test_harness_gateway.py` | 0 |
| `test_harness_composition.py` | 0, 620 |
| `test_harness_idempotency.py` | 0 |
| `test_harness_negative.py` | 0, 185, not_implemented=0 |
| `test_harness_inverse.py` | 0 |
| `test_harness_teardown.py` | 0 |
| `test_harness_process.py` | 0 |
| `test_harness_binding_unit.py` | 0 |
| `test_harness_attempts.py` | 0 |
| `test_harness_attempts_live.py` | 0 |
| `test_harness_dispatch.py` | 0, 209 |
| `test_harness_dispatch_live.py` | 0, pass=18 fail=0 blocked=0 |
| `test_harness_dispatch_fixtures.py` | 0 |
| `test_harness_binding.py` | 0 |
| `test_harness_registry.py` | 0, 250 live |
| `test_harness_lifecycle.py` | 0 |
| `test_harness_crash.py` | 0 |
| `test_harness_attempt.py` | 0 |
| `test_harness_debt_unit.py` | 0 |
| `test_harness_listener.py` | 0 |
| `test_harness_listener_live.py` | 0 |
| `test_harness_listener_coordinator.py` | 0 |
| `test_harness_process_live.py` | 0 |
| `test_harness_process_session.py` | 0 |
| `test_harness_process_v25.py` | 0 |
| `test_harness_process_v25_live.py` | 0 |

## R2 suite

- preflight 30, identity 29, decision 8, worker 24, composition 16
- install binding 7 live, r2 prerequisites 12 live
- smoke: default 23, ACK2 37, ACK3 30, trap 18, non-IDLE 25, nostream 18, denied 19, crash 49
- F17 composed V25 + opt-in Harness recovery: 10 live

## Closure of the two full-R2 gaps

1. **Formal authority** (`fef46fd1`): smoke runs start through R1 `SessionAPI` → `v29_cordis.session_start(bytea)`; manual request/session DML removed except the intentional `nostream` negative.
2. **Verified terminal replay** (`12c136d3` + `4ecb6088`): migration 24 persists the terminal claim owner; `_committed_replay` verifies attempt/fence/owner plus the R1 committed-outcome reader; F01/F05 replay again instead of stopping.
3. **F17** (`3d965089`, `107716ca`, `30029692`): real V25 settlement + interruption + fresh opt-in Harness worker with `SettlementProjectionWriter`; zero Harness start/send, `projection_recovery`, no second settlement.

## Residual

- Production activation is not performed.
- The `nostream` negative intentionally deletes a binding to exercise fail-closed behavior.
- Oracle re-review: **ACCEPT FULL R2 PASS at `2c565132`** (formal re-claim closure; zero blockers).
