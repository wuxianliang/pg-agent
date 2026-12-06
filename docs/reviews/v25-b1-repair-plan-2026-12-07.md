# V25 B1 repair orchestration plan — 2026-12-07

权威 blocker：`docs/reviews/v25-final-review-2026-12-07.md` 的 B1。本文只是本次定点修复的协调计划/进度记录；最终 repair review 应写入 `docs/reviews/v25-b1-repair-2026-12-07.md`。

## 硬边界

- 只允许修改：`v25/core/**`、`v25/owner/**`、`docs/reviews/v25-b1-repair-*.md`。
- 禁止修改：`v25/process/**`、`v25/seam-v24/**`、`v24/**`、`v26/**`、`docs/designs/**`、`docs/plans/**`、`.loopx/**`。
- 不 commit、不 push、不 stage。工作区存在大量无关 dirty/untracked v26/docs 文件，必须原样忽略。
- 不弱化任何 vector expected；gate red 即停止并报告，不得改绿。
- 不处理 B2/B3/M1/M2/M3，除非 B1 修复被迫触及；若出现这种需求，停止并上报协调者。

## B1 验收语义

 successor recovery 对原 attempt 的最终账本状态必须是真实 `CoreState::Settled(outcome)`，不是报告层面的 `"RECONCILED"`：

- `Debt(send_uncertain)` / evidence missing / evidence uncertain 最终必须是 `CoreState::Settled(ExternalOutcome::SendUncertain)`，terminal settlement 为 `UNKNOWN_DEBT`。
- `Adopted(responded_ok|responded_error|known_not_sent)` 最终必须 settle 到对应 outcome。
- 已经 settled 后到来的 late responded evidence 只能 annotation-only，不得覆盖既有 settled outcome。
- successor recovery 不得 redispatch：external IO count 必须保持原 attempt 的 1 次（或对 no-IO 场景为 0），`retry_count=0`，不得恢复 permit。
- settle 必须有真实 `SettleReceipt` 证据；ack-loss replay 可接受，但 receipt outcome/digest 必须一致。

实现可选择review允许的任一语义：

1. `FakeLedger::reconcile_original` 在 successor current auth 下原子完成 receipt + settle/CAS；或
2. reconcile 返回/确定 adopted outcome 后，`recover_execution` 立即以 `original_identity` 和 successor current auth 幂等 settle。

无论选择哪条路径，owner report 的 terminal settlement 只能反映实际账本终态，不能先于 settle 伪报。

## Exploration facts implementation must respect

- Vector entries are canonical compact JSON sorted by `vector_id`; embedded `vector_digest` is `SHA-256("v25.vector.v1\\0" || canonical_json(entry without vector_digest))`. Any vector edit must recompute digests and preserve canonical bytes/no trailing LF/expected key shape.
- E1 vector IDs are a closed required set and count; adding E1 vectors requires updating the closed set/count. E3 runner currently asserts 22 vectors; adding E3 vectors requires updating that count and adding explicit `run_scenario` branches.
- `terminal_state` in vector JSON is only a string label. Therefore every B1 successor scenario must add real assertions on `ledger.state_of(...) == Some(CoreState::Settled(expected))` and `report.settle == Some(...)`; changing the string alone is insufficient.
- `E1-FENCE-002` currently expects `send_uncertain/DISPATCHED` after `ReconcileResult::Debt`; it must be strengthened to require final `SETTLED` semantics (either by ledger-internal reconcile settle or explicit successor settle in the vector).
- `E1-FENCE-004/005` already cover core-level late responded before/after settle; adjust them only if the chosen reconcile semantics change, without weakening annotation-only/no-overwrite assertions.
- `E3-FAIL-003` currently hardcodes `"RECONCILED"` and only asserts `ReconcileDebt` + invocation count. It must instead assert actual `CoreState::Settled(SendUncertain)`, a settle receipt, no redispatch, and use `terminal_state="SETTLED"`.

## Work item 1 — implementation and evidence refresh

负责 agent：fresh `pair` implementation agent。

范围：

- `v25/core/src/fake/ledger.rs`、必要时 `v25/core/src/ports.rs` / state/types/tests/conformance support；
- `v25/owner/src/recovery.rs`、必要时 owner state machine/tests；
- `v25/owner/src/bin/v25_owner_conformance.rs`；
- `v25/owner/vectors/e3_vectors.json`；
- regenerated `v25/core/conformance/*` 与 `v25/owner/conformance/*`；
- 必要时更新 `v25/core/README.md`、`v25/owner/README.md` 中的 artifact digest/mode、vector count、evidence run 状态。

必须完成：

- 修复 successor reconcile/recovery settle 语义；
- E3 不再接受 `"RECONCILED"` 作为 terminal ledger state；`E3-FAIL-003` 及新增 successor recovery vectors 必须断言真实 `CoreState::Settled(...)` 和 settle receipt；
- 增补并实际执行回归向量：successor evidence missing、successor evidence uncertain、successor late responded before settle、successor late responded after settle；全部验证 no-redispatch；
- 保持 E1/E3 fault injection discipline，不复制 declaration-only coverage，不新增 unconsumed fault declarations；
- 实际运行下列命令且全部 exit 0（从仓库根）：

```bash
cargo +1.96.0 fmt --manifest-path v25/core/Cargo.toml -- --check
cargo +1.96.0 clippy --manifest-path v25/core/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/core/Cargo.toml --locked
cargo +1.96.0 run --manifest-path v25/core/Cargo.toml --locked --bin v25_core_conformance -- --milestone E1 --manifest v25/core/conformance/e1_manifest.json --vectors v25/core/vectors/e1_vectors.json --receipt-out v25/core/conformance/e1_receipt.json --coverage-out v25/core/conformance/e1_coverage.json

cargo +1.96.0 fmt --manifest-path v25/owner/Cargo.toml -- --check
cargo +1.96.0 clippy --manifest-path v25/owner/Cargo.toml --locked --offline -- -D warnings
cargo +1.96.0 test --manifest-path v25/owner/Cargo.toml --locked
cargo +1.96.0 run --manifest-path v25/owner/Cargo.toml --locked --bin v25_owner_conformance -- --milestone E3 --manifest v25/owner/conformance/e3_manifest.json --vectors v25/owner/vectors/e3_vectors.json --receipt-out v25/owner/conformance/e3_receipt.json --coverage-out v25/owner/conformance/e3_coverage.json --fault-report-out v25/owner/conformance/e3_fault_injection_report.json
```

Done when：

- 所有上述命令实际 exit 0；
- E3 stdout 为 pass/complete 且 receipt/coverage/fault report artifact 已更新；
- `git status --short -- v25/core v25/owner docs/reviews/v25-b1-repair-2026-12-07.md docs/reviews/v25-b1-repair-plan-2026-12-07.md` 只显示允许路径；
- implementation agent 汇总修改、向量数量、run id/artifact digest、任何偏差。

## Work item 2 — independent verification and repair review

负责 agent：fresh `pair` review agent，不沿用 implementation agent。

范围：只读核验实现与证据；最终只允许写 `docs/reviews/v25-b1-repair-2026-12-07.md`。

必须完成：

- 对照 final review B1 与本计划逐项核验；
- 抽查真实代码路径，不接受 agent 声称；必要时重跑至少 E3 conformance（若重跑会刷新 artifacts，必须确认仍 exit 0）；
- 核验 vectors 不是弱化 expected，确认 `"RECONCILED"` 不再是 terminal ledger state；
- 核验新增四类 successor 回归向量全部实际存在、pass、no-redispatch、断言 settled state/settle receipt；
- 核验 E1/E3 receipt/coverage/fault report 的 verdict/计数与 artifact 权限；
- 写 `docs/reviews/v25-b1-repair-2026-12-07.md`，包含 verdict、范围、实现摘要、证据命令与结果、artifact digest/mode、回归向量矩阵、剩余限制/非目标（B2/B3/E4b 仍不授权）。

Done when：

- review 文件存在且 verdict 有证据支撑；
- 若发现 gap，reviewer 不得自行扩大实现范围，应报告协调者；
- 不 commit/push/stage。

## 进度

- [x] Work item 1 — implementation and evidence refresh（implementation agent 报告 core/owner fmt/clippy/tests 与 E1/E3 conformance 全绿；E3 现为 27/27，含协调者抽查后增补的 no-committed-boundary successor 回归 `E3-REC-012`；待 independent review 核验）
- [x] Work item 2 — independent verification and repair review（fresh reviewer verdict：pass，仅限 B1 定点修复范围；review 已写入 `docs/reviews/v25-b1-repair-2026-12-07.md`）
