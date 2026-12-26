# v25 M1 C2 合同准备检查点（2026-11-11）

C2 pair `559321AB-0709-41F2-A4E4-6F70C8344691` 已 Completed；正式 C2 为 **NOT_STARTED**，M1 **INCOMPLETE**。本次没有 C2 产品实施、编译、业务执行或 PG，也不把静态映射算作 Done when 通过。

私有包：`prompt-exports/v25-m1-c2-contract-preparation-20261111-01`。MANIFEST 70079 bytes，SHA256 `374cc6c6ee773bcfc48e09dd676939d083b729e3b606e4ed253944943d1d3d85`，193 个封存文件；另外明确排除 manifest 自身、detached seal、最终进程退出后 receipt，实际共196文件。

协调者独立执行：`prompt-exports/v25-m1-archive-resume-coordinator-20261111-01/c2-private-preparation-independent-06/command.json`，实际 audit exit0，stderr0，自有进程组已消失。已核：

- 精确文件集合及逐文件 bytes、mode、uid/gid、device/inode、mtime/ctime、NOFOLLOW xattrs，审计前后保持；当前91项原始读取集合逐项保持。
- 18份受管静态命令 receipt（含最终封存）及其36份原始日志、7份只读 Git 命令及14份日志；25个进程组当前均消失。原 timeout/-9、schema错误、错误hash域和动态文档漂移等非零结果保留，不改成成功。
- 12项 Done when、23合同族、798个唯一拟新增用例、516个原源码分支义务；4488个原函数位置引用。用例仍 implemented=false、接口 UNBOUND，分支仍 covered=false。
- 全部3606个 v5 和24794个 v6 原文件/JSON pointer及双 canonical hash；13条描述性负控保持字符串语义，expected projection 从原值重算，不用 null 替代大值。
- 六 delta 原始四字段文档 hash 均与冻结引用相等，原错误 trace-only 解释另由 correction supplement 更正；原规则/normalizer/v5未改。详见同日 delta-reference-domain 文档。
- 15条未来命令全部 UNEXECUTED；没有已实现入口或可冒用的 formal release。

`COMMAND-PROVENANCE-LIMITS.json` 明示早期 setup/read/display helper 缺完整独立私有 raw、PID/PGID及当时清理记录。本检查点接受其私有准备包完整性，**不声称所有历史命令符合完整取证要求，不追补历史，不授正式 C2 PASS**。

协调者 audit01 因重复计算大输入 SHA 超45秒被有界终止；audit02–05为协调者对 expected projection、矩阵用例、If test及未来命令状态 schema 的误读，失败原日志均保留。audit06缓存原文件身份并按实际 schema 核合，不修改生产包、不执行生产 helper或业务 oracle。

正式实施仍依赖 B3/C1 等已验收接口；后续必须由 pair 在依赖放行后绑定真实 Rust API，实现全部 Done when，再独立验收，不能将本文作为正式放行。
