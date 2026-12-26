# v25 R1 entry boundary repair preflight — 2026-11-12

**CANDIDATE FROZEN；scope review UNRESOLVED；controls NOT_RUN。** 本交付只含 implementation/static parsing 与边界审查准备。协调者将另派 fresh peer，直接读物理文件完成一次独立限定 source review，再另行决定是否放行一次 fresh R1 batch。本文不授权执行，不授 R1/B1 PASS；B1 UNVERIFIED、M1 INCOMPLETE。封存 entry-01 的 740/700c 候选失败及 failed-delivery integrity audit 均不转成新候选行为证据。

物理根 R：
`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`

新私有根 P：`R/prompt-exports/v25-m1-recovery-r1-entry-20261112-02`。原 `r1-entry-20261112-01` 整树、报告、manifest/raw 与诊断均只读；没有修改计划或历史输入。读了恢复计划的 R1 入口、执行资源、独立验收条款及封存失败/诊断；诊断实核 SHA256 `3462f74a0c7bffa488bfc9fc620ae14e013858a079bf49a4cc758c688e0aa24f`，计划 `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6`，失败报告 `94f2b134923a90a1ae082bb6af4a09dc0359453d02238f5b22fdfb652413b3a0`。

## 冻结身份与精确改动

| 对象 | SHA256 / 范围 |
|---|---|
| 新 source aggregate | `191a43c6afd21f2b793208cef28180fb75fd297e3a8019012c6a64f209095bff`，740 files |
| P/FROZEN-CANDIDATE.json | `b32ab5c5015fd8520261e42209f6146803172ffa2f7930d34c7539d0d926e193`，source740 / readset768 |
| P/ENTRY-BOUNDARY.patch | `7fbdabf3971af0295ebb1e544026bfdea0533aa1c22686c76ae91d274ef53198` |
| v25/harness/m1_b1_outer.py | `855c1763a86b8d8224f09e60e791d85d1807925cc357ea76627ed3fc5022a71a` |
| v25/tests/test_b1_recovery_controls.py | `b6d038906d71505a34184907091c42763f17aa73da6972a8837f15d4d14d921b` |
| 固定 ENTRY_BOOTSTRAP / P/BOOTSTRAP.py | `525bb4cd926b5f07ba19a38baf253d73ad7d75d1841df89e023f8f31f27fca4e` |
| 未改原 m1_b1_process.py | `833cc26ef9f1e5b1af7d5e5e05005ca63830e904a881a18228e42075fdd6fdc3` |

source 相对封存失败候选精确 changed 为上述两个源码路径，0 added / 0 removed；其余738 source rows bytes/size/SHA 相同。`SOURCE-CANDIDATE.json` 保存完整新740行；`FAILED-CANDIDATE.json` 是原 before 快照等字节副本，不把旧 source/行为结果归一化成当前结果。旧 aggregate `700c49c6516d552aff7614eb5c91a386cc0afb1b9d81f03ea99d54b09476785c` 仅作失败输入身份。

outer 仅改 ENTRY_BOOTSTRAP 内的私有根与 pure-entry spawn audit 边界：PS 仅允许 host recovery 的原 argv+env；host recovery 只允原 guard 前缀的 pure controller；controller 只允批准 Python 的 pure worker，复用 OS guard 继承；worker 不获 child capability。其余 outer imports、全部顶层函数/类源码 body（包括 entry_argv、worker_entry_argv、Guardian、BSDInfo、process_identity、require_outer、admitted_argv、register_spawn、register_fixture_runtime）以及从 entry_argv 起的整个文件后缀逐字相同。原 owner、guard、admit、ledger、资源与 cleanup 实现无修改。`BODY-PRESERVATION.json` 列逐 body 摘要。

test 保留原 CASES/REASONS AST、mutate/environment/imports/budget/store/project/check body；改变 owner 入口与 worker 测试分组/输出归属，增加 host 后置核验与 frozen identity 检查。原正/负 case 的含义、full worker argv/import 检查、独立 globals、私有 payload 不注册项目模块、零业务 spawn audit 保持。两个私有 CONTROL payload 与 entry-01 等字节，只在新路径复制，不复制或改写历史业务 worker body。未执行 full worker main、Guardian/admit、B1Inputs.capture 或 external verifier。

runtime 读集由原 admission33（outer 为授权变化）与当前740 source、批准解释器、具名新 bootstrap/controller/worker/RUN/SOURCE-CANDIDATE/READSET-ADMISSION，以及封存失败报告、诊断、旧 manifest 的并集组成，768行完整 size/SHA/device/inode/mode/mtime/ctime/uid/gid/xattrs。RUN 在首次项目 import 前按外置 SHA pin 核 frozen JSON 和全部 input bytes，随后 source exact-set/runtime snapshot 验 metadata/xattrs；driver 在首个控制前再次要求 snapshot=FROZEN，全部结束后 before=after=FROZEN。FROZEN 自身由 argv 外置 pin，避免自引用；P 的交付集合由 DELIVERY-MANIFEST 外置绑定。静态制作使用 stdlib AST/文本/哈希/只读 metadata，不 import 或执行项目代码。

## 边界所有权与 guard 路径

原失败路径：host RUN+owner → **guard 内 recovery driver+owner** → intended 第二层 guarded controller+owner → intended worker。driver 原 PS 已失败，controller 没有 bootstrap；第二层 sandbox 能否成功应用没有证据。

新候选路径：

```text
host RUN.py + 原 finite owner（guard外，driver≤240s）
  → 批准 Python -I -S -B -c BOOTSTRAP（recovery host supervisor，guard外）
    + 每 controller 一个原 finite owner（PS在guard外，整组≤15s）
      → sandbox-exec -p ORIGINAL_PROFILE
        → 真 controller entry（PID=PGID=G）
          → 批准 Python -I -S -B -c BOOTSTRAP / 原负控向量
            → 真 worker entry（PPID=controller，PGID=G，继承有效guard）
```

recovery 是 host orchestration，仍经原 root/payload/interpreter/flags/bootstrap/pure audit 资格验证；真正的 controller 与 worker execution payload 均受原有效 policy。controller 用原 guarded_command 实际加 guard；worker 复用 `network_guard.py:probe_guard` 已有 `descendants_inherit` 合同，**不重套 sandbox-exec，不假定未验证的第二层应用可用**。worker COMMAND 记录 actual bare-Python argv、`INHERIT_ORIGINAL_FROM_CONTROLLER`、原 policy SHA、reapplied_guard=false、controller/host identity；bootstrap 的实际 PPID/PGID/argv/cwd/env 与 controller 原 guarded launch 交叉核准。这里是继承合同及实际路径绑定，不是本轮新 canary/独立 kernel-policy 实测。原 policy bytes 无尾LF，SHA `9c5b74ccb7b1548dff667033de6f0b70fd71aa836247c164b64ba8bfdaeb4a3b`：

```text
(version 1)
(allow default)
(deny network*)
```

必要的窄测试 wrapper/group 变化：controller 不再调用 original owner/PS；`shared_worker` 只直接 Popen 一个冻结 worker，start_new_session=False，无 setsid/setpgid/process_group，stdin=DEVNULL，stdout/stderr=None 继承 host 原 owner 的 pipes。有限 wait≤15s，成功路径直接 wait/reap worker。host 原 owner 以 controller G 覆盖两层的组 RSS/输出/TERM/KILL/group-GONE；controller 和 worker **共享更紧的15s总窗**。任何 post-spawn 证据/identity/wait 失败令 controller 失败，由仍在 host 的原 owner 完成 G；guard 内不另做可能自杀的 killpg。worker WAIT 明确是 `PENDING_HOST_OWNER_TERMINAL`，不伪造独立 owner terminal。只有 host original terminal 返回且 cleanup 全合格，才写 worker assessment 并链接 shared-group cleanup。

RUN 的原 owner 负责 driver 自身组；controller 的新组由 driver-side 原 owner 负责，不能把它谎称为 RUN 的同 PGID 后代。成功证明须逐 descendant 检查：controller bootstrap PID=PGID 对原 spawn，PPID=host driver；worker bootstrap PID 对 SPAWN/WAIT，PPID=controller，bootstrap/实时 getpgid/WAIT 三处 PGID=G，birth非零；两层均有完整实际 argv/cwd/clean env。worker audit 不允 child，controller audit 仅单个 pure child，PS helper 仅 host 原 owner。保留原“不能穷尽任意 native fork/setsid/reparent 或 owner 不可捕获死亡”的限度；采样 RSS 非硬分配上限，短命 child 不保证恰被 PS 时点采到，不凭此虚报连续逐进程峰值。

输出也归同一 owner：controller 先 flush observed/validated，两者之后才 spawn；worker 所有 raw 进入原 owner pipes；wait/reap 后 controller 才输出 complete。host 核 controller-positive/worker-positive 的6个顺序事件、worker-negative的4个、controller-negative的1个。保留原完整合并 stdout/stderr；worker stdout 另存的是精确连续中间 slice，携 offset/size/SHA，**不是独立 worker capture**。worker stderr 归属依赖冻结 controller 保持 silent 及严格完整 reason 比较；host原始 stderr始终保留。无第二私有输出管道、无 communicate/无隐藏缓冲来绕过32MiB原 drain。重复保存的 raw 仍计入 aggregate output/private 预算。

## 一次限定 scope review/reconciliation

**Oracle reconciliation：完成0 lanes。** claude-opus-5-5 与 gpt-6.1-sol-xhigh 均在 pre-send 因两个旧选集路径缓存错误失败，没有读到候选、没有 source opinion。共4次发送尝试（两个group各一次续接），全部为同一边界 review 的传输恢复；已按协调者指令停止重试，不诊断或修复 Oracle。`REVIEW-REQUEST-ABORTED.md` 保留首次工具原始 auto-export；`REVIEW-FAILURE-RECEIPTS.json` 逐 attempt 保留 group/chat/model/provider/status/code 与精确返回 error text（后者为 tool receipt 字段转录，不冒充新模型意见）。Oracle 无 material source claim 可接受或拒绝；其独立 review 可用性 **unresolved**。协调者 fresh peer 将直接读取物理文件完成该边界审查；不是控制执行授权。

| material claim / 来源 | 本轮静态核对 | disposition |
|---|---|---|
| 原 PS 需要 host-side / 封存诊断 | 原 owner body/hash 未改；RUN 与 recovery host 均不加 sandbox，guarded payload不调用PS | accepted，静态接合设计；行为待测 |
| 第二层 sandbox 未证明 / 协调者 | worker继承已生效的controller guard，记录实际继承路径，未以第二个前缀当证明 | accepted，待fresh peer核准合同复用 |
| shared PGID 必须覆盖真实 descendant / 实施静态审查 | no new session/group；bootstrap+SPAWN+WAIT+host-terminal的交叉核验已写入 | accepted，运行事实NOT_RUN |
| 共享输出不能绕过原上限 / 实施静态审查 | stdout/stderr直接继承原owner两pipe；无独立capture/buffer；slice有显式来源 | accepted，运行事实NOT_RUN |
| post-spawn/timeout 不丢 cleanup / 实施静态审查 | controller异常退出仍在G；原owner原finally/finish_group覆盖G，未本地killpg或忽略monitor失败 | accepted，运行事实NOT_RUN |
| 原18例/资格/零业务/非完整验收 / AST及源码对照 | CASES/REASONS/mutate保留，精确18 tuple断言；正控仍真controller→worker；success固定exit2 | accepted，0例运行，不授PASS |
| 独立新scope source review / 两个Oracle lanes | 全部pre-send failure；无有效意见 | unresolved，协调者fresh peer待办 |

以上是限定边界的实施者静态核对，不冒充独立 review；整个 scope review 状态继续 UNRESOLVED。没有重做一般 B1/API/历史调查。

## 未来唯一 fresh control 命令与证据合同（本轮未执行）

先由协调者完成 fresh peer 边界 review，核这份新 source/readset/patch SHA，再另行正式 dispatch；开始时重新实核 free≥8589934592 bytes。存储维护19952D77已终态、free14141710336 bytes是协调者消息事实，本轮没有读取其归档四目录或宣称整个 prompt-exports 稳定。

cwd 固定为 R，exact launcher argv：

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -S -B \
  /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-r1-entry-20261112-02/RUN.py \
  /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d \
  b32ab5c5015fd8520261e42209f6146803172ffa2f7930d34c7539d0d926e193
```

`FUTURE-CONTROL-CONTRACT.json` 保存完整 driver argv（含 frozen bootstrap bytes）、cwd、原18 layer/case tuple、预期退出/guard/资源/证据合同。P/driver-01 与 P/run-01 必须 fresh，存在即拒绝，无 retry。launcher目标exit0只表示其核过entry子集；driver仍exit2/INCOMPLETE，b1_acceptance/qualified_seal/m1_complete均false。任何失败保留原raw/partial/terminal，不换监视器、不跳采样、不忽略PS失败、不改guard、不运行fallback。

资源：每 controller+worker shared group≤15s；RUN driver owner≤240s；总deadline≤1800s且driver不重置延长；private<128MiB；aggregate output≤32MiB；原owner单command output≤32MiB；组 sampled RSS≤2GiB；PS≤2s/sample0.5s；free≥8GiB；原TERM grace1s、KILL/reap/GONE规则均保持。环境 allowlist 新建私有HOME/XDG/config/cache/data/tmp、固定PATH/LANG/LC_ALL、offline/no-bytecode与单一deadline，不继承PG/provider凭据。PG_owner=NONE。

原18行依旧 controller/worker × positive、wrong-root、missing-root、bad-sha、bad-size、argv-permutation、script-bootstrap、c-script-args、missing-flags。必须完整记录 launcher/driver及每层 actual argv/cwd/env、实际PID/PPID/PGID/birth、root/payload/import/globals/spawn审计、正0/负64及精确reason、零业务、raw size/SHA、原owner samples/resource/monitor/errors、leader/worker reap及GONE/cleanup_errors[]、before=FROZEN=after。控制前异常也不得填PASS；每个worker cleanup须链接其host原terminal，不当成独立进程组。协调独立验收记录自己的实际命令、exit/stderr/PID-PGID/reap/group/errors，不能沿用原失败/诊断/audit0或本轮静态解析结果。

## 封存与限制

P/IMMUTABLE-BEFORE.json 与 IMMUTABLE-AFTER.json 核对原entry-01整树精确路径集合及每项bytes/SHA（文件）、mode/device/inode/uid/gid/size/mtime/ctime；另覆盖原失败报告/诊断/计划。`IMMUTABLE-CHECK.json` 记录逐项相等。该整树比较不外推未记录的xattrs；runtime具名768读集另有完整xattrs身份。P/DELIVERY-MANIFEST.json 绑定本新包完整文件/目录集合（唯一self exclusion是manifest）及两个源码、本文；manifest自身SHA在最终交付外置给出。

工具异常如实保留：最初 functions.exec 不暴露 RepoPrompt 方法，TypeError无写；Oracle自动export意外落在本worktree的prompt-exports顶层，已将该唯一新工具文件原样移到P/REVIEW-REQUEST-ABORTED.md，首次按工具返回的logical main路径查找失败后按实际worktree路径移入；没有改其他树。所有解析/冻结命令均只运行静态stdlib程序，没有import项目或spawn test/control/probe child。没有Cargo/PG/provider/full/capture/restore/pack/Git写入，没有暂存、提交、push，也没有里程碑完成声明。

交还两个源码路径与新P的write ownership；停在本预检，等协调者 fresh peer review 与下一次独立派工。review UNRESOLVED，controls NOT_RUN。
