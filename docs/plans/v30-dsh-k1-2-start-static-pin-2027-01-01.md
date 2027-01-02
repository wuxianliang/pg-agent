# K1.2 · start、最小静态 pin 与首点 · DSH_ORACLE_PLAN

2027-01-01 · **探索记录与 P0 候选，未通过 P1/P2。** 基线 `f68839062ecd69c0e53a07b848490a34270cfc56`，此候选依赖已通过且 LoopX 已结算的 K1.1 本地迁移 `8606ca3b…126c3` 与两轮证据 `367669b2…57ea`（各 551 格）。主代理唯一写；本卡只做 start/status、静态输入和首点，不进入 K1.3，不开树，不暂存或发布阶段。K1.1 已验文件保持原字节，本卡只追加。

## E · 权威和现有行为

- [K1.2–K1.3](../designs/v30/roadmap/k0-k1.md#L81-L91)：K1.2 固定策略 build、脚本模型与两个只读工具的 profile、WIT/金样版本、可重读私有输入和权限上界。同键同规范请求重读，同键不同内容冲突；start 不建模型请求，不提前冻结 claim 时的完整点视图。K1.3 才领点、封存完整 offers/快照、计 try。
- [核心 §1–2](../designs/v30/core.md#L19-L55) 的 CLI 只走 agentd 私有 Unix socket，不持 PG 凭据；host 校验对端 UID，PG 按真实登录及受信会话绑定求 principal，访问权失效时不得重放旧结果。[§2.2](../designs/v30/core.md#L70-L84) 与 [§5](../designs/v30/core.md#L176-L199) 规定安装者先持久化权威私有字节再允许 PG 引用，崩溃允许无引用孤儿，不从工作树重建缺物；session/run 控制、事实头、业务事实与有需要的投影必须一次短事务提交，回包未明不能当作成功。
- [K1.1 ABI](../../v30/pg/migrations/README.md#L26-L77) 已登记 `start_v1(uuid,text,bytea)` → `(status text,code text,result_frame bytea)`，命令/读取角色分离，已准入会话不可由运行请求自建。已有同 run 必需 pin 延迟 FK、每 session 一个活动 run、每 run 一个开放点、`run_fact`／公开流分别编号。新增迁移只接成真正 start，不动七项既有声明或尚未实现的五个执行/求值入口。
- [V29 g4_run_create](../../v29/runtime/schema_v1.sql#L313-L340) 先建 run、校验 provider epoch 再插 pins 后直接建 ready model；这里只用事务与锁定输入思想，不调用旧实现，也不预置 effect。[V29 回放](../../v29/runtime/schema_v1.sql#L155-L184) 在行锁内比较 verb 和确切请求字节，响应同事务写入；[启动](../../v29/runtime/schema_v1.sql#L550-L587) 另用全局咨询锁与自动新建 session。V30 改为已有 session 行锁、当前授权先于回放，不借用全局锁或旧版自行创建 session 的语义。[V29 循环测试](../../v29/tests/test_agent_loop.py#L410-L419) 先查启动 committed 和确定 session 再 drive；本验收到首点即停。[四路探针](../../v30/probes/joint.py#L54-L78) 的工具前缀和最终候选是研究对照，不是 K1.2 输入分母。
- [K0 frame](../../v30/contracts/frames/cbor.md#L1-L35) 是 **点** 的确定性 CBOR：key 8 pin 图摘要，key 15 独立输入摘要，try/fence 不进入逻辑点；start 接收自己的小型版本化 canonical frame，不改变点 profile/WIT。[嵌入宿主锁](../../v30/contracts/runner/engine.lock.json#L1-L29) 中有真实 Direct/Review 制品的 pin。
- 已核对 K1.1 门实际两轮归一及源码 SHA，PG/libpq 18.4、只读扩展 overlay、Vigoo bridge/完整 std、K0 原策略交付、Cargo/Wasmtime 皆已有独立稳定本地路径，不读历史 PGDATA/socket/候选。空间预估为双轮私有 PG、最小宿主构建与证据合计 2 GiB，另留 10 GiB，预检已经通过；实际构建前重查，不改工具链，不联网下载。

## E 的取舍回读

原生 CLI 探索核对到系统当前只有 K0 单独的 PG bootstrap/native ABI，不存在可直接链接的 Blood libpq 客户端产品包；pgembed 的当前动态库安装名绑定稳定本地发行前缀，重定位与生产发行仍未验证。主代理不采用“Python 直连 PG 当产品 CLI”的建议：与 core 的私有 Unix 命令边界冲突；可以在测试内以 Python 管理/独立观察 PG。主代理也不采用“SQL 无 CBOR 解码则必改 K0 扩展”的推论：此候选 CBOR 是**单个固定形状**，用确切长度及固定头验证即可；一般 CBOR 解码仍不在卡内。K1.1 gate 严格只加载 0001，所以可在 0002 追加受控 profile/引用关系和真正的函数而不篡改其通过分母。实际锁住的 clang 是 PATH 解析到的 LLVM 23，SDK 26.5 一致；`xcrun --find clang` 指 Apple 的另一份可执行文件，不能替换，未安装或改动工具链。

第二份原生探索复核了 session 与绑定的锁、事实和点的初始化、以及延迟 FK 和回放 ABI。采纳已有 session 的行锁作为唯一串行化点，`FOR SHARE` 检查有效绑定，不写拒绝 receipt；采纳 bundle 图承诺的独立 pin 与私有输入 pin（六项静态角色之外）。§4.2 只要求首点事实与 revision，当次不计算 K1.3 才封存的完整 binding。拒绝“claim 只能在 PG 计算所有 CBOR”的推论，K1.3 的实现责任留待该卡裁决。优先只读固定列投影而不是为读回业务前进硬造 `entry`；单卡不预写公开答案或改变流契约。run UUID 以第一次成功提交中的原结果持久化并重读；可用随机 UUID，不把未提交的 UUID 写回或展示。两份原生结果均是静态咨询，不是 K1.2 runtime 验收。

## P0 · 待 Oracle 推翻的候选

1. 只追加 `v30/pg/migrations/0002_k1_start.sql`、`v30/kernel/start` 内的 K1.2 wire/静态 binding 合同、`v30/host/cli` 加可复用的 host 命令端口、`v30/tests/k1/test_start_pin.py`。不改 K1.1 字节、K0 pin、WIT 或 V29。CLI 无 PG/libpq/认证引用，只接私有 socket；一请求一响应。K1.2 的 gate 以极薄受信宿主载入真实命令端口、验证对端 UID/权限，以后 K1.5 的 Blood agentd 接同一个端口；不另外写 Agent Loop 或预拼工具前缀。选择 Native C 边界或最小 Blood 纯 helper 的取舍要经 P1 核对，不把 Python gate 临时进程当可发行 agentd。
2. trusted launcher 在 provisioning 时把合成 model/tool 两项及 K0 policy/WIT/金样闭包固定到一个已准入会话的静态 profile，记录每个槽的精确 SHA、类型/版本、被允许的只读能力；不建 catalog/activation/publication，也无运行角色管理权限。运行入口不信 caller 的 `principal/workspace`、任意路径或 Digest 自证；权限上限引用受信 profile，调用者只能缩窄。`start` 的小型 canonical CBOR v1 候选为固定宽度 `[1, profile-uuid-as-bstr16, input-sha256-as-bstr32, allowed-read-mask]`，端口/SQL 严格拒绝未知/多余字段或非最短编码；session 与 request key 仍是原 ABI 参数。对已有键在重验主体后比较整个确切 canonical 字节，不仅比 digest。
3. 私有内容寻址区域按授权域隔离，trusted host 从一次性文件先限长读、算摘要、受限权限创建、不覆盖持久化、验证既有同址字节，再在 PG 预提交引用前复读校验静态 pin 和用户输入。真实 CLI 只提交有界输入字节，不给 host任意文件读取权；常规 `status` 只按已授权 run 呈送少量投影字段，不返文件路径、原文、推理、私有摘要。精确说明如何证明已持久才引用、文件异常不导致第二次效果，以及本机同 UID 非隔离声明。PG 不读取任意文件；可信 host 承担其报告完整性。失败无 run 可见；可能留下无引用的私有孤儿，保留且不可被 PG 投影/后继使用。
4. `start_v1` SECURITY DEFINER 固定路径、按既有组授权、先辨 `session_user` name/OID 再锁 session。重放验证授权、返回同一个 run 的提交结果；新提交先查活动 run、权限和精确静态 pin，写 run/必需 pin 和首输入快照、`started` 事实、首个 open decision (1, revision 0)、必要 session 记录；在同一事务最后固定 command 结果；不建 offer/evaluation/effect、不开放 provider。依赖 K1.1 受控头行和 FK，失败整笔回滚，CLI 不把函数返回当 COMMIT 成功。授权 `status` 用 definer/v1 定型投影和独立只读登录，不扩大基表读权。
5. 机器门需同时验证 SQL 实际 ACL 与 CLI 到真实 Unix 宿主接缝（非走 psql 的假 CLI），正例首点和静态 pin/快照/事实原子且重连可读，真实重复、异框冲突、未授权/停用绑定读写和重放、错误/缺/篡改 pin 与权限扩大、输入未发布或机读中途错、确证回滚/无半提交、孤儿没有引用、direct DML 全拒。包含原 K1.1 的独立先前基线复验，不通过重写它扩充出现可调用例程的预期。两轮新 PG；标准输出只有 SQLSTATE/原因码、计数、摘要和投影列。尚未运行 K1.2 gate。

### P0 验证设计的反证边界

候选请求若用固定 54-byte 确定性 CBOR，必须逐字节要求 `84 01 50 [16 profile bytes] 58 20 [32 input digest bytes] [00..03]`，不允许不同宽度、额外字段、尾字节或转成 JSONB 再比对。两位只读工具槽仍固定，mask 只缩窄调用资格、不能替换槽；同主体同 key 但改变另一枚**合法**的请求字节必须得到 `conflict`，从而避免把 malformed 拒绝误当重放负对照。固定 TTL 来自部署、用真实数据库时钟设定，首次模型不创建、offers 和 binding 均保持空/未冻结。

足以推翻 P0 的最小反例：去掉 `session_user` 当前授权复核后，撤掉绑定仍可重放；先承诺 PG 引用后再修复字节时，注入停止可留下已提交悬空引用；换掉标准 policy 制品但保留同名标签，摘要必须拒绝；在 fact 后故障时，只读连接不能看到 heads 或部分命令而且重连不能获得伪造 `accepted`。机器门必须有真阳性使这些反例可区别于禁用 writer。私有 FS 证明只针对受信同 UID 主机正常路径、`fsync` 后的发布与目录权限，不声称 PostgreSQL 能独立证明另一个资源的实际 durability，也不模拟断电或 K2 接管。

## P2 · 独立计划裁决与实施定稿

本卡空白专页收到同一受检 HEAD 的一位原有 Oracle `REVISE` 完整计划。输入关联：源码区间集合 `8b35788a3e7770dadcfd1b857acd84aab21ab62120b332f1b8dfa106e56f286f` / P0 `fd5b79cfab7527aff2fa1181db5c32c169ecb26f5e4347d3281d1543bd0fbca6`。已独立复读 K1.1 表与 ABI、core 短事务/制品、V29 幂等与首模型的对照。采纳其三层帧、独立发布批次、授权先于回放、明确提交确认与真实延迟触发的晚失败负控。原生 C 薄 CLI 不持 PG 权；可复用 C 单请求处理函数和同一架构的一次性宿主从受信配置取得 PG 登录。不是 agentd 主循环，不创建第二产品控制权；以后 Blood agentd 可以复用接口。不触及 Blood 点帧编码器。

修订两处 Oracle 方案以服从原合同：六静态槽固定为 **选中的一件确切 policy Wasm**、脚本模型配置、只读工具 A/B、当前 WIT、16 金样清单制品；不是把两件 policy 捆绑成一个“实际加载制品摘要”。验收核对原 K0 的两件 WASM pin，当前 run 只 pin 当次真实选中件。`start_v1` 必须保持原 `accepted/replay/rejected/conflict` 服务器结果语义（`in_doubt` 只在宿主/CLI），只读 `status_v1(session_id,key)` 用同等真实绑定授权且无写操作；传输错误可有更窄的 CLI 稳定码。目录按既有 workspace/session 信任边界由 launcher 预配置，未注册/错 profile 或扩权拒绝。K1.2 新增 SQL 与 K1.1 相邻但不改 0001、其登记 README、测试字节或 K0；gate 位于 LoopX 允许的 `v30/tests/k1/`。

定稿流程：chooser 输入固定 54-byte R；PG 参数 ABI 保持 bytea，仅允许固定 331-byte 见证封套，SQL 确认闭包与部署授予，持久对比的字节**只为 R**。部署配置 `(session,login_oid/name,principal,workspace,profile,six digests,cap_ceiling)` 由 owner 一次注册，运行调用不自报身份；只读预查 staff 在真实 PG 认证后定位原批次。新输入和 bundle 以每次独立的非零随机批次持久化、排他发布且复读，bundle 图摘要与输入原文摘要、输入快照帧摘要各自独立；已提交原批次缺失直接阻断、不得用新请求修复或晋升无引用批次。PG 锁已准入 session，再查有效 binding，按确切 R 判回放/冲突，且新建路径验证配置/权限/原材料摘要/图摘要。一次写 run、六静态+bundle+input 八槽、首输入、首事实、必要会话记录、唯一首 open 点、receipt；无 effect/公开流/claim。宿主只在 COMMIT 明确成功及获胜批次可复读后给 CLI 窄白名单投影。late failure 必须在 receipt 进入 deferred trigger 时观察到控制/事实/引用均已写，再让整个事务真实回滚；同后台清理并提交新批次，孤儿仍无引用。两轮新私有 PG，实际真 CLI → Unix peer → 可信端 → 原样 SQL，独立观察者与前卡原样门。

## I/V · 实施和验收

- [增量迁移](../../v30/pg/migrations/0002_k1_start.sql)、[纯帧/制品合同与原生校验](../../v30/kernel/start/contract.md)、[原生薄 CLI](../../v30/host/cli/main.c)、[可信一次性命令端口](../../v30/host/cli/start_host_once.c)、[双轮门](../../v30/tests/k1/test_start_pin.py) 已实现。没有引入第二运行时、模型调用或后卡点冻结。受限宿主用显式连接参数并剥离继承的 PG 环境，两个实际固定发行库安装名经规范路径比对；原生 CLI 无 libpq 链接。原 0001 与其登记/脚本字节不动；0002 的角色及三个签名单独登记。`publication_id` 不进同键判等，重放只呈送已提交的原批次，不切换定位；K1 静态 profile 对该会话和专用登录一次性生效，换代留 K2。
- 早期候选拒绝均保留：macOS C 库的 `memset_s` 签名不可用，采用限长显式清除；libpq 绝对 install name 内的 `..` 需在核验确切既有库后规范化；真实 `ACTIVE_RUN` 可留下新私有零引用批次，不能把此变化误判成历史修复；超限在 CLI 建连接前拒绝，测试不应为该负例启动并等待监听器。这些失败不是通过证据。
- 最终入口 `python3 -B v30/tests/k1/test_start_pin.py --pgembed-source <固定本地源> --native-install <只读安装件> --policy-delivery <稳定K0制品> --clang <已验LLVM>` 退出 0。两轮从独立新 PGDATA/socket 编译并执行真实原生 CLI → 私有 Unix host → SCRAM PG 18.4，十组测试均通过；语义报告逐字节同为 `1b7d291630b2a0dcc6143d51de6a69e4d84d00735dc128978fd69433578b89b8`，汇总 `e19b8eace9a82a738a858e66695083a88c6fa2850d996bdd6f7ad2e18350087e`。二进制输入、空/边界输入，八 pin 与首点/事实/快照、确切重放与异合法内容冲突、权力扩大、跨登录与停用后的读/重放、缺失/被篡改/符号链接制品均有机读判定。两个 PG 后台真实等同一 session 行锁，最终只有一个已提交批次；另有非 anchor pin 缺失主动回滚、`P1201` 推迟到 COMMIT 的晚失败与原 backend 再成功（原孤儿不晋升）、已提交未回包后重连读回、首点不送 effect 的正反控。两轮均停止本轮 PostgreSQL 和宿主，无本轮 PID 文件或活动 socket；日志只私有留存。
- 独立回读 pin：本卡迁移 `b3a6241ac825c702cd71b8261a6cfb5a261871504b3ccec28b28c2bc76754f83`、测试 `ebaa928d57068e634a3eec76bdf693e8b9e02b7bca92fcfb7c44337ee78ce6c4`，本轮包含所有 contract/native/profile 逐文件 SHA。未改的 K1.1 gate 再跑两新 PG 退出 0，每轮 551 SQLSTATE，汇总仍逐字节为 `367669b2c9ae9d788bb3158a07bb1b2564cf12a36d7b034449d103c0bb9457ea`。K1.2 数据门不计入 K1.1 分母。两个 gate 均未使用历史 PGDATA/socket/target、真实 provider 或联网依赖。

### 独立代码复核与终验

两份原生只读 V 复核分别核对迁移契约和真实 CLI/制品门。采纳其登记与组合权限检查：在 [K1.2 合同](../../v30/kernel/start/contract.md#L40-L59) 登记增量编号、私有 `start_profile` 及三个签名、执行组、一次性 profile、54-byte 判等和 K1.3 复读交接；**不在已验 0001 README 重复 `start_v1` 行**。`status_v1` 是可信宿主内部定位接口，不把私有 receipt 授予 readonly；CLI 只看到经宿主核验的有限投影。缺 0001 明确拒绝；不授权的读取、重复/上界错/绑定失效的部署注册，以及组合库例程/默认 PUBLIC ACL 均入门。静态 profile 仅安装登记，不是新动态产品目录；由本卡 P1 点名裁决，轮换留 K2。

终验重新从两个新私有根退出 0，各 11 组行为门、11 格直接 SQLSTATE；包括 `55000`（前置缺失）、`22023`（授权配置错误）、`23505`（不可复注册）、两格 `P0002`（无绑定/停用绑定）、六格 `42501`（直接表写读与内部接口越权）。两轮语义逐字节 SHA `bfe51e4198cd45fe4292e61e0f8c3b40b84bf8097e80760e9d1c94f8de942b6a`，最终汇总 `792a4b7e26c04c894b671e401706dd2e58eb674f6ce1227bb58f8055e17c36de`，gate 源码 `6c9c741e2376429315bc3e0c4f8fef2b0104705d80447de098e1f77062d43b8d`。主代理复算 15 项产物输入指纹，已实际查本轮无遗留 PG PID/PG socket/宿主 socket。最终更新仅增强测试及记录，不改前次已实测的 0002 或 C 实现；K1.1 回归报告和原分母不变。

**当前结果：** K1.2 经独立复核、机器双轮和主代理读回合格；K1.3 的首次领取/try/冻结、模型实际调用、agentd 主循环、K2 对账、异 UID 隔离与电源故障均 `not_run`。无新 Git worktree、没有暂存、提交或推送。

