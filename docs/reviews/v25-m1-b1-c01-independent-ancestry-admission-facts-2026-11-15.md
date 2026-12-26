# C01 两上下文只读祖先准入：独立实际事实

结论：**SATISFIABLE / ACCEPTED_FOR_SETUP03_PREPARATION**。仅接受本次两上下文的sample-time只读准入，须root接受后才进入setup03准备；不是carrier资格，不授权bootstrap、资格或生产。旧FULL1及旧资格失败不变、不退款。

精确probe seal：7071B / `47a06230865733f34cfc2e7cc832f15a25f2f1750d6c81d768374ab643d0eeec`。release：1271B / `072e8ebfedce47ba828a76385bfcb27032ac7831520126cbe2e60f94d09e37ea`。此前AP01静态接受及生产目标扫描CLEAR按原精确范围复用，没有重扫。

| 原生调用 | 实际exit | chunk | 原生call_id |
|---|---:|---|---|
| target一次 | 0 | 79d4f9 | call_5387afeab71e4b53bbd422f6b9049722 |
| root observer一次 | 0 | d74ced | call_12bea51aab774ec9a0901a94167f7620 |
| offline pair一次 | 0 | 370b25 | call_84d5a4b397974426a4e453416b47dbd6 |

实际exit取自原生工具返回的exit_code，非摘要status。target的原始call/output在当日3份近期rollout中唯一定位；root原生create→idle→steer及准确worktree派发记录亦已保存。target agent session为E7B268D6-31CC-414D-AFF0-C48C72B73554；其native thread和MCP context分别另列，未与root observer context混用。

每个role有48个完整文件（含唯一RUN.claim），两遍native链、8份native记录及8个固定reader结果；无FAILED/缺失输出。16份raw136B buffer离线解码：12份完整原生身份、4份PID1 bytes0/EPERM无效结构，与记录字段一致。target链23632→22694→2755→1；observer链23827→70557→2755→1；每遍2755的完整身份实测ppid1，故anchor边真实。无效PID1 raw_status0未当作有效状态/僵尸，也未伪造birth。

前后完整native身份/birth逐项一致；ps交叉核可读PID集合/身份一致且非僵尸。PID1实测pid1/ppid0/pgid1/uid0、comm=/sbin/launchd；boot={sec:1794562819,usec:418814}。双方及前后按已接受共享投影一致，没有加raw/stat相等门。保留共同高层祖先2755；observer及祖先不含target PID。

16个reader的固定argv/env/cwd/stdin、程序前后身份、raw pins、actual exit/timeout/error及时限均核验。两次gui/501 print均actual0；固定q02 label print均actual113、stdout空、stderr含精确label缺席信息。这里只证明读取当时接口可用/label缺席，没有job生命周期证据。

target结果18275B / `3f1800080eaa43ed820db28b31941af2679abb1f30ae1c24efc80648db9335a1`；observer结果18376B / `6025cb38c84f95beff9edcbd3fef55a33c2ecef87f6b59e40b11cd23d38f4b6f`；pair结果1584B / `301048d3b2caa72080d338bc7bcce01d5802333159fcda60262079627812b2fa`。pair仍为provisional，以上结论依据独立raw及host joins。

独立工件：`prompt-exports/v25-m1-b1-3gib-c01-recovery-20261114-01/independent-ancestry-admission-89fd-01/`，含原生capture index、只读验证器、完整pins/逐域核验和最终收据。审计未发起新的probe/native/system查询、job、Oracle、Git、PG或provider；未修改producer原证。未发现本次原准入义务的FAIL/UNKNOWN。取消隔离、owner/child终态及cleanup均留待后续资格实际证明。
