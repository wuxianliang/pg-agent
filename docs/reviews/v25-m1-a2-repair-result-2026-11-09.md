# v25 M1 A2 修复候选与资源阻塞 Result（2026-11-09）

**A2 UNVERIFIED，M1 INCOMPLETE；milestone_acceptance=false。** 审查修复源码和小型探针已完成本轮交接，完整A2入口由协调者实际运行后在缓存复制前因磁盘门槛退出2；没有生成本候选的产品build identity，不能放行A3/正式A4/B1及后续依赖链。P0/A1历史放行保持，不把模块探针或Python/reference当新Rust产品验收。

## 1. 候选、执行者与Git

| 项目 | 实际值 |
|---|---|
| 物理worktree | `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d` |
| binding | `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` |
| branch / HEAD | `v25/m0-baseline` / `324ca7396b7f72ce5de8555766162bed618a630f` |
| upstream | 无；没有切换/修改/推送main |
| A2 pair | `1AB56FD1-2B39-4D33-8394-C04459C21DD0`，本次修复run `F00F02F2-713E-477B-A5BC-AF22AD22027B` 已Completed |
| 当前source | 662文件，aggregate `2ee0b6efc62e67beca3b6cec76417ba59e34c16fa1b4b1d2da8be5173412b073` |
| source核验 | pair before=after=协调者实际current；独立完整入口outer before=after=current也相同；Python provenance相同 |
| 新产品build | **未产生**；Cargo命令0，没有新cargo-home/target，不能引用旧driver绑定新source |
| Git动作 | 暂存区为空；未暂存/commit/push/amend/切分支；M1尚不满足milestone提交条件 |

pair完整文件清单、逐R01–R21状态、实跑命令与剩余限制：`prompt-exports/v25-m1-a2-20261109-01/review-repairs-01/finish-01/freeze-01/handoff.md`。完整662文件对象与Python provenance在同目录。协调者独立核身份及源码控制原始日志的记录为 `prompt-exports/v25-m1-continuation-coordinator-20261109-01/a2-repair-independent-audit-01/result.json`。

## 2. 修复与实际局部验证

原唯一A2代码review仍按[逐项对账](v25-m1-a2-review-reconciliation-2026-11-09.md)处理，没有重做P0/A1裁决或重复review。所有accepted修复已交付源码；各项**完整产品验收仍pending**。主要修复包括binary64最短表示/偶数舍入、Python数值与语法首错/bytes入口、surrogate顺序、原始wire/token/span证据、精确错误分类、arena stats及真实canonical bytes、准备前身份和连续闭包/provenance检查、私有policy构造、显式坏int_limit和registry精确投影集合。

R02的未闭合深度错误经过固定libpython scanner/raise_errmsg反汇编、固定头文件/JSON decoder与实际路径预算调查修复；保留合法9997层接受域，不按case名单改变cap。R11按[独立责任澄清及双lane全主张对账](v25-m1-helper-resource-clarification-2026-11-09.md)落实固定helper profile、完整request/int policy、实测调用链/帧深、资源分类与阻断。helper结果仅`oracle_complete`，显式`product_differential_complete=false`、`registry_qualification=false`。B3的真实constructor/_freeze/match_pin/match_tool责任仍待B3，HR-N4/N5不冒充A2完成。

实际局部检查：

- pair最终源码控制exit0：8 ID/误域控制、7 oracle失败、48失败比较、4 J正常正控、20 review控制（96 registry投影/425小型规格）、9 helper诊断观察/22负控；三个helper进程exit0/group gone。协调者重读全部相应日志size/SHA及完整身份，独立完整入口也重新执行了这些控制。
- pair真实canonical模块std-only：504 scanner预算边界＋13,302定向case零差异，compile/replay exit0；rustfmt exit0。**不包含正式types/driver编译**。
- 协调者真实模块std-only formatter：24,872唯一有限bits与Python repr精确bytes零差异；binary SHA `a5071e49879cbd4339f07cb2ed953a93f169c67f3fe131835855db9472e98782`。
- 协调者同258项编码集合修复后独立compile/run exit0、零差异，source/tool before=after；binary SHA `6fd63c7753271670ebcb39e96c972f006c59301cfd883beaa1959fcbdb3d289f`。前一轮实际两项prefix差异及协调者自己的J期望生成错误均单列保留。A2 harness原J条件表达式正确，未登记不存在的产品缺陷。

上述模块二进制只绑定各自私有模块副本，不构成整个662文件候选的产品build。原candidate-01完整差分FAIL/6项及旧候选、receipt、审查快照、失败现场全部保留，不拼接不同候选PASS。

## 3. 协调者完整入口实际UNVERIFIED

精确argv见 `prompt-exports/v25-m1-continuation-coordinator-20261109-01/a2-independent-repair-01/outer/command.json`。在实际worktree用现有venv、离线/不sync/no-env-file环境运行：

```sh
/Users/wxl/.local/bin/uv run python v25/tests/test_m1_a2_contracts.py \
  --seeds 0,1,25 \
  --prepared-cargo-home /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-a1-20261109-01/cargo-home \
  --evidence-dir /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-continuation-coordinator-20261109-01/a2-independent-repair-01/batch
```

该目录已存在，**不可重用或覆盖**。后续须用全新私有目录。运行约35.5秒，实际exit2、无timeout/cancel、group gone：

| 记录 | 实际值 |
|---|---|
| stdout | 105bytes / SHA `c5ffbc64b557cfc322f1aa2b029a803dcf5a83d0a8b346334bb63c12b63ead76` |
| stderr | 0bytes / SHA `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| result | `UNVERIFIED / a2_disk_floor` |
| inputs前free | 2,160,205,824bytes |
| cache复制前free | 1,963,917,312bytes（约1.83GiB） |
| 两处开工floor | 2,147,483,648bytes（2GiB），保持不变 |
| 已准备case | 224,813唯一request；只是输入准备，**Rust执行0** |
| request bytes | 116,453,488 / SHA `c9509a4f37cdd898c67767ee1883a9aa09bbd3acb47b9cab90691b5568e9d47e` |
| H primary | 25,210必需oracle观察，无资源失败；oracle_complete=true，产品差分/registry资格均false |
| Cargo/新产品binary | 0条/未产生 |

协调者已实际复核outer完整source/Python before=after=current、退出码与所有五条相关command记录（完整入口exit2；四个helper子进程各exit0）、十份stdout/stderr的size/SHA、case ID无重/新home/target不存在。独立审计 `.../a2-independent-repair-01/audit/result.json`。receipt见同目录 `.../a2-current-closeout-01/final-01/checkpoint-receipt.json`；它是失败checkpoint，不是A2或M1 acceptance receipt。

## 4. 保全、公开证据与剩余工作

v24相对B-M4、M0 manifests/v5/normalizer/六delta/旧baseline相对HEAD均未改。A1的648个原文件无缺失，仅授权共享build/hooks/lib及受控M1 manifest演进；原规范计划/PGNUM/anchor/v5-count和历史证据原字节保留。新源码全对象已绑定662文件身份。新公开报告及当次stdout/stderr按秘密扫描核验；**完整G秘密/保全验收尚未执行**。新当前证据目录0700/文件0600；运行后的协调者模块probe仅作原字节权限归档，不改SHA，见closeout permissions.json。没有删除历史候选/缓存/失败现场。

P0/A1 PASS，A4仅PASS_EARLY_CAPABILITY_ONLY；A2未放行，A3/正式A4/B1及B/C/G依赖链未启动。当前两个已派pair均Completed，无运行中或等待输入的agent。完整14主命令、19继承、当次M4 34项及真正M1 receipt仍未完成；不以本报告替代。

**资源解除后继续顺序：** 在当前卷腾出足够空间（建议至少10GiB，覆盖输入、隔离cache/target和独立重建），或提供足够容量scratch卷路径；先重验source/provenance/资源，再以新目录完成fresh A2全corpus/全部负控、正式types/driver编译和协调者独立验收。通过才调度A3/正式A4/B1，继续用户已授权的整个M1，不需要重新授权阶段。未提出Git集成问题，未缩减任何验收范围。无新SQL，SQL_LOAD_ORDER=N/A。
