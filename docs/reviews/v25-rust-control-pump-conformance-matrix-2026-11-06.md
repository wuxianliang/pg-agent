# v25 Rust control pump — conformance matrix

更新：2026-11-08。**M0 COMPLETE**。完整runner exit0、27/27主检查verified、19/19继承命令及当次M4 34/34通过，errors/unverified均为空。M1–M3未实施。

最终receipt：`prompt-exports/v25-m0-acceptance-20261108-05/acceptance-receipt.json`；SHA-256 `594ef5610ce66f10366f9a8846d14ff07bd697008ef5694118877ec9406a3599`。585文件source before=after=current：`d3dacc4c58382ff6e7f7fb00c12220393ff43f187738d6ddee532248421d4cf3`。

| 合同 | 实现与当次证据 | 结果 |
|---|---|---|
| B-M4与历史34条源码相等链 | W0 historical/anchors，两份历史receipt哈希；B-M4 c1456908 | PASS |
| v24整树冻结、无Rust生产目录 | source identity及相对B-M4的零diff；v25/rust不存在 | PASS |
| 三态、环境清洗、0700/0600/O_EXCL、原bytes秘密与poison | W0十一组；W3编码前poison负控；最终私有证据权限零违规 | PASS |
| 私有PG18/四LOGIN/单owner/失败清理/取消 | W0 fixture/faults/process_cleanup | PASS |
| 完整调用面与合同目录 | W1 143定义/964使用/15裸RPC；W2 3527场景/10合同 | PASS |
| DB物理RPC/worker fair内部边界/registry/UI裸RPC | W3子类与方法包装、实际operation完整性 | PASS |
| journal原行、request摘要、初末bytes相等链 | W3编码前验证；删除重编号/合法hex篡改负例 | PASS |
| 五场景×三seed×双次逐字节比较 | W3；内容/路径后缀/时间因果与11破坏负例 | PASS |
| 三套canonical/journal/wire/provider/history/pricing | W4 v5共31文件；s13子集及DEV-M0-5双侧字节；验收后开发检查再次生成 | PASS |
| clean-room 104/3168枚举与链摘要 | W5-oracle与冻结fair向量 | PASS |
| 六delta观测与精确Rust目标约束 | W6闭集无ignore；仅捕获基线，未修改Python生产语义 | PASS |
| 六个OS SIGKILL py→py窗口 | W5-crash READY/-9/新PID/外呼总数/request SHA | PASS |
| 九reader、R15授权、时钟、COMMIT/ROLLBACK→IDLE、拒绝准入 | W7真实LOGIN/foreign/malformed矩阵 | PASS |
| 125包冻结lock与全离线fetch/build | W8-cache/preflight；lock字节相同与125包checksum | PASS |
| Decimal精确上下文/量化/格式/异常 | W8 36个Python↔Rust候选差分；W4 pricing向量 | PASS |
| 六语言四operation、制品/解释器身份、TS合同 | W8-backends；TS type_check:not_performed获用户批准 | PASS |
| 六语言OS拒网/后代/Unix echo/真实PG正控 | W8 capability；实际capture/measure执行绑定profile SHA | PASS |
| 四真实入口缺key零provider/DB/目录创建 | W9审计 | PASS |
| 13×3×35容量样本/独立RSS/同区间RPC/不变量 | W10：1365总样本=195 warmup+1170 measured；无性能阈值 | PASS |
| 19继承命令与当次M4完整34条 | serial runner，私有PGDATA；M4 before=after=current32文件 | PASS |
| 完整必需27项/子集拒绝/日志哈希引用/源码稳定 | W11；精确command集合与逐命令SHA；完整receipt | PASS |
| SQL_LOAD_ORDER | 未新增SQL | N/A |

M4当次receipt SHA-256：`a8eca711e89535945be15c34cf1c7b2d43404075f220667ec927d585801a7b31`。验收后完整`test_baseline.py` exit0，证据SHA-256 `08b076a9635f042aa489154d6b4cf27478ffe0dc1f78d3dac642a28c1b8288f5`。

实际容量、全部Done when结果、失败轮次及OS墙钟回拨诊断见[baseline review](v25-rust-control-pump-baseline-2026-11-07.md)。旧失败receipt均保留，未拼接为通过。六个M1目标、负零codec修订及M2完整2×2崩溃互操作仍属于后续工作。只作本地milestone提交，不push。
