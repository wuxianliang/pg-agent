# v25 M1 C2 共享 worker spine 开发计划（2026-11-29）

> **状态**：OWNER_SIGNOFF_CANDIDATE / implementation-ready draft；**NOT_AUTHORIZED / NOT_IMPLEMENTED / UNBOUND**。本文不授权任何产品实现、PG/gate 实跑、Git 写、commit 或 push。C1 PASS receipt 与 closeout commit 现已存在；实施前置收窄为 owner 对本计划最终 SHA-256 的 G1 签署及对 OG-1…OG-8 的显式裁决。在此之前只允许本文显式标记的 G0 只读审计与机械映射。
>
> **Provenance**：2026-11-29 先由三只 explore agent 梳理 C2 定义、runtime seam 与 vector 约束；`context_builder` 两次在 generated plan admission/packaging 前失败（`emptyProcessedContent`），随后成功构建上下文但未生成 plan；direct Oracle chat `untitled-chat-3E1A30`（mode=`plan`）生成初稿导出 `oracle-plan-2026-11-29-030118-untitled-chat-3e1a30-626e.md`（临时导出，整合后按流程清理）。本文在该导出基础上，由协调者合并 scaffold 中的权威 file:line 证据、open questions 与执行索引要求，并对未被现有证据直接支持的类型/签名设计保留 S0a/S0b 绑定义务。随后三轮只读设计 critique 已对照 `types.rs`/`clock.rs`/`db.rs`/`journal.rs`/`registry.rs`/`preflight.rs`、kernel、B3/C1 与 delta rules 核验；已应用有证据支持的修正，包括复用现有类型与恢复查询、current-thread async、G3/S12 时序、OG-8/U19 lease seam、SQL handoff 闭集、delta target receipt、frozen surface 与 token mint 约束。spec 优先级：M1 kernel、completion-recovery、resource-efficient test design、B3/C1 计划、checkpoint/review 与已验收源码优先于本文推断。2026-11-29 后续复核确认 C1 已 PASS，本文已把原“C1 未验收”状态更新为已核验基线。

## 1. 摘要

C2 在 `v25/rust/crates/pump` 新增 `dispatch`、`worker`、`plugins` 三个产品模块，落地单套 `claim_and_reread → prepare_effect → execute_captured → finish_original / reconcile_original → validate_recovery` 共享 spine。single 与 fair 的 scheduler 只提供选择输入；RR、cursor、streak、分页等选择策略仍属 C3。C2 同时新增 stage gate `v25/tests/test_c2_contract.py`、stage 自有 fixture 与 obligation ledger，并按 OG-7 的所有权裁决为未来的 `v25/tests/test_sql_boundary.py` 提供 C2-scope SQL/handoff 证据。C2 只 discharge B3 移交的 `LANG-LIFECYCLE/rust_pg` 与 `PGNUM/i_live_reader_readback` 两个精确 handoff；**不闭合完整 `M1-SQL` gate 或 `M1-LANGUAGES` family**。

方案是纯增量：复用 A3 journal、A4 HostDb/clock、B3 registry/preflight/process_io/backend-launcher、C1 provider。冻结向量、`main.rs`、backend-launcher、B1/B2/B3/C1 gate 与 receipt 一律不改。唯一可能例外是 OG-6 批准的 DB/journal 加性 gate-fake seam，或 OG-8 批准的 clock/preflight 加性 lease seam；两者都必须先由 owner 明确签署。

## 2. 权威边界与当前事实

### 2.1 权威定义

| 事实 | 来源 |
|---|---|
| M1a/b/c 只是内部依赖相位，整个 M1 才是 milestone；C2 不是独立 milestone | `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:19` |
| C2 Goal = 单套 claim/prepare/execute/finish/reconcile/recover；Done when = 原 token、durable 顺序、recover report、owner 隔离和六规则路径通过；Key files = `dispatch/worker/plugins`；Dependencies = `A3/A4/B3/C1`；Size = 5–7 人日 | `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1051` |
| 共享接口：`claim_and_reread`、`prepare_effect`、`execute_captured`、`finish_original`、`reconcile_original`、`validate_recovery`；scheduler 只负责选择 | `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:483-487` |
| M1 顺序 `{A3,A4,B3,C1} → C2 → C3 → C4 → C5 → G`；C2 是 PG serial point | `docs/plans/v25-m1-completion-recovery-2026-11-12.md:7,1119-1131` |
| C2 产品合同、类型、六修复、C2-01…C2-12 执行索引 | `docs/plans/v25-m1-completion-recovery-2026-11-12.md:402-455` |
| C2 L2 = D-* 全族 + owner isolation + phase equivalence；L3 = 一次 PG18 fixture 生命周期 | `docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md:87` |

### 2.2 当前状态

- 当前工作树在 `v25/m1-c1-2026-11-28`，HEAD 为 C1 closeout commit `b267744d0f7161d5bbbc647c58552f91762cfeec`。C1 PASS 已达成：唯一 acceptance receipt `prompt-exports/c1-candidate-l2-20261129-formal01/c1_receipt.json` 存在且重算 SHA-256 为 `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`，`outcome=pass`、`acceptance=true`、`seeds=[0,25]`、191.93s；receipt source-control 绑 candidate/WIP2 head `8779c67b655c925a7943b939451bcaeb953cbf37`，closeout commit 是 `b267744d0f7161d5bbbc647c58552f91762cfeec`。`v25/rust/crates/pump/src/lib.rs` 当前仍无 `dispatch`/`worker`/`plugins` 导出，`src/` 也没有这些文件。
- v25 是 frozen-vector contract kernel，不是运行产品。`pg-agent-pump` binary 仍是 refusal stub；验收通过 `cargo test` driver 链接 library，由 Python 单文件 gate 监督 sandbox/evidence/receipt。
- B1/B2/B3/C1 已按新合同 PASS；B3 receipt SHA `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`，C1 receipt SHA `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`。B3/C1 仍不覆盖 M1 acceptance、Rust+PG lifecycle、live reader readback、真实 provider/网络/数据库/PG18（`v25/README.md:170-187`，`docs/reviews/v25-m1-c1-closeout-review-2026-11-28.md:5-20`）。
- C2 私有准备终态仅是静态映射：12 Done-when、23 合同族、798 唯一拟新增用例、516 原源码分支义务、4,488 原函数位置引用；全部 `implemented=false`、接口 UNBOUND、分支 `covered=false`；15 条未来命令 UNEXECUTED；不授正式 PASS（`docs/reviews/v25-m1-c2-preparation-checkpoint-2026-11-11.md:3-20`）。
- 私有准备包当前未展开在 `prompt-exports/v25-m1-c2-contract-preparation-20261111-01`；本 worktree 中可见归档 `prompt-exports-archives/v25-m1-c2-contract-preparation-20261111-01.tar.zst`。

### 2.3 B3/C1 移交与依赖

- B3 scope exclusions 精确移交两项：`{family:"LANG-LIFECYCLE",part:"rust_pg",status:"not_in_b3_scope",handoff_stage:"C2",handoff_command:"M1-LANGUAGES"}` 与 `{family:"PGNUM",part:"i_live_reader_readback",status:"not_in_b3_scope",handoff_stage:"C2",handoff_command:"M1-SQL"}`（`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md:60,74-75`）。owner 确认 C2 拥有 `test_sql_boundary.py` 的 M1-SQL 边界（同文件 `:74`）；该“拥有”不等于 C2 能完成完整 M1-SQL，因为完整 gate 还含 `UI-STRUCTURED` 等 C4/C5 依赖，具体解释由 OG-7 裁决。
- C2 的 L3 只有一次 PG18 生命周期；G 不得在缺少该证据时闭合 `M1-LANGUAGES` 或 LANG-LIFECYCLE（`docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md:175`）。
- C1 不继承 B3 的 C2 handoff（`docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md:28`）；C2 必须从 C1 receipt 开始（同文件 `:625`）。

### 2.4 可复用接缝

- 执行链：`RegistryEntry` / `load_approval_snapshot` → `preflight::prepare_execution` → `spawn_prepared` → `process_io::run_once`。`PreparedExecution` 线性不可 Clone；`run_once` 有绝对 deadline、supervisor OS thread、byte caps、group kill/reap facts；env scrub 去除 `PG*`/DSN/BOOTSTRAP/IPC_FD/provider key 与已知 secret（`v25/rust/crates/pump/src/preflight.rs:595-697`，`process_io.rs:333-533`）。
- DB：`HostDb` 恰有 Control/Service 两 session；九个 closed readers 映射 `v24.host_*`；settlement 用 `v24.advance`；recovery 经现有 async `HostDb::recover` 调用 SQL `v24.command_recover` 并返回 `RecoveryOutcome/RecoveryReport`；IDLE 由 wire protocol state 证明（`v25/rust/crates/pump/src/db.rs:145-302,809-1098`，`db/protocol.rs`）。不得把 SQL 名误当 Rust 方法名。
- Journal：`HostJournal::records_for` / `records_for_run`、payload shape、poison 语义已存在；A3 偏差要求 journal poison 后 C2 停止 writer/owner（`docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md:190`）。
- Shared facts/types：`v25/rust/crates/pump/src/types.rs` 已含精确 20 字段 `RoundStats`（含 narrow `merge` 与 `progress`）、`ClaimToken` 以及 generic closed `DispatchOutcome<F>`；`v25/rust/crates/pump/src/clock.rs` 已含 `OwnerEpoch`、`LeaseObservation`、`Admission`、`worker_requirement_ms`、`lease_requirement_ms`、`tool_requirement_ms` 与 lease/RTT/monotonic 下界算术。C2 默认复用这些现有类型并用合同测试验证，不重复定义平行类型或平行 lease 算术；若 S0b 证明其不能承载 spine facts/lease 合同，停止并请求逐路径 owner 改裁，不擅自改 `types.rs`/`clock.rs`。
- Provider（C1，已验收）：`build/send/send_with_clock/interpret/pricing/deadline/guard/pydecimal/tz`；`fake` 仅 gate-fake，`live` 仅 live-http 且不打开真实 socket。现有 `send`/`send_with_clock` 是同步 API 且借用 `&mut SendContext`；`DeadlineGuard`/ticket/driver epoch/interpret-post ownership 如何与 C2 ExecutionInput 集成仍是 U1，不得凭字段名猜测。C2 只能绑定已验收 C1 API。
- backend-launcher 是 zero-dependency `execv` wrapper，无 shell/argv forwarding。tool process 必须沿用 B3 preflight/launcher/process_io 边界，不新增 execution backend。

## 3. Owner gates、停止线与 Open Questions 处置

### 3.1 三类动作

1. **G0 / pre-signoff（S0a）**：只读搜索、读取权威文档与源码、机械引用、归档身份确认；可在指定私有 0700 drafting/evidence 目录写机械展开草案、API 绑定表草案和校验输出。不得写 tracked fixture/产品/gate 文件，不得 cargo/gate/PG 实跑，不得 Git 写。
2. **C1 PASS 后、G1 前停止线**：C1 PASS 已存在，但只要 owner 未对本计划最终 SHA 做 G1 签署并显式绑定 OG-1 基线，仍只允许 S0a。不得开始 Rust 产品实现、不得创建 tracked C2 gate/fixture 产品证据、不得 Git 写。
3. **G1 后实施动作（S0b 起）**：写入 tracked obligation ledger/binding report、创建 C2 branch/WIP、写 Rust/test/gate 文件、执行 L0–L3、closeout commit。G2 是 S1 编码前复核签署；G3/G4 分别控制 closeout commit 与 push。

### 3.2 Owner gates

| ID | Gate | 默认处置（owner 可改） | 未放行时 |
|---|---|---|---|
| OG-1 | C1 PASS receipt 与 C1 closeout commit | 现有证据默认为 `prompt-exports/c1-candidate-l2-20261129-formal01/c1_receipt.json` SHA `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19` + closeout commit `b267744d0f7161d5bbbc647c58552f91762cfeec`；owner 仍须在 G1 显式确认该 receipt/commit/base，C2 base = 该 commit | `C2-STOP-C1-NOT-PASSED`；只允许 G0/S0a 只读与私有草案工作 |
| OG-2 | 私有准备包归档消费方式 | 默认流式读取 `tar.zst`，不解包到 `prompt-exports/`；obligation ledger 只入库 ID/hash/status/source_ref，不含私有正文。若必须落盘解包，只能进 fresh 0700 evidence 目录且需另行授权 | `C2-STOP-ARCHIVE-MISMATCH` 或 `C2-STOP-NOT-AUTHORIZED` |
| OG-3 | Git 路由 | 默认 branch-per-stage，base 为 OG-1 commit，沿用 C1 的 `MAX_WIP=2` 形态，一个 stage closeout commit；closeout PASS 后按 AGENTS.md 默认 push，除非 owner 在 G1/G4 明确签署 local-only/defer-push 例外。G4 仍须冻结远程、分支与待推送集合 | `C2-STOP-NOT-AUTHORIZED`；不做任何 Git 写 |
| OG-4 | resource 类最小集合 | 若 kernel/原源码点名具体 resource 类型，以其为准；否则仅证明 resource arm 的共用接口，用 gate-fake resource plugin，receipt 标 `resource_real_backend:"not_in_m1_c2"` | `C2-STOP-SCOPE`；S7 resource 部分不开始 |
| OG-5 | 无豁免 | 未实现/未覆盖义务保持 `UNBOUND`/`covered:false`；gate 不放行。豁免只能 owner 具名裁决 | `C2-STOP-UNBOUND`；closeout 不开始 |
| OG-6 | 对 A3/B3 冻结文件新增 gate-fake seam | S0a 先证明确有需求；只允许加性、`cfg(feature="gate-fake")`、不改既有行为 | `C2-STOP-NOT-AUTHORIZED` |
| OG-7 | `test_sql_boundary.py` / handoff ownership | 默认解释：C2 创建/拥有 staged `test_sql_boundary.py` 的 C2-scope SQL 边界与 handoff slice。默认包含九个 HostDb/spine family：`LOGIN-TWO`、`SESSION-FIVE`、`RPC-CLOSED`、`ROUTE-R15`、`TX-COMMIT`、`TX-ROLLBACK`、`CLOCK-BOUND`、`IO-IDLE`、`COMMIT-UNCERTAIN`；明确排除 `UI-STRUCTURED`（C4/C5/G 依赖），并冻结 family→case/test_id 映射。C2 receipt 不声称 `M1-SQL` 或 `M1-LANGUAGES` full PASS；G/C4/C5 后续扩展同一 canonical gate。若 owner 要求 C2 完成全部 10 个 M1-SQL family，则因依赖 C4/C5 停在 `C2-STOP-SCOPE` 并重规划 | `C2-STOP-NOT-AUTHORIZED`；S11 不开始 |
| OG-8 | lease/final-gate seam 对既有 `clock.rs`/`db.rs`/`preflight.rs` 的 additive 变动 | 默认不改。G1 只能基于 S0a 证据**条件性**批准路线；S0b 必须用源码/API 绑定最终证明。首选证明是控制流不变量：capture 后、spawn 前无任何会使 `HostDb` reader generation 失效的 DB 操作，IDLE 证明只读本地 wire state，journal 不是 DB 操作；若该不变量可由 typestate/顺序证明，`LeaseSample` 可携带 capture 时的 reader-generation 值作为事实。若不能证明或仍需动态 stale-reader 检查，owner 必须显式选择：(a) 在 `clock.rs`/`db.rs` 增加加性、`Send` 的 deadline/reader-generation helper API 并重跑归属 stage 合同；或 (b) 批准保持现有行为不变的 preflight/execution 拆分。任一路径不得引入 C2 私有 lease 算术，不得改既有调用语义；若 owner 拒绝所有合法路线，tool arm/C2 阻塞 | `C2-STOP-NOT-AUTHORIZED`；S1 lease 绑定与 S6 tool arm 不开始 |

### 3.2A 签署层级与验收矩阵

本节采用 B3 的签署语义。停止码均为 gate/实施期 exit 2 语义；授权类停止发生在 gate 运行之前，不产生 receipt。

| 层级 | 含义 | C2 签署包必须显式包含 | 未签署/不符时 |
|---|---|---|---|
| G0 authorization-to-inspect | 只覆盖只读审计、机械展开草案与指定私有 0700 drafting/evidence 目录写入；不是实施授权 | 本计划当前 SHA、允许读取的 archive/源码/文档范围、指定私有 evidence 目录、禁止事项（Rust 产品实现、cargo/gate/PG 实跑、Git 写）。S0a 产出的校验输出 hash、UNBOUND 草案和 API 绑定草案是 G0 执行结果，不是 G0 前置签署内容 | `C2-STOP-NOT-AUTHORIZED` |
| G1 implementation signoff | 唯一实施授权入口 | (a) 最终计划 SHA；(b) C1 PASS receipt 与 closeout commit/base；(c) OG-2 归档消费方式；(d) OG-3 Git 路由/`MAX_WIP`；(e) OG-4 resource 范围；(f) OG-5 无豁免；(g) OG-6 seam 裁决；(h) OG-7 SQL/handoff ownership；(i) OG-8 lease/final-gate seam 裁决；(j) closeout path set 与 S0a evidence-pack hash；(k) 六 Open Questions 的最终处置 | `C2-STOP-NOT-AUTHORIZED`；不做任何实施动作，包括 S0b |
| G2 post-S0b binding confirmation | S0b 完成后、S1 编码前的技术复核签署 | U1–U19 的关闭证据、tracked ledger digest、API 绑定表最终 SHA、seam 需求结论；若某项未闭合，G2 只能拒绝，不能豁免 | S1 不开始 |
| G3 candidate/closeout signoff | S12a 已生成最终 receipt 与收口文档后、commit 前的路径批准 | 最终 receipt SHA、candidate tree digest、逐文件 changed-path set、README/matrix/ledger/review 的实际最终内容 hash；逐路径 add，禁止 `git add -A`/`--no-verify` | 不 commit |
| G4 push disposition | closeout 后 push 执行或显式例外裁决 | 远程、分支、待推送集合；默认执行 AGENTS.md 要求的 push，defer/local-only 只能由 owner 明确签署例外 | 不 push；closeout 保持未收口 |

| # | 验收项 | PASS 判据 | 停止码 |
|---|---|---|---|
| A1 | 授权链 | G0/G1/G2/G3/G4 记录与实际动作边界一致；签署 SHA 与执行对象 SHA 相同 | `C2-STOP-NOT-AUTHORIZED` |
| A2 | 基线 | C1 PASS receipt SHA `286a3b46025dabbb6fff1cf019a79bce696222d80831d154714ce718144aba19`、closeout commit `b267744d0f7161d5bbbc647c58552f91762cfeec`、base tree 全部可重读；B3 receipt SHA 不变 | `C2-STOP-C1-NOT-PASSED` |
| A3 | 私有准备包 | archive SHA、MANIFEST SHA/70079 bytes、193+3=196 对账、逐文件 hash 全部一致；ledger 计数完整 | `C2-STOP-ARCHIVE-MISMATCH` |
| A4 | frozen surface | v5/v6、delta rules、B1/B2/B3/C1 gate/receipt、normalize/compare、`main.rs`、backend-launcher、以及 A3/A4/B3/C1 已交付的 `types.rs`/`clock.rs`/`db.rs`/`db/protocol.rs`/`journal.rs`/`registry.rs`/`preflight.rs`/`process_io.rs`/`provider.rs`/`provider/**` 与 C1 `resources/**`（以 C1 identity manifest 为准）字节不变（仅 OG-6/OG-8 明确批准的加性 seam 除外） | `C2-STOP-FROZEN-DRIFT` |
| A5 | obligation | `12/12,23/23,798/798,516/516,4488/4488`；各 kind 的 UNBOUND 为 0；case/branch 无 missing test_id；done_when/family 有 closure evidence；function_ref 有 source_ref 与映射集合 | `C2-STOP-UNBOUND` |
| A6 | L2/L3 | L2 双 seed 全绿且归一化结果相同，六 delta observed/reference 与 target behavior 两层均通过；L3 恰一次 PG18 生命周期并按 §7.3A 闭集 discharge 两项精确 handoff 证据；预算未超 | `C2-STOP-REGRESSION` / `C2-STOP-BUDGET` / `C2-STOP-PG-INFRA` |
| A7 | 追溯诚实 | receipt 不声称 M1/full M1-SQL/full M1-LANGUAGES/C3/C4/C5/G；`scenario_rows_discharged:false`；resource backend 状态如实 | `C2-STOP-UNBOUND` |

**明确时序**：G0 → S0a（只读+私有草案，不写仓库 tracked 文件）→ G1（基于 S0a 证据的实施授权）→ S0b（写 tracked ledger/binding report 并完成绑定）→ G2 → S1…S11 → S12a（生成最终 receipt 与收口文档，仍不 commit）→ G3 → S12b closeout commit → G4 push/disposition。任何跨越该顺序的动作都是 `C2-STOP-NOT-AUTHORIZED`。

**Git 语义调和（仍需 OG-3/G1(d) 确认）**：AGENTS.md 明确把计划中的 stage/gate 视作 milestone 并要求测试全绿后 commit+push；因此 C2 的合规默认不是 defer，而是 closeout 后 push。kernel 的“不拆 milestone commit”与 branch-per-stage 实践之间的精确调和、push 的远程/分支、以及是否沿用 C1 的 local-only/defer-push 例外，必须由 owner 在 OG-3/G1/G4 明确签署；未签署例外时不得默认 defer。

### 3.3 Scaffold Open Questions 的处置

1. **私有准备包恢复**：采用 OG-2。S0a 只读记录 archive SHA-256（当前观测 `d54fc2a55c744f2101c7789d2dcf3dba7ef2178702a1bbc0321bda6ad90d90f0`，6,811,345 bytes）、MANIFEST 70079 bytes 与 SHA `374cc6c6ee773bcfc48e09dd676939d083b729e3b606e4ed253944943d1d3d85`、193 封存文件 + manifest/detached seal/receipt 三项排除 = 196 regular files 的对账；逐文件 hash/manifest 不符即停。S0b 在 G1 后把已核结果写入 tracked ledger/binding report。
2. **C1 前置边界**：C1 PASS 已存在并作为 OG-1 默认证据；G1 前仍只允许只读/机械映射，不得 Rust 实现。API 绑定表可以草案化，但必须标 UNBOUND，并在 S0b 对照已验收 C1 receipt/source 关闭。
3. **Git 路由**：保留 OG-3 owner gate，不默认。
4. **gate 命名与 scenario 绑定**：新建 `test_c2_contract.py` 作为 C2 stage L2 gate。`test_sql_boundary.py` 的处理由 OG-7 裁决；默认是 C2 创建 staged canonical 文件并只实现 C2-scope slice，完整 `M1-SQL --seeds 0,1,25` 在 C2 不得声称 PASS。`test_languages.py` 不由 C2 创建：B3 gate 已承担六语言孤立目录子范围，G 只做命令映射并消费 C2 的 Rust+PG handoff 证据。`test_pump.py` 是未来 G/整 M1 入口，不由 C2 创建或冒充。六个 `M1-TARGET:D-*` scenario row 是族级 target，不等于逐 case v5 delta rows；C2 receipt 沿用 C1 先例记录 `scenario_target_binding:"unbound:test_pump.py"`、`scenario_rows_discharged:false`，并新增具名 `GAP-SCENARIO-TARGET` 移交 G。
5. **RoundStats/scheduler 边界**：C2 复用 `types.rs` 现有精确 20 字段 `RoundStats` 及其 `merge/progress`，不定义平行 struct；spine 只写自身实际产生的事实，`rounds/skipped/idle/scope_visits/new_opportunities/pending_work/stop_reason` 的选择/推进归 C3。S0b 必须用原源码行号复核现有类型语义与字段归属并形成 binding report，未复核前不得编码。
6. **model/tool/resource 证明深度**：C2-04 要求三类 effect 都进入同一 `execute_captured` 接口。model 使用已验收 C1 Fake provider；tool 使用 B3 preflight/launcher/process_io 的真实进程最小必要用例；resource 按 OG-4。若 resource 无 M1 真实后端，不允许虚构真实 backend 证据。

## 4. 设计

### 4.1 方案选择与理由

- **选择**：新增编排层三模块，纯增量，不重构既有模块。
- **理由**：B1/B2/B3/C1 的 identity 与 receipt 已绑定现有文件；重构会扩大 blast radius。现有零件已覆盖 DB/journal/registry/preflight/process/provider，缺口是编排与所有权约束。
- **被拒绝方案**：把编排塞进 `db.rs`。这会混淆“DB 短事务”与“外部 IO 不进事务”的边界，也无法表达 `ExecutionInput` 与 owner 的线性分离。
- **硬约束**：不新增 crate dependency；不改 `Cargo.lock`；不新增 SQL/schema；不改 v5/v6 frozen bytes、`delta_rules.json`、`rules.json`、`normalize.apply_deltas()`、`compare_captures()`、`main.rs`、backend-launcher；不改 `types.rs`、`clock.rs`、`db.rs`、`db/protocol.rs`、`journal.rs`、`registry.rs`、`preflight.rs`、`process_io.rs`、已验收 C1 `provider.rs`/`provider/**` 与 C1 `resources/**` 的既有行为或字节（唯一可能例外是 OG-6/OG-8 明确批准的加性 seam）；不联网、不 live provider。

### 4.2 模块布局

采用 `provider.rs` + `provider/` 的“模块文件 + 同名目录”形式。以下布局是默认实现形状；S0b API 绑定后只允许在不改变职责的前提下调整内部文件名，不允许改变三产品模块边界。

```text
src/dispatch.rs          re-export
src/dispatch/owner.rs    OwnerCore, Pump<S>, StopHandle, OwnerStop
dispatch/pending.rs      PendingDispatch, DispatchContext, ExecutionInput, EffectFacts/SpineOutcome alias, ModelPermit, NoIoPlan, LeaseSample witness
src/worker.rs            六步共享 spine 薄入口
src/worker/reconcile.rs  reconcile_original 决策表
src/worker/recovery.rs   validate_recovery 与 HostDb/HostJournal recovery integration
src/plugins.rs           EffectKind 与三臂分发
src/plugins/model.rs     C1 provider 执行臂
src/plugins/tool.rs      B3 preflight/process 执行臂
src/plugins/resource.rs  resource 执行臂（按 OG-4）
```

`plugins` 默认用封闭 `enum EffectKind { Model, Tool, Resource }` 加三臂 `match`，不用 trait object：集合封闭、input 类型不同、无需 dyn 扩展。若 S0b 发现原源码要求 trait abstraction，则以原源码为准并登记 deviation/理由。

### 4.3 类型与所有权

| 类型 | 默认文件 | 所有权与行为 |
|---|---|---|
| `OwnerCore` | `dispatch/owner.rs` | 唯一拥有 `HostDb` 两连接、`HostJournal`、registry revision、调度状态、epoch、在飞槽与债务账本。不 `Clone`、不 `Sync` 共享，只在 owner 线程/current-thread runtime 内使用；由于现有 `HostDb`/`LeaseObservation` 含 `Rc`，不得声明或 unsafe 实现 `Send`。操作经 `&mut`。C2 只保留调度状态的唯一所有权位置并实现 spine 所需最小状态，不实现 RR/cursor/streak/paging；这些策略字段与语义由 C3 加性定义。 |
| `Pump<S>` | `dispatch/owner.rs` | sealed typestate。至少区分 Idle、InFlight、Stopped；只有 `Pump<Idle>` 具备 model/tool admission。状态转换消费 `self`。构造与 settle 后必须有两连接 wire-IDLE 证明。精确状态集合在 S0b 对照原源码后冻结。 |
| `ModelPermit` | `dispatch/pending.rs` | 私有构造、不可 Clone/Copy/Serialize、`#[must_use]`；随 `ExecutionInput::Model` 移动，无 permit 不能发送。 |
| `OwnerEpoch` | `clock.rs`（复用） | 复用现有 owner epoch identity。推进/换代语义属 C4；C2 只比较 identity，不新增平行 Epoch 类型或测试 setter。 |
| `OriginalToken` / `ReplacementToken` | `dispatch/pending.rs` | 两个不同 newtype wrapper，包裹现有 `ClaimToken`；tuple field 私有、不实现 `From<ClaimToken>`、不提供 public constructor。`OriginalToken` 只能在 `claim_and_reread` 的受限路径 mint，`ReplacementToken` 只能在 `reconcile_original` 的受限路径 mint；`finish_original` 只接受 `OriginalToken`，并以 compile-fail/compile-probe 负控证明 replacement token 不能转换或伪造为 original token。 |
| `LeaseSample` | `dispatch/pending.rs` | 候选的执行侧 `Send` witness，只能从已验证 `clock::LeaseObservation` 派生纯 facts，并绑定 `(effect_id, original_token, OwnerEpoch, reader_generation)`。它不得内嵌 `LeaseObservation`（现有类型含 `Rc<Cell<u64>>`，不是 `Send`），不得复制第二资格，也不得在 C2 写第二套 lease 算术。reader-generation 只能作为 capture 时事实；其“紧前仍当前”的证明要么来自 capture→spawn 无 DB invalidation 的控制流不变量，要么来自 OG-8 批准的 additive helper/seam。精确字段、deadline/helper 形式与 final-gate seam 是 U19/OG-8 绑定对象；未闭合前 tool arm 不开始。 |
| `DispatchContext` | `dispatch/pending.rs` | owner 侧上下文：effect identity、kind、original token、epoch、lease、registry revision；留在 `Pump<InFlight>`。 |
| `ExecutionInput` | `dispatch/pending.rs` | 一次性拥有型 enum，目标为 `Send + 'static`（若现有 prepared input 不满足则 S0b 停止，不 unsafe 包装）；variants 与 constructors 必须私有或 `pub(crate)`，只能由 spine 的 claim/prepare 路径构造。Tool 装内部构造的 `PreparedExecution`；Model 装 `ModelPermit` + C1 prepared request/call 以及 kernel 要求的 `timeout_s`、绝对单调 deadline/deadline facts、原 `TicketId`、`DriverEpoch` 与原 token（exact 类型和 `SendContext/DeadlineGuard` ownership split 属 U1）；Resource 按 OG-4。隔离的含义是禁止 capability-bearing 引用：不得含 owner/DB/journal/registry 对象、revision handle、可变 registry、或可访问这些状态的 `Arc`/closure。`OwnerEpoch` 若进入 `LeaseSample`，只允许作为 `Arc<()>` 的无能力 identity token，不得附带 owner 状态访问。C2 不得接受外部传入的任意 `FinalGate` 或外部构造好的 `PreparedExecution`；`plugins/tool.rs` 只能从封闭的 `FinalGateFacts`（LeaseSample/timeout_ms/静态配置等无 capability 字段）内部构造 final gate。负控必须证明：向 C2 API 传外部 gate/PreparedExecution 无法编译，捕获 registry/owner/DB/journal 状态的 closure 不存在可进入 `ExecutionInput` 的 public 路径。 |
| `PendingDispatch` | `dispatch/pending.rs` | `split(self) -> (DispatchContext, ExecutionInput)`，在类型上分离 owner context 与 execution input。 |
| `Prepared` | `dispatch/pending.rs` | `Dispatch(PendingDispatch)` 或 `NoIo(NoIoPlan)`；`NoIoReason` 闭集以 v5 向量为准。 |
| `DispatchOutcome` / `EffectFacts` | `types.rs` / `dispatch/pending.rs` | 复用现有 generic closed `DispatchOutcome<F>`：`Responded(facts)`、`KnownNotSent(reason)`、`SendUncertain(reason, available_facts)`，均含 `wall_ms`。C2 只在 `pending.rs` 定义三变体 `EffectFacts`（model/tool/resource）与必要 type alias；不新建平行 outcome enum。 |
| `OwnerStop` | `dispatch/owner.rs` | `{cause, debt_ids, partial_stats}`；cause 闭集至少含 `DbFailure`、`ProtocolUnknown`、`JournalFailure`、`JournalPoisoned`、`InvariantViolation`、`RecoveryMalformed`、`RecoveryDuplicate`、`StopRequested`。 |
| `StopHandle` | `dispatch/owner.rs` | 最小取消信号载体；owner 只在步骤边界读取，真实 supervisor/IPC 语义归 C4。 |

### 4.4 Spine 顺序与事务/IO 边界

共用顺序：

```text
claim_and_reread → prepare_effect → execute_captured
    → finish_original / reconcile_original
validate_recovery → stats与债务更新
```

dispatch 路径的 durable 顺序：

```text
1 claim_and_reread   DB 固定路由；原 token 重读；lease 公式
2 prepare_effect     捕获输入、批准、lease 样本；无隐含第二资格
3 begin_dispatch     两连接真实 IDLE 证明 → journal started(durable,原 token) → 铸造 permit
4 execute_captured   外部 IO；不在 DB 事务内；input 不接触 owner/DB/journal
5 finish_original    owner 解释原 facts → journal finished(durable,原 token) → v24.advance settle
```

NoIo 路径：两连接真实 IDLE 证明 → journal finished（原形状含 `no_io:true`，durable）→ settle；不造 assistant/tool history。started 记录与 `no_io` 字段的精确形状以 v5 journal 向量与原源码为准（U4）。kernel 还要求区分两类“未发送”：**started 前已知不执行**走 NoIo durable finished；**started 后已知未发送**按普通 finished 处理并省略 `no_io`。该分支必须进入测试矩阵，不得把两种路径混写。

事务纪律：C2 不自开事务，只经 `HostDb` 方法。`dispatch`/`worker`/`plugins` 源文件不得出现 SQL 字符串或协议级命令；`test_sql_boundary.py` 做静态检查。所有 DB 调用为短事务；正常 domain envelope 也 COMMIT；驱动异常尝试 ROLLBACK；协议状态不明立即停止 owner。journal 与外部 IO 前必须有真实 IDLE 证明。

固定 DB 路由：若 `HostDb` 已内置 control/service 路由则复用；否则在 owner 内对封闭调用集合穷尽匹配并逐项测试。不得由调用方任意选择连接。

### 4.5 六项 delta 精确落点

#### D-LEASE — 复用 `clock.rs`，C2 只做绑定与消费

- `clock.rs` 已实现 `R_receive=max(0,lease_until-server_time-full_RPC_RTT)`、monotonic elapsed 扣减、饱和下界、`Admission::{Resume,PrepareModel,LeaseOk,ToolSpawn}` 的 strict/`>=` 区分、`worker_requirement_ms` 截断、`lease_requirement_ms` ceil、`tool_requirement_ms`、effect/token/epoch/stale-reader 检查。C2 必须调用这些现有函数/类型，不得在 `dispatch` 下复制第二套算术。
- `LeaseSample` 是 prepare 捕获时从已验证 `LeaseObservation` 派生的执行侧 witness；capture 前必须用原 effect、原 token、当前 `OwnerEpoch` 与当前 reader generation 验证。capture 后、spawn 前不得发生任何会使 reader generation 失效的 DB 操作；该控制流不变量必须由 typestate/测试证明，或经 OG-8 seam 动态检查。replacement token、新 epoch 或 stale reader 不继承旧执行资格。
- claim 申请 lease 也必须复用现有 `claim_lease_ms`：model 且有 adapter timeout 时为 `min((ceil(timeout_s)+60)*1000,300000)` ms，其他 kind 或无 adapter 为原 `default_lease_ms=30000`；timeout 类型/fractional/cap 边界按原合同，不得用 admission required 代替申请公式。
- 非 model resume 原 required=0；D-TOOLLEASE 不改写 resume 算子。
- timeout 非有限、负值、fractional、cap 边界的期望以原源码、现有 `clock.rs` 合同与 v5 lease 向量为准（U5）。若现有实现与权威合同冲突，停止并报 owner/deviation，不为过关修改 `clock.rs`。测试必须用 monotonic/manual 控制，不 sleep。

#### D-TOOLLEASE — `plugins/tool.rs`

- 批准与完整 preflight 后、`spawn_prepared` 紧前必须用 `clock::LeaseObservation`/`tool_requirement_ms` 的既有语义重新计算 `R_dispatch`，并要求 `remaining >= timeout_ms+5000`。当前存在已核类型冲突：`LeaseObservation` 含 `Rc<Cell<u64>>` 因而不是 `Send`，而 B3 `FinalGate` 必须 `Send + Sync + 'static`；因此 C2 不得假装该 seam 已闭合，也不得在 final gate closure 中重写 `remaining - elapsed` 等第二套算术。S0b 必须通过 U19/OG-8 选择 owner 明确批准的 seam（例如 additive `Send` deadline helper，或保持既有行为不变的 preflight/execution 拆分）；未批准时 tool arm 阻塞。实现该检查的 final gate 只能消费封闭 `FinalGateFacts`，不得捕获 owner、DB、journal、registry 或 revision snapshot。
- 测 required−1/等于/+1；不足或无效样本零 spawn。
- kernel 明确要求 v1/v2 invoke 与 prepare/release/inspect 都跑该紧前检查；测试矩阵必须逐 mode 覆盖，不得只测 invoke 单路径。
- 拒绝后的 outcome 映射以 v5 D-TOOLLEASE 向量期望 trace 为准（U16）。

#### D-TOKEN

- 原 journal token 是旧 outcome 唯一 token。`finish_original` 类型上只接受 `OriginalToken`。
- `reconcile_original` 重读当前 token：`Same` 正常 settle；`Replaced` 零旧 outcome RPC、零重发；conflict 记原 claim；terminal 同/异 outcome 分别核销/冲突。

#### D-NOIO

- started 前已知不执行：先 durable finished（payload 原形状含 `kind/outcome/no_io:true`）再 settle；不造 history。
- adapter absent、preflight/build、缺 parent、lease 不足均零 HTTP/spawn；prepared/finished/settle 回执丢失后恢复不执行第二次。

#### D-ERROR

- build 前已知未发送 → failure/KnownNotSent；send 可能发生后未分类、坏返回、interpret 异常、执行 panic → unknown/SendUncertain，并保留可取得 facts。
- owner invariant/DB/journal 失败 poison/stop owner，不能降级成普通 tool failure。
- 本地阶段标记 `PreSend/SendStarted` 在第一个可能发送动作前置位。由于 spine/plugin 是 async，不能简单写 `std::panic::catch_unwind` 包住 `.await` 后就声称覆盖 panic；默认机制是在同一 current-thread runtime 上为 plugin future 使用 `tokio::spawn`，owner 串行 await 其 `JoinHandle` 并把 `JoinError` panic 分类为 outcome。该 task 不表示并发 dispatch，owner 在 join 前不得开始另一 effect。若任一 input/future 不满足 `Send + 'static`，不得 unsafe 包装，D-ERROR panic 机制阻塞（U18）。**PreSend/SendStarted 到 KnownNotSent/SendUncertain 的映射是默认设计假设，不是已从原源码确认的事实**；S0b 必须用 v5 D-ERROR 向量与原源码逐分支绑定（U17），冲突时以原源码/向量为准。若 build profile `panic="abort"`，panic 分支不可测并阻塞（U15）。

#### D-RECOVER

- 复用现有 `db::RecoveryReport`/`RecoveryOutcome` 与 `HostDb::recover` 的严格解析；`validate_recovery` 只消费已成功解析的报告并执行 spine 级统计/债务/动作语义，不复制第二份 SQL envelope parser。两种 disposition（`committed`/`replay`）、字段与互斥/缺省行为以现有 `db.rs`、原源码和 v5 向量为准（U7），不得合并成单一宽松 schema。malformed/重复 effect 由 `HostDb::recover`/`RecoveryReport::parse` 先拒绝并在调用点映射为 `OwnerStop`；它们不是 `validate_recovery` 可到达的普通分支。
- `recovered/recovery_commands` 计确认命令，`recovery_applied` 计动作；recover 不增加 settled。
- malformed、重复 effect 在 recover/parse 边界停止并映射 `OwnerStop`；domain error 不计成功；空 sweep 不制造 fair 推进；`applied=0` 与 `applied=16` 边界都必须显式测试，超过 16 的 malformed/bound 分支不得被当成功。
- `recovered` 递增依据以原源码为准（U6）。

六规则的 `python_trace_ref` 继续校验四字段 canonical builder object hash；`delta_rules.json` 与 v5 rules 字节保持；Rust 目标验证不放宽 `normalize.apply_deltas()` 或 `compare_captures()`。

### 4.6 Reconcile、recovery 与 RoundStats

- `reconcile_original` 决策轴为 `journal 终态 × DB 终态 × token 关系`。每一格必须引用原源码分支；无引用格保持 UNBOUND，gate fail-closed（U8）。
- `HostDb::recover`（内部调用 SQL `v24.command_recover`）的调用点以原源码为准；默认假设为 reconcile 的恢复分支调用，返回的 `RecoveryOutcome/RecoveryReport` 直接交给 `validate_recovery`，不新增第七个公开步骤（U7）。
- 三 journal 恢复查询必须直接调用 A3 现有 `HostJournal::{prepared_without_dispatch,pending_settlements,unfinished_dispatches}`，其排除集与首现顺序已在 `journal.rs` 冻结；C2 只新增合同测试与消费点，不在 `worker/recovery.rs` 重写 `Vec+seen` 或任何第二套查询。测试仍需断言保序、排除集和不受 `HashSet`/`HashMap` 迭代顺序影响。
- `RoundStats` 精确保留现有 `types.rs` 20 字段：`rounds`、`claimed`、`executed`、`settled`、`reconciled`、`recovered`、`skipped`、`idle`、`last_reply`、`scope_visits`、`new_opportunities`、`claim_conflicts`、`prepared_attempts`、`orphan_blocked`、`recovery_commands`、`recovery_applied`、`recovery_has_more`、`manual_debt_ids`、`pending_work`、`stop_reason`。C2 合同测试验证现有类型，不复制实现。
- `progress=claimed+executed+settled+reconciled+recovered`；fair 推进另看实际动作，空 recover 不制造进展。
- C2/C3 字段归属按 §3.3(5) 的默认边界执行并待 S0b 原源码复核；测试必须断言 spine 不触碰 C3 字段。

### 4.7 生命周期、取消与故障

- 执行模型为单线程、串行、async。现有 `HostDb::{connect,read,claim,settle,recover}`、`preflight::spawn_prepared` 与 `process_io::run_once` 都是 `async fn`，且 `HostDb` 依赖 tokio driver task；因此 C2 spine 默认是单线程 tokio async，在 caller/集成 driver 拥有的 current-thread runtime 中串行驱动。不得隐藏创建第二个 runtime，不得用 `block_on` 嵌套阻塞 runtime。已验收 C1 `send`/`send_with_clock` 是同步 API；model arm 的 async wrapper、`tokio::spawn` vs `spawn_blocking` 选择、Send 约束与 deadline/guard ownership 必须经 U1/U18 compile probe 绑定，不得默认同步阻塞 runtime 是合法实现。`execute_captured` 虽为 async，仍一次只执行一个 captured input，不能并发重入。`process_io::run_once` 自带 supervisor thread 属 B3 内部机制，C2 不触碰。runtime 创建/关闭顺序、driver task join/abort 与 owner drop 顺序必须写入 S3/S4 验收。
- `StopHandle` 只在 claim 前、begin_dispatch 前、spawn/send 前、finish 前等步骤边界读取，绝不在 DB 事务中途读取。
- 停止后不再 claim/prepare/发起外部 IO；已在飞 effect 用原 token 收尾，收尾不了写入 `debt_ids` 并随 `OwnerStop` 返回。
- journal poison、协议状态不明、DB/journal/invariant 失败立即 Stopped，不补写、不伪造 finished/settle。started-without-finished 留债，由后续 recover/reconcile 处理。
- 对已有 finished 的 effect 再 finish：经 journal 检测后走 reconcile，不追加第二条 finished。token 已替换的旧 outcome 直接丢弃（零 RPC）。recover 报告重复 effect 触发 `RecoveryDuplicate`。
- EOF/迟到 facts/join_timeout 的精确边界继承 C1/N1：`ExecutionInput::Model` 必须携带 timeout/deadline、原 ticket/driver epoch 与原 token；绝对单调 deadline `D` 在 execute 准入时生成并包含派发/排队耗时，不得在实际发送时重置。迟到 facts 只关联原 ticket/driver epoch；终态后不改 outcome/history、不二次 settle；任务未终止前不能回 Idle 或释放资格。

### 4.8 错误矩阵

| 操作 | 失败 | 传播 |
|---|---|---|
| `claim_and_reread` | DB 错误/协议不明 | `OwnerStop`（cause 为 `DbFailure` 或 `ProtocolUnknown`）；claim conflict 是正常 `Ok(Conflict)` 并增加 `claim_conflicts` |
| `prepare_effect` | 审批/lease/预检已知不可执行 | `Ok(Prepared::NoIo)`；registry revision 变化映射待 U16 |
| `begin_dispatch` | IDLE 证明失败/journal started 失败 | `OwnerStop`，不发起 IO |
| `execute_captured` | 发送前失败/发送后坏返回/panic | `DispatchOutcome`，按 D-ERROR 分类 |
| `finish_original` | journal/settle 失败 | `OwnerStop`；settle 失败时 journal 已 durable，由后续 reconcile 处理 |
| `HostDb::recover`/report parse | malformed/重复/DB 或协议错误 | `OwnerStop`；错误不进入 `validate_recovery` |
| `validate_recovery` | 已解析 report 违反 spine stats/债务/invariant | `OwnerStop` |

必须覆盖的边界：空 recover、`timeout_s` 非整数、`R_receive` 被 RTT 吃到 0、`R_dispatch` 被耗时吃到 0、resume 在 `remaining == required` 与 `required == 0` 的行为、token 替换、重复 finish、journal poison、存储失败、协议不确定。

## 5. Obligation ledger、向量与追溯

### 5.1 机械展开

S0a 把 kernel §6.2、checkpoint、私有 manifest 机械展开为私有草案；S0b 在 G1 后把同一机械结果写入 tracked `v25/tests/fixtures/c2_spine/obligation_ledger.json`，并生成 `binding_report.json`。条目形状：

```text
{id, kind, source_ref, source_sha256, test_id|null, status}
```

覆盖 12 Done-when、23 contract families、798 planned cases、516 branch obligations、4,488 function refs。与源文档不一致的条目保持 `UNBOUND`，不“修正”。闭合规则按 `kind` 区分：`case` 与 `branch` 必须有具体 `test_id` 且 `covered:true`；`done_when` 与 `family` 必须有 closure evidence 引用一个或多个 case/branch，不要求单一 `test_id`；`function_ref` 必须有 `source_ref` 与映射到的 branch/case ID 集合（允许多对一），也不伪装成测试用例。closeout 时计数必须为 `12/12,23/23,798/798,516/516,4488/4488`；任一 kind 存在 `UNBOUND`、case/branch 缺 `test_id`、closure evidence 缺失或计数不符即不放行。ledger digest 进 identity manifest，gate 运行时不依赖私有归档。

### 5.2 向量与 delta

- v5 是当前 frozen M0 gate corpus：30 payloads + 1 index = 31 physical files；v1–v4 历史只读。v6 是独立 M1 P0 reference corpus，`milestone_acceptance:false` / `p0_complete:false`，不是验收证据。
- C2 不改 v5/v6、不新增 v6 目录、不改 `v5-applicability.json`。补充控制项进 `v25/tests/fixtures/c2_spine/` 并登记 identity manifest，沿用 C1 先例。
- gate 对六个 delta 分两层验证。第一层只做 observed-reference 保全：按 `{format:"v25-observed-python",v:1,delta_id,trace}` 四字段 canonical object 重算 `python_trace_ref.sha256` 并断言等于冻结引用，同时断言 `closed_ids` 恰为六项、`v25/gate/delta_rules.json` 与 `v25/vectors/v5/deltas/rules.json` 字节相等。第二层才验证 Rust target behavior：逐 delta 断言 `rust_spec_trace_ref.expected_rust` 的机器可判字段，并按每个 rule 的 `allowed_changes.before/after/constraint`、`common_prefix`、`crash_alignment`、`db_postconditions`、invariants 与逐 case target trace 逐项断言目标行为，明确哪些 observed 字段预期改变。禁止把 observed Python trace 当 target expected 做 full equality；也禁止只校验 hash/rules bytes 就声称六 delta 完成。
- 两个追溯面分开：v5 每个 delta case 的逐 case 指针由 C2 receipt 记录；六个 `M1-TARGET:D-*` scenario row 指向未来 `test_pump.py` 的族级 target，不由 C2 discharge。
- v6 已登记 stale metadata/A4 pin/v5 journal/IPC current-vs-target 偏差只能登记或按 applicability overlay 消费，不得改写 frozen bytes。

## 6. 文件级影响

| 文件 | 变更 | 依赖 |
|---|---|---|
| `v25/rust/crates/pump/src/lib.rs` | 新增 `pub mod dispatch; pub mod worker; pub mod plugins;` 及必要 re-export | S1 |
| `src/dispatch.rs`、`src/dispatch/{owner,pending}.rs` | 新增所有权、typestate、input/outcome、lease witness 绑定；lease 算术复用 `clock.rs` | S1–S4 |
| `src/worker.rs`、`src/worker/{reconcile,recovery}.rs` | 新增六步 spine、reconcile/recovery；RoundStats 复用 `types.rs` | S2–S8 |
| `src/plugins.rs`、`src/plugins/{model,tool,resource}.rs` | 新增三类 effect 执行臂 | S5–S7 |
| `src/db.rs`/`db/protocol.rs`/journal 源 | 默认不改；仅 OG-6 批准时新增 gate-fake 加性 seam | OG-6 |
| `Cargo.toml`/`Cargo.lock` | 不改；不新增依赖 | 无 |
| `v25/rust/crates/pump/tests/c2_spine.rs` 与 `tests/c2_spine/*.rs` | 新增 integration driver；按合同族分模块 | S1 起 |
| `v25/tests/test_c2_contract.py` | 新增 C2 L2 stage gate | S10 |
| `v25/tests/test_sql_boundary.py` | 按 OG-7 新增 staged M1-SQL/C2-handoff 入口；不是完整 M1-SQL PASS 证据 | S11 |
| `v25/tests/fixtures/c2_spine/*` | 新增 obligation ledger、binding report、故障矩阵 spec、边界用例、fixture manifest | S0b |
| `v25/gate/c2_build_profile.json`、`v25/gate/c2_identity_manifest.json` | 新增身份/输入/pin/corpus consumption 记录 | S10 |
| `v25/README.md` | PASS 且 owner 批准后追加 stage 状态行 | S12a |
| `docs/reviews/v25-m1-c2-closeout-review-<date>.md` | closeout 独立 review | S12a |
| deviation ledger / conformance matrix | closeout 时追加 C2 覆盖面、handoff 与未覆盖边界 | S12a |
| **不得修改** | `main.rs`、backend-launcher、`types.rs`、`clock.rs`、`registry.rs`、`preflight.rs`、`process_io.rs`、已验收 C1 `provider.rs`/`provider/**`、C1 `resources/**`、`v25/vectors/v5/**`、`v25/vectors/v6/**`、`delta_rules.json`、`rules.json`、`v5-applicability.json`、normalize/compare harness、B1/B2/B3/C1 gate 与 receipt、`test_pump.py`；`db.rs`/`db/protocol.rs`/journal 源默认也不得修改，唯一例外是 OG-6/OG-8 明确批准的加性 seam | 无 |

## 7. 验证与验收

### 7.1 层级与预算

- L0：合同单测。lease/stats/recovery/reconcile/typestate 逐族，墙钟秒级；每次源码改动可跑。
- L1：冻结语料回放。v5 中与 spine 相关的 delta/lease/stats/journal/results/fair 子集，范围以 `v5-applicability.json` 与 obligation ledger 为准；不得缩集。
- L2：`test_c2_contract.py` stage 冻结门。D-* 全族 + owner isolation + phase equivalence + 全部负控 + 故障矩阵 + owner-ruled 当前候选回归集；同一 identity manifest 双 seed 各完整执行；墙钟 ≤30min；evidence ≤512MB。
- L3：`test_sql_boundary.py` 的 C2-scope slice 做一次 PG18 短命 fixture 生命周期；墙钟 ≤1h，fixture RSS ≤1GiB。该生命周期至少包括：fixture 初始化、Rust `HostDb` 两产品连接、九个 reader 的 live readback、control/service 路由、lease/claim/settle/recover 相关 C2 路径、清理/关闭与连接计数审计，以及 §7.3A 冻结的 PGNUM 与 Rust+PG handoff 断言。不得新增第二次 PG18 触点。该 slice 默认覆盖九个 HostDb/spine family，不覆盖 `UI-STRUCTURED`，因此不是完整 M1-SQL 十 family。

### 7.2 L2 gate 形状

沿用 B3/C1 先例：单文件 Python gate、pinned offline Cargo cache、`sandbox-exec`、`env -i`、`cargo +1.96.0 … --locked --offline`、默认 `gate-fake`、`O_EXCL` 输出、build profile/identity manifest、单行 canonical JSON receipt、秘密扫描、0700/0600 私有证据。development receipt 恒 `acceptance=false`；最终 L2 双 seed 全绿才可签发 `c2_acceptance=true`。默认固定双 seed 为 `--seeds 0,25`（沿 C1 先例；若权威 gate 复核要求其他双值，必须在 G1 明确签署，U13）。每个 seed 前后各做一次 identity 快照，四次 `(path,size,sha256)` 聚合必须相等，并同时核 HEAD、index、worktree 与实际消费字节；运行期间不做 Git 写。receipt 必须记录每 seed/合计 wall seconds、evidence bytes、seed result、normalized digest 与 identity check digest。

通用命令面至少包括：

```bash
cargo +1.96.0 fmt --manifest-path v25/rust/Cargo.toml --all -- --check
cargo +1.96.0 clippy --manifest-path v25/rust/Cargo.toml --workspace --all-targets --no-default-features --features gate-fake --locked --offline -- -D warnings
cargo +1.96.0 build --manifest-path v25/rust/Cargo.toml --workspace --bins --no-default-features --features gate-fake --locked --offline
cargo +1.96.0 test --manifest-path v25/rust/Cargo.toml --workspace --no-default-features --features gate-fake --locked --offline
cargo +1.96.0 check --manifest-path v25/rust/Cargo.toml -p pg-agent-pump --bin pg-agent-pump --no-default-features --features live-http --locked --offline
```

live-http 只编译/配置检查，不实例化、不解析真实 provider 域名、不发送请求。

### 7.2A 当前候选回归边界

C2-12 的“当前候选全回归”不得被模糊放大。沿用 C1 §10.4 的 owner-ruled 先例，G1/G3 必须冻结精确回归命令集。默认最低集合是：当前 workspace/pump 在 `gate-fake` 下全测试、B1/B2/B3/C1 保护字节与 identity blob 复核、owner 明确选择的当前树必要回归。B1/B2/B3/C1 的旧完整 L2 脚本不默认在 C2 树重跑；若 owner 要求重跑任一旧完整 L2，必须在 G1/G3 单独授权、列出命令并计入预算。不得仅引用历史 receipt 代替当前树回归，也不得把“重跑全部前序 gate”写成无边界义务。

### 7.3 测试矩阵

| C2 条目 | 主要证明 |
|---|---|
| C2-01 claim/lease/路由 | DB wire fake 脚本、固定路由穷尽、lease 边界与 token/epoch 绑定 |
| C2-02 prepare 捕获 | 输入/批准/lease sample（含 reader-generation）、timeout/deadline/ticket/driver_epoch/original token 完整；capture→spawn 无 DB invalidation；无第二资格；revision 变化负例 |
| C2-03 execution input 隔离 | 字段穷尽解构、`Send + 'static`、无 owner/DB/journal/registry capability 引用；final gate 只能捕获封闭 facts 的负控/静态审计 |
| C2-04 三类共用接口 | model=Fake provider；tool=B3 preflight/launcher/process_io 最小真实进程；resource 按 OG-4 |
| C2-05 NoIo | started 前 no-I/O 与普通 finished/省略 no_io 的 started 后已知未发送路径分清；journal finished→settle 顺序；history 写入数 0；恢复不二次执行 |
| C2-06 finish | owner 解释原 facts；原 token finish/settle；facts 保留 |
| C2-07 reconcile | 同/异终态、token replacement、重复 finish |
| C2-08 RecoveryReport | 全字段、重复、domain error、malformed、has_more/manual-only、applied=0/16 边界；malformed/duplicate 必须证明在 `HostDb::recover`/parse 边界映射 `OwnerStop`，而不是被 `validate_recovery` 当普通 outcome |
| C2-09 三恢复查询 | 原排除集、首现顺序、保序去重 |
| C2-10 RoundStats | 20 字段、merge、progress、C2/C3 字段归属 |
| C2-11 六 delta | observed hash/rules 保全 + `delta_rules` target behavior 双层验证；逐 delta 列出 before→after 与 invariant case；D-TOOLLEASE 逐 mode，D-ERROR panic 分类经 U17/U18 绑定；逐 delta 机器断言 `rust_spec_trace_ref.expected_rust`；无第七豁免 |
| C2-12 故障/取消/存储失败 | 故障矩阵 + owner-ruled 当前候选回归集 + 债务保留 |

故障矩阵：故障点 F0 claim 前、F1 claim 后、F2 reread 后、F3 prepare 后、F4 IDLE 证明后、F5 journal started 后、F6 IO 中、F7 IO 后 journal finished 前、F8 journal finished 后 settle 前、F9 settle 后；故障为 DB 错误、协议不明、journal 写失败、journal poison、stop 请求、plugin panic（仅 F6）。矩阵不能只写一条通用断言：fixture spec 必须逐格或逐具名场景列出 expected `OwnerStop`/`DispatchOutcome`、debt IDs、journal 记录、settle 次数、old-token RPC 数、外部 IO 计数与 N/A 理由。通用不变量是**故障后不得有新增外部 IO**（不是总 IO 次数为 0；F6/F8 允许故障前已发生 IO），已在飞且未收尾的 effect 在债务中，settle 次数 ≤1，replacement token 后旧 outcome RPC 为 0，DB/journal 故障只产生 `OwnerStop`、不产生普通 tool failure。F0 无 effect 时债务必须为空，F0+plugin panic 等无意义组合同样必须显式标 N/A。

`phase equivalence`：用 single/fair 两个 Selection 桩驱动同一组 spine 函数，固定序列来自向量，不实现 RR/cursor/streak；同场景下 DB 调用序列、journal 记录序列、IO 次数必须一致。若原定义不同，以原源码/权威文档为准（U12）。

### 7.3A SQL boundary 与 handoff 闭集

默认 C2 scope 必须在 S11 fixture/binding report 中冻结为 family→case/test_id 映射，不允许只有散文描述：

1. **包含的 M1-SQL family**：`LOGIN-TWO`、`SESSION-FIVE`、`RPC-CLOSED`、`ROUTE-R15`、`TX-COMMIT`、`TX-ROLLBACK`、`CLOCK-BOUND`、`IO-IDLE`、`COMMIT-UNCERTAIN`。**排除**：`UI-STRUCTURED`。每个包含 family 至少有一个具名 `C2SQL-*` test_id；每个排除 family 必须 fail-closed 为 pending/not_claimed，不得静默缺席。owner 可在 OG-7 缩小或重分派该集合，但不得把它留成运行时解释。
2. **`PGNUM/i_live_reader_readback`**：默认逐行覆盖 frozen `registry/pg_numeric_identity.json` 中 10 个 R-origin accepted row：`APPROVAL-00-R-H`、`APPROVAL-00-R-P`、`APPROVAL-01-R-H`、`APPROVAL-01-R-P`、`APPROVAL-02-R-H`、`APPROVAL-02-R-P`、`APPROVAL-04-R-H`、`APPROVAL-04-R-P`、`APPROVAL-05-R-H`、`APPROVAL-05-R-P`。每行必须沿 `host_scope_installs → target[index]["I"] → I_reader` 链做 live PG readback/对比；row id、输入 digest、readback digest、exact result 全进 evidence。少行、跳过行、用 B3 replay 代替 live readback，或只查静态文件即 FAIL。
3. **`LANG-LIFECYCLE/rust_pg`**：不是“HostDb 能连接 PG”的同义词。默认定义为同一次 PG18 生命周期内的组合证据：Rust artifact 经 B3 preflight/launcher/process_io 完成 prepare/invoke/inspect/release 生命周期，且在每次外部 process 阶段前后两 HostDb 连接均证明 IDLE；同时 C2 的九个 reader live readback 与路由/事务证据通过。若该组合未闭合，receipt 只能写 `partial` 或 `not_discharged`，不得写 `discharged_for_c2_scope`。
4. `discharged_for_c2_scope` 的含义仅限上述闭集。receipt 必须有统一 `l3_scope` 对象，附 `scope_digest`、`included_families`、`excluded_families`、`pgnum_rows` 与 `rust_pg_evidence_digest`；任一字段缺失时两项 handoff 状态都降级为 `partial`，且 closeout 不得声称 handoff 完成。

### 7.4 Receipt 与收口

receipt 至少包含：

```text
{stage:"C2", base_commit, candidate_tree_digest, build_profile_digest, identity_manifest_digest,
 seeds:[{seed,result,wall_seconds,evidence_bytes,normalized_digest,identity_before_digest,identity_after_digest}],
 l2:{total_wall_seconds,total_evidence_bytes,identity_checks_equal:true,head_index_worktree_checked:true},
 ledger:{done_when:"12/12",families:"23/23",cases:"798/798",branches:"516/516",refs:"4488/4488"},
 delta:{per_case:[...],observed_reference_ok:true,rules_bytes_equal:true,hash_domain_ok:true,
        target_behavior_ok:true,target_digest,expected_rust_ok:true,
        scenario_rows_discharged:false,scenario_target_binding:"unbound:test_pump.py"},
 l3_scope:{scope_digest,included_families,excluded_families,pgnum_rows,rust_pg_evidence_digest},
 handoffs:[{id:"PGNUM/i_live_reader_readback",status:"discharged_for_c2_scope",evidence_digest,command:"M1-SQL"},
          {id:"LANG-LIFECYCLE/rust_pg",status:"discharged_for_c2_scope",evidence_digest,command:"M1-LANGUAGES"}],
 l3:{lifecycles:1,evidence_digest},regression:[{gate,result}],
 resource_real_backend,not_claimed:["M1 complete","M1-SQL full gate","M1-LANGUAGES full family","C3","C4","C5","G"]}
```

closeout 必须更新 `v25/README.md`、conformance matrix、deviation ledger 与独立 closeout review。C2 PASS 不关闭 M1，不授权 C3/C4/C5/G 省略；`M1-SQL` full gate 与 `M1-LANGUAGES` full family 仍由 G 闭合，C2 只按 §7.3A 闭集提供两项精确 handoff 的 discharge/partial 证据，不得外推；final PASS receipt 中两项必须是 `discharged_for_c2_scope`。

## 8. UNBOUND 登记

| ID | 未知项 | 关闭方法 | 阻塞 |
|---|---|---|---|
| U1 | C1 provider 集成绑定：`PreparedCall`/facts/history 类型、同步 `send_with_clock` 的 `&mut SendContext`、`DeadlineGuard` owner-retention/interpret-post、ticket/driver_epoch/deadline 类型与 `Send + 'static` 可行性 | 读已验收 C1 源与 receipt；S0b compile probe | S5 |
| U2 | B3 `RegistryEntry`/`PreparedExecution`/`spawn_prepared`/`run_once` 签名与 facts | 读 B3 源 | S6 |
| U3 | `HostDb` 方法名、session 路由、IDLE 查询、失败类型 | 读 `db.rs`/`protocol.rs` | S3/S4 |
| U4 | journal writer API、started/finished/no_io 形状、poison API | 读 journal 源、v5 journal 向量、A3 deviation | S5 |
| U5 | lease 单位/类型、timeout 非有限/负值处理、现有 `clock.rs` 是否完全覆盖合同 | 读原源码、`clock.rs` 与边界向量 | S1 |
| U6 | RoundStats 字段类型/merge/字段归属、recovered 递增依据、债务排序 | 读 v5 stats 向量与原源码 | S2 |
| U7 | 现有 `db::RecoveryReport/RecoveryOutcome` 字段、`HostDb::recover` 形状/调用点、三 journal 身份与排除集 | 读 `db.rs`、`v24/sql` 与原源码 | S2/S7 |
| U8 | reconcile 决策矩阵每格原分支 | 读原源码逐格引用 | S7 |
| U9 | resource 类型集合 | 读 kernel/原源码；否则 OG-4 | S7 |
| U10 | 取消信号语义 | 读原源码；真实信号归 C4 | S8 |
| U11 | Epoch 推进语义、在飞槽基数 | 读 kernel/原源码 | S3 |
| U12 | v5 回放格式/范围、capture 比较接口、phase equivalence 原义 | 读 applicability/harness | S9 |
| U13 | gate seed、exit code、receipt/manifest schema、命令 flags、C1 gate 文件名、MAX_WIP、M1-SQL 条款 | 读 B3/C1 gate/kernel | S10/S11 |
| U14 | 12/23/798/516/4488 逐字展开 | S0a 私有草案 + S0b tracked ledger 机械展开 | S0a/S0b |
| U15 | Cargo panic 策略、沙箱真实进程、PG18 可用性 | 读 manifest 与环境探测 | S5/S6/S11 |
| U16 | 预 spawn lease 拒绝 outcome、registry revision 变化映射、NoIoReason 成员 | 读 v5 向量期望 trace | S4/S6 |
| U17 | D-ERROR panic/pre-send/post-send 分类与原源码分支 | 读 v5 D-ERROR 向量与原源码逐分支绑定 | S5 |
| U18 | async plugin panic capture 机制、同步 C1 model API 的 async wrapper 选择与 input/future `Send + 'static` 可行性 | 读 C1/B3 实际类型并用 compile probe 验证 tokio spawn/spawn_blocking/JoinError 路径 | S5/S6 |
| U19 | `LeaseObservation !Send`、reader-generation 当前性与 `FinalGate Send+Sync` 的紧前 lease seam | S0b 对照 `clock.rs`/`db.rs`/`preflight.rs`；先尝试证明 capture→spawn 无 DB invalidation，否则按 OG-8 选择 additive Send helper 或 owner-approved split；无合法 seam 即阻塞 | S1/S6 |

停止规则：任一步骤依赖的 UNBOUND 未关闭时，该步骤不开始。不得用默认值绕过，不得改向量或放宽 gate。

## 9. 执行索引

Size 沿用 kernel 5–7 人日总量；下表按 6.25 人日规划分配（各步共享同一递增测试底座，不是串行加价的承诺），只是资源控制口径。任一超支必须上报 owner，不得缩范围或暗中超预算。

| 工作项 | Goal | Done when（可证伪） | Key files | Dependencies | Size |
|---|---|---|---|---|---:|
| S0a 只读准备（G0） | 验证归档、机械展开私有草案、绑定 API/UNBOUND 草案 | archive/manifest/count/hash 全对账；私有 ledger/binding 草案生成；U1–U19 有候选 source_ref；无 tracked 写入/产品代码 | archive、私有 evidence | owner G0 | 0.25 |
| S0b post-G1 绑定 | 写 tracked ledger/binding report，复核 C1/API/UNBOUND，取得 G2 | tracked ledger digest 与 binding report SHA 固定；U1–U19 关闭或明确阻塞；G2 签署；仍无产品代码 | `fixtures/c2_spine/obligation_ledger.json`、`binding_report.json` | G1、C1 receipt | 0.25 |
| S1 lease 绑定 | 复用并验证 `clock.rs` D-LEASE 算术，经 OG-8/U19 绑定执行侧 LeaseSample | trunc/ceil、strict>/>=、required−1/= /+1、非有限/负值、墙钟 ±24h、重启/坏样本零外呼全过；capture→spawn DB invalidation 为零或经 OG-8 seam 动态拒绝；无第二套 lease 算术；final-gate seam 合法 | `clock.rs` 合同测试、`dispatch/pending.rs`、c2 tests | S0b/G2/U5/U19/OG-8 | 0.25 |
| S2 stats/recovery 纯逻辑 | 验证现有 RoundStats、实现 validate 纯部分、复用并合同验证现有恢复查询 | 20 字段/merge/progress/保序/malformed/duplicate/applied=0/16 全过；无平行 stats 类型；无第二套三查询实现 | `types.rs`/`journal.rs` 合同测试、`worker/recovery.rs` | S0b/G2/U6/U7 | 0.5 |
| S3 owner/typestate/input | OwnerCore/Pump/Permit/PendingDispatch/ExecutionInput | input 无 owner/DB/journal/registry capability 引用的编译与字段穷尽证明；final-gate capture 负控；typestate 防误用；runtime/drop 顺序明确 | `dispatch/*`、`lib.rs` | S1/OG-6/OG-8 | 0.5 |
| S4 claim/prepare | 固定路由、原 token reread、IDLE、NoIo 判定 | DB fake 路由/lease/token/revision/NoIo 负例全过 | `worker.rs`、`dispatch/*` | S3/U3/U4/U16 | 0.5 |
| S5 model 路径 | execute/finish 走 C1 Fake provider | started→IO→finished→settle、D-NOIO/D-TOKEN/D-ERROR model 全过；async panic capture 经 U18 绑定 | `plugins/model.rs`、`worker.rs` | C1 PASS/U1/U18/S4 | 0.75 |
| S6 tool 路径 | execute 走 B3 preflight/process | D-TOOLLEASE 逐 mode、真实进程最小用例、panic/unknown/facts 全过；无外部任意 FinalGate/PreparedExecution 入口 | `plugins/tool.rs` | B3/U2/U19/OG-8/S4 | 0.75 |
| S7 reconcile/recover/resource | 决策矩阵、`HostDb::recover` 集成、resource arm | U8 每格有原引用；三查询保序；resource 按 OG-4 证明或明确 not_in_m1_c2 | `worker/reconcile.rs`、`plugins/resource.rs` | S2/S5/S6/U7–U9 | 0.5 |
| S8 停止/债务/故障矩阵 | StopHandle/OwnerStop 与全故障矩阵 | F0–F9 × 故障类逐格 expected 全过；故障后无新增 IO；债务保留 | `dispatch/owner.rs`、c2 tests | S5–S7/U10 | 0.5 |
| S9 向量/phase equivalence | v5 适用 rows、delta observed hash+target behavior、single/fair 等价 | 相关 v5 rows 全过；四字段 hash/rules bytes 全对；六 delta 的 `rust_spec_trace_ref.expected_rust` 与 `allowed_changes` target 断言全过；phase equivalence 过 | c2 tests、fixtures | S1–S8/U12 | 0.5 |
| S10 L2 gate | `test_c2_contract.py`、profile/manifest、固定双 seed、owner-ruled 回归 | L2 ≤30min/evidence ≤512MB；seed 0/25（或 G1 另签固定双值）完整执行；四次身份快照一致；G1/G3 冻结回归集全绿；receipt acceptance 候选 | `test_c2_contract.py`、gate JSON | S9/U13 | 0.5 |
| S11 L3 SQL boundary | 一次 PG18 生命周期按闭集 discharge 两项 handoff | 九个包含 family 的 case/test_id 映射冻结；10 个 R-origin accepted row live readback exact；Rust+PG 组合证据全；≤1h/RSS≤1GiB；无第二 PG 触点；不声称 full M1-SQL/M1-LANGUAGES | `test_sql_boundary.py` | S10、PG18、OG-7 | 0.25 |
| S12a closeout artifacts | 生成最终 receipt、README、matrix、ledger、独立 review；不 commit | receipt 字段闭集完整；not_claimed 正确；review 确认无 UNBOUND/无虚构；最终 receipt/tree/path hash 固定 | docs/reviews、README、ledger | S10/S11 | 0.2 |
| S12b closeout commit | G3 后逐路径 add 并创建 stage closeout commit；不 push | 暂存路径与 G3 签署集合逐项相等；无 `--no-verify`；commit 后工作树差异如实；G4 前不 push | Git closeout commit | S12a/G3/OG-3 | 0.05 |

实施顺序不可颠倒：S0a（G0）→ G1 → S0b → G2 → S1/S2 → S3 → S4 → S5/S6 → S7 → S8 → S9 → S10 → S11 → S12a → G3 → S12b closeout commit；G4 单独决定 push。标“原子”的组合必须同次落地：OG-6/OG-8 seam 与首个使用测试；gate、manifest、ledger digest；closeout 文档与 receipt。

## 10. 风险、停止码与使用规则

### 10.1 风险

1. C1 已验收但 provider ownership/API 与 C2 spine 集成不符：U1/G2 未闭合前不写 model arm。
2. 当前候选回归失败：每步跑 owner-ruled 最低回归集；发现冲突先上报，不放宽保护字节/identity blob 复核，也不擅自扩大为旧完整 L2。
3. 工作量被 798/516/4488 放大：不得缩集，超预算上报。
4. L2 超时：单 binary、ManualMono、不 sleep，真实进程只保留必要证明。
5. `panic="abort"` 使 D-ERROR panic 分支不可测：U15 阻塞。
6. 数值一致性：int 截断/ceil/f64 必须与 Python 边界向量一致。
7. hash 域误读：必须按四字段 canonical object，不得退化为 `/trace` 或文件 bytes。
8. RepoPrompt 工具操作：实施会话不要把 `prompt-exports*` 路径放进 selection，不要把 physical worktree 加为 workspace folder，`context_builder` 只传 schema 支持参数（见 `docs/investigations/repoprompt-context-builder-worktree-projection-2026-11-26.md`）。

### 10.2 停止码

| 停止码 | 触发 |
|---|---|
| `C2-STOP-NOT-AUTHORIZED` | 无所需 G0/G1/G2/G3/G4 或 OG-1/2/3 签署即实施 |
| `C2-STOP-C1-NOT-PASSED` | C1 receipt/commit 缺失或无法验证 |
| `C2-STOP-ARCHIVE-MISMATCH` | archive/MANIFEST/count/hash/文件身份不符 |
| `C2-STOP-UNBOUND` | 当前步骤依赖的 U* 未关闭 |
| `C2-STOP-FROZEN-DRIFT` | v5/v6/delta rules/B1–C1 gate 或 receipt bytes 漂移 |
| `C2-STOP-REGRESSION` | owner-ruled 当前候选回归集或 cargo 命令面失败 |
| `C2-STOP-BUDGET` | L2/L3 时间/evidence/RSS 超预算 |
| `C2-STOP-PG-INFRA` | PG18 或 sandbox 基础缺失；按基础设施错误退出，不记功能失败 |
| `C2-STOP-SCOPE` | 需要新增 SQL/依赖/网络/live provider/execution backend/第七 delta 豁免 |

### 10.3 使用规则

- 本计划只在 owner 签署后授权实施；签署前全部义务保持 `implemented=false/covered=false`。
- 不得在实现中删除或弱化 UNBOUND；不得把静态映射、L0/L1 或 development run 写成 PASS。
- 不得修改 frozen vectors、前序 gate/receipt、provider key 边界或证据保留规则。
- 不新增 SQL；`SQL_LOAD_ORDER=N/A`。
- 不 commit、不 push，除非 OG-3 与 owner 另行明确授权。

## 11. 残余开放问题

以下问题不能凭当前证据单方面裁决，必须在对应 owner gate 关闭：

1. OG-2：归档是流式读取还是授权落盘解包。
2. OG-3：C2 branch/base/WIP/closeout/push 的精确 Git 路由，以及 kernel/AGENTS 语义调和；若 owner 不批准 local-only/defer-push 例外，closeout PASS 后必须 push。
3. OG-4：resource 类 M1 最小集合与是否允许 `resource_real_backend:"not_in_m1_c2"`。
4. OG-6：是否需要对冻结 DB/journal 文件增加 gate-fake 注入 seam。
5. OG-7：staged `test_sql_boundary.py` 所有权解释是否成立；若 owner 要求 C2 完成含 `UI-STRUCTURED` 的完整 M1-SQL，则必须重规划而不是实施。
6. OG-8：lease/final-gate seam 采用 additive `Send` clock helper 还是 owner-approved preflight/execution split；若两者都拒绝，C2 tool arm 阻塞。

其余技术未知项均已转入 U1–U19，必须在实施步骤前由源码/向量/文档证据关闭，不再作为计划级开放问题。

## 12. References

- `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md` — M1 kernel、依赖图、C2 row、命令面、向量保全。
- `docs/plans/v25-m1-completion-recovery-2026-11-12.md` — C2 产品合同、C2-01…C2-12、测试命令、文件影响、PG serial point。
- `docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md` — L0–L3 测试金字塔、预算、C2 L2/L3。
- `docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md` — B3 handoff、G0/G1 签署与 gate 风格模板。
- `docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md` — C1 边界、v6/provider 先例、scenario binding、C2 receipt 起点。
- `docs/reviews/v25-m1-c1-closeout-review-2026-11-28.md` — C1 PASS、receipt SHA、candidate/WIP chain、覆盖与边界。
- `docs/reviews/v25-m1-c2-preparation-checkpoint-2026-11-11.md` — 私有准备终态、计数与 NOT_STARTED。
- `docs/reviews/v25-m1-c2-delta-reference-domain-2026-11-11.md` — 六 delta hash domain correction。
- `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md` — A3 poison、v6 stale metadata、B3 deviations。
- `docs/investigations/repoprompt-context-builder-worktree-projection-2026-11-26.md` — Context Builder/Oracle 操作风险。
- `v25/README.md` — stage 状态日志（不是 spec）。
