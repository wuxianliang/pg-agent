# v25 R1 frozen boundary repair — independent source review（2026-11-12）

**结论：发现一项 P1 边界许可问题；当前冻结候选不建议直接排程 fresh R1 controls batch。** 先由协调者对账 F1 并闭合纯入口 child 许可，再绑定修正后的新候选，方可决定是否另行授权一次 fresh batch。本报告不授权执行，不授 R1 release/PASS；controls NOT_RUN，B1 UNVERIFIED，M1 INCOMPLETE。

本次为一次限定、独立、只读 SOURCE REVIEW。没有调用 Oracle、委派、执行测试/探针/controller、项目代码或静态校验脚本，没有 Cargo/PG/provider/capture/pack/restore/Git 操作；唯一写入为本文。曾尝试批量分派只读 RepoPrompt 调用，工具方法未暴露而返回 TypeError；随后直接使用 RepoPrompt read/search，未产生文件写入或任何测试执行。没有诊断 Oracle/传输基础设施，也没有把原失败或诊断结果转换成新候选行为证据。

## 1. 物理范围、身份与证据来源

实际读取由 RepoPrompt 的 session-bound worktree resolver 指向以下物理根 R；各次读取回执均显示同一 worktree binding，未读取 main checkout 的同名源码：

`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

私有候选根 P：`R/prompt-exports/v25-m1-recovery-r1-entry-20261112-02`。

| 精确审查身份 | SHA256 / 范围 |
|---|---|
| 主源码 `v25/harness/m1_b1_outer.py` | `855c1763a86b8d8224f09e60e791d85d1807925cc357ea76627ed3fc5022a71a` |
| 主源码 `v25/tests/test_b1_recovery_controls.py` | `b6d038906d71505a34184907091c42763f17aa73da6972a8837f15d4d14d921b` |
| `P/FROZEN-CANDIDATE.json` | `b32ab5c5015fd8520261e42209f6146803172ffa2f7930d34c7539d0d926e193` |
| 新 source aggregate | `191a43c6afd21f2b793208cef28180fb75fd297e3a8019012c6a64f209095bff`，740 files |
| `P/ENTRY-BOUNDARY.patch`，preflight 绑定值 | `7fbdabf3971af0295ebb1e544026bfdea0533aa1c22686c76ae91d274ef53198` |
| 固定 bootstrap，preflight 绑定值 | `525bb4cd926b5f07ba19a38baf253d73ad7d75d1841df89e023f8f31f27fca4e` |
| 原 finite owner，preflight/历史报告绑定值 | `833cc26ef9f1e5b1af7d5e5e05005ca63830e904a881a18228e42075fdd6fdc3` |

前三项实际 SHA、durable root/binding/branch/HEAD 一致性由协调者在派工前独立核实，是本次身份前提；本次没有执行哈希程序重新认证它们，也未展开完整 740 source/768 readset。直接完整阅读了两份主源码、边界 patch、RUN.py、BODY-PRESERVATION.json、FUTURE-CONTROL-CONTRACT.json 和两个三行 CONTROL payload；按需读取 preflight、封存失败报告、monitor diagnosis、计划 §3.3.1，以及原 owner、guard 和 snapshot 所用身份函数。其他源码仅作这些接合的依赖语义核对，不作一般历史/API 审查。没有读取归档树。

## 2. Findings

### F1 — P1：新 controller→worker 许可并未限定实际执行的是 bootstrap

位置：`v25/harness/m1_b1_outer.py:108` 的新增 bare-Python controller 分支，及同文件 `:113`–`:116` 的 `code_ok / script_ok / payload_ok`。现有拒绝见证仅为 `v25/tests/test_b1_recovery_controls.py:306`–`:315` 的直接 `/bin/false`。

`script_ok` 只要求冻结 `BOOTSTRAP.py` 的路径出现在 `target` 任意位置，并核该文件 hash；不要求它是 Python 实际执行的脚本。`payload_ok` 又把缺少 `--payload` 视为可接受。因此在 controller layer，下列**仅作源码推演、未执行**的 argv 会被该 hook 记为 `pure-child` 并允许 Popen：

```text
[APPROVED_PYTHON, '-I', '-S', '-B', '-c', BUSINESS_CODE,
 str(private / 'BOOTSTRAP.py')]
```

这里 `BUSINESS_CODE` 表示任意 Python 代码，例如调用 subprocess 的业务代码。判定过程是：新增 `:108` 分支选中 target；`code_ok=false`，但 bootstrap 文件等字节使 `script_ok=true`，没有 `--payload` 使 `payload_ok=true`，最终 `child=true`。Python 实际执行 BUSINESS_CODE，末尾冻结路径只是该代码的参数；bootstrap 不执行，新的子解释器也没有安装此 Python audit hook。它仍继承 OS network guard，但该 guard 的 `(allow default)` 加网络拒绝并不禁止本地业务进程。因而“该 hook 只授纯入口 child 能力”的强声明不成立。另有同类限定缺口：`code_ok` 本身不把已批准 bootstrap 的 layer/entry-only 参数约束为本次固定控制向量。

这是对**本次新增 bare-Python 边界复用的许可谓词**的审查，不展开旧 recovery 分支的一般安全审计。源码位置允许的能力与冻结调用者实际会做什么必须分开：当前已读 `shared_worker()` 确实只构造原九种向量，host 也会核实际 argv/事件，未发现当前固定正常路径主动构造上述 argv；因此本 finding **不声称当前 frozen batch 已执行业务 child，亦不声称该偏离可以通过现有 host assessment**。但冻结调用者和事后严格比对不能把这个过宽许可等同为用户要求的“无 business-spawn capability”。直接拒绝 `/bin/false` 的见证也没有覆盖借批准解释器进入的这条许可。

**最小修正：** 在原 stdlib bootstrap 的同一许可点，把允许集合收紧到具名 controller/worker 的实际 bootstrap 调用及原九种正负控向量。必须按 Python 实际执行位置判别 `-c` 与 script-bootstrap；不能用任意 argv 成员出现的 bootstrap 路径作为 script 授权。缺 payload、缺 flags 等例外只匹配既定负控的完整形状；不得允许改变 layer/entry-only 尾部获得无 audit 的子解释器。保留原 CASES/REASONS、guard、owner 和所有既定负控，不用删负控或只改声明闭合。修正后重新绑定两源码/bootstrap/source/readset/future command 身份，由协调者核准；本次没有实施或运行该修正。

未识别第二项需要更改源码的实质 finding。以下 accepted 为限定静态判断，不是运行通过结论。

## 3. Material claims 对账

| Claim / 来源 | 独立审读 disposition 与依据 |
|---|---|
| 修复是 host owner / guarded target 的窄边界调整，原 Guardian/admit/ledger 不改 | **accepted（结构）。** patch 的 outer 变化限定 ENTRY_BOOTSTRAP 内 private root 与 audit 分支；完整当前 outer 的 entry_argv 起后缀仍包含原 Guardian、admit request/ACK、birth、ledger 与 cleanup 路径。BODY-PRESERVATION 给出逐 body 摘要。本次未重新计算全体 before/after bytes，不能把这些工件升级为独立全树完整性审计。 |
| PS 留在 guard 外，controller/worker 不再拥有监视器 | **accepted（静态接合）。** RUN.py:54 使用原 owner 启动未加 sandbox 的 recovery；test execute():130 使用原 owner 在 host 启动 guarded controller；shared_worker():204 只启动 worker，不调用 owner/PS。原诊断的 guard外可用/guard内 errno1 是历史实测，未在新候选重测。 |
| worker 继承原有效 guard，无第二次 sandbox 应用 | **accepted（合同与路径）。** 原 guarded_command 仍生成同一 deny-network policy，profile SHA `9c5b74ccb7b1548dff667033de6f0b70fd71aa836247c164b64ba8bfdaeb4a3b`；controller 实际命令有原前缀，worker 用 bare 批准 Python。network_guard.py:86 起存在真实 Python descendant canary 路径，`:111` 声明 descendants_inherit。该继承模型适用于当前 fork/exec 路径；本次未执行 canary，不能宣称本轮独立 kernel-policy attestation 或六语言资格。 |
| audit 只允许纯入口 child、没有 business-spawn capability | **rejected（强能力声明），见 F1。** worker layer 的普通 Python spawn 拒绝分支保留，当前冻结调用者的固定 argv 路径受后置检查；新增 controller 许可仍过宽，不能用零计数字面量或 `/bin/false` 单一拒绝见证替代。 |
| 显式 root/payload/flags/import/globals/full worker argv 保持 | **accepted（实现）。** outer:38–85 在项目 import 前记录实际 orig_argv/cwd/env/解释器/flags/进程，逐项核 root、payload stat/size/SHA；独立 namespace 不把私有 payload 注册成项目模块。test:275 起核 globals、真实 outer/worker import 来源，逐项断言真实 full worker vector，但不调用 full main。运行事实 **unresolved / NOT_RUN**。 |
| 原 18 layer/case、准确 reason、正0/负64、子集 exit2/INCOMPLETE 保持 | **accepted（静态语义）。** CASES/REASONS/mutate 与 patch 前定义相同；execute/assess_shared_worker 核精确 stderr 和事件数，worker 负控经正 controller 发出，worker WAIT 要求64而 controller 在正确捕获后0。run:420 断言原18 tuple；结果固定 INCOMPLETE/exit2、三项 acceptance/seal/complete=false。最外 RUN 的 exit0只指该子集核对。没有一例已在本审查运行。 |
| shared PGID 对真实 descendant 有交叉证据 | **accepted（待产证据的约束）。** shared_worker 不设置 session/group；controller PID=PGID、PPID=host；worker 的 bootstrap PID/PPID/非零 birth、SPAWN getpgid、WAIT shared_pgid 与 host controller identity 在 :236–245 交叉检查，actual argv/cwd/env 也核。RUN 的 driver group 与 controller group 独立，未冒称同组。实际数值 **unresolved / NOT_RUN**。 |
| worker wait/reap、异常与整组 cleanup 有界 | **accepted（正常与可捕获失败路径）。** worker wait(timeout=15) 后记录直接 reap；controller+worker 同受 host owner 的15s窗、pipe drain、TERM/KILL、leader wait、group观察。post-spawn 的 SPAWN写入/getpgid/wait/后置检查异常会使 controller 失败，原 owner 仍收尾 G；失败路径没有直接 worker-reap证明时不得填 worker_reaped=true。host 不可能 wait 一个已被重新托管的孙进程，整组 GONE 也不等同于它取得了该 worker 的 wait status。owner/host不可捕获死亡与任意原生逃逸不在此保证内。 |
| stdout/stderr slice 来源明确，无绕过原 drain 的私有 pipe | **accepted。** shared_worker stdout/stderr=None 直接继承原 owner 两 pipe，无 communicate/worker capture；controller前两事件 flush 后才 spawn，worker wait 后才最后输出 complete。host 严核6/4/1事件及 raw stderr，保存完整 host raw；worker stdout 是 lines[2:-1] 连续 slice，offset/size/SHA 与非独立capture标记明确。stderr归属依赖冻结 controller 保持 silent 与精确 reason，不是独立 worker stderr采集。复制 raw 仍被 budget 计入 aggregate output/private。 |
| 原有限资源与 owner failure 不被忽略 | **accepted（源码）。** m1_b1_process 的 PS/sample/有限drain/异常finally/abort-state/TERM/KILL/reap/GONE逻辑未替换；test:134 起拒绝 timeout/cancel/resource/monitor/terminal证据错误及 cleanup非全绿。15s shared组、240s driver、1800s继承deadline、32MiB drain/aggregate output、128MiB private、8GiB free、2GiB sampled RSS 保留；没有把 sampled RSS说成硬分配上限。 |
| fresh 命令不会把 incomplete/失败/持久candidate漂移误判为本子集成功 | **accepted（固定源码与固定命令范围）。** RUN:22–31 在首次项目 import 前用外置 argv SHA pin 核 frozen 与全部读集 bytes；:39 比较完整 snapshot。driver控制前 snapshot=FROZEN，结束before=after；RUN再核 after=外置pin对应原frozen。已存在 driver-01/run-01 即拒绝；准确18 tuple、RESULT子集字段、实际exit2/stderr0、原owner/cleanup全绿均为 passed 的条件。缺 RESULT、缺行、意外退出、monitor失败或后置漂移不成立。此判断不表示 F1获准，也不保证任意瞬时并发篡改的连续检测。 |
| 两个 Oracle lanes 提供了候选意见 | **rejected（若作此解读）。** preflight明确0 lanes完成、均pre-send失败，没有可对账的模型source意见；本次独立意见仅来自上述直接源码阅读。基础设施原因不在本次任务中调查。 |

## 4. 排程判断与未闭合证明

**当前冻结身份：不建议排程。** F1 是明确许可约束与能力声明不一致，协调者应先对账并闭合；不能把本报告记成 scope review 无 finding 或 R1 release。修正后的身份不是本次这三个冻结 SHA，必须重新外置绑定，不能静默覆盖后沿用本文的 reviewed-hash 声明。

F1 闭合、协调者完成 reconciliation/新身份核准后，其他已读边界设计未显示需要改 guard、替换监视器或重做一般准备的静态阻断；可由协调者另行决定**仅一次 fresh R1-entry controls batch**。这只是排程建议的条件，不是本次执行授权。启动仍须当时复核 free≥8589934592 bytes、fresh路径与原有限资源，不使用历史 free 数值替代；不得 retry/fallback、跳采样或忽略 PS 失败。

未来行为证据仍全部待取得：两层真实 bootstrap/flags/argv/import/globals、原18例精确reason与零业务结果、worker实际 guard继承路径/PGID/birth/WAIT、原owner samples及原始输出、leader/worker收尾与groupGONE/cleanup_errors[]、完整before=FROZEN=after。源码审读不能补录这些数值，不能证明第二层 sandbox 应用，也不能穷尽 native fork/setsid/reparent、owner不可捕获死亡或采样间内存峰值。原entry-01失败、原controller birth/errno缺口与旧独立 integrity audit0原样保留；后续 external device/full资源阻断、原八controls和完整运行时验收均未解除。

本次停在 review 交付。未改源码、私有包、原报告或计划；未暂存、提交、push，未把任何里程碑标为完成。
