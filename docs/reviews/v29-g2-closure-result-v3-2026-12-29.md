# V29 G2 M9 successor binding result v3（2026-12-29）

## 1. 结论与范围

主工作区最终候选 final-r16 的正式 R+C 与 R-only 均已实测通过。R+C assessed 为
**11 pass / 0 partial / 4 not_run / 7 not_applicable**；R-only 为
**10 pass / 1 partial / 4 not_run / 7 not_applicable**。G2 Core 为 `closed`，
G2 Integrated 仍为 **`incomplete`**：四个 deferred park 保持 `not_run`，七个
non-claim 保持 `not_applicable`，不声称 `15/0/0/7`。

- 基线 HEAD：`5fd13885defa162725f06c2e1886dae2591e70c9`。
- 候选：提交前主工作树，包含最终 README、matrix fixture、runner 与相关历史文件。
- scope：`docs/reviews/v29-g2-core-scope-v3.json`。
- 当前 binding：`docs/reviews/v29-g2-source-bindings-v3-final-r16.json`。
- result schema：`v29-g2-cross-coverage-v3`；scope manifest digest：
  `2eb68dea53440ca3ef8402c911dd0f6c9083d88011d4f2850ea4af39258d62e4`。
- source-bindings manifest：`3eed04c3fab030b397ca9b2cdecc05fefd3423b39a3e735e4aa8e9eb65ecf66a`。
- binding-set digest：`53f813a161471871638370fb6df5b25fadd4951a6c9f5e9754d65ad3958342af`。
- candidate source digest：`aad356b5ea058c1afc57675a9a0a4eaa64e61f650cfd494b333a38ab96ef4828`。
- runner implementation SHA-256：`6dd91d5b111f3a3774e0a6e75d53e655a43a58f8c6234135fc867c567f5325de`。

final-r14 与更早结果仅保留 predecessor 历史；final-r16 是当前正式结论。公开结果文档与
A1 delivery 一样不作为 candidate 输入；绑定工件、self-record 路径和 `.DS_Store` 也不进入
untracked 候选清单或 candidate drift 清单。scope v3、successor 测试和 binding 可在提交时
迁移为 tracked，A2 脚本支持 tracked dependency 与 untracked artifact 两种身份且均校验
digest。HEAD 改变后，历史 binding pure 检查明确输出 `[not_run]`，不会在干净 HEAD 上假通过或报红。

## 2. 正式 R+C

| 项 | 值 |
|---|---|
| run_id | `3cfb931b-4a2c-46dc-a292-aefd2c34fef3` |
| base run_id | `0a1c2e0e-0ed6-4097-8c09-58ff4cbbdddd` |
| base receipt digest | `44a175248bade418662e146db94c92b37acbca85b0a496033d81e6c23040d60b` |
| base coverage digest | `5ea65afaab47fc16995f598a696dc17ab89b12c2cc33ea560ca6f0a376611adc` |
| base / assessed | `2/2/11/7` → `11/0/4/7` |
| document digest | `eaf3b998244b365a8a2a9119d4d8235eb2aa1beb33e584553fb69f417e50938f` |
| raw result SHA-256 | `c1d795124ce7806d209edc119c3daa187373a441aed7f9fb80b854747a0e294c` |
| verdict | Core `closed`; Integrated `incomplete` |
| successor rows | READY `pass`（35 evidence refs）；CREATION `pass`（10 evidence refs） |

实际命令（主工作区根目录）：

```bash
PYTHONPATH=. .venv/bin/python -m v29.g2_cross_coverage_v2 --emit-successor-binding \
  docs/reviews/v29-g2-source-bindings-v3-final-r16.json
PYTHONPATH=. .venv/bin/python v29/tests/test_g2_successor_binding.py
PYTHONPATH=. .venv/bin/python v29/tests/test_g2_cross_coverage_v2.py
PYTHONPATH=. .venv/bin/python -m v29.g2_cross_coverage_v2 --successor
```

退出码依次为 0、0（209 cases）、0（73 cases）、0。R+C 的 18 个 gate 均为真实
exit 0；typed-lane、terminal、entry、binding、profile、cleanup 和 result 重新校验均通过。
final-r15 曾因 pure 已过滤 binding drift、生产 `assert_successor_candidate` 仍读取原始
drift 而在 source 阶段失败；final-r16 将生产入口统一到同一 helper，并在完整批次前实测
`production_candidate_assertion=pass`。该实现修复历史保留，未改写为候选生产行为通过。

| gate | mode | profile | cases | lanes | exit | terminal digest prefix |
|---|---|---:|---:|---:|---:|---|
| `role_audit` | live | `g2` | 4565 | 5 | 0 | `a040d9a3092f06e1…` |
| `slots` | live | `g3` | 277 | 8 | 0 | `4809f7ee3176a489…` |
| `terminal_barrier` | live | `g4` | 43 | 7 | 0 | `ac0665540348550f…` |
| `m2_boundary` | static | `g2` | 445 | 1 | 0 | `1bcc2a81c2ea656f…` |
| `m2_command` | live | `g2` | 610 | 1 | 0 | `ab8e17ae14f1cf64…` |
| `m2_query` | live | `g2/g4` | 61 | 1 | 0 | `59a534d2323623ee…` |
| `m2_session` | live | `g4` | 444 | 1 | 0 | `5e0e80bf7f8faf42…` |
| `m2_driver` | live | `g4v2/g4` | 187 | 1 | 0 | `eb7fa1d6f7888244…` |
| `m3_scanner` | live | `g2` | 97 | 2 | 0 | `172f9d8098a44a68…` |
| `m3_driver` | live | `g2` | 77 | 1 | 0 | `38d41153445de9f2…` |
| `m3_recovery` | live | `g2` | 296 | 1 | 0 | `72ddb753778cfb88…` |
| `settlement_projection` | local | `gc08` | 130 | 1 | 0 | `953a8782a54bc141…` |
| `g2_driver_core_v2` | live | `g4v2` | 45 | 4 | 0 | `6dd5eedb32a8f174…` |
| `g2_upgrade_switch` | live | `g2` | 145 | 18 | 0 | `f39b4063b20a17d8…` |
| `g2_lifecycle_recovery` | live | `g2` | 43785 | 47 | 0 | `ca5b14d06dd0ab57…` |
| `g2_core_matrices` | live | `g2` | 4976 | 3729 | 0 | `ca3421944e0f3b17…` |
| `g2_successor_ready` | live | `g4r` | 32 | 32 | 0 | `3fc77ff52c4416f9…` |
| `g2_m8c_successor_creation` | live | `g4r` | 7 | 7 | 0 | `4962a6abb8498f42…` |

## 3. R-only 反事实

| 项 | 值 |
|---|---|
| run_id | `ca9da695-66ee-417f-b134-ae3dfd2e639d` |
| base run_id | `4f9229c2-aa95-4170-976a-1d2bbe2fb4d1` |
| base receipt digest | `fdb8422fc89a4847e3c512cf60e48d2d2fbcd1bd03e13e803c4e076aeb745ed2` |
| base coverage digest | `b51720c8404a2abf392fe4f2e1d62adb9102067496813e4d2e72183fcb86991a` |
| base / assessed | `2/2/11/7` → `10/1/4/7` |
| document digest | `f06ce480d6b4ab6d453827213b1d61a33e9d0a749bee9a186bb21f26c2509a52` |
| raw result SHA-256 | `81cb6bc19c15b788afa20a4563f7ce1eff367ff70d77e859f50f92bbf09ac6d2` |
| gate count | 17（无 M8-C gate） |
| successor rows | READY `pass`；CREATION `partial`（仅三条 terminal-barrier claim） |

```bash
PYTHONPATH=. .venv/bin/python -m v29.g2_cross_coverage_v2 --successor --r-only
```

退出码 0。R-only 与 R+C 使用同一 source/binding/scope 输入，缺 C 时不会把 CREATION
误算为通过，证明 `11/0/4/7` 不是手工拼出的常量。

## 4. 22 行与清理

- 九条 Core 行维持原通过；两个 successor 行分别由 32 和 7 个 typed lanes 关闭。
- `DELIVERY-COMPLETION`、`DEBT-MATRIX`、`EXTERNAL-INVERSE`、`FRESH-INSTALL` 四个
  deferred park 继续 `not_run`，其 unmet/remaining condition 均保留。
- 七个 `G2-NC-*` 继续 `not_applicable`。
- M8-R 使用两个 disposable cluster 并全部销毁；M8-C 使用一个 cluster 并销毁，
  `checks=868 static_cases=56 lanes=7 clusters_created=1 clusters_destroyed=1 cleanup=pass`。
- 所有 live gate 的 cleanup predicate 均按原值验证，没有放宽。
- 结果与 binding 均采用 no-clobber/staging/readback/fsync 写入；source/self/untracked
  records 在每门与发布前重新枚举和校验。

## 5. 环境与限制

本轮使用主 `.venv`、固定 `.venv/bin/python` argv、PATH 中的窄 `uv` 转接、离线
Cargo directory-source vendor（10 个 native lock packages）以及一个只处理
`v29/.scratch` 中 `.DS_Store` `ENOTEMPTY` 的临时 cleanup shim。这些只是执行环境前置；
没有真实 provider 或网络调用，没有改 production acceptance predicate。临时 shim 在
全部验证结束后删除。Cargo vendor 和临时 `.cargo/config.toml` 不进入候选源码，后续
复跑需按相同环境前置恢复。binding-set digest 使用 filesystem mode；本次只对当前
0644/0755 输入树作结论，其他 mode/umask 需要重新绑定。

`candidate.diff_sha256` 是 binding 生成时的 **advisory/unverified** 自记录，不用于
`verify_binding_file` 或结果派生。matrix/ledger/result 的后续收尾编辑会改变 working diff，
该字段因此可能保持为历史值，不应被解释为当前工作区 diff 的强校验或新的漂移反例。
本绑定是 **pre-commit binding**：A2 已进入 selector 依赖（577→578）；基于新 HEAD 的
结论必须重新 emit 并以新 UUID 重跑，旧 pure 脚本在 HEAD 改变时只报告 `[not_run]`。

G2 Integrated 未关闭，生产未激活，G7 未验收。同步 G7、完整 G7、G7-X、G5H HM 和
H1–H4 各有独立验收，不得由本次 M9 successor binding 推导完成。
