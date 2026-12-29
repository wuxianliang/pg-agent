# v29 G7-1 — host world, host admission and default-closed delivery (2026-12-29)

**Scope:** synchronous G7 slice 1 only (host world, host admission, default closed).
**Not covered:** reentry/callbacks (G7-2), capability handles and nested budgets
(G7-3), query/RLS/RR (G7-4), integration closeout (G7-5), external continuation
(G7-X), migration 26 / probe 27 (shared registry line).
**Base commit:** `3dc73d2ff32dc094b2a374f36220184cec8170f7`.
**Worktree:** `rp/agent/e8f788aa-agent`, uncommitted (no commit, no push).

## 1. What was built

| Area | Path | State |
|---|---|---|
| Host contract package | `v29/wasm/pgagent_wasm/contracts/pgagent-fiber-host-1.1.0-fiber/{expected.wit,contract.json,provenance.md}` | new |
| Host discovery manifests | `v29/wasm/pgagent_wasm/{host_expected_contract_manifest.json,host_runtime_manifest.json}` | new |
| Host resolver binary | `v29/wasm/pgagent_wasm/resolver/src/bin/pgagent_wasm_resolver.rs` | new (second bin, same crate) |
| Python admission | `v29/wasm/pgagent_wasm/admission.py` | host branch added; core entries unchanged |
| Executor surface parameterization | `v29/wasm/pgagent_wasm/src/resolver.rs` | contract-parameterized; core wrapper byte-identical |
| C17 host probe | `v29/wasm/languages/c17/host/{src/guest.c,build.sh,toolchain.lock,README.md}` | new |
| Rust host probe | `v29/wasm/languages/rust/host/{src/lib.rs,Cargo.toml,Cargo.lock,build.sh,toolchain.lock,README.md}` | new |
| Vectors | `v29/wasm/vectors/{g7-host-world.json,g7-manifest.json}` | new |
| Gate | `v29/tests/test_host_import.py` | new |
| Protected re-pin | `v29/tests/test_g5_executor_trust_chain.py` | additive entries only |

## 2. Core identity is unchanged (frozen)

The pinned core resolver (`v29-dig-surface-resolver`, `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`,
2,627,568 B) is byte-identical to the pre-existing core binary. `resolver/src/main.rs`,
`resolver_manifest.json`, `runtime_manifest.json`, `src/trust_chain.rs`, `src/budget.rs`,
`src/receipt.rs`, `src/executor.rs` are untouched. `expected_contract_manifest.json` and
the core contract package are untouched.

The host world therefore ships a **separate binary** in the same crate
(`pgagent_wasm_resolver`, SHA-256 `223f43658652b372a9e584701659704eb6bbd2aaa3da29ae6a5c33154c05aecb`,
3,611,680 B) rather than changing the core resolver identity. Host identity is recorded in
`host_runtime_manifest.json.resolver_identity`, which also pins the frozen core digest.

Differential evidence that the two binaries cannot drift on core decisions:
290 comparisons (145 corpus components × `surface`/`admit-core`) between the frozen core
binary and the host binary — **0 differences**.

Cross-world isolation, measured directly:

- core binary + `--mode admit-host` → `rejected / usage`
- host binary + `--mode admit-core` → `rejected / unsupported_profile`

## 3. Host contract and admission

- WIT (305 B, LF, no BOM): one export `step`, two imports `invoke`/`query`.
- `profile_id` `v29-wasm-host-admission-profile-v1`, ABI `pgagent:fiber-host@1.1.0#fiber`.
- `expected_wit_source_digest` = `3944c68c6c4a0436ab2cab1d5d4f89eeac8f50fed52d983da3f96ede6f4d4f3b`
  (SHA-256 of `v29-wasm-host-admission-profile-v1/expected-wit` NUL + bytes).
- `expected_surface_digest` = `1f18b8537ee56dd6c8997ce551392f39d2eca49ee68634335154c252dea33384`,
  produced by the pinned resolver in `admit-host` mode — not hand-written, not pending.
- Declaration (273 B, canonical) requires `imports=["invoke","query"]`,
  `exports=["step"]`, `capabilities=["invoke","query"]`.

Four-layer consistency actually checked by the gate: manifest ↔ contract file digests,
contract ↔ recomputed WIT digest, declaration ↔ resolved surface names, artifact ↔
contract surface digest (both languages resolve to the same pinned digest).

## 4. Real artifacts and dual clean builds

C17 (`v29/wasm/languages/c17/host/build.sh`, pinned clang 23.1.6 + wasm-tools 1.264.0):

| artifact | bytes | SHA-256 |
|---|---|---|
| core.wasm | 472 | `ac0aec38126d6b03a1a742c230f6855dd2149d6288d8394f528eb2225fc5a59b` |
| component.wasm | 1527 | `4a520141f52069e03981879f29773d20d9e2ca3934c784494958af7f9ef60cd8` |
| declared.wasm | 1821 | `b2d1bdb4d00b30ab41c74da8b1c0bca30e778830fb73ee32235189324e2ea600` |

Rust (`v29/wasm/languages/rust/host/build.sh`, rustc 1.100.0, `wasm32-unknown-unknown`,
zero dependencies, private `CARGO_TARGET_DIR`/`CARGO_HOME`, network sandbox):

| artifact | bytes | SHA-256 |
|---|---|---|
| core.wasm | 262 | `7728b1ed041f1384acd038017c409ad9d6606b7adf4016dbbe4ffcd9e116fbe8` |
| component.wasm | 1344 | `b73f54ca4230b9fa477355edc410d0256468a06a02b9c4731026393a02a1a0d2` |
| declared.wasm | 1638 | `95e1bf0a4fcd2644286872031c737650393cbb4651edd03544f5b81c985cc0fc` |

Both builders run **two independent clean rounds** and fail closed unless core, component
and declared digests match; both published `build.json` (`clean_builds=2`,
`digests_equal=true`).

Canonical ABI, measured rather than assumed (two traps worth recording): world-level
function imports need core module name `$root` (naming the module `invoke` fails with
`module requires an import interface named invoke`), and a `result<...>` return uses a
trailing return pointer, so imports return `()` and `step` returns `i32`. Because
clang/LLD garbage-collect unreferenced imports, the probe keeps them live from a branch
that no admitted request can reach (first byte `0x00`, impossible for a CBOR wrapper).

Both probes are **admission probes**: for a canonical `v29-g7-host-step-input-v1` wrapper
they return the ABI `err` variant `host_probe_admission_only`. They are not the G7-2
reentry callers and must never be read as business success.

## 5. Gates actually executed

| Command | Exit | Cases | Notes |
|---|---|---|---|
| `v29/tests/test_host_import.py` | 0 | 100 checks, `not_run=0` | contract/manifest, core invariants, declaration matrix, identity separation, resolver positives+negatives, default closed |
| `v29/tests/test_contracts.py` | 0 | 400 | core SQL/contracts unchanged |
| `v29/tests/test_g5_expected_contract.py` | 0 | 20 | core expected contract unchanged |
| `v29/tests/test_g5_resolver_pin.py` (with `V29_G5_RESOLVER`) | 0 | 119 | core resolver pin, binary digest `b9cb58e0…` |
| `v29/tests/test_g5_admission.py --live` | 0 | 355 | live, disposable PG 18.4, cleanup proof pass |
| `v29/tests/test_g5_approval.py --live` | 0 | 74 | live |
| `v29/tests/test_g5_trust_chain_matrix.py --live` | 0 | 92 | live |
| `v29/tests/test_g5_role_audit.py --live` | 0 | 542 | live |
| `v29/tests/test_g5_cbor_profile.py` | 0 | 6814 | 199 corpus cases |
| `v29/tests/test_g5_executor_trust_chain.py` | 0 | 133 | in-process surface parity vs pinned core binary |

`test_g5_resolver_pin.py` under `V29_G5_RESOLVER` exercises 119 rather than 122 cases:
the three `builder_*_digest` checks only run on the clean-build branch. Recorded, not
counted as pass.

## 6. Not run (explicit)

| Item | Reason |
|---|---|
| `test_g5_executor_registry.py` | `cargo build exit 101` → `No space left on device` while compiling pgrx-pg-sys/wasmtime; the host has ~1.4 GiB free and the build needs several GB. Attempted three times (fresh target, `V29_G5_EXECUTOR_CARGO_TARGET_DIR`, symlink to the main 1.7 GiB cache); each exhausted the disk. |
| `test_g5_executor_budget.py`, `test_g5_executor_firewall.py`, `test_g5_executor_role_audit.py` | Same building requirement and same disk constraint; not executed. |
| `test_multilang*.py` / G6 live | Not executed in this slice; G6 core guests were not touched. |
| `M01` (migration 26, probe 27, fresh/upgrade/no-op) | Owned by the shared registry line; `v29/migrations.py`, registrar, SQL/ACL and registry tests were deliberately not written here. |
| Local extension rebuild from this tree | Not achieved: offline pgrx/wasmtime build exceeds available disk. Live admission evidence therefore ran on the pre-existing G5 package (`v29/.scratch/g5-executor-wp1/package`, `source_digest cbd919e4…`), i.e. it is core-regression evidence, **not** proof that the current native tree was rebuilt. Native re-qualification remains A3/G7-5 work. |

## 7. Deviations and decisions

1. **Separate host resolver binary.** Rather than re-pinning the core resolver digest,
   the host `admit-host` branch lives in `resolver/src/bin/pgagent_wasm_resolver.rs`
   (same crate, shared reviewed `pgagent_component.rs`/`strict_json.rs` modules). This
   keeps `runtime_manifest.json`, `trust_chain.rs` and the core binary frozen, and avoids
   a second executor or loader. Design §13.4 names `src/bin/pgagent_wasm_resolver.rs`
   under the executor crate; the user-directed `resolver/src/bin/` location is used
   instead because the executor crate is a `pgrx` cdylib whose bin target would drag the
   PG toolchain into a pure-admission tool.
2. **Protected re-pin is additive.** `test_g5_executor_trust_chain.py`
   `PROTECTED_REPIN_SHA256` keeps every original entry at its original digest and adds
   exactly the three host contract files plus the new host resolver source. The exact
   change-set predicate, frozen digests, `G6_BASELINE_COMMIT` and `RESOLVER_DIGEST` are
   unchanged.
3. **Core resolver rebuild is not reproducible in this worktree.** A local clean build
   produced `f93a8741…`; the differential `290/0` and `test_g5_executor_trust_chain`
   (133 cases) were therefore run against the exact pre-existing core binary, and the
   core manifest was **not** edited. The difference is a build-environment artifact
   (directory-source vendor remapping vs registry-source remapping), not a source change.
4. **Host execution ceilings** live only in `host_runtime_manifest.json`
   (`host_depth=4`, `host_step_child_calls=32`, `handle_count=32`, query caps) and are
   not enforced by any native code in this slice — G7-2/G7-3 own enforcement.
5. **Default closed** is structural, not just declarative: there is no
   `execute_host_step`, no host linker branch, no host trust-chain path and no policy row
   in this tree, so an admitted host artifact still cannot execute.

## 8. Next

G7-2 (linker, C guard, fresh child, reentry, PG error firewall) consumes this contract,
the two host probes and the pinned host surface digest. Migration 26 must land through
the shared registry line before any host execution proof is meaningful.

---

## 9. 主工作区整合复验（2026-12-29）

本文件前述 worktree 磁盘 not_run 不直接作为最终结论。写集整合到 main 后，使用主路径现有
增量构建缓存、A3 的 188-package vendor 与同一 host/core resolver 工件，完成了全部剩余回归：

| 命令 | exit | 主工作区实测 |
|---|---:|---|
| `uv run --frozen python v29/tests/test_host_import.py` | 0 | **130 checks / not_run=0**（共享 SQL 默认关闭、host resolver digest+size、22 个 vector 文件 digest 均纳入断言） |
| `uv run --frozen python v29/tests/test_g7_core_host_differential.py` | 0 | 145 components × 2 modes = 290 comparisons, mismatches=0（仓库内 gate，不再只是 scratch 差分） |
| `uv run --frozen python v29/tests/test_g5_executor_registry.py` | 0 | 155 cases, live=true |
| `uv run --frozen python v29/tests/test_g5_executor_budget.py` | 0 | 264 cases（`src/resolver.rs` 与新增 host 文件精确 re-pin） |
| `uv run --frozen python v29/tests/test_g5_executor_firewall.py` | 0 | 215 cases |
| `uv run --frozen python v29/tests/test_g5_role_audit.py --live` | 0 | 542 cases |
| `uv run --frozen python v29/tests/test_g5_executor_trust_chain.py` | 0 | 133 cases，in-process core parity |
| `uv run --frozen python v29/tests/test_g5_admission.py --live` | 0 | 355 cases, cleanup=pass |
| `uv run --frozen python v29/tests/test_g5_expected_contract.py` | 0 | 20 cases |
| `V29_G5_RESOLVER=<core binary> uv run --frozen python v29/tests/test_g5_resolver_pin.py` | 0 | 119 cases，core resolver `b9cb58e0…` |
| `uv run --frozen python v29/tests/test_g7_registry.py` | 0 | 335 cases, live=true |
| `uv run --frozen python v29/tests/test_contracts.py` | 0 | 400 cases |
| `uv run --frozen python v29/tests/test_g3_registry_catalog.py` | 0 | 13 cases |
| `uv run --frozen python -m v29.migrations accept --profile g5` | 0 | historical exact set, cleanup=pass |
| `uv run --frozen python -m v29.migrations accept --profile g8s` | 0 | historical exact set, probe 27, cleanup=pass |
| `uv run --frozen python -m v29.migrations accept --profile g5h` | 0 | historical exact set, probe 27, cleanup=pass |
| `uv run --frozen python -m v29.migrations accept --profile g7` | 0 | applied through 26, probe 27, cleanup=pass |

主日志：`/tmp/g7-main-native-gates.log`、`/tmp/g7-main-native-fixes2.log`、
`/tmp/g7-main-executor-fixes.log`、`/tmp/g7-main-registry-final.log`。因此 §6 的 executor
registry/budget/firewall not_run 已由整合结果闭合，不再作为当前缺口。独立 clean native
re-qualification、G6 live multilang、G7-2 reentry、G7-3 capability、G7-4 query 和生产
activation 仍是不同工作项，不由此推导。

补充：Rust host README 已补齐（5,747 B，`4c7c8609…`）。主设计 §13.4 已把实际
`resolver/src/bin/pgagent_wasm_resolver.rs`、`schema_v5_host_import.sql`、host manifest、
C17/Rust host 树、vectors 与 `test_g7_registry.py` 路径写回真实落点。core resolver、
core runtime manifest、trust_chain 和旧 protected predicates 均未改变。
