# v25 Rust control pump 实施与验收计划

> **ARCHIVED — 历史参考（2026-12-06）**：本计划属于已停止的 Rust 迁移路线，仅作历史参考。当前入口为 [V25 外部执行核心设计](../designs/v25-external-execution-core-design-2026-12-06.md)。不得据本计划恢复 M1–M3 或旧全量验收范围。

日期：2026-11-06。版本：v25-plan-r1。状态：**计划，未实施，未运行 gate，M0–M3 均未完成**。

设计权威：[v25 Rust control pump 设计稿](../designs/v25-rust-control-pump-2026-11-06.md)，下称“设计”。本计划引用设计的合同，不重复发明另一套接口。

## 1. 目标、阶段与本次交付

Rust 是既定战略目标，M2 是严格 shadow go/no-go gate，DuckDB/PostgreSQL 不是语言或执行后端。实施顺序为 M4 正式收口→M0 基线/合同→M1 Rust 内核→M2 双 lane gate→M3 全量接管。M2 不通过不能进入 M3，没有 run_once-only 例外。

本次只新增本计划与设计稿，不运行 DB gate/setup_db.py，不改运行时或既有文档，不暂存/提交/推送。下列命令是未来里程碑的施工与验收接口，**不是本次已运行命令**；新增脚本在对应里程碑实现，当前不得宣称存在或通过。

M1a/b/c、M3a/b 仅是里程碑内依赖步骤，不是可独立宣布完成的 stage/gate；未完成整体验收不得拆出“完成提交”。规模初估：6–13k Rust 生产行，M0/M1/M2/M3 分别约 1–2/4–8/3–5/2–4 人周，由 M0 实测修订，不以行数代替验收。

## 2. 基线、前置阻塞与通用验收

### 2.1 M4 必须独立于 v25

本次只读检查：HEAD=`994860d`、main 跟踪 origin/main、22 modified + 13 untracked。远程实时 SHA 未核实，不宣称等于 HEAD。用户给定这批为 M4 session-control 工作；不得纳入 v25。

**M0 运行时施工的硬前置：M4 全部验收完成、协调者正式 review 通过并独立提交。** M4 的具体发布规则依其适用授权，不从本计划推导 push 权限。未收口时只保留两份文档，不先写 Rust、harness 或替 M4 补提交。

M0 必须记录：

- B-HIST=`994860d`（历史锚点）；
- B-M4 完整 SHA、parents、branch/upstream、正式 review 与完整验收 receipt；
- PYTHON_FALLBACK_COMMIT 及 journal/批准项兼容条件；
- B-HIST→B-M4 的实际差异及 M4 归属；
- B-M4→v25 的冻结路径清单和零 diff 检查；
- 初始工作区路径清单，不清理、覆盖、切走或暂存他人改动。

任何差异归属不清，M0 no-go；不能重新指定基线消除违规。M4 34-check 定义已核查，**实际正式验收状态 M0 待核实**（设计 §2）。

### 2.2 通用 gate 规则

1. 仓库独立脚本，退出码 0 通过、1 失败、2 未验证；skip/缺工具链/缺缓存/子集都不算里程碑通过。
2. DB fixture 串行创建/销毁，私有 Unix PostgreSQL；Fake provider，不调用真实 provider，不自动联网安装工具或依赖。
3. Python 网络 monkeypatch 不覆盖 Rust；必须证明 gate 构建使用不可达 live HTTP 的 Fake transport，并对 Rust/backend 做独立 IO 拒绝或观测。设施与证据格式 M0 固定；做不到即未验证。
4. 用 READY/go pipe、held-G、提交见证、锁事实等定位窗口，不用 sleep 证明顺序。
5. 每次完整 receipt 记录命令/argv、exit、case IDs/计数/摘要、源码前后哈希、build feature/lockfile、日志 SHA、seed、环境与限制；only 子集固定标 INCOMPLETE。
6. 私有原始证据在忽略目录，0700/0600，O_EXCL 新建且不覆盖；公开文档只含状态/数字/哈希，不含凭据、prompt/content/reasoning/resume token。
7. 每阶段执行本计划 §3.6 的完整继承回归；不以历史通过代替当次运行。重叠命令可在同一完整 receipt 中逐项映射复用，不改变历史计数。
8. 每阶段收尾更新 README、matrix、ledger、Result；未跑标 not_run/unverified，不预填 passed。

## 3. M0–M3 施工与准入

### 3.1 M0 — 稳定基线、合同导出与规模校准

**Goal**

在正式 M4 commit 上固定完整执行边界、调用面、canonical/ABI/provider/journal/fair 向量、六条 delta、工具链与不可降格的 M2 corpus（设计 §2、§3.1–§3.6）。

**Deps**

M4 正式验收、review 和独立提交已取得；两份文档交叉核对完成。当前本次文档工作不代表该依赖满足。

**Approach**

1. 登记 §2.1 锚点与差异审计，不 stage M4；核实 M4 receipt 是完整 34 checks、无 skip、源码前后一致，不把定义当通过。
2. 全仓列举 AgentRuntime、worker、db.control/service、journal、dispatcher.registry、prepare/finish/lease_ok/run_once 使用点，区分测试/生产/动态属性；固定 app/real/session 裸连接和私有字段的机械适配位置。
3. 精读 descriptor/renderers/tool_schema/tool_results/tool_pages、provider transport/error/pricing、UI/session 合同；将当前未知写成证据，不引用 Oracle 观察冒充核查。
4. 从已有 Python 生产路径用 v25 harness 采集 RPC/journal/provider/process/clock/visit/stats；不修改旧 host 模块。同场景两次采集验证自身归一化稳定。
5. 分别导出三种 canonical、wire v1/v2、journal 各 event/kind 变体、history/pricing、stats/fair；加入 malformed/秘密/损坏/截断/Unicode/数值/预算边界。
6. 核实 104/3,168 枚举器、场景 IDs 和摘要，全量导出；固定 G9 11 ID、G10 八 case、G11 A–L、G5 K1–K10 适用性表、s13 集合、2×2 全窗口 crash 清单。
7. 对六条 delta 记录具体 Python 原轨迹和独立 Rust 规范轨迹，精确字段/事件位置、不变 IO/token/预算、DB/journal 后置条件；禁止宽泛豁免。
8. 原 LOGIN 下验证固定 reader+clock_timestamp 模板、session_user/IDLE 查询，不改 SQL/权限。失败即 no-go，不退回墙钟/私表。
9. 固定 Cargo/MSRV/锁依赖、六语言离线工具链、runtime digest、唯一制品 recipe/attestation、网络拒绝设施。缺任一种为未验证，不自动下载。
10. 审计 AGENTS real-entry 顺序与 Rust adapter 进程位置的兼容性；需要明确政策适配时记录阻塞，不静默改约定。
11. 编制执行闭包 manifest、gate/command/scenario/delta schema 和负例；重新估算模块规模、关键路径与工期。

测量协议：单 scope start→model→final、多 tool→单 continuation、no-I/O/restart；1/3/16 scopes 含 blocked/manual debt/host-business 混合。每 workload 5 次 warmup、30 次测量，报告 min/median/p95/max、peak RSS（OS/单位）、吞吐、RPC/journal/spawn 次数及 UTF-8 bytes；不含 setup/编译时间。seeds=0/1/25，模型全量不抽样。清除 provider/PG/V24/V25 环境后仅注入 fixture 配置，使用 UV_NO_ENV_FILE=1、PYTHONDONTWRITEBYTECODE=1。

**Done-when（可证伪）**

- B-M4/review/完整 receipt 可追溯；没有混入 M4 或不明差异。
- 完整调用面每项有兼容方案，无 Python 执行回调或未定义裸连接。
- 向量重复生成字节相同；104 状态、3,168 场景数量/摘要完整，六 delta 每条有正/边界/失败规范。
- G5/2×2/六语言/所有继承命令均有具名 manifest，不存在“适用项再说”的隐式跳过。
- 原 LOGIN 时间采样与两连接合同通过；无新 v24 RPC、无私表。
- 全部必需离线工具链和 IO 拒绝证据可用；缺失不能判 passed。
- 本计划 §3.6 完整继承回归全绿、源码前后相同；规模报告和收尾工件完成。

**Key files**

v25/harness/{capture,oracle,normalize,measure,network_guard}.py；v25/vectors/**；v25/gate/{source_manifest,scenarios,delta_rules,commands}.json；v25/tests/test_baseline.py；v25/run_checks.py；v25/README.md；baseline review、matrix、ledger。

**Size**

约 1–2 人周，harness/向量/审计为主；生产实现、测试、生成数据分别计量，M0 Result 用实测替换估算。

**验证命令（未来接口）**

```bash
uv run python v25/tests/test_baseline.py
uv run python v25/harness/measure.py --seeds 0,1,25 --warmup 5 --samples 30 --evidence-dir <fresh-private-directory>
uv run python v25/run_checks.py --milestone M0 --log-dir <fresh-private-directory>
```

runner 必须包含本节全部 Done-when 及本计划 §3.6，不允许通过只跑纯向量绕过 DB/工具链前置。

### 3.2 M1 — Rust 合同内核与隔离执行链

**Goal**

实现设计 §3.1–§3.5：独立 Rust binary、两连接、同 journal、统一执行 spine、single/fair、one-shot 多语言与私有 IPC；产品仍默认 Python。

**Deps**

M0 全部通过并独立收尾；B-M4、source/vector/delta/command 版本固定，工具链可离线使用。

**Approach**

1. M1a：workspace/lockfile、types、三 canonical、journal、DB/clock；先通过字节与事务负例。
2. M1b：registry/descriptor/schema/render/result/page、分离 v1/v2 parser、process supervisor、launcher；完整 deadline 覆盖后代持 pipe。
3. M1c：provider build/send/interpret/history/pricing、统一 claim/reconcile/prepare/finish/recover、两种 scheduler、唯一 ModelPermit、IPC/ticket/UiControl。
4. 六项缺陷直接按规范实现，不先复制再修；原 Python host 与 deepseek.py 保留 oracle。
5. Rust gate build 使用 Fake transport，真实 HTTP 只供既有受控产品入口，不在测试中实例化。
6. 不接现有 UI 组合根；兼容协议和 ticket 在 v25 独立验证，避免提前产生四连接/双 writer。

**Done-when（可证伪）**

- M0 所有 byte vectors 通过，三个 canonical 互不替代。
- Python/Rust journal 互读、下一 provider 请求、锁竞争、截断/内部坏行/秘密/写失败 poisoned 负例通过。
- 两连接 LOGIN/IDLE/静态 SQL 闭集/无直读私表证明通过；IO 前后状态未知时零 dispatch。
- single/fair 共用执行/恢复实现，选择顺序/配额保持；同 scope 在飞快路径零 DB/journal 操作。
- 编译失败测试证明 busy 不可第二 dispatch、permit 不可复制；IPC 不能绕过。
- 六修复按具名向量通过；原 token、unknown、no-I/O 及错误边界正确。
- script/executable 完整生命周期、argv[1] digest、runtime/artifact 改动零 spawn、孤立目录与秘密 env 负例通过。
- 私有 IPC/ticket/断连/重复 ID/超限负例通过；无 UI 默认切换、无真实 provider。
- 本阶段及本计划 §3.6 全绿，冻结面相对 B-M4 零 v25 diff，收尾工件完成。

**Key files**

§4.1 全部 Rust 模块；v25/tests/test_{contracts,pump,sql_boundary,languages}.py；各语言 fixture；matrix/ledger/README。

**Size**

约 4–8 人周，预计覆盖 6–13k Rust 生产行的大部分，测试与向量另计。

**验证命令（未来接口）**

```bash
cargo fmt --manifest-path v25/rust/Cargo.toml --all -- --check
cargo clippy --manifest-path v25/rust/Cargo.toml --workspace --all-targets --locked --offline -- -D warnings
cargo test --manifest-path v25/rust/Cargo.toml --workspace --locked --offline
uv run python v25/tests/test_contracts.py
uv run python v25/tests/test_pump.py
uv run python v25/tests/test_sql_boundary.py
uv run python v25/tests/test_languages.py
uv run python v25/run_checks.py --milestone M1 --log-dir <fresh-private-directory>
```

### 3.3 M2 — shadow parity、崩溃互操作与 go/no-go

**Goal**

严格证明设计 §3.6 全部条件，为整体接管签发可复核 go receipt；不是局部性能验收。

**Deps**

M1 全部验收完成；M0 合同身份有效。source/vector/delta 变化重新登记并使旧证书失效。

**Approach**

1. S lane：Python 唯一主动 writer 采 tape；Rust 先提出下一操作，匹配后才得到该响应。不提供 Python 选择或未来 outcome。
2. 硬断言 Rust shadow DB connections=0、backend spawn=0、HTTP=0、journal writer=0；不使用 live spectator/replica/同库 claim，M2 不连生产 DB。
3. R lane：独立 DB、Rust 两连接、真 journal、本地真实 backend、Fake provider；普通场景与 Python 独立 fixture 差分，六修复以独立规范验收。
4. 三 seed 全量运行 G9/G10/G11/worker phases/s13、104/3,168 模型、六语言独立和同 run batch、权限/IDLE/SQL/秘密负例。
5. 执行 2×2：py/rs crash×py/rs restart，每格覆盖 prepared 后、started 后、finished 后、settle COMMIT 前、COMMIT 成功回执丢失、settlement_committed 后。确定性屏障后 OS SIGKILL，新 PID 重启。
6. 跨重启计数证明零第二次外呼；四格同窗口同 DB 归一化终态、原 token/业务 outcome/history、同下一 provider request。delta-free 尾部严格同构；delta-triggered 必须逐格验证完整原始日志，仅按设计 §3.6.4 的精确本地证据映射对齐 no-I/O 增补与相对 seq，不允许各语言不同 DB 收敛。prepared 未发送可有一次首次调用，started 不确定不得补发；不以异常重建代替 OS 杀进程。
7. 每条 delta 比共同前缀/分歧点，后续按规范与 R lane 验证；不删除日志或宽泛 ignore。
8. gate 自身负例覆盖预读 tape、漏/多操作、漏样本、source 漂移、exit 2/skip、错误双射/digest、宽泛 delta 放行。
9. 同 M0 workload 测量 Rust 性能；产生 shadow review、完整 receipt、matrix/ledger/Result，保持 Python 默认。

**Done-when（可证伪）**

采用设计 §3.6.7 全部 go 条件，且必须同时满足：

- S/R 全量通过，未批准差异=0，skip/exit 2/缺证据=0。
- seeds 0/1/25 各完整执行 104/3,168，不按 seed 抽样；精确 corpus IDs/摘要与 manifest 一致。
- 六 delta 没有待定规范；2×2 每格每窗口有 SIGKILL/退出/新 PID/原文件证据和持久外部计数。
- 六语言独立及跨六语言同 run 单 continuation 通过；缺工具链不能冒充通过。
- crash matrix 相同收敛且第二外呼=0；旧 Python 缺陷导致失败也阻塞，不豁免。
- RPC/journal/provider/ProcessSpec/DB/errors/stats/fair 全维度满足精确或明确双射规则。
- 源码前后 hash 相同，完整继承回归通过，无接管阻塞 ledger；输出明确 go/no-go，不写“基本通过”。

**Key files**

v25/harness/{capture,oracle,normalize,worker_child}.py；v25/tests/test_{shadow,crashes,gate_contract}.py；gate manifest；shadow M2 review、matrix、ledger、README、Result。

**Size**

约 3–5 人周，主要为边界证据与差异消除；不能用缩减 corpus 压缩工期。

**验证命令（未来接口）**

```bash
uv run python v25/tests/test_shadow.py --seeds 0,1,25
uv run python v25/tests/test_crashes.py --matrix py-py,py-rs,rs-py,rs-rs --seeds 0,1,25
uv run python v25/tests/test_languages.py
uv run python v25/tests/test_gate_contract.py
uv run python v25/run_checks.py --milestone M2 --log-dir <fresh-private-directory>
```

runner 必须覆盖 S/R、全部 crash 窗口与本计划 §3.6 继承集合；matrix 子集或 only 只能生成 INCOMPLETE receipt。

**M2 失败分支**

| 原因 | 必须动作与重新准入 |
|---|---|
| Rust 行为差异，包括 stats/fair | no-go；回 M1 修复，重跑完整 M2；不允许 run_once-only 接管 |
| capture/normalize/vector 错误 | 保留失败证据，提升向量版本，重跑 M0 对应生成稳定性和完整 M2 |
| 第七种差异 | 先具名修订设计/期望/负例，旧 receipt 失效；不能添加全局 ignore |
| py/rs 任一 crash 格不收敛或重复 IO | no-go；修兼容性/实现；不删格、不降成同进程重启、不用六 delta 豁免 |
| 缺工具链、离线缓存、OS/网络拒绝证明 | exit 2、未验证；补齐后全量重跑，不自动联网安装 |
| 需要 SQL/ABI/kernel revision | 停止本计划相应路径，另立明确授权修订；不改冻结面绕过 |
| 工期/性能不符合预估 | 更新测量与容量，不降低正确性门或撤销 Rust 方向 |
| 暂停施工 | 保留 INCOMPLETE、失败证据与 Python 默认；不伪造 M2 完成提交 |

### 3.4 M3 — 原子接管、完整回归与安全回退

**Goal**

Python UI/session 全部通过门面使用 Rust owner；全产品拓扑仅两条 PG 连接、一个 journal writer；single/fair/阶段接口全部接管，回退条件可验证（设计 §3.1、§3.7）。

**Deps**

存在有效 M2 go receipt。core/协议/规范变化先重跑 M2；M3 接线单列 source identity，最终候选必须再次通过完整 M2+继承回归+M3，不能将接线变更藏在旧树 hash 后。

**Approach**

1. M3a 原子落地：compat 全门面、AgentRuntime 选择、structured UiControl、Rust 两连接/唯一 writer、source manifest 一起接线；不发布双 owner 中间态。
2. `V25_PUMP_IMPL=python|rust` 只在启动时决定；M0–M2 产品缺省 Python。M3 将缺省 Rust 写入未发布最终候选，身份包含默认源码/配置；验收期间实际产品显式 Python。Rust 分支不建 Python HostDB/HostJournal/HostWorker/PluginDispatcher 执行实例。
3. `_rpc()` 保留方法外形、转为封闭 operation+args，无 SQL 文本过 IPC。install_tools/_retire_install/drive 保留 run_once 语义，不替换为 fair。
4. registry snapshot/revision 与旧 dispatch 捕获输入隔离，执行批准权在 Rust。
5. 按 M0 清单机械适配 app/real/session 的具体 raw connection/类型/私有属性使用，不改产品语义；无法覆盖则失败。
6. 扩展 M4 source manifest 覆盖 Rust/compat/配置/lockfile/实际构建身份，保留原 CHECKS 34 条，历史 receipt 不改写；新的 v25 接管 gate 独立命名。M0 证明两 manifest 展开规则覆盖相同实际闭包（含嵌套 Rust 文件、缺失/重复/符号链接负例）；若旧规则不足，M3 最小修正展开逻辑并验收，不以只记录 aggregate 值替代核实其所有输入。
7. M3b 完整验证缺 key、cancel/steer/respond、安装/退役、票据/迟到结果、断连/parent death/shutdown；只用 Fake provider。真实入口仍服从 AGENTS，不把本计划当真实调用授权。
8. 演练回退，完成文档同步和独立 review；含缺省 Rust 的最终候选运行完整 M2/M4/M3，包含未设置选择变量的测试。全部通过后才启用该同一候选，receipt 后不得再改源码/缺省配置；启用记录与候选身份关联。

**Done-when（可证伪）**

- run_once/run_until_idle/run_scopes_until_idle/prepare/finish/lease_ok、reader/recover/journal/registry views 和所有现有调用面通过；Python 裸 claim/settle 固定拒绝，产品无依赖它们的调用点，无 Python outcome 透传。
- Rust 模式 Python PG connections=0、journal writer=0；总连接=2、原文件 flock 唯一有进程级证明。
- 同 scope 在飞零观察、other-scope host-only、fair 拒绝、ticket 重复/跨 epoch/异内容/late completion 均符合合同，无第二执行；Completed 等 finish、不提前 settle/释放槽，未 finish 时 busy、finally/EOF 收尾及崩溃屏障均按设计 §3.1.2 验收。
- IPC EOF/半帧/parent death/shutdown 停 admission，当前有限 IO 正确保存或保留 unknown，连接/锁按顺序释放。
- 最终树完整 M2 receipt、新 M4 34-command receipt、M3 receipt 全部 exit 0，源码前后 identity 有效，旧历史不改。
- 显式 Python/显式 Rust/最终默认 Rust 均验收；缺 key 不建 adapter/目录/DB，受控入口顺序不破坏，不开真实 provider。
- 回退证明同 journal 互读且存活 install 可由目标处理；不支持 executable 时先排空退役，否则阻塞/留上一 Rust。
- 本计划 §4.4 文档同步完成；D-S7-2、多宿主与外部 exactly-once 不冒称关闭。

**Key files**

v25/compat/{client,db,worker,journal,registry,runtime}.py；v24/ui/control.py；v24/ui/m4_source_manifest.json；v25/tests/test_takeover.py；M0 清单中必要的 app/real/session 机械适配；设计 §3.8 四份历史文档的版本化增补；M3 review/matrix/ledger/README/Result。

**Size**

约 2–4 人周，由 M0 调用面清单校准。

**验证命令（未来接口）**

```bash
uv run python v25/tests/test_takeover.py
uv run python v24/ui/run_m4_checks.py --log-dir <fresh-private-directory>
uv run python v25/run_checks.py --milestone M2 --log-dir <another-fresh-private-directory>
uv run python v25/run_checks.py --milestone M3 --log-dir <another-fresh-private-directory>
```

**回退顺序**

1. 停新 run/install admission，处理有限在途 IO，保留 durable outcome/unknown，不重放副作用。
2. 审计存活批准项，Rust 排空/退役旧 Python 不支持的 entry；不能完成就不切 Python。
3. 关闭 Rust owner，确认两连接与原 flock 释放。
4. 启动已记录且能解释当前状态的 PYTHON_FALLBACK_COMMIT，使用当前 DB 与同 journal；不得切工作区/回滚 DB 来假装恢复。
5. 记录原因、最后 ticket/effect/token 和证据；不删 journal、不改 terminal、不 reset --hard。目标不兼容则保留上一已验收 Rust 或停止准入。

### 3.5 source identity 与结果证书

M0 固定 manifest 的递归展开/缺失/重复/符号链接策略、文件 SHA-256 与 aggregate hash；必须覆盖实际执行闭包，不只入口文件。另检查 M4 展开器是否能覆盖该同一嵌套闭包，列出不足及 M3 最小适配；不能只哈希 manifest 文件而不哈希其引用输入。Rust 包含源码、Cargo.lock、features、toolchain/build identity，Python 包含 oracle/harness/compat/引用实现，规范包含 vector/scenario/delta/command；receipt 引用 B-M4。

每次结果检查源码前后相同；漂移立即 INCOMPLETE。M2 core 合同不变才可做 M3 接线，最终树重跑完整 M2 并与 M3/M4 receipt 关联。不能用工作区零 diff 或旧构建产物证明新源码。

### 3.6 继承回归与冻结证明

以下未来完整串行集合每里程碑执行。本次**未运行**其中任何 DB gate 或 setup_db.py。前十一条严格保留 S7 closeout 顺序和 11/11 口径；其后为独立 extension/M4，不重新命名历史计数。

```bash
uv run python v24/load.py
uv run python v24/s1/setup_db.py --self-check
uv run python v24/s1/test_ddl.py
uv run python v24/s1/test_g1.py
uv run python v24/s2/test_g3a.py
uv run python v24/s3/test_g2.py
uv run python v24/s4/test_g2b.py
uv run python v24/s5/test_g4.py
uv run python v24/s6/test_g5.py
uv run python v24/s8/test_g7.py
uv run python v24/s7/test_g6.py
uv run python v24/s9/test_g8.py
uv run python v24/s10/test_g9.py
uv run python v24/s11/test_g10.py
uv run python v24/s11/test_node.py --node
uv run python -m v24.host.plugin_smoke --multilingual-smoke
uv run python v24/s12/test_g11.py
uv run python v24/host/test_worker_phases.py
uv run python v24/ui/run_m4_checks.py --log-dir <fresh-private-directory>
```

s13 完整命令集合由 M0 从 M4 的 CHECKS 和对应 stage 清单导出，不只手选部分；未来新增 v25 gate 不可替代同 stage 全量。34 checks 的 complete 判定要求 34、无失败与全 source identity；只读核查不代表已运行。104/3,168 的定义见设计 §2.2，实际枚举摘要 M0 待核实。

历史差异审计（退出非零如实记录，不要求把 M4 差异藏掉）：

```bash
git diff 994860d <B-M4-full-sha> -- v24/sql v24/load.py v24/host/deepseek.py
git diff 994860d <B-M4-full-sha> -- v24/s1 v24/s2 v24/s3 v24/s4 v24/s5 v24/s6 v24/s7 v24/s8 v24/s9 v24/s10 v24/s11 v24/s12
```

v25 冻结证明（相对 B-M4，必须 exit 0；包括相对该 commit 的已提交及未提交内容，未跟踪受保护文件由 source manifest 另检）：

```bash
git diff --exit-code <B-M4-full-sha> -- v24/sql v24/load.py v24/host/deepseek.py
git diff --exit-code <B-M4-full-sha> -- v24/s1 v24/s2 v24/s3 v24/s4 v24/s5 v24/s6 v24/s7 v24/s8 v24/s9 v24/s10 v24/s11 v24/s12
```

## 4. 逐文件影响与文档同步

### 4.1 Rust 生产文件

除特别标明外，src 路径相对于 `v25/rust/crates/pump/`；全部为未来新增。

| 文件 | 职责与依赖 | 阶段 |
|---|---|---|
| v25/rust/Cargo.toml、Cargo.lock | workspace、锁依赖、构建身份 | M1a，M0 固定工具链 |
| crates/pump/Cargo.toml、src/lib.rs | lib/binary 与窄导出 | M1a |
| src/types.rs | token/envelope/outcome/stats/error | M1a |
| src/canonical.rs | Python/J/jsonb 三编码 | M1a，M0 vectors |
| src/db.rs | 两连接、固定 SQL、commit/rollback/IDLE、LOGIN | M1a |
| src/clock.rs | DB 样本+monotonic | M1a，db |
| src/journal.rs | flock/JSONL/seq/fsync/read-back/poison/history 索引 | M1a，canonical |
| src/registry.rs | 五字段批准、mode/runtime/artifact、revision | M1b |
| src/descriptor.rs | descriptor v1/v2 与 digest 验证 | M1b，M0 vectors |
| src/schema.rs | 冻结封闭 schema 子集 | M1b |
| src/renderers.rs | 已批准 renderer 与 digest | M1b |
| src/tool_results.rs | envelope/content join/预算 | M1b |
| src/tool_pages.rs | page 合同 | M1b |
| src/line_json.rs | 独立 v1/v2 parser、frame builder | M1b |
| src/process_io.rs | ProcessSpec、无 shell、deadline、整组 kill/reap | M1b |
| crates/backend-launcher/Cargo.toml、src/main.rs | argv[1] 的受信 execve launcher；不归属 pump/src | M1b |
| src/provider.rs | DeepSeek build/send/interpret/history/pricing，Fake seam | M1c |
| src/plugins.rs | install/pin 批准、args/output/render 管线 | M1c |
| src/dispatch.rs | 脱离 owner 的执行输入/transport facts | M1c |
| src/scheduler.rs | single/fair 选择/RR/cursor/streak/配额，无 IO | M1c |
| src/worker.rs | 统一 claim/reconcile/prepare/finish/recover、typestate | M1c |
| src/supervisor.rs | 生命周期、单 model 槽、shutdown | M1c |
| src/ui_control.rs | 封闭 UI verb，共用 control connection | M1c 合同，M3 接线 |
| src/ipc.rs | 长度前缀、ticket、重复请求、错误 | M1c |
| src/main.rs | bootstrap、owner、退出码 | M1c |

不另造 claim 账本或第二生命周期解释器，不按每个 Python 文件拆 crate。

### 4.2 Python 接入文件

| 文件 | 未来改动与边界 | 阶段 |
|---|---|---|
| v25/compat/client.py | host 进程/bootstrap/IPC/等待者/断连 | M1 合同、M3 接入 |
| v25/compat/db.py | reader/recover 与 typed UI 兼容；裸 claim/settle 固定拒绝 | 同上 |
| v25/compat/worker.py | worker 签名、PendingDispatch callable/ticket；不执行 handler | 同上 |
| v25/compat/journal.py | 只读快照，无 writer | 同上 |
| v25/compat/registry.py | 批准 snapshot/view，无执行回调 | 同上 |
| v25/compat/runtime.py | Rust 组合与关闭顺序 | M3 |
| v24/ui/control.py | 实现选择、structured _rpc；Rust 分支零 Python DB/writer | M3 原子接线 |
| v24/ui/m4_source_manifest.json | 扩展实际 Rust/compat/lock/config 执行闭包 | M3 |
| v24/ui/run_m4_checks.py | 默认不改 34 CHECKS；仅 manifest 展开确有缺口时最小机械兼容 | M0 定位、M3 验收 |
| app/real/session 精确路径 | 仅 M0 调用清单确认的裸连接/类型访问适配；不能以此笼统授权重构 | M3 |

旧 worker/db/journal/registry/plugins/deepseek 保留 oracle/回退，不为迁移重构；冻结面明确见 §2.1 与设计 §2.1。

### 4.3 harness、测试、向量与 gate

| 路径 | 职责/阶段 |
|---|---|
| v25/harness/capture.py | Python 真边界 tape，M0 |
| v25/harness/oracle.py | 既有独立模型与六修复规范，M0 |
| v25/harness/normalize.py | 双射/digest 复核与负例，M0 |
| v25/harness/measure.py | 固定 workload/metrics，M0 |
| v25/harness/network_guard.py | Python+Rust+backend 网络拒绝/观测，M0 固定 |
| v25/harness/worker_child.py | READY/go、OS kill/restart、跨重启 IO 见证，M2 |
| v25/tests/test_baseline.py | 基线/生成稳定性/完整性，M0 |
| v25/tests/test_contracts.py | canonical/journal/ABI/provider，M1 |
| v25/tests/test_pump.py | single/fair/唯一槽，M1 |
| v25/tests/test_sql_boundary.py | LOGIN/闭集/IDLE/无旁路，M1 |
| v25/tests/test_languages.py | 六语言生命周期/孤立目录/同 run，M1–M2 |
| v25/tests/test_shadow.py | propose-before-response、S/R 全维度，M2 |
| v25/tests/test_crashes.py | 2×2 全窗口、COMMIT/fsync/撕裂/子进程，M2 |
| v25/tests/test_gate_contract.py | skip/漏样本/宽泛 delta/源漂移等失败负例，M2 |
| v25/tests/test_takeover.py | 组合根/票据/连接/退出/回退，M3 |
| v25/tests/fixtures/** | Fake provider、六语言唯一产物源码与离线 recipe，不含 key/下载 |
| v25/vectors/** | 三 canonical/journal/history/provider/ABI/stats/六修复 |
| v25/gate/source_manifest.json | 实际执行闭包与 source identity |
| v25/gate/scenarios.json | corpus IDs/计数/摘要、2×2×窗口×seed、适用性 |
| v25/gate/delta_rules.json | 六条精确具名差异，不含全局 ignore |
| v25/gate/commands.json | 里程碑完整命令闭集、继承映射/预期退出码 |
| v25/run_checks.py | 串行 runner、完整/INCOMPLETE receipt、私有证据 |
| 必要的 __init__.py | 仅 Python 包导入需要，不承载隐式启动/IO |

### 4.4 doc-sync checklist

每个里程碑必须更新：

- [ ] v25/README.md：当前阶段、命令、边界、结果链接。
- [ ] docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md：每条设计合同→case/命令→真实结果/证据。
- [ ] docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md：六 delta、未验证项、阻塞、失败保留；不冒称债务关闭。
- [ ] 本计划 §6 Result：执行时间、SHA、source/build/vector identity、完整命令/receipt、限制。
- [ ] 如有新增 SQL 必须按 AGENTS 登记 loader；**本计划禁止新增 SQL，正常结果应记 N/A（无新增 SQL），不能漏登记或借该项扩大范围。**

分阶段新增 review：

- [ ] M0 baseline：docs/reviews/v25-rust-control-pump-baseline-2026-11-06.md。
- [ ] M2 shadow：docs/reviews/v25-rust-control-pump-shadow-m2-2026-11-06.md。
- [ ] M3 takeover：docs/reviews/v25-rust-control-pump-takeover-m3-2026-11-06.md。

M3 精确文档同步：

- [ ] core §1.5 追加设计 §3.8.1 原文。
- [ ] ABI D9 追加设计 §3.8.2，§5.1/§7.5 补交叉引用与 matrix/ledger。
- [ ] Cordis §9.3–9.4 追加设计 §3.8.3；保留红项与 DP 历史。
- [ ] followup D5 追加设计 §3.8.4；保留 2026-10-25 裁决。
- [ ] UI/session 现有 README/说明按 M0 精确清单链接新 owner，不改历史计数。
- [ ] AGENTS real-entry 如需语义澄清，先解决 M0 阻塞并取得适用授权；不默改 key/preflight/scratch/DB 顺序或真实调用入口。

## 5. 提交、推送与失败纪律

本轮只交付设计文档，不构成里程碑，因此不暂存、不提交、不推送；两份设计文件完成不等于 M0 完成。未来授权施工时依 AGENTS 每个完整里程碑独立收尾，不积压多个里程碑到一次提交，也不把 M4 混入。

严格顺序，任何一步失败就在该步停：

```text
同 stage 全部测试实际全绿
→ 更新 README / matrix / ledger / Result（SQL 为 N/A）
→ git status，核对仅本里程碑路径
→ git add <逐项明确路径>
→ git status + 暂存 diff，检查秘密/无关改动
→ git commit -m "v25: <祈使句摘要>"
→ git push origin main（适用分支与授权核实后）
```

禁止 git add -A / git add .、--no-verify、amend 混写历史、force/force-with-lease main、reset --hard 解分叉。疑似密钥/凭据文件先打开核查，一律不提交；prompt-exports/.pgdata/.venv/memory 与原始 receipt 不提交。hook 失败修根因；push 被拒先 fetch 看差异，必要时安全 rebase，无法安全合并停下询问，不 force。

v24/ui-chainlit 的本地 milestone 例外仅适用于该分支已授权工作，不自动扩展到 v25。未完成 M2 留 INCOMPLETE，不拆“run_once 已完成”提交绕验收；M1 等已完成里程碑的独立历史保持。

## 6. Result 与未决项

| 阶段 | 当前状态 | 证据 |
|---|---|---|
| 本次文档 | 仅新增设计和计划；不代表运行时验收 | 本文件与设计稿 |
| M0 | 已进入隔离分支实施；最终状态以专门验收记录为准 | [M0 baseline review](../reviews/v25-rust-control-pump-baseline-2026-11-07.md) |
| M1 | NOT_STARTED | 未运行 |
| M2 | NOT_STARTED，未签发 go | 未运行 |
| M3 | NOT_STARTED，默认仍 Python | 未运行 |

M0 待核实清单（与设计 §5 一致）：M4 正式 review/receipt/独立 SHA；104/3,168 枚举摘要与实际结果；全部调用面/ABI/reader/UI schema；clock_timestamp 权限和采样边界；canonical 数值/Unicode、payload/history/pricing；Rust/六语言离线工具链；跨语言网络拒绝设施；现有 AGENTS real-entry 文义与 Rust 进程的兼容性。

2026-11-08 实施补充：M4 已独立收口为 `c1456908e3617a2e5382fbcb1bd681800269a9c3`，不等待其推送。M0 的逐项核实与施工依据为 [M0 计划](v25-m0-baseline-2026-11-07.md)；本节旧待核实清单保留为设计历史，实际结论、容量、限制和完整 receipt 哈希集中在 baseline review。用户已批准 R6（esbuild、type_check: not_performed）、R8（M0仅本地提交、不push）、R13/R14（受控依赖预取与独立支线），不修改任何完成标准。候选125包 lock 只用于M0能力验证，M1a仍须生成并冻结正式Cargo.lock。

这些未知必须用具体向量/命令解决，不能直接断言通过。M2 无法达到同收敛、零二次外呼或全维度精确比较时停在 M2；不改变既定 Rust 方向，不引入 DuckDB/PostgreSQL 后端，不带债部分接管。Oracle 两 lane 裁决对照见设计 §6。

**2026-11-25 B1 新合同收尾补充（只追加，不改上表与历史行）。** B1 已按 2026-11-24 签署的验收合同 supersede（S，签署提交 `dc73fdfe2558ac0c4a629ac46bf9152f5049bc3f`，签署字节 SHA-256 `6054ec3d732868b208a62d43346f459b1d52232ff1d1ec621ddd4bd3497476c8`）与[资源高效收尾实施计划](v25-m1-b1-efficient-closeout-plan-2026-11-24.md)（冻结字节 `0393cb606d6f24ff83894c8bff87cc796dbc85d5b5286c97bf1b48039334eed0`）以**同 tree 双 seed 冻结 L2** 通过：

- **候选与身份**：最终 candidate build record `prompt-exports/v25-b1-wi4-closure-candidate-prepare-20261125-01/build-record.json`（SHA-256 `956ac01051032730d8e450c75885d251a7b0a2f69d70888b387021841302c38e`）；测试 gate `v25/tests/test_b1_contract.py` SHA-256 `7b22320353de41bed8b45e6a70d31b42ea3be726725edc5ce3877b37aed55f2c`，identity manifest `v25/gate/b1_identity_manifest.json` SHA-256 `472b98f1b4cfda2c7c20b6ac395cf23288c9706b00dab5efa0709b6ccba8b002`（278 `v25/` include + 50 私有输入 + 13 工具链 = 341 项有序输入身份，含 5 个回归工件 pin）；`Cargo.lock` digest `4fb7b146…` 全链不变，A2 共享离线 cache 125 包/7,997 文件前后相等。
- **两 seed**：`--phase l2 --seeds 0,25` exit 0／359.96s（两 seed 合计 ≤1,800s）；每 seed 完整执行 6,634 语料 + 30 golden + 42 H + 6 overlays（全 `CLOSED_NEW_CONTRACT`，CODEC 由 native witness 关闭）+ 3 mutants（每 seed 语义检出 3，构建一次双 seed 各实跑）+ native 19+3 + 五类负控（各带正控）；双 seed 语义与判定摘要相等（digest `f82e3dc4abfef38673035b9a796238fdd05985035cae13bc6758e64e0fb948b6`）；四次身份快照数值相等（HEAD `6f01f0c…`）。41/41 fake-child harness 自测全绿，`first_error=null`。
- **预算（二进制单位，owner 记录 `d5374c99…`）**：两 seed 合计 359.96s≤1,800s；最终证据 8,563,542B≤512MiB；build/mutant/native scratch 全部回收；child 峰值 RSS 414,580,736B（B1 不设 RSS 门）；协议帧≤16MiB、总量≤512MiB；free floor 4GiB 前置核验。
- **唯一 receipt**：`prompt-exports/v25-b1-wi4-closure-l2-20261125-01/receipt.json`，SHA-256 `9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986`，单行 JSON+LF 读回一致，`outcome=pass`、`b1_acceptance=true`、`identity_variant=manifest`；此为新合同 B1 结果的唯一机读权威。
- **退役树关系**：L2 先于收尾提交前完成 47 路径精确退役（owner 修订批准 `52afeaa7…`，非递归 `/bin/rm --`，删除未暂存至 closeout），保留三份 M1-P0 仍消费输入 `v25/gate/{commands_m1,contract_inventory_m1,scenarios_m1}.json`；同 tree 双 seed 在已退役树上实跑，误依赖即 fail-closed。收尾唯一本地提交=55 路径=47 删除+8 新增/更新（新 gate、新 manifest、catalog pin 迁移单行 import、README、conformance matrix、deviation ledger、本 Result、S §7 注记）；`v25/` 子树新增文件均在 include 集。
- **SQL 与阶段边界**：SQL_LOAD_ORDER=**N/A**（无新增 SQL）；无 PG、无 L3、无真实 provider（`not_run`，有意阶段边界）；A2/A3/A4 只作冻结引用不重跑；旧合同 FULL1 FAILED、旧 `b1_execution_plan.json` 的 `b1_acceptance=false` 保持历史语义，与新 receipt 分属两合同域，无证书迁绑。
- **状态**：B1_PASS_NEW_CONTRACT 成立；**M1 仍 INCOMPLETE**（B1 通过 ≠ M1 完成，B2/B3/C1–C5/G 各自 L2 冻结门与 G 收口仍待）。S 的 §7 注记为经两路 Oracle 裁决的 report-only 例外（标注后 S 全文 SHA-256 `26bd560df02d3a0305a54e857c84bd19c163124d9bec3556790b92ca8df6348c`，前 8,593 字节=签署字节）；gate/manifest/冻结计划保持测试字节，post-PASS 树上不重跑 gate。push 未授权。

执行序列、逐命令 exit/秒数与证据 SHA 见[conformance matrix](../reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md) 2026-11-25 节；偏差/裁决/保留逐项见[deviation ledger](../reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md) 2026-11-25 节。


**2026-11-26 B2 新合同收尾补充（只追加，不改上表与历史行）。** B2（wire/process 合同）按[v25 M1-B2 wire/process 合同实施与验收计划](v25-m1-b2-wire-process-plan-2026-11-25.md)（含 §3.7.2 E5 阻断裁决与 untitled-69DFC4 第二次日期化修订）以同 tree 双 seed 冻结 L2 通过：唯一 L2 receipt `prompt-exports/v25-b2-e5-l2-20261126-01/receipt.json`，SHA-256 `f31ca3be959dd47562e0150a0c7b729079f9978804215b761ae50c9a1765635a`，`b2_acceptance=true`／exit 0／243.2s（≤1,800s）；候选 build record `126af0b5…`、候选 manifest `ed35636a…`、候选绑定 lifecycle receipt `903ad27d…`（RSS `proc_pid_rusage` 双 PID 峰 16.3MiB）；每 seed 完整执行 107 回放+五族+12 native+3 mutant×6 检出；四次身份快照全等（HEAD `2a345259…`）、双 seed 语义摘要相等；evidence 45.2MiB logical／47.5MiB allocated ≤512MiB 双口径；WIP 链 `e2dd713c→217088a→b7641a4→637ed15→2a345259→closeout`，`Cargo.lock` `4fb7b146…` 全链不变；`B2_PASS_NEW_CONTRACT` 成立；**M1 仍 INCOMPLETE（B3/C1–C5/G 各自 L2 冻结门与 G 收口仍待）**；SQL_LOAD_ORDER=N/A（无新增 SQL）；无 PG、无真实 provider（有意阶段边界）；push 未授权。执行序列、逐命令 exit/秒数与证据 SHA 见[conformance matrix](../reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md) 2026-11-26 节；偏差/裁决/保全逐项见[deviation ledger](../reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md) 2026-11-26 节。



**2026-11-28 B3 registry/launcher 收尾补充（只追加，不改上表与历史行）。** B3 按[registry/launcher 实施与验收计划](v25-m1-b3-registry-launcher-plan-2026-11-27.md)（冻结 SHA-256 `92bcacbf7b0aed6eea42012252ad087c831ff2c91f29dd53e55d2db3dd11dff9`；该计划文件本身按批准保持未跟踪）以同 tree 双 seed 冻结 L2 通过：唯一 receipt `prompt-exports/v25-m1-b3-closeout-20261128-03/receipt.json`，SHA-256 `97e0168acbd75b08c292e4792ba9ca0f79929b10f45c5e89924a9a5e5aac89a5`，`b3_acceptance=true`。候选链 `77fe5541→0ba00d5→23d6240→closeout`；receipt `source_control.commit=23d624013bb3d628768836c384abbd22d035a3bd`；candidate manifest `7af88ba3a951d6ddfb0567fa9b201a5966e98615c47c42909a2e9a76a62b7b02`；build record `8fc4be9f9d7ae18355cd993fef80581e549ddb9a51604e5a81d1a487fe72ef11`；lifecycle receipt `bad40e21d8e2243b4d5bb013d3eabbcb925482d433324bd08e856006bb2e77eb`；component L2 receipts `e10dd6549b2f79a118c9359c1b948a37ba7ab2048c140594f71d5e7e5467356d`/`e41ce4183ced2ccdf6719eb6be7f5b07b788664a97580f54abcb369150a2198a`（均保持非 acceptance）；owner-ruled regression `8640f5f3603b3206ea80425d6fdbae775e26488c10e2f95468a3b6c553412295`。双 seed stable digest `b7b6243610405e0c3837ecbe5eece4b69c40e1c97507d48d9b7a367dcd6f9e97`；四次身份快照全等；evidence logical bytes 862333≤512MiB；max fixture lifetime RSS 13371096 bytes≤1GiB；SQL_LOAD_ORDER=N/A；无 PG/真实 provider/网络/DB/PG18；`B3_PASS_NEW_CONTRACT` 成立，**M1 仍 INCOMPLETE**；push 未授权。
