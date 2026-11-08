# v25 M0 — 最终代码审查处置

## Oracle reconciliation

2026-11-08，2/2 lane 完成：L1 `claude-opus-5-5`，L2 `gpt-6.1-sol-xhigh`，无失败 lane。两 lane 均为静态审查，未执行验收。L1 判 approve with fixes，L2 判 request changes。协调者逐项对照当前隔离工作树源码，采用可复现事实；运行结果以 baseline review 中的最终 receipt 为准。

| 主张 | 来源 | 核查证据与处置 | disposition |
|---|---|---|---|
| 没有会产生假 complete 的 blocker | L1 | 删除无下游依赖的 W5-crash 后旧 validator 仍接受；与 L2 反例一致，不能据此收口 | rejected |
| 代理漏采 DB 内部 `_call` 与 worker fair 内部调用 | L1/L2 | capture 改继承冻结 HostDB/HostWorker，super 保留内部 self；实际场景检查 sql/visit/pick/claim 必需事件 | accepted |
| 缺初始十表、journal bytes、registry 审批与 UI 裸 SQL | L1 | 补 initial/final snapshot、初末 journal bytes、三个 registry 方法和 AgentRuntime._rpc 捕获；配置不采 DSN | accepted |
| journal 删除并重编号仍被接受 | L1/L2 | 必需 operation 集合及初始bytes+append原行=最终bytes校验，增加重编号删除负控 | accepted |
| journal 合法 hex 损坏会被归一化修好 | L2 | 归一化前按 effect.request 的 journal codec 重算，核对调用参数/结果/原行；增加合法hex篡改负控 | accepted |
| bytes 先 base64 导致漏扫 | L2 | CaptureSession.encode 递归扫描原值；common 扩展 dataclass；真实 capture 编码路径验证 poison 后禁止继续 | accepted |
| 路径子串和任意日期字符串归一化吞差异 | L1/L2 | 只替换已登记 runtime 根的精确前缀，保留后缀；声明时间字段；content/text/reasoning 不转换，增加负控 | accepted |
| DB 时间全部塌缩丢因果关系 | L1/L2 | 时间按真实 aware instant 排序编号，保留同scope相等与先后；fair独立初始化SQL按scope保留完整setup_lanes，执行visit/journal顺序不改；SQL游标字符串显式标注类型 | accepted |
| canary guard 未绑定实际 capture/measure | L2 | ProcessTap/CountingTap 对真实 ProcessSpec 施加 guard；测量child仅放行私有PG socket，后端继承同profile且不带DB/provider凭据（macOS禁止嵌套sandbox_init）；capture后端单独拒网；报告绑定实际profile SHA | accepted |
| complete 只用 manifest 长度证明完整性 | L2 | 独立 REQUIRED_COMMAND_IDS 精确约束27项/13 workload；删除 crash/measurement 负控 | accepted |
| required_case_ids 与子命令输出/不变量校验弱 | L1 | W0/W2/W11核对实际检查名；clock核对九foreign/九malformed与拒绝准入；crash复核计数/哈希；每个测量样本断言语义 | accepted |
| receipt evidence 被目录字符串覆盖，丢日志 SHA | L2 | 保留 evidence 引用；artifact_directory/reports 分字段并记录关键报告SHA | accepted |
| 测量 RPC 包含构造与审计，和 elapsed 区间不一致 | L1/L2 | 非restart在计时前清零；结束立即冻结计数；轮询暂停计数、独立 infrastructure_ns；setup_rpc另报 | accepted |
| single-final 不含 start，restart 不含重建 | L2 | single-final start移入计时child；finished-restart从runtime重建前起计时 | accepted |
| fixture 启动失败无条件残留PGDATA | L1 | 区分清理失败与主操作失败；清理成功即删除；fault测试要求目录不存在 | accepted |
| Cargo 新lock 未与冻结lock比较 | L1/L2 | subset在fetch前逐字节比较；runner复核lock_matches_frozen；Decimal外部package/version/source/checksum必须属于冻结闭包 | accepted |
| 缺工具/guard应exit2，backend却exit1 | L1 | 单独捕获Unverified；缺rustup/esbuild/tool映射exit2 | accepted |
| crash restart超时没有kill/reap | L1/L2 | communicate的finally终止并回收子进程 | accepted |
| crash布尔证明为字面常量 | L1 | 布尔由计数/哈希推导；runner直接核对不同窗口的总外呼数与前后request SHA | accepted |
| 最终Result修改导致receipt与commit脱节 | L1 | 最终验收前冻结计划；验收后的实际状态只写manifest外的README/review/matrix/ledger；不修改规范输入 | accepted |
| 嵌套M4 PGDATA隔离可能冲突 | L1 | bootstrap均使用解析后的私有目录；完整19条及嵌套34条实跑为完成前置，不用旧receipt代替 | accepted |
| 当次M4未与当前source_hashes比较 | L1 | runner追加before=after=current冻结32文件哈希核对 | accepted |
| 继承中途失败receipt丢已执行行 | L1 | 传入可变结果列表，异常仍保留已完成命令引用 | accepted |
| seed只改变UUID，不代表随机调度覆盖 | L1 | 如实界定seed语义；调度枚举独立由104/3168覆盖，不宣称随机探索 | accepted |
| mono_ms恒0，移位负控只改常量 | L1 | raw改为真实monotonic elapsed毫秒并验证原顺序非递减；仅该元字段转换为因果序号，脚本model wall_ms仍精确比较 | accepted |
| wrapped seed25却与unwrapped seed0比较 | L1 | 改为同seed0比较；其余seed用于标识归一化稳定性 | accepted |
| process wall_ms仅验证非负，未证明硬实时deadline | L1 | 归一化前要求成功进程wall_ms不超过对应ProcessSpec.timeout_ms；超时结果保留timed_out/limit/returncode原事实，继承ABI gate另验证杀组期限 | accepted |
| RPC p95向下取整，RSS平台单位 | L1/L2 | 统一nearest-rank ceil；RSS按darwin bytes/Linux KiB换算并记录OS | accepted |
| inventory记录rustup proxy而非稳定编译器真身 | L1 | 全局工具盘点与实际执行身份分别记录；稳定1.96.0真身由backend compiler SHA及Cargo探针声明，不混称两者 | accepted |
| 解释器runtime缺路径/哈希 | L1 | 六语言attestation增加runtime_identity，记录resolved path/SHA/version | accepted |
| 后端inet可能是假拒绝 | L1 | 六语言均增加同fixture的未guard真实connect/监听accept正控，然后验证guard后的0accept；实际guard绑定执行，后代继承与Unix echo正控保持 | accepted |
| Decimal时区由peak布尔预选，随机语料不足 | L1 | 候选证明只覆盖精确运算；时区/峰谷映射由W4 pricing向量与继承测试负责；不声称完整Rust pricing已实现 | accepted |
| 外部缓存/esbuild/历史M4 receipt可复现依赖 | L1 | 登记环境前置和精确身份；禁止联网回填正式验收；不把私有原证据提交Git | accepted |
| 子进程import closure未逐个审计 | L1 | source identity涵盖v24/v25源码；进程环境清洗/离线guard有效；不声称通用Python import sandbox | accepted |
| 历史v1-v4向量/旧调用面是未使用中间产物 | L1 | 保留已冻结版本作为演进记录，当前验收只针对v5与call_surface_v4；README明确，不把旧版本计入31项 | accepted |

协调者补充核实：mixed workload原fixture只有model，没有真实host-business混合。已改为预置待执行host_prepare，单scope断言2个成功host请求+1个provider请求；3/16 scope按同一比例，同时保留blocked/manual。此为补足原合同，不新增delta或减少样本。首次加入冻结依赖检查遗漏decimal_candidate的ROOT导入，最终验收-03在W8 fail-stop，已补导入；保留失败证据，重新跑完整门。

以上 disposition 是主张核查结果，不等于验收PASS。所有必要源码修复后必须在新证据目录完整重跑，不复用旧数字作为最终容量基线；不新增第七个运行时delta，不修改v24。
