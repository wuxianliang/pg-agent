# v25-process

状态：E2 `v25-process-invoke-v1` 已实现并通过本目录内的离线 conformance gate。当前证据 run 为 `E2-20261206T195503Z-local`：receipt `verdict="pass_green"`，29/29 vectors `pass`；coverage `verdict="complete"`，`R-PROC-*` 6/6 covered、0 missing；fault-injection report `verdict="complete"`，20/20 required injection point covered。

权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md` §11。权威实施计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §7。最终 review/evidence：`docs/reviews/v25-e2-process-invoke-review-2026-12-07.md`。

## 范围与硬边界

E2 实现自包含 one-shot process invoke profile：

- `ProcessDescriptorV1` closed object、canonical digest、args schema closure、exact env/limits/resource/retry policy；
- ArtifactRef binding、artifact bytes digest、runtime identity digest；
- exact canonical invoke request（canonical JSON + exactly one LF，≤1 MiB）；
- strict response frame（exactly one LF-terminated frame，≤64 KiB；success `result={value[,meta]}`；typed error exit 3；`meta` 仅允许非负 safe-integer `wall_ms`）；
- POSIX one-shot spawn：absolute argv0 + absolute artifact argument，无 shell/PATH 解析，`env_clear` 后精确 env，new process group，piped stdin/stdout/stderr，deadline，bounded concurrent drain，direct-child reap，process-group cleanup verification；
- fd policy：fork 前枚举 inheritable non-CLOEXEC fd，并在 `pre_exec` 中关闭；CLOEXEC fd 由 exec 关闭，从而保留 std 的 exec error pipe 证明；
- §11.4 closed classification：pre-spawn/spawn proof ⇒ `known_not_sent`；valid exit0/exit3 frame ⇒ `responded_*`；timeout/signal/非 0/3/bad frame/stdout cap ⇒ `send_uncertain`；stderr cap 只截断并记 `stderr_truncated`；cleanup failure 是 orthogonal debt，不抹掉完整响应；
- core `Executor` port implementation：必须 committed boundary，execution/attempt/ticket/reservation/input digest/ArtifactRef 全部匹配后才允许唯一 external IO；不自动 retry。

E2 明确不包含：

- PostgreSQL、真实 provider、网络、数据库、daemon、session、host import、prepare/release/inspect；
- V24/V26 code dependency 或逐字节兼容目标；
- Windows support；crate 在非 Unix target 上 `compile_error!`；
- 通用生产 sandbox、seccomp/namespace/cgroup/资源隔离；
- executable mode 执行。当前 executable mode 因未实现 verified-fd replacement-window closure 而显式 unsupported/fail-closed，不静默 fallback 到 path exec。

script mode 依赖设计 §11.1 的 approval-directory invariant：批准目录不可被 backend/非受信主体写。profile 在 artifact verify 后、spawn 前立即做第二次 digest verification；E2-ART-004 用确定性 fault injection 验证核验后替换会 fail-closed，替换后 bytes 不执行。这不把 script mode 声称成 verified-fd execution。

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
- `src/spawn_unix.rs`：POSIX spawn/pipe pump/deadline/reap/process-group cleanup/fd policy。
- `src/classify.rs`：closed classification table。
- `src/profile.rs`：`v25_core::ports::Executor` implementation。`wire_sha256` 是 exact request wire bytes 的 plain SHA-256；`input_bytes_sha256` 使用 core input digest domain。
- `src/fixture.rs`：test/conformance-only fixture materialization helpers。
- `fixtures/invoke_fixture.py`：offline fake backend，能产生 legal/malformed/lifecycle/cap cases。
- `src/bin/v25_process_build_vectors.rs`：生成 canonical pinned vector file 与 embedded vector digest。
- `src/bin/v25_process_conformance.rs`：E2 runner，执行 29 个 process_fixture vector 并生成 manifest/receipt/coverage/fault report。

## Vectors 与 artifacts

输入 vectors：

- `vectors/e2_vectors.json`：29 个 vector（10 wire + 10 classification + 9 artifact/security），按 `vector_id` UTF-8 byte order 排序；canonical compact JSON，无 trailing LF。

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

最终实跑结果：exit 0，30/30 passed。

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

E2 vector file 中的 fault objects 使用 §5.5 闭集 `(at,action,args)`。runner 对 vector id 做显式场景分发，不使用真实网络/provider/database。大部分 malformed/lifecycle fault 由 fixture backend 确定性产生；`E2-ART-004` 使用 executor 的 synchronous conformance fault hook 在 `artifact.verify` 后替换 fixture artifact；`E2-CLASS-007` 使用显式 `cleanup.verify` 注入使 verification result 确定性为 unproven，但真实 kill/reap/group probe 仍完整执行。正常 profile constructor 不启用这些 hooks。

## 规模说明

计划预估 E2 约 1.5–2.5k 行 Rust + fixture/vectors。当前 Rust/fixture 约 5.3k 行，主要原因是：

1. 29 个 vector 均显式执行，而不是只检查 vector 文件存在；runner 本身约 1.3k 行；
2. POSIX pipe pump、fd policy、deadline/reap/process-group verification 需要平台分支以外的显式状态机；
3. descriptor/frame/artifact/classify/spawn/profile 均带窄单元测试；
4. vector builder 使用 core canonical/digest validator 生成 pinned artifact，避免手写 digest 漂移。

该规模没有引入 daemon、async runtime、通用 sandbox、数据库/network/provider 或 V24/V26 dependency。

## 当前限制

- E2 pass 不等于 E3 owner runtime、PostgreSQL adapter 或生产 sandbox 完成。
- fd closing 依赖 spawn 前快照与 `pre_exec`；reference owner 预期单线程。多线程 host 在 fork 竞态中新开的 inheritable fd 不属于本 reference profile 的闭合保证。
- process-group cleanup 是 POSIX best-effort verification，不是 cgroup/namespace isolation；逃逸出原 process group 且关闭 pipe 的 descendant 不能被 POSIX killpg 可靠追溯，会表现为 cleanup debt 或依赖 host 更强隔离，而不能被伪造为 clean。
- executable mode 当前 fail-closed unsupported；这是有意行为，不是 silent fallback。
