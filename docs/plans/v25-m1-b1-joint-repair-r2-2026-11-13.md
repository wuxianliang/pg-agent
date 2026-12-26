# v25 M1 B1 联合修复计划 r2

2026-11-13。**REVISED FOR IMPLEMENTATION；B1 UNVERIFIED / M1 INCOMPLETE。** 本版按独立 design critique 修订；用户已授权修订后的实施与测试。本轮修订仍只写计划：**不修改源码/测试，不跑 runtime/gate/PG/provider，不归档，不 Git 写，不新增 Oracle。**

## 0. 状态、授权与不可变输入

### 0.1 执行授权

已完成的序列：Oracle 固定两 lane 只重跑一次 → 联合诊断/r2 草案 → 独立 design critique → 本修订。下一步由 root 派 implementation pair 执行，不再重新做设计轮。

- **旧计划的 planning-only hold 已从执行范围移除。** 本 r2 是当前实施计划；独立 critique 后的常规 W1→W2→W3 实施、控制测试、测试夹具修正和 plumbing 修正，在本文授权范围内直接进行，**不再逐项请求用户批准，也不再为每个小修正新建 approval card**。
- 只有以下情况停下来问：改变冻结合同，改 baseline/allowlist/normalizer，改变资源上限/验收计数/范围，或需要新增 Oracle。
- 失败处理：停止受影响 run，保留原始证据，在原授权内做窄修复；不自动重试 FULL，不把 partial、历史或跨批结果拼成 PASS。**任何 PASS 必须来自同一候选、同一批次的完整证据。**
- 本修订没有执行任何源代码、测试、runtime、Git 或归档操作；没有重算 744 aggregate、CHECK284 或历史 formal qualification。

### 0.2 不可变输入与绑定

| 项 | 核对值 |
|---|---|
| 旧计划 `docs/plans/v25-m1-b1-joint-repair-2026-11-13.md` | 114 行；SHA256 `c59e8664c236b28a4159a58c3800b814b5f32087676d045dbf27e0be928be03d`；历史不可改 |
| Oracle 导出 `prompt-exports/oracle-plan-2026-11-13-092056-new-chat-2428bb-bcab.md` | 27261 bytes；SHA256 `13c54f56143770ff3d2f4053730b5c459da1c213d02cadc4d49fd4cf747de2fe`；不改 |
| Design critique `docs/reviews/v25-m1-b1-joint-repair-r2-design-critique-2026-11-13.md` | 204 行；SHA256 `9843a29e84d00ae57d56212bc82542c54738a8d9a79a320d9f03608fcb2e7246`；本版依据 |
| 诊断结果 `docs/reviews/v25-m1-all284-diagnostic-result-2026-11-13.md` | 仅历史诊断，不是验收 |
| Oracle 对账 `docs/reviews/v25-m1-all284-oracle-reconciliation-2026-11-13.md` | 仅历史 proposal 裁决，不是代码事实 |

Root 已核对的绑定保持不变，本修订未重核：worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，root `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`；staged index 为空；工作区既有 4 个 tracked docs modified / 1501 个 untracked paths 保留，不清理、不重置、不暂存。

744 源码 aggregate 沿用 root 已核对的 `9803e7bf359ca1e09b9481788e6703a67c5490248b17d5e18fe4bf49304798a3`。任何源修改形成新 aggregate；旧 aggregate、旧 FULL、旧诊断、旧 partial seal 不迁移。

## 1. 证据与诊断矩阵

只列两个已观察 runtime failure 和一个静态 latent 冻结冲突。284 的跨批 actual=expected 是支持性诊断，不是第三个 runtime failure，也不是验收。

| ID | 类别 | 已有证据（H/S/U） | 诊断与边界 |
|---|---|---|---|
| R1 | **已观察 runtime failure：prior 准备窗口内存超限** | H：runtime02 首轮 prior 准备窗口 owned `2215182336B`（worker `2179678208B`），超 2 GiB 阈值 `67698688B`；独立诊断准备 owned `2346778624B`；成功命令窗 `2006712320B`、比较窗 `1757347840B` | 超限是已证事实；具体对象贡献未测（无 heap/census/中断栈）。**不能写成“A2 prepare alone 必然超过 2 GiB”**：诊断中 A2 verification record 已完全物化，随后原 `run_regressions` 准备 A3 并保留 A2 Cases；没有 stack/heap 证明唯一分配，因此这是 prior preparation window 超限。W2A 只缩短 A2 request/coverage 在 A3 准备期间的存活；是否足够由 W3A 判定。 |
| R2 | **已观察 runtime failure：cleanup EPERM** | H：worker `leader_reaped=true`，最终 `group_observation=GONE`，但 `group_gone=false`，`cleanup_errors=[PermissionError/cleanup.group_exists]`；`all_registered_gone=false`；native errno、具体 probe、traceback 未捕获 | `killpg(pgid, 0)` 的 `PermissionError` 被正确归为 UNKNOWN；后验空组/最终 GONE 不能清除历史 error。不得把 EPERM 改写成 GONE。机制未定：目标选择、PID/PGID 复用、时序或平台权限均可能；当前证据不足以承诺 OS root cause。W2C 只做身份保护、信号抑制和即时 errno 证据。 |
| L1 | **静态 latent：689 冻结漂移** | S：689 中 688 个 size/SHA 一致；唯一漂移 `v25/harness/m1_a4_contracts.py`：baseline `106670` / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58`，current `107084` / `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86` | `m1_b1_resolutions.rebase_facts:30/52` 逐文件核原 size/SHA；当前候选到达该点必触发 `b1_rebase_inherited_source_drift`。W1 恢复原件；不改 `rebase_facts`、baseline、allowlist、normalizer。 |

补充边界：

- 历史 284 诊断完成 266+18 actual=expected；A2 224813、A3 762、H42=42 等比较通过。这是跨批诊断，不是同批 FULL 验收；A4 的 PGNUM 24672、27 detectors、229 responsibilities 仍未执行/未验证。
- runtime02 的 `2215182336B` 与独立诊断的 `2346778624B` 不能取较小值或跨批拼接成 PASS。
- R2 的 `GONE` 是最终组探针观察，不是 leader-only 推断；历史 error 仍使终态失败。
- A4 当前适配“入口可运行”与“仍违反 689 原字节”同时成立；二者不能互相抵消。

## 2. Oracle lane 与 material claim 裁决

### 2.1 Lane 可用性

| Lane | 模型 | 状态 | 可用内容 |
|---|---|---|---|
| Primary | `claude-opus-5-5` | `failed`：`provider_error`，stream ended before completion | 无实质答案；不作为支持/反对票 |
| Oracle 2 | `gpt-6.1-sol-xhigh` | `completed` | 完整答案；下列清单唯一实质来源 |

Group 状态 failed（2 lanes 中 1 completed）。**不再调用 Oracle，不追加一般 review，不重写导出。**

### 2.2 Material claim 清单

裁决只表示设计方向（accepted / rejected / unresolved / deferred），不表示实现或运行成功。重复的冻结合同/预算只在 §6/§7 登记一次。

| ID | Oracle material proposal | 代码/证据 spot-check | 裁决 |
|---|---|---|---|
| O01 | 三个依赖工作项：W1 frozen A4 rehome、W2 B1 memory+cleanup、W3 real prefix+两套 FULL；保留原生成器/比较器/uncached evaluator/phase，做 B1 局部修改 | 结构与旧计划一致；`m1_b1_regression.py`、`m1_b1_suite.py`、`m1_b1_phase_facts.py` 的边界支持局部修改 | accepted；W2 的 handoff 子项改判，见 O05–O07 |
| O02 | 恢复 `m1_a4_contracts.py` 到 `106670/f5dd…`；新增 `m1_b1_a4_source_controls.py`；只迁三个 copy_source hunk；不替换旧模块全局 | 当前 `107084/4763…`；与 pinned 原件 diff 只有 3 hunk、2 函数；两个 immutable export 副本均为 `106670/f5dd…` | accepted |
| O03 | 保留 `B1Build.a4_copy_source/_B1A4CopySource`；`run_a4()` 只切换 `source_controls` 导入；`require_acceptance_ready`、`audit_detector_controls`、`runner_controls` 继续用原 A4 | `m1_b1_build.py:30/69`；`m1_b1_regression.py:39/46`；`test_b1_a4_copy_adapter.py:256/262` 正检查 wiring | accepted |
| O04 | W1 done：689 全等、B1 模块入 exact closure、A4 控制/拒绝 reason/28-case 资格通过；失败停 `B1-FROZEN689-A4-ADAPTER` | `m1_b1_resolutions.py:52`；`test_b1_a4_copy_adapter.py` 的 28 IDs、7 copy controls；Oracle 漏列 fixture 更新 | accepted，按 P1-1 扩为全部非 PG source controls |
| O05 | W2 handoff：四份结果固定路径写入，manifest 最后写，绑定 candidate/source/batch，严格 JSON 域，O_EXCL，late-catalog 重载并保留 `typed_equal` | `m1_b1_suite.py:329/363/371`；`m1_a3_build.py:65`；`common.py:199`；`candidate_key` 不含 `extra_inputs`；`begin` 早于 case-phase | **deferred/rejected for first candidate**：新增私有格式、额外 IO、五个 readset 输入和 late reload，收益未证 |
| O06 | handoff 只在原生成/receipts 完成后写；不包整个 case-phase；逐份 roundtrip/bind；返回小 pin；`run_pure_candidate` 不变 | `_run_case_phase` 末尾才返回；`run_formal_candidate:363` 是唯一正式消费点 | deferred；首候选不做 |
| O07 | handoff 能降低实际 RSS，足以帮助 2 GiB | `EvidenceStore.write` 扫描/编码/fsync 完整对象；`bind_input` 整文件读；`assert_stable` 反复整读 `extra_inputs`；late reload 再分配四对象 | **unresolved，首候选 moot**；不以“已落盘”推断下降 |
| O08 | 第二轮 A2 重建保留第二次独立 `prepare()` 与原 `compare`；用固定块逐字节比较替代两次 `read_bytes()` 等值；compare 后清 requests/coverage 再写 expectations | `m1_b1_regression.py:27-31` 正是当前两次整读；compare 后无其他 consumer | accepted |
| O09 | 保留 A2 固定身份：request `116453488/c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e`；case-set `57355177/c052c969cf28daec7c659071d83d2e908b76a2865b76b4084a7538ac9d286511`；expected canonical `224813/c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`；response `159603235/9dc30a85817e1894e04826ec2ea2f9abfd2604efd14f3c2a04de9d3ede69df6b` | `test_m1_a3_journal.py:22-25` | accepted |
| O10 | cleanup 不新增统一成功判据；`group_state` 仍为 True/False/None；errors 只增不减；最终 GONE 不能取消历史 PermissionError | `m1_b1_process.py:111/196`；`m1_b1_ledger.py:105/118`；`m1_b1_terminal.py:11` | accepted |
| O11 | 每次 `proc_pidinfo` 前清 errno、返回后立即保存长度/errno；只接受完整 BSDInfo/PID 匹配/非 zombie 为 IDENTIFIED | `m1_b1_outer.py:459` 当前只核 size/pid/status，errno 未读；shared identity 还服务 admission/Guardian parent/birth | accepted 仅限即时 errno 证据；不自动映射 ABSENT |
| O12 | 把原生不存在、权限、短读、零 errno 统一映射为 IDENTIFIED/ABSENT/UNKNOWN，并让 cleanup 使用 ABSENT | Darwin `proc_pidinfo` 在不存在/权限/短读时的具体返回未测；`process_identity` 被 `register_spawn`、`Guardian.tick`、parent 检查共用 | **unresolved**；首版不改全局 3-state 语义 |
| O13 | 信号前先做原生组探针；有 leader 身份时核 `same_birth`；复用则记 `b1_guardian_group_reused` 并停止该组信号；leader 不存在但组仍有成员时继续有限清理；UNKNOWN 时不用 ps 缺席当不存在 | `m1_b1_outer.py:819-852` 已有部分 birth 检查；inner `finish_group`/`stop_bounded` 没有 expected identity | accepted，按 P0-3 收窄为 per-target 抑制 |
| O14 | 复用 `ps_snapshot()`，增加可选绝对 deadline；严格解析完整 exit0、1 MiB、四整数、唯一 PID；更新 `sample`、`stop_bounded`、`Guardian.tick`、`Guardian.cleanup` | `m1_b1_process.py:35` 已有 2s/1 MiB raw；消费点当前直接 `map(int, ...)` | **deferred for sample/tick**；只给 cleanup helper 用严格有界解析 |
| O15 | cleanup 每个 TERM/KILL 阶段最多一份有界 snapshot，不为每次轮询重跑 ps；观察/写证据/信号消耗同一 deadline | 当前 `stop_bounded` 每阶段一次；outer 每 signal 一次 | **deferred to cleanup helper**；不扩大到 sample/tick |
| O16 | 新增 always-on `_CleanupTrace`：每 inner command/outer cleanup 一份，128 事件分片、manifest、inner bind、outer 独立审计；写失败 poison/强制 clean=false | cleanup 已在失败路径；`EvidenceStore.write` 扫描/编码/fsync 并可能 poison；strict terminal 只允许原 cleanup 字段 | **rejected as first implementation**；改用 error-path 单 sidecar |
| O17 | W2 controls：handoff 漂移/类型/写失败/secret；块比较短读/尾部/EOF；A2 unknown/duplicate/missing/negative；真实 normal/TERM/KILL/leader-exit；EPERM+空 ps/活成员、坏 ps、身份短读、birth 复用；signal/trace 失败、resource+cleanup exit1；W2 done 需真实 finite group reap/GONE/errors[] | 现有 `test_b1_nested_owner_controls.py` 的 `InjectedEPERM`、`test_b1_owner_fault_controls.py` 的 owner seam 可复用；handoff 控制随 O05 移除 | accepted，按 P0-3 修订控制面 |
| O18 | 真实 EPERM 持续则 W2 不算修好；只有证据证明 B1 目标/时序错误才做窄修；正确目标上的原生 EPERM 保留 FAIL、停止 FULL | `clean_inner` 要求 errors==[]；不能以新增日志当完成 | accepted |
| O19 | W3 增加一次明确计数的 fresh 生产前缀，走原正式路径至 prior 完整结束，覆盖两次生成、verify/compare、A2/A3 evaluator、capture/readset；不用伪 builder/历史命令/替代 qualification | `run_formal_candidate:352`、`execute_prior:1010`、`evaluate_phase:902`、`_capture:657`；原 evaluator 在 `m1_b1_resolutions.py:86` | accepted |
| O20 | 诊断停止参数经 outer parser、`worker_entry_argv`、`test_b1_contracts.py`、`run_formal_candidate()`；停在 prior 结束后、A4 前；专用 `Unverified` exit2；普通 full 不变 | `worker_entry_argv:433-449`；outer `main:858-905` 当前无此参数；`test_b1_contracts` 捕获 `Unverified` 为 exit2 | accepted，按 P0-2 接通 outer→worker |
| O21 | 诊断成功要同时满足专用 reason、A2 两轮身份/compare、A2/A3 evaluator+captures+readset、Guardian owned≤2 GiB 含 live parent、inner/nested/outer cleanup、无 resource/evidence/source drift、PG 未取得；exit2 永不改 PASS | `observe_boundary`/`begin`；`test_b1_contracts` result；`run_formal_candidate` 不写正式 evidence | accepted，按 P0-2 增加显式 AFTER 和 278 审计 |
| O22 | 前缀失败即停 `B1-FROZEN689-A2-MEMORY`，不调度 FULL；无 heap/census 不归因；四个冻结文件不可改 | 原 prepare/verify/writer/evaluator 仍存在；`common.py`、`m1_a2_contracts.py`、`test_m1_a3_journal.py`、`m1_a4_suite.py` 不改 | accepted |
| O23 | 两套 fresh FULL：FULL1 完整独立验收后才 FULL2；同一冻结 source/spec/Python/external；真实路径/binary/birth 差异不归一化；源修即新 aggregate，旧 partial/seal 不迁移 | `run_formal_candidate` 完整路径；`candidate_key` 绑定本批；旧诊断只作历史 | accepted |
| O24 | 每套覆盖 284 命令、6634 requests、607 obligations、6679 assertions、30 golden、3 mutants、6 overlays；A2 224813、A3 762+3 locks/H42/四 integer；另行 A4 PGNUM24672/27/229；A4 不计入 284 | 历史诊断与旧计划计数；A4 `run_a4` 的 24672/27/229 检查 | accepted，按 P1-2 修正 284/23/278 关系 |
| O25 | 预算：owned/inner 各 2 GiB（owned 含 live parent）、command 240s、output 32 MiB、start 13 GiB/run 8 GiB、scratch 6 GiB/5.5 GiB abort、Guardian 14400s/outer 14430s、offline 125 packages/7997 files/jobs1、sole PG owner | `m1_b1_process.py:17`、`m1_b1_outer.py:577`、`m1_b1_build.py` disk check | accepted |
| O26 | 任一 FULL 失败即停；源修形成新 aggregate；旧成功前缀/partial seal 不迁移；B1 release 后 B2–G 仍按原依赖 | 当前 candidate/source 稳定性；旧证据不可回填 | accepted |
| O27 | 文件影响：恢复 A4、新增 B1 source controls、改 regression/suite/process/outer/build、增 joint controls、改 test_b1_contracts、按需改 source_manifest | 逐项可定位；`source_manifest_b1.json:24` 已含 `v25/**/*.py`；Oracle 漏 adapter fixture；`m1_b1_build.py` 只有在 trace 采用时才需 bind 改动 | accepted with corrections：无 build 改动；fixture 必改；manifest 不重复 exact entry |
| O28 | 新 handoff/cleanup 格式只属于新私有 batch；不迁移 DB/journal/产品协议；terminal/ledger schema 保持原样；回滚/源修都产生新候选 | 现有 terminal/ledger strict schema；EvidenceStore private dir；候选 identity 绑定 | accepted（cleanup sidecar）；handoff/trace 部分 deferred/rejected |

### 2.3 对 Oracle 的补充修正

| ID | 修正 |
|---|---|
| S1 | A4 原件使用 `prompt-exports/v25-m1-a4-install-source-count-repair-20261111-01/candidate-final/objects/v25/harness/m1_a4_contracts.py`（`106670/f5dd…`），并与 archive-resume source-691 副本交叉核对。**不得**误用 rebase-prep baseline 的 49296 文件。 |
| S2 | Oracle 说诊断 flag 只经 worker parser；实际必须 outer parser 接收并转发，worker-only 行为，见 P0-2。 |
| S3 | `source_manifest_b1.json` 已覆盖新模块；除非 closure 实证缺失，否则不加 exact entry。 |
| S4 | `_CleanupTrace` 与 `m1_b1_build.py` bind 改动移除；W2C 不写 trace，W2 不改 build。 |
| S5 | Oracle 的 handoff 收益与 `bind_input`/`assert_stable` 反复整读冲突；首候选不做 handoff。 |
| S6 | Oracle 漏列 `test_b1_a4_copy_adapter.py` 的 `FIXTURE_MODULES`/fixture 输入/CA28 AST 更新；W1 必改。 |
| S7 | 284 不进入 prior 的 A2/A3 seal；prior 是 278，见 §3.2。 |

## 3. Design critique 裁决与关键修正

### 3.1 P0/P1 disposition table（全部）

| ID | Critique requirement | Revised r2 exact action | Gate |
|---|---|---|---|
| P0-1 | 首候选移除 case-phase handoff；用 B1-only prior glue 直接缩短 A2/A3 重叠窗口 | 删除 W2 handoff；`run_prior` 调用 `_b1_prior_glue`（一层主动 helper frame）。顺序：原 `prepare_a2`→`verify_a2_inputs`→清 `a2.requests`/`a2.coverage`（保留 `expected`）→原 A3 `prepare`/input binding/command argv/env/labels/order→从已绑定 `request2` 逐行重建 `a2.requests`→原 `compare_a2`→原 A3 compare→成功后清 A2 三容器→全部原 controls。禁止 `read_bytes().splitlines()`、冻结文件编辑、globals monkeypatch、evaluator 修改。 | `B1-A2-PRIOR-GLUE` |
| P0-2 | 诊断 flag 必须经真实 outer→worker；补显式 AFTER；三处 exit2 审计 | outer parser 增加默认 false 的 `--diagnostic-stop-after-prior`，只转发；`worker_entry_argv` 仅 `mode='full'` 且 true 时追加；非 full 拒绝；worker parser 传入 `run_formal_candidate`。诊断分支在 prior seal+boundary 后、A4 前执行 `input_snapshot.check`/`assert_import_closure`/`assert_stable`，写私有 `b1-inputs-after.json`，再 raise `Unverified('b1_a2_memory_prefix_stop')`。默认 false argv 逐字不变；新增 true 向量和 admission/scanner/intent 实测。 | `B1-DIAGNOSTIC-PATH` |
| P0-3 | cleanup 身份保护接入 direct Guardian worker 和 inner owned command；补 per-target 抑制、native GONE 终态、error-only sidecar | expected admitted identity 成为两条 cleanup 路径的必填参数；缺失/未知/birth 不符则抑制该 target 的 TERM/KILL。leader 原生不存在时，只有证明所有观察成员都属于 owned 集合才继续清理。`killpg(0)` 原生 ESRCH 记该 target 的 terminal GONE，后续不再向旧 PGID 发信号；历史 errors/EPERM 永不清除。single error-only sidecar 由 outer caller 在 cleanup 返回后写，含 phase/probe/sequence/immediate errno/birth/reap/bounded ps；写失败保留 first cause+failed terminal。`CommandCleanup.finish` 保持原 seam 兼容；不替换 production callback；不宣称 OS root cause。 | `B1-CLEANUP-EPERM` |
| P1-1 | W1 不能只凭 28-case copy adapter 宣称全部 source controls 等价 | 增加 new-default vs original-default、B1-explicit vs original-default、new-default vs new-explicit 的完整非 PG `source_controls` producer/consumer 对照：非 copy controls 逐字段/逐 reason 精确相等；copy-order 仅允许合同分流。path 只允许合同规定的 store 绑定，不新增通用 normalizer。原 scan/AST/SQL/secret、claim/repair/int/held/SQL witness/namespace/projection/install 顺序与 schema 复用原件；只有 copy-order source/validator 分流。A4 fixture 用原 `copy_order_controls`，B1 fixture 用新模块；`FIXTURE_MODULES` 加新模块；CA28 AST 指向新模块，原 A4 不再有 `copy_source`；`run_a4` 仍显式传 copy source；`copy-order-controls.json` 七项/28 IDs/固定 symlink 不变。 | `B1-FROZEN689-A4-ADAPTER` |
| P1-2 | 统一 284/23；诊断要核实际 phase artifacts 和 AFTER | **Root 拒绝 critique 的“A2/A3 command_digests 覆盖 284”**。要求 A2/A3 seal 是本批 prior prefix **278**（23 compile 已含）且 exact digests；full 284 只在 A4 后 late validation。历史诊断另跑的 23 是独立 prerequisite，不并入正式 284。见 §3.2；不改 phase_facts。 | `B1-PRIOR-PREFIX-278` |
| P1-3 | FULL 的语义验收要写成实际检查 | FULL1/FULL2 各自核 worker exit0、compiled/pg_completed true、`FORMAL_CANDIDATE_EVIDENCE_NOT_ACCEPTANCE`、607/6679、gaps 空、六个 overlays、false 字段、A2/A3/A4 producer→live→evaluate→seal、late typed_equal、consume、284 late、worker AFTER、A4 24672/27/229、terminals/streams/cleanup/sole PG。 | FULL independent acceptance |
| P1-4 | 解决 O14/O15 与 W2C 不一致；handoff 若保留需 extra-input 唯一性 | O14/O15 标 **deferred**；只给 cleanup 增加一个严格、有界、只读的 ps 解析 helper，保留 `sample()`/`Guardian.tick()` 原 RSS 语义。handoff 首候选已删除；若未来重提，必须另立新候选并证明五个 `extra_inputs` 顺序/唯一性，不在本轮回退默认。 | `B1-CLEANUP-EPERM` / future candidate |

### 3.2 Root-rejected critique claim：prior 是 278，不是 284

Design report P1-2 的“A2/A3 command_digests 均覆盖本批 284 commands”是**唯一被 root 明确拒绝的事实 claim**。代码事实：

- `evaluate_phase` 在 `v25/harness/m1_b1_phase_facts.py:910` 取 `commands = list(builder.commands)`，在 `:943` 写 `command_digests=[sha256(canonical(r)) for r in commands]`。它 seal 的是**当时**的 current prefix，不预知 A4 后命令。
- `consume` 在 `:1062-1066` 取 `count=len(document['command_digests'])`，只要求 `builder.commands[:count]` 等于 seal digests；prefix 语义明确允许后续追加。
- `validate_complete_commands` 在 `:559-564` 才要求 `len(builder.commands)==284`，并 `_check_prefix` 核前 23。284 是 late 终态，不是 prior seal 的计数。
- 本批 prior 生产 prefix 是 **278**：23 个 compile-prefix **包含在 278 内**，加 255 个 case/A2/A3 commands；A4 之后再加 4 个 integer environments + 2 个 H42 commands，才到 284。不存在 prior 278 + 额外 23 的 301 计数。
- 历史诊断另跑的 fresh 23 是独立 prerequisite 证据；production 的 23 是 284 的前 23。两者不得跨批合并。

因此修订后的验收必须：

1. A2/A3 seal 的 `command_digests` 精确为 **278**，且包含 production 23 个 compile labels；digests 与 `builder.commands[:278]` 完全相等。
2. `consume` 分别核 A2/A3 的 278 prefix；late `validate_complete_commands` 才核 284。
3. 诊断审计读实际 `b1-phase-facts/B1.REGRESSION.A2.json`、`A2-facts.json`、`A2-readset.jsonl`、对应 A3 三件、`prior-begin.json`、`prior-end.json`；不得只 glob `prior*`。
4. **不得修改 `m1_b1_phase_facts.py` 去让 prior 强制 284。** 那会破坏原 prefix 语义并制造 cross-batch 伪验收。

### 3.3 现有私有 R4 named-function-byte predicate：pending rebind

R4 私有静态证明 `prompt-exports/v25-m1-recovery-r4-20261112-01/runtime-v8/PREDICATE-STATIC-PROOF.json` 当前记录：

- `original_check_id='original_prior_A4_exact_function_bytes'`，`run_prior_exact=true`，`run_a4_only_approved_unique_statement=true`，`inverse_whole_function_exact=true`，`check_count=1`，`duplicate_and_normalized_rejected=true`。
- `baseline_sha256='e0f44ab01905e9054a241fea15057f6be1ddf1d1e31c06d233ff3fab7ab66435'`；`regression_sha256='ef9b6b883f277ac14ab668ff0582d51c6c2dbddd0e0a58ab6c731a97629528a2'`。

W1 rehome 和 W2A prior glue 会合法改变 `run_prior`/`run_a4` 的命名函数文本，**旧 byte equality 不再成立**。本计划授权一个精确有界的 pending rebind，但本轮不修改这些 R4 工件：

- `run_prior`：只把 whole-function expected bytes 重绑到 W2A 后的新 `run_prior`，保留 `original_prior_A4_exact_function_bytes` 的 ID、`check_count=1`、duplicate/normalized 拒绝。
- `run_a4`：只把 approved unique statement inverse 重绑到 W1 后的新 `run_a4`，保留“唯一 approved 语句”的逆检查，不扩大为全文件 hash，不放宽其他 A4 语句。
- 不得为了通过而删除 predicate、改成 normalization、或把 old `run_regressions`/old `run_a4` 字节当成仍然成立。Rebind 结果写入新的私有 verification receipt；不冒充旧 receipt。

## 4. W1：恢复冻结 A4 闭包并完成完整 rehome

### 4.1 精确输入与边界

| 项 | 值 |
|---|---|
| 当前 A4 | `107084` / `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86` |
| 要恢复的原件 | `106670` / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58` |
| 可读来源 | candidate-final 或 archive-resume source-691 的精确副本；两者 hash 一致 |
| 禁止来源 | rebase-prep baseline 的 49296/`125e…` 文件 |
| 冻结规则 | `rebase_facts:30/52` 不变；689 中除 canonical/lib insert-only 外逐字节相等；A4 只恢复，不 patch/allowlist/normalize |

**Fatal vs allowed**：

| 类别 | 规则 |
|---|---|
| Fatal | 改 689 中除恢复 A4 外的任何文件；改 `rebase_facts`/baseline/allowlist/normalizer；运行时 monkeypatch/全局替换旧模块；用错原件。 |
| Allowed | 恢复 `m1_a4_contracts.py`；新增 `m1_b1_a4_source_controls.py`；改 `m1_b1_regression.py` 的 import；更新 `test_b1_a4_copy_adapter.py` fixture；新增 `test_b1_a4_source_controls_equivalence.py`。 |
| Evidence | 689 逐文件 size/SHA 循环；`_require_original` 只核当前候选 B1 函数 code/closure/defaults，不替代 689 原字节检查。 |

### 4.2 步骤

1. 从 S1 副本复制精确 bytes；先核 `106670/f5dd…`，再核 `CURRENT-A4-SOURCE-691.json`（432640/`35a3…`）中的 689 记录。
2. 新增 `v25/harness/m1_b1_a4_source_controls.py`：只复制当前 diff 的 `source_controls` 签名/转发、`copy_order_controls` 签名、`MutatedCopy.validate_workspace` 的 `copy_source` 分流；其余显式 import 恢复后的 `m1_a4_contracts`。不替换旧模块全局，不动态赋值，不复制/重写无关 controls。
3. 原 `source_controls` 的 SQL/Rust source secret scan/Python AST/claim/repair/int/bootstrap-retention/held/SQL witness/namespace/projection/install 顺序与返回 schema 原样复用；扫描对象仍是原 `m1_a4_*.py` 和原 `RUST_FILES`，不扩大/缩小。
4. 修改 `m1_b1_regression.run_a4()`：`source_controls` 从新模块导入；`require_acceptance_ready`、`audit_detector_controls`、`runner_controls` 仍从原 A4 导入。
5. 更新 `v25/tests/test_b1_a4_copy_adapter.py`：
   - A4 fixture 使用原 `m1_a4_contracts.copy_order_controls`；
   - B1 fixture 使用新模块 `copy_order_controls/source_controls`；
   - `FIXTURE_MODULES` 加新模块，`make_fixture` 复制并 pin；
   - CA28 AST 检查新模块 `source_controls`；原 A4 不再有 `copy_source` 参数/转发；`run_a4` 仍显式传 `builder.a4_copy_source(before)`。
6. 增加全部非 PG source controls 的 producer/consumer 对照，不只 28 copy cases：
   - new-default vs original-default：全部非 PG controls 逐字段/逐 reason 精确相等；
   - new-explicit vs original-default：非 copy controls 精确相等，copy-order 仅允许合同规定的 copy-source 分流；
   - new-default vs new-explicit：仅 copy-order controls 可不同，其余必须相等。
   path 只允许 store 绑定，不新增通用 normalizer；`copy-order-controls.json` 精确 bytes/schema/七项/28 IDs/`copy-order-controls/symlink/workspace/extra.rs` 固定 symlink 不变。

### 4.3 Files / dependency / done / failure

| 字段 | 内容 |
|---|---|
| Files | `v25/harness/m1_a4_contracts.py`（恢复）；`v25/harness/m1_b1_a4_source_controls.py`（新）；`v25/harness/m1_b1_regression.py`；`v25/tests/test_b1_a4_copy_adapter.py`；`v25/tests/test_b1_a4_source_controls_equivalence.py`（新，全部非 PG producer/consumer） |
| Depends | S1 精确原件；无前置实现。W1 完成后冻结 W1 候选；W2 改源后重跑 W1。 |
| Done when | 689 全等；新模块入 import closure；new-default vs original-default 全部非 PG controls 精确相等；new-explicit 仅 copy-order 合同分流；28 IDs/7 copy controls、CA28 AST、symlink 域、错误 source/extra/missing/bytes/duplicate/symlink/wrong root/pending lock 全过；A4 PGNUM/27/229 不在 W1 冒充完成。 |
| Failure branch | pin 不符、原件缺失、controls 不能等价、fixture 无法复制/导入：停 `B1-FROZEN689-A4-ADAPTER`；保留证据；不改 baseline/allowlist/normalizer/`rebase_facts`，不手写“等价”原件。 |

## 5. W2：B1 prior glue、第二轮重建与 cleanup

W2 只做 B1-local 修改。W2 完成不等于内存合格；RSS 由 W3A 判定。

### 5.1 W2A：B1-only prior glue（首候选内存修复）

**调用关系**：`run_prior` 直接调用 `_b1_prior_glue`，`_b1_prior_glue` 直接调用原函数。保持与旧 `run_prior → run_regressions → 原函数` 相同的**一层主动 helper frame**；不得拆成多层 adapter/closure/wrapper。实现放在 `v25/harness/m1_b1_regression.py`，不新增模块。

**精确顺序**：

1. 显式 import 原 `prepare_a2`、`compare_a2`、`verify_a2_inputs`、原 A3 `prepare`/`compare`、`comparator_controls`、`python_holder_pair`、`regeneration_controls`、`response_drift_controls`、`lock_pairs`、`host_required_mutation`。
2. `a2, request2 = prepare_a2(store)`；`verify_a2_inputs(a2, request2, store)`，语句顺序不变。
3. **在 A3 `prepare(store)` 之前**：`a2.requests = []`，`a2.coverage = []`；保留 `a2.expected`。此释放点必须由控制证明。
4. 原位置执行 `document, requests, request3 = prepare(store)`；原 `response2`/`response3`；原 `builder.request_identity = builder.bind_input(request2)`、`bind_input(request3)`；原 `replay_files`/`a3_files`；原 A2/A3 `builder.command` 的 argv/env/labels/order 不变；`finally` 原样清 `replay_files`/`a3_files`。
5. 原 `bind_input(response2)`/`bind_input(response3)` 后、原 `compare_a2(a2, response2)` 前：从已绑定的 `request2` **逐行**读取，重建 `a2.requests` 为原形状 `list[dict]`。不得用 `request2.read_bytes().splitlines()` 或一次性整文件副本；只消费原 `request2`，不新增 candidate/输入/历史结果。
6. 原 `compare_a2`；原 `compare(document, requests, response3)`；原 mismatch 写出与 `require`；成功后清 `a2.expected`、`a2.requests`、`a2.coverage`；随后原样执行全部 A2/A3 comparator/review/lock/mutant controls、固定 response identity、A2 224813/A3 762/locks3、`prior-regressions.json` 写出和原 `return dict(a2=224813,a3=762,locks=3)`。

**禁止**：编辑 `m1_a4_suite.py`/`m1_a2_contracts.py`/`test_m1_a3_journal.py`/evaluator；替换 module globals；monkeypatch `run_regressions`；跳过任一原 control；用 SHA 替代字节比较。

**Truthfulness**：证据/报告必须写 **B1 prior glue**，`adapter='m1_b1_regression._b1_prior_glue'`，不得声称字面 `m1_a4_suite.run_regressions` 被执行。`execute_prior` 只 pin `run_prior`；这允许 B1-local adapter，但 R4 predicate 需按 §3.3 精确 rebind。

**Controls**：静态/小载荷证明释放点在 A3 prepare 前、重建点在 A2 compare 前；A3 prepare/command 顺序不变；原 A2 unknown/duplicate/missing/negative 全保留；固定 request/case-set/expected/response 身份不变；恢复只读 `request2`。W3A 另核 A2/A3 seals 为 278 且 23 compile 已含。

### 5.2 W2B：第二轮重建块比较

只改 `run_prior` 的第二轮部分：

- 保留第二次独立 `prepare()` 与原 `compare`。
- 1 MiB 固定块逐字节比较取代两次 `read_bytes()` 等值；正确处理短读/完整 EOF/不同长度/相同前缀不同尾部；不等仍消费到 EOF。
- 失败 reason 仍 `b1_a2_reconstructed_requests`；保留原 compare。
- **compare 成功后**清 `reconstructed.requests`/`coverage`，再写 expectations，写后释放整个重建对象。
- 不改 `run_regressions()`、`prepare()`、`verify_a2_inputs()`、原 compare、uncached evaluator、递归限制。

### 5.3 W2C：cleanup 最小修复（不采用 trace）

**保留语义**：`group_state()` 仍 True/False/None；errors 只增不减；最终 GONE 不清历史 EPERM；`clean_inner` 仍要求 errors==[]。

**身份与信号**：

1. `expected_identity` 成为 **direct Guardian worker** 和 **inner `owned_b1_command`** 两条 cleanup 路径的必填参数；由 admission/`register_spawn`/owner registration 提供。缺失、identity UNKNOWN、birth 不符时，抑制该 target 的 TERM/KILL，记录 reason；不得“没有身份就照旧 killpg”。
2. `CommandCleanup.finish` 保持原 seam 兼容，新增可选 `expected_identity`/`observations` 透传；现有 `InjectedEPERM` 等 `*args/**kwargs` 控制不破坏。
3. `stop_bounded`/`finish_group` 每 target 先做原生组探针；有身份则核 `same_birth`；复用命中记 `b1_guardian_group_reused` 并抑制该 target；leader 原生不存在但组仍有成员时，只有**证明所有观察成员都属于 owned 集合**才继续有限清理；UNKNOWN 时不用 ps 缺席当不存在。
4. `killpg(0)` 原生 ESRCH 记该 target 的 terminal GONE；同一 cleanup 后续不再向旧 PGID 发信号，即使 ps 又显示该 PGID。历史 errors/EPERM 永不清除，最终 GONE 不能覆盖。
5. outer `cleanup` 的 `all(...)` 改为显式收集所有 target 观察再计算 gone；`all_registered_gone` 的失败谓词不变。

**error-only sidecar**：

- 由直接调用 cleanup 的 outer caller（`Guardian.cleanup` 或 inner owner caller）在 `finish_group` 返回后写**一个** JSON；`finish_group` 本身不做 IO。
- 只在 cleanup 有错误/抑制/未知时写；含 `phase`、`target pgid`、`probe`、`sequence`、`immediate errno`、`birth`、`leader_reaped`、`bounded ps members`、`signal outcome`、`suppression_reason`、`terminal_state`。
- 写失败保留 first cause 和 failed terminal，强制 clean=false；不新增 terminal/ledger 字段，不写 128 事件分片，不 inner bind trace。
- 严格 ps 解析只用于该 cleanup helper：完整 exit0、1 MiB、四整数、唯一 PID、可选绝对 deadline；**defer** `sample()`/`Guardian.tick()` 的广泛 parser/deadline 改动，保留 RSS 语义。

**Controls**：`EPERM→ESRCH/GONE` 后 PGID reappear、birth reuse、identity unknown、missing expected identity、leader absent with owned members、leader absent with unknown member、bad ps/短路、sidecar 写失败、resource+cleanup exit1；真实 finite group 的 normal/TERM/KILL/leader-exit。控制只走显式 seam；不替换 production callback；不宣称 OS root cause。真实 EPERM 持续则停 `B1-CLEANUP-EPERM`。

### 5.4 W2 Files / dependency / done / failure

| 字段 | 内容 |
|---|---|
| Files | `v25/harness/m1_b1_regression.py`；`v25/harness/m1_b1_process.py`；`v25/harness/m1_b1_outer.py`；`v25/tests/test_b1_nested_owner_controls.py` / `v25/tests/test_b1_owner_fault_controls.py`（扩展现有 seam）；`v25/tests/test_b1_joint_repair_controls.py`（W3 新建，`seams` 模式） |
| Depends | W1 完成并冻结 W1 候选；W2 改源后必须重跑 W1 689/A4 controls；W2A 与 W2B 可同一 W2 候选，但分别报告两个窗口；W2C 不依赖 handoff。 |
| Done when | prior glue 释放/重建/顺序/身份/原 controls 通过；块比较负控通过；两条 cleanup 路径的 identity mandatory/suppression/native GONE/sidecar/真实 finite group 通过；W1 重跑通过；source aggregate 更新。 |
| Failure branch | prior glue 行为不符：停 `B1-A2-PRIOR-GLUE`；第二轮比较/身份不符：停 `B1-A2-RECONSTRUCTION`；真实 EPERM 持续或 sidecar 不能定位：停 `B1-CLEANUP-EPERM`。保留原始证据，不写成功 receipt，不启动 W3 FULL。 |

## 6. W3：真实前缀 + 两套 fresh FULL

### 6.1 W3A：一次真实生产前缀

**路径**：`run_formal_candidate` → `validate_compile_prefix` → `begin` → `_run_case_phase` → `run_prior_sealed` → `observe_boundary('prior-after-a4-before')` → 显式诊断 AFTER → **停；不进入 A4/PG**。

**Flag 真实链路**：

- `m1_b1_outer.main` 增加 `--diagnostic-stop-after-prior`（默认 false）；outer 只把它传给 `worker_entry_argv`，不自己执行停止。
- `worker_entry_argv(..., diagnostic_stop_after_prior=False)`：仅 `mode='full'` 且 true 时在 `--` 后追加 `--diagnostic-stop-after-prior`；非 full true 直接拒绝；false 时 argv **逐字保持不变**。
- `test_b1_contracts.py` 接收同名 flag，只传给 `run_formal_candidate(..., diagnostic_stop_after_prior=...)`；普通调用不变。
- `test_b1_full_entry.py` F01/F02 默认向量不变；新增 true 向量、non-full 拒绝、实际 admission/scanner/`worker-intent.json` 的 actual argv 检查；不得只测函数返回。
- `full_entry_argv` 的默认输出不变；`--` 后参数顺序固定。

**诊断分支**：

- 在 `run_prior_sealed()` 与 `observe_boundary('prior-after-a4-before')` 之后、`run_a4_sealed()` 之前。
- 显式执行 normal AFTER 的三项：`builder.input_snapshot.check()`、`assert_import_closure(builder.input_snapshot.source)`、`builder.assert_stable()`；写私有 `b1-inputs-after.json`（source/python/external）。
- 写 `b1-a2-memory-prefix.json`（candidate/source、batch、dedicated reason、A2/A3 278 seal pins、handoff 不存在、Guardian 窗口、A4/PG 未取得）。
- `raise Unverified('b1_a2_memory_prefix_stop')`。普通 `Unverified` exit2 路径原本绕过 AFTER；诊断分支在 raise 前完成，因此不得缺 AFTER。
- `result.json` 仍 `UNVERIFIED`、`pg_completed=false`、`fixture_launch_attempted=false`、无 `pg-fixture-launch.json`、无 `b1-formal-candidate-evidence.json`、无 PASS。

**三处实际 exit2 审计**：worker（直接 `test_b1_contracts.py`）、outer（`m1_b1_outer.py` 捕获 worker 2 后返回 2）、launcher（`full_entry_argv` 包装返回 2）。三处都必须：dedicated reason 可见、fixture launch false/null、无 formal evidence、无 PASS；outer/launcher 的包装 reason 不能覆盖 worker 的 dedicated reason。`test_b1_joint_repair_controls.py` 的 `a2-memory` 模式审计这些实际文件，不用伪 controller。

**通过条件**：

- A2/A3 seal 精确 **278**，包含 production 23 compile labels，digests 与 `builder.commands[:278]` 完全一致；`consume` 核 278；A3 seal 同样 278。
- 两次 A2 重建身份/原 compare、A2/A3 evaluator、两次 `_capture`/`_same_readset`、A2/A3 `_command_files` actual=expected/cleanup/admission、`prior-after-a4-before` observation 实际完成。
- Guardian/owner 所有采样与分类未超限（owned 含 live parent；inner 另有 2 GiB）；无 resource abort/失监/evidence error/source/external drift；cleanup 按原 consumer 核准。
- PG runtime 未取得；A4 未运行；诊断证据不迁移到 FULL。
- 任一窗口失败（A2 verify 后/A3 准备、A2/A3 commands、第二轮重建、uncached evaluator、capture/readset、AFTER）即停 `B1-FROZEN689-A2-MEMORY`，不调度 FULL。

**成本**：一次额外 fresh 编译 + 完整 case/prior 前缀，不是廉价 gate；旧稿“不增加第三套昂贵编译”的承诺撤回。只跑一次；失败不自动重跑，源修后新候选重做。

### 6.2 W3B：FULL1，再 FULL2

1. 冻结共同 source/spec/Python/external；FULL1 fresh home/workspace/build/target，真实编译并早核本批 23 compile-prefix。
2. 按原业务顺序完成 prior/A4 的 producer→live return→evaluate→seal→consume、late-catalog、284 late validation；核 worker AFTER、真实 streams、outer 终态、sole PG 责任 `RETURNED`。
3. FULL1 完整独立验收后才 FULL2；FULL2 同样 fresh、独立审计；路径/binary/birth 差异保留，不归一化。
4. 每套同批覆盖 §6.3 全集；A4 另行完整执行；不得把诊断 284、runtime02、历史 266+18、独立 23 或 partial seal 拼入。
5. 两套都通过后才决定 B1 release；M1 仍按 B2–G 原依赖。

**FULL 语义验收**（P1-3）：

- worker exit0；`compiled=true`、`pg_completed=true`；status 为现有 `FORMAL_CANDIDATE_EVIDENCE_NOT_ACCEPTANCE`；不改 false 字段。
- `assess_complete` 返回 `B1_OBLIGATION_EVIDENCE_CHECKED`；607 obligations/6679 assertions 均经 `proof_validator`；`b1-unexecuted-proof-ids.json` 三类 gaps 为空；六个 overlay resolutions 完整。
- `b1-formal-candidate-evidence.json` 绑定同 candidate/result；`b1_acceptance=false`、`business_pass=false`、`m1_complete=false`。
- A2/A3/A4 原 producer→live return→evaluate→seal；late-catalog `typed_equal`；resolution consume；284 late validation；worker AFTER 均在本批完成。
- A4 另行核 PGNUM 24672、27 detectors、229 responsibilities 及原 evaluator，不只 `run_a4` 局部 count。
- inner/nested/outer terminals、真实 streams、cleanup、sole PG 取得/移除/RETURNED 责任全部核准；outer `fixture_runtime` 与 fixture terminal 一致。

### 6.3 固定计数、预算与失败

| 项 | 固定值 |
|---|---|
| 正式 commands | **284**：production 23 compile-prefix **included** + 261 later（含 4 integer + 2 H42）；prior seal **278**，late 284 |
| requests / obligations / assertions | 6634 / 607 / 6679 |
| golden / mutants / overlays | 30 / 3 / 6 |
| A2 / A3 | 224813；762 + 3 locks；原 19 controls；H42=42；四个 integer environments |
| A4（不计入 284） | PGNUM 24672、27 detectors、229 responsibilities |
| 预算 | owned/inner 各 2 GiB（owned 含 live parent）；command 240s；output 32 MiB；start 13 GiB/run 8 GiB；scratch 6 GiB/5.5 GiB abort；Guardian 14400s/outer 14430s；offline 125 packages/7997 files；jobs1；`B1_COORDINATOR_SOLE_PG_OWNER` |

**Failure branches**：前缀失败停 `B1-FROZEN689-A2-MEMORY`；FULL1 失败停止、不自动 FULL2；FULL2 失败不得与 FULL1 PASS 合并；plumbing/证据失败在原授权内窄修并重跑受影响 gate，不新建 approval card；涉及冻结/预算/计数/范围才停下来问。

## 7. 保留合同与禁止项

- **冻结 689**：除 canonical/lib 既有 insert-only 规则外逐字节保持；`rebase_facts`、baseline、allowlist、normalizer 不改；W1 只恢复已漂移的 A4。
- **源边界**：`common.py`、`m1_a2_contracts.py`、`test_m1_a3_journal.py`、`m1_a4_suite.py` 不改；原生成器、比较器、`_regression_facts_uncached`、`_capture`、`_same_readset` 语义保持。B1 只改 §4/§5 明列文件。
- **EPERM**：`PermissionError` 永不升级为 GONE；历史 errors 不清除；最终 GONE + 历史 error 仍是 FAIL。
- **资源/计数**：§6.3 全部保留；owned 2 GiB 含 live parent；inner 2 GiB；RESOURCE004 原诊断角色不变。
- **唯一 PG owner**：`B1_COORDINATOR_SOLE_PG_OWNER`；FULL2 以前一套完整独立验收为前置。
- **Oracle/历史**：不新增 Oracle；不重写导出；不改旧计划；不重复既有 formal qualification。
- **R4 predicate**：§3.3 的 rebind 是 pending；本轮不改 R4 工件，不假装旧 byte equality 成立。
- **本轮**：只修改本计划；不 patch 源码/测试，不跑 gate，不启动 PG/provider，不归档，不 Git 写。

## 8. 实施顺序与停止点

1. **W1 atomic**：恢复 A4，新增 source controls，切换 `run_a4` 导入，更新 adapter fixture；先核 689，再跑全部非 PG source controls/CA28/symlink。
2. **W2A**：实现 `_b1_prior_glue`，先跑释放点/重建点/顺序/身份/原 controls；报告写 B1 prior glue。
3. **W2B**：第二轮块比较 + compare 后释放。
4. **W2C**：identity mandatory/per-target suppression/native GONE/error-only sidecar；真实 finite group 与故障 seam。
5. **重跑 W1/W2 controls + R4 rebind**：冻结最终 W2 候选；R4 `run_prior` whole-function 和 `run_a4` unique-statement predicate 精确重绑并留新 receipt。
6. **W3A**：一次真实 fresh 前缀；278 seal/23 included/278 prefix/显式 AFTER/三处 exit2；失败停。
7. **W3B**：FULL1 完整独立语义验收；通过后 FULL2 fresh；两套全过才决定 B1 release。
8. 本计划到此交给 implementation pair；不再新增设计轮或 approval card。

SQL_LOAD_ORDER = N/A（本项无 SQL 变更）。

## 9. 执行进度（root 维护）

- [x] W1：恢复/rehome/CA28 已完成；最终批 `prompt-exports/v25-m1-b1-w1-implementation-20261113-03/` 两个命令 actual exit0。Root 独立核 A4 精确原件（`cc90ea`）及全部 689 current/expected 字节、三组 assembly 精确比较和两脚本 exit0（`43d984`）。最终检查时源码 747 / `fbda4165a4af0ccc4385b9b537def2c13f45511c750af1a33991049447cd3a99`；W2 改源后重核，不迁移该身份。W1 仅余简短回执落盘，不再修改源码或执行测试。
- [x] W2 实现与有限控制（RSS仍待W3A）：W2A/B pair `4388F6E2-8F40-4186-AA47-B29C2F821AC7` 已完成并停止写入，receipt `docs/reviews/v25-m1-b1-w2ab-prior-glue-receipt-2026-11-13.md`；最终有限控制 exit0（8动态/9块比较/原A2八比较器），全 regression 精确逆恢复 W1。Root 已读源码/回执并独立核最终两个 source pins、result/source-audit（`31557f` exit0）。RSS/完整语料仍未验证。W2C pair `EF02CF62-829A-407A-8AFB-2A2905AB8579` 正实施 cleanup，待完成后冻结联合候选并统一重核。
- [x] W3 plumbing 与 R4 精确 rebind（实际prefix仍未验收）：pair `D83DED39-BA5D-448E-BD8C-1B29A6A96D87` 已完成诊断入口及有限控制。Root 完整读取 `docs/reviews/v25-m1-b1-w3-diagnostic-plumbing-receipt-2026-11-13.md` 并独立读取三个实际 result（`f0fda3` exit0），核 F01–F23/F24–F26、11 receipt 负控、六 parser 控制及 F26 actual/classified exit2、GONE/errors[]/fixture null。仅接受有限 plumbing/transport；synthetic phase artifacts 不证明 production evaluator/资源/三层停点。R4 rebind 仍待最终 W2 候选。此前 engineer `B4F0ACEE-A90F-4A01-956D-6B0CF3EA04EE` 在读取阶段 provider 断流，无源码编辑。
- [ ] W3A：新候选真实生产前缀，未运行。
- [ ] W3B：FULL1 独立验收后 FULL2，均未运行。

本进度段启动实施；上文“本轮只写计划”指已结束的计划修订轮，不能解释为当前实施 hold。B1 UNVERIFIED / M1 INCOMPLETE 保持。

### W1 有界资格方法修正（root 裁决，替代 §3.1 P1-1 / §4 的三模式独立 live equality 要求）

实际 fixture 的原 E11 writer 被 `e11_native_profile` 拒绝：它绑定真实 checkout 的 `common.py`/`journal.py` 绝对路径，不能把私有 fixture 冒充 native root。两次真实 B1-explicit 完整非 PG controls 的原始结果还含真实 PID/PGID/monotonic time（例如 `/repair_controls/checks/12/launch/leader_pid` 与 `start_monotonic_ns`），不同调用本来不同。禁止修改冻结 writer/profile 或归一化这些字段。

本项采用并已通过：两次真实 root 上未修改的完整非 PG producers/原 consumers；原件→新两函数的精确 inverse/global-dependency/顺序证明；CA01–CA28 和真实 copy controls；捕获的原始 noncopy returns 仅在显式 test-only function clones 中用于 original-default/new-default/new-explicit 的完整 assembly 对照，结果逐字段和 copy JSON 逐字节相等。生产模块 globals 不修改，未替换实际生产 controls。私有原始动态观察保留，`whole_live_equivalence=false`，不声称三模式独立 live equality 或 PG/A4/B1 验收。实际证据见 W1 final03 `source-controls/result.json` 的 static proof / raw differences / comparisons。该修正只更正辅助资格方法，不改变任何冻结业务合同、evaluator、计数、预算或正式 FULL 要求。

### W2C 首次真实失败与有界时序修正

`prompt-exports/v25-w2c-joint-finite-20261113-01/` 首轮 finite batch actual exit1；normal/TERM/KILL 已执行，leader-exit 原生 EPERM 历史仍是 FAIL。Root 独立读 sidecar（`17cf1b`）：seq0/1 PGID39977 PRESENT；seq2 leader native ESRCH；seq3/4 唯一成员39979 的 uid501/完整136bytes/status2/birth 与 owned proof 一致；seq5 TERM 成功；seq6 等待已回收的 leader；seq7 grace killpg0 EPERM/errno1；seq9 ESRCH/GONE。seq7 未采成员状态，不能证明 zombie 或平台权限根因，也不支持 PIDreuse。

源码证明 TERM grace 只等待已回收 leader，未等待匹配身份的后代退出。Root 授权 W2C cleanup-only 有界成员退出/回收等待修正，在原绝对 TERM/KILL/deadlines 内并 drain pipes；完整 native identity + 同 birth/uid 的 zombie 只能视为 REAP_PENDING，绝非 GONE/success。成员原生 ESRCH 才能认缺席，UNKNOWN/reuse/缺 proof 仍失败/抑制；终态仍必须最终 native killpg0 ESRCH/GONE 且 errors[]。任何实际观察的 EPERM 永不清除、吞掉或映射 GONE；不以 ps 缺席认成功，不靠盲 sleep 重试，不扩大 sample/tick/RSS/预算。

新候选必须新增 live→matching-zombie→ABSENT→最终nativeGONE、长期live升级、zombie超时、unknown/reuse、finalprobe EPERM仍FAIL、GONE后禁signal 控制；真实 leader-exit 通过显式 test seam 保留 post-signal native observations，生产仍只写 error-only sidecar。失败01保持不可变；代码变更后允许一套新的完整 finite batch，不能 unchanged rerun 或启动 FULL。此修正不宣称已消除原生EPERM，实际结果待验证。

新 finite batch02 actual exit1，在真实 TERM 控制失败；25个显式 seam 已完成（`…/seam-results.json`）。Root 独立读取（`aa8e6f`、`16f0d3`）：成员54341 native ESRCH 后约25μs，最终组探针仍 EPERM，约0.7ms 后才 ESRCH。直接 child 在此前 `leader.wait` 记录尚未 reaped；`leader_reaped_after_cleanup=true` 不能证明首次失败探针之前已 reap。成员nativeESRCH不能独自作为组回收完成门槛。批02保持FAIL/不重跑；W2C只读诊断 direct wait/reap 与 descendant/kernel teardown 顺序。另派只读平台源码调查 `23081D7F`，仅查本地 SDK/权威 XNU/libproc 语义，不做实验、源码编辑或测试。下一窄修复须据实际证据与源码语义裁决；原生组GONE/errors[]仍不变，FULL尚不放行。

只读平台调查 `23081D7F` 完成，root 独立抓取固定 Apple XNU `xnu-12377.121.6` 的相关源码核对（`16d3de/f02c3b/2d9dbd/828d7c/281cc2` 全exit0）；本机是 `12377.161.14`，不冒称精确版本完全一致。`bsd/kern/proc_info.c:2198` 证明 `PROC_PIDTBSDINFO arg=0` 不补查 zombie；`kern_exit.c:2967` 在同一 `proc_list_lock` 下先 `pgrp_leave_locked`、后从 zombie list 删除；`:3165` 的 wait4 终止返回在同步 reap 后。`proc_info.c:359–484` 的非 NULL-buffer `PROC_PGRP_ONLY` 枚举 live+zombie；libproc 将错误折叠为零，必须预清/立即捕获errno。`kern_sig.c:1703–1719` 允许组对象存在但没有可枚举/可信号成员时返回EPERM；该源码机制与观测相符，仍不能证明两次实测必走该分支。`NOTE_REAP` 在离组前发出，不能用作屏障。

Root 据此授权 cleanup-only 下一窄修复：专用 identity 查询用 arg1 包含 zombie（共享 admission `process_identity` 不变）；最终组探针前实际 direct-child wait/reap；采用有界非 NULL PID buffer 的 live+zombie 原生组枚举作为 settlement gate，严格区分 zero-success/zero-error、截断、坏count、重复PID与身份未知/复用。枚举空仅允许继续原 `killpg0`，不能认GONE或成功。初始/升级探针也避免不必要地探测已知 dying/zombie 组；LIVE 仍保留KILL升级，所有等待/drain保持原绝对deadline。最终必须 native ESRCH/GONE、leaderreaped、errors[]；任何实际EPERM仍FAIL，不能ps缺席认成功、blinddelay或改预算。新增arg1、pollNone后实际reap屏障/超时/异常、native枚举严格域与finalEPERM负控；代码变更后允许一套新finite batch03，旧01/02不可变，不自动FULL。

W2C 新 finite batch03 actual exit0（实施 agent 已报告；root 已独立读实际 result、真实 zombie observer 和 leader-exit observations）。40 seams、真实 normal/TERM/KILL/leader-exit 通过；实际 arg1 返回完整136bytes/status5/匹配birth，非NULL native枚举含未回收child，实际wait后移除。leader-exit seq41实际wait/reap→seq42成功EMPTY枚举→seq43 native ESRCH/GONE，errors[]。EPERM负控仍保留历史错误并FAIL。随后 owner-fault、11项nested-owner及有限full-entry均actual exit0，实施receipt `docs/reviews/v25-m1-b1-w2c-cleanup-receipt-2026-11-13.md` 已完成；EF02CF62现已Completed并停止源码/测试写入。Root已核回执和owner-fault/full-entry实际summary（`5e2d2a` exit0）；组合验证35525C8E现已Completed/停止测试与写入：六项actual exit0，W2C actual nested终态/source-pin join通过。交付 `prompt-exports/v25-m1-b1-final-combined-controls-20261113-01/delivery/CONTROL-VERIFICATION-DELIVERY.json` SHA `7efcd1b01af316b8b4a88c329a1a7e36b7855bf5e5d431fda7970c58fb0f0404`；最终源码749 / `e14a181bff6316ab9fff597a9f0b80fe8fdeeb2c3884eea8286b35bf0fdcc631`，before/after/delivery相同。Root独立重读全部749行当前size/SHA、全部当前receipt pins、六actual terminals与11nested分类（`aa307b` actualexit0），接受最终组合有限资格，放行精确R4重绑与新私有包finalization；40CD3B75现已完成具体finalized/{prefix-02,full1-02,full2-02}与唯一bounded R4 rebind actualexit0/ownerexit0/GONE/reaped/errors[]，source749仍不变。最终receipt `prompt-exports/v25-m1-b1-validation-preparation-20261113-01/finalized/final-review-02/SOURCE-FINALIZATION-RECEIPT.json`。Root已读receipt/index/APIproof、完整ownerpatch并独立核所有receipt/package manifest pins（546e40）、用原full_entry_argv重新生成三套outer/worker完整向量逐字相等、R4实际clean terminal（9b4f23，全exit0）。接受精确重绑与静态包；放行prefix-02单次fresh生产preflight/capture/freeze/launch，执行者获准按该具体包物化私有rootlane/upstream/freeze envelope。保留既有原始guard/isolated-c/foreground父链/全部预算；source或原生cleanup错误仍失败。仅prefix获准，FULL1须完整独立prefix审计通过后另行放行，FULL2须FULL1审计后另行放行。prefix-02执行者在启动前核验发现STATIC-READ-PINS仍绑定finalization时旧plan/log，与root审阅包后新增进度记录不一致；未启动生产Guardian/worker/preflight。保留旧包及该校验记录，不算生产prefix失败或通过。Root授权一次窄的私有authority-document pin修正：生成全新prefix/full1/full2包，只更新当前root-owned plan/log绑定及必需派生hash/path，不改业务源码/计数/评估器/预算，不重复R4或有限控制。修正后重核完整向量和packageclosure，再给新prefix包一次执行release。此处是root记录更新与包静态捕获的协调错误，不能削弱原pin校验。**本段完成后root不再改共享plan/log，直至该候选prefix与后续FULL运行链结束或另有源修需要；进度/审计使用新私有receipt，以保持同候选包的authority pins稳定。** B1 UNVERIFIED / M1 INCOMPLETE不变。
