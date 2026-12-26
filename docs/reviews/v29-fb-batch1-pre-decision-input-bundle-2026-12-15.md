---
id: v29-fb-batch1-pre-decision-input-bundle
type: input-bundle-manifest
status: superseded_historical_note
date: 2026-12-15
measured_at: 2026-12-15T20:00:08+08:00
---

> **SUPERSEDED / NOT AN AUTHORIZATION GATE (2026-12-16):** This file is a historical working note only. Do not use it to require umbrella authorization, action-specific activation, immediate owner confirmation, exact path authorization, authorization digests, or owner signoff. See `docs/plans/v29-personal-governance-reset-2026-12-16.md` and `AGENTS.md`. Direct user instructions in the current conversation are sufficient for ordinary local experimental work.

# V29 FB batch-1 pre-decision input bundle manifest（prepared, not executed）

状态：**prepared / not_executed**。本文件只是 pre-decision input bundle manifest；它不表示 target audit、spike、migration、test 或 verification 已执行，不表示第二批 OD-FB-03/04/05/06 已获证据支持，也不表示任何 gate pass。

## 1. 实测方法与类别边界

- 所有 `sha256` 均在本机按当前字节实测；`git-object:` 行按 `git show <commit>:<path>` 的对象字节实测。未把文档中二手 digest 当作实测值。
- decision record pre-fill digest 已核验为 `4313bd74d0fb673f9afe288e21467f6e476e425787205ec33dc9f81694038deb`；该行固定的是修改前 pre-fill 文本。**Permanent known limitation：填写后该 pre-fill exact bytes 永久不能从当前路径回放，本 manifest 只能把该 digest 作为历史 hash-only input，不得把它当作可读输入或伪装成仍可重建的 pre-decision artifact。** activation 时读取的是 §6 列出的 current post-decision artifact set exact digests。
- `historical_signed_bytes`：历史签认或签认引用的 exact bytes/evidence；其中 current companion 已演进的文件另以 `git-object:` 行标识历史字节。
- `current_worktree_bytes`：当前工作树/私有 evidence 中存在的 G1-R candidate、companion 或评审字节；不表示 owner signoff。
- `oracle_adjudication`：Oracle/AI 审查 export；不是 human owner signoff，不产生实施权限。
- `upstream/provenance`：设计、并行草案和调查 provenance；其中 rollup 明确不是独立可核验的九条 operational requirements 来源。
- `reviewed_draft_text`：待 owner 确认的 decision record pre-fill 文本。

## 2. Canonical bundle digest 规则

canonical line 格式（UTF-8，无额外空白）：

```text
<path-or-artifact-key>|<sha256>|<commit-or-version>|<evidence-class>|<role>
```

digest 输入为第一行 `v29-fb-batch1-pre-decision-input-bundle-v1` 加按 `(path, role)` 排序的全部 canonical lines，每行以 LF 结尾。**bundle digest 只覆盖清单行，不包含本 manifest 文件自身，不包含本节后文，也不包含 detached digest artifact。** digest 值由 detached digest artifact 承载，并可被 verification/decision records 引用；本 manifest 自身不嵌入该值，避免 manifest 自引用或伪装成 decision output。

## 3. Exact input rows

| path / artifact key | sha256 | commit-or-version | evidence class | role |
|---|---|---|---|---|
| `docs/designs/v29-authority-matrix.md` | `cddc0a19cae86710251ce0515656f3c81ae89cff47482ac13132ed898ef4a48b` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_contract_authority_matrix;upstream_design` |
| `docs/designs/v29-exec-seam-v1.md` | `4080541eb9d8e27ca522070d54c08f8dc1290bd797ac603fe2e41251161638e6` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_contract_exec_seam` |
| `docs/designs/v29-g0/sql/0001_cordis_base.sql` | `b27175ed665dbfc5fd54ca1c37c69d1cdb50b2cbe16c8333acdd694825f799ea` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_sql_0001` |
| `docs/designs/v29-g0/sql/0002_cordis_lifecycle.sql` | `b7f11f7fc4f0b801cb638b824526cb13530b717643ce172a0ead2d552e93bb7d` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_sql_0002` |
| `docs/designs/v29-g0/sql/0003_exec_base.sql` | `e2856474f9f6414e9f51c955d52bea3c30255873e6e3df152f7b646cdd67fad4` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_sql_0003` |
| `docs/designs/v29-g0/sql/0004_exec_runtime.sql` | `84a98d9c2bf930a8127771dc43f898a626f7d6bf1ee28d688e4fd906559b53ab` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_sql_0004` |
| `docs/designs/v29-g0/sql/0005_runtime_projection.sql` | `5c7a05af039f45b7479682665143e050a2b11d9dd6e9697ecb85aaf5d3ed241c` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_sql_0005` |
| `docs/designs/v29-g0/sql/0006_wasm.sql` | `62af1d80fe3464459152d519d1154452ae43b7c7930d61a29f6b9cd42196ea7f` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_sql_0006;decision_subject_copy_on_write_default` |
| `docs/designs/v29-g0/sql/README.md` | `54c87c0a5b747ce1f72451bdeb48a0d1bd2439b80eccefd3dd4f47f2d36d161b` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_sql_readme` |
| `docs/designs/v29-g0/sql/security_definer_api.sql` | `15a7e866adeabee47595857053d2f97854ad8cd22d3143aa6effcf788f99924b` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_security_definer_api_sql` |
| `docs/designs/v29-g0/validate_g0_artifacts.py` | `ad9210011415d7ab76b59cb12b2f4fc962ece08acdd64a1fa26e48b7030556ce` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_validator_companion_bytes` |
| `docs/designs/v29-g0/validation-summary.json` | `cc7c21adc3c668b34e4a03a2321ea733d398171240ed113e8a8eb50d0ad8c7c6` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_validation_summary_signoff_bound` |
| `docs/designs/v29-g0/vectors/README.md` | `60ffad6f5d07f788f4b483de91dc5a8288c142cbeb28771652e0e4409137d0cd` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_readme` |
| `docs/designs/v29-g0/vectors/am.json` | `7bbc5a938f5ddd4d09025a0180ecc6bc6f8ca98e3191444eb9d13a6f6c2da98c` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_am` |
| `docs/designs/v29-g0/vectors/es.json` | `b7a1a5054dfedb5475c2e2ae11ca1a44325341ab6f732470b143ae63e2538cb9` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_es` |
| `docs/designs/v29-g0/vectors/manifest.json` | `667bf1781a00a9f93565e41228cc091c0ff1eb87f8d2ceca82d9ff0e0fdfc080` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_manifest` |
| `docs/designs/v29-g0/vectors/oa.json` | `4f4f250c0fcd2fa616ccecbca7f38cff40544274ffaddb44f52be619cc56561f` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_oa` |
| `docs/designs/v29-g0/vectors/rr.json` | `09161e63884845e44e77aa99fd3474186c80f8686bc232ee7ca62f654e4ba4f2` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_rr` |
| `docs/designs/v29-g0/vectors/schema/v29-g0-vector-file-v1.schema.json` | `df4018e4d6b2e19466167b84923295194b2c7b3327ebb9ff38adf8183210dded` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_file_schema` |
| `docs/designs/v29-g0/vectors/schema/v29-g0-vector-manifest-v1.schema.json` | `935284fa7105d0ca43aae5e7e4f69fab8e2a0018e2043a6635d443fe6def1634` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_manifest_schema` |
| `docs/designs/v29-g0/vectors/tm.json` | `7853a67e561461af4ac7bf5d6a7e381acaacdc4a60df18e547271746b002369e` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_vector_tm` |
| `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` | `4607a4417cdd91a46e42cfe74a14f65790673039a7ed7c18423fd05552c7aa4c` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `upstream/provenance` | `target_design_architecture` |
| `docs/designs/v29-obligation-api-v1.md` | `9421ad748bbba759dd75fa69a18db73f48ebe4b529efb5176c74a703c9f6dd83` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_contract_obligation_api` |
| `docs/designs/v29-retention-restore.md` | `ae0fb1def5e93bc7bf63527976c5354f73abc6996726f241137c0483495a51bb` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_contract_retention_restore` |
| `docs/designs/v29-threat-model.md` | `56f6bd9ff1b23ccc93f72b52f26cdc67be5e448322351333480863c83e10e228` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_contract_threat_model` |
| `docs/plans/v29-capability-policy-v1-draft-2026-12-15.md` | `b3107af14dffa88754c2ea6b26f7097e7ba6070814523c9e51b88a9157e05e27` | `worktree-untracked:draft-2026-12-15` | `upstream/provenance` | `parallel_draft_package_P5_boundary_input` |
| `docs/plans/v29-core-tightening-v1-g4-draft-2026-12-15.md` | `2bc3fdbf6423bd84a25b47b6e98291efb6f58d27966321cdee276cb73c72ff39` | `worktree-untracked:draft-2026-12-15` | `upstream/provenance` | `parallel_draft_package_P2_boundary_input` |
| `docs/plans/v29-core-tightening-v1-wasm-draft-2026-12-15.md` | `63ddaa5715d24c9b8de0ccdeb3a951204d3c0788152db458220dd2fda6502811` | `worktree-untracked:draft-2026-12-15` | `upstream/provenance` | `parallel_draft_package_P1_boundary_input` |
| `docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md` | `4313bd74d0fb673f9afe288e21467f6e476e425787205ec33dc9f81694038deb` | `worktree-untracked:v2-owner-ready-prefill-2026-12-15` | `reviewed_draft_text` | `decision_record_pre_fill` |
| `docs/plans/v29-g2-congenital-defect-audit-2026-12-13.md` | `126cafe24f4ae174aa06a4adf90b5d426d20c384254eb19eab809adcb6c07b3d` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `upstream/provenance` | `final_modification_review_audit_guide` |
| `docs/plans/v29-wasm-abi-spike-v1-draft-2026-12-15.md` | `c7c413bcf38e5335b55ef709ec21a69381af3a99e955295b671be665f8e98fc1` | `worktree-untracked:draft-2026-12-15` | `upstream/provenance` | `parallel_draft_package_P3_boundary_input` |
| `docs/plans/v29-wasm-admission-v1-draft-2026-12-15.md` | `356b1fc7288a8504a71752cce0b7a023779db9478b0a2a4b9af6c64f5433164b` | `worktree-untracked:draft-2026-12-15` | `upstream/provenance` | `parallel_draft_package_P4_boundary_input` |
| `docs/reviews/v29-g0-conformance.md` | `703609c264825c29607bdd3439cc6e32e8a296ee3dc026948f403a1a4e0d55c3` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_conformance_review` |
| `docs/reviews/v29-g0-deviation-ledger.md` | `2b8d3564fa6122be200df0aac2034324132cf37eb9f7783e1bc9ce53554ceabe` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_deviation_ledger` |
| `docs/reviews/v29-g0-reference-freeze.md` | `b17edca60c5e4abc25379e5145f549117aefdc4569c83d8e766417e9777b6cdc` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_index_signoff_bound` |
| `docs/reviews/v29-g0-signoff-package.md` | `91c201990467ed13dde06ef9f639229837d634642978eebbf96d7a858b8bbb48` | `signoff-commit:68157d292c44586f256fe5168ac478e9e103739d;current-digest-matches` | `historical_signed_bytes` | `g1_owner_signoff_record` |
| `docs/reviews/v29-g1-conformance-matrix.md` | `660269ee96424dd3eb04ab087710e0f3c3ea7fec16ce2621a61902b993e3c97d` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g1_signed_conformance_matrix` |
| `docs/reviews/v29-g1-conformance.md` | `7b2061cc7448780b4074121a831a1541daf0a25b941671a06c4f816f1f0a7c76` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g1_signed_conformance;nonfile_section10_source` |
| `docs/reviews/v29-g1-deviation-ledger.md` | `8c33efe8ade2fad906ced4aafa5feda0cbd150778ed8c0d63cc2bdd0e559033a` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g1_signed_deviation_ledger` |
| `docs/reviews/v29-g1-final-modification-review-2026-12-13.md` | `9db2eda37faf3643aff2566779b564d82e8a0f93fc5afd3cce9339b227c4679c` | `review-commit:f5ade9006ab3ea2c8b5c665bc3cc48e1aa33c5c4;current-digest-matches` | `current_worktree_bytes` | `g1_final_modification_review` |
| `docs/reviews/v29-g1-r-conformance-matrix.md` | `57ed8076cd011f8fe18515cd47aa7315d888198f4ecaad0f681a34c690bb3d1e` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_scope_matrix_candidate_review` |
| `docs/reviews/v29-g1-r-conformance.md` | `5c120d715c66d639b63eb226b6f91e989da02ed3f76a5e637398e5deda78e858` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_conformance_candidate_review` |
| `docs/reviews/v29-g1-r-deviation-ledger.md` | `0ad0fd618f67eeb9e40e75efc0e47d79715933c640f3468359d9f05d53d5dcd3` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_deviation_ledger_candidate_review` |
| `docs/reviews/v29-reference-asset-map.md` | `36299d128129b62699695f440b02f56978ac6343aa10afbe18562e63e979f023` | `signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5;current-digest-matches` | `historical_signed_bytes` | `g0_freeze_reference_asset_map` |
| `git-object:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5:v29/migrations.py` | `cebaea363d1ef2f8cdaa9f942a25522308f309b99fe62c04242832e35ebab4d7` | `git-object-at-signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5` | `historical_signed_bytes` | `historical_companion_bytes_git_object` |
| `git-object:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5:v29/tests/test_contracts.py` | `520b0e0274ec7e4e87e34d0d068c33b4bef1d9344759fad25cd7f223d3399012` | `git-object-at-signed-commit:0da92b06cc3829346d19d0d81b1d8bbf3fac3eb5` | `historical_signed_bytes` | `historical_companion_bytes_git_object` |
| `prompt-exports/oracle-review-2026-12-15-190513-new-chat-a4514a-cc86.md` | `4293b424de23361525a44a524ad0cdaf48a72e18746a001cd75915bb8dcdfa42` | `oracle-export:new-chat-A4514A` | `oracle_adjudication` | `technical_adjudication_not_human_signoff` |
| `prompt-exports/oracle-review-2026-12-15-192313-new-chat-b07f39-d44e.md` | `40cc40f7fb95550e784da66f22ac344d0ce3559b0c6c390575b62a60c1308644` | `oracle-export:new-chat-B07F39` | `oracle_adjudication` | `closing_review_not_final_approval_not_human_signoff` |
| `v29/.scratch/receipts/0d57853b-e7b2-4577-ae77-4b1fec992042-coverage.json` | `cbe2bb292331443351d27298a8c9c94b632f166c581d1bbdebbb9a59e21ba0f8` | `private-untracked-evidence:run-0d57853b-e7b2-4577-ae77-4b1fec992042` | `current_worktree_bytes` | `g1r_default_g1_profile_v2_private_coverage_bytes` |
| `v29/.scratch/receipts/0d57853b-e7b2-4577-ae77-4b1fec992042-receipt.json` | `bed4bfa40fba2581750ece8aefc62183a7c2af138424ab179c15161ef38b25a2` | `private-untracked-evidence:run-0d57853b-e7b2-4577-ae77-4b1fec992042` | `current_worktree_bytes` | `g1r_default_g1_profile_v2_private_receipt_bytes` |
| `v29/.scratch/receipts/7b4f1fa1-f423-478e-919f-9e6ba1f4735a-coverage.json` | `9d0f7ebe7129dac62370f6cce62daa5d519487cefd629ee1d4cb1d7d701d09c0` | `private-untracked-evidence:run-7b4f1fa1-f423-478e-919f-9e6ba1f4735a` | `current_worktree_bytes` | `g1r_profile_v3_private_coverage_bytes` |
| `v29/.scratch/receipts/7b4f1fa1-f423-478e-919f-9e6ba1f4735a-receipt.json` | `6c5b78b15c24c5bd566f4a7e4753e8a772fd7d13b95ce5de5daa1d10d25e5ee1` | `private-untracked-evidence:run-7b4f1fa1-f423-478e-919f-9e6ba1f4735a` | `current_worktree_bytes` | `g1r_profile_v3_private_receipt_bytes` |
| `v29/.scratch/receipts/fc6f655b-94d5-4af8-8e46-4c34313688e5-coverage.json` | `5971b4d84dba3e84cb5f786139e7fa6ce8bdb926aed416a2349f41662a8ce63e` | `private-untracked-evidence:run-fc6f655b-94d5-4af8-8e46-4c34313688e5` | `historical_signed_bytes` | `g1_final_private_coverage_bytes` |
| `v29/.scratch/receipts/fc6f655b-94d5-4af8-8e46-4c34313688e5-receipt.json` | `d98acfb98c025f3a485452880159b6a05bd81151541ab2ad0809415a86238620` | `private-untracked-evidence:run-fc6f655b-94d5-4af8-8e46-4c34313688e5` | `historical_signed_bytes` | `g1_final_private_receipt_bytes` |
| `v29/.scratch/reference-projects-2026-12-14/reports/v29-oracle-adjudication-rollup-2026-12-14.md` | `41f4c3b127362919ba73a2eb1a69d1fa733b1ab5451add7b84be8b2fc6d4c93c` | `scratch-untracked:2026-12-14` | `upstream/provenance` | `oracle_rollup_limited_provenance_not_independent_source` |
| `v29/README.md` | `2c6c5b32c76f4712ee2b2a81c0ee2593a36790a87c2bef1c7ddb87cf507853df` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_candidate_documentation_current` |
| `v29/cli.py` | `75049181286583dd3e9ba96113aaa49132d2c5833d5768498923d0b26fdf4e49` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_doctor_entrypoint_current` |
| `v29/contracts/envelope.py` | `fed0ec5e2e0ff74898f65ab276ef4e2459594cf2fb72110eaef8736e8e736cfa` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_historical_contract_input_current` |
| `v29/cordis/migrations.py` | `f5f7dfa45094e5e8b4395558851f81d1d515629fda31d456bef8695273b2aaf3` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_cordis_registrar_current` |
| `v29/cordis/ports.py` | `7e8ca6810322d642081ab1c14c8978a33b48a505632ae075d7197a470b091b0a` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_cordis_protocol_types_current` |
| `v29/cordis/schema_v1.sql` | `3257e13595393073c349b6e4e9c65e1ee196d80ef1448041f98a3abcabae097c` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_historical_executable_input_cordis_current` |
| `v29/exec/migrations.py` | `837518859b2d46f2dc9dfc892b548f492eb60bf3af5eb3faa685774ec4503e44` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_exec_registrar_current` |
| `v29/exec/schema_v1.sql` | `bac2690530ec55ebba3dd5ed881802617f39df188f26c1f36cd88fceae0916da` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_historical_executable_input_exec_current` |
| `v29/exec/seam.py` | `f6597ab1a4a6ff74ab68d520ff89726f7603d2a7f70f5a913f0d90b631d1f420` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_historical_exec_seam_input_current` |
| `v29/g1_vector_runner.py` | `d1dfc5d5f38b1be182cf00e030c558ea7f8a8ba9f375592b8e1c9eec07462593` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_frozen_vector_runner_current` |
| `v29/migrations.py` | `af16f8b0af90e5bdc293581b7b6092a0622c1cbb72e75334906436ff502d0607` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_migration_catalog_ledger_profile_companion_current` |
| `v29/runtime/gateway.py` | `291290d8b1b63e047c293158ce9a058a100fe3aac60c2d47b986bbbedc37d6b5` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_excluded_runtime_boundary_current` |
| `v29/runtime/session.py` | `62ace80d5d00ff358a97404f02da164216d289021ca1c8084c920aa568e8cadc` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_excluded_runtime_boundary_current` |
| `v29/runtime/worker.py` | `7dbb1924449ba7ef7faa95add7d1a335ad78549665e1458383c7111a8873f4ac` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_excluded_runtime_boundary_current` |
| `v29/tests/test_artifact_paths.py` | `3c5089f704ad18170e39cf4a3b8194336afed77094b8212b277a10a44289f47b` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_acceptance_support_test_current` |
| `v29/tests/test_contracts.py` | `71fc8488cddf28f5674ecb7837881c176b7283fbe03c9efa53ef975439b3c2aa` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_contract_companion_validation_current` |
| `v29/tests/test_evidence_store.py` | `4dfa22f5811930e2195e62875e9a065bc8c0d8b3e1d7f325c0cac1ab02ca5188` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_acceptance_support_test_current` |
| `v29/tests/test_g1_vector_runner.py` | `abeeda3d497571dbdb5acb5523a9cbcc42c13e3dd30db765a4e443fd798308e9` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_vector_runner_regression_current` |
| `v29/tests/test_seam.py` | `0da86db7b99fa45de07a24d7e966d989e60f2dafab212700616736f296d43153` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_acceptance_support_test_current` |
| `v29/tests/test_session.py` | `d39084524720c70e4cca93052d2154562005bd308b4eaeb2d009e783c49bb320` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_session_test_profile_current` |
| `v29/tests/test_v25_port_conformance.py` | `09b060ab42a4f0107aaa63f67fa912a7cff9197ca2bcd2a4857f42b2e4f14a95` | `head-commit:cb389bcf5e65ef74667bd8ee8599f8f584d60d60;worktree-clean` | `current_worktree_bytes` | `g1r_acceptance_support_test_current` |

## 4. 明确的非输入/缺席项

以下不是本 bundle 的输入字节，不得被当作已完成证据：`v29/wasm/**` future implementation tree、`schema_v2.sql`、live target inventory、live target audit report、`W1-ABI`/`DIG-SECTION`/`DIG-SURFACE`/`CBOR-GOLDEN` spike reports、`MIG-DRYRUN` report、foundation-v2 candidate evidence、第二批 exact path matrix、任何 production/live target 证据。

## 5. 使用边界

本 bundle 只支持第一批 preparation/decision recording。任何验证、spike、数据库 scratch 操作或文件 Create/Modify/Delete 仍需 action-specific activation record 与即时 owner confirmation；高风险 production write、destructive cleanup、live target、真实 provider/network 属于 umbrella authorization 原则覆盖范围内的高风险事项，但仍 `decision_evidence_pending` 和/或 `activation_pending_preconditions`。activation/即时确认是执行控制，不是否定 owner 授权。

## 6. Current post-decision activation input chain（不属于 canonical pre-decision rows）

以下对象不是原始 pre-decision bytes，不得倒填进 §3 canonical rows，也不得改变 pre-decision canonical digest `3431e30350348cd0276c95eb95524bf86a71e22a1c9cf9b49529c7d3a26a9670`。它们只作为 activation 时的 current post-decision artifact set：

| artifact | sha256 | role |
|---|---|---|
| `docs/plans/v29-g0-g1-foundation-baseline-decision-2026-12-15.md` | `8a28d0d359468b45317953ddf40fe385bd11eae92703fb4bf996c049263f5711` | `post_decision_current_decision_record` |
| `docs/reviews/v29-fb-batch1-owner-authorization-2026-12-15.md` | `7cef288bef5b97aca3e5c29cf5b0e5259bb254577d9aada00181331914641e9c` | `post_decision_owner_umbrella_authorization_record` |
| `docs/reviews/v29-fb-batch1-verification-plan-2026-12-15.md` | `46ff21ed4489824109bd2d1d1d3bca9b16b8277958bed09e495d034e3d3abdda` | `post_decision_exact_verification_plan` |
| `docs/reviews/v29-fb-prestart-preparation-2026-12-15.md` | `aaf13c6d5f437ea23fbef0d2e2a50251684f74007675e10090e9e05414f8c409` | `post_decision_prestart_runbook` |
| `docs/reviews/v29-g1r-scope-matrix-snapshot-2026-12-15.md` | `e9cb3f97c7cd0b7dce8b25e2c4a19dc9516f8729d9e9481c7551be84acc298eb` | `post_decision_scope_matrix_snapshot;canonical_section_digest=a2a3c2acf0d4d8934773eb79b549bae23309ab090fefa60fcdd260d96543e460` |

本 manifest 自身和 detached digest artifact 不在上表中嵌入自身 hash，以避免自引用；activation/no-go 时按 detached digest artifact 现场重算并比对全部 preparation artifact hashes 与 canonical decision bundle digest。

canonical rows: 76
