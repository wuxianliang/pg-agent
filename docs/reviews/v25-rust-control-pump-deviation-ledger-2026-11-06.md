# v25 Rust control pump — deviation ledger

更新：2026-11-08。状态：**M0 COMPLETE**。最终receipt SHA-256 `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599`；27项主检查、1365样本、19继承命令及当次M4 34项全部通过。六个生产目标差异仍归M1。

| ID | 合同 / 偏差 | 状态 / 处理 |
|---|---|---|
| D-LEASE | 宿主墙钟、三算子/取整差异 | CAPTURED；v5/deltas/D-LEASE与W6记录三算子/±24h；目标修复归M1，不修改Python |
| D-RECOVER | legacy命令计推进 / fair envelope | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| D-TOKEN | legacy/fair conflict记录差异 | CAPTURED；legacy当前token与fair原token的真实冲突轨迹，目标修复归M1 |
| D-NOIO | legacy未补finished | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| D-ERROR | 异常分类/owner停止 | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| D-TOOLLEASE | 工具紧前lease准入 | CAPTURED；v5/deltas及W6保留Python观测与Rust目标；目标修复归M1 |
| DEV-M0-1 | baseline日期与matrix/ledger日期不同 | 依原计划命名 |
| DEV-M0-2 | common/probes/generator/fixture等新增文件 | 全部M0专职模块已实施；未修改v24 |
| DEV-M0-3 | M0仅六窗口py→py可达性，完整2×2归M2 | 已实施READY/SIGKILL/新PID/外呼计数检查；最终结果见完整receipt |
| DEV-M0-4 | TS不类型检查、esbuild单mjs | 用户已批准；六语言制品/四operation/guard均已实施，TS不声称类型检查 |
| DEV-M0-5 | `pg_jsonb_text(-0.0)` 输出 `-0.0`，真实 PG18.4 `jsonb::text` 输出 `0.0` | CONFIRMED；`v25/vectors/v5/canonical/pg_jsonb_pairs.json` 保留双侧字节并以真实PG为准；不修改v24，M1前须具名修订 |
| DEV-M0-6 | W0拆出anchors.py和fixture.py | owner/历史校验独立封装，不改v24；开发检查通过 |
| BLOCK-M0-CACHE | 原rsproxy索引不可解析；既有crates.io索引可解析但归档不全 | RESOLVED_BY_R13；25个旧缺口及Decimal新增6个归档均按lock checksum受控预取，125包新闭包离线lock/fetch/build通过 |
| BLOCK-M0-DECIMAL | pricing有quantize/ROUND_HALF_UP/Python Decimal上下文 | RESOLVED_BY_PROBE；bigdecimal 0.4.11 + 显式兼容层36个Python↔Rust差分case通过，完整pricing向量仍归W4 |
| DEV-M0-7 | R13 将一次性依赖准备与正式离线验收分离 | 用户于2026-11-07批准；新lock SHA-256为fa331244…0825b8，准备与验收证据分离，不视为完整W8通过 |
| DEV-M0-8 | R14 将失败即停窄化为依赖链停步 | 用户于2026-11-07批准；W1/W2可先行，W7须先完成W2相关合同核查；共享PG串行，严重完整性失败仍全停 |
| DEV-M0-9 | W7称service reader应拒绝，但50_permissions.sql:58-75向v24_service授予九个reader EXECUTE | RESOLVED_BY_R15；用户于2026-11-08批准分层合同。九reader EXECUTE、内部授权、A/B foreign、malformed、advance和COMMIT/ROLLBACK→IDLE均实测通过 |
| DEV-M0-10 | fair-three独立fixture初始化SQL的比较顺序 | r4明确scope-local setup_lanes保留全部call/return和lane内顺序；raw保持全局原顺序；pump visit/claim/journal/dispatch不重排；不是新增运行时delta |
| DEV-M0-11 | macOS不允许sandbox进程再次sandbox_init | capture后端独立guard；测量backend继承owner同profile（仅私有PG Unix例外），不带DB/provider凭据并记录profile SHA；不以环境标志代替父进程实际sandbox-exec |
| ENV-M0-1 | 完整验收-04在M4 scope teardown出现跨事务时间反转 | macOS `timed`在同秒成功`settimeofday`回拨85.897088ms；SQL约束拒绝25.914ms逆序，原receipt保留INCOMPLETE。相同源码独立19/19及M4 34/34重跑通过；不改v24/OS配置/约束，完整验收-05新目录27/27、19/19及M4 34/34通过。私有诊断`v25-m0-clock-diagnostic-20261108-02`，不是新增pump行为delta |

新候选lock含bigdecimal 0.4.11，125个外部包的离线fetch/build和36个Decimal差分case已在 `prompt-exports/v25-m0-w8-preflight-20261107-06/` 通过；它不是M1 Cargo.lock。六语言制品与跨语言guard已在 `prompt-exports/v25-m0-w8-backends-20261108-11/` 通过，W7已在 `prompt-exports/v25-m0-w7-clock-20261108-07/` 通过。W0–W11已在最终`prompt-exports/v25-m0-acceptance-20261108-05/`完整通过，exit0、milestone_acceptance=true、errors/unverified为空，源码before=after=current为`d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`。旧局部证据不替代本轮receipt；历史失败完整保留。DEV-M0-5已如实记录双侧字节，M1前须具名修订；六delta仍是待修生产目标，不把M0捕获验收写成修复完成。SQL_LOAD_ORDER=N/A；v24零修改，无Rust生产目录。收尾仅更新manifest外结果工件，按用户授权创建单个本地milestone commit，不push。详情见 [baseline review](v25-rust-control-pump-baseline-2026-11-07.md)。
