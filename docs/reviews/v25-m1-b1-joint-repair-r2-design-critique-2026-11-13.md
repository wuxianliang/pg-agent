# v25 M1 B1 joint repair r2 — independent design critique

2026-11-13。**结论：REVISE THEN RUN；当前 r2 不宜逐字实施。B1 UNVERIFIED / M1 INCOMPLETE。** 本批评只针对 `docs/plans/v25-m1-b1-joint-repair-r2-2026-11-13.md` 的可执行性与源码符合性，不实施修复、不修改计划、不给出运行 PASS。

## 0. 核对范围与证据边界

已核对绑定 `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，物理 root 为 `rp-worktree-v25-m0-baseline-68610da6-7baf963d`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。源码 aggregate 沿用 root 已核对的 744 / `9803e7bf359ca1e09b9481788e6703a67c5490248b17d5e18fe4bf49304798a3`；本批评没有重算 744 aggregate。

已完整读取 325 行 r2、诊断结果、current744 runtime02 结果及 depth-context 报告。已完整读取指定 Oracle 导出 438 行，并核到 `End of Oracle group: 2 lanes above.`：GPT lane completed，Opus lane failed 且无实质答案。导出实测为 27261 bytes / SHA256 `13c54f56143770ff3d2f4053730b5c459da1c213d02cadc4d49fd4cf747de2fe`。没有新增 Oracle 或把失败 lane 当成支持/反对票。

两个 A4 原件均实际存在、逐字节相同，均为 106670 bytes / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58`：

- `prompt-exports/v25-m1-a4-install-source-count-repair-20261111-01/candidate-final/objects/v25/harness/m1_a4_contracts.py`；
- `prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/a4-release-01/source-691/v25/harness/m1_a4_contracts.py`。

当前文件为 107084 / `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86`。只读 diff 确认相对 pinned 原件只有 r2 所述三个 hunk：`source_controls` 签名及转发、`copy_order_controls` 签名和 source 选择、`MutatedCopy.validate_workspace` 分流。

本批评未运行 runtime、测试、PG、provider、归档或 Git 写操作。下列“通过条件”是修订后应执行的验收，不是已执行结果。

## 1. 总结裁决

r2 的 W1 恢复/rehome 方向、W2B 第二轮重建窄优化、EPERM 保守分类、真实 prior 后停点、两套 fresh FULL 和冻结预算均可保留。

当前有三个 P0 设计与执行阻断：

1. **首选内存修复没有直接处理已观察的 A2/A3 重叠窗口，handoff 反而增加多个大对象复制和反复整读窗口。** 应先用 B1-only prior glue 缩短第一轮 A2 `requests/coverage` 的存活，而不是先引入 case-phase handoff。
2. **worker-only 诊断 flag 没有真实 outer 启动路径。** 现稿明确不改 outer parser，因而无法通过现有生产 outer 请求诊断。
3. **cleanup 的身份保护没有接入历史失败所走的 direct-worker 路径，且 UNKNOWN/身份不符后的信号抑制和 probe 定位未闭合。** 现稿可能只增加日志，而原有风险行为仍执行。

另有若干 P1 的验收合同遗漏：W1 不能只凭 28-case copy adapter 宣称全部 source controls 等价；正式 284 与 compile-prefix 的计数表述需统一；诊断 AFTER/phase pins 和 FULL 的最终语义验收必须写成明确检查项。

## 2. P0 — 实施前必须修订

### P0-1：把第一轮 A2 生命周期作为首选内存修复；不要在首个候选中实施 handoff

#### 源码与证据事实

- 第一轮在原 `run_regressions` 中依次执行 `prepare_a2(store)`、`verify_a2_inputs(a2, request2, store)`，随后在原位执行 A3 `prepare(store)`，再运行 A2/A3 commands：`v25/harness/m1_a4_suite.py:1220-1242`。
- A2 `Cases` 同时持有 `requests`、`expected`、`coverage` 三个容器：`v25/harness/m1_a2_contracts.py:169-173`。`verify_a2_inputs` 完成时，A2 文件身份和 expected canonical 已核验并写出：`v25/tests/test_m1_a3_journal.py:29-36`。
- 原 A2 comparator 后面确实需要 `expected` 和 `requests`，但不读取 `coverage`：`v25/harness/m1_a2_contracts.py:570-588`。
- runtime02 在 A2 verification record 已物化、后续命令尚未执行时越过 2 GiB；独立诊断也观察了同一准备窗口。它**不能证明 standalone A2 prepare alone 超阈值**，因为下一步会在 A2 Cases 仍存活时准备 A3。r2 对这一因果边界写得正确。
- W2B 只改第二次 `prepare()` 后的重建：`v25/harness/m1_b1_regression.py:27-31`。它不能降低上述第一轮窗口。
- 原 uncached evaluator 还会整读 expected/requests，并再次整读两份 request 文件：`v25/harness/m1_b1_resolutions.py:86-100`。任何首轮优化都不能替代该窗口的真实测量。

#### handoff 不是无成本的等价落盘

r2 已承认 `write/bind_input/assert_stable` 成本，但仍把它列为第一实现。实际成本比“扫描 + canonical”更具体：

- `EvidenceStore.write` 先递归扫描原对象，再生成完整 canonical bytes；`private_file_excl` 又扫描完整 raw：`v25/harness/common.py:113-144`、`:185-220`。raw JSON 以 `{`/`[` 开头时，secret scanner 还会 `json.loads(raw)` 形成一个完整解码对象，不能只按一次序列化估算。
- 每份 payload 的 strict-json roundtrip 会再持有重载对象。若四份原对象直到词法返回才释放，写入期间的驻留可能明显高于原路径；必须逐份释放原对象才有削减机会。
- `bind_input` 对每个文件 `read_bytes()`；`assert_stable` 对全部 `extra_inputs` 再逐个 `read_bytes()`：`v25/harness/m1_a3_build.py:49-67`。这些文件在后续每次稳定性检查中重复进入，不是一次性成本。
- `_base_files` 会把全部 `extra_inputs` 纳入后续 capture：`v25/harness/m1_b1_phase_facts.py:376-424`、`:656-719`。因此 handoff 会扩大 A2/A3/A4 readset 与稳定性检查域。
- `bind_assertions` 以 `**proof` 浅复制 proof，receipts 与 case/native proofs 可共享嵌套的 `result_files/commands`：`v25/harness/m1_b1_suite.py:158-169`。JSON 分别重载会丢失这些共享关系，late-catalog 四对象同时重载后可能比原路径占用更多内存。W3A 在 A4 前停止，完全覆盖不到这个 late reload/assessment 窗口。

所以，“已落盘”不能推出 RSS 下降；W3A 通过也不能证明 handoff 的 late-held memory 合格。引入一个新私有格式和五条额外 readset 输入去赌这一点，不是当前最窄修复。

#### 最小替代修订：B1-only prior glue

将 W2A 的首实现替换为一个 B1 专用 prior helper，由 `run_prior` 以与原 `run_regressions` 相同的一层调用深度调用。它显式复用原生成器、验证器、comparator 和全部 controls，且只在下列位置改变对象生命周期：

1. 调原 `prepare_a2` 和原 `verify_a2_inputs`，保持原语句顺序。
2. **在 A3 `prepare(store)` 之前**释放 `a2.requests` 与 `a2.coverage`；保留 comparator 仍需要的 `a2.expected`。`coverage` 不再恢复。
3. 在原位置执行 A3 `prepare`、原 input binding、原 A2→A3 command 顺序和 response binding，不改变 argv、环境或 command labels。
4. 在原 `compare_a2` 之前，从已经绑定并持续做稳定性检查的 `request2` 逐行解析，恢复与原形状相同的 `list[dict]` 到 `a2.requests`。不要用一次 `read_bytes().splitlines()` 新增 116 MiB 级别的整体副本。
5. 调原 `compare_a2`，保留 mismatch 文件、response identity、全部 A3 comparator/review/lock/mutation controls 和固定 A2/A3 身份。成功 compare 后再释放 A2 三容器。
6. 保持 helper 调用帧深度不变；不得 split 成改变生成/比较调用深度的多层 helper，不得替换模块 globals、monkeypatch `run_regressions`、修改 evaluator 或编辑冻结的 A4 suite/common/A2/test A3。

这是直接针对已观察重叠窗口的窄改动：A3 准备时不再同时持有 A2 request/coverage 对象，而原 command 顺序与 comparator 输入不变。它是否足以低于 2 GiB 仍只能由 W3A 判定，不能预先承诺。

形式资格上，`execute_prior` 固定调用并按当前源码 pin `run_prior`，并未 pin 内部必须调用字面 `m1_a4_suite.run_regressions`：`v25/harness/m1_b1_phase_facts.py:1010-1027`。因此源码支持把这视为 B1-local adapter 修复，而不是篡改冻结 A4。报告和证据必须如实命名为 **B1 prior glue**，不得声称字面原 `run_regressions` 被执行。若另行把“必须调用字面原 `run_regressions`”定义为不可变合同，则当前没有已证明的兼容修复，应停下请求明确的冻结合同决定，而不是暗中换实现。

W2B 的第二轮块比较和 compare 后释放可继续保留；它与前述第一轮 glue 是两个不同窗口。

**首候选不要再做 case-phase handoff。** 若 glue 后的真实前缀仍失败，按 `B1-FROZEN689-A2-MEMORY` 停止，不自动叠加 handoff 试运气。若以后单独选择 handoff，必须先证明严格 JSON 形状、逐份释放、精确五个 `extra_inputs` 的顺序/唯一性，以及 late reload 的资源收益；它应是新的明确候选，不是本轮回退默认项。

#### 必增控制与验收

- 静态/小载荷控制证明释放点在 A3 `prepare` 前、恢复点在原 A2 compare 前；A3 prepare 和 A2→A3 command 顺序不变。
- 原 A2 unknown/duplicate/missing/negative controls、固定 request/case-set/expected/response 身份全部不变。
- 验证恢复只读原 `request2`，没有新增 candidate、额外输入或信任历史结果。
- W3A 分别核到 A2 verification 后/A3 prepare、A2/A3 commands、第二次重建、原 evaluator、capture/readset 的原 Guardian samples；任一原采样窗口超限仍失败。

### P0-2：诊断 flag 必须经真实 outer 转发；现稿 S2 使 W3A 无法启动

`worker_entry_argv` 只构造参数：`v25/harness/m1_b1_outer.py:433-449`。真实 outer `main` 解析自己的参数后调用它，但当前没有诊断参数：`v25/harness/m1_b1_outer.py:858-905`。worker parser 的存在不会 magically 让 flag 穿过 outer。让 joint controller 自己拼 worker argv 或直接构造 builder/session，又会绕开要求审计的真实 outer 启动链。

**最小修订：** outer parser 也接受一个默认 false 的 `--diagnostic-stop-after-prior`，但 outer 只转发、不自己执行停止语义；它仍是 **worker-only behavior**。`worker_entry_argv(..., diagnostic_stop_after_prior=False)` 仅在 `mode='full'` 且为 true 时向 worker 追加该 flag，并拒绝非 full 使用。默认 false 的 argv 必须逐字保持现值，避免改变普通 FULL。

同时修订：

- `test_b1_contracts.py` 接收 flag，并仅向 `run_formal_candidate(..., diagnostic_stop_after_prior=...)` 传递；普通调用不变。
- `test_b1_full_entry.py` 的 F01/F02 和 recovery 的默认 argv 向量保持原样；新增 true 向量和 non-full 拒绝，而不是改写默认期望。
- 正控核到 full-entry `--` 后的参数顺序、`worker-intent.json` 的原 argv/actual argv、admission `argv_sha256` 和 worker 实际 parser。Guardian `launch/register_spawn` 将 argv 绑定进 admission：`v25/harness/m1_b1_outer.py:684-724`；不能只在 helper 单测里检查一个列表。
- guard/scanner 不得删除、重排或改写 flag。诊断 payload 仍是实际 `test_b1_contracts.py`，full closure/source pin 仍按当前 bytes 计算。
- 在 `run_prior_sealed` 和 `observe_boundary('prior-after-a4-before')` 后、A4 前写诊断记录并 `raise Unverified('b1_a2_memory_prefix_stop')`。此停点能覆盖原 A2/A3 evaluator、两次 capture 和 readset compare：`v25/harness/m1_b1_phase_facts.py:902-970`、`:1010-1027`。
- 审计必须同时要求 worker `result.json` 为 exit2/UNVERIFIED/专用 reason，outer `outer-result.json` 为 worker exit2/classified_exit2，launcher 最终 exit2；`pg_completed=false`、`fixture_launch_attempted=false`、outer `fixture_runtime=null`，且无 `b1-formal-candidate-evidence.json`。普通 FULL 不接受该 reason，诊断 exit2 永不当 PASS。

这属于默认行为不变的 plumbing 修正，不需要新增 approval gate；但不能继续保留“无需 outer parser 转发”的错误假设。

### P0-3：cleanup 必须把身份与安全行为接到 direct-worker 实际路径，而不只是加 sidecar

#### 当前草案未闭合的地方

1. 历史 EPERM 位于 `group_state -> finish_group -> Guardian.cleanup` 的 direct worker 路径。当前 `Guardian.cleanup` 调 `finish_group(process, ..., stopped=abort)` 时没有传 admitted identity：`v25/harness/m1_b1_outer.py:807-854`。r2 的“若调用方提供 identity”没有强制该调用方传入，因此最核心的路径可以保持原行为不变。
2. inner `owned_b1_command` 在 admission 时取得 `registered['process']`，但当前 cleanup 也不接收它。必须明确把这份 identity 传到 `CommandCleanup.finish/finish_group/stop_bounded`；非 admitted 小控制可以没有 identity，但 admitted production path 不得省略。
3. 当前 `stop_bounded` 在 `group_state` 返回 None 后仍继续 group signal：`v25/harness/m1_b1_process.py:123-181`。仅记录 errno 不改变这一行为。身份不符或无法确认目标时继续 TERM/KILL，可能扩大旧 PGID 风险，不是修复。
4. outer 当前 same-birth 失败只转成 error，后续 KILL 阶段仍可能再次尝试同组。r2 的“停止该组信号”必须实现为跨 TERM/KILL 的 per-group suppression set，而不是一次 `continue`。
5. sidecar 中每条记录都写 `operation='cleanup.group_exists'` 无法区分 pre-signal、grace poll、finish initial/final 或 outer poll。必须增加调用点 `probe`/`phase` 与序号，并在捕获异常时立即保存 `error.errno`，否则仍不能定位历史那种“先前 EPERM、最终 GONE”的具体 probe。
6. `finish_group` 自身没有 store。sidecar 应由 `owned_b1_command` 和 Guardian 的外层调用者写，不应给底层 probe 隐式加入 IO。现稿“finish_group/outer cleanup 写 sidecar”需要改成明确所有权。

#### 最小安全行为修订

- 对 direct worker、inner admitted leader 和其他 registered groups 都传 admitted identity；信号前核 `same_birth`。不符、复用或身份无法确认时，记录 reason/observation，**禁止该组后续 TERM/KILL**，保留 FAIL，继续其他组的有限清理。
- native `ProcessLookupError` 仍是唯一 GONE；EPERM 仍是 UNKNOWN 且 sticky error 永不清除。ps 空、leader reaped、后来的 GONE 都不能撤销历史 error。
- 每个 cleanup target 一旦取得 native GONE，不再对旧 PGID 发信号；可用 per-target terminal state 避免无意义的旧组重探。这个 short-circuit 是防复用的窄安全改动，**不得宣称它就是历史 EPERM 的根因**。
- leader 已不存在但 ps 显示成员时，只有在仍能建立预期 owned-group/member 身份时才发 group signal；否则 suppress + UNKNOWN/FAIL。不能仅凭相同整数 PGID 把新成员当成原组。
- sidecar 仅在 error/UNKNOWN/reuse/signal observation 路径写一份，干净路径不写。记录 operation、probe phase、sequence、PGID、monotonic_ns、error_class、即时 errno、leader_reaped、admitted/current birth 可用性及最多一份有界 ps 成员观察。不得改变 terminal/ledger 的两字段 error schema。
- sidecar 写失败保留原第一原因、强制 clean=false，并走原 evidence failure/poison；不得因 sidecar 成功而改写 terminal，也不得让它抢先覆盖原 terminal。inner/outer 的固定路径和写入时点要分别明确。

#### 廉价、不虚构 OS 机制的控制

现有 `InjectedEPERM` 只是在真实 cleanup 后向 list 追加错误：`v25/tests/test_b1_nested_owner_controls.py:45-51`，并没有驱动 `group_state` 的 native-probe 分支，不能证明上述修复。

增加显式、命名、仅控制用的 native-probe 序列 seam，覆盖：

- `EPERM -> ESRCH`：最终可观察 GONE，但 sticky error、`group_gone=false`、classified exit1 均保留；sidecar 指向实际失败 probe。
- native GONE 后旧 PGID 再次“出现/EPERM”：不得再向旧 PGID 发信号；不把该序列宣称为 macOS 根因复现。
- same PID/different birth：TERM 和 KILL 都被 suppress，`b1_guardian_group_reused` 不丢失。
- identity UNKNOWN、leader reaped + live member、空 ps、坏 ps：身份未确认时不得把 ps 缺席当 GONE，也不得盲目 signal。
- normal/TERM/KILL/leader-exit 的真实 finite groups 仍按原 terminal consumer 达到 reaped/GONE/errors[]；resource+cleanup 仍 exit1。

这些控制证明的是 B1 分支和信号行为。真实 EPERM 若仍在正确目标上出现，继续停 `B1-CLEANUP-EPERM`，不得只凭 sidecar 完整就宣布修复。

## 3. P1 — 必须补齐的合同与验收细节

### P1-1：W1 rehome 方向正确，但“28-case copy adapter 通过”不足以证明全部 source controls 保留

接受精确恢复原件、只迁三个 hunk、不改 `rebase_facts`/baseline/allowlist/normalizer、不替换旧模块 globals 的设计。`source_manifest_b1.json:24` 已有 `v25/**/*.py`，新模块无需重复 exact entry。

实施和验收还需明确：

- 新 `m1_b1_a4_source_controls.py` 显式 import 原件的 `ROOT/CORE/LOCAL_TESTS/case_plan` 及所有被调 controls；`source_controls` 的 SQL、Rust source secret scan、Python AST、claim/repair/int/bootstrap-retention/held/SQL witness/namespace/projection/install 顺序与返回 schema 不得重写或漏项。原扫描仍针对原 `m1_a4_*.py` 和原 `RUST_FILES`，不得悄悄扩大或缩小：`v25/harness/m1_a4_contracts.py:40-82`。
- fixture 必须按 kind 导入：A4 用恢复后的原 `copy_order_controls`，B1 用新模块的 `copy_order_controls/source_controls`；`FIXTURE_MODULES` 和 pin inputs 加新模块。当前 fixture 无条件从原 A4 import：`v25/tests/test_b1_a4_copy_adapter.py:115-140`，只改 import 名称而不分流会失败。
- CA28 AST forwarding 检查应指向新模块的 `source_controls`，同时核原 A4 不再有 `copy_source` 参数/转发，`run_a4` 仍显式传 `builder.a4_copy_source(before)`。当前检查读的是原 A4：`v25/tests/test_b1_a4_copy_adapter.py:251-263`。
- 除 28-case copy seam 外，增加 original-default 与 B1-explicit 的完整 `source_controls` 对照：逐字段/逐 reason 核全部输出；path 字段只允许合同规定的 store 绑定，不新增通用 normalizer。`copy-order-controls.json` 应保持既有精确 bytes/schema，七项控制和 28 IDs 不变。
- 对 `_FIXED[A4]` 中 source-control 产品和 `_TREES[A4]` 的实际成员做非 PG 审计，尤其保留 `copy-order-controls/symlink/workspace/extra.rs` 的固定 symlink 及目标；phase capture 对该 link 有特判：`v25/harness/m1_b1_phase_facts.py:31-51`、`:700-719`、`:870-882`。
- `require_acceptance_ready`、`audit_detector_controls`、`runner_controls` 继续从原 A4 导入。完整 A4 PGNUM/27/229 仍在 FULL 验证，W1 的非 PG 对照不得冒充 A4 完成。

这些是 W1 done 的必要条件；不满足则停 `B1-FROZEN689-A4-ADAPTER`，不进入 W2。

### P1-2：统一 284 与 23 compile-prefix 的计数；诊断要核实际 phase artifacts 和 AFTER

源码中的正式 284 **包含本批 23 个 compile-prefix commands**：`validate_compile_prefix` 要求当时 command labels 恰为 `_COMPILE_LABELS`，最终 `validate_complete_commands` 要求同一 `builder.commands` 总长 284，并再由 `_check_prefix` 核前 23 项：`v25/harness/m1_b1_phase_facts.py:506-564`。因此应写成“23 包含在正式 284 内，其余 261 为后续 commands”，不能形成 284+23 的 FULL 期望。历史诊断另跑的 fresh 23 是独立 prerequisite 证据，不得跨批拼入正式 284。A4 PGNUM/27/229 仍另行完整验证。

诊断停止时，A2 和 A3 seal 的实际文件名是：

- `b1-phase-facts/B1.REGRESSION.A2.json`、`B1.REGRESSION.A2-facts.json`、`B1.REGRESSION.A2-readset.jsonl`；
- `b1-phase-facts/B1.REGRESSION.A3.json`、`B1.REGRESSION.A3-facts.json`、`B1.REGRESSION.A3-readset.jsonl`；
- `b1-phase-facts/prior-begin.json` 与 `prior-end.json`。

仅写 `b1-phase-facts/prior*` 不会匹配 A2/A3 seals。诊断 auditor 要核这些精确 pins、A2/A3 `command_digests` 均覆盖本批 284 commands、原 capture 已执行 `_command_files` 的 actual=expected/cleanup/admission 检查，以及 `prior-after-a4-before` observation。不能用历史 266+18 或另一个 batch 的 23 补齐。

专用 `Unverified` 会绕过 worker 正常成功分支里的 `inputs.check()`、closure AFTER 和 `b1-inputs-after.json`：`v25/tests/test_b1_contracts.py:75-109`。诊断路径必须有自己的显式 AFTER 核验与记录（source/python/external/import closure/build stability），不能一边缺 AFTER 一边宣称“无 source/external drift”。它仍是诊断 batch 私有证据，不迁移到 FULL。

“2 GiB 全窗口”应准确表述为**原 Guardian/owner 的所有采样与分类均未超限，owned 含 live parent，inner 另有 2 GiB**；原机制是采样 RSS threshold，不是硬 allocation cap，不能宣称证明每个瞬时峰值。

### P1-3：把 FULL 的“语义验收”写成实际检查，而不是只复述计数

每套 FULL 的独立审计至少应明确核：

- worker exit0，`compiled=true`、`pg_completed=true`，status 为现有的 `FORMAL_CANDIDATE_EVIDENCE_NOT_ACCEPTANCE`；不得为了写 PASS 改现有 false 字段。
- `assess_complete` 的返回为 `B1_OBLIGATION_EVIDENCE_CHECKED`，607 obligations/6679 assertions 均经 `proof_validator`，`b1-unexecuted-proof-ids.json` 三类 gaps 均为空，六个 overlay resolutions 完整：`v25/harness/m1_b1_contracts.py:184-234`。
- `b1-formal-candidate-evidence.json` 绑定同一 candidate/result，保留 `b1_acceptance=false`、`business_pass=false`、`m1_complete=false`；两套完整证据由 root 独立验收后才决定 B1 release，文件自身不是 release：`v25/harness/m1_b1_suite.py:383-397`。
- A2/A3/A4 都完成原 producer→live return→evaluate→seal；late-catalog `typed_equal`、resolution 阶段的 consume、284 late validation 和 worker AFTER 均在本批完成。前缀只能证明 prior，不提供 A4、late-catalog、consume 或最终 assessment 的任何资格。
- A4 另行核 PGNUM 24672、27 detectors、229 responsibilities 及原 evaluator，而不是只看 `run_a4` 的局部 count。
- inner/nested/outer terminals、真实 streams、cleanup、sole PG runtime 的取得/移除/RETURNED 责任全部核准；outer `fixture_runtime` 终态与 fixture terminal 一致，不得只凭 worker exit0 宣称 PG 责任完成。
- 同一 source/spec/Python/external、同一批证据；FULL1 独立验收后才 FULL2，任何源修都形成新 aggregate 并重新做前缀和 FULL1。

### P1-4：解决 O14/O15 与 W2C 正文不一致；handoff 若保留还需封闭 extra-input 唯一性

r2 对 Oracle 的严格 ps parser/deadline（O14/O15）判为 accepted，但 W2C 步骤没有实现它们，bad-ps done condition 因此没有确定目标。首个窄修复不必改全部 RSS sampling；建议把 O14/O15 标为 deferred，只给 cleanup observation 使用一个严格、有界的解析 helper，保留 `sample()` 和 `Guardian.tick()` 的原资源语义。若仍决定 accepted，则必须把四处消费、deadline 和负控全部列回实施步骤，不能只留在裁决表。

若 root 不采纳“首候选移除 handoff”，除 P0-1 的资源证明外，还必须要求：同一 builder 只追加一次、按 matrix/case-proofs/native-proofs/receipts/manifest 的固定顺序追加恰好五个 `extra_inputs`；`batch_root` 等于 `builder.store.path.resolve()`；所有路径固定相对 store、非 symlink、O_EXCL；manifest/payload pins 与 candidate/source/batch 一致；消费前后核稳定。`candidate_key` 不含 `extra_inputs`：`v25/harness/m1_b1_suite.py:21-26`，所以不能靠 candidate_key 自动发现重复或替换的 handoff 输入。

## 4. 可原样保留的部分

- **冻结边界：** 恢复 pinned A4 原件，其他 689 不改；不改 `rebase_facts`、baseline、allowlist、normalizer、common/A2/test A3/A4 suite/evaluator。
- **W2B：** 第二轮仍独立 `prepare()` 和原 `compare`；1 MiB 块逐字节比较处理短读/尾部/EOF，compare 成功后清 requests/coverage，再写 expectations；固定 A2/A3 身份不变。
- **EPERM 分类：** True/False/None 语义不变，EPERM 永不升级为 GONE，errors 只增不减，后验 GONE 不清除历史失败。
- **不采用 always-on trace：** 128 事件分片、inner bind 和额外 manifest 会扩大失败面与内存/IO；error-path 单 sidecar 是更合适的上限，但必须按 P0-3 补足定位与安全行为。
- **真实前缀停点：** 在 `run_prior_sealed` 和 `prior-after-a4-before` 后、A4 前停止，覆盖原 evaluator/capture/readset；专用 Unverified exit2 永不授 PASS。
- **资源与执行约束：** owned/inner 各 2 GiB（owned 含 live parent）、command 240s、output 32 MiB、disk floors、Guardian/outer deadlines、offline 125 packages/7997 files、jobs1、sole PG owner 全部保留。
- **验收纪律：** 历史 266+18、独立比较、runtime02、诊断前缀和 partial seal 均不拼成同批 PASS；两套 fresh FULL 顺序执行，失败即停，源修形成新候选。

## 5. 建议的可执行顺序

1. 按 P1-1 修订并完成 W1 atomic rehome；先核 689 与全部非 PG source controls/fixture consumers。
2. 用 P0-1 的 B1-only prior glue 替换首候选 W2A handoff；保留 W2B。未证明 glue 足够时停止，不自动叠加新格式。
3. 按 P0-3 收窄 W2C：identity 透传、per-group signal suppression、native-GONE 后不重发、probe-labelled error-only sidecar；先跑小故障和真实 finite-group 控制。
4. 按 P0-2/P1-2 接通真实 outer→worker 诊断 flag，默认 FULL argv 不变；明确诊断 AFTER、精确 A2/A3 seals、284（含 23）与 UNVERIFIED 审计。
5. 在最终候选上重跑 W1/W2 controls，冻结新 aggregate；执行一次真实 fresh 前缀。任一资源、cleanup、证据或身份失败均不调度 FULL。
6. 前缀独立审计通过后，按 P1-3 做 FULL1 完整语义验收，再 fresh FULL2。两套都完整后才由 root 决定 B1 release；M1 仍不因此自动完成。

**最终建议：修订后可执行，当前草案不可直接执行。** 上述修订均是 B1-local 的常规修复与验收补全，不应新增例行 approval gate。只有坚持字面调用冻结 `run_regressions`、修改冻结 689/evaluator/allowlist/baseline/normalizer、改变预算/计数/范围或新增 Oracle 时，才需要用户另作明确决定。
