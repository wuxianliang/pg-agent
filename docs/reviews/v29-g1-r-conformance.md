# V29 G1-R Conformance

日期：2026-12-14
状态：**G1-R candidate evidence；不是 owner signoff，不是 G2 gate pass，不改写已签 G1 历史。**
上游：`docs/reviews/v29-g1-final-modification-review-2026-12-13.md` R1、`docs/plans/v29-g2-version-policy-addendum-draft-2026-12-13.md`。

## 1. 交付范围

G1-R 只修订承载机制：

- data-driven migration catalog/registry；
- sparse ledger 与显式依赖拓扑；
- versioned stub policy；
- v2/v3 receipt/coverage profile；
- frozen G1 vector-runner registry profile；
- session test G1/G1-R profile；
- Cordis Command/Query/Driver/SessionCommand 纯 Protocol；
- README 与本组评审工件。

未修改 `v29/cordis/schema_v1.sql`、`v29/exec/schema_v1.sql`、`v29/contracts/envelope.py`、`v29/exec/seam.py`、runtime 业务文件、G0 freeze、G1 signoff/conformance/matrix/deviation 或 V24–V28。

## 2. 实现要点

### 2.1 Registry 与 sparse ledger

- `MIGRATION_CATALOG` 集中描述 version、step name、domain、artifact kind、schema filename、依赖、deferred/G1-required 语义。
- version 6 保留给 `0006_wasm`；version 7 预留给 `0007_cordis_kernel`，依赖 1..5、不依赖 6。
- registrar declaration 支持 `schema_filename/domain/depends_on`。
- 未知 version/name/file、重复版本、缺依赖、路径逃逸、symlink、对象/marker 不一致继续 fail-closed。
- versions 1–5 的 executable digest 与 signed baseline 完全一致。

### 2.2 Stub policy

- `G1_FAIL_CLOSED_STUB_POLICY` 只覆盖 versions 1–4。
- 34 个旧 stub body、dollar quote tag、exception prefix、SQLSTATE 逐字节不变。
- 未来 sparse step 不受旧 34-stub policy 误约束。

### 2.3 Evidence profile

- 默认 `accept` 保持 G1 历史行为：1..5、5 ledger rows、deferred 0006、v2 receipt/coverage。
- `accept --profile g1-r` 使用同一 orchestrator/ScratchCluster，输出 v3 receipt/coverage，`profile=g1-r`，v3 domain digest。
- v2 历史 fixture/validator 保持可读；v3 validator 复用 v2 的完整不变量检查，并额外验证 schema/v/profile/command/domain。

### 2.4 Frozen runner 与 session profile

- G1 vector runner 默认加载 `profile="g1"`；即使传入 live sparse registry，也先过滤为 signed 1..5 view。
- `test_session.py` 默认仍执行 G1 inert-shape 检查；`--profile g1-r` 执行 structural no-direct-DB/network/provider 检查。
- `v29/cordis/ports.py` 新增四个纯 Protocol，不持连接、不授予表写权。

## 3. 验收命令与结果

所有命令均在仓库根执行；doctor/accept 前清除 PG/provider 环境变量。

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 | freeze 25/25、vectors 48/48、closed set 5/5 |
| `uv run --frozen python -m v29.cli doctor` | 0 | imports/freeze/environment pass |
| `uv run --frozen python v29/tests/test_contracts.py` | 0 | static cases 341；内部 default accept `pass_green`、vectors 5 |
| `uv run --frozen python v29/tests/test_g1_vector_runner.py` | 0 | cases 37；vectors_pass 5 |
| `uv run --frozen python v29/tests/test_seam.py` | 0 | cases 296 |
| `uv run --frozen python v29/tests/test_session.py` | 0 | G1 profile cases 66 |
| `uv run --frozen python v29/tests/test_session.py --profile g1-r` | 0 | G1-R profile cases 44 |
| `uv run --frozen python v29/tests/test_v25_port_conformance.py` | 0 | cases 124 |
| `uv run --frozen python v29/tests/test_evidence_store.py` | 0 | cases 53 |
| `uv run --frozen python v29/tests/test_artifact_paths.py` | 0 | cases 52 |
| `uv run --frozen python -m v29.migrations accept` | 0 | `pass_green`、vectors_pass 5、v2 evidence |
| `uv run --frozen python -m v29.migrations accept --profile g1-r` | 0 | `pass_green`、vectors_pass 5、v3 evidence |

## 4. 最终证据身份

### 4.1 默认 G1 profile

- run id：`0d57853b-e7b2-4577-ae77-4b1fec992042`
- receipt：`v29/.scratch/receipts/0d57853b-e7b2-4577-ae77-4b1fec992042-receipt.json`
- receipt SHA-256：`bed4bfa40fba2581750ece8aefc62183a7c2af138424ab179c15161ef38b25a2`
- coverage：`v29/.scratch/receipts/0d57853b-e7b2-4577-ae77-4b1fec992042-coverage.json`
- coverage SHA-256：`cbe2bb292331443351d27298a8c9c94b632f166c581d1bbdebbb9a59e21ba0f8`
- receipt digest：`4d5b10752078ef6638137f95d1d2c4ff77b4099dfdd0378c5f832f55e0b6b992`
- coverage digest：`af5fe87ec3f3bbba212aea84e2f2a37504af4ea2d10b6308ab04c02240834941`
- schema：`v29-g1-receipt-v2` / `v29-g1-coverage-v2`

### 4.2 G1-R profile

- run id：`7b4f1fa1-f423-478e-919f-9e6ba1f4735a`
- receipt：`v29/.scratch/receipts/7b4f1fa1-f423-478e-919f-9e6ba1f4735a-receipt.json`
- receipt SHA-256：`6c5b78b15c24c5bd566f4a7e4753e8a772fd7d13b95ce5de5daa1d10d25e5ee1`
- coverage：`v29/.scratch/receipts/7b4f1fa1-f423-478e-919f-9e6ba1f4735a-coverage.json`
- coverage SHA-256：`9d0f7ebe7129dac62370f6cce62daa5d519487cefd629ee1d4cb1d7d701d09c0`
- receipt digest：`9803ba941b1f158608a65dbca5f472b7f01ca146539e2fc2159b73ee23a1fe28`
- coverage digest：`3fa029fc82ba230f59e4a28b8499c4c11b78bcfe709939e61303dc629c5d33b8`
- schema：`v29-g1-receipt-v3` / `v29-g1-coverage-v3`
- profile：`g1-r`

### 4.3 Cleanup

- 两条 receipt 的 `cleanup_proof.proof_digest` 均为 `87066d01cbf04cdf8d3a826b4026a5ec52b64db06dd8f7384410e5234134c2d6`。该摘要只证明 cleanup 布尔结果，不绑定 run；run 身份由各 receipt 的 `run_id` 绑定。
- cleanup entries：18（9 accept + 9 vector）。
- `scratch_destroyed=true`；strict ACL evidence `strict_ok=true`。
- 私有 receipt/coverage 保持 untracked、mode 0600；不入库。

## 6. 独立 Review

RepoPrompt Review 最终 session `B421AEB9-DE1A-445C-AB2B-D2C511042973` 返回 **PASS**，无 must-fix。前次 blocking finding（unknown v8 在 frozen profile 被静默过滤）与 v3 receipt fail-open 均已关闭； Review 独立复跑静态 contracts 341 cases，未运行数据库/provider。

## 7. 边界与非承诺

- 本次是 G1-R candidate 验证，不是最终 owner signoff。
- 未创建 `schema_v2.sql`，未实现 G2 业务 API。
- 未调用真实 provider，未连接生产库。
- 未把 static-only 结果当 live gate；live 结果来自 disposable PostgreSQL 18.4 ScratchCluster。
- D2/D4–D10 未被本组证据关闭。
