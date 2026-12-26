# v25 M1 A1 实现审查对账（2026-11-09）

**Oracle reconciliation**：一次有界 A1-only review 的两条 lane 均完成，L1 `claude-opus-5-5`、L2 `gpt-6.1-sol-xhigh`，无失败 lane。仅审查新增 workspace/lock/build harness；不重复 P0 审查、工程裁决或后续阶段实现验收。本文件不在 source aggregate 内。当前状态：修复及协调者独立重验完成，A1 PASS；M1 INCOMPLETE。

审查输入为协调者从实际文件生成的 `prompt-exports/v25-m1-a1-coordinator-20261109/a1-review-input.txt`，88,093 bytes，SHA256 `c3a48cde5a27ae53358b41e618750a92b3dc5dbca276a58d2e18f5f6ae9209f0`，含11份完整新源码/配置、批准依赖、profile摘要、规范节选、verify-02摘要；另附件为正式 Cargo.lock。新文件在 UI selection 的 token cache 有0计数，故显式使用原字节附件，不以空/旧选择冒充源码。A1-only Git map 为 `2026-11-09/2015-2`。原始双lane导出：`/Users/wxl/Projects/pg-agent/prompt-exports/oracle-review-2026-11-09-202139-new-chat-4ddadf-3c61.md`（RepoPrompt 返回的逻辑路径，物理文件在当前 worktree 的同名 prompt-exports 下）。原字节另保全于 `prompt-exports/v25-m1-a1-coordinator-20261109/oracle-a1-review-original.md`，14,311 bytes，SHA256 `4769f55cfc7b3e7bb1427ce2502bfb5132ae38c02df5d21b584e73e0e4beaaba`；两lane原文均已读至 End of Oracle group。

L1措辞为 approve with fixes，L2为 request changes；协调者依据共同源码缺口将下述输入绑定与进程清理问题列为 A1 放行前必修，不用措辞差异抵消实质发现。下表只合并完全重复的主张，保留单lane项。`accepted` 表示采纳处置，不先验声称修复或测试通过。

| ID | 主张及来源 | 已核实证据／处置 | disposition |
|---|---|---|---|
| R01 | 解包依赖源码未绑定；L1 P1-1、L2 P1-1 | `m1_build.cache_inventory/assert_stable`原仅核archive/index；补每batch干净home、解包源码对批准archive校验与后续漂移检查，增加archive不变而src变更负控 | accepted |
| R02 | 私有workspace副本未关联source identity；L2 P1-2 | `workspace_copy`原在复制后自行取基线，不能排除复制时替换后恢复；逐文件size/SHA对captured source清单，注册后才准Cargo，补真实替换恢复负控 | accepted |
| R03 | timeout/cancellation后代清理；L1 P2、L2 P1-3 | `Build.command`原`subprocess.run(timeout=240)`仅直接child清理；补owned process group、有限TERM/KILL/reap与取消路径实跑；限于A1构建runner，不冒称B2产品进程完成 | accepted |
| R04 | rustfmt/clippy环境配置未固定；L1 P1-2 | 原只拒Cargo cwd祖先配置且传HOME；隔离HOME/CLIPPY_CONF_DIR与显式空配置，拒源/祖先额外config，补环境配置控制 | accepted |
| R05 | gate闭包仅subset及三个包名拒绝；L1 P1-3 | `compare_graph`原subset检查不足以独立证明精确闭包；按批准recipe去掉HTTP/TLS两根重新取得参考gate图并逐项精确比较。此为补强，未声称原实际图已含live包 | accepted |
| R06 | 意外异常无稳定结果；L1 P2 | `main`原仅捕三类异常，lock缺字段可能KeyError；补稳定异常类型、失败结果与负控，不回显敏感异常payload | accepted |
| R07 | 差分字段和downloaded常量；L1 P2 | 原lock等值检查确能推导无新增包；改为从实际集合生成added/removed。离线复制及实际OS拒网支撑无下载结论，明确它是推导而非网络计数器测量 | accepted |
| R08 | Cargo/fmt/clippy版本及C工具身份；L1 P2 | 原只assert rustc版本，其余仅记录；补版本核验及本机cc/linker身份，不把run-start hash冒称供应链认证 | accepted |
| R09 | 参考probe recipe需对rust_deps复核；L1 P2 | `candidate_manifest()`来自另一个冻结常量，补与批准direct依赖逐项等值检查 | accepted |
| R10 | lock/profile第二次写失败留下半冻结；L1 P2 | 原两次O_EXCL会fail-stop，不能PASS但重试无专属诊断；保留现场与拒覆盖，补repair_required分类/两文件状态。无需自动删除或降低证据标准 | accepted |
| R11 | 建议root忽略target；L1 P2 | 缺root target忽略属可选便利；A1全部使用私有显式target，exact文件集拒未登记target是预期。不给无授权的in-place构建补忽略，不修改旧.gitignore | rejected |
| R12 | workspace_copy参数遮蔽；L1 hygiene | 变量名可直接修正，避免循环遮蔽输入 | accepted |
| R13 | cwd未删除；L1 hygiene | 私有构建工作副本及产物可保留为证据；纯临时空cwd应有限清理，保留与清理分别记录，不将证据删除当必要卫生 | accepted |
| R14 | 未用import与UV配置；L1 hygiene | 清理未用FEATURES、sha256、重复patch/中段import及无关UV_PROJECT_ENVIRONMENT，不改业务 | accepted |
| R15 | TOOLBIN硬编码；L1 hygiene | 本机A1固定stable1.96.0/aarch64-darwin profile与任务环境一致，已记录工具真实path/hash；加profile说明，跨平台发现不属A1缺陷 | rejected |
| R16 | workspace_case死代码；L1 hygiene | 移除不复用mutant的多余恢复分支；测试source symlink负例另有明确恢复 | accepted |
| R17 | 无Rust业务unit tests不构成A1缺陷；L1 | A1仅workspace骨架；cargo test实际执行，业务case数不冒充A2+验收；binary refusal由harness实跑 | accepted |
| R18 | 默认feature无需额外metadata图；L1 | manifest精确default gate-fake、default构建正控与显式feature图共同约束，接受其足够性 | accepted |
| R19 | P0范围不重审；L1 | 用户要求不重复P0；协调者派工前独立重算完整632文件身份和放行证据，后续逐文件保全复核 | accepted |

## 修复与独立验证结果

所有采纳项已处理，无unresolved；未进行第二次Oracle review。最终A1候选648文件，aggregate `8a98230dee3c56088683391fa54068d6889082722e105f36044f10afc17084d6`。初版645文件候选未获放行，原证据保留；新增辅助模块/测试均进入新source闭包。

C=`prompt-exports/v25-m1-a1-coordinator-20261109/independent-final-01`。协调者在新home/target独立实跑build exit0（25内部命令）、基础controls39项exit0、review-controls39项exit0，before=after=current完整A1身份相等。实施方另批final-01具有相同source对象；未拼接两轮命令。

| 对账ID | 最终核实及真实控制 |
|---|---|
| R01 | `m1_a1_deps.DependencySources`从批准archive生成文件清单并在干净batch home解包；125包7,997文件逐命令前后核验。archive不变而源码变更/增加/删除/symlink、复用旧src负例均命中；build evidence记录archive-manifest SHA `007246714b5f3624c31c7c1115688844a64fa1cb8ba5c933dbfd2af1075d59a9` |
| R02 | `workspace_copy`逐文件size/SHA对captured source，再核destination清单；物理替换后恢复用例证明错误副本未登记，正控正常复制 |
| R03 | `m1_a1_process.owned_command`复用既有TERM/KILL/reap与取消机制，额外处理leader退出/后代关pipe。timeout/SIGTERM/SIGINT、关pipe后代4用例均由独立kqueue观察实际退出；故意只kill直接child反例实际留下后代并被检测，随后真正清理 |
| R04 | 固定空rustfmt配置、CLIPPY_CONF_DIR、私有HOME/XDG；真实祖先格式配置导致exit1、显式空配置exit0；真实clippy hostile配置exit101、固定配置exit0。非仅环境字典声明 |
| R05/R09 | `reference_manifest`对冻结recipe逐项相等；从去掉ureq/rustls根的独立recipe生成lock/metadata，要求gate全图精确相等。留webpki-roots节点、缺参考图、recipe变更均拒绝 |
| R06/R07/R08 | 缺lock字段/缺checksum、KeyError/StopIteration/TypeError稳定结果及PRIVATE_PAYLOAD不泄露；差分实际由集合计算；Rust/Cargo/rustfmt/clippy版本反例及真实工具版本、解析后cc/ld路径/hash/版本均记录。无下载结论为离线复制及OS拒网推导，未伪造下载计数传感器 |
| R10 | 注入第二文件写失败后保留first bytes/状态，稳定repair_required；重试不覆盖。正式lock在独立verify中从无lock副本重生逐bytes等于原件 |
| R12/R13/R14/R16 | 参数遮蔽、未用/重复import及无关UV环境已清理；纯临时cwd cleanup证据确认removed，源副本/build输入保留；symlink负例后显式unlink，证据收口不留外链 |
| R11/R15 | 保持rejected：不为私有target工作流改旧.gitignore，不扩为通用跨平台工具发现；本机固定profile及工具真实身份已记录 |
| R17/R18/R19 | cargo test真实运行但业务0case不冒充A2；exact默认feature+default构建正控保留；P0只核放行/原bytes保全，不重复其review |

C/`build/build-identity.json` SHA256 `f25562914966f446167d3c72a319dccc21e771623a50cef5ba5b300f2a14d127`；C/`review-controls/review-controls.json` SHA256 `af283c61c29e43332deb666695affcced552979902679ce1f1d548bf24e0038e`。该review测试实际从outer OS拒网进程启动，完整guarded argv/profile与9条工具/进程执行日志均保留，未以inherited标签代替启动证据。

初次kqueue观察器接口误用失败及修正批次保留。当前runner的M0阶段guard/exit1/零产品命令已独立实测，不把历史P0 exit2或本次A1局部通过作为完整M1验收；完整结果见 [A1 Result](v25-m1-a1-result-2026-11-09.md)。
