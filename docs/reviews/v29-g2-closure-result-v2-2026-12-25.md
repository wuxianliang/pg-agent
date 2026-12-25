# V29 G2 closure result v2 (2026-12-25)

Status: **G2-Core closed under the reviewed Core-v2 scope; integrated G2 incomplete.** This is M9 evidence for implementation bytes at committed implementation HEAD `c00581a3ac85077cd737e399dda4d7d023f59dfe` (fresh post-commit run). The final documentation commit is not represented as a new execution. Raw evidence remains private under `v29/.scratch/g2-cross-coverage-v2/`; this report contains only public-safe statuses, counts, and digests.

## Immutable boundaries

- Normative matrix row-set digest: `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487` (22 rows: 9 Core, 6 parks, 7 non-claims). No marked matrix row was edited.
- Base acceptance remains the original eight-gate `2/2/11/7` observation with verdict `incomplete`; v2 does not register a ninth base gate.
- Scope v2 preserves v1 claims/conditions/evidence. Only `port_protocols.driver_port` is explicitly replaced by four reviewed Core-v2 Driver subclaims. The original full production Driver criterion remains preserved in v1 and is not declared complete; production V25 handoff remains a separate G3/G4-owned obligation.
- M8 is explicitly deferred. Its uncommitted red files were not executed, source-bound, staged, or committed. The two successor parks retain scoped barrier evidence but remain `partial`; four parks remain `not_run` and stay in the integrated denominator.
- `uv.lock` is unchanged. No M8 file is in the commit.

## Final re-pinned committed-HEAD observation

| item | actual value |
|---|---|
| CLI | `.venv/bin/python -m v29.g2_cross_coverage_v2` (no arguments) |
| exit | `0` (`pass` means successful derivation/publication, not integrated closure) |
| cross-coverage run ID | `5769843d-db20-49fa-a42f-5bcc3cdcf952` |
| source HEAD | `c00581a3ac85077cd737e399dda4d7d023f59dfe` |
| HEAD tree digest | `a998e81a2efcdef851c0ee9789ff2c736c88cda13bc5f94b16e4866c44713c14` |
| tracked source digest | `e82d179a1b9a0e466ffadc7a4733362b942ca5d55d8b61fa6549e36d7ff8bd6b` |
| working tracked drift | `[]` |
| implementation SHA-256 | `1845ab60bee39a7ca02f95911cc583da8e313b01f13fcb48e443d231202a7aed` |
| reviewed binding-set digest | `819a94f1b3b91c40209aacb3db4bbfb2cd08c35c364f2c138f2ceed947f09f03` (265 dependency records) |
| candidate source digest | `80464a230f01c86dca641242f797013ead8442872c9438785f4dc859892018b2` |
| scope v2 digest | `b360070a05ffe93a3e736ac6eace6f5a4d6f60f876f9ac2f1685e6676a0e0e4b` |
| source-bindings v2 digest | `a308fda92bd36e76d0d3a938cfe5fbfdd520a61da3b51e78bda760a911302791` |
| private document bytes / SHA-256 | `1166522` / `07433cf3898314a8ca984c2eb1b70e9cfc4840706292fc385220830a423f29a8` |
| private document mode | `0600`; private directory `0700`; ignored; no-clobber publication and reread passed |
| cross-coverage document digest | `439a65eefa5f8c244f5a39020b3b29a6f2cc3b5e184078cbd6bc775d3e5cb3f1` |

Public terminal:

```text
g2_cross_coverage_v2=pass run_id=5769843d-db20-49fa-a42f-5bcc3cdcf952 base=2/2/11/7 assessed=9/2/4/7 core_verdict=closed integrated_verdict=incomplete document_digest=439a65eefa5f8c244f5a39020b3b29a6f2cc3b5e184078cbd6bc775d3e5cb3f1
```

## Base pair

| item | actual value |
|---|---|
| base run ID | `58d20303-6d86-48a0-9c7a-f70735b6b6b1` |
| receipt digest | `8defc1b5d0ced6d5d3de5873fe1428db30b3b97017397a10a00f04909961b430` |
| coverage digest | `8e971ca492df5531e1043043fa20290d3772cba473b4adb3a10dd048a0f7320d` |
| gates / cases / verdict | `8` / `2585` / `incomplete` |
| row partition | `2 pass / 2 partial / 11 not_run / 7 not_applicable` |

The pair was newly created by this invocation, validated against the invocation UTC window and exact command, checked for bytes/mode/back-links, and re-read unchanged after every supplemental gate. Static expectations were source-derived; the sole live function/ACL inventory came from this accept observation.

## Supplemental observations

Counts below are the actual terminal counts. M2 boundary is static (`live_cases=0`); settlement projection is local GC-08 evidence, not provider or G3 closeout evidence. M2 Driver's `PASS` grammar is classified separately from `[passed]` gates.

| gate | mode / profile | cases | terminal digest | lane digest |
|---|---|---:|---|---|
| role audit | live / g2 | 4565 | `a040d9a3092f06e1636d566cdd14d655ab402c7a71f1398dc15ef8dfa9b0d2f7` | `bbd3b7d254296537427623fb0742c2b96f273d304892fbec71ec0b4d47c855bd` |
| slots | live / g3 | 277 | `4809f7ee3176a489895e1d4380734ab73f9775af7bcccdae8ef4b12457527874` | `404d969e629d721ab55c4cbdaf99c527f7e8e2a92ef448ea80a9c17b037263d5` |
| terminal barrier | live / g4 | 43 | `ac0665540348550ffcd53c01ebb75532477ce95705e792d2b638a27dbf3df2f1` | `b9e63e33845983c24fa68eb1fa0d3270f4286100b8f88931fa136c631cccd5f6` |
| M2 boundary | static / g2 | 445 | `1bcc2a81c2ea656f1d211e32332b4303cf39b52a63bed30013fb674302993357` | `c824a8b04d8240175fd392c93f84db5d4d0834458c54680c722ee22510ebafe5` |
| M2 Command | live / g2 | 610 (266 live) | `ab8e17ae14f1cf64b0600e3273ea2546714a70c7f04c635c17ab3fafcb20bbc4` | `844b46493ad52007fe5dd1e30883b5bee5a7d999fa2a694b1d642dfc36a5f41b` |
| M2 Query | live / g2+g4 | 61 live | `59a534d2323623ee8336468e01902b0c08983c16043c7b07220234e03c0db868` | `2cdf3b99ed5b3776cc66e863ecbebd028b06d54311889a8ca1b1353531b8363e` |
| M2 Session | live / g4 | 287 (57 live) | `5fb754f3f9a8e691dab4f86ef9d41419813bbbb7a4bf3ea1b951f4e414ed727b` | `ae9236ced8a80814d9abea8d875750ed1627893a759468d1cec0a36548bc4256` |
| M2 Driver | live / g4v2+g4 | 74 live | `90e2e739162387f5c59a6942ae6d45c366e874f89632461ba3eb43a55a799a74` | `89cb3bcc30568a297aea6ed4097ee9fd9e645ad4273d59f8eae6d77ecb7e30dc` |
| M3 scanner | live / g2 | 97 live | `172f9d8098a44a68e317ef19a936ace81a111d229c4b5122047c70dc54aa1948` | `5774cc5ae7855cf9c206a2b5016a701767ac9fe76a49100b86aaf57df43bc13c` |
| M3 driver | live / g2 | 77 live | `38d41153445de9f24d33641b15f3573e3403bfcd8a04cb2475ffea4a0dbc4e7f` | `e8ea92c6bb400a507c5eadbc1dd97f1aecd600ebd1e2a51af5669369d8d9fe46` |
| M3 recovery | live / g2 | 293 live | `28f0cfab2dafd1d019bd9a5e3fb66b3404972663b967464ac13701aced98b28a` | `e8ea92c6bb400a507c5eadbc1dd97f1aecd600ebd1e2a51af5669369d8d9fe46` |
| GC-08 projection | local / gc08 | 130 | `953a8782a54bc1416451d2ac91252af12f6b9c13526ae130af57a5e1f387eb51` | `541a559ccbf8280c7d14541665911abc872f9fae1fa24259f46479d8caf1d548` |
| M4 Driver Core v2 | live / g4v2 | 133 live | `6dd5eedb32a8f174e22d59ab15f35cde18bd251983789c2a1f696fd2c16d9ee5` | `0491ddc716f664e55d16f6d9ec51c62ba844eefc521d996bc6bbb34c4943b04f` |
| M5 upgrade | live / g2 | 145 live | `f39b4063b20a17d88a5ae71a9b143862c614b0e1f372e75bad13f2738734027b` | `2cc59ee4fce4660c6c229d536a81a6ad27f8c7d6e17355e12b7e070887240563` |
| M6 lifecycle/recovery | live / g2 | 43785 live | `ca5b14d06dd0ab57985e18a9a9dae1f0b98e6f4507bad6e691ff9d23459024f6` | `7368a81db8275a77243e45c28aee5e38298072cf60b1242588590e3994f5759a` |
| M7 core matrices | live / g2 | 4976 live | `ca3421944e0f3b177993ad207ba579fc31fbf530c881fde2ff2892129ae3ce9e` | `b92d641a9ac5f608d8f3e348b4384d744fe9496fac84a8665327dab9290c76a3` |

M4 binds four typed lanes; M5 binds U01–U18 (static and live phases each independently checked); M6 binds exactly 20 event + 27 debt lanes; M7 binds exactly 87 command + 12 coeffect + 3630 bypass cells = 3729 lanes. The M7 vector manifest is source-pinned; its counts are not learned from stdout.

## Verdicts and remaining blockers

- **Core: `closed`, 9/9 required rows.** Every required claim has all of its pinned lanes; every formerly residual Core condition is satisfied by its scoped gate evidence.
- **Integrated: `incomplete`.** Assessed partition is `9 pass / 2 partial / 4 not_run / 7 not_applicable`.
- `G2-PARK-SUCCESSOR-READY`: `partial`; open conditions `park_successor_ready.rc_debt_kind_state_matrix`, `park_successor_ready.rc_debt_barrier_lock_order`.
- `G2-PARK-SUCCESSOR-CREATION`: `partial`; open conditions `park_successor_creation.rc_dual_steer_matrix`, `park_successor_creation.rc_concurrent_steer_matrix`.
- `G2-PARK-DELIVERY-COMPLETION`: `not_run`; delivery declaration/completion authority absent.
- `G2-PARK-DEBT-MATRIX`: `not_run`; cleanup/compensation/settlement/delivery production writers absent.
- `G2-PARK-EXTERNAL-INVERSE`: `not_run`; trusted attempt-receipt identity and external-IO boundary absent.
- `G2-PARK-FRESH-INSTALL`: `not_run`; controlled fresh-execution admission or a versioned prohibition/refusal matrix absent.

M8's first live probe found that production `g4_barrier_blocking_debts` omitted the `delivery` kind, allowing an open delivery debt to publish ready. Repair requires a successor migration/pin and unknown-version probe maintenance; frozen step 9 was not modified. A second steer/barrier revalidation risk remains unproven because fail-fast prevented reaching it. Neither park is upgraded by this report.

## Verification and scope limits

- v2 pure contract/negative matrix: `[passed] ... cases=73; case_ids=62; negative_matrix=pass`.
- Full v2 live runner at the final re-pinned committed HEAD: exit `0`, actual terminal above. This run includes the final README bytes in the reviewed source binding set and is the authoritative final evidence. No pinned source byte was changed after this run; this report and other non-pinned review appendices were updated afterward.
- Full G3 protective regression: `g3_regression=pass through=G3-S8 gates=26 cases=1318`; `g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true`; `g3_aggregate=pass commands=19`, including static/live agent-loop and terminal-barrier entries.
- Protective pure gates: G2 evidence `405`, accept `60`, v1 cross-coverage `344`, registry `48`, port rewriter `11`; composer `175` functions, schema `ede25cddc96d91ce087866eb85fdf76ff5dea2be592945c1141b9d42e27b8fd8`, step `19fdd975601b20347d8e703e6cce4f65c61da4ea333c8f3cc71b8932743e4283`.
- Source stability is a byte/mode pin, not supply-chain attestation. No real provider/network IO was used. Raw logs, prompts, connection data, and credentials are not published.
