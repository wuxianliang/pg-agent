# V29 G2 未闭合项调查报告（2026-12-21）

基线 `45b5c88`。七条未闭合项（三条 `not_run` 行 + 四条偏差）分别由只读子代理逐条调查。
本文件汇总其结论与证据指针；它不替代各 gate 的实跑证据。

## 0. 一页结论

| 项目 | 判定 | 关闭方式 | 工作量 |
|---|---|---|---|
| G2-PORT-PROTOCOLS | `not_run` 准确：四协议只有声明，**无生产实现** | 冻结协议契约 → 适配器 → 新 live gate → 接入证据 | 9–12 文件、120–250 例 |
| G2-SCANNER-DRIVER | `not_run` 准确：**需要真实移植**（v24 `dp6/driver.py` 1868 行） | 移植 host 逻辑（全走既有 `advance`），2 个 gate | 1200–1600 行 Python、60–120 例 |
| G2-CONCURRENCY-BYPASS | **未发现仍然生效的绕过**；缺证据绑定与判据语义 | 写判据 + 把 role audit 绑成 gate + 可选对抗探针 | 10–12 文件、0–400 例 |
| D-G2-14 | **已满足，台账过期** → 已于 2026-12-21 关闭（见 ledger §7） | 台账 | XS |
| D-G2-15 | **未满足**：v7 内联 + v9 runtime 第二处内联写者 | v10 增量迁移合并分配权威 | M |
| D-G2-17 | **未满足，且找到真实错误**：`ensure_emission_missing` 用了不存在的 `par.id` | 修函数体 + 去掉 `SET LOCAL check_function_bodies = off` + 真 SCC 诊断 + 全文校验 gate | M–M+ |
| D-G2-18 | **部分满足**：替换集实际 23 个（22 手写 + `debt_resolve` 冻结桩），台账写 12；port 契约过时 | 逐条对账表 + 更新 `v29-g2-advance-port.md` + 定向负例 | M |

## 1. 跨条目的两个共同障碍

1. **G2 证据机制按 8 个 gate 硬编码。** `v29/g2_evidence.py:45` 是 `G2_TOTAL_GATE_CASES = 2585`，
   `G2_GATE_NAMES` 固定 8 个；`tools/check_g3_regression.py:101` 的正则硬钉
   `g2_evidence=pass ... gates=8 cases=2585 ...`。任何新 gate（port / scanner / bypass / body-validation）
   都要改这套机制与下游钉死的断言。
2. **G3 契约把 G2 文件字节冻结了。** `v29/exec/g3_contract_v1.json` 的 `forbidden_edits` 含
   `v29/g2_evidence.py`、`v29/cordis/schema_v2.sql`、`v29/cordis/schema_v1.sql`、
   `v29/cordis/guarded_ddl_manifest.json`、`v29/exec/schema_v1.sql`；`permitted_edits` 只有
   `v29/migrations.py`。因此改 `g2_evidence.py` 或 `schema_v2.sql` 必须同时修订 G3 契约
   （`test_g3_contract.py:85-91` 校验摘要）。

## 2. G2-CONCURRENCY-BYPASS 的调查要点

- 角色矩阵下业务角色**没有表级 DML**；能改状态的业务可执行函数只有 `advance`
  （`v29_loader_admin`/`v29_runtime`）与 `debt_resolve`（`v29_operator`）。独立目录探测确认。
- 缺的是：
  1. **role audit 不在 8 个 `G2_GATE_NAMES` 里**（`g2_evidence.py:89-100`），matrix 解析器无法引用它；
  2. **判据未明说**：`debt_resolve` 是否算「单写口」的显式例外、owner/migration/superuser 是否在威胁边界外、
     结构性 ACL 证明是否足够；
  3. 若严格按行名，还缺**并发对抗探针**（`advance` 事务开着时其他角色直写/私有 helper/另一 loader 并发）。
- 关闭不需要任何 SQL 撤权；但把 role audit 加为第 9 个 gate 会打穿一串冻结断言（见 §1）。

## 3. 其他几条的证据指针

- **D-G2-14**（已关闭）：`v29/cordis/schema_v2.sql:5911-5952` 写 unknown-effect / inverse-unknown 债务，
  `:6484-6563` 写 `debt_resolutions`；`v29/tests/test_cordis_debt.py` D01–D04 / D06；debt 136 + operator 23。
- **D-G2-15**：`v29/cordis/schema_v2.sql:5986-5995` 内联分配 + `v29/runtime/schema_v1.sql:1239-1250`
  第二处内联；G1 `allocate_event_global_seq` 仍是 fail-closed 桩（`v29/cordis/schema_v1.sql:1042-1055`）。
- **D-G2-17**：step 7 仍以 `SET LOCAL check_function_bodies = off`（`v29/cordis/schema_v2.sql:4`）开头；
  composer 要求恰好一条（`tools/compose_schema_v2.py:544-545`）；诊断只打印「前五个 pending」不是真 SCC
  （`tools/compose_schema_v2.py:1105-1118`）。实测：强制重校验 SQL-language body 后失败 1 处——
  `ensure_emission_missing` 引用 `par.id`（`schema_v2.sql:2137,2141`）而投影是 `p.effect_id`
  （`:2129`）；v24 原版 `p.id` 合法（`v24/cordis/sql/42_teardown.sql:487-490,515-518`）。
  修这两处 + 去掉该 `SET LOCAL` 后整链可在开启 body 检查下应用。另：`plpgsql_check` 未内建
  （`v29/exec/extensions.py:146-153`）；3 个 dynamic-SQL 延期（`target_refs`/`lock_closure`/
  `delta_write_closure_ok`，`tools/compose_schema_v2.py:45-50`）即便开启 body 检查也不被校验。
- **D-G2-18**：`schema_v2_adaptations.sql:19-34` 实际有 **23 个** replacement（原 12 + 11：
  `closing_delta`、`pin_readable`、`activation_consistent`、`dispatch_fold`、`activation_event_plan`、
  `event_delta`、`validate_event_domain`、`event_payload_valid`、`fiber_live_state`、`reconcile_branch`、
  `debt_resolve`）；`debt_resolve` 在 manifest 的 `stub_replacements` 里。`v29-g2-advance-port.md`
  多处描述已过期（Q5/Q6/loop-port 段落称未实现的分支现在已实现）。

## 4. deep plan 分组建议（已选）

- **DP-1**：G2 证据契约与冻结修订程序（本文件 §1）+ G2-CONCURRENCY-BYPASS 作为第一个应用。
- DP-2：G2-PORT-PROTOCOLS。
- DP-3：G2-SCANNER-DRIVER。
- DP-4：D-G2-17 + D-G2-18（内核有效性）。

## 5. D-G2-17 closure addendum (2026-12-24)

The historical finding above is preserved. The prerequisite fix is now closed by the deterministic rewriter/composer path, not by hand-editing generated SQL: consistent UNION arms prove the physical `effect_id` projection and outer `par.id` consumers become `par.effect_id`. The composer rejects `check_function_bodies` overrides and reports the actual residual PL/pgSQL SCC (`ensure_branch` / `reconcile_branch`) rather than the old five-name pending list.

The regenerated full chain applies with default body checking enabled. Focused rewriter cases=11; G2 registry/install/kernel/role-audit/cross-coverage cases=48/188/96/4565/344; full G2 accept gates=8 cases=2585; G3 v1/v2/v3 contract cases=97/100/5; full G3 regression gates=26 cases=1318 plus 19 aggregate commands; M2 Command live cases=385 live_cases=186. The explicit ensure probe returned closed `stale_generation` / `ensure_no_work`, not SQLSTATE 42703. See `v29-g2-deviation-ledger.md` §9 and `v29-g3-d-g2-17-contract-amendment-2026-12-24.md` for exact commands, digests, and contract lineage. The three dynamic-SQL deferrals remain outside this closure.
- DP-5：D-G2-15（分配器合并）。
- D-G2-14：已关闭，无需计划。
