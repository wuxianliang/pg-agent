# V29 G2 版本策略 addendum（owner 决策草案）

日期：2026-12-13  
状态：**DRAFT / NOT EFFECTIVE**。本文件不授权代码修改，不替代 owner 裁决。  
上游：`docs/designs/v29-multilang-cordis-agent-2026-12-09.md` §10.4、`docs/designs/v29-authority-matrix.md` §4、`docs/plans/v29-g1-implementation-plan-2026-12-12.md` OG-ORDER。  
关联报告：`docs/plans/v29-g2-foundation-adaptation-2026-12-13.md`。

## 1. 需要解决的问题

当前实现把迁移版本限制为 1..6，且 1..5 必须连续：

- `v29/migrations.py:510–528` 只接受固定 registrar 序列与 `schema_v1.sql`；
- `v29/migrations.py:575–615` 固定 Cordis `(1,2)`、Exec `(3,4)`、merged `(1..5)`；
- `v29/migrations.py:1490–1523` 拒绝 7 及以上版本；
- G1 receipt 和 closed-vector runner 固定 5 步、5 行 ledger、deferred `0006_wasm`。

G2 在 G5 之前交付，不能等待 `0006_wasm`，也不能挪用 version 6。需要一条明确的稀疏版本规则。

## 2. 建议裁决（待 owner 批准）

### 2.1 版本分配

| version | step name | domain | 状态 |
|---:|---|---|---|
| 1 | `0001_cordis_base` | cordis | 已存在 |
| 2 | `0002_cordis_lifecycle` | cordis | 已存在 |
| 3 | `0003_exec_base` | exec | 已存在 |
| 4 | `0004_exec_runtime` | exec | 已存在 |
| 5 | `0005_runtime_projection` | runtime | 已存在 |
| 6 | `0006_wasm` | wasm | **reserved；G5 前不应用** |
| 7 | `0007_cordis_kernel` | cordis | **G2 新增；依赖 1..5，不依赖 6** |

### 2.2 Ledger 不变量

版本 7 引入后，唯一 ledger 允许已注册版本的稀疏集合，但必须满足：

1. `version` 唯一、为正整数，且属于当前 target 的已注册集合。
2. 每条 marker 的 `name` 与 `digest` 必须匹配对应 executable step。
3. 每个已标记版本的对象必须存在；每个未标记版本的对象不得提前存在。
4. 每个已应用版本的 `depends_on` 必须已经应用；不得以版本号大小代替依赖检查。
5. 只允许本 addendum 登记的 reserved hole；未知 hole、未知更高版本、重复版本、缺依赖全部 fail-closed。
6. 应用顺序按依赖拓扑确定；同级依赖就绪时按 version 升序。
7. fresh G2 target 应用 `1,2,3,4,5,7`；G1 target 仍应用 `1,2,3,4,5`。
8. 已有 `1,2,3,4,5,7` 的数据库日后可补入 6，只要 6 的显式依赖已满足；不得重放或改写已发布版本。

### 2.3 明确不允许

- 不得把 version 6 改作 Cordis G2。
- 不得在测试中直接加载 `schema_v2.sql` 绕过唯一 orchestrator/ledger。
- 不得新增第二个 migration runner 或第二套 version ledger。
- 不得重写 G1 已签 receipt/coverage、conformance、matrix、deviation 或 signoff。
- 不得修改 G0 freeze inventory 中的 SQL、vectors、合同或评审字节。

## 3. 对设计 §10.4 的影响

设计 §10.4 当前写的是固定顺序：

```text
0001 → 0002 → 0003 → 0004 → 0005 → 0006
```

本 addendum 提议将其解释为：

- 1..5 是既有基础前缀；
- 6 保留给 wasm；
- 7 是独立于 6 的 Cordis additive 版本；
- “固定顺序”适用于依赖关系，不要求版本号在时间上连续；
- fresh install 的完整 target 与 upgrade target 可以不同，但都走同一 orchestrator 和 ledger。

因为这改变了 authority matrix §4 的固定顺序语义，必须由 owner 显式批准本 addendum；不能由实现者静默修改冻结合同。

## 4. 对 G1 已签证据的影响

G1 signoff 的 exact candidate、5 条 closed vectors、receipt/coverage 和 freeze digest 保持不变。

G1-R 必须提供：

- `g1` profile：复现原 1..5、5 行、deferred 0006、34 stubs 的行为；
- `g2` profile：应用 1..5+7，生成新的 G2 receipt/coverage schema；
- G1 runner 固定使用 `g1` profile，不能因当前 registry 扩展而改变已签向量语义；
- 新 candidate 的 G1 profile 回归与独立 review 结果，不能自动继承旧 signoff。

## 5. 实施前置文件范围

本 addendum 生效后，建议授权的一次性 G1-R 范围：

- `v29/migrations.py`
- `v29/cordis/migrations.py`
- `v29/exec/migrations.py`
- `v29/tests/test_contracts.py`
- `v29/g1_vector_runner.py`
- `v29/cordis/ports.py`
- G2 计划已授权的新增文件与测试

`v29/runtime/**`、`v29/exec/seam.py`、`v29/exec/obligation.py` 的实质改造仍分别留到 G4/G3，不在本次最小内核修订中顺带实施。

## 6. 验收矩阵

| 检查 | G1 profile | G2 profile |
|---|---|---|
| fresh apply | `[1,2,3,4,5]` | `[1,2,3,4,5,7]` |
| same-database replay | `[]` | `[]` |
| ledger rows | 5 | 6 |
| version 6 | deferred，无对象 | deferred，无对象 |
| version 7 | 不存在 | marker/对象/digest 一致 |
| 34 G1 stubs | 精确保持 | G1 历史函数按 STUB_POLICY；G2 只替换批准项 |
| receipt schema | 已签 v2 形状 | 新 G2 schema |
| unknown version 8 | reject | reject |
| gap `1,2,4,5,7` | n/a | reject |
| missing dependency | reject | reject |
| objects without marker | reject | reject |
| marker without objects | reject | reject |

所有 live 检查只能在 disposable PostgreSQL 18.4 scratch 上执行；静态检查不算 live pass。

## 7. Owner 决策记录（待填写）

```text
decision: <pending>
approved_at: <pending>
approved_scope: <pending>
conditions: <pending>
```

在 owner 批准前，G2 保持 owner gate，不进入 Phase 1。
