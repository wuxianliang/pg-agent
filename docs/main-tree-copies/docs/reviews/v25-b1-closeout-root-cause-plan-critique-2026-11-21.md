# B1 根因与收敛计划：一次有界 critique

日期：2026-11-21

结论：**2 项必修，2 项可选。** 两项必修都位于有限 fixture 到 formal adoption 的执行合同：一处是 post-READY 时序与具体接口未完全复原，另一处是 fixture 前置检查与 formal adoption 形成循环依赖。计划的根因主线、验收规模、同版本域、资源边界和 r18f 归因限度不需要重写；不据此重开 O1–O3，也不建议新工具链或新 Oracle 循环。

## 1. 范围与证据口径

本次完整读取并以磁盘当前内容为准：

- 计划：`docs/plans/v25-b1-closeout-root-cause-and-convergence-2026-11-21.md:1-537`，下称“计划”。
- 基线：`prompt-exports/oracle-plan-2026-11-21-153448-b1-20b961-e5f2.md:112-702`，仅 Generated Plan 后的 GPT 正文；Opus 当时 `provider_error`，无正文，前置 prompt 不计入基线。
- 裁决：`prompt-exports/oracle-plan-2026-11-21-154134-b1-20b961-92fc.md:1-330`，读至 `End of Oracle group`；本次两路均完成。Primary 开头“单路”自称与实际组状态冲突，计划 `:298`、`:507`、`:533` 已正确纠正。
- 保留台账：`prompt-exports/b1-investigation-fidelity-ledger-20261121.md:1-29`，21 项均已逐项对账。

仅做了 2 次根外 shell 只读 spot-check，没有写 W：

- C46/C49：`W/prompt-exports/v25-b1-r18i-item1-source-coordination-20261120-01/ACTIVE-CONTEXT-CHECKPOINT-{46,49}.md`，核 fixture 发行、finalF、许可和 adoption。
- E04：`W/docs/plans/v25-m1-b1-closeout-deep-plan-2026-11-13.md:1-25,228-255`，核 FULL1/FULL2 共同域和 lane 特有身份。

W 展开为 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。本 critique 不实施、不改计划、不运行 gate/PG/provider/Git，不控制目标 session，也不把历史 checkpoint 当作新的运行授权。

## 2. 必修

### M1．复原 fixture 的 preF／post-READY 精确顺序，以及 `allpins`／`receipt-pin` 接口

**定位与证据**

- 计划 `:163-164` 写成：`exactPID issuer` →“完成原授权的 preF 发行/记录”→ 独立 `identity/age/final freshF` → 唯一 `receipt JSON+LF`。
- 计划 `:405` 的“每次调用”规程又写成：`READY` → `exactPID issuer` → 独立 `identity/age/freshF` → 唯一 `receipt JSON+LF`；这里连 preF 发行/记录也不再出现。
- C49:7 记录 source22/tool21 已在原 PTY 前发行，并明确“Do not rerun publisher or issue source/tool again”。C49:13 的当前 fixture 顺序是：准备全部 preF root records/authorizations → 原 root-held PTY → 同次 READY → `issuer02 explicit exactPID` → 独立只读 `pins/identity/age/freshF` → **ONE `receipt-pin JSON+LF`**。C46:58 同样要求 `final identity+allpins+age/F−R` 和 `ONE receipt-pin JSON+LF`。

**影响**

计划把 finalF 本身放在 READY 和原许可发行之后，这一点是正确的；问题在相邻步骤被两处摘要改写得不再等价。实施者可能把已消费的有限 source/tool 发行误当成 READY 后再次发行，或按 `:405` 漏掉 preF 记录。去掉独立 `allpins` 还会削弱 finalF 前对正式 accepted pin、动态目标和内容集合的最后核对；把 `receipt-pin` 泛化成任意 receipt JSON，则可能改变原 PTY 输入合同。上述任何一项都可能重新制造本计划要避免的 identity/pin/bytes 拒绝。

**最小纠正**

1. 同步修订计划 `:155-169`、`:401-408` 和人工签核 `:413`，不要只改一处。对当前有限 fixture 明确写成：先完成并核对全部 preF root records/authorizations 及已发行的有限 source/tool 许可，不重复 publisher/source/tool 发行；随后原 root-held PTY/stdin → 同次 READY → exactPID issuer02 → 独立只读 **allpins＋完整 identity＋age＋freshF/F−R** → 唯一 **receipt-pin JSON+LF** → 实际终态。
2. 明确保留：**finalF 在 READY 与原许可发行之后，不得挪到 PTY 前**；pin 不符与身份不符、超龄、容量不足一样按原规则停止。
3. 对未来 PREFIX/FULL 不硬编码旧 qid 或旧发行工件；从当时 active handoff 映射同一原合同步骤。这里只复原接口，不增加发行、receipt 或写入权限。

### M2．拆除“fixture 前必须已有 formal adoption”的循环，并恢复完整 adoption 域

**定位与证据**

- 计划 `:369` 已正确区分：fixture 前需要的有限 source/tool/owner/reserve 许可必须先满足；fixture 后才做完整 adoption，且不追认旧执行。
- 但计划 `:399` 又对“每次调用”一律要求“source/capture/formal adoption 的真实依赖有效，原 consumer 接受”。执行索引中 C4 是有限 fixture，C5 才是 adoption，且 C5 依赖 C4（`:468-469`）；因此 `:399` 在字面上要求 C4 先取得 C5。
- C49:7 的 fixture source/tool 许可明确是 `execution_authorized=false`、`source_adopted/domain_complete=false`；C49:13 把 formal adoption 放在实际 fixture terminal/consumer/readback 之后。C46:56 同样保留这些 false 状态，C46:60 的完整名称是 **formal `source/current/seven-domain/tool adoption`**，并非只有 source/tool 两项。

**影响**

按当前“每次调用”规程，有限 fixture 无法在不伪造 formal adoption 的前提下启动；实施者只能跳过检查、提前 adoption，或把有限 fixture 许可误提升为运行/PREFIX/FULL 权限。另一方面，`:369` 的“完整 source/tool adoption”简写还可能漏掉原合同的 current 和 seven-domain，形成“fixture 成功但正式采用域不完整”的新资格缺口。

**最小纠正**

1. 将 `:399` 拆成两种前置条件，不再对“每次调用”使用同一 formal-adoption 谓词：
   - **有限 fixture 前**：核对原 stage2/capture 等实际依赖，以及当次有限 source/tool input-use、owner/reserve 等许可和范围；保持 `execution_authorized=false`、`source_adopted/domain_complete=false` 等原状态，不要求完整 formal adoption。
   - **PREFIX/FULL1/FULL2 前**：分别核对各 lane 当次完整 formal adoption、实际执行准入、source/capture 和容量资格；有限 fixture 许可不得转借。
2. 将 `:369` 及 C5 `:469` 的完成条件改为原合同的完整 **source/current/seven-domain/tool adoption**，并保留“fixture 成功不等于 B1、不追认旧执行、不改变历史 accepted 证据”的边界。
3. 不新增资格层级；只让计划 `:369` 已声明的有限许可／完整 adoption 区分在 `:388-413` 的调用规程中真正可执行。

## 3. 可选

### O-1．消除“单一执行包”的残留命名歧义

计划 `:181-199` 已按 O1 明确“一套冻结输入”复用现有图、pin/readset/handoff，只有缺载体字段才用单一 sidecar；但 `:230` 仍称“单一冻结执行包”，`:368-369` 仍称“单一包封版”。正文虽能解释这些词，残留名称仍可能让实施者复活已否决的强制 `execution-package.json`、schema 或新准入层。

最小纠正：只把这些标签统一为“**一套冻结输入（现有载体，条件性 sidecar）**”并互引 `:181-203`；保留全部字段、图、实际 readset、版本和证据要求，不为简短而删细节。

### O-2．把 FULL 中控制面失败的 episode 结局写成显式交叉引用

计划 `:247-249` 已规定集中修复后复发或新结构性阻塞即本轮 INCOMPLETE；但 `:250` 对 FULL 中暴露的控制面问题只说“先保留、分析再处理”，可能被误读为同一轮还能再修一次。裁决 GPT `:269-272` 要求停止该 episode，后续尝试须有针对根因的新证据和原授权。

最小纠正：在 `:250` 直接引用 `:247-249`，写明当前 episode 以 INCOMPLETE 收尾，必要 cleanup/UNKNOWN/PG 责任继续；不因 FULL 阶段、换 qid 或换标签获得第二次集中修复，也不默认新增 Oracle。此改动只消除歧义，不改变已裁 O3。

## 4. 重点核对后无需纠正的内容

- **同版本共同域与 lane 特有 SHA：保留。** 计划 `:220` 与 E04:246-248 一致：共同 source aggregate、规范/策略及 SOURCE-FINALIZATION 共同输入 pins、Python provenance、批准 external declaration SHA、三函数 bytes 必须相等；各 lane 的 spec/owner/caller/package 实际 pins 分别记录，因绝对路径不同不要求整个文件 SHA 相等。candidate_key、home/workspace/target/build/binary/PGID/birth 和真实 metadata 也分别记录。不要把 lane 路径差异误写成共同域漂移，也不要用整个 lane 文件 SHA 取代共同域比较。
- **r18f 历史首错：保留现有限定。** 计划 `:75`、`:123-124`、`:491`、`:514` 明确原异常链未保存、两个 stderr 为空、历史首错未知；只确认 sampled current 4GiB 与 lifetime `ru_maxrss` 2GiB 的预算域错配，不把它或 `guard_calls==2048` 宽归因成唯一历史首错。裁决 Primary `:148` 的“首错依次是”简写没有被计划采纳，计划 `:514` 已明确拒绝该宽归因。
- **finalF 的大方向：保留。** 计划 `:163-169` 已把 final freshF 放在同次 READY 和原许可发行之后，而非 PTY 前；M1 要求修的是相邻发行、allpins 和 receipt-pin 的精确性，不是把 finalF 再移到另一阶段。
- **O1/O2/O3：不重开。** 计划 `:296-306` 已记录两路完成、选择、assumption 和推翻条件。本次没有发现满足推翻条件的新证据；上述修正都是执行保真与内部一致性纠错。

## 5. 对账结论

除 M1/M2 所指执行规程外，指定 GPT 基线的实质章节和 21 项 ledger 均在计划中有对应安置，或已按两路裁决具名替换；未发现需要恢复强制 execution-package、五态状态机、新通用 runner、额外 FULL 层级或重复同版 controls 的理由。计划也保留了原验收数字、128MiB 修约、异常链、UNKNOWN/PG/cleanup、容量和中断责任。

本结论仅是指定材料与三处具名原合同 seam 的一次有界 critique，不声称重审 W 的全部代码或全部历史日志。
