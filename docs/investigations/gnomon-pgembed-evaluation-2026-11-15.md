# gnomon 是否应加入 pgembed，以及在 pg-agent 中的定位

日期：2026-11-15
调查对象：[bitsinfra/gnomon](https://github.com/bitsinfra/gnomon)（v1.0.1 / main 1.0.2）、本地 `../pgembed`（0.3.0rc2，PG 18.4）、本仓 v24 设计。

---

## 0. 结论

1. **pgembed：现在不应加入基础包（base bundle）。** 技术上是可行的，但发布成熟度、版本纪律、运行面负担和「没有真实消费者」三项都不满足 pgembed 的 curated / pinned / attested 纪律。可以等 v1.0.2 正式 tag 并有真实 gate 后，作为**可选扩展**或独立 wheel 加入；不要进 base profile，也不要默认 `CREATE EXTENSION`。
2. **pg-agent：gnomon 不是基础性组件。** pg-agent 的基础是 `v24.advance` 的 effect 代数、claim/lease/fence、journal 重放和崩溃恢复；gnomon 不拥有其中任何一条不变量。它最多是未来「业务数据面」的基础，而不是当前 agent runtime 的基础。
3. **「装不上」不是理由。** 本次在 pgembed 的 PG 18.4 上实测：`CREATE EXTENSION` 与 plain-SQL 两种安装都成功；track / branch / diff / merge / undo 全通过；C 模块也能用 pgembed 的 `pg_config` 编译。真正的问题在架构边界与发布纪律，不在编译兼容性。
4. **如果要做，先做 pg-agent 侧 spike，不要先改 pgembed。** 用 plain-SQL 装进一次性库即可验证数据面想法；spike 通过、且产品上确实需要「agent 改业务数据」后，再讨论 pgembed 打包。

---

## 1. gnomon 是什么（事实）

- **定位**：PostgreSQL 内的数据版本控制——`track`、branch、字段级 diff、三方 merge、undo、时间旅行、读集重放、review；面向 agent，提供 SQL core、可选 C module、CLI/MCP、TS/Python 等 SDK。
- **版本与许可**：v1.0.1 发布于 2026-11-13；`main` 的 `gnomon.control` 已写 `default_version = '1.0.2'`，README 与安装文档也指向 v1.0.2，但截至 2026-11-15 远端只有 `v1.0.1` tag/release（`git ls-remote --tags` 已核）。LICENSE 为 PostgreSQL License；GitHub API 的 `license` 字段是 `NOASSERTION`，属于识别问题，不是许可冲突。
- **仓库信号**（2026-11-15 抓取）：仓库创建于 2026-11-13，35 stars、1 contributor、0 forks、0 open issues；发布资产却已覆盖 Docker、CLI、多语言 SDK、GitHub Action、dbt。看得出是有准备的发布，但**没有外部使用历史**。
- **运行要求**：
  - PostgreSQL 15–18；`CREATE EXTENSION gnomon` 需要 superuser。
  - 首次在 cluster 创建 7 个角色：`gnomon_reader`、`gnomon_reader_s`、`gnomon_writer`、`gnomon_merger`、`gnomon_admin`、`gnomon_runner`、`gnomon_search`。
  - 每个数据库创建 2 个 event triggers（用于跟踪表 DDL 后重建 routing view / trigger）。
  - 时间相关功能需要约 1 秒一次的 heartbeat：C module 的 background worker、`pg_cron` 或 `gnomon daemon` 三选一；没有 heartbeat 时 history/branch 仍可用，但「as of 15:00」会漂移。
  - 可选 C module 需要 `shared_preload_libraries = 'gnomon_c'`，并提供 `SET gnomon.branch` 透明路由、分支上的真实行锁、`INSERT ... ON CONFLICT`、`TRUNCATE`、read-set、point read 等；不 preload 时 SQL core 仍工作。
- **SQL core 的路由方式**：`gnomon.use('branch')` 把 `gnomon_r_<schema>` 放进 `search_path`。这是理解它与 pg-agent 现有 SQL 纪律冲突的关键：**SQL-only 模式的透明性依赖 search_path**；要避免这一点就得用 C module 的 session GUC 路由，而 C module 需要 preload。

---

## 2. 本次实测（pgembed 0.3.0rc2 / PostgreSQL 18.4 / macOS arm64）

环境：本地 `../pgembed` 的 `POSTGRES_BIN_PATH`，一次性 PGDATA，`pgembed.get_server()` 启动；未改 pgembed 源码、未改仓库、未提交。gnomon 使用 release 资产与 v1.0.1 源码。

| 探针 | 结果 |
|---|---|
| plain-SQL 安装（`gnomon-plain--1.0.1.sql`） | exit 0；文件 SHA-256 `7347d9158d7393e5903648c1bf7a12c66467313ce158c154dbe78ecc4df85670`，与 release 元数据一致 |
| 安装耗时 | 0.86 s / 1.29 s（两个数据库，同一 cluster） |
| 安装后 catalog | 265 个 `gnomon.*` 函数；7 个 `gnomon*` 角色；2 个 `gnomon*` event triggers |
| 同 cluster 第二个库再装 | exit 0；角色不重复创建，安装脚本幂等 |
| `CREATE EXTENSION gnomon`（临时 `extension_control_path`，模拟 pgembed 的 `share/postgresql/extension`） | exit 0；`extversion = 1.0.1`；第二个库同样成功 |
| `pg_dump --schema-only` | exit 0；dump 中含 `CREATE EXTENSION ... gnomon`，扩展成员关系正常 |
| 功能场景 | `orders(id,status,amount)` → `track` → insert → `create_branch('agent/refunds')` → `use` → `update id=1` → `diff` 返回字段级 `public.orders \| {"id": 1} \| update \| status \| "open" \| "refunded"` → `merge` 后 main 看到 refunded → `undo_merge(1)` 返回 `{"reverted": 1, ...}`，main 回到 open；全程 exit 0 |
| C module 编译 | `make -C src/c PG_CONFIG=<pgembed>/bin/pg_config` exit 0；`gnomon_c.dylib` 145,632 bytes |

**未覆盖**（因此不能据此宣称生产可用）：C module 的 preload / background worker / `gnomon_c` 扩展；heartbeat、时间旅行、retention、archive；DDL on tracked table、upgrade 1.0.0→1.0.1、完整 dump/restore、并发与崩溃；Linux wheel；v1.0.2。

**结论**：gnomon 在 pgembed 的 PG 18.4 上**技术兼容性良好**；它不是一个「编译不过/版本不匹配」的候选。

---

## 3. pgembed 视角：为什么不进 base bundle

pgembed 的既有纪律（见 `README.md` 与 `pgbuild/Makefile`）：

- curated set，全部由 `pgbuild/Makefile` 针对 PG 18 构建，随 wheel 发布；
- 源必须 pin 到不可变 release/commit，并有 SHA-256 校验；
- 可用性由 `pginstall/bundle-metadata.json` 证明，残留 `.so` 不算；
- base profile 会 preload `vchord` / `pg_stat_statements` 并创建一组 base 扩展；
- 已明确写过「bundled extension must name an immutable upstream release」（ProvSQL 注释）。

加入 gnomon 的固定成本并不高：`Makefile` 的版本变量/target、`EXTENSIONS`、bundle config stamp、`generate_bundle_metadata.py` 的 `--source-lock`、README 扩展表、`THIRD_PARTY_NOTICES.md`、bundle metadata 测试、wheel/CI 矩阵。SQL-only 扩展尤其便宜。真正的问题是**非技术成本**：

1. **发布成熟度**：仓库 2 天前创建，只有 1 位 contributor、0 个 open issue/PR、0 fork；v1.0.2 还在 main 上、没有 tag/release，而上游文档已经按 v1.0.2 写。base bundle 意味着对所有 pgembed 用户做出支持承诺，这个证据量不够。需要公平地看：pgembed 自己也是 `0.3.0rc2`，且已收录 stannum 这类「development software」；所以「新」不是绝对否决项，真正的要求是 **有不可变 release、有消费者、有 gate**。
2. **版本纪律冲突**：现在 pin v1.0.1，会立刻落后于上游文档（v1.0.2）；pin 1.0.2 的 commit，又不是 release。两者都不符合 pgembed 的「不可变 release」惯例。等 v1.0.2 tag 是成本最低的修复；如果只是等几天，这个理由会自然消失，所以它不应被单独当作长期否决项。
3. **运行面**：`CREATE EXTENSION` 会在 cluster 里留下 7 个角色、每库 2 个 event triggers；C module 还需要 preload 和一个 background worker。base bundle 不应该默认给所有用户加这些。可以「随包提供、不默认创建」，但这需要额外的产品决策与测试。
4. **没有消费者**：本仓没有任何 gate 使用 gnomon；stannum 是本地 fork，且 v13 有实际消费。为一个未立项的能力先扩 base bundle，是把维护成本前置。
5. **`get_server()` 不 preload**：本仓 `server.py` 与 `v24/ui/real.py` 都直接 `pgembed.get_server(...)`，没有 `shared_preload_libraries`；即使把 `gnomon_c` 打进包，C module 的透明路由/worker 也不会生效。要发挥 gnomon 的核心价值，pg-agent 侧还得改连接/启动配置。

**建议**：base bundle 不动；如果要做，优先「可选 wheel / extra」或「随包提供但不进 base profile」，并等 v1.0.2 正式发布 + 至少一个真实 gate。

---

## 4. pg-agent 视角：为什么不是基础性

先定义「基础性」：**拥有核心不变量、被核心循环依赖、移除就会破坏核心行为、其他组件以它为前提。** 按这个标准逐条对照：

- **核心提交协议不是 gnomon**：v24 的裁决是「所有可改变语义状态或外部世界的动作，必须由 `advance(effect_id, outcome)` 唯一接纳并提交」（`docs/designs/v24-pg-agent-2026-10-22.md:5`，`§2` 唯一核心 advance）。gnomon 不提供 effect 身份、claim/lease/fence、unknown 结算、N1–N5 中的任何一条。
- **host 的 SQL 面是封闭的**：`v24/host/db.py` 明确「Exactly two connections are used」，并且只有 11 个允许的 SQL 函数（`_ALLOWED_SQL_FUNCTIONS`，`v24/host/db.py:52`）；每次方法提交/回滚，外部 IO 前两个连接必须 IDLE。gnomon 的 `use`/`merge`/`diff` 不在这个面里；要加就是新增数据面，而不是替换核心。
- **「分支」在本仓已有另一层实现**：v11 的会话树把分支定义为 leaf 游标的 O(1) 追加、零行复制（`docs/designs/v11-dev.md:136`，并明写「分支不便宜，只有重放便宜」`:98`）。这是**对话/事件历史**的分支，不是业务表数据的分支。gnomon 与它正交，不能互相替代。
- **「回滚」也不是数据 undo**：v24 的 rollback 是 UI/会话版本的回滚（停 admission、quiesce driver、恢复 `.v1.bak`；`v24/ui/README.md:13`），不是把业务表恢复到某个时刻。
- **首版非目标**：单 PostgreSQL、单可信 host、同库原子事务；没有分布式，首版非目标中也没有「业务数据分支/合并」这一项（`docs/designs/v24-db-native-agent-system-2026-10-22.md:185`）。
- **「禁止第二套系统」**：v24 明确禁止出现第二套状态/资格系统（`docs/designs/v24-db-native-agent-system-2026-10-22.md:140`）。如果把 gnomon 的 branch/run/merge 当成 run 状态的基础，就会与 `advance` 争夺权威。

因此：**gnomon 不是 pg-agent 的基础性组件；移除它不会破坏 `advance`、恢复或会话控制。** 它是「数据面」候选：如果未来 pg-agent 要让 agent 安全地修改共享业务数据，gnomon 的 per-run branch、diff review、三方 merge、undo、read replay 会非常贴合，但那时它是**新数据面的基础**，不是当前 runtime 的基础。

### 4.1 若未来采用，必须正面解决的耦合

- **search_path vs 严格 schema 限定**：SQL core 的 `use()` 改 `search_path`；pg-agent 的函数大量 `SET search_path` 且要求 schema 限定。必须选 C module 的 `SET gnomon.branch` 路由，或把数据面限制在独立 schema/session。
- **session 作用域 vs 短连接**：`gnomon.use` 是 session 级；pg-agent 的连接是短事务、两连接模型。每个数据面连接都要在开始时绑定 branch，且不能与控制面连接混用。
- **第二套状态权威**：branch 生命周期、merge 记录、review/approval 若与 `runs`/`effects` 各存一份，必须明确谁是权威；不能出现「advance 已提交、branch 未合并」的不可判定状态。
- **role 模型**：7 个 cluster 角色与 v24 的 `v24_service`/`v24_admin` 等并存；需要 ACL/gate 证明不越权。
- **event triggers 与 DDL**：gnomon 的 event triggers 会介入 tracked table 的 DDL；pg-agent 的 DDL gate / 冻结 SQL / 迁移流程需要逐一验证。
- **heartbeat 归属**：C worker、pg_cron、CLI daemon 三选一。pg-agent 目前是请求驱动、没有常驻 cron；引入 heartbeat 等于新增一个时间权威。
- **读集重放 vs journal 重放**：gnomon 记录数据读的 coordinate；pg-agent 已有 model/tool message 的 journal replay。两者可以互补，但必须写清楚 replay 的权威边界，避免「同一事实两套 replay」。
- **事务边界**：数据面写与控制面 `advance` 不能混在一个事务里；否则崩溃恢复的「外部 IO 在事务外」「unknown 不重放」等不变量会被数据面事务拉进来。
- **track 的写放大**：`track` 会给表加版本触发器、版本存储和 routing view；控制表（`events`、`effects` 等）是热路径，且已有 append-only + journal replay 作为权威。track 它们等于引入第二份历史与额外写放大，必须明确禁止。

---

## 5. 建议

| 选项 | 现在做？ | 条件 / 说明 |
|---|---|---|
| gnomon 进 pgembed **base bundle** | **否** | 等 v1.0.2 正式 tag、稳定窗口、真实消费者；且默认不 `CREATE EXTENSION` |
| gnomon 作为 pgembed **可选包/extra** | 有条件 | 有 pg-agent 数据面里程碑；决定 SQL-only vs C module；补齐 gate |
| pg-agent **plain-SQL spike** | **可以，建议** | 不改 pgembed；一次性库；只验证数据面语义与耦合 |
| 把 gnomon 当 pg-agent **基础** | **否** | 与 `advance` 单一权威、禁止第二套系统冲突 |
| 现在完全不做 | 也可 | 若产品路线没有「agent 改业务数据」，保持现状最省 |

**推荐路径（若数据面在路线图上）**：

1. 写一份 pg-agent 数据面 spike 计划：独立连接、branch 绑定 run_id、merge/approval 边界、read replay 权威、失败/回滚语义。
2. 用 gnomon v1.0.1 的 plain-SQL 安装进一次性库，跑一个端到端场景（agent 写入 → diff → 人工 review → merge/undo），不碰控制表、不改 `advance` allowlist。
3. spike 通过后，再决定是否让 pgembed 以**可选包**提供，并补 §6 的 gate。
4. 等 gnomon v1.0.2 正式 tag 后重新评估；若上游继续快速演进，保持「可选、可降级、不默认启用」。

---

## 6. 若进入 pgembed，准入 gate 清单

1. `CREATE EXTENSION gnomon` / `DROP EXTENSION` 在一次性库成功；同 cluster 第二库幂等（角色不重复）。
2. `track` / branch / diff / merge / undo 的固定场景；`undo_merge` 只回退目标 merge。
3. DDL：`ALTER TABLE ... ADD COLUMN` / rename / drop 后 event trigger 重建 routing view；`gnomon.sync()` 路径。
4. dump/restore：`pg_dump` 带 extension 成员；restore 后 branch/history 仍可读。
5. upgrade：1.0.0→1.0.1（以及未来的 1.0.1→1.0.2）。
6. 非 superuser：`gnomon_writer` / `gnomon_merger` 能做的与不能做的；`REVOKE` 面。
7. 无 preload（SQL-only）降级：时间旅行/heartbeat 的明确边界；不把它宣称为完整功能。
8. 有 preload（C module）：`shared_preload_libraries='gnomon_c'`、`gnomon.heartbeat_databases` 为空时不产生跨库副作用；worker 只跑列出的库。
9. 与 pg-agent 的隔离：不 track 控制表；数据面连接不执行 `v24.advance`；控制面连接不执行 `gnomon.use`。
10. 打包：bundle-metadata `source-lock`、THIRD_PARTY_NOTICES、README 表、macOS arm64 + Linux wheel、`list_extensions()` 可发现。

---

## 7. 证据与限制

- gnomon 仓库/发布：<https://github.com/bitsinfra/gnomon>、<https://github.com/bitsinfra/gnomon/releases/tag/v1.0.1>、<https://gnomon.bitsinfra.com/docs/installation>、<https://gnomon.bitsinfra.com/docs/concepts>、<https://gnomon.bitsinfra.com/docs/operations>。
- 本仓依据：`docs/designs/v24-pg-agent-2026-10-22.md:5`、`:11`、`:58`；`docs/designs/v24-db-native-agent-system-2026-10-22.md:140`、`:185`；`docs/designs/v11-dev.md:98`、`:136`；`v24/host/db.py:3`、`:52`；`v24/ui/README.md:13`；`server.py:17-19`；`pyproject.toml` 的 `pgembed` editable 源。
- 本次实测为 macOS arm64、单机、一次性 PGDATA；未做 Linux、并发、崩溃、heartbeat、C module preload。实测只证明「兼容/可跑」，不证明「生产可用」。
- 截至 2026-11-15，gnomon 的 v1.0.2 尚未 tag/release；若上游在此后发布，版本判断需要重新核对。
