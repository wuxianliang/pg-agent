# v25 M1 B1 暂停与反复失败分析（2026-11-12）

用户最新要求：等本轮 pair 修改结束后暂停，并解释为何一直不能通过。本指令覆盖此前阶段间持续推进安排；本轮收尾后不启动 full、PG、下一轮修复或 B2 及后续阶段，等用户明确恢复。本文是动态结果说明，不修改冻结计划、原 expected、历史 receipt 或 manifest。

## 当前结论

A1–A4 已独立验收 PASS；B1 仍 UNVERIFIED，M1 仍 INCOMPLETE。反复未完成的直接位置主要在 B1 的验收接线、负控材料、运行与取证框架。不能把这些失败概括成“所有 Rust 合同差分一直失败”，也不能用部分业务结果宣称 B1 已完成。

此前候选已实际完成全 6634 请求差分，6633 个公共比较与唯一 RESOURCE004 原诊断角色均独立核合；native 与实际 allocator 测量也有当批独立核合。但同一候选的完整 B1 链从未全部成功，最终要求的同候选两套 fresh 完整验收仍缺失。新候选修改后不能直接继承旧候选的部分 PASS。

## 已证实的阻断

| 类别 | 实际发生的情况 | 对结论的影响 |
|---|---|---|
| 编译/配置接线 | Cargo jobs 与有限资源的配置问题，随后出现 13 个 clippy lint 及 driver 奇偶判断 lint | 早期批次在业务执行前停止；后续候选编译前缀已通过，旧失败仍保留 |
| Python 参考路径 | 混合 0/4300 整数 profile 的分组处理不全；参考适配器把内置 UnicodeEncodeError.reason 当成公共合同 reason | full 在分组或比较阶段停止；不等于 Rust 已违反冻结期望 |
| 断言/负控接线 | 70 条冻结规格走 case_ref，而 assertion_case_id 没有该分支；B1 source-drift reason 与旧 A4 detector 期待的 reason 不同 | 业务部分完成后，验收框架自身抛 KeyError 或拒绝错误 reason |
| mutant 材料 | 原 float_1 输入下正常 H 与 PGNUM mutant 的完整输出相等，原比较器正确拒绝宣称“已检出” | 旧负控没有区分力；不能改 expected 追认通过，后续用具名附加负控保留原等价正控 |
| 内存及清理 | 最近 R21 full 采样峰 RSS 2747531264 bytes，大于原 2GiB；清理又遇 PermissionError，原 all_registered_gone=false/UNKNOWN | 原最终退出 1。266/284 命令已完成，18 条未启动，PG 未启动；后来进程组消失不能改写原清理结果 |
| 辅助预算 | 某次原侧预检只有 256MiB，但冻结请求本身约 634MB；另有 15s 准备超时 | 这是协调辅助执行预算与实际载荷不匹配，不是产品合同反例；原失败不追认 |
| 审计/封存脚本 | 协调脚本发生过绝对/相对路径混用、字段/容器 schema 误读、排序假设及缺少 os.listxattr；pair 私有脚本也有重复 path 参数、生成语法和封存错误 | 造成额外返工和等待；必须与产品失败分开。修审计不能改产品结果或覆盖旧失败 |

最后一批完整失败的原始索引为 `prompt-exports/v25-m1-b1-pgnum-control-full-20261112-01` 及其 `-launcher`。协调独立核验位于 `prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/b1-r21-full01-failure-core-independent-02`、`b1-r21-full01-artifacts-independent-01`。更早失败及对应复核见 progress/resume 的历史条目；已压缩条目须按归档管理器恢复，不直接读取不存在的展开路径。

## 为什么出现反复

1. **完整链的轻量接线验证做得不够早。** 混合 profile、case_ref 分支、reason 适配和 mutant 区分力，本来可以在启动昂贵 full 前用现有完整矩阵和小见证检查。实际多次由 full 才暴露，修一个后才走到下一个。协调者对这一调度效率问题负责。
2. **内存生命周期设计晚于功能接线。** 静态核对发现大 catalog/cases/by_case 在进入 A2/A3/A4 回归时仍有强引用，原事实计算各在成功路径重复六次，ORDER 还四次重建 catalog。最新 RSS 超限是真实测量；这些结构是明确风险，但运行时没有内部函数栈，不能伪称已证明哪一行造成峰值。
3. **安全取证框架自身也是大量新代码。** 身份冻结、admission、有限清理、归档迁移、封印与原测试接口之间有不少契约要保持；这些辅助代码多次发生自己的 schema/平台错误。控制通过只能覆盖相应边界，不能替代完整实际运行。
4. **每次修复都会产生新候选。** 严格同候选、原集合和 before=after 的标准不能降低，因此旧候选的编译/差分/native 结果不能拼成新候选验收。反复启动 full 的成本被前述缺陷放大。

磁盘不足确实曾阻断 A2/A4，但已通过核验归档回收解决了当时的问题；它不是最近 RSS 失败的同义词。2026-11-12 本次续进时观察空闲约 16.2GiB，仅是当时数值，后续恢复仍须重测。

## 本轮修改与停止点

本轮 pair 为 `864A12AD-5669-4307-A2B2-370014CE136A`，仅四个 B1 harness 路径：`m1_b1_suite.py`、`m1_b1_regression.py`、`m1_b1_resolutions.py`、新增 `m1_b1_phase_facts.py`。目标是 lexical 释放案例载荷、保留原 prior/A4 与事实计算 body、一次实际计算后用同会话完整 readset 封印复用，ORDER 只读原 pinned matrix。

静态审阅已发现并要求纠正：导入位置、缺漏二进制/config、Guardian 晚期活性、第三 runtime token 与合法 hardlink、阶段真实返回来源、SQL hash 域、正常 runtime 已删除时的检查、闭 schema，以及误加的 2MiB facts 上限。原已验收 A4 结果 canonical 2609524 bytes、25141 events，证明该新增上限会误拒合法原事实；此项在 full 前发现，不是一次实际 full 失败。

本轮已收尾并按用户要求暂停。864A12AD 已 Completed；1262C11C 已 Completed；A5FBAF53 的旧任务已完成、session Expired。最终源码 739 文件，aggregate `8e59113a966f754de51d13a7ceee2427ea6c37ca0a6798ab45c650e912aafedd`；739/3115eaf0…44762 仅为此前候选。本轮没有新 Cargo/Rust build identity。

本轮私有 `CONTROL-CONTROLLER.py` 在第3行 import 处实际 exit1：`ModuleNotFoundError: No module named 'v25'`。直接脚本入口遗漏仓库导入路径设置；stdout 0 bytes，stderr 360 bytes/SHA `81fb51196c258a7ab1dd12513f20c988745edc33237d40a28549c9146c57556b`。8 个计划 child 全部未启动，controls store/正式计划文件均未创建；未修复、未重试。原 launch 中绝对路径与实际相对 argv 的区别及未捕获的 inherited controller 环境，已在 `CONTROL-FAILURE-RETAINED.json` 明示，不冒充固定环境控制运行。

协调独立核验均实际 exit0/stderr0/groupgone：`C/b1-phase-memory-source-independent-03`（2.95s）核最终739身份、exact四路径/另735源码metadata、原prior/A4及改名facts body逐bytes和原业务命令statement顺序；`C/b1-phase-memory-delivery-independent-01`（3.02s）核39文件/3目录全部bytes/metadata/xattrs/exact set、candidate copies、source/external/Python/tools当次身份、失败raw与0/8未执行事实。这里 `C=prompt-exports/v25-m1-archive-resume-coordinator-20261111-01`。交付 manifest SHA `e8a744f70cbdc3a29a08266d17bd5d424a9ff7435498b521ac4edcc580cb9b48`；这些独立0只说明源码结构/封存完整，不是新实现控制通过。

进程快照未发现PG或Rust构建进程；PG owner NONE。交付根及历史归档保留，没有清理、restore/pack、暂存、提交或推送。HEAD/branch仍324ca739/v25/m0-baseline，无upstream、暂存区空（完整Git原始观察保存在C/phase-memory-git-observation-02；最终Git观察见C/phase-memory-git-observation-03）。

完整 qualified seal、实际 full RSS、原完整 284 命令、两套 fresh full 均尚未因本轮修改获得新 PASS。暂停不代表修改已证明解决整体问题，也不承诺下次一定通过。

恢复时应先读取本轮最终 HANDOFF 和独立核验结果，只处理明确剩余问题；不要自动重做已完成的 B2/B3/C1–C5/G 准备，不重开旧一般 review，不放宽原资源/语料/比较器或拼接不同候选。用户未恢复前不启动这些工作。
