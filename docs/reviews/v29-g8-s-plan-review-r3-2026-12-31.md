# V29 G8-S 计划第三次评审

- 对象：`docs/plans/v29-g8-s-implementation-plan-2026-12-31.md`（699 行；评审时 sha256 `3a485e6daeb9d023a8e5cecec20e848822118f69056e705ad5d08ec9295ae2ef`）
- 基线：HEAD `9aaa0acb`；该计划为工作树未提交候选（`??`）
- 对照：第二次评审 `docs/reviews/v29-g8-s-plan-review-r2-2026-12-31.md`、第一次评审、G8-F 计划 `docs/plans/v29-g8-f-implementation-plan-2026-12-31.md`
- 方式：**只读**。实读计划全文、r2 全文、G8-F 相关节；跑任务指定 grep 并逐条对照 §5.2/§5.3；抽核 SQL/`ScratchCluster`/测试断言。未跑 gate、未跑真实 provider、未改计划/代码/SQL、未 commit。本文件是唯一写入。
- 注：评审期间该计划在 14:14:40 被写过一次（§5.3 的 g8-local-agent 行补入 `:138`）。本评审以 699 行、上述 sha256 的版本为准。

verdict: accept_with_fixes

一句话结论：**B2 的"当前/目标"混淆、逐站点清单与 N2/N3 已实质修好**，§5.3 也补上了 profile/registry 镜像这一整面；但 **N1 仍留一个必红缺口**（`test_stream_payload.py:477`、`test_stream_provider.py:306` 的 `applied[-1] == 30` 完全未列），**B2-4 的自查 grep 仍未真正修好**（`DELETE.*version=32` 实测零命中）。两处都是清单级、一行可修，不动波次设计，修完即可 `accept`。

## 第二次 blocker/major 闭合表（逐条：已闭合/未闭合，证据）

| r2 项 | 状态 | 证据（当前版本） |
|---|---|---|
| **B2-0** 当前/目标混淆 | **已闭合** | `:546` 明写"所有真 probe 数字 +1；**不得** `sed -i 's/32/33/g'`"；`:548` 表头分"当前（31→32）/目标（32→33）"。 |
| **B2-1** 漏 `max(...) == 31` | **已闭合** | `:554` 列 `test_stream_model_append.py:124` `max==31` → 目标 `max==32`；实测 `:124` 为 `check(max(...) == 31, "catalog max is 31")`。`test_stream_terminal.py:121` 仍在 `:553`。 |
| **B2-2** 漏 `g7:1054` 的 DELETE | **表内已闭合；自查命令未闭合** | `:557` 已列 `1054（DELETE version=32）` → `DELETE version=33`；但 §5.2 自查 grep 抓不到它（见 B2-4）。 |
| **B2-3** 漏 `test_contracts.py:1508-1516` | **主体已闭合（1 个 minor）** | `:551` 列 `1508-1516`（`_replace(version=32)`）与 `1565-1570`，目标 `_replace(version=33)`、`==33`、`[(33,'0033_unknown',…)]`。minor：目标未点名 `:1510/:1515` 的期望子串 `"unknown version 32"`（`expect_config_rejection` 是子串匹配，`test_contracts.py:1421-1429`），只改 `_replace` 会红。 |
| **B2-4** 自查 grep 覆盖不到 | **未闭合** | `:571` 的 `DELETE.*version=32` 实测 **exit 1 零命中**（源码是 `WHERE version = 32`，等号两侧有空格）；`test_g7_registry.py:1054` 只能靠表人工兜住，"按命令自查看起来完整"的复发路径仍在。另 `== 31` 新增 11 处未分类命中（见 minor 1）。 |
| **B2-5** `not in` 行目标不精确 | **已闭合** | `:561`、`:564` 已改为"只有 `+1 not in catalog`，没有等式断言 / 只需保持 `not in`"，与实测 `test_harness_lifecycle.py:1019`、`test_episode_snapshot.py:267` 一致（两文件确无 `==32`）。 |
| **B2-6** 二次翻转未写 | **已闭合** | `:572` 规定两个新 step 时"先都登记完再一次性翻到 34，或每登记一个完整翻一次"；`:580` 给 `{29,30,32,33}`。 |
| **N1** profile/registry 镜像 | **部分闭合（major 残留）** | §5.3（`:574-586`）新增并覆盖：profile 常量、`test_contracts.py:1657-1658`、两个 `EXPECTED_PROFILE` 组、`test_g8_joint.py:136/:138/:308`、native 动态取值、`11283` 注释。**漏** `test_stream_payload.py:477` 与 `test_stream_provider.py:306`（见 MAJOR-1）；`model_append:990`、`terminal:897` 仅被"`applied` 尾部同步"笼统覆盖，未给行号。 |
| **N2** `G8S-RR-004` 越界/撞号 | **已闭合** | `:437` 改为"retention 的 RR-003/RR-004 ……（`G8S` 向量另用 `G8S-RR-001..003` + `G8S-RESTORE-001`）"；`:456` 只承载 `G8S-RR-003`+`G8S-RESTORE-001`；`:465` 明写"不在 Deep Plan §9，是本计划的显式扩展，G8-F 必须按此名消费，不得复用 retention 的 RR-004"；`:25` 再注"不是 G8S 向量编号"。实测 Deep Plan `:917-919` 只有 RR-001/002/003、无 RESTORE-001 → 扩展声明成立。 |
| **N3** G8-F 旧 DAG/probe/交接物 | **基本闭合（1 个 minor）** | G8-F `:206-208` 已是 `W1→W2a→W3`、`W2b─→W4`；`:643` 同形。probe：`:99`"按 G8-S 登记后的实际 `max+1` 读取"、`:619`"probe = F0 时实际 `max(catalog)+1`"、`:47` 加同步义务。S-2 `:64`/`:516` 已含 `test_stream_restore.py`；`F2-RES-007` `:484` 已改为 `G8S-RR-003` + `G8S-RESTORE-001`。残留 minor：`:186` 仍写"probe `32`"（见 minor 4）。 |
| B1/M1/M2（r2 已判闭合） | **仍成立** | `:27` W4 写集含 `test_stream_restore.py`；`:441/:449` fixture API 含 `socket_dir/database` 与 `-m fast` vs `-m immediate` 的写死；`:202/:204` 依赖语义与 r2 要求一致。 |
| r2 minors N4/N5/N6/N7 | **N4 闭合，N5/N6/N7 部分** | N4：`:180`、`:541`、`:620` 三处冻结清单均已含 31。N5：`:450` 已给 fixture 自检 argv，但未写 `__main__` 入口要求。N6：`:397` 改成"由 W2a 交付"（见 minor 5）。N7：`:88` 括注仍越界到 8828、`:85` 未含 9136 的 bytes（见 minor 6）。 |

## 新发现

### 仍未闭合（承接 r2，major）

**MAJOR-1 §5.3 仍漏两个 required gate 的 applied 尾断言，登记 step 32 后必红。**

- `test_stream_payload.py:477`：`check(applied[-1] == 30, "g8s-next chain applies through step 30")`，位于 `check_live_payload_seam()`（`:465`，由 `:612` 调用）。g8s-next 加 32 后 `applied[-1] == 32` → 失败；该 gate 在 §4.4.4 argv `:518`。
- `test_stream_provider.py:306`：同形断言（`check_live_provider_stream()` `:294`，由 `:396` 调用），argv `:519`。
- §5.3 的 g8s-next 行（`:582`）只列 `test_stream_model_append.py:73/…/989` 与 `test_stream_terminal.py:70/…/896`，**完全没有这两个文件**；"`applied` 尾部同步"也只写在那一行里。
- 最小修法：在 `:582` 的文件清单补 `test_stream_payload.py:477`、`test_stream_provider.py:306`，目标写"`applied[-1]` 改为 32（含 wake 则 33），消息串同步"；顺带把 `model_append:990`、`terminal:897` 也写成显式行号。

**MAJOR-2 §5.2 自查 grep 的 `DELETE` 模式无效（B2-4 残留）。**

- `:571` 的命令含 `DELETE.*version=32`；实测 `grep -rn "DELETE.*version=32" v29 --include=*.py` → **exit 1，零命中**。源码为 `WHERE version = 32`（`test_g7_registry.py:1054`）。
- 影响：该 grep 是计划规定的"全量列出、逐条判定"入口；它漏掉一个表内已登记的站点，等于把 B2 的复发路径保留了一半。
- 最小修法：把模式改为 `version *= *32`（或直接 `version = 32`）；并加一条"grep 命中行数应与本表行数对得上"的检查说明。

### 本次新发现（minor，不影响 accept）

1. **`== 31` 新增 11 处未分类命中**：`v29/runtime/harness_protocol.py:504/509/516/525/538/551/596`（`if ai == 31`）、`v29/migrations.py:2233/2439/2474`（step 31 的 guard/标记校验分支）、`test_native_service_registry.py:450`（`registration["version"] == 31`）。均非 probe、均不应改，但 §5.2 既未列也未进"绝对不要动"，与 `:571` 的"逐条判定"承诺不符。建议并入"不要动"清单，或把模式收窄为 `MIGRATION_CATALOG) == 31`。
2. **§5.2 contracts 目标列未点名期望串**：`:551` 目标只写 `_replace(version=33)`/`==33`；`:1510/:1515` 的 `"unknown version 32"` 是 `expect_config_rejection` 的匹配子串，不改则断言失败。属 B2-3 的收尾精度。
3. **§3 DAG 图形仍错列（M2 的 minor 未修）**：实测 `:195 ┐@74`、`:196 ┐@74 与 │@81`、`:197 ▼@77/▼@84`、`:199 └@77`。W3 的拐角在 74 列，其竖线却在 81 列、落点 84 列；W2b 的拐角 74 落点 77。正文 `:202/:204` 正确，纯渲染问题。
4. **G8-F `:186` 仍写 "probe `32`"**：该条列在"不改冻结 artifact/行"，与 `:99`/`:619` 的"按实际 `max+1`"打架；建议改为"probe 按 F0 实测值，不写死"。
5. **§4.3 `:397` 把失败冻结语义归给 W2a，但 W2a 写集（`:327-328`）不含 `sink.py`**：`sink.freeze()`（`sink.py:183`）是既有能力，W2a 交的是订阅管理器/可观测性。建议改为"S4-full 的订阅稳定性与可观测性（W2a 交付）"，避免读者以为 W2a 会改 sink。
6. **§1.4 两处行号范围略短**：`:85` 的 `:9132-9135` 未含 `:9136` 的 `G5H_R2_GUARDED_STEP_BYTES = 6150`；`:88` 的 `:8824-8827` 未含 `:8828` 的 `G8S_NATIVE_SERVICE_TRIGGER`（括注却点名它）。pin 值本身正确。
7. **§4.4.1 `:450` 直接 `python v29/tests/stream_restore_fixture.py`**：该文件是 `v29/tests/` 下的模块，需自带 `if __name__ == "__main__"` 自检入口；计划未写这条要求，实现者可能只交函数。
8. **§4.4.2 `:468` 只有负例、无显式正例清单**：向量表（`:460-466`）实质代行正例矩阵，可接受；若要闭环 B1 的旧 minor，建议加一句"正例 = 上表各行的 PASS 判据"。
9. **§1.1 `:42` 记为"`AGENTS.md` 与 7 个 docs `M`"**：实测 `git status` 为 7 个 `M` 总计（含 `AGENTS.md`），即 6 个 docs。trivial。
10. **§5.2 "不要动"清单两个行号不命中**：`test_cordis_inverse.py:576`、`test_g2_successor_binding.py:436` 在指定 grep 下并不出现（实际命中 585/952 与 259/284）。无害，但会让人以为 grep 少抓了。

## G8-F 同步判断

**已随 G8-S 修订同步，F0 可按时启动；只剩 1 个旧数字。** 逐项核：

| 同步点 | 结论 | 证据 |
|---|---|---|
| DAG：W2b→W4、W3 只等 W2a | **已同步** | G8-F `:206-208`（`W1→W2a→W3→W4`，`W2b─→W4`）、`:643` 同形；与 G8-S `:202/:204` 一致。 |
| probe = max+1 | **已同步** | G8-F `:47` 加"F0 不得沿用 probe 恒为 32"；`:99`"按实际 `max+1`，规划基线 32"；`:619`"probe 等于 F0 时实际 `max(catalog)+1`（G8-S 登记后 33/34）"。 |
| S-2 含 `test_stream_restore.py` | **已同步** | G8-F `:64` 与 `:516` 均写 `stream_restore_fixture.py` + `test_stream_restore.py`。 |
| 向量名 `G8S-RESTORE-001` | **已同步** | G8-F `:484` `F2-RES-007` 改为"消费 S-1 的 `G8S-RR-003` + `G8S-RESTORE-001`"；`:198` 另禁止把 `G8S-RR-*` 改号。 |
| 残留 | **minor** | G8-F `:186` 仍把 "probe `32`" 列进"不改冻结"；另 `:42` 的基线事实（`max=31/probe=32`）本身准确，建议加"G8-S 后为 33"括注。 |

依赖关系、硬输入、延迟处置（F2b 缺 S-2 → 整片 `not_run: g8s_restore_drill_absent`）仍自洽；G8-S §8 与 G8-F §1.1 S-1…S-7 一一对应（`:638` 的 restore 行已点名 `test_stream_restore.py`）。

## 证据（grep/文件摘要）

```text
$ ls v29/tests/test_stream_restore.py v29/tests/stream_restore_fixture.py
No such file or directory            （两者均 absent；test_stream_{backpressure,faults,performance}.py 同）

$ git status --porcelain | awk '{print $1}' | sort | uniq -c   → 7 M + 29 ??（含本评审与 r2 评审文件）
$ shasum -a 256 docs/plans/v29-g8-s-implementation-plan-2026-12-31.md
3a485e6d…95ae2ef   699 行；mtime 14:14:40

$ grep -rn "0032_unknown\|MIGRATION_CATALOG) + 1\|== 31\|== 32\|probe=32\|DELETE.*version=32\|_replace(version=32)\|32 not in" v29 --include=*.py
命中 72 行 / 27 文件。归类：
  migrations.py 11284/12828/12998/13055/13111/13169（INSERT 32）、12883/13020/13077/13133/13191（probe=32）
  test_contracts.py 1511/1516（_replace(version=32)）、1565/1566/1570
  test_g7_registry.py 119/120/1041/1217；test_stream_registry 96/97/565；test_stream_terminal 121-123
  test_stream_model_append 124/125/126；test_g5_registry 106/107；test_g5_executor_registry 142/143/372
  test_harness_registry 84/85/1098；test_harness_binding 118；test_harness_attempt 695/696
  test_harness_lifecycle 1019（仅 not in）；test_harness_r2_prereq 118；test_episode_registry 92/93/357
  test_episode_snapshot 267（仅 not in）；test_cleanup_debt_registry 82/83/417；test_g2_successor_ready 358
  fv2_final_migration_revalidation_harness 184；test_g8_joint 138（32 not in）
  未分类：harness_protocol 504/509/516/525/538/551/596（ai==31）、migrations 2233/2439/2474（version==31）、
          test_native_service_registry 450（version==31）
  不要动清单：test_cordis_inverse 585/952、harness_protocol 1694、m2_port_boundary 321、stream_cursor 1227、
          g2_successor_binding 259/284、a2_m8c 237、migrations 1514

$ grep -rn "DELETE.*version=32" v29 --include=*.py      → exit 1（零命中，见 MAJOR-2）
$ grep -rn "DELETE.*version *= *32" v29 --include=*.py  → test_g7_registry.py:1054

$ sed -n '988,991p' test_stream_model_append.py
  applied == list(EXPECTED_PROFILE)（自动跟随）；applied[-1] == 30（必红，未列）
$ sed -n '895,898p' test_stream_terminal.py        同上形态
$ sed -n '476,478p' test_stream_payload.py         applied[-1] == 30（必红，§5.3 完全未提）
$ sed -n '305,307p' test_stream_provider.py        applied[-1] == 30（同上）
$ sed -n '134,139p' test_g8_joint.py               REQUIRED_VERSIONS[-3:] / 32 not in / fixture 常量比较

$ sed -n '1655,1659p' test_contracts.py            tuple(sorted(current.steps)) == G7 ∪ {29,30,31}
$ sed -n '1508,1517p' test_contracts.py            _replace(version=32) + "unknown version 32" 两处期望串
$ sed -n '1564,1571p' test_contracts.py            unknown_version == 32、rows=[(32,'0032_unknown',…)]

SQL/ACL（只读）：
  v3  :323 pg_advisory_xact_lock(24,1) → :325 runs FOR UPDATE；:644 REVOKE / :645 GRANT project_entry to v29_runtime；
      :646-651 六表 SELECT；无表 DML grant
  v11 :197 advisory → :199 runs FOR UPDATE；:346 GRANT append_model_text TO v29_runtime
  v12 :58-75 函数、:80-86 trigger（WHEN 含四终态 + OLD IS DISTINCT）、:87 注释；零 GRANT
  与 §1.5 引用一致（`project_entry` 的 GRANT 实在 :645，计划写"`:434-644`"，属 trivial 偏移）

ScratchCluster（只读）：class :2630；字段 root/data_dir/socket_dir/install_dir/port/database；
  create :2651、connect :2739、close :2768（:2779 用 `-m immediate`）、destroy :2795 —— 无 stop/start/basebackup/PITR

计划结构抽核：§0 :21-31；§3 :191-204；§4.4.1 :435-452；§4.4.2 :454-478；§5.1 :535-542；
  §5.2 :544-572；§5.3 :574-586；§8 :631-645；§9 :649-664
G8-F 抽核：:42/:47/:64/:99/:186/:198/:206-208/:484/:516/:619/:643
```

## 未复核项

- 未跑任何 gate（`test_contracts`、role audit、五个 `test_stream_*`、`test_g8_joint`、`accept`），也未实跑"登记 step 32"后的回归；MAJOR-1 的"必红"结论来自断言位置与调用路径（`test_stream_payload.py:612`、`test_stream_provider.py:396`）的静态阅读，不是实跑。
- 未复算全部冻结 pin 的 sha256/bytes（只核了常量位置与值形态）；未验证 `MIGRATION_CATALOG_ENTRIES` 新条目的三个布尔 flag 语义（计划 §5.1 未提，需实现时按邻项推断）。
- 未做 cold-copy restore 试验，未验证 `pg_ctl -m fast` + 同 socket/port 复用；M1 只核了 API 字段与 `connect` 的 host 校验。
- 未复核 §4.2/§4.3 引用的全部行号（只抽核 sink/subscriptions/reader 的主要坐标）。
- 未读 Deep Plan §16 WP0–WP7 全文与共同合同 §1/§2 原文；只用 §9/§10 的引用点。
- 未跑真实 provider、未联网；未检查工作树中与本次评审无关的未跟踪文件内容（29 个 `??` 中的其余项）；未判断 `test_stream_payload.py:477` 等 live seam 在某环境下是否被 `PostgreSQLUnavailable` 跳过（正常 scratch 下会执行）。

*(本次评审只读；未修改计划、代码或 SQL；未 commit/push。)*
