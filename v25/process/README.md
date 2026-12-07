# v25-process

状态：E2 `v25-process-invoke-v1` 在 M1–M4 repair 后为当前 green。最新实跑：`cargo fmt --check` exit 0、`cargo clippy --workspace --all-targets --locked --offline -- -D warnings` exit 0、`cargo test --locked` **62/62 passed**、`build_vectors` + 完整 conformance gate **exit 0**（run `E2-20261207T115907Z-local`，`E2 conformance verdict=pass_green coverage=complete`，39/39 vectors）。fault report schema `v25-process-fault-report-v2`、`verdict="complete"`，20/20 §5.5 required injection points 全部具备实际 injection consumption，**未缩减 required injection set**。M2 后 executor observation metadata 逐层传播 exact exit/signal/timeout/stderr truncation/cleanup/manual/residual debt 状态；E2 runner 对 success、typed-error exit 3、timeout、signal、stderr truncation、pre-spawn 与 cleanup-debt cases 断言 exact metadata，不再依赖 hard-coded false/None。

历史说明（保留为过程真相）：B2/B3 repair 曾是 pre-M1–M4-repair baseline；本轮曾出现并发会话把工作树改写为 schema `v3` / `complete_with_deviations` 并将 6 个 pre-spawn 注入点移出 required set 的中间态，该收窄已被放弃。当前 v2 保留全部 20 个 required 点；旧 B2/B3 green 不得作为 M1–M4 后的当前接受证据。

权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md` §11。权威实施计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §7。当前接受证据：`docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md`。E2 原始 review/evidence `docs/reviews/v25-e2-process-invoke-review-2026-12-07.md` 与 B2/B3 修复 review `docs/reviews/v25-b2-b3-repair-2026-12-07.md` 仅作历史记录；前者已标记 superseded。

## 范围与硬边界

E2 实现自包含 one-shot process invoke profile：

- `ProcessDescriptorV1` closed object、canonical digest、args schema closure、exact env/limits/resource/retry policy；
- ArtifactRef binding、artifact bytes digest、runtime identity digest；
- exact canonical invoke request（canonical JSON + exactly one LF，≤1 MiB）；
- strict response frame（exactly one LF-terminated frame，≤64 KiB；success `result={value[,meta]}`；typed error exit 3；`meta` 仅允许非负 safe-integer `wall_ms`）；
- POSIX one-shot spawn：absolute argv0 + `/dev/fd/N` script argument，无 shell/PATH 解析，`env_clear` 后精确 env，new process group，piped stdin/stdout/stderr，deadline，bounded concurrent drain，direct-child reap，process-group cleanup verification；
- verified-bytes fd policy：artifact verify 时读入的 bytes 不再按原 artifact path reopen；spawn 前写入私有 0700 目录中的 0600 backing file，rewind 到 offset 0，解释器只接收 `/dev/fd/N`；parent 仅在 `Command::spawn` syscall 窗口临时清除该 fd 的 CLOEXEC，spawn 返回后立即恢复；该 fd 从 ambient inheritable-fd closer 中豁免，其余 inheritable non-CLOEXEC fd 仍在 `pre_exec` 中关闭；backing file 保留到 direct child 结束后删除；
- §11.4 closed classification：pre-spawn/spawn proof ⇒ `known_not_sent`；valid exit0/exit3 frame ⇒ `responded_*`；timeout/signal/非 0/3/bad frame/stdout cap ⇒ `send_uncertain`；stderr cap 只截断并记 `stderr_truncated`；cleanup failure 是 orthogonal debt，不抹掉完整响应；
- core `Executor` port implementation：必须 committed boundary，execution/attempt/ticket/reservation/input digest/ArtifactRef 全部匹配后才允许唯一 external IO；不自动 retry。

E2 明确不包含：

- PostgreSQL、真实 provider、网络、数据库、daemon、session、host import、prepare/release/inspect；
- V24/V26 code dependency 或逐字节兼容目标；
- Windows support；crate 在非 Unix target 上 `compile_error!`；
- 通用生产 sandbox、seccomp/namespace/cgroup/资源隔离；
- executable mode 执行。macOS 没有可用 `fexecve`/`execveat`，且 `execve("/dev/fd/N")` 对脚本与 Mach-O 都失败；当前 executable mode 显式 unsupported/fail-closed，不静默 fallback 到 path exec。

script mode 现在是 verified-bytes/private-fd execution：verify 时读取并 digest 的 bytes 被固定到私有执行文件，解释器执行 `/dev/fd/N`，生产路径不在 verify 后按原 artifact path reopen 执行。E2-ART-004 在全部 artifact/runtime verification 完成后的 `spawn.before` 做 rename replacement；vector 期望 `responded_ok` 是因为闭合生效、执行的是 replacement 前已核验 bytes，不是放宽 expected。unit tests 同时覆盖 rename replacement 与 in-place truncate/write。

## 工具链与依赖纪律

- Rust toolchain：`1.96.0`；edition `2024`，`rust-version = "1.96.0"`。
- 直接依赖只有：`v25-core = { path = "../core" }` 与 `libc = "=0.2.186"`。
- `Cargo.lock` 已固定；所有 cargo 命令使用 `--locked`。
- 无 serde/async runtime/network/database/provider/wasmtime/V24/V26 dependency。
- fixture 是 Python standard-library-only script，只由 runner/test materialize 到临时目录；不写 repo 外共享状态，不访问网络/provider/database。

## 模块地图

- `src/descriptor.rs`：descriptor closed schema、env forbidden-key policy、canonical digest。digest domain 为 `v25.process.descriptor.v1\0`。
- `src/artifact.rs`：artifact/runtime verification。artifact digest domain 为 `v25.process.artifact.v1\0`；runtime identity digest domain 为 `v25.process.runtime.v1\0`。
- `src/frame.rs`：strict invoke request/response frame encode/decode 与 byte/depth/key limits。
- `src/execution_fd.rs`：私有 verified-bytes execution file、rewind、CLOEXEC spawn-window guard 与 backing-file lifecycle。
- `src/spawn_unix.rs`：POSIX spawn/pipe pump/deadline/reap/process-group cleanup/fd policy，以及 conformance-only spawn/pipe lifecycle instrumentation。
- `src/faults.rs`：自包含 E2 FaultController；closed declaration validation、严格 `at` 唯一、按声明顺序 one-shot consumption，并区分 `injection` 与 `scenario_coverage`。
- `src/classify.rs`：closed classification table 与 `ExecutionObservationMetadata` projection；timeout/signal/exit code/stderr truncation/cleanup debt 按 `Value`/`NotApplicable`/`Unknown` 三态传播，unknown 不伪造为 false/None。
- `src/profile.rs`：`v25_core::ports::Executor` implementation。`wire_sha256` 是 exact request wire bytes 的 plain SHA-256；`input_bytes_sha256` 使用 core input digest domain；completed/pre-spawn/io-after-spawn observations 均携带显式 metadata，cleanup failure/unproven 产生 orthogonal manual/residual debt 而不抹掉完整响应。
- `src/fixture.rs`：test/conformance-only fixture materialization helpers。
- `fixtures/invoke_fixture.py`：offline fake backend，能产生 legal/malformed/lifecycle/cap cases。
- `src/bin/v25_process_build_vectors.rs`：生成 canonical pinned vector file 与 embedded vector digest。
- `src/bin/v25_process_conformance.rs`：E2 runner，执行 39 个 process_fixture vector 并生成 manifest/receipt/coverage/fault report。

## Vectors 与 artifacts

输入 vectors：

- `vectors/e2_vectors.json`：39 个 vector（原有 29 个 vector id/expected 均保留，另有 10 个 derived split vector），按 `vector_id` UTF-8 byte order 排序；canonical compact JSON，无 trailing LF。M1–M4 repair 后该文件由 `v25_process_build_vectors` 重新生成；vector definitions 无需改变，因为既有 vector ids 已覆盖 metadata cases，新增精确性由 conformance runner 对 observation metadata 的断言承担。派生 vector 只用于满足同一 vector 内 injection point `at` 严格唯一：原 vector 中重复 `at` 的后续 declaration object 全局保留在 derived vector 中，未删除 declaration、未弱化 expected。

生成 artifacts：

- `conformance/e2_manifest.json`
- `conformance/e2_receipt.json`
- `conformance/e2_coverage.json`
- `conformance/e2_fault_injection_report.json`

runner 写出的 artifacts 在 Unix 上强制 `0600`，并扫描常见 secret/provider marker。它们不包含 secret、raw prompt、provider content 或未截断 stderr。

## 测试与 gate

单元/集成测试：

```bash
cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked
```

最终实跑结果：exit 0，62/62 passed。

格式检查：

```bash
cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml -- --check
```

最终实跑结果：exit 0。

Clippy（warnings denied）：

```bash
cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
```

最终实跑结果：exit 0。

E2 conformance 固定命令（从仓库根执行）：

```bash
cargo +1.96.0 run \
  --manifest-path v25/process/Cargo.toml \
  --locked \
  --bin v25_process_conformance -- \
  --milestone E2 \
  --manifest v25/process/conformance/e2_manifest.json \
  --vectors v25/process/vectors/e2_vectors.json \
  --receipt-out v25/process/conformance/e2_receipt.json \
  --coverage-out v25/process/conformance/e2_coverage.json \
  --fault-report-out v25/process/conformance/e2_fault_injection_report.json
```

最终实跑结果：exit 0；stdout 为 `E2 conformance verdict=pass_green coverage=complete`。

命令语义：

- `--milestone E2` 必须显式提供；
- manifest/vectors/receipt/coverage path 必须显式提供；fault report path 有默认但固定命令显式传入；
- runner 只有 receipt `verdict="pass_green"`、coverage `verdict="complete"` 且 fault report `verdict="complete"` 时 exit 0；
- malformed input、digest mismatch、vector failure、infrastructure error、coverage incomplete、unused required injection point 或 artifact 权限/内容检查失败均 exit 非零。

## Fault-injection 说明

E2 vector file 中的 fault objects 使用 §5.5 闭集 `(at,action,args)`。`src/faults.rs` 的 controller 在任何场景执行前校验 object shape、exact key closure、字符串 `at/action`、object `args`、20 个 closed E2 injection points 与 closed actions；同一 vector 内 `at` 严格唯一。运行时 consumption 必须按声明顺序、one-shot；错误顺序、action mismatch、意外 consumption 或未消费 declaration 都会使该 vector 失败。声明本身永远不会生成 coverage。

每条 consumption record 携带 `(vector_id, at, action, sequence, kind)`。`kind="injection"` 只在 declaration 选择/驱动具体 conformance instrumentation、fixture fault 或 harness-owned invalid input，并且 runner 观察到对应 effect predicate 后记录；`kind="scenario_coverage"` 用于语义套件、补充 negative cases 或不足以证明 named-point causal injection 的覆盖。fault report schema `v25-process-fault-report-v2` 分行聚合 injection consumptions 与 scenario coverage；任一 required injection point 没有 `injection` consumption 时 report 为 `incomplete` 且 gate 红。当前冻结态 20/20 required 点均有 injection consumption，report 为 `complete`。

**injection 定义的精确边界（供审阅者判断）**：对 `descriptor.load` / `descriptor.validate` / `artifact.resolve` / `argv.build` / `env.build` / `frame.encode` 这 6 个 pre-spawn 构造点，`kind="injection"` 的含义是「harness 安装了 declaration 指定的 invalid/tampered input，并观察到对应的 exact refusal predicate」，而**不是**「executor 运行时管线内部存在该名字的 hook」。其中 `descriptor.load` / `descriptor.validate` 的 predicate 是 descriptor parser 的拒绝断言，executor 本身不运行；`argv.build` / `env.build` / `artifact.resolve` 的 predicate 是 executor 运行后在 descriptor binding 校验处被拒。审阅者若要求更严格定义（仅 runtime hook 算 injection），这 6 点应重分类为 `scenario_coverage` 并相应缩减 required set——但那是对计划 §5.5 的偏离，本实现未采用。

主要诚实 injection 机制包括：action-selected malformed response fixture；stdin/stdout/stderr pipe boundary corruption/over-cap instrumentation；deadline/exit/reap/process-group kill lifecycle events；`spawn.exec_error_pipe` target-not-started injection；artifact verify byte corruption hook；`spawn.before` extra-fd 与 artifact replacement hooks；`cleanup.verify` forced-unproven injection。`E2-ART-004` 的 B2 语义为：artifact 在 verify 之后被替换，但执行的是 **verify 时已核验的字节**（verified-bytes 私有执行 fd），替换后的字节不进入执行，expected 为 `responded_ok`。`E2-CLASS-007` 的 survivor case 由 fixture 返回 descendant pid/pgid metadata，runner 证明 descendant 与原 process group 相同且在 cleanup 后不存在。正常 production constructor 不启用这些 conformance-only hooks。

对 descriptor/argv/env/artifact resolution 这类 pre-spawn validation points，只有 declaration 被 `expect_next_fault` 对齐、runner构造对应 invalid/tampered input 并观察到 exact refusal 时才记 `injection`；额外 validation suite 或 semantic negatives 只记 `scenario_coverage`。该模型仍不是生产 fault-injection framework；它只证明 reference profile 在受控离线 fixture 中的 closed behavior。

## 规模说明

计划预估 E2 约 1.5–2.5k 行 Rust + fixture/vectors。当前 Rust/fixture 约 5.3k 行，主要原因是：

1. 39 个 vector 均显式执行，而不是只检查 vector 文件存在；runner 本身约 2.0k 行；
2. POSIX pipe pump、fd policy、deadline/reap/process-group verification 需要平台分支以外的显式状态机；
3. descriptor/frame/artifact/classify/spawn/profile 均带窄单元测试；
4. vector builder 使用 core canonical/digest validator 生成 pinned artifact，避免手写 digest 漂移。

该规模没有引入 daemon、async runtime、通用 sandbox、数据库/network/provider 或 V24/V26 dependency。

## 当前限制

- E2 pass 不等于 E3 owner runtime、PostgreSQL adapter 或生产 sandbox 完成。
- fd inheritance/CLOEXEC 窗口依赖 reference owner 单线程。多线程 host 在 fork/spawn 竞态中新开的 inheritable fd 不属于本 reference profile 的闭合保证。
- script 的 `sys.argv[0]`/`__file__` 是 `/dev/fd/N` 形态，不是原 artifact path；依赖真实 artifact path 或 path-relative resource 的脚本不能把该路径当批准路径使用。
- 这不是生产 sandbox，也不防御同 UID 主动攻击者扫描/篡改私有 execution backing file。闭合目标是 artifact path 在 verify 后的 rename replacement 与 in-place modification；runtime/interpreter binary 本身仍在 digest verification 后按 absolute path exec。B3 conformance 使用临时 copied runtime 与同步 post-hook re-verification 证明确定性的 after-verify replacement 会被拒绝，但这只能缩小并验证 fixture 中的 replacement window，不能消除真实 path exec 的 runtime replacement race；生产仍依赖 approval/runtime directory 不可被非受信主体写。
- 解释器必须正确支持执行 `/dev/fd/N` script。macOS Apple Python 3.9 受旧 CPython zipimport `/dev/fd` 共享 offset 缺陷影响，可能对非空 fd script 静默退出；fixture 优先选择本机已通过 gate 实跑验证的现代 Homebrew Python。runtime digest 固定实际解释器，profile 不做运行时能力探测。
- process-group cleanup 是 POSIX best-effort verification，不是 cgroup/namespace isolation；逃逸出原 process group 且关闭 pipe 的 descendant 不能被 POSIX killpg 可靠追溯，会表现为 cleanup debt 或依赖 host 更强隔离，而不能被伪造为 clean。
- executable mode 当前 fail-closed unsupported；这是有意行为，不是 silent fallback。
