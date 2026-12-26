# v25 M1 recovery R1 — failed entry delivery（2026-11-12）

**状态：R1 FAIL，未 release；B1 UNVERIFIED、M1 INCOMPLETE。** 首次运行在第一个 controller 的原 finite-owner 监视中失败，已停止。实际 recovery exit1，不伪装成成功子集的 exit2/INCOMPLETE。18 个计划 layer/case 中仅启动第一个 controller 正控，完成0个；没有 controller bootstrap 输出、没有启动 worker、没有产生 `run-01/RESULT.json`。未 retry、未执行诊断 child、R2、原八 controls、Cargo、PG、provider、full、restore/pack 或 Git 写命令。后续诊断由协调者另行负责。

私有交付根（下文 P）：

`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-r1-entry-20261112-01`

## 1. 开工绑定与当前候选

开工时 RepoPrompt binding 与物理 shell 独立核对一致：root 为上述 worktree；binding `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；branch `v25/m0-baseline`；HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。没有切分支、暂存、提交或推送。R0 无 upstream 的事实不作为本次技术阻断。

| 绑定输入 | bytes / SHA256 |
|---|---|
| recovery plan | 100229 / `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6` |
| R0 result | 25000 / `1dcad1e48ad8cec5429309d0d82bcba0a88a1d9d5c90e5bb67189a041f16ec94` |
| historical/current baseline739 aggregate | `8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd` |
| 本次740文件候选 aggregate | `700c49c6516d552aff7614eb5c91a386cc0afb1b9d81f03ea99d54b09476785c` |
| 当前 outer.py SHA256 | `1400b6879d8cfcabae64bd72ebedb4547b19766145074000c8b64c06428fab6a` |
| 当前 recovery test SHA256 | `298ce3f8b3a8fedf6af098bcbe78269561c657db631ef13ada6e771e3da68022` |

`SOURCE-BASELINE.json` 保存739 rows及 aggregate。`SOURCE-DELTA.json` 精确为新增 `v25/tests/test_b1_recovery_controls.py`、修改 `v25/harness/m1_b1_outer.py`，0 removed。没有其他 source/spec 改动。当前 candidate source 和762条实际读集的 size/SHA/stat/uid/gid/xattrs 在 `run-01/CANDIDATE-BEFORE.json` 与 `CANDIDATE-FAILED-AFTER.json` **完全相同**。后者373382 bytes，SHA256 `8b94a7a64659b60b917450ae4d10ed3ec3ea0bdfe1239381891fa6da0f332ee8`。这些是失败候选的身份与稳定性证明，不是行为 PASS。

R0 admission33条读集保存在 `READSET-ADMISSION.json`。执行前重新核只读行的全部已登记字段；唯一授权 outer 源修另由新候选冻结。原计划与R0报告SHA单独绑定，动态协调/存储/诊断报告不进入本次 source aggregate。历史 controller failure、stderr/stdout与旧私有输入保持，只读集 before/after 也覆盖这些材料。

## 2. 实施范围与证明边界

outer 仅新增固定 stdlib `ENTRY_BOOTSTRAP`、`entry_argv()`、`worker_entry_argv()`，并把原 main 的真实 worker argv 构造接到该 seam。bootstrap 在首次项目 import 前核显式物理根、批准解释器、逐层 `-I -S -B`、payload size/SHA；随后以独立 globals 执行 payload。私有脚本不注册为项目模块。纯入口另设有界 Python process audit 限制，允许具名纯 child 与原 `/bin/ps` helper，拒绝业务 spawn；该限制不改 full/admission 的路径。

新 recovery test 的设计覆盖 controller/worker 两层各9例：positive、wrong-root、missing-root、bad-sha、bad-size、argv-permutation、script-bootstrap、c-script-args、missing-flags。负控父测试要求准确64退出和指定 stderr reason、无 payload 执行。完整真实 full-worker vector 有逐项断言，但只作 argv/import 检查；不调用其 main。成功子集固定 exit2/INCOMPLETE，不产生 B1 acceptance。

这些控制的 controller/worker 断言本次均未完成，不能声称通过。只有 recovery 驱动自身 bootstrap 的 observed/validated 原始事件实际存在：显式根、自身payload size/SHA、解释器flags与首次项目 import 前空项目模块表。实际 full worker、Guardian/admit handshake、负控分类、层级 import 与 globals/spawn 审计均未获得运行资格证明。

`outer-before.py`、`OUTER-ENTRY.patch`、`STATIC-CHECKS.json` 保存对照。完整 Guardian 类及原 `BSDInfo/process_identity/require_outer/admitted_argv/register_spawn/register_fixture_runtime` AST、原 imports 保持；原 `m1_b1_process.py`、`m1_b1_admit.py`、资源和cleanup规则未改。未 monkeypatch external verifier，未调用 `B1Inputs.capture()`。

## 3. 唯一实际运行与原始失败

实际启动命令：

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -S -B prompt-exports/v25-m1-recovery-r1-entry-20261112-01/RUN.py /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
```

工具执行 session61304 最终 exit1。`RUN.py` 的原 owner 捕获 recovery 驱动 exit1、stderr0（SHA256为空流 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`）；驱动 stdout 最后一个事件准确为 `{"b1_acceptance":false,"reason":"r1_owner_failed","result_exit":1,"status":"FAIL"}`，之前两行是完整 bootstrap observed/validated。

| 层 | 实际事实 |
|---|---|
| 外部 RUN.py launcher | PID80912，进程身份见 `driver-01/LAUNCH.json`；原 owner 在 OS guard 外 |
| recovery 驱动 | PID/PGID80976，birth `[1794460786,10889]`；位于第一层 sandbox；其自身原 inner owner 也在这层 guard 内 |
| 首个 controller target | spawn PID/observed PGID80983；intended 第二层 sandbox；exit=-15；stdout=0、stderr=0；bootstrap event=0；birth **NOT_CAPTURED** |
| 失败监视 | `resource_reason=b1_resource_monitor_failed`；`monitor_failure={"error_class":"PermissionError","operation":"ps.spawn"}`；成功控制监视样本0 |
| control cleanup | leader_reaped=true，group_observation=GONE，group_gone=true，TERM requested=true，cleanup_errors=[] |
| driver cleanup | leader_reaped=true，group_observation=GONE，group_gone=true，cleanup_errors=[] |

原始证据精确位于：

- `driver-01/LAUNCH.json`：完整第一层 actual argv、内联 bootstrap、cwd、清洗后的 effective env、launcher身份。
- `driver-01/stdout`、`stderr`、`TERMINAL.json`、`ASSESSMENT.json`及 `owner/*`：实际驱动raw、退出、原owner原始证据。
- `run-01/controller-positive-command/COMMAND.json`：完整第二层 actual argv、bootstrap、cwd、env及guard SHA。
- 同目录 `stdout`、`stderr`、`TERMINAL.json`及 `owner/*`：实际失败、spawn/observed PGID、abort、reap/group/signal/cleanup原始记录。
- `FAILED-RUN-ANALYSIS.json`、`ERROR-PROVENANCE.json`、`RUNTIME-SUMMARY.json`：明确区分观测与静态推导。

`RUN.py` elapsed=1,732,081,208ns；首控制 owner elapsed=88,094,167ns。driver有4个原样本，采样峰值 group RSS=253624320 bytes，最低 free=10129817600 bytes。child15s、总1800s、private128MiB、output32MiB、run free8GiB未放宽；wrapper driver额外收紧为240s。失败后只做静态封存，没有据后续消失回填 cleanup。

## 4. ps.spawn、环境与 guard 嵌套：已知及未知

原 `ps_snapshot()` 固定调用（由被冻结源码精确推导；不是成功观察到的 monitor child argv）：

```text
argv = ['/bin/ps', '-axo', 'pid=,ppid=,pgid=,rss=']
env  = {'PATH':'/usr/bin:/bin', 'LANG':'C'}
stdin=DEVNULL; stdout=PIPE; stderr=STDOUT
cwd  = 未设置，继承 recovery 驱动 cwd，即 P
```

`FAILED-RUN-ANALYSIS.json` 的 `monitor_cwd` 字段误用了 intended controller 的 cwd（`P/run-01`）；该字段静态纠正为 **P**，以原 `ps_snapshot()` 无cwd参数及 `driver-01/LAUNCH.json` 为准。原分析文件不覆盖；本段明确记录勘误。intended controller cwd仍为 `P/run-01`，与monitor owner不同。

spawn 本身抛异常，没有 monitor child stdout/stderr 可补录。**原始 errno、filename、exception text 全部 NOT_CAPTURED**：原 `MonitorFailure` 仅保留 operation/error_class，原 `failure()` 也只序列化这两项；本次没有修改它们，原异常对象已不在。`ERROR-PROVENANCE.json` 保存完整原函数原文及准确缺口。`PermissionError` 不等于已记录 `errno=EPERM`；不能回填错误码或字符串。

批准的原 guard bytes 为（无尾LF）：

```text
(version 1)
(allow default)
(deny network*)
```

原 `network_guard.guarded_command()` 通过 `/usr/bin/sandbox-exec -p <上述内联bytes> ...` 传递，**原来没有 profile 文件路径**。本次等字节副本为 `P/OS-GUARD-PROFILE.sb`；其SHA及原guard源码身份见 `FAILED-RUN-ANALYSIS.json`。控制环境由 allowlist 新建：私有 HOME/XDG/config/cache/data/tmp、固定 PATH/LANG/LC_ALL、四个 offline/no-bytecode变量及单一有限deadline；未继承 PG/provider秘密。每层完整 effective env 保存在对应 launch/command JSON；不以旧失败的未捕获环境代替。

新嵌套的准确关系：

```text
RUN.py + original owner（guard外）
  -> sandbox-exec -p ORIGINAL_PROFILE
       -> approved Python -I -S -B -c BOOTSTRAP（recovery test + original owner）
            -> sandbox-exec -p ORIGINAL_PROFILE
                 -> approved Python -I -S -B -c BOOTSTRAP（controller target）
            -> 原 owner 尝试 /bin/ps（同样继承第一层 guard）=> PermissionError
```

历史 controller 本身未套这层 guard；它只包装后续控制 child。新 wrapper 把 recovery monitor owner 也放进了第一层 sandbox，这是明确的入口集成差异。只读 stat 另见 `/bin/ps` mode04755。它们提供最小静态疑点，**不证明实际 errno、系统拒绝机制、第二层 sandbox 已建立或平台能力缺失**。本次 Python audit hook 也存在；未执行额外probe来排除其影响或给出根因。协调者应区分 integration regression 与平台资格缺失，R1对此保持 unresolved。

## 5. 一次有界 review 与义务 disposition

**Oracle reconciliation：** GPT完成同一scope的代码review；Opus路线返回502，未完成，不构成支持/反对意见。首次请求选集缓存缺新文件，GPT未做代码判断；随后在同一review continuation提供完整74417-byte原/current附件。没有重启review或重复一般审查。

完整逐claim对账见 `SCOPE-REVIEW-RECONCILIATION.md`（SHA256 `a120e43b791230bf303827b53a28cec8dec6dfe1e66d8bb302448b78f774671f`）。GPT四项finding均 accepted：禁止recovery CLI绕过bootstrap、验证admission pins、实核零business spawn、断言完整真实worker argv。对应源修已做一次，随后唯一运行失败；controller/worker动态证明均未完成。review的静态原owner保留与exit2子集边界意见 accepted；缺运行证据/device UNBOUND等限制 accepted，不转成PASS。missing Opus opinion与实际monitor失败继续显式保留。

| R1义务 | disposition / 证据限度 |
|---|---|
| root/binding/branch/HEAD、规范/R0/baseline身份 | 绑定完成，见§1及私有开工快照 |
| 固定stdlib bootstrap、实际root与payload校验 | 实现；仅recovery驱动实际validated，controller/worker未验收 |
| controller/worker真实argv/import/flags/globals | 实现及静态对照；运行未完成，OPEN |
| 错root/缺root/SHA/size/排列/script/-c/flags精确负控与零业务child | 计划18行；0完成，OPEN；不能以literal零计数授资格 |
| 原guard、finite owner、清洗env、有限资源 | 保留；首次原monitor失败，guard层次集成UNRESOLVED |
| raw退出、PID/PGID、reap/group/cleanup | 已保留实际数据；controller birth及原errno/filename/text缺失明确UNVERIFIED |
| 当前source/readset before=after | 740 source/762 readset完全相同；不替代行为验收 |
| 原历史失败、external device与后续阶段 | 原失败保留；device UNBOUND；R2–R5/八controls/full未放行 |
| 协调独立验收 | 未执行；只交付独立audit代码/可复现命令；不得记 actual0/stderr0/groupgone |

## 6. Index异常与其他限制

开工 staged diff为空，保存完整porcelain及1668条 `ls-files --stage -z`。封存发现 raw index漂移：

- before：196329 bytes，SHA256 `f8fa702ec5360a8e51005f282c0ebd2a8bbb1c17225e259c06f0d170a4d86347`，inode218625701。
- after：196497 bytes，SHA256 `8b7471e23bb8099210b7dc43c63e94a8ad668f9bf34e72bf4a8d020c140e0685`，inode218710535；mtime `2026-11-12T05:13:32.676775+00:00`。
- 只读解析当前v2 index并核其SHA1校验和，与开工保存的全部entry比对：**1668条 path/mode/object/stage完全相同，0 added/removed，无entry staging变化**。完整结果 `INDEX-AFTER.json`。

没有调用Git mutation；曾请求RepoPrompt的只读diff审查artifact，另有协调并发活动。raw-index漂移来源未归属，不推定由哪一方引起，也不声称index原bytes未变。本次未尝试修复或恢复index。

工具/封存限制另如实保留：最初批量调用未暴露RepoPrompt方法报TypeError，无写入；一次无变化edit被拒；初始metadata脚本遇到本Python无 `os.listxattr`，此前只创建了新root与 `SOURCE-BASELINE.json`，随后登记于 `ADMISSION-OBSERVATION.json`；正式readset使用原Darwin ABI取xattrs。封存对index完全不变的首次断言失败后，只读解析得到上述entry相等、raw漂移结论。没有把这些错误算作业务控制通过。

协调者先前只读观测 free11186728960 bytes满足8GiB窄门槛，但低于full起步13958643712 bytes；实际本次启动前复核亦满足窄门槛。**FULL-START-FREE-13GIB** 保持后续具名前置条件；没有archive/storage mutation来改变条件。旧device绑定 **B1-EXTERNAL-DEVICE-REBIND-20261112 UNBOUND** 仍阻断capture/full，不由本入口补丁解除。

## 7. 精确交付与协调者独立审计命令

最终 `P/DELIVERY-MANIFEST.json` 以O_EXCL创建，逐项列出本新私有root的所有文件path/size/SHA及目录集合，唯一self exclusion为manifest自身；另外绑定两个当前源码与本文的size/SHA。manifest SHA随最终交付另报，避免自包含hash环。原始run-01、driver-01保持原样，没有重命名、覆盖、修补raw或生成替代PASS receipt。

审计代码只做读取，不import项目、不spawn控制，不调用capture/verifier/full。它重算source exact-set/aggregate、读集metadata/xattrs、manifest精确集合、原owner AST保全及失败raw/terminal/guard nesting。audit0仅表示**失败交付完整性**，不授R1/B1 PASS。`AUDIT-LAUNCH.py` 为协调者提供独立原finite owner：owner在guard外，仅无spawn的audit child使用原guard，记录协调者自己的argv/cwd/env/raw/exit/PID-PGID/birth/reap/group/cleanup。

| 未执行的审计工件 | bytes / SHA256 |
|---|---|
| `AUDIT.py` | 10262 / `f661361bf4c55ae1219a3532bd91c1a7543af7f2d88624b9ba9da2603cf73fbc` |
| `AUDIT-LAUNCH.py` | 3242 / `940daea929bb86a9f5963889b63fab12ee9092a056da68e9e95878568277e6f6` |

协调者在其独立审计授权下执行以下一次命令（implementation未执行，禁止写回已封存P）：

```bash
R1_ROOT='/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d'
R1_PACKAGE="$R1_ROOT/prompt-exports/v25-m1-recovery-r1-entry-20261112-01"
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -S -B "$R1_PACKAGE/AUDIT-LAUNCH.py" \
  --root "$R1_ROOT" --package "$R1_PACKAGE" \
  --evidence-dir "$R1_ROOT/prompt-exports/v25-m1-recovery-r1-independent-audit-20261112-01"
```

该fresh evidence目录已存在时应拒绝，不覆盖；审计失败不触发R1重跑。协调独立审计实际退出/stderr/cleanup当前均 **NOT_RUN**，不虚填0。协调者已另派只读诊断62584A4C，范围与证据不并入本次失败控制或本文的执行结论；本交付不等待、不读取其演进产物，不授任何后续执行。

最终交还两个源码路径和全部R1写ownership。SQL_LOAD_ORDER=N/A（无新增SQL）。本次无milestone完成，不提交、不推送；停在失败R1，后续诊断及再次派工由协调者决定。
