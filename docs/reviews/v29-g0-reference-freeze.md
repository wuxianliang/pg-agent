# V29 G0 Reference Freeze（candidate index）

| 项 | 值 |
|---|---|
| 日期 | 2026-12-12 |
| 状态 | **candidate / not signed**；owner 批准前不是 Reference Freeze |
| 主设计 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` |
| 裁决依据 | `docs/reviews/v29-final-adjudication-2026-12-11.md` |

## 1. Freeze artifact inventory

### 1.1 Amended artifact layout

因 `v29/` implementation directories 尚不存在，且 G0 是 pre-implementation contract freeze，本轮对 earlier document-only boundary 作如下 candidate amendment：

- machine-readable contract-candidate vectors live under `docs/designs/v29-g0/vectors/`；
- exact SQL/GRANT/migration reference details live under `docs/designs/v29-g0/sql/`；
- `docs/designs/v29-g0/sql/` 是 contract reference SQL，不是 executable G1 migration scripts；
- `docs/designs/v29-g0/validate_g0_artifacts.py` 与 `validation-summary.json` 是 validation support，不是 freeze contract artifacts。

### 1.2 Digest coverage rule（避免自引用）

本表覆盖且仅覆盖下方 25 个 freeze candidate artifacts：5 份合同、3 份评审记录、9 个 vector artifact files（含 `manifest.json`）、8 个 SQL artifact files（含 SQL README）。本 freeze index 是 root index，**不把本文件自身列为 inventory row**，否则 SHA-256 会发生不可能的 self-digest recursion。本文件的当前 digest 由外部 validation/signoff evidence 单独报告；它不构成本表自证。

`vectors/manifest.json` 内部的 `files[].sha256` 只覆盖 8 个非-manifest vector files；本 freeze index 另行 pin `manifest.json` 自身字节。`validation-summary.json`、signoff package、receipt/coverage evidence 不属于 freeze contract inventory，除非 owner 后续走 freeze 变更流程加入。

### 1.3 Artifact digest table

| artifact | SHA-256（candidate 当前字节） | 状态 |
|---|---|---|
| `docs/designs/v29-exec-seam-v1.md` | `4080541eb9d8e27ca522070d54c08f8dc1290bd797ac603fe2e41251161638e6` | candidate |
| `docs/designs/v29-obligation-api-v1.md` | `9421ad748bbba759dd75fa69a18db73f48ebe4b529efb5176c74a703c9f6dd83` | candidate |
| `docs/designs/v29-authority-matrix.md` | `cddc0a19cae86710251ce0515656f3c81ae89cff47482ac13132ed898ef4a48b` | candidate |
| `docs/designs/v29-threat-model.md` | `56f6bd9ff1b23ccc93f72b52f26cdc67be5e448322351333480863c83e10e228` | candidate |
| `docs/designs/v29-retention-restore.md` | `ae0fb1def5e93bc7bf63527976c5354f73abc6996726f241137c0483495a51bb` | candidate |
| `docs/reviews/v29-reference-asset-map.md` | `36299d128129b62699695f440b02f56978ac6343aa10afbe18562e63e979f023` | candidate |
| `docs/reviews/v29-g0-conformance.md` | `703609c264825c29607bdd3439cc6e32e8a296ee3dc026948f403a1a4e0d55c3` | candidate |
| `docs/reviews/v29-g0-deviation-ledger.md` | `2b8d3564fa6122be200df0aac2034324132cf37eb9f7783e1bc9ce53554ceabe` | candidate |
| `docs/designs/v29-g0/vectors/manifest.json` | `84672c2138ea5045795380cb7731136a02e89e43ed8e94eed1a95cfb170fa2fb` | candidate |
| `docs/designs/v29-g0/vectors/README.md` | `b5742e1adce5c8e919d7980ce952cdbe3f34aeccd096333eb9af01f95ff5acdc` | candidate |
| `docs/designs/v29-g0/vectors/am.json` | `00e053278a28bb6b7d2f397e09147326da1f26fa4e95556ce2932bc8e9f0436b` | candidate |
| `docs/designs/v29-g0/vectors/es.json` | `aa7b723558cbc27e5542d799211d04c8cf69be82972166d4770bfb48dcd66045` | candidate |
| `docs/designs/v29-g0/vectors/oa.json` | `4f4f250c0fcd2fa616ccecbca7f38cff40544274ffaddb44f52be619cc56561f` | candidate |
| `docs/designs/v29-g0/vectors/rr.json` | `09161e63884845e44e77aa99fd3474186c80f8686bc232ee7ca62f654e4ba4f2` | candidate |
| `docs/designs/v29-g0/vectors/schema/v29-g0-vector-file-v1.schema.json` | `8b3226ce6e1583bc41b8c5daa54da4f1292454bdebabc6ff4773227e600dec48` | candidate |
| `docs/designs/v29-g0/vectors/schema/v29-g0-vector-manifest-v1.schema.json` | `935284fa7105d0ca43aae5e7e4f69fab8e2a0018e2043a6635d443fe6def1634` | candidate |
| `docs/designs/v29-g0/vectors/tm.json` | `7853a67e561461af4ac7bf5d6a7e381acaacdc4a60df18e547271746b002369e` | candidate |
| `docs/designs/v29-g0/sql/README.md` | `54c87c0a5b747ce1f72451bdeb48a0d1bd2439b80eccefd3dd4f47f2d36d161b` | candidate |
| `docs/designs/v29-g0/sql/0001_cordis_base.sql` | `21caab1836d303f2986a2cbd73888f026390bbb69610f8b2dfd176fc4cd70209` | candidate |
| `docs/designs/v29-g0/sql/0002_cordis_lifecycle.sql` | `b7f11f7fc4f0b801cb638b824526cb13530b717643ce172a0ead2d552e93bb7d` | candidate |
| `docs/designs/v29-g0/sql/0003_exec_base.sql` | `babb69a1754826ab5f070a3b45f191ea185ea2a4362a3e3ddf3ecedcb961d699` | candidate |
| `docs/designs/v29-g0/sql/0004_exec_runtime.sql` | `84a98d9c2bf930a8127771dc43f898a626f7d6bf1ee28d688e4fd906559b53ab` | candidate |
| `docs/designs/v29-g0/sql/0005_runtime_projection.sql` | `6079a7d538b829ef2f2d3a14fdc5ad8b6e6af649641e5ffedf416045e6bf5d1e` | candidate |
| `docs/designs/v29-g0/sql/0006_wasm.sql` | `62af1d80fe3464459152d519d1154452ae43b7c7930d61a29f6b9cd42196ea7f` | candidate |
| `docs/designs/v29-g0/sql/security_definer_api.sql` | `15a7e866adeabee47595857053d2f97854ad8cd22d3143aa6effcf788f99924b` | candidate |

## 2. Freeze 判定

当前**不能签认**。本轮已把 D3 的 exact-SQL artifact 缺口补到 `closed_artifact`，并用 machine validation 核验 vector/SQL 静态一致性；但 deviation ledger 中 D1、D2、D4–D10 仍开放：owner 未批准、executable vectors/runner/gate evidence 不存在、V25 vendored 逐文件 digest 未补齐、工作区/reference baseline 未最终锁定、JS/TS unresolved、W9 evidence-only、平台/UID/trusted-root 未定、receipt/coverage schema 未完全展开、无 live PostgreSQL parse/execution 或 runtime gate。

owner 签认前必须：

1. 关闭或显式接受 deviation ledger 每一项；
2. 在干净提交或明确 approved working-tree digest 基线上重算 artifact digest；
3. 明确 executable vector fixtures/golden bytes/runner evidence 的要求是否已经满足，或作为 accepted deviation 批准；
4. 确认 SQL reference artifacts 虽未做 live PostgreSQL parse/execution仍可作为 G0 contract reference，或要求先补证据；
5. 将本文件状态改为 signed，并列明 owner、时间、批准 commit 或批准 digest baseline。

## 3. 权威优先级

签认后，本文件及上表列出的合同与 artifact files 只读；主设计保留为架构说明。冲突时以 G0 冻结合同为准。候选阶段如发现冲突，必须先修 candidate，再重算 digest。

`docs/designs/v29-g0/sql/security_definer_api.sql` 的静态函数清单为 34 个 `CREATE FUNCTION` statements：32 个 public API entrypoints plus 2 个 internal helpers（`v29_cordis.allocate_event_global_seq` 与 `v29_exec.restore_epoch_record_check`）。这不是“34 public plus one helper”。

## 4. G0–G8 gate 命令框架

以下为命令框架，不表示已实跑：

| gate | 命令/证据形态 | 通过要求 |
|---|---|---|
| G0 | 文档 digest + vector manifest closure + owner sign-off checklist | 所有 G0 路径存在，digest 入 freeze，deviation ledger 无未批准 open 项 |
| G1 | `uv run python v29/tests/test_contracts.py` + migration conformance runner | contracts/schema/migration closed vectors pass |
| G2 | Cordis lifecycle scanner/inverse/pin/event vectors | 无重复 effect/丢 inverse/非法 external IO |
| G3 | V25 PostgreSQL adapter + permit custody + process profile vectors | E1/E2/E3 port vectors 与新增 PG vectors pass，FakeLedger 不在生产路径 |
| G4 | session six-verb/model-tool/terminal barrier vectors | 单 session→run→terminal 闭环和 unknown/blocked matrices pass |
| G5 | pgagent_wasm backend executor vectors | hard admission/cap 故障向量、trap/ERROR/cancel backend 存活 |
| G6 | C17/Rust/JS-TS toolchain + golden corpus/ABI negatives | 最小语言集 pass；JS/TS 失败则阻塞重裁 |
| G7 | host import/capability/reentry vectors | guest→host→guest、越权/伪造/RLS/预算逃逸全拒 |
| G8 | crash/concurrency/observer/resource/security/restore drill | 无重复 effect/丢 inverse/伪 success；restore drill pass |

## 5. Receipt / coverage schema v0

```json
{
  "v": 1,
  "gate": "G0|G1|G2|G3|G4|G5|G6|G7|G8",
  "run_id": "string",
  "started_at": "rfc3339",
  "finished_at": "rfc3339",
  "command": ["string"],
  "verdict": "pass_green|fail_red|not_run",
  "vectors": {"total": 0, "pass": 0, "fail": 0, "missing": 0, "not_applicable": 0},
  "external_io_count": 0,
  "retry_count": 0,
  "artifact_digests": {"path": "sha256"},
  "deviations": ["string"],
  "notes": "string?"
}
```

```json
{
  "v": 1,
  "gate": "string",
  "verdict": "complete|incomplete",
  "covered": ["vector-id"],
  "missing": ["vector-id"],
  "not_applicable": ["vector-id"],
  "coverage_digest": "sha256"
}
```

receipt/coverage 文件必须 `0600`，不含 secret、prompt/content/reasoning/key/Authorization/DSN。当前只有 v0 框架；逐 gate JSON Schema 与示例仍未展开。

## 6. Vector manifest index

`docs/designs/v29-g0/vectors/manifest.json` 现在给出 48/48 closed-set contract candidate IDs；`docs/designs/v29-g0/validate_g0_artifacts.py` 独立核验 source contract IDs、manifest declared IDs、family file IDs 集合相等。所有 entries 仍是 `executable: false`、`runner: null`、`harness_input.status: not_executable`；列在这里不是 pass。

| 合同 | vector ids |
|---|---|
| exec seam | ES-CANON-001, ES-REPLAY-001, ES-CONFLICT-001, ES-STALE-001, ES-CLAIM-CAS-001, ES-BOUNDARY-001, ES-OUTCOME-001, ES-UNKNOWN-001, ES-RETRY-001..003, ES-VERSION-001 |
| obligation | OA-CLAIM-CAS-001, OA-CLAIMED-NO-BOUNDARY-001, OA-VISIBILITY-001, OA-COMP-NOTSENT-001, OA-ADMIT-001, OA-ADMIT-REPLAY-001, OA-APPROVAL-001, OA-EXPIRY-001..002, OA-RESTORE-001, OA-CANCEL-001 |
| authority | AM-ROLE-001, AM-SEARCHPATH-001, AM-MIG-001..002, AM-WRITER-001, AM-CROSSLAYER-001 |
| threat model | TM-WASM-001..002, TM-HOST-001..002, TM-PROC-001..003, TM-GATE-001..002, TM-UID-001, TM-CURSOR-001, TM-RESTORE-001 |
| retention/restore | RR-001..007 |

这些 id 是 closed vector manifest 的候选键；可执行 JSON/golden bytes、runner 或 freeze status 变化不得改名，除非走 freeze 变更流程。

## 7. Sign-off block

```text
owner: <pending>
decision: <pending>
approved_commit: <pending>
approved_at: <pending>
```
