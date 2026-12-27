# V29 G5H-R2 conformance (2026-12-28)

Verdict: **R2-A ACCEPTED at `fb9f01da`; R2 PASS withheld.** Independent Oracle review accepted R2-A after the no-unverified-replay, discard, input binding, revision and assertion fixes. Production path remains inactive. Formal session/run authority and V25 projection-only recovery (F17) remain open for full R2.

## Delivered

| Area | Evidence |
|---|---|
| R2-00 audit | 30-case preflight; audit doc |
| R2-01 migration 22 | `run_stream_ensure` + `harness_identity_get`; 12 live; `g5h` to 22 |
| R2-02 identity builder | HC §6.4 binding + recorder; 29 unit |
| R2-03 driver decisions | `continue/stop_recovery/stop_rejected`; 8 unit + full regressions |
| R2-04 worker routing | `RoutingGateway` + opt-in state machine; 19 unit |
| R2-05a composition | per-attempt ensure/identity/compose; 16 unit |
| R2-05b/c | real C17/Rust/MoonBit tool via worker; root-install artifact binding; 7 + 23 live |
| migration 23 | install artifact binding + `identity_get_v2`; `g5h` to 23, probe 24 |
| R2-06 matrix | E01–E09: tri-language, two-tool, trap, history, max_steps, opt-in off, terminal re-drive |
| R2-07 faults | 18/18 PASS; F17 composed V25+Harness recovery fixture; F06/F07 child `os._exit` crash evidence |

## R2-FIX series (Oracle P0)

- FIX-01 opt-in never settles rejected/uncertain results;
- FIX-02 caller claim token required; stale rejected, no DB override;
- FIX-03 replay bound to attempt/fence/outcome digest;
- FIX-04 IDLE guard before read/compose;
- FIX-05 eligible stop_rejected not settled;
- FIX-06 closed connections refused.

## Regression (this candidate)

- `test_harness_runtime_preflight`: 30
- `test_harness_runtime_identity`: 29
- `test_harness_runtime_decision`: 8
- `test_harness_runtime_worker`: 19
- `test_harness_runtime_composition`: 16
- `test_harness_install_binding`: 7 live
- `test_harness_r2_prereq`: 12 live
- smoke: 23 default; F02 29; F03 31; ACK2 31/34; non-IDLE 25; nostream 18; denied 19; crash 41
- `test_harness_dispatch_live`: 18 pass / 0 fail / 0 blocked

## Residual ledger

- F17 projection-only: covered by the composed `test_harness_runtime_f17_live.py` fixture.
- Replay path is exercised by F01/F05/F08 only.
- F14/F16 rely on DB invariants; no runtime negative possible without violating schema.
- Smoke seeds request/session binding with direct DML; production activation not performed.
- A5-P deployment grant remains a deployment prerequisite; F12 proves absence fails closed.

## Not claimed

No production activation, no H1–H4 closure, no R2 PASS.
