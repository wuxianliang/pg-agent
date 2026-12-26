# v25 M1/B1 r18h — canonical repair candidate and fixed-reader size blocker

2026-11-20。**B1 UNVERIFIED；M1 INCOMPLETE；HOLD_FRESH_RELEASE。** 本次完成可审阅的编码修复候选和私有预览，发现并确认另一个必经 reader size blocker，因此没有创建正式新 lane、seal、reserve adoption、签署、PREPARE、root release 或启动。没有修改旧 RUN/reader/source/regression，没有暂存、commit 或 push。

工作树 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`，分支 `v25/m1-b1-closeout-2026-11-15`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。

B=`prompt-exports/v25-r18g-e11-rss4-build-20261119-01`；REV=`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions`；A=`REV/r18g-e11-rss4-prefix-release-01`；P=`B/PREFIX-RENDER-REVIEW-R18H-01`；T=`REV/r18h-canonical-prefix-release-01`（仍不存在）。

## 已核对的旧事实与固定输入

- 753 个 source 文件逐项 size/hash 与 QG2 `CANDIDATE-SOURCE.json` 一致，aggregate `9b0680dd6f2270e04bac869a6b14114b3c98e097e01dbf856f725e7ed7c91b15`。
- frozen regression SHA `7fc46402d4dc4d8e198e304b60edd405e151b734818960731c0f0861dba48ad8`；current device=16777229。
- QG2 source acceptance SHA `bc8618665e69f4dc674ddd5ff319af0372f9b43f8440556f03be099cd8913b3c`；QD device acceptance SHA `1e1ff71e5cbead254e4925cc493fe74f7a5554d1d70a7a9db46377714d837a38`。
- r18g completion SHA `964a45aed26288514f8e497ae1676247a03de19d818a606b71042ac574086927`，仍是诊断 exit2/reason `b1_a2_memory_prefix_stop`，PG_owner RETURNED_UNUSED；不是 B1 PASS。只读进程快照没有匹配 runtime 进程，不用后来ps替代原cleanup验收。
- 旧 binder 实际 exit2 仍只有 canonical refusal；没有重新执行 binder 或 resource auditor，也不改该历史错误。

## producer 修复候选与独立审阅

原 producer `A/lanes/prefix/ROOT-OWNED-VALIDATION.py:190–194` 使用 pretty JSON；固定 reader `A/prefix/prefix-reader-r18g.py:222–234` 要求 `common.canonical(value)+LF`。

`B/PREFIX-CANONICAL-PRODUCER-V3.py` 从实际 producer SHA `69b9d620558b6a481d4defc8573ff128612c3e05b27d25cdfd645e8f6102b225` 派生，唯一改动为 L191：

```python
json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False)+'\n'
```

并显式 UTF-8 encode。所有非raw owner JSON 统一修复，raw/O_EXCL/O_NOFOLLOW/fsync、failure/terminal guard 保留。V3 SHA `88be8482288eb687cc2cb1ae8d768d822ce79421a3b46340a4480be61959bc62`。**V3本体嵌入旧consumed路径且顶层有owner_entry，不得执行/import。** V1漏allow_nan=False、V2基于private preview06而非actual；均保留，不作为最终基线。

新 renderer `B/PREFIX-RENDERER-R18H-V1.py` SHA `2ce3cef9224c5d8de2e26ec9bfd07a7f08fe71558921c0e907b34dc189c85371` 只增加新target、诚实r18g retry原因和上述编码转换。实际 private preview exit0，28files/468263B；生成validator SHA `7e60057e56b301b3144786da4c6b19604d1df6f434b7c74cb267613f7254f06c`。完整reader仍为原 SHA `d70064420dd3c981918c487e264da87d2a263255c6676292a0c4e0facc2a8bd6`；reserve_pending=true，所有发布权限false。

独立RepoPrompt pair session `7F698CD6-0926-4239-9380-5E29ED607960` 已完成：

- `B/PREFIX-CANONICAL-PRODUCER-V3-INDEPENDENT-REVIEW-01.md`：限定编码修复/unsigned preview通过，执行HOLD。
- **必须同时读** `B/PREFIX-CANONICAL-PRODUCER-V3-INDEPENDENT-REVIEW-ADDENDUM-01.md`：确认新size blocker，纠正前报告漏核64MiB上限；原报告保留。

Oracle两路静态review均完成，逐项claim/source/evidence/disposition在 `B/R18H-ORACLE-RECONCILIATION-01.md`；完整export在 `B/R18H-ORACLE-REVIEW-EXPORT-01.md`。有些建议已补控制，有些扩大reader标签/包内控制pin的建议被有据拒绝。Oracle不是运行接受记录。

## 实际执行的限定检查

全部使用 approved `/Users/wxl/Projects/pg-agent/.venv/bin/python -I -B` 和清洁有限environment，exit0；不运行provider/PG/真实owner，也不导入并执行production main。

| 工件（B下） | 结果与边界 |
|---|---|
| `PREFIX-CANONICAL-CONTROLS-V3-RESULT-01.json` | 36 checks：exact actual单行/其他AST、Unicode/float、非有限值/不可序列化、raw/exclusive、open/fsync失败；reader JSON方法capture/mock与strict替身局限明确 |
| `PREFIX-R18H-TERMINAL-CONTROLS-RESULT-01.json` | 首次15checks/6 synthetic cases，保留 |
| `PREFIX-R18H-TERMINAL-CONTROLS-RESULT-02.json` | 扩展23checks/10 cases：新增completion open/write/fsync/close异常均exit1和failure sidecar，部分/完整completion可能留存；无后续logger IO。不得凭文件存在认成功 |
| `PREFIX-R18H-PACKAGE-CONTROLS-RESULT-01.json` | 36checks/118pin checks；新target JSON/embedded Python闭包，reader/预算/source/env键数/retry/false权限；非完整运行准入 |
| `PREFIX-R18H-ADDITIONAL-CONTROLS-RESULT-01.json` | 8checks：完整validator/PREPARE/launcher AST除编码/新路径/另行核验的新包pins外一致；真实strict_json+require函数体、duplicate/nonfinite拒绝、lone surrogate open前拒绝 |
| `R18G-READONLY-FORMAT-AND-BUDGET-RESULT-01.json` | 只读1517files/7JSONL/478516rows，parse failures[]；7个非canonical均old owner JSON。所有actual owner对象在内存经新编码再real strict/canonical相等，未重写原件；raw expected payload只hash |

旧56项全路由控制没有重跑；上述计数有覆盖交集，不相加冒充独立业务case总数。扫描用setsid/new-session、DEVNULL脱离前台，launcher即返；已有终端execution receipt已收齐。原reader/binder/resource/runtime gates仍未运行。SOURCE/reader/旧RUN保持。

## 新发现：当前固定文档不能通过固定reader的64MiB预算

实际文件 `A/lanes/prefix/run-01/guardian/batch/journal-case-set.json`：

| 项目 | 数值 |
|---|---|
| bytes | 78354039 |
| SHA256 | `e972fcef306ab6afcf12ef8c97abaf8a4f64bb164fe21cf37bc71b3dc926ac6c` |
| canonical+LF | true |
| fixed `MAX_JSON_BYTES`（reader L43） | 67108864 |
| excess | 11245175 |

Binder V1 L233 contract明确required supplemental/v1/production。其early loop L257–258没有supplemental；后续L265 `schema.run()`进入reader L1232 `_check_supplemental` → L1018 `_supp_manifest` → L971 production无条件 `state.json(journal-case-set.json)` → L227 `_read(max_bytes=MAX_JSON_BYTES)` → L208累计read_budget拒绝。timing ABSENT的deferred在此之后，不能跳过大文档。read_budget会记入supplemental FAIL/REJECTED exit2；binder最终顶层可能为schema_rejected。**这是实际size+原调用链的静态证明，不是新一次binder已报告的错误。** 更早predicate可能先拒绝，但不消除此独立阻塞。

root进一步定位到生成源，证明不能靠canonical整理或无损裁剪解决：

- `v25/harness/m1_a3_contracts.py:267–286` 从固定 `v25/tests/fixtures/m1_a3_cases.json` load完整document，按a3_build_profile的fixture SHA核验，写同一document。
- `v25/harness/m1_b1_phase_facts.py:567–574` 对产物与该固定fixture执行 `typed_equal(document,pinned)`，并要求762 cases/requests。
- QG2 source manifest该fixture row就是 **78354039 B / e972fcef…**，`v25/gate/a3_build_profile.json` 的 `journal_cases_sha256`同hash；root本次753source逐项核验已覆盖它。它与实际RUN字节相同。
- 在source/fixture、typed_equal及canonical协议不变的条件下，成功的新producer仍须产出同一78354039B文档。删除字段、截断/分片、压缩或替换投影会改变现有语义/格式/pin链，不能冒称无损修复。

## 方案与当前停止边界

1. 保留V3/P、所有旧失败和新检查，**不发布fresh lane**。当前source+fixture+完整reader预算不能同时满足；再次花一小时跑prefix不能修掉这个确定的不兼容。
2. 下一步可以先做只读设计比较：新版本严格流式文档验证接口（固定原payload完整SHA、重复键/严格JSON/canonical、762 cases/ids及全部原语义、bounded memory与总字节明确）；或显式单路径有限read-budget修约。两者都改变现有reader消费契约，必须另行明确授权和qualification，保留原版本；本次没有实施或批准。
3. 不自动把MAX_JSON_BYTES从64MiB调到80/128/512MiB，不切synthetic/关supplemental，不改fixture/source，不用新sidecar替代原文档，不扩大generic parser预算。当前唯一明确guard修约仍是E11 RSS2→4GiB。
4. 容量独立阻塞：最初只读free=9377898496B（约8.73GiB）；PREFIX F14142492672，短4764594176B；FULL1 F16437383168，短7059484672B。最终实测见checkpoint。释放空间也不能消除size blocker；不得删未授权Chrome cache/源码/fixture/archive或降低F。
5. 只有reader接口问题明确裁定并完成资格、足够容量、新reserve独立/root采纳、新包final review+签署/root release等全部到位后，才可能一次PREPARE和detached PREFIX。之后仍须完整原reader/binder/resource及独立/root predecessor验收，再推进FULL1/FULL2。当前不提交。

新的restart prompt位于 `docs/reviews/v25-m1-b1-r18h-next-session-prompt-2026-11-20.md`；private checkpoint包含本次固定输入、交付/控制/review pins与未完成事项。不能将限定工具PASS写成B1/M1完成。
