# V29 G0 Sign-off Package — ACL re-freeze candidate

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | **candidate / not finally approved** |
| 决策状态 | **PENDING OWNER REVIEW**；本文不声称 final approval、不声称 G1 gate pass |
| freeze index | `docs/reviews/v29-g0-reference-freeze.md` |
| validation summary | `docs/designs/v29-g0/validation-summary.json` |

本 package 是 RP-03 ACL re-freeze 的 candidate review package。它只记录机器可核验 digest 与验证边界，等待 OG-ACL-REFREEZE-DIGEST、独立 review、以及 OG-FINAL-G1-SIGNOFF。本文不是 owner approval，不把任何 pending baseline 签认为 final。

## 1. Historical baseline — not final approval for this candidate

旧 baseline 只作为历史输入和差异审计锚点保留：

| historical item | SHA-256 | disposition |
|---|---|---|
| `docs/reviews/v29-g0-reference-freeze.md` | `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c` | historical baseline only; **not final approval of the RP-03 candidate** |
| `docs/designs/v29-g0/validation-summary.json` | `e95948eaa8a7a6f91dd5c960a3f82953d1c46e014e444da978c8f1bb46a1daf1` | historical validation summary only |
| `docs/designs/v29-g0/validate_g0_artifacts.py` | `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd` | unchanged validator input shared by old and new candidates |

2026-12-12 对旧 digest baseline 的 owner decision 是历史事实，但它不自动扩展、转移或升级为对本文 candidate digest baseline 的批准。任何 final signoff 必须明确引用新的 reviewed candidate bytes/digests。

## 2. RP-03 candidate digest baseline

| item | SHA-256 | candidate fact |
|---|---|---|
| `docs/reviews/v29-g0-reference-freeze.md` | `65e398fa68d6306e56da61ace3212bce7a8ad487f6a6d0e48a978e1df5eea9fe` | candidate re-freeze index; not self-indexed |
| `docs/designs/v29-g0/validation-summary.json` | `e663cc4ae69f8513f2368c889e58ec9809ec9468645f3030b6ee3d8ddd601146` | regenerated once with `--write-summary` under RP-03 order |
| `docs/designs/v29-g0/validate_g0_artifacts.py` | `130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd` | validator intentionally unchanged; same digest is expected, not an error |

No self-digest row for `v29-g0-reference-freeze.md` has been added to that freeze index. This mutable signoff package is validation/review support and is not part of the 25-artifact freeze inventory.

## 3. Candidate SQL change boundary

RP-03 changed exactly four function default-privilege statements from schema-local form to global form by deleting only `IN SCHEMA <schema>`:

- `v29_cordis_executor` / functions / `PUBLIC` in `0001_cordis_base.sql` and derived `v29/cordis/schema_v1.sql`;
- `v29_migration_admin` / functions / `PUBLIC` in `0001_cordis_base.sql` and derived `v29/cordis/schema_v1.sql`;
- `v29_exec_owner` / functions / `PUBLIC` in `0003_exec_base.sql` and derived `v29/exec/schema_v1.sql`;
- `v29_runtime` / functions / `PUBLIC` in `0005_runtime_projection.sql` and derived embedded `STEP5_SQL`.

The four table default revokes remain schema-scoped. No vector file, `0006_wasm.sql`, object ACL, role, object owner, function signature, search_path, grant, migration ordering, or production database was changed by this candidate package.

## 4. Machine validation evidence for the candidate bytes

Commands run from repository root in RP-03 order:

```bash
python3 docs/designs/v29-g0/validate_g0_artifacts.py
python3 docs/designs/v29-g0/validate_g0_artifacts.py --write-summary
```

Both commands exited **0** and reported `overall_status=pass`; the second command was used once solely to regenerate `validation-summary.json` as authorized for the ACL re-freeze. Validation remains static artifact validation only: it does not execute SQL against production, approve owner decisions, execute runtime vectors, or pass any G0–G8 gate.

## 5. Explicit non-claims

- This is **candidate-only** review text.
- The old baseline `190879b48d6c95f15711fad34b5dc4ae2d94469b9d0472614994fc86d2fb0f4c` is historical and is not final approval of this candidate.
- No final owner approval is recorded here.
- No G1 gate pass is claimed.
- `vectors.pass` remains 0 under the v1 receipt/coverage semantics; vector execution remains `not_run`.
- RP-04 forward correction, RP-05 vector amendment, vector execution, production correction, and final G1 signoff remain outside this candidate.

## 6. Pending owner decision record

```text
owner: <pending>
decision: <pending>
candidate_freeze_index_sha256: 65e398fa68d6306e56da61ace3212bce7a8ad487f6a6d0e48a978e1df5eea9fe
candidate_validation_summary_sha256: e663cc4ae69f8513f2368c889e58ec9809ec9468645f3030b6ee3d8ddd601146
validator_sha256: 130c985e2d23fe5d207df8d08377fae9a96dd3220cc4f92bd2040df92eb289fd
approved_at: <pending>
notes/conditions: candidate only; final approval requires explicit owner review of exact bytes and independent verification
```
