# K1.1 · 单一产品 schema 与受控写入口 · DSH_ORACLE_PLAN

2027-01-01 · **P1 已尝试但未取得独立计划，未进入 P2/实施；不可据此判 PASS。** 基线 `f68839062ecd69c0e53a07b848490a34270cfc56`，本地 `main` 与 `origin/main` 一致；冻结 K0 工件无差异。唯一写者、验收与收尾负责人为 DSH 主代理。新关联 Git worktree：无。此卡不领取后卡，不作阶段提交推送。

## E · 材料与边界

- [核心 §2](../designs/v30/core.md#L39-L55)、[§2.2](../designs/v30/core.md#L70-L84)、[§5](../designs/v30/core.md#L175-L199)、[§10](../designs/v30/core.md#L285-L295)，以及 [K1.1–K1.6](../designs/v30/roadmap/k0-k1.md#L75-L109)：持久事实、事务控制、已发布流是同一提交域里的不同记录，不同步两套实验 schema。首个产品命令另归 K1.2；先有决策点，不启动模型。
- [V29 events/requests](../../v29/cordis/schema_v1.sql#L563-L606) 同时约束全局和实体顺序、固定请求字节；[保护触发器](../../v29/cordis/schema_v2.sql#L6478-L6481) 针对不同变更命令分别安装。保留实体身份与拒绝思路，不照搬全局分配器、V29 角色、双 schema 及控制逻辑。[V29 实测](../../v29/tests/test_cordis_role_audit.py#L425-L470) 在真实受限身份逐条执行 SQL，期望 `42501`，比仅查声明强。
- [持久化探针](../analysis/v30-durability-probe.py#L62-L112)：先分配的序号晚提交可漏读；同一 run 的控制行与事实回滚后观察者两者都看不到，受控头行序号可再次分配；结算回滚不留收据或可见记录。探针只作对照，角色、数据形态、实现均不导入。
- [K0 验收矩阵](../reviews/v30-k0-conformance-matrix.md#L7-L19) 的合流摘要已发布；不重跑 K0.7。[发行合同](../../v30/contracts/pg/distribution.json) 的 11 个 PG 18.4 制品已本地核验。[扩展清单](../../v30/contracts/pg/native-install.json) `82b1898e…0f332` 固定 `pgagent_blood` 0.1.0，扩展 schema `pgagent_native` 仅承载受信校验，不是第二套产品 schema。[版本 SQL](../../v30/pg/extension/pgagent_blood--0.1.0.sql) 声明 `check_offer(bytea,bytea,bigint,integer)` 是 invoker、固定 `pg_catalog`、撤 PUBLIC。[K0.6 门](../../v30/tests/k0/test_native_boundary.py#L203-L262) 提供 Unix-only/SCRAM 与独占安装路径对照。
- 两份历史正式出件的三项安装字节各自匹配 pin；只复制这一套、不用链接，已在独立私有稳定位置以只读权限回读，实际 K1.1 gate 只消费该稳定输入。不会直接使用历史目标、PGDATA、socket 或候选目录。Vigoo Git、Wasmtime 52.0.1 依赖闭包、真实 Rust 1.99.1 和 Cargo 目录源已按原锁核验；默认 bridge/stdlib kit 仍缺，后续需要 Blood 源编译时先补齐，不影响 K1.1 的纯 SQL 门。当前无 K1 产品构建、PG 启动、下载或 Rustup 代理调用。容量按仅安装已验证扩展的路线取 2 GiB 双轮额度，保留 10 GiB，通过开工预检。实际执行前重查。

## P0 · 可反驳候选

两份原生只读探索已回读。采纳 V29 `session_user` 的身份取值、不采纳其全局序号及占位体；采纳 K0.6 保持运行登录与一次性安装登录分开，不解封旧 K0 环境。采纳缺 pin 用特权连接打约束层、缺扩展后查目录零残留、权限负例必须实发 SQL。不采用探索草案中 `publication` 外键或给求值登录直接授予原生函数；前者归 K2.4，后者会扩大面。K1.1 的测试夹具不能声称验证尚不存在的 `start`、真实执行收据或预算业务。优先用静态登记，避免把未来 ABI 变成可调用函数；迁移可由一次性私有安装会话执行，不增加产品运行登录。

1. 在 `v30/pg/migrations/` 顺序登记首个 `*_k1_*.sql`（并在该目录记录编号、顺序和 API 合同）；测试入口只有 `v30/tests/k1/test_schema_writer.py`。不改冻结 K0 文件。迁移安装者不是运行者：同一迁移事务先在 catalog 校验实际安装的扩展名、版本、schema 和精确函数的扩展成员身份；缺失或错版本，拒绝并独立读回零 schema/role 残留。先定义稳定 SQLSTATE，再写测试。不在迁移里自动安装、伪造 `check_offer`、引入预装扩展之外的 SQL-only 降级。
2. 单一产品 `pgagent_v30`；非超级用户 NOLOGIN owner，五个职责角色互不继承、与 owner 无成员路径，受信启动器才签发最小 SCRAM 登录。`pg_catalog` 优先、`pg_temp` 最后，应用对象全限定；显式和默认 PUBLIC ACL 都关闭，以真实登录和 effective ACL 同时检查。运行角色对基表/序列无 DML、DDL、角色切换权限。只读候选用 `session_user` 与受信 session/主体绑定过滤，在 `status_v1` / 必要的流读取提供显式列白名单，不返回私有事实内容、`next_state`、请求、候选制品引用或“其他主体存在”信号。回收 K2/K4 的身份生命周期与订阅设计不进卡。
3. 最小对象：session/command/run，静态 run pin 及快照，决策点及其后续引用，effect/attempt、独立发送边界、receipt，私有 `run_fact` 与最小 `stream_head`/`entry`。使用必要的唯一约束、正序号、非空的同 run 复合 FK；本卡不创造 catalog/activation/publication 对象，pin 的 K1 目标是静态，不冒充 K2 发布。余额/状态控制行字段只按本卡约束与明确交接需要建，不预实现扣款、策略消费或调度。事实序号与流序号各从事务内头行分配，私有追加不占公开序号；不以 sequence 值冒充提交顺序。保护面不赋直接表写；按需要区分不可变历史与未来版本化入口可更新的控制行。
4. 七个 API 在迁移目录的版本化静态登记中声明 ABI（参数、结果、角色、后续归属），不创建、授权或模拟可调用占位写者。候选：命令 `start_v1(session_id uuid,request_key text,request_frame bytea)` → K1.2；求值 `claim_decision_v1(run_id uuid,point_no bigint,request_key text)` → K1.3，`accept_v1(run_id uuid,point_no bigint,try_no integer,revision bigint,binding bytea,loaded_policy_digest bytea,offer_id bigint,next_state bytea,request_key text)` → K1.4；执行 `claim_effect_v1(run_id uuid,request_key text)`、`authorize_once_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,fence bigint,request_ref bytea,request_key text)` → K1.5，`record_outcome_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,fence bigint,evidence_ref bytea,request_key text)` → K1.6；`settle_v1(effect_id uuid,attempt_no integer,owner_epoch bigint,fence bigint,request_key text)` → K1.6，正常合成路径赋最低执行职责，恢复者无发送资格，恢复接管权本卡不授予。识别主体/owner 来自可信登录，不从自报字段取；epoch/fence 等是期望 CAS 条件而非权限。结果列和规范参考形式在 P2 锁定，不通过任意 JSON 扩权或改变现有 WIT。
5. 两次全新私有 PG 环境按 K0.6 安装接缝启动并验证 PG/libpq 版本、SCRAM、私有 Unix server/peer、无 TCP、不回退默认库目录、实际扩展版本与模块。用纯净产品库检验角色、无占位函数、只读列和无夹具；另建一次性夹具库、夹具登录仅 EXECUTE 测试专用受限函数，夹具不进入迁移目录和产品包。独立观察连接对比事务前、未提交、提交、注入失败及保存点/外层回滚后的控制行、事实、流头与 entry；故障设计为控制行已被写后追加失败，提交前后验证行级内容/水位与可复用序号。另做普通 `ROLLBACK`，不得把整个闭环塞在一个事务。后续真实发送、收据与预算语义不是本夹具能声称通过的内容。
6. 门输出函数与 grant 闭矩阵（含 `proacl IS NULL` 的默认 ACL、PG18 `MAINTAIN`、宽泛权限和临时对象能力），逐身份执行保护面 `UPDATE/DELETE/TRUNCATE`、直插事实、基表/未授权投影访问（行级拒绝不要求有 SQL 错），以及特权夹具写入缺失/跨 run pin、无扩展迁移。预期 DML/越权 `42501`、FK `23503`；扩展和夹具故障码在 P2 确定。负例前后独立观测无残留，且正例通路启用。报告只含判定、SQLSTATE、计数、指纹及 `not_run`，不含原始日志。两个新集群的语义报告一致方可回写完成。失败现场留私有，正常关闭仅本轮 owned PG，不清理旧材料。

## P1 要求裁决的问题

真实扩展依赖 guard 与目录持久依赖应如何区分？最小哪一组复合键与组织结构足以同时排除无 pin、跨 run pin、无第二状态机，并让后卡只追加？如何证明 `session_user` 的主体正确且语言/客户端不绕过？夹具故障和断言是否足以区分“真的写了又回滚”与“从未走到写入”？七个入口的边界中哪些参数会误交给调用者过多权力？

## P1 · 一次传输，运行时兼容拒绝

只在独立空白后台 compose 页发出一次直接单 Oracle `plan`。发前查共享 prompt、选区、历史和选区树均无材料混入；入参为最小脱敏文字包。关联摘要：源码区间集合 `4b2e57d171793e04b54e4ad6084134b741320b027c9ec2d8c6ade118c603e4a3`，提交给复核的 P0 `05b86608765ebd47aad699711e11abd8d392d6ffe9e9b7badce2fff76768784d`。返回 `providerStreamFailed`：本机 Codex 启动程序未报告 RepoPrompt 兼容版本（要求 ≥0.155.0）。回读同一 tab 只看见失败会话登记，没有通过的计划；未重发、换模型、安装软件或启动其他工作流。原 tab 恢复为本连接路由，未切换用户前台。后续先恢复同一路由的兼容性，再按手册核对原失败会话及已有输入，不把子代理意见当 P1，也不进入 P2。

### 续跑诊断（无重发）

对现有 Oracle 启动器只读核验了版本探测分支：其配置的原生 Codex 可执行文件不可用，固定的 npm 回退路径也不存在；当前 Node PATH 虽有另一处 npm，但未发现可用于该路由的本机 Codex。启动器字节摘要 `6b45f5df2e1f7e52c9a76bc342d7a22570aa76c0072c2460f1f2c2098d9f447b`。本次没有调用启动器、读取认证数据、下载、切版本或改变配置，也没有重发 Oracle。独立只读扩展三件套再次命中安装清单，说明阻断仅在 P1 咨询路由，不在这些 K1.1 输入。待现有路由通过本地兼容版本探测（≥0.155.0），续接原 Todo 并先回读原 P1 会话。

### 专用 RepoPrompt 会话

按用户续接指令，启动 RepoPrompt 并在现有仓库根新建 K1 专用窗口及 K1.1 空白后台复核页；已回读根、窗口、页和空选区。该窗口仅供 DSH 主代理逐卡直接咨询一位 Oracle；不创建 Git worktree，不把产品实施、机器 gate 或 LoopX 回写交给 RepoPrompt。新窗口仍列出原 Codex 路由，窗口隔离不改变缺失的启动器依赖；未发出新的咨询。窗口和标签页的精确定位留在私有任务状态中。

## P2 · 已核对的实施定稿

原兼容失败未启动模型。经当次确认，独立安装官方 Codex CLI 0.180.0，仅更新现有启动器的二进制路径；离线版本检查通过，未更换 Oracle 模型与认证逻辑。在 K1 专用窗口的空白页收到一位 CLI·GPT-6.3 Astra High Oracle 的完整 `REVISE` 计划，两个输入摘要回显吻合。独立检查 E1 的职责与事务、E3 的无占位和分卡范围、E4 的有限对照以及 E6 的实现/安装清单；裁决不作 PASS。

采纳：`pg_depend` 验函数实际扩展成员；真实登录的名称及 OID 共同绑定有效会话；六个 NOLOGIN 角色、显式及对象 owner 全局默认 ACL；非空必需 pin 的同 run 延迟复合外键；闭合的逻辑接缝键；产品无例程或夹具；安全屏障视图；受限隔离夹具正控、真实后置故障与 NOWAIT 对照。缺扩展迁移 `42704`，版本、签名或成员错误 `55000`，非法 PG 版本 `0A000`，重复初始化 `42P06`，ACL `42501`；稳定码是预期，不是实测。扩展 guard 是前置条件，不冒充扩展删除级联规则。

按规范纠正三点：命令键用 §2 的 `(principal,session,request_key)`，不是跨会话去重；§4.2–4.3 规定 offer 与冻结帧按点保存一次，evaluation 只选 try，并不各自拥有不同 offers；K0.6 实际是**管理与运行登录均 SCRAM**，用 Unix peer 路径/服务身份校验，仅测试私有集群，不新增 `peer` 认证通道。公开记录表名使用技术卡的 `entry`；每个 run 事务内单独分配事实和公开序号。公开发布可以由内部 accept 产生，不要求一个空外部 effect；结果无确证时不得满足收据引用。各事务之间不保留连接事务，也不把 SQL 夹具当成后卡已实现。

定稿写域：`v30/pg/migrations/0001_k1_schema.sql`、该目录 `README.md`、`v30/tests/k1/test_schema_writer.py` 与本计划。迁移由独占的安装调用者以一个显式事务载入；先扩展/角色预检，后产品对象；七项接口静态 ABI 登记，不创建或授权可调用占位。`README.md` 记编号与 ABI，K1.2 起仅追加迁移；K0 发布源不动。门用本地固定发行物、扩展、libpq，两个独立新私有 PG；以最小合成数据和真实角色/事务观测覆盖 E3 与独立计划的硬反例。独立 gate 函数在夹具库，证据只放私有输出；正常结束所属 PG 后保留诊断、不擅自清理。峰值 2 GiB 与保留线 10 GiB 已再通过预检。

## I/V · 候选验收证据

- [迁移](../../v30/pg/migrations/0001_k1_schema.sql)、[登记与权限合同](../../v30/pg/migrations/README.md)、[独立脚本](../../v30/tests/k1/test_schema_writer.py) 已新增。产品目录一套、生产例程实际为零，七个未来签名逐项为 `42883`。扩展 guard 核安装身份、C 入口、属性和成员关系，不运行扩展占位实现。
- 首次双轮入口在第一轮拒绝：私有 `dynamic_library_path` 只有原生扩展 overlay，标准 PL/pgSQL 无法加载（实际 `58P01`），不是缺产品扩展的有效 PASS。修正为只加固定 PG 发行物内置模块目录，拒绝其中存在同名 `pgagent_blood`，用实际 backend 映射再核 overlay 拓扑，保持无共享系统模块回退。原失败证据保留，未改原发行物或扩展。
- 正式脚本退出 0，两轮新 `PGDATA` 与私有 socket，PG/libpq `180004`，每轮实际 8 个 Internet socket 探针被 OS 拒绝，私有 Unix 可用，外部 Unix 路径被拒。两个归一化原始语义结果同为 `bebc8731ced801f8a0f156e84fb265f2868171282ae8a0b1a52fba19073596b9`；汇总报告 `0d13712be3167af7e441b65ae4d5b230c4e05c9346a4420e8d658d6dd4f2ad96`。回读源码指纹与两轮报告匹配；两轮均正常停止仅本轮 PostgreSQL，无本轮 PID/活动 PG socket，私有证据未删除。
- 每轮 545 项 SQLSTATE：`42501`×501、`42883`×7、`23502`×3、`25P02`×3、`55P03`×1、`23505`×13、`23503`×8、`23514`×5、`55000`×2、`42704`×1、`42P06`×1。实际运行身份无法改、删、清或伪造受保护记录；投影正负控涵盖不同登录、空绑定、停用及相同职责组下的身份隔离。独立观察者确认缺 pin/扩展与失败无残留、私有追加不占公开位置、受限写夹具的事实/控制/流/收据同成败；显式回滚、保存点回滚和竞争后仍可用原位置、原 backend。该夹具不是后续产品 writer，也未在产品库出现。K0 合同回归退出 0，报告 `b709aa22fdaab13d23d0b3555658e1b9fdb29e90b752ede5d06fd465250946c2`。
- 原来缺失的 Blood kit 也已有稳定输入：从两份正式 K0.7 本地制品独立复算 bridge 与 713 个 std 文件，只固化一套至独立私有只读位置，复算 bridge `c2dc94a872feaf9cd525abdf409fbfa30753d1c5d810dadf6865bc034f83ba02` / std `60156da72b6bda14456e110a2c700bc80bce8487ad4e5c731ca0c4bd580deb66`，未重建、未执行历史编译目录；后卡需使用该稳定路径并重新预检。

独立测试复核从实际分支重算 545 个唯一标签并逐码对账，无阻断；按建议补了停用会话（不只是停用绑定）负控、真实跨 run pin 槽负控、列级 ACL 零例外及 PG `fsync`/`synchronous_commit` 硬断言。把固定发行树的 PL/pgSQL 模块指纹纳入本卡 gate；受限子进程超时先请其正常退出，以便清理自有 PG，未确认则 fail closed。未做有意超时注入、错 PG 主机版本或扩展版本漂移实测，不用实际缺扩展/脱离扩展负例冒充这些格。

最终测试源码 SHA `1da00d18bed5805828af76a2bed6e6779ae4a18eba5ea7a8751d1351c5a0c366`；迁移与 ABI 登记未改。两个全新私有 PG 轮再次退出 0，各 545 项 SQLSTATE 的分布不变，归一字节 SHA `06dd6a90db2e8be42f63f51b905d0717de445a884a9e0d83ef224957d3357b4c`，汇总 `77ca6a43c53806625e23eeefca661c8f117e53b0ad0add69d06e90c5bb60068c`。主代理独立读回源码、双轮字节、WAL 设置与所属 postmaster 退出；先前候选报告保留，不替代终验。

### 迁移独立复核的收口修正

迁移复核指出预置完整角色集的直接 DB/公共 schema/default ACL 漂移、会话历史缺事务性水位，并标出后卡接口假设。已对直接 TEMP、`public` USAGE、表/函数默认 ACL 四项增加真实拒绝（各 `55000`）；新增 `sessions.record_hi` 并在夹具锁 session 后锁 run，以真实 `55P03`、提交与回滚核对两种头。README 明确先由可信启动器预置会话映射、`start` 不采信自报、writer 是固定 owner 的 `SECURITY DEFINER`。保存有限 deadline（拒绝 infinity），预算逻辑仍由 K1.4 追加类型化控制；对发送结果允许在原 unknown 事实旁追加 known 新证据，收据仍只引用 known，不提前实现 K2 对账。

复核修正后重新从两套全新私有 PG 执行门，退出 0，各 **551** 格 SQLSTATE（上轮 545 格外：`55000`×4、`55P03`×1、`23514`×1）。归一结果逐字节一致 `b3bb5273d3e5066e6a8fba9973c831a22da06962dfa39a3bdb96ad016f5b7ec3`，汇总 `367669b2c9ae9d788bb3158a07bb1b2564cf12a36d7b034449d103c0bb9457ea`。分别复算迁移、登记和门源码为 `8606ca3bd411d3811493d94f0cdebc52948d0287299f9ca3f31ff03ff16126c3`、`d9a751fdef1ab274665d16320d3d4a84d8ccebfa76a089816634ec5f166d51f7`、`0c16b46bd9c54b4f0e74a0bbfd48ae5437f0e9c081cc7a8b9ac5b8a4869a0d89`。主代理读回两轮原结果并确认本轮自有 PID 和 PG socket 均已消失。

**当前结果：** 迁移独立复核的边界修正已通过 K1.1 双轮机器门；K1.2 仅登记依赖，尚未开始。未作阶段提交或推送。K2 真实 owner、持久等待、委派、撤销、激活换代、清理债务及恢复故障实验均 `not_run`。
