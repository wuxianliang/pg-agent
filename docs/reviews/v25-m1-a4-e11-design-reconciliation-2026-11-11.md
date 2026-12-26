# v25 M1 A4-E11 证据资源上下文设计对账

**Oracle reconciliation**：2条lane均completed：L1 `claude-opus-5-5`（`new-chat-B4C308`），L2 `gpt-6.1-sol-xhigh`（`new-chat-oracle-2-13E40F`）；group `03AC4D99-927F-488A-8BB8-BB197B7AE143`。协调者完整读到end-of-group。本次仅处理新增E11 metadata证据写入资源边界，不重复P0/A1/A2/A3裁决或一般A4 review；不是业务规范改域、ROOT修复或A4放行。

导出实际位于本worktree `prompt-exports/oracle-chat-2026-11-11-022909-new-chat-b4c308-4a97.md`，26051bytes/SHA `7c9fb1ec9a3800a140f6c97e83ef4d6e543eabbdd529d0020c9f2604c20bfe84`，仅权限0644→0600，内容不变。工具返回的主checkout逻辑路径不可直接用于shell。

最新接续：E11 PG-only已实际FAIL/a4_sql_call_count并完成独立保全核验，PG RETURNED；当前同pair仅E12源码窄修，无PG/Cargo/full授权。详细新诊断、2291工件/40receipts80logs独立核验及派工见[E12记录](v25-m1-a4-e12-sql-call-projection-2026-11-11.md)。以下E11派工段保留历史时点，不能作为仍占用PG的依据。

## E11 validation 独立全核及唯一PG诊断派工（2026-11-11，历史）

当前ROOT691/18owned aggregate `43cf093e9ad7ff24ffe3768012beff18d59ff2efecc7ba42dc2f369c7586d72a`。pair validation已Completed／PG NOT_TAKEN；新根 `prompt-exports/v25-m1-a4-evidence-namespace-repair-validation-20261111-01` manifest精确2320条，SHA `5c20e2acc7c70774d4d7dec46c8022ffb01a3ab1efe26db33a839d011251490d`。协调者 `CR/e11-validation-independent-audit-03` 实际exit0、stderr0、groupgone；result `CR/e11-validation-independent-audit-03-result/result.json` 507bytes/SHA `34972ab3e84886d27dfaffdb4c0940588f8aad0ceff5577667da99f2f200094c`。

独立逐size/SHA/mode/uid/gid/device/inode核2320新工件和5028旧工件，50具体receipts/100 unique rawlogs、22 intent到保留私有输入版本，7组36/50/50/50/44/16/4=250命名控制及14 ROOT控制核合。恢复/漂移实际0/0/74/0/74；fresh正式static和constructor均0。完整真实数据的声明synthetic envelope保持75565 statements/24672 numeric/25141 frames/24959 results，原compare仍业务1000；不运行伪历史validator，不冒充原calls/栈。两写各23926645bytes/SHA `0ce829dbc1953c87081a472d50f18e37a404f03d5eaffae1666b0ca36d521068`，原write1/scan2/private_file1/canonical1/fsync1/fallback2及native校验核合，52.27/52.28秒。source/Python/native before=after=current；历史E10编译0e14、18Rust/五binary/tools/125包7997源/home/cache/index/preparedhome前后及当前身份均独立核合。58新登记groups当前gone，实际无PG。两处协调审计01/02的字段读取错误已保留，03修正历史schema后完整重核，不计产品失败。

新profile在执行前冻结1GiB，SHA `e36dcee2bf7e4904d6defde154659849b81c51323159a31d768acda3ebb06b89`；资源观测maxallocated69042176、maxgroupRSS745865216、minfree9061879808。新批收尾通用索引 `postflight-final-execution-01` 实际RecursionError/exit1原样保留，没有重跑或改PASS；后续typed封存为独立动作。因此是产品相关无PG控制核合，不是blanket batch PASS。旧repair810704896>805306368仍整体UNVERIFIED，两项历史cleanup缺PID/PGID/start仍UNVERIFIED，不能用当前无PG补造。原calls/栈/CLOSED缺失保持。

实际binding/HEAD/branch/no-upstream/index空及A2/A3 release SHA再次核合；8个直属child均Completed后，现只续派原A4 pair `8F98929B-6640-45A6-BEC4-4EFF74CCDC08` 一次 `v25-m1-a4-pg-only-e11-diagnostic-20261111-01` 与兄弟-launcher，唯一PG owner。使用已独立核过的原repair/diagnostic-proposal三脚本与保全helper，保持新harness43cf与历史编译0e14分离；E10 driver7978512/SHA `1fd237a0ba99a0c5bf0b3b189168ddb2b84aa0a841a4c22225e2d52a593fecd6`。完整229/27/24672/seeds0/1/25与fresh runner controls、所有floors/deadlines不变；无ROOT/Cargo/newhome/target/full/自动retry/Git写。派工前free8962166784bytes满足7GiB，执行端须重核；仍低于full13GiB，不降标准、不删历史。实际结果待独立核验，PG-only即使全绿也不放行A4。R01–R11 FULL_VALIDATION_OPEN，最终同候选两fresh完整仍待；A4 UNVERIFIED／M1 INCOMPLETE。

## 设计核查时事实（历史）

当时691源/18owned仍0e14候选。原E10只留下RecursionError原因，无原栈/calls/terminal；不能声称已证明历史精确触发点。协调者原参数partial-record诊断和pair新控制均不是恢复原栈。

同pair的 `prompt-exports/v25-m1-a4-evidence-context-design-20261111-01` 已Completed/PG NOT_TAKEN，181精确工件manifest SHA `8a40e81c4cd3f02e0e75076187fdc7d8c598588d0f1824104cfa82668aa10f8e` 已协调者逐bytes/size/mode/uid/gid/device/inode核合。57边界小控制通过；固定4096完整metadata扫描实际FAIL，原C decoder对SOURCE-depth-10000在独立sys1000/20000两profile均RecursionError。原statement1826（zero-based）参数20001bytes/SHA `bf87f541c6ec3cdd0f4de28a7264b2fe92e14f8535c0d951b5d825e1e3459d2a`。全部旧profile/失败保留。

协调者 `CR/e11-corpus-structure-independent-01` 在OS guard/owned命令下完整24672词法结构实测exit0：source/pg.text_hex最大容器10000，深1000/2000/10000各两份字段记录；最大pg.text_hex147456bytes。它不是JSON接受域或scanner成功证明。CR为 `prompt-exports/v25-m1-e05-resume-coordinator-20261110-02`。原common.py:117–230、v24 journal.py:64–114、suite.py:244–260/850–912、固定a2_python_profile与helper-resource澄清已实读；pair的结构上界与default-C机制仍须按实际原证据核证。

协调者后续 `CR/e11-design-independent-audit-03` 已完整核181精确工件、6owned命令实际exit序列1/0/1/0/1/0、36原logs、每命令source/Python before=after=current、旧build/stdlib binding及6groupsgone，执行03实际exit0。01漏读preflight无path的schema错误、02的OS guard拒绝ps均留独立说明，不计产品失败或PASS。`CR/e11-pure-decoder-mechanism-independent-01` 预冻结32768后，OS guard子进程仅用原stdlibJSONDecoder的局部py_make_scanner实例读取同真实10000层参数，返回10000层array/叶int1，exit0/groupgone；原C先RecursionError，全局decoder/loads/factory/scanstring及业务1000/trace/profile/int4300前后相同。约0.246s/整进程峰值RSS291471360bytes；只证机制，不是原扫描/完整record/ROOT修复。已实读固定stdlib py_make_scanner和JSONDecoder.__init__，确认仅实例scan_once替换保留原parse_string/default hooks，无需变更全局scanstring。

## 全部实质意见逐项 disposition

同一事实只合并准确重复；下面accepted的未来控制是必需验证要求，不表示已经执行或通过。

| ID / 来源 | 核证、意见及边界 | Disposition |
|---|---|---|
| F01 L1§1/L2§1 | 原write先对象scan、canonical、private_file_excl再scan(encoded)、O_EXCL/fchmod/write/flush/fsync；原源码确证，两扫描都保留 | accepted |
| F02 L1§1/L2§1 | common.visit会再次解析JSON字符串；Python递归与3.12 C decoder预算独立；原profile及10000实际探针支持 | accepted |
| F03 L1§1 | v24 scanner因不解码字符串所以不递归：后半过强。原函数确实递归dict/list/tuple，仅不解析字符串/bytes | rejected |
| F04 L1§1 | depth1000是历史E10已证精确失败点：旧栈缺失，只是新partial-record机制复现 | rejected |
| F05 L1§1/L2§1 | C decoder在所测10000输入上无法由sys升限解除；只按真实固定入口记录，不声称任意上下文阈值恒9997 | accepted |
| F06 L2§1 | v24的Exception被common转换journal_secret，可能包装资源异常；bytes分支不做深JSON扫描。按原源码保持并查可得链类型 | accepted |
| D01 L1§2.1 | 复制common globals，克隆原scan/private_file_excl/EvidenceStore.write的同一__code__，只替换json/scan/private_file_excl三键，绑定真实store | accepted |
| D02 L1§2.1 | 克隆不是原函数对象身份；须明确证明原code/defaults/kwdefaults/closure及g差异，真实store poison，原canonical仍原globals。只作为私有待证候选 | accepted |
| D03 L2§2 原write对象优先 | 直接原store.write并全局切_default_decoder可行性建议未选；与D01相比扩大进程共享decoder变更面。本轮不采用，不代表数学上不可行 | rejected |
| D04 L1§2.2 | 私有json.loads shim先原C；仅原C RecursionError时一次同版本stdlib py_make_scanner回退；结果只回原visit，回退再次失败直接传播 | accepted |
| D05 L2§2 全局decoder/scanstring切换 | 不采用全局_default_decoder、scanstring、scanner factory或JSONDecoder类替换；只更换独占decoder实例scan_once已能解除容器C递归，原字符串C scanstring保留 | rejected |
| D06 L1§2.2/L2§2 | 不改数据/编码/serializer；原canonical C encoder独立边界仍在，metadata自身太深要FAIL，不能扩大窗口或换业务codec | accepted |
| D07 L1§2.3/L2§2 | 新证据预算独立冻结；业务1000/C decoder/profile保持，validate_sql_record在两写之间原profile运行；新成功不覆盖1000/4096失败或H缺证 | accepted |
| D08 L2§2 65536 | 本轮先采用按Dmax10000、pure-Python约两帧/容器、outer<256及余量提出的32768私有候选预算，尚未执行；不先批准65536或无限自动升限 | rejected |
| D09 L1§2.3/L2§2 | 同次冻结累计JSON字符串链/外围帧/内存/时间；子进程实测最深shape无崩溃。不能仅按词法深度推完整parser域 | accepted |
| D10 L1§2.4/L2§2 | 固定同步API、两个文件名、driver结束后，仅主线程/单Python线程状态/非阻塞非重入锁；无callable参数/ambient with API | accepted |
| D11 L1§2.5/L2§2 | HELPER-RESOURCE规则3/4/7与HR-N3/N6只允许区分新metadata资源profile；不豁免必需业务失败、不授资格、不删case、不回填原calls/栈/CLOSED | accepted |
| I01 L1§3/L2§3 | 冻结CPython/libpython、json decoder/scanner/_json、原common/v24/新包装、调用链/入口帧深/完整输入身份及数值/trace/profile/monitoring状态 | accepted |
| I02 L1§3/L2§3 | 不改default duplicate-key last、strict、int_max_str_digits4300、int/float/constants、Unicode/surrogate/BOM/encoding/错误语义；全可完成区间差分 | accepted |
| I03 L1§3 | 既有duplicate-key等弱点本次不加严；不是为decoder回退悄悄修旧secret行为 | accepted |
| I04 L1§3/L2§3 | 不把源码同源当语义等价；浅层非资源差异必须阻断；原C资源失败与新证据成功单列 | accepted |
| I05 L2§3 | 只数线程/GIL不够；预热import，审计信号/audit/import/finalizer/custom对象与线程创建，严格代码来源守卫，不能穿入业务函数 | accepted |
| I06 L2§3 | 输入为已核原生metadata结构，检查不转换/删字段；未知自定义对象边界失败，不能引入业务/domain cap | accepted |
| I07 L1§3/L2§3 | BaseException与取消保留原类/语义；逐项finally恢复，恢复失败停止进程后续业务；不能保证SIGKILL/OOM/默认终止后的内存恢复，也不虚称 | accepted |
| I08 L1§3 finally第一条恢复limit | 不固定该单一顺序；采用先安装guard、变更前登记义务、逐项恢复、guard最后移除的最小边界，取消注入验证每窗口；早退不可跳其余恢复 | rejected |
| I09 L2§3 | 任何setup/scan/编码/write/teardown失败永久poison；open后失败可有部分文件，保留；只有证实open前失败才声称无目标文件 | accepted |
| I10 L2§3 | 原EvidenceStore两scan不传sentinels，driver有独立DSN sentinel；不把scanner能力冒充store既有绑定。不新增业务字段 | accepted |
| I11 L1§3 回退hash/次数与add_note | 控制中记录计数/hash有用；生产失败不能在poison store写替代receipt。异常note不作硬要求，不输出可能含输入消息 | accepted |
| V01 L1§4.1/L2§4 | 独立查clone code与namespace精确差异、原文件/全局decoder前后恒定、两次原scan与真实writer全部执行 | accepted |
| V02 L1§4.2/L2§4 | 保留原1000/4096和C10000机制失败，不能补成PASS或新栈冒充原栈 | accepted |
| V03 L1§4.3/L2§4 | 深array/object/mixed、1000/2000/4096与9997附近/10000、深/中/外secret、Unicode转义key、raw各pattern/key集/sentinel/良性近似和嵌套JSON字符串 | accepted |
| V04 L1§4.4 搜最深通过/L_min | 不按结果搜索并重选正式预算；只用预先固定32768候选和构造超界负控，失败保持UNVERIFIED；结构度量可先做 | rejected |
| V05 L1§4.5/L2§4 | 全24672参数在C可完成域做值/异常实际语义差分，迭代比较，C资源失败单列由构造期望和完整secret检查验证 | accepted |
| V06 L1§4.5 按深度>=9998固定回退数 | 不把单profile边界推广成任意上下文计数；按真实固定调用链逐字符串原C结果独立推导回退计数 | rejected |
| V07 L1§4.6/L2§4 | 75565 statement/24672完整参数/全帧按原size/hash/order核，声明synthetic envelope、calls unavailable，不执行伪原witness validator或造CLOSED | accepted |
| V08 L1§4.7/L2§4 | 浅数据输出与原writer完整canonical+LF/receipt/权限相同；首扫/第二扫/原v24独有命中、O_EXCL/open/write/fsync/encoder/资源控制 | accepted |
| V09 L1§4.7 状态dict第二扫 | 不选自定义dict作为真实metadata API必需输入；采用原生dict分散合成片段在serialized raw才命中，另将自定义回调作为拒绝负控 | rejected |
| V10 L1§4.8/L2§4 | 成功/秘密/O_EXCL/原异常/BaseException/取消/安装与恢复故障/线程/重入/业务穿入全部核恢复、poison、遗留现场和fresh-store再次可用 | accepted |
| V11 L1§4.9/L2§4 | 子进程/OS guard/owned deadline/RSS/disk/输出预算、无PG、无segfault；资源检测正确不等于证据成功或A4放行 | accepted |
| S01 L1§5/L2§5 | 旧源码或规范改域、丢扫描/poison/权限/耐久、全局漂移、秘密未拒、业务穿入、固定预算失败、未知必需输入、nonresource差异均阻断 | accepted |
| S02 L1§5/L2§5 | 后续validator/detectors/229/tail另有资源问题需另定位，不扩本窗口覆盖业务；无PG设计成功也不授A4通过 | accepted |
| S03 L1§5 默认成功仍用Py即阻断 | 本轮选C-first/单次资源回退为固定候选，控制检查原C可完成输入确实不回退；该限制是选择方案的验证条件，不推广成一般业务规范 | accepted |

## 私有候选审阅补充（尚未集成）

协调者读未封存prototype发现：按 `filename==_SOURCE` 放行整候选文件，在未来嵌入suite时会同时放行该文件的业务代码，不能作为正确业务隔离证明。已要求原pair当前私有候选改成精确辅助code object白名单（包含nested code/class methods），追加同filename未入集合的业务函数及真实suite validator/Replay/compare body前拒绝控制；未关闭前不得移植ROOT。另拒绝未知timer的负控触发了将自然倒计时当恢复漂移的错误判定，原exit74现场保留，修复只能证明未改timer/deadline，不能清除或延长期限。原full outer资源monitor与entry子进程分离，两个写入点位于DuplexDriver callback timer上下文退出之后；真实entry信号/线程profile仍须执行控制，不把源码观察当运行证明。

## 协调者独立原型执行（封存工件核验仍待）

CR/e11-namespace-independent-controls-root-01/two-writes-execution-01 已在OS guard/owned600s/RSS2GiB/根768MiB/原free floor下实际exit0、groupgone、stderr0。绑定私有候选源SHA `b9aaff50e5ade6218bf46228d6e2877e8e26da17ccae25450d25eebc66a094e1`，执行前后源bytes不变，ROOT691/0e14及Python输入不变。协调者另读原75565statement/25141帧，构造明确标记calls unavailable的独立synthetic envelope，不调用伪原SQL validator。

两个固定文件各23926684bytes，共同SHA `6414427fb2334fe5a1068d07278f5d8b094a038b82c36fe4c5cb140f33b3eb1f`，完整文件bytes等于原canonical+LF；每写实际原码write1/scan2/private_file1/canonical1/fsync1/fallback2，用时50.95s/51.03s。业务1000/trace/profile/int4300及global decoder/loads/factory/scanstring对象前后原样，原store未poison。整进程峰值RSS491372544bytes；201次owned资源观察的组峰486260736bytes、最大新allocated47968256bytes、最小free11004317696bytes。result在该根result-01/result.json，明确非原witness/validator通过、无PG、A4未通过。v1独立脚本的LF草稿错误在执行前AST核查发现，原未执行稿保留，实际执行v2。

此独立执行只验证该固定私有源的两个完整写入；pair的精确工件/全部同版本250命名控制与恢复控制仍须核合后，才另派ROOT窄实施。

## ROOT候选独立核合与修复批资源失败（2026-11-11，最新）

ROOT已窄实施为691/18owned候选 `43cf093e9ad7ff24ffe3768012beff18d59ff2efecc7ba42dc2f369c7586d72a`，归档在repair-01/final-02；suite SHA `a16d2be31ef93b61e539cb3eb36c17fd858437b307297f42a8dde59314d43f59`。协调者独立OS-guard/owned命令实际均exit0：CR/e11-source-independent-audit-01全旧新归档/映射/AST核合，仅suite/contracts变、另689/Python/全部Rust保持；CR/e11-independent-static-01为另一套正式static PASS；CR/e11-proposals-independent-audit-01核七脚本精确rebase、六monitor AST和完整39+4/229/27/24672/floors/deadlines/六fresh路径缺席。对应result SHA依次 `8afef8a34acc1bcc4a39b125517ad0d97086f9fb945b106d9a65bb086f299d8f`、`13df9d6ff39c4810092e2b87830ca18169f3384ba3b03508b016c0afb270ab87`、`3938b5a9b717223fa39a3a6bbb6bdc323598e01cd528fcaea0d85ed87c00981f`。源码API返回原receipt；新增独立native profile在入口/恢复实核，旧profile不改，validator在窗口外。

CR/e11-root-independent-two-writes-01实际exit0/groupgone/stderr0：最终ROOT两写各23926684bytes、SHA `6414427fb2334fe5a1068d07278f5d8b094a038b82c36fe4c5cb140f33b3eb1f`，每写原code write1/scan2/private_file1/canonical1/fsync1/fallback2/native_profile_verified；51.16s/51.52s、整进程峰RSS601194496bytes。业务/global JSON配置和691 source/Python before=after。result SHA `f7cc2ff2e0985134b278891f41c1254c90c50ff2fc80ea7e01a358bcee808ff6`。仍声明synthetic envelope、原calls不可得、未运行伪历史SQL validator，非PG或A4通过。

pair的repair-01随后报告allocated810704896bytes，超过事先固定805306368bytes（768MiB）；三套必须保留的691归档743862272bytes。该原批整体UNVERIFIED，不能事后改预算追认PASS；此前归档patch scanner拒绝及原候选也完整保留。协调者要求原根仅最小失败终态/manifest后转只读；不删历史。

已另行预授权新 `prompt-exports/v25-m1-a4-evidence-namespace-repair-validation-20261111-01`，执行前O_EXCL冻结该新根总allocated1GiB，仅用于本次归档/验证批；原根只读/hash引用、不重复拷贝三个归档。其他32768/180s/RSS2GiB/512MiB文件/600s/start4GiB/free2304MiB及PG/full全部门槛不变。ROOT43cf不再改，在新profile重新完整7组250控制、3恢复、ROOT专属controls/fresh正式static/完整真实数据两写；须全部命令/native/source before=after、预算、旧引用不变、精确manifest后Completed，再协调者独立核验。新profile不覆盖原768MiB超额结果，不改变产品接受域；无Cargo/home/target/PG/full/Git写，PG NOT_TAKEN。R01–R11/最终同候选双fresh完整仍OPEN，A4 UNVERIFIED／M1 INCOMPLETE。

## 私有最终候选独立全核与ROOT窄修派工（2026-11-11，历史）

原pair最终run `2873470B-565D-4347-A474-321A04DC5375` 已Completed／PG NOT_TAKEN。协调者 `CR/e11-namespace-artifact-independent-audit-01/audit.py` 实际exit0：1524精确工件全部bytes/size/mode/uid/gid/device/inode、27命令及完整argv/exit/cleanup、82原logs、每次intent全部私有输入hash到保留版本映射、同final代码250命名控制（36/50/50/50/44/16/4）、恢复0/0/74、最终11条native/stdlib snapshots before=after=current及27具体groupsgone/noPG均核合。result SHA `1b5c3d7fdfb9687fbf0c58a741bccac6647307d59e34e907be0d80d0756a425c`。早期74和两次harness失败照留，未拼旧代码PASS。原型candidate SHA `b9aaff50e5ade6218bf46228d6e2877e8e26da17ccae25450d25eebc66a094e1`；manifest SHA `c646e5bff2bd632ba947ee6f15243e97bac3356da172d89625c084a9ae891615`。

独立实际A4Inputs.capture重核691/18owned、aggregate0e14、精确Rust闭包及旧A2 Python profile，A2/A3 release SHA吻合；HEAD/branch/binding/no upstream/空index、v24保护面均吻合。当前full启动资源约10.2GiB低于13GiB，无新PG授权。

已续派同A4 pair `8F98929B-6640-45A6-BEC4-4EFF74CCDC08` 在新 `prompt-exports/v25-m1-a4-evidence-namespace-repair-20261111-01` 做ROOT窄修：仅suite/contracts、两个固定写入点、原receipt返回、validator仍原profile，保留精确helper-code白名单及固定预算；新增证据profile绑定实际stdlib scanner等身份，不改旧A2 profile。须新691/18owned归档/patch/map/候选、完整ROOT真实无PG控制与fresh正式static、未执行PG-only/双full提案后Completed。无Cargo/home/target/PG/full/Git写；另689、全部Rust/common/v24/业务SQL/reference/compare/corpus不改。后续实施与实际验收仍OPEN，不因私有原型通过放行A4；历史calls/栈/CLOSED缺失保持，R01–R11及最终同候选双fresh完整仍OPEN。

## 较早授权边界（历史）

先同A4 pair在全新私有目录实施并验证D01/D04的待证原码namespace方案，固定metadata32768预算后运行全量无PG矩阵；**这一轮仍不改ROOT、不Cargo/PG/home/target/full/Git写**。不动全局json decoder/scanner/scanstring，不使用hex传输规避原检查；只降低进程共享状态变更面。原code克隆与原函数对象须用准确词语区分。若原码namespace方案存在未解释语义差异或恢复问题，保留FAIL后重新设计，不能自动退回全局patch/升限。ROOT窄实施和新candidate仍在协调者独立核此私有候选后单独安排。

所有历史证据/失败/archives/cache/runtime保留；A4 UNVERIFIED，R01–R11 FULL_VALIDATION_OPEN，M1 INCOMPLETE。资源full启动13GiB不降，当前不足不启动full。本文为动态设计对账，新的证据资源配置须进入实际源码/候选身份并实测；不回填已冻结计划或业务裁决。
