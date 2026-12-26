# v25 M1 A4 归档后恢复执行记录（2026-11-11）

本文件是动态执行记录，不是冻结规范。**最新：A4 PASS，M1 INCOMPLETE。** 同一474候选full03/full04已分别完整执行并独立核验，R01–R11全部VERIFIED_TWO_FRESH_FULLS。正式receipt `prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/a4-release-01/coordinator-a4-release.json`16502bytes/SHA `5198a18b28fce9aa0aaaa02aeb532c61a91c1bdc1547638a79251db25fc3110d`；691原bytes快照及保护面已核，接续39引用/当前源码/全快照/noPG/index空再次通过。full04工件39931条、96receipt192logs、105登记groupsgone及seal另核，全部原lstat稳定；full03的224成功journal ctime变化有明确独立映射，旧manifest/receipt不改。PG RETURNED；新B1 pair864A12AD-5669-4307-A2B2-370014CE136A仅正式集成准备已派。完整实际数值与限制见[A4 Result](v25-m1-a4-result-2026-11-10.md)。下文“仍待04／UNVERIFIED”均为历史记录，不重跑E05、PG-only或双full。

## full03使用结束后重新归档（2026-11-11）

A4 pair已Completed/PG RETURNED，协调者审计与源码快照已完成；B1精确执行依赖不读取旧A4 build，B2只读full04。通过manager将full03、03-launcher、03-execution-closeout三顶层条目分别保存g0001，完整流校验及源稳定检查后回收展开副本。实际pack exit0/stderr0；协调者另重算包/manifest SHA并核三个源均缺席，证据C/repack-completed-full03-01/result.json。三包分别39802/11/83条，archive SHA依次 `1a37481dc627e2d82ff6f75c803ced06a0ff453eefb447c0cd75a97f8e9adf1b`、`4eb1587efa9a5db08075dd8fe880f9f3eb8dc3559c35402633f27a1178954b63`、`b508cd69ff5ad7c4efe240b6f5d86f8f3dc5a3f25df64b5a28b388ba72e562ed`；原展开分配3173609472bytes，包共335367789bytes。C/full04/B1与B2活跃依赖未打包。full03旧receipt的路径现指向归档内历史内容，后续若需读原工件须按manager restore并绑定新恢复映射，不能直接重跑要求旧inode的审计或将缺少展开目录判作产品失败；原receipt/manifest bytes未改。

## 开工核验

协调者实际核实指定物理worktree及绑定 `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，分支 `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`，无upstream，暂存区为空。原有未提交工作完整保留；无main操作。

实际 `A4Inputs.capture()` 得到691文件，aggregate `47425f4ba22309f7d92a1fb1535ecc4a6a069e6f7778bbc5a19167f4fa668db6`。归档最终审计87527bytes，SHA256 `ab04255bf169b8dab233a04283c0b43fcfacbb3362b5d092727cb805523ba103`，与归档约定吻合；此核对不是重新执行全部282个包的全流审计。开工实际free为47554543616bytes，高于13GiB full启动门槛；恢复依赖后和每次实际启动仍须重新测量。进程检查没有PG匹配。

协调者新证据根：`prompt-exports/v25-m1-archive-resume-coordinator-20261111-01`。保存source/Python before、完整Git status、空暂存区、HEAD/branch和归档脚本/审计身份。首次建证据子目录因归档已移除父目录而FileNotFoundError/exit1，未开始测试；随后显式创建0700父目录，失败事实另存，不混为产品失败或PASS。

## 恢复后的协调者独立核验

实际从原压缩流独立核A2 release 30157bytes/SHA `6579a84ddec129ab86414686e34bf68a589df55126a84e32df8d1dad9c69d605`、A3 release 90992bytes/SHA `2d4adb3294eda2a2328268cc48e4229cb5f59d28d9c0f084c07c34ac9ed6e798`，两流均zstd exit0/stderr0；完整原release另存新协调证据根，未覆盖旧文件。

pair按归档管理器恢复了E13 repair最新g0002及A3 coordinator g0001。协调者实际重核两包共21398路径（1887+19511），逐文件完整SHA/size、权限、uid/gid、mtime、符号链接、扩展属性和exact set；原manifest到恢复映射的历史及当前device/inode全部吻合，原archive/manifest SHA也独立重算。新 `restored-dependencies-independent-current.jsonl` 记录当次真实ctime/inode；结果在 `restored-dependencies-independent-result.json`。没有要求新inode等于历史inode。此核验只证明存储恢复，不是产品测试或A4放行。

四项只读保护预检实际exit0/stdout0/stderr0：v24相对B-M4零diff、v24无新增未跟踪文件、暂存区为空、已跟踪diff空白检查通过，原日志保存在新协调根的 `protection-preflight.json` 及各stdout/stderr。

## 已派准备任务

新的RepoPrompt pair session `AA843A5B-17BC-4321-99C1-73D9D38F757B`，工作项仍为A4。只获分配归档恢复与新私有full启动器准备，无PG/Cargo/ROOT修改权限。先恢复E13 repair包，按实际执行引用恢复依赖；原压缩包、旧receipt/manifest及PASS/FAIL保持原bytes。私有准备根 `prompt-exports/v25-m1-a4-archive-resume-preparation-20261111-01`。

准备必须绑定原archive/manifest SHA、完整恢复映射与当次真实身份；inode/ctime迁移不是历史身份相等。保留当次before=after、当次runtime严格inode检查、原39前置+4tail、A2 224813、A3 762、三锁、229责任、27 detector、24672 PGNUM、seeds0/1/25、正负控及全部原资源/期限。新完整输出预留 `v25-m1-a4-full-archive-resume-20261111-01`/`-launcher` 与02，准备阶段不得运行。

协调者独立核提案后再单独分配唯一PG owner启动首批；首批独立验收后另排第二批。全部使用结束、agent与PG交还后，按归档约定重新pack核验回收展开副本。准备结束时没有新build、PG或完整验收结果，无暂存、提交或推送。

## 准备独立验收与首套 full 调度

协调者实际完成准备终档独立核验：203条精确lstat/SHA记录、17份命令receipt及原stdout/stderr、最终36项控制、执行版本映射、原outer/helper完整bytes、两套各43命令的label/退出码精确集合均核合。再次调用私有 `verify_bound` 完整核两包21398路径及当次device/inode/ctime/bytes；实际 `A4Inputs.capture()` 源/Python等于本轮before，暂存区为空、无PG，free44100382720bytes。结果为 `prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/preparation-independent-final-02.json`，实际exit0。审计01因只读postflight receipt没有timeout字段而KeyError/exit1，原脚本及失败记录保留；02修正字段读取后完整重核，不是产品失败或A4放行。

同A4 pair `AA843A5B-17BC-4321-99C1-73D9D38F757B` 已获一次首套fresh full batch01及唯一 `A4_COORDINATOR_SOLE_PG_OWNER`。执行必须重新核13GiB/noPG/身份/fresh路径；不得ROOT修改、自动retry或启动02。首套实际终态、当次新build/原始case及完整后置审计仍待；第二套必须待协调者独立核首套后另行调度。原准备manifest的203条scope保留，controller新增future-execution-01另封存，不把历史exact set冒充新增后的全树。

已在新协调根准备当次full core/obligations独立审计脚本，明确移除历史PG-only的旧build/diagnostic断言，改核当次compile/final/source及完整回归；尚未执行，不算测试通过。A4仍UNVERIFIED、R01–R11 FULL_VALIDATION_OPEN、M1 INCOMPLETE。

## 首套实际失败：遗漏冻结输入归档依赖

`v25-m1-a4-full-archive-resume-20261111-01` 的entry/outer/launcher均实际exit1。已完成当次25条编译及unit/local两条命令（27/43），产生五个全新binary；在A2 `prepare → numeric_cases → numeric_document` 读取冻结原始响应时FileNotFoundError，未开始A2/A3 replay、未启动PG。原始缺失路径为 `prompt-exports/v25-m1-p0-repair-20261109-final/freeze-06-numeric/evidence/pg-responses.json`，冻结45714577bytes/SHA `664af09f1619eb0dbd60d684787f1c71c07ec93c969e5187426cafa21dd2c3a1`。这是本次归档执行依赖闭包遗漏，原失败保留，不改原corpus或期望。入口的rust_compiled=false只是全部verify_stage返回后才置位，不能据此否认实际编译。

协调者 `full01-failure-core-independent-03/result.json` 实际exit0，核27命令54原日志、五产物、125批准包7997源码、source-Python/tools before=after=current、资源无trigger、30个实际group gone及noPG/index空；该结果仅AUDITED_REAL_FAILED_FULL，不是A4放行。原failure-context1359bytes/SHA `50c07d943a64cce6d5fc56e3de8ffa2ae4cd8f29637373795ac237aae9983a07`。协调者audit01错误要求早期空Cargo markers等于最终125项、audit02错误读取tool_identity不存在的size字段，原脚本/失败保留；03按原DependencySources严格核唯一probe-metadata后的单调v1 marker转换及原工具path/resolved/SHA，所有批准源bytes仍全核，不修改产品控制。

pair先封存该失败和真实PG未启动/所有权交还，再在新私有根补全numeric、Python observations、v5 Decimal及release等实际传递依赖。授权只做按需restore/迁移绑定、完整A2输入准备预检及fresh03/04未执行提案；无ROOT修改、Cargo/PG/full/retry。新提案须协调者独立核后重新单独调度，旧01/02准备不覆盖。

失败封存另由协调者 `full-01-artifacts-independent-02/result.json` 实际owned exit0/stderr0/groupgone独立全核：17466条四scope记录、58份receipt及116份raw logs、另收尾seal receipt/log、80个登记group当前全gone、原preparation203条逐字段/bytes未变、noPG/index空。manifest6197184bytes/SHA `c05376c36cfe96fb3f77b29936f77f57dc3df326364c058a33f6574a484156a4`；已正式确认PG RETURNED。artifact audit01在最后 `/bin/ps` 被Darwin sandbox拒绝而exit1，原receipt/log保留；02按既有postflight约定在sandbox外完成相同只读核验。无产品结果改写。

新依赖准备需再恢复P0 repair2818949120bytes、A2 observations1063837696bytes和Decimal preflight131072bytes，共3882917888bytes/17997项；新准备预冻结2GiB上限、1.75GiB中止、13GiB空闲底线与600s输入预检，原H helper30s及full6GiB/所有期限不变。此段为当时准备状态，实际完成及独立核验如下。

## 首套 full03 实际成功且独立核验／仅第二套 full04 已另派

full03 的controller/launcher/outer/entry均实际exit0，完整43命令退出符合原expected；当次新home/workspace/targets/五产物、125包7997批准源、A2224813完整bytes、A3762原比较器、三锁、seeds0/1/25、24672PGNUM原compare、24961结果、27detector、229责任、8独立来源/16reader、62pairs/24861calls/75565SQL及正常CLOSED/removed全部核合。协调者 `full-03-core-independent-01`、`full-03-obligations-independent-01`、`full-03-build-regressions-independent-02`、`full-03-artifacts-independent-04` 的result及各owned execution均实际exit0/stderr0/groupgone。四scope39927条manifest14828543bytes/SHA `861b13129b9a7742331ec1915d4be1b015a881722878f1634cf06939a8c5dab7`，96份receipt/192原日志另加seal，自身及105登记group当前gone/noPG/index空、原1790scope和5包binding重核。协调者正式确认PG RETURNED。

**协调者审计副作用明确保留：** 独立build审计直接调用原A3 `compare`，其中成功reader经 `python_existing → HostJournal.open → os.fchmod(0600)` 重开已经封存的journal，改变224文件ctime。新增 `full-03-metadata-effect-independent-execution-01` 实际exit0，逐条重核39927记录，恰好全部224成功reader受影响且ctime落在该审计intent至receipt期间；所有内容/size/mode/uid/gid/device/inode/mtime/target及其余39703记录完全不变。原manifest/receipt/result未覆盖，不声称原lstat相等。新增 `full-03-a3-comparator-ctime-mapping-01.json`152793bytes/SHA `28bd409338e6fb91189ff07688f041b1790134612a14af27d0d0bccf1f38037f` 明确原/新ctime与原因，artifact审计逐字段绑定该映射。此为协调者测试后元数据操作记录，不是产品或当次source/build漂移；后续比较器只允许在逐bytes核验的私有journal副本上执行，并核原outputs before=after。

原提案tamper false/whitespace两项位置与冻结 `m1_a3_review_controls.py` 的digest/whitespace/false顺序不同，实际完整43 label/argv/expected集合一致；独立审计按冻结实现精确次序核合，原错误顺序断言失败保留。artifact审计中helper的logs、duplex的returncode/launch及有意cleanup失败receipt schema读取错误也保留，后续按各原schema及当前OS groupgone核，不改历史失败标志或产品控制。协调者首套接纳记录 `full-03-independent-acceptance-01.json`6362bytes/SHA `b69c13ce9ad8a2da561a046c393d7d55cc3056abdb8d9324f88557390c5b2c28` 固定全部原结果及五binary身份，明确A4 UNVERIFIED/M1 INCOMPLETE。

现已另行调度同pair **仅一次fresh full04** 并分唯一PG owner；新Q为 `v25-m1-a4-full-archive-resume-execution-closeout-20261111-04`，沿用03的wrapper/schema，只允许batch/path替换。运行前重新核13GiB/noPG/身份/fresh04；原43/所有case/资源期限不变，全新home/target/build，禁止ROOT修改、retry、pack或Git写。04真实结果及独立核验仍待；不得以首套或准备替代双fresh要求，A4仍UNVERIFIED、R01–R11 FULL_VALIDATION_OPEN、M1 INCOMPLETE。

## 补全依赖准备已独立核验／仅调度 fresh full03（历史）

新准备 `prompt-exports/v25-m1-a4-archive-dependency-repair-preparation-20261111-01` 已Completed/PG NOT_TAKEN。精确manifest 1790条、427897bytes/SHA `749b1a764c247c4dbb27af06b78352d5c73a0784e9174fe01bb741238ec8dcb6`，37份已完成receipt/74份raw另加seal receipt及两日志。binding SHA `51a4ac61ff4873d7c5838edd57364cd06894daff1ad6a2e0c620681d0d37c3f5` 绑定5包39395条，协调者已独立全核原archive/manifest、恢复mapping、完整bytes/metadata/xattrs；本次再次verify_bound确认当次真实身份、exact set及source保持。

完整A2输入已实际prepare/verify一次：224813，requests116453488bytes/SHA `c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e`，case-set57355177bytes/SHA `c052c969cf28daec7c659071d83d2e908b76a2865b76b4084a7538ac9d286511`，期待SHA `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`；原H helper25210观察/原profile及OS deny-network保持。A3实际prepare762，原generator以真实seeds0/1生成并逐bytes核冻结fixture。初次parent OS whitelist/nested sandbox、错误PYTHONHASHSEED=0-02、postflight将synthetic receipt误当actual owned的失败原脚本及日志均保留；后续仅完成未完成义务，不回填原exit1，不重跑A2掩盖。父输入预检使用Python audit拒socket/非白名单子进程，不声称父OS sandbox生效；H helper原OS guard保持。launcher不独立监视xattrs，RSS硬限制未生效，限制明确保留。

协调者 `dependency-preparation-independent-final-03.json` 及 `dependency-preparation-independent-execution-03/command.json` 实际exit0/stderr0/groupgone，独立核1790 exact set/lstat/SHA、38份真实receipt/76logs及当前groupsgone、38controls、所有执行版本、原outer/helper bytes、新三个启动脚本仅binding/03-04替换、完整43命令模板及A2/A3/hash/helper、5包39395当次绑定、source/Python before=after=current/noPG/index空/free>=13GiB。协调audit01字段读取、02未对fresh控制名称迁移的误断言失败保留，非产品失败。

现同A4 pair `AA843A5B-17BC-4321-99C1-73D9D38F757B` 仅获一次full03及唯一 `A4_COORDINATOR_SOLE_PG_OWNER`，按新P的准确未执行命令启动。03需全新home/workspace/target/build及43命令、A2224813/A3762/三锁/229责任/27detector/24672PGNUM/seeds0/1/25、所有原期限/资源/正负控；无ROOT修改、自动retry、04、pack或Git写授权。04必须待协调者独立审计03后另排。A4仍UNVERIFIED、R01–R11 FULL_VALIDATION_OPEN、M1 INCOMPLETE。
