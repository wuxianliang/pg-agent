# 调查：Kyber live query 对 V29 G4 runtime 的可用性 spike

| 项 | 值 |
|---|---|
| 日期 | 2026-12-16 |
| 状态 | spike 实测结论，非计划、非冻结文档；不构成任何 gate 证据或实现授权 |
| 方法 | disposable scratch 集群（`~/.cache/kyber-spike/`，已销毁）；pgembed main 分支 PG 18.4 固定树内已编译的 kyber 0.1.1；未进 `v29/`、未改 `toolchain.lock`、未触碰任何冻结件 |
| 触发 | 2026-12-16 pgembed pg19 底座调查的分支结论：kyber 不需要 pg19，本地 18.4 树已有 |
| 判定基准 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §5.6、§9.1、§10.2 |

## 0. 结论（TL;DR）

**kyber 能承载 §9.1 `wait` 的「检查→订阅→权威重读」形状，且实测语义与 V29 的 fail-closed 文化同构。** 它应当作为 G4 runtime 读侧反应性的**候选实现机制**进入设计输入，但只能作通知/唤醒层——这恰好也是它自己的设计边界（worker 状态全在内存、重启即失效、客户端必须重订阅）。它不触碰写路径、不构成第二权威、不在事务内做外部 IO。

**但它不是银弹：失效信号是带内数据行而非错误**（`{"epoch":0}`、`{"expired":true,...}`），调用方必须显式识别；成熟度 0.1.1（PGXN testing，pgembed pin 未发布 main commit）；进任何权威路径前需要自己的 gate 证据。

## 1. 实测事实（全部实跑，单机 macOS arm64，PG 18.4）

### 1.1 基础形状（T2，events tail 订阅）

订阅 `SELECT global_seq, entity_type, kind FROM events ORDER BY global_seq`（模拟 `v29_cordis.events` append-only tail）：

| 事实 | 实测 |
|---|---|
| 初始结果 | 一次性全量行 + 列类型元数据 + 状态 digest，`seq` 单调 |
| 单行 INSERT commit | 一条编辑消息：`{"edits":[["a",3,["4","run","effect_settled"]]],"txids":["756"],...}` |
| 单事务多行 INSERT | **同事务的多行合并进同一条消息**（两个 `["a",...]` 编辑、同一 txid）——commit 边界即投递边界 |
| UPDATE | 表达为位置编辑对 `["r",1],["a",1,[...]]`（remove-at + add-at），无独立 "changed" 类型（raw SQL 层） |
| 智能失效 | 写**无关表**后 `kyber.next` 等满 1.5s 零行——read-set 追踪生效，不会空唤醒 |
| ROLLBACK | 中止事务完全不可见 |

### 1.2 推送延迟（T3，单行 run status 订阅）

订阅 `SELECT status, digest FROM runs WHERE run_id = $1`（**参数化订阅可用**），另一连接 UPDATE：

| 指标 | 实测 |
|---|---|
| commit → `kyber.next` 返回 | min 0.1ms / median 0.1ms / max 0.3ms（n=5，preload 模式） |
| 无 preload 降级模式 | min 0.1ms / median 0.7ms / max 1.2ms（n=3） |

对照：V24 dp6 传统的 keyset scanner 轮询间隔通常 50–500ms。**推送比轮询快 2–3 个数量级**，且空转零负载（无关写入不唤醒）。

### 1.3 重启失效（T4）

| 事实 | 实测 |
|---|---|
| `pg_ctl stop -m fast` + 重启后 | `kyber.server()` 报 `worker=0, epoch=0`——worker 状态全在内存，不恢复 |
| 旧 epoch 调 `kyber.next` | **不报错**，返回 sentinel 数据行 `{"epoch":0}` |
| 重启期间的写入 | 重订阅后**完整出现在新初始结果里**（`["1","a"],["2","b"]` 全量） |
| 重订阅 | epoch 前进（`...758708805` → `...759014831`），live 编辑恢复 |

**关键设计含义：失效信号是带内数据行，不是错误。** 任何 body 缺 `rows`/`edits` 键即必须视为重同步触发。这与 §9.1「通知不推进 cursor」纪律天然兼容：通知从不推进任何权威状态，失效通知因此无害——重订阅 + 权威重读即可。

### 1.4 Lease 60s 过期（T5）

| 事实 | 实测 |
|---|---|
| 75s 无进展（期间有 3 行待投递写入）后调 `next` | 返回 sentinel：`{"expired":true,"epoch":...,"told":16}` |
| 重订阅 | **lease 改变**（1→16）、epoch 不变（同一 worker 世代）；初始结果包含过期期间全部写入 |
| 对照组：每 20s 用 `next(after)` ack 进展 | lease 存活（不变） |

**设计含义：`wait` 实现必须在 `<60s` 周期内有进展 ack，或把 lease 过期当正常重同步事件处理。** 对长时间 wait（terminal 等待可能远超 60s），即使无事件也必须周期性空调 `next` 保活，或接受重订阅成本（一次全量初始结果）。

### 1.5 竞态组合（T8，`kyber.position()` + `until_lsn`）

| 事实 | 实测 |
|---|---|
| 权威检查后、订阅前插入的 gap 写入 | 出现在订阅初始结果中，**无丢失窗口** |
| `kyber.next(..., until_lsn => position)` | 返回证明行 `{"processed":"0/17CE8F0","told":1}`——worker 已处理该 LSN 前全部 commit 的证明 |

**这是 race-free 打开模式的存在性证明**：`权威读 + 记 position → 订阅 → until_lsn 证明` 组合后，position 之前的事实不丢、之后的事实以编辑流到达。§9.1 的「检查→订阅→权威重读」可以无竞态实现。

### 1.6 Teardown（T7）

| 事实 | 实测 |
|---|---|
| `DROP DATABASE ... WITH (FORCE)`，worker 活跃 + 一个客户端正阻塞在 `kyber.next` 内 | **0.16s 成功**；被阻塞客户端收到连接错误（force drop 预期行为） |
| idle worker（订阅在、无读者）后 DROP | 0.05s 成功 |
| `pg_replication_slots` 残留 | **零残留**（kyber 用 idle 超时退出 worker 并丢弃 slot） |
| pgembed cleanup（stop 模式）+ 进程检查 | 无残留 postmaster |

disposable scratch 的 `DROP DATABASE`/销毁纪律不受 kyber 阻碍——这消除了采用前最大的运维疑虑（逻辑复制 slot 通常会阻止 DROP DATABASE）。

### 1.7 无 preload 降级（T6）

基本 live query 在无 preload 时**功能完整**（订阅/编辑流/重订阅均可用），延迟仍亚毫秒。差异在后台能力：worker 空闲退出实测 5.05s（文档值 5s；preload 时 60s），loss-window/expiry/coalesced-write worker 不可用。**验收时若采用，必须显式声明跑哪种配置**——行为差异是真实的但不是阻断性的。

## 2. 对 V29 的设计含义

### 2.1 直接可进 G4 设计输入的候选机制

1. **`wait` 动词的通知层**：`检查(权威读+position) → kyber.subscribe → kyber.next 阻塞 → 醒来一律权威重读`。通知永不推进 cursor（§9.1 原文纪律），kyber 的 epoch/lease 失效只是触发重订阅+重读，不造成错误结论。
2. **driver 唤醒**：`v29_cordis.events` tail 订阅替代 scanner 的 sleep-poll 循环。写路径不变（仍走唯一写口），scanner 仍保留为**权威重读手段**——kyber 只决定「何时醒」，不决定「读到什么」。
3. **`v29_obs` projection**：本就是可重建非权威层，用 live query 维护名正言顺。

### 2.2 必须写进设计的约束

1. **sentinel 识别**：`{"epoch":0}`、`{"expired":true,...}`、proof 行 `{"processed":...,"told":N}` 与初始结果/编辑流共用同一 `kyber.next` 行流。消费方必须按 body 形状分派，缺失预期键即重同步。**不允许把任何 body 当数据盲信。**
2. **lease 保活或重同步预算**：超过 60s 的 wait 必须周期 ack（即使无事件）或接受重订阅全量成本。对 events tail 这类大结果集，重订阅成本随表增长——设计上应偏向保活。
3. **wal_level=logical 是 cluster-wide 前提**：PG 18 需 postmaster 启动前设置。scratch 集群每次新建无碍，但 profile 必须显式声明；生产含义（逻辑解码暴露面、slot 管理）需独立评估。
4. **每库单 worker 单 logical slot**：worker 崩溃/重启即全库订阅失效——这正是它的设计，也意味着「订阅存在」永不能作为任何正确性前提。
5. **参数化订阅可用**（`$1` + params text[]），但参数值进 read-set/计划键，身份爆炸场景（每 run 一行订阅）需要实测规模上限——本次未测，列为 G4 开放问题。

### 2.3 明确不变的边界

- kyber 是**纯读侧**机制。所有写仍经 Cordis 唯一写口；它不产生、不转发、不证明任何写。
- 不进事务、不做外部 IO——§10.2 事务规则不受影响。
- 它不构成第二权威：worker 状态全内存、重启即无，比 `v29_obs` 更易失。**「通知存在/不存在」都不是证据。**
- pg19 不需要：以上全部在 PG 18.4 main 树实测。pg19 对 kyber 的唯一实质差异是 wal_level 可自动提升，不构成换底座理由。

### 2.4 风险与成熟度警示

- kyber **0.1.1**，PGXN 状态 testing；pgembed Makefile pin 未发布 main commit（注释：release 缺 worker 修复）。供应链上它是单作者项目（reylosql）的 mirror。
- 本次 spike 是单机 happy-path + 文档边界验证，**未测**：高并发订阅规模、大结果集内存、worker 崩溃注入、逻辑解码在重写入下的滞后、与 RLS 的交互（文档宣称 per-role 重跑）。
- 该机制若进 G4，需要自己的 conformance 向量与负例（伪造 sentinel、乱序 seq、epoch 混淆、lease 过期竞态），不能引用本 spike 作为 gate 证据。

## 3. 建议处置

| 时间 | 动作 |
|---|---|
| G4 设计阶段 | 把「kyber 通知层 + scanner 权威重读」作为 `wait`/driver wakeup 的候选架构写入设计输入；保留纯轮询作为 fallback 基线 |
| G4 spike 队列 | 规模测试：每 run 一行订阅 × 数百并发 run 的 worker 行为；保活节奏开销 |
| 任何时候 | kyber 不进写路径、不进 authority 论证、不进 G2/G3 |
| post-G4 | 若验证充分，`v29_obs` 可用 live query 重建；否则它只是一个优化层，可移除 |

## 4. 证据位置

spike 脚本留存于 `~/.cache/kyber-spike/`（`smoke.py`、`t2_events_tail.py`–`t8_race.py`、`t5.log`），scratch 数据目录已销毁，无残留进程。运行方式：`PYTHONPATH=/Users/wxl/Projects/pgembed/src /Users/wxl/Projects/pgembed/.venv/bin/python <script> <fresh-datadir>`。本文所有 FACT 行为实跑输出原文摘录，未改写。
