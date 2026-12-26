# M1 P0 新增模块有界审查对账（2026-11-09）

本文件是非规范执行记录，位于候选 aggregate 之外；不修改已哈希计划/裁决。以下为修复后的当前 disposition；原表的 unresolved 均已逐项核对实际完整函数及其原调用方，不把附件缺失推断为实现缺失。final-03精确15命令均已实际exit0；632files aggregate `cfcf2f02c3cc0662dce0b38576265f69e4f27454a459bde65450a8a1c57c25a2`，identity before=after=current。协调者已独立核实精确命令/退出码、30份stdout/stderr size/SHA及完整identity对象一致。P0技术修复/参考验收完成，协调者最终文档一致性核验通过，P0-only已放行；M1 INCOMPLETE，A1 未启动。

## 有效审查与历史保全

唯一采纳的新模块审查：L1 `claude-opus-5-5`、L2 `gpt-6.1-sol-xhigh`，实际输入为 9 源码＋1 整合包；group `8C9D7D9C-9B59-476F-8072-036DA2152B2C`，L1 chat `new-chat-ACD1F5`、L2 `new-chat-oracle-2-406C7C`。导出 `prompt-exports/oracle-review-2026-11-09-152156-new-chat-acd1f5-d909.md`，SHA256 `4b202b65cfe2d1f304ef3f0ec028e68dc4ab2b44f3b7c2a2718cc4c6c5756375`，本次再次核对一致。L1 approve with fixes、L2 request changes；没有无条件通过票，本次没有追加收费 review。

旧 child 无 attachments 的调用被 cancel；首次修复输入因路径错误在 provider 前被拒，均不计有效审查。旧 pair `D9A1FD4A-3069-4CA1-BFEF-CBBC6831B700` 的 run `23534ABD-4376-46A5-9408-662AEF23CB48` 因 429 耗尽重试失败，仅留下 bootstrap 部分修复。该历史没有改记完成。审前 631 文件 aggregate `02f77df6100064fe27da5b73138b8c70c0d10766cd825cef7af0706f155b7e43` 及旧 15 命令 exit0 不作为本次结果。

改表前原件保留在 `prompt-exports/v25-m1-p0-repair-20261109-final/history-docs/v25-m1-p0-new-modules-review-reconciliation-2026-11-09.md`，SHA256 `6fa5490e8cb6da19fbda4895cc56d039a0dc0d80e4aaffecdfbd5591e5cac081`。下表 R01–R32 与原表逐行一一对应；accepted 表示采纳该缺口/核对要求并已处理，rejected 表示明确不采用的建议或未成立的缺陷推断。

## 当前逐项裁决

源码路径均相对仓库；主要入口为 `v25/harness/` 与 `v25/tests/` 的同名 M1 模块。证据根简称 E=`prompt-exports/v25-m1-p0-repair-20261109-final`。完整实际命令、报告哈希及阶段边界见独立 [P0 Result](v25-m1-p0-result-2026-11-09.md)。

| ID／原主张 | 当前实际核对、修复及可证伪证据 | disposition |
|---|---|---|
| R01 手工 FrozenSnapshot 可绕过完整校验 | `m1_bootstrap_schema.FrozenSnapshot.validate` 重验 bytes、digest、对象、Python canonical、revision、origin、完整 schema 和原构造器；`SnapshotReference.__init__` 调用它。`SNAPSHOT-DIRECT-PIN/REHASHED-NONCANONICAL/REHASHED-SCHEMA/REHASHED-NONOBJECT` 使用重算 digest 的伪造对象真实拒绝 | accepted |
| R02 descriptor/schema hex 域不清、非 canonical | `_canonical_source` 对仅声明为 Python canonical 的 parameters/descriptor/output_schema bytes 解码后逐字节比较；非 canonical parameters/descriptor 负控命中 `snapshot_source_not_canonical`。PGNUM 的 A/raw 另存原始 bytes，注释明确分域 | accepted |
| R03 所有 PG/raw 批准来源强制 Python canonical | 拒绝泛化。`m1_pgnum_gate` 的 A_hex、raw wire/span 保留原来源；scale/长精度 8 格及 synthetic H=N=P 负控继续执行 | rejected |
| R04 runner 仅看 exit2 可假绿 | `test_m1_p0_contracts.run` 先验文件存在，真实传 `--milestone M1 --log-dir`，核对精确 stdout、空 stderr、INCOMPLETE receipt、零执行和 source_unchanged；missing-script/argparse 两个真实 exit2 被拒 | accepted |
| R05 manifest 配方自等遮住规则、责任不全（原 unresolved） | `m1_p0_contracts.validate` 先独立检查精确 IDs、唯一性、跨文档引用、所有 scenario 均有 command 责任、family 成员、依赖和退出码，最后才配方比较。56 负控逐项断言 reason；`unowned_scenario`、`nonexistent_family_member` 和协调篡改分别命中实际规则 | accepted |
| R06 capability profile 未与实跑绑定 | `test_m1_pgnum_gate.main` 必须接收实际 `--capability-report`，校验报告/SQL原日志/进程策略，精确且唯一对账 `capability_negative`；当前 24 项，没有从 profile 复制 PASS | accepted |
| R07 raw profile 可能缺实际对账（原 unresolved） | 原完整调用确有 raw probe，但汇总没有该组精确集合检查；现强制 `--raw-report`，验证 5 个真实 probe 的 capability，再以实际 `cases` 精确对账全部 14 个 raw ID | accepted |
| R08 backend/launcher/provider 常量零无证据 | 删除其作为观测断言的用法。ZERO 按真实 executable/argv 来源闭包、哈希白名单、继承 deny-exec/deny-network、raw kqueue、native fork-child exec/UDP 负控和 SQL 原日志推导；详见 Result 的窗口与信任边界。`declared_*` 只作声明，不作测量 | accepted |
| R09 SQL 多行/未锚定可隐藏语句 | `log_records` 保留全部续行；`sql_events` 仅锚定 message 首部，对任何 SQL 续行拒绝。`ZERO-SQL-MULTILINE` 命中真实规则，DETAIL 内的 STATEMENT 不误计 | accepted |
| R10 执行错误可能重复计数（原 unresolved） | `sql_events` 同 PID ERROR 后仅在与前一执行 SQL 相同时消去 STATEMENT 重复。独立真实 fixture 执行 `SELECT 1/0`，原日志证明 1 执行＋1 duplicate；该检测窗口不混入产品 SQL ZERO 窗口 | accepted |
| R11 第三连接不同 login 被忽略 | 现在扫描窗口内所有 connection authorized 记录；维护例外仅是已实际连接取得的 PID＋login。真实 owner LOGIN 第三连接命中 `sql_witness_connection_set`，不按 self.logins 全域豁免 | accepted |
| R12 argv0/basename 可伪装、后代不继承 hook | `_audit` 绑定真实 executable 字段、解析绝对路径、hash 和受信调用方；不依赖子进程继承 Python hook。runtime 子进程继承 OS exec 白名单和网络限制，raw/replay 禁 fork；override/basename/非批准进程负控均实际拒绝 | accepted |
| R13 UDP/DNS/bind/system/spawn/native 未覆盖 | Python audit 覆盖相应事件并拒绝 ctypes loader；源码闭包检查 native/eval/exec 入口。独立 OS 控制另用 libc fork 后 execv 与 sendto，证明 fixture 后代策略真实继承；fork 本身因 PG 必需不冒称禁用 | accepted |
| R14 revision 复用、atomic 注释 | `SnapshotReference.revisions` 保存整个 owner epoch 历史，当前/历史同 revision 均拒绝，包括不同 bytes；失败不发布。明确单 owner 串行 reference，真正并发发布归 C4。三类 revision reuse 负控命中同一稳定 reason | accepted |
| R15 snapshot/PIPE 负控 reason 不稳定（原 unresolved） | bootstrap 测试的统一 reject 必须匹配给定 reason；62 负控含所有 snapshot、pipe、secret 和 schema 分支。未把任意 ContractError 当成功 | accepted |
| R16 错误秘密不泄露仅注释（原 unresolved） | 每次 bootstrap reject 都检查 str(exc) 无 6 个 sentinel 的原值、UTF-8 hex、JSON ASCII/非 ASCII 转义变体；正控同时检查 repr 和 metadata | accepted |
| R17 秘密引号/反斜杠转义漏检 | `parse_bootstrap` 编码前遍历保留树的键和值，检查 hex 内嵌 JSON；引号、反斜杠、Unicode sentinel 各有普通字段和 hex 字段真实拒绝 | accepted |
| R18 fake_script、MAX_FRAME、EBADF/close（原 unresolved） | 五种有限 fake fact 全部构成正控，live-http fake 显式拒绝；真实 pipe valid/malformed/empty/二次读/EBADF，另有 MAX_FRAME+1 和 close-error 优先级注入负控。关闭后 fstat 实查 | accepted |
| R19 fd 类型/继承/超时/秘密清零不应提前 C4 | 原计划没有要求 P0 实现完整进程 owner 或 zeroize。只验证 P0 单次读取/关闭/稳定失败合同；FIFO、时限、继承及产品 secret 生命周期仍是 C4。没有把后续项标 PASS | accepted |
| R20 worker/provider 非对称（原 unresolved） | 实读 `HostWorker.__init__`：lease 原样保存，recover prefix 无非空校验，offload 只允许空/model_call；provider 自有 lease_ms 校验。保留这一区别，机械比默认值；旧 worker 的 -1/0/30000/2**40 和空 prefix/空 offload 正控均通过。不凭猜测新增正 lease 限制 | rejected |
| R21 legacy＋非空 declaration（原 unresolved） | 原 `ApprovedAdapter` language 为非空开放字符串，不禁止独立绑定的新 declaration；保留合法组合。`SNAPSHOT-LEGACY-BOUND-DECLARATION` 正控，六语言 runtime/declaration 不一致仍拒绝 | accepted |
| R22 负控混入 ZERO 窗口（原 unresolved） | `ReferenceAudit(window='detector')` 与 reference 分开，validator 拒绝非 reference 窗口。SQL 正控原日志在第三连接/执行错误控制前已截取；后两者只进入 detector evidence。OS canary 的一次监听正控另计，不称整个测试进程网络事件全零 | accepted |
| R23 四类 schema 条件约束弱（原 unresolved） | outcome status/stage/reason 闭合，tool 构造阶段固定，span 恰两元素；numeric accepted 的 Python view 只能 accepted/rejected，invalid_source 只能 not_returned。7 类 schema 篡改负控含 invalid view，按稳定分类拒绝；完整文档仍另外验证来源/全量集合 | accepted |
| R24 v5 catch OSError 可假绿（原 unresolved） | `applicability_negatives.reject` 只捕 ContractError 且匹配 reason；OSError/基础设施失败直接传播。原生成器字节比对、30 payload＋index 和 21 个负控全部实跑 | accepted |
| R25 INPUTS/动态加载闭包缺口（原 unresolved） | 扩充 bootstrap、numeric、matrix、index 的显式依赖，manifest 递归覆盖新增 Python；`assert_import_closure` 核对实际导入，另显式 require generator、codec isolation、OS policy、profile、Cargo lock、v6 index 等均在整体闭包 | accepted |
| R26 matrix_sources 字符串分类/私有耦合/调用点（原 unresolved） | 核对完整 `matrix_run`：reference fixture 活跃时从独立 A 构建 source，关闭并 freeze 后才启动 target；`matrix_document` 实际调用 `validate_matrix_sources`。原构造消息仅经闭合 `construction_code` 转稳定码，未知消息失败；`_adapter` 只是非执行合成 reference 工厂，非产品接线 | accepted |
| R27 raw[:7]/observations/PLAN/两套family/重复常量（原 unresolved） | 当前用 `startswith('RAW-')` 明确来源子集；raw 全14项另精确对账。observations 是每个 EvidenceStore 独立列表。PLAN 是规范来源，m1_build 是禁用的未来命令入口，二者职责不同。十 PGNUM family 与原目标 family 均有唯一 case ID/命令责任。TOKENS 等小常量均在冻结源码、实际矩阵/集合验证内，未做无关去重重构 | accepted |
| R28 SQL 集合不证明序列/权限、长度弱（原 unresolved） | 新增每条 control 的五设置后 BEGIN→query→COMMIT/ROLLBACK 状态机，held/cancel 尾态明确；service 只能五设置；错误序列负控拒绝。实际 reader 在 control LOGIN 成功、独立 observer 见证两连接 IDLE。正式 A4 的一般权限/readiness 矩阵未提前声称完成；span 长度 schema 已闭合 | accepted |
| R29 未附 INT/HEX/canonical/import/fixture 不能凭空判定（原 unresolved） | 实读 `m1_ipc_schema` 完整类型/hex/union/parse/机械绑定、`common.assert_import_closure`、原 registry/worker、fixture/helper 与 PGNUM 调用方；数字不接受 bool，hex 偶数字节，canonical 身份保留 Python 数字。32项 schema 的 extra/type/range/length/pattern/default/order 负控与全整数 profile 实跑；原 helper 只启动私有 PG，外部 pgembed .py 与实际允许镜像逐项 hash | accepted |
| R30 Oracle 没实跑 v5/profile/15命令 | 不把静态审查当执行。当前完整 v5、实际 profile、全数值/批准回放及15命令另以 batch/独立Result给原始路径、SHA、exit和不变候选身份；审前通过作废 | accepted |
| R31 正式 P→A 类型隔离/Rust/owner/runner/C4 属后续 | P0 reference 修自身证据边界并冻结目标；正式 Rust workspace/编译期隔离/A4/launcher/C4/G 仍未实施，没有提前空通过 | accepted |
| R32 无条件 P0/A1 放行或 M1 完成 | 两 lane 均未提出；本表不授予 A1 或 Git 权限，M1 INCOMPLETE。P0 技术结论以独立 Result 和当次证据为准 | rejected |

## 修复过程中发现的额外证据问题

首轮非改写数值 replay 实际 exit1：冻结策略报告引用已清理的 scratch executable。保留 E/final-01-numeric，未吞异常或跳过镜像检查。现注册探针时保全凭据产生前的构建镜像为私有 0600/O_EXCL 非执行文件，报告绑定原执行路径及镜像 hash；重放按保全 bytes 复验，永久镜像仍按实际安装文件重验，另有 `ZERO-EXEC-IMAGE-ARTIFACT-TAMPER`。

E/freeze-03-raw 的 exit1 为文本秘密扫描器对编译二进制内公开 URL 字面量的误报，同样保留。仅此 build image 使用专门二进制证据写入，不改变 `common`、日志/JSON 的秘密扫描/poison 或历史工件。镜像含原源码对应的公共程序常量，构建发生在 fixture DSN 创建前；没有把运行时缓冲区/日志绕过扫描。

E/final-02-reference 实际 exit1：旧的整段 audit 窗口把 v5 完整性 `git show` 当 reference 运行子进程而拒绝。未放宽白名单；现仅对 fake probe 与完整 Python 数值 profile 子进程建立 reference 执行窗口，Git/manifest/runner 元数据检测独立执行，仍保留各自原始退出码。

独立窗口诊断在 malformed bootstrap 的清理中实际见到 `killpg`/EPERM（E/reference-window-loop-01/failure-record.json；该诊断的完整 traceback 只在 session transcript，未虚称另有原始 stdout/stderr 文件）。P0 probe 已有继承 OS 禁 fork，因此改为实际 child PID 的 kill/wait，继续断言进程退出及全部 pipe 关闭；没有把它当一般 B2/C4 process-group 实现。loop-02 发生在重冻移走 corpus 期间，`int_profile_corpus_child` exit1 及外层日志保留，不作通过证据；后续诊断与最终回放只读取冻结后的 corpus。

Darwin NOTE_TRACK 真实返回 ENOTSUP/45，原证据 E/kqueue-note-track.json 保留。改用最小的继承 exec 白名单＋网络拒绝＋源闭包＋raw kernel sensor，不提前实施 C4；fixture fork 允许且明确另计，不能由此推断任意 hostile Python/native 程序都被完全封闭。
