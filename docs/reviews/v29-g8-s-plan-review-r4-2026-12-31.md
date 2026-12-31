# V29 G8-S 计划第四次评审（聚焦闭合）

- 对象：`docs/plans/v29-g8-s-implementation-plan-2026-12-31.md`（699 行；sha256 `d6979e4c8df3e7996b8ca1f2bbeffca25bc8e651a31fc0a1515b3cfb2d42f125`，mtime 14:20:54）
- 对照：r3 评审；G8-F 计划（sha256 `c0a69acf…`，mtime 14:20:46）
- 方式：**只读、聚焦**。只读当前 §5.2/§5.3、G8-F `:186` 及本轮声明的 7 项修订点，实跑 §5.2 新 grep；未跑 gate/provider、未改任何文件、未 commit。本文件是唯一写入。

verdict: accept

## 两个 major 的闭合

**MAJOR-1（§5.3 漏 applied 尾断言）→ 已闭合。**
`:582` 现显式列 `test_stream_payload.py:477`、`test_stream_provider.py:306`（标注 `applied[-1] == 30`），并把 `test_stream_model_append.py` 的行号补成 `989-990`、`test_stream_terminal.py` 补成 `896-897`；目标列写明 `applied[-1] == 32`（wake 先占则 33）与 `applied.count(29/30/32)==1`。实查 `applied[-1]` 断言全集恰为四处（model_append:990、terminal:897、payload:477、provider:306），全部在表内；payload/provider 的 live 入口分别在 `:612`/`:396`，确属 required gate（§4.4.4 `:518/:519`）。

**MAJOR-2（自查 grep 的 DELETE 模式无效）→ 已闭合。**
`:571` 的模式已由 `DELETE.*version=32` 改为 `version *= *32`，并注明它覆盖 `g7:1054` 的 `DELETE … WHERE version = 32`。实跑该命令：命中 **74 行**（修改前 72 行），`test_g7_registry.py:1054` 在列；`version *= *32` 单独命中 4 行，其中 contracts `1511/1516`、g7 `1054` 均已在表内（第 4 行见 minor 1）。`test_g7_registry.py` 行仍保留 `1054（DELETE version=32）` 与目标 `DELETE version=33`。

## 其余声明修复的抽核

| 声明项 | 结论 | 证据 |
|---|---|---|
| G8-F `:186` probe | **已修** | 现为"probe（F0 时实际 `max+1`；规划基线 32，G8-S 登记后 33/34）"，与 `:99`/`:619` 一致；`:42` 的基线事实仍准确。 |
| §1.1 文档 M 数 | **已修** | `:42` 改为"`AGENTS.md` 与 6 个 docs `M`"；实测 `git status` 7 个 `M` 总计。 |
| §4.3 失败冻结归属 | **已修** | `:397` 拆为"W2a 交付 `subscriptions.py` 的冻结入口；`sink.py` 的冻结接线在本片"，与 §3 `:204`、W2a 写集（`:327-328`）不再打架。 |
| §1.4 行号范围 | **已修** | 22 → `:9131-9136`（含 `:9136` 的 bytes 6150）；31 → `:8824-8829`（含 `:8828` 的 trigger）。 |
| `== 31` 非 probe 命中 | **已修** | `:569` 已补 `v29/runtime/harness_protocol.py`、`v29/migrations.py:2233/2439/2474`、`test_native_service_registry.py:450`。 |
| contracts 期望串 | **已修** | `:551` 目标补 `"unknown version 33"`（原 `:1510/:1515`）。 |
| 未回退 | **确认** | §5.2 表 18 行完整；N2（`G8S-RESTORE-001` 显式扩展，`:437/:456/:465`）、S-2（G8-F `:64/:516`）、DAG（G8-F `:206-208/:643`）、`F2-RES-007`（`:484`）均未回退。 |

## 仍存 minor（均不阻断）

1. **新增 1 处未分类命中**：`test_stream_terminal.py:201` 的 `dataclasses.replace(real, version=32)`（"guard rejects a wrong version" 用例）。功能上无影响——`_validate_terminal_seal_guarded_step` 要求 `version == 30`，32/33 都仍被拒——但按 `:571` 的"逐条判定"应补一句（入"不要动"或将用例值改为 33）。这也是 `version *= *32` 第 4 个命中。
2. **§3 ASCII 图仍错列**：实测 `:195 ┐@74`、`:196 ┐@74 / │@81`、`:197 ▼@77 / ▼@84`、`:199 └@77`；W3 的竖线断开 7 列。正文 `:202/:204` 正确，纯渲染。
3. **四处 message 仍写 "step 30"**：`payload:477`、`provider:306`、`model_append:990`、`terminal:897`。断言值改 32 后文案会与证据行不符，建议登记时一并改。
4. **"不要动"两个行号不命中**：`test_cordis_inverse.py:576`、`test_g2_successor_binding.py:436` 不出现于该 grep（实际命中 585/952 与 259/284）。无害。
5. **§4.4.1 `:450` fixture 自检**：`python v29/tests/stream_restore_fixture.py` 需文件自带 `if __name__ == "__main__"`，计划未写。
6. **§1.5 `:102`**：`run_stream_project_entry` 标 `:434-644`，其 `GRANT` 实在 `:645`（trivial）。

## 结论

r3 的两个 major 均已闭合，修订未引入新 blocker，N2/G8-F 同步未回退；剩余 6 项全为 minor（图形、文案、行号精度、fixture 入口），不影响 W1–W5 的可执行性。**accept**。

## 未复核

- 未跑任何 gate 或真实 provider；"必红已消除"是静态断言/调用路径的核对结果，不是实跑。
- 只聚焦复核 §5.2/§5.3、G8-F `:186` 与本轮 7 项声明修复，未重读计划全文；未复算冻结 pin 的 sha256/bytes。
- 未验证 §5.3 目标中 `applied.count(29/30/32)==1` 在四个测试里的具体改法（属实现细节）。

*(本次评审只读；未修改计划、代码或 SQL；未 commit/push。)*
