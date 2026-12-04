# v26 — 库内 WASM fiber body 探索与 agent 底座设计

v26 当前不是里程碑计划, 是 r2 设计(`docs/designs/cordis-multilang-interplugin-r2-2026-12-02.md`)
执行层的验证、设计与资产积累区。论文引用以 [arXiv:2608.25512v1](https://arxiv.org/abs/2608.25512) 为准；
仓库内旧论文转换快照仅作检索参考。

## 与 v25 的关系（定位说明）

- v26 只依赖两份实现无关合同：`docs/designs/v25-execution-host-core-2026-12-03.md`
  与 `docs/designs/v25-process-backend-contract-v1-2026-12-03.md`（均在 main）。
- v26 **不依赖** v25 Rust 迁移工程本身（M0–M3、byte parity、journal/tape 验收机器），
  也不受 v25 里程碑阻塞。
- v25 实现**不在 main 工作区**，位于独立 worktree 与分支谱系
  `v25/m0-baseline` … `v25/m1-c2-2026-11-29`；当前 worktree 路径
  `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
  （该路径由 RepoPrompt 管理、可能重建，**分支名才是耐久身份**）。
  在 main 上看不到 v25 实现代码属正常，勿以 main 状态误判 v25 进度。
- v26 process-body 切片可复用该分支谱系中 `v25/rust` 的 wire/launcher/registry
  与 `v25/vectors` conformance 资产（B2/B3 已验收部分）；parity 专用机器
  （tape、journal byte parity、M2 shadow、provider byte parity）**不可复用**。


## 执行状态与风险登记（2026-12-04）

| 里程碑 | 当前状态 | 验证入口 | 收尾证据 |
|---|---|---|---|
| Z0 toolchain lockfile | gate PASS；已提交 | `uv run --frozen python v26/z0/verify.py` | `docs/reviews/v26-z0-toolchain-lockfile-conformance-matrix-2026-12-03.md` |
| Z1a WIT/ABI contract | gate PASS；已提交 `6c0e619` | `uv run --frozen python v26/z1a/run_checks.py` | `docs/reviews/v26-z1a-wit-contract-conformance-matrix-2026-12-04.md` |
| Z1b core schema contract | gate PASS；已提交 `a26c04f` | `uv run --frozen python v26/z1b/run_checks.py` | `docs/reviews/v26-z1b-core-schema-contract-conformance-matrix-2026-12-04.md` |
| Z2 envelope format spike | gate PASS；已提交 `d954e09`；CBOR 裁决仍待 owner 签认 | `uv run --frozen python v26/z2/run_checks.py` | `docs/reviews/v26-z2-envelope-format-spike-conformance-matrix-2026-12-04.md` |
| Z3 engine language spike | gate PASS；已提交 `37e63db`；Rust+wasmtime/pgrx 是 spike 载具，不是 C1 批准 | `uv run --frozen python v26/z3/verify_scaffold.py`；`uv run --frozen python v26/z3/pgrx/run_checks.py`；`uv run --frozen python v26/z3/c/run_checks.py` | `docs/reviews/v26-z3-impl-language-spike-conformance-matrix-2026-12-04.md` |
| Z5 transaction boundary | structural PASS + digest 一致；closeout 已提交 `2e80963`；语义终审待 owner | `python3 v26/contracts/check_transaction_boundary_v1.py` | `docs/reviews/v26-z5-transaction-boundary-conformance-matrix-2026-12-04.md` |

风险登记：`v26/risk-register-2026-12-04.md` 是所有后续 v26 agent 的必读入口。Z5 的 canonical Q-new 台账仍是 `v26/contracts/transaction-boundary-v1-q-new.md`；不要把 v0-draft digest 快照误读为 owner 语义终审。

日常复跑 Python gate 使用 `uv run --frozen`；普通 `uv run` 可能因本机 uv 索引配置改写 `uv.lock`。依赖升级仍走独立 lock 更新审查。

## 设计稿

- `designs/pgwasm-1.0-engine-2026-12-03.md` — pgwasm 1.0 库内 WASM Component 执行引擎设计。
  非 0.1.0 fork, 从零设计; 纯步进函数语义、siglongjmp 防火墙、端到端预算、
  zero-import confinement、fresh-instance-per-step/per-attempt、完整制品信任链。
- `designs/agent-foundation-postgres-pgwasm-2026-12-03.md` — PostgreSQL + pgwasm 1.0
  + DuckDB 检索层组成的 agent 底座设计。分层解剖(L4 检索/L3 pump/L2 组合/L1 账本/L0 执行)、
  as-of 代次 CAD、双 fiber body 形态长期共存、repoprompt 搬迁驱动用例、修订后的验收北星。

## 实证资产

- `toolchain-lock.toml` + `z0/verify.py` — Z0 工具链锁与实测 verifier。正式 gate
  `uv run python v26/z0/verify.py` 于 2026-12-03 exit 0（外层 uv project sync 可能有文件副作用）；Swift Embedded wasm 为 partial、
  wit-bindgen CLI unavailable，详见 `z0/README.md` 与 reviews 台账。

- `spikes/swift-embedded-component/` — Embedded Swift + 手写 canonical ABI glue →
  WASM component 最小可行性 spike。当前结论是**最小样例本地可行**(零 WASI import,
  约 10KB 组件, Python 绑定 fresh 实例化+调用约 102µs); 该数字不覆盖 Foundation、
  Codable、真实 RepoPrompt 模块或 PG 内生产延迟。详见该目录 README。
- `audit/foundation_audit.py` + `audit/per_file.csv` — repoprompt-ce Foundation 依赖审计器
  与逐文件数据(报告在 `docs/investigations/repoprompt-foundation-audit-2026-12-03.md`)。
  审计数字是本地静态分析输入; 在固定 commit、分类规则和复跑结果齐全前, 不得作为迁移覆盖率或排期承诺。
