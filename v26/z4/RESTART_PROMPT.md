# v26-Z4 restart prompt — paused before WI2

日期：2026-12-04  
状态：**PAUSED — WI1 设计候选在盘上；未验收；未实现 harness；未运行任何 Z4 实验**

## 1. 当前暂停状态（事实）

已存在文件：

| file | SHA-256 at pause |
|---|---|
| `v26/z4/README.md` | `d8a991fcf2d2cd7dfc651f2866a3b848e9d7ad05bd107ae84a5547188ac06c2b` |
| `v26/z4/_wi1_generate.py` | `3211bda2a97badd0eb28f0cb74b5bdab3a4ada2e5b284ebcebb4e56ec5290e82` |
| `v26/z4/case-registry.json` | `eac1d1ab2e02f6bb415b93950978ee509d81e966a98225aaa456f6d4c7ad0881` |
| `v26/z4/experiment-design.md` | `9496d7e41ed6a5c203ac6d444cef153612ea5edbb9badf572d2bd684ea5401a3` |
| `v26/z4/source-provenance.json` | `1c21df00766a378c1ec6cf7cfb9b8bf1b7335bace00095419d4901b80d5f7753` |

暂停时机械校验结果：

- `case-registry.json` / `source-provenance.json` 都是有效 JSON；
- `_wi1_generate.py` 是有效 Python 语法；
- registry 有 38 个 case、无重复 ID；
- 每个 case 都有 `scratch_cluster` / `backend_shape` / `engine_store_instance_shape` / `wasmtime_config` / `expected_result` / `observation_window` / `residue_checks` / `allowed_observations` / `forbidden_observations` / `state`；
- 所有 38 格仍为 `not-executed/missing`；因此 M1/M2 gate 目前按定义是 red/incomplete，不是 fail/pass；
- 必测格 L2/L4/L6/L8/L9 均未执行；
- 没有 `v26/z4/evidence/` 内容；
- 没有复制 Z3 skeleton，没有 cargo build，没有 scratch cluster probe；
- 没有任何 Z4 实验被执行；
- 所有子代理已 terminal/cancelled，没有后台任务在跑；
- 未暂存、未提交、未 push。

WI1 子代理在被取消前正在进行最后一轮一致性修正。盘上的五个文件mtime一致且机械校验通过，但因为没有最终完成报告，重启时必须先把 WI1 当作“设计候选”复核，不得直接当作协调者已验收设计。

## 2. 暂停时 registry 已登记的 open coordinator decisions

这些不是可选遗漏；重启后必须先处理或显式转交协调者：

1. `Z4-DECISION-EXIT-OBSERVATION-CHANNEL` — 需要 probe-only backend process-exit observation channel；ticker 不得调用 PG API，否则 L4/L9 无法 pass。
2. `Z4-ARTIFACT-FINITE-SPIN-FROZEN` — finite-work 与 spin component artifacts 尚不存在；WI2 必须在执行前冻结并增补 digest。
3. `Z4-DECISION-POLICY-BREADTH` — 当前设计 conservative `macos_use_mach_ports=false, signals_based_traps=false` 跑完整 L1–L9，另外 bool 组合只有 fixed-policy controls；是否足够需协调者确认。
4. `Z4-DECISION-S1-HOST-THREADS` — S1 host-side multi-store probe 是否允许在 PostgreSQL backend 内 spawn probe-only worker threads 需要协调者确认；该形态不是生产模型。

## 3. 已获得的跨探针技术事实（重启时不必重新满量调查，但必须复核引用）

- wasmtime crate 44：`Engine::increment_epoch()` 是 Engine-wide 全局计数；`Store::set_epoch_deadline` 与 `epoch_deadline_callback` 是 Store-local。没有 per-Store/per-Instance 选择性 increment API。自然模型是共享 Engine、每个独立可取消执行上下文一个 Store；不是多个独立取消域共享一个 Store。Z3 只证实单 Store API/trap classification，未实证并发多 Store 隔离。
- PostgreSQL 18 headers/pgrx pg18 bindings 暴露 `before_shmem_exit` / `cancel_before_shmem_exit` / `on_proc_exit`。`ereport(FATAL)` 不被 PG_TRY 捕获，直接进 `proc_exit()`。backend exit hook 只能在 backend main thread 做 join/cleanup；ticker thread 自身不得调用 PG API。
- Z3 `ScratchPostgres` 可复制 locked PostgreSQL 18.4 install、Unix socket only、initdb/start/stop、安装 extension files/shared library。`run_checks.py` 有 copied-libpq SQLSTATE observation、residue/log capture 模式，但全局 evidence 路径与 cargo cwd 固定，并发执行会互相覆盖，Z4 必须改造为 per-case/per-run paths。
- Z3 component ABI 是 world-level `probe: func(input: list<u8>) -> list<u8>`；host-import component 额外 import `trigger-error: func()`。没有 wit-bindgen CLI、没有 Rust wasm32 target；新增 spin/finite-work 最现实路径是手写 WAT + `wasm-tools component embed/new`，并冻结 digest。
- Z3 的 direct-SQL cancel、raw siglongjmp no-crash、panic-abort signal 6、mixed conservative/default signal 4/connection-loss 证据边界已写入 README/design；不得重新解释成安全证明。

## 4. Z3 前置验证的 operational trap

用户要求的两个 Z3 gate：

```bash
uv run --frozen python v26/z3/verify_scaffold.py
uv run --frozen python v26/z3/pgrx/run_checks.py
```

在本次会话均 exit 0 且末行 `RESULT PASS`。但它们会重写 tracked Z3 evidence（时间戳、临时路径、日志、hash 摘要）。本次已在运行前确认 Z3 clean，运行后将再生输出备份到 `prompt-exports/z3-verification-rerun-backup-2026-12-04/` 并恢复 tracked Z3 evidence 到 `HEAD`；暂停时 `git status --short -- v26/z3` 为 clean。

未来若需要重新跑前置验证：必须先确认 `v26/z3` clean；若已有任何未提交变化，立即停止并报告，不得覆盖。跑完后同样只能恢复“本次验证确定产生的”漂移；不得用 checkout/restore 覆盖用户已有改动。

## 5. 可复制的重启提示词

```text
在 /Users/wxl/Projects/pg-agent 继续执行 docs/plans/v26-z4-epoch-interrupt-spike-plan-2026-12-03.md，且只执行 Z4。这是从暂停点恢复，不是重新开始。

先读：
1. AGENTS.md；
2. v26/z4/RESTART_PROMPT.md；
3. v26/z4/README.md；
4. v26/z4/experiment-design.md；
5. v26/z4/case-registry.json；
6. v26/z4/source-provenance.json；
7. docs/plans/v26-z4-epoch-interrupt-spike-plan-2026-12-03.md；
8. v26/z3/z4-handoff.md 与 v26/z3/pgrx/README.md 的负证据部分；
9. v26/toolchain-lock.toml 中 postgresql、rust、pgrx、wasmtime、python_uv 的实际记录。

当前暂停事实：
- v26/z4/ 只有 WI1 预注册设计候选：README、experiment-design、case-registry、source-provenance、生成器；
- 38 个 case 全部 not-executed/missing；L2/L4/L6/L8/L9 都未执行；
- 没有 harness 实现，没有复制 Z3 skeleton，没有 component 新增，没有 cargo build，没有 scratch experiment，没有 evidence；
- WI1 子代理取消前机械校验通过，但没有最终完成报告，所以必须先复核设计候选，尤其 open coordinator decisions，不得盲目实施；
- 未暂存、未提交、未 push。

开工纪律：
- 不提交、不 push、不暂存；
- 不修改 Z0/Z1a/Z1b/Z2/Z3/Z5 合同、roadmap、上游设计稿、pyproject.toml、uv.lock；
- 不修改 Z3 输入证据；如需改编 skeleton，复制到 v26/z4/ 并按 source-provenance.json 记录来源 digest 与修改原因；
- 不写生产 pgagent_wasm 代码；Z4 是 spike，产出裁决+证据；
- Python gate 用 uv run --frozen；
- 使用 v26/toolchain-lock.toml 的 PostgreSQL 18.4、Rust 1.96.0、pgrx 0.19.1、wasmtime crate 44.0.0 / C API 51.0.0 事实，不用 PATH 猜版本；
- destructive/FATAL/crash 只在一次性 scratch PG 实例中运行。

首先做 WI1 复核而不是直接写代码：
1. 校验 restart prompt 中五个文件的 SHA-256 是否仍匹配；若不匹配，先审 diff，不得假设哪个版本正确。
2. 机械校验 case-registry/source-provenance JSON、case 必填字段、状态词、L2/L4/L6/L8/L9 mandatory 规则。
3. 审查并解决/上报四个 open coordinator decisions：backend-exit observation channel、finite/spin artifacts、policy breadth、S1 host threads。
4. 确认实验设计仍满足“先写实验设计再实跑”：每 case 有 scratch/backend 形态、engine/store/instance 形态、实际 bool 值、预期结果、观测窗口、residue 检查、允许/禁止观察。
5. 只有在 WI1 复核通过后才进入 WI2 harness implementation。

随后按 WI2→WI3→WI4→WI5 顺序继续：
- WI2：复制/改编 Z3 skeleton 到 v26/z4/，实现 backend-local persistent engine/store/instance probes、epoch ticker lifecycle、trap-policy controls、cancel interaction、多 Store isolation、P3 fuel/wall-clock calibration。构建只能离线， evidence 路径必须 per-run/per-case，不得沿用 Z3 固定全局路径造成并发覆盖。
- WI3：执行 P1 L1–L9，必测 L2/L4/L6/L8/L9 必须实跑有结论。崩溃、死锁、signal、connection loss 是有效 fail 证据，不得粉饰。
- WI4：执行 P2 S1–S3 与 P3 标定。S1 必须区分 v26 支持嵌套形态/host 外多 Store 探针/未来重入情形的证据效力；S2 必须按预写期望与观测窗口对照；S3 不得把“没崩”当线程安全证明。
- WI5：写 v26/designs/epoch-interrupt-decision-v1.md、docs/reviews/v26-z4-epoch-interrupt-spike-conformance-matrix-2026-12-04.md、docs/reviews/v26-z4-epoch-interrupt-spike-deviation-ledger-2026-12-04.md，更新 v26/z4/README.md 的命令、退出码、矩阵统计与证据位置。不得直接修改 Z1b 合同；wall_clock_deadline 合同影响评估只写入 Z4 裁决文档。

状态词必须使用保守机读口径并保留措辞张力登记：
- pass：实际执行且符合预写期望；
- fail：实际执行且偏离期望或出现崩溃/死锁/错误分类失败；
- not-applicable：有证据说明该格不适用；
- not-executed/missing：未执行或证据不足；必测格出现即 gate red。

最终返回：文件清单、实跑命令与退出码、L1–L9/S1–S3 矩阵统计和原文位置、P3 方法、三候选裁决与理由、Z1b wall_clock_deadline 合同影响评估、是否触发停止条件、需要协调者复核的风险点。若选择 epoch，给出 ticker owner/创建销毁/join/异常回收/PG API 禁区/process-wide trap policy/backend-local engine 生命周期义务；若不用 epoch，给出降级语义原话、外部 executor 触发条件、owner 裁决请求。
```

## 6. 暂停时的协调注意事项

- 不要把无关 untracked 文档卷入 Z4：`docs/analysis/v26-native-long-running-agent-oracle-brief-2026-11-17.md`、`docs/investigations/gnomon-pgembed-evaluation-2026-11-15.md`、`docs/investigations/gnomon-skeleton-coding-2026-11-15.md`、`docs/investigations/selfgraph-vs-pg-agent-memory-graph-2026-11-15.md`。
- `prompt-exports/z4-orchestration-plan-2026-12-04.md` 是本轮协调清单；`prompt-exports/z3-verification-rerun-backup-2026-12-04/` 是 Z3 前置验证再生证据备份。两者在 gitignored 区域，不是 Z4 交付物。
- 若未来 git 状态与本文件描述不一致，先停下来审计，不要直接继续实验。
