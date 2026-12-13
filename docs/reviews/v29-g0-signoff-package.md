# V29 G0 Sign-off Package — RP-05 vector contract amendment candidate

| 项 | 值 |
|---|---|
| 日期 | 2026-12-13 |
| 状态 | **candidate / not finally approved** |
| 决策状态 | **PENDING OWNER REVIEW**；本文不声称 final approval、不声称 G1 gate pass、不声称任何 vector 已执行 |
| freeze index | `docs/reviews/v29-g0-reference-freeze.md` |
| validation summary | `docs/designs/v29-g0/validation-summary.json` |

本 package 是 RP-05 vector contract amendment 的 candidate review package。它只记录机器可核验 digest、golden provenance 摘要与验证边界，等待 owner 对 exact bytes/digests 的后续审查、RP-06 vector runner evidence、独立 review、以及 OG-FINAL-G1-SIGNOFF。本文不是 owner final approval，不把任何 pending baseline 签认为 final。

## 1. Historical baselines — not final approval for this candidate

旧 baseline 只作为历史输入和差异审计锚点保留：

| historical item | SHA-256 | disposition |
|---|---|---|
| original pre-RP-03 `docs/reviews/v29-g0-reference-freeze.md` | `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c` | historical baseline only; **not final approval of the RP-05 candidate** |
| original pre-RP-03 `docs/designs/v29-g0/validation-summary.json` | `e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1` | historical validation summary only |
| RP-03 candidate `docs/reviews/v29-g0-reference-freeze.md` | `65e398fa68d6306e56da61ace3212bce7a8ad487f6a6d0e48a978e1df5eea9fe` | superseded by the RP-05 vector-contract amendment; historical input only |
| RP-03 candidate `docs/designs/v29-g0/validation-summary.json` | `e663cc4ae69f8513f2368c889e58ec9809ec9468645f3030b6ee3d8ddd601146` | superseded by regenerated RP-05 summary; historical input only |
| pre-RP-05 `docs/designs/v29-g0/validate_g0_artifacts.py` | `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd` | superseded validator input; historical input only |

2026-12-12 对旧 digest baseline 的 owner decision 是历史事实，但它不自动扩展、转移或升级为对本文 RP-05 candidate digest baseline 的 final approval。任何 final signoff 必须明确引用新的 reviewed candidate bytes/digests。

## 2. RP-05 candidate digest baseline

| item | SHA-256 | candidate fact |
|---|---|---|
| `docs/reviews/v29-g0-reference-freeze.md` | `b17edca60c5e4abc25379e5145f549117aefdc4569c83d8e766417e9777b6cdc` | candidate re-freeze index after vector-contract and README consistency amendment; not self-indexed |
| `docs/designs/v29-g0/validation-summary.json` | `cc7c21adc3c668b34e4a03a2321ea733d398171240ed113e8a8eb50d0ad8c7c6` | regenerated once with `--write-summary` after the final RP-05 freeze rows were updated |
| `docs/designs/v29-g0/validate_g0_artifacts.py` | `ad9210011415d7ab76b59cb12b2f4fc962ece08acdd64a1fa26e48b7030556ce` | validator/vector digest tooling amended for the exact five-entry closed set |
| `docs/designs/v29-g0/vectors/manifest.json` | `667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080` | amended consumption rules, 5/8/35 classification metadata, mirror digests, and scoped runner statement |
| `docs/designs/v29-g0/vectors/README.md` | `60ffad6f5d07f788f4b483de91dc5a8288c142cbeb28771652e0e4409137d0cd` | candidate explanatory text aligned with the five executable entries and `ES-CANON-001` byte pinning |
| `docs/designs/v29-g0/vectors/am.json` | `7bbc5a938f5ddd4d09025a0180ecc6bc6f8ca98e3191444eb9d13a6f6c2da98c` | three AM closed vectors executable; other AM entries unchanged |
| `docs/designs/v29-g0/vectors/es.json` | `b7a1a5054dfedb5475c2e2ae11ca1a44325341ab6f732470b143ae63e2538cb9` | two ES closed vectors executable; other ES entries unchanged |
| `docs/designs/v29-g0/vectors/schema/v29-g0-vector-file-v1.schema.json` | `df4018e4d6b2e19466167b84923295194b2c7b3327ebb9ff38adf8183210dded` | in-place schema amendment for the exact executable/non-executable shapes |
| `docs/designs/v29-g0/vectors/schema/v29-g0-vector-manifest-v1.schema.json` | `935284fa7105d0ca43aae5e7e4f69fab8e2a0018e2043a6635d443fe6def1634` | unchanged manifest schema; digest retained for audit completeness |
| `v29/migrations.py` | `6f8c388b120941181755c873324eae3d043266e940ee406ee42ba0ffd6ac1e11` | only mechanical digest pins changed under owner-approved consistency repair; no runner/receipt/coverage/ACL/correction logic change |
| `v29/tests/test_contracts.py` | `bfdf8630da94a7b2ae4b274ad6806c9ad411448ff37d5803baa79f4f7f960862` | only mechanical digest pins changed under owner-approved consistency repair; no test logic change |

No self-digest row for `v29-g0-reference-freeze.md` has been added to that freeze index. This mutable signoff package is validation/review support and is not part of the 25-artifact freeze inventory.

## 3. RP-05 vector amendment boundary

Exactly five vector entries are executable under runner identity `v29-g1-vector-runner-v1`:

1. `AM-MIG-001`
2. `AM-MIG-002`
3. `AM-SEARCHPATH-001`
4. `ES-CANON-001`
5. `ES-VERSION-001`

The other 43 entries remain `executable:false`, `runner:null`, `harness_input.status:not_executable`, and `vector_result:not_run`. The classification remains 5 G1 in-scope / 8 G1 partial / 35 later-gate. Family-level `runner` remains `null`; manifest `owner_signed` remains `false` and manifest-level `runner` remains `null`.

RP-05 changed vector contract/evidence metadata, vector README consistency statements, validation support, and mechanical digest pins. It did not change SQL reference bytes, ACL re-freeze bytes, RP-04 correction logic, `0006_wasm`, vector runner implementation, migration runner behavior, receipt/coverage v1 logic, or any receipt/coverage v2 design. It did not execute vectors.

## 4. Golden provenance summary

`ES-CANON-001` now embeds a candidate structured request fixture and response fixture in `harness_input.golden`, exact canonical request/response bytes as hex, their SHA-256 digests, and the required negative-input literals. The recorded digests are:

| golden item | SHA-256 of exact canonical bytes |
|---|---|
| request bytes | `75a4888c7a86e9389785998cb7f07f0ca783479891de32cecf35d2d1ea0002cb` |
| response bytes | `f272640a1147e3e9d492f5cc47d83ea54d849f9934912670336f90b45b3fdb67` |

The provenance recorded in the vector states that the bytes are independently derived from frozen contract text (`docs/designs/v29-exec-seam-v1.md` §2 and `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5.2), are canonical UTF-8 with keys ordered by UTF-8 bytes, use compact separators and the single permitted escape form, contain no terminal LF, and are **not** derived from runner output, test output, or production encoder output. `validate_g0_artifacts.py` independently recomputes those bytes from the embedded structured fixtures using its own validator-local implementation of the frozen rules and compares the exact bytes and SHA-256 digests. This is static validation only, not vector execution.

`AM-SEARCHPATH-001` now embeds a per-function frozen search-path map extracted from `docs/designs/v29-g0/sql/security_definer_api.sql` (`sha256:15a7e866adeabee47595857053d2f97854ad8cd22d3143aa6effcf788f99924b`). The embedded provenance records four literal groups covering all 34 reference functions, their normalized `proconfig` spellings, source lines, and explicit exclusions of installed-database, runner-output, and test-output authority. The validator independently re-extracts the same map from the frozen SQL bytes and requires exact equality.

## 5. Machine validation evidence for the candidate bytes

Commands run from repository root after the README/freeze/companion digest closure:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary
python3 docs/designs/v29-g0/validate_g0_artifacts.py
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -c "from v29.migrations import _check_static; _check_static()"
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -c "from v29.tests.test_contracts import _check_static_contracts; _check_static_contracts()"
PYTHONDONTWRITEBYTECODE=1 uv run --frozen python -  # stdin probe: vector JSON Schema + vector digest/static invariants
```

Observed results:

| check | exit | machine-readable result |
|---|---:|---|
| `validate_g0_artifacts.py --write-summary` | 0 | `overall_status=pass`; summary regenerated at `docs/designs/v29-g0/validation-summary.json` |
| `validate_g0_artifacts.py` | 0 | `overall_status=pass`; manifest files 8/8; freeze rows 25/25; executable closed set 5/5 |
| `_check_static` | 0 | `static_preflight=pass`; `freeze=pass artifacts=25 companions=3 validator_runs=1`; `vectors_pass=0` |
| `_check_static_contracts` | 0 | `cases=168`; `coverage_rows=48`; `partition=5/8/35`; `vectors_pass=0` |
| vector JSON Schema + digest/static invariant probe | 0 | `jsonschema_errors=0`; 48/48 vector digests match; schema contract 0 failures; executable IDs exactly the five listed above; `non_executable_count=43`; `bytes_pinned_true_ids=ES-CANON-001` |

The stdin probe creates no repository artifact; it uses the already-locked `jsonschema` package plus the existing `check_vector_digests_and_invariants` and `check_vector_schema_contract` functions in `validate_g0_artifacts.py`. Validation remains static artifact validation only: it does not execute SQL against production, approve owner decisions, execute runtime vectors, or pass any G0–G8 gate.

## 6. Explicit non-claims

- This is **candidate-only** review text.
- No final owner approval is recorded here.
- No G1 gate pass is claimed.
- No vector has executed in this slice; all vector execution remains `not_run` until RP-06 evidence exists.
- `vectors.pass` is not claimed as 5 or any positive number under this amendment.
- No receipt/coverage v2 artifact is created or approved here.
- RP-06 vector runner implementation, production correction, independent review, and final G1 signoff remain outside this candidate.
- Migration runner and v1 receipt/coverage logic are unchanged; only mechanical digest pins in `v29/migrations.py` and `v29/tests/test_contracts.py` were updated for the re-signed artifact bytes.

## 7. Pending owner decision record

```text
owner: <pending>
decision: <pending>
candidate_freeze_index_sha256: b17edca60c5e4abc25379e5145f549117aefdc4569c83d8e766417e9777b6cdc
candidate_validation_summary_sha256: cc7c21adc3c668b34e4a03a2321ea733d398171240ed113e8a8eb50d0ad8c7c6
validator_sha256: ad9210011415d7ab76b59cb12b2f4fc962ece08acdd64a1fa26e48b7030556ce
approved_at: <pending>
notes/conditions: candidate only; final approval requires explicit owner review of exact bytes, RP-06 execution evidence, independent verification, and final signoff
```

## 8. Final owner signoff — V29 G1 gate pass

| item | signed value |
|---|---|
| owner decision | **approved V29 G1 gate pass** |
| approved_at | `2026-12-13T08:51:32+08:00` |
| exact reviewed candidate commit | `0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5` |
| independent re-review | **PASS**, RepoPrompt session `75CAE2FD-FAEA-45B3-81B6-9040555FEA6D` |
| freeze index SHA-256 | `b17edca60c5e4abc25379e5145f549117aefdc4569c83d8e766417e9777b6cdc` |
| validation summary SHA-256 | `cc7c21adc3c668b34e4a03a2321ea733d398171240ed113e8a8eb50d0ad8c7c6` |
| final v2 receipt | `v29/.scratch/receipts/fc6f655b-94d5-4af8-8e46-4c34313688e5-receipt.json` |
| final receipt SHA-256 | `d98acfb98c025f3a485452880159b6a05bd81151541ab2ad0809415a86238620` |
| final v2 coverage | `v29/.scratch/receipts/fc6f655b-94d5-4af8-8e46-4c34313688e5-coverage.json` |
| final coverage SHA-256 | `5971b4d84dba3e84cb5f786139e7fa6ce8bdb926aed416a2349f41662a8ce63e` |
| runner identity | `v29-g1-vector-runner-v1` |
| vector execution digest | `098f6db7d7d767a252cc9df6ca4238f95e0a41b8984847f93e0448cf64287039` |
| vector result | 5 pass / 0 fail / 43 not_run; partition 5/8/35 |
| strict ACL | 4 global function default rows; 4 table + 4 function probes; object grants 159/159 |
| cleanup | scratch destroyed; no remaining cluster directories |

The owner approves the exact candidate commit and digests above as **V29 G1 gate pass** for the owner-approved five-vector closed set. This decision supersedes the pending-owner status in §7 only for this exact candidate; §§1–7 remain the historical candidate record.

This signoff does **not** authorize production database correction, does not close `D2/D4–D10`, does not execute `0006_wasm` or G2–G8, and does not convert the 43 non-executable rows into passes. The private receipt/coverage files remain untracked evidence; their public-safe identity is the run id and SHA-256 values recorded above.
