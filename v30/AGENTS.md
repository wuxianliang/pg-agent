# V30 开发入口：K0–K4 每张卡都适用

继承[根约定](../AGENTS.md)和[工作树与候选归档纪律](../docs/runbooks/worktree-and-candidate-retention.md)。以下是开发资源检查，不是产品运行时依赖，不改技术卡、验收分母、写集、LoopX 身份或授权。三条实施路线均适用；接续旧卡先查已有树、输入及保留记录。

1. **计划与审查**：只读默认不开树；计划写出唯一写者、峰值空间、输入来源、临时输出和收尾责任人。禁止把工具链、锁定输入或下游 fixture 放在其他任务的临时工作树里。
2. **开工**：主代理在仓库根运行 `python3 -B tools/retention.py preflight --peak-gib N`（N 为同卷预计新增峰值，向上取整；新建树加 `--new-tree`）。K0.2 重建 Vigoo 预估不得少于 8 GiB，另保留 10 GiB。预检失败先串行或缩小临时占用，不动锁、证据或测试标准。检查实际使用的 Blood kit、Cargo 源替换、WIT、Wasmtime 和 pgembed 是否独立稳定；V29 仅作对照，不能把 V29 的 scratch 变成产品依赖。
2.1 **临时目录固定位置（2027-01-02 起）**：V30 的临时文件一律写到外置卷 **`/Volumes/develop/temp/pg-agent/`**（本次会话授权；卷名是 `develop`，不是 `develops`），不在仓库卷、`/private/tmp` 或用户 `TMPDIR` 下另建。开工前 `mkdir -p` 并保持 `0700`；每张卡在 `<该目录>/<卡号>-*` 下建自己的 scratch，收尾时按卡号汇报保留/回收，遵守第 3、4 条。**容量预检按实际落盘卷判断**：scratch 在该卷时，`preflight` 的同卷峰值以 `/Volumes/develop` 的空闲量为准（`df -h /Volumes/develop`），仓库卷只剩版本库与小工件，不得再用仓库卷空闲量论证构建可行。已迁走的输入：pgembed 现位于 **`/Volumes/develop/Projects/pgembed`**（旧 `/Users/wxl/Projects/pgembed` 已不存在），`--pgembed-source` 必须指向新路径；不要把 `~/.local/share/pg-agent` 的冻结离线输入复制到该卷。
3. **交付、换代、失败或中止**：按卡号在已有交接记录中列出本次树与候选 ID、保留/待归档/已验证归档/已回收、消费者、负责人和复查点；未产生则写“无”。失败和旧候选不等于缓存；不能让上次构建冒充独立复建。提交前运行 `python3 -B tools/retention_hook.py` 核暂存区，主代理同时核本卡实际验证与资源处置。
4. **退役**：先按手册执行 `preserve-md` 和 `retire-check`，范围包括 ignored 和缓存内的 Markdown。归档要做远端回读与 `compare-restore`；不在测试中联网，不覆盖任何旧档。没有本次清理确认，或存在未解决依赖，只记录并保留，不删树、不杀进程。资源待办不替代或改判技术验收。
