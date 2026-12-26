# v25 M1 B1 prefix-03 内存后续计划

2026-11-13。B1 UNVERIFIED / M1 INCOMPLETE。本文件补充 r2 的 W2A/W3，不改写已冻结的 r2、coordination log、旧源码或失败证据。用户授权的 Oracle → design critique → 修订 → 实施已经执行；本次记录实际前缀失败后的窄诊断和测量修订，不新增 Oracle。

## 当前已证事实

- 工作区为 `rp-worktree-v25-m0-baseline-68610da6-7baf963d`，分支 `v25/m0-baseline`，HEAD `324ca7396b7f72ce5de8555766162bed618a630f`。失败候选仍为 749 / `e14a181bff6316ab9fff597a9f0b80fe8fdeeb2c3884eea8286b35bf0fdcc631`。
- `finalized/prefix-03` 实际完成 266 条命令，包含 23 条编译命令；第 267 条 `a2-full-224813` 未启动。A2 原 prepare/verify 已完成，A3 journal 目录 0..28 已生成。原始 A3 最终输入、prior seals、AFTER、专用诊断停点未到达。
- 原 Guardian 的 sample 004976 记录 owned RSS 2306867200 B，超过 2147483648 B 共 159383552 B；worker RSS 为 2265481216 B。prior-begin 至触发约 46.246 s。没有 heap/census/中断栈，不能唯一归因于某对象或某行。
- 实际 worker -15、Guardian 2、foreground 1。原始 native cleanup 为 GONE/reaped/errors[]，266 个 nested terminals 与预期退出码一致。owner postflight assertion 保持失败；PG 未取得不等于成功交还证明。
- 独立失败审计 actual exit0，仅表示 `FAILURE_EVIDENCE_VALID_PREFIX_NOT_ACCEPTED`，绝非运行 PASS。FULL1/FULL2 均未启动。

## 已完成与剩余工作

- [x] 封存失败 prefix-03 原始运行及闭合交付。
- [x] 独立检查完整目录成员、hash/已捕获元数据、266 命令、admission、4977 个 Guardian samples、947 个 inner samples、原清理与缺失项。
- [x] 只读检查引用存活及原始调用顺序，形成有界诊断。
- [x] design agent 对后续测量/窄修方向提出 F1–F7 批评；root 已完整读取并采纳下述修订。
- [ ] 新私有 measurement-02 的修订配方、具体静态 harness/argv/pins 已交付并经 root 检查。
- [ ] 原启动门槛恢复后，单独调度有界 A/B 测量。
- [ ] 按测量证据决定单次 W2A GC 候选；再做适用 controls、新 source aggregate 与新候选核验。
- [ ] 只有新候选受检后才单独释放 fresh W3A prefix；独立通过后再 FULL1 → 完整独立审计 → 条件 FULL2。

## 采纳的 design 修订

1. 首轮仅 A/B：相同原解释器/flags/env/imports；两组在同一位置 import gc，只有 B 在原 requests/coverage 两个释放赋值之后、原 A3 prepare 之前调用一次 `gc.collect(2)`。这是有限筛选，不是唯一因果证明。
2. 标记只记录 monotonic 时间、浅层数量、GC 返回数量及耗时。与原异步 outer/inner 采样区间关联；不得把邻近 sample 写成某时刻的精确 RSS，不增加监控器。
3. 禁止将历史边界 RSS 与冷测量相加或相减以估算生产余量。owned 与 inner 分别按原域检查；采样峰值不是硬内存上限。两组冷启动都通过时，生产故障仍未被复现。
4. 保留原 helper 子进程自身 frame/profile 校验、固定输入身份、blocked=false 与原始工件。披露有限父调用路径不同，不通过 padding、wrapper、trace 或新框架制造整条生产栈相等声明。
5. A2 固定 identities 必须精确。A3 fixture 用完整原 size/SHA；逐组检查原 ID/count、工件完成和实际返回路径。不同 fresh root 的 A3 request 原始 SHA 可不同，不做路径归一化。
6. C(expected ablation)/D(A3-only) 均延期，只有明确未解诊断问题才另行调度；不加 matrix surrogate、expected spill/restore、case-phase handoff、第二个 GC 位置或新通用证据框架。
7. 基础设施/清理/监控/来源失败即停止整个测量。A 在释放/collection 分歧点前失败，不跑 B；A 在其后资源失败且原清理干净时，可在新的原启动门槛通过后跑 B 一次。B 失败停止该 GC 候选；不重复原样失败、不自动运行 C/D 或生产前缀。
8. 成功 arm 在 driver 267 前停止。有限工件不能填补 evaluator、seal、AFTER、consume、A4、PG 或 284 条正式验收。

## 当前执行阻断

原 synthetic Guardian 同样强制 13 GiB 启动余量。有限测量 preflight 实际 exit2：可用 12649644032 B，要求 13958643712 B，不足 1308999680 B。零 arms、preparers、helpers、Guardian 被启动。root 后续独立 df 约为 11.8 GiB；已请求释放至少 2 GiB，同时继续不依赖空间的审计与静态修订。

有限测量使用的原 `Guardian(mode='synthetic')` 另有 30 秒 wall 上限，inner command 的 240 秒不能覆盖它。保留该更早截止；若 A 在释放/GC 分歧点之前因此中止，整组停止，不通过改模式扩时或启动 B 重试。冷测量是否能在该原限额内完成尚未实测。

不删除/归档/压缩原证据，不降低启动余量，不绕开 Guardian，不改 owned/inner 各 2 GiB、command 240s、output 32 MiB、run free 8 GiB、scratch 6 GiB/5.5 GiB abort 等原守卫。恢复执行需要实测空间达到原门槛及具体 runtime 输入就绪；本文件不把时间经过当成条件满足。

## 具体工件

以下路径均相对于本工作区：

- 原闭合失败：`prompt-exports/v25-m1-b1-validation-preparation-20261113-01/finalized/prefix-03/failure-delivery-02/CLOSED-FAILURE-DELIVERY.json`，19632 B / `a953405fc05ba0130fb95a292376d5877671e1b24b7bfba93e4f73c84d04f579`。
- 独立审计：`prompt-exports/v25-m1-b1-prefix03-independent-failure-audit-20261113-01/INDEPENDENT-FAILURE-AUDIT.json`，9569 B / `3d6f74ee3ad26d67892bd85d014a4bbe36e9ce8a17e78f139ebca5014f773b35`。root 已核回执及 actual exit0 terminal pins。
- 诊断：`prompt-exports/v25-m1-b1-prefix03-memory-diagnosis-20261113-01/DIAGNOSIS.md`。
- 原有限配方及真实阻断：`prompt-exports/v25-m1-b1-prefix03-memory-measurement-20261113-01/CLOSED-MEASUREMENT-DELIVERY.json`。
- 批评：`docs/reviews/v25-m1-b1-prefix03-memory-followup-design-critique-2026-11-13.md`。
- 修订配方预定域：`prompt-exports/v25-m1-b1-prefix03-memory-measurement-20261113-02/`，交付前不能宣称可运行。

没有新源码修复或生产 PASS 声明；没有暂存、提交或推送。原 B2→B3→C1→C2→C3→C4→C5→G 依赖仍未完成。
