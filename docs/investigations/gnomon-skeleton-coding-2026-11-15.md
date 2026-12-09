# gnomon 对“版本化 skeleton coding”能做到什么程度

日期：2026-11-15。对象：gnomon 1.0.1（PG 18.4 / pgembed，plain-SQL 安装）。
范围：只评价“结构化 skeleton（contract / symbol / binding / check）的版本化与协作”，不评价 code generator、type checker、AST merge。
证据口径：本文标注“实测”的项均在一次性 PG 18.4 库上跑过；未标注的来自 gnomon 文档或 SQL 定义，未实跑。

---

## 0. 结论

**gnomon 能把 skeleton 从“一份文档”变成“可分支、可评审、可检查、可合并、可冻结的数据库对象”；它不能把 skeleton 变成“可编译的代码”。**

按能力分层：

| 层 | 能力 | gnomon |
|---|---|---|
| L0 | 元素级身份 + 版本历史 | **原生支持** |
| L1 | 分支 / tag / as-of / 字段级 diff | **原生支持** |
| L2 | 三方 merge、冲突行、review、approval | **原生支持** |
| L3 | SQL checks、merge 时阻断、dry-run | **原生支持** |
| L4 | skeleton 表自身的 schema 演进 | **支持，但有边界** |
| L5 | 并行候选（attempts）与比较 | **原生支持** |
| L6 | 生成 `.pyi` / trait / interface | **不支持，需外部 renderer** |
| L7 | 解析代码、类型检查、编译 | **不支持，需外部 toolchain** |
| L8 | AST 级代码合并 | **不支持，止于行/字段级** |

一句话：**gnomon 覆盖 L0–L5，L6–L8 必须外接；它适合做“skeleton 的数据面”，不适合做“skeleton 的编译器”。**

---

## 1. skeleton 的推荐建模

gnomon 的 `track` 要求被跟踪表有主键；`gnomon.ddl` 要求 tracked tables 在**同一个 schema**。因此建议一个 schema：

```sql
create schema spec;

create table spec.contracts(
  id text primary key,
  title text not null,
  body text,
  status text not null default 'draft'
);

create table spec.symbols(
  id text primary key,
  contract_id text not null,
  kind text not null,              -- func / class / trait / type / const
  name text not null,
  signature text not null,
  doc text,
  attrs jsonb not null default '{}'::jsonb
);

create table spec.bindings(
  id text primary key,
  contract_id text not null,
  symbol_id text not null,
  note text
);

select gnomon.track('spec.contracts');
select gnomon.track('spec.symbols');
select gnomon.track('spec.bindings');
```

不要让 `spec` 表承载“渲染后的整份代码文件”。文件是 renderer 的输出，不是权威；权威是行。

---

## 2. 实测：哪些能力真的成立

### 2.1 字段级 diff（实测）

```sql
select to_jsonb(d) from gnomon.diff('sk-diff2') d;
```

输出：

```json
{"tbl":"spec.symbols","key":{"id":"S1"},"kind":"update","col":"signature",
 "old":"def parse(s: str) -> Node",
 "new":"def parse(s: str, strict: bool = False) -> Node"}
```

这是 skeleton 最想要的 diff 粒度：**按 symbol、按字段**，不是整份文档。

### 2.2 不同字段的并行修改可自动合并（实测）

- 分支 A 改 `doc`，分支 B 改 `signature`，同一行 `S1`；
- 先 merge A，再 merge B；
- 结果：`doc` 是 A 的值，`signature` 是 B 的值。

gnomon 的 merge 是**逐字段三方合并**，不是逐行。两个 agent 改同一 symbol 的不同字段不会互相覆盖。

### 2.3 同一字段冲突 → 冲突行 → resolve → resume（实测）

`merge_preview` 返回冲突 JSON；`gnomon.merge` 返回 merge id，`gnomon.conflict` 有：

```
symbols | {"id":"S1"} | doc | "parse a string" | "C" | "D" | value
```

`resolve_all(mid,'theirs')` + `merge('sk-d','resume'=>mid)` 后 main 的 `doc='D'`。
这意味着：**skeleton 的语义冲突可以成为可查询的行，由人或上层 agent 裁决，而不是文本 merge 猜。**

### 2.4 checks：分支上可跑，merge 时阻断（实测）

```sql
select gnomon.add_check('signature_nonempty',
  $$select id from symbols where btrim(signature) = ''$$);
```

- 在坏分支 `sk-bad` 上 `run_checks` 返回 `signature_nonempty | f | 1 row(s)`；
- `merge('sk-bad')` 报 `merge 3 rolled back: checks failed on the merged state`，main 不变。

注意：**check SQL 要写不带 schema 限定的 routing 名**（`symbols`，不是 `spec.symbols`）。SQL-only 模式下 schema-qualified 名读 main；写 routing 名才能看到分支数据。C module 可路由 qualified 名，但需要 preload。

### 2.5 tag / as-of / 只读冻结（实测）

```sql
select gnomon.create_tag('sk-v1', gnomon.coordinate_text(), 'frozen');
select gnomon.use('main', 'tag:sk-v1');
```

读到的 skeleton 是 tag 时点的值；写回被拒绝：

```
ERROR: writes are refused while gnomon.as_of is set (reading the past is read-only)
```

这正是“冻结 skeleton，实现者按 tag 读”的原语。

### 2.6 skeleton 表自身的 DDL 演进（实测）

```sql
select gnomon.ddl($$alter table symbols add column stability text$$);
update symbols set stability='stable' where id='S1';
select gnomon.merge('sk-ddl');
```

`gnomon.schema_changes('sk-ddl')` 返回 `{op:add_column, version:1, search_path:...}`；merge 后 main 真的有 `stability` 列和值。
也就是说：**skeleton 的“加字段/改类型/加约束”本身也可以走分支、评审、合并**，而不只是改行。

边界（文档明确，未逐条实测）：

- 拒绝改 key column、改主键、改 exclusion constraint；
- 拒绝非恒定 default、`pg_catalog` 以外函数调用；
- tracked tables 必须同 schema；
- 分支上的 plain DDL 被拒，必须走 `gnomon.ddl`；
- SQL-only 模式下，分支新增列要用不带限定的列名（PostgreSQL 先解析列再换表）。

### 2.7 并行候选：attempts + compare（实测）

```sql
select gnomon.attempts_create(3, 'try');
select branch, rows, checks_passed, checks_failed, conflicts
from gnomon.compare(array['try-1','try-2','try-3']);
```

输出：

```
try-1 | 1 | t | 0 | 0
try-2 | 1 | t | 0 | 0
try-3 | 1 | f | 1 | 0
```

这正好对应“多个 agent 从同一 baseline 试不同 skeleton，比较 diff/checks/conflicts，选一个 merge”。`attempts_create` 允许 1–100 个候选。

### 2.8 dry-run（实测）

```sql
select to_jsonb(gnomon.dry_run(array[$$update symbols set doc='dry doc' where id='S1'$$], null, true));
```

返回 `ok:true`、`diff`、`checks`、`summary`，并明确 `Nothing was kept`。
坏改动（`signature=''`）也返回 `ok:true` 但 `checks` 为 `passed:false`——dry-run 是“预览 + 检查”，不是“自动拒绝”。

### 2.9 同事务的 spec + approval（上一轮实测）

在同一个 PG 事务里：

```sql
begin;
update symbols set signature='...';          -- 分支写（search_path 指向 routing）
insert into control.approvals(...);           -- 主库批准
select gnomon.merge('iter-2');                -- 同事务合并
commit;
```

commit 后两者都在；rollback 后两者都回滚。
这就是“一个数据库就够”的关键：**规格变更与批准不再需要跨库 hash 对账。**

---

## 3. gnomon 做不到的部分

### 3.1 不生成代码

gnomon 没有 code generator。它存 `signature text`，但不会把 `signature` 变成合法的 `.pyi` / Rust trait / TS interface。
你必须自己写 deterministic renderer：

```
rows -> render -> skeleton.pyi / skeleton.rs / skeleton.ts -> hash
```

renderer 的输出才是人审、CI、git 的对象；gnomon 只保证 rows 的版本与合并。

### 3.2 不解析代码

gnomon 不知道 `def parse(...)` 的 AST，也不知道 `trait Parser` 的语义。
“从实现反推 skeleton”或“从 skeleton 生成实现”都需要外部 parser / IDL importer。

### 3.3 不做类型检查 / 编译

`gnomon.add_check` 的 check 是 SQL，不能执行 `mypy`、`cargo check`、`tsc`。
正确做法：

- CI 在事务外跑类型检查/编译；
- 把结果写成 receipt 行（`symbol_id, check_kind, passed, digest`）；
- 用 SQL check 在 merge 时要求“所有 symbol 的 compile receipt 都 passed”。

但**不要在合并事务里调用外部编译器**——这违反 pg-agent 的“外部 IO 不进事务”。

### 3.4 不做 AST 级 merge

gnomon merge 的粒度是行/字段：

- 同一 `signature` 字段两边都改 → `conflict`（默认）或 `text3` 按行 merge；
- 它不会理解“参数类型变了但语义兼容”；
- 它不会重排 import、重写类型别名、更新调用点。

所以：**skeleton 的 merge 可以自动到字段级，不能自动到语义级。** 语义冲突必须交给 review / 上层 agent / 人。

### 3.5 不是 code-file 的 Git

- 分支是数据库级的，不是 per-file；
- tracked tables 必须同 schema；
- 所有 tracked skeleton 表共享一个 branch；
- 代码文件仍应留在 git；gnomon 适合做“代码背后的 spec/skeleton 数据”。

### 3.6 不是实时共享白板

分支是隔离的，merge 是事后的。多个 agent 同时改同一 skeleton 时：

- 各自 branch → 各自 write → 事后 merge/conflict；
- 不适合“一个 agent 改完，另一个立刻看到”的实时协作；
- 实时协作需要共享 main + 行锁/claim/queue，而不是 branch。

### 3.7 成熟度边界

本次实测只覆盖：单机 PG 18.4、plain-SQL、单 schema、小数据量、单进程、少量分支。
**未覆盖**：C module preload、heartbeat/时间旅行、retention/erasure、upgrade、crash、并发 merge、大 skeleton（万级 symbol）、RLS/mask、change request/review UI、`text3`/`jsonb`/`set` merge 策略、`undo_merge`/`revert`/`rewind`。

gnomon 仓库 2026-11-13 才创建，v1.0.2 尚未 tag；把它放进关键 skeleton 链之前，这些都要补 gate。

---

## 4. 推荐的“版本化 skeleton coding”工作流

```text
spec schema（gnomon tracked）
  contracts / symbols / bindings
        |
        |  renderer（确定性）
        v
  skeleton.pyi / skeleton.rs / skeleton.ts  + manifest.json（hash）
        |
        |  git commit / CI
        v
  implementation（git）
```

设计迭代：

1. `gnomon.create_branch('design/<task>')` 或 `attempts_create(n, 'design/<task>')`。
2. agent 通过 `confine` / `assign` 只写自己的 branch；不能写 main、不能 approve。
3. 改 `symbols` / `bindings` 行；`run_checks`；`dry_run`；`merge_preview`。
4. `open_change_request`；reviewer `review(cr,'approve')`；`require_change_request=on`。
5. `merge` 到 main；`create_tag('skel-vN', coordinate_text())`；renderer 生成快照；git commit。
6. 实现者按 `tag:skel-vN` 只读；drift 检查比较 implementation symbol 与 tag 的 skeleton。
7. 下一轮：从 tag 开新 branch，重复。

并行候选：

```sql
select gnomon.attempts_create(3, 'skel/refactor');
-- 三个 agent 各自 branch
select * from gnomon.compare(array['skel/refactor-1','skel/refactor-2','skel/refactor-3']);
-- 选 rows/checks/conflicts 最优者 merge
```

schema 演进：

```sql
select gnomon.ddl($$alter table symbols add column stability text$$);
```

---

## 5. 与 DoltLite 的分工

| 需求 | gnomon + PG | DoltLite |
|---|---|---|
| skeleton 行级版本 + diff | 原生 | 原生 |
| branch/tag/as-of | 原生 | 原生 |
| 与 approval 同事务 | **原生（同库）** | 跨库，需 hash 对账 |
| 与 run/effect join | **原生** | 不连接 PG |
| schema 演进 | `gnomon.ddl`，有边界 | Dolt 自身 schema |
| 离线/单文件/WASM | 弱 | **强** |
| 独立于 PG 的故障域 | 弱 | **强** |
| 成熟度 | 2 天，未 tag | beta，但 DoltHub 背书 |

结论：**如果 PG 是系统记录、skeleton 是结构化行，gnomon+PG 是更简单且更强的一致模型；DoltLite 只在“skeleton 库必须独立于 PG / 可离线 / 可便携”时保留。**

---

## 6. 最终判断

- **能做到**：skeleton 的版本化、分支、tag、as-of、字段级 diff、三方 merge、冲突行、review/approval、SQL checks、merge 阻断、并行候选比较、dry-run、skeleton 表的 DDL 演进、回滚/撤销（文档级）。
- **不能做到**：生成 skeleton 代码、解析实现、类型检查/编译、AST 级 merge、替代 git 管理代码文件、实时共享编辑。
- **必须外接**：renderer、parser/importer、type checker/CI、drift checker、pgembed 打包/升级、并发/崩溃/大规模 gate。
- **适合的定位**：**skeleton 的数据面与评审/合并引擎**，不是 skeleton 的编译器。
