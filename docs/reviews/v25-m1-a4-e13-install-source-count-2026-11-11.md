# v25 M1 A4-E13 安装来源计数诊断

**2026-11-11 存储约定更新：** 用户授权将全部 `prompt-exports` 压缩至相邻 `prompt-exports-archives/`，核验后删除展开副本。每次使用前解压并核验，使用结束后重新压缩核验再回收；见[归档使用约定](v25-prompt-exports-archive-policy-2026-11-11.md)。本页历史size/SHA及PASS/FAIL不变，原bytes保存在包内；解压新inode/ctime须有显式恢复映射，不改写旧manifest。本次存储回收不改变A4 UNVERIFIED／M1 INCOMPLETE。

**A4 UNVERIFIED；M1 INCOMPLETE。** 本文是动态执行记录，不是冻结规范或放行 receipt；全部历史失败、归档、targets、cache 和 PG runtime 保留。

## E13 PG-only 已通过及三项独立核验完成（2026-11-11，最新）

实际恢复核对：指定物理ROOT及binding `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` 一致；branch `v25/m0-baseline`、HEAD `324ca7396b7f72ce5de8555766162bed618a630f`、无upstream、暂存区空，全部M1未提交。691源/18owned候选仍为 `47425f4ba22309f7d92a1fb1535ecc4a6a069e6f7778bbc5a19167f4fa668db6`；A2/A3 release SHA重新核合。8个直属RepoPrompt child均Completed，A4 pair `8F98929B-6640-45A6-BEC4-4EFF74CCDC08` 已PG RETURNED。

本次真实 `prompt-exports/v25-m1-a4-pg-only-e13-diagnostic-20261111-01`（H）及兄弟 `-launcher`（L），driver/entry/outer/launcher均exit0，preparation controller wrapper亦exit0。结果为 **PASS_PG_ONLY_DIAGNOSTIC_NOT_ACCEPTANCE**；没有新Cargo/home/target/build或本次A2/A3完整回归。新474 harness与历史E10编译0e14保持分离；历史driver 7978512bytes/SHA `1fd237a0ba99a0c5bf0b3b189168ddb2b84aa0a841a4c22225e2d52a593fecd6`，不能称为474新build。

协调者三项独立检查均实际exit0、stderr0、owned group gone：

| 执行目录（相对CR） | result路径（相对CR） | bytes / SHA256 |
|---|---|---|
| `e13-pg-core-evidence-independent-execution-01` | `e13-pg-core-evidence-01-result/result.json` | 605 / `ddd522ae3f5e3617e94cc3f29c4812f755f39d79dd440cddd4f63748cf77d5d8` |
| `e13-pg-obligations-independent-execution-02` | `e13-pg-obligations-independent-02-result/result.json` | 495 / `16aa144d76553a34a96dac6a8b6245502723af91e40c209fae8bb355e9f55778` |
| `e13-pg-artifact-independent-execution-01` | `e13-pg-artifact-audit-01-result/result.json` | 696 / `d94ea32bbfb869ae6ef0a0427725388ac37f3ef844d7ed5d39c4ad10839dcdb1` |

核心核验逐line比对25141原frames/callbacks，24959 result加2 startup-result对应24961 responses；24672 numeric按冻结顺序和原compare全部通过。真实直接来源输入 `H/batch/a4-install-source-inputs-before-validation.json` 为86872bytes/SHA `eaab3739a960058ba1d995ece3c991259abd157ab653f5e710d3c8515ef50979`，含8独立install_rows/P_hex及16 source_results。关联按真实 `response.output.value`，不是完整envelope；两个startup-result保存层级亦独立区分。SQL预校验与最终witness各40298070bytes/SHA `440cbb114823b2e113bec17d4a2a02520a335102a08e15aa3aa49971d73813e3`，原validator核62pairs/24861calls/75565statements。全部24961保存output与原帧payload核同，27精确detector ID/reason、229冻结义务/检查/实际request链接及权限证据核合；B3资格仍NOT_GRANTED_B3_REQUIRED。

封存 `L/artifact-manifest-final.json` SHA `ce768f4c7fcf01ee09d9a3980ca9883fb8accb4cf889994a5ab481421212ff57`，精确三scope OUT/LAUNCHER/PREPARATION共19739项（16527file/3212dir），只排除该manifest自身。逐项lstat/mode/uid/gid/device/inode/size/SHA/exactset全部核合；38份原receipt/76原logs按owned及duplex真实schema核对，预期cleanup-negative原false保持，39登记groups当前均gone、实际ps无PG、index空。必须存在的source-python/native/historical-build前后文件全等。新controller相对E12仅七项明确路径/身份替换，原diff与实际self-source全bytes相符；全部原义务、监视及门槛保持。唯一文件权限例外为真实BINARY_DRIFT负控 `OUT/batch/a4-detectors/driver-mutated` 0700，其余文件0600/目录0700；未给通用豁免。

原fixture终态 **NORMAL_DISPOSABLE_REMOVED / CLOSED**；实际runtime `/private/var/folders/s7/nqsvqzc17pz9bh_71pfc2nv40000gn/T/v25-m0-pg-4efglgmj` 不存在，无需且未造copy。1097资源采样，maxallocated804741120/minfree6451142656，trigger空。原只读postflight `L/final-postflight-execution-01` 的exit1保持：私有断言错将payload与整个envelope比较；不改0、不重跑、不当产品失败。未执行draft及源构造SyntaxError的历史说明保留，不补造独立receipt。协调者obligations审计01误导入case_plan导致ImportError/exit1亦保留；02直接使用冻结fixture，不修改产品输入，说明在 `CR/e13-coordinator-pg-audit-errors-20261111-01.json`。

**A4仍UNVERIFIED，R01–R11 FULL_VALIDATION_OPEN，M1 INCOMPLETE。** 下一步是原pair单独首fresh full，然后协调者独立第二fresh full；须同474候选、全新home/target/当次build、完整39+4/A2 224813/A3 762/三锁/229/27/24672/seeds0,1,25及全部feature和负控，不复用旧binary当full。受审未执行提案在 `prompt-exports/v25-m1-a4-install-source-count-repair-20261111-01/full-proposal`。本轮free初测6276128768bytes、后测8426377216bytes，均不足full启动13958643712bytes（13GiB）；不启动full、不降门槛、不删除历史。B1正式接线继续等A4稳定放行，现有B1/B2/B3/C1私有准备保持原状态。完整M1授权继续有效，无新一般review、删除、暂存、commit、push或main操作。

## E13封存独立核合／唯一新PG诊断已派（2026-11-11，历史）

原pair已Completed/PG NOT_TAKEN。repair artifact-manifest-final.json1886项（913file/972dir/1 intentional symlink），SHA `99b3aa89728167470d36364bc7b1e5cdb23ddb3fbb76a9837d41edca18a1dbcb`。协调者CR/e13-artifact-independent-execution-02实际exit0/stderr0/groupgone，result1735bytes/SHA `d8efd1f8f696d2e00b6b027e9f06baa9d1051e15989dade214bfb9c90e233888`。精确1886工件/40receipts96logs/84来源控制与fresh正式static结果、9组稳定控制完整bytes和其余运行时观测、691逻辑闭包/所有intent私有源版本、旧1871及2301manifest/native/历史build125包7997源与五binary、92资源采样和48实际groupsgone/noPG/空index均核合。原cleanup-negative groupgone=false及8秘密poison launch-only无receipt的预期后置保留，不补造。原symlink含完整device/inode；协调者口头误读已纠正，当前补录为空。审计01错把launch-only嵌套identity当flat导致KeyError/exit1，原脚本receipt/log保留，02按真schema完整核合；不转作产品失败。两项pair私有扫描/postflight失败亦保留，不拼接旧候选PASS。

现仅另派同A4 pair8F98929B-6640-45A6-BEC4-4EFF74CCDC08一次 `pg-only-e13-diagnostic-20261111-01`/-launcher及唯一PG owner，新私有准备 `pg-only-e13-execution-preparation-20261111-01` 仅精确更新controller实际路径/身份与新OUT，旧受审七提案/repair只读。启动重核身份/noPG/free>=7GiB；协调者即时free8216870912。完整229/27/24672/seeds及所有floors/deadlines保持，无ROOT/Cargo/newhome/target/full/自动retry/Git写。新474 harness与旧E10编译0e14分离。实际PG结果待核；PG-only全绿仍不授A4release，最终同候选双fresh完整/R01–R11仍OPEN，full13GiB未满足，不删历史不降标准。

## E13 新候选独立核验（2026-11-11，历史）

实际绑定/物理root/HEAD324ca739/branch v25/m0-baseline/no-upstream/完整Git状态和空暂存区已重新核实；A2/A3 release SHA再次核合。原A4 pair仍执行本次无PG窄修，PG NOT_TAKEN。新候选691源/18owned为 `47425f4ba22309f7d92a1fb1535ecc4a6a069e6f7778bbc5a19167f4fa668db6`。

协调者 `CR/e13-source-independent-execution-01` 实际exit0/stderr0/groupgone，result1230bytes/SHA `57323c77ff3d7efc2eccf88be033515c58c73b0b5f0ec2e5e1a46a10863e1a91`。旧新1382逻辑对象逐bytes核合，精确两文件变化、另689/Python/全部Rust不变；可逆diff及AST证明旧descriptor/I/digest主体不变，仅新shape helper、run_pg校验前直接保存输入、两个来源计数接线和contracts窄控制/hook。

协调者 `CR/e13-independent-static-execution-01` 实际exit0/stderr0/groupgone，同候选fresh正式 `test_m1_a4_db_clock.py --static-only --seeds 0,1,25`；result309bytes/SHA `26a2530f767ecbfedef11c9fe573e353bf0c4d0911a4b3c6a5c188e051d859de`。新增84具名synthetic控制完整保存，install-source-controls.json7659bytes/SHA `080da3942f964f01e5a218ff9bf2dc9539165a2086b42c0cd50afcec61e0e5d0`。不是原PG独立capture或A4放行。

协调者 `CR/e13-proposals-independent-execution-01` 实际exit0/stderr0/groupgone，result3393bytes/SHA `74c29bbc119968fe1db8ecfe4029b4ea79137b2029b4716e7c19bd7aff473407`。七未执行脚本相对E12精确身份/路径rebase，12monitor AST及完整229/27/24672/seeds/39+4/A2/A3/三锁/floors/deadlines保持，六future路径缺席；新harness与历史E10编译身份分离。

pair封存初次归档扫描失败及postflight误置ps于拒网sandbox的失败均保留；只读终态核对另在新references-after-02及owned wrapper完成，不重跑产品控制。最终manifest/命令索引及实际Completed仍待协调者收回和独立核验，不据此提前启动PG。最终同候选两fresh完整/R01–R11仍OPEN。

## 真实 E12 fresh-02 失败

ROOT691源/18owned aggregate仍为 `bf8a7b151ff8681e58d0501893a0ab8234a62524f6a546d7090ecda09aa0939a`。新私有 `pg-only-e12-execution-preparation-20261111-02` 只修预检排序/新路径及真实外层receipt；受审repair提案不改。实际唯一PG运行 `pg-only-e12-diagnostic-20261111-02`/-launcher，driver exit0，而entry/outer/launcher均exit1，原reason=`a4_install_source_count`，栈为run_pg→check_install_sources。controller外层exit0仅表示包装流程完成，不能替代三个原exit1。

本次真实prevalidation与最终SQL witness均已落盘。协调者 `CR/e12-fresh02-sql-record-independent-execution-01` 实际exit0/stderr0/groupgone，直接当前ROOT validator在业务recursionlimit1000核实际record，62pairs/24861calls/75565statements通过，原bytes保持；result631bytes/SHA `11c51d0e760711a96bfb9ab818534e593f391bd6c92415f13a900cb6b2dac341`。27detector/229责任receipt和后续permissions尚未到达，不以driver/SQL通过代替。

原fixture terminal真实为CLOSED/FAILED_RUNTIME_RETAINED；受审post-exit helper实际exit0，原runtime与稳定原bytes副本保留。pair已Completed/PG RETURNED；最终scoped manifest及核心证据已由协调者独立核合，详见下文。

CR=`prompt-exports/v25-m1-e05-resume-coordinator-20261110-02`。

## 独立无PG计数诊断

`CR/e13-install-count-diagnosis-execution-01` 实际exit0/stderr0/groupgone；result1560bytes/SHA `87037dd14e8accccc4ae7c4a190ffc277bd713e98e0230e152f1f08e368ffe36`。冻结 `m1_pgnum_gate.TOKENS` 为8项：原六项1、1.0、-0.0、1e-5、1e16、1.25，加scale样本1.2300及精度样本0.123456789012345678901234567890。原setup_installs逐TOKENS创建真实public lifecycle；原Replay.generate逐实际install_rows各发host_run_pins与host_scope_installs。

本次原 `a4-responses.json` 实际包含恰16个唯一 `A4-INSTALL:0..7:<reader>`，精确顺序/索引/两个reader/原request-parent-output完整核合。`check_install_sources` 仍硬编码rows6/results12；`responsibility_receipts` 的pgnum_sources另硬编码source_results12。最小计数复现用明确声明的8个None占位rows及从原responses导出的16结果，原checker在计数处精确拒绝a4_install_source_count；占位不是原install_rows，不宣称其余descriptor/I验证已通过。

原install_rows及其独立owner SELECT descriptor::text的P_hex若未落盘，无法从返回的P重建为原独立capture；缺失照留，后续新运行需直接保存原来源输入再校验。严禁从旧失败responses回造该独立来源或回填旧receipt。

## 失败工件独立核合与E13正式派工

pair已Completed/PG RETURNED。新manifest位于02-launcher/artifact-manifest-final.json，四scope OUT/LAUNCHER/PREPARATION/ORIGINAL_RUNTIME共2301项（2216file/85dir），SHA `793849f9aade96013d29b5c36a28d0c9ea5ffa48ec06f148817ee48264f659f0`。

协调者 `CR/e13-fresh02-core-evidence-independent-execution-02` 实际exit0/stderr0/groupgone，result801bytes/SHA `0b05413ba414478163e2fca7a2b65d515650dc33d5d9001d30b6748d6f75f1d7`：25141原帧与callback逐line size/SHA核合；24959result+2startup-result对应24961原保存responses，24672numeric按冻结顺序原compare全部通过，16实际安装请求/返回、62pairs/24861calls/75565statements、SQL双写各40298070bytes且SHA均 `9670c489c3afad6bed0ef49c941133a0822c9b6394b0e46a20950821080c22d9`、原runtime与980file/29dir副本逐bytes、source/Python/native/历史build125包7997源和三exit1/driver0/controller0分离核合。992原资源采样，maxallocated405757952/minfree9331183616，trigger空。core01误要求response仅对应result、漏两个独立startup-result，协调审计FAIL原样保留，02按原Replay.event核合，不是产品失败。

`CR/e13-fresh02-artifact-independent-execution-02` 实际exit0/stderr0/groupgone，result501bytes/SHA `d9c41c4b7804704ade394f0a587560fa5049cfb16e9dac344bf65c227f6049c4`，逐2301精确工件size/SHA/mode/owner/inode/exactset、38实际receipts/76logs、39登记groups当前gone/实际无PG、空index和最终source一致核合。artifact01错读rawlogs为数值，协调审计FAIL保留；02读实际list及duplex/owned两schema，不修改原receipt。原install_rows/P_hex独立capture ABSENT与27detector/229receipt未到保持，不补造。

现仅续派同A4 pair `8F98929B-6640-45A6-BEC4-4EFF74CCDC08` 在新 `prompt-exports/v25-m1-a4-install-source-count-repair-20261111-01` 进行E13 suite/contracts窄修及无PG控制；PG NOT_TAKEN。新根预冻结1GiB/start4GiB/free2304MiB/600s/RSS2GiB/file512MiB，原691逻辑引用+两个变化bytes，不复制整档。派工free9282146304，仍不足full13GiB。无PG/Cargo/newhome/target/旧binary执行/full/自动retry/Git写；新实际候选、manifest、控制和未执行提案须另行独立核验后再单独分PG。所有历史保留，最终两fresh完整/R01–R11仍OPEN。

## 下一窄修边界

已证冲突支持A4-only计数及精确来源集合接线修复，不支持删除额外两token、修改冻结helper/TOKENS/corpus/compare、降低PGNUM覆盖或授予B3批准资格。原失败封存独立核合后，现已单独续派原A4 pair仅suite/contracts窄修、新691候选原bytes映射、完整ROOT无PG正负控/fresh正式static及未执行新PG-only/双fresh full提案。不得在当前失败run自动修源码重试。

期望修复绑定冻结8token及16个确切(index,reader)组合，拒绝缺失、重复、额外、错索引、错reader、错token及来源替换；保留原I五字段、descriptor完整bytes/span、pin digest、P独立来源及A=NOT_GRANTED_B3_REQUIRED规则。两个旧6/12点必须一起更新。未来真实run在校验前保存原install_rows与source_results的直接输入；不能把声明synthetic正控当原PG来源或批准资格。全部229/27/24672/seeds0/1/25和R01–R11仍保留。

最终同候选两套fresh完整home/target/build/full仍OPEN。full启动13GiB未满足，资源问题待答，不删历史、不降标准；A4 UNVERIFIED／M1 INCOMPLETE，继续整个M1。
