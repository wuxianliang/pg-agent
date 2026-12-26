# C01 FULL r9 独立静态 delta 审计

结论：**ACCEPTED（仅 FULL-only r9 静态 delta）**，具体阻断 0。FULL1/FULL2 prepare、launch、实际业务与原完整73项审计均 **UNRUN**。本报告不授权生产；root 保留逐 lane 接受及 release 权限。

审计者 517B914B。只读核冻结 r9、必要反向 pins 和实存容量样本；新写本审计工件。未运行包入口、PREPARE、producer、evaluator、consume、PG/provider、Oracle、Git 或归档。复用已独立接受的 F07 sourcequal、r5 未改域、r6 I12 修正及 PREFIX r9 共用映射；旧 r3/r5 原拒绝、历史审计失败和 raw 全部保留。

## 冻结输入与证据

- `r9-schema-five/R9-DELTA-SEAL.json`：1008B，SHA256 `078855d41b78c1bb9e1da866b633b9d3eb0abe4407f36e95f133e6e046a6a988`。
- `FULL-INDEX.json`：18300B，`5bb5f47012a449430000895ae675d7449036c880778ab109fc41e63fc46163ea`；42 个有效文件逐一实核字节与0600。
- `FULL-OVERLA2.json`：10215B，`ccedfaf26cc1492a31498d22d616c91f95b14656d582a804e6e4244846639f1c`。
- 新独立私有证据 `independent-audit-517b914b-full-r9-10/FULL-R9-BOUNDED-STATIC-EVIDENCE.json`：95000B，`35b96563d3b1f20b4b3000676538cc5ed5407ce5c21054cbcd12c7f4b2da4946`，含23项具名检查、67个实核文件 pin、129条静态 pin 边及四脚本逐断言差异。全部通过，无环；计费 placeholder 不进入证据 DAG。

## 具名 delta 结论

四个 FULL PREPARE/owner 与原 r5 AST 仅三条 reserve 断言不同：新 R、payload/metadata 精确相等和 recipe pin；component sum、原13GiB空间公式、四层3GiB阈值、serializer、same-PID生产尾段、生命周期及清理逻辑均原样。隔离执行这四条 reserve 断言的正例通过，三个单字段变异均拒绝；未执行脚本入口。

两 caller 各仅 helper、overlay/increment、preflight、owner-launch 四处引用变化；I12恢复/UNKNOWN/并发拒绝及唯一交接逻辑 AST 原样。helper 仅两处 reserve `>=` 改 `==` 和实际 owner-launch 路径；postrun wrapper 仅三个绑定变化。owner launch 的历史 `loop_source/loop_sha256` 与原件精确相同，当前 bootstrap 则绑定各自新 owner 字节。

两 lane 的 preflight/audit `argv==actual_argv`，`argv[5]` 精确等于原 `full_entry_source(当前payload字节)`；cwd/env、原 Python closure/flags 固定。caller/owner 原 bootstrap 未改。UPSTREAM 与 root lane release 必须同 pin overlay；reserve admission 的 i12_increment 必须 pin 新 binding；原 predecessor 独立接受、同一 predecessor 的三处绑定及实际 attempt/dispatch 审计接口未放宽。静态工件不自行签 root release。

FULL reader 原业务函数仅 `Subject.json` 和 compile集合映射具名改变，新增函数及这两处实现与已接受 PREFIX r9 精确相同；资源 helper 仅固定原路径。5 owner 精确pretty、原23命令/order派生345路径、hardlink两路径及精确78354039B journal/sourceSHA限制复用，未从结果选择 schema，也未改变 FULL proof/consume/PG 判定。已读22原控制及9最终引用控制的代码/结果，控制为隔离 guard/分支证据，不作 FULL 通过证据。

## Reserve 与已知观察

每 lane 12项原 core 精确复用，加完整10项 postrun，共22项；现存容量样本逐项大小/独立inode/分配实核，23个生命周期采样及761个自身xattr模板实核。`C=max(B,A,D)`，`R=168787968+C`，不相加三观察、不叠加旧I12费用、不扣成增量或沿用旧总额floor；已物化 journal/旧audit不重复计费。容量placeholder仅用于费用，不能供reader正例。

| lane | B | A | D=C | R |
|---|---:|---:|---:|---:|
| FULL1 | 16251767 | 16277504 | 16293888 | 185081856 |
| FULL2 | 16251767 | 16277504 | 16285696 | 185073664 |

`AUDIT03-OBSERVATION-RECONCILIATION.json`5803B，SHA256 `50d2297e9a8fab5d7de622aaf10f203e432d84f1bcb3ca1ed8923475ba22aef2` 的输入及算式已核。PREFIX D5853184为含并发噪声的整段free减少；B/A仅覆盖8个audit输出。两 FULL 自身C已高于该已知观察，因此无数值/recipe/pin变更，无PREFIX差额叠加或因果扣除；仍不保证未来空间充分。

source750/closure46继续绑定已接受 F07 v3，aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`；本次未重开资格。两 FULL 的 UPSTREAM/ROOT-RELEASE/RESERVE-ADMISSION/AUDIT-DISPATCH/run/audit/attempt均未实例化。未来 terminal 后按原合同用实际不可变输入、root dispatch 和原完整73项加schema/supplemental/I12独立审计；当前费用shape不替代它们。
