# C01 WP1b 静态包交付 — 2026-11-14

**WP1b STATIC DELIVERED / REVIEWABLE；不是独立接受或生产授权。** 唯一当前交付为私有 `dp2-v6/FINAL-STATIC-DELIVERY-v6-r3.json`；v6/r2原件及失败attempt均保留。工作根 `/Users/wxl/Projects/.repoprompt-worktrees/pg-agent/rp-worktree-v25-m0-baseline-68610da6-7baf963d`。本轮只写 campaign 的 dp2-v6 和本报告；未改仓库源码、Git、旧包或旧收据，未启动prefix/FULL/full finite/PG/provider，未归档。所有生产机会未消耗。

私有根：`prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/`。source750/closure46，aggregate `f27ed17f73480757b03bdfac8a22f6c61495ef7b025e56f6af552ac0eaac500a`。绑定root给定source121408B/SHA429098275045adcc8fc8e2ddd72d0f9ed97136450ed442106688e5ed77dfeef8、closure1812B/SHAf2be9727aa025e1eb1a5063e9697f8612987e00f2a02819a82002cd0eacaa687，以及WP1a `full-entry-retry-01/FINAL-SOURCE-QUALIFICATION-MANIFEST-v2.json` 5172B/SHAabce23867e01e42819d6b67319d50c09291f4823410bc3c94f0806be194b2166、`QUALIFICATION-REBIND-v2.json` 31354B/SHAedcd38b3ae0610e0ccd5d156afb50b4efa4b9eed1fd2a63bca050eca6947f8a5。七个原domain ID保留；schema域只增加WP1b控制证据，不代签root接受。

frozen689准确分列 **688 exact + design1792B具名追加例外**；该文件为 `docs/designs/v25-rust-control-pump-2026-11-06.md`，移除唯一追加段恢复旧51257B/SHAe11af25e02183261c411126c50578c0a1670b8f77e4a027632465542a5bf63e4。三函数、canonical/lib及业务校验未变。

## 实现与实际验证

FULL-only新reader/schema固定A2/A3/A4 seal278、final284；00000–00024保留原观察序列，00024=a4-after/commands278；00025–00060为六轮完整A2→A3→A4 before/after，18consume/36tail/61observations，tail commands284。静态matrix/registry/overlay来源单列于 `full/STATIC-SCHEDULE-DERIVATION.json`。每个端点重新核原sample projection、seal/facts/readset和command前缀；无去重、后补consume或proof_validator替换，原完整FULL独立审计仍是额外必需条件。prefix未导入FULL纠错，原prefix/supplemental逻辑复用，另绑定新profile/source。

`full/full-reader-controls-v4.py` 实跑25案：3个synthetic positives各actual exit3、22 negatives各actual exit2、driver实际0；包括中间轮错key/顺序/配对、outer digest、inner身份/SHA、资源混配，变异维护外层pins。最终源码绑定只改变VERSION/SOURCE_PINS，完整AST等价和实际最终source pins由 `READER-FINAL-SOURCE-BINDING-CHECK.json` 证明；按root要求未重复已绿控制。

四层/package控制实际0，共25项；包含2GiB/3GiB+1混配、原比较符变异和旧outer字面值拒绝。真实生产code-object/分支控制由WP1a的21项actual0收据承载，未以私有比较器替代。WP1a原full-entry actual1仍保留；真实磁盘原argv仅换fresh evidence的重跑actual0绑定delta5327B/SHA06b1f03680bbabf717383f1feccb4b62c751cffd40361451a5fc33a531abda45；environment pending已解除。

三lane static source/closure/topology检查actual0：750source、147active pins；原Python flags/bootstrap/caller/owner同PID拓扑、argv flags、清洗环境键值保持，只rebase lane物理路径及批准payload pins。现成固定入口足够，未新增ROOT驻留parent或自授accept-static。`PREPARE.py`把只读original_campaign_history前向带入未来FROZEN；新lane NONE只作用自身，旧PG NOT_RETURNED与失败不改。

## Reserve与权限

采用原PAYLOAD-EMPIRICAL-CHARGE-1/METADATA-FINITE-ACCOUNTING-1及xattr条款，核writer字节不变、payload224813/SHA c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849、device16777230后复用168787968B经验费额。metadata重新实测12个1MiB原成功域core及全部7个postrun输出，FULL新增30个observation captures、profile检查结果及实际source-pin输出完整列账。raw xattr按实际模板全图/重复位置计费，不要求空map。容量文件仅cost-only，均保留于reserve/capacity-layout-*，不是reader positives。

| lane | B_accounting | A_allocated | D_observed | C=max(B,A,D) | 新R |
|---|---:|---:|---:|---:|---:|
| prefix | 14195284 | 14204928 | 14221312 | 14221312 | 183009280 |
| full1 | 14465510 | 14475264 | 14483456 | 14483456 | 183271424 |
| full2 | 14465510 | 14475264 | 14483456 | 14483456 | 183271424 |

唯一公式仍为 `F_launch − R_unmaterialized >=13958643712`。无旧总R下限、baseline/whole-run增长或已物化项双扣；经验费用/xattr模板不是未来充分容量保证，原运行期guard独立。p0-repair实际external活依赖已报告并保留；WP1b没有归档动作，host free/S2归档不归因为本包收益。新审计配方明确前向supersede旧2GiB资源断言，原配方副本保留。

当前权限单独实测：`CURRENT-PERMISSIONS-AND-HISTORICAL-SCHEMA-v6.json` 快照中74052个文件0600、675个目录0700；随后新叶均O_EXCL/0600创建。历史mode兼容仅三lane STATIC-READ-PINS中各27条原source_and_validators记录（各索引17–43，共81条、27个不同路径），字段恰为path/size/sha256；不推导未声明mode。枚举见该JSON的records：

`v25/gate/b1_build_profile.json`, `v25/gate/b1_execution_plan.json`, `v25/gate/b1_input_catalog.json`, `v25/gate/b1_resolution_overlay.json`, `v25/gate/rust_deps.json`, `v25/gate/source_manifest_b1.json`, `v25/harness/m1_a4_contracts.py`, `v25/harness/m1_b1_admit.py`, `v25/harness/m1_b1_build.py`, `v25/harness/m1_b1_catalog.py`, `v25/harness/m1_b1_contracts.py`, `v25/harness/m1_b1_fixture.py`, `v25/harness/m1_b1_identity.py`, `v25/harness/m1_b1_ledger.py`, `v25/harness/m1_b1_mutants.py`, `v25/harness/m1_b1_outer.py`, `v25/harness/m1_b1_phase_facts.py`, `v25/harness/m1_b1_process.py`, `v25/harness/m1_b1_regression.py`, `v25/harness/m1_b1_resolutions.py`, `v25/harness/m1_b1_suite.py`, `v25/harness/m1_b1_terminal.py`, `v25/rust/Cargo.lock`, `v25/rust/rust-toolchain.toml`, `v25/tests/test_b1_a4_copy_adapter.py`, `v25/tests/test_b1_contracts.py`, `v25/tests/test_b1_full_entry.py`

新私有权限未从这些历史记录推断。原记录当前实际0644/0600亦单列，仓库源码不受新私有树0600要求。完整清单及适用域随最终seal固定；不增通用schema业务门。

## 最终pins与审计入口

以下路径均相对dp2-v6；公开报告不进入其自身seal，避免自引用。

| 工件 | bytes | SHA256 |
|---|---:|---|
| `FINAL-STATIC-DELIVERY-v6-r3.json` | 20120 | `73f2105a3ef3fc6555be345ebae65fa0941d61fc6f2e7fa52941ef8a76a98f8f` |
| `REVIEW-STATIC-v6-r3.py` | 2672 | `f78a5bc774e678af1110d411c55a498ec2eead94f5da468a7a814c49ca274cba` |
| `THREE-LANE-STATIC-INDEX-v6.json` | 7913 | `3f021cbb094d66dcd8db1c33078ec3cdaf8177e87c913f187f6b94404f9f6a2c` |
| `FOUR-LAYER-CHECK-02.json` | 4920 | `eaa6bee9bd757ef1dc91cd7f7e5d8b2b7e1a06bda7f50a2fdaa0ed973343b259` |
| `STRUCTURED-DIFF-v6.json` | 22020 | `5e1040996f1f23dea461d0a94b30fb3e584b383bc0ce56c6c511c4b8f7bdc5e2` |
| `RESERVE-INVENTORY-v6.json` | 51645 | `70b35bd6b8b3ad5ac12d4040a9a1cf452574ef866d05baa2a156595e2881db17` |
| `staging/controls-04/RESULT.json` | 39734 | `3aabbf6a4817f60e63aa553353794e133a74811ede9d28263c162b325b8022ac` |
| `READER-FINAL-SOURCE-BINDING-CHECK.json` | 1970 | `308ab8616209f965f034b2715eab6a833a5d2299a2338bf5e908f033cf2d503f` |
| `full/full-reader-v3-3gib-c02.py` | 72459 | `40de779f2408059d8e04a992252f1f6be4d85ee534a4c7f20d2b0c25fa780cc3` |
| `full/DELIVERY-SCHEMA-v3-3gib-c02.json` | 2201 | `df9ec3bbcd306f3a371d32dae51c453d54b3293209d2a8c1200f1e7b25378612` |

| lane PACKAGE-MANIFEST.json | bytes | SHA256 |
|---|---:|---|
| prefix | 7133 | `7b283c14352e8cae7ba3678bd491804152906cde055d9cf7ef0490e4dd90cea2` |
| full1 | 7112 | `44c1061af9f0f9b61c37cbf54d5a1f10ee1ac09166953546097bb068cdade1f9` |
| full2 | 7112 | `186618f5532d8c1ef2dea7f998e121f431ff23361519428c7d7dc2e4d3ded56b` |

独立审计者可在绑定worktree直接运行（输出必须新建；这是完整性检查，不签接受，不重放controls）：

```bash
/Users/wxl/Projects/pg-agent/.venv/bin/python -B \
  prompt-exports/v25-m1-b1-3gib-c01-20261114-01/dp2-v6/REVIEW-STATIC-v6-r3.py \
  --out INDEPENDENT-REVIEW-01.json
```

实施者同入口自检actual0，1090项文件/引用已核，结果 `IMPLEMENTER-INTEGRITY-CHECK-v6-r3.json`。实际执行argv及exit集中于 `COMMANDS-AND-EXITS-v6.json`，FULL各子命令/目标reason在 `staging/controls-04/RESULT.json`。审计仍须独立评估原完整谓词、源码/资格、费用及闭包，不能只以本入口exit0签生产接受。

无环顺序：source/profile/资格/recipe → spec → helper/owner → package → caller/launch → delivery →本seal。caller不进入其自身package；runtime inputs/outputs按原阶段真实绑定。三lane固定入口和完整argv分别在 `lanes/*/PROPOSED-PREFLIGHT-COMMAND.json`、`ROOT-OWNER-LAUNCH.json`、`RUNTIME-CALLER-LAUNCH.json`；当前runtime tail槽/PG birth/binary/FROZEN为未来阶段，不虚造release或执行手拼tail。postrun只读adapter为 `bind-production-audit-v6.py`，参数见其实际parser，必须先有真实终态/root dispatch。

失败保留：`FAILED-ATTEMPTS-v6.json`、`staging/controls-02/`、旧版本脚本；`BUILD-ATTEMPT-01.json`（历史recipe alias缺失后exact-byte恢复）、`FOUR-LAYER-ATTEMPT-01.json`（PLAN Attribute识别）、`VERIFY-STATIC-ATTEMPT-01/02/03.json`（核验脚本的真实design路径/payload pin/path rebase定位）、`REVIEW-STATIC-ATTEMPT-01.json`（可选mode读取）。未覆盖旧包/收据/失败，不把失败改写PASS。

余下只有非实施者静态独立审计、root唯一静态接受（launch_authorized=false），以及另行dispatch下fresh preflight/空间/authority/runtime绑定；本次停止于reviewable静态交付。没有root接受、生产release或归档授权由本实现者签发。
