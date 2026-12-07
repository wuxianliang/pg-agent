# v26 Offline Integration Observation Spike

Authorization boundary: `offline_adapter_spike_only_not_production`.

This directory contains the offline, non-production `execute_step`-shaped observation adapter spike. It reuses W6 zero-import byte/ABI/cwasm admission machinery through an integration-owned Rust adapter. It is not a PostgreSQL executor, catalog implementation, receipt writer, production trust chain, capability service, W7 milestone, or production-readiness claim.

## Authoritative result

Final reviewed green run: `integration-20261207T152704Z-34454x617822`

| field | value |
|---|---|
| authoritative command | `PATH=/opt/homebrew/bin:$PATH uv run --frozen --no-sync python v26/integration/run_checks.py` |
| exit | `0` |
| result | `PASS` |
| result token | `pass_offline_observation_spike_only_not_production` |
| summary SHA-256 | `5607e0a401376473b475251bd0961a32a623fbedcdfb33a77e2814d8e28f278d` |
| handoff SHA-256 | `9574e85e0a79a0a1239c8355485ec80fe25fd632d1b0571ba4435f61c537183b` |
| independent implementation review | `docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md` |
| review SHA-256 | `571170ba99b748765841a95a0ce797d4e8a9a59e9a2af17f825b33f5adcacc86` |
| review verdict | `PASS` — strictly limited to this exact offline source/run |

## Exact counts

| count | value |
|---|---:|
| expanded total | 142 |
| primary batch | 112 |
| outside primary batch | 30 |
| passed | 141 |
| failed | 0 |
| missing | 0 |
| not applicable | 1 (`V26-INT-S01`) |
| cargo unit controls | 3 |
| CLI controls | 8 |
| writer controls | 15 |
| derived audits | 2 |

The batch evidence has `engine_new_count=1` across the 112 primary-batch cases. `protected_inputs_stable=true`, `production_authorized=false`, and `w7_created=false`.

## Evidence layout

- `host/` — offline Rust adapter, batch harness, model, budget enforcement, CLI, and tests.
- `fixtures/` — non-authoritative fixture registry and integration-local freshness artifacts.
- `vectors/` — closed base requests, vector assets, and the 142-case matrix.
- `run_checks.py` — sole authoritative offline gate coordinator.
- `evidence/integration-20261207T152704Z-34454x617822/` — immutable evidence for the reviewed final run.
- `handoff/integration-20261207T152704Z-34454x617822.json` — immutable green handoff; its status intentionally remains `gate_green_pending_independent_review`, while the later review verdict is recorded in the review file above.

## What this proves locally

Within the narrow offline boundary, the run covers closed request validation, exact 13-field budget shape, empty capability non-authority, expected-ABI binding, W6 byte/ABI/cwasm ordering, fresh Store/Instance construction, bounded complete output, raw `ok`/`guest_err`/`trap` preservation, local budget/host-error classification, linear-memory freshness probes, surviving KR01–KR03 controls, one-Engine batch accounting, CLI/registry/writer controls, harness override/fault provenance, current-run override confinement, pre-guest lifecycle closure, and no persistent/projected receipt emission.

## Non-claims and remaining gaps

This green run does not authorize production, PostgreSQL/pgrx integration, catalog/trust-chain execution, host imports, W7, release, C1/C4 adjudication, performance claims, or owner-gate closure.

Open integration gaps: `V26-INT-MISS-01, V26-INT-MISS-02, V26-INT-MISS-03, V26-INT-MISS-04, V26-INT-MISS-05`.

Unchanged upstream gaps: `W6-MISS-02, W6-MISS-03, W6-MISS-04, W6-MISS-05, W6-MISS-06, W6-MISS-07, W6-MISS-08, W6-MISS-09`.

The detailed requirement/case mapping is `docs/reviews/v26-integration-conformance-matrix-2026-12-07.md`; gap and deviation dispositions are `docs/reviews/v26-integration-deviation-ledger-2026-12-07.md`.
