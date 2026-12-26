# Investigation: v25 M1 当前状态与 864A 反复验收失败

## Summary

只读调查完成。864A已交付结束，最后一轮实际停在外层controller导入失败，0/8 child执行；另外确认新封印对全部命令强制依赖快照全等，与原允许合法Cargo marker增长的契约冲突。这解释了两处具体闭环缺口，但不证明历史全部失败都来自同一原因。当前739文件aggregate仍为`8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`；A1–A4 PASS、B1 UNVERIFIED、M1 INCOMPLETE。

开发暂停保持；未修源码、未重跑控制/full/PG/Cargo、未restore/pack、未恢复864A、未暂存/提交/推送。主动编辑仅本报告；Oracle工具另生成私有分析export。新候选RSS及A4完整封印接合仍未验证。调查pair与探针均已收尾。

## Symptoms

- B1多轮修复后仍UNVERIFIED，M1 INCOMPLETE；历史A1–A4为PASS。
- 864A最后一轮phase-memory交付报告739源码/8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd；controller import v25失败，8计划child未执行。
- 最近正式full报告266/284命令后RSS2747531264>2GiB及cleanup UNKNOWN；后续新增约50KB封印模块，但没有运行其控制。
- 需要辨别：当前agent是否仍活动、Completed/Expired语义；最新入口直接根因；新实现是否仍有确定性缺陷/资源风险；历史失败来自产品、harness、协调还是材料；为何同一agent反复修复未形成可信闭环。

## Background / Prior Research

初步工具观察：manage_worktree.show绑定wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b，物理根/branch v25/m0-baseline/HEAD324ca7396b7f72ce5de8555766162bed618a630f一致。agent_run.poll返回旧control handle Expired；随后的持久化agent_manage.list_sessions显示864A、1262C、A5F均completed，不能把Expired当作仍运行或失败重启依据。

外部会话考古已完成：explore session 347CA98A-78FA-402A-9D1B-4C272B65EFFC 使用history分段读取864A约111 turns及原HANDOFF/CONTROL-FAILURE。引用以history 0-based hT标记，不假定与agent_manage分页offset严格等价。

- hT94–95：R21 full自然RSS失败、266命令/18未启、原cleanup PermissionError/UNKNOWN保留；之后只授诊断/提案。
- hT99–109：四路径实施授权后连续收紧readset、journal模式、Guardian来源、第三token、内存去重和schema；hT104错误导入目标等为初稿静态发现，不能计作实际运行失败。hT108新增2MiB facts限制也在运行前被发现。
- hT110：本轮controller第3行import v25失败exit1，8child全未启。首错停/未重试，用户暂停被遵守；Completed指交付完成，明确不是B1 PASS。
- 必要追溯：hT36曾有私有脚本__main__不在source closure而拒绝；hT83协调已提醒private worker应使用-c/隔离globals。hT58重复path关键字TypeError，hT59发现第二处并要求先smoke；hT52/65/71有私有脚本生成/权限/封存错误。这些支持“私有控制管道同类缺陷复发”，不支持笼统称为同一业务bug重复。
- 探针未找到末轮伪造PASS或越权运行full/PG证据；这只是在已查范围内未发现，非全历史无缺陷证明。协调自身也有日期文本误替换和metadata路径域审计错误。高频窄steering的效率影响仅为分析假设，不把它当实测根因。

无网络或外部文档需求。

## Investigator Findings

**Oracle reconciliation（只读主调查，2026-11-12）**：已完整读取指定 export 至 `End of Oracle group: 2 lanes above.`。2 lane 中 GPT completed，Opus failed、无响应；GPT 明言未调用工具，其结论是待核输入。下文只固定当前候选及最小证据，不重开一般 review。

### IF-0 范围、身份与证据等级

- 唯一物理根：`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，绑定 `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；`manage_worktree.show` 核 branch `v25/m0-baseline`、HEAD `324ca7396b7f72ce5de8555766162bed618a630f`、0 staged。
- 本轮只读文本、stdlib AST/JSON/metadata/hash 和 Git 只读；未 import 项目、未运行控制/full/PG/Cargo、未 restore/pack、未 Git 写，未重启864A。仅本 Findings 段可写。
- 从 `prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/CANDIDATE-FINAL-739.json:1` 的 `source.files` 逐项重读739文件，size/SHA 全同；按 `common.py:86` 的 canonical 规则重算 rows aggregate，仍为 `8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`。这是候选 bytes 核验，不是行为通过，也不声称重做全部 metadata 验收。
- **拒绝 CB 环境结论**：物理 `prompt-exports/` 存在；直接 stat 得 phase_facts 50053 bytes、controller 4383 bytes。RepoPrompt 对 ignored 路径的 search 可能返回 searched 0 files，不能推出文件不存在。下述 ignored 工件均按精确物理路径读取；代码摘录嵌入报告，供无法 selection 这些文件的 Oracle 使用。
- 等级：**H（历史实测记录）**＝读取既存 raw/receipt，并在适用处重核 hash，未重跑；**S（静态条件必然）**＝明确输入条件成立即由代码推出，未执行新候选；**U（unresolved）**＝缺少行为证据，不当作已发生失败。状态保持 A1–A4 PASS、B1 UNVERIFIED、M1 INCOMPLETE；Completed 是交付终态。

### IF-1 已发生的入口故障：正确 `-c` 在尚未到达的下一层

**H。** 以下共同前缀简称 `D = prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01/`。直接读取 `D/CONTROLLER.stderr:1` 是 line3 导入 `v25` 的 `ModuleNotFoundError`；raw 360 bytes，SHA `81fb51196c258a7ab1dd12513f20c988745edc33237d40a28549c9146c57556b`；stdout 0 bytes。`D/CONTROL-FAILURE-RETAINED.json:1` 保留 exit1、actual_owned_commands=0、8 modes 全 not_executed、controls_store_created=false、plan_file_generated=false、retry=false。物理 `controls/` 未创建与记录一致。controller SHA 重核为 `bf5c17286aaf9df2e96f5082e00a79452012d46b3f17eaea4b1e492afd7d8805`，与 launch 一致。

私有原文件的关键摘录（精确行）：

```python
# D/CONTROL-CONTROLLER.py:3
from v25.harness.common import EvidenceStore, canonical, sha256
# :6-7 —— ROOT 是导入成功之后的模块常量，不是导入前 bootstrap
from v25.harness.m1_b1_identity import ROOT as R, b1_source_identity
P=R/'prompt-exports/v25-m1-b1-phase-memory-implementation-20261112-01'
# :14 —— 只为下一层 worker 构造 wrapper
wrapper="import hashlib,sys;from pathlib import Path;p=Path(sys.argv[1]);raw=p.read_bytes();assert hashlib.sha256(raw).hexdigest()==sys.argv[4];sys.argv=[str(p),sys.argv[2],sys.argv[3]];exec(compile(raw,str(p),'exec'),{'__name__':'__phase_control__','__builtins__':__builtins__})"
# :18 / :32
argv=['/Users/wxl/Projects/pg-agent/.venv/bin/python3','-B','-c',wrapper,str(worker),str(P),mode,worker_sha]
execution=owned_b1_command(item['guarded_argv'],item['environment'],cwd=R,batch=P,store=s,
    narrower_limits=dict(wall_seconds=15,output_bytes=32*1024**2))
```

`D/CONTROLLER-LAUNCH.json:4` 的 argv 却是 `<python3> -B <D/CONTROL-CONTROLLER.py绝对路径>`，没有 `-c`。failure 记录澄清实际 shell 用相对脚本路径、cwd=本 worktree；两者定位同一文件，均属于 script 启动。CPython 的 script 搜索首目录是脚本目录，cwd 本身不保证加入搜索路径；脚本没有导入前 `sys.path` 引导。实际缺根的有效搜索路径已由 raw 错误印证，**不需要假设 wrapper 的 `-I` 被继承**。`m1_b1_admit.py` 的 execve 不把 wrapper Python flags 传给下一解释器。外层 inherited environment 未捕获，不能拿 controller 第10行拟定的 child env 冒充本次外层 env。

**S（有反证的排除）。** 没有发现“只补正确 worktree 导入路径后，worker 必然被 `__main__`/参数/schema 拒绝”的证据：

```python
# D/CONTROL-WORKER.py:7
P=Path(sys.argv[1]); mode=sys.argv[2]; os.umask(0o077)
# :88
assert_import_closure(B1Inputs.capture().source)
```

controller wrapper 把 argv 重写成 `[worker,P,mode]`，并在独立 `-c` 进程以隔离 globals 的 `__phase_control__` 执行；worker 没有 `__file__` 使用或 `__main__` guard。`common.py:298` 的闭包检查遍历 `sys.modules` 的 `__file__`，独立 `-c` 的 `__main__` 不指向私有脚本。controller 自身的 script `__main__` 不进入 child 的 sys.modules；controller 调用的 `b1_source_identity()` 本身没有 import-closure 调用。`owned_b1_command` 签名与控制器参数接合。**这些是静态排除，8控制仍未实测；不宣布补路径即可全绿。** 若错误地把主 checkout 放入搜索路径，还可能导入错误源码；任何后续提案必须明确本物理 worktree，不能把 venv 所在根当源码根。

### IF-2 新确认的正常路径阻断：命令封印拒绝合法 Cargo marker 增长

**H + S；本轮最小充分新发现。** 原受审依赖契约允许 Cargo 添加精确 `.cargo-ok`，禁止删除既见 marker、禁止其他依赖变化；新 `_command_files` 却要求所有命令 before/after 完全全等。

```python
# v25/harness/m1_a1_deps.py:81-83 / :107-115
# No fabricated Cargo completion marker: Cargo may add its exact v1
# marker during metadata. Approved file bytes must remain identical.
if relative == '.cargo-ok':
    require(raw == CARGO_MARKER, 'a1_dependency_cargo_marker')
    markers.add(name)
# ...
require(self.markers_seen <= markers, 'a1_dependency_marker_removed')
self.markers_seen = markers

# v25/harness/m1_b1_phase_facts.py:377 —— 没有 marker 例外
        typed_equal(row['dependency_before'], row['dependency_after'])
```

原大工件当前仍在，无需 restore。直接读取：
`prompt-exports/v25-m1-b1-pgnum-control-full-20261112-01/batch/commands/probe-metadata.json:1`，9460 bytes，SHA `63ad5c9c9903f0ff973892ebfec0555728566f401748f8843ed6268b7e5f37cd`。最小原 receipt 投影如下（after 列表只展示数量，完整125名称仍在原文件）：

```json
{
  "label": "probe-metadata", "exit": 0, "expected_exit": 0,
  "dependency_before": {
    "archive_manifest_sha256": "007246714b5f3624c31c7c1115688844a64fa1cb8ba5c933dbfd2af1075d59a9",
    "cargo_markers": [], "files": 7997, "packages": 125
  },
  "dependency_after_summary": {
    "same_archive_manifest_sha256": true, "cargo_markers_count": 125,
    "files": 7997, "packages": 125
  }
}
```

这是旧候选的**真实合法 transition 证据**，不是新候选已跑到该处的证据。读取其266份命令 final JSON，只有 `probe-metadata` 的 dependency before/after 不全等。固定 fresh 配方从 `DependencySources.unpack_fresh()` 不造 marker 开始（`m1_build.py:242`、`m1_a1_deps.py:56`），`compile_candidate` 在 `m1_b1_build.py:161` 调 `self.graphs(crate)`，而 `m1_build.py:397` 实际运行 `probe-metadata`；这些函数不在本次四路径变更中。

阻断推导：`suite.py:360` begin 在 compile 之后；`execute_prior:859` 首次 evaluate A2；`evaluate_phase:762-764` 取 **全部** `builder.commands` 再 `_capture`；`_capture:519` 调 `_command_files`。只要 fixed fresh Cargo 延续原合法0→125 transition，377行对列表长度0与125比较，按 `m1_b1_contracts.py:51-52` **必抛 `b1_response_length`，在真正 A2 facts 计算之前失败**。不是额外资源风险，也不是产品/比较器差异。新候选这段没有执行，不能写成它已经第二次 FAIL。

`begin/_base_files` 本身没有把合法 marker 增长混同漂移：`phase_facts.py:345-346` 只捕获 `markers_seen` 已见 marker；`begin:283` 固定 base_paths；`_capture:516` 纳入 `_base_files - base_paths`（包括 prior 新绑定 request/response、mutation_driver、copies 及后来 marker）。builder.cwd 是独立空临时目录（`m1_build.py:260`），不是整个持续增长的 batch。这排除了“begin封了整个batch，所以每个新增证据必然失败”的猜测；真正已证误拒在377行的历史命令全等。

### IF-3 profile 哈希核准：两域不同，但当前未混比

同一原 `probe-metadata.json:1` 与 `probe-metadata-intent.json:1`，按原 bytes 重算：

| 域 | 实际 SHA256 | producer / 新 consumer |
|---|---|---|
| OS network profile 文本 | `9c5b74ccb7b1548dff667033de6f0b70fd71aa836247c164b64ba8bfdaeb4a3b` | `network_guard.py:37-39` → `guarded.profile_sha256` → row/intent 的 `profile_sha256`；phase_facts:369-371 仅核 intent 与 row 同域相等 |
| `v25/gate/b1_build_profile.json` 文件 bytes | `bc3f56dd7ae35dd5bc7948bd8660755e1d1fe6821b58e7817de5015c10002d91` | intent `build_profile_sha256`、env `V25_B1_BUILD_PROFILE_SHA256`、terminal binding 同此值；phase_facts:360/379/382/397 把它用于 build policy / ledger.expectation |

**排除“仅因两个 SHA 不同就必败”**：`_command_files` 没有把 row `profile_sha256` 等同局部变量 `profile=sha(PROFILE bytes)`；377行 marker 问题独立存在。上述 hash 核验未调用 guarded_command 或 ledger。

### IF-4 A3/A4 契约窄探针

A 探针 `ACFD0B9C-B1E6-489D-8651-FDB351A48D91` 已 Completed；其入口、raw、argv结论经主调查独立读取原脚本与 hash 核准。B 探针 `9EBA8F43-C3FD-45D6-89BB-D9A68689168A` 未在窄调查收尾前返回完整结论；在当前确定阻断已查明、窄调查收尾时取消，工具终态 **Cancelled**。不把它的未完成过程冒充已完成检查；A4完整 producer/readset 契约继续 **U**。两个子探针均已终止，无遗留运行任务。

主调查自行核准的 A3 小证据（静态排除，未运行）：

```python
# v25/harness/m1_a3_contracts.py:344-350
if expected['error'] is None:
    # ...原snapshot/appends/poison核验...
    observed=python_existing(path)
# :401-404
before=path.read_bytes()
journal=HostJournal.open(path)
try: result=snapshot(journal,before)
finally: journal.close()
# v24/host/journal.py:123
os.fchmod(fd, 0o600)
```

新 `_journal_paths`（phase_facts.py:439-441）只把同样的 `family=='reader' and expected.error is None` 路径列为 mutable；`_same_readset:580` 仅移除这些文件的 `st_ctime_ns` 再作其余全部字段比较。原 compare 的其他 family 使用 `python_observe` 的独立临时夹具（a3_contracts.py:355），没有由该分支重开原 journal。因此没有据此证明正常 A3 必败，不能把同mode fchmod的ctime变化直接列成新故障。此静态接合不证明A3整体seal成功。

A4预存输出、bootstrap、SQL各hash域、真实ownership/第三token和权限产物是否另有正常路径阻断，本轮没有足够完成的逐producer反证，保持 **U**，不从Oracle/探针缺失推出不存在或必败。当前已证marker约束在首次A2封印就阻断，故无需为确立本次结论扩展到昂贵后段或恢复历史大工件。

### IF-5 内存与保证边界：静态结构，不追认峰值归因

- **S**：`suite.py:329-349` 的词法返回不带 cases/by_case；这是真实的生命周期改进。`run_prior` 原局部 a2/requests 在 `run_regressions` 返回后可释放，不能断言旧 catalog 与全部 prior 大对象仍必然同时存活。
- **S**：全量 A2 仍顺序比较三次：`m1_a4_suite.py:1235` 原 compare、`regression.py:28-30` 重建后 compare、`resolutions.py:89-94` 封印前 compare。最后一次仍把全量 expected、requests 与 read_bytes/splitlines 临时载荷共同持有。减少晚期重入次数不等于消除这一次峰值，也不等于三套对象同时驻留。
- **S**：`phase_facts.py:764-768` 同时保留 before、facts、after；`_same_readset:584/596` 在比较期间另有两份 deepcopy 归一化副本；`783` 的 `b''.join` 物化 readset JSONL。最终 `suite.py:368` 重载 catalog 后 `build_resolutions/assess_complete` 消费 seals，故晚期仍有完整 cases 与 seal 验证工作同时存活。元数据流式消费者不代表 producer 或全链流式。
- **S**：`_check_guardian:226/230` 每次两遍 glob+sort 全部 heartbeat 路径；`234` 重验已保留叶子。累计保留叶子的复验可呈二次成本，但长阶段期间每个tick并非都保存在 state；不能拿四小时全部tick直接作为 state 长度。`capture_file:77` 的祖先/xattrs检查按每文件重复；序列化去重不能消除捕获成本。
- **H/U**：R21 `2747531264 > 2GiB` 与 cleanup UNKNOWN 是既有对账的实测历史（reconciliation.md:9），本轮未重新测RSS；内部栈/对象归因仍 U。`633943540 bytes` 对应 B1 6634请求容量（同文:43），不能套作 A2 224813请求文件大小。当前739能否达资源门仍 U。
- **S/U**：`_require_original:738-744` 从当前源码比较 code object/defaults/closure，未绑定 globals 全图；这是保证边界，未证明正式路径可伪造 seal。源码变化后 fresh 新候选并非永远不能 seal。`identity.py:80-86` 允许单 xattr 16MiB，而 `phase_facts.py:671` 限元数据行1MiB，存在条件性 producer/consumer 预算不接合；当前候选是否触发 U。二者均不是本轮已发生失败。

### IF-6 Oracle 结论处置与窄建议（均未实施）

| Oracle/CB material claim | 来源 | disposition / 本轮证据 |
|---|---|---|
| 外层脚本缺ROOT导入引导，0/8 child | GPT | accepted；IF-1 原raw/launch/脚本，不以 child 的正确-c 反推 outer 正确 |
| wrapper 的-I不自动继承 | GPT | accepted；admit execve 与 controller child argv 分层；没有把它认作本次直接根因 |
| worktree没有prompt-exports，无法继续读证据 | CB，GPT沿用 | rejected；IF-0 物理stat及原工件读取 |
| 仅补路径后__main__/参数/schema仍必然失败 | GPT列待核项 | unresolved（未测）；窄A探针及IF-1未发现该确定阻断，已给出closure反证，不当成新FAIL |
| 词法释放有改善；全量compare/快照/祖先/复验仍有成本 | GPT | accepted；IF-5；同时持有与顺序重算分别标注 |
| heartbeat保存全部tick或按全部tick二次增长 | CB过宽表述，GPT纠正 | rejected；IF-5按已保留叶子计，仍存在全目录glob成本 |
| 634MB属于A2或新峰值必然超限 | CB过度归因，GPT纠正 | rejected；IF-5；新资源结果unresolved |
| xattr/行数预算可不闭合；globals未完整绑定 | GPT | accepted（保证/条件边界）；当前触发或伪造能力unresolved，不作主阻断 |
| A3/A4预存输出、bootstrap、late-return仍待producer核准 | GPT | unresolved；IF-4给出主调查A3局部反证；B已取消，不声称完整producer检查 |
| 改源码意味着未来永远不能封印 | CB过宽表述，GPT纠正 | rejected；区分当次输入稳定性与fresh新候选 |
| Completed不是PASS，旧partial不能拼新候选，UNKNOWN不能追认gone | GPT | accepted；本报告状态和历史对账保持，无新行为PASS |
| 框架/调度反复、模型/长上下文退化 | GPT | 前者仅采纳“入口层与昂贵验证层有接线缺口”的窄证据；模型/上下文因果unresolved，不扩全历史归责 |
| 历史profile/reason/case_ref/float1/RSS及辅助预算失败 | GPT | 既有reconciliation历史记录保留；当前窄scope不重做历史工件审计，不据此归因新候选 |

供协调者/Oracle裁定的最小问题：

1. **确认377行是新增过强约束**：是否认可只恢复原依赖契约的“固定package集合、manifest/files保持，合法 `.cargo-ok` 精确bytes且单调增长”语义，禁止把整个 dependency snapshot 全等当作原要求？本轮不修。
2. **入口层提案必须覆盖外层controller**：后续若获准，固定本worktree的import bootstrap与child隔离入口，并先审其真实argv；原exit1/0-child证据永久保留，不回填原控制通过。
3. A3/A4若另有窄静态阻断，应与marker问题分别列，不通过抬限、改原比较器、减少集合、复用旧partial或恢复864A来绕过。未证的资源/封印成功继续标 UNVERIFIED。
4. 已查证据支持“私有入口同类问题复发、新封印未充分对照旧marker契约”；不支持模型退化、末轮越权运行或伪造PASS结论。调查完成只表示报告交付，不表示B1验收。

**收尾：Completed（窄scope调查报告交付）**。A子探针Completed，B子探针Cancelled且完整A4检查明确unresolved；未遗留子任务。唯一写入为本 Investigator Findings，其他报告段不改；未实施上述建议。


## Investigation Log

### Phase 1 — triage

已读用户提供的暂停分析（docs/reviews/v25-m1-b1-pause-and-failure-analysis-2026-11-12.md）；其结论仅为待复核陈述。初始假设：入口import未preflight；控制/审计辅助代码复杂度导致递归返工；phase-memory seal存在未运行的真实性/增长/资源边界问题；长会话与高频窄授权可能影响执行一致性。需要具体证据而非归咎模型能力。

### Phase 2 — Context Builder 与初始 Oracle

Context Builder group ED6BCA80-3E1F-4C06-97EA-8F62795163A4：2 lane 中1完成（gpt-6.1-sol-xhigh）、1失败（claude-opus-5-5，无response）。失败lane没有可对账结论，未重试。完整export由RepoPrompt返回canonical路径 `/Users/wxl/Projects/pg-agent/prompt-exports/oracle-question-2026-11-12-092139-v25-m1-864a-80ca5b-1073.md`，read_file能映射到绑定worktree。shell该main路径不存在，不能以canonical展示误判物理位置。

已发现并拒绝Context Builder的环境假设：它称目标worktree没有prompt-exports；协调用指定物理绝对路径stat确认CONTROL-CONTROLLER.py=4383bytes、phase_facts.py=50053bytes存在，后续read_file也能读取。manage_selection将忽略域prompt-exports标Invalid，不能把“不可selection”推成“磁盘不存在”。后续Oracle应由调查报告内的精确源码摘录补齐这些忽略域证据，源码本体再增补selection。初始Oracle只把入口原因作为既有诊断，未独立看私有脚本，故该部分必须交pair查证。

已派独立pair DE90C0F5-37DC-4120-8616-5341B74EF741，仅报告Investigator Findings写权限，无源修/业务运行。其子探针负责controller可运行性与A3/A4产物契约，主pair负责base/增长/生命周期。

### Phase 3 — 独立pair与证据核准

DE90C0F5-37DC-4120-8616-5341B74EF741已Completed，IF-0–IF-6为其交付。入口探针Completed，A3/A4探针Cancelled，后者完整结论缺失如实保留。协调者核准了原外层脚本/错误/launch、marker原receipt与哈希、原依赖契约、新377行、首次evaluate顺序等负载关键证据；没有运行项目代码。

### Phase 4 — 聚焦Oracle复核与逐项对账

**Oracle reconciliation**：最终两路均Completed（O=`claude-opus-5-5`，G=`gpt-6.1-sol-xhigh`），已读至end-of-group。首次复核因selection残留ignored controller路径在provider前被拒，移除该路径、保留报告内原文摘录后仅重试一次；未改模型、未重复派pair。初始轮只有G有答案、O失败的事实仍见IF-6，不与本轮成功混淆。

最终export（canonical显示路径，读取时映射本worktree）：`/Users/wxl/Projects/pg-agent/prompt-exports/oracle-chat-2026-11-12-094812-v25-m1-864a-80ca5b-3226.md`。

| material claim / 建议 | 来源 | disposition | 核准依据与限度 |
|---|---|---|---|
| outer import已发生exit1、0/8；child正确入口未到达 | O/G | accepted | IF-1原raw、launch和脚本层次；不将outer与child环境混同 |
| marker全等比原允许增长关系更强；0→125若抵达377必拒 | O/G | accepted | IF-2；协调重读deps:56–117、phase_facts:355–405；无当前实测FAIL |
| “新增”是把已有局部全等扩大到全部builder.commands | O | accepted | suite:200、resolutions:72确有旧全等；新增层遍历全部rows，不能说以前从无此检查 |
| 旧两个consumer只检查marker稳定后的引用命令 | O | unresolved | 已确认它们按引用label读取，未在本轮穷尽所有调用时序；不据此宣布旧层通用契约安全 |
| 同一builder先compile再formal，begin不清编译历史 | O列前提待核，G采纳 | accepted | 协调补读tests/test_b1_contracts.py:50–61；phase_facts:762收全部commands；suite既有顺序及IF-2 |
| 377并非已证首停点；到它之前已执行昂贵case/prior | O/G | accepted | phase_facts:849–860先run_prior、live_return，再evaluate；evaluate:759–764先base/input/stable等检查。它早于uncached facts，不早于实际A2/A3执行 |
| 修复只恢复原状态转换、保持schema/不可变字段、合法marker单调及真实树bytes核验 | O/G | accepted | deps:86–117已有完整文件/目录/包集合与marker精确bytes核验；不得仅靠数量摘要或忽略marker |
| helper跨行顺序校验、单模块落点、两个旧consumer是否共用 | O | unresolved | 是尚未实施的设计选择；跨行读取完整性应纳入后续窄设计，不能仅凭Oracle固化新验收规则 |
| 禁止预置假marker、按label豁免、删除编译前缀、回填receipt | O/G | accepted | 均会绕开已查契约或证据链；不是本轮实施行为 |
| 正负控需覆盖合法增长及删除/坏bytes/非法归属/普通文件漂移，helper通过不等于整链通过 | O/G | accepted | 与原verify语义吻合；严格类型/schema、重复/未知名及跨行回退为建议覆盖，尚无执行结果 |
| private入口复发、封印契约未对齐、前置核验接缝是最有证据的技术/流程原因 | O/G | accepted | IF-1/2及hT36/58/83；不扩为所有历史失败或模型退化归因 |
| 首错停与暂停被遵守 | O/G | accepted | IF-1及会话记录；没有据此重启或重试业务 |
| 首次控制失败由授权边界强制导致 | O | unresolved | 没有充分证据证明该因果，不归咎用户授权 |
| 词法释放有改善；顺序compare、快照/deepcopy/join仍有成本；新RSS未知 | O/G | accepted | IF-5；结构成本不是新峰值证据，也不是三套A2同时驻留的证明 |
| inner RSS只统计新命令pgid，不含发起它的worker；不能将worker优化直接等同该门改善 | O | accepted | 协调核process.py:79–104、264–265、305–306；historical R21具体触发层/对象未在本轮重做归因，保持unresolved |
| profile分域排除、A3局部ctime反证成立；A4及其他封印检查尚未验证 | O/G | accepted | IF-3/4；“尚未验证”不等于不存在错误，也不等于当前必败 |
| 当前739不得直接当成已清障的fresh full候选，后续源修必须新身份 | O/G | accepted | 原候选保留；含已证契约不兼容，控制与full均无新通过证据 |
| 外层bootstrap→最小契约修复/正负控→8controls→同候选fresh完整/资源实测 | O/G | accepted | 作为恢复建议，不是本轮执行授权或PASS；均保持原标准 |
| 先对旧739跑controls、前移compile校验、加worker观测点 | O | unresolved | 可选提案，不在本轮执行；需要后续明确范围、现有outer证据口径和源身份影响再决定 |
| 不支持伪造PASS、越权运行或模型退化的当前结论 | O/G | accepted | 仅在已调查末轮范围；不声明全历史绝无问题 |

## Root Cause

1. **最后一次实际失败在私有外层入口。** `D/CONTROL-CONTROLLER.py:3`在bootstrap前导入v25，实际使用script入口；正确的`-c`隔离执行只写在它尚未到达的child启动代码。故出现ModuleNotFoundError、exit1、0/8。这是控制管道没有开始，不是8项控制失败，更不是B1产品差分结果。
2. **另有已证的依赖契约不兼容。** `m1_b1_phase_facts.py:377`把整个before/after全等检查扩到编译命令历史；`m1_a1_deps.py:81–115`明确允许Cargo精确marker单调增长。原probe-metadata真实0→125为合法反例。若新fresh复现它并抵达该检查，必报b1_response_length。它位于昂贵prior完成后的首次facts捕获；更早门仍可能先失败。不能把这个静态结论写成已跑的新FAIL。
3. **反复不能闭环的可证机制是新增辅助代码接合不足。** 私有入口曾被提醒却只修到child层；新封印复述既有依赖规则时扩大了全等适用范围。实施方缺少跨producer/consumer核准，协调流程也未把实际outer argv及合法fresh转换充分纳入前置核验。结果是源码持续换候选、昂贵完整链路尚未形成可验收闭环。并非每次历史失败都是同一个bug，也不能仅凭会话长或修订多断言模型退化。
4. **历史资源失败独立存在，新方案效果未证。** R21采样RSS2747531264超过2GiB并伴cleanup UNKNOWN；本轮无法把它归到某个Python对象。新代码确有释放改善，也仍有重复比较/快照成本。inner命令group RSS与发起worker内存不是同一统计域，不能把worker优化当作该阈值已修复。

## Eliminated Hypotheses

- 864A还在后台工作或Expired就代表崩溃：持久化session为completed；Expired只是旧控制句柄失效。
- prompt-exports因压缩而全部不存在：当前所查新工件物理存在；ignored索引/selection限制不能推出缺失。未为本轮恢复或重压任何包。
- 正确child wrapper证明outer已经正确：实际argv与raw直接反证。
- 只改outer就足以闭环：marker契约不兼容独立存在；其他控制也尚未执行。
- 两个profile SHA不同就是新bug：分域producer/consumer一致，未混比。
- 同mode fchmod必使A3封印失败：目标reader成功分支已有准确ctime例外；仅排除该具体猜测，不证明整个A3/A4封印通过。
- 634MB属于A2、三次compare必同时驻留或新候选必超限：对象/字节口径不支持；新资源结果未知。
- 已发现末轮伪造PASS或越权full/PG：已查记录显示如实停止、保留0/8与UNVERIFIED。不能扩为全历史保证。

## Recommendations

以下均为后续恢复建议，**本轮未实施，开发仍暂停**。

1. 修实际outer入口，显式绑定本物理worktree；核对真实argv与记录一致、导入来源正确。不要从主checkout的venv位置推导源码根。先以无业务执行的窄入口核准发现接线问题，原exit1证据永久保留。
2. 在新增封印层恢复原依赖状态转换语义，保留原verify对路径/包/目录/bytes的完整校验；不可只看数量、忽略marker或预置marker。先覆盖相等、合法增长、删除、错误marker bytes/归属、普通文件漂移等窄正负控；具体helper与跨行设计单独审清，避免扩成新框架。
3. 建立源修后的新候选身份，再执行现有8controls，逐项核真实启动/退出/receipt/清理。helper与8controls是否完整覆盖真实编译命令前缀需明确，不能以controller exit0代替控制通过。
4. 清除前置问题后才进入既定fresh完整验收，资源门、PG串行所有权、完整集合和同候选要求不变。保留所有旧partial；不拼接PASS、不提高RSS限额、不缩减cases、不改原比较器。资源分析先区分outer/worker/inner命令组统计域。
5. A4完整producer/readset及其他未走到的封印分支仍要在后续恢复时核准。本报告已定位具体阻断，不声称穷尽未来所有失败。

## Preventive Measures

- 把实际外层启动命令与child启动命令分别核准；共同入口约定应固定，避免每轮临时脚本重复发明bootstrap。
- 为新增consumer建立简短producer契约对照：字段语义、允许状态转换、哈希域、资源口径。不可把原本只在晚期安全的断言无条件扩到全部历史。
- 在昂贵全量前用小而真实的合法转换见证与负控验证新增层；历史receipt仅作回归输入，不重铸为新候选验收证据。
- 改动前说明要修哪个已证问题、影响哪个候选、何种检查足以解除；一次收敛一个接缝，减少未经核准的新保证与大模块连带修改。
- 协调者同样复核工具可见性和路径映射：searched0/Invalid/Expired各有独立语义。Oracle意见逐项对账，不能把环境猜测、静态可能性或不完整探针当事实。

收尾Git观测：branch `v25/m0-baseline`、HEAD `324ca7396b7f72ce5de8555766162bed618a630f`；4 tracked modified、1390 untracked（含本报告及既有未提交工作），staged diff为0文件。没有清理这些既有改动或历史证据。12个直接子session inventory均completed；调查pair确认其两个探针分别Completed/Cancelled，无遗留调查任务。
