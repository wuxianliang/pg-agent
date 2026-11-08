# v25 M0 baseline — 执行记录

日期：2026-11-07（执行并收尾于2026-11-08）。状态：**M0 COMPLETE**（最终runner exit0；历史checkpoint与失败轮次保留如下）。工作分支 `v25/m0-baseline`，B-M4 为 `c1456908e3617a2e5382fbcb1bd681800269a9c3`。

## 初始 W0 checkpoint（历史，非当前完整范围）

W0：证据写入与 poison、环境清洗、源码身份、历史 receipt 核对、私有 PG fixture、runner 骨架。新增 `anchors.py` 与 `fixture.py` 为 W0 的专职模块（DEV-M0-6），不修改 v24。开发脚本的十一组检查全部实跑通过：results、environment、secrets、evidence、manifest、historical、fixture、fixture_faults、command_contracts、output_poison、process_cleanup。子集 runner 返回 2、receipt `incomplete`、`milestone_acceptance=false`；这不是 M0 完成证明。

- 历史两份 M4 receipt 的 SHA-256、34 条 command/argv/exit、源码 before/after 均复核一致。哈希：`49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48`、`60c56002d41e14bae1224d3e45d0550c41ecf3e8fdb8a1f01a8ae3376d4b68da`。
- 私有 PG 实测 `server_version_num=180004`、4 个 LOGIN；owner 线程、单一 fixture 所有权、正文异常后的环境恢复与逆序清理已验证。未使用共享 PGDATA 或 PATH 中的 PG17 管理程序。
- Python/macOS OS guard 实测：有监听器的 IPv4 loopback 连接拒绝、监听端 0 accept，Python 后代同样拒绝；私有 Unix echo 正控成功。**六语言 L3、IPv6 及真实 PG socket guard 正控尚未验收。**
- TypeScript 的 esbuild + `type_check: not_performed` 与“不 push”已由用户明确批准，无需再次审批。此处没有声称 TS 制品已构建。

## W8 停步点与 R13 解阻证据

历史 checkpoint runner：`prompt-exports/v25-m0-checkpoint-20261107-final/acceptance-receipt.json`。实际执行 W0-baseline exit0（11组）→ W8-preflight exit2，随后停止；`errors=[]`、`status=incomplete`、`milestone_acceptance=false`、继承命令执行数0。receipt SHA-256 为 `4b05dfa5dba99e9f0fd8481bf7325e51c67a3440888ea241a3e26d889fe407db`；源码 before/after/current aggregate 均为 `e8489894ad4d841bebae14b4627d79b995f83a04c0d5347d9ed7dd0fcacf11fa`。三次初始前置探针和失败日志均保留，未覆盖。

R13 获用户批准后，只读盘点发现旧候选实际缺少25个归档，不只是 `ureq`。受控预取使用固定 crates.io URL、隔离 `CARGO_HOME` 和 lock checksum；未联网解析、更新、build/test，未修改全局 Cargo 配置。加入任意精度 `bigdecimal 0.4.11` 后，新候选冻结为125个外部包，lock SHA-256 为 `fa331244dccc99a1a31627fc9e51068d478161e88d337e8403c7619f4e0825b8`。新增6个归档也按新 lock 校验。

当前正式证据为 `prompt-exports/v25-m0-w8-preflight-20261107-06/`：干净缓存、OS 拒网、稳定 Rust 1.96.0 下，零依赖 build、候选 generate-lockfile、`fetch --locked --offline`、`build --locked --offline` 全部 exit 0，新 lock 与冻结文件逐字节一致；工具身份（含显式 esbuild 0.28.2）通过。36个 Python↔Rust Decimal 差分 case 全部通过，覆盖 context=28、HalfEven 运算、HalfUp/1e-12、正负 tie、负零、字符串格式和 InvalidOperation。`preflight-result.json` SHA-256 为 `7c7f29ad4c4cc72d7537c52d739fcd03072f93826f0ac55556a37ca8ad590177`。

这只解除 Cargo 缓存和 Decimal 候选阻塞，**不是完整 W8 或 M0 通过**：六语言制品/attestation、跨语言 guard、W7、W3–W11 的其余验收仍须完成。新 lock 不是 M1 Cargo.lock，未建 `v25/rust/`。

## Oracle reconciliation

2/2 lane 完成：L1 `claude-opus-5-5`、L2 `gpt-6.1-sol-xhigh`，无失败 lane。该轮仅裁决候选依赖，不是 M0 验收。以下逐项处置包含单 lane 主张。

| 主张 | 来源 | 核查证据 | 处置 |
|---|---|---|---|
| 在仓库外探针、稳定 1.96.0、精确版本，先选型再证伪 | L1/L2 | 设计 §3.2、Q2；03 零依赖构建实跑 | accepted |
| Tokio current-thread，不启用 rt-multi-thread | L1/L2 | 设计 owner 模型；候选 features 未启用多线程 | accepted |
| Tokio 增加 macros | L1 | 探针不用宏，未形成合同需求 | rejected |
| tokio-postgres 0.7.18/runtime/serde-json，PG Unix/NoTls | L1/L2 | 本地 Cargo.toml 的实际 feature；设计连接边界 | accepted |
| 0.7.18 缺闭包时可试 0.7.17 | L1 | 尚未遇到 PG client 版本本身的失败 | unresolved |
| serde_json arbitrary_precision 必需但不能替代三套 codec | L1/L2 | journal/J 数值域差异见计划 §2.4 | accepted |
| float_roundtrip 或 unbounded_depth 的最终 feature 取舍 | L1 vs L2 | 尚未生成 W4 数值/深度向量；探针暂用 L2 子集 | unresolved |
| sha2 0.11.0 是直接候选 | L1/L2 | 本地版本存在，03 lock 可解析 | accepted |
| 必须只有一份 sha2，否则阻塞 | L1 | 不同依赖 API 版本可合法共存，数量本身不是字节合同 | rejected |
| tokio-postgres 可能要求缺缓存的 sha2 0.10 | L1 | 03 lock 成功，未在该处阻塞；fetch 首个缺口为 ureq | unresolved |
| ureq3 阻塞 client 只在 detached transport，不阻塞 owner | L1/L2 | 设计执行任务边界；尚未编译 API/运行慢 transport，仅候选 | accepted |
| ureq 关闭 redirect、自动重试、env proxy，保留 deadline/TLS验证/原 bytes | L1/L2 | `deepseek.py` transport/body 合同；本地 ureq Cargo.toml 可关闭 gzip，行为未验收 | accepted |
| ureq3.3 + rustls0.23.40/ring、根证书闭包必须实际缓存 | L1/L2 | 03 fetch 明确失败；证书验证不能关闭 | accepted |
| native-tls 作为具名修订后的备选 | L1 | 未实跑该闭包，也未形成信任根等价证据 | unresolved |
| rustix fs/process 优于直接新增 nix/libc；传递 libc 可保留 | L1/L2 | 本地 crate/feature 存在；仅候选，无生产 unsafe 接入 | accepted |
| num-bigint 自建 Decimal 可直接承担 pricing | L1 | `v15/provider/pricing.py:94` 实际用了 quantize；L1 自己的前置不满足 | rejected |
| 十进制候选不足，整体应保持 UNVERIFIED | L2 | pricing 的 Decimal 上下文、ROUND_HALF_UP、1e-12 与 str 合同尚无 Rust 证据 | accepted |
| pricing 是半偶舍入 | L1 | pricing.py:94 明确 ROUND_HALF_UP | rejected |
| 固定 +08 可替代时区库 | L1 | pricing.py:48–62 接受一般 aware datetime/ZoneInfo，无“仅1992以后”输入限制 | rejected |
| offline lock/fetch/build 缺一步不算完整，缺缓存不得联网补 | L1/L2 | 计划 §4.9/§10；03 fetch 实测 exit101 | accepted |
| 编译真实 API、原fd flock/进程组、TLS/JSONB；缓存checksum/MSRV审计 | L1/L2 | 当前只完成 lock，未到编译；完整声明留待 W8 | accepted |
| 慢 transport/取消/零自动重试与 Decimal 向量需单独行为验收 | L1/L2 | 编译本身不能证明行为；未运行 | accepted |
| 不含十进制子集成功不能替代 W8 完整验收 | L2 | 当前 runner 永不把子集记 M0 complete | accepted |

## 初始 checkpoint 未实施范围（历史，现已实施）

W1 全调用面、W2 全合同、W3 capture/normalize、W4 vectors、W5 104/3,168 与 SIGKILL、W6 delta、W7 LOGIN 时钟矩阵、W9 real-entry 全审计、W10 测量、W11 完整 runner/回归均未完成。W8 仅前置探针。未把源码推断、静态 JSON 或旧 receipt 冒充这些项的实测。

没有新 SQL，SQL_LOAD_ORDER：N/A。未改 v24，未执行当前 19 条继承回归/M4 34 条，未生成任何“通过”的 canonical/delta 向量。

## Oracle reconciliation — checkpoint 代码 review

1/2 lane 完成：L2 `gpt-6.1-sol-xhigh`；L1 `claude-opus-5-5` 因 provider 配额 403 失败，无代码审查结论。没有将该轮写为双 lane 通过，没有追加重审。本表记录完成 lane 的全部 findings，逐条按当前源码核对后修复。

| 发现 | 来源 | 复核与修复证据 | 处置 |
|---|---|---|---|
| 原始 JSON 的 password/resume_token 等键漏扫 | L2 | 补全秘密键原bytes正则与JSON解析；含转义键及全部秘密键的负例通过 | accepted |
| bounded stdout/stderr 扫描命中未poison store | L2 | 调用传store，命中先poison；子进程poison向runner传播，禁止后续证据写入；output_poison通过 | accepted |
| PG版本查询异常未保证close | L2 | closing包装，失败查询FakeConnection断言close；实际启动探针失败清理通过 | accepted |
| rmtree异常会遗漏lock.release并覆盖主异常 | L2 | 嵌套finally释放、状态FAILED、主异常保留；fixture_faults通过 | accepted |
| 顶层超时SIGKILL不能清理子session | L2 | cancellation_scope先通知并展开上下文，顶层grace大于内部；真实嵌套子组超时后pid不存在 | accepted |
| Cargo任意错误都误判缓存缺失，report状态不一致 | L2 | 仅明确offline缺包返回UNVERIFIED，其余FAIL；report从Result取状态；feature/checksum/权限/manifest负例通过 | accepted |
| commands格式未封闭、字段类型/ID未校验 | L2 | 封闭键集、类型、profile、ID、dependencies验证；缺字段/未知字段/路径ID/错类型负例通过 | accepted |

代码review只涉及当前checkpoint，不能替代完整M0验收。顶层runner仍为骨架；完整跨语言取消与所有场景合同仍待W11。

## Capacity measurement

以下均来自最终`v25-m0-acceptance-20261108-05/W10-*/measurement-report.json`，13组全部PASS。每组seed=0/1/25，各5 warmup+30 measured；总计1365次，其中195 warmup、1170 measured。median/p95为三个seed各自统计的最小–最大值（毫秒），不是跨seed混合分位数；p95用nearest-rank。RSS为独立测量子进程峰值的最大值（MiB）。RPC为每measured sample调用数，P/V/H为每sample的进程spawn/provider/host请求数；逻辑RPC字节是该workload的90个measured sample总量。setup/audit不计入业务RPC区间，restart包含owner重建，single-final包含start；blocked/manual的其余scope仍会执行正常业务，故不把这些组误解为全部无外呼。

| workload | median ms范围 | p95 ms范围 | 峰值RSS MiB | RPC/sample | P/V/H每sample | 逻辑RPC字节 |
|---|---:|---:|---:|---:|---:|---:|
| single-final | 42.741–43.383 | 43.787–49.023 | 47.02 | 7 | 0/1/0 | 439768 |
| tool-batch | 155.028–155.323 | 157.405–162.283 | 49.78 | 33 | 3/2/0 | 7834716 |
| no-io | 25.636–25.714 | 27.035–29.069 | 45.88 | 5 | 0/0/0 | 388685 |
| finished-restart | 25.883–25.990 | 29.024–29.545 | 46.11 | 4 | 0/0/0 | 166935 |
| fair-1-blocked | 2.249–2.268 | 2.390–2.461 | 45.88 | 2 | 0/0/0 | 218486 |
| fair-3-blocked | 36.031–36.148 | 36.615–41.221 | 45.95 | 31 | 0/2/0 | 2486862 |
| fair-16-blocked | 106.268–106.720 | 108.032–121.778 | 46.25 | 213 | 0/15/0 | 16521413 |
| fair-1-manual | 3.613–3.619 | 3.817–4.292 | 45.88 | 6 | 0/0/0 | 664770 |
| fair-3-manual | 37.110–37.659 | 40.296–42.239 | 45.94 | 39 | 0/2/0 | 3376676 |
| fair-16-manual | 107.641–107.999 | 112.654–131.680 | 46.27 | 221 | 0/15/0 | 17390426 |
| fair-1-mixed | 107.903–108.716 | 114.667–119.224 | 49.72 | 20 | 2/1/2 | 4559663 |
| fair-3-mixed | 113.139–114.735 | 124.983–133.439 | 49.78 | 86 | 2/1/2 | 11803721 |
| fair-16-mixed | 649.662–655.511 | 680.168–748.572 | 49.95 | 1690 | 12/6/12 | 198869454 |

1170个measured sample合计212130 RPC、264721575逻辑RPC字节；journal 23310次append/23411520字节；backend stdin/stdout/stderr为269640/91800/0字节，provider body合计546120字节。1710次spawn全部成功，4050次fake-provider请求，1440次host请求全部成功。逐RPC名称的延迟、逻辑字节、吞吐、状态、不变量和guard profile SHA保留在各组报告及原样本，不用总数代替逐项校验。所有provider均为fake，不调用真实provider。

首轮旧容量数据及-04数字均保留在私有证据，未用于此表。以上仅是当前机器与冻结Python实现的基线，不设性能阈值、不声称Rust性能收益；不将自动运行墙钟换算成人工人天。

## 初始恢复与提交边界（历史，缓存/Decimal已解除）

先补齐**离线可用的完整归档闭包**或完成具名等价配方审查，再在全新证据目录重跑 W8；十进制候选必须有现有 pricing 的 quantize、舍入、异常与字符串等价证据。缓存补齐后才能继续剩余工作。不得借源码目录、虚拟构建、子集或放宽 feature 标准绕过失败。

上述checkpoint曾按计划§10停步；R13/R14批准后已恢复完整实施。W0不是单独milestone，不拆完成提交。当前仅在完整M0 receipt通过后创建单个本地提交，不push。19–23人天仍是原人工工作量估计；自动验收墙钟不等同人天，不以程序运行时长声称人工投入。

## 2026-11-08 最终收尾进展（验收前历史）

W0–W11均已实施；完整采集五场景×三seed×双次比较、11个破坏负控、原bytes poison及13个测量入口小样本通过。额外独立回归实跑19/19，当次嵌套M4 34/34，before/after/current32文件一致。该准备检查保存在 `prompt-exports/v25-m0-review-inherited-01/`，不替代最终runner当次回归。

Oracle最终代码审查2/2 lane返回；逐项主张、分歧、复核证据与处置见 [审查记录](v25-m0-final-review-2026-11-08.md)。发现的源码问题均按原合同修复，不带缺陷收口：真实内部调用/registry/UI SQL采集，journal摘要/完整性，schema限定归一化，编码前秘密扫描，实际OS guard，独立必需命令集合，日志SHA引用，准确测量区间/不变量，fixture与子进程失败清理，冻结lock字节/Decimal闭包。进一步补足真实mixed host/business与monotonic采样。

历史失败保留：`-01` W0–W11均通过且1365样本齐，进入继承回归时 `/var` 符号链接拒绝；修复resolved临时根后准备回归全绿。`-02` 因Oracle审查发现而受控中止，未作为通过证据。`-03` 在W8的新Decimal冻结检查因漏导入ROOT而fail-stop，未进入测量；该导入已修复。最终仍须全新目录完整重跑。当前状态继续为INCOMPLETE。

`-04`完整执行27项主检查均通过，13 workload的1365样本齐全；18条继承命令通过，第19条嵌套M4的首项UI gate在scope teardown触发`c_scopes_close_order`：`closed_at`比`close_requested_at`早25.914ms。该轮fail-stop，receipt保持INCOMPLETE/exit1；源码before=after=`d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`。没有改写旧证据、重试失败命令来拼接complete，亦未修改v24或放宽约束。独立完整继承链在新私有PG目录和同一源码上19/19通过，嵌套M4 34/34通过。随后窄范围macOS `timed`统一日志查到同一秒的`settimeofday`成功记录：系统时间回拨85.897088ms，与跨事务scope时间反转吻合。私有诊断保存于`prompt-exports/v25-m0-clock-diagnostic-20261108-02/`；未修改OS时钟配置、v24、测试或约束。将该轮归为已确证的环境墙钟回拨，不将失败receipt改成通过；仍要求新目录完整M0重跑通过。

## 最终验收 Result（2026-11-08）

**M0 COMPLETE**。最终完整runner在全新`prompt-exports/v25-m0-acceptance-20261108-05/`退出0；`status=complete`、`milestone_acceptance=true`，27/27主检查均`verified`，19/19继承命令退出0，当次嵌套M4 34/34通过，`errors=[]`、`unverified=[]`。未从失败轮次拼接结果。

| 工件 / 身份 | 最终值 |
|---|---|
| acceptance receipt | `prompt-exports/v25-m0-acceptance-20261108-05/acceptance-receipt.json` |
| receipt SHA-256 | `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599` |
| B-M4 / Python fallback | `c1456908e3617a2e5382fbcb1bd681800269a9c3` |
| source before=after=current（585文件） | `d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3` |
| 当次M4 receipt SHA-256 | `a8eca711e89535945be15c34cf1c7b2d43404075f220667ec927d585801a7b31` |
| M4冻结32文件 | before=after=current；完整34条逐项passed |
| 验收后完整开发检查 | `prompt-exports/v25-m0-final-development-20261108-01/test-baseline.json`；exit0，无timeout |
| 开发检查证据SHA-256 | `08b076a9635f042aa489154d6b4cf27478ffe0dc1f78d3dac642a28c1b8288f5` |
| 环境墙钟回拨诊断SHA-256 | `d4243e5bc38be2832907109cdf2bc17b4071124d87b40ee0b9317a3dcde85404` |

| 工作项 | 当次结果与证据（均在最终目录内） |
|---|---|
| W0 | PASS：11组检查；历史M4双receipt/身份、私有PG、失败清理与证据poison |
| W1/W2 | PASS：完整调用面、3527场景目录与合同清单；`W1-call-surface.json`/`W2-contracts.json` |
| W3 | PASS：五场景×三seed×双采集归一化，完整物理边界与负控；`W3-capture.json` |
| W4 | PASS：v5共31向量文件，三codec/provider/history/pricing；验收后开发检查再次生成验证 |
| W5 | PASS：104/3168独立枚举与链摘要；六个真实SIGKILL py→py窗口；`W5-oracle.json`/`W5-crash.json` |
| W6 | PASS：六个具名delta真实观测与精确Rust目标；`W6-deltas.json` |
| W7 | PASS：九reader LOGIN/ACL/foreign/malformed、时钟、事务IDLE、零dispatch负控；`W7-clock.json` |
| W8 | PASS：125包冻结lock字节与checksum、离线lock/fetch/build、36个Decimal差分、六语言四operation/attestation/OS guard；三个`W8-*.json`日志 |
| W9 | PASS：四真实入口缺key且provider/DB/目录零创建；`W9-real-entry.json` |
| W10 | PASS：13×3×35样本全部完成且语义不变量通过；13份measurement-report与上表容量数据 |
| W11 | PASS：精确27项集合、子集不可complete、日志SHA引用、源码稳定；19继承命令及当次M4全部通过 |

证据全树目录0700/文件0600、无symlink权限违规；私有证据与二进制不进入Git。公开向量数据秘密扫描零命中；源码中的测试key是显式synthetic fixture，不含真实凭据。`git diff --exit-code B-M4 -- v24`为0，`v25/rust/`不存在，SQL_LOAD_ORDER=N/A。

收尾仅更新manifest外README/review/matrix/ledger，未更改设计、两份计划或已验收源码。Oracle最终review 2/2已逐条处置，完整库存见[最终审查记录](v25-m0-final-review-2026-11-08.md)。六个生产差异仍是M1目标，DEV-M0-5负零差异仍须M1前具名修订；M0通过不代表这些生产语义已修复，也不代表Rust pump已实现。M1–M3未开始。按用户授权只创建单个本地`v25:` milestone commit，不push。
