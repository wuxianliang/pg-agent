# v25 M1/B1 r18h — restart prompt after canonical repair / reader-budget blocker

2026-11-20。**B1 UNVERIFIED；M1 INCOMPLETE；HOLD_FRESH_RELEASE。** 编码修复已形成可审阅候选和私有预览，发现另一个必经reader总JSON读预算冲突，停止于报告和方案。未创建正式r18h目标、seal、reserve采用、签署、PREPARE、ROOT-RELEASE或launch；未启动FULL1。未暂存/提交/push。

## 可直接粘贴的接续说明

```text
继续v25 M1/B1。先读：
1. docs/investigations/v25-m1-b1-r18h-canonical-repair-reader-budget-blocker-2026-11-20.md
2. prompt-exports/v25-r18g-e11-rss4-build-20261119-01/PREFIX-CANONICAL-PRODUCER-V3-INDEPENDENT-REVIEW-01.md
3. 同目录 PREFIX-CANONICAL-PRODUCER-V3-INDEPENDENT-REVIEW-ADDENDUM-01.md（必须同时读，纠正前报告漏核64MiB预算）
4. 同目录 R18H-ORACLE-RECONCILIATION-01.md
5. 同目录 R18G-READONLY-FORMAT-AND-BUDGET-RESULT-01.json / EXECUTION-01.json
6. 同目录 R18H-FINAL-OBSERVATION-01.json / R18H-CLOSEOUT-CHECKPOINT-01.json
7. docs/reviews/v25-m1-b1-r18g-next-session-prompt-2026-11-20.md（旧路线背景；不得直接按旧step3启动新lane）

工作树：/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d
分支：v25/m1-b1-closeout-2026-11-15
HEAD：324ca7396b7f72ce5de8555766162bed618a630f
B=prompt-exports/v25-r18g-e11-rss4-build-20261119-01
REV=prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions
A=REV/r18g-e11-rss4-prefix-release-01（consumed，全部保留）
P=B/PREFIX-RENDER-REVIEW-R18H-01（私有、unsigned、reserve_pending=true，不能执行）
T=REV/r18h-canonical-prefix-release-01（正式目标仍不存在）

固定source753/aggregate9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15，本轮逐项size/hash全匹配QG2。regression固定SHA7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8，不得修改。source acceptance bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c，current device29/QD receipt1e1ff71e5cbead254e4925cc493fe74f7a5554d1d70a7a9db46377714d837a38。

已完成：
- 实际r18g producer69b9d620...225的put() pretty JSON根因确认。
- B/PREFIX-CANONICAL-PRODUCER-V3.py仅编码一行修复，SHA88be8482288eb687cc2cb1ae8d768d822ce79421a3b46340a4480be61959bc62；基于actual，UTF8/ensure_ascii=False/sorted compact/allow_nan=False+LF。V1漏allow_nan，V2误用private preview06基线，全部保留。
- V3仍嵌旧consumed路径、顶层owner_entry，严禁运行/import。新renderer B/PREFIX-RENDERER-R18H-V1.py SHA2ce3cef9224c5d8de2e26ec9bfd07a7f08fe71558921c0e907b34dc189c85371重绑新路径，诚实retry_of=r18g.../lanes/prefix/run-01，reason producer canonical-output/schema refusal。
- 实际private preview28files/468263B，原reader完整d70064420dd3c981918c487e264da87d2a263255c6676292a0c4e0facc2a8bd6不变，无authority。
- 36encoder、23terminal（扩展自保留的15项）、36package/118pin、8additional scoped checks全部实际exit0，approved Python-I-B/清洁有限env，无真实provider/PG/owner。不得相加冒充业务case总数；没有完整schema/runtime接受。
- 只读1517文件/7JSONL478516行，parse failures[]；只有7个旧owner JSON noncanonical；expected raw业务payload只hash。旧RUN不改。
- 独立pair报告+ADDENDUM已完成；Oracle两路完成、已逐项reconcile。所有children已收口，detached scan有exit0终端receipt，最终匹配runtime/scan进程快照为空。

必须先解决的新硬阻塞：
- A/lanes/prefix/run-01/guardian/batch/journal-case-set.json =78354039B，SHAe972fcef306ab6afcf12ef8c97abaf8a4f64bb164fe21cf37bc71b3dc926ac6c，已经canonical+LF。
- 固定reader MAX_JSON_BYTES=67108864（64MiB），超11245175B；_supp_manifest:971 production必读该文件，Subject.json:227->_read:208累计size拒绝。binderearlyloop尚不含supplemental，后续schema.run才记录supplemental FAIL/REJECTED exit2；顶层可能schema_rejected。这是静态原始调用链+实测size证明，没重跑binder。旧binder实际错误仍只是completion canonical refusal。
- sourcefixture v25/tests/fixtures/m1_a3_cases.json本身也是78354039/e972...；a3_build_profile固定同SHA。m1_a3_contracts.py:267-286完整load并输出该document；m1_b1_phase_facts.py:567-574要求typed_equal(document,pinned)和762cases。因此源码/fixture/reader契约不变时不能靠裁剪/重编码让它低于64MiB。新lane不能带着已知不兼容盲跑。
- 当前只授权E11 RSS2→4GiB，不授权调大reader上限、借512MiBpayload预算、关supplemental、切synthetic、改fixture/source或用投影sidecar绕过原文档。

容量也是独立阻塞：最终02:25:14Z free9356566528B；PREFIX F14142492672，短4785926144B；FULL1 F16437383168，短7080816640B。这是快照不是新准入。不得降低F；外部Chrome cache未获批准，不得清理；不要删source/fixture/archive/旧RUN。即使释放空间也仍有reader预算阻塞。

继续顺序：
1. 只读核对checkpoint、关键pins、当前source/device/free和quiescence，不重复旧控制/归档/consumed lane。
2. 在用户既有授权内仅做reader接口方案研究：比较固定完整payload hash/strict JSON/canonical/762cases与全部原语义的bounded streaming接口，或明确单路径有限read-budget修约。两者改变reader消费契约，必须先明确授权并设计新的qualification/review，不得自动改MAX_JSON_BYTES。本轮尚未获此授权，也未证明某个新方案安全。若边界无法保持，停在报告和方案。
3. 只有该问题明确裁定、必要新资格/独立review/root采用、容量足够后，才能生成新版本renderer/preview、fresh reserve/accounting。不得把当前P的限定review当未来改包的final review；全部旧版本/失败保留。
4. 再按source-qualified新prefix路线生成fresh seal/delta、独立final-package review、root DAG签署/release、一次PREPARE与setsid/DEVNULL启动。原current-device/source receipt仅各自范围有效，不能转成prefix PASS；不得复用已消耗r18g机会。
5. 新prefix结束后完整原reader/binderV1/resourceV2及独立/root predecessor审计；schema exit3/supplemental/resource单项PASS均不是B1 PASS。工具因新版本路径/pins而需新版本时保留原工具，不原位重写。
6. 仅实际prefix predecessor+FULL1 forward/reserve/root采用+容量足够才推进FULL1/FULL2。全部validator/独立验收/closure docs完成才按AGENTS逐路径commit/push。当前不要提交。

本session如仍未完成，留下新的restart prompt，明确实测/静态/候选/未完成项，不能把工具PASS写成B1/M1完成。
```

## 核心审查pins

| 文件（B下） | SHA256 |
|---|---|
| `PREFIX-CANONICAL-PRODUCER-V3-INDEPENDENT-REVIEW-01.md` | `826f38f3429b7f1c048fb24b057e54e65d54610b5c796f5696a98f8da93ae9bd` |
| `PREFIX-CANONICAL-PRODUCER-V3-INDEPENDENT-REVIEW-ADDENDUM-01.md` | `d12877bd6000f8d768dee55f5ae761ddb607944a3f2c3aafb59ecf64fae084f6` |
| `R18H-ORACLE-RECONCILIATION-01.md` | `19879df36cae1007454ef43062e2db4a9546a5fae7f4b805af1bc66b5cbe7cf5` |
| `R18G-READONLY-FORMAT-AND-BUDGET-RESULT-01.json` | `c3a4d54ca25d32e506a121816589a19e906d7a924d1b76c0df04a3e01836b9e5` |
| `R18G-READONLY-FORMAT-AND-BUDGET-EXECUTION-01.json` | `92ddef9b22d4821f60b9ba3d852ce63d2774f6e2d8ed097b5ad870af12da06dc` |

实际git index为空；四个既有tracked修改路径保持，未把未完成里程碑提交。RepoPrompt pair session `7F698CD6-0926-4239-9380-5E29ED607960` 在最终ADDENDUM后Completed；早期Codex-native V1探针也已Completed，不要假定它能通过RepoPrompt管理。所有历史r18g refs仍在旧restart文件，不在此重复改写。
