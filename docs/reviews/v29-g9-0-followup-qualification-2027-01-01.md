# V29 G9-0：异步多语言插件补证与范围裁决

2027-01-01 · [原 Gate §14](../plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md#14-f73faab2-重审和可派工切片) · [R2 实施计划](../plans/v29-g9-implementation-plan-2026-12-31.md) · **四项限域技术 GO，已通过独立合流复核；不是产品 PASS 或生产启用。**

## 1. 复核对象

基线 `2b9d8a9b8a0e915556e0cd9d5adebc21a7adcd0c`，仅在 `322dfadb` 后增加三份已评审文档。探针由四位单写者在忽略目录隔离构建，证据按候选、轮次、唯一 run 分开，目录 0700、文件 0600，排他追加；只读交接包另设只读权限。Git 不携带构建物、原始记录或凭据；须有对应私有材料才可复核。无产品 SQL、migration 或外呼。所有探针的 tracked diff 为空，SHA-256 `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`；不把其他工作线未跟踪文件算入来源。各探针另绑源码与完整输入。下文时间按上海时区。

**E3 交接包** `5190d5616b69814582d0fba50ffef3397ac1e1ef81ec513fe748aaf95a24d47f`，14,550 文件逐一核验。Wasmtime `52.0.1`，Rust host `1.99.1`，guest `1.102.0-nightly c82ce1563`、`wasm32-unknown-unknown`、wit-bindgen `0.64.1`、wasm-tools `1.264.0`，wasmparser/wit-parser `0.264.0`。仅 guest 以 z、单 codegen unit、LTO 重建。engine fingerprint `5a58a06a41e69af127c9273cc29dfa1dd2f8efd33fbbff97533948f2bca5dca0`（含测量前端）。host lock `012ce25e306efc98a63bc9f49643c50e076086a8b3f0285a58545109671dc667`，vendor inventory `336456168afc7d7dac5206e31d01f9f9c73307b26f4c0a7aaabba1b385c9cc8f`。离线 directory source 共 193 包，185 件另验本地原档，8 件只有索引校验和、解包树及逐文件摘要，其中 3 件与 G7 树交叉核验；不声称 193 个归档均在。

真实 WIT `2d19b45e9cd2b5c573d8d0875fafec8605b5a0bf6bff1562de2d321493884246`，独立 async `invoke/query`，导出 `step/bounce/relay/consume-future/consume-stream`，无 string 或 WASI I/O。两轮最终件均通过 targets，Rust A/B、C17、MoonBit 解码类型面 SHA-256 `eb60dea7af9ca9f512bfe67d47a2903da7bf718fd15f61bb43df4fd9aaf46f97`。**不是正式 admission surface digest**；同型更名的 world 从裸组件解码不可区分，必须把可信构建来源和声明同独立 expected WIT、实际类型及 artifact 一起验证，不能回填名称冒充实证。

## 2. 本次双轮结果

各工具均离线。两轮各自使用独立构建目录；E3 的 runner、stage、cancel 与语言辅助前端分别重新编译并只读链接对应轮独立 clean 的 Wasmtime 依赖，未再次从头编译这批不变的第三方依赖；PG 是两套全新 target、独立预编译和集群。仅回收本次预登记的 disposable 中间缓存并留证明。制品比较不做后处理。下表为本机运行入口或重算入口，非发布 CLI；精确命令、环境与每案输入输出摘要在对应私有索引中。

| 包 | 每轮分母及退出情况 | 两轮相同的产物或观察 |
|---|---|---|
| 0E | 原 19 + WIT 6 + link/type 6 + op4 32 + query 22 = 85 项；另引既有同步装载 5 项，106 个变异拒绝单列；复算及封包后每轮 22 次 query 重演 exit 0 | Rust A/B 各 58,082 B，原始 wasm、component、runner、预编译字节均分别相同。三种预链接拒绝摘要区分并跨轮一致。 |
| 0P | PostgreSQL 18.4，118/118 × 2，均 exit 0；95 项加 23 个真实 query 案；另每轮 50 个变异拒绝 | 原始整库 `e68d50a4d437dcc86068dfd69ab643022f28728c953b24c82b75b610bf6dd30b`，严格验签且逐字节相同，语义摘要 `c574472cc1423d7efec630575d4097ec8e547eea310f8262eef50da1facc978d`。 |
| 0C | 每轮 38 个真实组件案（含 14 query），54 个子命令 exit 0；另 2 个代次拒绝、26 个 core-only 及 2 个超限 trap 对照 | C17 8,538 B，`30143ba94a3857e13fa6a22bd0ea1d9c5fce814790bc7633aaa148c9d4fc85d0`。真实双向、WAIT 后取消、迟到 wake、同实例子分配器和句柄清理。 |
| 0M | 每轮 246 个命令 exit 0。紧凑轨 100 条 = **99 次小件执行 + 1 个独立历史编码反例**；另旧机制 94、打包拒绝 32、尺寸/结构 6 | MoonBit 原生手写 stackless callback，15,911 B，`bdbdd2cb6de8f753c896bb95ace905cdd86fd42e6076a54bda3039728a5538fb`。无独立 C/WAT guest，未改生成器。 |

```bash
# 仓库根；E3/P/C/M 为各自独立的实际运行或校验入口。需保有上述候选、原始目录与完整锁包。
export UV_OFFLINE=1 CARGO_NET_OFFLINE=true CLANG_NO_DEFAULT_CONFIG=1 PYTHONDONTWRITEBYTECODE=1
S=v29/.scratch/g9-0-followup
export G9_E_BUNDLE="$PWD/$S/engine/engine-20261231T234814-f641e250/bundle.json"
export G9_E_SHA256=5190d5616b69814582d0fba50ffef3397ac1e1ef81ec513fe748aaf95a24d47f
# E3 复核及真实 query 重演：新建 scratch 和证据，非 clean build，也非纯只读检查。
uv run --frozen python "$S/engine/e3/readback3.py"
# P/C/M 实际轮次执行入口；均须从本报告的原候选运行。
uv run --frozen python "$S/pg/typed-20261231T235401-3ef7ce/run_pg_probe.py" --round r1
uv run --frozen python "$S/pg/typed-20261231T235401-3ef7ce/run_pg_probe.py" --round r2
uv run --frozen python "$S/c17/review-v3-query/run_c17_probe.py"
uv run --frozen python "$S/moonbit/run_moonbit_probe.py"
```

每轮 0E 的 5 个同步对照是旧同步库 LOAD、smoke、两入口拒绝和同 PID 健康的读回，不是 E3 新跑的异步 PG。0C 的短 Rust B 只在同线程新代唤醒后推进，限 4 poll / 50 ms、总额 999,999 小于 interval 1,000,000；实测 2 polls、18,460 fuel、零 canonical WAIT。另保留仅调度 WAIT、业务 Pending→WAIT→resume 两路。错/退役 callback 由夹具注入，不称引擎主动投错。0M 大件 147,362 B，未定序对照有序列漂移；仅对锁定的五文件 27 个无副作用完整声明块做编译前排序，原序/定序逐项行为对比。此轨不抵小件资格。小件真 subtask cancel 后活 Store 中的迟到 wake 无重入，hard-cancel 仅证丢弃与资源回收。旧检查器在 65,536 B 验尺寸/段、65,537 B 拒绝；小件尚无产品声明，不能据此称准入。

### PG 观察与限制

| 观测 | r1 | r2 |
|---|---:|---:|
| A→PG→B→A 正例 PID / 顶层 xid（不同集群） | 16857 / 756 | 20640 / 756 |
| 无握手中断前真实切片（初始化/根/子） | 25 / 8 / 14 | 25 / 12 / 21 |
| 单 poll 最大值（上限 50 ms） | 15.417 ms | 4.038 ms |
| `pg_cancel_backend` 样本 / 最大延迟（上限 2 s） | 21 / 553 µs | 21 / 911 µs |
| 独立终止请求最大延迟 | 2,009 µs | 1,992 µs |
| 可回收分支临时栈分配 / 释放 | 142 / 142 | 142 / 142 |

仅同 backend 临时 fiber，分配峰值 4,194,304 B + guard 32,768 B，不声称实际触及字节峰值。guest 级 stackful、stack-switching 禁止。初始化/根/子以同代 leaf 唤醒、最外层 Pending、epoch 实耗和 Drop 对账；10k/5k/2.5k 及关闭切片差分。关闭时根/子仍有一次调度让出，但真实 fuel yield 为零。握手用放行锁、阶段键和实际阻塞者交叉核验；无握手样本不暂停驱动。op4 专用协议只认完整取消帧、单活跃身份一次消费和独立 ACK；普通错误、伪确认、重复及跨代请求不得多确认。静止 Pending、自唤醒、重复空 wake、永久互等单测。真实 future 一次完成/消费；容量一块的本地发送端接真实 `stream<u8>`，第二写 Pending，读粒度 1/3/7 分别读 7/3/2 次，均为 7 B、EOF 一次；实际读 1 B 后取消不解阻。无跨 Store 句柄主张。

C 在原生栈保护 PG 操作、复制错误与清理；普通 ERROR、57014、ProcDie 与二次错误隔离分开。真实 frame/query/audit/publish 锁等待核最短期限、外层先到、本地先到、用户取消与近同时。回滚后同 PID 非事务诊断与独立只读 observer 差分分列，未进入、已进入回滚和实际提交正对照分开。污染和 FATAL 由独立观察者证明旧进程消失、零发布及新 PID 健康；不依赖析构。两轮 `pg_ctl` 返回 0、postmaster 消失、根和 socket 移除、destroyed 均核实。这里的 scratch sentinel **不是 Cordis**，settlement/receipt 不适用。

## 3. 证据索引与纠错

下列是最终双轮机器结果 SHA-256，按 r1 / r2 顺序。只列不可逆标识，不发布原始材料。

| 包 | r1 | r2 |
|---|---|---|
| E | `09d77d34be010c9f5f2656bff0bc74cc0c4c3e92d9560d74e63646a893bfc189` | `1b09f0ee736f8b3cfd7ff1210ac4a93a01777353d67030789fb367a0c881d9d2` |
| P | `ec7f60525ece1cafe142c4117ed3a27f02b3f2ddb8ef3a0d392adc1fe230e8ea` | `db75f814ef4709e8382d4420d68f002933aac0630e060a88696b12963430a676` |
| C | `2b8fa96bc36e867d0df307e76f70a60611c841de15e171a7f92f4863ca8b5171` | `c12a8074e7b8b49e7ddc6e1c6fd3700f6106317d76c5ea416cfff56f674a34d2` |
| M | `e88d0a0f7f77c0eb7cedf3a47f83f7f478b528caef4e7560a446e0a52ce52198` | `03b197771a5847d9a6093cd1766169ead6aa780afb05bf3c49bfd43729d3b3a2` |

- 冻结 core resolver 在两处新目录从源码重建为 `b9cb58e09fae4a82d3fc7dbcb1e496cd1916da7c484b42bfdda17c28545fa507`；host `223f4365…aecb` 仅核既有对照。旧引擎 `92f0f5dc…dc5a5` 未改。原同步隔离构建 60 B 差异保留为 MISMATCH；固定 install_name 的独立对照两轮 `e5ed6645…5fa6c`，非原打包 `--fresh-target` 回归。旧 G5–G8 PASS、冻结字节和验收分母不变。
- 首轮 0P 关闭切片反证、普通错误伪 ACK、严格 C 即返失败、M 声明顺序漂移均保留。RepoPrompt Review `522B63DC` 要求逐例证据、真实唤醒代次、挂起取消和迟到反证。Oracle `38C700`、`9ABBFD`、`85926D`、`A32650` 分别限定修订；第一包不继承。E2 两轮 95/95 但整库相差 199 B（9 个 N_OSO 路径 135 B，签名页 64 B），不计通过。E3 仅构建期 `-oso_prefix .`，不剥签名。独立调查路由限额失败未计，换 Opus 调查 `69F7DAB0` 核实。
- `B31C9F` 要求完整 query 与资源上限，`231A5A` 限定双轨、新构建参数与独立手写 glue。E3 首次 query 结果误推断 `i32`，入场拒绝，未计成功；明确 `u8` 及增强双列失败取证后重新冻结并双跑。E3 独立 Review `8ED7F639`（E/C）与 `BAFC9F5D`（P/M），Claude Code Opus 1M Max，只读核两轮，限域接受。Lead 另核两代锁、全部最终摘要及六件实物类型面，复算 PG、C17、MoonBit 和 E3 查询，不把只读检查冒充第三轮 clean。

## 4. G9-S1 独立限定计划（已预冻结，尚未验收）

2027-01-01，RepoPrompt `builtin-review`，Codex CLI GPT-6.2 Sol Fast High，session `58C5402F-188A-4C0C-9EB7-37917CDE31BE`。合审绑定报告草稿 `6ffa9b45…c816ad`、四包八份结果及子证据，确认四项限域 GO；已按建议把 E3 重演入口单列。裁决记录摘要 `2550af33459ce771158d64872b26088fa7787ba2d206e7177f2eab75b0c63287`。私有范围清单 SHA-256 `7ba0248f3e96db1d66da4b93124f2d2f5996d4a3d014ca3dbecae928f2a15f8d`，只解锁 G9-1。产品矩阵、台账与 README 从首次产品交付切片起更新。

**不改变原 G9 分母。** 原目标为三语言 L1+L2+L3。已预冻结三语言 L1+L2，包括 C17↔Rust、C17↔MoonBit、Rust↔MoonBit 全方向及同语言对照；不排任何语言。W01–04、A01–10、B01–06、D01–05、R01–05 共 30 个向量，P1–P5、P7–P10 共 9 项，均须实跑；C01–08、P6 在原分母逐项保留 `NOT_RUN (scope-excluded)`。0 的结果不抵任何产品向量。只可在上述限定项及所有必测子项全绿后声明限定 PASS。

L3 具名阻断见 [R2 §6](../plans/v29-g9-implementation-plan-2026-12-31.md#6-g9-5-l3-子合同可独立评审)。独立 Investigate `D9195831`、Oracle `92AD15` 与源码交叉检查确认：B3 的 [真实 FFI](../../v29/exec/native/src/lib.rs#L1353-L1506) 固定初始代次，缺 OP20 与 OP21 之间可阻断桥接、独立批准原子消费与强制最终授权；B5 [检查回执](../../v29/exec/schema_v3.sql#L1067-L1104) 不能证明同 epoch 真实恢复、旧点回退与提交在途分类；C2 现有状态和预算不能证明真实受管独立外部补偿。5a 禁启，不改上游、不模拟。恢复 L3 须另交上述通用能力，核 B7 条件结算、历史与迟到，复验锁序、22 窗口及子例、两条完整轨迹和 C01–08，另立新候选重跑两轮。不能自动扩大本范围。

按 `C7D4A6`：1 仅在隔离 `async_native/contracts` 与 `async_resolver` 冻结准入，2 才安装执行集并测缺库、错库、缓存与升级；旧 control 不改。新路径不进入旧 `src`、`contracts`；Python 打包源摘要与原生构建输入分开核算，任一旧 pin 漂移停线。3 与 4 在 2 后并行；4 前重验 G2/G4/G5H、B7 实际消费和锁图。6 必须走真实 Worker→Cordis L2→L1、旧回归全量、两轮 clean 和独立复核。默认关闭、拒绝生产、不保留跨事务运行时资源。范围清单须在开工前冻结，6 原样绑定；变更即新候选与两轮复验。
