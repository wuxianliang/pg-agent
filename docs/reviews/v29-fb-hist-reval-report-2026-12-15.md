# V29 FB HIST-REVAL Report — 2026-12-15

status: **completed**
overall_conclusion: **mixed_limited_revalidation**

## Scope

Historical evidence independent revalidation. Four conclusions are separated below. This report is not owner signoff, not implementation authorization, and not foundation-v2/G2 gate credit.

## Four-way conclusions

| dimension | conclusion |
|---|---|
| historical schema validity | `supported_limited_static_schema_validity` |
| historical evidence authenticity | `byte_identity_and_internal_consistency_match; provenance_limited_to_signed_record` |
| current regression applicability | `historical_receipts_are_regression_inputs_not_current_execution_proof` |
| owner signoff and gate credit | historical exact-scope signoff `owner_signed_g1_gate_pass_exact_scope`; current foundation-v2/G2 credit `none` |

## Counts and digests

| item | value |
|---|---|
| relevant input rows | `65` |
| evidence runs assessed | `3` |
| input hash stats | `{"current_match": 63, "git_object_match": 2, "historical_git_match": 31, "mismatch": 0, "missing": 0, "signoff_git_match": 1}` |
| activation input SHA-256 | `5c1a1a5d13f4ec16b85c4f55210b0ec49704dda5d1d684f79f1a085ebafeac66` |
| harness SHA-256 | `1dce54b2edca0de405731d5d7858c15a0c2877e41b2608ad1dcf70e9236f350a` |
| fixture manifest SHA-256 | `4402b70f1f4e61de529bacc4e620fd7dd26e742a6fe439fcaba9c01afddf337a` |
| raw evidence SHA-256 | `fd9309738fcd7cb606296dbcc7fba5e98ed7e2d003c858969ac153cb05737d6c` |
| errors | `0` |
| warnings | `3` |

## Boundaries

- No live target, database, network, or real provider was used.
- No SQL, migration, frozen contract, signed evidence, or historical file was modified.
- Historical owner signoff remains valid only in its exact signed scope; it does not transfer to foundation-v2 or G2.
- Receipt/coverage embedded digest algorithms were not independently reconstructed; exact evidence bytes are bound by input-bundle SHA-256 and internal consistency checks.
- Public report contains no DSN, host, port, password, secret, prompt/content/reasoning, artifact bytes, business rows, or private scratch paths.
