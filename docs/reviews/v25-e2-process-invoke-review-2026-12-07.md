# V25 E2 process invoke review/evidence

日期：2026-12-07

> **SUPERSEDED — pre-M1–M4-repair baseline.** 本文件中的 E2 green 是 2026-12-07 M1–M4 repair 前的历史运行记录，不得作为当前接受证据引用，也不得用于关闭 M1/M2/M3/M4。当前接受证据为 `docs/reviews/v25-m1-m4-repair-evidence-2026-12-08.md` 及其中列出的新生成 conformance artifacts。以下原文仅按历史保留，未改写。

权威计划：`docs/plans/v25-external-execution-core-implementation-plan-2026-12-07.md` §7。权威设计：`docs/designs/v25-external-execution-core-design-2026-12-06.md` §11。本文件记录 E2 最终实跑证据与 review；不修改设计/计划，不证明 E3 owner、PostgreSQL adapter 或生产 sandbox。

## 总结判定

| 项 | 结果 |
|---|---|
| Rust test | `cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked` exit 0，30/30 passed |
| rustfmt | `cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml -- --check` exit 0 |
| clippy | `cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings` exit 0 |
| E2 conformance gate | fixed cargo command exit 0 |
| receipt | `verdict="pass_green"`；`total=29, pass=29, fail=0, missing=0, not_applicable=0` |
| coverage | `verdict="complete"`；`covered=6, missing=0, not_applicable=0` |
| fault report | `verdict="complete"`；20/20 required injection points covered，无 unused required point |
| external retry | receipt 中 `retry_count` 总和 0 |
| external IO | receipt 中 `external_io_count` 总和 18；全部为本地 tempdir fixture process 计数，无网络/provider/database |
| forbidden dependency scan | clean |
| residual process scan | clean；最终 scan 未发现 fixture/python sleep/process-group 残留 |
| artifact permission/content check | pass；生成的 manifest/receipt/coverage/fault report 均为 `0600`，无 secret/raw prompt/provider marker |

E2 verdict：**pass_green / coverage complete（限于 macOS+Linux POSIX reference profile 与 offline fixture 范围）**。

当前 receipt `run_id`：`E2-20261206T195503Z-local`。

## 实跑命令与结果

### 1. Rust tests

```bash
cargo +1.96.0 test --manifest-path v25/process/Cargo.toml --locked
```

结果：exit 0。关键输出：

```text
test result: ok. 30 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out
```

### 2. rustfmt

```bash
cargo +1.96.0 fmt --manifest-path v25/process/Cargo.toml -- --check
```

结果：exit 0。

### 3. clippy

```bash
cargo +1.96.0 clippy --manifest-path v25/process/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
```

结果：exit 0。

### 4. E2 gate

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

结果：exit 0。关键输出：

```text
E2 conformance verdict=pass_green coverage=complete
```

## Artifact digest / permission

| artifact | bytes | sha256 | mode |
|---|---:|---|---|
| `v25/process/vectors/e2_vectors.json` | 13826 | `5e2228176da9a718b7167c1d94b97bce42d92d514e9a55e9c10ffeb83a6b5b88` | `0600` |
| `v25/process/conformance/e2_manifest.json` | 14324 | `1a11c3a1e6e3ae41648bd199d64cf4aa28ff314b4bbf641ca1eab011ed6add37` | `0600` |
| `v25/process/conformance/e2_receipt.json` | 5796 | `5db7a63397e8127f77baa51e353a4f8570f4047c409e14f2c6e56e000db4a470` | `0600` |
| `v25/process/conformance/e2_coverage.json` | 3008 | `41a449faf736a51f1d0667aafe347931f6db54f6674840e1d97af40d626952ad` | `0600` |
| `v25/process/conformance/e2_fault_injection_report.json` | 2073 | `90084edeccfdf5a4aabe1d72d7e1a5fbf1793c1c7d6df0086bd5669e0f7c9d26` | `0600` |

说明：receipt/coverage digest 会因后续重新 run 的 `run_id`、时间和 artifact digest 而改变；上表是当前保留文件的精确 digest。vectors 文件是 canonical compact JSON，无 trailing LF。

## Coverage 结论

coverage rows 全部 `covered`：

| requirement | passing vector references |
|---|---:|
| `R-PROC-ARTIFACT` | 9 |
| `R-PROC-CLASSIFY` | 10 |
| `R-PROC-CLEANUP` | 5 |
| `R-PROC-NORETRY` | 1 |
| `R-PROC-STRICTJ` | 6 |
| `R-PROC-WIRE` | 10 |

`missing=0`，coverage verdict `complete`。fault report 对 §5.5 的 20 个 E2 injection point 全部至少有一个 vector reference；无 unused required injection point。

## Vector 覆盖确认

29 个 pinned vectors 全部实际执行并通过：

- Wire：`E2-WIRE-001..010` 覆盖 legal success/typed error、meta optionality与 closure、EOF/半帧/缺 LF/额外帧/空行、bad UTF-8/BOM/malformed/non-object/v/ok/top-level closure、duplicate key/float/unsafe integer/-0/NaN/Infinity/lone surrogate、depth/key-count/byte caps、request >1MiB pre-spawn refusal、reservation/tool/args closure。
- Classification/cleanup：`E2-CLASS-001..010` 覆盖小 stderr、stderr >16KiB truncation 不改造合法 responded、stdout >64KiB drain+uncertain、timeout/signal/非法 exit、spawn/cwd failure proof、pre-spawn artifact refusal、完整响应+cleanup failure debt、clean missing response、descendant-held pipe 不伪造 EOF、unknown zero retry/zero second IO。
- Artifact/security：`E2-ART-001..009` 覆盖 artifact byte/runtime digest/descriptor argv/artifact/cwd/env tamper、verify-after replacement fail-closed、relative/dotdot/NUL inputs、forbidden PG/provider/key/token/secret env、extra non-CLOEXEC fd closure、executable mode fail-closed unsupported、descriptor canonicalization negatives。

## 实现要点 review

- `ProcessDescriptorV1` closed object 与 canonical digest 实现于 `descriptor.rs`；resource/retry/args schema 是 exact closed shape，forbidden env key 包含 PG prefix、provider names、key/token/secret/password/credential/auth marker 与 dangerous loader/interpreter env。
- request 是 canonical JSON + exactly one LF；`wire_sha256` 使用 exact wire bytes plain SHA-256，`input_bytes_sha256` 使用 core domain digest，二者未混淆。
- response parser 使用 64 KiB/depth64/object-key1024/total-key4096 limits；success/error key closure、error code regex、message cap 与 `meta.wall_ms` closure均 manual enforcement。
- `spawn_unix.rs` 不通过 shell/PATH；`Command::new(argv0).arg(artifact_path)`，`env_clear` 后 exact env，`process_group(0)`，stdin/stdout/stderr pipes，nonblocking `poll` pump 同时写 request/drain outputs，deadline 后 kill process group 并 reap direct child。
- exec error pipe proof 来自 Rust std spawn error path；`pre_exec` 只关闭枚举到的 inheritable non-CLOEXEC fd，避免误关 CLOEXEC error pipe。E2-ART-007 与窄测试证明显式 non-CLOEXEC probe fd 在 backend 中不可 `fstat`。
- stdout cap 后继续 drain/cleanup 并分类 uncertain；stderr cap 后只截断 retained bytes、继续 drain，合法 exit0/exit3 frame 仍 responded，符合 V25/V24 差异。
- cleanup verification 在最终 group SIGKILL 与 direct-child reap 后有界 probe。macOS 上 zombie descendant 的 transient `EPERM` 被视为 cleanup margin 内 still-present；持久 EPERM 是 unproven，不会伪装 clean。
- `profile.rs` 只在 committed boundary、execution/attempt/ticket/reservation/input digest/ArtifactRef 全部匹配后执行唯一 external IO；无 automatic retry。pre-spawn failure/spawn proof `external_io_count=0`。
- executable mode 因未实现 verified-fd replacement-window closure 显式 unsupported/fail-closed；没有 silent path fallback。
- script mode 遵守设计§11.1 approval-directory invariant：批准目录不可被 backend/非受信主体写。实现仍在 artifact verify 后、spawn 前立即第二次 digest verification；E2-ART-004 的确定性 fault 证明核验后替换会 pre-spawn refusal，替换后 bytes 不执行。这不声称 script mode 是 verified-fd execution。

## Fault-injection honesty note

E2 vector file 中的 `(at,action,args)` 使用计划 §5.5 闭集。runner 按 vector id 显式分发场景；大部分 malformed/lifecycle cases 由 fixture backend 确定性产生。两处需要同步内部时序的 fault 使用显式 conformance-only hook：

1. `E2-ART-004` 在 `artifact.verify` 后替换 tempdir fixture artifact；
2. `E2-CLASS-007` 在 `cleanup.verify` 注入 deterministic unproven result，但真实 kill/reap/group probe 仍完整执行。

正常 `ProcessInvokeExecutor::new` 不启用这些 hooks。fixture 只在 tempdir materialize/execute，结束时由 `FixtureLayout` drop 清理；最终无残留 process scan clean。

## 静态扫描

### Dependency scan

`v25/process/Cargo.toml` 直接依赖仅：

```text
v25-core = { path = "../core" }
libc = "=0.2.186"
```

无 async runtime、serde、database driver、HTTP/client、provider crate、wasmtime、V24/V26 dependency。`Cargo.lock` 锁定。

### Forbidden implementation scan

```bash
rg -n 'std::net|TcpStream|UdpSocket|reqwest|tokio|wasmtime|postgres|sqlx|rusqlite|v24::|v26::' \
  v25/process/src v25/process/fixtures
```

结果：无命中。

唯一 `Command::new` 位于 `spawn_unix.rs` 且 argv0 必须是 absolute NUL-free path；无 shell string、`sh -c` 或 PATH lookup。conformance 中 `/bin/sh` 字符串只作为 tampered argv negative fixture，不作为执行 interpreter。

### Artifact sensitive marker scan

runner 写 artifact 时统一扫描 `begin private key`、`bearer `、`sk-`、`xoxb-`、`deepseek_api_key`、`openai_api_key`、`pgpassword`、`authorization":` 并在 Unix 强制 `0600`。最终 artifacts pass。

## 残留进程/临时目录检查

最终命令：

```bash
ps -axo pid,pgid,ppid,stat,command | grep -E 'invoke_fixture|v25-process-fixture|time\.sleep' | grep -v grep || true
ls -d /tmp/v25-process-* 2>/dev/null || true
```

结果：无 fixture/python sleep/process-group 残留；`/tmp` 只有无关的 `/tmp/v25-process-test.log` 日志文件，无 fixture 目录。

## 规模说明

计划预估 E2 约 1.5–2.5k 行 Rust + fixture/vectors。当前 Rust/fixture 约 5.3k 行，超出部分主要来自：29 个 vector 的显式执行 runner、POSIX pipe/deadline/process-group/fd 状态机、窄单元测试以及 canonical vector builder。没有引入 daemon、async runtime、通用 sandbox、数据库/network/provider 或 V24/V26 dependency；规模集中在离线可验证性。

## 写域与版本控制状态

本轮实际写域：

- `v25/process/**`（新增 crate、fixture、vectors、conformance artifacts、README）
- `docs/reviews/v25-e2-process-invoke-review-2026-12-07.md`

scoped check：`git status --short -- v25/core` 为空；未修改 `v25/core/**`、`v25/owner/**`、`v24/**`、`v26/**`、contracts、plans、`.loopx/**` 或既有 dirty files。工作区本来存在大量无关 dirty/untracked files；未做 broad git operation。

实施 agent 按协调者指令未自行 commit/push；由协调者在独立复跑验证后按仓库里程碑纪律处理。

## 当前限制/不声称事项

- E2 pass 不等于 E3 owner runtime、E4 seam、PostgreSQL adapter 或生产 sandbox 完成。
- fd closing 使用 spawn 前快照 + `pre_exec`；reference owner 预期单线程。多线程 host 在 fork race 中新开的 inheritable fd 不属于本 reference profile 的闭合保证。
- process-group cleanup 是 POSIX best-effort verification，不是 cgroup/namespace isolation；逃逸出原 process group 且关闭 pipe 的 descendant 不能被 killpg 可靠追溯，最多表现为 cleanup debt，不得伪装 clean。
- executable mode 当前 unsupported/fail-closed；这是有意行为。
- 本文件不修改计划或设计，也不授权后续 milestone。
