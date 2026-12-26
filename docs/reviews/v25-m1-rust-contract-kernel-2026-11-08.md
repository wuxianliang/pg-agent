# v25 M1 Rust 合同内核 — P0 停步记录

日期：2026-11-08。状态：**INCOMPLETE / P0 BLOCKED**。这是开工前置检查结果，不是完整 M1 Result 或 acceptance receipt。M1 Rust、两连接 readiness、six-delta、IPC/ticket、六语言链及 14+19/34 验收均未实施或运行。

## 实际执行与停步依据

按 [M1 计划](../plans/v25-m1-rust-contract-kernel-2026-11-08.md) §3.6 / M1-ADJ-01 开始核对 PG-text 及旧批准入口。该节要求：**“发现其他 PG 字节差异亦停步扩充修订。”** 当前 DEV-M1-1 明确描述负零，而真实 PG18.4 还存在指数格式差异。因而 P0 不冻结，不开始依赖此合同的 Rust workspace/DB/dispatch 实现；没有修改规范来把本次失败变成通过。

开工身份：`v25/m0-baseline@324ca7396b7f72ce5de8555766162bed618a630f`，parent `c1456908e3617a2e5382fbcb1bd681800269a9c3`，无 upstream。origin fetch 实际使用 gh-proxy URL，push 为 GitHub URL。工作区原有未跟踪 M1 计划及 critique 保留。stable Rust/Cargo 1.96.0 和 `/private/tmp/v25-m0-prepared-cargo-20261107-07` 已存在；仅检查身份/目录存在，未验证完整离线依赖闭包。

新增两个独立脚本：

- `v25/harness/m1_preflight.py`：私有 PG18 fixture、实际 OS 网络 guard、配对字节/摘要、legacy 构造及 pin 匹配、v2 拒绝域正负控、输入绑定与 source before/after。发现新增差异返回 FAIL/1；缺能力返回 UNVERIFIED/2；始终 `complete=false`、`milestone_acceptance=false`。
- `v25/tests/test_m1_preflight.py`：DB/网络无关的检测器正负控。漏行、重复 ID、输入数值类别替换、伪造 reachability、误归负零、摘要篡改均拒绝。该脚本 exit0 仅证明检测器，不代表 P0/M1 通过。

## 观测

12 个数值各运行 scalar 与 legacy descriptor 两种形状，共 24 组。真实 PostgreSQL `server_version_num=180004`；查询输入由 Python JSON 编码传入，事务完成后才读取下一组。表内仅列 scalar，descriptor 形状出现相同数值差异。

| 输入值 | Python helper 数值片段 | PG18.4 数值片段 | 分类 |
|---|---|---|---|
| `1` / `0` | `1` / `0` | `1` / `0` | 相同 |
| `1.0` / `0.0` | `1.0` / `0.0` | `1.0` / `0.0` | 相同，未混淆整数/浮点类别 |
| `-0.0` | `-0.0` | `0.0` | 已有 DEV-M1-1 范围，2 组 |
| `1.25` | `1.25` | `1.25` | 相同 |
| `1e-5` / `-1e-5` | `1e-05` / `-1e-05` | `0.00001` / `-0.00001` | 新增 PG-text 差异，4 组 |
| `1e16` / `-1e16` | `1e+16` / `-1e+16` | `10000000000000000` / `-10000000000000000` | 新增 PG-text 差异，4 组 |
| `9007199254740991` / `9007199254740993` | 原精确整数 | 原精确整数 | 相同 |

14 组相同，2 组仅负零，8 组新增差异。新差异具有不同 descriptor SHA，不能沿用旧摘要后声称同一批准项。

可达性结果：冻结 Python `ApprovedAdapter`、v1 `ApprovedTool` 构造接受 legacy `type:number` schema 的 default/enum 中的上述值；`ApprovedAdapterRegistry.match_pin` 与 `match_tool` 接受保持原 descriptor/**helper 来源摘要**的合成 pin。v2 有合法完整 descriptor 正控；default 被闭集拒绝（这是关键字闭集检查，不是浮点值域证明），float/unsafe integer enum 被拒绝，严格 parser 同样拒绝相关数值。不能用 v2 的拒绝推导 legacy 不可达。

另对 12 个 legacy descriptor 直接使用实际 PG 文本 SHA 构造、保留原 Python 输入：7 个相同域接受，5 个差异域（负零和四个指数值）被旧构造器拒绝。helper 自洽 pin 的接受**不能证明** PG 来源的生产 pin 会接受，也不能证明一个实际安装项已具备有效批准身份。本次未运行安装生命周期或确定既有业务批准项的摘要来源；差异本身已触发计划的无条件停步要求。

这里的 install identity/pin 是合成对象；没有执行安装 SQL、扫描现有业务批准目录、创建 backend 或证明制品可执行。只证明原批准构造/匹配入口可达，并非已发现真实生产批准项。SQL `40_interpreters.sql` 的 legacy provides 检查只要求 descriptor 为 object，slot 摘要通过 `canonical_json` 生成；本次未将该源码观察冒充生命周期实测。

## 证据与重跑

使用现有 Python 环境，未下载或同步依赖：

```bash
export UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv
export UV_NO_ENV_FILE=1 UV_NO_SYNC=1 UV_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
uv run python v25/tests/test_m1_preflight.py
uv run python v25/harness/m1_preflight.py \
  --evidence-dir prompt-exports/v25-m1-p0-pg-text-<fresh-id>
```

第二条当前应 exit1，且 `errors` 含 `P0_PG_TEXT_REVISION_REQUIRED:*`；仅凭 exit1 不能区分合同停步与探针错误，不能把预期停步记录成 P0 PASS。guard 的 Python parent/descendant IPv4 拒绝及 Unix 正控通过；PG child 只放行私有 PG Unix socket，DSN 经 stdin 传入，不进入 argv/env/evidence，异常只输出有界分类。此处不是完整 M1 IPv4/IPv6 或六语言 L123 证明。

保留开发轮次：

- `prompt-exports/v25-m1-p0-pg-text-20261108-01/`：检测器搭建失败，未取得 PG 配对，不作为合同证据。
- `prompt-exports/v25-m1-p0-pg-text-20261108-02/`：guarded child 错误继承 setup-only `sitecustomize`，失败；后续 child 改用仓库 PYTHONPATH。该轮证据未覆盖。
- `prompt-exports/v25-m1-p0-pg-text-20261108-03/p0-pg-text.json`：24 组真实配对、8 个具名错误，exit1。SHA-256 `a496a61e3b8b9b5a7e9356d455d58aa3eb809cb72d8350d00a2b171537078471`。source before=after，aggregate `050ab969b607b8444683c5b8810e8c233bbe5ad538755d4c2a8f73b5f4c0fa7e`；随后加强检测器输入绑定，故此轮不代表最终源码身份。

最终源码重跑：`prompt-exports/v25-m1-p0-pg-text-20261108-04/p0-pg-text.json`，SHA-256 `e17996aefa281409cdf3f4eee87345923131ef99037928d567a13842923e6288`。24 组，14 equal / 2 DEV-M1-1 / 8 additional；exit1、8 个 `P0_PG_TEXT_REVISION_REQUIRED:*`、unverified 为空，`complete=false`、`milestone_acceptance=false`。587 文件 source before=after：`1c3f0b73d748d2bcfc58fae41367d38864eb92304ed354e3342c0ba70dad69af`；这使用保留的 M0 展开规则作前置保全，**不是**尚未创建的 M1 source/build identity。计划 SHA 保持 `9568a80ed0a37dbe62245342560d1529b2ad156438ba2d41b460d11a9f4e7e43`。PG child 实际 profile SHA `93552ee35369bd3fb3566724dda2861b949e3e91488b56138eff3b426f1ce108`。

复核后 `test_m1_preflight.py` exit0、原 `test_baseline.py` exit0（W0/W2/W4/W9/W11 开发合同检查，不是重验历史 milestone）。`git diff --exit-code B-M4 -- v24`、旧 gate/vector/normalizer/common/fixture/guard/oracle/runner 保全检查及 `git diff --check` 均 exit0，v24 无新增未跟踪文件。原始证据目录/文件实查为 0700/0600，不是 M1 acceptance receipt；无真实 provider 调用。

## Oracle reconciliation

**Oracle reconciliation**：两条 lane 均完成（L1 `claude-opus-5-5`、L2 `gpt-6.1-sol-xhigh`），均为静态代码审查，没有执行测试，也没有批准新规范。以下逐项核对并处理，修正后只作上述实测，不进行第二次审查。

| 审查主张 | 来源 | 核对与处置 | disposition |
|---|---|---|---|
| §3.6 额外 PG-text 差异要求停步；未声称 M1 完成 | L1/L2 | 计划原文、8 个真实配对错误、complete=false | accepted |
| 合成可达性结论基本准确，不能冒充生产批准项 | L1/L2 | 文档明确限定 Python 构造与内存匹配，未运行 install 生命周期 | accepted |
| 子进程缺依赖错误被误记 FAIL | L1/L2 | 新增稳定 class→exit2→Unverified 的传播及负控；未知错误仍 FAIL | accepted |
| cancellation 被 ContractError 捕获 | L1 | 父/child 优先重抛 Cancelled；负控确认不写普通结果 | accepted |
| 所有 guard/fixture 错误均应 UNVERIFIED | L1 | 缺 OS guard、缺 PG18、磁盘不足为 UNVERIFIED；canary 实际接受禁用 IO 或 fixture 指向 TCP 是已观察政策违反，保留 FAIL | rejected |
| malformed rows 的 KeyError/TypeError 无稳定结果 | L1 | evaluate 封装为 p0_rows_malformed，run 捕获解析/结构错误；补缺字段负控 | accepted |
| reachability 不能记录拒绝 | L1 | 每个 legacy 阶段保存 accepted bool 与稳定 reason；可记录 upstream/registry 拒绝，保留其他配对 | accepted |
| 仅 differing-and-reachable 才阻塞额外 PG-text 差异 | L1 建议 | 与 §3.6 无条件停步不符；新增负控证明不可达标记不会放行额外字节差异 | rejected |
| helper-digest 自洽 pin 不能证明 PG-origin pin 接受 | L1 | 补测实际 PG SHA＋原输入构造，5 拒绝/7 接受；文档限定，不推断生产摘要来源 | accepted |
| 生产 pin 摘要来源与完整身份迁移尚未证明 | L1 | 未执行生产安装生命周期，保留为下一次具名修订/迁移证据要求；不声称关闭此不确定性 | unresolved |
| 硬编码 IO 计数与无条件 next_step 不应当观测 | L1 | 删除计数；标为探针不含外部执行，只有具名差异才写修订 next_step | accepted |
| SecretDetected 分支在当前 try 不可达 | L1 | 删除死分支；实际 EvidenceStore.write 仍扫描并在失败时 poison | accepted |
| default 拒绝是关键字闭集而非数值域证明 | L1 | 保留其闭集对照用途并明确描述；浮点结论另由 enum/parser 得到 | accepted |
| legacy 以 integer schema 承载 fractional 值削弱含义 | L1 | 改为 legacy 合法 type:number schema；不改变 v2 integer enum 负控 | accepted |
| unused raw、间接 codec import | L1 | 删除未用变量，测试直接导入冻结 canonical 模块 | accepted |
| 缺状态传播/缺字段负控 | L1/L2 | 新增 guard 缺失/违反、fixture 缺失/TCP、取消、child 缺依赖/清洗、malformed 行测试，exit0 | accepted |
| -03 与最新 hardening 源码不一致 | L1 | 保留历史记录；最终 -04 重跑 24 组，source before=after，当前源码和证据对应 | accepted |

## 必须先完成的具名修订

建议扩充 DEV-M1-1 的 PG 数值身份范围，提交 Oracle 裁决，而不直接增加第七运行时 delta：

1. 明确实际 PG numeric 展开/scale 语义，而非只消除负零；增加正负指数、转换阈值、次正规、极值、零与精确整数配对。
2. 保全 v5、M0 manifests 和原六条 delta rules；将目标字节及旧批准入口证据另版固定到 v6。
3. 对会改变 descriptor 字节/摘要的旧批准项拒绝 Rust 准入；具名定义重新批准/身份迁移路径。不得重算旧身份、双摘要择一或把 v2 拒绝当 legacy 安全证明。
4. 日期化更新获裁决的规范与失败断言后重新冻结 P0，再进入 workspace、readiness 与后续实现。

本记录不是上述修订的批准，也没有冻结不完整的 IPC/inventory/v6 或启用空 M1 runner。原 M0 Result/receipt 不改写；SQL_LOAD_ORDER=N/A。M1 未完成，按里程碑纪律不暂存、不提交、不推送。

## 后续调查与具名裁决（2026-11-09）

以上是2026-11-08历史停步记录，未回写旧结果。新增[调查](../analysis/v25-m1-p0-pg-identity-investigation-2026-11-09.md)实际执行19词法case及6条public install→slot→start pin链，确认PG摘要来源、读回scale/精度/类别损失和O/R×H/P真实匹配差异；不代表生产批准目录审计。

用户要求Oracle裁决后，已登记 [M1-ADJ-PGNUM-20261109](v25-m1-pgnum-adjudication-2026-11-09.md)：DEV-M1-1扩展至PG numeric来源/scale，Python/J语义隔离，原批准构造/匹配及完整bytes身份同时成立才准入，新codec不能使`1e-5`从拒绝变接受。Oracle L2完成、L1 stream失败；已逐项对账，不声称双lane一致。M1计划§9、总设计§8同步日期化追加；旧P0证据的计划SHA仍指修订前版本，旧8个FAIL保留。

**BLOCK-M1-PG-TEXT保持，P0尚未冻结。** 未来必须实跑raw JSONB driver能力、v6/schema/31文件适用性、完整数值/Unicode/错误/seed矩阵、registry双向兼容/域隔离及负控，再review解除；其他P0要求亦未完成。本轮未创建Rust runtime/v6占位或新通过receipt，未暂存/提交/推送。

同日有界静态复核后的施工顺序按完整裁决§8：P0使用已批准依赖的隔离临时raw-driver探针及Python/reference validator，不要求正式Rust产品先于P0；A2/A4/B3随后重放同一完整corpus，原14主命令按§7.1绑定。调查未采集具体reason、I未从install reader读回，这些不得当成已实证。检测器测试exit0；M0 baseline当次复查因两个冻结历史receipt缺失而exit1，详见完整裁决§11，不回写历史结果。

2026-11-09再续：用户授权后落实[M1锚点恢复裁决](v25-m1-anchor-recovery-adjudication-2026-11-09.md)，从主项目保全归档找回两个精确SHA原件及各34日志，原路径安全排他恢复、当前worktree另存私有副本；原baseline完整复跑exit0。新增M1显式锚点入口在最终修正后15检查/47负控exit0、before=after；见[独立Result和本批review对账](v25-m1-anchor-recovery-result-2026-11-09.md)。缺历史receipt已解决，不代表raw-driver或PGNUM/P0通过，原P0 8额外FAIL保持。当前仅historical_exact/pre-a1启用，正式M1未启动；未暂存/提交/推送。
