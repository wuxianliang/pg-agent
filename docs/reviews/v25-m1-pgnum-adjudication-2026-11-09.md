# M1-ADJ-PGNUM-20261109：PG numeric 来源与批准身份裁决

日期：2026-11-09。状态：**规范裁决已登记；P0 BLOCKED，M1 INCOMPLETE**。本文件是 DEV-M1-1 的日期化扩展，须进入未来 M1 source manifest 的规范输入。它规定后续施工，不声称 codec、raw driver、v6、validator 或 P0 已通过。没有新增 SQL 或产品接线；不授权迁移、提交或推送。

**Oracle reconciliation**：2 条 lane 中 1 条完成：L2 `gpt-6.1-sol-xhigh`；L1 `claude-opus-5-5` 因 `provider_error: The provider stream ended before reporting completion` 失败。以下采用完成 lane 并逐项核实，不宣称双 lane 一致。L2 输出开头重复 Summary/标题，精确重复内容合并，没有将截断的重复 Current-state 表作为独立主张。完整导出保留于 `prompt-exports/oracle-plan-2026-11-09-073004-new-chat-88316c-453b.md`，SHA-256 `58ae4b5a005b4acaf42917d61ecc838e63b5db9a0a4cf0bfef2b8d1380006343`；group `3D6F34A7-C193-4E8B-953B-5A9CD7C2E576`，L2 chat `new-chat-oracle-2-A041D5`。

## 1. 观察、结论与修订关系

[调查记录](../analysis/v25-m1-p0-pg-identity-investigation-2026-11-09.md) 包含真实私有 PG18.4 的 19 个词法 case、6 条 public install 生命周期和原始证据 SHA `a8ebee00a9c74e2dc41337a043fe514d7f37892f220ab7c252e103a0098da014`。它是合成 fixture，不是生产批准目录调查。调查I来自提交manifest/常量，未读回host_scope_installs；只观察adapter/match_pin阶段，未采集reason或运行match_tool。source 588文件aggregate是规范修改前的历史快照，不是当前候选身份。

观察：SQL `canonical_json=jsonb::text`；slot SHA、SQL 重算 SHA、实际 pin SHA 和 slot descriptor text SHA 相同。Python helper 的 float 输出不能复现 PG 的指数展开、负零和 display scale。DB reader 解码还会丢失 scale/十进制精度或改变类别：`1e16` 读回 int，`1.2300` 读回 float 后变 `1.23`，长小数读回 binary64 后发生精度损失。

真实 pin 的 O/R（原输入/reader 输入）×H/P（helper 摘要/PG 摘要）矩阵显示：`1`、`1.0`、`1.25` 四格接受；`-0.0`、`1e16` 的 O+H 在 pin 匹配拒绝、O+P 在构造拒绝，但 R+H/R+P 接受；`1e-5` 四格均拒绝。不能把 helper 自洽内存匹配当实际 pin 资格，也不能把原输入构造失败推断为所有 reader-derived 批准都不可达。

**裁决：采用“独立 PG 精确表示＋独立 Python 语义视图＋旧批准兼容门禁”。** 本文件取代 M1 计划 §3.6 中 DEV-M1-1 仅限负零的范围，并补足总设计 §3.4 的 PG 数值来源合同；其余已裁合同保持。旧规范正文及2026-11-08编制时状态作为历史保留，遇本案数值来源/准入条款冲突以本文件为准。

v24、M0 manifests、v5、原六条 delta rules、normalizer、历史 M0 Result/receipt 和旧 P0 探针/证据均保全。新目标进入 v6。**不得增加 D-PGNUM、全局 ignore、双摘要匹配或以本修订扩大/缩小既有有效批准项的运行行为。** 新 codec 能计算 pin 摘要不等于获得批准资格。

旧拒绝变新接受、必需旧接受变新拒绝、原拒绝 reason/阶段改变，或 journal/request/provider bytes 变化时，阻断依赖链；不归入本修订或六 delta。只有逐批准项兼容证明才能排除第七差异，不能仅靠“编码修订”名称免责。

## 2. 三 codec 与来源边界

| 域 | 数值合同 | 禁止行为 |
|---|---|---|
| PG exact | 从实际来源 JSON bytes 取得 numeric token；保存精确十进制值、指数与结果 scale | 先转 binary64；默认 Decimal normalize；JSONB 数值相等替代身份 |
| Python canonical | 整数保持精确整数；含点/指数词法按冻结 Python 解码成 binary64，再按其格式编码 | PG exact 值直接进入 journal/request/provider；修改全局解码语义 |
| compact J | 保持 safe integer、无 float、重复键/负零等严格词法及 Unicode 规则 | 将 PG 宽整数/小数接受域推广到 J |

原始 `1.2300` 与 Python loads/dumps 后的 `1.23` 为不同来源。Python 内存输入先生成已验证的 Python canonical bytes，再将这些实际发送 bytes 解释成 PG 数字；不得展开 float 的完整二进制精确值冒充发送值。PG 原始 text/token 身份计算不经过 Python float；供业务使用的语义视图则独立按旧 reader 对**实际返回 token**的解码行为产生，不能从原 manifest 输入推导它。

不同词法可能产生相同 PG bytes（`1e2` / `100`），相同数值可能有不同 PG bytes（`1` / `1.0`）；只比较目标域完整 bytes，不做 Unicode 或数值归一化。

## 3. PG 数值算法与域

PG exact 使用独立不可变十进制节点，保存符号、数字、指数、结果 scale 和来源绑定；不复用业务 float 节点。规范算法：分离整数/小数位和指数，不做固定精度舍入；移动小数点，结果 scale 按 `max(小数位数−指数,0)` 计算；规范整数前导零、保留结果 scale 所需尾零；零去负号但保留 scale；输出普通十进制而非科学记数。

必须得到 `1.2300→1.2300`、`1.00e2→100`、`1.00e-2→0.0100`、`0e-3→0.000`、`-0.0→0.0`。这是目标算法，**不冒充完整 PG18.4 parser 接受域已证明**。

后续必须核对固定 PG18.4 源码及实际行为：unconstrained numeric 的131072位整数、16383位小数边界，正负边界、最小非零量级、边界外、极端指数、零、下溢/舍入及错误 SQLSTATE。若实测与算法假设不同即停步修订，不能自行截断、归一化或因为数值为零便绕过 parser 限制。PG exact 不套 binary64/J 上限；Python 默认整数转字符串位数限制不得缩小 PG codec，旧 reader 是否受其影响另外记录。NUMERIC-DOMAIN 必须含大写 `E`、显式 `+` 指数；NONNUMERIC-LIMITS 分别冻结 Python 默认4300位及 `PYTHONINTMAXSTRDIGITS`/运行时 override 的实际配置、边界和失败阶段。Rust 不得放宽对应 Python/J 入口限制，也不得把该限制套到独立 PG exact 域。

指数、scale、输出长度先受检运算再分配，禁止先展开再判断。合同内深度的解析、遍历、编码和释放均不得递归栈溢出。数值输出 B 字节的时间/空间为 O(B)，对象排序另计。资源不足是基础设施/验收阻塞，不伪装成预期 descriptor 拒绝。

固定 UTF-8 server/client encoding，Unicode/转义、代理项和 `\u0000` 按真实 PG JSONB 行为；非法来源及 SQLSTATE另立负例。PG NUL/Unicode 拒绝不能反向收紧 journal/legacy reader。v2 既有 depth16、PG bytes16384、schema 限额保持；不倒灌成 legacy v1/通用 PG codec 新限额，原入口限额仍有效。19 个调查 case 不证明以上完整域。

## 4. 原始 DB 来源能力前置

目标：在现有 `tokio-postgres 0.7.18` 结果列的 `FromSql` 边界，使用不可变 `RawJsonbSnapshot` 保存原 JSONB wire bytes；验证 wire version 前缀，再处理 UTF-8 JSON text。保存同一响应中 descriptor token 的位置与精确 PG bytes，语义视图和身份视图共享同次响应来源，不混用另一 reader 的值。

**不增加 SQL、reader RPC、第三产品连接或未经批准的依赖/feature。** `serde_json::Value` 或 `arbitrary_precision` 名称本身不证明来源保全；原 bytes 始终保留，解析辅助必须实测。不得通过语义视图重新编码来补缺失来源。

源码核对观察：缓存 `postgres-types 0.2.14/src/serde_json_1.rs:25` 的 FromSql 接收 raw bytes，JSONB 检查首字节=1后调用 serde from_slice；`tokio-postgres 0.7.18/src/row.rs:169` 的 try_get 泛型允许 FromSql。**这只证明源码扩展点存在，未编译/运行 Rust raw snapshot 探针。** 后续必须证明同一 reader envelope 可在浮点解码前捕获，嵌套 descriptor bytes 等于 fixture 独立 `descriptor::text`，版本/截断/取消负控和依赖图均通过；失败提出具名 driver 调整，不加临时查询补救。

snapshot 不是执行资格；仍需原事务完成并确认两连接 IDLE。取消、响应截断、来源缺失丢弃未完成 snapshot，按原 Poisoned/停止规则处理，不恢复外呼资格、不重试发送。

## 5. registry 精确准入

定义 A=独立批准来源的捕获 descriptor，D=原声明 descriptor digest；H(A)=冻结 helper bytes；N(A)=先经已验证 Python bytes 再经 PG codec 的 bytes；P=当前 reader 原始 JSONB 提取的精确 descriptor bytes；S(P)=旧 reader 的 Python 语义视图；I=原五字段 install identity。

M1 准入须同时满足：

1. 批准来源已捕获、不可变，不以当前 pin 替换 A；I 按原 lookup 规则一致，不增加别名/归一化。
2. 原构造器对 `(A,D)` 接受，原 registry 对同一 I、S(P)、实际 pin digest 接受；保留 match_pin/match_tool 各自的 key/协议检查、阶段和拒绝顺序，不能统一成更宽或更窄的方法。
3. **`H(A) = N(A) = P` 全字节相同。**
4. **`D = SHA256(H(A)) = SHA256(N(A)) = SHA256(P) = 实际 pin digest`。** hash 仅索引/完整性，不能代替全字节判断。

A 只能来自 bootstrap/replace_registry 已验证的独立批准快照：在匹配当前 pin **之前**冻结 revision、完整来源 bytes 与 digest，并绑定到不可变 registry revision。批准快照与 `RawJsonbSnapshot` 使用不同类型；生产数据流不得存在 P→A 的构造路径。负控须检出内部复制当前 pin、伪造 revision/digest、匹配前后修改快照。reader-derived A 仅允许调用者独立提供并批准该快照，不允许运行时从当前 pin 合成批准。该机制是未来 M1 的来源绑定要求，不宣称现有业务目录已完成审计。

不新增 A 与 manifest 内 descriptor 的包含关系检查；原五字段中的 manifest digest 继续按原 lookup 合同匹配。若要收紧该关系，另立具名修订，不能混入本次 numeric 修订。

后续 Rust validator 必须针对捕获 A 和当前 P 验证，不能只消费离线表的“旧接受”布尔值；冻结 Python 原实现作差分 oracle。

| 情况 | 结果 |
|---|---|
| 相容旧批准项 | 原 SHA 继续使用，不生成替代身份 |
| `1e-5` 新 PG 摘要正确但旧匹配拒绝 | 仍拒绝；不扩大旧批准集合 |
| `-0.0` / `1e16` 的原输入批准不相容 | 阻断该项；不能替换为读回 A |
| reader-derived A 有独立来源绑定，原本有效 | 作为独立批准输入验证，可以接受；不能只贴“独立”标签 |
| 只有当前 pin、缺 A 或精确 P | 证明不足，阻断，不用 pin 自我批准 |
| 数值相等但 bytes 不同 / hash 不符 | 拒绝，不尝试另一摘要 |
| 有 float | 不作为统一拒绝理由 |

相同五字段的多个候选不能并存，仍按 ambiguous key 拒绝。真实业务目录未扫描，不宣称全部生产项已分类。必需基线的旧有效项被阻断则整体验收仍阻塞，不得删场景或改负例凑通过。

保持旧拒绝 reason/阶段。调查脚本只捕获接受/构造拒绝/pin拒绝阶段，**未采集 reason**；以下名称为冻结 `registry.py:437/464` 的源码推断：O+H 的 `-0.0`、`1e16` 为 `descriptor_mismatch`，`1e-5` H 路径为 `descriptor_digest_mismatch`。PG 摘要加原输入的构造拒绝也须保持。未来 gate 必须实际捕获 `AdapterNotFound.reason` 和稳定分类的构造拒绝码，不能把这些推断当已观察证据，也不写入未分类异常自由文本。证明不足内部诊断可用 `approval_source_unproven`、`pin_exact_source_missing`、`pg_identity_incompatible`、`pin_digest_integrity_error`、`install_identity_mismatch`，**不自动形成新增 IPC/domain error**。新增诊断不得掩盖已有正常拒绝。

## 6. 重新批准边界

M1 只定义/测试身份拒绝，不执行重新批准或迁移。后续显式工作才可批准精确新 manifest bytes、受控新 version、对应 manifest digest 和新 install identity，通过 public install 建立新 slot/pin。不能只换 descriptor hash、自动生成 version、改旧 slot/pin/journal 或增摘要别名。制品/adapter 未变则保留其摘要，不伪造制品变化。旧在运行 pin 不静默指向新安装；本裁决不授权部署、切换或 Git 收口。

## 7. v6 与 gate 规格（待实施）

计划中的补充目录 canonical/journal/ipc/provider/registry/wire/deltas 保持；新增四类 case：`numeric_pair`、`approval_matrix`、`invalid_source`、`v5_applicability`。schema 对适用字段显式要求，不用普通 JSON number 承载身份元数据：原词法/完整 bytes 用无损表示，Python integer 用十进制串、binary64 用64位 pattern。

每类需绑定 case ID/codec/入口/来源、oracle/source identity；记录实际发送 bytes及SHA、raw PG wire payload/descriptor bytes/独立 SQL text及SHA/server version、Python语义视图 bytes/类别或解码失败、A/D/H/N/P/I、构造/匹配阶段/旧新结果/reason、非法 PG SQLSTATE，以及 v5原ID/文件SHA/精确替换字段。无适用字段由 schema 明确区分，不以缺字段掩盖缺证据。

| family | 必需内容 |
|---|---|
| SOURCE-CHAIN | raw lexeme、Python实际发送bytes、raw PG、旧语义视图分开；来源不能由展示值重建 |
| NUMERIC-DOMAIN | 正负指数/阈值邻值、整数/整数值float、负零、scale/指数抵消、长小数/尾零、宽整数、binary64次正规/最小正规/最大有限/溢出/丢精度 |
| PG-BOUNDARY | 整数位/scale最大、最小非零、正负和边界外、极端指数/零/下溢/parser错误/SQLSTATE；真实PG与固定源码独立核实 |
| IDENTITY-BYTES | 同数值不同bytes分开、不同词法同PG bytes可相同；数值相等不能代替身份 |
| APPROVAL-MATRIX | O/R×H/P，ApprovedAdapter/v1 ApprovedTool/match_pin/match_tool；旧有效正控、旧拒绝reason/阶段、来源缺失/替换/同五字段歧义 |
| SQL-LIFECYCLE | 保留6条真实public install链，增加scale/精度损失、旧有效readback等类别；不直接注入slot/pin |
| NONNUMERIC-LIMITS | Unicode/转义/NUL/代理项/重复键/极深/既有限额/资源失败，不误收紧其他域 |
| CODEC-ISOLATION | PG/Python/J分别验证；journal/request/provider保持原bytes |
| ZERO-CAPABILITY | backend/provider/launcher spawn=0，禁止网络IO=0，新增产品SQL/RPC/连接=0；fixture PG进程/私有socket另计 |
| DETECTOR-NEGATIVE | 丢scale/精度/类别、假raw来源、hash篡改、漏case、双摘要放行、绕旧拒绝的破坏均能检出 |

最低兼容集合固定为上述六个 token `1`、`1.0`、`-0.0`、`1e-5`、`1e16`、`1.25` 的 O/R×H/P **24格**：16接受、8拒绝；其中 `1/1.0/1.25` 各四格接受，`-0.0/1e16` 仅 R 两格接受，`1e-5` 四格拒绝。分别在 ApprovedAdapter、v1 ApprovedTool 及适用的 match_pin/match_tool 路径冻结原构造/匹配阶段和 reason；不适用的方法由 schema 显式说明，不能借此删掉适用路径。原调查只执行 adapter/match_pin，不声称 match_tool 已实测。新增 scale/精度/来源负控是此24格的并集，不取代它；必需旧有效项就是上述16个正控及后续已冻结适用集合，不能按新实现结果重新挑选。

seed 0/1/25 每个冻结4096个有限 binary64 bit patterns。固定 Python 环境的 `Random(seed).getrandbits(64)`，跳过非有限值并记录次数，至4096个；冻结完整pattern列表和实际期望bytes，重放以列表为准。每样本 scalar＋嵌套legacy descriptor，独立冻结Python和真实PG oracle。该4096是本裁决选定的测试profile，不是原有历史事实或完整性数学证明；随机不替代确定边界。

按[M1-ADJ-V5-COUNT-20261109](v25-m1-v5-count-adjudication-2026-11-09.md)，v5 的30个payload业务条目取自冻结原index.files，另加index.json完整性条目，共31个物理文件；逐项记录path/ID/SHA/size，不漏/重复/整例跳过。index仅作完整性来源，不携带业务case、codec目标或PG替换。分域标记原样适用、本修订仅PG目标替换或其他具名修订；PG替换列具体字段/旧新bytes和来源，不改Python/J。journal伪事件/IPC现状目标仍归V1/V2，不能借PGNUM统一豁免。30个payload业务适用性审计及index完整性绑定仍须实跑；计数澄清本身不构成通过。

后续文件：`v25/vectors/v6/pgnum-cases.schema.json`、`canonical/pg_numeric.json`、`registry/pg_numeric_identity.json`、`v5-applicability.json`；`v25/harness/m1_pgnum_gate.py`、必要负控 `v25/tests/test_m1_pgnum_gate.py`；原 M1 canonical/db/registry 模块。全部按未来 M1 manifest登记，本轮不创建占位文件/空通过 runner。

### 7.1 接入原14主命令（待实施）

不增加第15个 command ID。`commands_m1.required_case_ids`、`scenarios_m1` 和 `contract_inventory_m1` 必须以精确 case ID 交叉绑定§7十个 family、四类 schema、24格及seed列表；不能仅检查数量。文件表补入上述v6/gate文件和§8探针的 Cargo 源码/lock/build resource。

| 原 command ID | 本修订新增责任 |
|---|---|
| M1-PREFLIGHT | 规范/profile/来源/原始driver能力和P0 reference证据完整性 |
| M1-VECTORS | 四类schema、十family精确case集合、24格、seed、30 payload业务适用性映射＋index完整性绑定（共31物理文件） |
| M1-CONTRACTS | A2正式codec与B3 registry对全部适用numeric families的旧新差分 |
| M1-SQL | A4同次raw捕获、无新增产品SQL/RPC/连接、SQL-LIFECYCLE及实际install五字段比对 |
| M1-PRESERVATION | CODEC-ISOLATION及原Python/J/journal/request/provider bytes与冻结面保全 |
| M1-RUNNER-CONTRACT | 删除任一PGNUM family/case、必需证据或来源字段均失败的负控 |

其余8个command ID及职责保持；同一case可有多个执行责任，但完整性索引须唯一标识。新命令分发/validator/manifest/inventory须原子启用；未实施即INCOMPLETE，禁止空通过。

## 8. P0 解除与施工顺序

2026-11-09续裁：[M1-ADJ-ANCHOR-RECOVERY-20261109](v25-m1-anchor-recovery-adjudication-2026-11-09.md)明确缺历史receipt时可继续独立P0本地工作，但整体P0/A1须当前锚点保全通过；M1-PRESERVATION改用显式M1入口，原M0默认入口保持。新增锚点profile/校验器/测试/本规范及续裁均进入未来M1 source/inventory，不能用旧aggregate证明当前。

**消除前置循环。** 原依赖 P0→A1→A2/A4/B3 保持。P0显式允许一个隔离的临时 raw-driver能力探针构建：未来源码可登记在 `v25/tests/fixtures/pgnum_probe/{Cargo.toml,Cargo.lock,src/main.rs}`，复制到私有scratch构建；只使用已批准依赖版本/checksum/features及已准备离线缓存，独立冻结source/lock/toolchain/build identity。不创建或启用正式产品workspace、registry/runtime，不新增依赖/feature或联网下载。这是P0能力验证例外，不是提前完成A1。

P0阶段：登记本规范及新输入身份 → 隔离raw-driver探针 → v6 schema/inventory和PG边界/seed oracle冻结 → **Python/reference兼容validator与负控** → reference PGNUM前置及review → 登记P0。seed0/1/25各4096的scalar/嵌套Python与真PG来源、期望及24格/30 payload业务适用性＋index完整性绑定在P0冻结；P0不要求尚未获准施工的正式Rust codec/registry。

P0解除条件缺一不可：探针raw来源无float中转/无新增产品SQL或连接；v6全部矩阵、30 payload业务适用性及index完整性绑定（依M1-ADJ-V5-COUNT-20261109精确集合/schema/负控）；PG18.4范围/错误/Unicode/深度/seed reference差分；原registry双向reference兼容且 `1e-5`仍拒绝；reference负控可证伪；Python/J/journal/request/provider目标不变；原六delta及冻结材料保全；source/normative/oracle/vector/probe build resource身份完整且before=after；无skip/UNVERIFIED/缺证据/未裁差异。PGNUM前置不等于全部P0（32 IPC schema、V1/V2等仍须完成），更不等于M1验收。

P0通过后才开始A1；A2正式Rust codec、A4正式DB raw snapshot和B3正式registry逐一重放**同一完整冻结corpus**，包括所有seed和负控，产生真正Rust/旧Python/PG差分。最终M1对应14主命令全部通过才可验收；不得用P0 reference证据代替产品验证，亦不把产品验证反写成P0前置造成循环。

旧 `m1_preflight.py` 保留分类，观测到原8差异仍FAIL。新gate可证明修订已处理，但不覆盖旧receipt或声称原结果PASS。只有后续全部实测和review满足，才更新BLOCK-M1-PG-TEXT；新P0通过报告仍为 `milestone_acceptance=false`。

### 8.1 续裁的三项实施澄清（2026-11-09）

- 24格的16接受/8拒绝是**完整构造→匹配链终态**，不要求每个constructor呈相同比例，不得把原匹配拒绝提前到构造。v1 ApprovedTool独立构造只证明该阶段，不能装进仅接受v2 tools的ApprovedPlugin冒充全链。
- 独立reader-approved正控先在参考生命周期取得R，测试批准方冻结A/D/来源bytes/revision后结束参考fixture；新目标fixture用相同完整manifest bytes及安装摘要输入安装，实际reader核对五字段I，才匹配目标P。两fixture串行；目标P不回流A，不增加manifest descriptor包含检查。这是合成批准fixture，不是生产迁移。
- PG直接token的exact成功不蕴含旧Python reader成功。超过当前Python整数转换限制时，PG exact可成功、Python语义视图按旧行为失败；明确来源域/失败阶段，而非任意skip或runtime准入。Python来源先遵守冻结限制与binary64转换；默认/override分别记录，禁止临时关限制凑通过。

三项来自完成的L2续裁，源码与既有三codec/registry边界相符，均accepted为实施规范，实际能力仍待后续探针/corpus验证；本轮无L1共识，完整对账见续裁§5。

## 9. 逐项裁决对账

| 主张 | 来源 | 核对证据与处置 | disposition |
|---|---|---|---|
| 扩展DEV-M1-1，采用PG精确＋Python视图＋旧批准门禁；当前不解P0 | L2 | 19词法/6生命周期；计划停步条款；§1/8落实 | accepted |
| SQL pin摘要权威为PG，helper不能替代 | L2 | canonical_json源码、slot表达式和6条真实SHA断言 | accepted |
| reader可能改变类型/scale/精度 | L2 | 1e16、1.2300、长小数实测 | accepted |
| 保留registry各方法检查范围/拒绝顺序，不重构为统一宽口 | L2 | match_pin/match_tool源码不同；§5 | accepted |
| v2拒绝不能证明legacy不可达，default是闭集 | L2 | schema/descriptor/registry源码及原P0负控 | accepted |
| 六delta/v5/normalizer/历史结果保全，双向行为门禁封第七差异 | L2 | 本轮不改保护路径，§1/5门禁 | accepted |
| 三codec按实际来源分离，Python bytes先于PG解释 | L2 | raw lexeme与Python转换调查不同；§2 | accepted |
| PG独立十进制/scale算法、不舍入/normalize | L2 | 19case已证常见例；§3为未来目标，完整域另证 | accepted |
| PG全范围、错误/极端指数/下溢完整语义已经足够确定 | L2给出目标及核实要求 | 本轮没有边界实测，标技术未证；不把131072/16383阈值说明当gate结果 | unresolved |
| 受检展开、O(B)、深度全路径无栈溢出 | L2 | §3作为实现要求，无实现通过主张 | accepted |
| Unicode/NUL、UTF8、v2限额不倒灌legacy | L2 | canonical/descriptor分域；§3矩阵待验 | accepted |
| raw FromSql snapshot，无额外查询/连接/依赖 | L2 | 缓存源码存在扩展点；§4采用方案 | accepted |
| 固定driver对同一reader完整保真能力 | L2明确要求探针 | 只有源码读证，无编译/运行探针；§4/8阻断 | unresolved |
| snapshot同响应绑定，取消/截断不重建/不给IO资格 | L2 | 延续原owner/事务约束；§4 | accepted |
| H(A)=N(A)=P与完整SHA链＋原构造/匹配＋五字段身份 | L2 | 四格真实pin结果支撑保守谓词，§5 | accepted |
| `1e-5`继续拒绝，reader-derived独立输入可证才接收 | L2 | 6生命周期四格；§5无自动O→R迁移 | accepted |
| 内部缺证诊断不新增IPC错误；必需旧有效项失败阻塞整体 | L2 | 原错误闭集与必需corpus；§5 | accepted |
| M1不迁移；后续新manifest/version/install显式审批 | L2 | 无DB改动，§6独立后续工作 | accepted |
| 四类schema及来源/字节/视图/批准/SQLSTATE字段 | L2 | §7明确待实施，不创建占位PASS | accepted |
| 必需矩阵含生命周期/域隔离/能力零IO，fixture能力另计 | L2 | §7列全，调查不冒充完整gate | accepted |
| seeds 0/1/25各4096 finite patterns双形状、冻结列表 | L2 | 新测试profile裁决非既有证据，§7保留成本/来源 | accepted |
| v5精确31集合/分域，不借PGNUM覆盖V1/V2 | L2 | 计划规定31文件，明确为文件条目而非31个全部case；§7。历史措辞的计数单位由[M1-ADJ-V5-COUNT-20261109](v25-m1-v5-count-adjudication-2026-11-09.md)澄清为30 payload＋index，不回写原历史验证。 | accepted |
| P0九类解除条件，旧探针FAIL历史保留 | L2 | §8，且注明其他P0合同仍未完成 | accepted |
| 本轮只登记规范/状态，后续才实现gate/runtime | L2 | 用户本轮调查/裁决范围，本文文件表和§8 | accepted |
| 若只有冻结M0索引则禁止改其历史行 | L2条件建议 | 实际README/matrix/ledger已有独立M1追加节；本轮只更新该节/追加链接，M0段保持 | accepted |
| 保全v24、旧探针/证据；无需存储迁移 | L2 | 本轮git保全检查；源码新增调查脚本而非runtime | accepted |
| 拒绝负零单修、float→Decimal/normalize、全局精确数 | L2 | 19case及三codec边界；§2/3 | accepted |
| 拒绝新digest直接放行、双摘要/JSONB=、全局禁float、pin自批 | L2 | 四格及byte身份；§5 | accepted |
| 拒绝额外SQL/第三连接、文档即解P0 | L2 | §4/8技术前置不可豁免 | accepted |
| L1任何工程赞成票或完成结论 | L1失败 | stream未完成，无可采纳完整答复；不计一致意见 | unresolved |

以上 accepted 的工程选择为规范要求；对应执行能力未证者仍受§8门禁，不因被采纳就视为测试通过。原导出、调查证据和历史P0结果均保留。SQL_LOAD_ORDER=N/A。

## 10. 一次有界静态复核对账（2026-11-09）

规范落盘后进行一次有界Oracle review，L1/L2均完成并给出Approve with fixes；它是对文档的静态复核，未运行gate，不追认为最初裁决的双lane共识。首次review因忽略目录导出的selection路径解析失败，在provider前中止；移除该selection后重试的是同一轮复核。以下据返回意见修订，不再重复review。

| 主张/发现 | 来源 | 处置与证据边界 | disposition |
|---|---|---|---|
| P0要求Rust探针/validator却先禁止A1，存在施工循环 | L1/L2 | §8及计划§6.1/6.2/9加入隔离临时probe例外；P0 reference与A2/A4/B3产品差分分期，完整corpus不减 | accepted |
| 新PGNUM没有接入原14 command/inventory | L1 | §7.1精确绑定6个原ID，十family/四schema/24格/seed/31文件，runner缺项负控；其余8个ID保持 | accepted |
| 必需旧有效集合不够明确 | L1 | §7冻结六token×四格=24，其中16接受/8拒绝；各适用入口分别验证；额外case取并集，不按新结果挑例 | accepted |
| 独立批准来源只靠标签，无机械边界 | L1 | §5定义匹配前bootstrap/replace_registry不可变快照revision/bytes/digest、独立类型及禁止P→A；伪造/复制/突变负控待实施 | accepted |
| M1不应顺带收紧manifest descriptor包含关系 | L1 | §5明确维持原lookup合同；额外收紧另立具名修订 | accepted |
| reason具体名称不是调查直接观察 | L1/L2 | §5与调查报告改为源码推断；未来gate采集稳定reason；原证据不重写 | accepted |
| 五字段I未从数据库reader实证 | L1 | §1/调查报告披露构造来源；§7.1 M1-SQL要求实际host_scope_installs比对，不新增产品SQL接口 | accepted |
| E/+指数、Python整数默认/override边界缺漏 | L1 | §3加入独立域profile与正负控；不放宽Python/J、不误限PG exact | accepted |
| 原计划负零条款和依赖表仍会误导施工 | L1 | 计划版本增PGNUM后缀；§3.6/3.13/5.3/5.4/6.1/6.2/9加明确修订指针，旧事实保留 | accepted |
| Oracle导出可能不可访问 | L1 | 实际worktree内文件存在且SHA与原导出一致；RepoPrompt返回logical `/Users/wxl/Projects/pg-agent/…`需按当前worktree映射，review selection不能索引忽略工件不等于文件丢失 | accepted |
| accepted规范与证据已通过应分开 | L1 | §9末及本节明确是目标要求；raw能力/边界/完整差分仍未证；原L1无完整答复保持unresolved | accepted |
| source aggregate不能继续声称等于当前规范 | L1 | 调查报告/§1注明修订前历史快照；后续冻结新candidate身份 | accepted |
| 调查assert受-O影响、私有helper/动态import耦合 | L1 | 披露普通invocation且禁止-O验收；保留实际执行源码/证据，不借调查脚本证明产品validator | accepted |

§10/11为历史对账和验证记录；其中31文件的当前执行口径见[M1-ADJ-V5-COUNT-20261109](v25-m1-v5-count-adjudication-2026-11-09.md)，不改变下述历史结果。

## 11. 本轮验证与未完成项

- 调查脚本普通模式exit0：19词法/6真实生命周期，完整SHA链；不是完整PGNUM gate。旧证据及原P0探针源码保留。
- `test_m1_preflight.py`本轮实跑exit0；只验证旧检测器正负控。
- `test_baseline.py`本轮实跑exit1：W0.results/environment/secrets/evidence/manifest通过，W0.historical因FileNotFoundError失败。两个冻结路径均已检查缺失：`/private/tmp/v24-m4-verify-20261106T1/acceptance-receipt.json`、`/private/tmp/v24-m4-fresh-20261107T011239Z/acceptance-receipt.json`。本轮不伪造/替换历史凭据、不放宽anchors校验，未宣称当前M0全绿；历史已验收结果不回写。
- 只修订规范与状态文档并保留调查脚本；raw Rust探针、v6、reference validator和正式产品均未实现/验收。P0 BLOCKED、M1 INCOMPLETE，无里程碑提交条件。
- 最终卫生检查见本轮执行结果：v24相对B-M4、旧gate/v5/normalizer/原fixture及runner相对HEAD均无修改，旧探针与原证据source身份一致；工作区未暂存/提交/推送。规范变更需要未来重新冻结candidate，不能复用旧aggregate为当前证明。
