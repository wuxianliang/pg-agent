# v25 M1 C1 provider/history/pricing 计划有界设计审查

日期：2026-11-28  
对象：`docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md`  
所审版本 SHA-256：`0757d7f8e818c0a731638e7ef185dc9e2919ba63cbbd6b5dac0ace53aa1d03c5`

## Context / Scope

本审查只核计划的正确性、完整性、可执行性和内部一致性，不实现产品或测试代码，也不作泛泛风格评审。核对范围包括 M1 kernel 的 C1/依赖/三段合同、completion-recovery §3.6、deadline route、resource-efficient C1 L2、当前 Cargo manifest，以及必要的 v24/v15 oracle 和现有 Rust 接口。

本次是静态审查；仅用 `python3 -I` 解析了现有 JSON 的结构和计数，用 `shasum` 绑定所审计划版本。**未运行产品 gate，未构建或修改代码，未访问网络或真实 provider，未做 Git 写操作。** 下文“计划 Lx–Ly”均指上述 SHA 所绑定版本。

总体方向——新增 provider 模块、复用 pinned 依赖、live-http 只编译、Fake 全链、同身份双 seed L2——可以保留。但当前稿存在会改变 oracle 行为、丢失强制 facts、使 gate 无法执行或使收口不可完成的缺口，不能按现状直接派工。

## Must-fix

### M1. deadline 的 send/guard/生命周期合同被缩成纯账本，`join_timeout` 被错误降级为普通 unknown

- **计划精确落点**：§4.4，L198–200 的 `send(call, deadline, t, secret)`；L204–229 的纯 `DeadlineLedger`；L256 的“`JoinFact::TimedOut`｜unknown … `leaked_worker=true`”；L260–267 的 Fake 单线程与 Live owner/worker 两套流程；§6.2 L377 仅列 phase 到期、write 前后和 join；§6.4 L405–407 的 fake-child 只篡改进输出；§8 L449 又把 join 超时仅记为 unknown。
- **证据**：
  - `docs/plans/v25-m1-completion-recovery-2026-11-12.md:373-380` 要求 send 同时接收 original ticket/driver epoch 和 registered task/helper ownership；`:388-394` 要求共享 expiry/error latch、全部底层循环检查 D、D+J 未 join 时独立 owner/watchdog **非零整进程退出**，并逐项覆盖真实 Fake 子进程、资格/锁和债务。
  - `docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:15-22` 同样要求 partial/Interrupted/WouldBlock、两层缓存、TLS latch、shutdown/helper/clone 事实，以及 delayed/no completion、EOF、旧 ticket/epoch、join-timeout；不能仅取消 receiver 或返回 unknown 后放资格。
- **最小修正**：在 §4.4 明确一个 Fake/Live 共用的 supervisor/guard，而不只是共用纯账本；send 上下文补入原 ticket/epoch、task/helper 注册与共享 latch。保留“实际 completion”“任务终止”“helper 终止”“全部 join”四类独立事实。D+J 仍无法确认时，必须由独立 watchdog 非零退出整个 Fake 子进程，且不得 finished/settle、归还 permit 或主动解锁。把权威列出的全部 Fake/子进程矩阵加入 §6.2/§6.4，并逐例核实际 handle、锁、资格和债务，而非只核返回值。C2/C4 可做真实产品接线，但不能据此删掉 C1 的 Fake 生命周期证明。Q3 的 compile/config 清单还须补证书根、hostname/SNI、证书验证及无默认 fallback 的静态核验。

### M2. `TransportFacts` 的错误/超时形状无法保存权威要求的原/部分响应和迟到 facts

- **计划精确落点**：§4.4 L231–244 只有 `Completed` 携带 status/metadata/raw_body，`DeadlineExceeded` 与 `TransportError` 均无响应字段；L227 称 D 后 completion“**不算作 completion**”；L254–255 又要求 InterpretPost 保留 raw facts。
- **证据**：`docs/plans/v25-m1-completion-recovery-2026-11-12.md:378-380` 明确要求 TransportFacts 保存原 HTTP status、**原/部分 response bytes**、metadata、wall_ms、发送不确定性和任务终止信息；`docs/reviews/v25-m1-c1-deadline-implementation-route-2026-11-11.md:16-18` 要求迟到或不确定结果保留原 facts/SendUncertain，不能改成成功或声称未发送；kernel `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:430-435` 要求迟到 facts 关联原 ticket/epoch。
- **最小修正**：把响应观察拆成独立的 `ResponseFacts`/partial-facts 字段，使 Completed、DeadlineExceeded、TransportError、InterpretPre/Post 都能携带已观察到的 status、原/部分 bytes、metadata 和 wall_ms。将“实际迟到 completion 已发生”和“及时成功资格不成立”分成两个事实，禁止擦除迟到 completion。`KnownNotSent` 只能由明确的零 HTTP-write 证据产生，不能仅凭未 completion 或一个定义不清的布尔值推定。

### M3. build/interpret 的输入与 `PreparedCall` 字段不足以复现 credentials、body ceiling 和 pricing clock 合同

- **计划精确落点**：§4.2 L150–164 的 build 只有 effect/history/pins，`PreparedCall` 缺 `messages` 与 `reserve_tokens`，却声称完整 variant 包括源码 pre-send 分支；§4.5 L279–287 的纯 `interpret(call, facts)` 没有 pricing 时间输入，却要求成功 usage 交给 `price`。
- **证据**：
  - completion-recovery `:378` 明确要求 PreparedCall 拥有 body、tool maps、**messages、reserve/max tokens**、estimate 与 timeout。
  - `v24/host/deepseek.py:211-237` 的 build 首先检查 adapter 持有的 credentials，并读取 adapter 持有的 `body_byte_ceiling`；`:594-617` 的 `_cost` 在 `:606` 调用 `self.clock()` 取得 pricing instant。计划中的 build 既没有 credentials-present/body-ceiling 配置，interpret/facts 也没有该时钟样本。
- **最小修正**：增加不显含秘密的 adapter 配置输入（至少 credentials-present 与 body-byte-ceiling），在零 HTTP 的 pre-send 路径表达 `credentials_absent`/`body_too_large`；给 PreparedCall 补 `messages`、`reserve_tokens`。由 owner/调用方注入 `priced_at: PricingInstant`，经 facts 或 interpret 显式参数传入，保持 interpret 纯函数且不在其中读宿主时钟。同步把 interpret 的泛型事实类型定义为能承载完整 success/failure/unknown domain outcome，而不是只名为 `ProviderFailure` 的类型。

### M4. history 新增了 Python oracle 不存在的 NoSeed/Orphan/Duplicate 失败，并改变 seed 选择和重复结果顺序

- **计划精确落点**：§4.6 L297–305，尤其“第一个 `effect_prepared` 的 seed…没有 seed 返回 `NoSeed`”“parent ordinal 不存在即 `OrphanToolResult`”“同一 tool-call id 有重复结果即 `DuplicateToolResult`”。
- **证据**：`v24/host/worker.py:1422-1456` 的实际算法是：只在 `seed is None` 且当前 payload 的 `seed_messages` 为 list 时采用 seed，因此前一个 prepared 无合法 seed 时，后续合法 seed 仍可采用；tool results 按 parent 收集并按 ordinal 稳定排序；没有 parent assistant 的桶不会输出；重复 tool result 不去重也不报错；最终返回 `(seed or []) + messages`，没有 `NoSeed`。
- **最小修正**：删除这三个新失败语义及对应“必须失败”controls，逐行复刻 worker：合法首 seed 的选择、orphan 不投影、重复结果保留、`(ordinal, journal order)` 稳定排序、无 seed 时空前缀。若确需收紧行为，必须另走具名合同修订，不能由 C1 reference/Rust 双方共同发明后互相印证。

### M5. 36 个 pricing frozen case 的驱动层定位错误；公开 `price() -> Option` 无法产生 frozen 的 `ERR:InvalidOperation`

- **计划精确落点**：§5.1 L319–330 称 `from_str` 只用于内部价格常量；§5.2 L334–346 定义 `price(...) -> Option`，称 InvalidOperation 映射无价格，并称“`PricingInstant` 在 vector 中如何编码，S1 读 `pricing.json` 确认”；§6.1 L364 与 §6.2 L375 又要求 36 case 全过。
- **证据（可执行 JSON 事实）**：`v25/vectors/v5/provider/pricing.json:1` 实际是 21 个 `kind="quantize"` 的字符串输入 case（含 `ERR:InvalidOperation`）加 15 个 `kind="price"`、显式 `peak`、字符串 count 的算术 case；文件中没有 `PricingInstant`、datetime 或 unix 时间编码。`price-33/34` 的 frozen expected 是 `ERR:InvalidOperation`，而计划的公开 price 会返回 `None`。`v15/provider/pricing.py:71-94` 的低层 `compute_cost` 可抛 Decimal 异常，`v24/host/deepseek.py:605-615` 的外层 `_cost` 才捕获异常并转为无价格，两层不能混为一个返回类型。
- **最小修正**：在 driver/reference 协议中冻结逐 `kind` 分派：quantize case 直接驱动兼容层的 parse/quantize/to-string；price case 驱动可暴露 `InvalidOperation` 的低层算术入口和显式 peak；另测公开 adapter wrapper 将异常/非法输入映射为 `None`。允许 frozen 字符串在 gate 输入边界解析，不得再以“只用于内部常量”排除它们。补充 projection/pricing 每种 case schema 的严格字段和输出编码，禁止为通过 Option API 而改 frozen expected。

### M6. TZif 差分语料少了权威明确要求的绝大部分边界

- **计划精确落点**：§5.2 L342–346 只描述 64 位段和固定偏移 footer；§6.2 L375 仅列日常峰谷端点、周末、负零和 naive/non-datetime。
- **证据**：kernel `docs/plans/v25-m1-rust-contract-kernel-2026-11-08.md:460` 要求**全部 transition ±1 秒、最早/最远 aware 时间、非 UTC 偏移、日期边界、原函数异常及 1986–1991 夏令时**；completion-recovery `:400` 也保留全部 transition、1986–1991 和异常。
- **最小修正**：把这些集合加入必需 PRICING/TZif controls 和 receipt 计数，使用同一 pinned TZif 的 `ZoneInfo.from_file` reference 逐项差分，而不是只测现代峰谷。S0 对实际 pinned Asia/Shanghai footer 做字节级核验：若为固定 `CST-8`，可将“仅接受固定 footer”登记为本资源限定；若含规则则 fail-closed，不能静默改固定 +08。明确 datetime 可表示范围、非 UTC aware 输入和原异常到 `None`/错误的分层映射。

### M7. `scenarios_m1.json` 的 55 个条目不是原 case ID，也没有逐 case 的 C1 family；Fake 全链还依赖不存在的“内存版 HostJournal”

- **计划精确落点**：Q2 L76–81 称直接断言 scenario 中 55 个“case ID”与执行 ID 集相等并“按文件里给出的 target family 归类”；§6.2 L368 又称 family 以 scenario 标注为准且不硬编码；L381 称结果写入“内存版 `HostJournal`”；§7 L433 同时禁止改 journal.rs。
- **证据**：
  - 对 `v25/gate/scenarios_m1.json:1` 的实际解析显示，55 行分别为 `V5:provider/<file>#/cases/N`、`family="V5-APPLICABILITY"` 的指针；另有五个 `M1-TARGET:{PROVIDER-BUILD,PROVIDER-INTERPRET,HISTORY-NEXT,PRICING,SECRET-BOUNDARIES}` 族级行，但它们没有逐 case input_vector。原 case ID 在 `v25/vectors/v5/provider/*.json:1` 内，如 `provider.build.start`，两类 ID 不能直接做集合相等。
  - `v25/vectors/v6/v5-applicability.json:1` 保存五个 provider entry 的 as_is、source pointer 和 SHA，却没有被纳入计划的运行时绑定/identity 清单。
  - `v25/rust/crates/pump/src/journal.rs:511-520` 的 HostJournal 只有文件 `open` 构造；`:654-655` 经文件 append，`:774` 提供 records_for_run，没有计划所称的公开内存构造器。
- **最小修正**：定义并测试 pointer→source case 的机械解析：以 scenario 的 source+JSON pointer 解析原 case ID 后比较多重集，另将五个 M1-TARGET 行绑定到 C1 receipt；把五个 source-file→family 的明确映射放进已 pin 的 C1 profile，不能声称 scenario 已逐 case 标注。纳入 v6 applicability 的字节/SHA 校验。为 projection 的 byte/table case 也列出分派矩阵。Fake 全链改用 evidence 内 0700/0600 的真实临时 HostJournal 文件并走现有 append/read 路径；若坚持新增内存构造器，必须把 journal.rs 纳入具名授权和回归范围。

### M8. 四 phase 公开命令在环境变量、唯一 receipt、四快照和离线 guard 上互相矛盾

- **计划精确落点**：
  - §6.4 L394 要求 `PG_AGENT_C1_SEEDS` 与 evidence 两个变量“缺一不可”，§10.3 L521 却改为只有 L2 需要 seeds，且 L529–546 的 prepare/replay/controls 命令均未设置 seeds；L405 的内部 fake-child 形态也没有这些公开参数。
  - §1 L11、§6.4 L408–413、§9.1 L483 和 §10.5 L564–566 要求唯一 receipt/SHA 与四份身份快照，§10.3 L548–553 却启动两个独立 L2 进程、两个 evidence dir，未定义谁生成最终唯一 acceptance receipt，也没有聚合两 seed 耗时/evidence 的入口。
  - §10.1 L497 声称正式执行受 deny-network guard，§10.2/§10.3 L503–554 给出的却是未包 guard 的裸 cargo/`uv run`；同时缺少 kernel 要求的 UV 环境。
- **证据**：resource-efficient `docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md:17-25` 要求每 stage 一次 L2、同身份双 seed、每 seed 前后共四次身份、总预算；kernel `:1068-1074` 明确要求 `UV_OFFLINE=1 UV_NO_SYNC=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1` 且验收进程实际受 OS guard。B3 已给出可行先例：`docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md:257-260` 两个 component L2 receipt 保持 acceptance=false，最终由 closeout orchestrator 合成唯一 acceptance receipt。
- **最小修正**：二选一并写全参数/产物契约：(a) 单次 `--phase l2 --seeds 0,25` 内部跑两 seed 并写唯一 receipt；或 (b) 两个 component L2 恒 acceptance=false，再增加只读聚合这些新鲜证据的最终 acceptance 合成步骤。明确 prepare/replay/controls 是否均为 development、四快照各由谁采集，以及 30min/512MiB 是全部正式 phase 的合计口径。统一 seeds 规则的适用 phase，内部 fake-child 在公开参数校验前走受控专用入口。所有正式命令固定四项 UV 环境并以同一 OS guard 包裹实际 uv/Python/Cargo 进程（或先只读解析 pinned interpreter 后在 guard 内执行），保留本地离线 canary 正控；不得让外层 `uv run` 在 guard 外同步或联网。

### M9. identity/source-control 规则没有落实 resource-efficient 的强制完备性，无法支撑“同 tree 双 seed”

- **计划精确落点**：§6.4 L396–401 只列举若干 manifest 路径，随后仅称“按 B2 的 R1–R9 语义重写”；§9.2 L489–490 只规定变更后重跑 S9 和泛化的 branch/WIP discipline。
- **证据**：`docs/plans/v25-m1-resource-efficient-test-design-2026-11-24.md:21-25` 强制要求：`v25/` 每个文件均属于 include 或显式 exclude，未归类即 FAIL；私有输入/工具链/cache/signature 绑定；每 seed 前后同时核 HEAD、index 与实际消费字节；closeout 后逐 include 核 `HEAD:<path>` blob；两个 seed 使用同一 manifest，中间不做 Git 写。计划没有把这些义务写成 C1 的可证伪规则，也没把实际消费的 v24/v15 oracle、v6 applicability、计划/权威签署输入全部纳入闭包。
- **最小修正**：在 C1 manifest/profile 中逐项落实上述规则，不只写“包括”。列出全部 runtime/read/semantic inputs 与允许 exclude，记录 manifest 自身 SHA、Cargo.lock、cache/toolchain、TZif carrier、S/D signature 和计划/附录最终字节。为 R1–R9 给出 C1 专用表和负控，候选前冻结 owner 批准的 base/branch/WIP/精确路径集，四快照同时核 HEAD/index/worktree/manifest/实际消费字节，closeout 后做 HEAD blob 复核。不得直接继承 B2 中硬编码的提交数量或路径。

### M10. S0 的强制 owner 签署依赖尚未执行的 S2 probe，形成前置环

- **计划精确落点**：Q1 L63 要求 PRE-C1-OWNER-SIGNOFF 在 S0 签署“ureq probe 结论”；Q3 L85 规定 S2 才执行 probe；§9 L455–457 与 §9.1 L474–476 又规定 S0→S1→S2，且 S0 不编码、S2 依赖 S0。
- **证据**：这是计划自身的可执行依赖事实；在 S2 尚未运行时，S0 不可能已有真实 probe 结论，若预先填写就违反“未实跑不得称通过”。
- **最小修正**：S0 只签署 probe 的授权、固定输入和停止规则；把 ureq probe 结论及 owner 对结论的接受移到 S2 之后、S9 candidate 之前的独立签署点。附录 A 分成 pre-probe 与 post-probe 两部分，S9 必须验证后者存在且绑定实际 probe/review SHA。

### M11. live-http 的 `--tests` 命令会选择 harness=false Fake driver，当前 target 规划缺少 `required-features`

- **计划精确落点**：§6.3 L385–387 只规划 `[[test]] name="c1_contract_driver" harness=false` 并“只在 gate-fake 下编译”；§7 L422–424 的 manifest 改动没有 `required-features`；§10.2 L514 却执行 `cargo check … --no-default-features --features live-http --tests`。
- **证据/可执行事实**：`v25/rust/crates/pump/Cargo.toml:15-28` 的默认 feature 是 gate-fake，live-http 与 gate-fake 分离。Cargo 的 `--tests` 会选择所有满足 required-features 的 test targets；未声明 required-features 时，live-http 命令也选择该 driver。`harness=false` target 需要自己的 `main`，若按计划在文件顶部用 `#![cfg(feature="gate-fake")]` 把整个 crate 配掉，live-http 下将没有 main，而不是自动跳过 target。
- **最小修正**：在 driver target 上显式写 `required-features=["gate-fake"]`，并为 ureq probe 设置相应的 `required-features=["live-http"]`（或提供可编译的互斥 stub，但 target 级声明更清楚）。S2/S7 用 `cargo metadata` 和上述两条真实命令证明 target 选择闭集，不能只凭源码 cfg 注释声称“不会编译”。

### M12. 收口漏掉 matrix/ledger，且要求 README 在同一 closeout commit 内写该 commit 自身 SHA，顺序不可实现

- **计划精确落点**：§7 L429–433 的收尾文件只有 manifest、计划与 README，没有 conformance matrix/deviation ledger；L431 与 §10.5 L568 要求 README 写“closeout commit 与 receipt SHA”；§9 L465/L484 又引用本计划并不存在编号的“Result 段”。
- **证据**：`AGENTS.md:27-34` 将覆盖矩阵、偏差台账和 README 列为里程碑必备收尾工件，`:64-70` 固定“测试→文档→add→commit→push”的顺序。一个 commit 的 SHA 取决于其中 README bytes，因此无法在该 README 内嵌入其自身最终 SHA。B3 的可行写法是 `v25/README.md:170-176`：写候选 WIP head 和字面 `closeout`，明确 receipt 绑 WIP head 而非 closeout commit；B3 的 matrix/ledger 收尾路径见 `docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md:80,285`。
- **最小修正**：将 `docs/reviews/v25-rust-control-pump-conformance-matrix-2026-11-06.md`、`docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md`、明确的 C1 Result/评审对账段落加入唯一 closeout 路径集。README 仿照 B3 记录 candidate/WIP head、manifest/receipt SHA 和符号化 closeout；实际 closeout SHA 只在 commit 后的外部汇报中记录，不再回写同一 commit。登记 GAP-SCENARIO-TARGET、synthetic reference-only、live-only-compile 及任何本地阶段提交/延后 push 的具名偏差。

## Should-fix

### S1. 删除 sha2 的残留“待批准新增依赖”分支

§7 L422 仍写“如果 P-SHA256 由 owner 批准加依赖，同时加 pinned sha2”，与 §2.4 L52、§8 L440 及当前事实冲突。`v25/rust/Cargo.toml:15` 已 pin `sha2=0.11.0`，`v25/rust/crates/pump/Cargo.toml:24` 已有 `sha2.workspace=true`。最小修正是只保留复用/验证，不新增或修改依赖，避免实施者误改 Cargo.lock 或等待一个不存在的前置。

### S2. SECRET poison、环境清洗和扫描边界需要变成可执行的后置条件

§6.4 L404 的 poison 诱饵若放在正式 evidence 中，会让候选必败；L408–413 又没有说明 secret 命中后不得再写 receipt。应按 `v25/harness/common.py:198-225` 明确：poison 正控在隔离的 expected-fail 子运行中执行，scanner/证据存储一旦 poison，正式 store 不再写任何 receipt，错误摘要不包含命中内容。按 kernel `:671` 和 `AGENTS.md:76`，把编码前 header/body bytes、env、stdout/stderr、错误串纳入 sentinel 检查，并从 build/driver/reference 子进程清除真实 DEEPSEEK/OPENAI/PG 凭据，只显式注入测试 sentinel。

### S3. B0 应明确“四个 golden case ID、两条完整链、三个唯一 request digest”，并固定输入来源

`v24/b0/golden/provider_requests_v1.json:3-58` 实际有四个 case ID；success.request1 与 known_error.request1 bytes/SHA 相同，所以是三个唯一 digest。计划只写“三个 anchor”容易被实现成丢弃 known_error.request1。应执行 success 与 known_error 两条完整链，逐四 ID 比对，同时允许 digest 层去重。完整链所需 start/pins/scripted replies 可从 `v24/b0/golden_cases.py:120-167` 的确定性输入独立移植进已 pin controls；reference 不得 import v24，也不能只把 expected bytes 回显为“全链”。

### S4. reference 的 import 白名单与独立 `--self-check` CLI 需要一致

§5.3 L350 只允许 json/decimal/hashlib/math/zoneinfo/datetime/re，§10.3 L524 却要求独立 `--self-check`。若实现需要 `sys`/`argparse`/`pathlib`，应把最小模块加入白名单并继续 AST 强制；否则必须明确无参数解析的入口协议、路径解析和 0/1/2 退出方式，不能靠隐藏 `__import__` 或忽略未知参数绕过。

### S5. 既有 stage 回归范围应与 B3 的 owner-ruled 先例一致，避免把旧 L2 放大成每步义务

§9 L453 要求每一步 B3 gate 全过，§10.4 L560 又要求 B2/B3 回归；但 `docs/plans/v25-m1-b3-registry-launcher-plan-2026-11-27.md:92` 明确 B1/B2 gate 脚本不在 B3 树重跑，采用候选树 pump regression 与历史 commit blob 保全。C1 应冻结精确回归命令：至少当前 workspace/pump 全测试、B2/B3 保护字节与必要 owner 选定回归；若确需重跑旧完整 L2，必须单独授权并计入选项预算，不能模糊写成每个 slice 的默认动作。

### S6. Git 的“当前不授权”是清楚的，但后续 branch/WIP/probe commit 路由仍需一张封闭表

Q1 L62、S2 L457 与 §9.2 L486–490 之间，尚不清楚 probe 独立 commit 是否占 MAX_WIP=2、属于哪个路径集，也没有 C1 base/branch 名称。kernel `:1057` 原文仍是“A/B/C…不拆 milestone commit”，B3 的本地 stage closeout/延后 push 是 `docs/reviews/v25-rust-control-pump-deviation-ledger-2026-11-06.md:269-270` 中的具名偏差，不是无条件通用授权。建议在首次 Git 写前冻结一张授权表：base、branch、WIP1/2 精确路径、probe 是否并入 WIP、closeout 路径、是否适用本地 stage 例外及 push 路由；未逐项批准则不写 Git。保留当前“不 amend/reset/force、不默认 push”的保守边界。

### S7. 静态 source-control 规则要 cfg-aware，且“无故障注入开关”不能否定确定性 case 输入

§6.3 L387 的“driver 里不包含任何故障注入开关”与 §6.2 的脚本化 partial IO/迟到/join 故障容易误解。建议改为“无隐藏环境开关；只消费 identity 内冻结的 case 数据”。§6.4 L399 对 `TcpStream`/`ureq` 的文本禁令也须区分 `#[cfg(live-http)]` 代码与 gate-fake 实际产物，采用 cfg/依赖图/真实执行观测合取；kernel `:1282` 明确符号扫描只能辅助，不能单独证明不可达。

### S8. “live-http 移出 M1”不能作为普通 C1 probe 处置直接生效

Q3 L105 把 live-http 移出 M1 列为 owner 三选一，但 kernel `:1050` 的 C1 Done-when 与当前 feature 边界仍以 live compile/config 为合同。若选择该项，必须形成具名 kernel/D 修订、C1/G receipt 映射和新的独立审查，不能只写一份 probe review 后按原 C1 PASS 收口。其余换 pin/自有 HTTP client 选项同样须先过依赖与授权边界。

## Non-issue-or-accepted-risk

1. **live-http 只编译/配置检查、不执行真实 provider 是正确的阶段边界。** 它与 kernel C1 Done-when、deadline route 和 resource-efficient C1 无 L3 一致；不能用 Fake PASS 宣称真实网络期限实测，但也不需要为 C1 增加真实 provider 调用。
2. **不新增 v6/provider、不设置 M2-PORTS family 本身可接受。** resource-efficient §8 的 C1 L2 只要求 PROVIDER/HISTORY/PRICING/SECRET + Fake 全链。必须修复的是现有 55 case 的机械绑定与覆盖，不是重新打开 v6 冻结或增加 M2 范围。
3. **synthetic controls 只有 reference/Rust 二方比对是已披露的共同模式风险。** 计划已写 `synthetic_oracle: reference_only`，并设 frozen/B0/fake-child 负控，作为残余风险可接受；但 M1/M4/M5/M6 所列权威行为和负控不能再用“双方一致”替代。
4. **当前 pinned 依赖事实与计划的复用方向一致。** workspace/pump 已有 sha2、bigdecimal、ureq、rustls 的固定声明，Cargo.lock 也有相应精确版本；无需新增 sha2 或其他依赖。这里只需修正 S1 的残留文字并完成实际 cache/API probe。
5. **C1 PASS 不等于 M1 acceptance、也不继承 B3 的 C2 handoff，表述一致。** 所审计划对 B3 receipt SHA 的引用与 `v25/README.md:170-176` 相符。后续只需保持这些 scope exclusions 进入 receipt、README、matrix 和 ledger。

## Verdict

总体架构可保留，修正也均有明确落点；但当前稿同时存在 oracle 语义偏差、强制生命周期/facts 缺项、真实语料无法按文绑定，以及 gate/收口命令自相矛盾。**在完成 M1–M12、并重新核对对应命令与矩阵前，不应开始正式实现或签发 C1 PASS。**

Verdict: READY_WITH_FIXES

---

# Bounded re-review（2026-11-28，修订后计划）

修订后计划：`docs/plans/v25-m1-c1-provider-history-pricing-plan-2026-11-28.md`
修订后计划 SHA-256：`1bd072d41738b19959348dc3260fe56fd4ab014b4470d84c8aaea33bb0087a55`
首审计划 SHA-256：`0757d7f8e818c0a731638e7ef185dc9e2919ba63cbbd6b5dac0ace53aa1d03c5`

## Re-review Scope

本轮只核对首审 M1–M12/S1–S8 是否被正确解决，以及修订是否引入新的自相矛盾或权威冲突。未实现或构建代码，未运行产品 gate，未访问网络或真实 provider，未修改计划，未做 Git 写操作。以下行号均属于上述新 SHA 绑定的修订后计划。

## 逐项状态

| 项 | 状态 | 核对结论 |
|---|---|---|
| M1 deadline/guard/生命周期 | **partial** | 共用 guard、ticket/epoch、共享 latch、迟到 completion、D+J watchdog、完整 Fake/子进程矩阵及资格/锁/债务检查已写入（L204–286、L397、L475）。但 R1 的 probe 通过条件与主任务 join 表示仍未闭合。 |
| M2 TransportFacts/raw/partial facts | **resolved** | `ResponseFacts` 独立于结果分类，错误/超时也保留 status、完整或部分 bytes、metadata、wall_ms；`CompletionFact::Late` 不再擦除迟到 completion，KnownNotSent 也要求零 HTTP-write 证据（L228–275）。 |
| M3 build/interpret 输入与 PreparedCall | **partial** | credentials presence、body ceiling、reserve/max、pricing instant 和完整 ProviderOutcome 已补齐（L152–185、L290–309）。但 R2 的 `messages` 被定义成与 Python oracle 相反的 wire-shape 前快照。 |
| M4 history oracle 语义 | **resolved** | 合法首 seed、无 seed 空前缀、orphan 不投影、重复结果保留及同 ordinal 的 journal 稳定顺序均与 worker 对齐，三个新发明错误已删除（L313–325）。 |
| M5 pricing frozen case 分派 | **resolved** | 21 quantize + 15 arithmetic 已按 kind 分派，低层可返回 InvalidOperation，公开 wrapper 才映射 None；任意精度 count 与 frozen 字符串输入也已明确（L329–366、L351–363）。 |
| M6 TZif 差分 | **resolved** | 全部 transition±1s、首尾 aware、非 UTC aware、日期边界、1986–1991 DST、异常分层及固定 footer 实证均已纳入（L365–366、L395）。 |
| M7 scenario/HostJournal 绑定 | **resolved** | 55 个 pointer 与原 case ID 多重集绑定、v6 applicability 交叉核验、五个族级 target、显式 source-file→family profile，以及真实临时 HostJournal 文件均已写清（L76–82、L325、L388–408）。 |
| M8 四 phase/唯一 receipt/OS guard | **partial** | 单次自包含 `--phase l2 --seeds 0,25`、唯一 acceptance receipt、四快照、参数耦合、合计预算和 guarded uv/Cargo 命令已统一（L418–431、L520–597）。但 R3 的 guard profile 创建顺序使其前置命令仍不可按文执行。 |
| M9 identity/source-control 完备性 | **partial** | v25 include/exclude、外部语义输入、C1 专用 R1–R9、四快照及 closeout blob 核验已补齐（L425–426）。但 R4 的计划 Result 后写与整文件身份绑定冲突尚未解决。 |
| M10 pre/post-probe 签署环 | **resolved** | S0 只签固定输入与 probe 授权，实际结论在 S2 后、S9 前签署并绑定 probe/review SHA（L63、L481–483、L626–630）。 |
| M11 Cargo target/features | **resolved** | 两个 test target 均有 required-features，cargo metadata/no-run/check 负责证明 target 闭集，live-http 不再选择 Fake driver（L410–416、L440）。 |
| M12 matrix/ledger/README 收口 | **resolved** | matrix、ledger、Result/评审对账已纳入 S10；README 只写 candidate/WIP head 和符号化 closeout，不再要求写入自身 commit SHA（L448–451、L491、L603–609）。R4 是新增的 identity 顺序问题，不重开原自身 SHA 缺陷。 |
| S1 sha2 残留依赖分支 | **resolved** | 已明确复用现有 pin，禁止新增或修改依赖（L440、L460）。 |
| S2 SECRET poison/env/扫描 | **resolved** | 编码前 header/body、env、stdout/stderr、错误串均入扫描；真实凭据剥离，poison 在隔离 expected-fail 子运行，正式 store 命中后停止写 receipt（L282–286、L396、L429）。 |
| S3 B0 四 ID/两链/三 digest | **resolved** | 四个 golden case ID、两条完整链、三个唯一 digest 及独立移植输入均已明确（L69–70、L397、L406–408）。 |
| S4 reference import/self-check | **resolved** | 最小白名单已加入 sys/argparse/pathlib，独立 `--self-check` 与 0/1/2 退出码明确（L368–373）。 |
| S5 旧 stage 回归边界 | **resolved** | 默认当前 workspace/pump 测试、保护字节和 owner 选定回归，不再把旧完整 L2 放大成每 slice 义务（L479、L599–601）。 |
| S6 Git 授权表 | **resolved** | 首次 Git 写前必须冻结 base/branch/WIP/probe/closeout/push 闭表，并明确 kernel 与 B3 本地 stage 偏差不是通用授权（L511–516）。 |
| S7 cfg-aware/故障输入 | **resolved** | 隐藏环境开关与 identity 内确定性故障输入已区分，网络检查采用 cfg/依赖图/实际产物合取，符号扫描只作辅助（L412–416、L426）。 |
| S8 live-http 范围变更 | **resolved** | 移出 M1 或改变实现路线均需具名 kernel/D 修订、C1/G 映射和独立审查（L107）。 |

**汇总：resolved 16 项，partial 4 项，unresolved 0 项。** S1–S8 已全部解决；只剩下列四个局部接缝。

## 残余问题与最小修正

### R1（M1）：probe 实际列五项却仍按“四项通过”，主任务 join 也没有无歧义字段

- **计划落点**：Q3 L88 称“以下四点”，但 L90–94 实际列出 1–5 项；§6.1 L383 的 P-UREQ 通过条件仍是“四点全部编译通过”，停止码表 L100–105 也只有四类。这样第五项 TLS identity/D-flow 静态核验可以被漏掉而仍判 probe PASS。另在 L230–240，`main_termination` 与 `joins: BTreeMap<HelperId, Mono>` 并存，主任务是否/如何 join 没有明确字段或键。
- **权威/一致性证据**：第五项正是首审 M1 要求补入的证书与 D-flow 合同；completion-recovery `docs/plans/v25-m1-completion-recovery-2026-11-12.md:388` 要求主任务 completion、主任务终止、所有 helper 终止、全部 join 是不同事实。
- **最小修正**：把 Q3/P-UREQ 统一改成“五项全部通过”，给第五项指定现有或新增具名停止码；将主任务 join 设为独立字段，或把 joins 的键改为能明确包含 main task 与所有 helper 的封闭 TaskId 类型。无需改变已选 transport 路线。

### R2（M3）：`PreparedCall.messages` 应是 provider wire shape，而不是 wire-shape 前快照

- **计划落点**：§4.2 L168 写“`messages`：provider wire shape 前的完整消息快照”。
- **证据**：`v24/host/deepseek.py:226-230` 先构造 `provider_messages = self._provider_messages(messages)` 并放入 body；`:252-258` 的 PreparedCall 明确是 `messages=provider_messages`。
- **最小修正**：将该字段改成与 body 相同的 provider wire-shape `provider_messages`。若实现还需要 journal-shaped messages，可另设具名字段，但不能用它替代 oracle 的 PreparedCall.messages，否则 history/to_journal/后续差分会得到不同语义。

### R3（M8）：deny-network profile 的创建晚于首次必须使用它的 S2/构建命令

- **计划落点**：§6.4 L423 与 §10.2 L537–552 要求所有 probe/build 都使用 `v25/gate/c1_deny_network.sb`；S2 在 L483 就执行 compile-only probe，S3–S7 也可并行构建，但 S8 L489 才写该 profile，文件表 L447 更把其顺序标成 S9。§10.3 L563 的 reference self-check 也依赖同一文件。
- **证据**：这是修订后计划自身的执行顺序事实；文件不存在时 `sandbox-exec -f` 无法启动，因而 S2 及其并行 slice 不能满足自己的 guard 合同。
- **最小修正**：把 guard profile 的创建与字节 pin 前移到任何 S2/S3–S7 构建或 probe 之前的独立步骤，文件表同步改为该步骤；S8 只验证/复用它，S9 再把最终字节纳入 candidate identity。不要在 profile 尚未存在时临时裸跑 uv/cargo。

### R4（M9；不影响 M12 原缺陷已关闭的结论）：S10 修改已纳入 identity 的计划整文件，造成候选后漂移

- **计划落点**：§6.4 L425 将“计划/附录”纳入 identity，并要求 closeout 后逐 include 核 `HEAD:<path>` blob；§7 L448 将计划列为身份相关输入；但 S10 L491 与 §10.5 L608 又要求在 candidate 后修改同一计划的 Result/评审对账段。§9.2 L514 的失效列表虽未列计划，但 L425 的字节核验仍会因整文件变化而失败。
- **证据**：resource-efficient 允许在 L2 后更新动态 Result，但要求 candidate identity 与 closeout 文档阶段保持一致；同一文件的 SHA 不可能在追加 Result 前后同时等于 candidate 登记值。当前计划没有区分 frozen plan blob 与 dynamic result blob。
- **最小修正**：优先把 C1 Result/评审对账写到独立 closeout review 文件，S9 后保持本计划正文及附录冻结，并把新 Result 文件列入 closeout 而非 candidate payload。若坚持写回本计划，则必须显式定义 candidate plan blob 与 closeout plan blob 两套身份及各自核验规则，不能继续对同一路径使用单一 SHA 同时又追加内容。

## Re-review Verdict

首审的绝大部分问题已被实质修正，而非只改术语；S1–S8 全部关闭，M2/M4/M5/M6/M7/M10/M11/M12 也已关闭。剩余 R1–R4 都是局部、可证伪的合同或顺序修正，不需要重做 provider/guard/gate 总体设计。**在 R1–R4 修清前仍不应标记 implementation-ready 或直接派工；修清后可转为 READY。**

Verdict: READY_WITH_FIXES

---

# Short final addendum（2026-11-28）

最终确认计划 SHA-256：`4f2e743ed20b026c80a15889cd6ee38be2b89399b9d65bababa3127bb83dc044`

本轮只检查 R1–R4 及最后 probe target/Cargo.toml/guard profile 顺序补丁，未展开其他章节，未运行构建或产品 gate。

- **R1 — resolved。** Q3 与 P-UREQ 已统一为五项 compile/config 核验及五个停止码（计划 L88–106、L385–390）；`LifecycleFacts.main_join` 已独立于 `main_termination` 和 helper joins（L234–244）。
- **R2 — resolved。** `PreparedCall.messages` 已改为与 body 相同的 provider wire-shape `provider_messages`，journal-shaped 输入只能另设字段（L166–170），与 `v24/host/deepseek.py:226-230,252-258` 一致。
- **R3 — resolved。** S2 首先创建并字节固定 deny-network profile，在它存在前禁止正式 uv/cargo/probe；该 profile 是所有构建的共同前置，S8 只复用核验，S9 纳入 candidate identity（计划 L453、L491、L497）。
- **R4 — resolved。** 本计划及附录在 S9 后冻结，不再追加 Result；C1 Result/评审对账改由独立的 `docs/reviews/v25-m1-c1-closeout-review-<date>.md` 承载，且不回溯进入 candidate payload（L431、L455–456、L499、L617）。
- **最后顺序补丁 — 无新 blocker。** probe 的 `required-features=["live-http"]` target 在 S2 加入 Cargo.toml，driver 的 gate-fake target 在 S7 加入；与 guard 先行、cargo metadata target 闭集核验及既有 required-features 设计一致（L418–422、L446–448、L491、L496）。

**Final Verdict: READY。** 此处 READY 仅指修订后计划可进入后续获授权实施，不代表 C1 已实施、测试或通过验收，也不授权 Git 写、真实 provider 或网络调用。
