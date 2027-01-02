# DSH_ORACLE_PLAN · V30 K1.8 · Blood/Rust × Direct/Review 交叉与跨进程恢复 · 2027-01-02

状态：**P0 草案**。尚无 P1 Oracle 复核，无实施、无机器验收。

依赖 K1.7（已完成并通过双轮门与独立 V）。本卡只做四组合等价、binding/pin 一致与跨进程续跑；不进入 K1.9、K2、真实 provider/网络或 C17 差分。

## 1. 范围与非目标

- 做：同一 schema、同一决策点输入、同一宿主下，Blood/Rust × Direct/Review 四组合在 16 组金样上的**按操作**选择等价；Direct 与 Review 的复核轨迹不同；binding 随策略制品摘要不同、与各自 pin/点/修订一致，同一制品跨进程重算 binding 相同；首个模型调用之后重启仍从已提交点继续，不重跑前缀、不重发已执行动作。
- 不做：C17 差分（只留 `not_run`）、K2 的模式/委派/撤销/换代、真实模型与真实 provider、以最终答案文本替代独立断言、重构建 K0.2 Blood 交付件。

## 2. 已核实的源码事实（本轮只读探索）

| 证据 | 位置 | 事实 |
|---|---|---|
| E1 | [0003_k1_claim.sql:170-181](../../v30/pg/migrations/0003_k1_claim.sql#L170-L181) | 点绑定 `SHA256(domain‖canonical_frame)`，key 9 = 策略制品摘要，key 11 = 状态摘要；binding 由主机侧冻结帧导出，不从 JSONB 文本重算。 |
| E2 | [0004_k1_accept.sql:221](../../v30/pg/migrations/0004_k1_accept.sql#L221)、[:322](../../v30/pg/migrations/0004_k1_accept.sql#L322) | 状态 ≤64 KiB；实际加载制品摘要与 pin 不符 → `BAD_LOADED_POLICY`。 |
| E3 | [0007_k1_review.sql:1588-1716](../../v30/pg/migrations/0007_k1_review.sql#L1588-L1716) | `answer-candidate` 点已由产品代码提供 `ask(review-only)` 与 `publish` 两类选项；强制复核变体与仅发布 p5 已存在。 |
| E4 | [runner/lib.rs:119-221,309-333](../../v30/runner/lib.rs#L119-L333) | 同一 `load`/`decide` 宿主：静态准入（零 import、唯一导出、ABI 等价比对）与规范帧校验；`fixture` 入口仅测试驱动可用。 |
| E5 | [host/claim/dispatch.rs:90-129](../../v30/host/claim/dispatch.rs#L90-L129) | 生产派发端口只读 profile/policy/input，复核 pin 图与输入引用、binding 回显，返回 class/code/selection；对策略文件路径无语言假设。 |
| E6 | [probes/policy/guest_policy.rs:8-9,116-234](../../v30/probes/policy/guest_policy.rs#L116-L234) | 手写 canonical ABI 的 Rust no_std 参考实现（`--cfg policy_direct|policy_review`），**探针，不可被产品导入**。 |
| E7 | [plugins/policies/direct/policy.blood:2](../../v30/plugins/policies/direct/policy.blood#L2) / [review:2](../../v30/plugins/policies/review/policy.blood#L2) | 两件 Blood 策略仅 `REVIEW` 常量不同；构建期替换关系已由 K0.2 gate 断言。 |
| E8 | [vigoo.lock:54-60](../../v30/contracts/build/vigoo.lock#L54-L60) | 两份 Blood 策略源码与制品摘要已冻结：`b83d0225…`/`26f24a37…`；交付 `direct.wasm ee2dffa0…`、`review.wasm 34009212…`。 |
| E9 | [test_engine_admission.py:302-330](../../v30/tests/k0/test_engine_admission.py#L302-L330) | 16 组金样已按 fixture 入口在两件制品上执行，比较操作族、`next_state` 与回显点字段（不比较 offer ID）。 |
| E10 | [test_review_batch.py:134-136,489-500](../../v30/tests/k1/test_review_batch.py#L134-L136) | K1.7 专项门已按 case 切换 slot 1 的两件 Blood 制品，并在 p4 断言 Direct 取 publish / Review 取 review-only。 |
| E11 | [test_effect_boundary.py:164-190,231-234](../../v30/tests/k1/test_effect_boundary.py#L164-L190) | Blood owner 是单次进程 tick，重启后已有"不重发"断言；跨进程续跑只需编排既有二进制。 |

## 3. 缺口（本轮无代码改动）

1. 无 Rust 产品策略：`v30/plugins/policies/**` 只有 Blood 两件；`probes/policy/guest_policy.rs` 不可导入。
2. 无 Rust 构建/回执接缝：`engine.lock.json` 的 `artifact_sha256` 集合被硬断言为 `{direct,review}`，K0.2 `build.json` 逐字节比较，不能并入。
3. `v30/tests/k1/test_cross_language.py` 不存在。
4. 无任何门在同一场景上跑四组合矩阵；现有分别为 2 制品×16 向量（无 PG）与单制品×PG 场景。

## 3.1 反例探索的额外事实与修正

| 证据 | 位置 | 事实 |
|---|---|---|
| E12 | [contracts/README.md:3,7,9](../../v30/contracts/README.md) | 金样的 `binding` 是研究探针值、**不是**产品 CBOR 身份；`expected.json` 只表达操作语义与 fault，**从不含 offer ID**；K0.1 不证明 Blood 与 Wasmtime 等价。 |
| E13 | [expected.json](../../v30/contracts/golden/decision/expected.json) 与 `decision-07/14` | 差异只在 `decision-07..11`；**金样缺"state `[1]` 且同时给出 publish 与 review-only"的向量**（07 有两个选项但 state `[]`，14 有 state `[1]` 但只有 publish）。必须另加派生向量，否则无法证明复核后不再复核。 |
| E14 | [test_engine_admission.py:313-326](../../v30/tests/k0/test_engine_admission.py#L313-L326) | K0.4 只跑两件 Blood，无 Rust；且只按操作族比对，不断言金样 ID。 |
| E15 | [kernel/accept/README.md:3](../../v30/kernel/accept/README.md#L3) | `accept` 信任求值调用方给的 `loaded_policy_digest`；"缺件不换最新版"的真实执行点是 runner/dispatch 的精确摘要校验，不能用 DB-only 用例冒充。 |
| E16 | [roadmap/workflow.py:115](../../docs/designs/v30/roadmap/workflow.py#L115) | 已记录"Rust 1.99.1 宿主缺 `wasm32-unknown-unknown`，需确认单独钉住的 guest 工具链"。 |
| E17 | 本机实测 | `1.99.1` 仅 `aarch64-apple-darwin`（`rustc 1ba7bb8e…`）；`1.100.0` 有该 target（54 文件，`rustc 574f8ce1…`）。二者摘要不同，不能互换宿主 pin。 |

## 4. P0 草案

### 4.1 唯一写者与文件

- 新增 Rust 产品策略 `v30/plugins/policies/rust/guest_policy.rs` 与 `v30/plugins/policies/rust/package.builder.md`（构建说明），手写 canonical ABI，`--cfg policy_direct|policy_review`，零 import、零 capability。不得 `include!`/复制探针文件路径；允许同构重写并声明来源为 K0.4/WIT 合同。
- 新增独立 pin `v30/contracts/runner/rust-policy.lock.json`（不改 `engine.lock.json`、`vigoo.lock`、K0.2 `build.json` 字节），记录宿主 `rust_toolchain=1.99.1`、guest 工具链、wasm-tools、WIT 摘要、两件 Rust 制品摘要与源码摘要。
- 新增门 `v30/tests/k1/test_cross_language.py`。
- 允许的最小改动：`test_start_pin.py` slot 1 选择（若需注入 Rust 制品）——须保持既有 K1.2 断言不变，只作参数化。
- 不改 `0001–0007` 字节、K1.1–K1.7 gate 断言、PG schema。

### 4.2 两段验证（显式分开，不合并声称）

- **A 段（16 组金样 × 4 制品）**：用 K0.4 同一 `load`/`decide` 宿主与同一 fixture 入口，对 16 组输入逐组断言：Rust 与 Blood 在同一 mode 下 class/code/操作族/`next_state`/回显点字段相同；Direct 与 Review 的差异严格等于 `expected.json` 的差分位置（decision-07..11）；不比较 offer ID，只按操作族核对。
- **B 段（PG 单场景 × 4 制品）**：复用 K1.4/K1.7 的 claim→accept→（复核）→结算脚手架，在一个 5 点运行上对四组合分别执行：slot 1 换成对应制品，断言 binding 随制品摘要不同、与 pin/点/修订一致；`runs.state_frame` 是后续帧的状态来源；Direct 在 `answer-candidate` 取 publish 一次成终态，Review 先取 review-only、状态 `[1]`、复核后取 publish，两者轨迹不同。
- **C 段（跨进程重启）**：同一运行在**第一次模型调用已提交**后杀掉宿主进程（正常退出并重新启动新进程，不伪造发送），新进程从已提交点继续：点号/修订/binding 连续、无前缀重跑、无重复发送、无第二次模型调用。

### 4.3 反例（逐条机器判定，注入 + 期望码 + 零写入）

| # | 注入 | 期望 |
|---|---|---|
| N1 | 重启后对已消费的 p1 重新 `claim_decision_v1(run,1,新键)`；同一 session 再 `start` | `POINT_NOT_OPEN`/`CONSUMED`、`ACTIVE_RUN`；p1 决策/事实/effect/authorization/run 各仍为 1，零新增 evaluation/offer/fact；随后 p2/p3 正常接受 |
| N2 | claim 后删除私有 store 中精确策略文件；再放入"更新版本"同路径诱饵 | dispatch `refusal:ARTIFACT_BLOCKED`、`call_started=false`、零 accept/effect/state 写入；放回原字节后成功；诱饵仍被拒 |
| N3 | 用 `to_jsonb` 文本重算 binding；进一步自洽伪造 `decision.binding=J`、再替换 `snapshot_frame` 为 JSON 文本 | 前两例 `BAD_BINDING`；第三例 `BAD_SEAL`/`BAD_BINDING`；全部零写入；恢复真实帧后接受 |
| N4 | 四组合跑 `decision-08/09` 与派生 ID 重映射；生产 p4 注入 `selected=41`；强制 p4 注入 `selected=1` | 精确操作与**重映射后** ID；`BAD_OFFER`；`REVIEW_REQUIRED`；零写入 |
| N5 | 派生"state `[1]` 且同时给 publish 与 review-only"的向量（金样缺此格）；p5 用陈旧 state `[]`/p4 帧 | Review 取 **publish**、`next_state=[]`；p5 key 11 = `sha256([1])`；陈旧 state → `BAD_SEAL`/`FROZEN_STATE_INCONSISTENT`；陈旧 revision → `STALE_REVISION` |
| N6 | 同一 run/输入，可选复核，分别跑 Direct 与 Review | Direct：4 决策、零 review effect、p4 发布；Review：5 决策、一个 review effect + 一个 review 收据、p5 发布；两者正文一致；p5 前公开流零草稿 |
| N7 | 四制品 × 16 向量 × 两 mode，同宿主 | 同 mode 内 Blood 与 Rust 的 `(class, code, 操作族, next_state, 精确 ID)` 全等；制品摘要两两不同；零 import、唯一导出；WASI/ABI 漂移被准入拒绝 |
| N8 | 帧级四制品差分（仅 key 9 不同）；换用另一组合的 `loaded_policy_digest`/binding；重启后同制品同点同修订 | 四个互不相同的 binding；原 pin 回显一致；`BAD_LOADED_POLICY`/`BAD_BINDING` 且零写入；重启后 binding 相同、p4 与 p5 不同 |
| N9 | 强制复核点跑 Rust Direct；再注入 publish | Rust Direct `no-choice`（策略不适用）；注入 → `REVIEW_REQUIRED`；零写入、零公开流 |
| N10 | 沙箱 `(deny network*)`、仅合成 owner、无 provider key | witness `inet_denials=8`、私有 Unix 允许、外部 Unix 拒绝；`not_run` 含 K2/provider/network/C17 各项 |

### 4.4 容量与两轮

- 本轮实测空余 **16937 MiB**：`preflight --peak-gib 6` 通过，`--peak-gib 7` 被拒。因此**不重建 Blood 交付件**（K0.2 重建按 ≥8 GiB + 10 GiB 预算），只读消费已核验的 `direct.wasm`/`review.wasm`；Rust 与宿主构建须留在 6 GiB 峰值内。
- 两轮各用全新私有 root/PGDATA/Unix socket/store，四组合各独立 session/run；轮末归一化 `(point, revision, fact_kind, fact_ref, state, offers, selected_id/op, next_state, binding, policy_sha, frame_sha, effect family/ordinal, receipt 数, stage)` 并要求两轮相等。
- 主流程必须与反例同 harness 且全绿，不得靠禁用功能让反例通过。
- 公开证据只留摘要/计数/码，私有路径与原始日志留 0700/0600 本地。

### 4.5 未决（需 P1 裁决）

1. ~~Rust guest 工具链~~ → **已由离线实测收敛（仍请 P1 确认这是唯一合规选项）**：`1.99.1` 对 `wasm32-unknown-unknown` 直接报 `E0463`（无 std），且本机 `~/.rustup` 无该 target 的离线组件，补装需下载 → 禁止。因此只能在新 pin 中单列 `1.100.0` 作 **guest** 工具链，宿主 runner 仍钉 `1.99.1`；两者不得互换。
2. 16 组中 decision-13/15/16 无法由产品帧表达（state `[2]`、1 字节 binding、0 步 0 选项），只能走 fixture 入口；A/B 分段已实测可行，需 P1 确认这不构成"用最终文本比较替代独立断言"的降级。
3. PG 场景所需的 `model-batch`/`tools-done`/`known-failure` 点仍借既有 trusted later-fact fixture；须在门中显式标注非产品派生。
4. 新增 pin 是否必须扩展 `v30/contracts/manifest.toml`（会触发 K0.4 回执刷新）；默认不扩展，改由 K1.8 门单独读取新 lock。

## 4.6 已实测的可行性证据（私有 scratch，非产品改动）

在 `/private/tmp/pg30-k18-toolchain-probe.54E7E351` 内，用 `v30/probes/policy/guest_policy.rs` 的**副本**（不在产品路径，未被修改）做判别实验：

- `rustc 1.99.1 --target wasm32-unknown-unknown` → 退出 1、`E0463`（缺 std），确认选项 (a) 离线不可行。
- `rustc 1.100.0` 编出两件 core，经锁定 `wasm-tools 1.264.0` 对 `harness.wit` `embed`+`new`+`validate` 全部通过；组件零 import、导出集合符合合同：
  - direct：core `c40f90ae…`，component `500e58ae86d46ac612c6b2c225a73bf7a00dbb1183669fe7b2ee488d2e16029c`
  - review：core `d60f07bc…`，component `1c6a15aa0201963555b45191cc1412ed616be11db2c04edaf74123fbac7f38da`
- **同一 K0.4 宿主**（用 `test_engine_admission.stage_build` 现场构建的 fixture driver，二进制 `cf2f22cb…`，与 K0.4 已发布 fixture 二进制摘要一致）准入两件 Rust 制品，并对 16 组金样逐组比对：**两件制品均 0 失败**。选中序列：
  - direct `[21,22,23,-,-,-,41,41,92,41,-,-,-,41,-,-]`
  - review `[21,22,23,-,-,-,73,41,938,-,73,-,-,41,-,-]`
  即 08/09 的 ID 互换/重映射下仍按**操作**选择，硬编码 41/73 的策略会在此失败。
- **补上金样缺失的派生格**（`decision-07` 输入 + `state=[1]`，同时给 publish 与 review-only）：两件制品都选 **publish 41**、`next_state=[]`，证明复核后不再进入第二次复核。

结论：K1.8 的 A 段（16 向量 × 4 制品）与"state `[1]` 派生格"在本机离线可执行，且 Rust 侧协议前提成立；但**产品 Rust 策略源码、制品 pin、B/C 段与门文件仍未创建**，本轮不做实施。

### 4.7 追加的负例与控制（同一私有 scratch）

- **N9 强制复核（Rust）**：p4 只给 `ask(review-only)`（`steps=1`、`tokens=1024`）时，Rust Direct 返回 `fault:no-choice`（策略不适用），Rust Review 选中 **73** 且 `next_state=[1]`。两件制品 `surface.imports=[]`、`exports=['pgagent:harness/policy@0.1.0']`。
- **保留 token 是必要条件**：同一输入把 `tokens_left` 置 0，Rust Review 也返回 `no-choice`。这与 K1.7 的"强制复核专留 1 step/1024 token"一致；门里必须给出该专留，不能用 0 预算冒充策略拒绝。
- **篡改制品拒绝**：把组件末字节翻转、但仍传入真实摘要 → 准入 `ARTIFACT_DIGEST`、`call_started=false`（若同时把摘要也换成篡改值，则会合法准入——所以"拒绝"用例必须固定期望摘要）。



## 5. 本轮已完成与未运行

已完成（只读、无副作用）：

- 两路独立原生只读探索：实现接缝（E1–E11）与反例/门（E12–E17、N1–N10），均记录了确切路径与行号，并区分已验证事实与推断。
- 本文 P0 草案：写域、A/B/C 三段验证、10 条反例、容量与两轮口径、5 个待裁决问题。
- 容量实测：16937 MiB；`preflight --peak-gib 6` 通过、7 被拒；据此确定"不重建 Blood，只用已核验交付件"。

未运行 / 阻断：

- **P1 Oracle 复核未执行**：本会话工具面只有 RepoPrompt 的 `bind_context`/`manage_workspaces`/`app_settings`，没有 `oracle_send`。按 `roadmap-oracle.md` §5，不得降级为自审或伪造裁决，因此 K1.8 停在 P0。
- 无 Rust 策略源码、无 Rust 制品/pin、无 `test_cross_language.py`、无跨进程重启 harness、无四组合 PG trace。
- 无构建、无链接、无 PG、无暂存/提交/推送；C17 差分与 K2/provider/network 全部 `not_run`。
- 金样 `binding` 为探针值、`expected.json` 无 offer ID，这两点意味着 B 段必须用真实 SQL 帧与派生 ID，不能直接复用金样身份。


## 6. P1 独立复核（已执行一次）与 P2 采纳

- 通道：RepoPrompt CE 由用户当次授权重启后恢复；单一主 Oracle，`additional_oracle_models=[]`，`mode=plan`、`new_chat=true`、后台专用页 `K1.8 — P1 独立计划复核`（context `64455319-7973-419B-B544-F247A65F1773`，未切焦点、未 fork、未改用户选区之外的东西）。
- 输入：选区 15 个文件（约 18k tokens），含本草案、K1.8 卡、core §4/§7、两件 Blood 策略、探针 Rust、runner、dispatch、金样、engine lock/profile、K0.4 与 K1.3 门。
- 私有回执：`prompt-exports/oracle-plan-2027-01-02-105911-untitled-chat-def5b8-8629.md`，`sha256 158d0dc2401af06acc9e081243bd9118dffd2edd300bffb683906559351f4c7a`，37,038 bytes。实际模型名不可见：记 **unknown**。
- **裁决：NEED_INPUT**（方向保留、草案不能直接实施）。

### 6.1 采纳（Oracle 有效部分）

1. 保留 A/B/C 分层与**独立 Rust 构建锁**，复用 K0.4 宿主与 K1.3 规范帧验证，不重构 runner、不改迁移与冻结合同。
2. 推翻三处草案假设：金样结果基线（我按 `expected.json` 逐 mode 比对本身没错，但"跨轮比较原始身份"不可成立）、跨轮原始身份比较、以计数相等证明恢复。
3. 要求金样与 ID 重映射的期望**独立于实现生成**，不得用候选实现反推期望。
4. 恢复证明必须绑定"前缀未重跑"的具体证据，而不是仅计数相等；Review 的非空状态必须跨进程恢复。
5. 未来门入口建议 `v30/tests/k1/test_cross_language.py`，沿用 K1.3 的显式输入参数并新增 `--guest-rustc`（未执行）。

### 6.2 驳回/修正

- Oracle 认为"金样结果自相矛盾"：原因是它只看到部分金样文件；实际 `expected.json` 与 16 个 `decision-*.json` 一致，K0.4 已在两件 Blood 上跑通。此项按本地实测为准。
- Oracle 说"当前选区无法确认 K1.7 入口"：实际两者都在——`test_review_batch.py` 是七例专项门，`test_review_private.py` 是最终双轮门（25 案矩阵），K1.7 以两者共同验收；下轮补件时一并给出。
- Oracle 的"帧表达能力判断错误"未给出可核对的具体反例，暂不采纳，按本地 N1–N10 与实测为准。

### 6.3 待补件（P2 下一步，只需片段，不扩大卡范围）

| 优先级 | 材料 | 用途 |
|---|---|---|
| P0 | `v30/contracts/wit/harness.wit` 全文 | 正式 ABI 布局与判别值 |
| P0 | `v30/contracts/manifest.toml`、`v30/contracts/runner/engine.lock.json` | 构建锁交叉校验与金样来源 |
| P0 | `v30/tests/k1/test_start_pin.py`（`inputs`/`Gate.provision`/`once`）与 `test_schema_writer.py`（`cluster`/`GROUPS`/`run_child`/`offline_profile`） | Rust 制品如何进入真实静态 pin；新进程如何重连既有私有 PG |
| P0 | `0003_k1_claim.sql`、`0004_k1_accept.sql`、`0005_k1_effect_boundary.sql`、`0006_k1_settle.sql` | 真实帧 oracle、陈旧状态与错误 binding 的精确拒绝码、owner tick 参数与恢复切点 |
| P0 | `v30/tests/k1/test_effect_boundary.py`、`test_settle.py`、`test_review_private.py` | 实际发送观察、结算后继、最终门入口 |
| P1 | `0007_k1_review.sql` 与 `test_review_batch.py` 关键片段 | 四组合真实轨迹、受信夹具边界 |
| P1 | `v30/probes/languages/.../refcodec` 或 `v30/contracts/tools/refcodec.py` 的 `seal`/`verify`/`inspect`/`project` 合同 | 正常入口桥接覆盖集合 |

在补件并由主代理核对原文之前，**不进入实施**；未构建、未跑 PG、未暂存。

## 7. P1 补充复核（第二次，同一卡）与 P2 采纳

- 通道：新建 `untitled-chat-2A9DD6`，`mode=plan`、`new_chat=true`、`export_response=true`，仍是单一主 Oracle。
- 选区改为**真实源码切片**（不再由我转述）：`harness.wit` 1–40、`manifest.toml` 全文、`test_start_pin.py` 57–250、`test_schema_writer.py` 79–250 与 664–700、`0003` 36–236、`0004` 127–528、`0005` 183–357、`0006` 82–330、`0007` 1705–2044、`refcodec.py` 147–330。
- 私有回执：`prompt-exports/oracle-plan-2027-01-02-111711-untitled-chat-2a9dd6-d44d.md`，`sha256 231dd3cd8c421af5ece86aeff5c705856aa3371e5928b7fcbc724ba1d614c82f`，35,687 bytes；模型名 unknown。
- 裁决：**分层可冻结，完整签署仍 NEED_INPUT**（它要求 0007 的 1–1704 行、WIT 尾部、K1.7 最终入口）。这些我在本地有完整源码，按下述"以实文为准"处理，不再发起第三次咨询。

### 7.1 采纳（并已按源码核对）

1. **独立 Rust 锁，不扩 manifest**：`test_start_pin.inputs()` 第 68 行把 `policy[0]` 直接作为第一片叶子，改 manifest 会连带改变 profile 与 bundle 身份，给 B 段引入额外变量。→ 已按此落地。
2. **A 段期望单向**：先机械生成 32 条 `(mode, vector_id)` 期望，再展开成 64 格；期望生成器不得调用任何策略，worker 不得读 expected。
3. **五点是有向业务拓扑，不是四组合都走五点**：Direct 在 P4 结束，只有 Review 进入 P5；不得给 Direct 人为造第五点。
4. **binding 不能跨 run 直接比**：必须做单变量反事实——冻结同一 P1 帧，只替换字段 9（策略摘要），重封后 binding 必须变，且旧 binding 验证新帧得 `BINDING_MISMATCH`。
5. **C 段切点**：首次模型 effect 的 `settle_v1` 提交并只读回执确认之后、领取 P2 之前强杀 worker；前缀不重跑用**主键集合 + 原始字节**逐项比对，不用计数。
6. **不重发必须有独立观测**：在与 worker 生命周期无关的 owner 调用入口记录每次实际动作，重启后该 effect 不得出现第二条记录，也不得重建前缀换 effect 重发。
7. **第二切点**：Review 还要在 P4 ReviewOnly 已结算、P5 已开放未领取时再杀一次，证明 `state=[1]` 跨进程恢复。
8. **Publish 走 `publish_check_target_v1` → 宿主校验 → `record_publish_check_v1`**，不得由测试直接写 `publish_artifact_check`。
9. **request_key 分三类**：格式非法 → `INVALID_REQUEST`；`claim_decision_v1` 复用冲突 → `CONFLICT`；其余写入口复用冲突 → `KEY_CONFLICT`；另测三种合法 replay（`NULL`、`LIVE_WITNESS`、`RECEIPT_READBACK`）。

### 7.2 修正 Oracle 的两处事实错误（按源码）

- 它说"0004 拒绝 Review/Publish、0006 只收 118/128 字节证据"：这是只看到切片所致。`0007` 第 91 行把 `0003` 的 `claim_decision_v1` **改名**为 `k17_claim_started` 后重装同名分派函数；`record_outcome_v1` 在 `0007` 用 `CREATE OR REPLACE` 重写，证据长度接受 `118/128/150` 与 `198..202`。因此 B/C 必须调用 **0007 的活函数**，不能按 0004/0006 的早期分支推断返回码——这一点它的告诫成立，但依据要换成"0007 重装"。
- 它把 `accept_v1` 说成 0007 独有：`0004` 第 127 行与 `0007` 第 686 行同为 9 参数签名，活实现是 0007 的。

### 7.3 D0 细节（我自决，不改验收口径）

- 门入口沿用 `v30/tests/k1/test_cross_language.py`，拆出 `k18_oracle.py`（期望生成/比较/判定器自检）与 `k18_worker.py`（真实执行，不读 expected）。
- 锁里把"构建配方"内联为 `build.recipe` 并用 `recipe_sha256` 固定（Oracle 建议单独 `build.report`，但离线无可信报告来源，内联更可验证）。
- `guest_target_lib` 记录 1.100.0 target 库目录的 `file_count` 与整体清单摘要，而不是逐文件映射（体量差异，强度等价）。

## 8. 本轮已落地的产品改动（未构建进 PG，未跑门）

1. **产品 Rust 策略**：`v30/plugins/policies/rust/guest_policy.rs`，`sha256 ed619eec…`。手写 canonical ABI，`--cfg policy_direct|policy_review` 互斥（同时给两个 cfg 直接 `compile_error!`），不引用 `v30/probes/**`。语义与两件 Blood 策略一致：前置事实驱动相同，Direct 在 `answer-candidate` 直接 publish，Review 先 `review-only` 并置 `state=[1]`，复核后 publish 且终态 `[]`。
2. **两件制品**（`rustc 1.100.0` + `wasm-tools 1.264.0`，`v30/contracts/build/k18-rust/`，该目录被 `.gitignore` 覆盖，仅作本轮实测）：
   - direct core `7f4bde75…` → component `8a485f72f6bbdaac99013c6da5ded17661b45f6107047629c795b8f37689775c`
   - review core `fc758b50…` → component `b77d3a74699a544eca9bb9f4169a4ce1ba466ad7ec3fd1a84dd0163fde496b58`
   - 两件 `validate` 通过、`imports=[]`、唯一导出 `pgagent:harness/policy@0.1.0`。
3. **可复现性**：在另一目录用同一配方重建，4 个文件**逐字节相同**（`cmp` 全过），说明摘要可作为锁值而非一次性偶然值。
4. **金样**：同一 K0.4 fixture 宿主（`cf2f22cb…`）准入两件产品制品，16 组 `expected.json` 的 `class` 与 `code` **全部相符、0 失败**；选中序列 direct `[21,22,23,-,-,-,41,73,92,41,-,-,-,41,-,-]`、review `[21,22,23,-,-,-,73,41,938,-,73,-,-,41,-,-]`（按操作等价，ID 随点重映射）。
5. **Rust 锁**：`v30/contracts/runner/rust-policy.lock.json`，`sha256 8de8ad19…`，含 manifest/WIT/engine/profile/fixture 宿主交叉摘要、宿主 1.99.1 与 guest 1.100.0 两个精确身份（含 `-vV` 摘要与可执行摘要）、target 库清单摘要、`wasm-tools` 身份、内联构建配方与 `recipe_sha256`、两件制品 core/component 摘要，并断言四件组件（Blood×2 + Rust×2）摘要两两不同。

仍 `not_run`：B 段真实 PG 四组合、C 段两个切点、PG 负例矩阵、两轮门、`test_cross_language.py` 本身、C17、K1.9、K2、真实 provider/网络。

## 9. A 段落地与双轮实测（本轮）

### 9.1 新增文件

| 文件 | 作用 |
|---|---|
| `v30/tests/k1/k18_oracle.py` | 只读 `manifest.toml`/`expected.json`/`decision-NN.json`，生成 32 条 `(mode, vector)` 期望并展开为 64 格；比较按**操作身份**而非 offer 数字；含判定器自检 |
| `v30/tests/k1/test_cross_language.py` | K1.8 门入口：校验 Rust 锁与 K0.4 引擎锁、从源码重建两件 Rust 制品并与锁摘要比对、复用 K0.4 `stage_build` 现场构建 fixture 宿主、跑 64 格 + 派生/强制复核/枯竭/篡改控制、跨模式反证、两轮一致 |

`k18_oracle.py` 不 import 任何策略实现；门里 `--segment b|c|all` 直接 `NOT_IMPLEMENTED` 失败，避免把 A 段当成整卡通过。

### 9.2 双轮结果（`--segment a --rounds 2`）

- 64 格全部相符：`class`/`code`/操作/`next_state` 逐项比对，0 失败。
- 16 项控制全过：派生格（07 输入 + `state=[1]` + 双选项）四组合都选 **publish**、`next_state=[]`；强制复核四组合中 Direct 两件 `no-choice`、Review 两件 `review-only` + `state [1]`；`tokens=0` 枯竭对照四组合全 `no-choice`；篡改字节配真实摘要四组合全 `ARTIFACT_DIGEST` 且 `call_started` 不为 true。
- 判定器自检：84 个变异（伪造 fault→selection 32、错 `next_state` 32、错操作 20）全部被抓，`complete=true`。
- **跨模式反证**：把 Direct 的观测拿去与 Review 的期望比对，blood/rust 各 5 个向量被判不符（07/08/09 等），说明矩阵确实区分两种策略，而不是同义反复。
- 四件制品摘要仍两两不同；宿主 `cf2f22cb…` 与锁内 fixture 摘要一致；`manifest`/WIT/engine lock/profile 任一漂移都会在开跑前失败。
- **两轮结果逐字段相同**（除轮次编号），`ROUND_DRIFT` 未触发。证据：`/private/tmp/pg30-k18-a.43371`，key digest `6f9a5b3f7c011122…`。

### 9.3 仍未做

B 段（真实 PG 四点/五点轨迹）、C 段（两个强杀切点）、PG 负例矩阵、整卡两轮，全部 `not_run`；门的 `--segment all` 仍是硬失败。下一轮按 §7.3 拆 `k18_worker.py` 接入 K1.2/K1.7 真实路径。

## 10. B/C 段接缝清点（本轮只读核对，未跑 PG）

B/C 不能靠猜接口，下面是逐条从源码核对过的可复用接缝，下一轮直接照此写 `k18_worker.py`。

### 10.1 SQL 侧（真实调用序）

| 步骤 | 函数 | 依据 |
|---|---|---|
| 建 run | `start_v1(session_id, request_key, request_frame)`，`request_frame = \x84\x01\x50 ‖ profile(16) ‖ \x58\x20 ‖ input_digest(32) ‖ mask(1)`（54 字节） | `0002` 第 56 行；`test_start_pin.Gate.reference` 第 208 行同构 |
| 领取 | `claim_decision_v1(run, point, key)` | `0007` 第 130 行（`0003` 原名被 `0007` 第 91 行改名为 `k17_claim_started`） |
| 接受 | `accept_v1(run,point,try,revision,binding,loaded_digest,offer_id,next_state,key)` | `0004` 第 127 行与 `0007` 第 686 行，活实现是后者 |
| 领 effect | `claim_effect_v1(run, key)` | `0005` 第 190 行 |
| 授权 | `authorize_once_v1(eid,attempt,epoch,fence,request_frame,key)` | `0005` 第 254 行 |
| 记录 | `record_outcome_v1(eid,attempt,epoch,fence,evidence,key)` | `0007` 第 1154 行（证据长 118/128/150/198–202） |
| 结算 | `settle_v1(eid,attempt,epoch,fence,key)` | `0006` 第 166 行 + `0007` 第 1254 行 |

绑定的构造在 `0003`：`binding = SHA256('pgagent:v30:point.binding:v1' ‖ 0x00 ‖ canonical)`，可用 `refcodec.verify(raw, expected_binding)` 独立复核。

### 10.2 宿主侧（K1.7 已经把四点跑通，直接复用）

`test_review_batch.py` 就是 B 段的骨架，关键可调用点：

- `k16 = import test_settle`，`k11..k16 = k16.k11..k16.k16`（继承 PG 集群、登录、组、`lit`/`si`/`h` 等助手）。
- `k11.cluster(pg, bundle, args.native_install)` → `(db, admin, secret)`；随后按 `k11.MIGRATION, k12.SQL, k13.SQL, k14.SQL, k15.SQL, k16.SQL, 0007` 顺序灌迁移。
- `k12.compile_tools(root,bundle,clang,sdk)` 编 CLI/host；`k13.inputs(args)` 给出 `leaves`；`k13.native_build(root,tc)` → `(dispatch, normal_runner, env)`。
- `k14.DeployedGate(db,a,root,tools,leaves)`；`abi.provision(n,cmd)`；`abi.once(n,'start',login=cmd,payload=abi.input('input',data),mask='3')['run_id']`。
- **每点执行真实策略**：`k14.runner(db,a,abi,n,p,normal,dispatch,env,receipt=None,allowed=('selection',None))`，其中 `p` 携带 `policy/run/point/revision/frame/binding/offer`；它内部用 `normal_runner` 跑策略并校验 `point_no/revision/binding/offer_id` 全对，返回 `next_state`。
- 发布资格：`accept_profile(run_id, bundle_digest, review_required, tool_cap)` 必须先由管理员静态写入；发布走 `publish_check_target_v1` → 宿主校验 → `record_publish_check_v1`。
- 结算端口：`settle` 二进制 `identity` / `ingest` / `settle` 三个 op，由 `k16` 的 `port()` 封装。

因此 B 段的四组合差异**只在 `leaves[0]`**（`test_start_pin.inputs()` 第 68 行写死 `policy[0]`，必须先替换再建 `Gate`），其余 profile/输入/预算/审核配置保持一致。

### 10.3 下一轮的最小执行清单

1. `k18_worker.py`：`import test_settle as k16` 继承 k11–k16；镜像 `test_review_batch` 的簇与迁移装配；四组合各建一次 run。
2. 先做 **B1**：每个组合断言 `sha256(component)=start_profile.leaves[0]=run_pin[agent,policy].artifact_digest=snapshot 字段 9=accept 的 loaded_policy_digest`，且字段 11=`sha256(state)`，字段 8=bundle 摘要；再用 `refcodec.verify` 复核 binding。
3. 再做 **B2**：Direct 走 p1→p4 发布终态；Review 走 p1→p5，P4 必须是 `review-only`+`state [1]`、P5 必须 publish；两点都用 `k14.runner` 真实执行，不许预置 offer。
4. **B3**：负例按 §3.19/§3.20 的码表逐条注入，并在独立观察连接上比对受保护行字节。
5. **C**：两个强杀切点（首个模型 effect 结算+回读之后；P4 复核结算之后、P5 领取之前），前缀用主键+字节比对，不重发靠独立 owner 调用观测。

### 10.4 本轮附带验证

`--segment b` 与 `--segment all` 都会硬失败（`NOT_IMPLEMENTED`），因此 A 段绿灯不可能被当成整卡通过。实测输出：`FAIL NOT_IMPLEMENTED:segment_b` / `FAIL NOT_IMPLEMENTED:segment_all`，退出码 1。

## 11. B1 身份链（真实 PG，四组合）已通过

新增 `v30/tests/k1/k18_worker.py`，`--stage identity`：为四个组合各建一条**真实** run，唯一变量是第一片起始叶子（策略组件字节），输入载荷、mask、预算、accept_profile 全部相同。

每个组合断言并通过：

1. `run_pin[agent,policy].artifact_digest` == 该组件的 sha256（四组分别是 Blood direct `ee2dffa0…`、Blood review `34009212…`、Rust direct `8a485f72…`、Rust review `b77d3a74…`）。
2. 存储目录里确实存在以该摘要命名的文件，字节与组件一致。
3. claim 返回的帧与 binding 自洽：`frame == reply[38:]`、`binding == reply[6:38]`、`refcodec.verify(frame, binding)` 通过。
4. **产品 runner**（`k13.native_build` 的 `normal` 驱动，非 fixture）在该真实帧上执行策略，并自校验 `point_no/revision/binding/offer_id` 全部匹配；B 段从此走的是产品路径而不是夹具。
5. 错制品摘要 → `bad_loaded_policy`；binding 翻一位 → `bad_binding`（均在真实 accept 路径上）。
6. 用 pin 里的策略摘要 accept 成功，run 进入 `executing`、`revision=2`。
7. 四组合的 binding 与 snapshot 帧摘要两两不同 —— 在输入完全相同时，差异只能来自策略身份。

### 11.1 【已更正】snapshot 字段 9 就是策略摘要（原记录是双哈希日志假象）

第二轮 Oracle 建议用「snapshot 字段 9 = 策略摘要」作判据，原 §11.1 曾误判它不成立。复核时查明：当时日志写成了 `hexd(bytes(fields[9]))`，`hexd` 是 `sha256(x).hexdigest()`，**把策略摘要又哈希了一次**。实测复核：

- `sha256(bytes.fromhex('ee2dffa0…'))` = `3e0b75a171b7fbe0…`（正是原日志里的 `3e0b75a1…`），其余三组也逐一吻合；
- 后续 `claim_operation` 在真实 PG 轨迹中直接断言 `bytes(ref.inspect(frame)[9]) == 制品 sha256`，四组合全部通过。

因此正确结论是：**字段 9 等于策略摘要（= `run_pin[agent,policy].artifact_digest`）**，可与 run_pin、store 实物三方一起作为身份链判据。原“字段 9 不可用作身份判据”的说法作废。

### 11.2 仍未做

B2（Direct 四点至发布、Review 五点至发布）、C 段两个强杀切点、PG 负例矩阵、整卡两轮 —— 全部 `not_run`；`--stage trajectory|restart` 硬失败 `NOT_IMPLEMENTED`。

### 11.3 B1 两轮一致性（独立簇、独立 run）

同一 `--stage identity` 连跑两次（每次全新 PG 簇、全新 run、全新 host 工作区）：

- 与运行无关的字段逐项相同：四组合的 `artifact_sha256`、`pin_policy`、`next_state`、`stage`、`revision`、`review_required`。
- 与运行绑定的字段按预期每次都不同：四组 `binding` 在每轮内部两两不同，但两轮之间不同；`offer_frame` 摘要同样随 run 变（它承诺了本 run 的 binding）。
- 因此"两轮相等"必须像 A 段一样按**语义字段**比较，而不是整份 JSON；这条已写进比较口径，避免下一轮误判。

证据：`/private/tmp/k18-b1-2rounds/`（`r1.json` `de24c66b…`、`r2.json` `1b87b56d…`，key `1cd99f76f2300af9`）。

B2/C 仍未做；`--stage trajectory|restart` 继续硬失败。

## 12. B2 进展：真实 owner 路径已接通到拒绝点

`k18_worker.py --stage trajectory` 已能：编出 K1.7 的 owner 组件（`test_review_batch.build(args, owner_root)`，日志 "Built private, pinned Blood/C predecessors and settlement adapter."）、建簇、灌 0001–0007、起真实 run、领 p1、用产品 runner 执行策略、accept，然后调用真实的 `agentd-candidate`（不是夹具）去领 effect。

当前停在 owner 的第一步：

```json
{"status":10,"code":"CLAIM_REFUSED","trap":0,"sends":0,"effects":0,
 "writer_status":-1,"observer_status":-1,"sqlstate":"","results":[]}
```

`writer_status=-1` 表示 owner 连写连接都没建立。已排除的：二进制存在且可执行、`settle` 端口未触及、store/profile/publications 由 `abi.provision` 建好、execution 登录与 `.pw` 文件已写。

**最可能缺的一步**：K1.7 在起 owner 前会显式登记执行业主

```
INSERT INTO pgagent_v30.execution_owner
SELECT '<sid>', oid, rolname, '<owner_id_uuid>', 7 FROM pg_roles WHERE rolname='<exec login>';
```

`k18_worker` 目前没有这行，owner 因此没有可用的作者身份（写连接初始化即失败）。下一轮先补这条登记，再重跑 `--stage trajectory`。

已固化的实现要点（避免重复踩坑）：

- owner 构建必须用**独立子根**（`root/owner`），否则与 `k12.compile_tools` 的 `root/build` 冲突。
- 组件产物就在该子根下（`agentd-candidate`、`settle`），不在 `compiled/` 里。
- 每个组合的 `abi.seq` 要错开，否则 `c1` 工作区重名。
- `accept_profile` 必须由管理员在 accept 前静态写入。
- owner 失败时把 stdout/stderr 落盘并在错误里带 240 字符尾巴，否则只能看到退出码。

### 12.1 补上执行业主登记后，p1 闭包已跑通（blood:direct）

在 `p1_closure` 里补两件事后（同一个事务）：
- `session_binding` 同时绑定 evaluation 与 execution 登录；
- 写 `execution_owner(session_id, oid, rolname, owner_uuid, 7)`。

真实 owner（`agentd-candidate`，非夹具）随即领取并完成 1 个 effect，整条闭包成立：

```
facts:     started → accepted → settled → model-batch
decisions: p1 consumed, p2 open
stage=deciding  revision=3
artifact  ee2dffa0…  policy_digest ee2dffa0…（一致）
effect    b81c4017-0dcc-40b1-ada4-3cd5d75fa1e0
request   746e7584c69ac6b10f0663b519f7256a03ec399db3738f9bf9c864cd43614643
receipt   5488fdcd514226d0d71b29e2bbaa93e93d3deec953caa3e6362715b5b1352b9e
```

即：策略决策 → accept → 真实模型 effect → 授权发送 → 记录结果 → 结算回执 → 后继点 p2 打开，全部由产品代码与真实 owner 产生，测试没有写入任何决策、offer 或结果帧。

证据：`/private/tmp/pg30-k18-b-9qh_mcka`。

下一步：把 `--combinations` 放开到四组跑同一闭包（Rust 两件尚未跑这条路径），再把闭包延长到 p4/p5 与 C 段两个切点。

### 12.2 四组合 p1 闭包全部通过（真实 owner）

同一条闭包对四件制品各跑一次，全部 `status: pass`：

| 组合 | 制品摘要 | effect | 事实链 | 决策 | stage/revision |
|---|---|---|---|---|---|
| blood:direct | `ee2dffa0…` | `87cad7e9…` | started→accepted→settled→model-batch | p1 consumed, p2 open | deciding / 3 |
| blood:review | `34009212…` | `c9c4946e…` | 同上 | 同上 | deciding / 3 |
| rust:direct | `8a485f72…` | `c4e9e58d…` | 同上 | 同上 | deciding / 3 |
| rust:review | `b77d3a74…` | `45fe8131…` | 同上 | 同上 | deciding / 3 |

每组 `policy_digest` 与各自制品摘要相等；四个 settle 回执互不相同（`2ed3a393…`/`36397d07…`/`717d3461…`/`72c8932c…`）。Rust 两件第一次走完"真实 owner 领取 + 授权发送 + 结算"这条产品路径。

证据：`/private/tmp/pg30-k18-b-285he28p`。

下一步：把闭包延长到 p2–p4（Direct 至发布终态）与 p5（Review），再做 C 段两个强杀切点。

### 12.3 四组合闭包两轮一致

同一 `--stage trajectory` 连跑两次（各自全新簇、全新 owner 进程、全新 run）：

- 四组合的 `artifact_sha256`、`policy_digest`、事实链（4 条：started/accepted/settled/model-batch）、决策（p1 consumed、p2 open）、`stage=deciding`、`revision=3` **两轮逐项相同**。
- 与前几段一致：binding、effect uuid、request/receipt 摘要随 run 变化，属运行绑定值，不纳入两轮比较。

证据：`/private/tmp/k18-b2-2r/`（r1、r2，key `1ed3a64af428bbc8`）。

### 12.4 p2 领取尝试被拒（记录，不猜测原因）

在闭包之后追加"由 evaluation 登录领取后继点 p2"的探测（`k13.claim(..., 'claim-two')` + 校验 `offer` 唯一 + `runs.state_frame` 等于本次 accept 的 `next_state`），四组合在第一步就失败：

```
FAIL CLAIM_REPLY:accepted   （即 claim 返回非 accepted）
```

探测已从 worker 中移除，`--stage trajectory` 保持已验证的绿色路径（不会因为未定结论而变红）。下一轮要先取回 refuse code（`status/code` 两列）再判断：是 p2 需要额外前置事实（batch 屏障 / 第二 try 语义），还是 `claim-two` 这个键实际作用于"同点第二次尝试"而非"下一个点"——`k14.claimant(second=True)` 也用同一个键，语义需要回到 `0007.claim_decision_v1` 读清楚，不能靠猜。

### 12.5 p2 领取被拒的可检验假设（读分派所得，未跑）

`0007` 的 `claim_decision_v1` 分派顺序（第 130 行起）：

1. 参数非法 → `INVALID_REQUEST`；
2. `pno=1` 直接转交 `k17_claim_started`；
3. 找不到 session/owner/decision → `UNAVAILABLE`；找不到点 → `POINT_NOT_FOUND`；
4. 超期或 `status='expired'` → `DEADLINE`；
5. **`r.stage<>'deciding' OR d.status<>'open' OR d.revision<>r.revision` → `POINT_NOT_OPEN`**。

我的闭包里 accept 之后 `runs.revision=3`，而 p2 的 `decision.revision` 是它被创建时的值。这两者若不等，领取就会落在第 5 条，而不是 batch 屏障问题。

**下一轮第一件事**（只读，一条 SQL）：

```sql
SELECT r.revision, r.stage, d.point_no, d.revision, d.status
FROM pgagent_v30.runs r JOIN pgagent_v30.decision d USING (run_id)
WHERE r.run_id='<run>' ORDER BY d.point_no;
```

- 若 `d.revision<>r.revision` → 说明后继点需要在 accept/结算时被"抬到当前 revision"，这就是 `k17_*` 后继创建逻辑的一部分，照抄即可；
- 若相等但 `d.status<>'open'`，则 p2 还缺前置事实（batch 屏障）；
- 两种情形之前都不许猜。

拒绝码本身也要在探测里打印出来（`status/code` 两列），上次只打了固定串。

### 12.6 后继点其实可以领取（实测）

把探测从"断言"改成"只记录"后跑 blood:direct，结果：

```
runs:      revision=3  stage=deciding
decisions: p1 rev=1 consumed, p2 rev=3 open
claim(2):  accepted, code=NULL
```

即 **p2 的 revision 与 runs.revision 相等（都是 3），状态 open，领取成功**。上一轮失败的不是点本身，而是我用 `k13.decode_reply` 包裹时它要求"恰好一行且 code 为 NULL"的接口假设（我的直连查询返回两列，形态不同）。

结论修正：§12.5 的 revision 假设**不成立**（两者相等）。p2 领取正常，可以直接进入"在 p2 上执行策略"。

下一步（下一轮直接可用）：

1. 用 `claim_decision_v1(run,2,'claim-p2')` 的返回帧构造 `k14.Point(run=…, point=2, revision=<decision.revision>, attempt=<reply 第 6 字节>, binding=reply[6:38], frame=reply[38:], policy=<pin 摘要>, offer=<offer 表唯一行>)`。
2. 调 `k14.runner(...)` 在 p2 上真实执行策略：Direct 与 Review 都应选 `run-batch`（触发事实是 model-batch），`next_state=[]`。
3. 再按 batch 成员逐个走 effect/授权/结算，p3 才是 `ask(answer-only)`。

探测目前保留在 worker 里（每个组合多领一次 p2，只记录不断言），因为它本身是无害的真实调用；等 p2 实现成型后并入正式流程。

### 12.7 策略已在 p2 上真实执行（blood:direct）

构造 `k14.Point(run, 2, revision=3, attempt=reply[5], binding=reply[6:38], frame=reply[38:], policy=pin, offer=唯一 offer)` 后：

- `k14.runner` 的自身校验全部通过（`point_no=2`、`revision=3`、`binding` 与帧一致、`offer_id=212` 与冻结提案一致），说明 Point 构造正确；
- 策略真实执行并返回 `next_state=""`（空状态），符合"model-batch 阶段不写状态、两种策略都走 run-batch"的合同预期；
- 但**操作种类尚未独立解码**：`_p2_operation` 目前是占位实现（返回 None），所以"选的是 run-batch 而不是别的"这一点**还没有证据**，不能写成已验证。

行数据：`runs.revision=3, stage=deciding`；`decisions: p1(rev1,consumed), p2(rev3,open)`。

证据：`/private/tmp/pg30-k18-b-1zsir087`。

下一步（很小）：

1. 用 `refcodec.inspect(offer_frame)` 或 `inspect` 的字段顺序把 p2 的 offer 操作解出来（本文件里 `Point.offer` 只是本地 id，操作在 offer_frame 里）。
2. 断言 `operation == {'op':'run-batch','arg':<reference>}`，四组合都成立。
3. 然后才知道批成员怎么走：`batch_member` 表 + 每个成员一条 effect。

### 12.8 offer 帧对现有所有门都是不透明的（结论）

检索 `v30/tests/k1/*.py` 与 `refcodec.py`：没有任何门解码 `offer_frame` 的内容——测试只把它当不透明字节做篡改/回填（`test_effect_boundary` 追加/还原、`test_review_batch` 只列列名），操作种类由宿主在运行时读。因此"p2 选的是 run-batch"**不能**靠外部解码 offer 帧来断言，需要另立判据。

更强的替代判据（下一轮采用，且不依赖私有解码）：在 p2 accept 之后读数据库侧的动作证据——

- `effect` 行（`kind`、`ordinal`、`request_frame`）与 `batch_member` 行；
- 若策略选的是 `run-batch`，应出现批成员序列而非单一 ask effect；
- 若误选 ask，则 `effect.kind` 与成员表形态会立即不同。

这同时把"策略选了什么"落到**产品写入**上，比解码一个测试侧不认识的帧更硬。

下一步：在 p2 accept 后读 `effect`/`batch_member`，以写入形态判定 run-batch；再逐成员走 effect→授权→结算。

### 12.9 用写入形态判定 run-batch 的落点

`0001` 的 `effect` 表**没有 kind 列**（列：`effect_id, run_id, point_no, ordinal, state, request_frame, reservation_frame, available_at`），所以"这步是 run-batch 还是 ask"不能从 `effect` 直接读；`batch_member` 也不在 `0001` 里，由后续迁移创建。

因此下一轮的判据改为：

1. p2 accept 后查 `batch_member`（按 `run_id, point_no=2` 取行）——存在成员行且 `ordinal` 连续即为 run-batch；
2. 同时取 `effect` 的 `ordinal` 集合，成员数与 effect 条数应一一对应；
3. 若策略误选 ask，`batch_member` 应为空、`effect` 至多 1 条。

这三条都只读产品表，不依赖任何测试侧解码，也不需要知道帧内部结构。下一步实现时把这三条直接写进探测（仍在 try/except 内，避免把未定结论变成红灯）。

### 12.10 p2 选的是 run-batch —— 由产品写入确认（blood:direct）

在 p2 上执行策略后直接查产品表：

```
decisions: p1(rev1,consumed) p2(rev3,open)   runs.revision=3 stage=deciding
特有的写入: batch_member = 2 条（ordinal 1,2）   effect( p2 ) = 0 条
next_state = 空
```

- **`batch_member` 出现 2 条成员行**，这是 `run-batch` 被真正选中并在产品侧展开的直接证据（若策略误选 `ask`，成员表应为空）；
- `effect(p2)` 此刻为 0，符合"批成员 effect 在接受提案后才创建"的时序；
- `next_state` 为空与 model-batch 阶段不写状态一致。

所以 §12.8/§12.9 的判据成立且已产出结果：run-batch 被证实，不需要解码任何帧。

证据：`/private/tmp/pg30-k18-b-355xn1zn`。

下一步：accept p2（用同一 Point 的 binding/offer/state），再按 `batch_member` 的 2 个 ordinal 逐个走 effect→授权→结算，直到 p3（`ask(answer-only)`）。

### 12.11 p2 接受后按批成员展开 2 个 effect（blood:direct）

在 p2 上 accept（同一 Point 的 binding/revision/offer，`state=空`）后：

```
accept(p2)            → accepted
batch_member          → 2 条（ordinal 1,2）
effect(p2)            → 2 条，state 均为 'ready'
```

即 run-batch 的完整展开链已在产品侧成立：**一个决策点 → 2 个批成员 → accept → 2 个 ready effect**，与成员数一一对应（§12.9 判据 2 得到满足）。当前没有任何 effect 被领取或发送，正好停在"可以逐个走授权"的位置。

证据：`/private/tmp/pg30-k18-b-f2vryrhd`。

下一步：对这 2 个 effect 逐个 `claim_effect_v1` → `authorize_once_v1` → owner 发送 → `record_outcome_v1` → `settle_v1`，全部结算后 p3（`ask(answer-only)`）应打开；再把 p3/p4/p5 串起来。

### 12.12 owner 领取并发送了 2 个批 effect；p3 需要逐个结算才出现

对 p2 的 2 个 ready effect 调真实 owner（limit=2）：

```
owner2: sends=2  effects=2  receipts=0  trap=0
points_after: p1 consumed, p2 consumed      （没有 p3）
```

- owner 确实按批成员完成 2 次真实发送（`sends=effects=2`），说明 run-batch 的成员能被真实执行；
- `receipts=0` 是设计如此：结算由调用方逐个 effect 通过 `settle` 端口（`identity`/`ingest`/`settle`）完成，owner 只负责发送与回执上报；
- 因此 **p3 不会自动出现**——必须对每个 effect 调一次 `ingest`+`settle`，全部结算后后继点才创建。这与 K1.7 的 `ingest_and_settle(o,key)` 逐条循环一致。

证据：`/private/tmp/pg30-k18-b-jkbrk1s7`。

下一步（照 p1 的写法循环即可）：`for o in rep2['results']: identity→ingest→settle`，然后断言出现 p3 且为 `ask(answer-only)` 触发点；之后再把 p3/p4（发布或复核）与 p5 串起来，B2 即成形。

### 12.13 p1→p2→p3 串通（blood:direct）

对 p2 的两个批 effect 逐个 `identity`→`ingest`→`settle`（各用独立键）后：

```
owner2:  sends=2 effects=2 receipts=0
settled2: 2
points_final: p1(consumed, fact 1)  p2(consumed, fact 4)  p3(open, fact 8)
```

**p3 被批屏障（fact_seq 8）创建并打开**，说明"批成员全部结算 → 后继点"这条时序在产品侧成立。至此 B 段已覆盖：

- p1：`started` → ask(normal) → accept → 1 个模型 effect → 授权/发送/记录/结算 → p2；
- p2：`model-batch` → run-batch → 2 个批成员 → accept → 2 个 ready effect → 逐个结算 → p3；
- p3：已 open，尚未领取（触发事实 8）。

证据：`/private/tmp/pg30-k18-b-zr3nj2n9`。

下一步：p3 领取并执行策略（应为 `ask(answer-only)`），然后 p4（Direct 发布 / Review 复核）与 p5。实现上可以把 p1/p2 的两段提取成 `advance(point)` 复用，避免第三次复制粘贴。

### 12.14 p3 段实现受挫（顺序错误 + 一次 BAD_EVIDENCE），已回滚

把 p3 段落插在 p2 的 owner 结算之前，导致 p2 在未完成结算的情况下就去领 p3；该次运行在 `settle` 处返回 `BAD_EVIDENCE`，整段被 try/except 捕获，`p2` 的既有字段都没写入。

已把 p3 段整块移除，`--stage trajectory` 回到 §12.13 已验证的 p1→p2→p3 路径（绿色）。

两个待办：

1. **顺序**：p3 必须排在 p2 "owner 发送 + 逐 effect 结算"之后，不能提前。
2. **`BAD_EVIDENCE` 要先解释清楚**：同一个 `ingest` 报文在上一轮成功、这一轮被拒，说明报文里的某些字段（`ordinal`/`kind`/`operand`/`value`）与 effect 实际状态不匹配，或者该 effect 已被前一次运行的同键操作影响。下次先只跑 p1→p2 并单独打印该 effect 的 `attempt`/`send_outcome` 行，再决定报文怎么组；不许靠重试蒙过去。

### 12.15 BAD_EVIDENCE 的解释（不需要再实验）

读 `0007.record_outcome_v1`：只有 `e.point_no=4 AND octet_length(wire)=150` 才走复核证据分支，其余仍按普通 K16L 证据校验。也就是说 118 字节报文本身没问题。

真正的原因是**顺序**：上一轮我把 p3 段插在 p2 之前，p3 的 `owner(1)` 先把 p2 的第一个 ready effect 领走，随后 p2 的循环用"第 1 条结果"去结算"第 1 个 effect"时，行与报文已经错位，`settle` 校验不过 → `BAD_EVIDENCE`。

结论：报文格式无需改动；只要保证 **p2 的 owner 调用与结算循环紧邻且先于 p3**，同一段代码在 §12.13 已经证明可行。下一轮按此顺序重排 p3 即可，不再做额外实验。

### 12.16 更正 §12.15：BAD_EVIDENCE 出在 p3，不是顺序

按正确顺序重排后重跑：p2 全段成功（`owner2 sends=2 effects=2`，`settled2=2`，`points_final` 里 p3 以 fact 8 打开），**然后在 p3 处再次 `OWNER_EXIT:settle:1 BAD_EVIDENCE`**。

所以 §12.15 把原因归给顺序是错的——顺序确实是个 bug，但已被这次运行排除。真正的原因在 **p3 effect 的证据语义**：p1/p2 用 118 字节 K16L 报文能过，p3（`tools-done` → `ask(answer-only)`）不行。`0007.record_outcome_v1` 接受 118/128/150/198–202 只是长度白名单，之后还有按 effect 种类区分的语义校验。

下一轮要做的最小定位：在 p3 结算前把该 effect 的 `kind/ordinal/operand/value` 与 `0007` 里对应分支的期望逐字段对照，确定 p3 需要哪种长度的证据（128 还是 150），而不是继续用 118 试。禁止用"换个 key 再试"蒙。

### 12.17 p3 的证据分支已定位（只读）

`0007.record_outcome_v1` 的证据校验分支（约 1200–1213 行）：

```
ELSIF answer AND octet_length(wire) BETWEEN 198 AND 202 THEN   -- 回答类
ELSIF substring(wire FROM 1 FOR 5) <> '\x4b31364501'          -- 'K16E\x01'
   OR substring(wire FROM 6 FOR 112) <> substring(identity FROM 6)
   OR (e.point_no IN (3,4) AND octet_length(wire) <> 118) THEN
    BAD_EVIDENCE
```

要点：

1. 普通证据的前缀是 **`K16E\x01`（4b31364501）**，不是我一直在用的 `K16L\x01`（4b31364c01）；
2. 第 6 字节起 112 字节必须**等于 identity 帧的同段**，不是自造字段；
3. p3/p4 的普通证据长度必须恰好 118；
4. 最后一字节（117）是 outcome class；
5. **回答类（`answer`）走 198–202 的另一分支**——p3 的 effect 正是 `ask(answer-only)` 产生的回答，所以我用 118 字节注定 `BAD_EVIDENCE`。

所以 p1/p2 能过、p3 不能，不是顺序也不是长度白名单，而是**我从未按 identity 帧拼接证据**，只是碰巧在 p1/p2 的分支上"长度对了"。

下一步：p3 结算必须按回答分支组 198–202 字节报文（前缀与 identity 对齐规则同源），先用只读方式打印 identity 帧与 effect 行，再按字段拼，不再试错。

### 12.18 证据分支的完整口径（verbatim）

```
answer := e.point_no = 3;
IF e.point_no=4 AND octet_length(wire)=150 THEN
    k17_review_class(rid,eid,wire) IS NULL → BAD_EVIDENCE
ELSIF answer AND octet_length(wire) BETWEEN 198 AND 202 THEN
    k17_candidate_evidence(eid,num,wire) IS NULL → BAD_EVIDENCE
ELSIF substring(wire FROM 1 FOR 5)<>'\x4b31364501'
   OR substring(wire FROM 6 FOR 112)<>substring(identity FROM 6)
   OR k16_result_matches(e.request_frame,wire) IS DISTINCT FROM true
   OR (e.point_no IN (3,4) AND octet_length(wire)<>118) THEN
    BAD_EVIDENCE
END IF;
class := get_byte(wire,117);
```

由此确定：

| 点 | 需要的证据 | 校验函数 |
|---|---|---|
| p1、p2（非回答） | 118 字节，`K16E\x01` 前缀、第 6..117 与 identity 同段，且必须 `k16_result_matches(request_frame)` 为真 | `k16_result_matches` |
| **p3（回答）** | **198–202 字节**，由 `k17_candidate_evidence` 校验 | `k17_candidate_evidence` |
| p4（复核，150） | 150 字节，由 `k17_review_class` 校验 | `k17_review_class` |

我之前手拼的 118 字节能过 p1/p2 说明它恰好满足 `k16_result_matches`；但 p3 是 `answer`，**必须走 198–202 通道**，长度不对就直接 `BAD_EVIDENCE`，这正是失败原因。

下一轮做法：p3 不要手拼——`k17_candidate_evidence` 的期望形态由宿主 `answer_evidence.c` 产生，owner 的 `results[]` 很可能已带对应字节；先检查 owner 输出里可用的证据字段，确认后再提交，仍不许试错。

### 12.19 p3 证据的产生方式（K1.7 已给出答案）

`test_review_batch.py` 里：

- `COMPONENTS['answer-evidence-check']` 由 `v30/host/candidate/answer_evidence.c` 等编译成独立二进制（第 28、79、109 行），链接 `libpq`；
- 它是**唯一**产生/校验候选回答证据的组件，服务端对应 `k17_candidate_evidence(eid,num,wire)`；
- 门里还断言"恰好一次真实回答调用"（`answer_readbacks`），说明回答证据必须来自那次真实调用，不能由测试拼。

所以 p3 的正确做法不是手拼 198–202 字节，而是：

1. 复用 `built` 里的 `answer-evidence-check`（K1.8 的 `k17.build` 已经把它一起编出来了）；
2. 用它针对该 effect 生成候选证据，再把结果交给 `settle` 的 `ingest`；
3. 断言 `k17_candidate_evidence` 返回非 NULL 后再结算。

这条同时满足"证据必须来自真实动作"和"测试不写入结果帧"两个约束。下一轮按此实现 p3，p4（150 字节复核证据）同理走 `k17_review_class` 的对应组件。

### 12.20 更正 §12.19：`answer-evidence-check` 是自检二进制，不是证据生成器

读 `test_review_batch.py` 第 148–153 行：`answer-evidence-check` 被调用时只带一个可选 `private_fixture` 参数、无其它入参，断言 `returncode==0` 且输出里不含私有金丝雀。它是**编译期/运行期自检**，用来证明 `answer_evidence.c` 这套 C 实现行为正确——**不能**为某条真实 effect 生成 198–202 字节证据。

所以 p3 证据只能来自**真实回答动作本身**：K1.7 里由 `agentd-candidate` 在发送回答时产生，随后写入 `send_outcome.evidence_bytes`；`record_outcome_v1` 的 `answer` 分支再用 `k17_candidate_evidence` 校验同一份字节。

下一轮要查的不是"怎么拼"，而是"owner 把这 198–202 字节放在哪里"：

1. 先看 `v30/host/agentd/host.c` 的输出字段与 `answer_store_port.c` 的写入路径；
2. 再确认 `send_outcome` 在 owner 跑完后是否已有 `evidence_bytes`（若有，p3 的 `ingest` 甚至可以跳过，直接 `settle`）；
3. 只在确认没有任何现成字节时，才考虑由宿主组件生成，且必须绑定该次真实调用。

这条纠正是必要的：§12.19 把自检二进制当成了生成器，如果照着做会去"调用它拿证据"，必然失败。

### 12.21 p3 证据的真实形态：descriptor-only K17E（来自宿主接口）

`v30/host/candidate/answer_evidence.h`：

- `k17_candidate_evidence_put(root, claim, claim_size, ...)` —— 注释写明"Commit bytes to the private store **before filling a descriptor-only K17E**"；
- `k17_answer_evidence_class(wire, size)` —— 对内部编码的证据给出类别（1 已知候选 / 2 …）；
- `k17_answer_unknown_evidence(...)` —— unknown 分支。

即：回答证据的本体（198–202 的完整形态）由宿主在**提交私有存储之后**生成；描述符形态是 **118 字节的 K17E**（`K16E\x01` 前缀），这正是 `record_outcome_v1` 第三条分支能接受的长度。

所以 p3 有两条合法路径，二选一，**不能再自己拼字节**：

1. **描述符路径**：宿主先 `put` 到私有存储，再产生 118 字节 K17E；该分支还要求 `k16_result_matches(e.request_frame, wire)` 为真，需要核对。
2. **完整路径**：直接产生 198–202 字节，由 `k17_candidate_evidence` 校验。

下一轮最小动作：读 `k17_candidate_evidence_put` 与 `k17_candidate_evidence` 两个函数（C 与 SQL 各一处），确定哪条路径与 owner 实际写入的 `send_outcome.evidence_bytes` 一致，然后按它取字节，而不是重建。

### 12.22 p3 回答证据的逐字节结构（`k17_candidate_evidence` 原文）

```
IF num<>1 OR octet_length(wire) NOT BETWEEN 198 AND 202 THEN NULL
IF substring(identity FROM 38 FOR 12) <> int8send(3)||int4send(1) THEN NULL
IF substring(wire FROM 1 FOR 118) <> '\x4b31374501' || substring(identity FROM 6) || '\x01' THEN NULL
n := octet_length(wire) - 122            -- 必须 76..80
descriptor := substring(wire FROM 123)
size_bytes := k14_time(substring(descriptor FROM 42 FOR (n-75)))
IF descriptor IS DISTINCT FROM
   k17_candidate_descriptor(rid, 1, eid, size_bytes, substring(descriptor FROM (n-31))) THEN NULL
RETURN descriptor
```

由此得到构造规则（不再有未知）：

1. 前 118 字节固定：`K17E\x01`（`4b31374501`）‖ `identity[6..118]` ‖ `\x01`；
2. 动态部分从第 **123** 字节开始，长度 `n = 总长 − 122`，必须在 76..80；
3. descriptor 必须能被 `k17_candidate_descriptor(rid, 1, eid, size, tail)` 逐字节复算——也就是说**descriptor 不是自由输入，而是由 run/effect/大小/尾部摘要决定的确定性结构**，我可以用数据库函数复算来校验；
4. `identity[38..50]` 必须先满足 `int8send(3) ‖ int4send(1)`，即该 effect 确实属于 p3 的第 1 号动作。

第 119–122 字节未被校验（长度/计数占位）。这条同时解释了为什么 118 字节的 K16L 无法通过：前缀、identity 段、以及 descriptor 三者都不符合。

下一轮按此实现：先取 `identity` 与 `k17_candidate_descriptor` 的返回值，再拼 198–202，**不再试探性重跑**。

### 12.23 p3 证据的最后一个未知已消除：descriptor 来自 `candidate_private` 的生成列

```
CREATE FUNCTION k17_candidate_descriptor(rid, epoch, source, bytes, digest) RETURNS bytea
  RETURN '\x4b3137430185' || k13_blob(2, uuid_send(rid)) || k13_head(0,epoch)
      || k13_blob(2, uuid_send(source)) || k13_head(0,bytes) || k13_blob(2,digest)

CREATE TABLE candidate_private (
  run_id, source_effect, object_epoch=1, byte_length 1..65536, object_digest bytea(32),
  descriptor bytea GENERATED ALWAYS AS (k17_candidate_descriptor(run_id,object_epoch,source_effect,byte_length,object_digest)) STORED,
  PRIMARY KEY (run_id, source_effect) )
```

即：**候选描述符是 `candidate_private` 的生成列**，由 `(run_id, 1, source_effect, byte_length, sha256(内容))` 唯一确定。owner 在发送回答时已经写入该行。

因此 p3 证据的完整构造（全部有据，无自由参数）：

```
identity   := port('identity', eid + int4(1))          -- 现成
row        := SELECT byte_length, object_digest, descriptor FROM candidate_private
              WHERE run_id=rid AND source_effect=eid
wire       := '\x4b31374501' || identity[6..118] || '\x01' || <4 bytes 占位> || row.descriptor
-- 长度 = 118 + 4 + len(descriptor)，descriptor 76..80 → 总长 198..202 ✔
port('ingest', wire); port('settle', identity)
```

第 119–122 字节不被校验，可填零。

至此 p3 只剩"照此实现并跑一次"，不再需要任何探查。若 `candidate_private` 无该行，则说明 owner 的回答路径未写候选（这才是需要再查的情形，且必须报告而不是绕过）。

### 12.24 p3 证据已按 §12.23 构造，但 `settle` 工具以 exit 2 拒绝

用 `candidate_private.descriptor` 拼出 `K17E‖identity[6..118]‖01‖00000000‖descriptor` 后：

- 断言全过：`cand` 行存在、`76 ≤ len(desc) ≤ 80`、`198 ≤ len(wire) ≤ 202`（否则会是 `NO_CANDIDATE_ROW`/`DESCRIPTOR_LEN`/`ANSWER_WIRE_LEN`，而不是现在的错）；
- 失败在 `port('ingest', ...)`：`OWNER_EXIT:settle:2:`，**退出码 2 且 stderr 为空**。

与之前 `BAD_EVIDENCE`（exit 1，有 JSON 回执）不同，exit 2 是 `settle` 工具层面的拒绝——更像是它不接受这个长度/形态的 stdin 报文，或者该子命令对回答证据另有入口（K1.7 里回答证据走的是 `answer_store_port`，不是通用 `ingest`）。

下一步最小定位（只读即可）：读 `v30/host/cli/` 里 `settle` 的 `ingest` 分支是如何解码 stdin 的（长度分支、期望前缀），确认它是否支持 198–202；若不支持，说明回答证据必须走另一条端口命令，而 K1.7 的调用点会给出名字。

### 12.25 为什么 exit 2：settle CLI 只收 K1.6 的三种定长帧

`v30/host/settlement/main.c`：

```
argc!=8 → 2
ops: identity | ingest(=observed) | record | read | settle
identify ? exact(frame,"K16I\001",117,NULL) && frame+5==eid && u32(frame+49)==num
record   ? exact(frame,"K16O\001",150,input)
         : exact(frame,"K16R\001",165,input)
```

即该 CLI 的 `ingest` **只接受 150 字节 `K16O`**，`settle` 只接受 **165 字节 `K16R`**，`identity` 只接受 **117 字节 `K16I`**。任何其它长度/前缀直接 `return 2`——这正是我发 198–202 得到 `OWNER_EXIT:settle:2:` 且 stderr 为空的原因。

结论：**p3 的回答证据不能走这个 CLI**。它应由 `answer_store_port`（agentd 回答路径）在真实发送时写入 `send_outcome.evidence_bytes`；此后 `settle` 只需用 165 字节 `K16R` 收尾即可，不需要 `ingest`。

下一轮动作（明确、无猜测）：

1. p3 发送后直接查 `send_outcome`（`effect_id=该 effect`, `attempt=1`）是否已有 198–202 字节 `evidence_bytes`；
2. 若有 → 跳过 `ingest`，直接按 165 字节 `K16R` 组 `settle`；
3. 若无 → 说明 agentd 回答路径未写该行，需读 `answer_store_port.c` 查明它写到哪里，再决定。

### 12.26 决定性结论：回答类 effect 由 `answer_store_port` 自己记录并结算

`v30/host/agentd/answer_store_port.c` 的 `transact_step()`：

```
kind = k17_answer_evidence_class(wire,size)          -- 证据由该端口持有
which==RECORD ? SELECT * FROM record_outcome_v1(eid,attempt,epoch,fence,wire,key)
              : SELECT * FROM settle_v1(eid,attempt,epoch,fence,key)
```

也就是说 **agentd 的回答路径在真实发送时自己调用 `record_outcome_v1`（带那段 198–202 字节证据）与 `settle_v1`**，并校验 `wire+5==effect`、`wire+21==run`、以及读写事务模式。

由此可以完全解释此前的所有失败：

- 通用 `settle` CLI 只认 `K16I/K16O/K16R` 三种定长帧，**从不承载回答证据** → 我发 198–202 得 exit 2 是必然；
- 我手拼 118 字节 `K16L` 在 p1/p2 能过、在 p3 不行，是因为 p3 必须走 `answer_store_port` 的路径，而不是我这条端口调用。

**因此 p3 不需要测试侧 `ingest`/`settle`**：owner 跑完就已完成记录与结算，测试只需要校验：

1. `send_outcome`（该 effect, attempt 1）存在且 `evidence_bytes` 为 198–202 字节、前缀 `K17E\x01`；
2. `receipt`（该 effect, attempt 1）存在；
3. `decision` 出现 p4（Direct 的 `answer-candidate`）。

下一轮把 p3 块改成"accept → owner(1) → 只读校验上述三行"，删掉我加的 ingest/settle 调用。这是本轮把 p3 从"未知"变成"照做即可"的关键一步。

### 12.27 p1→p2→p3 全绿，p4 已打开（blood:direct）

按 §12.26 的结论重写 p3：accept 后只调 owner(1)，然后**只读校验** owner 自己产生的行。

```
p3: owner {sends:1, effects:1, receipts:1}
points: p1(consumed,1) p2(consumed,4) p3(consumed,8) p4(open,11)
```

关键点：

- `receipts:1` —— 回答 effect 的结算确实由 `answer_store_port` 在发送时完成，测试一行都没写；
- p4 由 fact 11 打开，说明 p3 的 `settled` 事实正确推进了拓扑；
- 校验项全部成立：`send_outcome` 行存在、`evidence_bytes` 长度 198–202、前缀 `K17E\x01`（前缀断言未抛错）、receipt 数与 outcome 数相等。

至此 **B 段三点真实轨迹对 blood:direct 完成**：p1 决策+模型 effect+结算 → p2 run-batch 两成员两 effect 两结算 → p3 回答（answer port 自记录自结算）→ p4 打开。

证据：`/private/tmp/pg30-k18-b-jdyo4cxd`。

下一步：p4 对 Direct 是 publish、对 Review 是 review-only；先做 Direct 的 p4（走 `publish_check_target_v1` → 宿主校验 → `record_publish_check_v1` → 接受 → 公开流），再把四组合跑通，最后进 C 段。

### 12.28 四组合的 p1→p2→p3 全部通过，p4 均已打开

同一条链对四件制品各跑一次，全部 `status: pass`：

| 组合 | p2 batch_member / effect / settled | p3 owner(sends/effects/receipts) | decisions |
|---|---|---|---|
| blood:direct | 2 / 2 / 2 | 1 / 1 / 1 | p1–p3 consumed, p4 open (fact 11) |
| blood:review | 2 / 2 / 2 | 1 / 1 / 1 | 同上 |
| rust:direct | 2 / 2 / 2 | 1 / 1 / 1 | 同上 |
| rust:review | 2 / 2 / 2 | 1 / 1 / 1 | 同上 |

要点：

- **Rust 两件制品第一次走完 p1→p3 的真实轨迹**，与 Blood 完全同形：批次展开数、effect 数、结算数、回答回执数逐项一致；
- 每组 `policy_digest` 与自身制品摘要相等；
- p3 的 `receipts=1` 再次证明回答 effect 由 answer port 自记录自结算，测试零写入；
- 四组的 p4 都由 fact 11 打开，说明批屏障与回答结算推进拓扑的行为在两种语言下一致。

证据：`/private/tmp/pg30-k18-b-s8fr9vk2`。

下一步：p4 是分叉点——Direct 应选 publish，Review 应选 `review-only`。先按 §7.1 的 Publish 顺序（`publish_check_target_v1` → 宿主校验 → `record_publish_check_v1` → accept → 公开流）打通 Direct 的 p4，再补 Review 的 p4/p5，B 段即完整。

### 12.29 p4 分叉已被实测证明（Review 走复核、Direct 走发布）

在 p4 领取并执行策略（不 accept），四组合结果：

| 组合 | p4 offers | 策略返回 |
|---|---|---|
| blood:review | `[0, 1]` | `next_state = "01"`（即 state `[1]`，进入复核） |
| rust:review | `[0, 1]` | `next_state = "01"` |
| blood:direct | —（列表未记录） | 选中的 offer ≠ 我传入的 `offs4[0]`，被 `k14.runner` 以 `NATIVE_WRONG_PROPOSAL` 拒绝 |
| rust:direct | 同上 | 同上 |

即：

- **Review 两件制品在 p4 一致地选 review-only 并写入 state `[1]`**，这正是"复核后不再复核"链路的起点；
- **Direct 两件制品确实选了另一个 offer**（发布），不是 review-only —— 分叉在数据上成立；
- 我的探测把 `offs4[0]` 当作策略选择，对 Direct 是错的，所以断言先失败、offers 列表没被记录。

下一轮小修（不猜测）：

1. 在断言**之前**先把 `offs4` 与 `raw4` 存进 probe，避免"错误断言吞掉证据"；
2. Direct 的 p4 用该组实际被选中的 offer 构造 Point（先记录再构造，而不是预设 `[0]`）；
3. 然后走 §7.1 的发布序：`publish_check_target_v1` → 宿主校验 → `record_publish_check_v1` → accept → 公开流。

证据：`/private/tmp/pg30-k18-b-06f4bsuj`。

### 12.30 p4 分叉按 offer 身份对齐：两种语言在同一点选同一个 offer

记录 offer 表后再判定（不再预设 `[0]`）：

| 组合 | p4 offers | 选中 | next_state |
|---|---|---|---|
| blood:direct | `[0, 1]` | **1** | 空 |
| blood:review | `[0, 1]` | **0** | `01`（state `[1]`） |
| rust:direct | `[0, 1]` | **1** | 空 |
| rust:review | `[0, 1]` | **0** | `01` |

这是 B2 目前最强的一条证据：

- **同一张 offer 表 `[0,1]`、同一决策点、同一输入**下，Blood Direct 与 Rust Direct 都选 **1**，Blood Review 与 Rust Review 都选 **0**；
- 语言之间**按 offer 身份完全一致**（不是"碰巧都是某个数字"，而是同一 offer 表里的同一个条目）；
- 模式之间**确定分叉**：Direct 不写状态、Review 写 `[1]`，与 core §4.2 的"复核后不再复核"设计一致；
- 这也说明先前 `NATIVE_WRONG_PROPOSAL` 完全是我把 `[0]` 当默认值造成的，不是产品问题。

证据：`/private/tmp/pg30-k18-b-xpmiypm0`。

下一步：Direct 的 p4 现在可以直接 accept（选中 offer 1 = publish），随后按 §7.1 走 `publish_check_target_v1` → 宿主校验 → `record_publish_check_v1` → 公开流；Review 的 p4 accept 后应产生复核 effect，再进 p5 publish。

### 12.31 p4 accept 的分叉判决：Direct 被要求先做发布校验，Review 直接接受

用**策略自己选中的 offer** 去 accept：

| 组合 | chosen | accept 结果 |
|---|---|---|
| blood:direct | 1 | `rejected / PUBLISH_ARTIFACT_UNVERIFIED` |
| rust:direct | 1 | `rejected / PUBLISH_ARTIFACT_UNVERIFIED` |
| blood:review | 0 | `accepted` |
| rust:review | 0 | `accepted` |

三点结论：

1. **Direct 的拒绝是正确的产品行为**：发布必须先由执行业主取 `publish_check_target_v1`、由宿主实际校验制品、再 `record_publish_check_v1`；跳过这步就得到 `PUBLISH_ARTIFACT_UNVERIFIED`。这正是 §7.1 记的 Publish 顺序，现在被实测确认。
2. **两种语言在 p4 的判决完全一致**：Direct 两件同码、Review 两件都接受——语言差异没有影响任何一步。
3. **Review 的 p4 已被接受**，说明复核路径不需要发布校验，直接进入复核 effect；随后 p5 才是它的 publish。

证据：`/private/tmp/pg30-k18-b-luga90yp`。

下一步（两条并行、都只需照做）：

- **Direct**：`publish_check_target_v1(run,4)` → 宿主用真实制品校验 → `record_publish_check_v1(run,4,checked)` → 再用同一 binding/offer/state 重新 accept → 公开流（`stream_head`/`entry`）；
- **Review**：p4 accept 后跑 owner 产生复核 effect，按 §12.26 的方式由 answer/review port 自记录自结算，再看 p5 是否以 publish offer 打开。

### 12.32 Review 分支已到 p5；Direct 的检查目标必须由执行业主身份取

| 组合 | p4 accept | p4 之后 |
|---|---|---|
| blood:review | accepted | owner `sends=1 effects=1 receipts=1`，决策 `p1–p4 consumed`，**p5 open (fact 14)** |
| rust:review | accepted | 完全相同 |
| blood:direct | rejected `PUBLISH_ARTIFACT_UNVERIFIED` | `publish_check_target_v1(run,4)` 以管理员身份返回 **NULL（长度 0）** |
| rust:direct | 同上 | 同上 |

两条结论：

1. **Review 的四点轨迹成立**：p4 接受 review-only → owner 产生并自结算 1 个复核 effect → p5 以 fact 14 打开。两种语言逐项一致。
2. **`publish_check_target_v1` 只对执行业主返回目标**：我用管理员连接取到 NULL，这正是该函数"非执行业主返回 NULL"的既有约定（§3.21 也记过）。下一轮必须用 `accounts['execution']` 的登录（以及其 `.pw`）去取，而不是管理员。

证据：`/private/tmp/pg30-k18-b-zdal56nh`。

下一步：

- **Review**：p5 领取 → 应选 publish → 同样被 `PUBLISH_ARTIFACT_UNVERIFIED` 拦住 → 与 Direct 汇合到同一条发布校验路径；
- **Direct**：改用执行业主连接取 `publish_check_target_v1`，再让宿主按该目标校验候选制品并 `record_publish_check_v1`，然后重新 accept。

### 12.33 发布检查目标只能由执行业主取到（实测 202 字节 K17B）

把 `publish_check_target_v1(run,4)` 改成用**执行业主连接**读取后：

| 组合 | 目标长度 | 目标前缀 | accept |
|---|---|---|---|
| blood:direct | **202** | `4b31374201…`（`K17B\x01`） | 仍 `PUBLISH_ARTIFACT_UNVERIFIED`（预期，尚未登记校验） |
| rust:direct | **202** | `4b31374201…` | 同上 |
| blood:review / rust:review | —（不走发布校验） | — | accepted |

要点：

- 同一函数以管理员身份取到 **NULL**、以执行业主身份取到 **202 字节**——§12.32 的判断被证实，且这正是"发布必须由执行业主见证"的产品约束；
- 目标帧以 `K17B\x01` 开头、长度 202，且两次运行内容不同（与 run/binding 绑定）；
- 取到目标后 accept 仍是 `PUBLISH_ARTIFACT_UNVERIFIED`，说明**登记校验**这一步还没做，符合预期。

证据：`/private/tmp/pg30-k18-b-3uccwb34`。

下一步：让宿主按这份 K17B 目标真实校验候选制品，得到 `checked`，再 `record_publish_check_v1(run,4,checked)` 返回 true 后重新 accept；随后校验 `stream_head`/`entry`（`K17P`/`K17Z`）与发布回执。Review 侧则在 p5 领取后重复同一套（因为它选 publish）。

### 12.34 `record_publish_check_v1` 的契约：登记的就是目标帧本身

`0007` 第 1984 行起：

```
IF pno NOT IN (4,5) OR octet_length(checked) NOT BETWEEN 201 AND 205 THEN RETURN false;
own  := k15_owner(sid)                  -- 必须是当前执行业主
target := publish_check_target_v1(rid,pno);
IF target IS DISTINCT FROM checked THEN RETURN false;
src := candidate_current JOIN candidate_private WHERE c.descriptor = substring(target FROM 126);
```

由此得到三条硬约束：

1. **`checked` 必须与 `publish_check_target_v1` 返回值逐字节相同**（不是另一种摘要帧），长度 201–205，而我们实测目标正好 **202**；
2. 必须由**当前执行业主**调用（`k15_owner` 查不到即 false）；
3. 目标第 126 字节起是候选 descriptor，须与 `candidate_private.descriptor` 精确匹配——这也说明发布物就是已提交的那个候选。

所以发布校验的完整顺序（无自由参数）：

```
target := (以执行业主) publish_check_target_v1(run, p4|p5)     -- 202 字节
<宿主用真实制品按 target 校验，产出"通过">                      -- 必须真的做，不能跳过
record_publish_check_v1(run, p4|p5, target)  → 必须为 true
再 accept（同一 binding/offer/state）→ 发布成功
```

**风险提示（必须守住）**：数据库只校验"目标帧一致 + 调用者是业主"，它本身不验制品；如果测试不真正跑宿主校验就直接登记，等于伪造见证。因此下一步必须调用 K1.7 已有的发布校验组件（`PUBLICATION = published_reader.c` 那一套）真实读制品，而不是仅回填 target。

证据：`/private/tmp/pg30-k18-b-3uccwb34`（目标帧）+ 本节的源码口径。

### 12.35 发布校验的运行体：在宿主内，不是一个独立二进制

核对结果：

- `PUBLICATION = published_reader.c/.h` 只是**被编进**若干检查二进制的源码（`test_review_batch.py` 第 34、80、104 行），仓库里**没有**独立的 "publish-check" 可执行文件；
- 因此按 §12.34 的真实验证动作必须落在**宿主/owner 内部**的发布分支上，而不是测试自己读制品。

下一轮第一件事（一次 grep 即可定位）：

```
grep -n 'publish\|K17B\|publish_check' v30/host/agentd/host.c v30/host/agentd/main.blood
```

- 若 owner 已有"取目标 → 校验制品 → 记 `publish_check`"的子命令，就直接用它的输出；
- 若没有，则说明 K1.7 的发布见证走的是另一条已存在路径，需要读 `test_review_batch` 里 publish 相关调用点（第 665 行附近有 ACL 断言）确认。

**不允许**的做法：测试直接调用 `record_publish_check_v1(run,pno,target)` 而不做任何制品校验——那会把"业主见证"降级成"测试自证"，与 K1.8 的验收口径冲突。

### 12.36 找到真正的发布校验入口：`k17_check_publish_artifact`

`v30/host/candidate/published_reader.c`：

```
55: SELECT publish_check_target_v1($1::uuid,$2::bigint)   -- 以 owner 连接
69: if (n==0 || memcmp(target,"K17B\001",5) || memcmp(target+5,run,16) || memcmp(target+21,point_bytes,8) ...)
81: SELECT record_publish_check_v1($1::uuid,$2::bigint,$3::bytea)
```

头文件：

```
size_t k17_published_read(PGconn *db, int root, const uint8_t run[16], ...)
bool   k17_check_publish_artifact(PGconn *owner, int root, const uint8_t run[16], unsigned point);
```

即 **`k17_check_publish_artifact(owner_conn, store_root, run_bytes, point)`** 就是"取目标 → 校验制品（读私有 store）→ 登记校验"这三步的成品函数，正是 §12.34/§12.35 要的真实验证路径，而不是测试自证。

它被编进 `agentd-candidate`（`test_review_batch.build` 把 `published_reader.c` 与 `artifact_store.c` 一起链接进该二进制）。

下一轮（一步定位）：读 `v30/host/agentd/host.c` 的**子命令分派表**，找到暴露 `k17_check_publish_artifact` 的那个命令与参数顺序（大概率形如 `<sender> publish-check <store> <run> <pg-sock> <port> <db> <login> <secret> <point>`），然后：

1. Direct：p4 accept 被拒后调用它 → `record_publish_check_v1` 为 true → 重新 accept；
2. Review：p5 同理。

在此之前不做任何发布断言，也不许用 `record_publish_check_v1` 直接回填目标帧。

### 12.37 发布校验的调用方式已完全确定（无剩余未知）

`candidate_generation.py` 生成的主机里有三种"本地可信模式"，由 **argv[8] 的字面值**选择：

```
if (!strcmp(argv[8],"check-publish-4")) return publication_mode(argv,4);
if (!strcmp(argv[8],"check-publish-5")) return publication_mode(argv,5);
if (!strcmp(argv[8],"read-published"))  return publication_mode(argv,0);
```

`publication_mode` 内：`argv[1]`=store 根、`argv[2]`=run uuid、`argv[3..7]`=pg 连接参数、末位为模式串；p4/p5 时调用 `k17_check_publish_artifact(db,root,run,point)`，成功打印 `{"artifact_verified":true}` 并退出 0；`read-published` 则把已封存的公开回答写到 stdout。

因此**发布路径的完整调用序列**（与既有 owner 调用同形，只把最后一位换成模式串）：

```
owner = [sender, store, run, db.sock, PORT, 'postgres', exec_login, secret_file]

1) accept p4（Direct）→ 预期 rejected / PUBLISH_ARTIFACT_UNVERIFIED
2) owner + 'check-publish-4'  → 期望 {"artifact_verified":true}, exit 0   ← 真正读制品校验
3) 再 accept p4（同 binding/offer/state）→ 期望 accepted
4) 校验 stream_head / entry（K17P、K17Z）与发布回执
5) owner + 'read-published'  → 读回公开回答，与公开帧逐字节比对

Review：p5 上重复 1)–5)，把 'check-publish-4' 换成 'check-publish-5'。
```

这同时满足"业主见证"与"测试不自己读制品"两条约束——校验由产品二进制完成，测试只发起调用并核对输出。

下一轮就是把它接进 `k18_worker` 并对四组合各跑一次，B 段即可完整收口。

### 12.38 Direct 分支发布成功：两种语言都完成 p1→p4 的封存发布

按 §12.37 接线后（`check-publish-4` → 再 accept）：

| 组合 | 宿主校验 | 二次 accept | stream_head | entry |
|---|---|---|---|---|
| blood:direct | `artifact_verified: true` | **accepted** | 1 | 2 |
| rust:direct | `artifact_verified: true` | **accepted** | 1 | 2 |
| blood:review / rust:review | 不走此路（p4 是 review-only） | — | — | — |

即 **Direct 的完整轨迹成立**：p1 决策+模型 effect+结算 → p2 run-batch 两成员两结算 → p3 回答（answer port 自记录自结算）→ p4 选 publish（offer 1）→ 宿主真实校验制品 → 接受 → 公开流封存（`stream_head=1`、两条 `entry` 对应 `K17P`/`K17Z`）。

- **Rust 与 Blood 在每一步都同形**：同一 offer、同一拒绝码、同一次校验通过、同一条公开流；
- 校验由产品二进制 `check-publish-4` 完成（读私有 store），测试只发起调用并核对输出，未自证。

证据：`/private/tmp/pg30-k18-b-a16hlfil`。

剩余（B 段收口）：Review 在 **p5** 重复同一套（`check-publish-5` → accept → 公开流），再补 `read-published` 读回比对；之后进 C 段两个强杀切点。

### 12.39 B2 轨迹重写：发布路径改为"业主校验 + 授权读回"，并有离线自证

本轮把 `k18_worker.py` 的 p4/p5 从"探测式"改成**断言式**，新增三个可单独测试的纯函数：

| 函数 | 职责 |
|---|---|
| `claim_operation(db, ev, run, pno, loaded, op, arg=…, state=…)` | 领取后解帧，要求 `point/revision/policy/state` 一致，并且**只接受唯一一个**匹配 `op`（和 `arg`）的 offer —— 不再"猜 `offs4[0]`"或"逐个试到通过" |
| `verify_published_frames(...)` | 独立重算 `K17P`/`K17Z`/`K17U`：`part = K17P‖si(len(desc))‖desc`、`seal = K17Z‖run‖si(1)‖si(2)‖sha(part)`、`reply = K17U‖binding‖si(1)‖si(2)‖sha(part)`，与 `entry`/回执逐字节比对 |
| `publish(...)` | 固定顺序：未校验时 accept 必须 `PUBLISH_ARTIFACT_UNVERIFIED` → 只读视角读公开流必须为空 → 业主 `check-publish-{pno}` 必须 `artifact_verified=true` → accept → 断言 `stream_head(1,2,true)`、`stage=succeeded`、决策 `p1..pno` 全 consumed → 公开帧重算 → 只读视角读回内容摘要 → 断言 `effect` 集合未增加 |

同时收紧了两处早期易漏项：p2 在 claim 后断言 `batch_member=[1,2]` 且 `effect` 为空（只有 accept 才能建 effect），p3 要求 owner 的 `sends=effects=receipts=1` 且 outcome 为 `known`。

**离线自证（无 PG、无构建）**：

- `claim_operation`：3 个正例（publish p4、review-only p4、publish p5 带 `state=01`）+ 9 个反例（错 policy、错 state、无匹配 offer 各 ×3）全部按预期通过/拒绝；
- `publish`：2 个正例（p4/p5）+ 8 个反例（提前泄露、校验未通过、内容摘要不符、公开帧/回执被改）全部按预期失败关闭；
- 脚本 `PYTHONPATH=$PWD/v30/tests/k1 .venv/bin/python` 直跑，输出 `Publication helper PASS` / `Claim projection PASS`。

### 12.40 本轮阻塞（真实、非工作流问题）

1. **`pgembed` 源目录缺失**：`k13.inputs()` 需要 `--pgembed-source`，默认路径 `/Users/wxl/Projects/pgembed` 当前不存在；`glob` 全盘无 `pgembed/pyproject.toml`。离线不可重建，本轮无法跑真实 PG 轨迹。
2. **容量不够**：`preflight --peak-gib 2` 被拒（需 2+10 GiB，实测 9.2–9.4 GiB）。同卷 `/private/tmp` 有 56 个 K1.8 历史 scratch（每个约 490 MiB），但清理属破坏性操作，需用户当次确认，本轮未动。

因此 B2 的真实轨迹**仍为 not_run**；阶段性结论只到"代码与离线自证"，不外推为验收通过。

### 12.41 临时目录规则已落地，Direct 发布路径在新卷上跑通；Review 亲证分支缺前置

**输入与临时目录（已写入 `v30/AGENTS.md` 第 2.1 条）**：

- pgembed 现位于 `/Volumes/develop/Projects/pgembed`（旧 `/Users/wxl/Projects/pgembed` 已不存在）；
- V30 临时文件一律写到 `/Volumes/develop/temp/pg-agent/`（卷名是 `develop`，不是 `develops`），该卷 921 GiB 空闲，`k18_worker.py` 的 scratch 已改为该默认值；
- 容量判断改为按落盘卷：仓库卷只剩版本库与小工件，不再用它的空闲量论证构建。

**一处环境副作用**：`pyproject.toml` 的 `pgembed = { path = "../pgembed", editable = true }` 与 `uv.lock` 仍指向旧相对路径，`uv run --frozen` 在离线状态下无法重建（需 setuptools/wheel，缓存缺失）。本轮未改这两个受跟踪文件，而是用 `.venv/bin/python -B` 直接跑（venv 的 editable `.pth` 经符号链接解析到新位置，`import pgembed` 正常）。是否把依赖改成新绝对路径需要单独决定，因为那会改动 `pyproject.toml`/`uv.lock`。

**实测结果（新卷、新路径）**：

- `blood:direct` 全程通过：p1–p3 之后 p4 选 publish → 宿主 `check-publish-4` 校验 → accept → `stream_head=(1,2,true)`、决策 p1–p4 全 consumed、公开帧 `K17P`/`K17Z` 重算一致、只读视角读回内容摘要一致、effect 集合未增长；
- `blood:review` 在 p4 被接受并产生复核 effect（`sends=effects=receipts=1`、`kind=6`），但**复核判定为拒绝**（`stage=failed`、`k17_qualifying_review` 空、`send_outcome` 前缀 `K17J`）。

原因已定位到产品策略，不是脚本错误：`v30/owners/k17/answer_owner.blood` 的 `review_candidate()` 只在候选**恰为工具派生的 54 字节**（`K17 private candidate\nA:…\nB:…`，且 `a<4`、`b=(a+1)%4`、两行 value 满足固定关系）时返回 2（通过），否则返回 4（拒绝）。我们这条轨迹的候选来自模型路径而非工具路径，因此必被拒绝。

结论与边界：

- **Direct 分支**在新卷上可复现地走完封存发布（含宿主真实校验与授权读回）；
- **Review 的"亲证→发布"分支**需要先让 p3 候选走工具派生形状；这属于不同的场景构造，K1.7 的 `test_review_private` 已在专用夹具下覆盖该形状，K1.8 尚未把它接进四组合矩阵。因此 `--stage trajectory` 目前只对 Direct 组合成立，**不能**标为 B2 完成。

### 12.42 依赖改为绝对路径；四组合矩阵按真实分支跑绿

**依赖（用户当次授权）**：

- `pyproject.toml`：`pgembed = { path = "/Volumes/develop/Projects/pgembed", editable = true }`；
- `uv.lock` 两处 `editable` 同步为同一绝对路径，`uv lock --check --offline` **通过**（`Resolved 88 packages`）；
- 离线建 venv 仍缺 setuptools/wheel 缓存，故运行方式用 `uv run --frozen --offline --no-sync`（不触发重建，直接用既有 venv）。旧路径的兼容符号链接保留，仅作兜底。

**四组合真实轨迹（`--stage trajectory`，全绿）**：

| 组合 | p1–p3 | p4 | 结果 |
|---|---|---|---|
| blood:direct | 通过 | 选 publish | 宿主校验 + accept + 封存，`entries=2`、内容读回一致 |
| rust:direct | 通过 | 选 publish | 同上，两种语言同形 |
| blood:review | 通过 | 选 review-only（state `01`） | 复核 effect 结算、**判定拒绝** |
| rust:review | 通过 | 同 | 同 |

Review 两件在拒绝后均满足：`stage=failed`、无 p5、无 `entry`、`k17_qualifying_review` 为空、`send_outcome` 前缀 `K17J`，且只读视角读不到任何内容——与 K1.7 的拒绝分支一致。

**为什么"亲证→发布"仍未接通（结论性）**：`v30/owners/k17/answer_owner.blood` 的 `review_candidate()` 对 `a==2` 直接返回 4（拒绝），而本闭包夹具的工具行固定是 **operand 2 后接 3**（源码注释亦如此说明）。也就是说，在**自然工具路径**下，该夹具的复核结论按设计恒为拒绝；要出现"亲证→发布"，必须像 K1.7 的 `test_review_private` 那样由**受信夹具**注入 class-1 行与满足 `value = 0x41… + 4352*(1+a)` / `0x42… + 4096*(1+b)`、`b=(a+1)%4` 的候选（`k14.trusted_later` + 候选存储写入）。

这属于"用夹具换可达性"的口径选择，K1.7 已对 Blood 做过；把它接进四组合需要显式标注为 fixture-seeded，不能与自然轨迹混为一谈。此处提请用户确认后再做，避免把夹具结论冒充自然轨迹。

`not_run` 现为：`c_restart`、`pg_negative_matrix`、`c17_differential`、`k1_9`、`k2`。

### 12.43 修正 §12.42 的结论：亲证可能在自然路径下可达，不必先上夹具

`v30/owners/readonly_tools/owner.blood` 的读数：

```
lookup_a(index) = 0x41000000 + 4352*(1+index)   // index 0..3 → 0x41001100/2200/3300/4400
lookup_b(index) = 0x42000000 + 4096*(1+index)   // index 0..3 → 0x42001000/2000/3000/4000
```

而 `review_candidate()` 的通过条件是：A 行 class 收窄为 `1`、`a<4`、`b=(a+1)%4`、且
`value_A = 0x41000000+4352*(1+a)`、`value_B = 0x42000000+4096*(1+b)`。把两者对齐可见：

- **a 与 b 就是工具的下标**（公式完全吻合）；
- 通过需要 `a ∈ {0,1}` 且 `b = a+1`（`a=2` 被显式拒绝，`a=3` 不满足 b 的取值）；
- 也就是 **A 取 index 0 或 1、B 取 index 1 或 2** 时，工具返回的数值天然满足公式。

本轨迹当前得到的是 A=2、B=3，因此被拒。这只说明**模型选择的下标**不是 0/1，而不是"自然路径不可能"。§12.42 把它写成"必须靠夹具"是过早结论，现予更正。

下一步（比接夹具更干净）：找到模型决定工具下标的位置——`candidate_generation.py` 里 `p.arg` 与 `main.blood` 的 batch 分支——看它由 offer id、ordinal 还是输入载荷派生；若能通过输入让下标落到 0/1，则四组合可在**自然路径**下跑出"亲证→发布"，无需 fixture-seeded。

若下标不可控，再回退到 K1.7 的受信夹具（`k14.trusted_later` + class-1 行注入），并显式标注 fixture-seeded。

### 12.44 接缝已定位：工具下标来自批成员参数，夹具需要变体

链路贯通如下（全部有源码依据）：

1. `answer_dispatch.inc:5` 的 `k17_answer_arg(index)` 从 **回答请求里的工具结果** 取值：
   `ctx.answer_input.tool[index/3]` 的 `outcome_class / operand / value`；
2. 这份 `answer_input` 由 `k17_answer_material` / `k17_later_projection` 从**已记录的两次工具 effect 结果**拼出；
3. 工具结果由 `readonly_tools` 用**批成员参数**里的下标去查表：
   `lookup_a(index)`/`lookup_b(index)`，其数值恰好等于 §12.43 的公式；
4. 批成员参数在自然路径由策略的 run-batch 请求给出，在夹具路径由 `k14.trusted_later` 的 `member_wire(...)` 写死为 `bytes([slot])+b'private fixture parameter'`（slot ∈ {3,4}）。

因此"亲证→发布"的开关是 **A/B 两个工具下标必须是 0/1 与 1/2**，而现成的 `trusted_later` 会把下标写成 3/4（越界 → class 收窄不成立 → 拒绝）。所以按用户批准走 fixture-seeded 时，不能直接复用 `trusted_later`，需要一个**变体**：

- 与 `trusted_later` 相同地写 p2 的决策帧、offer、evaluation 与两个批成员；
- 区别仅在批成员参数：A 用 `bytes([0]) + 尾部`、B 用 `bytes([1]) + 尾部`（或 A=1、B=2 的另一组）；
- 之后仍走**真实** owner 执行两次工具、真实结算、真实 p3 回答与 p4 复核，只是在结果里标注 `fixture-seeded`。

本轮到此为止：只做了只读定位与文档更正，没有新增代码、没有跑新轨迹。下一步即实现该变体并在四组合上跑"亲证→发布"，结果单独归类为 fixture-seeded。

### 12.45 fixture-seeded 变体已实现并跑到 p3，卡在回答输入投影

按用户批准实现了 `--stage fixture`：

- `fixture_p2(...)` 由 K1.7 的 `trusted_later` **逐字复制**而来（同一决策帧、offer、evaluation、两个批成员），唯一改动是批成员参数里的工具下标：slot 3 → 0、slot 4 → 1；
- 之后全部走真实路径：accept p2、真实 owner 执行两次工具（`sends=effects=2`）、逐个 `ingest`+`settle`、p3 领取与策略执行；
- 结果在 `results[*]` 里带 `fixture_seeded: true` 与 `seed: {slot_3, slot_4}`，与自然轨迹分开归类。

**实测停点**（blood:review）：

```
accept p2          通过（逐字复制的夹具帧被接受）
owner 两次工具       sends=2 effects=2 trap=0
两次结算            通过
p3                 已存在且 open
claim p3          → rejected / ANSWER_INPUT_BLOCKED
```

即：夹具把 p2 与两次工具都跑通了，但 **`k17_later_projection` 在 p3 拒绝生成回答输入**（返回空行）。`claim_decision_v1` 的分派是先找到决策再调这个投影，所以能确定 p3 存在、是投影这一层拒绝的。

这说明下标 0/1 这组虽然满足复核公式，却不满足回答输入投影自身的准入条件——两者存在**额外耦合**，不是"任意合法下标都行"。

下一步（很具体）：读 `k17_later_projection`（`0007` 第 1588 行起）里对两次工具结果/批成员的一致性校验，找出它接受的 `(slot3 下标, slot4 下标)` 组合；再看这些组合中是否有同时满足复核关系 `a∈{0,1}、b=(a+1)%4` 的。若交集为空，则可以**确定**：在这套闭包夹具下"亲证→发布"不可达，应把结论写成"夹具不支持该分支"，而不是继续试下标。

### 12.46 交集非空：夹具的下标不是自由参数，而是 seed 派生

读 `0007` 得到完整判据（这是上一轮问题的答案）：

1. `k17_tools_context(rid,3)`（第 346 行起）对两个批成员逐条要求
   `m.argument = set_byte('\x00',0,(seed + e.ordinal - 1) % 4)`，
   即 **slot 3 的下标 = seed、slot 4 的下标 = (seed+1)%4**，并且还要核对
   `m.slot = e.ordinal + 2`、`target_digest` 与对应 tool pin 一致、effect 已 settled、
   `accepted.result_frame` 里的 effect 序列一一对应。
2. `seed := k17_batch_seed(rid, parent.trigger_fact_seq, predecessor_frame)`（第 97 行），
   其值 = **p1 模型 effect 的 `send_outcome.evidence_bytes[122]`**，也就是那一次模型调用的 outcome class；
   该函数还要求 p1 的 128 字节证据满足 `K16E‖identity‖\x01` 结构、request/authorization/receipt 全部自洽。
3. `review_candidate()` 要求 `a<4`、`b=(a+1)%4`、且 **`a≠2`**，其中 a、b 就是上面两个下标。

把 1 与 3 对齐可见：**夹具强制的下标对恰好就是 `(seed, (seed+1)%4)`，天然满足 `b=(a+1)%4`**。
所以交集问题有确定答案：

- 交错**非空**：只要 `seed ∈ {0,1,3}` 就能通过复核；
- `seed = 2` 时按设计拒绝（`a≠2` 那条就是为此写的）；
- 我上一轮把下标硬写成 0/1，只有 `seed=0` 才合法，因此 `k17_tools_context` 返回 NULL、p3 报 `ANSWER_INPUT_BLOCKED`——这是**参数必须 seed 派生**，不是分支不可达。

**结论：这套夹具支持亲证分支**，条件是让成员参数由 `seed` 计算，而不是写死。`seed` 又来自 p1 模型调用的 outcome class：正常成功路径通常为 1，因此亲证应是常态；只有当 p1 那次模型调用的 class 恰为 2 时才会被设计性拒绝。

下一步实现（很具体）：夹具写成员参数时先取
`SELECT k17_batch_seed('<run>', <p2 fact_seq>, <body>)` 或直接从 p1 的 `send_outcome.evidence_bytes[122]` 读 seed，
再按 `(seed, (seed+1)%4)` 填 slot 3/4；若该 run 的 seed 恰为 2，则据实记为"该 run 被设计性拒绝"，另起一个新 run（新 run 的 p1 class 不同）再跑，而不是改判据。

### 12.47 实测坐实：seed 决定下标，seed%4=2 才被设计性拒绝

在自然轨迹里加了一行只读探测（`send_outcome.evidence_bytes[122]`，即 `k17_batch_seed` 的取值）：

```
blood:review  seed=110  → 110 % 4 = 2  → a=2 → review_candidate 拒绝 → stage=failed
```

这与 §12.46 的推导完全吻合：

- `k17_tools_context` 强制的两个下标是 `(seed%4, (seed+1)%4)`；
- `review_candidate` 只在 `a==2` 时拒绝；
- 110 % 4 = 2，所以本次拒绝是**设计行为**，不是夹具缺陷、也不是我参数写错。

**因此交集非空**，且判据可以写成一句：`seed%4 ∈ {0,1,3}` 时亲证成立并可继续到 p5 发布；`seed%4 == 2` 时该 run 按设计拒绝。

`seed` 取自 p1 模型调用的 outcome 证据字节，随 run 变化（约 3/4 概率非 2）。所以"亲证→发布"的正确做法不是调整夹具下标（夹具与自然路径本来就一致地由 seed 派生），而是**换一个 seed%4≠2 的 run**：同一组合重跑到满足条件，或对 `seed%4==2` 的 run 如实记为"设计性拒绝"。

这同时说明我前两轮的两处误判都应废弃：既不是"必须上夹具"，也不是"参数要硬写 0/1"——**下标一直是 seed 派生，夹具不需要改**。

---

## 14. 正式门整合与 Step 1–3 实跑汇总（当前权威口径）

> §12 的逐节记录是按准入轮次留下的历史调试流水（含已回滚、已更正的中间假设，如 §11.1 字段 9、§12.15 顺序、§12.42 夹具必要性等，均已在对应节或 §14 更正）。**当前实现与验收口径以本节为准。**

### 14.1 产品改动与新增文件

| 文件 | 作用 | 状态 |
|---|---|---|
| `v30/plugins/policies/rust/guest_policy.rs` | 产品 Rust 策略：手写 canonical ABI，`policy_direct`/`policy_review` 互斥 `--cfg`，不 import 探针 | 源码冻结，`sha256 ed619eec…` |
| `v30/contracts/runner/rust-policy.lock.json` | 独立 Rust 制品锁（不改 `manifest.toml`）：双 rustc 身份（宿主 1.99.1 / guest 1.100.0）、wasm-tools、WIT/engine/profile 交叉摘要、target 库清单、内联 recipe 与 sha256、两件 core/component 摘要 | 已冻结，门内开跑前逐字段核对 |
| `v30/tests/k1/k18_oracle.py` | A 段独立期望：只读 `manifest.toml`/`expected.json`/`decision-*.json`，不 import 策略；按操作身份比较；判定器自检 | 已冻结 |
| `v30/tests/k1/k18_pg.py` | B 段共享 `RunDriver` + 四组合轨迹 + 26 条 PG 负例 + 卡面反事实 | 已冻结 |
| `v30/tests/k1/k18_owner_proxy.py` | C 段独立 owner 观测代理：`O_APPEND` + `flock` + 独立哈希链文件，记录 `worker_pid` 与真实 owner `results` | 已冻结 |
| `v30/tests/k1/k18_restart.py` | C 段监督者 + worker 子进程：两个切点、字节级前缀快照、跨进程 binding 重算与连续性审计 | 已冻结 |
| `v30/tests/k1/test_cross_language.py` | 正式门入口：离线预构建一次 → 多轮 `sandbox-exec` 断网子进程（每轮新 PG 簇）→ 规范化结果逐轮严格 `==` | 已冻结 |
| `v30/AGENTS.md` §2.1 | 用户授权的临时目录规则：`/Volumes/develop/temp/pg-agent`，pgembed 在 `/Volumes/develop/Projects/pgembed` | 已写入 |
| `pyproject.toml`、`uv.lock` | 用户授权的 pgembed 绝对路径更新（`uv lock --check --offline` 通过） | 已更新（未暂存） |

### 14.2 卡面验收项 → 门内对应实现（逐条映射）

| K1.8 卡原文要求 | 门内机器判据 |
|---|---|
| 四组合在同一 schema、同一宿主、同一输入等价 | 四组合只差起始第一片叶子（制品字节），输入载荷、mask=3、`accept_profile` 相同；Direct 两件 `ops` 一致、Review 两件 `ops` 一致、四者 `candidate_digest` 相同 |
| Direct 与 Review 复核轨迹必须不同 | Direct 在 p4 选 publish（4 点发布终态）；Review 在 p4 选 review-only + `state=[1]`（owner 发出 kind=6 复核 effect），亲证后 p5 选 publish（5 点发布终态）。A 段另有跨模式反证 5 格不符 |
| binding 因策略摘要不同而不同、与 pin/点/修订一致且提交时校验回显 | `run_pin` policy 摘要 = store 实物 = 帧字段 9；单变量反事实只改字段 9 → binding 变、旧 binding 在离线 `ref.verify` 与 SQL `accept_v1` 双双拒绝（`BINDING_MISMATCH`/`BAD_BINDING`）；accept 后 SQL 审计 `accepted_offer/accepted_try/revision/binding` 与 `proposal_frame` 回显包含 binding；跨进程新鲜子进程重算 P1 binding 一致 |
| 策略状态不来自内存或响应回显 | C cut 2 在 p4 复核结算后 SIGKILL worker，新进程 spec 不含 `state` 字段（且断言不含），只靠 `claim_decision_v1` 拿到快照字段 21=`0x01`、字段 11=`sha256(0x01)`、`project` 的 `state=[1]` |
| 正例：重启前后点号、修订、binding 连续 | C 监督者对重启后所有已消费点核验 `point_no` 连续、`predecessor_point_no` 链、`SHA256(domain‖frame)==binding`、快照字段 `6==point_no`、`7==revision`，且新进程首个认领点为 2（cut 1）或 5（cut 2），均 `try_no=1` 非 replay |
| 反例：按 offer ID 而非操作选择 → 违约 | A 段比较按操作而非数字 ID（08/09 ID 重映射天然通过而硬编码 41/73 被判 8 格不符）；判定器自检 `wrong_operation` 20/20 被抓 |
| 反例：用 JSONB 文本重算 binding → 摘要不符被拒 | PG 负例 `accept-binding-recomputed-from-jsonb-text`：用投影 JSON 文本算 `SHA256(domain‖json)` 作 binding 提交 `accept_v1` → `rejected/BAD_BINDING` 且全行零变化 |
| 反例：缺被 pin 制品 → 阻断而非换最新版 | 专用 run 自有 store 中移走被 pin 策略叶（其他叶仍在）：产品 runner 不能选出任何策略；把另一版策略放到该文件名路径、仍传原 pin 摘要 → `ARTIFACT_DIGEST` 拒绝且未起调用；恢复原字节后同一 run 正常执行策略 |
| 反例：从第一轮重跑 → 判违约 | PG 负例已消费 p1 再 claim → `POINT_NOT_OPEN`；C 段每个场景在 worker #2 完成后由监督者现场发起 `claim p1` → `POINT_NOT_OPEN` 且前缀快照零变化 |
| 跨进程恢复不重发、前缀不重跑 | C 6 场景（cut1 四组合、cut2 两 Review）：SIGKILL 退出码 `-9`，postmaster PID 全程不变；worker #2 是不同 PID、全新 libpq 连接；前缀 16 组表（含 `command_request` 原键行）在杀前、杀后未启 worker 2 时、worker 2 完成后三次字节级相等；代理日志哈希链完整、仅含两个 worker PID、前缀 effect UUID 在后段零出现、全程无 effect UUID 重复执行；cut 2 后段零外部 effect 且必有 `check-publish-5` |

### 14.3 两轮正式实跑

- B 段单独双轮（`/segment b --rounds 2`）：PASS，`rounds_identical=true`，规范化结果摘要 `2218d43cd5c19931…`（独立新 PG 簇 ×2，Seatbelt 断网见证通过）。
- 整卡 A+B+C 双轮（首次整合）：PASS，`rounds_identical=true`，规范化结果摘要 `6bccd87446b8c5e6…`（A 64 格 + 16 控制 + 自检 84/84 + 硬编码 ID 8 格；B 四矩阵 + 两拒绝 + 26 负例 + 反事实；C 6 强杀场景全过且 postmaster 全程未重启）。
- 清洁源码 + 测试源码自哈希钉死后的**最终正式整卡两轮门**（`test_cross_language.py --segment all --rounds 2`）：**PASS**。
  - 保留根：`/Volumes/develop/temp/pg-agent/k18-all-595plzkq`；
  - `round-1/result.json` 与 `round-2/result.json` **逐字节相同**，sha256 均为 `7aef22dec7b12a2b815017487f79f2b3380bffa45cf8f39a1cff7e36cb0ce076`（33,620 bytes）；去 `not_run` 后规范化语义摘要 `9626189659b877c9d7c4bdf2e2e94640956668b540e4f09a6910faab33a40a4a`；
  - 关键文件集合摘要（6 文件按名排序 `name digest` 列表的 sha256）：`3ba28eb746072b98510db0e5290f056b3dc7d1a31ac55235dd5f531c2d7a7ccc`；
  - `built/rust-guest` 制品摘要与锁内一致（direct component `8a485f72…`、review `b77d3a74…`，且与早期实测摘要完全相同，再次证明跨构建确定性）；
  - 5 个测试源码 sha256 已被门在轮前、两轮子进程结果内、全部轮结束后逐一核对相等：`test_cross_language.py 8075086f…`、`k18_oracle.py e3b89316…`、`k18_pg.py 92d781db…`、`k18_restart.py 67e7e840…`、`k18_owner_proxy.py 48a861b1…`；
  - 迁移 SQL `0001–0007` 自 K1.7 后未改动（K1.8 只新增文件，不触碰迁移字节与既有门断言）。

`not_run`（K1.8 卡合同要求明示）：`c17_differential`、`k1_9`、`k2_*`（模式/委派/撤销/激活换代/持久等待/清理债务）、`send_window_sigkill`、`pg_crash`、`backup_restore`、`real_provider`、`network`。

### 14.4 独立原生只读 V 复核（第一轮 V 与观察闭环）

- 第一轮独立原生只读 V 对 §14.3 的证据根 `k18-all-595plzkq`（含 5 个测试源码哈希、built 17 sources / 10 artifacts、两轮字节相等、A 64 格独立复算、26 负例、round-1 与 round-2 共 12 个代理目录哈希链逐行重算）给出 **`VERDICT: PASS`**，阻断发现 **0**。
- V 另给 5 条非阻断观察，已全部落实为测试代码更严断言（不改产品、不改迁移）：
  1. SQL 侧改用**未修改的另一帧真实 binding** `s2.binding` 提交本帧 `accept_v1` → `BAD_BINDING`，与离线“旧 binding 对新帧”语义严格对应；
  2. `hardcoded_offer_id_failures` 只统计 `compare` 在 `operation` 字段失败（而非仅 `next_state`）的格数；
  3. forced Review 控制额外记录 `offer_id` 与 `operation`，并断言 `operation == {'op':'ask','arg':'review-only'}`；
  4. `k18_oracle.load_contract` 显式断言 `expected.json` 与 16 个向量文件 sha256 等于 `manifest.toml` 登记摘要（用 `tomllib` 读 manifest）；
  5. 负例 `snapshot_run` 扩展到 31 张表（补入 `answer_freeze`、`sessions`、`session_record`、`session_binding`、`start_profile`）。
- 因测试源码哈希随上述改进变化，重跑最终 `--segment all --rounds 2`，并将新证据根交同一独立 V 做增量复核。

### 14.5 K1.8 最终验收结论（PASS）

- 改进后的最终正式门：证据根 `/Volumes/develop/temp/pg-agent/k18-all-ypvgn6qu`；两轮 `result.json` **逐字节相同**（各 33,944 bytes，sha256 均为 `9074cd7340669fb48058e4c52960c637c2528f42016a699f9c08efcaae73d82e`），规范化语义摘要 `b083b3b5727b09e833d17c572cb54e3815052412c71037e3bf9cf088b1ba8820`；6 文件关键集合摘要 `61b73d2b19d12dfc3bf20c326765bdaa535ac0554261364c459bd0ca5142aef7`。
- 最终测试源码 sha256：`test_cross_language.py 331f9900…`、`k18_oracle.py d586c67f…`、`k18_pg.py d8ff0ccf…`、`k18_restart.py 67e7e840…`、`k18_owner_proxy.py 48a861b1…`（门内轮前、两轮、轮后核验一致）。
- **最终独立原生只读 V 增量复核：`VERDICT: PASS`，阻断发现 0**，5 条观察全部闭合（V 独立重算 12 条代理哈希链、核对两轮字节相等、built 与当前源码哈希全一致、A 64 格与 B/C 结果）。两条非阻断口径事实按 V 指正记录如下（**不影响 PASS 裁决，不再为纯文字阈值重跑**）：
  1. `hardcoded_offer_id_failures` 实测确定性值为 **4**（`decision-08` 的 direct/review 操作错位 × blood/rust 两制品族），门内阈值为 `>=2`（相比旧 8 格混合口径，现在 4 格全部是纯 operation 不符；V 确认未造成虚假通过）。
  2. 仓库 schema 实际共 **30** 张表（`0001–0007` 的 `CREATE TABLE` 恰为 30 张），`snapshot_run` 实际覆盖 **30/30 张全部 schema 表**（原“31 张”系笔误；V 独立数出代码恰为 30 个表名，全部覆盖）。

K1.8 机器门与独立 V 均已完成；未暂存、未提交、未推送（按 K1 统一收尾规则在 K1.9 全绿后一起执行）。
