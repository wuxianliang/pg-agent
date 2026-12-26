# v25 M1 C1 provider/history/pricing closeout review（2026-11-28 封闭文件名）

## 1. Result

**C1 PASS；M1 INCOMPLETE。** 唯一 candidate acceptance receipt 是 `prompt-exports/c1-candidate-l2-20261129-formal01/c1_receipt.json`：

- receipt bytes SHA-256：`286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`
- top-level：`format=v25-c1-receipt`、`outcome=pass`、`acceptance=true`、`phase=l2`、`seeds=[0,25]`
- duration：191.930849s（≤1800s）
- evidence final：10,314,995 logical bytes / 10,891,776 allocated bytes；peak bound 445,418,862 bytes（均 ≤512MiB）
- candidate build profile SHA-256：`1f754846ff6245ecad84eb31475e3ee8b607b619cf1d276709c340a21633447e`
- candidate identity manifest SHA-256：`72378f5a7082bcfa9b7c090c9d1a3bf7fc799f61d21fcf03016dec9f61e7857b`
- scenario binding：`unbound:test_contracts.py`；gap：`GAP-SCENARIO-TARGET`

candidate/WIP chain：BASE `6efa7e83dfe2c3fed3bc7ab8e1c10cd48b00218c` → WIP1 `5616f358624ffbad8f689cd7558d0b93f1453ecd` → WIP2/candidate head `8779c67b655c925a7943b939451bcaeb953cbf37` → 符号化 closeout。closeout commit SHA 不回写本文件；receipt source-control 绑定的是 WIP2 candidate head，不是 closeout commit。

## 2. Candidate coverage reconciled from receipt bytes

- frozen corpus：55/55 pass
- controls：225/225 executed，TZif skips 0
- B0：4/4 anchor case IDs、2/2 chains、3 unique digests
- seed 0：282/282 rows，input SHA-256 `c248a04a0edfce56a6124bdceab484204e4be9bd5d04bdf4720f03a085a23c1f`，output SHA-256 `e455ab1a7aaad40a381fa4f0dca34ae5749ee6c3c42084ddfdea32fa0b273750`
- seed 25：282/282 rows，input SHA-256 `18e3bef46f5d659f64d37f3c3e762ebc127a970edcedbba4684f4b419d2d688f`，output SHA-256 `914a146fca4707e5b98cae272ec0ff1295f229f6cb20fa65d1f5a04e2a13262d`
- seed-order invariance：per-case output hash maps equal
- family counts in both seeds：PROVIDER-BUILD 49、PROVIDER-INTERPRET 57、HISTORY-NEXT 8、PRICING 126、SECRET-BOUNDARIES 10、FAKE-FULL-CHAIN 2、FAKE-FULL-CHAIN-DEADLINE 22、FAKE-FULL-CHAIN-LIFECYCLE 8
- identity：four snapshots (`before_seed0`,`after_seed0`,`before_seed25`,`after_seed25`) all SHA-256 `9a64b4465495d6e41d44eb12425bba8201e836e1784f1b35ac84a4b37b3dc3ba`
- source control：R1–R9 all true; WIP1 exactly 26 paths, WIP2 exactly 2 paths, both single-parent and in authorized order
- lifecycle：8 controlled `fake_lifecycle` cases execute real FakeTransport child processes through `send_with_clock`; typed equality true. Cases cover baseline/delayed completion, no completion hang, EOF without output, EOF partial output, foreign ticket/epoch, and join-timeout residual pipe
- harness negatives：9/9 rejected (`flip_request_byte`, `negzero_to_zero`, `leak_secret`, `drop_case`, `extra_case`, `join_fact_swap`, `ledger_join_fact_swap`, `lifecycle_debt_flip`, `unknown_as_failure`)
- supporting lib tests：99 passed / 0 failed / 3 ignored; these are supporting evidence only, not a substitute for lifecycle rows
- target closure：gate-fake driver selected; no ureq/rustls/webpki in gate-fake dependency closure or driver symbols; live-http probe selected only under live-http
- secret/evidence controls：provider/PG keys absent, sentinel positive controls detected in controlled artifacts, no sentinel in final evidence scan, modes validated, O_EXCL duplicate-write controls pass

Nested `controls.acceptance=false` is a phase-local non-acceptance marker for the controls object. The sole candidate acceptance signal is the top-level receipt `acceptance=true`; nested controls prerequisites are `validated_for_candidate` and candidate blocking gaps are empty.

## 3. Identity/cache adjudication record

The plan explicitly fixes direct use of the approved `CARGO_HOME` and offline locked builds. The final gate therefore treats actual crate/content identity as semantic cache identity and treats exactly `.global-cache`, `.package-cache`, and `.package-cache-mutate` as mutable Cargo metadata. This is not a semantic weakening: all 125 locked `.crate` members and every other regular cache file contribute path/mode/size/SHA-256 to semantic identity. Candidate prepare observed semantic cache identity before=after=`e49d9e72f76eb0302c33bf664fff3c9f60a9e5fc509e0208a5300a89daa6c97b`; mutable metadata drift was explicitly true and recorded. I judge this within the owner-approved plan shape because direct `CARGO_HOME` use is explicit in the frozen plan; it is documented here rather than silently assumed.

## 4. Closeout regression

Final regression evidence: `prompt-exports/c1-closeout-regression-20261129-02/full-scratch3/regression.json`, SHA-256 `ad3502e5eebcc46086efc8dc6980a97e6303faf48a43af3443c5b3b02e6f4a73`.

- command shape：offline locked full workspace test with pinned Rust 1.96.0 and approved cache
- result：135 passed / 0 failed / 24 ignored across 18 sections，160.33s
- frozen A2 request SHA-256：`c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e`
- regenerated A2 response：159,603,235 bytes, SHA-256 `9dc30a85817e1894e04826ec2ea2f9abfd2604efd14f3c2a04de9d3ede69df6b`, hashed then deleted
- Cargo.lock before/after/current：`4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f`
- runner shim：A4 replay excluded as in B3 owner-ruled regression; `c1_contract_driver` is skipped only in bare cargo context because it is `harness=false` and requires owned input/output. Its authoritative execution is the candidate L2 driver run, 282 rows per seed for seeds 0 and 25

Harness setup history preserved honestly: one cargo invocation from the repository cwd inherited an unrelated ancestor rsproxy config and did not compile; one full-regression attempt omitted `--manifest-path`; one broad multi-target run reached the A2 driver without its owned request environment; one full run failed only because archived B3 S4 evidence had not been restored. After restoring the archive's `evidence/` subtree, the fresh final run passed. These are harness setup attempts, not product failures.

## 5. B2/B3 protected bytes and identity blobs

Review evidence: `prompt-exports/c1-closeout-regression-20261129-02/b2-b3-byte-review.json`, SHA-256 `bf4dc8281792831edea2b200b377fb190fdfe1c757e4e3503ea5adc6e6030916`, `pass=true`.

- B2 archived L2 receipt SHA-256 `f31ca3be959dd47562e0150a0c7b729079f9978804215b761ae50c9a1765635a`, `b2_acceptance=true`
- B2 archived lifecycle receipt SHA-256 `903ad27d7896b0bb0b7f87f19c6dc79e650d31d9a75340c611a6c4810ab091dc`
- B3 local acceptance receipt SHA-256 `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`, `b3_acceptance=true`
- B1/B2/B3 identity manifests, B2/B3 gates/profiles, and `v25/rust/Cargo.lock` match their pinned/current expected SHA-256 values and HEAD blob bytes

No full historical B1/B2/B3 L2 was rerun, consistent with the C1 plan's owner-ruled regression boundary; this review is byte/blob/protected-input verification plus the current-tree full workspace regression above.

## 6. Boundaries handed forward

- C1 PASS does **not** close M1 and does not authorize omission of C2–C5/G work
- no real provider, real network, PostgreSQL/PG18, or live reader runtime acceptance is claimed
- live-http remains compile/configuration/target-selection evidence only
- synthetic controls are `reference_only` two-party comparisons, not frozen-oracle three-party acceptance
- scenario target remains `GAP-SCENARIO-TARGET`; no `test_contracts.py` shim exists
- TZif carrier is owner-approved host-derived archived 2026f Asia/Shanghai bytes, not a PyPI wheel
- push remains unauthorized; SQL_LOAD_ORDER=N/A because C1 adds no SQL

## 7. Closeout file set

This closeout commit may touch exactly:

- `v25/README.md`
- `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md`
- `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`
- `docs/reviews/v25-m1-c1-closeout-review-2026-11-28.md`

No candidate payload file, plan appendix, gate, reference, control fixture, manifest, or profile is modified after candidate receipt generation.
