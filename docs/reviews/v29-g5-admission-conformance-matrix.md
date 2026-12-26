# V29 G5 admission conformance matrix (2026-12-26)

This matrix records the production admission and trust-chain closeout. It does not claim a G5 executor, guest execution, a second ledger, or a provider call.

Closeout tree: S5 HEAD `c04193e1d19e30ee46ce6043f2a3ffc3f397dd31` plus the S6 registry test and these documents. The guarded step digest is `57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d`.

## Two clean `accept --profile g5` runs

Both runs were fresh scratch clusters inside `v29/tests/test_g5_registry.py`. Private evidence is `v29/.scratch/g5-admission-closeout/` (directory `0700`, files `0600`, gitignored).

| Run | Started | Result |
|---|---|---|
| 1 | `2026-12-25T23:26:24Z` | `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14 cleanup=pass` |
| 2 | `2026-12-25T23:26:35Z` | `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14 cleanup=pass` |

The applied version list and the guarded step digest match. `accept("g5")` applies the registry and proves cleanup. It does not insert an admission row. The admission id for the pinned fiber-core sample is `f10a5b31-5ab9-5096-b8ac-dc27e7a53f30`, artifact digest `e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc`. The role-audit gate checks those values, and the trust-chain gate replays the same id after a PostgreSQL restart.

## Gates

| Gate | Exit | Result |
|---|---|---|
| `uv run --frozen python v29/tests/test_g5_expected_contract.py` | 0 | `[passed] v29 g5 expected contract; cases=15` |
| `uv run --frozen python v29/tests/test_g5_registry.py` | 0 | `[passed] v29 g5 admission trust chain; cases=61; live=true` |
| `uv run --frozen python v29/tests/test_g5_admission.py --live` | 0 | `[passed] v29 g5 admission; cases=347; live=true` |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | 0 | `[passed] v29 g5 role audit; cases=332; live=true` |
| `uv run --frozen python v29/tests/test_g5_approval.py --live` | 0 | `[passed] v29 g5 approval; cases=62; live=true` |
| `uv run --frozen python v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | `[passed] v29 g5 trust chain; cases=83; live=true` |
| `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | 0 | `[passed] v29 g3 registry catalog; cases=13; stage=G3-S8` |
| `python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py` | 0 | `pgagent_component_freeze=pass artifacts=4` |
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 | `overall_status=pass` |
| `uv run --frozen python tools/check_g3_regression.py --through G3-S8 --full` | 0 | `g3_regression=pass through=G3-S8 gates=26 cases=1318`; `g3_frozen=pass`; `g3_aggregate=pass commands=19` |

## Trust-chain rows

`test_g5_trust_chain_matrix.py` asserts T1–T14 on PostgreSQL 18.4 (`server_version_num` 180004):

| Row | Result asserted |
|---|---|
| T1 | matching require returns `approved`; verify of the same bytes returns `verified` and writes nothing |
| T2 | one flipped artifact-digest nibble returns `denied` / `artifact_digest_mismatch` and writes nothing |
| T3 | revoked approval: require `denied` / `approval_absent` |
| T4 | superseded approval: require `denied` / `approval_absent`; the successor stays `approved` |
| T5 | admitted and never approved: `denied` / `approval_absent` |
| T6 | rejection id: `denied` / `admission_absent` |
| T7 | owner parser update raises `55000`; a mutated-parser insert raises `23514` on `artifact_admissions_profile`; the stored row stays `approved`; a require that presents the mutated context digest is `denied` |
| T8 | two extra sections, one fiber declaration: two admission rows; approving one leaves the other `approval_absent` |
| T9 | after `pg_ctl` restart, the same bytes replay the same admission id and digests |
| T10 | concurrent admit: one `committed`, one `replay`, one row |
| T11 | concurrent approve: one `committed`, one `replay`, one active row |
| T12 | revoke-then-approve leaves grant 2 active; approve-then-revoke leaves zero active; the overlap leaves at most one active row |
| T13 | wrong `admission_context_digest` inserts raise `23514` on the admission and approval context checks |
| T14 | admit before the pin row: `expected_contract_absent`, zero admissions; approve of that id: `admission_required`, zero approvals |

Version 6 is not loaded. The step contains no `INSERT INTO v29_cordis.requests`.

## Dual-round admission reproduction (2026-12-26)

After the closeout above, the full G5 admission/approval/trust-chain suite was rerun twice on fresh disposable PostgreSQL 18.4 scratch clusters with `uv run --frozen`; the command-level evidence is recorded in [v29-g5-admission-dual-reproduction-2026-12-26.md](v29-g5-admission-dual-reproduction-2026-12-26.md). Both rounds exited 0 with identical final counts (expected contract 20, resolver pin 122, registry 61, admission 354, role audit 339, approval 71, trust chain 92) and identical pinned resolver/expected-surface digests. `validate_g0_artifacts.py`, `validate_pgagent_component_freeze.py`, `test_contracts.py`, and `test_g5_cbor_profile.py` also passed. After D-G5-07 was closed by commit `059d3a7`, only role audit and approval were rerun in both rounds (332 → 339 and 62 → 71); the other five gates retain their original dual-round evidence. D-G5-07 is closed in the deviation ledger; the step 14 SQL 64-hex-only `resolver_digest` constraint remains and is owned by the executor trust chain. The historical rows above are unchanged; this section only appends the later reproduction evidence.
