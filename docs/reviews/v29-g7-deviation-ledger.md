# V29 同步 G7 deviation / scope ledger（G7-5 candidate）

> 本台账只登记当前实现与计划的偏离、环境处置和未覆盖范围。它不把 fixture 当 production，
> 不把历史失败当 PASS，也不替代独立 final Review。基线 `df1b811e`，日期 2026-12-30。

## 1. 实现与组合边界

| ID | 事项 | 当前处置与机器证据 | 状态 / 不得扩写 |
|---|---|---|---|
| D-G7-01 | G2 默认 session principal 形如 `v29t_…`，不是 native host envelope 所需 UUID | alias principal 没有 `session_user`/`principal_token` 认证来源；`_authoritative_identity()` 也用同一注入值过滤，不能据此宣称认证。I01 先关闭原 fixture binding，再插入 alias，故 open binding=1 且 `run_stream_ensure` 接受；effect/request_actor/attempt/fence/pin 仍来自真实 worker claim，native 重读验证 | **仅限一次性 qualification fixture**；单 open 是关闭原 binding 后形成，通用非 UUID principal 映射与 alias 认证均未交付 |
| D-G7-02 | `harness_bind_install_artifact` 写 v2 binding 表，但 G7 `host_execution_identity_get` 读取 legacy `harness_identity_get` install 列 | fresh v2 binding 必须 `committed` 并读回五项一致。legacy 保留不可变占位 `artifact_bytes_digest='aa'*32`，真实 artifact digest 只由 v2 binding 与 native approval/build 链证明；bootstrap 仅在一次性 scratch 的 `process_invoke` + 占位 digest + 三个 ID 全 NULL 前置下写 legacy build/approval/attestation/artifact_kind。native 重读的正是测试刚写的列，**不构成 controlled-writer 验证**；同 fixture 二次执行前置必失败 | **严格限域 compat provisioning**；占位 digest 不是 artifact 证明，统一生产 writer/v2→G7 自动绑定未交付 |
| D-G7-03 | 计划要求 RuntimeWorker 组合，而现有通用 G5H T2 默认并非 G7 RR host invoker | 使用 G2 T02 `SessionAPI + SqlDriver + RuntimeWorker.drive`：model→native host tool→final model；host root 自身 RR commit，Cordis settle 由 G2 driver 后续提交 | **G2 composition proved**；原子 G5H T1/T2 host composition、host receipt+settlement 单事务性未宣称 |
| D-G7-04 | migration 26 的 public host entry 仅授予 `v29_wasm_executor`；真实 G2 worker 使用 `v29_runtime` | 仅在 disposable scratch 中显式 `GRANT EXECUTE ON execute_host_step(bytea)/execute_step(bytea) TO v29_runtime`；普通 readonly 和私有 native 旁路仍 42501 | **deployment prerequisite**；无新 migration、无 production role 变更 |
| D-G7-05 | native 无独立 SQL 全局 root guest-entry 读口 | native refusal 强制显式整数 `entered=0`；missing/malformed/revoked 的 SQL preflight 必须无 `entered` 字段并标为 `sql_preflight_no_native`，不再用 `.get(...,0)` 冒充。另比较 frame/query/receipt/external 计数 | **已覆盖当前 zero-execution 判据**；未新增/伪造全局计数 ABI，committed counters 不单独证明 transient entry |
| D-G7-06 | worker terminal 会释放 pin，导致后续 policy 负例无法区分原因；旧 policy 已 drift 时 revoke 不是有效正例 | I01 分两阶段保持 run/pin active；version drift 后另发当前有效 policy，先执行成功再 revoke 并重试；最后恢复 final model | **测试时序与正例修正**；不是放宽 pin 或复活 released pin |

## 2. 构建与环境处置

| ID | 事项 | 处置与证据 | 状态 |
|---|---|---|---|
| D-G7-10 | 隔离 worktree 的 uv 子进程会丢失 UV_* | 顶层及子进程统一使用主 Python 3.12.11 和 `/Users/wxl/Projects/.repoprompt-worktrees/.v29-uvshim` PATH；实际值保存于 `/tmp/g7-5-environment.log` | closed environment setup |
| D-G7-11 | Cargo registry cache 缺包，offline 构建失败 | 从本机已解包 registry sources 恢复 188 个 locked directory-source packages；`CARGO_NET_OFFLINE=true` 全程，无网络 | closed；非生产代码变更 |
| D-G7-12 | 初版 vendor 路径使 resolver clean-build digest 不一致 | 以 registry-equivalent `registry/src/rsproxy…` 路径重建，使 remap 与原 pin 一致；`test_g5_resolver_pin.py` clean rebuild **122 checks** 通过，binary 仍为 `b9cb58e0…`，host differential 290/0 | **closed：真实 clean rebuild 已执行**，不是 pinned binary reuse 替代 |
| D-G7-13 | 当前 native 52 需要重新构建验证 | cargo metadata + release build 均 exit 0；保存 dylib `9a2ba5e4704eabc79ef22b0728ba0bc3ac11b430401d84b0626cb321bb580c58`、11,027,040 B；packaging `--fresh-target` 另得 `e29f0af0…`，source digest `1fda4ff1…` | closed；target 路径导致的 Mach-O 字节差异不混称同一 digest |
| D-G7-14 | initdb / WP5 build 遇 ENOSPC，且工具一度不能创建临时文件 | 保留失败日志；仅清理 disposable 中间物并保存 native dylib/hash，用户随后释放约 5.6 GiB；registry 与 firewall 续跑分别 155/221 通过 | closed environmental retry；失败次数不计入 PASS |
| D-G7-15 | G5 trust-chain 要求 WP3 staged bytes，G7/budget 使用 WP4 | 按各 gate 要求切换 scratch staging：WP3 trust-chain 133 通过后恢复 WP4；不改生产 package 或 frozen digest | closed staging |
| D-G7-16 | packaging/G6 live 遇到 Cargo target symlink | packaging 用内置 `--fresh-target`（56 通过）；G6 使用真实共享 scratch target（456 通过）；没有删除 symlink 检查 | closed environment setup |
| D-G7-17 | MoonBit core 与 capability 专用 fixture 在隔离树缺失 | 恢复 pinned MoonBit core toolchain、`g7-budget-artifact` 和 `g7-subtree-host`；multilang 2108 与 capability 246 通过 | closed；不涉及 MoonBit host |

### 保留的非通过历史日志

以下仅用于解释重跑，不进入最终通过计数：integrated 初次缺 fixture（not_run=4）、
`g7-5-a3-g5-executor-registry.log`（initdb ENOSPC）、
`g7-5-a3-g5-executor-trust-chain.log`（WP3 staging mismatch）、
`g7-5-a3-g5-executor-firewall.log`（WP5 ENOSPC）、
`g7-5-a3-g5-packaging-staging.log`（target symlink）、
G6 multilang/live 首次日志（MoonBit/target 缺失或 symlink）、
capability 首次日志（专用 fixture not_run）。最终矩阵只引用对应最终绿色 `-rerun`/最终日志。

## 3. 未覆盖、延期与禁止扩写

| ID | 范围 | 当前状态 |
|---|---|---|
| D-G7-20 | production activation / production policy 执行 | **not_run / not_claimed**；没有生产启用、生产写或生产凭据调用 |
| D-G7-21 | G7-X committed-intent 消费、ExternalObligation、V25 claim/boundary、post-commit continuation、恢复/补偿 | **not_run / not_claimed**；X01 仅证明同步截断 |
| D-G7-22 | 原子 G5H T1/T2 host composition、通用 Harness principal/install 自动适配 | **uncovered**；I01 仅 G2 worker composition + qualification fixture |
| D-G7-23 | MoonBit/JS/TS host world、原始 G6 A JS/TS 范围 | **not_run / not_claimed**；G6 B 的 MoonBit core 已跑，不能扩写为 host |
| D-G7-24 | full G2 Integrated、full G7、H1–H4 exit、A1/A2/B7 的其他独立轨道 | 保持各自历史状态；`v29/README.md` 已恢复 HEAD 原样，未触发其 A1 rebind 规则；bounded G7 不等于 full G7 |
| D-G7-25 | 独立 final Review（外部 Opus session） | **closed / GO**；0 blocker / 0 major，仅同步 G7 qualification，不扩大为 production 或 G7-X |
| D-G7-26 | commit / push | **milestone closeout**；全部测试和 Review 通过后按 AGENTS.md 提交并推送 |
| D-G7-27 | 手写执行计数与 `/tmp` 自指的独立可验证性 | 46 条普通 records + 1 个 detached receipt，按 command ID 固定 regex/JSON parser，与 record/final/manifest 三方比对；另以独立 invariant 强制普通 exit=0/not_run=0、integrated summary 一致、host admission cleanup=pass、dispatch fail/blocked=0、native/differential 与 record 全字段一致且 mismatches=0。显式 bundle 缺 root/log/receipt/artifact 均 NOT_RUN/2；普通 `test_host_import.py` 不读 `/tmp` | **closed evidence-gate**；不是 marker 子串或“两个错误值相等即通过” |
| D-G7-28a | validator false-PASS 变异对照 | 内存中分别注入 `checks=0 not_run=4`、`cleanup=fail`、dispatch `fail=1 blocked=0`、native version 漂移、components/mismatches 漂移；全部调用同一 invariant 并必须拒绝，输出仅 MUTATION_REJECTED，共 10/10，不改写 bundle | **closed**；validator 1030 checks / not_run=0 |
| D-G7-28b | detached receipt 对应关系与失败清理 | 强制 command_id、精确 argv、log 路径及 log/receipt 哈希一致；非 Git 的 CalledProcessError/OSError 均 NOT_RUN/2，无 traceback。capture 只在 exit=0/not_run=0 后 O_EXCL 写证，失败/解析失败/重复覆盖均不留下可误用证据 | **closed**；普通 host-import 168、缺 root 2、非 Git 2、重复 capture 1 且原证据哈希不变 |
| D-G7-28c | host-import 结果自指与 candidate 写集身份 | 普通 host-import 完成后由 `--capture-host-import` 外部捕获 exit/checks/not_run/log SHA，不计入普通 records；validator 再验 receipt、解析日志和 manifest 三方一致；同时校验 HEAD=df1b811e 与精确 7+1 写集，新增 validator 为第 8 个 digest-bound 输入脚本 | **closed**；普通 168、validator 1030，均 not_run=0；缺 root 实测 exit 2 |

## 4. 与冻结面的关系

- 未修改 G7-4 native/query 实现、migration 26/27/28、`v29/migrations.py`、worker、SQL loader 或历史 evidence。
- 未新增 migration；registry 仍是 G7={26,27,28}，unknown probe=29。
- 未启用 production/G7-X；未调用真实 provider/network。
- 未修改 G5/G6 的 core 合同、预算、golden 分母或语言范围。
- 最终 manifest 的 `not_run=[]` 只表示本切片要求的 A3/G5/G6/G7/integrated 命令均已执行，且显式 bundle 已完成独立校验；
  未提供 `G7_EVIDENCE_ROOT` 或可移交 bundle 时，validator 本身仍返回 NOT_RUN/2。
  上表 not_run/not_claimed 项仍是明确未覆盖范围。
