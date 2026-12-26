# B1 分支迁移 addendum — 2026-11-15

## 事实

- 用户指令：复制一个新分支继续 B1 收尾，不得在原分支继续。
- 原分支：`v25/m0-baseline`，ref `324ca7396b7f72ce5de8555766162bed618a630f`，未移动。
- 新分支：`v25/m1-b1-closeout-2026-11-15`，从同一 commit 创建并切换；HEAD 仍为 `324ca7396b7f72ce5de8555766162bed618a630f`。
- worktree：`wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b`，路径未变。
- 候选 aggregate：`755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`，未变；source750/closure46、已接受 q05/fresh278/业务域未重开。
- 本轮未 Git commit/push，未切 main，未执行 B2。

## 身份解释

Oracle 两路一致：branch 名是可移动的 execution provenance，不是 source/candidate identity。身份由 HEAD commit、worktree 路径、aggregate、各文件 path/size/SHA 决定。因此：

1. 原计划第 5 行 `branch v25/m0-baseline` 保持原字节；本 addendum 前向记录迁移，不修改原计划。
2. 后续 r12 容量文件、W06 最终包、FULL1/FULL2 receipt 的 `provenance.branch` 使用 `v25/m1-b1-closeout-2026-11-15`，同时保留 HEAD `324ca73...`、worktree 路径和 source pins。
3. 旧分支上的历史 receipt 不追溯改判；它们仍按原 branch 解释。
4. 若最终静态审查发现某 consumer 以 branch 名做身份比较，该 consumer 必须先修订为只比较 HEAD/worktree/source pins，或具名 BLOCKED；不得用分支名变化否定已接受源码字节。

## 非授权

本 addendum 不构成生产 launch、lane authority、release、Git 提交或 M1 完成；B1 仍 UNVERIFIED，M1 仍 INCOMPLETE。
