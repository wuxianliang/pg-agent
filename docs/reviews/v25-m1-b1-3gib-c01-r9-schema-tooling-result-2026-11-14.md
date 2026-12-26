# C01 r9 具名五项审计工具修正交付 — 2026-11-14

状态：**不可变静态 delta 待独立/root接受**。实施者未执行实际 audit-03、生产/PG/provider/FULL；无源码/Git写。Oracle双路已完整读至 End of Oracle group，按 root 同日 prefix-schema-oracle-reconciliation 裁决实施。

工件根：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r9-schema-five/`。source750/closure46及v3资格复用，aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`；最终逐文件核750项size/SHA仍exact。

| 最终入口 | bytes | SHA256 |
|---|---:|---|
| R9-DELTA-SEAL.json |1008|078855d41b78c1bb9e1da866b633b9d3eb0abe4407f36e95f133e6e046a6a988|
| PREFIX-DELTA-SEAL-v2.json |2179|6e6fd22ed44497721ca26b6a47be14e287a5030be2d071a1f29ce72b657d3adf|
| PREFIX-INDEX-v2.json |21736|e3fb21addf5cc8325b1ea8c04bf35c9f3623ea485baf0683bfc5d67fc09adc93|
| prefix-ACTUAL-AUDIT-COMMAND.json |35281|60731f0fce719fa26fb141bb0bafcad5acdcfe94d7f67e6e79c4b5a2b020064b|
| FULL-INDEX.json |18300|5bb5f47012a449430000895ae675d7449036c880778ab109fc41e63fc46163ea|
| FULL-OVERLA2.json |10215|ccedfaf26cc1492a31498d22d616c91f95b14656d582a804e6e4244846639f1c|
| RESERVE.json |51809|97c54effbe6cabde8c7cfa4f941126eaf8d28a2d34cbf6a46c2870632521a999|

具名变更：五owner相对路径仅接受各lane冻结writer的原pretty，其他仍strict/canonical+LF；compile从绑定23row及expectation依原规则派生完整sorted路径set（本次345），补322capture并保持request `.partial`双路径/hardlink关联；仅journal入口按source750原row精确78354039B/SHA e972fcef306ab6afcf12ef8c97abaf8a4f64bb164fe21cf37bc71b3dc926ac6c读取。普通JSON仍64MiB。binder同规则独立发现输入，不按actual evidence清单放行。原业务/proof/false字段不改。

P1–P5只读结果见`P1-P5-READONLY.json`：23expectation均canonical；322原件沿原private=false capture政策验证，不新增mode门；7owner JSON与当前Python原pretty精确相等；两reader相关原函数AST同构。prefix原writer/launch完全不改。FULL各自新owner仅三处reserve exact断言变化，原serializer/同PID尾段/资源/生命周期/清理AST相等；`FULL-RESERVE-MAPPING-PROOF.json`保留证据。`loop_source/loop_sha256`已在最终launch-v2恢复原历史值；旧误生成版本保留，不作为active输入。

实际控制命令均为仓库根`python3 -B <工件根>/<script>`：`TEST-MAPPINGS.py`46项、`TEST-HARDLINK.py`真实inode正负、`TEST-AUDIT-CHAIN.py`4项、`TEST-FULL-OVERLAY.py`22项、`TEST-FULL-FINAL-REFS.py`9项，driver均实际0；18项计费正负控制driver0另存`RESERVE-CONTROLS.json`。逐项3/2标注为函数accept/reject分支语义，非独立子进程exit。后续权限副本byte-exact，不重复控制。准确argv/exits及失败生成attempt见`EXECUTIONS.json`：初版REITEMIZE actual1/KeyError lanes保留，v2 actual0。旧r6/r7/r8及audit01/02失败/raw不覆盖。

journal两实际reader入口串行读取，ru_maxrss为Darwin **bytes**：prefix482508800、后续FULL入口进程累计peak561299456；每次仅保留一个journal decoded cache，释放raw/reencoding。仅informational，无宿主门，不修改3GiB生产域。

| lane | B生命周期逻辑最大 | A生命周期unique-inode allocated最大 | D最大非负free减少观察 | C=max(B,A,D) | payload | R |
|---|---:|---:|---:|---:|---:|---:|
| prefix postrun |3220210|3244032|3252224|3252224|0|3252224|
| FULL1 future |16251767|16277504|16293888|16293888|168787968|185081856|
| FULL2 future |16251767|16277504|16285696|16285696|168787968|185073664|

逐对象及生命周期样本、各lane自有形状/完整xattr模板见`RESERVE.json`及对应`*-OUTPUT-SHAPES.json`。prefix完整10个新postrun对象计费；已物化journal、audit02及baseline不再收费。FULL原12行exact复用，受影响输出按各自形状重计，I12不重复另加。B/A/D不求和，不采用旧R floor；经验/xattr保证限制不变。FULL最终overlay路径与cost-only I12形状路径JSON编码等长，成本等价在9项最终引用控制中实核；shape不是实际证据。

8个0644 staging脚本由shell heredoc默认umask误建；旧seal/原件未chmod，已按root要求创建byte-exact0600副本，见`PRIVATE-MODE-FORWARD-COPIES.json`。FULL控制脚本同类副本见`FULL-CONTROL-MODE-COPY.json`。所有active脚本/工件实测0600，新私有目录0700。该问题未触祖先mode；此前祖先恢复域未再修改。

独立审计者先核prefix v2，然后从仓库根执行写前准入（实施者未运行）：

```sh
python3 -B prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r9-schema-five/POSTRUN-SPACE-private.py --inventory-sha256 97c54effbe6cabde8c7cfa4f941126eaf8d28a2d34cbf6a46c2870632521a999 --lane prefix --phase admit
```

该工具实测F_post并要求F_post−3252224>=0，O_EXCL写独立`postrun-prefix-01/POSTRUN-ADMISSION.json`，不创建audit03。实际审计exact argv/cwd/env从`prefix-ACTUAL-AUDIT-COMMAND.json`读取（保持原interpreter/flags/closure/dispatch，目标原lane fresh audit-03）：

```sh
python3 -B -c 'import json,os,sys; v=json.load(open(sys.argv[1])); os.chdir(v["cwd"]); os.execve(v["actual_argv"][0],v["actual_argv"],v["environment"])' prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r9-schema-five/prefix-ACTUAL-AUDIT-COMMAND.json
```

完成后同一space命令仅把`--phase admit`改`--phase actual`，独立写事后观察，与写前准入分离，不自capture。上述运行由独立审计者执行，不以本报告代替授权/接受。

FULL实际接口在`FULL-INDEX.json`：`full{1,2}-CALLER-COMMAND-final.json`、`full{1,2}-PREFLIGHT-COMMAND.json`、`full{1,2}-AUDIT-COMMAND-final.json`。caller/helper/owner/prepare/recipe/increment已按active FULL-OVERLA2反向闭合；UPSTREAM/root lane release的i12_overlay相同；predecessor_audit在UPSTREAM/lane release/generated ROOT-RELEASE同值，lane release要求predecessor_independently_accepted=true。原runtime SHA占位符只能在原阶段由root实例化；prefix独立/root接受前未生成FULL输入。

无环：writerbytes→capture→reader→entry→wrapper→原bootstrap命令→index/seal；reserve形状→inventory→写前准入；事后观察只单向引用准入。原失败历史分开保留，未自授root接受。剩余：独立delta审查、实际audit03及原72义务/root裁决；FULL仍锁定。
