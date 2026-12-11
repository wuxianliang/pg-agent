# V29 W4 调查：restore / WASM / process IO 安全边界

日期：2026-12-11
范围：编排计划 W4。只调查，不改 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`，不提交。
问题来源：第一轮 Oracle `prompt-exports/oracle-review-2026-12-11-203806-new-chat-bb2d7a-72c8.md` 的三个 P1，以及第二轮 GPT lane `prompt-exports/oracle-chat-2026-12-11-205943-new-chat-a4cb7a-5647.md` 与 `prompt-exports/oracle-review-2026-12-11-205607-new-chat-0c9f1b-7777.md`。Claude lane 的五条必改项都在执行接缝，没有给这三项单独裁决；缺席不当成反对。

行号是本次阅读时的源文件行号。W1 若在更前的章节插入文字，行号可能后移；每条都带可检索原文。

## 裁决摘要

| 问题 | 裁决 | Remedy 落点 |
|---|---|---|
| restore 后的 absence 不能当成正常运行时的 absence | **confirmed**。同一世代 ledger 上“重读确认无 boundary”的规则没有被推翻 | 区分语义的短合同写入当前设计。恢复顺序、高水位字段和 drill 仍是 G0 `v29-retention-restore.md` |
| WASM 第一轮问题应否收窄，而不是笼统否定 | **confirmed** 应收窄。笼统“WASM 不可行/信任边界整体缺失” **refuted**。JS/TS zero-import **unresolved** | descriptor 域和 G7 native 授权写入当前设计。CBOR 字节、向量、JS/TS 验收与失败重裁是 G0 |
| 外部 IO 与 process 安全门槛不一致 | **confirmed** | 收掉同 UID 结构性 fail-closed、写明传递性 IO 不在 v1、给 Gateway 逐方法分类，这三句写入当前设计。UID、可信根、允许的传递性 IO 和逐方法 schema 是 G0 |

这三项都不推翻 V29 分层，也不授权实现。

---

## 1. restore 后的 absence

**裁决：confirmed。** 恢复后查无 boundary / 查无 record，不能套用正常运行时的 `known_not_sent` / `resolved_not_sent`。另一条也成立：响应字节丢失不得回写已经发布的终局。

**被驳回的读法：** V25 在同一本存活账本上“重读无 boundary 才可判未发送”这条规则本身是错的。那条规则仍是同世代崩溃恢复的合同。错的是把它用到恢复点或证据库与 PG 已经分叉之后。

### 证据

正常运行时的 absence 有明确前提，而且只对当前权威 ledger 说话。

- `docs/designs/v25-external-execution-core-design-2026-12-06.md:154-156`：claim 回执丢失时重读 ledger；确认 intent 不存在才可重新 claim。无 committed boundary 不得外呼。事后分类与派发授权分开。
- 同文件 `:234`、`:240`：boundary 前取消，恢复后重读确认无 committed boundary，才是 `known_not_sent`。分类以重读到的 committed boundary 为准，不能按崩溃前的本地程序位置猜。
- 同文件 `:390`：向量 `boundary-COMMIT-outcome-unknown` 写明，重读有 boundary 则 uncertain，确认无 boundary 才 not_sent。
- 同文件 `:134`、`:269`：`SETTLED` 之后 late evidence 只追加，不覆盖 outcome。evidence 不是 ledger outcome 的替代权威。

V29 把这套规则抄进了崩溃窗口，但没有写“被读的 ledger 必须是发生过外呼的那一本”。

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:621`：obligation 仍是 planned、确认 V25 record 不存在、父已失败，Service 直接标 `resolved_not_sent`。
- 同文件 `:624`：operator 对账重读 ledger，确认无 boundary 就 `resolved_not_sent`。
- 同文件 `:836`：`obligation_reconcile` 同样“重读后转为 resolved_not_sent/boundary_committed/unknown”。
- 同文件 `:889-891`：`§10.3` 在“claim 未提交”时直接 `resolved_not_sent`；claim 之后、boundary 之前“确认无 boundary 才可继续”。

恢复合同把 PG、JSONL、CAS 拆开了，所以旧切点看不到后来才提交的 boundary 是可达的。

- 同文件 `:881`：store 与 PG 的恢复顺序必须显式定义。只提了义务，没有定义 absence 的含义。
- 同文件 `:955`：PG（含 `v29_exec` evidence index）恢复语义状态；JSONL 丢失即 unknown/fail-closed；外部响应字节不可重建。保留范围和恢复顺序留给 G0 `v29-retention-restore.md`。
- 同文件 `:1098`、`:1102`、`:1149`：这三处都把恢复顺序和 restore drill 判据标成 G0，没有把“禁止用回退后的 absence 裁定未发送”写进现行崩溃表。

因此：把 PG 恢复到 boundary 提交之前，账本上会看不到那次 boundary，而外呼可能已经对着恢复前的库发生。此时套 `:621` / `:889` 会把可能已发生的外部动作收成未发送。

第二条窗口是终局不可变和“丢失即 unknown”打架。

- 同文件 `:554`：外部响应/观察字节不可重建，“丢失即 unknown/fail-closed，不得合成 evidence”。
- 同文件 `:556-557`：结算后靠 PG 里的 ToolResultRecord 恢复 model input，不得重发；本地 buffer 缺失则保持 unknown，不得合成。
- 同文件 `:856`：terminal publication 之后的 run result/digest/event 不可变。
- V25 `:134`：已 settle 的 outcome 不能被后到证据覆盖。

`:554` 和 `:955` 的“丢失即 unknown”如果用来改写已经 settled / 已发布的终局，就违反 `:856` 和 V25 `:134`。`:557` 的“保持 unknown”只适合 settle 之前的 buffer 损坏。现行文字没有把这两个时点分开。

V26 的崩溃证据加强了谨慎，但没有单独证明 PITR 场景，也不该被读成“连同世代重读规则都要废掉”。

- `v26/designs/feasibility-verdict-2026-12-08.md:71-80`：P5 只覆盖 single-backend/single-postmaster scratch 上的事务边界崩溃。committed COMMIT-in-flight 分支没有被打到。`commit_in_flight_committed_branch_hit` 是 false，不能推断为 true。
- 同文件 `:1162-1174`：W9-NEXT-040 / 041 把这条缺失和“没有 in-backend wasm executor / 生产补偿 / 多连接矩阵”留成 formal-version 前提。

这支持“不能把历史 spike 当成恢复后 absence 的证明”。它不支持改写 V25 `:240` 的同世代规则。

### 最小恢复合同

建议写进当前设计的 `§8.5`、`§10.3` 和 `§12`，三处同一句话，避免以后只改一处。

1. **同世代运行时 absence** 仍然有效：owner generation 连续、读的是这本 ledger、没有恢复点也没有 evidence-store 断档。这时沿用 V25：重读确认无 committed boundary，且没有其他外呼证据，才可 `known_not_sent` / `resolved_not_sent`。
2. **restore absence** 是另一类。PG 恢复、JSONL/CAS 与 PG 不一致、或 owner generation 不连续之后，dispatch 默认关闭。行不存在不得裁定未发送。
3. PG 上已经有不可变 settled / published outcome 时，保留该终局。缺的 JSONL、CAS 或 ToolResult 字节只追加 debt 或 quarantine，不把终局改成 unknown，也不因此重发。
4. 恢复点可能落在已发生外呼之后（无 boundary 行，但 evidence 高水位、owner generation 或时间上界说外呼可能已发生）时，分类为 unknown 并隔离。不得标 not-sent。
5. 重新打开 dispatch 之前，必须有一份已记录的 restore epoch，对过 PG 恢复点、evidence 高水位和 owner generation。对不上就继续关闭。

### 落点

| 内容 | 落点 |
|---|---|
| 上面 5 条语义，以及“丢失字节不得回写已发布终局” | **当前设计文本** |
| 高水位字段、三类 store 的写入/保留/恢复顺序、重新开放派发的检查单 | **G0** `v29-retention-restore.md`（`§12:955`、`§17.2` 第 8 条已指定） |
| drill：PG 恢复点落后于已发生外呼；JSONL/CAS 缺失；settle 之后结果字节丢失 | **G0 冻结判据，G8 执行**。`§13` 已有 `v29/tests/test_restore.py` |
| W9 P5 committed-branch 与 in-backend executor 仍未证明 | **G0/G8 证据项**。不在本轮把 spike 补写成定理 |

---

## 2. WASM：收窄，不笼统否定

**裁决：confirmed，第一轮问题应被收窄。** 第一轮原文已经写“WASM 方向可行”，并点名 descriptor、CBOR、G7 native 路径和 JS/TS 待验证（第一轮 Oracle `:35`）。第二轮 GPT 把这项标成 weakened，意思是缺口比“整层信任边界缺失”小，不是说剩余缺口消失。详细第二轮又把剩余缺口标成 strengthened（`oracle-review-2026-12-11-205607` 第 5 项）。两份标签对着不同粒度，合并后与源文一致。

**笼统否定 refuted。** 双 world、批准/证明绑定、fresh instance、reentry 默认关闭，主设计里已经有。W9 也没有否定 zero-import spike。

### 已经成立、不应再当成缺口

- `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:347-371`：G5 只批准 `fiber-core@1.0.0` zero-import；G7 才批准 `fiber-host@1.1.0` 的 `invoke`/`query`。core artifact 不能静默获得 host import。
- 同文件 `:378-383`：每 step/attempt fresh Store/Instance；WASI 默认全关；guest 不能直接写库、联网、读文件；PG ERROR 不得穿透 wasmtime/Rust；host import 使用子事务 + `PG_TRY`/`PG_CATCH`。
- 同文件 `:385-396`：执行前校验 logical id、ABI/world、build 坐标、approval、attestation、engine 能否反序列化。任一失败不进 guest。
- 同文件 `:466`：reentry 矩阵通过前，host import 保持关闭。
- 同文件 `:225`、`:374`：wasm outcome 使用独立的 deterministic CBOR profile，禁止把 JSON canonical 规则套到 CBOR。
- 同文件 `:1081`：W6/W7/W8 绿不能替代 in-backend、host import、production crash 证据。这已经挡住了用 spike 冒充 G5–G7。
- `v26/designs/pgwasm-1.0-engine-2026-12-03.md:46-50`、`:167-171`：fresh instance 只回收 guest 私有状态；信任链把兼容性和批准性分开；callback 注册是特权安装；通用 `invoke` 不是授权。
- `v26/designs/feasibility-verdict-2026-12-08.md:15-25`：P1 是 zero-import offline spike 的 freshness/isolation，明确不证明 host import、capability、callback firewall、reentry 或 PG executor。这是范围声明，不是方向否决。

### 2.1 WASM descriptor 域：confirmed，当前设计要补一句

`logical_artifact_id` 的输入包含 `descriptor_digest`：

- V29 `:217`：`SHA-256("v29.artifact.v1\0" || canonical_json({source_digest, descriptor_digest, ...}))`。这条没有限定只用于 process。
- V29 `:206-209`：`wasm_component` 字段有 logical id、build、source、cwasm、engine、compiler、abi、world、approval、attestation，没有自己的 descriptor 对象。
- V29 `:222`：唯一的 `descriptor_digest` 定义是 `v25.process.descriptor.v1` + `ProcessDescriptorV1`。

wasm 逻辑身份因此要么偷偷哈希进程描述符，要么哈希一个没有域标签的值。两种都会把 V25 `:32` 附近和 V29 `:132-133` 要求的机制/组合分离打破。

**当前设计文本：** 给 wasm 单独的逻辑描述符和域标签，例如与 `v25.process.descriptor.v1` 不同的前缀；写明它不进入 process descriptor，也不随 build/approval 坐标改变身份公式的形状。
**G0：** 该描述符的字段闭集、canonical bytes 和向量。不要在架构文里展开 schema。

### 2.2 CBOR profile：confirmed 为未冻结字节合同，落点是 G0

- V29 `:225`、`:374` 只说“版本化 deterministic CBOR profile”，没有 profile id、canonical 规则、解码版本绑定或 output preimage。
- `v26/designs/pgwasm-1.0-engine-2026-12-03.md:145`：envelope 内部格式当时是“CBOR/JSON 待定”。
- 同文件 `:297`：E2 把 CBOR vs JSON 列为应尽早钉死的开放项。V29 已经选择 CBOR，但没有钉字节。

这不是笼统否定。JSON 与 CBOR 分离这句话已经够用。缺的是可执行 profile。

**G0：** profile id、canonical 规则、body 编码、output preimage、与 receipt 的版本绑定、ABI 负例。冻结前，wasm outcome bytes 不是可实施合同。
**当前设计：** 不必重写。若 W5 要加一句，只加“profile 字节由 G0 冻结；未冻结前不得从 JSON 规则推断 CBOR”。`:225` 已经表达了后半句。

### 2.3 G7 native 路径：confirmed，原则写入当前设计，路径清单给 G0

G7 的写入边界是 Python 模块加一份 WIT，native 扩展不在修改列。

- V29 `:1069`：G5 创建 `v29/wasm/pgagent_wasm/src/lib.rs` 和 `wit/fiber-core.wit`。
- V29 `:1071`：G7 创建 `host_import.py`、`capability.py`、`query_log.py`、`wit/fiber-host.wit` 和测试。Modify 列只有 `v29/README.md`。
- V29 `:1074`：G0 可以改路径，但必须在 freeze 文档里逐路径裁决。按现在这张表冻结，G7 会变成纯 Python。

native 工作是有名的，不是推测。

- V29 `:383` 和 V26 引擎 `:72-80`：`longjmp` 防火墙、内部子事务、`PG_TRY`/`PG_CATCH`、FATAL 清理后重抛，都在 backend 内。
- V26 引擎 `:63`、`:255`：嵌套重入是 guest→host callback→`execute_step`→guest，P0 禁止；开放前要过深度、锁顺序、预算继承、错误边界和 backend 存活。
- V29 `:419`：预算表把 nesting depth 放在“G5 必须证明”。同文件 `:466` 又说 reentry 矩阵通过前 host import 关闭，而那张矩阵是 G7（`:971`）。G5 实际能证明的是 zero-import 下拒绝重入，以及不依赖 host import 的 admission/in-guest cap。真实深度、父预算累计、逐调用授权和同快照 query 只有 G7 达得到。

**当前设计文本：** G7 必须获准修改 G5 native 扩展，至少包括 linker、回调错误防火墙和同 backend 重入。G5 证明关闭世界下的拒绝和当时可达的 hard cap；G7 证明真实回调。不要把 nesting depth 的实重入证明留在 G5 栏。
**G0：** 逐路径裁决文件清单。`:1074` 已允许这样做，缺的是设计上的授权原则，否则 freeze 会把 Python-only 表钉死。

### 2.4 JS/TS zero-import：unresolved，保持 G6 开放项

- V29 `:433`：jco 只是候选，没有 V29 spike。G6 只证明 core world 纯字节 step；invoke/query 到 G7。
- V29 `:1097`、`:1084`：jco/JS 可行性在 G6 前确认；失败则阻塞并重裁，不得用 C/C++ 冒充独立生态。
- V26 引擎 `:269`：JS/TS 状态是“可评估”，不是已证明。
- W9 `:57-67`：P4 只证明 C17 与 C++20 在同一个 wasmtime Engine 里共享 zero-import step ABI。二者同属 LLVM/Clang，独立前端未闭合。

没有任何证据表明 JS/TS 已经能产出符合 `fiber-core@1.0.0` 的组件，也没有证据表明应该因此放弃 wasm 层。Rust 同样被 V29 `:432` 标成“G6 必须新建”。

**落点：** 不改架构方向。G0/G6 冻结验收产物和失败重裁，这两句已经在 `:433` 和 `:1097`。不要把“待验证”升级成设计级否定。

---

## 3. 外部 IO 与 process 安全门槛

**裁决：confirmed。** 一次获批 launch 的宿主控制，和“进程内部传递性 IO 逐项经过 V25”“同 UID 隔离已经 fail-closed”，不是同一句话。Gateway 也没有逐方法标明本地读还是外部动作。

### 3.1 传递性 IO：confirmed

派发纪律只约束 Cordis 和 Runtime，不约束已经启动的进程。

- V29 `:135`、`:474`、`:786`、`:877`：外部 IO 不在事务内；process、网络、文件终写、Git、provider 必须经 V25；gateway 不得直接 spawn 或直接打 provider。
- V29 `:562-572`：v1 process profile 是 one-shot 的启动控制：绝对路径、无 shell/PATH、exact env/cwd、verified-bytes 私有 fd、可信根下的 script、process group cleanup、timeout/cap。没有“子进程随后的 connect/open/exec 再回 V25”的机制。
- V25 现行核心 `:32`：不承诺外部 exactly-once 或多租户沙箱。
- V25 现行核心 `:353-359`：process group/cgroup 收殓是尽力而为；证不清就 `send_uncertain` 或 responded 加 residual debt。这是清理不确定性，不是 IO 中介。
- 历史稿 `docs/designs/v25-process-backend-contract-v1-2026-12-03.md:3` 已标明 superseded，只作历史输入。其 `:173` 写得更直：“不提供网络/文件系统沙箱；descriptor 里的网络/文件能力只是审批声明，除非部署另有强制机制，不得写成结构性隔离。”现行 V29 没有保留这句，但 `:944` 保留了同样的诚实限度。

**当前设计文本：** `§8.1` 约束的是谁可以发起外部派发。获批进程内部的网络、文件和其他子进程不逐项经过 V25。v1 不把这些写成已隔离。某部署若要求该隔离，对应 profile 在可验证控制冻结前不得启用。
**G0** `v29-threat-model.md`：允许的传递性 IO 集合、部署前提、拒绝启用的判据。`§17.2` 第 7 条已经要冻结平台、owner/child UID 和 trusted-root，把传递性 IO 放进同一份 threat model，不要另起一套沙箱设计。

### 3.2 同 UID：confirmed 为文字互相矛盾

- V29 `:922-923`：process 控制列的是 argv、env_clear、cwd allowlist、私有 fd、process group、timeout、credential stripping。下一句要求同 UID 写入、process-group 逃逸和 capability 越权由 G5/G7/G8 验证，未通过即 fail-closed。
- V29 `:944`：首版不承诺 namespace/cgroup/seccomp。不可信代码必须另立生产 sandbox gate。
- V29 `:967`：G3 在真实 launch 上验证的是 verified-bytes fd、可信 runtime/cwd 根、executable fail-closed。没有同 UID 隔离。
- V29 `:972`：G8 硬门槛把“同 UID 逃逸”和 symlink、runtime 替换、越权 capability 并列，要求全部 fail-closed。
- V29 `:1104`：多租户敌对代码是非目标，模型是受信批准制。

`env_clear` 和 process group 推不出同 UID 隔离。G5/G7 是 wasm executor 和 host import，不是进程 UID 边界。把同 UID 逃逸放进 G5/G7/G8 的全量 fail-closed，和 `:944` 冲突。G8 若照字面验收，要么做不到，要么把空测试写成通过。

**当前设计文本：** 删掉 v1 的“同 UID 逃逸结构性 fail-closed”。G8 的 fail-closed 只覆盖已经有机制的项：symlink、runtime 替换、credential stripping、executable mode，以及收殓失败时的 residual debt（对齐 V25 `:353`）。同 UID 隔离不是 v1 的既成控制。部署若需要它，该 profile 保持关闭，直到 G0 threat model 冻结可验证控制。未冻结则拒绝启用，而不是把 G8 写成已经隔离。
**G0：** owner/child UID、可信根、以及“需要隔离时用什么控制”。这是 `§17.2` 第 7 条的延伸，不是新的实现里程碑。

### 3.3 Gateway 逐方法：confirmed，分类写入当前设计，schema 给 G0

- V29 `:775-784` 列出 `capabilities`、`start`、`send`、`interrupt`、`cleanup`、`subscribe`、`status`、`reconcile`、`close`。
- V29 `:786` 只有一句总规则：process/provider 外部 IO 走 `V25OwnerRuntime`。它没有说 `status` 是读账本还是打 provider。
- V29 `:789`：不支持的能力必须报 false/unknown。这是诚实规则，不是方法分类。
- V25 现行核心 `:300`：base profile 不提供对端 inspect。`idempotency_key` 只给 host 关联，不能假设 backend 去重。所以 v1 的 `status` 不能是一次对端查询。

建议的 v1 分类，依据就是上面这些已有句子：

| 方法 | v1 类别 | 依据 |
|---|---|---|
| `capabilities` | 本地声明 | 不触外部 |
| `start` | 本地 owner admission | 不单独构成外呼 |
| `send` | 受管 V25 动作 | `:474`、`:786` |
| `status` | 本地读 ledger/evidence | V25 `:300` 没有 inspect。`found` / `known_not_sent` / `pending` / `unknown` 是账本分类，不是对端探活 |
| `reconcile` | 本地把调用方给出的 late evidence 交给 V25 `reconcile_original` | 不新派发。V25 `:165-167`、`:370-378` |
| `interrupt` | 只允许打向本次 V25 one-shot 已经拥有的 process group | 不是新的 provider 往返。证明不了就首发禁用 |
| `cleanup` | owner 本地 residual 记账，加上该 attempt 已有的尽力收殓 | 收不干净保持 debt，不宣称完成。V29 `:558`、V25 `:353` |
| `subscribe` | 本地有序事件 | 若实现成尾随 provider 流，v1 禁用 |
| `close` | 本地 owner 关闭 | 不隐含外部 exactly-once |

**当前设计文本：** 把这张分类收成 `§9.3` 的短表。总规则 `:786` 保留。
**G0** `v29-exec-seam/v1`：逐方法 schema、错误和“禁用”的 capability 位。`§17.2` 第 1 条已经要求逐方法 schema。

---

## 4. 给 W5 的建议

当前设计要改的是边界句，不是恢复流程、CBOR 字节或沙箱方案。

1. 在 `§8.5`、`§10.3`、`§12` 写入第 1 节的 5 条恢复语义。明确同世代重读规则继续有效。
2. 在 `§5.2` 给 wasm descriptor 单独的 digest 域，不要复用 `v25.process.descriptor.v1`。
3. 在 `§13.4` / `§6.4` 写明 G7 可改 G5 native，并拆开 G5 的关闭世界证明与 G7 的实重入证明。
4. 在 `§8.1`、`§11.1`、`§11.3`、G8 行去掉同 UID / 传递性 IO 的结构性 fail-closed，改成启用门槛。
5. 在 `§9.3` 写入上表的方法分类。

留在 G0，不要在主设计里展开：

- `v29-retention-restore.md` 的顺序、高水位、三类 drill。
- CBOR profile 字节和向量。
- wasm descriptor 字段闭集。
- G7 native 文件清单的逐路径裁决。
- JS/TS 验收与失败重裁。沿用 `:1097`。
- threat model 里的 UID、可信根、传递性 IO 允许集，以及 seam 里的 Gateway schema。

明确不采纳：

- 因为 W9 没有打到 committed branch，就废除 V25 同世代“重读无 boundary ⇒ not_sent”。
- 因为 JS/TS 未验证，就去掉 wasm 层或把首发最小集改成只有 C/C++。
- 在 v1 补上 namespace/cgroup/seccomp 设计。`:944` 和 `:1104` 已经把这放到生产 sandbox gate 之外。

## 5. 材料与未覆盖

读过并用于裁决：V29 主设计上述各节；V25 外部执行核心设计 `:32`、`:134`、`:154-156`、`:234`、`:240`、`:269`、`:300`、`:353-359`、`:390`；V25 进程历史稿仅 `:3` 与 `:173`，且只作 superseded 参考；V26 引擎 `:46-50`、`:63`、`:72-80`、`:145`、`:167-171`、`:255`、`:269`、`:297`；W9 verdict `:15-25`、`:57-80`、`:1162-1174`。

没有重跑 W8/W9，没有把 spike 证据升级成新的实验结果。Claude lane 没有对这三项给独立 verdict。
