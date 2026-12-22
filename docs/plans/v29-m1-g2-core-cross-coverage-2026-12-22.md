# V29 M1 — G2-Core Scope & Cross-Coverage 实施计划

日期：2026-12-22。状态：**计划就绪，尚未实施、未运行验收**。

## 1. 目标、边界与退出条件

实现一个独立的 cross-coverage v1，把**同一次运行**生成的 G2 base pair 与 role audit、G3s slots live、G4 terminal barrier live 绑定到 22 行 scope，保存一份可重读、可重算的私有派生文档。区分三种结论：G2 migration acceptance 是既有八门 receipt；G2-Core 是 Cordis 自有命令、生命周期、恢复、接口和写边界；G2 integrated 还包括 G3/G4/G8 执行、债务、交付和恢复。三者不可互相替代。M1 完成不是 G2 或 G2-Core 关闭。

**冻结**：原 `v29-g2-receipt-v1`、`v29-g2-coverage-v1`、`accept --profile g2`、八门 registry/classifier、§3/§4/§4e.1 的 22 行及 digest `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487`；所有生产 SQL、runtime、native、migration/profile（包括保留洞 6）。只新增下列三个 tracked 文件，不挂接旧 accept、不引入 GC-08、不跑完整 G3 closeout、不建通用 gate 插件、第二套迁移或证据库、不增加授权层。证据分层优于扩展 base receipt：G2 的 `1,2,3,4,5,7` 与 slots/barrier 使用的 scratch chain 不同，不能合称一次迁移验收。

第一轮真实、有效、验证过的派生文档完成且保护性回归通过后即结束 M1；随后进入 M2 真实 Cordis ports，M3 用自主 dispose 检验持久推进。固定本轮 claims；新发现只有违背已承诺的边界才阻塞 M1，其他缺口不临时扩 scope。未来改变 required scope 另起版本；旧证据按原 scope digest 解释，永不覆盖。

## 2. 实施前定位与权威链

- 原矩阵 [§3/§4/§4e.1](../reviews/v29-g2-conformance-matrix.md) 决定 row ID、顺序和 base，§5 决定 port 背景；`v29/g2_evidence.py:89–100,398–494,522–590,1185–1419` 是八门集合、解析、派生和校验权威。八门按 `kernel/install/pin/inverse/events/debt/concurrency/operator` 排列，分别 96/188/82/405/1162/136/493/23，共 2585。原 coverage 为 2 pass / 2 partial / 11 not_run / 7 not_applicable，verdict `incomplete`。
- `v29/migrations.py:6156–6203,6333–6443,6654–6769`：静态 artifact/registry 身份，scratch 独立采集 function/ACL inventory，验证 cleanup、执行八门、构造并持久化 pair，最后才输出 `g2_accept=pass` 和 `g2_evidence=pass`。后验验证不能把 receipt 中的 live inventory 说成第二次独立观察。`v29/tests/test_g2_accept.py:103–204` 给出缺 PG 不落盘和二次校验先例；`v29/tests/test_g2_evidence.py:427–449,785–849,917–1008` 给出重封 digest 后仍拒绝语义伪造的测试模式。
- `v29/exec/accept.py:336–385,608–653` 仅作 GC-09 源绑定与 fail-closed 的先例；`v29/g3_evidence.py:97–130` 仅作独占写、fsync、重读先例，其 chmod/路径处理不直接照搬。历史 G3 closeout 对 `47deacf`、`298279b` 的证据仍只归对应冻结字节，Oracle 工作基线 `ea941e7` 不等于第三次 closeout。
- `COMMAND-API` 不恢复被撤回的 28-method 合同。`v29/cordis/schema_v2.sql:176,261,297–313` 的实际入口是 `advance` 与 `command_install` / `command_reconcile` / `command_dispose`；reconcile 的 `on/off/retry/ensure` 与保留的 continuation `advance` 区分，不把 `advance` action 当外部可任意调用的方法。scope/fiber/episode/contribution 是领域对象与转换效果；`v29/cordis/ports.py:659–687` 是四个接入 Protocol，不是四套 writer。核对 `valid_body`/`role_allowed` 与 [advance port 设计](../designs/v29-g2-advance-port.md)；只绑定实跑路径，不从 action 枚举推定可达性。

## 3. 22 行 scope 登记（manifest 的实施清单）

以下 ID 均带 `G2-` 前缀，顺序应以既有 parser 的 canonical rows 为准。`C/I/N` 为 `core/integration/non_claim`，`R/O/D/N` 为 `required/re_owned/deferred/non_claim`。`B:<name>` 是当次已验证 receipt 中的 G2 gate；`B:pair` 是当次 pair；`A/S/T` 分别为当次 role audit / slots live / barrier live，均只授予表内相应 claim。`—` 没有允许绑定；即使有历史/源证据也不能入本轮引用。每个分号分开的独立覆盖段落拆成稳定 `claim_id`；剩余栏的每项拆成独立 residual ID 并和相关 claim 相连，不能用一个笼统的「更多测试」替代。`source_ref` 至少指向对应原矩阵行，扩展行另指复审或 Oracle brief 对应条目；具体 lane 证据源见 §5。

| row_id（省略 `G2-`） | Scope / requirement / owner | Claims 与允许 evidence | Remaining；base → 预期 assessed |
|---|---|---|---|
| NC-01 | N/N/G2 evidence | Stage 0 不是 G2 gate pass、receipt 或向量执行；— | 无执行条件；NA → NA |
| NC-02 | N/N/G2 migration | Stage-0 空 step 7 仅历史，不是生命周期证明；— | 同上；NA → NA |
| NC-03 | N/N/G2 Cordis | B4 只证明 ownerless root install 与 replay；— | 同上；NA → NA |
| NC-04 | N/N/G2 Cordis | B4 不覆盖其余 install/lifecycle/pin/inverse/events/concurrency/scanner/protocol/receipt；— | 同上；NA → NA |
| NC-05 | N/N/G2 写边界 | `advance` 写成功不是直接写入排除证明；— | 同上；NA → NA |
| NC-06 | N/N/G2 evidence | domain command receipt 不等于 migration receipt；— | 同上；NA → NA |
| NC-07 | N/N/G2 foundation | Stage-0 或切片通过不关闭开放 foundation findings；— | 同上；NA → NA |
| COMMAND-API | C/R/G2 Cordis command | 中性 ownerless root install、replay 与 bounded kernel（B:install、B:kernel，各绑自己的 lane）；owned install、activation、reconcile/on/off、closing/drain、contribution/pin、scope 拒绝（S） | 三 kind 的角色×动作×状态可达矩阵；root/reuse/child 与领域对象效果、负例零写/幂等的完整生命周期证据。fresh chat_tool 不在 neutral core；partial → partial |
| PIN-COEFFECT | C/R/G2 Cordis pin | freeze/withdraw/teardown 及五类 forgery 零写（B:pin）；独立 pin、provider epoch/contract digest/frozen descriptor、replacement 保留旧 pin 至 release、`seq DESC` inverse（S） | 明确 coeffect closed edge set；补 path/capability/budget 随 pin 冻结向量；只证明完整能力的子集，不证明原 criterion 的残余；not_run → partial |
| INVERSE-TEARDOWN | C/R/G2 Cordis inverse | 原 §4 内部 inverse、compensation/teardown 排序，严格 `seq DESC`、32+1、exact-once replay、pin/child barrier（B:inverse） | 原 scoped claim 无残余；external inverse 在独立 park；pass → pass |
| EVENT-MODES | C/R/G2 Cordis events | emit/parallel/serial/bail/waterfall、snapshot freeze/isolation、replay、terminal 变体、budget 零写、allocator/commit ordering（B:events）；barrier 不产生 event-dispatch children（T，仅负边界） | child crash → recovery scanner → explicit `unknown`，不能把 lease 到期当作未发送或重派许可；已有 lane 不证明原残余；not_run → partial |
| LIFECYCLE-DEBT | C/R/G2 本地 producer/consumer | `run_start`/model unknown、dispatch/execution/inverse 投影、dispose 阻塞、operator resolution（B:kernel/B:debt）；replacement/withdraw/drain/inverse（S）；blocking/accepted_unknown 仍挡 ready、resolved 后放行（T，消费侧） | 本地自产 debt 的生产、消费、恢复与 scanner 驱动推进未闭合；全系统 cleanup/compensation/settlement/delivery producer 放在 DEBT-MATRIX，不用 G4 消费冒充生产；partial → partial |
| SCANNER-DRIVER | C/R/G2 Cordis lifecycle driver | keyset scan、deferred、dispose 与 upgrade switch；—（S 显式驱动、G4 run driver 都不算） | 稳定分页、`deferred` 零写、dispose 重启/竞争恢复、upgrade install→drain→switch→retire；not_run → not_run |
| CONCURRENCY-BYPASS | C/R/G2 写边界（runtime 参与） | 双连接竞争、败方零写、allocator lock/commit 顺序（B:concurrency）；业务角色权限、direct-write 拒绝、guard inventory 与 `advance` 普通写边界（A，保留 manifest/legacy stub 与 operator 专用边界） | 明列角色×表×写入口×运行路径和 runtime 文件的闭合旁路矩阵；GC-08 runtime-static 仅后续材料；not_run → partial |
| RECEIPT-COVERAGE | C/R/G2 migration evidence | D-G2-02：八门、独立库存、cleanup、matrix-derived coverage 和 back-link（B:pair + 原八门身份） | 原 scoped claim 无残余；并非 G2 closure；pass → pass |
| PORT-PROTOCOLS | C/R/G2 ports（G4 提供 session authority） | command/query/driver/session-command 四协议；—（静态方法集合不算） | 每方法真实实现清单、closed request/response、replay/conflict/error、零写与事务边界；not_run → not_run |
| PARK-SUCCESSOR-READY | I/O/G4 barrier | 持久六阶段、ready witness、replay 无第二写、blocking debt/accepted_unknown 阻塞和 resolved 放行（T） | 7 debt kinds × 4 states ready 矩阵；debt insert/resolve × barrier 锁序；not_run → partial |
| PARK-SUCCESSOR-CREATION | I/O/G4 terminal steer | ready 前拒绝零写、ready 后一个 successor 与同事务 generation、exact replay 原 successor（T） | 同 key/异 key 双 steer、steer × barrier/debt-resolution 并发；D-G4-06 的 fresh-run/run_start 不算 terminal successor；not_run → partial |
| PARK-DELIVERY-COMPLETION | I/D/G8 delivery authority | delivery declaration 与 completion；—（snapshot 词汇不是 producer） | 权威声明、完成矩阵、证明 terminal/ready/successor 不等于 delivery；not_run → not_run |
| PARK-DEBT-MATRIX | I/D/G2/G3/G4 各自 producer，G8 集成 | cleanup/compensation/settlement/delivery 完整生产矩阵；—（历史 G3 scoped lanes、fixture debt、T 消费不算） | 生产 writer 和 kind×state 矩阵，replay/rollback/crash/concurrent-resolution；not_run → not_run |
| PARK-EXTERNAL-INVERSE | I/D/G2/G3 联合接口，G8 集成 | Cordis inverse → trusted effect-observation attempt receipt；—（已有 G3 原语不等于链接） | 定义 effect/观测域/attempt/receipt 身份，外部 IO 在事务外，覆盖 link/boundary/execute/evidence/settle/consume crash windows；not_run → not_run |
| PARK-FRESH-INSTALL | I/D/G2 admission + G4 integration | 真正 fresh execution admission；—（`chat_tool` 被拒，历史 fixture 不算） | 独立处理 admission policy/approval/overlay/执行绑定，或正式修订合同；not_run → not_run |

表中 `NA` 即 `not_applicable`。六个 park 均保留：两项转给 G4 而非仍称 authority absent；debt park 理由是完整 producer matrix 未闭合而非完全没有 producer。各局部义务仍归对应 owner，不能通过重新归属缩掉 integrated 分母。

## 4. Schema 与派生合同

**Manifest** `docs/reviews/v29-g2-core-scope-v1.json`：顶层恰为 `schema_id: v29-g2-core-scope-v1`、`v: 1`、`matrix_row_set_digest`、`rows`。每行恰为 `row_id, scope, owner, requirement, claims, evidence_bindings, remaining_conditions, source_ref`。`owner` 是非空、有序、唯一的受控 owner 标签列表（单 owner 也用列表）；`source_ref` 是非空、去重的仓库相对路径+定位符列表。`claims` 项为 `{claim_id, criterion}`；`remaining_conditions` 项为 `{condition_id, claim_id, criterion}`，分别表达可判定的具体条件；`evidence_bindings` 项为 `{claim_id, gate, mode, lane}`，唯一三元关系由四字段共同确定，同一 claim 多个 binding 时均须满足；可独立证明的 lane 拆 claim。`gate` 为 `base_pair`、`base.<八门名>`、`role_audit`、`slots`、`terminal_barrier` 封闭集，`mode` 为 `base` 或 `live`，`lane` 为实现中固定的 claim/lane 允许表，不接受自由文本映射。非 claim 使用一条说明性 claim、空 bindings/remaining；无证据的执行行保留具体 claims 与对应 residual。`core` 只配 `required`，`integration` 只配 `re_owned/deferred`，`non_claim` 仅限原 7 行；校验精确 row set、顺序、所有 ID 和交叉引用；拒绝未知字段（尤其 `assessed_result`、`base_result` 或预期分区）、未知枚举、重复 JSON key、非标准数字、bool 冒充 int、空泛/空字段及路径逃逸。

**Document** `v29-g2-cross-coverage-v1`，严格顶层：`schema_id, v, run_id, started_at, finished_at, source, scope_manifest_digest, matrix_row_set_digest, base, supplemental_gates, rows, base_summary, assessed_summary, core_verdict, integrated_verdict, document_digest`。

- `source`：`head`、`head_tree_digest`、`tracked_source_digest`、`binding_set_digest`、`candidate_source_digest`（见 §6）；`base`：`run_id, receipt_digest, coverage_digest, gate_count, case_count, coverage_verdict`。`supplemental_gates` 固定 A/S/T 顺序，每项 `gate, mode, profile, cases, exit_code, terminal_digest, source_binding`；后者为 `entry_path, entry_sha256, binding_set_digest`，登记 canonical repo-relative 入口。profile 是经固定源码证明的实际 registry，不是从终端行猜测，也不是 caller flag。
- `rows` 与 canonical matrix 同序，每行恰为 `row_id, scope, owner, requirement, base_result, assessed_result, evidence_refs, unmet_claim_ids, remaining_condition_ids`。引用项 `claim_id, gate, lane, witness_digest` 逐项指向真实 pair/receipt 的 gate set 或该补充 gate 的 terminal digest（以 gate 名+digest 共同寻址）。non-claim 不发引用；未满足的 claim 和 residual 按 manifest 次序全量列出。`*_summary` 是同一四个状态键的精确计数；`core_verdict` 对 core required 行闭包，`integrated_verdict` 对 core + integration 的所有执行行闭包，non-claim 不进分母。只要有不完整行即 `incomplete`；v1 不允许晋升出新 pass，两 verdict 均 `incomplete`。
- Digest 使用 `v29.contracts.envelope` canonical JSON 与 SHA-256，域分别为 UTF-8 `v29-g2-core-scope-v1`、`v29-g2-cross-coverage-v1`、`v29-g2-cross-terminal-v1` 加 NUL 前缀；文档 digest 排除自身字段，scope digest 包含完整 manifest，terminal digest 绑定 canonical `{gate,mode,profile,line}`（唯一匹配成功行，不含尾换行）。repo-relative 路径和固定标签可持久化；禁止 raw stdout/stderr、绝对路径、日志、DSN、环境名值、私有 payload、secret，复用 `scan_forbidden_content_g2` 时按新字段检查误拒，不能削弱旧工具。UUID 规范小写，UTC 时间格式固定且有序；digest 小写 64 hex，HEAD 小写 40 hex。

**Validator 先可信输入、后派生**：纯逻辑接收已由 runner 采集的 fresh base 观察、原矩阵、独立读取并校验的 manifest/source contract 和每个子进程的事实；不从待验文档拾取这些期望值。`base_result` 逐行取已校验 coverage，不能写回旧 pair；根据 source-bound 实跑 lane 逐个满足 claim，重建证据引用/残余、计数、verdict，再和候选文档完整比较并核验 digest。原两项 pass 仅按原 criterion，绑定匹配时继承；有 scoped support 但有残余是 partial；没有绑定支持仍 not_run；原非主张只允许 not_applicable。已有 partial 不能丢失其 base support，re-owned 不赠送 pass，deferred 不转 NA。任何有效绑定的缺失是**整个运行失败**，而不是少跑一门照样发文档。保留 in-memory 观察到写后验证结束；单独拿到一个历史 JSON 加自算 digest，只能当历史记录，不能证明同次执行或认证恶意重封。v1 不新增 replay/import CLI、签名系统或持久 raw output。

预期而非已得结论：base `2/2/11/7`；新视图 `2/7/6/7`（顺序 pass/partial/not_run/not_applicable），五项晋升均是 `not_run → partial`，COMMAND 和 LIFECYCLE 仍 partial 但应多出具体引用。计数是验收检查和诊断依据，不是 manifest 字段、runner 常量填报或判定输入。

## 5. Runner：命令、当前绑定与失败状态

入口 `.venv/bin/python -m v29.g2_cross_coverage`，不接受外部证据路径、profile、gate 列表或 history run ID。脚本运行入口、pure validators/derivation、受控 subprocess adapter、snapshot/private-store 分开，测试只能通过内部依赖注入替换 I/O；导入不触发 DB、子进程或落盘。所有命令从仓库根串行、固定 argv、无 shell，使用同一预检的 `.venv/bin/python`；保留 base 内部原封不动的 `uv run --frozen`。复用 `v29.environment_policy.child_environment`，确保 PG*/provider/secret/连接配置及 Python 注入环境被剥离，明确本地已有工具/依赖、可用 scratch PostgreSQL 18、无真实 provider；禁止自动安装/连真实 DB 或用临时 profile 顶替。子进程 stdin DEVNULL、stdout+stderr 合并且只在内存有界采集（每进程 8 MiB，超限拒绝），进程组有限时、超时/中断终止并有界 reap，不允许残留进程时继续。初始 budget：base 9000 s（内含 8×900 s 限制与迁移余量）；补充各 900 s；Git/纯本地预检各 ≤60 s；总 wall budget 12000 s，含收尾，超时无重试。scratch 正常 cleanup 仍归既有 gate；超时后不能宣称已清理。

| 顺序 / 固定命令（省略 Python 前缀） | 唯一成功合同与基准 | lane / profile 权威 |
|---|---|---|
| 1 `-m v29.migrations accept --profile g2` | exit 0；末尾两个非空行依次且各仅一次：`g2_accept=pass applied=1,2,3,4,5,7 reserved_hole=6 cleanup=pass started=<UTC>`、`g2_evidence=pass run_id=<UUID> gates=8 cases=2585 receipt_digest=<hex> coverage_digest=<hex> matrix_row_set_digest=<hex>`；重复/矛盾状态、`static_preflight=fail`、已知 fail/not_run 拒绝 | `v29/migrations.py:6654–6769`；base gate registry 不变 |
| 2 `v29/tests/test_cordis_role_audit.py` | 单一最后非空 terminal `[passed] v29 g2 d-g2-16 authorization audit; cases=4565; parks=0 deviations=1` | `g2`；`:258–274,634–635,681–735`。本身无 `--live`，`main` 无条件执行 role/loader/trigger live 检查；deviation 非失败也非额外 credit |
| 3 `v29/tests/test_cordis_slots.py --live` | `[passed] v29 g3s slots live; cases=277; vectors_pass=0`；拒绝 static，exit 2 + `[not_run] … postgresql_unavailable` 无成功文档 | `g3`；`:370–371,830–1151,1331–1384`。live 明确顺序执行 SLOT-006/007/002/003B/003C/004/005/008/009/009B/011B/012B/014，pin 绑定 003B/005/008/009/009B，具体函数与 assertions 在 binding table 注明；cases 含 static，不称为 277 个独立 live vectors |
| 4 `v29/tests/test_terminal_barrier.py --live` | `[passed] v29 g4 terminal barrier; cases=43; live=true`；`live=false` 不收 | `g4`，由 `test_agent_loop.py:187` world 上链；barrier `:170–205` 六阶段、replay、no event children，`:207–266` terminal steer，`:268–291` debt，`:354–362` live dispatch。使用 FakeProviderGateway；fixture pin/debt 不算生产 writer |

补充 classifier 用 gate-specific 整行匹配，必须 exit 0、最后非空行是唯一 `[passed]` terminal；任意 `[failed]`/`[not_run]`、重复或混合 terminal、错误字段/计数/多余键、尾随输出、截断、解码失败拒绝。archived counts 作为 v1 源/终端预期，实施前与冻结源码及实际首跑核对；不匹配先诊断，不自动学习。只有固定源码证明成功路径无条件执行相应 lane，或有独立 marker 时才给 credit；本版若发现所列 lane 可跳过且无标记，停止并报告合同差异，不改 gate 来追数字。

**base adapter**：spawn 前检查/快照固定 `v29/.scratch/receipts` 中的既有文件名，不按 mtime 或 glob 选最新；只从本次子进程解析的 UUID 派生两个 basename，二者均须不在预先快照中；pair 的开始与结束时间须落在当次调用窗口（按 UTC 秒粒度比较），`started` 与 receipt 一致，pair `run_id`/时间/命令/所有 digest/back-link 与对应状态和 matrix 精确一致。无任意路径输入；按 §7 无跟随方式读 canonical JSON、查 0700/0600。由指认的同次成功 base accept 担任唯一 live inventory observer；二次校验可将其 inventory 行/count 传入 `build_expected_context_g2`，但静态 migration steps、generation 三摘要、artifact digests 与 matrix 从独立源码取（复用 `_load_step_registry`、`_g2_migration_steps`、`_g2_artifact_digests` 和已校验 guarded manifest/step 的只读部分；不再跑一次 DB 或 composer 来伪称独立观察）。调用 `validate_receipt_g2`、`validate_coverage_g2`、`validate_receipt_coverage_consistency_g2`。保存 pair 原始字节摘要快照，发布前重读并拒绝变化；并发其他 run 的文件不进证据。不修补、不删除 base accept 留下的 pair 或半 pair。

## 6. Source binding：稳定性不等于准入

1. **合同准入**：新模块固定 `scope_manifest_digest` 与 `binding_set_digest` 的 reviewed expected 值；实施时建立明确、可重现的依赖选择规则与 path→digest 检查（至少覆盖三脚本、G2 八门与 fixture、G2 required artifacts、`migrations`/`g2_evidence`/environment、slots/role 和 `test_agent_loop`/barrier 共享 fixture、registry/guarded/generated SQL、实际 runtime/contracts/exec Python 入口及读入数据、composer 与锁文件）。优先对实际执行所及子树做保守覆盖而不是手选几个入口；将选择器、排序、排除新增模块/测试以避免自摘要循环、依赖核对和历史 provenance 写在新模块/测试中。scope 独立 pin，原 matrix rows 由原 semantic digest pin（不因纯 prose 变化扩展 credit）。取 reviewed 基线字节及路径集合算摘要，不从待跑树自认预期；缺失、额外依赖文件/同名导入覆盖、改 bytes、替换符号链接、tracked/untracked 身份不符皆拒绝，需经显式合同修订和重跑。外部解释器/PG 是本地受信预检前提，tree digest 不是二进制供应链证明。
2. **同次观测**：记录 `git rev-parse HEAD`，按 `git ls-tree -r -t -z HEAD` 原始 bytes 算域区分 tree digest；对 `git ls-files -z` 的 canonical 路径列表以长度 framing 编码路径/类型/模式/文件长度/原始内容 SHA-256，再以独立域汇总实际 tracked working-tree source；不把 index blob 当工作字节。普通 tracked symlink 如存在只 hash link 本身，执行输入一律禁止；无法可靠读取/比较则 fail。另对三个新增候选文件固定路径与字节算 `candidate_source_digest`，允许尚未 git add 的验收，但必须真实存在并与发布时相同（不可伪称这三个文件在 HEAD 内）；不要求用户清理无关改动，全树 hash 只要求稳定，执行依赖必须匹配已审 pin。禁止有影响导入/配置的 untracked 或 ignored shadow；运行环境不可信则停止。固定 M1 专属域名与编码，在单测中用独立固定向量锁定。
3. 开始、各 gate 之间、发布前和写后验证时比较 HEAD/tree/tracked source/candidate 内容、scope/matrix 与 binding set；任一不一致 fail。记录 gate 入口 bytes 与相同 binding set，base 靠当次 artifact contract + 同次 source 外围证明绑定。只承诺观测边界间的一致，不将它宣传成防住恶意本地进程进行瞬间替换的 attestation；使用受控、无并发编辑的 checkout，不通过改旧 runner 加全局锁。

## 7. 存储、失败与恢复

固定忽略目录 `v29/.scratch/g2-cross-coverage/`，独立 UUID 名称 `<run_id>-cross-coverage.json`，开跑前 `git check-ignore` 确认。固定根下逐级用目录 fd/no-follow 锚定，验证实际目录/文件类型、当前 uid、结果目录 mode 0700、私有文件 0600、无路径跳转；已有不合规目录拒绝，不 chmod 修复旧路径。用 0700 新建、0600 + `O_CREAT|O_EXCL|O_NOFOLLOW` 写新私有 staging 文件，确认权限/完整写入、flush/fsync 后同锚点重读 canonical bytes（校验 inode/类型/权限与写入字节一致），执行完整 validator。最终发布需要原子 **no-clobber**（同目录 link 已验证 inode，再去掉本次 staging name；禁止覆盖式 rename）；若最终名已存在，失败不改先前文件；发布后同锚点重读验证及目录 fsync，再输出成功。写入或终检失败，只从可验证身份的本次创建路径撤销发布/清理 staging，绝不删除既有文件；若撤销失败，明确报存储故障且该 run 未完成，不对其发成功状态。进程被外力杀死时 staging 不可作证据；即使已原子发布也要同时具备本次最终成功状态才可消费，孤儿留私有、不自动清除。提前检查重复 run ID，独占发布再挡竞争。

成功只输出一行 `g2_cross_coverage=pass` 加 run ID、两分区、两个 `incomplete` verdict 和 digests；此处 `pass` 意味派生成功。PG 明确不可用可退出 2/not_run；其余合同、source、超时、spawn、写入/重读失败退出非零，公共输出只报固定 `stage/reason` 枚举，不打印异常原文、子输出、路径、环境字段。中断不重试。若失败，停在首个坏阶段，保留受控 scratch/base 证据；诊断并修具体输入后用新 run ID 人工再跑。无需 DB rollback migration；未提交只撤本次目标改动，已提交需回退时用路径明确的追加 revert，不重置、不 force push、不动其他工作或历史证据。

## 8. 负例与可重复测试矩阵

新增测试以合成状态和临时私有目录（无真实 provider/PG）运行；实跑由 §10 单列。每个失败 case 检查无成功 terminal/文档、未执行后续 gate、既有字节不变（纯 validator case 断言拒绝）。测试应证明语义错误即使重算外层 digest 仍被拒绝。

| 类别 | 必测向量 |
|---|---|
| Manifest / matrix | 22 行正例、缺/重/多/乱序、错 matrix digest 或变 criterion、scope 内容变化后重封、额外 `assessed_result`、重复 JSON key、未知 gate/lane/profile、跨行偷 evidence、残余引用丢失、bool 混入 int；re_owned 自动 pass、deferred 转 NA、7 non-claim 伪加实际 credit |
| Base freshness | 捕获正例及 unrelated 历史 pair 共存；缺任一文件、旧 UUID、错误窗口/时间或 pair 互换、覆盖链接/多输出状态、错误 schema/profile/count/digest/cleanup、base 本轮 nonzero/not_run、合法同形 pair 被替换/重封、受限权限/路径；模拟 base inventory 来自唯一 accept 而非二次观察 |
| Supplemental | 三个确切成功行（role 无 live flag），wrong argv/profile/cases/name、slots static、barrier live=false、退出 2、exit 0 但 failed/not_run、nonzero 搭 passed、无/重/冲突 terminal、尾缀噪音、异常 Unicode、输出过限、timeout/spawn/cancel；用 mock 证明执行一次、串行顺序和 fail-fast；无相应源码/无条件 lane 证据不给 credit |
| Derivation | 逐行正例及五项 scoped delta；分别篡改 `base_result`/`assessed_result`、partial→pass、空/错引用、删 unmet/remaining、错算分区/verdict、引用非当次 terminal、fixture 冒生产 writer；两条 base pass 不扩范围，T no-event-child 不证明 scanner，T debt consumption 不证明 producer |
| Source / environment | HEAD、HEAD tree、tracked bytes/mode、候选模块、matrix/scope、补充脚本/传递 fixture/SQL 或路径库存独立改变（含运行开始前已漂移及阶段中改变）；遗失/未跟踪替代、symlink escape/导入 shadow、PG/provider/secret 环境哨兵不进入子进程/文档/公开输出；不同 terminal 域不可互换 |
| Storage | 重复 ID、已有最终文件与发布竞态、错误目录/文件 mode/owner/type、祖先/文件 symlink、不可写、短写/OSError/fsync、写后读取损坏或语义不匹配、发布后复验失败；所有已存文档与 base pair 不变；无成功输出、只处理本次 staging/发布项；正例验证 ignored、0700/0600、canonical 重读和 digest |

## 9. 文件所有权、执行索引与提交切分

| WI | Goal / Key files | Done when | Dependencies / Size |
|---|---|---|---|
| M1.1 Scope | `docs/reviews/v29-g2-core-scope-v1.json`，scope 维护者：固定 22 行、命令对账与 park 归属 | 原 digest 不动；行/claim/lane/owner/残余完整并过 schema 检查 | 原矩阵、Oracle brief、复审 / S |
| M1.2 Validator | `v29/g2_cross_coverage.py`，evidence 维护者：严格解析、可信 observation→派生与重验证；`v29/tests/test_g2_cross_coverage.py`，gate 测试维护者：fixtures、重封篡改、矩阵测试 | 纯导入，无 I/O；逐行能解释两列和两个 incomplete | M1.1 / M |
| M1.3 Live adapter | 同模块与同测试文件：source preflight、base adapter、三个 classifier、子进程、私有落盘；同一人串行改共享文件 | §8 全绿、没有修改冻结路径，真实命令与回归达 §10 | M1.2、现有本地工具/PG / M |
| M1.4 Evidence checkpoint | 私有 JSON；只在本计划末尾追加公开状态/计数/digest、对应 HEAD/tree/source，不新增 tracked 文件 | 第一轮有效 live binding，能从发布状态追到私有重读记录；停止 M1 | M1.3 与回归 / S |

提交 1 原子提交上述三个新文件（scope、validator/runner、正负例，不拆出不可运行中间态）；提交前在候选源码上跑完 §10，不因还未 stage 就跳过 live。提交 2 仅记录在**已提交实现**上再跑一次独立 cross-coverage 的实际证据到本计划（摘要，不提交私有 JSON；不重跑 G3 closeout 或为了摘要的 HEAD 改变再跑一轮）。用于提交 2 的同次运行用新 UUID，不是失败自动重试。第一轮已验证的候选记录可保留但不是提交版 HEAD 证据；若提交版 live 失败，M1 尚未完成，不提交成功记录。除本计划的证据摘要外，不按 Oracle 的早期建议另改 deviation ledger/open issues/原矩阵（当前白名单优先）；不 stage 无关改动。每个可交付切分在各自测试和收尾通过后按路径检查、正常 commit/hook、正常 push，`main` 用 `git push origin main`；失败停止，不绕过。计划交付本身不是实施 gate 完成。

## 10. Gate done 与回归保护

将下列命令从 repo root 串行运行，使用已准备的本地 Python/UV、scratch PG 和 Cargo（若需要把 `$HOME/.cargo/bin` 放入 PATH）；不要并行占用 native build target。每项保留退出码及公共可安全记录的状态/摘要；任何一项不符先停。

1. `.venv/bin/python v29/tests/test_g2_evidence.py`（既有基线 405 cases）、`.venv/bin/python v29/tests/test_g2_accept.py`（60 cases）；保留缺 PG 不发 pair、8/2585、原 digest、两状态行和 `2/2/11/7`。本轮 cross-coverage 中自己的 `accept --profile g2` 不借用这些回归命令留下的 pair。
2. `.venv/bin/python v29/tests/test_g2_cross_coverage.py`：§8 全绿；`.venv/bin/python -m v29.g2_cross_coverage`：观察真实四段均通过，现场查 22 行、五条有实际绑定的增量、两项仍 partial 的新增证据、所有 park/non-claim、两个 `incomplete`、实际分区与 `2/7/6/7` 预期对账，抽查重读、权限、ignored、源绑定。若不同，诊断并修正合同/绑定，而不是改数字或把 partial 升 pass。
3. `.venv/bin/python tools/check_g3_regression.py --through G3-S8 --full` 是**保护性回归**，不是 `v29.exec.accept` closeout，不把结果作为 M1 第五组输入，也不额外跑独立 130-case `test_settlement_projection.py`（GC-08）。保留既有 `24 gates / 1213 cases`、aggregate `19/19`，G1 `execution_sha256=f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978`，G2 `g2_accept=pass`、`g2_evidence=pass` 与 `8/2585`，G4 `test_agent_loop.py` 和 `test_terminal_barrier.py` 各自的 static/live 四项；不改变 G3 stage/aggregate counts、80 registered mutants 和 4 accepted residual 的归属或结论。见 `tools/check_g3_regression.py:35–136` 与 G3 closeout matrix §5.24–5.25。
4. `git diff --check` 及逐路径审查（含未跟踪新文件及 staging 后 diff）：仅允许 §9 文件，原矩阵/生成 SQL/profile/classifier/native/runtime 保持原样；无 raw/private evidence、凭据或输出路径混入。记录实际观察到的值、不夸大旧结果。M1 complete 只在上述全部通过并发布有效证据后使用。

## 11. 对账与参考

- [Oracle brief](../designs/v29-g2-core-cross-coverage-oracle-brief-2026-12-22.md) 与其中列明的历史多里程碑导出：保留 M1 分层、22 行归属、最小输入、目标分区、负例、两个提交切分与保护性回归。源码细化了 gate argv/真实 profile、base 同次观察、source 与存储检查；M2/M3、G4.1、G5 的实作留后续，不纳入 M1。历史导出还承载后续计划材料，不改不删。
- [2026-12-22 G2 覆盖复审](../reviews/v29-g2-coverage-reaudit-2026-12-22.md)：完整能力与 residual 分离，不把 scoped 候选变成 pass；旧 G3 closeout、GC-08 和 fixture 只解释边界，不参与证明。
- 无待定产品问题。实现前若当前 lane、source 或 terminal 与计划不符，以实际源码和本次 scope 为准定位差异，不自动放宽合同。

## 12. M1.4 提交版公开证据摘要

本节为 §9 提交 2 的公开证据摘要。提交版 cross-coverage 在干净、同 HEAD（`84cc5eb81bdf3d24bf45c72cf8d49dad8c23f699`）的独立 worktree 实跑，运行前后 HEAD/tree/tracked source/candidate/binding set 一致，无源码漂移。私有 JSON 记录不提交，仅存于本地忽略目录。

### 12.1 Cross-coverage 结果与绑定

| 字段 | 值 |
|---|---|
| `run_id` | `85c24996-3d03-437e-9e57-6d1fb51ac33c` |
| base 分区（closed / partial / open / non-claim） | `2/2/11/7` |
| assessed 分区 | `2/7/6/7` |
| core verdict | `incomplete` |
| integrated verdict | `incomplete` |
| `document_digest` | `d9c1087f7dbed563f5160b3bb66806f5cba40106293608f124eeab74a39551f4` |
| `scope_digest` | `8825e38235c00e9cc8e9917b53bdee51921c5bb4f62072d643f11bc0cb7b1802` |
| `matrix_digest` | `d127ba7a48119c7cfb0c88a85a981406712fe5d52b3e11d8f26d0944ad171487` |
| `head` | `84cc5eb81bdf3d24bf45c72cf8d49dad8c23f699` |
| `head_tree_digest` | `1c55111be817a3becebe813d542a7ce1867a5a9d63a83c31f0227431e2ccf9e3` |
| `tracked_source_digest` | `4b0da8ee4980d245db1dabbdaa3e631c3f12051e2a33666d503d917b95ff3d65` |
| `candidate_source_digest` | `28ae6bbbb83d3d8c36af185920a760438d3bb77e3917d899d38b41435e25bdc7` |
| `binding_set_digest` | `54e503f9c4c9aa906308f7d661b9f0c792c165c8a0d9966ee2d7ff6cf764a8ab` |
| base receipt `run_id` | `2cffa95c-0dbc-41e2-85e2-66146d68a9bb` |

两个 verdict 按设计为 `incomplete`：**M1 完成不等于 G2 / G2-Core 关闭**。core 与 integrated 的残余行及 park/non-claim 归属不因本轮派生通过而升格。

### 12.2 测试与保护性回归

| 项目 | 实测结果 |
|---|---|
| 纯测试 `test_g2_cross_coverage.py` | 344 cases 通过 |
| 保护性回归 G2 evidence（`test_g2_evidence.py`） | 405 cases 通过 |
| 保护性回归 G2 accept（`test_g2_accept.py`） | 60 cases 通过 |
| 保护性回归 pure | 344 cases 通过 |
| full regression（`check_g3_regression.py --through G3-S8 --full`） | 24 gates / 1213 cases 通过，aggregate 19/19 |
| G1 `execution_sha256` | `f931811e0826bd0e88f9d73491f8b035244295759ad1df07fdea6b03da1b0978` |
| G2 结果 | `g2_accept=pass`、`g2_evidence=pass`，8/2585 |
| G4 static/live | 四项（`test_agent_loop.py` 与 `test_terminal_barrier.py` 各 static/live）全部 pass |
| G3 mutation | 80/80 registered mutants 检出，4 accepted residual 归属不变 |
| `git diff --check` | 0 问题（退出码 0） |
