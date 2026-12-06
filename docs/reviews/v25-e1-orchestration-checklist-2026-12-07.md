# V25 E1 Orchestration Checklist

日期：2026-12-07

本文件只是本轮 RepoPrompt Orchestrate 的进度镜像；权威计划仍为 `docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md`。不得把本文件当作设计变更或验收证据。

## Work items

- [x] WI-0 closed tasks/bootstrap：CT-1 dependency lock、CT-4 runner command shape、CT-5 stale reference scan；创建 `v25/core` crate skeleton。CT-2/CT-3 属 E2，本轮不实施。
- [x] WI-1 lane A foundation：`v25/core/src/types.rs`、`strict_json.rs`、`digest.rs`。
- [x] WI-2 lane B state/ports/fakes：`v25/core/src/state.rs`、`ports.rs`、`v25/core/src/fake/**`。
- [x] WI-3 lane C conformance schemas/checker：`v25/core/schema/**`、`v25/core/src/conformance.rs`。
- [x] WI-4 lane D vectors/runner/integration/final artifacts：`v25/core/vectors/**`、`v25/core/src/bin/**`、`v25/core/README.md`、除 checklist 外的 `docs/reviews/v25-e1-*.md` 验收工件。

## Lane path discipline

- 每个 lane 只写上面列出的路径；`Cargo.toml`、`Cargo.lock`、`.gitignore`、`src/lib.rs` 只归 WI-0。
- WI-2 与 WI-3 可并行，路径不得重叠。
- WI-4 只在 WI-1/2/3 验收后启动。
- 协调者拥有本 checklist；实施 agent 不得修改。

## Status log

- 2026-12-07 initialized by orchestrator.

- 2026-12-07 completed by coordinator/direct implementation after lane A cancellation; final evidence: `docs/reviews/v25-e1-conformance-evidence-2026-12-07.md`.
