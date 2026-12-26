# A4/B1 显式复制适配：实施交付

2026-11-13。**SOURCE_READY / STOP；仅静态语法检查完成，测试与资格 UNRUN。B1 UNVERIFIED / M1 INCOMPLETE。** Root 已接受提案manifest `f51638488f251b53518613fd62987dd686ed33b08bf08c86cb4c03e85eae5ad3`，本轮按授权实施四文件，等待最终四文件一次scope review与另行一次廉价资格授权。

工作根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，branch v25/m0-baseline / HEAD324ca7396b7f72ce5de8555766162bed618a630f。实施前actual exit0核全部3 before pins、9只读依赖pins与提案4项交付pins。三份接缝源码after size/SHA与已接受5206-byte精确patch完全一致，没有material设计修订；新增独立测试源码。旧743/004f946b…不再是当前源码身份，未执行新aggregate capture；旧partial278/失败证据/入口23/R4不复用为新候选PASS。PG未取得，延续上游责任RETURNED_UNUSED。

## 精确写集合与pins

| 正式路径 | before | 最终after bytes / SHA256 |
|---|---|---|
| `v25/harness/m1_a4_contracts.py` | 106670 / `f5dd73a2687dff3545cd34466706a2da5dc1ae7ab26bbb182d5dbc3d67156a58` | 107084 / `4763c7d96b4b0a7b7caf8d809fb3a470882ac0a9fcb8e5ff8e050148a0a26c86` |
| `v25/harness/m1_b1_build.py` | 12409 / `ab5303466cdd5c70256509f4aa889ad008254bc80e81293affecf1625d6a1824` | 13471 / `15c1beaab567029be7785143df110aa516c4ba41c5b043973a673d5614855aef` |
| `v25/harness/m1_b1_regression.py` | 3642 / `76997cc28daf366d8adaa35aa580a5bc4be0dd582e0278ea490687a56aa8fdcc` | 3686 / `ef9b6b883f277ac14ab668ff0582d51c6c2dbddd0e0a58ab6c731a97629528a2` |
| `v25/tests/test_b1_a4_copy_adapter.py` | ABSENT | 19906 / `f458f445d2e9766857658f582d12008cb48e54599e045cda9334a380844b4905` |

私有目录 `prompt-exports/v25-m1-recovery-a4-copy-adapter-implementation-20261113-01/` 新建0700，工件0600/O_EXCL；本报告亦新建0600/O_EXCL。活动完整diff为 `FULL-IMPLEMENTATION-v2.patch`，25566 bytes / SHA256 `58ecbfc6eb7c81f550fd9b08b05510c0ddb696a029114b0ee67ec159d0cb3d86`；三文件原diff保持提案原样，追加仅新测试文件。`SOURCE-PINS-v2.json` 保存before/after、只读依赖、资格实际源码/工具输入和解释器link/target pins；`TEST-CASE-INDEX.json` 列精确28 ID与原7 ID。`DELIVERY-MANIFEST.json` 绑定全部新私有工件和本报告，自身单列排除。

## 已实现行为与控制保全

A4 source_controls/copy_order_controls 新参数copy_source默认None，仍走旧a4_source_identity及A4 exact18；B1 run_a4显式交builder.a4_copy_source(before)。owner核supplied==builder.source==实时b1_source_identity并保存深拷贝；适配器仅在真实workspace_copy源校验点核B1 exact29、完整29行pins、recipe、源根和完整lock。MutatedCopy的A4 rust_files/排序snapshot、原Build.workspace_copy及七项业务checks/IDs/reasons/paths/counts/output schema保持。默认18与显式29路径的共同18原bytes被完整复制；原missing/extra/duplicate/bytes/symlink负控和pending-lock17→18仍由原函数真实执行。

沿用提案的具名R3修订：新候选修改了source_controls转发、copy_order_controls身份/源dispatch、run_a4接线，不能继续泛称“no source/control body altered”；旧validator/7业务checks未改。原freeze计划、R3报告、共同日志、旧证据只读。_FIXED/_TREES/_base_files、readset/evaluator/seal原文件和schema未改；生产输出路径不增减。源码新增测试已落在现有v25/**/*.py闭包中；本轮不改manifest或产生新候选freeze。

## 独立测试源码（28项，全部UNRUN）

| ID组 | 实测目标，由后续资格执行 |
|---|---|
| CA01 | A4默认18；原7项全执行并核精确18投影、原五负控理由/路径、pending-lock17→18和真实负控symlink |
| CA02–CA05 | 默认29及旧A4 validator拒绝；B1显式29→18跑原7项；两份原copy-order-controls.json整份bytes相等 |
| CA06–CA12 | 缺pins、错size/SHA/aggregate、缺行/重复行、错阶段身份，精确拒绝b1_a4_copy_candidate |
| CA13–CA21 | 绑定后A4/B1-only/lock bytes漂移、extra/缺A4/缺B1文件、symlink、缺源lock、解析recipe字段漂移；真实copy在目的发布前拒绝 |
| CA22–CA26 | 错根/source pending-lock拒绝；返回identity副本、owner source与recipe副本隔离 |
| CA27–CA28 | 原Build继承方法归属、A4/B1闭集、自然fixture import origins，AST精确单次转发与B1显式owner接线 |

只有测试fixture初始布置会复制明确20个harness源码及v24 host原initializer/journal；它们在private自然根加载，ROOT随原__file__确定，不patch globals、不替换copier。v24 journal仅供原common.scan_secrets调用，不构造HostJournal或数据库。O_EXCL初始源码布置不作为被测copy；被测workspace_copy及其原private_file_excl/scanner逐Rust文件运行。A4 fixture是共享当前18份原bytes的复制控制输入，不声称历史A4编译/验收；小manifest也不冒充当前完整源码。两fixture子进程均不调用B1Build构造器/B1Inputs.capture、compile/evaluator/seal或PG。

v1私有准备在最终静态导入路径核对前产生，保持UNRUN且未覆盖。最终v2补齐动态scanner依赖、缩小fixture模块、使用fixture内prompt-exports证据根并清空launcher环境；已记录PREPARATION-NOTES.md。上述是新测试/recipe的静态准备修正，三文件提案patch零偏离，没有实际资格失败或重试。

## 实际静态检查与未执行边界

批准base解释器 `/Users/wxl/.local/share/uv/python/cpython-3.12.11-macos-aarch64-none/bin/python3.12`（从既有批准venv link解析并固定binary/link pins），`-I -S -B STATIC-SYNTAX.py`，actual exit0 / stdout为5份编译结果JSON / stderr空；只compile原bytes，未执行编译所得code，未导入项目或测试模块。四份源码和活动QUALIFY-v2.py均通过Python3.12.11语法检查。`/bin/sh -n RUN-QUALIFICATION.sh` actual exit0/stdout空/stderr空。完整实际argv和捕获在STATIC-PYTHON-RESULT.json、STATIC-SHELL-RESULT.json；不是测试PASS。

## 具体后续资格recipe（尚未授权运行）

```text
/bin/sh /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-a4-copy-adapter-implementation-20261113-01/RUN-QUALIFICATION.sh
```

活动launcher同PID exec env -i，使用批准resolved base解释器 -I -S -B运行QUALIFY-v2.py，固定新输出qualification-01（当前ABSENT）；确切完整recipe/controller/两child argv、cwd、全environment、guard profile SHA、expected exit和预算均在QUALIFICATION-COMMAND-v2.json。recipe源码SHA `26fc416de6c6cf6331cc40b166fbead45a7505155499e265631e80f4127a34b0`。输出参数可复用于另一个明确新私有目录，但每次仍需root授权；不自动retry。

原finiteowner m1_b1_process.owned_b1_command在两级监控时均留在guard外；A4/B1业务child各套原sandbox-exec deny-network profile，零socket allowlist，不跑新canary/API探针。child15s、controller240s、total1800s、private128MiB完成边界、RSS2GiB、output32MiB、run free8GiB；原连续owner资源/cleanup语义不变。正常recipe/controller/两child均期望exit0、stderr0、reaped/GONE/errors[]；预期负控在父测试内核准确理由，不用任意非零代替。任何意外失败停止保留，不接下一测试/full。128MiB是额外完成边界检查，未伪称原owner持续采样有新的128MiB阈值。

后置为零PG取得/零provider发送/无Cargo/rustc/build、无PG role或数据库目录；两child严格限定解释器、两份已pin脚本与私有fixture，原terminal与raw保留。结果只能是COPY_SEAM范围；B1/M1/full/seal/resource acceptance继续不授予。Root下一步review完成前不得执行launcher。

本轮没有测试/资格/业务子进程、PG/provider/Cargo/full/入口23/R4、restore/pack/Git写；实际进程仅静态准备和语法检查。实际写仅四份授权源码、本新私有目录和本新报告。SQL_LOAD_ORDER=N/A。SOURCE_READY交付后STOP。
