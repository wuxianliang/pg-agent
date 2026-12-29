# V29 G0 deviation ledger — addendum 2026-12-28

本文件是 A5（`docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 A5 行）的 G0 台账对账追加。它沿用 2026-12-21 addendum 的模式：**不重写** `docs/reviews/v29-g0-deviation-ledger.md` 与 `docs/reviews/v29-g0-conformance.md` 的任何行，只追加"后继 gate 已经做到哪里"的机器可核对事实。

原因仍是冻结索引：`docs/designs/v29-g0/validation-summary.json` 的 `digests.reviews` 固定索引了
`docs/reviews/v29-g0-conformance.md`、`docs/reviews/v29-g0-deviation-ledger.md` 与
`docs/reviews/v29-reference-asset-map.md` 三份评审件的逐文件摘要，直接改主台账或 conformance 会让
`docs/designs/v29-g0/validate_g0_artifacts.py` 的 `freeze_index_digests` 检查失败，进而让 G1 静态预检红。
本 addendum 是新增文件，不在该索引内。

## 1. 本轮实跑（2026-12-28，本 worktree `rp/agent/a5-g0-g4-ledger-recon`，基线 `5fd13885`）

环境前置（根因与未应用 patch proposal 见交付文档 §6）：

```bash
PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH \
  /Users/wxl/Projects/pg-agent/.venv/bin/python docs/designs/v29-g0/validate_g0_artifacts.py
# exit 0
# overall_status=pass
# json_validity_and_encoding: pass: 8/8
# manifest_file_digests: pass: 8/8
# vector_coverage: pass: source contracts 48/48, manifest declared 48/48, family entries 48/48; exclusions 0
# vector_digests_and_invariants: pass: 48/48 vector digests match; executable closed set 5/5; 0 candidate-invariant failures
# vector_schema_contract: pass; 0 failures
# freeze_index_digests: pass: 42/42 required indexed artifact digests match; freeze index self-indexed=False
# cbor_profile_artifacts: pass: CBOR profile 15244 bytes; corpus 7 files; 15 manifest files; 0 failures
# sql_static_artifacts: pass: 34 CREATE FUNCTION = 32 public API entrypoints + 2 internal helpers
```

```bash
PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH \
  /Users/wxl/Projects/pg-agent/.venv/bin/python v29/tests/test_g1_vector_runner.py
# exit 0
# [passed] v29 g1 vector runner checks; cases=37; vectors_pass=5;
#          execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978
```

`execution_sha256` 与 G1 冻结执行摘要 `f931811e…`（`docs/reviews/v29-g4-conformance-matrix.md:24`、
`v29/exec/accept.py` 的 `FROZEN_G1_SHA`）逐字符相同，且 `vectors_pass=5`。该 5 向量执行含 scratch
PostgreSQL 18.4（`v29/migrations.py:2507` `ScratchCluster.create`，label `vector-main`），运行后
`v29/.scratch/pg/` 为空、`cleanup_ok=true`、`cleanup_entries=9`。**这是本候选上的实跑，不是历史记录转述。**

## 2. 逐条后继引用

| G0 id | 主台账原状态（`v29-g0-deviation-ledger.md` 行号） | 2026-12-28 后继事实 | 状态 |
|---|---|---|---|
| D1 | open（:7）五份合同/artifact sets/评审记录仍 candidate，未签认 | **技术冻结索引与 scope 已可机读核对**：`docs/designs/v29-g0/validation-summary.json` 是被冻结索引；本轮 `freeze_index_digests: 42/42` 且 `freeze index self-indexed=False`；`digests.reviews` 恰为 3 份评审件。scope 边界仍是"技术一致性参照"，`docs/plans/v29-personal-governance-reset-2026-12-16.md` 与 `AGENTS.md` 已把签认仪式移出执行门槛；历史 signoff 字样只作历史事实读，不构成当前执行审批 | 仍 open（治理化，不阻塞本地开发）；**不**宣称 freeze 生效 |
| D2 | open_partially_reduced（:8）48/48 IDs 与 8/8 manifest digests 已核，但 `executable: false`、无 v29 runner、`ES-CANON-001` golden bytes 未 pin | 原句两项已被机器证据取代：**runner 存在**（`v29/g1_vector_runner.py`，runner identity `v29-g1-vector-runner-v1`）；**`ES-CANON-001` golden bytes 已 pin**（`v29/g1_vector_runner.py:138` 拒绝 `bytes_pinned is not true`，`:141` 拒绝缺 golden；`docs/designs/v29-g0/vectors/manifest.json:82` 要求该 ID `executable:true`）。本轮实跑 `vector_digests_and_invariants: 48/48 digests; executable closed set 5/5`、gate `cases=37; vectors_pass=5`。**剩余 43 行仍 not_run**，分区 `5/8/35`（closed 5 = `AM-MIG-001`/`AM-MIG-002`/`AM-SEARCHPATH-001`/`ES-CANON-001`/`ES-VERSION-001`，见 `docs/reviews/v29-g1-deviation-ledger.md:215-219`；8 `g1_partial` + 35 `later_gate`，见同文件 `:227-228`） | 仍 open；缩小为"43 行无 executable fixture/golden"。转第二批 **B1** |
| D3 | closed_artifact（:9）exact reference SQL 已补；不含 owner approval、PostgreSQL parse 或 migration execution | scope 再界定：`sql_static_artifacts` 本轮仍为 34 = 32 public + 2 internal；`0001`–`0006` 仍是 candidate reference SQL。**live 侧已由 G1 承接**：G1 用同一批 object/type/index/constraint/GRANT/search_path 名在 PostgreSQL 18.4 scratch 上 real accept，`AM-SEARCHPATH-001` 证明 34 函数 exact `proconfig`（`docs/reviews/v29-g1-r-conformance-matrix.md:36`）。即 D3 的"未做 live parse/execution"在 G1 范围内已不成立，但 G0 自身仍未执行 migration | closed_artifact 不变（主台账勿改） |
| D4 | open（:10）V25 vendored 仅冻结目录边界，逐文件 path/digest 清单缺 | **G3 已补三份逐文件清单**：`docs/plans/v29-g3-port-ledger.json`、`v29-g3-process-port-ledger.json`、`v29-g3-owner-port-ledger.json`（每 asset 带 `source_sha256`/`target_sha256`，`tools/compose_v25_exec.py --check` 复核）。G3 阶段证据：S2 `v25-core` 76 reference tests、S3 `v25-process` 68 E2、S4 `v25-owner` 36 E3（`docs/reviews/v29-g3-conformance-matrix.md:51-53`）。**仍缺**：其余 V25 资产的 vendor/consult/retire 逐项 disposition 与 owner freeze | 仍 open（部分缩减）。转第二批 |
| D5 | open（:11）参考资产准确 digest baseline 未锁定，freeze digest 是 working-tree candidate digest | 无后继实现。本轮基线是干净 checkout `5fd13885`，但未把 freeze digest 重算为 commit baseline；G3 之后的 `v29/migrations.py` 是 contract v2 明确允许的 controlled catalog/profile exception，因此该 baseline 不会因源码演进自动稳定 | 仍 open。转第二批 |
| D6 | open（:12）JS/TS zero-import（P2d）unresolved，G6 风险保持开放 | **已有后继裁决与结论**：G6 JS/TS S1 = `NO-GO`、S3 = `INCONCLUSIVE`，无 Wasmtime 52 上的正式 JS/TS live evidence（`docs/reviews/v29-g6-js-ts-verdict.md`）；2026-12-28 用户明确选择 B 口径（C17+Rust+MoonBit），`D-G6-01` 据此 RESOLVED（R-10，`docs/reviews/v29-g6-scope-decision-2026-12-28.md`；`docs/reviews/v29-g6-conformance-matrix.md:3`）。**仍有限制**：重开 JS/TS 需正式 guest 合同与新工具链实测 | 由 R-10 转为"按 B 口径延期"，非技术关闭 |
| D7 | open（:13）W9 committed-branch 是证据项，不是定理 | 无后继实现，且后继 gate 反复重申：`W9-NOT-A-THEOREM` 保持不变（`docs/reviews/v29-g1-deviation-ledger.md:352`）。G3 closeout 的 binding non-claims 同样不把它写成定理（`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:49-61`） | 仍 open |
| D8 | open（:14）G3 平台、owner/child UID、trusted-root 方案未选定 | **trusted-root 已有 scoped 证据**：`v29/exec/native/src/process_security.rs`（绝对路径、canonicalize 后不逃逸、属主/mode、open 后 `fstat` 与先前 `stat` 的 device/inode 比对、失败关闭），`v29/tests/test_g3_process_security.py` 13 例（`docs/reviews/v29-g3-conformance-matrix.md:56`）。**仍缺**平台矩阵与非 macOS lane；G3 closeout 明写"不声称 Windows/Linux/multi-host；当前 native/live lane 是 macOS POSIX"（`docs/reviews/v29-g3-closeout-matrix-2026-12-22.md:60`）。owner/child UID 方案未冻结 | 仍 open（部分缩减）。转第二批 |
| D9 | open（:15）G0–G8 receipt/coverage 只有 v0 框架 | **逐 gate 已有局部 schema**：G1 `v29-g1-receipt-v2`/`v29-g1-coverage-v2` 与 G1-R v3 profile（`docs/reviews/v29-g1-deviation-ledger.md:316-326`）；G2 `v29-g2-receipt-v1`/`v29-g2-coverage-v1`、G3 `v29-g3-receipt-v1`/`v29-g3-coverage-v1` 及 G3 closeout v2（`docs/reviews/v29-g1-r-deviation-ledger.md:27`）。**仍缺**全量对照（逐 gate JSON Schema + examples 的统一清单，G5/G5H/G6/G7 未纳入对照） | 部分覆盖，仍 open。转第二批 |
| D10 | open_reduced（:16）只做过静态机检，未跑任何 runtime vector/migration/live PG | 已大幅过期，见下节。G1–G6 均有实跑坐标，G7 未执行，`0006` 保留洞保留 | 部分覆盖，仍 open（G7 未执行） |

## 3. 旧 addendum "G5–G8 仍未执行" 的过期更正

`docs/reviews/v29-g0-deviation-ledger-addendum-2026-12-21.md:14` 结尾写"**仍缺**：`0006_wasm` 仍保留洞，
G5–G8 仍未执行"。该句是 2026-12-21 时点的事实，现在**只有 `0006` 洞部分仍然成立**。本 worktree 上机读核对的后继坐标：

| gate | 后继实跑坐标 | 依据 |
|---|---|---|
| G5 | `g5` profile = `(1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25)`；admission 14 `0014_wasm_admission`、executor 15 `0015_wasm_executor`、association 16 `0016_g5_g3_g4_association_reads`、parser-v2 25 `0025_wasm_parser_v2`；引擎 Wasmtime `52.0.1`；回归坐标 `g3_regression=pass … gates=26 cases=1318` | 本 worktree 直接读 `v29/migrations.py:186-188,221`（catalog）、`:248-253`（profile 组合）、`v29/wasm/pgagent_wasm/runtime_manifest.json:23`（`"version": "52.0.1"`）；`docs/reviews/v29-g5-admission-conformance-matrix.md:31`、`docs/reviews/v29-g5-conformance-matrix.md:70` |
| G5H | `g5h` = `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25`（含 17 `0017_cordis_durable_run_streams`、18–24 Cordis/Harness 步骤） | `v29/migrations.py:260`（`G5H_REQUIRED_VERSIONS`）、`:272,284`（profile 注册） |
| G6 | revision-2 closeout：`G6-4 = PASS`、`G6-S1 = PASS under recorded B scope（C17+Rust+MoonBit）`，17/17 conjunct；原始 A 口径（C17+Rust+JS/TS）未满足；revision-2 提交 `04e1d6b9` | `docs/reviews/v29-g6-conformance-matrix.md:3-10` |
| G7 | **未执行**；Host Import 仍关闭，启用前需真实 reentry 矩阵 | `docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §3 |
| migration 6 保留洞 | **保留**：`G2_RESERVED_HOLE_VERSIONS = frozenset({6})`，本 worktree 实测 `g3`/`g4`/`g4r`/`g5`/`g8s`/`g5h` 六条 profile 链均不含 6，catalog 最大版本为 25 | 本 worktree 读 `v29/migrations.py:261`，并以 `/Users/wxl/Projects/pg-agent/.venv/bin/python` 直接 `import v29.migrations` 打印各 profile 版本元组 |

结论：`G5–G8 仍未执行` 应替换为 **"G5/G5H/G6 已执行并各有实跑坐标；G7 未执行；G8 只有 G8-S stream 步骤（17）与 delivery/debt park 仍 deferred；`0006` 保留洞保留"**。

## 4. 边界

- 本 addendum 不关闭 G0 的任何一条；D1 的签认状态、D2 的 43 行、D4/D5/D8/D9/D10 的剩余都在。
- 不把 candidate 文档当只读合同；也不把本轮静态/向量实跑当 G0 freeze 生效。
- 若未来要真正改写 G0 主台账的 D 行，必须同时更新 `docs/designs/v29-g0/validation-summary.json` 的对应摘要并重算 freeze index；那是一次显式 G0 freeze 变更，不属于本次对账。
