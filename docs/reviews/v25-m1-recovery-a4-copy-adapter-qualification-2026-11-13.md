# A4/B1 复制适配：唯一一次廉价资格结果

2026-11-13。**原结果 PASS_COPY_SEAM_ONLY；完成后 STOP，root 独立验收 PENDING。B1 UNVERIFIED / M1 INCOMPLETE。** 严格执行已授权 ONE exact `/bin/sh .../RUN-QUALIFICATION.sh`，没有重试、源码修正或第二批。PG未取得，责任RETURNED_UNUSED；无Cargo/provider/full/入口23/R4/pack/restore/Git写。

**Oracle reconciliation**：指定导出已用用户给定逻辑绝对路径read_file完整读至End marker；物理4066 bytes / SHA `549f2f23adbe53d2f7296982a787a46b6d32acd4c94252b32284b94acfd2c344`。1/2 lane完成：GPT无material finding；Opus provider失败，无意见。沿用root协调日志最新节的逐claim静态accepted与运行义务，不重做一般review。以下仅记录本次运行事实，不代root独立接受。

## 启动、输入与真实工具终态

运行根为当前明确worktree `v25/m0-baseline`、HEAD324ca7396b7f72ce5de8555766162bed618a630f。启动前actual exit0核旧实施manifest `47800ab3187e2bb86027c49f8ec2ffb779b95ad347bf009c524e6710cd7b9c34` 全16 delivery pins/modes、4源码after、9只读依赖、33资格输入、批准解释器link/target与Oracle导出；qualification-01及本次capture/seal目录均不存在。原5206-byte三文件patch、最终25566-byte四文件diff58ecbfc…、测试19906/f458f445…保持。

唯一实际argv为 `['/bin/sh', '/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-recovery-a4-copy-adapter-implementation-20261113-01/RUN-QUALIFICATION.sh']`，cwd为本worktree；清洗environment与已核QUALIFICATION-COMMAND-v2.json完全一致。轻量捕获层仅stdlib预检、0700/0600/O_EXCL记录与fd redirection，然后同PID execve进入该精确argv，没有增加长期parent或修改原有限owner。whole recipe PID/PGID 95528 / PPID 93560，birth NOT_CAPTURED。

Native launch chunk7eab84 / session68671，终态chunk383f38，actual exit0。工具单独stderr与whole-recipe reap字段NOT_CAPTURED_BY_TOOL；没有用内层reap回填。独立保留whole recipe stdout1880 bytes / SHA `c19211f9e8485257c43fa36152fceaa9bf2cb49d49fa1c52eebb7ba37757ffe6`，stderr0 bytes / SHA `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`。完整argv/env/process记录及工具原返回在qualification-execution-01/。

原finiteowner监控留在guard外；A4与B1两个实际child argv都带原sandbox-exec deny-network profile、零allowlist，批准basePython3.12.11 -I -S -B，实际argv/cwd/env已与固定spec逐项相等。没有网络canary/API探针或真实provider请求。

## 原运行结果与控制覆盖

原qualification-01/qualification-result.json及controller/result.json同bytes：1880 / SHA `c19211f9e8485257c43fa36152fceaa9bf2cb49d49fa1c52eebb7ba37757ffe6`。精确CA01–CA28齐全，A4/B1原child facts拼接与controller结果相同，原stdout逐份等于对应facts/result的canonical bytes＋LF，全部原stderr为空。没有把任意非零当作负控通过。

- CA01–CA05实际完成A4默认18、默认29及旧validator拒绝、B1显式29→18、原7项整份输出byte相等。
- CA06–CA12缺/错pins/阶段精确拒绝b1_a4_copy_candidate。
- CA13–CA23完成A4/B1-only/lock bytes漂移、extra/缺文件/symlink、缺源lock、recipe/root/pending-lock精确拒绝；真实copy源拒绝项的目的workspace不存在。
- CA24–CA28完成身份/owner source/recipe副本隔离、原方法与自然import origins、显式单次接线。

两份实际原copy-order-controls.json均3087 bytes / SHA `b8cf38e1650f64b9bc40c0eaf3a0cc3f15cd70b6a0e5c31ca8ad3e278905ce19`，整体bytes相等；7原IDs为real-workspace-db-file-and-directory、missing、extra、duplicate、bytes、symlink、inherited-pending-lock-filter。原missing/extra/duplicate/bytes精确reason均a1_copy_destination_identity_mismatch；symlink精确a1_cache_tree_symlink；正控18行，pending无lock17行并真实恢复为18。两处有意extra.rs symlink均保持真实link类型/target，不chmod或改造为普通文件。

## 原进程、cleanup与资源

| 原owned命令 | 原owner PID | 真实child PID/observed PGID | 原elapsed ns | exit/cleanup |
|---|---:|---:|---:|---|
| controller | 95528 | 95589 / 95589 | 1480404750 | 0 / reaped,GONE,errors[] |
| A4 | 95589 | 95591 / 95591 | 446505834 | 0 / reaped,GONE,errors[] |
| B1 | 95589 | 95594 / 95594 | 841720459 | 0 / reaped,GONE,errors[] |

三份原terminal均timeout=false、cancelled=false、resource_reason=null、monitor_failure=null、terminal_evidence_errors=[]、found_after_leader_reap=false，无TERM/KILL请求。原owner result含真实spawn identity/observed PGID，raw size/SHA与普通stdout/stderr、owner partial文件逐项相等。Birth未捕获，未补造；whole recipe只保留工具实际exit字段，未将controller清理冒称whole recipe清理。

原6个资源样本：max command-group RSS38,420,480 bytes、max sampled scratch6,422,528、min free17,742,114,816。完成后qualification＋whole capture分配6,987,776 bytes（封存汇总前实测），低于128MiB。原child15s/controller240s/total1800s、RSS2GiB/output32MiB/free8GiB未改；128MiB仍是完成边界检查。RSS为原命令group采样阈值，既非hard allocation limit也非B1 full的outer-owned证明，不能外推完整source_controls或full资源验收。

## 封存与root只读入口

新输出仅原实施私有根下qualification-01/、qualification-execution-01/、qualification-seal-01/及本新报告；全部原实施/proposal/失败证据和正式源码未写。BEFORE/AFTER实际52项受保护源/工具/实施工件/held协调日志的bytes与列明stat字段全等、解释器link相同；没有新source aggregate capture，也没有扩大为xattr核验。

新sealed manifest位于qualification-seal-01/DELIVERY-MANIFEST.json，配套ARTIFACT-INVENTORY.jsonl保留新运行树完整实际文件bytes SHA、目录、mode/owner/stat与有意symlink target；仅inventory/manifest两项自身排除。旧实施16member清单不覆盖，新manifest单列本次三个新增runtime目录。root只读入口详见qualification-seal-01/READONLY-PATHS.md：直接读取原qualification-result、三份terminal、各owner_evidence_prefix原intent/result/partials、原commands、两份copy-order-controls和whole recipe captures即可，不新增auditor、不重放测试/evaluator/seal。

本次只授复制接缝范围；root独立验收未执行。完整source_controls、新候选入口/R4核准及两套分别调度fresh FULL仍是后续义务。B1 UNVERIFIED / M1 INCOMPLETE，SQL_LOAD_ORDER=N/A。交付后STOP；源码/共同日志继续由root按已有hold管理。
