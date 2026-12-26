# v25 M1 当前保全锚点恢复 Result（2026-11-09）

状态：**本批恢复及pre-a1当前保全PASS；P0仍BLOCKED，M1 INCOMPLETE**。用户授权依Oracle裁决继续推进；落实[M1-ADJ-ANCHOR-RECOVERY-20261109及有界review收紧](v25-m1-anchor-recovery-adjudication-2026-11-09.md)，没有启动正式M1或产生里程碑验收。工作树未暂存、未提交、未推送。

## 1. Oracle reconciliation

续裁L2完成，L1因provider stream提前结束失败；随后**本批代码的一次有界review两lane均完成、均Approve with fixes**。已按证据逐项处置并重跑，没有重复review，也未将review双lane完成追认为最初续裁的共识。group `3D6F34A7-C193-4E8B-953B-5A9CD7C2E576`，完成句柄 `new-chat-oracle-2-A041D5`。

| 私有导出 | SHA-256 |
|---|---|
| oracle-plan-2026-11-09-093609-new-chat-88316c-6173.md | 71ef905b1af6f8506fcb3874af842d6b51960c40a3a9f4a09a3a644760af4ef0 |
| oracle-review-2026-11-09-094913-new-chat-88316c-2471.md | d3e46ea3df173559e62ef1b9f4c978d0e549b5ad33400feaa857640e028e7de3 |

导出保留于当前worktree的`prompt-exports/`；RepoPrompt返回主checkout逻辑路径，按当前worktree映射读取。它们是推理记录，不是执行证书。最初续裁全部实质主张对账见规范§5；本次review全部实质主张如下。

| 主张/发现 | 来源 | 实际核对与处置 | disposition |
|---|---|---|---|
| historical_exact强绑定、无fallback、无环境/latest选择；无P0级代码漏洞 | L1/L2 | 两原件SHA、34项原validator、32 source及各34日志已核；新profile只显式读取 | accepted |
| 精确原件恢复后无需新跑M4 | L1/L2 | 两槽均命中并恢复，新M4运行数=0；不将恢复说成新M4通过 | accepted |
| 首轮15/19属于旧候选，两处小改后必须重跑 | L1/L2 | 保留validation-01；修正最终以validation-02的15/47为准 | accepted |
| pre-a1阶段拒绝Rust，m1缺登记未验证；原19负控计数 | L1 | 旧候选源码/validation-01一致；最终更收紧为m1未启用，47负控 | accepted |
| profile/校验器/测试没有被候选aggregate覆盖 | L1条件推断及结论 | 原source_manifest.json的v25/**/*.py和v25/gate/*.json已覆盖；validation-01源列表三个path全部存在，不是实际漏hash | rejected |
| 应显式列CANDIDATE_FILES、记profile SHA/未提交状态 | L1 | 新清单显式hash三文件及三规范；最终report记profile_sha256/worktree_committed=false | accepted |
| 独立Result可能改变aggregate，写后须复核 | L1/L2 | 当前M0 manifest不含docs/reviews通配，显式清单也不含本Result；落盘后另作身份核对，不能只假设 | accepted |
| fresh_current无正例、缺运行来源映射，不宜放行 | L1 | 本批两槽均historical；删除fresh放行，显式anchor_source拒绝；将未来路线留具名修订及真实正控 | accepted |
| fresh来源负控假定历史摘要，搬移后日志绝对路径不一致 | L2 | 静态路径成立；关闭本批不需要的fresh路线，结构负控直接走原纯validator，无路径忽略开关 | accepted |
| 当前应补造一组fresh一致基线来启用该分支 | L2建议 | 选取L1更小实施范围；无真实fresh需求，本批不启用该来源，不能声称已测fresh | rejected |
| 未测试产品登记闭包及任意深度target误排除/symlink漏洞 | L1 | 删除整个未实测_product_phase；正式产品闭包归后续M1 manifest，不保留缺测放行 | accepted |
| 产品登记放锚点profile变第二份manifest/自指身份 | L1 | 当前m1_registration保留null，不能填值启用；m1_phase_not_enabled；后续具名原子接入真实M1身份层 | accepted |
| 可以保留分支但限排除root target并补闭包正反例 | L1替代方案 | 本批无正式Rust，不采纳扩大施工范围的替代；删除未证分支 | rejected |
| 原路径/id、权限、日志绑定/SKIP、profile形状/第二槽缺少负控 | L1 | 47负控包含两槽缺失/symlink/receipt/log损坏/0600/0700、原身份、v=True/extra/重复键/baseline、path逃逸、日志绑定/SKIP等 | accepted |
| 禁fresh后重复receipt/独立digest分支不可触达 | L1 | 删除冗余分支；两槽原路径/固定且不同的SHA已经强绑定，不能改成同份receipt | accepted |
| profile双读、dict公开入口的SHA与文件不一致 | L1 | 公开入口仅Path；内部_verify与测试使用同一raw bytes快照，report/profile身份一致；无dict生产入口 | accepted |
| 缺冻结源码不应当未验证 | L1 | _read默认缺源码FAIL，只有明确证据缺失UNVERIFIED；私有root缺源负控已执行 | accepted |
| 只查root权限，stat/open有缺口 | L1 | 检查槽位全部父目录0700；O_NOFOLLOW打开后fstat核普通文件/0600，两槽权限负控 | accepted |
| 首尾candidate读取失败可能丢Result/null==null伪通过 | L1/L2 | capture_identity受控；失败保留null及稳定码并FAIL；私有缺源root已实际落盘FAIL负控，不以null相等通过 | accepted |
| AssertionError压扁、首次身份读取在try外 | L1 | 新negative用稳定含case ID的ContractError；report另记failed_check，初末读取受控；不输出任意异常自由文本 | accepted |
| m4-1与slot-2反向映射易读错 | L1 | 保留首次排他保全路径/固定profile避免事后改证据；本Result§2列明映射，SHA控制身份 | accepted |
| PROFILE未使用 | L1 | 新测试CLI help引用PROFILE，仍要求显式参数，不作自动默认/fallback | accepted |
| root参数与导入ROOT混用 | L1 | 显式拒绝不同root上下文；仅当前绑定worktree支持，不伪称任意root验证 | accepted |
| receipt先解析再比摘要使损坏码不精确 | L1 | 先核原固定SHA，再解析；损坏bytes负控期望m4_receipt_digest | accepted |
| 搜索恢复过程不在diff，需要独立工件/命令/文件清单 | L1 | search.json及restoration.json完整记录根/9546候选/命中/排他原路径和副本每文件size/SHA；命令及范围见§2 | accepted |
| /tmp恢复副本可变，M1只依赖保全副本 | L1 | M1显式evidence_root指向私有originals；原M0仍读/tmp，未来消失不触发M1 fallback | accepted |
| 规范不回填，Result另存避免自改规范 | L1/L2 | 规范在最终测试前冻结，实际结果只写本文件/README/matrix/ledger/P0状态附录 | accepted |
| 静态review不能独立确认实测SHA/通过 | L1/L2 | 如实区分；执行证据由本次真实命令产生，下列哈希可复核；不称Oracle运行了测试 | accepted |

## 2. 搜索与精确恢复

范围：通过`git worktree list --porcelain`取得同仓库现存worktree，显式搜索当前/主项目/这些worktree的prompt-exports、两个已知历史tmp目录。12个去重root共枚举9546个JSON候选，`rg --files --hidden --no-ignore -g '*.json' <root>`；逐文件原bytes SHA，无重序列化匹配。不存在目录逐项记不存在；无不可访问项/读取错误，**不声称全盘不存在副本**。本批在第一轮有界搜索已找到全部所需原件，未扩大网络或无关私人目录。

主项目归档：`/Users/wxl/Projects/pg-agent/prompt-exports/v24-m4-acceptance-20261107T010738Z/`。

| 证明槽 | 归档原件 | 恢复的原目录 | M1私有副本 | 原SHA-256 |
|---|---|---|---|---|
| m4-1 | r0/acceptance-receipt.json | /private/tmp/v24-m4-verify-20261106T1 | originals/slot-2 | 49e62c21b6e7df9ecd5c87913bb5a823c01d8c319c2bb0167590f2a161b38b48 |
| m4-2 | fresh/acceptance-receipt.json | /private/tmp/v24-m4-fresh-20261107T011239Z | originals/slot-1 | 60c56002d41e14bae1224d3e45d0550c41ecf3e8fdb8a1f01a8ae3376d4b68da |

每份原件先经未改`verify_m4_receipt`核34项及当前32文件source map；各日志先核row SHA及原绝对目录绑定。恢复逐组件拒symlink、目录0700；`os.open(target, O_WRONLY|O_CREAT|O_EXCL|O_NOFOLLOW, 0600)`只新建文件，重新读取确认bytes相同。恢复两个receipt及68个日志，无覆盖。通过EvidenceStore另保全到当前worktree私有目录（文件0600，含fsync）；M1入口验证该副本，不依赖/tmp寿命。原receipt内路径/bytes不改写。

本批没有执行新M4、新provider或产品workspace；新建profile两来源均historical_exact。fresh替代与正式m1 phase未启用；不能用本批测试替代其正例。

## 3. 实跑与证据

私有证据根：`prompt-exports/v25-m1-anchor-recovery-20261109-01/`。

| 工件/命令 | 结果 | SHA-256 |
|---|---|---|
| search.json | 9546候选、2命中、0错误 | 950b45c72374201c5ad8c9bbfc9c670a45b1eab5e42b27722acb1ff2cea280fc |
| originals/restoration.json | 两槽各34日志+原receipt，排他恢复/保全 | 44be7cd6de2c12b8c3ca7fe12ae6d6d0054410c85d520b5abbfd8576e30ec925 |
| validation-01/recovery-result.json | 旧候选15/19 PASS，仅历史开发结果 | 8cc1e6600d68a7495dae7214df3a0faa469cce74c25bf850c5e58db70499ac6c |
| old-checks-01/test_baseline.json | 原入口恢复后完整exit0，无--only | 6d6f7565936d3d5e6644ada731ec33350f038607a3c0fbdcedb743db56876ebb |
| old-checks-01/test_m1_preflight.json | 原检测器正负控exit0 | 4853e3c0dff320f603c12cfda0a5fcc0298fdf7ed7f91fbcc5d3751bd0c25b78 |
| validation-02/recovery-result.json | 最终候选完整15检查/47负控exit0，before=after | fd70f7a19570eb050d94aa33f4cff97473b11a6f995d7553b58ff8577dbe33af |
| v25/gate/m1_anchor_profile_20261109.json | 显式冻结profile，两historical_exact | ea38b4b9fbda5fbe7161764c1334546dc22c33b87e9ab302b5d031a9bb1a6a66 |

最终candidate aggregate：`727362274727f4265e0922b9bba03ca79e5fca7fada05d4b82328872e06d909c`。包含M0 manifest展开的591文件及显式三规范/三候选工件；不是历史M0 aggregate，也不是正式M1 source/build身份。最终报告`milestone_acceptance=false`、`worktree_committed=false`，before=after。第一次报告、原baseline缺receipt时exit1记录、原P0 8额外FAIL均保留，不以新结果覆盖历史。

```bash
export UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv
export UV_NO_ENV_FILE=1 UV_NO_SYNC=1 UV_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1
uv run python v25/tests/test_m1_anchor_recovery.py \
  --profile v25/gate/m1_anchor_profile_20261109.json \
  --evidence-root prompt-exports/v25-m1-anchor-recovery-20261109-01/originals \
  --phase pre-a1 --evidence-dir <fresh-private-result-directory>
uv run python v25/tests/test_baseline.py
uv run python v25/tests/test_m1_preflight.py
```

完整新入口导入原GROUPS全部15函数责任，仅以当前M1锚点替换historical；没有--only/skip/缩减集合。negative用私有副本和独立纯validator边界，不修改原件、保护源码或产生fake成功receipt。原baseline与检测器在最终review前已完整exit0；最终入口再次执行全部非historical原函数及增强锚点/负控。更改后的完整M1、19继承和新当次M4验收未运行。

## 4. 后续边界

历史凭据缺失已通过精确原件恢复解决，M1当前pre-a1保全通过。**整体P0仍BLOCKED**：隔离raw JSONB driver能力、PGNUM完整reference corpus/v6/schema/31文件适用性/数值边界/seed/批准来源与兼容、其余32 IPC等前置及执行review尚未完成；正式A1不得启动。本批不扩为整个M1、不提交局部里程碑。

原v24、M0 manifests/anchors/test_baseline、v5、六delta、normalizer、fixture/runner、旧P0探针源码及证据身份保持。收尾文件不进入本批candidate；落盘后另核candidate及保护路径，实际核验记录另存私有hygiene工件。SQL_LOAD_ORDER=N/A。
