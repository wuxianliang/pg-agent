# K1.7 · 强制复核编码与零私稿泄露 · DSH_ORACLE_PLAN

2027-01-02（Asia/Shanghai）· **E/P0 候选，未发 P1，未实施。** HEAD `f68839062ecd69c0e53a07b848490a34270cfc56`；K1.6 两真实 PG 每轮各 19 案/4 SQLSTATE，最终回执 `daf8e881310ef83a5da012be7d1cd7ead4a06f38ab909a158780f96bd29c8b4f`，已按原 Turn 结算。只交付 K1.7，DSH 主代理唯一写，无 Git 树/暂存/推送、不提前进入 K1.8 或 K2。当前 `preflight --peak-gib 1` 未通过，余量 10 GiB 不侵占；只做不需大工件的源码审查和计划。继续实施前核绑定、峰值与稳定输入；两轮新 PG 用同一回合私有构建可执行，绝不减机门分母，不复用旧 PGDATA/socket/target，不删/搬历史证据，不外连。

## E · 源码/合同锚点

- [本卡](../designs/v30/roadmap/k0-k1.md#L111-L115) 必须私有区先落后引用；强制复核在发 offer 和 accept 两道门，`review-only` 只审同一候选不带工具，只肯定的确证收据能放行，否决明确失败；超时未知先阻断。实际公开 post-seal、错误重放、跨 run 候选与流/快照/导出/日志零私稿均须机器证据。K1.8 才四组合和跨进程恢复。
- [core §4.2](../designs/v30/core.md#L150-L173)：offer ID 只在点内；复核后仍使用 `answer-candidate` 和同一候选 reference，去掉 review offer；不能从策略自己返回 state[1] 推导肯定收据。只发布的 policy 若 `no-choice`，禁降级/fallback。[core §5](../designs/v30/core.md#L178-L199)、[§7](../designs/v30/core.md#L231-L246) 的成功需有合格候选、真实门、无任何在途/未决、清理达标、在时限内，正文与唯一 seal/终态同事务；无空 effect，流读端当期授权且只读。
- [0001 流](../../v30/pg/migrations/0001_k1_schema.sql#L278-L314) 已有 `stream_head`、`entry`、`public_stream_v1` 和按 `session_user` 绑定的 ACL；只读角色不可触碰私有表。发布需显式生产者运行事实和无洞序列，snapshot/export 只能选择公开投影，不能序列化整表或 `run_fact.private_frame`。新读功能须明确实际 surfaces；没有 UI 的投影标 not_run 而非假通过。
- [K1.6 已验](v30-dsh-k1-6-outcome-settle-2027-01-02.md#v--用户释放空间后的两轮终验)：实际落初始 model-batch 与 tools-done 的未冻结后继，`K16G|01|predecessor|count|ordinal+effect+receipt SHA+K16E`。生产 claim 目前只会 Started（[0003:116–121](../../v30/pg/migrations/0003_k1_claim.sql#L116-L121)），未处理工具/候选后继，原 session 不能再 `start`。K1.4 在 [accept contract](../../v30/kernel/accept/README.md#L21-L32) 明拒 review/publish，无候选写者；只建正常 Ask/批 ready effects。K1.5 [k15_payload](../../v30/pg/migrations/0005_k1_effect_boundary.sql#L129-L178) family=0 真实路径只认 Started 里的 K13O；K1.6 `k16_result_matches` 也只认识 97B K13O/构建 A/B。**仅增加候选表或 publish 端口不能形成真实复核闭环。**
- [已有私有对象工具](../../v30/host/cli/artifact_store.c#L12-L57)：`O_EXCL`、只读封存、`fsync`、`renameatx_np(...RENAME_EXCL)` 和重读 digest；[V29 静态约束](../../v29/tests/test_stream_payload.py#L122-L142) 是私有目录/先持久文件后传 ref 的对照。[V29 stream](../../v29/runtime/provider_stream.py#L58-L107) 只转 visible content 但没有候选复核闸，不能照搬先公开 ModelTextSink；[研究强制复核](../../v30/probes/decision/run.py#L650-L692) 证明错误提供 publish 需 SQL 再拒，`review_done` 仅探针，不能变成直接“标记已通过”产品 writer。
- [冻结 Blood policy 样式](../../v30/probes/vigoo/policy.blood#L4-L38) 只接单 fact，Started 或 ToolsDone 选 Ask **Normal**；ModelBatch 依本地 ref 选 batch；Review 第一次 ReviewOnly 写私有 state `[1]`，然后同种候选 Publish；Direct 只有 publish 可选，不为无选项代审。读取 goldens/正式交付确认实际 Wasm，生产不得导入 probe。K1.7 只两份既有 Blood 策略，Rust 对照及 restart 矩阵留 K1.8；WIT/canonical 键/格式不改。

## E · 独立发现与取舍

两份只读复核核实后点的三类硬拒并指出确切旧字节合同。一是 Started-only claim 和 0004 对后点/复核/发布的拒绝；二是 0005 payload 把 family 0 限在 p1，既有合成 host 只认 K13O 与两个 read-only 槽；三是 0006 既有窄结果验真实 scripted marker、family 0 的末项事实只能发 `model-batch`。因此不能把旧已完成模型收据、旧普通 claim 或受信夹具冒充实际候选/复核。将复核型 request 与候选摘要计入精确已授权输入，复核判定绑定同一 `receipt`/owner 证据，**所有逻辑收据继续只用现有 receipt 表与唯一 effect 键**。不能偷偷复用旧 settle 后再改已追加点/事实；后点策略映射、审核 accept、执行端验证和 settle 分派是待验证的最小联通面。强制 review 的已保留 hold 需转挂给实际 review effect，不增预留；拒绝重复，测试核 `k14_balanced`。已有诊断针对缺 ABI 的面保留，不把未实现导出伪称扫描过。

不采纳“把草稿原文写进 `run_fact.private_frame`”或“新增一个独立 sender 运行时”：虽然旧 0004 用该字段 digest 封候选，但新版映射可以在同一 key13 放实际私有摘要，候选事实只带绑定 descriptor；原规范先私有对象、库中后引用。早期潜伏后点与 legacy 继续由经批准的一个 `agentd` 世代和单 schema 权威管理，不能从两个调度器试图对照。比较新增文件构建同一个新版 host（保留可重建的旧版基线）与在同一 control loop 下扩展已有环境，具体交由 P1 定稿。冻结 K1.5/K1.6 regression 的源码、工具链和分母保持可独立回放；本卡新版不能声称旧版已能真复核。

## P0 · 候选架构与可反证点

1. **真实准入及连续映射。** `0007_k1_review.sql` 追加私有关系与必要 writer 的新版实现，保留 0001–0006 原前缀字节、ACL 和公开 ABI，不能新增可直接绕过 writer 的执行入口。选项 A：安装态把严格旧函数降为 owner-only helper，通过同名精确 ABI 的新 wrapper 分派：Started 保持原语义，model-batch/tools-done/answer-candidate 走窄扩展；复用原 invariant helper 或提炼按点多模映射，跨段 command replay/key、run 锁和事实域统一。对 0006 settled known 模型和下一点分别扩展已知成果分类及消费；不能通过伪造已接受点/授权/收据制造正常证据。选项 B：新的 writer 内实现完整统一 state machine，旧入口保留为私有负例或仅代码参考，不允许两套可被运行角色直达的 writer。具体需明确 `claim_decision` caller/current_try/2 次计账，`accept` review/publish 分派，`claim_effect/authorize` 读取扩展 request frame，owner/settlement evidence adopt 旧 auth/lease/fence；不复制过期 gate fixture 当作产品父流程。已有 `k15_payload` 私有函数可给新版扩展模式而保留 auth writer；已有 `k16_result_matches` 可作已知结果协议分派，然而旧 `settle_v1` 对 family 0 一律追加 `model-batch`，不得先调用它再改写已追加的事实或后继。迁移应记录静态新 writer/内部助手的显式替换，不在生产动态重写 catalog 源码。续接生产用真实 `K16G` 有界 decoder，摘要要内核算，只有已授权 ordinal 成果给下一 Ask；K0 Blood ToolsDone 的兼容是 Ask Normal，按触发事实/授权 pin 区分正常候选调用。
2. **制品证据与权限。** 新建 `v30/host/candidate/` 在监督私有根下只收真实合成模型的可见字节，限定大小、不收原始响应或思考文本，核 UTF-8、按 SHA256 安全原子封存，来源键 `run/effect/attempt/owner_epoch/fence/request_sha` 与当前的 known outcome/receipt 和 pin 绑定；库内私有表只存不可变摘要与受信 locator/长度、不存原始 draft。候选注册只能从同一 owner 真结果产生或在真实候选模型 settle 的事务安置。文字交接用私有 fd/管道，不进 argv、stderr、SQL statement/error 可见输入或普通 JSON report。只读投影拿不到任何未发布 artifact locator。发布前从既定私有对象位置以授权 host 读同一内容并验证 SHA/长度，缺/错对象阻断，不用 caller 重拼文本。方案 A：host 在发布候选时把已验证正文字节作为 `accept` 不变签名下的单独受信附件/版本绑定入口送 PG，PG 仅最终批准事务写公开正文。方案 B：`accept` 原子公开内容引用+seal，独立授权的公开宿主再按该引用读取已封存 bytes，不让 PG 读任意路径（优先避免把尚未批准的文本作为调用参数）。两方案都须对实际公开快照/导出/日志/普通客户端投影观察，未实现面单列 not_run；文件 IO 不进 SQL 事务。
3. **复核与发布。** `review-only` request 必须含当前候选 ID+摘要与原调用身份，最多一次（冻结组有唯一 review effect），无工具选项，关联原 `attempt/owner_epoch/fence/request_sha`、合格 known outcome 与当次成功 receipt、候选仍为当前，只有肯定专用裁决。`completed`、同 digest 另一 run、旧版本候选、旧审程、false verdict/超时/unknown 都不足；否决显式失败，未知不得回退或重发。复核专留从原 hold 转移给 review effect 的 typed member 且守恒，不二次预留。publish 是内部接受：锁序 session→run→point→候选/review/effect/预算→事实/流，原生真实性 recheck 与 SQL 双门、生命周期/cleanup/期限 settled 必要条件后一次落公开引用/正文和 seq、唯一 seal、run succeeded、点 consumed/私有状态与 readback。提交失败或并发重放无额外 entry/效应（CAS + stable accept identity）。非成功则无正文，仅按规范可达失败/未决；closing 保守账守恒。
4. **验收设计。** [本卡](../designs/v30/roadmap/k0-k1.md#L111-L115) 既要求实际发布，还要求禁止私稿；机门必须有已知阳性。两个独立 fresh PG/SCRAM + 真实已钉 Blood owner/Wasmtime Direct/Review，真实开始点与 later claim/authorize/settle，现卡域尽可能贯通；注入 B 错误、宿主误给 publish、恶意私有 state、另一 run/旧候选/缺肯定证据/否决/超时，查 stream+快照+导出+日志**原 bytes** 各自零匹配，正确发布后出现目标正文恰一次，seal 后无追加，回滚后原 backend 可继续。K1.6 前序真机门不改与真回归，K1.8 的 Rust/重启不提前。测试需真实编译、持保留文件/证据，从不删历史，也不将未测的用户面/cleanup 说成已过。

**P1 要反证：**固定 ABI 及先前冻结字节下，哪条产物→候选→review→receipt→publish→公开读取最小并真正连住已有 K16G 后继点？哪些型账/身份复核和读端必须本卡完成，怎样让零草稿证据覆盖真实入库与公开路径又不导入 K2，如何证明复核权不是策略直接回显？

## P1 · 单一完整独立审阅

在原专用工作区的 K1.7 独立空白后台页只发一次直接 `plan`。Oracle `CLI·GPT-6.3 Astra XHigh` 完整 `REVISE`，有 `END K1.7 PLAN`；回显 `d577615c62eeffe2845d64297a11d319f19ff7cddc30ec0d1463c80076b36de9`（来源）与 `0a293fffe69f6353c11ace2615af8fedfd8570a680e5e23c2e494d345165d7f9`（稿），答复 SHA `8e4ac8ed44f1e171022f1f638b0b165c0bf95fb683a6d61320fc0a829ee007c5`。采纳单发送者、私有 descriptor→绑定复核→同事务公开投影+seal、旧事实不改、最少 16×2 的真实 gate；不因 Oracle 计划就宣称实现或通过。

## P2 · 定稿，分层实施

- 原文依据：[固定映射和复核不信策略私态](../designs/v30/core.md#L148-L173)、[唯一推进/发布](../designs/v30/core.md#L178-L199)、[零草稿/守恒](../designs/v30/core.md#L233-L246)、[已登记及冻结的 stream schema](../../v30/pg/migrations/0001_k1_schema.sql#L278-L314)。0007 将用同一 ABI 的静态新版 dispatch（必要的归档 helper 不对运行时角色开放），兼容原 key/order 和 K13/K14/K15/K16 已验证路径。实际后续状态为 `Started → model-batch → tools-done → answer-candidate`; 先于 review 的 `tools-done` 向既有 Blood strategy 提供 Normal，不改 WIT；同候选通过后 `answer-candidate` 再开一点、只 offer Publish；复核否决非成功终止、不能生成公开草稿，未知确证缺失零新许可。旧 `settle` 不能先追加 model-batch 再改写。不增加第二发送权威、outcome 或 receipt 表。
- 使用 `K17C | 01 | canonical CBOR [run UUID bytes, epoch:u64, source effect UUID bytes, bytes_length, bytes_sha256]`，限定 1..65536 私有 UTF-8 bytes，后续 `K17O` 与 `K17E` 在当前点、模型 pin、完整输入与 exact 请求 digest 下绑定该 descriptor 的原 bytes/摘要及 known verdict；旧 K16E 不用于伪表示新 family0。实际字节摘要在 canonical CBOR key13，`answer-candidate.run_fact` 只含 descriptor，key19 摘要不得携带草稿。scope 由 run/epoch/source ref/digest 全部确定，不能拿不同 run 相同内容绕过。对象先在同一私有 run 域 `O_EXCL`、落盘、无覆盖 rename、同步目录、全量核读后才交 descriptor，未证明耐久不得引用；坏/失对象拒绝、不得恢复出“猜测正文”。早期草稿不进入 PG、argv、普通日志或公开输出；最终允许披露的实际字节由再次授权 reader 从已成功+已 seal 的匹配 ref 读取并验精确摘要。
- 扩展 `K14Q` 家族 0 用显式 mode（正常第二次模型 / review-only），实际 Blood owner 产生规范肯定或否决，review 请求只带当前候选输入，不夹带工具，匹配授权元组和 exact verdict receipt 才合格。强制 hold 1 step/1024 token 转挂为该次 `member`，不再次增加预留；可选复核预算另查正常余额。旧候选的 receipt 对当前 ref 即使 digest 文本重合也不能通用。实际 publish 内部接受，不造 effect、receipt 或另外可独立发布的 helper；绑定 rev/offer/point/current candidate/eligibility/cleanup/截止，在一个锁定 `(run,epoch)` 的事务内追加已批准 descriptor 和 seal 两部分（连续 seq、不同 part）、更新 head/sealed/run succeeded、点与 command/accept 结果；无活授权或未决行动才准。
- 主代理接纳 P1 的 16 案/两全新私有 PG 最低门：强制肯定、直接、可选肯定、Direct no-choice；错误 offer、否决、未知、仅回显数字；替换、跨 candidate/effect/attempt/model、对象坏、读端越权；清理不齐、未结清、超时、并发重放。同一运行链中的实际 clean Blood dispatch，零公开 bytes 要逐处真实观察（公开投影/已授权 reader、状态 wire、普通日志）；不存在的 export 明示 absent，未连的 snapshot 标 `not_run`，不造覆盖。
- **容量条件**：源材料与一次完整咨询已结束。`retention.py preflight --peak-gib 1` 当轮退出 2（至 P1 返回实测约 11016 MiB，低于 11264 MiB）；K1.7 真联验峰值仍需重新估算，不能假定 1 GiB 已够。禁止启动 builds/私有 PG；静态、独立且不产生大工件的实现先推进，所有前序证据与候选保留，复核计划不重发。写域内新私有 `v30/host/candidate`、`v30/kernel/review`、`0007_k1_review.sql`、同一个 `agentd` 的新版/扩展组件及 `test_review_private.py`；不改旧迁移字节、不提前进入 K1.8/K2。无测试 PASS 声明。

## I · 已完成的独立候选存储切片；整卡仍待实现与实测

新增 [私有存储/CBOR codec](../../v30/host/candidate/store.c) 与 [内部接口](../../v30/host/candidate/store.h)，采用 run/epoch/source effect/digest 受控组件、长度和有效 UTF-8 检查、root/subdir 权限/no-follow、O_EXCL 临时写、文件与目录 fsync、禁止覆盖以及全量回读 digest/长度；无 PG capability、日志输出、代发或公开读取。新增 [0007](../../v30/pg/migrations/0007_k1_review.sql) 的 owner-only 数据结构与 canonical descriptor 助手，既有 schema 为基础，未开放 runtime writer 或 public surface。新增 [组件检查源码](../../v30/tests/k1/candidate_store_check.c)，包含精确复读、非法 bytes、非规范 CBOR、跨 run 和真实错字节对象的待实跑用例；[协议](../../v30/kernel/review/README.md) 明确候选 descriptor 或 review 请求并非批准。

已用锁定 LLVM 做上述 C 源的 `-fsyntax-only`，无编译产物；按独立内存向量核 K17C 77 bytes 及字段偏移/容量，向量 SHA `333bc63894c45a2b2bff6eb570a9d7f7ff013c7a4eac55aa63831659770f8f0b`，并核源码空白与前卡准确回执。不宣称组件测试通过、SQL 安装、实际候选写盘或机门已运行；没有构建、启动 PG 或创建 Git 树。冻结旧文件无改动、没有暂存或提交。

**尚缺整链整合与动态证据。** candidate store 是可独立复用的实现切片；必须完成新版后点 claim/accept、owner 措施和真实绑定 verdict、review settle、publish/seal 及只读授权 reader，随后按 P2 跑两轮并由独立 V 核。当前工作卷实读约 11015 MiB，`preflight --peak-gib 1` 仍退出 2（最低 11264 MiB），不能开始当轮的 native 链接或真实数据库动态验证；未删/覆写任何前卡证据。恢复时按实际完整构建/门峰值预检和继续当前唯一计划，不重发 Oracle、不启 K1.8。

## I · K1.6 首次后继接入（静态证据）

按续接准入在 [0007](../../v30/pg/migrations/0007_k1_review.sql) 接入第一条真实后点映射：对外仍只有 `claim_decision_v1`，原 Started 函数只作 owner-only 委托。p2 `model-batch` 从 0006 已提交的 K16G 开始，逐字节重建原受理、授权 tuple、known evidence、原结算事实/逻辑收据及其后继编号；异常、还未结算、改动后的位串不能铸造一点或一次 try。通过确切 bundle/eight pins、Start 原权限 mask、owner-only 预设及合法余额，冻结已允许的 A/B 原始 ordinal 与确定性有界参数；输出既有 K13R/K13E 和 K14O 成员格式，不开第二 writer/ABI，不回填或改写旧事件。后者以已有正常批量 accept/authorize/settle 消费。旧 `0001–0006` 与 gate 文件不改。

另写 [后点专项机门](../../v30/tests/k1/test_review_batch.py)：以原 clean Blood owner 及原 Wasmtime，从真 `start` 到真初始收据，再用生产 claim 接批、两实工具、末项屏障；测试逻辑检查错前序、跨点 key 复用、原键零写、两次前扣、确定性 ordinal/hold 与冻结字节，明确下一 `tools-done` 仅落点仍不可领取。owner-only 配置外没有手造后续 offer/claim/owner 结果。该专项不是完整复核/发布门，也未实跑。完成 Python AST/import、既有 C 双源 syntax-only、空白及单独内存帧/CBOR 投影对照（向量 `f600559808149530238cb6495470a21ce484e61d93a099bb2801fd7f02c3b3e0`），不声称 PG SQL 安装、真实工具路径或零泄露通过。当前可用 11019 MiB，最低 11264 MiB，1 GiB 预检仍拒；未启动联编或真 PostgreSQL。下一片为 `tools-done` 后模型、候选及受信 review 转移到 Publish，随后真实独立两轮机验；未提前启后卡或暂存。

## I · `tools-done` 收据证明与第二次模型输入（静态切片）

[0007](../../v30/pg/migrations/0007_k1_review.sql) 追加 **owner-only** 派生器，不对任何运行时角色授予新权限。它从唯一后继点反查 `model-batch` 原接受事实与 binding、两已钉槽的准确 ordinal/请求、同一原 fence 的授权摘要、known K16E、对应 K16R 和 settled fact；按原顺序逐字节重建 K16G，且只有最后一份收据可指向 p3。B 业务错误照原 ordinal 存在，错候选上下文、错请求、缺或调包 receipt、未知都不生成可信输入。派生 `K17T` 仅携带两份已归因结构化结果与证据摘要，`K17O` 另外绑定当前 p3、模型 pin、fact reference、上下文 digest 及截止；无 draft 文字，无新许可。未启用 p3 Claim 或 Accept，以免下游还没有安全候选 sink 时创造不能执行的新 effect。

新增 [C 解析器](../../v30/host/candidate/tools_context.c)及[组件负例](../../v30/tests/k1/tools_context_check.c)，检查精确长度、模型/运行/本地点选项、上下文 digest、ordinal 与已知业务错误及截止，失败时不向模型交半个结果。[现有批专项门](../../v30/tests/k1/test_review_batch.py)接上真实 receipt→SQL 上下文的独立字节 oracle，以及私有函数 ACL、替换同批 receipt、篡改事实、错误点/ID；另将 C 组件纳入同一受控离线构建目录。过了 C `-fsyntax-only`、Python AST/import、内存向量与空白检查；独立 K17T+K17O 内存向量 `fbb2478f24a5365d278c368b9638add698b48c687e5450a41974366693ac8078`。尚未链接、未跑 PG 或声称 stage PASS。工作卷 11016 MiB，按至少 1 GiB 峰值 + 10 GiB 储备预检仍拒；未删/搬任何证据，也无暂存、K1.8 或 K2。下一正常准入应接好通过此证明的 p3 Claim/Accept 与同一 sender 候选落盘边界；在满足实际容量后先跑新专项，再完成整卡公开/复核双轮。

独立只读复核确认 K14/K16/K17 字段偏移、乱序末项标记和 known error 对照；主代理已补确切连续 fact 序列、原 seed 再推导参数、K14P 长度与接受事实的固定 producer，以及当前 offer 与历史已核销输入的区别（`stopping` 无 offer，但可纯读历史输入）。复核仅静态，不替代运行；旧 K1.6 缓存/二进制未用作本卡合格证明。

## I · p3 第二 Normal 模型的 Claim/Accept（仍未发）

本轮在 [0007](../../v30/pg/migrations/0007_k1_review.sql) 把先前私有 K17T/K17O 推导接入两个原运行入口，只有 `tools-done` p3 走新分支。Claim 按原权限与会话/点锁；在 `answer_freeze` 持久固定首次短时钟投影，双试分别有限扣记，新 key 读取原 freeze，原 key 不新扣。Accept 重新走同一投影，精确重建 snapshot/offer、复核最新 try 的所有账迹、匹配实际 policy pin 并调用原生扩展；同 proposal 回读、异内容冲突，真实 SQL 短事务原子保留原 `closing`/`review`，只扣 `1 step/1024 tokens` 写唯一 ready 模型 effect。K17Q body 为原准确 `K17O[95]+K17T[197]` 的 297 bytes 在 K14Q family 0 下绑定；条件约束保证没有可被复用的 Started 描述。未添加第二发送或 receipt writer。

[专项门](../../v30/tests/k1/test_review_batch.py)新增 p3 两次同帧、历史复读、真实策略的 Normal 选择、错误 offer/过期 try、原授权谓词仍拒 K17Q、exact request/typed hold 的拟机验项。原 legacy sender 的 K13O p1 限制不改，它在创建 attempt 前拒绝该新 effect；因此此中间迁移仍不可部署为完整 runtime。下一片需同一个 sender 在新资格下校验 K17Q、真实合成模型输出私有内容、确切落盘证明/receipt，再接 review 和 Publish。

已检查 Python AST/import/入口、C 静态语法、SQL/C 字节布局与空白。独立内存 K17Q/K14Q/p3 canonical 向量 `9ddd94c6e693b5e8c99d979f28300dc2c4fc67da3dda2db4dc6bc7dd2f7140e2`；只能证明该向量与静态边界，无 SQL 安装/真实 WASM/PG/发布证据。当前实测 **11225 MiB** 小于最低 **11264 MiB**，仍未通过 1 GiB 峰值/10 GiB 保留预检，未启构建或 PG。没有新增 Git 树、暂存或清理历史；原计划不重发，不开 K1.8。

后续接 sender 时，不得在 effect 已处于 `executing` 后调用仅适用于 open/deciding 的 `k17_answer_offer` 来重造身份。应复核原 consumed 点、接受事实/收据、冻结 offer bytes 和 exact K17Q，再用可历史验证的 `k17_tools_context` 与真实已 pin 模型核对；继续复用 [既有已提交后许可与 IDLE 路径](../../v30/host/agentd/host.c#L154-L229)，不跳过 claim/auth，只扩展同一执行入口。真实后续结果只在授权 owner 的私有缓冲/管道中过渡，候选正文不写入普通 report。

## I · 原发送材料与私有候选证据（仍未接通 sender/settle）

本轮 [0007](../../v30/pg/migrations/0007_k1_review.sql) 新增仅 owner 可达的原始材料重建：从 consumed p3、唯一受理/原事实、原 K17O 和工具收据、固定 K13E、实际 pin graph 重建完整 K15 payload，验证同一个 K17Q；单独的 live 分支核 executing、期限、原 member hold 与余额守恒。历史只读与 live 准入分开；冻结的原 sender 不会因这些 helper 获得新能力。私有 K17E validator 再核当前已授权的精确原 `attempt/owner_epoch/fence/request digest` 与同 run/source 的规范 K17C，候选元数据不从 caller 选的路径或普通 report 得到，也不会把未授权的 ready effect 当成已经返回结果。顺手补齐 missing-freeze 稳定拒绝与私有 helper 显式 ACL。

[候选适配器](../../v30/host/candidate/answer_evidence.c)只接同一次原 `K15C/K15A/独立 live witness` 的已确认原值，并检查实际 scope、原请求/include context digest、原许可入场时刻；不自己认领、调用 owner 或取得 permit。实际返还 bytes 只有先走私有 store 的同 scope 封存与完整 digest 回读，才产生只携 descriptor 的 K17E；object epoch 为 1，与尝试 owner epoch 区分。新增 [独立 C 组件待实跑](../../v30/tests/k1/answer_evidence_check.c) 以及 [专项 SQL 负例](../../v30/tests/k1/test_review_batch.py)；预定伪 witness/不同 run/入场超时无新增私有对象、正确重读与重复 descriptor 字节一致，释放 hold 不可得到 live payload、错误 request、无真实发送授权和运行组直接调用均拒。只有真实编译/PG 后才能断言这些结果，本轮不声称已实跑。

已完成 C17 `-fsyntax-only`、Python AST/import、候选范围空白复查以及独立内存 K15/K17E 协议对照（本向量 K17E 正好 **199 bytes**，SHA `894be31d9dcd3d7dadccac5b6d69384b9bf02a01257a442051477b2c6d435615`）；K1.6 前置源/产物交接不变。实测 **11227 MiB** 低于最低 11264 MiB，1 GiB 预检仍拒，未启动 PG、构建或功能验收。下一片明确仍需：单一 sender 接真正模型、使用私有 K17E 的唯一结果 writer 与结算事务、登记候选、绑定复核与 Publish；不提前开放旧 sender 或后卡。保留全部旧 evidence，不清理或新开 Git 树。

## I · 候选结果与结算写入口（未启用 K17Q 发送）

[0007](../../v30/pg/migrations/0007_k1_review.sql) 原地替换原 `record_outcome_v1` 和 `settle_v1`，保留签名、授权、传输 key、锁序、唯一 outcome/receipt 表与原调用读回格式。只对 p3 增加确切 K17Q 的绑定：凭原已授权尝试登记 descriptor-only K17E；未知继续用原 K16E unknown，保留阻断与不转已知。仍只在现有结算内核销 member，准时且可推进时同事务写原收据、原 settled、私有候选行/当前指针及唯一 point 4，K17F 私有后继事实绑定原收据摘要和原 K17C。晚到已知仍写账与收据但不开后继；相同请求及只读 lost-ACK 校验同一收据，不放行正文。K1.5 sender 仍不认领 p3；没有成功复核、Publish 或公开读口。

复核 H1/H2：K17E v1 限 object epoch 1，通用 K17C 编解码不构成准入；只认带原发送证据的结算所登记的行。未登记的私有文件保留不可见，不能靠目录扫描获得权限；K1 无同 effect 的换尝试；真实 sender 仍需从新 READ ONLY `LIVE_WITNESS` 及所有连接 IDLE 获取一次性许可，不以帧相等替代。专项加入无尝试直接 Record/Settle、writer ACL、错误 UTF-8/长度/根与输出不变，与原 sender 仍拒发共同作为待实跑负控。

已运行 C17 静态语法、Python AST/import、冻结源核对、空白检查、独立 K17F 向量 `93863cdf810b7dd4dbfd80553950ede4105589c1091f6c2e6216844221116e1a`。最低预检样本 **11221 MiB < 11264 MiB**；不链接、不启 PG，未验证 SQL 安装、真实入库、原 ABI 运行回归或 K1.7 双轮。下一片接同一 Blood sender 的真实模型与独立 witness/IDLE/permit，再串联复核与发布；仍不进入 K1.8。新增树、已构建二进制或待处置制品：无。

Sender 对接重点：[原 `k15_store_observe`](../../v30/host/agentd/host.c#L240-L269) 当前只保存布尔标记，新的构建应保存真正只读连接返回的独立原帧；在原 `k15_owner_enter` 的最终时钟/IDLE 门以同一次许可保存入场时刻，不能在结果回来后重采样或用授权帧冒充 witness。私有写入及回读不夹在任何 PG 事务内；保存结果证据使用原 writer，任何不确定返回不可自动再发。

## I · Sender 的候选结果端口与历史回读加固

[0007](../../v30/pg/migrations/0007_k1_review.sql) 采纳静态评审：拒绝有旧版未资格化 later effect 的升级；仍允许上一轮 Tool barrier 只打开 p3，检查缺失或多重 0006 证据约束并在异常时回滚整迁移。首次 Record/Settle 继续核完整原 K17Q 材料；同已提交的结果/收据重读不依赖目前的 accept_profile 或 pin 数量，仍验原授权、原证据、规范描述符和收据链。晚到无后继也绑定 exact settled fact/producer/seq，保守核销而不是释放已发送量。表级形状约束不代替唯一 writer 的语义检查。

[私有 C 结果端口](../../v30/host/agentd/answer_store_port.c) 给同一 Blood sender 提供原 Record/Settle SQL 的固定参数与事务模式检查，精确核对 K16O/K16R 的原授权 tuple、证据 SHA、next=0/4；由调用者开始、提交、确认原事务与保存原 key。独立 READ ONLY 路径只接受 `RECEIPT_READBACK`，不创建授权、重试或调用 owner。实际 unknown 可从已确认入场材料生成原 K16E，不可送结算；确定候选仍先存私有再提交 descriptor-only K17E。仍未接到生产派发；新文件是 C port 而非第二个运行时。

已过 C17 静态语法（PG18.4 头）、Python AST/import、冻结前序 pins，以及独立 known/unknown/reply 向量 `28daad98c85a8db413062c68758eab0dd7102eb8d3f973a7bac117cb0adfae84`。专项编排加入缺前置、歧义约束原子回滚、wrong epoch、unknown 不可结算与双 reply 错摘要/next 的负例，待实跑。实测 **11241 MiB < 11264 MiB**；未链接、未启 PG、未执行机门。Blood bridge 仅版本读回 `0.0.26`，离线 kit 不含已安装 guide；继续实现时用同固定提交的现有源码与参考，不切工具链。下一步接同一 sender 的独立见证、真实 Blood 二段模型及候选产出，再加绑定 Review/Publish。新增树或已构建制品：无。

## I · 同一 Blood sender 的 p3 候选接线（源已接通，未实跑）

[版本装配](../../v30/host/agentd/candidate_generation.py) 对 K1.5 源字节和唯一锚点硬核验，离线生成有候选能力的同一个 Blood `agentd`，不复制驱动循环、不改 0001–0006 或原 K1.5 构建。[0007](../../v30/pg/migrations/0007_k1_review.sql) 的 `k15_payload` 只在 candidate-v1 方言接 K17Q；这是解析兼容标记，仍用原会话、活 owner、准确接受/请求、资金、时钟/lease 与唯一尝试，原代际在 claim attempt 前仍拒。生成的 sender 沿用原同一 `k15_store_observe`，保存真正独立只读返回的 `LIVE_WITNESS`，确认两连接 IDLE 且原 COMMIT tag 和最终入场时钟通过后才可使用原 move-only Permit。[二段模型](../../v30/owners/k17/answer_owner.blood) 一次调用，只用实际两槽的 class/operand/value 生成私有字节；不接触 PG/文件/网络。[同调用结果分支](../../v30/host/agentd/answer_dispatch.inc) 只缓冲实际返回，先私有落盘及 digest 回读，再原 Record/Settle 记一收据和 point4；明确未知可记账为 unknown、阻断、不结算、不再发。确定不一致或 commit 不确认都不换 key；可使用同 key 独立只读核原结算。C 端口同时补上原 run/effect 强制相等与 conflict/unverified 区分。

[专项门](../../v30/tests/k1/test_review_batch.py) 加真实原 sender 兼容/不误领，以及候选代际三 fresh PG 情形（确定结果、遮挡结算 ACK 只读、`unknown` 零再发），预定独立验证实际两个 tool 数据生成正文、私有 0400、唯一原收据与同 scope point4、无公开 entry。都还没有实跑，不是 K1.7 阶段双轮。已过 Python AST/import、生成源的 C17 严格语法（声明用最小仅语法 stub，不能证明 Blood header/ABI）和冻结前置源；渲染指纹 `ee35b48ad6243630ff52acfad639138fd7f40f971d7a654fcd05e6867d52d4fe`。三 PG 保留加两代编译峰值按 2 GiB 预检，实测 **11231 MiB < 12288 MiB**，未链接、未启 PG、未验证 Blood build 或 SQL 安装。保留仅源码的私有语法诊断目录，无 worktree / 已构建制品。下一步补齐同候选真实 Review verdict 与 Publish；也可在通过预检之后先实际运行专项门收敛本片风险。不开 K1.8。

## I · p4 绑定 ReviewOnly 选择、冻结和专留转挂

[0007](../../v30/pg/migrations/0007_k1_review.sql) 从实际 p3 的原授权、K17E、唯一 K16R、settled/answer-candidate 事实、scope 当前指针和同一规范描述符导出 p4。私有 proof 不错误借用当前评价登录当作历史 execution owner。扩展同一 Claim/Accept 的 late projection：精确 22 键冻结、`key13=候选正文摘要`、`key19=当前候选 ref`；强制只给 `Ask ReviewOnly`（原 WIT mode 2、family 0），即使私有 state 伪填 `[1]` 或 host 试选 Publish，Accept 仍单独拒绝。可选 review 普通余额够才提供 ReviewOnly；Publish 目前不执行。两个 try 复用同一个图、输入、供给与时钟。复核受理保留原原生检查、exact proposal/readback，仅建同一候选唯一 effect/link，不是 verdict；将专留的 1 step/1024 token 转挂为实际 review member，run_budget 保持原总量，可选则另从普通余额保留。K17V/K17W 绑定原候选描述符、模型/源 receipt、模式、期限及 exact request。另加 owner-only 历史材料重建，现有 sender 仍不认领 p4，无 Publish。

[专项门](../../v30/tests/k1/test_review_batch.py) 加候选摘要替换拒绝、同 frame 双次、`[1]` 不批准、真实已钉 Direct `no-choice`、Review 选真实 mode 2、专留转挂不新扣与 same-key 一次写，及 p4 sender 当前仍拒与私有三表 ACL。收口前序 dispatch 复核：把 C include 连同 Blood owner 和生成源同一清单固定；世代 GUC 只是执行方言，不代替 evaluator/owner 权限。Record COMMIT 未确认只停止，不声称跨进程恢复；只读原 key 路径限结算，K2 另做。PG 保留私有摘要而无正文，不把摘要当秘密材料或公开 ref 权限。

通过 AST/import、冻结源和独立 Review `K17V/K17W/CBOR` 向量 `fce9dbe26cb81a4e1d8b5c3de0512896ca3be667b3b1a500cd9a48e73ffe20d5`。真预检 **11182 MiB < 12288 MiB**，未跑构建、SQL 安装、实际复核策略或机门。下一步在同一 sender 接 review K17W 仅私有 candidate 读、真实裁决及原结算后继/否决/未知，再接原 Accept 内 Publish/seal 和授权 reader。新增 worktree、制品或可退役证据：无。

## I · 绑定真实类型裁决的唯一结算分支（发送仍未启用）

[0007](../../v30/pg/migrations/0007_k1_review.sql) 原 Record/Settle 现支持 p4 绑定 K17J：150 B，原 K16I 身份及已接受 ReviewOnly request 承诺模型、无工具和同一 K17C，尾部只传类型裁决（02 肯定、04 否决）与描述符摘要。未知保留 K16E 03、阻断且不可借已知补写。准时肯定以原唯一收据原子开 p5，仍是同一候选 `answer-candidate`，私有 K17A 把收据、裁决证据和描述符绑定；晚到不能开 p5。执行中的确证否决只核销原复核专留，释放未用 closing 步，原收据、明确 `review-denied`、`failed` 和空 seal 同事务。只读或原键重读检查对应原事实及后继，不二次扣账。加 [同候选实际肯定收据的私有判定](../../v30/pg/migrations/0007_k1_review.sql)；没有真实收据、晚到、否决、未知或仅策略 `[1]` 均不满足。

按上轮评审将强制策略预算投影限制为实际可转的专留（1/1024，不叠加普通可用量），仅 Publish 的可选点只展示真实 closing 步；坏 p3/p4 触发事实不回落旧 writer。新增核 deadline/member/no-outcome 的私有 live review payload，仍未就绪不接 `k15_payload` p4。新增 [C ReviewOnly/K17J](../../v30/host/candidate/review_evidence.c) 对 128B offer、真实 claim/auth/witness 相等 bytes、期钟与 descriptor 绑定的解析及编码，原 C Record/Settle port 验肯定、否决和 unknown 的 receipt 语义，尚未从实际复核 owner 接入。已补三试限制、实际 1/1024 frame、缺裁决不匹配等拟实跑用例。

C17 `-fsyntax-only`、Python AST/import、冻结 pins 与独立 verdict/successor/denial 向量 `f3a0b001a6bc6bd32c4de8cbad8e9cad4e7ed8a3a1e7b5b08a23e0d7663526ad` 通过。**11186 MiB < 12288 MiB**，未链接、未启 PG、未作机验。下一轮接同一个 Blood sender 只读实际私有候选及实际复核结果，仍要再做 Publish/seal 与授权 reader。新增树、已构建制品、可退役证据：无。

## I · 同一发送者接通候选绑定复核

原 [候选代际](../../v30/host/agentd/candidate_generation.py) 增 K17W 分支，原 `claim_effect_v1` / `authorize_once_v1` 包含当前身份、原 deadline、member 和独立 `LIVE_WITNESS`；沿同一 Blood Permit、IDLE、原事务与唯一结果/收据路径，不新增运行入口。许可消费后对当前授权描述符做一次有界私有读和长度/摘要校验，只把 bytes 给 [合成复核模型](../../v30/owners/k17/answer_owner.blood)，它从实际正文核两条工具结果结构、顺序与值，返回专用肯定/否决，非策略 state。缺对象/不确证只记录 unknown，不结算或重发。未以静态代码宣称运行。进一步固定 PG candidate object epoch=1；用于后续发布的资格要求当前 deciding、deadline 内、p5 开放/当前头、无 stream head，历史收据不能再次成为发布许可。Publish 仍须独立完成单事务校验和批准后读回。

[专项门](../../v30/tests/k1/test_review_batch.py) 补生产代际真实 review 路径、肯定原 K17J/唯一收据/当前 p5、人工关 p5 后不重新取得资格及 review unknown 零后继/零重发。实际否决的 PG 用例仍待覆盖。已过 Python AST/import、冻结旧 pins 与生成 C strict syntax（使用声明 stub，不等于真实 Blood/link）；render `8fbb1c9fc2fb2bc21e03900bcdc4ce1a2b16c900573ea220e47bb6bae934d557`，独立候选四组输入向量 `e1a898fe0c97b25afbb208ec51cdf9c39174fec84f486ac96d184be658fba234`。峰值预检样本 **11204 MiB < 12288 MiB**，未链接、未启 PG、未跑专项门；新增仅私有源码语法证据，无 worktree 或二进制。下一步接原 Accept 内全量 Publish 与授权 reader，不开 K1.8。

## I · 同候选 Publish、原子封口与批准后读回

[0007](../../v30/pg/migrations/0007_k1_review.sql) 将 p5 纳入原 Claim/同一双次冻结：key 13、key 19 仍是同一候选，唯一 Publish offer 绑定实际肯定 verdict 的原收据。p4 可选/直接 Publish 仍以原模型收据为根；强制分支重验不让选。原 Accept 在同事务消耗 closing 1 步、消费点、写成功事实/终态、连续 descriptor+seal 两条与原 request key/accept_once；没有额外 effect、attempt 或外呼收据。历史 replay 单独验证已封流和原提案，同 key/alias 不重复公开，变提案冲突，已存在 stream head 不得追加。

同一[候选代际](../../v30/host/agentd/candidate_generation.py) 的两个非发送模式：绑定 execution owner 用 `check-publish-4/5` 获当前冻结的 K17B，退出 PG 语句并核读实际私有文件，只记录当前 run/点/try/owner/offer/descriptor 的短期就绪；此口没有发布、公开或授权发送的能力。`read-published` 沿原只读视图/session ACL 获取成功 sealed 的 K17P/K17Z，PG idle 时核实际对象，再查相同授权流才发正文，不把 caller 的 hash/路径当权限。PG/文件不做伪原子承诺；恶化为缺失或损坏时读回失败。保持私有 store、冻结前序和唯一现有 sender，未接用户 snapshot/export。

[专项机门源码](../../v30/tests/k1/test_review_batch.py) 接真实强制复核后 p5 双次冻结、缺验证/错 offer、私有空根、隔离坏对象、合法 host 核读、独立连接看不到未提交 Publish、rollback、原键/别名、closing 核销和实读拒绝无绑定 reader。直出/可选复核、真实否决与最终 ≥16×2 仍未补齐或实跑。静态 C17（生成 host 用声明 stub）、Python AST/import、SQL 定界/括号检查、冻结源和独立 K17B/P/Z/U 向量 `5b66bd4ee917fc96b21c85efef2a3c67d0465263c30925fae716c45f580ebc78`，不等于 SQL 安装、真实 Blood 或 PG 通过。专项预计新增峰值 2 GiB（两代构建、四个保留 PG trace）加 10 GiB 储备，预检实测 **11196 MiB < 12288 MiB**，未启构建/PG；最终机门需重新估峰。无新增 Git 树、构建制品或可退役证据；未暂存，不进入 K1.8。

独立静态复核对齐 K17B 字段、p5→Accept→封口/回读及事务锁序；不能替代实跑。PG 认证 execution owner 的 scoped readiness 报告，**不证明持有该登录凭据的进程已做文件 IO**；真实读取由受信 C host 保证，调用凭据不能交给不受信方。按复核将就绪 30 秒窗口与 deadline 的最后检查放到锁住观察记录以后。p4 直接发布仍无实跑覆盖。

续接：先补 Direct 与可选 Review 的实际策略选择和真实工件读回；否决必须让编译过的合成复核者看到真实、已私有持久的候选后判出，不可直接插裁决/收据。最终门另作双连接竞态、未结清资金/授权、关闭/过期点、跨运行与错绑定、断言缺对象/坏字节不发布；每轮只读取冻结工具链和只读输入，在新 PGDATA 与新 socket 中生成独立可核证据。容量未过时只推进源码与明确记录 not_run，不降分母或挪用以前的动态结果。

## I · Direct、可选 Review 与真实合成否决的专项源码

[专项门](../../v30/tests/k1/test_review_batch.py) 由四例扩为七例，仍不是最终 K1.7 双轮门。`direct` 用可选 profile 和原 Direct policy 在 p4 选唯一 Publish，核 p4 offer/预算、缺/坏/合法私有对象、rollback、原子 seal、原键/别名、授权 reader 和零新增外部工作；`optional-review` 用同一 profile 的 Review policy 在 p4 选 ReviewOnly，再以实际肯定收据开 p5；强制与可选两条 p5 都按 profile 的 mandatory 位重算 K17V。预算断言不再写死强制复核预留。`review-denied` 不插裁决或收据：固定输入使两个真实只读工具返回 operand 2/3 的合法结果，私有候选先完整通过[合成复核者](../../v30/owners/k17/answer_owner.blood) 的形状、顺序和值检查，再由其 closed denial class 返回 `04`；门核原 K17J/K16R、`review-denied` 事实及 producer、failed、空 sealed stream、零 p5/entry、closing 释放、零 hold 和不重发。

合成复核者只新增“结构与值均合法后 operand 2/3 判否决”的 closed class；其它合法类仍肯定。Pinned bridge `check` 通过；`lint` 退出 0，仅报告冻结 `main.blood:23` 原有的 `Permit` copy advice，未改冻结源。未 build/link/Wasm/PG。Python AST/import、七例参数、冻结前序 pins、render `624b624baf59a1e214a5227eefb7ba4bc732e72fbbb6b7214db2679f3cc54c7e` 和独立肯定/否决类向量 `3fc00eacd2ab32151e8dc6d0ab50848758d6055b2f0861e2e819dbfab404ce02` 已核；这些都不是运行证据。

独立只读静态复核未发现阻断项，并逐项核过候选 54 B、K17C/K17E/K17J/K17N、K17V、p2–p5/denial 预算与最终 stream。其未闭的两项由主代理按原文补核：`k17_answer_material` 的 SQL 返回是 `32+54+16+32+192+4+375=705`，`input_pin[55:71]` 对应 1-based `FROM 56 FOR 16`；`k17_tools_context` 是 `5+16+8+8+4+2×78=197`，与 C 的 `+41/+119` 两段 78 B 一致。复核快照之后仅改了两个断言标签，未改执行逻辑。

七条保留 PG trace 的专项峰值改按 **3 GiB + 10 GiB reserve** 预检，当前实读 **10971 MiB < 13312 MiB**，拒绝启动。本轮为静态 Blood check 创建并保留四个私有 scratch workspace：`/private/tmp/k17-review-check.7RaJty7H`、`/private/tmp/k17-review-check.98M27Ai8`、`/private/tmp/k17-review-check.BC8EKrYY`、`/private/tmp/k17-review-check-20270102`；未删除、移动或归档，合计约 215 MiB，处置待用户确认。Git worktree、构建制品、可退役旧证据：无；未暂存，不进入 K1.8。

## I · 最终双轮门源码与 25 案矩阵（未运行）

新增 [最终门源码](../../v30/tests/k1/test_review_private.py)，不实现第二产品路径：它只固定构建一次现有 candidate generation，再把 [七例专项门](../../v30/tests/k1/test_review_batch.py) 在两轮各用全新私有 root/PGDATA/socket/private store 运行。25 案矩阵逐轮要求强制肯定、p4 Direct、可选肯定、Direct no-choice、真实否决、answer/review unknown、错 offer/policy/binding/try、错 candidate/effect/attempt/model、策略伪状态、deadline、closing、未结清 effect、并发同 key、两条 replay/rollback、两条 artifact scope、两条零外部工作，以及批准前和全部持久 bytea 面的零草稿；两轮还比较 check 集与 source pins。snapshot/export 明示 absent，独立 V、provider/network、owner lifecycle、K1.8/K2 保持 `not_run`。

专项门补同 key 双连接 p4 Claim：先由 admin 持 session 行锁并用 barrier 同时起两连接，必须从 `pg_stat_activity` 观察到两个 evaluator lock waiter，再释放锁并核 accepted/replay 同 frame；错 review attempt（`INVALID_REQUEST`）、错 effect（live payload 为空）、临时错 model pin 后恢复、未结清前序 effect 阻止 p5 后恢复，以及对 run/fact、outcome、effect、command、entry、candidate、offer、decision、evaluation、receipt、pin、input 的 draft-byte 扫描。`--matrix-only` 已实际运行：25 个唯一 case id、七例 answer case、absent/not_run 清单和源码摘要可读；Python 编译通过。独立静态复核指出四项后已修：两门都捕获 `GateError`/`KeyError` 并输出机器可读 fail；真实双轮路径也执行 matrix 最小/唯一/非空校验；并发必须观察两个 lock waiter；多 case 矩阵改为逐 case 要求全部标签。同一独立复核的聚焦复查确认四项全部关闭且无新阻断；随后补 `BrokenBarrierError` 机器失败输出、并发结果初值并移除未用参数。未 build/link/PG。最终门按一次构建加十四条 PG trace 估 **6 GiB + 10 GiB reserve**，预检样本 **6525 MiB < 16384 MiB**，拒绝启动；未新增 scratch、Git 树或构建制品，未暂存，不进入 K1.8。

## I · 受控归档、容量恢复与最终双轮门实跑

用户当次明确授权尝试归档 `prompt-exports/v30-k0` 暂不需要文件、留下线索、远端验证后删除本地并支持按需恢复。首次离线 `plan` 因同卷不足 10 GiB 储备被拒；既有 K0 清理计划与失败归档回执表明相关 cargo/Blood 目录是纯构建缓存，受控外存又因敏感标记或受限路径被拒。按留存手册，仅清理 `v30-k0` 内无 Markdown、无符号链接、无打开文件、仓库外无精确路径消费者的纯缓存：先 14 个目录 12,888,167,754 bytes，再 64 个早期卡 Blood cache 目录 5,561,562,317 bytes；两次均留私有 `manifest.json/README.md/deleted.json`，未动日志、证明、源码、工具链、固定输入、PG、Markdown 或 `/private/tmp` 原 cargo target。

随后将 K0.7 Direct Rust 冷证据 `97,136,189 bytes/203 entries` 归档为 `pg-604cf4c646ef382143aa437c3147428f9884a506d2c844b6e4b37786b688be62`：真实上传、远端重新下载与逐项 roundtrip 验证、独立新目录恢复、`retire-check`、恢复报告读回均通过；本地非 Markdown payload 与临时恢复副本已删除，原空目录和私有回执保留。清理后实读 **18862 MiB**，最终门 **6 GiB + 10 GiB reserve** 预检通过。

最终门首次实跑暴露两处真实缺陷并已修复：专项门在恢复被篡改事实后未刷新快照，导致 `CROSS_POINT_KEY_WROTE` 误报；`k17_candidate_receipt` 的 PL/pgSQL 参数 `descriptor` 与 `candidate_private.descriptor` 同名，运行时 SQLSTATE `42702`。修复后一次固定构建、两轮各七个全新私有 PG case、25 案逐 case 矩阵全部通过；两轮 check/source/ACL 一致，最终状态 `pass`。保留证据关键文件摘要 `c03084c3c23b6380326a80691e85a9aab7f9ef557bf0a80c1ba0f6cc3a7000bb`。独立原生只读 V 已从十四条保留 case artifact 重建两轮，核 25 案、source/artifact pins、真实 compiled Blood/PG 与完整 draft-byte 扫描，返回 PASS；其两点非阻断观察是 aggregate final JSON 未单独留档（可由逐 case artifact 重建）以及 README 旧时态文字，已将旧文字改成历史/当前一致。snapshot/export、provider/network、owner lifecycle、K1.8/K2 仍为 `not_run`。未暂存、提交、推送或进入 K1.8。
