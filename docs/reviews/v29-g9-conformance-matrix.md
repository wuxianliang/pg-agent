# V29 G9 一致性矩阵

原合同：[Gate §2/§4](../plans/v29-g9-async-multilang-plugins-gate-2026-12-29.md)；具体判据：[R2 §7](../plans/v29-g9-implementation-plan-2026-12-31.md#7-原-id-追踪表)。[补证和限定范围](v29-g9-0-followup-qualification-2027-01-01.md)只证明技术可行性。

预冻结清单 SHA-256 `7ba0248f3e96db1d66da4b93124f2d2f5996d4a3d014ca3dbecae928f2a15f8d`。原始 38 向量、10 谓词全部列出；G9-S1 选择 C17、Rust、MoonBit 全方向、L1+L2，分母 30 向量、9 谓词。仅 L3 的 C01–08 和 P6 在范围外。无生产启用。

当前为 G9-2 默认关闭执行器（step 35）与 G9-2.S 子调用 successor（step 36、`profile-v2`）候选，基于提交 `5896e7b763f7f93f61a48b86b6195b4247d59470`。正式无参入口 `v29/tests/test_g9_async_live.py` 已实现并在两个全新绝对路径干净副本（r1/r2，各自空 target/cache、固定路径 remap 与 `@rpath/libpgagent_async_native.dylib` install name）重建与串行运行；两次最终 dylib SHA-256 均为 `dcb5706ccf98c2d1187407051ae5a3e7290e928e3d58251797e57df4b2bf9c5b`。每轮 12/12 命令成功：静态 315、注册 169、`accept --profile g9` 与隔离 R05 27/27 通过；正式 A01–A10/B06 共 56 项（含全正负子例）真实 PG 观测 PASS；`--preflight` 31 项与 B06 8 阶段、SQL 目录、B1/B2 9 项、向量 5 项、G9-2.S 矩阵 13 项等 5 个外部探针按原义只记 `PRECHECK_ONLY`，Rust 参考协议双轮校验通过。证据：`prompt-exports/g9/5896e7b763f7f93f61a48b86b6195b4247d59470/r1/clean-round-42d10ec161/round-summary.json`（SHA-256 `c81366e4dc27d4cc0b9d596894e1abde35c8dc980a15afb7c5fb6836f403fa9b`）与 `prompt-exports/g9/5896e7b763f7f93f61a48b86b6195b4247d59470/r1/async-live-c351245390af4154a616af4a3d1afe59/result.json`（`1b72264fd08c9e98845f4cf48395c033b4d451b0663c6b0f2eb63168f2bbe8d8`）；`prompt-exports/g9/5896e7b763f7f93f61a48b86b6195b4247d59470/r2/clean-round-f21dd9a070/round-summary.json`（`dd2cc0b115cc94b9546d336cfe2d60e11ecd571eec725a5c08732f123db28efe`）与 `prompt-exports/g9/5896e7b763f7f93f61a48b86b6195b4247d59470/r2/async-live-5933508cd0ea48c79b11f782649acd68/result.json`（`c78b00e813c3a72281224a1a3264dff31bb830f5a273efa6ec5dda4d14ec8bbe`）。

本结论仅闭合 **G9-2 里程碑**；G9-S1 预冻结的三语言全向 L1+L2 范围、其余原向量与谓词仍未完成，正式分母保持原 **38 向量 / 10 谓词**。预检、切片自测、历史失败与已标记 superseded 的旧构建不计正式 PASS。残余与重入条件登记在[偏差台账](v29-g9-deviation-ledger.md)与 `v29/README.md` 的 G9 节。

## 原始向量

| ID | 波次与入口 | 资格要求 | S1 纳入 | 结论 |
|---|---|---|---|---|
| W01 | 1 S/Q | exact surface；错版本、缺 async、额外 import、未声明 WASI 拒 | 是 | `NOT_RUN` |
| W02 | 1 S/Q | 三 world 各准入，六向互冒、core 带 async、host 带 stream 拒 | 是 | `NOT_RUN` |
| W03 | 1 S/Q | 函数 kind/async 位入摘要，错放同步 world 拒 | 是 | `NOT_RUN` |
| W04 | 1 Q | 独立 approval/attestation；借用旧审批、错 build 拒 | 是 | `NOT_RUN` |
| A01 | 2 A | 真实 async 初始化/根/子入口和最外层让出；同步冒充、只耗尽总 fuel 才退出均拒 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A02 | 2 A | 真 invoke/query、兄弟隔离与挂起安全点；错目标/回调、越权/RLS、失败子树残留均拒 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A03 | 2 A | 真实 future 单 resolve/consume；零 wake、空 wake、自唤醒无业务进度、重复完成分别判定 | 是 | `PASS (G9-2 formal r1/r2; duplicate-completion unit-only per ledger; not G9-S1)` |
| A04 | 2 A | 真实 stream 多块，改变读粒度比有序字节、EOF 与峰值；模拟类型、超限、乱序、提前 close 拒 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A05 | 2 A | 按 §3 分根/子计算、协作、静止、SPI 锁等待；证入口与中断先后、最大切片、取消时延、同 PID 健康，不以 kill 冒充 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A06 | 2 A | 写端真实 Pending→消费→完成，满容量不丢块；双向等待有界拒绝，区分重轮询与业务进度 | 是 | `PASS (G9-2 formal r1/r2; 4/5th child-call unit-only per ledger; not G9-S1)` |
| A07 | 2 A | typed error、PG ERROR、清理二次错误与中断竞合；无穿栈/成功发布，空状态与已污染状态不得混算 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A08 | 2 A | 父子 fuel 只计一次、失败与子回滚不返还；同步 SQL 含发布阶段不延长根/外层截止 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A09 | 2 A | 实例 nonce 与重置哨兵；跨 step 状态/句柄复用拒 | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| A10 | 2 A | 资源净零；检查持久 schema、摘要前像白名单，无 task/waitable | 是 | `PASS (G9-2 formal r1/r2; not G9-S1)` |
| B01 | 3 B | C17→Rust 子帧 WAIT；两宿主 step 不计 | 是 | `NOT_RUN` |
| B02 | 3 B | Rust→C17 结果影响调用方；异事务拒 | 是 | `NOT_RUN` |
| B03 | 3 B | MoonBit async callee 身份，core 替代拒 | 是 | `NOT_RUN` |
| B04 | 3 B | MoonBit async caller 真 import，缺工具 NOT_RUN | 是 | `NOT_RUN` |
| B05 | 3 B | 相同向量 response/error/stream 摘要一致，错字节红 | 是 | `NOT_RUN` |
| B06 | 2/3 A/B | 父子恢复前后 PID/xid/root attempt 相等，跨连接反例 | 是 | `PASS (G9-2 Rust A/B formal r1/r2; G9-3 language parity NOT_RUN)` |
| C01 | 5 C | 提交前仅截断；A 回滚时 intent、B 义务/claim/boundary/动作均零，旧 worker 不抢 B | 否 | `NOT_RUN (scope-excluded)` |
| C02 | 5 C | A→B→C 新 attempt 与 fence；T-R 后崩溃只交原 C，旧 fence 能读历史不能写 | 否 | `NOT_RUN (scope-excluded)` |
| C03 | 5 C | C 新 root/step/实例，旧 handle 拒 | 否 | `NOT_RUN (scope-excluded)` |
| C04 | 5 C | 独立 observer 证 OP30→20→桥接→21；未桥接零 21，20/21 Unknown、21 Replay、无有效批准均零动作 | 否 | `NOT_RUN (scope-excluded)` |
| C05 | 5 C | 补偿与 T-R 排他，覆盖 C 失败、次数/时间边界、撤销与不可逆授权竞合、未知结果不重发 | 否 | `NOT_RUN (scope-excluded)` |
| C06 | 5 C | 先验恢复门，历史缺行与提交未决分测；四类结果、第二义务、CAS/JSONL 断档无假 not_sent、重发或误续 | 否 | `NOT_RUN (scope-excluded)` |
| C07 | 5 C | 并发只建一个 C，成功/失败两路各出唯一正常模型后继；原业务只扣一步，外部预留与核销在崩溃后幂等 | 否 | `NOT_RUN (scope-excluded)` |
| C08 | 5 C | 持久字段、digest 前像与重启证明只有业务数据，无 durable stack | 否 | `NOT_RUN (scope-excluded)` |
| D01 | 4 D | activate/invoke/settle 走真实 claim，子帧不增 attempt；旧路径不可抢占、旁路或污染历史 | 是 | `NOT_RUN` |
| D02 | 4 D | 取消与执行/发布顺序可复核；取消赢后不发新 step；锁图含反序并发和超时清理 | 是 | `NOT_RUN` |
| D03 | 4 D | 相同身份一次 receipt，重复仅重读/拒绝；相反锁序与未证回滚不得双写 | 是 | `NOT_RUN` |
| D04 | 4 D | prepared 后过期、换 fence、abort ACK 丢失；旧事件只读、unknown/debt 有责任人且重启可见 | 是 | `NOT_RUN` |
| D05 | 4 D | 重启前后实际调用差分零，未决不得 fallback 或重进；5 另测桥接与 C 交付 | 是 | `NOT_RUN` |
| R01 | 6 R01 | G5 core 合同、resolver、执行、封装全绿 | 是 | `NOT_RUN` |
| R02 | 6 R02 | G6 B 三语言 core 构建与 live，非 async 证据 | 是 | `NOT_RUN` |
| R03 | 6 R03 | G7 同步、X01、旧合同及 Harness R2 回归 | 是 | `NOT_RUN` |
| R04 | 1/6 R04+Q | 角色成员、owner/ACL、函数/触发器、PUBLIC/private 拒绝 | 是 | `NOT_RUN` |
| R05 | 每次 M/6 R05+G | 旧集合、g9 逐波闭包、保留洞、未知版本、两轮 apply/replay/cleanup；准入与可执行分封，错库/升级/篡改拒绝 | 是 | `NOT_RUN` |

## 原始谓词

| ID | 波次与入口 | 资格要求 | S1 纳入 | 结论 |
|---|---|---|---|---|
| P1 | 1 S/Q | W01–W04 live 与 static，拒绝零进入 | 是 | `NOT_RUN` |
| P2 | 0E、1–2 E/S/A | 两轮锁、resolver/native、engine 指纹、交叉加载拒绝 | 是 | `NOT_RUN` |
| P3 | 2–3 A/B | 三语言独立 build.json、两轮同字节、B 全向 | 是 | `NOT_RUN` |
| P4 | 2 A | A01–A10 真 PG、受控 query/invoke | 是 | `PASS (G9-2 formal; not G9-S1)` |
| P5 | 4 D | D01–D05 原账本、单 settlement | 是 | `NOT_RUN` |
| P6 | 5 C | C01–C08、§6 每窗、真实 V25 与恢复 | 否 | `NOT_RUN (scope-excluded)` |
| P7 | 1–6 Q/A/D/C/I | 无策略、生产、撤销、漂移、普通角色、直 SQL 及绕路零执行；正例只限资格 | 是 | `NOT_RUN` |
| P8 | 6 R01–R05 | 同候选旧版实跑和 cleanup | 是 | `NOT_RUN` |
| P9 | 6 I | README、matrix、ledger、两份独立复核记录及 digest | 是 | `NOT_RUN` |
| P10 | 0/6 I | 原分母与 S1 并列，逐项状态和缺口不可删 | 是 | `NOT_RUN` |


## G9-2 正式验收与残余

- 正式入口 `v29/tests/test_g9_async_live.py` 无参数执行：每轮 56 个 PG/static 观测，覆盖 A01–A10 与 B06 每个向量的正、负子例；`--preflight` 保持 31 项 `PRECHECK_ONLY` 原义，未冒充正式 PASS。
- 新增协议探针：真实 `future` 跨调度 pending/wake/consume、静止无 wake、空 wake、8 次自唤醒有界失败、pending 取消与同 PID 恢复；真实 `stream` 四种读粒度、4 块 EOF、提前关闭前缀字节、可观察 capacity/pending/over-capacity trace；A02 的 64 KiB 传输帧边界。对应向量文件 `v29/wasm/vectors/g9-async.json`（SHA-256 `fcea28bb2051d5bac9d374eb5a02b17b36876433e7d98987806037da0c1cf4e3`），由 `v29/wasm/languages/rust/async` 零依赖参考协议实现两轮干净重建校验。
- 两个独立撤销集群（child approval revoke、parent approval revoke）分别验证等待中撤销返回 `55000`、零持久差量且两个集群清理证明有效；主集群与额外集群清理均满足 `pg_ctl_returncode=0`、`postmaster_pid_absent=true`、`root_removed=true`、`socket_removed=true`、`destroyed=true`。
- 未闭合/非目标：G9-S1 其余 W/B/D/C/R 向量与 P1–P3、P5–P10；B01–B05 三语言互调、D01–D05、C01–C08、P6 范围外项仍按上表 `NOT_RUN` / `NOT_RUN (scope-excluded)`。E3 pinned Rust guest 的精确重建受本机 nightly 1.102.0 工具链不可用阻断（见台账 `G9-2-RUST-GUEST-REBUILD`）；native/Rust unit 覆盖的重复完成与第 4/5 次 child call 边界单列于台账 `G9-2-UNIT-BOUNDARIES`，不冒充 PG formal。
- 旧 r1 证据（`clean-round-53f1d30e05`、library `a541ace0…`、formal `async-live-c9b8…`）因绝对 `LC_ID_DYLIB` 路径导致跨路径字节不一致，已记入台账并保持原样保留，不计入最终两轮。
