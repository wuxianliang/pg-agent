# B1 收尾计划现状调查 — 2026-11-23

本轮范围：只读调查、Oracle 规划/评审、新增计划及本调查。未运行测试、编译、fixture、PG、provider；未清理、修改产品/测试源码或执行 git 写操作。本文不是启动授权或验收回执。

## 1. 当前实测基线

- worktree：`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`；分支 `v25/m1-b1-closeout-2026-11-15`。
- HEAD：`9f39dcda53e7a8944279ced86a1204f74e8954c6`。git status 无 tracked 修改、无暂存，另有 1319 个未跟踪文件；不等于工作区全空。
- 2026-11-23T08:06:33Z，按旧 `SOURCE-FREEZE.json` 逐文件重算 SHA-256、核查清单的 st_* 字段并比较读取前后 stat：tracked 2155/2155（295081962 B）、active_drafts 103/103（6688317 B）均无差异。
- 同次 free=11299332096 B；距 18 GiB=19327352832 B 差 8028020736 B。空间持续变化，此数不是未来准入回执。
- `index.lock` 不存在；233 锁已在先前用户授权后释放，不得继续报告 HELD 或自动重建。
- 本轮没有重验全部434直接外部文件、9890缓存文件或全部package metadata。它们最近一次完整冻结复验由 `POST-ORACLE-FREEZE-VERIFICATION.json` 记录，不能转称本轮实测。
- 旧根停止原文及 retained PG `/private/tmp/v25-m0-pg-9vt2qfhf` 原位保留；本轮没有操作这些对象。

## 2. 采用的诊断事实及直接抽核

外部证据根：`/Users/wxl/Projects/pg-agent-v25-backup-20261122/B1-DIAGNOSTIC-20261123T071012Z/`。

已读取 `DIAGNOSTIC-REPORT.md`、`ORACLE-RECONCILIATION.md`、`DIAGNOSTIC-SUMMARY.json`、`POST-ORACLE-FREEZE-VERIFICATION.json`，并抽核原 `A2-SUMMARY.json`、`A3-SUMMARY.json` 与 F03 stderr。

| 范围 | 已有真实证据 | 不证明什么 |
|---|---|---|
| B1 公开差分 | 6633 完整响应一致；RESOURCE.004 另计1个诊断 | 不证明607义务/6679断言、正式全链通过 |
| A2/A3 | 224813/762 响应、原比较器零差异 | A3 独立锁对控制未执行；不替代 sealed prior |
| native | 19 B1 + 3 normalization 通过 | 零测试或条件早返不算覆盖 |
| PG18 | 原 SQL、自检、8组安装/激活/启动/reader 已执行 | 未经正式 AdmittedFixture，不是435 DB/clock及24672 wire验收 |
| Guardian | 20条命令在启动磁盘门前拒绝 | 是 NOT_REACHED，不是20项产品缺陷 |

276命令的247个exit0不是247项合同通过。`DIAGNOSTIC-SUMMARY.json` 使用较早末次空间11254149120 B；`POST-ORACLE-FREEZE-VERIFICATION.json` 后测11310530560 B、诊断资产分配2759335936 B，两份按各自时刻保留，不混成同次观测。F08排除 not_executed、零测试与早返项，不修改原始记录。

## 3. 对照当前源码后的判断

以下源码行号均基于本轮未修改的HEAD `9f39dcda53e7a8944279ced86a1204f74e8954c6`；未来修复应按符号和新candidate pin定位，不能把旧行号当新来源身份。

1. **F01 复用既有接口。** `m1_b1_identity.py:98–268` 已有严格 ExternalBinding：绑定文件必须在当前ROOT/prompt-exports；确切六键；previous/current device非同值且所有行统一epoch；历史pin推导；非device不得变；uid/gid/xattrs、restore chain、exact package set/readset均核。1443 transition行的device-only诊断不能替代完整packages。先实际调用现有验证器，不造新device映射、不改旧catalog/transition。
2. **F02 已有当前候选适配器。** `m1_b1_regression.py:487–578` 的 `run_prior`/`run_a4` 保留旧比较器与旧validator；prior还有锁对、再生/漂移/host mutation控制。旧A2/A4 closed-set静态入口拒绝活B1文件集不直接成为当前产品缺陷，不通过放宽旧集合消除。
3. **F03 目前先违反loader前置。** `test_b1_helper_identity.py:246–251` 在新synthetic_session之后直接调真实 `finish_protocol`；`observe_main` 在 `m1_b1_helper_identity.py:457` 先核 `v24.load` SourceLoader，故实测先报 `b1_helper_final_project_loader`，而测试期望 `b1_helper_final_main_source`。需一个由真实SourceLoader/capture路径产生的正向main见证，再做单变量负向。合成session的注入main_observer不是生产main正向见证；绑定文件uid负向也不是F03。
4. **F06 环境注入已有机制，尚待端到端。** `m1_b1_fixture.py:39–118` 已使用 `UV_PROJECT_ENVIRONMENT=sys.prefix`、原 `uv run python ... --server-helper`、原sandbox与original setup scope，并核pre/main/endpoint/final identity。显式解释器PG诊断不替代这条链。先记录真实worker/uv的sys.executable、prefix、orig_argv、模块origin及批准closure的相等性；不先假定只需换解释器或补环境变量。
5. **A4 是正式必经。** `m1_b1_suite.py:413–455` 为 cases/native/mutant → sealed prior → sealed A4 → resolutions/完整命令与义务检查。`--diagnostic-stop-after-prior` 是full模式专用，产生278命令诊断收据并抛Unverified；exit2不是FULL通过。`run_a4`明确要求24672 numeric与27 detector。完整435 DB/clock仍按原合同，不以reader smoke代替。
6. **ROOT286/287 是独立未采用资格工具链。** 原 `CURRENT-COORDINATION-STATE-04.md` 与 `CONTINUATION-WORKITEMS-03.md` 顶部仍描述停止时刻，不覆盖当前HEAD/锁状态。`ROOT-CODE-COLLECTOR-PRODUCER-SUCCESSOR-DISPOSITION-287.json` 规定真正CODE collector、H|cat实pipe、两次actual wait、Native依赖真替换及原七actor/32source/64物理/8MiB wholeSTATE等守卫。实际286目录只有审计输入及6个src草稿（bootstrap两版/runtime两版/representation/collector），无完整sealed采用结果；本轮仅读草稿，不证明接口完备或行为等价。差分chunk64与该物理闭包64无关。
7. **资源门不能以局部诊断通过代替。** guardian最低13GiB=13958643712 B；原外围门15358841088 B及用户18GiB目标也适用。formal scratch按execution_plan为6GiB=6442450944 B；诊断runner所谓5.5GiB abort仅末次测量、未自动验证，二者不可混用。E11 lifetime与owned/inner sampled RSS分别依有效4GiB修约，保持各自域和比较方向。

## 4. 规划须裁决的问题

- 在空间不足时，先完成小体积的严格绑定、helper正负向和环境只读证明；仅资源依赖的分支阻塞，是否可作为避免全链等待的固定顺序？
- ROOT286/287应如何限定一次完整候选交付与真实资格，既不绕开原wrapper/authority合同，也不继续无界逐片静态签收？
- 新设计应将输入身份、运行资格、业务比较、资源/清理、独立验收分开记账；什么具体证据才允许改变各状态？
- 明确空间无合规来源时的外部阻塞；避免再次无界扫描53待核或删protected数据。保留后续真实测试目标，但本计划不授予删除或启动权限。
- 如何按依赖继续独立测试、统一分类归因、限制每轮修复次数，并保留fresh PREFIX→FULL1→FULL2及最终独立验收？

历史 B1 UNVERIFIED / M1 INCOMPLETE；FULL1 FAILED不被组件诊断覆盖。计划阶段不发出新的B1 PASS或M1 COMPLETE。
