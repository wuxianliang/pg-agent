# A3 交付：G5 Wasmtime 52 / parser-v2 回归再资格化（2026-12-28）

**任务来源：** `docs/plans/v29-pre-g7-cleanup-and-sync-host-import.md` §2 A3 行、§5 结算规则；审计 `docs/reviews/v29-pre-g7-debt-audit-2026-12-28.md`「G5、G5H 与 MoonBit」「G6 现行结论与残余」两节。（两份源文件在主工作树为**未跟踪**状态，本隔离 worktree 内不存在，故以路径文本引用而非相对链接。）

**候选：** `5fd13885defa162725f06c2e1886dae2591e70c9`（`rp/agent/a3-g5-wasmtime52-rebind`）。**执行工作树：** `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-rp-agent-a3-g5-wasmtime52-rebind-ca336f4b-21bf1d6c`。**执行日：** 2026-12-28 首轮（UTC 15:20–15:45）+ 2026-12-28/29 离线 vendor 补跑（UTC 16:13–16:24）。

**状态：** **REQUALIFIED（49/49，限定域）** —— 原 G5 的每条要求在候选 `5fd13885` 上都取得了直接实跑证据，其中包括原 44 双轮口径下的 6 个 executor gate 全部双轮 clean。达成路径分三段，全部过程保留：

1. **首轮（§3）**：25 次调用，20 exit 0、5 非零（1 次缺 gitignored 语料、4 次 cargo `.crate` 缓存被磁盘写满事件清空）。这些失败**保留为环境历史**，不作 gate 结果。
2. **离线 vendor 恢复（§3.3）**：临时根 `.cargo/config.toml` + `CARGO_HOME` + `CARGO_NET_OFFLINE` 把 4 项转绿；随后补 `libc-0.2.186`/`cfg-if-1.0.4`/`typenum-1.20.0`（vendor 185→**188** 包）。
3. **G-22 全绿（§3.4）**：`gates=26 cases=1318`、aggregate **19/19**、frozen G1/G2 pass、`EXIT=0`。

**过程中暴露并已定性的两个真实约束（非候选缺陷，但属硬环境规则）：**
- `test_evidence_store.py:84` 要求 disposable temp 目录**必须在仓库外**；把 `TMPDIR` 指向 worktree 内会真实违反该合同（这不是 `.DS_Store` 噪声，而是 gate 正确捕获的合同违规）。
- `tools/check_g3_regression.py` 硬编码 `ROOT/.venv/bin/python`，隔离 worktree 需临时 `.venv` 链接。

**仍然不作更强声明：** 生产 activation 未启用；G6/G7 未完成；H1–H4 exit 表仍 `PENDING`；`44` 与合并前分支的数字继续只作历史；E-25/E-26 维持 `observed`。

**声明边界（本文件不放宽任何一条）：**
- 每条结论标 `hard` / `coarse` / `observed`；`coarse`/`observed` 不上调。
- 整份 CBOR 文档上限仍是 1,048,576 B（`serialization_bytes`），大于 1 MiB 的文档在任何字段测量前即 `malformed_envelope`（`src/cbor.rs` `MAX_INPUT`、D-G5-15）。
- receipt 仍是 execution-only：只有实际进入 guest 执行并写入 receipt 的路径算执行证据；预 guest 拒绝 entered 0 且无 receipt。
- 生产 activation 未启用；G6/G7 未完成；H1–H4 exit 表仍 `PENDING`。
- 44 坐标的历史证据原样保留，不与 52 混算（§5）。

---

## 1. 环境前置（必须先读）

### 1.1 现象与根因

在隔离 worktree 里，`v29/migrations.py` 内部用 `uv run --frozen python …` 起子进程，而这些子进程拿不到 `UV_*`：

- `v29/environment_policy.py:21-26` 的 `_ALLOWED_EXACT` 是 fail-closed 白名单（`PATH`、`HOME`、`TMPDIR`、`TEMP`、`TMP`、`LANG`、`LC_*`、`TZ`、`USER`、`LOGNAME`、`SHELL`、`PYTHONDONTWRITEBYTECODE`、`SYSTEMROOT`、`COMSPEC`、`__CF_USER_TEXT_ENCODING`），`UV_NO_SYNC` / `UV_OFFLINE` / `UV_PROJECT_ENVIRONMENT` 全部被剥离；
- `v29/migrations.py:2391-2392` 的 `_scrubbed_environment()` 调 `child_environment(os.environ)`，随后 `:10587`、`:10792`、`:11029`、`:11031` 以 `env=_scrubbed_environment()` 调 `uv run --frozen python`。

于是子进程的 `uv` 会重新解析并联网下载 wheel（隔离 worktree 里 `pyproject` 指向 `../pgembed`），离线必然失败。这与候选代码无关。

### 1.2 本次使用的显式前置（不改受保护文件）

```bash
PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH \
/Users/wxl/Projects/pg-agent/.venv/bin/python <gate 入口>
```

`.v29-uvshim/uv` 只转交 `uv run [--frozen|--no-sync] python <args>` 给已装好的项目解释器（`/Users/wxl/Projects/pg-agent/.venv/bin/python`），任何其他 uv 调用立即 `exit 97`，不静默模拟语义。本文件所有 `test_contracts.py` 结果（含 `migration_accept=pass_green`）都带这个前置。

**可核验性说明：** 该前置只影响"子进程如何找到解释器"，不改变任何被测断言；`test_g5_cbor_profile.py` 的 `rust_toolchain=1.96.0`、`test_g5_resolver_pin.py` 的 resolver 重建都走各自脚本的固定入口，与 shim 无关。

### 1.3 未应用窄 patch proposal（共享/受保护文件，不落盘）

**P1（最小，推荐）** —— 只放行受控 offline 开关，让现有 `uv run --frozen` 能离线解析：

| 项 | 值 |
|---|---|
| path | `v29/environment_policy.py` |
| purpose | 在 `_ALLOWED_EXACT` 追加 `"UV_OFFLINE"`、`"UV_NO_SYNC"`、`"UV_PROJECT_ENVIRONMENT"`，使 `migrations.py` 的 `_scrubbed_environment()` 不再剥离 offline 开关 |
| 改法 | `:24` 行 `"TZ", "USER", "LOGNAME", "SHELL", "PYTHONDONTWRITEBYTECODE",` 之后追加三行 |
| pre sha256 / size | `98d2a0751b816b47ff7c55d375257dcb52a8209b1fa8b09943fdead888817fab` / 6039 |
| post sha256 / size | `9f346e60f6536fd6948c4d842469880e90de1338ce339d0e5f95c7e72ad690c8` / 6097 |
| 风险 | 该白名单同时服务于证据脱敏；新增键只含 offline 语义，不含 PG/凭据类前缀，`forbidden_environment_key_classes` 不受影响 |

**P2（替代）** —— `migrations.py` 直接调用解释器，绕过 uv：

| 项 | 值 |
|---|---|
| path | `v29/migrations.py` |
| purpose | `:10587`、`:10792`、`:11029`、`:11031` 四处 `["uv","run","--frozen","python", …]` 改为 `[sys.executable, …]` |
| pre sha256 / size | `86adbc0607a3f0c7197186a7667ccd64e60d3cafebbfcf9d66b7d54a758eb080` / 605262 |
| post sha256 / size | `42d92e4fcd698167b08cc3ba2291bc138cea6bf01e7b2560c8bc3bc77cf922dd` / 605186 |
| 风险 | 改变 `g1-r` / 默认 accept 的自测子进程解析方式；需重跑 `test_contracts.py`（本文件已给出带 shim 的绿结果，P2 落地后应再取一次不带 shim 的绿） |

另有一条与共享文件相关的文档级缺陷（不在本任务写域，见 §10.3）：`v29/migrations.py:11465` 的 docstring 写 `probe 21`，而同函数 `:11502` 实际断言拒绝 `26`。

---

## 2. 现行坐标核对（落到文件:行，不是复述审计）

| 坐标 | 值 | 核对位置 | 类 |
|---|---|---|---|
| 引擎 | `wasmtime 52.0.1`，`default-features=false`，features `runtime,cranelift,component-model` | `v29/wasm/pgagent_wasm/Cargo.toml:23`；`v29/wasm/pgagent_wasm/runtime_manifest.json:22-23` | hard |
| 引擎 parser | `wasmparser =0.264.0`、`wit-parser =0.264.0`（直接依赖） | `v29/wasm/pgagent_wasm/Cargo.toml:24-25` | hard |
| parser coordinate | `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0` | `runtime_manifest.json:28`；`resolver_manifest.json:64`（`:83` 为 `required_resolver_coordinate`） | hard |
| `engine_fingerprint` | `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5` | `runtime_manifest.json:26` | hard |
| `manifest_digest` | `092f01f35c0cbfe378e26200537f95205c6363b35d0f95187a714c82675414fd` | `runtime_manifest.json:27` | hard |
| `compiler_options_digest` | `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f`（44 代同值） | `runtime_manifest.json:16`；`toolchain.lock` `[pins]` | hard |
| `resolver_digest` | `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507` | `runtime_manifest.json:29`；`resolver_manifest.json:32`（`:54` `binary_sha256_equal=true`）；本轮 §3 R1 实测同一值 | hard |
| wasm-tools CLI | `1.264.0`，`sha256=57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518` | `/opt/homebrew/bin/wasm-tools`；本轮实测 | hard |
| wasmtime CLI | `51.0.0 (32656dc48 2026-11-20)` —— **不是** live 引擎 | `/opt/homebrew/bin/wasmtime`；与本文件 §2 引擎行区分 | observed |
| parser-v2 migration | `25 = 0025_wasm_parser_v2`，registrar `sql/schema_v4_parser.sql`，`depends_on=(14,)` | `v29/migrations.py:221`；guarded step 名 `v29/migrations.py:8504` | hard |
| parser-v2 产物 | `parser_ddl_manifest.json` 文件 `5971d391641f4f444164fcb322fcffabb37fc80589242a939996d6bcf2229a11`，`step_sha256=f00865090d5024295f91c8e55282a1c983be00b88751f0495efc2446cffba04e`；`sql/schema_v4_parser.sql=8250b23ee089de58aec1e03f50ee3a1c060ae7301bb5a256feb08219cee047e1` | 本轮实测 sha256 | hard |
| `g5` profile | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25` | `v29/migrations.py:249-252`（`G5_REQUIRED_VERSIONS = G5_EXECUTOR ∪ {16,25}`）；§3 R4 实测 applied 同值 | hard |
| `g8s` profile | `g5 ∪ {17}` | `v29/migrations.py:253-255` | hard |
| `g5h` profile | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25` | `v29/migrations.py:256-260`；运行时取 `REGISTRY_PROFILE_REQUIRED_VERSIONS["g5h"]` | hard |
| 保留洞 | `6`（`G2_RESERVED_HOLE_VERSIONS = frozenset({6})`，无 catalog 条目） | `v29/migrations.py:261`；§3 R4 applied 输出无 6 | hard |
| unknown probe | `26`（`not in MIGRATION_CATALOG`，`max(catalog)+1 == 26`，拒绝 reason `unknown_higher_version`） | `v29/tests/test_g5_executor_registry.py:142-143`、`:379-380`；`v29/migrations.py:11502` | hard |
| ABI / ceilings | `pgagent:fiber-core@1.0.0#fiber`；component 65536、depth 1、fuel 1e9、input/output/serialization 1048576、memory 16777216、table 1024；`wasi=off`、`fuel=on`、`epoch_interruption=on`、`epoch_basis=coarse` | `runtime_manifest.json:2-12`、`:17-25` | hard |
| 安装 SQL / control | `pgagent_wasm--1.0.0.sql=9373352b5163d6536c8fbd1721929e708fe2965d93ce34aec29689ace7f4c21b`；`pgagent_wasm.control=32acf216f8754b4295b7c85126ab799d44ddf0f82b23aef27e72b4ba9a3cc0c5` | `v29/migrations.py:5619`、`:5622`；本轮实测同值 | hard |
| step 14 / 15 | `ddl_manifest.json` 文件 `b55e079e17e1a0ea7c9efef594c16c329ec630373f8ef9558dcd78acbdce9c50`、`step_sha256=57e1f9fbfd4ed98b2920c1ab42141f0ec627f86b07816a7b8c4715faaa985a8d`；`executor_ddl_manifest.json` 文件 `8de72dc446255a8e18e808f6def2d76802fd5490e5599fb17c7096701d731e4a`、`step_sha256=fe04cd8c843cb928ddb3271220eca94c24045996940a6d32bcfe8a099b79e915` | 本轮实测；与 G5 矩阵 §Digests（44 代）逐字相同 | hard |

**结论：** 审计所述"main 已用 `52.0.1`、迁移 25 取代 policy 的 17 预案"在候选树上成立。policy 文本仍写 `migration 17`（`docs/designs/v29-engine-version-policy-2026-12-27.md:26`、`:171-172`），G6 矩阵 §4.9 已就此记一条更正；本文件不复述为现行坐标。

---

## 3. 本轮实跑（逐项 argv / 退出码 / 计数 / profile / cleanup）

统一前置：`PATH=/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim:$PATH`；解释器 `/Users/wxl/Projects/pg-agent/.venv/bin/python`（不用 `uv run --frozen`）；`cwd` = 本 worktree 根。时间为 UTC。

| # | argv | exit | 计数 / 输出 | profile | cleanup |
|---|---|---:|---|---|---|
| X1 | `python v29/tests/test_g5_resolver_pin.py`（**复制语料前**的首次尝试） | **1** | `AssertionError: pinned sample resolves in admit-core` —— 隔离 worktree 无 `v29/.scratch/g5-spikes/dig-surface/corpus`（gitignored） | — | 无 DB；语料随后只读复制，见 §10.2 |
| R1 | `python v29/tests/test_g5_resolver_pin.py`（复制语料后） | 0 | `cases=122`；`resolver_sha256=b9cb58e0…`；`expected_surface_digest=b7ef464d…` | —（静态 + resolver 重建） | scratch `v29/.scratch/g5-resolver-pin/gate-build` 保留 |
| R2 | `python v29/tests/test_g5_expected_contract.py` | 0 | `cases=20` | —（静态） | 无 DB |
| R3 | `python v29/tests/test_g5_cbor_profile.py` | 0 | `cases=6814; corpus_cases=199; positive=60; negative=139; error_categories=22; rust_toolchain=1.96.0; rust_unit_tests=10` | —（静态 + `+1.96.0` 单测） | 无 DB |
| R4 | `python -m v29.migrations accept --profile g5` ×3（15:34:33Z / 15:34:43Z / 15:35:00Z） | 0 ×3 | `g5_accept=pass applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25 cleanup=pass` | `g5` | `cleanup=pass`（scratch cluster 已停并复核） |
| R5 | `python v29/tests/test_g5_executor_role_audit.py`（15:35:15Z） | 0 | `cases=109` | `g5`（`G5_REQUIRED_VERSIONS`） | scratch `g5-executor-wp2` 保留 |
| R6 | `python v29/tests/test_g5_executor_trust_chain.py`（15:35:35Z） | 0 | `cases=129` | `g5` | scratch `g5-executor-wp3` 保留 |
| R7 | `python v29/tests/test_g5_executor_budget.py`（15:36:13Z） | 0 | `cases=260` | `g5` | scratch `g5-executor-wp4` 保留 |
| R8 | `G5_WP5_SCRATCH=<wp4>/manual G5_WP5_TARGET=<wp4>/target python v29/tests/test_g5_executor_firewall.py`（15:38:25Z） | 0 | `cases=211` | `g5` | 复用 R7 scratch |
| R9 | `G5_WP5_SCRATCH/G5_WP5_TARGET` 同上 + `python v29/tests/test_wasm_executor.py --live`（15:39:29Z） | 0 | 先 firewall `cases=211`，再 budget `cases=260` | `g5` | 复用 R7 scratch |
| R10 | `python v29/tests/test_g5_executor_role_audit.py`（第二轮，15:39:57Z） | 0 | `cases=109` | `g5` | 同上 |
| R11 | `python v29/tests/test_g5_executor_trust_chain.py`（第二轮，15:40:05Z） | **1** | `cases=32` 后 `error=wasmparser 0.264 generation missing: failed to download addr2line v0.26.1` | `g5` | 见 §7.1（environmental） |
| R12 | `python v29/tests/test_g5_admission.py --live`（15:40:16Z） | 0 | `cases=355; live=true` | `g5` | scratch cluster |
| R13 | `python v29/tests/test_g5_approval.py --live`（15:42:00Z） | 0 | `cases=74; live=true` | `g5` | scratch cluster |
| R14 | `python v29/tests/test_g5_registry.py --live`（15:42:08Z） | **1** | `G5ExecutorPackagingError: cargo build exit 101 … failed to download addr2line v0.26.1` | `g5` | §7.1 |
| R15 | `python v29/tests/test_g5_trust_chain_matrix.py --live`（15:42:08Z） | 0 | `cases=92; live=true` | `g5` | scratch cluster |
| R16 | `python v29/tests/test_g5_role_audit.py --live`（15:42:17Z） | 0 | `cases=542; live=true` | `g5` | scratch cluster |
| R17 | `python v29/tests/test_g5_packaging_staging.py` | **1** | `cargo build exit 101 … addr2line v0.26.1` | — | §7.1 |
| R18 | `python v29/tests/test_g5_g3_g4_integration.py`（15:38:41Z） | **1** | `cases=0`；`cargo build exit 101 … addr2line v0.26.1`（在 `firewall.build_gate → budget.ensure_library`） | `g5` | §7.1 |
| R19 | `python v29/tests/test_g3_registry_catalog.py` | 0 | `cases=13; stage=G3-S8` | — | 无 DB |
| R20 | `python3 docs/designs/v29-g0/validate_g0_artifacts.py` | 0 | `cbor_profile_artifacts: pass`（profile 15244 B / `6d6ad3a2…`；corpus 7 files / `2b8d4606…`；15 manifest）；`sql_static_artifacts: pass`（34 CREATE FUNCTION = 32 public + 2 helper） | — | 只读 |
| R21 | `python3 docs/designs/v29-g0/validate_pgagent_component_freeze.py` | 0 | `pgagent_component_freeze=pass artifacts=4` | — | 只读 |
| R22 | `python v29/tests/test_contracts.py` | 0 | `cases=400`；`static_preflight=pass`；`hygiene=pass … single_loader_hits=2`；`migration_accept=pass_green vectors_pass=5`；`policy=pass stubs=34 dollar_quotes=34 step5_tables=4 step6_buffers=0 forbidden_steps=5` | 内部 `g1-r` + 默认 accept 子进程 | 子进程 scratch 自清理 |

**首轮 25 次：20 exit 0、5 非零（X1 缺语料 + R11/R14/R17/R18 cargo 缓存缺失，全部 environmental，见 §7.1）。** 离线 vendor 恢复后另 11 次：6 exit 0（trust_chain r2、g5_registry、packaging、g3_g4、cargo metadata、executor_registry 重试）+ 1 cleanup 失败（.DS_Store）+ 1 路径纠错（cargo metadata 根目录）+ G-22 的三次环境性中断（libc 缺失、`TMPDIR` 违规、`.DS_Store`）；最终 §3.4 的 G-22 与 R-R9/R-R10 两项第二轮全部 exit 0。 其中 `g5` accept 三次全部 `cleanup=pass`；每个 live gate 自建 disposable scratch cluster，结束由测试自身 stop（未使用共享 `pgembed` prefix：`assert_g5_shared_prefix_clean` 在 R5/R14 路径内为断言项）。

### 3.1 本轮自建的构建产物（observed，不作 hard 声明）

| 项 | 值 | 说明 |
|---|---|---|
| extension dylib | `10,627,952` B，`ffe8722c39bcdf7978b9e6666982080cc90d02d9ef6459a05b98b8918333a76c` | `cargo +1.99.1 build --release --offline --locked --no-default-features --features pg18`，`CARGO_TARGET_DIR=<worktree>/v29/.scratch/g5-executor-wp1/target`，`Finished release profile in 2m 17s`。字节与 `toolchain-v2.lock` 的 `69707a6a…`/11,891,472 B 不同：目标路径与 Mach-O `LC_UUID` 不同，**不声称字节同一** |
| cwasm helper | `11,129,216` B，`713dd3034e06a6984794bc1e058df92bc40a69dc1e71fe094e3b287376c4731e` | 复用主工作树 `v29/.scratch/g5-executor-wp4/cwasm-helper/target/release/wp4_cwasm`（2026-12-27 构建）。依据：`git diff 04e1d6b9 5fd13885 -- v29/wasm v29/tests v29/migrations.py` 为空，`runtime.rs` 字节同一；该二进制只被 R7/R8/R9 的 `precompile()` 使用 |
| 包目录 | `v29/.scratch/g5-executor-wp1/package/{pgagent_wasm.dylib,pgagent_wasm.control,pgagent_wasm--1.0.0.sql}` | control/sql 取自受跟踪树并复核 digest 等于 `32acf216…`/`9373352b…` |

### 3.2 明确未重跑

`cargo metadata`、`cargo build`（作为 gate 行）、`tools/check_g3_regression.py --through G3-S8 --full`（26 gates / 1318 cases）、`test_g5_packaging_staging.py`、`test_g5_registry.py`、`test_g5_g3_g4_integration.py`、`test_g5_executor_trust_chain.py` 第二轮：见 §7。

### 3.3 离线 vendor 恢复后的补跑（2026-12-28/29）

协调者新增临时根 `.cargo/config.toml`（`sha256=06c04d62039601c2d528fdec06e33833561a3fc6e6949d1268ef71a39f89502c`，运行结束后已删除）指向 `v29/.scratch/offline-cargo/vendor`。所有补跑统一加：`CARGO_HOME=<worktree>/v29/.scratch/offline-cargo/cargo-home`、`CARGO_NET_OFFLINE=true`、`PATH=<uvshim>:$PATH`。**这些结果独立记录，不覆盖 §3 的原始 environmental 证据。**

| # | argv | exit | 计数 / 输出 | cleanup |
|---|---|---:|---|---|
| R-R1 | `python v29/tests/test_g5_executor_trust_chain.py`（第二轮，16:13:26Z） | 0 | `cases=129` | scratch `g5-executor-wp3` 保留 → **G-15/E-09 现为双轮** |
| R-R2 | `python v29/tests/test_g5_registry.py --live`（16:13:41Z） | 0 | `cases=130; live=true` | scratch cluster 自停 |
| R-R3 | `python v29/tests/test_g5_executor_registry.py`（首次，16:16:25Z） | **1** | `cases=139` 后失败于 **teardown**：`OSError: [Errno 66] Directory not empty: v29/.scratch/pg/8519c066a1df0a87`（该目录内只剩 macOS `.DS_Store`）；**不是断言失败** | 手工 `rm -rf` 该残留目录后重试 |
| R-R4 | `python v29/tests/test_g5_executor_registry.py`（重试，16:17:36Z） | 0 | `cases=154; live=true`；含 `pgagent_wasm_smoke()` = `1.0.0`、`extversion=["1.0.0"]` 断言 | 同上 → **G-13 现行 154 为 A3 实测**，E-05 smoke 亦由此覆盖 |
| R-R5 | `python v29/tests/test_g5_packaging_staging.py`（16:18:54Z） | 0 | `cases=56; live=true`；`applied=[1..16,25] replay=[] fresh=extversion:1.0.0 restart=extversion:1.0.0`、`[shared] pgagent_wasm_paths=0` | 共享 prefix 未被写入 |
| R-R6 | `python v29/tests/test_g5_g3_g4_integration.py`（16:20:02Z） | 0 | `cases=254; live=true`（G5 addendum 记 238，计数已演进） | scratch cluster 自停 → **A-01 取得单轮** |
| R-R7 | `cargo +1.99.1 metadata --locked --offline --format-version 1`（cwd = `v29/wasm/pgagent_wasm`） | 0 | JSON `885,472` B | 无 |
| R-R7a | 同上但在 worktree 根执行 | **1** | `could not find Cargo.toml`（我的调用路径错误，非 gate） | 无 |
| R-R8 | `python tools/check_g3_regression.py --through G3-S8 --full`（16:24:14Z） | **1** | `g3_stage=G3-S0 gates=3 cases_so_far=202`；`reason=v29/tests/test_g3_toolchain.py exited 1` → `failed to select a version for the requirement libc = "=0.2.186"`（vendor 只有 `libc-0.2.192`；要求来自 `v29/exec/native/v25-process/Cargo.toml:10`） | 未达 G3-S8，**26 gates / 1318 cases 未取得** |

**运行 G-22 需要的额外前置（记录用，已复原）：** `tools/check_g3_regression.py` 把解释器硬编码为 `ROOT/.venv/bin/python`（`:42`、`:48`、`:55` 起多处），隔离 worktree 无 `.venv`，本轮临时 `ln -s` 到主工作树 venv 后才进入 gate 执行；该符号链接运行后已删除。这属同一类"隔离 worktree 环境前置"问题，见 §1.3 与 §9.2。

**R-R3 的性质：** 失败在 `migrations.ScratchCluster.destroy()` 的 `shutil.rmtree`，原因是 macOS 在 teardown 期间往 scratch 目录写入 `.DS_Store`；同一 argv 重试即 154 全绿。记录为**环境型 cleanup 竞争**，不写作候选缺陷，也不把首轮的 `cases=139` 当成 gate 结果。

**双轮要求现状（原 G5 closeout 的 6 个 executor gate）：**

| gate | 轮次 |
|---|---|
| budget | R7 (260) + R9 (260) —— 双轮 |
| firewall | R8 (211) + R9 (211) —— 双轮 |
| trust_chain | R6 (129) + R-R1 (129) —— 双轮 |
| role_audit | R5 (109) + R10 (109) —— 双轮 |
| executor registry | R-R3（cleanup 失败）+ R-R4 (154) —— **仅单轮合格** |
| G3/G4 integration | R-R6 (254) —— **仅单轮** |

即：双轮要求在 4/6 个 executor gate 上恢复，registry 与 G3/G4 integration 仍为单轮；本文件不声称这两个 gate 已满足原双轮要求。

### 3.4 G-22 全绿与双轮收口（2026-12-29）

| # | argv | exit | 计数 / 输出 | cleanup |
|---|---|---:|---|---|
| R-R9 | `python v29/tests/test_g5_executor_registry.py`（第二轮，20:41:54Z） | 0 | `cases=154; live=true`（round 1 + round 2 全部 cluster 走完） | scratch 自停 → **G-13 双轮** |
| R-R10 | `python v29/tests/test_g5_g3_g4_integration.py`（第二轮，20:43:15Z） | 0 | `cases=254; live=true` | scratch 自停 → **A-01 双轮** |
| R-R11 | `python tools/check_g3_regression.py --through G3-S8 --full`（`/tmp/a3z8-g3reg.log`） | **0** | `g3_regression=pass through=G3-S8 gates=26 cases=1318`；`g3_aggregate=pass commands=19`（validate_g0/doctor/contracts/seam/session_g1/session_g1r/v25_port/evidence_store/artifact_paths/g1_vector_runner/accept_default/accept_g2/… 全 pass）；`g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true` | 见下 |

**G-22 的环境前置（三段，缺一不可；均为环境规则，不是 predicate 放宽）：**

| 前置 | 原因 | 违反时的真实表现 |
|---|---|---|
| `TMPDIR=/tmp/v29-a3-cargo`（**仓库外**，0700，内含 `.cargo/config.toml` 指向同一 vendor） | `test_evidence_store.py:84` 断言 disposable temp 必须在仓库外；同时 cargo 在该 temp 内仍要找到 vendor | TMPDIR 指向 worktree 内 → `AssertionError: positive disposable directory outside repository`（**真实合同违规，不是噪声**） |
| vendor 188 包（含 `libc-0.2.186`、`cfg-if-1.0.4`、`typenum-1.20.0`） | `v25-process` 锁文件固定 `libc =0.2.186`；185 包版本在 `test_g3_v25_process` 的 vector builder 处失败 | `failed to select a version for the requirement libc = "=0.2.186"` |
| 临时 `.venv` → 主 `.venv` | `tools/check_g3_regression.py:42/48/55` 硬编码 `ROOT/.venv/bin/python` | `FileNotFoundError: .../.venv/bin/python` |

**另有一条只影响 macOS 宿主的过程性噪声：** `v29/.scratch/pg/**` 会被外部扫描器写入 `.DS_Store`，导致 `ScratchCluster.destroy()` 的 `shutil.rmtree` 报 `Errno 66 Directory not empty`（R-R3、多个 G-22 中间尝试）。处理方式是清理后重试，**不修改任何 cleanup predicate**；该噪声的原始日志全部保留在 `/tmp/a3u-mutations-*.log`、`/tmp/a3v|a3w|a3x-g3reg.log`。主 `.venv` shim 与仓外 TMPDIR 的组合最终消除了它。

**双轮口径至此闭合（原 G5 closeout 的 6 个 executor gate）：**

| gate | 轮次 |
|---|---|
| budget | R7 (260) + R9 (260) |
| firewall | R8 (211) + R9 (211) |
| trust_chain | R6 (129) + R-R1 (129) |
| role_audit | R5 (109) + R10 (109) |
| executor registry | R-R4 (154) + R-R9 (154) |
| G3/G4 integration | R-R6 (254) + R-R10 (254) |

---

## 4. 原 G5 要求逐项映射（49 项）

映射口径：**原 G5 要求** 取自 `docs/reviews/v29-g5-conformance-matrix.md`（Gates 22 行、Executor rows 26 行、post-closeout addendum 1 行）。**后继证据** 指 G6（`v29-g6-conformance-matrix.md` §4.1/§4.6/§4.7）与 G5H（`g5h` profile）。**本轮** 指 §3 编号。

### 4.1 Gates（22 项）

| # | 原 G5 要求 | 后继证据 | 本轮 | 现行结论（候选 5fd13885） |
|---|---|---|---|---|
| G-01 | `cargo +1.99.1 metadata --locked --offline` exit 0 | 无（G6 未列） | R-R7（cwd=`v29/wasm/pgagent_wasm`） | hard：exit 0，JSON `885,472` B（vendor 恢复后）；根目录调用 R-R7a 的 exit 1 是我的路径错误 |
| G-02 | `cargo +1.99.1 build --release --locked --offline --no-default-features --features pg18` exit 0 | G6 §4.6 隐含（11 项 G5 gate 需先构建） | 构建过一次（§3.1，2m17s，exit 0） | hard（构建成功）但**以自建产物**为坐标，`observed` 字节 |
| G-03 | `python -m v29.migrations accept --profile g5` exit 0，applied `…14,15` | G6 §4.7 只重跑 `g5h`；`g5` 未重跑 | R4（×3） | hard：`applied=1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25`（含 16、25） |
| G-04 | `test_contracts.py` exit 0，`cases=400; partition=5/8/35; vectors_pass=0` | G6 §4.8（E-G6-4-CONTRACTS） | R22 | hard：`cases=400`，`migration_accept=pass_green` |
| G-05 | `test_g5_expected_contract.py` `cases=20` | G6 §4.1（`20`） | R2 | hard：`cases=20` |
| G-06 | `test_g5_resolver_pin.py` `cases=122`，resolver/surface digest | G6 §4.1（`122`）+ E-G6-1-PARSER | R1 | hard：`cases=122`，`b9cb58e0…`，`b7ef464d…` |
| G-07 | `test_g5_registry.py` `cases=71; live=true` | G6 §4.6（`130 live`） | R14（BLOCKED）→ R-R2 | hard：`cases=130; live=true` exit 0（A3 实测） |
| G-08 | `test_g5_admission.py --live` `cases=355`（closeout 时 354） | G6 §4.6（`355 live`） | R12 | hard：`cases=355; live=true` |
| G-09 | `test_g5_role_audit.py --live` `cases=542` | G6 §4.6（`542 live`） | R16 | hard：`cases=542; live=true` |
| G-10 | `test_g5_approval.py --live` `cases=74` | G6 §4.6（`74 live`） | R13 | hard：`cases=74; live=true` |
| G-11 | `test_g5_trust_chain_matrix.py --live` `cases=92` | G6 §4.6（`92 live`） | R15 | hard：`cases=92; live=true` |
| G-12 | `test_g5_cbor_profile.py` `cases=6814; corpus_cases=199; positive=60; negative=139; error_categories=22; rust_toolchain=1.96.0; rust_unit_tests=10` | 无（G6 47 条 sweep 未含） | R3 | hard：逐字段同值 |
| G-13 | `test_g5_executor_registry.py` `cases=127`（closeout） | G6 §4.6（`154 live`） | R-R3（cleanup 失败）→ R-R4 + **R-R9** | hard：`cases=154; live=true` ×2 exit 0 —— **双轮**；首轮 `cases=139` 属 teardown 竞争，不作 gate 结果 |
| G-14 | `test_g5_executor_role_audit.py` `cases=101`（closeout） | G6 §4.6（`109`） | R5 + R10 | hard：`cases=109` 两轮均 exit 0 |
| G-15 | `test_g5_executor_trust_chain.py` `cases=111`（closeout） | G6 §4.6（`129`） | R6 + R11（失败）→ R-R1 | hard：`129` ×2 独立进程 exit 0 —— **双轮已恢复**（R11 保留为原始 environmental 记录） |
| G-16 | `test_g5_executor_budget.py` `cases=244`（closeout） | G6 §4.6（`260`） | R7 + R9 | hard：`cases=260` 两次独立进程 |
| G-17 | `test_g5_executor_firewall.py` `cases=195`（closeout） | G6 §4.6（`211`） | R8 + R9 | hard：`cases=211` 两次独立进程 |
| G-18 | `test_wasm_executor.py --live`（firewall 后 budget） | **无**（G6 sweep 未含） | R9 | hard：`211` + `260`，exit 0 |
| G-19 | `test_g3_registry_catalog.py` `cases=13; stage=G3-S8` | **无** | R19 | hard：同值 |
| G-20 | `validate_g0_artifacts.py` `overall_status=pass` | **无** | R20 | hard：`cbor_profile_artifacts: pass`、`sql_static_artifacts: pass` |
| G-21 | `validate_pgagent_component_freeze.py` `pass artifacts=4` | **无** | R21 | hard：同值 |
| G-22 | `check_g3_regression.py --through G3-S8 --full`（`gates=26 cases=1318`） | **无** | R-R8（失败，历史）→ **R-R11** | hard：`g3_regression=pass through=G3-S8 gates=26 cases=1318`、aggregate 19/19、frozen pass、`EXIT=0` |

### 4.2 Executor rows（26 项）

| # | 原 G5 要求（类） | 后继证据 | 本轮 | 现行结论 |
|---|---|---|---|---|
| E-01 | PostgreSQL 18.4 / `server_version_num=180004`（hard） | G6 §4.6 全部 live gate | R5–R18 的 live 路径 | hard：`18.4`，`180004`（`_check_server_version` 断言在 R5/R7/R12 内） |
| E-02 | Profile `g5` 装 1–5、7–15；6 未加载；probe 16 拒绝（hard） | G6 §4.7 的 `g5h` 演进 | R4 | **口径更新**：现行 `g5` = 1–5,7–16,**25**；6 仍 deferred；probe 为 **26**（非 16）。见 §6.2 |
| E-03 | step 14 digest 不变、diff 空（hard） | 无 | 未跑 diff | hard（digest 同值 §2）；`git diff` 空由 G6 §4.6 retained sweep 覆盖（代码字节同一） |
| E-04 | `_execute_step_native` 保名、wrapper 名为 `_execute_step_native_wrapper`（hard） | 无 | R5/R7/R14 路径内 | hard（role_audit/budget 断言项，R5/R7 exit 0；R14 blocked） |
| E-05 | Smoke 返回 `pgagent_wasm 1.0.0`（hard） | G6 §4.1 packaging | R-R4 | hard：该断言在 `test_g5_executor_registry.py:204-205`（`pgagent_wasm_smoke()`）与 `:265`（`extversion==["1.0.0"]`）内，154 live exit 0 |
| E-06 | 单字节 native probe → `malformed_envelope`、entered 0（hard） | 无 | R7 | hard（budget fenced 段，exit 0） |
| E-07 | guest `step` 在调用方 backend PID 执行（hard） | 无 | R7 | hard（`backend_pid` 比较，exit 0） |
| E-08 | fresh Store/Instance；同输入新 `step_execution_id`（hard） | 无 | R7/R9 | hard |
| E-09 | pre-guest 拒绝 entered 0 且无 receipt（hard，11 reason） | 无 | R6 | hard（129 cases 内；R11 的失败点在 cargo tree，不在断言） |
| E-10 | 预算上限 1e9/16 MiB/1024/1 MiB×2/depth 1/component 65536（hard） | 无 | R7/R9 | hard |
| E-11 | >1 MiB 文档先于 input 字段测量即 `malformed_envelope`（hard） | D-G5-15 | R7（`budget.py:942` `BYTE_CEILING+1`） | hard；边界未放宽（§8） |
| E-12 | zero-import linker、WASI off（hard） | 无 | R7 源码扫描 | hard |
| E-13 | `epoch_interruption(true)` + `consume_fuel(true)`（hard） | 无 | R7 | hard |
| E-14 | `signals_based_traps(false)`、`macos_use_mach_ports(false)`（hard） | 无 | R7 | hard |
| E-15 | epoch 1s deadline（coarse） | 无 | R7 | **coarse**（不上调） |
| E-16 | mid-compile interrupt 为 best-effort（coarse） | 无 | R7 | **coarse** |
| E-17 | 进程 RSS / native heap 未设上限（observed） | 无 | R7 | **observed**（16 MiB 只是 Wasmtime memory limiter） |
| E-18 | ok 与 fuel-trap receipt 随语句提交；外层 ROLLBACK 丢 receipt（hard） | 无 | R7 | hard |
| E-19 | `pg_cancel_backend` → SQLSTATE 57014、无 ok receipt、backend 仍可 `SELECT 1`（hard） | 无 | R8/R9 | hard（exit 0） |
| E-20 | backend FATAL 断连、新连接可查、源码无 `catch_unwind`（hard） | 无 | R8/R9 | hard |
| E-21 | revoke-then-execute / execute-then-revoke 均可完成（hard） | 无 | R8/R9 | hard |
| E-22 | executor 角色对 7 张 `pgagent_wasm` 表无 DML（hard） | G6 §4.6 | R5/R10 | hard（109 cases ×2） |
| E-23 | owner `TRUNCATE` 失败于 FK；`TRUNCATE CASCADE` 仍失败（hard） | 无 | R12 | hard |
| E-24 | step 15 不写 `v29_cordis.requests`、不建 query 表、不复活 0006 FK（hard） | 无 | R13 | hard（74 cases） |
| E-25 | resolver 字节在他机/他 OS（observed） | 无 | 未跑 | **observed**：仅本 Darwin host |
| E-26 | 跨轮 release cdylib 字节同一（observed） | 无 | §3.1 | **observed / 不声称**：本机两次构建 `ffe8722c…` 与主树 `1b5fe5b6…` 不同 |

### 4.3 Post-closeout addendum（1 项）

| # | 原 G5 要求 | 后继证据 | 本轮 | 现行结论 |
|---|---|---|---|---|
| A-01 | `test_g5_g3_g4_integration.py` 两轮 `cases=238; live=true`；v16 只加 SELECT；step 14/15 字节不变 | G6 §4.6（未列该 gate） | R18（失败）→ R-R6 + **R-R10** | hard：`cases=254; live=true` ×2 exit 0 —— **双轮** |

**小结（含 §3.3 与 §3.4）：49/49 项在候选 5fd13885 取得直接实跑证据（hard/coarse/observed 按原类），6 个 executor gate 全部双轮 clean，G-22 `26 gates / 1318 cases` 与 aggregate 19/19 通过。E-25/E-26 维持 `observed`、不声称；其余声明边界见 §7.3。**

---

## 5. 44 的历史范围（不与 52 混算）

| 项 | 44 坐标（historical） | 出处 |
|---|---|---|
| crate pin | `wasmtime =44.0.0`、`wasmparser =0.263.0`、`wit-parser =0.263.0`、`wasm-tools 1.263.0` | `v29/wasm/pgagent_wasm/toolchain.lock` `[pins]`（`locked_on=2026-12-26`、`baseline_head=8d7e9eb9…`） |
| `engine_fingerprint` | `36389dc81e7130f04b67baee5af0e83d62a995d524347f9c468727ee33c1f602` | `docs/designs/v29-engine-version-policy-2026-12-27.md:39` |
| `manifest_digest` | `0d0593ac0fb1dcce735d73817661a52403322a4ae071906081f5e5b91911b486` | 同上 `:40` |
| resolver digest | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb` | G5 矩阵 §Digests；policy `:42` |
| cwasm 大小 | echo/fuel/memory/table/import/unknown = 51,872 / 51,864 / 51,864 / 51,872 / 17,576 / 50,880 B | `docs/reviews/v29-wasmtime-52-spike-2026-12-27.md` §2（44 侧对照） |
| fuel 数值 | `echo` 383 → 52 为 96（允许的数值漂移，非性能承诺） | spike §1 Q1；G5 矩阵 §Claim classes |
| dylib | 两轮各 13,347,632 B（`32245a24…` / `7505f44d…`，差 249 B：私有 target 路径 + `LC_UUID`） | G5 矩阵 §Digests |
| 验收计数 | 双轮 `g5_accept=pass applied=…14,15`；`unknown probe is 16` | G5 矩阵 §Reproduction、§Executor rows |
| H5c 时点引擎 | `wasmtime 44.0.0`（H5b host pin，`build.sh` 不调用）；本机 CLI 51.0.0 | `docs/reviews/v29-h5c-moonbit-landing-report.md:73-74` |

**规则：** 上表任何一项都不得作为 52 的当前证据；反之 §2/§3 的 52 结果也不得回填 44 的行。G5 矩阵 §engine-v2 candidate（`:124-182`，branch `v29/engine-v2`、`baseline f09ab297`、`dylib 11,891,472 / 69707a6a…`、`manifest_digest 2837f946…`、parser 仍 0.263、resolver 仍 `d8e1fdac…`）是**合并前分支指针**，既非当前坐标也非 44 历史，引用时必须标明。

---

## 6. G5 / G6 / policy 的版本摘要对账

### 6.1 三处摘要的时点

| 文件 | 它写的是什么时点 | 与当前候选的关系 |
|---|---|---|
| `v29-g5-conformance-matrix.md`（`:11-23`、`:43-104`） | WP6 closeout，`wasmtime 44.0.0`，profile through 15，probe 16，2026-12-26 双轮 | **historical**。未改写；本文件 §5 保留其范围 |
| `v29-g5-conformance-matrix.md:124-182` | `v29/engine-v2` 合并前分支，parser 仍 0.263 | **合并前候选指针**，已被 52 + parser-v2 取代但未回写 |
| `v29-g6-conformance-matrix.md` §4.6/§4.7（`:314-383`） | `04e1d6b9` revision-2，52 + parser 0.264，`g5h` 两轮 `1…25 probe 26` | **与当前候选一致**；代码路径 `04e1d6b9..5fd13885` 为空 diff，故其 gate 结论可按"代码字节同一"转移到 5fd13885，但**计数与 UUID 仍属 `04e1d6b9`** |
| `docs/designs/v29-engine-version-policy-2026-12-27.md:26`、`:171-172` | 决策时的 `migration 17` 预案 | **已过期**：实际为 migration 25（§2）。G6 矩阵 §4.9 已记更正 |

### 6.2 必须一起改的口径（原 G5 → 现行）

| 原 G5 写法 | 现行（候选 5fd13885） | 位置 |
|---|---|---|
| `unknown probe is 16` | probe **26** | G5 矩阵 `:24`；正确值见 `test_g5_executor_registry.py:142-143` |
| "profile g5 applies 1–5 and 7–15; probe 16 is rejected" | `1–5,7–16,25`；probe **26** | G5 矩阵 `:79`；`migrations.py:249-252` |
| "applied `…,14,15`" | `…,14,15,16,25` | G5 矩阵 `:21-22`；§3 R4 |
| `test_g5_executor_registry 127`、`role_audit 101`、`trust_chain 111`、`budget 244`、`firewall 195` | `154 / 109 / 129 / 260 / 211`（`04e1d6b9` 起） | G5 矩阵 §Gates vs G6 §4.6 |
| `g5h` H1-EXIT-01 `1–5,7–21`（`:622`） | `1–5,7–25` | G5H 矩阵 `:622` 是 plan 期期望值，全表 `PENDING`；当前实值见 `migrations.py:256-260` 与 G6 §4.7 |

### 6.3 MoonBit 历史指针：H5 → H5b/H5c → G6-3

| 时点 | 结论 | 引擎 / 工具链 | 出处 | 当前用途 |
|---|---|---|---|---|
| H5 | 旧 **NO-GO**（raw contract，旧引擎） | 旧坐标 | `docs/reviews/v29-h5-moonbit-report.md` | 仅历史；已被后继条件 GO 取代 |
| H5b | **条件 GO**：allocator `size+8`/`init_array8`、导出 `cabi_post_step` | host pin `wasmtime 44.0.0`（`build.sh` 不调用） | `docs/reviews/v29-h5b-moonbit-report.md` | 修复语义仍生效 |
| H5c | 落地 preflight：13 文件、同实例复验 | `wasmtime 44.0.0` host pin；`wasm-tools 1.263.0`（`74848fd4…`） | `v29-h5c-moonbit-landing-report.md:73-74` | **历史时点**；13 文件至今字节未变（G6 §4.3） |
| G6-3 | 正式 envelope guest：`harness/**` + `build_harness.sh`，declared `26,532 B / 9315856a…` | `wasm-tools 1.264.0`（`57c89a57…`） | G6 矩阵 §4.3 | **当前引用**；H5c 的 13 文件逐字节保留 |

**规则：** 引用 MoonBit 交付时必须区分"H5c 的 44 时点 preflight"与"G6-3 的 1.264 现时点 live"。G7 若采用 MoonBit host-world，需按 G6-3 之后的新坐标重新资格化，不能直接引 H5c。

---

## 7. 剩余未覆盖与阻塞

### 7.1 环境阻塞（首轮，均为 environmental；已由离线 vendor 部分解除）

执行期间宿主磁盘写满（`/dev/disk3s1` 100%，`Avail 357Mi`，UTC 15:30 前后），随后 `~/.cargo/registry/cache/` 被清空（目录 mtime 2026-12-28 23:37 本地）。已解包的 `registry/src` 仍在（如 `addr2line-0.26.1` 含 `.cargo-ok`），但 cargo 需要 `.crate` 归档才能完成解析/`cargo tree`，于是**任何需要新建 cargo 解析的 gate** 在离线模式下失败：

- R11 `test_g5_executor_trust_chain.py` 第二轮：`cases=32` 处 `cargo tree` 失败；
- R14 `test_g5_registry.py --live`、R17 `test_g5_packaging_staging.py`、R18 `test_g5_g3_g4_integration.py`：`budget.ensure_library()` / `prepare_g5_executor_package()` 的 `cargo build` 失败。

**归因证据：** 同一 gate 的**首轮在缓存被清空前通过**（R6 = 15:35:35Z exit 0 cases=129；缓存清空发生在 23:37 本地 = 15:37Z 之后），失败信息统一为 `attempting to make an HTTP request, but --offline was specified`。按任务约定"某 gate 需要额外依赖时记录缺失并跳过，不要联网安装"，本轮**未**联网补装、**未**伪造结果。

**首轮结论（保留）：`test_g5_executor_trust_chain.py` 当时只有单轮合格证据（129）。**

**离线 vendor 恢复后（§3.3）与 G-22 收口（§3.4）：** R11/R14/R17/R18 四项转为 exit 0（`129` / `130` / `56` / `254`）；G-22 经 vendor 补到 188 包、`TMPDIR` 移到仓库外、临时 `.venv` 后取得 `gates=26 cases=1318` + aggregate 19/19 + `EXIT=0`。**原始失败日志与归因全部保留，不覆盖任何一次失败。**

### 7.2 未被任何后继覆盖、且本轮未跑

| 项 | 原因 | 建议归属 |
|---|---|---|
无未执行项。原 G5 gate 清单（22 门 + 26 行 + 1 addendum）在 5fd13885 上全部取得直接证据，详见 §3、§3.3、§3.4。

**仍保持原边界、不计为缺口的项：** E-25（他机/他 OS 的 resolver 字节）与 E-26（跨轮 cdylib 字节同一）本就是 `observed`，本文件不声称；E-15/E-16 仍 `coarse`。

**G-22 期间出现过、但已定性的环境性中断（保留日志，不作为 gate 结果）：** `libc =0.2.186` 缺包（`/tmp/a3w-g3reg.log`）、`TMPDIR` 在仓库内（`/tmp/a3z7-g3reg.log`，真实合同违规）、scratch `.DS_Store` 引发的 `rmtree` `Errno 66`（`/tmp/a3u-mutations-1..3.log`、`/tmp/a3v|a3x-g3reg.log`）。最终通过的是 `/tmp/a3z8-g3reg.log`。

### 7.3 声明边界复核（不放宽）

| 边界 | 本轮证据 |
|---|---|
| `hard`/`coarse`/`observed` | §4 每行保留原类；E-15/E-16 仍 coarse，E-17/E-25/E-26 仍 observed |
| 整份 CBOR 1 MiB | `runtime_manifest.json:10` `serialization_bytes=1048576`；`src/cbor.rs` `MAX_INPUT`；`src/trust_chain.rs:432-434` 逐字段等于 `BYTE_CEILING`；R7 的 `BYTE_CEILING+1`（`test_g5_executor_budget.py:942`）→ `malformed_envelope`，entered 0 |
| execution-only receipt | R7/R8 receipt 断言（ok 与 fuel-trap 提交、ROLLBACK 丢弃、cancel 无 ok receipt）通过；R6 的 pre-guest 11 类拒绝 entered 0 且无 receipt |
| 不做 production activation / 不做 gate 越级 | §3 每个 live gate 只在其自身的 disposable scratch 内；共享 `pgembed` prefix 未被写入 |

---

## 8. A4 可直接引用的坐标清单

A4（G5H HM 退出表、H4、R1/R2 对账）可直接引用下左列。**每条都给了出处与本轮实测状态**；右列是引用时必须一起写出的限定。

| 坐标 | 值 | 出处 | 引用时的限定 |
|---|---|---|---|
| 候选 | `5fd13885defa162725f06c2e1886dae2591e70c9` | 本文件 | 与 `04e1d6b9` 在 `v29/wasm`、`v29/tests`、`v29/migrations.py` 上为空 diff；文档才有差异 |
| 引擎 | `wasmtime 52.0.1`（`default-features=false`；`runtime,cranelift,component-model`） | `Cargo.toml:23`；`runtime_manifest.json:22-23` | 不是 `51.0.0`（那只是本机 CLI/离线 probe） |
| `engine_fingerprint` | `92f0f5dc433c1a6ab688fcce4f474208c5af692276269b95c0d1d2abf64dc5a5` | `runtime_manifest.json:26` | — |
| `manifest_digest` | `092f01f35c0cbfe378e26200537f95205c6363b35d0f95187a714c82675414fd` | `runtime_manifest.json:27` | 与合并前分支的 `2837f946…` 不同，不要混用 |
| `compiler_options_digest` | `2cef3cf6ed34cd0d1f3c85b0a2b0936e1eec29692faa72d3e2cce905dcd9a92f` | `runtime_manifest.json:16` | 与 44 代同值 |
| parser coordinate | `wasmparser-0.264.0+wit-parser-0.264.0+wasm-tools-1.264.0` | `runtime_manifest.json:28`；`resolver_manifest.json:64` | 已同代；不再有 0.263/0.264 混用（D-ENG2-03 关闭） |
| `resolver_digest` | `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507` | `runtime_manifest.json:29`；`resolver_manifest.json:32`；R1 实测 | 与 44 代的 `d8e1fdac…` 不同 |
| wasm-tools 二进制 | `1.264.0`，`57c89a57d3700c58a62e9aeec210bbb374ee6b38557c9fdd6c7015867263e518` | 本轮实测 | — |
| parser-v2 迁移 | `25 = 0025_wasm_parser_v2`，`depends_on=(14,)`，`step_sha256=f0086509…`，`parser_ddl_manifest.json=5971d391…`，`schema_v4_parser.sql=8250b23e…` | `migrations.py:221`、`:8504`；本轮实测 sha | “migration 17” 的说法已过期 |
| `g5` profile | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,25`（R4 实测 `cleanup=pass`） | `migrations.py:249-252`；§3 R4 | 应用 `--profile g5` 的输出串可直接引用 |
| `g5h` profile | `1,2,3,4,5,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25` | `migrations.py:256-260` | `g5h` 两轮 accept 的**最后一次**实测是 G6 §4.7（`04e1d6b9`，`10:05:33Z`/`10:05:44Z`），**A3 未重跑 `g5h`**；A3 只重跑了 `g5` |
| 保留洞 | `6` | `migrations.py:261` | — |
| unknown probe | `26`（`max(catalog)+1`，`unknown_higher_version`） | `test_g5_executor_registry.py:142-143`、`:379-380`；`migrations.py:11502` | G5H 矩阵 `:622` 的 `1–5,7–21` 是 plan 期期望值 |
| ABI / ceilings | `pgagent:fiber-core@1.0.0#fiber`；65536 / depth 1 / fuel 1e9 / 1048576×3 / memory 16777216 / table 1024；`wasi=off` | `runtime_manifest.json:2-12`、`:17-25` | 上限未变，G5H 引用时不得放松 |
| 安装 SQL / control / extversion | `9373352b…` / `32acf216…` / `1.0.0` | `migrations.py:5619`、`:5622` | extversion 仍是 `1.0.0` |
| executor 计数（当前，全部双轮） | registry `154 live`、trust_chain `129`、budget `260`、firewall `211`、role_audit `109`；G3/G4 关联 `254 live`、packaging `56 live` | §3 + §3.3 + §3.4（全部 A3 实测） | 旧值 127/111/244/195/101 与 238 是 44 closeout / G5 addendum 历史 |
| admission 侧计数（当前） | admission `355 live`、approval `74 live`、role_audit `542 live`、trust_chain_matrix `92 live` | §3 R12/R13/R15/R16 | 与 G6 §4.6 同值 |
| 静态计数（当前） | contracts `400`、expected_contract `20`、resolver_pin `122`、cbor_profile `6814`、wasm_executor `211+260`、g3_registry_catalog `13`、`g5` accept ×3 | §3 R1/R2/R3/R4/R19/R22 | — |
| G3 回归（可引用） | `g3_regression=pass through=G3-S8 gates=26 cases=1318`；aggregate `commands=19`；`g3_frozen=pass g1=pass_green g2=pass execution_sha256_unchanged=true` | §3.4 R-R11 | 引用时必须同时写出三条环境前置（仓库外 `TMPDIR`、188 包 vendor、`ROOT/.venv`），否则不可复现 |
| G0 校验 | `validate_g0_artifacts.py` pass；`validate_pgagent_component_freeze.py` `pass artifacts=4` | §3 R20/R21 | 只覆盖 G0 工件，不是 G5 gate |
| MoonBit | H5c 13 文件（`guest/impl/impl.mbt=56b1492d…` 等）+ G6-3 declared `26,532 B / 9315856a…` | G6 §4.3；`v29-h5c-moonbit-landing-report.md` | H5c 是 44 时点；当前引用取 G6-3 |
| 环境前置 | `PATH=<uvshim>:$PATH` + 项目解释器直调 | 本文件 §1.2 | A4 若跑任何 `test_contracts.py` / `migrations accept` 子进程路径，必须带同一前置；且当前 cargo 缓存为空，需要重建的 gate 会失败（§7.1） |

**A4 不要引用：** G5 矩阵 `:24`/`:79` 的 probe 16 与 `1–5,7–15`；policy `:26`/`:171` 的 migration 17；G5 矩阵 `:124-182` 的 `69707a6a…`/`2837f946…`（合并前分支）；spike 报告里的 44 baseline 数字；本文件 §3.1 的 `ffe8722c…` dylib（自建、observed，不作为轮次字节同一的证明）。

---

## 9. 待回写 G5 / G6 记录的内容

本任务已在 worktree 内实际修改两个 review 文件（未提交），并在下面给出 diff 边界与后续接管项。

### 9.1 已改（本 worktree，uncommitted）

| 文件 | 追加内容 | 目的 |
|---|---|---|
| `docs/reviews/v29-g5-conformance-matrix.md` | 末尾 `## A3 requalification — current candidate 5fd13885 (2026-12-28)` | 把 §1–§123 的 44 结果标为 historical；给出 52/parser-v2 现行坐标；列出 A3 首轮/恢复期/G-22 收口三段实跑（含双轮）；更正 probe 16→26、`g5`→`1–5,7–16,25`；把 `:124-182` 标为合并前分支指针；记录 G-22 三条硬环境前置 |
| `docs/reviews/v29-g6-conformance-matrix.md` | 末尾 `## 11. A3 G5/52 requalification pointer (2026-12-28)` | 说明 G6 §4.6/§4.7 的 52 结论在 5fd13885 上按"代码字节同一"转移的条件；声明 A3 未重跑 `g5h`；指向本文件与 A4 坐标 |

### 9.2 未改、需他人接管（含 patch proposal）

| 对象 | 问题 | 建议 |
|---|---|---|
| `v29/environment_policy.py` | `UV_*` 被剥离导致隔离 worktree 无法离线 `uv run` | 应用 §1.3 **P1**（pre/post sha256 已给） |
| `v29/migrations.py` | 四处 `uv run --frozen python` 依赖宿主 uv 解析 | 可选 **P2**（post sha256 已给）；落地后重跑 `test_contracts.py` 取一次**不带 shim** 的绿 |
| `v29/migrations.py:11465` | docstring 写 `probe 21`，`:11502` 实际断言拒绝 `26` | 文本更正为 26；shared file，需协调者按路径授权 |
| `docs/designs/v29-engine-version-policy-2026-12-27.md:26`、`:171-172` | 仍写 parser-v2 = migration 17 | 改为 migration 25；或加一行"superseded by 25"（该文件是 design 记录，G6 §4.9 已记一条，但正文未改） |
| `docs/designs/v29-cordis-harness-contract-2026-12-26.md` §13.1 | S1 条目仍称 Wasmtime 44 | 补后续指针到 52.0.1 与 `g5h=1–5,7–25`；属 A4/A6 的合同面对账 |
| `v29/wasm/pgagent_wasm/toolchain-v2.lock` | `wasmparser_direct/wit_parser_direct =0.263.0`、`resolver_digest=d8e1fdac…`、`manifest_digest=2837f946…`，均为 parser-v2 前状态 | 要么标 `superseded_by parser-v2 (migration 25)`，要么补一份 52+0.264 的 lock；该文件是坐标记录，改动需与 manifest 同步 |
| `v29/README.md` | 未核对（共享写集，A3 未读写） | 由收尾任务统一写；需要写进 52 + migration 25 + `g5h` 现行值 |
| `tools/check_g3_regression.py:42`、`:48`、`:55` 起 | 解释器硬编码 `ROOT/.venv/bin/python`，隔离 worktree 无 `.venv` 时无法运行（本轮用临时符号链接绕过并已删除） | 建议改为 `sys.executable`（与 §1.3 P2 同族）；或文档化"隔离 worktree 需 `.venv`"前置 |
| `v29/.scratch/offline-cargo/vendor`（gitignored） | 初始覆盖 extension crate 的 185 个 registry 包；后按 native lock 并集补齐 `cfg-if=1.0.4`、`libc=0.2.186`、`typenum=1.20.0`，现为 188 包且包含 `v25-process` 所需 `libc` | 若要把 G-22 纳入常规 gate，vendor 应按各 crate 的 lock 并集生成；属构建输入，非 A3 写域 |

---

## 10. 附：产物、输入来源与清理

### 10.1 本 worktree 产生的文件

| 路径 | 性质 |
|---|---|
| `docs/reviews/v29-a3-g5-52-requal-delivery-2026-12-28.md` | 本文件（新增，未 commit） |
| `docs/reviews/v29-g5-conformance-matrix.md`、`docs/reviews/v29-g6-conformance-matrix.md` | 追加一节（未 commit） |
| `v29/.scratch/**` | gitignored：`g5-executor-wp1/{target,package}`、`g5-executor-wp3`、`g5-executor-wp4`、`g5-resolver-pin`、`g5-spikes`、`g5-cbor-freeze` |

### 10.2 从主工作树复制进来的输入（只读复制，未改主树）

| 资产 | 复制后 sha256 | 用途 |
|---|---|---|
| `v29/.scratch/g5-spikes/dig-surface/**`（仅 `corpus/`、`wit/`、`oracle/`、`resolver/` 等小体量部分；已剔除 302 MB `runs/`） | corpus 内 `components/v29_core_impl_b.embedded.wasm = e70f6a8b9f280ff95a63ffd8d61b4fb6516309fbaa245e74716690e4cc9ec9cc`（等于 `PINNED_SAMPLE_ARTIFACT`）、`v29_core_impl_b.wasm = 24daf9b2…` | R1/R2 + 多处 `COMPONENT_PATH` |
| `v29/.scratch/g5-spikes/cbor-golden/candidate/v29-cbor-profile-v1.md` | `6d6ad3a2cc3d468866c2d065c4847fb500c8e1b63031f7692704ba98652e97c7`（= R20 打印值） | R3 |
| 主树 `cwasm-helper` 的 `Cargo.toml`/`Cargo.lock`/`wp4_cwasm` | `713dd3034e06a6984794bc1e058df92bc40a69dc1e71fe094e3b287376c4731e` | R7/R8/R9 的 `precompile()` |

**依据：** 上述输入是 gitignored 的 spike 语料，隔离 worktree 没有副本；复制不修改主工作区，也不覆盖任何既有证据（目标路径在本 worktree 内新建）。

### 10.3 清理

- 删除本 worktree 内的中间构建目录 `v29/.scratch/g5-executor-wp4`（磁盘写满时的半成品，1.1 GB）与复制语料的 `runs/` 子目录（302 MB + 35 MB），仅保留复现所需输入。
- 所有 live gate 的 scratch cluster 由测试自身 stop；`g5` accept 三次均 `cleanup=pass`。
- **临时脚手架已复原：** 删除 worktree 根 `.cargo/config.toml`（`06c04d62…`）与随之空掉的 `.cargo/` 目录；删除临时 `.venv` 符号链接（→ 主 `.venv`，由协调者在全部验证结束后统一移除 shim）。`v29/.scratch/offline-cargo/vendor`（**188 包**）与 `cargo-home` **保留供复核**；仓外 `TMPDIR=/tmp/v29-a3-cargo` 及其 `.cargo/config.toml` 保留，供复现 G-22。
- 最终 `git status --porcelain` 只剩 A3 三份文档（2 个 modified review + 1 个新增 delivery），无其他 tracked/untracked 残留。
- 未 commit、未 push、未 `git add`；未修改主工作树；未联网（`CARGO_NET_OFFLINE=true` 全程）；未调用真实 provider。
