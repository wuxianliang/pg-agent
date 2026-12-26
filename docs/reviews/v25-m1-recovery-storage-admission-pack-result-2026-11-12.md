# v25 M1 recovery storage admission pack result — 2026-11-12

状态：**MANAGER_PACK_COMPLETED_ROOT_INDEPENDENT_AUDIT_UNRUN**。用户更新授权后，七个精确旧根由原 manager 创建 g0001；每包完整压缩流/逐文件bytes/tar metadata/exactset及源当前before/after稳定核验完成、写verified之后，才由原manager删除展开本体。manager实际exit0、stderr0、reaped/groupgone、cleanup[]。**root独立全流审计仍UNRUN，本agent没有替root执行或接受。** B1 UNVERIFIED、M1 INCOMPLETE；没有测试/controls/freeze/B1Inputs.capture/PG/Cargo/provider/restore/Git写入。

ROOT=`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；E=`ROOT/prompt-exports/v25-m1-recovery-storage-admission-pack-20261112-01`。资格与闭包报告：`docs/reviews/v25-m1-recovery-storage-admission-qualification-2026-11-12.md`；最终manager前冻结的该报告SHA在 `E/quiet-window-frozen.json`。仅新增这两份公开报告及E；其他公开文档、协调log、源码/规范/catalog/external binding只读。

## 资格、barrier及实际执行

RepoPrompt实际绑定、branch、HEAD与用户指定吻合。完整资格及历史引用/原manager规则见资格报告；不是从catalog名称零命中直接推导可删除。额外实际完整核82590个旧sealed普通文件bytes/size及所核非device metadata；七根无外部/跨根hardlink。当前external两scope路径集合和R1/R2冻结/前后/predecessor实际readset不要求七根继续展开；保留被旧launcher/审计/manifest引用的全部历史bytes。root和actors均已停止读写/监视、External Completed/无FROZEN、PG NONE，是用户明确确认；本agent结束七根资格读取后冻结no-reader barrier。七次lsof均exit1/stdout0/stderr0，ps执行匹配为空，全部已reap/groupgone；raw和command/spawn记录在E。时点观察不冒充永久独占锁。

- `E/qualification-evidence.json`：22805bytes，SHA `d0eda418c8a1f97898b2ef5362ce2d3cbd655cad40bc80f9e7668cb011cc088a`。
- `E/quiet-window-frozen.json`：405259bytes，SHA `50e7a000a05c82c873bc73d7cee87591db49cea1974cd9cdb5ca4e9c0a6a4096`，manager前已O_EXCL/fsync发布；绑定精确argv、资格报告、manager/audit/工具、guard/owner、清场、原archive1208文件metadata及用户静默确认。
- 原manager 13352bytes/SHA `f1cb27403cc01c37a41ee7f62be9d44d5b0ed61fe591892172d3e23008bd91b9`；原audit4722bytes/SHA `dae84d3d8e0f327d5b28af4c728f7a9017a64b91267099689a667594e2268e8a`。前后均未变。
- 使用原storage task `execute.py` 的 `sha/write/gone/run` 函数原样抽取复用（来源SHA `OWNER-REUSE.json`记录），总1800s、manager240s；child在Darwin sandbox中deny network、deny所有其他写入，只允许精确七源及archive根和/dev/null；监视/有限wait/reap/group cleanup owner在guard外。没有改原产品owner的8GiB/2GiB/32MiB规则。该存储owner不提供产品Guardian连续RSS/scratch/free采样；不能据此授产品资源PASS。

实际外层入口为批准venv的 `python -I -B E/READY.py`，实际exec session65084最终exit0。READY冻结barrier后调用原有限storage owner，owner实际child argv如下（换行仅展示同一argv）：

```text
/usr/bin/sandbox-exec -f /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-storage-admission-pack-20261112-01/MANAGER-GUARD.sb
 /Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py pack
 v25-m1-b1-pgnum-mutant-targeted-20261112-01
 v25-m1-a4-full-archive-resume-20261111-01
 v25-m1-b1-clippy13-compile-only-20261111-01
 v25-m1-b1-jobs-nested-cleanup-compile-only-20261111-01
 v25-m1-b1-executor-compile-only-20261111-02
 v25-m1-b1-review-repair-compile-only-20261111-01
 v25-m1-b1-executor-compile-only-20261111-01
```

完整实际argv亦保存在 `E/manager.command.json`。cwd=ROOT，干净env只有PATH及PYTHONDONTWRITEBYTECODE；无PG/provider变量。manager child PID/PGID **80763/80763**，start/end ns `1794478034169950000` / `1794478114748820000`，实耗 **80.578870s**，exit0、timeout=false、leader_reaped=true、group_gone=true、group_cleanup=[]。`manager.spawn.json`记录真实birth ps及argv/env/cwd，birth观察exit0。stdout2364bytes/SHA `5845956eb3c97afde704d87b9b413b289af72203603871f82dab9a83c15fd5cd`；stderr0/SHA `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`。这是顶层guard/manager捕获文件；未另截取manager内部每次zstd raw stderr，不扩张此证据范围。无manager失败、重试或手工删除。

## 本次新代次

全部在 `ROOT/prompt-exports-archives/<完整scope>.g0001.{tar.zst,manifest.jsonl,verified.json,receipt.json}`；七根开始均无旧代次。原包、manifest、receipt从未覆盖；原archive根1208个既有文件size/device/inode/ctime/mtime/mode/allocated前后吻合（不冒充重新全hash旧包）。所有新artifact0600，E全部目录0700/文件0600。

下表P=pgnum-mutant-targeted，A=A4failed01，C=clippy13，J=jobs-nested-cleanup，E2=executor02，R=review-repair，E1=executor01，完整名称以实际argv为准。

| scope | entries | archive logical bytes | archive SHA256 |
|---|---:|---:|---|
| P | 17910 | 271339078 | `6fd5acc500f5269b44227a3a011d7fb6351f658eeb23cea2fa5a18e35bef4a55` |
| A | 17344 | 196203313 | `13c40f3a0704fcc9d2b7bb4af46ed8b7c9ff5c47b8327b938fde8fb2888f2a2d` |
| C | 13958 | 69068248 | `c14bc252b15acb2813b437e7ce3a13e2db963cf1bd3efcd52822a5439a6b49b4` |
| J | 13885 | 68658172 | `14d7204fb22cd2522aad8557457aa78c84841817ca9bb315b3501334aaa6b7fa` |
| E2 | 13858 | 68623931 | `b16dc3afa3b6af2fba8ff47a9a8b8c63790d0cd7bcf5c4cea9a0aad01c4b9db4` |
| R | 13798 | 61635263 | `ecce97490a7986e0b03072696c837a1f345decd1b3b923983ec6c21c69141b96` |
| E1 | 12393 | 49073651 | `5f297702cbc641e62032859647e887e7fd3a419c3e7fc08d73b21ffeaa7f68c2` |

| scope | manifest SHA256 | receipt SHA256 |
|---|---|---|
| P | `b566742d4e3db266c4cbfa018edd11468460b14f81b26f1b2dc0bec0d9eae255` | `1aca2c27b16f89fe61a7fc5f15313acb527acd4c0a4889855030de160fd35926` |
| A | `963d5a9e3a9f51880b1bf873966fed132a0e009cb7591eccc982b6849f44f945` | `1bbd128a995ba5bcb3ca3115f5148492fda29c653a9e1a29c052d4dc634331e8` |
| C | `5e62ef9b82756a5191632764d756f2375cacd978e66829014a3c1d7df7677466` | `a1bb0b6327815cb5981c22c2e9c66a1f1037c8d003b7d936e3221cd572a6f9d9` |
| J | `e86d11ee1e7b95d8d0205cd56ba88fae51a72ceea20a4ecb75d2bc89555954fb` | `f7d9992cb0f7c81687265a8c0c90f2e4a8bc7dbead1e5591807ae5ef9ff54b16` |
| E2 | `c4aa5b5b07afd6e4bebbc7b105c452f8a8b5103cb1eef58e1e290c1884e1ec7d` | `1cbb5292c54eda1a39a690ef6815c41799c058acd00834b1b9ed132b73acb879` |
| R | `b6fd3f7c0df7e96660a1a75b03b712e42d1c3035cebd5cddac56f56ffbd8252e` | `d9ff2af066f147878c439ae69caafd8e76cff94b0433a1203e666eed2487e4f3` |
| E1 | `16aaaee0923bf3f763e13a3ac5999f3ee8f458817c1aa08b5d5d2f3d66a872ef` | `35b601be096e04aabe188f1be188b6f01c18583032b83e9f189010754d10a577` |

新archive SHA在本交付中来自manager已完整验证的receipt；本agent没有把再次完整核压缩流算成root独立审计。manifest/verified/receipt本agent另读bytes SHA，verified字段与receipt逐项一致；所有七源均lexists=false。每artifact当前device/inode/ctime/mtime/allocated、verified SHA、原root逐路径身份在manifest和 `E/maintenance-result.json` 保存；其23089bytes/SHA **`97efa8a851fce9bfa6aa3d49847e31e46948775d8fccd93cd16a2d05bf34e546`**。不restore、不伪装原inode继续存在。原FAIL/abort/COMPONENT_ONLY/A4failed01/PG handback保留；历史严格元数据审计需未来restore mapping，不能直接套新inode或修改旧结果。

## 空间与保护面

- 七根unique allocated合计 **4100464640bytes**；新archive/manifest/verified/receipt合计allocated **828207104bytes**；归档artifact口径净额 **3272257536bytes**。扣结果快照时private evidence733184bytes，净额 **3271524352bytes**（约3.05GiB）。该数尚未扣后续UNRUN审计交接脚本、公开报告、最终measurement的小量分配，最终另记terminal measurement。
- manager前实际free **6946856960bytes**，manager后 **12293931008bytes**；同窗增量5347074048bytes与allocated净额不同，且pack前观测还曾为9113313280bytes。系统/APFS同时活动明显，不能把全部free增量归因本任务。
- manager后narrow **8589934592**通过，full start **13958643712**仍差 **1664712704bytes**；后续只读快照free **11190771712bytes**，对应full缺口 **2767872000bytes**。**full尚未恢复准入，root实际启动narrow/full均须重测，不沿用本报告数值。** manager原归档保护512MiB未改，产品8/13GiB未降低；低于产品floor时只做已授权存储维护，没有启动产品测试。
- st_blocks不能保证APFS extent独占释放或快照回收；同根内部hardlink会使manager逐路径source_allocated重复计数，本报告采用资格调查的唯一inode总额。tar独立普通路径恢复不承诺hardlink拓扑；符号链接不跟随。
- manager/audit/plan/policy/catalog/coordinationlog/identity源码/批准工具的绑定SHA维护前后相等。原archive既有1208文件metadata未变；当前external目录没有被打开或写入，八链及受保护p0/a2/a3/R2历史probe/PASS04/active recovery roots都未pack。原四个已pack full未重做。没有改.gitignore、任何source/spec或Git状态。
- native stdlib按source manifest展开并逐bytes重算742行（无project import、不是产品validator），aggregate仍 **`f2788163e9b4d03ac5b15e46d581ebffb06338bf5945965448dc8d2789cc8447`**；每文件读取前后size/inode/ctime/mtime稳定。`NATIVE-SOURCE-WITNESS.json`239bytes/SHA `556f616dd3cc9145e362171a0a1007da906a7c748c235e51525ac72e4af91bab`。

七根外只读metadata候选已在资格报告登记；全部未获本次pack资格或授权，尤其driver-parity compile是受保护R2历史probe。不因full缺口擅自扩scope或清理其他workspace/venv/cache。

## 交给root的独立全stream审计（UNRUN）

**没有执行下列命令，也没有创建 `E/root-independent-audit/`。** root先review/pin后只运行一次；失败原地停，不重试。

```text
cwd: /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B \
 prompt-exports/v25-m1-recovery-storage-admission-pack-20261112-01/ROOT-AUDIT-ONCE.py \
 75dfd79762df64b5148be1da8a6ba3499e4758d71a0e9aa78ad5e6f720f13178
```

交接 pins：`ROOT-AUDIT-PINS.json`23942bytes/SHA `75dfd79762df64b5148be1da8a6ba3499e4758d71a0e9aa78ad5e6f720f13178`；child `ROOT-AUDIT.py`5307bytes/SHA `b6f9109260a36d10a6a3639aa8c06ceab90d04911246f74e9683e82ee7e81ec2`；runner `ROOT-AUDIT-ONCE.py`2461bytes/SHA `03b9be8f6792a8f2f9ce9900a8f32fa9acf000438a71ff6fbc9bae164ddb7a9d`。原audit逐receipt循环SHA **`1ebd3f0ae7d702bdce70c177a3e28d0decb2e26977fcbb91f6e7cd94cb4ce87e`**，从原`for rp,r in receipts:`到`counts=dict(`前原样抽取，不修改逐字验证逻辑。

child只选择pins中的七个g0001 receipt，重新计算archive/manifest SHA，完整zstd流逐文件bytes/size/type/mode/uid/gid/ns-mtime/linktarget/exactset，另核verified/receipt相等、source缺席、artifact0600、旧archivemetadata/资格root当前历史身份和allocated counts。xattrs由manifest SHA及manager源稳定性绑定，不宣称tar自身独证xattrs。没有全仓入口的旧280集合/空root断言和rmdir，无restore/删文件。该代码仅AST语法解析，行为UNRUN。

runner在guard外调用**原** `owned_b1_command`，child guard禁止网络及除新audit目录外写入；free≥8GiB方能建新的EvidenceStore目录，保持原240s/2GiB/32MiB及原连续采样/有限清理，不降低floor。真实argv/env/cwd、ownerPIDPGID、原spawn/terminal/raw/cleanup将写新 `E/root-independent-audit/`；成功输出 `ROOT-INDEPENDENT-AUDIT.json`及`ASSESSMENT.json`。argv中的pins SHA同时约束源helper/guard、实际七包及原owner/common等输入；root仍须检查其当前身份及自己实际执行后的exit/raw/cleanup，不能把本交付的UNRUN当作接受。

本报告收尾后的实际free、private allocated净回收、两份公开报告SHA、总耗时及UNRUN确认，以另行O_EXCL写入的 `E/terminal-measurement.json` 为准；该记录不修改本报告或原receipt。

本agent的七根读取/pack已结束；root可进入独立audit阶段。业务actors仍应等待该audit接受与新资源测量后，由协调者单独调度；本报告不自动恢复controls或full。
