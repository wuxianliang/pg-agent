# v26 Integration Deviation Ledger — 2026-12-07

Final reviewed run: `integration-20261207T152704Z-34454x617822`
Summary SHA-256: `5607e0a401376473b475251bd0961a32a623fbedcdfb33a77e2814d8e28f278d`
Review: `docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md` — **PASS** (`571170ba99b748765841a95a0ce797d4e8a9a59e9a2af17f825b33f5adcacc86`)
Authorization boundary: `offline_adapter_spike_only_not_production`

This ledger records deviations and open gaps for the offline observation spike. No row here is a production pass. The final green run emits exactly `V26-INT-MISS-01..05` and `W6-MISS-02..09` as open gaps.

## Integration-local open gaps

| ID | disposition | meaning / required future evidence |
|---|---|---|
| `V26-INT-MISS-01` | OPEN | WebAssembly-global and table-content semantic non-inheritance probes are absent; linear-memory evidence does not close them. |
| `V26-INT-MISS-02` | OPEN | Independent instance-deallocation/RSS evidence is absent. |
| `V26-INT-MISS-03` | OPEN | Diagnostic-envelope serialization accounting remains incomplete; the local exemption is recorded rather than hidden. |
| `V26-INT-MISS-04` | OPEN | Crash-time complete-summary/transactional multi-file evidence hardening is not claimed; partial/crashed runs are INCOMPLETE/non-PASS. |
| `V26-INT-MISS-05` | OPEN DEVIATION | Owner-authorized wasmtime 44.0.0 post-trap re-entry semantics: KR03 proves re-entry refusal, impossible raw reuse controls KR04-KR06 are removed, and adapter-level branch evidence is carried by P14/P15. |

## Engine-semantics/KR deviation

The owner-authorized amendment records wasmtime 44.0.0 evidence that a component instance cannot be re-entered after a trap (`cannot enter component instance`). Therefore KR03 is a post-trap re-entry-refusal control under its stable historical identifier; KR01/KR02 remain raw linear-memory reuse controls after raw `ok`/`guest_err`; KR04-KR06 are removed as impossible raw reuse controls. P14/P15 remain mandatory adapter-level branch evidence. This is a documented semantic deviation/scope limitation (`V26-INT-MISS-05`), not a hidden pass and not production semantics.

## Remediated implementation defects

These four defects were blocking findings in the prior FAIL review and are remediated in the exact reviewed source/run. They remain recorded here as milestone history, not open gaps.

| ID | disposition | defect and final disposition |
|---|---|---|
| `R-B1` | REMEDIATED | Post-call out-of-fuel local_budget classification overwrote raw trap as not_attempted. Fixed by preserving pre-classification raw outcome; guest_call exhaustion retains trap and instance_create exhaustion remains not_attempted. |
| `R-B2` | REMEDIATED | Harness config lacked before/after override/fault provenance and REG04 symlink manifest representation. Fixed with closed exact-coverage provenance records and a symlink manifest entry carrying target hash/length. |
| `R-B3` | REMEDIATED | Override-root validation accepted any run-id segment. Fixed in harness parser and adapter by requiring equality with the current run ID before override reads. |
| `R-B4` | REMEDIATED | Pre-guest audit omitted deserialize/stage-specific lifecycle closure. Fixed through exact matrix suffix assertions plus cross-case output/result/receipt/raw-outcome/monotone/pre-deserialization checks. |

## Upstream W6-MISS-02..09 carried unchanged

| ID | status after G0 | disposition |
|---|---|---|
| `W6-MISS-02` | OPEN — corroboration only | Producers observations do not prove language distinction or source/catalog provenance. |
| `W6-MISS-03` | OPEN — real controlled PostgreSQL/pgrx required | G0 proves no DDL/catalog/cache/transaction/receipt/role/backend/PG-error behavior. |
| `W6-MISS-04` | OPEN — P1 required | Nonzero-import rejection proves closure, not host-import readiness. |
| `W6-MISS-05` | OPEN — additional real frontends/ecosystems required | C17/C++20 reuse adds no Rust/Swift readiness. |
| `W6-MISS-06` | OPEN — authorized controlled benchmarks required | Fuel/timing observations are not performance or latency evidence. |
| `W6-MISS-07` | OPEN — new C++ runtime fixtures required | Exceptions/RTTI/libc++/threads/static constructors are not proven. |
| `W6-MISS-08` | OPEN — C1 plus production measurements required | Echoing W6 coordinates and canonical status `missing` does not create a canonical fingerprint. |
| `W6-MISS-09` | OPEN — genuinely independent toolchain evidence required | C/C++ share LLVM/Clang and cannot close P4 independence. |

`W6-MISS-01=NOT_TRIGGERED` is upstream history only; it is not a new integration open item.

## Owner gates still open

- **C1 identity/trust/lifecycle:** canonicalization, fingerprint inputs, approval/trust policy, signer/builder/attestation authenticity, catalog/cache generations, direct-call roles/audit, and receipt-writer authority remain undecided.
- **C4 budget/error semantics:** production zero-limit classification, complete accounting, deadline/cancel precedence, typed errors/SQLSTATEs, and receipt metadata remain undecided.
- **P0 real PostgreSQL integration:** no DDL/catalog/transaction/receipt/role/backend/PG-error behavior is proven.
- **P1 host imports:** imports remain closed; no callback/capability authorization is approved.
- **Release/evidence:** target-platform fresh authorized acceptance and release review remain required.

The offline green run and PASS review do not close any row above and do not authorize production, W7, or release.
