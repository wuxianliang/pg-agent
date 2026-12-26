# B1 P code review reconciliation

日期：2026-11-13。状态：REQUEST_CHANGES / 三项 Major 定向修复中；不是新候选冻结、prefix 或 FULL 验收。

## 评审完整性

本次为 closeout §5.3 的一次有界 code review。首次 group `26F8827B-0C36-4896-90FE-B1576D38C050` 两路均因 ignored private selection 无法解析，在 provider 前失败，没有实质评审。协调者删除五个 invalid selected paths，核十个附件实际存在、bytes/SHA 与 I1 交付一致后，仅作一次修复后的重试。

重试 group `17356613-A6A8-49E9-AF9C-60FF297EC182`：Oracle lane 1 / chat `new-chat-446F67` failed，provider_error：query completed without a response；Oracle lane 2 / chat `new-chat-oracle-2-6B39C8` completed。共 1/2 路完成。lane1 无实质意见，不能据此声称两路同意。已读完整组输出至 End of Oracle group 标记，不另开评审补齐失败 lane。

导出：`prompt-exports/oracle-review-2026-11-13-192520-new-chat-446f67-dd07.md`。源码前态由 I1 私有 `.before` 附件提供；Git whole-file added 来自未跟踪基线，不能解释成全部本轮新建。

## 全部实质意见与裁决

| ID | 来源 | 意见 | 已核证据 | disposition |
|---|---|---|---|---|
| M1 | lane2 | T04 身份负控可能由无关 KeyError 通过 | 协调者读取 lifetime `identity_controls()`：调用 `_b1_restore_a2(sub,pin,{},...)`，未提供合法 request2 pin，`reject` 宽捕获；因此不能证明拒绝由身份漂移触发 | accepted |
| M2 | lane2 | open 后初始化/fdopen 失败存在 fd 所有权空档 | 协调者读取 regression `_b1_spill`、`_b1_read`、`_b1_pin_request2`：hash 初始化或 fdopen 在关闭保护外；读取 supplemental `read_json`、`payload`、`request2_sequence` 同有此空档 | accepted |
| M3 | lane2 | marker 仅递增，未核原命令/控制/终态窗口 | 协调者读取 supplemental `audit()`：只核 `monotonic_ns > prior_time`；production 分支固定 count/scan 等，不关联原执行时间。closeout§4.4已要求此核验；是既有义务缺口，不是放宽或新增接受标准 | accepted |
| P1 | lane2 | 原值 recursive/v24 扫描加完整 mmap regex 路径与设计相符 | I1 已交付 scan 正负控；协调者此前核最终源码及策略 pins，当前读取 spill 确认先 scan_secrets(expected) 后完整 mmap 扫描，无整份 payload 交原 EvidenceStore.write | accepted |
| P2 | lane2 | 原调用、mismatch/finally、第二次独立 prepare 及三个冻结函数保持 | I1/root 已核 run_prior/run_a4/_request_bytes_equal 精确函数 bytes 与旧 pins 一致；旧 test 迁移与原调用义务有实际有限 controls。该结论限源码/控制，不外推生产资源资格 | accepted |
| S1 | lane2 | 新 source/closure/R4、lane 绑定/reserve/F_launch 是 I2 待实例化义务 | closeout DP2 与 I1 receipt 明列尚未执行，不作代码缺陷也不视为已通过 | accepted |
| S2 | lane2 | 未运行 prefix/FULL 与实际资源可行性是运行未知 | I1 仅有限 spill/controls，DP3–DP5尚未解锁；不存在生产 runtime receipt | accepted |

以上覆盖完成 lane 的三项 Major、正向观察和范围判断。lane1 无可核材料，未杜撰意见或默认为 accepted。无未列出的实质分歧；生产可行性继续 UNKNOWN。

## 定向修复与门

子 session `B4995351-1401-4425-986D-8576A3AEAB41` 显式绑定同 worktree，负责三项修复与受影响有限控制。M1须合法恢复正控先通过、再断言身份专属拒绝；M2须从成功open起覆盖所有异常并验证fd关闭/原异常/poison；M3须使用原实际命令、控制和终态证据，增加递增但整体越界/错误命令边界负控。无法得到权威边界时保持 UNKNOWN 或 fail-closed，不自造时间证明。

保留旧 attempts、I1-DELIVERY 和历史源码；私有 reader/controls 改前留存原 bytes。新 source 使旧候选资格失效。更正 readiness03 的 `git write-tree` 表述，不改历史记录。协调者维护计划，修复者不改计划。无额外 Oracle 轮、无提前 Q、无 prefix/FULL/PG/provider、无 Git 写。

## 修复验收与下游门

修复子session已completed。正式回执 `docs/reviews/v25-m1-b1-i1-major-corrections-receipt-2026-11-13.md`；私有交付 `major-corrections-01/CORRECTION-DELIVERY-02.json` 20924 B / `2799bc6f36aad1cb33ab1dfe0124305cca24dd8e72f70397239a5c7c312b3491`。协调者独立核四个修正文件SHA、八个实际exit0记录及各result bytes/SHA、三个原函数字节；读取修改后的fd所有权保护和完整时间包络/原source/control/intent-terminal绑定；核T04十一项合法正控及ContractError身份拒绝、九项P辅助fd故障控制。reader额外八项fd控与合成时间正/负控见回执；它们不冒充生产运行。

M1/M2/M3 disposition仍为accepted，现状态CORRECTED。时间证明采用原phase/command区间的直接观测与固定源码次序推导，未声称比较器有独立时钟；缺实际证据时CLI实测exit2/UNKNOWN。没有新增clock/IPC或放宽原谓词。未再开Oracle轮。旧完整spill仍是历史源测量，新module成功路径适用性单独记录，不把旧测量rebased成当前源实跑。W2/W3历史控制不冒充新aggregate。

当前门：I1 REVIEW_CORRECTIONS_ACCEPTED_FOR_I2；I2 UNLOCKED_FOR_FINALIZATION（新750项aggregate `b8ecb28418e3fc19db4527e1a050c1c1eaf936c48d8b39bde119c1fe075a8295`仍须DP2重验）；I3 LOCKED。B1 UNVERIFIED，M1 INCOMPLETE。
