WP1b 前向静态交付（v3 source / v7 seal，2026-11-14）。仅本包可供独立审计；root_acceptance=false、launch_authorized=false。未执行任何实际 lane prepare、prefix/FULL/finite、PG、生产、Git 写入或归档。旧 r3 拒绝、旧 pins/报告及全部失败 attempts 原样保留。

本文相对路径以当前 worktree 根为基准。`N = prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r5-static-v3`；`REV = …/dp2-v6/revisions/r4-corrections`；`Q = …/source-qualification/f07-sourcequal-v3`。全部 SHA 为 SHA256。

最终入口与 pins：

| 文件 | Bytes | SHA256 |
|---|---:|---|

| N/FINAL-STATIC-DELIVERY-v7.json | 250591 | `a5fcc27a6f0a71d0a27989d8c2815ed022a7d35c209b0916f40f2514d28c6989` |

| N/REVIEW-STATIC-v8.py | 6056 | `53b65c29f4ca8124df52f07248466e003cf2adf4373084147410af93788c8939` |

| N/STATIC-INTEGRITY-REVIEW-v7.json | 1658 | `d3b499b829b07d9e297be3b2eb1dcfe5447884632dc76949cad8fac1921cfff6` |

| N/HASH-CLOSURE-v3.json | 49413 | `8a85f5e3b195c3cf393fd5f419e6ade88a2042dc28010dba316f83c74c6968fb` |

| N/AUDIT-COMMANDS-v3.json | 112093 | `9f207bf84a5e11b4dadc5d239e6bbeaffb51094ca2fa26395c0a8964a57854f2` |

| N/verification-01/RESULT.json | 55892 | `994c1aa9b7e1831e8cf122c7fd85f41472218c59904dcb8c063efe23f907bd7b` |

| N/recipes/SOURCE-FINALIZATION-C01.json | 148481 | `850028426bb4d2b72e1284a4dea2922160b700b65db01925fc8cc4a68991b8c2` |

可直接重跑的只读完整性命令（cwd 为当前 worktree 根；不重放 controls、不写文件、不给接受结论）：

```bash
python3 -B /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r5-static-v3/REVIEW-STATIC-v8.py \
  --seal /Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d/prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/revisions/r5-static-v3/FINAL-STATIC-DELIVERY-v7.json \
  --seal-sha256 a5fcc27a6f0a71d0a27989d8c2815ed022a7d35c209b0916f40f2514d28c6989
```

实跑 actual exit **0**，stderr 空；核 644 个封存工件、750 source rows、3,825 个 fresh captures。静态 hash 图 85 个 JSON 文档、114 节点、347 条边无环；封存/复核仅向下引用，seal 不 pin 自身或本报告。容量 OUTPUT-SHAPES 正文的未来占位 pin 不属于实际 hash 边；模型文件自身、测量 map 和 inventory 已 pin。动态运行时路径槽不是静态 hash 边。复核记录在 seal 之后生成，由本报告固定，避免反向闭环。

最终 source/资格：aggregate `755b8a9456b1bdca20553d296d77752695ff321ddbe5aa6e85806b81a37fa5dd`，source750 / closure46；全部 active 配方、references、工具及三 lane 一致绑定 v3。

| Q 下文件 | Bytes | SHA256 |
|---|---:|---|

| CANDIDATE-SOURCE.json | 121408 | `e5aa302db16b196d395dc8938aa4ec886df975f3e2a9eb7f74c1e778bcaefcb7` |

| CANDIDATE-CLOSURE.json | 1812 | `db2b482e21101963be811edd856e5801f387f8bae28875ec22239d9641ab628c` |

| FINAL-SOURCE-QUALIFICATION-HANDOFF-v3.json | 4191 | `9e97aae1c31b71511bf26cf4080f76df2bf7e252076174c076cca4afff5e98aa` |

| QUALIFICATION-REBIND-v3.json | 44091 | `2bc17de3a616771849bcd7f43611510edbad5f49d9dc8d1a40d113bdd14b11cb` |

root/coordination 入口为 seal 的 `root_coordination` 与当前配方的 `root_final_candidate_input_schema`：`source_rows` 为 Q/CANDIDATE-SOURCE.json 的完整 `files`（750 行）；`source_rows_and_current_control_receipts_from` = `prompt-exports/v25-m1-b1-3gib-c01-20261114-01/source-qualification/f07-sourcequal-v3/FINAL-SOURCE-QUALIFICATION-HANDOFF-v3.json`；`current_control_receipts` pin 与 `control_delivery_sha256` 均为上表 handoff 的 4191B/9e97…98aa。`R4_rebind` = Q/R4-REBIND-RECEIPT.json，1746B / `d79212c8f94373028da69dd759d43313131e814e04bf5b1a4f418693403451ba`。具名设计文档为 688 exact + 1 个1792B授权修约；F07 精确 doc inverse 归属 WP1a，原 canonical/lib/三函数与原 proof validators 不变。

实际命令向量全部保存在 N/AUDIT-COMMANDS-v3.json：每 lane 的 `prepare_command`、`caller_command`、`owner_launch` 是下表实际文件 pin，`audit.actual_argv` 是完整原 full-entry bootstrap 审计 argv，cwd/environment 也在同对象。`argv == actual_argv` 已核。

| lane | 文件（位于 N/lanes/<lane>/） | Bytes | SHA256 |
|---|---|---:|---|

| prefix | PROPOSED-PREFLIGHT-COMMAND.json | 56545 | `e665edc926ae3ba2b9d09a2e541a1632bf838e1579367c5cd287f24adbc922bf` |

| prefix | RUNTIME-CALLER-LAUNCH.json | 4495 | `2235611796ede3ec000c0af1aeb0e6de4353381d98d17a16aa0a2c1d65362dfb` |

| prefix | ROOT-OWNER-LAUNCH.json | 4732 | `c9043ccbd8c8a62a109082a67d2a2f1621d72124f5bec180d845e7530dadd9ae` |

| full1 | PROPOSED-PREFLIGHT-COMMAND.json | 56534 | `482e5d9ba01af9f6c9fe31fc8e27288a686dff8b296c29ec9e43a39e9c7ce214` |

| full1 | RUNTIME-CALLER-LAUNCH.json | 4487 | `09b03d3942291db2b2ccd579999fdcef897908ef9277c03aa69527a1d559acea` |

| full1 | ROOT-OWNER-LAUNCH.json | 4725 | `3441e2151b63b61999c9dca5a86c88474d05c9f1798bb6890cd1d0bb42461630` |

| full2 | PROPOSED-PREFLIGHT-COMMAND.json | 56534 | `797e72391f2635b5cc406850a4169fff5f12af8194200ec939c32195b01d0667` |

| full2 | RUNTIME-CALLER-LAUNCH.json | 4487 | `60af0fd66038d9cc448422d5cc402d7dc2ee00b616ec604d82e5d25162a0d6c3` |

| full2 | ROOT-OWNER-LAUNCH.json | 4725 | `1aed2fe13b81dc4b99f6580cab5a69535e5d1bee86743d0570e117e82d61ad91` |

prepare 尾参数是 `--root-inputs-sha256 RUNTIME_UPSTREAM_SHA256_REQUIRED`；实际调度使用 caller 尾参数 `--root-upstream-sha256 RUNTIME_UPSTREAM_SHA256_REQUIRED`，由 root 将该唯一槽绑定实际 UPSTREAM-INPUTS.json SHA。caller 执行受监控 prepare 后以同 PID exec 原 foreground owner；不要手动先 prepare 再重复调 caller。owner 的 release 尾槽绑定实际 ROOT-RELEASE.json SHA 和原 `<LANE>_ONLY`，不更改原 argv 拓扑/程序。postterminal audit 仅将 `RUNTIME_AUDIT_DISPATCH_SHA256_REQUIRED` 绑定实际 AUDIT-DISPATCH.json SHA；结果输出固定该 lane 的 `audit-01/`。完整向量不能以省略号执行。审计专用 POSTRUN-AUDIT-ENTRY-v3.py 只补精确私有 import 路径并验证 binder/support bytes，生产入口不变；文件已纳入 seal。

三 lane package（N/lanes/<lane>/PACKAGE-MANIFEST.json）：

| lane | Bytes | SHA256 | R_unmaterialized B |
|---|---:|---|---:|

| prefix | 7593 | `97981dc183b78e48de9383db1d0770e893e58c3b3c60ede3940d415894ca615b` | 183287808 |

| full1 | 7572 | `1cfb43f32ba75f459e5aa544af1bdb82fa7a460ae7f355e1a4a41643b29618e6` | 183607296 |

| full2 | 7572 | `1458d14de7ff3690967c23feb201dfbb49b4aace95f989b23c6fbeaf5be17966` | 183611392 |

尚需 root 真实生成、固定并更新 coordination 的字段：每 lane UPSTREAM-INPUTS 的 `source_aggregate/source_count/lane`、`root_final_candidate_release/root_run_release`、`current_controls_independently_accepted/R4_named_function_rebind_independently_accepted`、`root_candidate_release/root_lane_release/predecessor_audit/updated_coordination_log` pins、`package_manifest_sha256`、`receipts.{control_verification,R4_rebind}`、`reserve_admission`。候选 release 另含配方 source rows、`source_finalization_authorized` 和上述 control delivery pin；lane release 绑定 candidate/predecessor/R4/reserve。具体阶段/路径见每 lane STAGE-SLOTS.json。true 权限值由 root 在独立接受后签发，本包没有代发。reserve 是 accepted empirical method 的重新逐项计量：payload168787968 + max(B_accounting,A,D) metadata，含 postrun19项，无旧总量 floor、baseline 或 whole-run 双计。四层 owned/inner 均3221225472B；运行边界仍须真实测量 free−R≥13GiB，不使用历史 free 观测替代。

本次具体修正：F01 只从 active PENDING 检查排除有严格限定的 explanatory history，原 PG 历史事实/pins完整保留；F02 保留业务6679且物理6692=registry exact set+13 disjoint proof IDs；F03 精确匹配原 overlay/proof/release及 RESOURCE004/009具名扩展字段和值；F04 以运行侧 /tmp.resolve 与 ownership/admission/outer/request/ACK/terminal 核历史身份和已删除终态；F05 diagnostic prefix 由 before/after/receipt/contract source 精确关联，FULL worker字段仍要求；F06 核真实正int samples、admission_source_* 和各自文件SHA；F08 按真实 nested external/Python输入与spec.python_closure绑定，不混淆解释器与closure SHA。binder 先落SCHEMA-AUDIT再拒绝，preflight-NN fresh attempt沿已有freeze链。原 A4 seal278/final284、18consume/36tail/61obs/6keys×6rounds及全部proof association保持。

实际控制和失败保留：

| 入口/证据（REV 或 N） | 实际结果 |
|---|---|
| REV/controls-01/*.EXECUTION.json（TARGETED-CONTROLS.py） | 63个 seam进程：7×exit3、56×exit2；driver1随后触发权限fixture边界错误，未改记成功 |
| REV/f06-f08-controls-01/*.EXECUTION.json | 96个进程：8×exit3、88×exit2；driver1，含F07 source切换时正控被拒的历史 |
| REV/f07-bound-controls-01/RESULT.json | 10项核验、7进程：5×exit3、2×exit2，driver0 |
| REV/PREPARE-PREFREEZE-CONTROLS-RESULT.json | 修正旧control SHA后driver0；原初版driver1保留 |
| N/verification-01/RESULT.json（VERIFY-CANDIDATE-v3.py） | driver0；fresh prefix/full1/full2各exit3；三个prepare guard到freeze前，active source错配拒绝；binder拒绝细节实落盘；没有实际OS/生产调度 |
| N/STATIC-INTEGRITY-REVIEW-v7.json | 只读最终复核exit0、stderr空 |

exit3/exit2为正/负合成schema语义，不是生产PASS或所需控制数量。原已绿25项不重跑。失败的 REV/bundles-02/03/04、早期builder selector失败、容量模型graph误判及所有中间bundle均留存；具体 actual exits/path在 N/CORRECTION-ATTEMPTS-v3.json和HASH-CLOSURE-v3.json，未覆盖r3或原F26 actual1。

权限恢复：旧fixture以staging为终止哨兵，REV在其外，父目录chmod循环越界。只按原成功capture的确切dev/inode/uid/gid/mode恢复下列5路径；修复后的fixture先断言写入位于私有B内，不再chmod祖先。

| 路径 | 误触→恢复 |
|---|---|
| 当前worktree根 | 0700→0755 |
| /Users/wxl/Projects/.repoprompt-worktrees/pg-agent | 0700→0755 |
| /Users/wxl/Projects/.repoprompt-worktrees | 0700→0755 |
| /Users/wxl/Projects | 0700→0755 |
| /Users/wxl | 0700→0750 |

ctime确实改变，未声称恢复。1457 external own metadata（含ctime）、750 source bytes、Python reference/closure均仍匹配；祖先captures原本不含ctime。仅8个新历史bundle记录了错误0700而失效；已保留，N的三个fresh bundle替换受影响验证。r3原capture恢复后再次匹配，无资格重跑或泛化rebind。

权限/历史兼容证据：

| REV下文件 | Bytes | SHA256 |
|---|---:|---|

| FIXTURE-BOUNDARY-FAILED-ATTEMPT.json | 1989 | `1eaa7351eddd4d47bb44e173d793c3872a07471d9e58be208993ff6fa219ffa4` |

| FIXTURE-ANCESTOR-PERMISSIONS-RESTORED.json | 1480 | `9c720112ffd6cb399c0e7f725bfea89a38d450e37d3135c64b514a7adc523465` |

| PERMISSION-RESTORE-IMPACT-v3.json | 9446 | `01bb1727137a29ffe734ce7f6a6084c2cb8e9a75a7ae46e1f3517c88405d1bef` |

历史可选字段仅 `mode`，仅对已声明兼容scope内的27个唯一记录（81次引用）按 `path/size/sha256` 核验；并不推断权限。确切记录如下：

```text
v25/gate/b1_build_profile.json
v25/gate/b1_execution_plan.json
v25/gate/b1_input_catalog.json
v25/gate/b1_resolution_overlay.json
v25/gate/rust_deps.json
v25/gate/source_manifest_b1.json
v25/harness/m1_a4_contracts.py
v25/harness/m1_b1_admit.py
v25/harness/m1_b1_build.py
v25/harness/m1_b1_catalog.py
v25/harness/m1_b1_contracts.py
v25/harness/m1_b1_fixture.py
v25/harness/m1_b1_identity.py
v25/harness/m1_b1_ledger.py
v25/harness/m1_b1_mutants.py
v25/harness/m1_b1_outer.py
v25/harness/m1_b1_phase_facts.py
v25/harness/m1_b1_process.py
v25/harness/m1_b1_regression.py
v25/harness/m1_b1_resolutions.py
v25/harness/m1_b1_suite.py
v25/harness/m1_b1_terminal.py
v25/rust/Cargo.lock
v25/rust/rust-toolchain.toml
v25/tests/test_b1_a4_copy_adapter.py
v25/tests/test_b1_contracts.py
v25/tests/test_b1_full_entry.py
```

独立当前权限实测：N内5232个文件0600、107个目录0700，无symlink（最终复核内计数5231，随后exclusive新增该复核收据0600，现5232）。原私有0700/0600保持。权限restore不是静态接受。剩余仅独立root静态接受、真实coordination/release/边界输入和控制计划的原条件调度；prefix→独立audit→FULL1→独立audit→FULL2顺序及launch-intent消费规则不变，不新增确认门。
