# v25 M1 recovery storage admission qualification — 2026-11-12

状态：**SEVEN_SCOPES_ELIGIBLE_FOR_AUTHORIZED_MANAGER_PACK；不是产品验收。** 初始任务仅准只读 proposal、未获 pack；用户随后明确授权本 agent 作为唯一 archive owner，在完成资格、闭包和清场后 pack 下表七根，无须再次询问。此报告不授权七根外的 pack，也不授 controls/full/PG/Git。实际执行及独立审计交接另见 `v25-m1-recovery-storage-admission-pack-result-2026-11-12.md`。

ROOT=`/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`；E=`ROOT/prompt-exports/v25-m1-recovery-storage-admission-pack-20261112-01`。RepoPrompt `manage_worktree show @current` 核 binding `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`、branch `v25/m0-baseline`、HEAD `324ca7396b7f72ce5de8555766162bed618a630f` 全吻合。指定共同源码742 / `f2788163e9b4d03ac5b15e46d581ebffb06338bf5945965448dc8d2789cc8447` 是协调者已发布的输入 pin，本任务不改源码。没有调用真实 B1Inputs.capture。

## 权威及工具资格

已读冻结 recovery plan §3.14/§3.15、archive policy、协调记录最后 storage/joint barrier 内容和先前四根维护结果。只追加本报告及本次独立执行报告；原计划、协调记录、catalog、external binding、R1/R2/R3 工件、旧公开报告只读。

| 输入 | bytes | SHA256 |
|---|---:|---|
| recovery plan | 100229 | `8065e5cb5e82f8cd39e08129b653b07ba3bc957884d0009765394361753640e6` |
| archive policy | 7161 | `6406e1946e09142f7effca838a5a5fcc3a3876a1e442f32e25b5de6858f0f9c6` |
| coordinator log（本轮观测） | 40744 | `b5174d8b44082ddc53659421f4d9e809c35fea613407a55635f7330cf437df14` |
| original manager | 13352 | `f1cb27403cc01c37a41ee7f62be9d44d5b0ed61fe591892172d3e23008bd91b9` |
| original independent audit | 4722 | `dae84d3d8e0f327d5b28af4c728f7a9017a64b91267099689a667594e2268e8a` |
| initial snapshot | 11348 | `881cbcf1518b82e530a2f0f7811e582cdda537ecc1d9ff79ff227394804f8dbd` |
| current catalog | 87520 | `c9ca87f054d85e78c9464b9f84c160872f224a07163970c18e54c14b4df46b47` |

原 manager 源码 `safe_name/descendants/metadata/stable/verify/pack` 已实际读取。`pack(name)` 不要求 name 属于 initial snapshot；它要求单一安全顶层名及实际存在的源，扫描普通文件/目录/符号链接，拒 special，代次遇任意 `.gNNNN.*` 即递增。policy 明确允许新产生证据根按同样方法归档。因此七根均未列原280条不是阻断，不修改 initial snapshot。七根当前均无 `.g*` 工件，预计生成 g0001；实际代次必须由 manager 再确认。原 audit 全仓入口含原280集合、展开根为空及末尾 rmdir，**不能整脚本运行**；root 独立审计必须仅复用其原逐 receipt 完整流循环，选本轮精确 pins。

## 逐 scope 决定与保留证据

全部路径在 `ROOT/prompt-exports/`。下表 allocated 是按唯一 `(device,inode)` 的 st_blocks×512；logical 是所有文件路径 bytes，内部 hardlink 会重复计入 logical。七根之间无共享 inode；逐根普通文件内部出现数等于 st_nlink，无外部 hardlink；未跟随符号链接。所有内容整体保留，不挑删 target/cache/raw/失败记录。

| scope | unique allocated bytes | files / dirs / symlink | 决定及历史终态 |
|---|---:|---|---|
| `v25-m1-b1-clippy13-compile-only-20261111-01` | 408240128 | 11232 / 2726 / 0 | eligible；FAIL_NOT_COMPILED，outer1，reaped/GONE/all_registered_gone/errors[] |
| `v25-m1-b1-jobs-nested-cleanup-compile-only-20261111-01` | 407121920 | 11159 / 2726 / 0 | eligible；FAIL_NOT_COMPILED，outer1，同上 |
| `v25-m1-b1-executor-compile-only-20261111-02` | 406822912 | 11132 / 2726 / 0 | eligible；outer1，同上；无独立 COMPLETED，不虚构 |
| `v25-m1-b1-review-repair-compile-only-20261111-01` | 381829120 | 11071 / 2727 / 0 | eligible；outer−9、原 TERM/KILL/abort 保留，最终 reaped/GONE/all_registered_gone/errors[] |
| `v25-m1-b1-executor-compile-only-20261111-01` | 320356352 | 9831 / 2562 / 0 | eligible；outer1、reaped/GONE/all_registered_gone/errors[]；无独立 COMPLETED |
| `v25-m1-b1-pgnum-mutant-targeted-20261112-01` | 1246244864 | 14750 / 3160 / 0 | eligible；R21_REAL_COMPONENT_EVIDENCE_NOT_B1_ACCEPTANCE、outer0、32组历史 GONE、PG NOT_GRANTED/NOT_STARTED |
| `v25-m1-a4-full-archive-resume-20261111-01` | 929849344 | 13421 / 3922 / 1 | eligible；失败27/43；closeout controller1/all_owned_groups_gone/no_pg；协调者历史确认 PG RETURNED。不是 A4 PASS04 |

总 unique allocated **4100464640 bytes**；六个 B1 根内部 hardlink inode 数依次18/18/18/18/1/31。原 manager 把每个普通路径独立存 tar regular member，恢复时不承诺保留 hardlink 拓扑；bytes、路径、权限、owner、mtime、xattrs 和旧逐路径身份会保留。A4 的符号链接不解引用，完整保存 link target。

已额外完整核原 sealed 普通文件 bytes/size，以及原记录有的 inode/ctime/mtime/mode/uid/gid，而非只读 terminal。共82590个旧 sealed 普通文件：B1六根 manifest 自身分别按其原 self-exclusion处理；A4只核其四scope manifest中的 OUT，17466全scope不冒充本次全核。六个 B1 manifest 和 A4 OUT 均为完整文件集合；A4 OUT exactset（含目录/链接）吻合。全部上述普通文件非device字段相等；B1历史16777226→当前16777233、A4历史16777229→当前16777233的device差异如实登记，不称历史完整 metadata 相等。原 xattrs 未在这次 sealed 比对中另作历史逐行比较；未来 manager 会读取当前 xattrs并进行当前前后稳定核验。

| 原 sealed manifest（B1 为根内 EXACT-MANIFEST.json；A4 为 closeout-01/artifact-manifest-final.json） | bytes / SHA256 |
|---|---|
| clippy13 | 5505428 / `30bf08f375d8adbd5276b853602937a9038cbe5d755beb3c4e76392c8f9492ca` |
| jobs-nested-cleanup | 5475116 / `b82ce39081b82c64ebb3987e02afd9017edd77f101c9da98159400c6f33aa68b` |
| executor02 | 5710601 / `d0cc2726c3b340721d04ab6146d5b530a71d0c98c0af610b6af0ec9282316bf3` |
| review-repair | 5440923 / `4e16ed512392703a0a3adcf7b499ffad86f378f48d50faf1492a105c6b023975` |
| executor01 | 5126652 / `937c75437b3a8963872ae77687aa71fe9b64874a2904c0c7e4810b2bc87f353f` |
| pgnum-targeted | 5687497 / `376f77006752aae0d8eeab44b6104ccd4f5fb815981e82e6351c7b6d53e0fe79` |
| A4 closeout01 | 6197184 / `c05376c36cfe96fb3f77b29936f77f57dc3df326364c058a33f6574a484156a4` |

详细原 path/size/SHA/真实当前身份、数量及门槛保存在 `E/qualification-evidence.json`，22805bytes / SHA `d0eda418c8a1f97898b2ef5362ce2d3cbd655cad40bc80f9e7668cb011cc088a`。qualification 实际 child PID/PGID78908、exit0、24.576028s、stderr0、reaped/groupgone/cleanup[]；raw及实际argv/cwd/birth存 `qualification.*`。

## 引用与 readset 闭包

**零名称命中只是线索；资格依赖 consumer 实际如何读取。** 已读 `m1_b1_identity.py` 原/opt-in两分支以及 R1 entry05 audit、R2 entry03 AUDIT-CHECKS/META-v3 的真实读取规则：

- 当前 catalog 八个 packages（七个 B1 prep/source/rebase/caller/leaf及p0）经 manifest→restore→epoch records，此外 extra_files 和 transition 1443 rows；opt-in declaration必须严格保持同样 transition/epoch path exactset。实际解析原 transition全部 JSON string leaves及catalog，七名均零，包含253非package行。其2898 epoch rows（2261files/637dirs）也在原 transition对象内，不只是八个 package 名。
- 不打开当前 external writer 目录；使用已冻结 static result 记载的 declaration pin4670303bytes/SHA `9780e2de3a603abaac108cfeb475c1ece7746fb5900ecf0d5b63ced5310f4dab` 及源码强制 exact-set 同构，证明上述路径集合结论。**这不是当次1443+2898 metadata/bytes qualification，也不证明当前 declaration自身未漂移**；那是停在free_floor前的另一个任务。未运行 external_identity/B1Inputs.capture、未复核压缩输入流、未改原八链。
- 实际解析 R1/R2全部679份JSON，七名零命中；包括entry05 frozen773、immutable383及R2 entry03 frozen892/immutable1597，和封存前后/旧entry predecessor。已核当前两份 frozen 不 pin worktree根、prompt-exports根或archive根的共同父目录 metadata。R2 `previous_paths()`只枚举R1 01–05、R2 01/02及具名review docs；原 predecessor校验只追这些精确记录。R2 audit额外读取历史dependency probe属于被保护的driver-parity compile root，不在七根。本任务未执行这些旧审计，也不修改它们。
- 补充 bounded control-document 搜索：本worktree内17758文件、1269169127bytes；跳过 p0/a2/a3/PASS04/当前external目录和batch/home/target/registry等payload目录；只读不跟symlink、单文件≤32MiB。发现七根incoming文档数21/18/28/28/11/20/29。此搜索不是全仓引用不存在证明，不能替代上述消费规则。

已核的关键 incoming chain 是**历史保存或审计引用**：executor integration `CANDIDATE-AND-COMPILE-MANIFEST-REFERENCES.json` 指向executor01/02原 manifests；`EXECUTION-DEPENDENCIES.json` 把它们标作 retained_new_batch_roots，却把实际external_readset列为另外14根。jobs repair `OLD-FAILURE-AND-DIAGNOSIS-PRESERVATION.json` 指向review-repair旧manifest；clippy repair `ORIGINAL-FAILURES-AT-SEAL.json` 指向jobs旧manifest及clippy stderr；driver-parity repair `BASELINE-REFERENCES.json` 指向clippy13旧manifest。pgnum被其launcher、旧R21 core/artifact独立审计和已packed PGNUM-control launcher记录引用；A4被closeout-01的artifact manifest和旧full01审计引用。这些记录原bytes必须保留，未来消费时先restore并显式绑定新mapping；它们不要求本次继续运行原严格inode审计。

精确例证 pins：executor dependency1390/SHA `bae355ba6538fc5fd529a92dd785d2f1c7d13fb9923080bb612c513feb8ef454`；executor compile refs823/SHA `e38d2d1b5dbe20381e110b625f464d57c26d7ac6ae849b2daec5236696d9cb78`；jobs preservation1598/SHA `218eb39caf98d7075dcb1359bd74a9f6b9a3a2ac66300ca314ad3efbee3d2f38`；clippy oldfailures2192/SHA `34164043f5abc2fc481cfeddade7bc1c779a08be4a641719f747e4b81265d6a1`；driver baseline1478/SHA `868f76bfd5b0a293117d018c04bed15ac71f4c22222e04ab87d2a9a203bb6d29`。相关兄弟launcher/closeout/repair/coordinator根**不在pack范围**。

归档使原路径不再展开；未来restore必然产生新device/inode/ctime，不能让旧审计的历史before=after断言继续成立。保存归档链及旧manifest原bytes，另记新restore mapping，旧FAIL/UNKNOWN/COMPONENT/PASS均不回填；R1/R2历史独立接受事实不会因当前不再可直接重跑而撤销，但本任务不授其新候选当前稳定性。

## 清场、barrier与资源

用户更新明确：External EA2A523F已Completed、冻结前free_floor失败已封存、无FROZEN/controls/qualification；业务actors/R3/reviewers idle、PG NONE；root停止七根读/监视，本agent结束资格调查后可建立no-reader barrier。此为协调确认，不冒充OS锁。

实际新 `quiet-ps` exit0/stderr0，PIDPGID78991，所有七名以及PG/Cargo/Rust/full/Guardian/controls执行匹配为空。七次精确 `/usr/sbin/lsof -nP -Fpcfn +D ROOT/prompt-exports/<name>` 各exit1/stdout0/stderr0，PIDPGID79055/79059/79063/79067/79071/79075/79079，各reaped/groupgone/cleanup[]；原raw/command/spawn记录在E。权限/工具错误不能算无reader；本次无此错误。ps/lsof是时点观察，不能证明未来或不可见读者，故需用户上述协调barrier配合。独立reader/monitor确认在manager前再冻结；除manager本身读取，不再扫描七根。

首次只读statvfs free8051965952（低于8GiB）；后续资格结束free9113313280（当时高于8GiB）。该约1GB变化发生在pack前，不能归因于维护。narrow floor **8589934592**、full start **13958643712**和run **8589934592**均不变。七根全部净回收必小于4.10GB；在后一个快照下，即使归档成本为零也不足full13GiB。不能借历史四根维护的14.14GB快照准入。

最少目录数的窄门槛救济提案为先归档pgnum-targeted一根，再实际测free；它有1.246GB allocated但真实压缩输出和APFS reclaim未知。当前用户要求兼顾full余量并允许七根全pack，故采用下列**精确七根单批次**，按allocated递减：pgnum、A4failed01、clippy13、jobs、executor02、review-repair、executor01。先前相似Rust/cache负载压缩经验只能估计总新包+manifest约0.7–1.2GB、净回收约2.9–3.4GB；不是保证或gate。峰值需要当前待pack源+本包partial+manifest，逐根完成后释放源；manager原512MiB归档保护不改，产品8/13GiB不套作维护入口也不降低。维护总1800s、单manager240s；复用既有storage execute.py原有限owner的sha/write/gone/run函数及干净环境，另给manager deny-network/限定写范围guard。不是跑产品owner/full，也不冒充其连续RSS/free采样。

原manager实际责任为逐路径当前metadata/xattrs snapshot→压缩hash→完整解压流逐文件bytes/size/type/mode/uid/gid/ns-mtime/linktarget/exactset→源exactset及当前device/inode/ctime/mtime/mode/owner/xattrs稳定→发布archive及verified→才删除展开源→receipt。新manager回执后仍须root独立全流审计。xattrs由manifest SHA及当前稳定性绑定，不声称tar本身单独证明xattrs。

只读metadata census另见driver-parity compile979386368、A4依赖准备527351808、旧archive-resume coordinator294043648、original-precheck-segmented02 276635648等；前者为当前R2历史probe且catalog相关，后三者含依赖/审计/准备引用，均**BLOCKED_NOT_QUALIFIED_NOT_AUTHORIZED**。未证明任何额外非活跃非引用集合能补full缺口，不提出对它们的pack命令；需要root另定精确scope后才可进一步准入。没有扫描其他workspaces或清理venv/cache。

## 可执行批次与停止规则

仅在本报告对应新quiet barrier/pins成立时，由本agent使用E/OWNER.py调用原manager：

```text
/Users/wxl/Projects/pg-agent/.venv/bin/python -B prompt-exports-archives/manage_archives.py pack
  v25-m1-b1-pgnum-mutant-targeted-20261112-01
  v25-m1-a4-full-archive-resume-20261111-01
  v25-m1-b1-clippy13-compile-only-20261111-01
  v25-m1-b1-jobs-nested-cleanup-compile-only-20261111-01
  v25-m1-b1-executor-compile-only-20261111-02
  v25-m1-b1-review-repair-compile-only-20261111-01
  v25-m1-b1-executor-compile-only-20261111-01
```

这是一个argv的换行展示。guard和owner的最终真实argv/pins由新quiet record绑定，不能运行pack-all、不restore、不直接rm/chmod、不中途改manifest或历史报告。首次意外执行失败立即停、保留源/partial及原raw，已完成包照实记录，不重试或补跑后续根。成功后只准备root独立精确七包全stream audit，标UNRUN，不自行宣称root验收。

调查工具层出现两项非产品失败：初始functions编排没有RepoPrompt方法（TypeError，未发出底层请求），以及硬编码`/usr/bin/rg`不存在（shell127）；原工具返回保留，无同一基础设施重试。随后采用已可用的直接RepoPrompt与stdlib只读接口；未发生qualification/manager执行失败。实际qualification及清场记录均已保存在E。最初没有执行系统；本轮freshprivate owner/log仅在用户更新实际维护授权之后创建。
