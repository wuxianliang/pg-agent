# V29 H5 MoonBit T4 报告

> **历史结论说明（2026-12-27 更新）：** 本报告的 NO-GO 是 H5 时点的结论。其后 H5b 修复 allocator 与 `cabi_post_step` 并给出条件 GO，H5c 已把 MoonBit 落地到 `v29/wasm/languages/moonbit/**`；用户已裁决 MoonBit 作为 S1 第三语言接入。本报告保留为历史证据，不删除、不改写其原始结论；现行准入状态见 `docs/reviews/v29-h5b-moonbit-report.md`、`docs/reviews/v29-h5c-moonbit-landing-report.md` 与 `docs/reviews/v29-g5h-deviation-ledger.md`（D-G5H-01/D-G5H-10）。

**日期：** 2026-12-27  
**范围：** 仅 T4；T1/T2/T3 未重跑  
**总体结论：** **NO-GO**  
**G5H 建议：** **移除 MoonBit，不保留在 G5H 语言集**  
**T4 build/G5 runner：** GO，120/120 checks，退出码 0  
**T4 ABI-negative runner：** GO，18/18 checks，退出码 0  
**权威汇总：** `v29/.scratch/h5-moonbit/runs/t4/final-summary-v2.json`

> T4 的两轮独立构建、declaration、真实 G5 路径、共享向量和负例均完成；但是 H5 计划要求 M1–M8 全部通过。保留的 T3 同实例动态诊断明确给出 **M4 NO_GO**：MoonBit guest 在未达到 16 MiB 限额时发生非预期 `MemoryOutOfBounds`。因此不能把 fresh-instance G5 成功外推为 H5 GO。

---

## 1. 范围与证据纪律

本任务只做了：

1. 在 `runs/t4/round-{1,2}` 使用两份独立 `MOON_HOME` 和 clean target 重建 core/embedded/component；
2. 追加与 C17/Rust 相同 schema 的唯一 canonical `pgagent:component` declaration，并比较 raw bytes SHA-256 与 G5 `artifact_digest`；
3. 复用 Rust preflight runner，在 disposable PostgreSQL 18.4 中执行 admission → approval → build/attestation → CAS → `pgagent_wasm.execute_step(bytea)` → receipt；
4. 执行共享 ABI-negative corpus 和限额负例；
5. 对同一 `preflight-step-v1` 输入/输出 bytes 做 C17/Rust/MoonBit 对齐；
6. 生成 T4 机器证据和本报告。

未做：不重跑 T1/T2/T3；不修改生产源码、SQL、WIT、migration、lockfile 或共享 `pgembed` prefix；不调用真实 provider；不创建 signoff；不 commit/push。Rust host library 与 cwasm helper 只读复用，未在 T4 重编译。

T3 的初版 11 向量证据已由 T3 自身保留为 `runs/t3/attempt-0-custom-vectors.json`，SHA-256 为 `4ae3f8513f9c9ad3ee7da2af2f4fd210e4e8153f9dfc2eb50e1fa60613a2bfd9`。后续更完整的 T3 文件是 `runs/t3/vectors.json` / `limits.json` / `status.json`；T4 没有改写它们。

### 1.1 T2 过时记录的处理

- `runs/t2/route-a-initial-limits.json` 保留旧状态 `NO-GO at M3` 和 `component.created=false`，已被后续实际 component 否定。
- 当前 `runs/t2/limits.json` 是 v2 静态记录，仍有 `PENDING_T3_T4` / `OVERALL M4 NOT PASS` 的历史字段。
- T4 新增 `runs/t4/t2-limits-superseded.json` 标注这些记录的适用范围；T2 原文件未修改。实际 T2 component 为 10,086 B，SHA-256 `13034ca252eac2dce222ad84dd1ec13a695abda47a1fbde85dfba353ab5deba5`。

---

## 2. M1–M8 判定

| 里程碑 | 结果 | 实测摘要 | 主要证据 |
|---|---|---|---|
| M1 工具链锁定、lane-local、离线重建 | **PASS** | 两轮使用不同 `moon-home-final`，clean target；MoonBit copy/version/build 均退出 0；两轮均 `sandbox-exec (deny network*)` + `env -i` | `runs/t4/repro-v2.json`、`summary.json`、`logs-resume-4/` |
| M2 core 零 import 与最小导出 | **PASS** | 两轮 core 均 0 import；导出精确为 `memory`、`step`、`cabi_realloc`；validate/print 退出 0 | `core-print-round-{1,2}.out` |
| M3 component 化与 world | **PASS** | embed/new 成功；外层 0 import、仅 `step`；expected WIT targets 退出 0；surface digest 匹配 | `summary.json` `builds[]`、`component-wit` / `component-targets` |
| M4 尺寸、内存、table、I/O、depth | **FAIL** | 静态尺寸与 fresh-call G5 限额通过；但同实例重复调用出现非预期 OOB，大输入第二次调用在 9,961,472 B、低于 16 MiB 时 trap，且非 limiter 正常拒绝 | `runs/t4/limits.json`、`runs/t3/status.json` |
| M5 Wasmtime 44 向量 | **PASS** | 初版 11/11；后续共享 golden 16/16 cases、20/20 runs；Wasmtime crate `44.0.0` | `attempt-0-custom-vectors.json`、当前 `vectors.json` / `status.json` |
| M6 两轮 clean build digest | **PASS** | core、embedded、undeclared component、最终 declared component/artifact_digest 两轮全部字节一致 | `runs/t4/repro-v2.json` |
| M7 真实 G5 路径 | **PASS** | PG 18.4；admission/approval committed；build/attestation/CAS/execute/receipt 全通过；26 receipts；cleanup 完整 | `runs/t4/g5.json` |
| M8 C17/Rust 向量与负例对齐 | **PASS** | `preflight-step-v1` 输入/输出 bytes 完全一致；45/45 component admission/resolver/SQL checks；11/11 runtime backfill；四个必需负例全部正确拒绝 | `runs/t4/cross.json`、`runs/t4-abi/summary.json` |

**最终：只有 M4 失败，但 H5 规则是任一 M2–M7 实测失败即 NO-GO，所以总体为 NO-GO，不是 INCONCLUSIVE。**

---

## 3. 工具链与固定输入

| 项 | 版本 / 路径 | SHA-256 / 说明 |
|---|---|---|
| MoonBit | `moon 0.1.20261218 (6ec65ea 2026-12-18)` | `moon` `b9c71abae789c31d9695b2ae7ccf6bf8e0e1a2469ac5edbe889b18268d4f654f` |
| moonc | `v1.0.0-rc3+59b6157b9 (2026-12-22)` | `153a10bf6f8c45f17b539d3ae830e2dcd487c429d787854280e3c31fbcf08bf3` |
| moonrun | `0.1.20261218` | `35af1c1f61136fd0b0c888391ded78004b48bb8bd68ec4b1bc5c42a469988d98` |
| wasm-tools | `/opt/homebrew/bin/wasm-tools`，1.263.0 | `74848fd45a5be18118995544470c1de5e7f3b68432cc23c609181f76e03b8ce6` |
| WIT | H5 `wit/expected.wit`，与 G5 expected 完全相同 | `03ee295b1c3d593e064eae1180acf58c052cee21f6a311bc47b1aef989cfde90` |
| G5 host | Rust 1.99.1 / pgrx 0.20.1 / Wasmtime =44.0.0 | 只读复用 Rust host library `bce8ad1156396a34b23c76647dd275f31549bb2552af926ff9853019228749f7` |
| cwasm helper | Rust harness `wp4_cwasm` | `ab4835df2af072ba5ae258fae2710d7c60e0d3f0127e5fb0546866da0847182d` |
| resolver | retained Rust run 副本，原 primary 路径缺失 | `d8e1fdacc7ef46401ec6429c92831455ace997fee8bd9f0b0d392bbefd304dbb`；复制后再次校验 |
| PostgreSQL | disposable scratch，server_version_num `180004` | PostgreSQL 18.4；每轮独立 cluster，执行后销毁 |
| T3 Wasmtime host | `wasmtime =44.0.0`，default-features=false | features `runtime,cranelift,component-model`；async off；fuel on |

两轮实际 `MOON_HOME`：

- `runs/t4/round-1/moon-home-final/`
- `runs/t4/round-2/moon-home-final/`

两者由同一 pinned lane-local toolchain 独立复制，路径不同，binary digest 相同；`target_was_clean=true`。它们不是 preliminary shared-home build 使用的共同缓存。

---

## 4. 构建命令与退出码

最终主命令：

```sh
uv run --frozen python v29/.scratch/h5-moonbit/runner/run.py --run-id t4
# exit 0; scoped verdict GO; 120/120 checks
```

每一轮均执行以下命令；`N=1,2`，所有退出码均为 **0**。完整 argv、cwd、stdout/stderr digest 见 `runs/t4/command-summary.json` 与 `runs/t4/summary.json`。

| 阶段 | 命令（路径缩写） | round-1 | round-2 |
|---|---|---:|---:|
| 独立 toolchain | `/bin/cp -R toolchain/moon-home runs/t4/round-N/moon-home-final` | 0 | 0 |
| 版本 | `round-N/moon-home-final/bin/moon version --all` | 0 | 0 |
| MoonBit core | `sandbox-exec -p '(version 1)(allow default)(deny network*)' env -i ... moon -C route-a/generated build --target wasm --release --strip --frozen --target-dir round-N/target` | 0 | 0 |
| core validate | `wasm-tools validate round-N/core.clean.wasm` | 0 | 0 |
| core print | `wasm-tools print round-N/core.clean.wasm` | 0 | 0 |
| embed | `wasm-tools component embed wit --world fiber core.clean.wasm -o embedded.clean.wasm` | 0 | 0 |
| component new | `wasm-tools component new embedded.clean.wasm -o component.clean.wasm` | 0 | 0 |
| raw component validate/targets | `wasm-tools validate` / `component targets expected.wit --world fiber` | 0 / 0 | 0 / 0 |
| declaration 后 validate/targets/wit/print | 对 `declared-component.wasm` 执行对应 wasm-tools 命令 | 全部 0 | 全部 0 |
| cwasm precompile | Rust `wp4_cwasm round-1/declared-component.wasm component.cwasm` | 0 | 不重复 |

ABI/负例主命令：

```sh
uv run --frozen python v29/.scratch/h5-moonbit/runner/run_e_abi.py --run-id t4-abi
# exit 0; scoped verdict GO; 18/18 checks
```

附加表面检查：

```sh
wasm-tools component wit .../import-host.wasm       # exit 0
wasm-tools component wit .../identity-world.wasm    # exit 0
```

派生证据收集命令 `python3 -I v29/.scratch/h5-moonbit/runner/collect_t4.py` 退出 0。收集器的 M1 字符串匹配错误及更正见 §11；原始构建日志未受影响。

---

## 5. Declaration、尺寸、导入导出与签名/attestation

### 5.1 Canonical declaration

`runs/t4/declaration.json` 是嵌入 component 的精确 236-byte payload，SHA-256 `f5b67b6a363bc4d5b79244082c084c28526eb042b5cb3d8dfb24c71096c1974c`，与 C17/Rust schema 和 digest 相同：

```json
{"capabilities":[],"component":{"package":"pgagent:fiber-core","version":"1.0.0","world":"fiber"},"exports":["step"],"imports":[],"profile":"v29-wasm-admission-profile-v1","schema":"v29-wasm-admission-declaration-v1","schema_version":1}
```

通过生产只读 helper `append_custom_section` 追加唯一 `pgagent:component` custom section；`section_count=1`、canonical、0 imports、1 export section。

### 5.2 Digest 语义

| 产物 | Bytes | SHA-256 |
|---|---:|---|
| core `.clean.wasm` | 9,816 | `a7d9e3651d3ba558d1432f01843f950855a1dcb1d05d81591b7e7ed793ffac3a` |
| embedded `.clean.wasm` | 10,004 | `b1e48e6df64c0bfde4cff471b6ff50e5cc2b7430eff4919f0b4340f9c8ad8eb0` |
| 未加 declaration 的 component `.clean.wasm` | 10,086 | `13034ca252eac2dce222ad84dd1ec13a695abda47a1fbde85dfba353ab5deba5` |
| **最终 declared component raw bytes** | **10,343** | **`b82ee43d88e8c6d96f3903fdc1e995e719139af53875116228c37f5402e6d29c`** |
| cwasm | 157,696 | `938a19744a04a036b792cba190d4a01d31df41988d9846f67f68e1193e4868d8` |

与 Rust runner 一致，G5 `artifact_digest` 是**最终 declared component 的完整原始字节**的 SHA-256，即 `b82ee43d…6d29c`；不是 cwasm digest、declaration JSON digest、hex 文本 digest。未加 section 的 10,086-B component digest 也单独保留，避免“raw component”术语歧义。

### 5.3 WIT / world / attestation

最终 component 的 `component wit`：

```wit
package root:component;

world root {
  export step: func(input: list<u8>) -> result<list<u8>, string>;
}
```

- 外层 imports：0；exports：仅 `step`；WASI off。
- ABI：`pgagent:fiber-core@1.0.0#fiber`。
- resolved surface：`b7ef464dcc8cf7d1a3c50a2ddb1ae1040758539993efc1d16b6894ad3ecab334`，与 C17/Rust expected surface 相同。
- attestation ID：`dbdad63e-ca0c-5df1-84db-4edcc830e961`；evidence digest：`6584cbc42f08c7ab1c948478e8aeb4187058fd24868697003c3710da81e2b8cb`。
- 本 preflight 没有新增独立加密签名或 owner signoff。build/attestation 使用与 Rust 相同的 direct-SQL harness 边界；admission、approval、execute 和 receipt 使用真实 G5 API。

---

## 6. Wasmtime 44 向量摘要

### 6.1 保留的初版基线

`attempt-0-custom-vectors.json`：`all_passed=true`，11/11，empty 到 1 MiB 输入，语义均为 `input || b":g6"`。该初版的 `mib-input-1048576` 产生 1,048,579 B 输出，超出 G5 output ceiling；T3 的 `pre-recovery-assessment.json` 已将它明确降为 diagnostic，不用作 M4 成功证据。

### 6.2 后续完整 T3 证据

当前 `vectors.json` / `status.json`：

- Wasmtime crate `44.0.0`；async off；fuel on；depth=1。
- shared golden：16/16 cases、20/20 runs 通过。
- 最大 fuel：131,088,513 / 1,000,000,000。
- 最大 limiter-allowed memory：4,980,736 B；table 7 / 1,024。
- M5 = PASS；但独立 M4 同实例诊断 = NO_GO，见 §10。

T4 没有重跑这些 Wasmtime suite。

---

## 7. 两轮 clean build / M6

| 阶段 | round-1 SHA-256 | round-2 SHA-256 | bytes 比较 |
|---|---|---|---|
| core | `a7d9e3651d3ba558d1432f01843f950855a1dcb1d05d81591b7e7ed793ffac3a` | 同左 | identical |
| embedded | `b1e48e6df64c0bfde4cff471b6ff50e5cc2b7430eff4919f0b4340f9c8ad8eb0` | 同左 | identical |
| component（未加 declaration） | `13034ca252eac2dce222ad84dd1ec13a695abda47a1fbde85dfba353ab5deba5` | 同左 | identical |
| declared component / `artifact_digest` | `b82ee43d88e8c6d96f3903fdc1e995e719139af53875116228c37f5402e6d29c` | 同左 | identical |

两轮尺寸也完全一致：9,816 / 10,004 / 10,086 / 10,343 B。最终 undeclared component 与 T2 历史 digest 相同。

`runs/t4` 中更早出现的 preliminary `core.wasm` / `embedded.wasm` / `component.wasm` 完整保留；它们的 commands.log 显示两轮共用 `toolchain/moon-home`，所以不作为 M6 证据。正式 M6 只使用新的 `*.clean.wasm` 和 `moon-home-final`。

---

## 8. 真实 G5 路径 / M7

环境：独立 disposable PostgreSQL 18.4 scratch cluster；G5 steps `[1,2,3,4,5,7,8,9,10,11,12,13,14,15,16]`；未连接共享/真实数据库。

| 阶段 | 结果与身份 |
|---|---|
| expected contract | committed；surface pin 匹配 |
| admission | `disposition=committed`；admission ID `b6957011-c2b0-525b-9d20-7cb7595b1002`；artifact digest `b82ee43d…6d29c` |
| approval | `disposition=committed`；approval ID `25fcf9fe-5675-5f93-98e2-3e06b61fc580`；grant_seq=1 |
| logical artifact | `e297247a-3b0e-514e-ad7f-98564d003d40`；language=`moonbit`；builder=`builder.moonbit-h5.v1` |
| build | build ID `3f996fff-5ec1-575d-a4d8-0ca36d6b0ae6`；engine `36389dc8…f602`；compiler options `2cef3cf6…92f` |
| attestation | `dbdad63e-ca0c-5df1-84db-4edcc830e961`；关联同一 build/approval/cwasm |
| CAS | component digest `b82ee43d…6d29c`；cwasm digest `938a1974…d8`；文件内容 digest 均匹配 |
| `execute_step(bytea)` | `preflight-step-v1` 返回 `preflight-step-v1:g6`；step ID `501501c9-46f2-430c-a457-dec213183113` |
| receipt | outcome=ok；approval/build/attestation/ABI/input/output commitment 全匹配；fuel=17,221 / 1,000,000,000 |
| 总量 | 26 step receipts；approval=1；`v29_cordis.requests` 0 → 0 |
| cleanup | destroyed=true；pg_ctl=0；postmaster pid absent；root/socket removed |

### 8.1 G5 正例

| Case | Input B | Output B | Outcome | Fuel | Receipt |
|---|---:|---:|---|---:|---|
| empty | 0 | 3 | ok | 13,480 | ok |
| v29 | 3 | 6 | ok | 15,712 | ok |
| preflight-step-v1 | 17 | 20 | ok | 17,221 | ok |
| binary-256 | 256 | 259 | ok | 47,513 | ok |
| max-envelope-input | 1,048,309 | 1,048,312 | ok | 131,055,474 | ok |

shared E golden 共 16 cases / 20 executions：19 次 public execution 输出与 `input || b":g6"` 完全一致；1 次为已知的 1 MiB CBOR envelope 阻挡，无 receipt。`all_match=true`、`repeat_consistent=true`。

### 8.2 G5 限额负例

| Case | Public 结果 | Native 诊断 | Receipt |
|---|---|---|---|
| over-envelope-input（1,048,310 B） | `executor_unwired` | `malformed_envelope`, entered=0 | 无 |
| input-budget-4（输入 8 B） | `executor_unwired` | `input_too_large`, entered=0 | 无 |
| depth-2 | `executor_unwired` | `depth_exceeded`, entered=0 | 无 |
| output-budget-3（输入 4 B） | denied / `output_too_large` | — | denied |
| fuel-1 | trap / `fuel_exhausted`, entered=0 | — | trap |

MoonBit 的 `fuel=1` 在实例化阶段耗尽，所以 public `entered=0`；Rust 为 `entered=1`。outcome、reason_code、fuel receipt 和限额执行语义一致，但本报告不把这个 entered 差异写成“完全相同”。

---

## 9. 四个必需负例与 M8 对齐

负例使用 C17/Rust 相同的 G6-P0-E corpus artifact，验证共同 G5 admission/resolver 政策；MoonBit 正例则使用本报告 digest 的 component。ABI driver 退出 0 表示“观察到预期拒绝”，不是负例被接受。

| 负例 | Corpus ID / 实测表面 | Python admission | Resolver | 真实 SQL admission | 结果 |
|---|---|---|---|---|---|
| 超尺寸 65,537 B | `NEG-RESOURCE-COMPONENT-BYTES-01` | `binary_size_limit` | `input_too_large` | `binary_size_limit` | **PASS** |
| 错误 declaration schema | `NEG-DECL-SCHEMA-MISMATCH-01` | `schema_mismatch` | `schema_mismatch` | `schema_mismatch` | **PASS** |
| 错误 world / identity | `NEG-IDENTITY-WORLD-01` | `invalid_component_identity` | `binding_conflict` | `invalid_component_identity` | **PASS** |
| 非零 import | `NEG-IMPORT-HOST-01`；实际 WIT 含 `import host: func(x: u32) -> u32` | `imports_mismatch` | `core_host_import_forbidden` | `imports_mismatch` | **PASS** |

这些 SQL 响应是带 `reason_code` / `rejection_id` 的拒绝记录，无 `admission_id`，未进入执行。附加 `component wit` 两个表面检查均退出 0；wrong-world case 由 declaration/expected binding 冲突拒绝，不能只看归一化后的 root WIT 文本。

完整 ABI 结果：

- component-input：43 negative cases + 2 controls，**45/45** Python admission、45/45 resolver、45/45 SQL admission 全匹配；
- runtime execution-request：**11/11 backfill_ok**，其中 10/11 reason 精确匹配；`NEG-RETURN-AREA-POINTER-01` 与 Rust 一样保留 G5 `memory_exceeded` vs E `trap` 的分类说明；
- ABI run receipts=8；requests 0 → 0；cleanup 全通过。

### 9.1 `preflight-step-v1` 跨语言 byte parity

| 实现 / 路径 | Input SHA-256 | Output SHA-256 | Outcome |
|---|---|---|---|
| C17 / G5 | `3cd63d077ad58220faaa4e3fdea45510f5108691d79dacb8d66e981c9bacac2a` | `c54681e93c2266129aca74bb6e196dbb81241915f9399058e2f7deb2de492ad9` | ok |
| Rust / G5 | 同上 | 同上 | ok |
| MoonBit / Wasmtime 44 T3 | 同上 | 同上 | ok |
| MoonBit / G5 T4 | 同上 | 同上 | ok |

输入 17 B，输出 20 B，输出文本 `preflight-step-v1:g6`。fuel 和耗时属于实现相关观测，不作为 byte parity 的替代。

---

## 10. 失败项、限制与不能外推的结论

### 10.1 决定性失败：M4 同实例安全

`runs/t3/status.json` 明确记录：

- `m4.overall_status = NO_GO`、`direct_dynamic_status = M4_NO_GO`；
- `diagnostics_no_unexpected_failure = false`；
- same-instance sequence 计划 20 次，仅完成 8 次，`all_scheduled_pass=false`、`unexpected_failure=true`；
- 大输入同实例 repeat：第一次成功，第二次 `trap:MemoryOutOfBounds`；内存从 4,980,736 增至 9,961,472 B，仍低于 16,777,216 B ceiling；
- `limiter_denied_seen=false`、`resource_ceiling_stop=false`，因此这不是限额器按设计拒绝；
- `cabi_post_step_present=false`，现象与缺少 post-return reclamation 相符，但本 T4 不修改 guest、不声称已完成根因修复。

G5 public 调用的 fresh-instance 成功不能证明同实例复用安全，也不能清除 M4 失败。这是本报告 NO-GO / 移除建议的直接原因。

### 10.2 与 C17/Rust 共有的边界（不是 MoonBit 独有失败）

1. G5 CBOR envelope 总长限制 1 MiB：最大可交付 input 1,048,309 B；E golden 的 1,048,573-B case 被 `malformed_envelope` 阻挡，无 receipt。
2. public `execute_step` 将 trust-chain refusal 掩码为 `executor_unwired`；精确原因由 native diagnostic 记录。
3. build/attestation 仍没有独立 public producer SQL API；本 preflight 沿用 Rust direct-SQL harness，不等于生产 build pipeline 已落地。
4. `NEG-RETURN-AREA-POINTER-01` 的 G5 trap 分类差异与 Rust preflight 相同。
5. `fuel=1` 的 entered 差异如上；未隐藏。

### 10.3 Runner 适配与派生证据修正

所有失败 attempt 的日志均保留，未覆盖 raw evidence：

| Driver | Exit | 精确失败点 | 处置 |
|---|---:|---|---|
| `t4-driver` | 1 | `runs/t4` 已有 preliminary shared-home rounds，防覆盖 | 保留旧文件，正式产物改用 `*.clean.wasm` |
| `t4-independent-driver` | 1 | primary pinned resolver 缺失 | 使用 Rust run 中 digest 已验证的 retained 副本 |
| `t4-resume-driver` | 1 | 适配代码 `core_copy` 定义顺序导致 `UnboundLocalError` | 修正顺序，新 resume 日志 |
| `t4-build-driver` | 1 | 前次部分 `moon-home/` 已存在，防覆盖 | 使用全新 home，不覆盖部分目录 |
| `t4-clean-driver` | 1 | 防覆盖检查误把刚复制的 home 当预存冲突 | 将 home 预存检查移到 copy 前 |
| **`t4-final-driver`** | **0** | 无 | 120/120 |
| **`t4-abi-driver`** | **0** | 无 | 18/18 |

派生收集器第一版把 argv list 的成员判断写错，产生 M1 false negative。原始两轮命令均包含 `(deny network*)` 且 build/copy 退出 0。为避免覆盖派生证据，保留 `repro.json` / `final-summary.json`，新增 `collection-correction.json`、`repro-v2.json`、`final-summary-v2.json`；权威结果为 M1 PASS、仅 M4 FAIL。这是收集器修正，不是修改构建结果。

---

## 11. G5H 建议

**建议移除 MoonBit，不进入/不保留 G5H。**

理由不是工具链、component ABI、digest、G5 或共享负例失败；这些均已有正面证据。阻塞点是 H5 明确要求的 M4 动态安全：同实例非预期 OOB 在未达到限额时发生。按计划的“任一 M2–M7 失败即 NO-GO”规则，不能给出 GO，也不能用 INCONCLUSIVE 掩盖。

本报告没有修改生产语言集或计划文档；移除动作应由后续被授权的生产变更执行。本任务不创建 signoff。

---

## 12. 证据索引

| 文件 | 内容 |
|---|---|
| `runs/t4/summary.json` | 最终 build/G5 runner 全部 120 checks、argv、环境、G5 responses |
| `runs/t4/final-summary-v2.json` | **权威 M1–M8 / NO-GO 汇总** |
| `runs/t4/repro-v2.json` | 两轮独立 home、clean target、四阶段 digest/bytes 比较 |
| `runs/t4/declaration.json` | 精确 236-B canonical declaration |
| `runs/t4/declaration-evidence.json` | declaration / raw declared component / artifact_digest 绑定 |
| `runs/t4/g5.json` | admission、approval、build/attestation、CAS、execute、receipt、cleanup |
| `runs/t4/limits.json` | 静态/fresh-call 通过与 M4 同实例失败 |
| `runs/t4/cross.json` | C17/Rust/T3/T4 parity、限额对比、四个必需负例 |
| `runs/t4/command-summary.json` | 最终命令、退出码、所有 driver attempts |
| `runs/t4/t2-limits-superseded.json` | T2 过时记录标注，原文件未改 |
| `runs/t4/collection-correction.json` | 派生收集器 M1 修正前后 digest |
| `runs/t4-abi/summary.json` | 45/45 component negatives、11/11 runtime backfill、cleanup |
| `runs/t4/negative-inspection/` | wrong-world / nonzero-import 的实际 component WIT 与退出码 |
| `runs/t3/attempt-0-custom-vectors.json` | 初版 Wasmtime 44 11/11 基线 |
| `runs/t3/{vectors,limits,status}.json` | 后续完整 T3 M5 证据与 M4 同实例失败 |
| `docs/reviews/v29-g6-preflight-c17-report.md` | C17 参考 |
| `docs/reviews/v29-g6-preflight-rust-report.md` | Rust runner/schema/G5 参考 |

以上 `runs/...` 未特别注明时均相对于 `v29/.scratch/h5-moonbit/`。