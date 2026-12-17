# V29 G2 Deviation Ledger

Status: **open**. G2 is not closed. This ledger starts with the deviations introduced or touched by G2 Stage 0 (registry unfreeze, 2026-12-18) and is expected to grow during the G2 gate.

Severity: **A** = blocks the G2 gate closing; **B** = blocks a specific later gate; **C** = accepted for the current stage and must be revisited.

## 1. Stage 0 deviations

| id | sev | deviation | why accepted now | closing condition |
|---|---|---|---|---|
| D-G2-01 | C | The version 7 step `0007_cordis_kernel` creates no catalog objects; it is a single `COMMENT ON SCHEMA v29_cordis` marker. | It proves the sparse registry end to end (ledger row, dependency edge, profile views, live apply, replay, cleanup) while leaving every G1 exact-inventory, function-surface, ACL, `search_path` and stub validator valid for the `1..5` prefix with **no exemption**. Real DDL without a reviewed method set would pre-empt G2 Stage 1. | Stage 1 contract note reviewed (EGM Stage 5–6); `schema_v2.sql` replaced with real additive DDL; `_validate_g2_additions` extended to assert the new objects; `v29-g2-conformance-matrix.md` §4 rows covered. |
| D-G2-02 | A | `accept --profile g2` emits **no receipt/coverage artifact**. | The G1 receipt (`v29-g1-receipt-v2/v3`) and coverage (`v29-g1-coverage-v2/v3`) validators are version- and partition-specific: `48` vectors, `5/8/35` partition, exactly five migration steps, `server_version_num == 180004`, `applied_versions == [1..5]`. Silently parameterizing them would weaken signed G1 evidence. A G2 receipt schema is a distinct contract with its own schema id, domain-separation prefix and validator. | A G2 receipt/coverage schema plus validators land with their own negative matrix; then `accept --profile g2` writes and validates them. |
| D-G2-03 | C | `_validate_g2_additions` asserts only ledger shape, reserved-hole absence, version-7 name/digest and dependency marking. It does not build a G2 object inventory. | There are no G2 objects yet to inventory (D-G2-01). The G1 inventory validator is deliberately **not** extended, so it cannot silently accept missing G2 objects. | Same change as D-G2-01. |
| D-G2-04 | C | **Write-boundary amendment.** Stage 0 modified `v29/migrations.py` and `v29/tests/test_contracts.py`, which `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §13.4 lists as G1-owned (G2's allowed `Modify` column was only `v29/cordis/migrations.py` and `v29/README.md`). | §13.4 combined with F1–F16 deadlocked the ladder: G2 required edits that G2 was not permitted to make. Stage 0 replaces the stage-permission model with module ownership plus the rule "the G1 profile stays byte-identical and green; later gates add new profiles". This is the unfreeze decision recorded in `docs/plans/v29-development-strategy-2026-12-18.md` §3.3. | §13.4 rewritten as a module-ownership table in the architecture document; until then this deviation is the record of authority for the touched files. |
| D-G2-05 | C | `_check_static()` now loads `profile="g1"` explicitly instead of the default `"current"` registry; the default registry now includes version 7. | The §8.1 static preflight is a G1 artifact and must not change shape when a later gate registers SQL. Before Stage 0 the two profiles happened to coincide, which is exactly the coupling that blocked G2. The G1 preflight output is unchanged: `executable_equivalence=pass steps=5 entries=682`, `policy=pass stubs=34`, byte-identical to the pre-change run. | Permanent. No further action; recorded so the behavioural equivalence is explicit. |
| D-G2-06 | C | G1 assertions in `v29/tests/test_contracts.py` that inspected the **default** registry now inspect the `g1` **profile** view (three call sites). | The intent of those assertions is "the signed G1 baseline is exactly `1..5`", not "no later gate may ever register SQL". Retargeting preserves the intent and the exact expected values (`(1,2,3,4,5)`, `G1_EXECUTABLE_SHA256_BY_VERSION`, five application-order entries). | Permanent. |
| D-G2-07 | C | `v29/environment_policy.py` (already present, previously untracked) is committed together with this milestone. | `v29/migrations.py` already imported it at the time of this milestone; leaving it untracked would make the committed tree unimportable. The module is a fail-closed child-process environment scrubber with no secrets and no I/O beyond `os.environ`. | Permanent. |

| D-G2-08 | A | **G2 合同未冻结。** `docs/designs/v29-cordis-command-contract.md` rev 5 经 EGM Stage 7 四轮评审（round 3–6），blocker 数 28 → 36 → 21 → 15；`egm-structural` 在 round 6 判 `approved`，`egm-comprehension` 剩 5 条、`egm-design` 剩 10 条。 | 合同是 G2 实现的正确入口，四轮已把"不可达路径 / 无合法 disposition / 游标方向 / 锁序 / DDL 落地"这些会导致返工的结构问题清掉；剩余项集中在 `linked→settled` 写者、pin 交错顺序、`not_sent` 证据载体、query 物理入口。继续等下一轮会让 G2 没有代码。 | 冻结条件：`egm-design` 与 `egm-comprehension` 均不再报 blocker，或用户明确接受剩余 blocker 为已知风险。在此之前 `v29/cordis/schema_v2.sql` 只允许保留 Stage-0 的 `COMMENT ON SCHEMA` 脚手架，不得落真实 DDL。 |
| D-G2-09 | C | 合同的 method 数为 28，但 `debt_resolve` 是既有 stub 的替换，因此 version 7 delta 是"27 个新函数 + 2 个替换"，target 函数总数 61。 | 用 method 个数推算函数个数会造成 catalog 断言差一。 | Permanent。 |

## 2. Not deviations, but not evidence either

- `v29/.scratch/s1-stage0-2026-12-18/aggregate.log` is private runtime output. It is referenced by the matrix as provenance and is intentionally untracked.
- The Stage-0 gate test reuses the public `accept --profile g2` orchestrator entry rather than introducing a second runner.
- The `pgembed` relocatable PostgreSQL tree (`/Users/wxl/Projects/pgembed/src/pgembed/pginstall`, PostgreSQL 18.4) is the scratch runtime source. It is a local checkout outside this repository; the path is a code constant (`PGINSTALL_SOURCE`) and is not a committed artifact.

## 3. Inherited deviations

| id | status | note |
|---|---|---|
| D1 | open | G0 freeze not signed. Per `docs/plans/v29-personal-governance-reset-2026-12-16.md` the freeze/sign-off ceremony is no longer an execution gate; the freeze index remains the technical consistency reference. |
| D2, D4–D10 | open | Carried from `docs/reviews/v29-g0-deviation-ledger.md`. D4 (V25 per-file vendoring digest) blocks the G3 `vendor` decisions; D6 (JS/TS toolchain) blocks G6; D8 (platform/UID/trusted root) blocks the G3 process profile. |
| F4, F5, F9–F16 | open | Carried from `docs/plans/v29-g2-foundation-adaptation-2026-12-13.md` §4. F4/F7 (live catalog and receipt describing exactly five steps) are partially addressed for the registry but still bind `_validate_live_catalog`'s inventory to `1..5`; F9 binds the G1 vector runner to `[1..5]` and 34 pinned functions; F15 is amended by D-G2-04. |
