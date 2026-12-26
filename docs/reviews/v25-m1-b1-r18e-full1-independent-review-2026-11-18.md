# v25 M1/B1 r18e FULL1 — independent prelaunch review

Date: 2026-11-18.
Worktree: `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`
Branch / HEAD: `v25/m1-b1-closeout-2026-11-15` / `324ca7396b7f72ce5de8555766162bed618a630f`
Revision `R`: `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r18e-full1-release-01`
Lane `L`: `R/lanes/full1`

**Verdict: FAIL — 当前不得执行 PREPARE。**

**包内部静态检查 PASS；prelaunch 运行准入 FAIL。** 没有发现源码 delta、seal、manifest、递归 pin、relane、validator rebind 或旧证据保留方面的 blocker。阻塞来自当前环境与未修改运行代码的硬契约：设备身份不匹配，以及 reserve 调整后的可用空间不足。

本 review 只读代码和既有证据；未执行 `PREPARE.py`、FULL1、真实 provider/PG、git write，未修改源码或任何旧包，也未重跑无变化源码的长资格测试。`prepare_executed=false`、`full1_executed=false`、`business_acceptance=false`、`b1_acceptance=false`、`m1_complete=false`。

## 1. Blocking findings

### B01 — 当前设备身份不满足 `reserve_same_device`

独立 `stat` 测量：worktree 根和 r18e spec 的当前 `st_dev` 都是 **16777231**；既有资格与未修改代码要求 **16777229**。

- `L/PREPARE.py:107`：`assert ROOT.stat().st_dev==16777229,'reserve_same_device'`。
- `L/ROOT-OWNED-VALIDATION.py:65`：有同样的硬断言。
- r18d 独立 review (b) 和保留资格中的 `external_scope.current_device` 也记录 16777229。

因此当前 PREPARE 会在生成 root release 之前失败。必须由协调者确认是恢复原设备身份，还是针对变化后的设备重新完成相应资格/根绑定并再次独立 review；不得直接改断言、跳过检查或把本静态包检查当作覆盖该契约。

### B02 — reserve 调整后的 start gate 不足

最终审计测量时：

- 原始可用空间：15,524,511,744 B；原始 13 GiB start gate 单看会通过。
- 固定 reserve：2,478,190,592 B。
- reserve 后可用：13,046,321,152 B。
- start gate：13,958,643,712 B。
- **缺口：912,322,560 B**。

`L/PREPARE.py:139` 与 `L/ROOT-OWNED-VALIDATION.py:97` 都要求 reserve 后仍不低于该 start gate。磁盘数值会动态变化，任何后续执行都必须重新实测；本次未清理或删除任何文件，尤其不得借删除旧 run evidence 解除阻塞。

当前没有检测到被禁止的 PG/build 进程。HEAD 和 branch 与指定值一致，但这两项不能抵消 B01/B02。

## 2. Qualified source 与冻结回归

独立逐行读取并重哈希全部 **752** 个 source rows：0 missing、0 size mismatch、0 SHA-256 mismatch、0 重复路径。由 rows 重新 canonicalize 计算的 aggregate 精确等于：

`6c7f57a782131b0538b458f36f17ad51ce089236f55a6a9361a7190fcb42cd2e`

- 沿用 `r18d-source-refresh-01/qualification`；`CANDIDATE-SOURCE.json` 仍为 96,162 B，SHA-256 `62f8624271aae398b52e5a901ab5e08a351eac746e71eeb85231be4c82a0f12c`。
- r18e `source_change` 的 added/changed/removed 均为空；本次磁盘重算也证明当前 rows 与该 qualified source 一致。
- `v25/harness/m1_b1_regression.py` 保持 27,337 B，SHA-256 `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`。
- R4 receipt 仍是 `EXACT_NAMED_FUNCTION_REBIND_ONLY_NOT_R4_SUITE_OR_B1_ACCEPTANCE`，不能解释为 R4 suite 或 B1 acceptance。

保留 qualification 的 12 个文件均在且为 0600。独立递归检查其中 4,570 个 pin occurrences，除 `SOURCE-DELTA.json` 明确记录历史旧字节的两个 `old` rows 外，无 stale/missing/mismatch；这两个例外正是 r18d source delta 的历史输入，不是当前磁盘 pin 错误。

## 3. Seal、manifest 与全部递归 pins

以下值均独立重算并与题设一致：

- `SEAL-R18E.json`：5,575 B，`282c10877b626bb37322ac9e4817ff9ce26669ea8ab62944c5fab4fe7e4be290`。
- `LITERAL-SPEC.json`：138,108 B，`af4963e3ebcb2c3d81c94935a3e402cc3156448ae5ad2e46a35f2f44044c2899`。
- `ROOT-OWNED-VALIDATION.py`：21,653 B，`0a024ffbc2047c837d0521f6d53662fb7c845e4d02e69df03c575234e8148493`。
- `UPSTREAM-INPUTS.json`：3,509 B，`f547be09387b42b13e3a743bf82c739be3935ab52dfaaf15137dd69263909c97`。

具体结果：

- Seal 为 self-excluded 的 **16/16** members；路径集合与 r18e 实际非-seal 文件集合完全相等，size/SHA/mode 全部匹配。
- 新包全部 JSON 中独立遍历得到 **288 pin occurrences、174 个不同 pinned paths**；0 missing、0 size/SHA/mode mismatch。该结果独立复现了协调者的 288-pin 检查，而不是引用其结论。
- `PACKAGE-MANIFEST.json` 为 **26/26**：14 个 `r5-static-v3`、6 个 r18e、6 个 `r17i` 输入。
- `STATIC-READ-PINS.json` 的 `pins` 为 **55**；regression row 保持冻结哈希。
- Acceptance 的 `source_and_validators` 为 **27**，另有 **8 authorities、3 validators、5 recipes**；PREPARE 实际逐行验证的 acceptance rows 是 27 + 8 = **35**。

## 4. 结构性 delta、validator 与未运行状态

对 r18d/r18e JSON 做独立结构重建与逐值比较，而不是只比较构建日志：

- 12 个 lane JSON 文件均可由“绝对路径 relane + 当前内部 pin 刷新 + 声明的少量字段修改”精确解释，没有隐藏 JSON 改动。
- Spec 除 relane/pin 刷新外，仅修改 `status`、`execution_state`、`campaign_retry_of`、`campaign_retry_reason`、`campaign_retry_authority` 五项。
- Validator 与 r18d 相比只有第 52 行变化；内容仅是 r18d→r18e spec 路径和新的 spec pin。该 pin 的 path/size/SHA/mode 与磁盘精确一致。
- `PREPARE.py` 字节不变：19,422 B，`1ae2176bea27c951a7fe3a96413b59f6a241d525dbc86003919408fdd256e54f`。
- 实际有 9 个 lane 文件变化、5 个字节不变；`R18E-DELTA.json` 的 changed 列表与实际 9 项一致。

审计时 r18e 不存在 `run-01`、任何 `preflight-*`、`ROOT-RELEASE.json`、`launch.log` 或 `carrier-01`。`execution_state` 为 `UNRUN; RELEASE_ADMITTED; AWAITING_PREPARE`。owner-home/cache/config/data 均为 0700，且没有文件。

## 5. argv/env/run-path relane 与 retry 证据

Relane 检查通过：

- owner environment 为 14 keys；worker 为 15 keys，仅增加 `V25_B1_GUARDIAN_ROOT`。HOME、三个 XDG 路径均指向 r18e owner-home。
- outer/worker 的 evidence dirs、acceptance 的 guardian/batch/owner、carrier lane、instantiate argv/actual argv tail 均指向 r18e；两个 instantiate tail 都携带当前 carrier/upstream 哈希。
- r18d 绝对路径只出现 5 次，全部位于 `R18E-DELTA.json.parent_evidence`，用于保留旧证据；未混入新 argv/env/run paths。

Retry 字段在 spec、delta、adoption 中均为 bare `r18d-full1-release-01/run-01`，理由均为：

`parent owner/shell terminated during run; guardian aborted at guardian.parent_identity; no gate failure`

旧证据支持“运行被中断、未观察到 gate failure”，不支持业务验收：

- `guardian.parent_identity` / `ContractError` / `b1_resource_monitor_failed`；outer `exit=-15`、`classified_exit=2`。
- `cleanup.all_registered_gone=true`、`cleanup.errors=[]`；无 `batch/result.json`；launcher 为 `b1_guardian_batch_unverified`。
- 23 个 inner terminal records 的结果文件 size/SHA 均匹配：21 个 exit 0，2 个 exit 101。

**非阻塞措辞更正 N01：** 两条 101 不是“被取消的 cargo build”。原始 `compile-checkpoint.json` 明确记录 `cancelled=false`、`timeout=false`、`expected_exit=101`，labels 是 `both-features` 与 `neither-feature`；它们是预期失败的负向编译控制，stderr 也是相应的故意 `compile_error!`。因此交接中的“cancelled”说法不准确，但“未观察到 gate failure”的结论仍成立。外部终止者身份不能由这些记录确定。

保留检查通过：r18d seal 的 16/16 members 仍匹配；r18e delta 所 pin 的旧 seal、ROOT-RELEASE 和三份 guardian terminal records 共 5 项 size/SHA/mode 全部匹配。旧 run-01 当前有 13,570 个文件、941,094,421 B，最大 mtime 早于 r18e 最早文件，未见 r18e 构建后写入迹象。

## 6. PREPARE 与 detached hosting 评估

这些只是**阻塞解除后的执行契约**，本次没有执行：

1. PREPARE 必须从 repo root 使用指定 venv Python、`umask 077`，并完整携带：

   `--root-inputs-sha256 f547be09387b42b13e3a743bf82c739be3935ab52dfaaf15137dd69263909c97`

   交接简写缺少该必需参数。尤其 `L/PREPARE.py:33-42` 先创建下一个 preflight 目录、后检查 argv/hash，所以不能先用缺参命令“试一下”。

2. FULL1 argv 必须为：venv Python、`-I`、`-B`、r18e `ROOT-OWNED-VALIDATION.py`、`--root-release-sha256`、**新 ROOT-RELEASE.json 的实际 SHA-256**、`FULL1_ONLY`。不得复用 r18d 的 root-release hash。

3. macOS 无可用 `setsid` executable；采用 `subprocess.Popen(..., cwd=ROOT, start_new_session=True, close_fds=True, stdin=DEVNULL)`，stdout/stderr 同投到一个 fresh `O_WRONLY|O_CREAT|O_EXCL`、0600 的 `launch.log`，随后立即返回、不 `wait()`，可避免把长期 owner 留在前台工具生命周期。

4. **托管简写还必须显式 `env=spec["environment"]`。** `L/ROOT-OWNED-VALIDATION.py:56` 要求 `dict(os.environ)` 与该 14-key 环境完全相等；仅设置 cwd/detached 参数而继承当前 shell 环境会失败。

Disposable probe 记录为 PPID 1、PID=PGID=SID=10596；当前该 PID 已不存在。这支持 detached 机制本身可行，但不证明 FULL1、B1 或当前运行准入。托管方案在补齐 exact env 后静态可行，B01/B02 解除前不得使用。

## 7. 非阻塞说明与审计工件

- **N02 — inherited labels：** root/upstream 中继承的 acceptance 字段是 sealed inputs，不是本 review 的验收，也不是 B1 runtime acceptance。
- JSON 结论：`docs/reviews/v25-m1-b1-r18e-full1-independent-review-2026-11-18.json`，SHA-256 `1b490c1dff042e2d011f5e03f47d08fca8f12920c60a7b710de4647ce59f08d6`。
- 私有可复跑审计：`prompt-exports/v25-r18e-independent-review-20261118-01/AUDIT-R18E.py`。
- 首轮内部迭代保留为同目录 `AUDIT-RESULT-01.json`；其中修正了“不存在的 probe PID 使 `ps` 返回 1”的审计误报。最终 FAIL 不依赖该误报，而依赖上述两个实测准入 blocker。

**最终判定：FAIL。** 包内部静态一致性通过，但 B01 设备身份和 B02 reserve 后空间两项运行准入 blocker 未解除。不得据此启动 PREPARE/FULL1，更不得宣称 B1 acceptance。
