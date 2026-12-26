---
id: v29-fb-mig-dryrun-retry-1-report
type: experiment-report
status: pass / disposable_scratch_only / no_gate_pass
date: 2026-12-16
scope_id: MIG-DRYRUN-RETRY-1
---

# V29 MIG-DRYRUN retry-1 migration mechanism dry-run/negative report

## 1. Execution record summary

- experiment_id: `LOCAL-MIG-DRYRUN-RETRY-1-20261216`
- execution model: ordinary local disposable PostgreSQL scratch experiment under the reset personal governance model.
- direct user instruction: 「作为普通本地 disposable PostgreSQL scratch experiment 执行简化版 MIG-DRYRUN retry。」
- started_at: `2026-12-16T12:34:52.843716Z`
- finished_at: `2026-12-16T12:35:05.064455Z`
- side_effect_class: `filesystem-scratch + database-scratch`

## 2. Input identity

- repository_commit: `93f1a9872946f7023ee004de6464989467131b4a`
- technical input digest: `5f501f365b4d8e003699063a1b52730d34d2a5d47277043c8c97ddf7138c2e95`
- harness_sha256: `19ea5079780854a622a8d5cb49997368b6b89b8af822284e3b943319dab7bf4a`
- fixture_manifest_sha256: `b12399041f5cf8bdd0d0e22b8e0a3c11bb3d244722ccf1780c1065edd1911e46`
- PostgreSQL toolchain: `18.4` (`initdb`, `postgres`, `pg_ctl`, `createdb` all local pgembed binaries)
- Python: `3.12.11`; psycopg2: `2.9.12`

## 3. Result

- overall_conclusion: **pass**
- mechanism evidence class: `migration mechanism dry-run/negative tests only`
- foundation-v2 prerequisite evidence: **yes_exact_input_only** for the exact tested input only
- migration implementation authorization: **none**
- target apply authorization: **none**
- gate credit: **none**

## 4. Counts

| count | value |
|---|---:|
| positive cases passed | 2 / 2 |
| negative cases passed | 5 / 5 |
| disposable clusters created | 6 |
| disposable clusters destroyed | 6 |
| unexpected durable partial writes in negative operations | 0 |
| input file digest mismatches after run | 0 |

## 5. Per-case results

| case | type | expected refusal | actual refusal | result | failure class |
|---|---|---|---|---|---|
| `apply` | positive | `n/a` | `n/a` | `pass` | `none` |
| `replay` | positive | `n/a` | `n/a` | `pass` | `none` |
| `missing_dependency` | negative | `missing_dependency` | `missing_dependency` | `pass` | `none` |
| `unknown_version` | negative | `unknown_higher_version` | `unknown_higher_version` | `pass` | `none` |
| `digest_mismatch` | negative | `digest_mismatch` | `digest_mismatch` | `pass` | `none` |
| `object_without_marker` | negative | `object_without_marker` | `object_without_marker` | `pass` | `none` |
| `marker_without_objects` | negative | `object_missing` | `object_missing` | `pass` | `none` |

Negative-case pass means the orchestrator refused with the exact expected fail-closed reason and no unintended durable partial write was observed. Tool startup failure, connection failure, or unrelated errors were not counted as negative-test passes.

## 6. Scratch lifecycle and isolation

- exact scratch root class: subscope-owned disposable scratch only; no reuse as a managed target.
- scratch PostgreSQL lifecycle facts: clusters created=6, started=6, connection_target_confirmed=6, stopped=6, destroyed=6; Unix-socket-only with TCP listening disabled when connection confirmation passed; aggregate cleanup proof: `True`.
- socket file UTF-8 byte lengths: min=90, max=90 bytes including NUL; retry preflight required `<= 100` bytes including NUL.
- scratch root final disposition: `removed`.
- no external network, real provider, managed/persistent/manual/production target, business data, reference-SQL-as-migration execution, version 6/7 apply, central-catalog fixture registration, or executable schema/migration implementation was used.
- child processes used a scrubbed environment with provider keys, secrets, authentication tokens, and PG* connection variables removed.

## 7. Evidence identity and permissions

- raw evidence SHA256: `7d9ed7a9f102b10ac7dc681b2923cb93cc831435e33f295f3c986715b164a0e9`
- raw evidence mode: `0600`
- public report mode: `0644`
- raw evidence is retained only in the private scratch report root. This public report contains only status, counts, digests, tool/input identity, and failure classes; it contains no DSN, host, port, password, secret, artifact bytes, business rows, or private scratch paths.

## 8. Boundary

This result is not migration implementation authorization, not target apply authorization, not managed-target evidence, not algorithm freeze, not baseline signoff, and not gate credit. If final foundation-v2 candidate inputs, mechanisms, profile, harness, fixtures, or execution scope change, corresponding final-candidate verification is still required.
