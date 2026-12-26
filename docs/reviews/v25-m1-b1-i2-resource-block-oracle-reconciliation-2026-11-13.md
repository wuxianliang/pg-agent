# B1 I2 resource-block Oracle reconciliation — 2026-11-13

**Oracle reconciliation**：两路均 completed，无缺失 lane。L1=`new-chat-921CAF`，L2=`new-chat-oracle-2-E01A46`，group=`DA1384E3-DD76-48CF-9BBA-A0337E849594`。本增补保留原计划、裁决、失败和未知，不修改旧收据。

用户已要求按 closeout plan 开发、由协调者委派实施，并明确要求“出现了新的实际阻断，要有 Oracle 来裁决应该怎么办”。本决定在该授权内选择技术路线，不扩大冻结面、资源预算、Q 条件或验收义务。

## 已核输入

- worktree `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，branch `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`；原四项 tracked doc edits 与未跟踪历史保留，未暂存。
- Oracle 完整双路 export：`prompt-exports/oracle-plan-2026-11-13-210651-new-chat-921caf-ac7f.md`，39325 B，SHA256 `b38ce2cf5c0efd55669d0a8fe6f4c0b62131424c0066c6b2c3ad6c9d51f83b7e`，已读至 end-of-group。
- Evidence bundle：`prompt-exports/v25-m1-b1-finite-resource-oracle-20261113-01/EVIDENCE-BUNDLE.json`，29717 B，SHA256 `e0ee11167edeb845522cd63b7c0ba05f98db1e05061928ba51b8ea0642b466c3`。前轮已独立核 sealed delivery/index，本轮核 bundle 与源文件 SHA 并重读失败 observations、当前 full_spill/main 与计划 DP1/DP2。
- 当前 P helper：27337 B / `af543bb6e399ffb4b76c021e15fcd594228e6f32006dc27e00e4a8e65d3596fe`；lifetime：33042 B / `c292d553026dee94eeb218e0f2a3643e5e8da7674669fc18ada2fcf575d8e8ae`；glue test：25693 B / `7dc1608ced6cac24ba2c2f8d349f2fa1b8eebf3cf55335a09c661db86c270892`。

## 全部实质主张清单与处置

下表 disposition 对应完整主张；拆分互有冲突的推断，避免以共同结论掩盖分歧。E1=原失败 observations/launch/exit/samples；E2=当前 full_spill、_b1_spill 与 frozen 调用链；E3=closeout §5.3/§6/§7/§8/§9 及前轮 O19/O20；E4=bundle 中旧新 recorder、函数与历史产物对照；E5=正式输入 checkpoint 与外部 amendment receipt。

| ID | 来源 | 实质主张 | 核对证据与处理理由 | disposition |
|---|---|---|---|---|
| R01 | L1,L2 | 本次是未完成的强制 finite 完整 spill 容量控制；非生产门、非已证功能比较失败 | E1 无断言输出，sampled 2328985600 > 2147483648，child -9/recorder 1；E3 必需控制未完成 | accepted |
| R02 | L1,L2 | DP2 BLOCKED、I3 LOCKED，不得 prefix/Q | E3 DP2 需控制/reserve/包；Q 仅原生产 fresh278 条件 | accepted |
| R03 | L1,L2 | 旧 FAIL 与缺失 birth/GONE/cleanup/poison/精确阶段永久保留，不能补造 | E1 明确 NOT_CAPTURED/UNKNOWN；新运行不能穿越时间补证 | accepted |
| R04 | L1,L2 | 当前 source/closure/frozen/三函数与 external/R4 的已核版本事实仍有效 | E5 与原 receipts；仅按原输入域复用，新源码需重绑定 | accepted |
| R05 | L1,L2 | finite owned 与生产 parent-inclusive 不同；native maxrss 不等于 sampled owned | E1 与 recorder/Guardian 定义 | accepted |
| R06 | L1 | finite RSS 是跨运行生产 RSS 的数学下界，两个冻结帧越限足证 P/Q 均不可行 | E2 生命周期不同且 E4 不证 RSS 等价；帧非堆归因，跨运行无该定理 | rejected |
| R07 | L1,L2 | absent private directory 只能条件性约束 mkdir 持久化之前，不证明 _b1_spill 未进入 | E2 _b1_spill 在 mkdir 前执行类型和 secret 扫描；也无 prepare return 证据 | accepted |
| R08 | L1 | fd ownership 修改区未执行，因此可以确定排除当前修复对 RSS 的影响 | E2 只能约束持久化边界；导入/分配行为未证等价，失败无阶段记录 | rejected |
| R09 | L1,L2 | 历史 count/bytes/SHA、相同 requests 与成功路径 AST 不能 rebase 成当前成功或 RSS 等价 | E4 旧 test20791 body UNKNOWN，当前仅1986-byte函数与 I1-final相同 | accepted |
| R10 | L1,L2 | 六个 E0/E1 环境差异和 recorder inverse 不给出因果结论 | E4 仅配置/字节对照 | accepted |
| R11 | L1 | 旧耗时、当前 artifact mtime、prefix03 owned/worker 可辅助只读对齐 | E1/E4；仅标历史锚点与当前 stat，不当新阶段/因果证据 | accepted |
| R12 | L1,L2 | 只读分析不足补齐阶段；先诊断，当前不盲修 P、拆控制或用旧结果替代 | E1 缺阶段，E3 要完整生命周期重叠 | accepted |
| R13 | L1 | 使用 D0+D1(E1)+D2(E0)、周期 SIGUSR1/faulthandler 与额外0.05s宽限 | L2 可用固定边界单次补证，扰动/机会更少；没有必须额外 full run 的证据 | rejected |
| R14 | L2 | 新增最多一次固定阶段+native证据的全尺寸复验，预先兼有诊断和有限资格目的 | E1 已消耗 O19，用户再次委托裁决；本具名增补明确一次权利且不保证绿 | accepted |
| R15 | L2 | 仅 lifetime test 插桩；full_spill optional phase_store、仅 full 模式 CLI、独立 sibling store | E2 允许 test 面，生产 helper/frozen/glue 不动；实际设施仍须验收 | accepted |
| R16 | L2 | 九阶段 enter/return+header=19，有限小字段，不保留图/frame/exception/locals，不重排原操作/断言/schema | E2 现有函数可固定边界；失败传播且不补 return | accepted |
| R17 | L2 | 精确 inverse 及 FunctionType 小协作者控制，禁 monkeypatch 生产 globals | E2 既有测试隔离模式；去除明确插入项须逐字节恢复1986-byte函数 | accepted |
| R18 | L2 | recorder 使用微秒 native birth/PPID/PGID，身份复核后才信号，记录原生终态 | 原 B1 process 身份契约；秒级 lstart/裸PID不足；需设施控制实证 | accepted |
| R19 | L2 | missing/reused/EPERM/UNKNOWN fail closed；采样/日志失败也清理，5秒清理观察不延长workload wall | 原身份安全规则及有限结束要求；不冒称 reap 非直接child | accepted |
| R20 | L1,L2 | 固定2GiB、CPU240/245、wall300、0.1s、原finite owned；recorder RSS单列 | E1 原 launch/wrapper；不增加预算/信号宽限 | accepted |
| R21 | L2 | 正常/资源终止/立即退出/身份缺失复用/EPERM-UNKNOWN/终态写失败先小载荷验收 | 不运行完整 producer；设施红禁止消耗 full attempt | accepted |
| R22 | L1 | D0一次修订后重跑许可 | 所选路线不同；小设施可有限纠错但不得借此启动任何 full producer；不承接L1额外动态配方 | rejected |
| R23 | L1 | 任意新2GiB可用磁盘阈值作运行护栏 | E3 要有来源reserve/原护栏；任意数字无所需空间证明 | rejected |
| R24 | L1 | vm/swap/statvfs快照作为上下文 | 不为因果/资格/新门；可选，不能阻断或代替原空间证明 | accepted |
| R25 | L2 | argv/env/源/19事件/功能、资源、monitor、cleanup谓词启动前冻结；任何实际full child启动消耗一次 | 防止事后把诊断升级资格或试绿；E1保留独立FAIL | accepted |
| R26 | L2 | 仅完整功能exit0且资源/monitor/cleanup全接受才可作新test版本finite成功 | E3 不授生产资格；新旧结果并列，原FAIL不消失 | accepted |
| R27 | L1 | 任一D成功即可采用，D1红可转采D2绿 | 选择L2仅一次E1，不授权第二full或环境选择 | rejected |
| R28 | L1,L2 | 普通异常/CPU/timeout按实际原因，仪器/identity/hash/cleanup未知不得qualified；失败停止不重跑 | E1与E3证据完整性；不得把所有非零改写内存原因 | accepted |
| R29 | L1,L2 | 观察P/test区间可形成具名修复合同；冻结区间不能擅改冻结面 | 阶段非因果；需可验证多余根/操作依据，另列技术合同 | accepted |
| R30 | L1 | 两个冻结栈失败自动进入“P/Q不可行”用户scope决策 | R06不成立；仅确需扩大冻结/预算/验收scope才升级 | rejected |
| R31 | L1,L2 | 可做独立静态reader/schema/负控/reserve骨架/上游草稿 | E3 launch前固定接受谓词；synthetic非实跑PASS，不授closed包资格 | accepted |
| R32 | L2 | caller可作静态草稿；不能称三个qualified闭合包 | 依赖control/reserve未闭；与L1“不能解锁caller”的区别限定为draft/executable | accepted |
| R33 | L1,L2 | reserve按生命周期最大值，同inode一份，已物化不双扣baseline/FULL1 | E3空间配方 | accepted |
| R34 | L2 | 历史logical只作有适用性说明的测量，旧allocated/块rounding非新分配上界；未知增量维持UNKNOWN | E4 168787968 allocated >158695957 logical；没有通用上界证明 | accepted |
| R35 | L2 | P私有域一份payload/四pin/七marker/manifest及明确supplemental/delivery逐项核算 | E2/E3；实际全清单由实施核对，不以本表替代 | accepted |
| R36 | L1 | 采用成功时附历史/新native与sampled及parent余量对照 | E4仅历史/不同口径风险表，不能新造production资格 | accepted |
| R37 | L2 | 插桩改变aggregate；真实重展开不强求750，closure/frozen689/insert-only/三函数核验 | E3按实际文件域，不改exclude凑数 | accepted |
| R38 | L2 | 跑修改后普通lifetime/A3、旧glue、phase/recorder；same-approved binding full B1Inputs capture/check与bounded R4重发 | E5原checkpoint不能替新候选；不重开external/P code review | accepted |
| R39 | L1 | 源码修改一概要求再次P code review和一次额外full | 所选插桩只核其新增设施；不得重开已接受P review或暗授第二full | rejected |
| R40 | L1,L2 | 仍未定位的heap成因/生产可行性没有结论 | E1无stack，阶段边界也不等于堆原因；维持明确UNKNOWN | accepted |
| R41 | L1,L2 | 仅改变冻结producer/comparator/oracle、预算、Q条件或削减原义务需用户新scope决定 | 这些均超当前技术执行授权；常规设施/静态实施无需再次提问 | accepted |
| R42 | L1,L2 | attempt、旧声明/recorder/计划/receipt保护，只追加新工件；无PG/provider/Git写 | E3/E5与当前M1未完成；B1非新Git milestone | accepted |

## 选定路线与执行检查表

- [x] 双路完整阅读，原失败与当前源码核对；落盘本对账。
- [ ] D-A（large）：实施交付已封存，等待独立审核。最终phase31/31、recorder18/18，普通lifetime/A3与旧glue exit0；negative CLI exit1为预期。新source750/`2b06941289baf37a8c1ccda1054e28b2516639967cc237f959556d8dc7597557`；仅lifetime35316 B/`67f0d6ac94bb784f669b62011605381d834312d3f29e68e6251bfb9be9bf275b`变化。recipe `806831e105ad91bdb4fb0837b8f6c130c5e78c735be655ac1f6c299e8e12a792`，DA delivery `273c3b1695f20a93d4b4df5512ea77530b6508d91ea015fbcf56d566984f6440`。保留nested recorder UNKNOWN及早期控制失败，未启动完整producer。
  协调安排：只读设施审核与不运行producer的source/B1Inputs/R4重绑定可并行，互不修改源码/配方。NEXT-COMMANDS的严格先后顺序对完整producer准入保持：两者及空间证明全部接受后才可签ROOT-ADMISSION。
  独立审核 session `1E08955A-1671-4588-A76E-AF8E0CB1874C` completed，结论 BLOCKED_FOR_FACILITY；root已读 recorder100–209确认三处缺口：known-member终态可仅覆盖ABSENT子集而遗漏escaped成员；清理完成未强制在5秒内；reaped分支先于wall检查可漏记超时。暂无动态复现，属于已核静态接受漏洞。原D-A仍封存，不签admission。授权原实施agent在新 `facility-repair-01/` 中修recorder/控制/新recipe，补确定性小负控，旧D-A字节不改、source aggregate不变、禁止full producer。修订设施将做一次有界Oracle review，不重开P/external裁决。
- [ ] D-B（small，依赖D-A独立审核）：新候选qualification已交付，receipt49445 B/`8dd49e57a9a8fd3c325bb610b85875529b6a14f0a78aaed8e9e9a0ae5ccb2bc5`；root重新流式核60项index全部bytes/SHA一致，并读qualify-inputs.py原B1Inputs.capture(full_python)→check及same-approved binding路径。source750/新aggregate、source/closure/frozen/三函数、combined capture/check、bounded R4实际exit0；原三次脚本post-check打印KeyError失败均保留，-02实际exit0才作结论，不能称首轮全绿。HEAD前后324ca739不变。R4 receipt1746 B/`681e6576f8477014541fbf4d3e8d66ba1bf4aecdea9dd7c369940bd4583b6410`。空间仍UNKNOWN：353261128 B仅必要逻辑下界，payload分配/metadata/recorder-growth/F_launch/R_unmaterialized没有可靠充分界。不会设置finite_space_precondition_accepted=true，需Oracle就实际缺口给出下一步。设施仍待修复审阅；未签admission、未启动full child。
- [ ] D-C（large，仅finite成功后）：继续原I2 reader/reserve/三lane包与独立DP2接受，再按原I3逐lane执行；此表不提前授权prefix。独立static草稿已交付：25个schema控制=3synthetic positives(exit3)+22negative(exit2)，driver exit0仅PASS_CONTROLS_SCHEMA_ONLY。root核commands receipt25450 B/`b4b341606d055f6c8d98bd4250810cc1e01d08a66aaad7b689703c7e1cf1c56b`与明确draft摘要；未作运行reader接受，reserve仍UNKNOWN，无closed包。

新增finite空间阻断及设施review已由同group双路Oracle裁决，完整对账/下一执行权见 `docs/reviews/v25-m1-b1-finite-diagnostic-fds1-oracle-reconciliation-2026-11-13.md`。采用private FDS-1采样护栏方法、保留原space UNKNOWN，不把待测输出分配上界倒置为有限测量前提；生产reserve/预算/Q/验收义务不变。repair02及相关控制完成后root定向核证，无generic再次review；当前仍禁止full启动。

新私有目录：`prompt-exports/v25-m1-b1-finite-resource-diagnostic-20261113-01/`，协调者已核absent后以0700创建。该目录下 `RESOURCE-DECISION.md` 是本次动态边界。原closeout计划的历史进度不覆盖；当前状态以本增补为准：DP2 BLOCKED、I3 LOCKED、Q_eligible=false。
