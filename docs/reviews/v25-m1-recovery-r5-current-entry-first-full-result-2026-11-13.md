# R5 current single-frame candidate：首次 NEW full 结果

2026-11-13。**FAIL / STOPPED / HOLD；B1 UNVERIFIED，M1 INCOMPLETE。** 按当前协调 release 执行且仅执行 ONE fresh preflight + ONE NEW full；实际 full 在 `a4_workspace_file_set` 停止，完成原序列前278/284，余6项 UNRUN。没有重试、第二套 full、B2、source fix、evaluator/seal replay、provider、安装、archive 或 Git 写入。整 M1 尚未完成，不触发 milestone commit。

绑定 `wt_e291d972bddfb721be1f602c223ba24a0527c67cfe64f9c35c6bc3a3ae98169b` / `v25/m0-baseline` / HEAD `324ca7396b7f72ce5de8555766162bed618a630f`；物理根为本文件所在 worktree。RepoPrompt explicit binding 已返回并核对；批准 helper 内保留原只读 Git 身份/空暂存区观测，不做任何 Git 写入。当前 source743 / `004f946b0fd882e64482050f6e6d030e6718dc99554cbc2f65aabb6ec1e5996f` 在实际 preflight 与独立标记的 postterminal capture 相同。

## 实际失败与证明边界

原 worker `first-full-01/guardian/batch/result.json`：227 bytes / SHA `8f807dce2bbe2f0eb3f713dc6738fa8ccec904b29285e2fbe7af2b3cd13c8f9c`，exit1、compiled=true、fixture_launch_attempted=false、pg_completed=false、reason=`a4_workspace_file_set`。原 `failure-context.json`：1680 bytes / SHA `a39a2780e613b2f2256f702a79317b931de1b7649a672ce71d9501ccb3cfd16b`。

原栈为 worker main → suite.run_formal_candidate:367 → run_a4_sealed:70 → execute_a4:1037 → run_a4:46 → m1_a4_contracts.source_controls:71 → copy_order_controls:336 → m1_a4_identity.a4_source_identity:34 → validate_workspace:28 → require。`copy_order_controls` 在创建其私有空根之后直接调用未改的 A4 `a4_source_identity()`；其默认根指向当前 B1 worktree，`validate_workspace` 要求 Rust 文件 exact set 等于冻结 A4 的 `RUST_FILES`。

终态后只读差集为 expected18 / actual29、missing0 / extra11：`descriptor.rs`、`renderers.rs`、`schema.rs`、`tool_pages.rs`、`tool_results.rs`（均在 crates/pump/src/），以及 tests 下 `b1_builder_boundaries.rs`、`b1_canonical_hooks.rs`、`b1_clone_resources.rs`、`b1_contract_driver.rs`、`b1_order_invariance.rs`、`b1_ownership_cases.rs`。这与原拒绝谓词一致，支持“旧 A4 严格闭包接到当前 B1 树”的局部定位；**失败当时的集合没有单独捕获**，不得把终态观察回填为当时 raw。未修改旧 validator、复制逻辑、oracle、profile、向量或正式源码，也未授权修复。

本批实际23compile-prefix早检记录已生成（116721 bytes / SHA `695d6b83308912fb77c6f21d9df455e3edf853b3652d462dd57d94ad5f544e9c`）；旧 failed full 的266项没有加入本批。原 `prior-regressions.json`（112 bytes / SHA `6e767d10edfcddeaafc6176d2bcc5f381824ed08c91d627ca5cfc5ad8487726c`）记录 A2 224813、A3 762、3locks、seeds0/1/25、PASS；原 A2/A3 facts 与 seal JSON 已产生，分别保留于 `b1-phase-facts/`，其 pins 见 `terminal-seal/ORIGINAL-PHASE-SEAL-PINS.json`。这些是本批原进程内产物，未重跑 evaluator 或重造 seal，**没有完整 consume/独立 full 接受**。

原命令顺序前278项、expected exits、raw stdout/stderr SHA、原 cleanup、timeout/resource/monitor/terminal-evidence 状态已逐行核对；最后一项为 `required-check-mutant-replay`。剩余六项为 `python-integer-env-None`、`python-integer-env-0`、`python-integer-env-640`、`python-integer-env-5000`、`b1-caller-H42-rust`、`b1-caller-H42-original`。A4真实PGNUM24672/27detectors/229责任、完整284晚检、最终 resolution/consume 和 full resource acceptance 均未完成。原6679assertions/6634requests/607obligations/30golden/3mutants/6overlays合同未缩减；不把部分实际执行改称完整通过。

## 实际 admission、入口和原始 streams

唯一使用 reviewed NEW v2 package `prompt-exports/v25-m1-recovery-r5-current-entry-preparation-20261113-01/`。原 `PACKAGE-MANIFEST.json` 15626 bytes / SHA `c188678cde8a255a85b74c15329a58be5b641aa7fc2e555bc75308b41369231f` 的39member size/SHA/modes与初始exact set在新写入前已核对，终态又核 bytes/meaningful输入；原40文件与旧失败证据未覆盖或 chmod。active PREPARE-v2.py 9392 / SHA `fbcf9d74b2baf71a0a3812f51960af968117ff3c520205423b34d1d7d1462218` 原样运行。

实际 `ROOT-UPSTREAM-INPUTS.json`：1296 bytes / SHA `3a3e4c7221c84b39576e12aa3d4ca94d7e360951641139d8f594133877ce4373`；绑定当前 R4 raw stdout6125/47c26745…、entry receipt4902/7be40869…、当前包、source与 concrete root-first/fullentry23/R4 booleans；secondfull=false。协调log实际 pin 为106993 / SHA `c94fadba7c1af4499d395e06154bab70adfcab9083b0f8bf62b1b83f9980496a`，freeze至本报告保持原样。原 R4 raw schema 的 B1_release=false、M1_complete=false 等范围限制完整保留，没有构造新的 acceptance parser。

实际 preflight 使用 `PROPOSED-PREFLIGHT-COMMAND-v2.json` 的全部原 vector/cwd/clean approved environment，仅把末尾 upstream SHA slot 换成上述实际SHA；原 finite owner、240s、OS guard能力检查、2GiB RSS、32MiB输出、8GiB运行floor保持。actual preflight exit0、stderr0、reaped/GONE/errors[]；child22291/birth[1794505130,538510]/PGID22291，parent22230。完整 argv/env/process在 `preflight-owner/COMMAND.json`，原 owner raw/terminal均保留。

真实 fresh freeze `preflight-01/FROZEN.json`：2894 / SHA `f96c42aed8c77ae8c6fab9a08d8c06b50968e1f5d03cf686551460dd56e740b9`，记录 free24844419072 bytes；技术 release `FIRST-FULL-ROOT-RELEASE.json`：1638 / SHA `7b81bb6dab88dec04275f668e9f3710a7c34bd3319d43445972dc02dafeff372`。实际 full launch 紧接 admission，`FIRST_FULL_ONLY` 一次；无旧freeze、占位或旧failedrunroot复用。

`EXECUTE-ONCE.py` 只调用原 finite preflight owner，成功后同PID execve 进入未改的 reviewed `ROOT-OWNED-FIRST-FULL.py`。实际 tail 和 complete duplicated owner intent 经原 scanner structured/canonical扫描；preflight另保留 outer/worker scanner事实，原 Guardian/admit/inner EvidenceStore扫描保持。完整 vector及动态admit/请求/意图以本批原raw为准，不宣称 scanner 认证任意替换程序。该 adapter 以同PID fd redirection、0700/0600/O_EXCL保留整个 foreground owner 两路streams，不添加另一个长期parent或旁路process，也未改原监督loop/预算。

实际 foreground owner22230/birth[1794505128,753362]/PGID22230；直接 Guardian22310/birth[1794505135,183004]/PGID22310/PPID22230；worker22313/birth[1794505135,695817]/PGID22313/PPID22310。owner elapsed6591.664090583006s（约109.86分钟）。tool session71691终态chunk3fc333，实际exit1。原 `command-result.json` 71271 / SHA `05f6e57ef60577b28c68d9bbdd39e01498ef54d52d194b9859cfeb3cea4fc362`；actual完整argv/cwd/env及同PID记录见 `preflight-owner/FULL-OWNER-EXECVE-LAUNCH.json` 4205 / SHA `3c6c98531416cc00f4f4b92250c35af55b651c17bee015a28fd9ce213ba3fdf8`。

| 实际 stream | bytes / SHA256 |
|---|---|
| whole foreground owner stdout | 39218 / `41c798017970f3590c3941f8509cda3a6da972761453cb6bbae89a34932387d0` |
| whole foreground owner stderr | 0 / `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| Guardian stdout | 176306 / `209bbaaa6d2657e2e48549323578efc149059f42021abee26ed2f942c09cbfa4` |
| Guardian stderr | 0 / 同空SHA |
| worker stdout | 79768 / `049c03fa543a19e6c68f0b1293a13ad9c3f34d868ac808491fbc7a8e99863e4c` |
| worker stderr | 0 / 同空SHA |

whole-owner两路位于 `preflight-owner/FOREGROUND-OWNER.stdout`、`.stderr`，独立于内层streams；工具重定向后的 separate stderr未由工具单独提供，不能以此补造新的工具字段。其实际完整私有captures已经保留，不再存在上一 failedfull 的 whole-owner缺口。

## Cleanup、输入稳定性与资源范围

原 outer `outer-result.json`：152828 / SHA `11bf2fcb1cd36a06a0f6b023cd0a05b7df94b633f005917b576722e055b23f4b`，error=null、exit/classified_exit1、business_pass=false。Guardian及直接worker已reap/GONE、所有已登记group GONE、errors[]；278条nested terminal均无failed/cleanup/terminal-evidence errors。原外层owner cleanup亦reaped/GONE/errors[]、无额外signal。`launcher-failure.json` 的保守 pending PG字段保持原样，另以真实证据对账，不改历史原件。

唯一PG角色仍是 `B1_COORDINATOR_SOLE_PG_OWNER`。actual preflight NONE；原 worker fixture_launch_attempted=false、outer fixture_runtime=null；终态后 `ps` 独立观察无PG/build进程。**实际PG状态为 NONE_NOT_ACQUIRED**，协调责任在原terminal cleanup核准后记 RETURNED_UNUSED；没有真实normal/retained PG runtime可声称完成运行。私有negative/simulation证据保留，不升级为真实PG完成。

原7117个Guardian样本：max owned RSS1527693312 bytes（含原live-parent域）、max scratch4529434624、min free15719006208；已执行inner样本max group RSS444301312。start13GiB/run8GiB/scratch6GiB与5.5GiB abort/owned及inner2GiB/output32MiB/command240s/Guardian14400s/foreground14430s均未改。上述原连续样本只覆盖这次失败范围，`full_memory_pass=false`。

postterminal helper仅执行失败定位、原raw/terminal joins和当前输入读取，无builder/evaluator/fixture重建。它实际exit0、stderr0，240s有限期限；birth未单独捕获。preflight→postterminal source/external/python、tools、meaningful pin完整相同。原 worker `b1-inputs-after.json` 缺失保持缺失，不以postterminal capture冒充worker AFTER。prepared cache的125包inventory与registry index tree重新测量相同；after记录中的archive_manifest_sha256引用preflight值，**未独立重算该字段**，限制另见 `TERMINAL-QUALIFICATIONS.json`，不把此复制字段冒称二次manifest实测。外部历史metadata-only payload/压缩流证明限制不扩大。

两次终态诊断输出格式探针误把原 `outer.samples` 整数当集合而exit1，已在 `POSTTERMINAL-INSPECTION-NOTES.json`记录；它们没有启动产品、重跑full或改变任何raw。失败封存helper随后按真实schema正常结束。全部原结果、失败、模拟负控permissions/link/FIFO等保持原样，清单记录真实类型/mode，不对全batch谎称统一0600。

## 交付与停止点

私有结果为同包下 `terminal-seal/STOP-RESULT.json`、`FAILURE-LOCALIZATION.json`、`PARTIAL-COMMAND-SEQUENCE.json`、`RAW-TERMINAL-PINS.json`、`PG-OWNERSHIP-TERMINAL.json`、before/after记录、资源汇总及 `ARTIFACT-INVENTORY.jsonl` / `DELIVERY-MANIFEST.json`。manifest单独绑定本报告原bytes SHA；inventory与manifest自身明确排除，原static package manifest保持不变。清单完整封存本包静态与新runtime实物、exact membership、普通文件完整SHA、link/special类型、metadata/xattrs；不会压缩、删除或改写旧证据。

这是失败批次，只交付失败定位/cleanup/integrity；**不建立failed-audit框架，不构造成功schema、不执行root audit、不重放evaluator或seal**。root独立接受仍UNRUN；没有第二full或下一修复的权限。本次source/log hold由协调者读取 sealed交付后自行处置。下一步只由root依据实际失败决定；当前保持B1 UNVERIFIED / M1 INCOMPLETE / HOLD。SQL_LOAD_ORDER=N/A（无新增SQL）。
