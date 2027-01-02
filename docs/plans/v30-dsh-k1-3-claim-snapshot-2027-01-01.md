# K1.3 · claim_decision：冻结输入与求值记账 · DSH_ORACLE_PLAN

2027-01-01 · **E / P0 候选，尚未发送 P1，不得实施。** 基线 `f68839062ecd69c0e53a07b848490a34270cfc56`；前置 K1.2 已真实双轮通过并结算，汇总 `792a4b7e26c04c894b671e401706dd2e58eb674f6ce1227bb58f8055e17c36de`。本卡主代理唯一写，不开树、不跨到 K1.4。资源预检 2 GiB 峰值加 10 GiB 保留，实际构建前重查；使用固定 PG/libpq/扩展、真实 Rust 1.99.1、Wasmtime 52.0.1 留存闭包、LLVM 23 与原 K0 两件 Blood policy，项目已无缺项推定，不联网或用 Rustup 代理。

## E · 已核的边界

- [K1.3 卡](../designs/v30/roadmap/k0-k1.md#L87-L91)、[core §4.2–4.3](../designs/v30/core.md#L148-L173) 和 [core §5](../designs/v30/core.md#L175-L199)：`start` 固定首个触发事实和修订；**首次领取而非 start** 封存完整点输入和合法 offers，至多两次纯计算尝试。每次纯求值之前记身份、最坏费用与限制；换 try 只能用相同封存像，旧 try 不得参与接受。实际期限在每次资格检查重查，但不能重算 snapshot 内已有预算/剩余时间。未知或无合法动作不补发默认行动。
- [0001](../../v30/pg/migrations/0001_k1_schema.sql) 已有 `decision(snapshot_frame,binding,current_try)`、按点的 `offer`、按点/try 的 `evaluation`、既有定向 FK 与 `try_no 1..2` 之约束。冻结 ABI `claim_decision_v1(run_id uuid,point_no bigint,request_key text)` 仅授求值组；K1.2 的 [0002](../../v30/pg/migrations/0002_k1_start.sql#L126-L171) 存六静态叶、输入叶与结合图锚 `bundle`、有限 deadline、首事实和首开放点，未构造 offers/effect 或领取帧。本卡拥抱增量迁移，前卡 gate 原分母和文件不改。
- [K0 点帧](../../v30/contracts/frames/cbor.md#L1-L35) 固定 22 对 CBOR map 和 SHA256 域，已提交规范字节与独立预期绑定分别传给 [真实 K0 runner](../../v30/runner/README.md#L1-L5)。point.binding 覆盖已固定的谱系、身份、图、选项等，不覆盖 try、fence、执行/流 epoch；`decision.snapshot_frame` 必须存确切规范字节。K0 [profile](../../v30/contracts/runner/profile.json) 定额实际封闭 fuel/wall/memory；当前 Blood [Direct](../../v30/plugins/policies/direct/policy.blood#L13-L37) 遇 `started` 只在正常 `ask` 选择，合法 offer 空时自行返回 no-choice。Rust 新实例每次短评判，runner 不持 PG 引用。
- V29 [CordisSqlDriver.step](../../v29/runtime/cordis_sql_driver.py#L156-L212) 是选已存在 ready effect、准备执行/投影的先例，不是求值输入 authority；[探针 binding](../../v30/probes/decision/schema.sql#L174-L194) 纳入临时 `int4send(p_epoch)`，不是 V30 点绑定。只对照，零 import。

## E 取舍回读

两位原生探索的结果均已从原文复核。采纳：已提交引用入帧、不在 PG 事务内读私有库；无 frame 的冻结 ABI 不改；按 `(principal,session,key)` 复用 `command_request` 幂等、按 `(run,point,try)` 复用 `evaluation` 并显式记录 deployment profile 的 fuel；真实 K0 normal driver `frame` 操作和独立 refcodec 重封/哈希的 gate。拒绝用 `charge_frame` 代替 `decision.snapshot_frame+binding` 或留到 accept 才绑定的推断：核心 §4.2/§5 要求首次 claim 封存，accept 校验而非制造原身份。Key 11 是 **state digest**，真正的 binding 在帧之外；gate 检查 echo 使用外部 32-byte binding，不与 key 11 混同。拒绝硬编码探针 ID 和把“manifest 的操作族允许列表”等同“运行时授权”：候选权限只从本 run 已钉的启动事实、profile、可用预算和受控目标推导，局部 ID 由本点生成；注重解决这些映射、预算身份和 `no-choice` 正反例，交单一 Oracle 判定。

## P0 · 待独立复核的候选

1. 新增 `v30/pg/migrations/0003_k1_claim.sql`、`v30/kernel/claim/` 小型 caller/协议合同、`v30/contracts/golden/snapshot/` 独立黄金向量、`v30/tests/k1/test_claim_snapshot.py`。限制初始真实受控 start 的首点触发事实；记录未支持触发的稳定拒绝，不将 K1.4/K1.6 状态、领取 effect、发送/接受、副作用或 K2 发布图提前实现。每张后卡可增补已登记事实族，但不改已固定帧或已冻结 offers。
2. 用 `SECURITY DEFINER` 取得权限但不取调用者自称身份：仅求值角色，`session_user` name/OID 与可信 active 绑定一致；先 session/绑定、后 run 和点，所有过期/已消费/错修订等关口在写前查并在同一锁内复查。调用者不传 frame、fuel、预算或 offers；不从可变文件/外部目录产生某一 try 的新输入。选 `evaluation.request_key` 点内唯一，同键重读同 try 的结果（只读已记录 try ID、快照，绝不是追加计算授权）；不同 key 且在未消费/期限和次数/预扣许可内才换 try。重放仍先验授权及当前业务关口，不能用丢失的响应绕过过期或已消费。
3. 候选是一个受信 SQL 固定形状 CBOR 编码器：从已验证运行谱系（新安装固定非秘密 lineage）、session/主体/工作区、run、`decision` 修订、K1.2 `bundle` 与实际 policy pin、`input_snapshot.input_digest`、已提交 started 事实和 state_frame 生成首次点帧。`claim` 不做文件或外呼；原输入存于私有制品，帧只提交已冻结的引用摘要，可信调用者在使用前必须验证制品，缺件不得把当前文件填进帧。首点 `candidate=NULL`，事实声明与用户原始 bytes 隔离，只用已知 started 类型、局部引用和允许摘要。SQL 调用内按固定预算/权限绑定可用动作；例如可用 `ask(normal)` 与显式允许的停止，本卡不产生 effect。没有预算或可选集时由真实 runner 返回 no-choice，host 不补默认。局部 offer id 不约定业务常量，表中保存被 frame 承诺的确切目标、成本、输入、可见级/审批条件的原始记录，所有 offer 同冻结事务。K1.4 才会接受并预留动作费用。
4. 两次纯求值最坏资源扣记用独立、版本化的初始额度和类型化余额（借 K0 profile `fuel=64000000` 与 `wall_ms=250`，业务快照预算边界常量须明确并不可受 CLI 提升）；创建初制品/前置计数只允许可追溯的同 run 身份，不改 K1.2 start 字节，不在 K1.3 接出模型费用写权。实际剩余时间首次转成冻结时间快照，重算使用原值；数据库时钟重新验证真正期限。提交后释放 PG 事务才用 pin 已验证 Wasm 构建隔离 runner 实例；失败/崩溃已扣的 try 不返还。正反例必须观察两个独立已提交的 try 同快照、不同 try 计数、精确扣记；同键回放零扣、第三 try、已消费、过期、无资格和板块故障都不半提交。
5. 小型机门独立规范 CBOR 重编码／固定黄金材料，真实 K0 `Loaded::decide` 接入（不是 Python 假 runner 输入），维持空 Linker、新 Store 和精确 pin；输出/IDs/预算逐字段读回。对照 golden 不写死 41/73；宿主保持外部调用前所有连接 IDLE。添加空 offers/no-choice、输入发生变化仍复用原点快照、错请求键位置和跨点不可混用；故障/拒绝计数只据实际 SQLSTATE/返回码。分别复验已冻结 K1.1/K1.2（各自只装既定迁移）。

### 两个可证伪的实现选择

- A（P0 首选）：SQL 对已提交的逻辑键、哈希承诺、收窄的法定 offers 与预算值直接编码确定性 CBOR 的封闭子集；`evaluation` 只记 try/key/charge，封存后的 point frame/binding 不随 try 的身份或时钟更新。独立 gate 以 K0 `refcodec.seal` 对实际锁域材料逐字节比较，再在两个新 Store 里调用 `Loaded::decide`。对 PG signed bigint 之外的业务数字不截断，显式限定发行 profile 可表达范围。
- B（备选）：可信宿主在 claim 前先计算 candidate frame；若既有 `claim_decision_v1` 不能接收待验包，新增一个可变中转/缓存就会引入多事务竞争和不受信任 authority，或者让 `start` 提前冻结完整输入。在 P1 给出保持原 ABI、真正一次冻结的证据前，不采用 B，也不加入“写入 frame 后领”的临时入口。
- 候选回包只作为已提交后的短协议：版本、try、32 字节 binding、原规范 CBOR 帧；try 与 binding 是外层关联，不参与原身份。相同 key 回放只能读结果，caller 不因 `replay` 重发同 try；不同请求键产生新 try 才能用同一帧纯计算。另一主体的 `run` 或已消费/到期点没有资格。分别用数值抵扣断言、执行引擎真实 no-choice 和拒绝时零写证据说明白，不靠最终答案文本。

## P2 · 复核裁决和实施边界

K1.3 专页一次直接单 Oracle 返回完整 `REVISE`，回显 HEAD、来源集 `3a50c95dfb194ab0729b2e7f6d9498346c37e817f02d263f4ab779e3a00cf8d4` / P0 `a4c916fbef23ad625dd835d0942d5c54d02b3fd640e47aca3b04fbc7d089098c`。主代理核对：0001 `runs.state_frame` 默认为确切空 bytes，0002 start 按默认落库，无须从摘要恢复原文；owner 的三参 ABI 及结果 `accepted`、`replay` 支持区分派发，后者只是已经记账的历史收据，不产生新求值。已校对正式 CBOR 22 键及每个承诺，marker `K13E` 只出现在 charge 帧不递归入绑定。

采纳不加表/列：同点最多两条 `evaluation` 就是唯一纯求值账，账前/本次/账后都机器可核，64,000,000 fuel 和 250ms 每次最坏值与现有 host profile 一致，最多 128,000,000/500ms；这不等于模型预算或故障窗口。新 K1.3 明示两个**受信本地合成部署**（不是从 golden 推导）：精确 K1.2 `model.v1` 的摘要允许 Started 模型 normal，初始策略额度 8 steps/4096 tokens、Ask 预估上限 1024 token，另发布明确 hash 绑定的 `model-disabled.v1` 使 steps/tokens=0、允许集为空。时间预算只取首次冻结时已持久 deadline 的非负剩余值（上限原部署 deadline），不续时。当前 K1.2 trusted profile/会话绑定及已钉模型档身份决定是否允许该映射；未知模型或错 pin 拒绝，不当作空授权。模型档及限额只为此离线合成阶段，不是现实 provider 审批。实际 offer 保留精确模型/输入/成本/可见性承诺、局部 ID、既有 consumer slot；不预做 reserve、效果或 accept。

第一轮冻结由 PG 在现有决策点锁内以 bounded CBOR 一次构造和扣记，首次成功写入完整 offer、frame+binding、evaluation、current_try 及同键回执；后续新 key 使用原字节与绑定，只更新 try 并保留已记账费用。同键字节级重放只读，过期/已消费/权限撤销先于重放。正常 native 调用依赖 PG 已明确提交、连接 IDLE 并关闭，以及外部原 pin 字节再次复核；native 只交付 selection/no-choice/refusal/trap。为保留无 Python 产品依赖，本卡使用已有 Rust runner 的本机短命令接缝及真 PG 测试驱动验证，不另造常驻派发器；K1.5 复用该契约。`key 11` 仍为原策略 state 摘要，外部 expected binding 独立取提交的 PG 字节。时间/燃料是冻结配置及实测观察，不证明硬实时。

实施与门：增量 `0003_k1_claim.sql` 与 `v30/kernel/claim/contract.md`，独立 `v30/contracts/golden/snapshot/`、`v30/tests/k1/test_claim_snapshot.py`。独立复核提出统一记录 `v30/host/claim/dispatch.rs` 为本卡新增写点：它在已准入的 `v30/host/**` 中，是一次性、无 DB 的可信派发入口，复用 K0 native runner。并非原有 K0 driver 本身，不是常驻派发器或第二 Agent Runtime；K0 driver 作为独立对照不改。本卡不装 `accept_v1`、不预建 effect 或公开回复，不导入探针。

## I/V · 真实验证

- [领取迁移](../../v30/pg/migrations/0003_k1_claim.sql)、[冻结/计账合同](../../v30/kernel/claim/contract.md)、[native 短派发](../../v30/host/claim/dispatch.rs) 与 [双轮门](../../v30/tests/k1/test_claim_snapshot.py) 已落地。独立 SQL 复核对 session→binding→run→point 锁序、重放不扣且不派发、64M fuel/250ms 最坏前扣、角色 ACL、22 键点帧与不越入 accept 的判断通过。采纳复核指出的接缝修正：host 的 `accepted` 与 COMMIT/连接释放是可信调用者责任；native 明验 key 8 图、key 15 的原输入引用，并由现有 `Loaded::decide` 核 key 9 实物。不是用 caller 的任意原文摘要冒充已冻结引用。另补足仍有步数/token 但不足 1ms 的空 offers 固定黄金对照，以及内部 helper 不等于公开入口的文档。
- 首跑保留的三处非通过证据：回放里的 `prior` 局部变量误名出 `42P01`；测试竞争计时缺失 Python `time` import；评价角色本就不能读 runs，过期测试的读取改由可信观察者测真实数据库时钟，保持原 42501 保护，不扩大 grant。修复后由两个独立新 PG 和正常 native runner 再跑。
- `test_claim_snapshot.py` 固定本地 PG/overlay/policy/LLVM/Rust/wasm-tools/132 件引擎 closure 的离线双轮退出 0，每轮 13 项机器检查与 3 个独立 canonical golden，实际 `P1301` 晚失败、`42501` readonly 领取拒绝。独立 `refcodec` 从已提交行重编码与逐字节 binding；真实开始/第二 try 都是 selection，合法空 offers 是 `fault:no-choice`；同键历史回执是不派发 `NOT_ISSUED`；缺/替换实际输入对象、错误 expected binding 拒绝且原来已记账的 try 不退；并发同键只有一记，两不同键至多两次，等待锁期间真实过期后零写；在原 PG backend 证明晚失败回滚及新申请成功。已消费、无绑定、错误点、错 offer 身份与账目指针均有真实拒绝，未实现 accept/effect 或预留实际模型预算。
- 两轮归一结果逐字节一致 `770f3707704a49a5c89f688fdc10275e7352281622c39759d11124cbc40a0e49`；最终汇总 `21b4873b86b14b519b0b3a3880aed7bb92f3e03b65ec9b6b3cb769ca50444a3e`；已读回本卡 SQL `a01111ba8a634ee0070061b8633e2e49007cf6d531e913f28b2e0c72c95a00c1`、gate `97221bb22809de38e05657138e5e5f7ec428a7a0ac2508fb1ca8cdb030e591b9` 以及全源码哈希，并确认仅本轮两个 owned PG 已停且无遗留 socket/PG PID 文件。前卡各自原样从两个新 PG 回归 exit 0：K1.1 `367669b2c9ae9d788bb3158a07bb1b2564cf12a36d7b034449d103c0bb9457ea`、K1.2 `792a4b7e26c04c894b671e401706dd2e58eb674f6ce1227bb58f8055e17c36de`，保持对应 551/11 直接 SQLSTATE 分母。原始运行、随机身份与日志不外传。无新关联树、无暂存、提交或推送。

### 独立 gate 复核与终验

补齐近截止状态的独立 oracle：步骤/Token 仍为正，但冻结毫秒余额为零时 offers 为空，Key 14 的数量必须为 0，纠正此前候选向量，旧 bytes 私存。并发测试先用两个同键请求留下 try 1（一发一重放），再对同一点并发两个异键，仅有 try 2 与一次 `TRY_LIMIT`，不是对空点并发异键；主代理从真实阻塞与提交计数逐项回读该区分。补验 `K13C` 确切字节/摘要、native echo 的生产 offer id、实际私有文件字节不符与伪替代 input reference 拒绝、未知部署不误判为 no-choice；计账 oracle 自真实锁定 profile 取 fuel/wall。前卡回归单独跑，不计入本卡门。

最新两轮各 **14** 组证明与 3 个 canonical golden，均退出 0。归一结果逐字节 SHA `c1d4986ca51b9aa053b21e62ea3c2551e5105f6615be62de902bbe7e04066e11`，最终汇总 `b8863c384a8c79f815886bacf8984ee886f058b46297005452158b78aa8e5544`，gate `244f1acedeb068a1befa1fbb5160c93c2ca3db77c01d32b82ac1a9e186b71fb4`。主代理复算源码指纹、两轮结果与本轮 owned PG 关闭后无 PID/socket；原候选与冻结前卡回归保留，不替代终版。

**当前边界：** K1.3 最终双轮机门与独立复读完成；K1.4 的 accept/原生复查/整批预算、实际效果、agentd 主循环、真实 owner、等待、委派、撤销、激活换代及故障恢复一律 `not_run`。
