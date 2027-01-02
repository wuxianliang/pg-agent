# V30 K1 测试与活函数入口说明（K1.1–K1.9）

本目录包含 K1 阶段的全部独立可跑机门脚本（标准 Python 脚本，退出码 0 = 通过；**不是 pytest 套件**，不得联网、不调真实 provider、不使用生产数据）。

## 1. 为什么单独维护这份 README

`../../pg/migrations/README.md` 是 K1.1 写的登记说明，其 7 行 `API` 表被 `test_schema_writer.py` 正则逐字校验，整文件 sha256 又计入 `test_schema_writer.inputs()` 的 `prerequisites['registry']`（并被 K1.7–K1.9 的 `verify_built` 用于核对保留 `built/source-and-build.json` 的前置清单）。为保住 K1.1 `registry` 哈希钉与全部既有保留 `built` 的 provenance 可复算，该文件在 K1.2–K1.9 期间保持字节不动。因此：

- `0002–0007` 已按原 7 行表声明的卡归属**全部实现并安装**；
- K1.2–K1.7 额外开放的少量窄公开函数（`status_v1`、`settlement_identity_v1`、`publish_check_target_v1`、`record_publish_check_v1`）与 K1.7 的 `RENAME`/`CREATE OR REPLACE` 活函数分派落点，统一在下表登记并由 K1.9 `test_negatives.py` 的 ACL/重放/冲突/事务测试与 K1.2–K1.8 各自门实证。

## 2. 安装 `0001–0007` 后的活函数落点与授权

迁移必须**每个文件各自一个显式事务**按 `0001 → 0002 → 0003 → 0004 → 0005 → 0006 → 0007` 顺序安装（`0007` 前置拒绝已存在 `p>=3` effect 的库）。所有写函数都是 `SECURITY DEFINER`、`SET search_path=pg_catalog,pg_temp`、owner 为 NOLOGIN `pgagent_v30_owner`，行锁序统一为 `sessions → session_binding/owner → runs → decision/effect(ordinal) → attempt → run_budget → budget_hold`。

| 公开入口（schema `pgagent_v30`） | 活函数体位置 | 允许 EXECUTE 的组 | 说明 |
|---|---|---|---|
| `start_v1(uuid,text,bytea)` | `0002:56` | `command` | 331B envelope，54B wire 作幂等内容；首点 open、`started` 事实，不建 offer/effect |
| `status_v1(uuid,text)` | `0002:178` | `command` | 只读状态投影；未命中 `'ABSENT'` 预检码供 host 区分新建 |
| `claim_decision_v1(uuid,bigint,text)` | `0007:130` | `evaluation` | p1 委派 `k17_claim_started`（原 `0003:44`）；p2 内联（`07:205+`，冻结双工具批）；p3–5 委派 `k17_claim_answer`（`07:596`） |
| `accept_v1(uuid,bigint,integer,bigint,bytea,bytea,bigint,bytea,text)` | `0007:686` | `evaluation` | `pno NOT IN (3,4,5)` 委派 `k17_accept_legacy`（原 `0004:127`）；p3–5 内联（`07:723+`）：复核预留专留转 member、强制复核 `p4 selected=1` → `REVIEW_REQUIRED`（`07:790`，先于 `BAD_OFFER`）、publish 闭包校验与原子 seal/entry |
| `claim_effect_v1(uuid,text)` | `0005:190` | `execution` | `FOR UPDATE SKIP LOCKED` 领取 ready effect；幂等键域 `(principal_id, session_id, request_key)` |
| `authorize_once_v1(uuid,integer,bigint,bigint,bytea,text)` | `0005:254` | `execution` | 一次 send boundary；READ WRITE 同键 `replay/NULL`，READ ONLY 活见证 `replay/LIVE_WITNESS` |
| `record_outcome_v1(uuid,integer,bigint,bigint,bytea,text)` | `0007:1154`（REPLACE） | `execution`（`0006:381` 继承） | `K16E/K17E/K17J` 证据校验后写 `send_outcome`；异 evidence 新键 `OUTCOME_CONFLICT`；同键异 wire `KEY_CONFLICT`（在 `BAD_EVIDENCE` 前） |
| `settle_v1(uuid,integer,bigint,bigint,text)` | `0007:1254`（REPLACE） | `execution`（`0006:382` 继承） | 唯一 receipt + `settled` 事实（`seq=fact_hi+1`）；barrier 达成写 `tools-done`/`model-batch` 或 `answer-candidate`（`seq+1`）；p4 `verdict=4` 走否决（`review-denied`、`failed`、空封印 `(1,0,true)`、closing hold 释放）；READ WRITE 原键 `replay/NULL`，READ ONLY 原键 `replay/RECEIPT_READBACK` |
| `settlement_identity_v1(uuid,integer)` | `0006:34` | `execution` | 只读当前 `K16I` 身份投影，供 `settle` CLI identity 端口 |
| `publish_check_target_v1(uuid,bigint)` / `record_publish_check_v1(uuid,bigint,bytea)` | `0007:1963` / `0007:1984` | `execution` | publish 前只读目标与宿主只读回执写入（`agentd-candidate check-publish-N` 使用） |
| 视图 `public_stream_v1` | `0007:2031`（`security_barrier=true`） | 仅 `readonly` 组有 `SELECT` | 只返回满足 `session_binding` 的公开行；`K17P/K17Z` 公开帧还要求 `stage='succeeded'` 且 `stream_head=(1,2,sealed)` |

30 张基表对 PUBLIC 与全部五个运行组无任何表级 DML/SELECT 权限（`0001:310–311` 全撤，`0002–0007` 无基表 GRANT）；未绑定登录（有 EXECUTE 但不在 `session_binding`/`execution_owner`）调用公开函数返回业务 `('rejected','UNAVAILABLE',NULL)` 而非 SQLSTATE 异常；无 EXECUTE 组或私有函数（`k17_*`、`k15_payload`、`k14_*`、`k16_*` 等）一律 SQLSTATE `42501`。

## 3. 各卡正式机门入口与离线参数

所有命令从仓库根 `/Users/wxl/Projects/pg-agent` 运行。可复用的固定离线参数组（各门要求的子集见下表）：

- `PG = /Volumes/develop/Projects/pgembed`（pgembed 源，内部 `src/pgembed/pginstall` 为钉住发行物）
- `NI = ~/.local/share/pg-agent/offline/v30-pgagent-blood-0.1.0-82b1898ebb5c7f86`（只读扩展 overlay）
- `PD = ~/Library/Caches/pg-agent/v30/vigoo-inputs/k02-delivery-965224086079fcef`（K0.2 Blood `direct.wasm`/`review.wasm`）
- `CLANG = /opt/homebrew/opt/llvm/bin/clang`
- `RUSTC = ~/.rustup/toolchains/1.99.1-aarch64-apple-darwin/bin/rustc`（宿主 1.99.1）
- `DEPS = ~/Library/Caches/pg-agent/v30/wasmtime-inputs/wasmtime-52.0.1-78f68bff4b8befc3c/deps`（锁内引擎闭包）
- `WT = /opt/homebrew/bin/wasm-tools`
- `BK = ~/.local/share/pg-agent/offline/v30-vigoo-5c2edd8c3fb591af12fa96e59875c5dc6dc8fff5`（Vigoo Blood kit）

离线运行前缀统一用：`uv run --frozen --offline --no-sync python -B <脚本>`（离线无 setuptools/wheel 缓存，勿省 `--no-sync` 触发 venv 重建）。

| 卡 | 脚本 | 需要的参数 | 验收范围摘要 |
|---|---|---|---|
| K1.1 | `test_schema_writer.py` | `--pgembed-source --native-install` | 2 轮私有 PG；551 格 SQLSTATE 矩阵、5 组 ACL、约束/FK/保存点/回滚与独立观察 |
| K1.2 | `test_start_pin.py` | `--pgembed-source --native-install --policy-delivery --clang` | 2 轮原生 `cli`→Unix host→PG；首点原子、同键重放/冲突、pin 篡改与权限拒、CLI 进程并发 |
| K1.3 | `test_claim_snapshot.py` | `--pgembed-source --native-install --policy-delivery --clang --rustc --engine-deps --wasm-tools` | 2 轮 14 组证明+3 golden；冻结帧/binding 与独立 `refcodec` 重算、try 上限、双连接竞争与晚提交 `P1301` 回滚 |
| K1.4 | `test_accept_branches.py` | 同 K1.3 七参 | 2 轮 36 语义分支+21 SQLSTATE；原生 `check_offer`、`BUDGET_EXCEEDED` 整批拒、原生 `22023`、延迟 `P1401` 同 backend 重试 |
| K1.5 | `test_effect_boundary.py` | `--pgembed-source --native-install --policy-delivery --clang --rustc --engine-deps --wasm-tools --blood-kit` | 2 轮编译 Blood `agentd`+两合成 owner；39 案+5 SQLSTATE；`SKIP LOCKED`、授权不可逆、IDLE/见证/`LIVE_WITNESS` |
| K1.6 | `test_settle.py` | 同 K1.5 八参 | 2 轮 19 案+4 SQLSTATE；真实 owner 结果→ingest→settle、逆序/并发 barrier、ACK 只读回读、延迟 `P1601` 回滚 |
| K1.7 专项 | `test_review_batch.py` | 同 K1.5 八参 | 一次固定构建 + 7 个 `answer_cases` 全新私有 PG 簇（`ANSWER_CASES` 精确七项：`normal`、`ack`、`unknown`、`review-unknown`、`direct`、`optional-review`、`review-denied`），真实候选、复核、否决、publish 与草稿 14 列扫描 |
| K1.7 终门 | `test_review_private.py` | 同 K1.5 八参 | 一次固定构建 + 2 轮 × 7 全新私有 PG case，25 案矩阵逐 case 标签覆盖（外层调用 `retention.py preflight --peak-gib 6`，仓库卷预检口径见偏差台账） |
| K1.8 | `test_cross_language.py` | `--segment all --rounds 2`（可选 `--scratch /Volumes/develop/temp/pg-agent`） | 离线构建 Blood 与 Rust 制品、宿主 runner 一次；两轮断网沙箱子进程各建新 PG 簇跑 A 64 格+控制、B 四组合/否决/26 负例、C 6 强杀场景；两轮语义结果与源码自哈希严格比对 |
| K1.9 | `test_negatives.py` | `--rounds 2`（可选 `--scratch /Volumes/develop/temp/pg-agent`，默认 `/Volumes/develop/temp/pg-agent`） | 一次离线预构建（复用 `test_review_batch.build`）+ 两轮断网沙箱各建新 PG 簇；12 项必过反例（71 子项）+同 harness 正例（2 子项）+预算恒等式+SQL `k14_balanced`+20 文件自哈希；两轮 `result.json` 逐字节相等硬门禁；无 harness 重试路径 |

K1.9 `test_negatives.py` 另支持内部子模式 `--child-build`、`--child-round`、`--child-worker`（由外层监督者与轮内测试自行以沙箱/子进程拉起，人工不需要直接调用）。每例输出 `observations`（实际 `status/code`/SQLSTATE/约束名）与基于 30 表 `snapshot_run`（按 `to_jsonb` 文本排序的规范化行集合比较）的 `count_deltas`（`before/after/inserted/removed/delta_tables` 及 `zero_write` 布尔），落盘于轮目录 `cases/<case_id>.json`（`0600`、纯确定性内容）。
