# v25 M1 A4-E12 SQL 调用投影与非法 UTF8 见证诊断

**A4 UNVERIFIED；M1 INCOMPLETE。** 动态实际记录，不是冻结规范或放行 receipt。原 E11 诊断实际失败保持，不回填历史；所有证据、runtime、归档和旧候选保留。

## 最新转接：E12 fresh-02失败已独立核合，E13窄修中

fresh-02实际entry/outer/launcher1、driver0/controller0，reason a4_install_source_count，pair Completed/PG RETURNED。2301四scope manifest793849f9aade96013d29b5c36a28d0c9ea5ffa48ec06f148817ee48264f659f0、38receipts76logs/39groupsgone/noPG及核心证据均独立核合；SQL双写实际通过，27detector/229receipt未到。冻结TOKENS8/实际16来源与A4两个旧6/12计数冲突已具名独立诊断，现原pair仅E13 suite/contracts窄修/无PG验证/新身份与未执行提案，无PG/Cargo/full/Git写。原install_rows及独立P_hex缺失保留，不从responses回造。最新证据/hash/边界见[E13记录](v25-m1-a4-e13-install-source-count-2026-11-11.md)；下文为E12各时点历史，不能据其旧待执行段重启fixture。A4 UNVERIFIED／M1 INCOMPLETE，双fresh完整/R01–R11仍OPEN。

## 当前事实（E12历史时点）

本轮恢复已核 binding、物理 ROOT、branch `v25/m0-baseline`、HEAD `324ca7396b7f72ce5de8555766162bed618a630f`、无 upstream、空 index。当前 A4 691 source /18 owned aggregate `43cf093e9ad7ff24ffe3768012beff18d59ff2efecc7ba42dc2f369c7586d72a`，A2/A3 release SHA 保持。E12 ROOT窄修现已实施，当前691/18owned aggregate为 `bf8a7b151ff8681e58d0501893a0ab8234a62524f6a546d7090ecda09aa0939a`；本段43cf是开工历史身份。协调者已完成源码、实际检查及封存工件/七提案独立核验；窄修run Completed/PG NOT_TAKEN后，另行续派一次新E12 PG-only及唯一PG owner，实际结果待收回。详见下文最新封存段。

E11 新 validation 的协调者完整审计 `CR/e11-validation-independent-audit-03` 实际 exit0/stderr0/groupgone，result SHA `34972ab3e84886d27dfaffdb4c0940588f8aad0ceff5577667da99f2f200094c`；2320新工件/5028旧工件/50receipts100logs/22原输入版本/250命名控制及14 ROOT控制、两写、source/native/历史build稳定及58groupsgone/无PG核合。`CR/e11-validation-supplement-02` 实际 exit0：精确14 ROOT case ID/结果、444条原始资源观测核合；summary 的 max_command_seconds116.504659666 是最后资源采样时刻，owned receipt 实际 duration117.478998416，分别保留且都低于600秒。原repair超768MiB、两项cleanup缺证、新postflight索引exit1保持，不作blanket PASS。详情见 [E11设计对账](v25-m1-a4-e11-design-reconciliation-2026-11-11.md)。

随后唯一 PG owner 原pair执行一次 `prompt-exports/v25-m1-a4-pg-only-e11-diagnostic-20261111-01` 及兄弟-launcher。新harness43cf与历史编译0e14明确分离。实际 entry/outer/launcher 各 exit1，driver exit0，原安全栈指向 `validate_sql_record` 的 `a4_sql_call_count`。真实首份 `batch/a4-sql-observations-before-validation.json` 40298358 bytes/SHA `672a269290185f509057b4aaa3e417022ef504e6e90b54647f2ab793aad22a6f` 已落盘，包含62 pairs、24862 calls、75565 statements。第二 SQL 见证写入、27 detector、229 responsibility receipts 尚未完成，不能由driver成功代替。

CR = `prompt-exports/v25-m1-e05-resume-coordinator-20261110-02`。下面诊断均在无PG子进程、业务递归1000、原record bytes不变、ROOT不变下执行，不冒充本次或历史完整验收。

## E12-01：明确 pre-BEGIN 关闭被记为 SQL 调用

`CR/e12-call-count-diagnosis-01` 实际exit0/stderr0/groupgone，以原validator复现原reason。逐PID数量只有pair49/control/pid48831不符：实际transactions0，ledger1，唯一记录 `A4-PROTOCOL-DRIVER_CHANNEL_CLOSED:0` 且optional=true。其余PID数量相等。

Rust `fault_case` 在 `channel_closed` 情况不设置hold，于尚未poll的RPC future前注入ChannelClosed。其他driver_error/ok/panic/abort/drop先hold query；不能混同。Python `call_projection` 对所有fault统一投影一条optional SQL call，而validator的optional只容许已有BEGIN但无query，仍严格要求事务与ledger长度相等。已知事实支持窄修明确pre-BEGIN场景的零SQL投影；不支持一般跳过optional、放宽call_count或忽略未知SQL。正式投影和真实result证明/负控尚待pair实施及独立核验。

## E12-02：冻结非法 UTF8 SQLSTATE 未进入见证码集合

先在内存仅移除上述一条attempt，原validator继续失败 `a4_sql_unwitnessed_parameters`，见 `CR/e12-call-projection-repro-01` 的实际exit1及原栈。该次是有效诊断失败，不是产品源码修改或PASS。

`CR/e12-parameter-diagnosis-01` 实际exit0/stderr0/groupgone，逐对所有ledger/transaction参数规则只有 `A4-PGNUM:SOURCE-invalid-utf8` 不符：call.bind_error=`22021`，row.executed=false，row.parameters=None。原冻结corpus该case为pg.status=`rejected`、sqlstate=`22021`，source.hex=`22ff22`。原名单包含22P02/22003/22007/22008/22023/22P05，漏22021；不得替换corpus、compare、expected、SQL或编码器。

`CR/e12-two-defect-memory-repro-02` 实际exit0/stderr0/groupgone：只在声明内存记录去掉这一条pre-BEGIN attempt，并临时克隆validator加入冻结22021，完整原记录其余SQL/参数/11core规则全部通过；追加未记账BEGIN仍被 `a4_sql_call_count` 拒绝。ROOT原validator、原记录bytes不变。这只是下一窄修依据，不是该失败批次通过。该脚本01误将冻结status写作error而在assert处失败，02按真实rejected核证；01保留，不改expected。

## 失败批次独立核验与正式E12派工

pair已Completed/PG RETURNED。精确scoped manifest2291项/SHA `608bd3540b8d4e06bf00c3a624336b3a9166be1b42ba66246df7bb2031de2ce1`，范围仅新out、新launcher与本次归属明确的原runtime。协调者 `CR/e12-diagnostic-artifact-independent-audit-02` 实际exit0/stderr0/groupgone，result864bytes/SHA `a9422d319a084ac53a68b7aaf9cffe58ad800c45fb14efe63d1f200a2349b713`：2291工件精确集合/size/SHA/mode/uid/gid/device/inode、40具体receipts/80logs、25141原frame与callback逐size/hash/order、24959result/24672numeric原compare全部核合；source/Python/native/历史build125包7997源稳定。980file/29dir原runtime及只读副本逐bytes核同，真实fixture terminal为CLOSED/FAILED_RUNTIME_RETAINED，postmaster.pid缺席，40groupsgone/实际无PG。审计01错把协议prefix排除在frame hash之外，原失败保留；02按原m1_a4_pg.py:359/377核全raw frame，不改原日志。两份原ps receipt没有argv字段，索引明确保留缺失，未补造；未来提案须显式写实际argv。

资源原577samples核合，maxallocated247209984/minfree8793227264/trigger空。entry owned154.717632166秒/outer160.814027209秒/launcher160.954846750秒，driver54.251419125秒；采样跨度156.769864250秒，二者不混称。全部原失败保持FAIL，不将保全审计exit0当产品通过。独立内存两缺陷诊断result SHA `2839ab10847860ee5c70421af703ee2d23f6d3f4cf226892c6eb32ff3f59d83d`；补充ROOT/资源审计result SHA `ee0b8c4c84137f7fdf2c497a653dcbc260568eb74ce78a71831488b5e8cea887`。

现已同A4 pair单独派新 `prompt-exports/v25-m1-a4-sql-call-projection-repair-20261111-01`，仅suite/contracts两源及新私有根；其他689/全部Rust/common/v24/profile/reference/compare/corpus/SQL不改。明确pre-BEGIN ChannelClosed投影零SQL；22021支持必须限冻结numeric case/NUMERIC_SQL/实际未执行无参数，不扩大一般错误码豁免。须完整ROOT无PG正负控、同真实记录的新声明投影验证、fresh正式static、新691/18owned候选和可逐路径重建的原bytes映射及未执行PG-only/双full提案后Completed。本run无PG/Cargo/home/target/旧binary执行/full/自动retry/Git写；PG NOT_TAKEN。当前free8671473664bytes，冻结新根<=1GiB及原命令/RSS/file/free门槛；689未变原bytes用不可变旧归档引用，两个变化文件新O_EXCL保留，避免无意义重复691归档，不使用symlink、不冒充物理复制。

## 当前ROOT独立验收（工件封存核验仍待）

协调者 `CR/e12-source-independent-audit-01` 实际exit0/stderr0/groupgone，result1253bytes/SHA `1daab9c9a2d9b04d792cf1b466f7b00869d8f45d46db902699db05ccac885946`。旧完整691原bytes重新核同，新旧exact路径相等，仅suite/contracts两源不同；689/Python/全部18Rust不变。AST逐节点证实suite仅validate_sql_record/call_projection两函数，contracts仅source_controls增加一条精确hook及追加sql_call_projection_controls，其他节点保持；两个文件ndiff正反向恢复核合。受限22021分支已明确要求row.parse_error为空，六原码路径保持；当前ROOT新候选bf8a7b15…0939a。

另一fresh正式 `CR/e12-independent-static-execution-01` 实际exit0，stdout328bytes/SHA `dfda91e14e6f9ad2579b75765ee53fad13b0084f819cefbf3e40ee385f9158ed`，stderr0/groupgone；result SHA `68e7db1ae3a840a8de592414da73b2836f4f0e0dfdd6a078e183f301c12d9a4a`。新41项控制的完整结果2931bytes/SHA `a5be7097f51699417db79116e2407f7bc8a7dbc36e4d55d45c565efca2769de4`，包含实际投影/Replay.event、poison/fake_io/closed、原optional/六错误码和绑定/phase/BEGIN/账本/参数负控。

`CR/e12-root-record-independent-02` 实际exit0/stderr0/groupgone，直接调用当前ROOT call_projection，在业务1000下验证完整原快照的新声明投影：24861calls/75565statements，其余原记录不改；恢复一条pre-BEGIN attempt、错角色22021、伪parse-phase均被拒绝。独立预期编码40298070bytes/SHA `cfc8df76fed6e519ae7dafdda65f9c23f2e4334ee556d2d5d8ac217d3242b97c`，将与pair两个实际文件比较；原40298358bytes历史文件SHA不变。result764bytes/SHA `20dc67a433903e5f5e74c27d959faf1543b36f84bc363de23921ab044c83885b`。01误从cases模块导入case_plan，在产品执行前失败，原日志保留；02按实际contracts入口及精确事务顺序验证。

这些检查仅关闭窄修源码/无PG控制部分；没有PG、new Cargo/home/target/full。pair最终manifest/引用map/命令日志/未执行提案及实际终态仍须独立核验后另分唯一PG。A4 UNVERIFIED／M1 INCOMPLETE，最终同候选两fresh完整及R01–R11仍OPEN。

本轮协调审计错误与有效诊断失败的分类保存在 `CR/coordinator-audit-errors-and-diagnosis-20261111-01.json`：六项均保留实际exit1及原receipt/stdout-stderr身份，其中五项是协调脚本字段/断言/frame口径错误，一项是发现后续22021缺陷的有效诊断失败。修正审计后只重核受影响内容，不修改历史或产品expected。

## 封存工件与提案独立核合，PG-only单独续派

原pair窄修run已Completed/PG NOT_TAKEN。repair根 `artifact-manifest-final.json` 精确1871项（909file/961dir/1 intentional static symlink），SHA `0bdb7ac741f2138f850bca8c73ae48032738fb76327859d2143a604a892dde5a`。协调者 `CR/e12-artifact-independent-execution-01` 实际exit0/stderr0/groupgone，result561bytes/SHA `ff5d396d505eb1864a93524f26f823b9ae5f3730709d129640c852d362db8a5b`。逐项lstat/size/SHA/owner/inode/mode/exactset、40具体receipts/80logs、41控制与协调者fresh正式static同、完整691逻辑闭包689旧引用2新bytes及全部旧原bytes、旧5028与2291scopedmanifest重核、48登记groups当前gone/实际无PG、source/Python/native/历史build125包7997源稳定。唯一symlink是正式static的copy-order negative，按lstat/readlink核、不跟随，与候选archive无symlink分别登记。

pair两个实际写均在 `full-record-controls-final/`，各40298070bytes/SHA `cfc8df76fed6e519ae7dafdda65f9c23f2e4334ee556d2d5d8ac217d3242b97c`，与协调者独立预期完全相同。它们是声明NEW诊断record，不是原失败见证；原40298358bytes文件保持。新根allocated99553280bytes低于事前1GiB；416条原始资源采样逐条核同，实际owned时长与末次采样时刻分记；首轮91b控制exit1、历史超额/cleanup缺证仍保留。

`CR/e12-proposals-independent-execution-01` 实际exit0/stderr0/groupgone，result3379bytes/SHA `b91ec7a23f2ee3b1ed07bc3f716245c16c2cea2236b4dce94d04c4ddeb45b9ec`。七脚本逐bytes核对旧43cf提案的精确rebase，仅额外补未来ps receipt显式实际argv；十二monitor函数AST、完整39+4/A2 224813/A3 762/三锁/229责任/27detector/24672numeric/seeds及全部floor/deadline保持，六future路径准确缺席。A2/A3 release、binding/root/HEAD/branch/no-upstream/空index重核。

八直属child均终态后，现单独续派原A4 pair `8F98929B-6640-45A6-BEC4-4EFF74CCDC08` 一次fresh `pg-only-e12-diagnostic-20261111-01`/-launcher及唯一PG owner；准确命令来自已审repair/diagnostic-proposal/PROPOSALS.md，newbf8 harness和历史E10 compiled0e14分开，不称新编译。派工free9651859456bytes，执行端重核7GiB/身份/无PG/freshpaths；无ROOT/Cargo/full/自动retry/Git写。实际结果及终态待核；full13GiB仍不足，旧资源问题待答，不删历史。PG-only即便全绿也不放行A4，最终同候选两fresh完整/R01–R11仍OPEN。

## 首次启动预检误报，fresh-02单独授权

01授权在新私有controller第75行实际AssertionError；旧`tree_identity`按Path组件排序，而expected按POSIX相对路径字符串排序，db.rs与db/params.rs、db/protocol.rs位置不同。协调者 `CR/e12-preflight-workspace-diagnosis-execution-01` 实际exit0/stderr0/groupgone，result1045bytes/SHA `c0afa6bd47d20dd382896650ab737465c4d7d19ebbedd18bc2e8e192cf4f377b`，18条真实路径/size/SHA map完全相同，按path再排序与expected完全相等；非ROOT漂移，不放宽文件集合或hash要求。

原pair按预检任一FAIL不启动终止，已Completed/PG NOT_TAKEN；launcher/outer/entry/driver/fixture都未启动，OUT01缺席，仅01-launcher有preflight失败现场。manifest49项（46file/3dir）SHA `82abcfdfae0129875f903a8e4f24a67926350f4cbaff73e263af86f6dc0d112b`。协调者 `CR/e12-preflight-failure-audit-execution-01` 实际exit0/stderr0/groupgone，result351bytes/SHA `fe13765e02128c5a54dde87ca7d032639993a3031aba6d63b694823635e94440`，逐项精确工件/10receipts20logs/10groupsgone/noPG/source-Python不变核合。原controller外层PID/PGID及独立原始stdout/stderr缺失照实登记，未伪造cleanup；一项封存脚本生成SyntaxError亦保留，不算PG/control receipt。原FAIL不改PASS。

现单独续派同pair一次fresh `pg-only-e12-diagnostic-20261111-02`/-launcher及唯一PG owner，在新私有`pg-only-e12-execution-preparation-20261111-02`仅修确定排序比较/新路径及保存外层实际owned receipt；原01/repair及ROOT不改。完整义务、资源门槛、UV4和新bf8/旧E10编译0e14分离保持，无自动retry/第二fixture/Cargo/full/Git写。实际结果仍待收回；A4 UNVERIFIED／M1 INCOMPLETE，最终双fresh完整/R01–R11仍OPEN。

## 接续边界

恢复先核该pair新E12 PG-only真实run终态、原始结果与PG所有权，不并行启动fixture；本次窄修及七提案已独立核合，不从旧43cf提案执行新fixture。不得在封存根回填本段新诊断。正式新候选须归档旧691/18owned、具名exact差异及新身份，完整正负控和fresh正式static；提案未执行直到协调者独立核验后另行分唯一PG。禁止ROOT改业务SQL/reference/corpus/v24/common、禁止自动retry/并行PG、禁止放宽资源门槛或删历史。最终仍须同一候选两套全新完整home/target/build/full及R01–R11闭环。
