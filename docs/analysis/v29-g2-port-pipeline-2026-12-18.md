# G2 移植流水线与当前通过率（2026-12-18）

## 结论

手抄 5,495 行不现实，而且违背"v24 已验证"的前提。改用**表感知的重写器 + 数据库当判官**：

- 工具：`tools/port_v24_cordis.py`
- 输入：`v24/cordis/sql/{40_advance,41_lifecycle,42_teardown,43_loop,44_events,30_triggers}.sql`
- 规则：`v24_cordis.` → `v29_cordis.`；`<alias>.id` → `<alias>.<table>_id`（按同语句的 FROM/JOIN/UPDATE/INTO 解析别名）；11 张表的 PK 名显式登记；`parent_id`/`owner_id`/`artifact_digest`/`principal_id`/`request_bytes`/`response`/`kind`/`seq` 按表与词边界改写；按调用图拓扑排序（因为 `LANGUAGE sql` 的函数体在 CREATE 时会解析名字）
- 不猜：解析不出来的引用写进 report，不静默改写

## 当前实测

| 项 | 值 |
|---|---|
| B3 依赖闭包 | 150 个函数 |
| 可解析出定义的 | 140 个函数 / 140 条语句 |
| 重写告警 | 284 条（主要是重写器无法解析的别名限定 `id`） |
| 装入 scratch PG 18.4 成功 | **120 / 140**（86%） |
| 失败分类 | `UndefinedFunction` 13（`LANGUAGE sql` 体在 CREATE 时校验，拓扑序仍有环）、`UndefinedColumn` 4（裸 `id` 漏改）、`UndefinedTable` 2（别名误辨 `p_ep`）、`SyntaxError` 1 |

## 剩余工作

1. 修掉 4 类残余规则（预计使通过率接近 100%）
2. 人工复核被重写器改动过的语义敏感处（`prev_contribution_id` 无 v29 对应列、`requests.kind→verb` 的上下文）
3. 把这些函数并入 step 7 的 manifest，跑 `accept --profile g2`
4. 把 v24 的 40 条 gate 改指 v29

**这不是设计工作，是机械搬运加校验。** 设计权威仍是 `docs/designs/v29-g2-advance-port.md`。
