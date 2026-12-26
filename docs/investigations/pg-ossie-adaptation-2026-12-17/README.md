# 评估：pg_ossie 对 pg-agent 的用途与源码适配方案

| 项 | 值 |
|---|---|
| 日期 | 2026-12-17 |
| 状态 | 调研 + 可运行适配样例；非计划、非 V29 gate、未提交 |
| 上游 | <https://github.com/Snowflake-Labs/pg_ossie>，`e47fe49`（2026-12-10） |
| 规格 | Apache Ossie `0.1.1`（release/0.1.1）与 `0.3.0.dev0`（main） |
| 判定基准 | `docs/designs/v29-multilang-cordis-agent-2026-12-09.md`、`docs/designs/v29-authority-matrix.md`、`docs/investigations/pg-plugin-evaluation-v29-2026-12-12.md` |
| 实测环境 | 仓库 `pgembed` 自带 PostgreSQL 18.4，disposable scratch cluster |
| 结论 | **不把扩展装进 V29**；把 `export_comments` 摘成 V29 自己的只读语义投影，或按本文补丁 fork 成独立库 |

---

## 0. TL;DR

1. `pg_ossie` 是 **351 行纯 SQL** 的文档存储 + `pg_catalog` 投影器，不解析 YAML、不校验、不判新鲜度、不带调度/审计表。它离 V29 的"执行/权限"主线很远，但正好补 V29 目前缺的一块：**让数据库对 agent 自我描述**。
2. 对 pg-agent 真正有用的只有一件事：`ossie.export_comments()` —— 一个确定性的 `pg_catalog + COMMENT ON → Ossie YAML` 投影器，零网络、零共享库、零 Python。可以当 context pack 的 schema 语义源、MCP 只读资源、以及和 Snowflake/BI 的交换格式。
3. 直接装会有四类硬缺口（均已实测复现）：分区表导出**过不了官方 validator**；`GRANT USAGE` 后权限语义是反的（该读的读不到，不该看的全导）；没有 principal/新鲜度/版本；规格仍停在 `0.1.1`，而 main 已 breaking 到 `0.3.0.dev0`。
4. 两条落地路线：**A（推荐）**把 `export_comments` 内联进 V29 的只读投影，不装扩展；**B** 按 `pg_ossie--0.2.0.sql` fork 成独立库。两者都**不应**进 G1–G8 的固定 PG 树。

---

## 1. 它到底是什么（代码事实）

| 事实 | 依据 |
|---|---|
| 纯 SQL，无共享库；`CREATE EXTENSION` 需 superuser（control 未声明 `trusted`） | `pg_ossie.control`、`sql/pg_ossie--0.1.0.sql` |
| 一张表：`ossie.documents(schema_name PK, document text, spec_version, created_at, updated_at, updated_by)` | `:7-14` |
| 5 个动词：`get / set / delete / list / export_comments`，另有 `validation_info` 和 3 个 YAML 辅助函数 | `:22-348` |
| **不做** YAML 解析、不做 JSON Schema 校验；`p_validated => true` 只是一个"别再警告我"的布尔值 | `:62-85` |
| 不做新鲜度：`updated_at` 是**写入时间**，DDL 改了 schema 它不会变 | `:7-14`、`:78-83` |
| 不做权限投射：`export_comments` 直接读 `pg_catalog`，与调用者的列权限无关 | `:181-348` |
| `version: "0.1.1"` 是 **Ossie 规格版本**，不是扩展版本（扩展是 `0.1.0`） | `:215`、`pg_ossie.control` |

规格侧的关键事实：`0.3.0.dev0` 是 **breaking** 变更——去掉 `semantic_model` 数组、改为根级 `name/datasets`；`expression.dialects` 改名 `nonportable_dialects`，可移植表达式只认根级 `sql`；新增 `datatype`。仓库里 `0.1.1` 是已发布版（有 `release/0.1.1` 分支），main 是 `0.3.0.dev0`。**pg_ossie 只对齐 0.1.1。**

---

## 2. 对 pg-agent 的用途

### 2.1 可以用的

| 用途 | 说明 |
|---|---|
| **Agent 的 schema 语义上下文** | 现在 V29 没有任何"这个库长什么样、字段是什么意思"的投影。让模型在 run 前读一份 2–5 KB 的 Ossie 文档，比现场 `information_schema` 查询省 token，且带业务描述（`COMMENT ON`）。 |
| **MCP 只读资源** | 与 `v29-mcp-adapter-v1-skeleton` 完全同向：`ossie://<schema>` 就是一个天然的 `resources/read` 目标，且不需要新增控制面、角色或写路径。 |
| **外部互操作** | Ossie 是 Apache incubating、Snowflake 主导；同一份文档可被 Snowflake / dbt / BI converter 消费。对个人实验是"以后要接 BI 时不返工"的期权。 |
| **证据绑定** | 适配后 `document_sha256 + catalog_fingerprint` 能把"agent 当时被告知了什么"和"数据库当时是什么形状"钉在一起，符合本仓库的 digest 文化。 |

### 2.2 不要指望的

| 误解 | 事实 |
|---|---|
| "它能限制 agent 能看/能写什么" | 不能。没有 principal、没有 capability、没有 deny；`set()` 谁有 EXECUTE 谁写，`p_updated_by` 可伪造。 |
| "它是第二权威" | 不能让它成为第二权威。V29 的 authority matrix 只认 PG 表 + 固定角色；语义文档只能是 projection，且必须可重建。 |
| "它保证文档没过期" | 不保证。没有 catalog 指纹，DDL 后文档静默过期。 |
| "它帮你校验 YAML" | 不校验。校验在库外；`p_validated` 只是免警告开关。 |

---

## 3. 实测缺口（可复现）

测试 schema 覆盖：分区表 + 分区子表、复合主键/复合外键、独立唯一索引、enum、数组、视图、带空格标识符、schema/表/列注释。

| # | 缺口 | 复现结果 | 后果 | 上游位置 |
|---|---|---|---|---|
| 1 | **分区表被展开成多个 dataset**，子分区继承的外键又生成同名 relationship | 官方 0.1.1 validator：`Validation FAILED with 2 error(s): [Unique] Duplicate relationship name 'orders_customer_id_fkey'` | 导出物直接过不了校验，"export → enrich → validate → set" 闭环断在第一步 | `:227-236`（`relkind IN ('r','v','m','p')` 未排除 `relispartition`）、`:316-344`（FK 无 `conparentid = 0`） |
| 2 | **独立唯一索引不算 unique key** | `CREATE UNIQUE INDEX customers_email_key` 未出现在 `unique_keys` | 真实 schema 大量用唯一索引而非约束，唯一性语义丢失 | `:254-270` 只查 `pg_constraint contype='u'` |
| 3 | **权限投射是反的** | 只授 `USAGE ON SCHEMA ossie`：`get()` 报 `permission denied for table documents`；但 `export_comments()` 把 6 个 dataset（含 2 个分区子表）、全部列导给只有 `SELECT(id,email)` 的角色 | 该读的读不到（错误信息还指向内部表），不该看的全看得到 | `:22-27`（invoker + 无 grant 脚本）、`:181-348`（无 principal 过滤） |
| 4 | **没有新鲜度** | DDL 加列后 `updated_at` 不变，也没有任何 stale 信号 | agent 会拿到过期语义，且无从判断 | `:7-14` |
| 5 | **无 principal、可伪造、可写垃圾** | `ossie.set('shop','this is not yaml at all: [', p_updated_by=>'alice', p_validated=>true)` 成功，`list()` 显示 `alice`；对不存在的 schema 也能写 | 审计不可信；任何有 EXECUTE 的角色可覆盖任意 schema 的文档 | `:62-85` |
| 6 | **规格漂移** | 对 `0.3.0.dev0` schema 校验上游导出物：4 个错误（缺 `name`/`datasets`、多 `semantic_model`、version 不符） | 只要 validator 跟 main，导出物即失效 | `:212-224`、`:291-294` |
| 7 | **默认零授权，naive grant 语义差** | `CREATE EXTENSION` 后除 owner 外无人可调用；`GRANT USAGE` 后函数 EXECUTE 仍对 PUBLIC 开放（函数默认），但表权限缺失 | 运维要么全开要么全关，没有中间档 | 扩展脚本无 `REVOKE`/`GRANT` |
| 8 | **YAML 控制字符** | `yaml_quote` 只处理 `\n \r \t`，`\b \f` 及其余 C0 字符原样输出 | 极端注释会让 YAML 非法 | `:134-146` |

补充：`relkind` 不含 `'f'`（foreign table），若以后用 FDW（仓库已有 Supabase WASM FDW 调研）会漏表。

### 3.1 适配前后对照（同一 fixture）

| 行为 | 上游 0.1.0 | 适配版 0.2.0 |
|---|---|---|
| 分区 schema 导出 | validator `FAILED`（2 个重名 relationship） | `PASSED` |
| 独立唯一索引 | 丢失 | 保留为 `unique_keys` |
| DDL 加列后 | 无任何信号 | `is_stale = t`，指纹变化 |
| `agent_low`（仅 `SELECT(id,email)`）导出 | 6 dataset / 全部列 / 3 条重名 FK | 1 dataset / 2 field / 0 relationship，validator `PASSED` |
| `p_updated_by => 'alice'` | `updated_by = alice` | `updated_by = postgres`（登录身份）, `claimed_by = alice` |
| 写非 YAML 文本 | 接受 | 仍接受（库内不校验），但记录 `sha256` + `validated=false`，可用 `validator_version` 追溯 |
| 非 owner 调用 | `permission denied for table documents` | 未授权即 `permission denied for function ...`；授权后按 API 分离读写 |
| 历史 | 覆盖即丢失 | append-only，`delete()` 也不删 |

---

## 4. 适配补丁（`pg_ossie--0.2.0.sql`）

同目录的 `pg_ossie--0.2.0.sql` 是可直接 `psql -f` 的完整 fork（689 行，19 个函数），按 P0→P2 分：

### P0：不改就不能用

1. **分区折叠**：关系查询统一加 `AND NOT c.relispartition`（可选 `p_include_partitions` 开关）；FK 加 `AND con.conparentid = 0`，并限定 `src/tgt` 都在可见集合内；relationship 名改为 `<from_table>_<conname>`，从结构上消除重名。
2. **唯一索引**：从 `pg_index` 补 `indisunique AND indisvalid AND NOT indisprimary AND indexprs IS NULL AND indpred IS NULL AND NOT EXISTS (con.conindid = indexrelid)`，与约束去重。
3. **principal 过滤**：新增 `p_principal`，用 `has_table_privilege` / `has_column_privilege` 过滤 dataset 和 field；**没有可见关系时 `RAISE insufficient_privilege` 而不是导出空模型**（空模型对下游是"没有东西可看"，语义上是错的）。
4. **新鲜度**：`ossie.catalog_fingerprint(schema)` 对逻辑 catalog（表/列/类型/约束/唯一索引，分区折叠）做 sha256；`set()` 写入时绑定；`ossie.is_stale(schema)` 比对实时指纹。DDL 后立即变 `t`，重写文档后变 `f`（已实测）。
5. **写入纪律**：`set()` 校验 schema 存在、文档非空、`spec_version` 属于闭集 `{0.1.1, 0.3.0.dev0}`；`updated_by` 强制登录身份 `session_user`，调用方声明落到 `claimed_by`；`document_sha256` 落库；`document_versions` + trigger 做 append-only 历史。
6. **权限面**：所有函数 `SET search_path = pg_catalog, pg_temp`；`REVOKE ALL ON SCHEMA ossie FROM PUBLIC` + `REVOKE EXECUTE ON ALL FUNCTIONS ... FROM PUBLIC`；`get/list/get_meta/is_stale/history/set/delete` 全部 `SECURITY DEFINER`，读方/写方只需 `USAGE` + `EXECUTE`，不需要任何表权限，也无法绕过 API 直接 DML。写路径的 `updated_by` 取 `session_user`（登录身份，符合 authority matrix "SQL 从登录身份重推 principal"），调用方声明落到 `claimed_by`；`document_versions` 的 trigger 也是 DEFINER，写方无法跳过或伪造历史。`delete()` 只删当前指针，不删历史（审计优先；要物理清除只能由 owner 显式做）。

   实测的授权矩阵（无表 GRANT）：

   ```sql
   -- reader
   GRANT USAGE ON SCHEMA ossie TO ossie_reader;
   GRANT EXECUTE ON FUNCTION ossie.get(text), ossie.list(), ossie.get_meta(text),
                                ossie.is_stale(text), ossie.history(text)
     TO ossie_reader;
   -- writer
   GRANT USAGE ON SCHEMA ossie TO ossie_writer;
   GRANT EXECUTE ON FUNCTION ossie.set(text, text, text, boolean, text, text),
                                ossie.delete(text)
     TO ossie_writer;
   -- exporter：只给可信 runtime，不给插件或 agent
   GRANT EXECUTE ON FUNCTION ossie.export_comments(text, text, boolean, text, text, boolean),
                                ossie.catalog_fingerprint(text)
     TO ossie_runtime;
   ```

   DEFINER 的 owner 应是专用角色，不应是 superuser；否则等于把 superuser 借给调用方。

### P1：决定它能不能长期用

7. **规格双形状**：`p_spec_version` 决定输出 0.1.1（`semantic_model` + `dialects`）还是 0.3.0.dev0（根级 `name/datasets` + `expression.sql` + `datatype`）。0.3.0 输出已用官方 JSON Schema 校验 0 错误。
8. **`datatype` 映射**：`bool→Boolean`、`int*→Integer`、`numeric→Decimal`、`float*→Float`、`date→Date`、`time→Time`、`timestamp→DateTime`、`timestamptz→DateTimeTz`、数组/其余→`Opaque`。

### P2：细节

9. **YAML 转义**：补 `\b \f`，其余 C0 控制字符剥离。
10. **foreign table**：`relkind` 加 `'f'`。
11. **`list()` 扩列**：`document_sha256 / catalog_fingerprint / validated / is_stale`；新增 `get_meta()`、`history()`。
12. **`validation_info()`**：提示按 `p_spec_version` 选 validator 分支，避免"用 main 的 validator 校验 0.1.1 文档"的误判。

> 破坏性变更：`list()` 返回列变了、`set()` 多了 3 个参数、`updated_by` 改为登录身份（`session_user`）而调用方声明落到 `claimed_by`、读写方不再需要表权限。作为 fork 从 0.2.0 起版，不写 `ALTER EXTENSION UPDATE` 链。

---

## 5. 两条落地路线

### A（推荐）内联投影，不装扩展

把 `export_comments` + `catalog_fingerprint` 两个函数（约 300 行 SQL）搬进 V29 的只读投影面，例如：

```
v29_obs.export_semantics(p_schema, p_spec_version, p_principal)  -- SECURITY DEFINER, 固定 search_path
v29_obs.semantic_fingerprint(p_schema)
```

- owner 由 `v29_runtime` 持有，`GRANT EXECUTE` 给 `v29_runtime` / `v29_readonly`；
- 产物是 projection，不是权威表；要不要落盘由 context pack 决定；
- MCP adapter 只需把结果作为只读 resource 暴露，不新增角色、不新增写路径；
- 不触碰 `CREATE EXTENSION`、不需要 superuser、不进 OG-PGBIN 固定树。

### B fork 成独立库

用 `pg_ossie--0.2.0.sql`，补上 `GRANT` 脚本与安装文档，作为**独立 PostgreSQL 实例/独立库**的产品面，而不是 V29 的内部组件。适合"要给别人演示 DB self-describing"的场景。

落地方式：把文件放到 fork 的 `sql/pg_ossie--0.2.0.sql`，`pg_ossie.control` 的 `default_version` 改 `0.2.0`，`DATA` 同步改；旧的 `0.1.0` 文件保留，不写 `ALTER EXTENSION UPDATE` 链（列和签名都变了，跨版本升级只会更难查）。

### 与 V29 门禁的关系

- `docs/investigations/pg-plugin-evaluation-v29-2026-12-12.md` 的结论仍然成立：**G1–G8 不装任何扩展**。`CREATE EXTENSION` 还会引入 schema/role owner 与固定 PG 树的 provenance 问题。
- pg_ossie 不落在 V29 的任何非目标上（不跑 guest SQL、不做检索、不碰外部 IO），这是它比那 9 个插件更"干净"的地方；但它是**第二张表 + 第二套 owner**，只能做 projection。
- 若要进 MCP，先满足 skeleton §2 的边界：只读投影、无新角色、无管理面方法。

---

## 6. 复现

```bash
# 1) 起 disposable PG 18.4（pgembed 自带二进制，仓库外不写）
BIN=/Users/wxl/Projects/pgembed/src/pgembed/pginstall/bin
ROOT=$PWD/.scratch/pg-ossie-eval
$BIN/initdb -D $ROOT/data -U postgres -A trust --no-locale -E UTF8
$BIN/postgres -D $ROOT/data -p 55439 -k $ROOT -c listen_addresses='' &

# 2) 上游 0.1.0
$BIN/psql -h $ROOT -p 55439 -U postgres -d ossie_test -f bootstrap.sql   # CREATE SCHEMA ossie + 扩展 SQL
$BIN/psql ... -f fixture.sql                                            # 分区表/唯一索引/复合 FK/注释
$BIN/psql ... -At -c "SELECT ossie.export_comments('shop');" > upstream.yaml
python validation/validate.py upstream.yaml        # → FAILED: duplicate relationship name

# 3) 适配版
$BIN/psql ... -d ossie_v2 -f bootstrap2.sql
$BIN/psql ... -At -c "SELECT ossie.export_comments('shop');" > adapted.yaml
python validation/validate.py adapted.yaml         # → PASSED

# 4) 0.3.0.dev0 形状
$BIN/psql ... -At -c "SELECT ossie.export_comments('shop', p_spec_version => '0.3.0.dev0');" > adapted030.yaml
# 用 core-spec/ossie-schema.json 直接 Draft202012 校验 → 0 errors

# 5) principal 过滤
$BIN/psql ... -c "GRANT USAGE ON SCHEMA shop TO agent_low; GRANT SELECT (id,email) ON shop.customers TO agent_low;"
$BIN/psql ... -At -c "SELECT ossie.export_comments('shop', p_principal => 'agent_low');"
# → 只剩 customers + id/email，无 relationships，且 validator PASSED
```

证据文件在同目录 `evidence/`：

| 文件 | 内容 |
|---|---|
| `upstream-export-0.1.1.yaml` | 上游导出物（262 行），validator 2 个重名错误 |
| `adapted-export-0.1.1.yaml` | 适配版导出物（163 行），validator PASSED |
| `adapted-export-0.3.0.dev0.yaml` | 扁平形状，0.3.0.dev0 JSON Schema 0 错误 |
| `adapted-export-principal-filtered.yaml` | `agent_low` 视角，仅 1 dataset / 2 field |

---

## 7. 未验证 / 风险

- **适配版仍不在库内校验 YAML**：与上游设计一致（PL/pgSQL 不做 YAML/JSON Schema 解析），只是把 `validated`、`validator_version`、`document_sha256` 落库，并拒绝未知 `spec_version`。真正的语法/语义校验仍在库外。
- **没跑 sqlglot**：0.1.1 validator 的 SQL 表达式解析被跳过（环境无 `sqlglot`）；表达式都是简单列引用，风险低，但没有实测。
- **0.3.0 只用了 JSON Schema**：官方 `validation/validate.py` 依赖 `ossie` pip 包，没装；唯一性/引用完整性检查未跑。
- **没验证 Snowflake 导入**：上游 README 声称 `version` 字段能让 Snowflake 接受，本仓库无从验证。
- **指纹语义偏敏感**：索引改名、重建（即使定义相同）都会让 `is_stale` 变 `t`。若嫌吵，可只把表/列/约束纳入指纹，把索引降级为可选。
- **只在 PG 18.4 测过**：`conparentid` 需 PG 11+、`sha256()` 需 PG 11+；上游声称 13+，适配版实际下限是 11+。
- **`p_principal` 不是认证**：它是"以某个角色视角导出"的投影参数，调用者必须是可信的 runtime；真正的边界仍是 `GRANT`。
