# B1 A-W1R 修订执行结果 — 2026-11-14

状态：**A-W1R IMPLEMENTED / COMPLETE FINITE CONTROL ACCEPTED**。用户批准的本次修订、有限控制、资格重建和一次完整有限执行均已完成。**B1 UNVERIFIED / M1 INCOMPLETE / DP2尚未整体接受 / I3 LOCKED / Q=false；production reserve UNKNOWN。** 本结果不是 B1 release，也不授予生产 prefix/FULL。

## 授权与变更

用户已批准协调者提交的 A-W1R 申请，授权记录为 `docs/reviews/v25-m1-b1-w1-release-authorization-2026-11-14.md`。没有实施另一条冻结 verifier 流式改造路线。

仅三受管源码路径发生变化：

- `v25/harness/m1_b1_regression.py`：将 W1 的 requests/coverage 清空移到 prepare 返回后、原 verify 前；expected仍到原spill/scan/publish/capture、request2 pin与pin captures成功后才清空，W4不变。
- `v25/tests/test_b1_prior_lifetime_controls.py`：同步窗口，19事件原位；事件11/12现在仅围住expected释放。
- `v25/tests/test_b1_prior_glue_controls.py`：迁移封闭inverse、verify/故障断言，保留原模式、比较器、第二prepare和完整字节比较，另加verify-failure。

frozen689、canonical/lib insert-only基线和run_prior/run_a4/_request_bytes_equal函数bytes均保持。原预算、recorder/bounds、Q条件、完整验收义务均未改。原失败、旧before-image、旧资格和旧机会消耗记录全部保留。

## 三项完成与验证

| 工作 | 实际结果 |
|---|---|
| W1R-I 修订/小控制/定向审读 | lifetime、glue、phase31case、W1R、scope/旧合同均exit0；非法CLI实际exit1为预期。精确inverse恢复旧P、1986 B full_spill及33042 B lifetime。root读完整diff/inverse，核1113项索引和13项seal，接受。索引初次因负控symlink退出1已留证，不删负控 |
| W1R-II 新资格/包 | source750 / closure46；source aggregate `9691f40530a9241365e44e8b86c3f880577271adb9a4b30cf7b3cdc8ac167615`；689/insert-only/三函数、同批准binding原B1Inputs.capture(full_python)→check、bounded R4实际exit0。root核43项qualification索引、24项facility索引、767execution pins，签新root facility acceptance与admission |
| W1R-III 一次完整finite | producer actual/raw exit0/0，recorder exit0；完整count/size/SHA/types/restore assertions、19events与resource/monitor/nativecleanup合取通过；冻结post-run审计actual0/4checks全true，root另作独立接受 |

## 完整有限执行事实

- 唯一child PID=PGID57054，直接wait4/reap；启动1次、retries0、remaining0。helper身份另有原生记录；不声称reap非直接child。
- count224813、payload158695957 B、SHA256 `c5678cef34e7f7094db48014f15d75efae0558855af6c720026dee23295d7849`。结果为原 `PASS_FULL_ORIGINAL_PREPARE_SPILL_CONTROL_ONLY`。
- 实际workload wall66.244156s；sampled owned峰1833107456 B <2147483648；native maxrss1916583936 B，单列口径；543samples。
- resource PASS / monitor PASS / cleanup GONE，errors均空；cleanup约0.000584s<5s，两known identities ABSENT、fresh non-NULL group EMPTY及killpg0 ESRCH；无信号发送。
- 三域allocated scratch峰364818432 B，sampled free最低17050472448 B；这些只证明本次FDS-1采样护栏成立，不证明未来生产allocation上界或reserve。
- 19events完整，source750与全部767execution pins运行后匹配。新结果没有回填旧两个FAIL，也不能证明具体堆原因、allocator行为或完整生产可行性。

## 持久交付

所有private工件根：`prompt-exports/v25-m1-b1-w1r-20261114-01/`。

| 工件 | 内容/身份 |
|---|---|
| `HANDOFF.md`、`HANDOFF-ADDENDUM.md`、`SEAL.json` | W1R-I修订/小控制/首次索引失败补记 |
| `qualification-01/DELIVERY.md`、`facility/DELIVERY.md` | W1R-II原始资格、immutable设施与recipe |
| `EXECUTION-RECEIPT.json` | 实际命令、recorder/producer出口、唯一机会和数据 |
| `FULL-DELIVERY.json`、`FULL-INDEX.json`、`SUMMARY.md` | operator交付及原始域清单；finite PASS |
| `facility/POST-RUN-AUDIT.json` | 冻结reader PASS_FINITE_ONLY；130446 B / `8fff0e949226c7d4863c354a2901e21c9d35329c66360e16e11e139221ca8437` |
| `ROOT-FULL-INDEPENDENT-AUDIT.json` | root独立流式核586个原始输出文件及captured payload/request身份、767pins/source；201217 B / `2f7657dd37f1ea5286c90f87bc40c38f47308ba31baef05b87673c9c256426e8` |
| `ROOT-AUDIT-FAILURE-01.json` | root首次只读收据构造用错recorder字段名而KeyError/exit1；原检查已完成但未发布接受，按实际`recorder.exit`修正后独立脚本exit0。未改任何业务接受谓词、未重跑producer或restore |

reader输出的 `root_independent_admission=false` 是其静态标签，不覆盖实际签署的root admission；最终root独立收据明确actual admission=true。HEAD前后 `324ca7396b7f72ce5de8555766162bed618a630f`，branch `v25/m0-baseline`；未执行Git写。

## 后续资格边界

本次解除的是“当前A-W1R候选缺完整finite spill控制”的阻断。继续原DP2时仍须用本候选源码与实测数据完成production reserve、独立success reader/schema及闭合三lane包，并由协调者独立接受；之后才有fresh278→audit→FULL1→audit→FULL2→audit的逐批入口。本收据不把当前private finite binding的 `finite-control-*` 字段当生产candidate身份。

本次不是新增Git milestone，B1尚未release、M1尚未完成；未暂存、提交或推送。若后续改变源码，不能沿用本候选资格或把本次有限成功rebase到新源码。
