# B1 A-W1R 用户授权与执行账 — 2026-11-14

用户在协调者提交 A-W1R 具体申请并询问是否批准修订及一次新完整有限控制后，明确回复：“我授权按照 Oracle 的进行修订”。本授权承接所提交的 `docs/reviews/v25-m1-b1-w1-release-amendment-proposal-2026-11-13.md` 全部边界，选择 A-W1R，不实施另一条 VFI-1 冻结 verifier 改造路线。历史提案的 NOT AUTHORIZED 是当时状态，保留原文；本记录为后续授权。

获准：三既定源码/test路径中 requests/coverage 的具名早释放、同步 exact inverse/故障语义及有界控制；新source/closure/689/insert-only/三函数/B1Inputs/R4/recipe/admission资格；所有前置实际接受后最多一次新完整有限控制（child启动即耗尽、retries=0、失败停止）。预算、FDS-1、recorder、冻结验证器、Q条件及完整生产验收不变。旧失败/原机会已耗尽记录保留。没有授权额外 full、生产 prefix/FULL、PG/provider 或任何降低验收的变更。

当前worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。原计划/受保护输入不改，进度仅追加独立记录。本文件不是新增Git milestone；原里程碑提交条件未达到。

执行分三项，后项按前项实证解锁：

- [x] W1R-I：三路径修订、有界控制与精确inverse交付。协调者已读完整123行diff和65行inverse，直接核生产/finite早释放及expected保留。独立流式核1113项索引、13项seal（含负控symlink的lstat/readlink与mode），六条实际terminal/argv/结果对应：lifetime/glue/phase/W1R/scope均exit0；invalidCLI实际1为预期。封存索引首次exit1及修正保留。三源码最终pins与HANDOFF一致，三函数pins不变；未启动完整producer。交付 `prompt-exports/v25-m1-b1-w1r-20261114-01/HANDOFF.md`；SEAL绑定索引SHA `7bbc7a9229c8f8d5f9a33cae52c8b47d48034266b2a62542ea70800b8df22c10`。定向审读接受W1R-I，解锁W1R-II资格重建，未授准入。
- [ ] W1R-II：协调者定向审读、独立源范围核验、新候选qualification和recipe。Done when：source/closure/689/insert-only/三函数、同批准binding的B1Inputs capture/check、bounded R4实证闭合，FDS-1实际pins与资格准确；不复用旧admission。
- [ ] W1R-III：协调者准入后一次full finite与独立审计。Done when：唯一结果、resource/monitor/cleanup/source/19events/完整业务谓词分别真实记录；任何失败停止，无重跑。仅finite成功不解锁I3/Q，production reserve保持独立义务。

状态：W1R-I已完成且root定向审读接受，W1R-II解锁；新增full child启动次数0。资格冻结后不再修改本文件，后续追加独立receipt。DP2 BLOCKED / I3 LOCKED / Q=false / production reserve UNKNOWN。
