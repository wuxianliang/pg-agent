# v26 Integration Conformance Matrix — 2026-12-07

Reviewed final run: `integration-20261207T152704Z-34454x617822`
Summary SHA-256: `5607e0a401376473b475251bd0961a32a623fbedcdfb33a77e2814d8e28f278d`
Independent remediation review: `docs/reviews/v26-integration-observation-spike-remediation-review-2026-12-07.md` — **PASS** (`571170ba99b748765841a95a0ce797d4e8a9a59e9a2af17f825b33f5adcacc86`)
Authorization boundary: `offline_adapter_spike_only_not_production`

This matrix reconciles the amended plan's requirements and every expanded matrix case to the exact reviewed run. It is an offline observation-spike conformance record only; it is not production, PostgreSQL, C1/C4, P1, W7, release, or owner-gate approval.

## Inventory reconciliation

| inventory item | count | reconciliation |
|---|---:|---|
| matrix cases / case evidence files / observation rows | 142 / 142 / 142 | exact, no duplicates or missing IDs |
| expanded total | 142 | matches matrix `expected_counts.expanded_total` |
| primary batch | 112 | matches batch response `case_count=112` |
| outside primary batch | 30 | 30 |
| passed | 141 | 141 |
| failed | 0 | 0 |
| missing | 0 | 0 |
| not applicable | 1 | exactly `V26-INT-S01`: source-only defense-in-depth inspection; no reachable dynamic case fabricated |
| cargo_unit_control | 3 | exactly KR01/KR02/KR03; KR04-KR06 absent |
| cli_control | 8 | 8 |
| writer_control | 15 | 15 |
| derived_audit | 2 | ENG01 and B12 |
| unit/source controls | 1 / 1 | P18 named cargo test and S01 source control |

`protected_inputs_stable=true`; `production_authorized=false`; `w7_created=false`. The one-Engine primary batch has `engine_new_count=1`. The comparator self-test `V26-INT-P17` passed.

## Requirement-to-case conformance map

| requirement surface | matrix rows / cases | conformance evidence |
|---|---|---|
| Closed request envelope, field types, duplicates, UUID/hex/attempt validation | N01,N02,N03,N05,N10,N11 | request admission rejection; exact fixed field-error code plus JSON path |
| Exact 13-field budget context and host-range validation | N04,N06,N07,N08 | missing/invalid/type/range/zero-limit admission evidence |
| Closed empty capability non-authority | N09 | unsupported/capability-shape rejection; no capability authority |
| Expected-ABI binding and W6 byte/ABI/cwasm order | L02-L12,S01 | stage-specific load rejects and source-only S01 defense-in-depth inspection |
| Registry integrity and fixture I/O closure | L01,L13,REG01-REG04 | duplicate/absolute/parent/symlink and malformed/missing fixture rejection before guest |
| Positive accepted outcomes and complete bounded output | P01-P03,P08,P10,P16,P17,P18 | exact output/hash/length; 512-byte complete output; comparator controls; zero-cap empty output |
| Raw guest outcome preservation | P04,P05,P06,P07,P09,B07,B09,B13,P15 | raw ok/guest_err/trap retained through local budget/host classification |
| Budget limiter/time/fuel/serialization semantics | B01-B10,P06,P07 | local_budget plane/resource/stage evidence, typed out-of-fuel, deterministic injected durations |
| Host fault classification | B11,B13,P15 | store/configure/instantiate/bind/post-call faults remain host_error, never guest/budget mislabels |
| Freshness and known-reuse controls | P11-P15,KR01-KR03 | linear-memory fresh-state evidence and raw reuse controls; KR04-KR06 absent |
| Pre-guest lifecycle/no-result/no-receipt closure | B12 plus all pre_guest N/L/B cases | full monotone/stage-specific lifecycle closure and no output/guest result/receipt |
| One-Engine batch topology | ENG01 | 112 primary cases share one Engine identity; engine_new_count=1 |
| CLI controls | CLI01-CLI03 | malformed/invalid UTF-8/unreadable/duplicate/raw-option and initialization-failure controls |
| Evidence writer controls | WR01-WR03 | append-only permissions, preservation, synthetic green roots/handoffs, secret rejection |
| Harness mutation/fault provenance | 24 override/fault primary cases and CLI03 | closed before/after hash records including REG04 symlink manifest provenance |
| Current-run override confinement | REG01-REG04 plus host negative tests | foreign-run roots rejected before override reads; escape mutations fail closed |
| Open-gap emission and non-production boundary | summary/handoff/README/deviation ledger | V26-INT-MISS-01..05 and W6-MISS-02..09 emitted; no production/W7 claim |

## Exact expanded-case map

Every row below maps to `cases/<case-id>.json` in the reviewed final evidence run. `status=not_applicable` is a planned source-only control, not a pass or failure.

| case | matrix row(s) | scope | expected plane | expected class | expected stage | final status | evidence |
|---|---|---|---|---|---|---|---|
| V26-INT-P01 | P01 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P01.json |
| V26-INT-P02 | P02 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P02.json |
| V26-INT-P03 | P03 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P03.json |
| V26-INT-P04 | P04 | primary_batch | guest_err |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P04.json |
| V26-INT-P05 | P05 | primary_batch | trap |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P05.json |
| V26-INT-P06 | P06 | primary_batch | local_budget | local_limit_exhausted |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P06.json |
| V26-INT-P07 | P07 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P07.json |
| V26-INT-P08 | P08 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P08.json |
| V26-INT-P09 | P09 | primary_batch | guest_err |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P09.json |
| V26-INT-P10 | P10 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P10.json |
| V26-INT-P11-01 | P11 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P11-01.json |
| V26-INT-P11-02 | P11 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P11-02.json |
| V26-INT-P12-01 | P12 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P12-01.json |
| V26-INT-P12-02 | P12 | primary_batch | guest_err |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P12-02.json |
| V26-INT-P12-03 | P12 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P12-03.json |
| V26-INT-P13-01 | P13 | primary_batch | trap |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P13-01.json |
| V26-INT-P13-02 | P13 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P13-02.json |
| V26-INT-P14-01 | P14 | primary_batch | local_budget | local_limit_exhausted | response_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P14-01.json |
| V26-INT-P14-02 | P14 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P14-02.json |
| V26-INT-P15-01 | P15,B13 | primary_batch | host_error | fuel_accounting_error | fuel_accounting | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P15-01.json |
| V26-INT-P15-02 | P15,B13 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P15-02.json |
| V26-INT-B13-03 | B13 | primary_batch | host_error | response_serialization_error | response_serialization | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B13-03.json |
| V26-INT-B13-04 | B13 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B13-04.json |
| V26-INT-P16 | P16 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P16.json |
| V26-INT-P17 | P17 | primary_batch | ok |  | guest_call | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P17.json |
| V26-INT-N01-01 | N01 | primary_batch | admission_reject | invalid_artifact_digest | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N01-01.json |
| V26-INT-N01-02 | N01 | primary_batch | admission_reject | invalid_artifact_digest | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N01-02.json |
| V26-INT-N01-03 | N01 | primary_batch | admission_reject | invalid_artifact_digest | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N01-03.json |
| V26-INT-N01-04 | N01 | primary_batch | admission_reject | unknown_artifact_digest | registry_resolve | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N01-04.json |
| V26-INT-N02-01 | N02 | primary_batch | admission_reject | unsupported_abi_version | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N02-01.json |
| V26-INT-N02-02 | N02 | primary_batch | admission_reject | unsupported_abi_version | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N02-02.json |
| V26-INT-N03-01 | N03 | primary_batch | admission_reject | invalid_execution_id | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N03-01.json |
| V26-INT-N03-02 | N03 | primary_batch | admission_reject | invalid_execution_id | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N03-02.json |
| V26-INT-N03-03 | N03 | primary_batch | admission_reject | invalid_attempt | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N03-03.json |
| V26-INT-N03-04 | N03 | primary_batch | admission_reject | invalid_attempt | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N03-04.json |
| V26-INT-N03-05 | N03 | primary_batch | admission_reject | invalid_attempt | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N03-05.json |
| V26-INT-N03-06 | N03 | primary_batch | admission_reject | invalid_attempt | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N03-06.json |
| V26-INT-N04-01 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-01.json |
| V26-INT-N04-02 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-02.json |
| V26-INT-N04-03 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-03.json |
| V26-INT-N04-04 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-04.json |
| V26-INT-N04-05 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-05.json |
| V26-INT-N04-06 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-06.json |
| V26-INT-N04-07 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-07.json |
| V26-INT-N04-08 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-08.json |
| V26-INT-N04-09 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-09.json |
| V26-INT-N04-10 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-10.json |
| V26-INT-N04-11 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-11.json |
| V26-INT-N04-12 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-12.json |
| V26-INT-N04-13 | N04 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N04-13.json |
| V26-INT-N05-01 | N05 | primary_batch | admission_reject | invalid_request_shape | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N05-01.json |
| V26-INT-N05-02 | N05 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N05-02.json |
| V26-INT-N05-03 | N05 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N05-03.json |
| V26-INT-N05-04 | N05 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N05-04.json |
| V26-INT-N05-05 | N05 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N05-05.json |
| V26-INT-N06-01 | N06 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N06-01.json |
| V26-INT-N06-02 | N06 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N06-02.json |
| V26-INT-N06-03 | N06 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N06-03.json |
| V26-INT-N06-04 | N06 | primary_batch | admission_reject | invalid_budget_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N06-04.json |
| V26-INT-N07 | N07 | primary_batch | local_budget | local_limit_exhausted | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N07.json |
| V26-INT-N08 | N08 | primary_batch | local_budget | local_limit_exhausted | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N08.json |
| V26-INT-N09-01 | N09 | primary_batch | admission_reject | unsupported_capability_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N09-01.json |
| V26-INT-N09-02 | N09 | primary_batch | admission_reject | unsupported_capability_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N09-02.json |
| V26-INT-N09-03 | N09 | primary_batch | admission_reject | unsupported_capability_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N09-03.json |
| V26-INT-N09-04 | N09 | primary_batch | admission_reject | unsupported_capability_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N09-04.json |
| V26-INT-N09-05 | N09 | primary_batch | admission_reject | unsupported_capability_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N09-05.json |
| V26-INT-N09-06 | N09 | primary_batch | admission_reject | unsupported_capability_context | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N09-06.json |
| V26-INT-N10-01 | N10 | primary_batch | admission_reject | invalid_request_shape | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N10-01.json |
| V26-INT-N10-02 | N10 | primary_batch | admission_reject | invalid_schema_version | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N10-02.json |
| V26-INT-N11-01 | N11 | primary_batch | admission_reject | invalid_request_shape | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N11-01.json |
| V26-INT-L01 | L01 | primary_batch | host_error | registry_integrity | registry_resolve | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L01.json |
| V26-INT-L02 | L02 | primary_batch | load_reject | identity_digest_mismatch | identity_verify | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L02.json |
| V26-INT-L03 | L03 | primary_batch | load_reject | not_a_component | component_byte_parse | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L03.json |
| V26-INT-L04 | L04 | primary_batch | load_reject | core_import_present | core_abi_inspect | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L04.json |
| V26-INT-L05 | L05 | primary_batch | load_reject | nonzero_imports | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L05.json |
| V26-INT-L06-01 | L06 | primary_batch | load_reject | legacy_export | core_abi_inspect | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L06-01.json |
| V26-INT-L06-02 | L06 | primary_batch | load_reject | missing_step_export | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L06-02.json |
| V26-INT-L06-03 | L06 | primary_batch | load_reject | unknown_export | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L06-03.json |
| V26-INT-L07-01 | L07 | primary_batch | load_reject | param_name | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-01.json |
| V26-INT-L07-02 | L07 | primary_batch | load_reject | param_type | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-02.json |
| V26-INT-L07-03 | L07 | primary_batch | load_reject | core_export_kind_or_type_mismatch | core_abi_inspect | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-03.json |
| V26-INT-L07-04 | L07 | primary_batch | load_reject | result_ok_type | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-04.json |
| V26-INT-L07-05 | L07 | primary_batch | load_reject | result_err_type | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-05.json |
| V26-INT-L07-06 | L07 | primary_batch | load_reject | result_shape | component_surface_validate | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-06.json |
| V26-INT-L07-07 | L07 | primary_batch | load_reject | step_async | component_byte_parse | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L07-07.json |
| V26-INT-L08 | L08 | primary_batch | load_reject | identity_digest_mismatch | identity_verify | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L08.json |
| V26-INT-L09 | L09 | primary_batch | load_reject | cwasm_component_binding_mismatch | component_decode_or_deserialize | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L09.json |
| V26-INT-L10-01 | L10 | primary_batch | load_reject | identity_digest_mismatch | identity_verify | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L10-01.json |
| V26-INT-L10-02 | L10 | primary_batch | load_reject | identity_digest_mismatch | identity_verify | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L10-02.json |
| V26-INT-L11 | L11 | primary_batch | load_reject | abi_version_mismatch | descriptor_check | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L11.json |
| V26-INT-L12 | L12 | primary_batch | host_error | expected_abi_digest_mismatch | expected_abi_binding | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L12.json |
| V26-INT-L13-01 | L13 | primary_batch | host_error | fixture_io_error | component_read | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L13-01.json |
| V26-INT-L13-02 | L13 | primary_batch | host_error | fixture_json_integrity | descriptor_read | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-L13-02.json |
| V26-INT-B01 | B01 | primary_batch | local_budget | local_limit_exhausted | instance_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B01.json |
| V26-INT-B02 | B02 | primary_batch | local_budget | local_limit_exhausted | instance_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B02.json |
| V26-INT-B03 | B03 | primary_batch | local_budget | local_limit_exhausted | compile_time_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B03.json |
| V26-INT-B04 | B04 | primary_batch | local_budget | local_limit_exhausted | post_preflight_compile_budget | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B04.json |
| V26-INT-B05 | B05 | primary_batch | local_budget | local_limit_exhausted | instantiation_time_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B05.json |
| V26-INT-B06 | B06 | primary_batch | local_budget | local_limit_exhausted | instance_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B06.json |
| V26-INT-B07 | B07 | primary_batch | local_budget | local_limit_exhausted | response_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B07.json |
| V26-INT-B08 | B08 | primary_batch | local_budget | local_limit_exhausted | request_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B08.json |
| V26-INT-B09 | B09 | primary_batch | local_budget | local_limit_exhausted | response_admission | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B09.json |
| V26-INT-B10 | B10 | primary_batch | local_budget | local_limit_exhausted | instance_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B10.json |
| V26-INT-B11-01 | B11 | primary_batch | host_error | store_create_error | store_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B11-01.json |
| V26-INT-B11-02 | B11 | primary_batch | host_error | store_configure_error | store_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B11-02.json |
| V26-INT-B11-03 | B11 | primary_batch | host_error | instantiation_error | instance_create | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B11-03.json |
| V26-INT-B11-04 | B11 | primary_batch | host_error | typed_binding_error | step_export_bind | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B11-04.json |
| V26-INT-B11-05 | B11 | primary_batch | host_error | fuel_accounting_error | fuel_accounting | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B11-05.json |
| V26-INT-REG01 | REG01 | primary_batch | host_error | registry_integrity | registry_resolve | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-REG01.json |
| V26-INT-REG02 | REG02 | primary_batch | host_error | registry_integrity | registry_resolve | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-REG02.json |
| V26-INT-REG03 | REG03 | primary_batch | host_error | registry_integrity | registry_resolve | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-REG03.json |
| V26-INT-REG04 | REG04 | primary_batch | host_error | registry_integrity | registry_resolve | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-REG04.json |
| V26-INT-ENG01 | ENG01 | derived_audit | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-ENG01.json |
| V26-INT-B12 | B12 | derived_audit | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-B12.json |
| V26-INT-P18 | P18 | unit_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-P18.json |
| V26-INT-S01 | S01 | source_control | not_applicable |  |  | not_applicable | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-S01.json |
| V26-INT-KR01 | P11 | cargo_unit_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-KR01.json |
| V26-INT-KR02 | P12 | cargo_unit_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-KR02.json |
| V26-INT-KR03 | P13 | cargo_unit_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-KR03.json |
| V26-INT-CLI01-01 | CLI01 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI01-01.json |
| V26-INT-CLI01-02 | CLI01 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI01-02.json |
| V26-INT-CLI01-03 | CLI01 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI01-03.json |
| V26-INT-CLI02-01 | CLI02 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI02-01.json |
| V26-INT-CLI02-02 | CLI02 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI02-02.json |
| V26-INT-CLI02-03 | CLI02 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI02-03.json |
| V26-INT-CLI03 | CLI03 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-CLI03.json |
| V26-INT-N11-02 | N11 | cli_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-N11-02.json |
| V26-INT-WR01-01 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-01.json |
| V26-INT-WR01-02 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-02.json |
| V26-INT-WR01-03 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-03.json |
| V26-INT-WR01-04 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-04.json |
| V26-INT-WR01-05 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-05.json |
| V26-INT-WR01-06 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-06.json |
| V26-INT-WR01-07 | WR01 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR01-07.json |
| V26-INT-WR02 | WR02 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR02.json |
| V26-INT-WR03-01 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-01.json |
| V26-INT-WR03-02 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-02.json |
| V26-INT-WR03-03 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-03.json |
| V26-INT-WR03-04 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-04.json |
| V26-INT-WR03-05 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-05.json |
| V26-INT-WR03-06 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-06.json |
| V26-INT-WR03-07 | WR03 | writer_control | control_pass |  |  | pass | v26/integration/evidence/integration-20261207T152704Z-34454x617822/cases/V26-INT-WR03-07.json |

## Remediated review defects now conforming

| prior defect | final conformance evidence |
|---|---|
| B1 post-call out-of-fuel raw outcome overwrite | `adapter.rs` preserves raw `trap`; direct branch test and deterministic `fuel_limit=2` guest-call test pass; P06 remains lawful stage-dependent `instance_create` in this run |
| B2 missing harness before/after provenance | all 24 mutated harness cases carry exact closed provenance, 28 records; REG04 symlink is manifest-recorded with target hash/length |
| B3 foreign-run override root accepted | harness parser and adapter enforce equality with current run ID before override reads; negative tests and REG01-REG04 evidence pass |
| B4 incomplete pre-guest comparator | all 84 pre-guest cases satisfy output/result/receipt closure, raw `not_attempted`, monotone lifecycle closure, pre-deserialization deserialize=false, and exact suffix assertions |

Open gaps are not closed by this matrix; see `docs/reviews/v26-integration-deviation-ledger-2026-12-07.md`.
