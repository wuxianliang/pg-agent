# T4 — Cordis Harness 写边界与 Migration 面（只读审查）

- Baseline：`d8348ead009755a6846e793f8f506ab2717720f9`。
- Scope：共享计划 T4，任务定义见 `v29/.scratch/harness-research/plan.md:35-38`。
- Status：read-only evidence/review；不是实施计划、不是路径批准、不是 GO/NO-GO 裁决。
- Detailed evidence：`v29/.scratch/harness-research/t4/evidence.md`。
- Side effects：未运行数据库、网络、provider、build 或 gate；未修改生产文件；未 commit/push。

## 0. 结论摘要

### 已核实事实

1. 当前 catalog **max=16**；最后一项是 `0016_g5_g3_g4_association_reads`，不是 17：`v29/migrations.py:182-186`。
2. 当前 **next-free=17**，且当前 **unknown probe=17**；registry 测试同时断言“17 未注册”和“max+1=17”：`v29/tests/test_g5_registry.py:75-76`。两个数字相同只是当前状态，语义不能合并。
3. 如果未来真正注册 17，继续把 17 称为 unknown 会被现有 catalog 扫描判为冲突；该扫描对 registered version 的 unknown token  fail-closed：`v29/tests/test_g3_registry_catalog.py:34-40,95-110`。因此同一变更必须把硬编码 probe 移到 **18**，并验证动态 max+1 probe 也成为 18。
4. 现有 G5 profile 精确包含 1–5、7–16（无 6）：`v29/tests/test_g5_registry.py:80-88`。独立带 migration 的 harness gate 不应静默扩大 g1..g5；需要自己的 required/allowed profile 与 accept 接线。
5. G5/G6/G7 的 §13.4 写域已经分别预留；新 gate 不能默认取得这些路径。尤其是 G7 虽需要修改 G5 native，但当前 G7 Modify 行只有 README，写边界仍待显式修正：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1015,1115`、`docs/reviews/v29-g6-preflight-summary.md:82-84`。

### 推断（均未批准）

- 对一个“独立、带 additive SQL 的 Cordis harness contract gate”，最小合理形态是：复用现有 Cordis/tests/reviews 目录，新增一个 Python 合同/适配模块、一个 additive SQL step、一个行为 gate、独立 matrix、独立 ledger；若 SQL 含函数，再新增专属 guard manifest。
- 若最终实现不需要任何 SQL 对象或 ACL 变化，则不应为了形式占用 migration 17 或虚构 accept profile；应把 migration/profile 记为不适用。本文的 17→probe 18 清单只适用于“确实注册 17”的条件分支。
- version 17 需要在实施时串行分配。当前未跟踪 G8-S 草案也建议使用 17，但它尚未实施：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:4,508-516`。

## 1. Migration-version 与 unknown-probe 的严格区分

| 概念 | 当前值 | 当前含义 | 精确证据 |
|---|---:|---|---|
| max registered | 16 | catalog 中最大的真实 step | `v29/migrations.py:184-186` |
| next-free | 17 | max+1 推得的候选号码；没有被 T4 预留 | `v29/tests/test_g5_registry.py:72-76` |
| unknown probe | 17 | 故意插入 ledger、期望 `unknown_higher_version` 的未注册行 | `v29/migrations.py:6802-6812` |
| version 6 | 6 | deferred/reserved hole，不是可用替代号码 | `v29/migrations.py:173`、`v29/tests/test_g5_executor_registry.py:379-387` |

**条件式不变量：** 注册 17 后，17 必须从“未注册 probe”集合移除；新的 unknown probe 应是 `max(catalog)+1=18`。动态 fixture 已按 max+1 构造：`v29/tests/fv2_final_migration_revalidation_harness.py:181-187`；硬编码 live/static probes 则必须逐一迁移。

不得反过来把 unknown 17 当作“17 已被占用”的证据，也不得把 next-free 17 当作“migration 17 已批准”的证据。

## 2. 若注册 harness version 17，最小协调面

### 2.1 Catalog 与 registrar

1. 在 `v29/migrations.py` 增加且只增加一个真实 catalog entry；entry 必须声明 name/domain/schema/depends_on/sparse/deferred/g1_required，字段定义见 `v29/migrations.py:83-92`。
2. 若 domain 选 `cordis`，在 `v29/cordis/migrations.py` 注册对应 SQL；该文件目前以不可变 `MigrationStep` 声明 Cordis steps：`v29/cordis/migrations.py:21-55`。若最终选其他 domain，则只使用对应该 domain 的 registrar；跨 registrar 重复 version 会拒绝：`v29/migrations.py:941-945`。
3. catalog 与 registrar 的 `depends_on` 必须完全一致：`v29/migrations.py:1934-1944`。profile 必须包含全部依赖，否则加载会因 missing dependencies 拒绝：`v29/migrations.py:959-964`。确切依赖闭包目前**未验证**，不能照搬其他 gate。
4. version 6 继续保持 deferred，旧 profile 集合不变；当前测试对此有显式约束：`v29/tests/test_g5_registry.py:77-101`。

### 2.2 新 profile 与 accept

对独立带 migration 的 gate，建议新增占位称为 `<harness-profile>` 的精确集合，而不是改写 `G5_REQUIRED_VERSIONS`。需要接线的现有位置如下：

| 修改面 | 当前证据 | 条件式要求 |
|---|---|---|
| required/allowed constants | `v29/migrations.py:209-234` | 新常量与新 map entry；g1..g5 保持原集合 |
| profile registration | `v29/migrations.py:813-881` | 新 profile 白名单、required 检查、reserved-hole 检查与“缺 17 拒绝”负例 |
| accept 实现/分派 | `v29/migrations.py:7868-7920` | 若公开独立 accept，则 fresh apply、replay、cleanup 使用新常量 |
| CLI | `v29/migrations.py:8103-8114` | 仅在决定公开该 profile 时增加入口与 usage |
| current-profile 回归 | `v29/tests/test_contracts.py:1641-1650` | current 若发现 17，更新其精确集合预期，不只改 probe 文案 |

**实现警戒：** `_check_profile_registration("g5")` 的局部字面集合目前只到 15（`v29/migrations.py:862-869`），而完整 `G5_REQUIRED_VERSIONS` 到 16（`v29/migrations.py:213`）。本任务未运行测试判定其影响；新 profile 不应复制这个字面集合充当完整真值，并应添加缺新版本的专门负例。

### 2.3 Guard / manifest

若 step 17 含 function、DO、CALL、EXECUTE 或其他受 guard 的 payload，必须有自己的 validator dispatch 与 exact-digest/function-inventory manifest：

- 需要 guard 的 SQL 判定：`v29/migrations.py:2074-2089`。
- 未特判的新版本会落入 G2 guard fallback：`v29/migrations.py:2121-2129`。
- G2 guard 又要求 manifest version 与 step version 相等：`v29/migrations.py:6344-6358`。

因此“只加 SQL + registrar”不足以让 function-bearing 17 通过。不得放宽 `_validate_g2_guarded_step`，也不得拿 G2/G5 manifest 冒充新 step manifest。若最终只有窄 GRANT/DDL，是否需要无条件专属 guard 仍是合同决策；step 16 的 grant-only 形状可见 `v29/wasm/pgagent_wasm/sql/schema_v3_association_reads.sql:1-13`，但不能把该特例自动外推。

### 2.4 Unknown probe 同步清单

| 文件 | 当前硬编码位置 | 注册 17 后的必要结果 |
|---|---|---|
| `v29/migrations.py` | `:6802-6812` | live `0018_unknown` → `unknown_higher_version` |
| `v29/tests/test_contracts.py` | `:1507-1517`、`:1565-1574` | fake registrar/ledger probes 改为 18；保留 max+1 动态断言 |
| `v29/tests/test_g5_registry.py` | `:72-76` | 17 改为真实注册断言；18 成为未注册/max+1 probe |
| `v29/tests/test_g5_executor_registry.py` | `:156-160`、`:388-399` | static/live probe 与 `facts` 键同步移到 18；17 获得真实 step 断言 |
| `v29/tests/fv2_final_migration_revalidation_harness.py` | `:181-187` | 代码已动态计算，预期无需数字编辑；实测应生成 18 |
| `v29/tests/test_g3_registry_catalog.py` | `:18-20,34-40,95-127` | 预期无需改号；用于抓住任何残留 unknown 17 |

只修改 unknown 语义词，不做全局数字替换。G5 上一次 probe 迁移也明确禁止顺手修改无关数值断言：`docs/plans/v29-g5-executor-2026-12-26.md:430`。

## 3. G5/G6/G7 已占或预留写域

| 阶段 | Create / 预留面 | Modify 面 | 对 harness gate 的含义 |
|---|---|---|---|
| G5 | crate、SQL、native runtime/resolver/trust/executor/budget/firewall/receipt、executor tests、G5 matrix/ledger：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1113` | 中央 migrations、wasm registrar、contracts/G5 tests、README：同 `:1113` | 不因复用 executor 就默认可改 native/SQL/G5 历史证据 |
| G6 | `v29/wasm/languages/{c17,rust,js}`、formal vectors、`test_multilang.py`、G6 matrix/ledger：同 `:1114` | README：同 `:1114` | preflight scratch 不是正式语言/vector 写域，也不是新 gate 证据 |
| G7 | `host_import.py/capability.py/query_log.py`、host WIT、host/reentry tests、G7 matrix/ledger：同 `:1115` | 当前只有 README：同 `:1115` | host/reentry 需求不能暗中获得 G5 native/linker/firewall 修改权 |

补充事实：

- G6 preflight 明确不是实施计划，且正式 G6 当前未 ready：`docs/plans/v29-g6-preflight-subagent-tasks-2026-12-26.md:3-7`、`docs/reviews/v29-g6-preflight-summary.md:68-83`。
- G7 的 host world 在 core 通过后才开放，core artifact 不得静默获得 host import：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:370-385`。
- §13.4 要求路径调整逐路径进入 G0 freeze 裁决，后续阶段不得自行扩张：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1118`。本报告只列候选路径，不完成该裁决。
- G5 的 post-closeout step 16 SQL 与 integration test 已存在（`v29/migrations.py:184`、`v29/tests/test_g5_g3_g4_integration.py:1-18`），但没有被 §13.4 G5 行列出（同 `:1113`）。这是一项文档覆盖差，不应被解释为新 gate 可绕过写边界。

## 4. 新 gate 的最小新增文件/目录（候选，不是批准清单）

### 4.1 主分支：确实需要 additive Cordis SQL

| 候选新文件 | 作用 | 是否最小必需 |
|---|---|---|
| `v29/cordis/harness.py` | Cordis-owned harness contract/adapter；不写第二权威 | 是，若 Python 合同不能复用既有模块 |
| `v29/cordis/schema_v4_harness.sql` | additive migration 17 的唯一 SQL 输入候选 | 是，仅在此主分支 |
| `v29/tests/test_cordis_harness.py` | 行为、权限、migration/profile/unknown 的独立 gate | 是 |
| `docs/reviews/v29-cordis-harness-conformance-matrix.md` | 新 gate 自己的 hard/coarse/observed 与复验矩阵 | 是 |
| `docs/reviews/v29-cordis-harness-deviation-ledger.md` | 新 gate 自己的偏差、版本/probe 迁移与历史分界 | 是 |
| `v29/cordis/harness_ddl_manifest.json` | exact SQL digest/function inventory/ACL guard | 仅 function/guarded SQL 必需 |

**目录结论：** 上述最小集合全部复用现有目录，不要求新建 `v29/wasm/languages/**`、`v29/wasm/vectors/**`、G7 host 文件或新的顶层 package。`v29/cordis/migrations.py` 的现有 registrar 形态支持在包内增加 SQL 声明：`v29/cordis/migrations.py:21-55`。

这些文件名是研究用候选，不是 §13.4 已批准 Create 路径。若合同需要独立冻结文档，可在实施前提出 `docs/designs/v29-cordis-harness-contract-v1.md`，但它同样须先进入路径裁决，不能由本报告创建为生产合同。

### 4.2 纯 Python / 无 schema 分支

若最终证明不需要 SQL/ACL 变化，则删去上表 SQL、migration 17、专属 profile 与 manifest，不占用版本号；保留最小 Python/行为测试和独立 matrix/ledger。唯一 migration orchestrator/ledger 的合同见 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:944-951`，没有理由为无 SQL 的 gate 伪造 marker。

### 4.3 必须新开 profile / 矩阵 / 台账的边界

- **带独立 migration accept 的 gate：** 必须新开精确 required/allowed profile；是否公开 CLI 可另行决定，但不能污染 g5 的历史集合。矩阵与台账必须新开。
- **无 migration 的纯合同 gate：** matrix 与台账仍应新开；migration profile 标为不适用，而不是虚构。
- **历史保护：** admission 的 14/probe 15、WP6 的 15/probe 16、当前 addendum 的 16/probe 17 是三层不同历史/当前事实：`docs/reviews/v29-g5-conformance-matrix.md:5-9,19-24,105-120`。新 gate 不得把这些旧行改写成自己的证据。
- **每阶段收尾依据：** 主设计要求相关 gate 实跑并更新 README/matrix/ledger：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1018`。本报告没有实跑，不宣称这些收尾条件已满足。

## 5. 需要显式修改而非新增的路径（未来实施候选）

1. `docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §13.4 及适用 G0 freeze：先建立新 gate 的 Create/Modify 行；依据 `docs/designs/v29-multilang-cordis-agent-2026-12-09.md:1106-1118`。
2. `v29/migrations.py`：catalog、profile、accept、probe、必要的 guard dispatch；唯一 orchestrator 依据同文 `:944-947`。
3. 选定 domain 的唯一 registrar：Cordis 主分支为 `v29/cordis/migrations.py`；不得双注册。
4. `v29/tests/test_contracts.py`、`v29/tests/test_g5_registry.py`、`v29/tests/test_g5_executor_registry.py`：只针对 current/profile/catalog/probe 的精确预期，保留历史语义。
5. `v29/README.md`：新增本 gate 的命令、非目标和历史分界；当前 README 已清楚区分 admission 历史与 executor 当前状态：`v29/README.md:741-749,766-785`。
6. G5 native、G6 language/vector、G7 host 文件均不在上述最小 Modify 集。任何实际需要都必须先显式扩写边界，不能从“harness”名称推导权限。

## 6. 并行 version-17 风险与停止条件

G8-S 草案建议 `0017_cordis_durable_run_streams`、`g8s = g5 ∪ {17}`、unknown 18：`docs/plans/v29-g8-durable-run-streams-deep-plan-2026-12-26.md:508-533`，并要求新 guarded manifest：同文 `:535-543`。这与本文的条件式技术清单相似，但不代表两个 gate 可共用同一 migration。

**推断性停止条件：** 实施前若另一 workstream 已注册 17，或 catalog/max/probe 与本文不同，应停止套用 17/18 清单，重新读取当时 catalog 并串行分配版本。不得为了保留预写文件名而双注册、覆盖别人的 step、改未知 probe 回已注册号码，或编辑已发布 SQL。

## 7. 未验证与不得声称

- 新 gate 正式名称/编号、是否必须新增、与 G6/G7/G8-S 的先后顺序：未裁决。
- SQL 是否需要、domain/step/depends_on、profile 名、manifest、owner/role/ACL、native/host 写域：未裁决。
- G8-S 是否先占 17：未裁决；当前 17 仍未注册。
- 本文所有候选路径的批准状态：均未批准；只是满足 T4 的最小写面推演。
- 新 profile、migration、probe 18、guard、matrix 或 ledger 的运行结果：未运行、未验证、不得写 PASS。
- G6/G7 完成状态：未由本任务改变；现有汇总仍称 G6 未 ready、G7 未开始：`docs/reviews/v29-g6-preflight-summary.md:68-84`。

Protected paths touched：**none**。本任务只新增共享计划指定的 `t4/evidence.md` 与本 review；无测试、无数据库/网络副作用、无 commit/push。
