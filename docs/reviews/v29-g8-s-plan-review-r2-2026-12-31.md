# V29 G8-S 计划第二次评审

- 评审对象：`docs/plans/v29-g8-s-implementation-plan-2026-12-31.md`（684 行，工作树未提交）
- 基线：HEAD `9aaa0acb`（`git rev-parse HEAD` 实测）；工作树 7 个 `M`（含 `AGENTS.md`）+ 27 个 `??`
- 对照：第一次评审 `docs/reviews/v29-g8-s-plan-review-2026-12-31.md`；G8-F 计划 `docs/plans/v29-g8-f-implementation-plan-2026-12-31.md` §0/§1/§3/§5.4/§6/§7
- 方式：**只读**。实际读计划全文、第一次评审全文、G8-F 相关章节，以及 `v29/migrations.py`、三个 SQL、相关测试与 `ScratchCluster`；未跑任何 gate、未跑真实 provider、未改计划/代码、未 commit。本文件是唯一写入。

verdict: accept_with_fixes

一句话结论：**B1/M1/M2 已实质闭合，修订方向正确**；但 **B2 只算部分闭合**——"当前→目标"与大部分站点已补齐，仍漏掉 `max(...) == 31`、`DELETE ... WHERE version = 32`、`_replace(version=32)` 等若干整类站点（至少 `test_stream_model_append.py:124`、`test_g7_registry.py:1054`、`test_contracts.py:1508-1516`），而计划自己规定的 grep 恰好抓不到它们；新 step 登记还缺 profile/registry 镜像清单。另发现 `G8S-RR-004` 编号越界（与保留编号 RR-003/004 撞号）和 G8-F 仍按 probe 32/旧 DAG 写死两处跨计划矛盾。这些是机械可修的清单问题，不需推翻波次设计，但必须在 W3/W4 登记新 step 前修掉，否则 S7d 的 required gate 必红。

## 第一次 blocker/major 闭合情况（逐条：已闭合/未闭合/部分，证据）

### B1 `test_stream_restore.py` 无写集归属 —— **已闭合**（残留 1 个 minor）

- §0 表 W4 行（`:27`）的独占写集已含 `v29/tests/test_stream_restore.py`。
- §4.4.1 只交 fixture（`:441`）；`:450` 改为"由 **S7b 的** `test_stream_restore.py` 引用；本片只交 fixture 自检"，不再出现"W4 的文件但无归属"。
- §4.4.2 写集（`:456`）明确 S7b 新建该文件并"承载 `G8S-RR-003/004` 与 cold-copy/quarantine 向量"；向量表（`:465`）把 cold-copy 对账指到该文件；gate argv（`:474`）与 §4.4.4（`:523`）一致引用。
- 实测该文件不存在（`ls v29/tests/test_stream_restore.py` → No such file），符合"待新建"；不存在 gate 引用一个无人创建的文件的旧问题。
- 残留 minor：§4.4.2 没有按第一次评审建议补"正例/负例"两条（现状只有向量表 + 4 条负例，负例未含"截断 R2"）；cold-copy 与截断字节只写在 §4.4.1 与向量表。§8 交接表（`:623`）与 G8-F S-2（`:62`）都只写"§4.4.1 的 fixture + matrix 的 RR 段"，未点名测试承载文件。载体已存在，交接清单未列全。

### B2 §5.2 probe 翻转清单 —— **部分闭合（仍阻断）**

已修：

- `:548` 表头改为"当前（31→32）/ 目标（32→33）"；`:546` 明写"所有真 probe 数字 +1；**不得** `sed -i 's/32/33/g'`"。B2 的"当前/目标混淆"已消除。
- 补上了第一次评审点名的缺失项：`test_harness_attempt.py:695-696`（`:560`）、`test_harness_lifecycle.py:1019`（`:561`）、`test_harness_r2_prereq.py:118`（`:562`）、`test_episode_snapshot.py:267`（`:564`）、`test_g2_successor_ready.py:358` label（`:566`，目标 `unknown_probe_33`）、`v29/migrations.py` 的 5 处 accept 打印 `probe=32`（`:550`，12883/13020/13077/13133/13191）、`test_g7_registry.py:1217`（`:557`）；另补 `test_stream_registry:565`、`test_g5_executor_registry:372`、`test_episode_registry:357`、`test_cleanup_debt_registry:417`、`test_harness_registry:1098`、`test_g7_registry:1041` 的 `0032_unknown` 插入点。
- 实测该 grep（`"0032_unknown\|MIGRATION_CATALOG) + 1\|== 32\|probe=32"`）的命中站点与 §5.2 表逐条吻合（对照见"证据"）；"绝对不要动"清单（`:569`）与实际无关的 32 值一致。但请注意下条：这条 grep 本身覆盖不到 `== 31`。

未闭合（会红 gate）：

1. **漏 `max(...) == 31` 这一整类**。`v29/tests/test_stream_model_append.py:124` 是 `check(max(migrations.MIGRATION_CATALOG) == 31, "catalog max is 31")`；登记 step 32 后该断言必失败。§5.2 只在 `:554` 列了 `125-126`，没有 124。同类断言在 `test_stream_terminal.py:121` 被正确列入（`:553` 目标 `max==32`），说明作者知道这一类，只是漏了一处。
2. **漏掉 `0032_unknown` 插入的伴随站点（功能性）**。`test_g7_registry.py:1041` 插入了 32，但同一测试 `:1054` 的 `DELETE ... WHERE version = 32` 未列入 §5.2；若只把 1041 改成 33，探针行会残留在 ledger，后续 `_apply_registered_steps` 会再次以 `unknown_higher_version` 拒绝，测试在"步骤 8"处失败。
3. **漏掉 `test_contracts.py` 的 unknown-version fixture**。`:1508-1516` 用 `step7._replace(version=32)` 构造"registrar 里出现未知版本 32"，期望错误串 `unknown version 32`；登记 32 后该版本在 catalog 里已知，错误会变成名字/域不匹配，`expect_config_rejection` 失败。应改为 33。
4. **计划自己规定的 grep 抓不到以上漏项**。`:571` 要求单写人先 `grep -rn "0032_unknown\|MIGRATION_CATALOG) + 1\|== 32"` 全量列出——它匹配不到 `== 31`、`DELETE ... WHERE version = 32`、`_replace(version=32)`、`32 not in ...`。按这条命令自查会"看起来完整"，正是 B2 的复发路径。应同时扫 `== 31` / `version = 32` / `version=32` / `catalog max` / `not in`（以及下节 N1 的 profile/registry 断言）。
5. **目标列对 `not in` 站点不精确**。`test_harness_lifecycle.py:1019` 与 `test_episode_snapshot.py:267` 实际只有 `max(...)+1 not in MIGRATION_CATALOG`，没有 `== 32` 等式；表中目标写 `+1==33` 会让单写人去找不存在的断言。这两处真正会过期的只是消息串"unknown probe 32"（可选更新），登记 step 32 后断言本身自动为真。
6. **第二次翻转没有写**。§5.1 `:538` 允许 W2a 的 wake 走 SQL（先占 32）且 W3 的 final-only 顺延为 33；此时 probe 会经历 32→33→34 两次翻转（`0032_unknown`→`0033_unknown`→`0034_unknown`），§5.2 只给了"登记第一个新 step 后"的一次。若 W1 裁决 wake 走 SQL，单写人需要把整套清单再做一次，计划没有写这条规则。

### M1 cold-copy restore 缺可执行细节 —— **已闭合**（2 个 minor）

- §4.4.1 新增"事实确认（开工前，先做再写）"（`:445-449`）：`pg_ctl -m fast stop` → `cp -a data_dir` → 同端口/socket `pg_ctl start`，并逐条列 4 个确认项（entry/marker 可读、截断 R2 走 quarantine、旧连接不复活、原 cursor 重连）。
- 明确 fixture API：`stop()/copy_datadir()/start()/reconnect()`，使用 `ScratchCluster.install_dir`、`data_dir`、`port`，且"不改 `ScratchCluster.create` 语义"（`:449`），并保留 `not_run: pitr_unavailable` 降级口径（`:452`）。
- "ScratchCluster 无 restore 原语"仍在 §1.8 Q4（`:152`）：只有 `create/connect/close/destroy`，无 basebackup/PITR/archive；实测类定义 `v29/migrations.py:2630-2644` 只有字段 + `create`（`:2651`）/`connect`（`:2739`）/`close`（`:2768`）/`destroy`（`:2795`），无 stop/start。M1 的核心（先做 probe、写死 API）已落实。
- minor 1：§4.4.1 的字段清单只写 `install_dir/data_dir/port`，但 dataclass 还有 `socket_dir`、`database`（`:2633`/`:2636`）；`connect()` 用 `socket_dir` 做 host 并校验名字（`:2746-2754`），`create` 的启动命令用 `-k socket_dir -p port`（`:2696-2697`）。fixture 若只按这三个字段重启，socket 目录不对会导致 `connect()` 失败。建议补 `socket_dir`、`database`。
- minor 2：现有 `ScratchCluster.close()` 用 `-m immediate`（`:2779`），而 §4.4.1 probe 写的是 `-m fast`；fixture 若要"干净停"必须自己调 `pg_ctl`（并绕过 `_closed` 标志），或明确改成"crash-consistent copy"。这一点应写死，避免实现者边写边猜。

### M2 DAG 假依赖 —— **已闭合（正文层面）**；图形渲染与 G8-F 未同步见"新发现"

- 正文 `:202` 明写"W2b 不阻塞 W3（S6-final-only 只依赖 W2a 的 subscriptions.py）；W2b 的 restore 原语与 S7b 一起在 W4 使用"；`:204` 并行规则再次写"W3 必须等 W2a……但**不**等 W2b；W4 必须等 W2a + W2b + W3"。与第一次评审要求一致。
- ASCII 图的语义也已改为 W2b 与 W3 都汇入 W4（两个 `▼` 都落在 W4 行上方），不再有 W2b→W3 的箭头。
- minor：图形**列对齐错位**。实测第 195 行 W3 分支 `┐` 在第 75 列；第 196 行 W2b 分支 `┐` 也在第 75 列、W3 的 `│` 却在第 82 列；第 197 行两个 `▼` 在第 78/85 列；第 199 行 W5 的 `└` 在第 78 列。两条竖线都断在错位 3 列处，读者仍可能误读。建议重画（不影响正文结论）。
- 跨计划不一致（G8-F 仍写旧依赖）见 N3。

## 新发现

### N1（major）新 step 登记的 profile/registry 镜像仍未列入清单，required gate 必红

- §5.1 `:539` 要求每个新 step 同时改"profile 集合（`:254-334`）+ accepted profile 分派"，但没有写**新 step 进哪个 profile**（g8s-next 还是 g8-local-agent），也没列测试侧的镜像断言。
- **无论进哪个 profile，`test_contracts.py:1657-1658` 都会失败**：`current = migrations._load_step_registry()` 断言 `tuple(sorted(current.steps)) == G7_REQUIRED_VERSIONS ∪ {29,30,31}`；按 §5.1 新 step 必须进域 registrar，`current.steps` 会多出 32。该文件在 S7d 的 required argv 里。
- **若进 g8s-next**：`test_stream_model_append.py:73` `EXPECTED_PROFILE = G5H ∪ {29,30}`，`:129` 断言 `G8S_NEXT_REQUIRED_VERSIONS == EXPECTED_PROFILE`，`:164` registry steps == `EXPECTED_PROFILE`，`:989` applied == `list(EXPECTED_PROFILE)`；`test_stream_terminal.py:70/126/164/896` 同形；另 `test_stream_model_append.py:139`、`test_stream_terminal.py:136` 断言 `G8S_NEXT − G5H == {29,30}`。以上全部失败。
- **若进 g8-local-agent**：`test_g8_joint.py:136` 断言 `REQUIRED_VERSIONS[-3:] == (29,30,31)`、`:138` 断言 `32 not in fx.REQUIRED_VERSIONS`（消息就是"the unknown probe 32 is not part of the profile"）；`live.world.applied[-3:]`（`:308`）同形。全部失败。
- 反过来，`test_native_service_registry.py:618`、`test_g8_joint.py:134` 用常量比较，会自动跟随，不需改；这说明镜像清单必须逐条判定，不能"看到 32 就改"。
- 建议在 §5.1 增加第 7 条"profile 归属与测试镜像"，至少列：`test_contracts.py:1657-1658`、两个 `EXPECTED_PROFILE`（取决于归属）、`test_g8_joint.py:136/138/308`（若进 g8-local-agent）。

### N2（major）`G8S-RR-004` 是越界编号，且与保留编号 RR-003/004 撞号

- Deep Plan §9.5（`v29-g8-durable-run-streams-deep-plan-2026-12-26.md:917-919`）只定义 `G8S-RR-001`（同世代 crash 重读）、`G8S-RR-002`（PG 旧恢复点）、`G8S-RR-003`（evidence/CAS 缺字节），**没有 RR-004**。
- §4.4.2 的表头写"**必须覆盖（Deep Plan §9 向量）**"（`:458`），表内却列 `G8S-RR-001..004`，第 4 条是"cold-copy restore 对账"（`:465`）。这既把越界 ID 记到 §9 名下，也与 RR-002"PG 旧恢复点"语义重复。
- 更麻烦的是撞号：`v29-retention-restore.md:67-73` 的 `RR-003` 是"JSONL 高水位断档"、`RR-004` 是"CAS 缺外部响应字节"。§4.4.1 的 F2′-2（`:241`）和 §4.4.1 目标（`:437`）用的正是这套保留编号；§4.4.2 写集（`:456`）却写"承载 `G8S-RR-003/004` 与 cold-copy/quarantine 向量"——同一个 `-003/004` 在两节里指两套不同东西。
- G8-F 已经按错误含义接线：`F2-RES-007`（G8-F `:481`）是"截断 CAS / 截断 JSONL"，却写"消费 S-1 的 `G8S-RR-003/004`"；按 G8-S 当前定义，`G8S-RR-004` 是 cold-copy restore，与该行场景不符。
- 最小修法二选一：(a) 把 cold-copy 折进 `G8S-RR-002`（PG 旧恢复点），保持 §9 的三条；(b) 明确声明 `G8S-RR-004` 是本计划新增扩展（§8/§9 写明"§9 之外新增"），并把 G8-F `:481` 改为引用正确 ID。无论哪种，§4.4.1 的 `RR-003/004` 都应标注"`v29-retention-restore.md` 编号"以消歧。

### N3（major，跨计划）G8-F 仍按 probe 32 与旧 DAG 写死，G8-S 修订后不再自洽

- **顺序**：G8-F §3.1（`:205`）写 `W1 → {W2a, W2b} → W3 → W4 → W5`，§7.1（`:640`）写 `W2a/W2b → W3`；这与 G8-S 修订后的 `:202/:204`（W3 只等 W2a、W2b 只喂 W4）直接相反。按 G8-F 的图排期会把 S6-final-only 无谓地卡在 restore 后面。
- **probe**：G8-F `:42` 记 `probe=32`，`:97` 写"不改 probe（32 保持不变）"，`:184` 把 probe `32` 列进"不改冻结"，`:616` 的 F3 证据代数甚至规定"probe 恒为 `32`（F 不新增 migration）"。G8-S §5.2 的目标是登记 step 32 后 `probe=33`；F3 若照 `:616` 执行，会在正确的运行上误判。
- **交接物**：G8-F S-2（`:62`）与 §7.2（`:656`）只列 `stream_restore_fixture.py` + matrix，未列 B1 新增的 `test_stream_restore.py`；`F2-RES-007` 又受 N2 影响。
- 判断：**依赖关系与硬输入仍自洽**（F0 只读准备可并行、W5 未完成则 F1/F2/F3 `not_run` 的规则未变），但 G8-F 需要在 F0 前做三处一行级修订（DAG、probe、S-2/向量编号），否则 F0 记录的"probe 期望"与 G8-S W5 产物对不上。建议 G8-S §8 加一句"§5.2 的 probe 翻转会改变 F0/F3 的 probe 期望，G8-F 必须同步"。

### N4（minor）冻结清单在三处漏掉 step 31

- §1.4 的"冻结面（不可改，本计划的硬墙）"表（`:82-88`）含 step 31（`:88`，pin `505ec736… / 79536`，guard 分派 `:2445`）；但 §2.2 非目标第 3 条（`:180`）、§5.1 第 5 条（`:541`）、§7 停止条件第 7 条（`:605`）列冻结 step 时都只写 `17/22/29/30` + `14/18/19/20/21/23/25/26/27/28`，没有 31。G8-F `:184` 反而把 31 列入"不改"。
- 实测 `_apply_one_step` 对 31 也有 pin/guard 分派（`:2439`/`:2445`），改字节会 `digest_mismatch`；31 实际上就是冻结的。三处清单应补 31，否则与 §1.4 自相矛盾。

### N5（minor）S7a 没有自己的 gate argv，fixture 字段清单不完整

- §4.4.1 `:450` 写"gate argv：由 S7b 的 `test_stream_restore.py` 引用；本片只交 fixture 自检"——但没有任何可执行命令，W2b 的"自检"无法落证据，`restore_elapsed_ms` 等证据字段实际要到 W4 才产生。建议给 fixture 一个 `--self-check` 入口（或明确"W2b 的证据由 W4 的 gate 产出"）。
- 字段清单漏 `socket_dir`/`database`（见 M1 minor 1）。

### N6（minor）W3→W2a 的依赖理由与 §4.3"已存在"表述打架

- §3 `:204` 说"W3 必须等 W2a 的 `subscriptions.py` 稳定（S6 的失败冻结与可观测性依赖它）"；§4.3 的依赖行（`:397`）却写"S4-full 的失败冻结语义（**已存在**）"。
- 若冻结语义确实已存在（`sink.freeze`/`ChunkLatch` 当前就有），W3 等 W2a 的理由需要说得更具体（是哪个新 surface 被 S6 的测试消费），否则这条边只是排期约束而非依赖。不影响 M2 的结论（W3 不等 W2b），但两处措辞应对齐。

### N7（minor）若干行号/注释的精度问题

- §1.4 `:88` 写 `:8824-8827`（含 `G8S_NATIVE_SERVICE_TRIGGER`），但常量实际是 `:8824` version、`:8825` name、`:8826` sha、`:8827` bytes、`:8828` trigger；括注越出范围。pin 本身（sha/bytes）在范围内，不影响事实。
- §1.3 `:72` 的"同断言另见"列表仍停在旧集合，未列 §5.2 新增的 `test_harness_attempt`/`test_harness_lifecycle`/`test_harness_r2_prereq`/`test_episode_snapshot`/`test_g2_successor_ready`/`fv2_final_migration_revalidation_harness`；虽非权威清单，读者可能误当全集。
- `v29/migrations.py:11283` 注释"Versions 10-31 are real steps"在登记 step 32 后过期（非测试断言）。

## 逐节复核表

| 计划节 | 结论 | 证据/说明 |
|---|---|---|
| §0 总览与分母 | 准确 | W1–W5 与 §2.1/§4 对齐；W4 写集含 restore test（`:27`）；W3"1 个新 step"与 §5.1 一致。RR-004 见 N2。 |
| §1.1 基线 | 基本准确 | `git rev-parse HEAD`=`9aaa0acb`；7 个 `M`（含 `AGENTS.md`）+27 个 `??`。文中"`AGENTS.md` 与 7 个 docs `M`"多算 1，trivial。 |
| §1.2 实现面 | 抽查准确 | `stream_reader.py:69-74` 常量、`:76-100` 状态/债务集与计划一致；writer/sink 行号抽核一致；未逐文件复算行数。 |
| §1.3 迁移/编号 | 准确 | 实测 `max=31`/probe=32；registrar `:59-65/:101-107/:113-119`；catalog `:192/:239/:245/:251`；三 profile `:286/:290/:299/:303`；`_apply_one_step` `:2358-2362`、ledger `:2479`、post-commit `:2492`、拒绝 `:2189`、`BEGIN/COMMIT` `:726-727` 均对上。站点示例列表不全（N7）。 |
| §1.4 冻结 pin | 准确（1 处括注越界） | 17 `:6543-6548`（sha `:6548`）、29 `:8589-8596`+tokens、30 `:8685-8712`、31 `:8824-8827`（sha/bytes `:8826/:8827`，trigger `:8828`）。§2.2/§5.1/§7 漏 31（N4）。 |
| §1.5 SQL/ACL/锁序 | 准确 | v3：6 表 SELECT `:646-651`、无表 DML、`project_entry` grant `:644`、append advisory `:323` 先于 run 锁 `:325`、seal `:165-221` 无 advisory；v11：advisory `:197` 先于 `:199`、validator `:83-103`、grant `:346`；v12：函数 `:58-75`、trigger `:80-86`、注释 `:87`、**零 GRANT**。 |
| §1.6 已跑 gate | 与台账一致 | 台账 §2：contracts 400、read_http 300、cursor 382、registry 197、append 789、model_append 318、terminal 272、payload 127、provider 57；role_audit 4565、joint 209。provider 测试自身仍打印 `[passed] … live=true` + 单独 `not_run` 行（`test_stream_provider.py:397-398`），计划 §4.3 已要求不得把 57 cases 计 PASS。 |
| §1.7/§1.8 | 准确 | 四个 S7 测试与 `v29-g8s-*` 文书均不存在；`p95|percentile` 全树零命中；Q4 明写 `ScratchCluster` 无 restore 原语（`:152`）。 |
| §2 范围 | 准确 | 非目标与路线图 §5、先例审查 §9 一致；冻结清单漏 31（N4）。 |
| §3 波次/DAG | 正文一致，图形错位 | `:202/:204` 与 M2 要求一致；ASCII 列错位 3 列、W3 竖线断在 75/82（见 M2）。G8-F 未同步（N3）。 |
| §4.1 S0 | 准确 | 两类 addendum + 主设计/路线图/D.5 漂移句；六项裁决；明确不接受 `not_run`。 |
| §4.2 S4-full | 准确 | 5 子项、正负例、argv、证据字段完整；wake 未决时 4a/4b/4c/4e 必须实跑。 |
| §4.3 S6-final-only | 基本准确 | 写集、同事务、正负例、argv 齐全；依赖行"已存在"与 §3 冲突（N6）。 |
| §4.4.1 S7a | 闭合 M1；2 minor | 事实确认 1–4、fixture API、正负例齐全；无自检 argv、字段清单不全（N5）；"无 restore 原语"只在 §1.8 Q4。 |
| §4.4.2 S7b | B1 闭合；N2 | restore test 归属/向量/gate 到位；`G8S-RR-001..004` 越界（N2）；无正例、负例未含截断字节（B1 残留）。 |
| §4.4.3 S7c | 准确 | 预算与 Deep Plan §10（`:931-938`）一致；`percentile(values, p)` 纯函数+自测已写死（`:486`）。 |
| §4.4.4 S7d | 准确 | 18 条 argv 与各片并集一致、含 restore；两轮同候选、含冻结 diff 与交接包。 |
| §5.1 规则 | 基本准确 | 32 起、不预占、单写人、additive-only、保留洞 6 均正确；缺 profile 归属与 registry/profile 镜像（N1）、二次翻转（B2-6）。 |
| §5.2 probe 清单 | 部分（B2） | 当前/目标已分列、站点大体补齐；漏 `max==31`、`test_g7_registry.py:1054` 的 DELETE、`test_contracts.py:1508-1516` 的 unknown-version fixture、`not in` 精度、二次翻转（B2 1–6）。 |
| §6 证据代数 | 准确 | 候选/入口/迁移/observer/ payload/cursor/seal/慢消费/断线/restore/性能字段与判定齐备；`not_run` 不计 PASS 在 §4.3/§4.4.2/§4.4.3/§9 一致。 |
| §7 停止条件 | 准确 | 14 条覆盖 §3–§4 的 STOP；第 7 条漏 31（N4）。 |
| §8 交接 | 基本成立 | 硬输入与 G8-F §1.1 S-1…S-7 对应；restore 行未点名 `test_stream_restore.py`，RR 编号需先修（N2/N3）。 |
| §9 not_run | 准确 | 10 条均带 reason 与补证方向；PITR/wake/final-only/perf 条件明确。 |
| §10–§12 | 准确 | 提交纪律与"本阶段只交文件"一致；参考坐标抽核无误。 |

## G8-F 交接判断

**"G8-S 先、G8-F 后"仍然成立，F0 的只读准备可并行也不冲突。** G8-F §7.3（`:664-673`）的延迟处置与 G8-S §8/§9 的 `not_run` 规则自洽；S-1…S-7 与 G8-S §8 的七行硬输入一一对应。

但这次修订把三件事变得更具体，G8-F 还停在旧假设，**F0 前必须同步**：

1. **顺序**：G8-F `:205`/`:640` 仍是 `{W2a,W2b} → W3`；应改为 `W2a → W3`、`W2b → W4`，否则与 G8-S `:202/:204` 相反，也会误导排期。
2. **probe**：G8-S §5.2 目标是 33；G8-F `:42/:97/:184/:616` 全按 32 写死，`:616` 的"probe 恒为 32"会让 F3 误拒正确的两轮 clean。
3. **交接物与编号**：G8-F S-2（`:62`）与 `:656` 只列 fixture，未列 B1 新增的 `test_stream_restore.py`；`F2-RES-007`（`:481`）引用的 `G8S-RR-003/004` 受 N2 影响，必须先统一编号。

结论：G8-S→G8-F 的**依赖关系、硬输入、延迟处置仍自洽**；不成立的是 G8-F 里三处旧数字/旧图。建议在 G8-S §8 交接表加一行"probe 翻转（§5.2）会改变 F0/F3 的 probe 期望"，把跨计划同步写成显式义务。

## 证据（命令/输出摘要）

```text
$ git rev-parse HEAD
9aaa0acb1bbe6062cd0a07a7381be77d7b6f08d0
$ git status --porcelain | awk '{print $1}' | sort | uniq -c
  27 ??
   7 M

$ ls v29/tests/test_stream_restore.py v29/tests/stream_restore_fixture.py
both: No such file or directory
$ ls v29/tests/test_stream_{backpressure,faults,performance}.py   # all absent

$ grep -rn "0032_unknown\|MIGRATION_CATALOG) + 1\|== 32\|probe=32" v29 --include=*.py
v29/migrations.py:11284/12828/12998/13055/13111/13169  INSERT (32,'0032_unknown',…)
v29/migrations.py:12883/13020/13077/13133/13191        probe=32
v29/tests/test_contracts.py:1565-1570                  unknown_version==32 / rows=[(32,…)]
v29/tests/test_stream_terminal.py:121-123              max==31 / +1 not in / +1==32
v29/tests/test_stream_model_append.py:125-126          +1 not in / +1==32
v29/tests/test_stream_registry.py:96-97,565
v29/tests/test_g5_registry.py:106-107
v29/tests/test_g5_executor_registry.py:142-143,372
v29/tests/test_g7_registry.py:119-120,1041,1217
v29/tests/test_harness_registry.py:84-85,1098
v29/tests/test_harness_binding.py:118
v29/tests/test_harness_attempt.py:695-696
v29/tests/test_harness_lifecycle.py:1019
v29/tests/test_harness_r2_prereq.py:118
v29/tests/test_episode_registry.py:92-93,357
v29/tests/test_episode_snapshot.py:267
v29/tests/test_cleanup_debt_registry.py:82-83,417
v29/tests/test_g2_successor_ready.py:358               label unknown_probe_30
v29/tests/fv2_final_migration_revalidation_harness.py:184
# 无关：test_cordis_inverse:576/585/952、test_harness_protocol:1694、
#      test_m2_port_boundary:321、test_stream_cursor:1227、
#      test_g2_successor_binding:259/284/436、a2_m8c_successor_matrix:237、
#      migrations.py:1514

$ grep -rn "catalog max\|MIGRATION_CATALOG) ==" v29 --include=*.py
v29/tests/test_stream_model_append.py:124: check(max(...) == 31, "catalog max is 31")   ← §5.2 未列
v29/tests/test_stream_terminal.py:121:     check(max(...) == 31, "catalog max is 31")   ← §5.2 已列

$ grep -rn "version = 32\|version=32" v29 --include=*.py
test_contracts.py:1511/1516   step7._replace(version=32)，期望 "unknown version 32"   ← §5.2 未列
test_g7_registry.py:1054      DELETE ... WHERE version = 32                          ← §5.2 未列
test_stream_terminal.py:201   guard 错误版本（任意非 30 值都拒绝，无需改）

$ grep -n "current.steps" v29/tests/test_contracts.py
1657-1658: 全 registry == G7_REQUIRED_VERSIONS ∪ {29,30,31}                           ← N1

$ grep -n "REQUIRED_VERSIONS\[-3:\]\|32 not in" v29/tests/test_g8_joint.py
136: REQUIRED_VERSIONS[-3:] == (29,30,31)     138: 32 not in fx.REQUIRED_VERSIONS    ← N1
308: live.world.applied[-3:] == (29,30,31)                                            ← N1

$ grep -rn "EXPECTED_PROFILE" v29/tests
test_stream_model_append.py:73/129/164/989
test_stream_terminal.py:70/126/164/896

$ grep -n "def \|data_dir\|install_dir\|port\|socket_dir"  # ScratchCluster
v29/migrations.py:2630-2644  fields root/data_dir/socket_dir/install_dir/port/database/...
v29/migrations.py:2651 create / :2739 connect / :2768 close / :2795 destroy (无 stop/start)
v29/migrations.py:2779 close 用 pg_ctl -m immediate
v29/migrations.py:2696-2697 create 用 -k socket_dir -p port

$ grep -n "GRANT\|REVOKE\|pg_advisory_xact_lock\|FOR UPDATE" \
    v29/cordis/schema_v3_streams.sql v29/cordis/schema_v11_model_text.sql \
    v29/cordis/schema_v12_terminal_seal.sql
v3: 644 GRANT EXECUTE project_entry TO v29_runtime; 646-651 六表 SELECT；无表 DML
v3: 323 advisory(24,1) 先于 325 run FOR UPDATE；seal 165-221 无 advisory
v11: 197 advisory 先于 199 FOR UPDATE；346 GRANT append_model_text TO v29_runtime
v12: 零 GRANT；函数 58-75；trigger 80-86；注释 87

$ grep -rn "p95\|percentile" v29 --include=*.py   # 零命中（§1.7 正确）
$ ls docs/reviews | grep -i g8s                    # 零命中（§0/§1.7 正确）

$ grep -n "G8S-RR" docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md
917-919: 仅 G8S-RR-001/002/003（无 004）
$ grep -n "RR-00[34]" docs/designs/v29-retention-restore.md
67-73: RR-003=JSONL 高水位断档；RR-004=CAS 缺外部响应字节
```

计划行号复核（抽核）：`§3` DAG 在 `:194-199`，列位置实测 `:195 ┐@75`、`:196 ┐@75/│@82`、`:197 ▼@78/▼@85`、`:199 └@78`；`§4.4.1` 在 `:435-452`；`§4.4.2` 在 `:454-478`；`§5.2` 在 `:544-571`；`§8` 在 `:616-630`。

## 未复核项

- 未跑任何 gate（`test_stream_*`、registry、contracts、role audit、`accept`），也未实跑 step 32 登记后的回归；`test_stream_model_append.py:124`、`test_contracts.py:1508-1516/1657-1658`、`test_g7_registry.py:1054` 等"登记后必红"的结论来自静态断言位置与 `check_static()`/`main()` 的执行路径（如 `test_stream_model_append.py:1025-1028`），不是实跑结果。
- 未做 cold-copy restore 试验（Q4），未验证 `pg_ctl -m fast stop → cp -a → start` 在 `ScratchCluster` 的 socket/port 复用下可用；M1 只核了 API/字段存在与 `connect` 的 host 校验。
- 未逐条复核 §4.2/§4.3 引用的全部行号（抽核了 sink/writer/subscriptions/reader 的主要坐标）。
- 未复核 G8-F 的 §1.4 gate 基线、§5.1–§5.3 向量细节；只读了 §0/§1/§3/§5.4/§5.5/§6/§7 与 F2b。
- 未核 Deep Plan §16 WP0–WP7 全文与共同合同 §1/§2 原文；只用了 §9/§10/§13 的引用点。
- 未验证 `test_stream_payload.py:613/621`、`test_stream_cursor.py:1606`、`test_g8_read_http.py:884` 在后续编辑后是否仍指向同一输出（当前版本已核）。
- 未跑真实 provider、未联网、未 commit；未检查工作树中与本次评审无关的 27 个未跟踪文件内容。

*(本次评审只读；未修改计划、代码或 SQL；未 commit/push。)*
