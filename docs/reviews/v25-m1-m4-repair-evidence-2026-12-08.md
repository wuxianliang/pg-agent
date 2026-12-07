# V25 M1–M4 repair evidence

日期：2026-12-08（UTC artifact timestamps 为 2026-12-07）

权威修复计划：`docs/plans/v25-m1-m4-repair-plan-2026-12-07.md`。本文件是 M1–M4 repair 后的唯一当前接受证据。三个旧 milestone review/evidence 文件已在顶部标记 **SUPERSEDED — pre-M1–M4-repair baseline**；其中 green 仅作历史记录，不得再用于关闭 M1/M2/M3/M4。

## 1. 实施状态

- 当前 git base/HEAD：`3274e48246c516b209d044ee1d93bc952341a006`（`v25: add M1-M4 repair implementation plan`）。
- 本 repair 尚未产生 commit；Phase 1/2 implementation 与 Phase 3 conformance/vector/docs 更新都在同一 uncommitted working tree 中。因此本文件证明的是该 working tree 的实跑状态，不是已提交 commit 的状态。
- 工作树同时存在与本 repair 无关的并行线改动/未跟踪文件（例如 `.gitignore`、`uv.lock`、`docs/designs/v26-*`、`v26/**`）。这些文件不属于本证据，也未被本 Phase 3 lane 编辑或纳入验收。
- 本 lane 未修改 `docs/designs/**`、`docs/plans/**`、`.loopx/**`，未触碰 V26 production seam/PostgreSQL adapter，未使用网络、真实 provider 或数据库。
- 计划文件名差异：计划 §12 提到 `docs/reviews/v25-e2-process-profile-review-2026-12-07.md`，仓库实际文件是 `docs/reviews/v25-e2-process-invoke-review-2026-12-07.md`。本次更新的是实际存在的 process-invoke 文件；计划文本未修改。

## 2. Phase 3 controlled changes

### 2.1 Phase 3 直接修改/生成的文件

- `v25/core/vectors/e1_vectors.json`
- `v25/core/conformance/e1_manifest.json`
- `v25/core/conformance/e1_receipt.json`
- `v25/core/conformance/e1_coverage.json`
- `v25/core/README.md`
- `v25/process/src/bin/v25_process_conformance.rs`
- `v25/process/conformance/e2_receipt.json`
- `v25/process/conformance/e2_coverage.json`
- `v25/process/README.md`
- `v25/owner/src/bin/v25_owner_conformance.rs`
- `v25/owner/vectors/e3_vectors.json`
- `v25/owner/conformance/e3_manifest.json`
- `v25/owner/conformance/e3_receipt.json`
- `v25/owner/conformance/e3_coverage.json`
- `v25/owner/conformance/e3_fault_injection_report.json`
- `v25/owner/README.md`
- `docs/reviews/v25-e1-conformance-evidence-2026-12-07.md`（仅顶部 superseded warning）
- `docs/reviews/v25-e2-process-invoke-review-2026-12-07.md`（仅顶部 superseded warning）
- `docs/reviews/v25-e3-reference-owner-review-2026-12-07.md`（仅顶部 superseded warning）
- `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`（本文件）

`v25/process/vectors/e2_vectors.json` 由 `v25_process_build_vectors` 实跑重新生成；生成结果 byte-identical，因此 git diff 中不显示变化。`e2_manifest.json` 与 `e2_fault_injection_report.json` 也由 conformance 实跑重写且内容保持 byte-identical。这不是手写生成结果。

### 2.2 已存在但未在 Phase 3 改写的 implementation lane 文件

以下 library implementation 修改在 Phase 3 开始前已经存在于 uncommitted working tree；本 lane 将其作为冻结输入验收，未重新打开实现语义：

- `v25/core/src/bin/v25_core_conformance.rs`
- `v25/core/src/fake/clock.rs`
- `v25/core/src/fake/evidence.rs`
- `v25/core/src/fake/executor.rs`
- `v25/core/src/fake/ledger.rs`
- `v25/core/src/ports.rs`
- `v25/core/src/types.rs`
- `v25/process/src/classify.rs`
- `v25/process/src/fixture.rs`
- `v25/process/src/profile.rs`
- `v25/owner/src/faults.rs`
- `v25/owner/src/harness.rs`
- `v25/owner/src/owner.rs`
- `v25/owner/src/recovery.rs`
- `v25/owner/tests/state_machine.rs`

## 3. Vector update policy and reasons

### E1

E1 vector id set/count 由 core conformance helper 冻结为 46 个 required ids，expected schema 也只有 coarse outcome/state/io/retry。为不伪造 generator、不改变 closed expected shape、不弱化 fault coverage，本次只做五个最小 title 更新并重算 embedded digest；`vector_id`、`kind`、`harness`、`faults`、`expected` 均未改变：

| vector | 新 digest | 修改原因 |
|---|---|---|
| `E1-PERMIT-002` | `c9fc20ff170ccbd7107afa4ed4caa3f31875f3ac85cf289da1ca2baf3b9515c3` | replayed boundary receipt 现在显式覆盖 durable authorization expiry |
| `E1-EVID-001` | `bebf349f94529b9bc401e70c5ca395a2133b0594c5c78c39f24d8cd7baa68f3d` | append failure 语义按 evidence schema v2 表述 |
| `E1-EVID-002` | `a5c44d39564d0363b4fe650a151592761da996bc7f09fbf41395b8a33c404dc8` | partial append/successor fail-closed 语义按 schema v2 表述 |
| `E1-EVID-004` | `e770a1a0cb9a49e85dcb9fcf5ae6632abd8121e82d27ae6f616d2a6525201760` | evidence permission/append-only checks 现在同时保护 debt facts |
| `E1-FAILOVER-005` | `82dec94f1621e71ea49febbb266ea09a2ecaac786ddb41f96cd3e86ad0b019f0` | missing expiry 是 durable expiry/debt 语义，不是普通缺失字段 |

### E2

E2 vectors 必须由 generator 生成。已实跑 `v25_process_build_vectors`；输出 byte-identical，因为既有 vector ids 已覆盖 M2 所需 cases。新增精度不通过手写 expected shape 实现，而是在 `v25_process_conformance` 中对真实 `ExecutionObservationMetadata` 逐项断言：

- `E2-WIRE-001`：exit 0 success metadata exact；signal `NotApplicable`，timeout/stderr false，cleanup verified，无 debt。
- `E2-WIRE-002`：typed-error exit code exactly 3。
- `E2-CLASS-001/002`：small stderr false、over-cap stderr truncation true 均进入 observation metadata。
- `E2-CLASS-004`/`E2-CLASS-104`：timeout 不伪造 exit status，signal 是 exact signal 而非 exit code，exit 1 是 exact code。
- `E2-CLASS-005/006`：spawn/pre-spawn proof 的全 metadata `NotApplicable`。
- `E2-CLASS-007`：完整响应保留 response digest，cleanup unproven 产生 `process_cleanup_unproven` manual/residual debt。

### E3

E3 vector count 仍为 27；`faults` 与 coarse `expected` 未删除/弱化。九个 title 做最小受控更新并重算 digest，精确性由 runner 的 evidence/digest/expiry/metadata assertions 承担：

| vector | 新 digest | 覆盖语义 |
|---|---|---|
| `E3-ORC-001` | `c035b656fbaf1d3a99029b18a2974568db294c82253eee20c3f9d838557a42c2` | process success metadata、schema-v2 evidence、fact-bound settle digest、expiry equality、cleanup 不进入 expiry |
| `E3-ORC-003` | `367408a8222ebfde22b1f797e1c89e729835a8b41e41cceb4bd004b812c6c0c4` | idle/clock/revalidate fail-closed，外加 expiry insufficient 与 durable-expiry mismatch pre-IO rejection |
| `E3-ORC-004` | `053c06d854b347077ed03667fa9334a6700cc6424c1190109eb533c4f2a0fd79` | cleanup debt 保留 response digest、改变 settlement digest、evidence 先于 receipt/settle |
| `E3-ORC-005` | `f6764a5653c5b65a81086d661aa0093120c680e65656c69a186dd328992e9d38` | process typed-error exact exit 3 进入 evidence 与 settle facts |
| `E3-ORC-006` | `7ea12f83946f78722d2eabfbf5f130e6d57d8a660f46977de41e37b74822a1e2` | timeout、unknown metadata、contradictory metadata 均降级为 fact-bound debt 且无 second IO |
| `E3-REC-004` | `3292e95b653cdd97e16663f2843c64e0f21f3ca9dce83a7453580d69203c13e8` | settle ack-loss replay 原始 fact-bound receipt |
| `E3-REC-006` | `bc912f41c6e897aa5e207124fae468e0329369037c2eddb0931cb1713ef319b6` | before-write/partial/two fsync-stage crashes/read failure；after-write recovery 不重复 external IO |
| `E3-REC-009` | `2d267fe8c4af7c900f8926e98d2126b7f54912030edc0e59db89618955d8329c` | after-fsync ack-loss uncertain evidence successor debt reconciliation |
| `E3-REC-010` | `67c4d710641932edf60633b8fcfae31cb37290b2165ed3ad5f323c605e07beb0` | after-fsync ack-loss positive evidence successor response adoption |

## 4. Acceptance commands and exit codes

所有命令均从仓库根执行。以下 exit code 是最终验收实跑结果。

### 4.1 E1 core

| command | exit | result |
|---|---:|---|
| `cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml --check` | 0 | pass |
| `cargo +1.96.0 clippy --manifest-path v25/core/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings` | 0 | pass |
| `cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked` | 0 | 76/76 passed |
| `cargo +1.96.0 run --manifest-path v25/core/Cargo.toml --locked --bin v25_core_conformance -- --milestone E1 --manifest v25/core/conformance/e1_manifest.json --vectors v25/core/vectors/e1_vectors.json --receipt-out v25/core/conformance/e1_receipt.json --coverage-out v25/core/conformance/e1_coverage.json` | 0 | stdout `E1 conformance verdict=pass_green coverage=complete` |

### 4.2 E2 process

| command | exit | result |
|---|---:|---|
| `cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml --check` | 0 | pass |
| `cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings` | 0 | pass |
| `cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked` | 0 | 62/62 passed |
| `cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_build_vectors` | 0 | stdout `wrote v25/process/vectors/e2_vectors.json` |
| `cargo +1.96.0 run --manifest-path v25/process/Cargo.toml --locked --bin v25_process_conformance -- --milestone E2 --manifest v25/process/conformance/e2_manifest.json --vectors v25/process/vectors/e2_vectors.json --receipt-out v25/process/conformance/e2_receipt.json --coverage-out v25/process/conformance/e2_coverage.json --fault-report-out v25/process/conformance/e2_fault_injection_report.json` | 0 | stdout `E2 conformance verdict=pass_green coverage=complete` |

### 4.3 E3 owner

| command | exit | result |
|---|---:|---|
| `cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml --check` | 0 | pass |
| `cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings` | 0 | pass |
| `cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked` | 0 | 7/7 unit + 29/29 state-machine integration passed |
| `cargo +1.96.0 run --manifest-path v25/owner/Cargo.toml --locked --bin v25_owner_conformance -- --milestone E3 --manifest v25/owner/conformance/e3_manifest.json --vectors v25/owner/vectors/e3_vectors.json --receipt-out v25/owner/conformance/e3_receipt.json --coverage-out v25/owner/conformance/e3_coverage.json --fault-report-out v25/owner/conformance/e3_fault_injection_report.json` | 0 | stdout `E3 conformance verdict=pass_green coverage=complete` |

### 4.4 Static/text checks

执行命令：

```bash
rg -n "OutcomeRecord::new\(outcome\).*digest_hex|exit_code: None|timed_out: false|stderr_truncated: false" v25/owner/src
rg -n "after_write_before_fsync|after_fsync_before_ack" v25/core/src/fake/evidence.rs v25/owner/src v25/owner/conformance/e3_fault_injection_report.json
```

解释：

- 第一组没有发现 `OutcomeRecord::new(outcome).digest_hex`，没有发现 hard-coded `timed_out: false` 或 `stderr_truncated: false`。
- 第一组仅有两个 `exit_code: None`：
  - `v25/owner/src/owner.rs:280`：pre-executor/synthetic uncertain observation；此时没有 process execution fact，`None` 是必须投影。
  - `v25/owner/src/bin/v25_owner_conformance.rs:1114`：手写 late-response fixture 的 pre/non-process evidence fixture；不是 executor-derived metadata。
- 第二组显示 `FakeEvidenceStore` snake-case stage names、owner closed point mapping、runner consumption projection与 fault report entries。结合 `v25/core/src/fake/evidence.rs:215-225`，真实顺序是 `write_all` → consume `CrashAfterWriteBeforeFsync` → `sync_all` → consume `CrashAfterFsyncBeforeAck` → receipt/ack；不是 append 返回后的 owner-level approximation。

## 5. Artifact digests

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `v25/core/vectors/e1_vectors.json` | 19784 | `f998edb5b97219dcf37f0bd015371a6de6e0e684a46530a4360a9e9a91b9eee0` | `0644` |
| `v25/core/conformance/e1_manifest.json` | 20360 | `5914a55624f140c0ff719f7767bf4806ba5fe0398d88940a1fa87cb48bda9e2f` | `0600` |
| `v25/core/conformance/e1_receipt.json` | 8494 | `e729262685f52a704e14e04bb144b51888f2ffb9f70409983c95e8e4a4ac21d7` | `0600` |
| `v25/core/conformance/e1_coverage.json` | 5288 | `0ae7c1c8823ccacf6358feaafa0e3f616feeb2aa1131faa2d07697f54ce85d9c` | `0600` |
| `v25/process/vectors/e2_vectors.json` | 17727 | `8dc5b371cddc823be2a6526ae214e1808d060f3eac947807dfc5fed7730b1096` | `0600` |
| `v25/process/conformance/e2_manifest.json` | 18225 | `1010be4774b72a0e59a0810bf1776fc53d58e7d4705aee50aba64a02d66732d1` | `0600` |
| `v25/process/conformance/e2_receipt.json` | 7414 | `ddc19e6ae3a18ddc3f3d3840aecaee82e7d02cab4b26a077605df4fcb329956f` | `0600` |
| `v25/process/conformance/e2_coverage.json` | 3572 | `0fb177d321ed062a2d5b72505ba1b262002dfdb2977b04552b19bd8307ab99a6` | `0600` |
| `v25/process/conformance/e2_fault_injection_report.json` | 12927 | `f9491b56f316f6205431e86396fbd697ff587a7743c21c4deedf4de09eee7162` | `0600` |
| `v25/owner/vectors/e3_vectors.json` | 14107 | `9fede93ab72651b332995b6fe4642973516c4d02ccb5fefd7f25a94093998413` | `0600` |
| `v25/owner/conformance/e3_manifest.json` | 14776 | `08d8658b2b8956af26cfba5714b574f818af9011a17bb010f58640b26e2a876f` | `0600` |
| `v25/owner/conformance/e3_receipt.json` | 5534 | `2d005ffa2b9eeae0d44c6845010af0e498b01dd35b649fbbcb8aba0169d4c742` | `0600` |
| `v25/owner/conformance/e3_coverage.json` | 6712 | `4ded3595bd9a4993fec0057a9ec2a49384103ac28c8ad7e41c52246b38d4580a` | `0600` |
| `v25/owner/conformance/e3_fault_injection_report.json` | 6964 | `d8e166cb85537b1a939cb56032c44c5fe4b1383073e0186afb482789d83c158d` | `0600` |

Receipt/coverage summaries：

- E1 run `E1-20261207T115608Z-local`：46/46 pass；coverage 11 covered、1 explicit not_applicable、0 missing。
- E2 run `E2-20261207T115907Z-local`：39/39 pass；coverage 6/6 covered；fault report v2 complete，20/20 required injection points with injection consumption。
- E3 run `E3-20261207T122421Z-local`：27/27 pass；coverage 16/16 covered；fault report v2 complete，24/24 required injection points covered。

## 6. E3 fault-report consumption evidence

`v25/owner/conformance/e3_fault_injection_report.json`：

- `schema_version = v25-owner-fault-report-v2`
- `consumption_mode = observed_runtime_effect_with_fake_store_stage_trace`
- `verdict = complete`
- `scope.crash_model = owner_crash_window_exact`
- `scope.limitation = fake-store staging does not prove host power-loss or kernel-crash durability`

Required fsync rows：

- `evidence.append.after_write_before_fsync`：covered by `E3-REC-006`, sequence 3, action `crash_owner`; `consumption_evidence.kind=fake_store_append_stage_trace`, `stage=after_write_before_fsync`。
- `evidence.append.after_fsync_before_ack`：covered by `E3-REC-006` sequence 4, `E3-REC-009` sequence 1, `E3-REC-010` sequence 1；each consumption has `kind=fake_store_append_stage_trace`, `stage=after_fsync_before_ack`。

These entries are emitted only after `consume_fake_evidence_append_crash` observes `FakeEvidenceStore::last_append_stage_trace() == Some(<exact stage>)`. A mere owner crash after `append` returns cannot satisfy the helper.

Additional M4 negative discipline is executable evidence, not just code inspection:

- Before vector execution, `v25_owner_conformance` self-checks that `FaultController` rejects an unknown injection point, unknown action, repeated injection point, and wrong-order consumption; violation makes the gate red.
- `E3-REC-006` executes the before-write denial and partial-append scenarios; partial append blocks later admission and is a consumed required point.
- Core `cargo test` pass includes `evidence_injection_not_consumed_or_migrated_when_append_never_reaches_stage` (armed injection neither consumed nor migrated when append never reaches the stage), `evidence_injection_double_arm_is_fail_closed_and_success_does_not_fabricate_trace` (double arm rejected and no fabricated trace), and `evidence_stage_trace_is_preserved_after_fault_but_scoped_to_next_append` (trace scoped to the correct append only).

`missing_closed_actions` remains `["return_stale_owner","clock_missing_rtt","clock_rewind","borrower_unknown","skip_revalidate"]`. This is explicit in the report. The repair plan requires all required injection points to be consumed; it does not require every closed action to appear in E3 vectors. Clock missing-RTT/rewind remain covered at the core fake-clock/unit level rather than being falsely claimed as owner vector injections.

## 7. M1–M4 vector mapping

| finding | primary vector/conformance mapping | verified semantics |
|---|---|---|
| M1 settlement facts | `E3-ORC-001/004/005/006`, `E3-REC-004/009/010`; core `E1-EVID-001/002/004` schema-v2 controlled titles; owner unit/integration tests | `OutcomeRecord::with_facts` binds response digest/manual debt/residual debt; owner evidence projections and settle digests are recomputed from the same facts; cleanup debt changes positive-response digest; successor recovery reconstructs facts from durable evidence rather than zero annotations |
| M2 process metadata | `E2-WIRE-001/002`, `E2-CLASS-001/002/004/005/006/007/104`; owner consumption in `E3-ORC-001/004/005/006` | exact exit codes 0/1/3, exact signal, timeout without fabricated exit, stderr truncation boolean, pre-spawn `NotApplicable`, cleanup debt reason, owner unknown/contradiction downgrade to `send_uncertain` with deterministic debt reasons |
| M3 authorization expiry | `E1-PERMIT-002`, `E1-FAILOVER-003/005`, `E3-ORC-001/003`, `E3-FAIL-006`; owner expiry unit/integration tests | boundary commit/replay/revalidate carry identical durable expiry; expiry equality permits action completion; insufficient expiry rejects before IO even when lease including cleanup is sufficient; cleanup margin is not double-counted in expiry check; revalidate expiry mismatch rejects pre-IO; missing expiry blocks failover. `E3-ORC-003` also executes the stale ledger-time sample pre-IO fail-closed scenario; missing-RTT/rewind remain explicit core fake-clock unit coverage rather than mislabeled owner injections |
| M4 staged evidence append | `E3-REC-006/009/010`; core fake evidence unit tests named in §6; owner fault-controller negative self-check; E3 fault report v2 | write-before-fsync and fsync-before-ack are consumed inside fake-store append staging; after-write recovery uses actual readable canonical evidence and does not reexecute IO; after-fsync positive/uncertain evidence supports successor reconcile without redispatch; armed-not-reached, double-arm, trace scoping, partial append, unknown point/action, duplicate point, and wrong-order consumption are fail-closed as mapped in §6 |

## 8. §15 fidelity check

- [x] **M1**：digest 绑定 response digest/manual debt/residual debt，并且 recovery/successor 可 reconstruct。证据：§7 M1 rows；`expected_settle_digest` 在 owner conformance 中从 correlated evidence facts 重算；`E3-REC-009/010` pass。
- [x] **M2**：process metadata 逐层传播；无 hard-coded false/None；unknown 显式 debt/fail-closed。证据：E2 exact metadata assertions、`E3-ORC-006` unknown/contradiction scenarios、§4.4 static scan。
- [x] **M3**：BoundaryReceipt/revalidate 携带 expiry；executor 前检查 action completion；lease 独立包含 cleanup；failover 公式不变。证据：`E3-ORC-001` equality/no-double-count、`E3-ORC-003` insufficient/mismatch、`E3-FAIL-006` missing expiry；failover arithmetic未改。
- [x] **M4**：两个 fsync injection points 在 fake store 内部真实消费；report 不混称。证据：§6 stage-trace rows and explicit scope limitation。
- [x] **Phase/write-domain 纪律未被破坏；core API 先于 process/owner 落地。** Phase 3 未修改 frozen implementation lanes；只在 vector/conformance/docs lane 工作。
- [x] **E1/E2/E3 fmt/clippy/test/build_vectors/conformance 全部实跑 exit 0。** 证据：§4 tables。
- [x] **README/review evidence 已 supersede 旧 green。** 三个 README 指向本文件；三个旧 review 顶部均有 superseded warning。
- [x] **未触碰硬边界。** 无 V26 production seam/PostgreSQL/network/real provider/daemon/session/multi-owner/multi-host/wasmtime 工作。

## 9. Remaining limitations

1. **Uncommitted state**：本证据对应 uncommitted working tree，base HEAD 为 `3274e48246c516b209d044ee1d93bc952341a006`。计划希望记录 implementation commit，但本轮指令明确禁止 git add/commit/push，因此该 commit id 无法在本 lane 合法补齐；后续 commit 必须逐路径选择并更新本节/§1，不能把无关 v26/`.gitignore`/`uv.lock` 改动卷入。
2. **Fake durability scope**：fake ledger 是内存 port harness；fake evidence 是本地 JSONL file。两者不证明 PostgreSQL transaction semantics、kernel crash、host power-loss 或 production durability。
3. **After-write-before-fsync model**：该 injection 精确地在 write 后、sync 前中断 owner append；fake store 不建模 OS/page-cache power loss，因此 readable canonical bytes 在 restart 中按实际 durable-visible fixture state 被 adoption。报告只声称 owner crash window exact。
4. **Closed actions not all used**：E3 report explicitly lists five unused closed actions；required point coverage is complete, but this is not a claim that every possible closed action has an owner-level vector.
5. **Expiry mismatch harness shape**：E3 expiry-mismatch scenario uses the owner conformance `HarnessLedger` to return inconsistent revalidate expiry. Because the strict controller permits only one declaration per point per vector and `ledger.revalidate.before_return` is already used for `return_unknown`, this extra negative is an explicit harness scenario rather than a separately consumed closed fault declaration.
6. **E2 vector bytes unchanged**：regeneration was required and performed, but output is byte-identical; M2 precision lives in executable conformance assertions, not in a new expected-object schema.
7. **E4b remains blocked**；本 repair 不打开 production seam、adapter、daemon/session、多 owner/host、wasmtime 或真实 provider/network/database。
