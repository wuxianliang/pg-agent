# B1 验收合同 supersede 与 11-23 收尾计划终止 — 2026-11-24

状态：**owner（用户）已于 2026-11-24T15:38:33Z 签署生效；SIGNED / PREPARING。** 签署依据为 [资源高效收尾实施计划](../plans/v25-m1-b1-efficient-closeout-plan-2026-11-24.md) §2.1 已记录的 2026-11-24 owner 授权链。D 随本签署生效并按其 §11 实施。E0 仅完成只读现场核查、PG 缺席探针、文档修订与私有证据写入；未运行 gate、未启动或停止 PG、未调用 provider，不暂存、不提交、不推送。历史 FULL1 FAILED、B1 UNVERIFIED、M1 INCOMPLETE 保持不变。

## 1. 决定与权威依据

- 用户 2026-11-24 决定：本机资源无法承受动辄数十 GB 的验收过程；**即使 B1 通过，B2/B3/C1–C5/G 在同一范式下仍会卡住**。据此要求重新思考测试设计本身。
- 本 supersede 正是 [B1 根因调查与收敛计划](../plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md) §3.6 为 **O1 预留的推翻条件**（"用户明确扩大范围"）的首次触发。O1 此前选 A（复用现有载体、不重构 runner）的范围假设——"现有载体能无损承载全部信息"——在用户资源约束下不再成立；本决定不否定 O1 当时的证据，只按其预置条件解除。
- 同根因文档 §1 的根因结论（验收工具链本身仍在开发，完整验收持续承担调试工具链的工作）是新设计的动因；该文档的 E01–E23 证据索引继续作为历史权威。

## 2. 被接替的内容（旧 B1 验收合同停用面）

| 停用项 | 原口径（历史保留，不再作为验收权威） |
|---|---|
| B1 计数合同 | 284 命令 / 607 义务 / 6679 断言 / 6634 cases / 30 golden / 3 mutants / 6 overlays 及逐批合取 |
| 双 fresh 同候选 | fresh PREFIX → FULL1 → FULL2、`candidate_key(builder)` 跨批不变量、sealed prior/A4 接续链 |
| 资格机器 | per-batch 闭包复制与 capture/check（9,890 cache + 2,155 tracked + 103 drafts + 434 external 逐文件身份）、fresh cargo home per batch、PTY→READY→issuer02→receipt-pin 协议、ROOT286/287 collector/authority 工具链资格 |
| 资源门尺寸 | 18 GiB 启动门 / 13 GiB Guardian / 8 GiB floor / 6 GiB scratch / 4 GiB sampled RSS / 14,400s outer 墙钟（为容纳机器而设，不由新设计继承；新预算见设计文档） |
| harness 文件 | `v25/harness/m1_b1_outer.py`、`m1_b1_suite.py`、`m1_b1_fixture.py`、`m1_b1_helper_identity.py`、`m1_b1_phase_facts.py`、`m1_b1_mutants.py`、`m1_b1_resolutions.py` 等 B1 专用验收机器（全部 supersede；随新设计实施时按清单退役） |
| 11-23 收尾计划 | [evidence-driven closeout plan](../plans/v25-m1-b1-evidence-driven-closeout-plan-2026-11-23.md) 终止为 **INCOMPLETE**；P2–P6 未达，不再推进 |

**B1 在新合同下通过之前，`B1 UNVERIFIED / M1 INCOMPLETE` 状态保持不变**；历史 FULL1 FAILED、r16–r18i 各失败批次、retained 目录均作为历史事实保留，不回写、不追溯改判。

## 3. 不被接替、继续有效

1. **M0 COMPLETE** 及其冻结基线（`test_baseline.py`、`test_capture.py`、`run_checks.py`、M0 harness、vectors v1–v5、`da293a9`/`324ca73` 冻结语义）——一字节不动。
2. **A1–A4 PASS** 及其 receipts、gate 与语料（`test_m1_*`、`harness/m1_p0_*/m1_a1..a4_*`、vectors v6、`fixtures/m1_a3_cases.json`、pgnum_probe、A 段 source manifest/profile）——冻结引用，不重跑、不迁移（迁移与否见设计文档 §12 开放问题，默认不迁移）。
3. **语料与比较器资产**：B1 6,634 case 语料、30 golden、3 mutant、6 overlay；`v25/harness/m1_b1_contracts.py` 的 `strict_json`（拒绝重复键）、`typed_equal`（精确 JSON 类型、键集、长度与序）及 `compare_one`（含 `original_fields` 约束）语义，配合 `m1_b1_catalog.py`、`m1_b1_reference.py` 与 `common.py` 的 canonical 字节合同。`normalize.py` 不承担 B1 语料比较，M0 `normalize.py` 原样保留。
4. **负控知识目录**：根因文档 §3.4 列名的已知拒绝边界（producer pretty JSON vs canonical+LF reader；pin dict 送入 path 接口；bytes 送入 JSON `same()`；pin→`accepted=false` 自锁；loader 前置先于 main source 检查）——两周失败史换来的测试 oracle，**必须原样进入新套件**。
5. **M1 计划 §3.13 的两张 case family 合同表**——测试内容定义本身设计良好且为小集合，新设计按层落点复用其证伪断言。
6. **AGENTS.md 全局纪律**：外部 IO 不进数据库事务、Fake provider、离线、gate 独立脚本退出码语义、逐路径提交、不 force-push。

## 4. 新合同指针

B1 及 M1 剩余各 stage（B2/B3/C1–C5/G）的验收改由 [资源高效测试设计](../plans/v25-m1-resource-efficient-test-design-2026-11-24.md) 定义：

- **B1 通过判据（新）**：五个纯合同模块（descriptor/schema/result/page/render）在 L2 冻结门全绿——6,634 语料回放 + 30 golden + 3 mutant + 6 overlay + §3.4 负控边界全合取；同一身份 manifest 的双 seed 各完整执行一遍并通过；receipt 依设计文档 §4 receipt schema 签发。不再要求 outer/suite/fixture 资格链、双 fresh 重资格或 18 GiB 资源门。
- **B1 通过 ≠ M1 COMPLETE**；M1 完成仍须其余 stage 各自 L2 冻结门 + G 收口（见设计文档 §8）。

## 5. 挂账责任处置（OQ1/OQ2 已裁决，其余责任保留）

| 挂账 | 2026-11-24 核对现状 | 裁决／后续 |
|---|---|---|
| retained PG **运行时责任**：`/private/tmp/v25-m0-pg-9vt2fhf` 与变体 `/private/tmp/v25-m0-pg-9vt2qfhf` | `observed absent / cleanup provenance unknown`。E0 同时点复核两个精确拼写的目录、postmaster、socket、lease 候选及关联进程持有者均未见；没有据此推断清理者、清理时间或历史 cleanup 成功 | 按 OQ1 仅关闭该运行时责任行；不触碰另一 retained runtime，不改变 PID369/PID926 与 qid1907/r18f 的独立责任。私有证据 `prompt-exports/v25-b1-e0-20261124-33121b607070/`：`oq1-test-e.txt` SHA-256 `35de1df649cdec376765a82d363d32f01c15ec5aa5daae2dc6d0ebbef173be3f`、`oq1-ps-correlated.txt` SHA-256 `dec6de856b9869ba9b36579ab059d7482de4e2c3479349c5c79007dbbd81915b`、`oq1-lsof.txt` SHA-256 `c1944aea993bc452155054acc7acaf7d2b7ee53ab821e7382644ca5989546c63` |
| retained PG **证据责任**：上述具名目录的 PG 日志与 lease 历史 | `referenced directory absent, not reproducible`；当前缺席不能取回历史日志或证明原清理链 | 作为证据损失保留，不关闭、不写 cleanup PASS；如后续发现删除系未授权且承载未归档证据，另立事件记录 |
| PID369 UNKNOWN / PID926 birth-reuse | 责任登记未闭 | 保持原责任，不由 OQ1 或 B1 PASS 批量销账 |
| qid1907 当次完整 identity / r18f 原始异常链 | 历史未知 | 保持历史未知，supersede 后不再追查 |
| `test_b1_helper_identity.py` 的 A 窗 tracked 修改 | 当前文件 24,110 B，SHA-256 `636235072b0abe8e8c8215aec73fd135785ba7ae1e441f1f1d09052ffd93e66d`；当前 diff SHA-256 `0667fa2ddf678743c4b406ef037c86131df022d6ca4144af76f73640f0e679e7`。11/23 较早执行记录为 0 runs／0 cases／exit=null；11/23 11:50 UTC 的后续 fresh 回执为 exit 0、59/59，且 `full.before.json`／`full.after.json` 均绑定同一文件 SHA。两时点观察均保留，不再视为字节矛盾 | 按 OQ2 **无条件保史**：私有 diff 已存于同一 E0 证据目录；只有 owner 明确批准后，才按仅此路径做 `v25:` WIP-preservation commit。可选独立观察实跑延至 E3，结果不 gate 保史、不构成 B1 义务。若 diff 含凭据或越出该文件，则只留私有副本不提交 |

## 6. 生效与后续

1. 用户签署本文 → 新设计文档生效 → 按设计文档 §11 顺序实施（薄 runner 与真实回放 → 五类负控及 native/mutant 预检 → 逐路径退役 → 同身份 manifest 双 seed L2 → receipt → 本文 B1 PASS 注记与文档收尾）。
2. `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md` 与 deviation ledger：旧 B1 条目标注 `closed_by_supersede:本文`，此后按新合同口径登记；历史行不删除。
3. 未来里程碑测试全绿后按 AGENTS.md 逐路径提交（沿用 M0 先例：本地 `v25:` commit，按用户授权决定是否 push）；签署、历史、helper WIP 与 closeout 四个本地提交须分别取得总计划 E0 的明确路径批准，本文签署本身不授权暂存、commit 或 push。

## 7. 新合同 B1 PASS 注记（独立结果条目；2026-11-25）

- **B1_PASS_NEW_CONTRACT 成立。** 按设计文档 §11 顺序完成逐路径退役与同身份 manifest 双 seed 冻结 L2 后，2026-11-25 以 owner 单次授权执行一次完整 `--phase l2 --seeds 0,25` 并通过。唯一单行 receipt：`prompt-exports/v25-b1-wi4-closure-l2-20261125-01/receipt.json`，SHA-256 `9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986`；`b1_acceptance=true`，exit 0，359.96s（两 seed 合计预算 ≤1800s）。执行所绑 candidate build record=`prompt-exports/v25-b1-wi4-closure-candidate-prepare-20261125-01/build-record.json`（SHA-256 `956ac01051032730d8e450c75885d251a7b0a2f69d70888b387021841302c38e`）；identity manifest=`v25/gate/b1_identity_manifest.json`（SHA-256 `472b98f1b4cfda2c7c20b6ac395cf23288c9706b00dab5efa0709b6ccba8b002`，341 项有序输入身份含五个回归工件 pin）；实施计划正本冻结字节 `0393cb606d6f24ff83894c8bff87cc796dbc85d5b5286c97bf1b48039334eed0`。
- receipt 独立读回核验要点：单行 JSON+LF 读回一致；四次身份快照数值相等（HEAD `6f01f0c…`）；seed 0 与 seed 25 各完整执行 6,634 语料 + 30 golden + 42 H + 6 overlays + 3 mutants + native 19+3 + 五类负控，双 seed 语义与判定摘要相等（stable digest `f82e3dc4abfef38673035b9a796238fdd05985035cae13bc6758e64e0fb948b6`，448 个响应文件互异且无原始响应保留）；六 overlay 全部 `CLOSED_NEW_CONTRACT`、无 PENDING 证明；counts 精确（corpus=6634、golden=30、commands=511=7 build+504 seed、harness self-tests=41）；最终证据 8,563,542 字节 ≤512MiB，scratch 全部回收，`first_error=null`。
- **不回写任何历史结果。** 旧合同 FULL1 FAILED 保持不变；旧 `v25/gate/b1_execution_plan.json` 的 `b1_acceptance=false` 保持其历史语义，与本新合同 receipt 分属两个合同域，无旧证书迁绑；§状态行（S:3 签署事实）一字不动。
- **M1 仍 INCOMPLETE。** B1 通过 ≠ M1 完成；B2/B3/C1–C5/G 各自 L2 冻结门与 G 收口仍待（设计文档 §8）。
- 本注记为 S 的独立结果条目；收尾 blob 核验、README/matrix/ledger/Result 与唯一 closeout 提交按实施计划 E6 另行执行，本文不因 B1 PASS 授权任何暂存、commit 或 push。
