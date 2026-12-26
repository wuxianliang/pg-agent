# v25 M1 completion recovery 计划有界完整性/正确性审查

日期：2026-11-12。审查性质：plan-only；不实施、不运行测试/PG/Cargo/provider、不 restore/pack、不 Git 写、不恢复旧 864A/1262C。

## 基线、边界与结论

已确认物理 root 为 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，binding 为 `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，HEAD 为 `324ca7396b7f72ce5de8555766162bed618a630f`。

完整读取：

- `docs/plans/v25-m1-completion-recovery-2026-11-12.md`：1244 行，下称 **plan**。
- `prompt-exports/oracle-plan-2026-11-12-120245-m1-complete-8386e6-c5d2.md`：2580 行，下称 **export**。1–196 行只作工具包装/selection，不作为计划 baseline；197 起与 1430 起的两份 GPT 草案均纳入，以有代码、原合同或明确用户方向支持的内容并集为基线。原导出保留未改。

初始 CB 导出中 Opus 只有 `provider_error` 且无 response（export:173–184）；后续补充事实说明，本 run 的另一次 D1–D3 批量裁决返回 `Secure connection failed`，GPT 成功给出 `M1-ADJ-RECOVERY-SEAMS-20261112`。两次调用不作混淆，任何失败路线均不算支持或反对证据。plan:932 的表述指后一次裁决，不列为错误。

**结论：0 Blocker、3 Major、4 Minor。** 没有发现需要重开 D1–D6 的反证；D2 的 `begin` 前真实 prefix 早核有保持原 terminal/raw/资格验证的直接实现落点。当前问题主要是 B2/C1 的失败语义被泛化、R5 动态 producer 的一句顺序表述不闭合，以及若干精确接口/验收字段和引用弱化。完成下列局部最小修正前，不宜把本稿称为 implementation-ready；不需要重写计划或改变既定阶段依赖。

## Blocker

无。所列问题均有局部修正路径，不要求推翻已裁决设计、扩大工作范围或调整 D4/D5/D6。

## Major

### M1 — B2 把异步执行接口及失败分类压缩成“facts 或 infrastructure error”

**位置与依据**

- plan:325–345 只写 `run_process(...) → raw process facts 或 infrastructure error`，随后规定清理失败不能分类成普通工具成功/失败。
- export:508–516 明确 `run_process` 是异步、可失败接口，并要求区分：spawn 前确定未执行、spawn 后不确定、监视能力缺失、清理失败。
- 原合同 `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:405-410` 要求未知帧/退出归 unknown、后代与 pipe 以 OS 事实证明；同文件 `:497` 要求可能发送后的异常归 unknown，而非已知未发送。

**影响**

这四类结果不是实现装饰：C2 的 `KnownNotSent` 与 `SendUncertain` 必须由 B2 保留足够事实才能正确分类。若只返回笼统 infrastructure error，spawn 后不确定可能被误写成已知未执行，监视能力缺失也可能被误当成普通工具结果。接口未明确异步，还容易在具体实现中退化为串行等待 stdin/stdout/stderr，使 plan:340–347 的同 deadline 和有限生命周期无法落实。

**建议最小修正**

仅在 plan §3.4 的接口形状和失败后置中恢复 export:516 的两项约束：`run_process` 异步、可失败；错误分类至少区分“spawn 前确定未执行 / spawn 后不确定 / 监视能力缺失 / 清理失败”，并分别绑定零 spawn、不得重放、UNVERIFIED/停止新 IO、有限清理的证据要求。分类名沿用冻结接口，本审查不新增 reason。保留现有 B2 边界，不新增 owner 或另一套执行框架。

### M2 — C1 丢失 epoch/迟到结果约束、禁止 timeout floor 及可证伪 Fake 矩阵

**位置与依据**

- plan:390–416 的 `send` 形状只有 absolute deadline 与 task registry；未明确 epoch，也未完整写出迟到 facts 的原 ticket/epoch 关联及终态后的禁止行为。
- plan:406–416 规定同一 D、helper join 和 D+J 非零退出，但遗漏“剩余预算非正即拒绝新 IO、禁止正数 timeout floor/not_zero/重置完整 timeout”；plan:416 仅写“Fake 完整覆盖上述状态机”。
- export:569 的接口显式含 `D, epoch`；export:588 明确不设正数 floor；export:594 明确迟到消息仅关联原 ticket/epoch，终态后不改 outcome/history、不二次 settle；export:596 列出 Fake 必测故障域。
- 直接合同依据为 `docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:13-16` 和同文件 `:23`；后者具体列出零预算、多地址耗尽、partial IO、Interrupted/WouldBlock、TLS latch、两层缓存、迟到 body/decode、shutdown 失败、helper/clone 残留，以及本地 Fake 子进程的 delayed/no completion、EOF、旧 ticket/epoch、join-timeout。原计划 `:430-435` 也规定 `ExecutionInput` 的 ticket/driver_epoch/original token 和迟到 facts 边界。

**影响**

“完整状态机”不是可机械验收的 case 集，最容易漏掉两层缓存、TLS 吞错和 helper 残留。缺少 epoch/终态约束会实质改变迟到完成的归属与对账语义，可能让旧 ticket 的迟到结果被新 epoch 接受或造成第二次 settle。正数 floor 则会绕过零预算负控并延长原 D，属于行为合同变化而非实现自由度。

**建议最小修正**

在 plan §3.6 原段落内补回上述精确接口和不变量，并把 export:596 与 route:23 的故障枚举直接列入 C1 Done when/测试矩阵；明确 Fake 只证明同一 guard/状态机，不证明真实网络期限。无需改变已选 connector/resolver 路线。

### M3 — R5 将“动态 producer 核验”写在完整业务之前，与实际产生时点相反；两套 full 的动态闭环也不够明确

**位置与依据**

- plan:1158 已正确区分 R3 静态对照和 R5 full 内动态核验；但 plan:1177 写成“第一套 fresh full 先核真实 compile prefix及动态producer，随后执行完整业务”。plan:947 对 full①/full②只明确早晚 command 核合，没有明确两套都执行各阶段动态 producer 核验。
- export:1354–1356 将 R3 的 producer/seal 核准与 R5 双 fresh 完整验收分开，不支持在业务产物存在之前完成动态 producer 核验。
- 真实代码顺序为 `v25/harness/m1_b1_phase_facts.py:848-861`：先 `run_prior`，再记录/核 live return，随后 A2/A3 `evaluate_phase`；`:868-880` 对 A4 同样先 `run_a4` 再 evaluate。`:747-789` 的 capture/readset/facts/seal 又发生在 evaluate 内。因而动态 A2/A3/A4 producer 核验不可能全部在“完整业务”之前完成。

**影响**

按 plan:1177 字面派工，实施者要么在产物尚不存在时提前调用动态核验而失败，要么把该项省略/降级为静态表审查。若只在 full① 做动态核验，full② 又可能变成仅命令与资源重跑，不能证明第二套 fresh 的 producer/readset 同构闭合。

**建议最小修正**

只修正该顺序句并在 plan:947/1160/1177 对齐：R3 保持静态 producer→consumer 对照与小见证；每套 full 都在 compile 后、`begin/cases/native/prior` 前做真实 prefix 早核；A2/A3 动态核验紧随原 `run_prior/live-return`，由现有 `evaluate_phase` 形成 seal，A4 动态核验紧随原 `run_a4/live-return` 并形成 A4 seal；`consume` 仍保持原 `phases=['prior','a4']` 后置顺序，不为提前消费而改变状态机；最后仍全核 284。full①与 full②适用完全相同的动态检查，不提前、不复制原 evaluator。

## Minor

### m1 — R5 工作项的 Done when 丢失精确 golden 与回归集合

**位置与依据**

- plan:1160 只列 `284/6634/607/6679` 和“全部 prior”，未在该放行条件中列 `30golden`、三 mutants、六 overlay，以及 A2 `224813`、A3 `762+3locks`、A4 `PGNUM24672+27detector` 和 `229` 责任。
- plan:52、plan:312 仍保留这些集合，说明这是工作项表的弱化而非有意缩减。
- export:1356 在 R5 Done when 中明确列出 `284命令、6634/607/6679/30golden及224813、762+3locks、24672+27detector、229`。

**影响**

R5 是 B1 release 的直接派工/验收行；只引用该行会形成比 §3.3.5 更弱的完成判据，尤其容易把 golden/mutants/overlay 或精确回归计数当成汇总“prior”的可选细节。

**建议最小修正**

把 plan:312 的完整集合回填到 plan:1160，至少包括 export:1356 的全部精确计数，并保留 plan:312 的三 mutants、六 overlay 与 RESOURCE004 原诊断角色。无需新增 case。

### m2 — C2 prepare 的 lease 下界未明确绑定 effect/original token/epoch

**位置与依据**

- plan:453–458 保留 D-LEASE 算子与取整，plan:465 的 C2-02 只泛称“prepare 捕获输入、批准和 lease 样本；无隐含第二资格”。
- export:631–635 单独要求“prepare 的 lease 下界绑定 effect/token/epoch”，并保留 model prepare 的 durable 边界。
- 原计划 `:430` 明确执行输入拥有 timeout_s、ticket、driver_epoch 和原 token；plan:517 的 C4 ticket 也绑定 effect/task/epoch/原 token，说明该身份不能被泛化成无属主数值。

**影响**

只核 `remaining >= required` 而不核该样本/下界属于哪个 effect、原 token 和 epoch，可能让 replacement token 或新 epoch 复用旧准入样本，绕过 D-TOKEN 的零旧 outcome RPC/零新外呼约束。

**建议最小修正**

在 plan:453 的 D-LEASE 或 C2-02 增加一句精确绑定要求：prepare 的 lease 样本与下界必须绑定 effect、原 journal token、ticket/driver epoch；replacement token/新 epoch 不得继承旧执行资格。保留现有 resume `>`、prepare/lease_ok `>=` 和两条取整路径。

### m3 — B3/C4/C5 的冻结公开外形被概括，失去自足的实施/验收字段

**位置与依据**

1. **B3 attestation**：plan:384 只写“真实 guard 与 attestation”；export:559 明确要求真实 `source/build/runtime/artifact/argv/toolchain/guard identity`，原计划 `:397` 另明确唯一 artifact、工具链、runtime、依赖清单。
2. **UiControl**：plan:543 保留 generation/control_seq/command key，但遗漏 export:725 的 canonical manifest bytes 与 bytea 解码按冻结 schema 机械转录。
3. **compat 公开签名**：plan:571–575 只剩方法名；export:754–759 及原计划 `:606-611` 明确 `run_once(scope)`、`run_until_idle(scope, max_rounds=16)`、`run_scopes_until_idle(scope_ids=None, max_rounds=16)`、`prepare(scope, *, allow_dispatch=True, fair=False, offload_kinds=None)` 等精确外形。

**影响**

这些字段/默认值决定 schema、调用兼容性和负控输入。让实施者从“真实 attestation”“原 key 行为”“接口默认值”自行补全，会增加不同 pair 产生不兼容实现的风险，也使独立验收无法仅凭本计划判断漏字段。

**建议最小修正**

将上述三组精确字段/签名原样补回对应段落；不要只增加“见原计划”的泛引用，也不要借补全扩展 operation、组合根或新 outcome 写口。

### m4 — “§6.2:1048–1055 提供全部 Done when”引用过高，削弱执行索引的可追溯性

**位置与依据**

- plan:58 称原计划 §3 与 `§6.2:1048–1055` 提供“全部 Done when/依赖”；plan:1201 的 E07 也把 `:1048-1055` 用作“后续阶段 Done when”来源。
- 实际 `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:1040-1055` 是每工作项一行的摘要表；C2/C3/C4/C5 各只有一句汇总 Done when，并不含 12/10/15/20 项的逐项文本。
- plan:477 已正确规定生成编号只是执行索引，必须机械展开原计划、checkpoint 和私有 manifest，不能以本表替代原义务；export:1368 也要求保持准备责任计数而不把描述数量当 PASS。

**影响**

若审阅者只沿 E07 回溯，会把汇总行误当成完整原 Done when，无法证明生成索引没有删项。这与 plan:477 的保护规则形成引用层面的张力。

**建议最小修正**

把 plan:58/E07 对 `:1048-1055` 的用途改为“工作项摘要与依赖”；逐项 Done when 的权威引用分别指向原 §3 对应合同、各 checkpoint 及恢复后的私有 manifest 精确条目。保留 plan:477 的“仅执行索引”规则，不把两份 GPT 草案的不同编号当成原始合同编号。

## 特别 seam 核对：未发现额外问题

以下结论只覆盖本次具名 spotcheck，不是运行验收：

- **D1 与原 verify/旧 consumer**：plan:268、920、936–943 符合裁决。`v25/harness/m1_a1_deps.py:87-117` 仍真实核树、精确 marker bytes 并保持 `markers_seen` 单调；`v25/harness/m1_b1_suite.py:193-200` 与 `v25/harness/m1_b1_resolutions.py:66-73` 的旧全等默认保留，只有逐点 producer 审计后才必要接入。原 verify/typed_equal 不改，无重开理由。
- **D2 真实 prefix 早核**：`v25/tests/test_b1_contracts.py:50-61` 先 compile 再 formal；`v25/harness/m1_b1_suite.py:352-360` 提供 `begin` 前插入点。关键是 `v25/harness/m1_b1_phase_facts.py:355-422` 的 `_command_files()` 本身不读取 `_SESSIONS`，且已经核 intent/final 字段、expected exit、timeout/cancel/resource/monitor、`clean_inner`、request hardlink、ACK、terminal、原 owner 结果以及 stdout/stderr 的 path/size/SHA。plan:943 采用直接复用该函数的内部 prefix 入口并另调 `builder.assert_stable()`，最终 `:747-789` 与 `:887-916` 仍在完整 session/Guardian 资格下 capture、seal、consume 和复核。因此无需把早核移回 prior 后；实现时只需保持“直接 `_command_files` 前缀入口”，不得在 `begin` 前改调依赖 session 的 `_capture/evaluate_phase`，也不得生成 phase seal。默认不增加第三套 compile-only、真实 compile 不塞进 15s/128MiB，plan:695、921、943 一致。
- **D3–D6**：plan:922、945–947 把先八 controls/廉价原样本引用观测仅作为顺序偏好，未宣称 739 内存已修复，双 fresh 和原 2GiB 不变；D4 是精确 rebase，不整包重做；D5 在旧 M0 preflight/store/contract 前委派独立 M1 runner，M0/P0/pre-A1 不变；D6 保持默认 M0、M1 显式 expected_format。Git 权限仍由用户/仓库纪律决定。
- **C2/C3/C4/C5 编号**：plan:477 明确它们仅为执行交叉索引，必须映射原计划/checkpoint/private manifest，不能替代原 Done when；除 m4 的引用修正外，没有发现以新编号主动删减合同的证据。
- **scope 与身份冻结**：14 主 ID、19 当次继承及当次 M4 34 在 plan:621–627、752–830、1168 保留；104/3168 × seeds 0/1/25 及 9816 行绑定在 plan:483–498 保留；v5 30 payload/31 physical 与 v6 独立补充在 plan:184、762、1088 保留。binary `absent/pending → M1-RUST 冻结`、之后逐命令复验及 clippy/HTTP/compile-fail scratch target 隔离在 plan:658–666 完整。
- **恢复 metadata**：plan:859–884 明确历史包、restore record、原→新 device/inode/ctime、当前读取与候选身份映射，不允许“忽略 inode”或运行中选 latest。与 `v25/harness/m1_b1_identity.py:90-147` 当前严格 epoch/mapping/metadata 核验相容；若新增 restore binding，必须保留旧默认严格行为并验证原 archive 链与新映射。
- **no_io 与 Prepared EOF**：plan:456 的 started 前路径为 durable `finished(no_io:true)` 后 settle、不造 history；plan:511、520–526 的 Prepared 已有 durable started，`finish Prepared` 返回 `ticket_not_executed`，EOF 仅在 owner 证明 execute 从未准入后写普通 KnownNotSent finished、省略 `no_io`，execute 已准入/SIGKILL 分别走 Running 原 D 与 unknown/debt。与原计划 `:592-597` 及 export:638、698–705 一致，未发现混淆。

## 剩余未核范围

- 本轮没有执行任何测试、full、Cargo、PG、provider 或 archive 操作；上述“无问题”仅指文档与静态源码接缝，不是 PASS。
- 没有 restore 私有准备包，也没有逐项展开其 manifest、798/1542/728 描述性 case、全部原 Done when 或全部 739 文件；私有稿内部实现质量、真实 UNBOUND 销账和每 case 覆盖仍属后续正式工作。
- 没有全量读取/重算约 846k tokens 的 `commands_m1.json`、当前 19 继承 JSON 的实际 argv、M4 34 的运行结果或 104/3168×三 seed 输出；本轮核的是计划/export/原合同中的集合是否被保留。
- 没有对 B2–C5 尚不存在的 Rust 实现作可编译性判断，也没有重新审查已裁 connector 技术选型、PGNUM、anchor-recovery、v5-count 或 Git 路由。
- 没有广泛探索其他模块或恢复旧会话；除报告所列最小修正外，不建议借本轮追加新设计、新验收范围或新一轮一般 review。
