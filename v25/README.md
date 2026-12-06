# v25 M0 baseline

> **ARCHIVED — 历史参考（2026-12-06）**：本目录当前是旧 V25 迁移线的 M0 基线与历史证据区，不是新 V25 开发入口。新入口为 [V25 外部执行核心设计](../docs/designs/v25-external-execution-core-design-2026-12-06.md)。旧 Rust 实现位于独立分支/worktree，只作参考，不自动恢复。

当前状态：**M0 COMPLETE（2026-11-08）**。完整 runner exit0，27项主检查、1365容量样本、19条继承命令及当次M4 34项全部通过，`milestone_acceptance=true`，errors/unverified均为空。`v24/**` 保持冻结，没有 `v25/rust/` Rust生产代码。

最终证据：`prompt-exports/v25-m0-acceptance-20261108-05/acceptance-receipt.json`，SHA-256 `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599`；源码aggregate `d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`（585文件，before=after=current）。1365样本含195 warmup与1170测量样本；容量只报告、不设性能阈值。历史失败及已确认的OS墙钟回拨见baseline review，均未覆盖或拼接为通过。

规格：[M0计划](../docs/plans/v25-m0-baseline-2026-11-07.md)。实际结果、容量与receipt：[baseline review](../docs/reviews/v25-rust-control-pump-baseline-2026-11-07.md)。逐项审查：[Oracle处置](../docs/reviews/v25-m0-final-review-2026-11-08.md)。

实现覆盖：

- W0：三态退出、原始bytes秘密扫描/poison、0700/0600/O_EXCL、源码身份、B-M4及历史receipt核对、私有PG18单owner与失败清理。
- W1/W2：143定义/964使用/15裸RPC的调用面，3527场景目录与合同清单。
- W3：DB/worker内部调用、registry批准、UI裸RPC、原始journal及provider/process采集；五场景×三seed×双次归一化。11个破坏负控及编码前poison验证。seed控制合成标识，调度全量性由枚举证明。
- W4/W5：当前冻结`vectors/v5`的31文件，三套canonical、journal/wire/provider/history/pricing、104/3168独立模型与六个OS SIGKILL py→py窗口。
- W6/W7：六个具名Python/Rust目标差异、九reader的LOGIN/clock/R15授权矩阵；M0记录差异，不修改Python生产语义。
- W8/W9：125包冻结候选离线闭包、36个Decimal差分、Python/JS/TS/Go/Rust/Swift六语言attestation与OS网络拒绝/Unix正控、四个真实入口缺key零创建审计。
- W10/W11：13 workload×3seed×(5warmup+30sample)，逐RPC/逻辑字节/独立RSS/进程及provider计数；27项检查、19条继承命令及当次M4完整34条的串行runner。无性能阈值。

完整验收（必须使用全新目录）：

```bash
export UV_PROJECT_ENVIRONMENT=/Users/wxl/Projects/pg-agent/.venv
export UV_NO_SYNC=1 UV_OFFLINE=1 UV_NO_ENV_FILE=1 PYTHONDONTWRITEBYTECODE=1
uv run python v25/tests/test_baseline.py
uv run python v25/run_checks.py --milestone M0 \
  --esbuild /Users/wxl/Projects/pg-agent/v13/pi_ports/node_modules/.bin/esbuild \
  --log-dir prompt-exports/v25-m0-acceptance-<fresh-id>
```

共享Python环境只为避免工作树相对本地依赖失效，不安装或同步依赖。exit0=通过、exit1=失败、exit2=未验证；开发脚本exit0不代表M0完成；runner的`--only Wn`永远exit2，不能生成complete。

`commands.json`的离线缓存准备源是本机私有准备目录，esbuild须显式可用；它们的精确身份和冻结lock由W8复核。用户批准的一次性crate预取与正式验收分离；正式验收全离线、OS拒网，不更改全局Cargo配置。测量child只放行私有PG Unix socket，backend继承该策略且ProcessSpec环境不含PG/provider凭据；独立capture backend单独拒网。

计划/设计/源码/命令/v5向量在最终runner前冻结。收尾只更新manifest外的README、review、matrix、ledger，保证receipt中的source aggregate仍等于提交源码。`vectors/v1..v4`和旧call_surface版本保留为冻结演进记录，只有v5及call_surface_v4参与当前门。原始tape、receipt、journal、缓存、二进制和测量样本留在被Git忽略的私有证据目录。

SQL_LOAD_ORDER：N/A（没有新增SQL）。本里程碑通过后只创建单个本地`v25:`提交；按用户授权**不push**。M1–M3仍未实施，Rust战略目标及M2完整go/no-go保持。
