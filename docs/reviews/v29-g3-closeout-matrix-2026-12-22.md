# V29 G3 full-scope closeout matrix

日期：2026-12-22。基线：当前 HEAD `002bfc4` 的本轮工作树（D-G3-01 A/B acceptance、已实测的 R2/F7 clock repair、additive schema_v3 / migration 10 / `g3v2` profile、approval/expiry、compensation/not-sent/visibility、absent-record not-sent CAS 生产语义，以及 14 条 required vector-runner pass evidence）。

性质：收口清单，不是新的 gate 证据。每条区分 **required / deferred / non-claim**；只有 required 行全部满足，且最终证据在同一冻结字节上复跑通过，才能声明原计划 full-scope G3 收口。

## 1. 当前判定

- D-G3-01a/01b：**accepted**。trusted-path custody 与 failure-monotone export 合同已关闭。
- 现有回归：当前工作树实测 `24 gates / 1048 cases`，aggregate `19/19`；G3-S5 registry `131`（原 100），PostgreSQL ledger `24`（原 13），native owner `33`、permit `123`、export `74`、mutation audit `171 cases / 80 registered mutants killed / 4 accepted residual`，其余 focused counts 不变。独立 gate `v29/tests/test_g3_schema_v3.py` 实测 `393` cases，但尚未加入主 regression、不计入 1048。G1 execution SHA 不变，G2 `8/2585` 行为证据通过。
- R2/F7：独立复核对 clock repair 给出**限定 accept**。该 accept 只适用于 private trusted-clock contract；`1000 ppm` 最大速率差、bounded horizon 内 database clock **no forward step**、以及 lease provenance 都是合同 premises，不是被证明的 universal guarantee。
- 整体 G3：**尚未收口**。现有 gates 绿色不等于原 stage plan 已完整交付。
- 4 条 residual dispositions：已由 D-G3-01 独立复核接受；不是本轮 full-scope 收口阻塞，但不得改写成“全部行为均有 witness”。

## 2. Required rows

| id | 条件 | 当前状态 | 完成标准 |
|---|---|---|---|
| GC-01 | D-G3-01a/b accepted | **pass** | `47d330b` / `cf488ec` 已记录 A/B accept |
| GC-02 | S0–S8 gates 全绿 | **pass at baseline** | 最终字节上重跑 `24 gates` 全绿；当前 baseline 为 `1048 cases`，新增 gate/case 数同步 |
| GC-03 | frozen G1 behavior 与 G2 behavioral evidence 保持 | **pass at baseline** | G1 SHA `f931811e…`；G2 `8/2585` + role audit `4565` 且 `g2_accept=pass` / `g2_evidence=pass`。root `v29/migrations.py` 是 contract v2 明确允许的 controlled catalog/profile exception；fresh G2 evidence digest 可随该源码变化但行为门禁必须通过。**不得再声称所有 bound source bytes 或 fresh evidence digests 完全不变** |
| GC-04 | R2/F7 conservative action-edge clock | **pass（限定 private trusted-clock contract）** | op32 使用 millisecond ceiling；RTT/post-finish/rate margin 全部进入 checked upper bound；freshness 用 rate-adjusted total age；equality/first-overdue/overflow 有确定性证据；针对性 mutants 全 killed。`1000 ppm` rate premise、no-forward-step premise 与 lease provenance 是合同前提，不是 universal clock/lease guarantee |
| GC-05 | OA/ES vector-bound execution | **in progress / partial** | 第一阶段合同前置已建立；第二阶段落地 additive schema_v3 / migration 10 / `g3v2` profile 的 SQL 核心语义；第三阶段首批 5 条 ES vector-bound lanes 已有独立 append-only result documents；第五阶段 3 条 approval/expiry lanes（`OA-ADMIT-001`、`OA-ADMIT-REPLAY-001`、`OA-EXPIRY-001`）已 pass；`OA-APPROVAL-001` 的 revoke/boundary 行锁顺序证据已执行，但 assertion index 2 的 commit-visibility Request unknown 没有真实 caller-side witness，按 fail-closed 规则记 `not_run`。第六阶段已实现 compensation terminal writeback、compensation identity reuse refusal、`mark_not_sent` durable reread、classify/reconcile durable-fact 分类与 ledger `known_not_sent` 分派，但 `OA-COMP-NOTSENT-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-VISIBILITY-001` 仍 `not_run`；第七阶段 3 条 crash-window lanes 已执行：`OA-VISIBILITY-001` pass，`OA-COMP-NOTSENT-001` 与 `OA-CLAIMED-NO-BOUNDARY-001` 各只有一条当前写集无法真实证明的 required assertion 保持 `not_run`；第八阶段 `ES-BOUNDARY-001` 与 `ES-OUTCOME-001` 两条 V25 ledger/owner vector lanes 已 pass；第九阶段已实现 absent-record not-sent CAS production semantics partial；第十阶段 `ES-CLAIM-CAS-001` 与 `OA-CLAIM-CAS-001` 两条真实双连接/PostgreSQL row-lock barrier vector lanes 已 pass；第十一阶段 `ES-RETRY-001` ledger-key-only/no-wire-field retry-policy vector lane 已 pass，合计为 14 条 required lanes pass、7 条 required lanes `not_run`。unconfirmed-commit 的 caller-side unknown 分层证据只有 OA-APPROVAL-001 内 honest `not_run` 子证据、不是 SQL/vector witness；operator authoritative-reread/cancel interaction、restore checklist/dispatch-reopen vector 语义均未关闭，GC-05 **不得判 pass**。完成标准仍是 21 required 有实际 assertion/forbidden/io/write evidence，2 deferred 不 silently drop |
| GC-06 | native real process execution | **open** | vendored `ProcessInvokeExecutor` 进入 `v29_owner_execute`；typed descriptor/args 与 durable identity/digest 绑定；external IO 前 IDLE；最多一次 spawn；unknown 不重放 |
| GC-07 | durable ToolResultRecord lifecycle | **open** | guard-local append/fsync → PG pending promotion → settle 同事务 settled；crash recovery 不重跑；digest mismatch quarantine/debt |
| GC-08 | V25 settle → Cordis settlement/projection | **open** | 真实 Cordis `tool_call` effect 经既有 `advance` writer 进入 terminal outcome；V25 receipt、ToolResultRecord、Cordis effect 的 identity/digest 对齐；unknown 不伪造 success |
| GC-09 | final receipt/evidence binding | **open** | receipt 绑定最终 HEAD/input/environment/artifact hashes、cleanup、vector execution 和完整 regression；写后重读校验；不覆盖旧证据 |
| GC-10 | active docs match actual result | **open** | G3/G3s/G4 matrix、ledger、README、open-issues 不再保留 D-G3-01 open 或 R2/F7 parked 的过期陈述；历史报告不改写 |
| GC-11 | final double run on frozen bytes | **open** | 同一最终提交字节连续两次完整 regression/acceptance 通过；公开报告只含状态、计数、digest |

## 3. Deferred rows

| id | 条件 | 处置 |
|---|---|---|
| GD-01 | `OA-CANCEL-001` | deferred to G4/G8；manifest 明确 `not_applicable_for_g3` |
| GD-02 | `OA-RESTORE-001` | deferred to G8；manifest 明确 `not_applicable_for_g3` |

## 4. Binding non-claims

以下不是待修 bug，不得借 full-scope closeout 扩大声明：

- 不抗同进程恶意代码或 hostile native caller。
- 不保证 exactly-once external effect；unknown 不等于 rollback。
- 不证明 cross-process/cross-host permit minting 或全局唯一性。
- 不抵抗 privileged SQL writer。
- 不证明 live provider/network IO；process gate 只使用本地受控 helper。
- 不证明独立 lease provenance；lease 仍是 private trusted input。
- 不证明 universal clock agreement、跨时钟域一致或任意部署下的时钟速率/步进性质；`1000 ppm` 与 no-forward-step 仅是 private trusted-clock contract 的 premises。
- 不声称 Windows/Linux/multi-host；当前 native/live lane 是 macOS POSIX。
- 不自动推出 G4/G5–G8 readiness。

## 5. 实施顺序

1. ~~**GC-04**：保守时钟修复与独立复核~~ —— 已在 private trusted-clock contract 内限定通过；不得扩大成 universal clock/lease provenance claim。
2. **GC-05 contract 前置**：先建立 vector freeze-amendment manifest，统一 disposition/replay/canonical-byte 语义，再实现 lanes。
3. **GC-06**：真实 native process 接入。
4. **GC-07**：durable ToolResultRecord。
5. **GC-08**：Cordis projection。
6. **GC-09/10/11**：证据绑定、文档同步、最终双跑。

## 5.1 GC-05 第一阶段状态（2026-12-22）

本阶段只完成 contract 前置，不构成 vector execution evidence：

- successor contract：`v29/exec/g3_contract_v2.json`；`v29/exec/g3_contract_v1.json` byte-preserved，v2 记录其 SHA-256。
- freeze-amendment manifest：`docs/reviews/v29-g3-oa-es-vector-freeze-amendment-v1.json`；23 行 OA/ES vector 全部登记，21 required / 2 deferred。
- fail-closed 静态验证：`v29/g3_contract_v2.py` 与 `v29/tests/test_g3_contract_v2.py` 覆盖 digest/file SHA/ID/binding/deferral/v1 lineage 负例。
- 明确非声明：未实现 vector lanes，未修改 SQL/ledger/native，未改变生产语义，GC-05 仍为 **in progress / partial**，不是 pass。

## 5.2 GC-05 第二阶段状态（2026-12-22，partial）

本阶段只实现 successor contract 的 PostgreSQL/profile 核心语义，不构成 OA/ES vector execution evidence，也不声明 GC-05 pass：

- additive migration version 10：`0010_exec_obligation_contract_v2`，`depends_on=(8,)`，绑定 generated `v29/exec/schema_v3.sql`；`g3v2` profile 为 `1,2,3,4,5,7,8,10`，legacy `g3`/`g4` 与 version 6 reserved hole 保持不变。
- composer：`tools/compose_exec_schema.py --check` 同时校验 legacy schema_v2 bytes 与 schema_v3 source/generated/manifest binding；generated 文件未手改。独立 gate `v29/tests/test_g3_schema_v3.py` 在第二阶段时为 199 cases，尚未加入主 regression；第四阶段当时为 315 cases。root `v29/migrations.py` 仅含 contract v2 明确允许的 controlled catalog/profile exception；fresh G2 evidence digest 可随该源码变化，验收口径是 G2 行为门禁继续通过，而不是所有 bound source bytes/fresh digest 字节不变。
- SQL v3：保留 step-0008 legacy 表/函数；新增 `obligation_receipts_v2`、strict canonical renderer/validator、v2 response/refusal helpers，并替换 18 个同签名入口。strict validation 在 jsonb normalization 前拒绝 duplicate/order/whitespace/float/exponent/unsafe integer/alternate escape/lone surrogate/invalid UTF-8；payload digest 使用 strict canonical payload bytes。
- replay identity 已按 `(session_user,request_key,method,strict payload digest)` 实现于 receipt-bearing 写入/operator/restore admission；exact replay 无新增写入且 replay bytes byte-stable；method/payload mismatch 为 conflict zero-write；stale generation/invalid state 为 stale zero-write；malformed/policy/not-found/permission refusal 只有 `{v,ok,error}`。`obligation_get` 是 read-only authoritative reread：返回 committed v2 response、不写/不占 request receipt，同一 request_key 后续仍可被 writing method 使用；operator/restore 已不再返回 legacy v1 shape，成功 admission 使用 v2 committed/replay receipt。
- `v29/exec/ledger.py` 仅适配 v2 committed response/obligation shape；clock、transaction boundary、ledger semantics 未改。
- 截至第二阶段明确未关闭：`start_compensation` 仍无 approval admission implementation，因此 `approval_invalid_after_admission` 不得伪造；operator authoritative reread/cancel-intent interaction 与 restore checklist row/dispatch reopen 语义属于 OA-RESTORE/OA-CANCEL vector lanes，未由本阶段关闭；unconfirmed commit 的 `unknown` 属于调用侧 commit visibility/vector lane 证据，不在本 SQL 阶段声明；21 条 required OA/ES vector lanes 均未执行。operator/restore 在本阶段只有 SQL admission shape/replay 核心证据，不得声称对应 vector 语义关闭。GC-05 仍为 **in progress / partial**。

## 5.3 GC-05 第三阶段状态（2026-12-22，partial）

本阶段新增 vector-bound runner 骨架与首批 5 条可复用 ES lanes。它是首批 vector execution evidence，不是 GC-05 pass，也不改变 2 条 deferred rows 的 `not_applicable_for_g3` 处置：

- runner/evidence：`v29/g3_vector_runner.py` 重读 freeze-amendment manifest、frozen ES/OA family bytes与 G0 vector digests；unknown/missing/duplicate/digest/family-SHA 不符均 fail closed。`v29/g3_evidence.py` 仅 additive 增加 per-vector result schema/digest/validation/O_EXCL 0600 append-only writer；不改既有 receipt/coverage schema。
- 真实入口：`ES-CANON-001` 与 `ES-VERSION-001` 从 frozen `v29.g1_vector_runner.run_closed_vectors()` 的真实 execution document/result/digest 提取并绑定，不手写重测冒充。`ES-CONFLICT-001`、`ES-REPLAY-001`、`ES-STALE-001` 在真实 PostgreSQL 18 scratch cluster 中应用 `g3v2` chain `1,2,3,4,5,7,8,10`，只经 `v29_exec.obligation_*` schema_v3 公共入口探测。
- 实测 gate：`v29/tests/test_g3_vector_runner.py` 通过 `229` cases；23 条 result documents 的状态分区为 `pass=5`、`fail=0`、`not_run=16`、`not_applicable=2`。公开 projection 只含 compact status/count/digest，不含 payload/receipt/database/socket/request_key。证据目录 `v29/.scratch/g3-vectors/test-g3v-53b7c895c83341d8bee6f46098a0cbed/` 为 0700，23 个 vector files 为 O_EXCL/0600；同 `run_id` 重跑被拒绝且旧证据 bytes 不变。summary digest：`e2170b73a7766bc9a2ac47ed3b75e617e592fada5e3c98e5d7f504030ea2916a`。
- 首批结果摘要：`ES-CANON-001` pass / `1d8d65f554a7ca9072585fd57754826925cef888f14be68c599fac016e4eb94e`；`ES-VERSION-001` pass / `3f69c148d523d872e51a7076ad7144547b1b1ddd26d53d26f64777008428a722`；`ES-CONFLICT-001` pass / `d6002b0eafd639b3bacff634226830211010fb3c6a591ed05f1ce553cc2ae507`（observed `conflict` + `request_conflict`）；`ES-REPLAY-001` pass / `426bead9a38f177ef15be042e624500aef3d8143c4db73edea6a5fe6fbd631bd`（observed `replay`）；`ES-STALE-001` pass / `b39c1a515dbf92053c2130a96522dbd58c85114c7d502ed4a6bb9a0528c5897d`（observed `stale` + `stale_generation`）。三条 SQL lanes 的 narrow write windows 均观测 zero row/content write；external IO observed count 均为 0。exact replay repeated bytes byte-exact；cross-principal probe不返回 replay。
- manifest 状态边界：当前工作树**未**把 freeze-amendment manifest 中首批 binding 的 `implementation_status` 改写为 `implemented`。原因是 active `v29/g3_contract_v2.py` fail-closed validator 对非 G1 rows hard-pin `planned_not_implemented`、对 G1 reuse rows hard-pin `g1_passed_g3_reuse_planned`，而本轮写集禁止改 contract v2/validator；直接改写 manifest 会使 `v29/tests/test_g3_contract_v2.py` 变红。该事实是 manifest/contract 版本边界，不是首批 lane evidence 缺失。vector digest、required 分类、family SHA 与 frozen G0 bytes均未改。
- 截至第三阶段仍未实现/未关闭：其余 16 条 required lanes（见 GC-05 row）仍 `not_run`；`approval_invalid` admission、unconfirmed-commit `unknown`、operator authoritative-reread/cancel interaction、restore checklist/dispatch-reopen vector semantics 未关闭。第四阶段仅补上了 approval 生产 SQL 语义（见 §5.4），这些 vector lanes 仍不是 pass；GC-05 仍为 **in progress / partial**。

## 5.4 GC-05 第四阶段状态（2026-12-22，approval semantics partial）

本阶段只把 OA approval/expiry 的生产 SQL 语义纳入 additive schema_v3，为后续 vector lanes 提供真实入口；它**不是** OA vector execution evidence，不改变 freeze-amendment manifest 中任何 vector row 的状态，也不声明 GC-05 pass：

- `v29_cordis.approval_issue/approval_get/approval_revoke` 在 step-0010 内替换为生产入口，保留 frozen bytea signature、`v29_cordis_executor` owner、SECURITY DEFINER、`v29_cordis, v29_exec, pg_catalog` search_path 与 `v29_operator` execute grant；内部 helper 与三个入口进入 composer manifest 的 `cordis_approval_functions` inventory。请求仍用 strict canonical `v29-exec-seam/v1` envelope；issue/revoke 使用 `(session_user,request_key,method,payload_digest)` v2 receipt/replay identity，get 是 receiptless authoritative reread。approval 绑定 run/obligation/policy，`approval_ref` 格式为 `v29-approval:<uuid>`，默认 `expiry_ms=900000`。
- `approval_revoke` 与 boundary consumption 在同一 `operator_approvals` 行写锁上串行并持锁到事务结束。revoke-first 的后来 boundary 在持锁检查点看到 revoked 并零写；boundary-first 的后来 revoke 返回确定 `already_crossed`，不撤销 boundary。commit 是否可见仍属于调用侧 request-unknown 分层，SQL 不伪造 unknown。
- `obligation_mark_boundary_committed` 对 `approval_required=true` policy 强制要求 `approval_ref`，对 `approval_required=false` policy 保持可选但提供时同样验证/消费：锁定 obligation 与 approval 后验证 run/obligation/policy binding、未撤销、检查点未过期，然后在同事务写 boundary 并写 `consumed_boundary_ref`。wrong binding/revoked/checkpoint-expired/already-consumed 是 zero-write `approval_invalid` refusal；检查通过后、COMMIT 前墙钟到期不重新判决，已通过检查的 boundary 可以提交。
- `obligation_start_compensation` 对 `approval_required=true` policy 要求 live bound approval。missing/revoked/expired/wrong-binding approval 在尚有 admission 预算时，于同一事务写 compensation attempt、消耗既有 3 次/5min 预算、写 `ok=false,error.code=approval_invalid,disposition=committed` receipt；原 obligation state/generation 不变，不消耗 execute attempt。exact replay 不插第二行、不二次扣预算。payload policy mismatch 仍为 zero-write `policy_mismatch` refusal，invalid state 仍为 contract-v2 stale zero-write。
- 实测 focused evidence：`.venv/bin/python v29/tests/test_g3_schema_v3.py` 通过 `315` cases；覆盖 issue/get/revoke、issue/revoke exact replay、两种方向行锁顺序、boundary checkpoint expiry、approval_invalid atomic attempt/budget/receipt、exact replay、missing-required boundary、optional-policy supplied approval、wrong binding、policy_mismatch 与 zero-write negatives、approval entrypoint owner/search_path/grants。该 gate 仍是 independent focused gate，未加入主 regression，不计入 `1037`。
- 明确未关闭：`OA-ADMIT-001`、`OA-ADMIT-REPLAY-001`、`OA-APPROVAL-001`、`OA-EXPIRY-001`、`OA-EXPIRY-002` 及其余 required OA/ES lanes 仍 `not_run`；contract-v2 `approval_invalid_after_admission` 的生产 SQL 语义已具备，但其 vector-bound evidence 未执行；动作紧前检查点、unconfirmed-commit `unknown` 分层证据、operator authoritative-reread/cancel interaction、restore checklist/dispatch reopen 均未由本阶段关闭。不得把上述 SQL semantics 解读为任何新增 vector lane pass。GC-05 仍为 **in progress / partial**。

## 5.5 GC-05 第五阶段状态（2026-12-22，approval/expiry vector lanes partial）

本阶段新增 4 条 OA approval/expiry vector-bound lanes 的真实执行证据，但只关闭其中 3 条 vector lanes；`OA-APPROVAL-001` 因缺少 commit-visibility unknown witness 保持 `not_run`。GC-05 仍为 **in progress / partial**，不是 pass：

- runner：`v29/g3_vector_runner.py` 的 `IMPLEMENTED_VECTOR_IDS` 现为 9 条（首批 5 条 ES + 本批 4 条 OA）。本批 lane 在真实 PostgreSQL 18 scratch cluster 中应用同一条 `g3v2` migration chain `1,2,3,4,5,7,8,10`，不使用 mock；obligation/boundary/compensation 走 `v29_exec.obligation_*` 生产入口，approval issue/revoke 走 `v29_cordis.approval_*` 生产入口。approval operator principal 为 `v29_operator`，obligation writer principal 为 `v29_obligation_service`。
- `OA-ADMIT-001`：missing / revoked / expired 三条子 lane 均观察到同事务 compensation admission attempt、既有 3 次/5min admission budget 消耗与 `ok=false` / `error.code=approval_invalid` / `disposition=committed` receipt；原 obligation row bytes、debt tables 与 execute-attempt table 不变。write tally 明确区分 pre-observation setup 与 observation window，并为三条子 lane 各保留一个 narrow atomic sub-window；observation 只改变 `compensation_attempts` 与 `obligation_receipts_v2`。
- `OA-ADMIT-REPLAY-001`：首个 `approval_invalid` admission committed 后，同 principal/key/method/payload 重放返回原 receipt、byte-stable replay bytes、零新增 attempt/receipt/budget debit；同 key 异 canonical payload 为 `conflict`/`request_conflict` zero-write；跨 principal 同 key/payload 不 replay 原 receipt。
- `OA-APPROVAL-001`：revoke-first 与 boundary-first 两方向均使用两个真实 PostgreSQL connections 与数据库确认的 lock barrier（`pg_stat_activity` / `pg_locks` / `pg_blocking_pids`）串行。前者后至 boundary 观察 `approval_revoked` 且零 boundary/consumption；后者后至 revoke 为 committed `already_crossed`，boundary/consumption 不撤回。但 assertion index 2 要求 commit 不可见时遵循 Request unknown；当前没有真实 caller-side lost-ACK/unknown witness，因此该 index 为 `not_run`，整条 vector result 为 `not_run`。lane 只保留 caller-side `not_run` 子证据与 `fabricated_unknown=false`，明确不以该布尔值充当 unknown 证据。
- `OA-EXPIRY-001`：checkpoint-expired 子 lane 先由独立连接持有同一 approval row lock，再用数据库时钟确认 expiry 后释放，后至 boundary 为 `approval_invalid`/`approval_expired`，obligation/debt 不变、approval 未消费。pre-commit expiry 子 lane 在 checkpoint pass 后、COMMIT 前用数据库时钟确认 expiry，boundary 仍可提交；不使用固定 sleep 猜测。
- 全覆盖边界：`OA-ADMIT-001`、`OA-ADMIT-REPLAY-001`、`OA-EXPIRY-001` 的 frozen assertion/forbidden indices 均无 missing；`OA-APPROVAL-001` 只有 index 2 缺失并因此整条 `not_run`，这是刻意的 fail-closed 结果。4 条 lane 的 external IO observed count 均为 0。write tally 均显式区分 setup（`excluded_before_baseline`）与 observation window；`none_additional` lane 实际 zero write，`not_pinned`/`one_transaction` lanes 只按各自 vector expectation 判定，不把 setup writes 混入 observation delta。
- 实测 gate：`v29/tests/test_g3_vector_runner.py` 通过 `250` cases；23 条 result documents 状态分区为 `pass=8`、`fail=0`、`not_run=13`、`not_applicable=2`，summary digest `f38fe742fd8bd4e0b8697700a4633cf8bc5bf549295c3754b8b19651a2d901ab`。同轮独立复跑：`v29/tests/test_g3_schema_v3.py` 通过 `315` cases；`v29/tests/test_g3_contract_v2.py` 通过 `40` cases。
- append-only evidence：`v29/.scratch/g3-vectors/test-g3v-7cd536cc122d495cbaf0a3978fca34b5/`（0700，files 0600）。4 条 digest：`OA-ADMIT-001` pass / `3c1d58fdfc3aa3bb36abed1b55927081636ee251fa91e1cb61832120b5fb6b3a`；`OA-ADMIT-REPLAY-001` pass / `53668a0f9fbf82043a30e9353b87dc47cf866ce9b17ba082e1355696e3e23546`；`OA-APPROVAL-001` **not_run** / `af0369c1d61cac208e2cf20229e43694ff615b9feb9eac05b5eb63a912b74d15`；`OA-EXPIRY-001` pass / `f8707667bf7de313f7bf515e0f953e467c996dab063a4f5738cfeea1c5a5cc7d`。
- 仍未关闭：13 条 required OA/ES lanes（`ES-BOUNDARY-001`、`ES-CLAIM-CAS-001`、`ES-OUTCOME-001`、`ES-RETRY-001`、`ES-RETRY-002`、`ES-RETRY-003`、`ES-UNKNOWN-001`、`OA-APPROVAL-001`、`OA-CLAIM-CAS-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-EXPIRY-002`、`OA-VISIBILITY-001`）仍 `not_run`；caller-side unconfirmed-commit unknown 仍未形成独立 SQL/vector witness；本节证据不改变 freeze-amendment manifest、contract、SQL、历史报告或 2 条 deferred rows 的处置。

## 5.6 GC-05 第六阶段状态（2026-12-22，compensation/not-sent/visibility production semantics partial）

本阶段只把 `OA-COMP-NOTSENT-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-VISIBILITY-001` 所需的部分生产 SQL/ledger 语义落到 additive schema_v3 与 PostgreSQL ledger adapter，为后续 vector lanes 提供真实入口；它**不是** vector execution evidence，不改变 freeze-amendment manifest 或 vector result rows，不声明任何新增 vector lane pass，也不声明 GC-05 pass：

- compensation 三个终态入口（`mark_compensated`、`mark_compensation_failed`、`mark_compensation_not_sent`）在 obligation CAS 的同一数据库事务内定位当前唯一 open compensation attempt，并原子写回该 attempt 的 terminal state 与 `settled_at`。零个或多个 open attempt 是 stale zero-write comparison outcome；原 execution record、immutable effect binding、committed boundary 与 open debt snapshot 不被这些入口改写。重复 terminal request 仍走既有 receipt replay；并发不同 terminal marks 由 obligation row lock/CAS 串行，只有一名胜者。
- `start_compensation` 继续要求独立 compensation identity：`compensation_execution_id` 等于原 `external_execution_id`，或已经存在于 `v29_exec.execution_records`，均为 zero-write `invalid_args` refusal；不会插入 admission attempt、扣预算或写 receipt。
- `mark_not_sent` 在 obligation CAS 同事务重读 `execution_records`、`dispatch_boundaries`、`evidence_index`：仅当选定/唯一 attempt 是 `CLAIMED`，或已经是 `SETTLED` + `known_not_sent`，且无 boundary、存在 `visibility='visible'`、`observation='known_not_sent'`、`boundary_id IS NULL` 的证据，同时没有 contradictory/unreadable evidence 时才允许 `resolved_not_sent`；缺失、boundary 已存在、证据不可读/矛盾或 attempt 集合歧义均为 zero-write refusal，不伪造 not-sent。
- `classify_visibility` 与 `reconcile_orphan` 不再依赖 `visibility_unknown` 自环：两者在同一事务内依据 durable execution/boundary/evidence 产生 `resolved_not_sent`、`boundary_committed` 或 `unknown`，并仍经 `obligation_transitions` 闭矩阵显式校验；不可读或歧义事实只产生 honest `unknown`，不做外部 IO、不猜 not-sent。step-0010 用上述生产转移替换 classification self-loop/backward edge、visibility_unknown 直接补偿猜测、compensation_not_sent 死路以及跳过 boundary/executing/evidence_ready 的 legacy lifecycle bypass edges，闭矩阵基数保持 36。operator reconcile 的 contract-v2 response/receipt shape 未改。
- `PermitSqlAdapter.record_outcome` 对 `known_not_sent` 不再调用 `mark_evidence_ready`；pre-dispatch execution 保持 `CLAIMED`，obligation generation/state 不前进。`settle` 按 outcome 分派：`known_not_sent` 调 `mark_not_sent`，其他 outcome 仍调 `mark_settled`；clock、transaction ownership、receipt replay 与 no-external-IO-in-transaction 边界未改。
- 实测 focused evidence：`python3 tools/compose_exec_schema.py --check` 通过（step digest prefix `47d9abc62496aaba`）；`.venv/bin/python v29/tests/test_g3_schema_v3.py` 通过 `368` cases；`.venv/bin/python v29/tests/test_g3_pg_ledger.py` 通过 `24` cases。schema gate 覆盖三个 compensation terminal states、zero/multiple open attempt zero-write、并发唯一胜者与 exact replay、原 execution/effect/boundary/debt snapshot 不变、两类 compensation identity reuse refusal、mark_not_sent 正负例、classify/reconcile 三分类与 out-of-matrix zero-write。pg ledger gate 覆盖 claim CAS → visible pre-dispatch evidence/outcome receipt → settle → `resolved_not_sent` 全链与 settle replay。
- 明确未关闭：上述三条 OA vector lanes 仍 **not_run**；本节只是 production semantics partial，不是 vector-bound evidence。`OA-APPROVAL-001` 的 caller-side unconfirmed-commit unknown、所有其余 required OA/ES lanes、operator authoritative-reread/cancel interaction、restore checklist/dispatch reopen、native real process execution 与 GC-06..GC-11 均不因本节关闭。

## 5.7 GC-05 第七阶段状态（2026-12-22，crash-window vector lanes partial）

本阶段新增 3 条 OA crash-window vector-bound lanes 的真实执行证据，但只关闭其中 `OA-VISIBILITY-001`；另外两条各有一个当前生产写集无法证明的 required assertion，按 fail-closed 规则保持 `not_run`。GC-05 仍为 **in progress / partial**，不是 pass：

- runner：`IMPLEMENTED_VECTOR_IDS` 现为 12 条（5 条 ES + 7 条 OA）。三条新 lane 均运行于同一真实 PostgreSQL 18 scratch cluster 的 `g3v2` migration chain `1,2,3,4,5,7,8,10`；不使用 mock。obligation/compensation/classification 走 `v29_exec.obligation_*` 生产入口，operator reconcile 走 `v29_exec.operator_obligation_reconcile`，V25 claim/evidence/outcome/settle/boundary 走 `PermitSqlAdapter` 生产 ledger adapter。write tally 明确区分 setup 与 observation window；三条 lane external IO observed count 均为 0。
- `OA-COMP-NOTSENT-001`：seed 原 execution（`DISPATCHED` + committed boundary）、open V25 debt、Cordis effect/open compensation debt 快照后，经 `mark_unknown` → `start_compensation` → `mark_compensation_not_sent` 观察到唯一 open attempt 原子终态、obligation `compensation_not_sent`、原 execution/effect/boundary/debt 快照不变。budget 内 reentry committed；三次完整 compensation cycle 后第四次 admission 为 `policy_mismatch` / `compensation budget exhausted` 零写；原 execution identity reuse 为 `invalid_args` 零写。frozen assertion indices 0–4 与全部 forbidden probes pass。index 5 要求预算耗尽的 compensation path 使 run 进入 `blocked_unknown`，但 obligation write set 尚未接入该 Cordis run transition（独立 runtime refresh primitive 未与此 path 联动）；runner 记录 explicit `not_run` 子证据，`fabricated=false`，不做 synthetic run write，因此整条 vector 为 `not_run`。
- `OA-VISIBILITY-001`：unreadable evidence 经 `mark_visibility_unknown` → `classify_visibility` 到 honest `unknown`；missing evidence 经 `reconcile_orphan` 到 `unknown`；没有 boundary/outcome/settle/compensation 写入或外部动作。缺 positive readable evidence 的直接 `mark_not_sent` 为 zero-write `invalid_state`。operator reconcile 缺 `evidence_ref` 为 zero-write `invalid_args`；携带 durable `evidence_ref` 后，后续 authoritative reread 将 readable-boundary 控制分类为 `boundary_committed`、no-claim 控制分类为 `unknown`。全部 5 个 assertions 与 3 个 forbidden probes pass，vector result **pass**。
- `OA-CLAIMED-NO-BOUNDARY-001`：真实 `PermitSqlAdapter.claim` 先推进 obligation generation CAS，visible pre-dispatch `known_not_sent` evidence 经 `record_outcome` 入账，`settle` 同事务分派 `mark_not_sent`；execution 到 `SETTLED/known_not_sent`，obligation 到 `resolved_not_sent` generation 3。独立控制链证明同一 claim 的另一合法 fence choice 是 `commit_boundary` 到 `boundary_committed`。已有 boundary fixture 的 `mark_not_sent` 为 zero-write `invalid_state`；claim-first 同 generation 竞争由 obligation row lock 串行，claim 胜、后至 `mark_not_sent` 为 `stale_generation` 零写，无第三 fence choice。frozen assertion indices 0–3 与全部 forbidden probes pass。index 4 还要求 Cordis effect projection 到 `not_sent`；GC-08 writer 仍不存在，`V25_OUTCOME_MAPPING` 常量本身不是执行证据，因此该 index explicit `not_run`、`fabricated=false`，整条 vector 为 `not_run`。
- 实测 gate：`v29/tests/test_g3_vector_runner.py` 通过 `269` cases；23 条 result documents 状态分区为 `pass=9`、`fail=0`、`not_run=12`、`not_applicable=2`，summary digest `5442128a341fd3fb9d0c9a3733db15afeba783328f59183b439101d74aee7076`。append-only evidence：`v29/.scratch/g3-vectors/test-g3v-d1cba553fcd746fa9bc54120078f3c6d/`（0700，files 0600）。三条 digest：`OA-COMP-NOTSENT-001` **not_run** / `1f318ad339ecdf51fb1ef9e53845aeab443cd04579ecac7a778f46a2018d3f92`；`OA-VISIBILITY-001` pass / `91639949ffa89d65d4c3fc8b01246e47a204ad60e871e843924abdb5c8f824f9`；`OA-CLAIMED-NO-BOUNDARY-001` **not_run** / `c2d73f8148903b2bda8eb2077ec60745a96f07ef45de952159f33643c8742ff3`。
- 仍未关闭的 12 条 required OA/ES lanes：`ES-BOUNDARY-001`、`ES-CLAIM-CAS-001`、`ES-OUTCOME-001`、`ES-RETRY-001`、`ES-RETRY-002`、`ES-RETRY-003`、`ES-UNKNOWN-001`、`OA-APPROVAL-001`、`OA-CLAIM-CAS-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-EXPIRY-002`。本节不改变 freeze-amendment manifest、contract、SQL、ledger、历史报告或 2 条 deferred rows 的处置。

## 5.8 GC-05 第八阶段状态（2026-12-22，boundary/outcome vector lanes partial）

本阶段新增 `ES-BOUNDARY-001` 与 `ES-OUTCOME-001` 两条 required ES vector-bound lanes 的真实执行证据，两条均 **pass**。GC-05 仍为 **in progress / partial**，不是 pass：

- runner：`IMPLEMENTED_VECTOR_IDS` 现为 14 条（7 条 ES + 7 条 OA）。两条新 lane 运行于同一真实 PostgreSQL 18 scratch cluster 的 `g3v2` migration chain `1,2,3,4,5,7,8,10`；不使用 mock，也不改生产 SQL/ledger/native/contract/manifest。owner lane 使用非 bootstrap login（`GRANT v29_exec_owner`）与真实 `NativeOwnerSession` / `PermitAuthorityTransport`；`record_outcome` 使用同一 typed callback seam 进入 `PermitSqlAdapter.record_outcome` 生产实现。
- `ES-BOUNDARY-001`：positive chain 为 `claim → boundary → second boundary`；第一次 boundary committed 后 durable `dispatch_boundaries` 精确为 1，第二次由 surviving permit 发出 `boundary_write=false` 的 read-only recovery/replay（export code 4 / `Replay`），无第二行。ACK-loss 子 lane 中 lost boundary ACK 为 code 3/`Unknown` 且 durable row 已为 1，后续 recovery 仍是同一 boundary id 的 read-only exact replay。definite pre-commit rollback 子 lane 为 `pre_commit_fault` 零写；重试不重新武装 first-write authority，而是 `missing_outstanding_authority` 继续零写。stale-owner 子 lane 同样 zero-write fail closed。primary write tally 为 `one_boundary`：`dispatch_boundaries +1`、claim 所需 `execution_records +1`，其余 tracked domain writes 为 0；external IO observed count 为 0。
- `ES-OUTCOME-001`：`claim/boundary` setup 后，先 settle 在 visible outcome receipt 不存在时失败为 `Conflict/outcome_receipt_missing` 且 narrow window zero-write；`OP_RECORD_OUTCOME` 随后写入 exactly one visible `outcome_receipts` row、一条 typed evidence row，并把原 execution 推到 `RECEIPTED`，此时无 settle receipt。`OP_SETTLE` 再写 exactly one `settle_receipts` row，引用同一个 `outcome_receipt_id`，不新增/重写 outcome receipt，execution 到 `SETTLED`；exact replay 返回同一 settle facts，独立 narrow sub-window 实测 `write_detected=false`、无第二写。callback order 实测为 `[OP_CLAIM_CORE, OP_BOUNDARY_CORE, OP_SETTLE, OP_RECORD_OUTCOME, OP_SETTLE, OP_SETTLE]`（20,21,23,31,23,23），primary write tally 为 `ordered_single_writers`：`evidence_index +1`、`outcome_receipts +1`、`settle_receipts +1`，其余 tracked domain row-count writes 为 0；external IO observed count 为 0。
- 全覆盖边界：两条 lane 的 frozen assertion indices 0–4 与 forbidden indices 0–1 全部 pass、无 missing。`ES-BOUNDARY-001` result digest `8242d1f96e60536bd14f7ed7733c35808504a00348282b855576fb2fef65c042`；`ES-OUTCOME-001` result digest `204dd9865bee8c66dfc9c91c8be1aec816788be48c4d21f2d8fdbda3ce1a02ed`。
- 实测 gate：`v29/tests/test_g3_vector_runner.py` 通过 `280` cases；23 条 result documents 状态分区为 `pass=11`、`fail=0`、`not_run=10`、`not_applicable=2`，summary digest `94a5c1422db33adba5e48750c33b1a543e5e33f89e372e51fd2511c484897894`。append-only evidence：`v29/.scratch/g3-vectors/test-g3v-e08744f9cacc4934a4a9e2e639c6c31b/`（0700，files 0600）。
- 仍未关闭的 10 条 required OA/ES lanes：`ES-CLAIM-CAS-001`、`ES-RETRY-001`、`ES-RETRY-002`、`ES-RETRY-003`、`ES-UNKNOWN-001`、`OA-APPROVAL-001`、`OA-CLAIM-CAS-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-EXPIRY-002`。本节不改变 freeze-amendment manifest、contract、SQL、ledger/native 生产语义、历史报告或 2 条 deferred rows 的处置。

## 5.9 GC-05 第九阶段状态（2026-12-22，absent-record claim-CAS production semantics partial）

本阶段只把 `OA-CLAIM-CAS-001` / `ES-CLAIM-CAS-001` 所需的 absent-record not-sent CAS 生产语义落到 additive schema_v3，为后续 vector lanes 提供真实入口；它**不是** vector execution evidence，不改变 freeze-amendment manifest、vector runner、result documents、contract、ledger/native 生产代码或 2 条 deferred rows，也不声明这两条 vector lanes pass；runner partition 仍为 `pass=11` / `fail=0` / `not_run=10` / `not_applicable=2`：

- 既有 execution-present 分支保持不变：`mark_not_sent` 仍只在选定/唯一 attempt 为 `CLAIMED`（或 `SETTLED` + `known_not_sent`）、无 boundary、存在 visible pre-dispatch `known_not_sent` 且无 contradictory/unreadable evidence 时允许 `resolved_not_sent`；execution 存在但缺 evidence、boundary 已存在、证据矛盾/不可读或 attempt 集合歧义仍是 zero-write refusal。这些 visible-evidence 条件继续约束 execution-present 分支；absence 分支不得被用来绕过 execution-present 校验。
- 新增 absence 安全分支：仅在 obligation 仍为 `planned`、显式非空 `expected_version` 与持锁 reread 的 generation 精确一致、同一事务已持有 obligation row lock/CAS、`execution_count=0`、无 boundary、且无 restore/owner-generation ambiguity 时，`mark_not_sent` 与 `reconcile_orphan` 才能写入 `planned -> resolved_not_sent`。该 negative fact 与真实 `PermitSqlAdapter.claim` 的首次 claim 共用同一 obligation row linearization point；任一方向获胜后，败方零写且不生成 V25 claim/boundary。
- 当前 restore/epoch 判定刻意 fail-closed：任何已记录 restore epoch 都使 absence 失去 not-sent 证明力；owner incarnation generation 链出现缺口同样构成 ambiguity。此时 `mark_not_sent` / `reconcile_orphan` 是 zero-write `invalid_state` refusal，不把 absence 改写成 `resolved_not_sent`，也不写入 `unknown` 冒充可判定结果。restore checklist reconciliation/dispatch reopen 仍未实现，因此本阶段不声明 reconciled restore 后可重新使用 absence。
- 实测 focused evidence：`python3 tools/compose_exec_schema.py --check` 通过（step digest prefix `e0626efbe95a64cd`）；`.venv/bin/python v29/tests/test_g3_schema_v3.py` 通过 `393` cases；`.venv/bin/python v29/tests/test_g3_pg_ledger.py` 通过 `24` cases；`.venv/bin/python v29/tests/test_g3_contract_v2.py` 通过 `40` cases。schema gate 覆盖 absent-record `mark_not_sent` 与 `reconcile_orphan` 正例、真实 first-claim 两个方向的 CAS 败方零写、stale generation、缺失 `expected_version`、execution 存在无 evidence、boundary 存在、unreadable/contradictory evidence、restore ambiguity zero-write refusal，以及既有 visible `known_not_sent` 证据路径；pg ledger gate 继续覆盖 claim CAS → visible pre-dispatch evidence/outcome receipt → settle → `resolved_not_sent` 全链。
- 明确未关闭：`ES-CLAIM-CAS-001` 与 `OA-CLAIM-CAS-001` vector lanes 仍 **not_run**；本节只是 production semantics partial，不是 vector-bound evidence。`OA-APPROVAL-001` caller-side unconfirmed-commit unknown、其余 required OA/ES lanes、operator authoritative-reread/cancel interaction、restore checklist/dispatch reopen、native real process execution 与 GC-06..GC-11 均不因本节关闭。GC-05 仍为 **in progress / partial**。

## 5.10 GC-05 第十阶段状态（2026-12-22，claim/resolved_not_sent CAS vector lanes partial）

本阶段新增 `OA-CLAIM-CAS-001` 与 `ES-CLAIM-CAS-001` 两条 required vector-bound lanes 的真实执行证据，两条均 **pass**。它们共用同一组物理 race evidence，但分别生成独立 vector result document 与 assertion 映射。GC-05 仍为 **in progress / partial**，不是 pass：

- runner：`IMPLEMENTED_VECTOR_IDS` 现为 16 条（8 条 ES + 8 条 OA）。两条 lane 运行于同一真实 PostgreSQL 18 scratch cluster 的 `g3v2` migration chain `1,2,3,4,5,7,8,10`；不使用 mock transport，也不改生产 SQL/ledger/native/contract/manifest。claim 使用真实 `PermitSqlAdapter` psycopg2 ledger 路径（即 `NativeOwnerSession` 下游同一生产 SQL adapter），`mark_not_sent` 使用 schema_v3 公共入口 `v29_exec.obligation_mark_not_sent`。
- 方向 A（claim first）：真实 `PermitSqlAdapter.claim` 在 COMMIT 前已写入 first-claim intent 并持有 `v29_exec.external_obligations` 同一 row lock/generation CAS；并行连接的 absent-record `mark_not_sent(expected_version=1)` 被数据库确认为 Lock wait。释放 claim commit 后，后至 mark 观察到 generation 2，返回 `stale` / `stale_generation`；winner 终态为 obligation `planned` generation 2、exactly one `execution_records`、zero `dispatch_boundaries`，loser commit window 的全域 row-count/content digest 无变化。
- 方向 B（absent-record not-sent first）：`mark_not_sent(expected_version=1)` 在 COMMIT 前完成 negative-fact 写入并持有同一 obligation row lock；并行连接的真实 first claim 被数据库确认为 Lock wait。释放 mark commit 后，后至 claim 重读到 `resolved_not_sent` generation 2，返回 `Invalid` / `stale_obligation_generation`；winner 终态为 obligation `resolved_not_sent` generation 2、zero V25 execution/boundary，loser finish window 的全域 row-count/content digest 无变化。
- 线性化与零写边界：两个方向都由 `pg_stat_activity` / `pg_locks` / `pg_blocking_pids` 确认 PostgreSQL lock barrier 与正确 blocker pid；linearization point 均为 `v29_exec.external_obligations` row lock plus generation CAS。每个方向恰一胜；败方均无新增 V25 claim、boundary、evidence/outcome/settle/residual-debt/obligation receipt 或 obligation rewrite。external IO observed count 均为 0。write tally 分成 4 个 sub-windows（两个 winner transaction windows 与两个 post-release loser zero-write windows），loser windows 实测 `write_detected=false`。
- 全覆盖边界：两条 lane 的 frozen assertion indices 0–3 全部 pass；两条 frozen forbidden 列表为空，因此 missing forbidden indices 也为空。`OA-CLAIM-CAS-001` result digest `6563117f92c62aab26f2978897b56e056075628e545cffcf69fe5b2feccb08d6`；`ES-CLAIM-CAS-001` result digest `889c74f9785192c219222df27dcd7657b69e414ceda1c3afde3198f412dba273`。
- 实测 gate：`v29/tests/test_g3_vector_runner.py` 通过 `294` cases；23 条 result documents 状态分区为 `pass=13`、`fail=0`、`not_run=8`、`not_applicable=2`，summary digest `5a8ac95365c60c08ff66209274d7ee223b0279e2b3654906c369428545a367a6`。同轮独立复跑：`v29/tests/test_g3_schema_v3.py` 通过 `393` cases；`v29/tests/test_g3_contract_v2.py` 通过 `40` cases。append-only evidence：`v29/.scratch/g3-vectors/test-g3v-6706409fc4b84825aacc2f6b6aa27aa2/`（0700，files 0600）。
- manifest 状态边界：本阶段写集只允许 runner/test/closeout matrix，未改 freeze-amendment manifest 中这两行的 `implementation_status`；该 hard-pin/contract 版本边界与第三阶段相同，不是 lane evidence 缺失。
- 仍未关闭的 8 条 required OA/ES lanes：`ES-RETRY-001`、`ES-RETRY-002`、`ES-RETRY-003`、`ES-UNKNOWN-001`、`OA-APPROVAL-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-EXPIRY-002`。本节不改变生产 SQL/ledger/native/contract、freeze-amendment manifest、历史报告或 2 条 deferred rows 的处置。


## 5.11 GC-05 第十一阶段状态（2026-12-22，ledger-key-only retry-policy vector lane partial）

本阶段新增 `ES-RETRY-001` required ES vector-bound lane 的真实执行证据，状态 **pass**。GC-05 仍为 **in progress / partial**，不是 pass：

- runner：`IMPLEMENTED_VECTOR_IDS` 现为 17 条（9 条 ES + 8 条 OA）。lane 运行于同一真实 PostgreSQL 18 scratch cluster 的 `g3v2` migration chain `1,2,3,4,5,7,8,10`；不改生产 SQL/ledger/native/contract/manifest。native 入口使用非 bootstrap login（`GRANT v29_exec_owner`）、真实 `NativeOwnerSession` 与真实 `PermitAuthorityTransport`；frame/reservation 子证据由离线临时 probe 直接链接并调用仓库内生产 Rust parser/executor 代码，不启动 provider/network，也不把常量检查冒充行为证据。
- 生产入口拒绝：同一 record 的合法 closed v1 retry-policy control 能通过 Rust record parser、进入真实 SQL callback，并因未激活 owner 返回 `Invalid/stale_owner`（control callback count 1）。仅把 retry policy 改为 ledger-key-only/no-wire-field 候选后：exact-shape 候选 `automatic_retry=adapter_inferred`、`new_attempt=dedup_key=ledger_idempotency_key_only;wire_field=none` 返回 export code 1 / `Invalid/malformed_request`；带显式 `dedup_key=ledger_idempotency_key_only`、`wire_field=null` 扩展字段的候选同样返回 `Invalid/malformed_request`。两个拒绝均发生在 ledger callback 前，post-control callback delta=0、transaction delta=0。独立 SQL negative 对同一 exact-shape policy 直接 INSERT `v29_exec.execution_records`，实测 SQLSTATE `23514`、constraint `execution_records_retry_policy_v1`，rollback 后无 row。
- 无新 attempt / reservation / frame closure：该 execution identity 的 `execution_records`、`dispatch_boundaries`、`evidence_index`、`outcome_receipts`、`settle_receipts` before/after 全为 0，attempt 2 row count 为 0；write tally expectation `none` 且 `write_detected=false`、total row delta 0；external IO observed count 为 0。真实 v1 process-frame decoder 对 `operation=acquire` 与 `operation=inspect` 均返回 `operation has wrong constant value`，`invoke` control accepted；真实 `ProcessInvokeExecutor` 在 boundary/record 均为 attempt 2 而 reservation 重用 `v25:<execution>:1` 时返回 `BoundaryExecutionMismatch`，证明 `reservation=v25:<external_execution_id>:<attempt>` 含 attempt 且不是跨 attempt dedup key。
- 全覆盖边界：frozen assertion indices 0–3 与 forbidden indices 0–1 全部 pass、无 missing；forbidden `new attempt` 与 `adapter-inferred automatic retry` 均有真实零写/零 callback 证据。`ES-RETRY-001` result digest `9e947f5578215044a5d5e0e175a57d33a6fefdfc7f6bd96eccd1b6ae8c8a17e4`。
- 实测 gate：`v29/tests/test_g3_vector_runner.py` 通过 `304` cases；23 条 result documents 状态分区为 `pass=14`、`fail=0`、`not_run=7`、`not_applicable=2`，summary digest `232ccc869020ef18a47a77eb832820637823e4c5b4cdefa32d170c001c2d6eac`。同轮独立复跑：`v29/tests/test_g3_schema_v3.py` 通过 `393` cases；`v29/tests/test_g3_contract_v2.py` 通过 `40` cases。append-only evidence：`v29/.scratch/g3-vectors/test-g3v-facc1b65620043758d241b26a39f1dab/`（0700，files 0600）。
- manifest 状态边界：本阶段写集只允许 runner/test/closeout matrix，未改 freeze-amendment manifest 中该行的 `implementation_status`；该 hard-pin/contract 版本边界与前阶段相同，不是 lane evidence 缺失。
- 仍未关闭的 7 条 required OA/ES lanes：`ES-RETRY-002`、`ES-RETRY-003`、`ES-UNKNOWN-001`、`OA-APPROVAL-001`、`OA-CLAIMED-NO-BOUNDARY-001`、`OA-COMP-NOTSENT-001`、`OA-EXPIRY-002`。本节不改变生产 SQL/ledger/native/contract、freeze-amendment manifest、历史报告或 2 条 deferred rows 的处置。

## 6. 复现

```bash
export PATH="$HOME/.cargo/bin:$PATH"
.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full   # 24 gates / 1048 cases
.venv/bin/python v29/exec/accept.py
.venv/bin/python v29/tests/test_g3_schema_v3.py                         # independent 393-case schema-v3 gate
.venv/bin/python v29/tests/test_g3_contract_v2.py                       # independent 40-case contract-v2 freeze gate
.venv/bin/python v29/tests/test_g3_pg_ledger.py                          # focused 24-case PostgreSQL ledger gate, included in the main regression
.venv/bin/python v29/tests/test_g3_vector_runner.py                     # independent 304-case vector runner gate
```
