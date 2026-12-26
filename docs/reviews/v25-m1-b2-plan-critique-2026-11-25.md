# v25 M1 B2 wire/process 实施计划有界 critique — 2026-11-25

## 0. 范围、方法与总评

- 审查对象：`docs/plans/v25-m1-b2-wire-process-plan-2026-11-25.md`（248 行，以下简称“计划”）。审查时只读核得 W 分支为 `v25/m1-b1-closeout-2026-11-15`，HEAD 为 `e2dd713c973428e849f698a4bd7197f96995d1bb`，与计划一致。
- 对照材料：指定 kernel、D、S、总设计/总计划、B1 计划，以及 `prompt-exports/oracle-plan-2026-11-25-211244-v25-m1-b2-docs-plans-c1a2.md` 中 gpt-6.2-sol 的 Failed-partial lane（以下简称“半途草稿”）。半途草稿只用于发现遗漏，不当作超越代码和权威文档的依据。
- 方法：只读定点阅读、`git status`/`git rev-parse`/`git cat-file`、SHA-256 与 JSON 计数；未运行任何 gate/测试，未启动 PG/provider/子进程 fixture，未做 Git 写操作。本报告是唯一写入文件。
- 指定的 B1 critique 先例 `docs/reviews/v25-m1-b1-efficient-closeout-plan-critique-2026-11-24.md` 不在本 worktree，故按任务指定的 blocker/high/medium/nit 体例组织。
- **总评：不建议按当前文本直接冻结并进入 E0。** 计划的范围边界、B1 保全、v1/v2 基本语义和大部分实测引用可靠，但候选/L3 证据链存在时序 blocker；legacy 比较表示、完整 case 成员、父控有界性、创建阶段证明和 receipt schema 仍有会直接影响 PASS 有效性的 high 缺口。半途草稿的 fork/exec 细节不是必须照收的权威，但其创建边取证、tagged 投影、nested 成员展开和同候选 L3 绑定属于承重提醒。

## 1. Blocker

### B-01 — build-record 的产生顺序不闭合，且 L3 receipt 未绑定最终候选

- **计划位置**：§3.4（尤以 :100-102）、§3.6 :126、§6.1 E1–E5 :189-194、§6.2 :225-227、最终人工核证 :235。
- **问题**：
  1. `replay` 与两种 `controls` 都要求 `--build-record`，但 E-index 直到 E4 才安排 `prepare` 生成 build record；E2、E3 没有可消费记录的来源。若 E1 暗含开发用 prepare，计划也未定义该记录及其与 E4 正式候选的关系。
  2. E3 先执行并封印 lifecycle，E4 才做 WIP commit、正式 prepare 和候选冻结；L2 只接收一个 `--lifecycle-receipt` 路径。计划没有要求该 receipt 的 manifest/build/driver/fixture 身份等于 L2 候选，因而无法排除旧代码或另一构建的 L3 证据。
  3. :235 要求“双 seed 各有……lifecycle 见证”，与 `controls --scope lifecycle` 一次、L2 消费同一 receipt 以及 D §8 的“一次真子进程生命周期”不一致。
- **证据**：D :16 要求同一身份 manifest 的双 seed 各完整执行；D :84 把 B2 的 L3 定为一次真子进程生命周期。半途草稿 §3.1/§3.5 明确要求 L3 witness 与最终候选绑定，且“一次”不是每个 seed 各一次。
- **建议修正**：
  - 在 E1 明确定义开发用 build/build-record，供 E2 和预检使用；E4 正式 prepare 后，对最终候选完成必要 controls，并执行或重新封印 lifecycle，再进入 E5。
  - L2 必须验证 lifecycle receipt 的 `manifest_sha256`、build-record 路径+SHA、HEAD/source 身份、driver executable SHA、fixture/generator SHA、profile/case ID 与本次候选完全一致；把 receipt 路径+SHA 纳入四次身份快照，禁止仅凭路径或既存文件采纳。
  - 将最终人工核证改为：两个 seed 各有完整 L2 成员见证，并共同引用**同一候选的一次** L3 lifecycle receipt。

## 2. High

### H-01 — legacy v1 的比较表示未定义；直接复用 B1 `strict_json`/`typed_equal` 会破坏计划自己要求的 Python 域

- **计划位置**：§3.2 :74-79、§3.4 :104。
- **问题**：计划要求 v1 保留重复键最后值、历史浮点/大整数/常量和转义代理项，同时只说复用 `strict_json`/`typed_equal` 语义。若将 B1 `strict_json` 用于 v1 业务帧，会在业务 parser 前拒绝重复键和 NaN/Infinity；若用 `typed_equal` 直接比较浮点，`0.0` 与 `-0.0` 会合并，NaN 又无法与自身相等。控制 JSON 的 `allow_nan=False` 也不能直接承载这些 legacy 值。
- **证据**：`v25/harness/m1_b1_contracts.py:33-43` 拒重复控制键及非法常量，`:45-56` 最终用 `left == right`；`v24/host/line_json.py:112-151` 对 v1 使用普通 `json.loads` 和内层 object 校验。半途草稿 §3.4 的 tagged 投影正是为此而写，最终计划遗漏了它。
- **建议修正**：`strict_json` 仅用于控制信封和响应 schema，不用于 v1 业务 payload。为 v1 定义带标签的无损投影：字符串码点、整数精确十进制、浮点 binary64 位模式/固定 NaN 类别、bool/null 独立标签、object 键身份、数组顺序；duplicate-last-value 只在业务 parser 内发生。请求 bytes（含 LF）、长度和 SHA 另行精确比较，并加入 `0.0/-0.0`、NaN/±Infinity、大整数、重复键和代理项的配对用例。

### H-02 — “46 顶层 case”没有展开成完整可执行成员，若按现文本落 profile 会漏跑或无法调用 classifier

- **计划位置**：§2.3 :45、§3.5 :110-118、§4 `b2_build_profile.json` :162、§6.1 E2 :191。
- **问题**：
  - v2 的 19 个顶层 case 下实际有 **64 个 nested 子项**：`whitespace_corpus` 9、`invalid_corpus` 46、`frame.process.unknown_outcomes` 的 4 outcomes + 5 preflight。计划只明确展开前两类，遗漏后两类。
  - 计划把 ID 写成了 `frame.response.{...,process.unknown_outcomes}`；实际 ID 是 **`frame.process.unknown_outcomes`**。
  - 九个 `wire.v2.*` synthetic case 只有 raw hex/expected，没有直接给出 classifier 必需的 `operation` 和 `exit_code`；v1 四个 request case 的 fixed reservation 也只出现在 `input_id`/期望帧中。若没有独立的角色映射，就无法在不从 expected 反推输入的情况下双路执行。
- **证据**：`v25/vectors/v5/wire/v2.json:1`（上述 nested 行及 `wire.v2.*`）、`v25/vectors/v5/wire/v1.json:1`（`operation=...;fixed-reservation`）、`v24/host/line_json.py:164-189` 和 `:191-236` 的 builder/classifier 入参。半途草稿 §3.5 已逐项指出这些绑定义务。
- **建议修正**：在 profile 中逐 source pointer 展开全部 64 个子项，分开记录顶层完整性与实际执行成员；4 outcomes 绑定真实 process witness，5 preflight 绑定零 spawn/`bad_request`。为九个 `wire.v2.*` 明确批准 `operation/exit_code`，为 v1 request 从原始 `v24/b0/golden/frames_v1.json` 绑定 fixed reservation，禁止从 expected bytes 倒推。E2 的完成谓词应核精确子 ID/角色，而非只核 23+19+4。

### H-03 — PROCESS 负控与 fixture 合同不足以证明 D §8 的全分类

- **计划位置**：§3.3 :85-90、§3.4 :104、§3.5 PROCESS 三行 :116-118。
- **问题**：
  - PROCESS-LIMITS 只列 stdout 65,536/65,537 和 stdin 边界，未列真实 child 的 **stderr 16,384/16,385**，也未列“合法 stdout + stderr 超限不得 success”。
  - `frame.process.unknown_outcomes` 中的 `stderr_limit` 和 `abnormal_exit` 没有明确落到真进程见证；PROCESS-GROUP 只写“真 signal 后不进成功分类”，没有明确非 0/3 exit 携带伪 success 帧时的 `abnormal_exit` 断言。
  - fixture 仅被描述为 scratch 脚本+SHA。未定义各行为 ID、字节模板、readiness/启动门控、直属 child/PGID 登记和外部救援介入的判定。尤其 `process.stdout.65536` 的 expected 是 success；若只是输出任意 65,536B，最终只会得到 `bad_frame`，不能证明边界正控。
- **证据**：`v25/vectors/v5/wire/process.json:1` 的 limits/expected、`v25/vectors/v5/wire/v2.json:1` 的 outcomes、`v24/host/line_json.py:284-299`、D :84、kernel :748-750。半途草稿 §3.5 明确给出了 stderr 边界和合法帧填充要求。
- **建议修正**：增加 stderr 16,384/16,385 及组合负控、exit 7（或其他非 0/3）/signal 携带合法前缀的分类负控；65,536B 正控使用可验证的合法帧填充。冻结每类 fixture 的行为 ID、输入/输出模板、readiness 协议和 child/PGID 关系；生成器或模板身份入 manifest，实际脚本/executable SHA 入 build record。任何父控救援介入只能做安全收尾，不得补记生产 cleanup PASS。

### H-04 — “机械沿 B1”会继承无界父控，不符合 B2 的有限进程目标

- **计划位置**：§3.4 :95、§3.6 :128；§5 对 blocked spawn/后代 pipe 的风险行。
- **问题**：B2 gate 既是验收父控，也必须有界。当前计划没有排除 B1 `run_command` 的无界清理分支，也没有限制父控累计捕获输出。即使生产 `process_io` 正确，fixture/driver/reference 仍可能让 gate 自身无限等待或耗尽内存。
- **证据**：`v25/tests/test_b1_contract.py:1128-1157` 在 TERM/KILL 后调用无 timeout 的 `process.communicate()`；整个函数以 `communicate()` 聚合 stdout/stderr。`v24/host/process_io.py:168-171` 也有 `wait(timeout=5)` 后的无界 `wait()`，计划已正确禁止复制后者，却没有对 B1 父控作同样的具名排除。
- **建议修正**：明确“继承 B1 机械，但不继承无界 `communicate()`/`wait()`”。B2 父控为每条命令设置不可扩展绝对期限、有限增量 drain、独立有界清理窗口和 TERM→KILL→reap；输出 flooding、清理卡死、后代持 pipe、父中断和 reference 无响应均须有自测。父控超时与业务预期 timeout 分字段记录。

### H-05 — 创建阶段的 deadline 仍只是声明，缺少可证伪探针和 spawn 不确定终态

- **计划位置**：§3.2 :78、§3.3 :86-91、§5 :174、§6.1 E1 :190。
- **问题**：计划正确地把创建纳入 D，也保留了 `BLOCKED_B2_SPAWN_BOUND` 停步，但 E1 只列 process_group/rustix/reap/后代 pipe 的 API 探针，没有在生产创建边注入阻塞并证明 D 内停止、有限清理、无迟到 exec。`ProcessCompletion::Interrupted` 缺少 `SpawnUncertain`，使“创建调用已发起但目标映像是否执行未知”可能被误塞进 `NotStarted` 或普通 `IoFailure`。异步 `run_once` 也未说明 future 被 drop/runtime 关停时谁保有清理责任。
- **证据**：设计稿 :289 明确 deadline 涵盖创建；kernel :401、`:407-411` 要求创建至后代 pipe 有界。`v25/rust/crates/pump/src/types.rs:387-400` 已提供 `SendUncertain`。半途草稿 §3.3 的创建边取证和 `SpawnUncertain` 是承重提醒；其具体 fork/exec handshake 则不是既定权威。
- **建议修正**：E1 增加生产创建边故障注入，证明 D、清理和无迟到 exec；无法证明就停 `BLOCKED_B2_SPAWN_BOUND`，不必预先采纳 fork/exec。增加 `SpawnUncertain → SendUncertain`，只有确证未执行才能 `KnownNotSent`；保留真实 Code/Signal，非 0/3 映射 `Unknown(abnormal_exit)`，合法 `KnownError` 在 invocation 投影为 failure。明确 PGID 仍属本次尝试才可信号、leader reap 后不得凭旧 PGID 补杀，以及 supervisor/drop/shutdown 的有界清理责任。

### H-06 — receipt 仍不是可独立验证的 B2 合同，签署字节和 lifecycle 字段尤其不足

- **计划位置**：§3.1 :65-68、§3.6 :126、§4 manifest/profile :161-162。
- **问题**：计划只列少量 receipt delta，没有给出必需字段闭集和 validator 规则。`signature` 的 S/D 字节来源未写清；当前 S 已追加 §7，若复制 B1 的 current-file pin 会失败或误用非签署字节。B2 授权与 S 签署事实也没有明确分域。lifecycle receipt 除候选绑定外，还缺少证明一次生命周期和 RSS 预算所需的字段与测量口径。
- **证据**：D :31-44 定义公共 receipt 字段及 evidence 政策；`v25/tests/test_b1_contract.py:53-54` 固着签署 SHA，`:980-982` 从 `SIGNATURE_COMMIT` 读取签署字节。只读实测：`dc73fdf:...supersede...` 的 SHA-256 为 `6054ec3d…7476c8`，当前 S 为 `26bd560d…6348c`，二者不同。
- **建议修正**：
  - 明确从签署 commit 获取 S/D 原字节并核 SHA；保留 D 的七键签署信封，同时另设 `b2_authorization` 记录本计划冻结 SHA、OQ 裁决和当次 owner 批准，避免与 B1 单次授权混用。
  - 列出 B2 receipt 必需字段/类型及 B1-only 字段的剔除项，提供独立 validator；至少覆盖 build/lifecycle/result files、commands、精确 counts、双 seed memberships/digests、四次身份、cleanup、budget high-water、first_error 和 not_run。
  - lifecycle receipt 至少记录 fixture 身份、精确请求/响应 SHA、真实 exit/signal、双 EOF、直属 reap、group_gone、清理动作/期限、duration、fixture 峰值 RSS 的测量方法和单位；不能用累计 `RUSAGE_CHILDREN` 冒充单 fixture 峰值。

## 3. Medium

### M-01 — 对半途草稿“虚构完整 Cargo.lock 摘要”的剔除理由证伪不成立

- **计划位置**：§1 :15、§2.4 :52。
- **问题**：草稿给出的完整值并非虚构；它与 manifest、实际 `Cargo.lock` 完全一致。真正错误是草稿同段先前的缩写 `…7b46f…` 与全值不符。计划把一处缩写笔误错误升级为“完整值虚构”。
- **证据**：`v25/gate/b1_identity_manifest.json:49-52` 和只读 SHA-256 均为 `4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f`；B1 receipt 的 digest 也一致。
- **建议修正**：保留“E0 以原件重新核对，不采用未核转录”的保守做法，但将 provenance 改为“草稿全值经核正确；其缩写有笔误，正文不采用缩写”。删除“虚构”和“权威文档仅有截断值”两项不准确表述。

### M-02 — 离线构建命令没有落实空 cwd，且缺少显式环境闭包与 canary

- **计划位置**：§3.4 :106、§3.8 :146、§5 :170、§6.2 :199-208。
- **问题**：正文要求从空 `/private/tmp` cwd 构建，但命令块标注 W 根执行，实际 `cargo test` 没有切换 cwd。空 cwd 也不能排除 `$HOME/.cargo/config.toml` 或 `$CARGO_HOME/config.toml`；计划未完整列出 HOME/XDG/CARGO_* 环境，且未把 D 要求的离线 canary 正控写入 gate。
- **证据**：`v25/tests/test_b1_contract.py:1083-1094` 已有显式 HOME/XDG/CARGO_HOME/target/jobs/offline 环境先例；D :19 明确“离线 canary 正控保留”。
- **建议修正**：构建命令以真正的空 cwd+绝对 manifest 执行，固定 HOME/XDG/CARGO_HOME/CARGO_TARGET_DIR/CARGO_BUILD_JOBS 等环境并检查实际 Cargo 配置来源；加入无 guard 正控、guard 拒绝和后代继承 canary，缺 guard/身份即 UNVERIFIED，不以 `--offline` 代替拒网证明。

### M-03 — 环境秘密剥离漏掉权威明文的“已知秘密值”

- **计划位置**：§3.3 :90。
- **问题**：计划只剥 provider key、`PG*`、DSN，漏掉变量名不命中这些规则、但值已登记为秘密的情况。
- **证据**：kernel :392-395 明确要求 allowlist 后再次无条件剥离“provider key、PG*、DSN **及已知秘密值**”。
- **建议修正**：在 `OwnedProcessSpec`/批准 profile 中定义已知秘密值的拒绝或剥离输入，并增加 innocuous-name+secret-value 的真 child 负控；不需引入真实 provider 或 PG。

### M-04 — E6 的三段 blob 核验与 add/commit 顺序含糊

- **计划位置**：§6.1 E6 :195、§6.2 :229-233。
- **问题**：E6 Done-when 在工作区/暂存/HEAD 三段核验之后才写 add+commit；对新增 gate/manifest 和修改后的收尾文档，提交前 HEAD 不可能等于工作区/index。§6.2 又标为“closeout 后身份核验”，两处顺序不一致。
- **证据**：D §3 要求 closeout 后逐 include 路径核 `HEAD:<path>`；总计划 :437-447 的顺序为测试→报告→add/status→commit。
- **建议修正**：区分提交前的工作区↔index 一致性、提交后的 index/工作区↔新 HEAD blob 一致性；新增文件只允许在提交后要求 HEAD blob 存在。保持逐路径 add，不改变 Git 授权边界。

### M-05 — E1 import 闭包“实测定员”缺少可重复的方法和初始预期

- **计划位置**：§3.1 :67、§4 `m1_b2_reference.py` :160。
- **问题**：只说不预设 registry/plugins 是否入闭包，没有定义如何证明“实际 import/read 闭包”已完整，也没有防止 reference 通过 ambient import 扩大闭包。
- **证据**：`v24/host/line_json.py:32-43` 直接依赖 canonical/tool_results/process_io；`v24/host/tool_results.py:16` 只再依赖 canonical，`v24/host/canonical.py:1-10` 是 stdlib-only leaf。纯 builder/classifier/ProcessSpec 路径的初始预期应是 `v24/host/{__init__,canonical,tool_results,line_json,process_io}.py` 五件，不必然需要 registry/plugins。
- **建议修正**：E1 同时做静态 import 图和独立子进程运行时 `sys.modules`/`__file__` 白名单审计，stdlib 与 v24/v25 分域记录；所有实际读取的非 stdlib 文件入 tracked_external/private pin。若选择完整 `run()` 而非纯函数并构造 registry entry，再按实测扩闭包，不预先混入 B3 registry 资格。

### M-06 — stdout off-by-one mutant 的“配对正控在 mutant 上仍过”与允许的错误方向不完全相容

- **计划位置**：§3.5 :120。
- **问题**：同一个 mutant 名允许“恰 65,536B 被错拒 **或** 65,537B 被错收”。若选择错拒 65,536，则该行的正控本身就是检测样本，不可能同时满足“配对正控在 mutant 上仍过”。锚点唯一性检查不足以解决这个语义矛盾。
- **证据**：计划同句同时冻结两个可选方向和统一正控规则；半途草稿 §3.5 要求对偶错误必须有确定预期。
- **建议修正**：在 profile 中冻结唯一替换前后文本、替换次数=1、具体错误方向和 detection case；另选一个不受该 mutation 影响的合法小输出/对侧边界作为 mutant 上仍过的正控。不得以编译失败、panic、timeout 或空输出充当检出。

### M-07 — fake-child 自测清单未覆盖 B2 新增的失败面

- **计划位置**：§3.6 :128。
- **问题**：现有清单基本沿用 B1，缺少能证明本报告所述 B2 新机制没有“假绿”的自测。
- **证据**：B2 新增 raw legacy 域、真实 fixture、lifecycle receipt 和创建/清理合同；B1 `run_harness_self_tests` 位于 `v25/tests/test_b1_contract.py:3314`，并不覆盖这些 B2 角色。
- **建议修正**：至少增加：reference crash/malformed/missing response、raw duplicate/NaN/坏 UTF-8 不被控制层吞掉、输出 flooding 与父控清理卡死、fixture readiness 失败、spawn 不确定、cleanup C 到期、外部救援介入、stale/跨候选/错 hash lifecycle receipt、stderr 边界和异常 exit/signal 分类。每项仍需配对正控，不能把任意失败当检出。

### M-08 — wire builder 的预检形状和 v1 空白优先级被过度压缩

- **计划位置**：§3.2 :74-79。
- **问题**：计划详述响应分类，却没有完整固定 builder 的 operation 闭集、非空且无 NUL 的 reservation、object args、非 invoke 的 tool 必须缺席而非 `null`、含 LF 的 1MiB 请求上限；“首行空”也未明确是 Python `str.strip()` 的 Unicode 空白语义。
- **证据**：`v24/host/line_json.py:82-92`、`:112-125`、`:164-189`；设计稿 :241-258。
- **建议修正**：将这些列为稳定 preflight/零 spawn 合同和 profile 负例，明确 `tool=None` 不序列化为 `tool:null`，两版均在可能 spawn 前验证请求 bytes 上限；“首行空”改为“首行按 Python 空白语义 strip 后为空，优先 eof”。

### M-09 — “目录 TOCTOU 以文件层 O_EXCL 为准”不足以保证 evidence 路径身份

- **计划位置**：§3.6 :125、§3.8 坑⑦ :146。
- **问题**：文件层 O_EXCL 能防最终文件覆盖，但不能阻止可信父目录之后被替换、祖先 symlink 改指或检查与 mkdir 之间的路径竞争。该句把已知缺口误写成已闭合。
- **证据**：B1 `private_dir`/`private_write` 在 `v25/tests/test_b1_contract.py:1034-1065` 也是 check-then-act；计划沿用它且明确承认目录 TOCTOU。半途草稿 §3.6 给出了 trusted-parent/no-follow 方向。
- **建议修正**：保留 O_EXCL，同时从可信已打开父目录做起，使用相对 dirfd/no-follow 操作、原子建目录并逐级拒 symlink/越界；无法提供该能力时记 UNVERIFIED，不宣称文件层已消除目录竞争。

## 4. Nit

### N-01 — B1 manifest 顶层键数写错

- **计划位置**：§2.3 :44。
- **问题/证据**：计划写 21；对 SHA-256 为 `472b98f1…b002` 的实际 JSON 只读计数为 **22**。
- **建议修正**：21→22；其余 278 include/50 private_inputs/13 toolchain/47 retired/2 exclude 均实测一致。

### N-02 — `EXPECTED_HEAD` 的时间语义误写为“签署时 HEAD”

- **计划位置**：§2.1 :22。
- **问题/证据**：`v25/tests/test_b1_contract.py:46-48` 显示 `EXPECTED_HEAD=6f01f0c…`，而 `SIGNATURE_COMMIT=dc73fdf…`；计划自己的四提交链也表明 6f01f0c 是签署/历史之后的 helper WIP 候选基线。
- **建议修正**：改为“锚定 B1 candidate 的 helper-WIP HEAD”，不要称“签署时 HEAD”；post-PASS 不重跑 B1 的结论不变。

### N-03 — OQ⑤ 的回退栏重复推荐路线，未形成清晰回退

- **计划位置**：§3.7 OQ⑤ :140。
- **问题**：推荐路线已经是一回本地 lifecycle；回退栏又写“按 D §2 执行一次 lifecycle”，随后才说若剔除则转 B3，逻辑重复。
- **建议修正**：回退只保留“若 owner 改裁纯 L0–L2，先日期化增补 D §8，再显式转移/豁免 L3 义务”；否则维持一次 lifecycle。不得静默转 B3。

## 5. 会实质改变设计或实施顺序的问题

1. **创建边能力探针是否前移到 E0/技术 go-no-go？** 当前 E0 要 OQ①–⑦ 全部裁决后才允许 E1；若 blocked spawn 一早不可证，许多 gate/manifest/Git 裁决会变成无效投入。可将不改仓库的固定 API/创建边探针单独授权前置，或明确坚持全部授权后再探针。
2. **lifecycle 应在正式 prepare 后执行一次，还是接受开发期 witness 后在候选上重封？** 前者最简单；后者必须证明全部执行字节同源，不能仅重签旧输出。此选择直接决定 E3/E4 顺序。
3. **legacy profile 的精确解释器、整数位限、递归边界和 tagged 投影由谁冻结？** 若原 caller profile 无法覆盖全部 v1 Python 域，是停 `B2-LEGACY-PROFILE` 修约，还是缩小已批准语料域？答案会改变 Rust canonical 接口和 case 集。
4. **process fixture 采用 tracked 脚本，还是由 tracked/ pinned 生成器在 scratch 生成？** 两者都可审计，但 manifest include/private_inputs、build record 和 readiness 证据不同；应在 E1 前选定，不能到 E3 临时补脚本。
5. **Python reference 走纯五文件函数闭包，还是完整 `run()`/registry entry 闭包？** 后者会扩大 tracked_external 并接近 B3 组装面；建议优先纯函数，只有共同可观察 process 子行为才调用 `process_io`。
6. **若 Tokio 创建边不能证明有界，是立即停 B2，还是 owner 另行批准经审查的 Unix 创建握手？** 半途草稿的 handshake 只是候选方案；该决定会改变 `process_io` 结构、故障注入和排期，不应由实施者静默选择。
7. **stdout off-by-one mutant 采用哪一个确定错误方向？** 这决定 detection case 与 mutant 上仍过的正控，不应在实施时根据源码方便程度临时挑选。

## 6. 具名引用与 SHA 抽查结果

| 抽查项 | 结果 |
|---|---|
| 分支/HEAD | 与计划一致：`v25/m1-b1-closeout-2026-11-15` / `e2dd713c973428e849f698a4bd7197f96995d1bb` |
| `test_b1_contract.py` SHA-256 | 一致：`7b22320353de41bed8b45e6a70d31b42ea3be726725edc5ce3877b37aed55f2c` |
| `b1_identity_manifest.json` SHA-256 | 一致：`472b98f1b4cfda2c7c20b6ac395cf23288c9706b00dab5efa0709b6ccba8b002` |
| B1 receipt SHA-256 | 一致：`9b935e455018b38f1cb95ada4076b615c6fa3f50a97c496eb77611fe40fa7986` |
| `Cargo.lock` SHA-256 | 实际为 `4fb7b1467879ab44c3ad32a5a67e9de61e9e92f09d3fb013e7b1c6fff496cd8f`，与半途草稿全值相同；见 M-01 |
| B1 gate 行号 | :46、:820、:997、:1015、:3148、:3155、:3167、:3171、:4008、:4065 均与计划所述角色一致 |
| `m1_b1_catalog.py:6` | 确为反向 import `ROOT/CATALOG/pinned` |
| kernel 引用 | :399-412 为 wire/process 合同，:878-879 为两模块职责依赖，:1024-1027 为依赖图，:1048 为 B2 行，均一致 |
| B1 manifest 数量 | 278/50/13/47/2 一致；顶层键是 22 而非 21（N-01） |
| v5 wire 三向量 | 23/19/4 顶层 case 一致；v6 applicability 对三项均为 `disposition=as_is`；nested 执行闭包问题见 H-02 |
| v24 oracle 行数 | `line_json.py` 357 行、`process_io.py` 182 行，一致 |
| S 签署字节与当前字节 | 签署 commit blob=`6054ec3d…7476c8`，当前 S=`26bd560d…6348c`；B2 receipt 必须区分（H-06） |

## 7. 审查确认成立而保留不动的假设

1. **独立 B2 gate/manifest 的方向成立。** B1 gate/manifest/receipt 的实测 SHA 与计划一致，B1 已绑定旧 candidate HEAD；不改 B1 字节、不在 post-PASS 树上重跑 B1 是合理保全，不需要为了 B2 扩展 B1 gate。
2. **B2 范围边界成立。** 两个新生产模块+B2 driver/gate/reference/profile 属于本阶段；registry、backend-launcher、六语言真实链、PG 和真实 provider 不应被本 critique 重新引入。
3. **零新增 crate 依赖的基线可信。** pump 已有 Tokio/rustix process 能力和 `gate-fake` feature；但是否能满足创建边合同必须由 E1 实证，不能由依赖存在推导 PASS。
4. **v5 三向量 as_is 消费成立。** 顶层 23/19/4 和 v6 disposition 均核实；需要修正的是 nested 展开与角色绑定，不是替换或改写冻结向量。
5. **v1/v2 基本分版语义成立。** v1 的 splitlines 集合、missing_lf/crlf 宽松接受、v2 恰一 raw LF+严格 J，以及 stdin/stdout/stderr/timeout 数值与设计、v24 代码一致，应保留。
6. **有限进程的核心不变量成立。** 绝对单调 deadline、limit+1、整组 kill、只 reap 直属 child、真实双 EOF、EPERM/未知不算清理成功、`CleanupUnverified` fail-closed，均是正确且必要的保留面。
7. **B2 无退役面的默认路线成立。** 不恢复 B1 47 文件、不重用 B1 catalog/reference/gate，不影响复用 common、身份和纯比较器机械；若确需恢复，按精确 SHA+owner 批准停步处理即可。
8. **B1 37 键 receipt 不是 B2 硬 schema 的判断成立。** 应定义 B2 自己的闭集和 validator，而不是为追求形状一致保留 B1-only 字段。
9. **半途草稿的具体 fork/exec handshake 可以不被采信。** 在权威只要求有界创建的前提下，保留 `BLOCKED_B2_SPAWN_BOUND` 作为 fail-closed 停步是合理删减；不能删减的是创建边证明和 spawn 不确定分类。
10. **同 tree 双 seed、四次身份、共享已核 cache、O_EXCL 封印和 owner 分项 Git 授权继续成立。** 本报告要求补的是 L3/构建/证据身份绑定与目录安全，不是回到旧双 fresh/逐批复制资格链。
