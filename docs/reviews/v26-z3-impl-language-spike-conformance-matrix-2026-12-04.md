# v26-Z3 引擎实现语言 spike — conformance matrix

更新：2026-12-04（Oracle review 后修订）。实施范围：`v26/z3/`、`v26/designs/engine-language-decision-v1.md`。状态：Z3 spike 证据与裁决文档修订完成；**不是 C1 生产实现批准或 owner 签认**。

正式复验命令（仓库根）：

```bash
uv run --frozen python v26/z3/verify_scaffold.py
uv run --frozen python v26/z3/pgrx/run_checks.py
uv run --frozen python v26/z3/c/run_checks.py
```

协调者复跑结果：三者均 **exit 0**；stdout 末行均为 `RESULT PASS`。scaffold verification 是 follow-up probes 前的独立复跑，但 shared scaffold inputs 未被 follow-up 修改；两个候选 gate 是 follow-up 后的最终复跑。`RESULT PASS` 只表示矩阵完整/harness 自洽，不是生产安全证明。

结果列语义：

- `PASS`：该交付/证据要求被满足；对 destructive probe 不表示被观察行为安全。
- `RECORDED`：负面/破坏性事实已按要求如实登记，结论未闭合。
- `OPEN_RISK`：证据存在但风险必须在 Z4/C1 关闭。

| 合同/协调者要求 | 实现与当次证据 | 结果 |
|---|---|---|
| WI1 共用组件/构建器/环境 probe | `v26/z3/component/`；hello/trap/host-import fixed components；`digest-manifest.json` SHA-256 `a7fbb4c18c9c4efad90a7641d9c98b8279f8c9f824b95c6a885622ce31b0c760`；build `--check` bit-identical | PASS |
| WI1 scratch PostgreSQL 18.4 harness | `v26/z3/shared/pg_scratch.py` + `verify_scaffold.py`；copied installation、private socket、exact copied libpq 180004、server-log byte-offset scan、system-tree unmodified | PASS |
| WI1 E4 观测方法预先冻结 | target persistent backend 中 PG18 memory-context aggregate + separate observer 检查 locks/prepared xacts/subxact/debug xact；±10% memory gate；不覆盖 wasmtime/native malloc heap | PASS |
| WI1 candidate plug-in contract | control/sql/share + pkglib extension install paths；scratch copied-install；`CREATE EXTENSION` 不触碰全局 PostgreSQL | PASS |
| WI2 pgrx candidate gate | `v26/z3/pgrx/run_checks.py` final rerun exit 0；matrix SHA-256 `e0cab0c70d97357ff11f03892bdaf0c758ebb023a3fa8ac0a4f03a4919223a0b` | PASS |
| WI3 pure-C candidate gate | `v26/z3/c/run_checks.py` final rerun exit 0；matrix SHA-256 `94c5133ad026a538f826d721748b5ca912a2fb3d6aead58f0f074630539243a0` | PASS |
| 四态矩阵填满无 missing | pgrx：P1/E1/E2/E3/E4/E5/P3 全 `pass`；pure C：P1/E1/E3/E4/E5/P3 `pass`，E2 `not-applicable`；两矩阵 `missing=0` | PASS |
| P1 骨架存在性 | 两侧 scratch PostgreSQL 18.4 中 `CREATE EXTENSION`、fixed hello byte roundtrip、shared `probe_cases.sql` 精确输出均 pass | PASS |
| E1 普通 ERROR 捕获 | pgrx `PgTryBuilder` 捕获 structured error；C direct `PG_TRY/CATCH` 捕获 `42P01`；raw/unclean negative facts 保留 | PASS |
| E2 Rust panic 对照 | pgrx `panic=unwind` 普通 panic 与 host panic 有证据；locally-caught 只覆盖普通 Rust panic；abort destructive control；C 明确 `not-applicable` 而非 missing | PASS |
| E3 longjmp 实证 | 两侧 raw bypass 均仅 `observed_no_crash`；protected/natural conversion 对照存在；未宣称为 ABI safety proof；`SELECT 1` 不证明后续 wasm 调用安全 | RECORDED |
| E4 100 mixed rounds | 两侧 exactly 34 error + 33 trap + 33 direct-SQL statement-timeout cancel；每轮 `SELECT 1`；PostgreSQL memory-context total delta 0；residue clean；不覆盖 host callback/guest 内 cancel 或 native heap | PASS |
| E5 F2 error-to-value | 两侧 direct SQL-entry 内部子事务原型 pass；pgrx host-import protected F2 只覆盖 division-by-zero；C protected host boundary 覆盖 deliberate `ereport`；host 内 `57014` 未证明 | PASS |
| P3 wasmtime 接入面 matrix | pgrx inventory：typed component/fuel/epoch/store data/custom ResourceLimiter/macOS knobs/structured Trap downcast；limiter callback observed at least once but no adversarial rejection proof；C inventory：component/fuel/epoch/fixed limiter/list ownership/linking/config ordering | PASS |
| wasmtime-c-api 覆盖缺口如实登记 | C evidence：component call returns `wasmtime_error_t` text only；core `wasmtime_trap_code` exists for `wasm_trap_t` but no component trap-kind accessor；fixed numeric limiter only、无 custom growth/audit callback；async 不作为否决理由 | PASS |
| macOS config-ordering hazard — pure C | 四格 ordering matrix：`conservative hello → default trap` backend signal 4 / connection loss / cluster recovery；其他三格单次受控 | OPEN_RISK |
| macOS config-ordering hazard — pgrx | 主 matrix：`conservative hello → default trap` connection loss；isolated repeat log records signal 4；无 reverse-mixed row；all-default/all-conservative 单次受控 | OPEN_RISK |
| destructive tests 隔离 | abort/config crash/raw longjmp 均在 fresh scratch cluster/backend；dummy cluster cleanup pass；未写 locked sibling install | PASS |
| 裁决文档 | `v26/designs/engine-language-decision-v1.md`：裁决 Rust + wasmtime crate，pgrx binding/skeleton 暂定，纯 C 为可行回退；含证据矩阵、维度比较、落选理由、F1–F5 义务、失败重审条款 | PASS |
| Z4 载具移交 | `v26/z3/z4-handoff.md`：固定 `v26/z3/pgrx/` 为 Z4 probe vehicle；区分 fresh-per-call 对照与 persistent-engine 必测项；含 knob/cancel/ticker/lifecycle go/no-go 判据 | PASS |
| 文档反过度宣称 | 明确 E3 no-crash 非证明、host panic 非 controlled channel、host 内 cancel 未证明、ResourceLimiter growth rejection 未证明、raw SPI warnings、版本/feature/build 错配、macOS-only 边界、macOS mixed-config hazard | PASS |
| Oracle review | 有效 Oracle group `3E362F63-5138-4EE4-9756-232A83025B77` 2/2 lanes completed，均为 ACCEPT with fixes；本轮已修正事实错误、归因、cancel/F3/F5、macOS 归属、ResourceLimiter/async 表述、Z4 判据与 README 边界说明 | PASS |
| SQL_LOAD_ORDER | Z3 是 spike/scratch probe，不注册进 v8 `SQL_LOAD_ORDER` | N/A |
| 用户当前约束 | 未 `git add`、未 commit、未 push；最终 `git diff --cached --name-only` 为空 | PASS |

## 关键证据文件 SHA-256

以下 hash 是 run-pinned working-tree evidence 的指纹；它们证明本次审阅时文件一致，不是 commit-level immutable freeze。

| 文件 | SHA-256 |
|---|---|
| `v26/z3/component/artifacts/digest-manifest.json` | `a7fbb4c18c9c4efad90a7641d9c98b8279f8c9f824b95c6a885622ce31b0c760` |
| `v26/z3/evidence/scaffold-verify.json` | `51bf40e981f961044b93103939ff36712d3117f38fd513b71e679e7385e30a61` |
| `v26/z3/pgrx/evidence/matrix.json` | `e0cab0c70d97357ff11f03892bdaf0c758ebb023a3fa8ac0a4f03a4919223a0b` |
| `v26/z3/c/evidence/evidence-matrix.json` | `94c5133ad026a538f826d721748b5ca912a2fb3d6aead58f0f074630539243a0` |
| `v26/z3/pgrx/evidence/p3-api-inventory.json` | `fc24cec184dbbfb2c9ec95d05461bcbf8e54a24c89ad268a3e62287ce57d6a3e` |
| `v26/z3/c/evidence/p3-api-inventory.json` | `313f5f9312cb6f1e81dc43d9713f37d8e3ef9e4c7ec78a9fc2faf2e79d635d3c` |
| `v26/z3/c/evidence/p3-config-ordering.json` | `3ccb3aa9fb3c81ab905012353eaba1c7641276b957da0d758656036e6e944448` |
| `v26/z3/pgrx/evidence/repeat-diagnosis.json` | `f3d07aa24777f73d95c3eb073aaa14434c607fd8b8171b5fe251b5a2fe105ede` |
| `v26/z3/pgrx/evidence/repeat-diagnosis-postgres.log` | `d0fcb051a6010a99ed43c5f2f53054831245d02e14f8cefff2a92cf44a5953e0` |
| `v26/z3/pgrx/evidence/z3-pgrx-evidence.json` | `b3792dffdca591efa6f3ffd46003ff9c1a753f27b710d32dc076b99836efe09f` |
| `v26/z3/c/evidence/e4-mixed.json` | `d4a38c284736244f4636d3607c26b38c97717a2336562219e46565360cc34e6d` |
| `v26/z3/evidence/final-rerun-pgrx-stdout.txt` | `797bfb6b2cec82b3a4ce475c5968285b6e4e45a4986a81f7bf54236115a57796` |
| `v26/z3/evidence/final-rerun-pgrx-stderr.txt` | `2a338f44d61fd126ed38e003cbf037689bd249d54c5c884e3949143318e63e99` |
| `v26/z3/evidence/final-rerun-c-stdout.txt` | `6d33c6dff7ebbe28e87680669dfd23a37d66c9f93c85a6f056061af8ca1c041d` |
| `v26/z3/evidence/final-rerun-c-stderr.txt` | `68d89da141762ad5dbd46d89a2226eb013dd07b02b0126ae9106da2a2aa7f0b2` |
| `v26/z3/evidence/coordinator-final-rerun-2026-12-04.json` | `1ffa970650c10ec0be7ec245329b5e29bdc4ffb6013c11fb4b2f8c5cd4298bd4` |

## 停止条件

未触发「必须中止整体验收」的条件。出现的负面事实均被登记为证据而非隐藏：

- `panic=abort` backend signal 6 是预期 destructive control；
- raw siglongjmp 单次未崩不是安全证明；
- macOS mixed trap-config ordering crash 是 OPEN_CRITICAL 级未闭合风险；两侧症状相似但不证明根因相同，也不能作为单边语言否决；
- C API custom limiter/trap classification 缺口是裁决成本，不构成矩阵 missing；
- host-callback cancel、guest tight-loop cancel、persistent engine/epoch lifecycle、ResourceLimiter adversarial rejection 均未由 Z3 闭合，已移入 Z4/C1 go/no-go 义务。

## 非目标确认

未修改 v8/v24 生产路径、上游 pgwasm 设计、Z1a/Z1b 合同、toolchain lock、roadmap、provider 相关代码；未把 spike 代码提升为 C1 生产实现；未提交、未暂存、未 push。Oracle review 后的本轮修改只更新文档与归档 coordinator 输出，不重跑/改写候选证据矩阵。
