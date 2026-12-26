---
id: v29-fb-mig-dryrun-report
type: verification-report
status: failed / disposable_scratch_only / no_gate_pass
date: 2026-12-16
scope_id: MIG-DRYRUN
---

# V29 FB MIG-DRYRUN migration mechanism dry-run/negative report

## 1. Activation record summary

- activation_id: `ACT-FB-20261216-010`
- activation_requested_at: `2026-12-16T03:30:37.486157Z`
- owner immediate confirmation exact quote: 「我作为 owner 即时确认激活 MIG-DRYRUN。严格按 verification plan §4 的 MIG-DRYRUN 子项执行：仅限本地、隔离、一次性、非持久化、不可复用为 managed target 的 PostgreSQL scratch 中的 migration mechanism dry-run/negative tests。」
- owner_confirmation_recorded_at: `2026-12-16T03:30:37.486157Z`
- side_effect_class: `filesystem-scratch + database-scratch`
- expires_at_or_condition: `end of this MIG-DRYRUN execution or first failure/no-go, whichever occurs first; non-transferable`

## 2. Input identity

- repository_commit: `cb389bcf5e65ef74667bd8ee8599f8f584d60d60`
- activation_exact_input_digest: `6d30101d8e22f6f778e7c3a86792c229aaa04e5bdab5ee2814efaa1d735fc9e8`
- pre_decision_input_bundle_digest: `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`
- decision_bundle_digest: `d07ec0b306b615dade0a8aa83e623907ab193eccc92859c41223ef81a35f3ec8`
- path_matrix_digest: `74b4509146967d1de39c62435a5bc2d4974eef1a49b34f0bba036012ee0117f3`
- scope_matrix_digest: `a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460`
- harness_sha256: `e29395cf416a4f227c18e12899fc91aba6e0c2f6904fb8d1d43f15575e53cf1e`
- fixture_manifest_sha256: `b12399041f5cf8bdd0d0e22b8e0a3c11bb3d244722ccf1780c1065edd1911e46`

## 3. Result

- overall_conclusion: **failed**
- mechanism evidence class: `migration mechanism dry-run/negative tests only`
- foundation-v2 prerequisite evidence: **no** for the exact tested input only
- migration implementation authorization: **none**
- target apply authorization: **none**
- gate credit: **none**

## 4. Counts

| count | value |
|---|---:|
| positive cases passed | 0 / 0 |
| negative cases passed | 0 / 0 |
| disposable clusters created | 1 |
| disposable clusters destroyed | 1 |
| unexpected durable partial writes in negative operations | 0 |
| input file digest mismatches after run | 0 |

## 5. Per-case results

| case | type | expected refusal | actual refusal | result | failure class |
|---|---|---|---|---|---|


Negative-case pass means the orchestrator refused with the exact expected fail-closed reason and no unintended durable partial write was observed. Tool startup failure, connection failure, or unrelated errors were not counted as negative-test passes.

## 6. Scratch lifecycle and isolation

- exact scratch root class: subscope-owned disposable scratch only; no reuse as a managed target.
- scratch PostgreSQL lifecycle: clusters created, started, connected only through scratch-local Unix sockets with TCP listening disabled, stopped, and destroyed; aggregate cleanup proof: `True`.
- scratch root final disposition: `preserved_after_failure`.
- no external network, real provider, managed/persistent/manual/production target, business data, reference-SQL-as-migration execution, version 6/7 apply, central-catalog fixture registration, or executable schema/migration implementation was used.
- child processes used a scrubbed environment with provider keys, secrets, authentication tokens, and PG* connection variables removed.

## 7. Evidence identity and permissions

- raw evidence SHA256: `f68eddb93eda12cbe766f82d644352253f427fc386bda0f37d02af3aaf43017d`
- raw evidence mode: `0600`
- public report mode: `0644`
- raw evidence is retained only in the private scratch report root. This public report contains only status, counts, digests, tool/input identity, and failure classes; it contains no DSN, host, port, password, secret, artifact bytes, business rows, or private scratch paths.

## 8. Boundary

This result is not migration implementation authorization, not target apply authorization, not managed-target evidence, not algorithm freeze, not baseline signoff, and not gate credit. If final foundation-v2 candidate inputs, mechanisms, profile, harness, fixtures, or execution scope change, corresponding final-candidate verification is still required.
