# C01 WP1 I12 修正独立接受 — 2026-11-14

**Verdict：ACCEPTED（独立WP1静态范围）。** 唯一D01/I12已由下列不可变r6 overlay闭合；合并精确r5收据的可复用域及F07源码资格接受，未发现未解决缺口。旧r3与独立r5原件仍保持REJECTED，不覆盖其结论。**root DP2接受仍PENDING；launch_authorized=false，本审查不授权生产。**

`O=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r6-i12-overlay`。只核D01/I12 caller attempt、审计引用、root权限及必要新增输出费用；未重开原业务/源码/七域/四层/完整proof审计。未修改被审包，未运行Oracle、实际prepare、生产/PG/provider、producer/evaluator/consume、finite、Git或归档处置。独立工件O_EXCL、目录0700/文件0600。

## D01闭合证据

原要求仍为计划§1第15行“静态/targeted controls/preflight拒绝不消耗机会，保留每次attempt”与实现对账I12；没有新增恢复门。

- `O/*/EXECUTE-ONCE-I12-v2.py:27`调用实际`I12-ATTEMPTS-v3.allocate`，不再固定execution-01。helper:68–83以持久空锁文件+非阻塞flock串行分配execution-NN，编号连续且mkdir独占。只有全部先前attempt的完整清洁非零preflight终态、原STOP及no-handoff证书的scope/helper/caller/package/八项证据pins全部成立才分配下一个；旧字节保留。
- helper:7、50–63、77–79拒绝任何prior intent/FOREGROUND/HANDOFF/foreground stream、lane ROOT-RELEASE/run-01；缺失、含糊、不完整/UNKNOWN、timeout/不清洁cleanup及并发caller不恢复。锁贯穿caller；exec前原FOREGROUND/HANDOFF已写出，exec关闭锁也不打开第二次生产机会。
- 三lane从原`release=pin(BASE/'ROOT-RELEASE.json')`到`os.execve`的完整AST与r5逐项相同。caller argv仅替换caller路径/size/SHA；原bootstrap、环境、预检、same-PID foreground owner/Guardian/worker生产尾部和机会消耗语义不变。
- helper:110–127要求dispatch选中**实际最后一个**execution-NN，核所有先前拒绝、所选11项文件pins、同PID、release SHA、完整argv/cwd/env和清洁preflight终态。`POSTRUN-AUDIT-I12-v2.py:14–28`先核root dispatch/overlay/package，再运行精确原r5 postterminal entry，完成后追加I12-EXECUTION-AUDIT；不自行给业务接受。PREFIX/FULL recipe仅五处execution-01 launch输入改为该精确映射，其他字段深比相同。membership明确保留所有execution-NN、preflight-NN和锁，selected freeze仍ROOT-RELEASE.fresh_freeze。

## 权限、控制与费用

caller:43/helper:97–108核root实际UPSTREAM.i12_overlay与root_lane_release.i12_overlay同一精确pin；reserve_admission.i12_increment为当前增量pin且metadata/R达到新值，再进入原prepare。原r5 prepare/owner继续核其原static_recipe、component sum、实际free−R及其余root权限。postrun dispatch另需i12_overlay与实际i12_execution_directory；静态包未代发上述authority文件。独立重建25实际hash边/18节点无环；capacity-only模型正文占位pin只作数据，模型文件本身仍被pin。

已读20项控制的实际driver、原分支抽取代码及证据：三lane首次分配、拒绝→execution-02并保留旧证书、并发/intent/handoff/UNKNOWN/timeout/cleanup/root-release拒绝、实际11-file attempt02映射/错选拒绝和same-PID tail。控制未调用实际prepare/owner/PG。最终helper v3相对被测v2仅check_overlay一个函数变化，其余allocator/certifier/resolver函数AST精确复用；最终caller拒绝分支亦相同。新增六项authority seam（三lane正控、root-overlay错配/increment错配/费用不足负控）actual0。最初pin-as-path TypeError actual1保留；最终使用`load(increment['path'])`，未抹失败。

新增成功路径输出仅`audit-01/I12-EXECUTION-AUDIT.json`。独立按实际canonical+LF、NAME_MAX255导致的245位attempt计数宽度、off_t19位及11个selected file pins重算；无新增serialized xattr字段或业务上限。增量沿原经验方法`max(B_accounting,A,D)`，是原费用之外的独立对象，非未来充分界：

| lane | B | A | D | 增量C | 最终metadata | 最终R |
|---|---:|---:|---:|---:|---:|---:|
| prefix | 8506 | 12288 | 12288 | 12288 | 14512128 | 183300096 |
| full1 | 8492 | 12288 | 16384 | 16384 | 14835712 | 183623680 |
| full2 | 8492 | 12288 | 12288 | 12288 | 14835712 | 183623680 |

static overlay、锁和既往拒绝attempt/证书已在下一次实际free观测前物化，不重复扣费；成功路径不生成拒绝证书。未来新增收据仍扣增量，baseline/whole-run不计入。本次未改变原经验方法、payload费用或原r5 19项；不能以历史free代替真实lane边界。

## 精确交接

| 输入 | Bytes | SHA256 |
|---|---:|---|
| O/I12-STATIC-DELTA-SEAL.json | 85108 | 8f29453d36874acad093bc9525996e82886213e2414cc19aec5248b2504aa025 |
| O/I12-OVERLAY-PACKAGE-v2.json | 18480 | 66def8722fe614c11b09dc681ae4113193da950375e7bbf33fa04c391d4d24a7 |
| O/I12-ATTEMPTS-v3.py | 10522 | 33db0055f8a422b92f65916546d6a0bbc4a95fb050296fdb9bfd91e7971e5331 |
| O/AUDIT-COMMANDS-I12-v2.json | 108358 | 24ee694a0bad827a87ca9df2f7e04a113c47135cbc002a2ea90440549aac0608 |
| O/I12-RESERVE-INCREMENT-v2.json | 3758 | 82b5ac2b379aa4a7ff654c7756830697487a3f020ac956167df14e97df4eb6ac |
| 精确r5可复用域收据 | 24659 | 8de379fe12d24df85b9f7eff0017b5a0c3ef844635b042c028b57422b42cefb5 |
| 精确F07接受收据 | 39846 | 8257d31ff7f4d3580eda90118699bfeb0233e8a15e1f95a7492f62ffe6c3d0f1 |

r5 seal仍`a5fcc27a6f0a71d0a27989d8c2815ed022a7d35c209b0916f40f2514d28c6989`。当前source750实际bytes未变，aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`，closure46/v3资格范围按原接受精确合并；无隐藏business/source/method变更。

只读VERIFY-I12-STATIC实跑actual0、stderr空：202工件/14 active/28 reused/25无环边。独立stdlib30项核验actual0；以上实际代码、变异控制、AST/结构差异及费用核算构成语义依据，完整性actual0本身不等于接受。controls未重放。

唯一修正收据：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/independent-audit-517b914b-i12-delta-05/I12-INDEPENDENT-CORRECTION-RECEIPT.json`，**28784B / 9818bd3e4a24035e55a80cb43065d4e838db4371f97000727e0f0816c67b0958**；findings=[]，closed_findings=[D01-I12-CALLER-REENTRY]，含30项精确证据/输入pins及合并范围。root可据此作唯一DP2静态接受；原逐lanerelease、实际准入、生产后独立审计和批次解锁条件全部保持。
