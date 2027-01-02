# K1.4 · accept、预算预留与原生复查 · DSH_ORACLE_PLAN

2027-01-01 · **E 和 P0 候选，不可据此实施。** HEAD `f68839062ecd69c0e53a07b848490a34270cfc56`；K1.3 已验双轮并结算，汇总 `b8863c384a8c79f815886bacf8984ee886f058b46297005452158b78aa8e5544`。仅 K1.4，DSH 唯一写，不开 Git 树、不暂存、不进入 K1.5 或 K2。峰值双轮私有 PG 和必要的正常 runner 取 3 GiB，保留 10 GiB，预检通过；实施前再核。复用固定 PG/libpq、真实 K0.6 扩展安装件与已钉编译器/Wasm/闭包；不下载、不走 Rustup 代理。

## E · 约束与可验证接缝

- [本卡](../designs/v30/roadmap/k0-k1.md#L93-L97) 要求 `accept` 按 try/点/revision/binding/实际加载制品/授权复核，整批先预留，`next_state` 与消费/后继同事务；由原生复查选项操作族但 SQL 仍负责真实授权。只产「行动组 / 终结」，等待 `not_run`；重复同提案与不同下一状态的反例、强制复核误发 publish 拒绝、只发布策略 no-choice 和不匹配原生整笔回滚均须机器验证。
- [核心 §4](../designs/v30/core.md#L148-L173)、[§5](../designs/v30/core.md#L175-L199)、[§7](../designs/v30/core.md#L233-L246)：策略只有局部 offer ID 和下一状态，不能自己规定模型、能力、成本；接受前原子保留整个组与必要收尾额度。publish 是满足候选与复核条件后才进行的内部事务，不创造空 effect。等待、实际外呼与收据另作后卡。
- [0001 ABI](../../v30/pg/migrations/README.md#L63-L77) 的 `accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text)` 仅评价组；`decision.accepted_try/accepted_offer` FK 完整，`runs.state_frame` 才是最后已接受状态。`effect` 有唯一 `(run_id,point_no,ordinal)` 且保留确切请求及预留描述；未建 attempt 不是执行许可。冻结 K1.3 的 [claim](../../v30/pg/migrations/0003_k1_claim.sql#L133-L228) 已提交真实 frame/binding、完整有序 offer 材料及 `K13E` charge 承诺（含 offer digest）。当前生产 Started Ask(normal) 的 `K13O` 绑定脚本模型、输入、deadline、最低步数和最大 tokens；接受不得重建或替换该材料，也不改 K1.3 的纯求值账。
- [原生扩展版本 SQL](../../v30/pg/extension/pgagent_blood--0.1.0.sql#L1-L6) 是固定 `check_offer(bytea,bytea,bigint,integer)` SECURITY INVOKER；[C shim](../../v30/pg/extension/shim.c#L26-L65) 交精确 canonical frame+binding 及 u32 ID/tag，匹配返回 1，合法弃权为 0，非法输入 `22023`、实际 checked trap `22000`。本卡不得把 0/异常解释为授权，也不得把将来发送身份混进 binding。不改 K0 任何安装工件。
- [V29 reducer](../../v29/cordis/schema_v2.sql#L2399-L2444) 从已结模型 receipt 枚举工具批并在步数不足时封口，[旧 debit](../../v29/cordis/schema_v2.sql#L3061-L3071) 在结算逐次减步。这只是对照，不能在 V30 接受 SQL 重新解释模型意图，也不允许先执行再扣。[探针 budget](../../v30/probes/decision/run.py#L773-L805) 提供预算拒绝零状态变化的对照，产品能力和成本仍由已冻权威材料说明。

## E 的取舍回读

两个原生只读结果均已对照原文。采纳原生函数只验 frame/binding/id/family、PG 侧还须验 pinned policy 与权威 offer；C shim 把 Blood 的匹配 2 映成 SQL 1（合法弃权 0 不能接受）。K13O 的 family 是一基 byte 10，绝不能从局部 id/caller/私有 state 取。接受前旧状态会前进，不能从 `runs.state_frame` 反推旧提案；拟用 `(run,point)` 确定的 producer UUID 唯一约束连接不可变接受事实和原回执，保存完整 proposal/结果，不复制控制状态。预算采用 typed authority 而非 opaque `reservation_frame` 或 K1.3 fuel；两个成员批只在真实生产 accept 的受限入口消费，较晚来源的工具请求由私有 gate 夹具构造而非生产 model-batch 写入口。强制复核的实际肯定收据与发布留 K1.7；现卡必须阻断不合格 publish。no-choice 是真实 runner fault，不假装有 `offer_id=0` 或预先改 ABI；独立 gate 在过滤 publish 的候选点真实观察不适用，并分别验证注入 publish 时的 SQL 防线。选择时间作为截止栅栏还是额外 typed 量，交 Oracle 核对，不能以真实 wall-time 估算代替持久账。

## P0 · 待独立复核的候选

1. 只在 `v30/pg/migrations/0004_k1_accept.sql` 追加 `accept_v1`，`v30/kernel/accept/` 存小合同，`v30/tests/k1/test_accept_branches.py` 作独立门。保留 0001–0003、原 ABI 登记与全部旧测试字节。精确原生函数的 USAGE/EXECUTE 只授 NOLOGIN owner，运行组无直接扩展调用；`SECURITY DEFINER` 固定 `pg_catalog,pg_temp`。按 session→binding→run→point→预算锁。先用 `session_user` 当前角色和有效绑定，再查复合命令键的确切提案字节；点已被消费时，同一提案也只能重读发生过的一份稳定结果（包括换传输 key），异 state/选择即冲突、零副作用。候选做法是用已存在 command_request + 每点唯一私有 `run_fact` 受理记录，不加第二可变接受状态库。
2. 新决策必须验 run/point 开放及 revision/latest try/期限、policy pin 等于实际制品摘要、持久 `K13E` 账及绑定、选中 `offer` 完整 bytes 与其所在已封存闭包。调用真实 K0.6 `check_offer` 精确ID+操作族；真实 canonical wire、binding、family 之一不符时使用原生 SQLSTATE 终止整笔。SQL 解 trusted 目标、最坏各维成本、参数与审批，caller 不能通过 `next_state` 改预算、扩权或自认已 reviewed。
3. typed 预算从本 run 已批准原 profile/pin/frame 的上界推导（不从 caller 或模型上下文算），目的是在同一 schema 为本卡生成的 batch 记 `steps/tokens/tool_calls` 总额及已预留/已结算/释放/持有。真实 deadline 是绝对栅栏，不假装并发成员各自发一笔可叠加的 wall-time。备选：少量 additive typed 行/列承载 run 总额和 effect 项已预留，保留账本不可伪造，分维 `累计预留=已核销+已释放+仍持有` 以及 `持有+已核销≤预算`，任何溢出/单位错/一项不足 → 整体拒绝、零部分预留。保留必要收尾及已声明强制复核额度。预留不产生实际执行或 receipt；结算/释放留 K1.6。
4. 保留真实 K1.3 `K13O` 已封存 Started Ask(normal) 作为正常业务阳性路径。要证实 N>1，候选定义一个窄的、版本化的完整冻结批描述：只允许引用已钉的两只合成只读工具及原批次输入承诺，顺序固定，逐项单位成本来自受信档而非策略。K1.4 接受其合法的冻结 offer/权威尝试后创建**一组** ready effect，gate 用安装者 fixture 构造将来 K1.6 才可能真实产生的 model-batch 点，明确非产品调度/伪 effect。另用 `stop` 内部终结做阳性且不派 effect；强制复核且缺合格通过收据的 `publish` 在受理边界拒绝，即使宿主误注入可选项，不能看策略 state 标志当证。实际候选/复核收据与公开发布由 K1.7 连通；本卡保持对未有合法发布事实 fail closed。等待不激活，不造占位可调用分支。
5. 两个全新私有 PG 的 `test_accept_branches.py`：真实 0002→0003→0004 闭环到受理（不执行 action），owner 真实 extension 装载并实调用，独立读者核验 typed 预算/同一点最多一组/同事务 state+fact+receipt（仅 command receipt）。真实 native mismatch 的 SQLSTATE 应与逻辑拒绝分开；机验证明非 anchor 半批、异 state 冲突、无 direct DML/原生权限、同键重放以及换 key 同提案不重复预留，失败前后整行/事实/水位一致。强制复核用真 K0 normal runner 对仅会发布的策略置无合法 publish 的真实 no-choice，对宿主另行注入 publish 的 fixture 则要 SQL 仍拒。前卡 gate 各自原样复跑，不动分母；实际结果与 `not_run` 分开。

### 可反驳的账本和夹具选择

备选 A：同一 schema 的每 run/维度受控余额行以 CHECK 写下 `held+used+released=reserved` 和 `held+used≤limit`；effect 记录具体单位及精确请求。备选 B：在既有 run 控制行追加 typed 上限和聚合字段，而不是新表，后卡仍从 effect 的逐项记录对账。不能用 K1.3 fuel/250ms 代替业务额度、用 opaque reservation_frame 当唯一余额，或允许 caller 注入金额。K1.3 的已提交预算投影不改，部署解释从真实已钉模型/工具 profile 与预算承诺取交集；截止期作为真实 DB 栅栏，不把并发 wall time 相加冒充同一额度。

对批量和复核的最小区分力：一个同样受限的 fixture 创建**完整 canonical frame + 封存 offer + 真实 try**（非触发任意 runtime DML），两个已钉只读槽使第一项单独可付而整组不可付，验证效果、余额、受理记录、事实及状态都未写；相同组在充足额度时必须成功，避免“全关”假过。强制复核负例故意让 renderer 提供原生结构合法的 publish，SQL 仍查可信强制门；独立 no-choice 在将 publish 过滤的同一候选点让真实 policy 自己返回，不由 host 假造。装有 `pgagent_blood` 不等于复查通过，要求至少一个 frame/operation family 真实冲突触发其 SQLSTATE，不能只测 SQL 预检查拒绝。

**P1 要反证**：哪个最小可信代码能证明 native 检查的是 SQL 当前受理的确切动作，且 typed 预留和唯一后继无法被伪造的 try/state 或旧 receipt 绕开？既有闭合 0003 只生成 Started Ask 时，该如何验真实两项整批而不提前偷渡 K1.6/K1.7？如何在静态已 pin 的预算和强制复核权威之间定义不会放宽的落点？

## P1 · 已收到部分独立复核，待恢复完整回执（不可实施）

2027-01-02（Asia/Shanghai）：专用后台页仅发送一次，单一 Oracle `CLI·GPT-6.3 Astra XHigh`。工具等待结束时返回 `interactiveWatchdogFinalization`；按[手册 §5](../designs/v30/roadmap-oracle.md#5-谁决定可以开始实施)在原页及对应本地私有会话回读，确认一条发送、一条答复。保存的答复是 `REVISE` 的前半部，在 §3.1 句中截断，无完成 token 记录；正文 SHA-256 `50710959f3ca049e0b5a36f5be5d04e46ad1ecdae8f2550963fa625b98fe8fd2`，重复只读核验一致。答复正确回显 HEAD、来源集 `d5f69576e3a49e56760e7fce5da497fd6afa117c413fe187c8e829edd7121ba1` 与未修改前草案 `349ffba84416c12df51a06da3ae7a523efddf55833a91f0023a19363c8e2b4c3`；回显只校对身份，不代表完成。

可采信的部分证据：据[核心规范](../designs/v30/core.md#L150-L173)和[写协议](../designs/v30/core.md#L178-L195)，“策略只能返回选项 ID 和下一状态”，同点同提案重读；[现有表](../../v30/pg/migrations/0001_k1_schema.sql#L118-L139) 存在相同命令键跨 run 串单风险，且后续 `runs.state_frame` 不能作旧提案先验。[已冻结 claim](../../v30/pg/migrations/0003_k1_claim.sql#L140-L178) 证明完整 offer 承诺和预算/事实/状态各为不同域；原生检查不替代 SQL 对未封存侧表参数的验证。[C shim](../../v30/pg/extension/shim.c#L26-L64) 的空 offer 弃权也不能代替仍有复核选项的真实 `no-choice`。这些只用于记录收到的反例，不代替完整替代设计。

**实际缺口与恢复条件：** 未收到统一 offer/批成员持久接口、收尾预留避免重复的状态与迁移、锁/写入时序和两轮门/完成条件的完整独立计划。继续前优先按同一 chat 回读完整原答；如果原答最终仅有截断前缀，现有每卡一次约束下不重发、不把 DSH 自审当作 P1。恢复后先核原来源与双摘要，再做 P2，仍按原顺序。K1.4 Todo 保持未完成；未写迁移、未跑该卡机门、未开 K1.5/新树、未暂存或提交。没有新增待归档的工作树、实现候选或 PG 集群；原私有会话须保留。

### 恢复决定

用户随后明确允许只在原 RepoPrompt 聊天向同一 Oracle 补问一次，续完截断计划。确认当前 HEAD、原 P0 与源码片段哈希不变，原聊天仍只有一次发送及同一截断回执，专页选区和共享提示为空。采用原聊天内最小补问，不重发材料、不换模型、不启用其他开发工作流。目标、验收分母、写域、顺序及不进入 K2 的停止条件不变；这个决定不等于已发补问、P1 通过或 K1.4 完成。

### P1 · 补齐的独立替代计划

已在原聊天补问恰一次，原 `CLI·GPT-6.3 Astra XHigh` 返回六节续答及 `END K1.4 PLAN`；续答正文 SHA-256 `c07df7fccfc2280a26b2bfcb4a32a6f828617a6d1e9c31c0fe679e4d767ff8a6`。首段和续答合在同一次独立复核判断，不换 Oracle。采纳 `REVISE`：逐单位 typed authority、同义务专留避免重复、跨键不可变回放、完整批成员冻结、两个 fresh PG、真实原生错误与晚回滚。Oracle 未宣称运行；它提出的三个证据缺口按下节核对。

## P2 · 主代理核原文定稿

- [冻结 ABI/角色](../../v30/pg/migrations/README.md#L50-L79) 与 [0001](../../v30/pg/migrations/0001_k1_schema.sql#L109-L228)：只给评价组九参 `accept_v1`，真实 `session_user` 先验授权。同 session 加写锁再按 run→point→budget，跨 run 同键不会竞写。新 `(run,point)` 接受索引链接不可变事实及原提案/结果；首次同一事务落所有业务写。换键同提案只追加传输映射，禁止任何业务副作用；先验会话/主体与键，再判历史重放，禁止从当前可变 state 重算。接受方缺旧先验 fail closed。
- [K1.2 档及实物](../../v30/kernel/start/contract.md#L15-L32)、[model/tool-a/tool-b](../../v30/kernel/start/profiles/)、[K1.3 固定上限与真实 97B offer](../../v30/pg/migrations/0003_k1_claim.sql#L122-L178)：正常已钉合成档 8 步/4096 token，Ask 成本独立 1/1024/0。未登记批额度为 0；可用只读次数只能由 owner 为准确 run 与 K12G 固定图声明 0..2，并不得超过实际 mask/已知只读工具 pins；真实时间作为独立 deadline，K13E fuel 不进入此账。关闭专留 1 step；owner 强制复核另持 1 step/1024 token；同一 run/义务仅一次。未实现复核专留承接，留 K1.7；非成功 STOP 只释放尚未使用的专留，拒绝任何仍活跃行动/成员 hold。K1.6 将来凭 effect 唯一项结算。
- [codec 固定 22 键](../../v30/kernel/codec/frame.blood#L288-L350) 与 [WIT 操作](../../v30/contracts/wit/harness.wit#L5-L20)：Key14 本来只承诺 32-byte digest，不需改 codec。采用 `offer` 原列放完整有界 K14O bytes（不是额外 opaque authority），从 owner-only 有序 typed 成员、当前事实和 pin 重算其精确字节；K13O 冻结不变。K13L 对完整有序 offer bytes、K13E 对其 SHA，SQL 重算中间键、点/authority/state/fact/候选并另核 Key20 精确投影。K1.4 支持已有真实 Started Ask；较晚 model-batch / answer-candidate 从 gate 的可信封存夹具注入，**没有**生产 writer。夹具以新 session 的可信部署登记 mask 3（旧 K1.2 gate 默认 ceiling/mask 2，不能事后扩大其已签权力）。
- [原生 shim](../../v30/pg/extension/shim.c#L26-L64) 只确认合法 canonical frame/binding/id/family。优先采用不替换 adapter 的负控：夹具使 Key20 的选中 family 与权威已提交 offer 发生可区分冲突，其他封存字节、有效绑定及 try charge 均正确；原生在 SQL 的 Key20 全投影复核前真实返回 `22023`，随后任何拒绝均零写。强制复核门来自已部署 run/profile，不信 Wasm 模式/next_state。注入合法 Publish，必须返回 `REVIEW_REQUIRED`；普通配置返回 `PUBLISH_DISABLED`。另外真 K0 Direct 分别见未过滤 Publish / 过滤后非空 review-only，后者 `no-choice`，不伪造 accept。
- DSH 唯一写者；增量 `0004_k1_accept.sql`、`v30/kernel/accept/README.md` 和 `v30/tests/k1/test_accept_branches.py`；旧迁移、gate、runner、原生扩展不动。3 GiB 峰值预检与 10 GiB 余量已核，私有双轮原始证据保留。机验证明不少于 Oracle 21 个分支、5 运行角色真实原生 ACL 拒绝，同时覆盖预算不足/正确对照、原 backend 在晚 COMMIT 的 `P1401` 后可重试、并发且最多一组。测试有明确成败码；K1.5 发送授权/调用、K1.6 结算、K1.7 实际复核发布、K2 逐项 `not_run`。此次 P2 不是 I/V，不暂存提交。

## I/V · 生产受理与双轮机门

本文件截至 P2 末尾（含行尾换行）的冻结定稿 SHA-256：`e2de6a3037d70c5efea0cb3a454c096f3e8f38aa110dd93098478ba58e61eb24`。

- [增量迁移](../../v30/pg/migrations/0004_k1_accept.sql)、[协议](../../v30/kernel/accept/README.md)及[独立编码/PG 门](../../v30/tests/k1/test_accept_branches.py)已实现。固定手段为本地私有 socket/SCRAM、原生扩展安装件与离线 runner，真实 fresh PG 两轮；晚写失败、并发和原生错误由真连接取证，未放宽产品角色。首次 `ON CONFLICT` 由于形参同名报 `42702`，改成显式命名约束；独立夹具的 refcodec 原先误传派生 Key11，随后遗漏复制只读视图，现固定由 refcodec 重算并先用已知向量往返。失败原始证据私留，不冒充实测通过。
- 实测普通 Ask：1 个 ready effect，已持有 2 steps（含 closing）/1024 token/0 tools；同键字节级零写，异键仅记 transport alias，异下一状态和跨 run 复用旧请求键冲突，撤权后原键重读拒绝。真实双连接同点阻塞后只一次业务推进。双工具夹具按原参数、真实只读 pins、两个 ordinal 整批接受；本轮累计持有 4 steps/1024 token/2 tool calls，含已有 closing/review 封存但没有重复扣。工具上限 1 或仅够成员步骤、不够 closing 的整批均拒绝，预算和事实等全部原样；篡改批参数无写。STOP 无新 effect 或 point，专留转 released，逐维守恒。
- 强制复核误发 Publish 在 SQL 再拒；正常未开放 Publish 也拒；真 Direct 对未过滤候选可选 Publish，对非空 review-only 选项返回 `no-choice`，没有 accept 调用。原生族不匹配得到真实 `22023`（扩展原诊断），同族但投影模式不符另由 SQL 拒绝。真实晚 COMMIT `P1401` 已看见预期 writes 后作整笔回滚；独立观察者未见部分写，原 PG backend 仍能成功重试。五运行角色全无原生直调及账本写权限。
- 两轮各 **29** 组/ **17** 条直接 SQLSTATE，归一输出一致 `030071e5d1c761c8c3f1a465b3c17233b598f090cd2918039e71095d0d7f7b4f`，报告 `4621887fd255a9299608705af87e9d6469e2d5a4cab16a9c7cbc180e4978e75e`。主代理重算 SQL `65185b5c0c01434e9dfe21944a4271945ae4b0c65445187c2e5c14d9a2107201`、gate `136c097ecee6810be7e9fd9299a8abba4aa0ac628feb337425259c9691ae0dca`、合同 `67c9d9183d707bff9b0c3a1b061342a5621c7843bb4628adee59e390955ba54b`，以及两轮本机进程关闭后 socket/PID 不残留。K1.1/1.2/1.3 另从各自独立双轮原样回归，分别吻合 `367669b2c9ae9d788bb3158a07bb1b2564cf12a36d7b034449d103c0bb9457ea`、`792a4b7e26c04c894b671e401706dd2e58eb674f6ce1227bb58f8055e17c36de`、`b8863c384a8c79f815886bacf8984ee886f058b46297005452158b78aa8e5544`。不创建 Git worktree；所有本轮私有证据（含候选失败）保留，未暂存、未提交或推送。
- 现卡不生成新决策点、attempt、授权、outcome、receipt 或 entry。K1.5 领取/发送、K1.6 结算/批末、K1.7 真实复核/发布、K2 等待/真实 owner/委派/撤销生命周期/激活/恢复故障实验均 `not_run`。原生 trap 传播照原合同，本卡没有制造一次新的 `22000` trap 实测。

### 独立复核收敛与终验

两位原生只读复核者分别审查生产 SQL/权限和 gate/证据。他们未运行测试，主代理按建议加硬并实测：任何尚有 live effect 或 member hold 的点都禁止新的推进（明确去掉布尔结合歧义）；`check_offer` 必须精确返回 1，实际 22023 直接查原扩展诊断；安装前后确认 native 权限只给可信 owner，并用真实越权 grant 注入验证迁移 `55000` 整笔回滚。补入以后置事实参考号 3 而非点号 2 的两工具组、第二次 try 的接受竞争及首 try 损坏后的零写拒绝、已经持有专留却伪造较高冻结余额的非空合法帧、同/异键损坏先验、跨键命令行逐字节与摘要、复核缺 producer 或部署配置的否认、直接查私有事实及私有配置写控。工具未真执行；预算反例用生产 accept，拒绝/冲突零写。扩展匹配对照不替代 PG 的模式、顺序和成本校验。

**终版（取代上方候选）**：两个新私有 PG/真实 native K0 runner 各 **36** 个语义分支，**21** 个直接 SQLSTATE（18×`42501` 角色 ACL、1×`55000` 安装泄露负控、原生 `22023`、晚提交 `P1401`），退出 0；归一回执逐字节 `ec732b2049c76e8956a035533fcbef95ba844c594e76810c664381d3d0a75386`，汇总 `6ea21f375bbce52e0e4d9dee26fe2157c3edf0c1ce3a683478cd360138ec6e9c`。主代理回读 SQL `192b9b1a0b1ab095bac18ce00869abdcae34b018401d44331fd6a71059e6b45f`、合同 `dd01f1f8823f0caf5e3cd5522de6562742e866abc7634d831d14d270eacd7484`、gate `33aa116c7c23e260238fd116d275d8e7ce3e95248249575038eb4c4ad6285e94`、相同归一结果与各轮 owned postmaster/socket 清理。通用版本、权限注入和测试取证都未改前序迁移、旧门或账语义；K1.1–K1.3 原样回归维持上方精确 receipt。开发证据保留、无新树或暂存，不进入 K2。

**交接给 K1.5：**从已提交 `effect` 行读取 `(run,point,ordinal)` 与完整 `K14Q`，别把 `K14R`、受理 try 或 `ready` 当发送许可。`K14H` 只携带承诺，实际预留权威是同一 effect ordinal 的 typed `budget_hold`，领取/授权不能再次扣。K1.4 只固定真实 Started Ask 与两只已钉只读工具的请求表示；后续卡自行验证其 claim、授权、确认提交与连接 IDLE 的边界。
